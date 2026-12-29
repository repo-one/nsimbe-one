import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { decide, expectGlJournal, expectResult, field, forcePost, idFromUrl, inputAmount, moneyFormatter, openFromApprovals, signInAs, switchUser } from './support/d3'
import { apiAs, type UserApi } from './support/d4'
import {
  D1_IDS,
  D1_MANUAL_IDS,
  D8_USERS,
  H_JOURNAL_TYPE,
  barC,
  barF,
  barH,
  bracketed,
  companyIdOf,
  demo8,
  derivedSharedTb,
  expectDay2TrialBalanceEquals,
  expectH7,
  guardH7,
  expectLedgerAgreement,
  expectTrialBalanceOnScreen,
  journalHeadsOf,
  journalSpec,
  octoberPosted,
  octoberPostedBeforeD1,
  parseCsv,
  postedJournalsEqual,
  readZip,
  retentionNoteMinor,
  statementPlan,
} from './support/d8'
import { evidenceShot, expectNoSeriousAxe, settled } from './support/helpers'
import { REPO_ROOT, runDir } from './support/paths'

/**
 * Day 8 bar journey on the SHARED e2e database (plan D1, "E2E ordering rules", Phase B adjustments 2, 5 and 8). Specs 10-24 have run, so the
 * database holds H's `before_attempt_1` state minus SC-J1 and H-J1..H-J4, E-J1 Proposed and no H-J5.
 *
 *  1. (desktop-1920, once) the FP&A walk and the October pack before the ledger changes: budget imported from the app's demo CSV and approved,
 *     forecast, scenario to a draft version, pack created, commented, submitted and issued by a different user. NOTHING is posted.
 *  2. (desktop-1920, once) D1: SC-J1 through the Day 3 AP screens (sophie.hartley enters, james.holloway approves) and H-J1..H-J4 through the Day 2
 *     manual-journal screens (james.holloway prepares, richard.ashworth approves and posts), every line equal to the YAML.
 *  3. (every viewport) H7 and the derived trial balance read ON SCREEN (H closing less E-J1 less H-J5, computed from the YAML), the statements
 *     against the ledger (H6, drill to account to ledger entry to journal page).
 *  4. (every viewport) F1: the 24 figures and the breakdowns of project BTH on screen, CSV equal, and the report equal to Day 6's output for every project.
 *  5. (desktop-1920, once) the FP&A screens and the pack after D1: variance, forecast, scenario, the issued pack with its fingerprint warning, the ZIP.
 *  6. (every viewport) the FP&A and pack facts re-asserted at this width.
 * Every figure, account, date and identifier is read from the YAML; the demo budget and the demo inputs from the app's fixture files.
 */
const h = barH()
const entity = h.entity
const range = { from: h.inputs.period.start, to: h.inputs.period.end }
const demo = demo8()
const baseUrlOf = (testInfo: { project: { use: { baseURL?: string } } }) => testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174'
// H7 on the shared e2e database before and after this file at every viewport (the steps inside the tests check it again after each Day 8 change).
guardH7(entity)
const onceNote = 'State-changing Day 8 steps run once per run, in the desktop-1920 project (the database is shared by all projects)'
const monthOf = (iso: string) => iso.slice(0, 7)
const packMonth = monthOf(range.from)
const monthName = (month: string) => `${['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][Number(month.slice(5)) - 1]} ${month.slice(0, 4)}`

const BUDGET_CSV = readFileSync(path.join(REPO_ROOT, 'backend', 'app', 'demo_data', 'fixtures', 'budget_mcuk_fy2027.csv'), 'utf8')
const budgetRows = parseCsv(BUDGET_CSV)
/** "1250000.00" -> 125000000, exactly: the text is split at the decimal point and read as BigInt (no float). */
function minorOfText(text: string): number {
  const match = /^(-)?(\d+)(?:\.(\d{1,2}))?$/.exec(text.trim())
  if (!match) throw new Error(`Not an amount with at most 2 decimal places: "${text}"`)
  const minor = BigInt(`${match[2]}${(match[3] ?? '').padEnd(2, '0')}`)
  return Number(match[1] ? -minor : minor)
}
const budgetAmounts = new Map(budgetRows.map((row) => [`${row.account_code}|${row.period}`, minorOfText(row.amount ?? '')]))
const budgetTotal = (account: string) => [...budgetAmounts].filter(([key]) => key.startsWith(`${account}|`)).reduce((sum, [, minor]) => sum + minor, 0)

const routeAt = (route: string) => `${route}${route.includes('?') ? '&' : '?'}entity=${entity}`
const statementUrl = (page: string) => routeAt(`/reports/${page}?date_from=${range.from}&date_to=${range.to}`)

/** The unique id of a thing in the URL, ignoring any query string. */
const lastId = (page: Page, segment: string) => idFromUrl(page, segment)

const shared: { journalsAtStart?: number; packId?: number; novemberPackId?: number; budgetId?: number; forecastId?: number; scenarioId?: number; versionId?: number } = {}

async function company(baseURL: string, user: string): Promise<{ api: UserApi; id: number }> {
  const api = await apiAs(baseURL, user)
  return { api, id: await companyIdOf(api, entity) }
}

