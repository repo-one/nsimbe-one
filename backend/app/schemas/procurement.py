"""Purchase orders and goods receipts (quantities as decimal strings with 2 dp plus `*_centi`)."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.documents import (
    AMOUNT,
    CENTI,
    DAY,
    ID,
    T30,
    T50,
    T200,
    T500,
    Body,
    DimensionRef,
    UserRef,
)

PoStatus = Literal["draft", "pending_approval", "approved", "rejected", "cancelled", "closed"]
PoAction = Literal["edit", "submit", "approve", "reject", "cancel", "record_goods_receipt"]
Unit = Literal["tonne", "m3", "each", "hour", "day", "lot"]
SUPPLIER_CODE = Annotated[str, Field(pattern=r"^SUP-[A-Z]{2}-[A-Z0-9]{2,12}$")]
PROJECT_CODE = Annotated[str, Field(min_length=1, max_length=10)]
ACCOUNT_CODE = Annotated[str, Field(pattern=r"^[0-9]{4}$")]


class PoLine(BaseModel):
    id: int
    line_number: int
    description: str
    account: DimensionRef
    project: DimensionRef | None
    unit: str
    unit_price_minor: int
    ordered_quantity: str
    ordered_centi: int
    received_quantity: str
    received_centi: int
    invoiced_quantity: str
    invoiced_centi: int
    open_quantity: str
    open_centi: int
    ordered_minor: int
    received_minor: int
    invoiced_minor: int
    open_minor: int


class PoTotals(BaseModel):
    ordered_minor: int
    received_minor: int
    invoiced_minor: int
    open_minor: int


class GoodsReceiptLine(BaseModel):
    id: int
    purchase_order_line_id: int
    line_number: int
    description: str
    quantity_received: str
    quantity_received_centi: int


class GoodsReceipt(BaseModel):
    id: int
    company_id: int
    grn_number: str
    purchase_order_id: int
    po_number: str
    received_date: date
    received_by: UserRef
    delivery_reference: str | None
    notes: str | None
    created_at: datetime
    lines: list[GoodsReceiptLine]


class GoodsReceiptPage(BaseModel):
    items: list[GoodsReceipt]
    total: int


class PurchaseOrderSummary(BaseModel):
    id: int
    company_id: int
    po_number: str
    supplier: DimensionRef
    order_date: date
    expected_delivery_date: date | None
    currency_code: str
    description: str | None
    status: PoStatus
    total_minor: int
    open_minor: int
    prepared_by: UserRef
    approved_by: UserRef | None
    allowed_actions: list[PoAction]


class PurchaseOrder(PurchaseOrderSummary):
    lines: list[PoLine]
    totals: PoTotals
    goods_receipts: list[GoodsReceipt]
    prepared_at: datetime
    submitted_at: datetime | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None
    cancelled_at: datetime | None


class PurchaseOrderPage(BaseModel):
    items: list[PurchaseOrderSummary]
    total: int


class PoLineInput(Body):
    description: Annotated[T200, Field(min_length=1)]
    account_code: ACCOUNT_CODE
    project_code: PROJECT_CODE | None = None
    quantity_centi: CENTI
    unit: Unit
    unit_price_minor: AMOUNT


class PoCreate(Body):
    company_id: ID
    supplier_code: SUPPLIER_CODE
    order_date: DAY
    expected_delivery_date: DAY | None = None
    description: T500 | None = None
    number: T30 | None = None
    lines: Annotated[list[PoLineInput], Field(min_length=1, max_length=100)]


class PoUpdate(Body):
    """Replace the draft's content: omitted fields keep their value."""

    company_id: ID | None = None
    number: T30 | None = None
    supplier_code: SUPPLIER_CODE | None = None
    order_date: DAY | None = None
    expected_delivery_date: DAY | None = None
    description: T500 | None = None
    lines: Annotated[list[PoLineInput], Field(min_length=1, max_length=100)] | None = None


class GoodsReceiptLineInput(Body):
    purchase_order_line_id: ID | None = None
    line_number: Annotated[int, Field(ge=1, le=1000)] | None = None
    quantity_received_centi: CENTI


class GoodsReceiptCreate(Body):
    receipt_date: DAY
    number: T30 | None = None
    delivery_reference: T50 | None = None
    notes: T500 | None = None
    lines: Annotated[list[GoodsReceiptLineInput], Field(min_length=1, max_length=100)]
