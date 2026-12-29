import { expect, test } from '@playwright/test'
import { expectGlJournal, moneyFormatter, signInAs } from './support/d3'
import {
  D8_USERS,
  FIGURE_PLACES,
  barC,
  barH,
  bracketed,
  companyIdOf,
  expectDay2TrialBalanceEquals,
  expectLedgerAgreement,
  expectStatementOnScreen,
  guardIsolatedH,
  expectTrialBalanceOnScreen,
  figurePlan,
  hClosingTb,
  journalSpec,
  octoberPosted,
  postedJournalsEqual,
  retentionNoteMinor,
  statementPlan,
  statementRoute,
} from './support/d8'
import { apiAs } from './support/d4'
import { evidenceShot, expectNoSeriousAxe, settled } from './support/helpers'
import { expectNoOverflow } from './support/d3'

/**
 * Day 8 gate H1-H5 ON SCREEN (plan decision D3) on the THIRD backend and Vite pair (127.0.0.1:8102 / 5176), over the isolated H database that
 * scripts/build_h_world_db.py builds through the app: the statement-date posted set of scenario H (23 journals, E-J1 approved and posted, H-J5
 * cleared), October NOT closed. Read-only, so it runs at all four viewports. Every expected value comes from scenario-H.yaml at run time through
 * the label to line-code map (fails both ways); nothing is copied here. This database is never the shared e2e database.
 */
const BASE_URL = 'http://127.0.0.1:5176'
test.use({ baseURL: BASE_URL })

const h = barH()
const entity = h.entity
const range = { from: h.inputs.period.start, to: h.inputs.period.end }
const route = (page: string) => `/reports/${page}?entity=${entity}&date_from=${range.from}&date_to=${range.to}`
const balanceSheetRoute = `/reports/balance-sheet?entity=${entity}&as_at=${range.to}`

test.beforeAll(async () => {
  try {
    const response = await fetch(`${BASE_URL}/api/v1/health`)
    if (!response.ok) throw new Error(`status ${response.status}`)
  } catch (error) {
    throw new Error(`The third pair (8102 / 5176) is not running: ${String(error)}. It is started by playwright.config.ts unless NSIMBE_E2E_H_PAIR=off, or unless test files were named on the command line and spec 27 is not one of them.`, { cause: error })
  }
})
// After the health check above, so a missing pair gives that message: the isolated database is unchanged by this read-only spec (what H7 means here).
guardIsolatedH(BASE_URL, entity)

async function financeDirector(page: Parameters<typeof signInAs>[0]) {
  await signInAs(page, D8_USERS.fd)
  const { fmt, functional } = await moneyFormatter(page, entity)
  expect(functional).toBe(h.functional_currency)
  return { fmt, functional, money: bracketed(fmt, functional) }
}

test('H0: the isolated database holds exactly the 25 MCUK October journals of the H statement date, each equal to the YAML, and the opening balances; October is open', async () => {
  const api = await apiAs(BASE_URL, D8_USERS.controller)
  try {
    const id = await companyIdOf(api, entity)
    const ids = [...h.inputs.close_sequence.before_attempt_1.posted, 'E-J1', 'H-J5']
    expect(ids.length, 'the 23 posted before attempt 1 plus E-J1 and H-J5').toBe(25)
    expect(h.inputs.close_sequence.between_attempt_1_and_2, 'E-J1 and H-J5 are the two journals between the attempts').toHaveLength(2)
    for (const journalId of ids) expect(await postedJournalsEqual(api, id, journalSpec(journalId)), `${journalId} is posted exactly once, equal to the YAML`).toHaveLength(1)
    expect((await octoberPosted(api, id)).length, 'no other October journal exists').toBe(25)
    // Opening balances at the day before October.
    const opening = await api.get<{ rows: { code: string; debit_minor: number; credit_minor: number }[]; total_debit_minor: number; total_credit_minor: number }>(`/trial-balance?company_id=${id}&as_at=${h.inputs.opening_trial_balance.date}`)
    const shown = opening.rows.filter((row) => row.debit_minor !== 0 || row.credit_minor !== 0).map((row) => [row.code, row.debit_minor, row.credit_minor])
    const wanted = h.inputs.opening_trial_balance.rows.map((row) => [row.account, row.dr_minor, row.cr_minor]).sort((a, b) => String(a[0]).localeCompare(String(b[0])))
    expect(shown.sort((a, b) => String(a[0]).localeCompare(String(b[0]))), 'the opening trial balance equals the YAML rows').toEqual(wanted)
    expect([opening.total_debit_minor, opening.total_credit_minor]).toEqual([h.inputs.opening_trial_balance.totals.dr_minor, h.inputs.opening_trial_balance.totals.cr_minor])
    const periods = await api.get<{ start_date: string; end_date: string; status: string }[]>(`/financial-periods?company_id=${id}`)
    expect(periods.find((period) => period.start_date <= range.from && period.end_date >= range.to)?.status, 'October is not closed').toBe('open')
  } finally {
    await api.dispose()
  }
})

