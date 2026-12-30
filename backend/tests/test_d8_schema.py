"""Day 8 P1 schema: migration 0008 (upgrade from a populated Day 7 database, exact downgrade,
refusals, `alembic check`), the new reporting and FP&A tables, every CHECK, partial unique index
and trigger exercised with raw SQL, and the Day 8 permission constants.

Each refused statement runs in a savepoint and must name the constraint or trigger message it
breaks, next to a valid row that is accepted. A CHECK that a trigger shadows (the trigger fires
first) is proved on a scratch database made from the migration's own table DDL. Nothing here copies
a bar figure; the amounts are arbitrary test values.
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
    refuse,
    run,
    scalar,
    snapshot,
    table_columns,
    table_rows,
    version,
)
from test_d7_schema import add_employee

import app.models  # noqa: F401  (registers every model)
from app.database.base import Base
from app.permissions import codes

world_template = gl_world.world_template
world = gl_world.world
ap_template = bank_world.ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon

DAY7_HEAD = "0007_day7_workforce_finance"
HEAD = "0008_day8_reporting_fpa"
NOW = "2026-11-10 09:00:00"
MIGRATION = (
    Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0008_day8_reporting_fpa.py"
)
NEW_TABLES = {
    "report_definitions",
    "report_lines",
    "report_line_accounts",
    "budgets",
    "budget_lines",
    "forecast_versions",
    "forecast_lines",
    "forecast_scenarios",
    "forecast_assumptions",
    "management_accounts",
    "management_account_comments",
    "report_runs",
}
NOT_BUILT = {"financial_kpis", "reporting_snapshots", "export_jobs"}
# Counts at 0007 (the Day 7 gate) and the Day 8 additions: 12 tables and 47 triggers.
DAY7_TABLES = 85  # tables excluding sqlite_ and alembic_version (the plan's 86 counts it)
DAY7_TRIGGERS = 268
DAY8_TRIGGERS = 47
FY = 2026  # MCUK FY2026 starts in October 2026 (the world's open period is P01)


def migration():
    spec = importlib.util.spec_from_file_location("migration_0008", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def kinds(url, kind):
    return {name for name, (k, *_rest) in snapshot(url).items() if k == kind}


# --- data helpers ---


def account(bw, code):
    return scalar(bw, "SELECT id FROM chart_of_accounts WHERE code = :c", c=code)


def periods(bw, company="MCUK", fiscal_year=FY):
    """(id, period_number, start_date, end_date) of the company's year, in order."""
    return run(
        bw,
        "SELECT id, period_number, start_date, end_date FROM financial_periods "
        "WHERE company_id = :c AND fiscal_year = :y ORDER BY period_number",
        c=bw.company_ids[company],
        y=fiscal_year,
    ).all()


def period(bw, number, company="MCUK", fiscal_year=FY):
    if getattr(bw, "fake_periods", False):  # the scratch database has no calendar
        return number
    return periods(bw, company, fiscal_year)[number - 1][0]


def update(bw, table, row_id, **sets):
    clause = ", ".join(f"{column} = :{column}" for column in sets)
    return run(bw, f"UPDATE {table} SET {clause} WHERE id = :row_id", row_id=row_id, **sets)


def refuse_update(bw, table, row_id, fragment, **sets):
    clause = ", ".join(f"{column} = :{column}" for column in sets)
    refuse(bw, f"UPDATE {table} SET {clause} WHERE id = :row_id", fragment, row_id=row_id, **sets)


def budget_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "fiscal_year": FY,
        "code": "BUD-1",
        "name": "Budget v1",
        "prepared_by_user_id": bw.preparer,
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def new_budget(bw, **overrides):
    return accept(bw, "budgets", budget_values(bw, **overrides))