test('d8 FP&A walk and the October pack, before the ledger changes: budget imported and approved, forecast, scenario to a draft version, pack issued by a different user; nothing is posted', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', onceNote)
  test.setTimeout(600_000)
  const baseURL = baseUrlOf(testInfo)
  const shot = (name: string) => evidenceShot(page, `d8-${name}`)
  const fy = Number(range.from.slice(0, 4))
  const { fmt, functional } = await (async () => {
    await signInAs(page, D8_USERS.preparer)
    return moneyFormatter(page, entity)
  })()
  const gbp = (minor: number) => fmt(minor, functional)

  await test.step('ordering guard and H7 before: spec 10-24 have run, E-J1 Proposed, no H-J5, October open, none of SC-J1 or H-J1..H-J4 posted, nothing of Day 8 exists', async () => {
    const { api, id } = await company(baseURL, D8_USERS.controller)
    try {
      await expectH7(api, entity, 'before Day 8')
      for (const journalId of D1_IDS) expect(await postedJournalsEqual(api, id, journalSpec(journalId)), `${journalId} is not posted before D1`).toEqual([])
      expect((await octoberPosted(api, id)).length, 'the October posted journals are before_attempt_1 less the D1 journals').toBe(octoberPostedBeforeD1())
      shared.journalsAtStart = (await journalHeadsOf(api, id)).length
      expect((await api.get<{ total: number }>(`/budgets?company_id=${id}`)).total, 'no budget exists before Day 8').toBe(0)
      expect((await api.get<{ total: number }>(`/management-accounts?company_id=${id}`)).total, 'no pack exists before Day 8').toBe(0)
    } finally {
      await api.dispose()
    }
  })

  await test.step('james.holloway creates the draft budget; a CSV with errors is refused row by row; the demo CSV is checked, imported and its lines are in the grid', async () => {
    await page.goto(routeAt('/fpa/budgets'))
    await expect(page.getByRole('heading', { level: 1, name: 'Budgets' })).toBeVisible()
    await expect(page.getByText('No budgets yet')).toBeVisible()
    await page.getByRole('button', { name: 'New budget', exact: true }).click()
    await field(page, 'Name').fill('Budget v1')
    await field(page, 'Financial year').selectOption(String(fy))
    await page.getByRole('button', { name: 'Create draft budget', exact: true }).click()
    await expect(page).toHaveURL(/\/fpa\/budgets\/\d+/)
    shared.budgetId = lastId(page, 'budgets')
    await expect(page.getByRole('heading', { level: 2, name: 'Budget v1' })).toBeVisible()
    await expect(page.getByText('Synthetic demonstration budget').first()).toBeVisible()
    const csv = page.getByTestId('csv-import')
    await csv.getByLabel('CSV text').fill('account_code,period,amount\n9999,2026-10,1.00\n4000,2026-10,not-a-number')
    await csv.getByRole('button', { name: 'Check file (no import)' }).click()
    const errors = page.getByTestId('import-errors')
    await expect(errors).toBeVisible()
    await expect(errors.getByTestId('import-error-row-2')).toHaveText('Row 2')
    await expect(errors.getByTestId('import-error-row-3')).toHaveText('Row 3')
    await csv.getByLabel('CSV text').fill(BUDGET_CSV)
    await csv.getByRole('button', { name: 'Check file (no import)' }).click()
    await expect(csv).toContainText(`The file is valid: ${budgetRows.length} rows would be imported. Nothing has been imported yet.`)
    await csv.getByRole('button', { name: 'Import file' }).click()
    await expect(page.locator('#main').getByRole('status').filter({ hasText: `Imported ${budgetRows.length} lines` })).toBeVisible()
    for (const account of new Set(budgetRows.map((row) => row.account_code))) {
      await expect(page.getByTestId(`total-${account}`), `budget ${account} full year`).toHaveText(gbp(budgetTotal(account ?? '')))
    }
    await shot('01-budget-imported')
  })

  await test.step('james.holloway submits; he cannot approve; alison.crowther approves; the approved budget is immutable', async () => {
    await page.getByRole('button', { name: /^Submit for approval \(budget .*\)$/ }).click()
    await expect(page.locator('#main').getByRole('status').filter({ hasText: 'was submitted for approval' })).toBeVisible()
    await expect(page.getByRole('button', { name: /^Approve budget/ })).toHaveCount(0)
    expect(await forcePost(page, `/budgets/${shared.budgetId}/approve`), 'the preparer holds no approval right').toEqual({ status: 403, code: 'forbidden' })
    await switchUser(page, D8_USERS.fd)
    await page.goto(routeAt(`/fpa/budgets/${shared.budgetId}`))
    await page.getByRole('button', { name: /^Approve budget/ }).click()
    await page.getByRole('dialog', { name: /^Approve budget/ }).getByRole('button', { name: 'Approve', exact: true }).click()
    await expect(page.locator('#main').getByRole('status').filter({ hasText: 'was approved' })).toBeVisible()
    await expect(page.getByText('This budget is approved, so its lines cannot be edited.')).toBeVisible()
    await expect(page.getByTestId('csv-import')).toHaveCount(0)
    expect(await forcePost(page, `/budgets/${shared.budgetId}/submit`), 'an approved budget cannot be submitted again').toEqual({ status: 403, code: 'forbidden' })
    await shot('02-budget-approved')
  })

  await test.step('james.holloway creates the forecast from the approved budget, edits forecast months in the grid; the actual month is read-only; alison.crowther approves', async () => {
    await switchUser(page, D8_USERS.preparer)
    await page.goto(routeAt('/fpa/forecasts'))
    await page.getByRole('button', { name: 'New forecast version' }).or(page.getByRole('button', { name: /^New/ })).first().click()
    await field(page, 'Name').fill(demo.forecast.name)
    await field(page, 'Actuals through').selectOption(demo.forecast.actuals_through)
    await page.getByRole('button', { name: 'Create draft forecast', exact: true }).click()
    await expect(page).toHaveURL(/\/fpa\/forecasts\/\d+/)
    shared.forecastId = lastId(page, 'forecasts')
    const actualCell = page.getByTestId(`cell-4000-${demo.forecast.actuals_through}`)
    await expect(actualCell).toHaveAttribute('data-source', 'actual')
    await expect(actualCell.getByRole('textbox')).toHaveCount(0)
    for (const edit of demo.forecast.edits) await page.getByTestId(`cell-${edit.account_code}-${edit.period}`).fill(inputAmount(edit.amount_minor))
    await page.getByRole('button', { name: /^Save changes/ }).click()
    await expect(page.locator('#main').getByRole('status').filter({ hasText: `Saved ${demo.forecast.edits.length} changes` })).toBeVisible()
    await page.getByRole('button', { name: /^Submit for approval \(forecast .*\)$/ }).click()
    await expect(page.locator('#main').getByRole('status').filter({ hasText: 'was submitted for approval' })).toBeVisible()
    await switchUser(page, D8_USERS.fd)
    await page.goto(routeAt(`/fpa/forecasts/${shared.forecastId}`))
    await page.getByRole('button', { name: /^Approve forecast/ }).click()
    await page.getByRole('dialog', { name: /^Approve forecast/ }).getByRole('button', { name: 'Approve', exact: true }).click()
    await expect(page.locator('#main').getByRole('status').filter({ hasText: 'was approved' })).toBeVisible()
    await shot('03-forecast-approved')
  })

  await test.step('james.holloway builds a what-if scenario on it, applies the drivers, and creates a draft version from it; nothing is approved or posted', async () => {
    await switchUser(page, D8_USERS.preparer)
    await page.goto(routeAt('/fpa/scenarios'))
    await page.getByRole('button', { name: /^New/ }).first().click()
    await field(page, 'Name').fill(demo.scenario.name)
    await page.getByRole('button', { name: 'Create scenario', exact: true }).click()
    await expect(page).toHaveURL(/\/fpa\/scenarios\/\d+/)
    shared.scenarioId = lastId(page, 'scenarios')
    await expect(page.getByText('What-if scenario — not a forecast of record').first()).toBeVisible()
    const labels: Record<string, string> = { revenue_pct: 'Revenue', cost_of_sales_pct: 'Cost of sales', payroll_pct: 'Payroll', overheads_pct: 'Overheads' }
    for (const assumption of demo.scenario.assumptions) {
      const label = labels[assumption.driver]
      if (!label) throw new Error(`Unknown driver ${assumption.driver}`)
      await field(page, `${label} change %`, false).fill(assumption.value_pct)
      await field(page, `${label} from month`, false).selectOption(assumption.from_period)
      await field(page, `${label} note`, false).fill(assumption.note)
    }
    await page.getByRole('button', { name: 'Apply drivers', exact: true }).click()
    await expect(page.locator('#main').getByRole('status').filter({ hasText: 'The drivers were applied' })).toBeVisible()
    await expect(page.getByTestId('profit-impact')).toBeVisible()
    await page.getByRole('button', { name: 'Create forecast version from scenario' }).click()
    await page.getByRole('dialog', { name: 'Create forecast version from this scenario?' }).getByRole('button', { name: 'Create draft version' }).click()
    await expect(page).toHaveURL(/\/fpa\/forecasts\/\d+/)
    shared.versionId = lastId(page, 'forecasts')
    expect(shared.versionId).not.toBe(shared.forecastId)
    await expect(page.getByText('Draft', { exact: true }).first()).toBeVisible()
    await shot('04-scenario-version')
  })

  await test.step('the October pack: james.holloway creates, comments and submits; the preparer cannot issue; alison.crowther issues it', async () => {
    await page.goto(routeAt('/reports/management-accounts'))
    await page.getByLabel('Month (required)').fill(packMonth)
    await page.getByRole('button', { name: 'Create pack', exact: true }).click()
    await expect(page).toHaveURL(/\/reports\/management-accounts\/\d+/)
    shared.packId = lastId(page, 'management-accounts')
    await expect(page.getByRole('heading', { level: 1, name: `Management accounts, ${monthName(packMonth)}` })).toBeVisible()
    const commentary = page.getByTestId('commentary-profit_and_loss')
    await commentary.getByRole('textbox').fill('Synthetic demonstration commentary: the October result before the month-end journals.')
    await commentary.getByRole('button', { name: /^Save commentary/ }).click()
    await expect(page.locator('#main').getByRole('status').filter({ hasText: 'saved' })).toBeVisible()
    await expect(commentary).toContainText('Synthetic demonstration commentary')
    await decide(page, 'Submit for review', `Submit the ${monthName(packMonth)} pack for review?`, 'Submit for review')
    await expectResult(page, 'was submitted for review')
    await expect(page.getByRole('button', { name: 'Issue pack', exact: true })).toHaveCount(0)
    expect(await forcePost(page, `/management-accounts/${shared.packId}/issue`), 'the FM holds no issue right').toEqual({ status: 403, code: 'forbidden' })
    await switchUser(page, D8_USERS.fd)
    await page.goto(routeAt(`/reports/management-accounts/${shared.packId}`))
    await decide(page, 'Issue pack', `Issue the ${monthName(packMonth)} pack?`, 'Issue pack')
    await expectResult(page, 'was issued')
    await expect(page.getByTestId('issued-fingerprint')).toBeVisible()
    await expect(page.getByTestId('ledger-change-warning'), 'nothing has changed since the pack was issued').toHaveCount(0)
    await shot('05-pack-issued')
  })

  await test.step('segregation of duties proper: the FC prepares a November pack and, though able to issue packs, cannot issue her or his own (403 segregation_of_duties)', async () => {
    const { api, id } = await company(baseURL, D8_USERS.controller)
    try {
      const pack = await api.post<{ id: number }>('/management-accounts', { company_id: id, period: '2026-11' }, 201)
      shared.novemberPackId = pack.id
      await api.post(`/management-accounts/${pack.id}/submit`)
    } finally {
      await api.dispose()
    }
    await switchUser(page, D8_USERS.controller)
    const refused = await forcePost(page, `/management-accounts/${shared.novemberPackId}/issue`)
    expect(refused, 'the preparer cannot issue a pack').toEqual({ status: 403, code: 'segregation_of_duties' })
    await page.goto(routeAt(`/reports/management-accounts/${shared.novemberPackId}`))
    await expect(page.getByRole('button', { name: 'Issue pack', exact: true })).toHaveCount(0)
  })

  await test.step('nothing was posted: the journal count is unchanged, E-J1 is still Proposed, there is no H-J5', async () => {
    const { api, id } = await company(baseURL, D8_USERS.controller)
    try {
      expect((await journalHeadsOf(api, id)).length, 'FP&A and the pack post no journal').toBe(shared.journalsAtStart)
      await expectH7(api, entity, 'after the FP&A walk')
    } finally {
      await api.dispose()
    }
  })
})

