import { convertMinor, rateScaled } from '../../services/fxMath'
import { formatMinorPlain, parseMoney } from '../../services/money'
import type { TreasuryJournalLine } from '../../types/treasury'

/** Everything here is integer arithmetic on minor units or plain text: no floating point. */

export type Parsed<T> = { ok: true; value: T } | { ok: false; error: string }

/** "0.865", "1.1" -> "0.8650", "1.1000": a positive rate with at most 4 decimal places, as the 4 dp text the API stores. */
export function parseRate(text: string): Parsed<string> {
  const raw = text.trim()
  if (raw === '') return { ok: false, error: 'Enter a rate.' }
  if (!/^[0-9]+(\.[0-9]+)?$/.test(raw)) return { ok: false, error: 'Enter digits only, for example 0.8650.' }
  if ((raw.split('.')[0] ?? '').length > 8) return { ok: false, error: 'Use at most 8 digits before the decimal point.' }
  if ((raw.split('.')[1] ?? '').length > 4) return { ok: false, error: 'Use at most 4 decimal places.' }
  if (rateScaled(raw) === null) return { ok: false, error: 'The rate must be greater than zero.' }
  const [whole = '0', fraction = ''] = raw.split('.')
  return { ok: true, value: `${whole.replace(/^0+(?=\d)/, '')}.${fraction.padEnd(4, '0')}` }
}

/** "40", "33.5", "12.25" -> hundredths of a percent (4000, 3350, 1225). 0 < share <= 100, at most 2 decimal places. */
export function parseShare(text: string): Parsed<number> {
  const raw = text.trim()
  if (raw === '') return { ok: false, error: 'Enter a share.' }
  if (!/^[0-9]+(\.[0-9]+)?$/.test(raw)) return { ok: false, error: 'Enter digits only, for example 40.00.' }
  const [whole = '0', fraction = ''] = raw.split('.')
  if (fraction.length > 2) return { ok: false, error: 'Use at most 2 decimal places.' }
  const centi = Number(whole) * 100 + Number(fraction.padEnd(2, '0'))
  if (centi <= 0) return { ok: false, error: 'The share must be greater than zero.' }
  if (centi > 10000) return { ok: false, error: 'A share cannot be more than 100.00.' }
  return { ok: true, value: centi }
}

/** hundredths of a percent -> "40.00". */
export const shareText = (centi: number): string => `${Math.floor(centi / 100)}.${String(centi % 100).padStart(2, '0')}`

/** A positive amount typed as text, at the currency's precision, as minor units. */
export function parsePositiveAmount(text: string, minorUnits: number): Parsed<number> {
  const result = parseMoney(text, minorUnits)
  if (!result.ok) return { ok: false, error: result.error }
  if (result.minor <= 0) return { ok: false, error: 'The amount must be greater than zero.' }
  return { ok: true, value: result.minor }
}

export interface MilestoneDraft {
  code: string
  description: string
  share: string
  amount: string
}

export interface MilestoneTotals {
  /** Sum of the amounts that parse, minor units. */
  amountMinor: number
  /** Sum of the shares that parse, hundredths of a percent. */
  shareCenti: number
  /** Every row has a valid amount and share. */
  allParsed: boolean
}

export function milestoneTotals(rows: readonly MilestoneDraft[], minorUnits: number): MilestoneTotals {
  let amountMinor = 0
  let shareCenti = 0
  let allParsed = true
  for (const row of rows) {
    const amount = parsePositiveAmount(row.amount, minorUnits)
    const share = parseShare(row.share)
    if (amount.ok) amountMinor += amount.value
    else allParsed = false
    if (share.ok) shareCenti += share.value
    else allParsed = false
  }
  return { amountMinor, shareCenti, allParsed }
}

// ---- Journal lines -------------------------------------------------------------------------------------------------

/** A revaluation line of a foreign item: transaction amount 0 against a functional amount. */
export const isRevaluationLine = (line: Pick<TreasuryJournalLine, 'transaction_amount_minor' | 'functional_amount_minor'>): boolean =>
  line.transaction_amount_minor === 0 && line.functional_amount_minor > 0

/** "0.00 EUR (revaluation)" for a transaction amount of 0 on a revaluation line. */
export const revaluationZeroText = (code: string, minorUnits: number): string => `${formatMinorPlain(0, minorUnits)} ${code} (revaluation)`

// ---- FX transaction preview (display only: the server decides) -----------------------------------------------------

export interface PreviewLine {
  account: string
  side: 'Dr' | 'Cr'
  currency: string
  transactionMinor: number
  rate: string
  functionalMinor: number
}

export interface FxTransactionPreview {
  lines: PreviewLine[]
  /** Signed, functional, gain +: what the buy leg is worth minus what the sell leg is worth. Zero for a same-currency transfer. */
  realisedMinor: number
  debitMinor: number
  creditMinor: number
}

/**
 * Dr buy bank at the buy leg's value, Cr sell bank at the sell leg's value, the difference to 7100.
 * Each leg is HALF_UP(amount x GL-date rate); a same-currency transfer has no 7100 line.
 */
export function previewFxTransaction(input: {
  sellAccount: string
  sellCurrency: string
  sellMinor: number
  sellRate: string
  buyAccount: string
  buyCurrency: string
  buyMinor: number
  buyRate: string
  functional: string
}): FxTransactionPreview | null {
  const sellFunctional = convertMinor(input.sellMinor, input.sellRate)
  const buyFunctional = convertMinor(input.buyMinor, input.buyRate)
  if (sellFunctional === null || buyFunctional === null) return null
  const lines: PreviewLine[] = [
    { account: input.buyAccount, side: 'Dr', currency: input.buyCurrency, transactionMinor: input.buyMinor, rate: input.buyRate, functionalMinor: buyFunctional },
    { account: input.sellAccount, side: 'Cr', currency: input.sellCurrency, transactionMinor: input.sellMinor, rate: input.sellRate, functionalMinor: sellFunctional },
  ]
  const sameCurrency = input.sellCurrency === input.buyCurrency
  const realisedMinor = sameCurrency ? 0 : buyFunctional - sellFunctional
  if (realisedMinor > 0) lines.push({ account: '7100 Realised FX', side: 'Cr', currency: input.functional, transactionMinor: realisedMinor, rate: '1.0000', functionalMinor: realisedMinor })
  if (realisedMinor < 0) lines.push({ account: '7100 Realised FX', side: 'Dr', currency: input.functional, transactionMinor: -realisedMinor, rate: '1.0000', functionalMinor: -realisedMinor })
  const total = (side: 'Dr' | 'Cr') => lines.filter((line) => line.side === side).reduce((sum, line) => sum + line.functionalMinor, 0)
  return { lines, realisedMinor, debitMinor: total('Dr'), creditMinor: total('Cr') }
}
