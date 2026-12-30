"""Fixtures and helpers for the Day 5 FX position and revaluation tests (no tests in this module).

`fx` is the Day 4 banking world (migrated temp database, reference data, chart, projects, the
bar's parties, the demo actors, the bar's synthetic EURGBP rates) plus what scenario E's ledger
needs: the EUR bank account `BA-UK-EUR-01` on GL 1020, the EUR customer of the EUR 2m contract and
the EUR supplier of BF-J1, and `alison.crowther` (FD, approves the opening balances).

`build_bar_e_ledger(fx)` creates E's ledger state at engine level: the opening-balance journal (H
`inputs.opening_trial_balance`), K-J1 and BF-J1 through the Day 3 AR and AP engines, K-J2 posted
directly (the partial foreign receipt is piece P3's), and A-J1 / A-J2 through the AP engine (the
EUR creditor that nets to zero). Every bar figure, identifier, date and rate is read from the
frozen YAML at run time (docs/financial-rules/bar, never edited).

Test modules re-export the fixtures:

    world_template = fx_world.world_template
    ap_template = fx_world.ap_template
    bank_template = fx_world.bank_template
    fx_template = fx_world.fx_template
    fx = fx_world.fx
"""

import shutil
from datetime import date
from pathlib import Path

import ap_world
import bank_world
import gl_world
import pytest
from ap_world import scenario
from approval_world import grant_roles
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import create_db_engine
from app.engines import ap as ap_engine
from app.engines.ar import (
    approve_customer_invoice,
    create_customer_invoice_draft,
    submit_customer_invoice,
)
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    Customer,
    Department,
    ExchangeRate,
    FinancialPeriod,
    JournalHeader,
    Supplier,
    SupplierPayment,
    User,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
bank_template = bank_world.bank_template
BAR = gl_world.BAR
EUR_BANK_CODE = "BA-UK-EUR-01"
PREPARER = "harriet.lowe"  # Group Treasury Analyst: prepares revaluations
APPROVER = "richard.ashworth"  # Finance Controller: approves them


class Fx(bank_world.Bank):
    """The banking world plus FX helpers. `u('harriet.lowe')` is a user id."""

    @property
    def preparer(self) -> int:  # type: ignore[override]
        return self.u(PREPARER)

    @property
    def approver(self) -> int:  # type: ignore[override]
        return self.u(APPROVER)

    def period(self, on: date, company: str = "MCUK") -> FinancialPeriod:
        return self.session.scalars(
            select(FinancialPeriod).where(
                FinancialPeriod.company_id == self.company_ids[company],
                FinancialPeriod.start_date <= on,
                FinancialPeriod.end_date >= on,
            )
        ).one()


