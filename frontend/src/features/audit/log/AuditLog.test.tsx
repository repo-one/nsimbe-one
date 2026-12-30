import axe from 'axe-core'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { AXE_OPTIONS, labelInNameProblems } from '../../../test/axeLabelInName'
import { fail, mockApi, ok } from '../../../test/mockApi'
import { renderApp } from '../../../test/renderApp'
import { auditRow, auditorMe, nobodyMe, readerMe, routes, userAccess } from './p8bFixtures'

const LOG = 'GET /audit-logs?company_id=1&limit=50&offset=0'
const USERS = 'GET /access/users?company_id=1'

const page = (items: ReturnType<typeof auditRow>[], extra: Record<string, unknown> = {}) => ok({ items, total: items.length, limit: 50, offset: 0, allowed_actions: ['export'], ...extra })

describe('the audit log', () => {
  it('lists the rows newest first with a trail-row id each, the actor in words and an export link built from the filters', async () => {
    mockApi(
      routes(auditorMe, {
        [USERS]: ok({ items: [userAccess(46, 'richard.ashworth', [])], total: 1 }),
        [LOG]: page([auditRow(1), auditRow(2, { actor: null, action: 'login', entity_type: 'user', entity_id: null, company_id: null, detail: null })]),
      }),
    )
    renderApp('/audit/log?entity=MCUK')

    const first = await screen.findByTestId('trail-row-1')
    expect(within(first).getByText('Richard Ashworth')).toBeInTheDocument()
    expect(within(first).getByText('period.closed')).toBeInTheDocument()
    const second = screen.getByTestId('trail-row-2')
    expect(within(second).getByText('System (no user)')).toBeInTheDocument()
    expect(within(second).getByText('No entity')).toBeInTheDocument()
    expect(screen.getByTestId('audit-count')).toHaveTextContent('2 audit rows, newest first')
    expect(screen.getByTestId('audit-export')).toHaveAttribute('href', '/api/v1/audit-logs/export?company_id=1')
    expect(screen.getByRole('table', { name: 'Audit trail rows' })).toBeInTheDocument()
  })

  it('sends the chosen filters to the API and the same filters to the export link', async () => {
    const user = userEvent.setup()
    const server = mockApi(
      routes(auditorMe, {
        [USERS]: ok({ items: [userAccess(46, 'richard.ashworth', [])], total: 1 }),
        [LOG]: page([auditRow(1)]),
        'GET /audit-logs?company_id=1&user_id=46&action=period.closed&entity_type=financial_period&date_from=2026-11-01&date_to=2026-11-30&limit=50&offset=0': page([auditRow(3)]),
      }),
    )
    renderApp('/audit/log?entity=MCUK')
    await screen.findByTestId('trail-row-1')

    await user.selectOptions(await screen.findByLabelText(/^Actor/), '46')
    await user.type(screen.getByLabelText(/^Action/), 'period.closed')
    await user.type(screen.getByLabelText(/^Entity type/), 'financial_period')
    await user.type(screen.getByLabelText(/^From date/), '2026-11-01')
    await user.type(screen.getByLabelText(/^To date/), '2026-11-30')
    await user.click(screen.getByRole('button', { name: 'Apply filters' }))

    await waitFor(() => expect(server.calls).toContain('GET /audit-logs?company_id=1&user_id=46&action=period.closed&entity_type=financial_period&date_from=2026-11-01&date_to=2026-11-30&limit=50&offset=0'))
    expect(await screen.findByTestId('trail-row-1')).toBeInTheDocument()
    expect(screen.getByTestId('audit-export').getAttribute('href')).toBe('/api/v1/audit-logs/export?company_id=1&user_id=46&action=period.closed&entity_type=financial_period&date_from=2026-11-01&date_to=2026-11-30')
  })

  it('refuses an end date before the start date without calling the API', async () => {
    const user = userEvent.setup()
    const server = mockApi(routes(auditorMe, { [USERS]: ok({ items: [], total: 0 }), [LOG]: page([auditRow(1)]) }))
    renderApp('/audit/log?entity=MCUK')
    await screen.findByTestId('trail-row-1')

    await user.type(screen.getByLabelText(/^From date/), '2026-11-30')
    await user.type(screen.getByLabelText(/^To date/), '2026-11-01')
    await user.click(screen.getByRole('button', { name: 'Apply filters' }))

    expect(await screen.findByText('The end date is before the start date.')).toBeInTheDocument()
    expect(server.calls.filter((call) => call.startsWith('GET /audit-logs'))).toHaveLength(1)
  })

  it('shows one record\'s trail oldest first, from the audit-trail route, and goes back to the log', async () => {
    const user = userEvent.setup()
    const server = mockApi(
      routes(auditorMe, {
        [USERS]: ok({ items: [], total: 0 }),
        [LOG]: page([auditRow(1)]),
        'GET /audit-trail?entity_type=financial_period&entity_id=1013&company_id=1': ok({
          entity_type: 'financial_period',
          entity_id: '1013',
          total: 2,
          items: [auditRow(5, { action: 'period_close.attempted' }), auditRow(6, { action: 'period.closed' })],
        }),
      }),
    )
    renderApp('/audit/log?entity=MCUK')
    await screen.findByTestId('trail-row-1')

    await user.click(screen.getByRole('button', { name: 'Show trail of financial_period 1013' }))

    expect(await screen.findByTestId('trail-heading')).toHaveTextContent('Trail of financial_period 1013')
    expect(within(await screen.findByTestId('trail-row-1')).getByText('period_close.attempted')).toBeInTheDocument()
    expect(within(screen.getByTestId('trail-row-2')).getByText('period.closed')).toBeInTheDocument()
    expect(screen.getByTestId('audit-count')).toHaveTextContent('2 steps, oldest first')
    expect(server.calls).toContain('GET /audit-trail?entity_type=financial_period&entity_id=1013&company_id=1')

    await user.click(screen.getByRole('button', { name: 'Back to the whole log' }))
    expect(await screen.findByRole('heading', { name: 'Audit rows' })).toBeInTheDocument()
  })

  it('pages through the log 50 rows at a time', async () => {
    const user = userEvent.setup()
    const rows = Array.from({ length: 50 }, (_, index) => auditRow(index + 1))
    const server = mockApi(
      routes(auditorMe, {
        [USERS]: ok({ items: [], total: 0 }),
        [LOG]: ok({ items: rows, total: 60, limit: 50, offset: 0, allowed_actions: [] }),
        'GET /audit-logs?company_id=1&limit=50&offset=50': ok({ items: [auditRow(51)], total: 60, limit: 50, offset: 50, allowed_actions: [] }),
      }),
    )
    renderApp('/audit/log?entity=MCUK')
    await screen.findByTestId('trail-row-50')
    expect(screen.queryByTestId('audit-export')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Next page' }))
    expect(await screen.findByTestId('trail-row-51')).toBeInTheDocument()
    expect(server.calls).toContain('GET /audit-logs?company_id=1&limit=50&offset=50')
  })

  it('shows the empty state, an error with Retry, and the restricted state', async () => {
    const user = userEvent.setup()
    let calls = 0
    mockApi(
      routes(readerMe, {
        [LOG]: () => {
          calls += 1
          return calls === 1 ? fail(500, 'server_error', 'The server failed') : page([], { allowed_actions: [] })
        },
      }),
    )
    renderApp('/audit/log?entity=MCUK')
    expect(await screen.findByText('Could not load the audit log')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No audit rows match')).toBeInTheDocument()
  })

  it('asks for the actor as a number without access.read, and is restricted without audit.read', async () => {
    mockApi(routes(readerMe, { [LOG]: page([auditRow(1)], { allowed_actions: [] }) }))
    const view = renderApp('/audit/log?entity=MCUK')
    expect(await screen.findByTestId('trail-row-1')).toBeInTheDocument()
    expect(screen.getByLabelText(/^Actor/)).toHaveAttribute('inputmode', 'numeric')
    view.unmount()

    const server = mockApi(routes(nobodyMe))
    renderApp('/audit/log?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('audit.read')
    expect(server.calls.filter((call) => call.includes('/audit-logs'))).toEqual([])
  })

  it('has no serious axe violation and no label-in-name problem', async () => {
    mockApi(routes(auditorMe, { [USERS]: ok({ items: [userAccess(46, 'richard.ashworth', [])], total: 1 }), [LOG]: page([auditRow(1), auditRow(2)]) }))
    const view = renderApp('/audit/log?entity=MCUK')
    await screen.findByTestId('trail-row-2')
    const results = await axe.run(view.container, AXE_OPTIONS)
    expect(results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')).toEqual([])
    expect(await labelInNameProblems(view.container)).toEqual([])
  })
})
