import type { SupplierInput, SupplierType, Supplier } from '../../types/ap'
import type { FieldErrors } from '../documents/formState'

export const SUPPLIER_TYPES: SupplierType[] = ['materials', 'subcontractor', 'plant', 'services', 'utilities', 'other']

export interface SupplierFormState {
  code: string
  name: string
  country_code: string
  currency_code: string
  payment_terms_days: string
  supplier_type: SupplierType
  is_active: boolean
}

export function emptySupplierForm(company: { country_code: string; functional_currency: { code: string } }): SupplierFormState {
  return {
    code: '',
    name: '',
    country_code: company.country_code,
    currency_code: company.functional_currency.code,
    payment_terms_days: '30',
    supplier_type: 'materials',
    is_active: true,
  }
}

export function supplierFormFrom(supplier: Supplier): SupplierFormState {
  return {
    code: supplier.code,
    name: supplier.name,
    country_code: supplier.country_code,
    currency_code: supplier.currency_code,
    payment_terms_days: String(supplier.payment_terms_days),
    supplier_type: supplier.supplier_type,
    is_active: supplier.is_active,
  }
}

/** Client-side checks that mirror the API's limits, so most mistakes are caught before anything is sent. */
export function validateSupplier(form: SupplierFormState): { errors: FieldErrors; input: Omit<SupplierInput, 'company_id'> | null } {
  const errors: FieldErrors = {}
  const code = form.code.trim().toUpperCase()
  if (code === '') errors.code = 'Enter the supplier code.'
  else if (!/^SUP-[A-Z]{2}-[A-Z0-9]{2,12}$/.test(code)) errors.code = 'Use the form SUP-GB-STEEL: SUP, a 2-letter country, then 2 to 12 letters or digits.'
  const name = form.name.trim()
  if (name === '') errors.name = 'Enter the supplier name.'
  else if (name.length > 200) errors.name = 'The name can be at most 200 characters.'
  const country = form.country_code.trim().toUpperCase()
  if (!/^[A-Z]{2}$/.test(country)) errors.country_code = 'Enter the 2-letter country code, for example GB.'
  if (form.currency_code === '') errors.currency_code = 'Choose the currency this supplier invoices in.'
  const terms = form.payment_terms_days.trim()
  if (!/^[0-9]+$/.test(terms)) errors.payment_terms_days = 'Enter whole days, for example 30.'
  else if (Number(terms) > 180) errors.payment_terms_days = 'Payment terms can be at most 180 days.'
  if (Object.keys(errors).length > 0) return { errors, input: null }
  return {
    errors,
    input: {
      code,
      name,
      country_code: country,
      currency_code: form.currency_code,
      payment_terms_days: Number(terms),
      supplier_type: form.supplier_type,
      is_active: form.is_active,
    },
  }
}

/** Server error codes that belong to a field of the supplier form. */
export const SUPPLIER_CODE_FIELDS: Record<string, string> = {
  code_in_use: 'code',
  duplicate_code: 'code',
  code_immutable: 'code',
  duplicate_name: 'name',
  invalid_country: 'country_code',
  unknown_currency: 'currency_code',
  inactive_currency: 'currency_code',
  currency_locked: 'currency_code',
}
