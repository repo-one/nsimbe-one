import { formatMoney, minorToInputText, parseMoney, type CurrencyFormat } from '../../services/money'
import type { Account, Journal, JournalInput, JournalType, Side } from '../../types/gl'

export const JOURNAL_TYPES: { value: Exclude<JournalType, 'reversal'>; label: string }[] = [
  { value: 'standard', label: 'Standard' },
  { value: 'accrual', label: 'Accrual' },
  { value: 'prepayment', label: 'Prepayment' },
  { value: 'reclassification', label: 'Reclassification' },
  { value: 'correction', label: 'Correction' },
]

export interface FormLine {
  key: string
  accountCode: string
  debit: string
  credit: string
  projectCode: string
  costCentreCode: string
  counterpartyCode: string
  reference: string
  description: string
}

export interface FormState {
  glDate: string
  journalType: Exclude<JournalType, 'reversal'>
  description: string
  reference: string
  lines: FormLine[]
}

let counter = 0
export function newLine(): FormLine {
  counter += 1
  return {
    key: `line-${counter}`,
    accountCode: '',
    debit: '',
    credit: '',
    projectCode: '',
    costCentreCode: '',
    counterpartyCode: '',
    reference: '',
    description: '',
  }
}

export function emptyForm(glDate = ''): FormState {
  return { glDate, journalType: 'standard', description: '', reference: '', lines: [newLine(), newLine()] }
}

export function formFromJournal(journal: Journal, minorUnits: number): FormState {
  return {
    glDate: journal.gl_date,
    journalType: journal.journal_type === 'reversal' ? 'standard' : journal.journal_type,
    description: journal.description,
    reference: journal.reference ?? '',
    lines: journal.lines.map((line) => ({
      key: newLine().key,
      accountCode: line.account.code,
      debit: line.side === 'Dr' ? minorToInputText(line.transaction_amount_minor, minorUnits) : '',
      credit: line.side === 'Cr' ? minorToInputText(line.transaction_amount_minor, minorUnits) : '',
      projectCode: line.project?.code ?? '',
      costCentreCode: line.cost_centre?.code ?? '',
      counterpartyCode: line.counterparty_code ?? '',
      reference: line.reference ?? '',
      description: line.description ?? '',
    })),
  }
}

export interface Totals {
  debitMinor: number
  creditMinor: number
  /** True when some typed amount could not be parsed; the totals then cover only the valid ones. */
  hasInvalid: boolean
}

/** Live totals from the typed text. Integer arithmetic on parsed minor units; invalid cells count as nothing. */
export function computeTotals(lines: FormLine[], minorUnits: number): Totals {
  let debitMinor = 0
  let creditMinor = 0
  let hasInvalid = false
  for (const line of lines) {
    for (const [text, side] of [[line.debit, 'Dr'], [line.credit, 'Cr']] as const) {
      if (text.trim() === '') continue
      const parsed = parseMoney(text, minorUnits)
      if (!parsed.ok) {
        hasInvalid = true
        continue
      }
      if (side === 'Dr') debitMinor += parsed.minor
      else creditMinor += parsed.minor
    }
  }
  return { debitMinor, creditMinor, hasInvalid }
}

export interface BalanceStatus {
  balanced: boolean
  text: string
}

export function describeImbalance(differenceMinor: number, currency: CurrencyFormat): string {
  const amount = formatMoney(Math.abs(differenceMinor), currency)
  return `${amount} — ${differenceMinor > 0 ? 'debits exceed credits' : 'credits exceed debits'}`
}

/** "Balanced" or "Out of balance by £1.00 — debits exceed credits". */
export function balanceStatus(totals: Totals, currency: CurrencyFormat): BalanceStatus {
  const difference = totals.debitMinor - totals.creditMinor
  if (difference === 0) {
    return { balanced: true, text: totals.debitMinor === 0 && !totals.hasInvalid ? 'Balanced (no amounts entered yet)' : 'Balanced' }
  }
  return { balanced: false, text: `Out of balance by ${describeImbalance(difference, currency)}` }
}

export interface LineErrors {
  account?: string
  /** Errors that belong to the debit cell (both filled, neither filled, or a bad debit). */
  debit?: string
  /** Errors that belong to the credit cell (a bad or zero credit). */
  credit?: string
  counterparty?: string
}

