"""Seed orchestration and command line for the demonstration data (Day 1 base, Day 2 GL setup,
Day 3 master data, Day 4 bank accounts, Day 5 FX permissions and synthetic demo rates, Day 6
project permissions and project master data, Day 7 workforce, payroll rules and expense
categories, Day 8 reporting permissions and statement definitions, Day 9 audit and control
data).

Day 2 adds the chart of accounts, projects and GL permissions; it creates no journals.
Day 3 (seed version day03.1) adds master data only: the Day 3 permissions, the eight EURGBP bar
rates, 180 suppliers, 35 customers, 120 contractors and their assignments. It seeds no
transactions (no POs, invoices, receipts, timesheets, payments or journals): the ledger stays
empty, as the Day 2 trial balance and scenario H require.
Day 4 (seed version day04.1) adds the 9 Day 4 permissions, the 7 bank GL accounts (chart 33 -> 40),
15 bank accounts with their matching rules and standard CSV mappings. Still no transactions: no
statements, bank transactions, reconciliation sessions or journals (the scenario D ledger side is
posted through the app).
Day 5 (seed version day05.1) adds the 10 Day 5 permissions, the 2 intercompany GL accounts (chart
40 -> 42) and 496 synthetic demo exchange rates (source synthetic_demo, one per day 2026-09-30 to
2026-11-30 for eight pairs; never EURGBP). Still no transactions: no contracts, revaluations, FX
transactions, intercompany records or journals (the bar journeys post them through the app).
Day 6 (seed version day06.1) adds the 8 Day 6 permissions (22 grants) and the project master data
of all 12 projects (start and planned completion dates, client customer, project manager,
description; demo values). Still no transactions and no Day 6 workflow records: no budgets,
take-ons, variations, forecasts, WIP, retention releases or contracts (the bar journeys create
them through the app).

Day 7 (seed version day07.1) adds the 13 Day 7 permissions (57 grants), the 4 workforce GL accounts
(chart 42 -> 46: 2240, 6200, 6210, 6220), 250 employees (the 3 scenario-G employees exact, 247
generated; only the G three are in the processed pay group UK-MONTHLY-DEMO) with salary history,
pay elements, the EMP-UK-0047 season ticket loan and memo allocation shares, the illustrative
payroll rule set UK-ILLUSTRATIVE-2026 and 18 expense categories. Still no transactions and no Day 7
workflow records: no payroll runs, expense claims, reimbursement batches or requisitions (the bar
journeys and demos create them through the app).

Day 8 (seed version day08.1) adds the 11 Day 8 permissions (43 grants) and the three statement
definitions PL-STD, BS-STD and CF-INDIRECT with their lines and the account mapping (data, from
reporting.py). Still no transactions and no Day 8 workflow records: no budgets, forecasts,
scenarios, management accounts packs or report runs (the demo budget fixture is loaded by the
journeys through the budget import, never seeded).

Day 9 (seed version day09.1) adds the 16 Day 9 permissions (54 grants), the control register of
the three companies (9 close controls CC1..CC9 and 5 manual key controls each), the approval
matrix bands and the segregation-of-duties rules (synthetic thresholds), and the compliance
obligations with their FY2026/27 occurrences (illustrative deadlines, not legal advice). No Day 9
workflow records: no close attempts, control tests, sign-offs, evidence, findings, actions or
backups, and no audit_logs rows (the app writes them when people act).

Run from backend/:  .venv\\Scripts\\python -m app.demo_data.seed [--reset] [--demo-date YYYY-MM-DD]

The whole seed is one transaction: any failure, or a failing data-quality check, rolls
back everything. Row ids are identical across runs because insert order is fixed.
"""

import argparse
import os
import sys
from datetime import date
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from pydantic import ValidationError
from sqlalchemy import Engine, func, inspect, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, Settings
from app.database.base import Base
from app.database.session import SessionLocal, create_db_engine
from app.demo_data import (
    SEED_TIMESTAMP,
    SEED_VERSION,
    access,
    access_controls,
    banking,
    companies,
    compliance,
    contractors,
    controls,
    currencies,
    customers,
    day3_access,
    day4_access,
    day5_access,
    day6_access,
    day7_access,
    day8_access,
    day9_access,
    employees,
    exchange_rates,
    expenses,
    gl_access,
    gl_reference,
    payroll,
    people,
    project_master,
    reporting,
    suppliers,
)
from app.demo_data import periods as period_data
from app.demo_data.validation import DataQualityReport, run_data_quality
from app.models import ReportDefinition, ReportLine, ReportLineAccount, SystemSetting