@pytest.fixture(scope="module")
def fx_template(bank_template, tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("fx_world") / "template.sqlite3"
    shutil.copy(bank_template, path)
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        mcuk = session.scalars(select(Company).where(Company.code == "MCUK")).one()
        department = session.scalars(select(Department.id)).first()
        for username in ("alison.crowther",):
            if not session.scalars(select(User.id).where(User.username == username)).first():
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
        gl_1020 = session.scalars(
            select(ChartOfAccount.id).where(ChartOfAccount.code == "1020")
        ).one()
        gl_1010 = session.scalars(
            select(ChartOfAccount.id).where(ChartOfAccount.code == "1010")
        ).one()
        for code, currency, gl_id, purpose in (
            ("BA-UK-GBP-01", "GBP", gl_1010, "operating"),
            (EUR_BANK_CODE, "EUR", gl_1020, "foreign_currency"),
        ):
            session.add(
                BankAccount(
                    company_id=mcuk.id,
                    code=code,
                    name=f"Bank account {code}",
                    bank_name="Synthetic Bank plc (demo)",
                    masked_account_number="SYN-****0001",
                    currency_code=currency,
                    purpose=purpose,
                    gl_account_id=gl_id,
                )
            )
        contract = scenario("day5-eur-2m-contract")["inputs"]
        session.add(
            Customer(
                company_id=mcuk.id,
                code=contract["customer"]["code"],
                name=contract["customer"]["name"],
                country_code="NL",
                currency_code="EUR",
                payment_terms_days=30,
            )
        )
        bayern_code, bayern_name = bayern()
        session.add(
            Supplier(
                company_id=mcuk.id,
                code=bayern_code,
                name=bayern_name,
                country_code="DE",
                currency_code="EUR",
                payment_terms_days=30,
                supplier_type="materials",
            )
        )
        session.commit()
    engine.dispose()
    return path


@pytest.fixture
def fx(fx_template, tmp_path):
    path = Path(shutil.copy(fx_template, tmp_path / "fx.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        yield Fx(
            session=session,
            company_ids={c: i for c, i in session.execute(select(Company.code, Company.id))},
            user_ids=dict(session.execute(select(User.username, User.id)).all()),
        )
    engine.dispose()


# --- the bar's data, read from the YAML ------------------------------------------------------


def journals(letter: str) -> dict[str, dict]:
    return {j["id"]: j for j in scenario(letter)["expected"]["journals"]}


def bayern() -> tuple[str, str]:
    """(supplier code from BF-J1's dimensions, supplier name from E3's counterparty text)."""
    bf = journals("H")["BF-J1"]
    code = next(
        line["dimensions"]["supplier"] for line in bf["lines"] if "supplier" in line["dimensions"]
    )
    e3 = next(
        i
        for i in scenario("E")["inputs"]["open_foreign_currency_monetary_balances"]
        if i["item"] == "E3"
    )
    return code, e3["counterparty"].split(",")[0].strip()


def dimension(spec: dict, key: str) -> str | None:
    for line in spec["lines"]:
        if key in line["dimensions"]:
            return line["dimensions"][key]
    return None


def subledger_lines(spec: dict) -> list[SubledgerLine]:
    """The lines of a bar journal as `SubledgerLine`s (account, side, currency, amount, rate,
    functional amount, project, counterparty, invoice -> reference)."""
    lines = []
    for line in spec["lines"]:
        dims = line["dimensions"]
        party = next((kind for kind in ("customer", "supplier") if kind in dims), None)
        lines.append(
            SubledgerLine(
                account_code=line["account"],
                side=line["side"],
                currency_code=line["txn_currency"],
                transaction_amount_minor=line["txn_amount_minor"],
                exchange_rate=line["rate"],
                functional_amount_minor=line["functional_amount_minor"],
                project_code=dims.get("project"),
                counterparty_type=party,
                counterparty_code=dims[party] if party else None,
                reference=dims.get("invoice"),
            )
        )
    return lines


def post_spec(fx: Fx, spec: dict, source: str, reference: str, preparer: str, approver: str):
    """Post a bar journal's lines directly through `post_subledger_journal`."""
    return post_subledger_journal(
        fx.session,
        company_id=fx.mcuk,
        source=source,
        source_reference=reference,
        gl_date=date.fromisoformat(spec["gl_date"]),
        description=spec["description"],
        lines=subledger_lines(spec),
        prepared_by_user_id=fx.u(preparer),
        approved_by_user_id=fx.u(approver),
        posted_by_user_id=fx.u(approver),
    )


def ensure_rate(fx: Fx, on: date, rate: str, from_currency="EUR", to_currency="GBP") -> None:
    if not fx.session.scalar(
        select(ExchangeRate.id).where(
            ExchangeRate.from_currency == from_currency,
            ExchangeRate.to_currency == to_currency,
            ExchangeRate.rate_date == on,
        )
    ):
        fx.session.add(
            ExchangeRate(
                from_currency=from_currency,
                to_currency=to_currency,
                rate_date=on,
                rate=rate,
                source="synthetic_demo",
            )
        )
        fx.session.flush()


# --- scenario E's ledger state ----------------------------------------------------------------


def build_bar_e_ledger(fx: Fx) -> dict:
    """The ledger of scenario E at engine level. Returns the posted journals by bar id."""
    session = fx.session
    k, h = journals("day5-eur-2m-contract"), journals("H")
    contract = scenario("day5-eur-2m-contract")["inputs"]
    posted: dict[str, JournalHeader] = {"OB": bank_world.post_opening_balances(fx)}

    # K-J1: the milestone 1 invoice through the AR engine (emma prepares, james approves).
    k1 = k["K-J1"]
    invoice = create_customer_invoice_draft(
        session,
        fx.u("emma.whitfield"),
        {
            "company_id": fx.mcuk,
            "customer_code": contract["customer"]["code"],
            "invoice_date": k1["gl_date"],
            "project_code": dimension(k1, "project"),
            "contract_reference": contract["project"]["contract"],
            "description": k1["description"],
            "number": contract["m1_invoice"]["id"],
            "lines": [
                {
                    "description": k1["description"],
                    "project_code": dimension(k1, "project"),
                    "amount_minor": k1["lines"][0]["txn_amount_minor"],
                }
            ],
        },
    )
    submit_customer_invoice(session, fx.u("emma.whitfield"), invoice.id)
    approve_customer_invoice(session, fx.u("james.holloway"), invoice.id)
    posted["K-J1"] = session.get(JournalHeader, invoice.journal_id)

    # K-J2: the EUR receipt into BA-UK-EUR-01 (partial settlement; P3 owns that flow).
    posted["K-J2"] = post_spec(
        fx, k["K-J2"], "ar_receipt", "RCT-BAR-K-J2", "emma.whitfield", "richard.ashworth"
    )

    # BF-J1: the Bayern invoice through the AP engine (no PO).
    bf = h["BF-J1"]
    bayern_code, _ = bayern()
    bf_invoice = ap_engine.create_invoice_draft(
        session,
        fx.u("sophie.hartley"),
        {
            "company_id": fx.mcuk,
            "invoice_type": "standard",
            "counterparty_code": bayern_code,
            "supplier_invoice_number": dimension(bf, "invoice"),
            "invoice_date": bf["gl_date"],
            "lines": [
                {
                    "account_code": "5100",
                    "description": bf["description"],
                    "project_code": dimension(bf, "project"),
                    "quantity_centi": 100,
                    "unit_price_minor": bf["lines"][0]["txn_amount_minor"],
                }
            ],
        },
    )
    ap_engine.submit_invoice(session, fx.u("sophie.hartley"), bf_invoice.id)
    ap_engine.approve_invoice(session, fx.u("james.holloway"), bf_invoice.id)
    posted["BF-J1"] = session.get(JournalHeader, bf_invoice.journal_id)

    # A-J1 / A-J2: the Rheinstahl invoice and its payment (nets to EUR 0.00 / GBP 0.00).
    a = scenario("A")["inputs"]
    a_invoice = ap_world.approved_invoice(
        fx,
        counterparty_code=a["supplier"]["code"],
        supplier_invoice_number=a["supplier_invoice"]["id"],
        invoice_date=date.fromisoformat(a["supplier_invoice"]["date"]),
    )
    posted["A-J1"] = session.get(JournalHeader, a_invoice.journal_id)
    batch = ap_world.full_batch(
        fx,
        date.fromisoformat(a["payment"]["date"]),
        [
            {
                "counterparty_code": a["supplier"]["code"],
                "payment_number": a["payment"]["id"],
                "invoice_ids": [a_invoice.id],
            }
        ],
    )
    ap_engine.release_payment_batch(session, fx.u("harriet.lowe"), batch.id)
    payment = session.scalars(select(SupplierPayment)).one()
    posted["A-J2"] = session.get(JournalHeader, payment.journal_id)
    session.commit()
    return posted


def post_foreign(
    fx: Fx,
    account: str,
    side: str,
    amount: int,
    on: date,
    rate: str,
    *,
    currency: str = "EUR",
    counterparty: tuple[str, str] | None = None,
    reference: str | None = None,
    source: str | None = None,
):
    """Post one foreign-currency item line and its balancing GBP line (4000 for a debit item,
    5100 otherwise... a plain contra on 1010 / 2160 would distort the items, so revenue or cost is
    used) as a direct sub-ledger journal; returns the journal.

    Dr item: Dr `account` / Cr 4000 (project TIU). Cr item: Dr 5100 (project TIU) / Cr `account`.
    """
    contra_account, contra_side = ("4000", "Cr") if side == "Dr" else ("5100", "Dr")
    default_source = "ar_invoice" if side == "Dr" else "ap_invoice"
    party_type, party_code = counterparty or (None, None)
    lines = [
        SubledgerLine(
            account_code=account,
            side=side,
            currency_code=currency,
            transaction_amount_minor=amount,
            exchange_rate=rate,
            counterparty_type=party_type,
            counterparty_code=party_code,
            reference=reference,
        ),
        SubledgerLine(
            account_code=contra_account,
            side=contra_side,
            currency_code=currency,
            transaction_amount_minor=amount,
            exchange_rate=rate,
            project_code="TIU",
        ),
    ]
    return post_subledger_journal(
        fx.session,
        company_id=fx.mcuk,
        source=source or default_source,
        source_reference=reference or f"TEST-{account}-{on.isoformat()}",
        gl_date=on,
        description=f"Test {account} {side}",
        lines=lines,
        prepared_by_user_id=fx.u("emma.whitfield"),
        approved_by_user_id=fx.u("richard.ashworth"),
        posted_by_user_id=fx.u("richard.ashworth"),
    )
