"""Purchase requisition schemas (Day 7). A requisition posts nothing and is not a commitment: its
converted purchase order (a Day 3 draft) follows the Day 3 workflow unchanged."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.documents import (
    AMOUNT,
    CENTI,
    DAY,
    ID,
    REASON,
    T30,
    T50,
    T100,
    T200,
    T500,
    Body,
    DimensionRef,
    DocRef,
    UserRef,
)
from app.schemas.workforce import Page

RequisitionStatus = Literal[
    "draft", "pending_approval", "approved", "rejected", "converted", "cancelled"
]
RequisitionAction = Literal["edit", "submit", "approve", "reject", "convert"]


class RequisitionLine(BaseModel):
    line_number: int
    description: str
    account: DimensionRef
    project: DimensionRef | None
    quantity_centi: int
    quantity: str
    unit: str
    unit_price_minor: int
    amount_minor: int
    suggested_supplier: DimensionRef | None


class RequisitionSummary(BaseModel):
    id: int
    company_id: int
    requisition_number: str
    status: RequisitionStatus
    needed_by: date | None
    description: str | None
    total_minor: int
    currency_code: str
    requested_by: UserRef
    created_at: datetime
    purchase_order: DocRef | None
    allowed_actions: list[RequisitionAction]


class Requisition(RequisitionSummary):
    lines: list[RequisitionLine]
    submitted_at: datetime | None
    approved_by: UserRef | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None
    converted_by: UserRef | None
    converted_at: datetime | None


class RequisitionPage(Page[RequisitionSummary]):
    pass


class RequisitionLineInput(Body):
    description: T200
    account_code: T30
    project_code: T30 | None = None
    quantity_centi: CENTI
    unit: T50
    unit_price_minor: AMOUNT
    suggested_supplier_code: T50 | None = None


class RequisitionCreate(Body):
    company_id: ID
    needed_by: DAY | None = None
    description: T500 | None = None
    requisition_date: DAY | None = None
    lines: list[RequisitionLineInput]


class RequisitionUpdate(Body):
    needed_by: DAY | None = None
    description: T500 | None = None
    lines: list[RequisitionLineInput] | None = None


class RequisitionReject(Body):
    reason: REASON


class ConvertBody(Body):
    supplier_code: T50 | None = None
    order_date: DAY | None = None


__all__ = ["T100"]
