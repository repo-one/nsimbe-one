import { mkdirSync } from 'node:fs'
import path from 'node:path'
import { expect, test, type Locator, type Page } from '@playwright/test'
import { expectNoOverflow, moneyFormatter } from './support/d3'
import { apiAs, expectVisibleFocus, rowWith, tabTo, type UserApi } from './support/d4'
import { D6_USERS, PROJECT_TABS, barC, barF, demo6, expectFFigures, requireDaySixState } from './support/d6'
import { SCREENSHOT_DIR } from './support/paths'
import { apiGet, apiLogin, expectNoSeriousAxe, isMobile, settled } from './support/helpers'

/**
 * Day 6 screens at all four viewports, read-only: the portfolio and every Project Finance tab (no horizontal page overflow, axe, the
 * main content), the loading, empty, error-with-retry and permission-restricted states, keyboard reachability of the main actions,
 * touch targets at 390 px and the group view asking for an entity. It reads what spec 20 (desktop-1920, state-changing) left in the
 * shared database: BTH with its budget, take-on, POs, forecast, pending variation and WIP, and TIU with release 1 (C-J3). It posts,
 * prepares and approves nothing: the pending variation VO-BTH-001 stays pending (its Approve is only opened and cancelled).
 */
const f = barF()
const c = barC()
const demo = demo6()
const entity = f.entity
const AS_AT = f.inputs.reporting_date
const release1 = c.inputs.retention_release_1
const baseUrlOf = (testInfo: { project: { use: { baseURL?: string } } }) => testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174'

interface Ids {
  bth: number
  tiu: number
  tiuContract: number
  releaseId: number
  /** An MCUK project with no budget, take-on, forecast, cost, billing or commitment: the empty states. */
  empty: number
  emptyCode: string
}

let found: Promise<Ids> | undefined

async function findIds(baseURL: string): Promise<Ids> {
  found ??= (async () => {
    const api: UserApi = await apiAs(baseURL, D6_USERS.controller)
    try {
      const { bthId, tiuId } = await requireDaySixState(api, entity)
      const companies = await api.get<{ id: number; code: string }[]>('/companies')
      const company = companies.find((candidate) => candidate.code === entity)
      if (!company) throw new Error(`Company ${entity} not found`)
      const overview = await api.get<{ items: { contract_id: number; contract_number: string }[] }>(`/retention?company_id=${company.id}&as_at=${release1.certificate_date}`)
      const tiuContract = overview.items.find((item) => item.contract_number === demo.tiu.contract.contract_number)
      if (!tiuContract) throw new Error('The TIU contract is not in the retention overview: spec 20 has not run')
      const schedule = await api.get<{ releases: { id: number; certificate_number: string }[] }>(`/contracts/${tiuContract.contract_id}/retention?as_at=${release1.certificate_date}`)
      const release = schedule.releases.find((entry) => entry.certificate_number === release1.certificate)
      if (!release) throw new Error(`Release ${release1.certificate} is missing: spec 20 has not run`)
      const projects = await api.get<{ id: number; code: string }[]>(`/projects?company_id=${company.id}`)
      let empty: { id: number; code: string } | undefined
      for (const project of projects) {
        if (project.id === bthId || project.id === tiuId) continue
        const [budgets, takeOns, forecasts, finance] = await Promise.all([
          api.get<{ total: number }>(`/projects/${project.id}/budgets`),
          api.get<{ total: number }>(`/projects/${project.id}/take-on`),
          api.get<{ total: number }>(`/projects/${project.id}/forecasts`),
          api.get<{ figures: Record<string, number | null> }>(`/projects/${project.id}/finance?as_at=${AS_AT}`),
        ])
        const quiet = ['actual_cost_to_date_minor', 'open_commitments_minor', 'billed_to_date_minor'].every((key) => (finance.figures[key] ?? 0) === 0)
        if (budgets.total === 0 && takeOns.total === 0 && forecasts.total === 0 && quiet) {
          empty = project
          break
        }
      }
      if (!empty) throw new Error('No MCUK project is free of Day 6 data: the empty states cannot be shown')
      return { bth: bthId, tiu: tiuId, tiuContract: tiuContract.contract_id, releaseId: release.id, empty: empty.id, emptyCode: empty.code }
    } finally {
      await api.dispose()
    }
  })()
  return found
}

