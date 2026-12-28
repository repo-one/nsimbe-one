// Day 6 Project Finance: request and response shapes, from docs/architecture/day-06-plan.md "API contract" and ACs 1-14,
// and from the real outputs of backend/app/engines/projects/*.py.
//
// THE DAY 6 API (P5) MUST CONFORM TO THIS FILE. Conventions are those of Days 2-5:
//  - lists are `{items, total}` (`Page<T>`);
//  - money is an integer number of minor units in `*_minor` fields (never a float, never a string), in the company's
//    FUNCTIONAL currency (`currency_code` on the response) unless a field says "transaction". Signed fields say so;
//  - percentages are 2 dp TEXT ("13.04"). A figure that cannot be computed (division by zero) is `null` and its key
//    appears in `reasons` with a sentence, never 0;
//  - dates are "YYYY-MM-DD", timestamps ISO 8601 UTC;
//  - `allowed_actions` is computed by the server from the caller's permissions in the record's company, the record's
//    status and segregation of duties (approver is not the preparer). The UI shows a decision button only when it is listed;
//  - a journal link is `{id, journal_number} | null`;
//  - errors use the Day 1 envelope `{detail: {code, message}}`. Codes the UI relies on: `segregation_of_duties` (403),
//    `invalid_status` (409), `period_not_open` (409), `budget_exists`, `take_on_exists`, `take_on_period_not_closed`,
//    `wip_exists`, `period_not_valued`, `wip_not_computable`, `variation_empty`, `no_retention_held` (409),
//    `retention_contract_ambiguous` (409), `forbidden`.

import type { ApprovalItem, JournalLink, Page, UserRef } from './ap'

export type { JournalLink, Page, UserRef }

// ---- Categories (AC4) ----------------------------------------------------------------------------------------------

/** Categories an actual cost or a commitment can fall in (mapped by account code). */
export type CostCategory = 'materials' | 'subcontract' | 'labour' | 'plant_and_preliminaries' | 'other'
/** Categories a budget or a forecast can carry: `contingency` exists there only. */
export type BudgetCategory = CostCategory | 'contingency'

export type WorkflowStatus = 'pending_approval' | 'approved' | 'rejected'
/** The two decisions the server may offer on a pending record. */
export type DecisionAction = 'approve' | 'reject'

/** The caller's name for audit lines on a record. */
export interface WorkflowAudit {
  prepared_by: UserRef
  prepared_at: string
  approved_by: UserRef | null
  approved_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  rejection_reason: string | null
}

export interface CustomerRef {
  id: number
  code: string
  name: string
}

// ---- Project finance summary: the 24 figures of scenario F (AC9, AC10) ----------------------------------------------

/**
 * The 24 keys of `scenario-F.yaml` `expected.figures`, with their exact names. Each is rendered with the test id
 * `pf-<key>`.
 */
export interface ProjectFigures {
  contract_value_minor: number
  original_budget_minor: number
  original_margin_minor: number
  /** 2 dp text; null when the contract value is 0 (reason in `reasons`). */
  original_margin_pct: string | null
  actual_cost_to_date_minor: number
  open_commitments_minor: number
  actual_plus_committed_minor: number
  actual_plus_committed_over_original_budget_minor: number
  /** actual + committed > original budget. */
  overrun_flag: boolean
  uncommitted_estimate_to_complete_minor: number
  revised_estimated_total_cost_eac_minor: number
  cost_to_complete_etc_minor: number
  forecast_overrun_vs_budget_minor: number
  forecast_overrun_pct_of_budget_pct: string | null
  revised_forecast_margin_minor: number
  revised_margin_pct: string | null
  margin_erosion_minor: number
  /** Percentage points, 2 dp text. */
  margin_erosion_pp: string | null
  /** max(0, EAC - revised contract value). Display only: NOT posted. */
  onerous_contract_provision_minor: number
  percent_complete_cost_to_cost_pct: string | null
  earned_revenue_to_date_minor: number | null
  earned_margin_to_date_minor: number | null
  billed_to_date_minor: number
  /** Earned - billed. > 0 contract asset (under-billed), < 0 contract liability (over-billed). */
  contract_asset_under_billed_minor: number | null
  /** Extras beyond the bar's 24: the current budget (original + approved variations' cost change) and the overrun against it. */
  current_budget_minor?: number
  actual_plus_committed_over_current_budget_minor?: number
}

