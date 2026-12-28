"""Day 7 workforce master data: employees, salary history, pay elements, loans and the memo cost
allocation shares (migration 0007, docs/architecture/day-07-plan.md).

Money is integer minor units (the company's functional currency); percentages are 2 dp text. The
rules SQLite can enforce but a model cannot express are triggers created by migration 0007 and
written out there: the cost centre, line manager and project of an employee belong to the
employee's company; an allowance is on account 6020 and a post-tax deduction on 1190 or a 2xxx
account; allocation shares of one employee and date never add up to more than 100.00; salary
history is insert-only.
"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import not_blank, percent_2dp, values_in

EMPLOYMENT_TYPES = ("permanent", "fixed_term")
EMPLOYEE_STATUSES = ("active", "leaver")
PAY_ELEMENT_KINDS = ("allowance", "post_tax_deduction")


class Employee(Base):
    """An employee of one company. `employee_number` (EMP-{CC}-{NNNN}) is also the counterparty
    code of the 2240 / 1190 journal lines that concern the employee."""

    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint(
            "employee_number GLOB 'EMP-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]'", name="number_format"
        ),
        CheckConstraint(values_in("employment_type", EMPLOYMENT_TYPES), name="employment_values"),
        CheckConstraint(values_in("status", EMPLOYEE_STATUSES), name="status_values"),
        CheckConstraint(not_blank("first_name"), name="first_name_not_blank"),
        CheckConstraint(not_blank("last_name"), name="last_name_not_blank"),
        CheckConstraint(not_blank("pay_group"), name="pay_group_not_blank"),
        CheckConstraint("leave_date IS NULL OR leave_date >= start_date", name="leave_after_start"),
        CheckConstraint("status <> 'leaver' OR leave_date IS NOT NULL", name="leaver_has_date"),
        CheckConstraint(
            "line_manager_employee_id IS NULL OR line_manager_employee_id <> id",
            name="not_own_manager",
        ),
        Index("ix_employees_company_id_status", "company_id", "status"),
        Index("ix_employees_company_id_pay_group", "company_id", "pay_group"),
        Index("ix_employees_line_manager_employee_id", "line_manager_employee_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    employee_number: Mapped[str] = mapped_column(String(20), unique=True)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    job_title: Mapped[str] = mapped_column(String(150))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    cost_centre_id: Mapped[int] = mapped_column(ForeignKey("cost_centres.id"))
    employment_type: Mapped[str] = mapped_column(String(12))
    pay_group: Mapped[str] = mapped_column(String(30))
    start_date: Mapped[date]
    leave_date: Mapped[date | None]
    status: Mapped[str] = mapped_column(String(10), default="active", server_default="active")
    line_manager_employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class EmployeeSalary(Base):
    """Salary history: one row per effective date, insert-only (a change is a new row)."""

    __tablename__ = "employee_salaries"
    __table_args__ = (
        UniqueConstraint("employee_id", "effective_from"),
        CheckConstraint("annual_salary_minor > 0", name="salary_positive"),
        Index("ix_employee_salaries_employee_id", "employee_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    annual_salary_minor: Mapped[int]
    effective_from: Mapped[date]
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class EmployeeLoan(Base):
    """A loan to an employee (e.g. a season ticket loan); its ledger account is 1190."""

    __tablename__ = "employee_loans"
    __table_args__ = (
        CheckConstraint("balance_bf_minor >= 0", name="balance_bf_non_negative"),
        CheckConstraint(not_blank("description"), name="description_not_blank"),
        Index("ix_employee_loans_employee_id", "employee_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    description: Mapped[str] = mapped_column(String(200))
    balance_bf_minor: Mapped[int]
    bf_date: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class EmployeePayElement(Base):
    """A standard monthly allowance or post-tax deduction (a deduction may repay a loan)."""

    __tablename__ = "employee_pay_elements"
    __table_args__ = (
        CheckConstraint(values_in("kind", PAY_ELEMENT_KINDS), name="kind_values"),
        CheckConstraint("monthly_minor > 0", name="monthly_positive"),
        CheckConstraint(not_blank("name"), name="name_not_blank"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from", name="to_after_from"
        ),
        CheckConstraint(
            "employee_loan_id IS NULL OR kind = 'post_tax_deduction'",
            name="loan_only_on_deductions",
        ),
        Index("ix_employee_pay_elements_employee_id", "employee_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(100))
    monthly_minor: Mapped[int]
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    employee_loan_id: Mapped[int | None] = mapped_column(ForeignKey("employee_loans.id"))
    effective_from: Mapped[date]
    effective_to: Mapped[date | None]


class EmployeeCostAllocation(Base):
    """Memo allocation share of an employee's cost to a cost centre (and optionally a project).
    Never posted. The shares of one employee and effective date add up to 100.00 (the database
    refuses more; the engine requires exactly 100.00)."""

    __tablename__ = "employee_cost_allocations"
    __table_args__ = (
        CheckConstraint(
            percent_2dp("share", low=0, high=100, low_open=True, high_open=False),
            name="share_format",
        ),
        Index(
            "ix_employee_cost_allocations_employee_id_effective_from",
            "employee_id",
            "effective_from",
        ),
        Index(
            "ix_employee_cost_allocations_project_id",
            "project_id",
            sqlite_where=text("project_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    cost_centre_id: Mapped[int] = mapped_column(ForeignKey("cost_centres.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    share: Mapped[str] = mapped_column(String(6))
    effective_from: Mapped[date]
