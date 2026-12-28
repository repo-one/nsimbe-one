import { expect, test, type Locator } from '@playwright/test'
import {
  D3_USERS,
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
  shownDate,
  signInAs,
  statusBadge,
  switchUser,
} from './support/d3'
import { rowWith, fullNameOf } from './support/d4'
import {
  D5_USERS,
  apiAs,
  balanceText,
  barE,
  barK,
  companyIdOf,
  convertHalfUp,
  expectApiLines,
  expectContractFigures,
  expectFxJournalLines,
  expectItemRows,
  expectedItems,
  expectedLinesOf,
  isExactHalf,
  openTreasuryTab,
  requireDayFourStateOnly,
} from './support/d5'
import { apiGet, evidenceShot, expectNoSeriousAxe, goToNavLink, settled } from './support/helpers'
import { journalOf, loadScenarioA, loadScenarioH } from './support/scenarios'

/**
 * Day 5 bar journey, end to end in the real UI with the plan's demo actors: the EUR 2m contract (K-J1, K-J2), the Bayern
 * invoice (BF-J1), the October FX revaluation E-J1 left Proposed, the realised-FX register (A and K) and the contract exposure.
 * Every figure, identifier, date, rate and label is read from scenario-E.yaml, scenario-day5-eur-2m-contract.yaml, scenario-A.yaml
 * and scenario-H.yaml (BF-J1) at run time; nothing bar-specific is typed here. Runs once per run, in desktop-1920, after the Day
 * 2-4 journeys (specs 10-17): the ledger it revalues is the one they built.
 *
 * E-J1 is NOT approved here: it must stay Proposed in the shared database for Day 9's close attempt 1 (scenario H, close_sequence).
 */
const e = barE()
const k = barK()
const a = loadScenarioA()
const h = loadScenarioH()
const entity = k.entity
const { customer, project, milestones, m1_invoice: invoice, receipt: receiptInput } = k.inputs
const [journalK1, journalK2] = [journalOf(k.expected.journals, 'K-J1'), journalOf(k.expected.journals, 'K-J2')]
const journalE1 = journalOf(e.expected.journals, 'E-J1')
const journalBf = journalOf(h.expected.journals, 'BF-J1')
const bfSupplier = journalBf.lines.map((line) => line.dimensions.supplier).find((value) => value !== undefined)
const bfInvoiceNumber = journalBf.lines.map((line) => line.dimensions.invoice).find((value) => value !== undefined)
const bfLine = journalBf.lines[0]
const bfDue = /due (\d{4}-\d{2}-\d{2})/.exec(e.inputs.open_foreign_currency_monetary_balances.find((item) => item.item === 'E3')?.counterparty ?? '')?.[1]
if (!bfSupplier || !bfInvoiceNumber || !bfLine || !bfDue) throw new Error('The bar names no Bayern supplier, invoice, line or due date')
const contractCurrency = journalK1.lines[0]?.txn_currency ?? ''
const monthStart = `${k.inputs.month_end_date.slice(0, 7)}-01`

/** The value of the option of a select whose text holds `text` (React selects use ids as values, the text carries the code). */
async function optionValue(select: Locator, text: string): Promise<string> {
  const option = select.locator('option', { hasText: text })
  await expect(option, `option "${text}"`).toHaveCount(1)
  return (await option.getAttribute('value')) ?? ''
}

const sharePercent = (text: string): string => (text.includes('.') ? text : `${text}.00`)

