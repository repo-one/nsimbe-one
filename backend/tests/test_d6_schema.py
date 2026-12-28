"""Day 6 P1 schema: migration 0006 (upgrade from a populated Day 5 database, exact downgrade,
refusals, `alembic check`), the extended tables and every new table, CHECK, unique index and
trigger exercised with raw SQL.

Each refused statement runs in a savepoint and must name the constraint or trigger message it
breaks, next to a valid row that is accepted. Nothing here copies a bar figure.
"""

import importlib.util
import sqlite3
from pathlib import Path

import bank_world
import gl_world
import pytest
from alembic import command
from conftest import make_alembic_config
from test_d5_schema import (
    accept,
    database_url,
    db_path,
    propose,
    refuse,
    run,
    scalar,
    snapshot,
    table_columns,
    table_rows,
    version,
)

from app.models import project_finance as pf

world_template = gl_world.world_template
world = gl_world.world
ap_template = bank_world.ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon

DAY5_HEAD = "0005_day5_fx_treasury"
HEAD = "0006_day6_project_finance"  # the migration these tests exercise (0007 sits on top of it)
NOW = "2026-10-31 09:00:00"
MIGRATION = (
    Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0006_day6_project_finance.py"
)
NEW_TABLES = {
    "project_budgets",
    "project_budget_lines",
    "project_take_ons",
    "project_costs",
    "project_revenue",
    "project_variations",
    "project_forecasts",
    "project_forecast_lines",
    "work_in_progress",
    "project_retention",
}
EXTENDED = {
    "projects": [
        "start_on",
        "planned_completion_on",
        "client_customer_id",
        "project_manager_user_id",
        "description",
    ],
    "contracts": [
        "billing_basis",
        "retention_rate",
        "retention_release_1_share",
        "defects_period_months",
        "expected_completion_on",
    ],
    "contract_milestones": ["planned_on"],
    "customer_invoices": ["invoice_kind"],
}
DAY6_TRIGGER_COUNT = 50


def migration():
    spec = importlib.util.spec_from_file_location("migration_0006", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- helpers ---


def project(bw, code="TIU"):
    return scalar(bw, "SELECT id FROM projects WHERE code = :c", c=code)


def customer(bw):
    return scalar(bw, "SELECT id FROM customers WHERE code = 'CUS-UK-TEST'")


def account(bw, code):
    return scalar(bw, "SELECT id FROM chart_of_accounts WHERE code = :c", c=code)


def closed_date(bw):
    return scalar(
        bw,
        "SELECT end_date FROM financial_periods WHERE company_id = :c AND status = 'closed' "
        "ORDER BY end_date DESC LIMIT 1",
        c=bw.mcuk,
    )


def open_period(bw):
    return run(
        bw,
        "SELECT id, start_date, end_date FROM financial_periods WHERE company_id = :c "
        "AND status = 'open' ORDER BY start_date LIMIT 1",
        c=bw.mcuk,
    ).one()


def decide(bw, table, record_id, status="approved", by=None, **extra):
    """Approve (or post) a pending record as `by` (default: the approver)."""
    sets = {"status": status, "approved_by_user_id": by or bw.approver, "approved_at": NOW}
    sets.update(extra)
    clause = ", ".join(f"{column} = :{column}" for column in sets)
    return run(
        bw, f"UPDATE {table} SET {clause} WHERE id = :record_id", record_id=record_id, **sets
    )


def refuse_decision(bw, table, record_id, fragment, status="approved", by=None, **extra):
    sets = {"status": status, "approved_by_user_id": by or bw.approver, "approved_at": NOW}
    sets.update(extra)
    clause = ", ".join(f"{column} = :{column}" for column in sets)
    refuse(
        bw,
        f"UPDATE {table} SET {clause} WHERE id = :record_id",
        fragment,
        record_id=record_id,
        **sets,
    )


def reject(bw, table, record_id):
    return run(
        bw,
        f"UPDATE {table} SET status = 'rejected', rejected_by_user_id = :u, rejected_at = :n, "
        "rejection_reason = 'no' WHERE id = :i",
        u=bw.approver,
        n=NOW,
        i=record_id,
    )


def who(bw, **overrides):
    values = {"prepared_by_user_id": bw.preparer, "prepared_at": NOW}
    values.update(overrides)
    return values


# --- migration: upgrade from a populated Day 5 database, exact downgrade ---


@pytest.fixture
def day5_database(recon):
    """The bar reconciliation world (posted journals, approved invoices, receipts) taken back to
    the 0005 schema, with a contract and a milestone added at that schema."""
    url = database_url(recon)
    config = make_alembic_config(url)
    command.downgrade(config, DAY5_HEAD)
    assert version(url) == DAY5_HEAD
    connection = sqlite3.connect(db_path(url))
    customer_id, project_id, company_id, user_id = connection.execute(
        "SELECT c.id, p.id, c.company_id, (SELECT min(id) FROM users) FROM customers c "
        "JOIN projects p ON p.company_id = c.company_id ORDER BY c.id, p.id LIMIT 1"
    ).fetchone()
    connection.execute(
        "INSERT INTO contracts (company_id, contract_number, customer_id, project_id, title, "
        "currency_code, contract_value_minor, signed_on, signing_rate, status, created_by_user_id, "
        "created_at) VALUES (?, 'CT-UK-2026-001', ?, ?, 'Day 5 contract', 'GBP', 4000000, "
        "'2026-09-15', '1.0000', 'active', ?, '2026-10-01 09:00:00')",
        (company_id, customer_id, project_id, user_id),
    )
    connection.execute(
        "INSERT INTO contract_milestones (contract_id, code, description, share_percent, "
        "amount_minor) VALUES (1, 'M1', 'Stage 1', '100.00', 4000000)"
    )
    connection.commit()
    connection.close()
    return url, config


def test_a_populated_day5_database_upgrades_keeping_every_row_index_and_trigger(day5_database):
    url, config = day5_database
    before = snapshot(url)
    day5_tables = {name for name, (kind, *_rest) in before.items() if kind == "table"}
    rows_before = {t: table_rows(url, t) for t in day5_tables}
    columns_before = {t: table_columns(url, t) for t in day5_tables}
    assert rows_before["contracts"] and rows_before["contract_milestones"]
    assert rows_before["customer_invoices"] and rows_before["journal_headers"]
    assert rows_before["projects"]
    assert not NEW_TABLES & day5_tables

    command.upgrade(config, HEAD)
    after = snapshot(url)

    assert version(url) == HEAD
    assert NEW_TABLES <= {name for name, (kind, *_r) in after.items() if kind == "table"}
    # every Day 5 row survives with its old columns unchanged
    for table in sorted(day5_tables):
        assert table_rows(url, table, columns_before[table]) == rows_before[table], table
    # nothing is rebuilt: every Day 1-5 index and trigger is byte for byte what it was
    for name, (kind, tbl, sql) in before.items():
        if kind != "table":
            assert after[name] == (kind, tbl, sql), name
    # the four extended tables only gained their columns, after the old ones
    for table, added in EXTENDED.items():
        assert table_columns(url, table) == columns_before[table] + added, table
    for table in NEW_TABLES:
        assert table_rows(url, table) == [], table
    connection = sqlite3.connect(db_path(url))
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()
    command.upgrade(config, "head")  # 0007 sits on top of the migration these tests exercise
    command.check(config)  # the models and the migrated schema agree


def test_existing_rows_read_as_day5_after_the_upgrade(day5_database):
    url, config = day5_database
    command.upgrade(config, HEAD)
    connection = sqlite3.connect(db_path(url))
    contract = connection.execute(
        "SELECT billing_basis, retention_rate, retention_release_1_share, "
        "defects_period_months, expected_completion_on FROM contracts"
    ).fetchall()
    assert contract == [("milestones", "0.00", "50.00", 12, None)]
    assert connection.execute("SELECT planned_on FROM contract_milestones").fetchall() == [(None,)]
    kinds = connection.execute("SELECT DISTINCT invoice_kind FROM customer_invoices").fetchall()
    assert kinds == [("standard",)]
    assert (
        connection.execute("SELECT count(*) FROM customer_invoices").fetchone()[0]
        == connection.execute(
            "SELECT count(*) FROM customer_invoices WHERE invoice_kind = 'standard'"
        ).fetchone()[0]
    )
    nulls = connection.execute(
        "SELECT count(*) FROM projects WHERE start_on IS NOT NULL OR planned_completion_on IS NOT "
        "NULL OR client_customer_id IS NOT NULL OR project_manager_user_id IS NOT NULL "
        "OR description IS NOT NULL"
    ).fetchone()[0]
    assert nulls == 0
    connection.close()


def _expect(connection, sql, fragment, params=()):
    with pytest.raises(sqlite3.DatabaseError) as raised:
        connection.execute(sql, params)
    assert fragment in str(raised.value), str(raised.value)


def test_the_day1_to_day5_triggers_still_work_after_the_upgrade(day5_database):
    url, config = day5_database
    command.upgrade(config, HEAD)
    connection = sqlite3.connect(db_path(url))
    connection.execute("PRAGMA foreign_keys = ON")
    approved = connection.execute(
        "SELECT id FROM customer_invoices WHERE status = 'approved' ORDER BY id LIMIT 1"
    ).fetchone()[0]
    # Day 3: an approved invoice is frozen, an approved one cannot be deleted
    _expect(
        connection,
        "UPDATE customer_invoices SET description = 'x' WHERE id = ?",
        "an approved customer invoice cannot be changed",
        (approved,),
    )
    _expect(
        connection,
        "DELETE FROM customer_invoices WHERE id = ?",
        "only a draft customer invoice can be deleted",
        (approved,),
    )
    # Day 2: posted ledger entries are immutable
    _expect(connection, "DELETE FROM ledger_entries", "immutable")
    # Day 5: the milestone link trigger still compares gross with the milestone amount
    _expect(
        connection,
        "UPDATE contract_milestones SET customer_invoice_id = ?, linked_by_user_id = 1, "
        "linked_at = '2026-10-31 09:00:00' WHERE id = 1",
        "a milestone links an approved invoice of the contract company",
        (approved,),
    )
    # Day 5: contract customer and project belong to the company
    _expect(
        connection,
        "INSERT INTO contracts (company_id, contract_number, customer_id, project_id, title, "
        "currency_code, contract_value_minor, signed_on, signing_rate, created_by_user_id, "
        "created_at) VALUES (999, 'CT-UK-2026-002', 1, 1, 't', 'GBP', 1, '2026-09-15', "
        "'1.0000', 1, '2026-10-01 09:00:00')",
        "the customer and the project must belong to the contract company",
    )
    connection.close()


def test_the_downgrade_restores_the_0005_schema_and_rows_exactly_and_can_go_up_again(
    day5_database,
):
    url, config = day5_database
    schema_before = snapshot(url)
    rows_before = {
        t: table_rows(url, t) for t, (kind, *_r) in schema_before.items() if kind == "table"
    }
    command.upgrade(config, HEAD)
    command.downgrade(config, DAY5_HEAD)

    assert version(url) == DAY5_HEAD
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
    command.upgrade(alembic_config, DAY5_HEAD)
    schema_0005 = snapshot(database_url)
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)
    assert NEW_TABLES <= set(snapshot(database_url))
    command.downgrade(alembic_config, DAY5_HEAD)
    assert snapshot(database_url) == schema_0005
    command.downgrade(alembic_config, "base")


