import { screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { approvalItem, financeManager, apOfficer } from '../../test/apFixtures'
import { companies, makePeriods } from '../../test/fixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import { makeMe } from '../../test/glFixtures'
import type { Me } from '../../types/api'
import type { ApprovalItem } from '../../types/ap'
import { countsByType, approvalPath } from './approvalsCommon'

const queue = (items: ApprovalItem[]) => ok({ company_id: 1, total: items.length, items })

const items: ApprovalItem[] = [
  approvalItem({ type: 'timesheet', id: 71, number: 'TS-UK-2026-0100', counterparty: 'Okafor Groundworks Ltd', currency_code: 'GBP', amount_minor: 480000 }),
  approvalItem({ type: 'purchase_order', id: 501, number: 'PO-UK-2026-0050', counterparty: 'Rhein Steel GmbH', amount_minor: 4000000 }),
  approvalItem({ type: 'supplier_invoice', id: 302, number: 'RB-7002' }),
  approvalItem({ type: 'supplier_invoice', id: 303, number: 'RB-7003', amount_minor: 99900 }),
  approvalItem({ type: 'payment_batch', id: 9, number: 'PB-UK-2026-0009', currency_code: 'GBP', amount_minor: 3480000, action: 'release' }),
  approvalItem({ type: 'customer_invoice', id: 5, number: 'INV-UK-1195', counterparty: 'Thames Estates', currency_code: 'GBP', amount_minor: 100000 }),
]

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), ...extra }
}

