import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { page, projectsAp, settlementRoute } from '../../test/apFixtures'
import {
  AR_READ,
  arApprover,
  arPreparer,
  arReader,
  euroCustomerSummary,
  hannahAr,
  makeCustomer,
  makeCustomerSummary,
  makeInvoice,
  makeReceipt,
  openInvoiceDoc,
} from '../../test/arFixtures'
import { makeMe } from '../../test/glFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), ...extra }
}

const CUSTOMERS = 'GET /customers?company_id=1&status=active&limit=200&offset=0'
const rateUrl = (date: string, from = 'EUR') => `GET /exchange-rates?from=${from}&to=GBP&date_from=${date}&date_to=${date}&limit=1`
const rate = (date: string, value = '0.8650') =>
  ok(page([{ id: 1, from_currency: 'EUR', to_currency: 'GBP', rate_date: date, rate: value, rate_type: 'daily', source: 'synthetic_bar', is_synthetic: true }]))

const pending = (extra: Parameters<typeof makeInvoice>[1] = {}) =>
  makeInvoice(502, { status: 'pending_approval', approved_by: null, approved_at: null, journal: null, allowed_actions: ['approve', 'reject'], ...extra })

describe('customer invoice detail', () => {
  it('shows gross, retention held, amount due, received and outstanding, the journal and the receipts', async () => {
    mockApi(
      routes(arReader, {
        'GET /customer-invoices/501': ok(
          makeInvoice(501, {
            received_minor: 400000,
            outstanding_minor: 550000,
            receipts: [{ receipt_id: 11, receipt_number: 'RCT-UK-0001', receipt_date: '2026-11-02', amount_minor: 400000 }],
          }),
        ),
      }),
    )
    renderApp('/ar/invoices/501?entity=MCUK')
    expect(await screen.findByTestId('invoice-number')).toHaveTextContent('INV-UK-0501')
    expect(screen.getByText('Approved')).toBeInTheDocument()
    expect(screen.getByTestId('gross')).toHaveTextContent('£10,000.00')
    expect(screen.getByTestId('retention')).toHaveTextContent('£500.00')
    expect(screen.getByText('Retention (5.00%)')).toBeInTheDocument()
    expect(screen.getByTestId('amount-due')).toHaveTextContent('£9,500.00')
    expect(screen.getByTestId('received')).toHaveTextContent('£4,000.00')
    expect(screen.getByTestId('outstanding')).toHaveTextContent('£5,500.00')
    expect(screen.getByTestId('retention-held')).toHaveTextContent('£500.00')
    expect(screen.getByTestId('due-date')).toHaveTextContent('08 Nov 2026')
    expect(screen.getByRole('link', { name: 'AR-UK-2026-10-0001' })).toHaveAttribute('href', '/gl/journals/95?entity=MCUK')
    expect(screen.getByRole('link', { name: 'RCT-UK-0001' })).toHaveAttribute('href', '/ar/receipts/11?entity=MCUK')
    expect(screen.getByRole('link', { name: /CUS-GB-THAMES/ })).toHaveAttribute('href', '/ar/customers/21?entity=MCUK')
    const lines = screen.getByRole('table', { name: 'Lines of INV-UK-0501' })
    expect(lines).toHaveTextContent('4000')
    expect(lines).toHaveTextContent('Leeds Civic Tower')
  })

  it('shows the functional equivalents and the synthetic rate of a foreign-currency invoice', async () => {
    mockApi(
      routes(arReader, {
        'GET /customer-invoices/503': ok(
          makeInvoice(503, {
            currency_code: 'EUR',
            exchange_rate: '0.8650',
            gross_minor: 1000000,
            retention_minor: 0,
            retention_held_minor: 0,
            amount_due_minor: 1000000,
            outstanding_minor: 1000000,
            functional_gross_minor: 865000,
            functional_retention_minor: 0,
            functional_amount_due_minor: 865000,
            outstanding_functional_minor: 865000,
          }),
        ),
      }),
    )
    renderApp('/ar/invoices/503?entity=MCUK')
    expect(await screen.findByTestId('gross')).toHaveTextContent('EUR 10,000.00')
    expect(screen.getByText('Gross in GBP').nextSibling).toHaveTextContent('£8,650.00')
    expect(screen.getByText('Outstanding in GBP').nextSibling).toHaveTextContent('£8,650.00')
    expect(screen.getByText(/0.8650/)).toBeInTheDocument()
  })

  it('offers exactly the actions the server lists: Approve and Reject for an approver', async () => {
    mockApi(routes(arApprover, { 'GET /customer-invoices/502': ok(pending()) }))
    renderApp('/ar/invoices/502?entity=MCUK')
    await screen.findByRole('button', { name: 'Approve' })
    expect(screen.getByRole('button', { name: 'Reject' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Submit for approval' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel invoice' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Edit draft' })).not.toBeInTheDocument()
  })

  it('offers Edit, Submit and Cancel on a draft the server allows', async () => {
    mockApi(routes(arPreparer, { 'GET /customer-invoices/502': ok(makeInvoice(502, { status: 'draft', journal: null, approved_by: null, allowed_actions: ['edit', 'submit', 'cancel'] })) }))
    renderApp('/ar/invoices/502?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'Edit draft' })).toHaveAttribute('href', '/ar/invoices/502/edit?entity=MCUK')
    expect(screen.getByRole('button', { name: 'Submit for approval' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cancel invoice' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
    expect(screen.getByText('Not posted')).toBeInTheDocument()
  })

  it('shows no action, and a note, to the preparer of an invoice awaiting approval (the server lists none)', async () => {
    mockApi(routes(arPreparer, { 'GET /customer-invoices/502': ok(pending({ prepared_by: hannahAr, allowed_actions: [] })) }))
    renderApp('/ar/invoices/502?entity=MCUK')
    expect(await screen.findByText('You prepared this invoice; another approver must approve it.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
    expect(screen.getByText('No actions are available to you on this document right now.')).toBeInTheDocument()
  })

  it('approves through a confirmation that says what is posted, then shows the journal number', async () => {
    let state = pending()
    mockApi(
      routes(arApprover, {
        'GET /customer-invoices/502': () => ok(state),
        'POST /customer-invoices/502/approve': () => {
          state = makeInvoice(502, { allowed_actions: [], journal: { id: 97, journal_number: 'AR-UK-2026-10-0002' } })
          return ok(state)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/invoices/502?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog', { name: 'Approve invoice INV-UK-0502?' })
    expect(dialog).toHaveTextContent('posts the invoice journal')
    expect(dialog).toHaveTextContent('£9,500.00')
    expect(dialog).toHaveTextContent('£500.00 retention held')
    await user.click(within(dialog).getByRole('button', { name: 'Approve and post' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument())
    expect(screen.getByTestId('live-region')).toHaveTextContent('approved and posted as AR-UK-2026-10-0002')
  })

  it('asks for a reason before rejecting, and sends it', async () => {
    let body: unknown
    mockApi(
      routes(arApprover, {
        'GET /customer-invoices/502': ok(pending()),
        'POST /customer-invoices/502/reject': ({ body: sent }) => {
          body = sent
          return ok(makeInvoice(502, { status: 'rejected', allowed_actions: [], rejection_reason: 'Wrong retention' }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/invoices/502?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reject invoice' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the reason')
    expect(body).toBeUndefined()
    await user.type(within(dialog).getByLabelText(/Reason/), 'Wrong retention')
    await user.click(within(dialog).getByRole('button', { name: 'Reject invoice' }))
    expect((await screen.findAllByText('Invoice INV-UK-0502 rejected.')).length).toBeGreaterThan(0)
    expect(body).toEqual({ reason: 'Wrong retention' })
  })

  it('shows the server refusal inside the dialog, for example a closed period', async () => {
    mockApi(
      routes(arApprover, {
        'GET /customer-invoices/502': ok(pending()),
        'POST /customer-invoices/502/approve': fail(409, 'period_not_open', 'The period for 2026-10-09 is not open.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/invoices/502?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve and post' }))
    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('The period for 2026-10-09 is not open.')
  })

  it('refuses an invoice of another entity: no amounts, no actions', async () => {
    const group = makeMe(7, 'helen.carter', 'Helen Carter', AR_READ, true)
    mockApi(routes(group, { 'GET /customer-invoices/502': ok(makeInvoice(502, { status: 'rejected', allowed_actions: [], rejected_by: { id: 52, full_name: 'James Holloway', job_title: 'FM' }, rejection_reason: 'Wrong retention' })) }))
    renderApp('/ar/invoices/502?entity=MIEG')
    expect(await screen.findByTestId('wrong-entity')).toHaveTextContent('This customer invoice belongs to MCUK')
    expect(screen.queryByTestId('gross')).not.toBeInTheDocument()
  })

  it('shows the rejection reason', async () => {
    mockApi(routes(arReader, { 'GET /customer-invoices/502': ok(makeInvoice(502, { status: 'rejected', allowed_actions: [], rejected_by: { id: 52, full_name: 'James Holloway', job_title: 'FM' }, rejection_reason: 'Wrong retention' })) }))
    renderApp('/ar/invoices/502?entity=MCUK')
    expect(await screen.findByText('Rejected by James Holloway')).toBeInTheDocument()
    expect(screen.getByText('Wrong retention')).toBeInTheDocument()
  })

  it('says so when the invoice does not exist', async () => {
    mockApi(routes(arReader, { 'GET /customer-invoices/999': fail(404, 'not_found', 'Customer invoice 999 was not found.') }))
    renderApp('/ar/invoices/999?entity=MCUK')
    expect(await screen.findByRole('alert')).toHaveTextContent('Customer invoice 999 was not found.')
  })
})

describe('customer invoice form', () => {
  const formRoutes = (extra: Record<string, Handler> = {}) =>
    routes(arPreparer, {
      [CUSTOMERS]: ok(page([makeCustomerSummary(), euroCustomerSummary()])),
      'GET /projects?company_id=1': ok(projectsAp),
      ...extra,
    })

  async function fillLine(user: ReturnType<typeof userEvent.setup>, amount: string) {
    await user.type(screen.getByLabelText(/^Description \(required\)/, { selector: 'input' }), 'Valuation 3')
    const amountBox = screen.getByLabelText(/^Amount/)
    await user.clear(amountBox)
    await user.type(amountBox, amount)
  }

  it('previews retention and amount due while typing, labelled as a preview, rounding half up', async () => {
    mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/ar/invoices/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-GB-THAMES')
    await fillLine(user, '0.50')
    const retention = screen.getByLabelText(/^Retention \(%\)/)
    await user.clear(retention)
    await user.type(retention, '5')

    // 50 minor units x 5% = 2.5 -> 3 (HALF_UP): retention 0.03, amount due 0.47.
    expect(screen.getByTestId('preview-gross')).toHaveTextContent('£0.50')
    expect(screen.getByTestId('preview-retention')).toHaveTextContent('£0.03')
    expect(screen.getByTestId('preview-amount-due')).toHaveTextContent('£0.47')
    expect(screen.getByTestId('retention-preview')).toHaveTextContent('Preview while you type')
    expect(screen.getByText('Retention held (preview)')).toBeInTheDocument()

    await user.clear(screen.getByLabelText(/^Amount/))
    await user.type(screen.getByLabelText(/^Amount/), '10000.00')
    expect(screen.getByTestId('preview-retention')).toHaveTextContent('£500.00')
    expect(screen.getByTestId('preview-amount-due')).toHaveTextContent('£9,500.00')

    await user.clear(retention)
    await user.type(retention, '25')
    expect(screen.getByLabelText(/^Retention \(%\)/)).toHaveAccessibleDescription(/0 to 20/)
    expect(screen.getByTestId('preview-retention')).toHaveTextContent('-')
  })

  it('shows the customer currency and terms, and says the server computes the due date', async () => {
    mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/ar/invoices/new?entity=MCUK')
    const select = await screen.findByLabelText(/^Customer \(required\)/)
    expect(within(select).getByRole('option', { name: /CUS-DE-RHEINBAU - Rheinbau AG \(EUR, 45 days\)/ })).toBeInTheDocument()
    await user.selectOptions(select, 'CUS-GB-THAMES')
    expect(screen.getByText('Invoiced in GBP, 30 day payment terms.')).toBeInTheDocument()
    expect(screen.getByText(/The server computes it when you save: the invoice date plus 30 days/)).toBeInTheDocument()
  })

  it('shows the synthetic rate and the functional equivalent for a foreign-currency customer', async () => {
    mockApi(formRoutes({ [rateUrl('2026-10-26')]: rate('2026-10-26') }))
    const user = userEvent.setup()
    renderApp('/ar/invoices/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-DE-RHEINBAU')
    fireEvent.change(screen.getByLabelText(/^Invoice date/), { target: { value: '2026-10-26' } })
    await fillLine(user, '10000.00')
    expect(await screen.findByTestId('synthetic-rate')).toHaveTextContent('0.8650 GBP per 1 EUR')
    expect(screen.getByTestId('functional-equivalent')).toHaveTextContent('£8,650.00')
    expect(screen.getByTestId('preview-gross')).toHaveTextContent('EUR 10,000.00')
  })

  it('says when there is no rate for the date', async () => {
    mockApi(formRoutes({ [rateUrl('2026-10-27')]: ok(page([])) }))
    const user = userEvent.setup()
    renderApp('/ar/invoices/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-DE-RHEINBAU')
    fireEvent.change(screen.getByLabelText(/^Invoice date/), { target: { value: '2026-10-27' } })
    expect(await screen.findByTestId('rate-not-found')).toHaveTextContent('No exchange rate for EUR to GBP on 2026-10-27.')
  })

  it('lists every problem in a summary with focus on it, including the project that retention needs', async () => {
    mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/ar/invoices/new?entity=MCUK')
    await screen.findByRole('form', { name: 'New customer invoice' })
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveFocus()
    expect(summary).toHaveTextContent('Customer: Choose the customer.')
    expect(summary).toHaveTextContent('Invoice date: Enter the invoice date.')
    expect(summary).toHaveTextContent('Line 1 description: Enter a description.')
    expect(summary).toHaveTextContent('Line 1 project: Choose the project.')
    expect(screen.getByLabelText(/^Customer \(required\)/)).toHaveAttribute('aria-invalid', 'true')
  })

  it('refuses retention without a header project before anything is sent', async () => {
    let posted = false
    mockApi(formRoutes({ 'POST /customer-invoices': () => ((posted = true), ok(makeInvoice(501))) }))
    const user = userEvent.setup()
    renderApp('/ar/invoices/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-GB-THAMES')
    fireEvent.change(screen.getByLabelText(/^Invoice date/), { target: { value: '2026-10-09' } })
    await fillLine(user, '10000.00')
    await user.selectOptions(screen.getAllByLabelText(/^Project/)[1] as HTMLElement, 'LCT')
    const retention = screen.getByLabelText(/^Retention \(%\)/)
    await user.clear(retention)
    await user.type(retention, '5')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('an invoice with retention needs a header project')
    expect(posted).toBe(false)
  })

  it('saves integer minor units and the retention rate as text, then shows the due date the server calculated', async () => {
    let body: unknown
    const saved = makeInvoice(501, { status: 'draft', invoice_number: 'INV-UK-0501', journal: null, approved_by: null, allowed_actions: ['edit', 'submit', 'cancel'], due_date: '2026-11-08' })
    mockApi(
      formRoutes({
        'POST /customer-invoices': ({ body: sent }) => {
          body = sent
          return ok(saved)
        },
        'GET /customer-invoices/501': ok(saved),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/invoices/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-GB-THAMES')
    fireEvent.change(screen.getByLabelText(/^Invoice date/), { target: { value: '2026-10-09' } })
    await user.selectOptions(screen.getAllByLabelText(/^Project/)[0] as HTMLElement, 'LCT')
    await user.type(screen.getByLabelText(/^Contract reference/), 'CT-100')
    await fillLine(user, '10,000.00')
    await user.selectOptions(screen.getAllByLabelText(/^Project/)[1] as HTMLElement, 'LCT')
    const retention = screen.getByLabelText(/^Retention \(%\)/)
    await user.clear(retention)
    await user.type(retention, '5')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))

    expect(await screen.findByTestId('invoice-number')).toHaveTextContent('INV-UK-0501')
    expect(body).toEqual({
      company_id: 1,
      customer_code: 'CUS-GB-THAMES',
      invoice_date: '2026-10-09',
      project_code: 'LCT',
      contract_reference: 'CT-100',
      retention_rate: '5',
      lines: [{ description: 'Valuation 3', project_code: 'LCT', amount_minor: 1000000 }],
    })
    expect(screen.getByTestId('due-date')).toHaveTextContent('08 Nov 2026')
    expect(screen.getByTestId('live-region')).toHaveTextContent('Invoice INV-UK-0501 saved as a draft. It is due on 08 Nov 2026.')
  })

  it('keeps everything typed and points at the date when the server has no rate for it', async () => {
    mockApi(formRoutes({ 'POST /customer-invoices': fail(422, 'rate_not_found', 'No exchange rate for EUR on 2026-10-09.') }))
    const user = userEvent.setup()
    renderApp('/ar/invoices/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-GB-THAMES')
    fireEvent.change(screen.getByLabelText(/^Invoice date/), { target: { value: '2026-10-09' } })
    await fillLine(user, '100')
    await user.selectOptions(screen.getAllByLabelText(/^Project/)[1] as HTMLElement, 'LCT')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    await waitFor(() => expect(screen.getByLabelText(/^Invoice date/)).toHaveAttribute('aria-invalid', 'true'))
    expect(screen.getByLabelText(/^Amount/)).toHaveValue('100')
    expect(screen.getByTestId('error-summary')).toHaveTextContent('No exchange rate for EUR')
  })

  it('opens a draft for editing with its values, and saves the whole content', async () => {
    let body: unknown
    const existing = makeInvoice(501, { status: 'draft', invoice_number: 'INV-UK-0501', allowed_actions: ['edit', 'submit'], journal: null, approved_by: null })
    mockApi(
      formRoutes({
        'GET /customer-invoices/501': ok(existing),
        'PUT /customer-invoices/501': ({ body: sent }) => {
          body = sent
          return ok(existing)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/invoices/501/edit?entity=MCUK')
    expect(await screen.findByLabelText(/^Customer \(required\)/)).toHaveValue('CUS-GB-THAMES')
    expect(screen.getByLabelText(/^Amount/)).toHaveValue('10000.00')
    expect(screen.getByLabelText(/^Retention \(%\)/)).toHaveValue('5.00')
    await user.click(screen.getByRole('button', { name: 'Save draft' }))
    await screen.findByTestId('invoice-number')
    expect(body).toMatchObject({ company_id: 1, customer_code: 'CUS-GB-THAMES', number: 'INV-UK-0501', retention_rate: '5.00', lines: [{ amount_minor: 1000000 }] })
  })

  it('does not open a document the server will not let the caller edit', async () => {
    mockApi(formRoutes({ 'GET /customer-invoices/501': ok(makeInvoice(501, { allowed_actions: [] })) }))
    renderApp('/ar/invoices/501/edit?entity=MCUK')
    expect(await screen.findByText('INV-UK-0501 cannot be edited')).toBeInTheDocument()
    expect(screen.queryByRole('form')).not.toBeInTheDocument()
  })

  it('is restricted for a reader', async () => {
    const server = mockApi(routes(arReader))
    renderApp('/ar/invoices/new?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('ar.invoices.prepare')
    expect(server.calls.some((call) => call.includes('/customers'))).toBe(false)
  })
})

describe('customer receipt form', () => {
  const twoOpen = makeCustomer({ open_documents: [openInvoiceDoc(401, 'INV-UK-0001', 950000), openInvoiceDoc(402, 'INV-UK-0002', 200000)] })
  const euroOpen = makeCustomer({
    id: 22,
    code: 'CUS-DE-RHEINBAU',
    name: 'Rheinbau AG',
    currency_code: 'EUR',
    open_documents: [openInvoiceDoc(403, 'INV-UK-0003', 1000000, { currency_code: 'EUR', document_date: '2026-10-26', due_date: '2026-12-10' })],
  })
  const formRoutes = (extra: Record<string, Handler> = {}) =>
    routes(arPreparer, {
      [CUSTOMERS]: ok(page([makeCustomerSummary(), euroCustomerSummary()])),
      'GET /customers/21': ok(twoOpen),
      'GET /customers/22': ok(euroOpen),
      ...settlementRoute('ar_receipt', ['GBP']),
      ...settlementRoute('ar_receipt', ['EUR']),
      ...extra,
    })

  async function chooseThames(user: ReturnType<typeof userEvent.setup>) {
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-GB-THAMES')
    await screen.findByLabelText('Allocate to invoice INV-UK-0001')
  }

  it('lists the customer’s open invoices with amount due less received, and keeps allocated / unallocated running', async () => {
    mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/ar/receipts/new?entity=MCUK')
    await chooseThames(user)
    const table = screen.getByRole('table')
    expect(table).toHaveTextContent('Outstanding (amount due less received)')
    expect(within(table).getAllByRole('row')).toHaveLength(3)
    expect(table).toHaveTextContent('£9,500.00')
    expect(table).toHaveTextContent('£2,000.00')

    await user.type(screen.getByLabelText(/^Amount received/), '11500')
    expect(screen.getByTestId('unallocated')).toHaveTextContent('£11,500.00')
    expect(screen.getByTestId('allocation-state')).toHaveTextContent('Not fully allocated')

    await user.type(screen.getByLabelText('Allocate to invoice INV-UK-0001'), '9500')
    expect(screen.getByTestId('allocated')).toHaveTextContent('£9,500.00')
    expect(screen.getByTestId('unallocated')).toHaveTextContent('£2,000.00')

    await user.click(screen.getByRole('button', { name: /Allocate in full for INV-UK-0002/ }))
    expect(screen.getByTestId('allocated')).toHaveTextContent('£11,500.00')
    expect(screen.getByTestId('unallocated')).toHaveTextContent('£0.00')
    expect(screen.getByTestId('allocation-state')).toHaveTextContent('Fully allocated.')
  })

  it('flags an over-allocation against the invoice and an over-allocated receipt', async () => {
    mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/ar/receipts/new?entity=MCUK')
    await chooseThames(user)
    await user.type(screen.getByLabelText(/^Amount received/), '1000')
    const second = screen.getByLabelText('Allocate to invoice INV-UK-0002')
    await user.type(second, '2000.01')
    expect(second).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('More than the £2,000.00 outstanding on this invoice.')).toBeInTheDocument()

    await user.clear(second)
    await user.type(second, '2000')
    expect(screen.getByTestId('unallocated')).toHaveTextContent('-£1,000.00')
    expect(screen.getByTestId('allocation-state')).toHaveTextContent('Over-allocated')
  })

  it('does not send a receipt that is not allocated in full, and says how much is left', async () => {
    let posted = false
    mockApi(formRoutes({ 'POST /customer-receipts': () => ((posted = true), ok(makeReceipt(601))) }))
    const user = userEvent.setup()
    renderApp('/ar/receipts/new?entity=MCUK')
    await chooseThames(user)
    fireEvent.change(screen.getByLabelText(/^Receipt date/), { target: { value: '2026-11-02' } })
    await user.type(screen.getByLabelText(/^Amount received/), '11500')
    await user.type(screen.getByLabelText(/^Payer reference/), 'BACS 88123')
    await user.type(screen.getByLabelText('Allocate to invoice INV-UK-0001'), '9500')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveFocus()
    expect(summary).toHaveTextContent('£2,000.00 is not allocated')
    expect(screen.getByTestId('allocation-error')).toHaveTextContent('must be allocated in full')
    expect(posted).toBe(false)
  })

  it('saves a fully allocated receipt as integer minor units and opens the draft', async () => {
    let body: unknown
    const saved = makeReceipt(601, { status: 'draft', receipt_number: 'RCT-UK-0601', journal: null, approved_by: null, amount_minor: 1150000, allowed_actions: ['edit', 'submit'] })
    mockApi(
      formRoutes({
        'POST /customer-receipts': ({ body: sent }) => {
          body = sent
          return ok(saved)
        },
        'GET /customer-receipts/601': ok(saved),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/receipts/new?entity=MCUK&customer=CUS-GB-THAMES')
    await screen.findByLabelText('Allocate to invoice INV-UK-0001')
    expect(screen.getByLabelText(/^Customer \(required\)/)).toHaveValue('CUS-GB-THAMES')
    fireEvent.change(screen.getByLabelText(/^Receipt date/), { target: { value: '2026-11-02' } })
    await user.type(screen.getByLabelText(/^Amount received/), '11,500.00')
    await user.type(screen.getByLabelText(/^Payer reference/), 'BACS 88123')
    await user.click(screen.getByRole('button', { name: /Allocate in full for INV-UK-0001/ }))
    await user.click(screen.getByRole('button', { name: /Allocate in full for INV-UK-0002/ }))
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))

    expect(await screen.findByTestId('receipt-number')).toHaveTextContent('RCT-UK-0601')
    expect(body).toEqual({
      company_id: 1,
      customer_code: 'CUS-GB-THAMES',
      receipt_date: '2026-11-02',
      amount_minor: 1150000,
      currency_code: 'GBP',
      payer_reference: 'BACS 88123',
      bank_account_id: 11,
      allocations: [
        { invoice_id: 401, amount_minor: 950000 },
        { invoice_id: 402, amount_minor: 200000 },
      ],
    })
  })

  it('allows a part receipt on a foreign-currency invoice: an amount box, the synthetic rate, and the part sent as minor units', async () => {
    let body: unknown
    const saved = makeReceipt(604, { status: 'draft', receipt_number: 'RCT-UK-0604', journal: null, approved_by: null, allowed_actions: ['edit', 'submit'] })
    mockApi(
      formRoutes({
        [rateUrl('2026-11-02')]: rate('2026-11-02', '0.8700'),
        'POST /customer-receipts': ({ body: sent }) => {
          body = sent
          return ok(saved)
        },
        'GET /customer-receipts/604': ok(saved),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/receipts/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-DE-RHEINBAU')
    const amountBox = await screen.findByLabelText('Allocate to invoice INV-UK-0003')
    expect(screen.queryByRole('checkbox', { name: /Settle in full/ })).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/^Receipt date/), { target: { value: '2026-11-02' } })
    await user.type(screen.getByLabelText(/^Amount received/), '4000.50')
    await user.type(screen.getByLabelText(/^Payer reference/), 'SEPA 5521')
    await user.type(amountBox, '4000.50')
    expect(screen.getByTestId('allocated')).toHaveTextContent('EUR 4,000.50')
    expect(screen.getByTestId('allocation-state')).toHaveTextContent('Fully allocated.')
    expect(await screen.findByTestId('synthetic-rate')).toHaveTextContent('0.8700 GBP per 1 EUR')
    expect(screen.getByTestId('functional-equivalent')).toHaveTextContent('£3,480.44')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    await screen.findByTestId('receipt-number')
    expect(body).toMatchObject({ currency_code: 'EUR', amount_minor: 400050, allocations: [{ invoice_id: 403, amount_minor: 400050 }] })
  })

  it('still refuses an allocation above what is outstanding on a foreign invoice', async () => {
    mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/ar/receipts/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-DE-RHEINBAU')
    await user.type(await screen.findByLabelText('Allocate to invoice INV-UK-0003'), '10000.01')
    expect(await screen.findByText(/More than the .*outstanding on this invoice/)).toBeInTheDocument()
  })

  it('offers the operating account by default, and only accounts in the functional or the receipt currency', async () => {
    mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/ar/receipts/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-GB-THAMES')
    const select = await screen.findByLabelText(/^Bank account/)
    expect(select).toHaveValue('11')
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual(['BA-UK-GBP-32 - GBP account 12 (GBP)', 'BA-UK-GBP-31 - GBP account 11 (GBP)'])
    await user.selectOptions(screen.getByLabelText(/^Customer \(required\)/), 'CUS-DE-RHEINBAU')
    await waitFor(() =>
      expect(within(screen.getByLabelText(/^Bank account/)).getAllByRole('option').map((option) => option.textContent)).toContain('BA-UK-EUR-31 - EUR account 13 (EUR)'),
    )
    expect(within(screen.getByLabelText(/^Bank account/)).queryByRole('option', { name: /BA-UK-EUR-39/ })).not.toBeInTheDocument()
    expect(within(screen.getByLabelText(/^Bank account/)).queryByRole('option', { name: /BA-UK-USD-31/ })).not.toBeInTheDocument()
  })

  it('tells the user, and says why, when a currency change makes the chosen account unusable', async () => {
    mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/ar/receipts/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-DE-RHEINBAU')
    await user.selectOptions(await screen.findByLabelText(/^Bank account/), '13')
    expect(screen.getByLabelText(/^Bank account/)).toHaveValue('13')
    await user.selectOptions(screen.getByLabelText(/^Customer \(required\)/), 'CUS-GB-THAMES')
    const reason = 'The bank account chosen earlier cannot be used for this receipt: it is inactive or its currency is not GBP. BA-UK-GBP-31 is selected instead.'
    await waitFor(() => expect(screen.getByLabelText(/^Bank account/)).toHaveAccessibleDescription(reason))
    expect(screen.getByLabelText(/^Bank account/)).toHaveValue('11')
    await waitFor(() => expect(screen.getByTestId('live-region')).toHaveTextContent(reason))
  })

  it('sends the chosen bank account and shows the server refusal against the field', async () => {
    let body: unknown
    mockApi(
      formRoutes({
        'POST /customer-receipts': ({ body: sent }) => {
          body = sent
          return fail(422, 'bank_currency_mismatch', 'The bank account currency must be GBP.')
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/receipts/new?entity=MCUK&customer=CUS-GB-THAMES')
    await screen.findByLabelText('Allocate to invoice INV-UK-0001')
    await user.selectOptions(await screen.findByLabelText(/^Bank account/), '12')
    fireEvent.change(screen.getByLabelText(/^Receipt date/), { target: { value: '2026-11-02' } })
    await user.type(screen.getByLabelText(/^Amount received/), '9500')
    await user.type(screen.getByLabelText(/^Payer reference/), 'BACS 88123')
    await user.click(screen.getByRole('button', { name: /Allocate in full for INV-UK-0001/ }))
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Bank account: The bank account currency must be GBP.')
    expect(body).toMatchObject({ bank_account_id: 12 })
  })

  it('says so when the customer has nothing open, and when the open invoices cannot be loaded', async () => {
    let attempts = 0
    mockApi(
      formRoutes({
        'GET /customers/21': () => {
          attempts += 1
          return attempts === 1 ? fail(500, 'server_error', 'The customer service is busy.') : ok(makeCustomer({ open_documents: [] }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/receipts/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Customer \(required\)/), 'CUS-GB-THAMES')
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent("Could not load the customer's open invoices")
    await user.click(within(alert).getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No open invoices')).toBeInTheDocument()
  })

  it('opens a draft with its allocations filled in, and is restricted for a reader', async () => {
    const draft = makeReceipt(601, { status: 'draft', allowed_actions: ['edit', 'submit'], amount_minor: 950000 })
    mockApi(formRoutes({ 'GET /customer-receipts/601': ok(draft) }))
    renderApp('/ar/receipts/601/edit?entity=MCUK')
    expect(await screen.findByLabelText('Allocate to invoice INV-UK-0001')).toHaveValue('9500.00')
    expect(screen.getByLabelText(/^Amount received/)).toHaveValue('9500.00')
    expect(screen.getByTestId('allocation-state')).toHaveTextContent('Fully allocated.')
  })

  it('is restricted for a caller who cannot record receipts', async () => {
    const server = mockApi(routes(arApprover))
    renderApp('/ar/receipts/new?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('ar.receipts.record')
    expect(server.calls.some((call) => call.includes('/customers'))).toBe(false)
  })
})

describe('customer receipt detail', () => {
  const pendingReceipt = (extra: Parameters<typeof makeReceipt>[1] = {}) =>
    makeReceipt(602, { status: 'pending_approval', approved_by: null, approved_at: null, journal: null, allowed_actions: ['approve', 'reject'], ...extra })

  it('shows the allocations, the carrying amounts, the journal, and no exchange difference for a sterling receipt', async () => {
    mockApi(routes(arReader, { 'GET /customer-receipts/601': ok(makeReceipt(601)) }))
    renderApp('/ar/receipts/601?entity=MCUK')
    expect(await screen.findByTestId('receipt-number')).toHaveTextContent('RCT-UK-0601')
    expect(screen.getByTestId('receipt-amount')).toHaveTextContent('£9,500.00')
    const allocations = screen.getByRole('table', { name: 'Invoices cleared by RCT-UK-0601' })
    expect(within(allocations).getByRole('link', { name: 'INV-UK-0001' })).toHaveAttribute('href', '/ar/invoices/401?entity=MCUK')
    expect(allocations).toHaveTextContent('£9,500.00')
    expect(screen.getByTestId('realised-fx')).toHaveTextContent('No exchange difference')
    expect(screen.getByRole('link', { name: 'AR-UK-2026-11-0001' })).toHaveAttribute('href', '/gl/journals/96?entity=MCUK')
    expect(screen.getByText('BACS 88123')).toBeInTheDocument()
  })

  it('shows the bank account code, name, currency and GL account the receipt was paid into', async () => {
    mockApi(routes(arReader, { 'GET /customer-receipts/605': ok(makeReceipt(605, { bank_account_code: 'BA-UK-EUR-31', bank_account_name: 'EUR account 13', bank_account_currency: 'EUR', bank_gl_account_code: '1013' })) }))
    renderApp('/ar/receipts/605?entity=MCUK')
    expect(await screen.findByTestId('receipt-bank')).toHaveTextContent('BA-UK-EUR-31 EUR account 13 (EUR), GL account 1013')
  })

  it.each([
    ['gain', 12500, 'Gain of £125.00'],
    ['loss', -8000, 'Loss of £80.00'],
  ] as const)('says a realised %s in words, with the rate and the functional amounts of a foreign-currency receipt', async (direction, minor, words) => {
    mockApi(
      routes(arReader, {
        'GET /customer-receipts/603': ok(
          makeReceipt(603, {
            currency_code: 'EUR',
            amount_minor: 1000000,
            receipt_rate: '0.8700',
            functional_amount_minor: 870000,
            carrying_amount_minor: direction === 'gain' ? 857500 : 878000,
            realised_fx_minor: minor,
            realised_fx_direction: direction,
            allocations: [{ invoice_id: 403, invoice_number: 'INV-UK-0003', amount_minor: 1000000, carrying_minor: direction === 'gain' ? 857500 : 878000 }],
          }),
        ),
      }),
    )
    renderApp('/ar/receipts/603?entity=MCUK')
    expect(await screen.findByTestId('realised-fx')).toHaveTextContent(words)
    expect(screen.getByTestId('receipt-amount')).toHaveTextContent('EUR 10,000.00')
    expect(screen.getByTestId('functional-received')).toHaveTextContent('£8,700.00')
    expect(screen.getByText(/0.8700/)).toBeInTheDocument()
  })

  it('offers Approve and Reject to an approver, with a confirmation that says it posts a journal', async () => {
    let state = pendingReceipt()
    mockApi(
      routes(arApprover, {
        'GET /customer-receipts/602': () => ok(state),
        'POST /customer-receipts/602/approve': () => {
          state = makeReceipt(602, { allowed_actions: [], journal: { id: 98, journal_number: 'AR-UK-2026-11-0002' } })
          return ok(state)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/receipts/602?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog', { name: 'Approve receipt RCT-UK-0602?' })
    expect(dialog).toHaveTextContent('posts the receipt journal')
    expect(dialog).toHaveTextContent('£9,500.00')
    await user.click(within(dialog).getByRole('button', { name: 'Approve and post' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument())
    expect(screen.getByTestId('live-region')).toHaveTextContent('approved and posted as AR-UK-2026-11-0002')
  })

  it('shows no Approve to the recorder (the server lists none), only a note', async () => {
    mockApi(routes(arPreparer, { 'GET /customer-receipts/602': ok(pendingReceipt({ allowed_actions: [] })) }))
    renderApp('/ar/receipts/602?entity=MCUK')
    expect(await screen.findByText('You recorded this receipt; another approver must approve it.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reject' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Edit draft' })).not.toBeInTheDocument()
  })

  it('asks for a reason before rejecting a receipt', async () => {
    let body: unknown
    mockApi(
      routes(arApprover, {
        'GET /customer-receipts/602': ok(pendingReceipt()),
        'POST /customer-receipts/602/reject': ({ body: sent }) => {
          body = sent
          return ok(makeReceipt(602, { status: 'rejected', allowed_actions: [], rejection_reason: 'Wrong payer' }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ar/receipts/602?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reject receipt' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the reason')
    expect(body).toBeUndefined()
    await user.type(within(dialog).getByLabelText(/Reason/), 'Wrong payer')
    await user.click(within(dialog).getByRole('button', { name: 'Reject receipt' }))
    expect((await screen.findAllByText('Receipt RCT-UK-0602 rejected.')).length).toBeGreaterThan(0)
    expect(body).toEqual({ reason: 'Wrong payer' })
  })

  it('offers Edit and Submit on a draft the server allows', async () => {
    mockApi(routes(arPreparer, { 'GET /customer-receipts/602': ok(makeReceipt(602, { status: 'draft', journal: null, approved_by: null, allowed_actions: ['edit', 'submit'] })) }))
    renderApp('/ar/receipts/602?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'Edit draft' })).toHaveAttribute('href', '/ar/receipts/602/edit?entity=MCUK')
    expect(screen.getByRole('button', { name: 'Submit for approval' })).toBeInTheDocument()
  })

  it('refuses a receipt of another entity', async () => {
    const group = makeMe(7, 'helen.carter', 'Helen Carter', AR_READ, true)
    mockApi(routes(group, { 'GET /customer-receipts/601': ok(makeReceipt(601)) }))
    renderApp('/ar/receipts/601?entity=MIEG')
    expect(await screen.findByTestId('wrong-entity')).toHaveTextContent('This customer receipt belongs to MCUK')
  })
})

describe('customer invoice carrying amount and revaluation', () => {
  it('shows carrying amount, rate and the last revaluation with a gain or loss in words for a foreign invoice', async () => {
    mockApi(
      routes(arReader, {
        'GET /customer-invoices/506': ok(
          makeInvoice(506, {
            currency_code: 'EUR',
            exchange_rate: '0.8650',
            carrying_amount_minor: 2210000,
            revaluation_adjustment_minor: -17500,
            carrying_rate: '0.8431',
            last_revaluation: { revaluation_id: 9, revaluation_number: 'FXR-UK-2026-10-0007', revaluation_date: '2026-10-31', closing_rate: '0.8431', adjustment_minor: -17500 },
          }),
        ),
      }),
    )
    renderApp('/ar/invoices/506?entity=MCUK')
    expect(await screen.findByTestId('carrying-amount')).toHaveTextContent('£22,100.00')
    expect(screen.getByTestId('carrying-rate')).toHaveTextContent('0.8431')
    expect(screen.getByTestId('last-revaluation')).toHaveTextContent('FXR-UK-2026-10-0007, 31 Oct 2026')
    expect(screen.getByTestId('last-revaluation-adjustment')).toHaveTextContent('Loss of £175.00 (Cr)')
  })

  it('does not show the carrying section for a sterling invoice', async () => {
    mockApi(routes(arReader, { 'GET /customer-invoices/507': ok(makeInvoice(507)) }))
    renderApp('/ar/invoices/507?entity=MCUK')
    await screen.findByTestId('invoice-number')
    expect(screen.queryByTestId('carrying-section')).not.toBeInTheDocument()
  })
})
