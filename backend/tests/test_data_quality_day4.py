"""Day 4 data-quality checks: bank accounts, rules and mappings (master data, PASS on the seed) and
the reconciliation integrity checks (NOT APPLICABLE on the seed).

A seeded database is given a small clean reconciliation world (a statement with a bank-fee row, an
unidentified receipt and a duplicate; both adjustment journals posted through the ledger engine's
sub-ledger path; a suspense item cleared by a clearance journal; a match) so that every integrity
check is shown to PASS on clean data. Each check is then shown to FAIL on a hand-made corruption
applied the way a damaged database would allow (no triggers, no foreign keys, no checks).
"""

import shutil
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, create_db_engine
from app.demo_data.seed import ALEMBIC_INI, run_seed
from app.demo_data.validation import FAIL, NOT_APPLICABLE, PASS, run_data_quality
from app.demo_data.validation_day4 import DAY4_CHECKS
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import (
    BankAccount,
    BankStatement,
    BankTransaction,
    ChartOfAccount,
    Company,
    LedgerEntry,
    ReconciliationAdjustment,
    ReconciliationMatch,
    ReconciliationMatchItem,
    ReconciliationSession,
    SuspenseItem,
    User,
)

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
STAMP = datetime(2026, 11, 2, 9, 0, 0)

PLAN = "Bank accounts equal the plan"
LINKS = "Bank account GL links and currency"
RULES = "Reconciliation rules"
MAPPINGS = "Statement import mappings"
STATEMENTS = "Bank statement and transaction integrity"
JOURNALS = "Bank journal traceability"
MATCHES = "Reconciliation match integrity"
OPENING = "Opening balance journals"
MASTER_CHECKS = (PLAN, LINKS, RULES, MAPPINGS)
INTEGRITY_CHECKS = (STATEMENTS, JOURNALS, MATCHES, OPENING)


def _template(tmp_path_factory, name: str, build=None) -> Path:
    path = tmp_path_factory.mktemp(name) / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
        if build is not None:
            with SessionLocal(bind=engine) as session:
                build(session)
                session.commit()
    finally:
        engine.dispose()
    return path


