"""Project finance schemas (Day 6). Response shapes follow `frontend/src/types/projects.ts`.

Money is an integer number of minor units in `*_minor` fields, in the company's FUNCTIONAL currency
(`currency_code` on the response) unless a field says "transaction". Percentages are 2 dp text; a
figure that cannot be computed is `null` and its key appears in `reasons`.
"""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictInt

from app.schemas.documents import DAY, ID, T50, T500, Body, JournalLink, UserRef
from app.schemas.gl import MAX_AMOUNT_MINOR

CostCategory = Literal["materials", "subcontract", "labour", "plant_and_preliminaries", "other"]
BudgetCategory = Literal[
    "materials", "subcontract", "labour", "plant_and_preliminaries", "other", "contingency"
]
WorkflowStatus = Literal["pending_approval", "approved", "rejected"]
DecisionAction = Literal["approve", "reject"]
CertificateType = Literal["practical_completion", "making_good_defects"]
RetentionReleaseStatus = Literal["pending_approval", "posted", "rejected"]
ReceiptStatus = Literal["not_received", "part_received", "received"]
SIGNED_AMOUNT = Annotated[StrictInt, Field(ge=-MAX_AMOUNT_MINOR, le=MAX_AMOUNT_MINOR)]
ZERO_UP = Annotated[StrictInt, Field(ge=0, le=MAX_AMOUNT_MINOR)]


class CustomerRef(BaseModel):
    id: int
    code: str
    name: str


class WorkflowAudit(BaseModel):
    prepared_by: UserRef
    prepared_at: datetime
    approved_by: UserRef | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None


class Page[T](BaseModel):
    items: list[T]
    total: int


# --- project finance summary (the 24 figures of scenario F) ---------------------------------


class ProjectFigures(BaseModel):
    contract_value_minor: int
    original_budget_minor: int
    original_margin_minor: int
    original_margin_pct: str | None
    actual_cost_to_date_minor: int
    open_commitments_minor: int
    actual_plus_committed_minor: int
    actual_plus_committed_over_original_budget_minor: int
    overrun_flag: bool
    uncommitted_estimate_to_complete_minor: int
    revised_estimated_total_cost_eac_minor: int
    cost_to_complete_etc_minor: int
    forecast_overrun_vs_budget_minor: int
    forecast_overrun_pct_of_budget_pct: str | None
    revised_forecast_margin_minor: int
    revised_margin_pct: str | None
    margin_erosion_minor: int
    margin_erosion_pp: str | None
    onerous_contract_provision_minor: int
    percent_complete_cost_to_cost_pct: str | None
    earned_revenue_to_date_minor: int | None
    earned_margin_to_date_minor: int | None
    billed_to_date_minor: int
    contract_asset_under_billed_minor: int | None
    current_budget_minor: int | None = None
    actual_plus_committed_over_current_budget_minor: int | None = None


class ProjectContractValue(BaseModel):
    contract_id: int
    contract_number: str
    currency_code: str
    contract_value_minor: int
    functional_value_minor: int
    signed_on: date


class ProjectStatements(BaseModel):
    revenue_method: str
    not_posted: str
    actual_vs_committed: str
    committed: str


class ProjectFinance(BaseModel):
    project_id: int
    project_code: str
    project_name: str
    company_id: int
    as_at: date
    currency_code: str
    figures: ProjectFigures
    reasons: dict[str, str]
    contract_value_revised_minor: int
    variation_revenue_change_minor: int
    contracts: list[ProjectContractValue]
    current_budget_minor: int
    variation_cost_change_minor: int
    actual_cost_breakdown: dict[str, int]
    open_commitments_breakdown: dict[str, int]
    uncommitted_breakdown: dict[str, int]
    eac_by_category: dict[str, int]
    actual_take_on_minor: int
    actual_ledger_minor: int
    billed_take_on_minor: int
    billed_invoiced_minor: int
    ledger_revenue_minor: int
    contract_position: Literal["contract_asset", "contract_liability", "balanced"] | None
    forecast_id: int | None
    forecast_date: date | None
    commitments_excluded_count: int
    flags: list[str]
    statements: ProjectStatements


