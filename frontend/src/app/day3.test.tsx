import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { financeManager } from '../test/apFixtures'
import { accounts, makeJournal, makeLine, makeMe, preparer, projects } from '../test/glFixtures'
import { defaultRoutes, mockApi, ok, type Handler } from '../test/mockApi'
import { renderApp } from '../test/renderApp'
import { ApiError, request } from '../services/api'
import type { Journal } from '../types/gl'
import { DESTINATION_GROUPS } from './navigation'
import { canIn, permissionsIn } from './permissions'

describe('per-entity permissions (Me.permissions_by_company)', () => {
  const me = makeMe(41, 'sophie.hartley', 'Sophie Hartley', ['ap.invoices.prepare'], true, { '2': ['ap.read'] })

  it('judges a permission in one company at a time', () => {
    expect(canIn(me, { id: 1 }, 'ap.invoices.prepare')).toBe(true)
    expect(canIn(me, { id: 2 }, 'ap.invoices.prepare')).toBe(false)
    expect(canIn(me, { id: 2 }, 'ap.read')).toBe(true)
  })

  it('fails closed: no company (group view), an unknown company, or a session without the map', () => {
    expect(canIn(me, null, 'ap.invoices.prepare')).toBe(false)
    expect(permissionsIn(me, { id: 99 })).toEqual([])
    const old = { ...me, permissions_by_company: undefined } as unknown as typeof me
    expect(canIn(old, { id: 1 }, 'ap.invoices.prepare')).toBe(false)
  })
})

describe('navigation', () => {
  it('Accounts Payable, Accounts Receivable, Payroll and Procurement are live destinations', () => {
    const all = DESTINATION_GROUPS.flatMap((group) => group.destinations)
    const live = all.filter((destination) => destination.live).map((destination) => destination.id)
    expect(live).toEqual(['home', 'gl', 'ap', 'ar', 'bank', 'fx', 'projects', 'payroll', 'expenses', 'procurement', 'reporting', 'fpa', 'audit', 'admin'])
    expect(all.find((destination) => destination.id === 'ar')?.live).toBe(true)
    expect(all.filter((destination) => !destination.live)).toHaveLength(0)
    expect(all.every((destination) => !destination.live || destination.path !== undefined)).toBe(true)
  })

  it('the side navigation links to the AP and Procurement landing pages, keeping the entity, and marks the current one', async () => {
    mockApi({ ...defaultRoutes(financeManager), 'GET /accounts': ok([]), 'GET /supplier-invoices?company_id=1&limit=25&offset=0': ok({ items: [], total: 0 }) })
    renderApp('/ap/invoices?entity=MCUK')
    await screen.findByRole('heading', { name: 'Supplier invoices' })
    const nav = screen.getAllByRole('navigation', { name: 'Main navigation' })[0] as HTMLElement
    const ap = within(nav).getByRole('link', { name: 'Accounts Payable' })
    expect(ap).toHaveAttribute('href', '/ap/invoices?entity=MCUK')
    expect(ap).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: 'Procurement' })).toHaveAttribute('href', '/procurement/purchase-orders?entity=MCUK')
    expect(within(nav).getByRole('link', { name: 'Procurement' })).not.toHaveAttribute('aria-current')
    expect(within(nav).getByRole('link', { name: 'Accounts Receivable' })).toHaveAttribute('href', '/ar/invoices?entity=MCUK')
  })

  it('the Accounts Payable sections are all there and keyboard reachable links', async () => {
    mockApi({ ...defaultRoutes(financeManager), 'GET /supplier-invoices?company_id=1&limit=25&offset=0': ok({ items: [], total: 0 }) })
    renderApp('/ap?entity=MCUK')
    const sections = await screen.findByRole('navigation', { name: 'Accounts Payable sections' })
    expect(within(sections).getAllByRole('link').map((link) => link.textContent)).toEqual(['Invoices', 'Credit notes', 'Payment batches', 'Suppliers', 'Contractors', 'Timesheets'])
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/ap/invoices?entity=MCUK'))
  })

  it('an unknown address under Accounts Receivable is still Page not found', async () => {
    mockApi(defaultRoutes(financeManager))
    renderApp('/ar/nothing-here?entity=MCUK')
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  })
})

