"""Day 4 P1 schema: the 12 banking tables, every CHECK and unique index, the banking triggers
(closed session frozen, bank transactions immutable, adjustment needs its journal) with raw SQL,
and migration 0004's banking section (upgrade, downgrade, refusal when rows exist).

Rows are inserted with raw SQL into a world that already holds the bar reconciliation (copied per
test from a template); each refused statement runs in a savepoint and must name the constraint or
trigger message it breaks, next to a valid row that is accepted.
"""

import ap_world
import bank_world
import gl_world
import pytest
from alembic import command
from bank_world import ensure_bank_account
from conftest import make_alembic_config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_gl_migration_day3 import DAY3_HEAD, _seed_day2_database

from app.database.session import create_db_engine
from app.models.banking import SESSION_SNAPSHOT_COLUMNS

world_template = gl_world.world_template
ap_template = ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon
bank = bank_world.bank

HEAD = "0004_day4_banking_reconciliation"  # the migration these tests exercise
NOW = "2026-10-31 09:00:00"
TABLES = {
    "bank_accounts",
    "reconciliation_rules",
    "statement_import_mappings",
    "bank_statements",
    "bank_transactions",
    "reconciliation_sessions",
    "reconciliation_matches",
    "reconciliation_match_items",
    "reconciliation_adjustments",
    "reconciliation_exceptions",
    "suspense_items",
    "balance_sheet_reconciliations",
}
BANKING_TRIGGERS = {
    *(
        f"trg_rec_{short}_closed_{event}"
        for short in ("matches", "exceptions", "adjustments", "match_items")
        for event in ("insert", "update", "delete")
    ),
    "trg_rec_sessions_closed_no_update",
    "trg_rec_sessions_closed_no_delete",
    "trg_bank_transactions_immutable",
    "trg_bank_transactions_no_delete",
    "trg_rec_adjustments_posted_needs_journal_insert",
    "trg_rec_adjustments_posted_needs_journal_update",
}


def run(bw, sql, **params):
    return bw.session.execute(text(sql), params)


def scalar(bw, sql, **params):
    return run(bw, sql, **params).scalar()


def insert(bw, table, values):
    columns = ", ".join(values)
    marks = ", ".join(f":{c}" for c in values)
    return run(bw, f"INSERT INTO {table} ({columns}) VALUES ({marks})", **values)


def refuse(bw, sql_or_table, fragment, values=None, **params):
    """The statement (raw SQL, or an INSERT of `values` into a table name) must fail with a message
    containing `fragment`; the savepoint is rolled back so the world is unchanged."""
    with pytest.raises(DBAPIError) as raised:
        with bw.session.begin_nested():
            if values is not None:
                insert(bw, sql_or_table, values)
            else:
                run(bw, sql_or_table, **params)
    assert fragment in str(raised.value.orig), str(raised.value.orig)


def accept(bw, table, values):
    with bw.session.begin_nested():
        insert(bw, table, values)


# --- base rows -------------------------------------------------------------------------------


def account_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "code": "BA-UK-GBP-77",
        "name": "Test account",
        "bank_name": "Synthetic Bank plc (demo)",
        "masked_account_number": "SYN-****0077",
        "currency_code": "GBP",
        "purpose": "operating",
        "gl_account_id": scalar(bw, "SELECT id FROM chart_of_accounts WHERE code = '1190'"),
        "is_active": 1,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


def txn_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "bank_account_id": bw.rec.bank_account_id,
        "statement_id": bw.rec.statement_id,
        "row_number": 99,
        "bank_txn_id": "ZZ-1",
        "txn_date": "2026-10-05",
        "reference": "X",
        "amount_minor": 100,
        "currency_code": "GBP",
        "status": "unmatched",
    }
    values.update(overrides)
    return values


