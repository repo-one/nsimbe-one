"""Audit findings (Day 9): raise, respond with actions, complete, remediate, close."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, OptionalId, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import findings as schemas
from app.services import findings as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
StatusParam = Annotated[schemas.FindingStatus | None, Query()]
SeverityParam = Annotated[schemas.Severity | None, Query()]
Flow = (
    " Status flow: open, responded (the owner, with at least one action), remediated (every "
    "action done), closed (the auditor, not the owner; then frozen)."
)


@router.get(
    "/audit-findings",
    response_model=schemas.FindingPage,
    tags=["findings"],
    summary="Audit findings of a company",
    description="Needs `findings.read` in the company. Newest first; filter by status, severity, "
    "owner, or `overdue` (an open action due before the demo date)." + Flow,
    responses=PROTECTED,
)
def list_findings(
    company_id: CompanyId,
    status: StatusParam = None,
    severity: SeverityParam = None,
    owner_user_id: OptionalId = None,
    overdue: Annotated[bool, Query(description="Only findings with an overdue action.")] = False,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_findings(db, access, company_id, status, severity, owner_user_id, overdue)


@router.post(
    "/audit-findings",
    response_model=schemas.FindingDetail,
    status_code=201,
    tags=["findings"],
    summary="Raise an audit finding",
    description="Needs `findings.raise` in the company (the auditor). Optionally linked to a "
    "control, a control test and / or a close attempt of the same company (404 otherwise). The "
    "owner must be an active user who holds `findings.respond` in the company (422 "
    "`invalid_owner`: an auditor can never own a finding) and is not the auditor raising it. "
    "Reference `AF-<entity>-<year>-<nnn>`. Audited." + Flow,
    responses=WRITE,
)
def raise_finding(body: schemas.FindingCreate, db: Session = Db, access: AccessContext = Access):
    return service.raise_finding(db, access, body)


@router.get(
    "/audit-findings/{finding_id}",
    response_model=schemas.FindingDetail,
    tags=["findings"],
    summary="One finding with its actions, evidence and closing comment",
    description="Needs `findings.read` in the finding's company. Each action and the finding "
    "carry `allowed_actions` (`add_action`, `respond`, `remediate`, `add_evidence`, `close`, "
    "`complete`) - what the server would accept from you now." + Flow,
    responses=PROTECTED,
)
def get_finding(finding_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_finding(db, access, finding_id)


@router.post(
    "/audit-findings/{finding_id}/actions",
    response_model=schemas.FindingDetail,
    status_code=201,
    tags=["findings"],
    summary="Add a remediation action",
    description="Needs `findings.respond`, and only the finding's owner adds actions (403). The "
    "action owner must hold `findings.respond` in the company (422 `invalid_owner`). Open or "
    "responded findings only (409 `invalid_status`). Audited.",
    responses=WRITE,
)
def add_action(
    finding_id: RowId,
    body: schemas.ActionCreate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.add_action(db, access, finding_id, body)


@router.post(
    "/audit-actions/{action_id}/complete",
    response_model=schemas.FindingDetail,
    tags=["findings"],
    summary="Complete an action",
    description="Needs `findings.respond`; the action's owner or the finding's owner (403 "
    "otherwise). A completion `note` is required; an evidence attachment of the same company is "
    "optional. 409 `invalid_status` once done or when the finding is remediated or closed. "
    "Audited.",
    responses=WRITE,
)
def complete_action(
    action_id: RowId,
    body: schemas.ActionComplete,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.complete_action(db, access, action_id, body)


@router.post(
    "/audit-findings/{finding_id}/evidence",
    response_model=schemas.FindingDetail,
    status_code=201,
    tags=["findings"],
    summary="Attach evidence to a finding or one of its actions",
    description="Needs `findings.respond`; the finding's owner or one of its action owners. The "
    "attachment must belong to the same company (404 otherwise). Not once the finding is closed "
    "(409). Audited.",
    responses=WRITE,
)
def add_evidence(
    finding_id: RowId,
    body: schemas.FindingEvidenceCreate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.add_evidence(db, access, finding_id, body)


@router.post(
    "/audit-findings/{finding_id}/respond",
    response_model=schemas.FindingDetail,
    tags=["findings"],
    summary="Respond to an open finding",
    description="Needs `findings.respond`; the finding's owner only. Needs at least one action "
    "(422 `actions_required`). Open to responded (409 `invalid_status` otherwise). Audited.",
    responses=WRITE,
)
def respond(finding_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.respond(db, access, finding_id)


@router.post(
    "/audit-findings/{finding_id}/remediate",
    response_model=schemas.FindingDetail,
    tags=["findings"],
    summary="Declare a finding remediated",
    description="Needs `findings.respond`; the finding's owner only. Every action must be done "
    "(409 `actions_open`). Responded to remediated. Audited.",
    responses=WRITE,
)
def remediate(finding_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.remediate(db, access, finding_id)


@router.post(
    "/audit-findings/{finding_id}/close",
    response_model=schemas.FindingDetail,
    tags=["findings"],
    summary="Verify and close a remediated finding",
    description="Needs `findings.close` (the auditor). A closing `comment` is required; an "
    "evidence attachment (for example the close attempt that shows the fix) is optional. The "
    "closer is not the owner (403 `segregation_of_duties`; the database refuses it too). "
    "Remediated to closed (409 `invalid_status`); a closed finding is frozen. Audited.",
    responses=WRITE,
)
def close_finding(
    finding_id: RowId,
    body: schemas.FindingClose,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.close(db, access, finding_id, body)
