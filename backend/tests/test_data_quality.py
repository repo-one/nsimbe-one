"""Tests for the data-quality report (app.demo_data.validation)."""

import shutil
import sqlite3
from datetime import date
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from app.database.session import SessionLocal, create_db_engine
from app.demo_data.seed import ALEMBIC_INI, run_seed
from app.demo_data.validation import (
    FAIL,
    NOT_APPLICABLE,
    NOT_APPLICABLE_CHECKS,
    PASS,
    CheckResult,
    DataQualityReport,
    run_data_quality,
)

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)

ENTITY_RELATIONSHIPS = "Entity relationships"
MISSING_REFERENCES = "Missing references"
CURRENCIES = "Invalid currencies"
OWNERSHIP = "Transaction ownership"
ROLE_SCOPE = "Role scope"
OWNERS = "Cost-centre owner rules"
PERIODS = "Financial period consistency"
HIERARCHY = "Department hierarchy"
COUNTS = "Record counts against plan"
SETTINGS = "System settings and synthetic labelling"
CHART = "Chart of accounts"
PROJECTS = "Projects"
PROJECT_MASTER = "Project master data"
GRANTS = "Permission grants"
ONE_ROLE = "One role per user"
GL_EMPTY = "General ledger starts empty"
PARTY_CODES = "Party codes valid and unique"
PARTY_ATTRIBUTES = "Party company and currency"
BAR_PARTIES = "Bar parties and assignment"
ASSIGNMENTS = "Contractor assignments"
RATES = "Exchange rates equal the bar"

# Day 7 master-data checks run on the seeded employees, rule set, shares and categories (PASS)
DAY7_SEEDED_CHECKS = (
    "Employee master integrity",
    "Employee pay data",
    "Payroll rule set",
    "Allocation shares",
    "Expense categories",
)
# Day 7 integrity checks: real functions, NOT APPLICABLE on a fresh seed (no loans in the ledger, no
# claims, no payroll runs)
DAY7_INTEGRITY_CHECKS = (
    "Employee loans to ledger 1190",
    "Employee expenses payable to ledger 2240",
    "Payroll run journal ties",
    "Workforce journal traceability",
    "Workforce segregation of duties",
)
# Day 8 checks that run on the seed (PASS): statement mapping, bank accounts on the cash line and
# the budget fixture
DAY8_SEEDED_CHECKS = (
    "Statement mapping coverage",
    "Bank accounts on the cash at bank line",
    "Budget fixture",
)
# Day 8 integrity checks: real functions, NOT APPLICABLE on a fresh seed (no report runs, budgets,
# forecast versions or packs)
DAY8_INTEGRITY_CHECKS = (
    "Report runs hold no figures",
    "Reporting segregation of duties",
)
DAY9_SEEDED_CHECKS = (
    "Close controls per company",
    "Approval matrix covers every amount",
    "Approval matrix roles equal permission holders",
    "Segregation of duties conflicts",
    "Compliance occurrences for FY2026/27",
    "Day 9 workflow tables empty",
    "Audit log empty after the seed",
)
APPLICABLE_CHECKS = (
    ENTITY_RELATIONSHIPS,
    MISSING_REFERENCES,
    CURRENCIES,
    OWNERSHIP,
    ROLE_SCOPE,
    OWNERS,
    PERIODS,
    HIERARCHY,
    COUNTS,
    SETTINGS,
    CHART,
    PROJECTS,
    GRANTS,
    ONE_ROLE,
    GL_EMPTY,
    PARTY_CODES,
    PARTY_ATTRIBUTES,
    BAR_PARTIES,
    ASSIGNMENTS,
    RATES,
    "Bank accounts equal the plan",
    "Bank account GL links and currency",
    "Reconciliation rules",
    "Statement import mappings",
    "Exchange rate rules",
    "Synthetic demo rates equal the generator",
    PROJECT_MASTER,
    *DAY7_SEEDED_CHECKS,
    *DAY8_SEEDED_CHECKS,
    *DAY9_SEEDED_CHECKS,
)
# Day 4 integrity checks: real functions, NOT APPLICABLE on a fresh seed (no bank records)
DAY4_INTEGRITY_CHECKS = (
    "Bank statement and transaction integrity",
    "Bank journal traceability",
    "Reconciliation match integrity",
    "Opening balance journals",
)
# Day 5 integrity checks: real functions, NOT APPLICABLE on a fresh seed (no FX or treasury records)
DAY5_INTEGRITY_CHECKS = (
    "FX revaluation integrity",
    "Contract and milestone integrity",
    "FX transaction integrity",
    "Intercompany journals and 1300 / 2300 agreement",
    "Settlement bank accounts",
)
# Day 6 integrity checks: real functions, NOT APPLICABLE on a fresh seed (no Day 6 records, no
# ledger entry carrying a project); "Project allocation integrity" used to be a static placeholder
DAY6_INTEGRITY_CHECKS = (
    "Project allocation integrity",
    "Project budget integrity",
    "Project take-on integrity",
    "Retention release integrity",
    "WIP valuation integrity",
    "Project finance segregation of duties",
)
# Day 3 sub-ledger integrity checks: real functions, NOT APPLICABLE on a fresh seed (no documents)
SUBLEDGER_CHECKS = (
    "Payment allocation",
    "AP sub-ledger to control account 2100",
    "AR sub-ledger to control account 1100",
    "Retention held to control account 1110",
    "Document and journal traceability",
    "Timesheet hours identity",
    "Journal balancing",
)


