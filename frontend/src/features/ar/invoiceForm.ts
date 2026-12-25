import { isIsoDate } from '../../services/dates'
import { convertMinor } from '../../services/fxMath'
import { MAX_MINOR, parseMoney } from '../../services/money'
import type { CustomerInvoice, CustomerInvoiceInput, CustomerInvoiceLineInput } from '../../types/ar'
import type { FieldErrors } from '../documents/formState'
import { parsePercent, previewRetention, type RetentionPreview } from './arMath'

export interface InvoiceLineForm {
  key: string
  description: string
  project: string
  amount: string
}

export interface InvoiceFormState {
  customerCode: string
  /** Optional organisation-issued number; blank lets the server assign the next one. */
  number: string
  invoiceDate: string
  /** Header project; required when retention is above zero. */
  project: string
  contractReference: string
  description: string
  retentionRate: string
  lines: InvoiceLineForm[]
}

let counter = 0
export const newLineKey = () => `ar-line-${++counter}`

export function emptyLine(project = ''): InvoiceLineForm {
  return { key: newLineKey(), description: '', project, amount: '' }
}

export function emptyInvoiceForm(customerCode = ''): InvoiceFormState {
  return { customerCode, number: '', invoiceDate: '', project: '', contractReference: '', description: '', retentionRate: '0', lines: [emptyLine()] }
}

function minorToText(minor: number, minorUnits: number): string {
  const digits = String(minor).padStart(minorUnits + 1, '0')
  return minorUnits === 0 ? digits : `${digits.slice(0, -minorUnits)}.${digits.slice(-minorUnits)}`
}

export function invoiceFormFrom(invoice: CustomerInvoice, minorUnits: number): InvoiceFormState {
  return {
    customerCode: invoice.customer.code,
    number: invoice.invoice_number,
    invoiceDate: invoice.invoice_date,
    project: invoice.project?.code ?? '',
    contractReference: invoice.contract_reference ?? '',
    description: invoice.description ?? '',
    retentionRate: invoice.retention_rate,
    lines: invoice.lines.map((line) => ({
      key: newLineKey(),
      description: line.description,
      project: line.project.code,
      amount: minorToText(line.amount_minor, minorUnits),
    })),
  }
}

export interface InvoiceValidation {
  errors: FieldErrors
  /** Sum of the lines whose amount is valid, in the invoice currency. */
  grossMinor: number
  /** The valid line amounts, in order (for the functional equivalent preview). */
  lineAmounts: number[]
  /** Retention and amount due preview; null while the rate or the lines are not valid. */
  preview: RetentionPreview | null
  input: CustomerInvoiceInput | null
}

/** Client-side checks that mirror the API's limits, so most mistakes are caught before anything is sent. */
export function validateInvoice(state: InvoiceFormState, companyId: number, minorUnits: number): InvoiceValidation {
  const errors: FieldErrors = {}
  if (state.customerCode === '') errors.customer_code = 'Choose the customer.'
  if (state.invoiceDate === '') errors.invoice_date = 'Enter the invoice date.'
  else if (!isIsoDate(state.invoiceDate)) errors.invoice_date = 'Enter a valid date.'
  const number = state.number.trim()
  if (number.length > 30) errors.number = 'The invoice number can be at most 30 characters.'
  const contract = state.contractReference.trim()
  if (contract.length > 50) errors.contract_reference = 'The contract reference can be at most 50 characters.'
  if (state.description.length > 500) errors.description = 'The description can be at most 500 characters.'

  const rate = parsePercent(state.retentionRate)
  if (!rate.ok) errors.retention_rate = rate.error

  let gross = 0
  const lineAmounts: number[] = []
  const lineInputs: CustomerInvoiceLineInput[] = []
  if (state.lines.length === 0) errors.lines = 'Add at least one line.'
  state.lines.forEach((line, index) => {
    const description = line.description.trim()
    let ok = true
    if (description === '') {
      errors[`lines.${index}.description`] = 'Enter a description.'
      ok = false
    } else if (description.length > 200) {
      errors[`lines.${index}.description`] = 'The description can be at most 200 characters.'
      ok = false
    }
    if (line.project === '') {
      errors[`lines.${index}.project_code`] = 'Choose the project.'
      ok = false
    }
    const amount = parseMoney(line.amount, minorUnits)
    let amountMinor: number | null = null
    if (!amount.ok) errors[`lines.${index}.amount_minor`] = amount.error
    else if (amount.minor === 0) errors[`lines.${index}.amount_minor`] = 'The amount must be more than zero.'
    else amountMinor = amount.minor
    if (amountMinor !== null) {
      gross += amountMinor
      lineAmounts.push(amountMinor)
    }
    else ok = false
    if (ok && amountMinor !== null) lineInputs.push({ description, project_code: line.project, amount_minor: amountMinor })
  })
  if (gross > MAX_MINOR) errors.lines = 'The invoice total is too large.'

  const preview = rate.ok && gross > 0 ? previewRetention(gross, state.retentionRate) : null
  if (preview && preview.retentionMinor > 0 && state.project === '') {
    errors.project_code = 'Choose the project: an invoice with retention needs a header project, because the retention line carries it.'
  }
  if (Object.keys(errors).length > 0) return { errors, grossMinor: gross, lineAmounts, preview, input: null }
  return {
    errors,
    grossMinor: gross,
    lineAmounts,
    preview,
    input: {
      company_id: companyId,
      customer_code: state.customerCode,
      invoice_date: state.invoiceDate,
      ...(state.project !== '' ? { project_code: state.project } : {}),
      ...(contract !== '' ? { contract_reference: contract } : {}),
      ...(state.description.trim() !== '' ? { description: state.description.trim() } : {}),
      retention_rate: state.retentionRate.trim(),
      ...(number !== '' ? { number } : {}),
      lines: lineInputs,
    },
  }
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

/** Server error codes that belong to a field of the invoice form. */
export const INVOICE_CODE_FIELDS: Record<string, string> = {
  unknown_customer: 'customer_code',
  customer_inactive: 'customer_code',
  rate_not_found: 'invoice_date',
  invalid_date: 'invoice_date',
  period_not_found: 'invoice_date',
  retention_needs_project: 'project_code',
  unknown_project: 'project_code',
  invalid_retention_rate: 'retention_rate',
  invalid_number: 'number',
  invalid_number_value: 'number',
  number_in_use: 'number',
  invalid_lines: 'lines',
}
