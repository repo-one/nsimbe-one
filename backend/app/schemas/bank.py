"""Day 4 banking and reconciliation request and response schemas.

The response shapes are the contract of `frontend/src/types/bank.ts` (field for field). Requests:
integer `*_minor` amounts, bounded text without control characters, `YYYY-MM-DD` dates, unknown
fields refused (422). The only decimal strings are the statement import's opening and closing
balances, which the banking engine parses with `Decimal` from text.
"""

import unicodedata
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StrictBool, StrictInt, StringConstraints

from app.schemas.documents import CURRENCY, DAY, ID, T20, T30, T50, T100, T200, T500, Body
from app.schemas.gl import JournalLink, UserRef

BankPurpose = Literal["operating", "payroll", "deposit", "foreign_currency"]
CsvDelimiter = Literal[",", ";", "\t"]
CsvDateFormat = Literal["YYYY-MM-DD", "DD/MM/YYYY"]
BankTransactionStatus = Literal["unmatched", "matched", "duplicate"]
ReconciliationStatus = Literal["in_progress", "pending_signoff", "closed"]
MatchRule = Literal["R1", "manual", "R2_confirmed", "adjustment"]
MatchType = Literal["auto", "manual", "adjustment"]
MatchStatus = Literal["active", "reversed"]
ExceptionType = Literal[
    "duplicate_import",
    "reference_mismatch",
    "bank_fee",
    "unmatched_bank",
    "unpresented_payment",
    "deposit_in_transit",
    "currency_mismatch",
]
ExceptionRule = Literal["R0", "R2", "R3", "R4", "R5", "currency"]
ExceptionStatus = Literal["open", "resolved", "excluded", "timing", "superseded"]
AdjustmentKind = Literal["bank_charges", "suspense"]
AdjustmentStatus = Literal["pending_approval", "posted", "rejected"]
ReconciliationAction = Literal[
    "run_matching",
    "manual_match",
    "decide_proposal",
    "propose_adjustment",
    "submit",
    "sign_off",
    "reject_signoff",
]
SuspenseStatus = Literal["open", "pending_clearance", "cleared"]
SuspenseAction = Literal["prepare_clearance", "approve_clearance", "reject_clearance"]
BsrSource = Literal["bank_reconciliation", "sub_ledger", "suspense_register", "manual"]
BsrStatus = Literal["prepared", "reviewed", "rejected"]
BsrAction = Literal["prepare", "review", "reject"]


def _no_control(value: str) -> str:
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise ValueError("control characters are not allowed")
    return value


MAX_CSV_CHARS = 5_000_000  # the engine answers 413 above 1 MB of UTF-8; this only bounds the body
MAX_SIGNED_MINOR = 10**13
NonEmpty100 = Annotated[T100, Field(min_length=1)]
NonEmpty200 = Annotated[T200, Field(min_length=1)]
Column = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    AfterValidator(_no_control),
]
Reason = Annotated[T500, Field(min_length=5)]
Explanation = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
    AfterValidator(_no_control),
]
SignedMinor = Annotated[StrictInt, Field(ge=-MAX_SIGNED_MINOR, le=MAX_SIGNED_MINOR)]
DecimalText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=30),
    AfterValidator(_no_control),
]


class Page[T](BaseModel):
    items: list[T]
    total: int


class GlAccountRef(BaseModel):
    id: int
    code: str
    name: str


# ---- requests ---------------------------------------------------------------------------------


class BankAccountInput(Body):
    company_id: ID
    code: Annotated[str, Field(pattern=r"^BA-(UK|EU|ME)-[A-Z]{3}-[0-9]{2}$")]
    name: NonEmpty100
    bank_name: NonEmpty100
    masked_account_number: Annotated[T20, Field(min_length=1)]
    currency_code: CURRENCY
    purpose: BankPurpose
    gl_account_code: Annotated[str, Field(pattern=r"^[0-9]{4}$")]
    is_active: StrictBool = True
    opened_on: DAY | None = None


class StatementMappingInput(Body):
    name: NonEmpty100
    has_header: StrictBool
    delimiter: CsvDelimiter
    date_format: CsvDateFormat
    col_bank_txn_id: Column
    col_date: Column
    col_reference: Column
    col_amount: Column | None = None
    col_debit: Column | None = None
    col_credit: Column | None = None


class StatementImportInput(Body):
    bank_account_id: ID
    mapping_id: ID
    statement_reference: Annotated[T50, Field(min_length=1)]
    period_start: DAY
    period_end: DAY
    opening_balance: DecimalText
    closing_balance: DecimalText
    file_name: NonEmpty200
    csv_text: Annotated[str, Field(max_length=MAX_CSV_CHARS)]


class StartReconciliationInput(Body):
    statement_id: ID