@pytest.fixture(scope="module")
def seeded_template(tmp_path_factory) -> Path:
    """One migrated and seeded database file, built once and copied for each test."""
    path = tmp_path_factory.mktemp("quality") / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    finally:
        engine.dispose()
    return path


@pytest.fixture
def db_path(seeded_template, tmp_path) -> Path:
    return Path(shutil.copy(seeded_template, tmp_path / "work.sqlite3"))


@pytest.fixture
def seeded(db_path):
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    with SessionLocal(bind=engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def corrupt(seeded, db_path):
    """Run raw SQL with foreign keys and check constraints off, as a damaged database would."""

    def apply(*statements: str) -> None:
        connection = sqlite3.connect(db_path)
        try:
            connection.execute("PRAGMA foreign_keys=OFF")
            connection.execute("PRAGMA ignore_check_constraints=ON")
            for statement in statements:
                connection.execute(statement)
            connection.commit()
        finally:
            connection.close()
        seeded.rollback()

    return apply


def result_of(session, name: str) -> CheckResult:
    report = run_data_quality(session)
    (result,) = [r for r in report.results if r.name == name]
    return result


def assert_fails(session, name: str, *fragments: str) -> None:
    result = result_of(session, name)
    assert result.status == FAIL, f"{name} should FAIL but was {result.status}"
    assert result.failures
    for fragment in fragments:
        assert any(fragment in detail for detail in result.failures), (fragment, result.failures)
    assert run_data_quality(session).ok is False


def test_fresh_seed_passes_every_applicable_check(seeded):
    report = run_data_quality(seeded)
    assert report.ok
    statuses = {r.name: r.status for r in report.results if r.status != NOT_APPLICABLE}
    assert statuses == {name: PASS for name in APPLICABLE_CHECKS}
    assert all(r.checked > 0 and not r.failures for r in report.results if r.status == PASS)
    assert report.summary == "42 PASS, 0 FAIL, 30 NOT APPLICABLE"


def test_checks_without_data_are_not_applicable_never_pass(seeded):
    report = run_data_quality(seeded)
    not_applicable = {r.name: r for r in report.results if r.status == NOT_APPLICABLE}
    assert set(not_applicable) == {
        "Scenario completeness",
        *SUBLEDGER_CHECKS,
        *DAY4_INTEGRITY_CHECKS,
        *DAY5_INTEGRITY_CHECKS,
        *DAY6_INTEGRITY_CHECKS,
        *DAY7_INTEGRITY_CHECKS,
        *DAY8_INTEGRITY_CHECKS,
    }
    for name, reason in NOT_APPLICABLE_CHECKS:
        assert not_applicable[name].note == reason
        assert reason.startswith("no ")
        assert not_applicable[name].checked == 0
    assert all(
        not_applicable[name].checked == 0
        for name in (
            *SUBLEDGER_CHECKS,
            *DAY4_INTEGRITY_CHECKS,
            *DAY5_INTEGRITY_CHECKS,
            *DAY6_INTEGRITY_CHECKS,
            *DAY7_INTEGRITY_CHECKS,
            *DAY8_INTEGRITY_CHECKS,
        )
    )
    text_report = report.to_text()
    assert "NOT APPLICABLE" in text_report
    assert "no journal records exist at seed time" in text_report


def test_report_renders_failure_details(seeded, corrupt):
    corrupt("UPDATE financial_periods SET closed_at = NULL WHERE id = 1")
    report = run_data_quality(seeded)
    assert "FAIL" in report.to_text()
    markdown = report.to_markdown()
    assert "| FAIL | Financial period consistency |" in markdown
    assert "## Failures: Financial period consistency" in markdown
    assert "closed_at" in markdown


def test_long_failure_lists_are_truncated_in_the_rendering():
    failures = tuple(f"problem {n}" for n in range(30))
    report = DataQualityReport((CheckResult("Demo", FAIL, 30, failures),))
    assert "... and 10 more" in report.to_text()
    assert len(report.results[0].failures) == 30


def test_entity_relationships_fail_on_orphan_user_company(seeded, corrupt):
    corrupt("UPDATE users SET home_company_id = 999 WHERE id = 1")
    assert_fails(seeded, ENTITY_RELATIONSHIPS, "users.home_company_id")


def test_entity_relationships_fail_on_orphan_in_self_referencing_table(seeded, corrupt):
    corrupt("UPDATE departments SET parent_department_id = 999 WHERE code = 'FIN'")
    assert_fails(seeded, ENTITY_RELATIONSHIPS, "departments.parent_department_id")


def test_entity_relationships_fail_on_orphan_composite_link(seeded, corrupt):
    corrupt(
        "UPDATE role_permissions SET permission_id = 999 WHERE role_id = 1 AND permission_id = 1"
    )
    assert_fails(seeded, ENTITY_RELATIONSHIPS, "role_permissions.permission_id")


def test_missing_references_fail_for_user_without_role(seeded, corrupt):
    corrupt("DELETE FROM user_roles WHERE user_id = 1")
    assert_fails(seeded, MISSING_REFERENCES, "has no role assignment")


def test_missing_references_fail_for_role_without_permission(seeded, corrupt):
    corrupt("DELETE FROM role_permissions WHERE role_id = 1")
    assert_fails(seeded, MISSING_REFERENCES, "holds no permission")


def test_missing_references_fail_for_company_without_periods(seeded, corrupt):
    corrupt("DELETE FROM financial_periods WHERE company_id = 3")
    assert_fails(seeded, MISSING_REFERENCES, "MPME has no financial period")


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        ("UPDATE currencies SET minor_units = 9 WHERE code = 'USD'", "minor_units 9"),
        ("UPDATE currencies SET code = 'us' WHERE code = 'USD'", "'us'"),
        ("UPDATE companies SET functional_currency_code = 'XXX' WHERE code = 'MIEG'", "MIEG"),
    ],
)
def test_currency_check_fails_on_invalid_currency(seeded, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(seeded, CURRENCIES, fragment)


def test_ownership_fails_for_user_without_home_company(seeded, corrupt):
    corrupt("UPDATE users SET home_company_id = 999 WHERE username = 'sophie.hartley'")
    assert_fails(seeded, OWNERSHIP, "user sophie.hartley has no existing home company")


def test_ownership_fails_for_user_without_department(seeded, corrupt):
    corrupt("UPDATE users SET department_id = 999 WHERE username = 'sophie.hartley'")
    assert_fails(seeded, OWNERSHIP, "user sophie.hartley has no existing department")


def test_ownership_fails_for_cost_centre_without_company(seeded, corrupt):
    corrupt("UPDATE cost_centres SET company_id = 999 WHERE code = 'MCUK-FIN-100'")
    assert_fails(seeded, OWNERSHIP, "cost centre MCUK-FIN-100 belongs to no existing company")


def test_role_scope_fails_for_group_scope_on_entity_only_role(seeded, corrupt):
    corrupt(
        "UPDATE user_roles SET company_id = NULL WHERE user_id = "
        "(SELECT id FROM users WHERE username = 'alison.crowther')"
    )
    assert_fails(seeded, ROLE_SCOPE, "alison.crowther has group scope but FD does not allow it")


def test_role_scope_fails_for_assignment_to_missing_company(seeded, corrupt):
    corrupt(
        "UPDATE user_roles SET company_id = 999 WHERE user_id = "
        "(SELECT id FROM users WHERE username = 'alison.crowther')"
    )
    assert_fails(seeded, ROLE_SCOPE, "references a missing company")


def test_role_scope_fails_for_assignment_to_missing_role(seeded, corrupt):
    corrupt("UPDATE user_roles SET role_id = 999 WHERE user_id = 1")
    assert_fails(seeded, ROLE_SCOPE, "missing user or role")


@pytest.mark.parametrize(
    ("owner", "fragment"),
    [
        ("victoria.lane", "holds excluded role AUDITOR"),
        ("callum.reid", "holds excluded role EMPLOYEE"),
        ("anna.becker", "is from another company"),
    ],
)
def test_owner_check_fails_for_auditor_employee_or_other_company_owner(
    seeded, corrupt, owner, fragment
):
    corrupt(
        "UPDATE cost_centres SET owner_user_id = (SELECT id FROM users WHERE username = "
        f"'{owner}') WHERE code = 'MCUK-EXE-100'"
    )
    assert_fails(seeded, OWNERS, f"MCUK-EXE-100 owner {owner}")
    assert_fails(seeded, OWNERS, fragment)


def test_owner_check_fails_for_missing_owner(seeded, corrupt):
    corrupt("UPDATE cost_centres SET owner_user_id = 999 WHERE code = 'MCUK-EXE-100'")
    assert_fails(seeded, OWNERS, "owner does not exist")


def test_period_check_fails_for_missing_period(seeded, corrupt):
    corrupt(
        "DELETE FROM financial_periods "
        "WHERE company_id = 1 AND fiscal_year = 2026 AND period_number = 5"
    )
    assert_fails(
        seeded, PERIODS, "MCUK FY2026/27: expected periods 1-12, found 11", "gap or overlap"
    )


def test_period_check_fails_for_overlapping_periods(seeded, corrupt):
    corrupt(
        "UPDATE financial_periods SET start_date = '2026-12-15' "
        "WHERE company_id = 2 AND fiscal_year = 2026 AND period_number = 3"
    )
    assert_fails(seeded, PERIODS, "MIEG", "gap or overlap")


def test_period_check_fails_when_the_company_start_month_is_not_october(seeded, corrupt):
    corrupt("UPDATE companies SET fiscal_year_start_month = 1 WHERE id = 1")
    assert_fails(seeded, PERIODS, "MCUK: fiscal_year_start_month is 1, the bar requires 10")


def test_period_check_fails_on_a_consistent_rewrite_to_a_january_year(seeded, corrupt):
    """B-P2-5: company and periods rewritten together to a calendar year must not pass."""
    from app.demo_data.periods import MONTH_ABBREVIATIONS, month_bounds

    statements = ["UPDATE companies SET fiscal_year_start_month = 1 WHERE id = 1"]
    for fiscal_year in (2025, 2026, 2027):
        for number in range(1, 13):
            start, end = month_bounds(fiscal_year, number, 1)
            name = f"{MONTH_ABBREVIATIONS[start.month - 1]} {start.year}"
            statements.append(
                f"UPDATE financial_periods SET start_date = '{start}', end_date = '{end}', "
                f"name = '{name}' WHERE company_id = 1 AND fiscal_year = {fiscal_year} "
                f"AND period_number = {number}"
            )
    corrupt(*statements)
    assert_fails(seeded, PERIODS, "fiscal_year_start_month is 1", "not one month")


def test_period_check_fails_when_the_name_does_not_match_the_month(seeded, corrupt):
    """B-P2-4: a wrong label with correct dates must not pass."""
    corrupt(
        "UPDATE financial_periods SET name = 'Nov 2026' "
        "WHERE company_id = 2 AND fiscal_year = 2026 AND period_number = 1"
    )
    assert_fails(seeded, PERIODS, "MIEG Nov 2026: name does not match its month, expected Oct 2026")


def test_period_check_fails_for_wrong_status(seeded, corrupt):
    corrupt(
        "UPDATE financial_periods SET status = 'open' "
        "WHERE company_id = 1 AND fiscal_year = 2026 AND period_number = 3"
    )
    assert_fails(seeded, PERIODS, "MCUK Dec 2026: status open, expected future")


def test_period_check_fails_for_closed_period_without_closed_at(seeded, corrupt):
    corrupt(
        "UPDATE financial_periods SET closed_at = NULL "
        "WHERE company_id = 3 AND fiscal_year = 2025 AND period_number = 12"
    )
    assert_fails(seeded, PERIODS, "MPME Sep 2026", "closed_at")


def test_period_check_fails_when_no_open_period_contains_the_demo_date(seeded, corrupt):
    corrupt(
        "UPDATE financial_periods SET status = 'future' "
        "WHERE company_id = 1 AND fiscal_year = 2026 AND period_number = 2"
    )
    assert_fails(seeded, PERIODS, "MCUK: no open period contains demo date 2026-11-16")


def test_period_check_fails_when_demo_date_setting_is_missing(seeded, corrupt):
    corrupt("DELETE FROM system_settings WHERE key = 'demo.date'")
    assert_fails(seeded, PERIODS, "demo.date is missing")


def test_department_check_fails_for_reporting_line_cycle(seeded, corrupt):
    corrupt(
        "UPDATE departments SET parent_department_id = "
        "(SELECT id FROM departments WHERE code = 'FCT') WHERE code = 'FIN'"
    )
    assert_fails(seeded, HIERARCHY, "reporting-line cycle")


def test_department_check_fails_for_second_root(seeded, corrupt):
    corrupt("UPDATE departments SET parent_department_id = NULL WHERE code = 'HR'")
    assert_fails(seeded, HIERARCHY, "expected single root EXE, found roots ['EXE', 'HR']")


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "DELETE FROM cost_centres WHERE code = 'MPME-HSE-100'",
            "cost_centres: expected 39, found 38",
        ),
        ("DELETE FROM currencies WHERE code = 'USD'", "currencies: expected 4, found 3"),
        ("DELETE FROM user_roles WHERE user_id = 37", "user_roles: expected 37, found 36"),
    ],
)
def test_count_check_fails_when_a_table_differs_from_the_plan(seeded, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(seeded, COUNTS, fragment)


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        ("DELETE FROM system_settings WHERE key = 'group.name'", "group.name is missing"),
        (
            "UPDATE system_settings SET value = 'real' WHERE key = 'data.classification'",
            "synthetic",
        ),
        ("UPDATE system_settings SET value = 'day00' WHERE key = 'seed.version'", "seed.version"),
        ("UPDATE system_settings SET value = 'XYZ' WHERE key = 'group.reporting_currency'", "XYZ"),
        ("UPDATE users SET email = 'a.person@gmail.com' WHERE id = 1", "synthetic domain"),
        (
            "UPDATE companies SET registration_number = '08471236' WHERE id = 1",
            "labelled synthetic",
        ),
    ],
)
def test_settings_check_fails_on_missing_or_non_synthetic_data(
    seeded, corrupt, statement, fragment
):
    corrupt(statement)
    assert_fails(seeded, SETTINGS, fragment)