test('d8 D1: SC-J1 through the Day 3 AP screens and H-J1..H-J4 through the Day 2 manual journal screens, every line equal to the YAML', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', onceNote)
  test.setTimeout(600_000)
  const baseURL = baseUrlOf(testInfo)
  const shot = (name: string) => evidenceShot(page, `d8-${name}`)
  await signInAs(page, D8_USERS.apOfficer)
  const { fmt, functional } = await moneyFormatter(page, entity)
  const scJ1 = journalSpec('SC-J1')
  const debit = scJ1.lines.find((line) => line.side === 'Dr')
  const credit = scJ1.lines.find((line) => line.side === 'Cr')
  if (!debit || !credit) throw new Error('SC-J1 has no debit or credit line')
  const supplier = credit.dimensions.supplier
  const invoiceNumber = credit.dimensions.invoice
  const project = debit.dimensions.project
  if (!supplier || !invoiceNumber || !project) throw new Error('SC-J1 names no supplier, invoice or project')

  await test.step('guard: Day 8 has not posted yet and the FP&A walk has run first', async () => {
    const { api, id } = await company(baseURL, D8_USERS.controller)
    try {
      for (const journalId of D1_IDS) expect(await postedJournalsEqual(api, id, journalSpec(journalId)), `${journalId} is not posted yet`).toEqual([])
      shared.journalsAtStart = (await journalHeadsOf(api, id)).length
    } finally {
      await api.dispose()
    }
  })

  let invoiceId = 0
  await test.step('sophie.hartley enters the supplier invoice (no purchase order, one line on the project) and submits it; she cannot approve it', async () => {
    await page.goto(routeAt('/ap/invoices/new'))
    await expect(page.getByRole('heading', { level: 1, name: 'New supplier invoice' })).toBeVisible()
    await settled(page)
    await field(page, 'Supplier').selectOption(supplier)
    await field(page, "Supplier's invoice number").fill(invoiceNumber)
    await field(page, 'Invoice date').fill(scJ1.gl_date)
    const line = page.getByRole('group', { name: 'Line 1' })
    await field(line, 'Account').selectOption(debit.account)
    await field(line, 'Project', false).selectOption(project)
    await field(line, 'Description').fill(scJ1.description)
    await field(line, 'Amount').fill(inputAmount(debit.txn_amount_minor))
    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/ap\/invoices\/\d+/)
    invoiceId = idFromUrl(page, 'invoices')
    await expect(page.getByTestId('invoice-number')).toHaveText(invoiceNumber)
    await decide(page, 'Submit for approval', `Submit invoice ${invoiceNumber} for approval?`, 'Submit for approval')
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    expect(await forcePost(page, `/supplier-invoices/${invoiceId}/approve`)).toEqual({ status: 403, code: 'forbidden' })
  })

  await test.step('james.holloway approves it from Approvals: SC-J1 is posted with the YAML lines and totals', async () => {
    await switchUser(page, D8_USERS.preparer)
    await openFromApprovals(page, entity, invoiceNumber)
    await decide(page, 'Approve', `Approve invoice ${invoiceNumber}?`, 'Approve and post')
    await expectResult(page, 'approved and posted')
    await page.locator('a[href*="/gl/journals/"]').first().click()
    await expectGlJournal(page, scJ1, { fmt, functional, sourceNumber: invoiceNumber })
    await shot('06-sc-j1')
    await expectNoSeriousAxe(page, testInfo, 'd8-sc-j1-journal')
  })

  for (const journalId of D1_MANUAL_IDS) {
    const spec = journalSpec(journalId)
    await test.step(`james.holloway prepares ${journalId} through the journal form; richard.ashworth approves and posts it`, async () => {
      await switchUser(page, D8_USERS.preparer)
      await page.goto(routeAt('/gl/journals/new'))
      await expect(page.getByRole('form', { name: 'New journal' })).toBeVisible()
      await page.getByLabel('GL date').fill(spec.gl_date)
      await page.getByLabel('Journal type').selectOption(H_JOURNAL_TYPE[journalId] ?? 'standard')
      await page.getByLabel('Description', { exact: true }).fill(spec.description)
      for (const [index, line] of spec.lines.entries()) {
        const n = index + 1
        await page.getByLabel(`Line ${n} account`).selectOption(line.account)
        await page.getByLabel(`Line ${n} ${line.side === 'Dr' ? 'debit' : 'credit'}`).fill(inputAmount(line.txn_amount_minor))
        if (line.dimensions.project) await page.getByLabel(`Line ${n} project`).selectOption(line.dimensions.project)
      }
      await expect(page.getByTestId('balance-status')).toHaveText('Balanced')
      await page.getByRole('button', { name: 'Submit for approval', exact: true }).click()
      await expect(page).toHaveURL(/\/gl\/journals\/\d+/)
      const number = (await page.getByTestId('journal-number').innerText()).trim()
      const journalUrl = page.url()
      await expect(page.getByText('You prepared this journal; another approver must approve it.')).toBeVisible()
      await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
      await switchUser(page, D8_USERS.controller)
      await page.goto(journalUrl)
      await page.getByRole('button', { name: 'Approve', exact: true }).click()
      await page.getByRole('dialog', { name: `Approve ${number}?` }).getByRole('button', { name: 'Approve', exact: true }).click()
      await expect(page.locator('span.status').first()).toHaveText('Approved')
      await page.getByRole('button', { name: 'Post to ledger' }).click()
      await page.getByRole('dialog', { name: `Post ${number} to the ledger?` }).getByRole('button', { name: 'Post to ledger' }).click()
      await expect(page.locator('span.status').first()).toHaveText('Posted')
      await expectGlJournal(page, spec, { fmt, functional })
      await shot(`07-${journalId.toLowerCase()}`)
    })
  }

  await test.step('H7 after: exactly the five Day 8 journals were added, each equal to the YAML once; E-J1 is still Proposed, no H-J5, October open', async () => {
    const { api, id } = await company(baseURL, D8_USERS.controller)
    try {
      for (const journalId of D1_IDS) expect(await postedJournalsEqual(api, id, journalSpec(journalId)), `${journalId} is posted exactly once`).toHaveLength(1)
      expect((await journalHeadsOf(api, id)).length, 'five journals were added').toBe((shared.journalsAtStart ?? NaN) + D1_IDS.length)
      expect((await octoberPosted(api, id)).length).toBe(octoberPostedBeforeD1() + D1_IDS.length)
      await expectH7(api, entity, 'after D1')
      const invoice = await api.get<{ status: string; journal: { id: number } | null }>(`/supplier-invoices/${invoiceId}`)
      expect(invoice.status).toBe('approved')
    } finally {
      await api.dispose()
    }
  })
})

