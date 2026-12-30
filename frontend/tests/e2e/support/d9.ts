import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, type Locator, type Page } from '@playwright/test'
import { apiAs, companyIdOf, type UserApi } from './d4'
import { barH, hClosingTb, journalSpec, type ExpectedTb } from './d8'
import { apiLogin, settled } from './helpers'
import { runDir } from './paths'
import { loadScenarioContract, loadScenarioD } from './scenarios'

/**
 * Day 9 support (docs/architecture/day-09-plan.md): the readers of scenario H's close block (`inputs.close_controls`, `inputs.close_sequence`,
 * `inputs.eur_bank_statement_*`, `expected.close_attempts`, `expected.figures`), the measured values each close control must show at each attempt
 * (derived from the YAML and from Day 8's helpers, never typed), the page and API shapes of Audit and Controls, and the demo actors.
 * Every figure, control id, name, condition, account and date is read from the YAML (converted to JSON by global setup) at run time.
 */

export interface CloseControlYaml {
  id: string
  control: string
  pass_condition: string
}
interface BarHClose {
  entity: string
  inputs: {
    period: { financial_year: string; period: string; start: string; end: string }
    eur_bank_statement_closing_eur_minor: number
    eur_bank_statement_account: string
    eur_bank_statement_date: string
    close_controls: CloseControlYaml[]
    close_sequence: { before_attempt_1: { posted: string[]; proposed_not_posted: string[]; not_yet_created: string[] }; between_attempt_1_and_2: string[]; after_attempt_2: string }
  }
  expected: {
    close_attempts: { attempt_1: { result: string; failing_controls: string[] }; attempt_2: { result: string; period_status: string } }
    figures: { figure: string; value: string; minor: number | null }[]
  }
}

export const closeH = (): BarHClose => JSON.parse(readFileSync(path.join(runDir(), 'bar-H.json'), 'utf8')) as BarHClose
export const closeControls = (): CloseControlYaml[] => closeH().inputs.close_controls

/** The four-digit account a close control names in its own text (CC2 -> 1010, CC3 -> 1020, CC4 -> 2100, CC5 -> 1100, CC8 -> 2900). */
export function controlAccount(id: string): string {
  const control = closeControls().find((candidate) => candidate.id === id)
  const match = control ? /\b(\d{4})\b/.exec(`${control.control} ${control.pass_condition}`) : null
  if (!match?.[1]) throw new Error(`The YAML close control ${id} names no account`)
  return match[1]
}

/** Demo actors of Day 9 (plan D6 and the Day 9 permissions): names only, the password is per run. */
export const D9_USERS = {
  closer: 'richard.ashworth', // FC: attempts the close; approves H-J5; tests and signs off controls
  eJ1Preparer: 'harriet.lowe', // Treasury Analyst: prepared E-J1 (Day 5)
  eJ1Approver: 'alison.crowther', // FD: approves E-J1
  hJ5Preparer: 'james.holloway', // FM: prepares H-J5, tests a control
  hJ5Approver: 'richard.ashworth', // FC: approves H-J5
  auditor: 'samuel.fenwick', // AUDITOR: raises and closes findings
  auditorTwo: 'victoria.lane', // AUDITOR
  sysAdmin: 'daniel.pryor', // SYS_ADMIN: backups
  hr: 'lauren.nicholls', // HR_PAYROLL: compliance completion
  groupFd: 'nicholas.ashdown',
  apOfficer: 'sophie.hartley', // AP: no Day 9 permission
  pm: 'michael.brennan', // PM: no Day 9 permission
  fd: 'alison.crowther',
  fm: 'james.holloway',
  preparer: 'hannah.doyle', // Project Accountant: prepares manual journals
} as const

export const baseUrlOf = (testInfo: { project: { use: { baseURL?: string } } }): string => testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174'

// ---- Shapes of what the API returns ---------------------------------------------------------------------------------------------------

