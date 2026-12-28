"""Day 5 P1 schema: migration 0005 (upgrade from a populated Day 4 database, exact downgrade,
refusals), the rebuilt tables and every new CHECK, unique index and trigger with raw SQL.

Each refused statement runs in a savepoint and must name the constraint or trigger message it
breaks, next to a valid row that is accepted. Nothing here copies a bar figure.
"""

import importlib.util
import sqlite3
from datetime import date
from pathlib import Path

import bank_world
import gl_world
import pytest
from alembic import command
from conftest import make_alembic_config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.engines.banking.accounts import create_bank_account
from app.engines.ledger.subledger import (
    SubledgerLine,
    approve_and_post_subledger_journal,
    propose_subledger_journal,
)
from app.models import PaymentBatch

world_template = gl_world.world_template
world = gl_world.world
ap_template = bank_world.ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon

DAY4_HEAD = "0004_day4_banking_reconciliation"
HEAD = "0005_day5_fx_treasury"  # the migration these tests exercise (0006 sits on top of it)
DAY6_HEAD = "0006_day6_project_finance"
NOW = "2026-10-31 09:00:00"
MIGRATION = (
    Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0005_day5_fx_treasury.py"
)
NEW_TABLES = {
    "fx_revaluations",
    "fx_revaluation_lines",
    "contracts",
    "contract_milestones",
    "fx_transactions",
    "intercompany_transactions",
}
NEW_SOURCES = ("fx_revaluation", "fx_conversion", "intercompany")


def resolve(bw, overrides: dict) -> dict:
    """Replace the sentinel strings parametrised tests use for ids only known at run time."""
    names = {
        "MIEG": bw.company_ids["MIEG"],
        "PREPARER": bw.preparer,
        "APPROVER": bw.approver,
        "EU_BANK": bank_id(bw, "BA-EU-GBP-01"),
        "MCUK": bw.mcuk,
        "MCUK_BANK": bank_id(bw, "BA-UK-GBP-01"),
    }
    return {k: names.get(v, v) if isinstance(v, str) else v for k, v in overrides.items()}


def migration():
    spec = importlib.util.spec_from_file_location("migration_0005", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- helpers ---


def run(bw, sql, **params):
    return bw.session.execute(text(sql), params)


def scalar(bw, sql, **params):
    return run(bw, sql, **params).scalar()


def insert(bw, table, values):
    columns = ", ".join(values)
    marks = ", ".join(f":{c}" for c in values)
    return run(bw, f"INSERT INTO {table} ({columns}) VALUES ({marks})", **values)


def refuse(bw, sql_or_table, fragment, values=None, **params):
    with pytest.raises(DBAPIError) as raised:
        with bw.session.begin_nested():
            if values is not None:
                insert(bw, sql_or_table, values)
            else:
                run(bw, sql_or_table, **params)
    assert fragment in str(raised.value.orig), str(raised.value.orig)


def accept(bw, table, values):
    with bw.session.begin_nested():
        return insert(bw, table, values).lastrowid


def db_path(url: str) -> str:
    return make_url(url).database


def snapshot(url: str) -> dict:
    """Every table, index and trigger of the database: name -> (type, table, sql)."""
    connection = sqlite3.connect(db_path(url))
    try:
        return {
            name: (kind, tbl, sql)
            for kind, name, tbl, sql in connection.execute(
                "SELECT type, name, tbl_name, sql FROM sqlite_master "
                "WHERE name NOT LIKE 'sqlite_%' AND name <> 'alembic_version'"
            )
        }
    finally:
        connection.close()


def table_rows(url: str, table: str, columns: list[str] | None = None) -> list[tuple]:
    connection = sqlite3.connect(db_path(url))
    try:
        names = columns or [r[1] for r in connection.execute(f"PRAGMA table_info({table})")]
        rows = connection.execute(f"SELECT {', '.join(names)} FROM {table}").fetchall()
        return sorted(rows, key=repr)
    finally:
        connection.close()


def table_columns(url: str, table: str) -> list[str]:
    connection = sqlite3.connect(db_path(url))
    try:
        return [r[1] for r in connection.execute(f"PRAGMA table_info({table})")]
    finally:
        connection.close()


def version(url: str) -> str:
    connection = sqlite3.connect(db_path(url))
    try:
        return connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    finally:
        connection.close()


def database_url(bw) -> str:
    bw.session.commit()
    url = bw.session.get_bind().url.render_as_string(hide_password=False)
    bw.session.close()
    bw.session.get_bind().dispose()
    return url


# --- migration: upgrade from a populated Day 4 database, exact downgrade ---


@pytest.fixture
def day4_database(recon):
    """The bar reconciliation world (posted A/B/C/D journals, receipts, batches, a session),
    taken back to the 0004 schema."""
    url = database_url(recon)
    config = make_alembic_config(url)
    command.downgrade(config, DAY4_HEAD)
    assert version(url) == DAY4_HEAD
    return url, config


def test_a_populated_day4_database_upgrades_keeping_every_row_index_and_trigger(day4_database):
    url, config = day4_database
    before = snapshot(url)
    day4_tables = {name for name, (kind, *_rest) in before.items() if kind == "table"}
    rows_before = {t: table_rows(url, t) for t in day4_tables}
    columns_before = {t: table_columns(url, t) for t in day4_tables}
    assert rows_before["payment_batches"] and rows_before["customer_receipts"]
    assert rows_before["journal_headers"] and rows_before["exchange_rates"]
    assert not NEW_TABLES & day4_tables

    command.upgrade(config, HEAD)
    after = snapshot(url)

    assert version(url) == HEAD
    assert NEW_TABLES <= {name for name, (kind, *_r) in after.items() if kind == "table"}
    # every Day 4 row survives with its old columns unchanged
    for table in sorted(day4_tables):
        assert table_rows(url, table, columns_before[table]) == rows_before[table], table
    # every Day 4 index and trigger survives; only the two frozen triggers gained bank_account_id
    changed_triggers = {
        "trg_payment_batches_released_frozen",
        "trg_customer_receipts_approved_frozen",
    }
    for name, (kind, tbl, sql) in before.items():
        if kind == "table":
            continue
        assert name in after, name
        if name in changed_triggers:
            assert (
                after[name][2] != sql
                and "NEW.bank_account_id IS NOT OLD.bank_account_id" in after[name][2]
            )
            assert (
                after[name][2].replace(" OR NEW.bank_account_id IS NOT OLD.bank_account_id", "")
                == sql
            )
        else:
            assert after[name] == (kind, tbl, sql), name
    # the new tables are empty; the foreign keys all hold
    for table in NEW_TABLES:
        assert table_rows(url, table) == [], table
    connection = sqlite3.connect(db_path(url))
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()
    command.upgrade(config, DAY6_HEAD)
    assert version(url) == DAY6_HEAD
    command.upgrade(config, "head")
    command.check(config)  # the models and the migrated schema agree


def test_the_upgrade_backfills_each_settlement_with_its_companys_1010_bank_account(day4_database):
    url, config = day4_database
    command.upgrade(config, HEAD)
    connection = sqlite3.connect(db_path(url))
    for table in ("payment_batches", "customer_receipts"):
        rows = connection.execute(
            f"SELECT s.id, s.company_id, s.bank_account_code, b.company_id, b.code, c.code "
            f"FROM {table} s JOIN bank_accounts b ON b.id = s.bank_account_id "
            "JOIN chart_of_accounts c ON c.id = b.gl_account_id"
        ).fetchall()
        assert (
            rows and len(rows) == connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        )
        for _id, company_id, code, bank_company, _bank_code, gl_code in rows:
            assert bank_company == company_id and gl_code == code == "1010"
    connection.close()


def test_the_downgrade_restores_the_0004_schema_and_rows_exactly_and_can_go_up_again(day4_database):
    url, config = day4_database
    schema_before = snapshot(url)
    rows_before = {
        t: table_rows(url, t) for t, (kind, *_r) in schema_before.items() if kind == "table"
    }

    command.upgrade(config, HEAD)
    command.downgrade(config, DAY4_HEAD)

    assert version(url) == DAY4_HEAD
    assert snapshot(url) == schema_before  # tables, indexes and triggers, statement by statement
    for table, rows in rows_before.items():
        assert table_rows(url, table) == rows, table
    command.upgrade(config, HEAD)
    assert version(url) == HEAD
    command.upgrade(config, "head")
    command.check(config)


def test_the_empty_database_round_trips_exactly(database_url, alembic_config):
    command.upgrade(alembic_config, DAY4_HEAD)
    schema_0004 = snapshot(database_url)
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)
    assert set(snapshot(database_url)) - set(schema_0004) >= NEW_TABLES  # 0005 and 0006 both on
    command.downgrade(alembic_config, DAY4_HEAD)
    assert snapshot(database_url) == schema_0004
    command.downgrade(alembic_config, "base")  # and further, as before Day 5


