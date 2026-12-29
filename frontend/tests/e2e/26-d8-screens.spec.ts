import { expect, test, type Locator, type Page } from '@playwright/test'
import { expectNoOverflow, forcePost } from './support/d3'
import { apiAs, companyIdOf, expectVisibleFocus, tabTo } from './support/d4'
import { D8_USERS, barH, guardH7, journalSpec } from './support/d8'
import { apiLogin, evidenceShot, expectNoSeriousAxe, isMobile, settled } from './support/helpers'

/**
 * Day 8 screens at all four viewports on the shared e2e database, after spec 25 has built the budget, forecast, scenario and the two packs
 * (plan AC12): every Reporting and FP&A page renders its content, with no sideways page scroll and no serious or critical axe violation;
 * the loading, empty, error and restricted states; the project manager sees project profitability but no statement; the auditor reads and
 * exports but has no write control (and the server refuses every write with 403 forbidden, not a 500); keyboard operation of the drill and the
 * workflow buttons; touch targets on the phone. Nothing here changes the ledger or any FP&A record.
 */
const h = barH()
const entity = h.entity
const emptyEntity = 'MIEG'
const range = { from: h.inputs.period.start, to: h.inputs.period.end }
const baseUrlOf = (testInfo: { project: { use: { baseURL?: string } } }) => testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174'
const q = `entity=${entity}`
const statements = `${q}&date_from=${range.from}&date_to=${range.to}`
// H7 on the shared e2e database before and after this file at every viewport: it opens Issue/Return dialogs on the live pack and sends forced POSTs.
guardH7(entity)
const WRITE_BUTTON = /^(New |Create |Submit|Issue|Return|Approve|Reject|Save|Import|Apply|Copy|Check file)/

interface Ids {
  companyId: number
  budget: number
  forecast: number
  draftVersion: number
  scenario: number
  octoberPack: number
  novemberPack: number
}

let found: Promise<Ids> | undefined

