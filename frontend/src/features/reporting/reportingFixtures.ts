import { makeMe } from '../../test/glFixtures'
import type {
  BudgetVariance,
  Drill,
  DrillAccount,
  DrillEntry,
  ForecastOutturn,
  Integrity,
  Kpis,
  Pack,
  PackAction,
  PackHeader,
  PackSectionCode,
  PackStatus,
  ProjectProfitability,
  ProjectProfitabilityRow,
  Statement,
  StatementKind,
  StatementLine,
  TrialBalance,
  VarianceCell,
} from '../../types/reporting'
import { BAR_F_ACTUAL_BREAKDOWN, BAR_F_COMMITTED_BREAKDOWN, BAR_F_FIGURES, BAR_F_PROJECT, BAR_F_REPORTING_DATE } from '../projects/barFixture'
import { BAR_H_PERIOD, BAR_H_RETENTION_NOTE_MINOR, BAR_H_TB_ROWS, BAR_H_TB_TOTALS, BAR_H_ZERO_ACCOUNTS, barLines } from './barFixtureH'

/**
 * Test data for Reporting. Every statement figure, account, date and project figure comes from the frozen bar (scenario H and
 * F), read at run time. The honesty strings are the API's wording (the UI must show them verbatim); everything else is neutral.
 */

export const FROM = BAR_H_PERIOD.start
export const TO = BAR_H_PERIOD.end
export const SCOPE_LABEL = 'Management information — unaudited; VAT, CIS and corporation tax out of scope'
export const OVERHEADS_POLICY = 'Policy: LCT site costs stay in overheads (CONVENTIONS section 9).'
export const NOT_BUILT_LABEL = 'Not built (stated): group consolidation, intercompany elimination, multi-currency translation'
export const BUDGET_LABEL = 'Synthetic demonstration budget'

const GL = ['gl.journals.read', 'gl.ledger.read', 'ap.read', 'ar.read']
const READ = ['reports.read', ...GL]

/** Finance Manager: prepares packs, reads budgets, exports. */
export const fm = makeMe(61, 'james.holloway', 'James Holloway', [...READ, 'reports.projects.read', 'reports.export', 'budgets.read', 'management_accounts.prepare'])
/** Finance Director: issues or returns packs. */
export const fd = makeMe(62, 'alison.crowther', 'Alison Crowther', [...READ, 'reports.projects.read', 'reports.export', 'budgets.read', 'management_accounts.issue'])
/** Auditor: reads and exports, changes nothing. */
export const auditor = makeMe(63, 'samuel.fenwick', 'Samuel Fenwick', [...READ, 'reports.projects.read', 'reports.export', 'budgets.read'])
/** Project manager: project profitability only (no statements, no export). */
export const pm = makeMe(64, 'michael.brennan', 'Michael Brennan', ['reports.projects.read'])
/** Nothing in Reporting. */
export const nobody = makeMe(65, 'nia.nobody', 'Nia Nobody', [])

const ref = (id: number, name: string) => ({ id, full_name: name, job_title: 'Finance' })
export const fmRef = ref(61, 'James Holloway')
export const fdRef = ref(62, 'Alison Crowther')

const SUBTOTALS: Record<StatementKind, string[]> = {
  pl: ['gross_profit', 'operating_profit', 'profit_before_tax', 'profit_for_period'],
  bs: ['non_current_assets', 'current_assets', 'total_assets', 'current_liabilities', 'net_assets', 'total_equity'],
  cf: ['net_cash_operating', 'net_increase_before_fx', 'net_increase_cash', 'cash_closing'],
}

export const okIntegrity = (...codes: string[]): Integrity => ({
  ok: true,
  checks: codes.map((code) => ({ code, ok: true, detail: `${code} holds.` })),
  unmapped_accounts: [],
})

export interface StatementOptions {
  /** Comparative columns to include (`ytd`, `prior_month_end`). */
  comparatives?: ('ytd' | 'prior_month_end')[]
  budget?: Statement['budget']
  showZero?: boolean
  allowed?: Statement['allowed_actions']
  integrity?: Integrity
  /** Every amount 0 (a seed-only database). */
  empty?: boolean
  from?: string
  to?: string
}

