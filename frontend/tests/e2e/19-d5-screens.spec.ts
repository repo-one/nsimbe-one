import { mkdirSync } from 'node:fs'
import path from 'node:path'
import { expect, test, type Locator, type Page } from '@playwright/test'
import { D3_USERS, decide, detailValue, expectNoOverflow, expectResult, field, forcePost, fxSentence, idFromUrl, inputAmount, moneyFormatter, openFromApprovals, shownDate, signInAs, statusBadge, switchUser } from './support/d3'
import { expectVisibleFocus, fullNameOf, tabTo } from './support/d4'
import { D5_USERS, apiAs, barK, companyIdOf, convertHalfUp, expectApiLines, expectFxJournalLines, revaluationLinesOf, type ExpectedLine } from './support/d5'
import { SCREENSHOT_DIR } from './support/paths'
import { apiGet, apiLogin, expectNoSeriousAxe, isMobile, money, settled } from './support/helpers'

/**
 * Day 5 screens at all four viewports (every Treasury tab: no horizontal overflow, axe, keyboard reachability; the restricted,
 * empty, group and error states) and, once per run in desktop-1920, the FX close journey on NON-BAR data in MPME: foreign balances
 * created through the app, the October revaluation prepared by mariam.alhashimi and approved AND POSTED by omar.haddad in the UI,
 * plus an FX transaction (and a rejected one) and a manual rate. The expected non-bar figures are computed in the test from the
 * displayed inputs with integer HALF_UP arithmetic, never hand-typed.
 *
 * Posting rules (docs/architecture/day-05-plan.md): nothing here posts before spec 16 (file order), nothing touches MCUK 1010 or MCUK
 * October, never EURGBP, and nothing is written in MIEG (specs 15 and 17 use MIEG as the empty entity; its Day 5 empty states are
 * only read here). The bar's E-J1 stays Proposed.
 */
const k = barK()
const entity = k.entity
const AS_AT = k.inputs.month_end_date
const MPME = 'MPME'
const baseUrlOf = (testInfo: { project: { use: { baseURL?: string } } }) => testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174'

// ---- helpers ------------------------------------------------------------------------------------------------------------------------------

/** "EUR 4,600.00 Dr" -> 460000, "...Cr" -> -460000, "AED 12.00" -> 1200. */
function parseSigned(text: string): number {
  const match = /([\d,]+\.\d{2})(?:\s*(Dr|Cr))?\s*$/.exec(text.trim())
  if (!match?.[1]) throw new Error(`No amount in "${text}"`)
  const minor = Number(match[1].replace(/[.,]/g, ''))
  return match[2] === 'Cr' ? -minor : minor
}

/** "Gain of AED 12.00" -> 1200, "Loss of ..." -> -1200, "No exchange difference" -> 0. */
function parseFx(text: string): number {
  if (/^No exchange difference/.test(text.trim())) return 0
  const match = /^(Gain|Loss) of .*?([\d,]+\.\d{2})\s*$/.exec(text.trim())
  if (!match?.[2]) throw new Error(`No gain or loss in "${text}"`)
  const minor = Number(match[2].replace(/[.,]/g, ''))
  return match[1] === 'Loss' ? -minor : minor
}

async function optionValue(select: Locator, text: string): Promise<string> {
  const option = select.locator('option', { hasText: text })
  await expect(option, `option "${text}"`).toHaveCount(1)
  return (await option.getAttribute('value')) ?? ''
}

interface ReadItem {
  account: string
  currency: string
  party: string
  reference: string
  balanceMinor: number
  carryingMinor: number
  rate: string
  revaluedMinor: number
  unrealisedMinor: number
}

/** The items of a revaluation preview or detail as displayed: the inputs, the rate and the displayed results. */
async function readItems(region: Locator): Promise<ReadItem[]> {
  const rows = region.locator('tbody tr')
  const items: ReadItem[] = []
  for (let index = 0; index < (await rows.count()); index += 1) {
    const row = rows.nth(index)
    const head = await row.locator('th').innerText()
    const [currency = '', party = '', reference = '', balance = '', carrying = '', rate = '', revalued = '', unrealised = ''] = await row.locator('td').allInnerTexts()
    items.push({
      account: /\b(\d{4})\b/.exec(head)?.[1] ?? '',
      currency: currency.trim(),
      party: party.trim().split(/\s+/)[0] ?? '',
      reference: reference.trim().split('\n')[0]?.trim() ?? '',
      balanceMinor: parseSigned(balance),
      carryingMinor: parseSigned(carrying),
      rate: rate.trim(),
      revaluedMinor: parseSigned(revalued),
      unrealisedMinor: parseFx(unrealised),
    })
  }
  return items
}

async function shot(page: Page, name: string, testInfo: { project: { name: string } }): Promise<void> {
  mkdirSync(SCREENSHOT_DIR, { recursive: true })
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `d5-${name}-${testInfo.project.name}.png`), animations: 'disabled', caret: 'hide' })
}

async function visit(page: Page, user: string, route: string): Promise<void> {
  await apiLogin(page, user)
  await page.goto(route)
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
  await settled(page)
  await page.evaluate(() => document.fonts.ready)
}

const rowIn = (region: Locator, ...texts: string[]): Locator => {
  let row = region.locator('tbody tr, li[data-testid="list-card"]')
  for (const text of texts) row = row.filter({ hasText: text })
  return row
}

// ---- The FX close journey on non-bar data, MPME (desktop-1920, once) -------------------------------------------------------------------

