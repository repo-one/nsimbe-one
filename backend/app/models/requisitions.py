"""Day 7 purchase requisitions (migration 0007, docs/architecture/day-07-plan.md AC9).

A requisition is an employee's request, approved by a budget holder and converted into a Day 3
draft purchase order (`purchase_orders.requisition_id`). It posts nothing and is not a commitment
until its purchase order is approved. Quantities are centi-units, money integer minor units.
The rules a model cannot express are triggers written out in migration 0007: inserted as a draft,
lines change only while the requisition is a draft, an approved or converted requisition is frozen
(only `converted` may follow `approved`), the line project and suggested supplier belong to the
requisition's company, and a purchase order may only reference an approved requisition of its
company.
"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import line_value, values_in
from app.models.procurement import UNITS

REQUISITION_STATUSES = (
    "draft",
    "pending_approval",
    "approved",
    "rejected",
    "converted",
    "cancelled",
)


class PurchaseRequisition(Base):
    __tablename__ = "purchase_requisitions"
    __table_args__ = (
        CheckConstraint(
            "requisition_number GLOB 'REQ-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]'",
            name="number_format",
        ),
        CheckConstraint(values_in("status", REQUISITION_STATUSES), name="status_values"),
        CheckConstraint("total_minor >= 0", name="total_non_negative"),
        CheckConstraint(
            "approved_by_user_id <> requested_by_user_id", name="approver_not_requester"
        ),
        CheckConstraint(
            "status NOT IN ('approved', 'converted') OR "
            "(approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)",
            name="approved_has_approver",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (rejected_by_user_id IS NOT NULL "
            "AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)",
            name="rejected_has_who_and_why",
        ),
        CheckConstraint(
            "status <> 'converted' OR (converted_by_user_id IS NOT NULL "
            "AND converted_at IS NOT NULL)",
            name="converted_has_who",
        ),
        Index("ix_purchase_requisitions_company_id_status", "company_id", "status"),
        Index("ix_purchase_requisitions_requested_by_user_id", "requested_by_user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    requisition_number: Mapped[str] = mapped_column(String(30), unique=True)
    requested_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    needed_by: Mapped[date | None]
    description: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    total_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    submitted_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    converted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    converted_at: Mapped[datetime | None]
    cancelled_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class PurchaseRequisitionLine(Base):
    __tablename__ = "purchase_requisition_lines"
    __table_args__ = (
        UniqueConstraint("requisition_id", "line_number"),
        CheckConstraint("line_number > 0", name="line_number_positive"),
        CheckConstraint("quantity_centi > 0", name="quantity_positive"),
        CheckConstraint("unit_price_minor > 0", name="unit_price_positive"),
        CheckConstraint(values_in("unit", UNITS), name="unit_values"),
        CheckConstraint(
            line_value("quantity_centi", "unit_price_minor", "amount_minor"), name="amount_matches"
        ),
        Index("ix_purchase_requisition_lines_project_id", "project_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    requisition_id: Mapped[int] = mapped_column(ForeignKey("purchase_requisitions.id"))
    line_number: Mapped[int]
    description: Mapped[str] = mapped_column(String(200))
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    quantity_centi: Mapped[int]
    unit: Mapped[str] = mapped_column(String(10))
    unit_price_minor: Mapped[int]
    amount_minor: Mapped[int]
    suggested_supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
