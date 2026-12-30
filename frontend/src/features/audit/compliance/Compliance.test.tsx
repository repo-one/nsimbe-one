import axe from 'axe-core'
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { AXE_OPTIONS, labelInNameProblems } from '../../../test/axeLabelInName'
import { fail, mockApi, ok } from '../../../test/mockApi'
import { renderApp } from '../../../test/renderApp'
import { auditorMe, complianceItem, james, nobodyMe, ownerMe, readerMe, routes } from '../log/p8bFixtures'

const CAL = 'GET /compliance-calendar?company_id=1'
const LABELS = ['Illustrative deadlines — not legal advice. Only filing dates are listed.', 'The month-end close item is read live from the period status.']

const calendar = (items: ReturnType<typeof complianceItem>[]) => ok({ items, total: items.length, demo_date: '2026-11-10', labels: LABELS })

describe('the compliance calendar', () => {
  it('groups obligations by month, states status in words under the plan\'s test ids, and labels the deadlines illustrative', async () => {
    mockApi(
      routes(readerMe, {
        [CAL]: calendar([
          complianceItem(1, { obligation_code: 'PAYE', period_label: '2026-10', due_date: '2026-11-19', status: 'due', days_until_due: 9, name: 'PAYE and RTI' }),
          complianceItem(2, { obligation_code: 'VAT', period_label: 'Q3-2026', due_date: '2026-11-07', status: 'overdue', days_until_due: -3, name: 'VAT return' }),
          complianceItem(3, { obligation_code: 'CT600', period_label: 'FY2026', due_date: '2026-12-31', status: 'upcoming', days_until_due: 51, name: 'Corporation tax return' }),
          complianceItem(4, { obligation_code: 'CIS', period_label: '2026-09', due_date: '2026-10-19', status: 'completed', days_until_due: -22, name: 'CIS return', reference: 'RCPT-77', completed_by: james, completed_at: '2026-10-15T09:00:00Z' }),
        ]),
      }),
    )
    renderApp('/audit/compliance?entity=MCUK')

    expect(await screen.findByTestId('compliance-PAYE-2026-10-status')).toHaveTextContent('Due soon')
    expect(screen.getByTestId('compliance-VAT-Q3-2026-status')).toHaveTextContent('Overdue')
    expect(screen.getByTestId('compliance-CT600-FY2026-status')).toHaveTextContent('Upcoming')
    expect(screen.getByTestId('compliance-CIS-2026-09-status')).toHaveTextContent('Completed')
    expect(screen.getByRole('heading', { level: 2, name: 'October 2026' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2, name: 'November 2026' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2, name: 'December 2026' })).toBeInTheDocument()
    expect(screen.getByTestId('compliance-labels')).toHaveTextContent('not legal advice')
    expect(screen.getByTestId('compliance-labels')).toHaveTextContent('10 Nov 2026')
    expect(screen.getByText('Reference RCPT-77')).toBeInTheDocument()
    expect(screen.getByText('3 days past the due date')).toBeInTheDocument()
    expect(screen.queryAllByRole('button', { name: /^Complete / })).toHaveLength(0)
  })

  it('completes an item with a reference, and the dialog insists on a reference or a file', async () => {
    const user = userEvent.setup()
    let sent: unknown
    let items = [complianceItem(1, { obligation_code: 'PAYE', period_label: '2026-10', name: 'PAYE and RTI', allowed_actions: ['complete'] })]
    mockApi(
      routes(ownerMe, {
        [CAL]: () => calendar(items),
        'POST /compliance-calendar/1/complete': ({ body }) => {
          sent = body
          items = [complianceItem(1, { obligation_code: 'PAYE', period_label: '2026-10', name: 'PAYE and RTI', status: 'completed', reference: 'RCPT-1', completed_by: james, completed_at: '2026-11-10T08:00:00Z' })]
          return ok(items[0])
        },
      }),
    )
    renderApp('/audit/compliance?entity=MCUK')

    await user.click(await screen.findByRole('button', { name: 'Complete PAYE and RTI for 2026-10' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Mark as completed' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the reference or attach a file.')

    await user.type(within(dialog).getByLabelText(/^Reference/), 'RCPT-1')
    await user.click(within(dialog).getByRole('button', { name: 'Mark as completed' }))

    expect(await screen.findByTestId('compliance-PAYE-2026-10-status')).toHaveTextContent('Completed')
    expect(sent).toEqual({ reference: 'RCPT-1', attachment_id: null })
    expect(within(screen.getByRole('main')).getByText('PAYE and RTI for 2026-10 was marked completed.')).toBeInTheDocument()
  })

  it('shows the server\'s refusal in the dialog and keeps it open', async () => {
    const user = userEvent.setup()
    mockApi(
      routes(ownerMe, {
        [CAL]: calendar([complianceItem(1, { allowed_actions: ['complete'] })]),
        'POST /compliance-calendar/1/complete': fail(409, 'invalid_status', 'This item is already completed.'),
      }),
    )
    renderApp('/audit/compliance?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: /^Complete Filing 1/ }))
    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText(/^Reference/), 'R1')
    await user.click(within(dialog).getByRole('button', { name: 'Mark as completed' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('This item is already completed.')
  })

  it('does not offer completion for the month-end close item, which is read live from the period', async () => {
    mockApi(
      routes(ownerMe, {
        [CAL]: calendar([complianceItem(1, { obligation_code: 'MEC', name: 'Month-end close', read_live_from_period: true, period_status: 'open', allowed_actions: [] })]),
      }),
    )
    renderApp('/audit/compliance?entity=MCUK')
    expect(await screen.findByText('Read live from the period: open')).toBeInTheDocument()
    expect(screen.getByText('Completes itself when the period closes')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Complete / })).not.toBeInTheDocument()
  })

  it('passes status and dates to the API', async () => {
    const user = userEvent.setup()
    const server = mockApi(
      routes(auditorMe, {
        [CAL]: calendar([complianceItem(1)]),
        [`${CAL}&date_from=2026-11-01&status=overdue`]: calendar([]),
      }),
    )
    renderApp('/audit/compliance?entity=MCUK')
    await screen.findByTestId('compliance-OB1-2026-11-status')
    await user.selectOptions(screen.getByLabelText('Status'), 'overdue')
    await user.type(screen.getByLabelText(/^Due from/), '2026-11-01')
    expect(await screen.findByText('No obligations match')).toBeInTheDocument()
    expect(server.calls).toContain(`${CAL}&date_from=2026-11-01&status=overdue`)
  })

  it('shows an error with Retry, and the restricted state without a request', async () => {
    const user = userEvent.setup()
    let calls = 0
    mockApi(
      routes(readerMe, {
        [CAL]: () => {
          calls += 1
          return calls === 1 ? fail(500, 'server_error', 'Down') : calendar([])
        },
      }),
    )
    const view = renderApp('/audit/compliance?entity=MCUK')
    expect(await screen.findByText('Could not load the compliance calendar')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No obligations match')).toBeInTheDocument()
    view.unmount()

    const server = mockApi(routes(nobodyMe))
    renderApp('/audit/compliance?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('compliance.read')
    expect(server.calls.filter((call) => call.includes('compliance-calendar'))).toEqual([])
  })

  it('has no serious axe violation', async () => {
    mockApi(routes(ownerMe, { [CAL]: calendar([complianceItem(1, { allowed_actions: ['complete'] }), complianceItem(2, { due_date: '2026-12-02' })]) }))
    const view = renderApp('/audit/compliance?entity=MCUK')
    await screen.findByTestId('compliance-OB1-2026-11-status')
    const results = await axe.run(view.container, AXE_OPTIONS)
    expect(results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')).toEqual([])
    expect(await labelInNameProblems(view.container)).toEqual([])
  })
})