PASSWORD_ENV = "NSIMBE_DEMO_PASSWORD"
MIN_PASSWORD_LENGTH = 12
GROUP_NAME = "Marrenby Construction Group"
REPORT_FILE_NAME = "seed-report.md"
ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 2


class SeedRefused(Exception):
    """The seed was not started (bad input or database state); nothing was written."""


def validate_password(password: str | None) -> str:
    if password is None or len(password) < MIN_PASSWORD_LENGTH:
        raise SeedRefused(
            f"Set the demo password first: environment variable {PASSWORD_ENV} must be "
            f"at least {MIN_PASSWORD_LENGTH} characters. In PowerShell:\n"
            f'  $env:{PASSWORD_ENV} = "<choose-a-local-demo-password>"'
        )
    return password


def validate_demo_date(demo_date: date) -> date:
    if not period_data.MIN_DEMO_DATE <= demo_date <= period_data.MAX_DEMO_DATE:
        raise SeedRefused(
            f"Demo date {demo_date} is outside {period_data.MIN_DEMO_DATE} to "
            f"{period_data.MAX_DEMO_DATE}, the range with an open period to demonstrate."
        )
    return demo_date


def check_schema_at_head(engine: Engine) -> None:
    head = ScriptDirectory.from_config(Config(str(ALEMBIC_INI))).get_current_head()
    current = None
    if inspect(engine).has_table("alembic_version"):
        with engine.connect() as connection:
            current = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    if current != head:
        raise SeedRefused(
            f"The database schema is at {current or 'no revision'}, not {head}. "
            "From backend/ run:  .venv\\Scripts\\alembic upgrade head"
        )


def tables_with_rows(session: Session) -> list[str]:
    return [
        table.name
        for table in Base.metadata.sorted_tables
        if session.scalar(select(func.count()).select_from(table))
    ]


def delete_all_rows(session: Session) -> None:
    """Empty every table, children before parents, including posted journals and the ledger.

    Migration 0002 installs SQLite triggers that refuse to update or delete posted or rejected
    journals, their lines and ledger entries; migration 0005 adds triggers that make
    `exchange_rates` insert-only (no UPDATE, no DELETE), freeze posted revaluations, FX
    transactions and intercompany records and make revaluation lines insert-only. A development
    reset must still work on a database where journals, revaluations and manually entered rates
    exist, so the reset, inside its own transaction (this is the documented bypass the migration
    refers to: it drops every trigger, deletes, recreates them all, and does nothing else):
      1. opens the transaction with a no-op DML statement (the sqlite3 driver does not start a
         transaction before DDL, and DROP TRIGGER must be rolled back with everything else),
      2. reads every trigger's definition from sqlite_master and drops it,
      3. deletes all rows, children before parents,
      4. recreates the triggers from the saved definitions.
    A failure anywhere rolls the whole transaction back: the data and the triggers are both
    restored. The triggers are never left disabled after a commit or a rollback.
    """
    session.execute(text("DELETE FROM system_settings WHERE 0"))
    triggers: list[tuple[str, str]] = []
    if session.get_bind().dialect.name == "sqlite":
        triggers = [
            (name, sql)
            for name, sql in session.execute(
                text("SELECT name, sql FROM sqlite_master WHERE type = 'trigger' ORDER BY name")
            )
            if sql
        ]
    for name, _sql in triggers:
        session.execute(text(f'DROP TRIGGER "{name}"'))
    for table in reversed(Base.metadata.sorted_tables):
        session.execute(table.delete())
    for _name, sql in triggers:
        session.execute(text(sql))


def insert_settings(session: Session, demo_date: date) -> None:
    rows = (
        ("group.name", GROUP_NAME, "Name of the group the three legal entities belong to."),
        ("group.reporting_currency", "GBP", "Currency in which group results are reported."),
        ("demo.date", demo_date.isoformat(), "The demonstration date D that drives period status."),
        ("seed.version", SEED_VERSION, "Version of the seed that produced this data."),
        ("data.classification", "synthetic", "All records are fictional demonstration data."),
    )
    session.add_all(
        SystemSetting(key=key, value=value, description=description, updated_at=SEED_TIMESTAMP)
        for key, value, description in rows
    )
    session.flush()


def stamp_report_definitions(session: Session) -> None:
    """Give the statement definition rows the fixed seed timestamp (two runs must be identical)."""
    for table in (ReportDefinition, ReportLine, ReportLineAccount):
        session.execute(update(table).values(created_at=SEED_TIMESTAMP))
    session.flush()