class ManualMatchInput(Body):
    bank_transaction_ids: Annotated[list[ID], Field(min_length=1, max_length=500)]
    ledger_entry_ids: Annotated[list[ID], Field(min_length=1, max_length=500)]
    reason: Reason


class ReasonInput(Body):
    reason: Reason


class AdjustmentInput(Body):
    kind: AdjustmentKind


class ClearanceInput(Body):
    account_code: Annotated[str, Field(pattern=r"^[0-9]{4}$")]
    counterparty_type: Literal["customer", "supplier"] | None = None
    counterparty_code: T30 | None = None
    gl_date: DAY
    reason: Reason


class BsrPrepareInput(Body):
    company_id: ID
    period_id: ID
    account_code: Annotated[str, Field(pattern=r"^[0-9]{4}$")]
    supporting_balance_minor: SignedMinor | None = None
    explanation: Explanation


# ---- bank accounts ----------------------------------------------------------------------------


class ReconciliationRules(BaseModel):
    date_tolerance_days: int
    fee_keywords: str
    fee_account: GlAccountRef
    suspense_account: GlAccountRef


class StatementMapping(BaseModel):
    id: int
    bank_account_id: int
    name: str
    has_header: bool
    delimiter: CsvDelimiter
    date_format: CsvDateFormat
    col_bank_txn_id: str
    col_date: str
    col_reference: str
    col_amount: str | None
    col_debit: str | None
    col_credit: str | None


class BankAccountRef(BaseModel):
    id: int
    code: str
    name: str
    currency_code: str
    gl_account: GlAccountRef


class BankAccountSummary(BaseModel):
    id: int
    company_id: int
    code: str
    name: str
    bank_name: str
    masked_account_number: str
    currency_code: str
    purpose: BankPurpose
    gl_account: GlAccountRef
    is_active: bool
    opened_on: date | None
    ledger_balance_minor: int
    last_reconciled_period_end: date | None
    allowed_actions: list[Literal["edit", "manage_mappings"]]


class ReconciliationLink(BaseModel):
    id: int
    session_number: str
    status: ReconciliationStatus


class BankStatementSummary(BaseModel):
    id: int
    company_id: int
    bank_account: BankAccountRef
    statement_reference: str
    period_start: date
    period_end: date
    opening_balance_minor: int
    closing_balance_minor: int
    currency_code: str
    file_name: str
    rows_imported: int
    duplicates_excluded: int
    imported_by: UserRef
    imported_at: datetime
    reconciliation: ReconciliationLink | None


class ReconciliationSummary(BaseModel):
    id: int
    company_id: int
    session_number: str
    bank_account: BankAccountRef
    statement_id: int
    statement_reference: str
    period_start: date
    period_end: date
    status: ReconciliationStatus
    prepared_by: UserRef
    created_at: datetime
    signed_off_by: UserRef | None
    signed_off_at: datetime | None
    unreconciled_difference_minor: int
    open_exceptions: int


class BankAccountDetail(BankAccountSummary):
    rules: ReconciliationRules
    mappings: list[StatementMapping]
    statements: list[BankStatementSummary]
    reconciliations: list[ReconciliationSummary]


# ---- statements -------------------------------------------------------------------------------


class StatementPreviewRow(BaseModel):
    row_number: int
    bank_txn_id: str | None
    txn_date: date | None
    reference: str | None
    amount_minor: int | None
    is_duplicate: bool
    duplicate_of_row_number: int | None
    errors: list[str]


class BalanceCheck(BaseModel):
    opening_balance_minor: int
    closing_balance_minor: int
    rows_counted: int
    rows_net_minor: int
    computed_closing_minor: int
    difference_minor: int
    agrees: bool


class StatementPreview(BaseModel):
    currency_code: str
    row_count: int
    duplicate_count: int
    error_count: int
    rows: list[StatementPreviewRow]
    balance_check: BalanceCheck
    already_imported: bool


class BankTransactionRow(BaseModel):
    id: int
    row_number: int
    bank_txn_id: str
    txn_date: date
    reference: str
    amount_minor: int
    status: BankTransactionStatus
    duplicate_of_id: int | None
    match_rule: MatchRule | None
    exception_type: ExceptionType | None


class BankStatement(BankStatementSummary):
    rows: list[BankTransactionRow]
    allowed_actions: list[Literal["start_reconciliation"]]


# ---- reconciliations --------------------------------------------------------------------------


class ReconciliationFigures(BaseModel):
    currency_code: str
    is_snapshot: bool
    statement_closing_balance_minor: int
    ledger_balance_before_adjustments_minor: int
    adjustments_minor: int
    adjusted_ledger_balance_minor: int
    unadjusted_difference_minor: int
    unpresented_payments_minor: int
    deposits_in_transit_minor: int
    reconciled_bank_balance_minor: int
    unreconciled_difference_minor: int
    statement_rows_imported: int
    duplicate_rows_excluded: int
    auto_matched_pairs: int
    reference_mismatch_count: int
    bank_fee_rows: int
    bank_fees_minor: int
    unmatched_bank_rows: int
    unmatched_bank_minor: int
    unpresented_payment_count: int
    deposit_in_transit_count: int


