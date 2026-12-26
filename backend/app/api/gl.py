from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.errors import FORBIDDEN, NOT_FOUND, UNAUTHENTICATED
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access, require_permission
from app.schemas import gl as schemas
from app.schemas.common import ErrorResponse
from app.services import gl as service
from app.services.errors import ApiError, forbidden
from app.services.settings import get_demo_date

router = APIRouter()
_PROTECTED = {**UNAUTHENTICATED, **FORBIDDEN}
_CONFLICT = {409: {"model": ErrorResponse, "description": "Wrong status for this action."}}
_REJECTED = {
    422: {
        "model": schemas.JournalRejectedResponse,
        "description": (
            "Validation failed: code `journal_rejected` with reasons, imbalance_minor and the "
            "recorded rejected journal (null when nothing was saved), or a structural error."
        ),
    }
}

CompanyId = Annotated[int, Query(ge=1, le=schemas.MAX_ID)]
JournalId = Annotated[int, Path(ge=1, le=schemas.MAX_ID)]
OptionalDate = Annotated[date | None, Query(ge=schemas.MIN_DATE, le=schemas.MAX_DATE)]

ACCOUNTS_READ = Depends(require_permission(service.READ_ACCOUNTS))
PROJECTS_READ = Depends(require_permission(service.READ_PROJECTS))
JOURNALS_READ = Depends(require_permission(service.READ_JOURNALS))


def _require_any_permission(*codes: str):
    """401 without a session, 403 unless the caller holds one of `codes` somewhere.

    Manual and opening-balance journals need different permission codes; which one applies depends
    on the journal's source, so the exact per-company check happens in the service.
    """

    def dependency(access: AccessContext = Depends(current_access)) -> AccessContext:
        if not access.permissions.intersection(codes):
            raise forbidden()
        return access

    return dependency


JOURNALS_PREPARE = Depends(_require_any_permission(service.PREPARE, service.OB_PREPARE))
JOURNALS_APPROVE = Depends(_require_any_permission(service.APPROVE, service.OB_APPROVE))
JOURNALS_POST = Depends(_require_any_permission(service.POST, service.OB_APPROVE))
JOURNALS_REVERSE = Depends(require_permission(service.PREPARE))
LEDGER_READ = Depends(require_permission(service.READ_LEDGER))


@router.get(
    "/accounts",
    response_model=list[schemas.Account],
    tags=["general-ledger"],
    summary="List the chart of accounts",
    description="Group-wide chart by code; inactive accounts only with `include_inactive=true`.",
    responses=_PROTECTED,
)
def list_accounts(
    include_inactive: Annotated[bool, Query()] = False,
    db: Session = Depends(get_db),
    _access: AccessContext = ACCOUNTS_READ,
) -> list[schemas.Account]:
    return service.list_accounts(db, include_inactive)


@router.get(
    "/projects",
    response_model=list[schemas.ProjectRef],
    tags=["general-ledger"],
    summary="List a company's projects",
    description="Projects of one accessible company (required), by code.",
    responses={**_PROTECTED, **NOT_FOUND},
)
def list_projects(
    company_id: CompanyId,
    db: Session = Depends(get_db),
    access: AccessContext = PROJECTS_READ,
) -> list[schemas.ProjectRef]:
    return service.list_projects(db, access, company_id)


@router.get(
    "/journals",
    response_model=list[schemas.JournalSummary],
    tags=["journals"],
    summary="List journals",
    description=(
        "Journals of one company (required), newest GL date first. Needs `gl.journals.read` "
        "in that company."
    ),
    responses={**_PROTECTED, **NOT_FOUND},
)
def list_journals(
    company_id: CompanyId,
    status: Annotated[schemas.JournalStatus | None, Query()] = None,
    fiscal_year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
    db: Session = Depends(get_db),
    access: AccessContext = JOURNALS_READ,
) -> list[schemas.JournalSummary]:
    return service.list_journals(db, access, company_id, status, fiscal_year)


@router.get(
    "/journals/{journal_id}",
    response_model=schemas.Journal,
    tags=["journals"],
    summary="Get a journal",
    description="One journal with lines, rejection reasons and the caller's `allowed_actions`.",
    responses={**_PROTECTED, **NOT_FOUND},
)
def get_journal(
    journal_id: JournalId,
    db: Session = Depends(get_db),
    access: AccessContext = JOURNALS_READ,
) -> schemas.Journal:
    return service.get_journal(db, access, journal_id)


@router.post(
    "/journals",
    response_model=schemas.Journal,
    status_code=201,
    tags=["journals"],
    summary="Create a draft journal",
    description=(
        "Needs `gl.journals.prepare` in the journal's company (an `opening_balance` journal "
        "needs `gl.opening_balances.prepare` instead). Structural errors save nothing."
    ),
    responses={**_PROTECTED, **NOT_FOUND, **_REJECTED},
)
def create_journal(
    body: schemas.JournalInput,
    db: Session = Depends(get_db),
    access: AccessContext = JOURNALS_PREPARE,
) -> schemas.Journal:
    return service.create_journal(db, access, body)


