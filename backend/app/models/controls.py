"""Day 9 control tables: the control register, control tests, sign-offs, evidence and attachments
(migration 0009, docs/architecture/day-09-plan.md).

A control result row stores only the measured values of one evaluation (JSON evidence); nothing
here is a balance another screen reads. The rules a model cannot express are triggers written out
in migration 0009: automated test rows and attachments are insert-only, a manual test is inserted
as a draft and moves draft -> submitted -> signed_off / returned (returned -> submitted), a
signed-off test is frozen, the signer differs from the tester, and evidence changes only while the
test is a draft or returned.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import not_blank, values_in

CONTROL_TYPES = ("automated", "manual")
CONTROL_CATEGORIES = ("close", "key")
TEST_KINDS = ("automated", "manual")
TEST_RESULTS = ("pass", "fail", "effective", "deficient")
TEST_STATUSES = ("recorded", "draft", "submitted", "signed_off", "returned")
SIGNOFF_DECISIONS = ("accepted", "returned")
MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024
SHA256_HEX = "length({c}) = 64 AND {c} NOT GLOB '*[^0-9a-f]*'"


class Attachment(Base):
    """An uploaded evidence file (content-addressed by sha256). Insert-only."""

    __tablename__ = "attachments"
    __table_args__ = (
        CheckConstraint(not_blank("filename"), name="filename_not_blank"),
        CheckConstraint(not_blank("content_type"), name="content_type_not_blank"),
        CheckConstraint(not_blank("storage_key"), name="storage_key_not_blank"),
        CheckConstraint(f"size_bytes BETWEEN 1 AND {MAX_ATTACHMENT_BYTES}", name="size_range"),
        CheckConstraint(SHA256_HEX.format(c="sha256"), name="sha256_hex"),
        Index("ix_attachments_company_id_sha256", "company_id", "sha256"),
        Index("ix_attachments_uploaded_by", "uploaded_by"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(200))
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(default=utc_now)


class ControlRegister(Base):
    """A control of a company: automated (an evaluator and JSON parameters) or manual."""

    __tablename__ = "control_register"
    __table_args__ = (
        UniqueConstraint("company_id", "code"),
        CheckConstraint(values_in("control_type", CONTROL_TYPES), name="control_type_values"),
        CheckConstraint(values_in("category", CONTROL_CATEGORIES), name="category_values"),
        CheckConstraint(not_blank("code"), name="code_not_blank"),
        CheckConstraint(not_blank("name"), name="name_not_blank"),
        CheckConstraint(not_blank("pass_condition"), name="pass_condition_not_blank"),
        CheckConstraint(not_blank("owner_role_code"), name="owner_role_code_not_blank"),
        CheckConstraint(not_blank("frequency"), name="frequency_not_blank"),
        CheckConstraint(not_blank("risk"), name="risk_not_blank"),
        CheckConstraint(
            "(control_type = 'automated') = (evaluator IS NOT NULL)",
            name="automated_iff_evaluator",
        ),
        CheckConstraint(
            "evaluator IS NULL OR length(trim(evaluator)) > 0", name="evaluator_not_blank"
        ),
        CheckConstraint(
            "CASE WHEN json_valid(parameters) THEN json_type(parameters) = 'object' ELSE 0 END",
            name="parameters_json",
        ),
        CheckConstraint(
            "due_working_day IS NULL OR due_working_day BETWEEN 1 AND 31",
            name="due_working_day_range",
        ),
        Index(
            "ix_control_register_company_id_category_sort_order",
            "company_id",
            "category",
            "sort_order",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    pass_condition: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    control_type: Mapped[str] = mapped_column(String(10))
    category: Mapped[str] = mapped_column(String(10))
    evaluator: Mapped[str | None] = mapped_column(String(40))
    parameters: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    owner_role_code: Mapped[str] = mapped_column(String(30))
    due_working_day: Mapped[int | None]
    frequency: Mapped[str] = mapped_column(String(20))
    risk: Mapped[str] = mapped_column(String(500))
    sort_order: Mapped[int]
    is_active: Mapped[bool] = mapped_column(default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class ControlTest(Base):
    """One stored result of a control for a period: an automated evaluation (insert-only, with
    its measured JSON) or a manual test (sample, steps, result, then submit and sign-off)."""

    __tablename__ = "control_tests"
    __table_args__ = (
        CheckConstraint(values_in("kind", TEST_KINDS), name="kind_values"),
        CheckConstraint(values_in("result", TEST_RESULTS), name="result_values"),
        CheckConstraint(values_in("status", TEST_STATUSES), name="status_values"),
        CheckConstraint(
            "(kind = 'automated' AND result IN ('pass', 'fail')) "
            "OR (kind = 'manual' AND result IN ('effective', 'deficient'))",
            name="kind_matches_result",
        ),
        CheckConstraint(
            "(kind = 'automated' AND status = 'recorded') OR (kind = 'manual' AND status IN "
            "('draft', 'submitted', 'signed_off', 'returned'))",
            name="kind_matches_status",
        ),
        CheckConstraint("measured IS NULL OR json_valid(measured)", name="measured_json"),
        CheckConstraint(
            "kind <> 'automated' OR measured IS NOT NULL", name="automated_has_measured"
        ),
        CheckConstraint(
            "kind = 'automated' OR close_attempt_id IS NULL", name="manual_has_no_attempt"
        ),
        CheckConstraint(
            "status NOT IN ('submitted', 'signed_off') OR submitted_at IS NOT NULL",
            name="submitted_has_time",
        ),
        CheckConstraint(
            "status NOT IN ('submitted', 'signed_off') OR (sample_description IS NOT NULL "
            "AND length(trim(sample_description)) > 0 AND steps IS NOT NULL "
            "AND length(trim(steps)) > 0)",
            name="submitted_has_sample_and_steps",
        ),
        Index("ix_control_tests_control_id_period_id", "control_id", "period_id"),
        Index("ix_control_tests_period_id", "period_id"),
        Index("ix_control_tests_close_attempt_id", "close_attempt_id"),
        Index("ix_control_tests_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    control_id: Mapped[int] = mapped_column(ForeignKey("control_register.id"))
    period_id: Mapped[int] = mapped_column(ForeignKey("financial_periods.id"))
    close_attempt_id: Mapped[int | None] = mapped_column(ForeignKey("period_close_attempts.id"))
    kind: Mapped[str] = mapped_column(String(10))
    result: Mapped[str] = mapped_column(String(10))
    measured: Mapped[str | None] = mapped_column(Text)
    sample_description: Mapped[str | None] = mapped_column(Text)
    steps: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10))
    tested_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    tested_at: Mapped[datetime] = mapped_column(default=utc_now)
    submitted_at: Mapped[datetime | None]


class ControlSignoff(Base):
    """A sign-off decision on a submitted manual test. Insert-only; the signer is not the tester
    (trigger)."""

    __tablename__ = "control_signoffs"
    __table_args__ = (
        CheckConstraint(values_in("decision", SIGNOFF_DECISIONS), name="decision_values"),
        CheckConstraint(
            "decision <> 'returned' OR (comment IS NOT NULL AND length(trim(comment)) > 0)",
            name="returned_has_comment",
        ),
        Index("ix_control_signoffs_control_test_id", "control_test_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    control_test_id: Mapped[int] = mapped_column(ForeignKey("control_tests.id"))
    decision: Mapped[str] = mapped_column(String(10))
    comment: Mapped[str | None] = mapped_column(Text)
    signed_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    signed_at: Mapped[datetime] = mapped_column(default=utc_now)


class ControlEvidence(Base):
    """A note and/or file attached to a manual control test."""

    __tablename__ = "control_evidence"
    __table_args__ = (
        CheckConstraint(not_blank("description"), name="description_not_blank"),
        Index("ix_control_evidence_control_test_id", "control_test_id"),
        Index("ix_control_evidence_attachment_id", "attachment_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    control_test_id: Mapped[int] = mapped_column(ForeignKey("control_tests.id"))
    attachment_id: Mapped[int | None] = mapped_column(ForeignKey("attachments.id"))
    description: Mapped[str] = mapped_column(Text)
    added_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    added_at: Mapped[datetime] = mapped_column(default=utc_now)