def budget_line_values(bw, budget_id, code="4000", number=2, **overrides):
    values = {
        "budget_id": budget_id,
        "account_id": account(bw, code),
        "period_id": period(bw, number),
        "amount_minor": 125_000,
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def submit(bw, table, row_id):
    update(
        bw, table, row_id, status="submitted", submitted_by_user_id=bw.preparer, submitted_at=NOW
    )


def approve(bw, table, row_id, by=None):
    update(
        bw,
        table,
        row_id,
        status="approved",
        approved_by_user_id=by or bw.approver,
        approved_at=NOW,
    )


def reject(bw, table, row_id, reason="needs work"):
    update(
        bw,
        table,
        row_id,
        status="rejected",
        rejected_by_user_id=bw.approver,
        rejected_at=NOW,
        reject_reason=reason,
    )


def version_values(bw, budget_id, **overrides):
    values = {
        "company_id": bw.mcuk,
        "fiscal_year": FY,
        "code": "FC-1",
        "name": "Forecast v1",
        "base_budget_id": budget_id,
        "actuals_through_period_id": period(bw, 1),
        "prepared_by_user_id": bw.preparer,
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def new_version(bw, budget_id=None, **overrides):
    budget_id = budget_id or scalar(
        bw,
        "SELECT id FROM budgets WHERE company_id = :c AND fiscal_year = :y ORDER BY id LIMIT 1",
        c=bw.mcuk,
        y=FY,
    )
    budget_id = budget_id or new_budget(bw)
    return accept(bw, "forecast_versions", version_values(bw, budget_id, **overrides))


def forecast_line_values(bw, version_id, code="4000", number=3, **overrides):
    values = {
        "version_id": version_id,
        "account_id": account(bw, code),
        "period_id": period(bw, number),
        "amount_minor": 90_000,
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def scenario_values(bw, version_id, **overrides):
    values = {
        "company_id": bw.mcuk,
        "base_version_id": version_id,
        "code": "SC-1",
        "name": "Downside",
        "created_by_user_id": bw.preparer,
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def assumption_values(bw, **overrides):
    values = {
        "version_id": None,
        "scenario_id": None,
        "driver": "revenue_pct",
        "value_pct": "-5.00",
        "from_period_id": period(bw, 3),
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def pack_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "period_id": period(bw, 1),
        "prepared_by_user_id": bw.preparer,
        "prepared_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def new_pack(bw, **overrides):
    return accept(bw, "management_accounts", pack_values(bw, **overrides))


def to_review(bw, pack_id):
    update(
        bw,
        "management_accounts",
        pack_id,
        status="in_review",
        submitted_by_user_id=bw.preparer,
        submitted_at=NOW,
    )


def issue(bw, pack_id, by=None):
    update(
        bw,
        "management_accounts",
        pack_id,
        status="issued",
        issued_by_user_id=by or bw.approver,
        issued_at=NOW,
        issued_fingerprint='{"count": 3, "max_id": 9, "debit_minor": 100}',
    )


def return_pack(bw, pack_id):
    update(
        bw,
        "management_accounts",
        pack_id,
        status="returned",
        returned_by_user_id=bw.approver,
        returned_at=NOW,
        return_reason="figures incomplete",
    )


def comment_values(pack_id, user_id, **overrides):
    values = {
        "pack_id": pack_id,
        "section": "profit_and_loss",
        "body": "Revenue ahead of plan.",
        "author_user_id": user_id,
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def run_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "kind": "profit-and-loss",
        "parameters": '{"date_from": "2026-10-01", "date_to": "2026-10-31"}',
        "format": "csv",
        "ledger_fingerprint": "count=3;max_id=9;debit_minor=100",
        "generated_by_user_id": bw.preparer,
        "generated_at": NOW,
    }
    values.update(overrides)
    return values


def definition_values(**overrides):
    values = {"code": "PL-TEST", "statement": "pl", "name": "Test P&L", "created_at": NOW}
    values.update(overrides)
    return values


def line_values(definition_id, code="rev", **overrides):
    values = {
        "definition_id": definition_id,
        "code": code,
        "label": "Revenue",
        "line_type": "accounts",
        "sort_order": 10,
        "created_at": NOW,
    }
    values.update(overrides)
    return values


# --- migration: upgrade from a populated Day 7 database, exact downgrade ---


@pytest.fixture
def day7_database(recon):
    """The bar reconciliation world (posted journals, approved invoices, receipts, purchase orders)
    plus a Day 7 employee row, taken back to the 0007 schema."""
    add_employee(recon)
    url = database_url(recon)
    config = make_alembic_config(url)
    command.downgrade(config, DAY7_HEAD)
    assert version(url) == DAY7_HEAD
    return url, config


def test_head_is_0008_with_the_day8_table_and_trigger_counts(database_url, alembic_config):
    command.upgrade(alembic_config, DAY7_HEAD)
    tables7, triggers7 = kinds(database_url, "table"), kinds(database_url, "trigger")
    assert len(tables7) == DAY7_TABLES and len(triggers7) == DAY7_TRIGGERS
    assert not NEW_TABLES & tables7
    command.upgrade(alembic_config, HEAD)
    assert version(database_url) == HEAD
    tables, triggers = kinds(database_url, "table"), kinds(database_url, "trigger")
    assert tables - tables7 == NEW_TABLES and len(tables) == DAY7_TABLES + 12 == 97
    assert len(triggers) == DAY7_TRIGGERS + DAY8_TRIGGERS == 315
    assert triggers7 < triggers
    assert len(migration()._new_trigger_names()) == DAY8_TRIGGERS
    assert len(set(migration()._new_trigger_names())) == DAY8_TRIGGERS
    assert not NOT_BUILT & tables  # decision D4 and the plan: not built
    command.upgrade(
        alembic_config, "head"
    )  # 0009 sits on top of the migration these tests exercise
    command.check(alembic_config)  # the models and the migrated schema agree


def test_alembic_has_one_head_and_it_is_0008():
    from alembic.script import ScriptDirectory

    heads = ScriptDirectory.from_config(make_alembic_config("sqlite://")).get_heads()
    assert heads == ["0009_day9_audit_controls_close"]  # 0009 sits on top of 0008
    assert migration().down_revision == DAY7_HEAD and migration().revision == HEAD


def test_a_populated_day7_database_upgrades_keeping_every_row_index_and_trigger(day7_database):
    url, config = day7_database
    before = snapshot(url)
    day7_tables = {name for name, (kind, *_rest) in before.items() if kind == "table"}
    rows_before = {t: table_rows(url, t) for t in day7_tables}
    columns_before = {t: table_columns(url, t) for t in day7_tables}
    assert rows_before["journal_headers"] and rows_before["ledger_entries"]
    assert rows_before["journal_lines"] and rows_before["purchase_orders"]
    assert rows_before["employees"]
    assert not NEW_TABLES & day7_tables

    command.upgrade(config, HEAD)
    after = snapshot(url)

    assert version(url) == HEAD
    assert NEW_TABLES <= {name for name, (kind, *_r) in after.items() if kind == "table"}
    for table in sorted(day7_tables):
        assert table_rows(url, table, columns_before[table]) == rows_before[table], table
        assert table_columns(url, table) == columns_before[table], table
    # every Day 1-7 table, index and trigger is byte for byte what it was
    for name, entry in before.items():
        assert after[name] == entry, name
    assert set(after) - set(before) >= NEW_TABLES
    for table in NEW_TABLES:
        assert table_rows(url, table) == [], table
    connection = sqlite3.connect(db_path(url))
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()
    command.upgrade(config, "head")  # 0009 sits on top of the migration these tests exercise
    command.check(config)


def test_the_downgrade_restores_the_0007_schema_and_rows_exactly_and_can_go_up_again(
    day7_database,
):
    url, config = day7_database
    schema_before = snapshot(url)
    rows_before = {
        t: table_rows(url, t) for t, (kind, *_r) in schema_before.items() if kind == "table"
    }
    command.upgrade(config, HEAD)
    command.downgrade(config, DAY7_HEAD)

    assert version(url) == DAY7_HEAD
    assert snapshot(url) == schema_before  # tables, indexes and triggers, statement by statement
    for table, rows in rows_before.items():
        assert table_rows(url, table) == rows, table
    connection = sqlite3.connect(db_path(url))
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()
    command.upgrade(config, HEAD)
    assert version(url) == HEAD
    command.upgrade(config, "head")  # 0009 sits on top of the migration these tests exercise
    command.check(config)


def test_the_empty_database_round_trips_exactly(database_url, alembic_config):
    command.upgrade(alembic_config, DAY7_HEAD)
    schema_0007 = snapshot(database_url)
    command.upgrade(alembic_config, HEAD)
    command.upgrade(
        alembic_config, "head"
    )  # 0009 sits on top of the migration these tests exercise
    command.check(alembic_config)
    assert NEW_TABLES <= set(snapshot(database_url))
    command.downgrade(alembic_config, DAY7_HEAD)
    assert snapshot(database_url) == schema_0007
    command.downgrade(alembic_config, "base")


def test_the_trigger_set_grows_by_exactly_the_day8_triggers(database_url, alembic_config):
    command.upgrade(alembic_config, DAY7_HEAD)
    day7 = kinds(database_url, "trigger")
    command.upgrade(alembic_config, HEAD)
    head = kinds(database_url, "trigger")
    assert day7 < head and head - day7 == set(migration()._new_trigger_names())


def test_no_ledger_table_is_touched_and_no_balance_is_stored(database_url, alembic_config):
    command.upgrade(alembic_config, DAY7_HEAD)
    before = snapshot(database_url)
    command.upgrade(alembic_config, HEAD)
    after = snapshot(database_url)
    for table in ("journal_headers", "journal_lines", "ledger_entries", "chart_of_accounts"):
        assert after[table] == before[table], table
    # D4: every money column is an integer *_minor column and nothing is named like a balance
    for table in NEW_TABLES:
        for column in Base.metadata.tables[table].columns:
            assert not any(word in column.name for word in ("balance", "closing", "opening"))
            if "minor" in column.name:
                assert column.name.endswith("_minor") and column.type.python_type is int, column


def test_the_models_cover_exactly_the_new_tables():
    from app.models import fpa, reporting

    declared = {
        cls.__tablename__
        for module in (fpa, reporting)
        for cls in vars(module).values()
        if isinstance(cls, type) and issubclass(cls, Base) and cls is not Base
    }
    assert declared == NEW_TABLES
    assert not NOT_BUILT & set(Base.metadata.tables)


def _downgrade_refused(url, config, fragment):
    command.downgrade(config, HEAD)  # the world is at 0009 (no Day 9 rows): step back to 0008
    before = snapshot(url)
    with pytest.raises(RuntimeError) as raised:
        command.downgrade(config, DAY7_HEAD)
    assert "Cannot downgrade 0008_day8_reporting_fpa" in str(raised.value)
    assert fragment in str(raised.value)
    assert version(url) == HEAD and snapshot(url) == before


def test_downgrade_refuses_when_a_definition_row_exists(world):
    accept(world, "report_definitions", definition_values())
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "report_definitions: 1")


def test_downgrade_refuses_when_only_a_report_run_exists(world):
    accept(world, "report_runs", run_values(world))
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "report_runs: 1")


def test_downgrade_refuses_when_a_budget_with_lines_exists(world):
    budget = new_budget(world)
    accept(world, "budget_lines", budget_line_values(world, budget))
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "budgets: 1, budget_lines: 1")


# --- permission constants ---


def test_the_day8_permission_codes_are_defined():
    expected = {
        "REPORTS_READ": "reports.read",
        "REPORTS_PROJECTS_READ": "reports.projects.read",
        "REPORTS_EXPORT": "reports.export",
        "MANAGEMENT_ACCOUNTS_PREPARE": "management_accounts.prepare",
        "MANAGEMENT_ACCOUNTS_ISSUE": "management_accounts.issue",
        "BUDGETS_READ": "budgets.read",
        "BUDGETS_MANAGE": "budgets.manage",
        "BUDGETS_APPROVE": "budgets.approve",
        "FORECASTS_READ": "forecasts.read",
        "FORECASTS_MANAGE": "forecasts.manage",
        "FORECASTS_APPROVE": "forecasts.approve",
    }
    for name, value in expected.items():
        assert getattr(codes, name) == value
    assert len(set(expected.values())) == 11


# --- scratch database: the CHECKs a trigger shadows, proved from the migration's own DDL ---


@pytest.fixture
def scratch():
    connection = sqlite3.connect(":memory:")
    for _name, ddl in migration()._NEW_TABLES:
        connection.execute(ddl)
    yield connection
    connection.close()


def scratch_refuse(connection, table, values, fragment):
    columns = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    with pytest.raises(sqlite3.IntegrityError) as raised:
        connection.execute(
            f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values())
        )
    assert fragment in str(raised.value), str(raised.value)


def scratch_accept(connection, table, values):
    columns = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    connection.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values()))