def test_the_trigger_set_grows_by_exactly_the_day5_triggers(database_url, alembic_config):
    command.upgrade(alembic_config, DAY4_HEAD)
    day4 = {n for n, (kind, *_r) in snapshot(database_url).items() if kind == "trigger"}
    command.upgrade(alembic_config, HEAD)
    head = {n for n, (kind, *_r) in snapshot(database_url).items() if kind == "trigger"}
    module = migration()
    added = (
        {name for name, _ in module._rate_triggers()}
        | {name for name, _ in module._settlement_triggers()}
        | set(module._new_trigger_names())
    )
    assert day4 < head and head - day4 == added and len(added) == 29


def test_the_upgrade_refuses_a_settlement_without_a_1010_bank_account_and_changes_nothing(
    day4_database,
):
    url, config = day4_database
    connection = sqlite3.connect(db_path(url))
    connection.execute(
        "UPDATE bank_accounts SET gl_account_id = "
        "(SELECT id FROM chart_of_accounts WHERE code = '1190') "
        "WHERE code = 'BA-UK-GBP-01'"
    )
    connection.commit()
    connection.close()
    before = snapshot(url)
    with pytest.raises(RuntimeError, match="without a bank account on GL 1010"):
        command.upgrade(config, HEAD)
    assert version(url) == DAY4_HEAD and snapshot(url) == before


def _downgrade_refused(url, config, fragment):
    command.downgrade(config, HEAD)  # step back over 0006 (no Day 6 rows) to the 0005 schema
    before = snapshot(url)
    with pytest.raises(RuntimeError) as raised:
        command.downgrade(config, DAY4_HEAD)
    assert "Cannot downgrade 0005_day5_fx_treasury" in str(raised.value)
    assert fragment in str(raised.value)
    assert version(url) == HEAD and snapshot(url) == before


def test_downgrade_refuses_a_manually_entered_rate(world):
    insert(
        world,
        "exchange_rates",
        {
            "from_currency": "EUR",
            "to_currency": "GBP",
            "rate_date": "2026-11-02",
            "rate": "0.8700",
            "rate_type": "daily",
            "source": "manual",
            "created_by_user_id": world.preparer,
            "created_at": NOW,
        },
    )
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "1 manually entered exchange rate")


def test_downgrade_keeps_synthetic_rates_of_either_kind(world):
    for source in ("synthetic_bar", "synthetic_demo"):
        insert(
            world,
            "exchange_rates",
            {
                "from_currency": "EUR",
                "to_currency": "GBP",
                "rate_date": "2026-11-02" if source == "synthetic_bar" else "2026-11-03",
                "rate": "0.8700",
                "rate_type": "daily",
                "source": source,
                "created_at": NOW,
            },
        )
    url = database_url(world)
    config = make_alembic_config(url)
    command.downgrade(config, DAY4_HEAD)
    assert [r[0] for r in table_rows(url, "exchange_rates", ["source"])] == [
        "synthetic_bar",
        "synthetic_demo",
    ]
    assert "created_by_user_id" not in table_columns(url, "exchange_rates")


@pytest.mark.parametrize("source", NEW_SOURCES)
def test_downgrade_refuses_a_journal_with_a_day5_source(world, source):
    propose(world, source, "DOC-1")
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "1 FX / intercompany journal")


def test_downgrade_refuses_when_a_day5_table_holds_a_row(world):
    insert(world, "contracts", contract_values(world))
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "contracts: 1")


def test_downgrade_refuses_a_settlement_into_another_bank_account(world):
    other = payroll_account(world)
    insert(world, "payment_batches", batch_values(world, other, "1011"))
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "1 settlement(s) into a bank account")


def test_the_exchange_rate_reset_path_is_to_drop_and_recreate_the_two_triggers(world):
    insert(world, "exchange_rates", rate_values())
    triggers = migration()._rate_triggers()
    assert {name for name, _ in triggers} == {
        "trg_exchange_rates_no_update",
        "trg_exchange_rates_no_delete",
    }
    refuse(world, "DELETE FROM exchange_rates", "insert-only")
    for name, _ in triggers:
        run(world, f"DROP TRIGGER {name}")
    run(world, "DELETE FROM exchange_rates")
    for _name, sql in triggers:
        run(world, sql)
    insert(world, "exchange_rates", rate_values())
    refuse(world, "DELETE FROM exchange_rates", "insert-only")


# --- exchange_rates ---


