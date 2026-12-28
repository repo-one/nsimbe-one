"""Day 5 treasury tables: customer contracts and milestones, FX transactions, intercompany records.

The immutability and consistency rules (a posted record is frozen, its journals must be posted, a
milestone's invoice link is set once, bank accounts belong to the company and currency of the
record) are SQLite triggers created by migration 0005; they are not expressible in the model.
`contracts` / `contract_milestones` are the Day 5 register; Day 6 (migration 0006) adds the billing
basis, retention terms, expected completion and the milestone planned date. Existing rows read as
Day 5: milestones, retention 0.00, release-1 share 50.00, defects period 12 months.
"""

from datetime import date, datetime

from sqlalchemy import CHAR, CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import decimal_text, rate_text, values_in
from app.models.project_finance import (
    BILLING_BASES,
    DEFAULT_DEFECTS_PERIOD_MONTHS,
    DEFAULT_RELEASE_1_SHARE,
    DEFAULT_RETENTION_RATE,
    DEFECTS_PERIOD_MAX_MONTHS,
    RELEASE_SHARE_CHECK,
    RETENTION_RATE_CHECK,
)

CONTRACT_STATUSES = ("active", "completed", "cancelled")
TREASURY_STATUSES = ("pending_approval", "posted", "rejected")


class Contract(Base):
    """A customer contract. `signing_rate` is looked up for `signed_on` (1.0000 when functional)."""

    __tablename__ = "contracts"
    __table_args__ = (
        CheckConstraint(values_in("status", CONTRACT_STATUSES), name="status_values"),
        CheckConstraint(
            "contract_number GLOB 'CT-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9]' "
            "AND substr(contract_number, 4, 2) IN ('UK', 'EU', 'ME')",
            name="number_format",
        ),
        CheckConstraint("contract_value_minor > 0", name="value_positive"),
        CheckConstraint(rate_text("signing_rate"), name="signing_rate_format"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint(values_in("billing_basis", BILLING_BASES), name="billing_basis_values"),
        CheckConstraint(RETENTION_RATE_CHECK, name="retention_rate_format"),
        CheckConstraint(RELEASE_SHARE_CHECK, name="retention_release_1_share_format"),
        CheckConstraint(
            f"defects_period_months BETWEEN 0 AND {DEFECTS_PERIOD_MAX_MONTHS}",
            name="defects_period_range",
        ),
        Index("ix_contracts_company_id_status", "company_id", "status"),
        Index("ix_contracts_customer_id", "customer_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    contract_number: Mapped[str] = mapped_column(String(20), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    title: Mapped[str] = mapped_column(String(200))
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    contract_value_minor: Mapped[int]
    signed_on: Mapped[date]
    signing_rate: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(15), default="active", server_default="active")
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    billing_basis: Mapped[str] = mapped_column(
        String(12), default="milestones", server_default="milestones"
    )
    retention_rate: Mapped[str] = mapped_column(
        String(6), default=DEFAULT_RETENTION_RATE, server_default=DEFAULT_RETENTION_RATE
    )
    retention_release_1_share: Mapped[str] = mapped_column(
        String(6), default=DEFAULT_RELEASE_1_SHARE, server_default=DEFAULT_RELEASE_1_SHARE
    )
    defects_period_months: Mapped[int] = mapped_column(
        default=DEFAULT_DEFECTS_PERIOD_MONTHS, server_default=str(DEFAULT_DEFECTS_PERIOD_MONTHS)
    )
    expected_completion_on: Mapped[date | None]


class ContractMilestone(Base):
    """A billing milestone; `customer_invoice_id` is linked once (NULL to a value, then fixed)."""

    __tablename__ = "contract_milestones"
    __table_args__ = (
        UniqueConstraint("contract_id", "code"),
        CheckConstraint(decimal_text("share_percent", 2, 100), name="share_percent_format"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint("length(trim(code)) > 0", name="code_not_blank"),
        CheckConstraint(
            "(customer_invoice_id IS NULL) = (linked_by_user_id IS NULL) "
            "AND (customer_invoice_id IS NULL) = (linked_at IS NULL)",
            name="link_complete",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    contract_id: Mapped[int] = mapped_column(ForeignKey("contracts.id"))
    code: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(200))
    share_percent: Mapped[str] = mapped_column(String(6))
    amount_minor: Mapped[int]
    customer_invoice_id: Mapped[int | None] = mapped_column(
        ForeignKey("customer_invoices.id"), unique=True
    )
    linked_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    linked_at: Mapped[datetime | None]
    planned_on: Mapped[date | None]


class FxTransaction(Base):
    """A treasury conversion (sell one bank account, buy another) or a same-currency transfer."""

    __tablename__ = "fx_transactions"
    __table_args__ = (
        CheckConstraint(values_in("status", TREASURY_STATUSES), name="status_values"),
        CheckConstraint(
            "transaction_number GLOB 'FXT-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]' "
            "AND substr(transaction_number, 5, 2) IN ('UK', 'EU', 'ME')",
            name="number_format",
        ),
        CheckConstraint("sell_bank_account_id <> buy_bank_account_id", name="accounts_differ"),
        CheckConstraint("sell_amount_minor > 0", name="sell_amount_positive"),
        CheckConstraint("buy_amount_minor > 0", name="buy_amount_positive"),
        CheckConstraint(rate_text("sell_rate"), name="sell_rate_format"),
        CheckConstraint(rate_text("buy_rate"), name="buy_rate_format"),
        CheckConstraint(
            "sell_currency <> buy_currency "
            "OR (sell_amount_minor = buy_amount_minor AND realised_fx_minor = 0)",
            name="transfer_has_equal_amounts_and_no_fx",
        ),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint("rejected_by_user_id <> prepared_by_user_id", name="rejector_not_preparer"),
        CheckConstraint(
            "status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL "
            "AND journal_id IS NOT NULL)",
            name="posted_has_approver_and_journal",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (rejected_by_user_id IS NOT NULL "
            "AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)",
            name="rejected_has_who_and_why",
        ),
        Index("ix_fx_transactions_company_id_status", "company_id", "status"),
        Index("ix_fx_transactions_company_id_trade_date", "company_id", "trade_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    transaction_number: Mapped[str] = mapped_column(String(30), unique=True)
    trade_date: Mapped[date]
    sell_bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    sell_currency: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    sell_amount_minor: Mapped[int]
    buy_bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    buy_currency: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    buy_amount_minor: Mapped[int]
    sell_rate: Mapped[str] = mapped_column(String(20))
    buy_rate: Mapped[str] = mapped_column(String(20))
    realised_fx_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    reference: Mapped[str | None] = mapped_column(String(50))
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


class IntercompanyTransaction(Base):
    """A funding transfer between two group companies; two journals, one per company."""

    __tablename__ = "intercompany_transactions"
    __table_args__ = (
        CheckConstraint(values_in("status", TREASURY_STATUSES), name="status_values"),
        CheckConstraint(
            "ic_number GLOB 'IC-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]'", name="number_format"
        ),
        CheckConstraint("from_company_id <> to_company_id", name="companies_differ"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint("length(trim(description)) > 0", name="description_not_blank"),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint("rejected_by_user_id <> prepared_by_user_id", name="rejector_not_preparer"),
        CheckConstraint(
            "from_journal_id IS NULL OR from_journal_id <> to_journal_id", name="journals_differ"
        ),
        CheckConstraint(
            "status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL "
            "AND from_journal_id IS NOT NULL AND to_journal_id IS NOT NULL)",
            name="posted_has_approver_and_journals",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (rejected_by_user_id IS NOT NULL "
            "AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)",
            name="rejected_has_who_and_why",
        ),
        Index("ix_intercompany_transactions_from_company_id_status", "from_company_id", "status"),
        Index("ix_intercompany_transactions_to_company_id_status", "to_company_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ic_number: Mapped[str] = mapped_column(String(20), unique=True)
    from_company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    to_company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    transaction_date: Mapped[date]
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    amount_minor: Mapped[int]
    from_bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    to_bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    description: Mapped[str] = mapped_column(String(200))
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
    from_journal_id: Mapped[int | None] = mapped_column(
        ForeignKey("journal_headers.id"), unique=True
    )
    to_journal_id: Mapped[int | None] = mapped_column(ForeignKey("journal_headers.id"), unique=True)
