"""General ledger tables: chart of accounts, journals, journal lines, ledger entries.

Money is integer minor units. Exchange rates are stored as 4 dp text ("1.0000") and converted
with Decimal. The immutability rules (posted journals, ledger entries) are SQLite triggers
created by migrations 0002, 0003 (the Day 3 ledger hardening) and 0004 (the bank_ref tie); they
are not expressible in the model. Migration 0005 adds the sources fx_revaluation, fx_conversion
and intercompany (Day 5); migration 0007 adds the sources payroll, expense_claim and
expense_reimbursement, the counterparty type `employee` and the triggers that tie account 2240 to
it (Day 7).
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
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now

JOURNAL_STATUSES = ("draft", "pending_approval", "approved", "posted", "rejected")
JOURNAL_SOURCES = (
    "manual",
    "ap_invoice",
    "ap_credit_note",
    "ap_payment",
    "ar_invoice",
    "ar_receipt",
    "opening_balance",
    "bank_charges",
    "bank_suspense",
    "suspense_clearance",
    "fx_revaluation",
    "fx_conversion",
    "intercompany",
    "payroll",
    "expense_claim",
    "expense_reimbursement",
)
COUNTERPARTY_TYPES = ("customer", "supplier", "contractor", "employee")
JOURNAL_TYPES = ("standard", "accrual", "prepayment", "reclassification", "correction", "reversal")


class ChartOfAccount(Base):
    __tablename__ = "chart_of_accounts"
    __table_args__ = (
        CheckConstraint("code GLOB '[0-9][0-9][0-9][0-9]'", name="code_four_digits"),
        CheckConstraint(
            "account_type IN ('asset', 'liability', 'equity', 'income', 'cost_of_sales',"
            " 'expense', 'finance')",
            name="account_type_values",
        ),
        CheckConstraint("normal_side IN ('Dr', 'Cr', 'either')", name="normal_side_values"),
        CheckConstraint(
            "control_type IS NULL OR control_type IN ('customer', 'supplier')",
            name="control_type_values",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(4), unique=True)
    name: Mapped[str] = mapped_column(String(150), unique=True)
    account_type: Mapped[str] = mapped_column(String(20))
    normal_side: Mapped[str] = mapped_column(String(6))
    is_contra: Mapped[bool] = mapped_column(default=False, server_default="0")
    control_type: Mapped[str | None] = mapped_column(String(10))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())


class JournalSequence(Base):
    """Last number issued per company, series, year and calendar month (gapless numbering)."""

    __tablename__ = "journal_sequences"

    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    series: Mapped[str] = mapped_column(String(10), primary_key=True)
    year: Mapped[int] = mapped_column(primary_key=True)
    month: Mapped[int] = mapped_column(primary_key=True)
    last_number: Mapped[int]


class JournalHeader(Base):
    __tablename__ = "journal_headers"
    __table_args__ = (
        CheckConstraint(
            "source IN ('manual', 'ap_invoice', 'ap_credit_note', 'ap_payment', 'ar_invoice',"
            " 'ar_receipt', 'opening_balance', 'bank_charges', 'bank_suspense',"
            " 'suspense_clearance', 'fx_revaluation', 'fx_conversion', 'intercompany',"
            " 'payroll', 'expense_claim', 'expense_reimbursement')",
            name="source_values",
        ),
        CheckConstraint(
            "journal_type IN ('standard', 'accrual', 'prepayment', 'reclassification',"
            " 'correction', 'reversal')",
            name="journal_type_values",
        ),
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'approved', 'posted', 'rejected')",
            name="status_values",
        ),
        CheckConstraint("total_debit_minor >= 0", name="total_debit_non_negative"),
        CheckConstraint("total_credit_minor >= 0", name="total_credit_non_negative"),
        CheckConstraint(
            "rejection_source IS NULL OR rejection_source IN ('validation', 'approver')",
            name="rejection_source_values",
        ),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint(
            "status NOT IN ('approved', 'posted') OR "
            "(approved_by_user_id IS NOT NULL AND approved_by_user_id <> prepared_by_user_id)",
            name="approved_has_distinct_approver",
        ),
        CheckConstraint(
            "status <> 'posted' OR (posted_by_user_id IS NOT NULL AND posted_at IS NOT NULL)",
            name="posted_has_poster",
        ),
        Index("ix_journal_headers_company_id_status", "company_id", "status"),
        Index("ix_journal_headers_company_id_gl_date", "company_id", "gl_date"),
        Index(
            "uq_journal_headers_reverses_journal_id_live",
            "reverses_journal_id",
            unique=True,
            sqlite_where=text("status <> 'rejected'"),
        ),
        Index(
            "uq_journal_headers_opening_balance_live",
            "company_id",
            unique=True,
            sqlite_where=text("source = 'opening_balance' AND status <> 'rejected'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    journal_number: Mapped[str | None] = mapped_column(String(30), unique=True)
    source: Mapped[str] = mapped_column(String(20), default="manual", server_default="manual")
    source_reference: Mapped[str | None] = mapped_column(String(50))
    journal_type: Mapped[str] = mapped_column(String(20))
    gl_date: Mapped[date]
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    description: Mapped[str] = mapped_column(String(500))
    reference: Mapped[str | None] = mapped_column(String(50))
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    total_debit_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    total_credit_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prepared_at: Mapped[datetime] = mapped_column(default=utc_now)
    submitted_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    posted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    posted_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_source: Mapped[str | None] = mapped_column(String(20))
    rejection_reasons_json: Mapped[str | None] = mapped_column(Text)
    reverses_journal_id: Mapped[int | None] = mapped_column(ForeignKey("journal_headers.id"))
    reversal_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class JournalLine(Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        UniqueConstraint("journal_id", "line_number"),
        CheckConstraint("side IN ('Dr', 'Cr')", name="side_values"),
        CheckConstraint("transaction_amount_minor >= 0", name="transaction_amount_non_negative"),
        CheckConstraint("functional_amount_minor >= 0", name="functional_amount_non_negative"),
        CheckConstraint(
            "counterparty_type IS NULL OR counterparty_type IN ('customer', 'supplier',"
            " 'contractor', 'employee')",
            name="counterparty_type_values",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    journal_id: Mapped[int] = mapped_column(ForeignKey("journal_headers.id"))
    line_number: Mapped[int]
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    side: Mapped[str] = mapped_column(String(2))
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    transaction_amount_minor: Mapped[int]
    exchange_rate: Mapped[str] = mapped_column(String(20))
    functional_amount_minor: Mapped[int]
    description: Mapped[str | None] = mapped_column(String(200))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    cost_centre_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centres.id"))
    counterparty_type: Mapped[str | None] = mapped_column(String(10))
    counterparty_code: Mapped[str | None] = mapped_column(String(30))
    reference: Mapped[str | None] = mapped_column(String(50))
    bank_ref: Mapped[str | None] = mapped_column(String(30))


class LedgerEntry(Base):
    """One immutable posted line. Trial balance and account ledger are computed from these."""

    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint("debit_minor >= 0 AND credit_minor >= 0", name="amounts_non_negative"),
        CheckConstraint(
            "(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)",
            name="exactly_one_side",
        ),
        CheckConstraint(
            "counterparty_type IS NULL OR counterparty_type IN ('customer', 'supplier',"
            " 'contractor', 'employee')",
            name="counterparty_type_values",
        ),
        Index(
            "ix_ledger_entries_company_id_account_id_gl_date", "company_id", "account_id", "gl_date"
        ),
        Index("ix_ledger_entries_company_id_gl_date", "company_id", "gl_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    journal_id: Mapped[int] = mapped_column(ForeignKey("journal_headers.id"))
    journal_line_id: Mapped[int] = mapped_column(ForeignKey("journal_lines.id"), unique=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    gl_date: Mapped[date]
    debit_minor: Mapped[int]
    credit_minor: Mapped[int]
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    transaction_currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    transaction_amount_minor: Mapped[int]
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    cost_centre_id: Mapped[int | None] = mapped_column(ForeignKey("cost_centres.id"))
    counterparty_type: Mapped[str | None] = mapped_column(String(10))
    counterparty_code: Mapped[str | None] = mapped_column(String(30))
    reference: Mapped[str | None] = mapped_column(String(50))
    bank_ref: Mapped[str | None] = mapped_column(String(30))
    posted_at: Mapped[datetime] = mapped_column(default=utc_now)
