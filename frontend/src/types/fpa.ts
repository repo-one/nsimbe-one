/**
 * Day 8 FP&A: response shapes of `/api/v1/budgets/**`, `/budget-variance`, `/forecasts/**` and `/forecast-scenarios/**`
 * (backend/app/schemas/fpa.py is the source of truth). Money is integer minor units in the entity's functional currency;
 * percentages are 2 dp strings. Budget and forecast lines and the account rows of variance / outturn are normal-side
 * (income and costs both positive); P&L line rows and `profit` use presentation signs. Nothing here is a stored balance.
 */
import type { UserRef, VarianceCell, VarianceStatus } from './reporting'

export type { UserRef, VarianceCell, VarianceStatus }

export type WorkflowStatus = 'draft' | 'submitted' | 'approved' | 'rejected'
export type BudgetAction = 'edit_lines' | 'import' | 'submit' | 'approve' | 'reject'
export type ForecastAction = 'edit_lines' | 'submit' | 'approve' | 'reject' | 'copy' | 'export'
export type ScenarioAction = 'edit_assumptions' | 'create_version'
export type Driver = 'revenue_pct' | 'cost_of_sales_pct' | 'payroll_pct' | 'overheads_pct'
export type Nature = 'income' | 'cost'

// ---- Requests -----------------------------------------------------------------------------------------------------------

export interface LineInput {
  account_code: string
  /** `YYYY-MM`. */
  period: string
  /** Normal-side minor units; null removes the line. */
  amount_minor: number | null
}

export interface BudgetCreateInput {
  company_id: number
  fiscal_year: number
  name: string
  code?: string
}

export interface ForecastCreateInput {
  company_id: number
  name: string
  base_budget_id: number
  actuals_through: string
  code?: string
}

export interface ForecastCopyInput {
  name: string
  actuals_through?: string
  code?: string
}

export interface ScenarioCreateInput {
  company_id: number
  base_version_id: number
  name: string
  code?: string
}

export interface AssumptionInput {
  driver: Driver
  /** A percentage with exactly 2 decimals, -100.00 to 1000.00. */
  value_pct: string
  from_period: string
  note?: string | null
}

// ---- Budgets ------------------------------------------------------------------------------------------------------------

export interface BudgetHeader {
  id: number
  company_id: number
  company_code: string
  fiscal_year: number
  code: string
  name: string
  status: WorkflowStatus
  prepared_by: UserRef | null
  prepared_at: string | null
  submitted_by: UserRef | null
  submitted_at: string | null
  approved_by: UserRef | null
  approved_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  reject_reason: string | null
  /** "Synthetic demonstration budget": shown wherever a budget figure appears. */
  labels: string[]
  allowed_actions: BudgetAction[]
}

export interface BudgetPage {
  items: BudgetHeader[]
  total: number
}

export interface BudgetLine {
  account_code: string
  account_name: string
  period: string
  amount_minor: number
}

export interface Budget extends BudgetHeader {
  currency_code: string
  /** The twelve `YYYY-MM` months of the financial year. */
  months: string[]
  lines: BudgetLine[]
  totals_by_account: Record<string, number>
  note: string
}

/** One row error of a CSV import: row 1 is the header, data rows start at 2. Extras depend on the code. */
export interface ImportRowError {
  row: number
  code: string
  message: string
  account_code?: string
  period?: string
  amount?: string
  first_row?: number
}

export interface BudgetImportResult {
  budget_id: number
  valid: boolean
  imported: number
  row_count: number
  errors: ImportRowError[]
  budget: Budget | null
}

// ---- Budget versus actual -----------------------------------------------------------------------------------------------

export interface VarianceAccount {
  account_id: number
  account_code: string
  account_name: string
  account_type: string
  nature: Nature
  month: VarianceCell
  ytd: VarianceCell
}

export interface VarianceLine {
  line_code: string
  label: string
  line_type: string
  account_codes: string[]
  month: VarianceCell
  ytd: VarianceCell
}

export interface BudgetVarianceResult {
  company_id: number
  company_code: string
  currency_code: string
  budget: { id: number; code: string; name: string; status: string; fiscal_year: number }
  date_from: string
  date_to: string
  ytd_from: string
  months: string[]
  accounts: VarianceAccount[]
  lines: VarianceLine[]
  lines_source: string | null
  profit: { month: VarianceCell; ytd: VarianceCell }
  sign_convention: string
  notes: string[]
  labels: string[]
  allowed_actions: ('drill' | 'export')[]
}