async function shot(page: Page, name: string, testInfo: { project: { name: string } }): Promise<void> {
  mkdirSync(SCREENSHOT_DIR, { recursive: true })
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `d6-${name}-${testInfo.project.name}.png`), animations: 'disabled', caret: 'hide' })
}

async function visit(page: Page, user: string, route: string): Promise<void> {
  await apiLogin(page, user)
  await page.goto(route)
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
  await settled(page)
  await page.evaluate(() => document.fonts.ready)
}

const MIN_TOUCH = 43.5

async function expectTouchHeight(target: Locator, label: string): Promise<void> {
  await target.scrollIntoViewIfNeeded()
  const box = await target.boundingBox()
  expect(box?.height ?? 0, `${label} is at least 44px tall`).toBeGreaterThanOrEqual(MIN_TOUCH)
}

// ---- Portfolio and every tab ------------------------------------------------------------------------------------------------------------

test('d6 portfolio: BTH and the retention overview render, with the as-at date, the currency statement and no sideways scroll', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.controller, `/projects?entity=${entity}&as_at=${AS_AT}`)
  await expect(page.getByRole('heading', { level: 1, name: 'Project Finance' })).toBeVisible()
  await expect(page.getByLabel('As at', { exact: true })).toHaveValue(AS_AT)
  await expect(page.getByText(`Every amount is in ${f.functional_currency}, the functional currency of this entity.`).or(page.getByText(`Every figure is in ${f.functional_currency}, the functional currency of this entity.`)).first()).toBeVisible()
  const { fmt, functional } = await moneyFormatter(page, entity)
  const row = rowWith(page.getByTestId('portfolio-table'), f.inputs.project.code)
  await expect(row).toHaveCount(1)
  await expect(row).toContainText(fmt(f.inputs.contract_value_minor, functional))
  await expect(row).toContainText('Overrun: actual plus committed is over budget')
  await expect(page.getByRole('heading', { level: 2, name: 'Retention held by customers' })).toBeVisible()
  await expect(page.getByTestId('company-retention-held')).toBeVisible()
  await expectNoOverflow(page, 'portfolio')
  await expectNoSeriousAxe(page, testInfo, 'd6-portfolio')
  await shot(page, 'portfolio', testInfo)
})

const TAB_MARKERS: { tab: (typeof PROJECT_TABS)[number]; ready: (page: Page) => Locator }[] = [
  { tab: PROJECT_TABS[0], ready: (page) => page.getByTestId('pf-contract_value_minor') },
  { tab: PROJECT_TABS[1], ready: (page) => page.getByTestId('cost-report') },
  { tab: PROJECT_TABS[2], ready: (page) => page.getByTestId('commit-open') },
  { tab: PROJECT_TABS[3], ready: (page) => page.getByTestId('billed-total') },
  { tab: PROJECT_TABS[4], ready: (page) => page.getByTestId('variation-VO-BTH-001') },
  { tab: PROJECT_TABS[5], ready: (page) => page.getByRole('heading', { level: 3, name: /^Forecast dated/ }) },
  { tab: PROJECT_TABS[6], ready: (page) => page.locator('[data-testid^="budget-total-"]') },
  { tab: PROJECT_TABS[7], ready: (page) => page.getByRole('heading', { level: 2, name: 'No retention on this project' }).or(page.getByText('No retention on this project')) },
]

for (const { tab, ready } of TAB_MARKERS) {
  test(`d6 BTH ${tab.label}: renders its content, no sideways scroll, no serious axe violation`, async ({ page }, testInfo) => {
    const ids = await findIds(baseUrlOf(testInfo))
    await visit(page, D6_USERS.controller, `/projects/${ids.bth}/${tab.path}?entity=${entity}&as_at=${AS_AT}`)
    await expect(page.getByRole('heading', { level: 1 })).toContainText(`${f.inputs.project.code} - ${f.inputs.project.name}: ${tab.label}`)
    await expect(page.getByRole('navigation', { name: 'Project finance sections' }).getByRole('link')).toHaveText(PROJECT_TABS.map((entry) => entry.label))
    await expect(page.getByRole('navigation', { name: 'Project finance sections' }).getByRole('link', { name: tab.label, exact: true })).toHaveAttribute('aria-current', 'page')
    await expect(ready(page).first()).toBeVisible()
    await expect(page.getByTestId('restricted-state')).toHaveCount(0)
    await expectNoOverflow(page, `BTH ${tab.label}`)
    await expectNoSeriousAxe(page, testInfo, `d6-bth-${tab.path}`)
    if (tab.path === 'summary') {
      // At every width the Summary shows the 24 bar figures (the cards of narrow screens are not allowed to hide any).
      const { fmt, functional } = await moneyFormatter(page, entity)
      expect(await expectFFigures(page, fmt, functional)).toBe(Object.keys(f.expected.figures).length)
      await shot(page, 'bth-summary', testInfo)
    }
    if (tab.path === 'costs') await shot(page, 'bth-costs', testInfo)
  })
}