/** A statement response built from scenario H's rows of that statement. */
export function makeStatement(kind: StatementKind, options: StatementOptions = {}): Statement {
  const from = options.from ?? FROM
  const to = options.to ?? TO
  const comparatives = options.comparatives ?? (kind === 'bs' ? [] : ['ytd'])
  const lines: StatementLine[] = barLines(kind).map((row) => {
    const amount = options.empty ? 0 : row.amount_minor
    return {
      code: row.code,
      label: row.label,
      amount_minor: amount,
      amount: (amount / 100).toFixed(2),
      line_type: SUBTOTALS[kind].includes(row.code) ? 'subtotal' : 'accounts',
      drillable: true,
      comparatives: Object.fromEntries(comparatives.map((key) => [key, key === 'ytd' ? amount : 0])),
      drill: { statement: kind, line_code: row.code, date_from: kind === 'bs' ? null : from, date_to: to },
    }
  })
  return {
    company_id: 1,
    company_code: 'MCUK',
    currency_code: 'GBP',
    statement: kind,
    definition_code: kind === 'pl' ? 'PL-STD' : kind === 'bs' ? 'BS-STD' : 'CF-INDIRECT',
    date_from: kind === 'bs' ? null : from,
    date_to: to,
    as_at: kind === 'bs' ? to : null,
    show_zero: options.showZero ?? false,
    lines,
    comparative_ranges: Object.fromEntries(comparatives.map((key) => [key, key === 'ytd' ? { date_from: from, date_to: to } : { date_from: null, date_to: '2026-09-30' }])),
    notes: kind === 'bs' ? { retention_due_after_more_than_one_year_minor: BAR_H_RETENTION_NOTE_MINOR } : {},
    integrity: options.integrity ?? okIntegrity('ledger_balanced', 'no_unmapped_accounts', ...(kind === 'cf' ? ['cash_reconciled'] : kind === 'bs' ? ['profit_agrees'] : [])),
    policies: [OVERHEADS_POLICY],
    labels: [SCOPE_LABEL, NOT_BUILT_LABEL],
    budget: options.budget ?? null,
    allowed_actions: options.allowed ?? ['drill', 'export'],
  }
}

export interface TbOptions {
  includeZero?: boolean
  empty?: boolean
  allowed?: TrialBalance['allowed_actions']
  integrity?: Integrity
}

/** The trial balance of scenario H's closing rows (opening 0, the period equals the closing), plus zero accounts when asked. */
export function makeTrialBalance(options: TbOptions = {}): TrialBalance {
  const rows = BAR_H_TB_ROWS.map((row, index) => {
    const dr = options.empty ? 0 : Number(row.dr_minor)
    const cr = options.empty ? 0 : Number(row.cr_minor)
    return {
      account_id: 100 + index,
      code: String(row.account),
      name: String(row.name),
      account_type: 'asset',
      opening_debit_minor: 0,
      opening_credit_minor: 0,
      period_debit_minor: dr,
      period_credit_minor: cr,
      closing_debit_minor: dr,
      closing_credit_minor: cr,
    }
  })
  const zeros = options.includeZero
    ? BAR_H_ZERO_ACCOUNTS.map((code, index) => ({ account_id: 200 + index, code, name: `Zero balance account ${code}`, account_type: 'asset', opening_debit_minor: 0, opening_credit_minor: 0, period_debit_minor: 0, period_credit_minor: 0, closing_debit_minor: 0, closing_credit_minor: 0 }))
    : []
  const dr = options.empty ? 0 : Number(BAR_H_TB_TOTALS.dr_minor)
  const cr = options.empty ? 0 : Number(BAR_H_TB_TOTALS.cr_minor)
  return {
    company_id: 1,
    company_code: 'MCUK',
    currency_code: 'GBP',
    date_from: FROM,
    date_to: TO,
    include_zero: options.includeZero ?? false,
    rows: options.empty && !options.includeZero ? [] : [...rows, ...zeros].sort((a, b) => a.code.localeCompare(b.code)),
    opening_debit_total_minor: 0,
    opening_credit_total_minor: 0,
    period_debit_total_minor: dr,
    period_credit_total_minor: cr,
    closing_debit_total_minor: dr,
    closing_credit_total_minor: cr,
    integrity: options.integrity ?? okIntegrity('ledger_balanced', 'no_unmapped_accounts'),
    policies: [],
    labels: [SCOPE_LABEL],
    allowed_actions: options.allowed ?? ['drill', 'export'],
  }
}

