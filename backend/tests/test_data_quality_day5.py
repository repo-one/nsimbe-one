"""Day 5 data-quality checks: exchange-rate rules and the synthetic demo rates (master data, PASS on
the seed) and the integrity checks for revaluations, contracts, FX transactions,
intercompany records and settlement bank accounts (NOT APPLICABLE on the seed, never PASS on empty
data).

A seeded database is given a small clean Day 5 world (an EUR customer invoice, a contract with two
milestones one of which is linked to that invoice, a posted revaluation and a proposed one, a posted
FX conversion, a posted MCUK -> MIEG intercompany transfer, a payment batch and a receipt) with the
journals posted through the ledger engine's sub-ledger path, so that every check is shown to PASS on
clean data. Each check is then shown to FAIL on a hand-made corruption applied the way a damaged
database would allow (no triggers, no foreign keys, no checks). The figures are the test's own.
"""

import shutil
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, create_db_engine
from app.demo_data.seed import ALEMBIC_INI, run_seed
from app.demo_data.validation import FAIL, NOT_APPLICABLE, PASS, run_data_quality
from app.demo_data.validation_day5 import DAY5_CHECKS
from app.engines.ledger.subledger import (
    SubledgerLine,
    approve_and_post_subledger_journal,
    post_subledger_journal,
    propose_subledger_journal,
)
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    Contract,
    ContractMilestone,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    FinancialPeriod,
    FxRevaluation,
    FxRevaluationLine,
    FxTransaction,
    IntercompanyTransaction,
    PaymentBatch,
    Project,
    ReceiptAllocation,
    User,
)

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
STAMP = datetime(2026, 11, 2, 9, 0, 0)

RATE_RULES = "Exchange rate rules"
DEMO_RATES = "Synthetic demo rates equal the generator"
REVALUATIONS = "FX revaluation integrity"
CONTRACTS = "Contract and milestone integrity"
FX_TRANSACTIONS = "FX transaction integrity"
INTERCOMPANY = "Intercompany journals and 1300 / 2300 agreement"
SETTLEMENT = "Settlement bank accounts"
BAR_RATES = "Exchange rates equal the bar"
MASTER_CHECKS = (RATE_RULES, DEMO_RATES)
INTEGRITY_CHECKS = (REVALUATIONS, CONTRACTS, FX_TRANSACTIONS, INTERCOMPANY, SETTLEMENT)
DOCUMENT_TABLES = (
    "customer_invoices",
    "customer_receipts",
    "payment_batches",
    "receipt_allocations",
    # inserted as already-posted rows; the workflows (and so the insert-as-pending triggers) are
    # the engines' business (P4), not this test's
    "fx_transactions",
    "intercompany_transactions",
)

# The test's own figures (EUR minor units).
INVOICE = "INV-UK-9001"
GAIN_MINOR, LOSS_MINOR = 60_000, 4_500


def _drop_triggers(session: Session, only_tables: tuple[str, ...]) -> None:
    rows = session.execute(text("SELECT name, tbl_name FROM sqlite_master WHERE type='trigger'"))
    for name, table in rows.all():
        if table in only_tables:
            session.execute(text(f'DROP TRIGGER "{name}"'))


class _World:
    def __init__(self, session: Session) -> None:
        self.session = session
        companies = dict(session.execute(select(Company.code, Company.id)).all())
        self.mcuk, self.mieg = companies["MCUK"], companies["MIEG"]
        self.user = dict(session.execute(select(User.username, User.id)).all())
        self.project = dict(session.execute(select(Project.code, Project.id)).all())
        self.bank = dict(session.execute(select(BankAccount.code, BankAccount.id)).all())

    def customer(self, code: str) -> Customer:
        return self.session.scalars(select(Customer).where(Customer.code == code)).one()

    def period(self, company_id: int, month_end: date) -> FinancialPeriod:
        return self.session.scalars(
            select(FinancialPeriod).where(
                FinancialPeriod.company_id == company_id, FinancialPeriod.end_date == month_end
            )
        ).one()

    def post(self, company_id, source, reference, gl_date, lines, prepared, approved):
        return post_subledger_journal(
            self.session,
            company_id=company_id,
            source=source,
            source_reference=reference,
            gl_date=gl_date,
            description=f"{source} {reference}",
            lines=lines,
            prepared_by_user_id=self.user[prepared],
            approved_by_user_id=self.user[approved],
            posted_by_user_id=self.user[approved],
        )

    def propose(self, reference, gl_date, lines):
        return propose_subledger_journal(
            self.session,
            company_id=self.mcuk,
            source="fx_revaluation",
            source_reference=reference,
            gl_date=gl_date,
            description=f"FX revaluation {reference}",
            lines=lines,
            prepared_by_user_id=self.user["harriet.lowe"],
        )


def _invoice_and_contract(world: _World) -> CustomerInvoice:
    session = world.session
    noordzee = world.customer("CUS-NL-NOORD")
    journal = world.post(
        world.mcuk,
        "ar_invoice",
        INVOICE,
        date(2026, 10, 5),
        [
            SubledgerLine(
                "1100", "Dr", "EUR", 8_000_000, "0.8650", counterparty_type="customer",
                counterparty_code="CUS-NL-NOORD", reference=INVOICE,
            ),
            SubledgerLine("4000", "Cr", "EUR", 8_000_000, "0.8650", project_code="CBE"),
        ],
        "emma.whitfield",
        "james.holloway",
    )  # fmt: skip
    invoice = CustomerInvoice(
        company_id=world.mcuk,
        invoice_number=INVOICE,
        customer_id=noordzee.id,
        project_id=world.project["CBE"],
        invoice_date=date(2026, 10, 5),
        due_date=date(2026, 11, 4),
        currency_code="EUR",
        exchange_rate="0.8650",
        gross_minor=8_000_000,
        retention_rate="0",
        retention_minor=0,
        amount_due_minor=8_000_000,
        functional_gross_minor=6_920_000,
        functional_retention_minor=0,
        functional_amount_due_minor=6_920_000,
        status="approved",
        prepared_by_user_id=world.user["emma.whitfield"],
        approved_by_user_id=world.user["james.holloway"],
        approved_at=STAMP,
        journal_id=journal.id,
    )
    session.add(invoice)
    session.flush()
    contract = Contract(
        company_id=world.mcuk,
        contract_number="CT-UK-2026-901",
        customer_id=noordzee.id,
        project_id=world.project["CBE"],
        title="Test supply contract",
        currency_code="EUR",
        contract_value_minor=20_000_000,
        signed_on=date(2026, 9, 15),
        signing_rate="0.8590",  # the bar's EURGBP rate of 15 September, looked up not typed
        created_by_user_id=world.user["hannah.doyle"],
    )
    session.add(contract)
    session.flush()
    session.add_all(
        [
            ContractMilestone(
                contract_id=contract.id,
                code="M1",
                description="First stage",
                share_percent="40.00",
                amount_minor=8_000_000,
                customer_invoice_id=invoice.id,
                linked_by_user_id=world.user["hannah.doyle"],
                linked_at=STAMP,
            ),
            ContractMilestone(
                contract_id=contract.id,
                code="M2",
                description="Second stage",
                share_percent="60.00",
                amount_minor=12_000_000,
            ),
        ]
    )
    session.flush()
    return invoice


