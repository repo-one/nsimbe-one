import { makeMe } from '../../test/glFixtures'
import type {
  Assumption,
  Budget,
  BudgetAction,
  BudgetHeader,
  BudgetImportResult,
  BudgetVarianceResult,
  Forecast,
  ForecastAccount,
  ForecastAction,
  ForecastHeader,
  ImportRowError,
  Scenario,
  ScenarioAction,
  ScenarioHeader,
  UserRef,
  VarianceCell,
  WorkflowStatus,
} from '../../types/fpa'

/**
 * Test data for FP&A, shaped exactly like the real API responses (backend/app/schemas/fpa.py, services/fpa.py and the
 * engines under backend/app/engines/fpa; checked against responses captured from the running API: a forecast's header is
 * flat, a variance row has `month` and `ytd` cells, a scenario's `base_version` is the engine's raw header). The figures are
 * the demonstration budget's style (not bar figures): nothing here is asserted against the bar.
 */

export const BUDGET_LABEL = 'Synthetic demonstration budget'
export const SCENARIO_LABEL = 'What-if scenario — not a forecast of record'
export const OUTTURN_NOTE = 'Actual months are read live from the ledger; only forecast months are stored. Synthetic demonstration budget in the demonstration data.'

const GL = ['gl.journals.read', 'gl.ledger.read']
const READ = ['budgets.read', 'forecasts.read', 'reports.read', ...GL]

/** Finance Manager: prepares budgets, forecasts and scenarios. */
export const fm = makeMe(71, 'james.holloway', 'James Holloway', [...READ, 'budgets.manage', 'forecasts.manage', 'reports.export'])
/** Finance Director: approves budgets and forecasts. */
export const fd = makeMe(72, 'alison.crowther', 'Alison Crowther', [...READ, 'budgets.approve', 'forecasts.approve', 'reports.export'])
/** Auditor: reads and exports, changes nothing. */
export const auditor = makeMe(73, 'samuel.fenwick', 'Samuel Fenwick', [...READ, 'reports.export'])
/** Project manager: no FP&A permission. */
export const pm = makeMe(74, 'michael.brennan', 'Michael Brennan', ['reports.projects.read'])
/** Employee: no FP&A permission. */
export const employee = makeMe(75, 'eve.employee', 'Eve Employee', ['expenses.claim'])

export const ref = (id: number, name: string, title = 'Finance'): UserRef => ({ id, full_name: name, job_title: title })
export const fmRef = ref(71, 'James Holloway', 'Finance Manager')
export const fdRef = ref(72, 'Alison Crowther', 'Finance Director')

export const MONTHS = ['2026-10', '2026-11', '2026-12', '2027-01', '2027-02', '2027-03', '2027-04', '2027-05', '2027-06', '2027-07', '2027-08', '2027-09']

const AMOUNT_4000 = 100_000_000 // GBP 1,000,000.00 a month
const AMOUNT_6300 = 300_000 // GBP 3,000.00 a month

export function budgetHeader(over: Partial<BudgetHeader> = {}): BudgetHeader {
  return {
    id: 1,
    company_id: 1,
    company_code: 'MCUK',
    fiscal_year: 2026,
    code: 'BUD-MCUK-2026-01',
    name: 'Budget v1',
    status: 'draft',
    prepared_by: fmRef,
    prepared_at: '2026-11-20T09:00:00',
    submitted_by: null,
    submitted_at: null,
    approved_by: null,
    approved_at: null,
    rejected_by: null,
    rejected_at: null,
    reject_reason: null,
    labels: [BUDGET_LABEL],
    allowed_actions: [],
    ...over,
  }
}

export function makeBudget(over: Partial<Budget> = {}): Budget {
  return {
    ...budgetHeader(),
    currency_code: 'GBP',
    months: MONTHS,
    lines: MONTHS.flatMap((period) => [
      { account_code: '4000', account_name: 'Contract revenue', period, amount_minor: AMOUNT_4000 },
      { account_code: '6300', account_name: 'Utilities', period, amount_minor: AMOUNT_6300 },
    ]),
    totals_by_account: { '4000': AMOUNT_4000 * 12, '6300': AMOUNT_6300 * 12 },
    note: "Amounts are in the account's normal-side direction (income and costs positive).",
    ...over,
  }
}

