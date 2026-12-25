"""Day 3: ledger hardening, sub-ledger journal sources and (later pieces) AP, AR, contractors.

Revision ID: 0003_day3_ap_ar_contractors
Revises: 0002_day2_general_ledger

Structure (so each Day 3 piece appends its own section to this file):
  upgrade():    _upgrade_ledger()  (P0, this section)
                then the later pieces append their own _upgrade_*() calls below it.
  downgrade():  _check_downgrade_allowed(), then the later pieces' _downgrade_*() calls (reverse
                order of upgrade), then _downgrade_ledger() last.

SUB-LEDGER SECTION (piece P1, below the ledger section)
  21 tables (exchange_rates, suppliers, customers, contractors, contractor_assignments, purchase
  orders and lines, goods receipts and lines, supplier invoices, lines and credit notes, payment
  batches, payments and batch lines, customer invoices and lines, receipts and allocations,
  timesheets and lines) created from frozen CREATE TABLE text compiled from app/models/*.py, plus
  74 document-integrity triggers. upgrade() runs the ledger section, then this one; downgrade()
  refuses if any of these tables holds rows, drops the triggers and tables, then runs the ledger
  downgrade.

LEDGER SECTION (piece P0)
  journal_headers: + source_reference, source allows the sub-ledger sources, two new CHECKs for
    segregation of duties and posting data. journal_lines / ledger_entries: counterparty type
    adds 'contractor' (ledger_entries gets the same CHECK). Four new triggers (B2-P1-3 a-d) and
    the seven Day 2 triggers, recreated.
  SQLite cannot alter a CHECK in place, so the three tables are rebuilt: the rows are copied to
  scratch tables, the old tables dropped (children first), the new ones created with the same
  column, index, partial index and constraint names, the rows copied back. The whole rebuild runs
  in one explicit transaction (pysqlite does not open one for DDL, and Alembic does not for
  SQLite) with `PRAGMA defer_foreign_keys = ON`, so a failure leaves the Day 2 tables untouched.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_day3_ap_ar_contractors"
down_revision: str | None = "0002_day2_general_ledger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# --- ledger section (P0) --------------------------------------------------------------------

DAY2_SOURCES = "'manual'"
DAY3_SOURCES = "'manual', 'ap_invoice', 'ap_credit_note', 'ap_payment', 'ar_invoice', 'ar_receipt'"
DAY2_COUNTERPARTY = "'customer', 'supplier'"
DAY3_COUNTERPARTY = "'customer', 'supplier', 'contractor'"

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
_HEADER_COLUMNS_DAY2 = (
    "id",
    "company_id",
    "journal_number",
    "source",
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
_PROTECTED_HEADER_COLUMNS = tuple(
    column
    for column in (*_HEADER_COLUMNS_DAY2, "source_reference")
    if column not in _WORKFLOW_COLUMNS
)
_LINE_COLUMNS = (
    "id",
    "journal_id",
    "line_number",
    "account_id",
    "side",
    "currency_code",
    "transaction_amount_minor",
    "exchange_rate",
    "functional_amount_minor",
    "description",
    "project_id",
    "cost_centre_id",
    "counterparty_type",
    "counterparty_code",
    "reference",
)
_ENTRY_COLUMNS = (
    "id",
    "company_id",
    "journal_id",
    "journal_line_id",
    "account_id",
    "period_id",
    "gl_date",
    "debit_minor",
    "credit_minor",
    "currency_code",
    "transaction_currency_code",
    "transaction_amount_minor",
    "project_id",
    "cost_centre_id",
    "counterparty_type",
    "counterparty_code",
    "reference",
    "posted_at",
)

_DAY2_TRIGGERS = (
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
)

_PROTECTED_CHANGED = " OR ".join(
    f"NEW.{column} IS NOT OLD.{column}" for column in _PROTECTED_HEADER_COLUMNS
)
_LEGAL_TRANSITION = (
    "(OLD.status = 'draft' AND NEW.status IN ('pending_approval', 'rejected')) "
    "OR (OLD.status = 'pending_approval' AND NEW.status IN ('approved', 'rejected')) "
    "OR (OLD.status = 'approved' AND NEW.status = 'posted')"
)
_ENTRY_MATCHES_LINE = """EXISTS (
  SELECT 1
  FROM journal_headers h
  JOIN journal_lines l ON l.journal_id = h.id
  WHERE h.id = NEW.journal_id
    AND l.id = NEW.journal_line_id
    AND h.status = 'approved'
    AND h.company_id = NEW.company_id
    AND h.gl_date = NEW.gl_date
    AND h.period_id = NEW.period_id
    AND l.account_id = NEW.account_id
    AND ((l.side = 'Dr' AND NEW.debit_minor = l.functional_amount_minor AND NEW.credit_minor = 0)
      OR (l.side = 'Cr' AND NEW.credit_minor = l.functional_amount_minor AND NEW.debit_minor = 0))
)"""

_DAY3_TRIGGERS = (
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
WHEN NOT {_ENTRY_MATCHES_LINE}
BEGIN SELECT RAISE(ABORT, 'a ledger entry must equal a line of an approved journal'); END""",
    ),
)

_ALL_TRIGGER_NAMES = tuple(name for name, _ in (*_DAY2_TRIGGERS, *_DAY3_TRIGGERS))


def _begin_atomic() -> None:
    """Open a real transaction now (pysqlite starts none for DDL) and defer FK checks to commit."""
    connection = op.get_bind()
    dbapi_connection = connection.connection.dbapi_connection
    if not dbapi_connection.in_transaction:
        op.execute("BEGIN")
    op.execute("PRAGMA defer_foreign_keys = ON")