test('d8 H7 and the derived trial balance on screen: H closing less E-J1 less H-J5, with and without zero balances, the statements against the ledger, and the drill from a statement line to the journal page', async ({ page }, testInfo) => {
  test.setTimeout(300_000)
  const baseURL = baseUrlOf(testInfo)
  const shot = (name: string) => evidenceShot(page, `d8-${name}-${testInfo.project.name}`)
  const { api, id } = await company(baseURL, D8_USERS.controller)
  const expected = derivedSharedTb()
  try {
    await test.step('H7: E-J1 Proposed, no H-J5, October open, no future period open; the five D1 journals are posted exactly once (ordering guard)', async () => {
      await expectH7(api, entity, 'H7')
      for (const journalId of D1_IDS) {
        const found = await postedJournalsEqual(api, id, journalSpec(journalId))
        expect(found, `${journalId} is posted exactly once (spec 25's D1 test has run in desktop-1920)`).toHaveLength(1)
      }
      expect((await octoberPosted(api, id)).length).toBe(octoberPostedBeforeD1() + D1_IDS.length)
    })

    await signInAs(page, D8_USERS.fd)
    const { fmt, functional } = await moneyFormatter(page, entity)
    const money = bracketed(fmt, functional)

    await test.step('the trial balance on screen equals H closing - E-J1 - H-J5, account by account, without zero balances', async () => {
      await page.goto(statementUrl('trial-balance'))
      await expect(page.getByRole('heading', { level: 1, name: 'Trial balance' })).toBeVisible()
      await settled(page)
      const rows = await expectTrialBalanceOnScreen(page, expected, fmt, functional, { showZero: false, label: 'TB' })
      expect(rows, 'the derived position lists at least the non-zero accounts').toBeGreaterThanOrEqual([...expected.net.values()].filter((value) => value !== 0).length)
      await expect(page.getByTestId('integrity-banner')).toContainText('Integrity checks passed')
      await expect(page.getByTestId('honesty-notes')).toContainText('Management information — unaudited; VAT, CIS and corporation tax out of scope')
      await shot('tb')
      await expectNoSeriousAxe(page, testInfo, 'd8-shared-tb')
    })

    await test.step('with show zero balances every account is listed and the zero ones show 0.00', async () => {
      await page.getByTestId('show-zero').click()
      await expect(page.getByTestId('show-zero')).toBeChecked()
      await settled(page)
      const rows = await expectTrialBalanceOnScreen(page, expected, fmt, functional, { showZero: true, label: 'TB with zero balances' })
      const everyAccount = await api.get<{ rows: unknown[] }>(`/reports/trial-balance?company_id=${id}&date_from=${range.from}&date_to=${range.to}&include_zero=true`)
      expect(rows, "every account the API lists with zero balances is listed on screen").toBe(everyAccount.rows.length)
    })

    await test.step("the Day 8 closing column equals Day 2's trial balance engine for the same date", async () => {
      expect(await expectDay2TrialBalanceEquals(api, id, range.from, range.to)).toBeGreaterThan(0)
    })

    await test.step('the statements on screen equal the derived ledger: profit, total assets, current liabilities, net assets, total equity, cash agrees across statements, retention disclosure', async () => {
      const net = (prefix: string) => [...expected.net].filter(([code]) => code.startsWith(prefix)).reduce((sum, [, value]) => sum + value, 0)
      const profit = -[...expected.net].filter(([code]) => code >= '4000').reduce((sum, [, value]) => sum + value, 0)
      await page.goto(statementUrl('profit-and-loss'))
      await settled(page)
      await expect(page.getByTestId('fs-pl-profit_for_period')).toHaveText(money(profit))
      for (const line of statementPlan('pl').filter((candidate) => /^acct_\d{4}$/.test(candidate.code))) {
        const account = line.code.slice(5)
        const value = -(expected.net.get(account) ?? 0)
        const shown = page.getByTestId(`fs-pl-${line.code}`)
        if (value !== 0) await expect(shown, `P&L ${account}`).toHaveText(money(value))
        else if ((await shown.count()) === 1) await expect(shown).toHaveText(money(0))
      }
      await page.goto(routeAt(`/reports/balance-sheet?as_at=${range.to}`))
      await settled(page)
      const assets = net('1')
      const liabilities = net('2')
      await expect(page.getByTestId('fs-bs-total_assets')).toHaveText(money(assets))
      await expect(page.getByTestId('fs-bs-current_liabilities')).toHaveText(money(liabilities))
      await expect(page.getByTestId('fs-bs-net_assets')).toHaveText(money(assets + liabilities))
      await expect(page.getByTestId('fs-bs-total_equity')).toHaveText(money(assets + liabilities))
      await expect(page.getByTestId('fs-bs-profit_for_period')).toHaveText(money(profit))
      await expect(page.getByTestId('fs-bs-retention-due-after-one-year')).toHaveText(fmt(retentionNoteMinor(), functional))
      expect(retentionNoteMinor(), "the disclosure is Day 6's release 2").toBe(barC().expected.figures.release_2_2027_11_22_minor)
      const cashOnBs = await page.getByTestId('fs-bs-cash_at_bank').innerText()
      await shot('bs')
      await page.goto(statementUrl('cash-flow'))
      await settled(page)
      await expect(page.getByTestId('fs-cf-cash_closing'), 'cash at the end = the balance sheet cash').toHaveText(cashOnBs)
      await expect(page.getByTestId('fs-cf-profit_for_period')).toHaveText(money(profit))
      await expect(page.getByTestId('integrity-banner')).toContainText('Integrity checks passed')
    })

    await test.step('H6 through the API: every drillable line, every account, every subtotal and every ledger entry agrees (shared database)', async () => {
      const result = await expectLedgerAgreement(api, id, range.from, range.to)
      expect(result.lines, 'lines drilled').toBeGreaterThan(30)
      expect(result.accounts, 'accounts whose ledger entries were added up').toBeGreaterThan(20)
    })

    await test.step('drill on screen: subtotal to its components, a line to its accounts, an account to its ledger entries, an entry to the journal page (SC-J1)', async () => {
      const scJ1 = journalSpec('SC-J1')
      const invoice = scJ1.lines.find((line) => line.side === 'Cr')?.dimensions.invoice ?? ''
      await page.goto(statementUrl('profit-and-loss'))
      await settled(page)
      await page.getByRole('button', { name: 'Drill into Gross profit', exact: true }).click()
      const panel = page.getByTestId('drill-panel')
      await expect(panel).toBeVisible()
      await expect(panel.getByTestId('drill-components-check')).toContainText('Agrees')
      await panel.getByRole('button', { name: 'Drill into Subcontractor costs', exact: true }).click()
      await expect(panel.getByTestId('drill-accounts-check')).toContainText('Agrees')
      const cost = scJ1.lines.find((line) => line.side === 'Dr')?.account ?? ''
      await expect(panel.getByTestId(`drill-account-${cost}`)).toHaveText(money(-(expected.net.get(cost) ?? 0)))
      await panel.getByRole('button', { name: `Show entries of ledger account ${cost}`, exact: true }).click()
      const entries = page.getByTestId(`drill-entries-${cost}`)
      await expect(entries.getByTestId(`drill-entries-check-${cost}`)).toContainText('Agrees')
      const entry = entries.locator('tr, li').filter({ hasText: invoice }).first()
      await expect(entry.getByTestId('source-document-link')).toHaveText(`Supplier invoice ${invoice}`)
      await shot('drill')
      await entry.locator('a[href*="/gl/journals/"]').first().click()
      await expect(page).toHaveURL(/\/gl\/journals\/\d+/)
      await expectGlJournal(page, scJ1, { fmt, functional, sourceNumber: invoice })
    })

    await test.step('the pack of the issued month: KPI revenue and the fingerprint warning belong to the ledger as it now stands', async () => {
      const packs = await api.get<{ items: { id: number; period: string; status: string }[] }>(`/management-accounts?company_id=${id}`)
      const october = packs.items.find((pack) => pack.period === packMonth && pack.status === 'issued')
      expect(october, 'the October pack was issued by spec 25').toBeTruthy()
      await page.goto(routeAt(`/reports/management-accounts/${october?.id}`))
      await settled(page)
      const added = D1_IDS.reduce((sum, journalId) => sum + journalSpec(journalId).lines.length, 0)
      await expect(page.getByTestId('ledger-change-warning')).toContainText(`the ledger has changed since this pack was issued (${added} entries)`)
      await expect(page.getByTestId('kpi-revenue-month')).toHaveText(money(-(expected.net.get('4000') ?? 0)))
      await shot('pack-warning')
    })
  } finally {
    await api.dispose()
  }
})

