"""Fixtures and helpers for the Day 3 AP engine tests (no tests in this module).

Builds on `gl_world` (migrated temp database with reference data, chart, projects and the bar's
parties) and adds the demo actors as users, the bar's synthetic EURGBP rates (parsed from
CONVENTIONS section 4 at run time) and helpers that walk documents through the real engine.
Test modules re-export the fixtures:

    world_template = gl_world.world_template
    ap_template = ap_world.ap_template
    ap = ap_world.ap
"""

import re
import shutil
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import gl_world
import pytest
import yaml
from approval_world import grant_roles
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.database.session import create_db_engine
from app.engines import ap as engine
from app.engines.ledger.subledger import (
    SubledgerLine,
    approve_and_post_subledger_journal,
    propose_subledger_journal,
)
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    Contractor,
    ContractorAssignment,
    ExchangeRate,
    FinancialPeriod,
    FxRevaluation,
    FxRevaluationLine,
    JournalLine,
    Project,
    Supplier,
    Timesheet,
    TimesheetLine,
    User,
)

BAR = gl_world.BAR
ACTORS = (
    "sophie.hartley",
    "harriet.lowe",
    "michael.brennan",
    "emma.whitfield",
)


def scenario(letter: str) -> dict:
    return yaml.safe_load((BAR / f"scenario-{letter}.yaml").read_text(encoding="utf-8"))


def bar_rates() -> list[tuple[date, str]]:
    rows = []
    for text_line in (BAR / "CONVENTIONS.md").read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*(\d+\.\d{4})\s*\|", text_line)
        if match:
            rows.append((date.fromisoformat(match.group(1)), match.group(2)))
    return rows


def centi(value) -> int:
    """Hours or tonnes as written in the YAML (e.g. 200 or 140.0) to hundredths."""
    return int((Decimal(str(value)) * 100).to_integral_value())


@pytest.fixture(scope="module")
def ap_template(world_template, tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("ap_world") / "template.sqlite3"
    shutil.copy(world_template, path)
    engine_ = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine_) as session:
        mcuk = session.scalars(select(Company).where(Company.code == "MCUK")).one()
        department = session.scalars(select(User.department_id)).first()
        for username in ACTORS:
            session.add(
                User(
                    username=username,
                    email=f"{username}@marrenby-construction.example",
                    full_name=username.replace(".", " ").title(),
                    job_title="Test user",
                    home_company_id=mcuk.id,
                    department_id=department,
                    password_hash="x",
                )
            )
        grant_roles(session)  # Day 9 P4: approver roles for the new users
        for rate_date, rate in bar_rates():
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
    engine_.dispose()
    return path


class Ap(gl_world.World):
    """The world plus short helpers. `u('sophie.hartley')` is a user id."""

    def u(self, username: str) -> int:
        return self.user_ids[username]

    @property
    def session_(self) -> Session:
        return self.session


@pytest.fixture
def ap(ap_template, tmp_path):
    path = Path(shutil.copy(ap_template, tmp_path / "ap.sqlite3"))
    engine_ = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine_) as session:
        yield Ap(
            session=session,
            company_ids={c: i for c, i in session.execute(select(Company.code, Company.id))},
            user_ids=dict(session.execute(select(User.username, User.id)).all()),
        )
    engine_.dispose()


# ---------------------------------------------------------------------------------------------
# Document helpers (all through the real engine)
# ---------------------------------------------------------------------------------------------


def add_rate(ap: Ap, on: date, rate: str, from_currency="EUR", to_currency="GBP") -> None:
    ap.session.add(
        ExchangeRate(from_currency=from_currency, to_currency=to_currency, rate_date=on, rate=rate)
    )
    ap.session.flush()


def po_lines(quantity_centi=20000, price=62500, account="5100", project="LCT", unit="tonne"):
    return [
        {
            "description": "reinforcing steel bar B500B",
            "account_code": account,
            "project_code": project,
            "quantity_centi": quantity_centi,
            "unit": unit,
            "unit_price_minor": price,
        }
    ]


def approved_po(ap: Ap, supplier="SUP-DE-RHEIN", order_date=date(2026, 9, 28), lines=None, **kw):
    po = engine.create_po_draft(
        ap.session,
        ap.u("hannah.doyle"),
        {
            "company_id": ap.mcuk,
            "supplier_code": supplier,
            "order_date": order_date,
            "lines": lines or po_lines(),
            **kw,
        },
    )
    engine.submit_po(ap.session, ap.u("hannah.doyle"), po.id)
    engine.approve_po(ap.session, ap.u("james.holloway"), po.id)
    return po


