"""Day 4: bank sources, bank_ref and the opening-balance journal (ledger), then banking tables.

Revision ID: 0004_day4_banking_reconciliation
Revises: 0003_day3_ap_ar_contractors

Structure (so each Day 4 piece appends its own section to this file):
  upgrade():    _upgrade_ledger()  (P0, this section)
                then P1 appends _upgrade_banking() below it.
  downgrade():  _check_downgrade_allowed(), then P1's _downgrade_banking() (reverse order of
                upgrade), then _downgrade_ledger() last.

LEDGER SECTION (piece P0)
  journal_headers: the source CHECK adds opening_balance, bank_charges, bank_suspense and
    suspense_clearance; a partial unique index allows at most one live (status <> 'rejected')
    opening_balance journal per company.
  journal_lines and ledger_entries: + bank_ref String(30) NULL (ALTER TABLE ADD COLUMN).
  Triggers: trigger (d) `trg_ledger_entries_match_line` also ties bank_ref (NULL-safe, IS); the
    other ten Day 2 / Day 3 ledger triggers are recreated unchanged.
  SQLite cannot alter a CHECK in place, so journal_headers is rebuilt (rows copied to a scratch
    table, the table dropped and created again with the same names, rows copied back, FK checks
    deferred to commit) inside one explicit transaction, as migration 0003 did. The child tables
    (journal_lines, ledger_entries, the AP / AR documents) reference journal_headers.id; the ids
    are preserved so every reference is satisfied again before the commit.
  Downgrade refuses (RuntimeError, nothing changed) when any journal has one of the four new
    sources or any journal line / ledger entry carries a bank_ref.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_day4_banking_reconciliation"
down_revision: str | None = "0003_day3_ap_ar_contractors"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# --- ledger section (P0) --------------------------------------------------------------------

DAY3_SOURCES = "'manual', 'ap_invoice', 'ap_credit_note', 'ap_payment', 'ar_invoice', 'ar_receipt'"
NEW_SOURCES = "'opening_balance', 'bank_charges', 'bank_suspense', 'suspense_clearance'"
DAY4_SOURCES = f"{DAY3_SOURCES}, {NEW_SOURCES}"

_PARENT_NOT_DRAFT = "(SELECT status FROM journal_headers WHERE id = {row}.journal_id) <> 'draft'"

# Columns of journal_headers that a journal may change while pending_approval or approved.
_WORKFLOW_COLUMNS = (
    "status",
    "approved_by_user_id",
    "approved_at",
    "posted_by_user_id",
    "posted_at",
    "rejected_by_user_id",
    "rejected_at",
    "rejection_source",
    "rejection_reasons_json",
    "updated_at",
)
_HEADER_COLUMNS = (
    "id",
    "company_id",
    "journal_number",
    "source",
    "source_reference",
    "journal_type",
    "gl_date",
    "period_id",
    "description",
    "reference",
    "currency_code",
    "status",
    "total_debit_minor",
    "total_credit_minor",
    "prepared_by_user_id",
    "prepared_at",
    "submitted_at",
    "approved_by_user_id",
    "approved_at",
    "posted_by_user_id",
    "posted_at",
    "rejected_by_user_id",
    "rejected_at",
    "rejection_source",
    "rejection_reasons_json",
    "reverses_journal_id",
    "reversal_reason",
    "created_at",
    "updated_at",
)
# Same order as migration 0003 (Day 2 columns in table order, then source_reference) so the
# recreated trigger text is identical.
_PROTECTED_HEADER_COLUMNS = (
    *(
        column
        for column in _HEADER_COLUMNS
        if column not in _WORKFLOW_COLUMNS and column != "source_reference"
    ),
    "source_reference",
)

_PROTECTED_CHANGED = " OR ".join(
    f"NEW.{column} IS NOT OLD.{column}" for column in _PROTECTED_HEADER_COLUMNS
)
_LEGAL_TRANSITION = (
    "(OLD.status = 'draft' AND NEW.status IN ('pending_approval', 'rejected')) "
    "OR (OLD.status = 'pending_approval' AND NEW.status IN ('approved', 'rejected')) "
    "OR (OLD.status = 'approved' AND NEW.status = 'posted')"
)


def _entry_matches_line(*, day4: bool) -> str:
    bank_ref = "\n    AND NEW.bank_ref IS l.bank_ref" if day4 else ""
    return f"""EXISTS (
  SELECT 1
  FROM journal_headers h
  JOIN journal_lines l ON l.journal_id = h.id
  WHERE h.id = NEW.journal_id
    AND l.id = NEW.journal_line_id
    AND h.status = 'approved'
    AND h.company_id = NEW.company_id
    AND h.gl_date = NEW.gl_date
    AND h.period_id = NEW.period_id
    AND l.account_id = NEW.account_id{bank_ref}
    AND ((l.side = 'Dr' AND NEW.debit_minor = l.functional_amount_minor AND NEW.credit_minor = 0)
      OR (l.side = 'Cr' AND NEW.credit_minor = l.functional_amount_minor AND NEW.debit_minor = 0))
)"""


def _triggers(*, day4: bool) -> tuple[tuple[str, str], ...]:
    """The eleven ledger triggers (Day 2: 7, Day 3: 4). Only match_line differs on Day 4."""
    return (
        (
            "trg_ledger_entries_no_update",
            """CREATE TRIGGER trg_ledger_entries_no_update BEFORE UPDATE ON ledger_entries
BEGIN SELECT RAISE(ABORT, 'ledger_entries are immutable: update refused'); END""",
        ),
        (
            "trg_ledger_entries_no_delete",
            """CREATE TRIGGER trg_ledger_entries_no_delete BEFORE DELETE ON ledger_entries
BEGIN SELECT RAISE(ABORT, 'ledger_entries are immutable: delete refused'); END""",
        ),
        (
            "trg_journal_lines_draft_only_insert",
            f"""CREATE TRIGGER trg_journal_lines_draft_only_insert BEFORE INSERT ON journal_lines
WHEN {_PARENT_NOT_DRAFT.format(row="NEW")}
BEGIN SELECT RAISE(ABORT, 'journal lines can only be added to a draft journal'); END""",
        ),
        (
            "trg_journal_lines_draft_only_update",
            f"""CREATE TRIGGER trg_journal_lines_draft_only_update BEFORE UPDATE ON journal_lines
WHEN {_PARENT_NOT_DRAFT.format(row="OLD")} OR {_PARENT_NOT_DRAFT.format(row="NEW")}
BEGIN SELECT RAISE(ABORT, 'journal lines can only be changed while the journal is a draft'); END""",
        ),
        (
            "trg_journal_lines_draft_only_delete",
            f"""CREATE TRIGGER trg_journal_lines_draft_only_delete BEFORE DELETE ON journal_lines