/** Finds what spec 25 left; fails loudly, with the order to run, when it has not run. */
async function findIds(baseURL: string): Promise<Ids> {
  found ??= (async () => {
    const order = 'Run spec 25 first, desktop-1920 first, in the same run: npx playwright test tests/e2e/25-reporting-bar-journey.spec.ts tests/e2e/26-d8-screens.spec.ts --project=desktop-1920'
    const api = await apiAs(baseURL, D8_USERS.controller)
    try {
      const companyId = await companyIdOf(api, entity)
      const budgets = await api.get<{ items: { id: number; status: string }[] }>(`/budgets?company_id=${companyId}`)
      const forecasts = await api.get<{ items: { id: number; status: string }[] }>(`/forecasts?company_id=${companyId}`)
      const scenarios = await api.get<{ items: { id: number }[] }>(`/forecast-scenarios?company_id=${companyId}`)
      const packs = await api.get<{ items: { id: number; period: string; status: string }[] }>(`/management-accounts?company_id=${companyId}`)
      const budget = budgets.items.find((item) => item.status === 'approved')
      const forecast = forecasts.items.find((item) => item.status === 'approved')
      const draft = forecasts.items.find((item) => item.status === 'draft')
      const scenario = scenarios.items[0]
      const october = packs.items.find((item) => item.period === h.inputs.period.start.slice(0, 7) && item.status === 'issued')
      const november = packs.items.find((item) => item.period === '2026-11' && item.status === 'in_review')
      if (!budget || !forecast || !draft || !scenario || !october || !november) throw new Error(`Ordering violated: spec 25 has not built the Day 8 demo records. ${order}`)
      return { companyId, budget: budget.id, forecast: forecast.id, draftVersion: draft.id, scenario: scenario.id, octoberPack: october.id, novemberPack: november.id }
    } finally {
      await api.dispose()
    }
  })()
  return found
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

interface Screen {
  name: string
  user: string
  route: (ids: Ids) => string
  heading: string | RegExp
  ready: (page: Page) => Locator
  extra?: (page: Page) => Promise<void>
}

const richard = D8_USERS.controller
const SCREENS: Screen[] = [
  { name: 'trial-balance', user: richard, route: () => `/reports/trial-balance?${statements}`, heading: 'Trial balance', ready: (page) => page.getByTestId('fs-tb-total-dr'), extra: async (page) => expect(page.getByTestId('honesty-notes')).toContainText('unaudited') },
  { name: 'profit-and-loss', user: richard, route: () => `/reports/profit-and-loss?${statements}`, heading: 'Profit and loss', ready: (page) => page.getByTestId('fs-pl-profit_for_period'), extra: async (page) => expect(page.getByTestId('honesty-notes')).toContainText('LCT site costs stay in overheads') },
  { name: 'balance-sheet', user: richard, route: () => `/reports/balance-sheet?${q}&as_at=${range.to}&compare=1`, heading: 'Balance sheet', ready: (page) => page.getByTestId('fs-bs-total_assets'), extra: async (page) => expect(page.getByTestId('fs-bs-retention-due-after-one-year')).toBeVisible() },
  { name: 'cash-flow', user: richard, route: () => `/reports/cash-flow?${statements}`, heading: 'Cash flow', ready: (page) => page.getByTestId('fs-cf-cash_closing') },
  { name: 'profit-and-loss-with-budget', user: richard, route: (ids) => `/reports/profit-and-loss?${statements}&budget_id=${ids.budget}`, heading: 'Profit and loss', ready: (page) => page.getByTestId('budget-note'), extra: async (page) => expect(page.getByTestId('budget-note')).toContainText('Synthetic demonstration budget') },
  { name: 'project-profitability', user: richard, route: () => `/reports/projects?${q}&as_at=${range.to}`, heading: 'Project profitability', ready: (page) => page.getByTestId('tie-out-summary') },
  { name: 'management-accounts', user: richard, route: () => `/reports/management-accounts?${q}`, heading: 'Management accounts', ready: (page) => page.getByRole('link', { name: 'October 2026' }) },
  { name: 'pack-issued', user: richard, route: (ids) => `/reports/management-accounts/${ids.octoberPack}?${q}`, heading: /^Management accounts, October 2026/, ready: (page) => page.getByTestId('pack-section-kpis'), extra: async (page) => expect(page.getByTestId('ledger-change-warning')).toBeVisible() },
  { name: 'pack-in-review', user: richard, route: (ids) => `/reports/management-accounts/${ids.novemberPack}?${q}`, heading: /^Management accounts, November 2026/, ready: (page) => page.getByTestId('pack-section-profit_and_loss'), extra: async (page) => expect(page.getByRole('button', { name: 'Issue pack', exact: true })).toHaveCount(0) },
  { name: 'budgets', user: D8_USERS.fd, route: () => `/fpa/budgets?${q}`, heading: 'Budgets', ready: (page) => page.getByTestId('budget-list') },
  { name: 'budget-approved', user: D8_USERS.fd, route: (ids) => `/fpa/budgets/${ids.budget}?${q}`, heading: 'Budget', ready: (page) => page.getByTestId('budget-grid'), extra: async (page) => expect(page.getByText('Synthetic demonstration budget').first()).toBeVisible() },
  { name: 'variance', user: D8_USERS.fd, route: (ids) => `/fpa/variance?${q}&budget_id=${ids.budget}&from=${range.from.slice(0, 7)}&to=${range.from.slice(0, 7)}`, heading: 'Budget versus actual', ready: (page) => page.getByTestId('va-lines-table'), extra: async (page) => expect(page.getByTestId('va-accounts-table')).toBeVisible() },
  { name: 'forecasts', user: D8_USERS.fd, route: () => `/fpa/forecasts?${q}`, heading: 'Forecasts', ready: (page) => page.getByTestId('forecast-list') },
  { name: 'forecast-approved', user: D8_USERS.fd, route: (ids) => `/fpa/forecasts/${ids.forecast}?${q}`, heading: 'Forecast version', ready: (page) => page.getByTestId('forecast-grid'), extra: async (page) => expect(page.getByTestId('outturn-table')).toBeVisible() },
  { name: 'forecast-draft', user: D8_USERS.preparer, route: (ids) => `/fpa/forecasts/${ids.draftVersion}?${q}`, heading: 'Forecast version', ready: (page) => page.getByTestId('forecast-grid') },
  { name: 'scenarios', user: D8_USERS.fd, route: () => `/fpa/scenarios?${q}`, heading: 'Scenarios', ready: (page) => page.getByTestId('scenario-list') },
  { name: 'scenario', user: D8_USERS.fd, route: (ids) => `/fpa/scenarios/${ids.scenario}?${q}`, heading: 'Scenario', ready: (page) => page.getByTestId('profit-impact'), extra: async (page) => expect(page.getByText('What-if scenario — not a forecast of record').first()).toBeVisible() },
]

for (const screen of SCREENS) {
  test(`d8 ${screen.name}: renders its content, no sideways scroll, no serious axe violation`, async ({ page }, testInfo) => {
    const ids = await findIds(baseUrlOf(testInfo))
    await visit(page, screen.user, screen.route(ids))
    await expect(page.getByRole('heading', { level: 1 }).first()).toContainText(screen.heading)
    await expect(screen.ready(page).first()).toBeVisible()
    await expect(page.getByTestId('restricted-state')).toHaveCount(0)
    await expect(page.getByRole('alert').filter({ hasText: 'Could not load' })).toHaveCount(0)
    if (screen.extra) await screen.extra(page)
    await expectNoOverflow(page, screen.name)
    await expectNoSeriousAxe(page, testInfo, `d8-${screen.name}`)
    if (['trial-balance', 'profit-and-loss', 'project-profitability', 'pack-issued', 'variance', 'scenario'].includes(screen.name)) await evidenceShot(page, `d8-screen-${screen.name}-${testInfo.project.name}`)
  })
}

// ---- Loading, empty, error --------------------------------------------------------------------------------------------------------------

test('d8 loading state: the trial balance shows a busy placeholder while it loads, then the figures', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await apiLogin(page, richard)
  await page.route('**/api/v1/reports/trial-balance?*', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500))
    await route.continue()
  })
  await page.goto(`/reports/trial-balance?${statements}`)
  await expect(page.locator('[aria-busy="true"]').first()).toBeVisible()
  await expectNoOverflow(page, 'loading state')
  await expectNoSeriousAxe(page, testInfo, 'd8-loading-tb')
  await expect(page.getByTestId('fs-tb-total-dr')).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0)
})

