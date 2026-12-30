"""Tests for the Day 1 deterministic seed (app.demo_data.seed) on a temp migrated database."""

import shutil
from datetime import date, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.database.base import Base
from app.database.session import create_db_engine
from app.demo_data import SEED_TIMESTAMP, access, companies
from app.demo_data import periods as period_data
from app.demo_data import seed as seed_module
from app.demo_data.gl_reference import BAR_CHART_OF_ACCOUNTS, CHART_OF_ACCOUNTS, PROJECTS
from app.demo_data.seed import SeedRefused, run_seed
from app.engines.ledger import service as ledger_service
from app.engines.ledger.service import JournalInput, LineInput
from app.models import (
    AuditLog,
    ChartOfAccount,
    Company,
    CostCentre,
    FinancialPeriod,
    Permission,
    Project,
    Role,
    RolePermission,
    SystemSetting,
    User,
    UserRole,
    UserSession,
)

DEMO_PASSWORD = "unit-test-password-1"
DEFAULT_DATE = date(2026, 11, 16)
EXPECTED_ROW_COUNTS = {
    "companies": 3,
    "currencies": 4,
    "departments": 15,
    "cost_centres": 39,
    "roles": 13,
    "permissions": 101,  # 6 + 7 + 21 + 9 + 10 + 8 (Days 1-6) + 13 Day 7 + 11 Day 8 + 16 Day 9
    "role_permissions": 423,  # 62+45+80+25+35+22 (Days 1-6) + 57 Day 7 + 43 Day 8 + 54 Day 9
    "users": 37,
    "user_roles": 37,
    "financial_periods": 108,
    "system_settings": 5,
    "user_sessions": 0,
    "audit_logs": 0,
    "chart_of_accounts": 46,  # 33 bar + 7 bank GL + 1300, 2300 + 2240, 6200-6220 (Day 7)
    "projects": 12,
    "journal_sequences": 0,
    "journal_headers": 0,
    "journal_lines": 0,
    "ledger_entries": 0,
    # Day 3 (seed day03.1): master data only, no transactions
    "exchange_rates": 504,  # 8 synthetic_bar EURGBP + 496 synthetic_demo (Day 5)
    "suppliers": 180,
    "customers": 35,
    "contractors": 120,
    "contractor_assignments": 120,
    "purchase_orders": 0,
    "purchase_order_lines": 0,
    "goods_receipts": 0,
    "goods_receipt_lines": 0,
    "supplier_invoices": 0,
    "supplier_invoice_lines": 0,
    "supplier_credit_notes": 0,
    "payment_batches": 0,
    "supplier_payments": 0,
    "payment_batch_lines": 0,
    "customer_invoices": 0,
    "customer_invoice_lines": 0,
    "customer_receipts": 0,
    "receipt_allocations": 0,
    "timesheets": 0,
    "timesheet_lines": 0,
    # Day 4 (seed day04.1): 15 bank accounts with their rules and standard mappings; no statements,
    # bank transactions, sessions, matches, adjustments, exceptions, suspense items or BSRs
    "bank_accounts": 15,
    "reconciliation_rules": 15,
    "statement_import_mappings": 15,
    "bank_statements": 0,
    "bank_transactions": 0,
    "reconciliation_sessions": 0,
    "reconciliation_matches": 0,
    "reconciliation_match_items": 0,
    "reconciliation_adjustments": 0,
    "reconciliation_exceptions": 0,
    "suspense_items": 0,
    "balance_sheet_reconciliations": 0,
    # Day 5 (migration 0005): the seed adds no contracts, revaluations, FX or intercompany records
    "fx_revaluations": 0,
    "fx_revaluation_lines": 0,
    "contracts": 0,
    "contract_milestones": 0,
    "fx_transactions": 0,
    "intercompany_transactions": 0,
    # Day 6 (seed day06.1): permissions and project master data only; the 10 new tables stay empty
    "project_budgets": 0,
    "project_budget_lines": 0,
    "project_take_ons": 0,
    "project_costs": 0,
    "project_revenue": 0,
    "project_variations": 0,
    "project_forecasts": 0,
    "project_forecast_lines": 0,
    "work_in_progress": 0,
    "project_retention": 0,
    # Day 7 (seed day07.1): 250 employees with salary history, pay elements, one loan, allocation
    # shares, the illustrative rule set and 18 expense categories; no workflow rows
    "employees": 250,
    "employee_salaries": 478,
    "employee_pay_elements": 87,
    "employee_loans": 1,
    "employee_cost_allocations": 250,
    "payroll_rule_sets": 1,
    "payroll_runs": 0,
    "payroll_employees": 0,
    "payroll_components": 0,
    "payroll_cost_allocations": 0,
    "expense_categories": 18,
    "expense_reports": 0,
    "expense_lines": 0,
    "expense_approvals": 0,
    "expense_reimbursement_batches": 0,
    "purchase_requisitions": 0,
    "purchase_requisition_lines": 0,
    # Day 8 (seed day08.1): the seed fills the
    # report definitions and lines; budgets, forecasts, packs and report runs stay empty
    "report_definitions": 3,
    "report_lines": 70,
    "report_line_accounts": 46,
    "budgets": 0,
    "budget_lines": 0,
    "forecast_versions": 0,
    "forecast_lines": 0,
    "forecast_scenarios": 0,
    "forecast_assumptions": 0,
    "management_accounts": 0,
    "management_account_comments": 0,
    "report_runs": 0,
    # Day 9 (migration 0009): the seed fills the register, the approval matrix (P4: 69 bands =
    # 3 companies x 13 document types) and the SoD rules (P4: 17), and the P6 seed the
    # register and compliance tables (11 obligations, 83 FY2026/27 occurrences); the workflow tables
    # stay empty
    "attachments": 0,
    "control_register": 42,  # 3 companies x (9 close + 5 key)
    "period_close_attempts": 0,
    "control_tests": 0,
    "control_signoffs": 0,
    "control_evidence": 0,
    "period_close_signoffs": 0,
    "approval_matrix": 69,
    "sod_rules": 17,
    "compliance_obligations": 11,
    "compliance_calendar": 83,
    "audit_findings": 0,
    "audit_actions": 0,
    "audit_evidence": 0,
    "backup_history": 0,
}


