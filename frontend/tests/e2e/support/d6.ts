import { expect, type Locator, type Page } from '@playwright/test'
import { apiAs, companyIdOf, type UserApi } from './d4'
import {
  decide,
  detailValue,
  expectResult,
  field,
  forcePost,
  idFromUrl,
  inputAmount,
  openFromApprovals,
  shownDate,
  type Formatter,
} from './d3'
import { openTreasuryTab } from './d5'
import { apiGet, goToNavLink, settled } from './helpers'
import { loadDay6Demo, loadScenarioC, loadScenarioF, type ReleaseInput } from './scenarios'

/**
 * Day 6 support (docs/architecture/day-06-plan.md): the demo actors, the formatting rules of the Project Finance screens, and the
 * UI steps shared by the bar journey (spec 20) and the second-database retention walk (spec 22).
 * Everything bar-specific (figures, identifiers, dates) is read from scenario-F.yaml and scenario-C.yaml; the non-bar demo
 * inputs (day6_demo.yaml) are read from the converted JSON. Nothing bar-specific is typed here.
 */
export const barF = () => loadScenarioF()
export const barC = () => loadScenarioC()
export const demo6 = () => loadDay6Demo()

/** The demo actors of the Day 6 plan ("Demo actors (MCUK)"): hannah prepares, richard/james approve, emma prepares releases and receipts. */
export const D6_USERS = {
  preparer: 'hannah.doyle', // Project Accountant: contracts, budget, take-on, forecast, WIP, BTH POs
  controller: 'richard.ashworth', // FC: approves budget, take-on, WIP and the release receipts
  financeManager: 'james.holloway', // FM: approves forecast, variations, POs and the retention release
  projectManager: 'rachel.stanton', // PM: prepares the pending variation
  arOfficer: 'emma.whitfield', // AR officer: prepares the retention release, records the receipts
  apOfficer: 'sophie.hartley', // AP officer: no project-finance right at all
  groupFd: 'nicholas.ashdown',
  employee: 'maria.santos', // MPME employee: no project-finance right
  auditor: 'samuel.fenwick', // MCUK auditor: reads project finance, prepares and approves nothing
  projectManagerLct: 'michael.brennan', // PM of the Day 3 project: reads project finance
} as const

/** The pending BTH variation of the demo (NOT a bar figure; the same values as backend/tests/bar_journeys.py DEMO_VARIATION). It stays pending and must not move any F figure. */
export const DEMO_VARIATION = {
  description: 'Additional retaining wall to the east ramp (client instruction, pending)',
  revenue_change_minor: 12000000,
  cost_change_minor: 9000000,
  effective_on: '2026-10-28',
} as const

export const CATEGORY_LABEL: Record<string, string> = {
  materials: 'Materials',
  subcontract: 'Subcontract',
  labour: 'Labour',
  plant_and_preliminaries: 'Plant and preliminaries',
  other: 'Other',
  contingency: 'Contingency',
}

/** "materials_minor" -> "materials". */
export const categoryOf = (key: string): string => key.replace(/_minor$/, '')

export const TAKE_ON_WORDS = ['Brought forward at go-live', 'not posted to this ledger'] as const

export const PROJECT_TABS = [
  { path: 'summary', label: 'Summary' },
  { path: 'costs', label: 'Costs' },
  { path: 'commitments', label: 'Commitments' },
  { path: 'billing', label: 'Billing and WIP' },
  { path: 'variations', label: 'Variations' },
  { path: 'forecasts', label: 'Forecasts' },
  { path: 'budget', label: 'Budget' },
  { path: 'retention', label: 'Retention' },
] as const

// ---- Formatting rules of the screens (the app's own): money from the entity formatter, "%" and " percentage points" -------------------

/** How a YAML figure appears on the Summary tab. A key ending `_pct` is a 2 dp percentage, `_pp` percentage points, `_minor` money, `overrun_flag` a Yes/No sentence. */
export function figureText(key: string, value: number | string | boolean, fmt: Formatter, functional: string): string {
  if (key === 'overrun_flag') return value === true ? 'Yes' : 'No'
  if (key.endsWith('_pp')) return `${String(value)} percentage points`
  if (key.endsWith('_pct')) return `${String(value)}%`
  if (typeof value !== 'number') throw new Error(`Figure ${key} is not a money amount: ${String(value)}`)
  return fmt(value, functional)
}

/** The words the screen adds under a figure (over/under budget, contract asset): "Over budget by £300,000.00". Null when none. */
export function figureWords(key: string, value: number | string | boolean, fmt: Formatter, functional: string): string | null {
  if (typeof value !== 'number') return null
  if (key === 'actual_plus_committed_over_original_budget_minor' || key === 'forecast_overrun_vs_budget_minor') {
    if (value === 0) return 'On budget'
    return value > 0 ? `Over budget by ${fmt(value, functional)}` : `Under budget by ${fmt(-value, functional)}`
  }
  if (key === 'contract_asset_under_billed_minor') {
    if (value === 0) return 'Balanced: billed equals earned revenue'
    return value > 0 ? `Contract asset (under-billed, work in progress) of ${fmt(value, functional)}` : `Contract liability (over-billed) of ${fmt(-value, functional)}`
  }
  return null
}