class _Ids:
    """Stand-ins for the user and company ids on the scratch database (no foreign keys there)."""

    mcuk = 1
    fake_periods = True
    preparer = 11
    approver = 12


@pytest.mark.parametrize(
    ("table", "build"),
    [
        ("budgets", lambda: budget_values(_Ids)),
        ("forecast_versions", lambda: version_values(_Ids, 1, actuals_through_period_id=1)),
    ],
)
def test_workflow_check_constraints_on_budgets_and_forecast_versions(scratch, table, build):
    base = build()
    scratch_accept(scratch, table, base)
    bad = [
        ({"status": "done"}, f"ck_{table}_status_values"),
        ({"status": "approved"}, f"ck_{table}_approved_has_approver"),
        ({"status": "rejected"}, f"ck_{table}_rejected_has_who_and_why"),
        (
            {
                "status": "rejected",
                "rejected_by_user_id": 12,
                "rejected_at": NOW,
                "reject_reason": "  ",
            },
            f"ck_{table}_rejected_has_who_and_why",
        ),
        ({"approved_by_user_id": 11}, f"ck_{table}_approver_not_preparer"),
        ({"code": " "}, f"ck_{table}_code_not_blank"),
        ({"name": ""}, f"ck_{table}_name_not_blank"),
        ({"fiscal_year": 1999}, f"ck_{table}_fiscal_year_range"),
        ({"fiscal_year": 2101}, f"ck_{table}_fiscal_year_range"),
    ]
    for index, (overrides, fragment) in enumerate(bad):
        values = {**base, "code": f"X-{index}", **overrides}
        scratch_refuse(scratch, table, values, fragment)
    scratch_accept(
        scratch,
        table,
        {
            **base,
            "code": "OK-1",
            "status": "approved",
            "approved_by_user_id": 12,
            "approved_at": NOW,
        },
    )
    scratch_accept(
        scratch,
        table,
        {
            **base,
            "code": "OK-2",
            "fiscal_year": 2027,
            "status": "rejected",
            "rejected_by_user_id": 12,
            "rejected_at": NOW,
            "reject_reason": "too high",
        },
    )