test('H1: the trial balance on screen has the 29 YAML rows and the totals, and every zero-balance account is absent or 0.00, with and without show zero balances', async ({ page }, testInfo) => {
  const { fmt, functional } = await financeDirector(page)
  const yaml = h.expected.closing_trial_balance
  const expected = hClosingTb()
  expect(yaml.rows).toHaveLength(29)
  expect([expected.totalDr, expected.totalCr], 'the YAML rows add up to the YAML totals').toEqual([yaml.totals.dr_minor, yaml.totals.cr_minor])
  await page.goto(route('trial-balance'))
  await expect(page.getByRole('heading', { level: 1, name: 'Trial balance' })).toBeVisible()
  await settled(page)
  await expectTrialBalanceOnScreen(page, expected, fmt, functional, { showZero: false, label: 'H1' })
  await expect(page.getByTestId('integrity-banner')).toContainText('Integrity checks passed')
  await expectNoOverflow(page, 'H1 trial balance')
  await expectNoSeriousAxe(page, testInfo, 'h1-trial-balance')
  await evidenceShot(page, `d8-h1-tb-${testInfo.project.name}`)
  for (const account of yaml.zero_balance_accounts) {
    const row = page.getByTestId(`fs-tb-row-${account}`)
    if ((await row.count()) === 1) {
      await expect(page.getByTestId(`fs-tb-${account}-dr`), `zero account ${account} Dr`).toHaveText(fmt(0, functional))
      await expect(page.getByTestId(`fs-tb-${account}-cr`), `zero account ${account} Cr`).toHaveText(fmt(0, functional))
    }
  }
  await page.getByTestId('show-zero').click()
  await expect(page.getByTestId('show-zero')).toBeChecked()
  await settled(page)
  await expectTrialBalanceOnScreen(page, expected, fmt, functional, { showZero: true, label: 'H1 with zero balances' })
  for (const account of yaml.zero_balance_accounts) {
    await expect(page.getByTestId(`fs-tb-row-${account}`), `zero account ${account} is listed with show zero`).toHaveCount(1)
    await expect(page.getByTestId(`fs-tb-${account}-dr`)).toHaveText(fmt(0, functional))
    await expect(page.getByTestId(`fs-tb-${account}-cr`)).toHaveText(fmt(0, functional))
  }
  await expectNoOverflow(page, 'H1 trial balance with zero balances')
  const api = await apiAs(BASE_URL, D8_USERS.controller)
  try {
    const rows = await expectDay2TrialBalanceEquals(api, await companyIdOf(api, entity), range.from, range.to)
    expect(rows, 'the Day 8 closing column equals the Day 2 trial balance (29 non-zero accounts)').toBe(yaml.rows.length)
  } finally {
    await api.dispose()
  }
})

test('H2: the profit and loss on screen has the 15 YAML lines in order, every other line 0', async ({ page }, testInfo) => {
  const { fmt, functional } = await financeDirector(page)
  await page.goto(route('profit-and-loss'))
  await expect(page.getByRole('heading', { level: 1, name: 'Profit and loss' })).toBeVisible()
  await settled(page)
  expect(await expectStatementOnScreen(page, 'pl', fmt, functional, 'H2')).toBe(15)
  await expect(page.getByTestId('honesty-notes')).toContainText('Management information — unaudited; VAT, CIS and corporation tax out of scope')
  await expect(page.getByTestId('honesty-notes')).toContainText('LCT site costs stay in overheads')
  await expect(page.getByTestId('integrity-banner')).toContainText('Integrity checks passed')
  await expectNoOverflow(page, 'H2')
  await expectNoSeriousAxe(page, testInfo, 'h2-profit-and-loss')
  await evidenceShot(page, `d8-h2-pl-${testInfo.project.name}`)
})

test('H3: the balance sheet on screen has the 20 YAML lines in order, the retention disclosure is the integer in the YAML and Day 6 release 2, and the sheet balances', async ({ page }, testInfo) => {
  const { fmt, functional, money } = await financeDirector(page)
  await page.goto(balanceSheetRoute)
  await expect(page.getByRole('heading', { level: 1, name: 'Balance sheet' })).toBeVisible()
  await settled(page)
  expect(await expectStatementOnScreen(page, 'bs', fmt, functional, 'H3')).toBe(20)
  const retention = retentionNoteMinor()
  await expect(page.getByTestId('fs-bs-retention-due-after-one-year')).toHaveText(fmt(retention, functional))
  expect(retention, "the disclosure equals scenario C's release 2 (Day 6's retention disclosure engine, not recomputed)").toBe(barC().expected.figures.release_2_2027_11_22_minor)
  const plan = Object.fromEntries(statementPlan('bs').map((line) => [line.code, line.minor]))
  expect((plan.total_assets ?? NaN) + (plan.current_liabilities ?? NaN), 'total assets + current liabilities = net assets').toBe(plan.net_assets)
  expect(plan.net_assets, 'net assets = total equity').toBe(plan.total_equity)
  await expect(page.getByTestId('fs-bs-total_assets')).toHaveText(money(plan.total_assets ?? NaN))
  await expect(page.getByTestId('integrity-banner')).toContainText('Integrity checks passed')
  await expectNoOverflow(page, 'H3')
  await expectNoSeriousAxe(page, testInfo, 'h3-balance-sheet')
  await evidenceShot(page, `d8-h3-bs-${testInfo.project.name}`)
})

