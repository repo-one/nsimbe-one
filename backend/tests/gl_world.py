"""Shared fixtures and helpers for the Day 2 general ledger tests (no tests in this module).

`world` is a migrated temp database holding the Day 1 reference data the ledger needs
(currencies, companies, departments, periods at demo date 2026-11-16) plus the Day 2 chart of
accounts and projects, and four users. It is copied per test from a module-scoped template.
"""

import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest
import yaml
from alembic import command
from alembic.config import Config
from approval_world import install_approval_controls
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import create_db_engine
from app.demo_data import companies, currencies, gl_reference
from app.demo_data import periods as period_data
from app.demo_data.seed import ALEMBIC_INI
from app.engines.ledger.service import JournalInput, LineInput
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    Contractor,
    CostCentre,
    Customer,
    Department,
    FinancialPeriod,
    Project,
    Supplier,
    User,
)

DEMO_DATE = date(2026, 11, 16)
BAR = Path(__file__).resolve().parents[2] / "docs" / "financial-rules" / "bar"
USERNAMES = ("hannah.doyle", "richard.ashworth", "james.holloway", "oliver.grant")


@dataclass
class World:
    session: Session
    company_ids: dict[str, int]
    user_ids: dict[str, int]

    @property
    def mcuk(self) -> int:
        return self.company_ids["MCUK"]

    @property
    def preparer(self) -> int:
        return self.user_ids["hannah.doyle"]

    @property
    def approver(self) -> int:
        return self.user_ids["richard.ashworth"]

    @property
    def poster(self) -> int:
        return self.user_ids["james.holloway"]


def _bar_inputs(letter: str) -> dict:
    return yaml.safe_load((BAR / f"scenario-{letter}.yaml").read_text(encoding="utf-8"))["inputs"]


def insert_parties(session: Session, company_ids: dict[str, int]) -> None:
    """Counterparty master data the ledger now checks against (Day 3): the bar's party codes read
    from the YAML at run time, plus generic test parties in MCUK (and one supplier in MIEG)."""
    supplier_a = _bar_inputs("A")["supplier"]
    contractor_b = _bar_inputs("B")["contractor"]
    customer_c = _bar_inputs("C")["customer"]
    mcuk, mieg = company_ids["MCUK"], company_ids["MIEG"]
    suppliers = [
        (mcuk, supplier_a["code"], supplier_a["name"], supplier_a["currency"]),
        (mcuk, "SUP-UK-TEST", "Test supplier UK", "GBP"),
        (mcuk, "SUP-DE-TEST", "Test supplier DE", "EUR"),
        (mieg, "SUP-IE-TEST", "Test supplier IE", "EUR"),
    ]
    for company_id, code, name, currency in suppliers:
        session.add(
            Supplier(
                company_id=company_id,
                code=code,
                name=name,
                country_code=code[4:6],
                currency_code=currency,
                payment_terms_days=30,
                supplier_type="materials",
            )
        )
    for code, name in ((customer_c["code"], customer_c["name"]), ("CUS-UK-TEST", "Test customer")):
        session.add(
            Customer(
                company_id=mcuk,
                code=code,
                name=name,
                country_code="GB",
                currency_code="GBP",
                payment_terms_days=30,
            )
        )
    for code, name in (
        (contractor_b["code"], contractor_b["name"]),
        ("CON-UK-TEST", "Test contractor"),
    ):
        session.add(
            Contractor(
                company_id=mcuk,
                code=code,
                name=name,
                engagement_type="limited_company",
                currency_code="GBP",
                payment_terms_days=30,
            )
        )
    session.flush()


def insert_settlement_bank_accounts(session: Session, company_ids: dict[str, int]) -> None:
    """Day 5: payment batches and receipts need a bank account (NOT NULL `bank_account_id`, default
    the company's account on GL 1010). One GBP operating account on 1010 per company, as the seed.
    Plain rows (no rules, no audit entries): the ledger tests count audit rows."""
    gl_account_id = session.scalars(
        select(ChartOfAccount.id).where(ChartOfAccount.code == "1010")
    ).one()
    for company_code, code in (
        ("MCUK", "BA-UK-GBP-01"),
        ("MIEG", "BA-EU-GBP-01"),
        ("MPME", "BA-ME-GBP-01"),
    ):
        session.add(
            BankAccount(
                company_id=company_ids[company_code],
                code=code,
                name=f"Bank account {code}",
                bank_name="Synthetic Bank plc (demo)",
                masked_account_number="SYN-****0001",
                currency_code="GBP",
                purpose="operating",
                gl_account_id=gl_account_id,
            )
        )
    session.flush()


@pytest.fixture(scope="module")
def world_template(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("gl_world") / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    with Session(bind=engine) as session:
        currencies.insert_currencies(session)
        companies.insert_companies(session)
        companies.insert_departments(session)
        period_data.insert_periods(session, DEMO_DATE)
        gl_reference.insert_chart_of_accounts(session)
        gl_reference.insert_projects(session)
        company_ids = dict(session.execute(select(Company.code, Company.id)).all())
        department_id = session.scalars(select(Department.id)).first()
        for username in USERNAMES:
            session.add(
                User(
                    username=username,
                    email=f"{username}@marrenby-construction.example",
                    full_name=username.replace(".", " ").title(),
                    job_title="Test user",
                    home_company_id=company_ids["MCUK"],
                    department_id=department_id,
                    password_hash="x",
                )
            )
        for company_code in ("MCUK", "MIEG"):
            session.add(
                CostCentre(
                    code=f"CC-{company_code}",
                    name=f"Cost centre {company_code}",
                    company_id=company_ids[company_code],
                    department_id=department_id,
                )
            )
        insert_parties(session, company_ids)
        session.flush()
        insert_settlement_bank_accounts(session, company_ids)
        install_approval_controls(session)  # Day 9 P4: the hooks fail closed
        session.commit()
    engine.dispose()
    return path


@pytest.fixture
def world(world_template, tmp_path):
    path = Path(shutil.copy(world_template, tmp_path / "world.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        yield World(
            session=session,
            company_ids=dict(session.execute(select(Company.code, Company.id)).all()),
            user_ids=dict(session.execute(select(User.username, User.id)).all()),
        )
    engine.dispose()


def line(account: str, side: str, amount: int, **dimensions) -> LineInput:
    return LineInput(account_code=account, side=side, amount_minor=amount, **dimensions)


def balanced_lines(amount: int = 10_000_000) -> list[LineInput]:
    return [line("5100", "Dr", amount, project_code="BTH"), line("2160", "Cr", amount)]


def journal_input(
    world: World,
    lines: list[LineInput] | None = None,
    *,
    gl_date: date = date(2026, 11, 10),
    company: str = "MCUK",
    journal_type: str = "accrual",
    description: str = "Test journal",
) -> JournalInput:
    return JournalInput(
        company_id=world.company_ids[company],
        journal_type=journal_type,
        gl_date=gl_date,
        description=description,
        lines=lines if lines is not None else balanced_lines(),
    )


def set_period_status(world: World, company: str, name: str, status: str) -> None:
    period = world.session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == world.company_ids[company],
            FinancialPeriod.name == name,
        )
    ).one()
    period.status = status
    world.session.flush()


def project_id(world: World, code: str) -> int:
    return world.session.scalars(select(Project.id).where(Project.code == code)).one()