def _revaluations(world: _World, invoice: CustomerInvoice) -> None:
    """October: a gain on the debtor and a loss on a creditor (posted). November: a proposed one."""
    session = world.session
    gl = dict(session.execute(select(ChartOfAccount.code, ChartOfAccount.id)).all())
    october = world.propose(
        "FXR-UK-2026-10-01",
        date(2026, 10, 31),
        [
            SubledgerLine(
                "1100", "Dr", "EUR", 0, "0.8725", GAIN_MINOR, counterparty_type="customer",
                counterparty_code="CUS-NL-NOORD", reference=INVOICE,
            ),
            SubledgerLine("7200", "Cr", "GBP", GAIN_MINOR, "1.0000", reference=INVOICE),
            SubledgerLine("7200", "Dr", "GBP", LOSS_MINOR, "1.0000", reference="BF-9001"),
            SubledgerLine(
                "2100", "Cr", "EUR", 0, "0.8725", LOSS_MINOR, counterparty_type="supplier",
                counterparty_code="SUP-DE-BAYRN", reference="BF-9001",
            ),
        ],
    )  # fmt: skip
    revaluation = FxRevaluation(
        company_id=world.mcuk,
        period_id=world.period(world.mcuk, date(2026, 10, 31)).id,
        revaluation_number="FXR-UK-2026-10-01",
        revaluation_date=date(2026, 10, 31),
        status="proposed",
        journal_id=october.id,
        items_count=2,
        total_gain_minor=GAIN_MINOR,
        total_loss_minor=LOSS_MINOR,
        net_unrealised_minor=GAIN_MINOR - LOSS_MINOR,
        prepared_by_user_id=world.user["harriet.lowe"],
    )
    session.add(revaluation)
    session.flush()
    session.add_all(
        [
            FxRevaluationLine(
                revaluation_id=revaluation.id, item_number=1, item_kind="debtor",
                account_id=gl["1100"], currency_code="EUR", closing_rate="0.8725",
                counterparty_type="customer", counterparty_code="CUS-NL-NOORD",
                reference=INVOICE, customer_invoice_id=invoice.id,
                transaction_balance_minor=8_000_000, carrying_minor=6_920_000,
                revalued_minor=6_980_000, adjustment_minor=GAIN_MINOR,
                item_journal_line_number=1, fx_journal_line_number=2,
            ),
            FxRevaluationLine(
                revaluation_id=revaluation.id, item_number=2, item_kind="creditor",
                account_id=gl["2100"], currency_code="EUR", closing_rate="0.8725",
                counterparty_type="supplier", counterparty_code="SUP-DE-BAYRN",
                reference="BF-9001",
                transaction_balance_minor=-1_000_000, carrying_minor=-868_000,
                revalued_minor=-872_500, adjustment_minor=-LOSS_MINOR,
                item_journal_line_number=4, fx_journal_line_number=3,
            ),
        ]
    )  # fmt: skip
    session.flush()
    approve_and_post_subledger_journal(session, october.id, world.user["richard.ashworth"])
    revaluation.status = "posted"
    revaluation.approved_by_user_id = world.user["richard.ashworth"]
    revaluation.approved_at = STAMP
    session.flush()
    # November: proposed, not yet approved (the journal is pending_approval)
    november = world.propose(
        "FXR-UK-2026-11-01",
        date(2026, 11, 30),
        [
            SubledgerLine(
                "1100", "Dr", "EUR", 0, "0.8726", 800, counterparty_type="customer",
                counterparty_code="CUS-NL-NOORD", reference=INVOICE,
            ),
            SubledgerLine("7200", "Cr", "GBP", 800, "1.0000", reference=INVOICE),
        ],
    )  # fmt: skip
    second = FxRevaluation(
        company_id=world.mcuk,
        period_id=world.period(world.mcuk, date(2026, 11, 30)).id,
        revaluation_number="FXR-UK-2026-11-01",
        revaluation_date=date(2026, 11, 30),
        status="proposed",
        journal_id=november.id,
        items_count=1,
        total_gain_minor=800,
        total_loss_minor=0,
        net_unrealised_minor=800,
        prepared_by_user_id=world.user["harriet.lowe"],
    )
    session.add(second)
    session.flush()
    session.add(
        FxRevaluationLine(
            revaluation_id=second.id, item_number=1, item_kind="debtor", account_id=gl["1100"],
            currency_code="EUR", closing_rate="0.8726", counterparty_type="customer",
            counterparty_code="CUS-NL-NOORD", reference=INVOICE,
            customer_invoice_id=invoice.id, transaction_balance_minor=8_000_000,
            carrying_minor=6_980_000, revalued_minor=6_980_800, adjustment_minor=800,
            item_journal_line_number=1, fx_journal_line_number=2,
        )
    )  # fmt: skip
    session.flush()


