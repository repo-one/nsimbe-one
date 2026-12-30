"""Day 9 P1 schema: migration 0009 (upgrade from a populated Day 8 database, exact downgrade,
refusals, `alembic check`), the 15 new audit / controls / close tables, every CHECK, UNIQUE and
trigger exercised with raw SQL (a refused statement next to an accepted one), the ledger
closed-period trigger with its opening-balance waiver, the insert-only audit trail, and the Day 9
permission constants.

Each refused statement runs in a savepoint and must name the constraint or trigger message it
breaks. A CHECK that a trigger shadows is proved with a row the trigger lets through. Nothing here
copies a bar figure; the amounts and dates are arbitrary test values.
"""

import importlib.util
import json
import re
import shutil
import sqlite3
from datetime import date
from pathlib import Path

import gl_world
import pytest
from alembic import command
from conftest import make_alembic_config
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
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

import app.models  # noqa: F401  (registers every model)
from app.database.base import Base
from app.database.session import create_db_engine
from app.demo_data.access_controls import seed_approval_matrix
from app.engines.ledger.service import create_draft
from app.models import ApprovalMatrix, Company, SodRule, User
from app.permissions import codes

world_template = gl_world.world_template


@pytest.fixture
def world(world_template, tmp_path):
    """The gl_world database with the Day 9 reference tables empty again: the world template
    registers the approval matrix (P4: the approve hooks fail closed), and these schema tests
    need `approval_matrix` and `sod_rules` empty (downgrade refuses rows; band tests insert
    their own bands)."""
    path = Path(shutil.copy(world_template, tmp_path / "world.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        session.execute(delete(ApprovalMatrix))
        session.execute(delete(SodRule))
        session.commit()
        yield gl_world.World(
            session=session,
            company_ids=dict(session.execute(select(Company.code, Company.id)).all()),
            user_ids=dict(session.execute(select(User.username, User.id)).all()),
        )
    engine.dispose()


DAY8_HEAD = "0008_day8_reporting_fpa"
HEAD = "0009_day9_audit_controls_close"
NOW = "2026-11-10 09:00:00"
LATER = "2026-11-11 09:00:00"
MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "migrations"
    / "versions"
    / "0009_day9_audit_controls_close.py"
)
NEW_TABLES = {
    "attachments",
    "control_register",
    "period_close_attempts",
    "control_tests",
    "control_signoffs",
    "control_evidence",
    "period_close_signoffs",
    "approval_matrix",
    "sod_rules",
    "compliance_obligations",
    "compliance_calendar",
    "audit_findings",
    "audit_actions",
    "audit_evidence",
    "backup_history",
}
NOT_BUILT = {"period_close_tasks", "approval_requests", "document_register"}
# Counts at 0008 (the Day 8 gate) and the Day 9 additions: 15 tables and 59 triggers.
DAY8_TABLES = 97  # tables excluding sqlite_ and alembic_version (the plan's 98 counts it)
DAY8_TRIGGERS = 315
DAY9_TRIGGERS = 59
DAY9_TRIGGERS_BY_TABLE = {
    "ledger_entries": 1,
    "audit_logs": 2,
    "period_close_attempts": 4,
    "period_close_signoffs": 4,
    "attachments": 2,
    "control_tests": 11,
    "control_signoffs": 4,
    "control_evidence": 4,
    "approval_matrix": 2,
    "compliance_calendar": 4,
    "audit_findings": 9,
    "audit_actions": 5,
    "audit_evidence": 4,
    "backup_history": 3,
}
# The plan's "Tables (migration 0009)" columns, in table order, plus created_at on the four
# register-style tables (stated in the migration docstring).
EXPECTED_COLUMNS = {
    "control_register": (
        "id company_id code name pass_condition description control_type category evaluator "
        "parameters owner_role_code due_working_day frequency risk sort_order is_active created_at"
    ),
    "control_tests": (
        "id control_id period_id close_attempt_id kind result measured sample_description steps "
        "status tested_by tested_at submitted_at"
    ),
    "control_signoffs": "id control_test_id decision comment signed_by signed_at",
    "control_evidence": "id control_test_id attachment_id description added_by added_at",
    "attachments": (
        "id company_id filename content_type size_bytes sha256 storage_key uploaded_by uploaded_at"
    ),
    "period_close_attempts": (
        "id company_id period_id attempt_number result failing_controls attempted_by attempted_at"
    ),
    "period_close_signoffs": "id company_id period_id action close_attempt_id reason by_user_id at",
    "approval_matrix": (
        "id company_id document_type min_amount_minor max_amount_minor approver_roles note "
        "created_at"
    ),
    "sod_rules": (
        "id code name permission_a permission_b risk mitigation_document_check created_at"
    ),
    "compliance_obligations": (
        "id company_id code name authority frequency due_rule owner_role_code note created_at"
    ),
    "compliance_calendar": (
        "id obligation_id company_id period_label due_date status completed_by completed_at "
        "reference attachment_id"
    ),
    "audit_findings": (
        "id company_id reference title severity description recommendation control_id "
        "control_test_id close_attempt_id owner_user_id status raised_by raised_at closed_by "
        "closed_at"
    ),
    "audit_actions": (
        "id finding_id description owner_user_id due_date status completed_by completed_at"
    ),
    "audit_evidence": "id finding_id action_id attachment_id added_by added_at",
    "backup_history": (
        "id file_name size_bytes sha256 alembic_revision table_counts ledger_fingerprint "
        "created_by created_at verify_status verified_by verified_at verify_detail"
    ),
}
SHA_A = "a" * 64
SHA_B = "b" * 64


def migration():
    spec = importlib.util.spec_from_file_location("migration_0009", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def kinds(url, kind):
    return {name for name, (k, *_rest) in snapshot(url).items() if k == kind}


# --- data helpers (raw SQL, arbitrary values) ---


def user(bw, name):
    return bw.user_ids[name]


def maker(bw):
    return user(bw, "hannah.doyle")


def signer(bw):
    return user(bw, "richard.ashworth")


def third(bw):
    return user(bw, "james.holloway")


def fourth(bw):
    return user(bw, "oliver.grant")


def period(bw, company="MCUK", number=1):
    return scalar(
        bw,
        "SELECT id FROM financial_periods WHERE company_id = :c AND fiscal_year = "
        "(SELECT min(fiscal_year) FROM financial_periods WHERE company_id = :c) "
        "AND period_number = :n",
        c=bw.company_ids[company],
        n=number,
    )


def set_period(bw, period_id, status):
    run(bw, "UPDATE financial_periods SET status = :s WHERE id = :p", s=status, p=period_id)


def put(bw, table, values):
    return accept(bw, table, values)


def no(bw, table, fragment, values):
    refuse(bw, table, fragment, values)


def update(bw, table, row_id, **sets):
    clause = ", ".join(f"{column} = :{column}" for column in sets)
    return run(bw, f"UPDATE {table} SET {clause} WHERE id = :row_id", row_id=row_id, **sets)


def no_update(bw, table, row_id, fragment, **sets):
    clause = ", ".join(f"{column} = :{column}" for column in sets)
    refuse(bw, f"UPDATE {table} SET {clause} WHERE id = :row_id", fragment, row_id=row_id, **sets)


def no_delete(bw, table, row_id, fragment):
    refuse(bw, f"DELETE FROM {table} WHERE id = :row_id", fragment, row_id=row_id)


def count(bw, table):
    return scalar(bw, f"SELECT count(*) FROM {table}")


def attachment_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "filename": "evidence.pdf",
        "content_type": "application/pdf",
        "size_bytes": 1234,
        "sha256": SHA_A,
        "storage_key": SHA_A,
        "uploaded_by": maker(bw),
        "uploaded_at": NOW,
    }
    values.update(overrides)
    return values


def control_values(bw, code="CTL-1", **overrides):
    values = {
        "company_id": bw.mcuk,
        "code": code,
        "name": "Test control",
        "pass_condition": "The measured difference is zero.",
        "description": None,
        "control_type": "automated",
        "category": "close",
        "evaluator": "suspense_zero",
        "parameters": '{"account": "0000"}',
        "owner_role_code": "FC",
        "due_working_day": 3,
        "frequency": "monthly",
        "risk": "Unresolved items hide errors.",
        "sort_order": 1,
        "is_active": 1,
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def manual_control_values(bw, code="KEY-1", **overrides):
    values = control_values(
        bw, code, control_type="manual", category="key", evaluator=None, parameters="{}"
    )
    values.update(overrides)
    return values


def new_control(bw, code="CTL-1", **overrides):
    return put(bw, "control_register", control_values(bw, code, **overrides))


def new_manual_control(bw, code="KEY-1", **overrides):
    return put(bw, "control_register", manual_control_values(bw, code, **overrides))


def attempt_values(bw, number=1, result="blocked", failing='["CC6"]', **overrides):
    values = {
        "company_id": bw.mcuk,
        "period_id": period(bw),
        "attempt_number": number,
        "result": result,
        "failing_controls": failing,
        "attempted_by": signer(bw),
        "attempted_at": NOW,
    }
    values.update(overrides)
    return values


def new_attempt(bw, number=1, result="blocked", failing='["CC6"]', **overrides):
    return put(
        bw, "period_close_attempts", attempt_values(bw, number, result, failing, **overrides)
    )


def automated_test_values(bw, control_id, **overrides):
    values = {
        "control_id": control_id,
        "period_id": period(bw),
        "close_attempt_id": None,
        "kind": "automated",
        "result": "pass",
        "measured": '{"difference_minor": 0}',
        "sample_description": None,
        "steps": None,
        "status": "recorded",
        "tested_by": signer(bw),
        "tested_at": NOW,
        "submitted_at": None,
    }
    values.update(overrides)
    return values


def manual_test_values(bw, control_id, **overrides):
    values = automated_test_values(
        bw,
        control_id,
        kind="manual",
        result="effective",
        measured=None,
        sample_description="Five postings sampled",
        steps="Re-performed the review",
        status="draft",
        tested_by=maker(bw),
    )
    values.update(overrides)
    return values


def new_manual_test(bw, control_id=None, **overrides):
    control_id = control_id or new_manual_control(bw)
    return put(bw, "control_tests", manual_test_values(bw, control_id, **overrides))


def submit_test(bw, test_id):
    update(bw, "control_tests", test_id, status="submitted", submitted_at=NOW)


def signoff_values(bw, test_id, by=None, decision="accepted", comment=None, **overrides):
    values = {
        "control_test_id": test_id,
        "decision": decision,
        "comment": comment,
        "signed_by": by or signer(bw),
        "signed_at": LATER,
    }
    values.update(overrides)
    return values


def sign_off(bw, test_id, by=None):
    put(bw, "control_signoffs", signoff_values(bw, test_id, by))
    update(bw, "control_tests", test_id, status="signed_off")


def finding_values(bw, reference="AF-1", **overrides):
    values = {
        "company_id": bw.mcuk,
        "reference": reference,
        "title": "Late reconciliation",
        "severity": "medium",
        "description": "The reconciliation was signed off late.",
        "recommendation": "Sign off within three working days.",
        "control_id": None,
        "control_test_id": None,
        "close_attempt_id": None,
        "owner_user_id": maker(bw),
        "status": "open",
        "raised_by": user(bw, "oliver.grant"),
        "raised_at": NOW,
        "closed_by": None,
        "closed_at": None,
    }
    values.update(overrides)
    return values


def new_finding(bw, reference="AF-1", **overrides):
    return put(bw, "audit_findings", finding_values(bw, reference, **overrides))


def action_values(bw, finding_id, **overrides):
    values = {
        "finding_id": finding_id,
        "description": "Agree a sign-off calendar",
        "owner_user_id": maker(bw),
        "due_date": "2026-12-15",
        "status": "open",
        "completed_by": None,
        "completed_at": None,
    }
    values.update(overrides)
    return values


def new_action(bw, finding_id, **overrides):
    return put(bw, "audit_actions", action_values(bw, finding_id, **overrides))


def complete_action(bw, action_id):
    update(bw, "audit_actions", action_id, status="done", completed_by=maker(bw), completed_at=NOW)


def to_status(bw, finding_id, status):
    update(bw, "audit_findings", finding_id, status=status)


def backup_values(bw, name="nsimbe-1.sqlite3", **overrides):
    values = {
        "file_name": name,
        "size_bytes": 4096,
        "sha256": SHA_A,
        "alembic_revision": HEAD,
        "table_counts": '{"ledger_entries": 3}',
        "ledger_fingerprint": "count=3;max_id=9;debit_minor=100",
        "created_by": user(bw, "oliver.grant"),
        "created_at": NOW,
        "verify_status": "not_verified",
        "verified_by": None,
        "verified_at": None,
        "verify_detail": None,
    }
    values.update(overrides)
    return values


def approved_journal(bw, *, source="manual", gl_date=date(2026, 11, 10)):
    """An approved (not posted) journal, ready for its ledger entries to be inserted by raw SQL."""
    journal = create_draft(bw.session, bw.preparer, gl_world.journal_input(bw, gl_date=gl_date))
    if source != "manual":  # a draft header may change its source
        update(bw, "journal_headers", journal.id, source=source)
    update(bw, "journal_headers", journal.id, status="pending_approval", submitted_at=NOW)
    update(
        bw,
        "journal_headers",
        journal.id,
        status="approved",
        approved_by_user_id=bw.approver,
        approved_at=NOW,
    )
    return journal.id


ENTRIES_SQL = """INSERT INTO ledger_entries (company_id, journal_id, journal_line_id, account_id,
    period_id, gl_date, debit_minor, credit_minor, currency_code, transaction_currency_code,
    transaction_amount_minor, project_id, cost_centre_id, counterparty_type, counterparty_code,
    reference, bank_ref, posted_at)
  SELECT h.company_id, h.id, l.id, l.account_id, h.period_id, h.gl_date,
    CASE WHEN l.side = 'Dr' THEN l.functional_amount_minor ELSE 0 END,
    CASE WHEN l.side = 'Cr' THEN l.functional_amount_minor ELSE 0 END,
    h.currency_code, l.currency_code, l.transaction_amount_minor, l.project_id, l.cost_centre_id,
    l.counterparty_type, l.counterparty_code, l.reference, l.bank_ref, :now
  FROM journal_headers h JOIN journal_lines l ON l.journal_id = h.id WHERE h.id = :journal_id"""


def journal_period(bw, journal_id):
    return scalar(bw, "SELECT period_id FROM journal_headers WHERE id = :j", j=journal_id)


def entries_of(bw, journal_id):
    return scalar(bw, "SELECT count(*) FROM ledger_entries WHERE journal_id = :j", j=journal_id)


# --- migration: counts, populated upgrade, exact downgrade ---


@pytest.fixture
def day8_database(world):
    """The world database holding Day 1-8 rows (a posted journal, a budget, a report definition),
    taken back to the 0008 schema."""
    from test_d8_schema import definition_values, new_budget

    from app.engines.ledger.service import approve, post, submit

    seed_approval_matrix(world.session)  # the approve hook needs a band; removed again below
    journal = create_draft(world.session, world.preparer, gl_world.journal_input(world))
    submit(world.session, world.preparer, journal.id)
    approve(world.session, world.approver, journal.id)
    post(world.session, world.poster, journal.id)
    world.session.execute(delete(ApprovalMatrix))  # a downgrade refuses Day 9 rows
    world.session.commit()
    put(world, "report_definitions", definition_values())
    new_budget(world)
    url = database_url(world)
    config = make_alembic_config(url)
    command.downgrade(config, DAY8_HEAD)
    assert version(url) == DAY8_HEAD
    return url, config


def test_head_is_0009_with_the_day9_table_and_trigger_counts(database_url, alembic_config):
    command.upgrade(alembic_config, DAY8_HEAD)
    tables8, triggers8 = kinds(database_url, "table"), kinds(database_url, "trigger")
    assert len(tables8) == DAY8_TABLES and len(triggers8) == DAY8_TRIGGERS
    assert not NEW_TABLES & tables8
    command.upgrade(alembic_config, "head")
    assert version(database_url) == HEAD
    tables, triggers = kinds(database_url, "table"), kinds(database_url, "trigger")
    assert tables - tables8 == NEW_TABLES and len(tables) == DAY8_TABLES + 15 == 112
    assert len(triggers) == DAY8_TRIGGERS + DAY9_TRIGGERS == 374
    assert triggers8 < triggers
    assert len(migration()._new_trigger_names()) == DAY9_TRIGGERS
    assert len(set(migration()._new_trigger_names())) == DAY9_TRIGGERS
    assert not NOT_BUILT & tables  # decision D13: not built
    command.check(alembic_config)  # the models and the migrated schema agree


def test_the_day9_triggers_by_table(database_url, alembic_config):
    command.upgrade(alembic_config, "head")
    by_table: dict[str, int] = {}
    snap = snapshot(database_url)
    for name in migration()._new_trigger_names():
        kind, table, _sql = snap[name]
        assert kind == "trigger"
        by_table[table] = by_table.get(table, 0) + 1
    assert by_table == DAY9_TRIGGERS_BY_TABLE
    assert sum(by_table.values()) == DAY9_TRIGGERS
    # decision D7: no trigger guards financial_periods status transitions
    assert "financial_periods" not in by_table
    assert not [n for n, (k, t, _s) in snap.items() if k == "trigger" and t == "financial_periods"]


def test_alembic_has_one_head_and_it_is_0009():
    from alembic.script import ScriptDirectory

    heads = ScriptDirectory.from_config(make_alembic_config("sqlite://")).get_heads()
    assert heads == [HEAD]
    assert migration().down_revision == DAY8_HEAD and migration().revision == HEAD


def test_a_populated_day8_database_upgrades_keeping_every_row_index_and_trigger(day8_database):
    url, config = day8_database
    before = snapshot(url)
    day8_tables = {name for name, (kind, *_rest) in before.items() if kind == "table"}
    rows_before = {t: table_rows(url, t) for t in day8_tables}
    columns_before = {t: table_columns(url, t) for t in day8_tables}
    for table in ("journal_headers", "ledger_entries", "audit_logs", "report_definitions"):
        assert rows_before[table], table
    assert rows_before["budgets"]
    assert not NEW_TABLES & day8_tables

    command.upgrade(config, "head")
    after = snapshot(url)

    assert version(url) == HEAD
    assert NEW_TABLES <= {name for name, (kind, *_r) in after.items() if kind == "table"}
    for table in sorted(day8_tables):
        assert table_rows(url, table, columns_before[table]) == rows_before[table], table
        assert table_columns(url, table) == columns_before[table], table
    # every Day 1-8 table, index and trigger is byte for byte what it was
    for name, entry in before.items():
        assert after[name] == entry, name
    assert set(after) - set(before) >= NEW_TABLES
    for table in NEW_TABLES:
        assert table_rows(url, table) == [], table
    connection = sqlite3.connect(db_path(url))
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()
    command.check(config)


def test_the_downgrade_restores_the_0008_schema_and_rows_exactly_and_can_go_up_again(
    day8_database,
):
    url, config = day8_database
    schema_before = snapshot(url)
    rows_before = {
        t: table_rows(url, t) for t, (kind, *_r) in schema_before.items() if kind == "table"
    }
    command.upgrade(config, "head")
    command.downgrade(config, DAY8_HEAD)

    assert version(url) == DAY8_HEAD
    assert snapshot(url) == schema_before  # tables, indexes and triggers, statement by statement
    for table, rows in rows_before.items():
        assert table_rows(url, table) == rows, table
    connection = sqlite3.connect(db_path(url))
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()
    command.upgrade(config, "head")
    assert version(url) == HEAD
    command.check(config)


def test_the_empty_database_round_trips_exactly(database_url, alembic_config):
    command.upgrade(alembic_config, DAY8_HEAD)
    schema_0008 = snapshot(database_url)
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)
    assert NEW_TABLES <= set(snapshot(database_url))
    command.downgrade(alembic_config, DAY8_HEAD)
    assert snapshot(database_url) == schema_0008
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")


def test_the_trigger_set_grows_by_exactly_the_day9_triggers(database_url, alembic_config):
    command.upgrade(alembic_config, DAY8_HEAD)
    day8 = kinds(database_url, "trigger")
    command.upgrade(alembic_config, "head")
    head = kinds(database_url, "trigger")
    assert day8 < head and head - day8 == set(migration()._new_trigger_names())


def test_only_audit_logs_and_ledger_entries_gain_triggers_among_the_old_tables(
    database_url, alembic_config
):
    command.upgrade(alembic_config, DAY8_HEAD)
    before = snapshot(database_url)
    command.upgrade(alembic_config, "head")
    after = snapshot(database_url)
    for table in ("journal_headers", "journal_lines", "ledger_entries", "chart_of_accounts"):
        assert after[table] == before[table], table  # no ledger table is rebuilt
    assert after["audit_logs"] == before["audit_logs"]
    added = set(after) - set(before)
    old_tables = {n for n, (k, *_r) in before.items() if k == "table"}
    on_old = {n for n in added if after[n][0] == "trigger" and after[n][1] in old_tables}
    assert {after[n][1] for n in on_old} == {"audit_logs", "ledger_entries"}
    assert len(on_old) == 3
    # no balance is stored and every money column is an integer *_minor column
    for table in NEW_TABLES:
        for column in Base.metadata.tables[table].columns:
            assert not any(word in column.name for word in ("balance", "closing", "opening"))
            if "minor" in column.name:
                assert column.name.endswith("_minor") and column.type.python_type is int, column


def test_the_models_cover_exactly_the_new_tables_and_columns(world):
    from app.models import assurance, backup, close, controls

    declared = {
        cls.__tablename__
        for module in (controls, close, assurance, backup)
        for cls in vars(module).values()
        if isinstance(cls, type) and issubclass(cls, Base) and cls is not Base
    }
    assert declared == NEW_TABLES
    assert not NOT_BUILT & set(Base.metadata.tables)
    assert set(EXPECTED_COLUMNS) == NEW_TABLES
    for table, columns in EXPECTED_COLUMNS.items():
        real = [row[1] for row in run(world, f"PRAGMA table_info({table})").all()]
        assert real == columns.split(), table
        assert [c.name for c in Base.metadata.tables[table].columns] == real, table


def test_the_four_model_modules_group_the_tables_as_planned():
    from app.models import assurance, backup, close, controls

    def tables(module):
        return {
            cls.__tablename__
            for cls in vars(module).values()
            if isinstance(cls, type) and issubclass(cls, Base) and cls is not Base
        }

    assert tables(controls) == {
        "control_register",
        "control_tests",
        "control_signoffs",
        "control_evidence",
        "attachments",
    }
    assert tables(close) == {
        "period_close_attempts",
        "period_close_signoffs",
        "approval_matrix",
        "sod_rules",
    }
    assert tables(assurance) == {
        "audit_findings",
        "audit_actions",
        "audit_evidence",
        "compliance_obligations",
        "compliance_calendar",
    }
    assert tables(backup) == {"backup_history"}
    import app.models as models

    for name in (
        "Attachment ControlRegister ControlTest ControlSignoff ControlEvidence "
        "PeriodCloseAttempt PeriodCloseSignoff ApprovalMatrix SodRule AuditFinding AuditAction "
        "AuditEvidence ComplianceObligation ComplianceCalendar BackupHistory"
    ).split():
        assert name in models.__all__ and hasattr(models, name), name


def _downgrade_refused(url, config, fragment):
    before = snapshot(url)
    with pytest.raises(RuntimeError) as raised:
        command.downgrade(config, DAY8_HEAD)
    assert "Cannot downgrade 0009_day9_audit_controls_close" in str(raised.value)
    assert fragment in str(raised.value)
    assert version(url) == HEAD and snapshot(url) == before


def _seed_config(bw):
    """Seed-owned Day 9 configuration in every config table: the world's own rows where it has
    them, otherwise rows added here (every table ends non-empty; one open calendar row)."""
    if not count(bw, "approval_matrix"):
        seed_approval_matrix(bw.session)
    new_control(bw, "CFG-1")
    put(
        bw,
        "sod_rules",
        {
            "code": "SOD-CFG",
            "name": "Rule",
            "permission_a": "a.one",
            "permission_b": "b.two",
            "risk": "Two duties in one hand.",
            "mitigation_document_check": None,
            "created_at": NOW,
        },
    )
    obligation = put(bw, "compliance_obligations", obligation_values(bw, "CFG-OBL"))
    put(bw, "compliance_calendar", calendar_values(bw, obligation, "CFG-OPEN"))
    for table in CONFIG_TABLES:
        assert count(bw, table), table
    assert scalar(bw, "SELECT count(*) FROM compliance_calendar WHERE status = 'open'")


CONFIG_TABLES = (
    "control_register",
    "approval_matrix",
    "sod_rules",
    "compliance_obligations",
    "compliance_calendar",
)


def test_downgrade_drops_seeded_configuration_and_is_exact(world, tmp_path):
    _seed_config(world)
    create_draft(world.session, world.preparer, gl_world.journal_input(world))
    run(
        world,
        "INSERT INTO audit_logs (occurred_at, action, entity_type) VALUES (:n, 'x', 'y')",
        n=NOW,
    )
    world.session.commit()
    url = database_url(world)
    config = make_alembic_config(url)
    old_tables = {
        name
        for name, (kind, *_r) in snapshot(url).items()
        if kind == "table" and name not in NEW_TABLES
    }
    rows_before = {t: table_rows(url, t) for t in old_tables}
    columns_before = {t: table_columns(url, t) for t in old_tables}
    assert rows_before["journal_headers"] and rows_before["audit_logs"]
    fresh_url = f"sqlite:///{(tmp_path / 'fresh0008.sqlite3').as_posix()}"
    fresh_config = make_alembic_config(fresh_url)
    command.upgrade(fresh_config, DAY8_HEAD)

    command.downgrade(config, DAY8_HEAD)

    assert version(url) == DAY8_HEAD
    after = snapshot(url)
    assert not NEW_TABLES & set(after)
    assert after == snapshot(fresh_url)  # tables, indexes and triggers, statement by statement
    for table in sorted(old_tables):
        assert table_columns(url, table) == columns_before[table], table
        assert table_rows(url, table, columns_before[table]) == rows_before[table], table
    connection = sqlite3.connect(db_path(url))
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()
    command.upgrade(config, "head")  # and it can go up again, with empty Day 9 tables
    assert version(url) == HEAD
    for table in NEW_TABLES:
        assert table_rows(url, table) == [], table


def _row_attachments(bw):
    put(bw, "attachments", attachment_values(bw))


def _row_period_close_attempts(bw):
    new_attempt(bw, 1)


def _row_control_tests(bw):
    new_manual_test(bw)


def _row_control_signoffs(bw):
    test = new_manual_test(bw)
    submit_test(bw, test)
    sign_off(bw, test)


def _row_control_evidence(bw):
    put(bw, "control_evidence", evidence_values(bw, new_manual_test(bw)))


def _row_period_close_signoffs(bw):
    passed = new_attempt(bw, 1, "passed", "[]")
    put(bw, "period_close_signoffs", signoff_row(bw, close_attempt_id=passed))


def _row_audit_findings(bw):
    new_finding(bw)


def _row_audit_actions(bw):
    new_action(bw, new_finding(bw))


def _row_audit_evidence(bw):
    finding = new_finding(bw)
    file_id = put(bw, "attachments", attachment_values(bw))
    put(bw, "audit_evidence", evidence_row(bw, finding, file_id))


def _row_backup_history(bw):
    put(bw, "backup_history", backup_values(bw))


def _row_completed_calendar(bw):
    obligation = put(bw, "compliance_obligations", obligation_values(bw))
    row = put(bw, "compliance_calendar", calendar_values(bw, obligation))
    update(bw, "compliance_calendar", row, **completed(bw))


ACTIVITY_ROWS = {
    "attachments": _row_attachments,
    "period_close_attempts": _row_period_close_attempts,
    "control_tests": _row_control_tests,
    "control_signoffs": _row_control_signoffs,
    "control_evidence": _row_control_evidence,
    "period_close_signoffs": _row_period_close_signoffs,
    "audit_findings": _row_audit_findings,
    "audit_actions": _row_audit_actions,
    "audit_evidence": _row_audit_evidence,
    "backup_history": _row_backup_history,
    "compliance_calendar": _row_completed_calendar,
}


@pytest.mark.parametrize("table", sorted(ACTIVITY_ROWS))
def test_downgrade_refuses_for_each_activity_table_and_changes_nothing(world, table):
    _seed_config(world)  # configuration alongside the activity row never blocks or is dropped
    ACTIVITY_ROWS[table](world)
    url = database_url(world)
    config = make_alembic_config(url)
    rows_before = {t: table_rows(url, t) for t in NEW_TABLES}
    _downgrade_refused(url, config, f"{table}: ")
    assert {t: table_rows(url, t) for t in NEW_TABLES} == rows_before
    for config_table in CONFIG_TABLES:
        assert rows_before[config_table], config_table


def test_downgrade_refuses_with_the_documented_message_format(world):
    _row_attachments(world)
    url = database_url(world)
    with pytest.raises(RuntimeError) as raised:
        command.downgrade(make_alembic_config(url), DAY8_HEAD)
    message = str(raised.value)
    assert "holds Day 9 data (attachments: 1)" in message
    assert message.endswith("Restore a Day 8 backup instead.")


def test_downgrade_refuses_listing_every_activity_table_that_holds_rows(world):
    _seed_config(world)
    test = new_manual_test(world)
    put(world, "control_evidence", evidence_values(world, test))
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "control_tests: 1, control_evidence: 1")


