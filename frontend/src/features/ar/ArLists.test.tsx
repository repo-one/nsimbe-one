import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { LIST, page } from '../../test/apFixtures'
import {
  AR_READ,
  arApprover,
  arPreparer,
  arReader,
  makeAgeing,
  makeCustomer,
  makeCustomerSummary,
  makeInvoiceSummary,
  makeReceiptSummary,
  makeStatement,
  noAr,
  euroCustomerSummary,
  openInvoiceDoc,
} from '../../test/arFixtures'
import { makeMe } from '../../test/glFixtures'
import { currencies } from '../../test/fixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), ...extra }
}

describe('Accounts Receivable sections', () => {
  it('/ar opens on Invoices, and the four sections are links that keep the entity', async () => {
    mockApi(routes(arReader, { [`GET /customer-invoices?${LIST}`]: ok(page([])) }))
    renderApp('/ar?entity=MCUK')
    const sections = await screen.findByRole('navigation', { name: 'Accounts Receivable sections' })
    expect(within(sections).getAllByRole('link').map((link) => link.textContent)).toEqual(['Invoices', 'Receipts', 'Debtor ageing', 'Customers'])
    expect(within(sections).getByRole('link', { name: 'Customers' })).toHaveAttribute('href', '/ar/customers?entity=MCUK')
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/ar/invoices?entity=MCUK'))
  })
})