export interface ApiPeriod { id: number; name: string; start_date: string; end_date: string; status: string; closed_at?: string | null }
export interface ApiControlOutcome { code: string; name: string; pass_condition: string | null; passed: boolean; status: string; measured: Record<string, unknown>; message: string | null }
export interface ApiAttempt { id: number; attempt_number: number; result: string; failing_controls: string[]; attempted_by: { id: number; full_name: string }; controls: ApiControlOutcome[] }
export interface ApiClosePage {
  period: ApiPeriod & { closed_at: string | null }
  evaluation: { passed: boolean; failing_controls: string[]; controls: ApiControlOutcome[] }
  attempts: ApiAttempt[]
  signoffs: { id: number; action: string; close_attempt_id: number | null; by: { full_name: string }; at: string }[]
  closed_by: { full_name: string } | null
  allowed_actions: string[]
}
export interface ApiAuditRow { id: number; occurred_at: string; actor: { id: number; full_name: string } | null; action: string; entity_type: string; entity_id: string | null; detail: Record<string, unknown> | null }

export async function periodContaining(api: UserApi, companyId: number, isoDate: string): Promise<ApiPeriod> {
  const periods = await api.get<ApiPeriod[]>(`/financial-periods?company_id=${companyId}`)
  const found = periods.find((period) => period.start_date <= isoDate && isoDate <= period.end_date)
  if (!found) throw new Error(`No financial period contains ${isoDate}`)
  return found
}

/** The first day after the H period (for the November period the one-time Day 9 actions work in). */
export function dayAfterHPeriod(): string {
  const [year, month, day] = closeH().inputs.period.end.split('-').map(Number)
  return new Date(Date.UTC(year ?? 0, (month ?? 1) - 1, (day ?? 1) + 1)).toISOString().slice(0, 10)
}

export const closePageOf = (api: UserApi, companyId: number, periodId: number): Promise<ApiClosePage> => api.get<ApiClosePage>(`/period-close?company_id=${companyId}&period_id=${periodId}`)

/** The H period of MCUK as the API holds it, with the company id. */
export async function hPeriod(api: UserApi, entity: string): Promise<{ companyId: number; period: ApiPeriod }> {
  const companyId = await companyIdOf(api, entity)
  return { companyId, period: await periodContaining(api, companyId, closeH().inputs.period.end) }
}

/** Every audit row of one record (oldest first), as the entity trail returns it. */
export async function trailOf(api: UserApi, companyId: number, entityType: string, entityId: number | string): Promise<ApiAuditRow[]> {
  return (await api.get<{ items: ApiAuditRow[] }>(`/audit-trail?entity_type=${entityType}&entity_id=${entityId}&company_id=${companyId}`)).items
}

// ---- What each control must measure at each attempt (from the YAML) -----------------------------------------------------------------------

const netOfJournal = (id: string, account: string): number =>
  journalSpec(id)
    .lines.filter((line) => line.account === account)
    .reduce((sum, line) => sum + (line.side === 'Dr' ? 1 : -1) * line.functional_amount_minor, 0)

/** The ledger position of an account after the given attempt: H closing for 2, H closing less E-J1 and H-J5 for 1. */
export function netAtAttempt(account: string, attempt: 1 | 2): number {
  const closing = hClosingTb().net.get(account) ?? 0
  return attempt === 2 ? closing : closing - netOfJournal('E-J1', account) - netOfJournal('H-J5', account)
}

/** The trial balance totals at an attempt: Day 8's closing TB for attempt 2, that less E-J1 and H-J5 for attempt 1. */
export function tbTotalsAtAttempt(attempt: 1 | 2): { totalDr: number; totalCr: number } {
  if (attempt === 2) {
    const tb = hClosingTb()
    return { totalDr: tb.totalDr, totalCr: tb.totalCr }
  }
  let totalDr = 0
  let totalCr = 0
  const accounts = new Set([...hClosingTb().net.keys()])
  for (const account of accounts) {
    const net = netAtAttempt(account, 1)
    if (net > 0) totalDr += net
    else totalCr += -net
  }
  return { totalDr, totalCr }
}

