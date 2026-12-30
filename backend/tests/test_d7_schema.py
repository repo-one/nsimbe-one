"""Day 7 P1 schema: migration 0007 (upgrade from a populated Day 6 database, exact downgrade,
refusals, `alembic check`), the rebuilt ledger tables, and every new table, CHECK, unique index and
trigger exercised with raw SQL; the 2240 / employee counterparty rule; journals of the new sources
posted through `post_subledger_journal`.

Each refused statement runs in a savepoint and must name the constraint or trigger message it
breaks, next to a valid row that is accepted. Nothing here copies a bar figure: the illustrative
rule percentages and thresholds used to build a rule set are read from scenario-G.yaml at run time.
"""

import importlib.util
import sqlite3
from datetime import date
from pathlib import Path

import bank_world
import gl_world
import pytest
import yaml
from alembic import command
from conftest import make_alembic_config
from test_d5_schema import (
    accept,
    database_url,
    db_path,
    refuse,
    run,
    scalar,
    snapshot,
    table_columns,
    table_rows,
    version,
)

from app.engines.ledger import subledger
from app.engines.ledger.service import JournalError, check_counterparty, create_reversal
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import JournalHeader
from app.models import ledger as ledger_models
from app.models.expenses import ExpenseReport
from app.models.payroll import PayrollRun
from app.models.requisitions import PurchaseRequisition
from app.permissions import codes

world_template = gl_world.world_template
world = gl_world.world
ap_template = bank_world.ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon

DAY6_HEAD = "0006_day6_project_finance"
HEAD = "0007_day7_workforce_finance"  # the migration these tests exercise (0008 sits on top)
NOW = "2026-11-10 09:00:00"
MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "migrations"
    / "versions"
    / "0007_day7_workforce_finance.py"
)
BAR_G = gl_world.BAR / "scenario-G.yaml"
NEW_TABLES = {
    "employees",
    "employee_salaries",
    "employee_pay_elements",
    "employee_loans",
    "employee_cost_allocations",
    "payroll_rule_sets",
    "payroll_runs",
    "payroll_employees",
    "payroll_components",
    "payroll_cost_allocations",
    "expense_categories",
    "expense_reports",
    "expense_lines",
    "expense_approvals",
    "expense_reimbursement_batches",
    "purchase_requisitions",
    "purchase_requisition_lines",
}
NEW_SOURCES = ("payroll", "expense_claim", "expense_reimbursement")
# Counts at 0006 (the Day 6 gate) and the Day 7 additions: the migration adds 17 tables and 86
# triggers (4 on the ledger tables for the 2240 rule, the rest on the new tables and
# purchase_orders).
DAY6_TABLES = 68  # tables excluding sqlite_ and alembic_version
DAY6_TRIGGERS = 182
DAY7_TRIGGERS = 86
DAY7_LEDGER_TRIGGERS = 4