export const budgetWith = (status: WorkflowStatus, actions: BudgetAction[], over: Partial<Budget> = {}): Budget => makeBudget({ status, allowed_actions: actions, ...over })

export const importResult = (over: Partial<BudgetImportResult> = {}): BudgetImportResult => ({ budget_id: 1, valid: true, imported: 2, row_count: 2, errors: [], budget: null, ...over })

export const rowErrors: ImportRowError[] = [
  { row: 3, code: 'unknown_account', message: 'Account 9999 is not in the chart of accounts.', account_code: '9999' },
  { row: 4, code: 'bad_amount', message: 'The amount must have exactly 2 decimals.', amount: '12.5' },
  { row: 6, code: 'duplicate_row', message: 'This account and month appear twice.', first_row: 2, account_code: '4000', period: '2026-11' },
]

export const CSV_WITH_ERRORS = 'account_code,period,amount\n4000,2026-10,1000.00\n9999,2026-10,5.00\n4000,2026-11,12.5\n4000,2026-12,1.00\n4000,2026-11,3.00'

// ---- Budget versus actual -----------------------------------------------------------------------------------------------

export const cell = (over: Partial<VarianceCell> = {}): VarianceCell => ({
  actual_minor: 0,
  budget_minor: 0,
  variance_minor: 0,
  variance_pct: null,
  variance_pct_reason: 'The budget is 0.',
  status: 'on_budget',
  ...over,
})

const revenueMonth = cell({ actual_minor: 125_680_000, budget_minor: 100_000_000, variance_minor: 25_680_000, variance_pct: '25.68', variance_pct_reason: null, status: 'favourable' })
const revenueYtd = cell({ actual_minor: 125_680_000, budget_minor: 200_000_000, variance_minor: -74_320_000, variance_pct: '-37.16', variance_pct_reason: null, status: 'adverse' })
const utilitiesMonth = cell({ actual_minor: 450_000, budget_minor: 300_000, variance_minor: 150_000, variance_pct: '50.00', variance_pct_reason: null, status: 'adverse' })
const materialsMonth = cell({ actual_minor: 14_295_090, budget_minor: 0, variance_minor: 14_295_090, status: 'adverse' })

export function makeVariance(over: Partial<BudgetVarianceResult> = {}): BudgetVarianceResult {
  return {
    company_id: 1,
    company_code: 'MCUK',
    currency_code: 'GBP',
    budget: { id: 1, code: 'BUD-MCUK-2026-01', name: 'Budget v1', status: 'approved', fiscal_year: 2026 },
    date_from: '2026-11-01',
    date_to: '2026-11-30',
    ytd_from: '2026-10-01',
    months: ['2026-11'],
    accounts: [
      { account_id: 30, account_code: '4000', account_name: 'Contract revenue', account_type: 'income', nature: 'income', month: revenueMonth, ytd: revenueYtd },
      { account_id: 31, account_code: '5100', account_name: 'Direct materials', account_type: 'cost_of_sales', nature: 'cost', month: materialsMonth, ytd: materialsMonth },
      { account_id: 40, account_code: '6300', account_name: 'Utilities', account_type: 'expense', nature: 'cost', month: utilitiesMonth, ytd: utilitiesMonth },
    ],
    lines: [
      { line_code: 'acct_4000', label: 'Contract revenue', line_type: 'accounts', account_codes: ['4000'], month: revenueMonth, ytd: revenueYtd },
      { line_code: 'acct_5100', label: 'Direct materials', line_type: 'accounts', account_codes: ['5100'], month: cell({ ...materialsMonth, actual_minor: -14_295_090, variance_minor: -14_295_090 }), ytd: materialsMonth },
      { line_code: 'acct_6300', label: 'Utilities', line_type: 'accounts', account_codes: ['6300'], month: cell({ ...utilitiesMonth, actual_minor: -450_000, budget_minor: -300_000, variance_minor: -150_000 }), ytd: utilitiesMonth },
    ],
    lines_source: 'PL-STD',
    profit: { month: cell({ actual_minor: 110_934_910, budget_minor: 99_700_000, variance_minor: 11_234_910, variance_pct: '11.27', variance_pct_reason: null, status: 'favourable' }), ytd: revenueYtd },
    sign_convention: 'Account rows: normal-side amounts (income and costs positive); variance = actual - budget, favourable for income when positive and for costs when negative. Line rows and profit: presentation signs (income +, costs -); a positive variance is favourable. Variance % = variance / |budget|, 2 dp half-up from unrounded values; not given when the budget is 0.',
    notes: ['Actuals are read from the ledger when this is generated; nothing is stored.', 'Budgets in the demonstration data are a synthetic demonstration budget.'],
    labels: [BUDGET_LABEL],
    allowed_actions: ['drill', 'export'],
    ...over,
  }
}

