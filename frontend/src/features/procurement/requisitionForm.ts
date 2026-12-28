import { isIsoDate } from '../../services/dates'
import { MAX_MINOR, minorToInputText, parseMoney } from '../../services/money'
import { centiToInputText, lineValueMinor, parseCenti } from '../../services/quantity'
import type { FieldErrors } from '../documents/formState'
import type { Requisition, RequisitionCreateInput, RequisitionLineInput, RequisitionStatus } from '../../types/workforce'
import { PO_UNITS } from './poForm'

export const REQUISITION_UNITS = PO_UNITS

export interface RequisitionLineForm {
  key: string
  account: string
  project: string
  description: string
  quantity: string
  unit: string
  unitPrice: string
  supplier: string
}

export interface RequisitionFormState {
  neededBy: string
  description: string
  lines: RequisitionLineForm[]
}

let counter = 0
export const newRequisitionLine = (): RequisitionLineForm => ({ key: `req-line-${++counter}`, account: '', project: '', description: '', quantity: '', unit: 'each', unitPrice: '', supplier: '' })

export const emptyRequisitionForm = (): RequisitionFormState => ({ neededBy: '', description: '', lines: [newRequisitionLine()] })

export function requisitionFormFrom(req: Requisition, minorUnits: number): RequisitionFormState {
  return {
    neededBy: req.needed_by ?? '',
    description: req.description ?? '',
    lines: req.lines.map((line) => ({
      key: newRequisitionLine().key,
      account: line.account.code,
      project: line.project?.code ?? '',
      description: line.description,
      quantity: centiToInputText(line.quantity_centi),
      unit: line.unit,
      unitPrice: minorToInputText(line.unit_price_minor, minorUnits),
      supplier: line.suggested_supplier?.code ?? '',
    })),
  }
}

export interface RequisitionValidation {
  errors: FieldErrors
  /** Value of each line (index-aligned), or null when the line is not valid yet. */
  lineValues: (number | null)[]
  totalMinor: number
  input: RequisitionCreateInput | null
}

/** Mirrors the API limits; a line's value is HALF_UP(quantity x unit price / 100) in minor units, integer arithmetic only. */
export function validateRequisition(form: RequisitionFormState, companyId: number, minorUnits: number): RequisitionValidation {
  const errors: FieldErrors = {}
  if (form.neededBy !== '' && !isIsoDate(form.neededBy)) errors.needed_by = 'Enter a valid date.'
  if (form.description.length > 500) errors.description = 'The description can be at most 500 characters.'
  if (form.lines.length === 0) errors.lines = 'Add at least one line.'
  const inputs: RequisitionLineInput[] = []
  const lineValues: (number | null)[] = []
  let total = 0
  form.lines.forEach((line, index) => {
    const at = (key: string) => `lines.${index}.${key}`
    let ok = true
    if (line.account.trim() === '') {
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
        inputs.push({
          description,
          account_code: line.account.trim(),
          ...(line.project.trim() !== '' ? { project_code: line.project.trim() } : {}),
          quantity_centi: quantity.centi,
          unit: line.unit,
          unit_price_minor: price.minor,
          ...(line.supplier.trim() !== '' ? { suggested_supplier_code: line.supplier.trim() } : {}),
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
      ...(form.neededBy !== '' ? { needed_by: form.neededBy } : {}),
      ...(form.description.trim() !== '' ? { description: form.description.trim() } : {}),
      lines: inputs,
    },
  }
}

export const REQUISITION_STATUS_LABEL: Record<RequisitionStatus, string> = {
  draft: 'Draft',
  pending_approval: 'Awaiting approval',
  approved: 'Approved, not yet converted',
  rejected: 'Rejected',
  converted: 'Converted to a purchase order',
  cancelled: 'Cancelled',
}
