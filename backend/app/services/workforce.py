"""Workforce (Day 7): employees, salary changes, the workforce overview and payroll rule sets.

There is no employee engine on Day 7 (the plan lists payroll, expenses, cost-flow and requisition
engines only), so the master-data writes live here, with the same contract as the engines: checks
first, an audit row for every create, edit and salary change, the transaction owned by
`services.documents.run`.

Pay fields (the salary, `pay`) need `payroll.read` in the employee's company, or the employee is the
caller's own record. Project managers and project accountants hold `workforce.employees.read` only:
name, role, cost centre and manager.
"""

from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.engines.ap._common import audit
from app.engines.ledger.service import ENTITY_PREFIXES
from app.engines.payroll import ALLOCATION_LABEL, list_rule_sets
from app.models import (
    ChartOfAccount,
    Company,
    Contractor,
    CostCentre,
    Department,
    Employee,
    EmployeeCostAllocation,
    EmployeePayElement,
    EmployeeSalary,
    PayrollRun,
    Project,
    User,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import workforce as schemas
from app.schemas.documents import DimensionRef
from app.services.documents import clean_search, like, paginate, require_any, require_company, run
from app.services.errors import ApiError, forbidden, not_found
from app.services.settings import get_demo_date

ENTITY = "employee"
NOT_PROCESSED = "Not processed in the demo: no payroll run exists for this pay group."
PROCESSED = "Processed: payroll runs exist for this pay group."
WORKFORCE_NOTE = (
    "Payroll is built for MCUK only; the other employees are master data and can claim expenses. "
    "Only pay groups with a payroll run are processed in the demo ledger."
)


# --- shared helpers (used by the payroll, expenses and requisition services) ------------------


def held(access: AccessContext, company_id: int) -> frozenset[str]:
    return access.permissions_for(company_id)


def own_employee(db: Session, access: AccessContext, company_id: int) -> Employee | None:
    """The caller's own employee record in a company (the linked user), if any."""
    return db.scalars(
        select(Employee).where(
            Employee.user_id == access.user.id, Employee.company_id == company_id
        )
    ).first()


def full_name(employee: Employee) -> str:
    return f"{employee.first_name} {employee.last_name}"


def employee_ref(employee: Employee) -> schemas.EmployeeRef:
    return schemas.EmployeeRef(
        id=employee.id,
        employee_number=employee.employee_number,
        full_name=full_name(employee),
        job_title=employee.job_title,
    )


def scope_warning(db: Session, company_id: int) -> str | None:
    """The payroll scope warning, verbatim from the company's latest stored rule set."""
    rules = list_rule_sets(db, company_id)
    return rules[-1]["scope_warning"] if rules else None


def currency_of(db: Session, company_id: int) -> str:
    return db.get(Company, company_id).functional_currency_code


def dimension(row: Any) -> DimensionRef:
    return DimensionRef(id=row.id, code=row.code, name=row.name)


def processed_pay_groups(db: Session, company_id: int) -> set[str]:
    return set(
        db.scalars(
            select(PayrollRun.pay_group).where(
                PayrollRun.company_id == company_id, PayrollRun.status != "rejected"
            )
        )
    )


# --- employee views --------------------------------------------------------------------------


def _pay_visible(access: AccessContext, employee: Employee) -> bool:
    return (
        codes.PAYROLL_READ in held(access, employee.company_id)
        or employee.user_id == access.user.id
    )


def _salaries(db: Session, employee_ids: list[int], on: date) -> dict[int, int]:
    """employee id -> the annual salary in force on `on` (else the earliest row)."""
    current: dict[int, tuple[date, int]] = {}
    for row in db.scalars(
        select(EmployeeSalary)
        .where(EmployeeSalary.employee_id.in_(employee_ids))
        .order_by(EmployeeSalary.effective_from)
    ):
        previous = current.get(row.employee_id)
        if previous is None or row.effective_from <= on:
            current[row.employee_id] = (row.effective_from, row.annual_salary_minor)
    return {key: value[1] for key, value in current.items()}


class _Lookups:
    def __init__(self, db: Session, company_id: int) -> None:
        self.centres = {
            c.id: c
            for c in db.scalars(select(CostCentre).where(CostCentre.company_id == company_id))
        }
        self.departments = {d.id: d for d in db.scalars(select(Department))}
        self.managers = {
            e.id: e for e in db.scalars(select(Employee).where(Employee.company_id == company_id))
        }
        self.processed = processed_pay_groups(db, company_id)
        self.currency = currency_of(db, company_id)


def _allowed(access: AccessContext, employee: Employee) -> list[str]:
    if codes.WORKFORCE_EMPLOYEES_MANAGE not in held(access, employee.company_id):
        return []
    return ["edit", "change_salary"] if employee.status == "active" else ["edit"]


def _summary(
    access: AccessContext, employee: Employee, look: _Lookups, salary: int | None
) -> dict[str, Any]:
    visible = _pay_visible(access, employee)
    manager = look.managers.get(employee.line_manager_employee_id)
    processed = employee.pay_group in look.processed
    return {
        "id": employee.id,
        "company_id": employee.company_id,
        "employee_number": employee.employee_number,
        "first_name": employee.first_name,
        "last_name": employee.last_name,
        "full_name": full_name(employee),
        "job_title": employee.job_title,
        "department": dimension(look.departments[employee.department_id]),
        "cost_centre": dimension(look.centres[employee.cost_centre_id]),
        "employment_type": employee.employment_type,
        "pay_group": employee.pay_group,
        "pay_group_processed": processed,
        "pay_group_note": PROCESSED if processed else NOT_PROCESSED,
        "status": employee.status,
        "start_date": employee.start_date,
        "leave_date": employee.leave_date,
        "line_manager": employee_ref(manager) if manager else None,
        "has_linked_user": employee.user_id is not None,
        "pay_visible": visible,
        "annual_salary_minor": salary if visible else None,
        "currency_code": look.currency,
        "allowed_actions": _allowed(access, employee),
    }


def _pay(db: Session, employee: Employee, look: _Lookups) -> schemas.EmployeePay:
    accounts = dict(db.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    projects = {p.id: p for p in db.scalars(select(Project))}
    runs = db.scalars(
        select(PayrollRun)
        .where(
            PayrollRun.company_id == employee.company_id,
            PayrollRun.status.in_(("approved", "paid")),
        )
        .order_by(PayrollRun.pay_date.desc(), PayrollRun.id.desc())
    )
    from app.models import PayrollEmployee

    member_of = set(
        db.scalars(select(PayrollEmployee.run_id).where(PayrollEmployee.employee_id == employee.id))
    )
    return schemas.EmployeePay(
        salary_history=[
            schemas.SalaryRow(
                id=row.id,
                annual_salary_minor=row.annual_salary_minor,
                effective_from=row.effective_from,
            )
            for row in db.scalars(
                select(EmployeeSalary)
                .where(EmployeeSalary.employee_id == employee.id)
                .order_by(EmployeeSalary.effective_from.desc())
            )
        ],
        pay_elements=[
            schemas.PayElementRow(
                id=row.id,
                kind=row.kind,
                name=row.name,
                monthly_minor=row.monthly_minor,
                account_code=accounts[row.account_id],
                employee_loan_id=row.employee_loan_id,
                effective_from=row.effective_from,
                effective_to=row.effective_to,
            )
            for row in db.scalars(
                select(EmployeePayElement)
                .where(EmployeePayElement.employee_id == employee.id)
                .order_by(EmployeePayElement.id)
            )
        ],
        allocations=[
            schemas.AllocationShare(
                cost_centre=dimension(look.centres[row.cost_centre_id]),
                project=dimension(projects[row.project_id]) if row.project_id else None,
                share=row.share,
                effective_from=row.effective_from,
            )
            for row in db.scalars(
                select(EmployeeCostAllocation)
                .where(EmployeeCostAllocation.employee_id == employee.id)
                .order_by(EmployeeCostAllocation.effective_from.desc(), EmployeeCostAllocation.id)
            )
        ],
        payslips=[
            schemas.PayslipRef(
                run_id=run_row.id,
                run_number=run_row.run_number,
                pay_date=run_row.pay_date,
                status=run_row.status,
            )
            for run_row in runs
            if run_row.id in member_of
        ],
        allocation_label=ALLOCATION_LABEL,
    )


def _detail(db: Session, access: AccessContext, employee: Employee) -> schemas.Employee:
    look = _Lookups(db, employee.company_id)
    salary = _salaries(db, [employee.id], get_demo_date(db)).get(employee.id)
    fields = _summary(access, employee, look, salary)
    pay = _pay(db, employee, look) if fields["pay_visible"] else None
    warning = scope_warning(db, employee.company_id) if pay is not None else None
    return schemas.Employee(**fields, pay=pay, scope_warning=warning)


def _load(db: Session, access: AccessContext, employee_id: int) -> Employee:
    """The employee, or 404; 403 unless the caller may read employees there or it is their own."""
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise not_found()
    require_company(access, employee.company_id)
    if (
        codes.WORKFORCE_EMPLOYEES_READ not in held(access, employee.company_id)
        and employee.user_id != access.user.id
    ):
        raise forbidden()
    return employee


def list_employees(
    db: Session,
    access: AccessContext,
    company_id: int,
    q: str | None,
    status: str | None,
    pay_group: str | None,
    limit: int,
    offset: int,
) -> schemas.EmployeePage:
    require_any(access, company_id, codes.WORKFORCE_EMPLOYEES_READ)
    q = clean_search(q)
    stmt = select(Employee).where(Employee.company_id == company_id)
    if status is not None:
        stmt = stmt.where(Employee.status == status)
    if pay_group is not None:
        stmt = stmt.where(Employee.pay_group == pay_group)
    if q:
        stmt = stmt.where(
            or_(
                like(Employee.employee_number, q),
                like(Employee.first_name, q),
                like(Employee.last_name, q),
                like(Employee.job_title, q),
                like(Employee.first_name + " " + Employee.last_name, q),
            )
        )
    rows, total = paginate(db, stmt, [Employee.employee_number], limit, offset)
    look = _Lookups(db, company_id)
    salaries = _salaries(db, [e.id for e in rows], get_demo_date(db)) if rows else {}
    pay_visible = codes.PAYROLL_READ in held(access, company_id)
    return schemas.EmployeePage(
        items=[
            schemas.EmployeeSummary(**_summary(access, e, look, salaries.get(e.id))) for e in rows
        ],
        total=total,
        pay_visible=pay_visible,
    )


def get_employee(db: Session, access: AccessContext, employee_id: int) -> schemas.Employee:
    return _detail(db, access, _load(db, access, employee_id))


def get_my_employee(db: Session, access: AccessContext, company_id: int) -> schemas.Employee:
    """The caller's own linked employee in a company; 404 if inaccessible or not linked."""
    require_company(access, company_id)
    employee = own_employee(db, access, company_id)
    if employee is None:
        raise not_found()
    return _detail(db, access, employee)


# --- writes ----------------------------------------------------------------------------------


def _next_number(db: Session, company: Company) -> str:
    prefix = None
    sample = db.scalars(
        select(Employee.employee_number).where(Employee.company_id == company.id)
    ).first()
    if sample:
        prefix = sample[4:6]
    prefix = prefix or ENTITY_PREFIXES[company.code]
    head = f"EMP-{prefix}-"
    highest = 0
    for number in db.scalars(
        select(Employee.employee_number).where(Employee.employee_number.like(f"{head}%"))
    ):
        tail = number[len(head) :]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"{head}{highest + 1:04d}"


def _check_refs(
    db: Session,
    company_id: int,
    cost_centre_id: int | None,
    department_id: int | None,
    line_manager_id: int | None,
    user_id: int | None,
    employee_id: int | None,
) -> int | None:
    """Validate the references of an employee (same company, one linked user) and return the
    department id (the cost centre's own when not given)."""
    department = department_id
    if cost_centre_id is not None:
        centre = db.get(CostCentre, cost_centre_id)
        if centre is None or centre.company_id != company_id:
            raise ApiError(422, "invalid_cost_centre", "The cost centre is not in this company.")
        if department_id is not None and department_id != centre.department_id:
            raise ApiError(
                422, "invalid_department", "The department is not the cost centre's department."
            )
        department = centre.department_id
    if line_manager_id is not None:
        manager = db.get(Employee, line_manager_id)
        if manager is None or manager.company_id != company_id:
            raise ApiError(422, "invalid_line_manager", "The line manager is not in this company.")
        if manager.id == employee_id:
            raise ApiError(422, "invalid_line_manager", "An employee cannot manage themselves.")
    if user_id is not None:
        if db.get(User, user_id) is None:
            raise ApiError(422, "invalid_user", "The linked user does not exist.")
        taken = db.scalars(select(Employee).where(Employee.user_id == user_id)).first()
        if taken is not None and taken.id != employee_id:
            raise ApiError(
                409,
                "user_already_linked",
                f"That user is already linked to {taken.employee_number}.",
            )
    return department


def _non_blank(value: str | None, label: str) -> None:
    if value is not None and not value.strip():
        raise ApiError(422, "invalid_text", f"{label} is required.")


def create_employee(
    db: Session, access: AccessContext, body: schemas.EmployeeCreate
) -> schemas.Employee:
    require_any(access, body.company_id, codes.WORKFORCE_EMPLOYEES_MANAGE)
    for value, label in (
        (body.first_name, "First name"),
        (body.last_name, "Last name"),
        (body.job_title, "Job title"),
        (body.pay_group, "Pay group"),
    ):
        _non_blank(value, label)
    if (body.salary_effective_from is not None) and body.annual_salary_minor is None:
        raise ApiError(422, "salary_required", "salary_effective_from needs annual_salary_minor.")

    def action() -> Employee:
        company = db.get(Company, body.company_id)
        department = _check_refs(
            db,
            company.id,
            body.cost_centre_id,
            body.department_id,
            body.line_manager_employee_id,
            body.user_id,
            None,
        )
        employee = Employee(
            company_id=company.id,
            employee_number=_next_number(db, company),
            first_name=body.first_name,
            last_name=body.last_name,
            job_title=body.job_title,
            department_id=department,
            cost_centre_id=body.cost_centre_id,
            employment_type=body.employment_type,
            pay_group=body.pay_group,
            start_date=body.start_date,
            line_manager_employee_id=body.line_manager_employee_id,
            user_id=body.user_id,
        )
        db.add(employee)
        db.flush()
        if body.annual_salary_minor is not None:
            db.add(
                EmployeeSalary(
                    employee_id=employee.id,
                    annual_salary_minor=body.annual_salary_minor,
                    effective_from=body.salary_effective_from or body.start_date,
                    created_by_user_id=access.user.id,
                )
            )
            db.flush()
        audit(
            db,
            access.user.id,
            company.id,
            ENTITY,
            employee.id,
            "created",
            employee_number=employee.employee_number,
            salary_set=body.annual_salary_minor is not None,
        )
        return employee

    return _detail(db, access, run(db, action))


def update_employee(
    db: Session, access: AccessContext, employee_id: int, body: schemas.EmployeeUpdate
) -> schemas.Employee:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise not_found()
    require_any(access, employee.company_id, codes.WORKFORCE_EMPLOYEES_MANAGE)
    sent = body.model_dump(exclude_unset=True)
    for key, label in (
        ("first_name", "First name"),
        ("last_name", "Last name"),
        ("job_title", "Job title"),
        ("pay_group", "Pay group"),
    ):
        _non_blank(sent.get(key), label)
    for key in (
        "first_name",
        "last_name",
        "job_title",
        "cost_centre_id",
        "employment_type",
        "pay_group",
        "start_date",
        "status",
    ):
        if key in sent and sent[key] is None:
            raise ApiError(422, "invalid_field", f"{key} cannot be null.")

    def action() -> Employee:
        _check_refs(
            db,
            employee.company_id,
            sent.get("cost_centre_id"),
            sent.get("department_id"),
            sent.get("line_manager_employee_id"),
            sent.get("user_id"),
            employee.id,
        )
        before = {key: getattr(employee, key) for key in sent}
        for key, value in sent.items():
            setattr(employee, key, value)
        if "cost_centre_id" in sent:
            employee.department_id = db.get(CostCentre, employee.cost_centre_id).department_id
        if employee.status == "leaver" and employee.leave_date is None:
            raise ApiError(422, "leave_date_required", "A leaver needs a leave date.")
        if employee.status == "active" and employee.leave_date is not None and "status" in sent:
            employee.leave_date = None
        if employee.leave_date is not None and employee.leave_date < employee.start_date:
            raise ApiError(422, "invalid_date", "The leave date is before the start date.")
        db.flush()
        audit(
            db,
            access.user.id,
            employee.company_id,
            ENTITY,
            employee.id,
            "updated",
            employee_number=employee.employee_number,
            changed={key: [str(before[key]), str(value)] for key, value in sent.items()},
        )
        return employee

    return _detail(db, access, run(db, action))


def change_salary(
    db: Session, access: AccessContext, employee_id: int, body: schemas.SalaryChange
) -> schemas.Employee:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise not_found()
    require_any(access, employee.company_id, codes.WORKFORCE_EMPLOYEES_MANAGE)

    def action() -> Employee:
        if employee.status != "active":
            raise ApiError(409, "invalid_status", "Only an active employee's salary can change.")
        if db.scalars(
            select(EmployeeSalary.id).where(
                EmployeeSalary.employee_id == employee.id,
                EmployeeSalary.effective_from == body.effective_from,
            )
        ).first():
            raise ApiError(
                409, "salary_exists", "A salary with that effective date already exists."
            )
        previous = _salaries(db, [employee.id], body.effective_from).get(employee.id)
        db.add(
            EmployeeSalary(
                employee_id=employee.id,
                annual_salary_minor=body.annual_salary_minor,
                effective_from=body.effective_from,
                created_by_user_id=access.user.id,
            )
        )
        db.flush()
        audit(
            db,
            access.user.id,
            employee.company_id,
            ENTITY,
            employee.id,
            "salary_changed",
            employee_number=employee.employee_number,
            from_minor=previous,
            to_minor=body.annual_salary_minor,
            effective_from=body.effective_from.isoformat(),
        )
        return employee

    return _detail(db, access, run(db, action))


# --- overview and rule sets -----------------------------------------------------------------


def workforce(db: Session, access: AccessContext, company_id: int) -> schemas.Workforce:
    require_any(access, company_id, codes.WORKFORCE_EMPLOYEES_READ)
    processed = processed_pay_groups(db, company_id)
    groups = db.execute(
        select(Employee.pay_group, func.count())
        .where(Employee.company_id == company_id)
        .group_by(Employee.pay_group)
        .order_by(Employee.pay_group)
    ).all()
    by_status = dict(
        db.execute(
            select(Employee.status, func.count())
            .where(Employee.company_id == company_id)
            .group_by(Employee.status)
        ).all()
    )
    contractors = None
    if codes.CONTRACTORS_READ in held(access, company_id):
        rows = list(
            db.scalars(
                select(Contractor)
                .where(Contractor.company_id == company_id)
                .order_by(Contractor.code)
            )
        )
        contractors = schemas.ContractorSummary(
            total=len(rows),
            active=sum(1 for c in rows if c.is_active),
            items=[
                schemas.ContractorRow(
                    id=c.id,
                    code=c.code,
                    name=c.name,
                    engagement_type=c.engagement_type,
                    is_active=c.is_active,
                )
                for c in rows
            ],
        )
    return schemas.Workforce(
        company_id=company_id,
        employees=schemas.EmployeeCounts(
            total=sum(by_status.values()),
            active=by_status.get("active", 0),
            leavers=by_status.get("leaver", 0),
            by_pay_group=[
                schemas.PayGroupRow(
                    pay_group=name,
                    employees=count,
                    processed_in_demo=name in processed,
                    note=PROCESSED if name in processed else NOT_PROCESSED,
                )
                for name, count in groups
            ],
        ),
        contractors=contractors,
        note=WORKFORCE_NOTE,
    )


def rule_sets(db: Session, access: AccessContext, company_id: int) -> schemas.RuleSetPage:
    require_any(access, company_id, codes.PAYROLL_READ)
    used = set(
        db.scalars(select(PayrollRun.rule_set_id).where(PayrollRun.company_id == company_id))
    )
    items = [
        schemas.RuleSet(**{**row, "in_use": row["id"] in used})
        for row in list_rule_sets(db, company_id)
    ]
    return schemas.RuleSetPage(
        items=items, total=len(items), scope_warning=items[-1].scope_warning if items else None
    )