def row_counts(session: Session) -> dict[str, int]:
    return {
        table.name: session.scalar(select(func.count()).select_from(table))
        for table in Base.metadata.sorted_tables
    }


def dump_tables(session: Session) -> dict[str, list[tuple]]:
    """Every row of every table in primary-key order, without password hashes."""
    dump = {}
    for table in Base.metadata.sorted_tables:
        columns = [column for column in table.c if column.name != "password_hash"]
        order_by = list(table.primary_key.columns)
        dump[table.name] = [
            tuple(row) for row in session.execute(select(*columns).order_by(*order_by))
        ]
    return dump


@pytest.fixture(scope="module")
def seeded_template(tmp_path_factory) -> Path:
    """One migrated and seeded database file for read-only tests (hashing 37 passwords is slow)."""
    path = tmp_path_factory.mktemp("seeded") / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(seed_module.ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    template_engine = create_db_engine(url)
    try:
        run_seed(template_engine, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    finally:
        template_engine.dispose()
    return path


@pytest.fixture
def seeded(seeded_template, tmp_path) -> Session:
    path = Path(shutil.copy(seeded_template, tmp_path / "seeded.sqlite3"))
    seeded_engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=seeded_engine) as session:
        yield session
    seeded_engine.dispose()


@pytest.fixture
def cli_env(monkeypatch, database_url, engine, tmp_path):
    monkeypatch.setenv("NSIMBE_DATABASE_URL", database_url)
    monkeypatch.setenv("NSIMBE_DEMO_PASSWORD", DEMO_PASSWORD)
    monkeypatch.delenv("NSIMBE_DEMO_DATE", raising=False)
    return tmp_path


def test_seed_loads_exact_counts_per_table(engine, db_session):
    report = run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    assert report.ok
    assert row_counts(db_session) == EXPECTED_ROW_COUNTS


def test_two_reset_runs_give_identical_rows_and_ids(engine, db_session):
    run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    first = dump_tables(db_session)
    db_session.rollback()
    run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=True)
    second = dump_tables(db_session)
    assert first == second
    assert first["users"][0][0] == 1
    assert [row[0] for row in first["companies"]] == [1, 2, 3]


