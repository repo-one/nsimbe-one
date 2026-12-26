import { formatMoney, parseMoney, type CurrencyFormat } from '../../services/money'
import type {
  AdjustmentKind,
  AdjustmentLine,
  BalanceCheck,
  ExceptionType,
  GlAccountRef,
  ReconException,
  ReconLedgerLine,
  ReconMatch,
  ReconStatementRow,
  Reconciliation,
  ReconciliationRules,
} from '../../types/bank'

/** Everything here is integer arithmetic on minor units or plain text: no floating point. */

export type SignedMoney = { ok: true; minor: number; text: string } | { ok: false; error: string }

/** "1,250,000.00", "-4,000.50", "100" -> minor units and the plain decimal text the API wants ("1250000.00"). May be negative. */
export function parseSignedMoney(input: string, minorUnits: number): SignedMoney {
  const raw = input.trim()
  const negative = raw.startsWith('-')
  const parsed = parseMoney(negative ? raw.slice(1) : raw, minorUnits)
  if (!parsed.ok) return { ok: false, error: parsed.error.replace('Amounts cannot be negative. Use the other column for the opposite side.', 'Enter digits only, for example 1,250,000.00.') }
  const minor = negative && parsed.minor !== 0 ? -parsed.minor : parsed.minor
  const digits = String(Math.abs(minor)).padStart(minorUnits + 1, '0')
  const whole = digits.slice(0, digits.length - minorUnits)
  const text = `${minor < 0 ? '-' : ''}${whole}${minorUnits > 0 ? `.${digits.slice(digits.length - minorUnits)}` : ''}`
  return { ok: true, minor, text }
}

/** The sentence under the import preview, e.g. "Opening £1,250,000.00 + 10 rows = £1,611,397.13, agrees to the stated closing balance". */
export function balanceCheckSentence(check: BalanceCheck, currency: CurrencyFormat): string {
  const rows = `${check.rows_counted} ${check.rows_counted === 1 ? 'row' : 'rows'}`
  const head = `Opening ${formatMoney(check.opening_balance_minor, currency)} + ${rows} = ${formatMoney(check.computed_closing_minor, currency)}`
  if (check.agrees) return `${head}, agrees to the stated closing balance`
  return `${head}, does NOT agree to the stated closing balance of ${formatMoney(check.closing_balance_minor, currency)} (difference ${formatMoney(check.difference_minor, currency)})`
}

// ---- Status chips (text, never colour alone) ---------------------------------------------------------------------

export type ChipTone = 'ok' | 'proposed' | 'attention' | 'closed'
export interface ChipSpec {
  label: string
  tone: ChipTone
}

const MATCH_CHIP: Record<ReconMatch['rule'], string> = {
  R1: 'Matched R1',
  manual: 'Matched (manual)',
  R2_confirmed: 'Matched (R2 confirmed)',
  adjustment: 'Matched (adjustment)',
}

const activeMatchOf = (matches: readonly ReconMatch[], pick: (match: ReconMatch) => number[], id: number) =>
  matches.find((match) => match.status === 'active' && pick(match).includes(id))

export function rowChip(row: ReconStatementRow, matches: readonly ReconMatch[], exceptions: readonly ReconException[]): ChipSpec {
  if (row.status === 'duplicate') return { label: 'Duplicate – excluded', tone: 'closed' }
  const match = activeMatchOf(matches, (candidate) => candidate.bank_transaction_ids, row.id)
  if (match) return { label: MATCH_CHIP[match.rule], tone: 'ok' }
  const open = exceptions.find((exception) => exception.bank_transaction_id === row.id && exception.status === 'open')
  switch (open?.exception_type) {
    case 'reference_mismatch':
      return { label: 'Proposed (R2)', tone: 'proposed' }
    case 'bank_fee':
      return { label: 'Bank fee', tone: 'attention' }
    case 'unmatched_bank':
      return { label: 'Unidentified', tone: 'attention' }
    default:
      return { label: 'Not matched yet', tone: 'attention' }
  }
}

export function lineChip(line: ReconLedgerLine, matches: readonly ReconMatch[], exceptions: readonly ReconException[]): ChipSpec {
  const match = activeMatchOf(matches, (candidate) => candidate.ledger_entry_ids, line.ledger_entry_id)
  if (match) return { label: MATCH_CHIP[match.rule], tone: 'ok' }
  const found = exceptions.find((exception) => exception.ledger_entry_id === line.ledger_entry_id && (exception.status === 'open' || exception.status === 'timing'))
  switch (found?.exception_type) {
    case 'reference_mismatch':
      return { label: 'Proposed (R2)', tone: 'proposed' }
    case 'unpresented_payment':
      return { label: 'Unpresented', tone: 'proposed' }
    case 'deposit_in_transit':
      return { label: 'In transit', tone: 'proposed' }
    case 'currency_mismatch':
      return { label: 'Currency mismatch', tone: 'attention' }
    default:
      return { label: 'Not matched yet', tone: 'attention' }
  }
}

