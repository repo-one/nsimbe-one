import { minorToInputText, parseMoney } from '../../services/money'
import type { Customer, CustomerInput } from '../../types/ar'
import type { FieldErrors } from '../documents/formState'

export interface CustomerFormState {
  code: string
  name: string
  country_code: string
  currency_code: string
  payment_terms_days: string
  /** Credit limit as typed, in the customer's currency; blank = no limit. */
  credit_limit: string
  is_active: boolean
}

export function emptyCustomerForm(company: { country_code: string; functional_currency: { code: string } }): CustomerFormState {
  return {
    code: '',
    name: '',
    country_code: company.country_code,
    currency_code: company.functional_currency.code,
    payment_terms_days: '30',
    credit_limit: '',
    is_active: true,
  }
}

export function customerFormFrom(customer: Customer, minorUnits: number): CustomerFormState {
  return {
    code: customer.code,
    name: customer.name,
    country_code: customer.country_code,
    currency_code: customer.currency_code,
    payment_terms_days: String(customer.payment_terms_days),
    credit_limit: customer.credit_limit_minor === null ? '' : minorToInputText(customer.credit_limit_minor, minorUnits),
    is_active: customer.is_active,
  }
}

/** Client-side checks that mirror the API's limits. `hadLimit` is true when the saved customer already has a credit limit. */
export function validateCustomer(
  form: CustomerFormState,
  minorUnits: number,
  hadLimit = false,
): { errors: FieldErrors; input: Omit<CustomerInput, 'company_id'> | null } {
  const errors: FieldErrors = {}
  const code = form.code.trim().toUpperCase()
  if (code === '') errors.code = 'Enter the customer code.'
  else if (!/^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$/.test(code)) errors.code = 'Use the form CUS-GB-THAMES: CUS, a 2-letter country, then 2 to 12 letters or digits.'
  const name = form.name.trim()
  if (name === '') errors.name = 'Enter the customer name.'
  else if (name.length > 200) errors.name = 'The name can be at most 200 characters.'
  const country = form.country_code.trim().toUpperCase()
  if (!/^[A-Z]{2}$/.test(country)) errors.country_code = 'Enter the 2-letter country code, for example GB.'
  if (form.currency_code === '') errors.currency_code = 'Choose the currency this customer is invoiced in.'
  const terms = form.payment_terms_days.trim()
  if (!/^[0-9]+$/.test(terms)) errors.payment_terms_days = 'Enter whole days, for example 30.'
  else if (Number(terms) > 180) errors.payment_terms_days = 'Payment terms can be at most 180 days.'
  let limit: number | undefined
  if (form.credit_limit.trim() !== '') {
    const parsed = parseMoney(form.credit_limit, minorUnits)
    if (!parsed.ok) errors.credit_limit_minor = parsed.error
    else limit = parsed.minor
  } else if (hadLimit) {
    errors.credit_limit_minor = 'A credit limit that is already set cannot be removed here. Enter the new limit.'
  }
  if (Object.keys(errors).length > 0) return { errors, input: null }
  return {
    errors,
    input: {
      code,
      name,
      country_code: country,
      currency_code: form.currency_code,
      payment_terms_days: Number(terms),
      ...(limit !== undefined ? { credit_limit_minor: limit } : {}),
      is_active: form.is_active,
    },
  }
}

/** Server error codes that belong to a field of the customer form. */
export const CUSTOMER_CODE_FIELDS: Record<string, string> = {
  code_in_use: 'code',
  duplicate_code: 'code',
  code_immutable: 'code',
  name_in_use: 'name',
  duplicate_name: 'name',
  invalid_country: 'country_code',
  unknown_currency: 'currency_code',
  inactive_currency: 'currency_code',
  currency_locked: 'currency_code',
}
