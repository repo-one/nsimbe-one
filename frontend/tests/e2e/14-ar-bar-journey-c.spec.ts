import { expect, test } from '@playwright/test'
import {
  D3_USERS,
  addDaysIso,
  decide,
  detailValue,
  expectGlJournal,
  expectResult,
  field,
  forcePost,
  idFromUrl,
  inputAmount,
  moneyFormatter,
  openFromApprovals,
  requireDay2JourneyFirst,
  shownDate,
  signInAs,
  statusBadge,
  switchUser,
} from './support/d3'
import { evidenceShot, expectNoSeriousAxe, settled } from './support/helpers'
import { journalOf, loadScenarioC } from './support/scenarios'

/**
 * Bar scenario C (customer invoice, retention, receipt), end to end in the real UI. Every figure and identifier is read
 * from scenario-C.yaml. Not asserted (Day 4/6): bank_ref dimensions and retention releases. Runs once per run, in
 * desktop-1920, after 10-gl-bar-journey (see requireDay2JourneyFirst).
 */
const bar = loadScenarioC()
const entity = bar.entity
const { customer, project, invoice, retention, payment_terms: terms, receipt } = bar.inputs
const figures = bar.expected.figures
const [invoiceJournal, receiptJournal] = [journalOf(bar.expected.journals, 'C-J1'), journalOf(bar.expected.journals, 'C-J2')]
const retentionLine = invoiceJournal.lines.find((line) => line.account.startsWith('111'))
const debtorLine = invoiceJournal.lines[0]
if (!retentionLine || !debtorLine) throw new Error('The bar has no C-J1 retention or debtor line')

/** The ageing date is named by the bar's own figure: retention_held_2026_10_31_minor. */
const ageingDate = ((): string => {
  const key = Object.keys(figures).find((name) => /^retention_held_\d{4}_\d{2}_\d{2}_minor$/.test(name))
  const match = key ? /(\d{4})_(\d{2})_(\d{2})/.exec(key) : null
  if (!match) throw new Error('The bar has no retention_held_<date>_minor figure')
  return `${match[1]}-${match[2]}-${match[3]}`
})()
/** A date before the receipt and before the due date: the invoice is open and not yet due. */
const beforeReceipt = addDaysIso(receipt.date, -1)