def test_pack_check_constraints_on_the_scratch_database(scratch):
    base = pack_values(_Ids)
    scratch_accept(scratch, "management_accounts", base)
    bad = [
        ({"status": "done"}, "ck_management_accounts_status_values"),
        ({"status": "issued"}, "ck_management_accounts_issued_has_issuer_and_fingerprint"),
        (
            {"status": "issued", "issued_by_user_id": 12, "issued_at": NOW},
            "ck_management_accounts_issued_has_issuer_and_fingerprint",
        ),
        ({"issued_by_user_id": 11}, "ck_management_accounts_issuer_not_preparer"),
        ({"status": "returned"}, "ck_management_accounts_returned_has_who_and_why"),
        (
            {
                "status": "returned",
                "returned_by_user_id": 12,
                "returned_at": NOW,
                "return_reason": " ",
            },
            "ck_management_accounts_returned_has_who_and_why",
        ),
    ]
    for index, (overrides, fragment) in enumerate(bad):
        scratch_refuse(
            scratch,
            "management_accounts",
            {**base, "period_id": 100 + index, **overrides},
            fragment,
        )
    scratch_accept(
        scratch,
        "management_accounts",
        {
            **base,
            "period_id": 200,
            "status": "issued",
            "issued_by_user_id": 12,
            "issued_at": NOW,
            "issued_fingerprint": "count=1",
        },
    )


# --- report definitions, lines and the account mapping ---


def test_definition_checks_and_unique_code(world):
    accept(world, "report_definitions", definition_values())
    for overrides, fragment in (
        ({"code": "PL-X", "statement": "ps"}, "ck_report_definitions_statement_values"),
        ({"code": "PL-X", "name": " "}, "ck_report_definitions_name_not_blank"),
        ({"code": " "}, "ck_report_definitions_code_not_blank"),
        ({"code": "PL-TEST"}, "UNIQUE"),
    ):
        refuse(world, "report_definitions", fragment, definition_values(**overrides))
    for statement in ("pl", "bs", "cf"):
        accept(
            world,
            "report_definitions",
            definition_values(code=f"D-{statement}", statement=statement),
        )


def test_report_line_checks_and_unique_code_per_definition(world):
    definition = accept(world, "report_definitions", definition_values())
    other = accept(world, "report_definitions", definition_values(code="PL-OTHER"))
    accept(world, "report_lines", line_values(definition))
    for line_type in ("accounts", "group", "subtotal", "fixed", "note"):
        accept(
            world,
            "report_lines",
            line_values(definition, code=f"t-{line_type}", line_type=line_type),
        )
    accept(world, "report_lines", line_values(other))  # the same code in another definition
    accept(
        world,
        "report_lines",
        line_values(definition, code="sub", line_type="subtotal", components='["rev", "cos"]'),
    )
    for overrides, fragment in (
        ({"code": "x", "line_type": "total"}, "ck_report_lines_line_type_values"),
        ({"code": "x", "label": " "}, "ck_report_lines_label_not_blank"),
        ({"code": ""}, "ck_report_lines_code_not_blank"),
        ({"code": "x", "components": "[not json"}, "ck_report_lines_components_json"),
        ({"code": "rev"}, "UNIQUE"),
        ({"code": "x", "sort_order": None}, "NOT NULL"),
    ):
        refuse(world, "report_lines", fragment, line_values(definition, **overrides))


def test_a_line_account_row_needs_a_line_of_the_same_definition(world):
    pl = accept(world, "report_definitions", definition_values())
    bs = accept(world, "report_definitions", definition_values(code="BS-TEST", statement="bs"))
    pl_line = accept(world, "report_lines", line_values(pl))
    bs_line = accept(world, "report_lines", line_values(bs, code="cash"))
    mapping = {
        "definition_id": pl,
        "line_id": pl_line,
        "account_id": account(world, "4000"),
        "created_at": NOW,
    }
    message = "the report line must belong to the report definition"
    refuse(world, "report_line_accounts", message, {**mapping, "line_id": bs_line})
    row = accept(world, "report_line_accounts", mapping)
    # an account is mapped once per definition, and may be mapped again in another one
    refuse(world, "report_line_accounts", "UNIQUE", mapping)
    accept(
        world,
        "report_line_accounts",
        {**mapping, "definition_id": bs, "line_id": bs_line, "cash_flow_role": "cash"},
    )
    refuse_update(world, "report_line_accounts", row, message, line_id=bs_line)
    refuse(
        world,
        "report_line_accounts",
        "ck_report_line_accounts_cash_flow_role_not_blank",
        {**mapping, "account_id": account(world, "5100"), "cash_flow_role": " "},
    )
    update(world, "report_line_accounts", row, cash_flow_role="operating")


# --- budgets ---


def test_budget_inserts_and_unique_code(world):
    refuse(
        world,
        "budgets",
        "a budget can only be inserted as a draft",
        budget_values(world, status="submitted"),
    )
    budget = new_budget(world)
    assert scalar(world, "SELECT status FROM budgets WHERE id = :i", i=budget) == "draft"
    refuse(world, "budgets", "UNIQUE", budget_values(world))
    accept(world, "budgets", budget_values(world, code="BUD-2"))
    accept(world, "budgets", budget_values(world, fiscal_year=FY + 1))  # same code, next year
    accept(world, "budgets", budget_values(world, company_id=world.company_ids["MIEG"]))


def test_budget_status_steps_approver_and_freezing(world):
    budget = new_budget(world)
    illegal = "illegal budget status step"
    refuse_update(
        world, "budgets", budget, illegal, status="approved",
        approved_by_user_id=world.approver, approved_at=NOW,
    )  # fmt: skip
    refuse_update(world, "budgets", budget, illegal, status="rejected")
    submit(world, "budgets", budget)
    refuse_update(world, "budgets", budget, illegal, status="draft")  # no recall once submitted
    # segregation of duties: the approver is not the preparer (CHECK)
    refuse_update(
        world,
        "budgets",
        budget,
        "ck_budgets_approver_not_preparer",
        status="approved",
        approved_by_user_id=world.preparer,
        approved_at=NOW,
    )
    refuse_update(
        world, "budgets", budget, "ck_budgets_rejected_has_who_and_why", status="rejected"
    )
    approve(world, "budgets", budget)
    for column, value in (
        ("name", "Renamed"),
        ("status", "draft"),
        ("status", "rejected"),
        ("approved_by_user_id", world.poster),
    ):
        refuse_update(
            world, "budgets", budget, "an approved budget cannot be changed", **{column: value}
        )
    refuse(
        world, "DELETE FROM budgets WHERE id = :i", "only a draft budget can be deleted", i=budget
    )
    # a rejected budget goes back to draft for rework and can be deleted as a draft
    other = new_budget(world, code="BUD-2")
    submit(world, "budgets", other)
    reject(world, "budgets", other)
    update(world, "budgets", other, status="draft")
    run(world, "DELETE FROM budgets WHERE id = :i", i=other)
    third = new_budget(world, code="BUD-3")
    submit(world, "budgets", third)
    refuse(
        world, "DELETE FROM budgets WHERE id = :i", "only a draft budget can be deleted", i=third
    )


