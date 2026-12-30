"""Day 3 piece P1: the sub-ledger schema (migration 0003, second half).

Every CHECK, UNIQUE constraint and document-integrity trigger is exercised with a raw-SQL
violation (it must be refused with the constraint or trigger message) next to a valid row (it must
be accepted). The helpers below build valid rows with plain INSERTs, so nothing here depends on the
AP/AR engines that come in later pieces.
"""

from itertools import count

import gl_world
import pytest
from alembic import command
from gl_world import project_id
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from test_gl_migration_day3 import _seed_day2_database  # noqa: I001

from app.database.session import create_db_engine

world_template = gl_world.world_template
world = gl_world.world

NOW = "2026-11-16 09:00:00"
_numbers = count(1)

NEW_TABLES = {
    "exchange_rates",
    "suppliers",
    "customers",
    "contractors",
    "contractor_assignments",
    "purchase_orders",
    "purchase_order_lines",
    "goods_receipts",
    "goods_receipt_lines",
    "supplier_invoices",
    "supplier_invoice_lines",
    "supplier_credit_notes",
    "payment_batches",
    "supplier_payments",
    "payment_batch_lines",
    "customer_invoices",
    "customer_invoice_lines",
    "customer_receipts",
    "receipt_allocations",
    "timesheets",
    "timesheet_lines",
}
LEDGER_TRIGGER_FILTER = "(name LIKE 'trg_journal%' OR name LIKE 'trg_ledger%')"


# --- raw SQL helpers -----------------------------------------------------------------------


def ins(w, table: str, **values) -> int:
    columns = ", ".join(values)
    params = ", ".join(f":{name}" for name in values)
    result = w.session.execute(text(f"INSERT INTO {table} ({columns}) VALUES ({params})"), values)
    w.session.commit()
    return result.lastrowid


def run(w, sql: str, **params) -> None:
    w.session.execute(text(sql), params)
    w.session.commit()


def refused(w, sql: str, message: str, **params) -> None:
    with pytest.raises(IntegrityError, match=message):
        w.session.execute(text(sql), params)
    w.session.rollback()


def refused_insert(w, table: str, message: str, **values) -> None:
    columns = ", ".join(values)
    params = ", ".join(f":{name}" for name in values)
    refused(w, f"INSERT INTO {table} ({columns}) VALUES ({params})", message, **values)


def move(w, table: str, row_id: int, status: str, **columns) -> None:
    assignments = ", ".join(["status = :status", *[f"{name} = :{name}" for name in columns]])
    run(w, f"UPDATE {table} SET {assignments} WHERE id = :id", id=row_id, status=status, **columns)


def lookup(w, sql: str, **params) -> int:
    return w.session.scalar(text(sql), params)


def user(w, name: str) -> int:
    return w.user_ids[name]


def account(w, code: str) -> int:
    return lookup(w, "SELECT id FROM chart_of_accounts WHERE code = :c", c=code)


def party(w, table: str, code: str) -> int:
    return lookup(w, f"SELECT id FROM {table} WHERE code = :c", c=code)


def number(prefix: str) -> str:
    return f"{prefix}{next(_numbers):04d}"


# --- valid-row factories ---------------------------------------------------------------------


def make_journal(w) -> int:
    period = lookup(
        w,
        "SELECT id FROM financial_periods WHERE company_id = :c AND name = 'Nov 2026'",
        c=w.mcuk,
    )
    return ins(
        w,
        "journal_headers",
        company_id=w.mcuk,
        journal_type="standard",
        gl_date="2026-11-10",
        period_id=period,
        description="Document journal",
        currency_code="GBP",
        prepared_by_user_id=user(w, "hannah.doyle"),
        prepared_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )


def make_po(w, **over) -> int:
    values = {
        "company_id": w.mcuk,
        "po_number": number("PO-UK-2026-"),
        "supplier_id": party(w, "suppliers", "SUP-UK-TEST"),
        "order_date": "2026-10-01",
        "currency_code": "GBP",
        "total_minor": 62500,
        "status": "draft",
        "prepared_by_user_id": user(w, "hannah.doyle"),
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return ins(w, "purchase_orders", **{**values, **over})


def make_po_line(w, po_id: int, **over) -> int:
    values = {
        "purchase_order_id": po_id,
        "line_number": 1,
        "description": "Rebar",
        "account_id": account(w, "5100"),
        "project_id": project_id(w, "LCT"),
        "quantity_centi": 1000,
        "unit": "tonne",
        "unit_price_minor": 6250,
        "amount_minor": 62500,
    }
    return ins(w, "purchase_order_lines", **{**values, **over})


def approved_po(w) -> tuple[int, int]:
    po = make_po(w)
    line = make_po_line(w, po)
    move(w, "purchase_orders", po, "pending_approval")
    move(
        w,
        "purchase_orders",
        po,
        "approved",
        approved_by_user_id=user(w, "richard.ashworth"),
        approved_at=NOW,
    )
    return po, line


def make_invoice(w, **over) -> int:
    values = {
        "company_id": w.mcuk,
        "supplier_id": party(w, "suppliers", "SUP-UK-TEST"),
        "counterparty_code": "SUP-UK-TEST",
        "supplier_invoice_number": "INV 1",
        "normalised_number": number("INV"),
        "invoice_date": "2026-10-05",
        "due_date": "2026-11-04",
        "currency_code": "GBP",
        "exchange_rate": "1.0000",
        "total_minor": 62500,
        "functional_total_minor": 62500,
        "status": "draft",
        "prepared_by_user_id": user(w, "hannah.doyle"),
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return ins(w, "supplier_invoices", **{**values, **over})


def make_invoice_line(w, invoice_id: int, **over) -> int:
    values = {
        "supplier_invoice_id": invoice_id,
        "line_number": 1,
        "description": "Rebar",
        "account_id": account(w, "5100"),
        "project_id": project_id(w, "LCT"),
        "amount_minor": 62500,
        "functional_amount_minor": 62500,
    }
    return ins(w, "supplier_invoice_lines", **{**values, **over})


def approve_document(w, table: str, row_id: int, **over) -> None:
    move(w, table, row_id, "pending_approval")
    values = {
        "approved_by_user_id": user(w, "richard.ashworth"),
        "approved_at": NOW,
        "journal_id": make_journal(w),
    }
    move(w, table, row_id, "approved", **{**values, **over})


def approved_invoice(w, **over) -> int:
    invoice = make_invoice(w, **over)
    make_invoice_line(w, invoice)
    approve_document(w, "supplier_invoices", invoice)
    return invoice


def make_credit_note(w, invoice_id: int, **over) -> int:
    values = {
        "company_id": w.mcuk,
        "credit_note_number": "CN 1",
        "normalised_number": number("CN"),
        "supplier_id": party(w, "suppliers", "SUP-UK-TEST"),
        "counterparty_code": "SUP-UK-TEST",
        "supplier_invoice_id": invoice_id,
        "credit_note_date": "2026-10-20",
        "currency_code": "GBP",
        "exchange_rate": "1.0000",
        "amount_minor": 1000,
        "functional_amount_minor": 1000,
        "account_id": account(w, "5100"),
        "reason": "Damaged goods returned",
        "status": "draft",
        "prepared_by_user_id": user(w, "hannah.doyle"),
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return ins(w, "supplier_credit_notes", **{**values, **over})


def make_batch(w, **over) -> int:
    values = {
        "company_id": w.mcuk,
        "batch_number": number("PB-UK-2026-"),
        "payment_date": "2026-10-26",
        "bank_account_code": "1010",
        "bank_account_id": lookup(w, "SELECT id FROM bank_accounts WHERE code = 'BA-UK-GBP-01'"),
        "currency_code": "GBP",
        "status": "draft",
        "created_by_user_id": user(w, "hannah.doyle"),
        "created_at": NOW,
        "updated_at": NOW,
    }
    return ins(w, "payment_batches", **{**values, **over})


def make_payment(w, batch_id: int, **over) -> int:
    values = {
        "company_id": w.mcuk,
        "payment_batch_id": batch_id,
        "payment_number": number("PAY-UK-"),
        "supplier_id": party(w, "suppliers", "SUP-UK-TEST"),
        "counterparty_code": "SUP-UK-TEST",
        "currency_code": "GBP",
        "amount_minor": 62500,
        "payment_rate": "1.0000",
        "functional_paid_minor": 62500,
        "carrying_amount_minor": 62500,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return ins(w, "supplier_payments", **{**values, **over})


def make_customer_invoice(w, **over) -> int:
    values = {
        "company_id": w.mcuk,
        "invoice_number": number("INV-UK-"),
        "customer_id": party(w, "customers", "CUS-UK-TEST"),
        "project_id": project_id(w, "TIU"),
        "invoice_date": "2026-10-09",
        "due_date": "2026-11-08",
        "currency_code": "GBP",
        "exchange_rate": "1.0000",
        "gross_minor": 1_000_000,
        "retention_rate": "5.00",
        "retention_minor": 50_000,
        "amount_due_minor": 950_000,
        "functional_gross_minor": 1_000_000,
        "functional_retention_minor": 50_000,
        "functional_amount_due_minor": 950_000,
        "status": "draft",
        "prepared_by_user_id": user(w, "hannah.doyle"),
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return ins(w, "customer_invoices", **{**values, **over})


def make_customer_invoice_line(w, invoice_id: int, **over) -> int:
    values = {
        "customer_invoice_id": invoice_id,
        "line_number": 1,
        "description": "Application 7",
        "account_id": account(w, "4000"),
        "project_id": project_id(w, "TIU"),
        "amount_minor": 1_000_000,
        "functional_amount_minor": 1_000_000,
    }
    return ins(w, "customer_invoice_lines", **{**values, **over})


def make_receipt(w, **over) -> int:
    values = {
        "company_id": w.mcuk,
        "receipt_number": number("RCT-UK-"),
        "customer_id": party(w, "customers", "CUS-UK-TEST"),
        "receipt_date": "2026-10-30",
        "bank_account_id": lookup(w, "SELECT id FROM bank_accounts WHERE code = 'BA-UK-GBP-01'"),
        "currency_code": "GBP",
        "amount_minor": 950_000,
        "payer_reference": "THAMESIDE APP 7",
        "receipt_rate": "1.0000",
        "functional_amount_minor": 950_000,
        "status": "draft",
        "recorded_by_user_id": user(w, "hannah.doyle"),
        "recorded_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return ins(w, "customer_receipts", **{**values, **over})


def make_assignment(w, **over) -> int:
    values = {
        "company_id": w.mcuk,
        "assignment_number": number("ASG-UK-2026-"),
        "contractor_id": party(w, "contractors", "CON-UK-TEST"),
        "project_id": project_id(w, "LCT"),
        "description": "Site engineering",
        "start_date": "2026-09-01",
        "end_date": "2026-12-18",
        "hourly_rate_minor": 6250,
        "currency_code": "GBP",
        "approver_user_id": user(w, "james.holloway"),
        "created_at": NOW,
        "updated_at": NOW,
    }
    return ins(w, "contractor_assignments", **{**values, **over})


def make_timesheet(w, assignment_id: int, **over) -> int:
    values = {
        "company_id": w.mcuk,
        "timesheet_number": number("TS-UK-2026-"),
        "assignment_id": assignment_id,
        "period_start": "2026-09-28",
        "period_end": "2026-10-23",
        "submitted_date": "2026-10-23",
        "hours_submitted_centi": 16000,
        "recorded_by_user_id": user(w, "hannah.doyle"),
        "recorded_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return ins(w, "timesheets", **{**values, **over})


WEEKS = ("2026-09-28", "2026-10-05", "2026-10-12", "2026-10-19")


def timesheet_with_lines(w) -> tuple[int, list[int]]:
    timesheet = make_timesheet(w, make_assignment(w))
    lines = [
        ins(w, "timesheet_lines", timesheet_id=timesheet, week_start=week, hours_centi=4000)
        for week in WEEKS
    ]
    return timesheet, lines


# --- migration -------------------------------------------------------------------------------


def _triggers(database_url: str) -> set[str]:
    engine = create_db_engine(database_url)
    try:
        with engine.connect() as connection:
            return {
                name
                for (name,) in connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type = 'trigger'")
                )
            }
    finally:
        engine.dispose()


def _tables(database_url: str) -> set[str]:
    engine = create_db_engine(database_url)
    try:
        with engine.connect() as connection:
            return {
                name
                for (name,) in connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type = 'table'")
                )
            }
    finally:
        engine.dispose()


def test_a_populated_day2_database_upgrades_with_empty_day3_tables_and_downgrades_back(
    database_url, alembic_config
):
    command.upgrade(alembic_config, "0002_day2_general_ledger")
    _seed_day2_database(database_url)
    before = _tables(database_url)
    assert not NEW_TABLES & before

    command.upgrade(alembic_config, "head")
    tables = _tables(database_url)
    assert NEW_TABLES <= tables
    engine = create_db_engine(database_url)
    with engine.connect() as connection:
        for table in NEW_TABLES:
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table
        assert connection.execute(text("SELECT count(*) FROM journal_headers")).scalar() == 4
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()
    sub_ledger = {
        name
        for name in _triggers(database_url)
        if not name.startswith(("trg_journal", "trg_ledger", "trg_rec_", "trg_bank_"))
    }
    # 11 ledger triggers + these = 85 Day 3 triggers; head adds the 18 Day 4 banking triggers
    # (trg_rec_* and trg_bank_*, migration 0004 banking section) and the 29 Day 5 triggers
    # (migration 0005) and the 50 Day 6 triggers (migration 0006) and the 86 Day 7 triggers
    # (migration 0007) and the 47 Day 8 triggers (migration 0008) and the 59 Day 9 triggers
    # (migration 0009) = 374 in total, of which 74 + 29 + 50 + 82 + 47 + 58 are neither ledger nor
    # banking (the other 4 Day 7 triggers are the 2240 rule on journal_lines / ledger_entries, and
    # the Day 9 closed-period trigger is named trg_ledger_entries_period_open).
    assert len(sub_ledger) == 74 + 29 + 50 + 82 + 47 + 58

    command.downgrade(alembic_config, "0002_day2_general_ledger")
    assert _tables(database_url) == before
    assert len(_triggers(database_url)) == 7
    command.upgrade(alembic_config, "head")
    assert NEW_TABLES <= _tables(database_url)


def test_downgrade_refuses_when_a_day3_table_holds_rows_and_changes_nothing(
    database_url, alembic_config
):
    command.upgrade(alembic_config, "head")
    engine = create_db_engine(database_url)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO currencies VALUES ('GBP', 'Pound', '£', 2, 1)"))
        connection.execute(text("INSERT INTO currencies VALUES ('EUR', 'Euro', 'E', 2, 1)"))
        connection.execute(
            text(
                "INSERT INTO exchange_rates (from_currency, to_currency, rate_date, rate, source, "
                "created_at) VALUES ('EUR', 'GBP', '2026-10-05', '0.8650', 'synthetic_bar', "
                "'2026-11-16 09:00:00')"
            )
        )
    engine.dispose()
    # The downgrade first steps back over 0004 (empty banking tables: their triggers go), then is
    # refused at 0003 because exchange_rates holds a row; everything of Day 3 is left as it was.
    command.downgrade(alembic_config, "0004_day4_banking_reconciliation")  # 0005: no Day 5 rows
    day3_triggers_before = {
        name for name in _triggers(database_url) if not name.startswith(("trg_rec_", "trg_bank_"))
    }
    with pytest.raises(RuntimeError, match="exchange_rates: 1"):
        command.downgrade(alembic_config, "0002_day2_general_ledger")
    assert NEW_TABLES <= _tables(database_url)
    assert _triggers(database_url) == day3_triggers_before


def test_the_models_and_the_migration_agree_alembic_check_finds_no_drift(
    database_url, alembic_config
):
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)


# --- reference and party tables ------------------------------------------------------------


def _supplier(**over):
    values = {
        "code": "SUP-UK-NEW",
        "name": "New supplier",
        "country_code": "GB",
        "currency_code": "GBP",
        "payment_terms_days": 30,
        "supplier_type": "materials",
        "created_at": NOW,
        "updated_at": NOW,
    }
    return {**values, **over}


def test_a_valid_supplier_is_accepted_and_party_codes_are_unique_group_wide(world):
    ins(world, "suppliers", company_id=world.mcuk, **_supplier())
    # The same code in another company is a duplicate: codes are unique group-wide.
    refused_insert(
        world,
        "suppliers",
        "UNIQUE constraint failed: suppliers.code",
        company_id=world.company_ids["MIEG"],
        **_supplier(name="Other name"),
    )
    refused_insert(
        world,
        "suppliers",
        "UNIQUE constraint failed: suppliers.company_id, suppliers.name",
        company_id=world.mcuk,
        **_supplier(code="SUP-UK-OTHER"),
    )


@pytest.mark.parametrize(
    "code",
    ["SUP-NL-RHEIN", "SUP-UK-AB", "SUP-GB-ABCDEFGHIJKL", "SUP-FR-A1B2"],
)
def test_valid_supplier_codes_are_accepted(world, code):
    ins(world, "suppliers", company_id=world.mcuk, **_supplier(code=code, name=f"S {code}"))


@pytest.mark.parametrize(
    "code",
    [
        "SUP-UK-A",  # suffix too short
        "SUP-UK-ABCDEFGHIJKLM",  # suffix too long
        "SUP-UK-abc",  # lower case
        "SUP-UK-A-B",  # extra hyphen
        "SUP-U-ABC",  # one-letter country
        "SUP-UKA-BC",  # three-letter country
        "CUS-UK-ABC",  # wrong prefix for a supplier
        "SUP-UK-AB C",  # space
        "SUP-12-ABC",  # digits as country
    ],
)
def test_invalid_supplier_codes_are_refused(world, code):
    refused_insert(
        world,
        "suppliers",
        "ck_suppliers_code_format",
        company_id=world.mcuk,
        **_supplier(code=code),
    )


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"payment_terms_days": 181}, "ck_suppliers_payment_terms_range"),
        ({"payment_terms_days": -1}, "ck_suppliers_payment_terms_range"),
        ({"supplier_type": "friend"}, "ck_suppliers_supplier_type_values"),
        ({"currency_code": "XXX"}, "FOREIGN KEY constraint failed"),
    ],
)
def test_supplier_checks(world, changes, constraint):
    refused_insert(world, "suppliers", constraint, company_id=world.mcuk, **_supplier(**changes))


