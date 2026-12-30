"""Control register and manual control test schemas (Day 9, AC2)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.assurance_common import (
    COMMENT,
    ID,
    LONG_TEXT,
    REASON,
    STEPS,
    T500,
    Actions,
    Body,
    UserRef,
)

ManualResult = Literal["effective", "deficient"]
TestStatus = Literal["recorded", "draft", "submitted", "signed_off", "returned"]
Category = Literal["close", "key"]


class ControlView(BaseModel):
    id: int
    company_id: int
    code: str
    name: str
    pass_condition: str
    description: str | None
    control_type: Literal["automated", "manual"]
    category: Category
    evaluator: str | None
    parameters: dict[str, Any]
    owner_role_code: str
    due_working_day: int | None
    frequency: str
    risk: str
    sort_order: int
    is_active: bool
    allowed_actions: Actions


class ControlPage(BaseModel):
    items: list[ControlView]
    total: int


class StoredControlResult(BaseModel):
    id: int
    period_id: int
    period_name: str
    kind: Literal["automated", "manual"]
    result: Literal["pass", "fail", "effective", "deficient"]
    status: TestStatus
    close_attempt_id: int | None
    attempt_number: int | None
    measured: dict[str, Any] | None
    tested_by: UserRef
    tested_at: datetime
    submitted_at: datetime | None


class LiveControlStatus(BaseModel):
    period_id: int
    period_name: str
    passed: bool
    status: Literal["pass", "fail"]
    measured: dict[str, Any]
    message: str


class ControlDetail(BaseModel):
    control: ControlView
    live: LiveControlStatus | None = Field(
        description="Evaluated against the live ledger now (automated controls, with period_id)."
    )
    history: list[StoredControlResult]
    allowed_actions: Actions


class ControlTestCreate(Body):
    control_id: ID
    period_id: ID
    sample_description: LONG_TEXT | None = None
    steps: STEPS | None = None
    result: ManualResult


class ControlTestUpdate(Body):
    sample_description: LONG_TEXT | None = None
    steps: STEPS | None = None
    result: ManualResult | None = None


class EvidenceCreate(Body):
    description: T500 = Field(min_length=1)
    attachment_id: ID | None = None
    system_snapshot: bool = Field(
        default=False,
        description="Access review only: attach the live SoD and access report taken now.",
    )


class SignoffBody(Body):
    comment: COMMENT | None = None


class ReturnBody(Body):
    reason: REASON


class AttachmentSummary(BaseModel):
    id: int
    company_id: int
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_by: int
    uploaded_at: datetime


class EvidenceView(BaseModel):
    id: int
    description: str
    added_by: UserRef
    added_at: datetime
    attachment: AttachmentSummary | None


class SignoffView(BaseModel):
    id: int
    decision: Literal["accepted", "returned"]
    comment: str | None
    signed_by: UserRef
    signed_at: datetime


class ControlTestSummary(BaseModel):
    id: int
    company_id: int
    control_id: int
    control_code: str
    control_name: str
    period_id: int
    period_name: str
    result: ManualResult
    status: TestStatus
    tested_by: UserRef
    tested_at: datetime
    submitted_at: datetime | None
    can_raise_finding: bool
    allowed_actions: Actions


class ControlTestPage(BaseModel):
    items: list[ControlTestSummary]
    total: int


class ControlTestDetail(ControlTestSummary):
    company_code: str
    sample_description: str | None
    steps: str | None
    evidence: list[EvidenceView]
    signoffs: list[SignoffView]
