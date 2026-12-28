import { isIsoDate } from '../../services/dates'
import { formatMoney, minorToInputText, parseMoney, type CurrencyFormat } from '../../services/money'
import type { OpenDocument } from '../../types/ap'
import type { CustomerReceipt, CustomerReceiptInput } from '../../types/ar'
import type { FieldErrors } from '../documents/formState'

export interface ReceiptFormState {
  customerCode: string
  /** Optional organisation-issued number; blank lets the server assign the next one. */
  number: string
  receiptDate: string
  amount: string
  payerReference: string
  /** Amount typed against each open invoice, keyed by invoice id. Blank = not allocated. */
  allocations: Record<string, string>
}

export function emptyReceiptForm(customerCode = ''): ReceiptFormState {
  return { customerCode, number: '', receiptDate: '', amount: '', payerReference: '', allocations: {} }
}

export function receiptFormFrom(receipt: CustomerReceipt, minorUnits: number): ReceiptFormState {
  return {
    customerCode: receipt.customer.code,
    number: receipt.receipt_number,
    receiptDate: receipt.receipt_date,
    amount: minorToInputText(receipt.amount_minor, minorUnits),
    payerReference: receipt.payer_reference,
    allocations: Object.fromEntries(receipt.allocations.map((item) => [String(item.invoice_id), minorToInputText(item.amount_minor, minorUnits)])),
  }
}

/** One open invoice in the allocation table, with what was typed against it and what is wrong with it. */
export interface AllocationRow {
  invoice: OpenDocument
  text: string
  /** The parsed amount, or null when blank or not valid. */
  minor: number | null
  /** The invoice is in a foreign currency; it may be part-settled like any other (Day 5). */
  foreign: boolean
  error: string | null
}

export interface ReceiptValidation {
  errors: FieldErrors
  rows: AllocationRow[]
  /** The receipt amount, or null while it is blank or not valid. */
  amountMinor: number | null
  /** Sum of the valid allocations. */
  allocatedMinor: number
  /** Receipt amount less allocated (negative = over-allocated); null while the receipt amount is not valid. */
  unallocatedMinor: number | null
  input: CustomerReceiptInput | null
}

/**
 * Validates a receipt the way the server does (engines/ar/receipts.py): the amount is allocated exactly in full to open
 * invoices of the customer, never above what is outstanding on an invoice (a foreign-currency invoice may be part-settled).
 * `openInvoices` are the customer's open invoices (outstanding = amount due less received).
 */
export function validateReceipt(
  form: ReceiptFormState,
  companyId: number,
  currencyCode: string,
  currency: CurrencyFormat,
  functionalCode: string,
  openInvoices: readonly OpenDocument[],
  /** The bank account in force: its id (omitted from the request when null, so the server default applies) and a problem that blocks the receipt. */
  bank: { id: number | null; problem?: string | null } = { id: null },
): ReceiptValidation {
  const errors: FieldErrors = {}
  if (bank.problem) errors.bank_account_id = bank.problem
  if (form.customerCode === '') errors.customer_code = 'Choose the customer.'
  if (form.receiptDate === '') errors.receipt_date = 'Enter the receipt date.'
  else if (!isIsoDate(form.receiptDate)) errors.receipt_date = 'Enter a valid date.'
  const reference = form.payerReference.trim()
  if (reference === '') errors.payer_reference = "Enter the payer's reference."
  else if (reference.length > 50) errors.payer_reference = 'The payer reference can be at most 50 characters.'
  if (form.number.trim().length > 30) errors.number = 'The receipt number can be at most 30 characters.'

  let amountMinor: number | null = null
  const amount = parseMoney(form.amount, currency.minor_units)
  if (!amount.ok) errors.amount_minor = amount.error
  else if (amount.minor === 0) errors.amount_minor = 'The amount must be more than zero.'
  else amountMinor = amount.minor

  let allocated = 0
  const allocations: { invoice_id: number; amount_minor: number }[] = []
  const rows: AllocationRow[] = openInvoices.map((invoice) => {
    const text = form.allocations[String(invoice.id)] ?? ''
    const foreign = invoice.currency_code !== functionalCode
    if (text.trim() === '') return { invoice, text, minor: null, foreign, error: null }
    const parsed = parseMoney(text, currency.minor_units)
    let error: string | null = null
    let minor: number | null = null
    if (!parsed.ok) error = parsed.error
    else if (parsed.minor === 0) error = 'Enter an amount above zero, or leave this invoice blank.'
    else if (parsed.minor > invoice.open_minor) error = `More than the ${formatMoney(invoice.open_minor, currency)} outstanding on this invoice.`
    else if (form.receiptDate !== '' && isIsoDate(form.receiptDate) && form.receiptDate < invoice.document_date) {
      error = 'The receipt date is before the invoice date.'
    } else minor = parsed.minor
    if (minor !== null) {
      allocated += minor
      allocations.push({ invoice_id: invoice.id, amount_minor: minor })
    }
    if (error) errors[`allocation.${invoice.id}`] = error
    return { invoice, text, minor, foreign, error }
  })

  const unallocated = amountMinor === null ? null : amountMinor - allocated
  if (!rows.some((row) => row.text.trim() !== '')) {
    errors.allocations = 'Allocate the receipt to at least one open invoice.'
  } else if (!rows.some((row) => row.error) && unallocated !== null && unallocated !== 0) {
    errors.allocations =
      unallocated > 0
        ? `${formatMoney(unallocated, currency)} is not allocated. A receipt must be allocated in full: there is no cash on account on Day 3.`
        : `The allocations are ${formatMoney(-unallocated, currency)} more than the receipt amount.`
  }

  if (Object.keys(errors).length > 0 || amountMinor === null) return { errors, rows, amountMinor, allocatedMinor: allocated, unallocatedMinor: unallocated, input: null }
  return {
    errors,
    rows,
    amountMinor,
    allocatedMinor: allocated,
    unallocatedMinor: unallocated,
    input: {
      company_id: companyId,
      customer_code: form.customerCode,
      receipt_date: form.receiptDate,
      amount_minor: amountMinor,
      currency_code: currencyCode,
      payer_reference: reference,
      ...(bank.id !== null ? { bank_account_id: bank.id } : {}),
      ...(form.number.trim() !== '' ? { number: form.number.trim() } : {}),
      allocations,
    },
  }
}

/** Server error codes that belong to a field of the receipt form. */
export const RECEIPT_CODE_FIELDS: Record<string, string> = {
  unknown_customer: 'customer_code',
  customer_inactive: 'customer_code',
  rate_not_found: 'receipt_date',
  invalid_date: 'receipt_date',
  period_not_found: 'receipt_date',
  invalid_number: 'number',
  invalid_number_value: 'number',
  number_in_use: 'number',
  unknown_invoice: 'allocations',
  invoice_not_approved: 'allocations',
  currency_mismatch: 'allocations',
  receipt_before_invoice: 'allocations',
  over_allocated: 'allocations',
  bank_currency_mismatch: 'bank_account_id',
  unknown_bank_account: 'bank_account_id',
  allocation_mismatch: 'allocations',
  allocation_stale: 'allocations',
}
