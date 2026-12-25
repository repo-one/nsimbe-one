import { mkdirSync } from 'node:fs'
import path from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { D3_USERS, expectNoOverflow } from './support/d3'
import { SCREENSHOT_DIR } from './support/paths'
import { apiGet, apiLogin, expectNoSeriousAxe, settled, type ApiCompany } from './support/helpers'
import { loadScenarioA, loadScenarioB, loadScenarioC } from './support/scenarios'

/**
 * Day 3 screens at all four viewports: Accounts Payable, Procurement, contractors, timesheets, Approvals and Accounts
 * Receivable. Each page renders without sideways page scroll and with no serious or critical axe violation; the empty,
 * restricted and group-view states are checked as well. Identifiers of the documents to open come from the bar YAML.
 *
 * File order puts this after the bar journeys, and the journeys run in desktop-1920 (the first project), so by the time
 * any viewport gets here the database holds the three bar scenarios. These checks are read-only. When the bar documents
 * do not exist (this file run alone), the detail pages fail loudly instead of being skipped.
 *
 * Empty states are checked on MIEG: the journeys only post to MCUK, so MIEG keeps the fresh seed's empty sub-ledgers
 * whatever ran before.
 */
const a = loadScenarioA()
const b = loadScenarioB()
const c = loadScenarioC()
const entity = a.entity
const emptyEntity = 'MIEG'

interface Ids {
  companyId: number
  invoice: number
  selfBill: number
  po: number
  batch: number
  timesheet: number
  customerInvoice: number
  receipt: number
  supplier: number
  customer: number
  contractor: number
}

let cached: Ids | null = null

async function findIds(page: Page): Promise<Ids> {
  if (cached) return cached
  await apiLogin(page, D3_USERS.financialController)
  const companies = await apiGet<ApiCompany[]>(page, '/companies')
  const company = companies.find((candidate) => candidate.code === entity)
  if (!company) throw new Error(`Company ${entity} not found`)
  const list = async <T>(route: string): Promise<T[]> => (await apiGet<{ items: T[] }>(page, `${route}${route.includes('?') ? '&' : '?'}company_id=${company.id}&limit=200`)).items
  const must = <T extends { id: number }>(rows: T[], match: (row: T) => boolean, what: string): number => {
    const found = rows.find(match)
    if (!found) throw new Error(`Ordering violated: ${what} does not exist yet. The Day 3 bar journeys (12, 13, 14) must run first in the same run.`)
    return found.id
  }
  const invoices = await list<{ id: number; supplier_invoice_number: string }>('/supplier-invoices')
  const supplier = await list<{ id: number; code: string }>('/suppliers')
  const customers = await list<{ id: number; code: string }>('/customers')
  const contractors = await list<{ id: number; code: string }>('/contractors')
  cached = {
    companyId: company.id,
    invoice: must(invoices, (row) => row.supplier_invoice_number === a.inputs.supplier_invoice.id, `supplier invoice ${a.inputs.supplier_invoice.id}`),
    selfBill: must(invoices, (row) => row.supplier_invoice_number === b.inputs.payable_document.id, `self-bill ${b.inputs.payable_document.id}`),
    po: must(await list<{ id: number; po_number: string }>('/purchase-orders'), (row) => row.po_number === a.inputs.purchase_order.id, `purchase order ${a.inputs.purchase_order.id}`),
    batch: must(await list<{ id: number; batch_number: string }>('/payment-batches'), () => true, 'a payment batch'),
    timesheet: must(await list<{ id: number; timesheet_number: string }>('/timesheets'), (row) => row.timesheet_number === b.inputs.timesheet.id, `timesheet ${b.inputs.timesheet.id}`),
    customerInvoice: must(await list<{ id: number; invoice_number: string }>('/customer-invoices'), (row) => row.invoice_number === c.inputs.invoice.id, `customer invoice ${c.inputs.invoice.id}`),
    receipt: must(await list<{ id: number }>('/customer-receipts'), () => true, 'a customer receipt'),
    supplier: must(supplier, (row) => row.code === a.inputs.supplier.code, `supplier ${a.inputs.supplier.code}`),
    customer: must(customers, (row) => row.code === c.inputs.customer.code, `customer ${c.inputs.customer.code}`),
    contractor: must(contractors, (row) => row.code === b.inputs.contractor.code, `contractor ${b.inputs.contractor.code}`),
  }
  return cached
}

interface Screen {
  name: string
  user: string
  route: (ids: Ids) => string
  /** The page has a screenshot per viewport in the evidence folder. */
  shot?: boolean
}

