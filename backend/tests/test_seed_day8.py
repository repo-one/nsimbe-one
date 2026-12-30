"""Tests for the Day 8 seed (written for day08.1, now day09.1): the 11 Day 8 permissions (43
grants), the three
statement definitions PL-STD, BS-STD and CF-INDIRECT with the account mapping (data, P2's
`reporting.seed_report_definitions`), and the synthetic budget fixture (P4); still no transactions
and no Day 8 workflow records (no budgets, forecasts, scenarios, packs or report runs).

The permission grants are read from `docs/architecture/day-08-plan.md` at run time. The mapping
expectations are the plan's "Statement definitions" (an accounting decision of the plan, not a bar
figure); no bar figure, account list or rate is copied here. The demo budget amounts are the plan's
non-bar D5 values.
"""

import csv
import hashlib
import re
import shutil
from collections import defaultdict
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.session import SessionLocal, create_db_engine
from app.demo_data import SEED_VERSION
from app.demo_data.access import ROLES
from app.demo_data.day8_access import DAY8_PERMISSIONS, DAY8_ROLE_PERMISSIONS
from app.demo_data.seed import run_seed
from app.demo_data.validation import DAY8_WORKFLOW_TABLES
from app.demo_data.validation_day8 import BUDGET_FIXTURE, BUDGET_MONTHS
from app.models import (
    ChartOfAccount,
    Permission,
    ReportDefinition,
    ReportLine,
    ReportLineAccount,
    SystemSetting,
)
from app.permissions import codes

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
REPO = Path(__file__).resolve().parents[2]
PLAN = REPO / "docs" / "architecture" / "day-08-plan.md"

NO_TRANSACTION_TABLES = (
    *DAY8_WORKFLOW_TABLES,
    "purchase_orders",
    "journal_headers",
    "journal_lines",
    "ledger_entries",
    "journal_sequences",
    "audit_logs",
)
DAY8_CODES = {
    codes.REPORTS_READ,
    codes.REPORTS_PROJECTS_READ,
    codes.REPORTS_EXPORT,
    codes.MANAGEMENT_ACCOUNTS_PREPARE,
    codes.MANAGEMENT_ACCOUNTS_ISSUE,
    codes.BUDGETS_READ,
    codes.BUDGETS_MANAGE,
    codes.BUDGETS_APPROVE,
    codes.FORECASTS_READ,
    codes.FORECASTS_MANAGE,
    codes.FORECASTS_APPROVE,
}
ALL_ROLES = {role["code"] for role in ROLES}
PL_TYPES = {"income", "cost_of_sales", "expense", "finance"}
BS_TYPES = {"asset", "liability", "equity"}

# The plan's "Statement definitions": the line each balance-sheet account sits on (bank accounts
# are on cash_at_bank), and the payroll group on the P&L; every other P&L account has its own line.
BS_LINES = {
    "1500": "ppe_net",
    "1510": "ppe_net",
    "1100": "trade_debtors",
    "1110": "contract_asset_retentions",
    "1150": "contract_asset_unbilled",
    "1190": "employee_loans",
    "1200": "prepayments",
    "1210": "deposits_other_receivables",
    "1300": "intercompany_receivable",
    "2100": "trade_creditors",
    "2150": "accruals",
    "2160": "grni",
    "2210": "paye_nic_payable",
    "2220": "pension_payable",
    "2230": "net_wages_payable",
    "2240": "employee_expenses_payable",
    "2300": "intercompany_payable",
    "2900": "suspense",
    "3000": "share_capital",
    "3100": "retained_earnings_bf",
}
PAYROLL_ACCOUNTS = {"6000", "6010", "6020", "6100", "6110"}
# Plan D5 (synthetic, non-bar) annual amounts in major units, phased evenly over 12 months.
ANNUAL_BUDGET = {
    "4000": 15_000_000,
    "5100": 1_800_000,
    "5200": 11_400_000,
    "6000": 126_000,
    "6010": 7_200,
    "6020": 7_800,
    "6100": 18_600,
    "6110": 11_400,
    "6200": 6_000,
    "6300": 36_000,
    "6500": 1_200,
    "6700": 18_000,
    "6800": 120_000,
}