# --- portfolio -------------------------------------------------------------------------------


class PortfolioRow(BaseModel):
    project_id: int
    project_code: str
    project_name: str
    status: Literal["active", "completed", "on_hold"]
    contract_value_minor: int
    original_budget_minor: int
    current_budget_minor: int
    actual_cost_to_date_minor: int
    open_commitments_minor: int
    revised_estimated_total_cost_eac_minor: int
    revised_forecast_margin_minor: int
    revised_margin_pct: str | None
    overrun_flag: bool


class Portfolio(BaseModel):
    company_id: int
    as_at: date
    currency_code: str | None
    items: list[PortfolioRow]
    total: int


# --- cost report -----------------------------------------------------------------------------


class CostReportRow(BaseModel):
    category: BudgetCategory
    label: str
    original_budget_minor: int
    current_budget_minor: int
    actual_minor: int
    committed_minor: int
    uncommitted_minor: int
    eac_minor: int
    variance_minor: int


class CostReportTotals(BaseModel):
    original_budget_minor: int
    current_budget_minor: int
    actual_minor: int
    committed_minor: int
    uncommitted_minor: int
    eac_minor: int
    variance_minor: int


class VariationsRow(BaseModel):
    label: str
    current_budget_minor: int


class CostReport(BaseModel):
    project_id: int
    as_at: date
    rows: list[CostReportRow]
    variations_row: VariationsRow
    totals: CostReportTotals
    statement: str


# --- actual costs, commitments, billing -----------------------------------------------------


class ActualCostLine(BaseModel):
    source: Literal["take_on", "ledger"]
    take_on_id: int | None
    journal_id: int | None
    journal_number: str | None
    line_number: int | None
    account_code: str | None
    gl_date: date
    category: CostCategory
    counterparty_code: str | None
    reference: str | None
    description: str
    amount_minor: int


class TakeOnLink(BaseModel):
    take_on_id: int
    reference: str
    label: str


class ActualCosts(BaseModel):
    project_id: int
    project_code: str
    as_at: date
    currency_code: str
    total_minor: int
    by_category: dict[str, int]
    take_on_minor: int
    ledger_minor: int
    take_on: TakeOnLink | None
    lines: list[ActualCostLine]


class CommitmentLine(BaseModel):
    purchase_order_id: int
    po_number: str
    order_date: date
    supplier_code: str
    supplier_name: str
    line_id: int
    line_number: int
    description: str
    account_code: str
    category: CostCategory
    currency_code: str
    exchange_rate: str | None
    ordered_transaction_minor: int
    received_transaction_minor: int
    invoiced_transaction_minor: int
    open_transaction_minor: int
    ordered_minor: int | None
    received_minor: int | None
    invoiced_minor: int | None
    open_minor: int | None
    flag: str | None
    excluded: bool


class Commitments(BaseModel):
    project_id: int
    project_code: str
    as_at: date
    currency_code: str
    total_minor: int
    ordered_minor: int
    received_minor: int
    invoiced_minor: int
    by_category: dict[str, int]
    lines: list[CommitmentLine]
    excluded_count: int
    flags: list[str]
    statement: str


class BillingLine(BaseModel):
    source: Literal["take_on", "invoice"]
    take_on_id: int | None
    invoice_id: int | None
    invoice_number: str | None
    invoice_date: date
    customer_code: str | None
    reference: str | None
    amount_minor: int


class RevenueLine(BaseModel):
    journal_id: int
    journal_number: str | None
    gl_date: date
    line_number: int
    account_code: str
    account_name: str
    description: str | None
    customer_code: str | None
    amount_minor: int


