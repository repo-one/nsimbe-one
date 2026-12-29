"""Day 8 data-quality checks: statement mapping coverage, bank accounts on the cash at bank line and
the budget fixture (PASS on the seed), and the report-run and reporting segregation-of-duties checks
(NOT APPLICABLE on the seed, never PASS on empty data).

A seeded database is given a small clean Day 8 world (a budget and a forecast version approved by
someone other than their preparer, a pack issued by someone other than its preparer, report runs
that carry parameters and a fingerprint only) so that every check is shown to PASS on clean data.
Each check is then shown to FAIL on a hand-made corruption applied the way a damaged database would
allow (no triggers, no foreign keys, no checks). The figures are the test's own, not bar figures.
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
from app.demo_data import validation_day8
from app.demo_data.seed import ALEMBIC_INI, run_seed
from app.demo_data.validation import FAIL, NOT_APPLICABLE, PASS, run_data_quality
from app.demo_data.validation_day8 import DAY8_CHECKS
from tests.test_seed_day8 import DEMO_DATE, DEMO_PASSWORD

MAPPING = "Statement mapping coverage"
CASH_LINE = "Bank accounts on the cash at bank line"
FIXTURE = "Budget fixture"
RUNS = "Report runs hold no figures"
SOD = "Reporting segregation of duties"
SEED_CHECKS = (MAPPING, CASH_LINE, FIXTURE)
INTEGRITY_CHECKS = (RUNS, SOD)

STAMP = "2026-11-02 09:00:00"
MCUK = "(SELECT id FROM companies WHERE code = 'MCUK')"
MIEG = "(SELECT id FROM companies WHERE code = 'MIEG')"
OCTOBER = (
    "(SELECT p.id FROM financial_periods p WHERE p.company_id = {company} "
    "AND p.end_date = '2026-10-31')"
)
NOVEMBER = (
    "(SELECT p.id FROM financial_periods p WHERE p.company_id = {company} "
    "AND p.end_date = '2026-11-30')"
)


def user(name: str) -> str:
    return f"(SELECT id FROM users WHERE username = '{name}')"


def account(code: str) -> str:
    return f"(SELECT id FROM chart_of_accounts WHERE code = '{code}')"


def definition(code: str) -> str:
    return f"(SELECT id FROM report_definitions WHERE code = '{code}')"


def budget_sql(code, preparer, approver, status="approved", company=MCUK, year=2026) -> str:
    approver_sql = user(approver) if approver else "NULL"
    approved_at = f"'{STAMP}'" if approver else "NULL"
    return (
        "INSERT INTO budgets (company_id, fiscal_year, code, name, status, prepared_by_user_id, "
        "prepared_at, approved_by_user_id, approved_at, created_at, updated_at) VALUES "
        f"({company}, {year}, '{code}', 'Test', '{status}', {user(preparer)}, '{STAMP}', "
        f"{approver_sql}, {approved_at}, '{STAMP}', '{STAMP}')"
    )


def forecast_sql(code, preparer, approver, status="approved") -> str:
    approver_sql = user(approver) if approver else "NULL"
    approved_at = f"'{STAMP}'" if approver else "NULL"
    return (
        "INSERT INTO forecast_versions (company_id, fiscal_year, code, name, base_budget_id, "
        "actuals_through_period_id, status, prepared_by_user_id, prepared_at, approved_by_user_id, "
        "approved_at, created_at, updated_at) VALUES "
        f"({MCUK}, 2026, '{code}', 'Test', (SELECT id FROM budgets ORDER BY id LIMIT 1), "
        f"{OCTOBER.format(company=MCUK)}, '{status}', {user(preparer)}, '{STAMP}', "
        f"{approver_sql}, {approved_at}, '{STAMP}', '{STAMP}')"
    )


def pack_sql(preparer, issuer, status="issued", fingerprint="'12:345:6789'", period=None) -> str:
    period = period or OCTOBER.format(company=MCUK)
    issuer_sql = user(issuer) if issuer else "NULL"
    issued_at = f"'{STAMP}'" if issuer else "NULL"
    return (
        "INSERT INTO management_accounts (company_id, period_id, status, prepared_by_user_id, "
        "prepared_at, issued_by_user_id, issued_at, issued_fingerprint, created_at, updated_at) "
        f"VALUES ({MCUK}, {period}, '{status}', {user(preparer)}, '{STAMP}', {issuer_sql}, "
        f"{issued_at}, {fingerprint}, '{STAMP}', '{STAMP}')"
    )


def run_sql(
    kind="trial-balance",
    parameters='\'{"date_to": "2026-10-31"}\'',
    fingerprint="'12:345:6789'",
    pack=None,
    company=MCUK,
) -> str:
    return (
        "INSERT INTO report_runs (company_id, kind, parameters, format, ledger_fingerprint, "
        "management_account_id, generated_by_user_id, generated_at) VALUES "
        f"({company}, '{kind}', {parameters}, 'csv', {fingerprint}, {pack or 'NULL'}, "
        f"{user('samuel.fenwick')}, '{STAMP}')"
    )


def _drop_triggers(connection: sqlite3.Connection) -> None:
    for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='trigger'"):
        connection.execute(f'DROP TRIGGER "{name}"')


def build_clean_world(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys=OFF")
        _drop_triggers(connection)
        for statement in (
            budget_sql("BUD-OK", "james.holloway", "alison.crowther"),
            forecast_sql("FC-OK", "james.holloway", "alison.crowther"),
            pack_sql("james.holloway", "alison.crowther"),
            run_sql(),
            run_sql(kind="pack", pack="(SELECT id FROM management_accounts LIMIT 1)"),
        ):
            connection.execute(statement)
        connection.commit()
    finally:
        connection.close()


def _template(tmp_path_factory, name: str, build=None) -> Path:
    path = tmp_path_factory.mktemp(name) / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    finally:
        engine.dispose()
    if build is not None:
        build(path)
    return path


@pytest.fixture(scope="module")
def fresh_template(tmp_path_factory) -> Path:
    return _template(tmp_path_factory, "quality_day8_fresh")


@pytest.fixture(scope="module")
def world_template(tmp_path_factory) -> Path:
    return _template(tmp_path_factory, "quality_day8_world", build_clean_world)


def _open(template: Path, tmp_path: Path):
    path = Path(shutil.copy(template, tmp_path / "work.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with SessionLocal(bind=engine) as opened:
        yield path, opened
    engine.dispose()


@pytest.fixture
def fresh(fresh_template, tmp_path):
    yield from (opened for _path, opened in _open(fresh_template, tmp_path))


@pytest.fixture
def db(world_template, tmp_path):
    yield from _open(world_template, tmp_path)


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


# --- registration and the fresh seed -----------------------------------------


def test_day8_checks_are_registered_once_each():
    assert [check.__name__ for check in DAY8_CHECKS] == [
        "check_statement_mapping_coverage",
        "check_bank_accounts_in_cash_line",
        "check_report_runs",
        "check_day8_workflow",
        "check_budget_fixture",
    ]


def test_the_seeded_checks_pass_on_the_fresh_seed(fresh):
    results = {r.name: r for r in run_data_quality(fresh).results}
    for name in SEED_CHECKS:
        assert results[name].status == PASS and results[name].checked > 0, name
    assert results[MAPPING].checked == 46  # every chart account
    assert results[CASH_LINE].checked == 15  # every bank account
    assert results[FIXTURE].checked == 156  # every fixture row


def test_integrity_checks_are_not_applicable_on_the_fresh_seed_never_pass(fresh):
    results = {r.name: r for r in run_data_quality(fresh).results}
    for name in INTEGRITY_CHECKS:
        assert results[name].status == NOT_APPLICABLE and results[name].checked == 0, name
        assert results[name].note.startswith("no ")
    assert run_data_quality(fresh).ok


def test_every_check_passes_on_the_clean_day8_world(session):
    results = {r.name: r for r in run_data_quality(session).results}
    for name in (*SEED_CHECKS, *INTEGRITY_CHECKS):
        assert results[name].status == PASS, (name, results[name].failures)
    assert results[RUNS].checked == 2 and results[SOD].checked == 3
    # the seed's own record-count check rightly notices the added workflow rows
    failing = {r.name for r in results.values() if r.status == FAIL}
    assert failing == {"Record counts against plan"}


# --- 1 mapping coverage -----------------------------------------


def test_mapping_fails_when_an_account_is_unmapped(session, corrupt):
    corrupt(
        f"DELETE FROM report_line_accounts WHERE account_id = {account('6300')} "
        f"AND definition_id = {definition('PL-STD')}"
    )
    assert_fails(session, MAPPING, "account 6300: on 0 lines of PL-STD")


def test_mapping_fails_when_a_balance_sheet_account_is_unmapped(session, corrupt):
    corrupt(f"DELETE FROM report_line_accounts WHERE account_id = {account('1100')}")
    assert_fails(session, MAPPING, "account 1100: on 0 lines of BS-STD")


def test_mapping_fails_when_an_account_is_on_the_wrong_statement(session, corrupt):
    corrupt(
        "INSERT INTO report_line_accounts (definition_id, line_id, account_id, created_at) VALUES "
        f"({definition('PL-STD')}, (SELECT id FROM report_lines WHERE code = 'acct_6300' "
        f"AND definition_id = {definition('PL-STD')}), {account('1100')}, '{STAMP}')"
    )
    assert_fails(session, MAPPING, "account 1100 (asset) must not be on PL-STD")


def test_mapping_fails_when_an_account_type_is_not_mappable(session, corrupt):
    corrupt("UPDATE chart_of_accounts SET account_type = 'memo' WHERE code = '6300'")
    assert_fails(session, MAPPING, "account 6300: type 'memo' is unmapped")


def test_mapping_fails_when_a_type_change_leaves_a_mapping_on_the_wrong_statement(session, corrupt):
    corrupt("UPDATE chart_of_accounts SET account_type = 'asset' WHERE code = '6300'")
    assert_fails(session, MAPPING, "account 6300 (asset) must not be on PL-STD")


def test_mapping_fails_when_a_balance_sheet_account_has_no_cash_flow_role(session, corrupt):
    corrupt(
        "UPDATE report_line_accounts SET cash_flow_role = NULL "
        f"WHERE account_id = {account('2100')}"
    )
    assert_fails(session, MAPPING, "account 2100: no cash-flow role")


def test_mapping_fails_when_a_mapping_row_names_a_line_of_another_definition(session, corrupt):
    corrupt(
        f"UPDATE report_line_accounts SET line_id = (SELECT id FROM report_lines "
        f"WHERE code = 'acct_4000' AND definition_id = {definition('PL-STD')}) "
        f"WHERE account_id = {account('1100')}"
    )
    assert_fails(session, MAPPING, "its line belongs to another definition")


@pytest.mark.parametrize("code", ["PL-STD", "BS-STD", "CF-INDIRECT"])
def test_mapping_fails_when_a_definition_is_missing(session, corrupt, code):
    corrupt(
        f"DELETE FROM report_line_accounts WHERE definition_id = {definition(code)}",
        f"DELETE FROM report_lines WHERE definition_id = {definition(code)}",
        f"DELETE FROM report_definitions WHERE code = '{code}'",
    )
    assert_fails(session, MAPPING, f"report definition {code} is missing")


def test_mapping_fails_when_a_definition_is_inactive(session, corrupt):
    corrupt("UPDATE report_definitions SET is_active = 0 WHERE code = 'CF-INDIRECT'")
    assert_fails(session, MAPPING, "report definition CF-INDIRECT is not active")


# --- 2 bank accounts on the cash line -----------------------------------------


def test_cash_line_fails_when_a_bank_gl_account_is_on_another_line(session, corrupt):
    corrupt(
        f"UPDATE report_line_accounts SET line_id = (SELECT id FROM report_lines "
        f"WHERE code = 'trade_debtors' AND definition_id = {definition('BS-STD')}) "
        f"WHERE account_id = {account('1010')} AND definition_id = {definition('BS-STD')}"
    )
    assert_fails(session, CASH_LINE, "GL account 1010 is not in BS-STD line cash_at_bank")
    assert result_of(session, MAPPING).status == PASS  # still mapped exactly once


def test_cash_line_fails_when_the_cash_line_has_no_accounts(session, corrupt):
    corrupt(
        "DELETE FROM report_line_accounts WHERE line_id IN (SELECT id FROM report_lines "
        f"WHERE code = 'cash_at_bank' AND definition_id = {definition('BS-STD')})"
    )
    assert_fails(session, CASH_LINE, "is not in BS-STD line cash_at_bank")


def test_cash_line_fails_when_a_bank_account_points_at_a_non_cash_gl_account(session, corrupt):
    corrupt(
        f"UPDATE bank_accounts SET gl_account_id = {account('1100')} "
        "WHERE id = (SELECT min(id) FROM bank_accounts)"
    )
    assert_fails(session, CASH_LINE, "GL account 1100 is not in BS-STD line cash_at_bank")


# --- 3 report runs -----------------------------------------


def test_report_runs_fail_on_a_stored_figure_column_even_when_empty(fresh, tmp_path):
    fresh.execute(text("ALTER TABLE report_runs ADD COLUMN balance_minor INTEGER"))
    result = result_of(fresh, RUNS)
    assert result.status == FAIL
    assert any("unplanned column balance_minor" in f for f in result.failures)
    assert any("looks like a stored figure" in f for f in result.failures)
    fresh.rollback()


def test_report_runs_fail_on_a_figure_in_the_parameters(session, corrupt):
    corrupt(run_sql(parameters="'{\"total_minor\": 5}'"))
    assert_fails(session, RUNS, "parameter total_minor looks like a stored figure")


@pytest.mark.parametrize(
    "parameters",
    [
        '\'{"filters": {"closing_balance": 1}}\'',
        '\'{"rows": [{"amount": 5}]}\'',
        "'{\"vat_total\": 5}'",
    ],
)
def test_report_runs_fail_on_a_nested_or_named_figure_key(session, corrupt, parameters):
    corrupt(run_sql(parameters=parameters))
    assert_fails(session, RUNS, "looks like a stored figure")


def test_report_runs_fail_when_the_pack_belongs_to_another_company(session, corrupt):
    corrupt(run_sql(kind="pack", pack="(SELECT id FROM management_accounts LIMIT 1)", company=MIEG))
    assert_fails(session, RUNS, "its pack belongs to another company")


def test_report_runs_fail_when_the_pack_does_not_exist(session, corrupt):
    corrupt(run_sql(kind="pack", pack="9999"))
    assert_fails(session, RUNS, "its pack does not exist")


def test_report_runs_fail_without_a_ledger_fingerprint(session, corrupt):
    corrupt(run_sql(fingerprint="' '"))
    assert_fails(session, RUNS, "no ledger fingerprint")


def test_report_runs_fail_when_the_parameters_are_not_json(session, corrupt):
    corrupt(run_sql(parameters="'not json'"))
    assert_fails(session, RUNS, "parameters are not JSON")


# --- 4 workflow integrity -----------------------------------------


def test_workflow_fails_when_a_budget_is_approved_by_its_preparer(session, corrupt):
    corrupt(budget_sql("BUD-BAD", "alison.crowther", "alison.crowther", year=2027))
    assert_fails(session, SOD, "budget BUD-BAD: approved by its preparer")


def test_workflow_fails_when_a_budget_is_approved_without_an_approver(session, corrupt):
    corrupt(budget_sql("BUD-NONE", "james.holloway", None, year=2028))
    assert_fails(session, SOD, "budget BUD-NONE: is approved but has no approver")


def test_workflow_fails_when_a_forecast_version_is_approved_by_its_preparer(session, corrupt):
    corrupt(forecast_sql("FC-BAD", "alison.crowther", "alison.crowther"))
    assert_fails(session, SOD, "forecast version FC-BAD: approved by its preparer")


def test_workflow_fails_when_a_forecast_version_is_approved_without_an_approver(session, corrupt):
    corrupt(forecast_sql("FC-NONE", "james.holloway", None))
    assert_fails(session, SOD, "forecast version FC-NONE: is approved but has no approver")


def test_workflow_fails_when_a_pack_is_issued_by_its_preparer(session, corrupt):
    corrupt(pack_sql("alison.crowther", "alison.crowther", period=NOVEMBER.format(company=MCUK)))
    assert_fails(session, SOD, "issued by its preparer")


def test_workflow_fails_when_a_pack_is_issued_without_a_fingerprint(session, corrupt):
    corrupt(
        pack_sql(
            "james.holloway",
            "alison.crowther",
            fingerprint="NULL",
            period=NOVEMBER.format(company=MCUK),
        )
    )
    assert_fails(session, SOD, "is issued without an issuer or fingerprint")


# --- 5 the budget fixture -----------------------------------------

GOOD_ROW = "6300,2026-10,3000.00"


def _write(tmp_path: Path, *lines: str) -> Path:
    path = tmp_path / "fixture.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _full_account(code: str) -> list[str]:
    return [f"{code},{period},100.00" for period in validation_day8.BUDGET_MONTHS]


@pytest.mark.parametrize(
    ("lines", "fragment"),
    [
        (
            ["account,period,amount", *_full_account("6300")],
            "header is not account_code,period,amount",
        ),
        (["# Synthetic demonstration budget", "account_code,period,amount"], "header is not"),
        (["account_code,period,amount", *_full_account("1010")], "is not a P&L account"),
        (["account_code,period,amount", *_full_account("9999")], "account is not in the chart"),
        (
            ["account_code,period,amount", *_full_account("6300")[1:], "6300,2026-09,1.00"],
            "period is outside FY2026/27",
        ),
        (
            ["account_code,period,amount", *_full_account("6300")[1:], "6300,2027-10,1.00"],
            "period is outside FY2026/27",
        ),
        (
            ["account_code,period,amount", *_full_account("6300")[1:], "6300,2026/10,1.00"],
            "period is not YYYY-MM",
        ),
        (
            ["account_code,period,amount", "6300,2026-10,100", *_full_account("6300")[1:]],
            "2 decimals",
        ),
        (
            ["account_code,period,amount", "6300,2026-10,-5.00", *_full_account("6300")[1:]],
            "2 decimals",
        ),
        (
            ["account_code,period,amount", "6300,2026-10,0.00", *_full_account("6300")[1:]],
            "2 decimals",
        ),
        (["account_code,period,amount", "6300,2026-10,1,000.00"], "expected 3"),
        (["account_code,period,amount", *_full_account("6300"), GOOD_ROW], "duplicate row"),
        (["account_code,period,amount", *_full_account("6300")[:11]], "covers 11 of 12 months"),
        (["account_code,period,amount"], "the fixture has no rows"),
    ],
)
def test_fixture_fails_on_every_kind_of_corruption(fresh, tmp_path, monkeypatch, lines, fragment):
    monkeypatch.setattr(validation_day8, "BUDGET_FIXTURE", _write(tmp_path, *lines))
    result = result_of(fresh, FIXTURE)
    assert result.status == FAIL, result.failures
    assert any(fragment in detail for detail in result.failures), (fragment, result.failures)
    assert run_data_quality(fresh).ok is False


def test_fixture_fails_when_the_file_is_missing(fresh, tmp_path, monkeypatch):
    monkeypatch.setattr(validation_day8, "BUDGET_FIXTURE", tmp_path / "missing.csv")
    result = result_of(fresh, FIXTURE)
    assert result.status == FAIL
    assert any("cannot read missing.csv" in detail for detail in result.failures)


def test_fixture_passes_on_a_small_clean_file(fresh, tmp_path, monkeypatch):
    monkeypatch.setattr(
        validation_day8,
        "BUDGET_FIXTURE",
        _write(tmp_path, "account_code,period,amount", *_full_account("6300")),
    )
    result = result_of(fresh, FIXTURE)
    assert result.status == PASS and result.checked == 12