def _fx_transaction(world: _World) -> None:
    """MCUK sells GBP from the operating account and buys EUR into BA-UK-EUR-01."""
    journal = world.post(
        world.mcuk,
        "fx_conversion",
        "FXT-UK-2026-9001",
        date(2026, 10, 28),
        [
            SubledgerLine("1020", "Dr", "EUR", 10_000_000, "0.8710", reference="FXT-UK-2026-9001"),
            SubledgerLine("1010", "Cr", "GBP", 8_700_000, "1.0000", reference="FXT-UK-2026-9001"),
            SubledgerLine("7100", "Cr", "GBP", 10_000, "1.0000", reference="FXT-UK-2026-9001"),
        ],
        "harriet.lowe",
        "richard.ashworth",
    )
    world.session.add(
        FxTransaction(
            company_id=world.mcuk,
            transaction_number="FXT-UK-2026-9001",
            trade_date=date(2026, 10, 28),
            sell_bank_account_id=world.bank["BA-UK-GBP-01"],
            sell_currency="GBP",
            sell_amount_minor=8_700_000,
            buy_bank_account_id=world.bank["BA-UK-EUR-01"],
            buy_currency="EUR",
            buy_amount_minor=10_000_000,
            sell_rate="1.0000",
            buy_rate="0.8710",
            realised_fx_minor=10_000,
            status="posted",
            prepared_by_user_id=world.user["harriet.lowe"],
            approved_by_user_id=world.user["richard.ashworth"],
            approved_at=STAMP,
            journal_id=journal.id,
        )
    )
    world.session.flush()


def _intercompany(world: _World) -> None:
    """MCUK funds MIEG's GBP account with GBP 5,000,000: 1300 in MCUK, 2300 in MIEG (EUR books)."""
    number = "IC-2026-9001"
    sending = world.post(
        world.mcuk,
        "intercompany",
        number,
        date(2026, 10, 31),
        [
            SubledgerLine("1300", "Dr", "GBP", 5_000_000, "1.0000", reference=f"{number} MIEG"),
            SubledgerLine("1010", "Cr", "GBP", 5_000_000, "1.0000", reference=number),
        ],
        "harriet.lowe",
        "richard.ashworth",
    )
    receiving = world.post(
        world.mieg,
        "intercompany",
        number,
        date(2026, 10, 31),
        [
            SubledgerLine("1010", "Dr", "GBP", 5_000_000, "1.1581", reference=number),
            SubledgerLine("2300", "Cr", "GBP", 5_000_000, "1.1581", reference=f"{number} MCUK"),
        ],
        "harriet.lowe",
        "richard.ashworth",
    )
    world.session.add(
        IntercompanyTransaction(
            ic_number=number,
            from_company_id=world.mcuk,
            to_company_id=world.mieg,
            transaction_date=date(2026, 10, 31),
            currency_code="GBP",
            amount_minor=5_000_000,
            from_bank_account_id=world.bank["BA-UK-GBP-01"],
            to_bank_account_id=world.bank["BA-EU-GBP-01"],
            description="Test funding transfer",
            status="posted",
            prepared_by_user_id=world.user["harriet.lowe"],
            approved_by_user_id=world.user["richard.ashworth"],
            approved_at=STAMP,
            from_journal_id=sending.id,
            to_journal_id=receiving.id,
        )
    )
    world.session.flush()


def _settlement(world: _World, invoice: CustomerInvoice) -> None:
    session = world.session
    session.add(
        PaymentBatch(
            company_id=world.mcuk,
            batch_number="PB-UK-2026-9001",
            payment_date=date(2026, 10, 26),
            bank_account_code="1010",
            bank_account_id=world.bank["BA-UK-GBP-01"],
            currency_code="GBP",
            created_by_user_id=world.user["sophie.hartley"],
        )
    )
    receipt = CustomerReceipt(
        company_id=world.mcuk,
        receipt_number="RCT-UK-9001",
        customer_id=invoice.customer_id,
        receipt_date=date(2026, 10, 28),
        bank_account_code="1020",
        bank_account_id=world.bank["BA-UK-EUR-01"],
        currency_code="EUR",
        amount_minor=3_000_000,
        payer_reference="TEST PAYER",
        receipt_rate="0.8710",
        functional_amount_minor=2_613_000,
        carrying_amount_minor=2_595_000,
        status="draft",
        recorded_by_user_id=world.user["emma.whitfield"],
    )
    session.add(receipt)
    session.flush()
    session.add(
        ReceiptAllocation(
            customer_receipt_id=receipt.id,
            customer_invoice_id=invoice.id,
            amount_minor=3_000_000,
            carrying_minor=2_595_000,
        )
    )
    session.flush()


def build_day5_world(session: Session) -> None:
    _drop_triggers(session, DOCUMENT_TABLES)  # documents are inserted as rows, not workflowed
    world = _World(session)
    invoice = _invoice_and_contract(world)
    _revaluations(world, invoice)
    _fx_transaction(world)
    _intercompany(world)
    _settlement(world, invoice)


def _template(tmp_path_factory, name: str, build=None) -> Path:
    path = tmp_path_factory.mktemp(name) / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
        if build is not None:
            with SessionLocal(bind=engine) as session:
                build(session)
                session.commit()
    finally:
        engine.dispose()
    return path


@pytest.fixture(scope="module")
def fresh_template(tmp_path_factory) -> Path:
    return _template(tmp_path_factory, "quality_day5_fresh")


@pytest.fixture(scope="module")
def world_template(tmp_path_factory) -> Path:
    return _template(tmp_path_factory, "quality_day5_world", build_day5_world)