def test_reset_clears_sessions_and_audit_logs_before_reseeding(engine, db_session):
    run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    db_session.add(
        UserSession(token_hash="a" * 64, user_id=1, expires_at=datetime(2030, 1, 1, 0, 0, 0))
    )
    db_session.add(AuditLog(actor_user_id=1, action="login_success", entity_type="user"))
    db_session.commit()
    run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=True)
    db_session.rollback()
    assert row_counts(db_session) == EXPECTED_ROW_COUNTS


def test_seed_without_reset_refuses_when_data_exists(engine, db_session):
    run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    before = dump_tables(db_session)
    db_session.rollback()
    with pytest.raises(SeedRefused, match="--reset"):
        run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    assert dump_tables(db_session) == before


@pytest.mark.parametrize("password", [None, "", "short-pass"])
def test_seed_refuses_without_usable_password_and_writes_nothing(engine, db_session, password):
    with pytest.raises(SeedRefused, match="NSIMBE_DEMO_PASSWORD"):
        run_seed(engine, DEFAULT_DATE, password, reset=False)
    assert set(row_counts(db_session).values()) == {0}


@pytest.mark.parametrize("demo_date", [date(2026, 9, 30), date(2028, 10, 1)])
def test_seed_refuses_demo_date_without_an_open_period(engine, db_session, demo_date):
    with pytest.raises(SeedRefused, match="outside"):
        run_seed(engine, demo_date, DEMO_PASSWORD, reset=False)
    assert set(row_counts(db_session).values()) == {0}


def test_seed_refuses_when_schema_is_not_at_head(database_url):
    unmigrated = create_db_engine(database_url)
    try:
        with pytest.raises(SeedRefused, match="alembic upgrade head"):
            run_seed(unmigrated, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    finally:
        unmigrated.dispose()


def test_failure_mid_seed_rolls_everything_back(engine, db_session, monkeypatch):
    def explode(*_args, **_kwargs):
        raise RuntimeError("simulated failure while inserting periods")

    monkeypatch.setattr(period_data, "insert_periods", explode)
    with pytest.raises(RuntimeError, match="simulated failure"):
        run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    assert set(row_counts(db_session).values()) == {0}


def test_failure_during_reset_keeps_the_previous_data(engine, db_session, monkeypatch):
    run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    before = dump_tables(db_session)
    db_session.rollback()

    def explode(*_args, **_kwargs):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(companies, "insert_cost_centres", explode)
    with pytest.raises(RuntimeError):
        run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=True)
    assert dump_tables(db_session) == before


@pytest.mark.parametrize(
    ("demo_date", "open_2026", "open_2027"),
    [
        (date(2026, 10, 1), range(1, 2), range(0)),
        (date(2026, 11, 16), range(1, 3), range(0)),
        (date(2027, 3, 31), range(1, 7), range(0)),
        (date(2027, 9, 30), range(1, 13), range(0)),
        (date(2027, 10, 1), range(1, 13), range(1, 2)),
        (date(2028, 2, 10), range(1, 13), range(1, 6)),
        (date(2028, 9, 30), range(1, 13), range(1, 13)),
    ],
)
def test_period_status_follows_the_demo_date(engine, db_session, demo_date, open_2026, open_2027):
    """fiscal_year is the start year: 2025 = FY2025/26 (closed), 2026 = FY2026/27, 2027 = 27/28."""
    run_seed(engine, demo_date, DEMO_PASSWORD, reset=False)
    periods = db_session.scalars(select(FinancialPeriod)).all()
    assert len(periods) == 108
    for period in periods:
        if period.fiscal_year == 2025:
            expected = "closed"
        elif period.fiscal_year == 2026:
            expected = "open" if period.period_number in open_2026 else "future"
        else:
            expected = "open" if period.period_number in open_2027 else "future"
        assert period.status == expected, (period.company_id, period.name)
        assert (period.closed_at is not None) == (period.status == "closed")


