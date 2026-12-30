"""Period close (Day 9): the live close page, close attempts and reopening."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import close as schemas
from app.schemas.gl import MAX_ID
from app.services import close as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
PeriodId = Annotated[int, Query(ge=1, le=MAX_ID, description="The financial period (required).")]


@router.get(
    "/period-close",
    response_model=schemas.ClosePage,
    tags=["period-close"],
    summary="The close page of a period: live control evaluation, attempts and sign-offs",
    description="Needs `controls.read` in the company. Runs every active close control of the "
    "company against the LIVE ledger now (a dry run: nothing is stored) and returns the stored "
    "attempts with their per-control results and the close / reopen sign-offs. `allowed_actions`: "
    "`attempt_close` (a `periods.close` holder, open period, every earlier period closed), "
    "`reopen` (a `periods.reopen` holder who did not close it; latest closed period only).",
    responses=PROTECTED,
)
def close_page(
    company_id: CompanyId,
    period_id: PeriodId,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.close_page(db, access, company_id, period_id)


@router.post(
    "/period-close/attempts",
    response_model=schemas.CloseAttemptResponse,
    status_code=201,
    tags=["period-close"],
    summary="Attempt to close a period",
    description="Needs `periods.close` in the company. Evaluates every close control against the "
    "ledger as it stands, stores the attempt (next attempt number) and one result per control "
    "with its measured values, and audits it. `result` is `blocked` (the period stays open and "
    "`attempt.failing_controls` lists the failing controls in register order) or `passed` (the "
    "period becomes `closed`, `closed_at` is set and a sign-off records who and when). 409 "
    "`period_already_closed`, `period_not_closable` (a future period), `earlier_period_open`; "
    "403 `approval_limit_exceeded` from the approval matrix. The close posts no journal.",
    responses=WRITE,
)
def attempt_close(
    body: schemas.CloseAttemptCreate, db: Session = Db, access: AccessContext = Access
):
    return service.attempt_close(db, access, body)


@router.get(
    "/period-close/attempts/{attempt_id}",
    response_model=schemas.AttemptDetail,
    tags=["period-close"],
    summary="One stored close attempt with its per-control results",
    description="Needs `controls.read` in the attempt's company. The measured values are those "
    "stored with that attempt (the evidence of that evaluation), not a balance read now.",
    responses=PROTECTED,
)
def get_attempt(attempt_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.attempt_detail(db, access, attempt_id)


@router.post(
    "/periods/{period_id}/reopen",
    response_model=schemas.ReopenResponse,
    tags=["period-close"],
    summary="Reopen the latest closed period",
    description="Needs `periods.reopen` in the period's company (FD, Group FD). `reason` (3-500 "
    "characters) is required. Only the company's latest closed period, never one before go-live, "
    "and never by the user who closed it (403 `segregation_of_duties`). Writes a `reopened` "
    "sign-off and audit rows; the attempt history is kept. 409 `period_not_closed`, "
    "`not_latest_closed_period`, `period_before_go_live`.",
    responses=WRITE,
)
def reopen_period(
    period_id: RowId,
    body: schemas.ReopenBody,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.reopen(db, access, period_id, body.reason)
