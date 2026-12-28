import { expect, test, type Locator, type Page } from '@playwright/test'
import { detailValue, expectGlJournal, idFromUrl, moneyFormatter, openFromApprovals, shownDate, signInAs, switchUser } from './support/d3'
import { apiAs, fullNameOf, rowWith } from './support/d4'
import {
  D6_USERS,
  PROJECT_TABS,
  TAKE_ON_WORDS,
  addMonthsIso,
  approvePoUi,
  approveRecord,
  approveReleaseUi,
  barC,
  barF,
  categoryOf,
  demo6,
  expectFApi,
  expectFFigures,
  expectJournalReferences,
  expectSchedule,
  expectSegregation,
  journalRows,
  keyDate,
  openProjectTab,
  openRetention,
  periodHolding,
  prepareBudgetUi,
  prepareForecastUi,
  prepareReleaseUi,
  prepareTakeOnUi,
  prepareVariationUi,
  prepareWipUi,
  projectIdOf,
  raisePoUi,
  registerContractUi,
  requireDayFiveJourneysFirst,
  sum,
  tiuTerms,
} from './support/d6'
import { apiGet, evidenceShot, expectNoSeriousAxe, settled } from './support/helpers'
import { journalOf, loadScenarioA } from './support/scenarios'

/**
 * Day 6 bar journey, end to end in the real UI with the plan's demo actors: scenario F (the BTH overrun: contract, original
 * budget, take-on, two POs, forecast, a pending variation and the October WIP valuation, then every `expected.figures` key on the
 * Summary tab) and scenario C release 1 (TIU contract, retention schedule at 31 Oct, the PC-TIU-001 release prepared by emma and
 * approved by james, journal C-J3). Every figure, identifier and date comes from scenario-F.yaml, scenario-C.yaml and the non-bar
 * day6_demo.yaml at run time; nothing bar-specific is typed here. Runs once per run, in desktop-1920, after the Day 2-5 journeys.
 *
 * The POs go through the Day 3 procurement UI (hannah raises, james approves). C-J3 (20 Nov 2026) is the only journal this spec posts;
 * F posts none. C-J4 to C-J6 fall in future periods and are walked in spec 22 on a second database.
 */
const f = barF()
const c = barC()
const demo = demo6()
const entity = f.entity
const { project: bthProject } = f.inputs
const release1 = c.inputs.retention_release_1
const journalC1 = journalOf(c.expected.journals, 'C-J1')
const journalC3 = journalOf(c.expected.journals, 'C-J3')
/** Ledger accounts read from the YAML lines: retention (C-J3 credit) and revenue (C-J1 credit). */
const RETENTION_ACCOUNT = journalC3.lines.find((line) => line.side === 'Cr')?.account ?? ''
const REVENUE_ACCOUNT = journalC1.lines.find((line) => line.side === 'Cr')?.account ?? ''
if (RETENTION_ACCOUNT === '' || REVENUE_ACCOUNT === '') throw new Error('The bar names no retention or revenue account')
const heldAtMonthEnd = c.expected.figures.retention_held_2026_10_31_minor
const monthEnd = keyDate('retention_held_2026_10_31_minor')

/** Evidence screenshot of the page as it looks at another width (the viewport is restored afterwards). */
async function shotAt(page: Page, name: string, width: number, height: number, restore: { width: number; height: number }): Promise<void> {
  await page.setViewportSize({ width, height })
  await settled(page)
  await evidenceShot(page, `${name}-${width}`)
  await page.setViewportSize(restore)
  await settled(page)
}

const tdOf = (row: Locator, index: number): Locator => row.locator('td').nth(index)

const CATEGORY_NAME: Record<string, string> = { materials: 'Materials', subcontract: 'Subcontract', labour: 'Labour', plant_and_preliminaries: 'Plant and preliminaries', other: 'Other' }
const tiu = { id: 0, contractId: 0 }