def test_period_calendar_shape(seeded):
    for company_id in seeded.scalars(select(Company.id)):
        periods = seeded.scalars(
            select(FinancialPeriod)
            .where(FinancialPeriod.company_id == company_id)
            .order_by(FinancialPeriod.start_date)
        ).all()
        assert [p.fiscal_year for p in periods] == [
            y for y in (2025, 2026, 2027) for _ in range(12)
        ]
        assert [p.period_number for p in periods] == list(range(1, 13)) * 3
        assert periods[0].name == "Oct 2025"
        assert periods[0].start_date == date(2025, 10, 1)
        assert periods[11].name == "Sep 2026"
        assert periods[11].end_date == date(2026, 9, 30)
        assert periods[-1].name == "Sep 2028"
        assert periods[-1].end_date == date(2028, 9, 30)
        assert periods[4].end_date == date(2026, 2, 28)
        assert periods[0].closed_at == datetime(2025, 11, 1, 0, 0, 0)
        assert periods[11].closed_at == datetime(2026, 10, 1, 0, 0, 0)


def test_fiscal_year_starts_in_october_for_every_company(seeded):
    assert {c.fiscal_year_start_month for c in seeded.scalars(select(Company))} == {10}


def test_period_one_of_fy2026_27_is_october_2026_and_open_september_is_closed(seeded):
    for company in seeded.scalars(select(Company)).all():
        by_key = {
            (p.fiscal_year, p.period_number): p
            for p in seeded.scalars(
                select(FinancialPeriod).where(FinancialPeriod.company_id == company.id)
            )
        }
        first = by_key[(2026, 1)]
        assert (first.name, first.start_date, first.end_date) == (
            "Oct 2026",
            date(2026, 10, 1),
            date(2026, 10, 31),
        )
        assert first.status == "open" and first.closed_at is None
        assert by_key[(2026, 2)].status == "open"
        sept = by_key[(2025, 12)]
        assert (sept.name, sept.start_date, sept.end_date) == (
            "Sep 2026",
            date(2026, 9, 1),
            date(2026, 9, 30),
        )
        assert sept.status == "closed"


@pytest.mark.parametrize(
    ("start", "demo", "expected"),
    [
        (date(2026, 9, 1), date(2026, 10, 1), "closed"),
        (date(2026, 10, 1), date(2026, 10, 1), "open"),
        (date(2026, 11, 1), date(2026, 10, 1), "future"),
        (date(2026, 11, 1), date(2026, 11, 16), "open"),
        (date(2026, 12, 1), date(2026, 11, 16), "future"),
    ],
)
def test_period_status_rule(start, demo, expected):
    assert period_data.period_status(start, demo) == expected


@pytest.mark.parametrize(
    ("fiscal_year", "number", "start_month", "expected"),
    [
        (2026, 1, 10, (date(2026, 10, 1), date(2026, 10, 31))),
        (2026, 4, 10, (date(2027, 1, 1), date(2027, 1, 31))),
        (2027, 12, 10, (date(2028, 9, 1), date(2028, 9, 30))),
        (2027, 5, 10, (date(2028, 2, 1), date(2028, 2, 29))),
        (2026, 12, 1, (date(2026, 12, 1), date(2026, 12, 31))),
    ],
)
def test_month_bounds_derive_from_the_start_month(fiscal_year, number, start_month, expected):
    assert period_data.month_bounds(fiscal_year, number, start_month) == expected


def test_current_period_is_the_open_period_containing_the_demo_date(seeded):
    for company in seeded.scalars(select(Company)).all():
        current = period_data.current_period(seeded, company.id, DEFAULT_DATE)
        assert current is not None
        assert (current.name, current.status) == ("Nov 2026", "open")
        assert current.start_date <= DEFAULT_DATE <= current.end_date
        assert period_data.current_period(seeded, company.id, date(2026, 12, 15)) is None
        assert period_data.current_period(seeded, company.id, date(2026, 9, 15)) is None