def _open(template: Path, tmp_path: Path):
    path = Path(shutil.copy(template, tmp_path / "work.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with SessionLocal(bind=engine) as opened:
        yield path, opened
    engine.dispose()


@pytest.fixture
def fresh(fresh_template, tmp_path):
    yield from (opened for _path, opened in _open(fresh_template, tmp_path))


@pytest.fixture
def db(world_template, tmp_path):
    yield from _open(world_template, tmp_path)


@pytest.fixture
def session(db):
    return db[1]


@pytest.fixture
def corrupt(db):
    """Run raw SQL as a damaged database would allow: no triggers, no foreign keys, no checks."""
    path, opened = db

    def apply(*statements: str) -> None:
        connection = sqlite3.connect(path)
        try:
            connection.execute("PRAGMA foreign_keys=OFF")
            connection.execute("PRAGMA ignore_check_constraints=ON")
            triggers = connection.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
            for (name,) in triggers.fetchall():
                connection.execute(f'DROP TRIGGER "{name}"')
            for statement in statements:
                connection.execute(statement)
            connection.commit()
        finally:
            connection.close()
        opened.rollback()

    return apply


def result_of(session, name):
    (result,) = [r for r in run_data_quality(session).results if r.name == name]
    return result


def assert_fails(session, name, *fragments):
    result = result_of(session, name)
    assert result.status == FAIL, f"{name} should FAIL but was {result.status}: {result.note}"
    for fragment in fragments:
        assert any(fragment in detail for detail in result.failures), (fragment, result.failures)
    assert run_data_quality(session).ok is False


def gl_id(code: str) -> str:
    return f"(SELECT id FROM chart_of_accounts WHERE code = '{code}')"


def bank_id(code: str) -> str:
    return f"(SELECT id FROM bank_accounts WHERE code = '{code}')"


def journal_of(table: str, number_column: str, number: str, column: str = "journal_id") -> str:
    return f"(SELECT {column} FROM {table} WHERE {number_column} = '{number}')"


OCT_JOURNAL = journal_of("fx_revaluations", "revaluation_number", "FXR-UK-2026-10-01")
NOV_JOURNAL = journal_of("fx_revaluations", "revaluation_number", "FXR-UK-2026-11-01")
FX_JOURNAL = journal_of("fx_transactions", "transaction_number", "FXT-UK-2026-9001")
FROM_JOURNAL = journal_of(
    "intercompany_transactions", "ic_number", "IC-2026-9001", "from_journal_id"
)
TO_JOURNAL = journal_of("intercompany_transactions", "ic_number", "IC-2026-9001", "to_journal_id")


# --- registration and the fresh seed -----------------------------------------


def test_day5_checks_are_registered_once_each():
    assert [check.__name__ for check in DAY5_CHECKS] == [
        "check_exchange_rate_rules",
        "check_demo_rates_match_generator",
        "check_revaluation_integrity",
        "check_contract_integrity",
        "check_fx_transaction_integrity",
        "check_intercompany_integrity",
        "check_settlement_bank_accounts",
    ]


def test_rate_checks_pass_on_the_fresh_seed_and_count_their_records(fresh):
    results = {r.name: r for r in run_data_quality(fresh).results}
    assert {name: results[name].status for name in MASTER_CHECKS} == {
        n: PASS for n in MASTER_CHECKS
    }
    assert results[RATE_RULES].checked == 8 + 496
    assert results[DEMO_RATES].checked == 496
    assert results[BAR_RATES].status == PASS and results[BAR_RATES].checked == 8


def test_integrity_checks_are_not_applicable_on_the_fresh_seed_never_pass(fresh):
    report = run_data_quality(fresh)
    results = {r.name: r for r in report.results}
    for name in INTEGRITY_CHECKS:
        assert results[name].status == NOT_APPLICABLE, name
        assert results[name].checked == 0
        assert results[name].note.startswith("no ")
    assert report.summary == "42 PASS, 0 FAIL, 30 NOT APPLICABLE"
    assert report.ok


def test_the_chart_permission_and_count_checks_pass_on_the_fresh_seed(fresh):
    results = {r.name: r for r in run_data_quality(fresh).results}
    for name in ("Chart of accounts", "Permission grants", "Record counts against plan"):
        assert results[name].status == PASS, (name, results[name].failures)
    assert results["Chart of accounts"].checked == 46


# --- the clean Day 5 world -----------------------------------------


def test_the_clean_world_makes_every_day5_check_applicable_and_pass(session):
    report = run_data_quality(session)
    results = {r.name: r for r in report.results}
    for name in (*MASTER_CHECKS, *INTEGRITY_CHECKS):
        assert results[name].status == PASS, (name, results[name].failures)
    assert results[REVALUATIONS].checked == 2
    assert results[CONTRACTS].checked == 1
    assert results[FX_TRANSACTIONS].checked == 1
    assert results[INTERCOMPANY].checked == 1
    assert results[SETTLEMENT].checked == 2  # a payment batch and a receipt
    # only the checks that insist the seed itself stored no transactions object to the world
    assert {r.name for r in report.results if r.status == FAIL} == {
        "Record counts against plan",
        "General ledger starts empty",
        "Audit log empty after the seed",  # the bar journeys write audit rows
    }


def test_day3_checks_accept_fx_journals_and_posted_revaluations(session):
    """The 1100 and 2100 reconciliations include the posted revaluation's functional adjustment
    (carrying amount, plan AC4); FX, revaluation and intercompany journals are not 'documents'."""
    results = {r.name: r for r in run_data_quality(session).results}
    for name in (
        "AR sub-ledger to control account 1100",
        "AP sub-ledger to control account 2100",
        "Document and journal traceability",
        "Journal balancing",
        "Payment allocation",
    ):
        assert results[name].status == PASS, (name, results[name].failures)


def test_the_ar_reconciliation_needs_the_posted_revaluation(session, corrupt):
    """Probe: if the revaluation were not posted its journal would still be in the ledger and
    the 1100 reconciliation must notice the unexplained functional difference."""
    corrupt(
        "UPDATE fx_revaluations SET status = 'proposed' "
        "WHERE revaluation_number = 'FXR-UK-2026-10-01'"
    )
    assert_fails(session, "AR sub-ledger to control account 1100", "CUS-NL-NOORD")
    assert_fails(session, "AP sub-ledger to control account 2100", "SUP-DE-BAYRN")


# --- exchange rates -----------------------------------------


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "UPDATE exchange_rates SET rate = '0.87' WHERE from_currency = 'USD' "
            "AND to_currency = 'GBP' AND rate_date = '2026-10-12'",
            "rate 'USDGBP 2026-10-12'",
        ),
        (
            "UPDATE exchange_rates SET rate = '0.0000' WHERE from_currency = 'USD' "
            "AND to_currency = 'GBP' AND rate_date = '2026-10-12'",
            "is not positive with exactly 4 dp",
        ),
        (
            "UPDATE exchange_rates SET rate = '-0.8000' WHERE from_currency = 'USD' "
            "AND to_currency = 'GBP' AND rate_date = '2026-10-12'",
            "is not positive with exactly 4 dp",
        ),
        (
            "UPDATE exchange_rates SET rate = '0.79001' WHERE from_currency = 'USD' "
            "AND to_currency = 'GBP' AND rate_date = '2026-10-12'",
            "is not positive with exactly 4 dp",
        ),
        (
            "UPDATE exchange_rates SET to_currency = 'USD' WHERE from_currency = 'USD' "
            "AND to_currency = 'GBP' AND rate_date = '2026-10-12'",
            "the two currencies are the same",
        ),
        (
            "UPDATE exchange_rates SET to_currency = 'XXX' WHERE from_currency = 'USD' "
            "AND to_currency = 'GBP' AND rate_date = '2026-10-12'",
            "a currency does not exist",
        ),
        (
            "UPDATE exchange_rates SET rate_type = 'weekly' WHERE from_currency = 'USD' "
            "AND to_currency = 'GBP' AND rate_date = '2026-10-12'",
            "rate type 'weekly' is not daily or closing",
        ),
        (
            "UPDATE exchange_rates SET source = 'bloomberg' WHERE from_currency = 'USD' "
            "AND to_currency = 'GBP' AND rate_date = '2026-10-12'",
            "source 'bloomberg' is unknown",
        ),
    ],
)
def test_rate_rules_fail_on_any_bad_rate(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, RATE_RULES, fragment if "USDGBP" not in fragment else "USDGBP 2026-10-12")