def rate_values(**overrides):
    values = {
        "from_currency": "EUR",
        "to_currency": "GBP",
        "rate_date": "2026-11-02",
        "rate": "0.8700",
        "rate_type": "daily",
        "source": "manual",
        "created_at": NOW,
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize("source", ["synthetic_bar", "synthetic_demo", "manual"])
def test_each_rate_source_is_accepted(world, source):
    accept(world, "exchange_rates", rate_values(source=source))


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"source": "test"}, "ck_exchange_rates_source_values"),
        ({"source": "ecb"}, "ck_exchange_rates_source_values"),
        ({"rate": "0.87"}, "ck_exchange_rates_rate_format"),
        ({"rate": "0.0000"}, "ck_exchange_rates_rate_format"),
        ({"rate_type": "spot"}, "ck_exchange_rates_rate_type_values"),
        ({"to_currency": "EUR"}, "ck_exchange_rates_pair_differs"),
        ({"created_by_user_id": 99999}, "FOREIGN KEY"),
    ],
)
def test_exchange_rate_checks(world, overrides, fragment):
    refuse(world, "exchange_rates", fragment, rate_values(**overrides))
    accept(world, "exchange_rates", rate_values())


def test_a_pair_and_date_is_unique_and_rates_are_insert_only(world):
    row_id = accept(world, "exchange_rates", rate_values())
    refuse(world, "exchange_rates", "UNIQUE constraint failed", rate_values(rate="0.9000"))
    refuse(
        world,
        "UPDATE exchange_rates SET rate = '0.9000' WHERE id = :id",
        "update refused",
        id=row_id,
    )
    refuse(world, "DELETE FROM exchange_rates WHERE id = :id", "delete refused", id=row_id)
    assert scalar(world, "SELECT rate FROM exchange_rates WHERE id = :id", id=row_id) == "0.8700"


# --- journal sources ---