test('H4: the cash flow on screen has the 20 YAML lines in order, opening cash plus the net increase is closing cash, and closing cash is the balance sheet cash', async ({ page }, testInfo) => {
  const { fmt, functional } = await financeDirector(page)
  await page.goto(route('cash-flow'))
  await expect(page.getByRole('heading', { level: 1, name: 'Cash flow' })).toBeVisible()
  await settled(page)
  expect(await expectStatementOnScreen(page, 'cf', fmt, functional, 'H4')).toBe(20)
  const plan = Object.fromEntries(statementPlan('cf').map((line) => [line.code, line.minor]))
  expect((plan.cash_opening ?? NaN) + (plan.net_increase_cash ?? NaN), 'opening cash + net increase = closing cash').toBe(plan.cash_closing)
  await expect(page.getByTestId('integrity-banner')).toContainText('Integrity checks passed')
  await expect(page.getByTestId('fs-cf-unclassified_movement'), 'no unclassified movement').toHaveCount(0)
  await expectNoOverflow(page, 'H4')
  await expectNoSeriousAxe(page, testInfo, 'h4-cash-flow')
  await evidenceShot(page, `d8-h4-cf-${testInfo.project.name}`)
  const api = await apiAs(BASE_URL, D8_USERS.controller)
  try {
    const id = await companyIdOf(api, entity)
    const bs = await api.get<{ lines: { code: string; amount_minor: number }[] }>(statementRoute('bs', id, range.from, range.to))
    expect(bs.lines.find((line) => line.code === 'cash_at_bank')?.amount_minor, 'closing cash = the balance sheet cash').toBe(plan.cash_closing)
  } finally {
    await api.dispose()
  }
})

test('H5: the nine numeric figures are read from the statement screens, not recomputed', async ({ page }, testInfo) => {
  const { fmt, functional } = await financeDirector(page)
  const money = bracketed(fmt, functional)
  const pages = { tb: route('trial-balance'), pl: route('profit-and-loss'), bs: balanceSheetRoute, cf: route('cash-flow') } as const
  const plan = figurePlan()
  expect(plan, 'the nine numeric rows of expected.figures').toHaveLength(9)
  for (const [place, url] of Object.entries(pages)) {
    await page.goto(url)
    await settled(page)
    for (const { figure, minor } of plan) {
      for (const where of FIGURE_PLACES[figure] ?? []) {
        if (where.page !== place) continue
        for (const testId of where.testIds) await expect(page.getByTestId(testId), `${figure} (${testId})`).toHaveText(money(minor))
      }
    }
    await expectNoOverflow(page, `H5 ${place}`)
  }
  await expectNoSeriousAxe(page, testInfo, 'h5-figures')
})

test('H6 on the isolated database: every line, account, subtotal and ledger entry agrees through the API; one drill on screen from a statement line to the journal page', async ({ page }, testInfo) => {
  const api = await apiAs(BASE_URL, D8_USERS.controller)
  try {
    const id = await companyIdOf(api, entity)
    const result = await expectLedgerAgreement(api, id, range.from, range.to)
    expect(result.lines).toBeGreaterThan(30)
    expect(result.accounts).toBeGreaterThan(20)
  } finally {
    await api.dispose()
  }
  const { fmt, functional, money } = await financeDirector(page)
  const hJ1 = journalSpec('H-J1')
  const expense = hJ1.lines.find((line) => line.side === 'Dr')
  if (!expense) throw new Error('H-J1 has no debit line')
  const planned = statementPlan('pl').find((line) => line.code === `acct_${expense.account}`)
  if (!planned) throw new Error(`No P&L line for account ${expense.account}`)
  await page.goto(route('profit-and-loss'))
  await settled(page)
  await page.getByRole('button', { name: `Drill into ${(await page.getByTestId(`fs-pl-row-${planned.code}`).locator('button').first().innerText()).trim()}`, exact: true }).click()
  const panel = page.getByTestId('drill-panel')
  await expect(panel.getByTestId(`drill-account-${expense.account}`)).toHaveText(money(planned.minor))
  await expect(panel.getByTestId('drill-accounts-check')).toContainText('Agrees')
  await panel.getByRole('button', { name: `Show entries of ledger account ${expense.account}`, exact: true }).click()
  const entries = page.getByTestId(`drill-entries-${expense.account}`)
  await expect(entries.getByTestId(`drill-entries-check-${expense.account}`)).toContainText('Agrees')
  await expect(entries.locator('a[href*="/gl/journals/"]'), 'the account has exactly the one H-J1 entry').toHaveCount(1)
  await entries.locator('a[href*="/gl/journals/"]').first().click()
  await expect(page).toHaveURL(/\/gl\/journals\/\d+/)
  await expectGlJournal(page, hJ1, { fmt, functional })
  await expectNoOverflow(page, 'H6 journal page')
  await expectNoSeriousAxe(page, testInfo, 'h6-drill-journal')
})