// ---- Forecasts ----------------------------------------------------------------------------------------------------------

export interface ForecastHeader {
  id: number
  company_id: number
  company_code: string
  fiscal_year: number
  code: string
  name: string
  status: WorkflowStatus
  base_budget_id: number
  base_budget_code: string
  copied_from_id: number | null
  /** `YYYY-MM`: months up to and including it are actual (read live from the ledger). */
  actuals_through: string
  prepared_by: UserRef | null
  prepared_at: string | null
  submitted_by: UserRef | null
  submitted_at: string | null
  approved_by: UserRef | null
  approved_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  reject_reason: string | null
  labels: string[]
  allowed_actions: ForecastAction[]
}

export interface ForecastPage {
  items: ForecastHeader[]
  total: number
}

export type MonthSource = 'actual' | 'forecast'

export interface ForecastMonth {
  period: string
  source: MonthSource
}

export interface ForecastCell {
  period: string
  amount_minor: number
  source: MonthSource
}

export interface ForecastAccount {
  account_id: number
  account_code: string
  account_name: string
  account_type: string
  nature: Nature
  months: ForecastCell[]
  actual_to_date_minor: number
  forecast_remaining_minor: number
  outturn_minor: number
  budget_minor: number
  variance_minor: number
  variance_pct: string | null
  variance_pct_reason: string | null
  status: VarianceStatus
}

export interface ForecastProfit {
  outturn_minor: number
  budget_minor: number
  variance_minor: number
  variance_pct: string | null
  variance_pct_reason: string | null
  status: VarianceStatus
  actual_to_date_minor: number
}

export interface Assumption {
  driver: Driver
  value_pct: string
  from_period: string
  note: string | null
}

export interface Forecast extends ForecastHeader {
  currency_code: string
  months: ForecastMonth[]
  editable_months: string[]
  accounts: ForecastAccount[]
  profit: ForecastProfit
  assumptions: Assumption[]
  sign_convention: string
  notes: string[]
}

// ---- Scenarios ----------------------------------------------------------------------------------------------------------

export interface ScenarioHeader {
  id: number
  company_id: number
  company_code: string
  code: string
  name: string
  base_version_id: number
  base_version_code: string
  created_by: UserRef | null
  created_at: string
  /** "What-if scenario — not a forecast of record". */
  label: string
  allowed_actions: ScenarioAction[]
}

export interface ScenarioPage {
  items: ScenarioHeader[]
  total: number
}

export interface ScenarioAccount {
  account_code: string
  account_name: string
  account_type: string
  nature: Nature
  driver: Driver | null
  /** Aligned with the scenario's `months`. */
  base_months_minor: number[]
  scenario_months_minor: number[]
  base_total_minor: number
  scenario_total_minor: number
  difference_minor: number
}

export interface ScenarioMonthProfit {
  period: string
  source: MonthSource
  base_profit_minor: number
  scenario_profit_minor: number
  profit_impact_minor: number
}

/** The engine's raw version header inside a scenario (`base_version`): user ids, not user references. */
export interface ScenarioBaseVersion {
  id: number
  company_id: number
  fiscal_year: number
  code: string
  name: string
  status: WorkflowStatus
  base_budget_id: number
  copied_from_id: number | null
  actuals_through: string
  prepared_by_user_id: number | null
  submitted_by_user_id: number | null
  approved_by_user_id: number | null
  rejected_by_user_id: number | null
  reject_reason: string | null
}

export interface Scenario extends ScenarioHeader {
  currency_code: string
  base_version: ScenarioBaseVersion
  assumptions: Assumption[]
  months: ForecastMonth[]
  accounts: ScenarioAccount[]
  /** Keyed by driver; accounts no driver applies to are grouped under `no_driver`. */
  by_driver: Record<string, { base_minor: number; scenario_minor: number; impact_minor: number }>
  profit: { base_minor: number; scenario_minor: number; impact_minor: number; by_month: ScenarioMonthProfit[] }
  notes: string[]
  labels: string[]
}