def po_line_ids(ap: Ap, po) -> list[int]:
    from app.models import PurchaseOrderLine

    return list(
        ap.session.scalars(
            select(PurchaseOrderLine.id)
            .where(PurchaseOrderLine.purchase_order_id == po.id)
            .order_by(PurchaseOrderLine.line_number)
        )
    )


def receive(ap: Ap, po, quantity_centi=20000, on=date(2026, 10, 2), number=None):
    return engine.record_goods_receipt(
        ap.session,
        ap.u("michael.brennan"),
        po.id,
        on,
        [{"line_number": 1, "quantity_received_centi": quantity_centi}],
        number=number,
    )


def invoice_data(ap: Ap, **overrides) -> dict:
    data = {
        "company_id": ap.mcuk,
        "invoice_type": "standard",
        "counterparty_code": "SUP-DE-RHEIN",
        "supplier_invoice_number": "RB-2026-88213",
        "invoice_date": date(2026, 10, 5),
        "lines": [
            {
                "account_code": "5100",
                "description": "reinforcing steel bar B500B",
                "project_code": "LCT",
                "quantity_centi": 20000,
                "unit_price_minor": 62500,
            }
        ],
    }
    data.update(overrides)
    return data


def approved_invoice(ap: Ap, **overrides):
    """Draft, submit and approve a standard invoice (sophie prepares, james approves)."""
    invoice = engine.create_invoice_draft(
        ap.session, ap.u("sophie.hartley"), invoice_data(ap, **overrides)
    )
    engine.submit_invoice(ap.session, ap.u("sophie.hartley"), invoice.id)
    engine.approve_invoice(ap.session, ap.u("james.holloway"), invoice.id)
    return invoice


def full_batch(ap: Ap, payment_date, payments, number=None, bank="1010"):
    """Create, submit, approve (richard) a batch created by sophie. Returns the batch."""
    batch = engine.create_payment_batch(
        ap.session, ap.u("sophie.hartley"), ap.mcuk, payment_date, bank, payments, number=number
    )
    engine.submit_payment_batch(ap.session, ap.u("sophie.hartley"), batch.id)
    engine.approve_payment_batch(ap.session, ap.u("richard.ashworth"), batch.id)
    return batch


def journal_lines(ap: Ap, journal_id: int) -> list[JournalLine]:
    return list(
        ap.session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal_id)
            .order_by(JournalLine.line_number)
        )
    )


def assert_journal_matches_bar(ap: Ap, journal, expected: dict) -> None:
    """Every line (account, side, currency, amount, rate, functional, project, counterparty) and
    the totals, GL date and status of a posted journal against the bar's expected journal.
    `bank_ref` is Day 4's and is not asserted."""
    from app.models import ChartOfAccount

    assert journal.status == "posted" == expected["status"].lower()
    assert journal.gl_date == date.fromisoformat(expected["gl_date"])
    assert journal.total_debit_minor == expected["totals"]["dr_functional_minor"]
    assert journal.total_credit_minor == expected["totals"]["cr_functional_minor"]
    lines = journal_lines(ap, journal.id)
    assert len(lines) == len(expected["lines"])
    projects = dict(ap.session.execute(select(Project.id, Project.code)).all())
    for actual, bar in zip(lines, expected["lines"], strict=True):
        label = f"{expected['id']} line {bar['line']}"
        assert actual.line_number == bar["line"], label
        assert ap.session.get(ChartOfAccount, actual.account_id).code == bar["account"], label
        assert actual.side == bar["side"], label
        assert actual.currency_code == bar["txn_currency"], label
        assert actual.transaction_amount_minor == bar["txn_amount_minor"], label
        assert actual.exchange_rate == bar["rate"], label
        assert actual.functional_amount_minor == bar["functional_amount_minor"], label
        dims = bar["dimensions"]
        assert projects.get(actual.project_id) == dims.get("project"), label
        kind = next((k for k in ("supplier", "contractor") if k in dims), None)
        assert actual.counterparty_type == kind, label
        assert actual.counterparty_code == (dims[kind] if kind else None), label


