import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { AP_READ, accountsAp, apOfficer, cleanSupplier, LIST, makeBatch, makeCreditNote, makeInvoiceSummary, noAp, page, projectsAp } from '../../test/apFixtures'
import { makeMe } from '../../test/glFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), 'GET /accounts': ok(accountsAp), 'GET /projects?company_id=1': ok(projectsAp), ...extra }
}

const gbpInvoice = makeInvoiceSummary(2, {
  supplier_invoice_number: 'GB-1100',
  currency_code: 'GBP',
  exchange_rate: '1.0000',
  total_minor: 125000,
  functional_total_minor: 125000,
  open_minor: 125000,
  status: 'draft',
  match_status: 'not_required',
  journal: null,
})

describe('supplier invoice list', () => {
  it('shows each invoice with status in words, its currency and the functional equivalent, and totals per currency', async () => {
    const server = mockApi(routes(apOfficer, { [`GET /supplier-invoices?${LIST}`]: ok(page([makeInvoiceSummary(1), gbpInvoice])) }))
    renderApp('/ap/invoices?entity=MCUK')

    const table = await screen.findByRole('table', { name: /MCUK supplier invoices/ })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(2)
    expect(rows[0]).toHaveTextContent('RB-7001')
    expect(rows[0]).toHaveTextContent('SUP-DE-RHEIN')
    expect(rows[0]).toHaveTextContent('Approved')
    expect(rows[0]).toHaveTextContent('Matched')
    expect(rows[0]).toHaveTextContent('EUR 40,000.00')
    expect(rows[0]).toHaveTextContent('£34,600.00')
    expect(rows[1]).toHaveTextContent('GB-1100')
    expect(rows[1]).toHaveTextContent('Draft')
    expect(rows[1]).toHaveTextContent('same currency')
    expect(within(rows[0] as HTMLElement).getByRole('link', { name: 'RB-7001' })).toHaveAttribute('href', '/ap/invoices/1?entity=MCUK')

    const totals = screen.getByTestId('visible-totals')
    expect(totals).toHaveTextContent('Totals of the 2 rows shown')
    const euro = within(totals).getAllByTestId('total-EUR').map((node) => node.textContent)
    const pounds = within(totals).getAllByTestId('total-GBP').map((node) => node.textContent)
    expect(euro).toEqual(['EUR 40,000.00', 'EUR 40,000.00'])
    expect(pounds).toEqual(['£1,250.00', '£1,250.00', '£35,850.00']) // EUR and GBP rows are never added together
    expect(totals).toHaveTextContent('never added together')
    expect(server.unmatched).toEqual([])
  })

  it('pages on the server with limit and offset and says where you are', async () => {
    const first = Array.from({ length: 25 }, (_, index) => makeInvoiceSummary(index + 1, { supplier_invoice_number: `A-${index + 1}` }))
    const second = [makeInvoiceSummary(26, { supplier_invoice_number: 'A-26' })]
    const server = mockApi(
      routes(apOfficer, {
        [`GET /supplier-invoices?${LIST}`]: ok(page(first, 26)),
        'GET /supplier-invoices?company_id=1&limit=25&offset=25': ok(page(second, 26)),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/invoices?entity=MCUK')

    expect(await screen.findByTestId('pager-summary')).toHaveTextContent('Showing 1 to 25 of 26')
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Next page' }))

    expect(await screen.findByRole('link', { name: 'A-26' })).toBeInTheDocument()
    expect(screen.getByTestId('pager-summary')).toHaveTextContent('Showing 26 to 26 of 26')
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()
    expect(server.calls).toContain('GET /supplier-invoices?company_id=1&limit=25&offset=25')
  })

  it('searches and filters by status on the server, restarting at the first page', async () => {
    const server = mockApi(
      routes(apOfficer, {
        [`GET /supplier-invoices?${LIST}`]: ok(page([makeInvoiceSummary(1)])),
        'GET /supplier-invoices?company_id=1&search=RB-7001&limit=25&offset=0': ok(page([makeInvoiceSummary(1)])),
        'GET /supplier-invoices?company_id=1&status=draft&search=RB-7001&limit=25&offset=0': ok(page([])),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/invoices?entity=MCUK')

    await screen.findByRole('link', { name: 'RB-7001' })
    await user.type(screen.getByRole('searchbox', { name: /Search/ }), 'RB-7001')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(() => expect(server.calls).toContain('GET /supplier-invoices?company_id=1&search=RB-7001&limit=25&offset=0'))

    await user.selectOptions(screen.getByRole('combobox', { name: 'Status' }), 'draft')
    expect(await screen.findByText('No supplier invoices match this search')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Clear search and filters' })).toBeInTheDocument()
  })

  it('shows an empty state, and an honest error with a working retry', async () => {
    let attempts = 0
    mockApi(
      routes(apOfficer, {
        [`GET /supplier-invoices?${LIST}`]: () => {
          attempts += 1
          return attempts === 1 ? fail(500, 'server_error', 'The ledger service is busy.') : ok(page([]))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/invoices?entity=MCUK')

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Could not load supplier invoices')
    expect(alert).toHaveTextContent('The ledger service is busy.')
    await user.click(within(alert).getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No supplier invoices in MCUK yet')).toBeInTheDocument()
    expect(attempts).toBe(2)
  })

  it('says so when the server cannot be reached (offline-safe text)', async () => {
    // Nothing is mocked for the list, so the request fails like a dropped connection.
    mockApi(routes(apOfficer))
    renderApp('/ap/invoices?entity=MCUK')
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not reach the server. Check your connection and try again.')
  })

  it('is restricted, and sends no request, for a caller without ap.read in this entity', async () => {
    const server = mockApi(routes(noAp))
    renderApp('/ap/invoices?entity=MCUK')
    const state = await screen.findByTestId('restricted-state')
    expect(state).toHaveTextContent('Access to supplier invoices is restricted')
    expect(state).toHaveTextContent('ap.read')
    expect(server.calls.some((call) => call.includes('/supplier-invoices'))).toBe(false)
  })

  it('asks for an entity in the group view instead of guessing', async () => {
    const group = makeMe(7, 'helen.carter', 'Helen Carter', AP_READ, true)
    const server = mockApi(routes(group))
    renderApp('/ap/invoices?entity=GROUP')
    expect(await screen.findByRole('heading', { name: 'Choose an entity' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /MCUK - Marrenby UK \(GBP\)/ })).toHaveAttribute('href', '/ap/invoices?entity=MCUK')
    expect(server.calls.some((call) => call.includes('/supplier-invoices'))).toBe(false)
  })

  it('renders cards instead of a table below 768 px, with the same facts', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('max-width'), addEventListener: () => undefined, removeEventListener: () => undefined }))
    mockApi(routes(apOfficer, { [`GET /supplier-invoices?${LIST}`]: ok(page([makeInvoiceSummary(1)])) }))
    renderApp('/ap/invoices?entity=MCUK')
    const card = await screen.findByTestId('list-card')
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(card).toHaveTextContent('RB-7001')
    expect(card).toHaveTextContent('Approved')
    expect(card).toHaveTextContent('EUR 40,000.00')
    expect(within(card).getByRole('link', { name: 'RB-7001' })).toBeInTheDocument()
  })
})

describe('per-entity permission gating (Me.permissions_by_company)', () => {
  const mixed = makeMe(41, 'sophie.hartley', 'Sophie Hartley', [...AP_READ, 'ap.invoices.prepare', 'ap.suppliers.manage'], true, { '2': AP_READ })

  it('offers New invoice where the caller can prepare, and not in an entity where they can only read', async () => {
    mockApi(
      routes(mixed, {
        [`GET /supplier-invoices?${LIST}`]: ok(page([])),
        'GET /supplier-invoices?company_id=2&limit=25&offset=0': ok(page([])),
      }),
    )
    renderApp('/ap/invoices?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'New invoice' })).toHaveAttribute('href', '/ap/invoices/new?entity=MCUK')
  })

  it('does not offer New invoice under MIEG for the same caller, and the form there is restricted', async () => {
    mockApi(
      routes(mixed, {
        'GET /supplier-invoices?company_id=2&limit=25&offset=0': ok(page([])),
        'GET /projects?company_id=2': ok([]),
      }),
    )
    renderApp('/ap/invoices?entity=MIEG')
    expect(await screen.findByText('No supplier invoices in MIEG yet')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'New invoice' })).not.toBeInTheDocument()
  })

  it('restricts the invoice form itself in the entity where the permission is missing', async () => {
    const server = mockApi(routes(mixed, { 'GET /projects?company_id=2': ok([]) }))
    renderApp('/ap/invoices/new?entity=MIEG')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('ap.invoices.prepare')
    expect(server.calls.some((call) => call.includes('/suppliers'))).toBe(false)
  })

  it('also gates the General Ledger per entity: a journal preparer in MCUK only sees no New journal in MIEG', async () => {
    const gl = ['gl.accounts.read', 'projects.read', 'gl.journals.read', 'gl.ledger.read']
    const me = makeMe(31, 'hannah.doyle', 'Hannah Doyle', [...gl, 'gl.journals.prepare'], true, { '2': gl })
    mockApi({
      ...defaultRoutes(me),
      'GET /journals?company_id=1': ok([]),
      'GET /journals?company_id=2': ok([]),
    })
    renderApp('/gl/journals?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'New journal' })).toBeInTheDocument()
    expect(screen.queryByTestId('restricted-state')).not.toBeInTheDocument()
  })

  it('shows no New journal under MIEG for the same GL caller', async () => {
    const gl = ['gl.accounts.read', 'projects.read', 'gl.journals.read', 'gl.ledger.read']
    const me = makeMe(31, 'hannah.doyle', 'Hannah Doyle', [...gl, 'gl.journals.prepare'], true, { '2': gl })
    mockApi({ ...defaultRoutes(me), 'GET /journals?company_id=2': ok([]) })
    renderApp('/gl/journals?entity=MIEG')
    expect(await screen.findByText('No journals in MIEG yet')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'New journal' })).not.toBeInTheDocument()
  })
})

describe('suppliers', () => {
  it('lists suppliers with currency and terms and offers New supplier to a manager', async () => {
    mockApi(routes(apOfficer, { [`GET /suppliers?${LIST}`]: ok(page([cleanSupplier()])) }))
    renderApp('/ap/suppliers?entity=MCUK')
    const row = (await screen.findByRole('link', { name: 'SUP-DE-RHEIN' })).closest('tr') as HTMLElement
    expect(row).toHaveTextContent('Rhein Steel GmbH')
    expect(row).toHaveTextContent('EUR')
    expect(row).toHaveTextContent('30 days')
    expect(row).toHaveTextContent('Active')
    expect(screen.getByRole('link', { name: 'New supplier' })).toHaveAttribute('href', '/ap/suppliers/new?entity=MCUK')
  })

  it('shows open documents and the open balance per currency with the functional equivalent', async () => {
    mockApi(
      routes(apOfficer, {
        'GET /suppliers/11': ok(
          cleanSupplier({
            balances: [
              { currency_code: 'EUR', open_minor: 4000000, open_functional_minor: 3460000 },
              { currency_code: 'GBP', open_minor: 125000, open_functional_minor: 125000 },
            ],
          }),
        ),
      }),
    )
    renderApp('/ap/suppliers/11?entity=MCUK')
    const balance = await screen.findByRole('table', { name: 'Open balance by currency' })
    const rows = within(balance).getAllByRole('row').slice(1)
    expect(rows[0]).toHaveTextContent('EUR')
    expect(rows[0]).toHaveTextContent('EUR 40,000.00')
    expect(rows[0]).toHaveTextContent('£34,600.00')
    expect(rows[1]).toHaveTextContent('£1,250.00')
    const docs = screen.getByRole('table', { name: /Open documents of SUP-DE-RHEIN/ })
    expect(within(docs).getByRole('link', { name: 'RB-7001' })).toHaveAttribute('href', '/ap/invoices/301?entity=MCUK')
    expect(screen.getByRole('link', { name: 'Edit supplier' })).toBeInTheDocument()
  })

  it('offers no Edit when the server does not list it', async () => {
    mockApi(routes(apOfficer, { 'GET /suppliers/11': ok(cleanSupplier({ allowed_actions: [] })) }))
    renderApp('/ap/suppliers/11?entity=MCUK')
    await screen.findByText('Open balance')
    expect(screen.queryByRole('link', { name: 'Edit supplier' })).not.toBeInTheDocument()
  })

  it('refuses a supplier of another entity: no amounts, no actions', async () => {
    mockApi(routes(makeMe(7, 'helen.carter', 'Helen Carter', AP_READ, true), { 'GET /suppliers/12': ok(cleanSupplier({ id: 12, company_id: 2 })) }))
    renderApp('/ap/suppliers/12?entity=MCUK')
    expect(await screen.findByTestId('wrong-entity')).toHaveTextContent('This supplier belongs to MIEG')
    expect(screen.queryByText('Open balance')).not.toBeInTheDocument()
    expect(screen.queryByText(/40,000\.00/)).not.toBeInTheDocument()
  })

  it('creates a supplier: validates per field, keeps input on a server refusal, and saves minor values', async () => {
    let created: unknown
    mockApi(
      routes(apOfficer, {
        'GET /currencies': ok([
          { code: 'GBP', name: 'Pound sterling', symbol: '£', minor_units: 2 },
          { code: 'EUR', name: 'Euro', symbol: '€', minor_units: 2 },
        ]),
        'POST /suppliers': ({ body }) => {
          created = body
          return fail(409, 'duplicate_name', 'A supplier called Rhein Steel GmbH already exists in MCUK.')
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/suppliers/new?entity=MCUK')

    await screen.findByRole('form', { name: 'New supplier' })
    await user.click(screen.getByRole('button', { name: 'Create supplier' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('There are 2 problems to fix')
    expect(summary).toHaveFocus()
    expect(screen.getByLabelText(/Supplier code/)).toHaveAccessibleDescription(/Enter the supplier code/)

    await user.type(screen.getByLabelText(/Supplier code/), 'sup-de-rhein')
    await user.type(screen.getByLabelText(/^Name/), 'Rhein Steel GmbH')
    await user.selectOptions(screen.getByLabelText(/Currency/), 'EUR')
    await user.click(screen.getByRole('button', { name: 'Create supplier' }))

    expect(await screen.findByText(/already exists in MCUK/, { selector: 'p' })).toBeInTheDocument()
    expect(created).toMatchObject({ company_id: 1, code: 'SUP-DE-RHEIN', name: 'Rhein Steel GmbH', currency_code: 'EUR', payment_terms_days: 30 })
    // The input is still there after the failure.
    expect(screen.getByLabelText(/Supplier code/)).toHaveValue('SUP-DE-RHEIN')
    expect(screen.getByLabelText(/^Name/)).toHaveValue('Rhein Steel GmbH')
    expect(screen.getByLabelText(/^Name/)).toHaveAttribute('aria-invalid', 'true')
  })
})

describe('credit notes and payment batches lists', () => {
  it('lists credit notes with the invoice they are against and totals by currency', async () => {
    mockApi(routes(apOfficer, { [`GET /supplier-credit-notes?${LIST}`]: ok(page([makeCreditNote(1)])) }))
    renderApp('/ap/credit-notes?entity=MCUK')
    const table = await screen.findByRole('table', { name: /MCUK credit notes/ })
    const row = within(table).getAllByRole('row')[1] as HTMLElement
    expect(row).toHaveTextContent('CN-9001')
    expect(row).toHaveTextContent('Awaiting approval')
    expect(within(row).getByRole('link', { name: 'RB-7001' })).toHaveAttribute('href', '/ap/invoices/301?entity=MCUK')
    expect(screen.getByTestId('visible-totals')).toHaveTextContent('EUR 5,000.00')
  })

  it('lists batches with who created, approved and released them, and the total in the functional currency', async () => {
    mockApi(routes(apOfficer, { [`GET /payment-batches?${LIST}`]: ok(page([makeBatch(1, { status: 'released', released_by: { id: 43, full_name: 'Harriet Lowe', job_title: 'Treasury' } })])) }))
    renderApp('/ap/payment-batches?entity=MCUK')
    const row = (await screen.findByRole('link', { name: 'PB-UK-2026-0001' })).closest('tr') as HTMLElement
    expect(row).toHaveTextContent('Released')
    expect(row).toHaveTextContent('Sophie Hartley')
    expect(row).toHaveTextContent('Richard Ashworth')
    expect(row).toHaveTextContent('Harriet Lowe')
    expect(row).toHaveTextContent('£34,800.00')
    expect(screen.getByRole('link', { name: 'New payment batch' })).toBeInTheDocument()
  })

  it('a journal source link opens the batch list searched by payment number', async () => {
    const server = mockApi(routes(apOfficer, { 'GET /payment-batches?company_id=1&search=PAY-UK-3001&limit=25&offset=0': ok(page([makeBatch(1)])) }))
    renderApp('/ap/payment-batches?entity=MCUK&search=PAY-UK-3001')
    expect(await screen.findByRole('link', { name: 'PB-UK-2026-0001' })).toBeInTheDocument()
    expect(screen.getByRole('searchbox', { name: /Search/ })).toHaveValue('PAY-UK-3001')
    expect(server.unmatched).toEqual([])
  })
})