test('MPME FX close on non-bar data: foreign balances through the app, an FX transaction, a manual rate, the October revaluation prepared, approved and POSTED in the UI', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'State-changing Day 5 checks run once per run, in the desktop-1920 project (the database is shared by all projects)')
  test.setTimeout(900_000)
  const baseURL = baseUrlOf(testInfo)
  const evidence = async (name: string) => shot(page, `mpme-${name}`, testInfo)
  let fmt: (minor: number, code: string) => string = () => ''
  let functional = ''
  const names: Record<string, string> = {}
  const as = async (username: string) => {
    await switchUser(page, username)
    const formatter = await moneyFormatter(page, MPME)
    fmt = formatter.fmt
    functional = formatter.functional
    names[username] = await fullNameOf(page)
  }

  // Inputs of the journey (test data, not the bar): the dates are October 2026 in MPME.
  const invoiceDate = '2026-10-12'
  const receiptDate = '2026-10-19'
  const periodEnd = '2026-10-31'
  const invoiceMinor = 12_000_000 // USD 120,000.00
  const receiptMinor = 8_000_000 // USD 80,000.00, part of the invoice
  const sellMinor = 5_000_000 // USD 50,000.00 sold for euros
  const bankUsd = 'BA-ME-USD-01'
  const bankEur = 'BA-ME-EUR-01'

  // Look-ups through the API (their own sessions): the USD customer, a project, and the synthetic demo rates the journey uses.
  const lookup = await apiAs(baseURL, D5_USERS.mpmeTreasury)
  let customerCode = ''
  let projectCode = ''
  let usdAedInvoice = ''
  let usdAedReceipt = ''
  let tradeDate = ''
  let usdAed = ''
  let eurAed = ''
  let eurAedClosing = ''
  let usdAedClosing = ''
  let usdEur = ''
  try {
    const mpmeId = await companyIdOf(lookup, MPME)
    const customers = (await lookup.get<{ items: { code: string; name: string; currency_code: string; is_active: boolean }[] }>(`/customers?company_id=${mpmeId}&limit=200`)).items
    const usdCustomer = customers.find((customer) => customer.currency_code === 'USD' && customer.is_active)
    if (!usdCustomer) throw new Error('MPME has no active USD customer in the seed')
    customerCode = usdCustomer.code
    const projects = await lookup.get<{ id: number; code: string; name: string }[]>(`/projects?company_id=${mpmeId}`)
    projectCode = projects[0]?.code ?? ''
    if (!projectCode) throw new Error('MPME has no project in the seed')
    const rates = async (from: string, to: string, first: string, last: string) =>
      new Map((await lookup.get<{ items: { rate_date: string; rate: string }[] }>(`/exchange-rates?from=${from}&to=${to}&date_from=${first}&date_to=${last}&limit=100`)).items.map((row) => [row.rate_date, row.rate]))
    const usdAedRates = await rates('USD', 'AED', invoiceDate, periodEnd)
    const eurAedRates = await rates('EUR', 'AED', receiptDate, periodEnd)
    const usdEurRates = await rates('USD', 'EUR', receiptDate, periodEnd)
    usdAedInvoice = usdAedRates.get(invoiceDate) ?? ''
    usdAedReceipt = usdAedRates.get(receiptDate) ?? ''
    eurAedClosing = eurAedRates.get(periodEnd) ?? ''
    usdAedClosing = usdAedRates.get(periodEnd) ?? ''
    // A trade date after the receipt whose EUR rate differs from the closing rate, so the revaluation has something to adjust.
    for (let day = 20; day <= 30 && tradeDate === ''; day += 1) {
      const date = `2026-10-${String(day).padStart(2, '0')}`
      if (eurAedRates.get(date) && eurAedRates.get(date) !== eurAedClosing && usdAedRates.get(date) && usdEurRates.get(date)) {
        tradeDate = date
        eurAed = eurAedRates.get(date) ?? ''
        usdAed = usdAedRates.get(date) ?? ''
        usdEur = usdEurRates.get(date) ?? ''
      }
    }
    expect(usdAedInvoice && usdAedReceipt && eurAedClosing && usdAedClosing, 'the synthetic demo rates exist for the journey dates').toBeTruthy()
    expect(tradeDate, 'a trade date in 20-30 Oct 2026 with an EURAED rate different from the closing rate').not.toBe('')
  } finally {
    await lookup.dispose()
  }
  const buyMinor = convertHalfUp(sellMinor, usdEur)
  const buyFunctional = convertHalfUp(buyMinor, eurAed)
  const sellFunctional = convertHalfUp(sellMinor, usdAed)
  const realisedFx = buyFunctional - sellFunctional
  let invoiceNumber = ''
  let invoiceId = 0
  let receiptNumber = ''
  let transactionNumber = ''
  let transactionId = 0
  let revaluationNumber = ''
  let revaluationId = 0

  await test.step('rajesh.nair creates a USD customer invoice in MPME; ahmed.alzaabi approves it', async () => {
    await signInAs(page, D5_USERS.mpmeArOfficer)
    await page.goto(`/ar/invoices/new?entity=${MPME}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New customer invoice' })).toBeVisible()
    await settled(page)
    const header = page.getByRole('region', { name: 'Invoice', exact: true })
    await field(header, 'Customer').selectOption(customerCode)
    await field(header, 'Invoice date').fill(invoiceDate)
    await field(header, 'Description', false).fill('Progress claim, FX close journey (non-bar data)')
    const line = page.getByRole('group', { name: 'Line 1' })
    await field(line, 'Description').fill('Progress claim, FX close journey (non-bar data)')
    await field(line, 'Project').selectOption(projectCode)
    await field(line, 'Amount').fill(inputAmount(invoiceMinor))
    await expect(page.getByTestId('synthetic-rate')).toContainText(usdAedInvoice)
    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/ar\/invoices\/\d+/)
    invoiceId = idFromUrl(page, 'invoices')
    invoiceNumber = (await page.getByTestId('invoice-number').innerText()).trim()
    await decide(page, 'Submit for approval', `Submit invoice ${invoiceNumber} for approval?`, 'Submit for approval')
    await expect(statusBadge(page)).toHaveText('Awaiting approval')
    expect((await forcePost(page, `/customer-invoices/${invoiceId}/approve`)).status, 'the preparer approving').toBe(403)

    await as(D5_USERS.mpmeFinanceManager)
    await openFromApprovals(page, MPME, invoiceNumber)
    await decide(page, 'Approve', `Approve invoice ${invoiceNumber}?`, 'Approve and post')
    await expect(statusBadge(page)).toHaveText('Approved')
    await expectResult(page, 'approved and posted')
    await expect(page.getByTestId('outstanding')).toHaveText(fmt(invoiceMinor, 'USD'))
    await expect(page.getByTestId('carrying-amount')).toHaveText(fmt(convertHalfUp(invoiceMinor, usdAedInvoice), functional))
    await evidence('01-invoice-approved')
  })

  await test.step('rajesh.nair records a part receipt into BA-ME-USD-01; ahmed.alzaabi approves it (no exchange difference: the rate is the same)', async () => {
    await as(D5_USERS.mpmeArOfficer)
    await page.goto(`/ar/receipts/new?entity=${MPME}`)
    await expect(page.getByRole('heading', { level: 1, name: 'Record a customer receipt' })).toBeVisible()
    await settled(page)
    await field(page, 'Customer').selectOption(customerCode)
    await field(page, 'Receipt date').fill(receiptDate)
    await field(page, 'Amount received (USD)').fill(inputAmount(receiptMinor))
    await field(page, 'Payer reference').fill('E2E FX CLOSE')
    const bank = field(page, 'Bank account')
    await bank.selectOption(await optionValue(bank, `${bankUsd} - `))
    await page.getByLabel(`Allocate to invoice ${invoiceNumber}`, { exact: true }).fill(inputAmount(receiptMinor))
    await expect(page.getByTestId('allocation-state')).toHaveText('Fully allocated.')
    await page.getByRole('button', { name: 'Save as draft', exact: true }).click()
    await expect(page).toHaveURL(/\/ar\/receipts\/\d+/)
    receiptNumber = (await page.getByTestId('receipt-number').innerText()).trim()
    await expect(page.getByTestId('receipt-bank')).toContainText(bankUsd)
    await decide(page, 'Submit for approval', `Submit receipt ${receiptNumber} for approval?`, 'Submit for approval')
    await as(D5_USERS.mpmeFinanceManager)
    await openFromApprovals(page, MPME, receiptNumber)
    await decide(page, 'Approve', `Approve receipt ${receiptNumber}?`, 'Approve and post')
    await expect(statusBadge(page)).toHaveText('Approved')
    await expect(page.getByTestId('realised-fx')).toHaveText(fxSentence(convertHalfUp(receiptMinor, usdAedReceipt) - convertHalfUp(receiptMinor, usdAedInvoice), fmt, functional))
    await evidence('02-receipt-approved')
  })

  await test.step('mariam.alhashimi prepares an FX transaction USD to EUR (the preview is the journal worked out from the rates); omar.haddad approves and posts it', async () => {
    await as(D5_USERS.mpmeTreasury)
    await page.goto(`/treasury/transactions/new?entity=${MPME}`)
    await expect(page.getByRole('heading', { level: 1, name: 'New FX transaction' })).toBeVisible()
    await settled(page)
    const sell = field(page, 'Sell from')
    await sell.selectOption(await optionValue(sell, `${bankUsd} - `))
    await field(page, 'Amount sold').fill(inputAmount(sellMinor))
    const buy = field(page, 'Buy into')
    await buy.selectOption(await optionValue(buy, `${bankEur} - `))
    await field(page, 'Amount bought').fill(inputAmount(buyMinor))
    await field(page, 'Trade date').fill(tradeDate)
    await field(page, 'Reference', false).fill('FX close journey (non-bar data)')
    const expectedLines: ExpectedLine[] = [
      { line: 1, account: '1020', side: 'Dr', currency: 'EUR', transactionMinor: buyMinor, rate: eurAed, functionalMinor: buyFunctional, party: '', reference: '' },
      { line: 2, account: '1040', side: 'Cr', currency: 'USD', transactionMinor: sellMinor, rate: usdAed, functionalMinor: sellFunctional, party: '', reference: '' },
    ]
    if (realisedFx !== 0) expectedLines.push({ line: 3, account: '7100', side: realisedFx > 0 ? 'Cr' : 'Dr', currency: functional, transactionMinor: Math.abs(realisedFx), rate: '1.0000', functionalMinor: Math.abs(realisedFx), party: '', reference: '' })
    const preview = page.getByTestId('fxt-preview')
    await expect(preview).toBeVisible()
    const previewRows = preview.locator('tbody tr')
    await expect(previewRows).toHaveCount(expectedLines.length)
    for (const [index, line] of expectedLines.entries()) {
      const cells = previewRows.nth(index).locator('td')
      await expect(previewRows.nth(index).locator('th'), `preview line ${index + 1} account`).toContainText(line.account)
      await expect(cells.nth(0)).toHaveText(line.side === 'Dr' ? 'Debit (Dr)' : 'Credit (Cr)')
      await expect(cells.nth(1)).toHaveText(`${money(line.transactionMinor, '')} ${line.currency} @ ${line.rate}`)
      await expect(cells.nth(2)).toHaveText(fmt(line.functionalMinor, functional))
    }
    await expect(page.getByTestId('fxt-preview-fx')).toContainText(fxSentence(realisedFx, fmt, functional))
    await evidence('03-fx-transaction-form')
    await expectNoSeriousAxe(page, testInfo, 'd5-mpme-fx-transaction-form')
    await page.getByRole('button', { name: 'Prepare FX transaction', exact: true }).click()
    await expect(page).toHaveURL(/\/treasury\/transactions\/\d+/)
    transactionId = idFromUrl(page, 'transactions')
    transactionNumber = (await page.getByTestId('fx-transaction-number').innerText()).trim()
    expect(transactionNumber).toMatch(/^FXT-ME-2026-\d{4}$/)
    await expect(page.getByTestId('sod-note')).toContainText('You prepared this transaction, so you cannot approve it')
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    expect((await forcePost(page, `/fx-transactions/${transactionId}/approve`)).status, 'the preparer approving').toBe(403)
    await expect(detailValue(page, 'Sold')).toContainText(fmt(sellMinor, 'USD'))
    await expect(detailValue(page, 'Bought')).toContainText(fmt(buyMinor, 'EUR'))
    await evidence('04-fx-transaction-prepared')

    await as(D5_USERS.mpmeFinanceDirector)
    await openFromApprovals(page, MPME, transactionNumber)
    await decide(page, 'Approve', `Approve FX transaction ${transactionNumber}?`, 'Approve and post')
    await expectResult(page, `FX transaction ${transactionNumber} approved and posted`)
    await expect(page.getByText('Posted', { exact: true }).first()).toBeVisible()
    await expect(detailValue(page, 'Approved by')).toContainText(names[D5_USERS.mpmeFinanceDirector] ?? '')
    await expectFxJournalLines(page.getByRole('region', { name: 'FX transaction journal lines' }), expectedLines.map((line) => ({ ...line, reference: transactionNumber })), fmt, functional, 'FX transaction journal')
    await expect(page.getByTestId('fx-transaction-fx')).toContainText(fxSentence(realisedFx, fmt, functional))
    await evidence('05-fx-transaction-posted')
    await expectNoSeriousAxe(page, testInfo, 'd5-mpme-fx-transaction-posted')
  })

  await test.step('a second FX transaction is rejected with a reason: nothing is posted', async () => {
    await as(D5_USERS.mpmeTreasury)
    await page.goto(`/treasury/transactions/new?entity=${MPME}`)
    await settled(page)
    const sell = field(page, 'Sell from')
    await sell.selectOption(await optionValue(sell, `${bankUsd} - `))
    await field(page, 'Amount sold').fill(inputAmount(100_000))
    const buy = field(page, 'Buy into')
    await buy.selectOption(await optionValue(buy, `${bankEur} - `))
    await field(page, 'Amount bought').fill(inputAmount(convertHalfUp(100_000, usdEur)))
    await field(page, 'Trade date').fill(tradeDate)
    await page.getByRole('button', { name: 'Prepare FX transaction', exact: true }).click()
    await expect(page).toHaveURL(/\/treasury\/transactions\/\d+/)
    const rejectedNumber = (await page.getByTestId('fx-transaction-number').innerText()).trim()
    await as(D5_USERS.mpmeFinanceDirector)
    await openFromApprovals(page, MPME, rejectedNumber)
    await page.getByRole('button', { name: 'Reject', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: `Reject FX transaction ${rejectedNumber}?` })
    await expect(dialog).toBeVisible()
    await field(dialog, 'Reason').fill('Test of the rejection path: this conversion is not needed.')
    await dialog.getByRole('button', { name: 'Reject transaction', exact: true }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expectResult(page, `FX transaction ${rejectedNumber} rejected.`)
    await expect(page.getByRole('heading', { level: 2, name: /^Rejected by/ })).toBeVisible()
    await expect(detailValue(page, 'Journal')).toHaveText('Not posted')
    await evidence('06-fx-transaction-rejected')
  })

  await test.step('mariam.alhashimi enters a manual rate (insert-only, labelled Entered); a duplicate of a seeded rate is refused; there is no edit or delete', async () => {
    await as(D5_USERS.mpmeTreasury)
    await page.goto(`/treasury/rates?entity=${MPME}`)
    await expect(page.getByRole('heading', { level: 1, name: 'Currencies and rates' })).toBeVisible()
    await settled(page)
    const form = page.getByRole('form', { name: 'Add a rate' })
    await expect(form).toBeVisible()
    // A duplicate of a seeded pair and date is refused with a message at the date.
    await field(form, 'From currency').selectOption('EUR')
    await field(form, 'To currency').selectOption('AED')
    await field(form, 'Rate date').fill(periodEnd)
    await field(form, 'Rate').fill('4.0000')
    await form.getByRole('button', { name: 'Add rate', exact: true }).click()
    await expect(page.getByRole('alert').filter({ hasText: /already|exists|one rate/i }).first()).toBeVisible()
    // A new pair/date outside the seeded range is accepted.
    const manualDate = '2026-12-15'
    await field(form, 'Rate date').fill(manualDate)
    await field(form, 'Rate').fill('4.0150')
    await form.getByRole('button', { name: 'Add rate', exact: true }).click()
    await expectResult(page, `Rate EUR to AED for ${shownDate(manualDate)} added: 4.0150.`)
    await page.getByLabel('Source', { exact: true }).selectOption('manual')
    await page.getByLabel('From currency', { exact: true }).last().selectOption('EUR')
    await settled(page)
    const table = page.getByRole('region', { name: 'Exchange rate list' })
    const row = rowIn(table, shownDate(manualDate))
    await expect(row).toHaveCount(1)
    await expect(row).toContainText('EUR to AED')
    await expect(row).toContainText('4.0150')
    await expect(row).toContainText('Entered')
    await expect(row).toContainText(names[D5_USERS.mpmeTreasury] ?? '')
    await expect(page.getByRole('button', { name: /^(Edit|Delete)/ }), 'rates are insert-only: no edit or delete').toHaveCount(0)
    const api = await apiAs(baseURL, D5_USERS.mpmeTreasury)
    try {
      const posted = await api.get<{ items: { rate: string; source: string; rate_type: string }[] }>(`/exchange-rates?from=EUR&to=AED&date_from=${manualDate}&date_to=${manualDate}`)
      expect(posted.items).toHaveLength(1)
      expect(posted.items[0]).toMatchObject({ rate: '4.0150', source: 'manual', rate_type: 'daily' })
    } finally {
      await api.dispose()
    }
    await evidence('07-manual-rate-entered')
    await expectNoSeriousAxe(page, testInfo, 'd5-mpme-rates')
  })

  await test.step('mariam.alhashimi previews the MPME October revaluation: the figures are worked out from the displayed inputs and the closing rate (HALF_UP)', async () => {
    await page.goto(`/treasury/revaluations/new?entity=${MPME}`)
    await expect(page.getByRole('heading', { level: 1, name: 'Prepare a revaluation' })).toBeVisible()
    await settled(page)
    const period = field(page, 'Period')
    await period.selectOption(await optionValue(period, `ends ${shownDate(periodEnd)}`))
    await page.getByRole('button', { name: 'Preview revaluation', exact: true }).click()
    const preview = page.getByTestId('revaluation-preview')
    await expect(preview).toBeVisible()
    const items = await readItems(preview.getByRole('region', { name: 'Items to revalue' }))
    expect(items.map((item) => item.account), 'items in account order: the EUR bank, the USD bank, the USD debtor').toEqual(['1020', '1040', '1100'])
    // Inputs the journey itself created (not read back from the revaluation): the balances and carrying amounts.
    const [eurBank, usdBank, usdDebtor] = items
    if (!eurBank || !usdBank || !usdDebtor) throw new Error('The preview has fewer than three items')
    expect([eurBank.currency, usdBank.currency, usdDebtor.currency]).toEqual(['EUR', 'USD', 'USD'])
    expect(eurBank.party).toBe(bankEur)
    expect(usdBank.party).toBe(bankUsd)
    expect(usdDebtor.party).toBe(customerCode)
    expect(usdDebtor.reference).toBe(invoiceNumber)
    expect(eurBank.balanceMinor, 'EUR bank balance = what the FX transaction bought').toBe(buyMinor)
    expect(eurBank.carryingMinor, 'EUR bank carrying = the bought amount at the trade-date rate').toBe(buyFunctional)
    expect(usdBank.balanceMinor, 'USD bank balance = receipt less sale').toBe(receiptMinor - sellMinor)
    expect(usdBank.carryingMinor, 'USD bank carrying').toBe(convertHalfUp(receiptMinor, usdAedReceipt) - sellFunctional)
    expect(usdDebtor.balanceMinor, 'USD debtor = invoice less receipt').toBe(invoiceMinor - receiptMinor)
    expect(usdDebtor.carryingMinor, 'USD debtor carrying = invoice less the carrying cleared by the receipt').toBe(convertHalfUp(invoiceMinor, usdAedInvoice) - convertHalfUp(receiptMinor, usdAedInvoice))
    // The expected figures come from the journey's own inputs and the closing rates looked up through /exchange-rates (not from the screen).
    const closingRate: Record<string, string> = { EUR: eurAedClosing, USD: usdAedClosing }
    const expected = items.map((item) => {
      const rate = closingRate[item.currency] ?? ''
      const revalued = convertHalfUp(item.balanceMinor, rate)
      return { ...item, rate, revaluedMinor: revalued, unrealisedMinor: revalued - item.carryingMinor }
    })
    for (const [index, item] of items.entries()) {
      const want = expected[index]
      if (!want) throw new Error('No expected item')
      expect(item.rate, `${item.account} closing rate shown = the looked-up rate`).toBe(want.rate)
      expect(item.revaluedMinor, `${item.account} revalued = HALF_UP(balance x looked-up closing rate)`).toBe(want.revaluedMinor)
      expect(item.unrealisedMinor, `${item.account} unrealised = revalued - carrying`).toBe(want.unrealisedMinor)
    }
    expect(expected[0]?.unrealisedMinor, 'the EUR bank item needs an adjustment').not.toBe(0)
    const gain = expected.filter((item) => item.unrealisedMinor > 0).reduce((sum, item) => sum + item.unrealisedMinor, 0)
    const loss = expected.filter((item) => item.unrealisedMinor < 0).reduce((sum, item) => sum - item.unrealisedMinor, 0)
    await expect(preview.getByTestId('preview-items')).toContainText(String(expected.filter((item) => item.unrealisedMinor !== 0).length))
    await expect(preview.getByTestId('preview-gain')).toContainText(fmt(gain, functional))
    await expect(preview.getByTestId('preview-loss')).toContainText(fmt(loss, functional))
    await expect(preview.getByTestId('preview-net')).toContainText(fxSentence(gain - loss, fmt, functional))
    const lines = revaluationLinesOf(expected.map((item) => ({ account: item.account, currency: item.currency, rate: item.rate, unrealisedMinor: item.unrealisedMinor, party: item.party, reference: item.reference })), functional)
    await expectFxJournalLines(preview.getByRole('region', { name: 'Proposed revaluation journal lines' }), lines, fmt, functional, 'MPME preview journal')
    const dr = lines.filter((line) => line.side === 'Dr').reduce((sum, line) => sum + line.functionalMinor, 0)
    await expect(preview.getByTestId('journal-totals')).toContainText(`Total debits ${fmt(dr, functional)}, total credits ${fmt(dr, functional)}`)
    await evidence('08-revaluation-preview')
    await expectNoSeriousAxe(page, testInfo, 'd5-mpme-revaluation-preview')

    await preview.getByRole('button', { name: 'Prepare revaluation', exact: true }).click()
    await expect(page).toHaveURL(/\/treasury\/revaluations\/\d+/)
    revaluationId = idFromUrl(page, 'revaluations')
    revaluationNumber = (await page.getByTestId('revaluation-number').innerText()).trim()
    expect(revaluationNumber).toMatch(new RegExp(`^FXR-ME-${periodEnd.slice(0, 4)}-${periodEnd.slice(5, 7)}-\\d{2}$`))
    await expect(page.getByTestId('revaluation-status')).toHaveText('Proposed')
    await expect(page.getByTestId('sod-note')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
    await expectFxJournalLines(page.getByRole('region', { name: 'Revaluation journal lines' }), lines, fmt, functional, 'MPME detail journal')
    expect((await forcePost(page, `/fx-revaluations/${revaluationId}/approve`)).status, 'the preparer approving').toBe(403)
    // A second revaluation for the same period is refused while this one is live.
    await page.goto(`/treasury/revaluations/new?entity=${MPME}`)
    await settled(page)
    await field(page, 'Period').selectOption(await optionValue(field(page, 'Period'), `ends ${shownDate(periodEnd)}`))
    await page.getByRole('button', { name: 'Preview revaluation', exact: true }).click()
    await expect(page.getByTestId('revaluation-preview')).toBeVisible()
    await page.getByRole('button', { name: 'Prepare revaluation', exact: true }).click()
    await expect(page.getByRole('status').or(page.getByRole('alert')).filter({ hasText: /already|one revaluation|live|exists/i }).first()).toBeVisible()
    await evidence('09-revaluation-proposed-second-refused')

    await as(D5_USERS.mpmeFinanceDirector)
    await openFromApprovals(page, MPME, revaluationNumber)
    await expect(page.getByRole('button', { name: 'Approve', exact: true })).toBeVisible()
    await decide(page, 'Approve', `Approve revaluation ${revaluationNumber}?`, 'Approve and post')
    await expectResult(page, `Revaluation ${revaluationNumber} approved and posted`)
    await expect(page.getByTestId('revaluation-status')).toHaveText('Posted')
    await expect(detailValue(page, 'Approved by')).toContainText(names[D5_USERS.mpmeFinanceDirector] ?? '')
    await expect(detailValue(page, 'Journal')).not.toContainText('awaiting approval')
    await expect(page.getByRole('button', { name: /^(Approve|Reject)$/ })).toHaveCount(0)
    await evidence('10-revaluation-posted')
    await expectNoSeriousAxe(page, testInfo, 'd5-mpme-revaluation-posted')

    // The journal is posted through the ledger: open it from the revaluation and check it line by line through the API.
    const api = await apiAs(baseURL, D5_USERS.mpmeFinanceDirector)
    try {
      const reval = await api.get<{ status: string; journal_status: string; journal: { id: number }; net_unrealised_minor: number; journal_lines: Parameters<typeof expectApiLines>[0] }>(`/fx-revaluations/${revaluationId}`)
      expect(reval.status).toBe('posted')
      expect(reval.journal_status).toBe('posted')
      expect(reval.net_unrealised_minor).toBe(gain - loss)
      expectApiLines(reval.journal_lines, lines, 'MPME revaluation journal')
      const ledger = await api.get<{ closing_balance_minor: number }>(`/ledger?company_id=${await companyIdOf(api, MPME)}&account_code=7200`)
      expect(ledger.closing_balance_minor, 'ledger 7200 (credit-positive net gain shows as a negative debit balance)').toBe(-(gain - loss))
    } finally {
      await api.dispose()
    }
    await detailValue(page, 'Journal').getByRole('link').click()
    await expect(page).toHaveURL(/\/gl\/journals\/\d+/)
    await expect(statusBadge(page)).toHaveText('Posted')
    await evidence('11-revaluation-journal-posted')
  })

  await test.step('after posting: the EUR bank account carries the revalued amount, and a new preview shows no further adjustment', async () => {
    await as(D5_USERS.mpmeTreasury)
    await page.goto(`/treasury/cash?entity=${MPME}`)
    await expect(page.getByRole('heading', { level: 1, name: 'Cash position' })).toBeVisible()
    await page.getByLabel('As at', { exact: true }).fill(periodEnd)
    await settled(page)
    const eurRow = rowIn(page.getByRole('region', { name: `${MPME} bank accounts` }), bankEur)
    await expect(eurRow).toHaveCount(1)
    await expect(eurRow).toContainText(fmt(buyMinor, 'EUR'))
    await expect(eurRow).toContainText(fmt(convertHalfUp(buyMinor, eurAedClosing), functional))
    await evidence('12-cash-position-revalued')
    await page.goto(`/treasury/revaluations/new?entity=${MPME}`)
    await settled(page)
    const period = field(page, 'Period')
    await period.selectOption(await optionValue(period, `ends ${shownDate(periodEnd)}`))
    await page.getByRole('button', { name: 'Preview revaluation', exact: true }).click()
    const preview = page.getByTestId('revaluation-preview')
    await expect(preview).toBeVisible()
    for (const item of await readItems(preview.getByRole('region', { name: 'Items to revalue' }))) {
      expect(item.unrealisedMinor, `${item.account} needs no further adjustment after posting`).toBe(0)
      expect(item.carryingMinor, `${item.account} carrying is the revalued amount`).toBe(item.revaluedMinor)
    }
    await expect(preview.getByRole('button', { name: 'Prepare revaluation', exact: true })).toBeDisabled()
    await evidence('13-second-preview-no-adjustment')
  })

  await test.step('the realised-FX register in MPME traces the FX transaction to its 7100 line and agrees to the ledger', async () => {
    if (realisedFx === 0) return
    await as(D5_USERS.mpmeFinanceDirector)
    await page.goto(`/treasury/transactions?entity=${MPME}`)
    await expect(page.getByRole('heading', { level: 1, name: 'FX transactions' })).toBeVisible()
    await page.getByLabel('Register from', { exact: true }).fill('2026-10-01')
    await page.getByLabel('Register to', { exact: true }).fill(periodEnd)
    await settled(page)
    const row = rowIn(page.getByRole('region', { name: 'Realised FX register table' }), transactionNumber)
    await expect(row).toHaveCount(1)
    await expect(row).toContainText('FX transaction')
    await expect(row).toContainText(fxSentence(realisedFx, fmt, functional))
    await expect(page.getByTestId('register-check')).toHaveText('The register agrees to the ledger.')
    await expect(page.getByTestId('register-total')).toContainText(fxSentence(realisedFx, fmt, functional))
    await evidence('14-mpme-realised-register')
  })

})

// ---- Data the screens need (created by the bar journey 18 and the MPME journey above) ----------------------------------------------------------

interface Ids {
  mcukId: number
  mpmeId: number
  mcukRevaluation: number
  contract: number
  mpmeRevaluation: number
  mpmeTransaction: number
}

let cached: Ids | null = null

async function findIds(baseURL: string): Promise<Ids> {
  if (cached) return cached
  const richard = await apiAs(baseURL, D5_USERS.financialController)
  const omar = await apiAs(baseURL, D5_USERS.mpmeFinanceDirector)
  try {
    const must = <T,>(found: T | undefined, what: string): T => {
      if (found === undefined) throw new Error(`Ordering violated: ${what} does not exist yet. The Day 5 journeys (18-fx-bar-journey and the MPME journey of this file) must run first in the same run, in desktop-1920.`)
      return found
    }
    const mcukId = await companyIdOf(richard, entity)
    const mpmeId = await companyIdOf(omar, MPME)
    const revaluations = (await richard.get<{ items: { id: number; status: string }[] }>(`/fx-revaluations?company_id=${mcukId}`)).items
    const contracts = (await richard.get<{ items: { id: number; contract_number: string }[] }>(`/contracts?company_id=${mcukId}`)).items
    const mpmeRevaluations = (await omar.get<{ items: { id: number; status: string }[] }>(`/fx-revaluations?company_id=${mpmeId}`)).items
    const mpmeTransactions = (await omar.get<{ items: { id: number; status: string }[] }>(`/fx-transactions?company_id=${mpmeId}`)).items
    cached = {
      mcukId,
      mpmeId,
      mcukRevaluation: must(revaluations.find((row) => row.status === 'proposed')?.id, 'the Proposed MCUK October revaluation (E-J1)'),
      contract: must(contracts.find((row) => row.contract_number === k.inputs.project.contract)?.id, `contract ${k.inputs.project.contract}`),
      mpmeRevaluation: must(mpmeRevaluations.find((row) => row.status === 'posted')?.id, 'the posted MPME October revaluation'),
      mpmeTransaction: must(mpmeTransactions.find((row) => row.status === 'posted')?.id, 'a posted MPME FX transaction'),
    }
    return cached
  } finally {
    await Promise.all([richard.dispose(), omar.dispose()])
  }
}

// ---- Every Treasury tab and page at every viewport ----------------------------------------------------------------------------------------------

interface Screen {
  name: string
  user: string
  route: (ids: Ids) => string
  shot?: boolean
  ready: (page: Page, ids: Ids) => Promise<void>
}

const richard = D5_USERS.financialController
const harriet = D5_USERS.treasury
const omar = D5_USERS.mpmeFinanceDirector
const h1 = (name: string) => async (page: Page) => expect(page.getByRole('heading', { level: 1, name, exact: true })).toBeVisible()
const h2 = (name: string | RegExp) => async (page: Page) => expect(page.getByRole('heading', { level: 2, name })).toBeVisible()

const SCREENS: Screen[] = [
  { name: 'cash-position', user: richard, route: () => `/treasury/cash?entity=${entity}`, shot: true, ready: async (page) => expect(rowIn(page.getByRole('region', { name: `${entity} bank accounts` }).or(page.getByRole('list', { name: `${entity} bank accounts` })), k.inputs.receipt.bank_account)).toHaveCount(1) },
  { name: 'cash-position-group', user: D5_USERS.groupFd, route: () => '/treasury/cash?entity=GROUP', shot: true, ready: h2(/^Group total in /) },
  { name: 'rates', user: harriet, route: () => `/treasury/rates?entity=${entity}`, shot: true, ready: h2('Exchange rates') },
  { name: 'revaluations', user: richard, route: () => `/treasury/revaluations?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByRole('link', { name: /^FXR-UK-2026-10-/ })).toBeVisible() },
  { name: 'revaluation-new', user: harriet, route: () => `/treasury/revaluations/new?entity=${entity}`, ready: h1('Prepare a revaluation') },
  { name: 'revaluation-detail-proposed', user: richard, route: (ids) => `/treasury/revaluations/${ids.mcukRevaluation}?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByTestId('revaluation-status')).toHaveText('Proposed') },
  { name: 'revaluation-detail-posted-mpme', user: omar, route: (ids) => `/treasury/revaluations/${ids.mpmeRevaluation}?entity=${MPME}`, shot: true, ready: async (page) => expect(page.getByTestId('revaluation-status')).toHaveText('Posted') },
  { name: 'exposure', user: richard, route: () => `/treasury/exposure?entity=${entity}`, shot: true, ready: h2('Monetary exposure by currency') },
  { name: 'contracts', user: richard, route: () => `/treasury/contracts?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByRole('link', { name: k.inputs.project.contract, exact: true })).toBeVisible() },
  { name: 'contract-new', user: D5_USERS.projectAccountant, route: () => `/treasury/contracts/new?entity=${entity}`, ready: h1('Register a contract') },
  { name: 'contract-detail', user: richard, route: (ids) => `/treasury/contracts/${ids.contract}?entity=${entity}`, shot: true, ready: async (page) => expect(page.getByTestId('contract-number')).toHaveText(k.inputs.project.contract) },
  { name: 'fx-transactions', user: omar, route: () => `/treasury/transactions?entity=${MPME}`, shot: true, ready: async (page) => expect(page.getByRole('link', { name: /^FXT-ME-/ }).first()).toBeVisible() },
  { name: 'fx-transaction-new', user: D5_USERS.mpmeTreasury, route: () => `/treasury/transactions/new?entity=${MPME}`, ready: h1('New FX transaction') },
  { name: 'fx-transaction-detail', user: omar, route: (ids) => `/treasury/transactions/${ids.mpmeTransaction}?entity=${MPME}`, shot: true, ready: async (page) => expect(page.getByTestId('fx-transaction-number')).toBeVisible() },
  { name: 'liquidity', user: richard, route: () => `/treasury/liquidity?entity=${entity}`, shot: true, ready: h2('Assumptions') },
  { name: 'intercompany', user: harriet, route: () => `/treasury/intercompany?entity=${entity}`, shot: true, ready: h1('Intercompany') },
  { name: 'intercompany-new', user: harriet, route: () => `/treasury/intercompany/new?entity=${entity}`, ready: h1('New intercompany transfer') },
  { name: 'approvals-treasury', user: richard, route: () => `/approvals?entity=${entity}`, shot: true, ready: h2('FX revaluations (1)') },
]