export function withBudget(statement: Statement, budgetId: number): Statement {
  const cell = (actual: number, budget: number): VarianceCell => ({
    actual_minor: actual,
    budget_minor: budget,
    variance_minor: actual - budget,
    variance_pct: budget === 0 ? null : '-8.33',
    variance_pct_reason: budget === 0 ? 'Budget is 0.' : null,
    status: actual - budget < 0 ? 'adverse' : actual - budget > 0 ? 'favourable' : 'on_budget',
  })
  return {
    ...statement,
    budget: {
      available: true,
      budget_id: budgetId,
      budget_code: 'BUD-MCUK-2026-01',
      label: BUDGET_LABEL,
      lines: Object.fromEntries(statement.lines.slice(0, 3).map((line) => [line.code, { month: cell(line.amount_minor, line.amount_minor + 100), ytd: cell(line.amount_minor, line.amount_minor + 100) }])),
    },
  }
}

// ---- Project profitability (scenario F) --------------------------------------------------------------------------------------

export const PROJECT_CODE = BAR_F_PROJECT.code
export const PROJECT_AS_AT = BAR_F_REPORTING_DATE

export function makeProjectRow(): ProjectProfitabilityRow {
  const figures: Record<string, number | string | boolean | null> = { ...BAR_F_FIGURES, current_budget_minor: Number(BAR_F_FIGURES.original_budget_minor), actual_plus_committed_over_current_budget_minor: Number(BAR_F_FIGURES.actual_plus_committed_over_original_budget_minor) }
  return {
    project_id: 3,
    project_code: PROJECT_CODE,
    project_name: BAR_F_PROJECT.name,
    status: 'active',
    link: '/projects/3',
    figures,
    reasons: {},
    // The real breakdowns carry every category (`other` too), with 0 where the bar names none.
    actual_cost_breakdown: { materials: 0, subcontract: 0, labour: 0, plant_and_preliminaries: 0, other: 0, ...BAR_F_ACTUAL_BREAKDOWN },
    open_commitments_breakdown: { materials: 0, subcontract: 0, labour: 0, plant_and_preliminaries: 0, other: 0, ...BAR_F_COMMITTED_BREAKDOWN },
    flags: ['Actual plus committed is over the original budget.'],
    take_on: { label: 'pre-ledger take-on — not posted to this ledger', actual_cost_minor: 0, billed_minor: 0 },
    tie_out: {
      posted_actual_cost_minor: 0,
      day6_ledger_cost_minor: 0,
      cost_difference_minor: 0,
      posted_revenue_minor: 0,
      day6_ledger_revenue_minor: 0,
      revenue_difference_minor: 0,
      actual_cost_equals_ledger_plus_take_on: true,
      agrees: true,
    },
    wip: { label: 'Illustrative work-in-progress — not posted to the ledger', illustrative: true, posted: false, revenue_method: 'Cost-to-cost percentage of completion.', not_posted: 'No journal is posted for work in progress.' },
  }
}

