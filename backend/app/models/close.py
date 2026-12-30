"""Day 9 period close tables: close attempts, close sign-offs, the approval matrix and the SoD
rules (migration 0009, docs/architecture/day-09-plan.md).

An attempt stores the result and the failing control codes of one evaluation, never a balance.
Attempts and sign-offs are insert-only (triggers): attempt numbers are gapless per period, a
sign-off's period and passed attempt belong to its company, and a reopener differs from the user
who closed the period. An approval band is inclusive at both ends (`min_amount_minor <= amount <=
max_amount_minor`; a NULL maximum is open-ended); the bands of one company and document type do
not overlap (trigger). Period status transitions themselves are enforced by the engine and API,
not by trigger (plan D7).
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import not_blank, values_in

ATTEMPT_RESULTS = ("blocked", "passed")
CLOSE_ACTIONS = ("closed", "reopened")


class PeriodCloseAttempt(Base):
    """One attempt to close a period: blocked (with the failing control codes) or passed."""

    __tablename__ = "period_close_attempts"
    __table_args__ = (
        UniqueConstraint("period_id", "attempt_number"),
        CheckConstraint(values_in("result", ATTEMPT_RESULTS), name="result_values"),
        CheckConstraint("attempt_number >= 1", name="attempt_number_positive"),
        CheckConstraint(
            "CASE WHEN json_valid(failing_controls) THEN json_type(failing_controls) = 'array' "
            "ELSE 0 END",
            name="failing_controls_json",
        ),
        CheckConstraint(
            "CASE WHEN json_valid(failing_controls) THEN CASE WHEN json_type(failing_controls) "
            "= 'array' THEN (result = 'passed') = (json_array_length(failing_controls) = 0) "
            "ELSE 0 END ELSE 0 END",
            name="result_matches_failing",
        ),
        Index("ix_period_close_attempts_company_id_period_id", "company_id", "period_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    attempt_number: Mapped[int]
    result: Mapped[str] = mapped_column(String(10))
    failing_controls: Mapped[str] = mapped_column(Text)
    attempted_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    attempted_at: Mapped[datetime] = mapped_column(default=utc_now)


class PeriodCloseSignoff(Base):
    """Who closed or reopened a period, and when (insert-only)."""

    __tablename__ = "period_close_signoffs"
    __table_args__ = (
        CheckConstraint(values_in("action", CLOSE_ACTIONS), name="action_values"),
        CheckConstraint(
            "action <> 'closed' OR close_attempt_id IS NOT NULL", name="closed_has_attempt"
        ),
        CheckConstraint(
            "action <> 'reopened' OR (reason IS NOT NULL AND length(trim(reason)) > 0)",
            name="reopened_has_reason",
        ),
        Index("ix_period_close_signoffs_period_id_at", "period_id", "at"),
        Index("ix_period_close_signoffs_close_attempt_id", "close_attempt_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    action: Mapped[str] = mapped_column(String(10))
    close_attempt_id: Mapped[int | None] = mapped_column(ForeignKey("period_close_attempts.id"))
    reason: Mapped[str | None] = mapped_column(Text)
    by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(default=utc_now)


class ApprovalMatrix(Base):
    """An approval band: who may approve a document type between two functional amounts.
    `approver_roles` is a JSON array of role codes."""

    __tablename__ = "approval_matrix"
    __table_args__ = (
        UniqueConstraint("company_id", "document_type", "min_amount_minor"),
        CheckConstraint(not_blank("document_type"), name="document_type_not_blank"),
        CheckConstraint("min_amount_minor >= 0", name="min_amount_non_negative"),
        CheckConstraint(
            "max_amount_minor IS NULL OR max_amount_minor >= min_amount_minor",
            name="max_not_below_min",
        ),
        CheckConstraint(
            "CASE WHEN json_valid(approver_roles) THEN json_type(approver_roles) = 'array' "
            "AND json_array_length(approver_roles) > 0 ELSE 0 END",
            name="approver_roles_json",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    document_type: Mapped[str] = mapped_column(String(40))
    min_amount_minor: Mapped[int]
    max_amount_minor: Mapped[int | None]
    approver_roles: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class SodRule(Base):
    """A conflicting permission pair with its risk and, where one exists, the document-level
    check that mitigates it."""

    __tablename__ = "sod_rules"
    __table_args__ = (
        UniqueConstraint("permission_a", "permission_b"),
        CheckConstraint(not_blank("code"), name="code_not_blank"),
        CheckConstraint(not_blank("name"), name="name_not_blank"),
        CheckConstraint("permission_a <> permission_b", name="permissions_differ"),
        CheckConstraint(
            "length(trim(permission_a)) > 0 AND length(trim(permission_b)) > 0",
            name="permissions_not_blank",
        ),
        CheckConstraint(not_blank("risk"), name="risk_not_blank"),
        CheckConstraint(
            "mitigation_document_check IS NULL OR length(trim(mitigation_document_check)) > 0",
            name="mitigation_not_blank",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    permission_a: Mapped[str] = mapped_column(String(80))
    permission_b: Mapped[str] = mapped_column(String(80))
    risk: Mapped[str] = mapped_column(String(500))
    mitigation_document_check: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
