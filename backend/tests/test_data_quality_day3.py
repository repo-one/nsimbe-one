"""Day 3 data-quality checks: master data, and the sub-ledger integrity checks that are NOT
APPLICABLE on a fresh seed. The integrity checks are exercised on a seeded database into which the
bar's own journeys are written directly (documents as rows, journals through the ledger engine's
`post_subledger_journal`); every check is shown to PASS on that clean data and to FAIL on a
hand-made corruption.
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
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import (
    ChartOfAccount,
    Company,
    Contractor,
    ContractorAssignment,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    PaymentBatch,
    PaymentBatchLine,
    Project,
    ReceiptAllocation,
    Supplier,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierPayment,
    Timesheet,
    TimesheetLine,
    User,
)

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
APPROVED_AT = datetime(2026, 10, 7, 10, 0, 0)

PARTY_CODES = "Party codes valid and unique"
PARTY_ATTRIBUTES = "Party company and currency"
BAR_PARTIES = "Bar parties and assignment"
ASSIGNMENTS = "Contractor assignments"
RATES = "Exchange rates equal the bar"
GRANTS = "Permission grants"
PAYMENT_ALLOCATION = "Payment allocation"
AP_RECON = "AP sub-ledger to control account 2100"
AR_RECON = "AR sub-ledger to control account 1100"
RETENTION_RECON = "Retention held to control account 1110"
DOCUMENT_JOURNALS = "Document and journal traceability"
TIMESHEETS = "Timesheet hours identity"
JOURNAL_BALANCING = "Journal balancing"

SUBLEDGER_CHECKS = (
    PAYMENT_ALLOCATION,
    AP_RECON,
    AR_RECON,
    RETENTION_RECON,
    DOCUMENT_JOURNALS,
    TIMESHEETS,
    JOURNAL_BALANCING,
)
DOCUMENT_TABLES = (
    "supplier_invoices",
    "supplier_invoice_lines",
    "supplier_credit_notes",
    "payment_batches",
    "payment_batch_lines",
    "supplier_payments",
    "customer_invoices",
    "customer_invoice_lines",
    "customer_receipts",
    "receipt_allocations",
    "timesheets",
    "timesheet_lines",
    "purchase_orders",
    "purchase_order_lines",
    "goods_receipts",
    "goods_receipt_lines",
)


# --- building the bar journeys as rows ------------------------------------------------------------


def _drop_triggers(session: Session, only_tables: tuple[str, ...] | None = None) -> None:
    rows = session.execute(text("SELECT name, tbl_name FROM sqlite_master WHERE type='trigger'"))
    for name, table in rows.all():
        if only_tables is None or table in only_tables:
            session.execute(text(f'DROP TRIGGER "{name}"'))


class _Ctx:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.mcuk = session.scalar(select(Company.id).where(Company.code == "MCUK"))
        self.user = dict(session.execute(select(User.username, User.id)).all())
        self.project = dict(session.execute(select(Project.code, Project.id)).all())
        self.account = dict(session.execute(select(ChartOfAccount.code, ChartOfAccount.id)).all())

    def party(self, model, code):
        return self.session.scalars(select(model).where(model.code == code)).one()

    def journal(self, source, reference, gl_date, description, lines, prepared, approved, poster):
        return post_subledger_journal(
            self.session,
            company_id=self.mcuk,
            source=source,
            source_reference=reference,
            gl_date=gl_date,
            description=description,
            lines=lines,
            prepared_by_user_id=self.user[prepared],
            approved_by_user_id=self.user[approved],
            posted_by_user_id=self.user[poster],
        )


def _supplier_invoice(ctx, supplier_code, number, day, currency, rate, total, functional, account):
    session = ctx.session
    supplier = ctx.party(Supplier, supplier_code)
    journal = ctx.journal(
        "ap_invoice",
        number,
        day,
        f"Supplier invoice {number}",
        [
            SubledgerLine(account, "Dr", currency, total, rate, project_code="LCT"),
            SubledgerLine(
                "2100",
                "Cr",
                currency,
                total,
                rate,
                counterparty_type="supplier",
                counterparty_code=supplier_code,
                reference=number,
            ),
        ],
        "sophie.hartley",
        "james.holloway",
        "james.holloway",
    )
    invoice = SupplierInvoice(
        company_id=ctx.mcuk,
        invoice_type="standard",
        supplier_id=supplier.id,
        counterparty_code=supplier_code,
        supplier_invoice_number=number,
        normalised_number=number.replace("-", ""),
        invoice_date=day,
        due_date=date(2026, 11, 4),
        currency_code=currency,
        exchange_rate=rate,
        total_minor=total,
        functional_total_minor=functional,
        status="approved",
        prepared_by_user_id=ctx.user["sophie.hartley"],
        approved_by_user_id=ctx.user["james.holloway"],
        approved_at=APPROVED_AT,
        journal_id=journal.id,
    )
    session.add(invoice)
    session.flush()
    return invoice


def build_bar_documents(session: Session) -> None:
    """Scenario A (EUR invoice, paid with realised FX), a credit-noted GBP invoice, scenario B
    (partially approved timesheet and its self-bill) and scenario C (retention invoice, receipt)."""
    ctx = _Ctx(session)
    user = ctx.user
    # A: EUR 125,000.00 at 0.8650 = 108,125.00; paid at 0.8700 = 108,750.00; FX loss 625.00
    invoice_a = _supplier_invoice(
        ctx, "SUP-DE-RHEIN", "RB-2026-88213", date(2026, 10, 5), "EUR", "0.8650",
        12_500_000, 10_812_500, "5100",
    )  # fmt: skip
    pay_journal = ctx.journal(
        "ap_payment",
        "PAY-UK-3310",
        date(2026, 10, 26),
        "Payment PAY-UK-3310",
        [
            SubledgerLine(
                "2100", "Dr", "EUR", 12_500_000, "0.8650", functional_amount_minor=10_812_500,
                counterparty_type="supplier", counterparty_code="SUP-DE-RHEIN",
                reference="RB-2026-88213",
            ),
            SubledgerLine("7100", "Dr", "GBP", 62_500, "1.0000"),
            SubledgerLine("1010", "Cr", "GBP", 10_875_000, "1.0000", reference="PAY-UK-3310"),
        ],
        "sophie.hartley",
        "richard.ashworth",
        "harriet.lowe",
    )  # fmt: skip
    batch = PaymentBatch(
        company_id=ctx.mcuk,
        batch_number="PB-UK-2026-0001",
        payment_date=date(2026, 10, 26),
        currency_code="GBP",
        total_functional_minor=10_875_000,
        payment_count=1,
        status="released",
        created_by_user_id=user["sophie.hartley"],
        approved_by_user_id=user["richard.ashworth"],
        approved_at=APPROVED_AT,
        released_by_user_id=user["harriet.lowe"],
        released_at=APPROVED_AT,
    )
    session.add(batch)
    session.flush()
    payment = SupplierPayment(
        company_id=ctx.mcuk,
        payment_batch_id=batch.id,
        payment_number="PAY-UK-3310",
        supplier_id=invoice_a.supplier_id,
        counterparty_code="SUP-DE-RHEIN",
        currency_code="EUR",
        amount_minor=12_500_000,
        payment_rate="0.8700",
        functional_paid_minor=10_875_000,
        carrying_amount_minor=10_812_500,
        realised_fx_minor=-62_500,
        journal_id=pay_journal.id,
    )
    session.add(payment)
    session.flush()
    session.add(
        PaymentBatchLine(
            supplier_payment_id=payment.id,
            supplier_invoice_id=invoice_a.id,
            amount_minor=12_500_000,
            carrying_minor=10_812_500,
        )
    )
    # a GBP invoice, part-credited, still open
    invoice_k = _supplier_invoice(
        ctx, "SUP-UK-KESTR", "KS-1001", date(2026, 10, 6), "GBP", "1.0000",
        1_845_000, 1_845_000, "5200",
    )  # fmt: skip
    cn_journal = ctx.journal(
        "ap_credit_note",
        "KS-CN-01",
        date(2026, 10, 12),
        "Supplier credit note KS-CN-01",
        [
            SubledgerLine(
                "2100", "Dr", "GBP", 100_000, "1.0000", counterparty_type="supplier",
                counterparty_code="SUP-UK-KESTR", reference="KS-CN-01",
            ),
            SubledgerLine("5200", "Cr", "GBP", 100_000, "1.0000", project_code="LCT"),
        ],
        "sophie.hartley",
        "james.holloway",
        "james.holloway",
    )  # fmt: skip
    session.add(
        SupplierCreditNote(
            company_id=ctx.mcuk,
            credit_note_number="KS-CN-01",
            normalised_number="KSCN01",
            supplier_id=invoice_k.supplier_id,
            counterparty_code="SUP-UK-KESTR",
            supplier_invoice_id=invoice_k.id,
            credit_note_date=date(2026, 10, 12),
            currency_code="GBP",
            exchange_rate="1.0000",
            amount_minor=100_000,
            functional_amount_minor=100_000,
            account_id=ctx.account["5200"],
            project_id=ctx.project["LCT"],
            reason="Short delivery",
            status="approved",
            prepared_by_user_id=user["sophie.hartley"],
            approved_by_user_id=user["james.holloway"],
            approved_at=APPROVED_AT,
            journal_id=cn_journal.id,
        )
    )
    # B: 160 h submitted, 140 h approved, 20 h disputed, self-bill 140 x 62.50 = 8,750.00
    assignment = session.scalars(
        select(ContractorAssignment).where(
            ContractorAssignment.assignment_number == "ASG-UK-2026-031"
        )
    ).one()
    sheet = Timesheet(
        company_id=ctx.mcuk,
        timesheet_number="TS-UK-2026-0457",
        assignment_id=assignment.id,
        period_start=date(2026, 9, 28),
        period_end=date(2026, 10, 23),
        submitted_date=date(2026, 10, 23),
        hours_submitted_centi=16_000,
        hours_approved_centi=14_000,
        hours_disputed_centi=2_000,
        dispute_reason="20 hours in week of 2026-10-12 not supported by site sign-in records",
        status="partially_approved",
        recorded_by_user_id=user["hannah.doyle"],
        approved_by_user_id=user["michael.brennan"],
        approved_at=APPROVED_AT,
    )
    session.add(sheet)
    session.flush()
    for week, hours, approved in (
        (date(2026, 9, 28), 4_000, 4_000),
        (date(2026, 10, 5), 4_000, 4_000),
        (date(2026, 10, 12), 4_000, 2_000),
        (date(2026, 10, 19), 4_000, 4_000),
    ):
        session.add(
            TimesheetLine(
                timesheet_id=sheet.id,
                week_start=week,
                hours_centi=hours,
                hours_approved_centi=approved,
            )
        )
    contractor = ctx.party(Contractor, "CON-UK-OKAFOR")
    sb_journal = ctx.journal(
        "ap_invoice",
        "SB-UK-2026-0457",
        date(2026, 10, 26),
        "Approved timesheet TS-UK-2026-0457 / SB-UK-2026-0457",
        [
            SubledgerLine("5200", "Dr", "GBP", 875_000, "1.0000", project_code="LCT"),
            SubledgerLine(
                "2100", "Cr", "GBP", 875_000, "1.0000", counterparty_type="contractor",
                counterparty_code="CON-UK-OKAFOR", reference="SB-UK-2026-0457",
            ),
        ],
        "sophie.hartley",
        "james.holloway",
        "james.holloway",
    )  # fmt: skip
    session.add(
        SupplierInvoice(
            company_id=ctx.mcuk,
            invoice_type="self_billed",
            contractor_id=contractor.id,
            counterparty_code="CON-UK-OKAFOR",
            supplier_invoice_number="SB-UK-2026-0457",
            normalised_number="SBUK20260457",
            invoice_date=date(2026, 10, 26),
            due_date=date(2026, 11, 25),
            currency_code="GBP",
            exchange_rate="1.0000",
            total_minor=875_000,
            functional_total_minor=875_000,
            timesheet_id=sheet.id,
            status="approved",
            prepared_by_user_id=user["sophie.hartley"],
            approved_by_user_id=user["james.holloway"],
            approved_at=APPROVED_AT,
            journal_id=sb_journal.id,
        )
    )
    # C: GBP 500,000.00 less 5% retention 25,000.00; receipt of the amount due
    thames = ctx.party(Customer, "CUS-UK-THAMES")
    inv_journal = ctx.journal(
        "ar_invoice",
        "INV-UK-1195",
        date(2026, 10, 9),
        "Invoice INV-UK-1195",
        [
            SubledgerLine(
                "1100", "Dr", "GBP", 47_500_000, "1.0000", counterparty_type="customer",
                counterparty_code="CUS-UK-THAMES", reference="INV-UK-1195",
            ),
            SubledgerLine(
                "1110", "Dr", "GBP", 2_500_000, "1.0000", counterparty_type="customer",
                counterparty_code="CUS-UK-THAMES", project_code="TIU", reference="INV-UK-1195",
            ),
            SubledgerLine("4000", "Cr", "GBP", 50_000_000, "1.0000", project_code="TIU"),
        ],
        "emma.whitfield",
        "james.holloway",
        "james.holloway",
    )  # fmt: skip
    customer_invoice = CustomerInvoice(
        company_id=ctx.mcuk,
        invoice_number="INV-UK-1195",
        customer_id=thames.id,
        project_id=ctx.project["TIU"],
        invoice_date=date(2026, 10, 9),
        due_date=date(2026, 11, 8),
        currency_code="GBP",
        exchange_rate="1.0000",
        gross_minor=50_000_000,
        retention_rate="5",
        retention_minor=2_500_000,
        amount_due_minor=47_500_000,
        functional_gross_minor=50_000_000,
        functional_retention_minor=2_500_000,
        functional_amount_due_minor=47_500_000,
        status="approved",
        prepared_by_user_id=user["emma.whitfield"],
        approved_by_user_id=user["james.holloway"],
        approved_at=APPROVED_AT,
        journal_id=inv_journal.id,
    )
    session.add(customer_invoice)
    session.flush()
    rct_journal = ctx.journal(
        "ar_receipt",
        "RCT-UK-0001",
        date(2026, 10, 30),
        "Receipt RCT-UK-0001",
        [
            SubledgerLine("1010", "Dr", "GBP", 47_500_000, "1.0000", reference="RCT-UK-0001"),
            SubledgerLine(
                "1100", "Cr", "GBP", 47_500_000, "1.0000", counterparty_type="customer",
                counterparty_code="CUS-UK-THAMES", reference="INV-UK-1195",
            ),
        ],
        "emma.whitfield",
        "richard.ashworth",
        "richard.ashworth",
    )  # fmt: skip
    receipt = CustomerReceipt(
        company_id=ctx.mcuk,
        receipt_number="RCT-UK-0001",
        customer_id=thames.id,
        receipt_date=date(2026, 10, 30),
        currency_code="GBP",
        amount_minor=47_500_000,
        payer_reference="THAMESIDE PROPERTY APP 7",
        receipt_rate="1.0000",
        functional_amount_minor=47_500_000,
        carrying_amount_minor=47_500_000,
        status="approved",
        recorded_by_user_id=user["emma.whitfield"],
        approved_by_user_id=user["richard.ashworth"],
        approved_at=APPROVED_AT,
        journal_id=rct_journal.id,
    )
    session.add(receipt)
    session.flush()
    session.add(
        ReceiptAllocation(
            customer_receipt_id=receipt.id,
            customer_invoice_id=customer_invoice.id,
            amount_minor=47_500_000,
            carrying_minor=47_500_000,
        )
    )
    session.flush()


@pytest.fixture(scope="module")
def documents_template(tmp_path_factory) -> Path:
    """A seeded database holding the bar journeys; built once, copied for each test."""
    path = tmp_path_factory.mktemp("quality_day3") / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
        with SessionLocal(bind=engine) as session:
            _drop_triggers(session, DOCUMENT_TABLES)  # documents are inserted as approved rows
            build_bar_documents(session)
            session.commit()
    finally:
        engine.dispose()
    return path


@pytest.fixture
def db_path(documents_template, tmp_path) -> Path:
    return Path(shutil.copy(documents_template, tmp_path / "work.sqlite3"))


@pytest.fixture
def session(db_path):
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    with SessionLocal(bind=engine) as opened:
        yield opened
    engine.dispose()


@pytest.fixture
def corrupt(session, db_path):
    """Run raw SQL as a damaged database would allow: no triggers, no foreign keys, no checks."""

    def apply(*statements: str) -> None:
        connection = sqlite3.connect(db_path)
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
        session.rollback()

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


# --- the clean bar journeys pass every check ------------------------------------------------------


def test_bar_journeys_make_every_subledger_check_applicable_and_pass(session):
    report = run_data_quality(session)
    results = {r.name: r for r in report.results}
    for name in SUBLEDGER_CHECKS:
        assert results[name].status == PASS, (name, results[name].failures)
        assert results[name].checked > 0
    # only the checks that insist the seed itself created no transactions object to the documents
    assert {r.name for r in report.results if r.status == FAIL} == {
        "Record counts against plan",
        "General ledger starts empty",
        "Audit log empty after the seed",  # the bar journeys write audit rows
    }


def test_subledger_checks_are_not_applicable_on_a_fresh_seed(tmp_path):
    url = f"sqlite:///{(tmp_path / 'fresh.sqlite3').as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    finally:
        engine.dispose()
    by_name = {r.name: r for r in report.results}
    assert report.summary == "42 PASS, 0 FAIL, 30 NOT APPLICABLE"
    for name in SUBLEDGER_CHECKS:
        assert by_name[name].status == NOT_APPLICABLE and by_name[name].checked == 0


# --- master data checks fail on corruption --------------------------------------------------------


def test_party_codes_fail_on_an_invalid_code(session, corrupt):
    corrupt("UPDATE suppliers SET code = 'SUP-UKKESTR' WHERE code = 'SUP-UK-KESTR'")
    assert_fails(session, PARTY_CODES, "SUP-UKKESTR")


def test_party_codes_fail_on_a_code_of_the_wrong_type(session, corrupt):
    corrupt("UPDATE customers SET code = 'SUP-UK-THAMES' WHERE code = 'CUS-UK-THAMES'")
    assert_fails(session, PARTY_CODES, "is a supplier code; a customer code is required")


def test_party_codes_fail_on_a_code_shared_by_two_party_types(session, corrupt):
    corrupt("UPDATE contractors SET code = 'SUP-UK-APEX' WHERE code = 'CON-UK-OKAFOR'")
    assert_fails(session, PARTY_CODES, "SUP-UK-APEX is used by a supplier and a contractor")


def test_party_attributes_fail_on_a_currency_the_company_does_not_deal_in(session, corrupt):
    corrupt("UPDATE suppliers SET currency_code = 'AED' WHERE code = 'SUP-UK-APEX'")
    assert_fails(session, PARTY_ATTRIBUTES, "SUP-UK-APEX (MCUK) uses AED")


def test_party_attributes_fail_on_a_missing_currency_or_company(session, corrupt):
    corrupt(
        "UPDATE customers SET currency_code = 'XXX' WHERE code = 'CUS-UK-HARBR'",
        "UPDATE contractors SET company_id = 99 WHERE code = 'CON-UK-OKAFOR'",
    )
    assert_fails(
        session, PARTY_ATTRIBUTES, "currency 'XXX' does not exist", "belongs to no existing company"
    )


def test_party_attributes_fail_on_a_bad_country_code(session, corrupt):
    corrupt("UPDATE suppliers SET country_code = 'Germany' WHERE code = 'SUP-DE-RHEIN'")
    assert_fails(session, PARTY_ATTRIBUTES, "country 'Germany'")


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "DELETE FROM suppliers WHERE code = 'SUP-UK-KESTR'",
            "bar supplier SUP-UK-KESTR is missing",
        ),
        (
            "UPDATE suppliers SET name = 'Rheinstahl GmbH' WHERE code = 'SUP-DE-RHEIN'",
            "name is 'Rheinstahl GmbH'",
        ),
        (
            "UPDATE suppliers SET currency_code = 'GBP' WHERE code = 'SUP-DE-BAYRN'",
            "currency is 'GBP', expected 'EUR'",
        ),
        (
            "UPDATE customers SET payment_terms_days = 45 WHERE code = 'CUS-UK-THAMES'",
            "payment terms is 45, expected 30",
        ),
        (
            "UPDATE contractors SET engagement_type = 'umbrella' WHERE code = 'CON-UK-OKAFOR'",
            "engagement_type is 'umbrella'",
        ),
        (
            "UPDATE customers SET company_id = 2 WHERE code = 'CUS-NL-NOORD'",
            "company is 'MIEG', expected 'MCUK'",
        ),
        (
            "UPDATE contractor_assignments SET hourly_rate_minor = 6000 "
            "WHERE assignment_number = 'ASG-UK-2026-031'",
            "hourly_rate_minor is 6000, expected 6250",
        ),
        (
            "UPDATE contractor_assignments SET end_date = '2026-12-31' "
            "WHERE assignment_number = 'ASG-UK-2026-031'",
            "end_date is",
        ),
        (
            "DELETE FROM contractor_assignments WHERE assignment_number = 'ASG-UK-2026-031'",
            "bar assignment ASG-UK-2026-031 is missing",
        ),
    ],
)
def test_bar_parties_fail_on_a_changed_attribute(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, BAR_PARTIES, fragment)


def test_bar_assignment_fails_on_another_approver_or_project(session, corrupt):
    corrupt(
        "UPDATE contractor_assignments SET approver_user_id = "
        "(SELECT id FROM users WHERE username = 'rachel.stanton'), "
        "project_id = (SELECT id FROM projects WHERE code = 'TIU') "
        "WHERE assignment_number = 'ASG-UK-2026-031'"
    )
    assert_fails(session, BAR_PARTIES, "approver is 'rachel.stanton'", "project is 'TIU'")


def test_assignments_fail_for_a_contractor_without_one(session, corrupt):
    corrupt(
        "DELETE FROM contractor_assignments WHERE contractor_id = "
        "(SELECT id FROM contractors WHERE code = 'CON-UK-SHERID')"
    )
    assert_fails(session, ASSIGNMENTS, "contractor CON-UK-SHERID has no assignment")


def test_assignments_fail_for_a_project_of_another_company(session, corrupt):
    corrupt(
        "UPDATE contractor_assignments SET project_id = (SELECT id FROM projects WHERE code='FLC') "
        "WHERE assignment_number = 'ASG-UK-2026-031'"
    )
    assert_fails(session, ASSIGNMENTS, "project does not belong to the assignment's company")


def test_assignments_fail_for_an_approver_without_the_permission(session, corrupt):
    corrupt(
        "UPDATE contractor_assignments SET approver_user_id = "
        "(SELECT id FROM users WHERE username = 'sophie.hartley') "
        "WHERE assignment_number = 'ASG-UK-2026-031'"
    )
    assert_fails(
        session, ASSIGNMENTS, "approver sophie.hartley does not hold timesheets.approve in MCUK"
    )


def test_assignments_fail_for_an_approver_of_another_company(session, corrupt):
    corrupt(
        "UPDATE contractor_assignments SET approver_user_id = "
        "(SELECT id FROM users WHERE username = 'melanie.braun') "
        "WHERE assignment_number = 'ASG-UK-2026-031'"
    )
    assert_fails(session, ASSIGNMENTS, "approver melanie.braun does not hold timesheets.approve")


def test_assignments_fail_for_a_bad_number_or_a_contractor_of_another_company(session, corrupt):
    corrupt(
        "UPDATE contractor_assignments SET assignment_number = 'ASG-EU-2026-031' "
        "WHERE assignment_number = 'ASG-UK-2026-031'",
        "UPDATE contractors SET company_id = 2 WHERE code = 'CON-UK-SHERID'",
    )
    assert_fails(
        session,
        ASSIGNMENTS,
        "number is not ASG-UK-YYYY-NNN",
        "contractor CON-UK-SHERID is in another company",
    )


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        ("UPDATE exchange_rates SET rate = '0.8651' WHERE rate_date = '2026-10-05'", "0.8651"),
        ("DELETE FROM exchange_rates WHERE rate_date = '2026-10-28'", "2026-10-28 is missing"),
        (
            "UPDATE exchange_rates SET rate_type = 'daily' WHERE rate_date = '2026-10-31'",
            "'daily'",
        ),
        (
            "INSERT INTO exchange_rates (from_currency, to_currency, rate_date, rate, rate_type, "
            "source, created_at) VALUES ('USD', 'GBP', '2026-12-05', '0.7700', 'daily', "
            "'synthetic_bar', '2025-01-01')",
            "is not a bar rate",
        ),
        ("UPDATE exchange_rates SET source = 'ecb' WHERE rate_date = '2026-09-15'", "'ecb'"),
    ],
)
def test_exchange_rates_fail_when_they_differ_from_the_bar(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, RATES, fragment)


def test_day3_grants_fail_on_a_missing_or_extra_grant(session, corrupt):
    corrupt(
        "DELETE FROM role_permissions WHERE "
        "role_id = (SELECT id FROM roles WHERE code = 'AP_OFFICER') AND "
        "permission_id = (SELECT id FROM permissions WHERE code = 'ap.invoices.prepare')",
        "INSERT INTO role_permissions VALUES ((SELECT id FROM roles WHERE code = 'AUDITOR'), "
        "(SELECT id FROM permissions WHERE code = 'ap.payments.release'))",
    )
    assert_fails(session, GRANTS, "role AP_OFFICER", "ap.invoices.prepare", "ap.payments.release")


# --- sub-ledger integrity checks fail on corruption -----------------------------------------------


def test_payment_allocation_fails_when_a_payment_is_not_the_sum_of_its_lines(session, corrupt):
    corrupt("UPDATE supplier_payments SET amount_minor = amount_minor + 1")
    assert_fails(session, PAYMENT_ALLOCATION, "PAY-UK-3310: amount 12500001 but its lines net")


def test_payment_allocation_fails_when_carrying_is_not_the_sum_of_its_lines(session, corrupt):
    corrupt("UPDATE supplier_payments SET carrying_amount_minor = 1")
    assert_fails(session, PAYMENT_ALLOCATION, "PAY-UK-3310: carrying 1 but its lines net")


def test_payment_allocation_fails_when_an_invoice_is_over_settled(session, corrupt):
    corrupt(
        "UPDATE payment_batch_lines SET amount_minor = 13000000",
        "UPDATE supplier_payments SET amount_minor = 13000000",
    )
    assert_fails(session, PAYMENT_ALLOCATION, "is settled for 13000000, more than its 12500000")


def test_payment_allocation_fails_when_a_line_clears_another_suppliers_invoice(session, corrupt):
    corrupt(
        "UPDATE payment_batch_lines SET supplier_invoice_id = "
        "(SELECT id FROM supplier_invoices WHERE supplier_invoice_number = 'KS-1001')"
    )
    assert_fails(session, PAYMENT_ALLOCATION, "a line clears a document of another counterparty")


def test_payment_allocation_fails_when_a_receipt_is_not_the_sum_of_its_allocations(
    session, corrupt
):
    corrupt("UPDATE customer_receipts SET amount_minor = 47500001")
    assert_fails(session, PAYMENT_ALLOCATION, "RCT-UK-0001: amount 47500001 but allocations sum")


def test_payment_allocation_fails_when_a_customer_invoice_is_over_settled(session, corrupt):
    corrupt(
        "UPDATE receipt_allocations SET amount_minor = 48000000",
        "UPDATE customer_receipts SET amount_minor = 48000000",
    )
    assert_fails(session, PAYMENT_ALLOCATION, "more than its amount due 47500000")


def test_payment_allocation_fails_when_a_receipt_pays_another_customers_invoice(session, corrupt):
    corrupt(
        "UPDATE customer_receipts SET customer_id = "
        "(SELECT id FROM customers WHERE code = 'CUS-UK-HARBR')"
    )
    assert_fails(session, PAYMENT_ALLOCATION, "an allocation is to another customer's invoice")


def test_ap_reconciliation_fails_when_a_ledger_balance_differs(session, corrupt):
    corrupt(
        "UPDATE ledger_entries SET credit_minor = credit_minor + 100 WHERE id = "
        "(SELECT MIN(id) FROM ledger_entries WHERE counterparty_code = 'SUP-UK-KESTR' "
        "AND credit_minor > 0)"
    )
    assert_fails(session, AP_RECON, "MCUK SUP-UK-KESTR: sub-ledger 1745000 functional")


def test_ap_reconciliation_fails_when_an_invoice_amount_changes(session, corrupt):
    corrupt(
        "UPDATE supplier_invoices SET functional_total_minor = functional_total_minor + 1 "
        "WHERE counterparty_code = 'CON-UK-OKAFOR'"
    )
    assert_fails(session, AP_RECON, "MCUK CON-UK-OKAFOR")


def test_ap_reconciliation_fails_when_a_payment_line_carrying_is_wrong(session, corrupt):
    corrupt("UPDATE payment_batch_lines SET carrying_minor = carrying_minor - 5")
    assert_fails(session, AP_RECON, "SUP-DE-RHEIN")


def test_ap_reconciliation_fails_on_a_2100_balance_without_documents(session, corrupt):
    corrupt(
        "UPDATE supplier_credit_notes SET status = 'rejected', journal_id = NULL, "
        "rejection_reason = 'corrupted'"
    )
    assert_fails(session, AP_RECON, "SUP-UK-KESTR")


def test_ap_reconciliation_fails_on_a_posting_without_a_counterparty(session, corrupt):
    corrupt(
        "UPDATE ledger_entries SET counterparty_code = NULL, counterparty_type = NULL "
        "WHERE counterparty_code = 'SUP-UK-KESTR' AND credit_minor > 0"
    )
    assert_fails(session, AP_RECON, "(no counterparty)")


def test_ap_reconciliation_catches_a_transaction_currency_difference(session, corrupt):
    corrupt(
        "UPDATE ledger_entries SET transaction_amount_minor = transaction_amount_minor + 7 "
        "WHERE counterparty_code = 'SUP-DE-RHEIN' AND credit_minor > 0"
    )
    assert_fails(session, AP_RECON, "SUP-DE-RHEIN")


def test_ar_reconciliation_fails_when_the_invoice_amount_due_differs(session, corrupt):
    corrupt("UPDATE customer_invoices SET functional_amount_due_minor = 47500100")
    assert_fails(session, AR_RECON, "MCUK CUS-UK-THAMES")


def test_ar_reconciliation_fails_when_a_receipt_is_missing_from_the_sub_ledger(session, corrupt):
    corrupt("UPDATE customer_receipts SET status = 'pending_approval'")
    assert_fails(session, AR_RECON, "CUS-UK-THAMES")


def test_ar_reconciliation_fails_when_the_ledger_is_changed(session, corrupt):
    corrupt(
        "UPDATE ledger_entries SET debit_minor = debit_minor - 1 WHERE counterparty_code = "
        "'CUS-UK-THAMES' AND debit_minor = 47500000"
    )
    assert_fails(session, AR_RECON, "CUS-UK-THAMES")


def test_retention_reconciliation_fails_when_retention_differs_from_1110(session, corrupt):
    corrupt("UPDATE customer_invoices SET functional_retention_minor = 2400000")
    assert_fails(session, RETENTION_RECON, "CUS-UK-THAMES")


def test_retention_reconciliation_fails_when_1110_holds_retention_without_an_invoice(
    session, corrupt
):
    corrupt("UPDATE customer_invoices SET retention_minor = 0, functional_retention_minor = 0")
    assert_fails(session, RETENTION_RECON, "CUS-UK-THAMES")


def test_document_journals_fail_when_source_reference_is_not_the_document_number(session, corrupt):
    corrupt(
        "UPDATE journal_headers SET source_reference = 'WRONG-1' WHERE source_reference = 'KS-1001'"
    )
    assert_fails(session, DOCUMENT_JOURNALS, "source_reference is 'WRONG-1', expected 'KS-1001'")


def test_document_journals_fail_when_an_approved_document_has_no_journal(session, corrupt):
    corrupt("UPDATE customer_invoices SET journal_id = NULL")
    assert_fails(
        session,
        DOCUMENT_JOURNALS,
        "customer invoice INV-UK-1195 is approved but has no journal",
        "claimed by 0 documents",
    )


def test_document_journals_fail_when_the_journal_is_not_posted(session, corrupt):
    corrupt("UPDATE journal_headers SET status = 'approved' WHERE source = 'ar_receipt'")
    assert_fails(session, DOCUMENT_JOURNALS, "is approved")


def test_document_journals_fail_on_the_wrong_journal_source(session, corrupt):
    corrupt("UPDATE journal_headers SET source = 'ar_invoice' WHERE source = 'ar_receipt'")
    assert_fails(session, DOCUMENT_JOURNALS, "source is ar_invoice, expected ar_receipt")


def test_document_journals_fail_when_two_documents_claim_one_journal(session, corrupt):
    corrupt(
        "UPDATE supplier_credit_notes SET journal_id = "
        "(SELECT journal_id FROM supplier_invoices WHERE supplier_invoice_number = 'KS-1001')"
    )
    assert_fails(session, DOCUMENT_JOURNALS, "claimed by 2 documents")


def test_document_journals_fail_when_an_unapproved_document_has_a_journal(session, corrupt):
    corrupt("UPDATE supplier_credit_notes SET status = 'draft'")
    assert_fails(session, DOCUMENT_JOURNALS, "is not approved but has journal")


def test_document_journals_fail_when_a_payment_in_an_unreleased_batch_has_a_journal(
    session, corrupt
):
    corrupt("UPDATE payment_batches SET status = 'approved'")
    assert_fails(session, DOCUMENT_JOURNALS, "payment PAY-UK-3310 is not approved but has journal")


def test_document_journals_fail_for_a_journal_in_another_company(session, corrupt):
    corrupt("UPDATE journal_headers SET company_id = 2 WHERE source = 'ar_invoice'")
    assert_fails(session, DOCUMENT_JOURNALS, "is in another company")


def test_timesheet_hours_fail_when_lines_do_not_sum_to_the_submitted_hours(session, corrupt):
    corrupt("UPDATE timesheet_lines SET hours_centi = 4100 WHERE week_start = '2026-10-05'")
    assert_fails(session, TIMESHEETS, "lines sum 16100 but submitted 16000")


def test_timesheet_hours_fail_when_approved_plus_disputed_is_not_submitted(session, corrupt):
    corrupt("UPDATE timesheets SET hours_disputed_centi = 1000")
    assert_fails(session, TIMESHEETS, "approved 14000 + disputed 1000 != submitted 16000")


def test_timesheet_hours_fail_when_line_approvals_differ_from_the_header(session, corrupt):
    corrupt(
        "UPDATE timesheet_lines SET hours_approved_centi = 4000 WHERE week_start = '2026-10-12'"
    )
    assert_fails(session, TIMESHEETS, "line approved hours do not sum to 14000")


def test_timesheet_hours_fail_when_disputed_hours_have_no_reason(session, corrupt):
    corrupt("UPDATE timesheets SET dispute_reason = NULL")
    assert_fails(session, TIMESHEETS, "2000 disputed hours without a dispute reason")


def test_timesheet_hours_fail_when_the_status_disagrees_with_the_hours(session, corrupt):
    corrupt("UPDATE timesheets SET status = 'approved'")
    assert_fails(session, TIMESHEETS, "the hours imply partially_approved")


def test_timesheet_hours_fail_when_not_decided_by_the_named_approver(session, corrupt):
    corrupt(
        "UPDATE timesheets SET approved_by_user_id = "
        "(SELECT id FROM users WHERE username = 'rachel.stanton')"
    )
    assert_fails(session, TIMESHEETS, "not decided by the assignment's named approver")


def test_timesheet_hours_fail_when_the_approver_recorded_it(session, corrupt):
    corrupt("UPDATE timesheets SET recorded_by_user_id = approved_by_user_id")
    assert_fails(session, TIMESHEETS, "approved by the user who recorded it")


def test_timesheet_hours_fail_when_the_period_is_outside_the_assignment(session, corrupt):
    corrupt("UPDATE timesheets SET period_end = '2027-01-15'")
    assert_fails(session, TIMESHEETS, "period is outside the assignment dates")


def test_timesheet_hours_fail_when_the_self_bill_is_not_approved_hours_times_rate(session, corrupt):
    corrupt("UPDATE supplier_invoices SET total_minor = 1000000 WHERE invoice_type = 'self_billed'")
    assert_fails(
        session, TIMESHEETS, "self-bill SB-UK-2026-0457 is 1000000, approved hours x rate is 875000"
    )


def test_journal_balancing_fails_when_a_line_changes(session, corrupt):
    corrupt(
        "UPDATE journal_lines SET functional_amount_minor = functional_amount_minor + 1 "
        "WHERE id = (SELECT MIN(id) FROM journal_lines)"
    )
    assert_fails(session, JOURNAL_BALANCING, "debits", "header totals")


def test_journal_balancing_fails_when_a_ledger_entry_is_missing(session, corrupt):
    corrupt("DELETE FROM ledger_entries WHERE id = (SELECT MAX(id) FROM ledger_entries)")
    assert_fails(session, JOURNAL_BALANCING, "ledger entries")


def test_journal_balancing_fails_when_header_totals_differ(session, corrupt):
    corrupt("UPDATE journal_headers SET total_debit_minor = total_debit_minor + 1 WHERE id = 1")
    assert_fails(session, JOURNAL_BALANCING, "header totals")


# --- reset ----------------------------------------------------------------------------------------


def test_reset_wipes_the_day3_documents_and_journals_and_keeps_the_triggers(
    documents_template, tmp_path
):
    path = Path(shutil.copy(documents_template, tmp_path / "reset.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    try:
        with SessionLocal(bind=engine) as session:
            triggers_before = set(
                session.scalars(text("SELECT name FROM sqlite_master WHERE type='trigger'"))
            )
            assert session.scalar(text("SELECT count(*) FROM journal_headers")) > 0
            assert session.scalar(text("SELECT count(*) FROM supplier_invoices")) > 0
        report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=True)
        assert report.ok and report.summary == "42 PASS, 0 FAIL, 30 NOT APPLICABLE"
        with SessionLocal(bind=engine) as session:
            for table in (
                "journal_headers",
                "supplier_invoices",
                "customer_receipts",
                "timesheets",
            ):
                assert session.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table
            assert session.scalar(text("SELECT count(*) FROM suppliers")) == 180
            triggers_after = set(
                session.scalars(text("SELECT name FROM sqlite_master WHERE type='trigger'"))
            )
        assert triggers_after == triggers_before
        assert "trg_ledger_entries_no_update" in triggers_after
    finally:
        engine.dispose()