@pytest.fixture(scope="module")
def seeded_template(tmp_path_factory) -> Path:
    from alembic import command
    from alembic.config import Config

    from app.demo_data.seed import ALEMBIC_INI

    path = tmp_path_factory.mktemp("seed_day8") / "template.sqlite3"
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
def seeded(seeded_template, tmp_path) -> Session:
    path = Path(shutil.copy(seeded_template, tmp_path / "seeded.sqlite3"))
    seeded_engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=seeded_engine) as session:
        yield session
    seeded_engine.dispose()


def table_digests(session: Session) -> dict[str, str]:
    """sha256 per table over every row in primary-key order, password hashes excluded."""
    digests = {}
    for table in Base.metadata.sorted_tables:
        columns = [column for column in table.c if column.name != "password_hash"]
        digest = hashlib.sha256()
        for row in session.execute(select(*columns).order_by(*table.primary_key.columns)):
            digest.update(repr(tuple(row)).encode())
        digests[table.name] = digest.hexdigest()
    return digests


def _plan_grants() -> dict[str, set[str]]:
    """The roles of each code in the plan's Day 8 permission table ('the above' = row above)."""
    section = PLAN.read_text(encoding="utf-8").split("### Permissions added on Day 8")[1]
    section = section.split("\n## ")[0]
    grants: dict[str, set[str]] = {}
    previous: set[str] = set()
    for line in section.splitlines():
        match = re.match(r"^\| (`[^|]+) \| ([^|]+) \|$", line)
        if not match:
            continue
        cell = match.group(2)
        roles = {token for token in re.findall(r"\b[A-Z][A-Z_]+\b", cell) if token in ALL_ROLES}
        if "the above" in cell:
            roles |= previous
        previous = roles
        for code in re.findall(r"`([a-z._]+)`", match.group(1)):
            grants[code] = roles
    return grants


def _holders(session: Session) -> dict[str, set[str]]:
    holders: dict[str, set[str]] = {}
    for permission_code, role_code in session.execute(
        text(
            "SELECT p.code, r.code FROM role_permissions rp "
            "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id"
        )
    ):
        holders.setdefault(permission_code, set()).add(role_code)
    return holders


# --- version and counts -----------------------------------------


def test_seed_version_is_day09_1(seeded):
    assert SEED_VERSION == "day09.1"
    value = seeded.scalar(select(SystemSetting.value).where(SystemSetting.key == "seed.version"))
    assert value == "day09.1"


def test_day8_counts(seeded):
    count = lambda table: seeded.scalar(text(f"SELECT count(*) FROM {table}"))  # noqa: E731
    assert count("permissions") == 74 + 11 + 16  # + Day 9
    assert count("role_permissions") == 326 + 43 + 54  # + Day 9
    assert count("report_definitions") == 3
    assert count("report_lines") > 0 and count("report_line_accounts") > 0
    assert count("chart_of_accounts") == 46  # Day 8 adds no chart account
    assert count("users") == 37 and count("projects") == 12


def test_no_day8_workflow_records_or_transactions_are_seeded(seeded):
    assert len(DAY8_WORKFLOW_TABLES) == 9
    for table in NO_TRANSACTION_TABLES:
        assert seeded.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table


# --- permissions -----------------------------------------


def test_day8_permissions_and_grants_equal_the_plan_table(seeded):
    plan = _plan_grants()
    assert set(plan) == DAY8_CODES == {p["code"] for p in DAY8_PERMISSIONS}
    holders = _holders(seeded)
    for code, roles in plan.items():
        assert roles, code
        assert holders.get(code) == roles, code
    assert sum(len(roles) for roles in plan.values()) == 43
    assert sum(len(c) for c in DAY8_ROLE_PERMISSIONS.values()) == 43


def test_day8_permission_modules(seeded):
    modules = dict(seeded.execute(select(Permission.code, Permission.module)).all())
    for code in DAY8_CODES:
        assert modules[code] == code.split(".")[0], code