def test_downgrade_counts_only_completed_calendar_rows(world):
    obligation = put(world, "compliance_obligations", obligation_values(world))
    for label in ("2026-Q1", "2026-Q2"):
        put(world, "compliance_calendar", calendar_values(world, obligation, label))
    done = put(world, "compliance_calendar", calendar_values(world, obligation, "2026-Q3"))
    update(world, "compliance_calendar", done, **completed(world))
    url = database_url(world)
    _downgrade_refused(url, make_alembic_config(url), "compliance_calendar: 1")


def test_downgrade_works_when_only_audit_logs_hold_rows(world):
    run(
        world,
        "INSERT INTO audit_logs (occurred_at, action, entity_type) VALUES (:n, 'x', 'y')",
        n=NOW,
    )
    url = database_url(world)
    config = make_alembic_config(url)
    command.downgrade(config, DAY8_HEAD)  # audit_logs is a Day 1 table, not a Day 9 one
    assert version(url) == DAY8_HEAD
    assert table_rows(url, "audit_logs")


# --- permission constants ---


def test_the_day9_permission_constants_are_the_planned_sixteen():
    expected = {
        "AUDIT_READ": "audit.read",
        "AUDIT_EXPORT": "audit.export",
        "CONTROLS_READ": "controls.read",
        "CONTROLS_TEST": "controls.test",
        "CONTROLS_SIGNOFF": "controls.signoff",
        "PERIODS_CLOSE": "periods.close",
        "PERIODS_REOPEN": "periods.reopen",
        "FINDINGS_READ": "findings.read",
        "FINDINGS_RAISE": "findings.raise",
        "FINDINGS_CLOSE": "findings.close",
        "FINDINGS_RESPOND": "findings.respond",
        "COMPLIANCE_READ": "compliance.read",
        "COMPLIANCE_COMPLETE": "compliance.complete",
        "ACCESS_READ": "access.read",
        "BACKUPS_READ": "backups.read",
        "BACKUPS_MANAGE": "backups.manage",
    }
    assert len(expected) == 16
    for constant, code in expected.items():
        assert getattr(codes, constant) == code
    assert len(set(expected.values())) == 16
    # a constant only: nothing here is granted (the grants are seed data)
    source = (Path(__file__).resolve().parents[1] / "app" / "permissions" / "codes.py").read_text(
        encoding="utf-8"
    )
    day9 = source[source.index("# Day 9:") : source.index("# A balance sheet reconciliation")]
    assert all(
        re.fullmatch(r"[A-Z_]+ = \"[a-z_.]+\"", line) for line in day9.splitlines()[2:] if line
    )