def match_values(bw, **overrides):
    values = {
        "session_id": bw.rec.id,
        "match_type": "manual",
        "rule": "manual",
        "reason": "agreed to invoice",
        "status": "active",
        "created_by_user_id": bw.harriet,
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def exception_values(bw, **overrides):
    values = {
        "session_id": bw.rec.id,
        "exception_type": "unmatched_bank",
        "rule": "R4",
        "bank_transaction_id": bw.labels["S01"],
        "amount_minor": 5,
        "status": "open",
        "created_by_user_id": bw.harriet,
        "created_at": NOW,
    }
    values.update(overrides)
    return values


def adjustment_values(bw, **overrides):
    values = {
        "session_id": bw.rec.id,
        "kind": "bank_charges",
        "gl_date": "2026-10-31",
        "total_minor": 7000,
        "status": "pending_approval",
        "prepared_by_user_id": bw.harriet,
        "prepared_at": NOW,
    }
    values.update(overrides)
    return values


def a_journal_id(bw):
    return scalar(bw, "SELECT id FROM journal_headers ORDER BY id LIMIT 1")


def second_journal_id(bw):
    return scalar(bw, "SELECT id FROM journal_headers ORDER BY id LIMIT 1 OFFSET 1")


def close_session(bw):
    """Sign the session off with raw SQL (what P2's sign-off will do): all figures, two users."""
    figures = {column: 1 for column in SESSION_SNAPSHOT_COLUMNS}
    sets = ", ".join(f"{c} = :{c}" for c in figures)
    run(
        bw,
        "UPDATE reconciliation_sessions SET status = 'closed', submitted_by_user_id = :h, "
        f"submitted_at = :n, signed_off_by_user_id = :r, signed_off_at = :n, {sets} WHERE id = :id",
        h=bw.harriet,
        r=bw.richard,
        n=NOW,
        id=bw.rec.id,
        **figures,
    )


# --- tables ----------------------------------------------------------------------------------


def test_the_twelve_banking_tables_exist_and_the_world_has_the_bar_rows(recon):
    names = {n for (n,) in run(recon, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert TABLES <= names
    assert scalar(recon, "SELECT count(*) FROM bank_transactions") == 11
    assert scalar(recon, "SELECT count(*) FROM reconciliation_rules") == 1
    assert scalar(recon, "SELECT count(*) FROM statement_import_mappings") == 1


def test_the_banking_triggers_are_all_present(recon):
    names = {
        n
        for (n,) in run(
            recon,
            "SELECT name FROM sqlite_master WHERE type = 'trigger' "
            "AND (name GLOB 'trg_rec_*' OR name GLOB 'trg_bank_*')",
        )
    }
    assert names == BANKING_TRIGGERS and len(names) == 18


# --- bank_accounts / rules / mappings --------------------------------------------------------


@pytest.mark.parametrize(
    "overrides,fragment",
    [
        ({"code": "BA-UK-GBP-1"}, "ck_bank_accounts_code_format"),
        ({"code": "BA-UK-GBP-001"}, "ck_bank_accounts_code_format"),
        ({"code": "ba-uk-gbp-77"}, "ck_bank_accounts_code_format"),
        ({"code": "BA-XX-GBP-77"}, "ck_bank_accounts_code_format"),
        ({"code": "BA-UK-EUR-77"}, "ck_bank_accounts_code_matches_currency"),
        ({"purpose": "savings"}, "ck_bank_accounts_purpose_values"),
        ({"name": "  "}, "ck_bank_accounts_name_not_blank"),
        ({"bank_name": ""}, "ck_bank_accounts_bank_name_not_blank"),
        ({"masked_account_number": " "}, "ck_bank_accounts_masked_number_not_blank"),
        ({"code": "BA-UK-GBP-01"}, "UNIQUE constraint failed: bank_accounts.code"),
        ({"currency_code": "ZZZ", "code": "BA-UK-ZZZ-77"}, "FOREIGN KEY"),
    ],
)
def test_bank_account_checks(recon, overrides, fragment):
    refuse(recon, "bank_accounts", fragment, account_values(recon, **overrides))
    accept(recon, "bank_accounts", account_values(recon))


def test_a_gl_account_belongs_to_one_bank_account_per_company(recon):
    gl = scalar(recon, "SELECT gl_account_id FROM bank_accounts WHERE code = 'BA-UK-GBP-01'")
    refuse(
        recon,
        "bank_accounts",
        "UNIQUE constraint failed: bank_accounts.company_id, bank_accounts.gl_account_id",
        account_values(recon, gl_account_id=gl),
    )
    other_company = recon.company_ids["MIEG"]
    accept(
        recon,
        "bank_accounts",
        account_values(recon, company_id=other_company, code="BA-EU-GBP-77", gl_account_id=gl),
    )


@pytest.mark.parametrize(
    "overrides,fragment",
    [
        ({"date_tolerance_days": 32}, "ck_reconciliation_rules_date_tolerance_range"),
        ({"date_tolerance_days": -1}, "ck_reconciliation_rules_date_tolerance_range"),
        ({"fee_keywords": " "}, "ck_reconciliation_rules_fee_keywords_not_blank"),
    ],
)
def test_rule_checks_and_one_rules_row_per_account(recon, overrides, fragment):
    account_id = insert_account(recon)
    base = {
        "bank_account_id": account_id,
        "date_tolerance_days": 3,
        "fee_keywords": "FEE",
        "fee_account_id": scalar(recon, "SELECT id FROM chart_of_accounts WHERE code = '6500'"),
        "suspense_account_id": scalar(
            recon, "SELECT id FROM chart_of_accounts WHERE code = '2900'"
        ),
        "updated_at": NOW,
    }
    refuse(recon, "reconciliation_rules", fragment, {**base, **overrides})
    accept(recon, "reconciliation_rules", base)
    refuse(
        recon,
        "reconciliation_rules",
        "UNIQUE constraint failed: reconciliation_rules.bank_account_id",
        base,
    )


def insert_account(bw, **overrides):
    insert(bw, "bank_accounts", account_values(bw, **overrides))
    return scalar(
        bw, "SELECT id FROM bank_accounts WHERE code = :c", c=overrides.get("code", "BA-UK-GBP-77")
    )


def mapping_values(bw, **overrides):
    values = {
        "bank_account_id": bw.rec.bank_account_id,
        "name": "Other mapping",
        "has_header": 1,
        "delimiter": ",",
        "date_format": "YYYY-MM-DD",
        "col_bank_txn_id": "Id",
        "col_date": "Date",
        "col_reference": "Ref",
        "col_amount": "Amount",
        "col_debit": None,
        "col_credit": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize(
    "overrides,fragment",
    [
        ({"delimiter": "|"}, "ck_statement_import_mappings_delimiter_values"),
        ({"date_format": "MM/DD/YYYY"}, "ck_statement_import_mappings_date_format_values"),
        ({"col_amount": None}, "ck_statement_import_mappings_amount_xor_debit_credit"),
        (
            {"col_debit": "D", "col_credit": "C"},
            "ck_statement_import_mappings_amount_xor_debit_credit",
        ),
        (
            {"col_amount": None, "col_debit": "D"},
            "ck_statement_import_mappings_amount_xor_debit_credit",
        ),
        ({"name": " "}, "ck_statement_import_mappings_name_not_blank"),
        (
            {"name": "Standard CSV (Transaction ID, Date, Reference, Amount)"},
            "UNIQUE constraint failed: statement_import_mappings.bank_account_id",
        ),
    ],
)
def test_mapping_checks(recon, overrides, fragment):
    refuse(recon, "statement_import_mappings", fragment, mapping_values(recon, **overrides))
    accept(recon, "statement_import_mappings", mapping_values(recon))
    accept(
        recon,
        "statement_import_mappings",
        mapping_values(
            recon,
            name="Debit credit",
            delimiter="\t",
            col_amount=None,
            col_debit="D",
            col_credit="C",
        ),
    )


# --- statements and bank transactions ---------------------------------------------------------


def test_statement_checks(recon):
    base = {
        "company_id": recon.mcuk,
        "bank_account_id": recon.rec.bank_account_id,
        "statement_reference": "S-2",
        "period_start": "2026-11-01",
        "period_end": "2026-11-30",
        "opening_balance_minor": 0,
        "closing_balance_minor": 0,
        "file_name": "f.csv",
        "file_sha256": "a" * 64,
        "rows_imported": 1,
        "duplicates_excluded": 0,
        "imported_by_user_id": recon.harriet,
        "imported_at": NOW,
    }
    refuse(
        recon,
        "bank_statements",
        "ck_bank_statements_period_ordered",
        {**base, "period_end": "2026-10-31"},
    )
    refuse(
        recon,
        "bank_statements",
        "ck_bank_statements_file_sha256_length",
        {**base, "file_sha256": "abc"},
    )
    refuse(
        recon,
        "bank_statements",
        "ck_bank_statements_counts_non_negative",
        {**base, "rows_imported": -1},
    )
    refuse(
        recon,
        "bank_statements",
        "ck_bank_statements_duplicates_within_rows",
        {**base, "duplicates_excluded": 2},
    )
    same_hash = scalar(recon, "SELECT file_sha256 FROM bank_statements")
    refuse(
        recon,
        "bank_statements",
        "UNIQUE constraint failed: bank_statements.bank_account_id, bank_statements.file_sha256",
        {**base, "file_sha256": same_hash},
    )
    accept(recon, "bank_statements", base)


@pytest.mark.parametrize(
    "overrides,fragment",
    [
        ({"amount_minor": 0}, "ck_bank_transactions_amount_non_zero"),
        ({"status": "bogus"}, "ck_bank_transactions_status_values"),
        ({"duplicate_of_id": 1}, "ck_bank_transactions_duplicate_has_original"),
        ({"status": "duplicate"}, "ck_bank_transactions_duplicate_has_original"),
        ({"bank_txn_id": "X" * 31}, "ck_bank_transactions_bank_txn_id_length"),
        ({"bank_txn_id": ""}, "ck_bank_transactions_bank_txn_id_length"),
        ({"reference": "R" * 201}, "ck_bank_transactions_reference_length"),
        ({"row_number": 0}, "ck_bank_transactions_row_number_positive"),
        ({"row_number": 1}, "UNIQUE constraint failed: bank_transactions.statement_id"),
        ({"bank_txn_id": "BT-1001"}, "UNIQUE constraint failed: bank_transactions.bank_account_id"),
    ],
)
def test_bank_transaction_checks(recon, overrides, fragment):
    refuse(recon, "bank_transactions", fragment, txn_values(recon, **overrides))
    accept(recon, "bank_transactions", txn_values(recon))


def test_a_duplicate_may_repeat_a_transaction_id_but_a_live_row_may_not(recon):
    original = recon.labels["S01"]
    accept(
        recon,
        "bank_transactions",
        txn_values(recon, bank_txn_id="BT-1001", status="duplicate", duplicate_of_id=original),
    )
    assert (
        scalar(recon, "SELECT count(*) FROM bank_transactions WHERE bank_txn_id = 'BT-1001'") == 2
    )


def test_bank_transactions_are_immutable_except_status(recon):
    row = recon.labels["S05"]
    for column, value in (
        ("amount_minor", 1),
        ("bank_txn_id", "CHANGED"),
        ("txn_date", "2026-10-06"),
        ("reference", "CHANGED"),
        ("statement_id", recon.rec.statement_id + 1),
        ("row_number", 50),
        ("currency_code", "EUR"),
        ("bank_account_id", 99),
        ("company_id", 99),
    ):
        refuse(
            recon,
            f"UPDATE bank_transactions SET {column} = :v WHERE id = :id",
            "bank transactions are immutable except their status",
            v=value,
            id=row,
        )
    run(recon, "UPDATE bank_transactions SET status = 'matched' WHERE id = :id", id=row)
    assert scalar(recon, "SELECT status FROM bank_transactions WHERE id = :id", id=row) == "matched"
    refuse(recon, "DELETE FROM bank_transactions WHERE id = :id", "cannot be deleted", id=row)
    duplicate = recon.labels["S03"]
    refuse(
        recon,
        "UPDATE bank_transactions SET status = 'unmatched' WHERE id = :id",
        "ck_bank_transactions_duplicate_has_original",
        id=duplicate,
    )


# --- sessions --------------------------------------------------------------------------------


def test_a_closed_session_needs_a_sign_off_and_all_figures_and_an_open_one_has_none(recon):
    refuse(
        recon,
        "UPDATE reconciliation_sessions SET status = 'closed' WHERE id = :id",
        "ck_reconciliation_sessions_closed_has_signoff_and_snapshot",
        id=recon.rec.id,
    )
    refuse(
        recon,
        "UPDATE reconciliation_sessions SET statement_closing_minor = 5 WHERE id = :id",
        "ck_reconciliation_sessions_snapshot_only_when_closed",
        id=recon.rec.id,
    )
    refuse(
        recon,
        "UPDATE reconciliation_sessions SET status = 'pending_signoff' WHERE id = :id",
        "ck_reconciliation_sessions_pending_has_submitter",
        id=recon.rec.id,
    )
    refuse(
        recon,
        "UPDATE reconciliation_sessions SET status = 'bogus' WHERE id = :id",
        "ck_reconciliation_sessions_status_values",
        id=recon.rec.id,
    )


def test_sign_off_must_differ_from_preparer_and_submitter(recon):
    figures = {column: 1 for column in SESSION_SNAPSHOT_COLUMNS}
    sets = ", ".join(f"{c} = :{c}" for c in figures)
    template = (
        "UPDATE reconciliation_sessions SET status = 'closed', submitted_by_user_id = :sub, "
        "submitted_at = :n, signed_off_by_user_id = :off, signed_off_at = :n, "
        f"{sets} WHERE id = :id"
    )
    common = {"n": NOW, "id": recon.rec.id, **figures}
    refuse(
        recon,
        template,
        "ck_reconciliation_sessions_signoff_not_preparer",
        sub=recon.richard,
        off=recon.harriet,
        **common,
    )
    other = recon.u("james.holloway")
    refuse(
        recon,
        template,
        "ck_reconciliation_sessions_signoff_not_submitter",
        sub=other,
        off=other,
        **common,
    )
    run(recon, template, sub=recon.harriet, off=recon.richard, **common)
    assert (
        scalar(recon, "SELECT status FROM reconciliation_sessions WHERE id = :id", id=recon.rec.id)
        == "closed"
    )


def test_a_closed_session_is_frozen_with_its_snapshot(recon):
    close_session(recon)
    message = "closed reconciliation session"
    for column, value in (
        ("statement_closing_minor", 2),
        ("unreconciled_difference_minor", 2),
        ("status", "in_progress"),
        ("signed_off_by_user_id", recon.u("james.holloway")),
        ("session_number", "REC-UK-2026-9999"),
        ("rejection_reason", "x"),
    ):
        refuse(
            recon,
            f"UPDATE reconciliation_sessions SET {column} = :v WHERE id = :id",
            message,
            v=value,
            id=recon.rec.id,
        )
    refuse(recon, "DELETE FROM reconciliation_sessions WHERE id = :id", message, id=recon.rec.id)


def test_everything_under_a_closed_session_is_frozen(recon):
    match_id = scalar(recon, "SELECT id FROM reconciliation_matches LIMIT 1")
    item_id = scalar(
        recon, "SELECT id FROM reconciliation_match_items WHERE match_id = :m LIMIT 1", m=match_id
    )
    exception_id = scalar(
        recon, "SELECT id FROM reconciliation_exceptions WHERE status = 'open' LIMIT 1"
    )
    adjustment = adjustment_values(recon)
    insert(recon, "reconciliation_adjustments", adjustment)
    adjustment_id = scalar(recon, "SELECT id FROM reconciliation_adjustments LIMIT 1")
    close_session(recon)
    frozen = "are frozen"
    refuse(recon, "reconciliation_matches", frozen, match_values(recon))
    refuse(
        recon,
        "UPDATE reconciliation_matches SET reason = 'changed reason' WHERE id = :id",
        frozen,
        id=match_id,
    )
    refuse(recon, "DELETE FROM reconciliation_matches WHERE id = :id", frozen, id=match_id)
    refuse(
        recon,
        "reconciliation_match_items",
        frozen,
        {"match_id": match_id, "ledger_entry_id": recon.labels["L8"], "is_active": 1},
    )
    refuse(
        recon,
        "UPDATE reconciliation_match_items SET is_active = 0 WHERE id = :id",
        frozen,
        id=item_id,
    )
    refuse(recon, "DELETE FROM reconciliation_match_items WHERE id = :id", frozen, id=item_id)
    refuse(recon, "reconciliation_exceptions", frozen, exception_values(recon))
    refuse(
        recon,
        "UPDATE reconciliation_exceptions SET status = 'resolved' WHERE id = :id",
        frozen,
        id=exception_id,
    )
    refuse(recon, "DELETE FROM reconciliation_exceptions WHERE id = :id", frozen, id=exception_id)
    refuse(recon, "reconciliation_adjustments", frozen, adjustment_values(recon, kind="suspense"))
    refuse(
        recon,
        "UPDATE reconciliation_adjustments SET total_minor = 1 WHERE id = :id",
        frozen,
        id=adjustment_id,
    )
    refuse(recon, "DELETE FROM reconciliation_adjustments WHERE id = :id", frozen, id=adjustment_id)


def test_an_open_session_still_accepts_changes_under_it(recon):
    accept(recon, "reconciliation_matches", match_values(recon))
    exception_id = scalar(
        recon, "SELECT id FROM reconciliation_exceptions WHERE status = 'open' LIMIT 1"
    )
    run(recon, "UPDATE reconciliation_exceptions SET note = 'seen' WHERE id = :id", id=exception_id)
    accept(recon, "reconciliation_adjustments", adjustment_values(recon))


# --- matches and items -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides,fragment",
    [
        ({"match_type": "bogus"}, "ck_reconciliation_matches_match_type_values"),
        ({"rule": "R9"}, "ck_reconciliation_matches_rule_values"),
        ({"status": "bogus"}, "ck_reconciliation_matches_status_values"),
        ({"match_type": "auto", "rule": "manual"}, "ck_reconciliation_matches_type_matches_rule"),
        ({"match_type": "manual", "rule": "R1"}, "ck_reconciliation_matches_type_matches_rule"),
        (
            {"match_type": "adjustment", "rule": "manual"},
            "ck_reconciliation_matches_type_matches_rule",
        ),
        ({"reason": None}, "ck_reconciliation_matches_manual_has_reason"),
        ({"reason": "four"}, "ck_reconciliation_matches_manual_has_reason"),
        ({"reason": "x" * 501}, "ck_reconciliation_matches_manual_has_reason"),
        ({"rule": "R2_confirmed", "reason": None}, "ck_reconciliation_matches_manual_has_reason"),
        ({"status": "reversed"}, "ck_reconciliation_matches_reversed_has_who_when_why"),
    ],
)
def test_match_checks(recon, overrides, fragment):
    refuse(recon, "reconciliation_matches", fragment, match_values(recon, **overrides))
    accept(recon, "reconciliation_matches", match_values(recon))
    accept(
        recon,
        "reconciliation_matches",
        match_values(recon, match_type="auto", rule="R1", reason=None),
    )
    accept(
        recon,
        "reconciliation_matches",
        match_values(recon, match_type="adjustment", rule="adjustment", reason=None),
    )
    accept(recon, "reconciliation_matches", match_values(recon, rule="R2_confirmed"))
    accept(
        recon,
        "reconciliation_matches",
        match_values(
            recon,
            status="reversed",
            reversed_by_user_id=recon.richard,
            reversed_at=NOW,
            reversal_reason="undone",
        ),
    )


def test_match_items_name_exactly_one_side(recon):
    insert(recon, "reconciliation_matches", match_values(recon))
    match_id = scalar(recon, "SELECT max(id) FROM reconciliation_matches")
    refuse(
        recon,
        "reconciliation_match_items",
        "ck_reconciliation_match_items_exactly_one_side",
        {"match_id": match_id, "is_active": 1},
    )
    refuse(
        recon,
        "reconciliation_match_items",
        "ck_reconciliation_match_items_exactly_one_side",
        {
            "match_id": match_id,
            "bank_transaction_id": recon.labels["S05"],
            "ledger_entry_id": recon.labels["L8"],
            "is_active": 1,
        },
    )


def test_a_ledger_entry_and_a_bank_row_are_in_at_most_one_active_match(recon):
    insert(recon, "reconciliation_matches", match_values(recon))
    match_id = scalar(recon, "SELECT max(id) FROM reconciliation_matches")
    refuse(
        recon,
        "reconciliation_match_items",
        "UNIQUE constraint failed: reconciliation_match_items.ledger_entry_id",
        {"match_id": match_id, "ledger_entry_id": recon.labels["L1"], "is_active": 1},
    )
    refuse(
        recon,
        "reconciliation_match_items",
        "UNIQUE constraint failed: reconciliation_match_items.bank_transaction_id",
        {"match_id": match_id, "bank_transaction_id": recon.labels["S01"], "is_active": 1},
    )
    # free line and row: accepted; an inactive (reversed) item may repeat an entry
    accept(
        recon,
        "reconciliation_match_items",
        {"match_id": match_id, "ledger_entry_id": recon.labels["L8"], "is_active": 1},
    )
    accept(
        recon,
        "reconciliation_match_items",
        {"match_id": match_id, "ledger_entry_id": recon.labels["L1"], "is_active": 0},
    )
    accept(
        recon,
        "reconciliation_match_items",
        {"match_id": match_id, "bank_transaction_id": recon.labels["S01"], "is_active": 0},
    )


# --- exceptions ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides,fragment",
    [
        ({"exception_type": "bogus"}, "ck_reconciliation_exceptions_type_values"),
        ({"rule": "R9"}, "ck_reconciliation_exceptions_rule_values"),
        ({"status": "bogus"}, "ck_reconciliation_exceptions_status_values"),
        ({"rule": "R3"}, "ck_reconciliation_exceptions_type_matches_rule"),
        ({"exception_type": "bank_fee"}, "ck_reconciliation_exceptions_type_matches_rule"),
        ({"bank_transaction_id": None}, "ck_reconciliation_exceptions_names_a_row_or_a_line"),
        ({"status": "resolved"}, "ck_reconciliation_exceptions_resolved_has_who_and_when"),
    ],
)
def test_exception_checks(recon, overrides, fragment):
    refuse(recon, "reconciliation_exceptions", fragment, exception_values(recon, **overrides))
    accept(recon, "reconciliation_exceptions", exception_values(recon))
    accept(
        recon,
        "reconciliation_exceptions",
        exception_values(
            recon, exception_type="currency_mismatch", rule="currency", bank_transaction_id=None,
            ledger_entry_id=recon.labels["L8"], status="timing",
        ),
    )  # fmt: skip


# --- adjustments -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides,fragment",
    [
        ({"kind": "bogus"}, "ck_reconciliation_adjustments_kind_values"),
        ({"status": "bogus"}, "ck_reconciliation_adjustments_status_values"),
        ({"total_minor": 0}, "ck_reconciliation_adjustments_total_positive"),
        (
            {"approved_by_user_id": 6, "approved_at": NOW},
            "ck_reconciliation_adjustments_approver_not_preparer",
        ),
        ({"status": "rejected"}, "ck_reconciliation_adjustments_rejected_has_who_and_why"),
    ],
)
def test_adjustment_checks(recon, overrides, fragment):
    if "approved_by_user_id" in overrides:
        overrides = {
            **overrides,
            "approved_by_user_id": recon.harriet,
            "journal_id": a_journal_id(recon),
        }
    refuse(recon, "reconciliation_adjustments", fragment, adjustment_values(recon, **overrides))
    accept(recon, "reconciliation_adjustments", adjustment_values(recon))


def test_an_approved_or_posted_adjustment_needs_its_journal(recon):
    message = "an approved or posted adjustment needs its journal"
    posted = {"status": "posted", "approved_by_user_id": recon.richard, "approved_at": NOW}
    refuse(recon, "reconciliation_adjustments", message, adjustment_values(recon, **posted))
    refuse(
        recon,
        "reconciliation_adjustments",
        message,
        adjustment_values(recon, approved_by_user_id=recon.richard, approved_at=NOW),
    )
    accept(
        recon,
        "reconciliation_adjustments",
        adjustment_values(recon, journal_id=a_journal_id(recon), **posted),
    )
    insert(recon, "reconciliation_adjustments", adjustment_values(recon, kind="suspense"))
    pending = scalar(recon, "SELECT max(id) FROM reconciliation_adjustments")
    refuse(
        recon,
        "UPDATE reconciliation_adjustments SET status = 'posted', approved_by_user_id = :r, "
        "approved_at = :n WHERE id = :id",
        message,
        r=recon.richard,
        n=NOW,
        id=pending,
    )
    run(
        recon,
        "UPDATE reconciliation_adjustments SET status = 'posted', approved_by_user_id = :r, "
        "approved_at = :n, journal_id = :j WHERE id = :id",
        r=recon.richard, n=NOW, j=second_journal_id(recon), id=pending,
    )  # fmt: skip


def test_a_journal_belongs_to_one_adjustment(recon):
    journal = a_journal_id(recon)
    insert(recon, "reconciliation_adjustments", adjustment_values(recon, journal_id=journal))
    refuse(
        recon,
        "reconciliation_adjustments",
        "UNIQUE constraint failed: reconciliation_adjustments.journal_id",
        adjustment_values(recon, kind="suspense", journal_id=journal),
    )


# --- suspense items and balance sheet reconciliations -----------------------------------------


def suspense_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "bank_account_id": bw.rec.bank_account_id,
        "bank_transaction_id": bw.labels["S05"],
        "session_id": bw.rec.id,
        "amount_minor": 240000,
        "currency_code": "GBP",
        "opened_on": "2026-10-31",
        "journal_id": a_journal_id(bw),
        "status": "open",
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize(
    "overrides,fragment",
    [
        ({"status": "bogus"}, "ck_suspense_items_status_values"),
        ({"amount_minor": 0}, "ck_suspense_items_amount_non_zero"),
        (
            {"clearance_prepared_by_user_id": 6, "clearance_approved_by_user_id": 6},
            "ck_suspense_items_clearance_approver_not_preparer",
        ),
        ({"clearing_reason": "four"}, "ck_suspense_items_clearing_reason_length"),
        ({"status": "cleared"}, "ck_suspense_items_cleared_has_journal_and_approver"),
        ({"status": "pending_clearance"}, "ck_suspense_items_clearance_has_target_and_preparer"),
    ],
)
def test_suspense_item_checks(recon, overrides, fragment):
    overrides = {k: (recon.harriet if v == 6 else v) for k, v in overrides.items()}
    refuse(recon, "suspense_items", fragment, suspense_values(recon, **overrides))
    accept(recon, "suspense_items", suspense_values(recon))


def test_a_bank_row_opens_one_suspense_item(recon):
    insert(recon, "suspense_items", suspense_values(recon))
    refuse(
        recon,
        "suspense_items",
        "UNIQUE constraint failed: suspense_items.bank_transaction_id",
        suspense_values(recon),
    )


def bsr_values(bw, **overrides):
    values = {
        "company_id": bw.mcuk,
        "account_id": scalar(bw, "SELECT id FROM chart_of_accounts WHERE code = '1200'"),
        "period_id": scalar(
            bw,
            "SELECT id FROM financial_periods WHERE company_id = :c AND name = 'Oct 2026'",
            c=bw.mcuk,
        ),
        "gl_balance_minor": 1000,
        "support_source": "manual",
        "supporting_balance_minor": 1000,
        "difference_minor": 0,
        "currency_code": "GBP",
        "explanation": "agreed to schedule",
        "status": "prepared",
        "prepared_by_user_id": bw.u("james.holloway"),
        "prepared_at": NOW,
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize(
    "overrides,fragment",
    [
        ({"support_source": "bogus"}, "ck_balance_sheet_reconciliations_support_source_values"),
        ({"status": "bogus"}, "ck_balance_sheet_reconciliations_status_values"),
        (
            {"difference_minor": 5},
            "ck_balance_sheet_reconciliations_difference_equals_gl_less_support",
        ),
        (
            {"supporting_balance_minor": 900},
            "ck_balance_sheet_reconciliations_difference_equals_gl_less_support",
        ),
        (
            {"status": "reviewed"},
            "ck_balance_sheet_reconciliations_reviewed_has_reviewer_and_agrees",
        ),
        ({"explanation": "x" * 1001}, "ck_balance_sheet_reconciliations_explanation_length"),
        ({"status": "rejected"}, "ck_balance_sheet_reconciliations_rejected_has_who_and_why"),
    ],
)
def test_balance_sheet_reconciliation_checks(recon, overrides, fragment):
    refuse(recon, "balance_sheet_reconciliations", fragment, bsr_values(recon, **overrides))
    accept(recon, "balance_sheet_reconciliations", bsr_values(recon))


def test_a_reviewed_rec_needs_a_different_reviewer_and_zero_difference(recon):
    james = recon.u("james.holloway")
    reviewed = {"status": "reviewed", "reviewed_by_user_id": recon.richard, "reviewed_at": NOW}
    accept(recon, "balance_sheet_reconciliations", bsr_values(recon, **reviewed))
    refuse(
        recon,
        "balance_sheet_reconciliations",
        "ck_balance_sheet_reconciliations_reviewer_not_preparer",
        bsr_values(
            recon,
            account_id=scalar(recon, "SELECT id FROM chart_of_accounts WHERE code = '1210'"),
            status="reviewed",
            reviewed_by_user_id=james,
            reviewed_at=NOW,
        ),
    )
    refuse(
        recon,
        "balance_sheet_reconciliations",
        "ck_balance_sheet_reconciliations_reviewed_has_reviewer_and_agrees",
        bsr_values(
            recon,
            account_id=scalar(recon, "SELECT id FROM chart_of_accounts WHERE code = '1210'"),
            supporting_balance_minor=900,
            difference_minor=100,
            **reviewed,
        ),
    )


def test_one_live_rec_per_company_account_and_period_and_a_rejected_one_frees_it(recon):
    insert(recon, "balance_sheet_reconciliations", bsr_values(recon))
    refuse(
        recon,
        "balance_sheet_reconciliations",
        "UNIQUE constraint failed: balance_sheet_reconciliations.company_id",
        bsr_values(recon),
    )
    run(
        recon,
        "UPDATE balance_sheet_reconciliations SET status = 'rejected', rejected_by_user_id = :r, "
        "rejected_at = :n, rejection_reason = 'wrong support'",
        r=recon.richard,
        n=NOW,
    )
    accept(recon, "balance_sheet_reconciliations", bsr_values(recon))


# --- migration -------------------------------------------------------------------------------


def _tables_and_triggers(database_url):
    engine = create_db_engine(database_url)
    try:
        with engine.connect() as connection:
            tables = {
                n
                for (n,) in connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type='table'")
                )
            }
            triggers = {
                n
                for (n,) in connection.execute(
                    text(
                        "SELECT name FROM sqlite_master WHERE type='trigger' "
                        "AND (name GLOB 'trg_rec_*' OR name GLOB 'trg_bank_*')"
                    )
                )
            }
            indexes = {
                n
                for (n,) in connection.execute(
                    text("SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'uq_%'")
                )
            }
            version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        return tables, triggers, indexes, version
    finally:
        engine.dispose()


def test_upgrade_creates_the_banking_tables_triggers_and_indexes_and_downgrade_removes_them(
    database_url, alembic_config
):
    command.upgrade(alembic_config, HEAD)
    tables, triggers, indexes, version = _tables_and_triggers(database_url)
    assert TABLES <= tables and triggers == BANKING_TRIGGERS and version == HEAD
    assert {
        "uq_bank_transactions_bank_account_id_bank_txn_id_live",
        "uq_reconciliation_match_items_ledger_entry_id_active",
        "uq_reconciliation_match_items_bank_transaction_id_active",
        "uq_balance_sheet_reconciliations_company_id_account_id_period_id_live",
    } <= indexes
    command.downgrade(alembic_config, DAY3_HEAD)
    tables, triggers, indexes, version = _tables_and_triggers(database_url)
    assert not TABLES & tables and triggers == set() and version == DAY3_HEAD
    assert not any("bank_txn" in i or "match_items" in i or "balance_sheet" in i for i in indexes)
    command.upgrade(alembic_config, HEAD)
    tables, triggers, *_ = _tables_and_triggers(database_url)
    assert TABLES <= tables and triggers == BANKING_TRIGGERS


def test_a_populated_day3_database_upgrades_with_empty_banking_tables(database_url, alembic_config):
    command.upgrade(alembic_config, "0002_day2_general_ledger")
    _seed_day2_database(database_url)
    command.upgrade(alembic_config, HEAD)
    engine = create_db_engine(database_url)
    with engine.connect() as connection:
        for table in TABLES:
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table
        assert connection.execute(text("SELECT count(*) FROM journal_headers")).scalar() == 4
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()
    command.downgrade(alembic_config, DAY3_HEAD)
    tables, triggers, _, _ = _tables_and_triggers(database_url)
    assert not TABLES & tables and not triggers


def test_downgrade_refuses_clearly_when_a_banking_row_exists_and_changes_nothing(bank):
    ensure_bank_account(bank)
    bank.session.commit()
    url = str(bank.session.get_bind().url)
    config = make_alembic_config(url)
    command.downgrade(config, HEAD)  # step back over 0005 (no Day 5 rows) to the 0004 schema
    before = _tables_and_triggers(url)
    with pytest.raises(RuntimeError) as raised:
        command.downgrade(config, DAY3_HEAD)
    message = str(raised.value)
    assert "Cannot downgrade 0004_day4_banking_reconciliation" in message
    assert "bank_accounts: 1" in message and "reconciliation_rules: 1" in message
    assert "statement_import_mappings: 1" in message
    assert _tables_and_triggers(url) == before
    assert before[3] == HEAD and TABLES <= before[0] and before[1] == BANKING_TRIGGERS


def test_the_alembic_check_finds_no_drift_with_the_banking_models(engine, alembic_config):
    command.check(alembic_config)


def test_session_snapshot_columns_match_the_figures_dataclass():
    from dataclasses import fields

    from app.engines.banking.sessions import ReconciliationFigures

    names = {f.name for f in fields(ReconciliationFigures)} - {"currency_code"}
    assert names == set(SESSION_SNAPSHOT_COLUMNS)