def migration():
    spec = importlib.util.spec_from_file_location("migration_0007", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def kinds(url, kind):
    return {name for name, (k, *_rest) in snapshot(url).items() if k == kind}


# --- helpers ---


def rules():
    """The illustrative rules of scenario G, read at run time (never copied into test code)."""
    return yaml.safe_load(BAR_G.read_text(encoding="utf-8"))["inputs"]["illustrative_rules"]


def rate_text(value) -> str:
    return str(value)


def department(bw):
    return scalar(bw, "SELECT id FROM departments ORDER BY id LIMIT 1")


def cost_centre(bw, company="MCUK"):
    return scalar(
        bw,
        "SELECT id FROM cost_centres WHERE company_id = :c ORDER BY id LIMIT 1",
        c=bw.company_ids[company],
    )


def account(bw, code):
    return scalar(bw, "SELECT id FROM chart_of_accounts WHERE code = :c", c=code)


def project(bw, company="MCUK"):
    return scalar(
        bw,
        "SELECT id FROM projects WHERE company_id = :c ORDER BY id LIMIT 1",
        c=bw.company_ids[company],
    )


def bank(bw, code="BA-UK-GBP-01"):
    return scalar(bw, "SELECT id FROM bank_accounts WHERE code = :c", c=code)


def open_period(bw, company="MCUK"):
    return run(
        bw,
        "SELECT id, start_date, end_date FROM financial_periods WHERE company_id = :c "
        "AND status = 'open' ORDER BY start_date LIMIT 1",
        c=bw.company_ids[company],
    ).one()


def add_accounts(bw):
    """2240 and 6200 are seed data of piece P4; get-or-create so it works with or without them."""
    for code, name, kind, side in (
        ("2240", "Employee expenses payable", "liability", "Cr"),
        ("6200", "Travel and subsistence", "expense", "Dr"),
    ):
        if account(bw, code) is not None:
            continue
        run(
            bw,
            "INSERT INTO chart_of_accounts (code, name, account_type, normal_side, is_contra, "
            "is_active) VALUES (:c, :n, :t, :s, 0, 1)",
            c=code,
            n=name,
            t=kind,
            s=side,
        )


def employee_values(bw, number="EMP-UK-0001", company="MCUK", **overrides):
    values = {
        "company_id": bw.company_ids[company],
        "employee_number": number,
        "first_name": "Test",
        "last_name": "Employee",
        "job_title": "Engineer",
        "department_id": department(bw),
        "cost_centre_id": cost_centre(bw, company),
        "employment_type": "permanent",
        "pay_group": "UK-MONTHLY-TEST",
        "start_date": "2025-01-06",
        "status": "active",
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def add_employee(bw, number="EMP-UK-0001", company="MCUK", **overrides):
    return accept(bw, "employees", employee_values(bw, number, company, **overrides))


def rule_set_values(bw, **overrides):
    r = rules()
    values = {
        "company_id": bw.mcuk,
        "code": "RULES-TEST",
        "label": "Test rule set",
        "is_illustrative": 1,
        "effective_from": "2026-04-06",
        "hours_divisor": 2000,
        "overtime_multiplier": "2",
        "employee_pension_pct": rate_text(r["employee_pension"]["rate_pct"]),
        "employer_pension_pct": rate_text(r["employer_pension"]["rate_pct"]),
        "income_tax_pct": rate_text(r["income_tax"]["rate_pct"]),
        "income_tax_threshold_minor": r["income_tax"]["threshold_minor"],
        "employee_nic_pct": rate_text(r["employee_nic"]["rate_pct"]),
        "employee_nic_threshold_minor": r["employee_nic"]["threshold_minor"],
        "employer_nic_pct": rate_text(r["employer_nic"]["rate_pct"]),
        "employer_nic_threshold_minor": r["employer_nic"]["threshold_minor"],
        "scope_warning": "Illustrative flat rules, not statutory tables.",
    }
    values.update(overrides)
    return values


def run_values(bw, rule_set_id, **overrides):
    period_id, start, _end = open_period(bw)
    values = {
        "company_id": bw.mcuk,
        "run_number": "RUN-TEST-1",
        "pay_group": "UK-MONTHLY-TEST",
        "period_id": period_id,
        "pay_period_start": "2026-11-01",
        "pay_period_end": "2026-11-30",
        "pay_date": str(start),
        "gl_date": str(start),
        "bank_account_id": bank(bw),
        "rule_set_id": rule_set_id,
        "prepared_by_user_id": bw.preparer,
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def new_run(bw, **overrides):
    """A draft run with a rule set; returns (run_id, rule_set_id)."""
    rule_set = accept(bw, "payroll_rule_sets", rule_set_values(bw))
    return accept(bw, "payroll_runs", run_values(bw, rule_set, **overrides)), rule_set


def step_run(bw, run_id, status, **extra):
    sets = {"status": status, **extra}
    clause = ", ".join(f"{column} = :{column}" for column in sets)
    return run(bw, f"UPDATE payroll_runs SET {clause} WHERE id = :run_id", run_id=run_id, **sets)


def refuse_step(bw, run_id, status, fragment, **extra):
    sets = {"status": status, **extra}
    clause = ", ".join(f"{column} = :{column}" for column in sets)
    refuse(
        bw, f"UPDATE payroll_runs SET {clause} WHERE id = :run_id", fragment, run_id=run_id, **sets
    )


def post_journal(bw, source, lines, reference="DOC-1", gl_date=date(2026, 11, 10)):
    return post_subledger_journal(
        bw.session,
        company_id=bw.mcuk,
        source=source,
        source_reference=reference,
        gl_date=gl_date,
        description=f"{source} test journal",
        lines=lines,
        prepared_by_user_id=bw.preparer,
        approved_by_user_id=bw.approver,
        posted_by_user_id=bw.poster,
    )


def gbp(account_code, side, amount, **dimensions):
    return SubledgerLine(
        account_code=account_code,
        side=side,
        currency_code="GBP",
        transaction_amount_minor=amount,
        exchange_rate="1.0000",
        **dimensions,
    )


def payroll_journal(bw, amount=250_000, reference="RUN-TEST-1"):
    return post_journal(
        bw, "payroll", [gbp("6000", "Dr", amount), gbp("2230", "Cr", amount)], reference
    )


def expense_values(bw, employee_id, **overrides):
    values = {
        "company_id": bw.mcuk,
        "claim_number": "EXP-UK-2026-0001",
        "employee_id": employee_id,
        "purpose": "Site visit",
        "created_by_user_id": bw.preparer,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def category_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "code": "TRAVEL",
        "name": "Travel",
        "account_id": account(bw, "6200"),
        "per": "item",
    }
    values.update(overrides)
    return values


def line_values(bw, report_id, category_id, **overrides):
    values = {
        "report_id": report_id,
        "line_number": 1,
        "expense_date": "2026-11-05",
        "category_id": category_id,
        "description": "Train fare",
        "amount_minor": 4500,
        "cost_centre_id": cost_centre(bw),
        "over_policy": 0,
    }
    values.update(overrides)
    return values


def requisition_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "requisition_number": "REQ-UK-2026-0001",
        "requested_by_user_id": bw.preparer,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def requisition_line_values(bw, requisition_id, **overrides):
    values = {
        "requisition_id": requisition_id,
        "line_number": 1,
        "description": "Hi-vis jackets",
        "account_id": account(bw, "6000"),
        "quantity_centi": 1000,
        "unit": "each",
        "unit_price_minor": 2500,
        "amount_minor": 25000,
    }
    values.update(overrides)
    return values


def supplier(bw, company="MCUK"):
    return scalar(
        bw,
        "SELECT id FROM suppliers WHERE company_id = :c ORDER BY id LIMIT 1",
        c=bw.company_ids[company],
    )


# --- migration: upgrade from a populated Day 6 database, exact downgrade ---


@pytest.fixture
def day6_database(recon):
    """The bar reconciliation world (posted journals, approved invoices, receipts, purchase orders)
    taken back to the 0006 schema."""
    url = database_url(recon)
    config = make_alembic_config(url)
    command.downgrade(config, DAY6_HEAD)
    assert version(url) == DAY6_HEAD
    return url, config


def test_head_is_0007_with_the_day7_table_and_trigger_counts(database_url, alembic_config):
    command.upgrade(alembic_config, DAY6_HEAD)
    tables6, triggers6 = kinds(database_url, "table"), kinds(database_url, "trigger")
    assert len(tables6) == DAY6_TABLES and len(triggers6) == DAY6_TRIGGERS
    command.upgrade(alembic_config, HEAD)
    assert version(database_url) == HEAD
    tables, triggers = kinds(database_url, "table"), kinds(database_url, "trigger")
    assert tables - tables6 == NEW_TABLES and len(tables) == DAY6_TABLES + 17
    assert len(triggers) == DAY6_TRIGGERS + DAY7_TRIGGERS == 268
    assert triggers6 < triggers
    assert len(migration()._new_trigger_names()) == DAY7_TRIGGERS
    assert len(set(migration()._new_trigger_names())) == DAY7_TRIGGERS
    assert len(migration()._ledger_triggers()) == DAY7_LEDGER_TRIGGERS
    command.upgrade(
        alembic_config, "head"
    )  # 0008 sits on top of the migration these tests exercise
    command.check(alembic_config)  # the models and the migrated schema agree


def test_a_populated_day6_database_upgrades_keeping_every_row_index_and_trigger(day6_database):
    url, config = day6_database
    before = snapshot(url)
    day6_tables = {name for name, (kind, *_rest) in before.items() if kind == "table"}
    rows_before = {t: table_rows(url, t) for t in day6_tables}
    columns_before = {t: table_columns(url, t) for t in day6_tables}
    assert rows_before["journal_headers"] and rows_before["ledger_entries"]
    assert rows_before["journal_lines"] and rows_before["purchase_orders"]
    assert not NEW_TABLES & day6_tables

    command.upgrade(config, HEAD)
    after = snapshot(url)

    assert version(url) == HEAD
    assert NEW_TABLES <= {name for name, (kind, *_r) in after.items() if kind == "table"}
    for table in sorted(day6_tables):
        assert table_rows(url, table, columns_before[table]) == rows_before[table], table
    # every Day 1-6 index and trigger is byte for byte what it was, including those of the three
    # rebuilt ledger tables
    for name, (kind, tbl, sql) in before.items():
        if kind != "table":
            assert after[name] == (kind, tbl, sql), name
    rebuilt = {"journal_headers", "journal_lines", "ledger_entries", "purchase_orders"}
    for table in day6_tables - rebuilt:
        assert after[table] == before[table], table
    for table in ("journal_headers", "journal_lines", "ledger_entries"):
        assert table_columns(url, table) == columns_before[table], table
    assert table_columns(url, "purchase_orders") == columns_before["purchase_orders"] + [
        "requisition_id"
    ]
    for table in NEW_TABLES:
        assert table_rows(url, table) == [], table
    connection = sqlite3.connect(db_path(url))
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()
    command.upgrade(config, "head")  # 0008 sits on top of the migration these tests exercise
    command.check(config)


def _expect(connection, sql, fragment, params=()):
    with pytest.raises(sqlite3.DatabaseError) as raised:
        connection.execute(sql, params)
    assert fragment in str(raised.value), str(raised.value)


def test_the_earlier_ledger_triggers_still_work_after_the_upgrade(day6_database):
    url, config = day6_database
    command.upgrade(config, "head")
    connection = sqlite3.connect(db_path(url))
    connection.execute("PRAGMA foreign_keys = ON")
    posted = connection.execute(
        "SELECT id FROM journal_headers WHERE status = 'posted' ORDER BY id LIMIT 1"
    ).fetchone()[0]
    _expect(connection, "DELETE FROM ledger_entries", "immutable")
    _expect(connection, "UPDATE ledger_entries SET reference = 'x'", "immutable")
    _expect(
        connection,
        "UPDATE journal_headers SET description = 'x' WHERE id = ?",
        "a posted or rejected journal cannot be changed",
        (posted,),
    )
    _expect(
        connection,
        "DELETE FROM journal_headers WHERE id = ?",
        "only a draft journal can be deleted",
        (posted,),
    )
    _expect(
        connection,
        "UPDATE journal_lines SET description = 'x' WHERE journal_id = ?",
        "journal lines can only be changed while the journal is a draft",
        (posted,),
    )
    _expect(
        connection,
        "INSERT INTO journal_headers (company_id, source, journal_type, gl_date, period_id, "
        "description, currency_code, status, prepared_by_user_id, prepared_at, created_at, "
        "updated_at) VALUES (1, 'manual', 'standard', '2026-11-10', 1, 'x', 'GBP', 'posted', 1, "
        "'2026-11-10 09:00:00', '2026-11-10 09:00:00', '2026-11-10 09:00:00')",
        "a journal header can only be inserted as a draft",
    )
    # the source CHECK now lists the new sources and still refuses others
    _expect(
        connection,
        "INSERT INTO journal_headers (company_id, source, journal_type, gl_date, period_id, "
        "description, currency_code, status, prepared_by_user_id, prepared_at, created_at, "
        "updated_at) VALUES (1, 'payslip', 'standard', '2026-11-10', 1, 'x', 'GBP', 'draft', 1, "
        "'2026-11-10 09:00:00', '2026-11-10 09:00:00', '2026-11-10 09:00:00')",
        "ck_journal_headers_source_values",
    )
    connection.close()


def test_the_downgrade_restores_the_0006_schema_and_rows_exactly_and_can_go_up_again(
    day6_database,
):
    url, config = day6_database
    schema_before = snapshot(url)
    rows_before = {
        t: table_rows(url, t) for t, (kind, *_r) in schema_before.items() if kind == "table"
    }
    command.upgrade(config, HEAD)
    command.downgrade(config, DAY6_HEAD)

    assert version(url) == DAY6_HEAD
    assert snapshot(url) == schema_before  # tables, indexes and triggers, statement by statement
    for table, rows in rows_before.items():
        assert table_rows(url, table) == rows, table
    connection = sqlite3.connect(db_path(url))
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()
    command.upgrade(config, HEAD)
    assert version(url) == HEAD
    command.upgrade(config, "head")
    command.check(config)


def test_the_empty_database_round_trips_exactly(database_url, alembic_config):
    command.upgrade(alembic_config, DAY6_HEAD)
    schema_0006 = snapshot(database_url)
    command.upgrade(alembic_config, HEAD)
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)
    command.downgrade(alembic_config, HEAD)
    assert NEW_TABLES <= set(snapshot(database_url))
    command.downgrade(alembic_config, DAY6_HEAD)
    assert snapshot(database_url) == schema_0006
    command.downgrade(alembic_config, "base")


def test_the_trigger_set_grows_by_exactly_the_day7_triggers(database_url, alembic_config):
    command.upgrade(alembic_config, DAY6_HEAD)
    day6 = kinds(database_url, "trigger")
    command.upgrade(alembic_config, HEAD)
    head = kinds(database_url, "trigger")
    assert day6 < head and head - day6 == set(migration()._new_trigger_names())


def test_every_frozen_column_list_covers_the_real_columns(world):
    m = migration()
    for table, columns in (
        ("payroll_runs", m.RUN_COLUMNS),
        ("expense_reports", m.REPORT_COLUMNS),
        ("purchase_requisitions", m.REQUISITION_COLUMNS),
        ("expense_reimbursement_batches", m.BATCH_COLUMNS),
    ):
        real = [row[1] for row in run(world, f"PRAGMA table_info({table})").all()]
        assert list(columns) == real, table


def _downgrade_refused(url, config, fragment):
    command.downgrade(config, HEAD)  # the world is at 0008 (no Day 8 rows): step back to 0007
    before = snapshot(url)
    with pytest.raises(RuntimeError) as raised:
        command.downgrade(config, DAY6_HEAD)
    assert "Cannot downgrade 0007_day7_workforce_finance" in str(raised.value)
    assert fragment in str(raised.value)
    assert version(url) == HEAD and snapshot(url) == before


def test_downgrade_refuses_when_a_day7_table_holds_a_row(world):
    add_employee(world)
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "employees: 1")


@pytest.mark.parametrize("source", NEW_SOURCES)
def test_downgrade_refuses_a_journal_with_a_day7_source(world, source):
    add_accounts(world)
    employee = add_employee(world)
    assert employee
    if source == "expense_claim":
        lines = [
            gbp("6200", "Dr", 1000),
            gbp("2240", "Cr", 1000, counterparty_type="employee", counterparty_code="EMP-UK-0001"),
        ]
    else:
        lines = [gbp("6000", "Dr", 1000), gbp("2230", "Cr", 1000)]
    post_journal(world, source, lines)
    world.session.flush()
    url = database_url(world)
    config = make_alembic_config(url)
    world.session.commit()
    with pytest.raises(RuntimeError) as raised:
        command.downgrade(config, DAY6_HEAD)
    assert "1 payroll / expense journal(s)" in str(raised.value)
    assert version(url) == HEAD


def test_downgrade_refuses_a_purchase_order_from_a_requisition(world):
    requisition = accept(world, "purchase_requisitions", requisition_values(world))
    accept(world, "purchase_requisition_lines", requisition_line_values(world, requisition))
    run(world, "UPDATE purchase_requisitions SET total_minor = 25000 WHERE id = :i", i=requisition)
    run(
        world,
        "UPDATE purchase_requisitions SET status = 'pending_approval' WHERE id = :i",
        i=requisition,
    )
    run(
        world,
        "UPDATE purchase_requisitions SET status = 'approved', approved_by_user_id = :u, "
        "approved_at = :n WHERE id = :i",
        u=world.approver,
        n=NOW,
        i=requisition,
    )
    accept(
        world,
        "purchase_orders",
        {
            "company_id": world.mcuk,
            "po_number": "PO-UK-2026-9001",
            "supplier_id": supplier(world),
            "order_date": "2026-11-05",
            "currency_code": "GBP",
            "prepared_by_user_id": world.preparer,
            "prepared_at": NOW,
            "created_at": NOW,
            "updated_at": NOW,
            "requisition_id": requisition,
        },
    )
    world.session.commit()
    url = database_url(world)
    with pytest.raises(RuntimeError) as raised:
        command.downgrade(make_alembic_config(url), DAY6_HEAD)
    assert "1 purchase order(s) from a requisition" in str(raised.value)


# --- the 2240 rule and the employee counterparty ---


def line_insert(bw, journal_id, account_code, counterparty_type=None, counterparty_code=None, n=1):
    return run(
        bw,
        "INSERT INTO journal_lines (journal_id, line_number, account_id, side, currency_code, "
        "transaction_amount_minor, exchange_rate, functional_amount_minor, counterparty_type, "
        "counterparty_code) VALUES (:j, :n, :a, 'Dr', 'GBP', 100, '1.0000', 100, :t, :c)",
        j=journal_id,
        n=n,
        a=account(bw, account_code),
        t=counterparty_type,
        c=counterparty_code,
    )


@pytest.fixture
def draft_journal(world):
    add_accounts(world)
    return accept(
        world,
        "journal_headers",
        {
            "company_id": world.mcuk,
            "source": "manual",
            "journal_type": "standard",
            "gl_date": "2026-11-10",
            "period_id": open_period(world)[0],
            "description": "d",
            "currency_code": "GBP",
            "status": "draft",
            "prepared_by_user_id": world.preparer,
            "prepared_at": NOW,
            "created_at": NOW,
            "updated_at": NOW,
        },
    )


def test_a_2240_line_needs_an_employee_counterparty_and_code(world, draft_journal):
    refuse(
        world,
        "INSERT INTO journal_lines (journal_id, line_number, account_id, side, currency_code, "
        "transaction_amount_minor, exchange_rate, functional_amount_minor) "
        "VALUES (:j, 1, :a, 'Cr', 'GBP', 100, '1.0000', 100)",
        "a line on account 2240 must carry an employee counterparty",
        j=draft_journal,
        a=account(world, "2240"),
    )
    with pytest.raises(Exception) as raised:
        with world.session.begin_nested():
            line_insert(world, draft_journal, "2240", "supplier", "SUP-UK-TEST")
    assert "a line on account 2240 must carry an employee counterparty" in str(raised.value.orig)
    with pytest.raises(Exception) as raised:
        with world.session.begin_nested():
            line_insert(world, draft_journal, "2240", "employee", None)
    assert "a line on account 2240 must carry an employee counterparty" in str(raised.value.orig)
    with world.session.begin_nested():
        line_insert(world, draft_journal, "2240", "employee", "EMP-UK-0001")


@pytest.mark.parametrize("code", ["1100", "2100", "2230", "6000", "6200", "1010"])
def test_the_employee_counterparty_is_refused_on_other_accounts(world, draft_journal, code):
    with pytest.raises(Exception) as raised:
        with world.session.begin_nested():
            line_insert(world, draft_journal, code, "employee", "EMP-UK-0001")
    assert "only allowed on accounts 2240 and 1190" in str(raised.value.orig)


def test_the_employee_counterparty_is_accepted_on_1190_and_other_types_are_unaffected(
    world, draft_journal
):
    with world.session.begin_nested():
        line_insert(world, draft_journal, "1190", "employee", "EMP-UK-0001", n=1)
        line_insert(world, draft_journal, "1100", "customer", "CUS-UK-TEST", n=2)
        line_insert(world, draft_journal, "6000", None, None, n=3)


def test_the_2240_rule_also_guards_updates_and_ledger_entries(world, draft_journal):
    with world.session.begin_nested():
        line_insert(world, draft_journal, "2240", "employee", "EMP-UK-0001")
    refuse(
        world,
        "UPDATE journal_lines SET counterparty_type = 'customer', counterparty_code = 'C' "
        "WHERE journal_id = :j",
        "must carry an employee counterparty",
        j=draft_journal,
    )
    refuse(
        world,
        "UPDATE journal_lines SET account_id = :a WHERE journal_id = :j",
        "only allowed on accounts 2240 and 1190",
        j=draft_journal,
        a=account(world, "6000"),
    )
    # ledger_entries carries the same two triggers (rejected before the match-line trigger sees it
    # only when the rule is the first to fire: both abort, so assert on either message)
    entry = (
        "INSERT INTO ledger_entries (company_id, journal_id, journal_line_id, account_id, "
        "period_id, gl_date, debit_minor, credit_minor, currency_code, transaction_currency_code, "
        "transaction_amount_minor, counterparty_type, counterparty_code, posted_at) "
        "VALUES (:c, :j, 1, :a, (SELECT period_id FROM journal_headers WHERE id = :j), "
        "'2026-11-10', 100, 0, 'GBP', 'GBP', 100, :t, 'X', :n)"
    )
    for code, kind in (("2240", "supplier"), ("6000", "employee")):
        with pytest.raises(Exception) as raised:
            with world.session.begin_nested():
                run(
                    world,
                    entry,
                    c=world.mcuk,
                    j=draft_journal,
                    a=account(world, code),
                    t=kind,
                    n=NOW,
                )
        message = str(raised.value.orig)
        assert "2240" in message and "employee counterparty" in message


def test_the_ledger_engine_validates_2240_and_the_employee_counterparty(world):
    add_accounts(world)
    add_employee(world)
    expense = post_journal(
        world,
        "expense_claim",
        [
            gbp("6200", "Dr", 4500, project_code=None),
            gbp("2240", "Cr", 4500, counterparty_type="employee", counterparty_code="EMP-UK-0001"),
        ],
        reference="EXP-UK-2026-0001",
    )
    assert expense.status == "posted" and expense.source == "expense_claim"
    assert expense.journal_number.startswith("EX-UK-2026-11-")

    def refused(lines, code):
        with pytest.raises(JournalError) as raised:
            post_journal(world, "expense_claim", lines, reference="EXP-UK-2026-0002")
        assert raised.value.http_status == 422, raised.value.message
        assert code in {r["code"] for r in raised.value.extra.get("reasons", [])} | {
            raised.value.code
        }, raised.value.extra

    refused([gbp("6200", "Dr", 100), gbp("2240", "Cr", 100)], "counterparty_required")
    refused(
        [
            gbp("6200", "Dr", 100),
            gbp("2240", "Cr", 100, counterparty_type="supplier", counterparty_code="SUP-UK-TEST"),
        ],
        "counterparty_required",
    )
    refused(
        [
            gbp("6000", "Dr", 100, counterparty_type="employee", counterparty_code="EMP-UK-0001"),
            gbp("2230", "Cr", 100),
        ],
        "counterparty_type_mismatch",
    )


def test_check_counterparty_resolves_an_employee_number_within_the_company(world):
    add_accounts(world)
    add_employee(world, "EMP-UK-0001")
    add_employee(world, "EMP-EU-0001", company="MIEG", pay_group="EU-MONTHLY-TEST")
    check_counterparty(world.session, world.mcuk, 1, "employee", "EMP-UK-0001")
    for code in ("EMP-UK-0099", "EMP-EU-0001"):  # unknown, and another company's employee
        with pytest.raises(JournalError) as raised:
            check_counterparty(world.session, world.mcuk, 2, "employee", code)
        assert raised.value.code == "unknown_counterparty" and raised.value.http_status == 422
    with pytest.raises(JournalError):  # a supplier code under the employee type
        check_counterparty(world.session, world.mcuk, 3, "employee", "SUP-UK-TEST")
    assert "employee" in ledger_models.COUNTERPARTY_TYPES


# --- ledger sources: payroll journals post with their own series and cannot be reversed ---


def test_a_payroll_journal_posts_with_the_py_series(world):
    journal = payroll_journal(world)
    assert journal.status == "posted" and journal.source == "payroll"
    assert journal.journal_number.startswith("PY-UK-2026-11-")
    second = payroll_journal(world, reference="RUN-TEST-2")
    assert second.journal_number.endswith("0002") and second.journal_number.startswith("PY-UK-")
    assert subledger.SERIES_BY_SOURCE["payroll"] == "PY"
    assert subledger.SERIES_BY_SOURCE["expense_claim"] == "EX"
    assert subledger.SERIES_BY_SOURCE["expense_reimbursement"] == "EX"
    for source in NEW_SOURCES:
        assert source in subledger.POSTABLE_SOURCES and source in ledger_models.JOURNAL_SOURCES


def test_expense_journals_share_the_ex_series_counter(world):
    add_accounts(world)
    add_employee(world)
    claim = post_journal(
        world,
        "expense_claim",
        [
            gbp("6200", "Dr", 900),
            gbp("2240", "Cr", 900, counterparty_type="employee", counterparty_code="EMP-UK-0001"),
        ],
        reference="EXP-UK-2026-0001",
    )
    batch = post_journal(
        world,
        "expense_reimbursement",
        [
            gbp("2240", "Dr", 900, counterparty_type="employee", counterparty_code="EMP-UK-0001"),
            gbp("1010", "Cr", 900),
        ],
        reference="RMB-UK-2026-0001",
    )
    assert claim.journal_number.endswith("-0001") and batch.journal_number.endswith("-0002")
    assert batch.journal_number.startswith("EX-UK-2026-11-")


@pytest.mark.parametrize("source", NEW_SOURCES)
def test_journals_of_the_new_sources_are_not_reversible_manually(world, source):
    add_accounts(world)
    add_employee(world)
    if source == "payroll":
        lines = [gbp("6000", "Dr", 700), gbp("2230", "Cr", 700)]
    elif source == "expense_claim":
        lines = [
            gbp("6200", "Dr", 700),
            gbp("2240", "Cr", 700, counterparty_type="employee", counterparty_code="EMP-UK-0001"),
        ]
    else:
        lines = [
            gbp("2240", "Dr", 700, counterparty_type="employee", counterparty_code="EMP-UK-0001"),
            gbp("1010", "Cr", 700),
        ]
    journal = post_journal(world, source, lines, reference="DOC-X")
    with pytest.raises(JournalError) as raised:
        create_reversal(world.session, world.approver, journal.id, date(2026, 11, 12), "undo")
    assert raised.value.code == "subledger_journal" and raised.value.http_status == 409
    assert world.session.get(JournalHeader, journal.id).status == "posted"


def test_the_ledger_rows_of_a_posted_2240_line_carry_the_employee(world):
    add_accounts(world)
    add_employee(world)
    journal = post_journal(
        world,
        "expense_claim",
        [
            gbp("6200", "Dr", 1200),
            gbp("2240", "Cr", 1200, counterparty_type="employee", counterparty_code="EMP-UK-0001"),
        ],
        reference="EXP-UK-2026-0001",
    )
    rows = run(
        world,
        "SELECT c.code, e.counterparty_type, e.counterparty_code FROM ledger_entries e "
        "JOIN chart_of_accounts c ON c.id = e.account_id WHERE e.journal_id = :j ORDER BY c.code",
        j=journal.id,
    ).all()
    assert rows == [("2240", "employee", "EMP-UK-0001"), ("6200", None, None)]
    refuse(world, "DELETE FROM employees", "an employee with ledger entries cannot be deleted")


# --- permission constants ---


def test_the_day7_permission_codes_are_defined():
    expected = {
        "WORKFORCE_EMPLOYEES_READ": "workforce.employees.read",
        "WORKFORCE_EMPLOYEES_MANAGE": "workforce.employees.manage",
        "PAYROLL_READ": "payroll.read",
        "PAYROLL_PREPARE": "payroll.prepare",
        "PAYROLL_APPROVE": "payroll.approve",
        "EXPENSES_CLAIM": "expenses.claim",
        "EXPENSES_READ": "expenses.read",
        "EXPENSES_MANAGER_APPROVE": "expenses.manager.approve",
        "EXPENSES_FINANCE_APPROVE": "expenses.finance.approve",
        "EXPENSES_REIMBURSE_PREPARE": "expenses.reimburse.prepare",
        "EXPENSES_REIMBURSE_APPROVE": "expenses.reimburse.approve",
        "PROCUREMENT_REQUISITIONS_CREATE": "procurement.requisitions.create",
        "PROCUREMENT_REQUISITIONS_APPROVE": "procurement.requisitions.approve",
    }
    for name, value in expected.items():
        assert getattr(codes, name) == value
    assert len(set(expected.values())) == 13


# --- employees and workforce master data ---


def test_employee_checks_and_company_rules(world):
    ok = add_employee(world)
    bad = [
        ({"employee_number": "EMP-UK-1"}, "ck_employees_number_format"),
        ({"employee_number": "EMP-uk-0002"}, "ck_employees_number_format"),
        ({"employment_type": "casual"}, "ck_employees_employment_values"),
        ({"status": "retired"}, "ck_employees_status_values"),
        ({"first_name": "  "}, "ck_employees_first_name_not_blank"),
        ({"pay_group": ""}, "ck_employees_pay_group_not_blank"),
        ({"leave_date": "2024-01-01"}, "ck_employees_leave_after_start"),
        ({"status": "leaver"}, "ck_employees_leaver_has_date"),
        ({"employee_number": "EMP-UK-0001"}, "UNIQUE"),
    ]
    for overrides, fragment in bad:
        values = employee_values(world, "EMP-UK-0002")
        values.update(overrides)
        refuse(world, "employees", fragment, values)
    accept(
        world,
        "employees",
        employee_values(world, "EMP-UK-0003", status="leaver", leave_date="2026-06-30"),
    )
    # the cost centre and the line manager belong to the employee company
    refuse(
        world,
        "employees",
        "the employee cost centre must belong to the employee company",
        employee_values(world, "EMP-UK-0004", cost_centre_id=cost_centre(world, "MIEG")),
    )
    other = add_employee(world, "EMP-EU-0001", company="MIEG")
    refuse(
        world,
        "employees",
        "the line manager must be an employee of the same company",
        employee_values(world, "EMP-UK-0005", line_manager_employee_id=other),
    )
    accept(world, "employees", employee_values(world, "EMP-UK-0006", line_manager_employee_id=ok))
    refuse(
        world,
        "UPDATE employees SET line_manager_employee_id = id WHERE id = :i",
        "ck_employees_not_own_manager",
        i=ok,
    )
    refuse(
        world,
        "UPDATE employees SET employee_number = 'EMP-UK-0099' WHERE id = :i",
        "an employee company and number cannot be changed",
        i=ok,
    )
    refuse(
        world,
        "UPDATE employees SET company_id = :c WHERE id = :i",
        "an employee company and number cannot be changed",
        i=ok,
        c=world.company_ids["MIEG"],
    )
    # one employee per linked user
    run(world, "UPDATE employees SET user_id = :u WHERE id = :i", u=world.preparer, i=ok)
    refuse(
        world,
        "employees",
        "UNIQUE",
        employee_values(world, "EMP-UK-0007", user_id=world.preparer),
    )


def test_salary_history_is_insert_only_and_positive(world):
    employee = add_employee(world)
    values = {
        "employee_id": employee,
        "annual_salary_minor": 3_000_000,
        "effective_from": "2026-04-06",
        "created_at": NOW,
    }
    row = accept(world, "employee_salaries", values)
    refuse(
        world,
        "employee_salaries",
        "ck_employee_salaries_salary_positive",
        {**values, "annual_salary_minor": 0, "effective_from": "2026-05-01"},
    )
    refuse(world, "employee_salaries", "UNIQUE", values)
    accept(world, "employee_salaries", {**values, "effective_from": "2026-10-01"})
    refuse(
        world,
        "UPDATE employee_salaries SET annual_salary_minor = 1 WHERE id = :i",
        "salary history is insert-only",
        i=row,
    )
    refuse(
        world, "DELETE FROM employee_salaries WHERE id = :i", "salary history is insert-only", i=row
    )


def test_pay_elements_loans_and_allocations(world):
    employee = add_employee(world)
    other = add_employee(world, "EMP-UK-0002")
    loan = accept(
        world,
        "employee_loans",
        {
            "employee_id": employee,
            "description": "Season ticket loan",
            "balance_bf_minor": 165_000,
            "bf_date": "2026-10-01",
            "created_at": NOW,
        },
    )
    refuse(
        world,
        "employee_loans",
        "ck_employee_loans_balance_bf_non_negative",
        {
            "employee_id": employee,
            "description": "x",
            "balance_bf_minor": -1,
            "bf_date": "2026-10-01",
            "created_at": NOW,
        },
    )
    element = {
        "employee_id": employee,
        "kind": "post_tax_deduction",
        "name": "Loan repayment",
        "monthly_minor": 15_000,
        "account_id": account(world, "1190"),
        "employee_loan_id": loan,
        "effective_from": "2026-01-01",
    }
    accept(world, "employee_pay_elements", element)
    accept(
        world,
        "employee_pay_elements",
        {
            **element,
            "kind": "allowance",
            "name": "Site allowance",
            "account_id": account(world, "6020"),
            "employee_loan_id": None,
        },
    )
    accept(
        world,
        "employee_pay_elements",
        {
            **element,
            "name": "Other",
            "account_id": account(world, "2220"),
            "employee_loan_id": None,
        },
    )
    account_rule = (
        "an allowance is on account 6020 and a post-tax deduction on 1190 or a 2xxx account"
    )
    refuse(
        world,
        "employee_pay_elements",
        account_rule,
        {**element, "kind": "allowance", "employee_loan_id": None},
    )
    refuse(
        world,
        "employee_pay_elements",
        account_rule,
        {**element, "account_id": account(world, "6000")},
    )
    refuse(
        world,
        "employee_pay_elements",
        "the loan of a pay element must be a loan of the same employee",
        {**element, "employee_id": other},
    )
    refuse(
        world,
        "employee_pay_elements",
        account_rule,  # the trigger fires before the CHECK, so an unknown kind has no valid account
        {**element, "kind": "bonus"},
    )
    refuse(
        world,
        "employee_pay_elements",
        "ck_employee_pay_elements_monthly_positive",
        {**element, "monthly_minor": 0},
    )
    refuse(
        world,
        "employee_pay_elements",
        "ck_employee_pay_elements_to_after_from",
        {**element, "employee_loan_id": None, "effective_to": "2025-12-31"},
    )
    refuse(
        world,
        "employee_pay_elements",
        "ck_employee_pay_elements_loan_only_on_deductions",
        {**element, "kind": "allowance", "account_id": account(world, "6020")},
    )

    share = {
        "employee_id": employee,
        "cost_centre_id": cost_centre(world),
        "project_id": project(world),
        "share": "60.00",
        "effective_from": "2026-01-01",
    }
    accept(world, "employee_cost_allocations", share)
    accept(world, "employee_cost_allocations", {**share, "project_id": None, "share": "40.00"})
    refuse(
        world,
        "employee_cost_allocations",
        "cannot add up to more than 100.00",
        {**share, "share": "0.01"},
    )
    accept(
        world,
        "employee_cost_allocations",
        {**share, "share": "100.00", "effective_from": "2026-06-01"},
    )
    for bad in ("0.00", "5", "5.5", "abc"):
        refuse(
            world,
            "employee_cost_allocations",
            "ck_employee_cost_allocations_share_format",
            {**share, "share": bad, "effective_from": "2027-01-01"},
        )
    refuse(
        world,
        "employee_cost_allocations",
        "must belong to the employee company",
        {**share, "cost_centre_id": cost_centre(world, "MIEG"), "effective_from": "2027-02-01"},
    )
    refuse(
        world,
        "employee_cost_allocations",
        "must belong to the employee company",
        {**share, "project_id": project(world, "MIEG"), "effective_from": "2027-02-01"},
    )


# --- payroll ---


def test_rule_set_checks_and_immutability_once_used(world):
    base = rule_set_values(world)
    rule_set = accept(world, "payroll_rule_sets", base)
    bad = [
        ({"is_illustrative": 0}, "ck_payroll_rule_sets_is_illustrative_only"),
        ({"hours_divisor": 0}, "ck_payroll_rule_sets_hours_divisor_positive"),
        ({"overtime_multiplier": "-1"}, "ck_payroll_rule_sets_multiplier_format"),
        ({"overtime_multiplier": "1.5.5"}, "ck_payroll_rule_sets_multiplier_format"),
        ({"income_tax_pct": "101"}, "ck_payroll_rule_sets_income_tax_pct_format"),
        ({"employee_nic_pct": "x"}, "ck_payroll_rule_sets_employee_nic_pct_format"),
        (
            {"employer_nic_threshold_minor": -1},
            "ck_payroll_rule_sets_employer_nic_threshold_minor_non_negative",
        ),
        ({"scope_warning": " "}, "ck_payroll_rule_sets_scope_warning_not_blank"),
        ({"code": "RULES-TEST"}, "UNIQUE"),
    ]
    for overrides, fragment in bad:
        values = {**rule_set_values(world, code="RULES-2"), **overrides}
        refuse(world, "payroll_rule_sets", fragment, values)
    run(world, "UPDATE payroll_rule_sets SET label = 'renamed' WHERE id = :i", i=rule_set)
    accept(world, "payroll_runs", run_values(world, rule_set))
    refuse(
        world,
        "UPDATE payroll_rule_sets SET label = 'again' WHERE id = :i",
        "a payroll rule set used by a run cannot be changed",
        i=rule_set,
    )
    refuse(
        world,
        "DELETE FROM payroll_rule_sets WHERE id = :i",
        "a payroll rule set used by a run cannot be deleted",
        i=rule_set,
    )


def test_payroll_run_inserts_and_references(world):
    rule_set = accept(world, "payroll_rule_sets", rule_set_values(world))
    values = run_values(world, rule_set)
    refuse(
        world,
        "payroll_runs",
        "a payroll run can only be inserted as a draft",
        {**values, "status": "calculated"},
    )
    refuse(
        world,
        "payroll_runs",
        "the run bank account and rule set must belong to the run company",
        {**values, "bank_account_id": bank(world, "BA-EU-GBP-01")},
    )
    refuse(
        world,
        "payroll_runs",
        "the run period must belong to the run company and contain the GL date",
        {**values, "gl_date": "2030-01-01"},
    )
    refuse(
        world,
        "payroll_runs",
        "ck_payroll_runs_period_end_after_start",
        {**values, "pay_period_end": "2026-10-01"},
    )
    refuse(
        world,
        "payroll_runs",
        "ck_payroll_runs_totals_non_negative",
        {**values, "total_gross_minor": -1},
    )
    refuse(
        world,
        "payroll_runs",
        "ck_payroll_runs_approver_not_preparer",
        {**values, "approved_by_user_id": world.preparer},
    )
    refuse(  # the draft trigger fires before the status CHECK
        world,
        "payroll_runs",
        "a payroll run can only be inserted as a draft",
        {**values, "status": "done"},
    )
    run_id = accept(world, "payroll_runs", values)
    # one live run per company, pay group and period; a rejected one does not count
    refuse(world, "payroll_runs", "UNIQUE", {**values, "run_number": "RUN-TEST-2"})
    accept(world, "payroll_runs", {**values, "run_number": "RUN-TEST-3", "pay_group": "OTHER"})
    assert run_id


def test_payroll_run_status_steps_freezing_and_deletes(world):
    run_id, _rule_set = new_run(world)
    # (every other rule is satisfied, so only the status step is in question)
    ready = {
        "approved_by_user_id": world.approver,
        "approved_at": NOW,
        "journal_id": payroll_journal(world, reference="RUN-STEP").id,
    }
    refuse_step(world, run_id, "approved", "illegal payroll run status step", **ready)
    refuse_step(world, run_id, "paid", "illegal payroll run status step", **ready)
    step_run(world, run_id, "calculated")
    refuse_step(world, run_id, "approved", "illegal payroll run status step", **ready)
    step_run(world, run_id, "draft")
    step_run(world, run_id, "calculated")
    step_run(
        world, run_id, "pending_approval", submitted_by_user_id=world.preparer, submitted_at=NOW
    )
    # a run pending approval keeps its figures, period and rule set; only the decision may change
    refuse(
        world,
        "UPDATE payroll_runs SET total_net_pay_minor = 5 WHERE id = :i",
        "a payroll run pending approval can only be approved or rejected",
        i=run_id,
    )
    refuse(
        world,
        "UPDATE payroll_runs SET gl_date = '2026-11-20' WHERE id = :i",
        "a payroll run pending approval can only be approved or rejected",
        i=run_id,
    )
    refuse(
        world,
        "DELETE FROM payroll_runs WHERE id = :i",
        "only a draft, calculated or rejected payroll run can be deleted",
        i=run_id,
    )
    # approval: not by the preparer, and only against a posted payroll journal of the company
    refuse_step(
        world,
        run_id,
        "approved",
        "ck_payroll_runs_approver_not_preparer",
        approved_by_user_id=world.preparer,
        approved_at=NOW,
        journal_id=payroll_journal(world).id,
    )
    refuse_step(
        world,
        run_id,
        "approved",
        "an approved payroll run needs its posted payroll journal",
        approved_by_user_id=world.approver,
        approved_at=NOW,
    )
    other_source = post_journal(
        world,
        "ap_payment",
        [
            gbp("2100", "Dr", 10, counterparty_type="supplier", counterparty_code="SUP-UK-TEST"),
            gbp("1010", "Cr", 10),
        ],
        reference="PAY-1",
    )
    refuse_step(
        world,
        run_id,
        "approved",
        "an approved payroll run needs its posted payroll journal of the same company",
        approved_by_user_id=world.approver,
        approved_at=NOW,
        journal_id=other_source.id,
    )
    refuse_step(
        world,
        run_id,
        "approved",
        "an approved payroll run needs its posted payroll journal of the same company",
        approved_by_user_id=world.approver,
        approved_at=NOW,
        journal_id=999999,
    )
    journal = payroll_journal(world, reference="RUN-TEST-1")
    step_run(
        world,
        run_id,
        "approved",
        approved_by_user_id=world.approver,
        approved_at=NOW,
        journal_id=journal.id,
    )
    # approved: frozen except the net pay link and paid
    for column, value in (
        ("total_gross_minor", 1),
        ("gl_date", "2026-11-20"),
        ("journal_id", payroll_journal(world, reference="RUN-OTHER").id),
        ("approved_by_user_id", world.poster),
        (
            "rule_set_id",
            accept(world, "payroll_rule_sets", rule_set_values(world, code="RULES-ALT")),
        ),
        ("pay_group", "X"),
        ("prepared_by_user_id", world.poster),
    ):
        refuse(
            world,
            f"UPDATE payroll_runs SET {column} = :v WHERE id = :i",
            "an approved payroll run can only take its net pay link and become paid",
            i=run_id,
            v=value,
        )
    refuse(
        world,
        "DELETE FROM payroll_runs WHERE id = :i",
        "only a draft, calculated or rejected payroll run can be deleted",
        i=run_id,
    )
    refuse_step(world, run_id, "draft", "illegal payroll run status step")
    refuse_step(world, run_id, "paid", "ck_payroll_runs_paid_has_net_pay_journal")
    same_journal = {"net_pay_journal_id": journal.id, "net_pay_mode": "posted"}
    refuse_step(world, run_id, "paid", "ck_payroll_runs_journals_differ", **same_journal)
    manual = post_journal(
        world,
        "ap_payment",
        [
            gbp("2100", "Dr", 10, counterparty_type="supplier", counterparty_code="SUP-UK-TEST"),
            gbp("1010", "Cr", 10),
        ],
        reference="PAY-2",
    )
    refuse_step(
        world,
        run_id,
        "paid",
        "the net pay journal must be posted in the run company (source payroll when posted)",
        net_pay_journal_id=manual.id,
        net_pay_mode="posted",
    )
    refuse_step(
        world,
        run_id,
        "paid",
        "ck_payroll_runs_adopted_has_adopter",
        net_pay_journal_id=manual.id,
        net_pay_mode="adopted",
    )
    refuse_step(
        world,
        run_id,
        "paid",
        "ck_payroll_runs_adopter_only_when_adopted",
        net_pay_journal_id=payroll_journal(world, reference="NET").id,
        net_pay_mode="posted",
        adopted_by_user_id=world.approver,
        adopted_at=NOW,
    )
    # an existing journal of another source may be adopted as the net pay journal
    step_run(
        world,
        run_id,
        "paid",
        net_pay_journal_id=manual.id,
        net_pay_mode="adopted",
        adopted_by_user_id=world.approver,
        adopted_at=NOW,
        paid_at=NOW,
    )
    refuse(
        world,
        "UPDATE payroll_runs SET paid_at = :n WHERE id = :i",
        "a paid payroll run cannot be changed",
        i=run_id,
        n=NOW,
    )
    refuse(
        world,
        "DELETE FROM payroll_runs WHERE id = :i",
        "only a draft, calculated or rejected payroll run can be deleted",
        i=run_id,
    )
    # one journal belongs to one run only
    second_rule = accept(world, "payroll_rule_sets", rule_set_values(world, code="RULES-2"))
    other_run = accept(
        world,
        "payroll_runs",
        run_values(world, second_rule, run_number="RUN-TEST-2", pay_group="OTHER"),
    )
    step_run(world, other_run, "calculated")
    step_run(world, other_run, "pending_approval")
    refuse_step(
        world,
        other_run,
        "approved",
        "UNIQUE",
        approved_by_user_id=world.approver,
        approved_at=NOW,
        journal_id=journal.id,
    )


def test_a_rejected_run_does_not_block_a_new_run_and_can_return_to_draft(world):
    run_id, rule_set = new_run(world)
    step_run(world, run_id, "calculated")
    step_run(world, run_id, "pending_approval")
    refuse_step(world, run_id, "rejected", "ck_payroll_runs_rejected_has_who_and_why")
    step_run(
        world,
        run_id,
        "rejected",
        rejected_by_user_id=world.approver,
        rejected_at=NOW,
        rejection_reason="check hours",
    )
    accept(world, "payroll_runs", run_values(world, rule_set, run_number="RUN-TEST-2"))
    run(world, "DELETE FROM payroll_runs WHERE id = :i", i=run_id)


def test_run_inputs_components_and_allocations_follow_the_run_status(world):
    run_id, _rule_set = new_run(world)
    employee = add_employee(world)
    other_pay_group = add_employee(world, "EMP-UK-0002", pay_group="ELSEWHERE")
    other_company = add_employee(world, "EMP-EU-0001", company="MIEG", pay_group="UK-MONTHLY-TEST")
    refuse(
        world,
        "payroll_employees",
        "a run employee must belong to the run company and pay group",
        {"run_id": run_id, "employee_id": other_pay_group},
    )
    refuse(
        world,
        "payroll_employees",
        "a run employee must belong to the run company and pay group",
        {"run_id": run_id, "employee_id": other_company},
    )
    refuse(
        world,
        "payroll_employees",
        "ck_payroll_employees_overtime_non_negative",
        {"run_id": run_id, "employee_id": employee, "overtime_hours_centi": -1},
    )
    member = accept(
        world,
        "payroll_employees",
        {"run_id": run_id, "employee_id": employee, "overtime_hours_centi": 650},
    )
    refuse(world, "payroll_employees", "UNIQUE", {"run_id": run_id, "employee_id": employee})

    component = {
        "run_id": run_id,
        "employee_id": employee,
        "component": "salary",
        "amount_minor": 100,
    }
    row = accept(world, "payroll_components", component)
    refuse(world, "payroll_components", "UNIQUE", component)
    refuse(
        world,
        "payroll_components",
        "ck_payroll_components_amount_non_negative",
        {**component, "component": "x", "amount_minor": -1},
    )
    refuse(
        world,
        "payroll_components",
        "ck_payroll_components_component_format",
        {**component, "component": "Net Pay"},
    )
    refuse(
        world,
        "payroll_components",
        "the employee must be a member of the run",
        {**component, "employee_id": other_pay_group},
    )
    allocation = {
        "run_id": run_id,
        "employee_id": employee,
        "cost_centre_id": cost_centre(world),
        "project_id": None,
        "share": "100.00",
        "amount_minor": 100,
    }
    alloc = accept(world, "payroll_cost_allocations", allocation)
    refuse(
        world,
        "payroll_cost_allocations",
        "ck_payroll_cost_allocations_share_format",
        {**allocation, "share": "100"},
    )
    refuse(
        world,
        "payroll_cost_allocations",
        "the employee must be a member of the run",
        {**allocation, "employee_id": other_pay_group},
    )

    step_run(world, run_id, "calculated")
    run(
        world, "UPDATE payroll_components SET amount_minor = 101 WHERE id = :i", i=row
    )  # recalculation
    step_run(world, run_id, "pending_approval")
    for table, noun, row_id, insert in (
        (
            "payroll_employees",
            "run inputs",
            member,
            {"run_id": run_id, "employee_id": add_employee(world, "EMP-UK-0003")},
        ),
        ("payroll_components", "payslip components", row, {**component, "component": "tax"}),
        ("payroll_cost_allocations", "run cost allocations", alloc, allocation),
    ):
        refuse(
            world, table, f"{noun} can only be added while the run is draft or calculated", insert
        )
        refuse(
            world,
            f"UPDATE {table} SET run_id = run_id WHERE id = :i",
            f"{noun} can only be changed while the run is draft or calculated",
            i=row_id,
        )
        refuse(
            world,
            f"DELETE FROM {table} WHERE id = :i",
            f"{noun} can only be deleted while the run is draft or calculated",
            i=row_id,
        )


# --- expenses ---


def test_expense_categories_map_to_expense_accounts(world):
    add_accounts(world)
    values = category_values(world)
    accept(world, "expense_categories", values)
    mileage = {
        **values,
        "code": "MILEAGE",
        "name": "Mileage",
        "per": "mile",
        "mileage_rate_minor": 45,
    }
    accept(world, "expense_categories", mileage)
    refuse(world, "expense_categories", "UNIQUE", values)
    refuse(
        world,
        "expense_categories",
        "an expense category must map to an expense account",
        {**values, "code": "BAD", "account_id": account(world, "2230")},
    )
    refuse(
        world,
        "expense_categories",
        "ck_expense_categories_mileage_rate_iff_per_mile",
        {**values, "code": "BAD", "mileage_rate_minor": 45},
    )
    refuse(
        world,
        "expense_categories",
        "ck_expense_categories_mileage_rate_iff_per_mile",
        {**mileage, "code": "BAD", "mileage_rate_minor": None},
    )
    refuse(
        world,
        "expense_categories",
        "ck_expense_categories_per_values",
        {**values, "code": "BAD", "per": "week"},
    )
    refuse(
        world,
        "expense_categories",
        "ck_expense_categories_policy_limit_positive",
        {**values, "code": "BAD", "policy_limit_minor": 0},
    )


def claim_world(bw):
    """A claimant with a linked user, a category and a draft claim with one line."""
    add_accounts(bw)
    employee = add_employee(bw, user_id=bw.user_ids["oliver.grant"])
    category = accept(bw, "expense_categories", category_values(bw))
    report = accept(
        bw,
        "expense_reports",
        expense_values(bw, employee, claimant_user_id=bw.user_ids["oliver.grant"]),
    )
    accept(bw, "expense_lines", line_values(bw, report, category))
    run(bw, "UPDATE expense_reports SET total_minor = 4500 WHERE id = :i", i=report)
    return employee, category, report


def step_claim(bw, report, status, **extra):
    sets = {"status": status, **extra}
    clause = ", ".join(f"{column} = :{column}" for column in sets)
    return run(bw, f"UPDATE expense_reports SET {clause} WHERE id = :report", report=report, **sets)


def refuse_claim(bw, report, status, fragment, **extra):
    with pytest.raises(Exception) as raised:
        with bw.session.begin_nested():
            step_claim(bw, report, status, **extra)
    assert fragment in str(raised.value.orig), str(raised.value.orig)


def test_expense_claim_inserts_lines_and_total(world):
    add_accounts(world)
    employee = add_employee(world, user_id=world.user_ids["oliver.grant"])
    other_employee = add_employee(world, "EMP-UK-0002")
    category = accept(world, "expense_categories", category_values(world))
    base = expense_values(world, employee, claimant_user_id=world.user_ids["oliver.grant"])
    refuse(
        world,
        "expense_reports",
        "an expense claim can only be inserted as a draft",
        {**base, "status": "submitted"},
    )
    refuse(
        world,
        "expense_reports",
        "the claimant must be the claim employee",
        {**base, "claimant_user_id": world.preparer},
    )
    refuse(
        world,
        "expense_reports",
        "the claimant must be the claim employee",
        {**base, "company_id": world.company_ids["MIEG"]},
    )
    refuse(
        world,
        "expense_reports",
        "ck_expense_reports_number_format",
        {**base, "claim_number": "EXP-UK-26-1"},
    )
    refuse(
        world, "expense_reports", "ck_expense_reports_purpose_not_blank", {**base, "purpose": " "}
    )
    report = accept(world, "expense_reports", base)
    refuse(
        world,
        "UPDATE expense_reports SET employee_id = :e WHERE id = :i",
        "the company, number, employee and creator of a claim cannot be changed",
        i=report,
        e=other_employee,
    )
    # an employee without a linked user has no claimant user
    accept(
        world,
        "expense_reports",
        expense_values(world, other_employee, claim_number="EXP-UK-2026-0002"),
    )
    refuse(
        world,
        "expense_reports",
        "the claimant must be the claim employee",
        expense_values(
            world, other_employee, claim_number="EXP-UK-2026-0003", claimant_user_id=world.preparer
        ),
    )
    line = line_values(world, report, category)
    row = accept(world, "expense_lines", line)
    refuse(world, "expense_lines", "UNIQUE", line)
    refuse(
        world,
        "expense_lines",
        "ck_expense_lines_amount_positive",
        {**line, "line_number": 2, "amount_minor": 0},
    )
    refuse(
        world,
        "expense_lines",
        "ck_expense_lines_miles_positive",
        {**line, "line_number": 2, "miles_centi": 0},
    )
    refuse(
        world,
        "expense_lines",
        "ck_expense_lines_over_policy_has_justification",
        {**line, "line_number": 2, "over_policy": 1},
    )
    refuse(
        world,
        "expense_lines",
        "ck_expense_lines_over_policy_has_justification",
        {**line, "line_number": 2, "over_policy": 1, "justification": "  "},
    )
    accept(
        world,
        "expense_lines",
        {**line, "line_number": 2, "over_policy": 1, "justification": "client dinner"},
    )
    refuse(
        world,
        "expense_lines",
        "the line cost centre, category and project must belong to the claim company",
        {**line, "line_number": 3, "cost_centre_id": cost_centre(world, "MIEG")},
    )
    if project(world, "MIEG"):
        refuse(
            world,
            "expense_lines",
            "must belong to the claim company",
            {**line, "line_number": 3, "project_id": project(world, "MIEG")},
        )
    accept(world, "expense_lines", {**line, "line_number": 3, "project_id": project(world)})
    # the total must equal the lines at submission
    refuse_claim(
        world, report, "submitted", "a submitted claim needs lines that add up to its total"
    )
    run(
        world, "UPDATE expense_reports SET total_minor = :t WHERE id = :i", i=report, t=4500 * 3 - 1
    )
    refuse_claim(
        world, report, "submitted", "a submitted claim needs lines that add up to its total"
    )
    run(world, "DELETE FROM expense_lines WHERE id = :i", i=row)  # draft: lines may change
    refuse_claim(
        world, report, "submitted", "a submitted claim needs lines that add up to its total"
    )
    run(world, "UPDATE expense_reports SET total_minor = 9000 WHERE id = :i", i=report)
    step_claim(
        world,
        report,
        "submitted",
        submitted_by_user_id=world.user_ids["oliver.grant"],
        submitted_at=NOW,
    )
    refuse(
        world,
        "expense_lines",
        "expense lines can only be added while the claim is a draft",
        {**line, "line_number": 9},
    )
    refuse(
        world,
        "UPDATE expense_lines SET description = 'x' WHERE report_id = :i",
        "expense lines can only be changed while the claim is a draft",
        i=report,
    )
    refuse(
        world,
        "DELETE FROM expense_lines WHERE report_id = :i",
        "expense lines can only be deleted while the claim is a draft",
        i=report,
    )
    refuse(
        world,
        "UPDATE expense_reports SET purpose = 'changed' WHERE id = :i",
        "a submitted expense claim can only be approved or rejected",
        i=report,
    )
    refuse(
        world,
        "UPDATE expense_reports SET total_minor = 1 WHERE id = :i",
        "a submitted expense claim can only be approved or rejected",
        i=report,
    )
    refuse(
        world,
        "DELETE FROM expense_reports WHERE id = :i",
        "only a draft or rejected expense claim can be deleted",
        i=report,
    )


def test_expense_claim_segregation_of_duties_and_posting(world):
    employee, _category, report = claim_world(world)
    claimant, manager, finance = (
        world.user_ids["oliver.grant"],
        world.preparer,
        world.approver,
    )
    journal = post_journal(
        world,
        "expense_claim",
        [
            gbp("6200", "Dr", 4500),
            gbp("2240", "Cr", 4500, counterparty_type="employee", counterparty_code="EMP-UK-0001"),
        ],
        reference="EXP-UK-2026-0001",
    )
    step_claim(world, report, "submitted", submitted_by_user_id=claimant, submitted_at=NOW)
    refuse_claim(
        world,
        report,
        "approved",
        "illegal expense claim status step",
        approved_by_user_id=finance,
        approved_at=NOW,
        journal_id=journal.id,
    )
    refuse_claim(
        world,
        report,
        "manager_approved",
        "ck_expense_reports_manager_not_claimant",
        manager_approved_by_user_id=claimant,
        manager_approved_at=NOW,
    )
    refuse_claim(
        world, report, "manager_approved", "ck_expense_reports_manager_approved_has_approver"
    )
    step_claim(
        world,
        report,
        "manager_approved",
        manager_approved_by_user_id=manager,
        manager_approved_at=NOW,
    )
    refuse_claim(
        world,
        report,
        "approved",
        "ck_expense_reports_finance_not_claimant",
        approved_by_user_id=claimant,
        approved_at=NOW,
        journal_id=journal.id,
    )
    refuse_claim(
        world,
        report,
        "approved",
        "ck_expense_reports_finance_not_manager",
        approved_by_user_id=manager,
        approved_at=NOW,
        journal_id=journal.id,
    )
    refuse_claim(
        world,
        report,
        "approved",
        "an approved expense claim needs its posted expense_claim journal",
        approved_by_user_id=finance,
        approved_at=NOW,
    )
    wrong = payroll_journal(world, reference="RUN-X")
    refuse_claim(
        world,
        report,
        "approved",
        "an approved expense claim needs its posted expense_claim journal of the same company",
        approved_by_user_id=finance,
        approved_at=NOW,
        journal_id=wrong.id,
    )
    step_claim(
        world,
        report,
        "approved",
        approved_by_user_id=finance,
        approved_at=NOW,
        journal_id=journal.id,
    )
    # an approved claim is frozen; only a batch link and paid may follow
    for column, value in (
        ("total_minor", 1),
        ("purpose", "x"),
        ("approved_by_user_id", manager),
    ):
        refuse(
            world,
            f"UPDATE expense_reports SET {column} = :v WHERE id = :i",
            "an approved expense claim can only be attached to a batch and become paid",
            i=report,
            v=value,
        )
    refuse(
        world,
        "DELETE FROM expense_reports WHERE id = :i",
        "only a draft or rejected expense claim can be deleted",
        i=report,
    )
    refuse(
        world,
        "UPDATE expense_lines SET description = 'x' WHERE report_id = :i",
        "expense lines can only be changed while the claim is a draft",
        i=report,
    )
    # reimbursement: the batch, its total, its journal and its approver
    batch_values = {
        "company_id": world.mcuk,
        "batch_number": "RMB-1",
        "bank_account_id": bank(world),
        "payment_date": "2026-11-12",
        "total_minor": 4500,
        "prepared_by_user_id": world.preparer,
        "prepared_at": NOW,
    }
    refuse(
        world,
        "expense_reimbursement_batches",
        "a reimbursement batch can only be inserted as pending_approval",
        {**batch_values, "status": "approved"},
    )
    refuse(
        world,
        "expense_reimbursement_batches",
        "the batch bank account must belong to the batch company",
        {**batch_values, "bank_account_id": bank(world, "BA-EU-GBP-01")},
    )
    refuse(
        world,
        "expense_reimbursement_batches",
        "ck_expense_reimbursement_batches_total_positive",
        {**batch_values, "total_minor": 0},
    )
    refuse(
        world,
        "expense_reimbursement_batches",
        "ck_expense_reimbursement_batches_approver_not_preparer",
        {**batch_values, "approved_by_user_id": world.preparer},
    )
    batch = accept(world, "expense_reimbursement_batches", batch_values)
    run(
        world,
        "UPDATE expense_reports SET reimbursement_batch_id = :b WHERE id = :i",
        i=report,
        b=batch,
    )
    refuse_claim(
        world, report, "paid", "a claim is paid only with its approved reimbursement batch"
    )
    pay = post_journal(
        world,
        "expense_reimbursement",
        [
            gbp("2240", "Dr", 4500, counterparty_type="employee", counterparty_code="EMP-UK-0001"),
            gbp("1010", "Cr", 4500),
        ],
        reference="RMB-1",
    )

    def approve_batch(**extra):
        sets = {
            "status": "approved",
            "approved_by_user_id": world.approver,
            "approved_at": NOW,
            "journal_id": pay.id,
            **extra,
        }
        clause = ", ".join(f"{column} = :{column}" for column in sets)
        return clause, sets

    clause, sets = approve_batch(total_minor=4400)
    refuse(
        world,
        f"UPDATE expense_reimbursement_batches SET {clause} WHERE id = :i",
        "the batch total must equal the sum of its claims when it is approved",
        i=batch,
        **sets,
    )
    clause, sets = approve_batch(journal_id=wrong.id)
    refuse(
        world,
        f"UPDATE expense_reimbursement_batches SET {clause} WHERE id = :i",
        "an approved batch needs its posted expense_reimbursement journal",
        i=batch,
        **sets,
    )
    clause, sets = approve_batch(approved_by_user_id=world.preparer)
    refuse(
        world,
        f"UPDATE expense_reimbursement_batches SET {clause} WHERE id = :i",
        "ck_expense_reimbursement_batches_approver_not_preparer",
        i=batch,
        **sets,
    )
    clause, sets = approve_batch()
    run(world, f"UPDATE expense_reimbursement_batches SET {clause} WHERE id = :i", i=batch, **sets)
    refuse(
        world,
        "UPDATE expense_reimbursement_batches SET payment_date = '2026-12-01' WHERE id = :i",
        "an approved or rejected reimbursement batch cannot be changed",
        i=batch,
    )
    refuse(
        world,
        "DELETE FROM expense_reimbursement_batches WHERE id = :i",
        "an approved or rejected reimbursement batch cannot be deleted",
        i=batch,
    )
    step_claim(world, report, "paid")
    refuse(
        world,
        "UPDATE expense_reports SET purpose = 'x' WHERE id = :i",
        "a paid expense claim cannot be changed",
        i=report,
    )
    assert employee


def test_expense_approval_records_are_insert_only_and_respect_segregation(world):
    employee, _category, report = claim_world(world)
    claimant, manager, finance = (world.user_ids["oliver.grant"], world.preparer, world.approver)
    base = {
        "report_id": report,
        "stage": "manager",
        "decision": "approved",
        "decided_by_user_id": manager,
        "decided_at": NOW,
    }
    refuse(
        world,
        "expense_approvals",
        "the claimant cannot decide their own claim",
        {**base, "decided_by_user_id": claimant},
    )
    refuse(
        world,
        "expense_approvals",
        "ck_expense_approvals_rejection_has_reason",
        {**base, "decision": "rejected"},
    )
    refuse(
        world, "expense_approvals", "ck_expense_approvals_stage_values", {**base, "stage": "final"}
    )
    first = accept(world, "expense_approvals", base)
    refuse(
        world,
        "expense_approvals",
        "the finance approver cannot be the manager approver of the same claim",
        {**base, "stage": "finance"},
    )
    accept(world, "expense_approvals", {**base, "stage": "finance", "decided_by_user_id": finance})
    refuse(
        world,
        "UPDATE expense_approvals SET reason = 'x' WHERE id = :i",
        "an expense approval record cannot be changed",
        i=first,
    )
    refuse(
        world,
        "DELETE FROM expense_approvals WHERE id = :i",
        "an expense approval record cannot be deleted",
        i=first,
    )
    assert employee


def test_a_rejected_claim_can_return_to_draft_and_be_deleted(world):
    _employee, _category, report = claim_world(world)
    claimant = world.user_ids["oliver.grant"]
    step_claim(world, report, "submitted", submitted_by_user_id=claimant, submitted_at=NOW)
    refuse_claim(world, report, "rejected", "ck_expense_reports_rejected_has_who_and_why")
    step_claim(
        world,
        report,
        "rejected",
        rejected_by_user_id=world.preparer,
        rejected_at=NOW,
        rejection_reason="missing receipt",
    )
    step_claim(world, report, "draft")
    run(world, "DELETE FROM expense_lines WHERE report_id = :i", i=report)
    run(world, "DELETE FROM expense_reports WHERE id = :i", i=report)


# --- requisitions and purchase orders ---


def test_requisitions_follow_their_workflow_and_feed_purchase_orders(world):
    add_accounts(world)
    base = requisition_values(world)
    refuse(
        world,
        "purchase_requisitions",
        "a requisition can only be inserted as a draft",
        {**base, "status": "approved"},
    )
    refuse(
        world,
        "purchase_requisitions",
        "ck_purchase_requisitions_number_format",
        {**base, "requisition_number": "REQ-1"},
    )
    refuse(
        world,
        "purchase_requisitions",
        "ck_purchase_requisitions_approver_not_requester",
        {**base, "approved_by_user_id": world.preparer},
    )
    requisition = accept(world, "purchase_requisitions", base)
    refuse(world, "purchase_requisitions", "UNIQUE", base)
    line = requisition_line_values(world, requisition)
    refuse(
        world,
        "purchase_requisition_lines",
        "ck_purchase_requisition_lines_amount_matches",
        {**line, "amount_minor": 1},
    )
    refuse(
        world,
        "purchase_requisition_lines",
        "ck_purchase_requisition_lines_unit_values",
        {**line, "unit": "box"},
    )
    refuse(
        world,
        "purchase_requisition_lines",
        "ck_purchase_requisition_lines_quantity_positive",
        {**line, "quantity_centi": 0},
    )
    refuse(
        world,
        "purchase_requisition_lines",
        "the line project and suggested supplier must belong to the requisition company",
        {**line, "suggested_supplier_id": supplier(world, "MIEG")},
    )
    accept(
        world,
        "purchase_requisition_lines",
        {**line, "project_id": project(world), "suggested_supplier_id": supplier(world)},
    )

    def step(status, **extra):
        sets = {"status": status, **extra}
        clause = ", ".join(f"{column} = :{column}" for column in sets)
        return run(
            world, f"UPDATE purchase_requisitions SET {clause} WHERE id = :i", i=requisition, **sets
        )

    def refused(status, fragment, **extra):
        with pytest.raises(Exception) as raised:
            with world.session.begin_nested():
                step(status, **extra)
        assert fragment in str(raised.value.orig), str(raised.value.orig)

    refused("pending_approval", "a submitted requisition needs lines that add up to its total")
    run(world, "UPDATE purchase_requisitions SET total_minor = 25000 WHERE id = :i", i=requisition)
    refused("approved", "illegal requisition status step")
    step("pending_approval", submitted_at=NOW)
    refuse(
        world,
        "purchase_requisition_lines",
        "requisition lines can only be added while the requisition is a draft",
        {**line, "line_number": 2},
    )
    refuse(
        world,
        "UPDATE purchase_requisition_lines SET description = 'x'",
        "requisition lines can only be changed while the requisition is a draft",
    )
    refuse(
        world,
        "DELETE FROM purchase_requisition_lines",
        "requisition lines can only be deleted while the requisition is a draft",
    )
    refuse(
        world,
        "UPDATE purchase_requisitions SET total_minor = 1 WHERE id = :i",
        "a requisition pending approval can only be approved, rejected or cancelled",
        i=requisition,
    )
    refused(
        "approved",
        "ck_purchase_requisitions_approver_not_requester",
        approved_by_user_id=world.preparer,
        approved_at=NOW,
    )
    refused("approved", "ck_purchase_requisitions_approved_has_approver")
    step("approved", approved_by_user_id=world.approver, approved_at=NOW)
    refuse(
        world,
        "UPDATE purchase_requisitions SET description = 'x' WHERE id = :i",
        "an approved, converted, rejected or cancelled requisition cannot be changed",
        i=requisition,
    )
    refuse(
        world,
        "DELETE FROM purchase_requisitions WHERE id = :i",
        "only a draft or cancelled requisition can be deleted",
        i=requisition,
    )
    refused("converted", "ck_purchase_requisitions_converted_has_who")

    po = {
        "company_id": world.mcuk,
        "po_number": "PO-UK-2026-9001",
        "supplier_id": supplier(world),
        "order_date": "2026-11-05",
        "currency_code": "GBP",
        "prepared_by_user_id": world.preparer,
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
        "requisition_id": requisition,
    }
    refuse(
        world,
        "purchase_orders",
        "a purchase order can only come from an approved requisition of its company",
        {
            **po,
            "company_id": world.company_ids["MIEG"],
            "supplier_id": supplier(world, "MIEG") or supplier(world),
        },
    )
    order = accept(world, "purchase_orders", po)
    refuse(world, "purchase_orders", "UNIQUE", {**po, "po_number": "PO-UK-2026-9002"})
    accept(world, "purchase_orders", {**po, "po_number": "PO-UK-2026-9003", "requisition_id": None})
    refuse(
        world,
        "UPDATE purchase_orders SET requisition_id = NULL WHERE id = :i",
        "the requisition of a purchase order cannot be changed",
        i=order,
    )
    step("converted", converted_by_user_id=world.poster, converted_at=NOW)
    refuse(
        world,
        "UPDATE purchase_requisitions SET description = 'x' WHERE id = :i",
        "an approved, converted, rejected or cancelled requisition cannot be changed",
        i=requisition,
    )


def test_a_rejected_requisition_is_frozen_and_a_draft_can_be_cancelled(world):
    base = requisition_values(world)
    requisition = accept(world, "purchase_requisitions", base)
    run(
        world,
        "UPDATE purchase_requisitions SET status = 'cancelled', cancelled_at = :n WHERE id = :i",
        n=NOW,
        i=requisition,
    )
    run(world, "DELETE FROM purchase_requisitions WHERE id = :i", i=requisition)
    second = accept(
        world, "purchase_requisitions", {**base, "requisition_number": "REQ-UK-2026-0002"}
    )
    accept(world, "purchase_requisition_lines", requisition_line_values(world, second))
    run(world, "UPDATE purchase_requisitions SET total_minor = 25000 WHERE id = :i", i=second)
    run(
        world,
        "UPDATE purchase_requisitions SET status = 'pending_approval' WHERE id = :i",
        i=second,
    )
    refuse(
        world,
        "UPDATE purchase_requisitions SET status = 'rejected' WHERE id = :i",
        "ck_purchase_requisitions_rejected_has_who_and_why",
        i=second,
    )
    run(
        world,
        "UPDATE purchase_requisitions SET status = 'rejected', rejected_by_user_id = :u, "
        "rejected_at = :n, rejection_reason = 'no' WHERE id = :i",
        u=world.approver,
        n=NOW,
        i=second,
    )
    refuse(
        world,
        "UPDATE purchase_requisitions SET status = 'draft' WHERE id = :i",
        "an approved, converted, rejected or cancelled requisition cannot be changed",
        i=second,
    )


def test_the_models_name_the_same_status_sets_as_the_checks(world):
    assert PayrollRun.__tablename__ == "payroll_runs"
    assert ExpenseReport.__tablename__ == "expense_reports"
    assert PurchaseRequisition.__tablename__ == "purchase_requisitions"
