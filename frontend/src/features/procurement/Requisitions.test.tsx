import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { accountsAp, makePo, page } from '../../test/apFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderD7 } from '../../test/renderD7'
import { formatMoney } from '../../services/money'
import type { Me } from '../../types/api'
import type { PurchaseOrder } from '../../types/ap'
import { auditorUser, employeeOnly, financeUser, manager, michaelRef, noExpenses, projects, REQ_ID, requisition, requisitionSummary } from '../expenses/expensesFixtures'
import { requisitionFormFrom, validateRequisition, newRequisitionLine, type RequisitionFormState } from './requisitionForm'

const pounds = (minor: number) => formatMoney(minor, { code: 'GBP', symbol: '£', minor_units: 2 })
const q = 'entity=MCUK'
const routes = (me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> => ({ ...defaultRoutes(me), ...extra })
const REQ = `GET /purchase-requisitions/${REQ_ID}`
const SUPPLIERS = 'GET /suppliers?company_id=1&status=active&limit=200&offset=0'
const narrow = () => vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }))

async function notice(text: string | RegExp) {
  expect((await screen.findAllByText(text)).length).toBeGreaterThan(0)
}

const formRoutes = (me: Me, extra: Record<string, Handler> = {}) =>
  routes(me, { 'GET /accounts': ok(accountsAp), 'GET /projects?company_id=1': ok(projects), [SUPPLIERS]: ok(page([])), ...extra })

// ---- Pure form logic -------------------------------------------------------------------------------------------------

describe('requisition form logic', () => {
  const line = (changes: Partial<RequisitionFormState['lines'][number]>) => ({ ...newRequisitionLine(), description: 'Item', account: '5100', ...changes })
  const check = (...lines: RequisitionFormState['lines']) => validateRequisition({ neededBy: '', description: '', lines }, 1, 2)

  it('values a line as quantity x unit price rounded half up, with integer arithmetic only', () => {
    const result = check(line({ quantity: '2.50', unitPrice: '1.01' })) // 2.50 x 101 = 252.5 -> 253
    expect(result.lineValues).toEqual([253])
    expect(result.totalMinor).toBe(253)
    expect(result.input?.lines[0]).toEqual({ description: 'Item', account_code: '5100', quantity_centi: 250, unit: 'each', unit_price_minor: 101 })
  })

  it('names every missing field and refuses zero and over-precise numbers', () => {
    const result = validateRequisition({ neededBy: '2026-13-45', description: '', lines: [{ ...newRequisitionLine(), quantity: '0', unitPrice: '1.234' }] }, 1, 2)
    expect(result.input).toBeNull()
    expect(Object.keys(result.errors).sort()).toEqual(['lines.0.account_code', 'lines.0.description', 'lines.0.quantity_centi', 'lines.0.unit_price_minor', 'needed_by'])
    expect(validateRequisition({ neededBy: '', description: '', lines: [] }, 1, 2).errors.lines).toBe('Add at least one line.')
  })

  it('round-trips an existing requisition into the form', () => {
    const state = requisitionFormFrom(requisition(), 2)
    expect(state.lines[0]).toMatchObject({ account: '5100', project: 'MRD', quantity: '10.00', unitPrice: '30.00', supplier: 'SUP-UK-FENCE' })
    const result = validateRequisition(state, 1, 2)
    expect(result.errors).toEqual({})
    expect(result.totalMinor).toBe(30000)
  })
})

// ---- List ------------------------------------------------------------------------------------------------------------