def _create_ledger_tables(*, day3: bool) -> None:
    sources = DAY3_SOURCES if day3 else DAY2_SOURCES
    counterparty = DAY3_COUNTERPARTY if day3 else DAY2_COUNTERPARTY
    header_columns = [
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("journal_number", sa.String(length=30), nullable=True),
        sa.Column("source", sa.String(length=20), server_default="manual", nullable=False),
        *([sa.Column("source_reference", sa.String(length=50), nullable=True)] if day3 else []),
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
    ]
    header_checks = [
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
    ]
    if day3:
        header_checks += [
            sa.CheckConstraint(
                "status NOT IN ('approved', 'posted') OR "
                "(approved_by_user_id IS NOT NULL AND approved_by_user_id <> prepared_by_user_id)",
                name=op.f("ck_journal_headers_approved_has_distinct_approver"),
            ),
            sa.CheckConstraint(
                "status <> 'posted' OR (posted_by_user_id IS NOT NULL AND posted_at IS NOT NULL)",
                name=op.f("ck_journal_headers_posted_has_poster"),
            ),
        ]
    op.create_table(
        "journal_headers",
        *header_columns,
        *header_checks,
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

    op.create_table(
        "journal_lines",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("journal_id", sa.Integer(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("side", sa.String(length=2), nullable=False),
        sa.Column("currency_code", sa.CHAR(length=3), nullable=False),
        sa.Column("transaction_amount_minor", sa.Integer(), nullable=False),
        sa.Column("exchange_rate", sa.String(length=20), nullable=False),
        sa.Column("functional_amount_minor", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=True),
        sa.Column("project_id", sa.Integer(), nullable=True),
        sa.Column("cost_centre_id", sa.Integer(), nullable=True),
        sa.Column("counterparty_type", sa.String(length=10), nullable=True),
        sa.Column("counterparty_code", sa.String(length=30), nullable=True),
        sa.Column("reference", sa.String(length=50), nullable=True),
        sa.CheckConstraint(
            f"counterparty_type IS NULL OR counterparty_type IN ({counterparty})",
            name=op.f("ck_journal_lines_counterparty_type_values"),
        ),
        sa.CheckConstraint("side IN ('Dr', 'Cr')", name=op.f("ck_journal_lines_side_values")),
        sa.CheckConstraint(
            "functional_amount_minor >= 0",
            name=op.f("ck_journal_lines_functional_amount_non_negative"),
        ),
        sa.CheckConstraint(
            "transaction_amount_minor >= 0",
            name=op.f("ck_journal_lines_transaction_amount_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chart_of_accounts.id"],
            name=op.f("fk_journal_lines_account_id_chart_of_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["cost_centre_id"],
            ["cost_centres.id"],
            name=op.f("fk_journal_lines_cost_centre_id_cost_centres"),
        ),
        sa.ForeignKeyConstraint(
            ["currency_code"],
            ["currencies.code"],
            name=op.f("fk_journal_lines_currency_code_currencies"),
        ),
        sa.ForeignKeyConstraint(
            ["journal_id"],
            ["journal_headers.id"],
            name=op.f("fk_journal_lines_journal_id_journal_headers"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_journal_lines_project_id_projects")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_journal_lines")),
        sa.UniqueConstraint(
            "journal_id", "line_number", name=op.f("uq_journal_lines_journal_id_line_number")
        ),
    )

    entry_checks = [
        sa.CheckConstraint(
            "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)",
            name=op.f("ck_ledger_entries_exactly_one_side"),
        ),
        sa.CheckConstraint(
            "debit_minor >= 0 AND credit_minor >= 0",
            name=op.f("ck_ledger_entries_amounts_non_negative"),
        ),
    ]
    if day3:
        entry_checks.append(
            sa.CheckConstraint(
                f"counterparty_type IS NULL OR counterparty_type IN ({counterparty})",
                name=op.f("ck_ledger_entries_counterparty_type_values"),
            )
        )
    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("journal_id", sa.Integer(), nullable=False),
        sa.Column("journal_line_id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("period_id", sa.Integer(), nullable=False),
        sa.Column("gl_date", sa.Date(), nullable=False),
        sa.Column("debit_minor", sa.Integer(), nullable=False),
        sa.Column("credit_minor", sa.Integer(), nullable=False),
        sa.Column("currency_code", sa.CHAR(length=3), nullable=False),
        sa.Column("transaction_currency_code", sa.CHAR(length=3), nullable=False),
        sa.Column("transaction_amount_minor", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=True),
        sa.Column("cost_centre_id", sa.Integer(), nullable=True),
        sa.Column("counterparty_type", sa.String(length=10), nullable=True),
        sa.Column("counterparty_code", sa.String(length=30), nullable=True),
        sa.Column("reference", sa.String(length=50), nullable=True),
        sa.Column("posted_at", sa.DateTime(), nullable=False),
        *entry_checks,
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chart_of_accounts.id"],
            name=op.f("fk_ledger_entries_account_id_chart_of_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_ledger_entries_company_id_companies")
        ),
        sa.ForeignKeyConstraint(
            ["cost_centre_id"],
            ["cost_centres.id"],
            name=op.f("fk_ledger_entries_cost_centre_id_cost_centres"),
        ),
        sa.ForeignKeyConstraint(
            ["currency_code"],
            ["currencies.code"],
            name=op.f("fk_ledger_entries_currency_code_currencies"),
        ),
        sa.ForeignKeyConstraint(
            ["journal_id"],
            ["journal_headers.id"],
            name=op.f("fk_ledger_entries_journal_id_journal_headers"),
        ),
        sa.ForeignKeyConstraint(
            ["journal_line_id"],
            ["journal_lines.id"],
            name=op.f("fk_ledger_entries_journal_line_id_journal_lines"),
        ),
        sa.ForeignKeyConstraint(
            ["period_id"],
            ["financial_periods.id"],
            name=op.f("fk_ledger_entries_period_id_financial_periods"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_ledger_entries_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["transaction_currency_code"],
            ["currencies.code"],
            name=op.f("fk_ledger_entries_transaction_currency_code_currencies"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ledger_entries")),
        sa.UniqueConstraint("journal_line_id", name=op.f("uq_ledger_entries_journal_line_id")),
    )
    op.create_index(
        "ix_ledger_entries_company_id_account_id_gl_date",
        "ledger_entries",
        ["company_id", "account_id", "gl_date"],
    )
    op.create_index(
        "ix_ledger_entries_company_id_gl_date", "ledger_entries", ["company_id", "gl_date"]
    )


def _rebuild_ledger_tables(*, day3: bool) -> None:
    """Rebuild journal_headers, journal_lines and ledger_entries with their data and triggers."""
    _begin_atomic()
    for name in _ALL_TRIGGER_NAMES:
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
    for table in ("journal_headers", "journal_lines", "ledger_entries"):
        op.execute(f"CREATE TABLE _old_{table} AS SELECT * FROM {table}")
    op.drop_table("ledger_entries")
    op.drop_table("journal_lines")
    op.drop_table("journal_headers")
    _create_ledger_tables(day3=day3)
    for table, columns in (
        ("journal_headers", _HEADER_COLUMNS_DAY2),
        ("journal_lines", _LINE_COLUMNS),
        ("ledger_entries", _ENTRY_COLUMNS),
    ):
        names = ", ".join(columns)
        op.execute(f"INSERT INTO {table} ({names}) SELECT {names} FROM _old_{table} ORDER BY id")
    for table in ("journal_headers", "journal_lines", "ledger_entries"):
        op.execute(f"DROP TABLE _old_{table}")
    for _name, statement in (*_DAY2_TRIGGERS, *(_DAY3_TRIGGERS if day3 else ())):
        op.execute(statement)


def _upgrade_ledger() -> None:
    _rebuild_ledger_tables(day3=True)


def _check_downgrade_allowed() -> None:
    """Refuse (before anything changes) to downgrade a database that holds Day 3 ledger data."""
    connection = op.get_bind()
    sub_ledger = connection.execute(
        sa.text("SELECT count(*) FROM journal_headers WHERE source <> 'manual'")
    ).scalar()
    contractor_lines = connection.execute(
        sa.text(
            "SELECT (SELECT count(*) FROM journal_lines WHERE counterparty_type = 'contractor') "
            "+ (SELECT count(*) FROM ledger_entries WHERE counterparty_type = 'contractor')"
        )
    ).scalar()
    if sub_ledger or contractor_lines:
        raise RuntimeError(
            "Cannot downgrade 0003_day3_ap_ar_contractors to 0002_day2_general_ledger: the "
            f"database holds Day 3 data ({sub_ledger} sub-ledger journal(s), {contractor_lines} "
            "contractor counterparty row(s)). Downgrading would destroy or corrupt it. "
            "Restore a Day 2 backup instead."
        )


def _downgrade_ledger() -> None:
    _rebuild_ledger_tables(day3=False)


# --- end of ledger section (P0) ---------------------------------------------------------------

# --- Day 3 sub-ledger section (piece P1) ----------------------------------------------------
#
# Tables: _TABLES (below) are the CREATE TABLE statements compiled from app/models/*.py by
# SQLAlchemy for SQLite, frozen here (a migration must not follow later model edits); _INDEXES
# likewise. Document-integrity triggers (the `_*_TRIGGERS` builders) are raw SQL in the style of the
# ledger section: lines change only while the parent is a draft, an approved document is frozen,
# goods receipts are insert-only, totals must match lines on submission, and so on.

_TABLES = (
    (
        "exchange_rates",
        """CREATE TABLE exchange_rates (
    id INTEGER NOT NULL,
    from_currency CHAR(3) NOT NULL,
    to_currency CHAR(3) NOT NULL,
    rate_date DATE NOT NULL,
    rate VARCHAR(20) NOT NULL,
    rate_type VARCHAR(10) DEFAULT 'daily' NOT NULL,
    source VARCHAR(30) NOT NULL,
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_exchange_rates PRIMARY KEY (id),
    CONSTRAINT uq_exchange_rates_from_currency_to_currency_rate_date UNIQUE (from_currency, to_currency, rate_date),
    CONSTRAINT ck_exchange_rates_pair_differs CHECK (from_currency <> to_currency),
    CONSTRAINT ck_exchange_rates_rate_format CHECK (rate GLOB '[0-9]*' AND rate NOT GLOB '*[^0-9.]*' AND rate NOT GLOB '*.*.*' AND rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(rate AS REAL) > 0),
    CONSTRAINT ck_exchange_rates_rate_type_values CHECK (rate_type IN ('daily', 'closing')),
    CONSTRAINT fk_exchange_rates_from_currency_currencies FOREIGN KEY(from_currency) REFERENCES currencies (code),
    CONSTRAINT fk_exchange_rates_to_currency_currencies FOREIGN KEY(to_currency) REFERENCES currencies (code)
)""",
    ),
    (
        "contractors",
        """CREATE TABLE contractors (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    code VARCHAR(30) NOT NULL,
    name VARCHAR(200) NOT NULL,
    contact_name VARCHAR(100),
    engagement_type VARCHAR(20) NOT NULL,
    currency_code CHAR(3) NOT NULL,
    payment_terms_days INTEGER NOT NULL,
    is_active BOOLEAN DEFAULT 1 NOT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_contractors PRIMARY KEY (id),
    CONSTRAINT ck_contractors_code_format CHECK (code GLOB 'CON-[A-Z][A-Z]-*' AND substr(code, 8) NOT GLOB '*[^A-Z0-9]*' AND length(code) BETWEEN 9 AND 19),
    CONSTRAINT ck_contractors_payment_terms_range CHECK (payment_terms_days BETWEEN 0 AND 180),
    CONSTRAINT ck_contractors_engagement_values CHECK (engagement_type IN ('limited_company', 'umbrella', 'sole_trader')),
    CONSTRAINT fk_contractors_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_contractors_code UNIQUE (code),
    CONSTRAINT fk_contractors_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code)
)""",
    ),
    (
        "customers",
        """CREATE TABLE customers (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    code VARCHAR(30) NOT NULL,
    name VARCHAR(200) NOT NULL,
    country_code CHAR(2) NOT NULL,
    currency_code CHAR(3) NOT NULL,
    payment_terms_days INTEGER NOT NULL,
    credit_limit_minor INTEGER,
    is_active BOOLEAN DEFAULT 1 NOT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_customers PRIMARY KEY (id),
    CONSTRAINT uq_customers_company_id_name UNIQUE (company_id, name),
    CONSTRAINT ck_customers_code_format CHECK (code GLOB 'CUS-[A-Z][A-Z]-*' AND substr(code, 8) NOT GLOB '*[^A-Z0-9]*' AND length(code) BETWEEN 9 AND 19),
    CONSTRAINT ck_customers_payment_terms_range CHECK (payment_terms_days BETWEEN 0 AND 180),
    CONSTRAINT ck_customers_credit_limit CHECK (credit_limit_minor IS NULL OR credit_limit_minor >= 0),
    CONSTRAINT fk_customers_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_customers_code UNIQUE (code),
    CONSTRAINT fk_customers_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code)
)""",
    ),
    (
        "suppliers",
        """CREATE TABLE suppliers (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    code VARCHAR(30) NOT NULL,
    name VARCHAR(200) NOT NULL,
    country_code CHAR(2) NOT NULL,
    currency_code CHAR(3) NOT NULL,
    payment_terms_days INTEGER NOT NULL,
    supplier_type VARCHAR(20) NOT NULL,
    is_active BOOLEAN DEFAULT 1 NOT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_suppliers PRIMARY KEY (id),
    CONSTRAINT uq_suppliers_company_id_name UNIQUE (company_id, name),
    CONSTRAINT ck_suppliers_code_format CHECK (code GLOB 'SUP-[A-Z][A-Z]-*' AND substr(code, 8) NOT GLOB '*[^A-Z0-9]*' AND length(code) BETWEEN 9 AND 19),
    CONSTRAINT ck_suppliers_payment_terms_range CHECK (payment_terms_days BETWEEN 0 AND 180),
    CONSTRAINT ck_suppliers_supplier_type_values CHECK (supplier_type IN ('materials', 'subcontractor', 'plant', 'services', 'utilities', 'other')),
    CONSTRAINT fk_suppliers_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_suppliers_code UNIQUE (code),
    CONSTRAINT fk_suppliers_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code)
)""",
    ),
    (
        "contractor_assignments",
        """CREATE TABLE contractor_assignments (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    assignment_number VARCHAR(30) NOT NULL,
    contractor_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    description VARCHAR(200) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    hourly_rate_minor INTEGER NOT NULL,
    currency_code CHAR(3) NOT NULL,
    approver_user_id INTEGER NOT NULL,
    status VARCHAR(10) DEFAULT 'active' NOT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_contractor_assignments PRIMARY KEY (id),
    CONSTRAINT ck_contractor_assignments_end_after_start CHECK (end_date >= start_date),
    CONSTRAINT ck_contractor_assignments_hourly_rate_positive CHECK (hourly_rate_minor > 0),
    CONSTRAINT ck_contractor_assignments_status_values CHECK (status IN ('active', 'ended')),
    CONSTRAINT fk_contractor_assignments_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_contractor_assignments_assignment_number UNIQUE (assignment_number),
    CONSTRAINT fk_contractor_assignments_contractor_id_contractors FOREIGN KEY(contractor_id) REFERENCES contractors (id),
    CONSTRAINT fk_contractor_assignments_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_contractor_assignments_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_contractor_assignments_approver_user_id_users FOREIGN KEY(approver_user_id) REFERENCES users (id)
)""",
    ),
    (
        "payment_batches",
        """CREATE TABLE payment_batches (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    batch_number VARCHAR(30) NOT NULL,
    payment_date DATE NOT NULL,
    bank_account_code VARCHAR(4) DEFAULT '1010' NOT NULL,
    currency_code CHAR(3) NOT NULL,
    total_functional_minor INTEGER DEFAULT '0' NOT NULL,
    payment_count INTEGER DEFAULT '0' NOT NULL,
    status VARCHAR(20) DEFAULT 'draft' NOT NULL,
    created_by_user_id INTEGER NOT NULL,
    submitted_at DATETIME,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    released_by_user_id INTEGER,
    released_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    cancelled_at DATETIME,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_payment_batches PRIMARY KEY (id),
    CONSTRAINT ck_payment_batches_status_values CHECK (status IN ('draft', 'pending_approval', 'approved', 'released', 'rejected', 'cancelled')),
    CONSTRAINT ck_payment_batches_bank_account CHECK (bank_account_code IN ('1010')),
    CONSTRAINT ck_payment_batches_total_non_negative CHECK (total_functional_minor >= 0),
    CONSTRAINT ck_payment_batches_payment_count_non_negative CHECK (payment_count >= 0),
    CONSTRAINT ck_payment_batches_approver_not_creator CHECK (approved_by_user_id <> created_by_user_id),
    CONSTRAINT ck_payment_batches_releaser_not_creator CHECK (released_by_user_id <> created_by_user_id),
    CONSTRAINT ck_payment_batches_releaser_not_approver CHECK (released_by_user_id <> approved_by_user_id),
    CONSTRAINT ck_payment_batches_approved_has_approver CHECK (status NOT IN ('approved', 'released') OR approved_by_user_id IS NOT NULL),
    CONSTRAINT ck_payment_batches_released_has_releaser CHECK (status <> 'released' OR (released_by_user_id IS NOT NULL AND released_at IS NOT NULL)),
    CONSTRAINT ck_payment_batches_rejected_has_reason CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL),
    CONSTRAINT fk_payment_batches_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_payment_batches_batch_number UNIQUE (batch_number),
    CONSTRAINT fk_payment_batches_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_payment_batches_created_by_user_id_users FOREIGN KEY(created_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_payment_batches_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_payment_batches_released_by_user_id_users FOREIGN KEY(released_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_payment_batches_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "purchase_orders",
        """CREATE TABLE purchase_orders (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    po_number VARCHAR(30) NOT NULL,
    supplier_id INTEGER NOT NULL,
    order_date DATE NOT NULL,
    expected_delivery_date DATE,
    currency_code CHAR(3) NOT NULL,
    description VARCHAR(500),
    total_minor INTEGER DEFAULT '0' NOT NULL,
    status VARCHAR(20) DEFAULT 'draft' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    submitted_at DATETIME,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    cancelled_at DATETIME,
    closed_at DATETIME,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_purchase_orders PRIMARY KEY (id),
    CONSTRAINT ck_purchase_orders_status_values CHECK (status IN ('draft', 'pending_approval', 'approved', 'rejected', 'cancelled', 'closed')),
    CONSTRAINT ck_purchase_orders_total_non_negative CHECK (total_minor >= 0),
    CONSTRAINT ck_purchase_orders_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_purchase_orders_approved_has_approver CHECK (status <> 'approved' OR approved_by_user_id IS NOT NULL),
    CONSTRAINT ck_purchase_orders_rejected_has_reason CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL),
    CONSTRAINT fk_purchase_orders_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_purchase_orders_po_number UNIQUE (po_number),
    CONSTRAINT fk_purchase_orders_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id),
    CONSTRAINT fk_purchase_orders_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_purchase_orders_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_purchase_orders_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_purchase_orders_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "customer_invoices",
        """CREATE TABLE customer_invoices (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    invoice_number VARCHAR(30) NOT NULL,
    customer_id INTEGER NOT NULL,
    project_id INTEGER,
    contract_reference VARCHAR(50),
    invoice_date DATE NOT NULL,
    due_date DATE NOT NULL,
    currency_code CHAR(3) NOT NULL,
    exchange_rate VARCHAR(20) NOT NULL,
    gross_minor INTEGER NOT NULL,
    retention_rate VARCHAR(6) DEFAULT '0' NOT NULL,
    retention_minor INTEGER DEFAULT '0' NOT NULL,
    amount_due_minor INTEGER NOT NULL,
    functional_gross_minor INTEGER NOT NULL,
    functional_retention_minor INTEGER DEFAULT '0' NOT NULL,
    functional_amount_due_minor INTEGER NOT NULL,
    description VARCHAR(500),
    status VARCHAR(20) DEFAULT 'draft' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    submitted_at DATETIME,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    cancelled_at DATETIME,
    journal_id INTEGER,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_customer_invoices PRIMARY KEY (id),
    CONSTRAINT ck_customer_invoices_status_values CHECK (status IN ('draft', 'pending_approval', 'approved', 'rejected', 'cancelled')),
    CONSTRAINT ck_customer_invoices_exchange_rate_format CHECK (exchange_rate GLOB '[0-9]*' AND exchange_rate NOT GLOB '*[^0-9.]*' AND exchange_rate NOT GLOB '*.*.*' AND exchange_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(exchange_rate AS REAL) > 0),
    CONSTRAINT ck_customer_invoices_retention_rate_format CHECK (retention_rate GLOB '[0-9]*' AND retention_rate NOT GLOB '*[^0-9.]*' AND retention_rate NOT GLOB '*.*.*' AND retention_rate NOT GLOB '*.' AND retention_rate NOT GLOB '*.[0-9][0-9][0-9]*' AND CAST(retention_rate AS REAL) BETWEEN 0 AND 20),
    CONSTRAINT ck_customer_invoices_gross_positive CHECK (gross_minor > 0),
    CONSTRAINT ck_customer_invoices_retention_non_negative CHECK (retention_minor >= 0),
    CONSTRAINT ck_customer_invoices_amount_due_non_negative CHECK (amount_due_minor >= 0),
    CONSTRAINT ck_customer_invoices_amount_due_equals_gross_less_retention CHECK (amount_due_minor = gross_minor - retention_minor),
    CONSTRAINT ck_customer_invoices_retention_needs_project CHECK (retention_minor = 0 OR project_id IS NOT NULL),
    CONSTRAINT ck_customer_invoices_functional_non_negative CHECK (functional_gross_minor >= 0 AND functional_retention_minor >= 0 AND functional_amount_due_minor >= 0),
    CONSTRAINT ck_customer_invoices_due_after_invoice CHECK (due_date >= invoice_date),
    CONSTRAINT ck_customer_invoices_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_customer_invoices_approved_has_approver_and_journal CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)),
    CONSTRAINT ck_customer_invoices_rejected_has_reason CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL),
    CONSTRAINT fk_customer_invoices_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_customer_invoices_invoice_number UNIQUE (invoice_number),
    CONSTRAINT fk_customer_invoices_customer_id_customers FOREIGN KEY(customer_id) REFERENCES customers (id),
    CONSTRAINT fk_customer_invoices_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_customer_invoices_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_customer_invoices_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_customer_invoices_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_customer_invoices_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id),
    CONSTRAINT uq_customer_invoices_journal_id UNIQUE (journal_id),
    CONSTRAINT fk_customer_invoices_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id)
)""",
    ),
    (
        "customer_receipts",
        """CREATE TABLE customer_receipts (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    receipt_number VARCHAR(30) NOT NULL,
    customer_id INTEGER NOT NULL,
    receipt_date DATE NOT NULL,
    bank_account_code VARCHAR(4) DEFAULT '1010' NOT NULL,
    currency_code CHAR(3) NOT NULL,
    amount_minor INTEGER NOT NULL,
    payer_reference VARCHAR(50) NOT NULL,
    receipt_rate VARCHAR(20) NOT NULL,
    functional_amount_minor INTEGER NOT NULL,
    carrying_amount_minor INTEGER DEFAULT '0' NOT NULL,
    realised_fx_minor INTEGER DEFAULT '0' NOT NULL,
    status VARCHAR(20) DEFAULT 'draft' NOT NULL,
    recorded_by_user_id INTEGER NOT NULL,
    recorded_at DATETIME NOT NULL,
    submitted_at DATETIME,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    journal_id INTEGER,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_customer_receipts PRIMARY KEY (id),
    CONSTRAINT ck_customer_receipts_status_values CHECK (status IN ('draft', 'pending_approval', 'approved', 'rejected')),
    CONSTRAINT ck_customer_receipts_bank_account CHECK (bank_account_code IN ('1010')),
    CONSTRAINT ck_customer_receipts_receipt_rate_format CHECK (receipt_rate GLOB '[0-9]*' AND receipt_rate NOT GLOB '*[^0-9.]*' AND receipt_rate NOT GLOB '*.*.*' AND receipt_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(receipt_rate AS REAL) > 0),
    CONSTRAINT ck_customer_receipts_amount_positive CHECK (amount_minor > 0),
    CONSTRAINT ck_customer_receipts_functional_amount_positive CHECK (functional_amount_minor > 0),
    CONSTRAINT ck_customer_receipts_carrying_non_negative CHECK (carrying_amount_minor >= 0),
    CONSTRAINT ck_customer_receipts_approver_not_recorder CHECK (approved_by_user_id <> recorded_by_user_id),
    CONSTRAINT ck_customer_receipts_approved_has_approver_and_journal CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)),
    CONSTRAINT ck_customer_receipts_rejected_has_reason CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL),
    CONSTRAINT fk_customer_receipts_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_customer_receipts_receipt_number UNIQUE (receipt_number),
    CONSTRAINT fk_customer_receipts_customer_id_customers FOREIGN KEY(customer_id) REFERENCES customers (id),
    CONSTRAINT fk_customer_receipts_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_customer_receipts_recorded_by_user_id_users FOREIGN KEY(recorded_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_customer_receipts_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_customer_receipts_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id),
    CONSTRAINT uq_customer_receipts_journal_id UNIQUE (journal_id),
    CONSTRAINT fk_customer_receipts_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id)
)""",
    ),
    (
        "goods_receipts",
        """CREATE TABLE goods_receipts (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    grn_number VARCHAR(30) NOT NULL,
    purchase_order_id INTEGER NOT NULL,
    received_date DATE NOT NULL,
    received_by_user_id INTEGER NOT NULL,
    delivery_reference VARCHAR(50),
    notes VARCHAR(500),
    created_at DATETIME NOT NULL,
    CONSTRAINT pk_goods_receipts PRIMARY KEY (id),
    CONSTRAINT fk_goods_receipts_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_goods_receipts_grn_number UNIQUE (grn_number),
    CONSTRAINT fk_goods_receipts_purchase_order_id_purchase_orders FOREIGN KEY(purchase_order_id) REFERENCES purchase_orders (id),
    CONSTRAINT fk_goods_receipts_received_by_user_id_users FOREIGN KEY(received_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "purchase_order_lines",
        """CREATE TABLE purchase_order_lines (
    id INTEGER NOT NULL,
    purchase_order_id INTEGER NOT NULL,
    line_number INTEGER NOT NULL,
    description VARCHAR(200) NOT NULL,
    account_id INTEGER NOT NULL,
    project_id INTEGER,
    quantity_centi INTEGER NOT NULL,
    unit VARCHAR(10) NOT NULL,
    unit_price_minor INTEGER NOT NULL,
    amount_minor INTEGER NOT NULL,
    CONSTRAINT pk_purchase_order_lines PRIMARY KEY (id),
    CONSTRAINT uq_purchase_order_lines_purchase_order_id_line_number UNIQUE (purchase_order_id, line_number),
    CONSTRAINT ck_purchase_order_lines_quantity_positive CHECK (quantity_centi > 0),
    CONSTRAINT ck_purchase_order_lines_unit_price_positive CHECK (unit_price_minor > 0),
    CONSTRAINT ck_purchase_order_lines_unit_values CHECK (unit IN ('tonne', 'm3', 'each', 'hour', 'day', 'lot')),
    CONSTRAINT ck_purchase_order_lines_amount_matches CHECK (amount_minor = (quantity_centi * unit_price_minor + 50) / 100),
    CONSTRAINT fk_purchase_order_lines_purchase_order_id_purchase_orders FOREIGN KEY(purchase_order_id) REFERENCES purchase_orders (id),
    CONSTRAINT fk_purchase_order_lines_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_purchase_order_lines_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id)
)""",
    ),
    (
        "supplier_payments",
        """CREATE TABLE supplier_payments (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    payment_batch_id INTEGER NOT NULL,
    payment_number VARCHAR(30) NOT NULL,
    supplier_id INTEGER,
    contractor_id INTEGER,
    counterparty_code VARCHAR(30) NOT NULL,
    currency_code CHAR(3) NOT NULL,
    amount_minor INTEGER NOT NULL,
    payment_rate VARCHAR(20) NOT NULL,
    functional_paid_minor INTEGER NOT NULL,
    carrying_amount_minor INTEGER NOT NULL,
    realised_fx_minor INTEGER DEFAULT '0' NOT NULL,
    journal_id INTEGER,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_supplier_payments PRIMARY KEY (id),
    CONSTRAINT uq_supplier_payments_payment_batch_id_counterparty_code UNIQUE (payment_batch_id, counterparty_code),
    CONSTRAINT ck_supplier_payments_exactly_one_party CHECK ((supplier_id IS NULL) <> (contractor_id IS NULL)),
    CONSTRAINT ck_supplier_payments_payment_rate_format CHECK (payment_rate GLOB '[0-9]*' AND payment_rate NOT GLOB '*[^0-9.]*' AND payment_rate NOT GLOB '*.*.*' AND payment_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(payment_rate AS REAL) > 0),
    CONSTRAINT ck_supplier_payments_amount_positive CHECK (amount_minor > 0),
    CONSTRAINT ck_supplier_payments_functional_paid_positive CHECK (functional_paid_minor > 0),
    CONSTRAINT ck_supplier_payments_carrying_non_negative CHECK (carrying_amount_minor >= 0),
    CONSTRAINT fk_supplier_payments_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_supplier_payments_payment_batch_id_payment_batches FOREIGN KEY(payment_batch_id) REFERENCES payment_batches (id),
    CONSTRAINT uq_supplier_payments_payment_number UNIQUE (payment_number),
    CONSTRAINT fk_supplier_payments_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id),
    CONSTRAINT fk_supplier_payments_contractor_id_contractors FOREIGN KEY(contractor_id) REFERENCES contractors (id),
    CONSTRAINT fk_supplier_payments_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT uq_supplier_payments_journal_id UNIQUE (journal_id),
    CONSTRAINT fk_supplier_payments_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id)
)""",
    ),
    (
        "timesheets",
        """CREATE TABLE timesheets (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    timesheet_number VARCHAR(30) NOT NULL,
    assignment_id INTEGER NOT NULL,
    period_start DATE NOT NULL,
    period_end DATE NOT NULL,
    submitted_date DATE NOT NULL,
    hours_submitted_centi INTEGER NOT NULL,
    hours_approved_centi INTEGER,
    hours_disputed_centi INTEGER,
    dispute_reason VARCHAR(500),
    status VARCHAR(20) DEFAULT 'submitted' NOT NULL,
    recorded_by_user_id INTEGER NOT NULL,
    recorded_at DATETIME NOT NULL,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_timesheets PRIMARY KEY (id),
    CONSTRAINT ck_timesheets_period_order CHECK (period_end >= period_start),
    CONSTRAINT ck_timesheets_hours_submitted_positive CHECK (hours_submitted_centi > 0),
    CONSTRAINT ck_timesheets_status_values CHECK (status IN ('submitted', 'approved', 'partially_approved', 'rejected')),
    CONSTRAINT ck_timesheets_approver_not_recorder CHECK (approved_by_user_id <> recorded_by_user_id),
    CONSTRAINT ck_timesheets_hours_approved_range CHECK (hours_approved_centi IS NULL OR hours_approved_centi >= 0),
    CONSTRAINT ck_timesheets_hours_disputed_range CHECK (hours_disputed_centi IS NULL OR hours_disputed_centi >= 0),
    CONSTRAINT ck_timesheets_decided_hours_add_up CHECK (status = 'submitted' OR (hours_approved_centi IS NOT NULL AND hours_disputed_centi IS NOT NULL AND hours_approved_centi + hours_disputed_centi = hours_submitted_centi AND approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_timesheets_approved_has_no_dispute CHECK (status <> 'approved' OR hours_disputed_centi = 0),
    CONSTRAINT ck_timesheets_partial_has_both CHECK (status <> 'partially_approved' OR (hours_approved_centi > 0 AND hours_disputed_centi > 0)),
    CONSTRAINT ck_timesheets_rejected_has_no_approved_hours CHECK (status <> 'rejected' OR (hours_approved_centi = 0 AND hours_disputed_centi > 0)),
    CONSTRAINT ck_timesheets_dispute_reason_required CHECK (hours_disputed_centi IS NULL OR hours_disputed_centi = 0 OR (dispute_reason IS NOT NULL AND length(trim(dispute_reason)) BETWEEN 5 AND 500)),
    CONSTRAINT fk_timesheets_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT uq_timesheets_timesheet_number UNIQUE (timesheet_number),
    CONSTRAINT fk_timesheets_assignment_id_contractor_assignments FOREIGN KEY(assignment_id) REFERENCES contractor_assignments (id),
    CONSTRAINT fk_timesheets_recorded_by_user_id_users FOREIGN KEY(recorded_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_timesheets_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id)
)""",
    ),
    (
        "customer_invoice_lines",
        """CREATE TABLE customer_invoice_lines (
    id INTEGER NOT NULL,
    customer_invoice_id INTEGER NOT NULL,
    line_number INTEGER NOT NULL,
    description VARCHAR(200) NOT NULL,
    account_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    quantity_centi INTEGER,
    unit_price_minor INTEGER,
    amount_minor INTEGER NOT NULL,
    functional_amount_minor INTEGER NOT NULL,
    CONSTRAINT pk_customer_invoice_lines PRIMARY KEY (id),
    CONSTRAINT uq_customer_invoice_lines_customer_invoice_id_line_number UNIQUE (customer_invoice_id, line_number),
    CONSTRAINT ck_customer_invoice_lines_amount_positive CHECK (amount_minor > 0),
    CONSTRAINT ck_customer_invoice_lines_functional_amount_non_negative CHECK (functional_amount_minor >= 0),
    CONSTRAINT ck_customer_invoice_lines_quantity_with_price CHECK ((quantity_centi IS NULL) = (unit_price_minor IS NULL)),
    CONSTRAINT ck_customer_invoice_lines_quantity_positive CHECK (quantity_centi IS NULL OR quantity_centi > 0),
    CONSTRAINT ck_customer_invoice_lines_unit_price_positive CHECK (unit_price_minor IS NULL OR unit_price_minor > 0),
    CONSTRAINT ck_customer_invoice_lines_amount_matches CHECK (quantity_centi IS NULL OR amount_minor = (quantity_centi * unit_price_minor + 50) / 100),
    CONSTRAINT fk_customer_invoice_lines_customer_invoice_id_customer_invoices FOREIGN KEY(customer_invoice_id) REFERENCES customer_invoices (id),
    CONSTRAINT fk_customer_invoice_lines_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_customer_invoice_lines_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id)
)""",
    ),
    (
        "goods_receipt_lines",
        """CREATE TABLE goods_receipt_lines (
    id INTEGER NOT NULL,
    goods_receipt_id INTEGER NOT NULL,
    purchase_order_line_id INTEGER NOT NULL,
    quantity_received_centi INTEGER NOT NULL,
    CONSTRAINT pk_goods_receipt_lines PRIMARY KEY (id),
    CONSTRAINT uq_goods_receipt_lines_goods_receipt_id_purchase_order_line_id UNIQUE (goods_receipt_id, purchase_order_line_id),
    CONSTRAINT ck_goods_receipt_lines_quantity_positive CHECK (quantity_received_centi > 0),
    CONSTRAINT fk_goods_receipt_lines_goods_receipt_id_goods_receipts FOREIGN KEY(goods_receipt_id) REFERENCES goods_receipts (id),
    CONSTRAINT fk_goods_receipt_lines_purchase_order_line_id_purchase_order_lines FOREIGN KEY(purchase_order_line_id) REFERENCES purchase_order_lines (id)
)""",
    ),
    (
        "receipt_allocations",
        """CREATE TABLE receipt_allocations (
    id INTEGER NOT NULL,
    customer_receipt_id INTEGER NOT NULL,
    customer_invoice_id INTEGER NOT NULL,
    amount_minor INTEGER NOT NULL,
    carrying_minor INTEGER NOT NULL,
    CONSTRAINT pk_receipt_allocations PRIMARY KEY (id),
    CONSTRAINT uq_receipt_allocations_customer_receipt_id_customer_invoice_id UNIQUE (customer_receipt_id, customer_invoice_id),
    CONSTRAINT ck_receipt_allocations_amount_positive CHECK (amount_minor > 0),
    CONSTRAINT ck_receipt_allocations_carrying_non_negative CHECK (carrying_minor >= 0),
    CONSTRAINT fk_receipt_allocations_customer_receipt_id_customer_receipts FOREIGN KEY(customer_receipt_id) REFERENCES customer_receipts (id),
    CONSTRAINT fk_receipt_allocations_customer_invoice_id_customer_invoices FOREIGN KEY(customer_invoice_id) REFERENCES customer_invoices (id)
)""",
    ),
    (
        "supplier_invoices",
        """CREATE TABLE supplier_invoices (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    invoice_type VARCHAR(12) DEFAULT 'standard' NOT NULL,
    supplier_id INTEGER,
    contractor_id INTEGER,
    counterparty_code VARCHAR(30) NOT NULL,
    supplier_invoice_number VARCHAR(40) NOT NULL,
    normalised_number VARCHAR(40) NOT NULL,
    invoice_date DATE NOT NULL,
    due_date DATE NOT NULL,
    currency_code CHAR(3) NOT NULL,
    exchange_rate VARCHAR(20) NOT NULL,
    total_minor INTEGER NOT NULL,
    functional_total_minor INTEGER NOT NULL,
    description VARCHAR(500),
    purchase_order_id INTEGER,
    timesheet_id INTEGER,
    match_status VARCHAR(15) DEFAULT 'not_required' NOT NULL,
    match_detail_json TEXT,
    possible_duplicate_of_id INTEGER,
    status VARCHAR(20) DEFAULT 'draft' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    submitted_at DATETIME,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    cancelled_at DATETIME,
    journal_id INTEGER,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_supplier_invoices PRIMARY KEY (id),
    CONSTRAINT uq_supplier_invoices_company_id_counterparty_code_normalised_number UNIQUE (company_id, counterparty_code, normalised_number),
    CONSTRAINT ck_supplier_invoices_invoice_type_values CHECK (invoice_type IN ('standard', 'self_billed')),
    CONSTRAINT ck_supplier_invoices_exactly_one_party CHECK ((supplier_id IS NULL) <> (contractor_id IS NULL)),
    CONSTRAINT ck_supplier_invoices_self_bill_needs_contractor_timesheet CHECK (invoice_type <> 'self_billed' OR (contractor_id IS NOT NULL AND timesheet_id IS NOT NULL)),
    CONSTRAINT ck_supplier_invoices_standard_has_no_timesheet CHECK (invoice_type <> 'standard' OR timesheet_id IS NULL),
    CONSTRAINT ck_supplier_invoices_status_values CHECK (status IN ('draft', 'pending_approval', 'approved', 'rejected', 'cancelled')),
    CONSTRAINT ck_supplier_invoices_match_status_values CHECK (match_status IN ('matched', 'variance', 'not_required')),
    CONSTRAINT ck_supplier_invoices_exchange_rate_format CHECK (exchange_rate GLOB '[0-9]*' AND exchange_rate NOT GLOB '*[^0-9.]*' AND exchange_rate NOT GLOB '*.*.*' AND exchange_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(exchange_rate AS REAL) > 0),
    CONSTRAINT ck_supplier_invoices_total_positive CHECK (total_minor > 0),
    CONSTRAINT ck_supplier_invoices_functional_total_non_negative CHECK (functional_total_minor >= 0),
    CONSTRAINT ck_supplier_invoices_due_after_invoice CHECK (due_date >= invoice_date),
    CONSTRAINT ck_supplier_invoices_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_supplier_invoices_approved_has_approver_and_journal CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)),
    CONSTRAINT ck_supplier_invoices_rejected_has_reason CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL),
    CONSTRAINT fk_supplier_invoices_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_supplier_invoices_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id),
    CONSTRAINT fk_supplier_invoices_contractor_id_contractors FOREIGN KEY(contractor_id) REFERENCES contractors (id),
    CONSTRAINT fk_supplier_invoices_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_supplier_invoices_purchase_order_id_purchase_orders FOREIGN KEY(purchase_order_id) REFERENCES purchase_orders (id),
    CONSTRAINT uq_supplier_invoices_timesheet_id UNIQUE (timesheet_id),
    CONSTRAINT fk_supplier_invoices_timesheet_id_timesheets FOREIGN KEY(timesheet_id) REFERENCES timesheets (id),
    CONSTRAINT fk_supplier_invoices_possible_duplicate_of_id_supplier_invoices FOREIGN KEY(possible_duplicate_of_id) REFERENCES supplier_invoices (id),
    CONSTRAINT fk_supplier_invoices_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_supplier_invoices_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_supplier_invoices_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id),
    CONSTRAINT uq_supplier_invoices_journal_id UNIQUE (journal_id),
    CONSTRAINT fk_supplier_invoices_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id)
)""",
    ),
    (
        "timesheet_lines",
        """CREATE TABLE timesheet_lines (
    id INTEGER NOT NULL,
    timesheet_id INTEGER NOT NULL,
    week_start DATE NOT NULL,
    hours_centi INTEGER NOT NULL,
    hours_approved_centi INTEGER,
    CONSTRAINT pk_timesheet_lines PRIMARY KEY (id),
    CONSTRAINT uq_timesheet_lines_timesheet_id_week_start UNIQUE (timesheet_id, week_start),
    CONSTRAINT ck_timesheet_lines_hours_positive CHECK (hours_centi > 0),
    CONSTRAINT ck_timesheet_lines_hours_approved_range CHECK (hours_approved_centi IS NULL OR (hours_approved_centi >= 0 AND hours_approved_centi <= hours_centi)),
    CONSTRAINT fk_timesheet_lines_timesheet_id_timesheets FOREIGN KEY(timesheet_id) REFERENCES timesheets (id)
)""",
    ),
    (
        "supplier_credit_notes",
        """CREATE TABLE supplier_credit_notes (
    id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    credit_note_number VARCHAR(40) NOT NULL,
    normalised_number VARCHAR(40) NOT NULL,
    supplier_id INTEGER,
    contractor_id INTEGER,
    counterparty_code VARCHAR(30) NOT NULL,
    supplier_invoice_id INTEGER NOT NULL,
    credit_note_date DATE NOT NULL,
    currency_code CHAR(3) NOT NULL,
    exchange_rate VARCHAR(20) NOT NULL,
    amount_minor INTEGER NOT NULL,
    functional_amount_minor INTEGER NOT NULL,
    account_id INTEGER NOT NULL,
    project_id INTEGER,
    reason VARCHAR(500) NOT NULL,
    status VARCHAR(20) DEFAULT 'draft' NOT NULL,
    prepared_by_user_id INTEGER NOT NULL,
    prepared_at DATETIME NOT NULL,
    submitted_at DATETIME,
    approved_by_user_id INTEGER,
    approved_at DATETIME,
    rejected_by_user_id INTEGER,
    rejected_at DATETIME,
    rejection_reason VARCHAR(500),
    cancelled_at DATETIME,
    journal_id INTEGER,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    CONSTRAINT pk_supplier_credit_notes PRIMARY KEY (id),
    CONSTRAINT uq_supplier_credit_notes_company_id_counterparty_code_normalised_number UNIQUE (company_id, counterparty_code, normalised_number),
    CONSTRAINT ck_supplier_credit_notes_exactly_one_party CHECK ((supplier_id IS NULL) <> (contractor_id IS NULL)),
    CONSTRAINT ck_supplier_credit_notes_status_values CHECK (status IN ('draft', 'pending_approval', 'approved', 'rejected', 'cancelled')),
    CONSTRAINT ck_supplier_credit_notes_exchange_rate_format CHECK (exchange_rate GLOB '[0-9]*' AND exchange_rate NOT GLOB '*[^0-9.]*' AND exchange_rate NOT GLOB '*.*.*' AND exchange_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(exchange_rate AS REAL) > 0),
    CONSTRAINT ck_supplier_credit_notes_amount_positive CHECK (amount_minor > 0),
    CONSTRAINT ck_supplier_credit_notes_functional_amount_non_negative CHECK (functional_amount_minor >= 0),
    CONSTRAINT ck_supplier_credit_notes_approver_not_preparer CHECK (approved_by_user_id <> prepared_by_user_id),
    CONSTRAINT ck_supplier_credit_notes_approved_has_approver_and_journal CHECK (status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)),
    CONSTRAINT ck_supplier_credit_notes_rejected_has_reason CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL),
    CONSTRAINT fk_supplier_credit_notes_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id),
    CONSTRAINT fk_supplier_credit_notes_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id),
    CONSTRAINT fk_supplier_credit_notes_contractor_id_contractors FOREIGN KEY(contractor_id) REFERENCES contractors (id),
    CONSTRAINT fk_supplier_credit_notes_supplier_invoice_id_supplier_invoices FOREIGN KEY(supplier_invoice_id) REFERENCES supplier_invoices (id),
    CONSTRAINT fk_supplier_credit_notes_currency_code_currencies FOREIGN KEY(currency_code) REFERENCES currencies (code),
    CONSTRAINT fk_supplier_credit_notes_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_supplier_credit_notes_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_supplier_credit_notes_prepared_by_user_id_users FOREIGN KEY(prepared_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_supplier_credit_notes_approved_by_user_id_users FOREIGN KEY(approved_by_user_id) REFERENCES users (id),
    CONSTRAINT fk_supplier_credit_notes_rejected_by_user_id_users FOREIGN KEY(rejected_by_user_id) REFERENCES users (id),
    CONSTRAINT uq_supplier_credit_notes_journal_id UNIQUE (journal_id),
    CONSTRAINT fk_supplier_credit_notes_journal_id_journal_headers FOREIGN KEY(journal_id) REFERENCES journal_headers (id)
)""",
    ),
    (
        "supplier_invoice_lines",
        """CREATE TABLE supplier_invoice_lines (
    id INTEGER NOT NULL,
    supplier_invoice_id INTEGER NOT NULL,
    line_number INTEGER NOT NULL,
    description VARCHAR(200) NOT NULL,
    account_id INTEGER NOT NULL,
    project_id INTEGER,
    purchase_order_line_id INTEGER,
    quantity_centi INTEGER,
    unit_price_minor INTEGER,
    amount_minor INTEGER NOT NULL,
    functional_amount_minor INTEGER NOT NULL,
    CONSTRAINT pk_supplier_invoice_lines PRIMARY KEY (id),
    CONSTRAINT uq_supplier_invoice_lines_supplier_invoice_id_line_number UNIQUE (supplier_invoice_id, line_number),
    CONSTRAINT ck_supplier_invoice_lines_amount_positive CHECK (amount_minor > 0),
    CONSTRAINT ck_supplier_invoice_lines_functional_amount_non_negative CHECK (functional_amount_minor >= 0),
    CONSTRAINT ck_supplier_invoice_lines_quantity_with_price CHECK ((quantity_centi IS NULL) = (unit_price_minor IS NULL)),
    CONSTRAINT ck_supplier_invoice_lines_quantity_positive CHECK (quantity_centi IS NULL OR quantity_centi > 0),
    CONSTRAINT ck_supplier_invoice_lines_unit_price_positive CHECK (unit_price_minor IS NULL OR unit_price_minor > 0),
    CONSTRAINT ck_supplier_invoice_lines_amount_matches CHECK (quantity_centi IS NULL OR amount_minor = (quantity_centi * unit_price_minor + 50) / 100),
    CONSTRAINT fk_supplier_invoice_lines_supplier_invoice_id_supplier_invoices FOREIGN KEY(supplier_invoice_id) REFERENCES supplier_invoices (id),
    CONSTRAINT fk_supplier_invoice_lines_account_id_chart_of_accounts FOREIGN KEY(account_id) REFERENCES chart_of_accounts (id),
    CONSTRAINT fk_supplier_invoice_lines_project_id_projects FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT fk_supplier_invoice_lines_purchase_order_line_id_purchase_order_lines FOREIGN KEY(purchase_order_line_id) REFERENCES purchase_order_lines (id)
)""",
    ),
    (
        "payment_batch_lines",
        """CREATE TABLE payment_batch_lines (
    id INTEGER NOT NULL,
    supplier_payment_id INTEGER NOT NULL,
    supplier_invoice_id INTEGER,
    supplier_credit_note_id INTEGER,
    amount_minor INTEGER NOT NULL,
    carrying_minor INTEGER NOT NULL,
    CONSTRAINT pk_payment_batch_lines PRIMARY KEY (id),
    CONSTRAINT ck_payment_batch_lines_exactly_one_document CHECK ((supplier_invoice_id IS NULL) <> (supplier_credit_note_id IS NULL)),
    CONSTRAINT ck_payment_batch_lines_amount_positive CHECK (amount_minor > 0),
    CONSTRAINT ck_payment_batch_lines_carrying_non_negative CHECK (carrying_minor >= 0),
    CONSTRAINT fk_payment_batch_lines_supplier_payment_id_supplier_payments FOREIGN KEY(supplier_payment_id) REFERENCES supplier_payments (id),
    CONSTRAINT fk_payment_batch_lines_supplier_invoice_id_supplier_invoices FOREIGN KEY(supplier_invoice_id) REFERENCES supplier_invoices (id),
    CONSTRAINT fk_payment_batch_lines_supplier_credit_note_id_supplier_credit_notes FOREIGN KEY(supplier_credit_note_id) REFERENCES supplier_credit_notes (id)
)""",
    ),
)

_INDEXES = (
    "CREATE INDEX ix_exchange_rates_rate_date ON exchange_rates (rate_date)",
    "CREATE INDEX ix_contractors_company_id_is_active ON contractors (company_id, is_active)",
    "CREATE INDEX ix_customers_company_id_is_active ON customers (company_id, is_active)",
    "CREATE INDEX ix_suppliers_company_id_is_active ON suppliers (company_id, is_active)",
    "CREATE INDEX ix_contractor_assignments_company_id_status ON contractor_assignments (company_id, status)",
    "CREATE INDEX ix_contractor_assignments_contractor_id ON contractor_assignments (contractor_id)",
    "CREATE INDEX ix_contractor_assignments_project_id ON contractor_assignments (project_id)",
    "CREATE INDEX ix_payment_batches_company_id_payment_date ON payment_batches (company_id, payment_date)",
    "CREATE INDEX ix_payment_batches_company_id_status ON payment_batches (company_id, status)",
    "CREATE INDEX ix_purchase_orders_company_id_order_date ON purchase_orders (company_id, order_date)",
    "CREATE INDEX ix_purchase_orders_company_id_status ON purchase_orders (company_id, status)",
    "CREATE INDEX ix_purchase_orders_supplier_id ON purchase_orders (supplier_id)",
    "CREATE INDEX ix_customer_invoices_company_id_due_date ON customer_invoices (company_id, due_date)",
    "CREATE INDEX ix_customer_invoices_company_id_invoice_date ON customer_invoices (company_id, invoice_date)",
    "CREATE INDEX ix_customer_invoices_company_id_status ON customer_invoices (company_id, status)",
    "CREATE INDEX ix_customer_invoices_customer_id ON customer_invoices (customer_id)",
    "CREATE INDEX ix_customer_invoices_project_id ON customer_invoices (project_id)",
    "CREATE INDEX ix_customer_receipts_company_id_receipt_date ON customer_receipts (company_id, receipt_date)",
    "CREATE INDEX ix_customer_receipts_company_id_status ON customer_receipts (company_id, status)",
    "CREATE INDEX ix_customer_receipts_customer_id ON customer_receipts (customer_id)",
    "CREATE INDEX ix_goods_receipts_company_id_received_date ON goods_receipts (company_id, received_date)",
    "CREATE INDEX ix_goods_receipts_purchase_order_id ON goods_receipts (purchase_order_id)",
    "CREATE INDEX ix_purchase_order_lines_project_id ON purchase_order_lines (project_id)",
    "CREATE INDEX ix_supplier_payments_company_id ON supplier_payments (company_id)",
    "CREATE INDEX ix_supplier_payments_contractor_id ON supplier_payments (contractor_id)",
    "CREATE INDEX ix_supplier_payments_supplier_id ON supplier_payments (supplier_id)",
    "CREATE INDEX ix_timesheets_assignment_id ON timesheets (assignment_id)",
    "CREATE INDEX ix_timesheets_company_id_status ON timesheets (company_id, status)",
    "CREATE INDEX ix_timesheets_company_id_submitted_date ON timesheets (company_id, submitted_date)",
    "CREATE INDEX ix_customer_invoice_lines_project_id ON customer_invoice_lines (project_id)",
    "CREATE INDEX ix_goods_receipt_lines_purchase_order_line_id ON goods_receipt_lines (purchase_order_line_id)",
    "CREATE INDEX ix_receipt_allocations_customer_invoice_id ON receipt_allocations (customer_invoice_id)",
    "CREATE INDEX ix_supplier_invoices_company_id_due_date ON supplier_invoices (company_id, due_date)",
    "CREATE INDEX ix_supplier_invoices_company_id_invoice_date ON supplier_invoices (company_id, invoice_date)",
    "CREATE INDEX ix_supplier_invoices_company_id_status ON supplier_invoices (company_id, status)",
    "CREATE INDEX ix_supplier_invoices_contractor_id ON supplier_invoices (contractor_id)",
    "CREATE INDEX ix_supplier_invoices_counterparty_code_total_minor_invoice_date ON supplier_invoices (counterparty_code, total_minor, invoice_date)",
    "CREATE INDEX ix_supplier_invoices_purchase_order_id ON supplier_invoices (purchase_order_id)",
    "CREATE INDEX ix_supplier_invoices_supplier_id ON supplier_invoices (supplier_id)",
    "CREATE INDEX ix_supplier_credit_notes_company_id_credit_note_date ON supplier_credit_notes (company_id, credit_note_date)",
    "CREATE INDEX ix_supplier_credit_notes_company_id_status ON supplier_credit_notes (company_id, status)",
    "CREATE INDEX ix_supplier_credit_notes_contractor_id ON supplier_credit_notes (contractor_id)",
    "CREATE INDEX ix_supplier_credit_notes_supplier_id ON supplier_credit_notes (supplier_id)",
    "CREATE INDEX ix_supplier_credit_notes_supplier_invoice_id ON supplier_credit_notes (supplier_invoice_id)",
    "CREATE INDEX ix_supplier_invoice_lines_project_id ON supplier_invoice_lines (project_id)",
    "CREATE INDEX ix_supplier_invoice_lines_purchase_order_line_id ON supplier_invoice_lines (purchase_order_line_id)",
    "CREATE INDEX ix_payment_batch_lines_supplier_credit_note_id ON payment_batch_lines (supplier_credit_note_id)",
    "CREATE INDEX ix_payment_batch_lines_supplier_invoice_id ON payment_batch_lines (supplier_invoice_id)",
    "CREATE INDEX ix_payment_batch_lines_supplier_payment_id ON payment_batch_lines (supplier_payment_id)",
)


_SUBLEDGER_TABLE_NAMES = tuple(name for name, _ in _TABLES)


def _abort(message: str) -> str:
    return f"BEGIN SELECT RAISE(ABORT, '{message}'); END"


def _make(name: str, event: str, table: str, when: str, message: str) -> tuple[str, str]:
    return name, f"CREATE TRIGGER {name} BEFORE {event} ON {table}\nWHEN {when}\n{_abort(message)}"


def _columns(table: str) -> list[str]:
    rows = op.get_bind().execute(sa.text(f"SELECT name FROM pragma_table_info('{table}')"))
    return [row[0] for row in rows]


def _changed(columns: list[str], *, ignore: tuple[str, ...] = ("updated_at",)) -> str:
    return " OR ".join(f"NEW.{c} IS NOT OLD.{c}" for c in columns if c not in ignore)


# table -> (parent table, foreign key column) for lines that follow their parent's draft state
_DRAFT_ONLY_LINES = {
    "purchase_order_lines": ("purchase_orders", "purchase_order_id"),
    "supplier_invoice_lines": ("supplier_invoices", "supplier_invoice_id"),
    "customer_invoice_lines": ("customer_invoices", "customer_invoice_id"),
    "receipt_allocations": ("customer_receipts", "customer_receipt_id"),
    "supplier_payments": ("payment_batches", "payment_batch_id"),
}
_BATCH_STATUS_OF_PAYMENT_LINE = (
    "(SELECT b.status FROM supplier_payments p JOIN payment_batches b ON b.id = p.payment_batch_id "
    "WHERE p.id = {row}.supplier_payment_id)"
)
_PAYMENT_FIXED_COLUMNS = (
    "company_id",
    "payment_batch_id",
    "payment_number",
    "supplier_id",
    "contractor_id",
    "counterparty_code",
    "currency_code",
    "amount_minor",
    "payment_rate",
    "functional_paid_minor",
    "carrying_amount_minor",
    "realised_fx_minor",
)


def _draft_only_triggers() -> list[tuple[str, str]]:
    triggers = []
    parents = {
        table: f"(SELECT status FROM {parent} WHERE id = {{row}}.{fk})"
        for table, (parent, fk) in _DRAFT_ONLY_LINES.items()
    }
    parents["payment_batch_lines"] = _BATCH_STATUS_OF_PAYMENT_LINE
    nouns = {
        "purchase_order_lines": "purchase order lines",
        "supplier_invoice_lines": "supplier invoice lines",
        "customer_invoice_lines": "customer invoice lines",
        "receipt_allocations": "receipt allocations",
        "supplier_payments": "supplier payments",
        "payment_batch_lines": "payment batch lines",
    }
    for table, template in parents.items():
        old, new = template.format(row="OLD"), template.format(row="NEW")
        noun = nouns[table]
        triggers.append(
            _make(
                f"trg_{table}_draft_only_insert",
                "INSERT",
                table,
                f"{new} <> 'draft'",
                f"{noun} can only be added while the parent document is a draft",
            )
        )
        if table == "supplier_payments":
            # Release may set journal_id (once) on the payments of an approved batch; nothing else.
            unchanged = " AND ".join(f"NEW.{c} IS OLD.{c}" for c in _PAYMENT_FIXED_COLUMNS)
            when = (
                f"({old} <> 'draft' OR {new} <> 'draft') AND NOT ({old} = 'approved' "
                f"AND {new} = 'approved' AND OLD.journal_id IS NULL AND NEW.journal_id IS NOT NULL "
                f"AND {unchanged})"
            )
        else:
            when = f"{old} <> 'draft' OR {new} <> 'draft'"
        triggers.append(
            _make(
                f"trg_{table}_draft_only_update",
                "UPDATE",
                table,
                when,
                f"{noun} can only be changed while the parent document is a draft",
            )
        )
        triggers.append(
            _make(
                f"trg_{table}_draft_only_delete",
                "DELETE",
                table,
                f"{old} <> 'draft'",
                f"{noun} can only be deleted while the parent document is a draft",
            )
        )
    return triggers


# header table -> (document noun, number column) for the draft-only insert / delete rules
_DRAFT_HEADERS = {
    "purchase_orders": "purchase order",
    "supplier_invoices": "supplier invoice",
    "supplier_credit_notes": "supplier credit note",
    "customer_invoices": "customer invoice",
    "customer_receipts": "customer receipt",
    "payment_batches": "payment batch",
}


def _header_triggers() -> list[tuple[str, str]]:
    triggers = []
    for table, noun in _DRAFT_HEADERS.items():
        triggers.append(
            _make(
                f"trg_{table}_insert_draft_only",
                "INSERT",
                table,
                "NEW.status <> 'draft'",
                f"a {noun} can only be inserted as a draft",
            )
        )
        triggers.append(
            _make(
                f"trg_{table}_draft_only_delete",
                "DELETE",
                table,
                "OLD.status <> 'draft'",
                f"only a draft {noun} can be deleted",
            )
        )
    # Frozen once approved (released for batches): every column but updated_at, status included.
    for table, noun in (
        ("supplier_invoices", "supplier invoice"),
        ("supplier_credit_notes", "supplier credit note"),
        ("customer_invoices", "customer invoice"),
        ("customer_receipts", "customer receipt"),
    ):
        triggers.append(
            _make(
                f"trg_{table}_approved_frozen",
                "UPDATE",
                table,
                f"OLD.status = 'approved' AND ({_changed(_columns(table))})",
                f"an approved {noun} cannot be changed",
            )
        )
    triggers.append(
        _make(
            "trg_payment_batches_released_frozen",
            "UPDATE",
            "payment_batches",
            f"OLD.status = 'released' AND ({_changed(_columns('payment_batches'))})",
            "a released payment batch cannot be changed",
        )
    )
    # Purchase orders: approved/closed fix their content; status may only close or cancel.
    po_workflow = (
        "status",
        "closed_at",
        "cancelled_at",
        "updated_at",
    )
    triggers.append(
        _make(
            "trg_purchase_orders_approved_frozen",
            "UPDATE",
            "purchase_orders",
            "OLD.status IN ('approved', 'closed') AND "
            f"({_changed(_columns('purchase_orders'), ignore=po_workflow)})",
            "an approved purchase order cannot be changed",
        )
    )
    triggers.append(
        _make(
            "trg_purchase_orders_status_after_approval",
            "UPDATE",
            "purchase_orders",
            "(OLD.status = 'approved' AND NEW.status NOT IN ('approved', 'closed', 'cancelled')) "
            "OR (OLD.status = 'closed' AND NEW.status <> 'closed')",
            "an approved purchase order can only be closed or cancelled",
        )
    )
    # Timesheets: inserted as submitted; a decided timesheet is frozen and cannot be deleted.
    triggers.append(
        _make(
            "trg_timesheets_insert_submitted_only",
            "INSERT",
            "timesheets",
            "NEW.status <> 'submitted'",
            "a timesheet is recorded as submitted",
        )
    )
    triggers.append(
        _make(
            "trg_timesheets_delete_submitted_only",
            "DELETE",
            "timesheets",
            "OLD.status <> 'submitted'",
            "a decided timesheet cannot be deleted",
        )
    )
    triggers.append(
        _make(
            "trg_timesheets_decided_frozen",
            "UPDATE",
            "timesheets",
            f"OLD.status <> 'submitted' AND ({_changed(_columns('timesheets'))})",
            "a decided timesheet cannot be changed",
        )
    )
    triggers.append(
        _make(
            "trg_timesheets_decision_matches_lines",
            "UPDATE",
            "timesheets",
            "OLD.status = 'submitted' AND NEW.status <> 'submitted' AND ("
            "(SELECT COALESCE(SUM(hours_centi), 0) FROM timesheet_lines WHERE timesheet_id = NEW.id) "
            "<> NEW.hours_submitted_centi "
            "OR EXISTS (SELECT 1 FROM timesheet_lines WHERE timesheet_id = NEW.id "
            "AND hours_approved_centi IS NULL) "
            "OR (SELECT COALESCE(SUM(hours_approved_centi), 0) FROM timesheet_lines "
            "WHERE timesheet_id = NEW.id) <> NEW.hours_approved_centi)",
            "timesheet hours must equal the sum of its lines when the timesheet is decided",
        )
    )
    return triggers


def _total_triggers() -> list[tuple[str, str]]:
    """On submission the header total must equal its lines (and be positive)."""
    specs = (
        (
            "purchase_orders",
            "purchase_order_lines",
            "purchase_order_id",
            "amount_minor",
            "total_minor",
        ),
        (
            "supplier_invoices",
            "supplier_invoice_lines",
            "supplier_invoice_id",
            "amount_minor",
            "total_minor",
        ),
        (
            "customer_invoices",
            "customer_invoice_lines",
            "customer_invoice_id",
            "amount_minor",
            "gross_minor",
        ),
        (
            "customer_receipts",
            "receipt_allocations",
            "customer_receipt_id",
            "amount_minor",
            "amount_minor",
        ),
        (
            "payment_batches",
            "supplier_payments",
            "payment_batch_id",
            "functional_paid_minor",
            "total_functional_minor",
        ),
    )
    triggers = []
    for header, lines, fk, line_column, header_column in specs:
        sums = f"(SELECT COALESCE(SUM({line_column}), 0) FROM {lines} WHERE {fk} = NEW.id)"
        triggers.append(
            _make(
                f"trg_{header}_total_matches_lines",
                "UPDATE",
                header,
                f"OLD.status = 'draft' AND NEW.status IN ('pending_approval', 'approved') "
                f"AND ({sums} <> NEW.{header_column} OR NEW.{header_column} = 0)",
                f"the {header_column.replace('_', ' ')} must equal the sum of the lines and be "
                "greater than zero when a document is submitted",
            )
        )
    triggers.append(
        _make(
            "trg_payment_batches_count_matches_payments",
            "UPDATE",
            "payment_batches",
            "OLD.status = 'draft' AND NEW.status IN ('pending_approval', 'approved') AND "
            "(SELECT COUNT(*) FROM supplier_payments WHERE payment_batch_id = NEW.id) "
            "<> NEW.payment_count",
            "the payment count must equal the number of payments when a batch is submitted",
        )
    )
    return triggers


def _party_triggers() -> list[tuple[str, str]]:
    """A document's party must belong to the document company (codes match for invoices etc.)."""
    triggers = []
    for table in ("supplier_invoices", "supplier_credit_notes", "supplier_payments"):
        when = (
            "NOT ((NEW.supplier_id IS NOT NULL AND EXISTS (SELECT 1 FROM suppliers s "
            "WHERE s.id = NEW.supplier_id AND s.code = NEW.counterparty_code "
            "AND s.company_id = NEW.company_id)) "
            "OR (NEW.contractor_id IS NOT NULL AND EXISTS (SELECT 1 FROM contractors c "
            "WHERE c.id = NEW.contractor_id AND c.code = NEW.counterparty_code "
            "AND c.company_id = NEW.company_id)))"
        )
        message = "the counterparty must be a supplier or contractor of the document company"
        triggers.append(_make(f"trg_{table}_party_insert", "INSERT", table, when, message))
        triggers.append(_make(f"trg_{table}_party_update", "UPDATE", table, when, message))
    for table, party_table, party_column in (
        ("purchase_orders", "suppliers", "supplier_id"),
        ("customer_invoices", "customers", "customer_id"),
        ("customer_receipts", "customers", "customer_id"),
    ):
        when = (
            f"NOT EXISTS (SELECT 1 FROM {party_table} p WHERE p.id = NEW.{party_column} "
            "AND p.company_id = NEW.company_id)"
        )
        message = "the party must belong to the document company"
        triggers.append(_make(f"trg_{table}_party_insert", "INSERT", table, when, message))
        triggers.append(_make(f"trg_{table}_party_update", "UPDATE", table, when, message))
    return triggers


