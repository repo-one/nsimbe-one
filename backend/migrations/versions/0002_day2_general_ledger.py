"""Day 2 general ledger: projects, chart of accounts, journals, ledger entries and triggers.

Revision ID: 0002_day2_general_ledger
Revises: 0001_day1_foundation
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_day2_general_ledger"
down_revision: str | None = "0001_day1_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Immutability rules enforced in the database (SQLite triggers), independent of the application.
_PARENT_NOT_DRAFT = "(SELECT status FROM journal_headers WHERE id = {row}.journal_id) <> 'draft'"

TRIGGERS = (
    """CREATE TRIGGER trg_ledger_entries_no_update BEFORE UPDATE ON ledger_entries
BEGIN SELECT RAISE(ABORT, 'ledger_entries are immutable: update refused'); END""",
    """CREATE TRIGGER trg_ledger_entries_no_delete BEFORE DELETE ON ledger_entries
BEGIN SELECT RAISE(ABORT, 'ledger_entries are immutable: delete refused'); END""",
    f"""CREATE TRIGGER trg_journal_lines_draft_only_insert BEFORE INSERT ON journal_lines
WHEN {_PARENT_NOT_DRAFT.format(row="NEW")}
BEGIN SELECT RAISE(ABORT, 'journal lines can only be added to a draft journal'); END""",
    f"""CREATE TRIGGER trg_journal_lines_draft_only_update BEFORE UPDATE ON journal_lines
WHEN {_PARENT_NOT_DRAFT.format(row="OLD")} OR {_PARENT_NOT_DRAFT.format(row="NEW")}
BEGIN SELECT RAISE(ABORT, 'journal lines can only be changed while the journal is a draft'); END""",
    f"""CREATE TRIGGER trg_journal_lines_draft_only_delete BEFORE DELETE ON journal_lines
WHEN {_PARENT_NOT_DRAFT.format(row="OLD")}
BEGIN SELECT RAISE(ABORT, 'journal lines can only be deleted while the journal is a draft'); END""",
    """CREATE TRIGGER trg_journal_headers_final_no_update BEFORE UPDATE ON journal_headers
WHEN OLD.status IN ('posted', 'rejected')
BEGIN SELECT RAISE(ABORT, 'a posted or rejected journal cannot be changed'); END""",
    """CREATE TRIGGER trg_journal_headers_draft_only_delete BEFORE DELETE ON journal_headers
WHEN OLD.status <> 'draft'
BEGIN SELECT RAISE(ABORT, 'only a draft journal can be deleted'); END""",
)

TRIGGER_NAMES = (
    "trg_ledger_entries_no_update",
    "trg_ledger_entries_no_delete",
    "trg_journal_lines_draft_only_insert",
    "trg_journal_lines_draft_only_update",
    "trg_journal_lines_draft_only_delete",
    "trg_journal_headers_final_no_update",
    "trg_journal_headers_draft_only_delete",
)


def upgrade() -> None:
    op.create_table(
        "chart_of_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=4), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("account_type", sa.String(length=20), nullable=False),
        sa.Column("normal_side", sa.String(length=6), nullable=False),
        sa.Column("is_contra", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("control_type", sa.String(length=10), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "account_type IN ('asset', 'liability', 'equity', 'income', 'cost_of_sales', 'expense', 'finance')",
            name=op.f("ck_chart_of_accounts_account_type_values"),
        ),
        sa.CheckConstraint(
            "code GLOB '[0-9][0-9][0-9][0-9]'", name=op.f("ck_chart_of_accounts_code_four_digits")
        ),
        sa.CheckConstraint(
            "control_type IS NULL OR control_type IN ('customer', 'supplier')",
            name=op.f("ck_chart_of_accounts_control_type_values"),
        ),
        sa.CheckConstraint(
            "normal_side IN ('Dr', 'Cr', 'either')",
            name=op.f("ck_chart_of_accounts_normal_side_values"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chart_of_accounts")),
        sa.UniqueConstraint("code", name=op.f("uq_chart_of_accounts_code")),
        sa.UniqueConstraint("name", name=op.f("uq_chart_of_accounts_name")),
    )
    op.create_table(
        "journal_sequences",
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("series", sa.String(length=10), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("last_number", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_journal_sequences_company_id_companies")
        ),
        sa.PrimaryKeyConstraint(
            "company_id", "series", "year", "month", name=op.f("pk_journal_sequences")
        ),
    )
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=10), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("location", sa.String(length=100), nullable=False),
        sa.Column("project_type", sa.String(length=50), nullable=False),
        sa.Column("currency_code", sa.CHAR(length=3), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.CheckConstraint(
            "status IN ('active', 'completed', 'on_hold')", name=op.f("ck_projects_status_values")
        ),
        sa.ForeignKeyConstraint(
            ["company_id"], ["companies.id"], name=op.f("fk_projects_company_id_companies")
        ),
        sa.ForeignKeyConstraint(
            ["currency_code"],
            ["currencies.code"],
            name=op.f("fk_projects_currency_code_currencies"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
        sa.UniqueConstraint("code", name=op.f("uq_projects_code")),
        sa.UniqueConstraint("name", name=op.f("uq_projects_name")),
    )
    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.create_index("ix_projects_company_id", ["company_id"], unique=False)

    op.create_table(
        "journal_headers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("journal_number", sa.String(length=30), nullable=True),
        sa.Column("source", sa.String(length=20), server_default="manual", nullable=False),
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
            "journal_type IN ('standard', 'accrual', 'prepayment', 'reclassification', 'correction', 'reversal')",
            name=op.f("ck_journal_headers_journal_type_values"),
        ),
        sa.CheckConstraint(
            "rejection_source IS NULL OR rejection_source IN ('validation', 'approver')",
            name=op.f("ck_journal_headers_rejection_source_values"),
        ),
        sa.CheckConstraint("source IN ('manual')", name=op.f("ck_journal_headers_source_values")),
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
    with op.batch_alter_table("journal_headers", schema=None) as batch_op:
        batch_op.create_index(
            "ix_journal_headers_company_id_gl_date", ["company_id", "gl_date"], unique=False
        )
        batch_op.create_index(
            "ix_journal_headers_company_id_status", ["company_id", "status"], unique=False
        )
        batch_op.create_index(
            "uq_journal_headers_reverses_journal_id_live",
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
            "counterparty_type IS NULL OR counterparty_type IN ('customer', 'supplier')",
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
        sa.CheckConstraint(
            "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)",
            name=op.f("ck_ledger_entries_exactly_one_side"),
        ),
        sa.CheckConstraint(
            "debit_minor >= 0 AND credit_minor >= 0",
            name=op.f("ck_ledger_entries_amounts_non_negative"),
        ),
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
    with op.batch_alter_table("ledger_entries", schema=None) as batch_op:
        batch_op.create_index(
            "ix_ledger_entries_company_id_account_id_gl_date",
            ["company_id", "account_id", "gl_date"],
            unique=False,
        )
        batch_op.create_index(
            "ix_ledger_entries_company_id_gl_date", ["company_id", "gl_date"], unique=False
        )
    for statement in TRIGGERS:
        op.execute(statement)


def downgrade() -> None:
    for name in TRIGGER_NAMES:
        op.execute(f"DROP TRIGGER IF EXISTS {name}")
    op.drop_table("ledger_entries")
    op.drop_table("journal_lines")
    op.drop_table("journal_headers")
    op.drop_table("projects")
    op.drop_table("journal_sequences")
    op.drop_table("chart_of_accounts")
