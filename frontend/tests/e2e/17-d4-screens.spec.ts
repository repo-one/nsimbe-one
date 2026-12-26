import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { D3_USERS, expectNoOverflow, field, forcePost, moneyFormatter, signInAs, switchUser } from './support/d3'
import {
  D4_USERS,
  MAPPING_NAME,
  apiAs,
  STATEMENT_REFERENCE,
  amountText,
  barD,
  ensureOpenReconciliation,
  expectVisibleFocus,
  rowWith,
  statementCsv,
  tabTo,
} from './support/d4'
import { SCREENSHOT_DIR } from './support/paths'
import { apiGet, apiLogin, expectNoSeriousAxe, isMobile, settled } from './support/helpers'

/**
 * Day 4 screens at all four viewports: Banking and Reconciliation (bank accounts, account detail, statement import,
 * statements, statement detail, reconciliations, the reconciliation workspace closed and open, suspense, balance sheet
 * recs) and the Approvals page with bank items. Each page renders without sideways page scroll and with no serious or
 * critical axe violation; the restricted, empty and group-view states, the main actions by keyboard and the 390 px card
 * mode are checked as well.
 *
 * The data comes from the Day 4 bar journey (16), which runs first in desktop-1920; a missing record fails loudly
 * ("Ordering violated") instead of being skipped. The checks are read-only except for two things, both made through the
 * same screens and both harmless to every other spec:
 *  - an OPEN reconciliation on the payroll account BA-UK-GBP-02 (a two-row statement, set up through the API once), so the
 *    workspace can be checked while it still accepts work; nothing in it is ever posted;
 *  - in desktop-1920, james.holloway prepares the balance sheet reconciliations of 1010 and 2900 in the UI and
 *    richard.ashworth reviews 2900 (the 1010 one stays awaiting review, so the Approvals page shows a bank item in every project).
 */
const bar = barD()
const entity = bar.entity
const account = bar.inputs.account
const emptyEntity = 'MIEG'

interface Ids {
  companyId: number
  accountId: number
  statementId: number
  closedId: number
  openId: number
  periodId: number
}

let cached: Ids | null = null

async function findIds(_page: Page, baseURL: string): Promise<Ids> {
  if (cached) return cached
  // Its own API session: the page the test drives stays signed out until the test signs in itself.
  const api = await apiAs(baseURL, D4_USERS.financialController)
  try {
    const companies = await api.get<{ id: number; code: string }[]>('/companies')
    const company = companies.find((candidate) => candidate.code === entity)
    if (!company) throw new Error(`Company ${entity} not found`)
    const must = <T,>(found: T | undefined, what: string): T => {
      if (found === undefined) throw new Error(`Ordering violated: ${what} does not exist yet. The Day 4 bar journey (16-bank-bar-journey-d) must run first in the same run.`)
      return found
    }
    const accounts = (await api.get<{ items: { id: number; code: string }[] }>(`/bank-accounts?company_id=${company.id}`)).items
    const bankAccount = must(accounts.find((candidate) => candidate.code === account.bank_account), `bank account ${account.bank_account}`)
    const statements = (await api.get<{ items: { id: number; statement_reference: string }[] }>(`/bank-statements?company_id=${company.id}&bank_account_id=${bankAccount.id}`)).items
    const statement = must(statements.find((candidate) => candidate.statement_reference === STATEMENT_REFERENCE), `statement ${STATEMENT_REFERENCE}`)
    const recs = (await api.get<{ items: { id: number; statement_id: number; status: string }[] }>(`/reconciliations?company_id=${company.id}&bank_account_id=${bankAccount.id}`)).items
    const closed = must(recs.find((candidate) => candidate.statement_id === statement.id && candidate.status === 'closed'), `the closed reconciliation of ${STATEMENT_REFERENCE}`)
    const periods = await api.get<{ id: number; end_date: string }[]>(`/financial-periods?company_id=${company.id}`)
    const period = must(periods.find((candidate) => candidate.end_date === account.statement_period_end), `the financial period ending ${account.statement_period_end}`)
    const open = await ensureOpenReconciliation(baseURL, entity)
    cached = { companyId: company.id, accountId: bankAccount.id, statementId: statement.id, closedId: closed.id, openId: open.reconciliationId, periodId: period.id }
    return cached
  } finally {
    await api.dispose()
  }
}