def test_one_approved_budget_per_company_and_year(world):
    first = new_budget(world)
    second = new_budget(world, code="BUD-2")
    submit(world, "budgets", first)
    submit(world, "budgets", second)
    approve(world, "budgets", first)
    refuse_update(
        world,
        "budgets",
        second,
        "UNIQUE",
        status="approved",
        approved_by_user_id=world.approver,
        approved_at=NOW,
    )
    # drafts, rejected budgets, other years and other companies do not count
    reject(world, "budgets", second)
    accept(world, "budgets", budget_values(world, code="BUD-3"))
    next_year = new_budget(world, code="BUD-1", fiscal_year=FY + 1)
    submit(world, "budgets", next_year)
    approve(world, "budgets", next_year)
    mieg = new_budget(world, company_id=world.company_ids["MIEG"])
    submit(world, "budgets", mieg)
    approve(world, "budgets", mieg)
    assert scalar(world, "SELECT count(*) FROM budgets WHERE status = 'approved'") == 3


def test_a_budget_in_use_keeps_its_company_and_year(world):
    budget = new_budget(world)
    run(world, "UPDATE budgets SET fiscal_year = :y WHERE id = :i", y=FY + 1, i=budget)  # no lines
    run(world, "UPDATE budgets SET fiscal_year = :y WHERE id = :i", y=FY, i=budget)
    accept(world, "budget_lines", budget_line_values(world, budget))
    message = "the company and fiscal year of a budget in use cannot be changed"
    refuse_update(world, "budgets", budget, message, fiscal_year=FY + 1)
    refuse_update(world, "budgets", budget, message, company_id=world.company_ids["MIEG"])
    update(world, "budgets", budget, name="Renamed while draft")
    other = new_budget(world, code="BUD-2")
    accept(world, "forecast_versions", version_values(world, other))
    refuse_update(world, "budgets", other, message, fiscal_year=FY + 1)


def test_budget_line_unique_and_amounts(world):
    budget = new_budget(world)
    values = budget_line_values(world, budget)
    accept(world, "budget_lines", values)
    refuse(world, "budget_lines", "UNIQUE", values)
    accept(world, "budget_lines", budget_line_values(world, budget, number=3))
    accept(world, "budget_lines", budget_line_values(world, budget, code="5100"))
    accept(world, "budget_lines", budget_line_values(world, budget, code="6000", amount_minor=0))
    refuse(
        world,
        "budget_lines",
        "NOT NULL",
        budget_line_values(world, budget, code="6300", amount_minor=None),
    )
    # a negative amount (a credit to a cost) is allowed: the sign is the normal-side direction
    accept(world, "budget_lines", budget_line_values(world, budget, code="6500", amount_minor=-5))


def test_budget_line_period_and_account_rules(world):
    budget = new_budget(world)
    period_rule = "the budget line period must belong to the budget company and fiscal year"
    refuse(
        world,
        "budget_lines",
        period_rule,
        budget_line_values(world, budget, period_id=period(world, 1, "MIEG")),
    )
    refuse(
        world,
        "budget_lines",
        period_rule,
        budget_line_values(world, budget, period_id=period(world, 1, fiscal_year=FY + 1)),
    )
    account_rule = "a budget line must be on a P&L account"
    for code in ("1010", "2100", "3000"):  # asset, liability, equity
        refuse(world, "budget_lines", account_rule, budget_line_values(world, budget, code=code))
    for code in ("4000", "5100", "6000", "7100"):  # income, cost of sales, expense, finance
        accept(world, "budget_lines", budget_line_values(world, budget, code=code))
    line = scalar(world, "SELECT id FROM budget_lines ORDER BY id LIMIT 1")
    refuse_update(world, "budget_lines", line, account_rule, account_id=account(world, "1010"))
    refuse_update(
        world,
        "budget_lines",
        line,
        period_rule,
        period_id=period(world, 1, "MIEG"),
    )
    update(world, "budget_lines", line, amount_minor=777)


def test_budget_lines_are_frozen_unless_the_budget_is_a_draft(world):
    budget = new_budget(world)
    line = accept(world, "budget_lines", budget_line_values(world, budget))
    other = new_budget(world, code="BUD-2")
    other_line = accept(world, "budget_lines", budget_line_values(world, other))
    message = "budget lines change only while the budget is a draft"
    for status_steps in ("submitted", "rejected", "approved"):
        if status_steps == "submitted":
            submit(world, "budgets", budget)
        elif status_steps == "rejected":
            reject(world, "budgets", budget)
        else:
            update(world, "budgets", budget, status="draft")
            submit(world, "budgets", budget)
            approve(world, "budgets", budget)
        refuse(world, "budget_lines", message, budget_line_values(world, budget, code="5100"))
        refuse_update(world, "budget_lines", line, message, amount_minor=1)
        refuse(world, "DELETE FROM budget_lines WHERE id = :i", message, i=line)
        # a line cannot be moved into (or out of) a frozen budget either
        refuse_update(world, "budget_lines", other_line, message, budget_id=budget)
    update(world, "budget_lines", other_line, amount_minor=1)
    run(world, "DELETE FROM budget_lines WHERE id = :i", i=other_line)


# --- forecast versions and lines ---


def test_forecast_version_inserts_references_and_unique_code(world):
    budget = new_budget(world)
    refuse(
        world,
        "forecast_versions",
        "a forecast version can only be inserted as a draft",
        version_values(world, budget, status="approved"),
    )
    version_id = accept(world, "forecast_versions", version_values(world, budget))
    refuse(world, "forecast_versions", "UNIQUE", version_values(world, budget))
    reference_rule = "the forecast base budget and actuals period must be of the version company"
    refuse(
        world,
        "forecast_versions",
        reference_rule,
        version_values(world, budget, code="FC-X", fiscal_year=FY + 1),
    )  # the base budget is of another year
    refuse(
        world,
        "forecast_versions",
        reference_rule,
        version_values(
            world, budget, code="FC-X", actuals_through_period_id=period(world, 1, "MIEG")
        ),
    )
    refuse(
        world,
        "forecast_versions",
        reference_rule,
        version_values(
            world,
            budget,
            code="FC-X",
            actuals_through_period_id=period(world, 1, fiscal_year=FY + 1),
        ),
    )
    mieg_budget = new_budget(world, company_id=world.company_ids["MIEG"])
    refuse(
        world,
        "forecast_versions",
        reference_rule,
        version_values(world, mieg_budget, code="FC-X"),
    )
    mieg_version = accept(
        world,
        "forecast_versions",
        version_values(
            world,
            mieg_budget,
            code="FC-MIEG",
            company_id=world.company_ids["MIEG"],
            actuals_through_period_id=period(world, 1, "MIEG"),
        ),
    )
    # a copy: same company only
    accept(
        world,
        "forecast_versions",
        version_values(world, budget, code="FC-COPY", copied_from_id=version_id),
    )
    refuse(
        world,
        "forecast_versions",
        reference_rule,
        version_values(world, budget, code="FC-BAD-COPY", copied_from_id=mieg_version),
    )
    refuse_update(
        world,
        "forecast_versions",
        version_id,
        "ck_forecast_versions_not_copied_from_itself",
        copied_from_id=version_id,
    )