describe('approvals queue page', () => {
  it('groups what waits for the caller by kind, with counts, amounts in their own currency, and what is needed', async () => {
    mockApi(routes(financeManager, { 'GET /approvals?company_id=1': queue(items) }))
    renderApp('/approvals?entity=MCUK')

    expect(await screen.findByTestId('approvals-total')).toHaveTextContent('6 items waiting for your decision in MCUK.')
    expect(screen.getByRole('heading', { name: 'Timesheets (1)' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Supplier invoices (2)' })).toBeInTheDocument()
    const invoices = screen.getByRole('table', { name: /Supplier invoices awaiting your decision/ })
    expect(within(invoices).getByRole('link', { name: 'RB-7002' })).toHaveAttribute('href', '/ap/invoices/302?entity=MCUK')
    expect(invoices).toHaveTextContent('EUR 12,000.00')
    expect(invoices).toHaveTextContent('Approve')
    const batches = screen.getByRole('table', { name: /Payment batches awaiting your decision/ })
    expect(batches).toHaveTextContent('Release')
    expect(batches).toHaveTextContent('£34,800.00')
    expect(within(batches).getByRole('link', { name: 'PB-UK-2026-0009' })).toHaveAttribute('href', '/ap/payment-batches/9?entity=MCUK')
    expect(within(screen.getByRole('table', { name: /Timesheets awaiting/ })).getByRole('link', { name: 'TS-UK-2026-0100' })).toHaveAttribute('href', '/ap/timesheets/71?entity=MCUK')
    expect(within(screen.getByRole('table', { name: /Purchase orders awaiting/ })).getByRole('link', { name: 'PO-UK-2026-0050' })).toHaveAttribute('href', '/procurement/purchase-orders/501?entity=MCUK')
  })

  it('links customer invoices to their Accounts Receivable page', async () => {
    mockApi(routes(financeManager, { 'GET /approvals?company_id=1': queue(items) }))
    renderApp('/approvals?entity=MCUK')
    const customer = await screen.findByRole('table', { name: /Customer invoices awaiting/ })
    expect(within(customer).getByRole('link', { name: 'INV-UK-1195' })).toHaveAttribute('href', '/ar/invoices/5?entity=MCUK')
    expect(customer).not.toHaveTextContent('page not built yet')
  })

  it('says plainly when nothing is waiting', async () => {
    mockApi(routes(apOfficer, { 'GET /approvals?company_id=1': queue([]) }))
    renderApp('/approvals?entity=MCUK')
    expect(await screen.findByText('Nothing is waiting for your decision')).toBeInTheDocument()
  })

  it('shows an error with retry when the queue cannot load', async () => {
    mockApi(routes(apOfficer, { 'GET /approvals?company_id=1': fail(500, 'server_error', 'The approvals service is busy.') }))
    renderApp('/approvals?entity=MCUK')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Could not load approvals')
    expect(within(alert).getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('asks for an entity in the group view', async () => {
    const group = makeMe(7, 'helen.carter', 'Helen Carter', [], true)
    const server = mockApi(routes(group))
    renderApp('/approvals?entity=GROUP')
    expect(await screen.findByRole('heading', { name: 'Choose an entity' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /MIEG - Marrenby Europe/ })).toHaveAttribute('href', '/approvals?entity=MIEG')
    expect(server.calls.some((call) => call.includes('/approvals'))).toBe(false)
  })

  it('uses cards on a narrow screen', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('max-width'), addEventListener: () => undefined, removeEventListener: () => undefined }))
    mockApi(routes(financeManager, { 'GET /approvals?company_id=1': queue(items.slice(0, 1)) }))
    renderApp('/approvals?entity=MCUK')
    const list = await screen.findByRole('list', { name: 'Timesheets' })
    expect(within(list).getByRole('link', { name: 'TS-UK-2026-0100' })).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })
})

describe('Finance Home approvals panel', () => {
  const homeRoutes = (me: Me, approvals: Handler) =>
    routes(me, {
      'GET /approvals?company_id=1': approvals,
      'GET /companies/1/cost-centres': ok([]),
      'GET /financial-periods?company_id=1&fiscal_year=2026': ok(makePeriods(1, 2026)),
    })

  it('lists counts of items awaiting the caller in the selected entity and links to the page', async () => {
    mockApi(homeRoutes(financeManager, queue(items)))
    renderApp('/?entity=MCUK')
    const panel = await screen.findByRole('region', { name: 'Awaiting your decision' })
    expect(await within(panel).findByTestId('home-approvals-total')).toHaveTextContent('6 items waiting for your decision in MCUK.')
    expect(panel).toHaveTextContent('2 supplier invoices')
    expect(panel).toHaveTextContent('1 timesheets')
    expect(within(panel).getByRole('link', { name: 'Open approvals' })).toHaveAttribute('href', '/approvals?entity=MCUK')
  })

  it('says nothing is waiting, and a failed queue does not break the rest of the home page', async () => {
    mockApi(homeRoutes(financeManager, fail(500, 'server_error', 'busy')))
    renderApp('/?entity=MCUK')
    const panel = await screen.findByRole('region', { name: 'Awaiting your decision' })
    expect(await within(panel).findByRole('alert')).toHaveTextContent('Could not load approvals')
    expect(screen.getByRole('heading', { name: 'MCUK entity details' })).toBeInTheDocument()
  })

  it('only asks for the selected entity', async () => {
    const server = mockApi(homeRoutes(financeManager, queue([])))
    renderApp('/?entity=MCUK')
    await screen.findByTestId('home-approvals-total')
    expect(server.calls.filter((call) => call.startsWith('GET /approvals'))).toEqual(['GET /approvals?company_id=1'])
    expect(companies.length).toBeGreaterThan(1)
  })
})

describe('approvals helpers', () => {
  it('counts per kind in display order and finds each page', () => {
    expect(countsByType(items).map((entry) => [entry.type, entry.count])).toEqual([
      ['timesheet', 1],
      ['purchase_order', 1],
      ['supplier_invoice', 2],
      ['payment_batch', 1],
      ['customer_invoice', 1],
    ])
    expect(approvalPath({ type: 'supplier_invoice', id: 3 })).toBe('/ap/invoices/3')
    expect(approvalPath({ type: 'customer_invoice', id: 3 })).toBe('/ar/invoices/3')
    expect(approvalPath({ type: 'customer_receipt', id: 3 })).toBe('/ar/receipts/3')
  })
})