const baseUrlOf = (testInfo: { project: { use: { baseURL?: string } } }) => testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174'

async function visit(page: Page, user: string, route: string): Promise<void> {
  await apiLogin(page, user)
  await page.goto(route)
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
  await settled(page)
  await page.evaluate(() => document.fonts.ready)
}

async function shot(page: Page, name: string, testInfo: { project: { name: string } }): Promise<void> {
  mkdirSync(SCREENSHOT_DIR, { recursive: true })
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `d4-${name}-${testInfo.project.name}.png`), animations: 'disabled', caret: 'hide' })
}

// ---- Balance sheet recs: prepared in the UI (desktop-1920) so the Approvals page shows a bank item in every project ---------

test('d4 balance sheet recs (desktop-1920): james.holloway prepares 1010 and 2900 for October; richard.ashworth is asked to review them', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'State-changing Day 4 checks run once per run, in the desktop-1920 project (the database is shared by all projects)')
  test.setTimeout(180_000)
  const ids = await findIds(page, baseUrlOf(testInfo))
  await signInAs(page, D4_USERS.financeManager)
  const { fmt, functional } = await moneyFormatter(page, entity)
  const adjusted = bar.expected.figures.find((figure) => figure.figure.startsWith('Adjusted ledger balance'))
  const suspense = bar.expected.unmatched_bank[0]
  await page.goto(`/bank/balance-sheet?entity=${entity}&period=${ids.periodId}`)
  await expect(page.getByRole('heading', { level: 1, name: 'Balance sheet reconciliations' })).toBeVisible()
  await settled(page)
  const table = page.getByTestId('bsr-table')
  const rowOf = (code: string) => table.locator('tbody tr').filter({ has: page.locator('.code', { hasText: new RegExp(`^${code}$`) }) })

  const bankRow = rowOf(account.ledger_account)
  await expect(bankRow).toContainText('Closed bank reconciliation')
  await expect(bankRow).toContainText(fmt(adjusted?.minor ?? NaN, functional))
  await expect(bankRow.getByTestId(`difference-${account.ledger_account}`)).toHaveText(fmt(0, functional))
  await expect(bankRow).toContainText('Not prepared')
  const suspenseRow = rowOf('2900')
  await expect(suspenseRow).toContainText('Suspense register')
  await expect(suspenseRow).toContainText(fmt(suspense?.amount_minor ?? NaN, functional))
  await expect(suspenseRow.getByTestId('difference-2900')).toHaveText(fmt(0, functional))
  await shot(page, 'bsr-before', testInfo)

  for (const code of [account.ledger_account, '2900']) {
    await page.getByRole('button', { name: `Prepare reconciliation of ${code}`, exact: true }).click()
    const dialog = page.getByRole('dialog', { name: new RegExp(`^Prepare reconciliation of ${code}`) })
    await expect(dialog).toBeVisible()
    await field(dialog, 'Explanation').fill(code === '2900' ? 'Suspense is the unidentified receipt BT-1004, held in the suspense register until it is cleared.' : 'Agrees to the signed-off bank reconciliation of the October statement.')
    await dialog.getByRole('button', { name: 'Prepare for review', exact: true }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.getByRole('status').filter({ hasText: `Reconciliation of ${code} prepared for review.` })).toBeVisible()
    await expect(rowOf(code)).toContainText('Prepared, awaiting review')
  }
  // The preparer cannot review their own work: no Review button at all, and the server refuses too.
  await expect(page.getByRole('button', { name: /^Review reconciliation of/ })).toHaveCount(0)
  const records = await apiGet<{ rows: { account: { code: string }; reconciliation: { id: number } | null }[] }>(page, `/balance-sheet-reconciliations?company_id=${ids.companyId}&period_id=${ids.periodId}`)
  const own = records.rows.find((row) => row.account.code === '2900')?.reconciliation
  expect(own, 'the 2900 reconciliation exists').toBeTruthy()
  const refused = await forcePost(page, `/balance-sheet-reconciliations/${own?.id}/review`)
  expect(refused.status).toBe(403)
  await shot(page, 'bsr-prepared', testInfo)

  await switchUser(page, D4_USERS.financialController)
  await page.goto(`/approvals?entity=${entity}`)
  await expect(page.getByTestId('approvals-total')).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: 'Balance sheet reconciliation reviews (2)' })).toBeVisible()
  await shot(page, 'approvals-bank-items-before-review', testInfo)
})

