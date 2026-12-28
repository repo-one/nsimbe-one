"""The approval queue."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED
from app.api.params import CompanyId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import approvals as approval_schemas
from app.services import approvals as approval_service

router = APIRouter()


@router.get(
    "/approvals",
    response_model=approval_schemas.ApprovalQueue,
    tags=["approvals"],
    summary="Documents awaiting my decision",
    description="Purchase orders, supplier invoices and credit notes, payment batches (to approve "
    "or release), submitted timesheets where the caller is the named approver, customer "
    "invoices and receipts, (Day 4) pending bank adjustments, reconciliation sign-offs, "
    "suspense clearances, opening-balance journals and balance sheet reconciliation reviews, and "
    "(Day 5) proposed FX revaluations, pending FX transactions and intercompany records "
    "(approval needs `treasury.intercompany.approve` in both companies) and (Day 6) pending "
    "project budgets, take-ons, variations, forecasts, work-in-progress valuations and "
    "retention releases (`projects.finance.approve`) and (Day 7) payroll runs "
    "(`payroll.approve`), expense claims (`manager_approve` for the claimant's line manager, "
    "`finance_approve` with `expenses.finance.approve`), reimbursement batches "
    "(`expenses.reimburse.approve`) and purchase requisitions "
    "(`procurement.requisitions.approve`) in one company, "
    "excluding the caller's own and those their permissions or segregation of duties do not "
    "allow them to decide. Oldest first.",
    responses=PROTECTED,
)
def approvals(
    company_id: CompanyId,
    db: Session = Depends(get_db),
    access: AccessContext = Depends(current_access),
):
    return approval_service.approval_queue(db, access, company_id)