def test_system_settings_rows(seeded):
    settings = dict(seeded.execute(select(SystemSetting.key, SystemSetting.value)).all())
    assert settings == {
        "group.name": "Marrenby Construction Group",
        "group.reporting_currency": "GBP",
        "demo.date": "2026-11-16",
        "seed.version": "day09.1",
        "data.classification": "synthetic",
    }
    assert all(row.updated_at == SEED_TIMESTAMP for row in seeded.scalars(select(SystemSetting)))


def test_companies_match_the_plan(seeded):
    rows = seeded.execute(
        select(
            Company.code, Company.functional_currency_code, Company.country_code, Company.timezone
        ).order_by(Company.id)
    ).all()
    assert rows == [
        ("MCUK", "GBP", "GB", "Europe/London"),
        ("MIEG", "EUR", "DE", "Europe/Berlin"),
        ("MPME", "AED", "AE", "Asia/Dubai"),
    ]


def test_cost_centres_per_company(seeded):
    counts = dict(
        seeded.execute(
            select(Company.code, func.count(CostCentre.id))
            .join(CostCentre, CostCentre.company_id == Company.id)
            .group_by(Company.code)
        ).all()
    )
    assert counts == {"MCUK": 17, "MIEG": 12, "MPME": 10}


def test_role_group_scope_and_permission_matrix(seeded):
    group_scope_roles = set(seeded.scalars(select(Role.code).where(Role.allows_group_scope)))
    assert group_scope_roles == {"GROUP_FD", "AUDITOR", "TREASURY_ANALYST", "SYS_ADMIN"}
    assert {role["code"] for role in access.ROLES} == set(seeded.scalars(select(Role.code)))
    rows = seeded.execute(
        text(
            "SELECT p.code, r.code FROM role_permissions rp "
            "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id"
        )
    ).all()
    holders: dict[str, set[str]] = {}
    for permission_code, role_code in rows:
        holders.setdefault(permission_code, set()).add(role_code)
    everyone = {role["code"] for role in access.ROLES}
    for code in ("companies.read", "org.read", "periods.read", "currencies.read"):
        assert holders[code] == everyone
    for code in ("users.read", "roles.read"):
        assert holders[code] == {"SYS_ADMIN", "GROUP_FD", "FD", "FC", "AUDITOR"}


def test_users_have_one_role_each_with_scope_per_plan(seeded):
    rows = seeded.execute(
        select(
            User.username, Role.code, UserRole.company_id, UserRole.valid_from, UserRole.valid_to
        )
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
    ).all()
    assert len(rows) == 37
    assert len({row[0] for row in rows}) == 37
    assert {row.valid_from for row in rows} == {date(2025, 1, 1)}
    assert {row.valid_to for row in rows} == {None}
    group_roles = sorted(role for _user, role, company_id, *_ in rows if company_id is None)
    assert group_roles == ["AUDITOR", "AUDITOR", "GROUP_FD", "SYS_ADMIN", "TREASURY_ANALYST"]


def test_cost_centre_owners_satisfy_the_ruling(seeded):
    rows = seeded.execute(
        select(
            CostCentre.code, CostCentre.company_id, User.username, User.home_company_id, Role.code
        )
        .join(User, User.id == CostCentre.owner_user_id)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
    ).all()
    assert len(rows) == 22
    for code, company_id, username, home_company_id, role_code in rows:
        assert home_company_id == company_id, (code, username)
        assert role_code not in {"AUDITOR", "EMPLOYEE"}, (code, username)
    owners = dict(
        seeded.execute(
            select(CostCentre.code, User.username).join(
                User, User.id == CostCentre.owner_user_id, isouter=True
            )
        ).all()
    )
    assert owners["MCUK-EXE-100"] == "alison.crowther"  # Head of Internal Audit no longer owns it
    assert owners["MIEG-EXE-100"] == "matthias.richter"
    assert owners["MPME-EXE-100"] == "omar.haddad"
    assert owners["MCUK-FCT-100"] == "richard.ashworth"
    assert owners["MCUK-PM-100"] == "michael.brennan"
    assert owners["MCUK-PM-200"] == "rachel.stanton"
    for code in ("MCUK-ENG-100", "MCUK-HSE-100", "MIEG-OPS-100", "MPME-COM-100", "MCUK-OPS-200"):
        assert owners[code] is None