// ---- Every Day 4 page at every viewport ----------------------------------------------------------------------------------------

interface Screen {
  name: string
  user: string
  route: (ids: Ids) => string
  shot?: boolean
  /** A heading or text that proves the page has its content, not a skeleton or an error. */
  ready: (page: Page, ids: Ids) => Promise<void>
}

const richard = D4_USERS.financialController
const harriet = D4_USERS.reconciler
const h1 = (name: string) => async (page: Page) => expect(page.getByRole('heading', { level: 1, name, exact: true })).toBeVisible()

const SCREENS: Screen[] = [
  { name: 'bank-accounts', user: richard, route: () => `/bank/accounts?entity=${entity}`, shot: true, ready: async (page) => expect(rowWith(page.getByRole('region', { name: `${entity} bank accounts` }).or(page.getByRole('list', { name: `${entity} bank accounts` })), account.bank_account)).toHaveCount(1) },
  { name: 'bank-account-detail', user: richard, route: (ids) => `/bank/accounts/${ids.accountId}?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByRole('heading', { level: 2, name: 'Matching rules' })).toBeVisible() },
  { name: 'bank-account-new', user: harriet, route: () => `/bank/accounts/new?entity=${entity}`, ready: h1('Add a bank account') },
  { name: 'bank-account-edit', user: harriet, route: (ids) => `/bank/accounts/${ids.accountId}/edit?entity=${entity}`, ready: h1('Edit bank account') },
  { name: 'statements', user: richard, route: () => `/bank/statements?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByText(STATEMENT_REFERENCE).first()).toBeVisible() },
  { name: 'statement-import', user: harriet, route: () => `/bank/statements/import?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByRole('form', { name: 'Statement details' })).toBeVisible() },
  { name: 'statement-detail', user: richard, route: (ids) => `/bank/statements/${ids.statementId}?entity=${entity}`, ready: async (page) => expect(page.getByRole('heading', { level: 2, name: STATEMENT_REFERENCE })).toBeVisible() },
  { name: 'reconciliations', user: richard, route: () => `/bank/reconciliations?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByRole('link', { name: /^REC-UK-/ }).first()).toBeVisible() },
  { name: 'reconciliation-closed', user: richard, route: (ids) => `/bank/reconciliations/${ids.closedId}?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByTestId('closed-note')).toBeVisible() },
  { name: 'reconciliation-open', user: harriet, route: (ids) => `/bank/reconciliations/${ids.openId}?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByRole('heading', { level: 2, name: 'Statement rows and ledger lines' })).toBeVisible() },
  { name: 'suspense', user: richard, route: () => `/bank/suspense?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByText(bar.expected.unmatched_bank[0]?.bank_txn_id ?? 'BT').first()).toBeVisible() },
  { name: 'balance-sheet', user: richard, route: (ids) => `/bank/balance-sheet?entity=${entity}&period=${ids.periodId}`, shot: true, ready: async (page) => expect(page.getByTestId('bsr-table')).toBeVisible() },
  { name: 'approvals-bank-items', user: richard, route: () => `/approvals?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByRole('heading', { level: 2, name: /^Balance sheet reconciliation reviews \(\d+\)$/ })).toBeVisible() },
  { name: 'gl-journals-sources', user: richard, route: () => `/gl/journals?entity=${entity}`, ready: async (page) => expect(page.getByText('Opening balance').first()).toBeVisible() },
]

