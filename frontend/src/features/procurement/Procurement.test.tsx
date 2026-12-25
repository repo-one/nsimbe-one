import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { accountsAp, apOfficer, cleanSupplier, financeManager, hannah, LIST, makeGrn, makePo, makePoLine, makePoSummary, noAp, page, projectManagerAp, projectsAp } from '../../test/apFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), 'GET /accounts': ok(accountsAp), 'GET /projects?company_id=1': ok(projectsAp), ...extra }
}

describe('purchase order list', () => {
  it('shows status in words, value and open (uninvoiced) value with currency, and totals per currency', async () => {
    mockApi(
      routes(financeManager, {
        [`GET /purchase-orders?${LIST}`]: ok(
          page([makePoSummary(1, { po_number: 'PO-UK-2026-0050' }), makePoSummary(2, { po_number: 'PO-UK-2026-0051', status: 'pending_approval', currency_code: 'GBP', total_minor: 250000, open_minor: 250000 })]),
        ),
      }),
    )
    renderApp('/procurement/purchase-orders?entity=MCUK')
    const table = await screen.findByRole('table', { name: /MCUK purchase orders/ })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows[0]).toHaveTextContent('PO-UK-2026-0050')
    expect(rows[0]).toHaveTextContent('Approved')
    expect(rows[0]).toHaveTextContent('EUR 40,000.00')
    expect(rows[0]).toHaveTextContent('EUR 33,750.00')
    expect(rows[1]).toHaveTextContent('Awaiting approval')
    expect(rows[1]).toHaveTextContent('£2,500.00')
    const totals = screen.getByTestId('visible-totals')
    expect(within(totals).getAllByTestId('total-EUR').length).toBe(2)
    expect(within(totals).getAllByTestId('total-GBP').length).toBe(2)
    expect(screen.getByRole('link', { name: 'New purchase order' })).toBeInTheDocument()
  })

  it('does not offer New purchase order to someone who cannot prepare one', async () => {
    mockApi(routes(apOfficer, { [`GET /purchase-orders?${LIST}`]: ok(page([])) }))
    renderApp('/procurement/purchase-orders?entity=MCUK')
    expect(await screen.findByText('No purchase orders in MCUK yet')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'New purchase order' })).not.toBeInTheDocument()
  })

  it('lets a project manager with only the goods-receipt permission see purchase orders', async () => {
    mockApi(routes(projectManagerAp, { [`GET /purchase-orders?${LIST}`]: ok(page([makePoSummary(1)])) }))
    renderApp('/procurement/purchase-orders?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'PO-UK-2026-0050' })).toBeInTheDocument()
  })

  it('is restricted for a caller with neither permission', async () => {
    const server = mockApi(routes(noAp))
    renderApp('/procurement/purchase-orders?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('ap.read or procurement.grn.record')
    expect(server.calls.some((call) => call.includes('/purchase-orders'))).toBe(false)
  })

  it('opens at the purchase orders when only /procurement is typed', async () => {
    mockApi(routes(financeManager, { [`GET /purchase-orders?${LIST}`]: ok(page([])) }))
    renderApp('/procurement?entity=MCUK')
    expect(await screen.findByRole('heading', { name: 'Purchase orders' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/procurement/purchase-orders?entity=MCUK'))
  })
})

describe('purchase order detail', () => {
  it('shows ordered, received, invoiced and open quantity and value per line, and the goods receipts', async () => {
    mockApi(routes(financeManager, { 'GET /purchase-orders/501': ok(makePo(501)) }))
    renderApp('/procurement/purchase-orders/501?entity=MCUK')

    expect(await screen.findByTestId('po-number')).toHaveTextContent('PO-UK-2026-0050')
    const lines = screen.getByRole('table', { name: /Lines of PO-UK-2026-0050/ })
    const row = within(lines).getAllByRole('row')[1] as HTMLElement
    for (const text of ['64.00', '40.00', '10.00', '54.00', 'tonne', 'EUR 40,000.00', 'EUR 33,750.00']) expect(row).toHaveTextContent(text)
    expect(screen.getByTestId('po-open')).toHaveTextContent('EUR 33,750.00')
    const receipts = screen.getByRole('table', { name: /Goods receipts against/ })
    expect(receipts).toHaveTextContent('GRN-UK-2026-0001')
    expect(receipts).toHaveTextContent('Michael Brennan')
    expect(receipts).toHaveTextContent('Line 1: 40.00')
  })

  it('offers only allowed actions: approve and reject for an approver, with the segregation reminder for the preparer', async () => {
    mockApi(routes(financeManager, { 'GET /purchase-orders/502': ok(makePo(502, { status: 'pending_approval', approved_by: null, allowed_actions: ['approve', 'reject'], goods_receipts: [] })) }))
    renderApp('/procurement/purchase-orders/502?entity=MCUK')
    const bar = await screen.findByRole('region', { name: 'Actions' })
    expect(within(bar).getByRole('button', { name: 'Approve' })).toBeInTheDocument()
    expect(within(bar).getByRole('button', { name: 'Reject' })).toBeInTheDocument()
    expect(within(bar).queryByRole('button', { name: 'Submit for approval' })).not.toBeInTheDocument()
    expect(within(bar).queryByRole('button', { name: 'Record goods receipt' })).not.toBeInTheDocument()
    expect(screen.getByText('No goods receipts')).toBeInTheDocument()
  })

  it('tells the preparer that another approver must approve', async () => {
    mockApi(routes(financeManager, { 'GET /purchase-orders/502': ok(makePo(502, { status: 'pending_approval', prepared_by: { id: 42, full_name: 'James Holloway', job_title: 'FM' }, approved_by: null, allowed_actions: [] })) }))
    renderApp('/procurement/purchase-orders/502?entity=MCUK')
    expect(await screen.findByText('You prepared this purchase order; another approver must approve it.')).toBeInTheDocument()
  })

  it('approves after a confirmation and sends the approval', async () => {
    let approved = false
    mockApi(
      routes(financeManager, {
        'GET /purchase-orders/502': () => ok(makePo(502, { status: approved ? 'approved' : 'pending_approval', allowed_actions: approved ? [] : ['approve', 'reject'] })),
        'POST /purchase-orders/502/approve': () => {
          approved = true
          return ok(makePo(502))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/procurement/purchase-orders/502?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog', { name: 'Approve PO-UK-2026-0050?' })
    expect(dialog).toHaveTextContent('EUR 40,000.00')
    await user.click(within(dialog).getByRole('button', { name: 'Approve order' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument())
    expect(approved).toBe(true)
    await waitFor(() => expect(screen.getByTestId('live-region')).toHaveTextContent('Purchase order PO-UK-2026-0050 approved.'))
  })

  it('requires a reason to reject and shows a server refusal in the dialog', async () => {
    mockApi(
      routes(financeManager, {
        'GET /purchase-orders/502': ok(makePo(502, { status: 'pending_approval', allowed_actions: ['approve', 'reject'] })),
        'POST /purchase-orders/502/reject': fail(409, 'invalid_status', 'Only a purchase order awaiting approval can be rejected.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/procurement/purchase-orders/502?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reject order' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the reason')
    await user.type(within(dialog).getByLabelText(/Reason/), 'Not budgeted')
    await user.click(within(dialog).getByRole('button', { name: 'Reject order' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Only a purchase order awaiting approval can be rejected.')
  })
})

describe('goods receipt', () => {
  const approvedPo = () => makePo(501, { allowed_actions: ['record_goods_receipt'], lines: [makePoLine({ ordered_centi: 6400, received_centi: 4000, received_quantity: '40.00' })] })

  it('is offered only when the server allows it', async () => {
    mockApi(routes(projectManagerAp, { 'GET /purchase-orders/501': ok(makePo(501, { allowed_actions: [] })) }))
    renderApp('/procurement/purchase-orders/501?entity=MCUK')
    await screen.findByTestId('po-number')
    expect(screen.queryByRole('button', { name: 'Record goods receipt' })).not.toBeInTheDocument()
  })

  it('refuses an over-receipt before sending, then records after a confirmation', async () => {
    let body: unknown
    let recorded = false
    mockApi(
      routes(projectManagerAp, {
        'GET /purchase-orders/501': () => ok(recorded ? makePo(501, { allowed_actions: ['record_goods_receipt'] }) : approvedPo()),
        'POST /purchase-orders/501/goods-receipts': ({ body: sent }) => {
          body = sent
          recorded = true
          return ok(makeGrn({ grn_number: 'GRN-UK-2026-0002' }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/procurement/purchase-orders/501?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Record goods receipt' }))

    const form = screen.getByRole('form', { name: 'Record goods receipt' })
    fireEvent.change(within(form).getByLabelText(/Date received/), { target: { value: '2026-10-20' } })
    expect(form).toHaveTextContent('Still to receive: 24.00')
    await user.type(within(form).getByLabelText(/Quantity received/), '24.01')
    await user.click(within(form).getByRole('button', { name: 'Record goods receipt' }))
    expect(await within(form).findByTestId('error-summary')).toHaveTextContent('no over-receipt')
    expect(body).toBeUndefined()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

    await user.clear(within(form).getByLabelText(/Quantity received/))
    await user.type(within(form).getByLabelText(/Quantity received/), '24')
    await user.click(within(form).getByRole('button', { name: 'Record goods receipt' }))
    const dialog = screen.getByRole('dialog', { name: 'Record this receipt against PO-UK-2026-0050?' })
    expect(dialog.parentElement?.closest('form')).toBeNull() // not nested in the receipt form
    await user.click(within(dialog).getByRole('button', { name: 'Record goods receipt' }))

    await waitFor(() => expect(body).toEqual({ receipt_date: '2026-10-20', lines: [{ purchase_order_line_id: 701, quantity_received_centi: 2400 }] }))
    expect((await screen.findAllByText(/Goods receipt GRN-UK-2026-0002 recorded against PO-UK-2026-0050/)).length).toBeGreaterThan(0)
  })

  it('takes an optional GRN number (blank assigns the next) and sends it when filled', async () => {
    const bodies: unknown[] = []
    mockApi(
      routes(projectManagerAp, {
        'GET /purchase-orders/501': ok(approvedPo()),
        'POST /purchase-orders/501/goods-receipts': ({ body }) => {
          bodies.push(body)
          return ok(makeGrn({ grn_number: 'GRN-UK-2026-0791' }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/procurement/purchase-orders/501?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Record goods receipt' }))
    const form = screen.getByRole('form', { name: 'Record goods receipt' })
    const number = within(form).getByLabelText(/GRN number \(optional\)/)
    expect(number).toHaveAccessibleDescription('Leave blank to assign the next number. Format GRN-UK-YYYY-NNNN.')
    fireEvent.change(within(form).getByLabelText(/Date received/), { target: { value: '2026-10-20' } })
    await user.type(within(form).getByLabelText(/Quantity received/), '24')
    await user.type(number, 'grn-uk-2026-0791')
    await user.click(within(form).getByRole('button', { name: 'Record goods receipt' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Record goods receipt' }))
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).toMatchObject({ number: 'GRN-UK-2026-0791', receipt_date: '2026-10-20' })
  })

  it('shows invalid_number and number_in_use on the GRN number field and keeps the input', async () => {
    mockApi(
      routes(projectManagerAp, {
        'GET /purchase-orders/501': ok(approvedPo()),
        'POST /purchase-orders/501/goods-receipts': fail(409, 'number_in_use', 'The goods receipt number GRN-UK-2026-0001 is already in use.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/procurement/purchase-orders/501?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Record goods receipt' }))
    const form = screen.getByRole('form', { name: 'Record goods receipt' })
    fireEvent.change(within(form).getByLabelText(/Date received/), { target: { value: '2026-10-20' } })
    await user.type(within(form).getByLabelText(/Quantity received/), '24')
    await user.type(within(form).getByLabelText(/GRN number/), 'GRN-UK-2026-0001')
    await user.click(within(form).getByRole('button', { name: 'Record goods receipt' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Record goods receipt' }))
    const number = within(form).getByLabelText(/GRN number/)
    await waitFor(() => expect(number).toHaveAttribute('aria-invalid', 'true'))
    expect(number).toHaveValue('GRN-UK-2026-0001')
    expect(within(form).getByTestId('error-summary')).toHaveTextContent('GRN number: The goods receipt number GRN-UK-2026-0001 is already in use.')
  })

  it('returns the server refusal to the form (over-receipt the client could not see) and keeps the input', async () => {
    mockApi(
      routes(projectManagerAp, {
        'GET /purchase-orders/501': ok(approvedPo()),
        'POST /purchase-orders/501/goods-receipts': fail(422, 'over_receipt', 'Line 1: received 64.00 would exceed the 64.00 ordered.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/procurement/purchase-orders/501?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Record goods receipt' }))
    const form = screen.getByRole('form', { name: 'Record goods receipt' })
    fireEvent.change(within(form).getByLabelText(/Date received/), { target: { value: '2026-10-20' } })
    await user.type(within(form).getByLabelText(/Quantity received/), '24')
    await user.click(within(form).getByRole('button', { name: 'Record goods receipt' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Record goods receipt' }))
    expect(await within(form).findByTestId('error-summary')).toHaveTextContent('would exceed the 64.00 ordered')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(within(form).getByLabelText(/Quantity received/)).toHaveValue('24')
  })
})

describe('purchase order entry form', () => {
  const formRoutes = (extra: Record<string, Handler> = {}) =>
    routes(financeManager, { 'GET /suppliers?company_id=1&status=active&limit=200&offset=0': ok(page([cleanSupplier()])), ...extra })

  it('shows the line value and order total as you type, rounded half up, in the supplier currency', async () => {
    mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/procurement/purchase-orders/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Supplier \(required\)/), 'SUP-DE-RHEIN')
    await user.type(screen.getByLabelText(/^Quantity/), '200')
    await user.type(screen.getByLabelText(/^Unit price/), '625.00')
    expect(screen.getByTestId('line-value-1')).toHaveTextContent('EUR 125,000.00')
    expect(screen.getByTestId('po-total')).toHaveTextContent('EUR 125,000.00')
    await user.clear(screen.getByLabelText(/^Quantity/))
    await user.type(screen.getByLabelText(/^Quantity/), '0.01')
    await user.clear(screen.getByLabelText(/^Unit price/))
    await user.type(screen.getByLabelText(/^Unit price/), '0.50')
    expect(screen.getByTestId('line-value-1')).toHaveTextContent('EUR 0.01')
  })

  it('saves quantities as hundredths and prices as minor units', async () => {
    let body: unknown
    mockApi(
      formRoutes({
        'POST /purchase-orders': ({ body: sent }) => {
          body = sent
          return ok(makePo(503, { status: 'draft', allowed_actions: ['edit', 'submit'] }))
        },
        'GET /purchase-orders/503': ok(makePo(503, { status: 'draft', allowed_actions: ['edit', 'submit'] })),
      }),
    )
    const user = userEvent.setup()
    renderApp('/procurement/purchase-orders/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Supplier \(required\)/), 'SUP-DE-RHEIN')
    fireEvent.change(screen.getByLabelText(/Order date/), { target: { value: '2026-09-20' } })
    await user.selectOptions(screen.getByLabelText(/^Account \(required\)/), '5100')
    await user.type(screen.getByLabelText(/^Description \(required\)/), 'Structural steel')
    await user.type(screen.getByLabelText(/^Quantity/), '200')
    await user.type(screen.getByLabelText(/^Unit price/), '625.00')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))

    expect(await screen.findByTestId('po-number')).toBeInTheDocument()
    expect(body).toEqual({
      company_id: 1,
      supplier_code: 'SUP-DE-RHEIN',
      order_date: '2026-09-20',
      lines: [{ account_code: '5100', description: 'Structural steel', quantity_centi: 20000, unit: 'tonne', unit_price_minor: 62500 }],
    })
  })

  it('lists problems per field and in a summary, and leaves the form as typed when the server refuses', async () => {
    mockApi(formRoutes({ 'POST /purchase-orders': fail(422, 'party_inactive', 'SUP-DE-RHEIN is inactive.') }))
    const user = userEvent.setup()
    renderApp('/procurement/purchase-orders/new?entity=MCUK')
    await screen.findByRole('form', { name: 'New purchase order' })
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Supplier: Choose the supplier.')
    expect(summary).toHaveTextContent('Order date: Enter the order date.')
    expect(summary).toHaveTextContent('Line 1 quantity')

    await user.selectOptions(screen.getByLabelText(/^Supplier \(required\)/), 'SUP-DE-RHEIN')
    fireEvent.change(screen.getByLabelText(/Order date/), { target: { value: '2026-09-20' } })
    await user.selectOptions(screen.getByLabelText(/^Account \(required\)/), '5100')
    await user.type(screen.getByLabelText(/^Description \(required\)/), 'Steel')
    await user.type(screen.getByLabelText(/^Quantity/), '5')
    await user.type(screen.getByLabelText(/^Unit price/), '10')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    expect(await screen.findByText(/SUP-DE-RHEIN is inactive\./, { selector: 'p' })).toBeInTheDocument()
    expect(screen.getByLabelText(/^Quantity/)).toHaveValue('5')
    expect(screen.getByLabelText(/^Supplier \(required\)/)).toHaveValue('SUP-DE-RHEIN')
  })

  it('is restricted for someone who cannot prepare purchase orders', async () => {
    const server = mockApi(routes(apOfficer))
    renderApp('/procurement/purchase-orders/new?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('procurement.po.prepare')
    expect(server.calls.some((call) => call.includes('/suppliers'))).toBe(false)
  })

  it('names the preparer of a draft on the order page', async () => {
    mockApi(routes(financeManager, { 'GET /purchase-orders/504': ok(makePo(504, { status: 'draft', prepared_by: hannah, approved_by: null, allowed_actions: [] })) }))
    renderApp('/procurement/purchase-orders/504?entity=MCUK')
    expect(await screen.findByText(/Hannah Doyle, /)).toBeInTheDocument()
  })
})