for (const screen of SCREENS) {
  test(`d5 ${screen.name}: renders, no horizontal page overflow, no serious axe violation`, async ({ page }, testInfo) => {
    const ids = await findIds(baseUrlOf(testInfo))
    await visit(page, screen.user, screen.route(ids))
    await expect(page.getByTestId('restricted-state'), `${screen.name} is not restricted for ${screen.user}`).toHaveCount(0)
    if (screen.name === 'contract-detail') {
      // As at defaults to today (no EURGBP rate exists for that date by design): the summary says which rate is missing, and the
      // page works at the month end. Observation for P7: this is shown as a load failure ("Could not load ...") with a Retry.
      await expect(page.getByRole('alert').filter({ hasText: /No exchange rate for EUR to GBP on/ })).toBeVisible()
      await page.getByLabel('As at', { exact: true }).fill(AS_AT)
      await settled(page)
    }
    await expect(page.getByRole('alert').filter({ hasText: /Could not load|could not be loaded|went wrong/i }), `${screen.name} loaded without an error`).toHaveCount(0)
    await screen.ready(page, ids)
    await expectNoOverflow(page, screen.name)
    await expectNoSeriousAxe(page, testInfo, `d5-${screen.name}`)
    if (screen.shot) await shot(page, screen.name, testInfo)
  })
}

