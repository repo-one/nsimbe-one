"""Timesheets (hours as decimal strings with 2 dp, plus `*_centi` integers)."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictInt, model_validator

from app.schemas.documents import DAY, ID, REASON, T50, Body, DimensionRef, DocRef, UserRef
from app.schemas.gl import JournalLink

TimesheetStatus = Literal["submitted", "approved", "partially_approved", "rejected"]
TimesheetAction = Literal["approve", "reject", "self_bill"]
HOURS = Annotated[str, Field(pattern=r"^\d{1,3}(\.\d{1,2})?$")]


class TimesheetAssignment(BaseModel):
    id: int
    assignment_number: str
    contractor: DimensionRef
    project: DimensionRef
    hourly_rate_minor: int
    currency_code: str
    approver: UserRef


class TimesheetLine(BaseModel):
    id: int
    week_start: date
    hours: str
    hours_centi: int
    hours_approved: str | None
    hours_approved_centi: int | None
    hours_disputed: str | None
    hours_disputed_centi: int | None


class SelfBillRef(DocRef):
    status: str


class TimesheetSummary(BaseModel):
    id: int
    company_id: int
    timesheet_number: str
    assignment: TimesheetAssignment
    period_start: date
    period_end: date
    submitted_date: date
    hours_submitted: str
    hours_submitted_centi: int
    hours_approved: str | None
    hours_approved_centi: int | None
    hours_disputed: str | None
    hours_disputed_centi: int | None
    status: TimesheetStatus
    currency_code: str
    submitted_value_minor: int
    approved_payable_minor: int
    disputed_value_minor: int
    allowed_actions: list[TimesheetAction]


class Timesheet(TimesheetSummary):
    dispute_reason: str | None
    lines: list[TimesheetLine]
    recorded_by: UserRef
    recorded_at: datetime
    approved_by: UserRef | None
    approved_at: datetime | None
    self_bill: SelfBillRef | None
    journal: JournalLink | None


class TimesheetPage(BaseModel):
    items: list[TimesheetSummary]
    total: int


class TimesheetLineInput(Body):
    """Weekly hours as `hours` ("40.00") or `hours_centi` (4000)."""

    week_start: DAY
    hours: HOURS | None = None
    hours_centi: Annotated[StrictInt, Field(ge=1, le=16800)] | None = None

    @model_validator(mode="after")
    def _one_hours_field(self):
        if (self.hours is None) == (self.hours_centi is None):
            raise ValueError("give exactly one of hours and hours_centi")
        return self


class TimesheetCreate(Body):
    company_id: ID
    assignment_id: ID
    period_start: DAY
    period_end: DAY
    submitted_date: DAY
    number: T50 | None = None
    lines: Annotated[list[TimesheetLineInput], Field(min_length=1, max_length=53)]


class ApprovedLineInput(Body):
    line_id: ID
    hours_approved: HOURS | None = None
    hours_approved_centi: Annotated[StrictInt, Field(ge=0, le=16800)] | None = None

    @model_validator(mode="after")
    def _one_hours_field(self):
        if (self.hours_approved is None) == (self.hours_approved_centi is None):
            raise ValueError("give exactly one of hours_approved and hours_approved_centi")
        return self


class TimesheetApprove(Body):
    lines: Annotated[list[ApprovedLineInput], Field(min_length=1, max_length=53)]
    dispute_reason: REASON | None = None


class SelfBillBody(Body):
    invoice_date: DAY
    number: T50 | None = None