def test_the_trigger_set_grows_by_exactly_the_day6_triggers(database_url, alembic_config):
    command.upgrade(alembic_config, DAY5_HEAD)
    day5 = {n for n, (kind, *_r) in snapshot(database_url).items() if kind == "trigger"}
    command.upgrade(alembic_config, HEAD)
    head = {n for n, (kind, *_r) in snapshot(database_url).items() if kind == "trigger"}
    added = set(migration()._new_trigger_names())
    assert day5 < head and head - day5 == added
    assert len(added) == len(migration()._new_trigger_names()) == DAY6_TRIGGER_COUNT
    assert len(day5) == 132 and len(head) == 132 + DAY6_TRIGGER_COUNT


def _downgrade_refused(url, config, fragment):
    command.downgrade(config, HEAD)  # step back over 0007 (no Day 7 rows) to the 0006 schema
    before = snapshot(url)
    with pytest.raises(RuntimeError) as raised:
        command.downgrade(config, DAY5_HEAD)
    assert "Cannot downgrade 0006_day6_project_finance" in str(raised.value)
    assert fragment in str(raised.value)
    assert version(url) == HEAD and snapshot(url) == before


def test_downgrade_refuses_when_a_day6_table_holds_a_row(world):
    accept(world, "project_budgets", budget_values(world))
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "project_budgets: 1")


def test_downgrade_refuses_a_contract_with_day6_terms(world):
    accept(world, "contracts", contract_values(world, billing_basis="applications"))
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "1 contract(s) with Day 6")


@pytest.mark.parametrize(
    "terms",
    [
        {"retention_rate": "5.00"},
        {"retention_release_1_share": "60.00"},
        {"defects_period_months": 24},
        {"expected_completion_on": "2026-11-20"},
    ],
)
def test_downgrade_refuses_each_kind_of_day6_contract_term(world, terms):
    accept(world, "contracts", contract_values(world, **terms))
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "1 contract(s) with Day 6")


def test_downgrade_refuses_a_milestone_with_a_planned_date(world):
    contract = accept(world, "contracts", contract_values(world))
    accept(world, "contract_milestones", milestone_values(contract, planned_on="2026-12-01"))
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "1 milestone(s) with a planned date")


def test_downgrade_refuses_a_retention_release_invoice(world):
    accept(world, "customer_invoices", invoice_values(world, invoice_kind="retention_release"))
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "1 retention release invoice(s)")


def test_downgrade_keeps_default_contracts_and_drops_project_master_columns(world):
    accept(world, "contracts", contract_values(world))
    run(world, "UPDATE projects SET description = 'demo' WHERE code = 'TIU'")
    url = database_url(world)
    config = make_alembic_config(url)
    command.downgrade(config, DAY5_HEAD)
    assert len(table_rows(url, "contracts")) == 1
    assert "description" not in table_columns(url, "projects")
    assert "billing_basis" not in table_columns(url, "contracts")


# --- projects ---


def test_project_master_columns_accept_valid_values(world):
    run(
        world,
        "UPDATE projects SET start_on = '2026-01-05', planned_completion_on = '2027-03-31', "
        "client_customer_id = :c, project_manager_user_id = :u, description = 'x' "
        "WHERE code = 'TIU'",
        c=customer(world),
        u=world.preparer,
    )
    assert scalar(world, "SELECT client_customer_id FROM projects WHERE code = 'TIU'") == (
        customer(world)
    )