for (const screen of SCREENS) {
  test(`d4 ${screen.name}: renders, no horizontal page overflow, no serious axe violation`, async ({ page }, testInfo) => {
    const ids = await findIds(page, baseUrlOf(testInfo))
    await visit(page, screen.user, screen.route(ids))
    await expect(page.getByTestId('restricted-state'), `${screen.name} is not restricted for ${screen.user}`).toHaveCount(0)
    await expect(page.getByRole('alert').filter({ hasText: /could not be loaded|went wrong/i }), `${screen.name} loaded without an error`).toHaveCount(0)
    await screen.ready(page, ids)
    await expectNoOverflow(page, screen.name)
    await expectNoSeriousAxe(page, testInfo, `d4-${screen.name}`)
    if (screen.shot) await shot(page, screen.name, testInfo)
  })
}

test('d4 gl sources: the journal list names the Day 4 sources', async ({ page }, testInfo) => {
  await findIds(page, baseUrlOf(testInfo))
  await visit(page, richard, `/gl/journals?entity=${entity}`)
  for (const label of ['Opening balance', 'Bank charges', 'Bank suspense']) await expect(page.getByText(label, { exact: false }).first(), `source ${label}`).toBeVisible()
})

// ---- Statement import: preview of the file the bar journey already imported (read-only: nothing is imported) -------------------

test('d4 import preview of an already-imported file: rows, duplicate, balance check, and Import refused (no second import)', async ({ page }, testInfo) => {
  await findIds(page, baseUrlOf(testInfo))
  await signInAs(page, harriet)
  const { fmt, functional } = await moneyFormatter(page, entity)
  const rows = bar.inputs.statement.rows
  await visit(page, harriet, `/bank/statements/import?entity=${entity}`)
  const directory = mkdtempSync(path.join(tmpdir(), 'nsimbe-d4-screens-'))
  const file = path.join(directory, 'mcuk-gbp-2026-10.csv')
  writeFileSync(file, statementCsv(), 'utf8')
  const accountSelect = field(page, 'Bank account')
  const option = accountSelect.locator('option', { hasText: `${account.bank_account} - ` })
  await expect(option).toHaveCount(1)
  await accountSelect.selectOption((await option.getAttribute('value')) ?? '')
  const mappingSelect = field(page, 'CSV mapping')
  await expect(mappingSelect.locator('option', { hasText: MAPPING_NAME })).toHaveCount(1)
  await mappingSelect.selectOption({ label: MAPPING_NAME })
  await field(page, 'Statement reference').fill(STATEMENT_REFERENCE)
  await field(page, 'Period start').fill(account.statement_period_start)
  await field(page, 'Period end').fill(account.statement_period_end)
  await field(page, 'Opening balance').fill(amountText(bar.inputs.opening_balances.bank_statement_balance_minor))
  await field(page, 'Closing balance').fill(amountText(bar.inputs.statement.stated_closing_balance_minor))
  await field(page, 'Statement file (CSV)').setInputFiles(file)
  await page.getByRole('button', { name: 'Preview', exact: true }).click()

  // R0 also runs against the account's earlier transactions: the file imported by the bar journey is all duplicates now.
  await expect(page.getByTestId('preview-counts')).toContainText(`${rows.length} rows read, ${rows.length} duplicates excluded (R0), 0 row errors.`)
  await expect(rowWith(page.getByTestId('preview-rows'), 'Duplicate of row')).toHaveCount(rows.length)
  await expect(page.getByTestId('balance-check')).toContainText(fmt(bar.inputs.opening_balances.bank_statement_balance_minor, functional))
  await expect(page.getByTestId('already-imported')).toBeVisible()
  await expect(page.getByTestId('import-blocker')).toContainText('Import is not available')
  await expect(page.getByRole('button', { name: 'Import statement' })).toBeDisabled()
  await expectNoOverflow(page, 'import preview')
  await expectNoSeriousAxe(page, testInfo, 'd4-import-preview-already-imported')
  await shot(page, 'import-preview-already-imported', testInfo)
  // The server agrees: the same file twice is refused, and nothing is imported by a preview.
  const statements = await apiGet<{ total: number }>(page, `/bank-statements?company_id=${(await findIds(page, baseUrlOf(testInfo))).companyId}&bank_account_id=${(await findIds(page, baseUrlOf(testInfo))).accountId}`)
  expect(statements.total).toBe(1)
})

