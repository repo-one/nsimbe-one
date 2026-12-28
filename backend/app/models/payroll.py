"""Day 7 payroll tables: the stored (illustrative) rule set, payroll runs, run membership and
overtime inputs, payslip components and the memo cost allocation of a run (migration 0007,
docs/architecture/day-07-plan.md).

Money is integer minor units; hours are centi-hours; rates and shares are text. Deductions are
folded into `payroll_components` (one row per run, employee and component key). The rules a model
cannot express are triggers written out in migration 0007: a run is inserted as a draft, moves only
along legal status steps, is frozen once approved (only the net-pay link and `paid` may follow) and
is never deleted once pending approval; its approval needs a posted `payroll` journal of its
company; its inputs, components and allocation lines change only while the run is draft or
calculated; a rule set used by a run is immutable.
"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import not_blank, percent_2dp, percent_text, positive_decimal_text, values_in

PAYROLL_RUN_STATUSES = ("draft", "calculated", "pending_approval", "approved", "paid", "rejected")
NET_PAY_MODES = ("posted", "adopted")

# Illustrative payroll percentages: up to 2 dp between 0 and 100.
_PCT_COLUMNS = (
    "employee_pension_pct",
    "employer_pension_pct",
    "income_tax_pct",
    "employee_nic_pct",
    "employer_nic_pct",
)
_THRESHOLD_COLUMNS = (
    "income_tax_threshold_minor",
    "employee_nic_threshold_minor",
    "employer_nic_threshold_minor",
)
RUN_TOTAL_COLUMNS = (
    "total_gross_minor",
    "total_overtime_minor",
    "total_allowances_minor",
    "total_employee_deductions_minor",
    "total_net_pay_minor",
    "total_employer_nic_minor",
    "total_employer_pension_minor",
    "total_employer_cost_minor",
)


class PayrollRuleSet(Base):
    """A stored payroll rule set. Illustrative, not statutory (`is_illustrative` is always 1);
    the engines read it, never constants. Immutable once a run uses it."""

    __tablename__ = "payroll_rule_sets"
    __table_args__ = (
        CheckConstraint("is_illustrative = 1", name="is_illustrative_only"),
        CheckConstraint(not_blank("code"), name="code_not_blank"),
        CheckConstraint(not_blank("label"), name="label_not_blank"),
        CheckConstraint(not_blank("scope_warning"), name="scope_warning_not_blank"),
        CheckConstraint("hours_divisor > 0", name="hours_divisor_positive"),
        CheckConstraint(positive_decimal_text("overtime_multiplier", 10), name="multiplier_format"),
        *(
            CheckConstraint(percent_text(column, 100), name=f"{column}_format")
            for column in _PCT_COLUMNS
        ),
        *(
            CheckConstraint(f"{column} >= 0", name=f"{column}_non_negative")
            for column in _THRESHOLD_COLUMNS
        ),
        Index("ix_payroll_rule_sets_company_id", "company_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(40), unique=True)
    label: Mapped[str] = mapped_column(String(150))
    is_illustrative: Mapped[bool] = mapped_column(default=True, server_default="1")
    effective_from: Mapped[date]
    hours_divisor: Mapped[int]
    overtime_multiplier: Mapped[str] = mapped_column(String(10))
    employee_pension_pct: Mapped[str] = mapped_column(String(6))
    employer_pension_pct: Mapped[str] = mapped_column(String(6))
    income_tax_pct: Mapped[str] = mapped_column(String(6))
    income_tax_threshold_minor: Mapped[int]
    employee_nic_pct: Mapped[str] = mapped_column(String(6))
    employee_nic_threshold_minor: Mapped[int]
    employer_nic_pct: Mapped[str] = mapped_column(String(6))
    employer_nic_threshold_minor: Mapped[int]
    scope_warning: Mapped[str] = mapped_column(Text)


class PayrollRun(Base):
    __tablename__ = "payroll_runs"
    __table_args__ = (
        CheckConstraint(values_in("status", PAYROLL_RUN_STATUSES), name="status_values"),
        CheckConstraint(
            "net_pay_mode IS NULL OR " + values_in("net_pay_mode", NET_PAY_MODES),
            name="net_pay_mode_values",
        ),
        CheckConstraint(not_blank("run_number"), name="run_number_not_blank"),
        CheckConstraint(not_blank("pay_group"), name="pay_group_not_blank"),
        CheckConstraint("pay_period_end >= pay_period_start", name="period_end_after_start"),
        CheckConstraint(
            " AND ".join(f"{column} >= 0" for column in ("employee_count", *RUN_TOTAL_COLUMNS)),
            name="totals_non_negative",
        ),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint(
            "status NOT IN ('approved', 'paid') OR "
            "(approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL "
            "AND journal_id IS NOT NULL)",
            name="approved_has_approver_and_journal",
        ),
        CheckConstraint(
            "status <> 'paid' OR (net_pay_journal_id IS NOT NULL AND net_pay_mode IS NOT NULL)",
            name="paid_has_net_pay_journal",
        ),
        CheckConstraint(
            "(net_pay_journal_id IS NULL) = (net_pay_mode IS NULL)",
            name="net_pay_mode_with_journal",
        ),
        CheckConstraint(
            "adopted_by_user_id IS NULL OR net_pay_mode = 'adopted'",
            name="adopter_only_when_adopted",
        ),
        CheckConstraint(
            "net_pay_mode IS NOT 'adopted' OR (adopted_by_user_id IS NOT NULL "
            "AND adopted_at IS NOT NULL)",
            name="adopted_has_adopter",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (rejected_by_user_id IS NOT NULL "
            "AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)",
            name="rejected_has_who_and_why",
        ),
        CheckConstraint(
            "journal_id IS NULL OR net_pay_journal_id IS NULL OR journal_id <> net_pay_journal_id",
            name="journals_differ",
        ),
        Index("ix_payroll_runs_company_id_status", "company_id", "status"),
        Index("ix_payroll_runs_period_id", "period_id"),
        Index(
            "uq_payroll_runs_company_id_pay_group_period_id_live",
            "company_id",
            "pay_group",
            "period_id",
            unique=True,
            sqlite_where=text("status <> 'rejected'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    run_number: Mapped[str] = mapped_column(String(30), unique=True)
    pay_group: Mapped[str] = mapped_column(String(30))
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    pay_period_start: Mapped[date]
    pay_period_end: Mapped[date]
    pay_date: Mapped[date]
    gl_date: Mapped[date]
    bank_account_id: Mapped[int] = mapped_column(ForeignKey("bank_accounts.id"))
    rule_set_id: Mapped[int] = mapped_column(ForeignKey("payroll_rule_sets.id"))
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    employee_count: Mapped[int] = mapped_column(default=0, server_default="0")
    total_gross_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    total_overtime_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    total_allowances_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    total_employee_deductions_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    total_net_pay_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    total_employer_nic_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    total_employer_pension_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    total_employer_cost_minor: Mapped[int] = mapped_column(default=0, server_default="0")
    journal_id: Mapped[int | None] = mapped_column(ForeignKey("journal_headers.id"), unique=True)
    net_pay_journal_id: Mapped[int | None] = mapped_column(
        ForeignKey("journal_headers.id"), unique=True
    )
    net_pay_mode: Mapped[str | None] = mapped_column(String(10))
    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prepared_at: Mapped[datetime] = mapped_column(default=utc_now)
    calculated_at: Mapped[datetime | None]
    submitted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    adopted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    adopted_at: Mapped[datetime | None]
    paid_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class PayrollEmployee(Base):
    """Run membership and the run's input for one employee (overtime hours, centi-hours)."""

    __tablename__ = "payroll_employees"
    __table_args__ = (
        UniqueConstraint("run_id", "employee_id"),
        CheckConstraint("overtime_hours_centi >= 0", name="overtime_non_negative"),
        Index("ix_payroll_employees_employee_id", "employee_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("payroll_runs.id"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    overtime_hours_centi: Mapped[int] = mapped_column(default=0, server_default="0")


class PayrollComponent(Base):
    """One payslip line: a component key (e.g. salary, income_tax, net_pay) and its amount."""

    __tablename__ = "payroll_components"
    __table_args__ = (
        UniqueConstraint("run_id", "employee_id", "component"),
        CheckConstraint(
            "component GLOB '[a-z]*' AND component NOT GLOB '*[^a-z_]*'", name="component_format"
        ),
        CheckConstraint("amount_minor >= 0", name="amount_non_negative"),
        Index("ix_payroll_components_employee_id", "employee_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("payroll_runs.id"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    component: Mapped[str] = mapped_column(String(40))
    amount_minor: Mapped[int]


class PayrollCostAllocation(Base):
    """Memo allocation of one employee's employer cost in a run (not posted)."""

    __tablename__ = "payroll_cost_allocations"
    __table_args__ = (
        CheckConstraint(
            percent_2dp("share", low=0, high=100, low_open=True, high_open=False),
            name="share_format",
        ),
        CheckConstraint("amount_minor >= 0", name="amount_non_negative"),
        Index("ix_payroll_cost_allocations_run_id", "run_id"),
        Index("ix_payroll_cost_allocations_employee_id", "employee_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("payroll_runs.id"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    cost_centre_id: Mapped[int] = mapped_column(ForeignKey("cost_centres.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"))
    share: Mapped[str] = mapped_column(String(6))
    amount_minor: Mapped[int]