def test_passwords_verify_and_hashes_differ_per_user(seeded):
    hashes = seeded.scalars(select(User.password_hash)).all()
    assert len(hashes) == 37
    assert len(set(hashes)) == 37
    assert all(verify_password(DEMO_PASSWORD, stored) for stored in hashes)
    assert not verify_password("another-password-1", hashes[0])
    assert all(DEMO_PASSWORD not in stored for stored in hashes)


def test_users_are_synthetic_and_unique(seeded):
    emails = seeded.scalars(select(User.email)).all()
    assert all(email.endswith("@marrenby-construction.example") for email in emails)
    assert len(set(emails)) == 37
    usernames = seeded.scalars(select(User.username)).all()
    assert all(name == name.lower() and name.isascii() and "." in name for name in usernames)


def test_cli_seeds_writes_report_and_never_prints_password(cli_env, capsys, db_session):
    assert seed_module.main([]) == 0
    output = capsys.readouterr()
    assert DEMO_PASSWORD not in output.out + output.err
    assert "42 PASS, 0 FAIL, 30 NOT APPLICABLE" in output.out
    report = (cli_env / "seed-report.md").read_text(encoding="utf-8")
    assert "NOT APPLICABLE" in report
    assert "no journal records exist at seed time" in report
    assert row_counts(db_session) == EXPECTED_ROW_COUNTS


def test_cli_second_run_without_reset_refuses_then_reset_succeeds(cli_env, capsys, db_session):
    assert seed_module.main([]) == 0
    capsys.readouterr()
    assert seed_module.main([]) == 2
    assert "--reset" in capsys.readouterr().err
    assert seed_module.main(["--reset"]) == 0
    assert row_counts(db_session) == EXPECTED_ROW_COUNTS


def test_cli_refuses_without_password_and_writes_nothing(cli_env, monkeypatch, capsys, db_session):
    monkeypatch.delenv("NSIMBE_DEMO_PASSWORD")
    assert seed_module.main([]) == 2
    assert "NSIMBE_DEMO_PASSWORD" in capsys.readouterr().err
    assert set(row_counts(db_session).values()) == {0}
    assert not (cli_env / "seed-report.md").exists()


def test_cli_demo_date_from_env_and_flag(cli_env, monkeypatch, db_session):
    monkeypatch.setenv("NSIMBE_DEMO_DATE", "2027-03-31")
    assert seed_module.main([]) == 0
    assert db_session.scalar(
        select(SystemSetting.value).where(SystemSetting.key == "demo.date")
    ) == ("2027-03-31")
    assert seed_module.main(["--reset", "--demo-date", "2026-10-01"]) == 0
    db_session.rollback()
    assert db_session.scalar(
        select(SystemSetting.value).where(SystemSetting.key == "demo.date")
    ) == ("2026-10-01")


def test_cli_exits_non_zero_and_rolls_back_when_a_quality_check_fails(
    cli_env, monkeypatch, capsys, db_session
):
    real_insert_periods = period_data.insert_periods

    def insert_periods_with_missing_close_time(session, demo_date):
        real_insert_periods(session, demo_date)
        session.execute(
            FinancialPeriod.__table__.update().where(FinancialPeriod.id == 1).values(closed_at=None)
        )

    monkeypatch.setattr(period_data, "insert_periods", insert_periods_with_missing_close_time)
    assert seed_module.main([]) == 1
    output = capsys.readouterr()
    assert "FAIL" in output.out
    assert "closed_at" in output.out
    assert "rolled back" in output.err
    assert "FAIL" in (cli_env / "seed-report.md").read_text(encoding="utf-8")
    assert set(row_counts(db_session).values()) == {0}


# ---------------------------------------------------------------------------------------------
# Day 2: chart of accounts, projects, GL permissions, empty ledger and the reset design.
# ---------------------------------------------------------------------------------------------


def trigger_definitions(session: Session) -> list[tuple[str, str]]:
    return [
        tuple(row)
        for row in session.execute(
            text("SELECT name, sql FROM sqlite_master WHERE type = 'trigger' ORDER BY name")
        )
    ]