test('d6 TIU retention: the schedule, the release with its journal and the release detail render at this width', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.financeManager, `/projects/${ids.tiu}/retention?entity=${entity}&as_at=${release1.certificate_date}`)
  const { fmt, functional } = await moneyFormatter(page, entity)
  await expect(page.getByTestId('retention-held').locator('dd')).toHaveText(fmt(c.expected.figures.retention_held_after_release_1_minor, functional))
  await expect(page.getByTestId('retention-tranches')).toBeVisible()
  await expect(page.getByTestId('retention-releases')).toContainText(release1.certificate)
  await expect(page.getByTestId('retention-releases')).toContainText(release1.release_invoice)
  await expect(page.getByTestId('retention-disclosure')).toContainText('more than one year')
  await expectNoOverflow(page, 'TIU retention')
  await expectNoSeriousAxe(page, testInfo, 'd6-tiu-retention')
  await shot(page, 'tiu-retention', testInfo)
  await page.goto(`/projects/${ids.tiu}/retention/releases/${ids.releaseId}?entity=${entity}`)
  await expect(page.getByTestId('release-certificate')).toHaveText(release1.certificate)
  await settled(page)
  await expect(page.getByTestId('release-amount').locator('dd')).toHaveText(fmt(c.expected.figures.release_1_2026_11_20_minor, functional))
  await expect(page.getByTestId('release-held-after').locator('dd')).toHaveText(fmt(c.expected.figures.retention_held_after_release_1_minor, functional))
  await expect(page.locator('a[href*="/gl/journals/"]').first()).toBeVisible()
  await expectNoOverflow(page, 'TIU release detail')
  await expectNoSeriousAxe(page, testInfo, 'd6-tiu-release-detail')
})

test('d6 the journal of release 1 shows its lines at this width and names the project on the 1110 line', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.financeManager, `/projects/${ids.tiu}/retention/releases/${ids.releaseId}?entity=${entity}`)
  await page.locator('a[href*="/gl/journals/"]').first().click()
  await expect(page.getByTestId('journal-number')).toBeVisible()
  await settled(page)
  await expect(page.getByTestId('journal-source')).toContainText(release1.release_invoice)
  await expect(page.getByRole('region', { name: /^Lines of / }).or(page.getByRole('list', { name: /^Lines of / })).first()).toContainText(c.inputs.project.code)
  await expectNoOverflow(page, 'C-J3 journal')
  await expectNoSeriousAxe(page, testInfo, 'd6-journal-c-j3')
  await shot(page, 'journal-c-j3', testInfo)
})

// ---- Empty states: an MCUK project with no Day 6 data ----------------------------------------------------------------------------------

const EMPTY_TABS: { tab: (typeof PROJECT_TABS)[number]; texts: string[] }[] = [
  { tab: PROJECT_TABS[1], texts: ['No actual cost lines'] },
  { tab: PROJECT_TABS[2], texts: ['No open purchase-order commitments'] },
  { tab: PROJECT_TABS[3], texts: ['Nothing billed yet', 'No valuations yet'] },
  { tab: PROJECT_TABS[4], texts: ['No variations yet'] },
  { tab: PROJECT_TABS[5], texts: ['No forecasts yet'] },
  { tab: PROJECT_TABS[6], texts: ['No budget yet', 'No take-on'] },
  { tab: PROJECT_TABS[7], texts: ['No retention on this project'] },
]