WHEN {_PARENT_NOT_DRAFT.format(row="OLD")}
BEGIN SELECT RAISE(ABORT, 'journal lines can only be deleted while the journal is a draft'); END""",
        ),
        (
            "trg_journal_headers_final_no_update",
            """CREATE TRIGGER trg_journal_headers_final_no_update BEFORE UPDATE ON journal_headers
WHEN OLD.status IN ('posted', 'rejected')
BEGIN SELECT RAISE(ABORT, 'a posted or rejected journal cannot be changed'); END""",
        ),
        (
            "trg_journal_headers_draft_only_delete",
            """CREATE TRIGGER trg_journal_headers_draft_only_delete BEFORE DELETE ON journal_headers
WHEN OLD.status <> 'draft'
BEGIN SELECT RAISE(ABORT, 'only a draft journal can be deleted'); END""",
        ),
        (
            "trg_journal_headers_insert_draft_only",
            """CREATE TRIGGER trg_journal_headers_insert_draft_only BEFORE INSERT ON journal_headers
WHEN NEW.status <> 'draft'
BEGIN SELECT RAISE(ABORT, 'a journal header can only be inserted as a draft'); END""",
        ),
        (
            "trg_journal_headers_workflow_columns_only",
            f"""CREATE TRIGGER trg_journal_headers_workflow_columns_only BEFORE UPDATE ON journal_headers
WHEN OLD.status IN ('pending_approval', 'approved') AND ({_PROTECTED_CHANGED})
BEGIN SELECT RAISE(ABORT, 'a submitted journal can only change its workflow columns'); END""",
        ),
        (
            "trg_journal_headers_status_transitions",
            f"""CREATE TRIGGER trg_journal_headers_status_transitions BEFORE UPDATE ON journal_headers
WHEN NEW.status <> OLD.status AND NOT ({_LEGAL_TRANSITION})
BEGIN SELECT RAISE(ABORT, 'illegal journal status transition'); END""",
        ),
        (
            "trg_ledger_entries_match_line",
            f"""CREATE TRIGGER trg_ledger_entries_match_line BEFORE INSERT ON ledger_entries