test('d8 error state: a failed profit and loss load says so and Retry recovers (no figure is shown meanwhile)', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await apiLogin(page, richard)
  let failing = true
  await page.route('**/api/v1/reports/profit-and-loss?*', async (route) => {
    if (failing) await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: { code: 'internal_error', message: 'Something went wrong.' } }) })
    else await route.continue()
  })
  await page.goto(`/reports/profit-and-loss?${statements}`)
  const alert = page.getByRole('alert').filter({ hasText: 'Could not load the profit and loss' })
  await expect(alert).toBeVisible()
  await expect(page.locator('[data-testid^="fs-pl-"]')).toHaveCount(0)
  await expectNoOverflow(page, 'error state')
  await expectNoSeriousAxe(page, testInfo, 'd8-error-pl')
  failing = false
  await alert.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByTestId('fs-pl-profit_for_period')).toBeVisible()
  await expect(alert).toHaveCount(0)
})

test('d8 error state: a failed budgets load says so and Retry recovers', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await apiLogin(page, D8_USERS.fd)
  let failing = true
  await page.route('**/api/v1/budgets?*', async (route) => {
    if (failing) await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: { code: 'internal_error', message: 'Something went wrong.' } }) })
    else await route.continue()
  })
  await page.goto(`/fpa/budgets?${q}`)
  const alert = page.getByRole('alert').filter({ hasText: /Could not load/ })
  await expect(alert.first()).toBeVisible()
  await expect(page.getByTestId('budget-list')).toHaveCount(0)
  await expectNoSeriousAxe(page, testInfo, 'd8-error-budgets')
  failing = false
  await alert.first().getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByTestId('budget-list')).toBeVisible()
})

