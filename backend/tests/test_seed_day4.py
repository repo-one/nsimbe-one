"""Tests for the Day 4 seed (written for day04.1, now day07.1): 15 bank accounts with rules and
mappings, the 7 bank GL accounts, the 9 Day 4 permissions; still no transactions and an empty
ledger.

The permission grants and the bank-account-to-GL links are read from
`docs/architecture/day-04-plan.md` at run time, and the bar's rule values from `scenario-D.md`,
so a change to either source breaks these tests rather than leaving a stale copy in the seed.
"""

import hashlib
import re
import shutil
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.session import SessionLocal, create_db_engine
from app.demo_data import SEED_TIMESTAMP, SEED_VERSION, banking
from app.demo_data.access import ROLES
from app.demo_data.seed import run_seed
from app.models import (
    AuditLog,
    BankAccount,
    ChartOfAccount,
    Company,
    Permission,
    ReconciliationRule,
    StatementImportMapping,
    SystemSetting,
)

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
REPO = Path(__file__).resolve().parents[2]
BAR = REPO / "docs" / "financial-rules" / "bar"
PLAN = REPO / "docs" / "architecture" / "day-04-plan.md"

NO_TRANSACTION_TABLES = (
    "bank_statements",
    "bank_transactions",
    "reconciliation_sessions",
    "reconciliation_matches",
    "reconciliation_match_items",
    "reconciliation_adjustments",
    "reconciliation_exceptions",
    "suspense_items",
    "balance_sheet_reconciliations",
    "journal_headers",
    "journal_lines",
    "ledger_entries",
    "journal_sequences",
    "audit_logs",
)
BANK_GL = {
    "1011": "Bank – GBP payroll account",
    "1012": "Bank – GBP deposit account",
    "1021": "Bank – EUR payroll account",
    "1022": "Bank – EUR deposit account",
    "1030": "Bank – AED operating account",
    "1031": "Bank – AED payroll account",
    "1040": "Bank – USD account",
}
# (code, company, currency, GL account) as the plan's "Bank accounts and GL accounts" paragraph.
EXPECTED_ACCOUNTS = {
    "BA-UK-GBP-01": ("MCUK", "GBP", "1010"),
    "BA-UK-GBP-02": ("MCUK", "GBP", "1011"),
    "BA-UK-GBP-03": ("MCUK", "GBP", "1012"),
    "BA-UK-EUR-01": ("MCUK", "EUR", "1020"),
    "BA-UK-USD-01": ("MCUK", "USD", "1040"),
    "BA-EU-EUR-01": ("MIEG", "EUR", "1020"),
    "BA-EU-EUR-02": ("MIEG", "EUR", "1021"),
    "BA-EU-EUR-03": ("MIEG", "EUR", "1022"),
    "BA-EU-GBP-01": ("MIEG", "GBP", "1010"),
    "BA-EU-USD-01": ("MIEG", "USD", "1040"),
    "BA-ME-AED-01": ("MPME", "AED", "1030"),
    "BA-ME-AED-02": ("MPME", "AED", "1031"),
    "BA-ME-USD-01": ("MPME", "USD", "1040"),
    "BA-ME-EUR-01": ("MPME", "EUR", "1020"),
    "BA-ME-GBP-01": ("MPME", "GBP", "1010"),
}
MAPPING_NAME = "Standard CSV (Transaction ID, Date, Reference, Amount)"


@pytest.fixture(scope="module")
def seeded_template(tmp_path_factory) -> Path:
    from alembic import command
    from alembic.config import Config

    from app.demo_data.seed import ALEMBIC_INI

    path = tmp_path_factory.mktemp("seed_day4") / "template.sqlite3"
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


def table_digest(session: Session) -> str:
    """sha256 over every row of every table in primary-key order, password hashes excluded."""
    digest = hashlib.sha256()
    for table in Base.metadata.sorted_tables:
        columns = [column for column in table.c if column.name != "password_hash"]
        digest.update(table.name.encode())
        for row in session.execute(select(*columns).order_by(*table.primary_key.columns)):
            digest.update(repr(tuple(row)).encode())
    return digest.hexdigest()


def plan_text() -> str:
    return PLAN.read_text(encoding="utf-8")


