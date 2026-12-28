"""Timesheets: record, approve with disputed hours, reject, self-bill."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, OptionalId, RowId, Search
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import contractors as schemas
from app.schemas import payables
from app.schemas.documents import RejectBody
from app.services import timesheets as service

router = APIRouter(prefix="/timesheets", tags=["timesheets"])
Db = Depends(get_db)
Access = Depends(current_access)
Status = Annotated[
    Literal["submitted", "approved", "partially_approved", "rejected"] | None, Query()
]


@router.get(
    "",
    response_model=schemas.TimesheetPage,
    summary="List timesheets",
    description="Timesheets of one company (needs `contractors.read` there), newest submitted "
    "first. `search` matches the timesheet number, assignment number or contractor.",
    responses=PROTECTED,
)
def list_timesheets(
    company_id: CompanyId,
    status: Status = None,
    search: Search = None,
    assignment_id: OptionalId = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_timesheets(
        db, access, company_id, status, search, assignment_id, limit, offset
    )


@router.get(
    "/{timesheet_id}",
    response_model=schemas.Timesheet,
    summary="Get a timesheet",
    description="Weekly lines, submitted / approved / disputed hours (decimal strings with 2 dp "
    "and hundredths), the approved payable and disputed value, and the caller's actions.",
    responses=PROTECTED,
)
def get_timesheet(timesheet_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_timesheet(db, access, timesheet_id)


@router.get(
    "/{timesheet_id}/cost-flow",
    response_model=schemas.CostFlow,
    summary="Timesheet cost flow (hours to ledger and project cost)",
    description="Day 7, scenario B: the timesheet's hours and values, its self-billed invoice, "
    "the B-J1 journal, the Day 6 project actual-cost line it produced, the payment and the B-J2 "
    "journal, every step linked, with the reconciliation (approved hours x rate = self-bill total "
    "= the 5200 line = project actual cost = amount paid), `figures` named as the scenario-B "
    "`expected.figures` keys, and the disputed hours as a contingent liability, disclosed and "
    "not provided (IAS 37.86). Read-only: nothing is posted. Needs `contractors.read`.",
    responses=PROTECTED,
)
def get_cost_flow(timesheet_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.cost_flow(db, access, timesheet_id)


@router.post(
    "",
    response_model=schemas.Timesheet,
    status_code=201,
    summary="Record a timesheet",
    description="Needs `timesheets.record`. Records the hours the contractor submitted.",
    responses=WRITE,
)
def record_timesheet(
    body: schemas.TimesheetCreate, db: Session = Db, access: AccessContext = Access
):
    return service.record_timesheet(db, access, body)


@router.post(
    "/{timesheet_id}/approve",
    response_model=schemas.Timesheet,
    summary="Approve a timesheet (with disputed hours)",
    description="Only the assignment's named approver (403 `not_named_approver`), holding "
    "`timesheets.approve`, never the recorder (403 `segregation_of_duties`). Approved hours per "
    "line; disputed = submitted - approved, and a dispute reason is required when any are "
    "disputed (422 `dispute_reason_required`). Disputed hours never reach the ledger.",
    responses=WRITE,
)
def approve_timesheet(
    timesheet_id: RowId,
    body: schemas.TimesheetApprove,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.approve_timesheet(db, access, timesheet_id, body)


@router.post(
    "/{timesheet_id}/reject",
    response_model=schemas.Timesheet,
    summary="Reject a timesheet",
    description="Same people as approve. All hours are disputed; a reason is required.",
    responses=WRITE,
)
def reject_timesheet(
    timesheet_id: RowId, body: RejectBody, db: Session = Db, access: AccessContext = Access
):
    return service.reject_timesheet(db, access, timesheet_id, body.reason)


@router.post(
    "/{timesheet_id}/self-bill",
    response_model=payables.SupplierInvoice,
    status_code=201,
    summary="Create the self-billed invoice",
    description="Needs `ap.invoices.prepare`, and the caller must not be the timesheet approver. "
    "Creates the draft supplier invoice for the approved hours only; it then goes through the "
    "normal invoice approval and payment. One self-bill per timesheet.",
    responses=WRITE,
)
def self_bill(
    timesheet_id: RowId,
    body: schemas.SelfBillBody,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.self_bill(db, access, timesheet_id, body)