// The last element is true for a statement: the empty state replaces the whole statement, so no statement line, subtotal or total is rendered at all.
for (const [name, route, text, isStatement] of [
  ['trial balance', `/reports/trial-balance?entity=${emptyEntity}&date_from=${range.from}&date_to=${range.to}`, 'No posted journals in this period', true],
  ['profit and loss', `/reports/profit-and-loss?entity=${emptyEntity}&date_from=${range.from}&date_to=${range.to}`, 'No posted journals in this period', true],
  ['balance sheet', `/reports/balance-sheet?entity=${emptyEntity}&as_at=${range.to}`, 'No posted journals in this period', true],
  ['cash flow', `/reports/cash-flow?entity=${emptyEntity}&date_from=${range.from}&date_to=${range.to}`, 'No posted journals in this period', true],
  ['management accounts', `/reports/management-accounts?entity=${emptyEntity}`, 'No management accounts packs yet', false],
  ['budgets', `/fpa/budgets?entity=${emptyEntity}`, 'No budgets yet', false],
  ['budget versus actual', `/fpa/variance?entity=${emptyEntity}`, 'No budget to compare with', false],
  ['forecasts', `/fpa/forecasts?entity=${emptyEntity}`, 'No forecast versions yet', false],
  ['scenarios', `/fpa/scenarios?entity=${emptyEntity}`, 'No scenarios yet', false],
] as const) {
  test(`d8 empty state: ${name} of ${emptyEntity} says there is nothing yet`, async ({ page }, testInfo) => {
    await findIds(baseUrlOf(testInfo))
    await visit(page, D8_USERS.groupFd, route)
    await expect(page.getByText(text, { exact: true }).first()).toBeVisible()
    if (isStatement) await expect(page.locator('[data-testid^="fs-"]'), `empty ${name}: no statement line, subtotal or total is shown`).toHaveCount(0)
    await expectNoOverflow(page, `empty ${name}`)
    await expectNoSeriousAxe(page, testInfo, `d8-empty-${name.replaceAll(' ', '-')}`)
  })
}

test('d8 empty state: the project profitability of an entity with no project says so', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, D8_USERS.groupFd, `/reports/projects?entity=${emptyEntity}&as_at=${range.to}`)
  const summary = page.getByTestId('tie-out-summary')
  const empty = page.getByText('No projects in this entity')
  await expect(summary.or(empty).first()).toBeVisible()
  await expectNoOverflow(page, 'empty projects')
  await expectNoSeriousAxe(page, testInfo, 'd8-empty-projects')
})

// ---- Restricted --------------------------------------------------------------------------------------------------------------------------

const RESTRICTED = [
  { name: 'trial-balance-project-manager', user: D8_USERS.pm, route: `/reports/trial-balance?${statements}`, entity },
  { name: 'profit-and-loss-project-manager', user: D8_USERS.pm, route: `/reports/profit-and-loss?${statements}`, entity },
  { name: 'balance-sheet-project-manager', user: D8_USERS.pm, route: `/reports/balance-sheet?${q}&as_at=${range.to}`, entity },
  { name: 'cash-flow-project-manager', user: D8_USERS.pm, route: `/reports/cash-flow?${statements}`, entity },
  { name: 'management-accounts-project-manager', user: D8_USERS.pm, route: `/reports/management-accounts?${q}`, entity },
  { name: 'budgets-project-manager', user: D8_USERS.pm, route: `/fpa/budgets?${q}`, entity },
  { name: 'forecasts-project-manager', user: D8_USERS.pm, route: `/fpa/forecasts?${q}`, entity },
  { name: 'trial-balance-ap-officer', user: D8_USERS.apOfficer, route: `/reports/trial-balance?${statements}`, entity },
  { name: 'project-profitability-ap-officer', user: D8_USERS.apOfficer, route: `/reports/projects?${q}&as_at=${range.to}`, entity },
  { name: 'budgets-ap-officer', user: D8_USERS.apOfficer, route: `/fpa/budgets?${q}`, entity },
  { name: 'scenarios-ap-officer', user: D8_USERS.apOfficer, route: `/fpa/scenarios?${q}`, entity },
  { name: 'trial-balance-employee', user: D8_USERS.employee, route: `/reports/trial-balance?entity=MPME&date_from=${range.from}&date_to=${range.to}`, entity: 'MPME' },
]
for (const screen of RESTRICTED) {
  test(`d8 restricted: ${screen.name} shows the restricted state and no figure`, async ({ page }, testInfo) => {
    await findIds(baseUrlOf(testInfo))
    await visit(page, screen.user, screen.route)
    const restricted = page.getByTestId('restricted-state').first()
    await expect(restricted).toBeVisible()
    await expect(restricted).toContainText('is restricted')
    await expect(page.locator('[data-testid^="fs-"]')).toHaveCount(0)
    await expect(page.locator('[data-testid^="rp-"]')).toHaveCount(0)
    await expect(page.getByTestId('budget-list')).toHaveCount(0)
    await expectNoOverflow(page, `restricted ${screen.name}`)
    await expectNoSeriousAxe(page, testInfo, `d8-restricted-${screen.name}`)
    if (screen.name === 'trial-balance-project-manager') await evidenceShot(page, `d8-restricted-statements-${testInfo.project.name}`)
  })
}