export function makeProjects(items: ProjectProfitabilityRow[] = [makeProjectRow()], allowed: ProjectProfitability['allowed_actions'] = ['export']): ProjectProfitability {
  return {
    company_id: 1,
    company_code: 'MCUK',
    currency_code: 'GBP',
    as_at: PROJECT_AS_AT,
    total: items.length,
    tie_out_agrees: items.every((item) => item.tie_out.agrees),
    items,
    labels: { take_on: 'pre-ledger take-on — not posted to this ledger', wip: 'Illustrative work-in-progress — not posted to the ledger' },
    notes: ['Rows are Day 6 project finance figures.'],
    // The real API repeats the same statements across labels, honesty and notes.
    honesty: [SCOPE_LABEL, 'Illustrative work-in-progress — not posted to the ledger', 'pre-ledger take-on — not posted to this ledger', OVERHEADS_POLICY],
    allowed_actions: allowed,
  }
}

// ---- Drill-down --------------------------------------------------------------------------------------------------------------

export const entry = (over: Partial<DrillEntry> = {}): DrillEntry => ({
  entry_id: 812,
  gl_date: TO,
  journal_id: 96,
  journal_number: 'AP-UK-2026-10-0004',
  journal_link: '/gl/journals/96',
  line_number: 1,
  description: 'Subcontractor invoice',
  journal_source: 'ap_invoice',
  source_document: { type: 'supplier_invoice', id: 42, number: 'MCS-2026-112', link: '/ap/invoices/42' },
  project_code: 'LCT',
  counterparty_code: null,
  reference: null,
  bank_ref: null,
  debit_minor: 123400,
  credit_minor: 0,
  net_debit_minor: 123400,
  ...over,
})

export const drillAccount = (over: Partial<DrillAccount> = {}): DrillAccount => ({
  account_id: 31,
  code: '5200',
  name: 'Subcontractor costs',
  account_type: 'cost_of_sales',
  amount_minor: -123400,
  date_from: FROM,
  date_to: TO,
  sign: -1,
  opening_minor: null,
  closing_minor: null,
  movement_minor: null,
  source: null,
  entries: null,
  entries_total_net_debit_minor: null,
  ...over,
})

export const drill = (over: Partial<Drill> = {}): Drill => ({
  company_id: 1,
  currency_code: 'GBP',
  statement: 'pl',
  line_code: 'acct_5200',
  label: 'Subcontractor costs',
  column: 'amount',
  date_from: FROM,
  date_to: TO,
  kind: 'accounts',
  amount_minor: -123400,
  amount: '-1234.00',
  accounts: [drillAccount()],
  components: [],
  labels: [],
  allowed_actions: ['drill', 'export'],
  ...over,
})

// ---- Management accounts pack -------------------------------------------------------------------------------------------------

export const PERIOD = TO.slice(0, 7)

export function makeHeader(status: PackStatus, allowed: PackAction[], over: Partial<PackHeader> = {}): PackHeader {
  return {
    id: 5,
    company_id: 1,
    company_code: 'MCUK',
    period: PERIOD,
    period_id: 13,
    fiscal_year: 2026,
    status,
    budget_id: 1,
    forecast_version_id: 1,
    prepared_by: fmRef,
    prepared_at: '2026-11-02T09:00:00Z',
    submitted_by: status === 'draft' ? null : fmRef,
    submitted_at: status === 'draft' ? null : '2026-11-03T09:00:00Z',
    issued_by: status === 'issued' ? fdRef : null,
    issued_at: status === 'issued' ? '2026-11-04T09:00:00Z' : null,
    returned_by: null,
    returned_at: null,
    return_reason: null,
    issued_fingerprint: status === 'issued' ? '23:41:1000' : null,
    allowed_actions: allowed,
    ...over,
  }
}

const amountOf = (kind: StatementKind, code: string): number => barLines(kind).find((line) => line.code === code)?.amount_minor ?? 0