for (const { tab, texts } of EMPTY_TABS) {
  test(`d6 empty state: a project with no Day 6 data says so on ${tab.label}`, async ({ page }, testInfo) => {
    const ids = await findIds(baseUrlOf(testInfo))
    await visit(page, D6_USERS.controller, `/projects/${ids.empty}/${tab.path}?entity=${entity}&as_at=${AS_AT}`)
    for (const text of texts) await expect(page.getByText(text, { exact: true }).first()).toBeVisible()
    await expect(page.getByTestId('restricted-state')).toHaveCount(0)
    await expectNoOverflow(page, `empty ${tab.label}`)
    await expectNoSeriousAxe(page, testInfo, `d6-empty-${tab.path}`)
    if (tab.path === 'budget') await shot(page, 'empty-budget', testInfo)
  })
}

test('d6 empty state: the Summary of a project with no data shows zeros and says "Not defined" where a ratio cannot be taken, never 0', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.controller, `/projects/${ids.empty}/summary?entity=${entity}&as_at=${AS_AT}`)
  const { fmt, functional } = await moneyFormatter(page, entity)
  await expect(page.getByTestId('pf-original_budget_minor').locator('dd')).toHaveText(fmt(0, functional))
  await expect(page.getByTestId('pf-actual_cost_to_date_minor').locator('dd')).toHaveText(fmt(0, functional))
  await expect(page.getByTestId('pf-original_margin_pct').locator('dd')).toContainText('Not defined')
  await expect(page.getByTestId('forecast-source')).toHaveText('No approved forecast on or before this date: the uncommitted estimate is 0.')
  await expectNoOverflow(page, 'empty summary')
  await expectNoSeriousAxe(page, testInfo, 'd6-empty-summary')
})

// ---- Loading and error states ------------------------------------------------------------------------------------------------------------

test('d6 loading state: the portfolio shows a busy placeholder while the figures load, then the table', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await apiLogin(page, D6_USERS.controller)
  await page.route('**/api/v1/project-finance?*', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500))
    await route.continue()
  })
  await page.goto(`/projects?entity=${entity}&as_at=${AS_AT}`)
  await expect(page.locator('[aria-busy="true"]').first()).toBeVisible()
  await expectNoOverflow(page, 'loading state')
  await expectNoSeriousAxe(page, testInfo, 'd6-loading-portfolio')
  await expect(page.getByTestId('portfolio-table')).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0)
})

test('d6 error state: a failed portfolio load says so and Retry recovers', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await apiLogin(page, D6_USERS.controller)
  let failing = true
  await page.route('**/api/v1/project-finance?*', async (route) => {
    if (failing) await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: { code: 'internal_error', message: 'Something went wrong.' } }) })
    else await route.continue()
  })
  await page.goto(`/projects?entity=${entity}&as_at=${AS_AT}`)
  const alert = page.getByRole('alert').filter({ hasText: 'Could not load the project portfolio' })
  await expect(alert).toBeVisible()
  await expect(page.getByTestId('portfolio-table')).toHaveCount(0)
  await expectNoOverflow(page, 'error state')
  await expectNoSeriousAxe(page, testInfo, 'd6-error-portfolio')
  await shot(page, 'error-portfolio', testInfo)
  failing = false
  await alert.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByTestId('portfolio-table')).toBeVisible()
  await expect(alert).toHaveCount(0)
})

test('d6 error state: a failed project summary load says so and Retry recovers (no figure is shown meanwhile)', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await apiLogin(page, D6_USERS.controller)
  let failing = true
  await page.route('**/api/v1/projects/*/finance?*', async (route) => {
    if (failing) await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: { code: 'internal_error', message: 'Something went wrong.' } }) })
    else await route.continue()
  })
  await page.goto(`/projects/${ids.bth}/summary?entity=${entity}&as_at=${AS_AT}`)
  const alert = page.getByRole('alert').filter({ hasText: 'Could not load the project summary' })
  await expect(alert).toBeVisible()
  await expect(page.getByTestId('pf-contract_value_minor')).toHaveCount(0)
  await expectNoOverflow(page, 'summary error state')
  failing = false
  await alert.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByTestId('pf-contract_value_minor')).toBeVisible()
  await expect(alert).toHaveCount(0)
})

// ---- Restricted and read-only roles ----------------------------------------------------------------------------------------------------------