def build_reconciliation_world(session: Session) -> None:
    """MCUK, BA-UK-GBP-01 (1010), October 2026: 3 rows (a fee, an unidentified receipt, a repeat
    of that receipt), bank charges and suspense adjustments posted, the suspense item cleared."""
    user = dict(session.execute(select(User.username, User.id)).all())
    mcuk = session.scalar(select(Company.id).where(Company.code == "MCUK"))
    gl = dict(session.execute(select(ChartOfAccount.code, ChartOfAccount.id)).all())
    account = session.scalars(select(BankAccount).where(BankAccount.code == "BA-UK-GBP-01")).one()
    harriet, richard = user["harriet.lowe"], user["richard.ashworth"]
    statement = BankStatement(
        company_id=mcuk,
        bank_account_id=account.id,
        mapping_id=None,
        statement_reference="STM-OCT-2026",
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        opening_balance_minor=1_000_000,
        closing_balance_minor=1_200_000,  # + 500,000 - 300,000 (the repeat is excluded)
        file_name="october.csv",
        file_sha256="a" * 64,
        rows_imported=3,
        duplicates_excluded=1,
        imported_by_user_id=harriet,
    )
    session.add(statement)
    session.flush()

    def row(number, txn_id, amount, reference, **extra):
        transaction = BankTransaction(
            company_id=mcuk,
            bank_account_id=account.id,
            statement_id=statement.id,
            row_number=number,
            bank_txn_id=txn_id,
            txn_date=date(2026, 10, 30),
            reference=reference,
            amount_minor=amount,
            currency_code="GBP",
            **extra,
        )
        session.add(transaction)
        session.flush()
        return transaction

    fee = row(1, "BT-9001", -300_000, "BANK FEE OCT")
    receipt = row(2, "BT-9002", 500_000, "UNIDENTIFIED RECEIPT")
    row(
        3,
        "BT-9002",
        500_000,
        "UNIDENTIFIED RECEIPT",
        status="duplicate",
        duplicate_of_id=receipt.id,
    )
    rec = ReconciliationSession(
        company_id=mcuk,
        bank_account_id=account.id,
        statement_id=statement.id,
        session_number="REC-UK-2026-0001",
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        prepared_by_user_id=harriet,
    )
    session.add(rec)
    session.flush()

    def journal(source, reference, lines):
        return post_subledger_journal(
            session,
            company_id=mcuk,
            source=source,
            source_reference=reference,
            gl_date=date(2026, 10, 31),
            description=source,
            lines=lines,
            prepared_by_user_id=harriet,
            approved_by_user_id=richard,
            posted_by_user_id=richard,
        )

    charges = journal(
        "bank_charges",
        "BT-9001",
        [
            SubledgerLine("6500", "Dr", "GBP", 300_000, "1.0000", bank_ref="BT-9001"),
            SubledgerLine("1010", "Cr", "GBP", 300_000, "1.0000", bank_ref="BT-9001"),
        ],
    )
    suspense = journal(
        "bank_suspense",
        "BT-9002",
        [
            SubledgerLine("1010", "Dr", "GBP", 500_000, "1.0000", bank_ref="BT-9002"),
            SubledgerLine("2900", "Cr", "GBP", 500_000, "1.0000", bank_ref="BT-9002"),
        ],
    )
    clearance = journal(
        "suspense_clearance",
        "BT-9002",
        [
            SubledgerLine("2900", "Dr", "GBP", 500_000, "1.0000", bank_ref="BT-9002"),
            SubledgerLine("4000", "Cr", "GBP", 500_000, "1.0000", bank_ref="BT-9002"),
        ],
    )
    for kind, posted_journal, total in (
        ("bank_charges", charges, 300_000),
        ("suspense", suspense, 500_000),
    ):
        session.add(
            ReconciliationAdjustment(
                session_id=rec.id,
                kind=kind,
                gl_date=date(2026, 10, 31),
                total_minor=total,
                status="posted",
                prepared_by_user_id=harriet,
                approved_by_user_id=richard,
                approved_at=STAMP,
                journal_id=posted_journal.id,
            )
        )
    session.add(
        SuspenseItem(
            company_id=mcuk,
            bank_account_id=account.id,
            bank_transaction_id=receipt.id,
            session_id=rec.id,
            amount_minor=500_000,
            currency_code="GBP",
            opened_on=date(2026, 10, 31),
            journal_id=suspense.id,
            status="cleared",
            clearing_account_id=gl["4000"],
            clearing_gl_date=date(2026, 10, 31),
            clearing_reason="Identified as a customer receipt",
            clearance_prepared_by_user_id=harriet,
            clearance_prepared_at=STAMP,
            clearance_approved_by_user_id=richard,
            clearance_approved_at=STAMP,
            clearing_journal_id=clearance.id,
        )
    )
    entry = session.scalars(
        select(LedgerEntry).where(
            LedgerEntry.journal_id == charges.id, LedgerEntry.account_id == gl["1010"]
        )
    ).one()
    match = ReconciliationMatch(
        session_id=rec.id, match_type="adjustment", rule="adjustment", created_by_user_id=harriet
    )
    session.add(match)
    session.flush()
    session.add_all(
        [
            ReconciliationMatchItem(match_id=match.id, bank_transaction_id=fee.id),
            ReconciliationMatchItem(match_id=match.id, ledger_entry_id=entry.id),
        ]
    )
    session.flush()


@pytest.fixture(scope="module")
def fresh_template(tmp_path_factory) -> Path:
    return _template(tmp_path_factory, "quality_day4_fresh")


@pytest.fixture(scope="module")
def world_template(tmp_path_factory) -> Path:
    return _template(tmp_path_factory, "quality_day4_world", build_reconciliation_world)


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
            triggers = connection.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
            for (name,) in triggers.fetchall():
                connection.execute(f'DROP TRIGGER "{name}"')
            for statement in statements:
                connection.execute(statement)
            connection.commit()
        finally:
            connection.close()
        opened.rollback()

    return apply


def result_of(session, name):
    (result,) = [r for r in run_data_quality(session).results if r.name == name]
    return result


def assert_fails(session, name, *fragments):
    result = result_of(session, name)
    assert result.status == FAIL, f"{name} should FAIL but was {result.status}: {result.note}"
    for fragment in fragments:
        assert any(fragment in detail for detail in result.failures), (fragment, result.failures)
    assert run_data_quality(session).ok is False


def gl_id(code: str) -> str:
    return f"(SELECT id FROM chart_of_accounts WHERE code = '{code}')"


# --- the fresh seed -----------------------------------------


