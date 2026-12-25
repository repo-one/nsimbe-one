import { isIsoDate } from '../../services/dates'
import { centiToInputText, hoursValueMinor, parseCenti } from '../../services/quantity'
import type { AssignmentSummary, TimesheetApproveInput, TimesheetInput, TimesheetLine } from '../../types/ap'
import type { FieldErrors } from '../documents/formState'

/** The most hours one weekly line can carry (168 = 24 x 7). */
export const MAX_WEEK_CENTI = 16800

export interface ApprovalLineResult {
  id: number
  weekStart: string
  submittedCenti: number
  /** Hours approved as typed, or null when the text is not valid. */
  approvedCenti: number | null
  /** submitted - approved (null while the approved hours are not valid). */
  disputedCenti: number | null
  error: string | null
}

export interface ApprovalResult {
  lines: ApprovalLineResult[]
  submittedCenti: number
  approvedCenti: number
  disputedCenti: number
  /** Approved hours x hourly rate: the only value that may reach the ledger. */
  payableMinor: number
  /** Disputed hours x hourly rate: shown, never payable. */
  disputedValueMinor: number
  submittedValueMinor: number
  /** True when at least one line has disputed hours (a dispute reason is then required). */
  hasDispute: boolean
  errors: FieldErrors
  input: TimesheetApproveInput | null
}

/**
 * Approval maths for a timesheet: per line disputed = submitted - approved (0 <= approved <= submitted); payable =
 * approved hours x the assignment rate, HALF_UP to the minor unit; disputed value likewise. A reason of 3 to 500
 * characters is required whenever any hours are disputed.
 */
export function computeApproval(
  lines: Pick<TimesheetLine, 'id' | 'week_start' | 'hours_centi'>[],
  approvedText: Record<number, string>,
  hourlyRateMinor: number,
  reason: string,
): ApprovalResult {
  const errors: FieldErrors = {}
  const results: ApprovalLineResult[] = lines.map((line) => {
    const text = approvedText[line.id] ?? centiToInputText(line.hours_centi)
    const parsed = parseCenti(text, 'approved hours')
    let error: string | null = null
    let approvedCenti: number | null = null
    if (!parsed.ok) error = parsed.error
    else if (parsed.centi > line.hours_centi) error = `Approved hours cannot be more than the ${centiToInputText(line.hours_centi)} submitted.`
    else approvedCenti = parsed.centi
    if (error) errors[`line.${line.id}`] = error
    return {
      id: line.id,
      weekStart: line.week_start,
      submittedCenti: line.hours_centi,
      approvedCenti,
      disputedCenti: approvedCenti === null ? null : line.hours_centi - approvedCenti,
      error,
    }
  })
  const submittedCenti = results.reduce((sum, line) => sum + line.submittedCenti, 0)
  const approvedCenti = results.reduce((sum, line) => sum + (line.approvedCenti ?? 0), 0)
  const disputedCenti = results.reduce((sum, line) => sum + (line.disputedCenti ?? 0), 0)
  const hasDispute = results.some((line) => (line.disputedCenti ?? 0) > 0)
  const trimmed = reason.trim()
  if (hasDispute) {
    if (trimmed === '') errors.reason = 'Give the reason the hours are disputed.'
    else if (trimmed.length < 5) errors.reason = 'Give a reason of at least 5 characters.'
    else if (trimmed.length > 500) errors.reason = 'The reason can be at most 500 characters.'
  }
  // All hours disputed is a rejection, not an approval (the reject action carries its own reason).
  if (results.every((line) => line.approvedCenti === 0)) errors.approved = 'Nothing approved: reject the timesheet instead.'
  const valid = Object.keys(errors).length === 0
  return {
    lines: results,
    submittedCenti,
    approvedCenti,
    disputedCenti,
    payableMinor: hoursValueMinor(approvedCenti, hourlyRateMinor),
    disputedValueMinor: hoursValueMinor(disputedCenti, hourlyRateMinor),
    submittedValueMinor: hoursValueMinor(submittedCenti, hourlyRateMinor),
    hasDispute,
    errors,
    input: valid
      ? {
          lines: results.map((line) => ({ line_id: line.id, hours_approved: centiToInputText(line.approvedCenti ?? 0) })),
          ...(hasDispute ? { dispute_reason: trimmed } : {}),
        }
      : null,
  }
}

export interface TimesheetLineForm {
  key: string
  weekStart: string
  hours: string
}

export interface TimesheetFormState {
  assignmentId: string
  periodStart: string
  periodEnd: string
  submittedDate: string
  number: string
  lines: TimesheetLineForm[]
}

