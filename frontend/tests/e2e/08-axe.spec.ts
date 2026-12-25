import { mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { runDir } from './support/paths'
import { USERS, apiGet, apiLogin, settled, type ApiCompany } from './support/helpers'
import { D3_USERS } from './support/d3'
import { loadScenarioA } from './support/scenarios'

const d3Entity = loadScenarioA().entity

/** Serious and critical violations fail the test. Everything else is recorded in axe-results.json. */
const BLOCKING = new Set(['serious', 'critical'])

interface Journey {
  name: string
  signedIn: boolean
  /** Who signs in; the Group Finance Director unless a page needs a role that can use it (a form needs the preparer). */
  user?: string
  route: (firstCode: string) => string
}

const JOURNEYS: Journey[] = [
  { name: 'login', signedIn: false, route: () => '/login' },
  { name: 'finance-home-entity', signedIn: true, route: (code) => `/?entity=${code}` },
  { name: 'finance-home-group', signedIn: true, route: () => '/?entity=GROUP' },
  { name: 'admin-users', signedIn: true, route: () => '/admin/users?entity=GROUP' },
  { name: 'admin-roles', signedIn: true, route: () => '/admin/roles?entity=GROUP' },
  { name: 'admin-organisation', signedIn: true, route: (code) => `/admin/organisation?entity=${code}` },
  { name: 'admin-calendar', signedIn: true, route: (code) => `/admin/calendar?entity=${code}` },
  // Day 3: Accounts Payable, Procurement, contractors, timesheets, Approvals and Accounts Receivable (lists and forms that
  // need no particular data; detail pages, empty, restricted and group states are scanned in 15-d3-screens).
  { name: 'ap-invoices', signedIn: true, user: D3_USERS.financialController, route: () => `/ap/invoices?entity=${d3Entity}` },
  { name: 'ap-invoice-new', signedIn: true, user: D3_USERS.apOfficer, route: () => `/ap/invoices/new?entity=${d3Entity}` },
  { name: 'ap-credit-notes', signedIn: true, user: D3_USERS.financialController, route: () => `/ap/credit-notes?entity=${d3Entity}` },
  { name: 'ap-payment-batches', signedIn: true, user: D3_USERS.financialController, route: () => `/ap/payment-batches?entity=${d3Entity}` },
  { name: 'ap-payment-batch-new', signedIn: true, user: D3_USERS.apOfficer, route: () => `/ap/payment-batches/new?entity=${d3Entity}` },
  { name: 'ap-suppliers', signedIn: true, user: D3_USERS.financialController, route: () => `/ap/suppliers?entity=${d3Entity}` },
  { name: 'ap-contractors', signedIn: true, user: D3_USERS.financialController, route: () => `/ap/contractors?entity=${d3Entity}` },
  { name: 'ap-timesheets', signedIn: true, user: D3_USERS.financialController, route: () => `/ap/timesheets?entity=${d3Entity}` },
  { name: 'ap-timesheet-new', signedIn: true, user: D3_USERS.poPreparer, route: () => `/ap/timesheets/new?entity=${d3Entity}` },
  { name: 'procurement-purchase-orders', signedIn: true, user: D3_USERS.financialController, route: () => `/procurement/purchase-orders?entity=${d3Entity}` },
  { name: 'procurement-po-new', signedIn: true, user: D3_USERS.apOfficer, route: () => `/procurement/purchase-orders/new?entity=${d3Entity}` },
  { name: 'approvals', signedIn: true, user: D3_USERS.financialController, route: () => `/approvals?entity=${d3Entity}` },
  { name: 'ar-invoices', signedIn: true, user: D3_USERS.financialController, route: () => `/ar/invoices?entity=${d3Entity}` },
  { name: 'ar-invoice-new', signedIn: true, user: D3_USERS.arOfficer, route: () => `/ar/invoices/new?entity=${d3Entity}` },
  { name: 'ar-receipts', signedIn: true, user: D3_USERS.financialController, route: () => `/ar/receipts?entity=${d3Entity}` },
  { name: 'ar-receipt-new', signedIn: true, user: D3_USERS.arOfficer, route: () => `/ar/receipts/new?entity=${d3Entity}` },
  { name: 'ar-ageing', signedIn: true, user: D3_USERS.financialController, route: () => `/ar/ageing?entity=${d3Entity}` },
  { name: 'ar-customers', signedIn: true, user: D3_USERS.financialController, route: () => `/ar/customers?entity=${d3Entity}` },
]

for (const journey of JOURNEYS) {
  test(`axe: ${journey.name} has no serious or critical violations`, async ({ page }, testInfo) => {
    let firstCode = 'GROUP'
    if (journey.signedIn) {
      await apiLogin(page, journey.user ?? USERS.groupFd)
      const companies = await apiGet<ApiCompany[]>(page, '/companies')
      firstCode = companies[0]?.code ?? 'GROUP'
    }
    await page.goto(journey.route(firstCode))
    await settled(page)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()

    const results = await new AxeBuilder({ page }).analyze()
    const blocking = results.violations.filter((violation) => BLOCKING.has(violation.impact ?? ''))
    const other = results.violations.filter((violation) => !BLOCKING.has(violation.impact ?? ''))

    const directory = path.join(runDir(), 'axe')
    mkdirSync(directory, { recursive: true })
    writeFileSync(
      path.join(directory, `${testInfo.project.name}__${journey.name}.json`),
      JSON.stringify({
        project: testInfo.project.name,
        viewport: testInfo.project.use.viewport,
        page: journey.name,
        rules_passed: results.passes.length,
        blocking_violations: blocking.map(summarise),
        other_violations: other.map(summarise),
      }),
    )
    if (other.length > 0) {
      testInfo.annotations.push({ type: 'axe-other', description: other.map((violation) => `${violation.id} (${violation.impact})`).join(', ') })
    }

    expect(blocking.map(summarise), 'serious or critical axe violations').toEqual([])
  })
}

function summarise(violation: { id: string; impact?: string | null; help: string; nodes: { target: unknown }[] }) {
  return {
    id: violation.id,
    impact: violation.impact ?? null,
    help: violation.help,
    node_count: violation.nodes.length,
    targets: violation.nodes.slice(0, 5).map((node) => node.target),
  }
}
