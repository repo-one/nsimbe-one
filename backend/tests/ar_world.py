"""Fixtures and helpers for the Day 3 AR and contractors engine tests (no tests in this module).

`aw` is the Day 2 `world` (migrated temp database, MCUK/MIEG, chart, projects, bar parties) plus the
users, the `timesheets.approve` role and the test exchange rates these tests need. Every bar input
is read from the frozen YAML at run time (docs/financial-rules/bar, never edited).
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import gl_world
import pytest
import yaml
from approval_world import grant_roles
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.ar import create_customer
from app.models import (
    ChartOfAccount,
    Department,
    ExchangeRate,
    JournalLine,
    LedgerEntry,
    Permission,
    Project,
    Role,
    RolePermission,
    User,
    UserRole,
)

world_template = gl_world.world_template
world = gl_world.world
BAR = gl_world.BAR
EXTRA_USERS = ("michael.brennan", "sophie.hartley", "emma.whitfield", "priya.shah")

# Test rates (EUR -> GBP). The three dates are used by the foreign-currency receipt tests.
TEST_RATES = {
    date(2026, 10, 5): "0.8650",
    date(2026, 10, 20): "0.8800",
    date(2026, 10, 22): "0.8500",
}


def scenario(letter: str) -> dict:
    return yaml.safe_load((BAR / f"scenario-{letter}.yaml").read_text(encoding="utf-8"))


def centi(value) -> int:
    """Hours as read from the YAML (a float such as 160.0) to integer hundredths, without float
    arithmetic on money: via Decimal of the text form."""
    return int(Decimal(str(value)) * 100)


@dataclass
class AW:
    world: object
    users: dict[str, int]

    @property
    def session(self) -> Session:
        return self.world.session

    @property
    def mcuk(self) -> int:
        return self.world.mcuk

    def uid(self, username: str) -> int:
        return self.users[username]


@pytest.fixture
def aw(world):
    session = world.session
    department_id = session.scalars(select(Department.id)).first()
    users = dict(world.user_ids)
    for username in EXTRA_USERS:
        user = User(
            username=username,
            email=f"{username}@marrenby-construction.example",
            full_name=username.replace(".", " ").title(),
            job_title="Test user",
            home_company_id=world.mcuk,
            department_id=department_id,
            password_hash="x",
        )
        session.add(user)
        session.flush()
        users[username] = user.id
    grant_roles(session)  # Day 9 P4: approver roles for the new users
    permission = Permission(code="timesheets.approve", module="contractors", description="test")
    # The world template already holds the Day 1 roles (approval_world).
    role = session.scalars(select(Role).where(Role.code == "PROJECT_MANAGER")).first()
    if role is None:
        role = Role(code="PROJECT_MANAGER", name="Project manager", description="test")
    session.add_all([permission, role])
    session.flush()
    session.add(RolePermission(role_id=role.id, permission_id=permission.id))
    session.add(
        UserRole(
            user_id=users["michael.brennan"],
            role_id=role.id,
            company_id=world.mcuk,
            valid_from=date(2020, 1, 1),
        )
    )
    for rate_date, rate in TEST_RATES.items():
        session.add(
            ExchangeRate(
                from_currency="EUR",
                to_currency="GBP",
                rate_date=rate_date,
                rate=rate,
                source="synthetic_bar",
            )
        )
    session.commit()
    return AW(world, users)


def ledger_balance(
    session: Session,
    company_id: int,
    account: str,
    *,
    counterparty: str | None = None,
    project: str | None = None,
    up_to: date | None = None,
) -> int:
    """Debit less credit in functional minor units on a ledger account, optionally filtered."""
    query = (
        select(func.coalesce(func.sum(LedgerEntry.debit_minor - LedgerEntry.credit_minor), 0))
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(LedgerEntry.company_id == company_id, ChartOfAccount.code == account)
    )
    if counterparty is not None:
        query = query.where(LedgerEntry.counterparty_code == counterparty)
    if project is not None:
        query = query.join(Project, Project.id == LedgerEntry.project_id).where(
            Project.code == project
        )
    if up_to is not None:
        query = query.where(LedgerEntry.gl_date <= up_to)
    return int(session.scalar(query))


def journal_lines(session: Session, journal_id: int) -> list[JournalLine]:
    return list(
        session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal_id)
            .order_by(JournalLine.line_number)
        )
    )


COUNTERPARTY_DIMENSIONS = ("supplier", "contractor", "customer")


def assert_journal_matches_bar(session: Session, journal, expected: dict, *, receipt_ref=None):
    """Header totals, GL date, status and every line (account, side, currency, amount, rate,
    functional amount, project, counterparty) against the YAML's expected journal."""
    assert journal.status == "posted" == expected["status"].lower()
    assert journal.gl_date == date.fromisoformat(expected["gl_date"])
    assert journal.currency_code == "GBP"
    assert journal.total_debit_minor == expected["totals"]["dr_functional_minor"]
    assert journal.total_credit_minor == expected["totals"]["cr_functional_minor"]
    lines = journal_lines(session, journal.id)
    assert len(lines) == len(expected["lines"])
    projects = dict(session.execute(select(Project.id, Project.code)).all())
    accounts = dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    for actual, bar in zip(lines, expected["lines"], strict=True):
        label = f"{expected['id']} line {bar['line']}"
        dims = bar["dimensions"]
        counterparty = next((kind for kind in COUNTERPARTY_DIMENSIONS if kind in dims), None)
        assert actual.line_number == bar["line"], label
        assert accounts[actual.account_id] == bar["account"], label
        assert actual.side == bar["side"], label
        assert actual.currency_code == bar["txn_currency"], label
        assert actual.transaction_amount_minor == bar["txn_amount_minor"], label
        assert actual.exchange_rate == bar["rate"], label
        assert actual.functional_amount_minor == bar["functional_amount_minor"], label
        assert projects.get(actual.project_id) == dims.get("project"), label
        assert actual.counterparty_type == counterparty, label
        assert actual.counterparty_code == (dims[counterparty] if counterparty else None), label
        if "invoice" in dims:
            assert actual.reference == dims["invoice"], label


def add_eur_customer(aw: AW, code: str = "CUS-DE-EURO", terms: int = 30):
    customer = create_customer(
        aw.session,
        aw.uid("emma.whitfield"),
        {
            "company_id": aw.mcuk,
            "code": code,
            "name": f"Euro customer {code}",
            "country_code": "DE",
            "currency_code": "EUR",
            "payment_terms_days": terms,
        },
    )
    aw.session.commit()
    return customer