let counter = 0
export const newWeek = (weekStart = ''): TimesheetLineForm => ({ key: `week-${++counter}`, weekStart, hours: '' })
export const emptyTimesheetForm = (assignmentId = ''): TimesheetFormState => ({ assignmentId, periodStart: '', periodEnd: '', submittedDate: '', number: '', lines: [newWeek()] })

export interface TimesheetValidation {
  errors: FieldErrors
  totalCenti: number
  /** Hours x rate for the lines that are valid so far. */
  valueMinor: number
  input: TimesheetInput | null
}

export function validateTimesheet(form: TimesheetFormState, assignment: Pick<AssignmentSummary, 'start_date' | 'end_date' | 'hourly_rate_minor'> | null, companyId: number): TimesheetValidation {
  const errors: FieldErrors = {}
  if (form.assignmentId === '' || !assignment) errors.assignment_id = 'Choose the assignment.'
  if (form.periodStart === '') errors.period_start = 'Enter the first day of the period.'
  else if (!isIsoDate(form.periodStart)) errors.period_start = 'Enter a valid date.'
  if (form.periodEnd === '') errors.period_end = 'Enter the last day of the period.'
  else if (!isIsoDate(form.periodEnd)) errors.period_end = 'Enter a valid date.'
  if (isIsoDate(form.periodStart) && isIsoDate(form.periodEnd) && form.periodEnd < form.periodStart) errors.period_end = 'The period cannot end before it starts.'
  if (assignment && isIsoDate(form.periodStart) && form.periodStart < assignment.start_date) errors.period_start = `The assignment starts on ${assignment.start_date}.`
  if (assignment && isIsoDate(form.periodEnd) && form.periodEnd > assignment.end_date) errors.period_end = `The assignment ends on ${assignment.end_date}.`
  if (form.submittedDate === '') errors.submitted_date = 'Enter the date the contractor submitted it.'
  else if (!isIsoDate(form.submittedDate)) errors.submitted_date = 'Enter a valid date.'
  if (form.number.trim().length > 50) errors.number = 'The number can be at most 50 characters.'
  if (form.lines.length === 0) errors.lines = 'Add at least one week.'

  const seen = new Set<string>()
  let total = 0
  const lineInputs: { week_start: string; hours: string }[] = []
  form.lines.forEach((line, index) => {
    const at = (key: string) => `lines.${index}.${key}`
    let ok = true
    if (line.weekStart === '') {
      errors[at('week_start')] = 'Enter the first day of the week.'
      ok = false
    } else if (!isIsoDate(line.weekStart)) {
      errors[at('week_start')] = 'Enter a valid date.'
      ok = false
    } else if (seen.has(line.weekStart)) {
      errors[at('week_start')] = 'This week is already on the timesheet.'
      ok = false
    } else seen.add(line.weekStart)
    const hours = parseCenti(line.hours, 'hours')
    if (!hours.ok) {
      errors[at('hours')] = hours.error
      ok = false
    } else if (hours.centi === 0) {
      errors[at('hours')] = 'The hours must be more than zero.'
      ok = false
    } else if (hours.centi > MAX_WEEK_CENTI) {
      errors[at('hours')] = 'A week cannot have more than 168 hours.'
      ok = false
    }
    if (ok && hours.ok) {
      total += hours.centi
      lineInputs.push({ week_start: line.weekStart, hours: centiToInputText(hours.centi) })
    }
  })
  const valueMinor = hoursValueMinor(total, assignment?.hourly_rate_minor ?? 0)
  if (Object.keys(errors).length > 0 || !assignment) return { errors, totalCenti: total, valueMinor, input: null }
  return {
    errors,
    totalCenti: total,
    valueMinor,
    input: {
      company_id: companyId,
      assignment_id: Number(form.assignmentId),
      period_start: form.periodStart,
      period_end: form.periodEnd,
      submitted_date: form.submittedDate,
      ...(form.number.trim() !== '' ? { number: form.number.trim() } : {}),
      lines: lineInputs,
    },
  }
}

export const TIMESHEET_CODE_FIELDS: Record<string, string> = {
  overlapping_timesheet: 'period_start',
  invalid_dates: 'period_start',
  invalid_date: 'period_start',
  duplicate_week: 'lines',
  assignment_ended: 'assignment_id',
  unknown_assignment: 'assignment_id',
  number_in_use: 'number',
  invalid_number: 'number',
  invalid_hours: 'lines',
}