/** A row or line can be picked for a manual match only while nothing holds it. */
export const rowIsFree = (row: ReconStatementRow, matches: readonly ReconMatch[]) =>
  row.status !== 'duplicate' && !activeMatchOf(matches, (match) => match.bank_transaction_ids, row.id)
export const lineIsFree = (line: ReconLedgerLine, matches: readonly ReconMatch[]) =>
  !activeMatchOf(matches, (match) => match.ledger_entry_ids, line.ledger_entry_id)

// ---- Manual match totals -----------------------------------------------------------------------------------------

export interface SelectionTotals {
  bankMinor: number
  ledgerMinor: number
  /** bank - ledger; the match can only be made when this is 0. */
  differenceMinor: number
}

export function selectionTotals(
  rows: readonly ReconStatementRow[],
  lines: readonly ReconLedgerLine[],
  rowIds: ReadonlySet<number>,
  lineIds: ReadonlySet<number>,
): SelectionTotals {
  const bankMinor = rows.filter((row) => rowIds.has(row.id)).reduce((sum, row) => sum + row.amount_minor, 0)
  const ledgerMinor = lines.filter((line) => lineIds.has(line.ledger_entry_id)).reduce((sum, line) => sum + line.amount_minor, 0)
  return { bankMinor, ledgerMinor, differenceMinor: bankMinor - ledgerMinor }
}

export const REASON_MIN = 5
export const REASON_MAX = 500

export function reasonProblem(reason: string): string | null {
  const text = reason.trim()
  if (text === '') return `Enter a reason of ${REASON_MIN} to ${REASON_MAX} characters.`
  if (text.length < REASON_MIN) return `The reason must be at least ${REASON_MIN} characters.`
  if (text.length > REASON_MAX) return `The reason must be at most ${REASON_MAX} characters.`
  return null
}

// ---- Journal preview for adjustments -----------------------------------------------------------------------------

export const EXCEPTION_FOR_KIND: Record<AdjustmentKind, ExceptionType> = { bank_charges: 'bank_fee', suspense: 'unmatched_bank' }

/** The open exceptions an adjustment of this kind would cover, in statement row order. */
export function adjustmentSources(rec: Pick<Reconciliation, 'rows' | 'exceptions'>, kind: AdjustmentKind): ReconStatementRow[] {
  const wanted = EXCEPTION_FOR_KIND[kind]
  const ids = new Set(rec.exceptions.filter((exception) => exception.exception_type === wanted && exception.status === 'open').map((exception) => exception.bank_transaction_id))
  return rec.rows.filter((row) => ids.has(row.id)).sort((a, b) => a.row_number - b.row_number)
}

/**
 * The journal that "Prepare" would ask the server for, built from the open exceptions so the preparer sees the lines first
 * (the server builds and posts the real journal). Per row the debit line is listed first: money out is Dr fee account (or suspense) /
 * Cr bank; money in is Dr bank / Cr suspense (or fee account).
 */
export function previewAdjustmentLines(
  kind: AdjustmentKind,
  rows: readonly ReconStatementRow[],
  rules: ReconciliationRules,
  bankGl: GlAccountRef,
): AdjustmentLine[] {
  const other = kind === 'bank_charges' ? rules.fee_account : rules.suspense_account
  const lines: AdjustmentLine[] = []
  for (const row of rows) {
    const amount = Math.abs(row.amount_minor)
    const moneyOut = row.amount_minor < 0
    // Money out debits the other account (fee expense, or suspense for an unidentified payment) and credits the bank;
    // money in does the opposite (Dr bank / Cr suspense for an unidentified receipt).
    const otherIsDebit = moneyOut
    const debit = otherIsDebit ? other : bankGl
    const credit = otherIsDebit ? bankGl : other
    lines.push({ line_number: lines.length + 1, account: debit, side: 'Dr', amount_minor: amount, bank_ref: row.bank_txn_id })
    lines.push({ line_number: lines.length + 1, account: credit, side: 'Cr', amount_minor: amount, bank_ref: row.bank_txn_id })
  }
  return lines
}

// ---- Sign-off readiness (information only; the server decides) -------------------------------------------------

const BLOCKING: ExceptionType[] = ['reference_mismatch', 'bank_fee', 'unmatched_bank', 'currency_mismatch']

/** What still stands in the way of sign-off, in words. Empty when nothing does. */
export function signoffBlockers(rec: Pick<Reconciliation, 'exceptions' | 'adjustments' | 'figures'>, differenceText: string): string[] {
  const blockers: string[] = []
  for (const type of BLOCKING) {
    const open = rec.exceptions.filter((exception) => exception.exception_type === type && exception.status === 'open').length
    if (open > 0) blockers.push(`${open} open ${type.replaceAll('_', ' ')} ${open === 1 ? 'exception' : 'exceptions'}`)
  }
  const pending = rec.adjustments.filter((adjustment) => adjustment.status === 'pending_approval').length
  if (pending > 0) blockers.push(`${pending} adjustment ${pending === 1 ? 'journal' : 'journals'} awaiting approval`)
  if (rec.figures.unreconciled_difference_minor !== 0) blockers.push(`an unreconciled difference of ${differenceText}`)
  return blockers
}