# --- the ledger closed-period trigger (plan D7) ---


def test_a_ledger_insert_into_an_open_period_is_accepted(world):
    journal_id = approved_journal(world)
    assert (
        scalar(
            world,
            "SELECT status FROM financial_periods WHERE id = :p",
            p=journal_period(world, journal_id),
        )
        == "open"
    )
    with world.session.begin_nested():
        run(world, ENTRIES_SQL, now=NOW, journal_id=journal_id)
    assert entries_of(world, journal_id) == 2


def test_a_ledger_insert_into_a_closed_period_is_refused(world):
    journal_id = approved_journal(world)
    set_period(world, journal_period(world, journal_id), "closed")
    refuse(world, ENTRIES_SQL, "period is not open", now=NOW, journal_id=journal_id)
    assert entries_of(world, journal_id) == 0


def test_a_ledger_insert_into_a_future_period_is_refused(world):
    journal_id = approved_journal(world)
    set_period(world, journal_period(world, journal_id), "future")
    refuse(world, ENTRIES_SQL, "period is not open", now=NOW, journal_id=journal_id)
    assert entries_of(world, journal_id) == 0


def test_an_opening_balance_journal_may_post_into_a_closed_period(world):
    journal_id = approved_journal(world, source="opening_balance")
    set_period(world, journal_period(world, journal_id), "closed")
    with world.session.begin_nested():
        run(world, ENTRIES_SQL, now=NOW, journal_id=journal_id)
    assert entries_of(world, journal_id) == 2