@pytest.mark.parametrize(
    ("statements", "fragment"),
    [
        (
            (
                "DELETE FROM exchange_rates WHERE from_currency = 'EUR' AND to_currency = 'GBP' "
                "AND rate_date = '2026-09-15'",
            ),
            "bar rate EURGBP 2026-09-15 is missing",
        ),
        (
            (
                "UPDATE exchange_rates SET rate = '0.8651' WHERE from_currency = 'EUR' "
                "AND to_currency = 'GBP' AND rate_date = '2026-10-05'",
            ),
            "bar rate EURGBP 2026-10-05: (rate, type, source) is",
        ),
        (
            (
                "UPDATE exchange_rates SET source = 'manual' WHERE from_currency = 'EUR' "
                "AND to_currency = 'GBP' AND rate_date = '2026-10-05'",
            ),
            "bar rate EURGBP 2026-10-05: (rate, type, source) is",
        ),
        (
            (
                "UPDATE exchange_rates SET rate_type = 'daily' WHERE from_currency = 'EUR' "
                "AND to_currency = 'GBP' AND rate_date = '2026-10-31'",
            ),
            "bar rate EURGBP 2026-10-31: (rate, type, source) is",
        ),
    ],
)
def test_the_eight_bar_eurgbp_rates_are_required_unchanged(session, corrupt, statements, fragment):
    corrupt(*statements)
    assert_fails(session, RATE_RULES, fragment)


@pytest.mark.parametrize("source", ["synthetic_demo", "manual", "synthetic_bar"])
def test_no_eurgbp_row_of_another_date_or_source_may_exist(session, corrupt, source):
    corrupt(
        "INSERT INTO exchange_rates (from_currency, to_currency, rate_date, rate, rate_type, "
        f"source, created_at) VALUES ('EUR', 'GBP', '2026-11-02', '0.8700', 'daily', '{source}', "
        "'2025-01-01 00:00:00')"
    )
    assert_fails(session, RATE_RULES, "EURGBP 2026-11-02 has source")


def test_a_manual_rate_between_two_other_currencies_is_allowed(session, corrupt):
    corrupt(
        "INSERT INTO exchange_rates (from_currency, to_currency, rate_date, rate, rate_type, "
        "source, created_by_user_id, created_at) VALUES ('USD', 'GBP', '2026-12-15', '0.8000', "
        "'daily', 'manual', 1, '2026-12-15 09:00:00')"
    )
    report = run_data_quality(session)
    results = {r.name: r for r in report.results}
    assert results[RATE_RULES].status == PASS and results[RATE_RULES].checked == 505
    assert results[DEMO_RATES].status == PASS
    assert results[BAR_RATES].status == PASS  # the day-3 bar check looks at synthetic_bar rows only


def test_demo_rates_fail_when_one_is_missing_changed_or_extra(session, corrupt):
    corrupt(
        "DELETE FROM exchange_rates WHERE from_currency = 'AED' AND to_currency = 'GBP' "
        "AND rate_date = '2026-10-12'",
        "UPDATE exchange_rates SET rate = '0.7999' WHERE from_currency = 'USD' "
        "AND to_currency = 'GBP' AND rate_date = '2026-10-13'",
        "UPDATE exchange_rates SET rate_type = 'closing' WHERE from_currency = 'USD' "
        "AND to_currency = 'EUR' AND rate_date = '2026-10-14'",
        "INSERT INTO exchange_rates (from_currency, to_currency, rate_date, rate, rate_type, "
        "source, created_at) VALUES ('USD', 'GBP', '2026-12-01', '0.7900', 'daily', "
        "'synthetic_demo', '2025-01-01 00:00:00')",
    )
    assert_fails(
        session,
        DEMO_RATES,
        "demo rate AEDGBP 2026-10-12 is missing",
        "demo rate USDGBP 2026-10-13: (rate, type) is ('0.7999', 'daily'), the generator gives",
        "demo rate USDEUR 2026-10-14: (rate, type) is",
        "demo rate USDGBP 2026-12-01 is not in the generated set",
    )


def test_a_demo_rate_relabelled_as_manual_is_missing_from_the_demo_set(session, corrupt):
    corrupt(
        "UPDATE exchange_rates SET source = 'manual' WHERE from_currency = 'GBP' "
        "AND to_currency = 'AED' AND rate_date = '2026-11-02'"
    )
    assert_fails(session, DEMO_RATES, "demo rate GBPAED 2026-11-02 is missing")


# --- revaluations -----------------------------------------