const RESTRICTED = [
  { name: 'portfolio-ap-officer', user: D6_USERS.apOfficer, route: () => '/projects', entity },
  { name: 'summary-ap-officer', user: D6_USERS.apOfficer, route: (ids: Ids) => `/projects/${ids.bth}/summary`, entity },
  { name: 'costs-ap-officer', user: D6_USERS.apOfficer, route: (ids: Ids) => `/projects/${ids.bth}/costs`, entity },
  { name: 'retention-ap-officer', user: D6_USERS.apOfficer, route: (ids: Ids) => `/projects/${ids.tiu}/retention`, entity },
  { name: 'portfolio-employee', user: D6_USERS.employee, route: () => '/projects', entity: 'MPME' },
  { name: 'summary-ar-officer', user: D6_USERS.arOfficer, route: (ids: Ids) => `/projects/${ids.bth}/summary`, entity },
  { name: 'budget-ar-officer', user: D6_USERS.arOfficer, route: (ids: Ids) => `/projects/${ids.bth}/budget`, entity },
]

for (const screen of RESTRICTED) {
  test(`d6 restricted: ${screen.name} shows the restricted state and no figure`, async ({ page }, testInfo) => {
    const ids = await findIds(baseUrlOf(testInfo))
    await visit(page, screen.user, `${screen.route(ids)}?entity=${screen.entity}&as_at=${AS_AT}`)
    const restricted = page.getByTestId('restricted-state').first()
    await expect(restricted).toBeVisible()
    await expect(restricted).toContainText('is restricted')
    await expect(page.locator('[data-testid^="pf-"]')).toHaveCount(0)
    await expect(page.getByTestId('portfolio-table')).toHaveCount(0)
    await expectNoOverflow(page, `restricted ${screen.name}`)
    await expectNoSeriousAxe(page, testInfo, `d6-restricted-${screen.name}`)
    if (screen.name === 'portfolio-ap-officer') await shot(page, 'restricted-portfolio', testInfo)
  })
}

test('d6 restricted: the server refuses Project Finance data to roles without the right (403)', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  const companies = await (async () => {
    await apiLogin(page, D6_USERS.controller)
    return apiGet<{ id: number; code: string }[]>(page, '/companies')
  })()
  const mcuk = companies.find((company) => company.code === entity)?.id
  if (!mcuk) throw new Error('MCUK not found')
  const routes = [`/project-finance?company_id=${mcuk}&as_at=${AS_AT}`, `/projects/${ids.bth}/finance?as_at=${AS_AT}`, `/projects/${ids.bth}/cost-report?as_at=${AS_AT}`, `/projects/${ids.bth}/budgets`, `/projects/${ids.bth}/take-on`, `/projects/${ids.bth}/forecasts`, `/projects/${ids.bth}/variations?as_at=${AS_AT}`, `/retention?company_id=${mcuk}&as_at=${AS_AT}`, `/contracts/${ids.tiuContract}/retention?as_at=${AS_AT}`]
  await apiLogin(page, D6_USERS.apOfficer)
  for (const route of routes) expect((await page.request.get(`/api/v1${route}`)).status(), `GET ${route} as an AP officer`).toBe(403)
  await apiLogin(page, D6_USERS.employee)
  for (const route of routes) expect((await page.request.get(`/api/v1${route}`)).status(), `GET ${route} as an MPME employee`).toBeGreaterThanOrEqual(403)
  // The AR officer may prepare releases (and so read retention) but sees no project figures.
  await apiLogin(page, D6_USERS.arOfficer)
  expect((await page.request.get(`/api/v1/projects/${ids.bth}/finance?as_at=${AS_AT}`)).status(), 'AR officer: project figures').toBe(403)
  expect((await page.request.get(`/api/v1/retention?company_id=${mcuk}&as_at=${AS_AT}`)).status(), 'AR officer: retention').toBe(200)
})

test('d6 permissions: the AR officer sees only the retention overview on the portfolio, and the TIU retention schedule', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.arOfficer, `/projects?entity=${entity}&as_at=${release1.certificate_date}`)
  await expect(page.getByText('Your role can prepare retention releases but does not include the project portfolio, so only retention is shown.')).toBeVisible()
  await expect(page.getByTestId('portfolio-table')).toHaveCount(0)
  await expect(page.getByTestId('company-retention-held')).toBeVisible()
  await visit(page, D6_USERS.arOfficer, `/projects/${ids.tiu}/retention?entity=${entity}&as_at=${release1.certificate_date}`)
  await expect(page.getByTestId('retention-held')).toBeVisible()
  await expectNoOverflow(page, 'AR officer retention')
  await expectNoSeriousAxe(page, testInfo, 'd6-ar-officer-retention')
})