def insert_all(session: Session, demo_date: date, password: str) -> None:
    """Fixed insert order (parents before children) so ids are the same on every run."""
    currencies.insert_currencies(session)
    companies.insert_companies(session)
    companies.insert_departments(session)
    access.insert_access(session)
    gl_access.insert_gl_access(session)
    day3_access.insert_day3_access(session)
    day4_access.insert_day4_access(session)
    day5_access.insert_day5_access(session)
    day6_access.insert_day6_access(session)
    day7_access.insert_day7_access(session)
    day8_access.insert_day8_access(session)
    day9_access.insert_day9_access(session)
    gl_reference.insert_chart_of_accounts(session)
    gl_reference.insert_projects(session)
    reporting.seed_report_definitions(session)
    stamp_report_definitions(session)
    people.insert_users(session, password)
    companies.insert_cost_centres(session)
    period_data.insert_periods(session, demo_date)
    exchange_rates.insert_exchange_rates(session)
    suppliers.insert_suppliers(session)
    customers.insert_customers(session)
    project_master.insert_project_master(session)
    contractors.insert_contractors(session, demo_date)
    banking.insert_bank_accounts(session)
    employees.insert_employees(session)
    payroll.insert_rule_set(session)
    payroll.insert_pay_elements(session)
    expenses.insert_expense_categories(session)
    insert_settings(session, demo_date)
    # Day 9 (day09.1): control register (needs the bank accounts), approval matrix and SoD rules,
    # compliance obligations and FY2026/27 occurrences. Workflow tables stay empty; no audit rows.
    controls.seed_control_register(session)
    access_controls.seed_access_controls(session)
    compliance.seed_compliance(session)


def run_seed(
    engine: Engine, demo_date: date, password: str | None, *, reset: bool
) -> DataQualityReport:
    """Seed in one transaction and return the data-quality report.

    Raises SeedRefused before writing anything if the inputs or database state are unsuitable.
    The transaction commits only when every data-quality check is free of failures.
    """
    password = validate_password(password)
    demo_date = validate_demo_date(demo_date)
    check_schema_at_head(engine)
    with SessionLocal(bind=engine) as session:
        existing = tables_with_rows(session)
        if existing and not reset:
            raise SeedRefused(
                f"The database already holds data ({', '.join(existing)}). "
                "Re-run with --reset to replace it."
            )
        try:
            if reset:
                delete_all_rows(session)
            insert_all(session, demo_date, password)
            report = run_data_quality(session)
        except BaseException:
            session.rollback()
            raise
        if report.ok:
            session.commit()
        else:
            session.rollback()
        return report


def report_path(database_url: str) -> Path:
    """seed-report.md sits beside a SQLite database file (data/db/ by default)."""
    database = make_url(database_url).database
    if database in (None, "", ":memory:"):
        return REPO_ROOT / "data" / "db" / REPORT_FILE_NAME
    return Path(database).parent / REPORT_FILE_NAME


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.demo_data.seed",
        description="Load the deterministic synthetic demonstration data (master data only).",
    )
    parser.add_argument(
        "--reset", action="store_true", help="delete all existing data first, then seed"
    )
    parser.add_argument(
        "--demo-date",
        type=date.fromisoformat,
        help="demonstration date YYYY-MM-DD (default: env NSIMBE_DEMO_DATE or 2026-11-16)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        settings = Settings()
        demo_date = args.demo_date or settings.demo_date
        engine = create_db_engine(settings.database_url)
    except ValidationError as error:
        print(f"Invalid NSIMBE_* setting: {error}", file=sys.stderr)
        return EXIT_REFUSED
    try:
        report = run_seed(engine, demo_date, os.environ.get(PASSWORD_ENV), reset=args.reset)
    except SeedRefused as refusal:
        print(f"Seed refused, nothing was written. {refusal}", file=sys.stderr)
        return EXIT_REFUSED
    except Exception as error:
        print(f"Seed failed and was rolled back: {type(error).__name__}: {error}", file=sys.stderr)
        return EXIT_FAILED
    finally:
        engine.dispose()
    path = report_path(settings.database_url)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.to_markdown(), encoding="utf-8")
    print(report.to_text())
    print(f"Report written to {path}")
    if not report.ok:
        print("Data-quality check FAILED: the seed was rolled back.", file=sys.stderr)
        return EXIT_FAILED
    print(f"Seed complete: demo date {demo_date}, seed version {SEED_VERSION}.")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