def test_forecast_version_status_steps_approver_and_freezing(world):
    version_id = new_version(world)
    illegal = "illegal forecast version status step"
    refuse_update(world, "forecast_versions", version_id, illegal, status="approved")
    submit(world, "forecast_versions", version_id)
    refuse_update(world, "forecast_versions", version_id, illegal, status="draft")
    refuse_update(
        world,
        "forecast_versions",
        version_id,
        "ck_forecast_versions_approver_not_preparer",
        status="approved",
        approved_by_user_id=world.preparer,
        approved_at=NOW,
    )
    refuse_update(
        world,
        "forecast_versions",
        version_id,
        "ck_forecast_versions_approved_has_approver",
        status="approved",
    )
    approve(world, "forecast_versions", version_id)
    for column, value in (("name", "Renamed"), ("status", "draft")):
        refuse_update(
            world,
            "forecast_versions",
            version_id,
            "an approved forecast version cannot be changed",
            **{column: value},
        )
    refuse(
        world,
        "DELETE FROM forecast_versions WHERE id = :i",
        "only a draft forecast version can be deleted",
        i=version_id,
    )
    # several approved versions may exist (the history of record); only budgets have one-per-year
    second = new_version(world, code="FC-2")
    submit(world, "forecast_versions", second)
    approve(world, "forecast_versions", second)
    rejected = new_version(world, code="FC-3")
    submit(world, "forecast_versions", rejected)
    reject(world, "forecast_versions", rejected)
    update(world, "forecast_versions", rejected, status="draft")
    run(world, "DELETE FROM forecast_versions WHERE id = :i", i=rejected)


def test_forecast_lines_fall_after_the_actuals_period_in_the_year(world):
    version_id = new_version(world)  # actuals through P01 (October)
    rule = "a forecast line period must be in the version fiscal year and after its actuals"
    refuse(world, "forecast_lines", rule, forecast_line_values(world, version_id, number=1))
    refuse(
        world,
        "forecast_lines",
        rule,
        forecast_line_values(world, version_id, period_id=period(world, 1, "MIEG")),
    )
    refuse(
        world,
        "forecast_lines",
        rule,
        forecast_line_values(world, version_id, period_id=period(world, 3, fiscal_year=FY + 1)),
    )
    refuse(
        world,
        "forecast_lines",
        rule,
        forecast_line_values(world, version_id, period_id=period(world, 3, fiscal_year=FY - 1)),
    )
    line = accept(world, "forecast_lines", forecast_line_values(world, version_id, number=2))
    accept(world, "forecast_lines", forecast_line_values(world, version_id, number=12))
    refuse(world, "forecast_lines", "UNIQUE", forecast_line_values(world, version_id, number=2))
    refuse_update(world, "forecast_lines", line, rule, period_id=period(world, 1))
    update(world, "forecast_lines", line, amount_minor=5)
    # a later actuals-through month: a line at or before it is refused
    later = new_version(world, code="FC-LATE", actuals_through_period_id=period(world, 3))
    refuse(world, "forecast_lines", rule, forecast_line_values(world, later, number=3))
    refuse(world, "forecast_lines", rule, forecast_line_values(world, later, number=2))
    accept(world, "forecast_lines", forecast_line_values(world, later, number=4))


def test_forecast_lines_are_on_pl_accounts_only(world):
    version_id = new_version(world)
    rule = "a forecast line must be on a P&L account"
    for code in ("1010", "2100", "3000"):
        refuse(world, "forecast_lines", rule, forecast_line_values(world, version_id, code=code))
    for code in ("4000", "5100", "6000", "7100"):
        accept(world, "forecast_lines", forecast_line_values(world, version_id, code=code))
    line = scalar(world, "SELECT id FROM forecast_lines ORDER BY id LIMIT 1")
    refuse_update(world, "forecast_lines", line, rule, account_id=account(world, "1010"))


def test_forecast_lines_are_frozen_unless_the_version_is_a_draft(world):
    version_id = new_version(world)
    line = accept(world, "forecast_lines", forecast_line_values(world, version_id))
    other = new_version(world, code="FC-2")
    other_line = accept(world, "forecast_lines", forecast_line_values(world, other))
    message = "forecast lines change only while the forecast is a draft"
    submit(world, "forecast_versions", version_id)
    for step in ("submitted", "approved"):
        if step == "approved":
            approve(world, "forecast_versions", version_id)
        refuse(world, "forecast_lines", message, forecast_line_values(world, version_id, number=4))
        refuse_update(world, "forecast_lines", line, message, amount_minor=1)
        refuse(world, "DELETE FROM forecast_lines WHERE id = :i", message, i=line)
        refuse_update(world, "forecast_lines", other_line, message, version_id=version_id)
    update(world, "forecast_lines", other_line, amount_minor=1)
    run(world, "DELETE FROM forecast_lines WHERE id = :i", i=other_line)


def test_a_version_cannot_move_its_actuals_period_past_its_lines(world):
    version_id = new_version(world)
    accept(world, "forecast_lines", forecast_line_values(world, version_id, number=3))
    message = "cannot move past its lines"
    refuse_update(
        world, "forecast_versions", version_id, message, actuals_through_period_id=period(world, 3)
    )
    refuse_update(world, "forecast_versions", version_id, message, fiscal_year=FY + 1)
    update(world, "forecast_versions", version_id, actuals_through_period_id=period(world, 2))
    empty = new_version(world, code="FC-2")
    update(world, "forecast_versions", empty, actuals_through_period_id=period(world, 6))


# --- scenarios and assumptions ---