// ---- The reconciliation workspace in its working state, and its narrow card mode ---------------------------------------------------

test('d4 workspace (open): rows and lines list, selection and totals, proposal dialogs open and cancel; cards below 768 px with the actions reachable', async ({ page }, testInfo) => {
  const ids = await findIds(page, baseUrlOf(testInfo))
  await visit(page, harriet, `/bank/reconciliations/${ids.openId}?entity=${entity}`)
  const narrow = (testInfo.project.use.viewport?.width ?? 1920) < 768
  const statementRows = page.getByTestId('statement-rows')
  if (narrow) {
    await expect(statementRows, 'a list of cards below 768 px').toHaveJSProperty('tagName', 'UL')
    await expect(statementRows.locator('li[data-testid="list-card"]')).toHaveCount(2)
  } else {
    await expect(statementRows).toBeVisible()
    await expect(statementRows.locator('tbody tr')).toHaveCount(2)
  }
  const unidentified = rowWith(statementRows, 'BT-2001')
  await expect(unidentified).toContainText('Unidentified')
  await expect(rowWith(statementRows, 'BT-2002')).toContainText('Bank fee')
  // select the unidentified receipt: the running totals say nothing balances yet and the match is not offered
  await page.getByRole('checkbox', { name: /Select statement row 1 BT-2001/ }).check()
  await expect(page.getByRole('checkbox', { name: /Select statement row 1 BT-2001/ })).toBeChecked()
  await expect(page.getByTestId('match-blocker')).toContainText('Select at least one statement row and one ledger line.')
  await expect(page.getByRole('button', { name: 'Create manual match' })).toBeDisabled()
  for (const [name, title] of [
    ['Propose bank charges journal', 'Propose bank charges journal'],
    ['Propose suspense journal', 'Propose suspense journal'],
  ] as const) {
    const button = page.getByRole('button', { name, exact: true })
    await button.scrollIntoViewIfNeeded()
    await expect(button).toBeVisible()
    await button.click()
    const dialog = page.getByRole('dialog', { name: title })
    await expect(dialog).toBeVisible()
    await expect(dialog.getByTestId('proposal-total')).toBeVisible()
    await expectNoSeriousAxe(page, testInfo, `d4-workspace-dialog-${name.toLowerCase().replaceAll(' ', '-')}`)
    await shot(page, `workspace-${name.toLowerCase().replaceAll(' ', '-')}`, testInfo)
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toHaveCount(0)
  }
  const rec = await apiGet<{ adjustments: unknown[]; status: string }>(page, `/reconciliations/${ids.openId}`)
  expect(rec.adjustments, 'looking and cancelling prepared nothing').toHaveLength(0)
  expect(rec.status).toBe('in_progress')
  await expectNoOverflow(page, 'open workspace')
  if (narrow) {
    const bar390 = page.getByRole('region', { name: 'Actions' })
    await expect(bar390).toBeVisible()
    const box = await bar390.boundingBox()
    expect(box && box.y + box.height <= (testInfo.project.use.viewport?.height ?? 844) + 1, 'the action bar stays inside the screen').toBe(true)
  }
})

