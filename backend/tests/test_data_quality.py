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
    assert report.summary == "10 PASS, 0 FAIL, 5 NOT APPLICABLE"


def test_checks_without_day_one_data_are_not_applicable_never_pass(seeded):
    report = run_data_quality(seeded)
    not_applicable = {r.name: r for r in report.results if r.status == NOT_APPLICABLE}
    assert set(not_applicable) == {
        "Journal balancing",
        "Payment allocation",
        "Scenario completeness",
        "Bank transaction integrity",
        "Project allocation integrity",
    }
    for name, reason in NOT_APPLICABLE_CHECKS:
        assert not_applicable[name].note == reason
        assert reason.startswith("no ") and " exist before Day " in reason
        assert not_applicable[name].checked == 0
    text_report = report.to_text()
    assert "NOT APPLICABLE" in text_report
    assert "no journal records exist before Day 2" in text_report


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


def test_period_check_fails_when_period_one_is_not_in_the_start_month(seeded, corrupt):
    corrupt("UPDATE companies SET fiscal_year_start_month = 1 WHERE id = 1")
    assert_fails(seeded, PERIODS, "MCUK Oct 2026: dates 2026-10-01..2026-10-31 not one month")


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