describe('requisitions list', () => {
  const MINE = 'GET /purchase-requisitions?company_id=1&mine=true'
  const items = [
    requisitionSummary({ id: 701, requisition_number: 'REQ-UK-2026-0900', status: 'draft' }),
    requisitionSummary({ id: 702, requisition_number: 'REQ-UK-2026-0901', status: 'pending_approval', total_minor: 12345 }),
    requisitionSummary({ id: 703, requisition_number: 'REQ-UK-2026-0902', status: 'converted', purchase_order: { id: 9, number: 'PO-UK-2026-0520' } }),
    requisitionSummary({ id: 704, requisition_number: 'REQ-UK-2026-0903', status: 'rejected' }),
  ]

  it('lists requisitions with the status in words, the value and the purchase order link, and says a requisition is not a commitment', async () => {
    mockApi(routes(manager, { [MINE]: ok(page(items)) }))
    renderD7(`/procurement/requisitions?${q}`)
    const table = await screen.findByRole('table', { name: 'MCUK requisitions' })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(4)
    expect(rows[0]).toHaveTextContent('Draft')
    expect(rows[1]).toHaveTextContent('Awaiting approval')
    expect(rows[1]).toHaveTextContent(pounds(12345))
    expect(rows[2]).toHaveTextContent('Converted to a purchase order')
    expect(within(rows[2] as HTMLElement).getByRole('link', { name: 'PO-UK-2026-0520' })).toHaveAttribute('href', `/procurement/purchase-orders/9?${q}`)
    expect(rows[3]).toHaveTextContent('Rejected')
    expect(screen.getByTestId('req-not-commitment')).toHaveTextContent('A requisition posts nothing and is not a commitment')
    expect(screen.getByRole('link', { name: 'New requisition' })).toHaveAttribute('href', `/procurement/requisitions/new?${q}`)
  })

  it('adds a Requisitions section to the Procurement navigation', async () => {
    mockApi(routes(manager, { [MINE]: ok(page([])) }))
    renderD7(`/procurement/requisitions?${q}`)
    const nav = await screen.findByRole('navigation', { name: 'Procurement sections' })
    expect(within(nav).getAllByRole('link').map((link) => link.textContent)).toEqual(['Purchase orders', 'Requisitions'])
    expect(within(nav).getByRole('link', { name: 'Requisitions' })).toHaveAttribute('aria-current', 'page')
  })

  it('offers every requisition of the entity to a budget holder, and nothing to create to an auditor', async () => {
    const server = mockApi(routes(auditorUser, { 'GET /purchase-requisitions?company_id=1': ok(page(items)), [MINE]: ok(page([])) }))
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions?${q}`)
    await screen.findByText('No requisitions in MCUK yet')
    expect(screen.queryByRole('link', { name: 'New requisition' })).not.toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('Show'), 'all')
    expect(await screen.findByRole('table', { name: 'MCUK requisitions' })).toBeInTheDocument()
    expect(server.calls).toContain('GET /purchase-requisitions?company_id=1')
  })

  it('shows loading, then an error with Retry that really refetches', async () => {
    let attempts = 0
    const server = mockApi(routes(manager, { [MINE]: () => (++attempts === 1 ? fail(500, 'server_error', 'The server stumbled.') : ok(page(items))) }))
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions?${q}`)
    expect(await screen.findByText('Could not load requisitions')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('table', { name: 'MCUK requisitions' })).toBeInTheDocument()
    expect(server.count(MINE)).toBe(2)
  })

  it('is restricted for a user with no requisition permission, who asks the server for nothing', async () => {
    const server = mockApi(routes(noExpenses))
    renderD7(`/procurement/requisitions?${q}`)
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('procurement.requisitions.create')
    expect(server.calls.some((call) => call.includes('purchase-requisitions'))).toBe(false)
  })

  it('becomes cards below 768 px', async () => {
    narrow()
    mockApi(routes(manager, { [MINE]: ok(page(items)) }))
    renderD7(`/procurement/requisitions?${q}`)
    const list = await screen.findByRole('list', { name: 'MCUK requisitions' })
    expect(within(list).getAllByTestId('list-card')).toHaveLength(4)
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })
})

// ---- Form ------------------------------------------------------------------------------------------------------------

