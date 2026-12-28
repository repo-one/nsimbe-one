import { mkdirSync } from 'node:fs'
import path from 'node:path'
import { expect, test, type Locator, type Page } from '@playwright/test'
import { decide, expectNoOverflow, expectResult, field, forcePost, idFromUrl, inputAmount, moneyFormatter, openFromApprovals, signInAs, statusBadge, switchUser } from './support/d3'
import { apiAs, companyIdOf, expectVisibleFocus, rowWith, tabTo } from './support/d4'
import { demo6, projectIdOf, requireDaySixState } from './support/d6'
import { D7_USERS, DEMO_EXPENSES, barB, barG, expectEmployeeFields, expectRefusal, expectRunDetails, expectPayslipTable, expectRunFigures, expectRunTotals, expectScopeWarning, journalHeads, ledgerBalance } from './support/d7'
import { SCREENSHOT_DIR } from './support/paths'
import { journalOf, loadScenarioE, loadScenarioF } from './support/scenarios'
import { apiLogin, evidenceShot, expectNoSeriousAxe, isMobile, settled } from './support/helpers'

/**
 * Day 7 screens, spec 24. Part A (desktop-1920 only, state-changing, MCUK NOVEMBER 2026, project MRD, reimbursement from BA-UK-GBP-02):
 * the expense claim walked on a 390 px phone (claim entry and manager approval), finance approval and posting, the reimbursement
 * batch, and the requisition raised, approved and converted into a draft purchase order. Nothing is posted in October, on BTH, MIEG or
 * MCUK 1010, and no future period is opened (plan decision D4); E-J1 stays proposed.
 * Part B (all four viewports, read-only): every Payroll, Expenses, Requisition and cost-flow screen with no sideways scroll and no
 * serious or critical axe violation, the G figures at every width, loading, empty, error-with-retry and permission-restricted states,
 * keyboard reachability and touch targets. Part B reads what spec 23 (the payroll run) and Part A left in the shared database.
 */
const g = barG()
const b = barB()
const demo = demo6()
const entity = g.entity
const run = g.inputs.run
const baseUrlOf = (testInfo: { project: { use: { baseURL?: string } } }) => testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174'
const exp = DEMO_EXPENSES

/** A select (a code is its value) or, where the app falls back, a text box that takes the code. */
async function choose(control: Locator, code: string): Promise<void> {
  const tag = await control.evaluate((element) => element.tagName)
  if (tag === 'SELECT') await control.selectOption(code)
  else await control.fill(code)
}

interface Ids {
  runId: number
  claimId: number
  claimNumber: string
  claimTotal: number
  pendingClaimId: number
  pendingClaimNumber: string
  batchId: number
  batchNumber: string
  requisitionId: number
  requisitionNumber: string
  pendingRequisitionId: number
  pendingRequisitionNumber: string
  poId: number
  timesheetId: number
  employeeId: number
  lauren: string
}

let found: Promise<Ids> | undefined

/** Finds what spec 23 and Part A left; fails loudly, with the order to run, if they have not run. */
async function findIds(baseURL: string): Promise<Ids> {
  found ??= (async () => {
    const order = 'Run specs 10-24 in order in the same run, desktop-1920 first: npx playwright test tests/e2e/10-gl-bar-journey.spec.ts ... tests/e2e/23-workforce-bar-journey.spec.ts tests/e2e/24-d7-screens.spec.ts --project=desktop-1920'
    const richard = await apiAs(baseURL, D7_USERS.controller)
    try {
      await requireDaySixState(richard, entity)
      const company = await companyIdOf(richard, entity)
      const runs = await richard.get<{ items: { id: number; run_number: string; status: string }[] }>(`/payroll-runs?company_id=${company}`)
      const payroll = runs.items.find((item) => item.run_number === run.id)
      if (!payroll || payroll.status !== 'paid') throw new Error(`Ordering violated: payroll run ${run.id} is missing or not paid (spec 23 has not run). ${order}`)
      const claims = await richard.get<{ items: { id: number; claim_number: string; status: string; purpose: string; total_minor: number }[] }>(`/expense-claims?company_id=${company}`)
      const claim = claims.items.find((item) => item.purpose === exp.claim.purpose)
      const pending = claims.items.find((item) => item.purpose === exp.pendingClaim.purpose)
      if (!claim || !pending) throw new Error(`Ordering violated: the Part A expense claims do not exist (spec 24 Part A has not run in desktop-1920). ${order}`)
      const batches = await richard.get<{ items: { id: number; batch_number: string }[] }>(`/expense-reimbursements?company_id=${company}`)
      const batch = batches.items[0]
      const requisitions = await richard.get<{ items: { id: number; requisition_number: string; description: string | null; purchase_order: { id: number } | null }[] }>(`/purchase-requisitions?company_id=${company}`)
      const requisition = requisitions.items.find((item) => item.description === exp.requisition.description)
      const pendingRequisition = requisitions.items.find((item) => item.description === exp.pendingRequisition.description)
      if (!batch || !requisition?.purchase_order || !pendingRequisition) throw new Error(`Ordering violated: the Part A batch or requisitions do not exist. ${order}`)
      const sheets = await richard.get<{ items: { id: number; timesheet_number: string }[] }>(`/timesheets?company_id=${company}&search=${b.inputs.timesheet.id}`)
      const sheet = sheets.items.find((item) => item.timesheet_number === b.inputs.timesheet.id)
      const employees = await richard.get<{ items: { id: number; employee_number: string }[] }>(`/employees?company_id=${company}&q=${g.inputs.employees[2]?.id}`)
      const employee = employees.items.find((item) => item.employee_number === g.inputs.employees[2]?.id)
      if (!sheet || !employee) throw new Error('The timesheet or the employee of the bar is missing from the seed')
      return {
        runId: payroll.id,
        claimId: claim.id,
        claimNumber: claim.claim_number,
        claimTotal: claim.total_minor,
        pendingClaimId: pending.id,
        pendingClaimNumber: pending.claim_number,
        batchId: batch.id,
        batchNumber: batch.batch_number,
        requisitionId: requisition.id,
        requisitionNumber: requisition.requisition_number,
        pendingRequisitionId: pendingRequisition.id,
        pendingRequisitionNumber: pendingRequisition.requisition_number,
        poId: requisition.purchase_order.id,
        timesheetId: sheet.id,
        employeeId: employee.id,
        lauren: D7_USERS.hr,
      }
    } finally {
      await richard.dispose()
    }
  })()
  return found
}

async function shot(page: Page, name: string, testInfo: { project: { name: string } }): Promise<void> {
  mkdirSync(SCREENSHOT_DIR, { recursive: true })
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `d7-${name}-${testInfo.project.name}.png`), animations: 'disabled', caret: 'hide' })
}

async function visit(page: Page, user: string, route: string): Promise<void> {
  await apiLogin(page, user)
  await page.goto(route)
  // A restricted screen may show its state before any page heading (reported to P6 where the heading is missing).
  await expect(page.getByRole('heading', { level: 1 }).or(page.getByTestId('restricted-state')).first()).toBeVisible()
  await settled(page)
  await page.evaluate(() => document.fonts.ready)
}

