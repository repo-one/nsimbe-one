"""Purchase requisitions (Day 7): raise, approve and convert into a Day 3 draft purchase order."""

from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import procurement as po_schemas
from app.schemas import requisitions as schemas
from app.schemas.documents import RejectBody
from app.services import requisitions as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
StatusFilter = Annotated[
    Literal["draft", "pending_approval", "approved", "rejected", "converted", "cancelled"] | None,
    Query(),
]


@router.get(
    "/purchase-requisitions",
    response_model=schemas.RequisitionPage,
    tags=["requisitions"],
    summary="List purchase requisitions",
    description="Newest first, `{items, total}`. The requester sees their own; holders of "
    "`procurement.requisitions.approve`, `procurement.po.prepare` or `ap.read` see every "
    "requisition of the company. `mine=true` lists only the caller's own.",
    responses=PROTECTED,
)
def list_requisitions(
    company_id: CompanyId,
    mine: Annotated[bool, Query()] = False,
    status: StatusFilter = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_requisitions(db, access, company_id, mine, status, limit, offset)


@router.post(
    "/purchase-requisitions",
    response_model=schemas.Requisition,
    status_code=201,
    tags=["requisitions"],
    summary="Raise a purchase requisition",
    description="A draft `REQ-{CC}-{YYYY}-{NNNN}`. Needs `procurement.requisitions.create`. "
    "Lines (description, expense account, optional project, quantity in hundredths, unit, unit "
    "price, suggested supplier) are validated as purchase order lines. A requisition posts "
    "nothing and is not a commitment.",
    responses=WRITE,
)
def create_requisition(
    body: schemas.RequisitionCreate, db: Session = Db, access: AccessContext = Access
):
    return service.create_requisition(db, access, body)


@router.get(
    "/purchase-requisitions/{requisition_id}",
    response_model=schemas.Requisition,
    tags=["requisitions"],
    summary="Get a purchase requisition",
    description="Lines, approval trail and the converted purchase order link. A requisition the "
    "caller may not see is 404.",
    responses=PROTECTED,
)
def get_requisition(requisition_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_requisition(db, access, requisition_id)


@router.put(
    "/purchase-requisitions/{requisition_id}",
    response_model=schemas.Requisition,
    tags=["requisitions"],
    summary="Edit a purchase requisition",
    description="The requester changes a draft (needed by, description, lines).",
    responses=WRITE,
)
def update_requisition(
    requisition_id: RowId,
    body: schemas.RequisitionUpdate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_requisition(db, access, requisition_id, body)


@router.post(
    "/purchase-requisitions/{requisition_id}/submit",
    response_model=schemas.Requisition,
    tags=["requisitions"],
    summary="Submit a purchase requisition",
    description="The requester sends a draft with at least one line for approval.",
    responses=WRITE,
)
def submit_requisition(requisition_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.submit_requisition(db, access, requisition_id)


@router.post(
    "/purchase-requisitions/{requisition_id}/approve",
    response_model=schemas.Requisition,
    tags=["requisitions"],
    summary="Approve a purchase requisition",
    description="Needs `procurement.requisitions.approve` (a budget holder), never the "
    "requester (403 `segregation_of_duties`). Posts nothing.",
    responses=WRITE,
)
def approve_requisition(requisition_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.approve_requisition(db, access, requisition_id)


@router.post(
    "/purchase-requisitions/{requisition_id}/reject",
    response_model=schemas.Requisition,
    tags=["requisitions"],
    summary="Reject a purchase requisition",
    description="Same people as approve, with a reason.",
    responses=WRITE,
)
def reject_requisition(
    requisition_id: RowId, body: RejectBody, db: Session = Db, access: AccessContext = Access
):
    return service.reject_requisition(db, access, requisition_id, body.reason)


@router.post(
    "/purchase-requisitions/{requisition_id}/convert",
    response_model=po_schemas.PurchaseOrder,
    status_code=201,
    tags=["requisitions"],
    summary="Convert a requisition into a draft purchase order",
    description="Needs `procurement.po.prepare`. An approved requisition becomes ONE Day 3 draft "
    "purchase order (the caller is its preparer) which then follows the Day 3 workflow "
    "unchanged. The supplier is `supplier_code`, else the one suggested on every line (422 "
    "`supplier_required`); a supplier in another currency is 422 `currency_mismatch`. The "
    "requisition becomes `converted`.",
    responses=WRITE,
)
def convert_requisition(
    requisition_id: RowId,
    body: Annotated[schemas.ConvertBody | None, Body()] = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.convert_requisition(db, access, requisition_id, body or schemas.ConvertBody())