test('d8 permissions: the project manager sees project profitability and nothing else of Reporting; the server refuses statements, exports and budgets with 403 forbidden', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D8_USERS.pm, `/reports?${q}`)
  await expect(page).toHaveURL(/\/reports\/projects/)
  await expect(page.getByRole('navigation', { name: 'Reporting sections' }).getByRole('link')).toHaveText(['Project profitability'])
  await expect(page.getByTestId('tie-out-summary')).toBeVisible()
  await expect(page.getByTestId('export-csv'), 'no export for a project manager').toHaveCount(0)
  await expect(page.getByTestId('restricted-state')).toHaveCount(0)
  await expectNoOverflow(page, 'pm project profitability')
  await expectNoSeriousAxe(page, testInfo, 'd8-pm-project-profitability')
  const refused = async (route: string) => {
    const response = await page.request.get(`/api/v1${route}`)
    const body = (await response.json()) as { detail?: { code?: string } }
    return { status: response.status(), code: body.detail?.code }
  }
  const company = ids.companyId
  expect(await refused(`/reports/trial-balance?company_id=${company}&date_from=${range.from}&date_to=${range.to}`)).toEqual({ status: 403, code: 'forbidden' })
  expect(await refused(`/reports/profit-and-loss?company_id=${company}&date_from=${range.from}&date_to=${range.to}`)).toEqual({ status: 403, code: 'forbidden' })
  expect(await refused(`/reports/drill?company_id=${company}&statement=pl&line=gross_profit&date_from=${range.from}&date_to=${range.to}`)).toEqual({ status: 403, code: 'forbidden' })
  expect(await refused(`/reports/project-profitability/export?company_id=${company}&format=csv&as_at=${range.to}`)).toEqual({ status: 403, code: 'forbidden' })
  expect(await refused(`/exports?company_id=${company}`)).toEqual({ status: 403, code: 'forbidden' })
  expect(await refused(`/management-accounts/${ids.octoberPack}`)).toEqual({ status: 403, code: 'forbidden' })
  expect(await refused(`/budgets?company_id=${company}`)).toEqual({ status: 403, code: 'forbidden' })
  const projects = await page.request.get(`/api/v1/reports/project-profitability?company_id=${company}&as_at=${range.to}`)
  expect(projects.status(), 'the project manager may read project profitability').toBe(200)
  expect(((await projects.json()) as { allowed_actions: string[] }).allowed_actions, 'and may not export it').toEqual([])
})

// ---- The auditor: reads and exports, changes nothing -------------------------------------------------------------------------------------