test('d8 F1 on screen: all 24 project figures and the breakdowns of BTH, the CSV and Day 6 agree, and no journal is posted', async ({ page }, testInfo) => {
  test.setTimeout(300_000)
  const baseURL = baseUrlOf(testInfo)
  const f = barF()
  const code = f.inputs.project.code
  const { api, id } = await company(baseURL, D8_USERS.controller)
  try {
    const before = (await journalHeadsOf(api, id)).length
    await signInAs(page, D8_USERS.controller)
    const { fmt, functional } = await moneyFormatter(page, entity)
    await page.goto(routeAt(`/reports/projects?as_at=${f.inputs.reporting_date}`))
    await expect(page.getByRole('heading', { level: 1, name: 'Project profitability' })).toBeVisible()
    await settled(page)
    await expect(page.getByTestId('tie-out-summary')).toContainText('Ledger tie-out agrees for every project.')
    await expect(page.getByTestId('honesty-notes')).toContainText('Illustrative work-in-progress')
    await expect(page.getByTestId(`wip-${code}`)).toContainText('Illustrative work-in-progress — not posted to the ledger')
    await expect(page.getByTestId(`take-on-${code}`)).toContainText('pre-ledger take-on — not posted to this ledger')
    const figures = Object.entries(f.expected.figures)
    expect(figures, 'the 24 keys of scenario F').toHaveLength(24)
    for (const [key, value] of figures) {
      const shown = page.getByTestId(`rp-${code}-${key}`)
      await expect(shown, `figure ${key} is on screen once`).toHaveCount(1)
      if (key === 'overrun_flag') await expect(shown, key).toHaveAttribute('data-value', String(value))
      else if (key.endsWith('_pp')) await expect(shown, key).toHaveText(`${String(value)} percentage points`)
      else if (key.endsWith('_pct')) await expect(shown, key).toHaveText(`${String(value)}%`)
      else await expect(shown, key).toHaveText(fmt(Number(value), functional))
    }
    const breakdowns = [
      ['actual_cost_breakdown', f.inputs.actual_cost_breakdown],
      ['open_commitments_breakdown', f.inputs.open_commitments_breakdown],
    ] as const
    for (const [name, values] of breakdowns) {
      const entries = Object.entries(values)
      const shownCategories = (await page.locator(`[data-testid^="rp-${code}-${name}-"]`).evaluateAll((elements) => elements.map((element) => element.getAttribute('data-testid') ?? ''))).map((id) => id.replace(`rp-${code}-${name}-`, ''))
      const wanted = entries.map(([key]) => key.replace(/_minor$/, ''))
      expect(shownCategories, `${name} shows every YAML category`).toEqual(expect.arrayContaining(wanted))
      for (const extra of shownCategories.filter((category) => !wanted.includes(category))) await expect(page.getByTestId(`rp-${code}-${name}-${extra}`), `${name}: the extra category ${extra} is 0`).toHaveText(fmt(0, functional))
      for (const [key, minor] of entries) await expect(page.getByTestId(`rp-${code}-${name}-${key.replace(/_minor$/, '')}`), `${name} ${key}`).toHaveText(fmt(minor, functional))
    }
    await expect(page.getByTestId(`rp-${code}-tie_out-agrees`)).toHaveText('Agrees')
    await expectNoSeriousAxe(page, testInfo, 'd8-f1-projects')
    await evidenceShot(page, `d8-f1-${testInfo.project.name}`)

    // The CSV is the same engine call: BTH's row equals the YAML.
    const href = await page.getByTestId('export-csv').getAttribute('href')
    expect(href).toBeTruthy()
    const csv = await page.request.get(href ?? '')
    expect(csv.status()).toBe(200)
    const row = parseCsv(await csv.text()).find((record) => record.project_code === code)
    expect(row, 'BTH has a row in the CSV').toBeTruthy()
    for (const [key, value] of figures) expect(row?.[key], `CSV ${key}`).toBe(String(value))

    // Day 6's own output for every project equals the report row (no second calculation).
    const report = await api.get<{ items: { project_id: number; project_code: string; figures: Record<string, unknown> }[] }>(`/reports/project-profitability?company_id=${id}&as_at=${f.inputs.reporting_date}`)
    expect(report.items.length, 'the report lists every project').toBeGreaterThan(1)
    const projects = await api.get<{ id: number; code: string }[]>(`/projects?company_id=${id}`)
    expect(report.items.map((item) => item.project_code).sort()).toEqual(projects.map((project) => project.code).sort())
    for (const item of report.items) {
      const day6 = await api.get<{ figures: Record<string, unknown> }>(`/projects/${item.project_id}/finance?as_at=${f.inputs.reporting_date}`)
      for (const key of figures.map(([name]) => name)) expect(item.figures[key], `${item.project_code} ${key}: the report row equals Day 6's output`).toEqual(day6.figures[key])
    }
    expect((await journalHeadsOf(api, id)).length, 'F1 posts no journal for BTH or anything else').toBe(before)
    const lct = report.items.find((item) => item.project_code === (journalSpec('SC-J1').lines.find((line) => line.side === 'Dr')?.dimensions.project ?? ''))
    expect(lct, 'the D1 project is in the report').toBeTruthy()
  } finally {
    await api.dispose()
  }
})

