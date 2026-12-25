import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { accountsAp, apOfficer, assignment, contractor, financeManager, LIST, makeInvoice, makeTimesheet, noAp, page, projectManagerAp, projectsAp, timesheetSummary, hannah } from '../../test/apFixtures'
import { makeMe } from '../../test/glFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { Timesheet } from '../../types/ap'

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), 'GET /accounts': ok(accountsAp), 'GET /projects?company_id=1': ok(projectsAp), ...extra }
}

/** Michael Brennan is the named approver of ASG-UK-2026-031: he may approve and is not the recorder. */
const approvable = (extra: Partial<Timesheet> = {}) => makeTimesheet({ allowed_actions: ['approve', 'reject'], ...extra })

describe('timesheet list', () => {
  it('shows hours as 2 dp text, payable only for decided timesheets, and value totals that say what is payable', async () => {
    const decided = makeTimesheet({
      id: 72,
      timesheet_number: 'TS-UK-2026-0101',
      status: 'partially_approved',
      hours_approved: '70.00',
      hours_approved_centi: 7000,
      hours_disputed: '10.00',
      hours_disputed_centi: 1000,
      approved_payable_minor: 420000,
      disputed_value_minor: 60000,
      dispute_reason: 'Site records show 70 hours',
    })
    mockApi(routes(financeManager, { [`GET /timesheets?${LIST}`]: ok(page([timesheetSummary(makeTimesheet()), timesheetSummary(decided)])) }))
    renderApp('/ap/timesheets?entity=MCUK')

    const table = await screen.findByRole('table', { name: /MCUK timesheets/ })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows[0]).toHaveTextContent('TS-UK-2026-0100')
    expect(rows[0]).toHaveTextContent('Submitted')
    expect(rows[0]).toHaveTextContent('80.00')
    expect(rows[0]).toHaveTextContent('Not decided')
    expect(rows[1]).toHaveTextContent('Partly approved')
    expect(rows[1]).toHaveTextContent('70.00')
    expect(rows[1]).toHaveTextContent('10.00')
    expect(rows[1]).toHaveTextContent('£4,200.00')
    const totals = screen.getByTestId('visible-totals')
    expect(totals).toHaveTextContent('Submitted value (not posted)')
    expect(totals).toHaveTextContent('Payable (approved hours)')
    expect(totals).toHaveTextContent('Disputed value (not payable)')
    expect(screen.queryByRole('link', { name: 'Record timesheet' })).not.toBeInTheDocument()
  })

  it('offers Record timesheet to a recorder', async () => {
    mockApi(routes(apOfficer, { [`GET /timesheets?${LIST}`]: ok(page([])) }))
    renderApp('/ap/timesheets?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'Record timesheet' })).toHaveAttribute('href', '/ap/timesheets/new?entity=MCUK')
  })

  it('is restricted without contractors.read in the entity', async () => {
    const server = mockApi(routes(noAp))
    renderApp('/ap/timesheets?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('contractors.read')
    expect(server.calls.some((call) => call.includes('/timesheets'))).toBe(false)
  })
})

describe('timesheet approval (mobile-first)', () => {
  it('starts with every week approved: nothing disputed, payable at the rate, no reason needed', async () => {
    mockApi(routes(projectManagerAp, { 'GET /timesheets/71': ok(approvable()) }))
    renderApp('/ap/timesheets/71?entity=MCUK')

    expect(await screen.findByTestId('timesheet-number')).toHaveTextContent('TS-UK-2026-0100')
    expect(screen.getByTestId('sum-submitted')).toHaveTextContent('80.00 h')
    expect(screen.getByTestId('sum-approved')).toHaveTextContent('80.00 h')
    expect(screen.getByTestId('sum-disputed')).toHaveTextContent('0.00 h')
    expect(screen.getByTestId('sum-payable')).toHaveTextContent('£4,800.00') // 80.00 h at £60.00
    expect(screen.getByTestId('sum-disputed-value')).toHaveTextContent('£0.00')
    expect(screen.getByLabelText(/Dispute reason/)).toHaveAccessibleDescription(/Only needed when you dispute hours/)
    expect(screen.getAllByLabelText(/Approved hours/)).toHaveLength(2)
  })

  it('computes disputed hours per week, the payable value and the disputed value (not payable) as you type', async () => {
    mockApi(routes(projectManagerAp, { 'GET /timesheets/71': ok(approvable()) }))
    const user = userEvent.setup()
    renderApp('/ap/timesheets/71?entity=MCUK')
    const week = await screen.findByTestId('week-2026-10-12')
    const approved = within(week).getByLabelText(/Approved hours/)
    await user.clear(approved)
    await user.type(approved, '30')

    expect(screen.getByTestId('disputed-2026-10-12')).toHaveTextContent('10.00 h')
    expect(screen.getByTestId('disputed-2026-10-05')).toHaveTextContent('0.00 h')
    expect(screen.getByTestId('sum-approved')).toHaveTextContent('70.00 h')
    expect(screen.getByTestId('sum-disputed')).toHaveTextContent('10.00 h')
    expect(screen.getByTestId('sum-payable')).toHaveTextContent('£4,200.00')
    expect(screen.getByTestId('sum-disputed-value')).toHaveTextContent('£600.00')
    expect(screen.getByTestId('sum-disputed-value')).toHaveTextContent('Not payable')
    expect(screen.getByLabelText(/Dispute reason/)).toHaveAttribute('aria-required', 'true')
    expect(screen.getByLabelText(/Dispute reason/)).toHaveAccessibleDescription(/Required because some hours are disputed/)
  })

  it('will not approve disputed hours without a reason, and tells you which field', async () => {
    let called = false
    mockApi(routes(projectManagerAp, { 'GET /timesheets/71': ok(approvable()), 'POST /timesheets/71/approve': () => ((called = true), ok(makeTimesheet())) }))
    const user = userEvent.setup()
    renderApp('/ap/timesheets/71?entity=MCUK')
    const approved = within(await screen.findByTestId('week-2026-10-12')).getByLabelText(/Approved hours/)
    await user.clear(approved)
    await user.type(approved, '30')
    await user.click(screen.getByRole('button', { name: 'Approve timesheet' }))

    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Dispute reason: Give the reason the hours are disputed.')
    expect(screen.getByLabelText(/Dispute reason/)).toHaveAttribute('aria-invalid', 'true')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(called).toBe(false)
  })

  it('will not approve when no hours are approved: reject instead, and the summary takes focus each attempt', async () => {
    mockApi(routes(projectManagerAp, { 'GET /timesheets/71': ok(approvable()) }))
    const user = userEvent.setup()
    renderApp('/ap/timesheets/71?entity=MCUK')
    for (const week of ['2026-10-05', '2026-10-12']) {
      const input = within(await screen.findByTestId(`week-${week}`)).getByLabelText(/Approved hours/)
      await user.clear(input)
      await user.type(input, '0')
    }
    await user.type(screen.getByLabelText(/Dispute reason/), 'Nothing worked on site')
    await user.click(screen.getByRole('button', { name: 'Approve timesheet' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Nothing approved: reject the timesheet instead.')
    expect(summary).toHaveFocus()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    ;(screen.getByRole('button', { name: 'Approve timesheet' }) as HTMLElement).focus()
    await user.click(screen.getByRole('button', { name: 'Approve timesheet' }))
    expect(summary).toHaveFocus()
  })

  it('renders the confirmation outside the approval form (no nested forms)', async () => {
    mockApi(routes(projectManagerAp, { 'GET /timesheets/71': ok(approvable()) }))
    const user = userEvent.setup()
    renderApp('/ap/timesheets/71?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Approve timesheet' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog.parentElement?.closest('form')).toBeNull()
  })

  it('refuses approved hours above submitted and names the limit', async () => {
    mockApi(routes(projectManagerAp, { 'GET /timesheets/71': ok(approvable()) }))
    const user = userEvent.setup()
    renderApp('/ap/timesheets/71?entity=MCUK')
    const approved = within(await screen.findByTestId('week-2026-10-05')).getByLabelText(/Approved hours/)
    await user.clear(approved)
    await user.type(approved, '41')
    await user.click(screen.getByRole('button', { name: 'Approve timesheet' }))
    expect(await screen.findByText('Approved hours cannot be more than the 40.00 submitted.')).toBeInTheDocument() // at the field
    expect(screen.getByTestId('error-summary')).toHaveTextContent('Week of 05 Oct 2026: Approved hours cannot be more than the 40.00 submitted.')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('confirms with the payable and disputed amounts, then sends approved hours per line and the reason', async () => {
    let body: unknown
    let decided = false
    mockApi(
      routes(projectManagerAp, {
        'GET /timesheets/71': () =>
          ok(
            decided
              ? makeTimesheet({
                  status: 'partially_approved',
                  hours_approved: '70.00',
                  hours_approved_centi: 7000,
                  hours_disputed: '10.00',
                  hours_disputed_centi: 1000,
                  approved_payable_minor: 420000,
                  disputed_value_minor: 60000,
                  dispute_reason: 'Site records show 30 hours that week',
                  allowed_actions: ['self_bill'],
                  approved_by: { id: 44, full_name: 'Michael Brennan', job_title: 'PM' },
                  approved_at: '2026-10-26T09:00:00Z',
                })
              : approvable(),
          ),
        'POST /timesheets/71/approve': ({ body: sent }) => {
          body = sent
          decided = true
          return ok(makeTimesheet({ status: 'partially_approved', hours_approved: '70.00', hours_disputed: '10.00' }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/timesheets/71?entity=MCUK')
    const approved = within(await screen.findByTestId('week-2026-10-12')).getByLabelText(/Approved hours/)
    await user.clear(approved)
    await user.type(approved, '30')
    await user.type(screen.getByLabelText(/Dispute reason/), 'Site records show 30 hours that week')
    await user.click(screen.getByRole('button', { name: 'Approve timesheet' }))

    const dialog = screen.getByRole('dialog', { name: 'Approve 70.00 of 80.00 hours?' })
    expect(dialog).toHaveTextContent('Payable: £4,200.00')
    expect(dialog).toHaveTextContent('Disputed: 10.00 h, £600.00, not payable')
    expect(dialog).toHaveTextContent('Site records show 30 hours that week')
    await user.click(within(dialog).getByRole('button', { name: 'Approve timesheet' }))

    await waitFor(() =>
      expect(body).toEqual({
        lines: [
          { line_id: 1, hours_approved: '40.00' },
          { line_id: 2, hours_approved: '30.00' },
        ],
        dispute_reason: 'Site records show 30 hours that week',
      }),
    )
    // After the decision the page shows the result: approved, disputed, payable, disputed value "not payable".
    expect(await screen.findByTestId('value-payable')).toHaveTextContent('£4,200.00')
    expect(screen.getByTestId('hours-approved')).toHaveTextContent('70.00 h')
    expect(screen.getByTestId('hours-disputed')).toHaveTextContent('10.00 h')
    expect(screen.getByTestId('value-disputed')).toHaveTextContent('Not payable')
    expect(screen.getByTestId('dispute-reason')).toHaveTextContent('Site records show 30 hours that week')
    expect(screen.queryByRole('form', { name: 'Approve timesheet' })).not.toBeInTheDocument()
  })

  it('shows no approval controls to someone who is not the named approver, and says who is', async () => {
    mockApi(routes(apOfficer, { 'GET /timesheets/71': ok(makeTimesheet({ allowed_actions: [] })) }))
    renderApp('/ap/timesheets/71?entity=MCUK')
    expect(await screen.findByText(/Only Michael Brennan, the named approver of ASG-UK-2026-031, can approve this timesheet\./)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve timesheet' })).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/Approved hours/)).not.toBeInTheDocument()
    expect(screen.getByTestId('hours-approved')).toHaveTextContent('Not decided')
  })

  it('tells the recorder that the named approver decides', async () => {
    const recorder = makeMe(31, 'hannah.doyle', 'Hannah Doyle', ['ap.read', 'contractors.read', 'timesheets.record'])
    mockApi(routes(recorder, { 'GET /timesheets/71': ok(makeTimesheet({ recorded_by: hannah, allowed_actions: [] })) }))
    renderApp('/ap/timesheets/71?entity=MCUK')
    expect(await screen.findByText('You recorded this timesheet; Michael Brennan, the named approver, must approve it.')).toBeInTheDocument()
  })

  it('rejects the whole timesheet only with a reason', async () => {
    let body: unknown
    mockApi(
      routes(projectManagerAp, {
        'GET /timesheets/71': ok(approvable()),
        'POST /timesheets/71/reject': ({ body: sent }) => {
          body = sent
          return ok(makeTimesheet({ status: 'rejected' }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/timesheets/71?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject whole timesheet' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reject timesheet' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the reason')
    await user.type(within(dialog).getByLabelText(/Reason/), 'Hours not worked on this project')
    await user.click(within(dialog).getByRole('button', { name: 'Reject timesheet' }))
    await waitFor(() => expect(body).toEqual({ reason: 'Hours not worked on this project' }))
  })

  it('self-bills approved hours only and opens the created invoice', async () => {
    let body: unknown
    const decided = makeTimesheet({
      status: 'partially_approved',
      hours_approved: '70.00',
      hours_approved_centi: 7000,
      hours_disputed: '10.00',
      hours_disputed_centi: 1000,
      approved_payable_minor: 420000,
      disputed_value_minor: 60000,
      allowed_actions: ['self_bill'],
      approved_at: '2026-10-26T09:00:00Z',
    })
    mockApi(
      routes(apOfficer, {
        'GET /timesheets/71': ok(decided),
        'POST /timesheets/71/self-bill': ({ body: sent }) => {
          body = sent
          return { status: 201, body: makeInvoice(310, { status: 'draft', invoice_type: 'self_billed', supplier_invoice_number: 'SB-UK-2026-0100', allowed_actions: ['submit'], journal: null }) }
        },
        'GET /supplier-invoices/310': ok(makeInvoice(310, { status: 'draft', invoice_type: 'self_billed', supplier_invoice_number: 'SB-UK-2026-0100', allowed_actions: ['submit'], journal: null })),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/timesheets/71?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Create self-billed invoice' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('bills the 70.00 approved hours only')
    expect(within(dialog).getByLabelText(/Invoice date/)).toHaveValue('2026-10-26')
    await user.click(within(dialog).getByRole('button', { name: 'Create invoice' }))

    expect(await screen.findByTestId('invoice-number')).toHaveTextContent('SB-UK-2026-0100')
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/ap/invoices/310?entity=MCUK'))
    expect(body).toEqual({ invoice_date: '2026-10-26' })
  })

  it('offers self-bill only when the server allows it', async () => {
    mockApi(routes(apOfficer, { 'GET /timesheets/71': ok(makeTimesheet({ status: 'approved', hours_approved: '80.00', hours_approved_centi: 8000, hours_disputed: '0.00', hours_disputed_centi: 0, allowed_actions: [], self_bill: { id: 310, number: 'SB-UK-2026-0100', status: 'draft' } })) }))
    renderApp('/ap/timesheets/71?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'SB-UK-2026-0100' })).toHaveAttribute('href', '/ap/invoices/310?entity=MCUK')
    expect(screen.queryByRole('button', { name: 'Create self-billed invoice' })).not.toBeInTheDocument()
  })

  it('keeps the approve/reject bar in a sticky region for small screens', async () => {
    mockApi(routes(projectManagerAp, { 'GET /timesheets/71': ok(approvable()) }))
    renderApp('/ap/timesheets/71?entity=MCUK')
    const bar = await screen.findByRole('region', { name: 'Actions' })
    expect(bar.className).toContain('max-md:sticky')
    expect(within(bar).getByRole('button', { name: 'Approve timesheet' })).toBeInTheDocument()
    expect(within(bar).getByRole('button', { name: 'Reject whole timesheet' })).toBeInTheDocument()
  })
})

describe('recording a timesheet', () => {
  it('sends weekly hours as 2 dp text and shows the submitted value at the rate', async () => {
    let body: unknown
    mockApi(
      routes(apOfficer, {
        'GET /contractor-assignments?company_id=1&status=active&limit=200&offset=0': ok(page([assignment()])),
        'POST /timesheets': ({ body: sent }) => {
          body = sent
          return { status: 201, body: makeTimesheet() }
        },
        'GET /timesheets/71': ok(makeTimesheet()),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/timesheets/new?entity=MCUK&assignment=61')

    await screen.findByRole('form', { name: 'Record timesheet' })
    expect(screen.getByLabelText(/^Assignment \(required\)/)).toHaveValue('61')
    expect(screen.getByTestId('assignment-summary')).toHaveTextContent('Approver: Michael Brennan')
    fireEvent.change(screen.getByLabelText(/Period start/), { target: { value: '2026-10-05' } })
    fireEvent.change(screen.getByLabelText(/Period end/), { target: { value: '2026-10-18' } })
    fireEvent.change(screen.getByLabelText(/Date submitted/), { target: { value: '2026-10-19' } })
    fireEvent.change(screen.getByLabelText(/First day of the week/), { target: { value: '2026-10-05' } })
    await user.type(screen.getByLabelText(/Hours submitted/), '40')
    await user.click(screen.getByRole('button', { name: 'Add a week' }))
    const hours = screen.getAllByLabelText(/Hours submitted/)
    expect(screen.getAllByLabelText(/First day of the week/)[1]).toHaveValue('2026-10-12')
    await user.type(hours[1] as HTMLElement, '40.5')
    expect(screen.getByTestId('timesheet-total')).toHaveTextContent('Total hours: 80.50')
    expect(screen.getByTestId('timesheet-total')).toHaveTextContent('£4,830.00')
    await user.click(screen.getByRole('button', { name: 'Record timesheet' }))

    expect(await screen.findByTestId('timesheet-number')).toBeInTheDocument()
    expect(body).toEqual({
      company_id: 1,
      assignment_id: 61,
      period_start: '2026-10-05',
      period_end: '2026-10-18',
      submitted_date: '2026-10-19',
      lines: [
        { week_start: '2026-10-05', hours: '40.00' },
        { week_start: '2026-10-12', hours: '40.50' },
      ],
    })
  })

  it('shows what is wrong per field and keeps the hours typed when the server refuses an overlap', async () => {
    mockApi(
      routes(apOfficer, {
        'GET /contractor-assignments?company_id=1&status=active&limit=200&offset=0': ok(page([assignment()])),
        'POST /timesheets': fail(409, 'overlapping_timesheet', 'The period overlaps TS-UK-2026-0099.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/timesheets/new?entity=MCUK&assignment=61')
    await screen.findByRole('form', { name: 'Record timesheet' })
    await user.click(screen.getByRole('button', { name: 'Record timesheet' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Period start: Enter the first day of the period.')
    fireEvent.change(screen.getByLabelText(/Period start/), { target: { value: '2026-10-05' } })
    fireEvent.change(screen.getByLabelText(/Period end/), { target: { value: '2026-10-18' } })
    fireEvent.change(screen.getByLabelText(/Date submitted/), { target: { value: '2026-10-19' } })
    fireEvent.change(screen.getByLabelText(/First day of the week/), { target: { value: '2026-10-05' } })
    await user.type(screen.getByLabelText(/Hours submitted/), '40')
    await user.click(screen.getByRole('button', { name: 'Record timesheet' }))
    expect(await screen.findByText('The period overlaps TS-UK-2026-0099.', { selector: 'p' })).toBeInTheDocument()
    expect(screen.getByLabelText(/Hours submitted/)).toHaveValue('40')
    expect(screen.getByLabelText(/Period start/)).toHaveAttribute('aria-invalid', 'true')
  })

  it('is restricted for a caller who cannot record timesheets', async () => {
    mockApi(routes(financeManager))
    renderApp('/ap/timesheets/new?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('timesheets.record')
  })
})

describe('contractors', () => {
  it('lists contractors', async () => {
    mockApi(routes(financeManager, { [`GET /contractors?${LIST}`]: ok(page([contractor()])) }))
    renderApp('/ap/contractors?entity=MCUK')
    const row = (await screen.findByRole('link', { name: 'CON-UK-OKAFOR' })).closest('tr') as HTMLElement
    expect(row).toHaveTextContent('Okafor Groundworks Ltd')
    expect(row).toHaveTextContent('Limited company')
    expect(row).toHaveTextContent('14 days')
    expect(screen.getByRole('link', { name: 'New contractor' })).toBeInTheDocument()
  })

  it('shows assignments with rate, dates and approver, and links to record a timesheet for a recorder', async () => {
    mockApi(routes(makeMe(47, 'both.roles', 'Both Roles', ['contractors.read', 'contractors.manage', 'timesheets.record']), { 'GET /contractors/21': ok(contractor()) }))
    renderApp('/ap/contractors/21?entity=MCUK')
    const table = await screen.findByRole('table', { name: /Assignments of CON-UK-OKAFOR/ })
    const row = within(table).getAllByRole('row')[1] as HTMLElement
    expect(row).toHaveTextContent('ASG-UK-2026-031')
    expect(row).toHaveTextContent('LCT')
    expect(row).toHaveTextContent('£60.00 per hour')
    expect(row).toHaveTextContent('01 Sep 2026 to 31 Dec 2026')
    expect(row).toHaveTextContent('Michael Brennan')
    expect(within(row).getByRole('link', { name: 'Record timesheet' })).toHaveAttribute('href', '/ap/timesheets/new?entity=MCUK&assignment=61')
    expect(screen.getByRole('link', { name: 'New assignment' })).toHaveAttribute('href', '/ap/contractors/assignments/new?entity=MCUK&contractor=CON-UK-OKAFOR')
  })

  it('creates an assignment with the hourly rate in minor units and the approver username', async () => {
    let body: unknown
    mockApi(
      routes(financeManager, {
        'GET /contractors?company_id=1&status=active&limit=200&offset=0': ok(page([contractor()])),
        'POST /contractor-assignments': ({ body: sent }) => {
          body = sent
          return { status: 201, body: assignment() }
        },
        'GET /contractors/21': ok(contractor()),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/contractors/assignments/new?entity=MCUK&contractor=CON-UK-OKAFOR')
    await screen.findByRole('form', { name: 'New assignment' })
    expect(screen.getByLabelText(/^Contractor \(required\)/)).toHaveValue('CON-UK-OKAFOR')
    await user.selectOptions(screen.getByLabelText(/^Project \(required\)/), 'LCT')
    await user.type(screen.getByLabelText(/^Description/), 'Groundworks supervision')
    fireEvent.change(screen.getByLabelText(/Start date/), { target: { value: '2026-09-01' } })
    fireEvent.change(screen.getByLabelText(/End date/), { target: { value: '2026-12-31' } })
    await user.type(screen.getByLabelText(/Hourly rate/), '60')
    await user.type(screen.getByLabelText(/Approver's username/), 'michael.brennan')
    await user.click(screen.getByRole('button', { name: 'Create assignment' }))

    expect(await screen.findByRole('heading', { name: 'Assignments' })).toBeInTheDocument()
    expect(body).toEqual({
      company_id: 1,
      contractor_code: 'CON-UK-OKAFOR',
      project_code: 'LCT',
      description: 'Groundworks supervision',
      start_date: '2026-09-01',
      end_date: '2026-12-31',
      hourly_rate_minor: 6000,
      approver_username: 'michael.brennan',
    })
  })

  it('shows the server refusal against the approver field and keeps the form as typed', async () => {
    mockApi(
      routes(financeManager, {
        'GET /contractors?company_id=1&status=active&limit=200&offset=0': ok(page([contractor()])),
        'POST /contractor-assignments': fail(422, 'unknown_approver', 'No user called ghost.user holds the timesheet approval permission.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/ap/contractors/assignments/new?entity=MCUK&contractor=CON-UK-OKAFOR')
    await screen.findByRole('form', { name: 'New assignment' })
    await user.selectOptions(screen.getByLabelText(/^Project \(required\)/), 'LCT')
    await user.type(screen.getByLabelText(/^Description/), 'Groundworks')
    fireEvent.change(screen.getByLabelText(/Start date/), { target: { value: '2026-09-01' } })
    fireEvent.change(screen.getByLabelText(/End date/), { target: { value: '2026-12-31' } })
    await user.type(screen.getByLabelText(/Hourly rate/), '60')
    await user.type(screen.getByLabelText(/Approver's username/), 'ghost.user')
    await user.click(screen.getByRole('button', { name: 'Create assignment' }))
    await waitFor(() => expect(screen.getByLabelText(/Approver's username/)).toHaveAttribute('aria-invalid', 'true'))
    expect(screen.getByLabelText(/Approver's username/)).toHaveValue('ghost.user')
    expect(screen.getByTestId('error-summary')).toHaveTextContent('ghost.user')
  })
})
