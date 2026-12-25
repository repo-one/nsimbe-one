import { addDays, isIsoDate } from '../../services/dates'
import { convertMinor } from '../../services/fxMath'
import { MAX_MINOR, parseMoney } from '../../services/money'
import { centiToInputText, lineValueMinor, parseCenti } from '../../services/quantity'
import type { InvoiceLineInput, PoLine, PurchaseOrder, SupplierInvoice, SupplierInvoiceInput } from '../../types/ap'
import type { FieldErrors } from '../documents/formState'

/** One invoice line as typed. PO-linked lines carry quantity and unit price; free lines carry an amount. */
export interface InvoiceLineForm {
  key: string
  /** The PO line this line is matched to, or null for a free line. */
  poLineId: number | null
  /** For PO-linked lines: whether this PO line is on the invoice. */
  include: boolean
  account: string
  project: string
  description: string
  quantity: string
  unitPrice: string
  amount: string
}

export interface InvoiceFormState {
  supplierCode: string
  number: string
  invoiceDate: string
  dueDate: string
  /** True once the user typed a due date; until then it follows invoice date + the supplier's terms. */
  dueEdited: boolean
  description: string
  /** Chosen PO id as text, or "" for none. */
  poId: string
  lines: InvoiceLineForm[]
}

let counter = 0
export const newLineKey = () => `line-${++counter}`

export function emptyFreeLine(): InvoiceLineForm {
  return { key: newLineKey(), poLineId: null, include: true, account: '', project: '', description: '', quantity: '', unitPrice: '', amount: '' }
}

export function emptyInvoiceForm(supplierCode = ''): InvoiceFormState {
  return { supplierCode, number: '', invoiceDate: '', dueDate: '', dueEdited: false, description: '', poId: '', lines: [emptyFreeLine()] }
}

/** The PO's lines offered for matching: all excluded, quantity prefilled with what is received and not yet invoiced. */
export function poLinesAsForm(po: PurchaseOrder, minorUnits: number): InvoiceLineForm[] {
  return po.lines.map((line) => ({
    key: newLineKey(),
    poLineId: line.id,
    include: false,
    account: line.account.code,
    project: line.project?.code ?? '',
    description: line.description,
    quantity: centiToInputText(Math.max(0, line.received_centi - line.invoiced_centi)),
    unitPrice: minorToText(line.unit_price_minor, minorUnits),
    amount: '',
  }))
}

function minorToText(minor: number, minorUnits: number): string {
  const digits = String(minor).padStart(minorUnits + 1, '0')
  return minorUnits === 0 ? digits : `${digits.slice(0, -minorUnits)}.${digits.slice(-minorUnits)}`
}

/** An existing invoice as a form; PO lines it does not use are listed excluded so they can be added. */
export function invoiceFormFrom(invoice: SupplierInvoice, po: PurchaseOrder | null, minorUnits: number): InvoiceFormState {
  const base: InvoiceFormState = {
    supplierCode: invoice.counterparty.code,
    number: invoice.supplier_invoice_number,
    invoiceDate: invoice.invoice_date,
    dueDate: invoice.due_date,
    dueEdited: true,
    description: invoice.description ?? '',
    poId: po ? String(po.id) : '',
    lines: [],
  }
  if (po) {
    base.lines = poLinesAsForm(po, minorUnits).map((line) => {
      const used = invoice.lines.find((item) => item.purchase_order_line_id === line.poLineId)
      if (!used) return line
      return {
        ...line,
        include: true,
        description: used.description,
        account: used.account.code,
        project: used.project?.code ?? '',
        quantity: used.quantity_centi !== null ? centiToInputText(used.quantity_centi) : line.quantity,
        unitPrice: used.unit_price_minor !== null ? minorToText(used.unit_price_minor, minorUnits) : line.unitPrice,
      }
    })
    return base
  }
  base.lines = invoice.lines.map((line) => ({
    key: newLineKey(),
    poLineId: null,
    include: true,
    account: line.account.code,
    project: line.project?.code ?? '',
    description: line.description,
    quantity: '',
    unitPrice: '',
    amount: minorToText(line.amount_minor, minorUnits),
  }))
  return base
}

export interface ComputedLine {
  /** Line amount in the invoice currency, or null when the line is not valid yet. */
  amountMinor: number | null
  input: InvoiceLineInput | null
  errors: FieldErrors
}

/** Validates and prices one line. Keys are `account_code`, `description`, `quantity_centi`, `unit_price_minor`, `amount_minor`. */
export function computeLine(line: InvoiceLineForm, minorUnits: number): ComputedLine {
  const errors: FieldErrors = {}
  if (line.account === '') errors.account_code = 'Choose an account.'
  const description = line.description.trim()
  if (description === '') errors.description = 'Enter a description.'
  else if (description.length > 200) errors.description = 'The description can be at most 200 characters.'

  let amountMinor: number | null = null
  let quantityCenti: number | undefined
  let unitPriceMinor: number | undefined
  if (line.poLineId !== null) {
    const quantity = parseCenti(line.quantity, 'quantity')
    if (!quantity.ok) errors.quantity_centi = quantity.error
    else if (quantity.centi === 0) errors.quantity_centi = 'The quantity must be more than zero.'
    else quantityCenti = quantity.centi
    const price = parseMoney(line.unitPrice, minorUnits)
    if (!price.ok) errors.unit_price_minor = price.error
    else if (price.minor === 0) errors.unit_price_minor = 'The unit price must be more than zero.'
    else unitPriceMinor = price.minor
    if (quantityCenti !== undefined && unitPriceMinor !== undefined) {
      amountMinor = lineValueMinor(quantityCenti, unitPriceMinor)
      if (amountMinor < 1 || amountMinor > MAX_MINOR) {
        errors.amount_minor = 'The line value is out of range.'
        amountMinor = null
      }
    }
  } else {
    const amount = parseMoney(line.amount, minorUnits)
    if (!amount.ok) errors.amount_minor = amount.error
    else if (amount.minor === 0) errors.amount_minor = 'The amount must be more than zero.'
    else amountMinor = amount.minor
  }
  if (Object.keys(errors).length > 0 || amountMinor === null) return { amountMinor, input: null, errors }
  const input: InvoiceLineInput = {
    account_code: line.account,
    description,
    ...(line.project !== '' ? { project_code: line.project } : {}),
    ...(line.poLineId !== null
      ? { purchase_order_line_id: line.poLineId, quantity_centi: quantityCenti, unit_price_minor: unitPriceMinor }
      : { amount_minor: amountMinor }),
  }
  return { amountMinor, input, errors }
}

