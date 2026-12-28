"""Purchase orders and goods receipts (quantities in hundredths, money in minor units)."""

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
from app.models.checks import line_value, values_in

PO_STATUSES = ("draft", "pending_approval", "approved", "rejected", "cancelled", "closed")
UNITS = ("tonne", "m3", "each", "hour", "day", "lot")


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        CheckConstraint(values_in("status", PO_STATUSES), name="status_values"),
        CheckConstraint("total_minor >= 0", name="total_non_negative"),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint(
            "status <> 'approved' OR approved_by_user_id IS NOT NULL", name="approved_has_approver"
        ),
        CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL", name="rejected_has_reason"
        ),
        Index("ix_purchase_orders_company_id_status", "company_id", "status"),
        Index("ix_purchase_orders_company_id_order_date", "company_id", "order_date"),
        Index("ix_purchase_orders_supplier_id", "supplier_id"),
        Index("uq_purchase_orders_requisition_id", "requisition_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    po_number: Mapped[str] = mapped_column(String(30), unique=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    order_date: Mapped[date]
    expected_delivery_date: Mapped[date | None]
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    description: Mapped[str | None] = mapped_column(String(500))
    total_minor: Mapped[int] = mapped_column(default=0, server_default="0")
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
    closed_at: Mapped[datetime | None]
    # Day 7 (migration 0007, ADD COLUMN): the approved requisition this draft PO was converted from.
    requisition_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_requisitions.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"
    __table_args__ = (
        UniqueConstraint("purchase_order_id", "line_number"),
        CheckConstraint("quantity_centi > 0", name="quantity_positive"),
        CheckConstraint("unit_price_minor > 0", name="unit_price_positive"),
        CheckConstraint(values_in("unit", UNITS), name="unit_values"),
        CheckConstraint(
            line_value("quantity_centi", "unit_price_minor", "amount_minor"), name="amount_matches"
        ),
        Index("ix_purchase_order_lines_project_id", "project_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_order_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"))
    line_number: Mapped[int]
    description: Mapped[str] = mapped_column(String(200))
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    quantity_centi: Mapped[int]
    unit: Mapped[str] = mapped_column(String(10))
    unit_price_minor: Mapped[int]
    amount_minor: Mapped[int]


class GoodsReceipt(Base):
    """Immutable once written (trigger): a receipt is evidence of delivery."""

    __tablename__ = "goods_receipts"
    __table_args__ = (
        Index("ix_goods_receipts_company_id_received_date", "company_id", "received_date"),
        Index("ix_goods_receipts_purchase_order_id", "purchase_order_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    grn_number: Mapped[str] = mapped_column(String(30), unique=True)
    purchase_order_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"))
    received_date: Mapped[date]
    received_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    delivery_reference: Mapped[str | None] = mapped_column(String(50))
    notes: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class GoodsReceiptLine(Base):
    __tablename__ = "goods_receipt_lines"
    __table_args__ = (
        UniqueConstraint("goods_receipt_id", "purchase_order_line_id"),
        CheckConstraint("quantity_received_centi > 0", name="quantity_positive"),
        Index("ix_goods_receipt_lines_purchase_order_line_id", "purchase_order_line_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    goods_receipt_id: Mapped[int] = mapped_column(ForeignKey("goods_receipts.id"))
    purchase_order_line_id: Mapped[int] = mapped_column(ForeignKey("purchase_order_lines.id"))
    quantity_received_centi: Mapped[int]