def post_journals_directly(session: Session) -> None:
    """Leave one posted and one rejected journal (with lines and ledger entries) in the database.

    Goes through the ledger engine: since Day 3 the database refuses a journal header that is
    inserted as anything but a draft and ledger entries for a journal that is not approved, so
    raw writes can no longer stand in for journals that were posted through the app.
    """
    user_ids = dict(session.execute(select(User.username, User.id)).all())
    company_id = session.scalar(select(Company.id).where(Company.code == "MCUK"))
    preparer, approver = user_ids["hannah.doyle"], user_ids["richard.ashworth"]

    def journal_input(lines: list[LineInput]) -> JournalInput:
        return JournalInput(
            company_id=company_id,
            journal_type="accrual",
            gl_date=date(2026, 11, 10),
            description="Seed reset test journal",
            lines=lines,
        )

    posted = ledger_service.create_draft(
        session,
        preparer,
        journal_input(
            [
                LineInput("5100", "Dr", 10_000_000, project_code="BTH"),
                LineInput("2160", "Cr", 10_000_000),
            ]
        ),
    )
    ledger_service.submit(session, preparer, posted.id)
    ledger_service.approve(session, approver, posted.id)
    ledger_service.post(session, approver, posted.id)
    rejected = ledger_service.create_draft(
        session,
        preparer,
        journal_input(
            [
                LineInput("5100", "Dr", 10_000_000, project_code="BTH"),
                LineInput("2160", "Cr", 9_999_999),
            ]
        ),
    )
    with pytest.raises(ledger_service.JournalError):  # unbalanced: saved as rejected, with reasons
        ledger_service.submit(session, preparer, rejected.id)
    session.commit()


def test_seeded_chart_of_accounts_equals_the_reference_exactly(seeded):
    rows = seeded.scalars(select(ChartOfAccount).order_by(ChartOfAccount.id)).all()
    assert len(rows) == 46  # 33 bar, 7 Day 4 bank GL, 1300 and 2300, 2240 and 6200-6220
    assert len(BAR_CHART_OF_ACCOUNTS) == 33
    assert [
        {
            "code": r.code,
            "name": r.name,
            "account_type": r.account_type,
            "normal_side": r.normal_side,
            "is_contra": r.is_contra,
            "control_type": r.control_type,
            "description": r.description,
        }
        for r in rows
    ] == list(CHART_OF_ACCOUNTS)
    assert all(r.is_active for r in rows)


def test_seeded_projects_equal_the_reference_exactly(seeded):
    rows = seeded.execute(
        select(
            Project.code,
            Project.name,
            Company.code,
            Project.location,
            Project.project_type,
            Project.currency_code,
            Project.status,
        )
        .join(Company, Company.id == Project.company_id)
        .order_by(Project.id)
    ).all()
    assert [tuple(r[:6]) for r in rows] == list(PROJECTS)
    assert {r[6] for r in rows} == {"active"}


def test_day2_permissions_and_grants_match_the_plan(seeded):
    assert {p.code: p.module for p in seeded.scalars(select(Permission))}.items() >= {
        "gl.accounts.read": "general_ledger",
        "projects.read": "projects",
        "gl.journals.read": "general_ledger",
        "gl.journals.prepare": "general_ledger",
        "gl.journals.approve": "general_ledger",
        "gl.journals.post": "general_ledger",
        "gl.ledger.read": "general_ledger",
    }.items()
    holders: dict[str, set[str]] = {}
    for permission_code, role_code in seeded.execute(
        text(
            "SELECT p.code, r.code FROM role_permissions rp "
            "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id"
        )
    ):
        holders.setdefault(permission_code, set()).add(role_code)
    assert holders["gl.journals.prepare"] == {"FC", "FM", "PROJECT_ACCOUNTANT"}
    assert holders["gl.journals.approve"] == {"GROUP_FD", "FD", "FC"}
    assert holders["gl.journals.post"] == {"GROUP_FD", "FD", "FC", "FM"}
    assert holders["gl.journals.read"] == holders["gl.ledger.read"] == {
        "GROUP_FD", "FD", "FC", "FM", "TREASURY_ANALYST", "PROJECT_ACCOUNTANT", "AUDITOR",
    }  # fmt: skip
    assert holders["gl.accounts.read"] == {
        "GROUP_FD", "FD", "FC", "FM", "AP_OFFICER", "AR_OFFICER", "TREASURY_ANALYST",
        "PROJECT_ACCOUNTANT", "HR_PAYROLL", "AUDITOR",
    }  # fmt: skip
    assert holders["projects.read"] == holders["gl.accounts.read"] | {"PROJECT_MANAGER"}
    for code, role_codes in holders.items():
        if code.startswith("gl.") or code == "projects.read":
            assert not role_codes & {"SYS_ADMIN", "EMPLOYEE"}, code
    write = {"gl.journals.prepare", "gl.journals.approve", "gl.journals.post"}
    assert not any("AUDITOR" in holders[code] for code in write)
    assert seeded.scalar(select(func.count()).select_from(RolePermission)) == 423


