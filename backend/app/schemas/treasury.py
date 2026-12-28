"""Treasury schemas (Day 5): contracts, FX transactions, intercompany, cash position, liquidity and
the settlement bank accounts. Response shapes follow `frontend/src/types/treasury.ts`."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.documents import (
    AMOUNT,
    CURRENCY,
    DAY,
    ID,
    T50,
    T200,
    Body,
    JournalLink,
    UserRef,
)
from app.schemas.fx import (
    CodeRef,
    CompanyCodeRef,
    FxDirection,
    TreasuryJournalLine,
)

# --- contracts ------------------------------------------------------------------------------

ContractAction = Literal["link_invoice"]
BillingBasis = Literal["milestones", "applications"]
SHARE_TEXT = Annotated[str, Field(pattern=r"^[0-9]{1,3}(\.[0-9]{1,2})?$", max_length=6)]


class LinkedInvoice(BaseModel):
    id: int
    invoice_number: str
    gross_minor: int
    status: str


class ContractMilestone(BaseModel):
    id: int
    code: str
    description: str
    share_percent: str
    amount_minor: int
    planned_on: date | None
    customer_invoice: LinkedInvoice | None
    linked_by: UserRef | None
    linked_at: datetime | None


class ContractSummary(BaseModel):
    id: int
    company_id: int
    contract_number: str
    customer: CodeRef
    project: CodeRef | None
    title: str
    currency_code: str
    contract_value_minor: int
    signed_on: date
    signing_rate: str
    status: Literal["active"]
    billing_basis: BillingBasis
    retention_rate: str
    retention_release_1_share: str
    defects_period_months: int
    expected_completion_on: date | None
    milestones_count: int
    milestones_linked_count: int
    created_by: UserRef
    created_at: datetime


class Contract(ContractSummary):
    milestones: list[ContractMilestone]
    allowed_actions: list[ContractAction]


class ContractPage(BaseModel):
    items: list[ContractSummary]
    total: int


class MilestoneInput(Body):
    code: Annotated[T50, Field(min_length=1, max_length=20)]
    description: Annotated[T200, Field(min_length=1)]
    share_percent: SHARE_TEXT
    amount_minor: AMOUNT
    planned_on: DAY | None = None


class ContractInput(Body):
    company_id: ID
    contract_number: Annotated[T50, Field(min_length=1, max_length=20)]
    customer_id: ID
    project_id: ID | None = None
    title: Annotated[T200, Field(min_length=1)]
    currency_code: CURRENCY
    contract_value_minor: AMOUNT
    signed_on: DAY
    # Day 6: a contract billed on `milestones` (the default) needs at least one milestone, one
    # billed on interim `applications` may have none (the engine answers 422 otherwise).
    billing_basis: BillingBasis | None = None
    retention_rate: SHARE_TEXT | None = None
    retention_release_1_share: SHARE_TEXT | None = None
    defects_period_months: Annotated[int, Field(strict=True, ge=0, le=60)] | None = None
    expected_completion_on: DAY | None = None
    milestones: Annotated[list[MilestoneInput], Field(max_length=50)] = []


class LinkInvoiceInput(Body):
    customer_invoice_id: ID


class ContractFxSummary(BaseModel):
    contract_id: int
    contract_number: str
    as_at: date
    currency_code: str
    functional_currency: str
    signing_rate: str
    closing_rate: str
    contract_value_eur_minor: int
    contract_gbp_at_signing_reference_minor: int
    m1_invoiced_eur_minor: int
    m1_invoiced_gbp_minor: int
    receipt_eur_minor: int
    receipt_gbp_at_0_8710_minor: int
    debtor_cleared_at_carrying_rate_minor: int
    realised_fx_minor: int
    open_debtor_at_31_oct_eur_minor: int
    open_debtor_carrying_before_revaluation_minor: int
    open_debtor_revalued_at_0_8725_minor: int
    unrealised_fx_on_debtor_minor: int
    unbilled_contract_value_eur_minor: int
    unbilled_exposure_at_signing_rate_minor: int
    unbilled_exposure_at_closing_rate_minor: int
    fx_movement_on_unbilled_exposure_since_signing_not_posted_minor: int
    recognised_fx_from_contract_in_october_minor: int


# --- bank references ------------------------------------------------------------------------


class TreasuryBankRef(BaseModel):
    id: int
    code: str
    name: str
    currency_code: str


class CashBankRef(TreasuryBankRef):
    gl_account_code: str


# --- FX transactions ------------------------------------------------------------------------

FxTransactionStatus = Literal["pending_approval", "posted", "rejected"]
FxTransactionAction = Literal["approve", "reject"]


class FxTransactionSummary(BaseModel):
    id: int
    company_id: int
    transaction_number: str
    trade_date: date
    sell_bank_account: TreasuryBankRef
    sell_currency: str
    sell_amount_minor: int
    buy_bank_account: TreasuryBankRef
    buy_currency: str
    buy_amount_minor: int
    sell_rate: str
    buy_rate: str
    realised_fx_minor: int
    realised_fx_direction: FxDirection
    reference: str | None
    status: FxTransactionStatus
    journal: JournalLink | None
    prepared_by: UserRef
    prepared_at: datetime
    allowed_actions: list[FxTransactionAction]


class FxTransaction(FxTransactionSummary):
    functional_currency: str
    posted_at: datetime | None
    journal_lines: list[TreasuryJournalLine]
    total_debit_minor: int
    total_credit_minor: int
    approved_by: UserRef | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None


class FxTransactionPage(BaseModel):
    items: list[FxTransactionSummary]
    total: int


class FxTransactionInput(Body):
    company_id: ID
    trade_date: DAY
    sell_bank_account_id: ID
    sell_amount_minor: AMOUNT
    buy_bank_account_id: ID
    buy_amount_minor: AMOUNT
    reference: T50 | None = None


# --- intercompany ---------------------------------------------------------------------------

IntercompanyStatus = Literal["pending_approval", "posted", "rejected"]
IntercompanyAction = Literal["approve", "reject"]


class IntercompanyAgreement(BaseModel):
    receivable_1300_minor: int
    payable_2300_minor: int
    difference_minor: int
    agrees: bool


class IntercompanySide(BaseModel):
    company: CompanyCodeRef
    functional_currency: str
    bank_account: TreasuryBankRef
    functional_amount_minor: int
    rate: str
    journal: JournalLink | None


class IntercompanySummary(BaseModel):
    id: int
    ic_number: str
    transaction_date: date
    currency_code: str
    amount_minor: int
    description: str
    status: IntercompanyStatus
    from_side: IntercompanySide
    to_side: IntercompanySide
    agreement: IntercompanyAgreement | None
    prepared_by: UserRef
    prepared_at: datetime
    allowed_actions: list[IntercompanyAction]


class IntercompanyJournalLines(BaseModel):
    company: CompanyCodeRef
    functional_currency: str
    lines: list[TreasuryJournalLine]
    total_debit_minor: int
    total_credit_minor: int


class IntercompanyTransaction(IntercompanySummary):
    journals: list[IntercompanyJournalLines]
    posted_at: datetime | None
    approved_by: UserRef | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None


class IntercompanyPage(BaseModel):
    items: list[IntercompanySummary]
    total: int


class CounterpartyAccount(BaseModel):
    id: int
    code: str
    name: str
    currency_code: str


class CounterpartyAccountList(BaseModel):
    items: list[CounterpartyAccount]


class IntercompanyInput(Body):
    from_company_id: ID
    to_company_id: ID
    transaction_date: DAY
    currency_code: CURRENCY
    amount_minor: AMOUNT
    from_bank_account_id: ID
    to_bank_account_id: ID
    description: Annotated[T200, Field(min_length=1)]


# --- cash position and liquidity ------------------------------------------------------------


class CashAccount(BaseModel):
    bank_account: CashBankRef
    balance_minor: int
    carrying_minor: int
    latest_statement_closing_minor: int | None
    latest_statement_date: date | None
    last_reconciled_period_end: date | None


class CashCompany(BaseModel):
    company: CompanyCodeRef
    functional_currency: str
    accounts: list[CashAccount]
    total_functional_minor: int
    rate_to_group: str | None
    total_group_minor: int | None


class CashPosition(BaseModel):
    scope: Literal["company", "group"]
    as_at: date
    companies: list[CashCompany]
    group_currency: str
    group_total_minor: int | None
    missing_rates: list[str]


class LiquidityBucket(BaseModel):
    key: str
    label: str
    start_date: date | None
    end_date: date | None
    opening_minor: int
    receipts_minor: int
    payments_minor: int
    closing_minor: int


class LiquidityCurrency(BaseModel):
    currency_code: str
    opening_cash_minor: int
    buckets: list[LiquidityBucket]
    closing_minor: int
    beyond_horizon_receipts_minor: int
    beyond_horizon_payments_minor: int
    rate: str | None
    opening_functional_minor: int | None
    closing_functional_minor: int | None


class LiquidityForecast(BaseModel):
    company_id: int
    as_at: date
    weeks: int
    functional_currency: str
    currencies: list[LiquidityCurrency]
    total_closing_functional_minor: int | None
    assumptions: list[str]


# --- settlement bank accounts ---------------------------------------------------------------


class SettlementBankAccount(BaseModel):
    id: int
    code: str
    name: str
    currency_code: str
    gl_account_code: str
    is_default: bool


class SettlementBankAccountList(BaseModel):
    items: list[SettlementBankAccount]
