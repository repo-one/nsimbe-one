import { isIsoDate } from '../../services/dates'
import { parseMoney } from '../../services/money'
import type { BudgetCategory, CertificateType, CostCategory, RetentionSchedule } from '../../types/projects'

/** Everything here is integer arithmetic on minor units or plain text: no floating point. */

export type Parsed<T> = { ok: true; value: T } | { ok: false; error: string }

/** The six categories of a budget or forecast, in the order the screens show them. Contingency exists there only. */
export const BUDGET_CATEGORY_ORDER: BudgetCategory[] = ['materials', 'subcontract', 'labour', 'plant_and_preliminaries', 'other', 'contingency']
/** The five categories an actual cost, a take-on or a commitment can fall in. */
export const COST_CATEGORY_ORDER: CostCategory[] = ['materials', 'subcontract', 'labour', 'plant_and_preliminaries', 'other']

export const CATEGORY_LABEL: Record<BudgetCategory, string> = {
  materials: 'Materials',
  subcontract: 'Subcontract',
  labour: 'Labour',
  plant_and_preliminaries: 'Plant and preliminaries',
  other: 'Other',
  contingency: 'Contingency',
}

/** A non-negative amount, empty text meaning 0. */
export function parseOptionalAmount(text: string, minorUnits: number): Parsed<number> {
  if (text.trim() === '') return { ok: true, value: 0 }
  const result = parseMoney(text, minorUnits)
  return result.ok ? { ok: true, value: result.minor } : { ok: false, error: result.error }
}

/** A signed amount ("-12,500.00" is a decrease), empty text meaning 0. */
export function parseSignedAmount(text: string, minorUnits: number): Parsed<number> {
  const raw = text.trim()
  if (raw === '') return { ok: true, value: 0 }
  const negative = raw.startsWith('-')
  const result = parseMoney(negative ? raw.slice(1).trim() : raw, minorUnits)
  if (!result.ok) return { ok: false, error: result.error }
  return { ok: true, value: negative && result.minor !== 0 ? -result.minor : result.minor }
}

export type CategoryDrafts = Partial<Record<BudgetCategory, string>>

export interface ParsedCategories<C extends BudgetCategory> {
  /** Every category typed, in order (a typed 0 is kept). */
  lines: { category: C; amount_minor: number }[]
  errors: Partial<Record<C, string>>
  /** Sum of the amounts that parse, minor units. */
  totalMinor: number
}

/** The typed category amounts as lines, with a message for each box that does not parse. */
export function parseCategoryDrafts<C extends BudgetCategory>(drafts: CategoryDrafts, categories: readonly C[], minorUnits: number): ParsedCategories<C> {
  const lines: { category: C; amount_minor: number }[] = []
  const errors: Partial<Record<C, string>> = {}
  let totalMinor = 0
  for (const category of categories) {
    const text = drafts[category] ?? ''
    if (text.trim() === '') continue
    const parsed = parseOptionalAmount(text, minorUnits)
    if (!parsed.ok) errors[category] = parsed.error
    else {
      lines.push({ category, amount_minor: parsed.value })
      totalMinor += parsed.value
    }
  }
  return { lines, errors, totalMinor }
}

/** "Over budget by £x" / "Under budget by £x" / "On budget": a positive variance (EAC - budget) is over, never shown by colour alone. */
export function varianceWords(minor: number, text: (minor: number) => string): string {
  if (minor === 0) return 'On budget'
  return minor > 0 ? `Over budget by ${text(minor)}` : `Under budget by ${text(-minor)}`
}

/** A signed revenue or cost change in words. */
export function changeWords(minor: number, text: (minor: number) => string, noun: 'revenue' | 'cost'): string {
  if (minor === 0) return `No ${noun} change`
  return minor > 0 ? `${noun === 'revenue' ? 'Revenue' : 'Cost'} increase of ${text(minor)}` : `${noun === 'revenue' ? 'Revenue' : 'Cost'} decrease of ${text(-minor)}`
}

/** The contract position in words: earned - billed, above 0 is a contract asset. */
export function positionWords(minor: number, text: (minor: number) => string): string {
  if (minor === 0) return 'Balanced: billed equals earned revenue'
  return minor > 0 ? `Contract asset (under-billed, work in progress) of ${text(minor)}` : `Contract liability (over-billed) of ${text(-minor)}`
}

// ---- Forms ---------------------------------------------------------------------------------------------------------

export interface VariationDraft {
  description: string
  revenue: string
  cost: string
  effectiveOn: string
}

export interface VariationCheck {
  errors: Record<string, string>
  revenueMinor: number
  costMinor: number
}