describe('journal source (General Ledger)', () => {
  const routes = (me = preparer, extra: Record<string, Handler> = {}) => ({
    ...defaultRoutes(me),
    'GET /accounts': ok(accounts),
    'GET /projects?company_id=1': ok(projects),
    ...extra,
  })
  const posted = (extra: Partial<Journal>) =>
    makeJournal(90, 'posted', [], 10000000, { journal_number: 'AP-UK-2026-10-0001', display_number: 'AP-UK-2026-10-0001', ...extra })

  it('says a manual journal is manual', async () => {
    mockApi(routes(preparer, { 'GET /journals/5': ok(makeJournal(5, 'draft', [])) }))
    renderApp('/gl/journals/5?entity=MCUK')
    expect(await screen.findByTestId('journal-source')).toHaveTextContent('Manual journal')
  })

  it.each([
    ['supplier_invoice', 'ap_invoice', 301, 'RB-7001', 'Supplier invoice', '/ap/invoices/301?entity=MCUK'],
    ['supplier_credit_note', 'ap_credit_note', 9, 'CN-9001', 'Supplier credit note', '/ap/credit-notes/9?entity=MCUK'],
    ['supplier_payment', 'ap_payment', 4, 'PAY-UK-3001', 'Supplier payment', '/ap/payment-batches?entity=MCUK&search=PAY-UK-3001'],
    ['customer_invoice', 'ar_invoice', 5, 'INV-UK-0001', 'Customer invoice', '/ar/invoices/5?entity=MCUK'],
    ['customer_receipt', 'ar_receipt', 6, 'RCT-UK-0001', 'Customer receipt', '/ar/receipts/6?entity=MCUK'],
  ] as const)('links a %s source document to its page', async (type, source, id, number, label, href) => {
    mockApi(routes(preparer, { 'GET /journals/90': ok(posted({ source, source_reference: number, source_document: { type, id, number } })) }))
    renderApp('/gl/journals/90?entity=MCUK')
    const cell = await screen.findByTestId('journal-source')
    expect(cell).toHaveTextContent(`${label}: ${number}`)
    expect(within(cell).getByRole('link', { name: number })).toHaveAttribute('href', href)
  })
})

describe('request validation errors from the API (422)', () => {
  it('keeps the field locations and messages, without the leading "body"', async () => {
    mockApi({
      'POST /suppliers': {
        status: 422,
        body: { detail: [{ type: 'string_pattern_mismatch', loc: ['body', 'code'], msg: 'String should match pattern', input: 'x' }, { loc: ['body', 'lines', 0, 'amount_minor'], msg: 'Input should be greater than 0', type: 'greater_than' }] },
      },
    })
    const caught = await request('/suppliers', { method: 'POST', body: {} }).catch((e: unknown) => e)
    expect(caught).toBeInstanceOf(ApiError)
    expect((caught as ApiError).code).toBe('validation_error')
    expect((caught as ApiError).issues).toEqual([
      { loc: ['code'], message: 'String should match pattern' },
      { loc: ['lines', 0, 'amount_minor'], message: 'Input should be greater than 0' },
    ])
  })
})

describe('journal lines: transaction currency, amount and rate', () => {
  const routes = (extra: Record<string, Handler>) => ({ ...defaultRoutes(preparer), 'GET /accounts': ok(accounts), 'GET /projects?company_id=1': ok(projects), ...extra })
  const foreignLine = (n: number, code: string, name: string, side: 'Dr' | 'Cr', transaction: number, functional: number, currency = 'EUR', rate = '0.8650') => ({
    ...makeLine(n, code, name, side, functional),
    currency_code: currency,
    transaction_amount_minor: transaction,
    exchange_rate: rate,
  })

  it('shows currency, transaction amount and rate beside the functional figures when a line is in a foreign currency', async () => {
    const journal = makeJournal(90, 'posted', [], 10812500, {
      journal_number: 'AP-UK-2026-10-0001',
      display_number: 'AP-UK-2026-10-0001',
      lines: [foreignLine(1, '5100', 'Direct materials', 'Dr', 12500000, 10812500), foreignLine(2, '2100', 'Trade payables', 'Cr', 12500000, 10812500)],
    })
    mockApi(routes({ 'GET /journals/90': ok(journal) }))
    renderApp('/gl/journals/90?entity=MCUK')
    const table = await screen.findByRole('table', { name: /Lines of AP-UK-2026-10-0001/ })
    expect(within(table).getByRole('columnheader', { name: /Transaction/ })).toBeInTheDocument()
    expect(within(table).getByTestId('transaction-1')).toHaveTextContent('EUR 125,000.00 @ 0.8650')
    expect(within(table).getByTestId('transaction-2')).toHaveTextContent('EUR 125,000.00 @ 0.8650')
    expect(table).toHaveTextContent('£108,125.00') // functional Debit / Credit stay
  })

  it('leaves a functional-currency journal exactly as it was (no Transaction column)', async () => {
    mockApi(routes({ 'GET /journals/5': ok(makeJournal(5, 'draft', [])) }))
    renderApp('/gl/journals/5?entity=MCUK')
    const table = await screen.findByRole('table', { name: /Lines of/ })
    expect(within(table).queryByRole('columnheader', { name: /Transaction/ })).not.toBeInTheDocument()
    expect(within(table).queryByTestId('transaction-1')).not.toBeInTheDocument()
  })
})