test('bar F and C release 1: contract, budget, take-on, POs, forecast, variation, WIP, the 24 figures, the TIU retention release and C-J3, all in the real UI', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'Bar journeys run once per run, in the desktop-1920 project (the database is shared by all projects)')
  test.setTimeout(1_500_000)
  const baseURL = testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174'
  const viewport = { width: 1920, height: 1080 }
  const shot = (name: string) => evidenceShot(page, `d6-${name}`)
  let fmt: (minor: number, code: string) => string = () => ''
  let functional = ''
  const names: Record<string, string> = {}
  const as = async (username: string) => {
    await switchUser(page, username)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    names[username] = await fullNameOf(page)
  }
  const gbp = (minor: number) => fmt(minor, functional)
  const bth = { id: 0, contractId: 0 }
  let journalsBefore = 0

  await test.step('ordering guard: MCUK holds the Day 2-5 journals and nothing of Day 6 yet', async () => {
    const richard = await apiAs(baseURL, D6_USERS.controller)
    try {
      journalsBefore = (await requireDayFiveJourneysFirst(richard, entity)).length
    } finally {
      await richard.dispose()
    }
    expect(demo.bth.contract.contract_number, 'the demo contract is the bar contract').toBe(bthProject.contract)
    expect(sum(Object.values(demo.bth.budget_lines)), 'the demo budget split adds up to the bar budget').toBe(f.inputs.original_cost_budget_minor)
    expect(sum(Object.values(demo.bth.forecast.lines)), 'the demo forecast split adds up to the bar uncommitted estimate').toBe(f.inputs.uncommitted_estimate_to_complete_minor)
    expect(sum(demo.bth.purchase_orders.map((order) => order.amount_minor)), 'the demo POs add up to the bar open commitments').toBe(f.inputs.open_commitments_minor)
    expect(demo.bth.forecast.forecast_date, 'the forecast is dated the reporting date').toBe(f.inputs.reporting_date)
  })

  await test.step('hannah.doyle registers the BTH contract (interim applications, no retention) in Treasury, Contracts', async () => {
    await signInAs(page, D6_USERS.preparer)
    names[D6_USERS.preparer] = await fullNameOf(page)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    expect(functional).toBe(f.functional_currency)
    const registered = await registerContractUi(
      page,
      {
        number: demo.bth.contract.contract_number,
        title: bthProject.name,
        customerCode: bthProject.customer_code,
        projectCode: bthProject.code,
        valueMinor: f.inputs.contract_value_minor,
        signedOn: demo.bth.contract.signed_on,
        basis: demo.bth.contract.billing_basis,
        retentionRate: demo.bth.contract.retention_rate,
      },
      fmt,
      functional,
      { preparer: names[D6_USERS.preparer] ?? '' },
    )
    bth.id = registered.projectId
    bth.contractId = registered.contractId
    await shot('f-01-contract-registered')
    await expectNoSeriousAxe(page, testInfo, 'd6-f-contract-detail')
  })

  await test.step('hannah.doyle prepares the original budget and the take-on; each is Awaiting approval and she cannot approve her own', async () => {
    const budgetId = await prepareBudgetUi(page, entity, bth.id, demo.bth.budget_lines, functional, fmt)
    await expectSegregation(page, 'original budget', `/project-budgets/${budgetId}/approve`)
    await shot('f-02-budget-pending')
    const takeOnId = await prepareTakeOnUi(
      page,
      entity,
      bth.id,
      { date: demo.bth.take_on.take_on_date, reference: demo.bth.take_on.reference, notes: demo.bth.take_on.notes, costs: Object.fromEntries(Object.entries(f.inputs.actual_cost_breakdown)), billedMinor: f.inputs.billed_to_date_minor },
      functional,
      fmt,
    )
    await expectSegregation(page, `take-on ${demo.bth.take_on.reference}`, `/project-take-ons/${takeOnId}/approve`)
    await expectNoSeriousAxe(page, testInfo, 'd6-f-budget-take-on-pending')
    await shot('f-03-take-on-pending')
  })

  await test.step('hannah.doyle raises the two BTH purchase orders through the Procurement screens', async () => {
    const orders = []
    for (const spec of demo.bth.purchase_orders) {
      orders.push({ spec, ...(await raisePoUi(page, entity, spec, bthProject.code, functional, fmt)) })
    }
    expect(orders).toHaveLength(2)
    expect(new Set(orders.map((order) => order.number)).size, 'two distinct PO numbers').toBe(2)
    await as(D6_USERS.financeManager)
    for (const order of orders) await approvePoUi(page, entity, order.number)
    await shot('f-04-pos-approved')
  })

  await test.step('hannah.doyle prepares the forecast dated the reporting date', async () => {
    await as(D6_USERS.preparer)
    const forecastId = await prepareForecastUi(page, entity, bth.id, { date: demo.bth.forecast.forecast_date, commentary: demo.bth.forecast.commentary, lines: demo.bth.forecast.lines }, functional, fmt)
    await expectSegregation(page, `forecast dated ${shownDate(demo.bth.forecast.forecast_date)}`, `/project-forecasts/${forecastId}/approve`)
    await shot('f-05-forecast-pending')
  })

  await test.step('richard.ashworth approves the budget and the take-on; james.holloway approves the forecast', async () => {
    await as(D6_USERS.controller)
    await openProjectTab(page, entity, bth.id, PROJECT_TABS[6])
    await approveRecord(page, 'original budget')
    await approveRecord(page, `take-on ${demo.bth.take_on.reference}`)
    await expect(page.locator('article[aria-label^="Original budget"]').locator('span.status')).toHaveText('Approved')
    await expect(page.locator('article[aria-label^="Take-on"]').locator('span.status')).toHaveText('Approved')
    await expect(page.getByText('An approved budget cannot be changed.')).toBeVisible()
    await shot('f-06-budget-take-on-approved')
    await as(D6_USERS.financeManager)
    await openProjectTab(page, entity, bth.id, PROJECT_TABS[5])
    await approveRecord(page, `forecast dated ${shownDate(demo.bth.forecast.forecast_date)}`)
    await expect(page.locator('article[aria-label^="Forecast dated"]').locator('span.status')).toHaveText('Approved')
  })

  await test.step('rachel.stanton prepares a variation; it stays pending ("Not approved - not in the forecast")', async () => {
    await as(D6_USERS.projectManager)
    const number = await prepareVariationUi(page, entity, bth.id, functional, fmt)
    expect(number).toBe(`VO-${bthProject.code}-001`)
    await shot('f-07-variation-pending')
    await expectNoSeriousAxe(page, testInfo, 'd6-f-variations')
  })

  await test.step('hannah.doyle prepares the October WIP valuation; richard.ashworth approves it (nothing is posted)', async () => {
    await as(D6_USERS.preparer)
    const period = await periodHolding(page, entity, f.inputs.reporting_date)
    const wipId = await prepareWipUi(page, entity, bth.id, period.id, period.name)
    await expectSegregation(page, `valuation for ${period.name}`, `/work-in-progress/${wipId}/approve`)
    await as(D6_USERS.controller)
    await openProjectTab(page, entity, bth.id, PROJECT_TABS[3], f.inputs.reporting_date)
    await approveRecord(page, `valuation for ${period.name}`)
    const card = page.getByTestId(`wip-${wipId}`)
    await expect(card.locator('span.status')).toHaveText('Approved')
    const figures = f.expected.figures
    await expect(card).toContainText(`${String(figures.percent_complete_cost_to_cost_pct)}%`)
    await expect(card).toContainText(gbp(Number(figures.earned_revenue_to_date_minor)))
    await expect(card).toContainText(gbp(Number(figures.billed_to_date_minor)))
    await expect(page.getByTestId(`wip-position-${wipId}`)).toContainText(`Contract asset (under-billed, work in progress) of ${gbp(Number(figures.contract_asset_under_billed_minor))}`)
    await expect(card).toContainText('Not posted')
    await expect(page.getByTestId('wip-not-posted')).toContainText('No journal is posted')
    await shot('f-08-wip-approved')
    await expectNoSeriousAxe(page, testInfo, 'd6-f-billing-wip')
  })

  await test.step(`Summary tab at ${f.inputs.reporting_date}: every one of the ${Object.keys(f.expected.figures).length} figures of F, the breakdowns and the honesty statements`, async () => {
    await as(D6_USERS.controller)
    // The portfolio first: BTH is a row, found and opened as a user would.
    await page.goto(`/projects?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'Project Finance' })).toBeVisible()
    await page.getByLabel('As at', { exact: true }).fill(f.inputs.reporting_date)
    await settled(page)
    const row = rowWith(page.getByTestId('portfolio-table'), bthProject.code)
    await expect(row).toHaveCount(1)
    await expect(row).toContainText(gbp(f.inputs.contract_value_minor))
    await expect(row).toContainText(gbp(f.inputs.actual_cost_to_date_minor))
    await expect(row).toContainText(gbp(f.inputs.open_commitments_minor))
    await expect(row).toContainText(gbp(Number(f.expected.figures.revised_estimated_total_cost_eac_minor)))
    await expect(row).toContainText(gbp(Number(f.expected.figures.revised_forecast_margin_minor)))
    await expect(row).toContainText(`${String(f.expected.figures.revised_margin_pct)}%`)
    await expect(row).toContainText('Overrun: actual plus committed is over budget')
    await shot('f-09-portfolio')
    await expectNoSeriousAxe(page, testInfo, 'd6-f-portfolio')
    await row.getByRole('link', { name: bthProject.code, exact: true }).click()
    await expect(page).toHaveURL(new RegExp(`/projects/${bth.id}/summary`))
    await expect(page.getByRole('heading', { level: 1 })).toContainText(`${bthProject.code} - ${bthProject.name}: Summary`)
    await page.getByLabel('As at', { exact: true }).fill(f.inputs.reporting_date)
    await settled(page)

    const checked = await expectFFigures(page, fmt, functional)
    expect(checked).toBe(Object.keys(f.expected.figures).length)
    await expect(page.getByText(`Every figure is in ${f.functional_currency}, the functional currency of this entity.`).first()).toBeVisible()

    // Breakdowns: the four actual categories, the two commitment categories and the two uncommitted categories.
    for (const [key, minor] of Object.entries(f.inputs.actual_cost_breakdown)) await expect(page.getByTestId(`pf-breakdown-actual-${categoryOf(key)}`).locator('dd')).toHaveText(gbp(minor))
    await expect(page.locator('[data-testid^="pf-breakdown-actual-"]'), 'the four bar categories (and no other)').toHaveCount(Object.keys(f.inputs.actual_cost_breakdown).length)
    for (const [key, minor] of Object.entries(f.inputs.open_commitments_breakdown)) await expect(page.getByTestId(`pf-breakdown-commitments-${categoryOf(key)}`).locator('dd')).toHaveText(gbp(minor))
    await expect(page.locator('[data-testid^="pf-breakdown-commitments-"]')).toHaveCount(Object.keys(f.inputs.open_commitments_breakdown).length)
    for (const [category, minor] of Object.entries(demo.bth.forecast.lines)) await expect(page.getByTestId(`pf-breakdown-uncommitted-${category}`).locator('dd')).toHaveText(gbp(minor))
    expect(sum(Object.values(f.inputs.actual_cost_breakdown)), 'the categories add up to the bar actual cost').toBe(f.inputs.actual_cost_to_date_minor)

    // The origin of the figures, and the pending variation changes nothing.
    await expect(page.getByTestId('pf-actual-take-on').locator('dd')).toHaveText(gbp(f.inputs.actual_cost_to_date_minor))
    await expect(page.getByTestId('pf-actual-ledger').locator('dd')).toHaveText(gbp(0))
    await expect(page.getByTestId('pf-billed-take-on').locator('dd')).toHaveText(gbp(f.inputs.billed_to_date_minor))
    await expect(page.getByTestId('pf-billed-invoiced').locator('dd')).toHaveText(gbp(0))
    await expect(page.getByTestId('pf-contract-value-revised').locator('dd')).toHaveText(gbp(f.inputs.contract_value_minor))
    await expect(page.getByTestId('pf-current_budget_minor').locator('dd')).toHaveText(gbp(f.inputs.original_cost_budget_minor))
    await expect(page.getByTestId('pf-variation-revenue-change').locator('dd')).toHaveText(gbp(0))
    await expect(page.getByTestId('pf-variation-cost-change').locator('dd')).toHaveText(gbp(0))
    await expect(page.getByTestId('forecast-source')).toHaveText(`Uncommitted estimate from the approved forecast dated ${shownDate(demo.bth.forecast.forecast_date)}.`)
    await expect(page.getByTestId('poc-statement')).toContainText('Illustrative only, not a full IFRS 15 implementation')
    await expect(page.getByTestId('poc-statement')).toContainText('Cost-to-cost')
    await expect(page.getByTestId('committed-statement')).toContainText('It is not in the ledger and is never part of actual cost')
    await expect(page.getByTestId('take-on-statement')).toContainText(TAKE_ON_WORDS[0])
    await expect(page.getByTestId('take-on-statement')).toContainText(TAKE_ON_WORDS[1])
    await expect(page.getByTestId('not-posted-statement')).toContainText('No journal is posted')
    await shot('f-10-summary')
    await shotAt(page, 'd6-f-10-summary', 390, 844, viewport)
    await expectNoSeriousAxe(page, testInfo, 'd6-f-summary')

    // The API gives the same 24 figures.
    await expectFApi(page, bth.id)
  })

  await test.step('Costs tab: the category table (budget, actual, committed, uncommitted, EAC) and the traceable actual-cost lines', async () => {
    await openProjectTab(page, entity, bth.id, PROJECT_TABS[1], f.inputs.reporting_date)
    const budgets = demo.bth.budget_lines
    const actuals = f.inputs.actual_cost_breakdown
    const committed = f.inputs.open_commitments_breakdown
    const uncommitted = demo.bth.forecast.lines
    const categories = new Set([...Object.keys(budgets), ...Object.keys(actuals).map(categoryOf), ...Object.keys(committed).map(categoryOf), ...Object.keys(uncommitted)])
    for (const category of categories) {
      const original = budgets[category] ?? 0
      const actual = actuals[`${category}_minor`] ?? 0
      const commit = committed[`${category}_minor`] ?? 0
      const rest = uncommitted[category] ?? 0
      const row = page.getByTestId(`cost-row-${category}`)
      await expect(row, `cost row ${category}`).toHaveCount(1)
      await expect(tdOf(row, 0), `${category} original budget`).toHaveText(gbp(original))
      await expect(tdOf(row, 2), `${category} actual`).toHaveText(gbp(actual))
      await expect(tdOf(row, 3), `${category} committed`).toHaveText(gbp(commit))
      await expect(tdOf(row, 4), `${category} uncommitted`).toHaveText(gbp(rest))
      await expect(tdOf(row, 5), `${category} EAC`).toHaveText(gbp(actual + commit + rest))
    }
    const total = page.getByTestId('cost-row-total')
    await expect(tdOf(total, 0)).toHaveText(gbp(f.inputs.original_cost_budget_minor))
    await expect(tdOf(total, 2)).toHaveText(gbp(f.inputs.actual_cost_to_date_minor))
    await expect(tdOf(total, 3)).toHaveText(gbp(f.inputs.open_commitments_minor))
    await expect(tdOf(total, 4)).toHaveText(gbp(f.inputs.uncommitted_estimate_to_complete_minor))
    await expect(tdOf(total, 5)).toHaveText(gbp(Number(f.expected.figures.revised_estimated_total_cost_eac_minor)))
    await expect(page.getByTestId('committed-statement')).toBeVisible()
    await expect(page.getByTestId('category-mapping')).toContainText('materials 5100; subcontract 5200')

    // Traceability: every cost line is brought-forward (no ledger line carries BTH), labelled and reconciling.
    await expect(page.getByTestId('actual-total').locator('dd')).toHaveText(gbp(f.inputs.actual_cost_to_date_minor))
    await expect(page.getByTestId('actual-take-on').locator('dd')).toHaveText(gbp(f.inputs.actual_cost_to_date_minor))
    await expect(page.getByTestId('actual-ledger').locator('dd')).toHaveText(gbp(0))
    const lines = page.getByTestId('actual-lines').locator('tbody tr')
    await expect(lines).toHaveCount(Object.keys(actuals).length)
    await expect(page.getByTestId('take-on-line')).toHaveCount(Object.keys(actuals).length)
    for (const [key, minor] of Object.entries(actuals)) {
      const label = CATEGORY_NAME[categoryOf(key)] ?? ''
      const line = lines.filter({ hasText: label }).filter({ hasText: gbp(minor) })
      await expect(line, `take-on line ${label}`).toHaveCount(1)
      await expect(line).toContainText(TAKE_ON_WORDS[0])
    }
    await expect(page.getByTestId('take-on-statement')).toContainText(`Take-on reference ${demo.bth.take_on.reference}`)
    // A take-on line opens its source: the link goes to the take-on record on the Budget tab.
    await lines.first().getByRole('link', { name: 'View the take-on record' }).click()
    expect(page.url()).toMatch(/\/projects\/\d+\/budget(\?[^#]*)?#take-on-\d+$/)
    expect(new URL(page.url()).pathname).toBe(`/projects/${bth.id}/budget`)
    await expect(page.locator('article[aria-label^="Take-on"]')).toContainText(demo.bth.take_on.reference)
    await page.goBack()
    await settled(page)
    await shot('f-11-costs')
    await expectNoSeriousAxe(page, testInfo, 'd6-f-costs')

    // The take-on record the lines come from is on the Budget tab with the same reference and amounts.
    await openProjectTab(page, entity, bth.id, PROJECT_TABS[6])
    const card = page.locator('article[aria-label^="Take-on"]')
    await expect(card).toContainText(demo.bth.take_on.reference)
    await expect(card).toContainText(gbp(f.inputs.actual_cost_to_date_minor))
    await expect(card).toContainText(gbp(f.inputs.billed_to_date_minor))
  })

  await test.step('Commitments tab: the two POs, by category, each line opening its purchase order', async () => {
    await openProjectTab(page, entity, bth.id, PROJECT_TABS[2], f.inputs.reporting_date)
    await expect(page.getByTestId('commit-open').locator('dd')).toHaveText(gbp(f.inputs.open_commitments_minor))
    await expect(page.getByTestId('commit-ordered').locator('dd')).toHaveText(gbp(f.inputs.open_commitments_minor))
    await expect(page.getByTestId('commit-received').locator('dd')).toHaveText(gbp(0))
    await expect(page.getByTestId('commit-invoiced').locator('dd')).toHaveText(gbp(0))
    for (const [key, minor] of Object.entries(f.inputs.open_commitments_breakdown)) await expect(page.getByTestId(`commit-open-${categoryOf(key)}`).locator('dd')).toHaveText(gbp(minor))
    await expect(page.locator('[data-testid^="commit-open-"]')).toHaveCount(Object.keys(f.inputs.open_commitments_breakdown).length)
    const lines = page.getByTestId('commitment-lines').locator('tbody tr')
    await expect(lines).toHaveCount(demo.bth.purchase_orders.length)
    for (const order of demo.bth.purchase_orders) {
      const line = lines.filter({ hasText: order.description })
      await expect(line).toHaveCount(1)
      await expect(line).toContainText(gbp(order.amount_minor))
      await expect(line).toContainText(`account ${order.account_code}`)
      await expect(line).toContainText(shownDate(order.order_date))
    }
    await expect(page.getByTestId('committed-statement')).toContainText('never part of actual cost')
    await shot('f-12-commitments')
    await expectNoSeriousAxe(page, testInfo, 'd6-f-commitments')
    // A commitment opens its purchase order.
    const first = demo.bth.purchase_orders[0]
    if (!first) throw new Error('The demo has no purchase order')
    const poLink = lines.filter({ hasText: first.description }).getByRole('link', { name: /^PO-/ })
    const poNumber = (await poLink.innerText()).trim()
    await poLink.click()
    await expect(page).toHaveURL(/\/procurement\/purchase-orders\/\d+/)
    await expect(page.getByTestId('po-number')).toHaveText(/^PO-/)
    await expect(detailValue(page, 'Ordered value')).toHaveText(gbp(first.amount_minor))
    await expect(page.getByTestId('po-number')).toHaveText(poNumber)
    // ... and its lines: the commitment's line, account and project.
    const poLines = page.getByRole('region', { name: `Lines of ${poNumber}` })
    await expect(poLines.locator('tbody tr')).toHaveCount(1)
    await expect(poLines).toContainText(first.description)
    await expect(poLines).toContainText(first.account_code)
    await expect(poLines).toContainText(bthProject.code)
    await expect(poLines).toContainText(gbp(first.amount_minor))
    await expect(page.locator('span.status').first()).toHaveText('Approved')
  })

  await test.step('Billing tab and the forecast history: billed, contract position, the snapshot taken when the forecast was approved', async () => {
    const figures = f.expected.figures
    await openProjectTab(page, entity, bth.id, PROJECT_TABS[3], f.inputs.reporting_date)
    await expect(page.getByTestId('billed-total').locator('dd')).toHaveText(gbp(f.inputs.billed_to_date_minor))
    await expect(page.getByTestId('billed-take-on').locator('dd')).toHaveText(gbp(f.inputs.billed_to_date_minor))
    await expect(page.getByTestId('billed-invoiced').locator('dd')).toHaveText(gbp(0))
    await expect(page.getByTestId('billing-take-on-line')).toHaveCount(1)
    await expect(page.getByTestId('bw-percent-complete').locator('dd')).toHaveText(`${String(figures.percent_complete_cost_to_cost_pct)}%`)
    await expect(page.getByTestId('bw-earned').locator('dd')).toHaveText(gbp(Number(figures.earned_revenue_to_date_minor)))
    await expect(page.getByTestId('bw-billed').locator('dd')).toHaveText(gbp(Number(figures.billed_to_date_minor)))
    await expect(page.getByTestId('bw-position').locator('dd')).toContainText(`Contract asset (under-billed, work in progress) of ${gbp(Number(figures.contract_asset_under_billed_minor))}`)
    await shot('f-13-billing')
    await openProjectTab(page, entity, bth.id, PROJECT_TABS[5])
    const history = page.getByTestId('forecast-history').locator('tbody tr')
    await expect(history).toHaveCount(1)
    for (const text of [figures.actual_cost_to_date_minor, figures.open_commitments_minor, figures.uncommitted_estimate_to_complete_minor, figures.revised_estimated_total_cost_eac_minor, figures.revised_forecast_margin_minor]) {
      await expect(history, `forecast history ${String(text)}`).toContainText(gbp(Number(text)))
    }
    await expectNoSeriousAxe(page, testInfo, 'd6-f-forecasts')
  })

  await test.step('traceability from the Day 3 project LCT: a ledger cost line opens its journal, and the journal line shows the project', async () => {
    const a = loadScenarioA()
    const lct = await projectIdOf(await apiAs(baseURL, D6_USERS.controller), entity, a.inputs.project.code)
    await openProjectTab(page, entity, lct, PROJECT_TABS[1], f.inputs.reporting_date)
    const lines = page.getByTestId('actual-lines').locator('tbody tr')
    const materials = lines.filter({ hasText: journalOf(a.expected.journals, 'A-J1').lines[0]?.account ?? '' }).first()
    await expect(materials).toBeVisible()
    const journalNumber = (await materials.getByRole('link').first().innerText()).trim()
    await materials.getByRole('link').first().click()
    await expect(page).toHaveURL(/\/gl\/journals\/\d+/)
    await expect(page.getByTestId('journal-number')).toHaveText(journalNumber)
    await expect(page.getByRole('region', { name: /^Lines of / }).locator('tbody tr').filter({ hasText: a.inputs.project.code })).not.toHaveCount(0)
    await shot('f-14-trace-journal')
  })

  await test.step('F posted no journal: the MCUK journal list is exactly as before the F walk', async () => {
    const richard = await apiAs(baseURL, D6_USERS.controller)
    try {
      const journals = await journalRows(richard, entity)
      expect(journals.length, 'journals after the F walk').toBe(journalsBefore)
      expect(f.expected.journals, 'the bar states no journal for F').toHaveLength(0)
    } finally {
      await richard.dispose()
    }
  })

  await test.step('hannah.doyle registers the TIU contract with the demo retention terms', async () => {
    await as(D6_USERS.preparer)
    const terms = tiuTerms()
    const registered = await registerContractUi(page, terms, fmt, functional, { preparer: names[D6_USERS.preparer] ?? '' })
    expect(registered.projectId).toBe(await projectIdOf(await apiAs(baseURL, D6_USERS.controller), entity, terms.projectCode))
    tiu.id = registered.projectId
    tiu.contractId = registered.contractId
    await shot('c-01-tiu-contract')
    await expectNoSeriousAxe(page, testInfo, 'd6-c-contract-detail')
  })

  await test.step(`retention schedule at ${monthEnd}: the bar's held amount, of which due after more than one year is release 2`, async () => {
    const firstTranche = c.expected.figures.release_1_2026_11_20_minor
    const secondTranche = c.expected.figures.release_2_2027_11_22_minor
    await openRetention(page, entity, tiu.id, monthEnd)
    await expectSchedule(
      page,
      { heldMinor: heldAtMonthEnd, dueAfterYearMinor: secondTranche, tranches: [{ amountMinor: firstTranche, status: 'Expected, not yet released' }, { amountMinor: secondTranche, status: 'Expected, not yet released' }] },
      functional,
      fmt,
    )
    const terms = tiuTerms()
    const expectedFinal = addMonthsIso(terms.expectedCompletion ?? '', terms.defectsMonths ?? 0)
    await expect(page.getByTestId('retention-tranches')).toContainText(shownDate(terms.expectedCompletion ?? ''))
    await expect(page.getByTestId('retention-tranches')).toContainText(shownDate(expectedFinal))
    expect(expectedFinal > addMonthsIso(monthEnd, 12), 'tranche 2 falls after one year from the as-at date').toBe(true)
    await expect(page.getByTestId('retention-disclosure')).toContainText(`after ${shownDate(addMonthsIso(monthEnd, 12))}`)
    await expect(page.getByRole('heading', { level: 3, name: 'Releases' })).toBeVisible()
    await expect(page.getByText('Nothing released yet')).toBeVisible()
    await expect(page.getByTestId('retention-entries')).toContainText(gbp(heldAtMonthEnd))
    await shot('c-02-retention-schedule')
    await expectNoSeriousAxe(page, testInfo, 'd6-c-retention-schedule')
    // The same figures on the portfolio disclosure and from the API.
    await page.goto(`/projects?entity=${entity}&as_at=${monthEnd}`)
    await settled(page)
    await expect(page.getByTestId('company-retention-held').locator('dd')).toHaveText(gbp(heldAtMonthEnd))
    await expect(page.getByTestId('company-retention-due-after-one-year').locator('dd')).toHaveText(gbp(secondTranche))
    const schedule = await apiGet<{ held_minor: number; due_after_one_year_minor: number }>(page, `/contracts/${tiu.contractId}/retention?as_at=${monthEnd}`)
    expect([schedule.held_minor, schedule.due_after_one_year_minor]).toEqual([heldAtMonthEnd, secondTranche])
    await shotAt(page, 'd6-c-02-retention-schedule', 390, 844, viewport)
  })

  let releaseId = 0
  await test.step(`emma.whitfield prepares the ${release1.certificate} release with invoice ${release1.release_invoice}; the preparer cannot approve it`, async () => {
    await as(D6_USERS.arOfficer)
    releaseId = await prepareReleaseUi(page, entity, tiu.id, 'practical_completion', release1, { heldMinor: heldAtMonthEnd, releaseMinor: c.expected.figures.release_1_2026_11_20_minor }, functional, fmt)
    await expect(detailValue(page, 'Certificate date')).toContainText(shownDate(release1.certificate_date))
    await expect(detailValue(page, 'Release invoice number')).toHaveText(release1.release_invoice)
    await expectSegregation(page, `retention release ${release1.certificate}`, `/retention-releases/${releaseId}/approve`)
    await shot('c-03-release-pending-sod')
    await expectNoSeriousAxe(page, testInfo, 'd6-c-release-pending')
    // A second release of the same certificate type is not offered while this one is live.
    await openRetention(page, entity, tiu.id, release1.certificate_date)
    await page.getByRole('button', { name: 'Prepare a release' }).click()
    await expect(page.getByRole('form', { name: /^Release retention of / }).getByLabel('Certificate (required)', { exact: true }).locator('option', { hasText: 'Practical completion' })).toHaveCount(0)
  })

  await test.step('james.holloway approves it from Approvals: C-J3 is posted (Dr 1100 / Cr 1110), line by line', async () => {
    await as(D6_USERS.financeManager)
    await openFromApprovals(page, entity, release1.certificate)
    await expect(page).toHaveURL(new RegExp(`/projects/${tiu.id}/retention/releases/${releaseId}`))
    await approveReleaseUi(page, release1, c.expected.figures.retention_held_after_release_1_minor, functional, fmt)
    await expectGlJournal(page, journalC3, { fmt, functional, sourceNumber: release1.release_invoice })
    await expectJournalReferences(page, release1.release_invoice, journalC3.lines.length)
    await expect(detailValue(page, 'Prepared by')).toContainText(names[D6_USERS.arOfficer] ?? '')
    await expect(detailValue(page, 'Approved by')).toContainText(names[D6_USERS.financeManager] ?? '')
    await shot('c-04-journal-c-j3')
    await shotAt(page, 'd6-c-04-journal-c-j3', 390, 844, viewport)
    await expectNoSeriousAxe(page, testInfo, 'd6-c-journal-c-j3')
  })

  await test.step('after release 1: held is the bar figure, tranche 1 is released with its journal, tranche 2 is expected (not posted)', async () => {
    const after = c.expected.figures.retention_held_after_release_1_minor
    await openRetention(page, entity, tiu.id, release1.certificate_date)
    await expect(page.getByTestId('retention-held').locator('dd')).toHaveText(gbp(after))
    const tranches = page.getByTestId('retention-tranches').locator('tbody tr')
    await expect(tranches.nth(0)).toContainText('Released')
    await expect(tranches.nth(0)).toContainText(gbp(c.expected.figures.release_1_2026_11_20_minor))
    await expect(tranches.nth(1)).toContainText('Expected, not yet released')
    await expect(tranches.nth(1)).toContainText(gbp(c.expected.figures.release_2_2027_11_22_minor))
    const releases = page.getByTestId('retention-releases').locator('tbody tr')
    await expect(releases).toHaveCount(1)
    await expect(releases.first()).toContainText(release1.certificate)
    await expect(releases.first()).toContainText(release1.release_invoice)
    await expect(releases.first()).toContainText(gbp(c.expected.figures.release_1_2026_11_20_minor))
    await expect(releases.first()).toContainText('Not received')
    await expect(releases.first()).toContainText('Posted')
    await expect(page.getByTestId('retention-entries')).toContainText(gbp(c.expected.figures.release_1_2026_11_20_minor))
    await shot('c-05-retention-after-release-1')
    await expectNoSeriousAxe(page, testInfo, 'd6-c-retention-after-release')
    const schedule = await apiGet<{ held_minor: number; releases: { status: string; certificate_number: string; release_minor: number }[] }>(page, `/contracts/${tiu.contractId}/retention?as_at=${release1.certificate_date}`)
    expect(schedule.held_minor).toBe(after)
    expect(schedule.releases.map((release) => [release.certificate_number, release.release_minor])).toEqual([[release1.certificate, c.expected.figures.release_1_2026_11_20_minor]])

    // The release invoice is a customer invoice for the release amount, outstanding until it is paid.
    await page.goto(`/projects/${tiu.id}/retention/releases/${releaseId}?entity=${entity}`)
    await page.getByRole('link', { name: release1.release_invoice, exact: true }).first().click()
    await expect(page).toHaveURL(/\/ar\/invoices\/\d+/)
    await expect(page.getByTestId('invoice-number')).toHaveText(release1.release_invoice)
    await expect(page.getByTestId('gross')).toHaveText(gbp(c.expected.figures.release_1_2026_11_20_minor))
    await expect(page.getByTestId('outstanding')).toHaveText(gbp(c.expected.figures.release_1_2026_11_20_minor))
    idFromUrl(page, 'invoices')

    // Ledger 1110 as at the certificate date holds the retention left.
    await page.goto(`/gl/ledger?entity=${entity}&account=${RETENTION_ACCOUNT}&to=${release1.certificate_date}`)
    await expect(page.getByRole('heading', { level: 2, name: new RegExp(RETENTION_ACCOUNT) })).toBeVisible()
    const closing = page.locator('dt', { hasText: 'Closing balance' }).locator('xpath=following-sibling::dd[1]')
    await expect(closing).toContainText(gbp(after))
  })

  await test.step('AC13 traceability: billing, retention and revenue each lead to their sources in the browser', async () => {
    const figures = c.expected.figures
    const f24 = f.expected.figures
    // Billing to date -> the customer invoice (TIU); the release invoice is not billing.
    await openProjectTab(page, entity, tiu.id, PROJECT_TABS[3], release1.certificate_date)
    await expect(page.getByTestId('billed-total').locator('dd')).toHaveText(gbp(figures.amount_invoiced_gross_minor))
    await expect(page.getByTestId('billed-take-on').locator('dd')).toHaveText(gbp(0))
    const billing = page.getByTestId('billing-lines').locator('tbody tr')
    await expect(billing).toHaveCount(1)
    await expect(billing.first()).toContainText(gbp(figures.amount_invoiced_gross_minor))
    await billing.first().getByRole('link', { name: c.inputs.invoice.id, exact: true }).click()
    await expect(page).toHaveURL(/\/ar\/invoices\/\d+/)
    await expect(page.getByTestId('invoice-number')).toHaveText(c.inputs.invoice.id)
    await expect(page.getByTestId('gross')).toHaveText(gbp(figures.amount_invoiced_gross_minor))
    // Billing to date -> the take-on (BTH).
    await openProjectTab(page, entity, bth.id, PROJECT_TABS[3], f.inputs.reporting_date)
    await page.getByTestId('billing-lines').getByRole('link', { name: 'View the take-on record' }).click()
    expect(new URL(page.url()).pathname).toBe(`/projects/${bth.id}/budget`)
    expect(new URL(page.url()).hash).toMatch(/^#take-on-\d+$/)
    const takeOnCard = page.locator('article[aria-label^="Take-on"]')
    await expect(takeOnCard).toContainText(demo.bth.take_on.reference)
    await expect(takeOnCard).toContainText(gbp(f.inputs.billed_to_date_minor))

    // Retention held -> the retention ledger entries, each opening its journal (the invoice C-J1 and the release C-J3).
    await openRetention(page, entity, tiu.id, release1.certificate_date)
    for (const [journal, minor, side, source] of [
      [journalC1, figures.retention_5pct_minor, 'Dr', c.inputs.invoice.id],
      [journalC3, figures.release_1_2026_11_20_minor, 'Cr', release1.release_invoice],
    ] as const) {
      const entry = page.getByTestId('retention-entries').locator('tbody tr').filter({ hasText: gbp(minor) }).filter({ hasText: side })
      await expect(entry, `${journal.id} entry behind the amount held`).toHaveCount(1)
      await entry.getByRole('link').first().click()
      await expectGlJournal(page, journal, { fmt, functional, sourceNumber: source })
      await page.goBack()
      await expect(page.getByTestId('retention-entries')).toBeVisible()
      await settled(page)
    }
    await expect(page.getByTestId('retention-entries').locator('tbody tr')).toHaveCount(2)
    // The release journal is also one click from the release itself.
    await page.getByTestId('retention-releases').getByRole('link', { name: release1.certificate, exact: true }).click()
    await page.locator('a[href*="/gl/journals/"]').first().click()
    await expectGlJournal(page, journalC3, { fmt, functional, sourceNumber: release1.release_invoice })

    // Earned revenue is a computation, not a ledger line: the screen states it, and it reproduces from the figures it shows.
    await openProjectTab(page, entity, bth.id, PROJECT_TABS[0], f.inputs.reporting_date)
    await expect(page.getByTestId('poc-statement')).toContainText('Earned revenue = revised contract value x % complete')
    const eac = BigInt(Number(f24.revised_estimated_total_cost_eac_minor))
    const earned = (BigInt(f.inputs.contract_value_minor) * BigInt(f.inputs.actual_cost_to_date_minor) * 2n + eac) / (eac * 2n)
    expect(Number(earned), 'the stated computation reproduces the earned revenue shown').toBe(Number(f24.earned_revenue_to_date_minor))
    // BTH has no revenue in the ledger (its billing is brought forward): the link leads to a stated empty state.
    await page.getByTestId('pf-ledger-revenue').getByRole('link', { name: 'View the ledger lines behind this revenue' }).click()
    await expect(page.getByTestId('ledger-revenue-lines')).toContainText('No revenue posted to the ledger for this project at')
    await expect(page.getByTestId('billed-ledger-revenue').locator('dd')).toHaveText(gbp(0))
    // Revenue posted in the ledger (TIU): the Summary links to the ledger lines behind the figure, each opening its journal.
    await openProjectTab(page, entity, tiu.id, PROJECT_TABS[0], release1.certificate_date)
    await expect(page.getByTestId('pf-ledger-revenue').locator('dd')).toContainText(gbp(figures.amount_invoiced_gross_minor))
    await page.getByTestId('pf-ledger-revenue').getByRole('link', { name: 'View the ledger lines behind this revenue' }).click()
    await expect(page).toHaveURL(new RegExp(`/projects/${tiu.id}/billing`))
    expect(new URL(page.url()).hash).toBe('#ledger-revenue-lines')
    const revenue = page.getByTestId('ledger-revenue-lines')
    await expect(revenue).toBeVisible()
    const revenueRows = page.getByTestId('revenue-lines').locator('tbody tr')
    await expect(revenueRows).toHaveCount(1)
    await expect(revenueRows.first()).toContainText(REVENUE_ACCOUNT)
    await expect(revenueRows.first()).toContainText(gbp(figures.amount_invoiced_gross_minor))
    await expect(page.getByTestId('revenue-lines-total').locator('dd')).toHaveText(gbp(figures.amount_invoiced_gross_minor))
    await revenueRows.first().getByRole('link').first().click()
    await expectGlJournal(page, journalC1, { fmt, functional, sourceNumber: c.inputs.invoice.id })
    // A journal line leads back to its project: the project of the retention line is a link to the project.
    const retentionLine = page.getByRole('region', { name: /^Lines of / }).locator('tbody tr').filter({ hasText: c.inputs.project.code }).first()
    await retentionLine.getByRole('link', { name: new RegExp(`^${c.inputs.project.code} `) }).click()
    expect(new URL(page.url()).pathname).toBe(`/projects/${tiu.id}/summary`)
    await expect(page.getByRole('heading', { level: 1 })).toContainText(`${c.inputs.project.code} - ${c.inputs.project.name}`)
  })

  await test.step('C-J3 is the only journal this spec posted: one more journal than before F, and it is the release invoice', async () => {
    const richard = await apiAs(baseURL, D6_USERS.controller)
    try {
      const journals = await journalRows(richard, entity)
      expect(journals.length, 'journals after C-J3').toBe(journalsBefore + 1)
      const release = journals.filter((journal) => journal.source_reference === release1.release_invoice || journal.description.includes(release1.release_invoice))
      expect(release, 'exactly one journal for the release invoice').toHaveLength(1)
      expect(release[0]?.source).toBe('ar_invoice')
      expect(release[0]?.status).toBe('posted')
    } finally {
      await richard.dispose()
    }
  })
})