test('d6 permissions: the auditor reads the budget and the variations but has nothing to prepare or approve', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.auditor, `/projects/${ids.bth}/budget?entity=${entity}&as_at=${AS_AT}`)
  await expect(page.locator('[data-testid^="budget-total-"]')).toBeVisible()
  await expect(page.getByRole('button', { name: /^(Create|Record|Approve|Reject|Prepare)/ })).toHaveCount(0)
  await visit(page, D6_USERS.auditor, `/projects/${ids.bth}/variations?entity=${entity}&as_at=${AS_AT}`)
  await expect(page.getByTestId('variation-VO-BTH-001')).toBeVisible()
  await expect(page.getByRole('button', { name: /^(New|Approve|Reject)/ })).toHaveCount(0)
  await expect(page.getByText('Waiting for a user who may approve it.')).toBeVisible()
})

test('d6 permissions: the project accountant may prepare a variation but not approve one; the preparer of the pending variation is told why she cannot', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.preparer, `/projects/${ids.bth}/variations?entity=${entity}&as_at=${AS_AT}`)
  await expect(page.getByRole('button', { name: 'New variation' })).toBeVisible()
  await expect(page.getByRole('button', { name: /^Approve/ })).toHaveCount(0)
  await expect(page.getByText('Waiting for a user who may approve it.')).toBeVisible()
  await visit(page, D6_USERS.projectManager, `/projects/${ids.bth}/variations?entity=${entity}&as_at=${AS_AT}`)
  await expect(page.getByTestId('sod-note')).toContainText('You prepared this variation VO-BTH-001')
  await expect(page.getByRole('button', { name: /^Approve/ })).toHaveCount(0)
})

test('d6 permissions: the finance manager is offered Approve and Reject on the pending variation, and sees it in Approvals (nothing is approved)', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.financeManager, `/projects/${ids.bth}/variations?entity=${entity}&as_at=${AS_AT}`)
  await expect(page.getByRole('button', { name: 'Approve variation VO-BTH-001', exact: true })).toBeEnabled()
  await expect(page.getByRole('button', { name: 'Reject variation VO-BTH-001', exact: true })).toBeEnabled()
  await expect(page.getByTestId('variation-effect-VO-BTH-001')).toContainText('Not approved')
  await visit(page, D6_USERS.financeManager, `/approvals?entity=${entity}`)
  await expect(page.getByTestId('approvals-total')).toBeVisible()
  await expect(page.getByRole('link', { name: 'VO-BTH-001', exact: true })).toBeVisible()
})

// ---- Group view -----------------------------------------------------------------------------------------------------------------------------------

test('d6 group view: the portfolio and a project page ask for an entity', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  for (const route of ['/projects', `/projects/${ids.bth}/summary`]) {
    await visit(page, D6_USERS.groupFd, `${route}?entity=GROUP`)
    await expect(page.getByRole('heading', { level: 2, name: 'Choose an entity' })).toBeVisible()
    const companies = await apiGet<{ code: string }[]>(page, '/companies')
    for (const company of companies) await expect(page.getByRole('link', { name: new RegExp(`^${company.code} - `) })).toBeVisible()
    await expect(page.locator('[data-testid^="pf-"]')).toHaveCount(0)
    await expectNoOverflow(page, `group ${route}`)
    await expectNoSeriousAxe(page, testInfo, `d6-group-${route.slice(1).replaceAll('/', '-')}`)
  }
})

// ---- Keyboard --------------------------------------------------------------------------------------------------------------------------------------

test('d6 keyboard: the project tabs are reached with Tab and opened with Enter', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.controller, `/projects/${ids.bth}/summary?entity=${entity}&as_at=${AS_AT}`)
  const tab = page.getByRole('navigation', { name: 'Project finance sections' }).getByRole('link', { name: 'Costs', exact: true })
  await tabTo(page, tab, 150)
  await expectVisibleFocus(tab, 'Costs tab')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`/projects/${ids.bth}/costs`))
  await expect(page.getByRole('heading', { level: 1 })).toContainText(': Costs')
})