const MIN_TOUCH = 43.5
async function expectTouchHeight(target: Locator, label: string): Promise<void> {
  await target.scrollIntoViewIfNeeded()
  const box = await target.boundingBox()
  expect(box?.height ?? 0, `${label} is at least 44px tall`).toBeGreaterThanOrEqual(MIN_TOUCH)
}

// ---- Part A: the expense and requisition walks (desktop-1920 only) -----------------------------------------------------------------------

test('d7 expenses and requisition walk: a claim on a 390 px phone from entry to reimbursement in MCUK November, a requisition to a draft PO; nothing in October', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'State-changing walks run once per run, in the desktop-1920 project (the database is shared by all projects)')
  test.setTimeout(900_000)
  const baseURL = baseUrlOf(testInfo)
  const phone = { width: 390, height: 844 }
  const desk = { width: 1920, height: 1080 }
  const snap = (name: string) => evidenceShot(page, `d7-${name}`)
  let fmt: (minor: number, code: string) => string = () => ''
  let functional = ''
  const as = async (username: string) => {
    await switchUser(page, username)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
  }
  const gbp = (minor: number) => fmt(minor, functional)
  let claimId = 0
  let claimNumber = ''
  let total = 0
  let batchId = 0
  let batchNumber = ''
  let octoberBefore = ''
  let bank1010Before = 0
  let allBefore = 0
  let mileageRate = 0
  let lineAmounts: number[] = []
  let claimJournalNumber = ''

  await test.step('ordering guard and the October baseline: spec 23 has run, no November Day 7 demo exists', async () => {
    const richard = await apiAs(baseURL, D7_USERS.controller)
    try {
      const heads = await journalHeads(richard, entity)
      expect(heads.some((head) => head.source === 'payroll'), 'G-J1 exists: spec 23 has run').toBe(true)
      expect(heads.filter((head) => head.source === 'expense_claim' || head.source === 'expense_reimbursement'), 'no expense journal exists yet').toHaveLength(0)
      allBefore = heads.length
      octoberBefore = JSON.stringify(heads.filter((head) => head.gl_date.startsWith('2026-10')).map((head) => [head.id, head.status]).sort())
      bank1010Before = await ledgerBalance(richard, entity, '1010')
      const company = await companyIdOf(richard, entity)
      const categories = await richard.get<{ items: { code: string; mileage_rate_minor: number | null }[] }>(`/expense-categories?company_id=${company}`)
      mileageRate = categories.items.find((item) => item.code === 'MILEAGE')?.mileage_rate_minor ?? 0
      expect(mileageRate, 'an illustrative mileage rate is seeded').toBeGreaterThan(0)
    } finally {
      await richard.dispose()
    }
  })

  await test.step('callum.reid enters a claim on a 390 px phone: an over-limit line needs a justification, mileage is miles x the illustrative rate', async () => {
    await page.setViewportSize(phone)
    await signInAs(page, D7_USERS.claimant)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    await page.goto(`/expenses/claims/new?entity=${entity}`)
    await expect.soft(page.getByRole('heading', { level: 1, name: 'New expense claim' })).toBeVisible()
    await settled(page)
    await expect.soft(page.getByTestId('claim-currency')).toContainText(functional)
    await expect.soft(page.getByTestId('claim-illustrative')).toContainText('illustrative')
    await field(page, 'Purpose of the claim').fill(exp.claim.purpose)
    for (const [index, line] of exp.claim.lines.entries()) {
      if (index > 0) await page.getByRole('button', { name: 'Add a line', exact: true }).click()
      const group = page.getByRole('group', { name: `Line ${index + 1}` })
      await field(group, 'Date of expense').fill(line.date)
      await field(group, 'Category').selectOption(line.category)
      await field(group, 'Description').fill(line.description)
      if ('milesCenti' in line) {
        await field(group, 'Miles').fill(`${Math.trunc(line.milesCenti / 100)}.${String(line.milesCenti % 100).padStart(2, '0')}`)
        const amount = Math.round((mileageRate * line.milesCenti) / 100)
        await expect.soft(page.getByTestId(`claim-line-amount-${index + 1}`)).toContainText(gbp(amount))
        await expect.soft(page.getByTestId(`claim-line-amount-${index + 1}`)).toContainText('illustrative rate')
      } else {
        await field(group, `Amount (${functional})`).fill(inputAmount(line.amountMinor))
      }
      await choose(field(group, 'Project', false), line.project)
      if (line.receipt) await field(group, 'Receipt reference', false).fill(line.receipt)
      if ('justification' in line) {
        await expect.soft(page.getByTestId('claim-line-flag-1')).toContainText('a justification is required')
        // Without the justification the claim is refused, with the error named.
        await page.getByRole('button', { name: 'Save and submit for approval', exact: true }).click()
        await expect.soft(page.getByRole('alert').filter({ hasText: /justification/i }).first(), 'the error names the missing justification').toBeVisible()
        await field(group, 'Justification').fill(line.justification)
      }
    }
    lineAmounts = exp.claim.lines.map((line) => ('milesCenti' in line ? Math.round((mileageRate * line.milesCenti) / 100) : line.amountMinor))
    total = lineAmounts.reduce((sum, value) => sum + value, 0)
    await expect.soft(page.getByTestId('claim-total')).toContainText(gbp(total))
    await expectNoOverflow(page, 'claim form at 390')
    await expectNoSeriousAxe(page, testInfo, 'd7-claim-form-390')
    await snap('x-01-claim-form-390')
    await page.getByRole('button', { name: 'Save and submit for approval', exact: true }).click()
    await expect(page).toHaveURL(/\/expenses\/claims\/\d+(\?|$)/)
    claimId = idFromUrl(page, 'claims')
    claimNumber = (await page.getByTestId('claim-number').innerText()).trim()
    expect(claimNumber).toMatch(/^EXP-UK-\d{4}-\d{4}$/)
    await expect.soft(statusBadge(page)).toContainText('Awaiting manager approval')
    await expect.soft(page.getByTestId('claim-total')).toContainText(gbp(total))
    await expect.soft(page.getByTestId('policy-flag-1')).toContainText(exp.claim.lines[0]?.justification ?? '')
    await expect.soft(page.getByTestId('sod-note')).toContainText('You are the claimant')
    await expect.soft(page.getByRole('button', { name: /Approve/ })).toHaveCount(0)
    expectRefusal(await forcePost(page, `/expense-claims/${claimId}/manager-approve`), 403, 'forbidden', 'the claimant (not the line manager) approving their own claim')
    await expect.soft(page.getByTestId('claim-no-project-actuals')).toBeVisible()
    await expectNoOverflow(page, 'submitted claim at 390')
    await expectNoSeriousAxe(page, testInfo, 'd7-claim-submitted-390')
    await snap('x-02-claim-submitted-390')
  })

  await test.step('michael.brennan (line manager) approves on a 390 px phone from his approvals queue; nothing is posted yet', async () => {
    await as(D7_USERS.lineManager)
    await openFromApprovals(page, entity, claimNumber)
    await expect.soft(page.getByTestId('claim-number')).toHaveText(claimNumber)
    await expectNoOverflow(page, 'claim approval at 390')
    await expectNoSeriousAxe(page, testInfo, 'd7-claim-manager-approval-390')
    await snap('x-03-claim-approval-390')
    await expectTouchHeight(page.getByRole('button', { name: 'Approve as manager', exact: true }), 'Approve as manager')
    await decide(page, 'Approve as manager', `Approve ${claimNumber} as manager?`, 'Approve claim')
    await expectResult(page, `Claim ${claimNumber} approved by you as manager. It now awaits finance approval.`)
    await expect.soft(statusBadge(page)).toContainText('Awaiting finance approval')
    await expect.soft(page.getByRole('button', { name: /Approve and post/ })).toHaveCount(0)
    await expect.soft(page.getByText('Posted journal').locator('xpath=..')).toContainText('Not posted yet')
  })

  await test.step('james.holloway (finance) approves and posts: Dr each expense account with project MRD, Cr 2240 for the employee, dated in November', async () => {
    await page.setViewportSize(desk)
    await as(D7_USERS.financeManager)
    await openFromApprovals(page, entity, claimNumber)
    await decide(page, 'Approve and post', `Approve ${claimNumber} and post it?`, 'Approve and post')
    await expectResult(page, `Claim ${claimNumber} approved and posted to the ledger.`)
    await expect.soft(statusBadge(page)).toContainText('Approved and posted')
    await expect.soft(page.getByTestId('claim-project-actuals')).toBeVisible()
    await expect.soft(page.getByTestId('claim-project-actuals').locator('tbody tr')).toHaveCount(exp.claim.lines.length)
    await snap('x-04-claim-posted')
    const james = await apiAs(baseURL, D7_USERS.financeManager)
    try {
      const claim = await james.get<{ journal: { id: number; journal_number: string }; lines: { amount_minor: number; category: { code: string }; project: { code: string } | null }[]; project_actual_lines: { amount_minor: number; project_code: string }[] }>(`/expense-claims/${claimId}`)
      const journal = await james.get<{
        gl_date: string
        status: string
        source: string
        total_debit_minor: number
        total_credit_minor: number
        lines: { account: { code: string }; side: string; functional_amount_minor: number; counterparty_type: string | null; counterparty_code: string | null; project: { code: string } | null }[]
      }>(`/journals/${claim.journal.id}`)
      claimJournalNumber = claim.journal.journal_number
      expect(journal.source).toBe('expense_claim')
      expect(journal.status).toBe('posted')
      expect(journal.gl_date, 'dated in November 2026 (the latest line date)').toMatch(/^2026-11-/)
      expect(journal.total_debit_minor).toBe(total)
      expect(journal.total_credit_minor).toBe(total)
      const debits = journal.lines.filter((line) => line.side === 'Dr')
      expect(debits, 'one debit per claim line').toHaveLength(exp.claim.lines.length)
      for (const line of debits) expect(line.project?.code, 'each expense line carries the project').toBe(exp.project)
      const credits = journal.lines.filter((line) => line.side === 'Cr')
      expect(credits.map((line) => [line.account.code, line.functional_amount_minor, line.counterparty_type])).toEqual([['2240', total, 'employee']])
      expect(claim.project_actual_lines.reduce((sum, line) => sum + line.amount_minor, 0), 'the project actual cost from this claim').toBe(total)
      const balances = await james.get<{ subledger_total_minor: number; ledger_total_minor: number; difference_total_minor: number }>(`/expense-balances?company_id=${await companyIdOf(james, entity)}&as_at=2026-11-30`)
      expect(balances.difference_total_minor, '2240 sub-ledger equals the ledger').toBe(0)
      expect(balances.ledger_total_minor, '2240 holds the claim').toBe(total)
    } finally {
      await james.dispose()
    }
    await page.getByTestId('claim-journal').getByRole('link').click()
    await expect.soft(page.getByTestId('journal-source')).toContainText('Expense claim')
    await expect.soft(page.getByTestId('journal-source')).toContainText(claimNumber)
    await snap('x-05-claim-journal')
    await expectNoSeriousAxe(page, testInfo, 'd7-claim-journal')
    // The project's Costs page lists the posted claim lines (Day 6 actuals, through the ledger): the journal number, each line amount, and MRD as the project.
    const jamesApi = await apiAs(baseURL, D7_USERS.financeManager)
    const mrdId = await projectIdOf(jamesApi, entity, exp.project)
    await jamesApi.dispose()
    await page.goto(`/projects/${mrdId}/costs?${q}&as_at=2026-11-30`)
    await expect.soft(page.getByRole('heading', { level: 1 })).toContainText(`${exp.project} - `)
    await settled(page)
    const claimRows = rowWith(page.getByTestId('actual-lines'), claimJournalNumber)
    await expect.soft(claimRows, 'the costs page lists every posted claim line').toHaveCount(exp.claim.lines.length)
    for (const amount of lineAmounts) await expect.soft(claimRows.filter({ hasText: gbp(amount) }), `a costs line of ${gbp(amount)}`).toHaveCount(1)
    await snap('x-05b-mrd-costs')
  })

  await test.step('sophie.hartley prepares a reimbursement batch from BA-UK-GBP-02; she cannot approve it; richard.ashworth approves and it posts Dr 2240 Cr 1011', async () => {
    await as(D7_USERS.apOfficer)
    await page.goto(`/expenses/reimbursements?entity=${entity}`)
    await expect.soft(page.getByRole('heading', { level: 1, name: 'Reimbursement batches' })).toBeVisible()
    await settled(page)
    await expect.soft(page.getByTestId('unpaid-claims')).toContainText(claimNumber)
    await page.getByRole('button', { name: 'Prepare a batch', exact: true }).click()
    await expect.soft(page.getByTestId('batch-total')).toContainText(gbp(total))
    await choose(field(page, 'Pay from bank account'), exp.reimbursementBank)
    await field(page, 'Payment date').fill(exp.paymentDate)
    await snap('x-06-batch-form')
    await page.getByRole('button', { name: 'Prepare batch', exact: true }).click()
    await expect(page).toHaveURL(/\/expenses\/reimbursements\/\d+/)
    batchId = idFromUrl(page, 'reimbursements')
    batchNumber = (await page.getByTestId('batch-number').innerText()).trim()
    await expect.soft(page.getByTestId('batch-total')).toContainText(gbp(total))
    await expect.soft(page.getByTestId('sod-note')).toContainText('You prepared this batch')
    await expect.soft(page.getByRole('button', { name: /Approve and post/ })).toHaveCount(0)
    expectRefusal(await forcePost(page, `/expense-reimbursements/${batchId}/approve`), 403, 'forbidden', 'the batch preparer (AP officer holds no approve right) approving')
    await as(D7_USERS.controller)
    await openFromApprovals(page, entity, batchNumber)
    await decide(page, 'Approve and post', `Approve ${batchNumber} and post the payment?`, 'Approve and post')
    await expectResult(page, `Batch ${batchNumber} approved and posted. Its claims are now reimbursed.`)
    await expect.soft(page.getByTestId('batch-journal')).toContainText(exp.reimbursementLedger)
    await snap('x-07-batch-posted')
    const richard = await apiAs(baseURL, D7_USERS.controller)
    try {
      const batch = await richard.get<{ journal: { id: number } }>(`/expense-reimbursements/${batchId}`)
      const journal = await richard.get<{ gl_date: string; source: string; lines: { account: { code: string }; side: string; functional_amount_minor: number; counterparty_type: string | null }[] }>(`/journals/${batch.journal.id}`)
      expect(journal.source).toBe('expense_reimbursement')
      expect(journal.gl_date).toBe(exp.paymentDate)
      expect(journal.lines.map((line) => [line.account.code, line.side, line.functional_amount_minor, line.counterparty_type])).toEqual([
        ['2240', 'Dr', total, 'employee'],
        [exp.reimbursementLedger, 'Cr', total, null],
      ])
      expect(await ledgerBalance(richard, entity, exp.reimbursementLedger), 'the reimbursement left 1011 as a credit of the claim total').toBe(-total)
      expect(await ledgerBalance(richard, entity, '1010'), 'MCUK 1010 is untouched').toBe(bank1010Before)
      const balances = await richard.get<{ difference_total_minor: number; ledger_total_minor: number }>(`/expense-balances?company_id=${await companyIdOf(richard, entity)}&as_at=2026-11-30`)
      expect(balances.ledger_total_minor, '2240 is cleared by the reimbursement').toBe(0)
      expect(balances.difference_total_minor).toBe(0)
    } finally {
      await richard.dispose()
    }
    await page.goto(`/expenses/claims/${claimId}?entity=${entity}`)
    await expect.soft(statusBadge(page)).toContainText('Reimbursed')
  })

  await test.step('rachel.stanton raises a requisition, james.holloway approves it, hannah.doyle converts it into a draft purchase order; nothing is posted', async () => {
    const supplier = demo.bth.purchase_orders[0]
    if (!supplier) throw new Error('The Day 6 demo names no supplier')
    const r = exp.requisition
    await as(D7_USERS.requester)
    await page.goto(`/procurement/requisitions/new?entity=${entity}`)
    await expect.soft(page.getByRole('heading', { level: 1, name: 'New requisition' })).toBeVisible()
    await settled(page)
    await field(page, 'Needed by', false).fill(r.needed_by)
    await field(page, 'Description', false).fill(r.description)
    const line = page.getByRole('group', { name: 'Line 1' })
    await field(line, 'Description').fill(r.lineDescription)
    await choose(field(line, 'Account'), supplier.account_code)
    await choose(field(line, 'Project', false), exp.project)
    await field(line, 'Quantity').fill(`${r.quantityCenti / 100}.00`)
    await field(line, 'Unit').selectOption(r.unit)
    await field(line, `Unit price (${functional})`).fill(inputAmount(r.unitPriceMinor))
    await choose(field(line, 'Suggested supplier', false), supplier.supplier_code)
    const value = Math.round((r.quantityCenti * r.unitPriceMinor) / 100)
    await expect.soft(page.getByTestId('req-total')).toContainText(gbp(value))
    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/procurement\/requisitions\/\d+/)
    const reqNumber = (await page.getByTestId('req-number').innerText()).trim()
    expect(reqNumber).toMatch(/^REQ-UK-\d{4}-\d{4}$/)
    await decide(page, 'Submit for approval', `Submit ${reqNumber} for approval?`, 'Submit requisition')
    await expect.soft(page.getByTestId('sod-note')).toContainText('You raised this requisition')
    await expect.soft(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    const reqId = idFromUrl(page, 'requisitions')
    expectRefusal(await forcePost(page, `/purchase-requisitions/${reqId}/approve`), 403, 'segregation_of_duties', 'the requester approving their own requisition')
    await snap('x-08-requisition-submitted')
    await as(D7_USERS.financeManager)
    await openFromApprovals(page, entity, reqNumber)
    await decide(page, 'Approve', `Approve ${reqNumber}?`, 'Approve requisition')
    await expectResult(page, `Requisition ${reqNumber} approved.`)
    await expect.soft(page.getByTestId('req-not-commitment')).toContainText('not a commitment')
    await as(D7_USERS.procurement)
    await page.goto(`/procurement/requisitions/${reqId}?entity=${entity}`)
    await page.getByRole('button', { name: 'Convert to purchase order', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: `Convert ${reqNumber} to a purchase order?` })
    await expect.soft(dialog).toBeVisible()
    await dialog.getByLabel(/Order date/).fill(r.orderDate)
    await dialog.getByRole('button', { name: 'Create draft purchase order', exact: true }).click()
    await expect(page).toHaveURL(/\/procurement\/purchase-orders\/\d+/)
    await expect.soft(statusBadge(page)).toHaveText('Draft')
    await snap('x-09-draft-po')
    await page.goto(`/procurement/requisitions/${reqId}?entity=${entity}`)
    await expect.soft(page.getByTestId('req-po-link')).toBeVisible()
    await expect.soft(statusBadge(page)).toContainText('Converted')
    await expect.soft(page.getByRole('button', { name: 'Convert to purchase order', exact: true })).toHaveCount(0)
    expectRefusal(await forcePost(page, `/purchase-requisitions/${reqId}/convert`, { order_date: r.orderDate }), 409, 'invalid_status', 'converting the requisition a second time')
  })

  await test.step('two items are left waiting (a claim for the manager, a requisition for the approver) so the approvals queue shows them; nothing is posted', async () => {
    const supplier = demo.bth.purchase_orders[0]
    if (!supplier) throw new Error('The Day 6 demo names no supplier')
    const callum = await apiAs(baseURL, D7_USERS.claimant)
    const rachel = await apiAs(baseURL, D7_USERS.requester)
    try {
      const company = await companyIdOf(callum, entity)
      const p = exp.pendingClaim
      const claim = await callum.post<{ id: number }>('/expense-claims', { company_id: company, purpose: p.purpose, lines: [{ expense_date: p.date, category_code: p.category, description: p.description, amount_minor: p.amountMinor, project_code: p.project }] }, 201)
      await callum.post(`/expense-claims/${claim.id}/submit`)
      const q = exp.pendingRequisition
      const req = await rachel.post<{ id: number }>(
        '/purchase-requisitions',
        { company_id: company, needed_by: q.needed_by, description: q.description, lines: [{ description: q.lineDescription, account_code: supplier.account_code, project_code: exp.project, quantity_centi: q.quantityCenti, unit: q.unit, unit_price_minor: q.unitPriceMinor, suggested_supplier_code: supplier.supplier_code }] },
        201,
      )
      await rachel.post(`/purchase-requisitions/${req.id}/submit`)
    } finally {
      await Promise.all([callum.dispose(), rachel.dispose()])
    }
  })

  await test.step('nothing was posted in October, on BTH, MIEG or MCUK 1010 and no future period was opened; Day 7 added exactly the two November journals', async () => {
    const group = await apiAs(baseURL, D7_USERS.groupFd)
    try {
      const other = await journalHeads(group, 'MIEG')
      expect(other.filter((head) => ['payroll', 'expense_claim', 'expense_reimbursement'].includes(head.source)), 'MIEG has no Day 7 journal').toHaveLength(0)
    } finally {
      await group.dispose()
    }
    const richard = await apiAs(baseURL, D7_USERS.controller)
    try {
      const companyId = await companyIdOf(richard, entity)
      // E-J1 itself: the October MCUK revaluation (numbered like the Day 5 specs find it), still Proposed with its journal pending, equal to the bar's journal totals.
      const eBar = loadScenarioE()
      const eJ1 = journalOf(eBar.expected.journals, 'E-J1')
      const revaluations = (await richard.get<{ items: { id: number; revaluation_number: string; status: string }[] }>(`/fx-revaluations?company_id=${companyId}`)).items
      const october = revaluations.filter((item) => /^FXR-UK-2026-10-/.test(item.revaluation_number))
      expect(october, 'exactly one October MCUK revaluation (E-J1)').toHaveLength(1)
      const eDetail = await richard.get<{ status: string; journal_status: string; revaluation_date: string; total_debit_minor: number; total_credit_minor: number }>(`/fx-revaluations/${october[0]?.id}`)
      expect(eDetail.status, 'E-J1 is still Proposed').toBe('proposed')
      expect(eDetail.journal_status, 'E-J1 journal is still pending approval').toBe('pending_approval')
      expect(eDetail.revaluation_date, 'E-J1 is dated the bar revaluation date').toBe(eBar.inputs.revaluation_date)
      expect([eDetail.total_debit_minor, eDetail.total_credit_minor], 'E-J1 totals equal the bar').toEqual([eJ1.totals.dr_functional_minor, eJ1.totals.cr_functional_minor])
      const periods = await richard.get<{ name: string; start_date: string; end_date: string; status: string }[]>(`/financial-periods?company_id=${await companyIdOf(richard, entity)}`)
      expect(periods.length, 'the periods are listed').toBeGreaterThan(0)
      const afterNovember = periods.filter((period) => period.start_date > '2026-11-30')
      expect(afterNovember.length, 'there are periods after November 2026 to check').toBeGreaterThan(0)
      expect(afterNovember.filter((period) => period.status === 'open').map((period) => period.name), 'no period after November 2026 is open').toEqual([])
      const heads = await journalHeads(richard, entity)
      expect(JSON.stringify(heads.filter((head) => head.gl_date.startsWith('2026-10')).map((head) => [head.id, head.status]).sort()), 'the October journals (and their statuses) are unchanged').toBe(octoberBefore)
      expect(heads.length, 'journals added by spec 24: the claim and the reimbursement').toBe(allBefore + 2)
      expect(heads.filter((head) => head.source === 'expense_claim' || head.source === 'expense_reimbursement').every((head) => head.gl_date.startsWith('2026-11'))).toBe(true)
      const projects = await richard.get<{ id: number; code: string }[]>(`/projects?company_id=${await companyIdOf(richard, entity)}`)
      const bth = projects.find((project) => project.code === demo.bth.project_code)
      if (!bth) throw new Error('BTH is missing')
      const finance = await richard.get<{ figures: Record<string, number | null> }>(`/projects/${bth.id}/finance?as_at=${loadScenarioF().inputs.reporting_date}`)
      expect(finance.figures.actual_cost_to_date_minor, 'BTH actual cost is unchanged by Day 7').toBe(loadScenarioF().inputs.actual_cost_to_date_minor)
    } finally {
      await richard.dispose()
    }
  })
})