def _goods_receipt_triggers() -> list[tuple[str, str]]:
    po = "(SELECT {col} FROM purchase_orders WHERE id = NEW.purchase_order_id)"
    po_line_qty = (
        "(SELECT quantity_centi FROM purchase_order_lines WHERE id = NEW.purchase_order_line_id)"
    )
    return [
        _make(
            "trg_goods_receipts_approved_po_only",
            "INSERT",
            "goods_receipts",
            f"{po.format(col='status')} IS NOT 'approved' "
            f"OR {po.format(col='company_id')} IS NOT NEW.company_id",
            "a goods receipt needs an approved purchase order of the same company",
        ),
        _make(
            "trg_goods_receipts_no_update",
            "UPDATE",
            "goods_receipts",
            "1",
            "goods receipts are immutable: update refused",
        ),
        _make(
            "trg_goods_receipts_no_delete",
            "DELETE",
            "goods_receipts",
            "1",
            "goods receipts are immutable: delete refused",
        ),
        _make(
            "trg_goods_receipt_lines_no_update",
            "UPDATE",
            "goods_receipt_lines",
            "1",
            "goods receipt lines are immutable: update refused",
        ),
        _make(
            "trg_goods_receipt_lines_no_delete",
            "DELETE",
            "goods_receipt_lines",
            "1",
            "goods receipt lines are immutable: delete refused",
        ),
        _make(
            "trg_goods_receipt_lines_same_po",
            "INSERT",
            "goods_receipt_lines",
            "(SELECT purchase_order_id FROM purchase_order_lines "
            "WHERE id = NEW.purchase_order_line_id) IS NOT "
            "(SELECT purchase_order_id FROM goods_receipts WHERE id = NEW.goods_receipt_id)",
            "a goods receipt line must belong to a line of the receipt purchase order",
        ),
        _make(
            "trg_goods_receipt_lines_no_over_receipt",
            "INSERT",
            "goods_receipt_lines",
            "(SELECT COALESCE(SUM(quantity_received_centi), 0) FROM goods_receipt_lines "
            "WHERE purchase_order_line_id = NEW.purchase_order_line_id) "
            f"+ NEW.quantity_received_centi > {po_line_qty}",
            "received quantity cannot exceed the ordered quantity",
        ),
    ]