test('d5 the date-driven tabs at the month end: exposure, contract summary, liquidity and cash show their figures at this width', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  const narrow = isMobile(testInfo)
  for (const [name, route, ready] of [
    ['exposure-month-end', `/treasury/exposure?entity=${entity}`, async () => expect(page.getByRole('region', { name: 'Contract exposures' }).or(page.getByRole('list', { name: 'Contract exposures' }))).toBeVisible()],
    ['contract-summary-month-end', `/treasury/contracts/${ids.contract}?entity=${entity}`, async () => expect(page.getByTestId('fx-summary')).toBeVisible()],
    ['liquidity-month-end', `/treasury/liquidity?entity=${entity}`, async () => expect(page.getByTestId('liquidity-EUR').or(page.getByTestId('liquidity-GBP')).first()).toBeVisible()],
    ['cash-month-end', `/treasury/cash?entity=${entity}`, async () => expect(page.getByTestId(`cash-company-${entity}`)).toBeVisible()],
  ] as const) {
    await visit(page, richard, route)
    await page.getByLabel('As at', { exact: true }).fill(AS_AT)
    await settled(page)
    await ready()
    await expectNoOverflow(page, name)
    await expectNoSeriousAxe(page, testInfo, `d5-${name}`)
    if (name === 'contract-summary-month-end') {
      await expect(page.locator('[data-testid^="figure-"]')).toHaveCount(Object.keys(k.expected.figures).length)
      if (narrow) await expect(page.getByTestId('fx-summary')).toBeVisible()
    }
    if (name === 'exposure-month-end' || name === 'contract-summary-month-end') await shot(page, name, testInfo)
  }
})

