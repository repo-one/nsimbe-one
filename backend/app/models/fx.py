"""Exchange rates and FX revaluations (Day 3 rates, Day 5 revaluations).

`exchange_rates` is insert-only from Day 5 (migration 0005): triggers `trg_exchange_rates_no_update`
and `trg_exchange_rates_no_delete` refuse any UPDATE or DELETE. A rate is corrected by entering a
different pair/date, never by editing history. A seed that must clear the table has to drop those
two triggers first and recreate them after (the migration holds their text); nothing else may.

`fx_revaluations` / `fx_revaluation_lines` record one period-end revaluation of a company's
foreign-currency monetary items. The lines are insert-only; a posted revaluation is immutable and
its journal (source `fx_revaluation`) must be posted (triggers in migration 0005).
"""

from datetime import date, datetime

from sqlalchemy import CHAR, CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import rate_text, values_in

RATE_TYPES = ("daily", "closing")
RATE_SOURCES = ("synthetic_bar", "synthetic_demo", "manual")
REVALUATION_STATUSES = ("proposed", "posted", "rejected")
REVALUATION_ITEM_KINDS = ("bank", "debtor", "creditor", "intercompany", "other")
COUNTERPARTY_TYPE_VALUES = (
    "counterparty_type IS NULL OR counterparty_type IN ('customer', 'supplier', 'contractor')"
)


class ExchangeRate(Base):
    """One rate per pair and date: functional currency per 1 unit of transaction currency."""

    __tablename__ = "exchange_rates"
    __table_args__ = (
        UniqueConstraint("from_currency", "to_currency", "rate_date"),
        CheckConstraint("from_currency <> to_currency", name="pair_differs"),
        CheckConstraint(rate_text("rate"), name="rate_format"),
        CheckConstraint(values_in("rate_type", RATE_TYPES), name="rate_type_values"),
        CheckConstraint(values_in("source", RATE_SOURCES), name="source_values"),
        Index("ix_exchange_rates_rate_date", "rate_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    from_currency: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    to_currency: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    rate_date: Mapped[date]
    rate: Mapped[str] = mapped_column(String(20))
    rate_type: Mapped[str] = mapped_column(String(10), default="daily", server_default="daily")
    source: Mapped[str] = mapped_column(String(30), default="synthetic_bar")
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class FxRevaluation(Base):
    """A company's revaluation for one period: status proposed -> posted | rejected."""

    __tablename__ = "fx_revaluations"
    __table_args__ = (
        CheckConstraint(values_in("status", REVALUATION_STATUSES), name="status_values"),
        CheckConstraint(
            "revaluation_number GLOB 'FXR-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' "
            "AND substr(revaluation_number, 5, 2) IN ('UK', 'EU', 'ME')",
            name="number_format",
        ),
        CheckConstraint("items_count > 0", name="items_positive"),
        CheckConstraint("total_gain_minor >= 0", name="gain_non_negative"),
        CheckConstraint("total_loss_minor >= 0", name="loss_non_negative"),
        CheckConstraint(
            "net_unrealised_minor = total_gain_minor - total_loss_minor",
            name="net_equals_gain_less_loss",
        ),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint("rejected_by_user_id <> prepared_by_user_id", name="rejector_not_preparer"),
        CheckConstraint(
            "status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)",
            name="posted_has_approver",
        ),
        CheckConstraint(
            "status = 'posted' OR (approved_by_user_id IS NULL AND approved_at IS NULL)",
            name="approver_only_when_posted",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (rejected_by_user_id IS NOT NULL "
            "AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)",
            name="rejected_has_who_and_why",
        ),
        Index("ix_fx_revaluations_company_id_status", "company_id", "status"),
        Index(
            "uq_fx_revaluations_company_id_period_id_live",
            "company_id",
            "period_id",
            unique=True,
            sqlite_where=text("status <> 'rejected'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    revaluation_number: Mapped[str] = mapped_column(String(30), unique=True)
    revaluation_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(10), default="proposed", server_default="proposed")
    journal_id: Mapped[int] = mapped_column(ForeignKey("journal_headers.id"), unique=True)
    items_count: Mapped[int]
    total_gain_minor: Mapped[int]
    total_loss_minor: Mapped[int]
    net_unrealised_minor: Mapped[int]
    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prepared_at: Mapped[datetime] = mapped_column(default=utc_now)
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))


class FxRevaluationLine(Base):
    """One revalued monetary item. Insert-only. Signed amounts: Dr +, Cr -."""

    __tablename__ = "fx_revaluation_lines"
    __table_args__ = (
        UniqueConstraint("revaluation_id", "item_number"),
        CheckConstraint("item_number >= 1", name="item_number_positive"),
        CheckConstraint(values_in("item_kind", REVALUATION_ITEM_KINDS), name="item_kind_values"),
        CheckConstraint(rate_text("closing_rate"), name="closing_rate_format"),
        CheckConstraint(COUNTERPARTY_TYPE_VALUES, name="counterparty_type_values"),
        CheckConstraint(
            "adjustment_minor = revalued_minor - carrying_minor",
            name="adjustment_equals_revalued_less_carrying",
        ),
        CheckConstraint(
            "(item_kind = 'bank') = (bank_account_id IS NOT NULL)", name="bank_kind_has_account"
        ),
        CheckConstraint(
            "(customer_invoice_id IS NOT NULL) + (supplier_invoice_id IS NOT NULL) "
            "+ (supplier_credit_note_id IS NOT NULL) <= 1",
            name="at_most_one_document",
        ),
        CheckConstraint(
            "item_journal_line_number IS NULL OR item_journal_line_number >= 1",
            name="item_journal_line_positive",
        ),
        CheckConstraint(
            "fx_journal_line_number IS NULL OR fx_journal_line_number >= 1",
            name="fx_journal_line_positive",
        ),
        Index("ix_fx_revaluation_lines_customer_invoice_id", "customer_invoice_id"),
        Index("ix_fx_revaluation_lines_supplier_invoice_id", "supplier_invoice_id"),
        Index("ix_fx_revaluation_lines_supplier_credit_note_id", "supplier_credit_note_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    revaluation_id: Mapped[int] = mapped_column(ForeignKey("fx_revaluations.id"))
    item_number: Mapped[int]
    item_kind: Mapped[str] = mapped_column(String(15))
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    closing_rate: Mapped[str] = mapped_column(String(20))
    bank_account_id: Mapped[int | None] = mapped_column(ForeignKey("bank_accounts.id"))
    counterparty_type: Mapped[str | None] = mapped_column(String(10))
    counterparty_code: Mapped[str | None] = mapped_column(String(30))
    reference: Mapped[str | None] = mapped_column(String(50))
    customer_invoice_id: Mapped[int | None] = mapped_column(ForeignKey("customer_invoices.id"))
    supplier_invoice_id: Mapped[int | None] = mapped_column(ForeignKey("supplier_invoices.id"))
    supplier_credit_note_id: Mapped[int | None] = mapped_column(
        ForeignKey("supplier_credit_notes.id")
    )
    transaction_balance_minor: Mapped[int]
    carrying_minor: Mapped[int]
    revalued_minor: Mapped[int]
    adjustment_minor: Mapped[int]
    item_journal_line_number: Mapped[int | None]
    fx_journal_line_number: Mapped[int | None]