def ledger_balance(ap: Ap, account: str, *, counterparty=None, project=None, currency=None) -> int:
    """Dr - Cr in functional minor units (or in `currency` transaction units when given)."""
    from app.models import ChartOfAccount, LedgerEntry

    account_id = ap.session.scalars(
        select(ChartOfAccount.id).where(ChartOfAccount.code == account)
    ).one()
    query = select(LedgerEntry).where(LedgerEntry.account_id == account_id)
    if counterparty:
        query = query.where(LedgerEntry.counterparty_code == counterparty)
    if project:
        query = query.where(
            LedgerEntry.project_id
            == ap.session.scalars(select(Project.id).where(Project.code == project)).one()
        )
    total = 0
    for entry in ap.session.scalars(query):
        if currency:
            if entry.transaction_currency_code != currency:
                continue
            amount = entry.transaction_amount_minor
        else:
            amount = entry.debit_minor or entry.credit_minor
        total += amount if entry.debit_minor else -amount
    return total


def make_contractor_timesheet(ap: Ap) -> Timesheet:
    """The bar's timesheet TS-UK-2026-0457 on ASG-UK-2026-031: 160.00 h submitted, 140.00 approved,
    20.00 disputed (inputs read from scenario-B.yaml)."""
    inputs = scenario("B")["inputs"]
    contractor = ap.session.scalars(
        select(Contractor).where(Contractor.code == inputs["contractor"]["code"])
    ).one()
    project = ap.session.scalars(select(Project).where(Project.code == "LCT")).one()
    assignment_data = inputs["assignment"]
    assignment = ContractorAssignment(
        company_id=ap.mcuk,
        assignment_number=assignment_data["id"],
        contractor_id=contractor.id,
        project_id=project.id,
        description=assignment_data["description"],
        start_date=date.fromisoformat(assignment_data["start_date"]),
        end_date=date.fromisoformat(assignment_data["end_date"]),
        hourly_rate_minor=inputs["rate"]["hourly_rate_minor"],
        currency_code=inputs["rate"]["currency"],
        approver_user_id=ap.u("michael.brennan"),
    )
    ap.session.add(assignment)
    ap.session.flush()
    sheet = inputs["timesheet"]
    submitted, approved = centi(inputs["hours_submitted"]), centi(inputs["hours_approved"])
    timesheet = Timesheet(
        company_id=ap.mcuk,
        timesheet_number=sheet["id"],
        assignment_id=assignment.id,
        period_start=date.fromisoformat(sheet["period_start"]),
        period_end=date.fromisoformat(sheet["period_end"]),
        submitted_date=date.fromisoformat(sheet["submitted_date"]),
        hours_submitted_centi=submitted,
        status="submitted",
        recorded_by_user_id=ap.u("hannah.doyle"),
    )
    ap.session.add(timesheet)
    ap.session.flush()
    weeks = sheet["weeks"]
    per_week = submitted // weeks
    disputed = submitted - approved
    for index in range(weeks):
        week_start = date.fromisoformat(sheet["period_start"]).toordinal() + 7 * index
        approved_week = per_week - (disputed if index == 2 else 0)
        ap.session.add(
            TimesheetLine(
                timesheet_id=timesheet.id,
                week_start=date.fromordinal(week_start),
                hours_centi=per_week,
                hours_approved_centi=approved_week,
            )
        )
    ap.session.flush()
    timesheet.status = "partially_approved"
    timesheet.hours_approved_centi = approved
    timesheet.hours_disputed_centi = disputed
    timesheet.dispute_reason = inputs["dispute_reason"]
    timesheet.approved_by_user_id = ap.u("michael.brennan")
    timesheet.approved_at = utc_now()
    ap.session.flush()
    return timesheet


def supplier_by_code(ap: Ap, code: str) -> Supplier:
    return ap.session.scalars(select(Supplier).where(Supplier.code == code)).one()


# ---------------------------------------------------------------------------------------------
# Day 5: a POSTED revaluation fixture (written without the P2 revaluation engine)
# ---------------------------------------------------------------------------------------------


