"""Payroll (Day 7, scenario G): runs, payslips, the memo allocation, liabilities and loans."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import payroll as schemas
from app.schemas.documents import DAY, RejectBody
from app.services import payroll as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
AsAt = Annotated[
    DAY | None,
    Query(description="Figures as at this date, YYYY-MM-DD only (default: the demo date)."),
]
StatusFilter = Annotated[
    Literal["draft", "calculated", "pending_approval", "approved", "paid"] | None, Query()
]
SCOPE = (
    "Every response that shows a figure carries `scope_warning`, verbatim from the stored rule "
    "set: statutory payroll is outside the validated scope; the rules are illustrative."
)


@router.get(
    "/payroll-runs",
    response_model=schemas.RunPage,
    tags=["payroll"],
    summary="List payroll runs",
    description="Runs of the company, newest period first, `{items, total}`. Needs "
    f"`payroll.read`. {SCOPE}",
    responses=PROTECTED,
)
def list_runs(
    company_id: CompanyId,
    status: StatusFilter = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_runs(db, access, company_id, status, limit, offset)


@router.post(
    "/payroll-runs",
    response_model=schemas.Run,
    status_code=201,
    tags=["payroll"],
    summary="Create a payroll run",
    description="Needs `payroll.prepare`. Company, pay group, pay period, pay date, GL date in an "
    "OPEN period (409 `period_not_open`) and the pay-from bank account (`bank_account_id` or "
    "`bank_account_code`, BA-UK-GBP-01 style). Every eligible employee of the pay group joins "
    "with 0 overtime hours. One live run per company, pay group and period (409 `run_exists`); "
    "no rule set in force is 422 `no_rule_set`. Status `draft`.",
    responses=WRITE,
)
def create_run(body: schemas.RunCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_run(db, access, body)


@router.get(
    "/payroll-runs/{run_id}",
    response_model=schemas.Run,
    tags=["payroll"],
    summary="Get a payroll run",
    description="Totals and `figures` (scenario-G key names), per-employee payslip components, "
    "the journal preview (before approval) or the posted journal link, the net pay journal "
    "(posted by the run or an adopted stand-in) and, once approved, the net pay preview side by "
    "side with the `net_pay_candidates` (adoptable stand-ins), the memo allocation (not posted) "
    f"and `allowed_actions` for the caller. Needs `payroll.read`. {SCOPE}",
    responses=PROTECTED,
)
def get_run(run_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_run(db, access, run_id)


@router.put(
    "/payroll-runs/{run_id}/inputs",
    response_model=schemas.Run,
    tags=["payroll"],
    summary="Enter overtime hours",
    description="Needs `payroll.prepare`. Overtime hours in centi-hours per employee "
    "(`employee_id` or `employee_number`; 0 to 74400). Changing a calculated run returns it to "
    "draft: recalculate before submitting. Run status `draft` or `calculated` only (409 "
    "`invalid_status`). One-off adjustments are not built.",
    responses=WRITE,
)
def set_inputs(
    run_id: RowId, body: schemas.RunInputs, db: Session = Db, access: AccessContext = Access
):
    return service.set_inputs(db, access, run_id, body)


@router.post(
    "/payroll-runs/{run_id}/calculate",
    response_model=schemas.Run,
    tags=["payroll"],
    summary="Calculate a payroll run",
    description="Needs `payroll.prepare`. Stores the twelve payslip components per employee "
    "from the stored rule set, the totals and the memo allocation; recalculation is allowed "
    "until submitted. A negative net pay refuses the run naming the employee (422).",
    responses=WRITE,
)
def calculate(run_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.calculate(db, access, run_id)


@router.post(
    "/payroll-runs/{run_id}/submit",
    response_model=schemas.Run,
    tags=["payroll"],
    summary="Submit a payroll run for approval",
    description="Needs `payroll.prepare`. `calculated` to `pending_approval`.",
    responses=WRITE,
)
def submit(run_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.submit(db, access, run_id)


@router.post(
    "/payroll-runs/{run_id}/approve",
    response_model=schemas.Run,
    tags=["payroll"],
    summary="Approve a payroll run (posts the payroll journal)",
    description="Needs `payroll.approve`, never the preparer (403 `segregation_of_duties`). "
    "Posts the run journal (G-J1 shape: aggregated by account, no dimensions; source `payroll`) "
    "dated the GL date; 409 `period_not_open` when its period is not open.",
    responses=WRITE,
)
def approve(run_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.approve(db, access, run_id)


@router.post(
    "/payroll-runs/{run_id}/reject",
    response_model=schemas.Run,
    tags=["payroll"],
    summary="Reject a payroll run",
    description="Needs `payroll.approve`, never the preparer, and a reason. The run returns to "
    "`draft` and keeps who, when and why (`last_rejection`).",
    responses=WRITE,
)
def reject(run_id: RowId, body: RejectBody, db: Session = Db, access: AccessContext = Access):
    return service.reject(db, access, run_id, body.reason)


@router.post(
    "/payroll-runs/{run_id}/pay",
    response_model=schemas.Run,
    tags=["payroll"],
    summary="Post net pay",
    description="Needs `payroll.approve`, never the preparer. Posts the net pay journal (G-J2 "
    "shape, dated the pay date) through the run and the run becomes `paid`. Refused with 409 "
    "`net_pay_journal_exists` when a posted journal already references the run (a stand-in such "
    "as Day 4's L5): the engine never posts a second net pay; adopt the stand-in instead.",
    responses=WRITE,
)
def pay(run_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.pay(db, access, run_id)


@router.post(
    "/payroll-runs/{run_id}/adopt-net-pay",
    response_model=schemas.Run,
    tags=["payroll"],
    summary="Adopt an existing journal as the net pay",
    description="Needs `payroll.approve`, never the preparer. Links a posted stand-in journal as "
    "the run's net pay journal (no posting; audited) and the run becomes `paid`. Any difference "
    "from the run's net pay (amount, accounts, date, reference, extra line, dimension, status) "
    "is 409 `net_pay_journal_mismatch` naming the field. A journal belongs to one run only.",
    responses=WRITE,
)
def adopt_net_pay(
    run_id: RowId, body: schemas.AdoptBody, db: Session = Db, access: AccessContext = Access
):
    return service.adopt(db, access, run_id, body.journal_id)


@router.get(
    "/payroll-runs/{run_id}/net-pay-candidates",
    response_model=schemas.CandidatePage,
    tags=["payroll"],
    summary="Net pay stand-in candidates",
    description="Posted manual journals of the company whose reference is the run number, each "
    "with its lines and its `differences` from the run's net pay (none = `adoptable`), and the "
    f"run's net pay preview. Needs `payroll.read`. {SCOPE}",
    responses=PROTECTED,
)
def net_pay_candidates(run_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.net_pay_candidates(db, access, run_id)


@router.get(
    "/payroll-runs/{run_id}/allocation",
    response_model=schemas.Allocation,
    tags=["payroll"],
    summary="Memo cost allocation of a run",
    description="Employer cost by cost centre and by project (HALF_UP, residue to the largest "
    "share, ties to the employer cost to the minor unit). A MEMO ALLOCATION: not posted to the "
    f"ledger and not in project actual cost. Needs `payroll.read`. {SCOPE}",
    responses=PROTECTED,
)
def allocation(run_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.allocation(db, access, run_id)


@router.get(
    "/payslips/{run_id}/{employee_id}",
    response_model=schemas.PayslipDetail,
    tags=["payroll"],
    summary="Get a payslip",
    description="The twelve components keyed by the scenario-G names. Needs `payroll.read` in the "
    "run's company, or the payslip is the caller's own (their linked employee) and the run is "
    f"approved or paid; any other payslip is 404. {SCOPE}",
    responses=PROTECTED,
)
def payslip(run_id: RowId, employee_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.payslip(db, access, run_id, employee_id)


@router.get(
    "/payroll-liabilities",
    response_model=schemas.Liabilities,
    tags=["payroll"],
    summary="Payroll liabilities",
    description="PAYE and NIC (2210), pension (2220), net wages (2230) and employee loans (1190) "
    "at `as_at` from the payroll sub-ledger against the ledger, with the difference (0 for the "
    "bar data), per run and the loans register. Settlement to HMRC and the pension provider is "
    f"not built. Needs `payroll.read`. {SCOPE}",
    responses=PROTECTED,
)
def liabilities(
    company_id: CompanyId,
    as_at: AsAt = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.liabilities(db, access, company_id, as_at)


@router.get(
    "/employee-loans",
    response_model=schemas.LoanRegister,
    tags=["payroll"],
    summary="Employee loans register",
    description="Loans brought forward, repayments from approved and paid runs, balances and the "
    f"total against the 1190 ledger balance at `as_at`. Needs `payroll.read`. {SCOPE}",
    responses=PROTECTED,
)
def loans(
    company_id: CompanyId,
    as_at: AsAt = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.loan_register(db, access, company_id, as_at)
