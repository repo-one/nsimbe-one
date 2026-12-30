"""Audit finding schemas (Day 9, AC5): raise, respond with actions, complete, remediate, close.

Status flow: open -> responded -> remediated -> closed. The finding owner and every action owner
must hold `findings.respond` in the finding's company (so an auditor can never own a remediation
action). Overdue is computed against the demo date.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.assurance_common import (
    COMMENT,
    DAY,
    ID,
    LONG_TEXT,
    TITLE,
    Actions,
    Body,
    UserRef,
)
from app.schemas.controls import AttachmentSummary

Severity = Literal["low", "medium", "high"]
FindingStatus = Literal["open", "responded", "remediated", "closed"]


class FindingCreate(Body):
    company_id: ID
    title: TITLE
    severity: Severity
    description: LONG_TEXT
    recommendation: LONG_TEXT
    owner_user_id: ID
    control_id: ID | None = None
    control_test_id: ID | None = None
    close_attempt_id: ID | None = None


class ActionCreate(Body):
    description: LONG_TEXT
    owner_user_id: ID
    due_date: DAY


class ActionComplete(Body):
    note: LONG_TEXT
    attachment_id: ID | None = None


class FindingEvidenceCreate(Body):
    attachment_id: ID
    action_id: ID | None = None


class FindingClose(Body):
    comment: COMMENT
    attachment_id: ID | None = None


class FindingSummary(BaseModel):
    id: int
    company_id: int
    reference: str
    title: str
    severity: Severity
    status: FindingStatus
    owner: UserRef
    raised_by: UserRef
    raised_at: datetime
    closed_by: UserRef | None
    closed_at: datetime | None
    control_id: int | None
    control_test_id: int | None
    close_attempt_id: int | None
    action_count: int
    open_action_count: int
    overdue_action_count: int
    overdue: bool
    allowed_actions: Actions


class FindingPage(BaseModel):
    items: list[FindingSummary]
    total: int


class ActionView(BaseModel):
    id: int
    description: str
    owner: UserRef
    due_date: date
    status: Literal["open", "done"]
    completed_by: UserRef | None
    completed_at: datetime | None
    overdue: bool
    completion_note: str | None
    allowed_actions: Actions


class EvidenceView(BaseModel):
    id: int
    action_id: int | None
    added_by: UserRef
    added_at: datetime
    attachment: AttachmentSummary


class FindingDetail(FindingSummary):
    description: str
    recommendation: str
    actions: list[ActionView]
    evidence: list[EvidenceView]
    closing_comment: str | None
