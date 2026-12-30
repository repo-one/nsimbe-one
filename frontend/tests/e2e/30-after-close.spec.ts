import path from 'node:path'
import { expect, test, type TestInfo } from '@playwright/test'
import { expectNoOverflow, inputAmount, moneyFormatter, signInAs } from './support/d3'
import { apiAs, companyIdOf } from './support/d4'
import {
  D1_IDS,
  D8_USERS,
  FIGURE_PLACES,
  H_JOURNAL_TYPE,
  barH,
  bracketed,
  expectDay2TrialBalanceEquals,
  expectLedgerAgreement,
  expectStatementOnScreen,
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
import { D9_USERS, auditRoute, baseUrlOf, closeFigure, closeH, closePageOf, closedWord, hPeriod, journalCounts, visit } from './support/d9'
import { evidenceShot, expectNoSeriousAxe, settled } from './support/helpers'

/**
 * Day 9 after the close, projects `d9-after-1920/1440/768/390` (plan D1): spec 29 has closed MCUK October in the shared e2e database, so every check here
 * reads, except one refused October journal per viewport (it is rejected, and nothing reaches the ledger: asserted). C5 the period shows Closed, C6 the browser
 * refuses an October-dated journal, C7 Day 8's statements still equal scenario H line by line (the shared database now holds H's whole posted set, so
 * the trial balance equals H's closing trial balance with no derivation), and the issued October pack warns that the ledger has changed since it was issued
 * (Phase B adjustment 9). Every figure, control id and date is read from the YAML at run time.
 */
const h = barH()
const yaml = closeH()
const entity = h.entity
const range = { from: h.inputs.period.start, to: h.inputs.period.end }
const route = (page: string) => `/reports/${page}?entity=${entity}&date_from=${range.from}&date_to=${range.to}`
const balanceSheetRoute = `/reports/balance-sheet?entity=${entity}&as_at=${range.to}`
const postedAfter = yaml.inputs.close_sequence.before_attempt_1.posted.length + yaml.inputs.close_sequence.between_attempt_1_and_2.length

/** Before and after every test file at every viewport: October is closed and holds exactly H's 25 posted journals, each equal to the YAML. */
async function expectClosedState(testInfo: TestInfo, when: string): Promise<{ journals: number }> {
  test.setTimeout(300_000)
  const api = await apiAs(baseUrlOf(testInfo), D9_USERS.closer)
  try {
    const { companyId, period } = await hPeriod(api, entity)
    expect(period.status, `${when}: October is Closed`).toBe(closedWord().toLowerCase())
    for (const id of [...yaml.inputs.close_sequence.before_attempt_1.posted, 'E-J1', 'H-J5']) expect(await postedJournalsEqual(api, companyId, journalSpec(id)), `${when}: ${id} is posted exactly once, equal to the YAML`).toHaveLength(1)
    expect((await octoberPosted(api, companyId)).length, `${when}: October holds exactly the ${postedAfter} posted journals of H`).toBe(postedAfter)
    return { journals: (await journalCounts(api, companyId)).all }
  } finally {
    await api.dispose()
  }
}

let before: { journals: number } | undefined
// eslint-disable-next-line no-empty-pattern -- Playwright requires the object pattern as the first parameter of a hook
test.beforeAll(async ({}, testInfo) => {
  before = await expectClosedState(testInfo, `before ${path.basename(testInfo.file)} (${testInfo.project.name})`)
})
// eslint-disable-next-line no-empty-pattern
test.afterAll(async ({}, testInfo) => {
  const after = await expectClosedState(testInfo, `after ${path.basename(testInfo.file)} (${testInfo.project.name})`)
  // The one refused journal attempt of the file leaves at most one rejected (never posted) record.
  expect(after.journals - (before?.journals ?? 0), 'the file saved at most the one rejected journal record').toBeLessThanOrEqual(1)
})

test('C5: the browser shows October Closed, who closed it and when, both attempts in the history, and no way to close it again', async ({ page }, testInfo) => {
  await visit(page, D9_USERS.closer, auditRoute('close', entity))
  const api = await apiAs(baseUrlOf(testInfo), D9_USERS.closer)
  try {
    const { companyId, period } = await hPeriod(api, entity)
    const stored = await closePageOf(api, companyId, period.id)
    expect(stored.period.status).toBe(closedWord().toLowerCase())
    expect(stored.period.closed_at, 'closed_at is set').toBeTruthy()
    expect(stored.attempts.map((attempt) => attempt.result)).toEqual([yaml.expected.close_attempts.attempt_1.result, yaml.expected.close_attempts.attempt_2.result])
    await page.goto(auditRoute('close', entity, `period=${period.id}`))
    await expect(page.getByRole('heading', { level: 2, name: `Status of ${period.name}` })).toBeVisible()
    await settled(page)
    await expect(page.getByTestId('close-period-status')).toHaveText(new RegExp(`^${closedWord()}$`, 'i'))
    await expect(page.getByTestId('close-closed-banner')).toContainText(stored.closed_by?.full_name ?? 'closed by')
    await expect(page.getByTestId('close-signoffs')).toContainText(`Closed by ${stored.closed_by?.full_name}`)
    await expect(page.getByTestId('close-attempt-1-result')).toHaveText('Blocked')
    await expect(page.getByTestId('close-attempt-1-failing')).toHaveText(yaml.expected.close_attempts.attempt_1.failing_controls.join(', '))
    await expect(page.getByTestId('close-attempt-2-result')).toHaveText('Passed')
    await expect(page.getByTestId('close-attempt-2-failing')).toHaveText('None')
    await expect(page.getByRole('button', { name: 'Attempt close', exact: true })).toHaveCount(0)
    for (const control of yaml.inputs.close_controls) await expect(page.getByTestId(`close-control-${control.id}-status`)).toHaveText('Passed')
    expect(closeFigure('Close attempt 2').toLowerCase(), 'the YAML figures row names the closed status').toContain(closedWord().toLowerCase())
    await expectNoOverflow(page, 'close page after the close')
    await expectNoSeriousAxe(page, testInfo, 'd9-after-close-page')
    await evidenceShot(page, `d9-after-close-${testInfo.project.name}`)
  } finally {
    await api.dispose()
  }
})

test('C5: the internal month-end close obligation of October reads Completed from the closed period', async ({ page }, testInfo) => {
  await visit(page, D9_USERS.closer, auditRoute('compliance', entity))
  const status = page.getByTestId(`compliance-MONTH_END_CLOSE-${range.from.slice(0, 7)}-status`)
  await expect(status).toContainText('Completed')
  await expect(status).toContainText(`Read live from the period: ${closedWord().toLowerCase()}`)
  await expectNoOverflow(page, 'compliance after close')
  await expectNoSeriousAxe(page, testInfo, 'd9-after-close-compliance')
})

test('C6: a journal dated in the closed October is refused in the browser: the period shows Closed, the submit is rejected with the period-closed reason, and nothing reaches the ledger', async ({ page }, testInfo) => {
  const spec = journalSpec('H-J2') // lines without dimensions, only used as an October-dated input that must be refused
  const api = await apiAs(baseUrlOf(testInfo), D9_USERS.closer)
  try {
    const companyId = await companyIdOf(api, entity)
    const postedBefore = (await journalCounts(api, companyId)).posted
    const tbBefore = await api.get<{ total_debit_minor: number; total_credit_minor: number }>(`/trial-balance?company_id=${companyId}&as_at=${range.to}`)
    await visit(page, D9_USERS.preparer, `/gl/journals/new?entity=${entity}`)
    await expect(page.getByRole('form', { name: 'New journal' })).toBeVisible()
    await page.getByLabel('GL date').fill(spec.gl_date)
    await page.getByLabel('Journal type').selectOption(H_JOURNAL_TYPE['H-J2'] ?? 'standard')
    await page.getByLabel('Description', { exact: true }).fill(`${spec.description} (must be refused: the period is closed)`)
    for (const [index, line] of spec.lines.entries()) {
      const n = index + 1
      await page.getByLabel(`Line ${n} account`).selectOption(line.account)
      await page.getByLabel(`Line ${n} ${line.side === 'Dr' ? 'debit' : 'credit'}`).fill(inputAmount(line.txn_amount_minor))
    }
    const note = page.getByTestId('period-note')
    await expect(note).toContainText('Closed')
    await expect(note).toContainText('Journals can only be approved in an open period.')
    await evidenceShot(page, `d9-c6-form-${testInfo.project.name}`)
    await page.getByRole('button', { name: 'Submit for approval', exact: true }).click()
    const refusal = page.getByRole('alert').filter({ hasText: /was rejected|could not/i }).first()
    await expect(refusal).toBeVisible()
    await expect(refusal).toContainText(/closed/i)
    await expect(page.getByText(/is closed/).first()).toBeVisible()
    await evidenceShot(page, `d9-c6-refused-${testInfo.project.name}`)
    await expectNoSeriousAxe(page, testInfo, 'd9-c6-refused')
    // Nothing reached the ledger: no new posted journal, and the trial balance at the period end is unchanged.
    expect((await journalCounts(api, companyId)).posted, 'no journal was posted').toBe(postedBefore)
    expect(await api.get(`/trial-balance?company_id=${companyId}&as_at=${range.to}`), 'the trial balance is unchanged').toMatchObject({ total_debit_minor: tbBefore.total_debit_minor, total_credit_minor: tbBefore.total_credit_minor })
    const heads = await api.get<{ status: string; gl_date: string; description: string }[]>(`/journals?company_id=${companyId}`)
    const mine = heads.filter((head) => head.description.includes('must be refused: the period is closed') && head.gl_date === spec.gl_date)
    for (const head of mine) expect(head.status, 'a refused journal is only ever a rejected record, never posted').toBe('rejected')
  } finally {
    await api.dispose()
  }
})

test('C7: the trial balance on screen equals H\'s closing trial balance (29 rows, totals, zero accounts) with and without show zero balances, and Day 2\'s trial balance', async ({ page }, testInfo) => {
  await signInAs(page, D8_USERS.fd)
  const { fmt, functional } = await moneyFormatter(page, entity)
  const yamlTb = h.expected.closing_trial_balance
  const expected = hClosingTb()
  expect(yamlTb.rows).toHaveLength(29)
  await page.goto(route('trial-balance'))
  await expect(page.getByRole('heading', { level: 1, name: 'Trial balance' })).toBeVisible()
  await settled(page)
  await expectTrialBalanceOnScreen(page, expected, fmt, functional, { showZero: false, label: 'C7 trial balance' })
  await expect(page.getByTestId('integrity-banner')).toContainText('Integrity checks passed')
  await expectNoOverflow(page, 'C7 trial balance')
  await expectNoSeriousAxe(page, testInfo, 'd9-c7-trial-balance')
  await evidenceShot(page, `d9-c7-tb-${testInfo.project.name}`)
  await page.getByTestId('show-zero').click()
  await expect(page.getByTestId('show-zero')).toBeChecked()
  await settled(page)
  await expectTrialBalanceOnScreen(page, expected, fmt, functional, { showZero: true, label: 'C7 trial balance with zero balances' })
  for (const account of yamlTb.zero_balance_accounts) await expect(page.getByTestId(`fs-tb-row-${account}`), `zero account ${account} is listed with show zero`).toHaveCount(1)
  const api = await apiAs(baseUrlOf(testInfo), D8_USERS.controller)
  try {
    expect(await expectDay2TrialBalanceEquals(api, await companyIdOf(api, entity), range.from, range.to), "Day 2's trial balance has the 29 YAML rows").toBe(yamlTb.rows.length)
  } finally {
    await api.dispose()
  }
})

for (const [kind, page_, lines, label] of [
  ['pl', 'profit-and-loss', 15, 'profit and loss'],
  ['bs', 'balance-sheet', 20, 'balance sheet'],
  ['cf', 'cash-flow', 20, 'cash flow'],
] as const) {
  test(`C7: the ${label} on screen has the ${lines} YAML lines in order, every other line 0, and the profit for the period is the YAML figure`, async ({ page }, testInfo) => {
    await signInAs(page, D8_USERS.fd)
    const { fmt, functional } = await moneyFormatter(page, entity)
    await page.goto(kind === 'bs' ? balanceSheetRoute : route(page_))
    await expect(page.getByRole('heading', { level: 1, name: label.replace(/^./, (c) => c.toUpperCase()) })).toBeVisible()
    await expect(page.locator(`[data-testid^="fs-${kind}-row-"]`).first()).toBeVisible()
    await settled(page)
    expect(await expectStatementOnScreen(page, kind, fmt, functional, `C7 ${label}`)).toBe(lines)
    await expect(page.getByTestId('integrity-banner')).toContainText('Integrity checks passed')
    if (kind === 'bs') {
      await expect(page.getByTestId('fs-bs-retention-due-after-one-year')).toHaveText(fmt(retentionNoteMinor(), functional))
      const plan = Object.fromEntries(statementPlan('bs').map((line) => [line.code, line.minor]))
      expect((plan.total_assets ?? NaN) + (plan.current_liabilities ?? NaN), 'total assets + current liabilities = net assets').toBe(plan.net_assets)
    }
    await expectNoOverflow(page, `C7 ${label}`)
    await expectNoSeriousAxe(page, testInfo, `d9-c7-${page_}`)
    await evidenceShot(page, `d9-c7-${kind}-${testInfo.project.name}`)
  })
}

test('C7: the nine numeric figures of H are read from the statement screens, and the profit for the period is the YAML figure on every statement', async ({ page }, testInfo) => {
  await signInAs(page, D8_USERS.fd)
  const { fmt, functional } = await moneyFormatter(page, entity)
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
    await expectNoOverflow(page, `C7 figures ${place}`)
  }
  const profit = plan.find((entry) => entry.figure === 'Profit for the period')
  expect(profit?.minor, 'the YAML profit for the period').toBe(statementPlan('pl').find((line) => line.code === 'profit_for_period')?.minor)
  const api = await apiAs(baseUrlOf(testInfo), D8_USERS.controller)
  try {
    const id = await companyIdOf(api, entity)
    for (const kind of ['pl', 'bs'] as const) {
      const statement = await api.get<{ lines: { code: string; amount_minor: number }[] }>(statementRoute(kind, id, range.from, range.to))
      expect(statement.lines.find((line) => line.code === 'profit_for_period')?.amount_minor, `${kind}: profit for the period through the API`).toBe(profit?.minor)
    }
  } finally {
    await api.dispose()
  }
  await expectNoSeriousAxe(page, testInfo, 'd9-c7-figures')
})