// ---- Restricted: a role without the permission sees the restricted state, never the data -----------------------------------------------------------

const RESTRICTED = [
  { name: 'cash-ap-officer', user: D3_USERS.apOfficer, route: '/treasury/cash', entity },
  { name: 'revaluations-ap-officer', user: D3_USERS.apOfficer, route: '/treasury/revaluations', entity },
  { name: 'exposure-ap-officer', user: D3_USERS.apOfficer, route: '/treasury/exposure', entity },
  { name: 'contracts-ap-officer', user: D3_USERS.apOfficer, route: '/treasury/contracts', entity },
  { name: 'liquidity-ap-officer', user: D3_USERS.apOfficer, route: '/treasury/liquidity', entity },
  { name: 'cash-project-manager', user: D5_USERS.projectManager, route: '/treasury/cash', entity },
  { name: 'cash-employee', user: D5_USERS.employee, route: '/treasury/cash', entity: MPME },
  { name: 'contracts-employee', user: D5_USERS.employee, route: '/treasury/contracts', entity: MPME },
  { name: 'revaluation-new-project-accountant', user: D5_USERS.projectAccountant, route: '/treasury/revaluations/new', entity },
  { name: 'contract-new-project-manager', user: D5_USERS.projectManager, route: '/treasury/contracts/new', entity },
  { name: 'fx-transaction-new-controller', user: richard, route: '/treasury/transactions/new', entity },
  { name: 'intercompany-new-project-accountant', user: D5_USERS.projectAccountant, route: '/treasury/intercompany/new', entity },
]

