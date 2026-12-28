"""Banking and reconciliation tables (Day 4, migration 0004 banking section).

Money is integer minor units. `bank_transactions.amount_minor` and `suspense_items.amount_minor`
are signed (+ money in, - money out); every other amount is positive unless its name says so.
The state rules that SQLite can enforce beyond CHECKs (a closed reconciliation session and
everything under it is frozen, bank transactions change only their status, an approved
adjustment needs its journal) are triggers created by the migration, not expressible here.
"""

from datetime import date, datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    select,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import values_in

BANK_ACCOUNT_PURPOSES = ("operating", "payroll", "deposit", "foreign_currency")
COMPANY_PREFIXES = ("UK", "EU", "ME")
DELIMITERS = (",", ";", "\t")
DATE_FORMATS = ("YYYY-MM-DD", "DD/MM/YYYY")
BANK_TRANSACTION_STATUSES = ("unmatched", "matched", "duplicate")
SESSION_STATUSES = ("in_progress", "pending_signoff", "closed")
MATCH_TYPES = ("auto", "manual", "adjustment")
MATCH_RULES = ("R1", "manual", "R2_confirmed", "adjustment")
MATCH_STATUSES = ("active", "reversed")
EXCEPTION_TYPES = (
    "duplicate_import",
    "reference_mismatch",
    "bank_fee",
    "unmatched_bank",
    "unpresented_payment",
    "deposit_in_transit",
    "currency_mismatch",
)
EXCEPTION_RULES = ("R0", "R2", "R3", "R4", "R5", "currency")
EXCEPTION_STATUSES = ("open", "resolved", "excluded", "timing", "superseded")
ADJUSTMENT_KINDS = ("bank_charges", "suspense")
ADJUSTMENT_STATUSES = ("pending_approval", "posted", "rejected")
SUSPENSE_STATUSES = ("open", "pending_clearance", "cleared")
BSR_SOURCES = ("bank_reconciliation", "subledger", "suspense", "manual")
BSR_STATUSES = ("prepared", "reviewed", "rejected")

# The figure columns of a reconciliation session, NULL until it is closed (sign-off snapshot).
SESSION_SNAPSHOT_COLUMNS = (
    "statement_closing_minor",
    "ledger_before_adjustments_minor",
    "adjustments_minor",
    "adjusted_ledger_minor",
    "unadjusted_difference_minor",
    "unpresented_payments_minor",
    "deposits_in_transit_minor",
    "reconciled_bank_minor",
    "unreconciled_difference_minor",
    "statement_rows_imported",
    "duplicate_rows_excluded",
    "auto_matched_pairs",
    "reference_mismatch_count",
    "bank_fee_rows",
    "bank_fees_minor",
    "unmatched_bank_rows",
    "unmatched_bank_minor",
    "unpresented_payment_count",
    "deposit_in_transit_count",
)
_SNAPSHOT_ALL_NULL = " AND ".join(f"{column} IS NULL" for column in SESSION_SNAPSHOT_COLUMNS)
_SNAPSHOT_ALL_SET = " AND ".join(f"{column} IS NOT NULL" for column in SESSION_SNAPSHOT_COLUMNS)


