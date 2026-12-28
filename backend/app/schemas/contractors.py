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


# --- Day 7: timesheet cost flow (scenario B) ----------------------------------------------------


class CostFlowJournalLine(BaseModel):
    line: int
    account: str
    side: Literal["Dr", "Cr"]
    currency_code: str
    transaction_amount_minor: int
    exchange_rate: str
    functional_amount_minor: int
    project: str | None
    counterparty_type: str | None
    counterparty_code: str | None
    bank_ref: str | None


class CostFlowJournal(BaseModel):
    journal_id: int
    journal_number: str | None
    source: str
    source_reference: str | None
    gl_date: date
    status: str
    description: str
    total_debit_minor: int
    total_credit_minor: int
    lines: list[CostFlowJournalLine]


class CostFlowTimesheet(BaseModel):
    id: int
    number: str
    status: TimesheetStatus
    status_text: str
    period_start: date
    period_end: date
    submitted_date: date
    approved_by_user_id: int | None
    approved_at: datetime | None
    dispute_reason: str | None
    assignment_number: str
    contractor_code: str
    contractor_name: str
    project_code: str
    hourly_rate_minor: int
    currency_code: str


class CostFlowHours(BaseModel):
    submitted_centi: int
    approved_centi: int
    disputed_centi: int
    submitted: str
    approved: str
    disputed: str


class CostFlowValues(BaseModel):
    submitted_value_not_posted_minor: int
    approved_hours_payable_minor: int
    disputed_value_not_posted_minor: int


class CostFlowSelfBill(BaseModel):
    id: int
    number: str
    status: str
    invoice_date: date
    total_minor: int
    journal_id: int | None


class CostFlowActualLine(BaseModel):
    """A Day 6 project actual-cost line (`calculate_project_actuals`) that B-J1 produced."""

    project_code: str
    source: str
    journal_id: int | None
    journal_number: str | None
    line_number: int | None
    account_code: str | None
    gl_date: date | None
    category: str
    counterparty_code: str | None
    reference: str | None
    description: str
    amount_minor: int


class CostFlowProjectActual(BaseModel):
    project_code: str
    as_at: date
    category: str | None
    lines: list[CostFlowActualLine]
    from_this_timesheet_minor: int


class CostFlowPayment(BaseModel):
    id: int
    number: str
    amount_minor: int
    currency_code: str
    payment_date: date | None
    batch_number: str | None
    batch_status: str | None
    journal_id: int | None


class CostFlowReconciliation(BaseModel):
    approved_hours_x_rate_minor: int
    self_bill_total_minor: int | None
    journal_5200_line_minor: int | None
    project_actual_from_timesheet_minor: int | None
    amount_paid_minor: int | None
    reconciled: bool
    missing: list[str]
    difference_minor: int


class ContingentLiability(BaseModel):
    """The disputed value, disclosed and not provided (IAS 37.86)."""

    hours_disputed: str
    amount_minor: int
    currency_code: str
    dispute_reason: str | None
    recognition: Literal["disclosed_not_provided"]
    standard: str
    statement: str


class CostFlowDisputed(BaseModel):
    contingent_liability: ContingentLiability | None
    posted_5200_minor: int
    posted_5200_over_approved_minor: int
    payable_2100_over_approved_minor: int
    paid_over_approved_minor: int
    accrual_2150_entries: int
    has_no_books_effect: bool


class JournalsReferencing(BaseModel):
    count: int
    journal_ids: list[int]


class CostFlowFigures(BaseModel):
    """Every key of scenario-B `expected.figures`, named as in the YAML (test ids
    `wf-b-<key>`). Hours are decimal strings with 2 dp; `project_lct_subcontractor_cost_minor` is
    the project actual cost of THIS timesheet whatever the project (the key name is the bar's)."""

    hours_submitted: str
    hours_approved: str
    hours_disputed: str
    submitted_value_not_posted_minor: int
    approved_hours_payable_minor: int
    disputed_value_not_posted_minor: int
    project_lct_subcontractor_cost_minor: int
    amount_paid_minor: int
    contractor_balance_after_payment_minor: int | None
    timesheet_status: str


class CostFlowLink(BaseModel):
    """`type` names the record the id belongs to (`timesheet`, `supplier_invoice`, `journal`,
    `project`, `supplier_payment`); the frontend builds the route."""

    type: Literal["timesheet", "supplier_invoice", "journal", "project", "supplier_payment"]
    id: int
    number: str | None


class CostFlowLinks(BaseModel):
    """Every step as a link: timesheet, self-bill, B-J1, project actual cost, payment, B-J2."""

    timesheet: CostFlowLink
    self_bill: CostFlowLink | None
    b_j1: CostFlowLink | None
    project_actual_costs: CostFlowLink | None
    payment: CostFlowLink | None
    b_j2: CostFlowLink | None


class CostFlow(BaseModel):
    timesheet: CostFlowTimesheet
    hours: CostFlowHours
    values: CostFlowValues
    self_bill: CostFlowSelfBill | None
    b_j1: CostFlowJournal | None
    project_actual: CostFlowProjectActual
    payment: CostFlowPayment | None
    b_j2: CostFlowJournal | None
    reconciliation: CostFlowReconciliation
    disputed: CostFlowDisputed
    journals_referencing: JournalsReferencing
    figures: CostFlowFigures
    links: CostFlowLinks
    allowed_actions: list[TimesheetAction]
    note: str