@pytest.mark.parametrize(
    ("statements", "fragment"),
    [
        (
            (f"UPDATE journal_headers SET status = 'pending_approval' WHERE id = {OCT_JOURNAL}",),
            "is posted but its journal",
        ),
        (
            (f"UPDATE journal_headers SET status = 'rejected' WHERE id = {NOV_JOURNAL}",),
            "is proposed but its journal",
        ),
        (
            (f"UPDATE journal_headers SET source = 'manual' WHERE id = {OCT_JOURNAL}",),
            "of another source or company",
        ),
        (
            (f"UPDATE journal_headers SET company_id = 2 WHERE id = {OCT_JOURNAL}",),
            "of another source or company",
        ),
        (
            (f"UPDATE journal_headers SET gl_date = '2026-10-30' WHERE id = {OCT_JOURNAL}",),
            "journal dated 2026-10-30, not the revaluation date",
        ),
        (
            (f"UPDATE journal_headers SET total_debit_minor = 1 WHERE id = {OCT_JOURNAL}",),
            "journal totals 1/64500 differ from the items' 64500",
        ),
        (
            (
                f"UPDATE journal_lines SET functional_amount_minor = 61000 WHERE journal_id = "
                f"{OCT_JOURNAL} AND line_number = 1",
            ),
            "item 1: journal line 1 differs from the stored item",
        ),
        (
            (
                f"UPDATE journal_lines SET side = 'Dr' WHERE journal_id = {OCT_JOURNAL} "
                "AND line_number = 2",
            ),
            "item 1: 7200 journal line 2 differs from the stored item",
        ),
        (
            (
                f"UPDATE journal_lines SET account_id = {gl_id('6500')} WHERE journal_id = "
                f"{OCT_JOURNAL} AND line_number = 3",
            ),
            "item 2: 7200 journal line 3 differs from the stored item",
        ),
        (
            (
                f"UPDATE journal_lines SET transaction_amount_minor = 5 WHERE journal_id = "
                f"{OCT_JOURNAL} AND line_number = 4",
            ),
            "item 2: journal line 4 differs from the stored item",
        ),
        (
            (f"DELETE FROM journal_lines WHERE journal_id = {OCT_JOURNAL} AND line_number = 2",),
            "item 1: its item and 7200 journal lines are not both in the journal",
        ),
        (
            (
                "UPDATE fx_revaluation_lines SET adjustment_minor = 0 WHERE revaluation_id = "
                "(SELECT id FROM fx_revaluations WHERE revaluation_number = 'FXR-UK-2026-10-01') "
                "AND item_number = 2",
            ),
            "item 2: no adjustment but journal lines are named",
        ),
        (
            (
                "UPDATE fx_revaluation_lines SET adjustment_minor = 0, item_journal_line_number = "
                "NULL, fx_journal_line_number = NULL WHERE revaluation_id = (SELECT id FROM "
                "fx_revaluations WHERE revaluation_number = 'FXR-UK-2026-10-01') "
                "AND item_number = 2",
            ),
            "journal line 3 belongs to no revalued item",
        ),
        (
            (
                "UPDATE fx_revaluations SET net_unrealised_minor = 1 "
                "WHERE revaluation_number = 'FXR-UK-2026-10-01'",
            ),
            "net 1 is not 55500",
        ),
        (
            (
                "UPDATE fx_revaluations SET total_gain_minor = 1 "
                "WHERE revaluation_number = 'FXR-UK-2026-10-01'",
            ),
            "gain/loss 1/4500 differ from the items' 60000/4500",
        ),
        (
            (
                "UPDATE fx_revaluations SET items_count = 7 "
                "WHERE revaluation_number = 'FXR-UK-2026-10-01'",
            ),
            "7 items recorded, 2 stored",
        ),
        (
            (
                "UPDATE fx_revaluations SET revaluation_date = '2026-10-30' "
                "WHERE revaluation_number = 'FXR-UK-2026-10-01'",
            ),
            "not dated at the end of a period of its company",
        ),
        (
            (
                "UPDATE fx_revaluations SET journal_id = 9999 "
                "WHERE revaluation_number = 'FXR-UK-2026-10-01'",
            ),
            "journal 9999 does not exist",
        ),
    ],
)
def test_revaluation_check_fails_on_any_deviation(session, corrupt, statements, fragment):
    corrupt(*statements)
    assert_fails(session, REVALUATIONS, fragment)


def test_two_live_revaluations_for_one_company_and_period_fail(session, corrupt):
    corrupt(
        "DROP INDEX uq_fx_revaluations_company_id_period_id_live",
        "UPDATE fx_revaluations SET period_id = (SELECT period_id FROM fx_revaluations WHERE "
        "revaluation_number = 'FXR-UK-2026-10-01') WHERE revaluation_number = 'FXR-UK-2026-11-01'",
    )
    assert_fails(session, REVALUATIONS, "has 2 live revaluations")


def test_a_rejected_revaluation_beside_a_live_one_is_not_a_second_live_one(session, corrupt):
    corrupt(
        "DROP INDEX uq_fx_revaluations_company_id_period_id_live",
        "UPDATE fx_revaluations SET period_id = (SELECT period_id FROM fx_revaluations WHERE "
        "revaluation_number = 'FXR-UK-2026-10-01'), status = 'rejected', rejected_by_user_id = 1, "
        "rejected_at = '2026-11-03 09:00:00', rejection_reason = 'test' WHERE "
        "revaluation_number = 'FXR-UK-2026-11-01'",
        f"UPDATE journal_headers SET status = 'rejected' WHERE id = {NOV_JOURNAL}",
    )
    result = result_of(session, REVALUATIONS)
    assert not any("live revaluations" in detail for detail in result.failures)


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "UPDATE fx_revaluation_lines SET counterparty_code = 'CUS-UK-THAMES' "
            "WHERE item_number = 1 "
            "AND revaluation_id = (SELECT id FROM fx_revaluations WHERE revaluation_number = "
            "'FXR-UK-2026-10-01')",
            "is not that of its document (customer CUS-NL-NOORD)",
        ),
        (
            "UPDATE fx_revaluation_lines SET counterparty_type = 'supplier' WHERE item_number = 1 "
            "AND revaluation_id = (SELECT id FROM fx_revaluations WHERE revaluation_number = "
            "'FXR-UK-2026-10-01')",
            "is not that of its document (customer CUS-NL-NOORD)",
        ),
        (
            f"UPDATE customer_invoices SET company_id = 2 WHERE invoice_number = '{INVOICE}'",
            "its document is of another company",
        ),
        (
            f"UPDATE customer_invoices SET currency_code = 'GBP' "
            f"WHERE invoice_number = '{INVOICE}'",
            "its document is in GBP, not EUR",
        ),
        (
            "UPDATE fx_revaluation_lines SET customer_invoice_id = 9999 WHERE item_number = 1 "
            "AND revaluation_id = (SELECT id FROM fx_revaluations WHERE revaluation_number = "
            "'FXR-UK-2026-10-01')",
            "its customer invoice does not exist",
        ),
        (
            "UPDATE fx_revaluation_lines SET supplier_invoice_id = 9999 WHERE item_number = 2 "
            "AND revaluation_id = (SELECT id FROM fx_revaluations WHERE revaluation_number = "
            "'FXR-UK-2026-10-01')",
            "its supplier invoice does not exist",
        ),
        (
            "UPDATE fx_revaluation_lines SET supplier_credit_note_id = 9999 WHERE item_number = 2 "
            "AND revaluation_id = (SELECT id FROM fx_revaluations WHERE revaluation_number = "
            "'FXR-UK-2026-10-01')",
            "its supplier credit note does not exist",
        ),
    ],
)
def test_a_revaluation_item_must_point_at_a_document_of_its_counterparty(
    session, corrupt, statement, fragment
):
    corrupt(statement)
    assert_fails(session, REVALUATIONS, fragment)


