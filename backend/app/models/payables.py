"""Supplier invoices (incl. self-bills), credit notes, payment batches and payments."""

from datetime import date, datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.banking import default_settlement_bank_account_id
from app.models.checks import exactly_one, line_value, rate_text, values_in

INVOICE_TYPES = ("standard", "self_billed")
INVOICE_STATUSES = ("draft", "pending_approval", "approved", "rejected", "cancelled")
MATCH_STATUSES = ("matched", "variance", "not_required")
BATCH_STATUSES = ("draft", "pending_approval", "approved", "released", "rejected", "cancelled")
BANK_ACCOUNT_CODES = ("1010",)


class SupplierInvoice(Base):
    """`counterparty_code` repeats the supplier's or contractor's code (journal counterparty and
    the duplicate-check key); a trigger keeps it equal to the party row."""

    __tablename__ = "supplier_invoices"
    __table_args__ = (
        UniqueConstraint("company_id", "counterparty_code", "normalised_number"),
        CheckConstraint(values_in("invoice_type", INVOICE_TYPES), name="invoice_type_values"),
        CheckConstraint(exactly_one("supplier_id", "contractor_id"), name="exactly_one_party"),
        CheckConstraint(
            "invoice_type <> 'self_billed' OR "
            "(contractor_id IS NOT NULL AND timesheet_id IS NOT NULL)",
            name="self_bill_needs_contractor_timesheet",
        ),
        CheckConstraint(
            "invoice_type <> 'standard' OR timesheet_id IS NULL", name="standard_has_no_timesheet"
        ),
        CheckConstraint(values_in("status", INVOICE_STATUSES), name="status_values"),
        CheckConstraint(values_in("match_status", MATCH_STATUSES), name="match_status_values"),
        CheckConstraint(rate_text("exchange_rate"), name="exchange_rate_format"),
        CheckConstraint("total_minor > 0", name="total_positive"),
        CheckConstraint("functional_total_minor >= 0", name="functional_total_non_negative"),
        CheckConstraint("due_date >= invoice_date", name="due_after_invoice"),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint(
            "status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)",
            name="approved_has_approver_and_journal",
        ),
        CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL", name="rejected_has_reason"
        ),
        Index("ix_supplier_invoices_company_id_status", "company_id", "status"),
        Index("ix_supplier_invoices_company_id_invoice_date", "company_id", "invoice_date"),
        Index("ix_supplier_invoices_company_id_due_date", "company_id", "due_date"),
        Index("ix_supplier_invoices_supplier_id", "supplier_id"),
        Index("ix_supplier_invoices_contractor_id", "contractor_id"),
        Index("ix_supplier_invoices_purchase_order_id", "purchase_order_id"),
        Index(
            "ix_supplier_invoices_counterparty_code_total_minor_invoice_date",
            "counterparty_code",
            "total_minor",
            "invoice_date",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    invoice_type: Mapped[str] = mapped_column(
        String(12), default="standard", server_default="standard"
    )
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id"))
    counterparty_code: Mapped[str] = mapped_column(String(30))
    supplier_invoice_number: Mapped[str] = mapped_column(String(40))
    normalised_number: Mapped[str] = mapped_column(String(40))
    invoice_date: Mapped[date]
    due_date: Mapped[date]
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    exchange_rate: Mapped[str] = mapped_column(String(20))
    total_minor: Mapped[int]
    functional_total_minor: Mapped[int]
    description: Mapped[str | None] = mapped_column(String(500))
    purchase_order_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_orders.id"))
    timesheet_id: Mapped[int | None] = mapped_column(ForeignKey("timesheets.id"), unique=True)
    match_status: Mapped[str] = mapped_column(
        String(15), default="not_required", server_default="not_required"
    )
    match_detail_json: Mapped[str | None] = mapped_column(Text)
    possible_duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("supplier_invoices.id"))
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


