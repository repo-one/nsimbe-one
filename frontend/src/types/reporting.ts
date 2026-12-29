/**
 * Day 8 reporting: response shapes of `/api/v1/reports/**`, `/exports` and `/management-accounts/**`
 * (backend/app/schemas/reports.py is the source of truth). Money is integer minor units in the entity's functional currency;
 * percentages are 2 dp strings; nothing here is a stored balance (plan D4).
 */

export type StatementKind = 'pl' | 'bs' | 'cf'
export type ReportAction = 'drill' | 'export'
export type DrillColumn = 'amount' | 'ytd' | 'prior_month_end'
export type VarianceStatus = 'favourable' | 'adverse' | 'on_budget'

export interface IntegrityCheck {
  code: string
  ok: boolean
  detail: string
}

export interface UnmappedAccount {
  account_id: number
  code: string
  name: string
  account_type: string
  amount_minor: number
}

export interface Integrity {
  ok: boolean
  checks: IntegrityCheck[]
  unmapped_accounts: UnmappedAccount[]
}

export interface DrillParams {
  statement: StatementKind
  line_code: string
  date_from: string | null
  date_to: string
}

export interface StatementLine {
  code: string
  label: string
  amount_minor: number
  /** Major units, exactly 2 decimals: display text only, never arithmetic. Absent on a pack section's lines. */
  amount?: string
  line_type: 'accounts' | 'group' | 'subtotal' | 'fixed' | 'note' | string
  drillable: boolean
  /** Comparative column values by key (`ytd`, `prior_month_end`), integer minor units. */
  comparatives: Record<string, number>
  /** Absent on a pack section's lines: the section's own dates are then the drill range. */
  drill?: DrillParams | null
}

export interface VarianceCell {
  actual_minor: number
  budget_minor: number
  variance_minor: number
  variance_pct: string | null
  variance_pct_reason: string | null
  status: VarianceStatus
}

export interface LineBudget {
  month: VarianceCell
  ytd: VarianceCell
}

export interface StatementBudget {
  available: boolean
  budget_id?: number | null
  budget_code?: string | null
  /** Sent on the screen route; a pack section's budget block has none. */
  label?: string | null
  lines: Record<string, LineBudget>
}

export interface DateRange {
  date_from: string | null
  date_to: string
}

export interface Statement {
  company_id: number
  company_code: string
  currency_code: string
  statement: StatementKind
  definition_code: string
  date_from: string | null
  date_to: string
  /** The pack's sections omit `as_at`, `show_zero`, `labels` and `allowed_actions`; only the screen routes send them. */
  as_at?: string | null
  show_zero?: boolean
  lines: StatementLine[]
  /** The screen routes send `{date_from, date_to}`; a pack's sections send `[from, to]` (from may be null). */
  comparative_ranges: Record<string, DateRange | [string | null, string]>
  /** `retention_due_after_more_than_one_year_minor` on a balance sheet (the Day 6 disclosure). */
  notes: Record<string, number | string>
  integrity: Integrity
  policies?: string[]
  labels?: string[]
  budget?: StatementBudget | null
  allowed_actions?: ReportAction[]
}

export interface TrialBalanceRow {
  account_id: number
  code: string
  name: string
  account_type: string
  opening_debit_minor: number
  opening_credit_minor: number
  period_debit_minor: number
  period_credit_minor: number
  closing_debit_minor: number
  closing_credit_minor: number
}

export interface TrialBalance {
  company_id: number
  company_code: string
  currency_code: string
  date_from: string
  date_to: string
  include_zero?: boolean
  rows: TrialBalanceRow[]
  opening_debit_total_minor: number
  opening_credit_total_minor: number
  period_debit_total_minor: number
  period_credit_total_minor: number
  closing_debit_total_minor: number
  closing_credit_total_minor: number
  integrity?: Integrity
  policies?: string[]
  /** A pack section carries no `labels`, `include_zero` or `allowed_actions`. */
  labels?: string[]
  allowed_actions?: ReportAction[]
}