/** Every `expected.figures` key of F on the Summary tab by `pf-<key>`. Returns how many were checked. */
export async function expectFFigures(page: Page, fmt: Formatter, functional: string): Promise<number> {
  const figures = barF().expected.figures
  const entries = Object.entries(figures)
  for (const [key, value] of entries) {
    const figure = page.getByTestId(`pf-${key}`)
    await expect(figure, `figure ${key} is on screen`).toHaveCount(1)
    const text = figureText(key, value, fmt, functional)
    const dd = figure.locator('dd')
    await expect(dd, `figure ${key}`).toContainText(text)
    const shown = (await dd.innerText()).trim()
    expect(shown.startsWith(text), `${key}: "${shown}" starts with "${text}"`).toBe(true)
    const words = figureWords(key, value, fmt, functional)
    if (words) await expect(dd, `${key} in words`).toContainText(words)
  }
  return entries.length
}

/** The API's figures for the project equal the YAML (strings for percentages, booleans for the flag, integers for money). */
export async function expectFApi(page: Page, projectId: number): Promise<void> {
  const f = barF()
  const finance = await apiGet<{ as_at: string; figures: Record<string, number | string | boolean | null>; currency_code: string }>(page, `/projects/${projectId}/finance?as_at=${f.inputs.reporting_date}`)
  expect(finance.currency_code).toBe(f.functional_currency)
  for (const [key, value] of Object.entries(f.expected.figures)) expect(finance.figures[key], `API figure ${key}`).toBe(value)
}

// ---- Ordering and journal guards -----------------------------------------------------------------------------------------------------

interface JournalRow {
  journal_number: string | null
  source: string
  status: string
  source_reference: string | null
  description: string
}

export const journalRows = async (api: UserApi, entity: string): Promise<JournalRow[]> => api.get<JournalRow[]>(`/journals?company_id=${await companyIdOf(api, entity)}`)

/**
 * Before the Day 6 bar journey the shared e2e database holds the Day 2-5 state: C-J1 and C-J2 posted (spec 14), K-J1 (spec 18), and
 * NOTHING of Day 6 (no BTH or TIU contract, no release invoice). Anything else fails loudly with the command that fixes the order.
 */
export async function requireDayFiveJourneysFirst(api: UserApi, entity: string): Promise<JournalRow[]> {
  const c = barC()
  const f = barF()
  const demo = demo6()
  const journals = await journalRows(api, entity)
  const referenced = (reference: string) => journals.some((journal) => journal.source_reference === reference || journal.description.includes(reference))
  const problems: string[] = []
  if (!referenced(c.inputs.invoice.id)) problems.push(`C-J1 (${c.inputs.invoice.id}) is missing: spec 14 has not run`)
  if (!journals.some((journal) => journal.source === 'opening_balance')) problems.push('the opening-balance journal is missing: spec 16 has not run')
  if (!journals.some((journal) => journal.source === 'fx_revaluation')) problems.push('no revaluation exists: spec 18 has not run')
  if (referenced(c.inputs.retention_release_1.release_invoice)) problems.push(`${c.inputs.retention_release_1.release_invoice} already exists (C-J3 has been posted)`)
  const contracts = await api.get<{ items: { contract_number: string }[] }>(`/contracts?company_id=${await companyIdOf(api, entity)}`)
  for (const number of [f.inputs.project.contract, demo.tiu.contract.contract_number]) {
    if (contracts.items.some((contract) => contract.contract_number === number)) problems.push(`contract ${number} already exists`)
  }
  if (problems.length > 0) {
    throw new Error(
      `Ordering violated before the Day 6 bar journey in ${entity}: ${problems.join('; ')}. Run the Day 2-5 journeys first in the same run, for example: npx playwright test tests/e2e/10-gl-bar-journey.spec.ts tests/e2e/12-ap-bar-journey-a.spec.ts tests/e2e/13-contractor-bar-journey-b.spec.ts tests/e2e/14-ar-bar-journey-c.spec.ts tests/e2e/16-bank-bar-journey-d.spec.ts tests/e2e/18-fx-bar-journey.spec.ts tests/e2e/20-project-bar-journey.spec.ts --project=desktop-1920`,
    )
  }
  return journals
}