export type ProjectFigureKey = Exclude<keyof ProjectFigures, 'current_budget_minor' | 'actual_plus_committed_over_current_budget_minor'>

export type ContractPosition = 'contract_asset' | 'contract_liability' | 'balanced'

export interface ProjectContractValue {
  contract_id: number
  contract_number: string
  currency_code: string
  contract_value_minor: number
  functional_value_minor: number
  signed_on: string
}

/** `GET /projects/{id}/finance?as_at=`. */
export interface ProjectFinance {
  project_id: number
  project_code: string
  project_name: string
  company_id: number
  as_at: string
  /** The company's functional currency: the reporting currency of every figure. */
  currency_code: string
  figures: ProjectFigures
  /** A sentence for each null figure, by key. */
  reasons: Partial<Record<ProjectFigureKey, string>>
  /** Contract value after approved variations (revenue change, effective date <= as_at). */
  contract_value_revised_minor: number
  variation_revenue_change_minor: number
  contracts: ProjectContractValue[]
  current_budget_minor: number
  variation_cost_change_minor: number
  /** Four-category breakdown of actual cost (plus `other`, which may be 0). */
  actual_cost_breakdown: Record<CostCategory, number>
  open_commitments_breakdown: Record<CostCategory, number>
  uncommitted_breakdown: Record<BudgetCategory, number>
  eac_by_category: Record<BudgetCategory, number>
  /** Actual cost split by origin: brought forward at go-live and posted ledger entries (they add up to actual cost). */
  actual_take_on_minor: number
  actual_ledger_minor: number
  billed_take_on_minor: number
  billed_invoiced_minor: number
  /** Posted income (4000) with the project, shown separately from billing. */
  ledger_revenue_minor: number
  contract_position: ContractPosition | null
  forecast_id: number | null
  forecast_date: string | null
  commitments_excluded_count: number
  /** Sentences the reader must see (no approved budget, no approved forecast, a PO line with no rate ...). */
  flags: string[]
}

// ---- Portfolio ---------------------------------------------------------------------------------------------------------

export interface PortfolioRow {
  project_id: number
  project_code: string
  project_name: string
  status: 'active' | 'completed' | 'on_hold'
  contract_value_minor: number
  original_budget_minor: number
  current_budget_minor: number
  actual_cost_to_date_minor: number
  open_commitments_minor: number
  revised_estimated_total_cost_eac_minor: number
  revised_forecast_margin_minor: number
  revised_margin_pct: string | null
  overrun_flag: boolean
}

/** `GET /project-finance?company_id=&as_at=`. */
export interface Portfolio {
  company_id: number
  as_at: string
  currency_code: string | null
  items: PortfolioRow[]
  total: number
}

// ---- Cost report (AC9, AC13) -------------------------------------------------------------------------------------------

export interface CostReportRow {
  category: BudgetCategory
  label: string
  original_budget_minor: number
  current_budget_minor: number
  actual_minor: number
  committed_minor: number
  uncommitted_minor: number
  eac_minor: number
  /** EAC - current budget. Positive = over budget. */
  variance_minor: number
}

export interface CostReportTotals {
  original_budget_minor: number
  current_budget_minor: number
  actual_minor: number
  committed_minor: number
  uncommitted_minor: number
  eac_minor: number
  variance_minor: number
}

/** `GET /projects/{id}/cost-report?as_at=`. Approved variations change the current budget in total only. */
export interface CostReport {
  project_id: number
  as_at: string
  rows: CostReportRow[]
  variations_row: { label: string; current_budget_minor: number }
  totals: CostReportTotals
  statement: string
}

// ---- Actual costs (AC5) ------------------------------------------------------------------------------------------------

export interface ActualCostLine {
  /** `take_on`: brought forward at go-live, not in the ledger. `ledger`: a posted ledger entry. */
  source: 'take_on' | 'ledger'
  take_on_id: number | null
  journal_id: number | null
  journal_number: string | null
  line_number: number | null
  account_code: string | null
  gl_date: string
  category: CostCategory
  counterparty_code: string | null
  reference: string | null
  description: string
  /** Signed (Dr - Cr): a reversal nets the original. */
  amount_minor: number
}

