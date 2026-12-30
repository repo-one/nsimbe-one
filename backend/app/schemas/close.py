"""Period close schemas (Day 9, AC1): the live close page, attempts and reopening.

A control result carries only the measured values of one evaluation (JSON evidence); no balance is
stored. `allowed_actions` is what the server would accept from the caller now: `attempt_close`
(a `periods.close` holder, an open period with every earlier period closed) and `reopen` (a
`periods.reopen` holder who did not close the period; only the latest closed period, never one
before go-live).
"""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.assurance_common import ID, REASON, Actions, Body, UserRef

CloseResult = Literal["blocked", "passed"]
PeriodStatus = Literal["future", "open", "closed"]


class CloseAttemptCreate(Body):
    company_id: ID
    period_id: ID


class ReopenBody(Body):
    reason: REASON = Field(description="Why the period is reopened (3-500 characters).")


class PeriodView(BaseModel):
    id: int
    company_id: int
    name: str
    start_date: date
    end_date: date
    status: PeriodStatus
    closed_at: datetime | None


class ControlOutcome(BaseModel):
    """One close control for one evaluation: live (from the ledger now) or stored (one attempt)."""

    control_id: int | None
    code: str
    name: str
    pass_condition: str | None
    owner_role_code: str | None
    due_working_day: int | None
    passed: bool
    status: Literal["pass", "fail"]
    measured: dict[str, Any]
    message: str | None = Field(description="Why it passed or failed (live results only).")


class AttemptView(BaseModel):
    id: int
    company_id: int
    period_id: int
    attempt_number: int
    result: CloseResult
    failing_controls: list[str]
    attempted_by: UserRef
    attempted_at: datetime
    controls: list[ControlOutcome]


class SignoffView(BaseModel):
    id: int
    action: Literal["closed", "reopened"]
    close_attempt_id: int | None
    reason: str | None
    by: UserRef
    at: datetime


class LiveEvaluation(BaseModel):
    passed: bool
    failing_controls: list[str]
    controls: list[ControlOutcome]


class ClosePage(BaseModel):
    company_id: int
    company_code: str
    period: PeriodView
    evaluation: LiveEvaluation
    attempts: list[AttemptView]
    signoffs: list[SignoffView]
    closed_by: UserRef | None
    labels: list[str]
    allowed_actions: Actions


class CloseAttemptResponse(BaseModel):
    result: CloseResult
    controls: list[ControlOutcome]
    period_status: PeriodStatus
    attempt: AttemptView
    signoff: SignoffView | None
    allowed_actions: Actions


class AttemptDetail(BaseModel):
    attempt: AttemptView
    period: PeriodView
    allowed_actions: Actions


class ReopenResponse(BaseModel):
    period: PeriodView
    signoff: SignoffView
    allowed_actions: Actions
