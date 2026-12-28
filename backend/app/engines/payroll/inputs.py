"""What a payroll run reads about an employee: eligibility, salary, allowances, deductions.

Assumptions (stated, illustrative payroll): an employee is on a run when active in the run's
company and pay group with a start date on or before the period end and no leave date before the
period start; salary is the history row in force on the period end; allowances and post-tax
deductions are the pay elements in force at any time in the period. Nothing is pro-rated (starters,
leavers and mid-month changes are paid a whole month).
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.models import (
    ChartOfAccount,
    Employee,
    EmployeePayElement,
    EmployeeSalary,
)


@dataclass(frozen=True)
class PayElement:
    id: int
    kind: str
    name: str
    amount_minor: int
    account_code: str
    employee_loan_id: int | None


def eligible_employees(
    session: Session, company_id: int, pay_group: str, start: date, end: date
) -> list[Employee]:
    return list(
        session.scalars(
            select(Employee)
            .where(
                Employee.company_id == company_id,
                Employee.pay_group == pay_group,
                Employee.status == "active",
                Employee.start_date <= end,
                or_(Employee.leave_date.is_(None), Employee.leave_date >= start),
            )
            .order_by(Employee.employee_number)
        )
    )


def salary_on(session: Session, employee: Employee, on: date) -> int:
    row = session.scalars(
        select(EmployeeSalary)
        .where(EmployeeSalary.employee_id == employee.id, EmployeeSalary.effective_from <= on)
        .order_by(EmployeeSalary.effective_from.desc())
    ).first()
    if row is None:
        raise DocumentError(
            "no_salary",
            f"Employee {employee.employee_number} has no salary in force on {on}.",
            422,
            {"employee_number": employee.employee_number},
        )
    return row.annual_salary_minor


def pay_elements(session: Session, employee: Employee, start: date, end: date) -> list[PayElement]:
    rows = session.execute(
        select(EmployeePayElement, ChartOfAccount.code)
        .join(ChartOfAccount, ChartOfAccount.id == EmployeePayElement.account_id)
        .where(
            EmployeePayElement.employee_id == employee.id,
            EmployeePayElement.effective_from <= end,
            or_(
                EmployeePayElement.effective_to.is_(None), EmployeePayElement.effective_to >= start
            ),
        )
        .order_by(EmployeePayElement.id)
    ).all()
    return [
        PayElement(
            id=element.id,
            kind=element.kind,
            name=element.name,
            amount_minor=element.monthly_minor,
            account_code=code,
            employee_loan_id=element.employee_loan_id,
        )
        for element, code in rows
    ]


def allowances_total(elements: list[PayElement]) -> int:
    return sum(item.amount_minor for item in elements if item.kind == "allowance")


def deductions_total(elements: list[PayElement]) -> int:
    return sum(item.amount_minor for item in elements if item.kind == "post_tax_deduction")