const ap = D3_USERS.financialController
const SCREENS: Screen[] = [
  // Accounts Payable
  { name: 'ap-invoices', user: ap, route: () => `/ap/invoices?entity=${entity}`, shot: true },
  { name: 'ap-invoice-detail', user: ap, route: (ids) => `/ap/invoices/${ids.invoice}?entity=${entity}`, shot: true },
  { name: 'ap-self-bill-detail', user: ap, route: (ids) => `/ap/invoices/${ids.selfBill}?entity=${entity}` },
  { name: 'ap-invoice-new', user: D3_USERS.apOfficer, route: () => `/ap/invoices/new?entity=${entity}`, shot: true },
  { name: 'ap-credit-notes', user: ap, route: () => `/ap/credit-notes?entity=${entity}` },
  { name: 'ap-credit-note-new', user: D3_USERS.apOfficer, route: (ids) => `/ap/credit-notes/new?entity=${entity}&invoice=${ids.invoice}` },
  { name: 'ap-payment-batches', user: ap, route: () => `/ap/payment-batches?entity=${entity}` },
  { name: 'ap-payment-batch-detail', user: ap, route: (ids) => `/ap/payment-batches/${ids.batch}?entity=${entity}`, shot: true },
  { name: 'ap-payment-batch-new', user: D3_USERS.apOfficer, route: () => `/ap/payment-batches/new?entity=${entity}` },
  { name: 'ap-suppliers', user: ap, route: () => `/ap/suppliers?entity=${entity}` },
  { name: 'ap-supplier-detail', user: ap, route: (ids) => `/ap/suppliers/${ids.supplier}?entity=${entity}` },
  { name: 'ap-supplier-new', user: D3_USERS.apOfficer, route: () => `/ap/suppliers/new?entity=${entity}` },
  // Contractors and timesheets
  { name: 'ap-contractors', user: ap, route: () => `/ap/contractors?entity=${entity}` },
  { name: 'ap-contractor-detail', user: ap, route: (ids) => `/ap/contractors/${ids.contractor}?entity=${entity}` },
  { name: 'ap-contractor-new', user: D3_USERS.poPreparer, route: () => `/ap/contractors/new?entity=${entity}` },
  { name: 'ap-assignment-new', user: D3_USERS.poPreparer, route: () => `/ap/contractors/assignments/new?entity=${entity}` },
  { name: 'ap-timesheets', user: ap, route: () => `/ap/timesheets?entity=${entity}` },
  { name: 'ap-timesheet-detail', user: ap, route: (ids) => `/ap/timesheets/${ids.timesheet}?entity=${entity}`, shot: true },
  { name: 'ap-timesheet-new', user: D3_USERS.poPreparer, route: () => `/ap/timesheets/new?entity=${entity}` },
  // Procurement and approvals
  { name: 'procurement-purchase-orders', user: ap, route: () => `/procurement/purchase-orders?entity=${entity}`, shot: true },
  { name: 'procurement-po-detail', user: ap, route: (ids) => `/procurement/purchase-orders/${ids.po}?entity=${entity}`, shot: true },
  { name: 'procurement-po-new', user: D3_USERS.apOfficer, route: () => `/procurement/purchase-orders/new?entity=${entity}` },
  { name: 'approvals', user: ap, route: () => `/approvals?entity=${entity}` },
  // Accounts Receivable
  { name: 'ar-invoices', user: ap, route: () => `/ar/invoices?entity=${entity}`, shot: true },
  { name: 'ar-invoice-detail', user: ap, route: (ids) => `/ar/invoices/${ids.customerInvoice}?entity=${entity}`, shot: true },
  { name: 'ar-invoice-new', user: D3_USERS.arOfficer, route: () => `/ar/invoices/new?entity=${entity}` },
  { name: 'ar-receipts', user: ap, route: () => `/ar/receipts?entity=${entity}` },
  { name: 'ar-receipt-detail', user: ap, route: (ids) => `/ar/receipts/${ids.receipt}?entity=${entity}` },
  { name: 'ar-receipt-new', user: D3_USERS.arOfficer, route: () => `/ar/receipts/new?entity=${entity}` },
  { name: 'ar-ageing', user: ap, route: () => `/ar/ageing?entity=${entity}&as_at=${c.inputs.receipt.date}`, shot: true },
  { name: 'ar-customers', user: ap, route: () => `/ar/customers?entity=${entity}` },
  { name: 'ar-customer-detail', user: ap, route: (ids) => `/ar/customers/${ids.customer}?entity=${entity}` },
  { name: 'ar-customer-statement', user: ap, route: (ids) => `/ar/customers/${ids.customer}/statement?entity=${entity}` },
  { name: 'ar-customer-new', user: D3_USERS.arOfficer, route: () => `/ar/customers/new?entity=${entity}` },
]

async function visit(page: Page, user: string, route: string): Promise<void> {
  await apiLogin(page, user)
  await page.goto(route)
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
  await settled(page)
  await page.evaluate(() => document.fonts.ready)
}

for (const screen of SCREENS) {
  test(`d3 ${screen.name}: renders, no horizontal page overflow, no serious axe violation`, async ({ page }, testInfo) => {
    const ids = await findIds(page)
    await visit(page, screen.user, screen.route(ids))
    await expect(page.getByTestId('restricted-state'), `${screen.name} is not restricted for ${screen.user}`).toHaveCount(0)
    await expect(page.getByRole('alert').filter({ hasText: /could not be loaded|went wrong/i }), `${screen.name} loaded without an error`).toHaveCount(0)
    await expectNoOverflow(page, screen.name)
    await expectNoSeriousAxe(page, testInfo, `d3-${screen.name}`)
    if (screen.shot) {
      mkdirSync(SCREENSHOT_DIR, { recursive: true })
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, `d3-${screen.name}-${testInfo.project.name}.png`), animations: 'disabled', caret: 'hide' })
    }
  })
}