test('d8 read-only: the auditor reads statements, packs and FP&A, can export, and is offered no write control anywhere', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D8_USERS.auditor, `/reports/trial-balance?${statements}`)
  await expect(page.getByTestId('fs-tb-total-dr')).toBeVisible()
  await expect(page.getByTestId('export-csv')).toBeVisible()
  const pages: [string, string][] = [
    ['budgets', `/fpa/budgets?${q}`],
    ['budget', `/fpa/budgets/${ids.budget}?${q}`],
    ['forecasts', `/fpa/forecasts?${q}`],
    ['forecast draft', `/fpa/forecasts/${ids.draftVersion}?${q}`],
    ['scenarios', `/fpa/scenarios?${q}`],
    ['scenario', `/fpa/scenarios/${ids.scenario}?${q}`],
    ['packs', `/reports/management-accounts?${q}`],
    ['pack in review', `/reports/management-accounts/${ids.novemberPack}?${q}`],
    ['pack issued', `/reports/management-accounts/${ids.octoberPack}?${q}`],
  ]
  for (const [name, route] of pages) {
    await page.goto(route)
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
    await settled(page)
    await expect(page.getByTestId('restricted-state'), `${name} is readable`).toHaveCount(0)
    await expect(page.getByRole('button', { name: WRITE_BUTTON }), `${name}: no write button`).toHaveCount(0)
    await expect(page.locator('textarea:not([readonly]):not([disabled])'), `${name}: no commentary or CSV box`).toHaveCount(0)
    await expect(page.locator('[data-testid^="cell-"] input, input[data-testid^="cell-"]'), `${name}: no editable grid cell`).toHaveCount(0)
  }
  await page.goto(`/reports/management-accounts/${ids.octoberPack}?${q}`)
  await expect(page.getByTestId('export-zip'), 'the auditor may export the pack').toBeVisible()
  await expect(page.getByRole('button', { name: 'Print / save as PDF' })).toBeVisible()
  // Exports are allowed and served; every write is refused with 403 forbidden (a 500 would fail these).
  const csv = await page.request.get(`/api/v1/reports/trial-balance/export?company_id=${ids.companyId}&format=csv&date_from=${range.from}&date_to=${range.to}`)
  expect(csv.status()).toBe(200)
  expect(csv.headers()['content-type']).toContain('text/csv')
  const zip = await page.request.get(`/api/v1/management-accounts/${ids.octoberPack}/export?format=zip`)
  expect(zip.status()).toBe(200)
  expect(zip.headers()['content-type']).toContain('application/zip')
  const writes: [string, Record<string, unknown> | undefined][] = [
    ['/budgets', { company_id: ids.companyId, fiscal_year: 2027, name: 'Auditor budget' }],
    [`/budgets/${ids.budget}/submit`, undefined],
    ['/forecasts', { company_id: ids.companyId, name: 'x', base_budget_id: ids.budget, actuals_through: '2026-10' }],
    [`/forecasts/${ids.draftVersion}/submit`, undefined],
    ['/forecast-scenarios', { company_id: ids.companyId, base_version_id: ids.forecast, name: 'x' }],
    ['/management-accounts', { company_id: ids.companyId, period: '2026-12' }],
    [`/management-accounts/${ids.novemberPack}/issue`, undefined],
    [`/management-accounts/${ids.novemberPack}/return`, { reason: 'Not allowed for an auditor' }],
  ]
  for (const [route, body] of writes) expect(await forcePost(page, route, body), `auditor POST ${route}`).toEqual({ status: 403, code: 'forbidden' })
  const put = await page.request.put(`/api/v1/budgets/${ids.budget}/lines`, { data: { lines: [{ account_code: '4000', period: h.inputs.period.start.slice(0, 7), amount_minor: 100 }] } })
  expect(put.status(), 'auditor PUT budget lines').toBe(403)
  expect(((await put.json()) as { detail: { code: string } }).detail.code).toBe('forbidden')
  await page.goto(`/reports/management-accounts/${ids.octoberPack}?${q}`)
  await settled(page)
  await expectNoSeriousAxe(page, testInfo, 'd8-auditor-pack')
})

// ---- Keyboard ------------------------------------------------------------------------------------------------------------------------

test('d8 keyboard: a statement line is drilled with Tab and Enter down to the ledger entries of an account, and focus moves to the drill-down', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, richard, `/reports/profit-and-loss?${statements}`)
  const subtotal = page.getByRole('button', { name: 'Drill into Gross profit', exact: true })
  await tabTo(page, subtotal, 250)
  await expectVisibleFocus(subtotal, 'Drill into Gross profit')
  await page.keyboard.press('Enter')
  const panel = page.getByTestId('drill-panel')
  await expect(panel).toBeVisible()
  await expect(panel.getByRole('heading', { name: /^Drill-down: Gross profit/ })).toBeFocused()
  const component = panel.getByRole('button', { name: 'Drill into Subcontractor costs', exact: true })
  await tabTo(page, component, 60)
  await expectVisibleFocus(component, 'component drill button')
  await page.keyboard.press('Enter')
  await expect(panel.getByRole('heading', { name: /^Drill-down: Gross profit > Subcontractor costs/ })).toBeFocused()
  const account = journalSpec('SC-J1').lines.find((line) => line.side === 'Dr')?.account ?? ''
  const show = panel.getByRole('button', { name: `Show entries of ledger account ${account}`, exact: true })
  await tabTo(page, show, 60)
  await expectVisibleFocus(show, 'Show ledger entries')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId(`drill-entries-${account}`)).toBeVisible()
  await expectNoOverflow(page, 'drill by keyboard')
  await expectNoSeriousAxe(page, testInfo, 'd8-keyboard-drill')
})

