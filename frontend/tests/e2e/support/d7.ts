import { expect, type Locator, type Page } from '@playwright/test'
import { detailValue, hoursText, shownDate, type Formatter } from './d3'
import { apiAs, companyIdOf, settlementBank, type UserApi } from './d4'
import { apiGet } from './helpers'
import { journalOf, loadDay7Demo, loadScenarioB, loadScenarioG, type ScenarioJournal } from './scenarios'

/**
 * Day 7 support (docs/architecture/day-07-plan.md): the demo actors, the readers of scenarios G and B, and the checks of the
 * Payroll run screen shared by the bar journey (spec 23) and the screens spec (24). Every figure, identifier and date of G and B
 * is read from scenario-G.yaml and scenario-B.yaml at run time; the non-bar inputs (pay group, expense and requisition demos)
 * are demo choices the bar leaves open. Nothing bar-specific is typed here.
 */
export const barG = () => loadScenarioG()
export const barB = () => loadScenarioB()
export const demo7 = () => loadDay7Demo()

/** The Day 7 demo actors for MCUK (plan: "Demo actors (MCUK)"). */
export const D7_USERS = {
  hr: 'lauren.nicholls', // HR/Payroll Officer: prepares the payroll run
  controller: 'richard.ashworth', // FC: approves the run, adopts L5, approves the reimbursement batch
  claimant: 'callum.reid', // Employee: claims expenses
  lineManager: 'michael.brennan', // PM: manager-approves the claim
  financeManager: 'james.holloway', // FM: finance-approves the claim, approves the requisition
  apOfficer: 'sophie.hartley', // AP Officer: prepares the reimbursement batch
  requester: 'rachel.stanton', // PM: raises the requisition
  procurement: 'hannah.doyle', // Project Accountant: converts the requisition, reads the timesheet cost flow
  auditor: 'samuel.fenwick', // Auditor: reads everything, changes nothing
  groupFd: 'nicholas.ashdown',
  employee: 'maria.santos', // MPME employee: no payroll right
} as const

/**
 * Non-bar demo inputs of the expense and requisition walks (spec 24). They post in MCUK NOVEMBER 2026 on project MRD and are
 * reimbursed from BA-UK-GBP-02 (ledger 1011): nothing touches October, BTH, MIEG or MCUK 1010 (plan decision D4).
 */
export const DEMO_EXPENSES = {
  project: 'MRD',
  reimbursementBank: 'BA-UK-GBP-02',
  reimbursementLedger: '1011',
  paymentDate: '2026-11-26',
  /** Over the illustrative TRAVEL limit (per item), so a justification is required. */
  claim: {
    purpose: 'Site visit and client meeting, Manchester Residential Development',
    lines: [
      { date: '2026-11-09', category: 'TRAVEL', description: 'Rail travel to Manchester, first class on the only seat left', amountMinor: 31250, project: 'MRD', receipt: 'RCPT-0911-A', justification: 'Only seat available on the last train before the client meeting.' },
      { date: '2026-11-09', category: 'MILEAGE', description: 'Site to client office and back', milesCenti: 12500, project: 'MRD', receipt: '' },
      { date: '2026-11-10', category: 'TOOLS', description: 'Replacement hi-vis vest and gloves', amountMinor: 4580, project: 'MRD', receipt: 'RCPT-1011-B' },
    ],
  },
  /** A second claim that is left waiting for the line manager, so the approvals queue shows an expense claim. */
  pendingClaim: { purpose: 'Parking at the Manchester site office', date: '2026-11-11', category: 'PARKING', description: 'Day parking', amountMinor: 1800, project: 'MRD' },
  requisition: { needed_by: '2026-12-04', description: 'Site signage and barriers for MRD phase 1', quantityCenti: 2000, unit: 'each', unitPriceMinor: 4500, orderDate: '2026-11-16', lineDescription: 'Heras fencing panels and signage' },
  pendingRequisition: { needed_by: '2026-12-11', description: 'Temporary lighting for MRD', lineDescription: 'Temporary site lighting towers', quantityCenti: 400, unit: 'each', unitPriceMinor: 25000 },
} as const

/** "12.00" for 1200 centi-units, as the screens show quantities and hours. */
export const centi = (value: number): string => `${Math.trunc(value / 100)}.${String(value % 100).padStart(2, '0')}`

/** The three scenario-G employees in the YAML's order. */
export const gEmployees = () => barG().inputs.employees

/** Overtime hours of an employee as the 2 dp text typed into the run's input box (from the YAML). */
export const overtimeText = (hours: number): string => hoursText(hours)

/** The per-employee component keys of scenario G (12). */
export const componentKeys = (): string[] => {
  const first = Object.values(barG().expected.per_employee)[0]
  if (!first) throw new Error('The bar has no per-employee figures')
  return Object.keys(first)
}

