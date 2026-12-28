"""Expense schemas (Day 7): categories, claims, reimbursement batches and the 2240 balances.

Money is integer minor units in the company's currency (multi-currency claims are not built).
Mileage lines are miles (hundredths, `miles_centi`) x the category's ILLUSTRATIVE rate; policy
limits are illustrative too (`policy_label`)."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictInt

from app.schemas.documents import (
    AMOUNT,
    DAY,
    ID,
    REASON,
    T30,
    T100,
    T200,
    T500,
    Body,
    DimensionRef,
    JournalLink,
    UserRef,
)
from app.schemas.workforce import EmployeeRef, Page

ClaimStatus = Literal["draft", "submitted", "manager_approved", "approved", "rejected", "paid"]
ClaimAction = Literal["edit", "submit", "manager_approve", "finance_approve", "reject"]
BatchStatus = Literal["pending_approval", "approved", "rejected"]
BatchAction = Literal["approve", "reject"]
Stage = Literal["manager", "finance"]
CENTI_MILES = Annotated[StrictInt, Field(ge=1, le=10**7)]


class ExpenseCategory(BaseModel):
    id: int
    company_id: int
    code: str
    name: str
    account_code: str
    account_name: str
    policy_limit_minor: int | None
    per: Literal["item", "day", "mile"]
    mileage_rate_minor: int | None
    is_illustrative: bool
    is_active: bool


class CategoryPage(Page[ExpenseCategory]):
    policy_label: str


class ClaimLine(BaseModel):
    line_number: int
    expense_date: date
    category: DimensionRef
    category_per: Literal["item", "day", "mile"]
    description: str
    amount_minor: int
    miles_centi: int | None
    project: DimensionRef | None
    cost_centre: DimensionRef
    receipt_reference: str | None
    over_policy: bool
    policy_limit_minor: int | None
    justification: str | None


class ClaimApprovalRow(BaseModel):
    stage: Stage
    decision: Literal["approved", "rejected"]
    by: UserRef
    at: datetime
    reason: str | None


class BatchRef(BaseModel):
    id: int
    batch_number: str
    status: str


class ClaimSummary(BaseModel):
    id: int
    company_id: int
    claim_number: str
    status: ClaimStatus
    purpose: str
    total_minor: int
    currency_code: str
    employee: EmployeeRef
    claimant: UserRef | None
    created_by: UserRef
    submitted_at: datetime | None
    line_count: int
    over_policy_lines: int
    reimbursement_batch: BatchRef | None
    allowed_actions: list[ClaimAction]


class ClaimPage(Page[ClaimSummary]):
    pass


class ProjectActualLine(BaseModel):
    """A Day 6 project actual-cost line (`calculate_project_actuals`) that the claim's journal
    produced."""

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


class Claim(ClaimSummary):
    lines: list[ClaimLine]
    line_manager: EmployeeRef | None
    manager_approver: UserRef | None
    manager_approved_at: datetime | None
    finance_approver: UserRef | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None
    approvals: list[ClaimApprovalRow]
    journal: JournalLink | None
    project_actual_lines: list[ProjectActualLine]
    policy_label: str


class ClaimLineInput(Body):
    expense_date: DAY
    category_id: ID | None = None
    category_code: T30 | None = None
    description: T200
    amount_minor: AMOUNT | None = None  # not given on a mileage line
    miles_centi: CENTI_MILES | None = None
    project_id: ID | None = None
    project_code: T30 | None = None
    cost_centre_id: ID | None = None
    cost_centre_code: T30 | None = None
    receipt_reference: T100 | None = None
    justification: T500 | None = None


class ClaimCreate(Body):
    company_id: ID
    employee_id: ID | None = None  # default: the caller's own employee record in the company
    purpose: T200
    claim_date: DAY | None = None
    lines: list[ClaimLineInput] = []


class ClaimUpdate(Body):
    purpose: T200 | None = None
    lines: list[ClaimLineInput] | None = None


class FinanceApproveBody(Body):
    gl_date: DAY | None = None


class ClaimReject(Body):
    stage: Stage
    reason: REASON


# --- reimbursement batches ------------------------------------------------------------------


class BatchClaim(BaseModel):
    id: int
    claim_number: str
    employee: EmployeeRef
    total_minor: int
    status: str


class BatchBank(BaseModel):
    id: int
    code: str
    name: str
    gl_account_code: str


class BatchSummary(BaseModel):
    id: int
    company_id: int
    batch_number: str
    status: BatchStatus
    payment_date: date
    total_minor: int
    currency_code: str
    claim_count: int
    bank_account: BatchBank
    prepared_by: UserRef
    prepared_at: datetime
    allowed_actions: list[BatchAction]


class Batch(BatchSummary):
    claims: list[BatchClaim]
    approved_by: UserRef | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None
    journal: JournalLink | None


class UnpaidClaim(BaseModel):
    id: int
    claim_number: str
    employee: EmployeeRef
    total_minor: int


class BatchPage(Page[BatchSummary]):
    unpaid_claims: list[UnpaidClaim]  # approved claims in no batch (candidates for a new batch)


class BatchCreate(Body):
    company_id: ID
    bank_account_id: ID | None = None
    bank_account_code: T30 | None = None
    payment_date: DAY
    claim_ids: list[ID] | None = None


class BatchReject(Body):
    reason: REASON


# --- 2240 balances --------------------------------------------------------------------------


class BalanceRow(BaseModel):
    employee_number: str | None
    employee_name: str | None
    claimed_minor: int
    reimbursed_minor: int
    subledger_minor: int
    ledger_minor: int
    difference_minor: int


class Balances(BaseModel):
    company_id: int
    as_at: date
    account: str
    currency_code: str
    rows: list[BalanceRow]
    subledger_total_minor: int
    ledger_total_minor: int
    difference_total_minor: int
    note: str