for (const screen of RESTRICTED) {
  test(`d5 restricted: ${screen.name} shows the restricted state`, async ({ page }, testInfo) => {
    await visit(page, screen.user, `${screen.route}?entity=${screen.entity}`)
    const restricted = page.getByTestId('restricted-state')
    await expect(restricted).toBeVisible()
    await expect(restricted).toContainText('is restricted')
    await expect(page.getByTestId('revaluation-preview')).toHaveCount(0)
    await expectNoOverflow(page, `restricted ${screen.name}`)
    await expectNoSeriousAxe(page, testInfo, `d5-restricted-${screen.name}`)
    if (screen.name === 'cash-ap-officer') await shot(page, 'restricted-cash', testInfo)
  })
}

test('d5 restricted: the server refuses Day 5 data to roles without the right (403, nothing is sent)', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await apiLogin(page, D3_USERS.apOfficer)
  for (const route of [`/fx-revaluations?company_id=${ids.mcukId}`, `/fx-transactions?company_id=${ids.mcukId}`, `/fx-exposure?company_id=${ids.mcukId}&as_at=${AS_AT}`, `/treasury/cash-position?company_id=${ids.mcukId}&as_at=${AS_AT}`, `/contracts?company_id=${ids.mcukId}`]) {
    expect((await page.request.get(`/api/v1${route}`)).status(), `GET ${route} as an AP officer`).toBe(403)
  }
  // Preparing or approving needs its own right: the project accountant may register contracts but not prepare a revaluation.
  await apiLogin(page, D5_USERS.projectAccountant)
  expect((await forcePost(page, '/fx-revaluations/preview', { company_id: ids.mcukId, period_id: 1 })).status).toBe(403)
  await apiLogin(page, D5_USERS.auditor)
  expect((await forcePost(page, `/fx-revaluations/${ids.mcukRevaluation}/approve`)).status, 'an auditor approving').toBe(403)
})

