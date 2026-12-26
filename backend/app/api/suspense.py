"""The suspense register and balance sheet reconciliations (Day 4)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import bank as schemas
from app.schemas.gl import MAX_ID
from app.services import bsr as bsr_service
from app.services import suspense as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
StatusQuery = Annotated[Literal["open", "pending_clearance", "cleared"] | None, Query()]
PeriodId = Annotated[int, Query(ge=1, le=MAX_ID, description="Financial period (required).")]


@router.get(
    "/suspense-items",
    response_model=schemas.Page[schemas.SuspenseItem],
    tags=["suspense"],
    summary="List suspense items",
    description="Oldest first, with the age in days at the demo date. Needs `bank.read` in the "
    "company.",
    responses=PROTECTED,
)
def list_suspense_items(
    company_id: CompanyId,
    status: StatusQuery = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_items(db, access, company_id, status, limit, offset)


@router.get(
    "/suspense-items/{item_id}",
    response_model=schemas.SuspenseItem,
    tags=["suspense"],
    summary="Get a suspense item",
    description="Needs `bank.read`.",
    responses=PROTECTED,
)
def get_suspense_item(item_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_item(db, access, item_id)


@router.post(
    "/suspense-items/{item_id}/clearance",
    response_model=schemas.SuspenseItem,
    tags=["suspense"],
    summary="Prepare the clearance of a suspense item",
    description="Needs `bank.reconciliations.prepare`. Names the target account (any active "
    "account except the suspense account and bank accounts; a counterparty for a control "
    "account), the GL date (an open period, not before the item opened) and a reason of 5-500 "
    "characters; the item becomes `pending_clearance` and waits for a second user.",
    responses=WRITE,
)
def prepare_clearance(
    item_id: RowId,
    body: schemas.ClearanceInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.prepare_clearance(db, access, item_id, body)


@router.post(
    "/suspense-items/{item_id}/clearance/approve",
    response_model=schemas.SuspenseItem,
    tags=["suspense"],
    summary="Approve a suspense clearance",
    description="Needs `bank.reconciliations.approve`, never the preparer (403 "
    "`segregation_of_duties`). Posts the `suspense_clearance` journal.",
    responses=WRITE,
)
def approve_clearance(item_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.approve_clearance(db, access, item_id)


@router.post(
    "/suspense-items/{item_id}/clearance/reject",
    response_model=schemas.SuspenseItem,
    tags=["suspense"],
    summary="Reject a suspense clearance",
    description="Needs `bank.reconciliations.approve`, never the preparer, with a reason. The "
    "item returns to `open`.",
    responses=WRITE,
)
def reject_clearance(
    item_id: RowId,
    body: schemas.ReasonInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.reject_clearance(db, access, item_id, body.reason)


# --- balance sheet reconciliations ----------------------------------------------------------


@router.get(
    "/balance-sheet-reconciliations",
    response_model=schemas.BsrOverview,
    tags=["balance-sheet-reconciliations"],
    summary="Balance sheet reconciliation overview",
    description="Every asset, liability and equity account of the company with its GL balance "
    "at the period end (signed, debit +), the source of its support (closed bank "
    "reconciliation, sub-ledger, suspense register or a manual figure), the supporting balance, "
    "the difference and the latest reconciliation. Needs `bank.read`, "
    "`gl.account_recs.prepare` or `gl.account_recs.review` in the company.",
    responses=PROTECTED,
)
def bsr_overview(
    company_id: CompanyId,
    period_id: PeriodId,
    db: Session = Db,
    access: AccessContext = Access,
):
    return bsr_service.overview(db, access, company_id, period_id)


@router.post(
    "/balance-sheet-reconciliations",
    response_model=schemas.BsrReconciliation,
    status_code=201,
    tags=["balance-sheet-reconciliations"],
    summary="Prepare a balance sheet reconciliation",
    description="Needs `gl.account_recs.prepare`. The supporting balance comes from the "
    "account's source; only a manual account takes `supporting_balance_minor` (422 "
    "`supporting_balance_required` / `supporting_balance_not_editable`) and then needs an "
    "explanation of 5-1000 characters. One live reconciliation per account and period (409 "
    "`reconciliation_exists`).",
    responses=WRITE,
)
def prepare_bsr(body: schemas.BsrPrepareInput, db: Session = Db, access: AccessContext = Access):
    return bsr_service.prepare(db, access, body)


@router.post(
    "/balance-sheet-reconciliations/{record_id}/review",
    response_model=schemas.BsrReconciliation,
    tags=["balance-sheet-reconciliations"],
    summary="Review a balance sheet reconciliation",
    description="Needs `gl.account_recs.review`, never the preparer (403 "
    "`segregation_of_duties`). Refused unless the difference is nil (409 "
    "`difference_not_zero`) and the balances still agree (409 `balances_changed`).",
    responses=WRITE,
)
def review_bsr(record_id: RowId, db: Session = Db, access: AccessContext = Access):
    return bsr_service.review(db, access, record_id)


@router.post(
    "/balance-sheet-reconciliations/{record_id}/reject",
    response_model=schemas.BsrReconciliation,
    tags=["balance-sheet-reconciliations"],
    summary="Reject a balance sheet reconciliation",
    description="Needs `gl.account_recs.review`, never the preparer, with a reason. A new one "
    "may then be prepared.",
    responses=WRITE,
)
def reject_bsr(
    record_id: RowId,
    body: schemas.ReasonInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return bsr_service.reject(db, access, record_id, body.reason)
