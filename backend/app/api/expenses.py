"""Expenses (Day 7): categories, claims, reimbursement batches and the 2240 balances."""

from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import expenses as schemas
from app.schemas.documents import DAY, RejectBody
from app.services import expenses as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
AsAt = Annotated[
    DAY | None,
    Query(description="Balances as at this date, YYYY-MM-DD only (default: the demo date)."),
]
ClaimStatusFilter = Annotated[
    Literal["draft", "submitted", "manager_approved", "approved", "rejected", "paid"] | None,
    Query(),
]
BatchStatusFilter = Annotated[Literal["pending_approval", "approved", "rejected"] | None, Query()]
POLICY = "Policy limits and the mileage rate are illustrative, not company policy."


@router.get(
    "/expense-categories",
    response_model=schemas.CategoryPage,
    tags=["expenses"],
    summary="List expense categories",
    description=f"Categories of the company with their GL account, limit and mileage rate. "
    f"{POLICY} Needs `expenses.claim` or `expenses.read`.",
    responses=PROTECTED,
)
def list_categories(company_id: CompanyId, db: Session = Db, access: AccessContext = Access):
    return service.list_categories(db, access, company_id)


@router.get(
    "/expense-claims",
    response_model=schemas.ClaimPage,
    tags=["expenses"],
    summary="List expense claims",
    description="Newest first, `{items, total}`. `mine=true` lists the caller's own claims. "
    "Holders of `expenses.read` see every claim of the company; anyone else sees only their own "
    "claims and those of the people they manage (an EMPLOYEE sees only their own).",
    responses=PROTECTED,
)
def list_claims(
    company_id: CompanyId,
    mine: Annotated[bool, Query()] = False,
    status: ClaimStatusFilter = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_claims(db, access, company_id, mine, status, limit, offset)


@router.post(
    "/expense-claims",
    response_model=schemas.Claim,
    status_code=201,
    tags=["expenses"],
    summary="Create an expense claim",
    description="A draft `EXP-{CC}-{YYYY}-{NNNN}`. Needs `expenses.claim`; the claimant is the "
    "caller's own employee record in the company, or `employee_id` for HR creating on behalf "
    "(needs `workforce.employees.manage`). Lines: date, category, description, amount (or miles "
    "on a mileage category: miles x the category's illustrative rate), optional project and cost "
    "centre (default the employee's), receipt reference (text only, no image storage). A line "
    "over its illustrative policy limit needs a `justification` (422 `justification_required`). "
    f"Amounts are in the company's currency. {POLICY}",
    responses=WRITE,
)
def create_claim(body: schemas.ClaimCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_claim(db, access, body)


@router.get(
    "/expense-claims/{claim_id}",
    response_model=schemas.Claim,
    tags=["expenses"],
    summary="Get an expense claim",
    description="Lines with policy flags, the approval history, the journal link and, once "
    "approved, the project actual-cost lines the journal produced. A claim the caller may not see "
    "is 404.",
    responses=PROTECTED,
)
def get_claim(claim_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_claim(db, access, claim_id)


@router.put(
    "/expense-claims/{claim_id}",
    response_model=schemas.Claim,
    tags=["expenses"],
    summary="Edit an expense claim",
    description="The claimant (or whoever created it) changes the purpose and/or replaces the "
    "lines of a draft. Editing a REJECTED claim reopens it to draft first so it can be corrected "
    "and resubmitted.",
    responses=WRITE,
)
def update_claim(
    claim_id: RowId, body: schemas.ClaimUpdate, db: Session = Db, access: AccessContext = Access
):
    return service.update_claim(db, access, claim_id, body)


@router.post(
    "/expense-claims/{claim_id}/submit",
    response_model=schemas.Claim,
    tags=["expenses"],
    summary="Submit an expense claim",
    description="`draft` to `submitted`. Needs at least one line, every over-limit line "
    "justified and a line manager with a user account (422 `no_manager_approver`).",
    responses=WRITE,
)
def submit_claim(claim_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.submit_claim(db, access, claim_id)


@router.post(
    "/expense-claims/{claim_id}/manager-approve",
    response_model=schemas.Claim,
    tags=["expenses"],
    summary="Manager approval of a claim",
    description="`submitted` to `manager_approved`, by the claimant's line manager's user (also "
    "judged by `expenses.manager.approve`), never the claimant (403 `segregation_of_duties`).",
    responses=WRITE,
)
def manager_approve(claim_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.manager_approve(db, access, claim_id)


@router.post(
    "/expense-claims/{claim_id}/finance-approve",
    response_model=schemas.Claim,
    tags=["expenses"],
    summary="Finance approval of a claim (posts it)",
    description="`manager_approved` to `approved`, POSTING Dr the category expense account per "
    "line (project and cost centre on the line) / Cr 2240 Employee expenses payable "
    "(counterparty the employee). Needs `expenses.finance.approve`; not the claimant and not the "
    "manager approver (403 `segregation_of_duties`). The GL date defaults to the claim's latest "
    "line date (`gl_date` in the optional body overrides it) and must be in an open period (409 "
    "`period_not_open`).",
    responses=WRITE,
)
def finance_approve(
    claim_id: RowId,
    body: Annotated[schemas.FinanceApproveBody | None, Body()] = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.finance_approve(db, access, claim_id, body)


@router.post(
    "/expense-claims/{claim_id}/reject",
    response_model=schemas.Claim,
    tags=["expenses"],
    summary="Reject an expense claim",
    description="At `stage` `manager` (a submitted claim) or `finance` (a manager-approved one) "
    "with a reason, by the same people who may approve at that stage. Nothing is posted.",
    responses=WRITE,
)
def reject_claim(
    claim_id: RowId, body: schemas.ClaimReject, db: Session = Db, access: AccessContext = Access
):
    return service.reject_claim(db, access, claim_id, body)


@router.get(
    "/expense-reimbursements",
    response_model=schemas.BatchPage,
    tags=["expenses"],
    summary="List reimbursement batches",
    description="Batches of the company, newest payment date first, plus `unpaid_claims` "
    "(approved claims in no batch). Needs `expenses.read` (or the reimbursement permissions).",
    responses=PROTECTED,
)
def list_batches(
    company_id: CompanyId,
    status: BatchStatusFilter = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_batches(db, access, company_id, status, limit, offset)


@router.post(
    "/expense-reimbursements",
    response_model=schemas.Batch,
    status_code=201,
    tags=["expenses"],
    summary="Prepare a reimbursement batch",
    description="Needs `expenses.reimburse.prepare`. Approved, unpaid claims (all of them, or "
    "`claim_ids`) paid from one bank account (`bank_account_id` or `bank_account_code`) on "
    "`payment_date`. Status `pending_approval`; nothing is posted yet.",
    responses=WRITE,
)
def create_batch(body: schemas.BatchCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_batch(db, access, body)


@router.get(
    "/expense-reimbursements/{batch_id}",
    response_model=schemas.Batch,
    tags=["expenses"],
    summary="Get a reimbursement batch",
    description="The batch with its claims, bank account, audit and journal link.",
    responses=PROTECTED,
)
def get_batch(batch_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_batch(db, access, batch_id)


@router.post(
    "/expense-reimbursements/{batch_id}/approve",
    response_model=schemas.Batch,
    tags=["expenses"],
    summary="Approve a reimbursement batch (posts the payment)",
    description="Needs `expenses.reimburse.approve`, never the preparer or a claimant in the "
    "batch (403 `segregation_of_duties`). Posts Dr 2240 (employee) per claim / Cr the bank GL "
    "account on the payment date (409 `period_not_open`) and marks the claims paid.",
    responses=WRITE,
)
def approve_batch(batch_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.approve_batch(db, access, batch_id)


@router.post(
    "/expense-reimbursements/{batch_id}/reject",
    response_model=schemas.Batch,
    tags=["expenses"],
    summary="Reject a reimbursement batch",
    description="Needs `expenses.reimburse.approve`, never the preparer, and a reason. The "
    "claims are released to be batched again.",
    responses=WRITE,
)
def reject_batch(
    batch_id: RowId, body: RejectBody, db: Session = Db, access: AccessContext = Access
):
    return service.reject_batch(db, access, batch_id, body.reason)


@router.get(
    "/expense-balances",
    response_model=schemas.Balances,
    tags=["expenses"],
    summary="Employee expenses payable (2240) balances",
    description="The expense sub-ledger per employee against the 2240 ledger balance at `as_at`, "
    "with the difference (0 for consistent data). Positive = owed to the employee. Needs "
    "`expenses.read`.",
    responses=PROTECTED,
)
def balances(
    company_id: CompanyId,
    as_at: AsAt = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.balances(db, access, company_id, as_at)