def test_day4_checks_are_registered_once_each():
    assert [check.__name__ for check in DAY4_CHECKS] == [
        "check_bank_accounts_plan",
        "check_bank_account_links",
        "check_reconciliation_rules",
        "check_statement_mappings",
        "check_statement_integrity",
        "check_bank_journal_traceability",
        "check_match_integrity",
        "check_opening_balance_journals",
    ]


def test_master_data_checks_pass_on_the_fresh_seed_and_count_their_records(fresh):
    results = {r.name: r for r in run_data_quality(fresh).results}
    assert {name: results[name].status for name in MASTER_CHECKS} == {
        n: PASS for n in MASTER_CHECKS
    }
    assert [results[name].checked for name in (PLAN, LINKS, RULES)] == [15, 15, 15]
    assert results[MAPPINGS].checked == 30  # 15 accounts + 15 mappings


def test_integrity_checks_are_not_applicable_on_the_fresh_seed_never_pass(fresh):
    results = {r.name: r for r in run_data_quality(fresh).results}
    for name in INTEGRITY_CHECKS:
        assert results[name].status == NOT_APPLICABLE, name
        assert results[name].checked == 0
        assert results[name].note.startswith("no ")
    assert "Bank transaction integrity" not in results  # replaced by the real checks above
    assert run_data_quality(fresh).summary == "42 PASS, 0 FAIL, 30 NOT APPLICABLE"


# --- the clean reconciliation world -----------------------------------------


def test_the_clean_world_makes_every_integrity_check_applicable_and_pass(session):
    report = run_data_quality(session)
    results = {r.name: r for r in report.results}
    for name in (*MASTER_CHECKS, STATEMENTS, JOURNALS, MATCHES):
        assert results[name].status == PASS, (name, results[name].failures)
    assert results[STATEMENTS].checked == 1
    assert results[JOURNALS].checked == 3 + 2 + 1  # journals, adjustments, suspense item
    assert results[MATCHES].checked == 1
    assert results[OPENING].status == NOT_APPLICABLE  # no take-on journal in this world
    # only the checks that insist the seed itself stored no transactions object to the world
    assert {r.name for r in report.results if r.status == FAIL} == {
        "Record counts against plan",
        "General ledger starts empty",
        "Audit log empty after the seed",  # the bar journeys write audit rows
    }


# --- bank accounts -----------------------------------------


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "DELETE FROM bank_accounts WHERE code = 'BA-ME-GBP-01'",
            "bank account BA-ME-GBP-01 is missing",
        ),
        (
            f"UPDATE bank_accounts SET gl_account_id = {gl_id('1021')} WHERE code = 'BA-UK-GBP-01'",
            "bank account BA-UK-GBP-01: company/currency/GL account are",
        ),
        (
            "UPDATE bank_accounts SET currency_code = 'EUR' WHERE code = 'BA-UK-GBP-02'",
            "bank account BA-UK-GBP-02 names GBP but is in EUR",
        ),
        (
            "UPDATE bank_accounts SET masked_account_number = '12345678' "
            "WHERE code = 'BA-EU-EUR-01'",
            "bank account BA-EU-EUR-01: number is not masked",
        ),
        (
            "UPDATE bank_accounts SET bank_name = 'Barclays' WHERE code = 'BA-ME-AED-01'",
            "bank account BA-ME-AED-01: bank name is not labelled (demo)",
        ),
        (
            "UPDATE bank_accounts SET code = 'BA-EU-GBP-09' WHERE code = 'BA-UK-GBP-03'",
            "bank account BA-EU-GBP-09 does not carry the prefix of MCUK",
        ),
        (
            "UPDATE bank_accounts SET company_id = 99 WHERE code = 'BA-UK-USD-01'",
            "bank account BA-UK-USD-01 belongs to no existing company",
        ),
    ],
)
def test_bank_account_plan_check_fails_on_any_deviation(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, PLAN, fragment)