export const kpis = (): Kpis => ({
  company_id: 1,
  company_code: 'MCUK',
  currency_code: 'GBP',
  period: PERIOD,
  date_from: FROM,
  date_to: TO,
  kpis: [
    { code: 'revenue', label: 'Revenue', unit: 'minor', formula: 'Contract revenue (account 4000) for the period.', month: amountOf('pl', 'acct_4000'), ytd: amountOf('pl', 'acct_4000'), reason: null, ytd_reason: null, drill: { statement: 'pl', lines: ['acct_4000'], date_from: FROM, date_to: TO } },
    { code: 'gross_margin_pct', label: 'Gross margin %', unit: 'pct', formula: 'Gross profit / revenue x 100 (2 dp, half-up).', month: null, ytd: '17.91', reason: 'Revenue is 0 for the month.', ytd_reason: null, drill: { statement: 'pl', lines: ['gross_profit', 'acct_4000'], date_from: FROM, date_to: TO } },
    { code: 'cash', label: 'Cash', unit: 'minor', formula: 'Cash at bank as at the period end.', month: amountOf('bs', 'cash_at_bank'), ytd: null, reason: null, ytd_reason: null, drill: { statement: 'bs', lines: ['cash_at_bank'], as_at: TO } },
  ],
  integrity_ok: true,
  note: 'KPIs are computed live from the ledger.',
})

export const variance = (): BudgetVariance => {
  const cell = (actual: number, budget: number): VarianceCell => ({ actual_minor: actual, budget_minor: budget, variance_minor: actual - budget, variance_pct: '-1.00', variance_pct_reason: null, status: actual < budget ? 'adverse' : 'favourable' })
  return {
    budget: { id: 1, code: 'BUD-MCUK-2026-01', name: 'Budget v1', status: 'approved', fiscal_year: 2026 },
    date_from: FROM,
    date_to: TO,
    lines: [{ line_code: 'acct_4000', label: 'Contract revenue', line_type: 'accounts', month: cell(100, 200), ytd: cell(100, 200) }],
    profit: { month: cell(100, 200), ytd: cell(100, 200) },
    sign_convention: 'A positive variance is favourable.',
    notes: [],
    months: [PERIOD],
    lines_source: 'PL-STD',
    accounts: [],
  }
}

export const forecast = (): ForecastOutturn => ({
  version: { id: 1, code: 'FC-MCUK-2026-01', name: 'Forecast', status: 'approved', actuals_through: PERIOD, fiscal_year: 2026, base_budget_id: 1 },
  currency_code: 'GBP',
  months: [{ period: PERIOD, source: 'actual' }],
  accounts: [{ account_code: '4000', account_name: 'Contract revenue', nature: 'income', actual_to_date_minor: 1, forecast_remaining_minor: 2, outturn_minor: 3, budget_minor: 4, variance_minor: -1, variance_pct: '-25.00', variance_pct_reason: null, status: 'adverse' }],
  profit: { outturn_minor: 3, budget_minor: 4, variance_minor: -1, variance_pct: '-25.00', variance_pct_reason: null, status: 'adverse', actual_to_date_minor: 1 },
  assumptions: [],
  sign_convention: 'Account rows are normal-side.',
  notes: ['Actual months are read live from the ledger.'],
})

/** A statement as the pack sends it: no labels, allowed_actions, show_zero, as_at, amount text or drill objects, and no budget label. */
export function packStatement(kind: StatementKind, options: StatementOptions = {}): Statement {
  const full = makeStatement(kind, options)
  const { labels, allowed_actions, show_zero, as_at, ...rest } = full
  void labels
  void allowed_actions
  void show_zero
  void as_at
  return {
    ...rest,
    // The pack's sections send each comparative range as a [from, to] pair (from may be null), not as an object.
    comparative_ranges: Object.fromEntries(Object.entries(full.comparative_ranges).map(([name, range]) => [name, [(range as { date_from: string | null }).date_from, (range as { date_to: string }).date_to] as [string | null, string]])),
    lines: full.lines.map(({ amount, drill, ...line }) => {
      void amount
      void drill
      return line
    }),
    budget: full.budget ? { ...full.budget, label: undefined } : full.budget,
  }
}

/** A pack's budget block has `available`, `budget_code` and `lines` but no label. */
function packBudget(statement: Statement): Statement {
  return { ...statement, budget: statement.budget ? { ...statement.budget, label: undefined } : statement.budget }
}