def _timesheet_line_triggers() -> list[tuple[str, str]]:
    status = "(SELECT status FROM timesheets WHERE id = {row}.timesheet_id)"
    return [
        _make(
            "trg_timesheet_lines_insert_submitted_only",
            "INSERT",
            "timesheet_lines",
            f"{status.format(row='NEW')} <> 'submitted'",
            "timesheet lines can only be added while the timesheet is submitted",
        ),
        _make(
            "trg_timesheet_lines_delete_submitted_only",
            "DELETE",
            "timesheet_lines",
            f"{status.format(row='OLD')} <> 'submitted'",
            "timesheet lines can only be deleted while the timesheet is submitted",
        ),
        _make(
            "trg_timesheet_lines_hours_immutable",
            "UPDATE",
            "timesheet_lines",
            "NEW.hours_centi <> OLD.hours_centi OR NEW.timesheet_id <> OLD.timesheet_id "
            "OR NEW.week_start <> OLD.week_start",
            "submitted hours of a timesheet line never change",
        ),
        _make(
            "trg_timesheet_lines_approved_hours_while_submitted",
            "UPDATE",
            "timesheet_lines",
            f"NEW.hours_approved_centi IS NOT OLD.hours_approved_centi "
            f"AND {status.format(row='OLD')} <> 'submitted'",
            "approved hours can only change while the timesheet is submitted",
        ),
    ]