// eslint-disable-next-line no-empty-pattern -- Playwright requires the object pattern as the first parameter
test('C7 through the API (desktop-1920): every statement line, account, subtotal and ledger entry still agrees after the close', async ({}, testInfo) => {
  test.skip(testInfo.project.name !== 'd9-after-1920', 'The ledger agreement walk runs once, at the widest viewport')
  test.setTimeout(600_000)
  const api = await apiAs(baseUrlOf(testInfo), D8_USERS.controller)
  try {
    const id = await companyIdOf(api, entity)
    const result = await expectLedgerAgreement(api, id, range.from, range.to)
    expect(result.lines).toBeGreaterThan(30)
    expect(result.accounts).toBeGreaterThan(20)
  } finally {
    await api.dispose()
  }
})

test('the issued October management pack warns that the ledger has changed since it was issued, with the entries added by D1, E-J1 and H-J5', async ({ page }, testInfo) => {
  const api = await apiAs(baseUrlOf(testInfo), D8_USERS.controller)
  try {
    const id = await companyIdOf(api, entity)
    const packs = await api.get<{ items: { id: number; period: string; status: string }[] }>(`/management-accounts?company_id=${id}`)
    const october = packs.items.find((pack) => pack.period === range.from.slice(0, 7) && pack.status === 'issued')
    expect(october, 'the October pack was issued by spec 25').toBeTruthy()
    const added = [...D1_IDS, 'E-J1', 'H-J5'].reduce((sum, journalId) => sum + journalSpec(journalId).lines.length, 0)
    await visit(page, D8_USERS.controller, `/reports/management-accounts/${october?.id}?entity=${entity}`)
    await expect(page.getByTestId('ledger-change-warning')).toContainText(`the ledger has changed since this pack was issued (${added} entries)`)
    await expectNoOverflow(page, 'issued pack')
    await expectNoSeriousAxe(page, testInfo, 'd9-after-close-pack')
    await evidenceShot(page, `d9-pack-warning-${testInfo.project.name}`)
  } finally {
    await api.dispose()
  }
})