/** `GET /projects/{id}/actual-costs?as_at=&category=`. */
export interface ActualCosts {
  project_id: number
  project_code: string
  as_at: string
  currency_code: string
  total_minor: number
  by_category: Record<CostCategory, number>
  take_on_minor: number
  ledger_minor: number
  take_on: { take_on_id: number; reference: string; label: string } | null
  lines: ActualCostLine[]
}

// ---- Commitments (AC6) -------------------------------------------------------------------------------------------------

export interface CommitmentLine {
  purchase_order_id: number
  po_number: string
  order_date: string
  supplier_code: string
  supplier_name: string
  line_id: number
  line_number: number
  description: string
  account_code: string
  category: CostCategory
  /** The PO's own currency. */
  currency_code: string
  /** Functional per 1 transaction unit at the as-at date; null when there is none (the line is then excluded). */
  exchange_rate: string | null
  ordered_transaction_minor: number
  received_transaction_minor: number
  invoiced_transaction_minor: number
  open_transaction_minor: number
  /** Functional amounts; null when excluded. */
  ordered_minor: number | null
  received_minor: number | null
  invoiced_minor: number | null
  open_minor: number | null
  /** "no rate for EURGBP on 2026-10-31" when excluded. */
  flag: string | null
  excluded: boolean
}

/** `GET /projects/{id}/commitments?as_at=`. Committed cost is not in the ledger. */
export interface Commitments {
  project_id: number
  project_code: string
  as_at: string
  currency_code: string
  total_minor: number
  ordered_minor: number
  received_minor: number
  invoiced_minor: number
  by_category: Record<CostCategory, number>
  lines: CommitmentLine[]
  excluded_count: number
  flags: string[]
  statement: string
}

// ---- Billing (AC10) ----------------------------------------------------------------------------------------------------

export interface BillingLine {
  source: 'take_on' | 'invoice'
  take_on_id: number | null
  invoice_id: number | null
  invoice_number: string | null
  invoice_date: string
  customer_code: string | null
  reference: string | null
  amount_minor: number
}

/** One ledger line of revenue (account 4000) carrying the project. `amount_minor` is functional, credit less debit. */
export interface RevenueLine {
  journal_id: number
  journal_number: string | null
  gl_date: string
  line_number: number
  account_code: string
  account_name: string
  description: string | null
  customer_code: string | null
  amount_minor: number
}

/** `GET /projects/{id}/billing?as_at=`. Retention-release invoices are not billing. */
export interface Billing {
  project_id: number
  as_at: string
  currency_code: string
  billed_minor: number
  take_on_billed_minor: number
  invoiced_minor: number
  ledger_revenue_minor: number
  lines: BillingLine[]
  /** The ledger lines behind `ledger_revenue_minor`, by GL date, journal number, line; always present. */
  revenue_lines: RevenueLine[]
  note: string
}

// ---- Budgets (AC3) -----------------------------------------------------------------------------------------------------

export interface CategoryLine {
  category: BudgetCategory
  amount_minor: number
}

export interface ProjectBudget extends WorkflowAudit {
  id: number
  project_id: number
  company_id: number
  budget_type: 'original'
  total_minor: number
  status: WorkflowStatus
  notes: string | null
  lines: CategoryLine[]
  allowed_actions: DecisionAction[]
}

/** `POST /projects/{id}/budgets`. Total must be above 0; one live original budget per project (409 `budget_exists`). */
export interface ProjectBudgetInput {
  lines: CategoryLine[]
  notes?: string
}

// ---- Take-on (D1) ------------------------------------------------------------------------------------------------------

export interface TakeOnCost {
  category: CostCategory
  amount_minor: number
}

export interface ProjectTakeOn extends WorkflowAudit {
  id: number
  project_id: number
  company_id: number
  /** "Brought forward at go-live (30 Sep 2026) — not posted to this ledger". The screens show it as sent. */
  label?: string
  /** In a closed period of the company. */
  take_on_date: string
  reference: string
  notes: string | null
  costs: TakeOnCost[]
  total_cost_minor: number
  billed_minor: number
  status: WorkflowStatus
  allowed_actions: DecisionAction[]
}

/** `POST /projects/{id}/take-on`. 422 `take_on_period_not_closed`; 409 `take_on_exists`; contingency is not a take-on category. */
export interface ProjectTakeOnInput {
  take_on_date: string
  reference: string
  notes?: string
  costs: TakeOnCost[]
  billed_minor: number
}