def test_sys_admin_holds_none_and_the_auditor_reads_and_exports_only(seeded):
    holders = _holders(seeded)
    for code in DAY8_CODES:
        assert "SYS_ADMIN" not in holders[code], code
    auditor = {code for code in DAY8_CODES if "AUDITOR" in holders[code]}
    assert auditor == {
        codes.REPORTS_READ,
        codes.REPORTS_PROJECTS_READ,
        codes.REPORTS_EXPORT,
        codes.BUDGETS_READ,
        codes.FORECASTS_READ,
    }
    for verb in ("prepare", "issue", "manage", "approve"):
        assert not any(code.endswith(f".{verb}") for code in auditor)


def test_project_manager_sees_project_profitability_only(seeded):
    holders = _holders(seeded)
    held = {code for code in DAY8_CODES if "PROJECT_MANAGER" in holders[code]}
    assert held == {codes.REPORTS_PROJECTS_READ}
    assert "PROJECT_MANAGER" not in holders[codes.REPORTS_READ]


def test_prepare_and_approve_roles_are_kept_apart(seeded):
    holders = _holders(seeded)
    assert holders[codes.BUDGETS_MANAGE] == holders[codes.FORECASTS_MANAGE] == {"FM", "FC"}
    assert holders[codes.BUDGETS_APPROVE] == holders[codes.FORECASTS_APPROVE] == {"GROUP_FD", "FD"}
    assert not holders[codes.BUDGETS_MANAGE] & holders[codes.BUDGETS_APPROVE]
    assert not holders[codes.FORECASTS_MANAGE] & holders[codes.FORECASTS_APPROVE]
    assert holders[codes.MANAGEMENT_ACCOUNTS_ISSUE] == {"GROUP_FD", "FD", "FC"}
    assert holders[codes.MANAGEMENT_ACCOUNTS_PREPARE] == {"FM", "FC"}


# --- statement definitions -----------------------------------------


def _mapping(session: Session, definition_code: str) -> dict[str, tuple[str, str | None]]:
    """account code -> (line code, cash-flow role) for one definition."""
    rows = session.execute(
        select(ChartOfAccount.code, ReportLine.code, ReportLineAccount.cash_flow_role)
        .select_from(ReportLineAccount)
        .join(ReportDefinition, ReportDefinition.id == ReportLineAccount.definition_id)
        .join(ReportLine, ReportLine.id == ReportLineAccount.line_id)
        .join(ChartOfAccount, ChartOfAccount.id == ReportLineAccount.account_id)
        .where(ReportDefinition.code == definition_code)
    ).all()
    mapping = {account: (line, role) for account, line, role in rows}
    assert len(mapping) == len(rows), "an account is mapped twice"
    return mapping


def test_the_three_definitions_are_present_and_active(seeded):
    rows = {d.code: d for d in seeded.scalars(select(ReportDefinition))}
    assert {code: d.statement for code, d in rows.items()} == {
        "PL-STD": "pl",
        "BS-STD": "bs",
        "CF-INDIRECT": "cf",
    }
    assert all(d.is_active for d in rows.values())
    for definition in rows.values():
        lines = seeded.scalars(
            select(ReportLine).where(ReportLine.definition_id == definition.id)
        ).all()
        assert lines, definition.code
        assert len({line.sort_order for line in lines}) == len(lines), definition.code


def test_every_chart_account_is_mapped_to_exactly_one_line_by_type(seeded):
    types = dict(seeded.execute(select(ChartOfAccount.code, ChartOfAccount.account_type)).all())
    assert set(types.values()) <= PL_TYPES | BS_TYPES
    pl, bs = _mapping(seeded, "PL-STD"), _mapping(seeded, "BS-STD")
    assert set(pl) == {code for code, kind in types.items() if kind in PL_TYPES}
    assert set(bs) == {code for code, kind in types.items() if kind in BS_TYPES}
    assert not set(pl) & set(bs)
    assert all(role for _line, role in bs.values())  # every BS account has a cash-flow role
    assert not any(role for _line, role in pl.values())


