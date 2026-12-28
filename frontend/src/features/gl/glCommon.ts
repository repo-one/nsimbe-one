import { useEntity } from '../../app/entity-context'
import { formatMoney, type CurrencyFormat } from '../../services/money'
import type { Company } from '../../types/api'
import type { JournalStatus } from '../../types/gl'

export const STATUS_LABEL: Record<JournalStatus, string> = {
  draft: 'Draft',
  pending_approval: 'Awaiting approval',
  approved: 'Approved',
  posted: 'Posted',
  rejected: 'Rejected',
}

export const SOURCE_LABEL: Record<string, string> = {
  manual: 'Manual journal',
  ap_invoice: 'Supplier invoice',
  ap_credit_note: 'Supplier credit note',
  ap_payment: 'Supplier payment',
  ar_invoice: 'Customer invoice',
  ar_receipt: 'Customer receipt',
  opening_balance: 'Opening balance',
  bank_charges: 'Bank charges',
  bank_suspense: 'Bank suspense',
  suspense_clearance: 'Suspense clearance',
  fx_revaluation: 'FX revaluation',
  fx_conversion: 'FX transaction',
  intercompany: 'Intercompany',
  payroll: 'Payroll',
  expense_claim: 'Expense claim',
  expense_reimbursement: 'Expense reimbursement',
}

export const TYPE_LABEL: Record<string, string> = {
  standard: 'Standard',
  accrual: 'Accrual',
  prepayment: 'Prepayment',
  reclassification: 'Reclassification',
  correction: 'Correction',
  reversal: 'Reversal',
}

export const ACCOUNT_TYPE_LABEL: Record<string, string> = {
  asset: 'Asset',
  liability: 'Liability',
  equity: 'Equity',
  income: 'Income',
  cost_of_sales: 'Cost of sales',
  expense: 'Expense',
  finance: 'Finance',
}

/** The GL works in one entity at a time; pages inside GlLayout only render when one is selected. */
export function useGlCompany(): Company {
  const { company } = useEntity()
  if (!company) throw new Error('useGlCompany used without a selected entity')
  return company
}

/** In-app GL link that keeps the entity: `/gl/ledger?entity=MCUK&account=5100`. */
export function glLink(entity: string, path: string, params: Record<string, string | undefined> = {}): string {
  const search = new URLSearchParams({ entity })
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, value)
  }
  return `${path}?${search.toString()}`
}

export function useGlLink(): (path: string, params?: Record<string, string | undefined>) => string {
  const { selection } = useEntity()
  return (path, params) => glLink(selection, path, params)
}

/** Signed balance (Dr positive) as "£1,000.00 Dr" / "£1,000.00 Cr"; zero has no side. */
export function formatBalance(minor: number, currency: CurrencyFormat): string {
  if (minor === 0) return formatMoney(0, currency)
  return `${formatMoney(Math.abs(minor), currency)} ${minor > 0 ? 'Dr' : 'Cr'}`
}

/**
 * Currency of an amount, from the response's own `currency_code` (never assumed from the selected entity).
 * Symbols and minor units come from the currency of a loaded entity; an unknown code falls back to the code
 * as prefix with 2 decimals.
 */
export function useCurrencyFor(): (code: string) => CurrencyFormat {
  const { companies } = useEntity()
  return (code) => {
    const match = companies.find((company) => company.functional_currency.code === code)
    return match ? match.functional_currency : { code, symbol: `${code} `, minor_units: 2 }
  }
}