def test_scenarios_belong_to_the_base_versions_company(world):
    version_id = new_version(world)
    mieg_budget = new_budget(world, company_id=world.company_ids["MIEG"])
    mieg_version = accept(
        world,
        "forecast_versions",
        version_values(
            world,
            mieg_budget,
            code="FC-MIEG",
            company_id=world.company_ids["MIEG"],
            actuals_through_period_id=period(world, 1, "MIEG"),
        ),
    )
    rule = "the scenario base version must belong to the scenario company"
    scenario = accept(world, "forecast_scenarios", scenario_values(world, version_id))
    refuse(world, "forecast_scenarios", rule, scenario_values(world, mieg_version, code="SC-2"))
    refuse(world, "forecast_scenarios", "UNIQUE", scenario_values(world, version_id))
    accept(
        world,
        "forecast_scenarios",
        scenario_values(
            world,
            mieg_version,
            company_id=world.company_ids["MIEG"],
            code="SC-1",
        ),
    )  # the code is unique per company
    refuse(
        world,
        "forecast_scenarios",
        "ck_forecast_scenarios_name_not_blank",
        scenario_values(world, version_id, code="SC-3", name=" "),
    )
    refuse_update(world, "forecast_scenarios", scenario, rule, base_version_id=mieg_version)
    # a scenario may sit on an approved version of record (that is what a what-if is for)
    submit(world, "forecast_versions", version_id)
    approve(world, "forecast_versions", version_id)
    accept(world, "forecast_scenarios", scenario_values(world, version_id, code="SC-4"))


def test_assumption_owner_driver_and_percent_format(world):
    version_id = new_version(world)
    scenario = accept(world, "forecast_scenarios", scenario_values(world, version_id))
    on_version = assumption_values(world, version_id=version_id)
    on_scenario = assumption_values(world, scenario_id=scenario)
    accept(world, "forecast_assumptions", on_version)
    accept(world, "forecast_assumptions", on_scenario)
    # exactly one of version and scenario
    refuse(
        world,
        "forecast_assumptions",
        "ck_forecast_assumptions_one_owner",
        assumption_values(world),
    )
    refuse(
        world,
        "forecast_assumptions",
        "ck_forecast_assumptions_one_owner",
        assumption_values(world, version_id=version_id, scenario_id=scenario),
    )
    for driver in ("revenue_pct", "cost_of_sales_pct", "payroll_pct", "overheads_pct"):
        accept(world, "forecast_assumptions", {**on_scenario, "driver": driver})
    refuse(
        world,
        "forecast_assumptions",
        "ck_forecast_assumptions_driver_values",
        {**on_scenario, "driver": "margin_pct"},
    )
    for good in ("0.00", "5.00", "-12.50", "100.00", "1000.00", "-100.00", "07.25"):
        accept(world, "forecast_assumptions", {**on_scenario, "value_pct": good})
    for bad in ("5", "5.5", "5.000", "abc", "--5.00", "-", "", "1000.01", "-100.01", "+5.00",
                "1e2", "5.0.0", ".50", "5.", "1 2.00"):  # fmt: skip
        refuse(
            world,
            "forecast_assumptions",
            "ck_forecast_assumptions_value_pct_format",
            {**on_scenario, "value_pct": bad},
        )


def test_assumption_period_belongs_to_the_owners_company_and_year(world):
    version_id = new_version(world)
    scenario = accept(world, "forecast_scenarios", scenario_values(world, version_id))
    rule = "the assumption start period must be in the owner company and fiscal year"
    for owner in ({"version_id": version_id}, {"scenario_id": scenario}):
        refuse(
            world,
            "forecast_assumptions",
            rule,
            assumption_values(world, from_period_id=period(world, 3, "MIEG"), **owner),
        )
        refuse(
            world,
            "forecast_assumptions",
            rule,
            assumption_values(world, from_period_id=period(world, 3, fiscal_year=FY + 1), **owner),
        )
        accept(world, "forecast_assumptions", assumption_values(world, **owner))
    row = scalar(world, "SELECT id FROM forecast_assumptions ORDER BY id LIMIT 1")
    refuse_update(world, "forecast_assumptions", row, rule, from_period_id=period(world, 3, "MIEG"))


def test_a_versions_assumptions_are_frozen_unless_it_is_a_draft(world):
    version_id = new_version(world)
    scenario = accept(world, "forecast_scenarios", scenario_values(world, version_id))
    row = accept(world, "forecast_assumptions", assumption_values(world, version_id=version_id))
    scenario_row = accept(
        world, "forecast_assumptions", assumption_values(world, scenario_id=scenario)
    )
    other = new_version(world, code="FC-2")
    other_row = accept(world, "forecast_assumptions", assumption_values(world, version_id=other))
    message = "the assumptions of a forecast version change only while it is a draft"
    submit(world, "forecast_versions", version_id)
    for step in ("submitted", "approved"):
        if step == "approved":
            approve(world, "forecast_versions", version_id)
        refuse(
            world,
            "forecast_assumptions",
            message,
            assumption_values(world, version_id=version_id, driver="payroll_pct"),
        )
        refuse_update(world, "forecast_assumptions", row, message, value_pct="1.00")
        refuse(world, "DELETE FROM forecast_assumptions WHERE id = :i", message, i=row)
        refuse_update(world, "forecast_assumptions", other_row, message, version_id=version_id)
        # a what-if scenario on the same (now frozen) version stays editable
        update(world, "forecast_assumptions", scenario_row, value_pct="2.00")
    update(world, "forecast_assumptions", other_row, value_pct="3.00")
    run(world, "DELETE FROM forecast_assumptions WHERE id = :i", i=other_row)
    run(world, "DELETE FROM forecast_assumptions WHERE id = :i", i=scenario_row)


# --- management accounts packs and comments ---