// ---- Part B: screens at every viewport (read-only) --------------------------------------------------------------------------------------

interface Screen {
  name: string
  user: string
  route: (ids: Ids) => string
  heading: string | RegExp
  ready: (page: Page, ids: Ids) => Locator
  /** Further checks on the loaded screen. */
  extra?: (page: Page, ids: Ids) => Promise<void>
}

const q = `entity=${entity}`

const SCREENS: Screen[] = [
  { name: 'payroll-runs', user: D7_USERS.controller, route: () => `/payroll/runs?${q}`, heading: 'Payroll runs', ready: (page) => page.getByTestId('runs-table'), extra: (page) => expectScopeWarning(page) },
  {
    name: 'payroll-run-paid',
    user: D7_USERS.controller,
    route: (ids) => `/payroll/runs/${ids.runId}?${q}`,
    heading: `Payroll run ${run.id}`,
    ready: (page) => page.getByTestId('payslip-table'),
    extra: async (page) => {
      const { fmt, functional } = await moneyFormatter(page, entity)
      expect(await expectPayslipTable(page, fmt, functional)).toBe(36)
      expect(await expectRunTotals(page, fmt, functional)).toBe(12)
      expect(await expectRunFigures(page, fmt, functional)).toBe(11)
      await expectScopeWarning(page)
      await expectRunDetails(page)
      await expect(page.getByTestId('run-net-pay-journal')).toContainText('An existing manual journal was adopted')
    },
  },
  { name: 'payslip', user: D7_USERS.hr, route: (ids) => `/payroll/runs/${ids.runId}/payslips/${ids.employeeId}?${q}`, heading: 'Payslip', ready: (page) => page.getByTestId(`pr-${g.inputs.employees[2]?.id}-net_pay_minor`), extra: (page) => expectScopeWarning(page) },
  { name: 'employees', user: D7_USERS.hr, route: () => `/payroll/employees?${q}`, heading: 'Employees', ready: (page) => page.getByTestId('employees-table'), extra: async (page) => expect(page.getByTestId('population-statement')).toBeVisible() },
  { name: 'employee-detail', user: D7_USERS.hr, route: (ids) => `/payroll/employees/${ids.employeeId}?${q}`, heading: 'Employee', ready: (page) => page.getByTestId('employee-pay'), extra: async (page) => {
      await expectScopeWarning(page)
      const third = g.inputs.employees[2]
      if (third) await expectEmployeeFields(page, third)
    } },
  { name: 'workforce', user: D7_USERS.hr, route: () => `/payroll/workforce?${q}`, heading: 'Workforce', ready: (page) => page.getByTestId('workforce-employees'), extra: async (page) => expect(page.getByTestId('workforce-contractors')).toBeVisible() },
  { name: 'rules', user: D7_USERS.controller, route: () => `/payroll/rules?${q}`, heading: 'Payroll rule set', ready: (page) => page.getByTestId('rules-statement'), extra: (page) => expectScopeWarning(page) },
  { name: 'allocation', user: D7_USERS.controller, route: (ids) => `/payroll/runs/${ids.runId}/allocation?${q}`, heading: 'Payroll cost allocation', ready: (page) => page.getByTestId('allocation-statement'), extra: (page) => expectScopeWarning(page) },
  { name: 'liabilities', user: D7_USERS.controller, route: () => `/payroll/liabilities?${q}&as_at=${run.pay_period_end}`, heading: 'Liabilities and loans', ready: (page) => page.getByTestId('liability-accounts'), extra: (page) => expectScopeWarning(page) },
  { name: 'claims-mine', user: D7_USERS.claimant, route: () => `/expenses/claims?${q}`, heading: 'Expense claims', ready: (page) => page.getByTestId('claims-list'), extra: async (page) => expect(page.getByTestId('expenses-illustrative')).toContainText('illustrative') },
  { name: 'claim-new', user: D7_USERS.claimant, route: () => `/expenses/claims/new?${q}`, heading: 'New expense claim', ready: (page) => page.getByRole('form', { name: 'New expense claim' }) },
  { name: 'claim-detail-paid', user: D7_USERS.claimant, route: (ids) => `/expenses/claims/${ids.claimId}?${q}`, heading: 'Expense claim', ready: (page) => page.getByTestId('claim-lines'), extra: async (page) => expect(page.getByTestId('claim-journal')).toBeVisible() },
  { name: 'expense-approvals-manager', user: D7_USERS.lineManager, route: () => `/expenses/approvals?${q}`, heading: 'Expense approvals', ready: (page) => page.getByTestId('queue-manager'), extra: async (page, ids) => expect(page.getByTestId('queue-manager')).toContainText(ids.pendingClaimNumber) },
  { name: 'expense-approvals-finance', user: D7_USERS.financeManager, route: () => `/expenses/approvals?${q}`, heading: 'Expense approvals', ready: (page) => page.getByTestId('queue-finance') },
  { name: 'reimbursements', user: D7_USERS.apOfficer, route: () => `/expenses/reimbursements?${q}`, heading: 'Reimbursement batches', ready: (page) => page.getByTestId('batches-list') },
  { name: 'reimbursement-detail', user: D7_USERS.controller, route: (ids) => `/expenses/reimbursements/${ids.batchId}?${q}`, heading: 'Reimbursement batch', ready: (page) => page.getByTestId('batch-claims'), extra: async (page) => expect(page.getByTestId('batch-journal')).toBeVisible() },
  {
    name: 'expense-balances',
    user: D7_USERS.financeManager,
    route: () => `/expenses/balances?${q}&as_at=2026-11-16`,
    heading: 'Employee expenses payable',
    ready: (page) => page.getByTestId('balances-summary'),
    extra: async (page, ids) => {
      // At 16 Nov the claim (10 Nov) is posted and not yet reimbursed (26 Nov): 2240 holds it, the sub-ledger agrees, the difference is 0.
      const { fmt, functional } = await moneyFormatter(page, entity)
      await expect(page.getByTestId('exp-balance-ledger').locator('dd')).toContainText(fmt(ids.claimTotal, functional))
      await expect(page.getByTestId('exp-balance-subledger').locator('dd')).toContainText(fmt(ids.claimTotal, functional))
      await expect(page.getByTestId('exp-balance-difference').locator('dd')).toHaveText('No difference')
      await expect(page.getByTestId('balances-agree')).toBeVisible()
      await expect(page.getByTestId('balances-rows')).toContainText(fmt(ids.claimTotal, functional))
    },
  },
  { name: 'requisitions', user: D7_USERS.requester, route: () => `/procurement/requisitions?${q}`, heading: 'Requisitions', ready: (page) => page.getByTestId('requisitions-list'), extra: async (page) => expect(page.getByTestId('req-not-commitment')).toBeVisible() },
  {
    name: 'requisition-new',
    user: D7_USERS.requester,
    route: () => `/procurement/requisitions/new?${q}`,
    heading: 'New requisition',
    ready: (page) => page.getByRole('form', { name: 'New requisition' }),
    extra: async (page) => {
      const lineOne = page.getByRole('group', { name: 'Line 1' })
      await expect(field(lineOne, 'Description')).toBeVisible()
      await expect(field(lineOne, 'Account')).toBeVisible()
      await expect(field(lineOne, 'Quantity')).toBeVisible()
      await expect(page.getByTestId('req-total')).toContainText('0.00')
      await expect(page.getByRole('button', { name: 'Save as draft', exact: true })).toBeVisible()
      await expect(page.getByRole('form', { name: 'New requisition' })).toContainText('posts nothing and is not a commitment')
    },
  },
  { name: 'requisition-converted', user: D7_USERS.procurement, route: (ids) => `/procurement/requisitions/${ids.requisitionId}?${q}`, heading: 'Requisition', ready: (page) => page.getByTestId('req-lines'), extra: async (page) => expect(page.getByTestId('req-po-link')).toBeVisible() },
  {
    name: 'draft-po',
    user: D7_USERS.procurement,
    route: (ids) => `/procurement/purchase-orders/${ids.poId}?${q}`,
    heading: /Purchase order/,
    ready: (page) => page.getByTestId('po-number'),
    extra: async (page) => {
      // The draft PO made from the converted requisition: Draft, with the requisition's line and value.
      const { fmt, functional } = await moneyFormatter(page, entity)
      await expect(statusBadge(page)).toHaveText('Draft')
      await expect(page.locator('#main')).toContainText(exp.requisition.lineDescription)
      await expect(page.locator('#main')).toContainText(fmt(Math.round((exp.requisition.quantityCenti * exp.requisition.unitPriceMinor) / 100), functional))
    },
  },
  {
    name: 'timesheet-cost-flow',
    user: D7_USERS.procurement,
    route: (ids) => `/ap/timesheets/${ids.timesheetId}?${q}#cost-flow`,
    heading: /Timesheet/,
    ready: (page) => page.getByTestId('wf-figures'),
    extra: async (page) => {
      const { fmt, functional } = await moneyFormatter(page, entity)
      const f = b.expected.figures
      await expect(page.getByTestId('wf-b-approved_hours_payable_minor')).toHaveText(fmt(f.approved_hours_payable_minor, functional))
      await expect(page.getByTestId('wf-b-disputed_value_not_posted_minor')).toHaveText(fmt(f.disputed_value_not_posted_minor, functional))
      await expect(page.getByTestId('wf-b-timesheet_status')).toHaveText(f.timesheet_status)
      await expect(page.getByTestId('wf-contingent-statement')).toContainText('IAS 37.86')
      await expect(page.getByTestId('wf-dispute-reason')).toHaveText(`Reason for the dispute: ${b.inputs.dispute_reason}`)
    },
  },
  { name: 'approvals-manager', user: D7_USERS.lineManager, route: () => `/approvals?${q}`, heading: 'Approvals', ready: (page) => page.getByTestId('approvals-total'), extra: async (page, ids) => expect(page.getByRole('link', { name: ids.pendingClaimNumber, exact: true })).toBeVisible() },
  { name: 'approvals-requisition', user: D7_USERS.financeManager, route: () => `/approvals?${q}`, heading: 'Approvals', ready: (page) => page.getByTestId('approvals-total'), extra: async (page, ids) => expect(page.getByRole('link', { name: ids.pendingRequisitionNumber, exact: true })).toBeVisible() },
]