@pytest.mark.parametrize(
    ("statements", "fragment"),
    [
        (
            ("UPDATE bank_accounts SET currency_code = 'XXX' WHERE code = 'BA-UK-GBP-01'",),
            "bank account BA-UK-GBP-01: currency 'XXX'",
        ),
        (
            (
                f"UPDATE bank_accounts SET gl_account_id = {gl_id('6500')} "
                "WHERE code = 'BA-UK-GBP-01'",
            ),
            "GL account 6500 is not an active asset account",
        ),
        (
            ("UPDATE chart_of_accounts SET is_active = 0 WHERE code = '1040'",),
            "GL account 1040 is not an active asset account",
        ),
        (
            (
                f"UPDATE bank_accounts SET gl_account_id = {gl_id('1021')} "
                "WHERE code = 'BA-UK-GBP-01'",
            ),
            "GL account 1021 is named 'Bank – EUR payroll account', not a GBP bank account",
        ),
        (
            (
                f"UPDATE bank_accounts SET gl_account_id = {gl_id('1100')} "
                "WHERE code = 'BA-UK-GBP-01'",
            ),
            "not a GBP bank account",
        ),
        (
            ("UPDATE bank_accounts SET gl_account_id = 9999 WHERE code = 'BA-UK-GBP-01'",),
            "bank account BA-UK-GBP-01 is linked to no existing GL account",
        ),
    ],
)
def test_bank_account_link_check_fails_on_any_deviation(session, corrupt, statements, fragment):
    corrupt(*statements)
    assert_fails(session, LINKS, fragment)


def test_an_inactive_bank_account_may_point_at_an_inactive_gl_account(session, corrupt):
    corrupt(
        f"UPDATE bank_accounts SET is_active = 0 WHERE gl_account_id = {gl_id('1040')}",
        "UPDATE chart_of_accounts SET is_active = 0 WHERE code = '1040'",
    )
    assert result_of(session, LINKS).status == PASS


# --- rules and mappings -----------------------------------------


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "DELETE FROM reconciliation_rules WHERE bank_account_id = "
            "(SELECT id FROM bank_accounts WHERE code = 'BA-UK-GBP-01')",
            "bank account BA-UK-GBP-01 has 0 rules rows, expected 1",
        ),
        (
            "UPDATE reconciliation_rules SET date_tolerance_days = 99 WHERE id = 1",
            "tolerance 99",
        ),
        (
            "UPDATE reconciliation_rules SET fee_keywords = 'FEE,' WHERE id = 1",
            "fee keywords 'FEE,'",
        ),
        (
            f"UPDATE reconciliation_rules SET fee_account_id = {gl_id('1010')} WHERE id = 1",
            "fee account is not an active expense",
        ),
        (
            f"UPDATE reconciliation_rules SET suspense_account_id = {gl_id('4000')} WHERE id = 1",
            "suspense account is not usable",
        ),
        (
            "UPDATE reconciliation_rules SET suspense_account_id = (SELECT gl_account_id FROM "
            "bank_accounts WHERE id = 1) WHERE id = 1",
            "suspense account is not usable",
        ),
        (
            "UPDATE reconciliation_rules SET bank_account_id = 999 WHERE id = 1",
            "rules row for bank account id 999 that does not exist",
        ),
    ],
)
def test_rules_check_fails_on_any_deviation(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, RULES, fragment)


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "DELETE FROM statement_import_mappings WHERE bank_account_id = "
            "(SELECT id FROM bank_accounts WHERE code = 'BA-EU-EUR-02')",
            "bank account BA-EU-EUR-02 has no CSV mapping",
        ),
        (
            "UPDATE statement_import_mappings SET col_amount = NULL WHERE id = 1",
            "Give a signed amount column, or both a debit and a credit column",
        ),
        (
            "UPDATE statement_import_mappings SET date_format = 'MM/DD/YYYY' WHERE id = 1",
            "The date format must be one of",
        ),
        (
            "UPDATE statement_import_mappings SET col_date = col_reference WHERE id = 1",
            "a column is used twice",
        ),
        (
            "UPDATE statement_import_mappings SET bank_account_id = 999 WHERE id = 1",
            "mapping for bank account id 999 that does not exist",
        ),
    ],
)
def test_mapping_check_fails_on_any_deviation(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, MAPPINGS, fragment)


# --- statements and transactions -----------------------------------------


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "UPDATE bank_transactions SET currency_code = 'EUR' WHERE bank_txn_id = 'BT-9001'",
            "row 1: currency EUR is not GBP",
        ),
        (
            "UPDATE bank_transactions SET company_id = 2 WHERE bank_txn_id = 'BT-9001'",
            "row 1: company or bank account differs",
        ),
        (
            "UPDATE bank_statements SET duplicates_excluded = 0",
            "3 rows / 1 duplicates stored but 3 / 0 recorded",
        ),
        (
            "UPDATE bank_statements SET closing_balance_minor = 1200001",
            "opening 1000000 + rows 200000 != closing 1200001",
        ),
        (
            "UPDATE bank_statements SET company_id = 2",
            "company differs from that of bank account BA-UK-GBP-01",
        ),
        (
            "UPDATE bank_statements SET bank_account_id = 999",
            "bank account does not exist",
        ),
        (
            "UPDATE reconciliation_sessions SET bank_account_id = 2",
            "session REC-UK-2026-0001: company or bank account differs from its statement",
        ),
    ],
)
def test_statement_check_fails_on_any_deviation(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, STATEMENTS, fragment)