// ---- Drill-down ----------------------------------------------------------------------------------------------------------

export interface DrillSourceDocument {
  type: string
  id: number
  number: string
  /** A frontend path, or null where the screen has no id route (then show the number only). */
  link: string | null
}

export interface DrillEntry {
  entry_id: number
  gl_date: string
  journal_id: number
  journal_number: string | null
  journal_link: string
  line_number: number
  description: string | null
  journal_source: string
  source_document: DrillSourceDocument | null
  project_code: string | null
  counterparty_code: string | null
  reference: string | null
  bank_ref: string | null
  debit_minor: number
  credit_minor: number
  net_debit_minor: number
}

export interface DrillAccount {
  account_id: number
  code: string
  name: string
  account_type: string
  amount_minor: number
  date_from: string | null
  date_to: string
  sign: number
  opening_minor: number | null
  closing_minor: number | null
  movement_minor: number | null
  source: string | null
  entries?: DrillEntry[] | null
  entries_total_net_debit_minor?: number | null
}

export interface DrillComponent {
  code: string
  label: string
  amount_minor: number
}

export interface Drill {
  company_id: number
  currency_code: string
  statement: StatementKind
  line_code: string
  label: string
  column: DrillColumn
  date_from: string | null
  date_to: string
  kind: 'accounts' | 'components' | 'none'
  amount_minor: number
  amount: string
  accounts: DrillAccount[]
  components: DrillComponent[]
  labels: string[]
  allowed_actions: ReportAction[]
}

/** What the drill call needs: a statement line's `drill` object plus the column that was clicked. */
export interface DrillRequest {
  statement: StatementKind
  line: string
  date_from: string | null
  date_to: string
  as_at?: string
  column?: DrillColumn
  account_id?: number
  include_entries?: boolean
}

// ---- KPIs (pack section) --------------------------------------------------------------------------------------------------

export interface Kpi {
  code: string
  label: string
  unit: 'minor' | 'pct'
  formula: string
  month: number | string | null
  ytd: number | string | null
  reason: string | null
  ytd_reason: string | null
  drill: Record<string, unknown>
}

export interface Kpis {
  company_id: number
  company_code: string
  currency_code: string
  period: string
  date_from: string
  date_to: string
  kpis: Kpi[]
  integrity_ok: boolean
  note: string
  /** The pack's KPI section has no `labels` or `allowed_actions`. */
  labels?: string[]
  allowed_actions?: ReportAction[]
}

// ---- Project profitability ----------------------------------------------------------------------------------------------

export type ProjectFigureValue = number | string | boolean | null

export interface ProjectTieOut {
  posted_actual_cost_minor: number
  day6_ledger_cost_minor: number
  cost_difference_minor: number
  posted_revenue_minor: number
  day6_ledger_revenue_minor: number
  revenue_difference_minor: number
  actual_cost_equals_ledger_plus_take_on: boolean
  agrees: boolean
}

export interface ProjectProfitabilityRow {
  project_id: number
  project_code: string
  project_name: string
  status: string
  link: string
  /** The 24 scenario-F figure keys (plus two current-budget extras). */
  figures: Record<string, ProjectFigureValue>
  reasons: Record<string, string>
  actual_cost_breakdown: Record<string, number>
  open_commitments_breakdown: Record<string, number>
  flags: string[]
  take_on: { label: string; actual_cost_minor: number; billed_minor: number }
  tie_out: ProjectTieOut
  wip: { label: string; illustrative: boolean; posted: boolean; revenue_method?: string; not_posted?: string }
  contract_position?: unknown
}

export interface ProjectProfitability {
  company_id: number
  company_code: string
  currency_code: string
  as_at: string
  total: number
  tie_out_agrees: boolean
  items: ProjectProfitabilityRow[]
  labels: { take_on?: string; wip?: string } & Record<string, string>
  notes: string[]
  /** The pack's section has no `honesty` or `allowed_actions`. */
  honesty?: string[]
  allowed_actions?: ReportAction[]
}

// ---- Exports and management accounts --------------------------------------------------------------------------------------