// One test per actor: each stays well inside the timeout (every visit signs in again).
test('d5 permissions: the auditor sees the proposed revaluation read-only, with no Prepare and no Register', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, D5_USERS.auditor, `/treasury/revaluations/${ids.mcukRevaluation}?entity=${entity}`)
  await expect(page.getByTestId('revaluation-status')).toHaveText('Proposed')
  await expect(page.getByRole('button', { name: /^(Approve|Reject)$/ })).toHaveCount(0)
  await page.goto(`/treasury/revaluations?entity=${entity}`)
  await settled(page)
  await expect(page.getByRole('link', { name: 'Prepare a revaluation' })).toHaveCount(0)
  await page.goto(`/treasury/contracts?entity=${entity}`)
  await settled(page)
  await expect(page.getByRole('link', { name: 'Register a contract' })).toHaveCount(0)
})

test('d5 permissions: the project manager reads contracts but cannot register one', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, D5_USERS.projectManager, `/treasury/contracts?entity=${entity}`)
  await expect(page.getByRole('link', { name: k.inputs.project.contract, exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Register a contract' })).toHaveCount(0)
})

test('d5 permissions: the treasury analyst is offered Prepare a revaluation', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, harriet, `/treasury/revaluations?entity=${entity}`)
  await expect(page.getByRole('link', { name: 'Prepare a revaluation' })).toBeVisible()
})

test('d5 permissions: the controller approves but is not offered a new FX transaction', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, richard, `/treasury/transactions?entity=${entity}`)
  await expect(page.getByRole('link', { name: 'New FX transaction' })).toHaveCount(0)
})

test('d5 permissions: the MPME treasury analyst is offered a new FX transaction', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, D5_USERS.mpmeTreasury, `/treasury/transactions?entity=${MPME}`)
  await expect(page.getByRole('link', { name: 'New FX transaction' })).toBeVisible()
  await shot(page, 'permissions-fx-transactions', testInfo)
})

// ---- Empty states on an entity with no Day 5 data (MIEG: read only, nothing is ever written there) ------------------------------------------------

const EMPTY = [
  { name: 'revaluations', route: '/treasury/revaluations', text: 'No revaluations yet' },
  { name: 'contracts', route: '/treasury/contracts', text: 'No contracts yet' },
  { name: 'fx-transactions', route: '/treasury/transactions', text: 'No FX transactions yet' },
  { name: 'intercompany', route: '/treasury/intercompany', text: 'No intercompany transfers yet' },
  { name: 'exposure', route: '/treasury/exposure', text: 'No foreign-currency monetary items' },
]

for (const empty of EMPTY) {
  test(`d5 empty state: ${empty.name} in MIEG says there is nothing yet`, async ({ page }, testInfo) => {
    await visit(page, D5_USERS.groupFd, `${empty.route}?entity=MIEG`)
    await expect(page.getByText(empty.text).first()).toBeVisible()
    await expect(page.getByTestId('restricted-state')).toHaveCount(0)
    await expectNoOverflow(page, `empty ${empty.name}`)
    await expectNoSeriousAxe(page, testInfo, `d5-empty-${empty.name}`)
    if (empty.name === 'revaluations') await shot(page, 'empty-revaluations', testInfo)
  })
}

test('d5 empty state: the MIEG register, liquidity and cash position have no postings but still render their structure', async ({ page }, testInfo) => {
  await visit(page, D5_USERS.groupFd, '/treasury/transactions?entity=MIEG')
  await expect(page.getByText('No realised FX in this range')).toBeVisible()
  await expect(page.getByTestId('register-check')).toHaveText('The register agrees to the ledger.')
  await expectNoSeriousAxe(page, testInfo, 'd5-empty-register')
  await visit(page, D5_USERS.groupFd, '/treasury/liquidity?entity=MIEG')
  await expect(page.getByRole('heading', { level: 2, name: 'Assumptions' })).toBeVisible()
  await expectNoOverflow(page, 'empty liquidity')
  await expectNoSeriousAxe(page, testInfo, 'd5-empty-liquidity')
  await visit(page, D5_USERS.groupFd, '/treasury/cash?entity=MIEG')
  await expect(page.getByTestId('cash-company-MIEG')).toBeVisible()
  await expectNoSeriousAxe(page, testInfo, 'd5-empty-cash')
})

