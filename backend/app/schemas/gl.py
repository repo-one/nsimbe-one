"""General ledger request and response schemas (docs/architecture/day-02-plan.md)."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, StrictInt

AccountType = Literal[
    "asset", "liability", "equity", "income", "cost_of_sales", "expense", "finance"
]
NormalSide = Literal["Dr", "Cr", "either"]
ControlType = Literal["customer", "supplier"]
CounterpartyType = Literal["customer", "supplier", "contractor", "employee"]
Side = Literal["Dr", "Cr"]
JournalStatus = Literal["draft", "pending_approval", "approved", "posted", "rejected"]
InputJournalType = Literal["standard", "accrual", "prepayment", "reclassification", "correction"]
JournalType = Literal[
    "standard", "accrual", "prepayment", "reclassification", "correction", "reversal"
]
JournalAction = Literal["edit", "submit", "approve", "reject", "post", "reverse"]
JournalSource = Literal[
    "manual",
    "ap_invoice",
    "ap_credit_note",
    "ap_payment",
    "ar_invoice",
    "ar_receipt",
    "opening_balance",
    "bank_charges",
    "bank_suspense",
    "suspense_clearance",
    # Day 5: posted by their own workflows (revaluation, FX transaction, intercompany); the GL
    # approve / reject / post / reverse endpoints refuse them (409 `subledger_journal`).
    "fx_revaluation",
    "fx_conversion",
    "intercompany",
    # Day 7: posted by the payroll run (run journal and net pay journal), by an expense claim's
    # finance approval and by an expense reimbursement batch's approval.
    "payroll",
    "expense_claim",
    "expense_reimbursement",
]
InputJournalSource = Literal["manual", "opening_balance"]

MIN_DATE = date(2000, 1, 1)
MAX_DATE = date(2100, 12, 31)
MAX_ID = 2**31 - 1
MAX_AMOUNT_MINOR = 10**13


class Account(BaseModel):
    id: int
    code: str
    name: str
    account_type: AccountType
    normal_side: NormalSide
    is_contra: bool
    control_type: ControlType | None
    description: str | None
    is_active: bool


class UserRef(BaseModel):
    id: int
    full_name: str
    job_title: str


class ProjectClient(BaseModel):
    id: int
    code: str
    name: str


class ProjectRef(BaseModel):
    id: int
    code: str
    name: str
    company_id: int
    location: str
    project_type: str
    currency_code: str | None
    status: str
    # Day 6 (AC1): project record fields; null when the project has none.
    start_on: date | None = None
    planned_completion_on: date | None = None
    client: ProjectClient | None = None
    project_manager: UserRef | None = None
    description: str | None = None


class DimensionRef(BaseModel):
    id: int
    code: str
    name: str


class JournalPeriod(BaseModel):
    id: int
    name: str
    fiscal_year: int
    period_number: int
    status: str


class JournalLink(BaseModel):
    id: int
    journal_number: str | None


class ReversedByLink(JournalLink):
    status: JournalStatus


class RejectionReason(BaseModel):
    code: str
    message: str


class SourceDocument(BaseModel):
    """The sub-ledger document a journal was posted from (drill-down from the GL)."""

    type: Literal[
        "supplier_invoice",
        "supplier_credit_note",
        "supplier_payment",
        "customer_invoice",
        "customer_receipt",
        # Day 7: the payroll run (run journal, posted net pay or an adopted net pay stand-in), the
        # expense claim and the reimbursement batch the journal belongs to.
        "payroll_run",
        "expense_claim",
        "expense_reimbursement",
    ]
    id: int
    number: str


class JournalSummary(BaseModel):
    id: int
    journal_number: str | None
    display_number: str
    company_id: int
    source: JournalSource
    source_reference: str | None
    source_document: SourceDocument | None
    journal_type: JournalType
    gl_date: date
    period: JournalPeriod
    description: str
    reference: str | None
    currency_code: str
    status: JournalStatus
    total_debit_minor: int
    total_credit_minor: int
    prepared_by: UserRef
    approved_by: UserRef | None
    posted_by: UserRef | None
    reverses: JournalLink | None
    reversed_by: ReversedByLink | None


class JournalLine(BaseModel):
    id: int
    line_number: int
    account: DimensionRef
    side: Side
    currency_code: str
    transaction_amount_minor: int
    exchange_rate: str
    functional_amount_minor: int
    description: str | None
    project: DimensionRef | None
    cost_centre: DimensionRef | None
    counterparty_type: CounterpartyType | None
    counterparty_code: str | None
    reference: str | None
    bank_ref: str | None  # bank transaction ID (stored on bank journals; Day 4)


class Journal(JournalSummary):
    imbalance_minor: int
    prepared_at: datetime
    submitted_at: datetime | None
    approved_at: datetime | None
    posted_at: datetime | None
    rejected_at: datetime | None
    rejected_by: UserRef | None
    rejection_source: Literal["validation", "approver"] | None
    rejection_reasons: list[RejectionReason]
    reversal_reason: str | None
    lines: list[JournalLine]
    allowed_actions: list[JournalAction]


class JournalLineInput(BaseModel):
    account_code: str = Field(pattern=r"^[0-9]{4}$")
    side: Side
    amount_minor: StrictInt = Field(ge=1, le=MAX_AMOUNT_MINOR)
    currency_code: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    # Opening-balance journals only (a manual journal with a rate is refused). The rate is always
    # the exchange_rates rate of the GL date; if given it must equal it (422
    # exchange_rate_mismatch).
    exchange_rate: str | None = Field(default=None, pattern=r"^[0-9]{1,9}([.][0-9]{1,4})?$")
    description: str | None = Field(default=None, max_length=200)
    project_code: str | None = Field(default=None, max_length=20)
    cost_centre_code: str | None = Field(default=None, max_length=30)
    counterparty_type: ControlType | None = None
    counterparty_code: str | None = Field(default=None, max_length=30)
    reference: str | None = Field(default=None, max_length=50)


class JournalInput(BaseModel):
    company_id: StrictInt = Field(ge=1, le=MAX_ID)
    source: InputJournalSource = "manual"
    journal_type: InputJournalType
    gl_date: date = Field(ge=MIN_DATE, le=MAX_DATE)
    description: str = Field(min_length=1, max_length=500)
    reference: str | None = Field(default=None, max_length=50)
    lines: list[JournalLineInput] = Field(min_length=1, max_length=200)


class RejectInput(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class ReverseInput(BaseModel):
    gl_date: date = Field(ge=MIN_DATE, le=MAX_DATE)
    reason: str = Field(min_length=3, max_length=500)


class LedgerEntry(BaseModel):
    id: int
    gl_date: date
    journal_id: int
    journal_number: str | None
    line_number: int
    description: str | None
    project_code: str | None
    counterparty_code: str | None
    reference: str | None
    bank_ref: str | None
    debit_minor: int
    credit_minor: int
    running_balance_minor: int


class AccountLedger(BaseModel):
    company_id: int
    currency_code: str
    account: Account
    date_from: date | None
    date_to: date | None
    opening_balance_minor: int
    entries: list[LedgerEntry]
    total_debit_minor: int
    total_credit_minor: int
    closing_balance_minor: int


class TrialBalanceRow(BaseModel):
    account_id: int
    code: str
    name: str
    account_type: AccountType
    debit_minor: int
    credit_minor: int


class TrialBalance(BaseModel):
    company_id: int
    currency_code: str
    as_at: date
    rows: list[TrialBalanceRow]
    total_debit_minor: int
    total_credit_minor: int
    is_balanced: bool


class JournalRejectedDetail(BaseModel):
    code: Literal["journal_rejected"]
    message: str
    reasons: list[RejectionReason]
    imbalance_minor: int
    journal: Journal | None


class JournalRejectedResponse(BaseModel):
    detail: JournalRejectedDetail
