import type { Driver, ImportRowError, VarianceStatus, WorkflowStatus } from '../../types/fpa'

/** Permission codes of Day 8 FP&A (judged per entity). */
export const P_BUDGETS_READ = 'budgets.read'
export const P_BUDGETS_MANAGE = 'budgets.manage'
export const P_FORECASTS_READ = 'forecasts.read'
export const P_FORECASTS_MANAGE = 'forecasts.manage'
export const P_REPORTS_READ = 'reports.read'
export const P_LEDGER_READ = 'gl.ledger.read'

export const FPA_SECTIONS = [
  { path: '/fpa/budgets', label: 'Budgets' },
  { path: '/fpa/variance', label: 'Budget versus actual' },
  { path: '/fpa/forecasts', label: 'Forecasts' },
  { path: '/fpa/scenarios', label: 'Scenarios' },
] as const

/** What FP&A does not build: stated on screen (plan AC13). The honesty strings of budgets and scenarios come from the API. */
export const NOT_BUILT =
  'Not built (stated): budgets by cost centre or project (Project Finance holds project budgets), rolling forecasts beyond one financial year, group consolidation and multi-currency translation. A rejected budget or forecast is final: prepare a new one.'

export const WORKFLOW_LABEL: Record<WorkflowStatus, string> = { draft: 'Draft', submitted: 'Submitted', approved: 'Approved', rejected: 'Rejected' }

export const DRIVERS: readonly { driver: Driver; label: string; hint: string }[] = [
  { driver: 'revenue_pct', label: 'Revenue', hint: 'Income accounts' },
  { driver: 'cost_of_sales_pct', label: 'Cost of sales', hint: 'Cost of sales accounts' },
  { driver: 'payroll_pct', label: 'Payroll', hint: 'Payroll cost accounts' },
  { driver: 'overheads_pct', label: 'Overheads', hint: 'All other expense accounts' },
]

export const DRIVER_LABEL: Record<Driver, string> = { revenue_pct: 'Revenue', cost_of_sales_pct: 'Cost of sales', payroll_pct: 'Payroll', overheads_pct: 'Overheads' }

export const NATURE_LABEL: Record<string, string> = { income: 'Income', cost: 'Cost' }

export const VARIANCE_WORDS: Record<VarianceStatus, string> = { favourable: 'Favourable', adverse: 'Adverse', on_budget: 'On budget' }

/** 2026 -> "FY2026/27". */
export function fiscalYearLabel(year: number): string {
  return `FY${year}/${String((year + 1) % 100).padStart(2, '0')}`
}

const SHORT_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'] as const

/** "2026-10" -> "Oct 2026". */
export function shortMonth(period: string): string {
  const [year, month] = period.split('-')
  const name = SHORT_MONTHS[Number(month) - 1]
  return year && name ? `${name} ${year}` : period
}

/** The twelve `YYYY-MM` months of a financial year starting in `startMonth` of `year` (FY2026/27 with start month 10: 2026-10 ... 2027-09). */
export function monthsOfYear(year: number, startMonth: number): string[] {
  return Array.from({ length: 12 }, (_, index) => {
    const zero = startMonth - 1 + index
    const y = year + Math.floor(zero / 12)
    const m = (zero % 12) + 1
    return `${y}-${String(m).padStart(2, '0')}`
  })
}

/** The last calendar day of a `YYYY-MM` month, by calendar arithmetic only. */
export function monthEnd(period: string): string {
  const [year, month] = period.split('-').map(Number) as [number, number]
  const day = new Date(Date.UTC(year, month, 0)).getUTCDate()
  return `${period}-${String(day).padStart(2, '0')}`
}

export const monthStart = (period: string): string => `${period}-01`

/** A percentage in the form the API wants: exactly 2 decimals, -100.00 to 1000.00. Returns an error message or null. */
export function percentageProblem(text: string): string | null {
  const raw = text.trim()
  if (!/^-?\d+\.\d{2}$/.test(raw)) return 'Enter a percentage with exactly 2 decimals, for example 5.00 or -2.50.'
  const negative = raw.startsWith('-')
  const [whole = '0', fraction = '00'] = raw.replace('-', '').split('.')
  const hundredths = BigInt(whole) * 100n + BigInt(fraction)
  const signed = negative ? -hundredths : hundredths
  if (signed < -10000n || signed > 100000n) return 'The percentage must be between -100.00 and 1000.00.'
  return null
}

/** The account code of CSV data row `row` (row 1 is the header), so an error can be shown against its row even when the API sends no code. */
export function csvAccountOfRow(csvText: string, row: number): string | null {
  const line = csvText.split(/\r?\n/)[row - 1]
  if (line === undefined) return null
  const first = line.split(',')[0]?.trim()
  return first ? first : null
}

/** The extra facts the API attaches to a row error, in words. */
export function rowErrorExtras(error: ImportRowError): string {
  const parts: string[] = []
  if (error.period) parts.push(`period ${error.period}`)
  if (error.amount) parts.push(`amount ${error.amount}`)
  if (error.first_row) parts.push(`first seen on row ${error.first_row}`)
  return parts.join(', ')
}

/** Reads the row errors out of a 422 `validation_error` detail (import without validate-only). */
export function rowErrorsOf(detail: Record<string, unknown> | null): ImportRowError[] {
  const errors = detail?.errors
  if (!Array.isArray(errors)) return []
  return errors.filter((entry): entry is ImportRowError => typeof entry === 'object' && entry !== null && typeof (entry as ImportRowError).row === 'number')
}