def test_the_waiver_is_for_the_opening_balance_source_only(world):
    manual = approved_journal(world)
    set_period(world, journal_period(world, manual), "closed")
    refuse(world, ENTRIES_SQL, "period is not open", now=NOW, journal_id=manual)
    reopened = journal_period(world, manual)
    set_period(world, reopened, "open")
    with world.session.begin_nested():
        run(world, ENTRIES_SQL, now=NOW, journal_id=manual)
    assert entries_of(world, manual) == 2
    # closing the period afterwards does not touch posted entries (they are immutable, not frozen
    # by this trigger), and the period status can still be changed directly: no transition trigger
    set_period(world, reopened, "closed")
    set_period(world, reopened, "open")


def test_the_closed_period_trigger_has_the_documented_name_and_message(world):
    sql = scalar(
        world, "SELECT sql FROM sqlite_master WHERE name = 'trg_ledger_entries_period_open'"
    )
    assert "BEFORE INSERT ON ledger_entries" in sql and "period is not open" in sql
    assert "opening_balance" in sql


# --- audit_logs and the other insert-only tables ---


def _audit_row(bw):
    return run(
        bw,
        "INSERT INTO audit_logs (occurred_at, actor_user_id, company_id, action, entity_type, "
        "entity_id, detail_json) VALUES (:n, :u, :c, 'test.action', 'thing', '1', '{}')",
        n=NOW,
        u=maker(bw),
        c=bw.mcuk,
    ).lastrowid


def test_audit_logs_accept_an_insert_but_refuse_update_and_delete(world):
    with world.session.begin_nested():
        row = _audit_row(world)
    assert scalar(world, "SELECT action FROM audit_logs WHERE id = :i", i=row) == "test.action"
    no_update(world, "audit_logs", row, "audit log rows are insert-only", action="changed")
    no_update(world, "audit_logs", row, "insert-only", entity_id="2")
    no_delete(world, "audit_logs", row, "audit log rows are insert-only")
    refuse(world, "DELETE FROM audit_logs", "insert-only")
    assert scalar(world, "SELECT action FROM audit_logs WHERE id = :i", i=row) == "test.action"


def test_the_engine_audit_helpers_still_insert_into_audit_logs(world):
    before = count(world, "audit_logs")
    journal = create_draft(world.session, world.preparer, gl_world.journal_input(world))
    world.session.flush()
    assert journal.id and count(world, "audit_logs") > before


def test_attachments_are_insert_only(world):
    row = put(world, "attachments", attachment_values(world))
    no_update(world, "attachments", row, "attachments are insert-only", filename="other.pdf")
    no_delete(world, "attachments", row, "attachments are insert-only")
    assert count(world, "attachments") == 1


