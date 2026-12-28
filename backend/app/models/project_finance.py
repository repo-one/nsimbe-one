"""Day 6 project finance tables: budgets, take-on (brought forward) history, variations, forecasts,
work in progress and retention releases (migration 0006, docs/architecture/day-06-plan.md).

Money is integer minor units in the company's functional currency. The rules that SQLite can
enforce but a model cannot express are triggers created by migration 0006: created pending, an
approved / posted / rejected record is frozen and a decided one is never deleted, the lines of a
decided budget, forecast or take-on are frozen, a take-on is dated in a closed period of the
project's company, a budget total equals its lines when it is approved, a retention release is
posted only against its approved release invoice. The statements are written out in the migration.
"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import percent_2dp, values_in

# Cost categories (docs/architecture/day-06-plan.md AC4). Actual costs and take-on costs use the
# five real categories; budgets and forecasts may also hold a contingency line.
PROJECT_COST_CATEGORIES = ("materials", "subcontract", "labour", "plant_and_preliminaries", "other")
BUDGET_CATEGORIES = (*PROJECT_COST_CATEGORIES, "contingency")
FORECAST_CATEGORIES = BUDGET_CATEGORIES

BUDGET_TYPES = ("original",)
PROJECT_FINANCE_STATUSES = ("pending_approval", "approved", "rejected")
BUDGET_STATUSES = TAKE_ON_STATUSES = VARIATION_STATUSES = PROJECT_FINANCE_STATUSES
FORECAST_STATUSES = WIP_STATUSES = PROJECT_FINANCE_STATUSES
RETENTION_STATUSES = ("pending_approval", "posted", "rejected")
CERTIFICATE_TYPES = ("practical_completion", "making_good_defects")
TAKE_ON_REVENUE_KINDS = ("billed",)
BILLING_BASES = ("milestones", "applications")
INVOICE_KINDS = ("standard", "retention_release")

# Contract retention terms (percentages are 2 dp text).
RETENTION_RATE_MAX = 20
DEFECTS_PERIOD_MAX_MONTHS = 60
DEFAULT_RETENTION_RATE = "0.00"
DEFAULT_RELEASE_1_SHARE = "50.00"
DEFAULT_DEFECTS_PERIOD_MONTHS = 12

RETENTION_RATE_CHECK = percent_2dp(
    "retention_rate", low=0, high=RETENTION_RATE_MAX, low_open=False, high_open=False
)
RELEASE_SHARE_CHECK = percent_2dp(
    "retention_release_1_share", low=0, high=100, low_open=True, high_open=True
)


def decision_checks(final_status: str) -> tuple[CheckConstraint, ...]:
    """Segregation of duties and decision-column consistency; `final_status` is the success state
    ('approved', or 'posted' for retention releases)."""
    return (
        CheckConstraint("approved_by_user_id <> prepared_by_user_id", name="approver_not_preparer"),
        CheckConstraint("rejected_by_user_id <> prepared_by_user_id", name="rejector_not_preparer"),
        CheckConstraint(
            f"status <> '{final_status}' OR (approved_by_user_id IS NOT NULL "
            "AND approved_at IS NOT NULL)",
            name=f"{final_status}_has_approver",
        ),
        CheckConstraint(
            f"status = '{final_status}' OR (approved_by_user_id IS NULL AND approved_at IS NULL)",
            name=f"approver_only_when_{final_status}",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (rejected_by_user_id IS NOT NULL "
            "AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)",
            name="rejected_has_who_and_why",
        ),
        CheckConstraint(
            "status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL "
            "AND rejection_reason IS NULL)",
            name="rejector_only_when_rejected",
        ),
    )


class _Decision:
    """Preparer / approver / rejector columns shared by the workflow tables."""

    prepared_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    prepared_at: Mapped[datetime] = mapped_column(default=utc_now)
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    rejected_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    rejected_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(String(500))


_LIVE = text("status <> 'rejected'")


class ProjectBudget(_Decision, Base):
    """The original budget of a project (one live per project); lines by cost category."""

    __tablename__ = "project_budgets"
    __table_args__ = (
        CheckConstraint(values_in("budget_type", BUDGET_TYPES), name="budget_type_values"),
        CheckConstraint(values_in("status", BUDGET_STATUSES), name="status_values"),
        CheckConstraint("total_minor > 0", name="total_positive"),
        *decision_checks("approved"),
        Index("ix_project_budgets_project_id_status", "project_id", "status"),
        Index(
            "uq_project_budgets_project_id_budget_type_live",
            "project_id",
            "budget_type",
            unique=True,
            sqlite_where=_LIVE,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    budget_type: Mapped[str] = mapped_column(String(10), default="original")
    total_minor: Mapped[int]
    status: Mapped[str] = mapped_column(
        String(20), default="pending_approval", server_default="pending_approval"
    )
    notes: Mapped[str | None] = mapped_column(String(500))


class ProjectBudgetLine(Base):
    __tablename__ = "project_budget_lines"
    __table_args__ = (
        UniqueConstraint("budget_id", "category"),
        CheckConstraint(values_in("category", BUDGET_CATEGORIES), name="category_values"),
        CheckConstraint("amount_minor >= 0", name="amount_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    budget_id: Mapped[int] = mapped_column(ForeignKey("project_budgets.id"))
    category: Mapped[str] = mapped_column(String(25))
    amount_minor: Mapped[int]


class ProjectTakeOn(_Decision, Base):
    """Pre-go-live job-cost history of a project (brought forward; a sub-ledger record)."""

    __tablename__ = "project_take_ons"
    __table_args__ = (
        CheckConstraint(values_in("status", TAKE_ON_STATUSES), name="status_values"),
        CheckConstraint("length(trim(reference)) > 0", name="reference_not_blank"),
        *decision_checks("approved"),
        Index("ix_project_take_ons_project_id_status", "project_id", "status"),
        Index(
            "uq_project_take_ons_project_id_live",
            "project_id",
            unique=True,
            sqlite_where=_LIVE,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    take_on_date: Mapped[date]
    reference: Mapped[str] = mapped_column(String(50))
    notes: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(
        String(20), default="pending_approval", server_default="pending_approval"
    )


class ProjectCost(Base):
    """Cost to date brought forward, by category (no contingency)."""

    __tablename__ = "project_costs"
    __table_args__ = (
        CheckConstraint(values_in("category", PROJECT_COST_CATEGORIES), name="category_values"),
        CheckConstraint("amount_minor >= 0", name="amount_non_negative"),
        Index("ix_project_costs_take_on_id", "take_on_id"),
        Index("ix_project_costs_project_id", "project_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    take_on_id: Mapped[int] = mapped_column(ForeignKey("project_take_ons.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    category: Mapped[str] = mapped_column(String(25))
    amount_minor: Mapped[int]
    description: Mapped[str | None] = mapped_column(String(200))


class ProjectRevenue(Base):
    """Revenue brought forward (billed to date)."""

    __tablename__ = "project_revenue"
    __table_args__ = (
        CheckConstraint(values_in("kind", TAKE_ON_REVENUE_KINDS), name="kind_values"),
        CheckConstraint("amount_minor >= 0", name="amount_non_negative"),
        Index("ix_project_revenue_take_on_id", "take_on_id"),
        Index("ix_project_revenue_project_id", "project_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    take_on_id: Mapped[int] = mapped_column(ForeignKey("project_take_ons.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    kind: Mapped[str] = mapped_column(String(10), default="billed")
    amount_minor: Mapped[int]


class ProjectVariation(_Decision, Base):
    """A change to the contract value and / or the cost budget (signed minor units)."""

    __tablename__ = "project_variations"
    __table_args__ = (
        CheckConstraint(values_in("status", VARIATION_STATUSES), name="status_values"),
        CheckConstraint("variation_number GLOB 'VO-*-[0-9][0-9][0-9]'", name="number_format"),
        CheckConstraint("length(trim(description)) > 0", name="description_not_blank"),
        CheckConstraint(
            "revenue_change_minor <> 0 OR cost_change_minor <> 0", name="not_both_zero"
        ),
        *decision_checks("approved"),
        Index("ix_project_variations_project_id_status", "project_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    contract_id: Mapped[int | None] = mapped_column(ForeignKey("contracts.id"))
    variation_number: Mapped[str] = mapped_column(String(30), unique=True)
    description: Mapped[str] = mapped_column(String(300))
    revenue_change_minor: Mapped[int]
    cost_change_minor: Mapped[int]
    effective_on: Mapped[date]
    status: Mapped[str] = mapped_column(
        String(20), default="pending_approval", server_default="pending_approval"
    )


class ProjectForecast(_Decision, Base):
    """Uncommitted estimate to complete by category; the figures are snapshotted on approval."""

    __tablename__ = "project_forecasts"
    __table_args__ = (
        CheckConstraint(values_in("status", FORECAST_STATUSES), name="status_values"),
        CheckConstraint(
            "status <> 'approved' OR (actual_minor IS NOT NULL AND committed_minor IS NOT NULL "
            "AND uncommitted_minor IS NOT NULL AND eac_minor IS NOT NULL "
            "AND revised_margin_minor IS NOT NULL)",
            name="approved_has_snapshot",
        ),
        CheckConstraint(
            "(committed_minor IS NULL OR committed_minor >= 0) "
            "AND (uncommitted_minor IS NULL OR uncommitted_minor >= 0)",
            name="snapshot_non_negative",
        ),
        *decision_checks("approved"),
        Index("ix_project_forecasts_project_id_forecast_date", "project_id", "forecast_date"),
        Index("ix_project_forecasts_project_id_status", "project_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    forecast_date: Mapped[date]
    commentary: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(
        String(20), default="pending_approval", server_default="pending_approval"
    )
    actual_minor: Mapped[int | None]
    committed_minor: Mapped[int | None]
    uncommitted_minor: Mapped[int | None]
    eac_minor: Mapped[int | None]
    revised_margin_minor: Mapped[int | None]


class ProjectForecastLine(Base):
    __tablename__ = "project_forecast_lines"
    __table_args__ = (
        UniqueConstraint("forecast_id", "category"),
        CheckConstraint(values_in("category", FORECAST_CATEGORIES), name="category_values"),
        CheckConstraint("uncommitted_minor >= 0", name="uncommitted_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    forecast_id: Mapped[int] = mapped_column(ForeignKey("project_forecasts.id"))
    category: Mapped[str] = mapped_column(String(25))
    uncommitted_minor: Mapped[int]


class WorkInProgress(_Decision, Base):
    """A stored WIP valuation of a project at a period end (no journal on Day 6)."""

    __tablename__ = "work_in_progress"
    __table_args__ = (
        CheckConstraint(values_in("status", WIP_STATUSES), name="status_values"),
        CheckConstraint(
            "contract_value_minor >= 0 AND actual_minor >= 0 AND eac_minor >= 0 "
            "AND earned_revenue_minor >= 0 AND billed_minor >= 0 "
            "AND onerous_provision_minor >= 0",
            name="amounts_non_negative",
        ),
        CheckConstraint(
            "percent_complete IS NULL OR ("
            + percent_2dp("percent_complete", low=0, high=100, low_open=False, high_open=False)
            + ")",
            name="percent_complete_format",
        ),
        CheckConstraint(
            "contract_position_minor = earned_revenue_minor - billed_minor",
            name="position_equals_earned_less_billed",
        ),
        *decision_checks("approved"),
        Index("ix_work_in_progress_period_id", "period_id"),
        Index("ix_work_in_progress_project_id_status", "project_id", "status"),
        Index(
            "uq_work_in_progress_project_id_period_id_live",
            "project_id",
            "period_id",
            unique=True,
            sqlite_where=_LIVE,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    valuation_date: Mapped[date]
    contract_value_minor: Mapped[int]
    actual_minor: Mapped[int]
    eac_minor: Mapped[int]
    percent_complete: Mapped[str | None] = mapped_column(String(6))
    earned_revenue_minor: Mapped[int]
    billed_minor: Mapped[int]
    contract_position_minor: Mapped[int]
    onerous_provision_minor: Mapped[int]
    status: Mapped[str] = mapped_column(
        String(20), default="pending_approval", server_default="pending_approval"
    )
    journal_id: Mapped[int | None] = mapped_column(ForeignKey("journal_headers.id"))


class ProjectRetention(_Decision, Base):
    """A retention release on a certificate; posted when its release invoice is approved."""

    __tablename__ = "project_retention"
    __table_args__ = (
        CheckConstraint(values_in("certificate_type", CERTIFICATE_TYPES), name="certificate_type"),
        CheckConstraint(values_in("status", RETENTION_STATUSES), name="status_values"),
        CheckConstraint("length(trim(certificate_number)) > 0", name="certificate_not_blank"),
        CheckConstraint("length(trim(release_invoice_number)) > 0", name="invoice_not_blank"),
        CheckConstraint("release_minor > 0", name="release_positive"),
        CheckConstraint("held_before_minor >= release_minor", name="release_within_held"),
        CheckConstraint(
            "status <> 'posted' OR customer_invoice_id IS NOT NULL", name="posted_has_invoice"
        ),
        *decision_checks("posted"),
        Index("ix_project_retention_project_id_status", "project_id", "status"),
        Index("ix_project_retention_customer_id", "customer_id"),
        Index(
            "uq_project_retention_contract_id_certificate_type_live",
            "contract_id",
            "certificate_type",
            unique=True,
            sqlite_where=_LIVE,
        ),
        Index(
            "uq_project_retention_release_invoice_number_live",
            "release_invoice_number",
            unique=True,
            sqlite_where=_LIVE,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    contract_id: Mapped[int] = mapped_column(ForeignKey("contracts.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    certificate_type: Mapped[str] = mapped_column(String(25))
    certificate_number: Mapped[str] = mapped_column(String(50))
    certificate_date: Mapped[date]
    held_before_minor: Mapped[int]
    release_minor: Mapped[int]
    release_invoice_number: Mapped[str] = mapped_column(String(30))
    customer_invoice_id: Mapped[int | None] = mapped_column(
        ForeignKey("customer_invoices.id"), unique=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default="pending_approval", server_default="pending_approval"
    )