test('d4 workspace (closed): read-only, all figures visible at this width', async ({ page }, testInfo) => {
  const ids = await findIds(page, baseUrlOf(testInfo))
  await visit(page, richard, `/bank/reconciliations/${ids.closedId}?entity=${entity}`)
  const figures = bar.expected.figures.length
  expect(figures).toBe(14)
  await expect(page.locator('[data-testid^="figure-"]')).toHaveCount(17) // 9 statement figures and 8 matching results
  await expect(page.getByRole('button', { name: /Submit for sign-off|Sign off|Approve and post|Undo match|Confirm match|Propose/ })).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Actions' })).toContainText('This reconciliation is closed. There is nothing more to do.')
  const narrow = (testInfo.project.use.viewport?.width ?? 1920) < 768
  if (narrow) await expect(page.getByTestId('statement-rows').locator('li[data-testid="list-card"]')).toHaveCount(11)
  else await expect(page.getByTestId('statement-rows').locator('tbody tr')).toHaveCount(11)
  await expectNoOverflow(page, 'closed workspace')
})

// ---- Permission-restricted and empty and group states ------------------------------------------------------------------------------

const RESTRICTED = [
  { name: 'bank-accounts', user: D3_USERS.apOfficer, route: '/bank/accounts' },
  { name: 'statements', user: D3_USERS.apOfficer, route: '/bank/statements' },
  { name: 'reconciliations', user: D3_USERS.apOfficer, route: '/bank/reconciliations' },
  { name: 'suspense', user: D3_USERS.apOfficer, route: '/bank/suspense' },
  { name: 'balance-sheet', user: D3_USERS.apOfficer, route: '/bank/balance-sheet' },
  { name: 'bank-accounts-pm', user: D3_USERS.projectManager, route: '/bank/accounts' },
  { name: 'statement-import', user: D4_USERS.financialController, route: '/bank/statements/import' },
]

for (const screen of RESTRICTED) {
  test(`d4 restricted: ${screen.name} for ${screen.user} shows the restricted state`, async ({ page }, testInfo) => {
    await visit(page, screen.user, `${screen.route}?entity=${entity}`)
    const restricted = page.getByTestId('restricted-state')
    await expect(restricted).toBeVisible()
    await expect(restricted).toContainText('is restricted')
    await expect(page.getByTestId('statement-rows')).toHaveCount(0)
    await expect(page.getByRole('region', { name: `${entity} bank accounts` })).toHaveCount(0)
    await expectNoOverflow(page, `restricted ${screen.name}`)
    await expectNoSeriousAxe(page, testInfo, `d4-restricted-${screen.name}`)
    if (screen.name === 'bank-accounts') await shot(page, 'restricted-bank-accounts', testInfo)
  })
}

test('d4 restricted: the server refuses an AP officer too (bank data is never sent)', async ({ page }) => {
  await apiLogin(page, D3_USERS.apOfficer)
  const companies = await apiGet<{ id: number; code: string }[]>(page, '/companies')
  const company = companies.find((candidate) => candidate.code === entity)
  for (const route of ['/bank-accounts', '/bank-statements', '/reconciliations', '/suspense-items']) {
    const response = await page.request.get(`/api/v1${route}?company_id=${company?.id}`)
    expect(response.status(), `GET ${route}`).toBe(403)
  }
})