export type PackStatus = 'draft' | 'in_review' | 'issued' | 'returned'
export type PackAction = 'comment' | 'submit' | 'issue' | 'return' | 'export'
export type PackSectionCode = 'kpis' | 'profit_and_loss' | 'balance_sheet' | 'cash_flow' | 'trial_balance' | 'project_profitability' | 'budget_variance' | 'forecast'

export interface UserRef {
  id: number
  full_name: string
  job_title?: string | null
}

export interface PackHeader {
  id: number
  company_id: number
  company_code: string
  period: string
  period_id: number
  fiscal_year: number
  status: PackStatus
  budget_id: number | null
  forecast_version_id: number | null
  prepared_by: UserRef | null
  prepared_at: string | null
  submitted_by: UserRef | null
  submitted_at: string | null
  issued_by: UserRef | null
  issued_at: string | null
  returned_by: UserRef | null
  returned_at: string | null
  return_reason: string | null
  issued_fingerprint: string | null
  allowed_actions: PackAction[]
}

export interface PackPage {
  items: PackHeader[]
  total: number
}

export interface PackComment {
  id: number
  section: string
  line_code: string | null
  body: string
  author: UserRef | null
  created_at: string
}

export interface PackSection {
  code: PackSectionCode
  title: string
  /** The section's engine payload: the same shape as the screen route (statement, trial balance, KPIs ...); null when not applicable. */
  data: unknown
  note: string | null
  comments: PackComment[]
}

export interface Pack extends PackHeader {
  currency_code: string
  date_from: string
  date_to: string
  budget: Record<string, unknown> | null
  forecast_version: Record<string, unknown> | null
  ledger_fingerprint: string
  ledger_change: { changed: boolean; entries_added: number; message: string | null }
  integrity: Integrity
  labels: string[]
  section_order: PackSectionCode[]
  sections: Record<string, PackSection>
}

export interface PackCreateInput {
  company_id: number
  period: string
  budget_id?: number
  forecast_version_id?: number
}

export interface PackCommentInput {
  section: PackSectionCode
  line_code?: string
  body: string
}

/** The few budget header fields the P&L budget picker and pack creation read (the FP&A screens own the full type). */
export interface BudgetOption {
  id: number
  code: string
  name: string
  status: string
  fiscal_year: number
}

export interface BudgetOptionPage {
  items: BudgetOption[]
  total: number
}

/** The budget-variance section of a pack (the `/budget-variance` payload: no `labels`; `accounts` are normal-side rows). */
export interface VarianceLine {
  line_code: string
  label: string
  line_type: string
  account_codes?: string[]
  month: VarianceCell
  ytd: VarianceCell
}

export interface BudgetVariance {
  company_id?: number
  company_code?: string
  currency_code?: string
  budget: { id: number; code: string; name: string; status: string; fiscal_year: number }
  date_from: string
  date_to: string
  ytd_from?: string
  months?: string[]
  accounts?: unknown[]
  lines: VarianceLine[]
  lines_source?: string
  profit: { month: VarianceCell; ytd: VarianceCell }
  sign_convention: string
  notes: string[]
}

/** The forecast section of a pack: the version header is nested under `version`; there are no `labels`. */
export interface ForecastOutturn {
  version: { id: number; code: string; name: string; status: string; actuals_through: string; fiscal_year?: number; base_budget_id?: number }
  currency_code?: string
  months?: { period: string; source: string }[]
  accounts: {
    account_code: string
    account_name: string
    nature: string
    actual_to_date_minor: number
    forecast_remaining_minor: number
    outturn_minor: number
    budget_minor: number
    variance_minor: number
    variance_pct: string | null
    variance_pct_reason: string | null
    status: VarianceStatus
  }[]
  profit: {
    outturn_minor: number
    budget_minor: number
    variance_minor: number
    variance_pct: string | null
    variance_pct_reason: string | null
    status: VarianceStatus
    actual_to_date_minor: number
  }
  assumptions?: unknown[]
  sign_convention?: string
  notes: string[]
}