@pytest.mark.parametrize("source", NEW_SOURCES)
def test_the_new_journal_sources_are_accepted_and_others_are_not(world, source):
    values = {
        "company_id": world.mcuk,
        "source": source,
        "journal_type": "standard",
        "gl_date": "2026-10-15",
        "period_id": scalar(
            world, "SELECT id FROM financial_periods WHERE name = 'Oct 2026' LIMIT 1"
        ),
        "description": "x",
        "currency_code": "GBP",
        "status": "draft",
        "prepared_by_user_id": world.preparer,
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    accept(world, "journal_headers", values)
    refuse(
        world,
        "journal_headers",
        "ck_journal_headers_source_values",
        dict(values, source="fx_import"),
    )


# --- payment_batches and customer_receipts ---


def bank_id(bw, code):
    return scalar(bw, "SELECT id FROM bank_accounts WHERE code = :c", c=code)


def payroll_account(bw, code="BA-UK-GBP-02", gl="1011", company="MCUK", currency="GBP"):
    """A second bank account (GL 1011 by default) through the banking engine."""
    account = create_bank_account(
        bw.session,
        bw.preparer,
        {
            "company_id": bw.company_ids[company],
            "code": code,
            "name": f"Account {code}",
            "bank_name": "Synthetic Bank plc (demo)",
            "masked_account_number": "SYN-****0002",
            "currency_code": currency,
            "purpose": "payroll",
            "gl_account_code": gl,
        },
    )
    bw.session.flush()
    return account.id


def batch_values(bw, bank_account_id, code, **overrides):
    values = {
        "company_id": bw.mcuk,
        "batch_number": "PAY-TEST-1",
        "payment_date": "2026-10-30",
        "bank_account_code": code,
        "bank_account_id": bank_account_id,
        "currency_code": "GBP",
        "status": "draft",
        "created_by_user_id": bw.preparer,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def receipt_values(bw, bank_account_id, code, **overrides):
    values = {
        "company_id": bw.mcuk,
        "receipt_number": "RCT-TEST-1",
        "customer_id": scalar(bw, "SELECT id FROM customers WHERE code = 'CUS-UK-TEST'"),
        "receipt_date": "2026-10-30",
        "bank_account_code": code,
        "bank_account_id": bank_account_id,
        "currency_code": "GBP",
        "amount_minor": 1000,
        "payer_reference": "REF",
        "receipt_rate": "1.0000",
        "functional_amount_minor": 1000,
        "status": "draft",
        "recorded_by_user_id": bw.preparer,
        "recorded_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


SETTLEMENTS = [
    pytest.param("payment_batches", batch_values, "batch_number", id="payment_batch"),
    pytest.param("customer_receipts", receipt_values, "receipt_number", id="customer_receipt"),
]


@pytest.mark.parametrize(("table", "build", "number"), SETTLEMENTS)
def test_a_settlement_may_use_any_bank_account_of_its_company_with_its_gl_code(
    world, table, build, number
):
    first = bank_id(world, "BA-UK-GBP-01")
    second = payroll_account(world)
    accept(world, table, build(world, first, "1010", **{number: "A-1"}))
    # the old CHECK (bank_account_code IN ('1010')) is gone: GL 1011 is fine for the 1011 account
    accept(world, table, build(world, second, "1011", **{number: "A-2"}))


@pytest.mark.parametrize(("table", "build", "number"), SETTLEMENTS)
def test_the_bank_account_code_must_be_the_gl_code_of_the_bank_account(world, table, build, number):
    first = bank_id(world, "BA-UK-GBP-01")
    second = payroll_account(world)
    message = "bank_account_code must be the GL code of the bank account"
    refuse(world, table, message, build(world, first, "1011", **{number: "B-1"}))
    refuse(world, table, message, build(world, second, "1010", **{number: "B-2"}))
    refuse(world, table, message, build(world, first, "9999", **{number: "B-3"}))


@pytest.mark.parametrize(("table", "build", "number"), SETTLEMENTS)
def test_the_bank_account_must_belong_to_the_settlements_company(world, table, build, number):
    other_company = bank_id(world, "BA-EU-GBP-01")
    refuse(
        world,
        table,
        "the bank account must belong to the",
        build(world, other_company, "1010", **{number: "C-1"}),
    )
    refuse(
        world,
        table,
        "the bank account must belong to the",
        build(world, 99999, "1010", **{number: "C-2"}),
    )


@pytest.mark.parametrize(("table", "build", "number"), SETTLEMENTS)
def test_changing_a_settlements_bank_account_to_a_mismatching_one_is_refused(
    world, table, build, number
):
    first = bank_id(world, "BA-UK-GBP-01")
    second = payroll_account(world)
    row_id = accept(world, table, build(world, first, "1010", **{number: "D-1"}))
    refuse(
        world,
        f"UPDATE {table} SET bank_account_id = :b WHERE id = :id",
        "bank_account_code must be the GL code",
        b=second,
        id=row_id,
    )
    run(
        world,
        f"UPDATE {table} SET bank_account_id = :b, bank_account_code = '1011' WHERE id = :id",
        b=second,
        id=row_id,
    )


@pytest.mark.parametrize("table", ["payment_batches", "customer_receipts"])
def test_bank_account_id_is_not_null(world, table):
    values = (batch_values if table == "payment_batches" else receipt_values)(world, None, "1010")
    del values["bank_account_id"]
    # the trigger names the missing company link first; either way the row is refused
    with pytest.raises(DBAPIError):
        with world.session.begin_nested():
            insert(world, table, values)
    notnull = [
        row for row in run(world, f"PRAGMA table_info({table})") if row[1] == "bank_account_id"
    ]
    assert notnull and notnull[0][3] == 1  # NOT NULL


@pytest.mark.parametrize(
    ("table", "trigger"),
    [
        ("payment_batches", "trg_payment_batches_released_frozen"),
        ("customer_receipts", "trg_customer_receipts_approved_frozen"),
    ],
)
def test_a_released_batch_and_an_approved_receipt_cannot_change_their_bank_account(
    recon, table, trigger
):
    other = payroll_account(recon, "BA-UK-GBP-02", "1011")
    status = "released" if table == "payment_batches" else "approved"
    count = scalar(recon, f"SELECT count(*) FROM {table} WHERE status = :s", s=status)
    assert count >= 1  # the bar world holds a released payment batch and an approved receipt
    refuse(
        recon,
        f"UPDATE {table} SET bank_account_id = :b, bank_account_code = '1011' WHERE status = :s",
        "cannot be changed",
        b=other,
        s=status,
    )
    sql = scalar(recon, "SELECT sql FROM sqlite_master WHERE name = :n", n=trigger)
    assert "NEW.bank_account_id IS NOT OLD.bank_account_id" in sql


def test_a_settlement_inserted_without_a_bank_account_defaults_to_the_companys_1010_account(world):
    batch = PaymentBatch(
        company_id=world.mcuk,
        batch_number="PAY-DEFAULT",
        payment_date=date(2026, 10, 30),
        currency_code="GBP",
        created_by_user_id=world.preparer,
    )
    world.session.add(batch)
    world.session.flush()
    assert (
        batch.bank_account_id == bank_id(world, "BA-UK-GBP-01")
        and batch.bank_account_code == "1010"
    )
    run(
        world,
        "DELETE FROM reconciliation_rules WHERE bank_account_id = :b",
        b=bank_id(world, "BA-EU-GBP-01"),
    )
    run(world, "DELETE FROM bank_accounts WHERE code = 'BA-EU-GBP-01'")  # no 1010 account for MIEG
    world.session.add(
        PaymentBatch(
            company_id=world.company_ids["MIEG"],
            batch_number="PAY-NONE",
            payment_date=date(2026, 10, 30),
            currency_code="GBP",
            created_by_user_id=world.preparer,
        )
    )
    with pytest.raises((IntegrityError, DBAPIError)):
        world.session.flush()
    world.session.rollback()


# --- journals for the Day 5 records ---


def propose(
    bw, source="fx_conversion", reference="DOC-1", company="MCUK", gl_date=date(2026, 10, 31)
):
    journal = propose_subledger_journal(
        bw.session,
        company_id=bw.company_ids[company],
        source=source,
        source_reference=reference,
        gl_date=gl_date,
        description="Day 5 schema test journal",
        lines=[
            SubledgerLine("1010", "Dr", "GBP", 1000, "1.0000"),
            SubledgerLine("4000", "Cr", "GBP", 1000, "1.0000"),
        ],
        prepared_by_user_id=bw.preparer,
    )
    bw.session.flush()
    return journal.id


def post_journal(bw, journal_id):
    approve_and_post_subledger_journal(bw.session, journal_id, bw.approver)
    bw.session.flush()


def period_id(bw, company="MCUK", name="Oct 2026"):
    return scalar(
        bw,
        "SELECT id FROM financial_periods WHERE company_id = :c AND name = :n",
        c=bw.company_ids[company],
        n=name,
    )


# --- fx_revaluations and fx_revaluation_lines ---


def reval_values(bw, journal_id, **overrides):
    values = {
        "company_id": bw.mcuk,
        "period_id": period_id(bw),
        "revaluation_number": "FXR-UK-2026-10-01",
        "revaluation_date": "2026-10-31",
        "status": "proposed",
        "journal_id": journal_id,
        "items_count": 1,
        "total_gain_minor": 100,
        "total_loss_minor": 0,
        "net_unrealised_minor": 100,
        "prepared_by_user_id": bw.preparer,
        "prepared_at": NOW,
    }
    values.update(overrides)
    return values


def reval_line_values(bw, revaluation_id, **overrides):
    values = {
        "revaluation_id": revaluation_id,
        "item_number": 1,
        "item_kind": "debtor",
        "account_id": scalar(bw, "SELECT id FROM chart_of_accounts WHERE code = '1100'"),
        "currency_code": "EUR",
        "closing_rate": "0.8725",
        "counterparty_type": "customer",
        "counterparty_code": "CUS-UK-TEST",
        "reference": "INV-1",
        "transaction_balance_minor": 1000,
        "carrying_minor": 800,
        "revalued_minor": 873,
        "adjustment_minor": 73,
    }
    values.update(overrides)
    return values


def test_a_revaluation_is_created_proposed_for_a_matching_journal(world):
    journal = propose(world, "fx_revaluation", "FXR-UK-2026-10-01")
    accept(world, "fx_revaluations", reval_values(world, journal))


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        (
            {"status": "posted", "approved_by_user_id": 2, "approved_at": NOW},
            "inserted as proposed",
        ),
        ({"status": "approved"}, "inserted as proposed"),
        ({"revaluation_number": "FXR-UK-2026-10-1"}, "ck_fx_revaluations_number_format"),
        ({"revaluation_number": "FXR-XX-2026-10-01"}, "ck_fx_revaluations_number_format"),
        ({"items_count": 0}, "ck_fx_revaluations_items_positive"),
        (
            {"total_gain_minor": -1, "net_unrealised_minor": -1},
            "ck_fx_revaluations_gain_non_negative",
        ),
        (
            {"total_loss_minor": -1, "net_unrealised_minor": 101},
            "ck_fx_revaluations_loss_non_negative",
        ),
        ({"net_unrealised_minor": 99}, "ck_fx_revaluations_net_equals_gain_less_loss"),
        (
            {"approved_by_user_id": 2, "approved_at": NOW},
            "ck_fx_revaluations_approver_only_when_posted",
        ),
        ({"revaluation_date": "2026-10-30"}, "an fx_revaluation journal of the same company"),
        ({"company_id": "MIEG"}, "an fx_revaluation journal of the same company"),
    ],
)
def test_revaluation_checks_and_insert_trigger(world, overrides, fragment):
    journal = propose(world, "fx_revaluation", "FXR-UK-2026-10-01")
    overrides = resolve(world, overrides)
    refuse(world, "fx_revaluations", fragment, reval_values(world, journal, **overrides))
    accept(world, "fx_revaluations", reval_values(world, journal))


def test_a_revaluation_needs_a_journal_of_the_fx_revaluation_source(world):
    wrong_source = propose(world, "fx_conversion", "FXT-UK-2026-0001")
    refuse(
        world,
        "fx_revaluations",
        "an fx_revaluation journal of the same company",
        reval_values(world, wrong_source),
    )


def test_a_journal_and_a_company_period_hold_one_live_revaluation(world):
    first, second = (
        propose(world, "fx_revaluation", "FXR-1"),
        propose(world, "fx_revaluation", "FXR-2"),
    )
    reval = accept(world, "fx_revaluations", reval_values(world, first))
    refuse(
        world,
        "fx_revaluations",
        "UNIQUE constraint failed",
        reval_values(world, first, revaluation_number="FXR-UK-2026-10-02"),
    )
    refuse(
        world,
        "fx_revaluations",
        "UNIQUE constraint failed: fx_revaluations.company_id",
        reval_values(world, second, revaluation_number="FXR-UK-2026-10-02"),
    )
    # rejecting the live one frees the period (the journal is rejected by its own workflow)
    run(
        world,
        "UPDATE fx_revaluations SET status = 'rejected', rejected_by_user_id = :u, "
        "rejected_at = :n, "
        "rejection_reason = 'wrong' WHERE id = :id",
        u=world.approver,
        n=NOW,
        id=reval,
    )
    accept(
        world,
        "fx_revaluations",
        reval_values(world, second, revaluation_number="FXR-UK-2026-10-02"),
    )


def test_a_revaluation_is_posted_only_when_its_journal_is_posted_then_frozen(world):
    journal = propose(world, "fx_revaluation", "FXR-UK-2026-10-01")
    reval = accept(world, "fx_revaluations", reval_values(world, journal))
    line = accept(world, "fx_revaluation_lines", reval_line_values(world, reval))
    post = (
        "UPDATE fx_revaluations SET status = 'posted', approved_by_user_id = :u, approved_at = :n "
        "WHERE id = :id"
    )
    refuse(
        world, post, "only be posted when its journal is posted", u=world.approver, n=NOW, id=reval
    )
    post_journal(world, journal)
    refuse(
        world, post, "ck_fx_revaluations_approver_not_preparer", u=world.preparer, n=NOW, id=reval
    )
    refuse(
        world,
        "UPDATE fx_revaluations SET status = 'posted' WHERE id = :id",
        "ck_fx_revaluations_posted_has_approver",
        id=reval,
    )
    run(world, post, u=world.approver, n=NOW, id=reval)
    # a posted revaluation is immutable: no update, no delete, no new lines
    refuse(
        world,
        "UPDATE fx_revaluations SET items_count = 2 WHERE id = :id",
        "cannot be changed",
        id=reval,
    )
    refuse(
        world,
        "UPDATE fx_revaluations SET status = 'proposed' WHERE id = :id",
        "cannot be changed",
        id=reval,
    )
    refuse(world, "DELETE FROM fx_revaluations WHERE id = :id", "cannot be deleted", id=reval)
    refuse(
        world,
        "fx_revaluation_lines",
        "only be added while the revaluation is proposed",
        reval_line_values(world, reval, item_number=2),
    )
    assert line


def test_a_rejected_revaluation_needs_who_and_why_and_is_final(world):
    journal = propose(world, "fx_revaluation", "FXR-UK-2026-10-01")
    reval = accept(world, "fx_revaluations", reval_values(world, journal))
    reject = (
        "UPDATE fx_revaluations SET status = 'rejected', rejected_by_user_id = :u, "
        "rejected_at = :n, rejection_reason = :r WHERE id = :id"
    )
    refuse(
        world,
        reject,
        "ck_fx_revaluations_rejected_has_who_and_why",
        u=world.approver,
        n=NOW,
        r=None,
        id=reval,
    )
    refuse(
        world,
        reject,
        "ck_fx_revaluations_rejector_not_preparer",
        u=world.preparer,
        n=NOW,
        r="no",
        id=reval,
    )
    run(world, reject, u=world.approver, n=NOW, r="Wrong closing rate", id=reval)
    refuse(
        world,
        "UPDATE fx_revaluations SET status = 'proposed' WHERE id = :id",
        "cannot be changed",
        id=reval,
    )


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"item_number": 0}, "ck_fx_revaluation_lines_item_number_positive"),
        ({"item_kind": "equity"}, "ck_fx_revaluation_lines_item_kind_values"),
        ({"item_kind": "bank"}, "ck_fx_revaluation_lines_bank_kind_has_account"),
        ({"closing_rate": "0.87"}, "ck_fx_revaluation_lines_closing_rate_format"),
        ({"counterparty_type": "employee"}, "ck_fx_revaluation_lines_counterparty_type_values"),
        (
            {"adjustment_minor": 74},
            "ck_fx_revaluation_lines_adjustment_equals_revalued_less_carrying",
        ),
        (
            {"customer_invoice_id": 1, "supplier_invoice_id": 1},
            "ck_fx_revaluation_lines_at_most_one_document",
        ),
        ({"item_journal_line_number": 0}, "ck_fx_revaluation_lines_item_journal_line_positive"),
        ({"fx_journal_line_number": 0}, "ck_fx_revaluation_lines_fx_journal_line_positive"),
        ({"currency_code": "ZZZ"}, "FOREIGN KEY"),
        ({"account_id": 99999}, "FOREIGN KEY"),
    ],
)
def test_revaluation_line_checks(world, overrides, fragment):
    journal = propose(world, "fx_revaluation", "FXR-UK-2026-10-01")
    reval = accept(world, "fx_revaluations", reval_values(world, journal))
    refuse(world, "fx_revaluation_lines", fragment, reval_line_values(world, reval, **overrides))
    accept(world, "fx_revaluation_lines", reval_line_values(world, reval))