def test_attachment_checks(world):
    for overrides, fragment in (
        ({"filename": "  "}, "ck_attachments_filename_not_blank"),
        ({"content_type": ""}, "ck_attachments_content_type_not_blank"),
        ({"storage_key": " "}, "ck_attachments_storage_key_not_blank"),
        ({"size_bytes": 0}, "ck_attachments_size_range"),
        ({"size_bytes": 2 * 1024 * 1024 + 1}, "ck_attachments_size_range"),
        ({"sha256": "a" * 63}, "ck_attachments_sha256_hex"),
        ({"sha256": "A" * 64}, "ck_attachments_sha256_hex"),
        ({"sha256": "g" * 64}, "ck_attachments_sha256_hex"),
    ):
        no(world, "attachments", fragment, attachment_values(world, **overrides))
    put(world, "attachments", attachment_values(world, size_bytes=2 * 1024 * 1024))
    # the same content may be stored again (content-addressed, no UNIQUE on the hash)
    put(world, "attachments", attachment_values(world, filename="copy.pdf"))


# --- control register ---


def test_control_register_rules(world):
    new_control(world)
    new_manual_control(world)
    no(world, "control_register", "UNIQUE", control_values(world, "CTL-1"))
    # the same code in another company is fine
    put(
        world,
        "control_register",
        control_values(world, "CTL-1", company_id=world.company_ids["MIEG"]),
    )
    for overrides, fragment in (
        ({"control_type": "robotic"}, "ck_control_register_control_type_values"),
        ({"category": "other"}, "ck_control_register_category_values"),
        ({"name": " "}, "ck_control_register_name_not_blank"),
        ({"pass_condition": ""}, "ck_control_register_pass_condition_not_blank"),
        ({"owner_role_code": " "}, "ck_control_register_owner_role_code_not_blank"),
        ({"frequency": ""}, "ck_control_register_frequency_not_blank"),
        ({"risk": " "}, "ck_control_register_risk_not_blank"),
        ({"evaluator": None}, "ck_control_register_automated_iff_evaluator"),
        ({"evaluator": " "}, "ck_control_register_evaluator_not_blank"),
        ({"parameters": "not json"}, "ck_control_register_parameters_json"),
        ({"parameters": "[1]"}, "ck_control_register_parameters_json"),
        ({"due_working_day": 0}, "ck_control_register_due_working_day_range"),
        ({"due_working_day": 32}, "ck_control_register_due_working_day_range"),
    ):
        no(world, "control_register", fragment, control_values(world, "CTL-X", **overrides))
    # a manual control carries no evaluator, an automated one must
    no(
        world,
        "control_register",
        "ck_control_register_automated_iff_evaluator",
        manual_control_values(world, "KEY-X", evaluator="suspense_zero"),
    )
    put(world, "control_register", control_values(world, "CTL-Y", due_working_day=None))


# --- period close attempts and sign-offs ---


def test_close_attempts_accept_gapless_numbers_and_are_insert_only(world):
    no(world, "period_close_attempts", "without gaps", attempt_values(world, number=2))
    first = new_attempt(world, 1)
    no(world, "period_close_attempts", "without gaps", attempt_values(world, number=1))
    new_attempt(world, 2, "passed", "[]")
    no(world, "period_close_attempts", "without gaps", attempt_values(world, number=4))
    # another period numbers from 1 again
    other = period(world, number=2)
    put(world, "period_close_attempts", attempt_values(world, 1, period_id=other))
    no_update(
        world, "period_close_attempts", first, "close attempts are insert-only", result="passed"
    )
    no_delete(world, "period_close_attempts", first, "close attempts are insert-only")
    assert count(world, "period_close_attempts") == 3


def test_close_attempt_checks(world):
    for overrides, fragment in (
        ({"result": "ok"}, "ck_period_close_attempts_result_values"),
        ({"attempt_number": 0}, "gaps"),
        ({"failing_controls": "not json"}, "ck_period_close_attempts_failing_controls_json"),
        ({"failing_controls": '{"a": 1}'}, "ck_period_close_attempts_failing_controls_json"),
        ({"result": "passed"}, "ck_period_close_attempts_result_matches_failing"),
        ({"failing_controls": "[]"}, "ck_period_close_attempts_result_matches_failing"),
    ):
        no(world, "period_close_attempts", fragment, attempt_values(world, **overrides))
    new_attempt(world, 1, "passed", "[]")
    # the period must belong to the attempt's company
    no(
        world,
        "period_close_attempts",
        "must belong to the attempt company",
        attempt_values(world, 2, company_id=world.company_ids["MIEG"]),
    )


def signoff_row(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "period_id": period(bw),
        "action": "closed",
        "close_attempt_id": None,
        "reason": None,
        "by_user_id": signer(bw),
        "at": NOW,
    }
    values.update(overrides)
    return values


def test_close_signoffs_need_a_passed_attempt_of_the_period_and_company(world):
    blocked = new_attempt(world, 1)
    no(
        world,
        "period_close_signoffs",
        "ck_period_close_signoffs_closed_has_attempt",
        signoff_row(world),
    )
    no(
        world,
        "period_close_signoffs",
        "passed close attempt",
        signoff_row(world, close_attempt_id=blocked),
    )
    passed = new_attempt(world, 2, "passed", "[]")
    other_period = period(world, number=2)
    no(
        world,
        "period_close_signoffs",
        "passed close attempt",
        signoff_row(world, period_id=other_period, close_attempt_id=passed),
    )
    no(
        world,
        "period_close_signoffs",
        "passed close attempt",
        signoff_row(world, company_id=world.company_ids["MIEG"], close_attempt_id=passed),
    )
    row = put(world, "period_close_signoffs", signoff_row(world, close_attempt_id=passed))
    no_update(world, "period_close_signoffs", row, "sign-offs are insert-only", reason="x")
    no_delete(world, "period_close_signoffs", row, "sign-offs are insert-only")


def test_a_reopening_needs_a_reason_and_a_user_other_than_the_closer(world):
    passed = new_attempt(world, 1, "passed", "[]")
    put(world, "period_close_signoffs", signoff_row(world, close_attempt_id=passed))
    for reason in (None, "", "   "):
        no(
            world,
            "period_close_signoffs",
            "ck_period_close_signoffs_reopened_has_reason",
            signoff_row(world, action="reopened", reason=reason, by_user_id=third(world)),
        )
    no(
        world,
        "period_close_signoffs",
        "cannot be reopened by the user who closed it",
        signoff_row(world, action="reopened", reason="Late invoice", by_user_id=signer(world)),
    )
    put(
        world,
        "period_close_signoffs",
        signoff_row(world, action="reopened", reason="Late invoice", by_user_id=third(world)),
    )
    # closed again by the same user, then reopened by the first reopener: the last closer rules
    again = new_attempt(world, 2, "passed", "[]")
    put(
        world,
        "period_close_signoffs",
        signoff_row(world, close_attempt_id=again, by_user_id=third(world), at=LATER),
    )
    no(
        world,
        "period_close_signoffs",
        "cannot be reopened by the user who closed it",
        signoff_row(world, action="reopened", reason="Again", by_user_id=third(world)),
    )
    put(
        world,
        "period_close_signoffs",
        signoff_row(world, action="reopened", reason="Again", by_user_id=signer(world)),
    )


# --- control tests: automated rows ---


def test_an_automated_control_test_is_insert_only_and_carries_measured_json(world):
    control = new_control(world)
    attempt = new_attempt(world)
    row = put(
        world, "control_tests", automated_test_values(world, control, close_attempt_id=attempt)
    )
    no_update(
        world, "control_tests", row, "automated control test results are insert-only", result="fail"
    )
    no_delete(world, "control_tests", row, "automated control test results are insert-only")
    for overrides, fragment in (
        ({"result": "effective"}, "ck_control_tests_kind_matches_result"),
        ({"status": "draft"}, "ck_control_tests_kind_matches_status"),
        ({"measured": None}, "ck_control_tests_automated_has_measured"),
        ({"measured": "nope"}, "ck_control_tests_measured_json"),
        ({"kind": "other"}, "must match its control"),
        ({"result": "maybe"}, "ck_control_tests_result_values"),
        ({"status": "pending"}, "ck_control_tests_status_values"),
    ):
        no(world, "control_tests", fragment, automated_test_values(world, control, **overrides))
    assert count(world, "control_tests") == 1


def test_control_test_references_and_kind(world):
    control = new_control(world)
    manual = new_manual_control(world)
    attempt = new_attempt(world)
    # a manual test cannot sit on an automated control and vice versa
    no(world, "control_tests", "must match its control", manual_test_values(world, control))
    no(world, "control_tests", "must match its control", automated_test_values(world, manual))
    # the period must belong to the control's company
    other = period(world, "MIEG")
    no(
        world,
        "control_tests",
        "must match its control",
        automated_test_values(world, control, period_id=other),
    )
    # the close attempt must be for the same period
    wrong = new_attempt(world, 1, period_id=period(world, number=2))
    no(
        world,
        "control_tests",
        "must match its control",
        automated_test_values(world, control, close_attempt_id=wrong),
    )
    put(world, "control_tests", automated_test_values(world, control, close_attempt_id=attempt))
    # a manual test has no close attempt
    no(
        world,
        "control_tests",
        "ck_control_tests_manual_has_no_attempt",
        manual_test_values(world, manual, close_attempt_id=attempt),
    )


# --- control tests: the manual workflow ---


def test_a_manual_test_is_inserted_as_a_draft_only(world):
    control = new_manual_control(world)
    for status in ("submitted", "signed_off", "returned"):
        no(
            world,
            "control_tests",
            "can only be inserted as a draft",
            manual_test_values(world, control, status=status, submitted_at=NOW),
        )
    no(
        world,
        "control_tests",
        "ck_control_tests_kind_matches_result",
        manual_test_values(world, control, result="pass"),
    )
    row = put(world, "control_tests", manual_test_values(world, control, result="deficient"))
    assert scalar(world, "SELECT status FROM control_tests WHERE id = :i", i=row) == "draft"