def test_a_project_cannot_complete_before_it_starts(world):
    refuse(
        world,
        "UPDATE projects SET start_on = '2027-01-05', planned_completion_on = '2026-12-31' "
        "WHERE code = 'TIU'",
        "ck_projects_completion_after_start",
    )
    run(
        world,
        "UPDATE projects SET start_on = '2027-01-05', planned_completion_on = '2027-01-05' "
        "WHERE code = 'TIU'",
    )


def test_a_project_client_must_be_a_customer_of_the_project_company(world):
    other_company_project = project(world, "FLC")  # a MIEG project; the test customer is MCUK
    refuse(
        world,
        "UPDATE projects SET client_customer_id = :c WHERE id = :p",
        "the project client must be a customer of the project company",
        c=customer(world),
        p=other_company_project,
    )
    run(
        world,
        "UPDATE projects SET client_customer_id = :c WHERE code = 'TIU'",
        c=customer(world),
    )


def test_a_project_client_and_manager_must_exist(world):
    refuse(
        world,
        "UPDATE projects SET project_manager_user_id = 999999 WHERE code = 'TIU'",
        "FOREIGN KEY",
    )


# --- contracts and milestones ---


def contract_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "contract_number": "CT-UK-2026-007",
        "customer_id": customer(bw),
        "project_id": project(bw),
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


def milestone_values(contract_id, **overrides):
    values = {
        "contract_id": contract_id,
        "code": "M1",
        "description": "Stage 1",
        "share_percent": "50.00",
        "amount_minor": 2_000_000,
    }
    values.update(overrides)
    return values


def test_a_contract_without_day6_columns_reads_as_day5(world):
    contract = accept(world, "contracts", contract_values(world))
    row = run(
        world,
        "SELECT billing_basis, retention_rate, retention_release_1_share, defects_period_months, "
        "expected_completion_on FROM contracts WHERE id = :i",
        i=contract,
    ).one()
    assert tuple(row) == ("milestones", "0.00", "50.00", 12, None)
    milestone = accept(world, "contract_milestones", milestone_values(contract))
    assert (
        scalar(world, "SELECT planned_on FROM contract_milestones WHERE id = :i", i=milestone)
        is None
    )


@pytest.mark.parametrize("basis", pf.BILLING_BASES)
def test_each_billing_basis_is_accepted(world, basis):
    accept(world, "contracts", contract_values(world, billing_basis=basis))


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"billing_basis": "stage"}, "ck_contracts_billing_basis_values"),
        ({"billing_basis": ""}, "ck_contracts_billing_basis_values"),
        ({"retention_rate": "20.01"}, "ck_contracts_retention_rate_format"),
        ({"retention_rate": "21.00"}, "ck_contracts_retention_rate_format"),
        ({"retention_rate": "5"}, "ck_contracts_retention_rate_format"),
        ({"retention_rate": "5.0"}, "ck_contracts_retention_rate_format"),
        ({"retention_rate": "5.000"}, "ck_contracts_retention_rate_format"),
        ({"retention_rate": "-1.00"}, "ck_contracts_retention_rate_format"),
        ({"retention_rate": "abc"}, "ck_contracts_retention_rate_format"),
        ({"retention_release_1_share": "0.00"}, "ck_contracts_retention_release_1_share_format"),
        ({"retention_release_1_share": "100.00"}, "ck_contracts_retention_release_1_share_format"),
        ({"retention_release_1_share": "50"}, "ck_contracts_retention_release_1_share_format"),
        ({"retention_release_1_share": "50.5"}, "ck_contracts_retention_release_1_share_format"),
        ({"defects_period_months": -1}, "ck_contracts_defects_period_range"),
        ({"defects_period_months": 61}, "ck_contracts_defects_period_range"),
        ({"retention_rate": None}, "NOT NULL"),
        ({"billing_basis": None}, "NOT NULL"),
    ],
)
def test_contract_day6_checks(world, overrides, fragment):
    refuse(world, "contracts", fragment, contract_values(world, **overrides))
    accept(world, "contracts", contract_values(world))


@pytest.mark.parametrize(
    "terms",
    [
        {"retention_rate": "0.00"},
        {"retention_rate": "20.00"},
        {"retention_rate": "5.00", "retention_release_1_share": "99.99"},
        {"retention_release_1_share": "0.01"},
        {"defects_period_months": 0},
        {"defects_period_months": 60},
        {"expected_completion_on": "2026-11-20"},
    ],
)
def test_contract_boundary_values_are_accepted(world, terms):
    accept(world, "contracts", contract_values(world, **terms))


def test_a_milestone_planned_date_is_optional_and_stored(world):
    contract = accept(world, "contracts", contract_values(world, billing_basis="applications"))
    accept(world, "contract_milestones", milestone_values(contract, planned_on="2026-12-01"))
    accept(world, "contract_milestones", milestone_values(contract, code="M2"))


# --- customer invoices: invoice_kind and retention release invoices ---


def invoice_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "invoice_number": "INV-UK-9001",
        "customer_id": customer(bw),
        "project_id": project(bw),
        "invoice_date": "2026-11-20",
        "due_date": "2026-12-20",
        "currency_code": "GBP",
        "exchange_rate": "1.0000",
        "gross_minor": 1_250_000,
        "retention_rate": "0",
        "retention_minor": 0,
        "amount_due_minor": 1_250_000,
        "functional_gross_minor": 1_250_000,
        "functional_retention_minor": 0,
        "functional_amount_due_minor": 1_250_000,
        "status": "draft",
        "prepared_by_user_id": bw.preparer,
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def invoice_line_values(bw, invoice_id, account_code="1110", **overrides):
    values = {
        "customer_invoice_id": invoice_id,
        "line_number": 1,
        "description": "Retention release",
        "account_id": account(bw, account_code),
        "project_id": project(bw),
        "amount_minor": 1_250_000,
        "functional_amount_minor": 1_250_000,
    }
    values.update(overrides)
    return values


def test_an_invoice_kind_defaults_to_standard_and_only_two_kinds_exist(world):
    standard = accept(world, "customer_invoices", invoice_values(world))
    assert (
        scalar(world, "SELECT invoice_kind FROM customer_invoices WHERE id = :i", i=standard)
        == "standard"
    )
    refuse(
        world,
        "customer_invoices",
        "ck_customer_invoices_invoice_kind_values",
        invoice_values(world, invoice_number="INV-UK-9002", invoice_kind="credit"),
    )
    refuse(
        world,
        "customer_invoices",
        "NOT NULL",
        invoice_values(world, invoice_number="INV-UK-9003", invoice_kind=None),
    )
    for number, kind in (("INV-UK-9101", "standard"), ("INV-UK-9102", "retention_release")):
        accept(
            world,
            "customer_invoices",
            invoice_values(world, invoice_number=number, invoice_kind=kind),
        )


def test_the_invoice_kind_cannot_be_changed(world):
    standard = accept(world, "customer_invoices", invoice_values(world))
    refuse(
        world,
        "UPDATE customer_invoices SET invoice_kind = 'retention_release' WHERE id = :i",
        "the invoice kind cannot be changed",
        i=standard,
    )
    release = accept(
        world,
        "customer_invoices",
        invoice_values(world, invoice_number="INV-UK-9002", invoice_kind="retention_release"),
    )
    refuse(
        world,
        "UPDATE customer_invoices SET invoice_kind = 'standard' WHERE id = :i",
        "the invoice kind cannot be changed",
        i=release,
    )
    run(world, "UPDATE customer_invoices SET description = 'ok' WHERE id = :i", i=release)