export function checkVariation(draft: VariationDraft, minorUnits: number): VariationCheck {
  const errors: Record<string, string> = {}
  if (draft.description.trim() === '') errors.description = 'Enter what the variation changes.'
  else if (draft.description.trim().length > 300) errors.description = 'Use at most 300 characters.'
  const revenue = parseSignedAmount(draft.revenue, minorUnits)
  const cost = parseSignedAmount(draft.cost, minorUnits)
  if (!revenue.ok) errors.revenue = revenue.error
  if (!cost.ok) errors.cost = cost.error
  if (revenue.ok && cost.ok && revenue.value === 0 && cost.value === 0) errors.revenue = 'Enter a revenue change or a cost change: they cannot both be 0.'
  if (!isIsoDate(draft.effectiveOn)) errors.effective = 'Enter the date the variation takes effect.'
  return { errors, revenueMinor: revenue.ok ? revenue.value : 0, costMinor: cost.ok ? cost.value : 0 }
}

export interface ReleaseDraft {
  certificateType: CertificateType | ''
  certificateNumber: string
  certificateDate: string
  invoiceNumber: string
}

/** Day 3 `INV` manual numbers, at most 30 characters (the API's limit). The server has the last word. */
export function checkRelease(draft: ReleaseDraft): Record<string, string> {
  const errors: Record<string, string> = {}
  if (draft.certificateType === '') errors.type = 'Choose the certificate.'
  if (draft.certificateNumber.trim() === '') errors.number = 'Enter the certificate number.'
  else if (draft.certificateNumber.trim().length > 50) errors.number = 'Use at most 50 characters.'
  if (!isIsoDate(draft.certificateDate)) errors.date = 'Enter the certificate date: it is also the release invoice date.'
  if (draft.invoiceNumber.trim() === '') errors.invoice = 'Enter the release invoice number.'
  else if (draft.invoiceNumber.trim().length > 30) errors.invoice = 'Use at most 30 characters.'
  return errors
}

/**
 * The amount the server's schedule gives for a certificate: tranche 1, or tranche 2. A final certificate prepared while
 * tranche 1 is still unreleased releases all that is held. No arithmetic here: every figure is the server's.
 */
export function previewMinor(schedule: RetentionSchedule, type: CertificateType): number {
  const tranche = schedule.tranches.find((entry) => entry.certificate_type === type)
  const firstPending = schedule.tranches.some((entry) => entry.certificate_type === 'practical_completion' && entry.status !== 'released')
  if (type === 'making_good_defects' && firstPending) return schedule.held_minor
  return tranche ? tranche.amount_minor : 0
}

// ---- Contract retention terms (AC2) ---------------------------------------------------------------------------------

/** "5", "2.5", "5.00" -> "5.00": a retention rate from 0 to 20, at most 2 decimal places, as the 2 dp text the API stores. */
export function parseRetentionRate(text: string): Parsed<string> {
  const raw = text.trim()
  if (raw === '') return { ok: false, error: 'Enter the retention rate (0 if none).' }
  if (!/^[0-9]+(\.[0-9]+)?$/.test(raw)) return { ok: false, error: 'Enter digits only, for example 5.00.' }
  const [whole = '0', fraction = ''] = raw.split('.')
  if (fraction.length > 2) return { ok: false, error: 'Use at most 2 decimal places.' }
  const centi = Number(whole) * 100 + Number(fraction.padEnd(2, '0'))
  if (centi > 2000) return { ok: false, error: 'The retention rate cannot be more than 20.00%.' }
  return { ok: true, value: `${Number(whole)}.${fraction.padEnd(2, '0')}` }
}

/** The share of retention released on practical completion: above 0 and below 100, 2 decimal places, as 2 dp text. */
export function parseReleaseShare(text: string): Parsed<string> {
  const raw = text.trim()
  if (raw === '') return { ok: false, error: 'Enter the share released on practical completion.' }
  if (!/^[0-9]+(\.[0-9]+)?$/.test(raw)) return { ok: false, error: 'Enter digits only, for example 50.00.' }
  const [whole = '0', fraction = ''] = raw.split('.')
  if (fraction.length > 2) return { ok: false, error: 'Use at most 2 decimal places.' }
  const centi = Number(whole) * 100 + Number(fraction.padEnd(2, '0'))
  if (centi <= 0 || centi >= 10000) return { ok: false, error: 'The share must be above 0 and below 100.' }
  return { ok: true, value: `${Number(whole)}.${fraction.padEnd(2, '0')}` }
}

/** Whole months from 0 to 60. */
export function parseDefectsMonths(text: string): Parsed<number> {
  const raw = text.trim()
  if (raw === '') return { ok: false, error: 'Enter the defects period in months (0 if none).' }
  if (!/^[0-9]+$/.test(raw)) return { ok: false, error: 'Enter a whole number of months.' }
  const months = Number(raw)
  if (months > 60) return { ok: false, error: 'The defects period cannot be more than 60 months.' }
  return { ok: true, value: months }
}