test('d8 FP&A screens and the issued pack after the ledger changed: variance, forecast outturn, scenario arithmetic, the ZIP downloaded and its CSV figures equal the screen, print button; nothing posted', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', onceNote)
  test.setTimeout(600_000)
  const baseURL = baseUrlOf(testInfo)
  const { api, id } = await company(baseURL, D8_USERS.controller)
  try {
    const before = (await journalHeadsOf(api, id)).length
    const expectedTb = derivedSharedTb()
    const net = (account: string) => expectedTb.net.get(account) ?? 0
    await signInAs(page, D8_USERS.fd)
    const { fmt, functional } = await moneyFormatter(page, entity)
    const money = bracketed(fmt, functional)
    const budgets = await api.get<{ items: { id: number; status: string }[] }>(`/budgets?company_id=${id}`)
    const budget = budgets.items.find((item) => item.status === 'approved')
    if (!budget) throw new Error('No approved budget: the FP&A walk has not run')
    const forecasts = await api.get<{ items: { id: number; status: string }[] }>(`/forecasts?company_id=${id}`)
    const forecast = forecasts.items.find((item) => item.status === 'approved')
    if (!forecast) throw new Error('No approved forecast: the FP&A walk has not run')

    await test.step('budget versus actual for the month: the 4000 actual is the ledger, the budget is the CSV, variance and favourable/adverse follow the API', async () => {
      await page.goto(routeAt(`/fpa/variance?budget_id=${budget.id}&from=${packMonth}&to=${packMonth}`))
      await expect(page.getByRole('heading', { level: 1, name: 'Budget versus actual' })).toBeVisible()
      await settled(page)
      const variance = await api.get<{ lines: { line_code: string; month: { actual_minor: number; budget_minor: number; variance_minor: number; status: string } }[]; accounts: { account_code: string; month: { actual_minor: number; budget_minor: number; variance_minor: number } }[] }>(
        `/budget-variance?company_id=${id}&budget_id=${budget.id}&date_from=${range.from}&date_to=${range.to}`,
      )
      const revenue = variance.accounts.find((account) => account.account_code === '4000')
      expect(revenue?.month.actual_minor, 'API: 4000 actual is the ledger').toBe(-net('4000'))
      expect(revenue?.month.budget_minor, 'API: 4000 budget is the demo CSV').toBe(budgetAmounts.get(`4000|${packMonth}`))
      await expect(page.getByTestId('va-actual-4000')).toHaveText(money(-net('4000')))
      await expect(page.getByTestId('va-budget-4000')).toHaveText(money(budgetAmounts.get(`4000|${packMonth}`) ?? NaN))
      // The layout lines the profit and loss itself shows for the same month (never fewer than its subtotals) must all be in the variance lines.
      const pl = await api.get<{ lines: { code: string; line_type: string }[] }>(`/reports/profit-and-loss?company_id=${id}&date_from=${range.from}&date_to=${range.to}`)
      const wantedLines = pl.lines.filter((line) => line.line_type !== 'note').map((line) => line.code)
      expect(wantedLines.length, 'the profit and loss of the month has lines').toBeGreaterThan(0)
      expect(variance.lines.map((line) => line.line_code), 'every profit and loss line of the month is a variance line').toEqual(expect.arrayContaining(wantedLines))
      for (const line of variance.lines) {
        const cell = line.month
        await expect(page.getByTestId(`va-actual-${line.line_code}`), `${line.line_code} actual`).toHaveText(money(cell.actual_minor))
        await expect(page.getByTestId(`va-budget-${line.line_code}`), `${line.line_code} budget`).toHaveText(money(cell.budget_minor))
        await expect(page.getByTestId(`va-variance-${line.line_code}`), `${line.line_code} variance`).toHaveText(money(cell.variance_minor))
        await expect(page.getByTestId(`va-status-${line.line_code}`).getByTestId('variance-status'), `${line.line_code} in words`).toHaveAttribute('data-status', cell.status)
      }
      await expect(page.getByText('Synthetic demonstration budget').first()).toBeVisible()
      await evidenceShot(page, 'd8-variance')
      // The CSV of the same call.
      const href = await page.getByTestId('export-csv').getAttribute('href')
      const csv = parseCsv(await (await page.request.get(href ?? '')).text())
      const row = csv.find((record) => record.level === 'account' && record.code === '4000')
      expect(row?.month_actual_minor, 'CSV 4000 actual = the screen').toBe(String(-net('4000')))
    })

    await test.step('forecast outturn: actual to date from the ledger, forecast months from the edits and the budget, outturn and variance computed here', async () => {
      await page.goto(routeAt(`/fpa/forecasts/${forecast.id}`))
      await settled(page)
      const months = [...new Set(budgetRows.map((row) => row.period))].sort()
      const after = months.filter((month) => month > demo.forecast.actuals_through)
      for (const account of ['4000', '5200']) {
        const actual = account === '4000' ? -net('4000') : net(account)
        const edits = new Map(demo.forecast.edits.filter((edit) => edit.account_code === account).map((edit) => [edit.period, edit.amount_minor]))
        const remaining = after.reduce((sum, month) => sum + (edits.get(month) ?? budgetAmounts.get(`${account}|${month}`) ?? 0), 0)
        await expect(page.getByTestId(`fo-actual-${account}`), `${account} actual to date`).toHaveText(money(actual))
        await expect(page.getByTestId(`fo-remaining-${account}`), `${account} forecast remaining`).toHaveText(money(remaining))
        await expect(page.getByTestId(`fo-outturn-${account}`), `${account} outturn`).toHaveText(money(actual + remaining))
        await expect(page.getByTestId(`fo-budget-${account}`), `${account} budget`).toHaveText(money(budgetTotal(account)))
        await expect(page.getByTestId(`fo-variance-${account}`), `${account} variance`).toHaveText(money(actual + remaining - budgetTotal(account)))
      }
      await expect(page.getByTestId(`cell-4000-${demo.forecast.actuals_through}`)).toHaveAttribute('data-source', 'actual')
      await evidenceShot(page, 'd8-forecast')
      await expectNoSeriousAxe(page, testInfo, 'd8-forecast')
    })

    await test.step('scenario: the 4000 line is the base with the driver applied half-up once per month; the screen equals the API; nothing is posted', async () => {
      const list = await api.get<{ items: { id: number }[] }>(`/forecast-scenarios?company_id=${id}`)
      const scenarioId = shared.scenarioId ?? list.items[0]?.id
      const scenario = await api.get<{ accounts: { account_code: string; base_months_minor: number[]; scenario_months_minor: number[]; scenario_total_minor: number }[]; months: { period: string }[]; profit: { impact_minor: number } }>(`/forecast-scenarios/${scenarioId}`)
      const driver = demo.scenario.assumptions.find((assumption) => assumption.driver === 'revenue_pct')
      if (!driver) throw new Error('The demo has no revenue driver')
      const hundredths = BigInt(driver.value_pct.replace('.', ''))
      const row = scenario.accounts.find((account) => account.account_code === '4000')
      if (!row) throw new Error('No 4000 in the scenario')
      const expectedMonths = row.base_months_minor.map((base, index) => {
        const period = scenario.months[index]?.period ?? ''
        if (period < driver.from_period) return base
        const numerator = BigInt(base) * (10000n + hundredths)
        return Number((numerator + 5000n) / 10000n)
      })
      expect(row.scenario_months_minor, 'each month rounded half-up once').toEqual(expectedMonths)
      await page.goto(routeAt(`/fpa/scenarios/${scenarioId}`))
      await settled(page)
      await expect(page.getByTestId('sc-scenario-4000')).toHaveText(money(row.scenario_total_minor))
      await expect(page.getByTestId('impact-difference')).toHaveText(money(scenario.profit.impact_minor))
      await expect(page.getByText('What-if scenario — not a forecast of record').first()).toBeVisible()
      await evidenceShot(page, 'd8-scenario')
      await expectNoSeriousAxe(page, testInfo, 'd8-scenario')
    })

    await test.step('the issued pack: the warning says how many entries were added since it was issued, and the ZIP export equals the screen', async () => {
      const packs = await api.get<{ items: { id: number; period: string; status: string }[] }>(`/management-accounts?company_id=${id}`)
      const pack = packs.items.find((item) => item.period === packMonth && item.status === 'issued')
      if (!pack) throw new Error('The October pack is not issued')
      await page.goto(routeAt(`/reports/management-accounts/${pack.id}`))
      await settled(page)
      const added = D1_IDS.reduce((sum, journalId) => sum + journalSpec(journalId).lines.length, 0)
      await expect(page.getByTestId('ledger-change-warning')).toContainText(`(${added} entries)`)
      await expect(page.getByTestId('issued-fingerprint')).not.toHaveText(await page.getByTestId('ledger-fingerprint').innerText())
      const download = page.waitForEvent('download')
      await page.getByTestId('export-zip').click()
      const file = await download
      const target = path.join(runDir(), `pack-${pack.id}.zip`)
      await file.saveAs(target)
      const files = readZip(target)
      for (const name of ['01-kpis.csv', '02-profit-and-loss.csv', '03-balance-sheet.csv', '04-cash-flow.csv', '05-trial-balance.csv', '06-project-profitability.csv', 'README.txt', 'manifest.json']) expect(Object.keys(files), `the ZIP holds ${name}`).toContain(name)
      for (const [name, section] of [
        ['02-profit-and-loss.csv', 'pl'],
        ['03-balance-sheet.csv', 'bs'],
        ['04-cash-flow.csv', 'cf'],
      ] as const) {
        const rows = parseCsv(files[name] ?? '')
        expect(rows.length, `${name} has lines`).toBeGreaterThan(5)
        for (const row of rows) {
          const shown = page.getByTestId(`fs-${section}-${row.line_code}`)
          await expect(shown, `${name}: ${row.line_code} is on screen`).toHaveCount(1)
          await expect(shown, `${name}: ${row.line_code}`).toHaveText(money(Number(row.amount_minor)))
        }
      }
      const tb = parseCsv(files['05-trial-balance.csv'] ?? '')
      // Not an empty loop: every account with a non-zero derived balance is a CSV row, and the CSV has its one TOTAL row.
      const wantedAccounts = [...expectedTb.net].filter(([, balance]) => balance !== 0).map(([account]) => account)
      expect(wantedAccounts.length, 'the derived trial balance has accounts').toBeGreaterThan(0)
      expect(tb.map((row) => row.account_code), 'the trial balance CSV lists every non-zero account').toEqual(expect.arrayContaining(wantedAccounts))
      expect(tb.filter((row) => row.account_code === 'TOTAL'), 'the trial balance CSV has one TOTAL row').toHaveLength(1)
      for (const row of tb) {
        if (row.account_code === 'TOTAL') {
          await expect(page.getByTestId('fs-tb-total-dr')).toHaveText(money(Number(row.closing_debit_minor)))
          await expect(page.getByTestId('fs-tb-total-cr')).toHaveText(money(Number(row.closing_credit_minor)))
        } else {
          await expect(page.getByTestId(`fs-tb-${row.account_code}-dr`), `TB CSV ${row.account_code} Dr`).toHaveText(money(Number(row.closing_debit_minor)))
          await expect(page.getByTestId(`fs-tb-${row.account_code}-cr`), `TB CSV ${row.account_code} Cr`).toHaveText(money(Number(row.closing_credit_minor)))
          expect(Number(row.closing_debit_minor) - Number(row.closing_credit_minor), `TB CSV ${row.account_code} = derived ledger`).toBe(net(row.account_code))
        }
      }
      expect((JSON.parse(files['manifest.json'] ?? '{}') as { ledger_fingerprint: string }).ledger_fingerprint).toBe(await page.getByTestId('ledger-fingerprint').innerText())
      await page.evaluate(() => {
        ;(window as unknown as { __printed: number }).__printed = 0
        window.print = () => {
          ;(window as unknown as { __printed: number }).__printed += 1
        }
      })
      await page.getByRole('button', { name: 'Print / save as PDF', exact: true }).click()
      expect(await page.evaluate(() => (window as unknown as { __printed: number }).__printed), 'the print button prints the page').toBe(1)
      await expect(page.getByTestId('honesty-notes').filter({ hasText: 'There is no server-side PDF' })).toHaveCount(1)
      const runs = await api.get<{ items: { kind: string; format: string; management_account_id: number | null }[] }>(`/exports?company_id=${id}`)
      expect(runs.items.some((run) => run.format === 'zip' && run.management_account_id === pack.id), 'the export wrote a report run').toBe(true)
    })

    await test.step('nothing was posted by the FP&A screens and the pack', async () => {
      expect((await journalHeadsOf(api, id)).length).toBe(before)
      await expectH7(api, entity, 'after the FP&A screens')
    })
  } finally {
    await api.dispose()
  }
})