class Billing(BaseModel):
    project_id: int
    as_at: date
    currency_code: str
    billed_minor: int
    take_on_billed_minor: int
    invoiced_minor: int
    ledger_revenue_minor: int
    lines: list[BillingLine]
    revenue_lines: list[RevenueLine]
    note: str


# --- budgets ---------------------------------------------------------------------------------


class CategoryLine(BaseModel):
    category: BudgetCategory
    amount_minor: int


class ProjectBudget(WorkflowAudit):
    id: int
    project_id: int
    company_id: int
    budget_type: Literal["original"]
    total_minor: int
    status: WorkflowStatus
    notes: str | None
    lines: list[CategoryLine]
    allowed_actions: list[DecisionAction]


class BudgetLineInput(Body):
    category: BudgetCategory
    amount_minor: ZERO_UP


class ProjectBudgetInput(Body):
    lines: Annotated[list[BudgetLineInput], Field(min_length=1, max_length=6)]
    notes: T500 | None = None


# --- take-on ---------------------------------------------------------------------------------


class TakeOnCost(BaseModel):
    category: CostCategory
    amount_minor: int


class ProjectTakeOn(WorkflowAudit):
    id: int
    project_id: int
    company_id: int
    take_on_date: date
    reference: str
    notes: str | None
    costs: list[TakeOnCost]
    total_cost_minor: int
    billed_minor: int
    status: WorkflowStatus
    label: str
    allowed_actions: list[DecisionAction]


class TakeOnCostInput(Body):
    category: CostCategory
    amount_minor: ZERO_UP


class ProjectTakeOnInput(Body):
    take_on_date: DAY
    reference: Annotated[T50, Field(min_length=1)]
    notes: T500 | None = None
    costs: Annotated[list[TakeOnCostInput], Field(min_length=1, max_length=5)]
    billed_minor: ZERO_UP = 0


# --- variations ------------------------------------------------------------------------------


class ProjectVariation(WorkflowAudit):
    id: int
    project_id: int
    company_id: int
    contract_id: int | None
    variation_number: str
    description: str
    revenue_change_minor: int
    cost_change_minor: int
    effective_on: date
    status: WorkflowStatus
    effect: str = Field(
        description="The variation's effect at the request's as_at date "
        "(the demo date when none is given)."
    )

    allowed_actions: list[DecisionAction]


class VariationImpact(BaseModel):
    contract_value_change_minor: int
    budget_change_minor: int
    forecast_margin_change_minor: int


class ProjectVariations(Page[ProjectVariation]):
    project_id: int
    as_at: date
    currency_code: str
    approved_revenue_change_minor: int
    approved_cost_change_minor: int
    pending_revenue_change_minor: int
    pending_cost_change_minor: int
    impact: VariationImpact
    pending_label: str
    note: str


class ProjectVariationInput(Body):
    description: Annotated[T500, Field(min_length=1, max_length=300)]
    revenue_change_minor: SIGNED_AMOUNT = 0
    cost_change_minor: SIGNED_AMOUNT = 0
    effective_on: DAY


# --- forecasts -------------------------------------------------------------------------------


class ForecastLine(BaseModel):
    category: BudgetCategory
    uncommitted_minor: int


class ForecastSnapshot(BaseModel):
    actual_minor: int
    committed_minor: int
    uncommitted_minor: int
    eac_minor: int
    revised_margin_minor: int


class ProjectForecast(WorkflowAudit):
    id: int
    project_id: int
    company_id: int
    forecast_date: date
    commentary: str | None
    lines: list[ForecastLine]
    total_uncommitted_minor: int
    status: WorkflowStatus
    snapshot: ForecastSnapshot | None
    allowed_actions: list[DecisionAction]


class ForecastLineInput(Body):
    category: BudgetCategory
    uncommitted_minor: ZERO_UP


class ProjectForecastInput(Body):
    forecast_date: DAY
    commentary: Annotated[str, Field(max_length=1000)] | None = None
    lines: Annotated[list[ForecastLineInput], Field(min_length=1, max_length=6)]


