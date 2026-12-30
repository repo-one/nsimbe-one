"""Day 9 assurance tables: audit findings, their actions and evidence, and the compliance
obligations and calendar (migration 0009, docs/architecture/day-09-plan.md).

Triggers written out in migration 0009: a finding is inserted open and moves open -> responded ->
remediated -> closed (responded needs an action, remediated needs every action done), a closed
finding is frozen, and the closer differs from the owner (also a CHECK). Actions are added only
while the finding is open or responded; a done action is frozen; evidence is insert-only. A
completed compliance item is frozen. Compliance deadlines are illustrative, not legal advice.
"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import not_blank, values_in

SEVERITIES = ("low", "medium", "high")
FINDING_STATUSES = ("open", "responded", "remediated", "closed")
ACTION_STATUSES = ("open", "done")
CALENDAR_STATUSES = ("open", "completed")


class ComplianceObligation(Base):
    """A recurring filing or deadline of a company (seed data)."""

    __tablename__ = "compliance_obligations"
    __table_args__ = (
        UniqueConstraint("company_id", "code"),
        CheckConstraint(not_blank("code"), name="code_not_blank"),
        CheckConstraint(not_blank("name"), name="name_not_blank"),
        CheckConstraint(not_blank("authority"), name="authority_not_blank"),
        CheckConstraint(not_blank("frequency"), name="frequency_not_blank"),
        CheckConstraint(not_blank("due_rule"), name="due_rule_not_blank"),
        CheckConstraint(not_blank("owner_role_code"), name="owner_role_code_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    authority: Mapped[str] = mapped_column(String(100))
    frequency: Mapped[str] = mapped_column(String(20))
    due_rule: Mapped[str] = mapped_column(String(300))
    owner_role_code: Mapped[str] = mapped_column(String(30))
    note: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class ComplianceCalendar(Base):
    """One occurrence of an obligation (for example one month) with its due date and completion."""

    __tablename__ = "compliance_calendar"
    __table_args__ = (
        UniqueConstraint("obligation_id", "period_label"),
        CheckConstraint(values_in("status", CALENDAR_STATUSES), name="status_values"),
        CheckConstraint(not_blank("period_label"), name="period_label_not_blank"),
        CheckConstraint(
            "status <> 'completed' OR (completed_by IS NOT NULL AND completed_at IS NOT NULL)",
            name="completed_has_who",
        ),
        CheckConstraint(
            "status <> 'completed' OR attachment_id IS NOT NULL "
            "OR (reference IS NOT NULL AND length(trim(reference)) > 0)",
            name="completed_has_reference_or_evidence",
        ),
        CheckConstraint(
            "status <> 'open' OR (completed_by IS NULL AND completed_at IS NULL)",
            name="open_has_no_completion",
        ),
        Index("ix_compliance_calendar_company_id_due_date", "company_id", "due_date"),
        Index("ix_compliance_calendar_attachment_id", "attachment_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    obligation_id: Mapped[int] = mapped_column(ForeignKey("compliance_obligations.id"))
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    period_label: Mapped[str] = mapped_column(String(30))
    due_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(10), default="open", server_default="open")
    completed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    completed_at: Mapped[datetime | None]
    reference: Mapped[str | None] = mapped_column(String(200))
    attachment_id: Mapped[int | None] = mapped_column(ForeignKey("attachments.id"))


class AuditFinding(Base):
    """An audit finding raised by an auditor against a control, control test or close attempt."""

    __tablename__ = "audit_findings"
    __table_args__ = (
        CheckConstraint(values_in("severity", SEVERITIES), name="severity_values"),
        CheckConstraint(values_in("status", FINDING_STATUSES), name="status_values"),
        CheckConstraint(not_blank("reference"), name="reference_not_blank"),
        CheckConstraint(not_blank("title"), name="title_not_blank"),
        CheckConstraint(not_blank("description"), name="description_not_blank"),
        CheckConstraint(not_blank("recommendation"), name="recommendation_not_blank"),
        CheckConstraint("closed_by <> owner_user_id", name="closer_not_owner"),
        CheckConstraint(
            "(status = 'closed') = (closed_by IS NOT NULL AND closed_at IS NOT NULL)",
            name="closed_has_closer",
        ),
        CheckConstraint(
            "(closed_by IS NULL) = (closed_at IS NULL)", name="closer_and_time_together"
        ),
        Index("ix_audit_findings_company_id_status", "company_id", "status"),
        Index("ix_audit_findings_owner_user_id", "owner_user_id"),
        Index("ix_audit_findings_control_id", "control_id"),
        Index("ix_audit_findings_control_test_id", "control_test_id"),
        Index("ix_audit_findings_close_attempt_id", "close_attempt_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    reference: Mapped[str] = mapped_column(String(30), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(Text)
    recommendation: Mapped[str] = mapped_column(Text)
    control_id: Mapped[int | None] = mapped_column(ForeignKey("control_register.id"))
    control_test_id: Mapped[int | None] = mapped_column(ForeignKey("control_tests.id"))
    close_attempt_id: Mapped[int | None] = mapped_column(ForeignKey("period_close_attempts.id"))
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(10), default="open", server_default="open")
    raised_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    raised_at: Mapped[datetime] = mapped_column(default=utc_now)
    closed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    closed_at: Mapped[datetime | None]


class AuditAction(Base):
    """A remediation action on a finding, with an owner and a due date."""

    __tablename__ = "audit_actions"
    __table_args__ = (
        CheckConstraint(values_in("status", ACTION_STATUSES), name="status_values"),
        CheckConstraint(not_blank("description"), name="description_not_blank"),
        CheckConstraint(
            "(status = 'done') = (completed_by IS NOT NULL AND completed_at IS NOT NULL)",
            name="done_has_who",
        ),
        CheckConstraint(
            "(completed_by IS NULL) = (completed_at IS NULL)", name="completer_and_time_together"
        ),
        Index("ix_audit_actions_finding_id_status", "finding_id", "status"),
        Index("ix_audit_actions_owner_user_id", "owner_user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("audit_findings.id"))
    description: Mapped[str] = mapped_column(Text)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    due_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(10), default="open", server_default="open")
    completed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    completed_at: Mapped[datetime | None]


class AuditEvidence(Base):
    """An attachment tied to a finding (and optionally one of its actions). Insert-only."""

    __tablename__ = "audit_evidence"
    __table_args__ = (
        Index("ix_audit_evidence_finding_id", "finding_id"),
        Index("ix_audit_evidence_action_id", "action_id"),
        Index("ix_audit_evidence_attachment_id", "attachment_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("audit_findings.id"))
    action_id: Mapped[int | None] = mapped_column(ForeignKey("audit_actions.id"))
    attachment_id: Mapped[int] = mapped_column(ForeignKey("attachments.id"))
    added_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    added_at: Mapped[datetime] = mapped_column(default=utc_now)