def post_revaluation_fixture(
    session: Session,
    *,
    company_id: int,
    preparer: int,
    approver: int,
    items: list[dict],
    revaluation_date: date,
    number: str = "FXR-UK-2026-10-01",
    post: bool = True,
) -> FxRevaluation:
    """A posted revaluation built directly on the ledger engine and the revaluation tables.

    Each item: {account_code, currency, closing_rate, transaction_balance_minor (signed Dr +),
    carrying_minor (signed Dr +), item_kind, counterparty_type?, counterparty_code?, reference?,
    customer_invoice_id? | supplier_invoice_id? | supplier_credit_note_id? | bank_account_id?}.
    revalued = HALF_UP(transaction balance x closing rate), adjustment = revalued - carrying. Per
    item: the item line (transaction 0, the item's currency and closing rate, functional =
    |adjustment|) and a 7200 line in the functional currency; the debit line first. `post=False`
    leaves the revaluation `proposed` (its journal pending), which no carrying amount may count.
    """
    lines: list[SubledgerLine] = []
    rows: list[dict] = []
    gain = loss = 0
    for number_, item in enumerate(items, start=1):
        balance = item["transaction_balance_minor"]
        magnitude = int(
            (Decimal(abs(balance)) * Decimal(item["closing_rate"])).quantize(
                Decimal(1), rounding=ROUND_HALF_UP
            )
        )
        revalued = magnitude if balance >= 0 else -magnitude
        adjustment = revalued - item["carrying_minor"]
        rows.append({**item, "revalued": revalued, "adjustment": adjustment, "number": number_})
        if adjustment == 0:
            continue
        item_side = "Dr" if adjustment > 0 else "Cr"
        other_side = "Cr" if adjustment > 0 else "Dr"
        # signed Dr +: a debit adjustment is a gain (asset up or liability down), a credit one a
        # loss (asset down or liability up), CONVENTIONS s.5
        if adjustment > 0:
            gain += adjustment
        else:
            loss += -adjustment
        item_line = SubledgerLine(
            item["account_code"],
            item_side,
            item["currency"],
            0,
            item["closing_rate"],
            functional_amount_minor=abs(adjustment),
            counterparty_type=item.get("counterparty_type"),
            counterparty_code=item.get("counterparty_code"),
            reference=item.get("reference"),
        )
        fx_line = SubledgerLine(
            "7200", other_side, "GBP", abs(adjustment), "1.0000", reference=item.get("reference")
        )
        lines.extend([item_line, fx_line] if item_side == "Dr" else [fx_line, item_line])
    journal = propose_subledger_journal(
        session,
        company_id=company_id,
        source="fx_revaluation",
        source_reference=number,
        gl_date=revaluation_date,
        description="FX revaluation (test fixture)",
        lines=lines,
        prepared_by_user_id=preparer,
    )
    period = session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == company_id,
            FinancialPeriod.start_date <= revaluation_date,
            FinancialPeriod.end_date >= revaluation_date,
        )
    ).one()
    revaluation = FxRevaluation(
        company_id=company_id,
        period_id=period.id,
        revaluation_number=number,
        revaluation_date=revaluation_date,
        status="proposed",
        journal_id=journal.id,
        items_count=len(items),
        total_gain_minor=gain,
        total_loss_minor=loss,
        net_unrealised_minor=gain - loss,
        prepared_by_user_id=preparer,
    )
    session.add(revaluation)
    session.flush()
    for row in rows:
        account_id = session.scalars(
            select(ChartOfAccount.id).where(ChartOfAccount.code == row["account_code"])
        ).one()
        session.add(
            FxRevaluationLine(
                revaluation_id=revaluation.id,
                item_number=row["number"],
                item_kind=row["item_kind"],
                account_id=account_id,
                currency_code=row["currency"],
                closing_rate=row["closing_rate"],
                bank_account_id=row.get("bank_account_id"),
                counterparty_type=row.get("counterparty_type"),
                counterparty_code=row.get("counterparty_code"),
                reference=row.get("reference"),
                customer_invoice_id=row.get("customer_invoice_id"),
                supplier_invoice_id=row.get("supplier_invoice_id"),
                supplier_credit_note_id=row.get("supplier_credit_note_id"),
                transaction_balance_minor=row["transaction_balance_minor"],
                carrying_minor=row["carrying_minor"],
                revalued_minor=row["revalued"],
                adjustment_minor=row["adjustment"],
            )
        )
    session.flush()
    if not post:
        return revaluation
    approve_and_post_subledger_journal(session, journal.id, approver)
    revaluation.status = "posted"
    revaluation.approved_by_user_id = approver
    revaluation.approved_at = utc_now()
    session.flush()
    return revaluation


def add_bank_account(
    session: Session,
    company_id: int,
    *,
    code: str,
    currency: str,
    gl_code: str,
    purpose: str = "foreign_currency",
    active: bool = True,
) -> BankAccount:
    """A plain bank account row (no rules, no audit entries), as `gl_world` adds the GBP ones."""
    gl_account_id = session.scalars(
        select(ChartOfAccount.id).where(ChartOfAccount.code == gl_code)
    ).one()
    account = BankAccount(
        company_id=company_id,
        code=code,
        name=f"Bank account {code}",
        bank_name="Synthetic Bank plc (demo)",
        masked_account_number="SYN-****0002",
        currency_code=currency,
        purpose=purpose,
        gl_account_id=gl_account_id,
        is_active=active,
    )
    session.add(account)
    session.flush()
    return account
