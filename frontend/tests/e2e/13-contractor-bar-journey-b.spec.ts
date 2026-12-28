import { expect, test, type Page } from '@playwright/test'
import {
  D3_USERS,
  addDaysIso,
  companyId,
  decide,
  detailValue,
  expectGlJournal,
  expectNoOverflow,
  expectResult,
  field,
  forcePost,
  hoursText,
  idFromUrl,
  moneyFormatter,
  openFromApprovals,
  requireDay2JourneyFirst,
  shownDate,
  signInAs,
  statusBadge,
  switchUser,
} from './support/d3'
import { apiGet, evidenceShot, expectNoSeriousAxe, settled, signOut } from './support/helpers'
import { settlementBank } from './support/d4'
import { journalOf, loadScenarioB } from './support/scenarios'

/**
 * Bar scenario B (contractor dispute), end to end in the real UI: timesheet of 160.00 hours, 140.00 approved and
 * 20.00 disputed with the bar's reason by the named approver on a 390 px wide page, self-bill for the approved hours
 * only, payment, and nothing in the ledger for the disputed hours. Every figure and identifier is read from
 * scenario-B.yaml. Runs once per run, in desktop-1920, after 10-gl-bar-journey (see requireDay2JourneyFirst).
 */
const bar = loadScenarioB()
const entity = bar.entity
const { timesheet, assignment, hours_submitted: hoursSubmitted, hours_approved: hoursApproved, hours_disputed: hoursDisputed } = bar.inputs
const { payable_document: selfBill, payment, dispute_reason: disputeReason, contractor, rate } = bar.inputs
const figures = bar.expected.figures
const [selfBillJournal, paymentJournal] = [journalOf(bar.expected.journals, 'B-J1'), journalOf(bar.expected.journals, 'B-J2')]
const costLine = selfBillJournal.lines[0]
const liabilityLine = selfBillJournal.lines.find((line) => line.side === 'Cr')
if (!costLine || !liabilityLine) throw new Error('The bar has no B-J1 lines')

/** The first day of each weekly line: the period start and every 7 days after it, one per week of the bar. */
const weekStarts = Array.from({ length: timesheet.weeks }, (_, index) => addDaysIso(timesheet.period_start, index * 7))
/** The disputed week is the one the bar's dispute reason names ("... in week of 2026-10-12 ..."). */
const disputedWeek = /week of (\d{4}-\d{2}-\d{2})/.exec(disputeReason)?.[1]
if (!disputedWeek || !weekStarts.includes(disputedWeek)) throw new Error(`The dispute reason names no week of the timesheet: ${disputeReason}`)
const hoursPerWeek = hoursSubmitted / timesheet.weeks
const approvedInDisputedWeek = hoursPerWeek - hoursDisputed

const VIEWPORTS = [
  { width: 1920, height: 1080 },
  { width: 1440, height: 900 },
  { width: 768, height: 1024 },
  { width: 390, height: 844 },
]

async function fillBatch(page: Page, due: string): Promise<void> {
  await field(page, 'Payment date').fill(payment.date)
  await field(page, 'Due by').fill(due)
  await page.getByRole('button', { name: 'Show proposal', exact: true }).click()
}

