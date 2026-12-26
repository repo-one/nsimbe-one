"""Bank reconciliations: sessions, matching, manual matches, proposals, adjustments, sign-off,
and the suspense register (Day 4)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, OptionalId, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import bank as schemas
from app.services import reconciliations as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
StatusQuery = Annotated[Literal["in_progress", "pending_signoff", "closed"] | None, Query()]
Reconciliation = schemas.Reconciliation
BLOCKED = (
    "409 `reconciliation_blocked` lists every reason in `reasons` ([{code, message, count, "
    "difference_minor?}]): a difference that is not nil, an open proposal, bank fee, unmatched "
    "bank item or currency mismatch, or an adjustment waiting for approval."
)


@router.get(
    "/reconciliations",
    response_model=schemas.Page[schemas.ReconciliationSummary],
    tags=["reconciliations"],
    summary="List bank reconciliations",
    description="Newest first, with the unreconciled difference (live while open, the snapshot "
    "once signed off) and the number of open exceptions. Needs `bank.read` in the company.",
    responses=PROTECTED,
)
def list_reconciliations(
    company_id: CompanyId,
    bank_account_id: OptionalId = None,
    status: StatusQuery = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_reconciliations(
        db, access, company_id, bank_account_id, status, limit, offset
    )


@router.post(
    "/reconciliations",
    response_model=Reconciliation,
    status_code=201,
    tags=["reconciliations"],
    summary="Start a reconciliation",
    description="Creates the reconciliation of an imported statement and runs matching R0-R5. "
    "Needs `bank.reconciliations.prepare`. One per statement (409 `reconciliation_exists`).",
    responses=WRITE,
)
def start_reconciliation(
    body: schemas.StartReconciliationInput, db: Session = Db, access: AccessContext = Access
):
    return service.start(db, access, body.statement_id)


@router.get(
    "/reconciliations/{reconciliation_id}",
    response_model=Reconciliation,
    tags=["reconciliations"],
    summary="Get a reconciliation",
    description="Figures (live from the ledger while open, the sign-off snapshot once closed), "
    "the account's matching rules, statement rows, candidate ledger lines (displayed reference, "
    "source document, `bank_ref`), matches, exceptions, adjustments with their journal lines, "
    "and the caller's `allowed_actions`. Needs `bank.read`.",
    responses=PROTECTED,
)
def get_reconciliation(reconciliation_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_reconciliation(db, access, reconciliation_id)


@router.post(
    "/reconciliations/{reconciliation_id}/run-matching",
    response_model=Reconciliation,
    tags=["reconciliations"],
    summary="Run matching again",
    description="Needs `bank.reconciliations.prepare`; the reconciliation must be `in_progress`. "
    "Keeps active matches and resolved exceptions and recomputes the open ones.",
    responses=WRITE,
)
def run_matching(reconciliation_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.run_matching(db, access, reconciliation_id)


@router.post(
    "/reconciliations/{reconciliation_id}/manual-matches",
    response_model=Reconciliation,
    status_code=201,
    tags=["reconciliations"],
    summary="Match statement rows to ledger lines by hand",
    description="Needs `bank.reconciliations.prepare`. One or more statement rows to one or more "
    "ledger lines of the account, both totals equal to the minor unit (422 `totals_differ`), "
    "reason 5-500 characters.",
    responses=WRITE,
)
def manual_match(
    reconciliation_id: RowId,
    body: schemas.ManualMatchInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.manual_match(db, access, reconciliation_id, body)


@router.post(
    "/reconciliations/{reconciliation_id}/matches/{match_id}/reverse",
    response_model=Reconciliation,
    tags=["reconciliations"],
    summary="Undo a match",
    description="Needs `bank.reconciliations.prepare`, a reason, and an open reconciliation. "
    "The match is kept for audit with status `reversed`. An adjustment match cannot be undone "
    "(409 `adjustment_match_not_reversible`).",
    responses=WRITE,
)
def reverse_match(
    reconciliation_id: RowId,
    match_id: RowId,
    body: schemas.ReasonInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.reverse_match(db, access, reconciliation_id, match_id, body.reason)


@router.post(
    "/reconciliations/{reconciliation_id}/exceptions/{exception_id}/confirm",
    response_model=Reconciliation,
    tags=["reconciliations"],
    summary="Confirm a proposed match",
    description="Needs `bank.reconciliations.prepare`. An open R2 `reference_mismatch` proposal "
    "becomes a manual match (rule `R2_confirmed`) with the reason.",
    responses=WRITE,
)
def confirm_proposal(
    reconciliation_id: RowId,
    exception_id: RowId,
    body: schemas.ReasonInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.confirm_proposal(db, access, reconciliation_id, exception_id, body.reason)


@router.post(
    "/reconciliations/{reconciliation_id}/exceptions/{exception_id}/reject",
    response_model=Reconciliation,
    tags=["reconciliations"],
    summary="Reject a proposed match",
    description="Needs `bank.reconciliations.prepare`. The proposal is resolved without a match; "
    "the row and the line return to R3-R5 and are not proposed together again.",
    responses=WRITE,
)
def reject_proposal(
    reconciliation_id: RowId,
    exception_id: RowId,
    body: schemas.ReasonInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.reject_proposal(db, access, reconciliation_id, exception_id, body.reason)


@router.post(
    "/reconciliations/{reconciliation_id}/adjustments",
    response_model=Reconciliation,
    status_code=201,
    tags=["reconciliations"],
    summary="Propose an adjustment journal",
    description="Needs `bank.reconciliations.prepare`. `bank_charges` (Dr 6500 / Cr bank GL) "
    "from all open bank fees, or `suspense` (Dr bank GL / Cr 2900 for a receipt) from all open "
    "unmatched bank items; GL date = statement period end. One pending per kind (409 "
    "`adjustment_pending`); nothing open (422 `nothing_to_adjust`).",
    responses=WRITE,
)
def propose_adjustment(
    reconciliation_id: RowId,
    body: schemas.AdjustmentInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.propose_adjustment(db, access, reconciliation_id, body.kind)


@router.post(
    "/reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/approve",
    response_model=Reconciliation,
    tags=["reconciliations"],
    summary="Approve an adjustment",
    description="Needs `bank.reconciliations.approve`, never the preparer (403 "
    "`segregation_of_duties`). Posts the journal through the ledger engine, matches each bank "
    "line to its statement row and opens a suspense item per unidentified row, in one "
    "transaction.",
    responses=WRITE,
)
def approve_adjustment(
    reconciliation_id: RowId,
    adjustment_id: RowId,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.approve_adjustment(db, access, reconciliation_id, adjustment_id)


@router.post(
    "/reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/reject",
    response_model=Reconciliation,
    tags=["reconciliations"],
    summary="Reject an adjustment",
    description="Needs `bank.reconciliations.approve`, never the preparer, with a reason. Its "
    "exceptions stay open.",
    responses=WRITE,
)
def reject_adjustment(
    reconciliation_id: RowId,
    adjustment_id: RowId,
    body: schemas.ReasonInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.reject_adjustment(db, access, reconciliation_id, adjustment_id, body.reason)


@router.post(
    "/reconciliations/{reconciliation_id}/submit",
    response_model=Reconciliation,
    tags=["reconciliations"],
    summary="Submit for sign-off",
    description=f"Needs `bank.reconciliations.prepare`. {BLOCKED}",
    responses=WRITE,
)
def submit(reconciliation_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.submit(db, access, reconciliation_id)


@router.post(
    "/reconciliations/{reconciliation_id}/sign-off",
    response_model=Reconciliation,
    tags=["reconciliations"],
    summary="Sign off a reconciliation",
    description="Needs `bank.reconciliations.approve` and a user who neither prepared nor "
    f"submitted it (403 `segregation_of_duties`). Snapshots the figures and closes it. {BLOCKED}",
    responses=WRITE,
)
def sign_off(reconciliation_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.sign_off(db, access, reconciliation_id)


@router.post(
    "/reconciliations/{reconciliation_id}/reject-signoff",
    response_model=Reconciliation,
    tags=["reconciliations"],
    summary="Reject a sign-off",
    description="Needs `bank.reconciliations.approve`, not the preparer or submitter, with a "
    "reason. The reconciliation returns to `in_progress`.",
    responses=WRITE,
)
def reject_signoff(
    reconciliation_id: RowId,
    body: schemas.ReasonInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.reject_signoff(db, access, reconciliation_id, body.reason)