// ---- Forecasts ----------------------------------------------------------------------------------------------------------

export function forecastHeader(over: Partial<ForecastHeader> = {}): ForecastHeader {
  return {
    id: 1,
    company_id: 1,
    company_code: 'MCUK',
    fiscal_year: 2026,
    code: 'FC-MCUK-2026-01',
    name: 'Forecast v1',
    status: 'draft',
    base_budget_id: 1,
    base_budget_code: 'BUD-MCUK-2026-01',
    copied_from_id: null,
    actuals_through: '2026-10',
    prepared_by: fmRef,
    prepared_at: '2026-11-21T09:00:00',
    submitted_by: null,
    submitted_at: null,
    approved_by: null,
    approved_at: null,
    rejected_by: null,
    rejected_at: null,
    reject_reason: null,
    labels: [BUDGET_LABEL, OUTTURN_NOTE],
    allowed_actions: [],
    ...over,
  }
}

function forecastAccount(code: string, name: string, type: string, nature: 'income' | 'cost', actual: number, forecast: number, budget: number, status: ForecastAccount['status'], pct: string | null): ForecastAccount {
  const outturn = actual + forecast * 11
  return {
    account_id: Number(code),
    account_code: code,
    account_name: name,
    account_type: type,
    nature,
    months: MONTHS.map((period, index) => ({ period, amount_minor: index === 0 ? actual : forecast, source: index === 0 ? ('actual' as const) : ('forecast' as const) })),
    actual_to_date_minor: actual,
    forecast_remaining_minor: forecast * 11,
    outturn_minor: outturn,
    budget_minor: budget,
    variance_minor: outturn - budget,
    variance_pct: pct,
    variance_pct_reason: pct === null ? 'The budget is 0.' : null,
    status,
  }
}

export function makeForecast(over: Partial<Forecast> = {}): Forecast {
  return {
    ...forecastHeader(),
    currency_code: 'GBP',
    months: MONTHS.map((period, index) => ({ period, source: index === 0 ? ('actual' as const) : ('forecast' as const) })),
    editable_months: MONTHS.slice(1),
    accounts: [
      forecastAccount('4000', 'Contract revenue', 'income', 'income', 125_680_000, AMOUNT_4000, AMOUNT_4000 * 12, 'favourable', '2.14'),
      forecastAccount('6300', 'Utilities', 'expense', 'cost', 450_000, AMOUNT_6300, AMOUNT_6300 * 12, 'adverse', '0.19'),
      forecastAccount('5100', 'Direct materials', 'cost_of_sales', 'cost', 14_295_090, 0, 0, 'adverse', null),
    ],
    profit: { outturn_minor: 1_135_000_000, budget_minor: 1_196_400_000, variance_minor: -61_400_000, variance_pct: '-5.13', variance_pct_reason: null, status: 'adverse', actual_to_date_minor: 110_934_910 },
    assumptions: [],
    sign_convention: 'Account rows: normal-side amounts (income and costs positive); variance = outturn - budget. Profit: presentation signs (income +, costs -); positive is favourable.',
    notes: [OUTTURN_NOTE],
    ...over,
  }
}

