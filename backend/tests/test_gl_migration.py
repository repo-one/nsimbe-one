from alembic import command
from gl_world import DEMO_DATE
from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session

from app.database.session import create_db_engine
from app.demo_data import companies, currencies
from app.demo_data import periods as period_data
from app.demo_data.gl_reference import insert_chart_of_accounts
from app.models import Company, Currency, FinancialPeriod

DAY2_TABLES = {
    "chart_of_accounts",
    "journal_headers",
    "journal_lines",
    "journal_sequences",
    "ledger_entries",
    "projects",
}
TRIGGERS = {
    "trg_ledger_entries_no_update",
    "trg_ledger_entries_no_delete",
    "trg_journal_lines_draft_only_insert",
    "trg_journal_lines_draft_only_update",
    "trg_journal_lines_draft_only_delete",
    "trg_journal_headers_final_no_update",
    "trg_journal_headers_draft_only_delete",
}
DAY3_TRIGGERS = {
    "trg_journal_headers_insert_draft_only",
    "trg_journal_headers_workflow_columns_only",
    "trg_journal_headers_status_transitions",
    "trg_ledger_entries_match_line",
}
# Day 7 (migration 0007): the 2240 / employee counterparty rule, on lines and on entries.
DAY7_TRIGGERS = {
    "trg_journal_lines_employee_control_insert",
    "trg_journal_lines_employee_control_update",
    "trg_ledger_entries_employee_control_insert",
    "trg_ledger_entries_employee_control_update",
}
# Day 9 (migration 0009): the closed-period rule on ledger entries (opening-balance waiver).
DAY9_TRIGGERS = {"trg_ledger_entries_period_open"}


def _schema(database_url):
    engine = create_db_engine(database_url)
    try:
        with engine.connect() as connection:
            tables = set(inspect(connection).get_table_names())
            triggers = {
                name
                for (name,) in connection.execute(
                    text(
                        "SELECT name FROM sqlite_master WHERE type = 'trigger' "
                        "AND (name LIKE 'trg_journal%' OR name LIKE 'trg_ledger%')"
                    )
                )
            }
            version = (
                connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
                if "alembic_version" in tables
                else None
            )
        return tables, triggers, version
    finally:
        engine.dispose()


def test_upgrade_downgrade_upgrade(database_url, alembic_config):
    command.upgrade(alembic_config, "head")
    tables, triggers, version = _schema(database_url)
    assert DAY2_TABLES <= tables
    assert triggers == TRIGGERS | DAY3_TRIGGERS | DAY7_TRIGGERS | DAY9_TRIGGERS
    assert version == "0009_day9_audit_controls_close"

    command.downgrade(alembic_config, "0001_day1_foundation")
    tables, triggers, version = _schema(database_url)
    assert not DAY2_TABLES & tables
    assert triggers == set()
    assert version == "0001_day1_foundation"

    command.upgrade(alembic_config, "head")
    tables, triggers, version = _schema(database_url)
    assert (
        DAY2_TABLES <= tables
        and triggers == TRIGGERS | DAY3_TRIGGERS | DAY7_TRIGGERS | DAY9_TRIGGERS
    )


def test_alembic_check_reports_no_drift(engine, alembic_config):
    command.check(alembic_config)  # raises CommandError when models and migration differ


def test_upgrade_from_a_day1_database_that_holds_data(database_url, alembic_config):
    command.upgrade(alembic_config, "0001_day1_foundation")
    day1_engine = create_db_engine(database_url)
    with Session(bind=day1_engine) as session:
        currencies.insert_currencies(session)
        companies.insert_companies(session)
        companies.insert_departments(session)
        period_data.insert_periods(session, DEMO_DATE)
        session.commit()
        before = (
            session.scalar(select(func.count()).select_from(Currency)),
            session.scalar(select(func.count()).select_from(Company)),
            session.scalar(select(func.count()).select_from(FinancialPeriod)),
        )
    day1_engine.dispose()
    assert before == (4, 3, 108)

    command.upgrade(alembic_config, "head")

    upgraded_engine = create_db_engine(database_url)
    with Session(bind=upgraded_engine) as session:
        after = (
            session.scalar(select(func.count()).select_from(Currency)),
            session.scalar(select(func.count()).select_from(Company)),
            session.scalar(select(func.count()).select_from(FinancialPeriod)),
        )
        assert after == before
        insert_chart_of_accounts(session)  # the new tables are usable on the upgraded database
        session.commit()
        assert session.scalar(text("SELECT count(*) FROM chart_of_accounts")) == 46
    upgraded_engine.dispose()


def test_partial_unique_index_on_live_reversals(engine):
    with engine.connect() as connection:
        sql = connection.execute(
            text(
                "SELECT sql FROM sqlite_master "
                "WHERE name = 'uq_journal_headers_reverses_journal_id_live'"
            )
        ).scalar()
    assert sql is not None and "UNIQUE" in sql and "status <> 'rejected'" in sql