class SupplierInvoiceLine(Base):
    __tablename__ = "supplier_invoice_lines"
    __table_args__ = (
        UniqueConstraint("supplier_invoice_id", "line_number"),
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
        Index("ix_supplier_invoice_lines_purchase_order_line_id", "purchase_order_line_id"),
        Index("ix_supplier_invoice_lines_project_id", "project_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_invoice_id: Mapped[int] = mapped_column(ForeignKey("supplier_invoices.id"))
    line_number: Mapped[int]
    description: Mapped[str] = mapped_column(String(200))
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    purchase_order_line_id: Mapped[int | None] = mapped_column(
        ForeignKey("purchase_order_lines.id")
    )
    quantity_centi: Mapped[int | None]
    unit_price_minor: Mapped[int | None]
    amount_minor: Mapped[int]
    functional_amount_minor: Mapped[int]


class SupplierCreditNote(Base):
    __tablename__ = "supplier_credit_notes"
    __table_args__ = (
        UniqueConstraint("company_id", "counterparty_code", "normalised_number"),
        CheckConstraint(exactly_one("supplier_id", "contractor_id"), name="exactly_one_party"),
        CheckConstraint(values_in("status", INVOICE_STATUSES), name="status_values"),
        CheckConstraint(rate_text("exchange_rate"), name="exchange_rate_format"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint("functional_amount_minor >= 0", name="functional_amount_non_negative"),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint(
            "status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)",
            name="approved_has_approver_and_journal",
        ),
        CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL", name="rejected_has_reason"
        ),
        Index("ix_supplier_credit_notes_company_id_status", "company_id", "status"),
        Index(
            "ix_supplier_credit_notes_company_id_credit_note_date", "company_id", "credit_note_date"
        ),
        Index("ix_supplier_credit_notes_supplier_invoice_id", "supplier_invoice_id"),
        Index("ix_supplier_credit_notes_supplier_id", "supplier_id"),
        Index("ix_supplier_credit_notes_contractor_id", "contractor_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    credit_note_number: Mapped[str] = mapped_column(String(40))
    normalised_number: Mapped[str] = mapped_column(String(40))
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id"))
    counterparty_code: Mapped[str] = mapped_column(String(30))
    supplier_invoice_id: Mapped[int] = mapped_column(ForeignKey("supplier_invoices.id"))
    credit_note_date: Mapped[date]
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    exchange_rate: Mapped[str] = mapped_column(String(20))
    amount_minor: Mapped[int]
    functional_amount_minor: Mapped[int]
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    reason: Mapped[str] = mapped_column(String(500))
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


class PaymentBatch(Base):
    """`currency_code` is the bank account's currency (the entity's functional currency on Day 3);
    payments inside may be in other currencies."""

    __tablename__ = "payment_batches"
    __table_args__ = (
        CheckConstraint(values_in("status", BATCH_STATUSES), name="status_values"),
        CheckConstraint("total_functional_minor >= 0", name="total_non_negative"),
        CheckConstraint("payment_count >= 0", name="payment_count_non_negative"),
        CheckConstraint("approved_by_user_id <> created_by_user_id", name="approver_not_creator"),
        CheckConstraint("released_by_user_id <> created_by_user_id", name="releaser_not_creator"),
        CheckConstraint("released_by_user_id <> approved_by_user_id", name="releaser_not_approver"),
        CheckConstraint(
            "status NOT IN ('approved', 'released') OR approved_by_user_id IS NOT NULL",
            name="approved_has_approver",
        ),
        CheckConstraint(
            "status <> 'released' OR (released_by_user_id IS NOT NULL AND released_at IS NOT NULL)",
            name="released_has_releaser",
        ),
        CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL", name="rejected_has_reason"
        ),
        Index("ix_payment_batches_company_id_status", "company_id", "status"),
        Index("ix_payment_batches_company_id_payment_date", "company_id", "payment_date"),
        Index("ix_payment_batches_bank_account_id", "bank_account_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    batch_number: Mapped[str] = mapped_column(String(30), unique=True)
    payment_date: Mapped[date]
    bank_account_code: Mapped[str] = mapped_column(String(4), default="1010", server_default="1010")
    bank_account_id: Mapped[int] = mapped_column(
        ForeignKey("bank_accounts.id"), default=default_settlement_bank_account_id
    )
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    total_functional_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    payment_count: Mapped[int] = mapped_column(default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    released_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    released_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    cancelled_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class SupplierPayment(Base):
    """One payment per counterparty in a batch; its journal is posted at release."""

    __tablename__ = "supplier_payments"
    __table_args__ = (
        UniqueConstraint("payment_batch_id", "counterparty_code"),
        CheckConstraint(exactly_one("supplier_id", "contractor_id"), name="exactly_one_party"),
        CheckConstraint(rate_text("payment_rate"), name="payment_rate_format"),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint("functional_paid_minor > 0", name="functional_paid_positive"),
        CheckConstraint("carrying_amount_minor >= 0", name="carrying_non_negative"),
        Index("ix_supplier_payments_company_id", "company_id"),
        Index("ix_supplier_payments_supplier_id", "supplier_id"),
        Index("ix_supplier_payments_contractor_id", "contractor_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    payment_batch_id: Mapped[int] = mapped_column(ForeignKey("payment_batches.id"))
    payment_number: Mapped[str] = mapped_column(String(30), unique=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id"))
    counterparty_code: Mapped[str] = mapped_column(String(30))
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    amount_minor: Mapped[int]
    payment_rate: Mapped[str] = mapped_column(String(20))
    functional_paid_minor: Mapped[int]
    carrying_amount_minor: Mapped[int]
    realised_fx_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    journal_id: Mapped[int | None] = mapped_column(ForeignKey("journal_headers.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class PaymentBatchLine(Base):
    """A document cleared by a payment: exactly one of an invoice (settled) or a credit note."""

    __tablename__ = "payment_batch_lines"
    __table_args__ = (
        CheckConstraint(
            exactly_one("supplier_invoice_id", "supplier_credit_note_id"),
            name="exactly_one_document",
        ),
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint("carrying_minor >= 0", name="carrying_non_negative"),
        Index("ix_payment_batch_lines_supplier_payment_id", "supplier_payment_id"),
        Index("ix_payment_batch_lines_supplier_invoice_id", "supplier_invoice_id"),
        Index("ix_payment_batch_lines_supplier_credit_note_id", "supplier_credit_note_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_payment_id: Mapped[int] = mapped_column(ForeignKey("supplier_payments.id"))
    supplier_invoice_id: Mapped[int | None] = mapped_column(ForeignKey("supplier_invoices.id"))
    supplier_credit_note_id: Mapped[int | None] = mapped_column(
        ForeignKey("supplier_credit_notes.id")
    )
    amount_minor: Mapped[int]
    carrying_minor: Mapped[int]