def test_corrupting_one_area_does_not_fail_unrelated_checks(seeded, corrupt):
    corrupt("UPDATE currencies SET minor_units = 9 WHERE code = 'USD'")
    report = run_data_quality(seeded)
    failing = {r.name for r in report.results if r.status == FAIL}
    assert failing == {CURRENCIES}


# ---------------------------------------------------------------------------------------------
# Day 2 checks: chart of accounts, projects, permission grants, one role per user, empty ledger.
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        ("UPDATE chart_of_accounts SET name = 'Bank' WHERE code = '1010'", "account 1010: name is"),
        (
            "UPDATE chart_of_accounts SET account_type = 'expense' WHERE code = '5100'",
            "account 5100: account_type is 'expense'",
        ),
        (
            "UPDATE chart_of_accounts SET normal_side = 'Cr' WHERE code = '1010'",
            "account 1010: normal_side is 'Cr', expected 'Dr'",
        ),
        (
            "UPDATE chart_of_accounts SET is_contra = 0 WHERE code = '1510'",
            "account 1510: is_contra is False, expected True",
        ),
        (
            "UPDATE chart_of_accounts SET is_contra = 1 WHERE code = '1010'",
            "account 1010: is_contra is True",
        ),
        (
            "UPDATE chart_of_accounts SET control_type = NULL WHERE code = '1100'",
            "account 1100: control_type is None, expected 'customer'",
        ),
        (
            "UPDATE chart_of_accounts SET control_type = 'customer' WHERE code = '2100'",
            "account 2100: control_type is 'customer', expected 'supplier'",
        ),
        (
            "UPDATE chart_of_accounts SET is_active = 0 WHERE code = '4000'",
            "account 4000: is_active is False, expected True",
        ),
        (
            "UPDATE chart_of_accounts SET description = 'tampered' WHERE code = '1100'",
            "account 1100: description is 'tampered'",
        ),
        (
            "UPDATE chart_of_accounts SET code = '1099' WHERE code = '1010'",
            "account 1010 is missing",
        ),
        ("DELETE FROM chart_of_accounts WHERE code = '7200'", "account 7200 is missing"),
        (
            "INSERT INTO chart_of_accounts (code, name, account_type, normal_side, is_contra, "
            "is_active) VALUES ('9999', 'Extra', 'expense', 'Dr', 0, 1)",
            "account 9999 is not in the bar chart of accounts",
        ),
    ],
)
def test_chart_of_accounts_check_fails_on_any_deviation(seeded, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(seeded, CHART, fragment)


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            # the Day 6 trigger refuses a client or manager of another company: clear them first
            "UPDATE projects SET client_customer_id = NULL, project_manager_user_id = NULL, "
            "company_id = 2 WHERE code = 'LCT'",
            "project LCT: company is 'MIEG', expected 'MCUK'",
        ),
        (
            "UPDATE projects SET currency_code = 'EUR' WHERE code = 'BTH'",
            "project BTH: currency_code is 'EUR', expected 'GBP'",
        ),
        (
            "UPDATE projects SET currency_code = 'GBP' WHERE code = 'CBE'",
            "project CBE: currency_code is 'GBP', expected None",
        ),
        ("UPDATE projects SET name = 'Other' WHERE code = 'MRD'", "project MRD: name is 'Other'"),
        (
            "UPDATE projects SET location = 'Leeds' WHERE code = 'MRD'",
            "project MRD: location is 'Leeds'",
        ),
        (
            "UPDATE projects SET project_type = 'Energy' WHERE code = 'MRD'",
            "project MRD: project_type is 'Energy'",
        ),
        (
            "UPDATE projects SET status = 'completed' WHERE code = 'RIC'",
            "project RIC: status is 'completed', expected 'active'",
        ),
        ("DELETE FROM projects WHERE code = 'ADA'", "project ADA is missing"),
        (
            "INSERT INTO projects (code, name, company_id, location, project_type, status) "
            "VALUES ('ZZZ', 'Extra project', 1, 'Leeds', 'Commercial', 'active')",
            "project ZZZ is not a bar project",
        ),
    ],
)
def test_projects_check_fails_on_any_deviation(seeded, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(seeded, PROJECTS, fragment)


def _role_id(code: str) -> str:
    return f"(SELECT id FROM roles WHERE code = '{code}')"


def _permission_id(code: str) -> str:
    return f"(SELECT id FROM permissions WHERE code = '{code}')"


@pytest.mark.parametrize(
    ("statements", "fragment"),
    [
        (  # a Day 2 grant moved to another role: the total count is unchanged
            (
                f"UPDATE role_permissions SET role_id = {_role_id('EMPLOYEE')} "
                f"WHERE role_id = {_role_id('FM')} "
                f"AND permission_id = {_permission_id('gl.journals.post')}",
            ),
            "role FM: missing grants ['gl.journals.post']",
        ),
        (  # AUDITOR gains a write permission
            (
                f"INSERT INTO role_permissions VALUES ({_role_id('AUDITOR')}, "
                f"{_permission_id('gl.journals.approve')})",
            ),
            "role AUDITOR: missing grants [], unexpected grants ['gl.journals.approve']",
        ),
        (  # a Day 1 grant swapped for another Day 1 grant: count unchanged
            (
                f"UPDATE role_permissions SET permission_id = {_permission_id('users.read')} "
                f"WHERE role_id = {_role_id('EMPLOYEE')} "
                f"AND permission_id = {_permission_id('currencies.read')}",
            ),
            "role EMPLOYEE: missing grants ['currencies.read'], unexpected grants ['users.read']",
        ),
        (
            ("UPDATE roles SET allows_group_scope = 1 WHERE code = 'FM'",),
            "role FM: allows_group_scope is True, expected False",
        ),
        (
            ("UPDATE roles SET allows_group_scope = 0 WHERE code = 'AUDITOR'",),
            "role AUDITOR: allows_group_scope is False, expected True",
        ),
        (
            ("UPDATE permissions SET module = 'projects' WHERE code = 'gl.ledger.read'",),
            "permission gl.ledger.read: module is 'projects'",
        ),
        (
            (
                "INSERT INTO permissions (code, module, description) "
                "VALUES ('gl.journals.delete', 'general_ledger', 'extra')",
            ),
            "permission gl.journals.delete is not in the catalogue",
        ),
        (
            (
                f"DELETE FROM role_permissions "
                f"WHERE permission_id = {_permission_id('projects.read')}",
                "DELETE FROM permissions WHERE code = 'projects.read'",
            ),
            "permission projects.read is missing",
        ),
        (
            ("UPDATE roles SET code = 'FM2' WHERE code = 'FM'",),
            "role FM is missing",
        ),
    ],
)
def test_permission_grants_check_fails_on_any_deviation(seeded, corrupt, statements, fragment):
    corrupt(*statements)
    assert_fails(seeded, GRANTS, fragment)


def test_a_moved_grant_is_invisible_to_the_count_check_but_not_to_the_grants_check(seeded, corrupt):
    corrupt(
        f"UPDATE role_permissions SET role_id = {_role_id('EMPLOYEE')} "
        f"WHERE role_id = {_role_id('FM')} "
        f"AND permission_id = {_permission_id('gl.journals.post')}"
    )
    assert result_of(seeded, COUNTS).status == PASS
    assert result_of(seeded, GRANTS).status == FAIL


def test_one_role_per_user_fails_for_a_second_assignment(seeded, corrupt):
    corrupt(
        "INSERT INTO user_roles (user_id, role_id, company_id, valid_from) "
        f"SELECT 1, {_role_id('EMPLOYEE')}, 1, '2025-01-01'"
    )
    assert_fails(seeded, ONE_ROLE, "holds 2 role assignments, expected exactly 1")


def test_one_role_per_user_fails_for_a_user_without_a_role(seeded, corrupt):
    corrupt("DELETE FROM user_roles WHERE user_id = 5")
    assert_fails(seeded, ONE_ROLE, "holds 0 role assignments, expected exactly 1")


_JOURNAL_HEADER = (
    "INSERT INTO journal_headers (company_id, journal_type, source, gl_date, period_id, "
    "description, currency_code, status, total_debit_minor, total_credit_minor, "
    "prepared_by_user_id, prepared_at, created_at, updated_at) VALUES (1, 'accrual', 'manual', "
    "'2026-11-10', (SELECT id FROM financial_periods WHERE company_id = 1 "
    "AND start_date <= '2026-11-10' AND end_date >= '2026-11-10'), "
    "'stray', 'GBP', 'draft', 100, 100, 1, '2026-11-10', '2026-11-10', "
    "'2026-11-10')"
)
_JOURNAL_LINE = (
    "INSERT INTO journal_lines (journal_id, line_number, account_id, side, currency_code, "
    "transaction_amount_minor, exchange_rate, functional_amount_minor) "
    "VALUES (1, 1, 1, 'Dr', 'GBP', 100, '1.0000', 100)"
)
_JOURNAL_APPROVED = (
    "UPDATE journal_headers SET status = 'pending_approval'",
    "UPDATE journal_headers SET status = 'approved', approved_by_user_id = 2",
)
_LEDGER_ENTRY = (
    "INSERT INTO ledger_entries (company_id, journal_id, journal_line_id, account_id, period_id, "
    "gl_date, debit_minor, credit_minor, currency_code, transaction_currency_code, "
    "transaction_amount_minor, posted_at) VALUES (1, 1, 1, 1, (SELECT id FROM financial_periods "
    "WHERE company_id = 1 AND start_date <= '2026-11-10' AND end_date >= '2026-11-10'), "
    "'2026-11-10', 100, 0, 'GBP', 'GBP', 100, '2026-11-10')"
)
_JOURNAL_SEQUENCE = (
    "INSERT INTO journal_sequences (company_id, series, year, month, last_number) "
    "VALUES (1, 'MJ', 2026, 11, 1)"
)


@pytest.mark.parametrize(
    ("statements", "fragments"),
    [
        ((_JOURNAL_HEADER,), ("journal_headers holds 1 row(s)",)),
        (
            (_JOURNAL_HEADER, _JOURNAL_LINE),
            ("journal_headers holds 1 row(s)", "journal_lines holds 1 row(s)"),
        ),
        (
            # A ledger entry is only accepted while its journal is approved (Day 3 trigger).
            (_JOURNAL_HEADER, _JOURNAL_LINE, *_JOURNAL_APPROVED, _LEDGER_ENTRY),
            ("ledger_entries holds 1 row(s); the ledger must start empty",),
        ),
        ((_JOURNAL_SEQUENCE,), ("journal_sequences holds 1 row(s)",)),
    ],
)
def test_general_ledger_empty_check_fails_when_any_journal_data_exists(
    seeded, corrupt, statements, fragments
):
    corrupt(*statements)
    assert_fails(seeded, GL_EMPTY, *fragments)
    assert result_of(seeded, COUNTS).status == FAIL  # the plan counts also see it


def test_corrupting_the_chart_fails_only_the_chart_and_count_checks(seeded, corrupt):
    corrupt("UPDATE chart_of_accounts SET name = 'Changed' WHERE code = '4000'")
    failing = {r.name for r in run_data_quality(seeded).results if r.status == FAIL}
    assert failing == {CHART}
