"""Compliance calendar schemas (Day 9, AC6). Deadlines are illustrative, not legal advice; the
status (upcoming, due, overdue, completed) is computed against the demo date, and the internal
month-end close item is read live from the period status."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.assurance_common import ID, REFERENCE, Actions, Body, UserRef

ComplianceStatus = Literal["upcoming", "due", "overdue", "completed"]


class ComplianceComplete(Body):
    reference: REFERENCE | None = Field(
        default=None, description="For example the submission receipt number."
    )
    attachment_id: ID | None = None

    @model_validator(mode="after")
    def _one_is_needed(self):
        if self.reference is None and self.attachment_id is None:
            raise ValueError("give a reference or attach evidence")
        return self


class ComplianceItem(BaseModel):
    id: int
    company_id: int
    company_code: str
    obligation_id: int
    obligation_code: str
    name: str
    authority: str | None
    frequency: str
    due_rule: str | None
    owner_role_code: str | None
    note: str | None
    period_label: str
    due_date: date
    status: ComplianceStatus
    days_until_due: int
    completed_by: UserRef | None
    completed_at: datetime | None
    reference: str | None
    attachment_id: int | None
    read_live_from_period: bool
    period_status: str | None
    illustrative: bool
    allowed_actions: Actions


class CompliancePage(BaseModel):
    items: list[ComplianceItem]
    total: int
    demo_date: date
    labels: list[str]