def test_customer_and_contractor_checks(world):
    customer = {
        "company_id": world.mcuk,
        "code": "CUS-UK-NEW",
        "name": "New customer",
        "country_code": "GB",
        "currency_code": "GBP",
        "payment_terms_days": 30,
        "created_at": NOW,
        "updated_at": NOW,
    }
    ins(world, "customers", **customer, credit_limit_minor=0)
    refused_insert(
        world, "customers", "ck_customers_code_format", **{**customer, "code": "SUP-UK-NEW2"}
    )
    refused_insert(
        world,
        "customers",
        "ck_customers_credit_limit",
        **{**customer, "code": "CUS-UK-NEW2", "name": "C2", "credit_limit_minor": -1},
    )
    contractor = {
        "company_id": world.mcuk,
        "code": "CON-UK-NEW",
        "name": "New contractor",
        "engagement_type": "umbrella",
        "currency_code": "GBP",
        "payment_terms_days": 14,
        "created_at": NOW,
        "updated_at": NOW,
    }
    ins(world, "contractors", **contractor)
    refused_insert(world, "contractors", "UNIQUE constraint failed: contractors.code", **contractor)
    refused_insert(
        world,
        "contractors",
        "ck_contractors_engagement_values",
        **{**contractor, "code": "CON-UK-NEW2", "engagement_type": "employee"},
    )
    refused_insert(
        world, "contractors", "ck_contractors_code_format", **{**contractor, "code": "CON-UK-N"}
    )


def test_assignment_checks(world):
    make_assignment(world)
    refused_insert(
        world,
        "contractor_assignments",
        "ck_contractor_assignments_end_after_start",
        **_assignment_values(world, start_date="2026-12-19", end_date="2026-12-18"),
    )
    refused_insert(
        world,
        "contractor_assignments",
        "ck_contractor_assignments_hourly_rate_positive",
        **_assignment_values(world, hourly_rate_minor=0),
    )
    refused_insert(
        world,
        "contractor_assignments",
        "ck_contractor_assignments_status_values",
        **_assignment_values(world, status="paused"),
    )
    number_in_use = lookup(world, "SELECT assignment_number FROM contractor_assignments")
    refused_insert(
        world,
        "contractor_assignments",
        "UNIQUE constraint failed: contractor_assignments.assignment_number",
        **_assignment_values(world, assignment_number=number_in_use),
    )


def _assignment_values(w, **over):
    return {
        "company_id": w.mcuk,
        "assignment_number": number("ASG-UK-2026-"),
        "contractor_id": party(w, "contractors", "CON-UK-TEST"),
        "project_id": project_id(w, "LCT"),
        "description": "Site engineering",
        "start_date": "2026-09-01",
        "end_date": "2026-12-18",
        "hourly_rate_minor": 6250,
        "currency_code": "GBP",
        "approver_user_id": user(w, "james.holloway"),
        "created_at": NOW,
        "updated_at": NOW,
        **over,
    }


# --- exchange rates --------------------------------------------------------------------------


def _rate(**over):
    return {
        "from_currency": "EUR",
        "to_currency": "GBP",
        "rate_date": "2026-10-05",
        "rate": "0.8650",
        "rate_type": "daily",
        "source": "synthetic_bar",
        "created_at": NOW,
        **over,
    }


def test_an_exchange_rate_is_accepted_and_one_row_per_pair_and_date(world):
    ins(world, "exchange_rates", **_rate())
    refused_insert(world, "exchange_rates", "UNIQUE constraint failed", **_rate(rate="0.9000"))
    ins(world, "exchange_rates", **_rate(rate_date="2026-10-06", rate_type="closing"))
    ins(world, "exchange_rates", **_rate(from_currency="GBP", to_currency="EUR"))


@pytest.mark.parametrize(
    "rate",
    ["0.0000", "0.865", "0.86500", "-0.8650", "abc", "1,2000", "0.8650 ", ".8650", "1.2.3400"],
)
def test_a_rate_must_be_four_decimal_places_text_and_positive(world, rate):
    refused_insert(world, "exchange_rates", "ck_exchange_rates_rate_format", **_rate(rate=rate))


@pytest.mark.parametrize("rate", ["1.0000", "0.0001", "10.2345", "123.4560"])
def test_valid_rate_texts_are_accepted(world, rate):
    ins(world, "exchange_rates", **_rate(rate=rate))


def test_exchange_rate_pair_and_type_checks(world):
    refused_insert(
        world,
        "exchange_rates",
        "ck_exchange_rates_pair_differs",
        **_rate(from_currency="GBP", to_currency="GBP", rate="1.0000"),
    )
    refused_insert(
        world, "exchange_rates", "ck_exchange_rates_rate_type_values", **_rate(rate_type="spot")
    )
    refused_insert(world, "exchange_rates", "FOREIGN KEY", **_rate(from_currency="ZZZ"))


# --- purchase orders and goods receipts ----------------------------------------------------------


def test_valid_purchase_order_and_checks(world):
    po = make_po(world)
    make_po_line(world, po)
    refused_insert(
        world,
        "purchase_order_lines",
        "ck_purchase_order_lines_amount_matches",
        **_po_line_values(world, po, line_number=2, amount_minor=62501),
    )
    refused_insert(
        world,
        "purchase_order_lines",
        "ck_purchase_order_lines_unit_values",
        **_po_line_values(world, po, line_number=3, unit="box"),
    )
    refused_insert(
        world,
        "purchase_order_lines",
        "ck_purchase_order_lines_quantity_positive",
        **_po_line_values(world, po, line_number=4, quantity_centi=0, amount_minor=0),
    )
    refused_insert(
        world,
        "purchase_order_lines",
        "UNIQUE constraint failed: purchase_order_lines.purchase_order_id",
        **_po_line_values(world, po, line_number=1),
    )
    # HALF_UP in integer arithmetic: 0.01 x 50 = 0.5 minor units -> 1.
    make_po_line(world, po, line_number=5, quantity_centi=1, unit_price_minor=50, amount_minor=1)
    refused(
        world,
        "UPDATE purchase_orders SET status = 'open' WHERE id = :id",
        "ck_purchase_orders_status_values",
        id=po,
    )
    refused_insert(
        world,
        "purchase_orders",
        "UNIQUE constraint failed: purchase_orders.po_number",
        **_po_values(world, po_number=lookup(world, "SELECT po_number FROM purchase_orders")),
    )


def _po_values(w, **over):
    return {
        "company_id": w.mcuk,
        "po_number": number("PO-UK-2026-"),
        "supplier_id": party(w, "suppliers", "SUP-UK-TEST"),
        "order_date": "2026-10-01",
        "currency_code": "GBP",
        "total_minor": 0,
        "status": "draft",
        "prepared_by_user_id": user(w, "hannah.doyle"),
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
        **over,
    }


def _po_line_values(w, po_id, **over):
    return {
        "purchase_order_id": po_id,
        "line_number": 1,
        "description": "Rebar",
        "account_id": account(w, "5100"),
        "quantity_centi": 1000,
        "unit": "tonne",
        "unit_price_minor": 6250,
        "amount_minor": 62500,
        **over,
    }


def test_purchase_order_header_triggers(world):
    refused_insert(
        world,
        "purchase_orders",
        "can only be inserted as a draft",
        **_po_values(world, status="approved", approved_by_user_id=user(world, "richard.ashworth")),
    )
    other = world.company_ids["MIEG"]
    refused_insert(
        world,
        "purchase_orders",
        "party must belong to the document company",
        **_po_values(world, company_id=other),
    )
    # Submission needs a total equal to the sum of the lines.
    po = make_po(world, total_minor=0)
    refused(
        world,
        "UPDATE purchase_orders SET status = 'pending_approval' WHERE id = :id",
        "must equal the sum of the lines",
        id=po,
    )
    make_po_line(world, po)
    refused(
        world,
        "UPDATE purchase_orders SET status = 'pending_approval' WHERE id = :id",
        "must equal the sum of the lines",
        id=po,
    )
    run(world, "UPDATE purchase_orders SET total_minor = 62500 WHERE id = :id", id=po)
    move(world, "purchase_orders", po, "pending_approval")
    # The approver must differ from the preparer.
    refused(
        world,
        "UPDATE purchase_orders SET status = 'approved', approved_by_user_id = prepared_by_user_id "
        "WHERE id = :id",
        "ck_purchase_orders_approver_not_preparer",
        id=po,
    )
    refused(
        world,
        "UPDATE purchase_orders SET status = 'approved' WHERE id = :id",
        "ck_purchase_orders_approved_has_approver",
        id=po,
    )
    refused(
        world,
        "UPDATE purchase_orders SET status = 'rejected' WHERE id = :id",
        "ck_purchase_orders_rejected_has_reason",
        id=po,
    )


def test_purchase_order_lines_follow_the_draft_state_and_an_approved_order_is_frozen(world):
    po, line = approved_po(world)
    refused_insert(
        world,
        "purchase_order_lines",
        "can only be added while the parent document is a draft",
        **_po_line_values(world, po, line_number=9),
    )
    refused(
        world,
        "UPDATE purchase_order_lines SET description = 'x' WHERE id = :id",
        "can only be changed while the parent document is a draft",
        id=line,
    )
    refused(
        world,
        "DELETE FROM purchase_order_lines WHERE id = :id",
        "can only be deleted while the parent document is a draft",
        id=line,
    )
    for column, value in (
        ("total_minor", 1),
        ("order_date", "'2026-10-02'"),
        ("currency_code", "'EUR'"),
        ("supplier_id", party(world, "suppliers", "SUP-DE-TEST")),
        ("po_number", "'PO-UK-2026-9999'"),
    ):
        refused(
            world,
            f"UPDATE purchase_orders SET {column} = {value} WHERE id = :id",
            "an approved purchase order cannot be changed",
            id=po,
        )
    refused(world, "DELETE FROM purchase_orders WHERE id = :id", "only a draft", id=po)
    refused(
        world,
        "UPDATE purchase_orders SET status = 'draft' WHERE id = :id",
        "can only be closed or cancelled",
        id=po,
    )
    move(world, "purchase_orders", po, "closed", closed_at=NOW)
    refused(
        world,
        "UPDATE purchase_orders SET status = 'approved' WHERE id = :id",
        "can only be closed or cancelled",
        id=po,
    )