describe('requisition form', () => {
  it('saves a draft with minor-unit prices, the codes chosen from the lists, and opens it', async () => {
    let body: unknown
    mockApi(
      formRoutes(financeUser, {
        [SUPPLIERS]: ok(page([{ id: 40, code: 'SUP-UK-FENCE', name: 'Fence Supplies Ltd' }])),
        'POST /purchase-requisitions': ({ body: sent }) => ((body = sent), { status: 201, body: requisition() }),
        [REQ]: ok(requisition()),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions/new?${q}`)
    await user.type(await screen.findByLabelText(/^Description \(required\)/), 'Heras fencing panels')
    await user.selectOptions(screen.getByLabelText(/^Account/), '5100')
    await user.selectOptions(screen.getByLabelText(/^Project/), 'MRD')
    await user.type(screen.getByLabelText(/^Quantity/), '10')
    await user.type(screen.getByLabelText(/^Unit price/), '30')
    await user.selectOptions(screen.getByLabelText(/^Suggested supplier/), 'SUP-UK-FENCE')
    expect(screen.getByTestId('line-value-1')).toHaveTextContent(pounds(30000))
    expect(screen.getByTestId('req-total')).toHaveTextContent(pounds(30000))
    fireEvent.change(screen.getByLabelText(/^Needed by/), { target: { value: '2026-12-01' } })
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    await waitFor(() =>
      expect(body).toEqual({
        company_id: 1,
        needed_by: '2026-12-01',
        lines: [{ description: 'Heras fencing panels', account_code: '5100', project_code: 'MRD', quantity_centi: 1000, unit: 'each', unit_price_minor: 3000, suggested_supplier_code: 'SUP-UK-FENCE' }],
      }),
    )
    expect(await screen.findByTestId('req-number')).toHaveTextContent('REQ-UK-2026-0900')
    await notice('Requisition REQ-UK-2026-0900 saved as a draft.')
  })

  it('lets any employee raise one: lists they may not read become typed codes', async () => {
    let body: unknown
    mockApi(
      routes(employeeOnly, {
        'GET /accounts': fail(403, 'forbidden', 'Not allowed.'),
        'GET /projects?company_id=1': fail(403, 'forbidden', 'Not allowed.'),
        [SUPPLIERS]: fail(403, 'forbidden', 'Not allowed.'),
        'POST /purchase-requisitions': ({ body: sent }) => ((body = sent), { status: 201, body: requisition() }),
        [REQ]: ok(requisition()),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions/new?${q}`)
    const account = await screen.findByLabelText(/^Account/)
    expect(account.tagName).toBe('INPUT')
    expect(screen.getByText('Type the account code.')).toBeInTheDocument()
    await user.type(account, '5100')
    await user.type(screen.getByLabelText(/^Description \(required\)/), 'Fencing')
    await user.type(screen.getByLabelText(/^Quantity/), '2.50')
    await user.type(screen.getByLabelText(/^Unit price/), '1.01')
    expect(screen.getByTestId('line-value-1')).toHaveTextContent(pounds(253))
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    await waitFor(() => expect(body).toMatchObject({ company_id: 1, lines: [{ account_code: '5100', quantity_centi: 250, unit_price_minor: 101 }] }))
  })

  it('names the problems of an incomplete line and sends nothing', async () => {
    const server = mockApi(formRoutes(financeUser))
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions/new?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Save as draft' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Line 1 account: Choose an account.')
    expect(summary).toHaveTextContent('Line 1 description: Enter a description.')
    expect(summary).toHaveTextContent('Line 1 quantity: Enter the quantity.')
    expect(server.calls.some((call) => call.startsWith('POST'))).toBe(false)
  })

  it('adds and removes lines', async () => {
    mockApi(formRoutes(financeUser))
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions/new?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Add a line' }))
    expect(screen.getAllByRole('group', { name: /Line \d/ })).toHaveLength(2)
    await user.click(screen.getByRole('button', { name: 'Remove line 2' }))
    expect(screen.getAllByRole('group', { name: /Line \d/ })).toHaveLength(1)
  })

  it('edits a draft with PUT, and refuses to edit what the server does not allow', async () => {
    let body: unknown
    mockApi(
      formRoutes(manager, {
        [REQ]: ok(requisition({ allowed_actions: ['edit', 'submit'] })),
        [`PUT /purchase-requisitions/${REQ_ID}`]: ({ body: sent }) => ((body = sent), ok(requisition())),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions/${REQ_ID}/edit?${q}`)
    expect(await screen.findByLabelText(/^Quantity/)).toHaveValue('10.00')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    await waitFor(() => expect(body).toMatchObject({ needed_by: '2026-12-01', lines: [{ account_code: '5100', quantity_centi: 1000 }] }))
  })

  it('refuses to edit a requisition the server does not allow to be edited', async () => {
    mockApi(formRoutes(manager, { [REQ]: ok(requisition({ status: 'approved', allowed_actions: [] })) }))
    renderD7(`/procurement/requisitions/${REQ_ID}/edit?${q}`)
    expect(await screen.findByText('REQ-UK-2026-0900 cannot be edited')).toBeInTheDocument()
  })

  it('is restricted without procurement.requisitions.create', async () => {
    const server = mockApi(formRoutes(auditorUser))
    renderD7(`/procurement/requisitions/new?${q}`)
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('procurement.requisitions.create')
    expect(server.calls.some((call) => call.startsWith('GET /accounts'))).toBe(false)
  })
})

// ---- Detail ----------------------------------------------------------------------------------------------------------

describe('requisition detail', () => {
  it('shows the lines, the value and what is not built, and offers submit and edit on a draft', async () => {
    mockApi(routes(manager, { [REQ]: ok(requisition({ allowed_actions: ['edit', 'submit'] })) }))
    renderD7(`/procurement/requisitions/${REQ_ID}?${q}`)
    expect(await screen.findByTestId('req-number')).toHaveTextContent('REQ-UK-2026-0900')
    const lines = screen.getByRole('table', { name: 'Lines of REQ-UK-2026-0900' })
    expect(lines).toHaveTextContent('Heras fencing panels')
    expect(lines).toHaveTextContent('10.00 each')
    expect(lines).toHaveTextContent(pounds(3000))
    expect(lines).toHaveTextContent('SUP-UK-FENCE')
    expect(screen.getByTestId('req-value')).toHaveTextContent(pounds(30000))
    expect(screen.getByTestId('req-not-commitment')).toHaveTextContent('Contractor purchase orders are not raised from requisitions')
    expect(screen.getByRole('button', { name: 'Submit for approval' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Edit draft' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Convert to purchase order' })).not.toBeInTheDocument()
  })

  it('submits a draft after a confirmation', async () => {
    const server = mockApi(
      routes(manager, {
        [REQ]: ok(requisition({ allowed_actions: ['edit', 'submit'] })),
        [`POST /purchase-requisitions/${REQ_ID}/submit`]: ok(requisition({ status: 'pending_approval' })),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions/${REQ_ID}?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Submit for approval' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('A budget holder, not you, approves it.')
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Submit requisition' }))
    await notice('Requisition REQ-UK-2026-0900 submitted for approval.')
    expect(server.count(`POST /purchase-requisitions/${REQ_ID}/submit`)).toBe(1)
  })

  it('a budget holder approves with a confirmation that says nothing is posted', async () => {
    const server = mockApi(
      routes(financeUser, {
        [REQ]: ok(requisition({ status: 'pending_approval', allowed_actions: ['approve', 'reject'] })),
        [`POST /purchase-requisitions/${REQ_ID}/approve`]: ok(requisition({ status: 'approved' })),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions/${REQ_ID}?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent(pounds(30000))
    expect(dialog).toHaveTextContent('Nothing is posted.')
    await user.click(within(dialog).getByRole('button', { name: 'Approve requisition' }))
    await notice('Requisition REQ-UK-2026-0900 approved.')
    expect(server.count(`POST /purchase-requisitions/${REQ_ID}/approve`)).toBe(1)
  })

  it('rejects only with a reason', async () => {
    let body: unknown
    mockApi(
      routes(financeUser, {
        [REQ]: ok(requisition({ status: 'pending_approval', allowed_actions: ['approve', 'reject'] })),
        [`POST /purchase-requisitions/${REQ_ID}/reject`]: ({ body: sent }) => ((body = sent), ok(requisition({ status: 'rejected' }))),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions/${REQ_ID}?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reject requisition' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the reason')
    await user.type(within(dialog).getByLabelText(/Reason/), 'Over the depot budget')
    await user.click(within(dialog).getByRole('button', { name: 'Reject requisition' }))
    await waitFor(() => expect(body).toEqual({ reason: 'Over the depot budget' }))
  })

  it('tells the requester that a different budget holder must decide, and offers no approve button', async () => {
    mockApi(routes(manager, { [REQ]: ok(requisition({ status: 'pending_approval', requested_by: michaelRef, allowed_actions: [] })) }))
    renderD7(`/procurement/requisitions/${REQ_ID}?${q}`)
    expect(await screen.findByTestId('sod-note')).toHaveTextContent('You raised this requisition, so a different budget holder must approve or reject it')
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  })

  it('converts an approved requisition into a draft purchase order and opens it', async () => {
    let body: unknown
    const order: PurchaseOrder = { ...makePo(9), po_number: 'PO-UK-2026-0520', status: 'draft' }
    mockApi(
      routes(financeUser, {
        [REQ]: ok(requisition({ status: 'approved', allowed_actions: ['convert'] })),
        [`POST /purchase-requisitions/${REQ_ID}/convert`]: ({ body: sent }) => ((body = sent), { status: 201, body: order }),
        'GET /purchase-orders/9': ok(order),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions/${REQ_ID}?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Convert to purchase order' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('The requisition cannot be converted twice.')
    await user.type(within(dialog).getByLabelText(/Supplier code/), 'SUP-UK-FENCE')
    await user.click(within(dialog).getByRole('button', { name: 'Create draft purchase order' }))
    await waitFor(() => expect(body).toEqual({ supplier_code: 'SUP-UK-FENCE' }))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(`/procurement/purchase-orders/9?${q}`))
    expect(await screen.findByTestId('po-number')).toHaveTextContent('PO-UK-2026-0520')
    await notice('Requisition REQ-UK-2026-0900 converted to draft purchase order PO-UK-2026-0520.')
  })

  it('shows the converted purchase order as a link, and no action', async () => {
    mockApi(routes(financeUser, { [REQ]: ok(requisition({ status: 'converted', purchase_order: { id: 9, number: 'PO-UK-2026-0520' }, converted_by: { id: 53, full_name: 'James Holloway', job_title: 'FM' }, converted_at: '2026-11-12T10:00:00Z' })) }))
    renderD7(`/procurement/requisitions/${REQ_ID}?${q}`)
    expect(await screen.findByTestId('req-po-link')).toHaveAttribute('href', `/procurement/purchase-orders/9?${q}`)
    expect(screen.getByText('No actions are available to you on this requisition right now.')).toBeInTheDocument()
  })

  it('shows a rejection with its reason', async () => {
    mockApi(routes(manager, { [REQ]: ok(requisition({ status: 'rejected', rejected_by: { id: 53, full_name: 'James Holloway', job_title: 'FM' }, rejection_reason: 'Over the depot budget' })) }))
    renderD7(`/procurement/requisitions/${REQ_ID}?${q}`)
    expect(await screen.findByTestId('req-rejection-reason')).toHaveTextContent('Over the depot budget')
  })

  it('shows an error with Retry, and is restricted without a requisition permission', async () => {
    let attempts = 0
    mockApi(routes(manager, { [REQ]: () => (++attempts === 1 ? fail(500, 'server_error', 'The server stumbled.') : ok(requisition())) }))
    const user = userEvent.setup()
    renderD7(`/procurement/requisitions/${REQ_ID}?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Retry' }))
    expect(await screen.findByTestId('req-number')).toBeInTheDocument()
  })

  it('is restricted for a user with no requisition permission', async () => {
    const server = mockApi(routes(noExpenses))
    renderD7(`/procurement/requisitions/${REQ_ID}?${q}`)
    expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
    expect(server.calls.some((call) => call.includes('purchase-requisitions/'))).toBe(false)
  })
})