export interface InvoiceValidation {
  errors: FieldErrors
  /** Per line (index in `state.lines`) problems, keyed as `lines.{i}.{field}` in `errors` too. */
  lines: ComputedLine[]
  /** Total in the invoice currency of the valid, included lines. */
  totalMinor: number
  input: SupplierInvoiceInput | null
}

export function validateInvoice(state: InvoiceFormState, companyId: number, minorUnits: number): InvoiceValidation {
  const errors: FieldErrors = {}
  if (state.supplierCode === '') errors.counterparty_code = 'Choose the supplier.'
  const number = state.number.trim()
  if (number === '') errors.supplier_invoice_number = "Enter the supplier's invoice number."
  else if (number.length > 40) errors.supplier_invoice_number = 'The invoice number can be at most 40 characters.'
  if (state.invoiceDate === '') errors.invoice_date = 'Enter the invoice date.'
  else if (!isIsoDate(state.invoiceDate)) errors.invoice_date = 'Enter a valid date.'
  if (state.dueDate !== '') {
    if (!isIsoDate(state.dueDate)) errors.due_date = 'Enter a valid date.'
    else if (isIsoDate(state.invoiceDate) && state.dueDate < state.invoiceDate) errors.due_date = 'The due date cannot be before the invoice date.'
  }
  if (state.description.length > 500) errors.description = 'The description can be at most 500 characters.'

  const poMode = state.poId !== ''
  const computed = state.lines.map((line) => computeLine(line, minorUnits))
  const used = state.lines.map((line, index) => ({ line, index })).filter(({ line }) => !poMode || line.include)
  if (used.length === 0) errors.lines = poMode ? 'Include at least one purchase order line.' : 'Add at least one line.'
  let total = 0
  const lineInputs: InvoiceLineInput[] = []
  for (const { index } of used) {
    const result = computed[index] as ComputedLine
    for (const [key, message] of Object.entries(result.errors)) errors[`lines.${index}.${key}`] = message
    // The running total counts every line whose amount is valid, even if its account or description is still missing.
    if (result.amountMinor !== null) total += result.amountMinor
    if (result.input) lineInputs.push(result.input)
  }
  if (total > MAX_MINOR) errors.lines = 'The invoice total is too large.'
  if (Object.keys(errors).length > 0) return { errors, lines: computed, totalMinor: total, input: null }
  return {
    errors,
    lines: computed,
    totalMinor: total,
    input: {
      company_id: companyId,
      counterparty_code: state.supplierCode,
      supplier_invoice_number: number,
      invoice_date: state.invoiceDate,
      ...(state.dueDate !== '' ? { due_date: state.dueDate } : {}),
      ...(state.description.trim() !== '' ? { description: state.description.trim() } : {}),
      ...(poMode ? { purchase_order_id: Number(state.poId) } : {}),
      lines: lineInputs,
    },
  }
}

/** Invoice date plus the supplier's terms, or "" when the date is not valid yet. */
export function computedDueDate(invoiceDate: string, termsDays: number): string {
  return addDays(invoiceDate, termsDays)
}

/** Functional equivalent of the lines, converted line by line (the server's figure on the saved invoice is final). */
export function functionalEquivalent(amounts: number[], rate: string): number | null {
  let total = 0
  for (const amount of amounts) {
    const converted = convertMinor(amount, rate)
    if (converted === null) return null
    total += converted
  }
  return total
}

export interface MatchPreview {
  quantityVarianceCenti: number
  priceVarianceMinor: number
  matched: boolean
}

/**
 * The three-way match as the server computes it, for a preview while typing: quantity variance = invoiced quantity -
 * (received - already invoiced); price variance = invoice unit price - PO unit price. Zero both ways is a match.
 */
export function previewMatch(poLine: PoLine, invoicedCenti: number, unitPriceMinor: number): MatchPreview {
  const quantityVarianceCenti = invoicedCenti - (poLine.received_centi - poLine.invoiced_centi)
  const priceVarianceMinor = unitPriceMinor - poLine.unit_price_minor
  return { quantityVarianceCenti, priceVarianceMinor, matched: quantityVarianceCenti === 0 && priceVarianceMinor === 0 }
}

/** Server error codes that belong to a field of the invoice form. */
export const INVOICE_CODE_FIELDS: Record<string, string> = {
  duplicate_invoice: 'supplier_invoice_number',
  number_in_use: 'supplier_invoice_number',
  rate_not_found: 'invoice_date',
  invalid_date: 'invoice_date',
  unknown_counterparty: 'counterparty_code',
  party_inactive: 'counterparty_code',
  contractor_requires_self_bill: 'counterparty_code',
  po_supplier_mismatch: 'purchase_order_id',
  po_currency_mismatch: 'purchase_order_id',
  po_not_approved: 'purchase_order_id',
  unknown_purchase_order: 'purchase_order_id',
}