def _batch_line_triggers() -> list[tuple[str, str]]:
    live = (
        "EXISTS (SELECT 1 FROM payment_batch_lines l "
        "JOIN supplier_payments p ON p.id = l.supplier_payment_id "
        "JOIN payment_batches b ON b.id = p.payment_batch_id "
        "WHERE {match} AND b.status NOT IN ('rejected', 'cancelled'){other})"
    )

    def in_other_live_batch(other: str) -> str:
        invoice = live.format(match="l.supplier_invoice_id = NEW.supplier_invoice_id", other=other)
        credit = live.format(
            match="l.supplier_credit_note_id = NEW.supplier_credit_note_id", other=other
        )
        return (
            f"(NEW.supplier_invoice_id IS NOT NULL AND {invoice}) "
            f"OR (NEW.supplier_credit_note_id IS NOT NULL AND {credit})"
        )

    def not_payable() -> str:
        invoice = (
            "NEW.supplier_invoice_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM supplier_invoices i "
            "JOIN supplier_payments p ON p.id = NEW.supplier_payment_id WHERE i.id = NEW.supplier_invoice_id "
            "AND i.status = 'approved' AND i.counterparty_code = p.counterparty_code "
            "AND i.currency_code = p.currency_code AND i.company_id = p.company_id)"
        )
        credit = (
            "NEW.supplier_credit_note_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM supplier_credit_notes n "
            "JOIN supplier_payments p ON p.id = NEW.supplier_payment_id WHERE n.id = NEW.supplier_credit_note_id "
            "AND n.status = 'approved' AND n.counterparty_code = p.counterparty_code "
            "AND n.currency_code = p.currency_code AND n.company_id = p.company_id)"
        )
        return f"({invoice}) OR ({credit})"

    return [
        _make(
            "trg_payment_batch_lines_one_live_batch_insert",
            "INSERT",
            "payment_batch_lines",
            in_other_live_batch(""),
            "a document can be in one live payment batch only",
        ),
        _make(
            "trg_payment_batch_lines_one_live_batch_update",
            "UPDATE",
            "payment_batch_lines",
            in_other_live_batch(" AND l.id <> OLD.id"),
            "a document can be in one live payment batch only",
        ),
        _make(
            "trg_payment_batch_lines_payable_insert",
            "INSERT",
            "payment_batch_lines",
            not_payable(),
            "a payment line needs an approved document of the payment counterparty and currency",
        ),
        _make(
            "trg_payment_batch_lines_payable_update",
            "UPDATE",
            "payment_batch_lines",
            not_payable(),
            "a payment line needs an approved document of the payment counterparty and currency",
        ),
    ]