def test_pack_inserts_references_and_one_live_pack_per_period(world):
    refuse(
        world,
        "management_accounts",
        "a management accounts pack can only be inserted as a draft",
        pack_values(world, status="issued"),
    )
    reference_rule = "the pack period, budget and forecast version must belong to the pack company"
    refuse(
        world,
        "management_accounts",
        reference_rule,
        pack_values(world, period_id=period(world, 1, "MIEG")),
    )
    mieg_budget = new_budget(world, company_id=world.company_ids["MIEG"])
    refuse(world, "management_accounts", reference_rule, pack_values(world, budget_id=mieg_budget))
    budget = new_budget(world)
    version_id = new_version(world, budget)
    pack = accept(
        world,
        "management_accounts",
        pack_values(world, budget_id=budget, forecast_version_id=version_id),
    )
    refuse(world, "management_accounts", "UNIQUE", pack_values(world))
    accept(world, "management_accounts", pack_values(world, period_id=period(world, 2)))
    accept(
        world,
        "management_accounts",
        pack_values(
            world, company_id=world.company_ids["MIEG"], period_id=period(world, 1, "MIEG")
        ),
    )
    refuse_update(world, "management_accounts", pack, reference_rule, budget_id=mieg_budget)
    # a returned pack does not block a new one for the same period
    to_review(world, pack)
    return_pack(world, pack)
    accept(world, "management_accounts", pack_values(world))
    assert (
        scalar(
            world,
            "SELECT count(*) FROM management_accounts WHERE period_id = :p",
            p=period(world, 1),
        )
        == 2
    )


def test_pack_status_steps_issuer_and_freezing(world):
    pack = new_pack(world)
    illegal = "illegal management accounts pack status step"
    refuse_update(world, "management_accounts", pack, illegal, status="issued")
    refuse_update(world, "management_accounts", pack, illegal, status="returned")
    to_review(world, pack)
    refuse_update(world, "management_accounts", pack, illegal, status="draft")
    # segregation of duties: the issuer is not the preparer (CHECK)
    refuse_update(
        world,
        "management_accounts",
        pack,
        "ck_management_accounts_issuer_not_preparer",
        status="issued",
        issued_by_user_id=world.preparer,
        issued_at=NOW,
        issued_fingerprint="count=1",
    )
    refuse_update(
        world,
        "management_accounts",
        pack,
        "ck_management_accounts_issued_has_issuer_and_fingerprint",
        status="issued",
        issued_by_user_id=world.approver,
        issued_at=NOW,
    )
    issue(world, pack)
    for column, value in (("budget_id", None), ("status", "draft"), ("status", "returned")):
        refuse_update(
            world,
            "management_accounts",
            pack,
            "an issued or returned management accounts pack cannot be changed",
            **{column: value},
        )
    refuse(
        world,
        "DELETE FROM management_accounts WHERE id = :i",
        "only a draft management accounts pack can be deleted",
        i=pack,
    )
    # returned is final too; a draft can be deleted
    other = new_pack(world, period_id=period(world, 2))
    to_review(world, other)
    refuse_update(
        world,
        "management_accounts",
        other,
        "ck_management_accounts_returned_has_who_and_why",
        status="returned",
    )
    return_pack(world, other)
    refuse_update(
        world,
        "management_accounts",
        other,
        "an issued or returned management accounts pack cannot be changed",
        status="draft",
    )
    draft = new_pack(world, period_id=period(world, 3))
    run(world, "DELETE FROM management_accounts WHERE id = :i", i=draft)


def test_pack_comments_are_frozen_once_issued(world):
    pack = new_pack(world)
    other = new_pack(world, period_id=period(world, 2))
    values = comment_values(pack, world.preparer)
    comment = accept(world, "management_account_comments", values)
    other_comment = accept(
        world, "management_account_comments", comment_values(other, world.preparer)
    )
    accept(
        world,
        "management_account_comments",
        {**values, "section": "balance_sheet", "line_code": "cash_at_bank"},
    )
    for overrides, fragment in (
        ({"body": "  "}, "ck_management_account_comments_body_not_blank"),
        ({"section": ""}, "ck_management_account_comments_section_not_blank"),
        ({"body": None}, "NOT NULL"),
        ({"author_user_id": None}, "NOT NULL"),
    ):
        refuse(world, "management_account_comments", fragment, {**values, **overrides})
    update(world, "management_account_comments", comment, body="Edited while in draft")
    to_review(world, pack)
    update(world, "management_account_comments", comment, body="Edited in review")
    issue(world, pack)
    message = "the comments of an issued management accounts pack cannot be changed"
    refuse(world, "management_account_comments", message, {**values, "body": "Late comment"})
    refuse_update(world, "management_account_comments", comment, message, body="Late edit")
    refuse(world, "DELETE FROM management_account_comments WHERE id = :i", message, i=comment)
    refuse_update(world, "management_account_comments", other_comment, message, pack_id=pack)
    # a returned pack's commentary is not frozen by this rule (only an issued pack's is)
    to_review(world, other)
    return_pack(world, other)
    accept(world, "management_account_comments", comment_values(other, world.preparer, body="Why"))


# --- report runs ---


def test_report_runs_are_insert_only_and_hold_no_figures(world):
    values = run_values(world)
    row = accept(world, "report_runs", values)
    for fmt in ("csv", "zip", "screen"):
        accept(world, "report_runs", {**values, "format": fmt})
    for overrides, fragment in (
        ({"format": "xlsx"}, "ck_report_runs_format_values"),
        ({"format": "pdf"}, "ck_report_runs_format_values"),
        ({"kind": " "}, "ck_report_runs_kind_not_blank"),
        ({"parameters": "{not json"}, "ck_report_runs_parameters_json"),
        ({"ledger_fingerprint": None}, "NOT NULL"),
        ({"generated_by_user_id": None}, "NOT NULL"),
    ):
        refuse(world, "report_runs", fragment, {**values, **overrides})
    message = "report runs are insert-only"
    refuse_update(world, "report_runs", row, message, kind="other")
    refuse(world, "DELETE FROM report_runs WHERE id = :i", message, i=row)
    refuse(world, "DELETE FROM report_runs", message)
    columns = table_columns(database_url_of(world), "report_runs")
    assert columns == [
        "id",
        "company_id",
        "kind",
        "parameters",
        "format",
        "ledger_fingerprint",
        "management_account_id",
        "generated_by_user_id",
        "generated_at",
    ]  # no amount or balance column


def database_url_of(bw) -> str:
    return bw.session.get_bind().url.render_as_string(hide_password=False)


def test_a_report_run_may_name_a_pack_of_its_own_company_only(world):
    pack = new_pack(world)
    mieg_pack = new_pack(
        world, company_id=world.company_ids["MIEG"], period_id=period(world, 1, "MIEG")
    )
    accept(
        world,
        "report_runs",
        run_values(world, kind="management-accounts", format="zip", management_account_id=pack),
    )
    refuse(
        world,
        "report_runs",
        "the report run pack must belong to the run company",
        run_values(world, management_account_id=mieg_pack),
    )
    accept(
        world,
        "report_runs",
        run_values(world, company_id=world.company_ids["MIEG"], management_account_id=mieg_pack),
    )