WHEN NOT {_entry_matches_line(day4=day4)}
BEGIN SELECT RAISE(ABORT, 'a ledger entry must equal a line of an approved journal'); END""",
        ),
    )


_TRIGGER_NAMES = tuple(name for name, _ in _triggers(day4=True))


def _begin_atomic() -> None:
    """Open a real transaction now (pysqlite starts none for DDL) and defer FK checks to commit."""
    connection = op.get_bind()
    dbapi_connection = connection.connection.dbapi_connection
    if not dbapi_connection.in_transaction:
        op.execute("BEGIN")
    op.execute("PRAGMA defer_foreign_keys = ON")


def _create_journal_headers(*, day4: bool) -> None:
    sources = DAY4_SOURCES if day4 else DAY3_SOURCES
    op.create_table(
        "journal_headers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("journal_number", sa.String(length=30), nullable=True),
        sa.Column("source", sa.String(length=20), server_default="manual", nullable=False),
        sa.Column("source_reference", sa.String(length=50), nullable=True),
        sa.Column("journal_type", sa.String(length=20), nullable=False),
        sa.Column("gl_date", sa.Date(), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("reference", sa.String(length=50), nullable=True),
        sa.Column("currency_code", sa.CHAR(length=3), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("total_debit_minor", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_credit_minor", sa.Integer(), server_default="0", nullable=False),
        sa.Column("prepared_by_user_id", sa.Integer(), nullable=False),
        sa.Column("prepared_at", sa.DateTime(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(), nullable=True),
        sa.Column("approved_by_user_id", sa.Integer(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("posted_by_user_id", sa.Integer(), nullable=True),
        sa.Column("posted_at", sa.DateTime(), nullable=True),
        sa.Column("rejected_by_user_id", sa.Integer(), nullable=True),
        sa.Column("rejected_at", sa.DateTime(), nullable=True),
        sa.Column("rejection_source", sa.String(length=20), nullable=True),
        sa.Column("rejection_reasons_json", sa.Text(), nullable=True),
        sa.Column("reverses_journal_id", sa.Integer(), nullable=True),
        sa.Column("reversal_reason", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "journal_type IN ('standard', 'accrual', 'prepayment', 'reclassification', "
            "'correction', 'reversal')",
            name=op.f("ck_journal_headers_journal_type_values"),
        ),
        sa.CheckConstraint(
            "rejection_source IS NULL OR rejection_source IN ('validation', 'approver')",
            name=op.f("ck_journal_headers_rejection_source_values"),
        ),
        sa.CheckConstraint(f"source IN ({sources})", name=op.f("ck_journal_headers_source_values")),
        sa.CheckConstraint(
            "status IN ('draft', 'pending_approval', 'approved', 'posted', 'rejected')",
            name=op.f("ck_journal_headers_status_values"),
        ),
        sa.CheckConstraint(
            "approved_by_user_id <> prepared_by_user_id",
            name=op.f("ck_journal_headers_approver_not_preparer"),
        ),
        sa.CheckConstraint(
            "total_credit_minor >= 0", name=op.f("ck_journal_headers_total_credit_non_negative")
        ),
        sa.CheckConstraint(
            "total_debit_minor >= 0", name=op.f("ck_journal_headers_total_debit_non_negative")
        ),
        sa.CheckConstraint(
            "status NOT IN ('approved', 'posted') OR "
            "(approved_by_user_id IS NOT NULL AND approved_by_user_id <> prepared_by_user_id)",
            name=op.f("ck_journal_headers_approved_has_distinct_approver"),
        ),
        sa.CheckConstraint(
            "status <> 'posted' OR (posted_by_user_id IS NOT NULL AND posted_at IS NOT NULL)",
            name=op.f("ck_journal_headers_posted_has_poster"),
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_user_id"],
            ["users.id"],
            name=op.f("fk_journal_headers_approved_by_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_journal_headers_company_id_companies")
        ),
        sa.ForeignKeyConstraint(
            ["currency_code"],
            ["currencies.code"],
            name=op.f("fk_journal_headers_currency_code_currencies"),
        ),
        sa.ForeignKeyConstraint(
            ["period_id"],
            ["financial_periods.id"],
            name=op.f("fk_journal_headers_period_id_financial_periods"),
        ),
        sa.ForeignKeyConstraint(
            ["posted_by_user_id"],
            ["users.id"],
            name=op.f("fk_journal_headers_posted_by_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["prepared_by_user_id"],
            ["users.id"],
            name=op.f("fk_journal_headers_prepared_by_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["rejected_by_user_id"],
            ["users.id"],
            name=op.f("fk_journal_headers_rejected_by_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["reverses_journal_id"],
            ["journal_headers.id"],
            name=op.f("fk_journal_headers_reverses_journal_id_journal_headers"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_journal_headers")),
        sa.UniqueConstraint("journal_number", name=op.f("uq_journal_headers_journal_number")),
    )
    op.create_index(
        "ix_journal_headers_company_id_gl_date", "journal_headers", ["company_id", "gl_date"]
    )
    op.create_index(
        "ix_journal_headers_company_id_status", "journal_headers", ["company_id", "status"]
    )
    op.create_index(
        "uq_journal_headers_reverses_journal_id_live",
        "journal_headers",
        ["reverses_journal_id"],
        unique=True,
        sqlite_where=sa.text("status <> 'rejected'"),
    )
    if day4:
        op.create_index(
            "uq_journal_headers_opening_balance_live",
            "journal_headers",
            ["company_id"],
            unique=True,
            sqlite_where=sa.text("source = 'opening_balance' AND status <> 'rejected'"),
        )


def _rebuild_journal_headers(*, day4: bool) -> None:
    names = ", ".join(_HEADER_COLUMNS)
    op.execute("CREATE TABLE _old_journal_headers AS SELECT * FROM journal_headers")
    op.drop_table("journal_headers")
    _create_journal_headers(day4=day4)
    op.execute(
        f"INSERT INTO journal_headers ({names}) SELECT {names} FROM _old_journal_headers "
        "ORDER BY id"
    )
    op.execute("DROP TABLE _old_journal_headers")


def _upgrade_ledger() -> None:
    _begin_atomic()
    for name in _TRIGGER_NAMES:
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
    # Columns first, while the schema is still whole (the header table present). The trigger that
    # mentions bank_ref is created only after the rebuild.
    op.execute("ALTER TABLE journal_lines ADD COLUMN bank_ref VARCHAR(30)")
    op.execute("ALTER TABLE ledger_entries ADD COLUMN bank_ref VARCHAR(30)")
    _rebuild_journal_headers(day4=True)
    for _name, statement in _triggers(day4=True):
        op.execute(statement)


def _check_downgrade_allowed() -> None:
    """Refuse (before anything changes) to downgrade a database that holds Day 4 ledger data."""
    connection = op.get_bind()
    day4_journals = connection.execute(
        sa.text(f"SELECT count(*) FROM journal_headers WHERE source IN ({NEW_SOURCES})")
    ).scalar()
    bank_refs = connection.execute(
        sa.text(
            "SELECT (SELECT count(*) FROM journal_lines WHERE bank_ref IS NOT NULL) "
            "+ (SELECT count(*) FROM ledger_entries WHERE bank_ref IS NOT NULL)"
        )
    ).scalar()
    if day4_journals or bank_refs:
        raise RuntimeError(
            "Cannot downgrade 0004_day4_banking_reconciliation to 0003_day3_ap_ar_contractors: "
            f"the database holds Day 4 ledger data ({day4_journals} opening-balance / bank "
            f"journal(s), {bank_refs} bank_ref value(s)). Downgrading would destroy or corrupt "
            "it. Restore a Day 3 backup instead."
        )


def _downgrade_ledger() -> None:
    _begin_atomic()
    for name in _TRIGGER_NAMES:
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
    op.execute("ALTER TABLE ledger_entries DROP COLUMN bank_ref")
    op.execute("ALTER TABLE journal_lines DROP COLUMN bank_ref")
    op.execute("DROP INDEX IF EXISTS uq_journal_headers_opening_balance_live")
    _rebuild_journal_headers(day4=False)
    for _name, statement in _triggers(day4=False):
        op.execute(statement)


# --- end of ledger section (P0) ---------------------------------------------------------------

# --- Day 4 banking section (piece P1) -------------------------------------------------------
#
# Tables are the DDL of `app/models/banking.py` (CREATE TABLE as SQLAlchemy emits it for
# SQLite), written out so the migration never depends on the models. Triggers: a closed
# reconciliation session freezes its matches, match items, exceptions and adjustments (INSERT,
# UPDATE, DELETE) and its own row; bank transactions change only `status`; an approved or
# posted adjustment needs its journal. Downgrade drops the triggers and tables, refusing first
# when any banking row exists.

_BANKING_TABLES: tuple[tuple[str, str], ...] = (
    (
        "bank_accounts",
        """CREATE TABLE bank_accounts (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    code VARCHAR(12) NOT NULL,
    name VARCHAR(100) NOT NULL,
    bank_name VARCHAR(100) NOT NULL,
    masked_account_number VARCHAR(20) NOT NULL,
    currency_code CHAR(3) NOT NULL,
    purpose VARCHAR(20) NOT NULL,
    gl_account_id INTEGER NOT NULL,
    is_active BOOLEAN DEFAULT 1 NOT NULL,
    opened_on DATE,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_bank_accounts PRIMARY KEY (id),
    CONSTRAINT uq_bank_accounts_company_id_gl_account_id UNIQUE (company_id, gl_account_id),
    CONSTRAINT ck_bank_accounts_code_format CHECK (code GLOB 'BA-[A-Z][A-Z]-[A-Z][A-Z][A-Z]-[0-9][0-9]' AND substr(code, 4, 2) IN ('UK', 'EU', 'ME')),
    CONSTRAINT ck_bank_accounts_code_matches_currency CHECK (substr(code, 7, 3) = currency_code),
    CONSTRAINT ck_bank_accounts_purpose_values CHECK (purpose IN ('operating', 'payroll', 'deposit', 'foreign_currency')),
    CONSTRAINT ck_bank_accounts_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT ck_bank_accounts_bank_name_not_blank CHECK (length(trim(bank_name)) > 0),
    CONSTRAINT ck_bank_accounts_masked_number_not_blank CHECK (length(trim(masked_account_number)) > 0),
    CONSTRAINT fk_bank_accounts_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_bank_accounts_code UNIQUE (code),
    CONSTRAINT fk_bank_accounts_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_bank_accounts_gl_account_id_chart_of_accounts FOREIGN KEY(gl_account_id) REFERENCES chart_of_accounts (id)
)""",
    ),
    (
        "reconciliation_rules",
        """CREATE TABLE reconciliation_rules (
    id INTEGER NOT NULL,
    bank_account_id INTEGER NOT NULL,
    date_tolerance_days INTEGER DEFAULT '3' NOT NULL,
    fee_keywords TEXT DEFAULT 'FEE,CHARGE' NOT NULL,
    fee_account_id INTEGER NOT NULL,
    suspense_account_id INTEGER NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_reconciliation_rules PRIMARY KEY (id),
    CONSTRAINT ck_reconciliation_rules_date_tolerance_range CHECK (date_tolerance_days BETWEEN 0 AND 31),
    CONSTRAINT ck_reconciliation_rules_fee_keywords_not_blank CHECK (length(trim(fee_keywords)) > 0),
    CONSTRAINT uq_reconciliation_rules_bank_account_id UNIQUE (bank_account_id),
    CONSTRAINT fk_reconciliation_rules_bank_account_id_bank_accounts FOREIGN KEY(bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT fk_reconciliation_rules_fee_account_id_chart_of_accounts FOREIGN KEY(fee_account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_reconciliation_rules_suspense_account_id_chart_of_accounts FOREIGN KEY(suspense_account_id) REFERENCES chart_of_accounts (id)
)""",
    ),
    (
        "statement_import_mappings",
        """CREATE TABLE statement_import_mappings (
    id INTEGER NOT NULL,
    bank_account_id INTEGER NOT NULL,
    name VARCHAR(100) NOT NULL,
    has_header BOOLEAN DEFAULT 1 NOT NULL,
    delimiter VARCHAR(1) DEFAULT ',' NOT NULL,
    date_format VARCHAR(12) NOT NULL,
    col_bank_txn_id VARCHAR(100) NOT NULL,
    col_date VARCHAR(100) NOT NULL,
    col_reference VARCHAR(100) NOT NULL,
    col_amount VARCHAR(100),
    col_debit VARCHAR(100),
    col_credit VARCHAR(100),
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_statement_import_mappings PRIMARY KEY (id),
    CONSTRAINT uq_statement_import_mappings_bank_account_id_name UNIQUE (bank_account_id, name),
    CONSTRAINT ck_statement_import_mappings_delimiter_values CHECK (delimiter IN (',', ';', char(9))),
    CONSTRAINT ck_statement_import_mappings_date_format_values CHECK (date_format IN ('YYYY-MM-DD', 'DD/MM/YYYY')),
    CONSTRAINT ck_statement_import_mappings_amount_xor_debit_credit CHECK ((col_amount IS NOT NULL AND col_debit IS NULL AND col_credit IS NULL) OR (col_amount IS NULL AND col_debit IS NOT NULL AND col_credit IS NOT NULL)),
    CONSTRAINT ck_statement_import_mappings_name_not_blank CHECK (length(trim(name)) > 0),
    CONSTRAINT fk_statement_import_mappings_bank_account_id_bank_accounts FOREIGN KEY(bank_account_id) REFERENCES bank_accounts (id)
)""",
    ),
    (
        "bank_statements",
        """CREATE TABLE bank_statements (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    bank_account_id INTEGER NOT NULL,
    mapping_id INTEGER,
    statement_reference VARCHAR(50) NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    opening_balance_minor INTEGER NOT NULL,
    closing_balance_minor INTEGER NOT NULL,
    file_name VARCHAR(255) NOT NULL,
    file_sha256 VARCHAR(64) NOT NULL,
    rows_imported INTEGER NOT NULL,
    duplicates_excluded INTEGER NOT NULL,
    imported_by_user_id INTEGER NOT NULL,
    imported_at DATETIME NOT NULL,
    CONSTRAINT pk_bank_statements PRIMARY KEY (id),
    CONSTRAINT uq_bank_statements_bank_account_id_file_sha256 UNIQUE (bank_account_id, file_sha256),
    CONSTRAINT ck_bank_statements_period_ordered CHECK (period_end >= period_start),
    CONSTRAINT ck_bank_statements_counts_non_negative CHECK (rows_imported >= 0 AND duplicates_excluded >= 0),
    CONSTRAINT ck_bank_statements_duplicates_within_rows CHECK (duplicates_excluded <= rows_imported),
    CONSTRAINT ck_bank_statements_file_sha256_length CHECK (length(file_sha256) = 64),
    CONSTRAINT fk_bank_statements_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_bank_statements_bank_account_id_bank_accounts FOREIGN KEY(bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT fk_bank_statements_mapping_id_statement_import_mappings FOREIGN KEY(mapping_id) REFERENCES statement_import_mappings (id),
    CONSTRAINT fk_bank_statements_imported_by_user_id_users FOREIGN KEY(imported_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "bank_transactions",
        """CREATE TABLE bank_transactions (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    bank_account_id INTEGER NOT NULL,
    statement_id INTEGER NOT NULL,
    row_number INTEGER NOT NULL,
    bank_txn_id VARCHAR(30) NOT NULL,
    txn_date DATE NOT NULL,
    reference VARCHAR(200) NOT NULL,
    amount_minor INTEGER NOT NULL,
    currency_code CHAR(3) NOT NULL,
    status VARCHAR(10) DEFAULT 'unmatched' NOT NULL,
    duplicate_of_id INTEGER,
    CONSTRAINT pk_bank_transactions PRIMARY KEY (id),
    CONSTRAINT uq_bank_transactions_statement_id_row_number UNIQUE (statement_id, row_number),
    CONSTRAINT ck_bank_transactions_amount_non_zero CHECK (amount_minor <> 0),
    CONSTRAINT ck_bank_transactions_status_values CHECK (status IN ('unmatched', 'matched', 'duplicate')),
    CONSTRAINT ck_bank_transactions_duplicate_has_original CHECK ((status = 'duplicate') = (duplicate_of_id IS NOT NULL)),
    CONSTRAINT ck_bank_transactions_row_number_positive CHECK (row_number >= 1),
    CONSTRAINT ck_bank_transactions_bank_txn_id_length CHECK (length(bank_txn_id) BETWEEN 1 AND 30),
    CONSTRAINT ck_bank_transactions_reference_length CHECK (length(reference) <= 200),
    CONSTRAINT fk_bank_transactions_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_bank_transactions_bank_account_id_bank_accounts FOREIGN KEY(bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT fk_bank_transactions_statement_id_bank_statements FOREIGN KEY(statement_id) REFERENCES bank_statements (id),
    CONSTRAINT fk_bank_transactions_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_bank_transactions_duplicate_of_id_bank_transactions FOREIGN KEY(duplicate_of_id) REFERENCES bank_transactions (id)
)""",
    ),
    (
        "reconciliation_sessions",
        """CREATE TABLE reconciliation_sessions (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    bank_account_id INTEGER NOT NULL,
    statement_id INTEGER NOT NULL,
    session_number VARCHAR(30) NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    status VARCHAR(20) DEFAULT 'in_progress' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    submitted_by_user_id INTEGER,
    submitted_at DATETIME,
    signed_off_by_user_id INTEGER,
    signed_off_at DATETIME,
    rejection_reason VARCHAR(500),
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    statement_closing_minor INTEGER,
    ledger_before_adjustments_minor INTEGER,
    adjustments_minor INTEGER,
    adjusted_ledger_minor INTEGER,
    unadjusted_difference_minor INTEGER,
    unpresented_payments_minor INTEGER,
    deposits_in_transit_minor INTEGER,
    reconciled_bank_minor INTEGER,
    unreconciled_difference_minor INTEGER,
    statement_rows_imported INTEGER,
    duplicate_rows_excluded INTEGER,
    auto_matched_pairs INTEGER,
    reference_mismatch_count INTEGER,
    bank_fee_rows INTEGER,
    bank_fees_minor INTEGER,
    unmatched_bank_rows INTEGER,
    unmatched_bank_minor INTEGER,
    unpresented_payment_count INTEGER,
    deposit_in_transit_count INTEGER,
    CONSTRAINT pk_reconciliation_sessions PRIMARY KEY (id),
    CONSTRAINT ck_reconciliation_sessions_status_values CHECK (status IN ('in_progress', 'pending_signoff', 'closed')),
    CONSTRAINT ck_reconciliation_sessions_period_ordered CHECK (period_end >= period_start),
    CONSTRAINT ck_reconciliation_sessions_signoff_not_preparer CHECK (signed_off_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_reconciliation_sessions_signoff_not_submitter CHECK (signed_off_by_user_id <> submitted_by_user_id),
    CONSTRAINT ck_reconciliation_sessions_closed_has_signoff_and_snapshot CHECK (status <> 'closed' OR (signed_off_by_user_id IS NOT NULL AND signed_off_at IS NOT NULL AND statement_closing_minor IS NOT NULL AND ledger_before_adjustments_minor IS NOT NULL AND adjustments_minor IS NOT NULL AND adjusted_ledger_minor IS NOT NULL AND unadjusted_difference_minor IS NOT NULL AND unpresented_payments_minor IS NOT NULL AND deposits_in_transit_minor IS NOT NULL AND reconciled_bank_minor IS NOT NULL AND unreconciled_difference_minor IS NOT NULL AND statement_rows_imported IS NOT NULL AND duplicate_rows_excluded IS NOT NULL AND auto_matched_pairs IS NOT NULL AND reference_mismatch_count IS NOT NULL AND bank_fee_rows IS NOT NULL AND bank_fees_minor IS NOT NULL AND unmatched_bank_rows IS NOT NULL AND unmatched_bank_minor IS NOT NULL AND unpresented_payment_count IS NOT NULL AND deposit_in_transit_count IS NOT NULL)),
    CONSTRAINT ck_reconciliation_sessions_snapshot_only_when_closed CHECK (status = 'closed' OR (statement_closing_minor IS NULL AND ledger_before_adjustments_minor IS NULL AND adjustments_minor IS NULL AND adjusted_ledger_minor IS NULL AND unadjusted_difference_minor IS NULL AND unpresented_payments_minor IS NULL AND deposits_in_transit_minor IS NULL AND reconciled_bank_minor IS NULL AND unreconciled_difference_minor IS NULL AND statement_rows_imported IS NULL AND duplicate_rows_excluded IS NULL AND auto_matched_pairs IS NULL AND reference_mismatch_count IS NULL AND bank_fee_rows IS NULL AND bank_fees_minor IS NULL AND unmatched_bank_rows IS NULL AND unmatched_bank_minor IS NULL AND unpresented_payment_count IS NULL AND deposit_in_transit_count IS NULL)),
    CONSTRAINT ck_reconciliation_sessions_pending_has_submitter CHECK (status <> 'pending_signoff' OR (submitted_by_user_id IS NOT NULL AND submitted_at IS NOT NULL)),
    CONSTRAINT fk_reconciliation_sessions_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_reconciliation_sessions_bank_account_id_bank_accounts FOREIGN KEY(bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT uq_reconciliation_sessions_statement_id UNIQUE (statement_id),
    CONSTRAINT fk_reconciliation_sessions_statement_id_bank_statements FOREIGN KEY(statement_id) REFERENCES bank_statements (id),
    CONSTRAINT uq_reconciliation_sessions_session_number UNIQUE (session_number),
    CONSTRAINT fk_reconciliation_sessions_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_reconciliation_sessions_submitted_by_user_id_users FOREIGN KEY(submitted_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_reconciliation_sessions_signed_off_by_user_id_users FOREIGN KEY(signed_off_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_reconciliation_sessions_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "reconciliation_matches",
        """CREATE TABLE reconciliation_matches (
    id INTEGER NOT NULL,
    session_id INTEGER NOT NULL,
    match_type VARCHAR(12) NOT NULL,
    rule VARCHAR(14) NOT NULL,
    reason VARCHAR(500),
    status VARCHAR(10) DEFAULT 'active' NOT NULL,
    created_by_user_id INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    reversed_by_user_id INTEGER,
    reversed_at DATETIME,
    reversal_reason VARCHAR(500),
    CONSTRAINT pk_reconciliation_matches PRIMARY KEY (id),
    CONSTRAINT ck_reconciliation_matches_match_type_values CHECK (match_type IN ('auto', 'manual', 'adjustment')),
    CONSTRAINT ck_reconciliation_matches_rule_values CHECK (rule IN ('R1', 'manual', 'R2_confirmed', 'adjustment')),
    CONSTRAINT ck_reconciliation_matches_status_values CHECK (status IN ('active', 'reversed')),
    CONSTRAINT ck_reconciliation_matches_type_matches_rule CHECK ((match_type = 'auto' AND rule = 'R1') OR (match_type = 'manual' AND rule IN ('manual', 'R2_confirmed')) OR (match_type = 'adjustment' AND rule = 'adjustment')),
    CONSTRAINT ck_reconciliation_matches_manual_has_reason CHECK (rule NOT IN ('manual', 'R2_confirmed') OR (reason IS NOT NULL AND length(trim(reason)) BETWEEN 5 AND 500)),
    CONSTRAINT ck_reconciliation_matches_reversed_has_who_when_why CHECK (status <> 'reversed' OR (reversed_by_user_id IS NOT NULL AND reversed_at IS NOT NULL AND reversal_reason IS NOT NULL)),
    CONSTRAINT fk_reconciliation_matches_session_id_reconciliation_sessions FOREIGN KEY(session_id) REFERENCES reconciliation_sessions (id),
    CONSTRAINT fk_reconciliation_matches_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_reconciliation_matches_reversed_by_user_id_users FOREIGN KEY(reversed_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "reconciliation_match_items",
        """CREATE TABLE reconciliation_match_items (
    id INTEGER NOT NULL,
    match_id INTEGER NOT NULL,
    bank_transaction_id INTEGER,
    ledger_entry_id INTEGER,
    is_active BOOLEAN DEFAULT 1 NOT NULL,
    CONSTRAINT pk_reconciliation_match_items PRIMARY KEY (id),
    CONSTRAINT ck_reconciliation_match_items_exactly_one_side CHECK ((bank_transaction_id IS NULL) <> (ledger_entry_id IS NULL)),
    CONSTRAINT fk_reconciliation_match_items_match_id_reconciliation_matches FOREIGN KEY(match_id) REFERENCES reconciliation_matches (id),
    CONSTRAINT fk_reconciliation_match_items_bank_transaction_id_bank_transactions FOREIGN KEY(bank_transaction_id) REFERENCES bank_transactions (id),
    CONSTRAINT fk_reconciliation_match_items_ledger_entry_id_ledger_entries FOREIGN KEY(ledger_entry_id) REFERENCES ledger_entries (id)
)""",
    ),
    (
        "reconciliation_adjustments",
        """CREATE TABLE reconciliation_adjustments (
    id INTEGER NOT NULL,
    session_id INTEGER NOT NULL,
    kind VARCHAR(12) NOT NULL,
    gl_date DATE NOT NULL,
    total_minor INTEGER NOT NULL,
    status VARCHAR(20) DEFAULT 'pending_approval' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    journal_id INTEGER,
    CONSTRAINT pk_reconciliation_adjustments PRIMARY KEY (id),
    CONSTRAINT ck_reconciliation_adjustments_kind_values CHECK (kind IN ('bank_charges', 'suspense')),
    CONSTRAINT ck_reconciliation_adjustments_status_values CHECK (status IN ('pending_approval', 'posted', 'rejected')),
    CONSTRAINT ck_reconciliation_adjustments_total_positive CHECK (total_minor > 0),
    CONSTRAINT ck_reconciliation_adjustments_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_reconciliation_adjustments_posted_has_approver CHECK (status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_reconciliation_adjustments_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT fk_reconciliation_adjustments_session_id_reconciliation_sessions FOREIGN KEY(session_id) REFERENCES reconciliation_sessions (id),
    CONSTRAINT fk_reconciliation_adjustments_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_reconciliation_adjustments_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_reconciliation_adjustments_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id),
    CONSTRAINT uq_reconciliation_adjustments_journal_id UNIQUE (journal_id),
    CONSTRAINT fk_reconciliation_adjustments_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id)
)""",
    ),
    (
        "reconciliation_exceptions",
        """CREATE TABLE reconciliation_exceptions (
    id INTEGER NOT NULL,
    session_id INTEGER NOT NULL,
    exception_type VARCHAR(20) NOT NULL,
    rule VARCHAR(10) NOT NULL,
    bank_transaction_id INTEGER,
    ledger_entry_id INTEGER,
    amount_minor INTEGER NOT NULL,
    status VARCHAR(12) DEFAULT 'open' NOT NULL,
    resolution VARCHAR(500),
    adjustment_id INTEGER,
    match_id INTEGER,
    created_by_user_id INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    resolved_by_user_id INTEGER,
    resolved_at DATETIME,
    note VARCHAR(500),
    CONSTRAINT pk_reconciliation_exceptions PRIMARY KEY (id),
    CONSTRAINT ck_reconciliation_exceptions_type_values CHECK (exception_type IN ('duplicate_import', 'reference_mismatch', 'bank_fee', 'unmatched_bank', 'unpresented_payment', 'deposit_in_transit', 'currency_mismatch')),
    CONSTRAINT ck_reconciliation_exceptions_rule_values CHECK (rule IN ('R0', 'R2', 'R3', 'R4', 'R5', 'currency')),
    CONSTRAINT ck_reconciliation_exceptions_status_values CHECK (status IN ('open', 'resolved', 'excluded', 'timing', 'superseded')),
    CONSTRAINT ck_reconciliation_exceptions_names_a_row_or_a_line CHECK (bank_transaction_id IS NOT NULL OR ledger_entry_id IS NOT NULL),
    CONSTRAINT ck_reconciliation_exceptions_type_matches_rule CHECK ((exception_type = 'duplicate_import' AND rule = 'R0') OR (exception_type = 'reference_mismatch' AND rule = 'R2') OR (exception_type = 'bank_fee' AND rule = 'R3') OR (exception_type = 'unmatched_bank' AND rule = 'R4') OR (exception_type IN ('unpresented_payment', 'deposit_in_transit') AND rule = 'R5') OR (exception_type = 'currency_mismatch' AND rule = 'currency')),
    CONSTRAINT ck_reconciliation_exceptions_resolved_has_who_and_when CHECK (status <> 'resolved' OR (resolved_by_user_id IS NOT NULL AND resolved_at IS NOT NULL)),
    CONSTRAINT fk_reconciliation_exceptions_session_id_reconciliation_sessions FOREIGN KEY(session_id) REFERENCES reconciliation_sessions (id),
    CONSTRAINT fk_reconciliation_exceptions_bank_transaction_id_bank_transactions FOREIGN KEY(bank_transaction_id) REFERENCES bank_transactions (id),
    CONSTRAINT fk_reconciliation_exceptions_ledger_entry_id_ledger_entries FOREIGN KEY(ledger_entry_id) REFERENCES ledger_entries (id),
    CONSTRAINT fk_reconciliation_exceptions_adjustment_id_reconciliation_adjustments FOREIGN KEY(adjustment_id) REFERENCES reconciliation_adjustments (id),
    CONSTRAINT fk_reconciliation_exceptions_match_id_reconciliation_matches FOREIGN KEY(match_id) REFERENCES reconciliation_matches (id),
    CONSTRAINT fk_reconciliation_exceptions_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_reconciliation_exceptions_resolved_by_user_id_users FOREIGN KEY(resolved_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "suspense_items",
        """CREATE TABLE suspense_items (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    bank_account_id INTEGER NOT NULL,
    bank_transaction_id INTEGER NOT NULL,
    session_id INTEGER NOT NULL,
    amount_minor INTEGER NOT NULL,
    currency_code CHAR(3) NOT NULL,
    opened_on DATE NOT NULL,
    journal_id INTEGER NOT NULL,
    status VARCHAR(20) DEFAULT 'open' NOT NULL,
    clearing_account_id INTEGER,
    clearing_counterparty_type VARCHAR(10),
    clearing_counterparty_code VARCHAR(30),
    clearing_gl_date DATE,
    clearing_reason VARCHAR(500),
    clearance_prepared_by_user_id INTEGER,
    clearance_prepared_at DATETIME,
    clearance_approved_by_user_id INTEGER,
    clearance_approved_at DATETIME,
    clearing_journal_id INTEGER,
    CONSTRAINT pk_suspense_items PRIMARY KEY (id),
    CONSTRAINT ck_suspense_items_status_values CHECK (status IN ('open', 'pending_clearance', 'cleared')),
    CONSTRAINT ck_suspense_items_amount_non_zero CHECK (amount_minor <> 0),
    CONSTRAINT ck_suspense_items_clearance_approver_not_preparer CHECK (clearance_approved_by_user_id <> clearance_prepared_by_user_id),
    CONSTRAINT ck_suspense_items_clearing_reason_length CHECK (clearing_reason IS NULL OR length(trim(clearing_reason)) BETWEEN 5 AND 500),
    CONSTRAINT ck_suspense_items_cleared_has_journal_and_approver CHECK (status <> 'cleared' OR (clearing_journal_id IS NOT NULL AND clearance_approved_by_user_id IS NOT NULL)),
    CONSTRAINT ck_suspense_items_clearance_has_target_and_preparer CHECK (status = 'open' OR (clearing_account_id IS NOT NULL AND clearance_prepared_by_user_id IS NOT NULL)),
    CONSTRAINT fk_suspense_items_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_suspense_items_bank_account_id_bank_accounts FOREIGN KEY(bank_account_id) REFERENCES bank_accounts (id),
    CONSTRAINT uq_suspense_items_bank_transaction_id UNIQUE (bank_transaction_id),
    CONSTRAINT fk_suspense_items_bank_transaction_id_bank_transactions FOREIGN KEY(bank_transaction_id) REFERENCES bank_transactions (id),
    CONSTRAINT fk_suspense_items_session_id_reconciliation_sessions FOREIGN KEY(session_id) REFERENCES reconciliation_sessions (id),
    CONSTRAINT fk_suspense_items_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_suspense_items_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id),
    CONSTRAINT fk_suspense_items_clearing_account_id_chart_of_accounts FOREIGN KEY(clearing_account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_suspense_items_clearance_prepared_by_user_id_users FOREIGN KEY(clearance_prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_suspense_items_clearance_approved_by_user_id_users FOREIGN KEY(clearance_approved_by_user_id) REFERENCES users (id),
    CONSTRAINT uq_suspense_items_clearing_journal_id UNIQUE (clearing_journal_id),
    CONSTRAINT fk_suspense_items_clearing_journal_id_journal_headers FOREIGN KEY(clearing_journal_id) REFERENCES journal_headers (id)
)""",
    ),
    (
        "balance_sheet_reconciliations",
        """CREATE TABLE balance_sheet_reconciliations (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    account_id INTEGER NOT NULL,
    period_id INTEGER NOT NULL,
    gl_balance_minor INTEGER NOT NULL,
    support_source VARCHAR(20) NOT NULL,
    supporting_balance_minor INTEGER NOT NULL,
    difference_minor INTEGER NOT NULL,
    currency_code CHAR(3) NOT NULL,
    explanation VARCHAR(1000),
    status VARCHAR(10) DEFAULT 'prepared' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    reviewed_by_user_id INTEGER,
    reviewed_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    CONSTRAINT pk_balance_sheet_reconciliations PRIMARY KEY (id),
    CONSTRAINT ck_balance_sheet_reconciliations_support_source_values CHECK (support_source IN ('bank_reconciliation', 'subledger', 'suspense', 'manual')),
    CONSTRAINT ck_balance_sheet_reconciliations_status_values CHECK (status IN ('prepared', 'reviewed', 'rejected')),
    CONSTRAINT ck_balance_sheet_reconciliations_difference_equals_gl_less_support CHECK (difference_minor = gl_balance_minor - supporting_balance_minor),
    CONSTRAINT ck_balance_sheet_reconciliations_reviewer_not_preparer CHECK (reviewed_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_balance_sheet_reconciliations_reviewed_has_reviewer_and_agrees CHECK (status <> 'reviewed' OR (reviewed_by_user_id IS NOT NULL AND difference_minor = 0)),
    CONSTRAINT ck_balance_sheet_reconciliations_rejected_has_who_and_why CHECK (status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejection_reason IS NOT NULL)),
    CONSTRAINT ck_balance_sheet_reconciliations_explanation_length CHECK (length(explanation) <= 1000),
    CONSTRAINT fk_balance_sheet_reconciliations_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_balance_sheet_reconciliations_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_balance_sheet_reconciliations_period_id_financial_periods FOREIGN KEY(period_id) REFERENCES financial_periods (id),
    CONSTRAINT fk_balance_sheet_reconciliations_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_balance_sheet_reconciliations_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_balance_sheet_reconciliations_reviewed_by_user_id_users FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_balance_sheet_reconciliations_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
)

_BANKING_INDEXES: tuple[str, ...] = (
    "CREATE INDEX ix_bank_accounts_company_id ON bank_accounts (company_id)",
    "CREATE INDEX ix_bank_statements_company_id ON bank_statements (company_id)",
    "CREATE INDEX ix_bank_transactions_bank_account_id_txn_date ON bank_transactions (bank_account_id, txn_date)",
    "CREATE INDEX ix_bank_transactions_statement_id ON bank_transactions (statement_id)",
    "CREATE UNIQUE INDEX uq_bank_transactions_bank_account_id_bank_txn_id_live ON bank_transactions (bank_account_id, bank_txn_id) WHERE status <> 'duplicate'",
    "CREATE INDEX ix_reconciliation_sessions_bank_account_id ON reconciliation_sessions (bank_account_id)",
    "CREATE INDEX ix_reconciliation_sessions_company_id_status ON reconciliation_sessions (company_id, status)",
    "CREATE INDEX ix_reconciliation_matches_session_id ON reconciliation_matches (session_id)",
    "CREATE INDEX ix_reconciliation_match_items_match_id ON reconciliation_match_items (match_id)",
    "CREATE UNIQUE INDEX uq_reconciliation_match_items_bank_transaction_id_active ON reconciliation_match_items (bank_transaction_id) WHERE is_active = 1",
    "CREATE UNIQUE INDEX uq_reconciliation_match_items_ledger_entry_id_active ON reconciliation_match_items (ledger_entry_id) WHERE is_active = 1",
    "CREATE INDEX ix_reconciliation_adjustments_session_id ON reconciliation_adjustments (session_id)",
    "CREATE INDEX ix_reconciliation_exceptions_bank_transaction_id ON reconciliation_exceptions (bank_transaction_id)",
    "CREATE INDEX ix_reconciliation_exceptions_ledger_entry_id ON reconciliation_exceptions (ledger_entry_id)",
    "CREATE INDEX ix_reconciliation_exceptions_session_id_status ON reconciliation_exceptions (session_id, status)",
    "CREATE INDEX ix_suspense_items_company_id_status ON suspense_items (company_id, status)",
    "CREATE UNIQUE INDEX uq_balance_sheet_reconciliations_company_id_account_id_period_id_live ON balance_sheet_reconciliations (company_id, account_id, period_id) WHERE status <> 'rejected'",
)

_BANKING_TABLE_NAMES = (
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
)

# Every column of bank_transactions except `status` (the only one that may change).
_BANK_TRANSACTION_FIXED = (
    "id",
    "company_id",
    "bank_account_id",
    "statement_id",
    "row_number",
    "bank_txn_id",
    "txn_date",
    "reference",
    "amount_minor",
    "currency_code",
    "duplicate_of_id",
)

_SESSION_CLOSED = (
    "(SELECT status FROM reconciliation_sessions WHERE id = {row}.session_id) = 'closed'"
)
_MATCH_SESSION_CLOSED = (
    "(SELECT s.status FROM reconciliation_matches m "
    "JOIN reconciliation_sessions s ON s.id = m.session_id WHERE m.id = {row}.match_id) = 'closed'"
)


def _banking_trigger(name: str, event: str, table: str, when: str, message: str):
    return (
        name,
        f"CREATE TRIGGER {name} BEFORE {event} ON {table}\n"
        f"WHEN {when}\nBEGIN SELECT RAISE(ABORT, '{message}'); END",
    )


def _banking_triggers() -> tuple[tuple[str, str], ...]:
    """The P1 banking triggers (a closed session is frozen; bank rows are immutable)."""
    triggers: list[tuple[str, str]] = []

    # Everything under a closed reconciliation session: no INSERT, UPDATE or DELETE.
    children = (
        ("matches", "reconciliation_matches", _SESSION_CLOSED),
        ("exceptions", "reconciliation_exceptions", _SESSION_CLOSED),
        ("adjustments", "reconciliation_adjustments", _SESSION_CLOSED),
        ("match_items", "reconciliation_match_items", _MATCH_SESSION_CLOSED),
    )
    for short, table, closed in children:
        message = f"the reconciliation session is closed: its {short.replace('_', ' ')} are frozen"
        triggers.append(
            _banking_trigger(
                f"trg_rec_{short}_closed_insert", "INSERT", table, closed.format(row="NEW"), message
            )
        )
        triggers.append(
            _banking_trigger(
                f"trg_rec_{short}_closed_update",
                "UPDATE",
                table,
                f"{closed.format(row='OLD')} OR {closed.format(row='NEW')}",
                message,
            )
        )
        triggers.append(
            _banking_trigger(
                f"trg_rec_{short}_closed_delete", "DELETE", table, closed.format(row="OLD"), message
            )
        )

    # The closed session row itself: the snapshot figures, the sign-off and every other column.
    triggers.append(
        _banking_trigger(
            "trg_rec_sessions_closed_no_update",
            "UPDATE",
            "reconciliation_sessions",
            "OLD.status = 'closed'",
            "a closed reconciliation session (and its snapshot figures) cannot be changed",
        )
    )
    triggers.append(
        _banking_trigger(
            "trg_rec_sessions_closed_no_delete",
            "DELETE",
            "reconciliation_sessions",
            "OLD.status = 'closed'",
            "a closed reconciliation session cannot be deleted",
        )
    )

    # Bank transactions: immutable except status; never deleted.
    changed = " OR ".join(f"NEW.{c} IS NOT OLD.{c}" for c in _BANK_TRANSACTION_FIXED)
    triggers.append(
        _banking_trigger(
            "trg_bank_transactions_immutable",
            "UPDATE",
            "bank_transactions",
            changed,
            "bank transactions are immutable except their status",
        )
    )
    triggers.append(
        _banking_trigger(
            "trg_bank_transactions_no_delete",
            "DELETE",
            "bank_transactions",
            "1",
            "bank transactions cannot be deleted",
        )
    )

    # An approved or posted adjustment needs its journal.
    needs_journal = (
        "NEW.journal_id IS NULL AND (NEW.status = 'posted' OR NEW.approved_by_user_id IS NOT NULL)"
    )
    for event in ("INSERT", "UPDATE"):
        triggers.append(
            _banking_trigger(
                f"trg_rec_adjustments_posted_needs_journal_{event.lower()}",
                event,
                "reconciliation_adjustments",
                needs_journal,
                "an approved or posted adjustment needs its journal",
            )
        )
    return tuple(triggers)


def _banking_trigger_names() -> tuple[str, ...]:
    return tuple(name for name, _ in _banking_triggers())


def _upgrade_banking() -> None:
    for _name, statement in _BANKING_TABLES:
        op.execute(statement)
    for statement in _BANKING_INDEXES:
        op.execute(statement)
    for _name, statement in _banking_triggers():
        op.execute(statement)


def _check_banking_tables_empty() -> None:
    """Refuse (before anything changes) to drop banking tables that hold rows."""
    connection = op.get_bind()
    held = {
        table: count
        for table in _BANKING_TABLE_NAMES
        if (count := connection.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar())
    }
    if held:
        listing = ", ".join(f"{table}: {count}" for table, count in held.items())
        raise RuntimeError(
            "Cannot downgrade 0004_day4_banking_reconciliation to 0003_day3_ap_ar_contractors: "
            f"these Day 4 banking tables hold rows ({listing}). "
            "Downgrading would destroy them. Restore a Day 3 backup instead."
        )


def _downgrade_banking() -> None:
    # Triggers first (they name other tables), then the tables, children before parents.
    for name in _banking_trigger_names():
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
    for table in reversed(_BANKING_TABLE_NAMES):
        op.execute(f"DROP TABLE {table}")


# --- end of banking section (P1) --------------------------------------------------------------


def upgrade() -> None:
    _upgrade_ledger()
    _upgrade_banking()


def downgrade() -> None:
    _check_downgrade_allowed()
    _check_banking_tables_empty()
    _downgrade_banking()
    _downgrade_ledger()