@router.put(
    "/journals/{journal_id}",
    response_model=schemas.Journal,
    tags=["journals"],
    summary="Replace a draft journal",
    description="Preparer only; the journal must be a draft (409 `invalid_status` otherwise).",
    responses={**_PROTECTED, **NOT_FOUND, **_CONFLICT, **_REJECTED},
)
def update_journal(
    journal_id: JournalId,
    body: schemas.JournalInput,
    db: Session = Depends(get_db),
    access: AccessContext = JOURNALS_PREPARE,
) -> schemas.Journal:
    return service.update_journal(db, access, journal_id, body)


@router.post(
    "/journals/{journal_id}/submit",
    response_model=schemas.Journal,
    tags=["journals"],
    summary="Submit a draft for approval",
    description=(
        "Preparer only. A valid journal becomes `pending_approval` and is numbered; an invalid "
        "one is saved as `rejected` and returns 422 `journal_rejected`."
    ),
    responses={**_PROTECTED, **NOT_FOUND, **_CONFLICT, **_REJECTED},
)
def submit_journal(
    journal_id: JournalId,
    db: Session = Depends(get_db),
    access: AccessContext = JOURNALS_PREPARE,
) -> schemas.Journal:
    return service.submit_journal(db, access, journal_id)


@router.post(
    "/journals/{journal_id}/approve",
    response_model=schemas.Journal,
    tags=["journals"],
    summary="Approve a journal",
    description=(
        "Needs `gl.journals.approve` in the company (`gl.opening_balances.approve` for an "
        "opening-balance journal); the approver must differ from the preparer "
        "(403 `segregation_of_duties`). The journal is re-validated; a failure rejects it."
    ),
    responses={**_PROTECTED, **NOT_FOUND, **_CONFLICT, **_REJECTED},
)
def approve_journal(
    journal_id: JournalId,
    db: Session = Depends(get_db),
    access: AccessContext = JOURNALS_APPROVE,
) -> schemas.Journal:
    return service.approve_journal(db, access, journal_id)


@router.post(
    "/journals/{journal_id}/reject",
    response_model=schemas.Journal,
    tags=["journals"],
    summary="Reject a journal awaiting approval",
    description="Approver only (not the preparer), with a reason of 3 to 500 characters.",
    responses={**_PROTECTED, **NOT_FOUND, **_CONFLICT},
)
def reject_journal(
    journal_id: JournalId,
    body: schemas.RejectInput,
    db: Session = Depends(get_db),
    access: AccessContext = JOURNALS_APPROVE,
) -> schemas.Journal:
    return service.reject_journal(db, access, journal_id, body.reason)


@router.post(
    "/journals/{journal_id}/post",
    response_model=schemas.Journal,
    tags=["journals"],
    summary="Post an approved journal",
    description=(
        "Creates the immutable ledger entries. 409 `period_not_open` if the period closed since "
        "approval; the journal stays approved."
    ),
    responses={**_PROTECTED, **NOT_FOUND, **_CONFLICT},
)
def post_journal(
    journal_id: JournalId,
    db: Session = Depends(get_db),
    access: AccessContext = JOURNALS_POST,
) -> schemas.Journal:
    return service.post_journal(db, access, journal_id)


@router.post(
    "/journals/{journal_id}/reverse",
    response_model=schemas.Journal,
    status_code=201,
    tags=["journals"],
    summary="Reverse a posted journal",
    description=(
        "Creates the reversal journal (sides swapped) in `pending_approval`. 409 "
        "`already_reversed`, `cannot_reverse_reversal` or `subledger_journal` (sub-ledger, "
        "opening-balance and bank journals are corrected through their own process); invalid -> "
        "422, nothing saved."
    ),
    responses={**_PROTECTED, **NOT_FOUND, **_CONFLICT, **_REJECTED},
)
def reverse_journal(
    journal_id: JournalId,
    body: schemas.ReverseInput,
    db: Session = Depends(get_db),
    access: AccessContext = JOURNALS_REVERSE,
) -> schemas.Journal:
    return service.reverse_journal(db, access, journal_id, body.gl_date, body.reason)


@router.get(
    "/ledger",
    response_model=schemas.AccountLedger,
    tags=["general-ledger"],
    summary="Account ledger",
    description=(
        "Posted entries of one account with opening, running and closing balance (signed, "
        "debit positive). Needs `gl.ledger.read` in the company."
    ),
    responses={**_PROTECTED, **NOT_FOUND},
)
def get_ledger(
    company_id: CompanyId,
    account_code: Annotated[str, Query(pattern=r"^[0-9]{4}$")],
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    db: Session = Depends(get_db),
    access: AccessContext = LEDGER_READ,
) -> schemas.AccountLedger:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise ApiError(422, "invalid_date_range", "date_from must not be after date_to.")
    return service.account_ledger(db, access, company_id, account_code, date_from, date_to)


@router.get(
    "/trial-balance",
    response_model=schemas.TrialBalance,
    tags=["general-ledger"],
    summary="Trial balance",
    description=(
        "Balances from posted ledger entries as at a date (default: the demo date). Zero "
        "balances omitted unless `include_zero=true`. Needs `gl.ledger.read` in the company."
    ),
    responses={**_PROTECTED, **NOT_FOUND},
)
def get_trial_balance(
    company_id: CompanyId,
    as_at: OptionalDate = None,
    include_zero: Annotated[bool, Query()] = False,
    db: Session = Depends(get_db),
    access: AccessContext = LEDGER_READ,
) -> schemas.TrialBalance:
    return service.trial_balance(db, access, company_id, as_at or get_demo_date(db), include_zero)
