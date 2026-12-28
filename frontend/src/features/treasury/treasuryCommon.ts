import { useState } from 'react'
import { isIsoDate } from '../../services/dates'
import { formatMoney } from '../../services/money'
import { useCurrencyFor } from '../documents/documentCommon'
import type {
  ContractFigureKey,
  FxItemKind,
  FxTransactionStatus,
  IntercompanyStatus,
  RateSource,
  RateType,
  RevaluationStatus,
  SettlementKind,
} from '../../types/treasury'

export const SYNTHETIC_RATES_NOTE =
  'Every rate in Nsimbe One is synthetic: from the frozen test bar, generated for the demonstration, or entered by a person. No live market data is used, and no hedge accounting is built.'

export const EXACT_DATE_NOTE =
  'A rate is looked up for the exact date only. If there is no rate for a pair on a date, the work stops and says which one is missing: no inverse rate and no cross rate is ever derived.'

export const RATE_SOURCE_LABEL: Record<RateSource, string> = {
  synthetic_bar: 'Synthetic (bar)',
  synthetic_demo: 'Synthetic (demo)',
  manual: 'Entered',
}

export const RATE_TYPE_LABEL: Record<RateType, string> = { daily: 'Daily', closing: 'Closing' }

export const REVALUATION_STATUS_LABEL: Record<RevaluationStatus, string> = { proposed: 'Proposed', posted: 'Posted', rejected: 'Rejected' }
export const FX_TRANSACTION_STATUS_LABEL: Record<FxTransactionStatus, string> = { pending_approval: 'Awaiting approval', posted: 'Posted', rejected: 'Rejected' }
export const INTERCOMPANY_STATUS_LABEL: Record<IntercompanyStatus, string> = { pending_approval: 'Awaiting approval', posted: 'Posted', rejected: 'Rejected' }

export const ITEM_KIND_LABEL: Record<FxItemKind, string> = {
  bank: 'Bank',
  debtor: 'Debtor',
  creditor: 'Creditor',
  intercompany: 'Intercompany',
  other: 'Other',
}

export const SETTLEMENT_LABEL: Record<SettlementKind, string> = {
  ap_payment: 'Supplier payment',
  ar_receipt: 'Customer receipt',
  fx_transaction: 'FX transaction',
}

export const PAGE_SIZE = 25

export const TODAY = (): string => new Date().toISOString().slice(0, 10)

/** First day of the month of `iso` ("2026-10-14" -> "2026-10-01"). */
export const monthStart = (iso: string): string => `${iso.slice(0, 7)}-01`

export interface ContractFigureSpec {
  key: ContractFigureKey
  label: string
  /** Which currency the amount is in: the contract's, or the entity's functional currency. */
  currency: 'contract' | 'functional'
  /** A signed figure is shown with the word gain or loss. */
  gainLoss?: boolean
  /** Shown next to the figure. */
  note?: string
}

/** The 17 figures of the contract FX summary, in the order a reader follows the story. The test id of each is `figure-{key}`. */
export const CONTRACT_FIGURES: ContractFigureSpec[] = [
  { key: 'contract_value_eur_minor', label: 'Contract value', currency: 'contract' },
  { key: 'contract_gbp_at_signing_reference_minor', label: 'Contract value at the signing rate', currency: 'functional', note: 'Reference only: nothing is posted for it' },
  { key: 'm1_invoiced_eur_minor', label: 'Milestone 1 invoiced', currency: 'contract' },
  { key: 'm1_invoiced_gbp_minor', label: 'Milestone 1 invoiced, in the functional currency', currency: 'functional', note: 'At the invoice date rate' },
  { key: 'receipt_eur_minor', label: 'Received from the customer', currency: 'contract' },
  { key: 'receipt_gbp_at_0_8710_minor', label: 'Receipt in the functional currency', currency: 'functional', note: 'At the receipt date rate' },
  { key: 'debtor_cleared_at_carrying_rate_minor', label: 'Debtor cleared at the carrying rate', currency: 'functional' },
  { key: 'realised_fx_minor', label: 'Realised FX on the receipt', currency: 'functional', gainLoss: true, note: 'Posted to 7100 with the receipt' },
  { key: 'open_debtor_at_31_oct_eur_minor', label: 'Open debtor at the as-at date', currency: 'contract' },
  { key: 'open_debtor_carrying_before_revaluation_minor', label: 'Open debtor carrying amount before revaluation', currency: 'functional' },
  { key: 'open_debtor_revalued_at_0_8725_minor', label: 'Open debtor revalued at the closing rate', currency: 'functional' },
  { key: 'unrealised_fx_on_debtor_minor', label: 'Unrealised FX on the open debtor', currency: 'functional', gainLoss: true, note: 'Posted when the period revaluation is approved' },
  { key: 'unbilled_contract_value_eur_minor', label: 'Unbilled contract value', currency: 'contract' },
  { key: 'unbilled_exposure_at_signing_rate_minor', label: 'Unbilled value at the signing rate', currency: 'functional' },
  { key: 'unbilled_exposure_at_closing_rate_minor', label: 'Unbilled value at the closing rate', currency: 'functional' },
  {
    key: 'fx_movement_on_unbilled_exposure_since_signing_not_posted_minor',
    label: 'Movement on the unbilled exposure since signing',
    currency: 'functional',
    gainLoss: true,
    note: 'Not posted: no journal line carries it',
  },
  { key: 'recognised_fx_from_contract_in_october_minor', label: 'FX recognised from this contract in the period', currency: 'functional', gainLoss: true, note: 'Realised plus unrealised on the debtor' },
]

export interface DateField {
  /** What the box holds. */
  text: string
  /** The last valid date typed: loads use this, so a half-typed date never fires a request. */
  valid: string
  invalid: boolean
  onChange: (text: string) => void
}

export function useDateField(initial: string): DateField {
  const [text, setText] = useState(initial)
  const [valid, setValid] = useState(initial)
  return {
    text,
    valid,
    invalid: !isIsoDate(text),
    onChange: (next) => {
      setText(next)
      if (isIsoDate(next)) setValid(next)
    },
  }
}

/** Money as text in the currency of its own `code` ("EUR 1,000.00", "£1,000.00"), for sentences and dialogs. */
export function useMoneyText(): (minor: number, code: string) => string {
  const currencyFor = useCurrencyFor()
  return (minor, code) => formatMoney(minor, currencyFor(code))
}

/** A signed Dr + amount in words: "a gain of £1.00", "a loss of £1.00" or "no gain or loss". */
export function gainLossPhrase(minor: number, text: (minor: number) => string): string {
  if (minor === 0) return 'no gain or loss'
  return minor > 0 ? `a gain of ${text(minor)}` : `a loss of ${text(-minor)}`
}
