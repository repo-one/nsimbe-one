"""Day 9 data-quality checks (validation_day9): close controls with resolvable bindings, approval
matrix bands without a gap, matrix roles equal to the permission holders, zero unmitigated
segregation-of-duties conflicts, compliance occurrences for FY2026/27, and the Day 9 workflow
tables and audit_logs empty after the seed. All seven PASS on the seed.

Each check is shown to FAIL on a hand-made corruption applied the way a damaged database would
allow (no triggers, no foreign keys, no checks). The values are the test's own, not bar figures.
"""

import shutil
import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, create_db_engine
from app.demo_data import validation_day9
from app.demo_data.seed import ALEMBIC_INI, run_seed
from app.demo_data.validation import (
    DAY9_WORKFLOW_TABLES,
    FAIL,
    PASS,
    run_data_quality,
)
from app.demo_data.validation_day9 import DAY9_CHECKS
from tests.test_seed_day9 import DEMO_DATE, DEMO_PASSWORD

CONTROLS = "Close controls per company"
BANDS = "Approval matrix covers every amount"
ROLES = "Approval matrix roles equal permission holders"
SOD = "Segregation of duties conflicts"
COMPLIANCE = "Compliance occurrences for FY2026/27"
WORKFLOW = "Day 9 workflow tables empty"
AUDIT = "Audit log empty after the seed"
ALL_CHECKS = (CONTROLS, BANDS, ROLES, SOD, COMPLIANCE, WORKFLOW, AUDIT)

COMPANY = "(SELECT id FROM companies WHERE code = '{code}')"
ROLE = "(SELECT id FROM roles WHERE code = '{code}')"
PERMISSION = "(SELECT id FROM permissions WHERE code = '{code}')"


def company(code: str) -> str:
    return COMPANY.format(code=code)


def drop_grant(role: str, permission: str) -> str:
    return (
        f"DELETE FROM role_permissions WHERE role_id = {ROLE.format(code=role)} "
        f"AND permission_id = {PERMISSION.format(code=permission)}"
    )


def add_grant(role: str, permission: str) -> str:
    return (
        "INSERT INTO role_permissions (role_id, permission_id) VALUES "
        f"({ROLE.format(code=role)}, {PERMISSION.format(code=permission)})"
    )


def control(code: str, company_code: str = "MCUK") -> str:
    return f"company_id = {company(company_code)} AND code = '{code}'"


def band(company_code: str, document_type: str, minimum: int) -> str:
    return (
        f"company_id = {company(company_code)} AND document_type = '{document_type}' "
        f"AND min_amount_minor = {minimum}"
    )


def _drop_triggers(connection: sqlite3.Connection) -> None:
    for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='trigger'"):
        connection.execute(f'DROP TRIGGER "{name}"')