def test_a_bank_item_names_its_bank_account_and_item_numbers_are_unique(world):
    journal = propose(world, "fx_revaluation", "FXR-UK-2026-10-01")
    reval = accept(world, "fx_revaluations", reval_values(world, journal))
    account = bank_id(world, "BA-UK-GBP-01")
    accept(
        world,
        "fx_revaluation_lines",
        reval_line_values(
            world,
            reval,
            item_kind="bank",
            bank_account_id=account,
            counterparty_type=None,
            counterparty_code=None,
        ),
    )
    refuse(
        world, "fx_revaluation_lines", "UNIQUE constraint failed", reval_line_values(world, reval)
    )
    refuse(
        world,
        "fx_revaluation_lines",
        "ck_fx_revaluation_lines_bank_kind_has_account",
        reval_line_values(world, reval, item_number=2, bank_account_id=account),
    )


def test_revaluation_lines_are_insert_only(world):
    journal = propose(world, "fx_revaluation", "FXR-UK-2026-10-01")
    reval = accept(world, "fx_revaluations", reval_values(world, journal))
    line = accept(world, "fx_revaluation_lines", reval_line_values(world, reval))
    refuse(
        world,
        "UPDATE fx_revaluation_lines SET reference = 'X' WHERE id = :id",
        "update refused",
        id=line,
    )
    refuse(world, "DELETE FROM fx_revaluation_lines WHERE id = :id", "delete refused", id=line)