def _subledger_triggers() -> list[tuple[str, str]]:
    return [
        *_draft_only_triggers(),
        *_header_triggers(),
        *_total_triggers(),
        *_party_triggers(),
        *_goods_receipt_triggers(),
        *_timesheet_line_triggers(),
        *_batch_line_triggers(),
    ]


def _upgrade_subledger() -> None:
    for _name, statement in _TABLES:
        op.execute(statement)
    for statement in _INDEXES:
        op.execute(statement)
    for _name, statement in _subledger_triggers():
        op.execute(statement)


def _check_subledger_tables_empty() -> None:
    """Refuse (before anything changes) to drop sub-ledger tables that hold rows."""
    connection = op.get_bind()
    counts = {
        table: connection.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar()
        for table in _SUBLEDGER_TABLE_NAMES
    }
    held = {table: count for table, count in counts.items() if count}
    if held:
        raise RuntimeError(
            "Cannot downgrade 0003_day3_ap_ar_contractors to 0002_day2_general_ledger: these "
            f"Day 3 tables hold rows ({', '.join(f'{t}: {n}' for t, n in held.items())}). "
            "Downgrading would destroy them. Restore a Day 2 backup instead."
        )


def _downgrade_subledger() -> None:
    # Triggers first (they name other tables), then the tables, children before parents.
    for name in _subledger_trigger_names():
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
    for table in reversed(_SUBLEDGER_TABLE_NAMES):
        op.execute(f"DROP TABLE {table}")


def _subledger_trigger_names() -> list[str]:
    return [name for name, _ in _subledger_triggers()]


def upgrade() -> None:
    _upgrade_ledger()
    _upgrade_subledger()


def downgrade() -> None:
    _check_downgrade_allowed()
    _check_subledger_tables_empty()
    _downgrade_subledger()
    _downgrade_ledger()
