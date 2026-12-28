"""Workforce (Day 7): employees, salary changes, the workforce overview and payroll rule sets."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, RowId, Search
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import workforce as schemas
from app.services import workforce as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
EmployeeStatusFilter = Annotated[Literal["active", "leaver"] | None, Query()]
PayGroupFilter = Annotated[str | None, Query(max_length=30)]


@router.get(
    "/employees",
    response_model=schemas.EmployeePage,
    tags=["workforce"],
    summary="List employees",
    description="Employees of one company, by employee number (needs `workforce.employees.read` "
    "there). `q` matches the number, name or job title. Pay fields (`annual_salary_minor`) are "
    "null unless the caller holds `payroll.read` (`pay_visible`): project managers and project "
    "accountants see name, role and cost centre only. 250 employees are seeded; only pay groups "
    "with a payroll run are processed in the demo (`pay_group_processed`).",
    responses=PROTECTED,
)
def list_employees(
    company_id: CompanyId,
    q: Search = None,
    status: EmployeeStatusFilter = None,
    pay_group: PayGroupFilter = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_employees(db, access, company_id, q, status, pay_group, limit, offset)


@router.get(
    "/employees/me",
    response_model=schemas.Employee,
    tags=["workforce"],
    summary="Get my own employee record",
    description="The caller's own linked employee in the company, same shape as `GET "
    "/employees/{id}` (own pay, salary history and payslips included). Needs no workforce "
    "permission, only access to the company; 404 `not_found` when the caller has no linked "
    "employee there or the company is inaccessible. Never returns anyone else's record.",
    responses=PROTECTED,
)
def get_my_employee(company_id: CompanyId, db: Session = Db, access: AccessContext = Access):
    return service.get_my_employee(db, access, company_id)


@router.get(
    "/employees/{employee_id}",
    response_model=schemas.Employee,
    tags=["workforce"],
    summary="Get an employee",
    description="Needs `workforce.employees.read`, or the employee is the caller's own record. "
    "`pay` (salary history, standard pay elements, memo allocation shares, payslips of approved "
    "and paid runs) is null unless the caller holds `payroll.read` or it is their own record.",
    responses=PROTECTED,
)
def get_employee(employee_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_employee(db, access, employee_id)


@router.post(
    "/employees",
    response_model=schemas.Employee,
    status_code=201,
    tags=["workforce"],
    summary="Create an employee",
    description="Needs `workforce.employees.manage`. The number `EMP-{CC}-{NNNN}` is the next in "
    "the company's series. The cost centre must be the company's (the department is the cost "
    "centre's). An optional initial salary is dated `salary_effective_from` (default the start "
    "date). Audited.",
    responses=WRITE,
)
def create_employee(body: schemas.EmployeeCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_employee(db, access, body)


@router.put(
    "/employees/{employee_id}",
    response_model=schemas.Employee,
    tags=["workforce"],
    summary="Edit an employee",
    description="Needs `workforce.employees.manage`. Only the fields sent change; the salary "
    "changes through `POST /employees/{id}/salary`. A leaver needs a leave date. Audited.",
    responses=WRITE,
)
def update_employee(
    employee_id: RowId,
    body: schemas.EmployeeUpdate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_employee(db, access, employee_id, body)


@router.post(
    "/employees/{employee_id}/salary",
    response_model=schemas.Employee,
    status_code=201,
    tags=["workforce"],
    summary="Change an employee's salary",
    description="Needs `workforce.employees.manage`. Adds a salary history row (insert-only) from "
    "`effective_from`; 409 `salary_exists` for a date already used. Audited with the old and new "
    "annual salary.",
    responses=WRITE,
)
def change_salary(
    employee_id: RowId,
    body: schemas.SalaryChange,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.change_salary(db, access, employee_id, body)


@router.get(
    "/workforce",
    response_model=schemas.Workforce,
    tags=["workforce"],
    summary="Workforce overview",
    description="Employees (counts, pay groups and whether each is processed in the demo) and "
    "contractors (Day 3 records; null without `contractors.read`) side by side. Needs "
    "`workforce.employees.read`.",
    responses=PROTECTED,
)
def get_workforce(company_id: CompanyId, db: Session = Db, access: AccessContext = Access):
    return service.workforce(db, access, company_id)


@router.get(
    "/payroll-rule-sets",
    response_model=schemas.RuleSetPage,
    tags=["payroll"],
    summary="Payroll rule sets",
    description="The stored, illustrative (not HMRC) rule sets of the company, read-only: the "
    "engine reads these, never constants. Needs `payroll.read`.",
    responses=PROTECTED,
)
def list_rule_sets(company_id: CompanyId, db: Session = Db, access: AccessContext = Access):
    return service.rule_sets(db, access, company_id)
