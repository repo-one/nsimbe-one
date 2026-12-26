import { expect, test, type Page } from '@playwright/test'
import {
  GL_USERS,
  evidenceShot,
  expectNoSeriousAxe,
  loadBar,
  money,
  settled,
  signOut,
  uiLogin,
  type BarJournal,
} from './support/helpers'

/**
 * Day 2 bar, end to end in the real app (AC9): the 100,000.00 GBP materials accrual is prepared, submitted,
 * approved by a different user and posted; the trial balance shows exactly the bar's two rows; the unbalanced
 * twin (credit 99,999.00) is rejected and never reaches the ledger.
 *
 * Every expected figure is read from the frozen bar (scenario-day2-materials-journal.yaml, converted to JSON by
 * global setup) and formatted as money here. Runs ONCE per run, in the desktop-1920 project: the database is
 * shared by all projects, the ledger starts empty for MCUK, and the journey changes it.
 */
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const shownDate = (iso: string) => {
  const [year, month, day] = iso.split('-')
  return `${day} ${MONTHS[Number(month) - 1]} ${year}`
}
/** Plain amount text for a money input: 10000000 -> "100,000.00". */
const typed = (minor: number) => money(minor).slice(1)

/** Signs in through the login form and waits until the session is established (the app has left /login). */
async function signIn(page: Page, username: string): Promise<void> {
  await uiLogin(page, username)
  await page.waitForURL((url) => !url.pathname.startsWith('/login'))
  await expect(page.getByRole('button', { name: 'Sign out' }).or(page.getByRole('button', { name: 'Menu' }))).toBeVisible()
}

const bar = loadBar()
const entity = bar.entity
const [accrual, rejectedCase] = bar.expected.journals as [BarJournal, BarJournal]
const symbol = '£'
const fmt = (minor: number) => money(minor, symbol)

/** The journal's lines, totals and header as displayed on its detail page equal the bar's expected journal. */
async function expectJournalDisplayed(page: Page, expected: BarJournal, status: string): Promise<void> {
  await expect(page.getByTestId('journal-number')).toHaveText(expected.id)
  await expect(page.locator('span.status').first()).toHaveText(status)
  const details = page.locator('#journal-details').locator('xpath=..')
  await expect(details).toContainText(shownDate(expected.gl_date))
  await expect(details).toContainText(expected.description)

  const region = page.getByRole('region', { name: `Lines of ${expected.id}` })
  const rows = region.locator('tbody tr')
  await expect(rows).toHaveCount(expected.lines.length)
  for (const [index, line] of expected.lines.entries()) {
    const row = rows.nth(index)
    const cells = row.locator('td')
    await expect(cells.nth(0)).toHaveText(String(line.line))
    await expect(row.locator('th')).toContainText(line.account)
    // td 1 = debit, 2 = credit, 3 = project, 6 = reference
    await expect(cells.nth(1)).toHaveText(line.side === 'Dr' ? fmt(line.functional_amount_minor) : '')
    await expect(cells.nth(2)).toHaveText(line.side === 'Cr' ? fmt(line.functional_amount_minor) : '')
    if (line.dimensions.project) await expect(cells.nth(3)).toContainText(line.dimensions.project)
    else await expect(cells.nth(3)).toHaveText('')
    await expect(cells.nth(6)).toHaveText(line.dimensions.grn ?? '')
  }
  const totals = region.locator('tfoot td')
  await expect(totals.nth(0)).toHaveText(fmt(expected.totals.dr_functional_minor))
  await expect(totals.nth(1)).toHaveText(fmt(expected.totals.cr_functional_minor))
}

/** Fills the new-journal form from a bar journal. */
async function fillJournalForm(page: Page, expected: BarJournal, type: 'accrual', project: string | undefined): Promise<void> {
  await expect(page.getByRole('form', { name: 'New journal' })).toBeVisible()
  await page.getByLabel('GL date').fill(expected.gl_date)
  await page.getByLabel('Journal type').selectOption(type)
  await page.getByLabel('Description', { exact: true }).fill(expected.description)
  for (const [index, line] of expected.lines.entries()) {
    const n = index + 1
    await page.getByLabel(`Line ${n} account`).selectOption(line.account)
    await page.getByLabel(`Line ${n} ${line.side === 'Dr' ? 'debit' : 'credit'}`).fill(typed(line.txn_amount_minor))
    if (line.dimensions.project) await page.getByLabel(`Line ${n} project`).selectOption(project ?? line.dimensions.project)
    if (line.dimensions.grn) await page.getByLabel(`Line ${n} reference`).fill(line.dimensions.grn)
  }
}