RETENTION_FIELDS = {
    "retention_rate": "5.00",
    "retention_minor": 62_500,
    "amount_due_minor": 1_187_500,
    "functional_retention_minor": 62_500,
    "functional_amount_due_minor": 1_187_500,
}


@pytest.mark.parametrize("overrides", [{"project_id": None}, RETENTION_FIELDS])
def test_a_release_invoice_has_a_project_and_no_retention(world, overrides):
    values = invoice_values(world, invoice_kind="retention_release")
    refuse(
        world,
        "customer_invoices",
        "a retention release invoice carries no retention and has a project",
        {**values, **overrides},
    )
    accept(world, "customer_invoices", values)


def test_a_standard_invoice_may_still_carry_retention(world):
    values = invoice_values(world, **RETENTION_FIELDS)
    accept(world, "customer_invoices", values)
    accept(
        world,
        "customer_invoices",
        {
            **values,
            "invoice_number": "INV-UK-9002",
            "project_id": None,
            "retention_minor": 0,
            "retention_rate": "0",
            "amount_due_minor": 1_250_000,
            "functional_retention_minor": 0,
            "functional_amount_due_minor": 1_250_000,
        },
    )


def test_a_release_invoice_line_is_one_line_on_account_1110_with_the_invoice_project(world):
    release = accept(
        world,
        "customer_invoices",
        invoice_values(world, invoice_kind="retention_release"),
    )
    message = "a retention release invoice has one line, on account 1110, with its project"
    refuse(world, "customer_invoice_lines", message, invoice_line_values(world, release, "4000"))
    refuse(world, "customer_invoice_lines", message, invoice_line_values(world, release, "1100"))
    refuse(
        world,
        "customer_invoice_lines",
        message,
        invoice_line_values(world, release, line_number=2),
    )
    refuse(
        world,
        "customer_invoice_lines",
        message,
        invoice_line_values(world, release, project_id=project(world, "BTH")),
    )
    line = accept(world, "customer_invoice_lines", invoice_line_values(world, release))
    refuse(
        world,
        "UPDATE customer_invoice_lines SET account_id = :a WHERE id = :i",
        message,
        a=account(world, "4000"),
        i=line,
    )


def test_a_standard_invoice_line_rules_are_unchanged(world):
    standard = accept(world, "customer_invoices", invoice_values(world))
    accept(world, "customer_invoice_lines", invoice_line_values(world, standard, "4000"))
    accept(
        world,
        "customer_invoice_lines",
        invoice_line_values(world, standard, "4000", line_number=2, amount_minor=5),
    )


# --- generic workflow rules, run for every workflow table ---


def budget_values(bw, **overrides):
    values = {"project_id": project(bw), "budget_type": "original", "total_minor": 1_000_000}
    values.update(who(bw))
    values.update(overrides)
    return values


def take_on_values(bw, **overrides):
    values = {
        "project_id": project(bw),
        "take_on_date": closed_date(bw),
        "reference": "TO-1",
        "status": "pending_approval",
    }
    values.update(who(bw))
    values.update(overrides)
    return values


def variation_values(bw, **overrides):
    values = {
        "project_id": project(bw),
        "variation_number": "VO-TIU-001",
        "description": "Extra works",
        "revenue_change_minor": 50_000,
        "cost_change_minor": 30_000,
        "effective_on": "2026-11-01",
    }
    values.update(who(bw))
    values.update(overrides)
    return values


def forecast_values(bw, **overrides):
    values = {"project_id": project(bw), "forecast_date": "2026-10-31"}
    values.update(who(bw))
    values.update(overrides)
    return values


def wip_values(bw, **overrides):
    period, start, _end = open_period(bw)
    values = {
        "project_id": project(bw),
        "period_id": period,
        "valuation_date": start,
        "contract_value_minor": 1_000_000,
        "actual_minor": 400_000,
        "eac_minor": 800_000,
        "percent_complete": "50.00",
        "earned_revenue_minor": 500_000,
        "billed_minor": 300_000,
        "contract_position_minor": 200_000,
        "onerous_provision_minor": 0,
    }
    values.update(who(bw))
    values.update(overrides)
    return values


def retention_values(bw, contract_id, **overrides):
    values = {
        "contract_id": contract_id,
        "project_id": project(bw),
        "customer_id": customer(bw),
        "certificate_type": "practical_completion",
        "certificate_number": "PC-TIU-001",
        "certificate_date": "2026-11-20",
        "held_before_minor": 2_500_000,
        "release_minor": 1_250_000,
        "release_invoice_number": "INV-UK-9001",
    }
    values.update(who(bw))
    values.update(overrides)
    return values


def make_contract(bw):
    """The one test contract (created on first use)."""
    existing = scalar(bw, "SELECT id FROM contracts WHERE contract_number = 'CT-UK-2026-007'")
    return existing or accept(bw, "contracts", contract_values(bw, retention_rate="5.00"))


WORKFLOWS = {
    # table: (values factory, final status, "unique live" group when a second live row clashes)
    "project_budgets": (lambda bw: budget_values(bw), "approved"),
    "project_take_ons": (lambda bw: take_on_values(bw), "approved"),
    "project_variations": (lambda bw: variation_values(bw), "approved"),
    "project_forecasts": (lambda bw: forecast_values(bw), "approved"),
    "work_in_progress": (lambda bw: wip_values(bw), "approved"),
    "project_retention": (lambda bw: retention_values(bw, make_contract(bw)), "posted"),
}


def final_extras(bw, table):
    """Columns a decision must set besides the status and the approver."""
    if table == "project_forecasts":
        return {
            "actual_minor": 1,
            "committed_minor": 2,
            "uncommitted_minor": 3,
            "eac_minor": 6,
            "revised_margin_minor": 9,
        }
    return {}


def prepare_for_decision(bw, table, record_id):
    """Add what a decision needs that is not on the header (lines that match the total, the
    release invoice of a retention release) and return the extra columns to set."""
    if table == "project_budgets":
        accept(
            bw,
            "project_budget_lines",
            {"budget_id": record_id, "category": "materials", "amount_minor": 1_000_000},
        )
    if table == "project_retention":
        invoice = accept(
            bw, "customer_invoices", invoice_values(bw, invoice_kind="retention_release")
        )
        accept(bw, "customer_invoice_lines", invoice_line_values(bw, invoice))
        journal = propose(bw, "fx_conversion", "INV-UK-9001")
        run(
            bw,
            "UPDATE customer_invoices SET status = 'approved', approved_by_user_id = :a, "
            "approved_at = :n, journal_id = :j WHERE id = :i",
            a=bw.approver,
            n=NOW,
            j=journal,
            i=invoice,
        )
        return {"customer_invoice_id": invoice}
    return final_extras(bw, table)


@pytest.mark.parametrize("table", WORKFLOWS)
def test_a_record_is_inserted_pending_and_never_directly_decided(world, table):
    factory, final = WORKFLOWS[table]
    for status in (final, "rejected", "draft"):  # the insert rule runs before the status CHECK
        values = {**factory(world), "status": status}
        refuse(world, table, "can only be inserted as pending_approval", values)
    record = accept(world, table, factory(world))
    assert (
        scalar(world, f"SELECT status FROM {table} WHERE id = :i", i=record) == "pending_approval"
    )
    refuse(
        world,
        f"UPDATE {table} SET status = 'draft' WHERE id = :i",
        f"ck_{table}_status_values",
        i=record,
    )