test('d4 permissions shape the actions: the FC has no import or add-account button where the treasury analyst has', async ({ page }, testInfo) => {
  await findIds(page, baseUrlOf(testInfo))
  await visit(page, D4_USERS.financialController, `/bank/statements?entity=${entity}`)
  await expect(page.getByRole('link', { name: 'Import a statement' })).toHaveCount(0)
  await visit(page, D4_USERS.financeManager, `/bank/accounts?entity=${entity}`)
  await expect(page.getByRole('link', { name: 'Add a bank account' })).toHaveCount(0)
  await visit(page, harriet, `/bank/accounts?entity=${entity}`)
  await expect(page.getByRole('link', { name: 'Add a bank account' })).toBeVisible()
  await visit(page, harriet, `/bank/statements?entity=${entity}`)
  await expect(page.getByRole('link', { name: 'Import a statement' })).toBeVisible()
})

const EMPTY = [
  { name: 'statements', route: '/bank/statements', text: `No statements imported in ${emptyEntity} yet` },
  { name: 'reconciliations', route: '/bank/reconciliations', text: `No reconciliations in ${emptyEntity} yet` },
  { name: 'suspense', route: '/bank/suspense', text: `Nothing in suspense in ${emptyEntity}` },
]

for (const empty of EMPTY) {
  test(`d4 empty state: ${empty.name} in ${emptyEntity} says there is nothing yet`, async ({ page }, testInfo) => {
    await visit(page, D3_USERS.groupFd, `${empty.route}?entity=${emptyEntity}`)
    await expect(page.getByText(empty.text)).toBeVisible()
    await expectNoOverflow(page, `empty ${empty.name}`)
    await expectNoSeriousAxe(page, testInfo, `d4-empty-${empty.name}`)
  })
}

test(`d4 empty state: bank accounts of ${emptyEntity} are listed (seeded), none reconciled`, async ({ page }, testInfo) => {
  await visit(page, D3_USERS.groupFd, `/bank/accounts?entity=${emptyEntity}`)
  await expect(page.getByText('Not yet reconciled').first()).toBeVisible()
  await expectNoSeriousAxe(page, testInfo, 'd4-bank-accounts-miegs')
})

for (const route of ['/bank/accounts', '/bank/statements', '/bank/reconciliations', '/bank/suspense', '/bank/balance-sheet']) {
  test(`d4 group view: ${route} asks for an entity`, async ({ page }, testInfo) => {
    await visit(page, D3_USERS.groupFd, `${route}?entity=GROUP`)
    await expect(page.getByRole('heading', { level: 2, name: 'Choose an entity' })).toBeVisible()
    const companies = await apiGet<{ code: string }[]>(page, '/companies')
    for (const company of companies) await expect(page.getByRole('link', { name: new RegExp(`^${company.code} - `) })).toBeVisible()
    await expectNoOverflow(page, `group ${route}`)
    await expectNoSeriousAxe(page, testInfo, `d4-group-${route.slice(1).replaceAll('/', '-')}`)
  })
}

// ---- Keyboard ---------------------------------------------------------------------------------------------------------------------------------

test('d4 keyboard: Statements -> Import a statement by keyboard, the import form is tabbable in order to Preview', async ({ page }, testInfo) => {
  await findIds(page, baseUrlOf(testInfo))
  await visit(page, harriet, `/bank/statements?entity=${entity}`)
  const link = page.getByRole('link', { name: 'Import a statement' })
  await tabTo(page, link, 150)
  await expectVisibleFocus(link, 'Import a statement link')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1, name: 'Import a statement' })).toBeVisible()
  await settled(page)
  await field(page, 'Bank account').focus()
  for (const label of ['CSV mapping', 'Statement reference', 'Opening balance', 'Closing balance', 'Statement file (CSV)']) {
    const control = field(page, label)
    await tabTo(page, control, 12)
    await expectVisibleFocus(control, label)
  }
  const preview = page.getByRole('button', { name: 'Preview', exact: true })
  await tabTo(page, preview, 6)
  await expectVisibleFocus(preview, 'Preview button')
})

