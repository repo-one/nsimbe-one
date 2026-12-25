"""Contractors, their assignments and timesheets (hours in hundredths: 160.00 h = 16000)."""

from datetime import date, datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import party_code, values_in

ENGAGEMENT_TYPES = ("limited_company", "umbrella", "sole_trader")
ASSIGNMENT_STATUSES = ("active", "ended")
TIMESHEET_STATUSES = ("submitted", "approved", "partially_approved", "rejected")


class Contractor(Base):
    __tablename__ = "contractors"
    __table_args__ = (
        CheckConstraint(party_code("code", "CON"), name="code_format"),
        CheckConstraint("payment_terms_days BETWEEN 0 AND 180", name="payment_terms_range"),
        CheckConstraint(values_in("engagement_type", ENGAGEMENT_TYPES), name="engagement_values"),
        Index("ix_contractors_company_id_is_active", "company_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    contact_name: Mapped[str | None] = mapped_column(String(100))
    engagement_type: Mapped[str] = mapped_column(String(20))
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    payment_terms_days: Mapped[int]
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class ContractorAssignment(Base):
    __tablename__ = "contractor_assignments"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="end_after_start"),
        CheckConstraint("hourly_rate_minor > 0", name="hourly_rate_positive"),
        CheckConstraint(values_in("status", ASSIGNMENT_STATUSES), name="status_values"),
        Index("ix_contractor_assignments_company_id_status", "company_id", "status"),
        Index("ix_contractor_assignments_contractor_id", "contractor_id"),
        Index("ix_contractor_assignments_project_id", "project_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    assignment_number: Mapped[str] = mapped_column(String(30), unique=True)
    contractor_id: Mapped[int] = mapped_column(ForeignKey("contractors.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    description: Mapped[str] = mapped_column(String(200))
    start_date: Mapped[date]
    end_date: Mapped[date]
    hourly_rate_minor: Mapped[int]
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    approver_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(10), default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class Timesheet(Base):
    """One per assignment period.

    `approved_by_user_id` / `approved_at` record the deciding approver and time for every
    outcome (approved, partially approved or rejected).
    """

    __tablename__ = "timesheets"
    __table_args__ = (
        CheckConstraint("period_end >= period_start", name="period_order"),
        CheckConstraint("hours_submitted_centi > 0", name="hours_submitted_positive"),
        CheckConstraint(values_in("status", TIMESHEET_STATUSES), name="status_values"),
        CheckConstraint("approved_by_user_id <> recorded_by_user_id", name="approver_not_recorder"),
        CheckConstraint(
            "hours_approved_centi IS NULL OR hours_approved_centi >= 0", name="hours_approved_range"
        ),
        CheckConstraint(
            "hours_disputed_centi IS NULL OR hours_disputed_centi >= 0", name="hours_disputed_range"
        ),
        CheckConstraint(
            "status = 'submitted' OR (hours_approved_centi IS NOT NULL "
            "AND hours_disputed_centi IS NOT NULL "
            "AND hours_approved_centi + hours_disputed_centi = hours_submitted_centi "
            "AND approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)",
            name="decided_hours_add_up",
        ),
        CheckConstraint(
            "status <> 'approved' OR hours_disputed_centi = 0", name="approved_has_no_dispute"
        ),
        CheckConstraint(
            "status <> 'partially_approved' OR "
            "(hours_approved_centi > 0 AND hours_disputed_centi > 0)",
            name="partial_has_both",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (hours_approved_centi = 0 AND hours_disputed_centi > 0)",
            name="rejected_has_no_approved_hours",
        ),
        CheckConstraint(
            "hours_disputed_centi IS NULL OR hours_disputed_centi = 0 OR "
            "(dispute_reason IS NOT NULL AND length(trim(dispute_reason)) BETWEEN 5 AND 500)",
            name="dispute_reason_required",
        ),
        Index("ix_timesheets_company_id_status", "company_id", "status"),
        Index("ix_timesheets_company_id_submitted_date", "company_id", "submitted_date"),
        Index("ix_timesheets_assignment_id", "assignment_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    timesheet_number: Mapped[str] = mapped_column(String(30), unique=True)
    assignment_id: Mapped[int] = mapped_column(ForeignKey("contractor_assignments.id"))
    period_start: Mapped[date]
    period_end: Mapped[date]
    submitted_date: Mapped[date]
    hours_submitted_centi: Mapped[int]
    hours_approved_centi: Mapped[int | None]
    hours_disputed_centi: Mapped[int | None]
    dispute_reason: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="submitted", server_default="submitted")
    recorded_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(default=utc_now)
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class TimesheetLine(Base):
    __tablename__ = "timesheet_lines"
    __table_args__ = (
        UniqueConstraint("timesheet_id", "week_start"),
        CheckConstraint("hours_centi > 0", name="hours_positive"),
        CheckConstraint(
            "hours_approved_centi IS NULL OR "
            "(hours_approved_centi >= 0 AND hours_approved_centi <= hours_centi)",
            name="hours_approved_range",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    timesheet_id: Mapped[int] = mapped_column(ForeignKey("timesheets.id"))
    week_start: Mapped[date]
    hours_centi: Mapped[int]
    hours_approved_centi: Mapped[int | None]
