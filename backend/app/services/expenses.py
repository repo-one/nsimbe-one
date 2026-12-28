"""Expenses (Day 7): categories, claims, reimbursement batches and the 2240 balances.

The expenses engine (`app.engines.expenses`) owns every rule, including segregation of duties
(claimant, manager approver and finance approver; preparer and approver of a batch). This module
decides who may see and act on a claim, runs the engine under the transaction contract, computes
`allowed_actions` for the caller and maps the result to `schemas/expenses.py`.

Visibility: a claim is visible to its claimant, whoever created it (HR on behalf), the claimant's
line manager's user, and holders of `expenses.read` in the company. Anyone else gets 404, so an
EMPLOYEE-role user sees only their own claims.
"""

from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.engines import expenses as engine
from app.engines.expenses.claims import POLICY_LABEL
from app.models import (
    BankAccount,
    ChartOfAccount,
    CostCentre,
    Employee,
    ExpenseApproval,
    ExpenseCategory,
    ExpenseLine,
    ExpenseReimbursementBatch,
    ExpenseReport,
    Project,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import expenses as schemas
from app.services import workforce
from app.services.documents import (
    Users,
    journal_link,
    paginate,
    reject_guard,
    require_any,
    require_company,
    run,
)
from app.services.errors import ApiError, forbidden, not_found
from app.services.settings import get_demo_date

READ = codes.EXPENSES_READ


# --- categories ------------------------------------------------------------------------------


def list_categories(db: Session, access: AccessContext, company_id: int) -> schemas.CategoryPage:
    require_any(access, company_id, codes.EXPENSES_CLAIM, READ)
    accounts = {a.id: a for a in db.scalars(select(ChartOfAccount))}
    rows = db.scalars(
        select(ExpenseCategory)
        .where(ExpenseCategory.company_id == company_id)
        .order_by(ExpenseCategory.code)
    )
    items = [
        schemas.ExpenseCategory(
            id=c.id,
            company_id=c.company_id,
            code=c.code,
            name=c.name,
            account_code=accounts[c.account_id].code,
            account_name=accounts[c.account_id].name,
            policy_limit_minor=c.policy_limit_minor,
            per=c.per,
            mileage_rate_minor=c.mileage_rate_minor,
            is_illustrative=c.is_illustrative,
            is_active=c.is_active,
        )
        for c in rows
    ]
    return schemas.CategoryPage(items=items, total=len(items), policy_label=POLICY_LABEL)


# --- claim visibility and actions ------------------------------------------------------------


def _manager_user_id(db: Session, employee: Employee) -> int | None:
    if employee.line_manager_employee_id is None:
        return None
    manager = db.get(Employee, employee.line_manager_employee_id)
    return manager.user_id if manager is not None else None


def _is_line_manager(db: Session, access: AccessContext, claim: ExpenseReport) -> bool:
    employee = db.get(Employee, claim.employee_id)
    return _manager_user_id(db, employee) == access.user.id


def _is_own(access: AccessContext, claim: ExpenseReport) -> bool:
    return access.user.id in (claim.claimant_user_id, claim.created_by_user_id)


def _visible(db: Session, access: AccessContext, claim: ExpenseReport) -> bool:
    return (
        READ in workforce.held(access, claim.company_id)
        or _is_own(access, claim)
        or _is_line_manager(db, access, claim)
    )


def allowed_actions(db: Session, access: AccessContext, claim: ExpenseReport) -> list[str]:
    permissions = workforce.held(access, claim.company_id)
    me = access.user.id
    actions: list[str] = []
    if claim.status in ("draft", "rejected"):
        if codes.EXPENSES_CLAIM in permissions and _is_own(access, claim):
            actions += ["edit", "submit"] if claim.status == "draft" else ["edit"]
    elif claim.status == "submitted":
        if _is_line_manager(db, access, claim) and claim.claimant_user_id != me:
            actions += ["manager_approve", "reject"]
    elif claim.status == "manager_approved":
        if (
            codes.EXPENSES_FINANCE_APPROVE in permissions
            and claim.claimant_user_id != me
            and claim.manager_approved_by_user_id != me
        ):
            actions += ["finance_approve", "reject"]
    return actions


def _load(db: Session, access: AccessContext, claim_id: int) -> ExpenseReport:
    claim = db.get(ExpenseReport, claim_id)
    if claim is None:
        raise not_found()
    require_company(access, claim.company_id)
    if not _visible(db, access, claim):
        raise not_found()
    return claim


# --- claim views -----------------------------------------------------------------------------


def _summaries(
    db: Session, access: AccessContext, claims: list[ExpenseReport]
) -> list[schemas.ClaimSummary]:
    if not claims:
        return []
    users = Users(db)
    employees = {
        e.id: e
        for e in db.scalars(
            select(Employee).where(Employee.id.in_({c.employee_id for c in claims}))
        )
    }
    counts = {
        report_id: (lines, over)
        for report_id, lines, over in db.execute(
            select(
                ExpenseLine.report_id,
                func.count(),
                func.coalesce(func.sum(ExpenseLine.over_policy), 0),
            )
            .where(ExpenseLine.report_id.in_({c.id for c in claims}))
            .group_by(ExpenseLine.report_id)
        )
    }
    batches = {
        b.id: b
        for b in db.scalars(
            select(ExpenseReimbursementBatch).where(
                ExpenseReimbursementBatch.id.in_(
                    {c.reimbursement_batch_id for c in claims if c.reimbursement_batch_id}
                )
            )
        )
    }
    currencies: dict[int, str] = {}
    out = []
    for claim in claims:
        if claim.company_id not in currencies:
            currencies[claim.company_id] = workforce.currency_of(db, claim.company_id)
        batch = batches.get(claim.reimbursement_batch_id)
        lines, over = counts.get(claim.id, (0, 0))
        out.append(
            schemas.ClaimSummary(
                id=claim.id,
                company_id=claim.company_id,
                claim_number=claim.claim_number,
                status=claim.status,
                purpose=claim.purpose,
                total_minor=claim.total_minor,
                currency_code=currencies[claim.company_id],
                employee=workforce.employee_ref(employees[claim.employee_id]),
                claimant=users.ref(claim.claimant_user_id),
                created_by=users.need(claim.created_by_user_id),
                submitted_at=claim.submitted_at,
                line_count=lines,
                over_policy_lines=int(over),
                reimbursement_batch=schemas.BatchRef(
                    id=batch.id, batch_number=batch.batch_number, status=batch.status
                )
                if batch
                else None,
                allowed_actions=allowed_actions(db, access, claim),
            )
        )
    return out


def _detail(db: Session, access: AccessContext, claim: ExpenseReport) -> schemas.Claim:
    summary = _summaries(db, access, [claim])[0]
    users = Users(db)
    categories = {c.id: c for c in db.scalars(select(ExpenseCategory))}
    centres = {c.id: c for c in db.scalars(select(CostCentre))}
    projects = {p.id: p for p in db.scalars(select(Project))}
    lines = [
        schemas.ClaimLine(
            line_number=line.line_number,
            expense_date=line.expense_date,
            category=workforce.dimension(categories[line.category_id]),
            category_per=categories[line.category_id].per,
            description=line.description,
            amount_minor=line.amount_minor,
            miles_centi=line.miles_centi,
            project=workforce.dimension(projects[line.project_id]) if line.project_id else None,
            cost_centre=workforce.dimension(centres[line.cost_centre_id]),
            receipt_reference=line.receipt_reference,
            over_policy=line.over_policy,
            policy_limit_minor=categories[line.category_id].policy_limit_minor,
            justification=line.justification,
        )
        for line in db.scalars(
            select(ExpenseLine)
            .where(ExpenseLine.report_id == claim.id)
            .order_by(ExpenseLine.line_number)
        )
    ]
    employee = db.get(Employee, claim.employee_id)
    manager = (
        db.get(Employee, employee.line_manager_employee_id)
        if employee.line_manager_employee_id
        else None
    )
    trace = run(db, lambda: engine.claim_trace(db, claim.id))
    return schemas.Claim(
        **summary.model_dump(),
        lines=lines,
        line_manager=workforce.employee_ref(manager) if manager else None,
        manager_approver=users.ref(claim.manager_approved_by_user_id),
        manager_approved_at=claim.manager_approved_at,
        finance_approver=users.ref(claim.approved_by_user_id),
        approved_at=claim.approved_at,
        rejected_by=users.ref(claim.rejected_by_user_id),
        rejected_at=claim.rejected_at,
        rejection_reason=claim.rejection_reason,
        approvals=[
            schemas.ClaimApprovalRow(
                stage=a.stage,
                decision=a.decision,
                by=users.need(a.decided_by_user_id),
                at=a.decided_at,
                reason=a.reason,
            )
            for a in db.scalars(
                select(ExpenseApproval)
                .where(ExpenseApproval.report_id == claim.id)
                .order_by(ExpenseApproval.id)
            )
        ],
        journal=journal_link(db, claim.journal_id),
        project_actual_lines=trace.project_actual_lines,
        policy_label=POLICY_LABEL,
    )


def list_claims(
    db: Session,
    access: AccessContext,
    company_id: int,
    mine: bool,
    status: str | None,
    limit: int,
    offset: int,
) -> schemas.ClaimPage:
    require_any(access, company_id, codes.EXPENSES_CLAIM, READ)
    me = access.user.id
    stmt = select(ExpenseReport).where(ExpenseReport.company_id == company_id)
    if mine:
        stmt = stmt.where(ExpenseReport.claimant_user_id == me)
    elif READ not in workforce.held(access, company_id):
        manager = aliased(Employee)
        managed = (
            select(Employee.id)
            .join(manager, manager.id == Employee.line_manager_employee_id)
            .where(manager.user_id == me)
        )
        stmt = stmt.where(
            or_(
                ExpenseReport.claimant_user_id == me,
                ExpenseReport.created_by_user_id == me,
                ExpenseReport.employee_id.in_(managed),
            )
        )
    if status is not None:
        stmt = stmt.where(ExpenseReport.status == status)
    rows, total = paginate(
        db, stmt, [ExpenseReport.created_at.desc(), ExpenseReport.id.desc()], limit, offset
    )
    return schemas.ClaimPage(items=_summaries(db, access, rows), total=total)


def get_claim(db: Session, access: AccessContext, claim_id: int) -> schemas.Claim:
    return _detail(db, access, _load(db, access, claim_id))


# --- claim writes ----------------------------------------------------------------------------


def _lines(items: list[schemas.ClaimLineInput]) -> list[dict]:
    return [item.model_dump(exclude_none=True) for item in items]


def create_claim(db: Session, access: AccessContext, body: schemas.ClaimCreate) -> schemas.Claim:
    require_any(access, body.company_id, codes.EXPENSES_CLAIM)
    if body.employee_id is None:
        employee = workforce.own_employee(db, access, body.company_id)
        if employee is None:
            raise ApiError(
                422,
                "no_linked_employee",
                "You have no employee record in this company to claim for.",
            )
    else:
        employee = db.get(Employee, body.employee_id)
        if employee is None or employee.company_id != body.company_id:
            raise not_found()
        if employee.user_id != access.user.id:
            # On behalf of someone else: HR only.
            require_any(access, body.company_id, codes.WORKFORCE_EMPLOYEES_MANAGE)
    data = {
        "employee_id": employee.id,
        "purpose": body.purpose,
        "claim_date": body.claim_date,
        "lines": _lines(body.lines),
    }
    claim = run(
        db,
        lambda: engine.create_claim(
            db, access.user.id, {k: v for k, v in data.items() if v is not None}
        ),
    )
    return _detail(db, access, claim)


def update_claim(
    db: Session, access: AccessContext, claim_id: int, body: schemas.ClaimUpdate
) -> schemas.Claim:
    """Change a draft (the claimant or whoever created it). A REJECTED claim is reopened to draft
    first (engine `reopen_claim`) so the claimant can correct and resubmit it."""
    claim = _load(db, access, claim_id)
    require_any(access, claim.company_id, codes.EXPENSES_CLAIM)
    sent = body.model_dump(exclude_unset=True)
    data: dict = {}
    if "purpose" in sent and body.purpose is not None:
        data["purpose"] = body.purpose
    if "lines" in sent and body.lines is not None:
        data["lines"] = _lines(body.lines)

    def action():
        if claim.status == "rejected":
            engine.reopen_claim(db, access.user.id, claim.id)
        return engine.update_claim(db, access.user.id, claim.id, data)

    run(db, action)
    return _detail(db, access, claim)


def submit_claim(db: Session, access: AccessContext, claim_id: int) -> schemas.Claim:
    claim = _load(db, access, claim_id)
    require_any(access, claim.company_id, codes.EXPENSES_CLAIM)
    run(db, lambda: engine.submit_claim(db, access.user.id, claim.id))
    return _detail(db, access, claim)


def _require_manager_stage(db: Session, access: AccessContext, claim: ExpenseReport) -> None:
    if codes.EXPENSES_MANAGER_APPROVE not in workforce.held(
        access, claim.company_id
    ) and not _is_line_manager(db, access, claim):
        raise forbidden()


def manager_approve(db: Session, access: AccessContext, claim_id: int) -> schemas.Claim:
    claim = _load(db, access, claim_id)
    _require_manager_stage(db, access, claim)
    run(db, lambda: engine.manager_approve(db, access.user.id, claim.id))
    return _detail(db, access, claim)


def finance_approve(
    db: Session, access: AccessContext, claim_id: int, body: schemas.FinanceApproveBody | None
) -> schemas.Claim:
    claim = _load(db, access, claim_id)
    require_any(access, claim.company_id, codes.EXPENSES_FINANCE_APPROVE)
    gl_date = body.gl_date if body else None
    run(db, lambda: engine.finance_approve(db, access.user.id, claim.id, gl_date))
    return _detail(db, access, claim)


def reject_claim(
    db: Session, access: AccessContext, claim_id: int, body: schemas.ClaimReject
) -> schemas.Claim:
    claim = _load(db, access, claim_id)
    if body.stage == "manager":
        _require_manager_stage(db, access, claim)
    else:
        require_any(access, claim.company_id, codes.EXPENSES_FINANCE_APPROVE)
    run(db, lambda: engine.reject_claim(db, access.user.id, claim.id, body.stage, body.reason))
    return _detail(db, access, claim)


# --- reimbursement batches -------------------------------------------------------------------


def _batch_summary(
    db: Session, access: AccessContext, batch: ExpenseReimbursementBatch, users: Users
) -> dict:
    claims = engine.batch_claims(db, batch.id)
    permissions = workforce.held(access, batch.company_id)
    me = access.user.id
    actions: list[str] = []
    if (
        batch.status == "pending_approval"
        and codes.EXPENSES_REIMBURSE_APPROVE in permissions
        and batch.prepared_by_user_id != me
    ):
        actions = ["reject"]
        if not any(claim.claimant_user_id == me for claim in claims):
            actions = ["approve", "reject"]
    bank = db.get(BankAccount, batch.bank_account_id)
    return {
        "id": batch.id,
        "company_id": batch.company_id,
        "batch_number": batch.batch_number,
        "status": batch.status,
        "payment_date": batch.payment_date,
        "total_minor": batch.total_minor,
        "currency_code": workforce.currency_of(db, batch.company_id),
        "claim_count": len(claims),
        "bank_account": schemas.BatchBank(
            id=bank.id,
            code=bank.code,
            name=bank.name,
            gl_account_code=db.get(ChartOfAccount, bank.gl_account_id).code,
        ),
        "prepared_by": users.need(batch.prepared_by_user_id),
        "prepared_at": batch.prepared_at,
        "allowed_actions": actions,
    }


def _batch_detail(
    db: Session, access: AccessContext, batch: ExpenseReimbursementBatch
) -> schemas.Batch:
    users = Users(db)
    claims = engine.batch_claims(db, batch.id)
    employees = {
        e.id: e
        for e in db.scalars(
            select(Employee).where(Employee.id.in_({c.employee_id for c in claims}))
        )
    }
    return schemas.Batch(
        **_batch_summary(db, access, batch, users),
        claims=[
            schemas.BatchClaim(
                id=c.id,
                claim_number=c.claim_number,
                employee=workforce.employee_ref(employees[c.employee_id]),
                total_minor=c.total_minor,
                status=c.status,
            )
            for c in claims
        ],
        approved_by=users.ref(batch.approved_by_user_id),
        approved_at=batch.approved_at,
        rejected_by=users.ref(batch.rejected_by_user_id),
        rejected_at=batch.rejected_at,
        rejection_reason=batch.rejection_reason,
        journal=journal_link(db, batch.journal_id),
    )


def _load_batch(db: Session, access: AccessContext, batch_id: int, *permissions: str):
    batch = db.get(ExpenseReimbursementBatch, batch_id)
    if batch is None:
        raise not_found()
    require_any(access, batch.company_id, *permissions)
    return batch


BATCH_READ = (
    codes.EXPENSES_READ,
    codes.EXPENSES_REIMBURSE_PREPARE,
    codes.EXPENSES_REIMBURSE_APPROVE,
)


def list_batches(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    limit: int,
    offset: int,
) -> schemas.BatchPage:
    require_any(access, company_id, *BATCH_READ)
    stmt = select(ExpenseReimbursementBatch).where(
        ExpenseReimbursementBatch.company_id == company_id
    )
    if status is not None:
        stmt = stmt.where(ExpenseReimbursementBatch.status == status)
    rows, total = paginate(
        db,
        stmt,
        [ExpenseReimbursementBatch.payment_date.desc(), ExpenseReimbursementBatch.id.desc()],
        limit,
        offset,
    )
    users = Users(db)
    unpaid = engine.unpaid_claims(db, company_id)
    employees = {
        e.id: e
        for e in db.scalars(
            select(Employee).where(Employee.id.in_({c.employee_id for c in unpaid}))
        )
    }
    return schemas.BatchPage(
        items=[schemas.BatchSummary(**_batch_summary(db, access, b, users)) for b in rows],
        total=total,
        unpaid_claims=[
            schemas.UnpaidClaim(
                id=c.id,
                claim_number=c.claim_number,
                employee=workforce.employee_ref(employees[c.employee_id]),
                total_minor=c.total_minor,
            )
            for c in unpaid
        ],
    )


def get_batch(db: Session, access: AccessContext, batch_id: int) -> schemas.Batch:
    return _batch_detail(db, access, _load_batch(db, access, batch_id, *BATCH_READ))


def create_batch(db: Session, access: AccessContext, body: schemas.BatchCreate) -> schemas.Batch:
    require_any(access, body.company_id, codes.EXPENSES_REIMBURSE_PREPARE)
    if (body.bank_account_id is None) == (body.bank_account_code is None):
        raise ApiError(
            422,
            "bank_account_required",
            "Give exactly one of bank_account_id and bank_account_code.",
        )
    data = body.model_dump(exclude_none=True)
    batch = run(db, lambda: engine.prepare_batch(db, access.user.id, data))
    return _batch_detail(db, access, batch)


def approve_batch(db: Session, access: AccessContext, batch_id: int) -> schemas.Batch:
    batch = _load_batch(db, access, batch_id, codes.EXPENSES_REIMBURSE_APPROVE)
    run(db, lambda: engine.approve_batch(db, access.user.id, batch.id))
    return _batch_detail(db, access, batch)


def reject_batch(db: Session, access: AccessContext, batch_id: int, reason: str) -> schemas.Batch:
    batch = _load_batch(db, access, batch_id, codes.EXPENSES_REIMBURSE_APPROVE)
    reject_guard(access, batch, batch.prepared_by_user_id, "pending_approval")
    run(db, lambda: engine.reject_batch(db, access.user.id, batch.id, reason))
    return _batch_detail(db, access, batch)


# --- 2240 balances ---------------------------------------------------------------------------


def balances(
    db: Session, access: AccessContext, company_id: int, as_at: date | None
) -> schemas.Balances:
    require_any(access, company_id, READ)
    data = run(
        db,
        lambda: engine.employee_payable_balances(db, company_id, as_at or get_demo_date(db)),
    )
    names = {
        e.employee_number: workforce.full_name(e)
        for e in db.scalars(select(Employee).where(Employee.company_id == company_id))
    }
    return schemas.Balances(
        **{
            **data,
            "rows": [
                {**row, "employee_name": names.get(row["employee_number"])} for row in data["rows"]
            ],
        },
        currency_code=workforce.currency_of(db, company_id),
    )
