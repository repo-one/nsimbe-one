"""Day 8 FP&A tables: budgets, budget lines, forecast versions and lines, what-if scenarios and
their assumptions (migration 0008, docs/architecture/day-08-plan.md).

Money is integer minor units in the company's functional currency, signed in the account's normal
side direction (income and costs are both entered as positive amounts). Percentages are 2-dp text.
Nothing here is a balance: actual figures are always read from `ledger_entries`; a forecast line
exists only for periods after the version's actuals-through period (plan D4).

The rules a model cannot express are triggers written out in migration 0008: a budget or forecast
version is inserted as a draft, moves only along legal status steps, and an approved one is frozen
(also as CHECKs: the approver differs from the preparer); lines belong to the company and fiscal
year of their parent, sit on P&L accounts only, forecast lines fall after the actuals-through
period, and lines (and a version's assumptions) change only while the parent is a draft.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import exactly_one, not_blank, values_in

WORKFLOW_STATUSES = ("draft", "submitted", "approved", "rejected")
PL_ACCOUNT_TYPES = ("income", "cost_of_sales", "expense", "finance")
SCENARIO_DRIVERS = ("revenue_pct", "cost_of_sales_pct", "payroll_pct", "overheads_pct")


def signed_percent_2dp(column: str, *, low: int = -100, high: int = 1000) -> str:
    """A signed percentage text with exactly 2 decimals ('5.00', '-12.50') within low..high."""
    body = f"(CASE WHEN substr({column}, 1, 1) = '-' THEN substr({column}, 2) ELSE {column} END)"
    return (
        f"{body} GLOB '[0-9]*' AND {body} NOT GLOB '*[^0-9.]*' AND {body} NOT GLOB '*.*.*' "
        f"AND {body} GLOB '*[0-9].[0-9][0-9]' "
        f"AND CAST({column} AS REAL) BETWEEN {low} AND {high}"
    )


def _workflow_checks() -> tuple[CheckConstraint, ...]:
    """The CHECKs a budget and a forecast version share."""
    return (
        CheckConstraint(values_in("status", WORKFLOW_STATUSES), name="status_values"),
        CheckConstraint(not_blank("code"), name="code_not_blank"),
        CheckConstraint(not_blank("name"), name="name_not_blank"),
        CheckConstraint("fiscal_year BETWEEN 2000 AND 2100", name="fiscal_year_range"),
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint(
            "status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)",
            name="approved_has_approver",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL "
            "AND reject_reason IS NOT NULL AND length(trim(reject_reason)) > 0)",
            name="rejected_has_who_and_why",
        ),
    )


class Budget(Base):
    """A budget for one company and fiscal year. At most one is approved per company and year."""

    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("company_id", "fiscal_year", "code"),
        *_workflow_checks(),
        Index(
            "uq_budgets_company_id_fiscal_year_approved",
            "company_id",
            "fiscal_year",
            unique=True,
            sqlite_where=text("status = 'approved'"),
        ),
        Index("ix_budgets_company_id_status", "company_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    fiscal_year: Mapped[int]
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(150))
    status: Mapped[str] = mapped_column(String(10), default="draft", server_default="draft")
    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prepared_at: Mapped[datetime] = mapped_column(default=utc_now)
    submitted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    reject_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class BudgetLine(Base):
    """One account and month of a budget (P&L accounts only; amount in the normal side)."""

    __tablename__ = "budget_lines"
    __table_args__ = (
        UniqueConstraint("budget_id", "account_id", "period_id"),
        Index("ix_budget_lines_account_id", "account_id"),
        Index("ix_budget_lines_period_id", "period_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    budget_id: Mapped[int] = mapped_column(ForeignKey("budgets.id"))
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    amount_minor: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class ForecastVersion(Base):
    """A forecast of record (draft until approved): live actuals through
    `actuals_through_period_id`, stored forecast lines after it."""

    __tablename__ = "forecast_versions"
    __table_args__ = (
        UniqueConstraint("code"),
        *_workflow_checks(),
        CheckConstraint(
            "copied_from_id IS NULL OR copied_from_id <> id", name="not_copied_from_itself"
        ),
        Index("ix_forecast_versions_company_id_fiscal_year", "company_id", "fiscal_year"),
        Index("ix_forecast_versions_base_budget_id", "base_budget_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    fiscal_year: Mapped[int]
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(150))
    base_budget_id: Mapped[int] = mapped_column(ForeignKey("budgets.id"))
    copied_from_id: Mapped[int | None] = mapped_column(ForeignKey("forecast_versions.id"))
    actuals_through_period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    status: Mapped[str] = mapped_column(String(10), default="draft", server_default="draft")
    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prepared_at: Mapped[datetime] = mapped_column(default=utc_now)
    submitted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None]
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    reject_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class ForecastLine(Base):
    """One account and month after the version's actuals-through period."""

    __tablename__ = "forecast_lines"
    __table_args__ = (
        UniqueConstraint("version_id", "account_id", "period_id"),
        Index("ix_forecast_lines_account_id", "account_id"),
        Index("ix_forecast_lines_period_id", "period_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("forecast_versions.id"))
    account_id: Mapped[int] = mapped_column(ForeignKey("chart_of_accounts.id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    amount_minor: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class ForecastScenario(Base):
    """A what-if on a base forecast version, apart from the versions of record; never posted."""

    __tablename__ = "forecast_scenarios"
    __table_args__ = (
        UniqueConstraint("company_id", "code"),
        CheckConstraint(not_blank("code"), name="code_not_blank"),
        CheckConstraint(not_blank("name"), name="name_not_blank"),
        Index("ix_forecast_scenarios_base_version_id", "base_version_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    base_version_id: Mapped[int] = mapped_column(ForeignKey("forecast_versions.id"))
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(150))
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class ForecastAssumption(Base):
    """A driver percentage from a month, on a forecast version or on a scenario (exactly one)."""

    __tablename__ = "forecast_assumptions"
    __table_args__ = (
        CheckConstraint(exactly_one("version_id", "scenario_id"), name="one_owner"),
        CheckConstraint(values_in("driver", SCENARIO_DRIVERS), name="driver_values"),
        CheckConstraint(signed_percent_2dp("value_pct"), name="value_pct_format"),
        Index("ix_forecast_assumptions_version_id", "version_id"),
        Index("ix_forecast_assumptions_scenario_id", "scenario_id"),
        Index("ix_forecast_assumptions_from_period_id", "from_period_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int | None] = mapped_column(ForeignKey("forecast_versions.id"))
    scenario_id: Mapped[int | None] = mapped_column(ForeignKey("forecast_scenarios.id"))
    driver: Mapped[str] = mapped_column(String(30))
    value_pct: Mapped[str] = mapped_column(String(10))
    from_period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