export const journalG = (id: 'G-J1' | 'G-J2'): ScenarioJournal => journalOf(barG().expected.journals, id)

/** The net pay of the run (a bar total): what the stand-in journal L5 and G-J2 carry. */
export const netPayMinor = (): number => {
  const value = barG().expected.totals.net_pay_minor
  if (value === undefined) throw new Error('The bar has no net_pay_minor total')
  return value
}

export interface ApiJournalHead {
  id: number
  journal_number: string | null
  gl_date: string
  status: string
  source: string
  source_reference: string | null
  description: string
  total_debit_minor: number
  total_credit_minor: number
}

export const journalHeads = async (api: UserApi, entity: string): Promise<ApiJournalHead[]> => api.get<ApiJournalHead[]>(`/journals?company_id=${await companyIdOf(api, entity)}`)

/** Posted MCUK journals that carry the run's net pay on 2230 as a debit (the net-pay journal; L5 on the shared database). Counted before and after adoption. */
export async function netPayJournals(api: UserApi, entity: string): Promise<ApiJournalHead[]> {
  const heads = (await journalHeads(api, entity)).filter((head) => head.status === 'posted' && head.total_debit_minor === netPayMinor() && head.gl_date === barG().inputs.run.pay_date)
  const found: ApiJournalHead[] = []
  for (const head of heads) {
    const detail = await api.get<{ lines: { account: { code: string }; side: 'Dr' | 'Cr'; functional_amount_minor: number }[] }>(`/journals/${head.id}`)
    if (detail.lines.some((line) => line.account.code === '2230' && line.side === 'Dr' && line.functional_amount_minor === netPayMinor())) found.push(head)
  }
  return found
}

/** Closing balance of an account (debit positive, as the ledger API returns it). */
export async function ledgerBalance(api: UserApi, entity: string, account: string, dateTo?: string): Promise<number> {
  const result = await api.get<{ closing_balance_minor: number }>(`/ledger?company_id=${await companyIdOf(api, entity)}&account_code=${account}${dateTo ? `&date_to=${dateTo}` : ''}`)
  return result.closing_balance_minor
}

/** Lines of one journal as the API holds them, against the bar's lines: account, side, currency, amounts, project and counterparty dimensions (G has none, B has project or contractor), bank_ref. */
export async function expectApiJournalEquals(api: UserApi, journalId: number, expected: ScenarioJournal, extra?: { bankRef?: boolean }): Promise<void> {
  const journal = await api.get<{
    gl_date: string
    status: string
    total_debit_minor: number
    total_credit_minor: number
    lines: { line_number: number; account: { code: string }; side: string; currency_code: string; transaction_amount_minor: number; functional_amount_minor: number; counterparty_code: string | null; project: { code: string } | null; bank_ref?: string | null }[]
  }>(`/journals/${journalId}`)
  expect(journal.gl_date, `${expected.id} GL date`).toBe(expected.gl_date)
  expect(journal.status, `${expected.id} status`).toBe(expected.status.toLowerCase())
  expect(journal.lines, `${expected.id} line count`).toHaveLength(expected.lines.length)
  expect(journal.total_debit_minor).toBe(expected.totals.dr_functional_minor)
  expect(journal.total_credit_minor).toBe(expected.totals.cr_functional_minor)
  for (const [index, line] of expected.lines.entries()) {
    const actual = journal.lines[index]
    const label = `${expected.id} line ${line.line}`
    if (!actual) throw new Error(`${label} is missing`)
    expect(actual.line_number, label).toBe(line.line)
    expect(actual.account.code, `${label} account`).toBe(line.account)
    expect(actual.side, `${label} side`).toBe(line.side)
    expect(actual.currency_code, `${label} currency`).toBe(line.txn_currency)
    expect(actual.transaction_amount_minor, `${label} transaction amount`).toBe(line.txn_amount_minor)
    expect(actual.functional_amount_minor, `${label} functional amount`).toBe(line.functional_amount_minor)
    const counterparty = ['supplier', 'contractor', 'customer', 'employee'].map((key) => line.dimensions[key]).find((value) => value !== undefined)
    expect(actual.counterparty_code, `${label} counterparty`).toBe(counterparty ?? null)
    expect(actual.project?.code ?? null, `${label} project`).toBe(line.dimensions.project ?? null)
    if (extra?.bankRef && line.dimensions.bank_ref) expect(actual.bank_ref, `${label} bank_ref`).toBe(line.dimensions.bank_ref)
  }
}

/** A refusal is exactly the status and the Day 1 error code (a 500 or a different code fails). */
export function expectRefusal(result: { status: number; code: string }, status: number, code: string, label: string): void {
  expect(result, label).toEqual({ status, code })
}

// ---- The payroll run screen -------------------------------------------------------------------------------------------------------------

