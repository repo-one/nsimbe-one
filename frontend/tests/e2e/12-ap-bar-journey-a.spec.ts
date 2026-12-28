import { expect, test, type Page } from '@playwright/test'
import {
  D3_USERS,
  addDaysIso,
  companyId,
  decide,
  detailValue,
  expectGlJournal,
  expectResult,
  field,
  forcePost,
  fxSentence,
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
import { settlementBank } from './support/d4'
import { apiGet, evidenceShot, expectNoSeriousAxe, settled } from './support/helpers'
import { journalOf, loadScenarioA } from './support/scenarios'

/**
 * Bar scenario A (supplier to payment), end to end in the real UI, one actor per step as logged in as themselves
 * (docs/architecture/day-03-plan.md, "Demo actors (MCUK)"). Every figure and identifier is read from scenario-A.yaml
 * (converted to JSON by global setup); nothing bar-specific is typed here.
 *
 * Runs ONCE per run, in the desktop-1920 project, AFTER 10-gl-bar-journey (file-name order, one worker): the journeys
 * post October 2026 journals into the shared database and the Day 2 journey asserts the MCUK ledger from empty.
 * requireDay2JourneyFirst fails loudly when that order is not what happened.
 */
const bar = loadScenarioA()
const entity = bar.entity
const { supplier_invoice: invoiceInput, purchase_order: poInput, goods_received: grnInput, payment: paymentInput } = bar.inputs
const poLine = poInput.lines[0]
const [invoiceJournal, paymentJournal] = [journalOf(bar.expected.journals, 'A-J1'), journalOf(bar.expected.journals, 'A-J2')]
const figures = bar.expected.figures
if (!poLine) throw new Error('The bar has no PO line')
const materialsLine = invoiceJournal.lines[0]
if (!materialsLine) throw new Error('The bar has no A-J1 line')

interface PoForm {
  supplier: string
  date: string
  number?: string
  description: string
  account: string
  project: string
  quantity: string
  unitPrice: string
}

async function fillPoForm(page: Page, form: PoForm): Promise<void> {
  await expect(page.getByRole('form', { name: 'New purchase order' })).toBeVisible()
  await field(page, 'Supplier').selectOption(form.supplier)
  await field(page, 'Order date').fill(form.date)
  if (form.number) await field(page, 'PO number', false).fill(form.number)
  const line = page.getByRole('group', { name: 'Line 1' })
  await field(line, 'Account').selectOption(form.account)
  await field(line, 'Project', false).selectOption(form.project)
  await field(line, 'Description').fill(form.description)
  await field(line, 'Quantity').fill(form.quantity)
  await field(line, 'Unit').selectOption('tonne')
  await line.getByLabel(`Unit price (${bar.inputs.supplier.currency}) (required)`, { exact: true }).fill(form.unitPrice)
}

test('bar A: PO, approval, goods receipt, supplier invoice, payment batch and release, all in the real UI', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'Bar journeys run once per run, in the desktop-1920 project (the database is shared by all projects)')
  test.setTimeout(420_000)
  const shot = (name: string) => evidenceShot(page, `d3-a-${name}`)
  let fmt: (minor: number, code: string) => string = () => ''
  let functional = ''
  let poId = 0
  let invoiceId = 0
  let batchId = 0
  let batchNumber = ''
  let invoiceJournalNumber = ''
  let invoiceJournalId = 0
  let paymentJournalId = 0
  const euro = bar.inputs.supplier.currency
  // Sign in as the next actor through the UI, then take the money formatting that user's screens use.
  const as = async (username: string) => {
    await switchUser(page, username)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
  }

  await test.step('ordering guard: the Day 2 bar journey ran first and no sub-ledger journal exists yet', async () => {
    await signInAs(page, D3_USERS.financeManager)
    await requireDay2JourneyFirst(page, entity, true)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    expect(functional).toBe(bar.functional_currency)
  })

  await test.step('hannah.doyle prepares the PO from the form and submits it for approval', async () => {
    await as(D3_USERS.poPreparer)
    await page.goto(`/procurement/purchase-orders/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New purchase order' })).toBeVisible()
    await settled(page)
    await fillPoForm(page, {
      supplier: bar.inputs.supplier.code,
      date: poInput.date,
      number: poInput.id,
      description: poLine.description,
      account: materialsLine.account,
      project: bar.inputs.project.code,
      quantity: String(poLine.quantity_tonnes),
      unitPrice: inputAmount(poLine.unit_price_minor),
    })
    await expect(page.getByTestId('line-value-1')).toContainText(fmt(poLine.line_total_minor, euro))
    await expect(page.getByTestId('po-total')).toContainText(fmt(poLine.line_total_minor, euro))
    await shot('01-po-form-filled')
    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/procurement\/purchase-orders\/\d+/)
    poId = idFromUrl(page, 'purchase-orders')
    await expect(page.getByTestId('po-number')).toHaveText(poInput.id)
    await expect(statusBadge(page)).toHaveText('Draft')
    await expect(detailValue(page, 'Ordered value')).toHaveText(fmt(poLine.line_total_minor, euro))
    await decide(page, 'Submit for approval', `Submit ${poInput.id} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    await shot('02-po-submitted')
  })

  await test.step('SoD: the PO creator gets no Approve button and the API refuses the approval', async () => {
    await expect(page.getByText('You prepared this purchase order; another approver must approve it.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    const forced = await forcePost(page, `/purchase-orders/${poId}/approve`)
    expect(forced.status).toBe(403)
    await page.reload()
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
  })

  await test.step('james.holloway finds the PO in Approvals and approves it', async () => {
    await as(D3_USERS.financeManager)
    await openFromApprovals(page, entity, poInput.id)
    await expect(page.getByTestId('po-number')).toHaveText(poInput.id)
    await expect(page.getByText('You prepared this purchase order')).toHaveCount(0)
    await decide(page, 'Approve', `Approve ${poInput.id}?`, 'Approve order')
    await expect(statusBadge(page)).toHaveText('Approved')
    await expect(detailValue(page, 'Approved by')).toContainText('James Holloway')
    await shot('03-po-approved')
  })

  await test.step('michael.brennan records the goods receipt against the approved PO', async () => {
    await as(D3_USERS.projectManager)
    await page.goto(`/procurement/purchase-orders/${poId}?entity=${entity}`)
    await expect(page.getByTestId('po-number')).toHaveText(poInput.id)
    await page.getByRole('button', { name: 'Record goods receipt', exact: true }).click()
    const form = page.getByRole('form', { name: 'Record goods receipt' })
    await expect(form).toBeVisible()
    await field(form, 'Date received').fill(grnInput.date)
    await field(form, 'GRN number', false).fill(grnInput.id)
    await form.getByLabel(/^Quantity received \(tonne\)/).fill(String(grnInput.quantity_tonnes))
    await shot('04-grn-form')
    await form.getByRole('button', { name: 'Record goods receipt', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: `Record this receipt against ${poInput.id}?` })
    await expect(dialog).toBeVisible()
    await dialog.getByRole('button', { name: 'Record goods receipt', exact: true }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expectResult(page, `against ${poInput.id}`)
    const receipts = page.locator('div[role="region"][aria-label="Goods receipts"]')
    await expect(receipts.locator('tbody tr')).toHaveCount(1)
    await expect(receipts).toContainText('Michael Brennan')
    await expect(receipts).toContainText(`Line 1: ${grnInput.quantity_tonnes.toFixed(2)}`)
    await expect(receipts.locator('tbody tr th').first()).toHaveText(grnInput.id)
    await shot('05-grn-recorded')
  })

  await test.step('sophie.hartley captures the supplier invoice against the PO: match, synthetic rate and due date shown', async () => {
    await as(D3_USERS.apOfficer)
    await page.goto(`/ap/invoices/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New supplier invoice' })).toBeVisible()
    await settled(page)
    await field(page, 'Supplier').selectOption(bar.inputs.supplier.code)
    await field(page, "Supplier's invoice number").fill(invoiceInput.id)
    await field(page, 'Invoice date').fill(invoiceInput.date)
    // The due date is computed from the invoice date and the supplier's 30-day terms; the rate is the synthetic one.
    await expect(field(page, 'Due date', false)).toHaveValue(invoiceInput.due_date)
    await expect(page.getByTestId('synthetic-rate')).toContainText(bar.inputs.rate_at_invoice_gl_date)
    const poOption = page.locator('option', { hasText: poInput.id })
    await expect(poOption).toHaveCount(1)
    await field(page, 'Purchase order', false).selectOption(await poOption.getAttribute('value'))
    await page.getByRole('checkbox', { name: 'Invoice this line' }).check()
    const poLines = page.getByRole('group', { name: new RegExp(`^PO line 1`) })
    await field(poLines, `Quantity invoiced (tonne)`).fill(String(invoiceInput.quantity_tonnes))
    await field(poLines, 'Unit price invoiced').fill(inputAmount(invoiceInput.unit_price_minor))
    await expect(page.getByTestId('match-preview-1')).toHaveText('Match: Matched')
    await expect(page.getByTestId('functional-equivalent')).toHaveText(fmt(figures.invoice_gbp_at_0_8650_minor, functional))
    await shot('06-invoice-form-matched')
    await expectNoSeriousAxe(page, testInfo, 'd3-a-invoice-form-matched')
    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/ap\/invoices\/\d+/)
    invoiceId = idFromUrl(page, 'invoices')
    await expect(page.getByTestId('invoice-number')).toHaveText(invoiceInput.id)
    await expect(statusBadge(page)).toHaveText('Draft')
    await expect(page.getByTestId('match-status')).toHaveText('Matched')
    await expect(detailValue(page, 'Due date')).toHaveText(shownDate(invoiceInput.due_date))
    await expect(detailValue(page, 'Invoice date')).toHaveText(shownDate(invoiceInput.date))
    await expect(detailValue(page, 'Synthetic rate')).toContainText(bar.inputs.rate_at_invoice_gl_date)
    await expect(detailValue(page, 'Purchase order')).toHaveText(poInput.id)
    await expect(detailValue(page, 'Total')).toHaveText(fmt(figures.invoice_amount_eur_minor, euro))
    await expect(detailValue(page, `Functional equivalent (${functional})`)).toHaveText(fmt(figures.invoice_gbp_at_0_8650_minor, functional))
    await expect(detailValue(page, 'Journal')).toHaveText('Not posted')
    const match = page.getByRole('region', { name: 'Three-way match' }).locator('tbody tr')
    await expect(match).toHaveCount(1)
    const cells = match.locator('td')
    await expect(cells.nth(1)).toHaveText(poLine.quantity_tonnes.toFixed(2)) // ordered
    await expect(cells.nth(2)).toHaveText(grnInput.quantity_tonnes.toFixed(2)) // received
    await expect(cells.nth(4)).toHaveText(invoiceInput.quantity_tonnes.toFixed(2)) // invoiced now
    await expect(cells.nth(5)).toHaveText('None') // quantity variance
    await expect(cells.nth(8)).toHaveText('None') // price variance
    await expect(cells.nth(9)).toHaveText('Matched')
    await shot('07-invoice-draft-three-way-match')
    await decide(page, 'Submit for approval', `Submit invoice ${invoiceInput.id} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
  })

  await test.step('SoD: the invoice preparer gets no Approve button and the API refuses the approval', async () => {
    await expect(page.getByText('You prepared this invoice; another approver must approve it.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    const forced = await forcePost(page, `/supplier-invoices/${invoiceId}/approve`)
    expect(forced.status).toBe(403)
    await page.reload()
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
  })

  await test.step('james.holloway approves the invoice; A-J1 is posted with the bar lines and totals', async () => {
    await as(D3_USERS.financeManager)
    await openFromApprovals(page, entity, invoiceInput.id)
    await expect(page.getByTestId('invoice-number')).toHaveText(invoiceInput.id)
    await decide(page, 'Approve', `Approve invoice ${invoiceInput.id}?`, 'Approve and post')
    await expect(statusBadge(page)).toHaveText('Approved')
    await expectResult(page, 'approved and posted')
    await expect(detailValue(page, 'Open amount')).toHaveText(fmt(figures.invoice_amount_eur_minor, euro))
    await shot('08-invoice-approved')

    await page.locator('a[href*="/gl/journals/"]').first().click()
    invoiceJournalNumber = (await page.getByTestId('journal-number').innerText()).trim()
    invoiceJournalId = await expectGlJournal(page, invoiceJournal, { fmt, functional, sourceNumber: invoiceInput.id })
    await shot('09-journal-a-j1')
    await expectNoSeriousAxe(page, testInfo, 'd3-a-journal-a-j1')
  })

  await test.step('the PO shows an uninvoiced value of the bar amount after the invoice', async () => {
    await page.goto(`/procurement/purchase-orders/${poId}?entity=${entity}`)
    await expect(page.getByTestId('po-open')).toHaveText(fmt(figures.open_po_commitment_after_invoice_eur_minor, euro))
    await expect(detailValue(page, 'Invoiced value')).toHaveText(fmt(figures.invoice_amount_eur_minor, euro))
    await shot('10-po-open-zero')
  })

  await test.step('sophie.hartley creates the payment batch with the bar payment number from the proposal', async () => {
    await as(D3_USERS.apOfficer)
    await page.goto(`/ap/payment-batches/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New payment batch' })).toBeVisible()
    await settled(page)
    await field(page, 'Payment date').fill(paymentInput.date)
    await field(page, 'Due by').fill(addDaysIso(paymentInput.date, 30))
    await page.getByRole('button', { name: 'Show proposal', exact: true }).click()
    const documents = page.getByRole('region', { name: `Documents of ${bar.inputs.supplier.code}` })
    await expect(documents.locator('tbody tr')).toHaveCount(1)
    await expect(documents).toContainText(invoiceInput.id)
    const preview = page.getByTestId(`preview-${bar.inputs.supplier.code}`)
    await expect(preview).toContainText(fmt(paymentInput.eur_amount_minor, euro))
    await expect(preview).toContainText(paymentInput.bank_conversion_rate)
    await expect(preview).toContainText(fmt(figures.gbp_paid_at_0_8700_minor, functional))
    await expect(preview).toContainText(fmt(figures.invoice_gbp_at_0_8650_minor, functional))
    await expect(preview).toContainText(fxSentence(figures.realised_fx_minor, fmt, functional))
    // Day 5: the bank account select. The operating account in the functional currency is preselected (from the settlement
    // list); A goes through it (ledger 1010), and it is chosen explicitly here.
    const bankSelect = field(page, 'Bank account')
    const bankOption = bankSelect.locator('option', { hasText: `${settlementBank(paymentInput.from_account)} - ` })
    await expect(bankOption).toHaveCount(1)
    const bankValue = (await bankOption.getAttribute('value')) ?? ''
    await expect(bankSelect, 'the default bank account is preselected').toHaveValue(bankValue)
    await bankSelect.selectOption(bankValue)
    await field(page, 'Payment number', false).fill(paymentInput.id)
    await shot('11-batch-proposal')
    await expectNoSeriousAxe(page, testInfo, 'd3-a-batch-proposal')
    await page.getByRole('button', { name: 'Create batch', exact: true }).click()
    await expect(page).toHaveURL(/\/ap\/payment-batches\/\d+/)
    batchId = idFromUrl(page, 'payment-batches')
    batchNumber = (await page.getByTestId('batch-number').innerText()).trim()
    await expect(statusBadge(page)).toHaveText('Draft')
    const payment = page.getByTestId(`payment-${paymentInput.id}`)
    await expect(payment).toContainText(fmt(paymentInput.eur_amount_minor, euro))
    await expect(payment).toContainText(paymentInput.bank_conversion_rate)
    await expect(page.getByTestId(`fx-${paymentInput.id}`)).toHaveText(fxSentence(figures.realised_fx_minor, fmt, functional))
    await decide(page, 'Submit for approval', `Submit batch ${batchNumber} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    await expect(page.getByText('You created this batch: someone else approves it and a third person releases it.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Release payments', exact: true })).toHaveCount(0)
    const forced = await forcePost(page, `/payment-batches/${batchId}/approve`)
    expect(forced.status).toBe(403)
    await shot('12-batch-created-sod')
  })

  await test.step('richard.ashworth approves the batch; the approver gets no Release and the API refuses it', async () => {
    await as(D3_USERS.financialController)
    await openFromApprovals(page, entity, batchNumber)
    await expect(page.getByTestId('batch-number')).toHaveText(batchNumber)
    await decide(page, 'Approve', `Approve batch ${batchNumber}?`, 'Approve batch')
    await expect(statusBadge(page)).toHaveText('Approved')
    await expect(page.getByText('You approved this batch: a third person, not you or its creator, releases it.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Release payments', exact: true })).toHaveCount(0)
    const forced = await forcePost(page, `/payment-batches/${batchId}/release`)
    expect(forced.status).toBe(403)
    await page.reload()
    await expect(statusBadge(page)).toHaveText('Approved')
    await shot('13-batch-approved')
  })

  await test.step('harriet.lowe releases the batch; A-J2 is posted with the realised FX loss', async () => {
    await as(D3_USERS.treasury)
    await openFromApprovals(page, entity, batchNumber)
    await decide(page, 'Release payments', `Release batch ${batchNumber}?`, `Release ${fmt(figures.gbp_paid_at_0_8700_minor, functional)} from ${settlementBank(paymentInput.from_account)}`)
    await expect(statusBadge(page)).toHaveText('Released')
    await expectResult(page, `${fmt(figures.gbp_paid_at_0_8700_minor, functional)} paid from bank account ${settlementBank(paymentInput.from_account)}`)
    await expect(detailValue(page, 'Total realised FX')).toHaveText(fxSentence(figures.realised_fx_minor, fmt, functional))
    await expect(detailValue(page, 'Released by')).toContainText('Harriet Lowe')
    const payment = page.getByTestId(`payment-${paymentInput.id}`)
    await expect(payment.getByText('Realised FX').locator('xpath=following-sibling::dd[1]')).toHaveText(fxSentence(figures.realised_fx_minor, fmt, functional))
    await shot('14-batch-released')

    await payment.locator('a[href*="/gl/journals/"]').first().click()
    paymentJournalId = await expectGlJournal(page, paymentJournal, { fmt, functional, sourceNumber: paymentInput.id })
    await shot('15-journal-a-j2')
    await expectNoSeriousAxe(page, testInfo, 'd3-a-journal-a-j2')
  })

  await test.step('after payment: supplier open balance 0, PO open value 0, ledger 5100 for LCT, ledger 2100 for the supplier 0', async () => {
    // The invoice shows paid, with the realised FX in words.
    await page.goto(`/ap/invoices/${invoiceId}?entity=${entity}`)
    await expect(detailValue(page, 'Open amount')).toHaveText(fmt(figures.supplier_balance_after_payment_minor, euro))
    await expect(detailValue(page, 'Payment status')).toHaveText('Paid')
    await expect(page.locator('div[role="region"][aria-label="Payments"]')).toContainText(fxSentence(figures.realised_fx_minor, fmt, functional))

    await detailValue(page, 'Supplier').getByRole('link').click()
    await expect(page.getByTestId('no-balance')).toHaveText('Nothing is owed to this supplier.')
    await expect(page.getByText('No open documents')).toBeVisible()
    await shot('16-supplier-balance-zero')

    await page.goto(`/procurement/purchase-orders/${poId}?entity=${entity}`)
    await expect(page.getByTestId('po-open')).toHaveText(fmt(figures.open_po_commitment_after_invoice_eur_minor, euro))

    // The Day 2 journey's 5100 accrual (project BTH, 10 Nov) sits in the same ledger; the bar's October window excludes it.
    await page.goto(`/gl/ledger?entity=${entity}&account=${materialsLine.account}&to=${paymentJournal.gl_date}`)
    await expect(page.getByRole('heading', { level: 2, name: new RegExp(materialsLine.account) })).toBeVisible()
    const materials = page.getByRole('region', { name: `Ledger entries for ${materialsLine.account}` })
    const row = materials.locator('tbody tr').filter({ has: page.getByRole('link', { name: invoiceJournalNumber, exact: true }) })
    await expect(row).toHaveCount(1)
    await expect(row.locator('td').nth(3)).toHaveText(bar.inputs.project.code)
    await expect(materials.locator('tbody tr').filter({ has: page.locator('td:nth-child(4)', { hasText: bar.inputs.project.code }) })).toHaveCount(1)
    await expect(row.locator('td').nth(6)).toHaveText(fmt(figures.project_lct_materials_cost_minor, functional))
    await expect(materials.locator('tfoot td').nth(0)).toHaveText(fmt(figures.project_lct_materials_cost_minor, functional))
    await shot('17-ledger-5100')

    const creditor = invoiceJournal.lines.find((line) => line.side === 'Cr')
    if (!creditor) throw new Error('The bar has no credit line in A-J1')
    await page.goto(`/gl/ledger?entity=${entity}&account=${creditor.account}`)
    const closing = page.locator('dt', { hasText: 'Closing balance' }).locator('xpath=following-sibling::dd[1]')
    await expect(closing).toHaveText(fmt(figures.supplier_balance_after_payment_minor, functional))
    // Per supplier, from the entries themselves: debits less credits for the supplier's code equal the bar balance.
    const ledger = await apiGet<{ entries: { counterparty_code: string | null; debit_minor: number; credit_minor: number }[] }>(
      page,
      `/ledger?company_id=${await companyId(page, entity)}&account_code=${creditor.account}`,
    )
    const supplierEntries = ledger.entries.filter((entry) => entry.counterparty_code === bar.inputs.supplier.code)
    expect(supplierEntries).toHaveLength(2)
    expect(supplierEntries.reduce((sum, entry) => sum + entry.credit_minor - entry.debit_minor, 0)).toBe(figures.supplier_balance_after_payment_minor)
    // The same balance in EUR transaction terms (the ledger page shows GBP only): the supplier's 2100 lines of A-J1 and
    // A-J2 net to the bar balance in the supplier's currency.
    let eurNet = 0
    for (const id of [invoiceJournalId, paymentJournalId]) {
      const journal = await apiGet<{ lines: { account: { code: string }; side: 'Dr' | 'Cr'; currency_code: string; transaction_amount_minor: number; counterparty_code: string | null }[] }>(page, `/journals/${id}`)
      for (const line of journal.lines.filter((item) => item.account.code === creditor.account && item.counterparty_code === bar.inputs.supplier.code)) {
        expect(line.currency_code).toBe(euro)
        eurNet += line.side === 'Cr' ? line.transaction_amount_minor : -line.transaction_amount_minor
      }
    }
    expect(eurNet).toBe(figures.supplier_balance_after_payment_minor)
    await shot('18-ledger-2100')
  })

  // Last on purpose: a user who CAN approve a PO and prepared it still cannot approve it (403 segregation_of_duties).
  // The extra PO is the test's own (not bar data) and is cancelled again so no approval stays waiting.
  await test.step('SoD proper: the Finance Manager who prepares a PO cannot approve it (403 segregation_of_duties)', async () => {
    await as(D3_USERS.financeManager)
    await page.goto(`/procurement/purchase-orders/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New purchase order' })).toBeVisible()
    await settled(page)
    await fillPoForm(page, {
      supplier: bar.inputs.supplier.code,
      date: poInput.date,
      description: 'Segregation of duties check (not a bar document)',
      account: materialsLine.account,
      project: bar.inputs.project.code,
      quantity: '1',
      unitPrice: inputAmount(100),
    })
    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/procurement\/purchase-orders\/\d+/)
    const ownId = idFromUrl(page, 'purchase-orders')
    expect(ownId).not.toBe(poId)
    const ownNumber = (await page.getByTestId('po-number').innerText()).trim()
    await decide(page, 'Submit for approval', `Submit ${ownNumber} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    await expect(page.getByText('You prepared this purchase order; another approver must approve it.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    const forced = await forcePost(page, `/purchase-orders/${ownId}/approve`)
    expect(forced.status).toBe(403)
    expect(forced.code).toBe('segregation_of_duties')
    await shot('19-sod-own-po')
    await decide(page, 'Cancel order', `Cancel ${ownNumber}?`, 'Cancel order')
    await expect(statusBadge(page)).toHaveText('Cancelled')
  })
})