def test_a_draft_purchase_order_and_its_lines_can_be_changed_and_deleted(world):
    po = make_po(world)
    line = make_po_line(world, po)
    run(world, "UPDATE purchase_order_lines SET description = 'Rebar 16mm' WHERE id = :id", id=line)
    run(world, "DELETE FROM purchase_order_lines WHERE id = :id", id=line)
    run(world, "DELETE FROM purchase_orders WHERE id = :id", id=po)


def _grn(w, po_id, **over):
    values = {
        "company_id": w.mcuk,
        "grn_number": number("GRN-UK-2026-"),
        "purchase_order_id": po_id,
        "received_date": "2026-10-04",
        "received_by_user_id": user(w, "hannah.doyle"),
        "created_at": NOW,
        **over,
    }
    return values


def test_goods_receipts_need_an_approved_order_and_cannot_over_receive(world):
    draft_po = make_po(world)
    refused_insert(
        world,
        "goods_receipts",
        "needs an approved purchase order of the same company",
        **_grn(world, draft_po),
    )
    po, line = approved_po(world)
    refused_insert(
        world,
        "goods_receipts",
        "needs an approved purchase order of the same company",
        **_grn(world, po, company_id=world.company_ids["MIEG"]),
    )
    receipt = ins(world, "goods_receipts", **_grn(world, po))
    ins(
        world,
        "goods_receipt_lines",
        goods_receipt_id=receipt,
        purchase_order_line_id=line,
        quantity_received_centi=600,
    )
    second = ins(world, "goods_receipts", **_grn(world, po))
    refused_insert(
        world,
        "goods_receipt_lines",
        "received quantity cannot exceed the ordered quantity",
        goods_receipt_id=second,
        purchase_order_line_id=line,
        quantity_received_centi=401,
    )
    ins(
        world,
        "goods_receipt_lines",
        goods_receipt_id=second,
        purchase_order_line_id=line,
        quantity_received_centi=400,
    )
    refused_insert(
        world,
        "goods_receipt_lines",
        "ck_goods_receipt_lines_quantity_positive",
        goods_receipt_id=receipt,
        purchase_order_line_id=line,
        quantity_received_centi=0,
    )


def test_a_goods_receipt_line_must_belong_to_the_receipts_order(world):
    po, _ = approved_po(world)
    _, other_line = approved_po(world)
    receipt = ins(world, "goods_receipts", **_grn(world, po))
    refused_insert(
        world,
        "goods_receipt_lines",
        "must belong to a line of the receipt purchase order",
        goods_receipt_id=receipt,
        purchase_order_line_id=other_line,
        quantity_received_centi=100,
    )


def test_goods_receipts_and_their_lines_are_insert_only(world):
    po, line = approved_po(world)
    receipt = ins(world, "goods_receipts", **_grn(world, po))
    row = ins(
        world,
        "goods_receipt_lines",
        goods_receipt_id=receipt,
        purchase_order_line_id=line,
        quantity_received_centi=100,
    )
    refused(
        world,
        "UPDATE goods_receipt_lines SET quantity_received_centi = 50 WHERE id = :id",
        "update refused",
        id=row,
    )
    refused(world, "DELETE FROM goods_receipt_lines WHERE id = :id", "delete refused", id=row)
    refused(
        world, "UPDATE goods_receipts SET notes = 'x' WHERE id = :id", "update refused", id=receipt
    )
    refused(world, "DELETE FROM goods_receipts WHERE id = :id", "delete refused", id=receipt)
    refused_insert(
        world,
        "goods_receipt_lines",
        "UNIQUE constraint failed",
        goods_receipt_id=receipt,
        purchase_order_line_id=line,
        quantity_received_centi=100,
    )


# --- supplier invoices and credit notes ----------------------------------------------------------


def test_supplier_invoice_checks(world):
    make_invoice(world, normalised_number="ABC1")
    base = _invoice_values(world)
    refused_insert(
        world,
        "supplier_invoices",
        "UNIQUE constraint failed: supplier_invoices.company_id, supplier_invoices.counterparty_code, "  # noqa: E501
        "supplier_invoices.normalised_number",
        **{**base, "normalised_number": "ABC1"},
    )
    refused_insert(
        world,
        "supplier_invoices",
        "ck_supplier_invoices_exactly_one_party",
        **{**base, "contractor_id": party(world, "contractors", "CON-UK-TEST")},
    )
    no_party = {k: v for k, v in base.items() if k != "supplier_id"}
    refused_insert(
        world,
        "supplier_invoices",
        "counterparty must be a supplier or contractor of the document company",
        **no_party,
    )
    for changes, constraint in (
        (
            {"invoice_type": "self_billed"},
            "ck_supplier_invoices_self_bill_needs_contractor_timesheet",
        ),
        ({"invoice_type": "other"}, "ck_supplier_invoices_invoice_type_values"),
        ({"exchange_rate": "0.865"}, "ck_supplier_invoices_exchange_rate_format"),
        ({"total_minor": 0}, "ck_supplier_invoices_total_positive"),
        ({"due_date": "2026-10-04"}, "ck_supplier_invoices_due_after_invoice"),
        ({"match_status": "ok"}, "ck_supplier_invoices_match_status_values"),
    ):
        refused_insert(
            world,
            "supplier_invoices",
            constraint,
            **{**base, "normalised_number": number("Z"), **changes},
        )


def _invoice_values(w, **over):
    return {
        "company_id": w.mcuk,
        "supplier_id": party(w, "suppliers", "SUP-UK-TEST"),
        "counterparty_code": "SUP-UK-TEST",
        "supplier_invoice_number": "INV 1",
        "normalised_number": number("INV"),
        "invoice_date": "2026-10-05",
        "due_date": "2026-11-04",
        "currency_code": "GBP",
        "exchange_rate": "1.0000",
        "total_minor": 62500,
        "functional_total_minor": 62500,
        "prepared_by_user_id": user(w, "hannah.doyle"),
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
        **over,
    }


def test_a_self_billed_invoice_needs_a_contractor_and_a_timesheet_that_is_billed_once(world):
    timesheet, _ = timesheet_with_lines(world)
    contractor = party(world, "contractors", "CON-UK-TEST")
    self_bill = _invoice_values(
        world,
        invoice_type="self_billed",
        supplier_id=None,
        contractor_id=contractor,
        counterparty_code="CON-UK-TEST",
        timesheet_id=timesheet,
    )
    self_bill = {k: v for k, v in self_bill.items() if v is not None}
    ins(world, "supplier_invoices", **self_bill)
    refused_insert(
        world,
        "supplier_invoices",
        "UNIQUE constraint failed: supplier_invoices.timesheet_id",
        **{**self_bill, "normalised_number": number("SB")},
    )
    refused_insert(
        world,
        "supplier_invoices",
        "ck_supplier_invoices_standard_has_no_timesheet",
        **_invoice_values(world, timesheet_id=timesheet),
    )


def test_the_party_of_a_document_must_match_its_counterparty_code_and_company(world):
    refused_insert(
        world,
        "supplier_invoices",
        "counterparty must be a supplier or contractor of the document company",
        **_invoice_values(world, counterparty_code="SUP-DE-TEST"),
    )
    refused_insert(
        world,
        "supplier_invoices",
        "counterparty must be a supplier or contractor of the document company",
        **_invoice_values(world, company_id=world.company_ids["MIEG"]),
    )
    invoice = make_invoice(world)
    refused(
        world,
        "UPDATE supplier_invoices SET counterparty_code = 'SUP-DE-TEST' WHERE id = :id",
        "counterparty must be a supplier or contractor of the document company",
        id=invoice,
    )


def test_supplier_invoice_lines_follow_the_draft_state(world):
    invoice = make_invoice(world)
    line = make_invoice_line(world, invoice)
    refused_insert(
        world,
        "supplier_invoice_lines",
        "ck_supplier_invoice_lines_amount_matches",
        supplier_invoice_id=invoice,
        line_number=2,
        description="x",
        account_id=account(world, "5100"),
        quantity_centi=1000,
        unit_price_minor=6250,
        amount_minor=62499,
        functional_amount_minor=62499,
    )
    refused_insert(
        world,
        "supplier_invoice_lines",
        "ck_supplier_invoice_lines_quantity_with_price",
        supplier_invoice_id=invoice,
        line_number=3,
        description="x",
        account_id=account(world, "5100"),
        quantity_centi=1000,
        amount_minor=62500,
        functional_amount_minor=62500,
    )
    make_invoice_line(
        world,
        invoice,
        line_number=4,
        quantity_centi=1000,
        unit_price_minor=6250,
        purchase_order_line_id=None,
    )
    run(world, "UPDATE supplier_invoice_lines SET description = 'x' WHERE id = :id", id=line)
    run(world, "DELETE FROM supplier_invoice_lines WHERE line_number = 4")
    approved = approved_invoice(world)
    approved_line = lookup(
        world, "SELECT id FROM supplier_invoice_lines WHERE supplier_invoice_id = :i", i=approved
    )
    refused_insert(
        world,
        "supplier_invoice_lines",
        "can only be added while the parent document is a draft",
        supplier_invoice_id=approved,
        line_number=2,
        description="x",
        account_id=account(world, "5100"),
        amount_minor=1,
        functional_amount_minor=1,
    )
    refused(
        world,
        "UPDATE supplier_invoice_lines SET amount_minor = 1 WHERE id = :id",
        "draft",
        id=approved_line,
    )
    refused(world, "DELETE FROM supplier_invoice_lines WHERE id = :id", "draft", id=approved_line)