# --- contracts -----------------------------------------


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "UPDATE contract_milestones SET amount_minor = amount_minor + 1 WHERE code = 'M2'",
            "milestone amounts add to 20000001, the value is 20000000",
        ),
        (
            "UPDATE contract_milestones SET share_percent = '59.00' WHERE code = 'M2'",
            "milestone shares add to 99.00, not 100.00",
        ),
        (
            "UPDATE contract_milestones SET share_percent = '61.50' WHERE code = 'M2'",
            "milestone shares add to 101.50, not 100.00",
        ),
        ("DELETE FROM contract_milestones WHERE code = 'M2'", "milestone amounts add to 8000000"),
        (
            "UPDATE contracts SET signing_rate = '0.9999'",
            "signing rate 0.9999 is not the rate 0.8590 of 2026-09-15",
        ),
        (
            "UPDATE contracts SET signed_on = '2026-09-17'",
            "signing rate 0.8590 is not the rate None of 2026-09-17",
        ),
        (
            "UPDATE contracts SET currency_code = 'GBP'",
            "signing rate 0.8590 is not 1.0000",
        ),
        (
            "UPDATE contracts SET contract_number = 'CT-EU-2026-901'",
            "number does not carry the prefix of MCUK",
        ),
        (
            "UPDATE contracts SET customer_id = "
            "(SELECT id FROM customers WHERE company_id = 2 LIMIT 1)",
            "its customer is not a customer of MCUK",
        ),
        (
            "UPDATE contracts SET project_id = (SELECT id FROM projects WHERE code = 'FLC')",
            "its project is not a project of MCUK",
        ),
        ("UPDATE contracts SET company_id = 99", "its company does not exist"),
        (
            f"UPDATE customer_invoices SET gross_minor = 7999999 "
            f"WHERE invoice_number = '{INVOICE}'",
            "invoice gross 7999999 is not the milestone amount 8000000",
        ),
        (
            f"UPDATE customer_invoices SET status = 'draft' WHERE invoice_number = '{INVOICE}'",
            f"invoice {INVOICE} is draft",
        ),
        (
            f"UPDATE customer_invoices SET customer_id = (SELECT id FROM customers WHERE code = "
            f"'CUS-UK-THAMES') WHERE invoice_number = '{INVOICE}'",
            "differs in company, customer or currency",
        ),
        (
            f"UPDATE customer_invoices SET currency_code = 'GBP' "
            f"WHERE invoice_number = '{INVOICE}'",
            "differs in company, customer or currency",
        ),
        (
            f"UPDATE customer_invoices SET company_id = 2 WHERE invoice_number = '{INVOICE}'",
            "differs in company, customer or currency",
        ),
        (
            "UPDATE contract_milestones SET customer_invoice_id = 9999 WHERE code = 'M1'",
            "milestone M1: its invoice does not exist",
        ),
    ],
)
def test_contract_check_fails_on_any_deviation(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, CONTRACTS, fragment)


def test_an_unlinked_milestone_needs_no_invoice(session, corrupt):
    corrupt(
        "UPDATE contract_milestones SET customer_invoice_id = NULL, "
        "linked_by_user_id = NULL, linked_at = NULL"
    )
    assert result_of(session, CONTRACTS).status == PASS


def test_a_contract_in_the_functional_currency_carries_signing_rate_one(session, corrupt):
    corrupt(
        "UPDATE contracts SET currency_code = 'GBP', signing_rate = '1.0000'",
        "UPDATE contract_milestones SET customer_invoice_id = NULL, linked_by_user_id = NULL, "
        "linked_at = NULL",
    )
    assert result_of(session, CONTRACTS).status == PASS


# --- FX transactions -----------------------------------------


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            f"UPDATE journal_headers SET status = 'pending_approval' WHERE id = {FX_JOURNAL}",
            "FX transaction FXT-UK-2026-9001 is posted but its journal",
        ),
        (
            "UPDATE fx_transactions SET journal_id = NULL",
            "is posted but has no journal",
        ),
        (
            "UPDATE fx_transactions SET status = 'pending_approval'",
            "is pending_approval but its journal",
        ),
        (
            "UPDATE fx_transactions SET status = 'rejected'",
            "is rejected but its journal",
        ),
        (
            f"UPDATE journal_headers SET source = 'manual' WHERE id = {FX_JOURNAL}",
            "journal FX-UK-2026-10-",  # the journal number appears in the source message
        ),
        (
            f"UPDATE journal_headers SET company_id = 2 WHERE id = {FX_JOURNAL}",
            "is of another company",
        ),
        (
            f"UPDATE fx_transactions SET sell_bank_account_id = {bank_id('BA-EU-EUR-01')}",
            "sell bank account differs in company or currency",
        ),
        (
            f"UPDATE fx_transactions SET buy_bank_account_id = {bank_id('BA-UK-USD-01')}",
            "buy bank account differs in company or currency",
        ),
        (
            "UPDATE fx_transactions SET sell_bank_account_id = 9999",
            "sell bank account does not exist",
        ),
        (
            "UPDATE fx_transactions SET sell_amount_minor = sell_amount_minor + 1",
            "journal does not credit the sell account with its amount",
        ),
        (
            "UPDATE fx_transactions SET buy_amount_minor = buy_amount_minor + 1",
            "journal does not debit the buy account with its amount",
        ),
        (
            "UPDATE fx_transactions SET buy_currency = 'USD'",
            "journal does not debit the buy account with its amount",
        ),
        (
            "UPDATE fx_transactions SET realised_fx_minor = 0",
            "7100 lines carry 10000, realised FX is 0",
        ),
        (
            f"DELETE FROM journal_lines WHERE journal_id = {FX_JOURNAL} "
            f"AND account_id = {gl_id('7100')}",
            "7100 lines carry 0, realised FX is 10000",
        ),
        (
            "DELETE FROM fx_transactions",
            "belongs to no FX transaction",
        ),
    ],
)
def test_fx_transaction_check_fails_on_any_deviation(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, FX_TRANSACTIONS, fragment)