/** D-J2's credit to the suspense account (scenario D), the amount CC8 must measure at attempt 1. */
export function suspenseCreditFromD(): number {
  const suspense = controlAccount('CC8')
  const d = loadScenarioD().expected.journals.find((journal) => journal.id === 'D-J2')
  const line = d?.lines.find((entry) => entry.account === suspense && entry.side === 'Cr')
  if (!line) throw new Error(`Scenario D's D-J2 has no credit line on ${suspense}`)
  return line.functional_amount_minor
}

/** K-J2's receipt on the EUR bank account: the one row of the synthetic EUR statement (amount and date from the YAML). */
export function kJ2Receipt(): { amountMinor: number; date: string; description: string } {
  const account = controlAccount('CC3')
  const journal = loadScenarioContract().expected.journals.find((entry) => entry.id === 'K-J2')
  const line = journal?.lines.find((entry) => entry.account === account)
  if (!journal || !line) throw new Error(`K-J2 has no line on ${account}`)
  return { amountMinor: line.txn_amount_minor, date: journal.gl_date, description: journal.description }
}

export interface MeasuredExpectation {
  /** Keys whose values are integer minor units (compared with the `data-minor` attribute) or plain text. */
  minor: Record<string, number>
  text: Record<string, string>
}

/**
 * The measured values the YAML fixes for each close control at an attempt (plan C2 and C5). Anything the YAML does not fix (the number of
 * journals checked, the reconciliation reference, the revaluation number) is checked against what the API says in the spec, not here.
 */
export function measuredExpectation(code: string, attempt: 1 | 2): MeasuredExpectation {
  const h = closeH()
  const empty: MeasuredExpectation = { minor: {}, text: {} }
  const account = ['CC2', 'CC3', 'CC4', 'CC5', 'CC8'].includes(code) ? controlAccount(code) : ''
  switch (code) {
    case 'CC1':
      return { minor: {}, text: { unbalanced_count: '0' } }
    case 'CC2':
      return { minor: { reconciled_ledger_minor: netAtAttempt(account, attempt), ledger_minor: netAtAttempt(account, attempt), unreconciled_difference_minor: 0 }, text: { gl_account: account, session_status: 'closed' } }
    case 'CC3':
      return {
        minor: { ledger_txn_minor: h.inputs.eur_bank_statement_closing_eur_minor, statement_closing_minor: h.inputs.eur_bank_statement_closing_eur_minor },
        text: { gl_account: account, statement_date: h.inputs.eur_bank_statement_date },
      }
    case 'CC4':
    case 'CC5':
      return { minor: { control_balance_minor: netAtAttempt(account, attempt), subledger_balance_minor: netAtAttempt(account, attempt), difference_minor: 0 }, text: { account } }
    case 'CC8':
      return { minor: { balance_minor: attempt === 1 ? -suspenseCreditFromD() : 0 }, text: { account } }
    case 'CC9': {
      const totals = tbTotalsAtAttempt(attempt)
      return { minor: { total_debit_minor: totals.totalDr, total_credit_minor: totals.totalCr }, text: {} }
    }
    default:
      return empty
  }
}

/** The measured values of one control in the API response, against the YAML expectation (minor units exact, text exact). */
export function expectMeasuredApi(outcome: ApiControlOutcome, attempt: 1 | 2, label: string): void {
  const expected = measuredExpectation(outcome.code, attempt)
  for (const [key, value] of Object.entries(expected.minor)) expect(outcome.measured[key], `${label}: ${outcome.code} ${key}`).toBe(value)
  for (const [key, value] of Object.entries(expected.text)) expect(String(outcome.measured[key]), `${label}: ${outcome.code} ${key}`).toBe(value)
}

