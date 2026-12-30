"""Compliance calendar (Day 9): list occurrences, complete one."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, OptionalDate, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import compliance as schemas
from app.services import compliance as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
StatusParam = Annotated[schemas.ComplianceStatus | None, Query()]


@router.get(
    "/compliance-calendar",
    response_model=schemas.CompliancePage,
    tags=["compliance"],
    summary="The compliance calendar of a company",
    description="Needs `compliance.read` in the company. Occurrences due from `date_from` to "
    "`date_to`, oldest first, with a status computed against the demo date: `completed`, "
    "`overdue` (open, due before the demo date), `due` (open, due within 7 days) or `upcoming`. "
    "The month-end close item is completed when its period is closed (read live) and cannot be "
    "completed by hand. Deadlines are illustrative, not legal advice.",
    responses=PROTECTED,
)
def list_calendar(
    company_id: CompanyId,
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    status: StatusParam = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_calendar(db, access, company_id, date_from, date_to, status)


@router.post(
    "/compliance-calendar/{item_id}/complete",
    response_model=schemas.ComplianceItem,
    tags=["compliance"],
    summary="Complete a compliance item with a reference or evidence",
    description="Needs `compliance.complete` in the item's company. A `reference` (for example a "
    "submission receipt number) and / or an `attachment_id` of the same company (404 otherwise); "
    "422 when neither is given. 409 `invalid_status` when already completed, "
    "`completed_by_period_close` for the month-end close item. Audited.",
    responses=WRITE,
)
def complete_item(
    item_id: RowId,
    body: schemas.ComplianceComplete,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.complete(db, access, item_id, body)
