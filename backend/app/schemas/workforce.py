"""Workforce schemas (Day 7): employees, the workforce overview and payroll rule sets.

Money is an integer number of minor units in `*_minor` fields (the company's functional currency).
Pay fields (`annual_salary_minor`, `pay`) are null unless the caller holds `payroll.read` in the
employee's company, or the employee is the caller's own record (`pay_visible` says which).
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel

from app.schemas.documents import (
    AMOUNT,
    DAY,
    ID,
    T30,
    T100,
    Body,
    DimensionRef,
    UserRef,
)

EmploymentType = Literal["permanent", "fixed_term"]
EmployeeStatus = Literal["active", "leaver"]
EmployeeAction = Literal["edit", "change_salary"]


class Page[T](BaseModel):
    items: list[T]
    total: int


class EmployeeRef(BaseModel):
    id: int
    employee_number: str
    full_name: str
    job_title: str


class SalaryRow(BaseModel):
    id: int
    annual_salary_minor: int
    effective_from: date


class PayElementRow(BaseModel):
    id: int
    kind: Literal["allowance", "post_tax_deduction"]
    name: str
    monthly_minor: int
    account_code: str
    employee_loan_id: int | None
    effective_from: date
    effective_to: date | None


class AllocationShare(BaseModel):
    """A memo allocation share (decision D3): never posted, not in project actual cost."""

    cost_centre: DimensionRef
    project: DimensionRef | None
    share: str
    effective_from: date


class PayslipRef(BaseModel):
    run_id: int
    run_number: str
    pay_date: date
    status: str


class EmployeePay(BaseModel):
    salary_history: list[SalaryRow]
    pay_elements: list[PayElementRow]
    allocations: list[AllocationShare]
    payslips: list[PayslipRef]
    allocation_label: str


class EmployeeSummary(BaseModel):
    id: int
    company_id: int
    employee_number: str
    first_name: str
    last_name: str
    full_name: str
    job_title: str
    department: DimensionRef
    cost_centre: DimensionRef
    employment_type: EmploymentType
    pay_group: str
    pay_group_processed: bool
    pay_group_note: str | None
    status: EmployeeStatus
    start_date: date
    leave_date: date | None
    line_manager: EmployeeRef | None
    has_linked_user: bool
    pay_visible: bool
    annual_salary_minor: int | None
    currency_code: str
    allowed_actions: list[EmployeeAction]


class Employee(EmployeeSummary):
    pay: EmployeePay | None
    scope_warning: str | None = None


class EmployeePage(Page[EmployeeSummary]):
    pay_visible: bool


class _EmployeeFields(Body):
    first_name: T100
    last_name: T100
    job_title: T100
    cost_centre_id: ID
    department_id: ID | None = None
    employment_type: EmploymentType
    pay_group: T30
    start_date: DAY
    line_manager_employee_id: ID | None = None
    user_id: ID | None = None


class EmployeeCreate(_EmployeeFields):
    company_id: ID
    annual_salary_minor: AMOUNT | None = None
    salary_effective_from: DAY | None = None


class EmployeeUpdate(Body):
    """Fields the client sends change; `leave_date` (with `status` leaver) ends the employment.
    The company, the number and the salary (use `POST /employees/{id}/salary`) never change here."""

    first_name: T100 | None = None
    last_name: T100 | None = None
    job_title: T100 | None = None
    cost_centre_id: ID | None = None
    department_id: ID | None = None
    employment_type: EmploymentType | None = None
    pay_group: T30 | None = None
    start_date: DAY | None = None
    line_manager_employee_id: ID | None = None
    user_id: ID | None = None
    leave_date: DAY | None = None
    status: EmployeeStatus | None = None


class SalaryChange(Body):
    annual_salary_minor: AMOUNT
    effective_from: DAY


# --- workforce overview ---------------------------------------------------------------------


class PayGroupRow(BaseModel):
    pay_group: str
    employees: int
    processed_in_demo: bool
    note: str


class ContractorRow(BaseModel):
    id: int
    code: str
    name: str
    engagement_type: str
    is_active: bool


class EmployeeCounts(BaseModel):
    total: int
    active: int
    leavers: int
    by_pay_group: list[PayGroupRow]


class ContractorSummary(BaseModel):
    total: int
    active: int
    items: list[ContractorRow]


class Workforce(BaseModel):
    company_id: int
    employees: EmployeeCounts
    contractors: ContractorSummary | None  # null without `contractors.read`
    note: str


# --- payroll rule sets ----------------------------------------------------------------------


class RuleSet(BaseModel):
    id: int
    company_id: int
    code: str
    label: str
    effective_from: date
    hours_divisor: int
    overtime_multiplier: str
    employee_pension_pct: str
    employer_pension_pct: str
    income_tax_pct: str
    income_tax_threshold_minor: int
    employee_nic_pct: str
    employee_nic_threshold_minor: int
    employer_nic_pct: str
    employer_nic_threshold_minor: int
    is_illustrative: bool
    scope_warning: str
    in_use: bool


class RuleSetPage(Page[RuleSet]):
    scope_warning: str | None


__all__ = ["UserRef"]