@pytest.mark.parametrize("table", WORKFLOWS)
def test_the_approver_must_differ_from_the_preparer(world, table):
    factory, final = WORKFLOWS[table]
    record = accept(world, table, factory(world))
    extras = prepare_for_decision(world, table, record)
    refuse_decision(
        world,
        table,
        record,
        f"ck_{table}_approver_not_preparer",
        final,
        by=world.preparer,
        **extras,
    )
    decide(world, table, record, final, **extras)
    assert scalar(world, f"SELECT status FROM {table} WHERE id = :i", i=record) == final


@pytest.mark.parametrize("table", WORKFLOWS)
def test_the_rejector_must_differ_from_the_preparer_and_give_a_reason(world, table):
    factory, _final = WORKFLOWS[table]
    record = accept(world, table, factory(world))
    sql = (
        f"UPDATE {table} SET status = 'rejected', rejected_by_user_id = :u, rejected_at = :n, "
        "rejection_reason = :r WHERE id = :i"
    )
    refuse(
        world,
        sql,
        f"ck_{table}_rejector_not_preparer",
        u=world.preparer,
        n=NOW,
        r="no",
        i=record,
    )
    refuse(
        world,
        sql,
        f"ck_{table}_rejected_has_who_and_why",
        u=world.approver,
        n=NOW,
        r=None,
        i=record,
    )
    run(world, sql, u=world.approver, n=NOW, r="no", i=record)


@pytest.mark.parametrize("table", WORKFLOWS)
def test_approval_columns_only_appear_with_the_matching_status(world, table):
    factory, final = WORKFLOWS[table]
    record = accept(world, table, factory(world))
    refuse(
        world,
        f"UPDATE {table} SET approved_by_user_id = :u, approved_at = :n WHERE id = :i",
        f"ck_{table}_approver_only_when_{final}",
        u=world.approver,
        n=NOW,
        i=record,
    )
    refuse(
        world,
        f"UPDATE {table} SET rejected_by_user_id = :u, rejected_at = :n, rejection_reason = 'x' "
        "WHERE id = :i",
        f"ck_{table}_rejector_only_when_rejected",
        u=world.approver,
        n=NOW,
        i=record,
    )
    extras = {"status": final, **prepare_for_decision(world, table, record)}
    clause = ", ".join(f"{column} = :{column}" for column in extras)
    refuse(
        world,
        f"UPDATE {table} SET {clause} WHERE id = :record_id",
        f"ck_{table}_{final}_has_approver",
        record_id=record,
        **extras,
    )


@pytest.mark.parametrize("table", WORKFLOWS)
def test_a_decided_record_is_frozen_and_cannot_be_deleted(world, table):
    factory, final = WORKFLOWS[table]
    approved = accept(world, table, factory(world))
    extras = prepare_for_decision(world, table, approved)
    decide(world, table, approved, final, **extras)
    word = f"{final} or rejected"
    update = f"UPDATE {table} SET prepared_at = '2026-01-01 00:00:00' WHERE id = :i"
    refuse(world, update, word, i=approved)
    refuse(world, f"UPDATE {table} SET status = 'rejected' WHERE id = :i", word, i=approved)
    refuse(world, f"DELETE FROM {table} WHERE id = :i", word, i=approved)

    rejected = accept(world, table, {**factory(world), **unique_shift(world, table)})
    reject(world, table, rejected)
    reopen = f"UPDATE {table} SET status = 'pending_approval' WHERE id = :i"
    refuse(world, reopen, word, i=rejected)
    refuse(world, f"DELETE FROM {table} WHERE id = :i", word, i=rejected)


def unique_shift(bw, table):
    """Values that let a second record of the table coexist next to a live / approved one."""
    if table == "project_budgets":
        return {"project_id": project(bw, "BTH")}
    if table == "project_take_ons":
        return {"project_id": project(bw, "BTH")}
    if table == "project_variations":
        return {"variation_number": "VO-TIU-002"}
    if table == "project_forecasts":
        return {"forecast_date": "2026-09-30"}
    if table == "work_in_progress":
        return {"project_id": project(bw, "BTH")}
    return {"certificate_type": "making_good_defects", "release_invoice_number": "INV-UK-9002"}


@pytest.mark.parametrize("table", WORKFLOWS)
def test_a_pending_record_can_be_edited_and_deleted(world, table):
    factory, _final = WORKFLOWS[table]
    record = accept(world, table, factory(world))
    run(world, f"UPDATE {table} SET prepared_at = '2026-10-30 09:00:00' WHERE id = :i", i=record)
    run(world, f"DELETE FROM {table} WHERE id = :i", i=record)
    assert scalar(world, f"SELECT count(*) FROM {table}") == 0


# --- project_budgets and lines ---


def test_budget_checks_and_the_one_original_budget_per_project(world):
    refuse(
        world,
        "project_budgets",
        "ck_project_budgets_total_positive",
        budget_values(world, total_minor=0),
    )
    refuse(
        world,
        "project_budgets",
        "ck_project_budgets_budget_type_values",
        budget_values(world, budget_type="revised"),
    )
    refuse(world, "project_budgets", "FOREIGN KEY", budget_values(world, project_id=999999))
    first = accept(world, "project_budgets", budget_values(world))
    refuse(world, "project_budgets", "UNIQUE constraint failed", budget_values(world))
    accept(world, "project_budgets", budget_values(world, project_id=project(world, "BTH")))
    # a rejected budget frees the slot
    reject(world, "project_budgets", first)
    accept(world, "project_budgets", budget_values(world))


@pytest.mark.parametrize("category", pf.BUDGET_CATEGORIES)
def test_each_budget_category_including_contingency_is_accepted(world, category):
    budget = accept(world, "project_budgets", budget_values(world))
    accept(
        world,
        "project_budget_lines",
        {"budget_id": budget, "category": category, "amount_minor": 0},
    )


def test_budget_line_checks_and_unique_category(world):
    budget = accept(world, "project_budgets", budget_values(world))
    line = {"budget_id": budget, "category": "materials", "amount_minor": 100}
    refuse(
        world,
        "project_budget_lines",
        "ck_project_budget_lines_category_values",
        {**line, "category": "plant"},
    )
    refuse(
        world,
        "project_budget_lines",
        "ck_project_budget_lines_amount_non_negative",
        {**line, "amount_minor": -1},
    )
    accept(world, "project_budget_lines", line)
    refuse(world, "project_budget_lines", "UNIQUE constraint failed", line)


def test_the_budget_total_must_equal_its_lines_when_approved(world):
    budget = accept(world, "project_budgets", budget_values(world, total_minor=1_000_000))
    accept(
        world,
        "project_budget_lines",
        {"budget_id": budget, "category": "materials", "amount_minor": 600_000},
    )
    refuse_decision(
        world, "project_budgets", budget, "the budget total must equal the sum of its lines"
    )
    accept(
        world,
        "project_budget_lines",
        {"budget_id": budget, "category": "contingency", "amount_minor": 400_000},
    )
    decide(world, "project_budgets", budget)


def test_budget_lines_are_frozen_once_the_budget_is_decided(world):
    budget = accept(world, "project_budgets", budget_values(world, total_minor=500))
    line = accept(
        world,
        "project_budget_lines",
        {"budget_id": budget, "category": "materials", "amount_minor": 500},
    )
    run(world, "UPDATE project_budget_lines SET amount_minor = 500 WHERE id = :i", i=line)
    decide(world, "project_budgets", budget)
    _frozen_lines(
        world,
        "project_budget_lines",
        line,
        {"budget_id": budget, "category": "other", "amount_minor": 1},
        "amount_minor = 1",
    )