def test_the_general_ledger_starts_empty_after_seed(seeded):
    for table in ("journal_headers", "journal_lines", "ledger_entries", "journal_sequences"):
        assert seeded.scalar(text(f"SELECT count(*) FROM {table}")) == 0


def test_reset_works_on_a_database_with_posted_and_rejected_journals(engine, db_session):
    run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    triggers_before = trigger_definitions(db_session)
    assert (
        len(triggers_before) == 374
    )  # 0002: 7, 0003: 4 ledger + 74 sub-ledger, 0004: +18 (banking), 0005: +29, 0006: +50,
    # 0007: +86 (4 on the ledger tables for the 2240 rule, 82 on the Day 7 tables), 0008: +47,
    # 0009: +59
    post_journals_directly(db_session)
    assert row_counts(db_session)["ledger_entries"] == 2
    with pytest.raises(Exception, match="immutable"):  # the triggers really are active
        db_session.execute(text("DELETE FROM ledger_entries"))
    db_session.rollback()
    report = run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=True)
    assert report.ok
    db_session.rollback()
    assert row_counts(db_session) == EXPECTED_ROW_COUNTS
    assert trigger_definitions(db_session) == triggers_before
    first = dump_tables(db_session)
    db_session.rollback()
    post_journals_directly(db_session)
    run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=True)
    db_session.rollback()
    assert dump_tables(db_session) == first
    assert trigger_definitions(db_session) == triggers_before


def test_triggers_still_refuse_changes_after_a_reset(engine, db_session):
    run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    post_journals_directly(db_session)
    run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=True)
    db_session.rollback()
    post_journals_directly(db_session)
    with pytest.raises(Exception, match="immutable"):
        db_session.execute(text("UPDATE ledger_entries SET debit_minor = 1"))
    db_session.rollback()
    with pytest.raises(Exception, match="cannot be changed"):
        db_session.execute(
            text("UPDATE journal_headers SET description = 'x' WHERE status = 'posted'")
        )
    db_session.rollback()


def test_failed_reset_restores_journals_data_and_triggers(engine, db_session, monkeypatch):
    run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=False)
    post_journals_directly(db_session)
    before = dump_tables(db_session)
    triggers_before = trigger_definitions(db_session)
    db_session.rollback()

    def explode(*_args, **_kwargs):
        raise RuntimeError("simulated failure after the triggers were dropped")

    monkeypatch.setattr(companies, "insert_cost_centres", explode)
    with pytest.raises(RuntimeError):
        run_seed(engine, DEFAULT_DATE, DEMO_PASSWORD, reset=True)
    db_session.rollback()
    assert trigger_definitions(db_session) == triggers_before
    assert dump_tables(db_session) == before
    assert row_counts(db_session)["ledger_entries"] == 2


def test_cli_reset_twice_with_posted_journals_gives_identical_data(cli_env, db_session):
    assert seed_module.main([]) == 0
    post_journals_directly(db_session)
    assert seed_module.main(["--reset"]) == 0
    db_session.rollback()
    first = dump_tables(db_session)
    assert seed_module.main(["--reset"]) == 0
    db_session.rollback()
    assert dump_tables(db_session) == first
    assert row_counts(db_session) == EXPECTED_ROW_COUNTS