test('bar K, BF and E: contract, invoice, receipt, Bayern invoice, revaluation left Proposed, registers and exposure, all in the real UI', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'Bar journeys run once per run, in the desktop-1920 project (the database is shared by all projects)')
  test.setTimeout(900_000)
  const baseURL = testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174'
  const shot = (name: string) => evidenceShot(page, `d5-fx-${name}`)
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
  const eur = (minor: number) => fmt(minor, contractCurrency)
  const figures = k.expected.figures
  const figure = (prefix: string): number => {
    const key = Object.keys(figures).find((name) => name.startsWith(prefix))
    const value = key ? figures[key] : undefined
    if (value === undefined) throw new Error(`The contract bar has no figure starting ${prefix}`)
    return value
  }
  let contractId = 0
  let invoiceId = 0
  let receiptId = 0
  let receiptNumber = ''
  let supplierInvoiceId = 0
  let revaluationId = 0
  let revaluationNumber = ''

  await test.step('ordering guard: MCUK holds the Day 2-4 journals and nothing of Day 5 yet', async () => {
    const richard = await apiAs(baseURL, D5_USERS.financialController)
    try {
      await requireDayFourStateOnly(richard, entity)
    } finally {
      await richard.dispose()
    }
  })

  await test.step('hannah.doyle registers the contract in Treasury, Contracts: the signing rate is looked up, not typed', async () => {
    await signInAs(page, D5_USERS.projectAccountant)
    names[D5_USERS.projectAccountant] = await fullNameOf(page)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    await goToNavLink(page, 'FX and Treasury')
    await expect(page.getByRole('navigation', { name: 'FX and Treasury sections' })).toBeVisible()
    // A project accountant holds contracts.* but not fx.read: the cash position is restricted for her, the Contracts tab is hers.
    await expect(page.getByTestId('restricted-state')).toBeVisible()
    await openTreasuryTab(page, 'Contracts')
    await expect(page.getByRole('heading', { level: 1, name: 'Contracts' })).toBeVisible()
    await settled(page)
    await expect(page.getByText('No contracts yet')).toBeVisible()
    await page.getByRole('link', { name: 'Register a contract' }).click()
    await expect(page.getByRole('heading', { level: 1, name: 'Register a contract' })).toBeVisible()
    await settled(page)

    await field(page, 'Contract number').fill(project.contract)
    await field(page, 'Title').fill(project.name)
    const customerSelect = field(page, 'Customer')
    await customerSelect.selectOption(await optionValue(customerSelect, `${customer.code} - `))
    await expect(field(page, 'Currency'), 'the currency follows the customer').toHaveValue(contractCurrency)
    const projectSelect = field(page, 'Project', false)
    await projectSelect.selectOption(await optionValue(projectSelect, `${project.code} - `))
    await field(page, 'Contract value').fill(inputAmount(project.contract_value_eur_minor))
    await field(page, 'Signed on').fill(project.signed_date)
    for (const [index, milestone] of milestones.entries()) {
      if (index > 0) await page.getByRole('button', { name: 'Add a milestone' }).click()
      const n = index + 1
      await field(page, `Milestone ${n} code`).fill(milestone.id)
      await field(page, `Milestone ${n} description`).fill(`${milestone.id}: ${milestone.share_pct}% of the contract`)
      await field(page, `Milestone ${n} share (%)`).fill(milestone.share_pct)
      await field(page, `Milestone ${n} amount`).fill(inputAmount(milestone.eur_minor))
    }
    await expect(page.getByTestId('amounts-total')).toContainText('they agree')
    await expect(page.getByTestId('shares-total')).toContainText('100.00%')
    await expect(page.getByTestId('shares-total')).toContainText('they agree')
    await shot('01-contract-form')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-contract-form')
    await page.getByRole('button', { name: 'Register contract', exact: true }).click()
    await expect(page).toHaveURL(/\/treasury\/contracts\/\d+/)
    contractId = idFromUrl(page, 'contracts')
    await expect(page.getByTestId('contract-number')).toHaveText(project.contract)
    await expectResult(page, `The signing rate ${k.inputs.rate_at_signing} was looked up for ${shownDate(project.signed_date)}.`)
    await expect(page.getByTestId('signing-rate')).toHaveText(k.inputs.rate_at_signing)
    await expect(detailValue(page, 'Contract value')).toHaveText(eur(project.contract_value_eur_minor))
    await expect(detailValue(page, 'Signed on')).toHaveText(shownDate(project.signed_date))
    await expect(detailValue(page, 'Customer')).toContainText(customer.code)
    await expect(detailValue(page, 'Registered by')).toContainText(names[D5_USERS.projectAccountant] ?? '')
    const table = page.getByRole('region', { name: 'Contract milestones' })
    await expect(table.locator('tbody tr')).toHaveCount(milestones.length)
    for (const [index, milestone] of milestones.entries()) {
      const row = table.locator('tbody tr').nth(index)
      await expect(row.locator('th')).toHaveText(milestone.id)
      await expect(row).toContainText(`${sharePercent(milestone.share_pct)}%`)
      await expect(row).toContainText(eur(milestone.eur_minor))
      await expect(row).toContainText('Not invoiced')
    }
    // GBP at signing: the contract value at the looked-up signing rate (the FX summary at the month end).
    await page.getByLabel('As at', { exact: true }).fill(k.inputs.month_end_date)
    await settled(page)
    await expect(page.getByTestId(`figure-${Object.keys(figures).find((key) => key.startsWith('contract_value')) ?? ''}`).locator('dd')).toContainText(eur(figure('contract_value')))
    await expect(page.getByTestId(`figure-${Object.keys(figures).find((key) => key.startsWith('contract_gbp_at_signing')) ?? ''}`).locator('dd')).toContainText(gbp(figure('contract_gbp_at_signing')))
    await shot('02-contract-registered')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-contract-detail-new')
  })

  await test.step('emma.whitfield creates INV-UK-1201 in AR (EUR, project CBE); the rate and the GBP equivalent are the bar ones', async () => {
    await as(D5_USERS.arOfficer)
    await page.goto(`/ar/invoices/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New customer invoice' })).toBeVisible()
    await settled(page)
    const header = page.getByRole('region', { name: 'Invoice', exact: true })
    await field(header, 'Customer').selectOption(customer.code)
    await field(header, 'Invoice number', false).fill(invoice.id)
    await field(header, 'Invoice date').fill(invoice.gl_date)
    await field(header, 'Contract reference', false).fill(project.contract)
    await field(header, 'Description', false).fill(journalK1.description)
    await field(header, 'Project', false).selectOption(project.code)
    const line = page.getByRole('group', { name: 'Line 1' })
    await field(line, 'Description').fill(journalK1.description)
    await field(line, 'Project').selectOption(project.code)
    await field(line, 'Amount').fill(inputAmount(invoice.eur_minor))
    await expect(page.getByTestId('synthetic-rate')).toContainText(invoice.rate)
    await expect(page.getByTestId('functional-equivalent')).toHaveText(gbp(figure('m1_invoiced_gbp')))
    await shot('03-invoice-form')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-invoice-form')
    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/ar\/invoices\/\d+/)
    invoiceId = idFromUrl(page, 'invoices')
    await expect(page.getByTestId('invoice-number')).toHaveText(invoice.id)
    await expect(page.getByTestId('gross')).toHaveText(eur(invoice.eur_minor))
    await decide(page, 'Submit for approval', `Submit invoice ${invoice.id} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    await expect(page.getByText('You prepared this invoice; another approver must approve it.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    expect((await forcePost(page, `/customer-invoices/${invoiceId}/approve`)).status).toBe(403)
  })

  await test.step('james.holloway approves it: K-J1 is posted line by line (rate and currency also through the API)', async () => {
    await as(D5_USERS.financeManager)
    await openFromApprovals(page, entity, invoice.id)
    await decide(page, 'Approve', `Approve invoice ${invoice.id}?`, 'Approve and post')
    await expect(statusBadge(page)).toHaveText('Approved')
    await expectResult(page, 'approved and posted')
    await shot('04-invoice-approved')
    await page.locator('a[href*="/gl/journals/"]').first().click()
    await expectGlJournal(page, journalK1, { fmt, functional, sourceNumber: invoice.id })
    await expect(detailValue(page, 'Prepared by')).toContainText('Emma Whitfield')
    await expect(detailValue(page, 'Approved by')).toContainText('James Holloway')
    await shot('05-journal-k-j1')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-journal-k-j1')
  })

  await test.step('hannah.doyle links milestone M1 to INV-UK-1201 (the link is set once)', async () => {
    await as(D5_USERS.projectAccountant)
    await page.goto(`/treasury/contracts/${contractId}?entity=${entity}`)
    await expect(page.getByTestId('contract-number')).toHaveText(project.contract)
    await settled(page)
    const first = milestones[0]
    if (!first) throw new Error('The contract bar has no milestone')
    await page.getByRole('button', { name: `Link invoice to milestone ${first.id}`, exact: true }).click()
    const dialog = page.getByRole('dialog', { name: `Link an invoice to milestone ${first.id}` })
    await expect(dialog).toBeVisible()
    const select = field(dialog, 'Invoice')
    await select.selectOption(await optionValue(select, invoice.id))
    await shot('06-link-invoice-dialog')
    await dialog.getByRole('button', { name: 'Link invoice', exact: true }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expectResult(page, `An invoice was linked to milestone ${first.id} of ${project.contract}.`)
    const row = page.getByRole('region', { name: 'Contract milestones' }).locator('tbody tr').first()
    await expect(row).toContainText(invoice.id)
    await expect(row).toContainText(`Linked by ${names[D5_USERS.projectAccountant] ?? ''}`)
    // Only M1 is linked, and a linked milestone offers no second link.
    await expect(page.getByRole('button', { name: `Link invoice to milestone ${first.id}`, exact: true })).toHaveCount(0)
    await expect(page.getByRole('button', { name: /^Link invoice to milestone/ })).toHaveCount(milestones.length - 1)
    await expect(page.getByRole('heading', { level: 2, name: new RegExp(`^Milestones \\(1 invoice linked of ${milestones.length}\\)`) })).toBeVisible()
    await shot('07-milestone-linked')
  })

  await test.step('emma.whitfield records the receipt into BA-UK-EUR-01 with the new bank select, part-settling INV-UK-1201', async () => {
    await as(D5_USERS.arOfficer)
    await page.goto(`/ar/receipts/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'Record a customer receipt' })).toBeVisible()
    await settled(page)
    await field(page, 'Customer').selectOption(customer.code)
    await field(page, 'Receipt date').fill(receiptInput.date)
    await field(page, `Amount received (${contractCurrency})`).fill(inputAmount(receiptInput.eur_minor))
    await field(page, 'Payer reference').fill(`${customer.name.split(' ')[0]?.toUpperCase()} ${invoice.id}`)
    const bank = field(page, 'Bank account')
    // The default is the operating account in the functional currency; the EUR account is the one to choose.
    await expect(bank.locator('option', { hasText: `${receiptInput.bank_account} - ` })).toHaveCount(1)
    await bank.selectOption(await optionValue(bank, `${receiptInput.bank_account} - `))
    await expect(page.getByTestId('bank-foreign-note')).toContainText(`${receiptInput.bank_account} is a ${contractCurrency} account`)
    const open = page.getByRole('region', { name: 'Open invoices to allocate to' })
    await expect(open.locator('tbody tr')).toHaveCount(1)
    await expect(open).toContainText(invoice.id)
    await expect(open).toContainText(eur(invoice.eur_minor))
    // Part settlement: the receipt covers only part of the invoice.
    await page.getByLabel(`Allocate to invoice ${invoice.id}`, { exact: true }).fill(inputAmount(receiptInput.eur_minor))
    await expect(page.getByTestId('allocated')).toHaveText(eur(receiptInput.eur_minor))
    await expect(page.getByTestId('unallocated')).toHaveText(eur(0))
    await expect(page.getByTestId('allocation-state')).toHaveText('Fully allocated.')
    await shot('08-receipt-form-bank-select')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-receipt-form')
    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/ar\/receipts\/\d+/)
    receiptId = idFromUrl(page, 'receipts')
    receiptNumber = (await page.getByTestId('receipt-number').innerText()).trim()
    await expect(page.getByTestId('receipt-bank')).toContainText(receiptInput.bank_account)
    await expect(page.getByTestId('receipt-bank')).toContainText(`GL account ${receiptInput.account}`)
    await expect(page.getByTestId('receipt-amount')).toHaveText(eur(receiptInput.eur_minor))
    await expect(page.getByTestId('realised-fx')).toContainText(fxSentence(figure('realised_fx'), fmt, functional))
    await decide(page, 'Submit for approval', `Submit receipt ${receiptNumber} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    await expect(page.getByText('You recorded this receipt; another approver must approve it.')).toBeVisible()
    expect((await forcePost(page, `/customer-receipts/${receiptId}/approve`)).status).toBe(403)
  })

  await test.step('richard.ashworth approves the receipt: K-J2 line by line (1020, 1100, 7100), realised FX shown on the receipt', async () => {
    await as(D5_USERS.financialController)
    await openFromApprovals(page, entity, receiptNumber)
    await decide(page, 'Approve', `Approve receipt ${receiptNumber}?`, 'Approve and post')
    await expect(statusBadge(page)).toHaveText('Approved')
    await expectResult(page, 'approved and posted')
    await expect(page.getByTestId('realised-fx')).toHaveText(fxSentence(figure('realised_fx'), fmt, functional))
    await expect(page.locator('div[role="region"][aria-label="Allocations"]')).toContainText(invoice.id)
    await expect(page.locator('div[role="region"][aria-label="Allocations"]')).toContainText(gbp(figure('debtor_cleared')))
    await expect(detailValue(page, 'Synthetic rate')).toContainText(receiptInput.rate)
    await shot('09-receipt-approved-realised-fx')
    await page.locator('a[href*="/gl/journals/"]').first().click()
    const journalId = await expectGlJournal(page, journalK2, { fmt, functional, sourceNumber: receiptNumber })
    // The 1020 line sits on bank account BA-UK-EUR-01: its ledger account is the receipt's bank account's.
    const journal = await apiGet<{ lines: { account: { code: string }; currency_code: string; exchange_rate: string; transaction_amount_minor: number }[] }>(page, `/journals/${journalId}`)
    expect(journal.lines.map((line) => line.account.code)).toEqual(journalK2.lines.map((line) => line.account))
    await expect(detailValue(page, 'Approved by')).toContainText('Richard Ashworth')
    await shot('10-journal-k-j2')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-journal-k-j2')

    // INV-UK-1201 after the part settlement: E2's carrying amount and open EUR balance are on the invoice.
    const e2 = expectedItems().find((item) => item.account === '1100')
    if (!e2) throw new Error('E has no debtor item')
    await page.goto(`/ar/invoices/${invoiceId}?entity=${entity}`)
    await expect(page.getByTestId('outstanding')).toHaveText(eur(e2.balanceMinor))
    await expect(page.getByTestId('carrying-amount')).toHaveText(gbp(e2.carryingMinor))
    await expect(page.getByTestId('carrying-section')).toContainText('Not revalued')
    await shot('11-invoice-part-settled-carrying')
  })

  await test.step('the Day 3 AP actors enter Bayern invoice BF-2026-3317 (no PO, EUR, 5100, project LCT) and approve it: BF-J1', async () => {
    await as(D3_USERS.apOfficer)
    await page.goto(`/ap/invoices/new?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New supplier invoice' })).toBeVisible()
    await settled(page)
    await field(page, 'Supplier').selectOption(bfSupplier)
    await field(page, "Supplier's invoice number").fill(bfInvoiceNumber)
    await field(page, 'Invoice date').fill(journalBf.gl_date)
    await expect(field(page, 'Due date', false)).toHaveValue(bfDue)
    await expect(page.getByTestId('synthetic-rate')).toContainText(bfLine.rate)
    await expect(page.getByRole('combobox', { name: /^Purchase order/ })).toHaveValue('')
    const line = page.getByRole('group', { name: 'Line 1' })
    await field(line, 'Account').selectOption(bfLine.account)
    await field(line, 'Project', false).selectOption(bfLine.dimensions.project ?? '')
    await field(line, 'Description').fill(journalBf.description)
    await field(line, 'Amount').fill(inputAmount(bfLine.txn_amount_minor))
    await expect(page.getByTestId('functional-equivalent')).toHaveText(gbp(bfLine.functional_amount_minor))
    await shot('12-bayern-invoice-form')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-bayern-invoice-form')
    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/ap\/invoices\/\d+/)
    supplierInvoiceId = idFromUrl(page, 'invoices')
    await expect(page.getByTestId('invoice-number')).toHaveText(bfInvoiceNumber)
    await decide(page, 'Submit for approval', `Submit invoice ${bfInvoiceNumber} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    expect((await forcePost(page, `/supplier-invoices/${supplierInvoiceId}/approve`)).status).toBe(403)

    await as(D3_USERS.financeManager)
    await openFromApprovals(page, entity, bfInvoiceNumber)
    await decide(page, 'Approve', `Approve invoice ${bfInvoiceNumber}?`, 'Approve and post')
    await expect(statusBadge(page)).toHaveText('Approved')
    await expectResult(page, 'approved and posted')
    const e3 = expectedItems().find((item) => item.account === '2100')
    if (!e3) throw new Error('E has no creditor item')
    await expect(page.getByTestId('carrying-amount')).toHaveText(gbp(-e3.carryingMinor))
    await page.locator('a[href*="/gl/journals/"]').first().click()
    await expectGlJournal(page, journalBf, { fmt, functional, sourceNumber: bfInvoiceNumber })
    await shot('13-journal-bf-j1')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-journal-bf-j1')
  })

  await test.step('harriet.lowe: Treasury, Revaluation, MCUK October preview shows exactly E1-E3 with every value', async () => {
    await as(D5_USERS.treasury)
    await goToNavLink(page, 'FX and Treasury')
    await expect(page.getByRole('heading', { level: 1, name: 'Cash position' })).toBeVisible()
    await settled(page)
    // The EUR bank account before revaluation: the balance in euros and the carrying amount in pounds (E1's inputs).
    const e1 = expectedItems().find((item) => item.account === '1020')
    if (!e1) throw new Error('E has no bank item')
    const cashRow = rowWith(page.getByRole('region', { name: `${entity} bank accounts` }), receiptInput.bank_account)
    await expect(cashRow).toHaveCount(1)
    await expect(cashRow).toContainText(balanceText(e1.balanceMinor, e1.currency, fmt))
    await expect(cashRow).toContainText(balanceText(e1.carryingMinor, functional, fmt))
    await shot('14-cash-position-before-revaluation')
    await openTreasuryTab(page, 'Revaluation')
    await expect(page.getByRole('heading', { level: 1, name: 'Revaluation' })).toBeVisible()
    await settled(page)
    await expect(page.getByText('No revaluations yet')).toBeVisible()
    await page.getByRole('link', { name: 'Prepare a revaluation' }).click()
    await expect(page.getByRole('heading', { level: 1, name: 'Prepare a revaluation' })).toBeVisible()
    await settled(page)
    const period = field(page, 'Period')
    await period.selectOption(await optionValue(period, `ends ${shownDate(e.inputs.revaluation_date)}`))
    await page.getByRole('button', { name: 'Preview revaluation', exact: true }).click()
    const preview = page.getByTestId('revaluation-preview')
    await expect(preview).toBeVisible()
    await expect(preview.getByRole('heading', { level: 2, name: new RegExp(`as at ${shownDate(e.inputs.revaluation_date)}$`) })).toBeVisible()

    const items = expectedItems()
    expect(items.map((item) => item.item)).toEqual(['E1', 'E2', 'E3'])
    await expectItemRows(preview.getByRole('region', { name: 'Items to revalue' }), items, fmt, functional, 'preview')
    await expect(preview.getByTestId('preview-items')).toContainText(String(e.expected.figures.items_revalued))
    const gain = items.filter((item) => item.unrealisedMinor > 0).reduce((sum, item) => sum + item.unrealisedMinor, 0)
    const loss = items.filter((item) => item.unrealisedMinor < 0).reduce((sum, item) => sum - item.unrealisedMinor, 0)
    const net = Number(e.expected.figures.net_unrealised_fx_7200_minor)
    expect(gain - loss, 'the bar net unrealised FX is gains less losses').toBe(net)
    await expect(preview.getByTestId('preview-gain')).toContainText(gbp(gain))
    await expect(preview.getByTestId('preview-loss')).toContainText(gbp(loss))
    await expect(preview.getByTestId('preview-net')).toContainText(fxSentence(net, fmt, functional))
    await expect(page.getByTestId('preview-anomalies'), 'nothing was left out of an item').toHaveCount(0)

    // The exact half: E3's EUR balance at the closing rate is 3,500,644.5 pence; the app's HALF_UP gives the bar figure.
    const e3 = items[2]
    if (!e3) throw new Error('E has no third item')
    expect(isExactHalf(Math.abs(e3.balanceMinor), e.inputs.closing_rate), 'E3 lands on an exact half').toBe(true)
    expect(convertHalfUp(Math.abs(e3.balanceMinor), e.inputs.closing_rate)).toBe(Math.abs(e3.revaluedMinor))
    await expect(preview.getByRole('region', { name: 'Items to revalue' }).locator('tbody tr').nth(2).locator('td').nth(6)).toHaveText(balanceText(e3.revaluedMinor, functional, fmt))

    await expectFxJournalLines(preview.getByRole('region', { name: 'Proposed revaluation journal lines' }), expectedLinesOf(journalE1), fmt, functional, 'preview journal')
    const total = journalE1.totals.dr_functional_minor
    expect(total).toBe(Number(e.expected.figures.journal_total_dr_eq_cr_minor))
    await expect(preview.getByTestId('journal-totals')).toContainText(`Total debits ${gbp(total)}, total credits ${gbp(journalE1.totals.cr_functional_minor)}`)
    await expect(preview.getByTestId('journal-totals')).toContainText('The journal balances.')
    await shot('15-revaluation-preview')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-revaluation-preview')

    await preview.getByRole('button', { name: 'Prepare revaluation', exact: true }).click()
    await expect(page).toHaveURL(/\/treasury\/revaluations\/\d+/)
    revaluationId = idFromUrl(page, 'revaluations')
    revaluationNumber = (await page.getByTestId('revaluation-number').innerText()).trim()
    expect(revaluationNumber).toMatch(new RegExp(`^FXR-UK-${e.inputs.revaluation_date.slice(0, 4)}-${e.inputs.revaluation_date.slice(5, 7)}-\\d{2}$`))
    await expect(page.getByTestId('revaluation-status')).toHaveText(String(e.expected.figures.journal_status))
    await expectResult(page, `Revaluation ${revaluationNumber} prepared. It is Proposed until a different person approves it.`)
    await settled(page)
    await expectItemRows(page.getByRole('region', { name: 'Revalued items' }), items, fmt, functional, 'detail')
    await expectFxJournalLines(page.getByRole('region', { name: 'Revaluation journal lines' }), expectedLinesOf(journalE1), fmt, functional, 'detail journal')
    await expect(page.getByTestId('journal-totals')).toContainText(`Total debits ${gbp(total)}, total credits ${gbp(total)}`)
    await expect(page.getByTestId('revaluation-net')).toHaveText(fxSentence(net, fmt, functional))
    await expect(detailValue(page, 'Items revalued')).toHaveText(String(e.expected.figures.items_revalued))
    await expect(detailValue(page, 'Total gain')).toHaveText(gbp(gain))
    await expect(detailValue(page, 'Total loss')).toHaveText(gbp(loss))
    await expect(detailValue(page, 'Revaluation date')).toContainText(shownDate(e.inputs.revaluation_date))
    await expect(detailValue(page, 'Journal')).toContainText('awaiting approval')
    await expect(detailValue(page, 'Prepared by')).toContainText(names[D5_USERS.treasury] ?? '')
    // Segregation of duties: the preparer has no Approve button, the page says why, and the server refuses.
    await expect(page.getByTestId('sod-note')).toContainText('You prepared this revaluation, so you cannot approve it')
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    expect((await forcePost(page, `/fx-revaluations/${revaluationId}/approve`)).status, 'the preparer approving').toBe(403)
    await shot('16-revaluation-proposed-sod')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-revaluation-detail')

    // Through the API as well: status, totals, the journal lines and that the journal is still pending approval.
    const richard = await apiAs(baseURL, D5_USERS.financialController)
    try {
      const reval = await richard.get<{
        status: string
        items_count: number
        net_unrealised_minor: number
        journal_status: string
        journal: { id: number }
        total_debit_minor: number
        total_credit_minor: number
        journal_lines: Parameters<typeof expectApiLines>[0]
      }>(`/fx-revaluations/${revaluationId}`)
      expect(reval.status).toBe('proposed')
      expect(reval.journal_status).toBe('pending_approval')
      expect(reval.items_count).toBe(Number(e.expected.figures.items_revalued))
      expect(reval.net_unrealised_minor).toBe(net)
      expect([reval.total_debit_minor, reval.total_credit_minor]).toEqual([total, total])
      expectApiLines(reval.journal_lines, expectedLinesOf(journalE1), 'E-J1')
      const list = await richard.get<{ items: { revaluation_number: string; status: string }[]; total: number }>(`/fx-revaluations?company_id=${await companyIdOf(richard, entity)}`)
      expect(list.total, 'one live revaluation for the period').toBe(1)
    } finally {
      await richard.dispose()
    }
  })

  await test.step('richard.ashworth sees the revaluation in Approvals with Approve available (and does NOT click it: E-J1 stays Proposed)', async () => {
    await as(D5_USERS.financialController)
    await page.goto(`/approvals?entity=${entity}`)
    await expect(page.getByTestId('approvals-total')).toBeVisible()
    await expect(page.getByRole('heading', { level: 2, name: 'FX revaluations (1)' })).toBeVisible()
    const row = rowWith(page.getByRole('region', { name: 'FX revaluations' }), revaluationNumber)
    await expect(row).toHaveCount(1)
    await expect(row).toContainText('Approve')
    await shot('17-approvals-revaluation')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-approvals')
    await page.getByRole('link', { name: revaluationNumber, exact: true }).click()
    await expect(page.getByTestId('revaluation-number')).toHaveText(revaluationNumber)
    await expect(page.getByTestId('revaluation-status')).toHaveText(String(e.expected.figures.journal_status))
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toBeEnabled()
    await expect(page.getByRole('button', { name: 'Reject', exact: true })).toBeEnabled()
    await expect(page.getByTestId('sod-note')).toHaveCount(0)
    await shot('18-revaluation-approver-view')
    // Not clicked: it is still Proposed.
    await page.reload()
    await expect(page.getByTestId('revaluation-status')).toHaveText(String(e.expected.figures.journal_status))
  })

  await test.step('the contract FX summary at the month end shows all 17 figures; the unbilled movement is labelled not posted, and nothing calls the October-only movement "since signing"', async () => {
    await page.goto(`/treasury/contracts/${contractId}?entity=${entity}`)
    await expect(page.getByTestId('contract-number')).toHaveText(project.contract)
    await page.getByLabel('As at', { exact: true }).fill(k.inputs.month_end_date)
    await settled(page)
    const summary = page.getByTestId('fx-summary')
    await expect(summary).toContainText(`Signing rate ${k.inputs.rate_at_signing}`)
    await expect(summary).toContainText(`closing rate ${k.inputs.month_end_closing_rate}`)
    const count = await expectContractFigures(page, fmt, functional)
    expect(count).toBe(Object.keys(figures).length)
    expect(await page.locator('[data-testid^="figure-"]').count(), 'every figure of the summary is one of the bar figures').toBe(Object.keys(figures).length)
    const movementKey = Object.keys(figures).find((key) => key.includes('not_posted'))
    const recognisedKey = Object.keys(figures).find((key) => key.startsWith('recognised_fx'))
    if (!movementKey || !recognisedKey) throw new Error('The contract bar has no movement or recognised figure')
    await expect(page.getByTestId(`figure-${movementKey}`)).toContainText(/not posted/i)
    await expect(page.getByTestId(`figure-${movementKey}`).locator('dt')).toContainText(/since signing/i)
    await expect(page.getByTestId(`figure-${recognisedKey}`)).not.toContainText(/since signing/i)
    // Only the unbilled movement is "since signing": no other figure carries that label.
    await expect(summary.locator('dt, dd').filter({ hasText: /since signing/i })).toHaveCount(1)
    await expect(page.getByTestId('contract-number')).toBeVisible()
    await shot('19-contract-fx-summary')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-contract-summary')

    const summaryApi = await apiGet<Record<string, number | string>>(page, `/contracts/${contractId}/fx-summary?as_at=${k.inputs.month_end_date}`)
    for (const [key, minor] of Object.entries(figures)) expect(summaryApi[key], `API fx-summary ${key}`).toBe(minor)
    expect(summaryApi.signing_rate).toBe(k.inputs.rate_at_signing)
    expect(summaryApi.closing_rate).toBe(k.inputs.month_end_closing_rate)
  })

  await test.step('realised-FX register, MCUK October: A (PAY-UK-3310) loss and K gain, and the total equals the ledger 7100 movement', async () => {
    await page.goto(`/treasury/transactions?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'FX transactions' })).toBeVisible()
    await page.getByLabel('Register from', { exact: true }).fill(monthStart)
    await page.getByLabel('Register to', { exact: true }).fill(k.inputs.month_end_date)
    await settled(page)
    const table = page.getByRole('region', { name: 'Realised FX register table' })
    await expect(table.locator('tbody tr')).toHaveCount(2)
    const af = a.expected.figures
    const aRow = rowWith(table, a.inputs.payment.id)
    await expect(aRow).toHaveCount(1)
    await expect(aRow).toContainText(a.inputs.supplier_invoice.id)
    await expect(aRow).toContainText(eur(a.inputs.payment.eur_amount_minor))
    await expect(aRow).toContainText(gbp(af.invoice_gbp_at_0_8650_minor))
    await expect(aRow).toContainText(gbp(af.gbp_paid_at_0_8700_minor))
    await expect(aRow).toContainText(fxSentence(af.realised_fx_minor, fmt, functional))
    expect(af.realised_fx_minor, 'A is a loss').toBeLessThan(0)
    const kRow = rowWith(table, receiptNumber)
    await expect(kRow).toHaveCount(1)
    await expect(kRow).toContainText(invoice.id)
    await expect(kRow).toContainText(eur(receiptInput.eur_minor))
    await expect(kRow).toContainText(gbp(figure('debtor_cleared')))
    await expect(kRow).toContainText(gbp(figure('receipt_gbp')))
    await expect(kRow).toContainText(fxSentence(figure('realised_fx'), fmt, functional))
    expect(figure('realised_fx'), 'K is a gain').toBeGreaterThan(0)
    const total = af.realised_fx_minor + figure('realised_fx')
    await expect(page.getByTestId('register-total')).toContainText(fxSentence(total, fmt, functional))
    await expect(page.getByTestId('ledger-7100')).toContainText(fxSentence(total, fmt, functional))
    await expect(page.getByTestId('register-check')).toHaveText('The register agrees to the ledger.')
    const companyApi = await apiAs(baseURL, D5_USERS.financialController)
    const company = await companyIdOf(companyApi, entity).finally(() => companyApi.dispose())
    const ledger = await apiGet<{ entries: { debit_minor: number; credit_minor: number }[] }>(page, `/ledger?company_id=${company}&account_code=7100&date_from=${monthStart}&date_to=${k.inputs.month_end_date}`)
    expect(
      ledger.entries.reduce((sum, entry) => sum + entry.credit_minor - entry.debit_minor, 0),
      'ledger 7100 movement (credit less debit)',
    ).toBe(total)
    await shot('20-realised-fx-register')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-realised-register')
  })

  await test.step('exposure for MCUK at the month end: the monetary exposure and the contract exposure (unbilled at signing and closing, movement, not posted)', async () => {
    await page.goto(`/treasury/exposure?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: 'Exposure' })).toBeVisible()
    await page.getByLabel('As at', { exact: true }).fill(k.inputs.month_end_date)
    await settled(page)
    const items = expectedItems()
    const assets = items.filter((item) => item.balanceMinor > 0).reduce((sum, item) => sum + item.balanceMinor, 0)
    const liabilities = items.filter((item) => item.balanceMinor < 0).reduce((sum, item) => sum - item.balanceMinor, 0)
    const carrying = items.reduce((sum, item) => sum + item.carryingMinor, 0)
    const currencyRow = rowWith(page.getByRole('region', { name: 'Currency exposure figures' }), contractCurrency)
    await expect(currencyRow).toHaveCount(1)
    await expect(currencyRow).toContainText(eur(assets))
    await expect(currencyRow).toContainText(eur(liabilities))
    await expect(currencyRow).toContainText(balanceText(assets - liabilities, contractCurrency, fmt))
    await expect(currencyRow).toContainText(balanceText(carrying, functional, fmt))
    await expect(currencyRow).toContainText(balanceText(convertHalfUp(assets - liabilities, e.inputs.closing_rate), functional, fmt))
    await expect(currencyRow).toContainText(e.inputs.closing_rate)
    await expect(page.getByRole('region', { name: 'Foreign-currency monetary items' }).locator('tbody tr')).toHaveCount(items.length)
    const contractRow = rowWith(page.getByRole('region', { name: 'Contract exposures' }), project.contract)
    await expect(contractRow).toHaveCount(1)
    await expect(contractRow).toContainText(eur(figure('unbilled_contract_value')))
    await expect(contractRow).toContainText(gbp(figure('unbilled_exposure_at_signing')))
    await expect(contractRow).toContainText(gbp(figure('unbilled_exposure_at_closing')))
    await expect(contractRow).toContainText(k.inputs.rate_at_signing)
    await expect(contractRow).toContainText(k.inputs.month_end_closing_rate)
    const movement = Object.entries(figures).find(([key]) => key.includes('not_posted'))
    if (!movement) throw new Error('The contract bar has no movement figure')
    await expect(page.getByTestId(`contract-movement-${project.contract}`)).toContainText(fxSentence(movement[1], fmt, functional))
    await expect(page.getByTestId(`contract-movement-${project.contract}`)).toContainText('(not posted)')
    await expect(page.getByRole('columnheader', { name: /Movement since signing/ })).toContainText('not posted')
    await shot('21-exposure')
    await expectNoSeriousAxe(page, testInfo, 'd5-fx-exposure')
  })
})