test('d8 the FP&A and pack facts at this width: the budget is approved and immutable, the forecast and its draft version exist, the pack is issued with its warning, the November pack carries none', async ({ page }, testInfo) => {
  const baseURL = baseUrlOf(testInfo)
  const { api, id } = await company(baseURL, D8_USERS.controller)
  try {
    const budgets = await api.get<{ items: { id: number; code: string; status: string }[] }>(`/budgets?company_id=${id}`)
    expect(budgets.items.map((item) => item.status), 'one approved budget (the FP&A walk has run in desktop-1920)').toEqual(['approved'])
    const forecasts = await api.get<{ items: { id: number; status: string }[] }>(`/forecasts?company_id=${id}`)
    expect(forecasts.items.map((item) => item.status).sort(), 'the approved forecast and the draft version made from the scenario').toEqual(['approved', 'draft'])
    const packs = await api.get<{ items: { id: number; period: string; status: string }[] }>(`/management-accounts?company_id=${id}`)
    const october = packs.items.find((pack) => pack.period === packMonth)
    const november = packs.items.find((pack) => pack.period === '2026-11')
    expect(october?.status).toBe('issued')
    expect(november?.status, 'the November pack is waiting for a user who may issue it').toBe('in_review')
    await signInAs(page, D8_USERS.fd)
    await page.goto(routeAt('/fpa/budgets'))
    await expect(page.getByTestId('budget-list')).toContainText('Budget v1')
    await expect(page.getByTestId('budget-list')).toContainText('Approved')
    await page.goto(routeAt(`/reports/management-accounts/${october?.id}`))
    await settled(page)
    await expect(page.getByTestId('ledger-change-warning')).toBeVisible()
    await expect(page.getByTestId('kpi-revenue-month')).toBeVisible()
    await page.goto(routeAt(`/reports/management-accounts/${november?.id}`))
    await settled(page)
    await expect(page.getByTestId('ledger-change-warning'), 'a pack that is not issued carries no warning').toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Issue pack', exact: true })).toBeVisible()
    await page.goto(routeAt('/reports/management-accounts'))
    await expect(page.getByRole('link', { name: monthName(packMonth) })).toBeVisible()
    await expect(page.getByRole('link', { name: monthName('2026-11') })).toBeVisible()
    await expectNoSeriousAxe(page, testInfo, 'd8-pack-list')
  } finally {
    await api.dispose()
  }
})