export const forecastWith = (status: WorkflowStatus, actions: ForecastAction[], over: Partial<Forecast> = {}): Forecast => makeForecast({ status, allowed_actions: actions, ...over })

// ---- Scenarios ----------------------------------------------------------------------------------------------------------

export function scenarioHeader(over: Partial<ScenarioHeader> = {}): ScenarioHeader {
  return {
    id: 1,
    company_id: 1,
    company_code: 'MCUK',
    code: 'SC-MCUK-2026-01',
    name: 'Revenue up 10%',
    base_version_id: 1,
    base_version_code: 'FC-MCUK-2026-01',
    created_by: fmRef,
    created_at: '2026-11-22T10:00:00',
    label: SCENARIO_LABEL,
    allowed_actions: [],
    ...over,
  }
}

export const assumption = (over: Partial<Assumption> = {}): Assumption => ({ driver: 'revenue_pct', value_pct: '10.00', from_period: '2026-11', note: 'Pipeline', ...over })

export function makeScenario(over: Partial<Scenario> = {}): Scenario {
  return {
    ...scenarioHeader(),
    currency_code: 'GBP',
    base_version: {
      id: 1,
      company_id: 1,
      fiscal_year: 2026,
      code: 'FC-MCUK-2026-01',
      name: 'Forecast v1',
      status: 'approved',
      base_budget_id: 1,
      copied_from_id: null,
      actuals_through: '2026-10',
      prepared_by_user_id: 71,
      submitted_by_user_id: 71,
      approved_by_user_id: 72,
      rejected_by_user_id: null,
      reject_reason: null,
    },
    assumptions: [assumption()],
    months: MONTHS.map((period, index) => ({ period, source: index === 0 ? ('actual' as const) : ('forecast' as const) })),
    accounts: [
      {
        account_code: '4000',
        account_name: 'Contract revenue',
        account_type: 'income',
        nature: 'income',
        driver: 'revenue_pct',
        base_months_minor: MONTHS.map((_, index) => (index === 0 ? 125_680_000 : AMOUNT_4000)),
        scenario_months_minor: MONTHS.map((_, index) => (index === 0 ? 125_680_000 : 110_000_000)),
        base_total_minor: 1_225_680_000,
        scenario_total_minor: 1_335_680_000,
        difference_minor: 110_000_000,
      },
      {
        account_code: '6300',
        account_name: 'Utilities',
        account_type: 'expense',
        nature: 'cost',
        driver: 'overheads_pct',
        base_months_minor: MONTHS.map(() => AMOUNT_6300),
        scenario_months_minor: MONTHS.map(() => AMOUNT_6300),
        base_total_minor: 3_600_000,
        scenario_total_minor: 3_600_000,
        difference_minor: 0,
      },
    ],
    by_driver: { revenue_pct: { base_minor: 1_225_680_000, scenario_minor: 1_335_680_000, impact_minor: 110_000_000 }, overheads_pct: { base_minor: 3_600_000, scenario_minor: 3_600_000, impact_minor: 0 } },
    profit: {
      base_minor: 1_135_000_000,
      scenario_minor: 1_245_000_000,
      impact_minor: 110_000_000,
      by_month: [
        { period: '2026-10', source: 'actual', base_profit_minor: 110_934_910, scenario_profit_minor: 110_934_910, profit_impact_minor: 0 },
        { period: '2026-11', source: 'forecast', base_profit_minor: 99_700_000, scenario_profit_minor: 109_700_000, profit_impact_minor: 10_000_000 },
      ],
    },
    notes: ['Computed live; each account and month is rounded half-up once. Nothing is posted or stored as a figure.'],
    labels: [SCENARIO_LABEL, BUDGET_LABEL],
    allowed_actions: [],
    ...over,
  }
}

export const scenarioWith = (actions: ScenarioAction[], over: Partial<Scenario> = {}): Scenario => makeScenario({ allowed_actions: actions, ...over })
