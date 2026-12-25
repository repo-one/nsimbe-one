"""Purchase orders and goods receipts."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, OptionalId, RowId, Search
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import procurement as schemas
from app.schemas.documents import RejectBody
from app.services import procurement as service

router = APIRouter(tags=["procurement"])
Db = Depends(get_db)
Access = Depends(current_access)
Status = Annotated[
    Literal["draft", "pending_approval", "approved", "rejected", "cancelled", "closed"] | None,
    Query(),
]


@router.get(
    "/purchase-orders",
    response_model=schemas.PurchaseOrderPage,
    summary="List purchase orders",
    description="Purchase orders of one company, newest order date first. Needs `ap.read` or "
    "`procurement.grn.record` in that company. `search` matches number, supplier code or name.",
    responses=PROTECTED,
)
def list_purchase_orders(
    company_id: CompanyId,
    status: Status = None,
    search: Search = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_purchase_orders(db, access, company_id, status, search, limit, offset)


@router.get(
    "/purchase-orders/{po_id}",
    response_model=schemas.PurchaseOrder,
    summary="Get a purchase order",
    description="Lines with ordered, received, invoiced and open quantity and value, the goods "
    "receipts and the caller's actions.",
    responses=PROTECTED,
)
def get_purchase_order(po_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_purchase_order(db, access, po_id)


@router.post(
    "/purchase-orders",
    response_model=schemas.PurchaseOrder,
    status_code=201,
    summary="Create a draft purchase order",
    description="Needs `procurement.po.prepare`. The number is optional (`PO-UK-YYYY-NNNN`); "
    "blank means the next in the series. The currency is the supplier's.",
    responses=WRITE,
)
def create_purchase_order(body: schemas.PoCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_purchase_order(db, access, body)


@router.put(
    "/purchase-orders/{po_id}",
    response_model=schemas.PurchaseOrder,
    summary="Update a draft purchase order",
    description="Preparer only (403 `forbidden` otherwise); the order must be a draft.",
    responses=WRITE,
)
def update_purchase_order(
    po_id: RowId, body: schemas.PoUpdate, db: Session = Db, access: AccessContext = Access
):
    return service.update_purchase_order(db, access, po_id, body)


@router.post(
    "/purchase-orders/{po_id}/submit",
    response_model=schemas.PurchaseOrder,
    summary="Submit a purchase order for approval",
    description="Preparer only.",
    responses=WRITE,
)
def submit_purchase_order(po_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.submit_purchase_order(db, access, po_id)


@router.post(
    "/purchase-orders/{po_id}/approve",
    response_model=schemas.PurchaseOrder,
    summary="Approve a purchase order",
    description="Needs `procurement.po.approve`; the approver must differ from the preparer "
    "(403 `segregation_of_duties`).",
    responses=WRITE,
)
def approve_purchase_order(po_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.approve_purchase_order(db, access, po_id)


@router.post(
    "/purchase-orders/{po_id}/reject",
    response_model=schemas.PurchaseOrder,
    summary="Reject a purchase order",
    description="Approver only, never the preparer, with a reason.",
    responses=WRITE,
)
def reject_purchase_order(
    po_id: RowId, body: RejectBody, db: Session = Db, access: AccessContext = Access
):
    return service.reject_purchase_order(db, access, po_id, body.reason)


@router.post(
    "/purchase-orders/{po_id}/cancel",
    response_model=schemas.PurchaseOrder,
    summary="Cancel a purchase order",
    description="Preparer only. An approved order with goods receipts or live invoices cannot "
    "be cancelled (409 `po_in_use`).",
    responses=WRITE,
)
def cancel_purchase_order(po_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.cancel_purchase_order(db, access, po_id)


@router.post(
    "/purchase-orders/{po_id}/goods-receipts",
    response_model=schemas.GoodsReceipt,
    status_code=201,
    summary="Record a goods receipt",
    description="Needs `procurement.grn.record`. Only against an approved order; cumulative "
    "received quantity cannot exceed the ordered quantity (422 `over_receipt`).",
    responses=WRITE,
)
def record_goods_receipt(
    po_id: RowId,
    body: schemas.GoodsReceiptCreate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.record_goods_receipt(db, access, po_id, body)


@router.get(
    "/goods-receipts",
    response_model=schemas.GoodsReceiptPage,
    summary="List goods receipts",
    description="Goods receipts of one company, optionally for one purchase order. Needs "
    "`ap.read` or `procurement.grn.record` in that company.",
    responses=PROTECTED,
)
def list_goods_receipts(
    company_id: CompanyId,
    purchase_order_id: OptionalId = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_goods_receipts(db, access, company_id, purchase_order_id, limit, offset)