def test_a_supplier_invoice_total_must_match_its_lines_when_submitted(world):
    invoice = make_invoice(world, total_minor=70000, functional_total_minor=70000)
    make_invoice_line(world, invoice)
    refused(
        world,
        "UPDATE supplier_invoices SET status = 'pending_approval' WHERE id = :id",
        "must equal the sum of the lines",
        id=invoice,
    )
    run(world, "UPDATE supplier_invoices SET total_minor = 62500 WHERE id = :id", id=invoice)
    move(world, "supplier_invoices", invoice, "pending_approval")


def test_an_approved_supplier_invoice_is_frozen_needs_a_journal_and_a_second_user(world):
    invoice = make_invoice(world)
    make_invoice_line(world, invoice)
    move(world, "supplier_invoices", invoice, "pending_approval")
    refused(
        world,
        "UPDATE supplier_invoices SET status = 'approved', approved_by_user_id = prepared_by_user_id, "  # noqa: E501
        "journal_id = :j WHERE id = :id",
        "ck_supplier_invoices_approver_not_preparer",
        id=invoice,
        j=make_journal(world),
    )
    refused(
        world,
        "UPDATE supplier_invoices SET status = 'approved', approved_by_user_id = :a WHERE id = :id",
        "ck_supplier_invoices_approved_has_approver_and_journal",
        id=invoice,
        a=user(world, "richard.ashworth"),
    )
    journal = make_journal(world)
    move(
        world,
        "supplier_invoices",
        invoice,
        "approved",
        approved_by_user_id=user(world, "richard.ashworth"),
        approved_at=NOW,
        journal_id=journal,
    )
    for column, value in (
        ("total_minor", 1),
        ("functional_total_minor", 1),
        ("currency_code", "'EUR'"),
        ("exchange_rate", "'0.9000'"),
        ("invoice_date", "'2026-10-06'"),
        ("due_date", "'2026-12-01'"),
        ("journal_id", make_journal(world)),
        ("status", "'cancelled'"),
        ("approved_by_user_id", user(world, "james.holloway")),
    ):
        refused(
            world,
            f"UPDATE supplier_invoices SET {column} = {value} WHERE id = :id",
            "an approved supplier invoice cannot be changed",
            id=invoice,
        )
    refused(world, "DELETE FROM supplier_invoices WHERE id = :id", "only a draft", id=invoice)
    # The journal link is unique: one journal belongs to one document.
    other = make_invoice(world)
    make_invoice_line(world, other)
    move(world, "supplier_invoices", other, "pending_approval")
    refused(
        world,
        "UPDATE supplier_invoices SET status = 'approved', approved_by_user_id = :a, journal_id = :j "  # noqa: E501
        "WHERE id = :id",
        "UNIQUE constraint failed: supplier_invoices.journal_id",
        id=other,
        a=user(world, "richard.ashworth"),
        j=journal,
    )
    # updated_at may still move (nothing else changed).
    run(
        world,
        "UPDATE supplier_invoices SET updated_at = '2026-11-17 09:00:00' WHERE id = :id",
        id=invoice,
    )


def test_a_rejected_supplier_invoice_needs_a_reason(world):
    invoice = make_invoice(world)
    refused(
        world,
        "UPDATE supplier_invoices SET status = 'rejected' WHERE id = :id",
        "ck_supplier_invoices_rejected_has_reason",
        id=invoice,
    )
    refused(
        world,
        "UPDATE supplier_invoices SET status = 'paid' WHERE id = :id",
        "ck_supplier_invoices_status_values",
        id=invoice,
    )
    move(world, "supplier_invoices", invoice, "rejected", rejection_reason="Wrong supplier")


def test_supplier_invoice_header_cannot_be_inserted_past_draft(world):
    refused_insert(
        world,
        "supplier_invoices",
        "can only be inserted as a draft",
        **_invoice_values(world, status="approved"),
    )