/** The Day 6 state spec 21 reads: F's budget, take-on and forecast and TIU's release exist. Fails loudly if spec 20 has not run. */
export async function requireDaySixState(api: UserApi, entity: string): Promise<{ bthId: number; tiuId: number }> {
  const f = barF()
  const demo = demo6()
  const company = await companyIdOf(api, entity)
  const projects = await api.get<{ id: number; code: string }[]>(`/projects?company_id=${company}`)
  const bth = projects.find((project) => project.code === f.inputs.project.code)
  const tiu = projects.find((project) => project.code === demo.tiu.project_code)
  if (!bth || !tiu) throw new Error('Project BTH or TIU is missing from the seed')
  const budgets = await api.get<{ total: number }>(`/projects/${bth.id}/budgets`)
  if (budgets.total === 0) {
    throw new Error('Ordering violated: BTH has no budget, so spec 20 (Day 6 bar journey) has not run. Run it first in the same run: npx playwright test tests/e2e/10-gl-bar-journey.spec.ts ... tests/e2e/20-project-bar-journey.spec.ts tests/e2e/21-d6-screens.spec.ts --project=desktop-1920')
  }
  const takeOns = await api.get<{ items: { status: string }[] }>(`/projects/${bth.id}/take-on`)
  if (!takeOns.items.some((item) => item.status === 'approved')) {
    throw new Error('Ordering violated: BTH has no approved take-on, so spec 20 (Day 6 bar journey) did not complete. Run it to the end first: npx playwright test tests/e2e/10-gl-bar-journey.spec.ts ... tests/e2e/20-project-bar-journey.spec.ts --project=desktop-1920')
  }
  const forecasts = await api.get<{ items: { status: string }[] }>(`/projects/${bth.id}/forecasts`)
  if (!forecasts.items.some((item) => item.status === 'approved')) {
    throw new Error('Ordering violated: BTH has no approved forecast, so spec 20 (Day 6 bar journey) did not complete.')
  }
  return { bthId: bth.id, tiuId: tiu.id }
}

export async function projectIdOf(api: UserApi, entity: string, code: string): Promise<number> {
  const projects = await api.get<{ id: number; code: string }[]>(`/projects?company_id=${await companyIdOf(api, entity)}`)
  const found = projects.find((project) => project.code === code)
  if (!found) throw new Error(`Project ${code} not found`)
  return found.id
}

// ---- Shared page helpers ----------------------------------------------------------------------------------------------------------------

/** The value of the option of a select whose text holds `text` (React selects use ids as values, the text carries the code). */
export async function optionValue(select: Locator, text: string): Promise<string> {
  const option = select.locator('option', { hasText: text })
  await expect(option, `option "${text}"`).toHaveCount(1)
  return (await option.getAttribute('value')) ?? ''
}

async function fillCategories(scope: Locator | Page, amounts: Record<string, number>, code: string): Promise<void> {
  for (const [category, minor] of Object.entries(amounts)) {
    const label = CATEGORY_LABEL[categoryOf(category)]
    if (!label) throw new Error(`Unknown category ${category}`)
    await field(scope, `${label} (${code})`, false).fill(inputAmount(minor))
  }
}

export const sum = (values: number[]): number => values.reduce((total, value) => total + value, 0)

/** Navigates to a tab of a project, keeping the entity, and waits for the heading. */
export async function openProjectTab(page: Page, entity: string, projectId: number, tab: (typeof PROJECT_TABS)[number], asAt?: string): Promise<void> {
  await page.goto(`/projects/${projectId}/${tab.path}?entity=${entity}${asAt ? `&as_at=${asAt}` : ''}`)
  await expect(page.getByRole('heading', { level: 1 })).toContainText(`: ${tab.label}`)
  await settled(page)
}

/** Approves the record named by `noun` on the page in front of the approver, and checks the outcome line. */
export async function approveRecord(page: Page, noun: string): Promise<void> {
  await decide(page, `Approve ${noun}`, `Approve ${noun}?`, 'Approve')
  await expectResult(page, `The ${noun} was approved.`)
}

/** The preparer of a pending record has no Approve button, is told why, and the server refuses (403 segregation_of_duties). */
export async function expectSegregation(page: Page, noun: string, approveRoute: string): Promise<void> {
  await expect(page.getByTestId('sod-note').filter({ hasText: `You prepared this ${noun}` })).toBeVisible()
  await expect(page.getByRole('button', { name: `Approve ${noun}`, exact: true })).toHaveCount(0)
  const forced = await forcePost(page, approveRoute)
  expect(forced.status, `${noun}: the preparer approving`).toBe(403)
  expect(forced.code, `${noun}: error code`).toBe('segregation_of_duties')
}

// ---- Contracts (Treasury, hannah.doyle) ----------------------------------------------------------------------------------------

export interface ContractTerms {
  number: string
  title: string
  customerCode: string
  projectCode: string
  valueMinor: number
  signedOn: string
  basis: string
  retentionRate: string
  release1Share?: string
  defectsMonths?: number
  expectedCompletion?: string
}