# --- contracts and milestones ---


def contract_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "contract_number": "CT-UK-2026-007",
        "customer_id": scalar(bw, "SELECT id FROM customers WHERE code = 'CUS-UK-TEST'"),
        "project_id": scalar(
            bw, "SELECT id FROM projects WHERE company_id = :c ORDER BY id", c=bw.mcuk
        ),
        "title": "Test contract",
        "currency_code": "GBP",
        "contract_value_minor": 4_000_000,
        "signed_on": "2026-09-15",
        "signing_rate": "1.0000",
        "status": "active",
        "created_by_user_id": bw.preparer,
        "created_at": NOW,
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"contract_number": "CT-UK-2026-7"}, "ck_contracts_number_format"),
        ({"contract_number": "CT-XX-2026-007"}, "ck_contracts_number_format"),
        ({"contract_number": "ct-uk-2026-007"}, "ck_contracts_number_format"),
        ({"contract_value_minor": 0}, "ck_contracts_value_positive"),
        ({"signing_rate": "0.86"}, "ck_contracts_signing_rate_format"),
        ({"title": "  "}, "ck_contracts_title_not_blank"),
        ({"status": "draft"}, "ck_contracts_status_values"),
        ({"currency_code": "ZZZ"}, "FOREIGN KEY"),
    ],
)
def test_contract_checks(world, overrides, fragment):
    refuse(world, "contracts", fragment, contract_values(world, **overrides))
    accept(world, "contracts", contract_values(world))


def test_a_contract_number_is_unique_and_its_customer_and_project_belong_to_its_company(world):
    accept(world, "contracts", contract_values(world))
    refuse(world, "contracts", "UNIQUE constraint failed", contract_values(world))
    foreign_project = scalar(
        world, "SELECT id FROM projects WHERE company_id <> :c ORDER BY id", c=world.mcuk
    )
    refuse(
        world,
        "contracts",
        "must belong to the contract company",
        contract_values(world, contract_number="CT-UK-2026-008", project_id=foreign_project),
    )
    run(
        world,
        "INSERT INTO customers (company_id, code, name, country_code, currency_code, "
        "payment_terms_days, is_active, "
        "created_at, updated_at) VALUES (:c, 'CUS-EU-OTHER', 'Other', 'IE', 'EUR', 30, 1, :n, :n)",
        c=world.company_ids["MIEG"],
        n=NOW,
    )
    refuse(
        world,
        "contracts",
        "must belong to the contract company",
        contract_values(
            world,
            contract_number="CT-UK-2026-009",
            customer_id=scalar(world, "SELECT id FROM customers WHERE code = 'CUS-EU-OTHER'"),
        ),
    )


def milestone_values(contract_id, **overrides):
    values = {
        "contract_id": contract_id,
        "code": "M1",
        "description": "Milestone one",
        "share_percent": "40.00",
        "amount_minor": 1_600_000,
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"share_percent": "40"}, "ck_contract_milestones_share_percent_format"),
        ({"share_percent": "40.0"}, "ck_contract_milestones_share_percent_format"),
        ({"share_percent": "0.00"}, "ck_contract_milestones_share_percent_format"),
        ({"share_percent": "100.01"}, "ck_contract_milestones_share_percent_format"),
        ({"share_percent": "-5.00"}, "ck_contract_milestones_share_percent_format"),
        ({"amount_minor": 0}, "ck_contract_milestones_amount_positive"),
        ({"code": " "}, "ck_contract_milestones_code_not_blank"),
        ({"linked_by_user_id": 1}, "ck_contract_milestones_link_complete"),
        ({"linked_at": NOW}, "ck_contract_milestones_link_complete"),
    ],
)
def test_milestone_checks(world, overrides, fragment):
    contract = accept(world, "contracts", contract_values(world))
    refuse(world, "contract_milestones", fragment, milestone_values(contract, **overrides))
    accept(world, "contract_milestones", milestone_values(contract, share_percent="100.00"))


def test_a_milestone_code_is_unique_within_its_contract(world):
    contract = accept(world, "contracts", contract_values(world))
    other = accept(world, "contracts", contract_values(world, contract_number="CT-UK-2026-008"))
    accept(world, "contract_milestones", milestone_values(contract))
    refuse(world, "contract_milestones", "UNIQUE constraint failed", milestone_values(contract))
    accept(world, "contract_milestones", milestone_values(other))


def approved_invoice(bw):
    row = run(
        bw,
        "SELECT id, customer_id, currency_code, gross_minor FROM customer_invoices "
        "WHERE status = 'approved' ORDER BY id LIMIT 1",
    ).one()
    return row


