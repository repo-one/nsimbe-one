"""Customer invoices (with retention), receipts and receipt allocations."""

from datetime import date, datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.banking import default_settlement_bank_account_id
from app.models.checks import line_value, percent_text, rate_text, values_in
from app.models.project_finance import INVOICE_KINDS

CUSTOMER_INVOICE_STATUSES = ("draft", "pending_approval", "approved", "rejected", "cancelled")
RECEIPT_STATUSES = ("draft", "pending_approval", "approved", "rejected")


class CustomerInvoice(Base):
    __tablename__ = "customer_invoices"
    __table_args__ = (
        CheckConstraint(values_in("status", CUSTOMER_INVOICE_STATUSES), name="status_values"),
        CheckConstraint(rate_text("exchange_rate"), name="exchange_rate_format"),
        CheckConstraint(percent_text("retention_rate"), name="retention_rate_format"),
        CheckConstraint(values_in("invoice_kind", INVOICE_KINDS), name="invoice_kind_values"),
        CheckConstraint("gross_minor > 0", name="gross_positive"),
        CheckConstraint("retention_minor >= 0", name="retention_non_negative"),
        CheckConstraint("amount_due_minor >= 0", name="amount_due_non_negative"),
        CheckConstraint(
            "amount_due_minor = gross_minor - retention_minor",
            name="amount_due_equals_gross_less_retention",
        ),
        CheckConstraint(
            "retention_minor = 0 OR project_id IS NOT NULL", name="retention_needs_project"
        ),
        CheckConstraint(
            "functional_gross_minor >= 0 AND functional_retention_minor >= 0 "
            "AND functional_amount_due_minor >= 0",
            name="functional_non_negative",
        ),
        CheckConstraint("due_date >= invoice_date", name="due_after_invoice"),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint(
            "status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)",
            name="approved_has_approver_and_journal",
        ),
        CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL", name="rejected_has_reason"
        ),
        Index("ix_customer_invoices_company_id_status", "company_id", "status"),
        Index("ix_customer_invoices_company_id_invoice_date", "company_id", "invoice_date"),
        Index("ix_customer_invoices_company_id_due_date", "company_id", "due_date"),
        Index("ix_customer_invoices_customer_id", "customer_id"),
        Index("ix_customer_invoices_project_id", "project_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    invoice_number: Mapped[str] = mapped_column(String(30), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    contract_reference: Mapped[str | None] = mapped_column(String(50))
    invoice_date: Mapped[date]
    due_date: Mapped[date]
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    exchange_rate: Mapped[str] = mapped_column(String(20))
    gross_minor: Mapped[int]
    retention_rate: Mapped[str] = mapped_column(String(6), default="0", server_default="0")
    retention_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    amount_due_minor: Mapped[int]
    functional_gross_minor: Mapped[int]
    functional_retention_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    functional_amount_due_minor: Mapped[int]
    description: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prepared_at: Mapped[datetime] = mapped_column(default=utc_now)
    submitted_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    cancelled_at: Mapped[datetime | None]
    journal_id: Mapped[int | None] = mapped_column(ForeignKey("journal_headers.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)
    invoice_kind: Mapped[str] = mapped_column(
        String(20), default="standard", server_default="standard"
    )


class CustomerInvoiceLine(Base):
    __tablename__ = "customer_invoice_lines"
    __table_args__ = (
        UniqueConstraint("customer_invoice_id", "line_number"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint("functional_amount_minor >= 0", name="functional_amount_non_negative"),
        CheckConstraint(
            "(quantity_centi IS NULL) = (unit_price_minor IS NULL)", name="quantity_with_price"
        ),
        CheckConstraint("quantity_centi IS NULL OR quantity_centi > 0", name="quantity_positive"),
        CheckConstraint(
            "unit_price_minor IS NULL OR unit_price_minor > 0", name="unit_price_positive"
        ),
        CheckConstraint(
            "quantity_centi IS NULL OR "
            + line_value("quantity_centi", "unit_price_minor", "amount_minor"),
            name="amount_matches",
        ),
        Index("ix_customer_invoice_lines_project_id", "project_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_invoice_id: Mapped[int] = mapped_column(ForeignKey("customer_invoices.id"))
    line_number: Mapped[int]
    description: Mapped[str] = mapped_column(String(200))
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    quantity_centi: Mapped[int | None]
    unit_price_minor: Mapped[int | None]
    amount_minor: Mapped[int]
    functional_amount_minor: Mapped[int]


class CustomerReceipt(Base):
    __tablename__ = "customer_receipts"
    __table_args__ = (
        CheckConstraint(values_in("status", RECEIPT_STATUSES), name="status_values"),
        CheckConstraint(rate_text("receipt_rate"), name="receipt_rate_format"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint("functional_amount_minor > 0", name="functional_amount_positive"),
        CheckConstraint("carrying_amount_minor >= 0", name="carrying_non_negative"),
        CheckConstraint("approved_by_user_id <> recorded_by_user_id", name="approver_not_recorder"),
        CheckConstraint(
            "status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)",
            name="approved_has_approver_and_journal",
        ),
        CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL", name="rejected_has_reason"
        ),
        Index("ix_customer_receipts_company_id_status", "company_id", "status"),
        Index("ix_customer_receipts_company_id_receipt_date", "company_id", "receipt_date"),
        Index("ix_customer_receipts_customer_id", "customer_id"),
        Index("ix_customer_receipts_bank_account_id", "bank_account_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    receipt_number: Mapped[str] = mapped_column(String(30), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    receipt_date: Mapped[date]
    bank_account_code: Mapped[str] = mapped_column(String(4), default="1010", server_default="1010")
    bank_account_id: Mapped[int] = mapped_column(
        ForeignKey("bank_accounts.id"), default=default_settlement_bank_account_id
    )
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    amount_minor: Mapped[int]
    payer_reference: Mapped[str] = mapped_column(String(50))
    receipt_rate: Mapped[str] = mapped_column(String(20))
    functional_amount_minor: Mapped[int]
    carrying_amount_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    realised_fx_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    recorded_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(default=utc_now)
    submitted_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    journal_id: Mapped[int | None] = mapped_column(ForeignKey("journal_headers.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class ReceiptAllocation(Base):
    __tablename__ = "receipt_allocations"
    __table_args__ = (
        UniqueConstraint("customer_receipt_id", "customer_invoice_id"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint("carrying_minor >= 0", name="carrying_non_negative"),
        Index("ix_receipt_allocations_customer_invoice_id", "customer_invoice_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_receipt_id: Mapped[int] = mapped_column(ForeignKey("customer_receipts.id"))
    customer_invoice_id: Mapped[int] = mapped_column(ForeignKey("customer_invoices.id"))
    amount_minor: Mapped[int]
    carrying_minor: Mapped[int]