test('d6 keyboard: the as-at date and the category filter are reachable and operable by keyboard', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.controller, `/projects/${ids.bth}/costs?entity=${entity}&as_at=${AS_AT}`)
  const asAt = page.getByLabel('As at', { exact: true })
  await tabTo(page, asAt, 150)
  await expectVisibleFocus(asAt, 'As at date')
  const filter = page.getByLabel('Category', { exact: true })
  await tabTo(page, filter, 150)
  await expectVisibleFocus(filter, 'Category filter')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await expect(page.getByTestId('actual-lines')).toBeVisible()
})

test('d6 keyboard: the approver reaches Approve on the pending variation; its confirmation opens with Enter and closes with Escape (nothing is approved)', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.financeManager, `/projects/${ids.bth}/variations?entity=${entity}&as_at=${AS_AT}`)
  const approve = page.getByRole('button', { name: 'Approve variation VO-BTH-001', exact: true })
  await tabTo(page, approve, 150)
  await expectVisibleFocus(approve, 'Approve')
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'Approve variation VO-BTH-001?' })
  await expect(dialog).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.reload()
  await expect(page.getByTestId('variation-effect-VO-BTH-001')).toContainText('Not approved')
})

test('d6 keyboard: the preparer reaches "Create the original budget" and opens the form with Enter; the first box takes focus order', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.preparer, `/projects/${ids.empty}/budget?entity=${entity}&as_at=${AS_AT}`)
  const create = page.getByRole('button', { name: 'Create the original budget' })
  await tabTo(page, create, 150)
  await expectVisibleFocus(create, 'Create the original budget')
  await page.keyboard.press('Enter')
  const form = page.getByRole('form', { name: 'Create the original budget' })
  await expect(form).toBeVisible()
  const materials = form.getByLabel('Materials (GBP) (optional)', { exact: true })
  await tabTo(page, materials, 40)
  await page.keyboard.type('1.00')
  await expect(page.getByTestId('budget-form-total')).toContainText('1.00')
  // Nothing is saved: the form is cancelled by keyboard.
  const cancel = form.getByRole('button', { name: 'Cancel', exact: true })
  await tabTo(page, cancel, 80)
  await page.keyboard.press('Enter')
  await expect(form).toHaveCount(0)
})

// ---- Touch targets at 390 px --------------------------------------------------------------------------------------------------------------------

test('d6 touch targets (390 px): the project tabs, the date field and the main actions are at least 44 px tall', async ({ page }, testInfo) => {
  test.skip(!isMobile(testInfo), 'Narrow screens only')
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D6_USERS.financeManager, `/projects/${ids.bth}/variations?entity=${entity}&as_at=${AS_AT}`)
  const tabs = page.getByRole('navigation', { name: 'Project finance sections' }).getByRole('link')
  for (const link of await tabs.all()) await expectTouchHeight(link, `${await link.innerText()} tab`)
  await expectTouchHeight(page.getByLabel('As at', { exact: true }), 'As at date')
  for (const name of ['Approve variation VO-BTH-001', 'Reject variation VO-BTH-001']) await expectTouchHeight(page.getByRole('button', { name, exact: true }), name)
  await visit(page, D6_USERS.preparer, `/projects/${ids.empty}/budget?entity=${entity}&as_at=${AS_AT}`)
  const create = page.getByRole('button', { name: 'Create the original budget' })
  await expectTouchHeight(create, 'Create the original budget')
  await create.click()
  const form = page.getByRole('form', { name: 'Create the original budget' })
  await expectTouchHeight(form.getByLabel('Materials (GBP) (optional)', { exact: true }), 'Materials box')
  await expectTouchHeight(form.getByRole('button', { name: 'Prepare budget', exact: true }), 'Prepare budget')
  await expectTouchHeight(form.getByRole('button', { name: 'Cancel', exact: true }), 'Cancel')
  await expectNoOverflow(page, 'budget form')
  await visit(page, D6_USERS.arOfficer, `/projects/${ids.tiu}/retention?entity=${entity}&as_at=${release1.certificate_date}`)
  const prepare = page.getByRole('button', { name: 'Prepare a release' })
  if ((await prepare.count()) > 0) await expectTouchHeight(prepare, 'Prepare a release')
  // Narrow screens show the lists as cards, never a clipped table.
  await visit(page, D6_USERS.controller, `/projects/${ids.bth}/commitments?entity=${entity}&as_at=${AS_AT}`)
  await expect(page.getByRole('list', { name: 'Purchase order lines' }).locator('li[data-testid="list-card"]')).toHaveCount(demo.bth.purchase_orders.length)
})
