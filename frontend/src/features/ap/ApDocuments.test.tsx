import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import {
  accountsAp,
  apOfficer,
  settlementRoute,
  settlementRouteKey,
  proposedPayment,
  financeManager,
  makeBatch,
  makeBatchPayment,
  makeCreditNote,
  makeInvoice,
  makeInvoiceLine,
  makePo,
  makePoSummary,
  page,
  projectsAp,
  proposal,
  cleanSupplier,
  makeInvoiceSummary,
  treasury,
} from '../../test/apFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { SupplierInvoice } from '../../types/ap'

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), 'GET /accounts': ok(accountsAp), 'GET /projects?company_id=1': ok(projectsAp), ...extra }
}

const pending = (extra: Partial<SupplierInvoice> = {}) =>
  makeInvoice(302, { status: 'pending_approval', approved_by: null, approved_at: null, journal: null, allowed_actions: ['approve', 'reject'], ...extra })

describe('supplier invoice detail', () => {
  it('shows the synthetic rate, functional equivalent, journal link, three-way match with variances, and settlement', async () => {
    mockApi(
      routes(apOfficer, {
        'GET /supplier-invoices/301': ok(
          makeInvoice(301, {
            payments: [
              {
                payment_id: 1,
                payment_number: 'PAY-UK-3001',
                payment_batch_id: 9,
                batch_number: 'PB-UK-2026-0009',
                batch_status: 'released',
                payment_date: '2026-11-04',
                amount_cleared_minor: 4000000,
                realised_fx_minor: -20000,
                journal: { id: 95, journal_number: 'AP-UK-2026-11-0001' },
              },
            ],
            balance: { currency_code: 'EUR', total_minor: 4000000, credited_minor: 0, paid_minor: 4000000, open_minor: 0, open_carrying_minor: 0, payment_status: 'paid', carrying_amount_minor: 0, revaluation_adjustment_minor: 0, carrying_rate: '0.8650', last_revaluation: null },
            payment_status: 'paid',
            open_minor: 0,
          }),
        ),
      }),
    )
    renderApp('/ap/invoices/301?entity=MCUK')

    expect(await screen.findByTestId('invoice-number')).toHaveTextContent('RB-7001')
    expect(screen.getByText('Synthetic rate').nextElementSibling).toHaveTextContent('0.8650 GBP per 1 EUR (rate for the invoice date)')
    expect(screen.getByText('Functional equivalent (GBP)')).toBeInTheDocument()
    expect(screen.getAllByText('£34,600.00').length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: 'AP-UK-2026-10-0001' })).toHaveAttribute('href', '/gl/journals/90?entity=MCUK')

    const match = screen.getByRole('table', { name: /Three-way match of RB-7001 against PO-UK-2026-0050/ })
    const row = within(match).getAllByRole('row')[1] as HTMLElement
    expect(row).toHaveTextContent('64.00') // ordered
    expect(row).toHaveTextContent('Matched')
    expect(screen.getByTestId('match-status')).toHaveTextContent('Matched')

    expect(screen.getByTestId('open-amount')).toHaveTextContent('EUR 0.00')
    const payments = screen.getByRole('table', { name: /Payments of RB-7001/ })
    expect(payments).toHaveTextContent('PAY-UK-3001')
    expect(payments).toHaveTextContent('Loss of £200.00')
    expect(within(payments).getByRole('link', { name: 'PB-UK-2026-0009' })).toHaveAttribute('href', '/ap/payment-batches/9?entity=MCUK')
    expect(within(payments).getByRole('link', { name: 'AP-UK-2026-11-0001' })).toHaveAttribute('href', '/gl/journals/95?entity=MCUK')
  })

  it('shows quantity and price variances in words and blocks nothing it should not claim', async () => {
    const line = makeInvoice(303).match.lines[0]!
    mockApi(
      routes(apOfficer, {
        'GET /supplier-invoices/303': ok(
          makeInvoice(303, {
            status: 'draft',
            match_status: 'variance',
            approved_by: null,
            journal: null,
            allowed_actions: ['edit', 'submit', 'cancel'],
            match: { status: 'variance', lines: [{ ...line, variance: true, invoiced_centi: 6900, quantity_variance_centi: 500, invoice_unit_price_minor: 63000, price_variance_minor: 500 }] },
          }),
        ),
      }),
    )
    renderApp('/ap/invoices/303?entity=MCUK')
    const match = await screen.findByRole('table', { name: /Three-way match/ })
    const row = within(match).getAllByRole('row')[1] as HTMLElement
    expect(row).toHaveTextContent('Over by 5.00')
    expect(row).toHaveTextContent('Variance')
    expect(screen.getByTestId('match-status')).toHaveTextContent('Variance')
    expect(screen.getByText(/cannot be submitted until the variances below are resolved/)).toBeInTheDocument()
  })

  it('offers exactly the actions in allowed_actions, and nothing else', async () => {
    mockApi(routes(apOfficer, { 'GET /supplier-invoices/302': ok(makeInvoice(302, { status: 'draft', approved_by: null, journal: null, allowed_actions: ['edit', 'submit', 'cancel'] })) }))
    renderApp('/ap/invoices/302?entity=MCUK')
    const bar = await screen.findByRole('region', { name: 'Actions' })
    expect(within(bar).getByRole('link', { name: 'Edit draft' })).toHaveAttribute('href', '/ap/invoices/302/edit?entity=MCUK')
    expect(within(bar).getByRole('button', { name: 'Submit for approval' })).toBeInTheDocument()
    expect(within(bar).getByRole('button', { name: 'Cancel invoice' })).toBeInTheDocument()
    expect(within(bar).queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
    expect(within(bar).queryByRole('button', { name: 'Reject' })).not.toBeInTheDocument()
    expect(within(bar).queryByRole('link', { name: 'Create credit note' })).not.toBeInTheDocument()
  })

  it('says there is nothing to do when the server lists no action', async () => {
    mockApi(routes(apOfficer, { 'GET /supplier-invoices/302': ok(pending({ allowed_actions: [] })) }))
    renderApp('/ap/invoices/302?entity=MCUK')
    expect(await screen.findByText('No actions are available to you on this document right now.')).toBeInTheDocument()
  })

  it('links Create credit note when the server allows it', async () => {
    mockApi(routes(apOfficer, { 'GET /supplier-invoices/301': ok(makeInvoice(301, { allowed_actions: ['create_credit_note'] })) }))
    renderApp('/ap/invoices/301?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'Create credit note' })).toHaveAttribute('href', '/ap/credit-notes/new?entity=MCUK&invoice=301')
  })

  it('approves through a confirmation that says it posts a journal, then shows the journal number', async () => {
    let state = pending()
    mockApi(
      routes(financeManager, {
        'GET /supplier-invoices/302': () => ok(state),
        'POST /supplier-invoices/302/approve': () => {
          state = makeInvoice(302, { allowed_actions: [], journal: { id: 91, journal_number: 'AP-UK-2026-10-0002' } })
          return ok(state)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/invoices/302?entity=MCUK')

    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog', { name: 'Approve invoice RB-7002?' })
    expect(dialog).toHaveTextContent('posts the invoice journal')
    expect(dialog).toHaveTextContent('EUR 40,000.00')
    await user.click(within(dialog).getByRole('button', { name: 'Approve and post' }))

    await waitFor(() => expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument())
    await waitFor(() => expect(screen.getByTestId('live-region')).toHaveTextContent('approved and posted as AP-UK-2026-10-0002'))
    // After the reload the status line is back, focused, with the outcome.
    await waitFor(() => expect(document.activeElement).toHaveTextContent(/approved and posted as AP-UK-2026-10-0002/))
  })

  it('asks for a reason before rejecting, and sends it', async () => {
    let body: unknown
    mockApi(
      routes(financeManager, {
        'GET /supplier-invoices/302': ok(pending()),
        'POST /supplier-invoices/302/reject': ({ body: sent }) => {
          body = sent
          return ok(makeInvoice(302, { status: 'rejected', allowed_actions: [], rejection_reason: 'Wrong PO' }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/invoices/302?entity=MCUK')

    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog')
    const reason = within(dialog).getByLabelText(/Reason/)
    expect(reason).toHaveFocus()
    await user.click(within(dialog).getByRole('button', { name: 'Reject invoice' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the reason')
    expect(reason).toHaveAttribute('aria-invalid', 'true')
    expect(body).toBeUndefined()

    await user.type(reason, 'Wrong PO')
    await user.click(within(dialog).getByRole('button', { name: 'Reject invoice' }))
    expect((await screen.findAllByText('Invoice RB-7002 rejected.')).length).toBeGreaterThan(0)
    expect(body).toEqual({ reason: 'Wrong PO' })
  })

  it('closes the dialog on Escape and returns focus to the button that opened it', async () => {
    mockApi(routes(financeManager, { 'GET /supplier-invoices/302': ok(pending()) }))
    const user = userEvent.setup()
    renderApp('/ap/invoices/302?entity=MCUK')
    const approve = await screen.findByRole('button', { name: 'Approve' })
    await user.click(approve)
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(approve).toHaveFocus()
  })

  it('shows the server refusal inside the dialog (three-way match variance on submit)', async () => {
    mockApi(
      routes(apOfficer, {
        'GET /supplier-invoices/302': ok(makeInvoice(302, { status: 'draft', approved_by: null, journal: null, allowed_actions: ['submit'] })),
        'POST /supplier-invoices/302/submit': fail(422, 'match_variance', 'Line 1 does not match the purchase order: quantity over by 5.00.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/invoices/302?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Submit for approval' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Submit for approval' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('quantity over by 5.00')
  })

  it('warns about a possible duplicate before submit, and tells the preparer they cannot approve their own', async () => {
    mockApi(
      routes(apOfficer, {
        'GET /supplier-invoices/302': ok(pending({ allowed_actions: [], possible_duplicate_of: { id: 301, number: 'RB-7001', status: 'approved' } })),
      }),
    )
    renderApp('/ap/invoices/302?entity=MCUK')
    const warning = await screen.findByTestId('duplicate-warning')
    expect(warning).toHaveTextContent('Possible duplicate')
    expect(warning).toHaveTextContent('RB-7001')
    expect(within(warning).getByRole('link', { name: 'Open it' })).toHaveAttribute('href', '/ap/invoices/301?entity=MCUK')
    expect(screen.getByText('You prepared this invoice; another approver must approve it.')).toBeInTheDocument()
  })

  it('links a self-billed invoice back to its timesheet and says only approved hours are billed', async () => {
    mockApi(
      routes(apOfficer, {
        'GET /supplier-invoices/310': ok(
          makeInvoice(310, {
            invoice_type: 'self_billed',
            timesheet: { id: 71, number: 'TS-UK-2026-0100' },
            purchase_order: null,
            counterparty: { id: 21, code: 'CON-UK-OKAFOR', name: 'Okafor Groundworks Ltd', type: 'contractor' },
            currency_code: 'GBP',
            exchange_rate: '1.0000',
            lines: [makeInvoiceLine({ purchase_order_line_id: null, quantity: '70.00', quantity_centi: 7000, unit_price_minor: 6000, amount_minor: 420000, functional_amount_minor: 420000 })],
            match: { status: 'not_required', lines: [] },
            match_status: 'not_required',
          }),
        ),
      }),
    )
    renderApp('/ap/invoices/310?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'TS-UK-2026-0100' })).toHaveAttribute('href', '/ap/timesheets/71?entity=MCUK')
    expect(screen.getByText(/Only approved hours are billed/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /CON-UK-OKAFOR/ })).toHaveAttribute('href', '/ap/contractors/21?entity=MCUK')
    expect(screen.queryByRole('table', { name: /Three-way match/ })).not.toBeInTheDocument()
  })

  it('shows a rejected invoice with its reason and no actions', async () => {
    mockApi(routes(apOfficer, { 'GET /supplier-invoices/304': ok(makeInvoice(304, { status: 'rejected', rejection_reason: 'Wrong PO', rejected_by: { id: 42, full_name: 'James Holloway', job_title: 'FM' }, allowed_actions: [] })) }))
    renderApp('/ap/invoices/304?entity=MCUK')
    expect(await screen.findByText('Rejected by James Holloway')).toBeInTheDocument()
    expect(screen.getByText('Wrong PO')).toBeInTheDocument()
  })

  it('refuses an invoice that belongs to another entity', async () => {
    mockApi(routes(apOfficer, { 'GET /supplier-invoices/301': ok(makeInvoice(301, { company_id: 2 })) }))
    renderApp('/ap/invoices/301?entity=MCUK')
    expect(await screen.findByTestId('wrong-entity')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Actions' })).not.toBeInTheDocument()
  })
})

describe('credit note detail', () => {
  it('approves only when allowed, with a confirmation, and shows the reduced settlement elsewhere', async () => {
    let called = false
    mockApi(
      routes(financeManager, {
        'GET /supplier-credit-notes/1': ok(makeCreditNote(1, { allowed_actions: ['approve', 'reject'] })),
        'POST /supplier-credit-notes/1/approve': () => {
          called = true
          return ok(makeCreditNote(1, { status: 'approved', journal: { id: 92, journal_number: 'AP-UK-2026-10-0003' } }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/credit-notes/1?entity=MCUK')

    expect(await screen.findByTestId('credit-note-number')).toHaveTextContent('CN-9001')
    expect(screen.getByText('Synthetic rate')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Submit for approval' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('reduces what RB-7001 leaves open by EUR 5,000.00')
    await user.click(within(dialog).getByRole('button', { name: 'Approve and post' }))
    expect((await screen.findAllByText(/approved and posted as AP-UK-2026-10-0003/)).length).toBeGreaterThan(0)
    expect(called).toBe(true)
  })
})

describe('payment batch detail', () => {
  it('shows per payment the document amounts, rate, functional paid, carrying and realised FX in words, and who did what', async () => {
    mockApi(
      routes(apOfficer, {
        'GET /payment-batches/1': ok(
          makeBatch(1, {
            status: 'released',
            released_by: { id: 43, full_name: 'Harriet Lowe', job_title: 'Treasury' },
            released_at: '2026-11-04T09:00:00Z',
            payments: [{ ...makeBatch(1).payments[0]!, journal: { id: 95, journal_number: 'AP-UK-2026-11-0001' } }],
          }),
        ),
      }),
    )
    renderApp('/ap/payment-batches/1?entity=MCUK')

    expect(await screen.findByTestId('batch-number')).toHaveTextContent('PB-UK-2026-0001')
    expect(screen.getByTestId('batch-total')).toHaveTextContent('£34,800.00')
    expect(screen.getByTestId('batch-fx')).toHaveTextContent('Loss of £200.00')
    expect(screen.getByText(/Sophie Hartley, /)).toBeInTheDocument()
    expect(screen.getByText(/Richard Ashworth, /)).toBeInTheDocument()
    expect(screen.getByText(/Harriet Lowe, /)).toBeInTheDocument()

    const payment = screen.getByTestId('payment-PAY-UK-3001')
    expect(payment).toHaveTextContent('EUR 40,000.00')
    expect(payment).toHaveTextContent('0.8700')
    expect(payment).toHaveTextContent('£34,800.00') // functional paid
    expect(payment).toHaveTextContent('£34,600.00') // carrying
    expect(screen.getByTestId('fx-PAY-UK-3001')).toHaveTextContent('Loss of £200.00')
    expect(within(payment).getByRole('link', { name: 'AP-UK-2026-11-0001' })).toHaveAttribute('href', '/gl/journals/95?entity=MCUK')
    expect(within(payment).getByRole('link', { name: 'RB-7001' })).toHaveAttribute('href', '/ap/invoices/301?entity=MCUK')
  })

  it('says gain in words for a gain', async () => {
    mockApi(routes(apOfficer, { 'GET /payment-batches/2': ok(makeBatch(2, { total_realised_fx_minor: 20000, payments: [{ ...makeBatch(1).payments[0]!, realised_fx_minor: 20000, realised_fx_direction: 'gain' }] })) }))
    renderApp('/ap/payment-batches/2?entity=MCUK')
    expect(await screen.findByTestId('batch-fx')).toHaveTextContent('Gain of £200.00')
  })

  it('release confirmation names the bank account and the total, and posts only on confirm', async () => {
    let released = false
    mockApi(
      routes(treasury, {
        'GET /payment-batches/1': ok(makeBatch(1, { allowed_actions: ['release'] })),
        'POST /payment-batches/1/release': () => {
          released = true
          return ok(makeBatch(1, { status: 'released', allowed_actions: [] }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/payment-batches/1?entity=MCUK')

    await user.click(await screen.findByRole('button', { name: 'Release payments' }))
    const dialog = screen.getByRole('dialog', { name: 'Release batch PB-UK-2026-0001?' })
    expect(dialog).toHaveTextContent('£34,800.00')
    expect(dialog).toHaveTextContent('bank account BA-UK-GBP-31')
    expect(dialog).toHaveTextContent('cannot be undone')
    expect(released).toBe(false)
    await user.click(within(dialog).getByRole('button', { name: 'Release £34,800.00 from BA-UK-GBP-31' }))
    expect((await screen.findAllByText(/released: £34,800\.00 paid from bank account BA-UK-GBP-31/)).length).toBeGreaterThan(0)
    expect(released).toBe(true)
  })

  it('offers only the allowed actions and reminds the creator of the three-person rule', async () => {
    mockApi(routes(apOfficer, { 'GET /payment-batches/3': ok(makeBatch(3, { status: 'pending_approval', approved_by: null, allowed_actions: [] })) }))
    renderApp('/ap/payment-batches/3?entity=MCUK')
    expect(await screen.findByText(/You created this batch: someone else approves it and a third person releases it/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Release payments' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  })

  it('shows the server refusal when the same person tries to release (segregation of duties)', async () => {
    mockApi(
      routes(treasury, {
        'GET /payment-batches/1': ok(makeBatch(1, { allowed_actions: ['release'] })),
        'POST /payment-batches/1/release': fail(403, 'segregation_of_duties', 'The releaser must differ from the creator and the approver.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/payment-batches/1?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Release payments' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: /Release £34,800.00/ }))
    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('releaser must differ')
  })
})

describe('creating a payment batch: proposal, selection, optional payment numbers', () => {
  const proposalUrl = 'GET /payment-batches/proposal?company_id=1&payment_date=2026-11-04&due_by=2026-11-30'

  async function openProposal(extra: Record<string, Handler> = {}) {
    mockApi(routes(apOfficer, { [proposalUrl]: ok(proposal()), ...settlementRoute('ap_payment', ['EUR']), ...extra }))
    const user = userEvent.setup()
    renderApp('/ap/payment-batches/new?entity=MCUK')
    fireEvent.change(await screen.findByLabelText(/Payment date/), { target: { value: '2026-11-04' } })
    fireEvent.change(screen.getByLabelText(/Due by/), { target: { value: '2026-11-30' } })
    await user.click(screen.getByRole('button', { name: 'Show proposal' }))
    return user
  }

  it('asks for both dates before it asks the server', async () => {
    const server = mockApi(routes(apOfficer))
    const user = userEvent.setup()
    renderApp('/ap/payment-batches/new?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Show proposal' }))
    expect(screen.getByText('Enter the payment date.')).toBeInTheDocument()
    expect(screen.getByText('Enter the date invoices must be due by.')).toBeInTheDocument()
    expect(server.calls.some((call) => call.includes('/proposal'))).toBe(false)
  })

  it('shows the proposal with the FX preview in words, selects everything, and creates with the chosen documents', async () => {
    let body: unknown
    const user = await openProposal({
      'POST /payment-batches': ({ body: sent }) => {
        body = sent
        return ok(makeBatch(7, { status: 'draft' }))
      },
      'GET /payment-batches/7': ok(makeBatch(7, { status: 'draft', allowed_actions: ['submit'] })),
    })

    const preview = await screen.findByTestId('preview-SUP-DE-RHEIN')
    expect(preview).toHaveTextContent('EUR 40,000.00')
    expect(preview).toHaveTextContent('0.8700')
    expect(preview).toHaveTextContent('£34,800.00')
    expect(preview).toHaveTextContent('Loss of £200.00')
    expect(screen.getByTestId('selection-total')).toHaveTextContent('1 payment, £34,800.00 from bank account BA-UK-GBP-31')
    expect(screen.getByRole('checkbox', { name: 'Pay invoice RB-7001' })).toBeChecked()

    await user.type(screen.getByLabelText(/Payment number/), 'PAY-UK-3001')
    await user.click(screen.getByRole('button', { name: 'Create batch' }))

    expect(await screen.findByTestId('batch-number')).toHaveTextContent('PB-UK-2026-0007')
    expect(body).toEqual({
      company_id: 1,
      payment_date: '2026-11-04',
      bank_account_id: 11,
      payments: [{ counterparty_code: 'SUP-DE-RHEIN', payment_number: 'PAY-UK-3001', invoice_ids: [301], credit_note_ids: [] }],
    })
    expect((await screen.findAllByText(/Batch PB-UK-2026-0007 created as a draft with 1 payment/)).length).toBeGreaterThan(0)
  })

  it('will not create a batch with nothing selected, and says why', async () => {
    const user = await openProposal()
    await user.click(await screen.findByRole('checkbox', { name: 'Pay invoice RB-7001' }))
    expect(screen.getByText('Nothing selected for this payment.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Create batch' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Select at least one document to pay.')
  })

  it('says so when nothing is due', async () => {
    mockApi(routes(apOfficer, { [proposalUrl]: ok(proposal({ payments: [], total_functional_minor: 0, total_realised_fx_minor: 0 })) }))
    const user = userEvent.setup()
    renderApp('/ap/payment-batches/new?entity=MCUK')
    fireEvent.change(await screen.findByLabelText(/Payment date/), { target: { value: '2026-11-04' } })
    fireEvent.change(screen.getByLabelText(/Due by/), { target: { value: '2026-11-30' } })
    await user.click(screen.getByRole('button', { name: 'Show proposal' }))
    expect(await screen.findByText('Nothing to pay')).toBeInTheDocument()
  })

  it('keeps the selection and shows the server message when creation is refused', async () => {
    const user = await openProposal({ 'POST /payment-batches': fail(422, 'credit_note_required', 'RB-7001 has approved credit notes (CN-9001) that must be paid in the same payment.') })
    await user.click(await screen.findByRole('button', { name: 'Create batch' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('must be paid in the same payment')
    expect(screen.getByRole('checkbox', { name: 'Pay invoice RB-7001' })).toBeChecked()
  })
})

describe('invoice entry form', () => {
  const formRoutes = (extra: Record<string, Handler> = {}) =>
    routes(apOfficer, {
      'GET /suppliers?company_id=1&status=active&limit=200&offset=0': ok(page([cleanSupplier()])),
      'GET /purchase-orders?company_id=1&status=approved&limit=200&offset=0': ok(page([])),
      ...extra,
    })
  const rateUrl = (date: string) => `GET /exchange-rates?from=EUR&to=GBP&date_from=${date}&date_to=${date}&limit=1`
  const rate = (date: string) => ok(page([{ id: 1, from_currency: 'EUR', to_currency: 'GBP', rate_date: date, rate: '0.8650', rate_type: 'daily', source: 'synthetic_bar', is_synthetic: true }]))

  it('shows supplier currency and terms, the computed due date (overridable) and the synthetic rate read-only', async () => {
    mockApi(formRoutes({ [rateUrl('2026-10-05')]: rate('2026-10-05') }))
    const user = userEvent.setup()
    renderApp('/ap/invoices/new?entity=MCUK')

    await user.selectOptions(await screen.findByLabelText(/^Supplier \(required\)/), 'SUP-DE-RHEIN')
    expect(screen.getByRole('option', { name: /SUP-DE-RHEIN - Rhein Steel GmbH \(EUR, 30 days\)/ })).toBeInTheDocument()
    expect(screen.getByText('Invoices in EUR, 30 day payment terms.')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/Invoice date/), { target: { value: '2026-10-05' } })

    expect(screen.getByLabelText(/Due date/)).toHaveValue('2026-11-04')
    expect(await screen.findByTestId('synthetic-rate')).toHaveTextContent('0.8650 GBP per 1 EUR')
    expect(screen.getByText(/Synthetic rate/)).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: /Synthetic rate/ })).not.toBeInTheDocument()

    await user.type(screen.getAllByLabelText(/^Amount/)[0] as HTMLElement, '40,000.00')
    expect(await screen.findByTestId('functional-equivalent')).toHaveTextContent('£34,600.00')

    fireEvent.change(screen.getByLabelText(/Due date/), { target: { value: '2026-11-20' } })
    expect(screen.getByLabelText(/Due date/)).toHaveValue('2026-11-20')
    await user.click(screen.getByRole('button', { name: 'Use the computed due date' }))
    expect(screen.getByLabelText(/Due date/)).toHaveValue('2026-11-04')
  })

  it('shows the rate_not_found message instead of a rate when none exists for the date', async () => {
    mockApi(formRoutes({ [rateUrl('2026-10-06')]: ok(page([])) }))
    const user = userEvent.setup()
    renderApp('/ap/invoices/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Supplier \(required\)/), 'SUP-DE-RHEIN')
    fireEvent.change(screen.getByLabelText(/Invoice date/), { target: { value: '2026-10-06' } })
    expect(await screen.findByTestId('rate-not-found')).toHaveTextContent('No exchange rate for EUR to GBP on 2026-10-06.')
  })

  it('lists every problem in a summary and next to each field, with focus on the summary', async () => {
    mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/ap/invoices/new?entity=MCUK')
    await screen.findByRole('form', { name: 'New supplier invoice' })
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))

    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveFocus()
    expect(summary).toHaveTextContent('Supplier: Choose the supplier.')
    expect(summary).toHaveTextContent("Invoice number: Enter the supplier's invoice number.")
    expect(summary).toHaveTextContent('Invoice date: Enter the invoice date.')
    expect(summary).toHaveTextContent('Line 1 account: Choose an account.')
    expect(screen.getByLabelText(/Supplier's invoice number/)).toHaveAttribute('aria-invalid', 'true')

    // A second failed attempt takes focus again (not just the first).
    ;(screen.getByRole('button', { name: 'Save as draft' }) as HTMLElement).focus()
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    expect(summary).toHaveFocus()
  })

  it('saves the amounts as integer minor units and opens the draft', async () => {
    let body: unknown
    mockApi(
      formRoutes({
        [rateUrl('2026-10-05')]: rate('2026-10-05'),
        'POST /supplier-invoices': ({ body: sent }) => {
          body = sent
          return ok(makeInvoice(305, { status: 'draft', allowed_actions: ['edit', 'submit'], journal: null, approved_by: null }))
        },
        'GET /supplier-invoices/305': ok(makeInvoice(305, { status: 'draft', allowed_actions: ['edit', 'submit'], journal: null, approved_by: null })),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/invoices/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Supplier \(required\)/), 'SUP-DE-RHEIN')
    await user.type(screen.getByLabelText(/Supplier's invoice number/), 'RB-7001')
    fireEvent.change(screen.getByLabelText(/Invoice date/), { target: { value: '2026-10-05' } })
    await user.selectOptions(screen.getByLabelText(/^Account \(required\)/), '5100')
    await user.type(screen.getByLabelText(/^Description \(required\)/, { selector: 'input' }), 'Structural steel')
    await user.type(screen.getByLabelText(/^Amount/), '40000.00')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))

    expect(await screen.findByTestId('invoice-number')).toBeInTheDocument()
    expect(body).toEqual({
      company_id: 1,
      counterparty_code: 'SUP-DE-RHEIN',
      supplier_invoice_number: 'RB-7001',
      invoice_date: '2026-10-05',
      lines: [{ account_code: '5100', description: 'Structural steel', amount_minor: 4000000 }],
    })
  })

  it('keeps everything typed and points at the field when the server says the invoice is a duplicate', async () => {
    mockApi(
      formRoutes({
        [rateUrl('2026-10-05')]: rate('2026-10-05'),
        'POST /supplier-invoices': fail(409, 'duplicate_invoice', 'Invoice RB-7001 from SUP-DE-RHEIN already exists (approved).'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/invoices/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Supplier \(required\)/), 'SUP-DE-RHEIN')
    await user.type(screen.getByLabelText(/Supplier's invoice number/), 'RB-7001')
    fireEvent.change(screen.getByLabelText(/Invoice date/), { target: { value: '2026-10-05' } })
    await user.selectOptions(screen.getByLabelText(/^Account \(required\)/), '5100')
    await user.type(screen.getByLabelText(/^Description \(required\)/, { selector: 'input' }), 'Structural steel')
    await user.type(screen.getByLabelText(/^Amount/), '40000')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))

    const number = screen.getByLabelText(/Supplier's invoice number/)
    await waitFor(() => expect(number).toHaveAttribute('aria-invalid', 'true'))
    expect(number).toHaveValue('RB-7001')
    expect(screen.getByLabelText(/^Amount/)).toHaveValue('40000')
    expect(screen.getByTestId('error-summary')).toHaveTextContent('already exists')
  })

  it('offers the PO lines for matching and previews the match while typing', async () => {
    const po = makePo(501)
    mockApi(
      formRoutes({
        'GET /purchase-orders?company_id=1&status=approved&limit=200&offset=0': ok(page([makePoSummary(501)])),
        'GET /purchase-orders/501': ok(po),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/invoices/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Supplier \(required\)/), 'SUP-DE-RHEIN')
    await user.selectOptions(screen.getByLabelText(/Purchase order/), '501')

    const group = await screen.findByRole('group', { name: /PO line 1: Structural steel/ })
    expect(group).toHaveTextContent('Ordered')
    expect(group).toHaveTextContent('64.00 tonne')
    expect(group).toHaveTextContent('Received')
    expect(group).toHaveTextContent('40.00 tonne')
    expect(group).toHaveTextContent('Already invoiced')
    await user.click(within(group).getByRole('checkbox', { name: 'Invoice this line' }))
    expect(within(group).getByLabelText(/Quantity invoiced/)).toHaveValue('30.00')
    expect(screen.getByTestId('match-preview-1')).toHaveTextContent('Match: Matched')

    await user.clear(within(group).getByLabelText(/Quantity invoiced/))
    await user.type(within(group).getByLabelText(/Quantity invoiced/), '35')
    expect(screen.getByTestId('match-preview-1')).toHaveTextContent('Variance (quantity over by 5.00, price none)')
  })
})

describe('credit note entry form', () => {
  it('limits the amount to the invoice open amount and names the limit', async () => {
    mockApi(
      routes(apOfficer, {
        'GET /supplier-invoices?company_id=1&status=approved&limit=200&offset=0': ok(page([makeInvoiceSummary(301)])),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/credit-notes/new?entity=MCUK&invoice=301')

    expect(await screen.findByText(/from Rhein Steel GmbH, open/)).toBeInTheDocument()
    await user.type(screen.getByLabelText(/Credit note number/), 'CN-9001')
    fireEvent.change(screen.getByLabelText(/Credit note date/), { target: { value: '2026-10-12' } })
    await user.type(screen.getByLabelText(/^Amount/), '40000.01')
    await user.type(screen.getByLabelText(/^Reason/), 'Damaged section returned')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent("A credit note cannot be more than the invoice's open amount (EUR 40,000.00).")
  })
})

describe('editing drafts', () => {
  const supplierList = { 'GET /suppliers?company_id=1&status=active&limit=200&offset=0': ok(page([cleanSupplier()])), 'GET /purchase-orders?company_id=1&status=approved&limit=200&offset=0': ok(page([])) }
  const draft = (extra: Partial<SupplierInvoice> = {}) =>
    makeInvoice(305, { status: 'draft', purchase_order: null, match: { status: 'not_required', lines: [] }, match_status: 'not_required', allowed_actions: ['edit', 'submit'], journal: null, approved_by: null, lines: [makeInvoiceLine({ purchase_order_line_id: null, quantity: null, quantity_centi: null, unit_price_minor: null })], ...extra })

  it('opens a draft invoice with its values, and saves changes with PUT', async () => {
    let body: unknown
    mockApi(
      routes(apOfficer, {
        ...supplierList,
        'GET /supplier-invoices/305': ok(draft()),
        'PUT /supplier-invoices/305': ({ body: sent }) => {
          body = sent
          return ok(draft())
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/invoices/305/edit?entity=MCUK')
    const number = await screen.findByLabelText(/Supplier's invoice number/)
    expect(number).toHaveValue('RB-7005')
    expect(screen.getByLabelText(/^Amount/)).toHaveValue('40000.00')
    expect(screen.getByLabelText(/Due date/)).toHaveValue('2026-11-04')
    await user.clear(screen.getByLabelText(/^Amount/))
    await user.type(screen.getByLabelText(/^Amount/), '39000.50')
    await user.click(screen.getByRole('button', { name: 'Save draft' }))
    await waitFor(() => expect(body).toMatchObject({ supplier_invoice_number: 'RB-7005', due_date: '2026-11-04', lines: [{ account_code: '5100', amount_minor: 3900050 }] }))
  })

  it('refuses to edit an invoice the server does not allow editing', async () => {
    mockApi(routes(apOfficer, { ...supplierList, 'GET /supplier-invoices/301': ok(makeInvoice(301, { allowed_actions: [] })), 'GET /purchase-orders/501': ok(makePo(501)) }))
    renderApp('/ap/invoices/301/edit?entity=MCUK')
    expect(await screen.findByText('RB-7001 cannot be edited')).toBeInTheDocument()
    expect(screen.queryByRole('form')).not.toBeInTheDocument()
  })

  it('preselects the supplier when the form is opened from a supplier page', async () => {
    mockApi(routes(apOfficer, supplierList))
    renderApp('/ap/invoices/new?entity=MCUK&supplier=SUP-DE-RHEIN')
    expect(await screen.findByLabelText(/^Supplier \(required\)/)).toHaveValue('SUP-DE-RHEIN')
  })
})

describe('links to pages the caller cannot read', () => {
  const contractorBatch = () =>
    makeBatch(4, { payments: [makeBatchPayment({ counterparty: { id: 21, code: 'CON-UK-OKAFOR', name: 'Okafor Groundworks Ltd', type: 'contractor' }, payment_number: 'PAY-UK-3004' })] })

  it('shows a contractor as plain text to a caller without contractors.read (Treasury Analyst)', async () => {
    mockApi(routes(treasury, { 'GET /payment-batches/4': ok(contractorBatch()) }))
    renderApp('/ap/payment-batches/4?entity=MCUK')
    const payment = await screen.findByTestId('payment-PAY-UK-3004')
    expect(payment).toHaveTextContent('CON-UK-OKAFOR Okafor Groundworks Ltd')
    expect(within(payment).queryByRole('link', { name: /CON-UK-OKAFOR/ })).not.toBeInTheDocument()
  })

  it('links the contractor for a caller who can read contractors', async () => {
    mockApi(routes(financeManager, { 'GET /payment-batches/4': ok(contractorBatch()) }))
    renderApp('/ap/payment-batches/4?entity=MCUK')
    const payment = await screen.findByTestId('payment-PAY-UK-3004')
    expect(within(payment).getByRole('link', { name: /CON-UK-OKAFOR/ })).toHaveAttribute('href', '/ap/contractors/21?entity=MCUK')
  })

  it('also keeps the contractor and timesheet on a self-billed invoice as text without contractors.read', async () => {
    mockApi(
      routes(treasury, {
        'GET /supplier-invoices/310': ok(
          makeInvoice(310, { invoice_type: 'self_billed', timesheet: { id: 71, number: 'TS-UK-2026-0100' }, purchase_order: null, counterparty: { id: 21, code: 'CON-UK-OKAFOR', name: 'Okafor Groundworks Ltd', type: 'contractor' }, match: { status: 'not_required', lines: [] }, match_status: 'not_required' }),
        ),
      }),
    )
    renderApp('/ap/invoices/310?entity=MCUK')
    await screen.findByTestId('invoice-number')
    expect(screen.getByText('TS-UK-2026-0100')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'TS-UK-2026-0100' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /CON-UK-OKAFOR/ })).not.toBeInTheDocument()
  })
})

describe('payment batch bank account choice', () => {
  const proposalUrl = 'GET /payment-batches/proposal?company_id=1&payment_date=2026-11-04&due_by=2026-11-30'
  const usdPayment = proposedPayment({
    counterparty_code: 'SUP-US-LAKE',
    counterparty_name: 'Lakeside Supply Inc',
    currency_code: 'USD',
    payment_rate: '1.2345',
    invoices: [
      {
        id: 321,
        kind: 'invoice',
        number: 'LK-2100',
        document_date: '2026-10-05',
        due_date: '2026-11-04',
        exchange_rate: '1.2000',
        carrying_rate: '1.2000',
        amount_minor: 100000,
        carrying_minor: 120000,
      },
    ],
  })

  async function open(proposalBody = proposal(), extra: Record<string, Handler> = {}, currencies = ['EUR']) {
    const server = mockApi(routes(apOfficer, { [proposalUrl]: ok(proposalBody), ...settlementRoute('ap_payment', currencies), ...extra }))
    const user = userEvent.setup()
    renderApp('/ap/payment-batches/new?entity=MCUK')
    fireEvent.change(await screen.findByLabelText(/Payment date/), { target: { value: '2026-11-04' } })
    fireEvent.change(screen.getByLabelText(/Due by/), { target: { value: '2026-11-30' } })
    await user.click(screen.getByRole('button', { name: 'Show proposal' }))
    return { user, server }
  }

  it('lists only active accounts in the functional or the document currency, pre-selecting the operating functional account', async () => {
    await open()
    const select = await screen.findByLabelText(/^Bank account/)
    expect(select).toHaveValue('11')
    const names = within(select).getAllByRole('option').map((option) => option.textContent)
    expect(names).toEqual(['BA-UK-GBP-32 - GBP account 12 (GBP)', 'BA-UK-GBP-31 - GBP account 11 (GBP)', 'BA-UK-EUR-31 - EUR account 13 (EUR)'])
  })

  it('sends the chosen foreign-currency account and says its bank line is posted in that currency', async () => {
    let body: unknown
    const { user } = await open(proposal(), {
      'POST /payment-batches': ({ body: sent }) => {
        body = sent
        return ok(makeBatch(7, { status: 'draft' }))
      },
      'GET /payment-batches/7': ok(makeBatch(7, { status: 'draft' })),
    })
    await user.selectOptions(await screen.findByLabelText(/^Bank account/), '13')
    expect(screen.getByTestId('selection-total')).toHaveTextContent('from bank account BA-UK-EUR-31')
    expect(screen.getByTestId('bank-foreign-note')).toHaveTextContent('BA-UK-EUR-31 is a EUR account')
    await user.click(screen.getByRole('button', { name: 'Create batch' }))
    await screen.findByTestId('batch-number')
    expect(body).toMatchObject({ bank_account_id: 13 })
  })

  it('offers only functional accounts when the selection mixes currencies, and follows the selection', async () => {
    const { user } = await open(proposal({ payments: [proposedPayment(), usdPayment] }), {}, ['EUR', 'USD'])
    const select = await screen.findByLabelText(/^Bank account/)
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual(['BA-UK-GBP-32 - GBP account 12 (GBP)', 'BA-UK-GBP-31 - GBP account 11 (GBP)'])
    await user.click(screen.getByRole('checkbox', { name: 'Pay invoice RB-7001' }))
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toContain('BA-UK-USD-31 - USD account 14 (USD)')
  })

  it('shows the server refusal for a bank currency mismatch against the bank account field', async () => {
    const { user } = await open(proposal(), { 'POST /payment-batches': fail(422, 'bank_currency_mismatch', 'The bank account currency must be GBP or EUR.') })
    await user.click(await screen.findByRole('button', { name: 'Create batch' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Bank account: The bank account currency must be GBP or EUR.')
  })

  it('falls back to the server default, and says so, when the accounts cannot be listed', async () => {
    let body: unknown
    const { user } = await open(proposal(), {
      [settlementRouteKey('ap_payment', ['EUR'])]: fail(500, 'server_error', 'The bank service is busy.'),
      'POST /payment-batches': ({ body: sent }) => {
        body = sent
        return ok(makeBatch(7, { status: 'draft' }))
      },
      'GET /payment-batches/7': ok(makeBatch(7, { status: 'draft' })),
    })
    expect(await screen.findByText(/Bank accounts could not be loaded/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Create batch' }))
    await screen.findByTestId('batch-number')
    expect(body).not.toHaveProperty('bank_account_id')
  })

  it('tells the user, and says why, when the chosen account no longer fits the selection', async () => {
    const { user } = await open(proposal({ payments: [proposedPayment(), usdPayment] }), {}, ['EUR', 'USD'])
    await user.click(await screen.findByRole('checkbox', { name: 'Pay invoice LK-2100' }))
    await user.selectOptions(screen.getByLabelText(/^Bank account/), '13')
    expect(screen.getByLabelText(/^Bank account/)).toHaveValue('13')
    await user.click(screen.getByRole('checkbox', { name: 'Pay invoice LK-2100' }))
    await waitFor(() => expect(screen.getByLabelText(/^Bank account/)).toHaveValue('11'))
    const reason = 'BA-UK-EUR-31 (EUR) cannot be used for this batch: its currency is not GBP (this batch covers EUR and USD). BA-UK-GBP-31 is selected instead.'
    await waitFor(() => expect(screen.getByLabelText(/^Bank account/)).toHaveAccessibleDescription(reason))
    await waitFor(() => expect(screen.getByTestId('live-region')).toHaveTextContent(reason))
  })

  it('shows the bank account code, name, currency and GL account on the batch', async () => {
    mockApi(routes(apOfficer, { 'GET /payment-batches/5': ok(makeBatch(5, { bank_account_code: 'BA-UK-EUR-31', bank_account_name: 'EUR account 13', bank_account_currency: 'EUR', bank_gl_account_code: '1013' })) }))
    renderApp('/ap/payment-batches/5?entity=MCUK')
    const bank = await screen.findByTestId('batch-bank')
    expect(bank).toHaveTextContent('BA-UK-EUR-31 EUR account 13 (EUR), GL account 1013')
  })
})

describe('supplier invoice carrying amount and revaluation', () => {
  it('shows carrying amount, carrying rate and the last revaluation with the adjustment in words', async () => {
    const base = makeInvoice(311)
    mockApi(
      routes(apOfficer, {
        'GET /supplier-invoices/311': ok({
          ...base,
          balance: {
            ...base.balance,
            carrying_amount_minor: 3501234,
            revaluation_adjustment_minor: -41234,
            carrying_rate: '0.8753',
            last_revaluation: { revaluation_id: 8, revaluation_number: 'FXR-UK-2026-10-0007', revaluation_date: '2026-10-31', closing_rate: '0.8753', adjustment_minor: -41234 },
          },
        }),
      }),
    )
    renderApp('/ap/invoices/311?entity=MCUK')
    expect(await screen.findByTestId('carrying-amount')).toHaveTextContent('£35,012.34')
    expect(screen.getByTestId('carrying-rate')).toHaveTextContent('0.8753')
    expect(screen.getByTestId('last-revaluation')).toHaveTextContent('FXR-UK-2026-10-0007, 31 Oct 2026')
    expect(screen.getByTestId('last-revaluation-adjustment')).toHaveTextContent('Loss of £412.34 (Cr)')
  })

  it('says a gain as a gain and an un-revalued document as not revalued', async () => {
    const base = makeInvoice(312)
    mockApi(
      routes(apOfficer, {
        'GET /supplier-invoices/312': ok({ ...base, balance: { ...base.balance, revaluation_adjustment_minor: 5001, last_revaluation: null } }),
      }),
    )
    renderApp('/ap/invoices/312?entity=MCUK')
    expect(await screen.findByTestId('revaluation-adjustment')).toHaveTextContent('Gain of £50.01 (Dr)')
    expect(screen.getByText(/Not revalued/)).toBeInTheDocument()
  })
})