def test_the_mapping_follows_the_plans_statement_definitions(seeded):
    pl, bs = _mapping(seeded, "PL-STD"), _mapping(seeded, "BS-STD")
    for account, line in BS_LINES.items():
        assert bs[account][0] == line, account
    bank_gl = {
        code
        for (code,) in seeded.execute(
            text(
                "SELECT c.code FROM bank_accounts b "
                "JOIN chart_of_accounts c ON c.id = b.gl_account_id"
            )
        )
    }
    assert len(bank_gl) == 9
    assert {account for account, (line, _r) in bs.items() if line == "cash_at_bank"} == bank_gl
    for account, (line, _role) in pl.items():
        expected = "payroll_costs" if account in PAYROLL_ACCOUNTS else f"acct_{account}"
        assert line == expected, account


def test_cash_flow_roles_group_accounts_as_the_plan_says(seeded):
    bs = _mapping(seeded, "BS-STD")
    roles = defaultdict(set)
    for account, (_line, role) in bs.items():
        roles[role].add(account)
    # the plan's payroll liabilities group, and the pairs that share one working-capital line
    assert {"2210", "2220", "2230"} <= next(r for r in roles.values() if "2210" in r)
    assert {"1300", "2300"} <= next(r for r in roles.values() if "1300" in r)
    assert roles[bs["1100"][1]] == {"1100"}


# --- the budget fixture -----------------------------------------


def _fixture_rows() -> list[dict[str, str]]:
    with BUDGET_FIXTURE.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_the_budget_fixture_is_a_plain_csv_in_the_import_format():
    first_line = BUDGET_FIXTURE.read_text(encoding="utf-8").splitlines()[0]
    assert first_line == "account_code,period,amount"  # no comment line, header exactly
    rows = _fixture_rows()
    assert len(rows) == 156
    assert {r["period"] for r in rows} == set(BUDGET_MONTHS)
    assert (
        BUDGET_MONTHS[0] == "2026-10"
        and BUDGET_MONTHS[-1] == "2027-09"
        and len(BUDGET_MONTHS) == 12
    )
    for row in rows:
        assert re.fullmatch(r"\d{4}-\d{2}", row["period"])
        assert re.fullmatch(r"[1-9][0-9]*\.[0-9]{2}", row["amount"]), row


def test_the_budget_fixture_phases_the_plan_d5_annual_amounts_evenly(seeded):
    rows = _fixture_rows()
    by_account: dict[str, list[int]] = defaultdict(list)
    for row in rows:
        by_account[row["account_code"]].append(int(row["amount"].replace(".", "")))
    assert {a: sum(v) // 100 for a, v in by_account.items()} == ANNUAL_BUDGET
    assert all(len(v) == 12 and len(set(v)) == 1 for v in by_account.values())
    assert "7100" not in by_account and "7200" not in by_account
    types = dict(seeded.execute(select(ChartOfAccount.code, ChartOfAccount.account_type)).all())
    assert {types[a] for a in by_account} <= PL_TYPES


def test_the_budget_is_not_seeded(seeded):
    assert seeded.scalar(text("SELECT count(*) FROM budgets")) == 0
    assert seeded.scalar(text("SELECT count(*) FROM budget_lines")) == 0


# --- determinism and reset -----------------------------------------


def test_two_resets_give_identical_per_table_digests(engine):
    digests = []
    for reset in (False, True, True):
        report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=reset)
        assert report.ok
        assert report.summary == "42 PASS, 0 FAIL, 30 NOT APPLICABLE"
        with SessionLocal(bind=engine) as session:
            digests.append(table_digests(session))
    assert digests[0] == digests[1] == digests[2]


def test_reset_clears_day8_records_and_reseeds_identically(engine):
    run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    with SessionLocal(bind=engine) as session:
        clean = table_digests(session)
        session.execute(
            text(
                "INSERT INTO report_runs (company_id, kind, parameters, format, "
                "ledger_fingerprint, generated_by_user_id, generated_at) "
                "VALUES ((SELECT id FROM companies LIMIT 1), 'trial-balance', '{}', 'csv', "
                "'0:0:0', (SELECT id FROM users LIMIT 1), '2026-11-02 09:00:00')"
            )
        )
        session.commit()
        assert session.scalar(text("SELECT count(*) FROM report_runs")) == 1
    assert run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=True).ok
    with SessionLocal(bind=engine) as session:
        assert table_digests(session) == clean
        assert session.scalar(text("SELECT count(*) FROM report_runs")) == 0
