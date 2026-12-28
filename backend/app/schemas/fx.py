"""FX schemas (Day 5): currencies, rates, revaluation, exposure and the realised-FX register.

Response shapes follow `frontend/src/types/treasury.ts`. Money is an integer `*_minor` number,
rates are 4 dp text. Requests refuse unknown fields.
"""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.common import Currency
from app.schemas.documents import CURRENCY, DAY, ID, REASON, Body, JournalLink, UserRef

RateType = Literal["daily", "closing"]
RateSource = Literal["synthetic_bar", "synthetic_demo", "manual"]
CounterpartyKind = Literal["customer", "supplier", "contractor"]
FxItemKind = Literal["bank", "debtor", "creditor", "intercompany", "other"]
RevaluationStatus = Literal["proposed", "posted", "rejected"]
RevaluationAction = Literal["approve", "reject"]
JournalStatus = Literal["pending_approval", "posted", "rejected"]
SettlementKind = Literal["ap_payment", "ar_receipt", "fx_transaction"]
FxDirection = Literal["gain", "loss", "none"]
RATE_TEXT = Annotated[str, Field(pattern=r"^[0-9]{1,8}(\.[0-9]{1,4})?$", max_length=14)]


class CompanyCodeRef(BaseModel):
    id: int
    code: str
    short_name: str


class CodeRef(BaseModel):
    id: int
    code: str
    name: str


# --- currencies and rates -------------------------------------------------------------------


class CurrencyInfo(Currency):
    functional_for: list[CompanyCodeRef]


class ExchangeRate(BaseModel):
    id: int
    from_currency: str
    to_currency: str
    rate_date: date
    rate: str
    rate_type: RateType
    source: RateSource
    is_synthetic: bool
    created_by: UserRef | None


class ExchangeRatePage(BaseModel):
    items: list[ExchangeRate]
    total: int


class ExchangeRateInput(Body):
    from_currency: CURRENCY
    to_currency: CURRENCY
    rate_date: DAY
    rate_type: RateType
    rate: RATE_TEXT


# --- journal lines of the FX journals -------------------------------------------------------


class TreasuryJournalLine(BaseModel):
    line_number: int
    account_code: str
    account_name: str
    side: Literal["Dr", "Cr"]
    currency_code: str
    transaction_amount_minor: int
    exchange_rate: str
    functional_amount_minor: int
    counterparty_type: CounterpartyKind | None
    counterparty_code: str | None
    reference: str | None


# --- positions, items and revaluation -------------------------------------------------------


class LinkedDocument(BaseModel):
    type: Literal["supplier_invoice", "supplier_credit_note", "customer_invoice"]
    id: int
    number: str


class FxPositionItem(BaseModel):
    item_kind: FxItemKind
    account_code: str
    account_name: str
    currency_code: str
    bank_account_code: str | None
    counterparty_type: CounterpartyKind | None
    counterparty_code: str | None
    counterparty_name: str | None
    reference: str | None
    linked_document: LinkedDocument | None
    transaction_balance_minor: int
    carrying_minor: int


class FxRevaluationItem(FxPositionItem):
    item_number: int
    closing_rate: str
    revalued_minor: int
    unrealised_fx_minor: int
    item_journal_line_number: int | None
    fx_journal_line_number: int | None


class PeriodRef(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date
    status: Literal["future", "open", "closed"]


class RevaluationInput(Body):
    company_id: ID
    period_id: ID


class RevaluationPreview(BaseModel):
    company_id: int
    period: PeriodRef
    revaluation_date: date
    functional_currency: str
    items: list[FxRevaluationItem]
    items_count: int
    total_gain_minor: int
    total_loss_minor: int
    net_unrealised_minor: int
    journal_lines: list[TreasuryJournalLine]
    total_debit_minor: int
    total_credit_minor: int
    anomalies: list[str]


class RevaluationSummary(BaseModel):
    id: int
    company_id: int
    revaluation_number: str
    period: PeriodRef
    revaluation_date: date
    status: RevaluationStatus
    functional_currency: str
    items_count: int
    total_gain_minor: int
    total_loss_minor: int
    net_unrealised_minor: int
    journal: JournalLink
    journal_status: JournalStatus
    prepared_by: UserRef
    prepared_at: datetime
    allowed_actions: list[RevaluationAction]


class Revaluation(RevaluationSummary):
    items: list[FxRevaluationItem]
    journal_lines: list[TreasuryJournalLine]
    total_debit_minor: int
    total_credit_minor: int
    approved_by: UserRef | None
    approved_at: datetime | None
    posted_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None


class RevaluationPage(BaseModel):
    items: list[RevaluationSummary]
    total: int


class RejectInput(Body):
    reason: REASON


# --- exposure -------------------------------------------------------------------------------


class CurrencyExposure(BaseModel):
    currency_code: str
    monetary_assets_minor: int
    monetary_liabilities_minor: int
    net_exposure_minor: int
    carrying_minor: int
    as_at_rate: str | None
    valued_minor: int | None
    missing_rate_message: str | None


class ContractExposure(BaseModel):
    contract_id: int
    contract_number: str
    title: str
    customer_name: str
    currency_code: str
    contract_value_minor: int
    unbilled_minor: int
    signing_rate: str
    as_at_rate: str | None
    unbilled_at_signing_rate_minor: int
    unbilled_at_as_at_rate_minor: int | None
    movement_since_signing_minor: int | None
    missing_rate_message: str | None
    label: str


class FxExposure(BaseModel):
    company_id: int
    as_at: date
    functional_currency: str
    currencies: list[CurrencyExposure]
    items: list[FxPositionItem]
    contracts: list[ContractExposure]
    anomalies: list[str]


# --- realised FX register -------------------------------------------------------------------


class RegisterJournal(BaseModel):
    id: int
    journal_number: str | None


class RealisedFxRow(BaseModel):
    journal: RegisterJournal
    journal_line_number: int
    gl_date: date
    # Null (with `traced` false) for a 7100 line whose settlement cannot be found.
    settlement_kind: SettlementKind | None
    settlement_id: int | None
    settlement_number: str
    document_number: str | None
    counterparty_code: str | None
    currency_code: str
    transaction_amount_minor: int
    carrying_cleared_minor: int
    functional_settled_minor: int
    realised_fx_minor: int
    direction: FxDirection
    traced: bool


class RealisedFxRegister(BaseModel):
    company_id: int
    date_from: date
    date_to: date
    functional_currency: str
    rows: list[RealisedFxRow]
    register_total_minor: int
    ledger_7100_movement_minor: int
    agrees: bool