# --- version, counts, ledger -----------------------------------------


def test_seed_version_is_day07_1_the_day4_data_is_unchanged(seeded):
    assert SEED_VERSION == "day07.1"
    assert (
        seeded.scalar(select(SystemSetting.value).where(SystemSetting.key == "seed.version"))
        == "day07.1"
    )


def test_day4_counts(seeded):
    counts = {
        "bank_accounts": 15,
        "reconciliation_rules": 15,
        "statement_import_mappings": 15,
        "chart_of_accounts": 46,  # + 1300, 2300 (Day 5), 2240, 6200-6220 (Day 7)
        "permissions": 13 + 21 + 9 + 10 + 8 + 13,  # + the 8 Day 6 and 13 Day 7 permissions
    }
    for table, expected in counts.items():
        assert seeded.scalar(text(f"SELECT count(*) FROM {table}")) == expected, table


def test_no_bank_transactions_sessions_journals_or_audit_rows_are_seeded(seeded):
    for table in NO_TRANSACTION_TABLES:
        assert seeded.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table


# --- chart -----------------------------------------


def test_the_seven_bank_gl_accounts_are_added_and_the_bar_accounts_are_untouched(seeded):
    rows = {row.code: row for row in seeded.scalars(select(ChartOfAccount))}
    assert len(rows) == 46  # + 1300 and 2300 (Day 5), 2240 and 6200-6220 (Day 7)
    for code, name in BANK_GL.items():
        row = rows[code]
        assert (row.name, row.account_type, row.normal_side) == (name, "asset", "Dr")
        assert (row.is_active, row.is_contra, row.control_type) == (True, False, None)
    assert rows["1010"].name == "Bank – GBP operating account"
    assert rows["1020"].name == "Bank – EUR account"


# --- bank accounts -----------------------------------------