def test_rejected_budget_lines_are_frozen_too(world):
    budget = accept(world, "project_budgets", budget_values(world, total_minor=500))
    line = accept(
        world,
        "project_budget_lines",
        {"budget_id": budget, "category": "materials", "amount_minor": 500},
    )
    reject(world, "project_budgets", budget)
    _frozen_lines(
        world,
        "project_budget_lines",
        line,
        {"budget_id": budget, "category": "other", "amount_minor": 1},
        "amount_minor = 1",
    )


def _frozen_lines(bw, table, line_id, new_line, update_clause):
    refuse(bw, table, "can only be added while the parent record is pending_approval", new_line)
    refuse(
        bw,
        f"UPDATE {table} SET {update_clause} WHERE id = :i",
        "can only be changed while the parent record is pending_approval",
        i=line_id,
    )
    refuse(
        bw,
        f"DELETE FROM {table} WHERE id = :i",
        "can only be deleted while the parent record is pending_approval",
        i=line_id,
    )


def test_a_budget_line_cannot_be_moved_to_a_decided_budget(world):
    pending = accept(world, "project_budgets", budget_values(world, total_minor=500))
    other = accept(
        world,
        "project_budgets",
        budget_values(world, project_id=project(world, "BTH"), total_minor=500),
    )
    line = accept(
        world,
        "project_budget_lines",
        {"budget_id": pending, "category": "materials", "amount_minor": 500},
    )
    accept(
        world,
        "project_budget_lines",
        {"budget_id": other, "category": "materials", "amount_minor": 500},
    )
    decide(world, "project_budgets", other)
    refuse(
        world,
        "UPDATE project_budget_lines SET budget_id = :b WHERE id = :i",
        "can only be changed while the parent record is pending_approval",
        b=other,
        i=line,
    )


# --- take-on ---


def test_a_take_on_must_be_dated_in_a_closed_period_of_the_project_company(world):
    _period, open_start, _end = open_period(world)
    message = "a take-on must be dated in a closed period of the project company"
    refuse(world, "project_take_ons", message, take_on_values(world, take_on_date=open_start))
    refuse(world, "project_take_ons", message, take_on_values(world, take_on_date="2099-01-01"))
    take_on = accept(world, "project_take_ons", take_on_values(world))
    refuse(
        world,
        "UPDATE project_take_ons SET take_on_date = :d WHERE id = :i",
        message,
        d=open_start,
        i=take_on,
    )
    run(
        world,
        "UPDATE project_take_ons SET take_on_date = :d WHERE id = :i",
        d=closed_date(world),
        i=take_on,
    )


def test_a_take_on_period_is_judged_for_the_project_company(world):
    run(
        world,
        "UPDATE financial_periods SET status = 'open' WHERE company_id = :c AND status = 'closed'",
        c=world.company_ids["MIEG"],
    )
    # MCUK's closed date is still closed for MCUK's project, but not for a MIEG project
    refuse(
        world,
        "project_take_ons",
        "a take-on must be dated in a closed period of the project company",
        take_on_values(world, project_id=project(world, "FLC")),
    )
    accept(world, "project_take_ons", take_on_values(world))


def test_one_live_take_on_per_project(world):
    first = accept(world, "project_take_ons", take_on_values(world))
    refuse(world, "project_take_ons", "UNIQUE constraint failed", take_on_values(world))
    accept(world, "project_take_ons", take_on_values(world, project_id=project(world, "BTH")))
    reject(world, "project_take_ons", first)
    accept(world, "project_take_ons", take_on_values(world))


def test_take_on_checks(world):
    refuse(
        world,
        "project_take_ons",
        "ck_project_take_ons_reference_not_blank",
        take_on_values(world, reference=" "),
    )