# --- bank-source journals -----------------------------------------


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "DELETE FROM reconciliation_adjustments WHERE kind = 'bank_charges'",
            "posted bank_charges journal BK-UK-2026-10-0001 traces to no adjustment",
        ),
        (
            "DELETE FROM reconciliation_adjustments WHERE kind = 'suspense'",
            "suspense item 1: its journal is not that of a posted suspense adjustment",
        ),
        (
            "DELETE FROM suspense_items",
            "posted suspense_clearance journal BK-UK-2026-10-0003 traces to no adjustment",
        ),
        (
            "UPDATE reconciliation_adjustments SET status = 'pending_approval' "
            "WHERE kind = 'bank_charges'",
            "bank_charges adjustment 1 is pending_approval but has a journal",
        ),
        (
            "UPDATE reconciliation_adjustments SET journal_id = 3 WHERE kind = 'bank_charges'",
            "journal BK-UK-2026-10-0003 is posted/suspense_clearance, expected posted/bank_charges",
        ),
        (
            "UPDATE reconciliation_adjustments SET journal_id = 999 WHERE kind = 'suspense'",
            "journal 999 does not exist",
        ),
        (
            "UPDATE journal_headers SET company_id = 2 WHERE journal_number = 'BK-UK-2026-10-0001'",
            "is of another company",
        ),
        (
            "UPDATE journal_headers SET journal_number = 'MJ-UK-2026-10-0009' "
            "WHERE journal_number = 'BK-UK-2026-10-0001'",
            "is not in the BK series",
        ),
        (
            "UPDATE journal_headers SET status = 'draft' "
            "WHERE journal_number = 'BK-UK-2026-10-0002'",
            "is draft/bank_suspense, expected posted/bank_suspense",
        ),
        (
            "UPDATE suspense_items SET clearing_journal_id = NULL",
            "suspense item 1 is cleared with clearing journal None",
        ),
        (
            "UPDATE suspense_items SET status = 'open'",
            "suspense item 1 is open with clearing journal 3",
        ),
        (
            "UPDATE suspense_items SET journal_id = 1",
            "its journal is not that of a posted suspense adjustment",
        ),
        (
            "UPDATE suspense_items SET company_id = 2",
            "company differs from its session",
        ),
    ],
)
def test_bank_journal_traceability_fails_on_any_deviation(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, JOURNALS, fragment)


# --- matches -----------------------------------------


def test_a_ledger_entry_in_two_active_matches_fails(session, corrupt):
    corrupt(
        "DROP INDEX uq_reconciliation_match_items_ledger_entry_id_active",
        "INSERT INTO reconciliation_matches (session_id, match_type, rule, status, "
        "created_by_user_id, created_at) VALUES (1, 'adjustment', 'adjustment', 'active', 1, "
        "'2026-11-02')",
        "INSERT INTO reconciliation_match_items (match_id, bank_transaction_id, is_active) "
        "VALUES (2, 2, 1)",
        "INSERT INTO reconciliation_match_items (match_id, ledger_entry_id, is_active) "
        "SELECT 2, ledger_entry_id, 1 FROM reconciliation_match_items WHERE id = 2",
    )
    assert_fails(session, MATCHES, "ledger entry 2 is in active matches 1 and 2")


def test_a_bank_transaction_in_two_active_matches_fails(session, corrupt):
    corrupt(
        "DROP INDEX uq_reconciliation_match_items_bank_transaction_id_active",
        "INSERT INTO reconciliation_matches (session_id, match_type, rule, status, "
        "created_by_user_id, created_at) VALUES (1, 'adjustment', 'adjustment', 'active', 1, "
        "'2026-11-02')",
        "INSERT INTO reconciliation_match_items (match_id, bank_transaction_id, is_active) "
        "VALUES (2, 1, 1)",
        "INSERT INTO reconciliation_match_items (match_id, ledger_entry_id, is_active) "
        "VALUES (2, 1, 1)",
    )
    assert_fails(session, MATCHES, "bank transaction 1 is in active matches 1 and 2")