def test_the_plan_paragraph_lists_the_same_accounts_and_gl_links_as_the_seed(seeded):
    paragraph = plan_text().split("- **Bank accounts and GL accounts.**")[1].split("\n- **")[0]
    links = dict(re.findall(r"`(BA-[A-Z]{2}-[A-Z]{3}-\d{2})`(?: \w+)?\s*→\s*(\d{4})", paragraph))
    assert len(links) == 15
    assert links == {code: gl for code, (_c, _ccy, gl) in EXPECTED_ACCOUNTS.items()}
    gl_codes = dict(seeded.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    companies = dict(seeded.execute(select(Company.id, Company.code)).all())
    found = {
        row.code: (companies[row.company_id], row.currency_code, gl_codes[row.gl_account_id])
        for row in seeded.scalars(select(BankAccount))
    }
    assert found == EXPECTED_ACCOUNTS


def test_bank_account_purposes_names_and_synthetic_labels(seeded):
    rows = {row.code: row for row in seeded.scalars(select(BankAccount))}
    assert (rows["BA-UK-GBP-01"].purpose, rows["BA-UK-GBP-02"].purpose) == ("operating", "payroll")
    assert rows["BA-UK-GBP-03"].purpose == "deposit"
    assert {
        code: rows[code].purpose for code in ("BA-EU-EUR-01", "BA-EU-EUR-02", "BA-EU-EUR-03")
    } == {
        "BA-EU-EUR-01": "operating",
        "BA-EU-EUR-02": "payroll",
        "BA-EU-EUR-03": "deposit",
    }
    assert (rows["BA-ME-AED-01"].purpose, rows["BA-ME-AED-02"].purpose) == ("operating", "payroll")
    foreign = sorted(row.code for row in rows.values() if row.purpose == "foreign_currency")
    assert foreign == [  # every account outside its company's own currency
        "BA-EU-GBP-01",
        "BA-EU-USD-01",
        "BA-ME-EUR-01",
        "BA-ME-GBP-01",
        "BA-ME-USD-01",
        "BA-UK-EUR-01",
        "BA-UK-USD-01",
    ]
    masked = [row.masked_account_number for row in rows.values()]
    assert all(re.fullmatch(r"SYN-\*{4}\d{4}", value) for value in masked)
    assert len(set(masked)) == 15
    assert all(row.bank_name.endswith("(demo)") for row in rows.values())
    assert all(row.is_active and row.opened_on is None for row in rows.values())
    assert {row.name for row in rows.values()} == {
        banking.account_name(company, currency, purpose)
        for company, _code, currency, purpose, _gl, _masked in banking.BANK_ACCOUNTS
    }
    assert len({row.name for row in rows.values()}) == 15


def test_the_bar_bank_account_is_ba_uk_gbp_01_on_1010(seeded):
    scenario_d = (BAR / "scenario-D.md").read_text(encoding="utf-8")
    assert "BA-UK-GBP-01" in scenario_d
    row = seeded.scalars(select(BankAccount).where(BankAccount.code == "BA-UK-GBP-01")).one()
    gl = seeded.get(ChartOfAccount, row.gl_account_id)
    assert (gl.code, row.currency_code, row.purpose) == ("1010", "GBP", "operating")
    assert "BA-UK-EUR-01" in (BAR / "scenario-H.yaml").read_text(encoding="utf-8")


def test_gl_accounts_are_unique_per_company_and_shared_across_companies(seeded):
    pairs = seeded.execute(select(BankAccount.company_id, BankAccount.gl_account_id)).all()
    assert len(set(pairs)) == 15
    per_gl = {}
    for row in seeded.scalars(select(BankAccount)):
        per_gl.setdefault(row.gl_account_id, set()).add(row.company_id)
    assert max(len(companies) for companies in per_gl.values()) == 3  # 1010, 1020 and 1040


# --- rules and mappings -----------------------------------------


def test_every_account_has_one_rules_row_with_the_bar_values(seeded):
    gl_codes = dict(seeded.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    rules = seeded.scalars(select(ReconciliationRule)).all()
    assert sorted(rule.bank_account_id for rule in rules) == sorted(
        seeded.scalars(select(BankAccount.id))
    )
    for rule in rules:
        assert rule.date_tolerance_days == 3
        assert rule.fee_keywords == "FEE,CHARGE"
        assert gl_codes[rule.fee_account_id] == "6500"
        assert gl_codes[rule.suspense_account_id] == "2900"
        assert rule.updated_at == SEED_TIMESTAMP


def test_the_seeded_rule_values_are_the_ones_scenario_d_states(seeded):
    document = (BAR / "scenario-D.md").read_text(encoding="utf-8")
    tolerance = int(re.search(r"no more than (\d+) calendar days apart", document)[1])
    keywords = re.search(r"reference contains `(\w+)` or `(\w+)`", document).groups()
    fee_account = re.search(r"propose a journal Dr (\d{4}) ", document)[1]
    suspense_account = re.search(r"post to (\d{4}) Suspense", document)[1]
    gl_codes = dict(seeded.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    for rule in seeded.scalars(select(ReconciliationRule)):
        assert rule.date_tolerance_days == tolerance
        assert tuple(rule.fee_keywords.split(",")) == keywords
        assert (gl_codes[rule.fee_account_id], gl_codes[rule.suspense_account_id]) == (
            fee_account,
            suspense_account,
        )


def test_every_account_has_the_standard_csv_mapping(seeded):
    mappings = seeded.scalars(select(StatementImportMapping)).all()
    assert len(mappings) == 15
    assert sorted(m.bank_account_id for m in mappings) == sorted(
        seeded.scalars(select(BankAccount.id))
    )
    for mapping in mappings:
        assert mapping.name == MAPPING_NAME
        assert (mapping.has_header, mapping.delimiter, mapping.date_format) == (
            True,
            ",",
            "YYYY-MM-DD",
        )
        assert (
            mapping.col_bank_txn_id,
            mapping.col_date,
            mapping.col_reference,
            mapping.col_amount,
        ) == ("Transaction ID", "Date", "Reference", "Amount")
        assert mapping.col_debit is None and mapping.col_credit is None
        assert (mapping.created_at, mapping.updated_at) == (SEED_TIMESTAMP, SEED_TIMESTAMP)


def test_the_bank_accounts_carry_the_fixed_seed_timestamps(seeded):
    assert {(row.created_at, row.updated_at) for row in seeded.scalars(select(BankAccount))} == {
        (SEED_TIMESTAMP, SEED_TIMESTAMP)
    }


# --- permissions -----------------------------------------


def _plan_grants() -> dict[str, set[str]]:
    section = plan_text().split("### Permissions added on Day 4")[1].split("\n## ")[0]
    every_role = {role["code"] for role in ROLES}
    grants: dict[str, set[str]] = {}
    for line in section.splitlines():
        match = re.match(r"^\| `([a-z._]+)`[^|]*\| ([^|]+) \|$", line)
        if not match:
            continue
        code, roles = match.group(1), match.group(2).strip()
        if roles.startswith("every role except"):
            grants[code] = every_role - set(re.findall(r"[A-Z_]{4,}", roles))
        else:
            grants[code] = {role.strip() for role in roles.split(",")}
    return grants


def test_day4_permissions_and_grants_equal_the_plan_table(seeded):
    plan = _plan_grants()
    assert set(plan) == {
        "bank.read",
        "bank.accounts.manage",
        "bank.statements.import",
        "bank.reconciliations.prepare",
        "bank.reconciliations.approve",
        "gl.opening_balances.prepare",
        "gl.opening_balances.approve",
        "gl.account_recs.prepare",
        "gl.account_recs.review",
    }
    holders: dict[str, set[str]] = {}
    for permission_code, role_code in seeded.execute(
        text(
            "SELECT p.code, r.code FROM role_permissions rp "
            "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id"
        )
    ):
        holders.setdefault(permission_code, set()).add(role_code)
    for code, roles in plan.items():
        assert holders.get(code) == roles, code
    assert sum(len(roles) for roles in plan.values()) == 25
    total = seeded.scalar(text("SELECT count(*) FROM role_permissions"))
    assert total == 187 + 25 + 35 + 22 + 57  # + the 35 Day 5, 22 Day 6 and 57 Day 7 grants
    for code in plan:
        assert not holders[code] & {"SYS_ADMIN", "EMPLOYEE"}, code
    write_codes = {code for code in plan if code != "bank.read"}
    assert not any("AUDITOR" in holders[code] for code in write_codes)
    assert "AUDITOR" in holders["bank.read"]


def test_day4_permission_modules(seeded):
    modules = dict(seeded.execute(select(Permission.code, Permission.module)).all())
    assert {code: module for code, module in modules.items() if code.startswith("bank.")} == {
        "bank.read": "banking",
        "bank.accounts.manage": "banking",
        "bank.statements.import": "banking",
        "bank.reconciliations.prepare": "banking",
        "bank.reconciliations.approve": "banking",
    }
    assert (
        modules["gl.opening_balances.prepare"]
        == modules["gl.account_recs.review"]
        == "general_ledger"
    )


def test_preparing_and_approving_are_held_by_different_roles(seeded):
    plan = _plan_grants()
    assert not plan["gl.opening_balances.prepare"] & plan["gl.opening_balances.approve"]
    assert not plan["bank.reconciliations.prepare"] & plan["bank.reconciliations.approve"]


# --- determinism -----------------------------------------


def test_two_resets_give_identical_tables_by_sha256(engine):
    digests = []
    for reset in (False, True, True):
        report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=reset)
        assert report.ok
        with SessionLocal(bind=engine) as session:
            digests.append(table_digest(session))
    assert digests[0] == digests[1] == digests[2]


def test_reset_removes_bank_data_added_after_the_seed_and_reseeds_identically(engine):
    run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    with SessionLocal(bind=engine) as session:
        clean = table_digest(session)
        session.execute(
            text("UPDATE bank_accounts SET name = 'Renamed' WHERE code = 'BA-UK-GBP-01'")
        )
        session.execute(text("DELETE FROM reconciliation_rules WHERE id = 1"))
        session.commit()
    report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=True)
    assert report.ok
    with SessionLocal(bind=engine) as session:
        assert table_digest(session) == clean
        assert session.scalar(select(func.count()).select_from(AuditLog)) == 0
        assert session.scalar(select(func.count()).select_from(BankAccount)) == 15


def test_the_seed_is_refused_without_reset_once_bank_accounts_exist(engine):
    from app.demo_data.seed import SeedRefused

    run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    with pytest.raises(SeedRefused, match="bank_accounts"):
        run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