test('d8 keyboard: the FD reaches Issue pack and Return pack on the pack in review; each opens with Enter and closes with Escape (nothing is issued)', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D8_USERS.fd, `/reports/management-accounts/${ids.novemberPack}?${q}`)
  const issue = page.getByRole('button', { name: 'Issue pack', exact: true })
  await tabTo(page, issue, 250)
  await expectVisibleFocus(issue, 'Issue pack')
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'Issue the November 2026 pack?' })
  await expect(dialog).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  const giveBack = page.getByRole('button', { name: 'Return pack', exact: true })
  await tabTo(page, giveBack, 250)
  await expectVisibleFocus(giveBack, 'Return pack')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: 'Return the November 2026 pack?' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  const api = await apiAs(baseUrlOf(testInfo), richard)
  try {
    expect((await api.get<{ status: string }>(`/management-accounts/${ids.novemberPack}`)).status, 'nothing was issued or returned').toBe('in_review')
  } finally {
    await api.dispose()
  }
  await page.getByRole('button', { name: 'Issue pack', exact: true }).click()
  await expect(page.getByRole('dialog', { name: 'Issue the November 2026 pack?' })).toBeVisible()
  await expectNoSeriousAxe(page, testInfo, 'd8-issue-dialog')
})

test('d8 keyboard: the preparer reaches Submit on the draft forecast version and the grid cells; the show-zero toggle and the date boxes of a statement take the keyboard', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D8_USERS.preparer, `/fpa/forecasts/${ids.draftVersion}?${q}`)
  const submit = page.getByRole('button', { name: /^Submit for approval \(forecast/ })
  await tabTo(page, submit, 250)
  await expectVisibleFocus(submit, 'Submit forecast')
  const cell = page.locator('input[data-testid^="cell-"]').first()
  await tabTo(page, cell, 250)
  await expectVisibleFocus(cell, 'first editable forecast cell')
  await visit(page, richard, `/reports/profit-and-loss?${statements}`)
  const toggle = page.getByTestId('show-zero')
  await tabTo(page, toggle, 250)
  await expectVisibleFocus(toggle, 'show zero lines')
  await page.keyboard.press('Space')
  await expect(toggle).toBeChecked()
  await settled(page)
  await expect(page).toHaveURL(/show_zero=1/)
})

// ---- Phone: touch targets and the statement as label and amount rows ----------------------------------------------------------------------

test('d8 phone (390 px): statements are label and amount rows, a tap on a line opens its drill-down, and the main controls are at least 44px tall', async ({ page }, testInfo) => {
  test.skip(!isMobile(testInfo), 'The phone layout is checked at the phone width')
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, richard, `/reports/profit-and-loss?${statements}`)
  await expect(page.getByTestId('statement-list')).toBeVisible()
  await expect(page.getByTestId('statement-table')).toHaveCount(0)
  const sections = page.getByRole('navigation', { name: 'Reporting sections' }).getByRole('link')
  for (const [index, link] of (await sections.all()).entries()) await expectTouchHeight(link, `Reporting tab ${index + 1}`)
  await expectTouchHeight(page.getByTestId('show-zero').locator('xpath=..'), 'Show zero lines')
  await expectTouchHeight(page.getByTestId('export-csv'), 'Export CSV')
  await expectTouchHeight(page.getByRole('button', { name: 'Drill into Gross profit', exact: true }), 'the drill button of a statement line')
  await page.getByRole('button', { name: 'Drill into Gross profit', exact: true }).tap()
  await expect(page.getByTestId('drill-panel')).toBeVisible()
  await expectTouchHeight(page.getByTestId('drill-panel').getByRole('button', { name: 'Close drill-down' }), 'Close drill-down')
  await expectNoOverflow(page, 'phone drill')
  await visit(page, D8_USERS.fd, `/reports/management-accounts/${ids.novemberPack}?${q}`)
  for (const name of ['Issue pack', 'Return pack', 'Print / save as PDF']) await expectTouchHeight(page.getByRole('button', { name, exact: true }), name)
  await visit(page, D8_USERS.fd, `/fpa/budgets?${q}`)
  for (const [index, link] of (await page.getByRole('navigation', { name: 'FP&A sections' }).getByRole('link').all()).entries()) await expectTouchHeight(link, `FP&A tab ${index + 1}`)
  await visit(page, D8_USERS.preparer, `/fpa/budgets?${q}`)
  await expectTouchHeight(page.getByRole('button', { name: 'New budget', exact: true }), 'New budget')
})
