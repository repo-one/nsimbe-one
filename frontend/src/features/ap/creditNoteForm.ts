import { isIsoDate } from '../../services/dates'
import { formatMoney, parseMoney, type CurrencyFormat } from '../../services/money'
import type { CreditNoteInput, SupplierCreditNote } from '../../types/ap'
import type { FieldErrors } from '../documents/formState'

export interface CreditNoteFormState {
  invoiceId: string
  number: string
  date: string
  amount: string
  reason: string
  account: string
  project: string
}

export function emptyCreditNoteForm(invoiceId = ''): CreditNoteFormState {
  return { invoiceId, number: '', date: '', amount: '', reason: '', account: '', project: '' }
}

export function creditNoteFormFrom(note: SupplierCreditNote, minorUnits: number): CreditNoteFormState {
  const digits = String(note.amount_minor).padStart(minorUnits + 1, '0')
  return {
    invoiceId: String(note.supplier_invoice.id),
    number: note.credit_note_number,
    date: note.credit_note_date,
    amount: minorUnits === 0 ? digits : `${digits.slice(0, -minorUnits)}.${digits.slice(-minorUnits)}`,
    reason: note.reason,
    account: note.account.code,
    project: note.project?.code ?? '',
  }
}

/** `open` is the invoice's open amount (minor units) and `currency` its currency: a credit note may not exceed it. */
export function validateCreditNote(
  form: CreditNoteFormState,
  open: number | null,
  currency: CurrencyFormat,
): { errors: FieldErrors; input: CreditNoteInput | null } {
  const errors: FieldErrors = {}
  if (form.invoiceId === '') errors.supplier_invoice_id = 'Choose the invoice this credit note is against.'
  const number = form.number.trim()
  if (number === '') errors.credit_note_number = "Enter the supplier's credit note number."
  else if (number.length > 40) errors.credit_note_number = 'The number can be at most 40 characters.'
  if (form.date === '') errors.credit_note_date = 'Enter the credit note date.'
  else if (!isIsoDate(form.date)) errors.credit_note_date = 'Enter a valid date.'
  let amountMinor = 0
  const amount = parseMoney(form.amount, currency.minor_units)
  if (!amount.ok) errors.amount_minor = amount.error
  else if (amount.minor === 0) errors.amount_minor = 'The amount must be more than zero.'
  else if (open !== null && amount.minor > open) {
    errors.amount_minor = `A credit note cannot be more than the invoice's open amount (${formatMoney(open, currency)}).`
  } else amountMinor = amount.minor
  const reason = form.reason.trim()
  if (reason === '') errors.reason = 'Give the reason for the credit note.'
  else if (reason.length > 500) errors.reason = 'The reason can be at most 500 characters.'
  if (Object.keys(errors).length > 0) return { errors, input: null }
  return {
    errors,
    input: {
      supplier_invoice_id: Number(form.invoiceId),
      credit_note_number: number,
      credit_note_date: form.date,
      amount_minor: amountMinor,
      reason,
      ...(form.account !== '' ? { account_code: form.account } : {}),
      ...(form.project !== '' ? { project_code: form.project } : {}),
    },
  }
}

export const CREDIT_NOTE_CODE_FIELDS: Record<string, string> = {
  credit_exceeds_open: 'amount_minor',
  duplicate_document: 'credit_note_number',
  number_in_use: 'credit_note_number',
  rate_not_found: 'credit_note_date',
  invalid_date: 'credit_note_date',
  unknown_account: 'account_code',
  inactive_account: 'account_code',
  unknown_project: 'project_code',
}