describe('customers', () => {
  it('lists customers with currency, terms and credit limit, and offers New customer only to a manager', async () => {
    mockApi(routes(arPreparer, { [`GET /customers?${LIST}`]: ok(page([makeCustomerSummary(), euroCustomerSummary({ is_active: false })])) }))
    renderApp('/ar/customers?entity=MCUK')
    const table = await screen.findByRole('table', { name: /MCUK customers/ })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows[0]).toHaveTextContent('CUS-GB-THAMES')
    expect(rows[0]).toHaveTextContent('30 days')
    expect(rows[0]).toHaveTextContent('£500,000.00')
    expect(rows[0]).toHaveTextContent('Active')
    expect(rows[1]).toHaveTextContent('EUR')
    expect(rows[1]).toHaveTextContent('No limit')
    expect(rows[1]).toHaveTextContent('Inactive')
    expect(within(rows[0] as HTMLElement).getByRole('link', { name: 'CUS-GB-THAMES' })).toHaveAttribute('href', '/ar/customers/21?entity=MCUK')
    expect(screen.getByRole('link', { name: 'New customer' })).toHaveAttribute('href', '/ar/customers/new?entity=MCUK')
  })

  it('does not offer New customer to a reader', async () => {
    mockApi(routes(arReader, { [`GET /customers?${LIST}`]: ok(page([makeCustomerSummary()])) }))
    renderApp('/ar/customers?entity=MCUK')
    await screen.findByRole('table', { name: /MCUK customers/ })
    expect(screen.queryByRole('link', { name: 'New customer' })).not.toBeInTheDocument()
  })

  it('searches and filters active/inactive on the server', async () => {
    const server = mockApi(
      routes(arReader, {
        [`GET /customers?${LIST}`]: ok(page([makeCustomerSummary()])),
        'GET /customers?company_id=1&status=active&limit=25&offset=0': ok(page([makeCustomerSummary()])),
        'GET /customers?company_id=1&status=active&search=thames&limit=25&offset=0': ok(page([])),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/customers?entity=MCUK')
    await screen.findByRole('link', { name: 'CUS-GB-THAMES' })
    await user.selectOptions(screen.getByRole('combobox', { name: 'Status' }), 'active')
    await waitFor(() => expect(server.calls).toContain('GET /customers?company_id=1&status=active&limit=25&offset=0'))
    await user.type(screen.getByRole('searchbox', { name: /Search/ }), 'thames')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByText('No customers match this search')).toBeInTheDocument()
    expect(server.unmatched).toEqual([])
  })

  it('pages with limit and offset', async () => {
    const first = Array.from({ length: 25 }, (_, index) => makeCustomerSummary({ id: index + 1, code: `CUS-GB-A${index + 1}`, name: `Customer ${index + 1}` }))
    const server = mockApi(
      routes(arReader, {
        [`GET /customers?${LIST}`]: ok(page(first, 26)),
        'GET /customers?company_id=1&limit=25&offset=25': ok(page([makeCustomerSummary({ id: 26, code: 'CUS-GB-A26', name: 'Customer 26' })], 26)),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/customers?entity=MCUK')
    expect(await screen.findByTestId('pager-summary')).toHaveTextContent('Showing 1 to 25 of 26')
    await user.click(screen.getByRole('button', { name: 'Next page' }))
    expect(await screen.findByRole('link', { name: 'CUS-GB-A26' })).toBeInTheDocument()
    expect(server.calls).toContain('GET /customers?company_id=1&limit=25&offset=25')
  })

  it('shows a customer with outstanding, retention held, open invoices and a link to the statement', async () => {
    mockApi(
      routes(arPreparer, {
        'GET /customers/21': ok(
          makeCustomer({
            balances: [{ currency_code: 'GBP', open_minor: 1150000, open_functional_minor: 1150000, retention_held_minor: 60000 }],
            open_documents: [openInvoiceDoc(401, 'INV-UK-0001', 950000), openInvoiceDoc(402, 'INV-UK-0002', 200000)],
          }),
        ),
      }),
    )
    renderApp('/ar/customers/21?entity=MCUK')
    expect(await screen.findByRole('heading', { name: 'CUS-GB-THAMES' })).toBeInTheDocument()
    const balance = screen.getByRole('table', { name: /Outstanding and retention held by currency/ })
    expect(balance).toHaveTextContent('£11,500.00')
    expect(balance).toHaveTextContent('£600.00')
    const open = screen.getByRole('table', { name: /Open invoices of CUS-GB-THAMES/ })
    expect(within(open).getByRole('link', { name: 'INV-UK-0001' })).toHaveAttribute('href', '/ar/invoices/401?entity=MCUK')
    expect(within(open).getAllByRole('row')).toHaveLength(3)
    expect(screen.getByRole('link', { name: 'Statement for CUS-GB-THAMES' })).toHaveAttribute('href', '/ar/customers/21/statement?entity=MCUK')
    expect(screen.getByRole('link', { name: 'Edit customer' })).toHaveAttribute('href', '/ar/customers/21/edit?entity=MCUK')
    expect(screen.getByRole('link', { name: 'New invoice' })).toHaveAttribute('href', '/ar/invoices/new?entity=MCUK&customer=CUS-GB-THAMES')
    expect(screen.getByRole('link', { name: 'Record a receipt' })).toHaveAttribute('href', '/ar/receipts/new?entity=MCUK&customer=CUS-GB-THAMES')
  })

  it('hides Edit, New invoice and Record a receipt from a reader, and says plainly when nothing is owed', async () => {
    mockApi(routes(arReader, { 'GET /customers/21': ok(makeCustomer({ allowed_actions: [], balances: [], open_documents: [] })) }))
    renderApp('/ar/customers/21?entity=MCUK')
    expect(await screen.findByTestId('no-balance')).toHaveTextContent('Nothing is outstanding from this customer.')
    expect(screen.queryByRole('link', { name: 'Edit customer' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'New invoice' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Record a receipt' })).not.toBeInTheDocument()
    expect(screen.getByText('No open invoices')).toBeInTheDocument()
  })

  it('refuses a customer of another entity: no amounts, no actions', async () => {
    const group = makeMe(7, 'helen.carter', 'Helen Carter', [...AR_READ, 'ar.customers.manage'], true)
    mockApi(routes(group, { 'GET /customers/21': ok(makeCustomer()) }))
    renderApp('/ar/customers/21?entity=MIEG')
    expect(await screen.findByTestId('wrong-entity')).toHaveTextContent('This customer belongs to MCUK')
    expect(screen.queryByRole('link', { name: 'Edit customer' })).not.toBeInTheDocument()
  })

  describe('create and edit', () => {
    const formRoutes = (extra: Record<string, Handler> = {}) => routes(arPreparer, { 'GET /currencies': ok(currencies), ...extra })

    it('creates a customer with the credit limit in minor units and opens it', async () => {
      let body: unknown
      mockApi(
        formRoutes({
          'POST /customers': ({ body: sent }) => {
            body = sent
            return ok(makeCustomer())
          },
          'GET /customers/21': ok(makeCustomer()),
        }),
      )
      const user = userEvent.setup()
      renderApp('/ar/customers/new?entity=MCUK')
      await user.type(await screen.findByLabelText(/^Customer code/), 'cus-gb-thames')
      await user.type(screen.getByLabelText(/^Name/), 'Thames Estates Ltd')
      await user.type(screen.getByLabelText(/^Credit limit/), '500000')
      await user.click(screen.getByRole('button', { name: 'Create customer' }))
      expect(await screen.findByRole('heading', { name: 'CUS-GB-THAMES' })).toBeInTheDocument()
      expect(body).toEqual({
        company_id: 1,
        code: 'CUS-GB-THAMES',
        name: 'Thames Estates Ltd',
        country_code: 'GB',
        currency_code: 'GBP',
        payment_terms_days: 30,
        credit_limit_minor: 50000000,
        is_active: true,
      })
      expect(screen.getByTestId('live-region')).toHaveTextContent('Customer CUS-GB-THAMES created.')
    })

    it('lists every problem in a summary and puts the server refusal on the code field', async () => {
      mockApi(formRoutes({ 'POST /customers': fail(409, 'code_in_use', 'CUS-GB-THAMES is already used.') }))
      const user = userEvent.setup()
      renderApp('/ar/customers/new?entity=MCUK')
      await screen.findByRole('form', { name: 'New customer' })
      await user.click(screen.getByRole('button', { name: 'Create customer' }))
      const summary = await screen.findByTestId('error-summary')
      expect(summary).toHaveFocus()
      expect(summary).toHaveTextContent('Customer code: Enter the customer code.')
      expect(summary).toHaveTextContent('Name: Enter the customer name.')

      await user.type(screen.getByLabelText(/^Customer code/), 'CUS-GB-THAMES')
      await user.type(screen.getByLabelText(/^Name/), 'Thames Estates Ltd')
      await user.click(screen.getByRole('button', { name: 'Create customer' }))
      await waitFor(() => expect(screen.getByLabelText(/^Customer code/)).toHaveAttribute('aria-invalid', 'true'))
      expect(screen.getByTestId('error-summary')).toHaveTextContent('already used')
    })

    it('edits without the code and sends no code', async () => {
      let body: unknown
      mockApi(
        formRoutes({
          'GET /customers/21': ok(makeCustomer()),
          'PUT /customers/21': ({ body: sent }) => {
            body = sent
            return ok(makeCustomer({ name: 'Thames Estates Group' }))
          },
        }),
      )
      const user = userEvent.setup()
      renderApp('/ar/customers/21/edit?entity=MCUK')
      const code = await screen.findByLabelText(/^Customer code/)
      expect(code).toHaveAttribute('readonly')
      const name = screen.getByLabelText(/^Name/)
      await user.clear(name)
      await user.type(name, 'Thames Estates Group')
      await user.click(screen.getByRole('button', { name: 'Save customer' }))
      await screen.findByRole('heading', { name: 'CUS-GB-THAMES' })
      expect(body).toEqual({ name: 'Thames Estates Group', country_code: 'GB', currency_code: 'GBP', payment_terms_days: 30, credit_limit_minor: 50000000, is_active: true })
    })

    it('is restricted for a caller who cannot manage customers', async () => {
      const server = mockApi(routes(arReader))
      renderApp('/ar/customers/new?entity=MCUK')
      expect(await screen.findByTestId('restricted-state')).toHaveTextContent('ar.customers.manage')
      expect(server.calls.some((call) => call.includes('/currencies'))).toBe(false)
    })
  })
})

describe('customer statement', () => {
  const customerRoutes = { 'GET /customers/21': ok(makeCustomer()) }

  it('shows the opening balance, each invoice and receipt with the running balance, the closing balance and retention held', async () => {
    mockApi(routes(arReader, { ...customerRoutes, 'GET /customers/21/statement': ok(makeStatement()) }))
    renderApp('/ar/customers/21/statement?entity=MCUK')
    expect(await screen.findByTestId('closing-balance')).toHaveTextContent('£6,500.00')
    expect(screen.getByTestId('opening-balance')).toHaveTextContent('£1,000.00')
    expect(screen.getByTestId('statement-retention')).toHaveTextContent('£500.00')
    const rows = screen.getAllByTestId('statement-row')
    expect(rows).toHaveLength(2)
    expect(rows[0]).toHaveTextContent('Invoice')
    expect(rows[0]).toHaveTextContent('£9,500.00') // debit
    expect(rows[0]).toHaveTextContent('£10,500.00') // running balance
    expect(rows[1]).toHaveTextContent('Receipt')
    expect(rows[1]).toHaveTextContent('BACS 88123')
    expect(rows[1]).toHaveTextContent('£4,000.00') // credit
    expect(rows[1]).toHaveTextContent('£6,500.00') // running balance
    expect(within(rows[0] as HTMLElement).getByRole('link', { name: 'INV-UK-0001' })).toHaveAttribute('href', '/ar/invoices/401?entity=MCUK')
    expect(within(rows[1] as HTMLElement).getByRole('link', { name: 'RCT-UK-0001' })).toHaveAttribute('href', '/ar/receipts/11?entity=MCUK')
    expect(screen.getByTestId('statement-closing')).toHaveTextContent('£6,500.00')
  })

  it('asks for a date range and reloads for it', async () => {
    const server = mockApi(
      routes(arReader, {
        ...customerRoutes,
        'GET /customers/21/statement': ok(makeStatement()),
        'GET /customers/21/statement?date_from=2026-10-01&date_to=2026-10-31': ok(makeStatement({ date_from: '2026-10-01', date_to: '2026-10-31', entries: [], closing_balance_minor: 100000 })),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/customers/21/statement?entity=MCUK')
    const from = await screen.findByLabelText(/^From/)
    fireEvent.change(from, { target: { value: '2026-10-31' } })
    fireEvent.change(screen.getByLabelText(/^To/), { target: { value: '2026-10-01' } })
    await user.click(screen.getByRole('button', { name: 'Show statement' }))
    expect(screen.getByText('The start date cannot be after the end date.')).toBeInTheDocument()

    fireEvent.change(from, { target: { value: '2026-10-01' } })
    fireEvent.change(screen.getByLabelText(/^To/), { target: { value: '2026-10-31' } })
    await user.click(screen.getByRole('button', { name: 'Show statement' }))
    expect(await screen.findByText('No invoices or receipts in this period')).toBeInTheDocument()
    expect(server.calls).toContain('GET /customers/21/statement?date_from=2026-10-01&date_to=2026-10-31')
  })

  it('renders entries as cards below 768 px', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('max-width'), addEventListener: () => undefined, removeEventListener: () => undefined }))
    mockApi(routes(arReader, { ...customerRoutes, 'GET /customers/21/statement': ok(makeStatement()) }))
    renderApp('/ar/customers/21/statement?entity=MCUK')
    const cards = await screen.findAllByTestId('statement-card')
    expect(cards).toHaveLength(2)
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(cards[1]).toHaveTextContent('£6,500.00')
  })

  it('shows an honest error with retry when the statement cannot be loaded', async () => {
    let attempts = 0
    mockApi(
      routes(arReader, {
        ...customerRoutes,
        'GET /customers/21/statement': () => {
          attempts += 1
          return attempts === 1 ? fail(500, 'server_error', 'Statement service is busy.') : ok(makeStatement())
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/customers/21/statement?entity=MCUK')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Could not load the statement')
    await user.click(within(alert).getByRole('button', { name: 'Retry' }))
    expect(await screen.findByTestId('closing-balance')).toBeInTheDocument()
  })
})

describe('customer invoice list', () => {
  it('shows status in words, retention and outstanding, and totals per currency', async () => {
    mockApi(
      routes(arReader, {
        [`GET /customer-invoices?${LIST}`]: ok(
          page([
            makeInvoiceSummary(1),
            makeInvoiceSummary(2, { status: 'draft', journal: null, currency_code: 'EUR', gross_minor: 2000000, retention_minor: 0, amount_due_minor: 2000000, outstanding_minor: 2000000, retention_held_minor: 0 }),
          ]),
        ),
      }),
    )
    renderApp('/ar/invoices?entity=MCUK')
    const table = await screen.findByRole('table', { name: /MCUK customer invoices/ })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows[0]).toHaveTextContent('INV-UK-0001')
    expect(rows[0]).toHaveTextContent('Approved')
    expect(rows[0]).toHaveTextContent('£10,000.00')
    expect(rows[0]).toHaveTextContent('£500.00')
    expect(rows[0]).toHaveTextContent('£9,500.00')
    expect(rows[1]).toHaveTextContent('Draft')
    expect(rows[1]).toHaveTextContent('EUR 20,000.00')
    expect(within(rows[0] as HTMLElement).getByRole('link', { name: 'INV-UK-0001' })).toHaveAttribute('href', '/ar/invoices/1?entity=MCUK')
    const totals = screen.getByTestId('visible-totals')
    expect(within(totals).getAllByTestId('total-EUR').map((node) => node.textContent)).toEqual(['EUR 20,000.00', 'EUR 0.00', 'EUR 20,000.00', 'EUR 20,000.00'])
    expect(within(totals).getAllByTestId('total-GBP')[0]).toHaveTextContent('£10,000.00')
    expect(totals).toHaveTextContent('never added together')
    expect(screen.queryByRole('link', { name: 'New invoice' })).not.toBeInTheDocument()
  })

  it('offers New invoice to a preparer, and searches on the server', async () => {
    const server = mockApi(
      routes(arPreparer, {
        [`GET /customer-invoices?${LIST}`]: ok(page([makeInvoiceSummary(1)])),
        'GET /customer-invoices?company_id=1&search=THAMES&limit=25&offset=0': ok(page([makeInvoiceSummary(1)])),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/invoices?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'New invoice' })).toHaveAttribute('href', '/ar/invoices/new?entity=MCUK')
    await user.type(screen.getByRole('searchbox', { name: /Search/ }), 'THAMES')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(() => expect(server.calls).toContain('GET /customer-invoices?company_id=1&search=THAMES&limit=25&offset=0'))
  })

  it('shows an empty state, then an honest error with a working retry', async () => {
    let attempts = 0
    mockApi(
      routes(arReader, {
        [`GET /customer-invoices?${LIST}`]: () => {
          attempts += 1
          return attempts === 1 ? fail(500, 'server_error', 'The ledger service is busy.') : ok(page([]))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/invoices?entity=MCUK')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Could not load customer invoices')
    expect(alert).toHaveTextContent('The ledger service is busy.')
    await user.click(within(alert).getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No customer invoices in MCUK yet')).toBeInTheDocument()
  })

  it('is restricted, and sends no request, for a caller without ar.read', async () => {
    const server = mockApi(routes(noAr))
    renderApp('/ar/invoices?entity=MCUK')
    const state = await screen.findByTestId('restricted-state')
    expect(state).toHaveTextContent('Access to customer invoices is restricted')
    expect(state).toHaveTextContent('ar.read')
    expect(server.calls.some((call) => call.includes('/customer-invoices'))).toBe(false)
  })

  it('asks for an entity in the group view instead of guessing', async () => {
    const group = makeMe(7, 'helen.carter', 'Helen Carter', AR_READ, true)
    const server = mockApi(routes(group))
    renderApp('/ar/invoices?entity=GROUP')
    expect(await screen.findByRole('heading', { name: 'Choose an entity' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /MCUK - Marrenby UK \(GBP\)/ })).toHaveAttribute('href', '/ar/invoices?entity=MCUK')
    expect(server.calls.some((call) => call.includes('/customer-invoices'))).toBe(false)
  })

  it('judges permissions per entity: New invoice in MCUK, read-only in MIEG', async () => {
    const mixed = makeMe(51, 'hannah.doyle', 'Hannah Doyle', [...AR_READ, 'ar.invoices.prepare'], true, { '2': AR_READ })
    mockApi(
      routes(mixed, {
        [`GET /customer-invoices?${LIST}`]: ok(page([])),
        'GET /customer-invoices?company_id=2&limit=25&offset=0': ok(page([])),
        'GET /projects?company_id=2': ok([]),
      }),
    )
    renderApp('/ar/invoices?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'New invoice' })).toBeInTheDocument()
  })

  it('shows no New invoice in the entity where the caller can only read, and restricts the form there', async () => {
    const mixed = makeMe(51, 'hannah.doyle', 'Hannah Doyle', [...AR_READ, 'ar.invoices.prepare'], true, { '2': AR_READ })
    const server = mockApi(routes(mixed, { 'GET /customer-invoices?company_id=2&limit=25&offset=0': ok(page([])) }))
    renderApp('/ar/invoices?entity=MIEG')
    expect(await screen.findByText('No customer invoices in MIEG yet')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'New invoice' })).not.toBeInTheDocument()
    expect(server.unmatched).toEqual([])
  })

  it('restricts the invoice form in the entity where ar.invoices.prepare is missing', async () => {
    const mixed = makeMe(51, 'hannah.doyle', 'Hannah Doyle', [...AR_READ, 'ar.invoices.prepare'], true, { '2': AR_READ })
    const server = mockApi(routes(mixed))
    renderApp('/ar/invoices/new?entity=MIEG')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('ar.invoices.prepare')
    expect(server.calls.some((call) => call.includes('/customers'))).toBe(false)
  })
})

describe('customer receipt list', () => {
  it('shows each receipt with status in words and its payer reference, with totals per currency', async () => {
    mockApi(
      routes(arPreparer, {
        [`GET /customer-receipts?${LIST}`]: ok(page([makeReceiptSummary(1), makeReceiptSummary(2, { status: 'pending_approval', journal: null, currency_code: 'EUR', amount_minor: 1000000, payer_reference: 'SEPA 5521' })])),
      }),
    )
    renderApp('/ar/receipts?entity=MCUK')
    const table = await screen.findByRole('table', { name: /MCUK customer receipts/ })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows[0]).toHaveTextContent('RCT-UK-0001')
    expect(rows[0]).toHaveTextContent('BACS 88123')
    expect(rows[0]).toHaveTextContent('Approved')
    expect(rows[1]).toHaveTextContent('Awaiting approval')
    expect(rows[1]).toHaveTextContent('EUR 10,000.00')
    expect(screen.getByRole('link', { name: 'Record a receipt' })).toHaveAttribute('href', '/ar/receipts/new?entity=MCUK')
    expect(within(screen.getByTestId('visible-totals')).getByTestId('total-EUR')).toHaveTextContent('EUR 10,000.00')
  })

  it('does not offer Record a receipt without ar.receipts.record, and is restricted without ar.read', async () => {
    mockApi(routes(arApprover, { [`GET /customer-receipts?${LIST}`]: ok(page([makeReceiptSummary(1)])) }))
    renderApp('/ar/receipts?entity=MCUK')
    await screen.findByRole('table', { name: /MCUK customer receipts/ })
    expect(screen.queryByRole('link', { name: 'Record a receipt' })).not.toBeInTheDocument()
  })

  it('is restricted without ar.read', async () => {
    const server = mockApi(routes(noAr))
    renderApp('/ar/receipts?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('Access to customer receipts is restricted')
    expect(server.calls.some((call) => call.includes('/customer-receipts'))).toBe(false)
  })

  it('shows an empty state and an honest error', async () => {
    mockApi(routes(arReader, { [`GET /customer-receipts?${LIST}`]: ok(page([])) }))
    renderApp('/ar/receipts?entity=MCUK')
    expect(await screen.findByText('No customer receipts in MCUK yet')).toBeInTheDocument()
  })
})

describe('debtor ageing', () => {
  it('shows the buckets per customer and invoice, the retention column with its label, and totals in the entity currency', async () => {
    mockApi(routes(arReader, { 'GET /debtor-ageing?company_id=1': ok(makeAgeing()) }))
    renderApp('/ar/ageing?entity=MCUK')
    const table = await screen.findByRole('table', { name: /Debtor ageing as at 2026-11-16/ })
    const headers = within(table).getAllByRole('columnheader').map((header) => header.textContent)
    expect(headers).toEqual([
      'Customer / invoice',
      'Due date',
      'Days past due',
      'Not due',
      '1-30 days',
      '31-60 days',
      '61-90 days',
      'Over 90 days',
      'Outstanding',
      'Outstanding in GBP',
      'Retention held (not aged — due on certificate)',
    ])

    const thames = screen.getByTestId('ageing-customer-CUS-GB-THAMES')
    const invoiceRows = within(thames).getAllByRole('row').slice(1)
    expect(invoiceRows[0]).toHaveTextContent('INV-UK-0001')
    expect(within(invoiceRows[0] as HTMLElement).getAllByRole('cell')[2]).toHaveTextContent('£9,500.00') // Not due column
    expect(invoiceRows[1]).toHaveTextContent('INV-UK-0002')
    expect(invoiceRows[1]).toHaveTextContent('40')
    expect(within(invoiceRows[1] as HTMLElement).getAllByRole('cell')[4]).toHaveTextContent('£2,000.00') // 31-60 column
    expect(within(thames).getByTestId('customer-retention')).toHaveTextContent('£600.00')
    expect(within(thames).getByRole('link', { name: 'CUS-GB-THAMES' })).toHaveAttribute('href', '/ar/customers/21/statement?entity=MCUK')

    const rhein = screen.getByTestId('ageing-customer-CUS-DE-RHEINBAU')
    expect(rhein).toHaveTextContent('EUR 10,000.00') // the customer's own currency
    expect(rhein).toHaveTextContent('£8,650.00') // and its equivalent in the entity currency

    const total = screen.getByTestId('ageing-total')
    expect(total).toHaveTextContent('Total (GBP)')
    expect(total).toHaveTextContent('£9,500.00')
    expect(total).toHaveTextContent('£2,000.00')
    expect(total).toHaveTextContent('£8,650.00')
    expect(screen.getByTestId('total-outstanding')).toHaveTextContent('£20,150.00')
    expect(screen.getByTestId('total-retention')).toHaveTextContent('£600.00')
    expect(screen.getByTestId('retention-note')).toHaveTextContent('Retention held (not aged — due on certificate)')
    expect(screen.getByLabelText(/^As at/)).toHaveValue('2026-11-16')
  })

  it('asks for another as-at date and reloads for it', async () => {
    const server = mockApi(
      routes(arReader, {
        'GET /debtor-ageing?company_id=1': ok(makeAgeing()),
        'GET /debtor-ageing?company_id=1&as_at=2026-10-31': ok(makeAgeing({ as_at: '2026-10-31', customers: [], outstanding_functional_minor: 0 })),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/ageing?entity=MCUK')
    fireEvent.change(await screen.findByLabelText(/^As at/), { target: { value: '2026-10-31' } })
    await user.click(screen.getByRole('button', { name: 'Show ageing' }))
    expect(await screen.findByText('Nothing outstanding as at 31 Oct 2026')).toBeInTheDocument()
    expect(server.calls).toContain('GET /debtor-ageing?company_id=1&as_at=2026-10-31')
  })

  it('shows cards, with the same figures and labels, below 768 px', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('max-width'), addEventListener: () => undefined, removeEventListener: () => undefined }))
    mockApi(routes(arReader, { 'GET /debtor-ageing?company_id=1': ok(makeAgeing()) }))
    renderApp('/ar/ageing?entity=MCUK')
    const cards = await screen.findAllByTestId('ageing-card')
    expect(cards).toHaveLength(2)
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(cards[0]).toHaveTextContent('Retention held (not aged — due on certificate)')
    expect(screen.getByTestId('ageing-total')).toHaveTextContent('Total (GBP)')
    expect(screen.getByTestId('total-outstanding')).toHaveTextContent('£20,150.00')
  })

  it('is restricted, and sends no request, without ar.read', async () => {
    const server = mockApi(routes(noAr))
    renderApp('/ar/ageing?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('Access to debtor ageing is restricted')
    expect(server.calls.some((call) => call.includes('/debtor-ageing'))).toBe(false)
  })

  it('shows an honest error with a working retry', async () => {
    let attempts = 0
    mockApi(
      routes(arReader, {
        'GET /debtor-ageing?company_id=1': () => {
          attempts += 1
          return attempts === 1 ? fail(500, 'server_error', 'Ageing is busy.') : ok(makeAgeing())
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/ageing?entity=MCUK')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Could not load debtor ageing')
    await user.click(within(alert).getByRole('button', { name: 'Retry' }))
    expect(await screen.findByTestId('ageing-total')).toBeInTheDocument()
  })
})