for (const screen of SCREENS) {
  test(`d7 ${screen.name}: renders its content, no sideways scroll, no serious axe violation at this width`, async ({ page }, testInfo) => {
    const ids = await findIds(baseUrlOf(testInfo))
    await visit(page, screen.user, screen.route(ids))
    await expect(page.getByRole('heading', { level: 1 }).first()).toContainText(screen.heading)
    await expect(screen.ready(page, ids).first()).toBeVisible()
    await expect(page.getByTestId('restricted-state')).toHaveCount(0)
    await expect(page.getByRole('alert').filter({ hasText: 'Could not load' })).toHaveCount(0)
    if (screen.extra) await screen.extra(page, ids)
    await expectNoOverflow(page, screen.name)
    await expectNoSeriousAxe(page, testInfo, `d7-${screen.name}`)
    if (['payroll-run-paid', 'claim-new', 'timesheet-cost-flow', 'expense-approvals-manager', 'requisition-converted'].includes(screen.name)) await shot(page, screen.name, testInfo)
  })
}

// ---- Loading, empty and error states -----------------------------------------------------------------------------------------------------

test('d7 loading state: the payroll runs show a busy placeholder while they load, then the table', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await apiLogin(page, D7_USERS.controller)
  await page.route('**/api/v1/payroll-runs?*', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500))
    await route.continue()
  })
  await page.goto(`/payroll/runs?${q}`)
  await expect(page.locator('[aria-busy="true"]').first()).toBeVisible()
  await expectNoOverflow(page, 'loading state')
  await expectNoSeriousAxe(page, testInfo, 'd7-loading-runs')
  await expect(page.getByTestId('runs-table')).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0)
})