export interface FormErrors {
  glDate?: string
  description?: string
  reference?: string
  lines?: string
  perLine: Record<string, LineErrors>
}

export function hasErrors(errors: FormErrors): boolean {
  return (
    errors.glDate !== undefined ||
    errors.description !== undefined ||
    errors.reference !== undefined ||
    errors.lines !== undefined ||
    Object.keys(errors.perLine).length > 0
  )
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/

export function validateForm(
  form: FormState,
  accounts: Account[],
  minorUnits: number,
): { errors: FormErrors; amounts: Map<string, { side: Side; minor: number }> } {
  const errors: FormErrors = { perLine: {} }
  const amounts = new Map<string, { side: Side; minor: number }>()
  if (!ISO_DATE.test(form.glDate)) errors.glDate = 'Enter the GL date.'
  const description = form.description.trim()
  if (description === '') errors.description = 'Enter a description.'
  else if (description.length > 500) errors.description = 'Description can be at most 500 characters.'
  if (form.reference.trim().length > 50) errors.reference = 'Reference can be at most 50 characters.'
  if (form.lines.length === 0) errors.lines = 'Add at least one line.'

  for (const line of form.lines) {
    const lineErrors: LineErrors = {}
    const account = accounts.find((candidate) => candidate.code === line.accountCode)
    if (line.accountCode === '' || !account) lineErrors.account = 'Choose an account.'
    const hasDebit = line.debit.trim() !== ''
    const hasCredit = line.credit.trim() !== ''
    if (hasDebit && hasCredit) {
      lineErrors.debit = 'Enter either a debit or a credit, not both.'
    } else if (!hasDebit && !hasCredit) {
      lineErrors.debit = 'Enter a debit or a credit amount.'
    } else {
      const side: Side = hasDebit ? 'Dr' : 'Cr'
      const parsed = parseMoney(hasDebit ? line.debit : line.credit, minorUnits)
      const key = hasDebit ? 'debit' : 'credit'
      if (!parsed.ok) lineErrors[key] = parsed.error
      else if (parsed.minor === 0) lineErrors[key] = 'The amount must be greater than zero.'
      else amounts.set(line.key, { side, minor: parsed.minor })
    }
    if (account?.control_type && line.counterpartyCode.trim() === '') {
      lineErrors.counterparty = `A ${account.control_type} code is required for account ${account.code}.`
    } else if (line.counterpartyCode.trim().length > 30) {
      lineErrors.counterparty = 'Counterparty code can be at most 30 characters.'
    }
    if (Object.keys(lineErrors).length > 0) errors.perLine[line.key] = lineErrors
  }
  return { errors, amounts }
}

/** Builds the API payload. Only call when `validateForm` returned no errors. */
export function buildInput(
  form: FormState,
  companyId: number,
  accounts: Account[],
  amounts: Map<string, { side: Side; minor: number }>,
): JournalInput {
  const input: JournalInput = {
    company_id: companyId,
    journal_type: form.journalType,
    gl_date: form.glDate,
    description: form.description.trim(),
    lines: [],
  }
  if (form.reference.trim() !== '') input.reference = form.reference.trim()
  for (const line of form.lines) {
    const amount = amounts.get(line.key)
    if (!amount) continue
    const account = accounts.find((candidate) => candidate.code === line.accountCode)
    input.lines.push({
      account_code: line.accountCode,
      side: amount.side,
      amount_minor: amount.minor,
      ...(line.description.trim() !== '' ? { description: line.description.trim() } : {}),
      ...(line.projectCode !== '' ? { project_code: line.projectCode } : {}),
      ...(line.costCentreCode !== '' ? { cost_centre_code: line.costCentreCode } : {}),
      ...(account?.control_type ? { counterparty_type: account.control_type, counterparty_code: line.counterpartyCode.trim() } : {}),
      ...(line.reference.trim() !== '' ? { reference: line.reference.trim() } : {}),
    })
  }
  return input
}

/**
 * Debits minus credits for a rejected journal. The journal's own totals are the safest source (the sign
 * is then certain); the `imbalance_minor` the server sent is used when no journal came back.
 */
export function signedImbalance(imbalanceMinor: number, journal: Journal | null): number {
  if (journal) {
    const difference = journal.total_debit_minor - journal.total_credit_minor
    if (difference !== 0) return difference
  }
  return imbalanceMinor
}