@pytest.fixture(scope="module")
def fresh_template(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("quality_day9") / "template.sqlite3"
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
def db(fresh_template, tmp_path):
    path = Path(shutil.copy(fresh_template, tmp_path / "work.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with SessionLocal(bind=engine) as opened:
        yield path, opened
    engine.dispose()


@pytest.fixture
def session(db):
    return db[1]


@pytest.fixture
def corrupt(db):
    """Run raw SQL as a damaged database would allow: no triggers, no foreign keys, no checks."""
    path, opened = db

    def apply(*statements: str) -> None:
        connection = sqlite3.connect(path)
        try:
            connection.execute("PRAGMA foreign_keys=OFF")
            connection.execute("PRAGMA ignore_check_constraints=ON")
            _drop_triggers(connection)
            for statement in statements:
                connection.execute(statement)
            connection.commit()
        finally:
            connection.close()
        opened.rollback()

    return apply


def result_of(session: Session, name: str):
    (result,) = [r for r in run_data_quality(session).results if r.name == name]
    return result


def assert_fails(session: Session, name: str, *fragments: str) -> None:
    result = result_of(session, name)
    assert result.status == FAIL, f"{name} should FAIL but was {result.status}: {result.note}"
    for fragment in fragments:
        assert any(fragment in detail for detail in result.failures), (fragment, result.failures)
    assert run_data_quality(session).ok is False


def insert_row(connection_path: Path, table: str) -> str:
    """An INSERT for `table` that fills every NOT NULL column without a default (checks off)."""
    connection = sqlite3.connect(connection_path)
    try:
        columns = connection.execute(f'PRAGMA table_info("{table}")').fetchall()
    finally:
        connection.close()
    names, values = [], []
    for _cid, name, kind, notnull, default, primary in columns:
        if primary or (not notnull) or default is not None:
            continue
        names.append(f'"{name}"')
        kind = kind.upper()
        if "INT" in kind or "BOOL" in kind:
            values.append("1")
        elif "DATE" in kind or "TIME" in kind:
            values.append("'2026-11-02 09:00:00'")
        else:
            values.append("'x'")
    return f'INSERT INTO "{table}" ({", ".join(names)}) VALUES ({", ".join(values)})'


# --- registration and the fresh seed -----------------------------------------


def test_day9_checks_are_registered_once_each():
    assert [check.__name__ for check in DAY9_CHECKS] == [
        "check_close_controls",
        "check_approval_matrix_bands",
        "check_approval_matrix_roles",
        "check_sod_conflicts",
        "check_compliance_occurrences",
        "check_day9_workflow_empty",
        "check_audit_log_empty",
    ]


def test_all_seven_checks_pass_on_the_fresh_seed_with_detail(session):
    report = run_data_quality(session)
    results = {r.name: r for r in report.results}
    for name in ALL_CHECKS:
        assert results[name].status == PASS, (name, results[name].failures)
    assert results[CONTROLS].checked == 27  # 3 companies x CC1..CC9
    assert results[BANDS].checked == 39 and results[ROLES].checked == 39  # 3 x 13 document types
    assert results[SOD].checked == 17
    assert results[COMPLIANCE].checked == 11
    assert results[WORKFLOW].checked == len(DAY9_WORKFLOW_TABLES) == 10
    assert results[AUDIT].checked == 1
    assert report.summary == "42 PASS, 0 FAIL, 30 NOT APPLICABLE"
    assert report.ok


def test_the_expense_claim_fail_closed_exception_is_named_in_the_note(session):
    note = result_of(session, BANDS).note
    assert "expense_claim_finance" in note and "fails closed" in note
    assert "period_close" not in note and "manual_journal" not in note


def test_the_fresh_seed_report_text_lists_the_day9_checks(session):
    text_report = run_data_quality(session).to_text()
    for name in ALL_CHECKS:
        assert name in text_report


# --- 1 close controls -----------------------------------------


@pytest.mark.parametrize("code", ["MCUK", "MIEG", "MPME"])
def test_controls_fail_when_a_close_control_is_missing(session, corrupt, code):
    corrupt(f"DELETE FROM control_register WHERE {control('CC5', code)}")
    assert_fails(session, CONTROLS, f"{code}: active close controls")


def test_controls_fail_when_a_close_control_is_inactive(session, corrupt):
    corrupt(f"UPDATE control_register SET is_active = 0 WHERE {control('CC9')}")
    assert_fails(session, CONTROLS, "MCUK: active close controls")


def test_controls_fail_on_a_tenth_active_close_control(session, corrupt):
    corrupt(
        "INSERT INTO control_register (company_id, code, name, pass_condition, control_type, "
        "category, evaluator, parameters, owner_role_code, frequency, risk, sort_order, "
        f"is_active, created_at) SELECT company_id, 'CC10', name, pass_condition, control_type, "
        "category, evaluator, parameters, owner_role_code, frequency, risk, 99, 1, created_at "
        f"FROM control_register WHERE {control('CC9')}"
    )
    assert_fails(session, CONTROLS, "CC10")


def test_controls_fail_when_the_order_is_not_cc1_to_cc9(session, corrupt):
    corrupt(
        f"UPDATE control_register SET sort_order = 50 WHERE {control('CC1')}",
    )
    assert_fails(session, CONTROLS, "MCUK: active close controls")


def test_controls_fail_on_an_unknown_evaluator(session, corrupt):
    corrupt(f"UPDATE control_register SET evaluator = 'no_such' WHERE {control('CC4', 'MIEG')}")
    assert_fails(session, CONTROLS, "MIEG CC4: evaluator 'no_such' does not exist")


def test_controls_fail_when_a_close_control_is_not_automated(session, corrupt):
    corrupt(
        "UPDATE control_register SET control_type = 'manual', evaluator = NULL "
        f"WHERE {control('CC1', 'MPME')}"
    )
    assert_fails(session, CONTROLS, "MPME CC1: is not an automated control")


def test_controls_fail_when_a_bank_binding_names_another_companys_account(session, corrupt):
    corrupt(
        'UPDATE control_register SET parameters = \'{"bank_account": "BA-UK-GBP-01"}\' '
        f"WHERE {control('CC2', 'MIEG')}"
    )
    assert_fails(session, CONTROLS, "MIEG CC2: bank account 'BA-UK-GBP-01' is not a bank account")


def test_controls_fail_when_a_bank_binding_does_not_exist(session, corrupt):
    corrupt(
        'UPDATE control_register SET parameters = \'{"bank_account": "BA-NONE"}\' '
        f"WHERE {control('CC3')}"
    )
    assert_fails(session, CONTROLS, "MCUK CC3: bank account 'BA-NONE'")


def test_controls_fail_when_the_operating_account_is_unbound(session, corrupt):
    corrupt(f"UPDATE control_register SET parameters = '{{}}' WHERE {control('CC2', 'MPME')}")
    assert_fails(session, CONTROLS, "MPME CC2: no bank account bound")


def test_controls_fail_when_the_foreign_account_is_unbound_but_exists(session, corrupt):
    corrupt(f"UPDATE control_register SET parameters = '{{}}' WHERE {control('CC3')}")
    assert_fails(session, CONTROLS, "MCUK CC3: no bank account bound")


@pytest.mark.parametrize("code", ["CC4", "CC5", "CC8"])
def test_controls_fail_when_an_account_binding_is_not_in_the_chart(session, corrupt, code):
    corrupt(
        f'UPDATE control_register SET parameters = \'{{"account": "9999"}}\' WHERE {control(code)}'
    )
    assert_fails(session, CONTROLS, f"MCUK {code}: account '9999'")


def test_controls_fail_when_the_parameters_are_not_json(session, corrupt):
    corrupt(f"UPDATE control_register SET parameters = 'not json' WHERE {control('CC8')}")
    assert_fails(session, CONTROLS, "MCUK CC8: account None")


# --- 2 approval matrix bands -----------------------------------------


def test_bands_fail_when_a_document_type_has_no_bands(session, corrupt):
    corrupt(
        f"DELETE FROM approval_matrix WHERE company_id = {company('MIEG')} "
        "AND document_type = 'ap_invoice'"
    )
    assert_fails(session, BANDS, "MIEG ap_invoice: no bands")


def test_bands_fail_when_the_upper_band_is_missing(session, corrupt):
    corrupt(
        f"DELETE FROM approval_matrix WHERE company_id = {company('MCUK')} "
        "AND document_type = 'manual_journal' AND max_amount_minor IS NULL"
    )
    assert_fails(session, BANDS, "MCUK manual_journal: last band stops at")


def test_bands_fail_on_a_gap_between_bands(session, corrupt):
    corrupt(
        f"UPDATE approval_matrix SET min_amount_minor = min_amount_minor + 5 "
        f"WHERE company_id = {company('MPME')} AND document_type = 'ar_receipt' "
        "AND max_amount_minor IS NULL"
    )
    assert_fails(session, BANDS, "MPME ar_receipt: gap or overlap")


def test_bands_fail_on_an_overlap_between_bands(session, corrupt):
    corrupt(
        f"UPDATE approval_matrix SET min_amount_minor = 10 WHERE company_id = {company('MCUK')} "
        "AND document_type = 'payroll_run' AND max_amount_minor IS NULL"
    )
    assert_fails(session, BANDS, "MCUK payroll_run: gap or overlap")


def test_bands_fail_when_the_first_band_does_not_start_at_zero(session, corrupt):
    where = band("MCUK", "bank_adjustment", 0)
    corrupt(f"UPDATE approval_matrix SET min_amount_minor = 1 WHERE {where}")
    assert_fails(session, BANDS, "MCUK bank_adjustment: first band starts at 1, not 0")


def test_bands_fail_when_a_band_follows_an_open_ended_band(session, corrupt):
    where = band("MCUK", "fx_revaluation", 0)
    corrupt(f"UPDATE approval_matrix SET max_amount_minor = NULL WHERE {where}")
    assert_fails(session, BANDS, "MCUK fx_revaluation: a band follows an open-ended band")


def test_bands_fail_when_a_single_band_stops_short(session, corrupt):
    corrupt(
        f"UPDATE approval_matrix SET max_amount_minor = 5 WHERE {band('MCUK', 'period_close', 0)}"
    )
    assert_fails(session, BANDS, "MCUK period_close: last band stops at 5")


def test_bands_fail_on_an_unknown_document_type(session, corrupt):
    corrupt(
        "INSERT INTO approval_matrix (company_id, document_type, min_amount_minor, "
        "max_amount_minor, approver_roles, note, created_at) VALUES "
        f"({company('MCUK')}, 'made_up', 0, NULL, '[\"FD\"]', 'x', '2026-11-02 09:00:00')"
    )
    assert_fails(session, BANDS, "unknown document type 'made_up'")


def test_the_fail_closed_exception_ends_when_a_finance_director_may_approve_claims(
    session, corrupt
):
    corrupt(add_grant("FD", "expenses.finance.approve"))
    assert_fails(session, BANDS, "expense_claim_finance: last band stops at")


def test_a_missing_company_bands_fail_every_document_type(session, corrupt):
    corrupt(f"DELETE FROM approval_matrix WHERE company_id = {company('MPME')}")
    result = result_of(session, BANDS)
    assert result.status == FAIL and len(result.failures) == 13


# --- 3 approval matrix roles -----------------------------------------


def test_roles_fail_when_a_lower_band_has_an_extra_role(session, corrupt):
    corrupt(
        'UPDATE approval_matrix SET approver_roles = \'["GROUP_FD", "FD", "FC", "FM"]\' '
        f"WHERE {band('MCUK', 'period_close', 0)}"
    )
    assert_fails(session, ROLES, "MCUK period_close: lower band roles")


def test_roles_fail_when_a_lower_band_misses_a_role(session, corrupt):
    corrupt(
        "UPDATE approval_matrix SET approver_roles = '[\"GROUP_FD\"]' "
        f"WHERE {band('MIEG', 'period_reopen', 0)}"
    )
    assert_fails(session, ROLES, "MIEG period_reopen: lower band roles")


def test_roles_fail_when_a_grant_is_removed_from_a_permission_holder(session, corrupt):
    corrupt(drop_grant("FC", "periods.close"))
    result = result_of(session, ROLES)
    assert result.status == FAIL
    assert {f.split(":")[0] for f in result.failures} == {
        "MCUK period_close",
        "MIEG period_close",
        "MPME period_close",
    }


def test_roles_fail_when_a_grant_is_added_to_a_role(session, corrupt):
    corrupt(add_grant("FM", "gl.journals.approve"))
    assert_fails(session, ROLES, "manual_journal: lower band roles")


def test_roles_fail_when_an_upper_band_names_a_role_that_is_not_fd_or_group_fd(session, corrupt):
    corrupt(
        'UPDATE approval_matrix SET approver_roles = \'["FD", "FC"]\' '
        f"WHERE company_id = {company('MCUK')} AND document_type = 'ap_invoice' "
        "AND max_amount_minor IS NULL"
    )
    assert_fails(session, ROLES, "MCUK ap_invoice: upper band roles")


def test_roles_fail_when_an_upper_band_names_a_role_that_does_not_hold_the_permission(
    session, corrupt
):
    corrupt(drop_grant("GROUP_FD", "ar.invoices.approve"))
    assert_fails(session, ROLES, "ar_invoice")


def test_roles_fail_when_the_roles_are_not_json(session, corrupt):
    corrupt(
        f"UPDATE approval_matrix SET approver_roles = 'nope' WHERE {band('MCUK', 'payroll_run', 0)}"
    )
    assert_fails(session, ROLES, "MCUK payroll_run: approver roles are not JSON")


# --- 4 segregation of duties -----------------------------------------


def test_sod_fails_when_no_rules_exist(session, corrupt):
    corrupt("DELETE FROM sod_rules")
    assert_fails(session, SOD, "no segregation-of-duties rules")


def test_sod_fails_when_a_rule_names_a_permission_that_does_not_exist(session, corrupt):
    corrupt("UPDATE sod_rules SET permission_b = 'no.such.permission' WHERE id = 1")
    assert_fails(session, SOD, "'no.such.permission' does not exist")


def test_sod_fails_on_an_unmitigated_conflict(session, corrupt):
    corrupt(
        "UPDATE sod_rules SET mitigation_document_check = NULL "
        "WHERE code = 'SOD-JOURNAL-PREPARE-PERIOD-CLOSE'"
    )
    assert_fails(session, SOD, "unmitigated conflict", "SOD-JOURNAL-PREPARE-PERIOD-CLOSE")


def test_sod_fails_when_the_named_document_check_does_not_exist(session, corrupt):
    corrupt(
        "UPDATE sod_rules SET mitigation_document_check = 'no_such_check' "
        "WHERE code = 'SOD-JOURNAL-PREPARE-PERIOD-CLOSE'"
    )
    assert_fails(session, SOD, "SOD-JOURNAL-PREPARE-PERIOD-CLOSE")


def test_sod_fails_when_a_grant_creates_a_new_conflict(session, corrupt):
    corrupt(add_grant("SYS_ADMIN", "payroll.approve"))
    assert_fails(session, SOD, "payroll.approve")


# --- 5 compliance -----------------------------------------


def test_compliance_fails_when_an_obligation_has_no_occurrences(session, corrupt):
    corrupt(
        "DELETE FROM compliance_calendar WHERE obligation_id = "
        f"(SELECT id FROM compliance_obligations WHERE code = 'CT600' AND company_id = "
        f"{company('MCUK')})"
    )
    assert_fails(session, COMPLIANCE, "obligation CT600", "no occurrences for FY2026/27")


def test_compliance_fails_when_there_are_no_obligations(session, corrupt):
    corrupt("DELETE FROM compliance_calendar", "DELETE FROM compliance_obligations")
    assert_fails(session, COMPLIANCE, "no compliance obligations are seeded")


def test_compliance_fails_when_an_occurrence_is_due_before_the_financial_year(session, corrupt):
    corrupt("UPDATE compliance_calendar SET due_date = '2026-09-30' WHERE id = 1")
    assert_fails(session, COMPLIANCE, "before FY2026/27")


def test_compliance_fails_when_no_occurrence_falls_due_inside_the_year(session, corrupt):
    corrupt(
        "UPDATE compliance_calendar SET due_date = '2028-01-01' WHERE obligation_id = "
        "(SELECT id FROM compliance_obligations WHERE code = 'UAE_VAT')"
    )
    assert_fails(session, COMPLIANCE, "obligation UAE_VAT", "no occurrence falls due inside")


def test_compliance_fails_when_an_occurrence_belongs_to_another_company(session, corrupt):
    corrupt(f"UPDATE compliance_calendar SET company_id = {company('MIEG')} WHERE id = 1")
    assert_fails(session, COMPLIANCE, "is another company's")


# --- 6 and 7 empty after the seed -----------------------------------------


@pytest.mark.parametrize("table", DAY9_WORKFLOW_TABLES)
def test_workflow_fails_when_a_day9_workflow_table_holds_a_row(db, session, corrupt, table):
    path, _opened = db
    corrupt(insert_row(path, table))
    assert_fails(session, WORKFLOW, f"{table}: 1 rows after the seed")


def test_audit_log_fails_when_it_holds_a_row(db, session, corrupt):
    path, _opened = db
    corrupt(insert_row(path, "audit_logs"))
    assert_fails(session, AUDIT, "audit_logs holds 1 rows after the seed")
    assert result_of(session, WORKFLOW).status == PASS


def test_the_checks_are_module_functions_that_run_on_any_database(session):
    for check in validation_day9.DAY9_CHECKS:
        assert check(session).status == PASS, check.__name__
    assert session.scalar(text("SELECT count(*) FROM audit_logs")) == 0