test('d7 empty states: no draft payroll run and no rejected claim exist, and each list says so', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, D7_USERS.controller, `/payroll/runs?${q}`)
  await page.getByLabel('Status', { exact: true }).selectOption('draft')
  await expect(page.getByText('No payroll runs', { exact: true }).first()).toBeVisible()
  await expect(page.getByTestId('runs-table')).toHaveCount(0)
  await expectNoOverflow(page, 'empty runs')
  await expectNoSeriousAxe(page, testInfo, 'd7-empty-runs')
  await visit(page, D7_USERS.claimant, `/expenses/claims?${q}`)
  await page.getByLabel('Status', { exact: true }).selectOption('rejected')
  await expect(page.getByText('No claims with this status', { exact: true })).toBeVisible()
  await expect(page.getByTestId('claims-list')).toHaveCount(0)
  await expectNoOverflow(page, 'empty claims')
  await expectNoSeriousAxe(page, testInfo, 'd7-empty-claims')
  await shot(page, 'empty-claims', testInfo)
})

test('d7 error state: a failed claims load says so and Retry recovers (no claim is shown meanwhile)', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await apiLogin(page, D7_USERS.claimant)
  let failing = true
  await page.route('**/api/v1/expense-claims?*', async (route) => {
    if (failing) await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: { code: 'internal_error', message: 'Something went wrong.' } }) })
    else await route.continue()
  })
  await page.goto(`/expenses/claims?${q}`)
  const alert = page.getByRole('alert').filter({ hasText: 'Could not load expense claims' })
  await expect(alert).toBeVisible()
  await expect(page.getByTestId('claims-list')).toHaveCount(0)
  await expectNoOverflow(page, 'error state')
  await expectNoSeriousAxe(page, testInfo, 'd7-error-claims')
  await shot(page, 'error-claims', testInfo)
  failing = false
  await alert.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByTestId('claims-list')).toBeVisible()
  await expect(alert).toHaveCount(0)
})

