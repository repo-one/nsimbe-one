import { useCallback } from 'react'
import { useSearchParams } from 'react-router'
import { useEntity } from '../../app/entity-context'
import { isIsoDate } from '../../services/dates'
import type { CurrencyFormat } from '../../services/money'
import type { Company } from '../../types/api'
import type { PackAction, PackStatus, Statement, StatementKind, VarianceStatus } from '../../types/reporting'
import { useCurrencyFor } from '../documents/documentCommon'
import { useDateField, type DateField } from '../treasury/treasuryCommon'

/** Permission codes of Day 8 reporting (judged per entity). */
export const P_READ = 'reports.read'
export const P_PROJECTS = 'reports.projects.read'
export const P_EXPORT = 'reports.export'
export const P_PREPARE = 'management_accounts.prepare'
export const P_ISSUE = 'management_accounts.issue'
export const P_BUDGETS = 'budgets.read'

/** `needs` is the permission that opens the section; the nav shows only the sections the user may open. */
export const REPORT_SECTIONS = [
  { path: '/reports/trial-balance', label: 'Trial balance', needs: P_READ },
  { path: '/reports/profit-and-loss', label: 'Profit and loss', needs: P_READ },
  { path: '/reports/balance-sheet', label: 'Balance sheet', needs: P_READ },
  { path: '/reports/cash-flow', label: 'Cash flow', needs: P_READ },
  { path: '/reports/projects', label: 'Project profitability', needs: P_PROJECTS },
  { path: '/reports/management-accounts', label: 'Management accounts', needs: P_READ },
] as const

/** What Day 8 reporting does not build: stated where it matters. The statements' own honesty strings come from the API. */
export const PRINT_STATEMENT =
  'Print or save as PDF uses your browser. There is no server-side PDF: the printed page is the pack as shown on screen.'

// ---- Money --------------------------------------------------------------------------------------------------------------------