/** Every key of `expected.per_employee` for each employee (36 values) on the run screen's payslip table. Returns how many it checked. */
export async function expectPayslipTable(page: Page, fmt: Formatter, functional: string): Promise<number> {
  let checked = 0
  for (const [employee, components] of Object.entries(barG().expected.per_employee)) {
    for (const [key, minor] of Object.entries(components)) {
      await expect.soft(page.getByTestId(`pr-${employee}-${key}`), `${employee} ${key}`).toHaveText(fmt(minor, functional))
      checked += 1
    }
  }
  return checked
}

/** Every key of `expected.totals` (12) on the run screen. */
export async function expectRunTotals(page: Page, fmt: Formatter, functional: string): Promise<number> {
  let checked = 0
  for (const [key, minor] of Object.entries(barG().expected.totals)) {
    await expect.soft(page.getByTestId(`pr-total-${key}`).locator('dd'), `total ${key}`).toHaveText(fmt(minor, functional))
    checked += 1
  }
  return checked
}

/** Every key of `expected.figures` (11) on the run screen. */
export async function expectRunFigures(page: Page, fmt: Formatter, functional: string): Promise<number> {
  let checked = 0
  for (const [key, minor] of Object.entries(barG().expected.figures)) {
    await expect.soft(page.getByTestId(`pr-figure-${key}`).locator('dd'), `figure ${key}`).toHaveText(fmt(minor, functional))
    checked += 1
  }
  return checked
}

/** The lines of a payroll journal listed on the run screen (preview), against the bar's lines: account, Dr or Cr, amount, and no dimensions. */
export async function expectJournalLinesOnPage(region: Locator, expected: ScenarioJournal, fmt: Formatter, functional: string): Promise<void> {
  const rows = region.locator('tbody tr')
  await expect.soft(rows).toHaveCount(expected.lines.length)
  for (const [index, line] of expected.lines.entries()) {
    const row = rows.nth(index)
    const label = `${expected.id} line ${line.line}`
    await expect.soft(row.locator('th'), `${label} number`).toHaveText(String(line.line))
    await expect.soft(row.locator('td').nth(0), `${label} account`).toHaveText(line.account)
    await expect.soft(row.locator('td').nth(1), `${label} side`).toHaveText(line.side === 'Dr' ? 'Dr (debit)' : 'Cr (credit)')
    await expect.soft(row.locator('td').nth(2), `${label} amount`).toHaveText(fmt(line.functional_amount_minor, functional))
    if (Object.keys(line.dimensions).length === 0) await expect.soft(row.locator('td').nth(3), `${label} dimensions are empty`).toHaveText('None')
  }
}

/** "Run details" of the run screen against the bar's `inputs.run` (dates as the app shows them) and the demo pay group; the bank as the app shows it (code, name, ledger account). */
export async function expectRunDetails(page: Page): Promise<void> {
  const run = barG().inputs.run
  await expect.soft(detailValue(page, 'Pay group'), 'run pay group').toHaveText(demo7().pay_group)
  await expect.soft(detailValue(page, 'Pay period'), 'run pay period').toHaveText(`${shownDate(run.pay_period_start)} to ${shownDate(run.pay_period_end)}`)
  await expect.soft(detailValue(page, 'Pay date'), 'run pay date').toHaveText(shownDate(run.pay_date))
  await expect.soft(detailValue(page, 'GL date'), 'run GL date').toHaveText(shownDate(run.gl_date))
  await expect.soft(detailValue(page, 'Net pay paid from'), 'run net pay bank account').toHaveText(new RegExp(`^${settlementBank(run.net_pay_paid_from)} .+ \\(account ${run.net_pay_paid_from}\\)$`))
  await expect.soft(detailValue(page, 'Employees'), 'employees on the run').toHaveText(String(barG().inputs.employees.length))
}

/** The employee screen's master data against the bar's `inputs.employees[*]`: number, job title (role), department and cost centre (both = the YAML cost centre name). */
export async function expectEmployeeFields(page: Page, employee: ReturnType<typeof barG>['inputs']['employees'][number]): Promise<void> {
  await expect.soft(detailValue(page, 'Employee number'), `${employee.id} number`).toHaveText(employee.id)
  await expect.soft(detailValue(page, 'Job title'), `${employee.id} job title`).toHaveText(employee.role)
  await expect.soft(detailValue(page, 'Department'), `${employee.id} department`).toHaveText(employee.cost_centre)
  await expect.soft(detailValue(page, 'Cost centre'), `${employee.id} cost centre`).toHaveText(new RegExp(`^\\S+ ${employee.cost_centre}( - .+)?$`))
}

/** The scope warning, verbatim from the bar, is on the page (every payroll screen that shows a figure). */
export async function expectScopeWarning(page: Page): Promise<void> {
  await expect.soft(page.getByTestId('scope-warning').first()).toHaveText(barG().inputs.scope_warning)
}

/** A second API session for `username` (set-up and read-backs only; the journey under test runs in the UI). */
export const api = apiAs

export { apiGet }
