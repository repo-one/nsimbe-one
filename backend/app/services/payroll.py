"""Payroll runs, payslips, liabilities, loans and the memo allocation (Day 7, scenario G).

The payroll engine (`app.engines.payroll`) owns every rule. This module checks the caller's
permission in the run's company (404 for an inaccessible company, 403 `forbidden` without the
permission; the engine raises 403 `segregation_of_duties` for the preparer deciding their own run),
runs the engine under the transaction contract, computes `allowed_actions` for the caller and maps
the result to `schemas/payroll.py`. Every response that shows a figure carries `scope_warning`.
"""

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import payroll as engine
from app.engines.payroll import loans as loans_engine
from app.models import (
    BankAccount,
    ChartOfAccount,
    CostCentre,
    Employee,
    JournalHeader,
    PayrollRuleSet,
    PayrollRun,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import payroll as schemas
from app.schemas.documents import DimensionRef
from app.services import workforce
from app.services.documents import (
    Users,
    journal_link,
    load_row,
    paginate,
    require_any,
    require_company,
    run,
)
from app.services.errors import ApiError, not_found
from app.services.settings import get_demo_date

READ = codes.PAYROLL_READ
PREPARER_ACTIONS = ("set_inputs", "calculate", "submit")


def allowed_actions(db: Session, access: AccessContext, row: PayrollRun) -> list[str]:
    """The engine's actions for the run's status, filtered to what the caller may do: preparing
    needs `payroll.prepare`; approve, reject, pay and adopt need `payroll.approve` and a caller who
    did not prepare the run."""
    permissions = workforce.held(access, row.company_id)
    can_prepare = codes.PAYROLL_PREPARE in permissions
    can_decide = codes.PAYROLL_APPROVE in permissions and row.prepared_by_user_id != access.user.id
    return [
        action
        for action in engine.runs.allowed_actions(db, row)
        if (action in PREPARER_ACTIONS and can_prepare)
        or (action not in PREPARER_ACTIONS and can_decide)
    ]


def _load(db: Session, access: AccessContext, run_id: int, *permissions: str) -> PayrollRun:
    return load_row(db, access, PayrollRun, run_id, *(permissions or (READ,)))


def _bank(db: Session, bank_account_id: int) -> schemas.BankAccountRef:
    bank = db.get(BankAccount, bank_account_id)
    return schemas.BankAccountRef(
        id=bank.id,
        code=bank.code,
        name=bank.name,
        gl_account_code=db.get(ChartOfAccount, bank.gl_account_id).code,
    )


def _summary_fields(db: Session, access: AccessContext, row: PayrollRun, rules: dict) -> dict:
    rule_set = rules[row.rule_set_id]
    return {
        "id": row.id,
        "company_id": row.company_id,
        "run_number": row.run_number,
        "pay_group": row.pay_group,
        "pay_period_start": row.pay_period_start,
        "pay_period_end": row.pay_period_end,
        "pay_date": row.pay_date,
        "gl_date": row.gl_date,
        "status": row.status,
        "employee_count": row.employee_count,
        "currency_code": workforce.currency_of(db, row.company_id),
        "total_net_pay_minor": row.total_net_pay_minor,
        "total_employer_cost_minor": row.total_employer_cost_minor,
        "rule_set_code": rule_set.code,
        "scope_warning": rule_set.scope_warning,
        "allowed_actions": allowed_actions(db, access, row),
    }


def _rules(db: Session, company_id: int) -> dict[int, PayrollRuleSet]:
    return {
        r.id: r
        for r in db.scalars(select(PayrollRuleSet).where(PayrollRuleSet.company_id == company_id))
    }


def list_runs(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    limit: int,
    offset: int,
) -> schemas.RunPage:
    require_any(access, company_id, READ)
    stmt = select(PayrollRun).where(PayrollRun.company_id == company_id)
    if status is not None:
        stmt = stmt.where(PayrollRun.status == status)
    rows, total = paginate(
        db, stmt, [PayrollRun.pay_period_start.desc(), PayrollRun.id.desc()], limit, offset
    )
    rules = _rules(db, company_id)
    return schemas.RunPage(
        items=[schemas.RunSummary(**_summary_fields(db, access, row, rules)) for row in rows],
        total=total,
    )


def _detail(db: Session, access: AccessContext, row: PayrollRun) -> schemas.Run:
    view = run(db, lambda: engine.run_view(db, row.id))
    users = Users(db)
    rules = _rules(db, row.company_id)
    figures = run(db, lambda: engine.run_figures(db, row.id))
    rule_set = {**view["rule_set"], "in_use": True}
    rejection = view["last_rejection"]
    payload = {
        **_summary_fields(db, access, row, rules),
        "period_id": row.period_id,
        "bank_account": _bank(db, row.bank_account_id),
        "rule_set": rule_set,
        "totals": view["totals"],
        "figures": figures,
        "figures_as_at": row.pay_period_end,
        "payslips": view["payslips"],
        "journal": journal_link(db, row.journal_id),
        "net_pay_journal": journal_link(db, row.net_pay_journal_id),
        "net_pay_mode": row.net_pay_mode,
        "journal_preview": view["journal_preview"],
        "net_pay_preview": view["net_pay_preview"],
        "net_pay_candidates": view["net_pay_candidates"],
        "prepared_by": users.need(row.prepared_by_user_id),
        "submitted_by": users.ref(row.submitted_by_user_id),
        "approved_by": users.ref(row.approved_by_user_id),
        "adopted_by": users.ref(row.adopted_by_user_id),
        "last_rejection": (
            {
                "by": users.need(rejection["by_user_id"]),
                "at": rejection["at"],
                "reason": rejection["reason"],
            }
            if rejection
            else None
        ),
        "allocation": {**view["allocation"], "scope_warning": rule_set["scope_warning"]},
        "loan_repayments": loans_engine.run_loan_repayments(db, row),
    }
    return schemas.Run(**payload)


def get_run(db: Session, access: AccessContext, run_id: int) -> schemas.Run:
    return _detail(db, access, _load(db, access, run_id))


# --- workflow --------------------------------------------------------------------------------


def _bank_id(db: Session, body: schemas.RunCreate) -> int:
    if (body.bank_account_id is None) == (body.bank_account_code is None):
        raise ApiError(
            422,
            "bank_account_required",
            "Give exactly one of bank_account_id and bank_account_code.",
        )
    if body.bank_account_id is not None:
        return body.bank_account_id
    bank = db.scalars(
        select(BankAccount).where(
            BankAccount.code == body.bank_account_code, BankAccount.company_id == body.company_id
        )
    ).first()
    if bank is None:
        raise ApiError(
            422, "invalid_bank_account", "The pay-from bank account is not in this company."
        )
    return bank.id


def create_run(db: Session, access: AccessContext, body: schemas.RunCreate) -> schemas.Run:
    require_any(access, body.company_id, codes.PAYROLL_PREPARE)
    data = {
        "company_id": body.company_id,
        "pay_group": body.pay_group,
        "pay_period_start": body.pay_period_start,
        "pay_period_end": body.pay_period_end,
        "pay_date": body.pay_date,
        "gl_date": body.gl_date,
        "bank_account_id": _bank_id(db, body),
        "run_number": body.run_number,
        "rule_set_code": body.rule_set_code,
    }
    row = run(
        db,
        lambda: engine.create_payroll_run(
            db, access.user.id, {k: v for k, v in data.items() if v is not None}
        ),
    )
    return _detail(db, access, row)


def set_inputs(
    db: Session, access: AccessContext, run_id: int, body: schemas.RunInputs
) -> schemas.Run:
    row = _load(db, access, run_id, codes.PAYROLL_PREPARE)
    items = [item.model_dump(exclude_none=True) for item in body.items]
    run(db, lambda: engine.set_run_inputs(db, access.user.id, row.id, items))
    return _detail(db, access, row)


def calculate(db: Session, access: AccessContext, run_id: int) -> schemas.Run:
    row = _load(db, access, run_id, codes.PAYROLL_PREPARE)
    run(db, lambda: engine.calculate_run(db, access.user.id, row.id))
    return _detail(db, access, row)


def submit(db: Session, access: AccessContext, run_id: int) -> schemas.Run:
    row = _load(db, access, run_id, codes.PAYROLL_PREPARE)
    run(db, lambda: engine.submit_run(db, access.user.id, row.id))
    return _detail(db, access, row)


def approve(db: Session, access: AccessContext, run_id: int) -> schemas.Run:
    row = _load(db, access, run_id, codes.PAYROLL_APPROVE)
    run(db, lambda: engine.approve_run(db, access.user.id, row.id))
    return _detail(db, access, row)


def reject(db: Session, access: AccessContext, run_id: int, reason: str) -> schemas.Run:
    row = _load(db, access, run_id, codes.PAYROLL_APPROVE)
    run(db, lambda: engine.reject_run(db, access.user.id, row.id, reason))
    return _detail(db, access, row)


def pay(db: Session, access: AccessContext, run_id: int) -> schemas.Run:
    row = _load(db, access, run_id, codes.PAYROLL_APPROVE)
    run(db, lambda: engine.pay_run(db, access.user.id, row.id))
    return _detail(db, access, row)


def adopt(db: Session, access: AccessContext, run_id: int, journal_id: int) -> schemas.Run:
    row = _load(db, access, run_id, codes.PAYROLL_APPROVE)
    journal = db.get(JournalHeader, journal_id)
    if journal is None or journal.company_id != row.company_id:
        raise not_found()
    run(db, lambda: engine.adopt_net_pay_journal(db, access.user.id, row.id, journal.id))
    return _detail(db, access, row)


# --- views -----------------------------------------------------------------------------------


def net_pay_candidates(db: Session, access: AccessContext, run_id: int) -> schemas.CandidatePage:
    row = _load(db, access, run_id)
    items = run(db, lambda: engine.net_pay_candidates(db, row.id))
    preview = None
    if row.status in ("approved", "paid") and row.total_net_pay_minor > 0:
        preview = run(db, lambda: engine.prepare_net_pay_journal(db, row))
    return schemas.CandidatePage(
        items=items,
        total=len(items),
        run_id=row.id,
        run_number=row.run_number,
        status=row.status,
        net_pay_minor=row.total_net_pay_minor,
        net_pay_preview=preview,
        scope_warning=workforce.scope_warning(db, row.company_id) or "",
    )


def allocation(db: Session, access: AccessContext, run_id: int) -> schemas.Allocation:
    row = _load(db, access, run_id)
    data = run(db, lambda: engine.run_allocation(db, row.id))
    return schemas.Allocation(
        **data, scope_warning=workforce.scope_warning(db, row.company_id) or ""
    )


def payslip(
    db: Session, access: AccessContext, run_id: int, employee_id: int
) -> schemas.PayslipDetail:
    """A payslip: `payroll.read` in the company, or the employee's own once the run is approved
    (anyone else gets 404: another person's payslip does not exist for them)."""
    row = db.get(PayrollRun, run_id)
    employee = db.get(Employee, employee_id)
    if row is None or employee is None:
        raise not_found()
    require_company(access, row.company_id)
    if codes.PAYROLL_READ not in workforce.held(access, row.company_id):
        if employee.user_id != access.user.id or row.status not in ("approved", "paid"):
            raise not_found()
    slip = run(db, lambda: engine.payslip(db, row.id, employee.id))
    centre = db.get(CostCentre, employee.cost_centre_id)
    return schemas.PayslipDetail(
        **slip,
        run_status=row.status,
        pay_period_start=row.pay_period_start,
        pay_period_end=row.pay_period_end,
        pay_date=row.pay_date,
        currency_code=workforce.currency_of(db, row.company_id),
        cost_centre=DimensionRef(id=centre.id, code=centre.code, name=centre.name),
    )


def _as_at(db: Session, as_at: date | None) -> date:
    return as_at or get_demo_date(db)


def _loans(db: Session, company_id: int, register: dict[str, Any]) -> dict[str, Any]:
    return {
        **register,
        "currency_code": workforce.currency_of(db, company_id),
        "scope_warning": workforce.scope_warning(db, company_id),
    }


def liabilities(
    db: Session, access: AccessContext, company_id: int, as_at: date | None
) -> schemas.Liabilities:
    require_any(access, company_id, READ)
    data = run(db, lambda: engine.payroll_liabilities(db, company_id, _as_at(db, as_at)))
    return schemas.Liabilities(
        **{**data, "loans": _loans(db, company_id, data["loans"])},
        currency_code=workforce.currency_of(db, company_id),
        scope_warning=workforce.scope_warning(db, company_id),
    )


def loan_register(
    db: Session, access: AccessContext, company_id: int, as_at: date | None
) -> schemas.LoanRegister:
    require_any(access, company_id, READ)
    data = run(db, lambda: engine.loan_register(db, company_id, _as_at(db, as_at)))
    return schemas.LoanRegister(**_loans(db, company_id, data))