/** Registers a contract through Treasury > Contracts > Register a contract and checks the detail page. Returns the contract id and the project id of its link. */
export async function registerContractUi(page: Page, terms: ContractTerms, fmt: Formatter, functional: string, names: { preparer: string }): Promise<{ contractId: number; projectId: number }> {
  await goToNavLink(page, 'FX and Treasury')
  await expect(page.getByRole('navigation', { name: 'FX and Treasury sections' })).toBeVisible()
  await openTreasuryTab(page, 'Contracts')
  await expect(page.getByRole('heading', { level: 1, name: 'Contracts' })).toBeVisible()
  await settled(page)
  await page.getByRole('link', { name: 'Register a contract' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Register a contract' })).toBeVisible()
  await settled(page)
  await field(page, 'Contract number').fill(terms.number)
  await field(page, 'Title').fill(terms.title)
  const customer = field(page, 'Customer')
  await customer.selectOption(await optionValue(customer, `${terms.customerCode} - `))
  await expect(field(page, 'Currency'), 'the currency follows the customer').toHaveValue(functional)
  const project = field(page, 'Project', false)
  await project.selectOption(await optionValue(project, `${terms.projectCode} - `))
  await field(page, 'Contract value').fill(inputAmount(terms.valueMinor))
  await field(page, 'Signed on').fill(terms.signedOn)
  await field(page, 'Billing basis').selectOption(terms.basis)
  await field(page, 'Retention rate (%)').fill(terms.retentionRate)
  if (terms.release1Share) await field(page, 'Released on practical completion (%)').fill(terms.release1Share)
  if (terms.defectsMonths !== undefined) await field(page, 'Defects period (months)').fill(String(terms.defectsMonths))
  if (terms.expectedCompletion) await field(page, 'Expected practical completion', false).fill(terms.expectedCompletion)
  await page.getByRole('button', { name: 'Register contract', exact: true }).click()
  await expect(page).toHaveURL(/\/treasury\/contracts\/\d+/)
  const contractId = idFromUrl(page, 'contracts')
  await expect(page.getByTestId('contract-number')).toHaveText(terms.number)
  await expect(page.getByTestId('billing-basis')).toHaveText(terms.basis === 'applications' ? 'Interim applications' : 'Milestones')
  await expect(page.getByTestId('retention-terms')).toContainText(`${terms.retentionRate}% held`)
  if (terms.release1Share) await expect(page.getByTestId('retention-terms')).toContainText(`${terms.release1Share}% released on practical completion`)
  if (terms.defectsMonths !== undefined) await expect(page.getByTestId('retention-terms')).toContainText(`defects period of ${terms.defectsMonths} months`)
  await expect(page.getByTestId('expected-completion')).toHaveText(terms.expectedCompletion ? shownDate(terms.expectedCompletion) : 'Not set')
  await expect(detailValue(page, 'Contract value')).toHaveText(fmt(terms.valueMinor, functional))
  await expect(detailValue(page, 'Signed on')).toHaveText(shownDate(terms.signedOn))
  await expect(detailValue(page, 'Customer')).toContainText(terms.customerCode)
  await expect(detailValue(page, 'Registered by')).toContainText(names.preparer)
  await expect(page.getByText('No milestones', { exact: true })).toBeVisible() // billed on interim applications: no milestones
  const link = page.getByTestId('project-links').getByRole('link', { name: `${terms.projectCode} summary` })
  await expect(link).toBeVisible()
  const projectId = Number(/\/projects\/(\d+)\//.exec((await link.getAttribute('href')) ?? '')?.[1])
  expect(Number.isInteger(projectId) && projectId > 0, 'the contract page links to the project').toBe(true)
  return { contractId, projectId }
}

// ---- Budget, take-on, forecast, variation, WIP (BTH) ------------------------------------------------------------------------------

export async function prepareBudgetUi(page: Page, entity: string, projectId: number, lines: Record<string, number>, code: string, fmt: Formatter): Promise<number> {
  await openProjectTab(page, entity, projectId, PROJECT_TABS[6])
  await page.getByRole('button', { name: 'Create the original budget' }).click()
  const form = page.getByRole('form', { name: 'Create the original budget' })
  await expect(form).toBeVisible()
  await fillCategories(form, lines, code)
  await expect(page.getByTestId('budget-form-total')).toContainText(fmt(sum(Object.values(lines)), code))
  await form.getByRole('button', { name: 'Prepare budget', exact: true }).click()
  await expectResult(page, 'The original budget was prepared and now waits for approval by a different user.')
  const budgets = await apiGet<{ items: { id: number; status: string; total_minor: number }[] }>(page, `/projects/${projectId}/budgets`)
  const budget = budgets.items.find((item) => item.status === 'pending_approval')
  if (!budget) throw new Error('The prepared budget is not pending approval')
  expect(budget.total_minor).toBe(sum(Object.values(lines)))
  const card = page.getByTestId(`budget-${budget.id}`)
  await expect(card).toContainText('Awaiting approval')
  for (const [category, minor] of Object.entries(lines)) await expect(page.getByTestId(`budget-${budget.id}-${categoryOf(category)}`).locator('dd')).toHaveText(fmt(minor, code))
  await expect(page.getByTestId(`budget-total-${budget.id}`).locator('dd')).toHaveText(fmt(budget.total_minor, code))
  return budget.id
}

export async function prepareTakeOnUi(page: Page, entity: string, projectId: number, input: { date: string; reference: string; notes: string; costs: Record<string, number>; billedMinor: number }, code: string, fmt: Formatter): Promise<number> {
  await openProjectTab(page, entity, projectId, PROJECT_TABS[6])
  await page.getByRole('button', { name: 'Record a take-on' }).click()
  const form = page.getByRole('form', { name: 'Record a take-on' })
  await expect(form).toBeVisible()
  await field(form, 'Take-on date').fill(input.date)
  await field(form, 'Reference').fill(input.reference)
  await fillCategories(form, input.costs, code)
  await field(form, `Billed to date (${code})`, false).fill(inputAmount(input.billedMinor))
  await field(form, 'Notes', false).fill(input.notes)
  await form.getByRole('button', { name: 'Prepare take-on', exact: true }).click()
  await expectResult(page, 'The take-on was prepared and now waits for approval by a different user. It is a sub-ledger record: nothing is posted.')
  const takeOns = await apiGet<{ items: { id: number; status: string; total_cost_minor: number; billed_minor: number }[] }>(page, `/projects/${projectId}/take-on`)
  const takeOn = takeOns.items.find((item) => item.status === 'pending_approval')
  if (!takeOn) throw new Error('The prepared take-on is not pending approval')
  expect(takeOn.total_cost_minor).toBe(sum(Object.values(input.costs)))
  expect(takeOn.billed_minor).toBe(input.billedMinor)
  const label = page.getByTestId(`take-on-label-${takeOn.id}`)
  for (const words of TAKE_ON_WORDS) await expect(label).toContainText(words)
  await expect(page.getByTestId(`take-on-cost-${takeOn.id}`).locator('dd')).toHaveText(fmt(takeOn.total_cost_minor, code))
  await expect(page.getByTestId(`take-on-billed-${takeOn.id}`).locator('dd')).toHaveText(fmt(takeOn.billed_minor, code))
  return takeOn.id
}

export async function prepareForecastUi(page: Page, entity: string, projectId: number, input: { date: string; commentary: string; lines: Record<string, number> }, code: string, fmt: Formatter): Promise<number> {
  await openProjectTab(page, entity, projectId, PROJECT_TABS[5])
  await page.getByRole('button', { name: 'New forecast' }).click()
  const form = page.getByRole('form', { name: 'New forecast' })
  await expect(form).toBeVisible()
  await field(form, 'Forecast date').fill(input.date)
  await field(form, 'Commentary', false).fill(input.commentary)
  await fillCategories(form, input.lines, code)
  await expect(page.getByTestId('forecast-form-total')).toContainText(fmt(sum(Object.values(input.lines)), code))
  await form.getByRole('button', { name: 'Prepare forecast', exact: true }).click()
  await expectResult(page, `The forecast dated ${shownDate(input.date)} was prepared and now waits for approval.`)
  const forecasts = await apiGet<{ items: { id: number; status: string; total_uncommitted_minor: number }[] }>(page, `/projects/${projectId}/forecasts`)
  const forecast = forecasts.items.find((item) => item.status === 'pending_approval')
  if (!forecast) throw new Error('The prepared forecast is not pending approval')
  await expect(page.getByTestId(`forecast-total-${forecast.id}`).locator('dd')).toHaveText(fmt(sum(Object.values(input.lines)), code))
  return forecast.id
}

export async function prepareVariationUi(page: Page, entity: string, projectId: number, code: string, fmt: Formatter): Promise<string> {
  await openProjectTab(page, entity, projectId, PROJECT_TABS[4], barF().inputs.reporting_date)
  await page.getByRole('button', { name: 'New variation' }).click()
  const form = page.getByRole('form', { name: 'New variation' })
  await expect(form).toBeVisible()
  await field(form, 'Description').fill(DEMO_VARIATION.description)
  await field(form, `Revenue change (${code})`, false).fill(inputAmount(DEMO_VARIATION.revenue_change_minor))
  await field(form, `Cost change (${code})`, false).fill(inputAmount(DEMO_VARIATION.cost_change_minor))
  await field(form, 'Effective on').fill(DEMO_VARIATION.effective_on)
  await form.getByRole('button', { name: 'Prepare variation', exact: true }).click()
  await expect(page.locator('#main').getByRole('status').filter({ hasText: /was prepared/ })).toBeVisible()
  const variations = await apiGet<{ items: { variation_number: string; status: string }[] }>(page, `/projects/${projectId}/variations?as_at=${barF().inputs.reporting_date}`)
  const variation = variations.items[0]
  if (!variation) throw new Error('No variation was created')
  expect(variation.status).toBe('pending_approval')
  const card = page.getByTestId(`variation-${variation.variation_number}`)
  await expect(card).toContainText(DEMO_VARIATION.description)
  await expect(page.getByTestId(`variation-effect-${variation.variation_number}`)).toContainText('Not approved')
  await expect(page.getByTestId(`variation-effect-${variation.variation_number}`)).toContainText('not in the forecast')
  await expect(page.getByTestId('var-pending-revenue').locator('dd')).toHaveText(fmt(DEMO_VARIATION.revenue_change_minor, code))
  await expect(page.getByTestId('var-approved-revenue').locator('dd')).toHaveText(fmt(0, code))
  return variation.variation_number
}

export async function prepareWipUi(page: Page, entity: string, projectId: number, periodId: number, periodName: string): Promise<number> {
  await openProjectTab(page, entity, projectId, PROJECT_TABS[3], barF().inputs.reporting_date)
  await page.getByRole('button', { name: 'Prepare a valuation' }).click()
  const period = field(page, 'Period')
  await expect(period).toBeVisible()
  await period.selectOption(String(periodId))
  await page.getByRole('button', { name: 'Prepare valuation', exact: true }).click()
  await expectResult(page, 'The valuation was prepared and now waits for approval. Nothing was posted.')
  const wip = await apiGet<{ items: { id: number; status: string; project_id: number }[] }>(page, `/work-in-progress?company_id=${await currentCompanyId(page, entity)}`)
  const valuation = wip.items.find((item) => item.project_id === projectId && item.status === 'pending_approval')
  if (!valuation) throw new Error(`The valuation for ${periodName} is not pending approval`)
  return valuation.id
}

export async function currentCompanyId(page: Page, entity: string): Promise<number> {
  const companies = await apiGet<{ id: number; code: string }[]>(page, '/companies')
  const company = companies.find((candidate) => candidate.code === entity)
  if (!company) throw new Error(`Company ${entity} not found`)
  return company.id
}

// ---- Purchase orders (Procurement, the Day 3 UI) ----------------------------------------------------------------------------------------

export interface PoSpec {
  supplier_code: string
  order_date: string
  account_code: string
  description: string
  amount_minor: number
}

/** The preparer raises the PO from the form and submits it; returns its id and number. */
export async function raisePoUi(page: Page, entity: string, spec: PoSpec, projectCode: string, code: string, fmt: Formatter): Promise<{ id: number; number: string }> {
  await page.goto(`/procurement/purchase-orders/new?entity=${entity}`)
  await expect(page.getByRole('heading', { level: 1, name: 'New purchase order' })).toBeVisible()
  await settled(page)
  await field(page, 'Supplier').selectOption(spec.supplier_code)
  await field(page, 'Order date').fill(spec.order_date)
  const line = page.getByRole('group', { name: 'Line 1' })
  await field(line, 'Account').selectOption(spec.account_code)
  await field(line, 'Project', false).selectOption(projectCode)
  await field(line, 'Description').fill(spec.description)
  await field(line, 'Quantity').fill('1')
  await field(line, 'Unit').selectOption('lot')
  await field(line, `Unit price (${code})`).fill(inputAmount(spec.amount_minor))
  await expect(page.getByTestId('line-value-1')).toContainText(fmt(spec.amount_minor, code))
  await expect(page.getByTestId('po-total')).toContainText(fmt(spec.amount_minor, code))
  await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
  await expect(page).toHaveURL(/\/procurement\/purchase-orders\/\d+/)
  const id = idFromUrl(page, 'purchase-orders')
  const number = (await page.getByTestId('po-number').innerText()).trim()
  await expect(detailValue(page, 'Ordered value')).toHaveText(fmt(spec.amount_minor, code))
  await decide(page, 'Submit for approval', `Submit ${number} for approval?`, 'Submit for approval')
  await expect(page.locator('span.status').first()).toHaveText('Awaiting approval')
  return { id, number }
}

export async function approvePoUi(page: Page, entity: string, number: string): Promise<void> {
  await openFromApprovals(page, entity, number)
  await expect(page.getByTestId('po-number')).toHaveText(number)
  await decide(page, 'Approve', `Approve ${number}?`, 'Approve order')
  await expect(page.locator('span.status').first()).toHaveText('Approved')
}

// ---- Retention release and the receipt of its invoice -------------------------------------------------------------------------------------

export const CERTIFICATE_OPTION = { practical_completion: 'Practical completion certificate', making_good_defects: 'Making good defects certificate' } as const
export type CertificateType = keyof typeof CERTIFICATE_OPTION

/** The retention page of a project at an as-at date. */
export async function openRetention(page: Page, entity: string, projectId: number, asAt: string): Promise<void> {
  await openProjectTab(page, entity, projectId, PROJECT_TABS[7], asAt)
  await expect(page.getByTestId('retention-held')).toBeVisible()
}

/** The preparer (AR officer) prepares the release on the certificate; returns the release id read from the URL. */
export async function prepareReleaseUi(
  page: Page,
  entity: string,
  projectId: number,
  type: CertificateType,
  release: ReleaseInput,
  expected: { heldMinor: number; releaseMinor: number },
  code: string,
  fmt: Formatter,
): Promise<number> {
  await openRetention(page, entity, projectId, release.certificate_date)
  await page.getByRole('button', { name: 'Prepare a release' }).click()
  const form = page.getByRole('form', { name: /^Release retention of / })
  await expect(form).toBeVisible()
  await field(form, 'Certificate').selectOption(type)
  await field(form, 'Certificate number').fill(release.certificate)
  await field(form, 'Certificate date').fill(release.certificate_date)
  await field(form, 'Release invoice number').fill(release.release_invoice)
  const preview = page.getByTestId('release-preview')
  await expect(preview).toContainText(`${fmt(expected.releaseMinor, code)} would be released, out of ${fmt(expected.heldMinor, code)} held`)
  await form.getByRole('button', { name: 'Prepare release', exact: true }).click()
  await expect(page).toHaveURL(/\/retention\/releases\/\d+/)
  const releaseId = Number(/\/releases\/(\d+)/.exec(new URL(page.url()).pathname)?.[1])
  await expect(page.getByTestId('release-certificate')).toHaveText(release.certificate)
  await expect(page.locator('#main').getByRole('status').filter({ hasText: `The release on certificate ${release.certificate} was prepared and now waits for approval by a different user. Nothing is posted yet.` })).toBeVisible()
  await expect(page.getByTestId('release-held-before').locator('dd')).toHaveText(fmt(expected.heldMinor, code))
  await expect(page.getByTestId('release-amount').locator('dd')).toHaveText(fmt(expected.releaseMinor, code))
  await expect(page.getByText('Not posted').first()).toBeVisible()
  return releaseId
}

/** With the release page open, the approver approves it; the journal link appears. Returns after opening the journal page (C-J3 / C-J5). */
export async function approveReleaseUi(page: Page, release: ReleaseInput, heldAfterMinor: number, code: string, fmt: Formatter): Promise<void> {
  await expect(page.getByTestId('release-certificate')).toHaveText(release.certificate)
  await settled(page)
  await approveRecord(page, `retention release ${release.certificate}`)
  await expect(page.getByTestId('release-held-after').locator('dd')).toHaveText(fmt(heldAfterMinor, code))
  await expect(page.getByRole('link', { name: release.release_invoice, exact: true }).first()).toBeVisible()
  await expect(page.getByTestId('receipt-status')).toHaveText('Not received')
  await page.locator('a[href*="/gl/journals/"]').first().click()
}

/** The preparer records the receipt of the release invoice (the Day 3 AR flow, unchanged); the controller approves it (C-J4 / C-J6). Returns the receipt number. */
export async function receiveReleaseUi(
  page: Page,
  entity: string,
  receivedOn: string,
  amountMinor: number,
  invoiceNumber: string,
  customer: { code: string; reference: string },
  code: string,
  fmt: Formatter,
  switchTo: (username: string) => Promise<void>,
): Promise<string> {
  await switchTo(D6_USERS.arOfficer)
  await page.goto(`/ar/receipts/new?entity=${entity}`)
  await expect(page.getByRole('heading', { level: 1, name: 'Record a customer receipt' })).toBeVisible()
  await settled(page)
  await field(page, 'Customer').selectOption(customer.code)
  await field(page, 'Receipt date').fill(receivedOn)
  await field(page, `Amount received (${code})`).fill(inputAmount(amountMinor))
  await field(page, 'Payer reference').fill(customer.reference)
  const open = page.getByRole('region', { name: 'Open invoices to allocate to' })
  await expect(open).toContainText(invoiceNumber)
  await expect(open).toContainText(fmt(amountMinor, code))
  await page.getByRole('button', { name: `Allocate in full for ${invoiceNumber}`, exact: true }).click()
  await expect(page.getByTestId('allocation-state')).toHaveText('Fully allocated.')
  await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
  await expect(page).toHaveURL(/\/ar\/receipts\/\d+/)
  const receiptId = idFromUrl(page, 'receipts')
  const receiptNumber = (await page.getByTestId('receipt-number').innerText()).trim()
  await expect(page.getByTestId('receipt-amount')).toHaveText(fmt(amountMinor, code))
  await decide(page, 'Submit for approval', `Submit receipt ${receiptNumber} for approval?`, 'Submit for approval')
  await expect(page.getByText('You recorded this receipt; another approver must approve it.')).toBeVisible()
  expect((await forcePost(page, `/customer-receipts/${receiptId}/approve`)).status, 'the recorder approving').toBe(403)
  await switchTo(D6_USERS.controller)
  await openFromApprovals(page, entity, receiptNumber)
  await decide(page, 'Approve', `Approve receipt ${receiptNumber}?`, 'Approve and post')
  await expect(page.locator('span.status').first()).toHaveText('Approved')
  await expectResult(page, 'approved and posted')
  return receiptNumber
}

// ---- C-J1 and C-J2 through the API (an input of the retention walk in the second database, not the journey under test) ----------------------

/** emma creates INV-UK-1195, james approves (C-J1); emma records the receipt, richard approves (C-J2). As the backend walk does. */
export async function postCJ1CJ2(baseURL: string, entity: string): Promise<{ invoiceId: number }> {
  const c = barC()
  const emma = await apiAs(baseURL, D6_USERS.arOfficer)
  const james = await apiAs(baseURL, D6_USERS.financeManager)
  const richard = await apiAs(baseURL, D6_USERS.controller)
  try {
    const company = await companyIdOf(emma, entity)
    const invoice = await emma.post<{ id: number }>(
      '/customer-invoices',
      {
        company_id: company,
        customer_code: c.inputs.customer.code,
        invoice_date: c.inputs.invoice.gl_date,
        project_code: c.inputs.project.code,
        contract_reference: c.inputs.project.contract,
        description: c.inputs.invoice.description,
        retention_rate: c.inputs.retention.rate_pct,
        number: c.inputs.invoice.id,
        lines: [{ description: c.inputs.invoice.description, project_code: c.inputs.project.code, amount_minor: c.inputs.invoice.gross_value_minor }],
      },
      201,
    )
    await emma.post(`/customer-invoices/${invoice.id}/submit`)
    await james.post(`/customer-invoices/${invoice.id}/approve`)
    const receipt = await emma.post<{ id: number }>(
      '/customer-receipts',
      {
        company_id: company,
        customer_code: c.inputs.customer.code,
        receipt_date: c.inputs.receipt.date,
        amount_minor: c.inputs.receipt.amount_minor,
        currency_code: 'GBP',
        payer_reference: c.inputs.receipt.customer_reference,
        allocations: [{ invoice_id: invoice.id, amount_minor: c.inputs.receipt.amount_minor }],
      },
      201,
    )
    await emma.post(`/customer-receipts/${receipt.id}/submit`)
    await richard.post(`/customer-receipts/${receipt.id}/approve`)
    return { invoiceId: invoice.id }
  } finally {
    await Promise.all([emma.dispose(), james.dispose(), richard.dispose()])
  }
}

/** The TIU contract terms of the demo fixture and scenario C. */
export function tiuTerms(): ContractTerms {
  const c = barC()
  const demo = demo6().tiu.contract
  if (demo.contract_number !== c.inputs.project.contract) throw new Error('The demo TIU contract number differs from scenario C')
  return {
    number: demo.contract_number,
    title: c.inputs.project.name,
    customerCode: c.inputs.customer.code,
    projectCode: c.inputs.project.code,
    valueMinor: demo.contract_value_minor,
    signedOn: demo.signed_on,
    basis: demo.billing_basis,
    retentionRate: demo.retention_rate,
    release1Share: demo.retention_release_1_share,
    defectsMonths: demo.defects_period_months,
    expectedCompletion: demo.expected_completion_on,
  }
}

/** The retention schedule on screen: held, due after more than one year and the two tranches. */
export async function expectSchedule(
  page: Page,
  expected: { heldMinor: number; dueAfterYearMinor: number; tranches: { amountMinor: number; status: 'Expected, not yet released' | 'Released' }[] },
  code: string,
  fmt: Formatter,
): Promise<void> {
  await expect(page.getByTestId('retention-held').locator('dd')).toHaveText(fmt(expected.heldMinor, code))
  await expect(page.getByTestId('retention-due-after-one-year').locator('dd')).toHaveText(fmt(expected.dueAfterYearMinor, code))
  const rows = page.getByTestId('retention-tranches').locator('tbody tr, li[data-testid="list-card"]')
  await expect(rows).toHaveCount(expected.tranches.length)
  for (const [index, tranche] of expected.tranches.entries()) {
    await expect(rows.nth(index), `tranche ${index + 1} amount`).toContainText(fmt(tranche.amountMinor, code))
    await expect(rows.nth(index), `tranche ${index + 1} status`).toContainText(tranche.status)
  }
}

/** The lines of a posted journal (C-J3 .. C-J6) each carry the release invoice as their reference, when it names one (the invoice numbers are in the YAML). */
export async function expectJournalReferences(page: Page, invoice: string, lineCount: number): Promise<void> {
  const region = page.getByRole('region', { name: /^Lines of / })
  const rows = region.locator('tbody tr')
  await expect(rows).toHaveCount(lineCount)
  for (let index = 0; index < lineCount; index += 1) await expect(rows.nth(index).locator('td').nth(6), `line ${index + 1} reference`).toContainText(invoice)
}

// ---- Dates read from the YAML --------------------------------------------------------------------------------------------------------------

/** "retention_held_2026_10_31_minor" -> "2026-10-31": the date a bar figure's name carries. */
export function keyDate(key: string): string {
  const match = /(\d{4})_(\d{2})_(\d{2})/.exec(key)
  if (!match) throw new Error(`No date in the bar figure name ${key}`)
  return `${match[1]}-${match[2]}-${match[3]}`
}

/** Calendar-month arithmetic on an ISO date (the day is kept, clamped to the month's last day). */
export function addMonthsIso(iso: string, months: number): string {
  const [year = 0, month = 1, day = 1] = iso.split('-').map(Number)
  const index = year * 12 + (month - 1) + months
  const y = Math.floor(index / 12)
  const m = (index % 12) + 1
  const last = new Date(Date.UTC(y, m, 0)).getUTCDate()
  return `${y}-${String(m).padStart(2, '0')}-${String(Math.min(day, last)).padStart(2, '0')}`
}

/** The id and name of the financial period of the company that holds `date`. */
export async function periodHolding(page: Page, entity: string, date: string): Promise<{ id: number; name: string }> {
  const periods = await apiGet<{ id: number; name: string; start_date: string; end_date: string }[]>(page, `/financial-periods?company_id=${await currentCompanyId(page, entity)}`)
  const found = periods.find((period) => period.start_date <= date && date <= period.end_date)
  if (!found) throw new Error(`No financial period holds ${date}`)
  return found
}