def test_manual_status_steps_and_the_signoff_flow(world):
    test = new_manual_test(world)
    no_update(world, "control_tests", test, "illegal control test status step", status="signed_off")
    no_update(world, "control_tests", test, "illegal control test status step", status="returned")
    # submitted needs the time, the sample and the steps
    no_update(
        world, "control_tests", test, "ck_control_tests_submitted_has_time", status="submitted"
    )
    no_update(
        world,
        "control_tests",
        test,
        "ck_control_tests_submitted_has_sample_and_steps",
        status="submitted",
        submitted_at=NOW,
        steps=" ",
    )
    submit_test(world, test)
    no_update(world, "control_tests", test, "illegal control test status step", status="draft")
    # signed_off / returned need a matching sign-off row first
    no_update(world, "control_tests", test, "accepting sign-off row", status="signed_off")
    no_update(world, "control_tests", test, "returning sign-off row", status="returned")
    # the tester cannot sign off their own test
    no(
        world,
        "control_signoffs",
        "must differ from the tester",
        signoff_values(world, test, by=maker(world)),
    )
    put(world, "control_signoffs", signoff_values(world, test, by=signer(world)))
    no_update(world, "control_tests", test, "returning sign-off row", status="returned")
    update(world, "control_tests", test, status="signed_off")
    # a signed-off test is frozen
    no_update(
        world,
        "control_tests",
        test,
        "signed-off control test cannot be changed",
        result="deficient",
    )
    no_update(
        world, "control_tests", test, "signed-off control test cannot be changed", status="returned"
    )
    no_delete(world, "control_tests", test, "only a draft manual control test can be deleted")
    no(
        world,
        "control_signoffs",
        "only a submitted manual control test",
        signoff_values(world, test),
    )


def test_a_returned_test_can_be_resubmitted_and_then_signed_off(world):
    test = new_manual_test(world)
    submit_test(world, test)
    no(
        world,
        "control_signoffs",
        "ck_control_signoffs_returned_has_comment",
        signoff_values(world, test, decision="returned"),
    )
    no(
        world,
        "control_signoffs",
        "ck_control_signoffs_returned_has_comment",
        signoff_values(world, test, decision="returned", comment="  "),
    )
    put(
        world,
        "control_signoffs",
        signoff_values(world, test, decision="returned", comment="Sample too small"),
    )
    no_update(world, "control_tests", test, "accepting sign-off row", status="signed_off")
    update(world, "control_tests", test, status="returned")
    # a returned test can be corrected and submitted again, but not signed off directly
    update(world, "control_tests", test, sample_description="Ten postings sampled")
    no_update(world, "control_tests", test, "illegal control test status step", status="signed_off")
    update(world, "control_tests", test, status="submitted", submitted_at=LATER)
    # the old returning row does not allow a sign-off, only a new accepting one does
    no_update(world, "control_tests", test, "accepting sign-off row", status="signed_off")
    put(world, "control_signoffs", signoff_values(world, test, by=third(world)))
    update(world, "control_tests", test, status="signed_off")
    assert (
        scalar(world, "SELECT count(*) FROM control_signoffs WHERE control_test_id = :t", t=test)
        == 2
    )


def test_manual_test_identity_and_submitted_content_are_frozen(world):
    control = new_manual_control(world)
    other_control = new_manual_control(world, "KEY-2")
    test = new_manual_test(world, control)
    for column, value in (
        ("control_id", other_control),
        ("period_id", period(world, number=2)),
        ("tested_by", signer(world)),
        ("tested_at", LATER),
        ("kind", "automated"),
    ):
        no_update(world, "control_tests", test, "cannot change", **{column: value})
    update(world, "control_tests", test, result="deficient", steps="Re-performed twice")
    submit_test(world, test)
    for column, value in (
        ("result", "effective"),
        ("sample_description", "Other"),
        ("steps", "Other"),
        ("measured", "{}"),
    ):
        no_update(
            world, "control_tests", test, "submitted control test cannot change", **{column: value}
        )


def test_only_a_draft_manual_test_is_deleted(world):
    test = new_manual_test(world)
    submit_test(world, test)
    no_delete(world, "control_tests", test, "only a draft manual control test can be deleted")
    draft = new_manual_test(world, new_manual_control(world, "KEY-2"))
    with world.session.begin_nested():
        run(world, "DELETE FROM control_tests WHERE id = :i", i=draft)
    assert scalar(world, "SELECT count(*) FROM control_tests WHERE id = :i", i=draft) == 0


def test_signoffs_only_on_a_submitted_manual_test_and_are_insert_only(world):
    draft = new_manual_test(world)
    no(
        world,
        "control_signoffs",
        "only a submitted manual control test",
        signoff_values(world, draft),
    )
    automated = put(world, "control_tests", automated_test_values(world, new_control(world)))
    no(
        world,
        "control_signoffs",
        "only a submitted manual control test",
        signoff_values(world, automated, by=third(world)),
    )
    submit_test(world, draft)
    row = put(world, "control_signoffs", signoff_values(world, draft))
    no_update(world, "control_signoffs", row, "control sign-offs are insert-only", comment="x")
    no_delete(world, "control_signoffs", row, "control sign-offs are insert-only")
    no(
        world,
        "control_signoffs",
        "ck_control_signoffs_decision_values",
        signoff_values(world, draft, decision="maybe"),
    )


# --- control evidence ---


def evidence_values(bw, test_id, **overrides):
    values = {
        "control_test_id": test_id,
        "attachment_id": None,
        "description": "Screenshot of the review",
        "added_by": maker(bw),
        "added_at": NOW,
    }
    values.update(overrides)
    return values


def test_evidence_is_added_only_while_the_manual_test_is_open(world):
    test = new_manual_test(world)
    file_id = put(world, "attachments", attachment_values(world))
    first = put(world, "control_evidence", evidence_values(world, test, attachment_id=file_id))
    note = put(world, "control_evidence", evidence_values(world, test))
    no(
        world,
        "control_evidence",
        "ck_control_evidence_description_not_blank",
        evidence_values(world, test, description=" "),
    )
    no_update(world, "control_evidence", first, "control evidence is insert-only", description="x")
    with world.session.begin_nested():
        run(world, "DELETE FROM control_evidence WHERE id = :i", i=note)
    submit_test(world, test)
    no(world, "control_evidence", "draft or returned", evidence_values(world, test))
    no_delete(
        world, "control_evidence", first, "only while its control test is a draft or returned"
    )
    sign_off(world, test)
    no(world, "control_evidence", "draft or returned", evidence_values(world, test))
    no_delete(
        world, "control_evidence", first, "only while its control test is a draft or returned"
    )
    assert count(world, "control_evidence") == 1


def test_evidence_is_for_manual_tests_and_company_attachments_only(world):
    automated = put(world, "control_tests", automated_test_values(world, new_control(world)))
    no(world, "control_evidence", "draft or returned", evidence_values(world, automated))
    test = new_manual_test(world)
    foreign = put(
        world, "attachments", attachment_values(world, company_id=world.company_ids["MIEG"])
    )
    no(
        world,
        "control_evidence",
        "must belong to the control company",
        evidence_values(world, test, attachment_id=foreign),
    )


# --- approval matrix ---