class ReconStatementRow(BaseModel):
    id: int
    row_number: int
    bank_txn_id: str
    txn_date: date
    reference: str
    amount_minor: int
    status: BankTransactionStatus
    duplicate_of_id: int | None


class LedgerSourceDocument(BaseModel):
    type: str
    id: int
    number: str


class ReconLedgerLine(BaseModel):
    ledger_entry_id: int
    gl_date: date
    reference: str | None
    description: str | None
    amount_minor: int
    currency_code: str
    journal: JournalLink | None
    source_document: LedgerSourceDocument | None
    bank_ref: str | None


class ReconMatch(BaseModel):
    id: int
    match_type: MatchType
    rule: MatchRule
    reason: str | None
    status: MatchStatus
    bank_transaction_ids: list[int]
    ledger_entry_ids: list[int]
    created_by: UserRef
    created_at: datetime
    reversed_by: UserRef | None
    reversed_at: datetime | None
    reversal_reason: str | None
    allowed_actions: list[Literal["reverse"]]


class ReconException(BaseModel):
    id: int
    exception_type: ExceptionType
    rule: ExceptionRule
    status: ExceptionStatus
    bank_transaction_id: int | None
    ledger_entry_id: int | None
    amount_minor: int
    resolution: str | None
    adjustment_id: int | None
    match_id: int | None
    resolved_by: UserRef | None
    resolved_at: datetime | None
    note: str | None
    allowed_actions: list[Literal["confirm", "reject"]]


class AdjustmentLine(BaseModel):
    line_number: int
    account: GlAccountRef
    side: Literal["Dr", "Cr"]
    amount_minor: int
    bank_ref: str


class ReconAdjustment(BaseModel):
    id: int
    kind: AdjustmentKind
    gl_date: date
    total_minor: int
    status: AdjustmentStatus
    prepared_by: UserRef
    prepared_at: datetime
    approved_by: UserRef | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None
    journal: JournalLink | None
    lines: list[AdjustmentLine]
    allowed_actions: list[Literal["approve", "reject"]]


class SignoffRejection(BaseModel):
    reason: str
    rejected_by: UserRef
    rejected_at: datetime


class Reconciliation(ReconciliationSummary):
    figures: ReconciliationFigures
    rules: ReconciliationRules
    rows: list[ReconStatementRow]
    ledger_lines: list[ReconLedgerLine]
    matches: list[ReconMatch]
    exceptions: list[ReconException]
    adjustments: list[ReconAdjustment]
    submitted_by: UserRef | None
    submitted_at: datetime | None
    signoff_rejection: SignoffRejection | None
    allowed_actions: list[ReconciliationAction]


# ---- suspense ---------------------------------------------------------------------------------


class SuspenseBankTransaction(BaseModel):
    id: int
    bank_txn_id: str
    txn_date: date
    reference: str


class SuspenseSession(BaseModel):
    id: int
    session_number: str


class SuspenseClearance(BaseModel):
    account: GlAccountRef
    counterparty_type: Literal["customer", "supplier"] | None
    counterparty_code: str | None
    gl_date: date
    reason: str
    prepared_by: UserRef
    prepared_at: datetime
    approved_by: UserRef | None
    approved_at: datetime | None
    journal: JournalLink | None


class SuspenseItem(BaseModel):
    id: int
    company_id: int
    bank_account: BankAccountRef
    bank_transaction: SuspenseBankTransaction
    session: SuspenseSession | None
    amount_minor: int
    currency_code: str
    opened_on: date
    age_days: int
    status: SuspenseStatus
    journal: JournalLink | None
    clearance: SuspenseClearance | None
    allowed_actions: list[SuspenseAction]


# ---- balance sheet reconciliations ------------------------------------------------------------


class BsrReconciliation(BaseModel):
    id: int
    status: BsrStatus
    gl_balance_minor: int
    supporting_balance_minor: int
    difference_minor: int
    explanation: str
    prepared_by: UserRef
    prepared_at: datetime
    reviewed_by: UserRef | None
    reviewed_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None


class BsrAccountRef(GlAccountRef):
    account_type: str


class BsrRow(BaseModel):
    account: BsrAccountRef
    gl_balance_minor: int
    support_source: BsrSource
    supporting_balance_minor: int | None
    difference_minor: int | None
    currency_code: str
    support_note: str | None
    reconciliation: BsrReconciliation | None
    allowed_actions: list[BsrAction]


class BsrPeriod(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date
    status: Literal["future", "open", "closed"]


class BsrOverview(BaseModel):
    company_id: int
    period: BsrPeriod
    rows: list[BsrRow]
