import { useEntity } from '../../app/entity-context'
import { formatMoney, type CurrencyFormat } from '../../services/money'
import type { Company } from '../../types/api'
import type { CounterpartyRef, FxDirection } from '../../types/ap'

/** Shared by Accounts Payable, Procurement, contractors, approvals (and, from P7, Accounts Receivable). */

export const STATUS_LABEL: Record<string, string> = {
  draft: 'Draft',
  pending_approval: 'Awaiting approval',
  approved: 'Approved',
  rejected: 'Rejected',
  cancelled: 'Cancelled',
  closed: 'Closed',
  released: 'Released',
  submitted: 'Submitted',
  partially_approved: 'Partly approved',
  active: 'Active',
  inactive: 'Inactive',
  ended: 'Ended',
  posted: 'Posted',
}

export const PAYMENT_STATUS_LABEL: Record<string, string> = {
  unpaid: 'Unpaid',
  in_batch: 'In a payment batch',
  paid: 'Paid',
  credited: 'Credited',
}

export const MATCH_STATUS_LABEL: Record<string, string> = {
  matched: 'Matched',
  variance: 'Variance',
  not_required: 'No purchase order',
}

export const SUPPLIER_TYPE_LABEL: Record<string, string> = {
  materials: 'Materials',
  subcontractor: 'Subcontractor',
  plant: 'Plant',
  services: 'Services',
  utilities: 'Utilities',
  other: 'Other',
}

export const ENGAGEMENT_LABEL: Record<string, string> = {
  limited_company: 'Limited company',
  umbrella: 'Umbrella',
  sole_trader: 'Sole trader',
}

export const UNIT_LABEL: Record<string, string> = {
  tonne: 'tonne',
  m3: 'm3',
  each: 'each',
  hour: 'hour',
  day: 'day',
  lot: 'lot',
}

/** In-app link that keeps the entity: `/ap/invoices?entity=MCUK&status=approved`. */
export function entityLink(entity: string, path: string, params: Record<string, string | undefined> = {}): string {
  const search = new URLSearchParams({ entity })
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, value)
  }
  return `${path}?${search.toString()}`
}

export function useDocLink(): (path: string, params?: Record<string, string | undefined>) => string {
  const { selection } = useEntity()
  return (path, params) => entityLink(selection, path, params)
}

/** Pages inside the AP / Procurement layouts only render when one entity is selected. */
export function useCompany(): Company {
  const { company } = useEntity()
  if (!company) throw new Error('useCompany used without a selected entity')
  return company
}

/**
 * Currency of an amount from the response's own `currency_code`. A functional currency of a loaded entity carries its
 * symbol; any other code is shown as the code ("EUR 12,500.00") so a foreign amount is never mistaken for pounds.
 */
export function useCurrencyFor(): (code: string) => CurrencyFormat {
  const { companies } = useEntity()
  return (code) => {
    const match = companies.find((company) => company.functional_currency.code === code)
    return match ? match.functional_currency : { code, symbol: `${code} `, minor_units: 2 }
  }
}

/** Page size for every document list. */
export const PAGE_SIZE = 25

/** Sums minor units by currency, so amounts in different currencies are never added together. */
export function totalsByCurrency<T>(rows: readonly T[], read: (row: T) => { currency: string; minor: number }): { currency: string; minor: number }[] {
  const sums = new Map<string, number>()
  for (const row of rows) {
    const { currency, minor } = read(row)
    sums.set(currency, (sums.get(currency) ?? 0) + minor)
  }
  return Array.from(sums, ([currency, minor]) => ({ currency, minor })).sort((a, b) => a.currency.localeCompare(b.currency))
}

/**
 * Realised FX in words, never by colour or sign alone. `direction` comes from the server; the amount is its
 * magnitude: "Gain of £625.00", "Loss of £625.00", "No exchange difference".
 */
export function fxWords(minor: number, direction: FxDirection, currency: CurrencyFormat): string {
  if (direction === 'none' || minor === 0) return 'No exchange difference'
  const magnitude = formatMoney(Math.abs(minor), currency)
  return direction === 'gain' ? `Gain of ${magnitude}` : `Loss of ${magnitude}`
}

/** Realised FX from a signed amount (positive = gain, CONVENTIONS section 5) when the server gave no direction. */
export function fxDirectionOf(minor: number): FxDirection {
  return minor > 0 ? 'gain' : minor < 0 ? 'loss' : 'none'
}

/** Hours text for display, always 2 dp ("140.00"). Null (not yet decided) shows a dash. */
export function hoursText(value: string | null): string {
  return value === null ? '-' : value
}

/** Where a journal's source document lives in the app (path and query), or null when it has no page yet. */
export function sourceDocumentLink(type: string, id: number, number: string): { path: string; params?: Record<string, string> } | null {
  switch (type) {
    case 'supplier_invoice':
      return { path: `/ap/invoices/${id}` }
    case 'supplier_credit_note':
      return { path: `/ap/credit-notes/${id}` }
    case 'supplier_payment':
      // The API names the payment, not its batch; the batch list finds the batch by payment number.
      return { path: '/ap/payment-batches', params: { search: number } }
    case 'customer_invoice':
      return { path: `/ar/invoices/${id}` }
    case 'customer_receipt':
      return { path: `/ar/receipts/${id}` }
    // Day 7: the payroll run, the expense claim or the reimbursement batch a workforce journal was posted from.
    case 'payroll_run':
      return { path: `/payroll/runs/${id}` }
    case 'expense_claim':
      return { path: `/expenses/claims/${id}` }
    case 'expense_reimbursement':
      return { path: `/expenses/reimbursements/${id}` }
    default:
      return null
  }
}

/** The status line shown after an action on a detail page; `focus` moves keyboard focus to it once. */
export type DetailResult = { tone: 'ok' | 'error'; message: string; focus?: boolean } | null

export interface DetailContext {
  result: DetailResult
  /** An action finished: show `message`, announce it, then reload the document (or open `navigateTo`). */
  done: (message: string, navigateTo?: string) => void
  /** Reload the document from the server. */
  reload: () => void
}

/** One field asked for in an action's confirmation dialog (a reject reason, a self-bill date). */
export interface ActionField {
  key: string
  label: string
  type: 'textarea' | 'date' | 'text'
  required: boolean
  initial?: string
  /** Length limits for text; the dialog refuses before sending. */
  min?: number
  max?: number
  hint?: string
}

export interface ActionOutcome {
  message: string
  /** In-app path (with entity) to open after the action, instead of reloading the current page. */
  navigateTo?: string
}

/** What an action does and how it is confirmed. The button only exists when the server lists the action in `allowed_actions`. */
export interface ActionSpec {
  label: string
  title: string
  description: string
  confirmLabel: string
  variant?: 'primary' | 'secondary'
  fields?: ActionField[]
  run: (values: Record<string, string>) => Promise<ActionOutcome>
}

/** The page of a counterparty: suppliers and contractors both live under Accounts Payable. */
export function counterpartyPath(party: CounterpartyRef): string {
  return party.type === 'contractor' ? `/ap/contractors/${party.id}` : `/ap/suppliers/${party.id}`
}