export function packTrialBalance(): TrialBalance {
  const { labels, allowed_actions, include_zero, ...rest } = makeTrialBalance()
  void labels
  void allowed_actions
  void include_zero
  return rest
}

export function packProjects(): ProjectProfitability {
  const { honesty, allowed_actions, ...rest } = makeProjects()
  void honesty
  void allowed_actions
  return rest
}

export function makePack(status: PackStatus, allowed: PackAction[], over: Partial<Pack> = {}): Pack {
  const section = (code: PackSectionCode, title: string, data: unknown, comments: Pack['sections'][string]['comments'] = []) => ({ code, title, data, note: null, comments })
  return {
    ...makeHeader(status, allowed),
    currency_code: 'GBP',
    date_from: FROM,
    date_to: TO,
    ledger_fingerprint: '23:41:1000',
    ledger_change: { changed: false, entries_added: 0, message: null },
    integrity: okIntegrity('ledger_balanced', 'no_unmapped_accounts', 'profit_agrees', 'balance_sheet_balances', 'cash_reconciled', 'trial_balance_matches_ledger', 'period_balanced', 'budget_variance_agrees_pl'),
    labels: [SCOPE_LABEL, OVERHEADS_POLICY, 'Budgets in the demonstration data are a synthetic demonstration budget.', 'Forecast actual months are read live from the ledger; only forecast months are stored.', NOT_BUILT_LABEL],
    budget: { id: 1, code: 'BUD-MCUK-2026-01', name: 'Budget v1', status: 'approved' } as Record<string, unknown>,
    forecast_version: { id: 1, code: 'FC-MCUK-2026-01', name: 'Forecast', status: 'approved' },
    section_order: ['kpis', 'profit_and_loss', 'balance_sheet', 'cash_flow', 'trial_balance', 'project_profitability', 'budget_variance', 'forecast'],
    sections: {
      kpis: section('kpis', 'Key performance indicators', kpis(), [{ id: 5, section: 'kpis', line_code: null, body: 'Margin held up.', author: fmRef, created_at: '2026-11-02T10:00:00Z' }]),
      profit_and_loss: section('profit_and_loss', 'Profit and loss', packBudget(withBudget(packStatement('pl'), 1))),
      balance_sheet: section('balance_sheet', 'Balance sheet', packStatement('bs', { comparatives: ['prior_month_end'] })),
      cash_flow: section('cash_flow', 'Cash flow', packStatement('cf')),
      trial_balance: section('trial_balance', 'Trial balance', packTrialBalance()),
      project_profitability: section('project_profitability', 'Project profitability', packProjects()),
      budget_variance: section('budget_variance', 'Budget against actual', variance()),
      forecast: section('forecast', 'Forecast outturn', forecast()),
    },
    ...over,
  }
}

// ---- Request keys (the mock API matches the exact path and query) -------------------------------------------------------

export const key = {
  tb: (from = FROM, to = TO, zero = false) => `GET /reports/trial-balance?company_id=1&date_from=${from}&date_to=${to}${zero ? '&include_zero=true' : ''}`,
  pl: (from = FROM, to = TO, budget?: number, zero = false) => `GET /reports/profit-and-loss?company_id=1&date_from=${from}&date_to=${to}${budget ? `&budget_id=${budget}` : ''}${zero ? '&show_zero=true' : ''}`,
  bs: (asAt = TO, compare = false, zero = false) => `GET /reports/balance-sheet?company_id=1&as_at=${asAt}${compare ? '&compare=true' : ''}${zero ? '&show_zero=true' : ''}`,
  cf: (from = FROM, to = TO, zero = false) => `GET /reports/cash-flow?company_id=1&date_from=${from}&date_to=${to}${zero ? '&show_zero=true' : ''}`,
  projects: (asAt = PROJECT_AS_AT) => `GET /reports/project-profitability?company_id=1&as_at=${asAt}`,
  budgets: 'GET /budgets?company_id=1&fiscal_year=2026',
  packs: 'GET /management-accounts?company_id=1',
  pack: (id = 5) => `GET /management-accounts/${id}`,
}