async function trialBalanceMatchesBar(page: Page): Promise<void> {
  const asAt = accrual.gl_date
  await page.goto(`/gl/trial-balance?entity=${entity}&as_at=${asAt}`)
  await expect(page.getByRole('heading', { level: 1, name: 'Trial balance' })).toBeVisible()
  await expect(page.getByTestId('tb-balance')).toHaveText('Debits equal credits')
  const rows = page.getByRole('region', { name: `${entity} trial balance` }).locator('tbody tr')
  const expected = bar.expected.trial_balance
  await expect(rows).toHaveCount(expected.length)
  for (const want of expected) {
    const row = rows.filter({ has: page.getByRole('link', { name: `${want.account}, open ledger` }) })
    await expect(row).toHaveCount(1)
    await expect(row.locator('td').nth(2)).toHaveText(want.dr_minor > 0 ? fmt(want.dr_minor) : '')
    await expect(row.locator('td').nth(3)).toHaveText(want.cr_minor > 0 ? fmt(want.cr_minor) : '')
  }
  const totalDr = expected.reduce((sum, row) => sum + row.dr_minor, 0)
  const totalCr = expected.reduce((sum, row) => sum + row.cr_minor, 0)
  expect(totalDr).toBe(totalCr)
  expect(totalDr).toBe(bar.expected.figures.tb_totals_dr_eq_cr_minor)
  const totals = page.getByTestId('tb-totals').locator('td')
  await expect(totals.nth(0)).toHaveText(fmt(totalDr))
  await expect(totals.nth(1)).toHaveText(fmt(totalCr))
}