function groupThousands(digits: string): string {
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

/** Plain digits of a non-negative amount: 12345678 -> "123,456.78". Arithmetic on the digits only, never floating point. */
function plainOf(absolute: bigint, minorUnits: number): string {
  const digits = absolute.toString().padStart(minorUnits + 1, '0')
  const whole = digits.slice(0, digits.length - minorUnits)
  const fraction = minorUnits > 0 ? `.${digits.slice(digits.length - minorUnits)}` : ''
  return `${groupThousands(whole)}${fraction}`
}

/** A statement amount: negatives are in brackets, "(£1,234.50)", never a bare minus or a colour. */
export function formatBracket(minor: number | bigint, currency: CurrencyFormat): string {
  const value = BigInt(minor)
  const negative = value < 0n
  const text = `${currency.symbol}${plainOf(negative ? -value : value, currency.minor_units)}`
  return negative ? `(${text})` : text
}

/** The 2-dp text of a signed amount, brackets for negatives and no symbol ("(1,234.50)"): for CSV-like cells and sentences. */
export function formatBracketPlain(minor: number | bigint, minorUnits = 2): string {
  const value = BigInt(minor)
  const negative = value < 0n
  const text = plainOf(negative ? -value : value, minorUnits)
  return negative ? `(${text})` : text
}

/** A net-debit figure as an amount with Dr or Cr in words. */
export function formatDrCr(netDebit: number | bigint, currency: CurrencyFormat): string {
  const value = BigInt(netDebit)
  const text = `${currency.symbol}${plainOf(value < 0n ? -value : value, currency.minor_units)}`
  return value === 0n ? text : `${text} ${value < 0n ? 'Cr' : 'Dr'}`
}

/** Sum of integer minor units, exact. */
export function sumMinor(values: readonly number[]): bigint {
  return values.reduce<bigint>((total, value) => total + BigInt(value), 0n)
}

/** The entity's amount for a response's own currency code: negatives in brackets. */
export function useMoney(): (minor: number | bigint, code: string) => string {
  const currencyFor = useCurrencyFor()
  return (minor, code) => formatBracket(minor, currencyFor(code))
}

/** One shared sentence under every empty report: a period with no posted journals. */
export const EMPTY_TITLE = 'No posted journals in this period'

// ---- Wording ---------------------------------------------------------------------------------------------------------------

export const STATEMENT_TITLE: Record<StatementKind, string> = { pl: 'Profit and loss', bs: 'Balance sheet', cf: 'Cash flow' }

/** The integrity checks in words; a code the UI does not know is shown humanised, never dropped. */
const CHECK_LABEL: Record<string, string> = {
  ledger_balanced: 'Ledger balanced',
  unmapped_accounts: 'No unmapped accounts',
  cash_reconciled: 'Cash reconciled',
  profit_agrees: 'Profit agrees across statements',
  budget_lines_reconcile: 'Budget lines reconcile',
  no_unmapped_accounts: 'No unmapped accounts',
  balance_sheet_balances: 'Balance sheet balances',
  trial_balance_matches_ledger: 'Trial balance matches the ledger',
  period_balanced: 'Period balanced',
  budget_variance_agrees_pl: 'Budget variance agrees to the profit and loss',
  closing_equals_day2_trial_balance: 'Closing column equals the trial balance',
}

export function checkLabel(code: string): string {
  const known = CHECK_LABEL[code]
  if (known) return known
  const spaced = code.replaceAll('_', ' ')
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

export const VARIANCE_WORD: Record<VarianceStatus, string> = { favourable: 'Favourable', adverse: 'Adverse', on_budget: 'On budget' }

export const PACK_STATUS_LABEL: Record<PackStatus, string> = { draft: 'Draft', in_review: 'In review', issued: 'Issued', returned: 'Returned' }

/** The pack workflow buttons in the order a reader expects; a button shows only when the server lists the action. */
export const PACK_ACTION_ORDER: readonly PackAction[] = ['submit', 'issue', 'return']

export const PACK_SECTION_NOTE = 'Commentary is saved with the pack and frozen once it is issued.'

const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'] as const

/** "2026-10" -> "October 2026". */
export function monthLabel(period: string): string {
  const [year, month] = period.split('-')
  const name = MONTH_NAMES[Number(month) - 1]
  return year && name ? `${name} ${year}` : period
}

export const COMPARATIVE_LABEL: Record<string, string> = { ytd: 'Year to date', prior_month_end: 'Prior month end' }

/** The year a financial year starts in (FY2026/27 = 2026) for a date, given the entity's start month. */
export function fiscalYearOf(isoDate: string, startMonth: number): number {
  const [year, month] = isoDate.split('-').map(Number) as [number, number]
  return month >= startMonth ? year : year - 1
}

export function allZero(statement: Statement): boolean {
  return statement.lines.every((line) => line.amount_minor === 0 && Object.values(line.comparatives).every((value) => value === 0)) && statement.integrity.unmapped_accounts.length === 0
}

// ---- URL-held pickers --------------------------------------------------------------------------------------------------------

/** A date box held in the URL (`?date_to=`), so a view can be shared and the back button works. Falls back to `fallback`. */
export function useUrlDate(name: string, fallback: string): DateField {
  const [params, setParams] = useSearchParams()
  const fromUrl = params.get(name)
  const field = useDateField(fromUrl !== null && isIsoDate(fromUrl) ? fromUrl : fallback)
  return {
    ...field,
    onChange: (text) => {
      field.onChange(text)
      if (isIsoDate(text)) {
        setParams(
          (previous) => {
            const next = new URLSearchParams(previous)
            next.set(name, text)
            return next
          },
          { replace: true },
        )
      }
    },
  }
}

/** A tick box held in the URL (`?show_zero=1`). */
export function useUrlFlag(name: string): [boolean, (on: boolean) => void] {
  const [params, setParams] = useSearchParams()
  const on = params.get(name) === '1'
  const set = useCallback(
    (next: boolean) =>
      setParams(
        (previous) => {
          const copy = new URLSearchParams(previous)
          if (next) copy.set(name, '1')
          else copy.delete(name)
          return copy
        },
        { replace: true },
      ),
    [name, setParams],
  )
  return [on, set]
}

/** A text choice held in the URL (`?budget_id=3`); null when it is not set. */
export function useUrlChoice(name: string): [string | null, (value: string | null) => void] {
  const [params, setParams] = useSearchParams()
  const value = params.get(name)
  const set = useCallback(
    (next: string | null) =>
      setParams(
        (previous) => {
          const copy = new URLSearchParams(previous)
          if (next === null || next === '') copy.delete(name)
          else copy.set(name, next)
          return copy
        },
        { replace: true },
      ),
    [name, setParams],
  )
  return [value === '' ? null : value, set]
}

/** The period the entity is in: the default range of a statement. Without a current period, the month of today. */
export function defaultRange(company: Company, today: string): { from: string; to: string } {
  const period = company.current_period
  if (period) return { from: period.start_date, to: period.end_date }
  return { from: `${today.slice(0, 7)}-01`, to: today }
}

export function useDefaultRange(): { from: string; to: string } {
  const { company } = useEntity()
  const today = new Date().toISOString().slice(0, 10)
  if (!company) return { from: `${today.slice(0, 7)}-01`, to: today }
  return defaultRange(company, today)
}

/** Where a source document type needs the reader to hold a permission before a link to it is offered. */
export const SOURCE_PERMISSION: Record<string, readonly string[]> = {
  supplier_invoice: ['ap.read'],
  supplier_credit_note: ['ap.read'],
  supplier_payment: ['ap.read'],
  customer_invoice: ['ar.read'],
  customer_receipt: ['ar.read'],
  payroll_run: ['payroll.read'],
  expense_claim: ['expenses.read', 'expenses.claim'],
  expense_reimbursement: ['expenses.read'],
}

export const SOURCE_TYPE_LABEL: Record<string, string> = {
  supplier_invoice: 'Supplier invoice',
  supplier_credit_note: 'Supplier credit note',
  supplier_payment: 'Supplier payment',
  customer_invoice: 'Customer invoice',
  customer_receipt: 'Customer receipt',
  payroll_run: 'Payroll run',
  expense_claim: 'Expense claim',
  expense_reimbursement: 'Expense reimbursement',
}
