import { isIsoDate } from '../../services/dates'
import { parseMoney } from '../../services/money'
import type { AssignmentInput, Contractor, ContractorInput, EngagementType } from '../../types/ap'
import type { FieldErrors } from '../documents/formState'

export const ENGAGEMENT_TYPES: EngagementType[] = ['limited_company', 'umbrella', 'sole_trader']

export interface ContractorFormState {
  code: string
  name: string
  contact_name: string
  engagement_type: EngagementType
  currency_code: string
  payment_terms_days: string
  is_active: boolean
}

export function emptyContractorForm(company: { functional_currency: { code: string } }): ContractorFormState {
  return { code: '', name: '', contact_name: '', engagement_type: 'limited_company', currency_code: company.functional_currency.code, payment_terms_days: '30', is_active: true }
}

export function contractorFormFrom(contractor: Contractor): ContractorFormState {
  return {
    code: contractor.code,
    name: contractor.name,
    contact_name: contractor.contact_name ?? '',
    engagement_type: contractor.engagement_type,
    currency_code: contractor.currency_code,
    payment_terms_days: String(contractor.payment_terms_days),
    is_active: contractor.is_active,
  }
}

export function validateContractor(form: ContractorFormState): { errors: FieldErrors; input: Omit<ContractorInput, 'company_id'> | null } {
  const errors: FieldErrors = {}
  const code = form.code.trim().toUpperCase()
  if (code === '') errors.code = 'Enter the contractor code.'
  else if (!/^CON-[A-Z]{2}-[A-Z0-9]{2,12}$/.test(code)) errors.code = 'Use the form CON-UK-OKAFOR: CON, a 2-letter country, then 2 to 12 letters or digits.'
  const name = form.name.trim()
  if (name === '') errors.name = 'Enter the contractor name.'
  else if (name.length > 200) errors.name = 'The name can be at most 200 characters.'
  if (form.contact_name.trim().length > 100) errors.contact_name = 'The contact name can be at most 100 characters.'
  if (form.currency_code === '') errors.currency_code = 'Choose the currency this contractor is paid in.'
  const terms = form.payment_terms_days.trim()
  if (!/^[0-9]+$/.test(terms)) errors.payment_terms_days = 'Enter whole days, for example 30.'
  else if (Number(terms) > 180) errors.payment_terms_days = 'Payment terms can be at most 180 days.'
  if (Object.keys(errors).length > 0) return { errors, input: null }
  return {
    errors,
    input: {
      code,
      name,
      ...(form.contact_name.trim() !== '' ? { contact_name: form.contact_name.trim() } : {}),
      engagement_type: form.engagement_type,
      currency_code: form.currency_code,
      payment_terms_days: Number(terms),
      is_active: form.is_active,
    },
  }
}

export const CONTRACTOR_CODE_FIELDS: Record<string, string> = {
  code_in_use: 'code',
  duplicate_code: 'code',
  code_immutable: 'code',
  duplicate_name: 'name',
  invalid_engagement_type: 'engagement_type',
  unknown_currency: 'currency_code',
  inactive_currency: 'currency_code',
  currency_locked: 'currency_code',
}

export interface AssignmentFormState {
  contractorCode: string
  projectCode: string
  description: string
  startDate: string
  endDate: string
  rate: string
  approver: string
  number: string
}

export function emptyAssignmentForm(contractorCode = ''): AssignmentFormState {
  return { contractorCode, projectCode: '', description: '', startDate: '', endDate: '', rate: '', approver: '', number: '' }
}

export function validateAssignment(form: AssignmentFormState, minorUnits: number, companyId: number): { errors: FieldErrors; input: AssignmentInput | null } {
  const errors: FieldErrors = {}
  if (form.contractorCode === '') errors.contractor_code = 'Choose the contractor.'
  if (form.projectCode === '') errors.project_code = 'Choose the project.'
  const description = form.description.trim()
  if (description === '') errors.description = 'Describe the work.'
  else if (description.length > 200) errors.description = 'The description can be at most 200 characters.'
  if (form.startDate === '') errors.start_date = 'Enter the start date.'
  else if (!isIsoDate(form.startDate)) errors.start_date = 'Enter a valid date.'
  if (form.endDate === '') errors.end_date = 'Enter the end date.'
  else if (!isIsoDate(form.endDate)) errors.end_date = 'Enter a valid date.'
  else if (isIsoDate(form.startDate) && form.endDate < form.startDate) errors.end_date = 'The end date cannot be before the start date.'
  let rateMinor = 0
  const rate = parseMoney(form.rate, minorUnits)
  if (!rate.ok) errors.hourly_rate_minor = rate.error
  else if (rate.minor === 0) errors.hourly_rate_minor = 'The hourly rate must be more than zero.'
  else rateMinor = rate.minor
  const approver = form.approver.trim()
  if (approver === '') errors.approver_username = "Enter the approver's username."
  else if (approver.length > 100) errors.approver_username = 'The username can be at most 100 characters.'
  const number = form.number.trim().toUpperCase()
  if (number !== '' && !/^ASG-[A-Z]{2}-[0-9]{4}-[0-9]{1,8}$/.test(number)) errors.assignment_number = 'Use the form ASG-UK-2026-031, or leave it blank.'
  if (Object.keys(errors).length > 0) return { errors, input: null }
  return {
    errors,
    input: {
      company_id: companyId,
      contractor_code: form.contractorCode,
      project_code: form.projectCode,
      description,
      start_date: form.startDate,
      end_date: form.endDate,
      hourly_rate_minor: rateMinor,
      approver_username: approver,
      ...(number !== '' ? { assignment_number: number } : {}),
    },
  }
}

export const ASSIGNMENT_CODE_FIELDS: Record<string, string> = {
  unknown_contractor: 'contractor_code',
  contractor_inactive: 'contractor_code',
  unknown_project: 'project_code',
  project_wrong_company: 'project_code',
  unknown_approver: 'approver_username',
  invalid_dates: 'end_date',
  number_in_use: 'assignment_number',
  invalid_number: 'assignment_number',
}