class BankAccount(Base):
    __tablename__ = "bank_accounts"
    __table_args__ = (
        UniqueConstraint("company_id", "gl_account_id"),
        CheckConstraint(
            "code GLOB 'BA-[A-Z][A-Z]-[A-Z][A-Z][A-Z]-[0-9][0-9]' "
            "AND substr(code, 4, 2) IN ('UK', 'EU', 'ME')",
            name="code_format",
        ),
        CheckConstraint("substr(code, 7, 3) = currency_code", name="code_matches_currency"),
        CheckConstraint(values_in("purpose", BANK_ACCOUNT_PURPOSES), name="purpose_values"),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("length(trim(bank_name)) > 0", name="bank_name_not_blank"),
        CheckConstraint("length(trim(masked_account_number)) > 0", name="masked_number_not_blank"),
        Index("ix_bank_accounts_company_id", "company_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(12), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    bank_name: Mapped[str] = mapped_column(String(100))
    masked_account_number: Mapped[str] = mapped_column(String(20))
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    purpose: Mapped[str] = mapped_column(String(20))
    gl_account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    opened_on: Mapped[date | None]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


def default_settlement_bank_account_id(context) -> int | None:
    """Insert default for `payment_batches.bank_account_id` / `customer_receipts.bank_account_id`.

    Day 5 settlements choose their bank account explicitly. A row inserted without one (code that
    still names only `bank_account_code`, default '1010') falls back to the company's bank account
    whose GL account has that code, so Day 3 callers keep working. None when there is none (the
    NOT NULL column then refuses the row).
    """
    from app.models.ledger import ChartOfAccount

    parameters = context.get_current_parameters()
    company_id = parameters.get("company_id")
    if company_id is None:
        return None
    return context.connection.execute(
        select(BankAccount.id)
        .join(ChartOfAccount, ChartOfAccount.id == BankAccount.gl_account_id)
        .where(
            BankAccount.company_id == company_id,
            ChartOfAccount.code == (parameters.get("bank_account_code") or "1010"),
        )
        .order_by(BankAccount.id)
        .limit(1)
    ).scalar()


class ReconciliationRule(Base):
    __tablename__ = "reconciliation_rules"
    __table_args__ = (
        CheckConstraint("date_tolerance_days BETWEEN 0 AND 31", name="date_tolerance_range"),
        CheckConstraint("length(trim(fee_keywords)) > 0", name="fee_keywords_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"), unique=True)
    date_tolerance_days: Mapped[int] = mapped_column(default=3, server_default="3")
    fee_keywords: Mapped[str] = mapped_column(
        Text, default="FEE,CHARGE", server_default="FEE,CHARGE"
    )
    fee_account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    suspense_account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class StatementImportMapping(Base):
    __tablename__ = "statement_import_mappings"
    __table_args__ = (
        UniqueConstraint("bank_account_id", "name"),
        CheckConstraint("delimiter IN (',', ';', char(9))", name="delimiter_values"),
        CheckConstraint(values_in("date_format", DATE_FORMATS), name="date_format_values"),
        CheckConstraint(
            "(col_amount IS NOT NULL AND col_debit IS NULL AND col_credit IS NULL) "
            "OR (col_amount IS NULL AND col_debit IS NOT NULL AND col_credit IS NOT NULL)",
            name="amount_xor_debit_credit",
        ),
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    name: Mapped[str] = mapped_column(String(100))
    has_header: Mapped[bool] = mapped_column(default=True, server_default=true())
    delimiter: Mapped[str] = mapped_column(String(1), default=",", server_default=",")
    date_format: Mapped[str] = mapped_column(String(12), default="YYYY-MM-DD")
    col_bank_txn_id: Mapped[str] = mapped_column(String(100))
    col_date: Mapped[str] = mapped_column(String(100))
    col_reference: Mapped[str] = mapped_column(String(100))
    col_amount: Mapped[str | None] = mapped_column(String(100))
    col_debit: Mapped[str | None] = mapped_column(String(100))
    col_credit: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class BankStatement(Base):
    __tablename__ = "bank_statements"
    __table_args__ = (
        UniqueConstraint("bank_account_id", "file_sha256"),
        CheckConstraint("period_end >= period_start", name="period_ordered"),
        CheckConstraint(
            "rows_imported >= 0 AND duplicates_excluded >= 0", name="counts_non_negative"
        ),
        CheckConstraint("duplicates_excluded <= rows_imported", name="duplicates_within_rows"),
        CheckConstraint("length(file_sha256) = 64", name="file_sha256_length"),
        Index("ix_bank_statements_company_id", "company_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    mapping_id: Mapped[int | None] = mapped_column(ForeignKey("statement_import_mappings.id"))
    statement_reference: Mapped[str] = mapped_column(String(50))
    period_start: Mapped[date]
    period_end: Mapped[date]
    opening_balance_minor: Mapped[int]
    closing_balance_minor: Mapped[int]
    file_name: Mapped[str] = mapped_column(String(255))
    file_sha256: Mapped[str] = mapped_column(String(64))
    rows_imported: Mapped[int]
    duplicates_excluded: Mapped[int]
    imported_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    imported_at: Mapped[datetime] = mapped_column(default=utc_now)


class BankTransaction(Base):
    __tablename__ = "bank_transactions"
    __table_args__ = (
        UniqueConstraint("statement_id", "row_number"),
        CheckConstraint("amount_minor <> 0", name="amount_non_zero"),
        CheckConstraint(values_in("status", BANK_TRANSACTION_STATUSES), name="status_values"),
        CheckConstraint(
            "(status = 'duplicate') = (duplicate_of_id IS NOT NULL)",
            name="duplicate_has_original",
        ),
        CheckConstraint("row_number >= 1", name="row_number_positive"),
        CheckConstraint("length(bank_txn_id) BETWEEN 1 AND 30", name="bank_txn_id_length"),
        CheckConstraint("length(reference) <= 200", name="reference_length"),
        Index(
            "uq_bank_transactions_bank_account_id_bank_txn_id_live",
            "bank_account_id",
            "bank_txn_id",
            unique=True,
            sqlite_where=text("status <> 'duplicate'"),
        ),
        Index("ix_bank_transactions_statement_id", "statement_id"),
        Index("ix_bank_transactions_bank_account_id_txn_date", "bank_account_id", "txn_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    statement_id: Mapped[int] = mapped_column(ForeignKey("bank_statements.id"))
    row_number: Mapped[int]
    bank_txn_id: Mapped[str] = mapped_column(String(30))
    txn_date: Mapped[date]
    reference: Mapped[str] = mapped_column(String(200))
    amount_minor: Mapped[int]
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    status: Mapped[str] = mapped_column(String(10), default="unmatched", server_default="unmatched")
    duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("bank_transactions.id"))


class ReconciliationSession(Base):
    __tablename__ = "reconciliation_sessions"
    __table_args__ = (
        CheckConstraint(values_in("status", SESSION_STATUSES), name="status_values"),
        CheckConstraint("period_end >= period_start", name="period_ordered"),
        CheckConstraint(
            "signed_off_by_user_id <> prepared_by_user_id", name="signoff_not_preparer"
        ),
        CheckConstraint(
            "signed_off_by_user_id <> submitted_by_user_id", name="signoff_not_submitter"
        ),
        CheckConstraint(
            "status <> 'closed' OR (signed_off_by_user_id IS NOT NULL "
            f"AND signed_off_at IS NOT NULL AND {_SNAPSHOT_ALL_SET})",
            name="closed_has_signoff_and_snapshot",
        ),
        CheckConstraint(
            f"status = 'closed' OR ({_SNAPSHOT_ALL_NULL})", name="snapshot_only_when_closed"
        ),
        CheckConstraint(
            "status <> 'pending_signoff' OR (submitted_by_user_id IS NOT NULL "
            "AND submitted_at IS NOT NULL)",
            name="pending_has_submitter",
        ),
        Index("ix_reconciliation_sessions_company_id_status", "company_id", "status"),
        Index("ix_reconciliation_sessions_bank_account_id", "bank_account_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    statement_id: Mapped[int] = mapped_column(ForeignKey("bank_statements.id"), unique=True)
    session_number: Mapped[str] = mapped_column(String(30), unique=True)
    period_start: Mapped[date]
    period_end: Mapped[date]
    status: Mapped[str] = mapped_column(
        String(20), default="in_progress", server_default="in_progress"
    )
    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    submitted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None]
    signed_off_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    signed_off_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    statement_closing_minor: Mapped[int | None]
    ledger_before_adjustments_minor: Mapped[int | None]
    adjustments_minor: Mapped[int | None]
    adjusted_ledger_minor: Mapped[int | None]
    unadjusted_difference_minor: Mapped[int | None]
    unpresented_payments_minor: Mapped[int | None]
    deposits_in_transit_minor: Mapped[int | None]
    reconciled_bank_minor: Mapped[int | None]
    unreconciled_difference_minor: Mapped[int | None]
    statement_rows_imported: Mapped[int | None]
    duplicate_rows_excluded: Mapped[int | None]
    auto_matched_pairs: Mapped[int | None]
    reference_mismatch_count: Mapped[int | None]
    bank_fee_rows: Mapped[int | None]
    bank_fees_minor: Mapped[int | None]
    unmatched_bank_rows: Mapped[int | None]
    unmatched_bank_minor: Mapped[int | None]
    unpresented_payment_count: Mapped[int | None]
    deposit_in_transit_count: Mapped[int | None]


class ReconciliationMatch(Base):
    __tablename__ = "reconciliation_matches"
    __table_args__ = (
        CheckConstraint(values_in("match_type", MATCH_TYPES), name="match_type_values"),
        CheckConstraint(values_in("rule", MATCH_RULES), name="rule_values"),
        CheckConstraint(values_in("status", MATCH_STATUSES), name="status_values"),
        CheckConstraint(
            "(match_type = 'auto' AND rule = 'R1') "
            "OR (match_type = 'manual' AND rule IN ('manual', 'R2_confirmed')) "
            "OR (match_type = 'adjustment' AND rule = 'adjustment')",
            name="type_matches_rule",
        ),
        CheckConstraint(
            "rule NOT IN ('manual', 'R2_confirmed') "
            "OR (reason IS NOT NULL AND length(trim(reason)) BETWEEN 5 AND 500)",
            name="manual_has_reason",
        ),
        CheckConstraint(
            "status <> 'reversed' OR (reversed_by_user_id IS NOT NULL "
            "AND reversed_at IS NOT NULL AND reversal_reason IS NOT NULL)",
            name="reversed_has_who_when_why",
        ),
        Index("ix_reconciliation_matches_session_id", "session_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("reconciliation_sessions.id"))
    match_type: Mapped[str] = mapped_column(String(12))
    rule: Mapped[str] = mapped_column(String(14))
    reason: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(10), default="active", server_default="active")
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    reversed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reversed_at: Mapped[datetime | None]
    reversal_reason: Mapped[str | None] = mapped_column(String(500))


class ReconciliationMatchItem(Base):
    __tablename__ = "reconciliation_match_items"
    __table_args__ = (
        CheckConstraint(
            "(bank_transaction_id IS NULL) <> (ledger_entry_id IS NULL)",
            name="exactly_one_side",
        ),
        Index(
            "uq_reconciliation_match_items_ledger_entry_id_active",
            "ledger_entry_id",
            unique=True,
            sqlite_where=text("is_active = 1"),
        ),
        Index(
            "uq_reconciliation_match_items_bank_transaction_id_active",
            "bank_transaction_id",
            unique=True,
            sqlite_where=text("is_active = 1"),
        ),
        Index("ix_reconciliation_match_items_match_id", "match_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("reconciliation_matches.id"))
    bank_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("bank_transactions.id"))
    ledger_entry_id: Mapped[int | None] = mapped_column(ForeignKey("ledger_entries.id"))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())


class ReconciliationAdjustment(Base):
    __tablename__ = "reconciliation_adjustments"
    __table_args__ = (
        CheckConstraint(values_in("kind", ADJUSTMENT_KINDS), name="kind_values"),
        CheckConstraint(values_in("status", ADJUSTMENT_STATUSES), name="status_values"),
        CheckConstraint("total_minor > 0", name="total_positive"),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint(
            "status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)",
            name="posted_has_approver",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (rejected_by_user_id IS NOT NULL "
            "AND rejection_reason IS NOT NULL)",
            name="rejected_has_who_and_why",
        ),
        Index("ix_reconciliation_adjustments_session_id", "session_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("reconciliation_sessions.id"))
    kind: Mapped[str] = mapped_column(String(12))
    gl_date: Mapped[date]
    total_minor: Mapped[int]
    status: Mapped[str] = mapped_column(
        String(20), default="pending_approval", server_default="pending_approval"
    )
    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prepared_at: Mapped[datetime] = mapped_column(default=utc_now)
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    journal_id: Mapped[int | None] = mapped_column(ForeignKey("journal_headers.id"), unique=True)


class ReconciliationException(Base):
    __tablename__ = "reconciliation_exceptions"
    __table_args__ = (
        CheckConstraint(values_in("exception_type", EXCEPTION_TYPES), name="type_values"),
        CheckConstraint(values_in("rule", EXCEPTION_RULES), name="rule_values"),
        CheckConstraint(values_in("status", EXCEPTION_STATUSES), name="status_values"),
        CheckConstraint(
            "bank_transaction_id IS NOT NULL OR ledger_entry_id IS NOT NULL",
            name="names_a_row_or_a_line",
        ),
        CheckConstraint(
            "(exception_type = 'duplicate_import' AND rule = 'R0') "
            "OR (exception_type = 'reference_mismatch' AND rule = 'R2') "
            "OR (exception_type = 'bank_fee' AND rule = 'R3') "
            "OR (exception_type = 'unmatched_bank' AND rule = 'R4') "
            "OR (exception_type IN ('unpresented_payment', 'deposit_in_transit') AND rule = 'R5') "
            "OR (exception_type = 'currency_mismatch' AND rule = 'currency')",
            name="type_matches_rule",
        ),
        CheckConstraint(
            "status <> 'resolved' OR (resolved_by_user_id IS NOT NULL AND resolved_at IS NOT NULL)",
            name="resolved_has_who_and_when",
        ),
        Index("ix_reconciliation_exceptions_session_id_status", "session_id", "status"),
        Index("ix_reconciliation_exceptions_bank_transaction_id", "bank_transaction_id"),
        Index("ix_reconciliation_exceptions_ledger_entry_id", "ledger_entry_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("reconciliation_sessions.id"))
    exception_type: Mapped[str] = mapped_column(String(20))
    rule: Mapped[str] = mapped_column(String(10))
    bank_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("bank_transactions.id"))
    ledger_entry_id: Mapped[int | None] = mapped_column(ForeignKey("ledger_entries.id"))
    amount_minor: Mapped[int]
    status: Mapped[str] = mapped_column(String(12), default="open", server_default="open")
    resolution: Mapped[str | None] = mapped_column(String(500))
    adjustment_id: Mapped[int | None] = mapped_column(ForeignKey("reconciliation_adjustments.id"))
    match_id: Mapped[int | None] = mapped_column(ForeignKey("reconciliation_matches.id"))
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    resolved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None]
    note: Mapped[str | None] = mapped_column(String(500))


class SuspenseItem(Base):
    __tablename__ = "suspense_items"
    __table_args__ = (
        CheckConstraint(values_in("status", SUSPENSE_STATUSES), name="status_values"),
        CheckConstraint("amount_minor <> 0", name="amount_non_zero"),
        CheckConstraint(
            "clearance_approved_by_user_id <> clearance_prepared_by_user_id",
            name="clearance_approver_not_preparer",
        ),
        CheckConstraint(
            "clearing_reason IS NULL OR length(trim(clearing_reason)) BETWEEN 5 AND 500",
            name="clearing_reason_length",
        ),
        CheckConstraint(
            "status <> 'cleared' OR (clearing_journal_id IS NOT NULL "
            "AND clearance_approved_by_user_id IS NOT NULL)",
            name="cleared_has_journal_and_approver",
        ),
        CheckConstraint(
            "status = 'open' OR (clearing_account_id IS NOT NULL "
            "AND clearance_prepared_by_user_id IS NOT NULL)",
            name="clearance_has_target_and_preparer",
        ),
        Index("ix_suspense_items_company_id_status", "company_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    bank_transaction_id: Mapped[int] = mapped_column(
        ForeignKey("bank_transactions.id"), unique=True
    )
    session_id: Mapped[int] = mapped_column(ForeignKey("reconciliation_sessions.id"))
    amount_minor: Mapped[int]
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    opened_on: Mapped[date]
    journal_id: Mapped[int] = mapped_column(ForeignKey("journal_headers.id"))
    status: Mapped[str] = mapped_column(String(20), default="open", server_default="open")
    clearing_account_id: Mapped[int | None] = mapped_column(ForeignKey("chart_of_accounts.id"))
    clearing_counterparty_type: Mapped[str | None] = mapped_column(String(10))
    clearing_counterparty_code: Mapped[str | None] = mapped_column(String(30))
    clearing_gl_date: Mapped[date | None]
    clearing_reason: Mapped[str | None] = mapped_column(String(500))
    clearance_prepared_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    clearance_prepared_at: Mapped[datetime | None]
    clearance_approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    clearance_approved_at: Mapped[datetime | None]
    clearing_journal_id: Mapped[int | None] = mapped_column(
        ForeignKey("journal_headers.id"), unique=True
    )


class BalanceSheetReconciliation(Base):
    __tablename__ = "balance_sheet_reconciliations"
    __table_args__ = (
        CheckConstraint(values_in("support_source", BSR_SOURCES), name="support_source_values"),
        CheckConstraint(values_in("status", BSR_STATUSES), name="status_values"),
        CheckConstraint(
            "difference_minor = gl_balance_minor - supporting_balance_minor",
            name="difference_equals_gl_less_support",
        ),
        CheckConstraint("reviewed_by_user_id <> prepared_by_user_id", name="reviewer_not_preparer"),
        CheckConstraint(
            "status <> 'reviewed' OR (reviewed_by_user_id IS NOT NULL AND difference_minor = 0)",
            name="reviewed_has_reviewer_and_agrees",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (rejected_by_user_id IS NOT NULL "
            "AND rejection_reason IS NOT NULL)",
            name="rejected_has_who_and_why",
        ),
        CheckConstraint("length(explanation) <= 1000", name="explanation_length"),
        Index(
            "uq_balance_sheet_reconciliations_company_id_account_id_period_id_live",
            "company_id",
            "account_id",
            "period_id",
            unique=True,
            sqlite_where=text("status <> 'rejected'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    gl_balance_minor: Mapped[int]
    support_source: Mapped[str] = mapped_column(String(20))
    supporting_balance_minor: Mapped[int]
    difference_minor: Mapped[int]
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    explanation: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(10), default="prepared", server_default="prepared")
    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prepared_at: Mapped[datetime] = mapped_column(default=utc_now)
    reviewed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