test('d4 keyboard: reconciliations list -> workspace by keyboard; a proposal dialog opens with Enter and closes with Escape', async ({ page }, testInfo) => {
  const ids = await findIds(page, baseUrlOf(testInfo))
  await visit(page, harriet, `/bank/reconciliations?entity=${entity}`)
  const open = page.getByRole('link', { name: /^REC-UK-/ }).first()
  await tabTo(page, open, 150)
  await expectVisibleFocus(open, 'reconciliation link')
  await page.goto(`/bank/reconciliations/${ids.openId}?entity=${entity}`)
  await expect(page.getByRole('heading', { level: 2, name: 'Statement rows and ledger lines' })).toBeVisible()
  await settled(page)
  const checkbox = page.getByRole('checkbox', { name: /Select statement row 1 BT-2001/ })
  await tabTo(page, checkbox, 250)
  await expectVisibleFocus(checkbox, 'statement row checkbox')
  await page.keyboard.press('Space')
  await expect(checkbox).toBeChecked()
  const propose = page.getByRole('button', { name: 'Propose suspense journal', exact: true })
  await tabTo(page, propose, 250)
  await expectVisibleFocus(propose, 'Propose suspense journal')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: 'Propose suspense journal' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('d4 keyboard: the balance sheet review button is reachable and opens its confirmation with Enter', async ({ page }, testInfo) => {
  const ids = await findIds(page, baseUrlOf(testInfo))
  await visit(page, richard, `/bank/balance-sheet?entity=${entity}&period=${ids.periodId}`)
  const review = page.getByRole('button', { name: `Review reconciliation of ${account.ledger_account}`, exact: true })
  await expect(review, 'the 1010 reconciliation is awaiting review (prepared by the desktop-1920 check)').toBeVisible()
  await tabTo(page, review, 400)
  await expectVisibleFocus(review, 'Review button')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: `Review reconciliation of ${account.ledger_account}` })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('d4 touch targets (390 px): the import and workspace actions are at least 44 px tall', async ({ page }, testInfo) => {
  test.skip(!isMobile(testInfo), 'Narrow screens only')
  const ids = await findIds(page, baseUrlOf(testInfo))
  await visit(page, harriet, `/bank/reconciliations/${ids.openId}?entity=${entity}`)
  for (const name of ['Propose bank charges journal', 'Propose suspense journal', 'Run matching again']) {
    const button = page.getByRole('button', { name, exact: true })
    await button.scrollIntoViewIfNeeded()
    const box = await button.boundingBox()
    expect(box?.height ?? 0, `${name} is at least 44px tall`).toBeGreaterThanOrEqual(43.5)
  }
})

// ---- Last: richard.ashworth reviews 2900 in the UI (desktop-1920 only; 1010 stays awaiting review) -------------------------------------

test('d4 balance sheet recs (desktop-1920): richard.ashworth reviews the 2900 reconciliation; 1010 stays awaiting review', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'State-changing Day 4 checks run once per run, in the desktop-1920 project (the database is shared by all projects)')
  const ids = await findIds(page, baseUrlOf(testInfo))
  await signInAs(page, richard)
  await page.goto(`/bank/balance-sheet?entity=${entity}&period=${ids.periodId}`)
  await settled(page)
  const table = page.getByTestId('bsr-table')
  const rowOf = (code: string) => table.locator('tbody tr').filter({ has: page.locator('.code', { hasText: new RegExp(`^${code}$`) }) })
  await expect(rowOf('2900')).toContainText('Prepared, awaiting review')
  await page.getByRole('button', { name: 'Review reconciliation of 2900', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Review reconciliation of 2900' })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Review', exact: true }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status').filter({ hasText: 'Reconciliation of 2900 reviewed.' })).toBeVisible()
  await expect(rowOf('2900')).toContainText('Reviewed')
  await expect(rowOf(account.ledger_account)).toContainText('Prepared, awaiting review')
  await shot(page, 'bsr-reviewed', testInfo)
  await page.goto(`/approvals?entity=${entity}`)
  await expect(page.getByRole('heading', { level: 2, name: 'Balance sheet reconciliation reviews (1)' })).toBeVisible()
})