test('bar B: timesheet, partial approval on a phone, self-bill, payment; the disputed hours never reach the ledger', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'Bar journeys run once per run, in the desktop-1920 project (the database is shared by all projects)')
  test.setTimeout(420_000)
  const shot = (name: string) => evidenceShot(page, `d3-b-${name}`)
  let fmt: (minor: number, code: string) => string = () => ''
  let functional = ''
  const as = async (username: string) => {
    await switchUser(page, username)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
  }
  const currency = rate.currency
  let timesheetId = 0
  let invoiceId = 0
  let batchId = 0
  let batchNumber = ''

  await test.step('ordering guard: the Day 2 bar journey ran first', async () => {
    await signInAs(page, D3_USERS.financeManager)
    await requireDay2JourneyFirst(page, entity, false)
  })

  await test.step('hannah.doyle records the timesheet: 4 weekly lines from the bar', async () => {
    await as(D3_USERS.poPreparer)
    await page.goto(`/ap/timesheets/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'Record timesheet' })).toBeVisible()
    await settled(page)
    const option = page.locator('option', { hasText: assignment.id })
    await expect(option).toHaveCount(1)
    await field(page, 'Assignment').selectOption(await option.getAttribute('value'))
    const terms = page.getByTestId('assignment-summary')
    await expect(terms).toContainText(fmt(rate.hourly_rate_minor, currency))
    await expect(terms).toContainText(shownDate(assignment.start_date))
    await expect(terms).toContainText(shownDate(assignment.end_date))
    await expect(option).toContainText(bar.inputs.contractor.name)
    await field(page, 'Period start').fill(timesheet.period_start)
    await field(page, 'Period end').fill(timesheet.period_end)
    await field(page, 'Date submitted by the contractor').fill(timesheet.submitted_date)
    await field(page, 'Timesheet number', false).fill(timesheet.id)
    for (let week = 1; week < timesheet.weeks; week += 1) await page.getByRole('button', { name: 'Add a week', exact: true }).click()
    const weekGroups = page.getByRole('group', { name: /^Week \d+$/ })
    await expect(weekGroups).toHaveCount(timesheet.weeks)
    for (const [index, weekStart] of weekStarts.entries()) {
      await field(weekGroups.nth(index), 'First day of the week').fill(weekStart)
      await field(weekGroups.nth(index), 'Hours submitted').fill(hoursText(hoursPerWeek))
    }
    await expect(page.getByTestId('timesheet-total')).toContainText(hoursText(hoursSubmitted))
    await expect(page.getByTestId('timesheet-total')).toContainText(fmt(figures.submitted_value_not_posted_minor, currency))
    await shot('01-timesheet-form')
    await page.getByRole('button', { name: 'Record timesheet', exact: true }).click()
    await expect(page).toHaveURL(/\/ap\/timesheets\/\d+/)
    timesheetId = idFromUrl(page, 'timesheets')
    await expect(page.getByTestId('timesheet-number')).toHaveText(timesheet.id)
    await expect(statusBadge(page)).toHaveText('Submitted')
    await expect(page.getByRole('region', { name: 'Weekly lines' }).locator('tbody tr')).toHaveCount(timesheet.weeks)
    await expect(page.getByTestId('value-submitted')).toHaveText(fmt(figures.submitted_value_not_posted_minor, currency))
    await expect(page.getByText(`You recorded this timesheet; `)).toContainText('the named approver, must approve it')
    await expect(page.getByRole('button', { name: /Approve timesheet/ })).toHaveCount(0)
    await shot('02-timesheet-recorded')
  })

  await test.step('SoD: the recorder cannot approve; the API refuses it', async () => {
    const sheet = await apiGet<{ lines: { id: number; hours: string }[] }>(page, `/timesheets/${timesheetId}`)
    const forced = await forcePost(page, `/timesheets/${timesheetId}/approve`, { lines: sheet.lines.map((line) => ({ line_id: line.id, hours_approved: line.hours })) })
    expect(forced.status).toBe(403)
    await page.reload()
    await expect(statusBadge(page)).toHaveText('Submitted')
  })

  await test.step(`michael.brennan approves ${hoursText(hoursApproved)} of ${hoursText(hoursSubmitted)} hours on a 390 px page and disputes the rest with the bar reason`, async () => {
    await signOut(page)
    await expect(page).toHaveURL(/\/login/)
    await page.setViewportSize({ width: 390, height: 844 })
    await signInAs(page, D3_USERS.projectManager)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    await openFromApprovals(page, entity, timesheet.id)
    await expect(page.getByTestId('timesheet-number')).toHaveText(timesheet.id)
    const approvalForm = page.getByRole('form', { name: 'Approve timesheet' })
    await expect(approvalForm).toBeVisible()
    await settled(page)

    // The approval page has no sideways scroll and no serious axe violation at the four widths; the decision itself is made at 390.
    for (const size of VIEWPORTS) {
      await page.setViewportSize(size)
      await expect(approvalForm).toBeVisible()
      await expectNoOverflow(page, `timesheet approval at ${size.width}`)
      await expectNoSeriousAxe(page, testInfo, `d3-b-timesheet-approval-${size.width}`)
    }
    await page.setViewportSize({ width: 390, height: 844 })
    await expectNoOverflow(page, 'timesheet approval at 390')

    for (const weekStart of weekStarts) {
      const week = page.getByTestId(`week-${weekStart}`)
      await expect(week).toBeVisible()
      if (weekStart === disputedWeek) await field(week, 'Approved hours').fill(hoursText(approvedInDisputedWeek))
    }
    await expect(page.getByTestId(`disputed-${disputedWeek}`)).toHaveText(`${hoursText(hoursDisputed)} h`)
    await expect(page.getByTestId('sum-submitted')).toHaveText(`${hoursText(hoursSubmitted)} h`)
    await expect(page.getByTestId('sum-approved')).toHaveText(`${hoursText(hoursApproved)} h`)
    await expect(page.getByTestId('sum-disputed')).toHaveText(`${hoursText(hoursDisputed)} h`)
    await expect(page.getByTestId('sum-payable')).toHaveText(fmt(figures.approved_hours_payable_minor, currency))
    await expect(page.getByTestId('sum-disputed-value')).toContainText(fmt(figures.disputed_value_not_posted_minor, currency))
    await expect(page.getByTestId('sum-disputed-value')).toContainText('Not payable')
    await field(page, 'Dispute reason').fill(disputeReason)
    await shot('03-timesheet-approval-mobile-390')

    await page.getByRole('button', { name: 'Approve timesheet', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: `Approve ${hoursText(hoursApproved)} of ${hoursText(hoursSubmitted)} hours?` })
    await expect(dialog).toBeVisible()
    await expect(dialog).toContainText(fmt(figures.approved_hours_payable_minor, currency))
    await expect(dialog).toContainText(disputeReason)
    await shot('04-timesheet-approve-dialog-mobile-390')
    await dialog.getByRole('button', { name: 'Approve timesheet', exact: true }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expectResult(page, `partly approved: ${hoursText(hoursApproved)} hours payable, ${hoursText(hoursDisputed)} hours disputed`)

    await expect(statusBadge(page)).toHaveText('Partly approved')
    await expect(page.getByTestId('hours-approved')).toHaveText(`${hoursText(hoursApproved)} h`)
    await expect(page.getByTestId('hours-disputed')).toHaveText(`${hoursText(hoursDisputed)} h`)
    await expect(page.getByTestId('value-submitted')).toHaveText(fmt(figures.submitted_value_not_posted_minor, currency))
    await expect(page.getByTestId('value-payable')).toHaveText(fmt(figures.approved_hours_payable_minor, currency))
    await expect(page.getByTestId('value-disputed')).toContainText(fmt(figures.disputed_value_not_posted_minor, currency))
    await expect(page.getByTestId('dispute-reason')).toHaveText(disputeReason)
    const disputedRow = page.getByRole('region', { name: 'Weekly lines' }).locator('tbody tr').filter({ has: page.getByText(shownDate(disputedWeek)) })
    await expect(disputedRow.locator('td').nth(2)).toHaveText(hoursText(hoursDisputed))
    await shot('05-timesheet-partly-approved-mobile-390')
    await expectNoSeriousAxe(page, testInfo, 'd3-b-timesheet-decided-390')
    await page.setViewportSize({ width: 1920, height: 1080 })
  })

  await test.step('sophie.hartley creates the self-billed invoice for the approved hours only', async () => {
    await as(D3_USERS.apOfficer)
    await page.goto(`/ap/timesheets/${timesheetId}?entity=${entity}`)
    await expect(page.getByTestId('timesheet-number')).toHaveText(timesheet.id)
    await page.getByRole('button', { name: 'Create self-billed invoice', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: `Create the self-billed invoice for ${timesheet.id}?` })
    await expect(dialog).toBeVisible()
    await expect(dialog).toContainText(`${hoursText(hoursApproved)} approved hours only`)
    await field(dialog, 'Invoice date').fill(selfBill.date)
    await dialog.getByRole('button', { name: 'Create invoice', exact: true }).click()
    await expect(page).toHaveURL(/\/ap\/invoices\/\d+/)
    invoiceId = idFromUrl(page, 'invoices')
    await expect(page.getByTestId('invoice-number')).toHaveText(selfBill.id)
    await expect(statusBadge(page)).toHaveText('Draft')
    await expect(detailValue(page, 'Type')).toHaveText('Self-billed')
    await expect(detailValue(page, 'Invoice date')).toHaveText(shownDate(selfBill.date))
    await expect(detailValue(page, 'Total')).toHaveText(fmt(figures.approved_hours_payable_minor, currency))
    await expect(page.getByText('Only approved hours are billed; disputed hours are not payable.')).toBeVisible()
    await shot('06-self-bill-draft')
    await decide(page, 'Submit for approval', `Submit invoice ${selfBill.id} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    await expect(page.getByText('You prepared this invoice; another approver must approve it.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    expect((await forcePost(page, `/supplier-invoices/${invoiceId}/approve`)).status).toBe(403)
    await shot('07-self-bill-submitted-sod')
  })

  await test.step('james.holloway approves the self-bill; B-J1 is posted with the approved value only', async () => {
    await as(D3_USERS.financeManager)
    await openFromApprovals(page, entity, selfBill.id)
    await decide(page, 'Approve', `Approve invoice ${selfBill.id}?`, 'Approve and post')
    await expect(statusBadge(page)).toHaveText('Approved')
    await page.locator('a[href*="/gl/journals/"]').first().click()
    await expectGlJournal(page, selfBillJournal, { fmt, functional, sourceNumber: selfBill.id })
    await shot('08-journal-b-j1')
    await expectNoSeriousAxe(page, testInfo, 'd3-b-journal-b-j1')
  })

  await test.step('sophie.hartley creates the payment batch with the bar payment number', async () => {
    await as(D3_USERS.apOfficer)
    await page.goto(`/ap/payment-batches/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New payment batch' })).toBeVisible()
    await settled(page)
    await fillBatch(page, addDaysIso(payment.date, 60))
    const documents = page.getByRole('region', { name: `Documents of ${contractor.code}` })
    await expect(documents.locator('tbody tr')).toHaveCount(1)
    await expect(documents).toContainText(selfBill.id)
    await expect(page.getByTestId(`preview-${contractor.code}`)).toContainText(fmt(figures.amount_paid_minor, currency))
    await field(page, 'Payment number', false).fill(payment.id)
    await shot('09-batch-proposal')
    await page.getByRole('button', { name: 'Create batch', exact: true }).click()
    await expect(page).toHaveURL(/\/ap\/payment-batches\/\d+/)
    batchId = idFromUrl(page, 'payment-batches')
    batchNumber = (await page.getByTestId('batch-number').innerText()).trim()
    await expect(page.getByTestId(`payment-${payment.id}`)).toContainText(fmt(figures.amount_paid_minor, currency))
    await decide(page, 'Submit for approval', `Submit batch ${batchNumber} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    expect((await forcePost(page, `/payment-batches/${batchId}/approve`)).status).toBe(403)
  })

  await test.step('richard.ashworth approves, harriet.lowe releases; B-J2 is posted', async () => {
    await as(D3_USERS.financialController)
    await openFromApprovals(page, entity, batchNumber)
    await decide(page, 'Approve', `Approve batch ${batchNumber}?`, 'Approve batch')
    await expect(statusBadge(page)).toHaveText('Approved')
    await expect(page.getByRole('button', { name: 'Release payments', exact: true })).toHaveCount(0)
    expect((await forcePost(page, `/payment-batches/${batchId}/release`)).status).toBe(403)

    await as(D3_USERS.treasury)
    await openFromApprovals(page, entity, batchNumber)
    await decide(page, 'Release payments', `Release batch ${batchNumber}?`, `Release ${fmt(figures.amount_paid_minor, functional)} from ${settlementBank(payment.from_account)}`)
    await expect(statusBadge(page)).toHaveText('Released')
    await expect(detailValue(page, 'Payment date')).toHaveText(shownDate(payment.date))
    await expect(detailValue(page, 'Total realised FX')).toHaveText('No exchange difference')
    await shot('10-batch-released')
    await page.getByTestId(`payment-${payment.id}`).locator('a[href*="/gl/journals/"]').first().click()
    await expectGlJournal(page, paymentJournal, { fmt, functional, sourceNumber: payment.id })
    await shot('11-journal-b-j2')
  })

  await test.step('after payment: contractor balance 0, ledger 5200 for LCT equals the approved payable, nothing for the disputed hours', async () => {
    // The Treasury Analyst has no contractors.read; the Financial Controller reads the contractor and the ledger.
    await as(D3_USERS.financialController)
    await page.goto(`/ap/invoices/${invoiceId}?entity=${entity}`)
    await expect(detailValue(page, 'Open amount')).toHaveText(fmt(figures.contractor_balance_after_payment_minor, currency))
    await expect(detailValue(page, 'Payment status')).toHaveText('Paid')
    await detailValue(page, 'Contractor').getByRole('link').click()
    await expect(page.getByText('Nothing is owed to this contractor.')).toBeVisible()
    await shot('12-contractor-balance-zero')

    await page.goto(`/gl/ledger?entity=${entity}&account=${costLine.account}&to=${paymentJournal.gl_date}`)
    await expect(page.getByRole('heading', { level: 2, name: new RegExp(costLine.account) })).toBeVisible()
    const ledger = page.getByRole('region', { name: `Ledger entries for ${costLine.account}` })
    const rows = ledger.locator('tbody tr')
    await expect(rows).toHaveCount(1)
    await expect(rows.first().locator('td').nth(3)).toHaveText(costLine.dimensions.project ?? '')
    await expect(rows.first().locator('td').nth(6)).toHaveText(fmt(figures.project_lct_subcontractor_cost_minor, functional))
    await expect(ledger.locator('tfoot td').nth(0)).toHaveText(fmt(figures.approved_hours_payable_minor, functional))
    await expect(ledger).not.toContainText(fmt(figures.disputed_value_not_posted_minor, functional))
    await expect(ledger).not.toContainText(fmt(figures.submitted_value_not_posted_minor, functional))
    await shot('13-ledger-5200')

    // No journal anywhere in the entity carries the disputed value or the submitted value.
    const journals = await apiGet<{ total_debit_minor: number }[]>(page, `/journals?company_id=${await companyId(page, entity)}`)
    for (const forbidden of [figures.disputed_value_not_posted_minor, figures.submitted_value_not_posted_minor]) {
      expect(journals.filter((journal) => journal.total_debit_minor === forbidden)).toHaveLength(0)
    }

    // The contractor's 2100 entries (counterparty from the bar) net to the bar balance.
    await page.goto(`/gl/ledger?entity=${entity}&account=${liabilityLine.account}`)
    const entries = await apiGet<{ entries: { counterparty_code: string | null; debit_minor: number; credit_minor: number }[] }>(
      page,
      `/ledger?company_id=${await companyId(page, entity)}&account_code=${liabilityLine.account}`,
    )
    const own = entries.entries.filter((entry) => entry.counterparty_code === contractor.code)
    expect(own).toHaveLength(2)
    expect(own.reduce((sum, entry) => sum + entry.credit_minor - entry.debit_minor, 0)).toBe(figures.contractor_balance_after_payment_minor)
  })
})