/** The same values read from the on-screen card (`close-control-<ID>-measured-<key>`; amounts carry their integer in `data-minor`). */
export async function expectMeasuredOnScreen(scope: Page | Locator, testIdPrefix: string, code: string, attempt: 1 | 2, label: string): Promise<void> {
  const expected = measuredExpectation(code, attempt)
  for (const [key, value] of Object.entries(expected.minor)) {
    await expect(scope.getByTestId(`${testIdPrefix}-measured-${key}`), `${label}: ${code} ${key} on screen`).toHaveAttribute('data-minor', String(value))
  }
  for (const [key, value] of Object.entries(expected.text)) {
    await expect(scope.getByTestId(`${testIdPrefix}-measured-${key}`), `${label}: ${code} ${key} on screen`).toHaveText(value)
  }
}

// ---- Pages ------------------------------------------------------------------------------------------------------------------------------

/** Signs in through the API (cookie in the page's context) and opens a route; waits for its heading and for the page to settle. */
export async function visit(page: Page, user: string, route: string): Promise<void> {
  await apiLogin(page, user)
  await page.goto(route)
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
  await settled(page)
  await page.evaluate(() => document.fonts.ready)
}

export const auditRoute = (section: string, entity: string, extra = ''): string => `/audit/${section}?entity=${entity}${extra ? `&${extra}` : ''}`

/** A small text file for an evidence upload (the app accepts PDF, PNG, JPEG, CSV and TXT; this one is TXT). */
export function textEvidence(name: string, text: string): { name: string; mimeType: string; buffer: Buffer } {
  return { name, mimeType: 'text/plain', buffer: Buffer.from(text, 'utf8') }
}

/** "Oct 2026" style period name of a date, as the app names its periods. */
export function periodName(isoDate: string): string {
  const [year, month] = isoDate.split('-')
  return `${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][Number(month) - 1]} ${year}`
}

/** The two close rows of `expected.figures`, by figure name ("Close attempt 1", "Close attempt 2"). */
export function closeFigure(name: 'Close attempt 1' | 'Close attempt 2'): string {
  const row = closeH().expected.figures.find((figure) => figure.figure === name)
  if (!row) throw new Error(`The YAML figures hold no "${name}" row`)
  return row.value
}

/** The status the YAML expects of the period after attempt 2 ("Closed"), compared in the app's words. */
export const closedWord = (): string => closeH().expected.close_attempts.attempt_2.period_status

/** Failing controls in words as the page words them: "CC6 and CC8", "CC6, CC7 and CC8". */
export function codesText(codes: readonly string[]): string {
  if (codes.length <= 1) return codes.join('')
  return `${codes.slice(0, -1).join(', ')} and ${codes[codes.length - 1]}`
}

/** The MCUK posted journals dated in the H period and the whole journal list, counted through the API. */
export async function journalCounts(api: UserApi, companyId: number): Promise<{ all: number; posted: number }> {
  const heads = await api.get<{ status: string; gl_date: string }[]>(`/journals?company_id=${companyId}`)
  const { start, end } = closeH().inputs.period
  return { all: heads.length, posted: heads.filter((head) => head.status === 'posted' && head.gl_date >= start && head.gl_date <= end).length }
}

/** An API session as a user, with the company id of the entity, closed by the caller. */
export async function sessionOf(baseURL: string, user: string, entity: string): Promise<{ api: UserApi; companyId: number }> {
  const api = await apiAs(baseURL, user)
  return { api, companyId: await companyIdOf(api, entity) }
}

export const hClose = barH
export type { ExpectedTb }
export { apiAs, companyIdOf }
export type { UserApi }

/** The owner field is a list of people for a caller with access.read and a typed user id for any other (the finance manager): fill whichever it is. */
export async function setOwner(control: Locator, userId: number): Promise<void> {
  const tag = await control.evaluate((element) => element.tagName)
  if (tag === 'SELECT') await control.selectOption(String(userId))
  else await control.fill(String(userId))
}

/** Like `visit`, for a page the caller may not open: the restricted state replaces the page (and its heading), so that is what is awaited. */
export async function visitRestricted(page: Page, user: string, route: string): Promise<void> {
  await apiLogin(page, user)
  await page.goto(route)
  await expect(page.getByTestId('restricted-state').first()).toBeVisible()
  await settled(page)
}
