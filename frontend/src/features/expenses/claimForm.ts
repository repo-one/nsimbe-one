import { isIsoDate } from '../../services/dates'
import { MAX_MINOR, minorToInputText, parseMoney } from '../../services/money'
import { centiToInputText, lineValueMinor, parseCenti } from '../../services/quantity'
import type { FieldErrors } from '../documents/formState'
import type { Claim, ClaimCreateInput, ClaimLineInput, ExpenseCategory } from '../../types/workforce'

/** A claim line as typed. Text boxes hold text; nothing is converted until `validateClaim`. */
export interface ClaimLineForm {
  key: string
  date: string
  /** Category code. */
  category: string
  description: string
  /** Amount in major units, for an item or day category. */
  amount: string
  /** Miles, for a mileage category. */
  miles: string
  /** Project code, or '' for none. */
  project: string
  /** Cost centre code, or '' for the employee's own. */
  costCentre: string
  receipt: string
  justification: string
}

export interface ClaimFormState {
  purpose: string
  lines: ClaimLineForm[]
}

let counter = 0
export const newClaimLine = (): ClaimLineForm => ({ key: `claim-line-${++counter}`, date: '', category: '', description: '', amount: '', miles: '', project: '', costCentre: '', receipt: '', justification: '' })

export const emptyClaimForm = (): ClaimFormState => ({ purpose: '', lines: [newClaimLine()] })

export function claimFormFrom(claim: Claim, minorUnits: number): ClaimFormState {
  return {
    purpose: claim.purpose,
    lines: claim.lines.map((line) => ({
      key: newClaimLine().key,
      date: line.expense_date,
      category: line.category.code,
      description: line.description,
      amount: line.category_per === 'mile' ? '' : minorToInputText(line.amount_minor, minorUnits),
      miles: line.category_per === 'mile' && line.miles_centi !== null ? centiToInputText(line.miles_centi) : '',
      project: line.project?.code ?? '',
      costCentre: line.cost_centre.code,
      receipt: line.receipt_reference ?? '',
      justification: line.justification ?? '',
    })),
  }
}

export const isMileage = (category: ExpenseCategory | undefined): boolean => category?.per === 'mile'

/** The mileage amount: HALF_UP(miles x the category's rate), exact integer arithmetic (the rate is illustrative). */
export function mileageAmountMinor(milesCenti: number, rateMinor: number): number {
  return lineValueMinor(milesCenti, rateMinor)
}

/** True when an amount is over the category's illustrative limit (the server decides again on save). */
export function overLimit(amountMinor: number, category: ExpenseCategory | undefined): boolean {
  return category !== undefined && category.policy_limit_minor !== null && amountMinor > category.policy_limit_minor
}

export interface LineComputation {
  /** The line's amount, or null while it cannot be worked out. */
  amountMinor: number | null
  over: boolean
}

export interface ClaimValidation {
  errors: FieldErrors
  lines: LineComputation[]
  totalMinor: number
  input: ClaimCreateInput | null
}

/** Mirrors the API limits. No floating point: money and miles are parsed from text, mileage uses BigInt arithmetic. */
export function validateClaim(form: ClaimFormState, categories: readonly ExpenseCategory[], companyId: number, minorUnits: number): ClaimValidation {
  const errors: FieldErrors = {}
  const purpose = form.purpose.trim()
  if (purpose === '') errors.purpose = 'Enter what the claim is for.'
  else if (purpose.length > 200) errors.purpose = 'The purpose can be at most 200 characters.'
  if (form.lines.length === 0) errors.lines = 'Add at least one line.'

  const inputs: ClaimLineInput[] = []
  const computed: LineComputation[] = []
  let total = 0
  let allValid = true
  form.lines.forEach((line, index) => {
    const at = (key: string) => `lines.${index}.${key}`
    let ok = true
    const category = categories.find((item) => item.code === line.category)
    if (line.date === '') {
      errors[at('expense_date')] = 'Enter the date of the expense.'
      ok = false
    } else if (!isIsoDate(line.date)) {
      errors[at('expense_date')] = 'Enter a valid date.'
      ok = false
    }
    if (line.category === '' || !category) {
      errors[at('category_code')] = 'Choose a category.'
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
    if (line.receipt.trim().length > 100) {
      errors[at('receipt_reference')] = 'The receipt reference can be at most 100 characters.'
      ok = false
    }

    let amount: number | null = null
    let milesCenti: number | null = null
    if (category && isMileage(category)) {
      const miles = parseCenti(line.miles, 'miles')
      if (!miles.ok) {
        errors[at('miles_centi')] = miles.error
        ok = false
      } else if (miles.centi === 0) {
        errors[at('miles_centi')] = 'The miles must be more than zero.'
        ok = false
      } else if (category.mileage_rate_minor === null) {
        errors[at('miles_centi')] = 'This category has no mileage rate, so a mileage line cannot be priced.'
        ok = false
      } else {
        milesCenti = miles.centi
        amount = mileageAmountMinor(miles.centi, category.mileage_rate_minor)
      }
    } else if (category) {
      const parsed = parseMoney(line.amount, minorUnits)
      if (!parsed.ok) {
        errors[at('amount_minor')] = parsed.error
        ok = false
      } else if (parsed.minor === 0) {
        errors[at('amount_minor')] = 'The amount must be more than zero.'
        ok = false
      } else amount = parsed.minor
    }
    if (amount !== null && amount > MAX_MINOR) {
      errors[at('amount_minor')] = 'That amount is too large.'
      amount = null
      ok = false
    }

    const over = amount !== null && overLimit(amount, category)
    const justification = line.justification.trim()
    if (over && justification === '') {
      errors[at('justification')] = 'Enter a justification: this line is over the illustrative limit.'
      ok = false
    } else if (justification.length > 500) {
      errors[at('justification')] = 'The justification can be at most 500 characters.'
      ok = false
    }
    computed.push({ amountMinor: amount, over })
    if (amount !== null) total += amount
    if (!ok) allValid = false
    else {
      inputs.push({
        expense_date: line.date,
        category_code: line.category,
        description,
        ...(milesCenti !== null ? { miles_centi: milesCenti } : { amount_minor: amount as number }),
        ...(line.project !== '' ? { project_code: line.project } : {}),
        ...(line.costCentre !== '' ? { cost_centre_code: line.costCentre } : {}),
        ...(line.receipt.trim() !== '' ? { receipt_reference: line.receipt.trim() } : {}),
        ...(justification !== '' ? { justification } : {}),
      })
    }
  })
  if (Object.keys(errors).length > 0 || !allValid) return { errors, lines: computed, totalMinor: total, input: null }
  return { errors, lines: computed, totalMinor: total, input: { company_id: companyId, purpose, lines: inputs } }
}

/** Server error code -> the form field it belongs to. */
export const CLAIM_CODE_FIELDS: Record<string, string> = {
  justification_required: 'lines',
  no_linked_employee: 'purpose',
}
