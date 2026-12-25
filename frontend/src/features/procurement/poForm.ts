import { isIsoDate } from '../../services/dates'
import { MAX_MINOR, parseMoney } from '../../services/money'
import { centiToInputText, lineValueMinor, parseCenti } from '../../services/quantity'
import type { PoInput, PoLineInput, PoUnit, PurchaseOrder } from '../../types/ap'
import type { FieldErrors } from '../documents/formState'

export const PO_UNITS: PoUnit[] = ['tonne', 'm3', 'each', 'hour', 'day', 'lot']

export interface PoLineForm {
  key: string
  account: string
  project: string
  description: string
  quantity: string
  unit: PoUnit
  unitPrice: string
}

export interface PoFormState {
  supplierCode: string
  orderDate: string
  expectedDate: string
  description: string
  number: string
  lines: PoLineForm[]
}

let counter = 0
export const newPoLine = (): PoLineForm => ({ key: `po-line-${++counter}`, account: '', project: '', description: '', quantity: '', unit: 'tonne', unitPrice: '' })

export const emptyPoForm = (): PoFormState => ({ supplierCode: '', orderDate: '', expectedDate: '', description: '', number: '', lines: [newPoLine()] })

function minorText(minor: number, minorUnits: number): string {
  const digits = String(minor).padStart(minorUnits + 1, '0')
  return minorUnits === 0 ? digits : `${digits.slice(0, -minorUnits)}.${digits.slice(-minorUnits)}`
}

export function poFormFrom(po: PurchaseOrder, supplierCode: string, minorUnits: number): PoFormState {
  return {
    supplierCode,
    orderDate: po.order_date,
    expectedDate: po.expected_delivery_date ?? '',
    description: po.description ?? '',
    number: po.po_number,
    lines: po.lines.map((line) => ({
      key: newPoLine().key,
      account: line.account.code,
      project: line.project?.code ?? '',
      description: line.description,
      quantity: centiToInputText(line.ordered_centi),
      unit: line.unit as PoUnit,
      unitPrice: minorText(line.unit_price_minor, minorUnits),
    })),
  }
}

export interface PoValidation {
  errors: FieldErrors
  /** Value of each line (index-aligned), or null when the line is not valid yet. */
  lineValues: (number | null)[]
  totalMinor: number
  input: PoInput | null
}