test('d7 error state: a failed payroll run load says so and Retry recovers (no figure is shown meanwhile)', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await apiLogin(page, D7_USERS.controller)
  let failing = true
  await page.route(new RegExp('/api/v1/payroll-runs/' + String(ids.runId) + '(\\?.*)?$'), async (route) => {
    if (failing) await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: { code: 'internal_error', message: 'Something went wrong.' } }) })
    else await route.continue()
  })
  await page.goto(`/payroll/runs/${ids.runId}?${q}`)
  const alert = page.getByRole('alert').filter({ hasText: 'Could not load payroll run' })
  await expect(alert).toBeVisible()
  await expect(page.locator('[data-testid^="pr-"]')).toHaveCount(0)
  failing = false
  await alert.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByTestId('payslip-table')).toBeVisible()
  await expect(alert).toHaveCount(0)
})

// ---- Restricted and read-only roles -------------------------------------------------------------------------------------------------------

const RESTRICTED: { name: string; user: string; route: (ids: Ids) => string }[] = [
  { name: 'runs-ap-officer', user: D7_USERS.apOfficer, route: () => `/payroll/runs?${q}` },
  { name: 'run-detail-employee', user: D7_USERS.claimant, route: (ids) => `/payroll/runs/${ids.runId}?${q}` },
  { name: 'liabilities-project-manager', user: D7_USERS.lineManager, route: () => `/payroll/liabilities?${q}` },
  { name: 'new-run-auditor', user: D7_USERS.auditor, route: () => `/payroll/runs/new?${q}` },
  { name: 'balances-employee', user: D7_USERS.claimant, route: () => `/expenses/balances?${q}` },
  { name: 'reimbursements-employee', user: D7_USERS.claimant, route: () => `/expenses/reimbursements?${q}` },
]