# --- work in progress ------------------------------------------------------------------------


class WipValuation(WorkflowAudit):
    id: int
    project_id: int
    project_code: str
    project_name: str
    company_id: int
    period_id: int
    period_name: str
    valuation_date: date
    currency_code: str
    contract_value_minor: int
    actual_minor: int
    eac_minor: int
    percent_complete: str | None
    earned_revenue_minor: int
    billed_minor: int
    contract_position_minor: int
    onerous_provision_minor: int
    status: WorkflowStatus
    journal_id: int | None
    statement: str
    allowed_actions: list[DecisionAction]


class WipInput(Body):
    period_id: ID


# --- retention -------------------------------------------------------------------------------


class RetentionTranche(BaseModel):
    tranche: Literal[1, 2]
    certificate_type: CertificateType
    expected_date: date | None
    amount_minor: int
    status: Literal["expected", "released"]
    release_id: int | None
    expected_date_note: str | None = None
    due_after_one_year: bool = False


class RetentionHeldEntry(BaseModel):
    journal: JournalLink
    gl_date: date
    amount_minor: int
    reference: str | None
    line_number: int | None = None
    journal_source: str | None = None


class LinkedReleaseInvoice(BaseModel):
    id: int
    invoice_number: str


class RetentionReleaseRow(BaseModel):
    id: int
    certificate_type: CertificateType
    certificate_number: str
    certificate_date: date
    release_minor: int
    release_invoice_number: str
    customer_invoice: LinkedReleaseInvoice | None
    journal: JournalLink | None
    receipt_status: ReceiptStatus
    status: RetentionReleaseStatus


class RetentionSchedule(BaseModel):
    contract_id: int
    contract_number: str
    company_id: int
    project_id: int
    project_code: str
    customer: CustomerRef
    as_at: date
    currency_code: str
    held_minor: int
    retention_rate: str
    release_1_share: str
    defects_period_months: int
    expected_completion_on: date | None
    tranches: list[RetentionTranche]
    due_after_one_year_minor: int
    due_after_one_year_cutoff: date
    due_within_one_year_minor: int
    held_entries: list[RetentionHeldEntry]
    releases: list[RetentionReleaseRow]
    allowed_actions: list[Literal["prepare_release"]]


class RetentionSummaryRow(BaseModel):
    contract_id: int
    contract_number: str
    project_id: int
    project_code: str
    customer: CustomerRef
    currency_code: str
    held_minor: int
    due_after_one_year_minor: int
    next_expected_date: date | None
    ambiguous: bool = False
    ambiguity_reason: str | None = None


class CompanyRetention(BaseModel):
    company_id: int
    as_at: date
    currency_code: str
    items: list[RetentionSummaryRow]
    total: int
    held_minor: int
    due_after_one_year_minor: int
    due_within_one_year_minor: int


class RetentionReceipt(BaseModel):
    id: int
    receipt_number: str
    status: str
    amount_minor: int
    journal: JournalLink | None


class ReleaseInvoiceRef(BaseModel):
    id: int
    invoice_number: str
    status: str


class RetentionRelease(WorkflowAudit):
    id: int
    contract_id: int
    contract_number: str
    company_id: int
    project_id: int
    project_code: str
    customer: CustomerRef
    currency_code: str
    certificate_type: CertificateType
    certificate_number: str
    certificate_date: date
    held_before_minor: int
    release_minor: int
    held_after_minor: int
    release_invoice_number: str
    customer_invoice: ReleaseInvoiceRef | None
    journal: JournalLink | None
    receipt_status: ReceiptStatus
    receipts: list[RetentionReceipt]
    status: RetentionReleaseStatus
    allowed_actions: list[DecisionAction]


class RetentionReleaseInput(Body):
    certificate_type: CertificateType
    certificate_number: Annotated[T50, Field(min_length=1)]
    certificate_date: DAY
    release_invoice_number: Annotated[T50, Field(min_length=1, max_length=30)]