def test_a_milestone_links_one_matching_approved_invoice_once(recon):
    invoice_id, customer_id, currency, gross = approved_invoice(recon)
    contract = accept(
        recon,
        "contracts",
        contract_values(
            recon, customer_id=customer_id, currency_code=currency, contract_value_minor=gross * 3
        ),
    )
    milestone = accept(recon, "contract_milestones", milestone_values(contract, amount_minor=gross))
    link = (
        "UPDATE contract_milestones SET customer_invoice_id = :i, linked_by_user_id = :u, "
        "linked_at = :n WHERE id = :id"
    )
    # the invoice must carry the milestone's gross amount, the contract's customer and currency
    other_amount = accept(
        recon, "contract_milestones", milestone_values(contract, code="M2", amount_minor=gross + 1)
    )
    refuse(
        recon,
        link,
        "links an approved invoice of the contract company",
        i=invoice_id,
        u=1,
        n=NOW,
        id=other_amount,
    )
    other_customer = scalar(
        recon, "SELECT id FROM customers WHERE id <> :c ORDER BY id", c=customer_id
    )
    wrong = accept(
        recon,
        "contracts",
        contract_values(
            recon,
            contract_number="CT-UK-2026-008",
            customer_id=other_customer,
            currency_code=currency,
        ),
    )
    wrong_milestone = accept(
        recon, "contract_milestones", milestone_values(wrong, amount_minor=gross)
    )
    refuse(
        recon,
        link,
        "links an approved invoice of the contract company",
        i=invoice_id,
        u=1,
        n=NOW,
        id=wrong_milestone,
    )
    refuse(
        recon,
        link,
        "links an approved invoice of the contract company",
        i=99999,
        u=1,
        n=NOW,
        id=milestone,
    )

    run(recon, link, i=invoice_id, u=1, n=NOW, id=milestone)  # NULL -> value: allowed once
    assert (
        scalar(
            recon,
            "SELECT customer_invoice_id FROM contract_milestones WHERE id = :id",
            id=milestone,
        )
        == invoice_id
    )
    for sql in (
        "UPDATE contract_milestones SET customer_invoice_id = NULL WHERE id = :id",
        "UPDATE contract_milestones SET customer_invoice_id = NULL, linked_by_user_id = NULL, "
        "linked_at = NULL WHERE id = :id",
        "UPDATE contract_milestones SET linked_by_user_id = 2 WHERE id = :id",
        "UPDATE contract_milestones SET linked_at = '2027-01-01 00:00:00' WHERE id = :id",
        "UPDATE contract_milestones SET amount_minor = 5 WHERE id = :id",
    ):
        refuse(recon, sql, "link is set once", id=milestone)
    refuse(
        recon,
        "DELETE FROM contract_milestones WHERE id = :id",
        "linked milestone cannot be deleted",
        id=milestone,
    )
    run(
        recon, "UPDATE contract_milestones SET description = 'Renamed' WHERE id = :id", id=milestone
    )
    # an invoice backs at most one milestone
    second = accept(
        recon, "contract_milestones", milestone_values(contract, code="M3", amount_minor=gross)
    )
    refuse(recon, link, "UNIQUE constraint failed", i=invoice_id, u=1, n=NOW, id=second)


# --- fx_transactions ---


def fx_values(bw, journal_id, sell, buy, **overrides):
    values = {
        "company_id": bw.mcuk,
        "transaction_number": "FXT-UK-2026-0001",
        "trade_date": "2026-10-31",
        "sell_bank_account_id": sell,
        "sell_currency": "GBP",
        "sell_amount_minor": 100_000,
        "buy_bank_account_id": buy,
        "buy_currency": "EUR",
        "buy_amount_minor": 115_000,
        "sell_rate": "1.0000",
        "buy_rate": "0.8700",
        "realised_fx_minor": 0,
        "status": "pending_approval",
        "prepared_by_user_id": bw.preparer,
        "prepared_at": NOW,
        "journal_id": journal_id,
    }
    values.update(overrides)
    return values


def fx_world(bw):
    sell = bank_id(bw, "BA-UK-GBP-01")
    buy = payroll_account(bw, "BA-UK-EUR-01", "1020", currency="EUR")
    return sell, buy, propose(bw, "fx_conversion", "FXT-UK-2026-0001")


def test_an_fx_transaction_is_created_pending_between_two_accounts_of_the_company(world):
    sell, buy, journal = fx_world(world)
    accept(world, "fx_transactions", fx_values(world, journal, sell, buy))


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"transaction_number": "FXT-UK-2026-1"}, "ck_fx_transactions_number_format"),
        ({"transaction_number": "FXT-XX-2026-0001"}, "ck_fx_transactions_number_format"),
        ({"sell_amount_minor": 0}, "ck_fx_transactions_sell_amount_positive"),
        ({"buy_amount_minor": 0}, "ck_fx_transactions_buy_amount_positive"),
        ({"sell_rate": "1"}, "ck_fx_transactions_sell_rate_format"),
        ({"buy_rate": "0.0000"}, "ck_fx_transactions_buy_rate_format"),
        ({"status": "pending"}, "inserted as pending_approval"),
        ({"status": "posted"}, "inserted as pending_approval"),
        ({"status": "rejected"}, "inserted as pending_approval"),
        ({"sell_currency": "EUR"}, "match the sell and buy currencies"),
        ({"buy_currency": "GBP"}, "match the sell and buy currencies"),
        ({"company_id": "MIEG"}, "match the sell and buy currencies"),
        ({"approved_by_user_id": "PREPARER"}, "ck_fx_transactions_approver_not_preparer"),
    ],
)
def test_fx_transaction_checks_and_triggers(world, overrides, fragment):
    sell, buy, journal = fx_world(world)
    overrides = resolve(world, overrides)
    refuse(world, "fx_transactions", fragment, fx_values(world, journal, sell, buy, **overrides))
    accept(world, "fx_transactions", fx_values(world, journal, sell, buy))


def test_a_same_currency_transfer_has_equal_amounts_and_no_realised_fx(world):
    sell = bank_id(world, "BA-UK-GBP-01")
    buy = payroll_account(world)
    journal = propose(world, "fx_conversion", "FXT-UK-2026-0001")
    transfer = {"buy_currency": "GBP", "buy_rate": "1.0000"}
    refuse(
        world,
        "fx_transactions",
        "ck_fx_transactions_transfer_has_equal_amounts_and_no_fx",
        fx_values(world, journal, sell, buy, **transfer),
    )
    refuse(
        world,
        "fx_transactions",
        "ck_fx_transactions_transfer_has_equal_amounts_and_no_fx",
        fx_values(
            world, journal, sell, buy, buy_amount_minor=100_000, realised_fx_minor=5, **transfer
        ),
    )
    accept(
        world,
        "fx_transactions",
        fx_values(world, journal, sell, buy, buy_amount_minor=100_000, **transfer),
    )


def test_the_two_accounts_of_an_fx_transaction_differ(world):
    sell, _buy, journal = fx_world(world)
    refuse(
        world,
        "fx_transactions",
        "ck_fx_transactions_accounts_differ",
        fx_values(world, journal, sell, sell, buy_currency="GBP", buy_amount_minor=100_000),
    )


def test_an_fx_transaction_is_posted_only_with_its_journal_posted_then_frozen(world):
    sell, buy, journal = fx_world(world)
    row = accept(world, "fx_transactions", fx_values(world, journal, sell, buy))
    post = (
        "UPDATE fx_transactions SET status = 'posted', approved_by_user_id = :u, approved_at = :n "
        "WHERE id = :id"
    )
    refuse(
        world, post, "only be posted when its journal is posted", u=world.approver, n=NOW, id=row
    )
    post_journal(world, journal)
    refuse(world, post, "ck_fx_transactions_approver_not_preparer", u=world.preparer, n=NOW, id=row)
    run(world, post, u=world.approver, n=NOW, id=row)
    refuse(
        world,
        "UPDATE fx_transactions SET buy_amount_minor = 1 WHERE id = :id",
        "cannot be changed",
        id=row,
    )
    refuse(world, "DELETE FROM fx_transactions WHERE id = :id", "cannot be deleted", id=row)