def cost_values(take_on, project_id, **overrides):
    values = {
        "take_on_id": take_on,
        "project_id": project_id,
        "category": "materials",
        "amount_minor": 700,
        "description": "b/f",
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize("category", pf.PROJECT_COST_CATEGORIES)
def test_each_take_on_cost_category_is_accepted(world, category):
    take_on = accept(world, "project_take_ons", take_on_values(world))
    accept(world, "project_costs", cost_values(take_on, project(world), category=category))


def test_a_take_on_cost_cannot_be_contingency_or_negative(world):
    take_on = accept(world, "project_take_ons", take_on_values(world))
    tiu = project(world)
    refuse(
        world,
        "project_costs",
        "ck_project_costs_category_values",
        cost_values(take_on, tiu, category="contingency"),
    )
    refuse(
        world,
        "project_costs",
        "ck_project_costs_category_values",
        cost_values(take_on, tiu, category="wasted"),
    )
    refuse(
        world,
        "project_costs",
        "ck_project_costs_amount_non_negative",
        cost_values(take_on, tiu, amount_minor=-1),
    )
    accept(world, "project_costs", cost_values(take_on, tiu, amount_minor=0))
    # several lines per category are allowed (no unique constraint on the take-on cost lines)
    accept(world, "project_costs", cost_values(take_on, tiu))


def test_take_on_revenue_is_billed_only(world):
    take_on = accept(world, "project_take_ons", take_on_values(world))
    values = {
        "take_on_id": take_on,
        "project_id": project(world),
        "kind": "billed",
        "amount_minor": 9,
    }
    refuse(world, "project_revenue", "ck_project_revenue_kind_values", {**values, "kind": "earned"})
    refuse(
        world,
        "project_revenue",
        "ck_project_revenue_amount_non_negative",
        {**values, "amount_minor": -1},
    )
    accept(world, "project_revenue", values)


@pytest.mark.parametrize("table", ["project_costs", "project_revenue"])
def test_take_on_lines_carry_the_take_on_project(world, table):
    take_on = accept(world, "project_take_ons", take_on_values(world))
    bth = project(world, "BTH")
    values = (
        cost_values(take_on, bth)
        if table == "project_costs"
        else {"take_on_id": take_on, "project_id": bth, "kind": "billed", "amount_minor": 5}
    )
    refuse(world, table, "a take-on line must carry the project of its take-on", values)
    values["project_id"] = project(world)
    line = accept(world, table, values)
    refuse(
        world,
        f"UPDATE {table} SET project_id = :p WHERE id = :i",
        "must carry the project of its take-on",
        p=bth,
        i=line,
    )


@pytest.mark.parametrize("table", ["project_costs", "project_revenue"])
def test_take_on_lines_are_frozen_once_the_take_on_is_decided(world, table):
    take_on = accept(world, "project_take_ons", take_on_values(world))
    tiu = project(world)
    if table == "project_costs":
        new = cost_values(take_on, tiu)
    else:
        new = {"take_on_id": take_on, "project_id": tiu, "kind": "billed", "amount_minor": 5}
    line = accept(world, table, new)
    decide(world, "project_take_ons", take_on)
    _frozen_lines(world, table, line, new, "amount_minor = 1")


# --- variations ---


VARIATION_NUMBER_MESSAGE = "the variation number must be VO-{project code}-{NNN}"


def test_variation_checks(world):
    refuse(
        world,
        "project_variations",
        VARIATION_NUMBER_MESSAGE,  # the trigger is stricter than, and runs before, the CHECK
        variation_values(world, variation_number="VO-TIU-1"),
    )
    refuse(
        world,
        "project_variations",
        VARIATION_NUMBER_MESSAGE,
        variation_values(world, variation_number="VAR-TIU-001"),
    )
    refuse(
        world,
        "project_variations",
        "ck_project_variations_not_both_zero",
        variation_values(world, revenue_change_minor=0, cost_change_minor=0),
    )
    refuse(
        world,
        "project_variations",
        "ck_project_variations_description_not_blank",
        variation_values(world, description=" "),
    )
    accept(
        world,
        "project_variations",
        variation_values(world, revenue_change_minor=0, cost_change_minor=-10),
    )
    accept(
        world,
        "project_variations",
        variation_values(
            world, variation_number="VO-TIU-002", revenue_change_minor=-10, cost_change_minor=0
        ),
    )


def test_a_variation_number_is_unique_and_carries_the_project_code(world):
    accept(world, "project_variations", variation_values(world))
    refuse(world, "project_variations", "UNIQUE constraint failed", variation_values(world))
    refuse(
        world,
        "project_variations",
        VARIATION_NUMBER_MESSAGE,
        variation_values(world, variation_number="VO-BTH-001"),
    )
    refuse(
        world,
        "project_variations",
        VARIATION_NUMBER_MESSAGE,
        variation_values(world, variation_number="VO-TIUX-001"),
    )
    accept(
        world,
        "project_variations",
        variation_values(world, project_id=project(world, "BTH"), variation_number="VO-BTH-001"),
    )


def test_a_variation_contract_must_belong_to_the_variation_project(world):
    contract = accept(world, "contracts", contract_values(world))
    refuse(
        world,
        "project_variations",
        "the variation contract must belong to the variation project",
        variation_values(
            world,
            project_id=project(world, "BTH"),
            variation_number="VO-BTH-001",
            contract_id=contract,
        ),
    )
    accept(world, "project_variations", variation_values(world, contract_id=contract))


# --- forecasts ---


def test_an_approved_forecast_carries_its_snapshot(world):
    forecast = accept(world, "project_forecasts", forecast_values(world))
    refuse_decision(
        world, "project_forecasts", forecast, "ck_project_forecasts_approved_has_snapshot"
    )
    refuse_decision(
        world,
        "project_forecasts",
        forecast,
        "ck_project_forecasts_snapshot_non_negative",
        **{**final_extras(world, "project_forecasts"), "uncommitted_minor": -1},
    )
    decide(world, "project_forecasts", forecast, **final_extras(world, "project_forecasts"))
    assert scalar(world, "SELECT eac_minor FROM project_forecasts WHERE id = :i", i=forecast) == 6


@pytest.mark.parametrize("category", pf.FORECAST_CATEGORIES)
def test_each_forecast_category_including_contingency_is_accepted(world, category):
    forecast = accept(world, "project_forecasts", forecast_values(world))
    accept(
        world,
        "project_forecast_lines",
        {"forecast_id": forecast, "category": category, "uncommitted_minor": 0},
    )


def test_forecast_line_checks_unique_category_and_freezing(world):
    forecast = accept(world, "project_forecasts", forecast_values(world))
    line = {"forecast_id": forecast, "category": "labour", "uncommitted_minor": 250}
    refuse(
        world,
        "project_forecast_lines",
        "ck_project_forecast_lines_category_values",
        {**line, "category": "x"},
    )
    refuse(
        world,
        "project_forecast_lines",
        "ck_project_forecast_lines_uncommitted_non_negative",
        {**line, "uncommitted_minor": -1},
    )
    line_id = accept(world, "project_forecast_lines", line)
    refuse(world, "project_forecast_lines", "UNIQUE constraint failed", line)
    decide(world, "project_forecasts", forecast, **final_extras(world, "project_forecasts"))
    _frozen_lines(
        world,
        "project_forecast_lines",
        line_id,
        {**line, "category": "other"},
        "uncommitted_minor = 1",
    )


def test_several_forecasts_may_exist_for_a_project(world):
    accept(world, "project_forecasts", forecast_values(world))
    accept(world, "project_forecasts", forecast_values(world, forecast_date="2026-11-30"))


# --- work in progress ---


def test_wip_checks(world):
    refuse(
        world,
        "work_in_progress",
        "ck_work_in_progress_percent_complete_format",
        wip_values(world, percent_complete="50"),
    )
    refuse(
        world,
        "work_in_progress",
        "ck_work_in_progress_percent_complete_format",
        wip_values(world, percent_complete="100.01"),
    )
    refuse(
        world,
        "work_in_progress",
        "ck_work_in_progress_position_equals_earned_less_billed",
        wip_values(world, contract_position_minor=1),
    )
    refuse(
        world,
        "work_in_progress",
        "ck_work_in_progress_amounts_non_negative",
        wip_values(world, actual_minor=-1),
    )
    accept(
        world,
        "work_in_progress",
        wip_values(
            world,
            percent_complete=None,
            earned_revenue_minor=0,
            billed_minor=0,
            contract_position_minor=0,
        ),
    )
    over_billed = wip_values(
        world,
        project_id=project(world, "BTH"),
        billed_minor=700_000,
        contract_position_minor=-200_000,
        percent_complete="100.00",
    )
    accept(world, "work_in_progress", over_billed)


def test_wip_never_has_a_journal_on_day6_but_the_column_exists(world):
    record = accept(world, "work_in_progress", wip_values(world))
    assert scalar(world, "SELECT journal_id FROM work_in_progress WHERE id = :i", i=record) is None


def test_one_live_wip_valuation_per_project_and_period(world):
    first = accept(world, "work_in_progress", wip_values(world))
    refuse(world, "work_in_progress", "UNIQUE constraint failed", wip_values(world))
    accept(world, "work_in_progress", wip_values(world, project_id=project(world, "BTH")))
    reject(world, "work_in_progress", first)
    accept(world, "work_in_progress", wip_values(world))


def test_the_wip_period_belongs_to_the_project_company_and_contains_the_date(world):
    message = "the WIP period must belong to the project company and contain the valuation date"
    refuse(world, "work_in_progress", message, wip_values(world, valuation_date="2020-01-01"))
    mieg_period = scalar(
        world,
        "SELECT id FROM financial_periods WHERE company_id = :c AND status = 'open' LIMIT 1",
        c=world.company_ids["MIEG"],
    )
    refuse(world, "work_in_progress", message, wip_values(world, period_id=mieg_period))


# --- retention releases ---


def test_retention_release_checks(world):
    contract = make_contract(world)
    refuse(
        world,
        "project_retention",
        "ck_project_retention_certificate_type",
        retention_values(world, contract, certificate_type="final"),
    )
    refuse(
        world,
        "project_retention",
        "ck_project_retention_release_positive",
        retention_values(world, contract, release_minor=0),
    )
    refuse(
        world,
        "project_retention",
        "ck_project_retention_release_within_held",
        retention_values(world, contract, release_minor=2_500_001),
    )
    refuse(
        world,
        "project_retention",
        "ck_project_retention_certificate_not_blank",
        retention_values(world, contract, certificate_number=" "),
    )
    refuse(
        world,
        "project_retention",
        "ck_project_retention_invoice_not_blank",
        retention_values(world, contract, release_invoice_number=" "),
    )
    refuse(
        world,
        "project_retention",
        "NOT NULL",
        retention_values(world, contract, certificate_date=None),
    )
    accept(world, "project_retention", retention_values(world, contract, release_minor=2_500_000))


def test_one_live_release_per_certificate_type_per_contract_and_unique_invoice_numbers(world):
    contract = make_contract(world)
    first = accept(world, "project_retention", retention_values(world, contract))
    refuse(
        world,
        "project_retention",
        "UNIQUE constraint failed",
        retention_values(world, contract, release_invoice_number="INV-UK-9002"),
    )
    refuse(
        world,
        "project_retention",
        "UNIQUE constraint failed",
        retention_values(world, contract, certificate_type="making_good_defects"),
    )
    accept(
        world,
        "project_retention",
        retention_values(
            world,
            contract,
            certificate_type="making_good_defects",
            release_invoice_number="INV-UK-9002",
        ),
    )
    reject(world, "project_retention", first)
    accept(world, "project_retention", retention_values(world, contract))


def test_a_release_carries_the_customer_and_project_of_its_contract(world):
    contract = make_contract(world)
    message = "a retention release must carry the customer and project of its contract"
    refuse(
        world,
        "project_retention",
        message,
        retention_values(world, contract, project_id=project(world, "BTH")),
    )
    other_customer = scalar(
        world, "SELECT id FROM customers WHERE id <> :c ORDER BY id", c=customer(world)
    )
    refuse(
        world,
        "project_retention",
        message,
        retention_values(world, contract, customer_id=other_customer),
    )
    refuse(world, "project_retention", message, retention_values(world, 999999))


def test_a_release_is_posted_only_against_its_approved_matching_release_invoice(world):
    contract = make_contract(world)
    record = accept(world, "project_retention", retention_values(world, contract))
    message = "a retention release is posted only against its approved release invoice"
    refuse_decision(world, "project_retention", record, message, "posted")  # no invoice at all
    # an unapproved (draft) release invoice
    invoice = accept(
        world, "customer_invoices", invoice_values(world, invoice_kind="retention_release")
    )
    accept(world, "customer_invoice_lines", invoice_line_values(world, invoice))
    refuse_decision(
        world, "project_retention", record, message, "posted", customer_invoice_id=invoice
    )
    journal = propose(world, "fx_conversion", "REL-1")
    run(
        world,
        "UPDATE customer_invoices SET status = 'approved', approved_by_user_id = :a, "
        "approved_at = :n, journal_id = :j WHERE id = :i",
        a=world.approver,
        n=NOW,
        j=journal,
        i=invoice,
    )
    # a standard invoice with the same facts is not a release invoice
    standard = accept(
        world, "customer_invoices", invoice_values(world, invoice_number="INV-UK-9005")
    )
    accept(world, "customer_invoice_lines", invoice_line_values(world, standard, "4000"))
    run(
        world,
        "UPDATE customer_invoices SET status = 'approved', approved_by_user_id = :a, "
        "approved_at = :n, journal_id = :j WHERE id = :i",
        a=world.approver,
        n=NOW,
        j=propose(world, "fx_conversion", "REL-2"),
        i=standard,
    )
    refuse_decision(
        world, "project_retention", record, message, "posted", customer_invoice_id=standard
    )
    # the release amount, number and date must be those of the invoice
    for column, value in (
        ("release_minor", 1_000_000),
        ("release_invoice_number", "INV-UK-9999"),
        ("certificate_date", "2026-11-21"),
    ):
        refuse(
            world,
            f"UPDATE project_retention SET {column} = :v, status = 'posted', "
            "approved_by_user_id = :a, approved_at = :n, customer_invoice_id = :i WHERE id = :r",
            message,
            v=value,
            a=world.approver,
            n=NOW,
            i=invoice,
            r=record,
        )
    decide(world, "project_retention", record, "posted", customer_invoice_id=invoice)


def test_a_release_invoice_links_to_one_release_only(world):
    contract = make_contract(world)
    first = accept(world, "project_retention", retention_values(world, contract))
    second = accept(
        world,
        "project_retention",
        retention_values(
            world,
            contract,
            certificate_type="making_good_defects",
            release_invoice_number="INV-UK-9002",
        ),
    )
    extras = prepare_for_decision(world, "project_retention", first)
    decide(world, "project_retention", first, "posted", **extras)
    refuse(
        world,
        "UPDATE project_retention SET customer_invoice_id = :i WHERE id = :r",
        "UNIQUE constraint failed",
        i=extras["customer_invoice_id"],
        r=second,
    )


# --- models and constants ---


def test_the_constants_match_the_plan():
    assert pf.PROJECT_COST_CATEGORIES == (
        "materials",
        "subcontract",
        "labour",
        "plant_and_preliminaries",
        "other",
    )
    assert pf.BUDGET_CATEGORIES == (*pf.PROJECT_COST_CATEGORIES, "contingency")
    assert pf.FORECAST_CATEGORIES == pf.BUDGET_CATEGORIES
    assert pf.CERTIFICATE_TYPES == ("practical_completion", "making_good_defects")
    assert pf.INVOICE_KINDS == ("standard", "retention_release")
    assert pf.BILLING_BASES == ("milestones", "applications")
    assert "contingency" not in pf.PROJECT_COST_CATEGORIES


def test_the_permission_codes_are_defined_without_grants():
    from app.permissions import codes

    assert {
        codes.PROJECTS_FINANCE_READ,
        codes.PROJECTS_BUDGETS_PREPARE,
        codes.PROJECTS_TAKE_ON_PREPARE,
        codes.PROJECTS_FORECASTS_PREPARE,
        codes.PROJECTS_VARIATIONS_PREPARE,
        codes.PROJECTS_WIP_PREPARE,
        codes.PROJECTS_RETENTION_PREPARE,
        codes.PROJECTS_FINANCE_APPROVE,
    } == {
        "projects.finance.read",
        "projects.budgets.prepare",
        "projects.take_on.prepare",
        "projects.forecasts.prepare",
        "projects.variations.prepare",
        "projects.wip.prepare",
        "projects.retention.prepare",
        "projects.finance.approve",
    }


def test_the_models_can_write_and_read_a_budget_with_lines(world):
    from app.models import ProjectBudget, ProjectBudgetLine

    session = world.session
    budget = ProjectBudget(
        project_id=project(world),
        total_minor=300,
        prepared_by_user_id=world.preparer,
    )
    session.add(budget)
    session.flush()
    session.add_all(
        [
            ProjectBudgetLine(budget_id=budget.id, category="materials", amount_minor=200),
            ProjectBudgetLine(budget_id=budget.id, category="contingency", amount_minor=100),
        ]
    )
    session.flush()
    assert scalar(world, "SELECT status FROM project_budgets") == "pending_approval"
    assert scalar(world, "SELECT budget_type FROM project_budgets") == "original"
    assert scalar(world, "SELECT count(*) FROM project_budget_lines") == 2


def test_a_pending_variation_cannot_be_moved_to_another_project_number_or_contract(world):
    variation = accept(world, "project_variations", variation_values(world))
    refuse(
        world,
        "UPDATE project_variations SET variation_number = 'VO-BTH-001' WHERE id = :i",
        VARIATION_NUMBER_MESSAGE,
        i=variation,
    )
    other_project_contract = accept(
        world,
        "contracts",
        contract_values(world, project_id=project(world, "BTH")),
    )
    refuse(
        world,
        "UPDATE project_variations SET contract_id = :c WHERE id = :i",
        "the variation contract must belong to the variation project",
        c=other_project_contract,
        i=variation,
    )
    run(world, "UPDATE project_variations SET description = 'Reworded' WHERE id = :i", i=variation)