// ---- Empty states: the fresh seed's entity (MIEG) has no sub-ledger documents ----------------------------------------

const EMPTY_LISTS = [
  { name: 'ap-invoices', route: '/ap/invoices', what: 'supplier invoices' },
  { name: 'ap-credit-notes', route: '/ap/credit-notes', what: 'credit notes' },
  { name: 'ap-payment-batches', route: '/ap/payment-batches', what: 'payment batches' },
  { name: 'ap-timesheets', route: '/ap/timesheets', what: 'timesheets' },
  { name: 'procurement-purchase-orders', route: '/procurement/purchase-orders', what: 'purchase orders' },
  { name: 'ar-invoices', route: '/ar/invoices', what: 'customer invoices' },
  { name: 'ar-receipts', route: '/ar/receipts', what: 'customer receipts' },
]

for (const list of EMPTY_LISTS) {
  test(`d3 empty state: ${list.name} in ${emptyEntity} says there is nothing yet`, async ({ page }, testInfo) => {
    await visit(page, D3_USERS.groupFd, `${list.route}?entity=${emptyEntity}`)
    await expect(page.getByText(`No ${list.what} in ${emptyEntity} yet`)).toBeVisible()
    await expectNoOverflow(page, `empty ${list.name}`)
    await expectNoSeriousAxe(page, testInfo, `d3-empty-${list.name}`)
  })
}

test(`d3 empty state: debtor ageing and approvals in ${emptyEntity}`, async ({ page }, testInfo) => {
  await visit(page, D3_USERS.groupFd, `/ar/ageing?entity=${emptyEntity}`)
  await expect(page.getByText(/^Nothing outstanding as at /)).toBeVisible()
  await expectNoOverflow(page, 'empty ageing')
  await expectNoSeriousAxe(page, testInfo, 'd3-empty-ar-ageing')
  await visit(page, D3_USERS.groupFd, `/approvals?entity=${emptyEntity}`)
  await expect(page.getByText('Nothing is waiting for your decision', { exact: true })).toBeVisible()
  await expectNoSeriousAxe(page, testInfo, 'd3-empty-approvals')
})

// ---- Restricted: a role without the permission sees the restricted state, never the data ---------------------------

const RESTRICTED = [
  { name: 'ap-invoices', user: D3_USERS.projectManager, route: '/ap/invoices' },
  { name: 'ap-payment-batches', user: D3_USERS.projectManager, route: '/ap/payment-batches' },
  { name: 'ar-invoices', user: D3_USERS.projectManager, route: '/ar/invoices' },
  { name: 'ar-ageing', user: D3_USERS.projectManager, route: '/ar/ageing' },
  { name: 'ap-payment-batch-new', user: D3_USERS.poPreparer, route: '/ap/payment-batches/new' },
  { name: 'ar-receipt-new', user: D3_USERS.apOfficer, route: '/ar/receipts/new' },
  { name: 'procurement-po-new', user: D3_USERS.projectManager, route: '/procurement/purchase-orders/new' },
]

for (const screen of RESTRICTED) {
  test(`d3 restricted: ${screen.name} for ${screen.user} shows the restricted state`, async ({ page }, testInfo) => {
    await visit(page, screen.user, `${screen.route}?entity=${entity}`)
    const restricted = page.getByTestId('restricted-state')
    await expect(restricted).toBeVisible()
    await expect(restricted).toContainText('is restricted')
    await expect(page.getByTestId('visible-totals')).toHaveCount(0)
    await expectNoOverflow(page, `restricted ${screen.name}`)
    await expectNoSeriousAxe(page, testInfo, `d3-restricted-${screen.name}`)
  })
}

// ---- Group view: the destination asks for one entity instead of guessing --------------------------------------------

const GROUP_PAGES = ['/ap/invoices', '/procurement/purchase-orders', '/ar/invoices', '/approvals']

for (const route of GROUP_PAGES) {
  test(`d3 group view: ${route} asks for an entity`, async ({ page }, testInfo) => {
    await visit(page, D3_USERS.groupFd, `${route}?entity=GROUP`)
    await expect(page.getByRole('heading', { level: 2, name: 'Choose an entity' })).toBeVisible()
    const companies = await apiGet<ApiCompany[]>(page, '/companies')
    for (const company of companies) await expect(page.getByRole('link', { name: new RegExp(`^${company.code} - `) })).toBeVisible()
    await expectNoOverflow(page, `group ${route}`)
    await expectNoSeriousAxe(page, testInfo, `d3-group-${route.slice(1).replaceAll('/', '-')}`)
  })
}