def test_an_fx_transaction_with_no_difference_has_no_7100_line(session, corrupt):
    """Realised FX of 0 is consistent with no 7100 line (a same-currency transfer)."""
    corrupt(
        f"DELETE FROM journal_lines WHERE journal_id = {FX_JOURNAL} "
        f"AND account_id = {gl_id('7100')}",
        "UPDATE fx_transactions SET realised_fx_minor = 0",
    )
    assert result_of(session, FX_TRANSACTIONS).status == PASS


# --- intercompany -----------------------------------------


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "UPDATE intercompany_transactions SET to_journal_id = NULL",
            "(receiving side) is posted but has no journal",
        ),
        (
            "UPDATE intercompany_transactions SET from_journal_id = NULL",
            "(sending side) is posted but has no journal",
        ),
        (
            f"UPDATE journal_headers SET status = 'pending_approval' WHERE id = {FROM_JOURNAL}",
            "(sending side) is posted but its journal",
        ),
        (
            f"UPDATE journal_headers SET status = 'pending_approval' WHERE id = {TO_JOURNAL}",
            "only one of its two journals is posted",
        ),
        (
            f"UPDATE journal_headers SET company_id = 1 WHERE id = {TO_JOURNAL}",
            "is of another company",
        ),
        (
            f"UPDATE journal_headers SET source = 'manual' WHERE id = {FROM_JOURNAL}",
            "journal IC-UK-2026-10-",
        ),
        (
            "UPDATE intercompany_transactions SET amount_minor = amount_minor + 1",
            "on the intercompany account, the record is 5000001 GBP",
        ),
        (
            f"UPDATE journal_lines SET transaction_amount_minor = 4000000 WHERE journal_id = "
            f"{TO_JOURNAL} AND account_id = {gl_id('2300')}",
            "carries 4000000 on the intercompany account",
        ),
        (
            f"UPDATE journal_lines SET transaction_amount_minor = 4000000 WHERE journal_id = "
            f"{FROM_JOURNAL} AND account_id = {gl_id('1300')}",
            "carries 4000000 on the intercompany account",
        ),
        (
            f"UPDATE journal_lines SET currency_code = 'EUR' WHERE journal_id = {FROM_JOURNAL} "
            f"AND account_id = {gl_id('1300')}",
            "on the intercompany account",
        ),
        (
            f"UPDATE journal_lines SET account_id = {gl_id('1200')} WHERE journal_id = "
            f"{FROM_JOURNAL} AND account_id = {gl_id('1300')}",
            "carries 0 on the intercompany account",
        ),
        (
            f"UPDATE journal_lines SET account_id = {gl_id('2900')} WHERE journal_id = "
            f"{TO_JOURNAL} AND account_id = {gl_id('2300')}",
            "carries 0 on the intercompany account",
        ),
        (
            f"UPDATE journal_lines SET side = 'Dr' WHERE journal_id = {TO_JOURNAL} "
            f"AND account_id = {gl_id('2300')}",
            "carries 0 on the intercompany account",
        ),
        (
            f"DELETE FROM journal_lines WHERE journal_id = {FROM_JOURNAL} "
            f"AND account_id = {gl_id('1010')}",
            "has no Cr on BA-UK-GBP-01",
        ),
        (
            f"UPDATE intercompany_transactions SET to_bank_account_id = {bank_id('BA-UK-GBP-02')}",
            "receiving bank account differs in company or currency",
        ),
        (
            "UPDATE intercompany_transactions SET from_bank_account_id = "
            f"{bank_id('BA-UK-EUR-01')}",
            "sending bank account differs in company or currency",
        ),
        (
            "UPDATE intercompany_transactions SET to_bank_account_id = 9999",
            "receiving bank account does not exist",
        ),
        ("DELETE FROM intercompany_transactions", "belongs to no intercompany record"),
    ],
)
def test_intercompany_check_fails_on_any_deviation(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, INTERCOMPANY, fragment)


def test_a_pending_intercompany_record_without_journals_is_fine(session, corrupt):
    corrupt(
        # the journals go first: the record names them in the subqueries
        f"DELETE FROM journal_headers WHERE id IN ({FROM_JOURNAL}, {TO_JOURNAL})",
        "UPDATE intercompany_transactions SET status = 'pending_approval', from_journal_id = NULL, "
        "to_journal_id = NULL, approved_by_user_id = NULL, approved_at = NULL",
    )
    result = result_of(session, INTERCOMPANY)
    assert result.status == PASS, result.failures


# --- settlement bank accounts -----------------------------------------


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "UPDATE payment_batches SET bank_account_code = '1020'",
            "payment batch PB-UK-2026-9001: bank_account_code 1020 is not the GL code 1010 "
            "of BA-UK-GBP-01",
        ),
        (
            "UPDATE customer_receipts SET bank_account_code = '1010'",
            "receipt RCT-UK-9001: bank_account_code 1010 is not the GL code 1020 of BA-UK-EUR-01",
        ),
        (
            f"UPDATE payment_batches SET bank_account_id = {bank_id('BA-EU-EUR-01')}",
            "payment batch PB-UK-2026-9001: bank account BA-EU-EUR-01 is of another company",
        ),
        (
            f"UPDATE customer_receipts SET bank_account_id = {bank_id('BA-EU-EUR-01')}, "
            "bank_account_code = '1020'",
            "receipt RCT-UK-9001: bank account BA-EU-EUR-01 is of another company",
        ),
        (
            "UPDATE customer_receipts SET bank_account_id = 9999",
            "receipt RCT-UK-9001: bank account 9999 does not exist",
        ),
        (
            f"UPDATE payment_batches SET bank_account_id = {bank_id('BA-UK-GBP-02')}",
            "bank_account_code 1010 is not the GL code 1011 of BA-UK-GBP-02",
        ),
    ],
)
def test_settlement_bank_account_check_fails_on_any_deviation(
    session, corrupt, statement, fragment
):
    corrupt(statement)
    assert_fails(session, SETTLEMENT, fragment)


# --- the whole report -----------------------------------------


def test_every_day5_integrity_check_appears_once_and_none_reports_pass_on_empty_data(fresh):
    names = [r.name for r in run_data_quality(fresh).results]
    for name in (*MASTER_CHECKS, *INTEGRITY_CHECKS):
        assert names.count(name) == 1
    assert not [
        r
        for r in run_data_quality(fresh).results
        if r.name in INTEGRITY_CHECKS and r.status == PASS
    ]