test('bar C: customer invoice with retention, approval, receipt allocated to the invoice, debtor ageing', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'Bar journeys run once per run, in the desktop-1920 project (the database is shared by all projects)')
  test.setTimeout(420_000)
  const shot = (name: string) => evidenceShot(page, `d3-c-${name}`)
  let fmt: (minor: number, code: string) => string = () => ''
  let functional = ''
  const as = async (username: string) => {
    await switchUser(page, username)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
  }
  const gbp = (minor: number) => fmt(minor, functional)
  let invoiceId = 0
  let receiptId = 0
  let receiptNumber = ''

  await test.step('ordering guard: the Day 2 bar journey ran first', async () => {
    await signInAs(page, D3_USERS.financeManager)
    await requireDay2JourneyFirst(page, entity, false)
  })

  await test.step('emma.whitfield prepares the invoice: the preview shows retention and the amount due', async () => {
    await as(D3_USERS.arOfficer)
    await page.goto(`/ar/invoices/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New customer invoice' })).toBeVisible()
    await settled(page)
    const header = page.getByRole('region', { name: 'Invoice', exact: true })
    await field(header, 'Customer').selectOption(customer.code)
    await field(header, 'Invoice number', false).fill(invoice.id)
    await field(header, 'Invoice date').fill(invoice.gl_date)
    await field(header, 'Contract reference', false).fill(project.contract)
    await field(header, 'Description', false).fill(invoice.description)
    const line = page.getByRole('group', { name: 'Line 1' })
    await field(line, 'Description').fill(invoice.description)
    await field(line, 'Project').selectOption(project.code)
    await field(line, 'Amount').fill(inputAmount(invoice.gross_value_minor))
    await field(page, 'Retention (%)').fill(retention.rate_pct)
    await field(header, 'Project').selectOption(project.code)
    await expect(page.getByTestId('preview-gross')).toHaveText(gbp(figures.amount_invoiced_gross_minor))
    await expect(page.getByTestId('preview-retention')).toHaveText(gbp(figures.retention_5pct_minor))
    await expect(page.getByTestId('preview-amount-due')).toHaveText(gbp(figures.amount_due_inv_uk_1195_minor))
    await shot('01-invoice-form-retention-preview')
    await expectNoSeriousAxe(page, testInfo, 'd3-c-invoice-form')

    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/ar\/invoices\/\d+/)
    invoiceId = idFromUrl(page, 'invoices')
    await expect(page.getByTestId('invoice-number')).toHaveText(invoice.id)
    await expect(statusBadge(page)).toHaveText('Draft')
    await expect(page.getByTestId('gross')).toHaveText(gbp(figures.amount_invoiced_gross_minor))
    await expect(page.getByTestId('retention')).toHaveText(gbp(figures.retention_5pct_minor))
    await expect(page.getByTestId('amount-due')).toHaveText(gbp(figures.amount_due_inv_uk_1195_minor))
    await expect(page.getByTestId('due-date')).toHaveText(shownDate(terms.due_date))
    await expect(detailValue(page, 'Contract reference')).toHaveText(project.contract)
    await expect(detailValue(page, 'Invoice date')).toHaveText(shownDate(invoice.gl_date))
    await expect(page.getByText(`Retention (${retention.rate_pct}%)`)).toBeVisible()
    await decide(page, 'Submit for approval', `Submit invoice ${invoice.id} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    await expect(page.getByText('You prepared this invoice; another approver must approve it.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    expect((await forcePost(page, `/customer-invoices/${invoiceId}/approve`)).status).toBe(403)
    await page.reload()
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    await shot('02-invoice-submitted-sod')
  })

  await test.step('james.holloway approves the invoice; C-J1 is posted with retention held separately in 1110', async () => {
    await as(D3_USERS.financeManager)
    await openFromApprovals(page, entity, invoice.id)
    await decide(page, 'Approve', `Approve invoice ${invoice.id}?`, 'Approve and post')
    await expect(statusBadge(page)).toHaveText('Approved')
    await expectResult(page, 'approved and posted')
    await expect(page.getByTestId('retention-held')).toHaveText(gbp(figures.retention_5pct_minor))
    await expect(page.getByTestId('outstanding')).toHaveText(gbp(figures.amount_due_inv_uk_1195_minor))
    await shot('03-invoice-approved')
    await page.locator('a[href*="/gl/journals/"]').first().click()
    await expectGlJournal(page, invoiceJournal, { fmt, functional, sourceNumber: invoice.id })
    await shot('04-journal-c-j1')
    await expectNoSeriousAxe(page, testInfo, 'd3-c-journal-c-j1')
  })

  await test.step('emma.whitfield records the receipt with the payer reference and allocates it to the invoice', async () => {
    await as(D3_USERS.arOfficer)
    await page.goto(`/ar/receipts/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'Record a customer receipt' })).toBeVisible()
    await settled(page)
    await field(page, 'Customer').selectOption(customer.code)
    await field(page, 'Receipt date').fill(receipt.date)
    await field(page, `Amount received (${functional})`).fill(inputAmount(figures.receipt_2026_10_30_minor))
    await field(page, 'Payer reference').fill(receipt.customer_reference)
    const open = page.getByRole('region', { name: 'Open invoices to allocate to' })
    await expect(open.locator('tbody tr')).toHaveCount(1)
    await expect(open).toContainText(invoice.id)
    await expect(open).toContainText(gbp(figures.amount_due_inv_uk_1195_minor))
    await expect(page.getByTestId('unallocated')).toHaveText(gbp(figures.receipt_2026_10_30_minor))
    await expect(page.getByTestId('allocation-state')).toContainText('Not fully allocated')
    await page.getByRole('button', { name: `Allocate in full for ${invoice.id}`, exact: true }).click()
    await expect(page.getByTestId('allocated')).toHaveText(gbp(figures.receipt_2026_10_30_minor))
    await expect(page.getByTestId('unallocated')).toHaveText(gbp(0))
    await expect(page.getByTestId('allocation-state')).toHaveText('Fully allocated.')
    await shot('05-receipt-form-allocated')
    await expectNoSeriousAxe(page, testInfo, 'd3-c-receipt-form')
    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/ar\/receipts\/\d+/)
    receiptId = idFromUrl(page, 'receipts')
    receiptNumber = (await page.getByTestId('receipt-number').innerText()).trim()
    await expect(statusBadge(page)).toHaveText('Draft')
    await expect(detailValue(page, 'Payer reference')).toHaveText(receipt.customer_reference)
    await expect(page.getByTestId('receipt-amount')).toHaveText(gbp(figures.receipt_2026_10_30_minor))
    await expect(page.locator('div[role="region"][aria-label="Allocations"]').locator('tbody tr')).toHaveCount(1)
    await expect(page.locator('div[role="region"][aria-label="Allocations"]')).toContainText(invoice.id)
    await decide(page, 'Submit for approval', `Submit receipt ${receiptNumber} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    await expect(page.getByText('You recorded this receipt; another approver must approve it.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    expect((await forcePost(page, `/customer-receipts/${receiptId}/approve`)).status).toBe(403)
    await shot('06-receipt-submitted-sod')
  })

  await test.step('richard.ashworth approves the receipt; C-J2 is posted and references the invoice', async () => {
    await as(D3_USERS.financialController)
    await openFromApprovals(page, entity, receiptNumber)
    await decide(page, 'Approve', `Approve receipt ${receiptNumber}?`, 'Approve and post')
    await expect(statusBadge(page)).toHaveText('Approved')
    await expectResult(page, 'approved and posted')
    await shot('07-receipt-approved')
    await page.locator('a[href*="/gl/journals/"]').first().click()
    await expectGlJournal(page, receiptJournal, { fmt, functional, sourceNumber: receiptNumber })
    await shot('08-journal-c-j2')
  })

  await test.step('outstanding is 0 on the invoice, the customer shows the retention held, ledger 1100 is clear and 1110 holds the retention', async () => {
    await page.goto(`/ar/invoices/${invoiceId}?entity=${entity}`)
    await expect(page.getByTestId('received')).toHaveText(gbp(figures.receipt_2026_10_30_minor))
    await expect(page.getByTestId('outstanding')).toHaveText(gbp(figures.trade_debtor_inv_uk_1195_after_receipt_minor))
    await expect(page.getByTestId('retention-held')).toHaveText(gbp(figures.retention_held_2026_10_31_minor))
    const receipts = page.locator('div[role="region"][aria-label="Receipts"]')
    await expect(receipts).toContainText(receiptNumber)
    await expect(receipts).toContainText(shownDate(receipt.date))
    await shot('09-invoice-settled')

    await detailValue(page, 'Customer').getByRole('link').click()
    const balance = page.locator('div[role="region"][aria-label="Outstanding by currency"]')
    await expect(balance.locator('tbody tr')).toHaveCount(1)
    await expect(balance.locator('tbody tr td').nth(0)).toHaveText(gbp(figures.trade_debtor_inv_uk_1195_after_receipt_minor))
    await expect(balance.locator('tbody tr td').nth(2)).toHaveText(gbp(figures.retention_held_2026_10_31_minor))
    await shot('10-customer-retention-held')

    for (const account of [debtorLine.account, retentionLine.account]) {
      await page.goto(`/gl/ledger?entity=${entity}&account=${account}&to=${ageingDate}`)
      await expect(page.getByRole('heading', { level: 2, name: new RegExp(account) })).toBeVisible()
    }
    const closing = page.locator('dt', { hasText: 'Closing balance' }).locator('xpath=following-sibling::dd[1]')
    await expect(closing).toContainText(gbp(figures.retention_held_2026_10_31_minor)) // 1110 (the last page opened)
    await page.goto(`/gl/ledger?entity=${entity}&account=${debtorLine.account}&to=${ageingDate}`)
    await expect(closing).toHaveText(gbp(figures.trade_debtor_inv_uk_1195_after_receipt_minor))
    await shot('11-ledger-1100')
  })

  await test.step(`debtor ageing as at ${ageingDate} shows the retention held for the customer, not aged`, async () => {
    await page.goto(`/ar/ageing?entity=${entity}&as_at=${ageingDate}`)
    await expect(page.getByRole('heading', { level: 1, name: 'Debtor ageing' })).toBeVisible()
    await settled(page)
    const row = page.getByTestId(`ageing-customer-${customer.code}`)
    await expect(row).toBeVisible()
    await expect(row.getByTestId('customer-retention')).toHaveText(gbp(figures.retention_held_2026_10_31_minor))
    await expect(page.getByTestId('total-retention')).toHaveText(gbp(figures.retention_held_2026_10_31_minor))
    await expect(page.getByText('Retention held (not aged', { exact: false }).first()).toBeVisible()
    await expect(page.getByTestId('retention-note')).toBeVisible()
    await shot('12-ageing-after-receipt')
    await expectNoSeriousAxe(page, testInfo, 'd3-c-ageing-after-receipt')
  })

  await test.step(`debtor ageing as at ${beforeReceipt} (before the receipt) shows the amount due not yet due`, async () => {
    await page.goto(`/ar/ageing?entity=${entity}&as_at=${beforeReceipt}`)
    await expect(page.getByRole('heading', { level: 1, name: 'Debtor ageing' })).toBeVisible()
    await settled(page)
    const block = page.getByTestId(`ageing-customer-${customer.code}`)
    const invoiceRow = block.locator('tr').filter({ has: page.getByRole('link', { name: invoice.id, exact: true }) })
    await expect(invoiceRow).toHaveCount(1)
    await expect(invoiceRow.locator('td[data-bucket="not_due"]')).toHaveText(gbp(figures.amount_due_inv_uk_1195_minor))
    await expect(invoiceRow.locator('td[data-bucket="1_30"]')).toHaveText('-')
    await expect(invoiceRow).toContainText(shownDate(terms.due_date))
    await expect(block.getByTestId('customer-retention')).toHaveText(gbp(figures.retention_held_2026_10_31_minor))
    await shot('13-ageing-before-receipt')
  })
})