/** Mirrors the API limits; a line's value is HALF_UP(quantity x unit price / 100) in minor units. */
export function validatePo(form: PoFormState, companyId: number, minorUnits: number, editing: boolean): PoValidation {
  const errors: FieldErrors = {}
  if (form.supplierCode === '') errors.supplier_code = 'Choose the supplier.'
  if (form.orderDate === '') errors.order_date = 'Enter the order date.'
  else if (!isIsoDate(form.orderDate)) errors.order_date = 'Enter a valid date.'
  if (form.expectedDate !== '') {
    if (!isIsoDate(form.expectedDate)) errors.expected_delivery_date = 'Enter a valid date.'
    else if (isIsoDate(form.orderDate) && form.expectedDate < form.orderDate) errors.expected_delivery_date = 'The expected delivery cannot be before the order date.'
  }
  if (form.description.length > 500) errors.description = 'The description can be at most 500 characters.'
  const number = form.number.trim()
  if (!editing && number.length > 30) errors.number = 'The number can be at most 30 characters.'
  if (form.lines.length === 0) errors.lines = 'Add at least one line.'

  const lineInputs: PoLineInput[] = []
  const lineValues: (number | null)[] = []
  let total = 0
  form.lines.forEach((line, index) => {
    const at = (key: string) => `lines.${index}.${key}`
    let ok = true
    if (line.account === '') {
      errors[at('account_code')] = 'Choose an account.'
      ok = false
    }
    const description = line.description.trim()
    if (description === '') {
      errors[at('description')] = 'Enter a description.'
      ok = false
    } else if (description.length > 200) {
      errors[at('description')] = 'The description can be at most 200 characters.'
      ok = false
    }
    const quantity = parseCenti(line.quantity, 'quantity')
    if (!quantity.ok) {
      errors[at('quantity_centi')] = quantity.error
      ok = false
    } else if (quantity.centi === 0) {
      errors[at('quantity_centi')] = 'The quantity must be more than zero.'
      ok = false
    }
    const price = parseMoney(line.unitPrice, minorUnits)
    if (!price.ok) {
      errors[at('unit_price_minor')] = price.error
      ok = false
    } else if (price.minor === 0) {
      errors[at('unit_price_minor')] = 'The unit price must be more than zero.'
      ok = false
    }
    // The value is shown as soon as quantity and price are valid, even while the account or description is missing.
    if (quantity.ok && price.ok && quantity.centi > 0 && price.minor > 0) {
      const value = lineValueMinor(quantity.centi, price.minor)
      if (value > MAX_MINOR) {
        errors[at('unit_price_minor')] = 'The line value is too large.'
        lineValues.push(null)
        return
      }
      lineValues.push(value)
      total += value
      if (ok) {
        lineInputs.push({
          account_code: line.account,
          description,
          ...(line.project !== '' ? { project_code: line.project } : {}),
          quantity_centi: quantity.centi,
          unit: line.unit,
          unit_price_minor: price.minor,
        })
      }
    } else lineValues.push(null)
  })
  if (Object.keys(errors).length > 0) return { errors, lineValues, totalMinor: total, input: null }
  return {
    errors,
    lineValues,
    totalMinor: total,
    input: {
      company_id: companyId,
      supplier_code: form.supplierCode,
      order_date: form.orderDate,
      ...(form.expectedDate !== '' ? { expected_delivery_date: form.expectedDate } : {}),
      ...(form.description.trim() !== '' ? { description: form.description.trim() } : {}),
      ...(!editing && number !== '' ? { number } : {}),
      lines: lineInputs,
    },
  }
}

export const PO_CODE_FIELDS: Record<string, string> = {
  number_in_use: 'number',
  invalid_number: 'number',
  invalid_date: 'order_date',
  unknown_counterparty: 'supplier_code',
  party_inactive: 'supplier_code',
}

/** One goods receipt line as typed: quantity received now against an open PO line. */
export interface ReceiptLineForm {
  poLineId: number
  quantity: string
}

/**
 * Receipt lines left blank (or zero) are not part of the receipt. A quantity above what is still to be received is
 * refused here and by the server (no over-receipt).
 */
export function validateReceipt(
  lines: ReceiptLineForm[],
  open: Record<number, number>,
  receiptDate: string,
): { errors: FieldErrors; input: { receipt_date: string; lines: { purchase_order_line_id: number; quantity_received_centi: number }[] } | null } {
  const errors: FieldErrors = {}
  if (receiptDate === '') errors.receipt_date = 'Enter the date the goods arrived.'
  else if (!isIsoDate(receiptDate)) errors.receipt_date = 'Enter a valid date.'
  const out: { purchase_order_line_id: number; quantity_received_centi: number }[] = []
  lines.forEach((line, index) => {
    if (line.quantity.trim() === '') return
    const parsed = parseCenti(line.quantity, 'quantity')
    if (!parsed.ok) errors[`lines.${index}.quantity_received_centi`] = parsed.error
    else if (parsed.centi === 0) return
    else if (parsed.centi > (open[line.poLineId] ?? 0)) errors[`lines.${index}.quantity_received_centi`] = 'That is more than is still to be received (no over-receipt).'
    else out.push({ purchase_order_line_id: line.poLineId, quantity_received_centi: parsed.centi })
  })
  if (out.length === 0 && Object.keys(errors).length === 0) errors.lines = 'Enter a received quantity for at least one line.'
  if (Object.keys(errors).length > 0) return { errors, input: null }
  return { errors, input: { receipt_date: receiptDate, lines: out } }
}