test('bar journey: 100,000.00 materials accrual posted, unbalanced twin rejected, ledger shows only the posted journal', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'The bar journey runs once per run, in the desktop-1920 project (the database is shared by all projects)')
  test.setTimeout(240_000)
  const sodCode = 'segregation_of_duties'
  let journalId = 0
  const shot = (name: string) => evidenceShot(page, `bar-journey-${name}`)

  await test.step('preparer creates the accrual through the form and submits it for approval', async () => {
    await signIn(page, GL_USERS.preparer)
    await page.goto(`/gl/journals/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New journal' })).toBeVisible()
    await settled(page)
    await fillJournalForm(page, accrual, 'accrual', bar.inputs.journal.project)
    await expect(page.getByTestId('balance-status')).toHaveText('Balanced')
    await expect(page.getByTestId('total-debit')).toHaveText(fmt(accrual.totals.dr_functional_minor))
    await expect(page.getByTestId('total-credit')).toHaveText(fmt(accrual.totals.cr_functional_minor))
    await shot('01-form-filled')
    await expectNoSeriousAxe(page, testInfo, 'bar-journey-form-filled')

    await page.getByRole('button', { name: 'Submit for approval', exact: true }).click()
    await expect(page).toHaveURL(/\/gl\/journals\/\d+/)
    journalId = Number(/\/gl\/journals\/(\d+)/.exec(page.url())?.[1])
    expect(journalId).toBeGreaterThan(0)
    await expect(page.getByTestId('journal-number')).toHaveText(accrual.id)
    await expect(page.locator('span.status').first()).toHaveText('Awaiting approval')
    await shot('02-submitted-awaiting-approval')
  })

  await test.step('the preparer cannot approve: no Approve action in the UI, the API refuses with 403 (no approval right)', async () => {
    await page.goto(`/gl/journals/${journalId}?entity=${entity}`)
    await expect(page.getByTestId('journal-number')).toHaveText(accrual.id)
    await expect(page.locator('span.status').first()).toHaveText('Awaiting approval')
    await expect(page.getByText('You prepared this journal; another approver must approve it.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Post to ledger' })).toHaveCount(0)
    await shot('03-preparer-no-approve')

    const attempt = await page.request.post(`/api/v1/journals/${journalId}/approve`)
    expect(attempt.status()).toBe(403)
    const body = (await attempt.json()) as { detail: { code: string } }
    // Hannah (Project Accountant) holds no approval right at all, so the permission check answers first: 403 forbidden.
    // The 403 segregation_of_duties case (a user who CAN approve, approving their own journal) is the last step.
    expect(body.detail.code).toBe('forbidden')
    // The refused attempt changed nothing.
    await page.reload()
    await expect(page.locator('span.status').first()).toHaveText('Awaiting approval')
  })

  await test.step('a different user approves and posts it', async () => {
    await signOut(page)
    await expect(page).toHaveURL(/\/login/)
    await signIn(page, GL_USERS.approver)
    await page.goto(`/gl/journals/${journalId}?entity=${entity}`)
    await expect(page.getByTestId('journal-number')).toHaveText(accrual.id)
    await expect(page.locator('span.status').first()).toHaveText('Awaiting approval')
    await expect(page.getByText('You prepared this journal')).toHaveCount(0)

    await page.getByRole('button', { name: 'Approve', exact: true }).click()
    const approveDialog = page.getByRole('dialog', { name: `Approve ${accrual.id}?` })
    await expect(approveDialog).toBeVisible()
    await shot('04-approve-dialog')
    await expectNoSeriousAxe(page, testInfo, 'bar-journey-approve-dialog')
    await approveDialog.getByRole('button', { name: 'Approve', exact: true }).click()
    await expect(page.locator('span.status').first()).toHaveText('Approved')

    await page.getByRole('button', { name: 'Post to ledger' }).click()
    const postDialog = page.getByRole('dialog', { name: `Post ${accrual.id} to the ledger?` })
    await expect(postDialog).toBeVisible()
    await postDialog.getByRole('button', { name: 'Post to ledger' }).click()
    await expect(page.locator('span.status').first()).toHaveText('Posted')
    await expect(page.getByRole('dialog')).toHaveCount(0)
  })

  await test.step('the posted journal shows the bar lines and totals as money', async () => {
    expect(accrual.status).toBe('Posted')
    await expectJournalDisplayed(page, accrual, accrual.status)
    await expect(page.getByText('Approved by')).toBeVisible()
    await expect(page.getByText('Posted by')).toBeVisible()
    await shot('05-posted-journal')
    await expectNoSeriousAxe(page, testInfo, 'bar-journey-posted-journal')
  })

  await test.step('the trial balance as at the GL date has exactly the bar rows and balances', async () => {
    await trialBalanceMatchesBar(page)
    await shot('06-trial-balance')
    await expectNoSeriousAxe(page, testInfo, 'bar-journey-trial-balance')
  })

  await test.step('the preparer creates the unbalanced twin; the server rejects it with MJ-0002 and a 1.00 difference', async () => {
    await signOut(page)
    await signIn(page, GL_USERS.preparer)
    await page.goto(`/gl/journals/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New journal' })).toBeVisible()
    await settled(page)
    await fillJournalForm(page, rejectedCase, 'accrual', undefined)
    // The form shows the imbalance before submitting but never blocks: the server is the control.
    const imbalanceMinor = rejectedCase.totals.dr_functional_minor - rejectedCase.totals.cr_functional_minor
    expect(imbalanceMinor).toBe(bar.expected.figures.mj_0002_imbalance_dr_minus_cr_minor)
    await expect(page.getByTestId('balance-status')).toContainText(`${fmt(imbalanceMinor)} — debits exceed credits`)
    await page.getByRole('button', { name: 'Submit for approval', exact: true }).click()

    const panel = page.getByRole('alert').filter({ hasText: `Journal ${rejectedCase.id} was rejected` })
    await expect(panel).toBeVisible()
    await expect(panel.getByTestId('imbalance')).toHaveText(`Difference: ${fmt(imbalanceMinor)} — debits exceed credits`)
    await expect(panel.getByTestId('imbalance')).toContainText('debits exceed credits')
    await shot('07-rejection-panel')
    await expectNoSeriousAxe(page, testInfo, 'bar-journey-rejection-panel')

    await page.getByRole('link', { name: `View rejected journal ${rejectedCase.id}` }).click()
    await expect(page).toHaveURL(/\/gl\/journals\/\d+/)
    expect(Number(/\/gl\/journals\/(\d+)/.exec(page.url())?.[1])).not.toBe(journalId)
    await expect(page.getByTestId('journal-number')).toHaveText(rejectedCase.id)
    await expect(page.locator('span.status').first()).toHaveText(rejectedCase.status)
    await expect(page.getByRole('heading', { name: 'Rejected by validation' })).toBeVisible()
    await expect(page.getByTestId('imbalance')).toHaveText(`Difference: ${fmt(imbalanceMinor)} — debits exceed credits`)
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Post to ledger' })).toHaveCount(0)
    await expect(page.getByRole('link', { name: 'Edit draft' })).toHaveCount(0)
    await expectJournalDisplayed(page, rejectedCase, rejectedCase.status)
    await shot('08-rejected-journal')
  })

  await test.step('the rejection left the trial balance unchanged and 2160 shows only MJ-0001', async () => {
    expect(bar.expected.figures.mj_0002_ledger_impact_minor).toBe(0)
    await trialBalanceMatchesBar(page)

    await page.goto(`/gl/ledger?entity=${entity}&account=2160`)
    await expect(page.getByRole('heading', { level: 2, name: /2160/ })).toBeVisible()
    const entries = page.getByRole('region', { name: 'Ledger entries for 2160' }).locator('tbody tr')
    await expect(entries).toHaveCount(1)
    await expect(entries.first()).toContainText(accrual.id)
    const credit = accrual.lines.find((line) => line.account === '2160')
    if (!credit) throw new Error('The bar has no 2160 line')
    await expect(entries.first().locator("td").nth(7)).toHaveText(fmt(credit.functional_amount_minor))
    await expect(page.getByRole('region', { name: 'Ledger entries for 2160' })).not.toContainText(rejectedCase.id)
    await shot('09-ledger-2160')

    // The journals list shows both, with the right statuses; only the posted one is Posted.
    await page.goto(`/gl/journals?entity=${entity}`)
    await expect(page.getByTestId('journal-count')).toContainText('2 journals')
    const posted = page.locator('tbody tr').filter({ has: page.getByRole('link', { name: accrual.id, exact: true }) })
    await expect(posted).toContainText('Posted')
    const rejected = page.locator('tbody tr').filter({ has: page.getByRole('link', { name: rejectedCase.id, exact: true }) })
    await expect(rejected).toContainText('Rejected')
    await shot('10-journals-list')
  })

  // Last on purpose: this leaves one more journal awaiting approval, after every bar assertion is done.
  await test.step('segregation of duties: an approver who prepared a journal cannot approve or reject it (403 segregation_of_duties)', async () => {
    await signOut(page)
    await signIn(page, GL_USERS.approver)
    await page.goto(`/gl/journals/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New journal' })).toBeVisible()
    await settled(page)
    // Same two lines as the bar journal without dimensions, on another GL date, so it is clearly not a bar journal.
    const own: BarJournal = {
      ...accrual,
      gl_date: '2026-11-11',
      description: 'Segregation of duties check: prepared and submitted by the approver',
      lines: accrual.lines.map((line) => ({ ...line, dimensions: {} })),
    }
    await fillJournalForm(page, own, 'accrual', undefined)
    await page.getByRole('button', { name: 'Submit for approval', exact: true }).click()
    await expect(page).toHaveURL(/\/gl\/journals\/\d+/)
    const ownId = Number(/\/gl\/journals\/(\d+)/.exec(page.url())?.[1])
    expect(ownId).not.toBe(journalId)
    await expect(page.locator('span.status').first()).toHaveText('Awaiting approval')
    await expect(page.getByText('You prepared this journal; another approver must approve it.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    await shot('11-self-approval-not-offered')

    for (const [action, init] of [['approve', undefined], ['reject', { data: { reason: 'Trying to reject my own journal' } }]] as const) {
      const attempt = await page.request.post(`/api/v1/journals/${ownId}/${action}`, init)
      expect(attempt.status(), `${action} own journal`).toBe(403)
      const body = (await attempt.json()) as { detail: { code: string } }
      expect(body.detail.code, `${action} own journal`).toBe(sodCode)
    }
    await page.reload()
    await expect(page.locator('span.status').first()).toHaveText('Awaiting approval')
  })
})