def band(bw, low, high, doc="manual_journal", company=None, roles='["FC"]', **overrides):
    values = {
        "company_id": company or bw.mcuk,
        "document_type": doc,
        "min_amount_minor": low,
        "max_amount_minor": high,
        "approver_roles": roles,
        "note": "synthetic test band",
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def test_approval_bands_of_one_type_do_not_overlap(world):
    first = put(world, "approval_matrix", band(world, 0, 100))
    for low, high in ((50, 150), (100, 200), (0, 100), (0, None), (0, 10)):
        no(world, "approval_matrix", "must not overlap", band(world, low, high))
    adjacent = put(world, "approval_matrix", band(world, 101, 500))
    no(world, "approval_matrix", "must not overlap", band(world, 500, 900))
    put(world, "approval_matrix", band(world, 501, None, roles='["FD", "GROUP_FD"]'))
    no(world, "approval_matrix", "must not overlap", band(world, 9_000, 9_500))
    no(world, "approval_matrix", "must not overlap", band(world, 10_000_000, None))
    # another document type, another company: independent
    put(world, "approval_matrix", band(world, 0, 100, doc="ap_invoice"))
    put(world, "approval_matrix", band(world, 0, 100, company=world.company_ids["MIEG"]))
    # an UPDATE that would overlap is refused; one that does not (or only overlaps itself) is fine
    no_update(
        world,
        "approval_matrix",
        adjacent,
        "must not overlap",
        max_amount_minor=700,
        min_amount_minor=90,
    )
    no_update(world, "approval_matrix", first, "must not overlap", max_amount_minor=101)
    update(world, "approval_matrix", adjacent, max_amount_minor=450)
    update(world, "approval_matrix", first, note="relabelled")


def test_approval_matrix_checks(world):
    put(world, "approval_matrix", band(world, 0, 100))
    no(world, "approval_matrix", "must not overlap", band(world, 0, 100))
    for overrides, fragment in (
        ({"min_amount_minor": -1}, "ck_approval_matrix_min_amount_non_negative"),
        ({"document_type": " "}, "ck_approval_matrix_document_type_not_blank"),
        ({"approver_roles": "[]"}, "ck_approval_matrix_approver_roles_json"),
        ({"approver_roles": "FC"}, "ck_approval_matrix_approver_roles_json"),
        ({"approver_roles": '{"a": 1}'}, "ck_approval_matrix_approver_roles_json"),
    ):
        no(world, "approval_matrix", fragment, band(world, 200, 300, doc="chk", **overrides))
    no(world, "approval_matrix", "ck_approval_matrix_max_not_below_min", band(world, 300, 200))
    put(world, "approval_matrix", band(world, 300, 300, doc="other_type"))


# --- SoD rules ---


def sod_values(**overrides):
    values = {
        "code": "SOD-1",
        "name": "Preparation with release",
        "permission_a": "a.prepare",
        "permission_b": "a.release",
        "risk": "One person could raise and release a payment.",
        "mitigation_document_check": "preparer differs from releaser",
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def test_sod_rule_rules(world):
    put(world, "sod_rules", sod_values())
    put(
        world,
        "sod_rules",
        sod_values(
            code="SOD-2", permission_a="b.one", permission_b="b.two", mitigation_document_check=None
        ),
    )
    no(world, "sod_rules", "UNIQUE", sod_values(permission_a="c.one", permission_b="c.two"))
    no(world, "sod_rules", "UNIQUE", sod_values(code="SOD-3"))
    for overrides, fragment in (
        ({"permission_b": "x.one"}, "ck_sod_rules_permissions_differ"),
        ({"code": " "}, "ck_sod_rules_code_not_blank"),
        ({"name": ""}, "ck_sod_rules_name_not_blank"),
        ({"permission_a": " "}, "ck_sod_rules_permissions_not_blank"),
        ({"risk": " "}, "ck_sod_rules_risk_not_blank"),
        ({"mitigation_document_check": " "}, "ck_sod_rules_mitigation_not_blank"),
    ):
        no(
            world,
            "sod_rules",
            fragment,
            sod_values(
                **{"code": "SOD-9", "permission_a": "x.one", "permission_b": "x.two", **overrides}
            ),
        )


# --- compliance ---


def obligation_values(bw, code="VAT-Q", **overrides):
    values = {
        "company_id": bw.mcuk,
        "code": code,
        "name": "VAT return",
        "authority": "HMRC (illustrative)",
        "frequency": "quarterly",
        "due_rule": "One month and seven days after the quarter end",
        "owner_role_code": "FC",
        "note": "Illustrative deadline, not legal advice.",
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def calendar_values(bw, obligation_id, label="2026-Q4", **overrides):
    values = {
        "obligation_id": obligation_id,
        "company_id": bw.mcuk,
        "period_label": label,
        "due_date": "2027-02-07",
        "status": "open",
        "completed_by": None,
        "completed_at": None,
        "reference": None,
        "attachment_id": None,
    }
    values.update(overrides)
    return values


def completed(bw, **overrides):
    values = {
        "status": "completed",
        "completed_by": maker(bw),
        "completed_at": NOW,
        "reference": "ACK-1",
    }
    values.update(overrides)
    return values


def test_compliance_obligation_rules(world):
    put(world, "compliance_obligations", obligation_values(world))
    no(world, "compliance_obligations", "UNIQUE", obligation_values(world))
    put(
        world,
        "compliance_obligations",
        obligation_values(world, company_id=world.company_ids["MIEG"]),
    )
    for overrides, fragment in (
        ({"name": " "}, "ck_compliance_obligations_name_not_blank"),
        ({"authority": ""}, "ck_compliance_obligations_authority_not_blank"),
        ({"frequency": " "}, "ck_compliance_obligations_frequency_not_blank"),
        ({"due_rule": ""}, "ck_compliance_obligations_due_rule_not_blank"),
        ({"owner_role_code": " "}, "ck_compliance_obligations_owner_role_code_not_blank"),
    ):
        no(
            world,
            "compliance_obligations",
            fragment,
            obligation_values(world, "VAT-X", **overrides),
        )


def test_compliance_calendar_completion_rules(world):
    obligation = put(world, "compliance_obligations", obligation_values(world))
    open_row = put(world, "compliance_calendar", calendar_values(world, obligation))
    no(world, "compliance_calendar", "UNIQUE", calendar_values(world, obligation))
    no(
        world,
        "compliance_calendar",
        "ck_compliance_calendar_status_values",
        calendar_values(world, obligation, "L2", status="done"),
    )
    no(
        world,
        "compliance_calendar",
        "ck_compliance_calendar_period_label_not_blank",
        calendar_values(world, obligation, " "),
    )
    # completed needs who and when, and a reference or an attachment
    no(
        world,
        "compliance_calendar",
        "ck_compliance_calendar_completed_has_who",
        calendar_values(world, obligation, "L3", status="completed", reference="R"),
    )
    no(
        world,
        "compliance_calendar",
        "ck_compliance_calendar_completed_has_reference_or_evidence",
        calendar_values(world, obligation, "L4", **completed(world, reference="  ")),
    )
    no(
        world,
        "compliance_calendar",
        "ck_compliance_calendar_open_has_no_completion",
        calendar_values(world, obligation, "L5", completed_by=maker(world), completed_at=NOW),
    )
    file_id = put(world, "attachments", attachment_values(world))
    put(
        world,
        "compliance_calendar",
        calendar_values(
            world, obligation, "L6", **completed(world, reference=None, attachment_id=file_id)
        ),
    )
    update(world, "compliance_calendar", open_row, **completed(world))
    # completed rows are frozen and never deleted
    no_update(
        world,
        "compliance_calendar",
        open_row,
        "completed compliance item cannot be changed",
        reference="Other",
    )
    no_update(
        world,
        "compliance_calendar",
        open_row,
        "completed compliance item cannot be changed",
        status="open",
        completed_by=None,
        completed_at=None,
    )
    no_delete(world, "compliance_calendar", open_row, "completed compliance item cannot be deleted")


def test_compliance_calendar_references_stay_in_the_company(world):
    obligation = put(world, "compliance_obligations", obligation_values(world))
    mieg = world.company_ids["MIEG"]
    no(
        world,
        "compliance_calendar",
        "must belong to the calendar company",
        calendar_values(world, obligation, company_id=mieg),
    )
    foreign = put(world, "attachments", attachment_values(world, company_id=mieg))
    no(
        world,
        "compliance_calendar",
        "must belong to the calendar company",
        calendar_values(world, obligation, **completed(world, attachment_id=foreign)),
    )
    row = put(world, "compliance_calendar", calendar_values(world, obligation))
    no_update(
        world, "compliance_calendar", row, "must belong to the calendar company", company_id=mieg
    )
    with world.session.begin_nested():  # an open row may be rescheduled and deleted
        update(world, "compliance_calendar", row, due_date="2027-02-14")
        run(world, "DELETE FROM compliance_calendar WHERE id = :i", i=row)
    assert count(world, "compliance_calendar") == 0


# --- audit findings, actions and evidence ---


def test_a_finding_is_inserted_open_and_follows_the_status_steps(world):
    for status in ("responded", "remediated"):
        no(
            world,
            "audit_findings",
            "can only be inserted as open",
            finding_values(world, status=status),
        )
    finding = new_finding(world)
    no_update(world, "audit_findings", finding, "illegal finding status step", status="remediated")
    no_update(world, "audit_findings", finding, "illegal finding status step", status="closed")
    # responded needs an action
    no_update(world, "audit_findings", finding, "at least one action", status="responded")
    action = new_action(world, finding)
    to_status(world, finding, "responded")
    no_update(world, "audit_findings", finding, "illegal finding status step", status="open")
    # remediated needs every action done
    no_update(world, "audit_findings", finding, "every action is done", status="remediated")
    complete_action(world, action)
    to_status(world, finding, "remediated")
    no_update(world, "audit_findings", finding, "illegal finding status step", status="responded")
    # the closer must be someone other than the owner (CHECK) and is recorded with the time
    no_update(
        world, "audit_findings", finding, "ck_audit_findings_closed_has_closer", status="closed"
    )
    no_update(
        world,
        "audit_findings",
        finding,
        "ck_audit_findings_closer_not_owner",
        status="closed",
        closed_by=maker(world),
        closed_at=LATER,
    )
    update(
        world,
        "audit_findings",
        finding,
        status="closed",
        closed_by=user(world, "oliver.grant"),
        closed_at=LATER,
    )
    # a closed finding is frozen
    no_update(world, "audit_findings", finding, "closed finding cannot be changed", title="Other")
    no_update(world, "audit_findings", finding, "closed finding cannot be changed", status="open")
    no_delete(world, "audit_findings", finding, "only an open finding can be deleted")


def test_finding_checks_and_identity(world):
    for overrides, fragment in (
        ({"severity": "critical"}, "ck_audit_findings_severity_values"),
        ({"title": " "}, "ck_audit_findings_title_not_blank"),
        ({"description": ""}, "ck_audit_findings_description_not_blank"),
        ({"recommendation": " "}, "ck_audit_findings_recommendation_not_blank"),
        ({"reference": " "}, "ck_audit_findings_reference_not_blank"),
        ({"closed_by": signer(world)}, "ck_audit_findings_closer_and_time_together"),
        ({"closed_at": LATER}, "ck_audit_findings_closer_and_time_together"),
    ):
        no(
            world,
            "audit_findings",
            fragment,
            finding_values(world, **{"reference": "AF-X", **overrides}),
        )
    finding = new_finding(world)
    no(world, "audit_findings", "UNIQUE", finding_values(world, "AF-1"))
    for column, value in (
        ("company_id", world.company_ids["MIEG"]),
        ("reference", "AF-2"),
        ("raised_by", maker(world)),
        ("raised_at", LATER),
    ):
        no_update(world, "audit_findings", finding, "cannot change", **{column: value})
    update(world, "audit_findings", finding, owner_user_id=third(world), severity="high")
    with world.session.begin_nested():
        run(world, "DELETE FROM audit_findings WHERE id = :i", i=finding)
    assert count(world, "audit_findings") == 0


def test_a_delete_of_a_non_open_finding_is_refused(world):
    finding = new_finding(world)
    new_action(world, finding)
    to_status(world, finding, "responded")
    no_delete(world, "audit_findings", finding, "only an open finding can be deleted")


def test_a_finding_links_stay_in_its_company(world):
    mieg_control = new_control(world, "CTL-M", company_id=world.company_ids["MIEG"])
    control = new_control(world)
    other_control = new_control(world, "CTL-2")
    attempt = new_attempt(world)
    mieg_period = period(world, "MIEG")
    mieg_attempt = put(
        world,
        "period_close_attempts",
        attempt_values(world, 1, company_id=world.company_ids["MIEG"], period_id=mieg_period),
    )
    test = put(world, "control_tests", automated_test_values(world, control))
    message = "must belong to the finding company"
    no(world, "audit_findings", message, finding_values(world, control_id=mieg_control))
    no(world, "audit_findings", message, finding_values(world, close_attempt_id=mieg_attempt))
    no(
        world,
        "audit_findings",
        message,
        finding_values(world, control_id=other_control, control_test_id=test),
    )
    put_id = new_finding(world, control_id=control, control_test_id=test, close_attempt_id=attempt)
    no_update(world, "audit_findings", put_id, message, control_id=mieg_control)


def test_actions_follow_their_finding(world):
    finding = new_finding(world)
    no(
        world,
        "audit_actions",
        "can only be inserted as open",
        action_values(world, finding, status="done", completed_by=maker(world), completed_at=NOW),
    )
    no(
        world,
        "audit_actions",
        "ck_audit_actions_description_not_blank",
        action_values(world, finding, description=" "),
    )
    no(
        world,
        "audit_actions",
        "can only be inserted as open",
        action_values(world, finding, status="later"),
    )
    action = new_action(world, finding)
    no_update(world, "audit_actions", action, "ck_audit_actions_done_has_who", status="done")
    no_update(
        world,
        "audit_actions",
        action,
        "ck_audit_actions_completer_and_time_together",
        completed_by=maker(world),
    )
    no_update(
        world,
        "audit_actions",
        action,
        "cannot move to another finding",
        finding_id=new_finding(world, "AF-2"),
    )
    complete_action(world, action)
    no_update(
        world, "audit_actions", action, "done audit action cannot be changed", description="Other"
    )
    no_delete(world, "audit_actions", action, "done audit action cannot be deleted")
    other = new_action(world, finding)
    with world.session.begin_nested():
        run(world, "DELETE FROM audit_actions WHERE id = :i", i=other)
    to_status(world, finding, "responded")
    to_status(world, finding, "remediated")
    no(world, "audit_actions", "remediated or closed finding", action_values(world, finding))


def evidence_row(bw, finding_id, attachment_id, **overrides):
    values = {
        "finding_id": finding_id,
        "action_id": None,
        "attachment_id": attachment_id,
        "added_by": maker(bw),
        "added_at": NOW,
    }
    values.update(overrides)
    return values


def test_finding_evidence_is_insert_only_and_stays_in_the_company(world):
    finding = new_finding(world)
    action = new_action(world, finding)
    other_finding = new_finding(world, "AF-2")
    other_action = new_action(world, other_finding)
    file_id = put(world, "attachments", attachment_values(world))
    foreign = put(
        world, "attachments", attachment_values(world, company_id=world.company_ids["MIEG"])
    )
    row = put(world, "audit_evidence", evidence_row(world, finding, file_id))
    put(world, "audit_evidence", evidence_row(world, finding, file_id, action_id=action))
    no(
        world,
        "audit_evidence",
        "action must belong to the finding",
        evidence_row(world, finding, file_id, action_id=other_action),
    )
    no(world, "audit_evidence", "attachment to its company", evidence_row(world, finding, foreign))
    no_update(
        world, "audit_evidence", row, "audit evidence are insert-only", added_by=signer(world)
    )
    no_delete(world, "audit_evidence", row, "audit evidence are insert-only")
    complete_action(world, action)
    to_status(world, finding, "responded")
    to_status(world, finding, "remediated")
    update(
        world,
        "audit_findings",
        finding,
        status="closed",
        closed_by=user(world, "oliver.grant"),
        closed_at=LATER,
    )
    no(world, "audit_evidence", "closed finding", evidence_row(world, finding, file_id))


# --- backup history ---


def test_backup_history_identity_is_frozen_and_verified_once(world):
    row = put(world, "backup_history", backup_values(world))
    no(world, "backup_history", "UNIQUE", backup_values(world))
    for column, value in (
        ("file_name", "other.sqlite3"),
        ("size_bytes", 1),
        ("sha256", SHA_B),
        ("alembic_revision", "0001"),
        ("table_counts", "{}"),
        ("ledger_fingerprint", "count=0"),
        ("created_by", maker(world)),
        ("created_at", LATER),
    ):
        no_update(world, "backup_history", row, "identity of a backup", **{column: value})
    # only the verify columns change, and only from not_verified
    no_update(
        world, "backup_history", row, "ck_backup_history_verified_has_who", verify_status="verified"
    )
    no_update(world, "backup_history", row, "verified once", verify_detail="note")
    update(
        world,
        "backup_history",
        row,
        verify_status="verified",
        verified_by=third(world),
        verified_at=LATER,
        verify_detail="restored and compared",
    )
    for sets in (
        {"verify_status": "failed"},
        {"verify_detail": "changed"},
        {"verified_by": signer(world)},
        {"verify_status": "not_verified", "verified_by": None, "verified_at": None},
    ):
        no_update(world, "backup_history", row, "verified once", **sets)
    no_delete(world, "backup_history", row, "never deleted")
    failed = put(world, "backup_history", backup_values(world, "nsimbe-2.sqlite3"))
    update(
        world,
        "backup_history",
        failed,
        verify_status="failed",
        verified_by=third(world),
        verified_at=LATER,
        verify_detail="head differs",
    )
    no_update(world, "backup_history", failed, "verified once", verify_status="verified")
    assert count(world, "backup_history") == 2


def test_backup_history_checks(world):
    for overrides, fragment in (
        ({"verify_status": "ok"}, "ck_backup_history_verify_status_values"),
        ({"file_name": " "}, "ck_backup_history_file_name_not_blank"),
        ({"size_bytes": 0}, "ck_backup_history_size_positive"),
        ({"sha256": "xyz"}, "ck_backup_history_sha256_hex"),
        ({"alembic_revision": " "}, "ck_backup_history_alembic_revision_not_blank"),
        ({"table_counts": "[1]"}, "ck_backup_history_table_counts_json"),
        ({"table_counts": "oops"}, "ck_backup_history_table_counts_json"),
        ({"verified_by": maker(world)}, "ck_backup_history_verified_has_who"),
        ({"verify_status": "verified"}, "ck_backup_history_verified_has_who"),
        (
            {"verified_at": LATER, "verify_status": "verified"},
            "ck_backup_history_verifier_and_time_together",
        ),
    ):
        no(world, "backup_history", fragment, backup_values(world, "x.sqlite3", **overrides))
    put(
        world,
        "backup_history",
        backup_values(
            world,
            "ok.sqlite3",
            verify_status="verified",
            verified_by=third(world),
            verified_at=LATER,
        ),
    )


# --- no stored balance, JSON round trip of what engines will store ---


def test_stored_json_columns_round_trip(world):
    control = new_control(world, parameters='{"account": "2900", "bank_account": "BA-1"}')
    attempt = new_attempt(world, 1, "blocked", '["CC6", "CC8"]')
    test = put(
        world,
        "control_tests",
        automated_test_values(
            world,
            control,
            close_attempt_id=attempt,
            result="fail",
            measured='{"balance_minor": 240000, "expected_minor": 0}',
        ),
    )
    assert json.loads(
        scalar(world, "SELECT failing_controls FROM period_close_attempts WHERE id = :i", i=attempt)
    ) == ["CC6", "CC8"]
    assert (
        json.loads(scalar(world, "SELECT measured FROM control_tests WHERE id = :i", i=test))[
            "balance_minor"
        ]
        == 240000
    )
    assert (
        json.loads(
            scalar(world, "SELECT parameters FROM control_register WHERE id = :i", i=control)
        )["account"]
        == "2900"
    )