def test_supplier_credit_notes(world):
    invoice = approved_invoice(world)
    credit = make_credit_note(world, invoice)
    base = {
        "company_id": world.mcuk,
        "credit_note_number": "CN 2",
        "normalised_number": number("CN"),
        "supplier_id": party(world, "suppliers", "SUP-UK-TEST"),
        "counterparty_code": "SUP-UK-TEST",
        "supplier_invoice_id": invoice,
        "credit_note_date": "2026-10-21",
        "currency_code": "GBP",
        "exchange_rate": "1.0000",
        "amount_minor": 500,
        "functional_amount_minor": 500,
        "account_id": account(world, "5100"),
        "reason": "Short delivery",
        "prepared_by_user_id": user(world, "hannah.doyle"),
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    ins(world, "supplier_credit_notes", **base)
    refused_insert(
        world,
        "supplier_credit_notes",
        "UNIQUE constraint failed",
        **{
            **base,
            "normalised_number": lookup(
                world, "SELECT normalised_number FROM supplier_credit_notes WHERE id = :i", i=credit
            ),
        },
    )
    for changes, constraint in (
        ({"amount_minor": 0}, "ck_supplier_credit_notes_amount_positive"),
        ({"contractor_id": party(world, "contractors", "CON-UK-TEST")}, "exactly_one_party"),
        ({"exchange_rate": "x"}, "ck_supplier_credit_notes_exchange_rate_format"),
        ({"status": "approved"}, "can only be inserted as a draft"),
    ):
        refused_insert(
            world,
            "supplier_credit_notes",
            constraint,
            **{**base, "normalised_number": number("CN"), **changes},
        )
    approve_document(world, "supplier_credit_notes", credit)
    refused(
        world,
        "UPDATE supplier_credit_notes SET amount_minor = 1 WHERE id = :id",
        "an approved supplier credit note cannot be changed",
        id=credit,
    )
    refused(world, "DELETE FROM supplier_credit_notes WHERE id = :id", "only a draft", id=credit)
    other = make_credit_note(world, invoice)
    move(world, "supplier_credit_notes", other, "pending_approval")
    refused(
        world,
        "UPDATE supplier_credit_notes SET status = 'approved', approved_by_user_id = :a WHERE id = :id",  # noqa: E501
        "ck_supplier_credit_notes_approved_has_approver_and_journal",
        id=other,
        a=user(world, "richard.ashworth"),
    )
    refused(
        world,
        "UPDATE supplier_credit_notes SET status = 'approved', approved_by_user_id = prepared_by_user_id, "  # noqa: E501
        "journal_id = :j WHERE id = :id",
        "ck_supplier_credit_notes_approver_not_preparer",
        id=other,
        j=make_journal(world),
    )


# --- payment batches -----------------------------------------------------------------------------


def _ready_batch(w, **batch_over):
    invoice = approved_invoice(w)
    batch = make_batch(w, **batch_over)
    payment = make_payment(w, batch)
    line = ins(
        w,
        "payment_batch_lines",
        supplier_payment_id=payment,
        supplier_invoice_id=invoice,
        amount_minor=62500,
        carrying_minor=62500,
    )
    run(
        w,
        "UPDATE payment_batches SET total_functional_minor = 62500, payment_count = 1 WHERE id = :i",  # noqa: E501
        i=batch,
    )
    return batch, payment, invoice, line


def _approve_batch(w, batch):
    move(w, "payment_batches", batch, "pending_approval")
    move(
        w,
        "payment_batches",
        batch,
        "approved",
        approved_by_user_id=user(w, "richard.ashworth"),
        approved_at=NOW,
    )


def test_payment_batch_segregation_of_duties_is_a_database_check(world):
    batch, _, _, _ = _ready_batch(world)
    move(world, "payment_batches", batch, "pending_approval")
    creator, approver, releaser = (
        user(world, "hannah.doyle"),
        user(world, "richard.ashworth"),
        user(world, "james.holloway"),
    )
    refused(
        world,
        "UPDATE payment_batches SET status = 'approved', approved_by_user_id = :a WHERE id = :id",
        "ck_payment_batches_approver_not_creator",
        id=batch,
        a=creator,
    )
    move(world, "payment_batches", batch, "approved", approved_by_user_id=approver, approved_at=NOW)
    for releaser_id, constraint in (
        (creator, "releaser_not_creator"),
        (approver, "releaser_not_approver"),
    ):
        refused(
            world,
            "UPDATE payment_batches SET status = 'released', released_by_user_id = :r, released_at = :t "  # noqa: E501
            "WHERE id = :id",
            f"ck_payment_batches_{constraint}",
            id=batch,
            r=releaser_id,
            t=NOW,
        )
    refused(
        world,
        "UPDATE payment_batches SET status = 'released' WHERE id = :id",
        "ck_payment_batches_released_has_releaser",
        id=batch,
    )
    move(world, "payment_batches", batch, "released", released_by_user_id=releaser, released_at=NOW)


def test_payment_batch_checks_and_totals_on_submission(world):
    refused_insert(
        world,
        "payment_batches",
        "bank_account_code must be the GL code of the bank account",  # Day 5 replaced the CHECK
        company_id=world.mcuk,
        batch_number=number("PB-UK-2026-"),
        payment_date="2026-10-26",
        bank_account_code="1020",
        bank_account_id=lookup(world, "SELECT id FROM bank_accounts WHERE code = 'BA-UK-GBP-01'"),
        currency_code="GBP",
        created_by_user_id=user(world, "hannah.doyle"),
        created_at=NOW,
        updated_at=NOW,
    )
    batch, payment, _, _ = _ready_batch(world)
    run(world, "UPDATE payment_batches SET total_functional_minor = 1 WHERE id = :i", i=batch)
    refused(
        world,
        "UPDATE payment_batches SET status = 'pending_approval' WHERE id = :id",
        "must equal the sum of the lines",
        id=batch,
    )
    run(
        world,
        "UPDATE payment_batches SET total_functional_minor = 62500, payment_count = 2 WHERE id = :i",  # noqa: E501
        i=batch,
    )
    refused(
        world,
        "UPDATE payment_batches SET status = 'pending_approval' WHERE id = :id",
        "payment count must equal the number of payments",
        id=batch,
    )
    refused_insert(
        world,
        "payment_batches",
        "can only be inserted as a draft",
        company_id=world.mcuk,
        batch_number=number("PB-UK-2026-"),
        payment_date="2026-10-26",
        bank_account_id=lookup(world, "SELECT id FROM bank_accounts WHERE code = 'BA-UK-GBP-01'"),
        currency_code="GBP",
        status="approved",
        created_by_user_id=user(world, "hannah.doyle"),
        created_at=NOW,
        updated_at=NOW,
    )


def test_one_payment_per_counterparty_in_a_batch_and_payment_checks(world):
    batch, _, _, _ = _ready_batch(world)
    refused_insert(
        world,
        "supplier_payments",
        "UNIQUE constraint failed: supplier_payments.payment_batch_id, supplier_payments.counterparty_code",  # noqa: E501
        **_payment_values(world, batch),
    )
    for changes, constraint in (
        ({"counterparty_code": "SUP-DE-TEST"}, "counterparty must be a supplier or contractor"),
        ({"payment_rate": "1"}, "ck_supplier_payments_payment_rate_format"),
        ({"amount_minor": 0}, "ck_supplier_payments_amount_positive"),
        ({"contractor_id": party(world, "contractors", "CON-UK-TEST")}, "exactly_one_party"),
    ):
        other = make_batch(world)
        refused_insert(
            world, "supplier_payments", constraint, **_payment_values(world, other, **changes)
        )


def _payment_values(w, batch_id, **over):
    return {
        "company_id": w.mcuk,
        "payment_batch_id": batch_id,
        "payment_number": number("PAY-UK-"),
        "supplier_id": party(w, "suppliers", "SUP-UK-TEST"),
        "counterparty_code": "SUP-UK-TEST",
        "currency_code": "GBP",
        "amount_minor": 62500,
        "payment_rate": "1.0000",
        "functional_paid_minor": 62500,
        "carrying_amount_minor": 62500,
        "created_at": NOW,
        "updated_at": NOW,
        **over,
    }


def test_payments_and_batch_lines_change_only_while_the_batch_is_a_draft(world):
    batch, payment, invoice, line = _ready_batch(world)
    run(world, "UPDATE supplier_payments SET amount_minor = 62500 WHERE id = :id", id=payment)
    _approve_batch(world, batch)
    refused(
        world,
        "UPDATE supplier_payments SET amount_minor = 1 WHERE id = :id",
        "supplier payments can only be changed while the parent document is a draft",
        id=payment,
    )
    refused(world, "DELETE FROM supplier_payments WHERE id = :id", "draft", id=payment)
    refused(
        world,
        "UPDATE payment_batch_lines SET amount_minor = 1 WHERE id = :id",
        "payment batch lines can only be changed while the parent document is a draft",
        id=line,
    )
    refused(world, "DELETE FROM payment_batch_lines WHERE id = :id", "draft", id=line)
    refused_insert(
        world,
        "supplier_payments",
        "can only be added while the parent document is a draft",
        **_payment_values(world, batch, counterparty_code="SUP-UK-TEST"),
    )
    # At release the journal link may be set once, and nothing else may change.
    refused(
        world,
        "UPDATE supplier_payments SET journal_id = :j, functional_paid_minor = 1 WHERE id = :id",
        "can only be changed while the parent document is a draft",
        id=payment,
        j=make_journal(world),
    )
    journal = make_journal(world)
    run(world, "UPDATE supplier_payments SET journal_id = :j WHERE id = :id", id=payment, j=journal)
    refused(
        world,
        "UPDATE supplier_payments SET journal_id = :j WHERE id = :id",
        "can only be changed while the parent document is a draft",
        id=payment,
        j=make_journal(world),
    )
    move(
        world,
        "payment_batches",
        batch,
        "released",
        released_by_user_id=user(world, "james.holloway"),
        released_at=NOW,
    )
    for column, value in (
        ("total_functional_minor", 1),
        ("payment_date", "'2026-10-27'"),
        ("batch_number", "'PB-UK-2026-9999'"),
        ("status", "'approved'"),
    ):
        refused(
            world,
            f"UPDATE payment_batches SET {column} = {value} WHERE id = :id",
            "a released payment batch cannot be changed",
            id=batch,
        )
    refused(world, "DELETE FROM payment_batches WHERE id = :id", "only a draft", id=batch)
    refused(
        world,
        "UPDATE supplier_payments SET journal_id = NULL WHERE id = :id",
        "supplier payments can only be changed",
        id=payment,
    )
    assert (
        lookup(world, "SELECT journal_id FROM supplier_payments WHERE id = :i", i=payment)
        == journal
    )
    assert invoice


def test_a_payment_batch_line_names_exactly_one_document_and_one_live_batch(world):
    batch, payment, invoice, line = _ready_batch(world)
    refused_insert(
        world,
        "payment_batch_lines",
        "ck_payment_batch_lines_exactly_one_document",
        supplier_payment_id=payment,
        amount_minor=1,
        carrying_minor=1,
    )
    credit = make_credit_note(world, invoice)
    approve_document(world, "supplier_credit_notes", credit)
    fresh_invoice = approved_invoice(world)
    fresh_credit = make_credit_note(world, fresh_invoice)
    approve_document(world, "supplier_credit_notes", fresh_credit)
    refused_insert(
        world,
        "payment_batch_lines",
        "ck_payment_batch_lines_exactly_one_document",
        supplier_payment_id=payment,
        supplier_invoice_id=fresh_invoice,
        supplier_credit_note_id=fresh_credit,
        amount_minor=1,
        carrying_minor=1,
    )
    other_batch = make_batch(world)
    other_payment = make_payment(world, other_batch)
    refused_insert(
        world,
        "payment_batch_lines",
        "a document can be in one live payment batch only",
        supplier_payment_id=other_payment,
        supplier_invoice_id=invoice,
        amount_minor=62500,
        carrying_minor=62500,
    )
    # A credit note may join one live batch as well, but only one.
    ins(
        world,
        "payment_batch_lines",
        supplier_payment_id=payment,
        supplier_credit_note_id=credit,
        amount_minor=1000,
        carrying_minor=1000,
    )
    refused_insert(
        world,
        "payment_batch_lines",
        "a document can be in one live payment batch only",
        supplier_payment_id=other_payment,
        supplier_credit_note_id=credit,
        amount_minor=1000,
        carrying_minor=1000,
    )
    # Once the first batch is rejected the documents are free again.
    move(world, "payment_batches", batch, "rejected", rejection_reason="Wrong date")
    ins(
        world,
        "payment_batch_lines",
        supplier_payment_id=other_payment,
        supplier_invoice_id=invoice,
        amount_minor=62500,
        carrying_minor=62500,
    )


def test_a_payment_line_needs_an_approved_document_of_the_same_counterparty_and_currency(world):
    batch = make_batch(world)
    payment = make_payment(world, batch)
    draft_invoice = make_invoice(world)
    refused_insert(
        world,
        "payment_batch_lines",
        "needs an approved document of the payment counterparty and currency",
        supplier_payment_id=payment,
        supplier_invoice_id=draft_invoice,
        amount_minor=1,
        carrying_minor=1,
    )
    euro_invoice = approved_invoice(
        world,
        supplier_id=party(world, "suppliers", "SUP-DE-TEST"),
        counterparty_code="SUP-DE-TEST",
        currency_code="EUR",
        exchange_rate="0.8650",
    )
    refused_insert(
        world,
        "payment_batch_lines",
        "needs an approved document of the payment counterparty and currency",
        supplier_payment_id=payment,
        supplier_invoice_id=euro_invoice,
        amount_minor=62500,
        carrying_minor=54063,
    )


# --- customer invoices and receipts --------------------------------------------------------------


def test_customer_invoice_amount_due_equals_gross_less_retention(world):
    make_customer_invoice(world)
    base = _customer_invoice_values(world)
    refused_insert(
        world,
        "customer_invoices",
        "ck_customer_invoices_amount_due_equals_gross_less_retention",
        **{**base, "amount_due_minor": 950_001},
    )
    refused_insert(
        world,
        "customer_invoices",
        "ck_customer_invoices_retention_needs_project",
        **{k: v for k, v in base.items() if k != "project_id"},
    )
    no_retention = {
        **{k: v for k, v in base.items() if k != "project_id"},
        "retention_rate": "0",
        "retention_minor": 0,
        "amount_due_minor": 1_000_000,
        "functional_retention_minor": 0,
        "functional_amount_due_minor": 1_000_000,
    }
    ins(world, "customer_invoices", **no_retention)
    for changes, constraint in (
        ({"gross_minor": 0, "amount_due_minor": -50_000}, "ck_customer_invoices_gross_positive"),
        ({"exchange_rate": "1"}, "ck_customer_invoices_exchange_rate_format"),
        ({"due_date": "2026-10-08"}, "ck_customer_invoices_due_after_invoice"),
        (
            {
                "invoice_number": lookup(
                    world, "SELECT invoice_number FROM customer_invoices LIMIT 1"
                )
            },
            "UNIQUE constraint failed: customer_invoices.invoice_number",
        ),
        ({"status": "approved"}, "can only be inserted as a draft"),
        ({"company_id": world.company_ids["MIEG"]}, "party must belong to the document company"),
    ):
        refused_insert(
            world,
            "customer_invoices",
            constraint,
            **{
                **base,
                "invoice_number": changes.get("invoice_number", number("INV-UK-")),
                **changes,
            },
        )


def _customer_invoice_values(w, **over):
    return {
        "company_id": w.mcuk,
        "invoice_number": number("INV-UK-"),
        "customer_id": party(w, "customers", "CUS-UK-TEST"),
        "project_id": project_id(w, "TIU"),
        "invoice_date": "2026-10-09",
        "due_date": "2026-11-08",
        "currency_code": "GBP",
        "exchange_rate": "1.0000",
        "gross_minor": 1_000_000,
        "retention_rate": "5.00",
        "retention_minor": 50_000,
        "amount_due_minor": 950_000,
        "functional_gross_minor": 1_000_000,
        "functional_retention_minor": 50_000,
        "functional_amount_due_minor": 950_000,
        "prepared_by_user_id": user(w, "hannah.doyle"),
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
        **over,
    }


@pytest.mark.parametrize("rate", ["0", "5", "5.5", "5.00", "20", "20.00", "0.25"])
def test_valid_retention_rates_are_accepted(world, rate):
    make_customer_invoice(world, retention_rate=rate)


@pytest.mark.parametrize(
    "rate", ["", "-1", "20.01", "21", "5.005", "5.", ".5", "abc", "5%", "1.2.3"]
)
def test_invalid_retention_rates_are_refused(world, rate):
    refused_insert(
        world,
        "customer_invoices",
        "ck_customer_invoices_retention_rate_format",
        **_customer_invoice_values(world, retention_rate=rate),
    )


def test_customer_invoice_lines_totals_and_freezing(world):
    invoice = make_customer_invoice(world)
    refused(
        world,
        "UPDATE customer_invoices SET status = 'pending_approval' WHERE id = :id",
        "must equal the sum of the lines",
        id=invoice,
    )
    line = make_customer_invoice_line(world, invoice)
    refused_insert(
        world,
        "customer_invoice_lines",
        "UNIQUE constraint failed",
        customer_invoice_id=invoice,
        line_number=1,
        description="x",
        account_id=account(world, "4000"),
        project_id=project_id(world, "TIU"),
        amount_minor=1,
        functional_amount_minor=1,
    )
    approve_document(world, "customer_invoices", invoice)
    refused_insert(
        world,
        "customer_invoice_lines",
        "can only be added while the parent document is a draft",
        customer_invoice_id=invoice,
        line_number=2,
        description="x",
        account_id=account(world, "4000"),
        project_id=project_id(world, "TIU"),
        amount_minor=1,
        functional_amount_minor=1,
    )
    refused(
        world, "UPDATE customer_invoice_lines SET amount_minor = 5 WHERE id = :id", "draft", id=line
    )
    refused(world, "DELETE FROM customer_invoice_lines WHERE id = :id", "draft", id=line)
    for column, value in (
        ("gross_minor", 1),
        ("retention_minor", 0),
        ("amount_due_minor", 1),
        ("retention_rate", "'0'"),
        ("due_date", "'2026-12-01'"),
        ("customer_id", party(world, "customers", "CUS-UK-THAMES")),
        ("project_id", project_id(world, "LCT")),
    ):
        refused(
            world,
            f"UPDATE customer_invoices SET {column} = {value} WHERE id = :id",
            "an approved customer invoice cannot be changed",
            id=invoice,
        )
    refused(world, "DELETE FROM customer_invoices WHERE id = :id", "only a draft", id=invoice)


def test_customer_invoice_approver_must_differ_and_a_journal_is_required(world):
    invoice = make_customer_invoice(world)
    refused(
        world,
        "UPDATE customer_invoices SET status = 'closed' WHERE id = :id",
        "ck_customer_invoices_status_values",
        id=invoice,
    )
    make_customer_invoice_line(world, invoice)
    move(world, "customer_invoices", invoice, "pending_approval")
    refused(
        world,
        "UPDATE customer_invoices SET status = 'approved', approved_by_user_id = prepared_by_user_id, "  # noqa: E501
        "journal_id = :j WHERE id = :id",
        "ck_customer_invoices_approver_not_preparer",
        id=invoice,
        j=make_journal(world),
    )
    refused(
        world,
        "UPDATE customer_invoices SET status = 'approved', approved_by_user_id = :a WHERE id = :id",
        "ck_customer_invoices_approved_has_approver_and_journal",
        id=invoice,
        a=user(world, "richard.ashworth"),
    )


def test_customer_receipts_allocations_and_freezing(world):
    invoice = make_customer_invoice(world)
    make_customer_invoice_line(world, invoice)
    approve_document(world, "customer_invoices", invoice)
    receipt = make_receipt(world)
    refused(
        world,
        "UPDATE customer_receipts SET status = 'pending_approval' WHERE id = :id",
        "must equal the sum of the lines",
        id=receipt,
    )
    allocation = ins(
        world,
        "receipt_allocations",
        customer_receipt_id=receipt,
        customer_invoice_id=invoice,
        amount_minor=900_000,
        carrying_minor=900_000,
    )
    refused(
        world,
        "UPDATE customer_receipts SET status = 'pending_approval' WHERE id = :id",
        "must equal the sum of the lines",
        id=receipt,
    )
    run(
        world,
        "UPDATE receipt_allocations SET amount_minor = 950000, carrying_minor = 950000 WHERE id = :id",  # noqa: E501
        id=allocation,
    )
    refused_insert(
        world,
        "receipt_allocations",
        "UNIQUE constraint failed",
        customer_receipt_id=receipt,
        customer_invoice_id=invoice,
        amount_minor=1,
        carrying_minor=1,
    )
    move(world, "customer_receipts", receipt, "pending_approval")
    refused(
        world,
        "UPDATE customer_receipts SET status = 'approved', approved_by_user_id = recorded_by_user_id, "  # noqa: E501
        "journal_id = :j WHERE id = :id",
        "ck_customer_receipts_approver_not_recorder",
        id=receipt,
        j=make_journal(world),
    )
    refused(
        world,
        "UPDATE receipt_allocations SET amount_minor = 1 WHERE id = :id",
        "receipt allocations can only be changed while the parent document is a draft",
        id=allocation,
    )
    move(
        world,
        "customer_receipts",
        receipt,
        "approved",
        approved_by_user_id=user(world, "richard.ashworth"),
        approved_at=NOW,
        journal_id=make_journal(world),
    )
    for column, value in (
        ("amount_minor", 1),
        ("receipt_date", "'2026-10-31'"),
        ("realised_fx_minor", 5),
    ):
        refused(
            world,
            f"UPDATE customer_receipts SET {column} = {value} WHERE id = :id",
            "an approved customer receipt cannot be changed",
            id=receipt,
        )
    refused(world, "DELETE FROM receipt_allocations WHERE id = :id", "draft", id=allocation)
    refused(world, "DELETE FROM customer_receipts WHERE id = :id", "only a draft", id=receipt)


def test_customer_receipt_checks(world):
    base = {
        "company_id": world.mcuk,
        "receipt_number": number("RCT-UK-"),
        "customer_id": party(world, "customers", "CUS-UK-TEST"),
        "receipt_date": "2026-10-30",
        "bank_account_id": lookup(
            world, "SELECT id FROM bank_accounts WHERE code = 'BA-UK-GBP-01'"
        ),
        "currency_code": "GBP",
        "amount_minor": 1,
        "payer_reference": "REF",
        "receipt_rate": "1.0000",
        "functional_amount_minor": 1,
        "recorded_by_user_id": user(world, "hannah.doyle"),
        "recorded_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    for changes, constraint in (
        ({"amount_minor": 0}, "ck_customer_receipts_amount_positive"),
        ({"receipt_rate": "0.0000"}, "ck_customer_receipts_receipt_rate_format"),
        (
            {"bank_account_code": "1020"},
            "bank_account_code must be the GL code of the bank account",
        ),
        ({"status": "approved"}, "can only be inserted as a draft"),
        ({"payer_reference": None}, "NOT NULL constraint failed"),
    ):
        refused_insert(world, "customer_receipts", constraint, **{**base, **changes})
    ins(world, "customer_receipts", **base)
    refused_insert(world, "customer_receipts", "UNIQUE constraint failed", **base)


# --- timesheets ----------------------------------------------------------------------------------


def test_timesheet_lines_hours_never_change_and_approved_hours_only_while_submitted(world):
    timesheet, lines = timesheet_with_lines(world)
    refused(
        world,
        "UPDATE timesheet_lines SET hours_centi = 4100 WHERE id = :id",
        "submitted hours of a timesheet line never change",
        id=lines[0],
    )
    refused(
        world,
        "UPDATE timesheet_lines SET hours_approved_centi = 4001 WHERE id = :id",
        "ck_timesheet_lines_hours_approved_range",
        id=lines[0],
    )
    refused_insert(
        world,
        "timesheet_lines",
        "UNIQUE constraint failed",
        timesheet_id=timesheet,
        week_start=WEEKS[0],
        hours_centi=100,
    )
    refused_insert(
        world,
        "timesheet_lines",
        "ck_timesheet_lines_hours_positive",
        timesheet_id=timesheet,
        week_start="2026-10-26",
        hours_centi=0,
    )
    for line, approved in zip(lines, (4000, 4000, 2000, 4000), strict=True):
        run(
            world,
            "UPDATE timesheet_lines SET hours_approved_centi = :h WHERE id = :id",
            id=line,
            h=approved,
        )
    move(
        world,
        "timesheets",
        timesheet,
        "partially_approved",
        hours_approved_centi=14000,
        hours_disputed_centi=2000,
        dispute_reason="20 hours in week of 2026-10-12 not supported by site records",
        approved_by_user_id=user(world, "richard.ashworth"),
        approved_at=NOW,
    )
    refused(
        world,
        "UPDATE timesheet_lines SET hours_approved_centi = 4000 WHERE id = :id",
        "approved hours can only change while the timesheet is submitted",
        id=lines[2],
    )
    refused(
        world,
        "DELETE FROM timesheet_lines WHERE id = :id",
        "while the timesheet is submitted",
        id=lines[0],
    )
    refused_insert(
        world,
        "timesheet_lines",
        "while the timesheet is submitted",
        timesheet_id=timesheet,
        week_start="2026-10-26",
        hours_centi=100,
    )


def test_a_decided_timesheet_adds_up_has_a_reason_and_is_frozen(world):
    timesheet, lines = timesheet_with_lines(world)
    for line in lines:
        run(world, "UPDATE timesheet_lines SET hours_approved_centi = 3500 WHERE id = :id", id=line)
    approver = user(world, "richard.ashworth")
    decided = {
        "hours_approved_centi": 14000,
        "hours_disputed_centi": 2000,
        "dispute_reason": "Not supported by sign-in records",
        "approved_by_user_id": approver,
        "approved_at": NOW,
    }
    for changes, constraint in (
        ({"hours_disputed_centi": 1999}, "ck_timesheets_decided_hours_add_up"),
        ({"dispute_reason": None}, "ck_timesheets_dispute_reason_required"),
        ({"dispute_reason": "abc"}, "ck_timesheets_dispute_reason_required"),
        (
            {"approved_by_user_id": user(world, "hannah.doyle")},
            "ck_timesheets_approver_not_recorder",
        ),
        ({"approved_by_user_id": None}, "ck_timesheets_decided_hours_add_up"),
    ):
        columns = {**decided, **changes}
        assignments = ", ".join(f"{name} = :{name}" for name in columns)
        refused(
            world,
            f"UPDATE timesheets SET status = 'partially_approved', {assignments} WHERE id = :id",
            constraint,
            id=timesheet,
            **columns,
        )
    # Every line holds 3500, which makes 14000 approved hours in total, as the header says.
    move(world, "timesheets", timesheet, "partially_approved", **decided)
    for column, value in (
        ("hours_submitted_centi", 1),
        ("hours_approved_centi", 16000),
        ("period_end", "'2026-10-24'"),
        ("assignment_id", make_assignment(world)),
        ("dispute_reason", "'changed my mind'"),
        ("status", "'approved'"),
    ):
        refused(
            world,
            f"UPDATE timesheets SET {column} = {value} WHERE id = :id",
            "a decided timesheet cannot be changed",
            id=timesheet,
        )
    refused(
        world,
        "DELETE FROM timesheets WHERE id = :id",
        "decided timesheet cannot be deleted",
        id=timesheet,
    )


def test_a_timesheet_decision_must_match_its_lines(world):
    timesheet, lines = timesheet_with_lines(world)
    decision = {
        "hours_approved_centi": 16000,
        "hours_disputed_centi": 0,
        "approved_by_user_id": user(world, "richard.ashworth"),
        "approved_at": NOW,
    }
    columns = ", ".join(f"{name} = :{name}" for name in decision)
    sql = f"UPDATE timesheets SET status = 'approved', {columns} WHERE id = :id"
    refused(world, sql, "timesheet hours must equal the sum of its lines", id=timesheet, **decision)
    for line in lines:
        run(world, "UPDATE timesheet_lines SET hours_approved_centi = 4000 WHERE id = :id", id=line)
    run(world, "UPDATE timesheet_lines SET hours_approved_centi = 3999 WHERE id = :id", id=lines[0])
    refused(world, sql, "timesheet hours must equal the sum of its lines", id=timesheet, **decision)
    run(world, "UPDATE timesheet_lines SET hours_approved_centi = 4000 WHERE id = :id", id=lines[0])
    run(world, sql, id=timesheet, **decision)


def test_timesheet_status_rules(world):
    assignment = make_assignment(world)
    refused_insert(
        world,
        "timesheets",
        "a timesheet is recorded as submitted",
        company_id=world.mcuk,
        timesheet_number=number("TS-UK-2026-"),
        assignment_id=assignment,
        period_start="2026-09-28",
        period_end="2026-10-23",
        submitted_date="2026-10-23",
        hours_submitted_centi=16000,
        status="approved",
        hours_approved_centi=16000,
        hours_disputed_centi=0,
        approved_by_user_id=user(world, "richard.ashworth"),
        approved_at=NOW,
        recorded_by_user_id=user(world, "hannah.doyle"),
        recorded_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )
    base = {
        "company_id": world.mcuk,
        "timesheet_number": number("TS-UK-2026-"),
        "assignment_id": assignment,
        "period_start": "2026-09-28",
        "period_end": "2026-10-23",
        "submitted_date": "2026-10-23",
        "hours_submitted_centi": 16000,
        "recorded_by_user_id": user(world, "hannah.doyle"),
        "recorded_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    for changes, constraint in (
        ({"period_end": "2026-09-27"}, "ck_timesheets_period_order"),
        ({"hours_submitted_centi": 0}, "ck_timesheets_hours_submitted_positive"),
    ):
        refused_insert(world, "timesheets", constraint, **{**base, **changes})
    first = ins(world, "timesheets", **base)
    refused_insert(
        world,
        "timesheets",
        "UNIQUE constraint failed: timesheets.timesheet_number",
        **{**base, "assignment_id": assignment},
    )
    run(world, "DELETE FROM timesheets WHERE id = :id", id=first)  # still submitted: may go


def test_a_rejected_and_an_approved_timesheet_shapes(world):
    for status, approved, disputed, good in (
        ("approved", 16000, 0, True),
        ("approved", 15000, 1000, False),
        ("rejected", 0, 16000, True),
        ("rejected", 100, 15900, False),
        ("partially_approved", 0, 16000, False),
        ("partially_approved", 16000, 0, False),
        ("paid", 16000, 0, False),
    ):
        timesheet, lines = timesheet_with_lines(world)
        for line in lines:
            amount = approved // 4
            run(
                world,
                "UPDATE timesheet_lines SET hours_approved_centi = :h WHERE id = :id",
                id=line,
                h=amount,
            )
        columns = {
            "hours_approved_centi": approved,
            "hours_disputed_centi": disputed,
            "dispute_reason": "Insufficient evidence on site",
            "approved_by_user_id": user(world, "richard.ashworth"),
            "approved_at": NOW,
        }
        assignments = ", ".join(f"{name} = :{name}" for name in columns)
        sql = f"UPDATE timesheets SET status = :status, {assignments} WHERE id = :id"
        if good:
            run(world, sql, id=timesheet, status=status, **columns)
        else:
            refused(world, sql, "CHECK constraint failed", id=timesheet, status=status, **columns)


# --- the ledger and the old tables are unchanged --------------------------------------------------


def test_the_eleven_ledger_triggers_are_still_there_beside_the_sub_ledger_ones(world):
    total = lookup(world, "SELECT count(*) FROM sqlite_master WHERE type = 'trigger'")
    ledger = lookup(
        world,
        f"SELECT count(*) FROM sqlite_master WHERE type = 'trigger' AND {LEDGER_TRIGGER_FILTER}",
    )
    # + the four Day 7 2240-rule triggers (migration 0007) + the Day 9 closed-period trigger
    assert ledger == 11 + 4 + 1
    # 85 Day 3 triggers + the 18 Day 4 banking triggers of migration 0004 (trg_rec_*, trg_bank_*)
    # + the 29 Day 5 triggers of migration 0005 + the 50 Day 6 triggers of migration 0006
    # + the 86 Day 7 triggers of migration 0007 + the 47 Day 8 triggers of migration 0008
    # + the 59 Day 9 triggers of migration 0009.
    assert total == 85 + 18 + 29 + 50 + 86 + 47 + 59