def test_an_fx_transaction_can_be_rejected_with_who_and_why_and_is_then_final(world):
    sell, buy, journal = fx_world(world)
    row = accept(world, "fx_transactions", fx_values(world, journal, sell, buy))
    reject = (
        "UPDATE fx_transactions SET status = 'rejected', rejected_by_user_id = :u, "
        "rejected_at = :n, "
        "rejection_reason = :r WHERE id = :id"
    )
    refuse(
        world,
        reject,
        "ck_fx_transactions_rejected_has_who_and_why",
        u=world.approver,
        n=NOW,
        r=None,
        id=row,
    )
    run(world, reject, u=world.approver, n=NOW, r="Wrong amount", id=row)
    refuse(
        world,
        "UPDATE fx_transactions SET status = 'pending_approval' WHERE id = :id",
        "cannot be changed",
        id=row,
    )


# --- intercompany_transactions ---


def ic_values(bw, from_journal, to_journal, **overrides):
    values = {
        "ic_number": "IC-2026-0001",
        "from_company_id": bw.mcuk,
        "to_company_id": bw.company_ids["MIEG"],
        "transaction_date": "2026-10-31",
        "currency_code": "GBP",
        "amount_minor": 50_000,
        "from_bank_account_id": bank_id(bw, "BA-UK-GBP-01"),
        "to_bank_account_id": bank_id(bw, "BA-EU-GBP-01"),
        "description": "Funding transfer",
        "status": "pending_approval",
        "prepared_by_user_id": bw.preparer,
        "prepared_at": NOW,
        "from_journal_id": from_journal,
        "to_journal_id": to_journal,
    }
    values.update(overrides)
    return values


def ic_world(bw):
    return (
        propose(bw, "intercompany", "IC-2026-0001 MIEG"),
        propose(bw, "intercompany", "IC-2026-0001 MCUK", company="MIEG"),
    )


def test_an_intercompany_record_is_created_pending_with_one_account_per_company(world):
    accept(world, "intercompany_transactions", ic_values(world, *ic_world(world)))


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"ic_number": "IC-2026-1"}, "ck_intercompany_transactions_number_format"),
        ({"ic_number": "IC-UK-2026-0001"}, "ck_intercompany_transactions_number_format"),
        (
            {"to_company_id": "MCUK", "to_bank_account_id": "MCUK_BANK"},
            "ck_intercompany_transactions_companies_differ",
        ),
        ({"amount_minor": 0}, "ck_intercompany_transactions_amount_positive"),
        ({"description": " "}, "ck_intercompany_transactions_description_not_blank"),
        ({"status": "posted"}, "inserted as pending_approval"),
        ({"status": "open"}, "inserted as pending_approval"),
        ({"currency_code": "EUR"}, "must belong to its company and be in the transaction currency"),
        (
            {"from_bank_account_id": "EU_BANK"},
            "must belong to its company and be in the transaction currency",
        ),
        ({"approved_by_user_id": "PREPARER"}, "ck_intercompany_transactions_approver_not_preparer"),
    ],
)
def test_intercompany_checks_and_triggers(world, overrides, fragment):
    from_journal, to_journal = ic_world(world)
    overrides = resolve(world, overrides)
    refuse(
        world,
        "intercompany_transactions",
        fragment,
        ic_values(world, from_journal, to_journal, **overrides),
    )
    accept(world, "intercompany_transactions", ic_values(world, from_journal, to_journal))


def test_the_two_intercompany_journals_differ_and_are_unique(world):
    from_journal, to_journal = ic_world(world)
    refuse(
        world,
        "intercompany_transactions",
        "ck_intercompany_transactions_journals_differ",
        ic_values(world, from_journal, from_journal),
    )
    accept(world, "intercompany_transactions", ic_values(world, from_journal, to_journal))
    refuse(
        world,
        "intercompany_transactions",
        "UNIQUE constraint failed",
        ic_values(
            world,
            from_journal,
            propose(world, "intercompany", "X", company="MIEG"),
            ic_number="IC-2026-0002",
        ),
    )


def test_an_intercompany_record_posts_only_when_both_journals_are_posted_then_is_frozen(world):
    from_journal, to_journal = ic_world(world)
    row = accept(world, "intercompany_transactions", ic_values(world, from_journal, to_journal))
    post = (
        "UPDATE intercompany_transactions SET status = 'posted', approved_by_user_id = :u, "
        "approved_at = :n WHERE id = :id"
    )
    refuse(world, post, "both journals are posted", u=world.approver, n=NOW, id=row)
    post_journal(world, from_journal)
    refuse(world, post, "both journals are posted", u=world.approver, n=NOW, id=row)
    post_journal(world, to_journal)
    run(world, post, u=world.approver, n=NOW, id=row)
    refuse(
        world,
        "UPDATE intercompany_transactions SET amount_minor = 1 WHERE id = :id",
        "cannot be changed",
        id=row,
    )
    refuse(
        world, "DELETE FROM intercompany_transactions WHERE id = :id", "cannot be deleted", id=row
    )


def test_an_intercompany_record_can_be_rejected_and_is_then_final(world):
    row = accept(world, "intercompany_transactions", ic_values(world, *ic_world(world)))
    reject = (
        "UPDATE intercompany_transactions SET status = 'rejected', rejected_by_user_id = :u, "
        "rejected_at = :n, rejection_reason = :r WHERE id = :id"
    )
    refuse(
        world,
        reject,
        "ck_intercompany_transactions_rejected_has_who_and_why",
        u=world.approver,
        n=NOW,
        r=None,
        id=row,
    )
    run(world, reject, u=world.approver, n=NOW, r="Wrong account", id=row)
    refuse(
        world,
        "UPDATE intercompany_transactions SET status = 'pending_approval' WHERE id = :id",
        "cannot be changed",
        id=row,
    )


# --- the Day 2-4 rules are still enforced after the rebuild ---


def test_the_rebuilt_journal_headers_still_enforce_the_ledger_rules(world):
    journal = propose(world, "fx_conversion", "FXT-UK-2026-0001")
    post_journal(world, journal)
    refuse(
        world,
        "UPDATE journal_headers SET description = 'x' WHERE id = :id",
        "cannot be changed",
        id=journal,
    )
    refuse(world, "DELETE FROM journal_headers WHERE id = :id", "only a draft", id=journal)
    refuse(
        world,
        "UPDATE ledger_entries SET debit_minor = 9 WHERE journal_id = :id",
        "immutable",
        id=journal,
    )