for (const screen of RESTRICTED) {
  test(`d7 restricted: ${screen.name} shows the restricted state and no figure`, async ({ page }, testInfo) => {
    const ids = await findIds(baseUrlOf(testInfo))
    await visit(page, screen.user, screen.route(ids))
    const restricted = page.getByTestId('restricted-state').first()
    await expect(restricted).toBeVisible()
    await expect(restricted).toContainText('is restricted')
    await expect(page.locator('[data-testid^="pr-"]')).toHaveCount(0)
    await expect(page.getByTestId('runs-table')).toHaveCount(0)
    await expectNoOverflow(page, `restricted ${screen.name}`)
    await expectNoSeriousAxe(page, testInfo, `d7-restricted-${screen.name}`)
    if (screen.name === 'runs-ap-officer') await shot(page, 'restricted-payroll', testInfo)
  })
}

test('d7 read-only: the auditor sees the paid run, the claims and the requisitions and is offered no action', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D7_USERS.auditor, `/payroll/runs/${ids.runId}?${q}`)
  await expect(page.getByTestId('payslip-table')).toBeVisible()
  await expect(page.getByRole('button', { name: /Calculate|Submit|Approve|Reject|Adopt|Post net pay/ })).toHaveCount(0)
  await visit(page, D7_USERS.auditor, `/payroll/runs?${q}`)
  await expect(page.getByRole('link', { name: 'New payroll run', exact: true })).toHaveCount(0)
  await visit(page, D7_USERS.auditor, `/expenses/claims/${ids.pendingClaimId}?${q}`)
  await expect(page.getByRole('button', { name: /Approve|Reject|Submit/ })).toHaveCount(0)
  await visit(page, D7_USERS.auditor, `/procurement/requisitions/${ids.pendingRequisitionId}?${q}`)
  await expect(page.getByRole('button', { name: /Approve|Reject|Submit|Convert/ })).toHaveCount(0)
  await expectNoSeriousAxe(page, testInfo, 'd7-auditor-readonly')
})