// ---- Variations (AC7) --------------------------------------------------------------------------------------------------

export interface ProjectVariation extends WorkflowAudit {
  id: number
  project_id: number
  company_id: number
  contract_id: number | null
  /** `VO-{project code}-{NNN}`. */
  variation_number: string
  description: string
  /** Signed. */
  revenue_change_minor: number
  /** Signed. */
  cost_change_minor: number
  effective_on: string
  status: WorkflowStatus
  /** "included", "approved - effective after the as-at date", "Not approved - not in the forecast" or "rejected". */
  effect: string
  allowed_actions: DecisionAction[]
}

/** `GET /projects/{id}/variations?as_at=`: the list plus the impact of the approved ones at the as-at date. */
export interface ProjectVariations extends Page<ProjectVariation> {
  project_id: number
  as_at: string
  currency_code: string
  approved_revenue_change_minor: number
  approved_cost_change_minor: number
  pending_revenue_change_minor: number
  pending_cost_change_minor: number
  impact: { contract_value_change_minor: number; budget_change_minor: number; forecast_margin_change_minor: number }
  pending_label: string
  note: string
}

/** `POST /projects/{id}/variations`. At least one of the two changes is non-zero (422 `variation_empty`). */
export interface ProjectVariationInput {
  description: string
  revenue_change_minor: number
  cost_change_minor: number
  effective_on: string
}

// ---- Forecasts (AC8) ---------------------------------------------------------------------------------------------------

export interface ForecastLine {
  category: BudgetCategory
  uncommitted_minor: number
}

/** Figures stored when a forecast is approved: the forecast history. */
export interface ForecastSnapshot {
  actual_minor: number
  committed_minor: number
  uncommitted_minor: number
  eac_minor: number
  revised_margin_minor: number
}

export interface ProjectForecast extends WorkflowAudit {
  id: number
  project_id: number
  company_id: number
  forecast_date: string
  commentary: string | null
  lines: ForecastLine[]
  total_uncommitted_minor: number
  status: WorkflowStatus
  /** Set on approval; null while pending or rejected. */
  snapshot: ForecastSnapshot | null
  allowed_actions: DecisionAction[]
}

/** `POST /projects/{id}/forecasts`. */
export interface ProjectForecastInput {
  forecast_date: string
  commentary?: string
  lines: ForecastLine[]
}

// ---- Work in progress (AC10) -------------------------------------------------------------------------------------------

export interface WipValuation extends WorkflowAudit {
  id: number
  project_id: number
  project_code: string
  project_name: string
  company_id: number
  period_id: number
  period_name: string
  valuation_date: string
  currency_code: string
  contract_value_minor: number
  actual_minor: number
  eac_minor: number
  /** 2 dp text; null when the estimate at completion is 0. */
  percent_complete: string | null
  earned_revenue_minor: number
  billed_minor: number
  /** Earned - billed: > 0 contract asset (under-billed), < 0 contract liability (over-billed). */
  contract_position_minor: number
  onerous_provision_minor: number
  status: WorkflowStatus
  /** Always null on Day 6: no WIP journal is posted. */
  journal_id: number | null
  allowed_actions: DecisionAction[]
}

/** `POST /projects/{id}/wip`. */
export interface WipInput {
  period_id: number
}

// ---- Retention (AC11, AC12; plan "Retention") --------------------------------------------------------------------------

export type CertificateType = 'practical_completion' | 'making_good_defects'
export type RetentionReleaseStatus = 'pending_approval' | 'posted' | 'rejected'
export type ReceiptStatus = 'not_received' | 'part_received' | 'received'
export type RetentionScheduleAction = 'prepare_release'

export interface RetentionTranche {
  /** 1 = practical completion; 2 = making good defects (final). */
  tranche: 1 | 2
  certificate_type: CertificateType
  /** Tranche 1: the PC certificate date when released, else the expected practical completion date. Tranche 2: the MGD date when released, else (actual or expected PC date) + defects months. */
  expected_date: string | null
  /** Unreleased tranche 1 = HALF_UP(held x share); unreleased tranche 2 = held - tranche 1; a released tranche shows the amount released. */
  amount_minor: number
  status: 'expected' | 'released'
  /** The release record, when the tranche has been prepared or released. */
  release_id: number | null
}