// ---- Group view: the cash position shows the group; every other tab asks for an entity ----------------------------------------------------------------

const GROUP_PAGES = ['/treasury/rates', '/treasury/revaluations', '/treasury/exposure', '/treasury/contracts', '/treasury/transactions', '/treasury/liquidity', '/treasury/intercompany']

for (const route of GROUP_PAGES) {
  test(`d5 group view: ${route} asks for an entity`, async ({ page }, testInfo) => {
    await visit(page, D5_USERS.groupFd, `${route}?entity=GROUP`)
    await expect(page.getByRole('heading', { level: 2, name: 'Choose an entity' })).toBeVisible()
    const companies = await apiGet<{ code: string }[]>(page, '/companies')
    for (const company of companies) await expect(page.getByRole('link', { name: new RegExp(`^${company.code} - `) })).toBeVisible()
    await expectNoOverflow(page, `group ${route}`)
    await expectNoSeriousAxe(page, testInfo, `d5-group-${route.slice(1).replaceAll('/', '-')}`)
  })
}

test('d5 group view: the cash position shows every entity in its own currency and a group total only when every rate exists', async ({ page }, testInfo) => {
  await visit(page, D5_USERS.groupFd, '/treasury/cash?entity=GROUP')
  const companies = await apiGet<{ code: string }[]>(page, '/companies')
  for (const company of companies) await expect(page.getByTestId(`cash-company-${company.code}`)).toBeVisible()
  const total = page.getByTestId('group-total')
  await expect(total).toBeVisible()
  await expect(total).toContainText(/Group total in [A-Z]{3}/)
  await expect(page.getByTestId('synthetic-note')).toContainText('synthetic')
  await expectNoOverflow(page, 'group cash')
  await expectNoSeriousAxe(page, testInfo, 'd5-group-cash')
})

// ---- Error state: a failed load says so and Retry loads it -----------------------------------------------------------------------------------------------

test('d5 error state: a failed revaluations load says so and Retry recovers', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await apiLogin(page, richard)
  let failing = true
  await page.route('**/api/v1/fx-revaluations?*', async (route) => {
    if (failing) await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: { code: 'internal_error', message: 'Something went wrong.' } }) })
    else await route.continue()
  })
  await page.goto(`/treasury/revaluations?entity=${entity}`)
  const alert = page.getByRole('alert').filter({ hasText: 'Could not load revaluations' })
  await expect(alert).toBeVisible()
  await expectNoOverflow(page, 'error state')
  await expectNoSeriousAxe(page, testInfo, 'd5-error-revaluations')
  await shot(page, 'error-revaluations', testInfo)
  failing = false
  await alert.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByRole('link', { name: /^FXR-UK-2026-10-/ })).toBeVisible()
  await expect(alert).toHaveCount(0)
})

// ---- Keyboard ------------------------------------------------------------------------------------------------------------------------------------------------------

test('d5 keyboard: the Treasury section tabs are reached with Tab and opened with Enter', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, richard, `/treasury/cash?entity=${entity}`)
  const tab = page.getByRole('navigation', { name: 'FX and Treasury sections' }).getByRole('link', { name: 'Revaluation', exact: true })
  await tabTo(page, tab, 150)
  await expectVisibleFocus(tab, 'Revaluation tab')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1, name: 'Revaluation' })).toBeVisible()
  await expect(page).toHaveURL(/\/treasury\/revaluations/)
})

test('d5 keyboard: Prepare a revaluation, the period and Preview are all operable by keyboard', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, harriet, `/treasury/revaluations?entity=${entity}`)
  const prepare = page.getByRole('link', { name: 'Prepare a revaluation' })
  await tabTo(page, prepare, 150)
  await expectVisibleFocus(prepare, 'Prepare a revaluation')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1, name: 'Prepare a revaluation' })).toBeVisible()
  await settled(page)
  const period = field(page, 'Period')
  await tabTo(page, period, 40)
  await expectVisibleFocus(period, 'Period select')
  await period.selectOption(await optionValue(period, `ends ${shownDate(AS_AT)}`))
  const previewButton = page.getByRole('button', { name: 'Preview revaluation', exact: true })
  await tabTo(page, previewButton, 6)
  await expectVisibleFocus(previewButton, 'Preview revaluation')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('revaluation-preview')).toBeVisible()
  // Nothing was prepared: the list still holds only the bar's one revaluation.
  const ids = await findIds(baseUrlOf(testInfo))
  const list = await apiGet<{ total: number }>(page, `/fx-revaluations?company_id=${ids.mcukId}`)
  expect(list.total).toBe(1)
})

test('d5 keyboard: the approver reaches Approve on the proposed revaluation; its confirmation opens with Enter and closes with Escape (nothing is approved)', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, richard, `/treasury/revaluations/${ids.mcukRevaluation}?entity=${entity}`)
  const approve = page.getByRole('button', { name: 'Approve', exact: true })
  await tabTo(page, approve, 150)
  await expectVisibleFocus(approve, 'Approve')
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: /^Approve revaluation FXR-UK-2026-10-\d+\?$/ })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('posts the revaluation journal unchanged')
  await expectNoSeriousAxe(page, testInfo, 'd5-approve-dialog')
  await shot(page, 'approve-dialog-not-confirmed', testInfo)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByTestId('revaluation-status')).toHaveText('Proposed')
  const reval = await apiGet<{ status: string }>(page, `/fx-revaluations/${ids.mcukRevaluation}`)
  expect(reval.status, 'E-J1 stays Proposed in the shared database').toBe('proposed')
})

test('d5 keyboard: the add-rate form is tabbable in order to the Add rate button, with a visible focus', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, D5_USERS.mpmeTreasury, `/treasury/rates?entity=${MPME}`)
  const form = page.getByRole('form', { name: 'Add a rate' })
  await field(form, 'From currency').focus()
  for (const label of ['To currency', 'Rate date', 'Rate type', 'Rate']) {
    const control = field(form, label)
    await tabTo(page, control, 8)
    await expectVisibleFocus(control, label)
  }
  const add = form.getByRole('button', { name: 'Add rate', exact: true })
  await tabTo(page, add, 6)
  await expectVisibleFocus(add, 'Add rate button')
})

test('d5 touch targets (390 px): the section tabs and the main actions are at least 44 px tall', async ({ page }, testInfo) => {
  test.skip(!isMobile(testInfo), 'Narrow screens only')
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, richard, `/treasury/revaluations/${ids.mcukRevaluation}?entity=${entity}`)
  const tabs = page.getByRole('navigation', { name: 'FX and Treasury sections' }).getByRole('link')
  for (const link of await tabs.all()) {
    const box = await link.boundingBox()
    expect(box?.height ?? 0, `${await link.innerText()} tab is at least 44px tall`).toBeGreaterThanOrEqual(43.5)
  }
  for (const name of ['Approve', 'Reject']) {
    const button = page.getByRole('button', { name, exact: true })
    await button.scrollIntoViewIfNeeded()
    const box = await button.boundingBox()
    expect(box?.height ?? 0, `${name} is at least 44px tall`).toBeGreaterThanOrEqual(43.5)
  }
  // Narrow screens show the items as cards, never a clipped table.
  await expect(page.getByRole('list', { name: 'Revalued items' }).locator('li[data-testid="list-card"]')).toHaveCount(3)
})