test('d7 restricted: the server refuses payroll to roles without the right, an employee sees only their own claims, salaries stay hidden from the project manager', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await apiLogin(page, D7_USERS.controller)
  const companies = await (await page.request.get('/api/v1/companies')).json() as { id: number; code: string }[]
  const mcuk = companies.find((company) => company.code === entity)?.id
  if (!mcuk) throw new Error('MCUK not found')
  const routes = [`/payroll-runs?company_id=${mcuk}`, `/payroll-runs/${ids.runId}`, `/payslips/${ids.runId}/${ids.employeeId}`, `/payroll-liabilities?company_id=${mcuk}`, `/employee-loans?company_id=${mcuk}`, `/payroll-runs/${ids.runId}/allocation`]
  const readRoutes: { route: string; status: number; code: string }[] = routes.map((route) =>
    route.startsWith('/payslips/') ? { route, status: 404, code: 'not_found' } : { route, status: 403, code: 'forbidden' },
  )
  for (const user of [D7_USERS.apOfficer, D7_USERS.claimant, D7_USERS.lineManager]) {
    await apiLogin(page, user)
    for (const { route, status, code } of readRoutes) {
      const response = await page.request.get(`/api/v1${route}`)
      const body = (await response.json().catch(() => ({}))) as { detail?: { code?: string } }
      expectRefusal({ status: response.status(), code: body.detail?.code ?? '' }, status, code, `GET ${route} as ${user}`)
    }
  }
  // Writes: HR prepares but holds no payroll.approve; the auditor and the others hold neither. Refusals only: every target here is the paid run, a request body that is valid so the refusal is the permission, never a validation error, and nothing can post.
  const createBody = { company_id: mcuk, pay_group: 'REFUSAL-CHECK', pay_period_start: run.pay_period_start, pay_period_end: run.pay_period_end, pay_date: run.pay_date, gl_date: run.gl_date, bank_account_code: 'BA-UK-GBP-01' }
  const writers: { user: string; approve: boolean; create: boolean }[] = [
    { user: D7_USERS.auditor, approve: true, create: true },
    { user: D7_USERS.hr, approve: true, create: false },
    { user: D7_USERS.apOfficer, approve: true, create: true },
    { user: D7_USERS.claimant, approve: true, create: true },
    { user: D7_USERS.lineManager, approve: true, create: true },
  ]
  for (const writer of writers) {
    await apiLogin(page, writer.user)
    const post = async (route: string, data?: Record<string, unknown>) => forcePost(page, route, data)
    if (writer.create) expectRefusal(await post('/payroll-runs', createBody), 403, 'forbidden', `create a run as ${writer.user}`)
    if (writer.approve) {
      expectRefusal(await post(`/payroll-runs/${ids.runId}/approve`), 403, 'forbidden', `approve as ${writer.user}`)
      expectRefusal(await post(`/payroll-runs/${ids.runId}/adopt-net-pay`, { journal_id: 1 }), 403, 'forbidden', `adopt net pay as ${writer.user}`)
      expectRefusal(await post(`/payroll-runs/${ids.runId}/pay`), 403, 'forbidden', `post net pay as ${writer.user}`)
      expectRefusal(await post(`/payroll-runs/${ids.runId}/reject`, { reason: 'Refusal check only' }), 403, 'forbidden', `reject as ${writer.user}`)
    }
  }
  // The employee reads only their own claims.
  await apiLogin(page, D7_USERS.claimant)
  const me = (await (await page.request.get('/api/v1/auth/me')).json()) as { user: { id: number } }
  const own = (await (await page.request.get(`/api/v1/expense-claims?company_id=${mcuk}`)).json()) as { items: { claimant: { id: number } | null }[]; total: number }
  expect(own.total).toBeGreaterThan(0)
  for (const item of own.items) expect(item.claimant?.id, 'an employee sees only their own claims').toBe(me.user.id)
  // The project manager lists employees without pay.
  await apiLogin(page, D7_USERS.lineManager)
  const list = (await (await page.request.get(`/api/v1/employees?company_id=${mcuk}&limit=20`)).json()) as { pay_visible: boolean; items: { annual_salary_minor: number | null }[] }
  expect(list.pay_visible).toBe(false)
  for (const item of list.items) expect(item.annual_salary_minor, 'no salary for the project manager').toBeNull()
})

// ---- Keyboard and touch -----------------------------------------------------------------------------------------------------------------------

test('d7 keyboard: the claim form and the requisition form are operable with Tab and show focus', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, D7_USERS.claimant, `/expenses/claims/new?${q}`)
  const claimControls = [field(page, 'Purpose of the claim'), page.getByRole('group', { name: 'Line 1' }).getByLabel('Category (required)', { exact: true }), page.getByRole('button', { name: 'Add a line', exact: true }), page.getByRole('button', { name: 'Save as draft', exact: true }), page.getByRole('button', { name: 'Save and submit for approval', exact: true })]
  for (const [index, control] of claimControls.entries()) {
    await expect(control, `claim control ${index + 1} exists`).toBeVisible()
    await tabTo(page, control, 200)
    await expectVisibleFocus(control, `claim control ${index + 1}`)
  }
  await visit(page, D7_USERS.requester, `/procurement/requisitions/new?${q}`)
  const reqControls = [field(page, 'Needed by', false), field(page.getByRole('group', { name: 'Line 1' }), 'Description'), page.getByRole('button', { name: 'Save as draft', exact: true })]
  for (const [index, control] of reqControls.entries()) {
    await expect(control).toBeVisible()
    await tabTo(page, control, 200)
    await expectVisibleFocus(control, `requisition control ${index + 1}`)
  }
})

test('d7 keyboard: the manager approval queue and the cost-flow toggle are reachable with Tab; approval is usable at this width and can be cancelled', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D7_USERS.lineManager, `/expenses/approvals?${q}`)
  const approve = page.getByRole('button', { name: `Approve ${ids.pendingClaimNumber}`, exact: true })
  await expect(approve).toBeVisible()
  await tabTo(page, approve, 250)
  await expectVisibleFocus(approve, 'Approve in the manager queue')
  if (isMobile(testInfo)) await expectTouchHeight(approve, 'Approve in the manager queue')
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: `Approve ${ids.pendingClaimNumber} as manager?` })
  await expect(dialog).toBeVisible()
  await expectNoSeriousAxe(page, testInfo, 'd7-approve-dialog')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await visit(page, D7_USERS.procurement, `/ap/timesheets/${ids.timesheetId}?${q}`)
  const toggle = page.getByRole('button', { name: /cost flow/i })
  await tabTo(page, toggle, 250)
  await expectVisibleFocus(toggle, 'cost flow toggle')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('wf-figures')).toBeVisible()
  await expectNoOverflow(page, 'cost flow opened')
})

test('d7 touch targets: the main actions of the claim form are at least 44px tall at 390 px', async ({ page }, testInfo) => {
  test.skip(!isMobile(testInfo), 'Touch targets are checked on the phone width')
  await findIds(baseUrlOf(testInfo))
  await visit(page, D7_USERS.claimant, `/expenses/claims/new?${q}`)
  await expectTouchHeight(page.getByRole('button', { name: 'Add a line', exact: true }), 'Add a line')
  await expectTouchHeight(page.getByRole('button', { name: 'Save as draft', exact: true }), 'Save as draft')
  await expectTouchHeight(page.getByRole('button', { name: 'Save and submit for approval', exact: true }), 'Save and submit')
})