@pytest.mark.parametrize(
    ("statement", "fragment"),
    [
        (
            "UPDATE reconciliation_match_items SET bank_transaction_id = 999 "
            "WHERE bank_transaction_id IS NOT NULL",
            "bank transaction 999 missing",
        ),
        (
            "UPDATE reconciliation_match_items SET ledger_entry_id = 999 "
            "WHERE ledger_entry_id IS NOT NULL",
            "ledger entry 999 does not exist",
        ),
        (
            "UPDATE bank_transactions SET bank_account_id = 2 WHERE id = 1",
            "bank transaction BT-9001 is on another account",
        ),
        (
            "UPDATE bank_transactions SET company_id = 2 WHERE id = 1",
            "bank transaction BT-9001 is on another account",
        ),
        (
            f"UPDATE ledger_entries SET account_id = {gl_id('6500')} WHERE id = "
            "(SELECT ledger_entry_id FROM reconciliation_match_items WHERE ledger_entry_id "
            "IS NOT NULL)",
            "is not on the GL account of BA-UK-GBP-01",
        ),
        (
            "UPDATE ledger_entries SET company_id = 2 WHERE id = "
            "(SELECT ledger_entry_id FROM reconciliation_match_items WHERE ledger_entry_id "
            "IS NOT NULL)",
            "is not on the GL account of BA-UK-GBP-01",
        ),
        (
            "UPDATE reconciliation_matches SET status = 'reversed'",
            "match 1 is reversed but has active items",
        ),
        (
            "UPDATE reconciliation_match_items SET is_active = 0 WHERE ledger_entry_id IS NOT NULL",
            "match 1 is active but lacks a bank row or a ledger line",
        ),
        (
            "UPDATE reconciliation_matches SET session_id = 999",
            "match 1: its session or bank account does not exist",
        ),
    ],
)
def test_match_check_fails_on_any_deviation(session, corrupt, statement, fragment):
    corrupt(statement)
    assert_fails(session, MATCHES, fragment)


def test_a_reversed_match_with_no_active_items_is_clean(session, corrupt):
    corrupt(
        "UPDATE reconciliation_matches SET status = 'reversed'",
        "UPDATE reconciliation_match_items SET is_active = 0",
    )
    assert result_of(session, MATCHES).status == PASS


# --- opening-balance journals -----------------------------------------


def _opening_journal(number: str, company: int, status: str = "posted") -> str:
    return (
        "INSERT INTO journal_headers (company_id, journal_number, source, journal_type, gl_date, "
        "period_id, description, currency_code, status, total_debit_minor, total_credit_minor, "
        "prepared_by_user_id, prepared_at, created_at, updated_at) VALUES "
        f"({company}, {number!r}, 'opening_balance', 'standard', '2026-09-30', 1, 'Take-on', "
        f"'GBP', '{status}', 0, 0, 1, '2026-11-02', '2026-11-02', '2026-11-02')"
    )


def test_one_live_opening_balance_journal_per_company_passes(session, corrupt):
    corrupt(
        _opening_journal("OB-UK-2026-09-0001", 1),
        _opening_journal("OB-UK-2026-09-0002", 1, "rejected"),
        _opening_journal("OB-EU-2026-09-0001", 2),
    )
    result = result_of(session, OPENING)
    assert result.status == PASS and result.checked == 3


def test_two_live_opening_balance_journals_in_one_company_fail(session, corrupt):
    corrupt(
        "DROP INDEX uq_journal_headers_opening_balance_live",
        _opening_journal("OB-UK-2026-09-0001", 1),
        _opening_journal("OB-UK-2026-09-0002", 1),
    )
    assert_fails(session, OPENING, "company MCUK has 2 live opening-balance journals")


def test_a_posted_opening_balance_journal_outside_the_ob_series_fails(session, corrupt):
    corrupt(_opening_journal("MJ-UK-2026-09-0001", 1))
    assert_fails(
        session, OPENING, "opening-balance journal MJ-UK-2026-09-0001 is not in the OB series"
    )
    corrupt(
        "UPDATE journal_headers SET journal_number = 'OB-EU-2026-09-0001' WHERE source = "
        "'opening_balance'"
    )
    assert_fails(session, OPENING, "is not in the OB series of its company")