export interface RetentionHeldEntry {
  journal: JournalLink
  gl_date: string
  /** Signed 1110 movement (Dr +). */
  amount_minor: number
  reference: string | null
}

export interface RetentionReleaseRow {
  id: number
  certificate_type: CertificateType
  certificate_number: string
  certificate_date: string
  release_minor: number
  release_invoice_number: string
  customer_invoice: { id: number; invoice_number: string } | null
  journal: JournalLink | null
  receipt_status: ReceiptStatus
  status: RetentionReleaseStatus
}

/** `GET /contracts/{id}/retention?as_at=`: the schedule and the disclosure of one contract. */
export interface RetentionSchedule {
  contract_id: number
  contract_number: string
  company_id: number
  project_id: number
  project_code: string
  customer: CustomerRef
  as_at: string
  currency_code: string
  /** Σ signed 1110 ledger entries of the contract's customer and project, GL date <= as_at. */
  held_minor: number
  /** 2 dp text. */
  retention_rate: string
  release_1_share: string
  defects_period_months: number
  expected_completion_on: string | null
  tranches: RetentionTranche[]
  /** Σ unreleased tranche amounts whose expected date is after `due_after_one_year_cutoff`. */
  due_after_one_year_minor: number
  /** as_at + 1 year. */
  due_after_one_year_cutoff: string
  held_entries: RetentionHeldEntry[]
  releases: RetentionReleaseRow[]
  allowed_actions: RetentionScheduleAction[]
}

export interface RetentionSummaryRow {
  contract_id: number
  contract_number: string
  project_id: number
  project_code: string
  customer: CustomerRef
  currency_code: string
  held_minor: number
  due_after_one_year_minor: number
  /** Earliest expected date among the unreleased tranches; null when nothing is held. */
  next_expected_date: string | null
  /** True when more than one active contract shares the customer and project: held is 0 and nothing is guessed. */
  ambiguous?: boolean
  ambiguity_reason?: string | null
}

/** `GET /retention?company_id=&as_at=`: the company schedule and totals (functional currency). */
export interface CompanyRetention {
  company_id: number
  as_at: string
  currency_code: string
  items: RetentionSummaryRow[]
  total: number
  held_minor: number
  due_after_one_year_minor: number
}

export interface RetentionReceipt {
  id: number
  receipt_number: string
  status: string
  amount_minor: number
  journal: JournalLink | null
}

/** `GET /retention-releases/{id}`. */
export interface RetentionRelease extends WorkflowAudit {
  id: number
  contract_id: number
  contract_number: string
  company_id: number
  project_id: number
  project_code: string
  customer: CustomerRef
  currency_code: string
  certificate_type: CertificateType
  certificate_number: string
  /** Also the release invoice date and the GL date. */
  certificate_date: string
  held_before_minor: number
  release_minor: number
  held_after_minor: number
  release_invoice_number: string
  customer_invoice: { id: number; invoice_number: string; status: string } | null
  /** The release invoice's journal: Dr 1100 / Cr 1110. Null until posted. */
  journal: JournalLink | null
  receipt_status: ReceiptStatus
  receipts: RetentionReceipt[]
  status: RetentionReleaseStatus
  allowed_actions: DecisionAction[]
}

/** `POST /contracts/{id}/retention-releases` (-> RetentionRelease). 409 `no_retention_held`, `retention_contract_ambiguous`. */
export interface RetentionReleaseInput {
  certificate_type: CertificateType
  certificate_number: string
  certificate_date: string
  release_invoice_number: string
}

// ---- Approvals (plan "Approvals") --------------------------------------------------------------------------------------

/**
 * The Day 6 kinds `GET /approvals` adds: pending budgets, take-ons, variations, forecasts, WIP valuations and retention
 * releases awaiting the caller. They are `ApprovalItem` shapes with a wider `type` and the project to open them under;
 * `counterparty` is the project code and `action` is `approve`. Without `project_id` the page shows the number as text.
 */
export type ProjectApprovalType = 'project_budget' | 'project_take_on' | 'project_variation' | 'project_forecast' | 'work_in_progress' | 'retention_release'

export type ProjectApprovalItem = Omit<ApprovalItem, 'type'> & { type: ProjectApprovalType; project_id: number | null }
