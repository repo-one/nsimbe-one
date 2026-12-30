import axe from 'axe-core'
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { AXE_OPTIONS, labelInNameProblems } from '../../../test/axeLabelInName'
import { fail, mockApi, ok, type Handler } from '../../../test/mockApi'
import { renderApp } from '../../../test/renderApp'
import type { Me } from '../../../types/api'
import { makeControl, makeTest, summaryOf } from '../auditFixtures'
import { auditorMe, band, conflict, nobodyMe, permissionRows, roles, routes, userAccess } from '../log/p8bFixtures'

const ROLE_PERMS = 'GET /access/role-permissions'
const USERS = 'GET /access/users?company_id=1'
const SOD = 'GET /access/sod-conflicts?company_id=1'
const MATRIX = 'GET /approval-matrix?company_id=1'
const KEY = 'GET /controls?company_id=1&category=key'

function full(me: Me = auditorMe, extra: Record<string, Handler> = {}) {
  return routes(me, {
    [ROLE_PERMS]: ok({ roles, permissions: permissionRows, allowed_actions: [] }),
    [USERS]: ok({ items: [userAccess(46, 'richard.ashworth', ['controls.read', 'gl.journals.read'])], total: 1 }),
    [SOD]: ok({ items: [conflict('harriet.lowe', 'SOD1', true), conflict('owen.price', 'SOD2', false)], total: 2, unmitigated_count: 1 }),
    [MATRIX]: ok({ items: [band(1), band(2, { min_amount_minor: 100000001, max_amount_minor: null, min_amount: '1000000.01', max_amount: null, approver_roles: ['FD'] })], total: 2, labels: ['Synthetic demonstration thresholds.'] }),
    [KEY]: ok({ items: [makeControl(1, { code: 'KC1', name: 'Quarterly user access review', allowed_actions: ['test'] })], total: 1 }),
    'GET /control-tests?company_id=1&control_id=1': ok({ items: [], total: 0 }),
    ...extra,
  })
}

describe('access and SoD', () => {
  it('states that roles are not editable, and reports conflicts as mitigated or unmitigated under the plan\'s test ids', async () => {
    mockApi(full())
    renderApp('/audit/access?entity=MCUK')

    expect(await screen.findByTestId('sod-conflict-harriet.lowe-SOD1')).toHaveTextContent('Mitigated')
    expect(screen.getByTestId('sod-conflict-owen.price-SOD2')).toHaveTextContent('Unmitigated')
    expect(screen.getByTestId('sod-summary')).toHaveTextContent('2 conflicts: 1 mitigated, 1 unmitigated.')
    expect(screen.getByText(/Mitigated by per-document SoD/)).toBeInTheDocument()
    expect(screen.getByTestId('sod-unmitigated')).toBeInTheDocument()
    expect(screen.getByTestId('access-no-editing')).toHaveTextContent('cannot be edited')
    expect(screen.queryByRole('button', { name: /edit|save|grant|revoke/i })).not.toBeInTheDocument()
  })

  it('says so when there are no conflicts', async () => {
    mockApi(full(auditorMe, { [SOD]: ok({ items: [], total: 0, unmitigated_count: 0 }) }))
    renderApp('/audit/access?entity=MCUK')
    expect(await screen.findByText('No segregation-of-duties conflicts')).toBeInTheDocument()
    expect(screen.getByTestId('sod-summary')).toHaveTextContent('No conflicts found.')
  })

  it('shows the role by permission matrix in words and filters it', async () => {
    const user = userEvent.setup()
    mockApi(full())
    renderApp('/audit/access?entity=MCUK')

    const table = await screen.findByRole('table', { name: 'Which roles hold which permissions' })
    const row = within(table).getByTestId('role-matrix-controls.read')
    expect(within(row).getAllByText('Granted')).toHaveLength(1)
    expect(within(row).getAllByText('Not granted')).toHaveLength(1)
    expect(screen.getByTestId('role-matrix-count')).toHaveTextContent('4 of 4 permissions, 2 roles')

    await user.type(screen.getByLabelText('Filter permissions'), 'audit')
    expect(screen.getByTestId('role-matrix-count')).toHaveTextContent('1 of 4 permissions')
    await user.clear(screen.getByLabelText('Filter permissions'))
    await user.selectOptions(screen.getByLabelText('Module'), 'misc')
    expect(screen.getByTestId('role-matrix-count')).toHaveTextContent('1 of 4 permissions')
  })

  it('lists users with their roles and permissions in the entity', async () => {
    mockApi(full())
    renderApp('/audit/access?entity=MCUK')
    const row = await screen.findByTestId('access-user-richard.ashworth')
    expect(within(row).getByText('FC')).toBeInTheDocument()
    expect(within(row).getByText('2 permissions')).toBeInTheDocument()
    expect(screen.getByTestId('access-users-count')).toHaveTextContent('1 user with access to MCUK')
  })

  it('shows approval bands with money from integer minor units, and the open-ended band', async () => {
    mockApi(full())
    renderApp('/audit/access?entity=MCUK')
    expect(await screen.findByTestId('approval-band-1')).toHaveTextContent('£0.00 up to £1,000,000.00')
    expect(screen.getByTestId('approval-band-2')).toHaveTextContent('£1,000,000.01 and above')
    expect(screen.getByTestId('approval-labels')).toHaveTextContent('Synthetic demonstration thresholds.')
    expect(screen.getByTestId('approval-labels')).toHaveTextContent('Read-only')
  })

  it('points at the access review control and its recorded reviews, and offers a new one only when allowed', async () => {
    mockApi(
      full(auditorMe, {
        'GET /control-tests?company_id=1&control_id=1': ok({ items: [summaryOf(makeTest(7, { control_id: 1, control_code: 'KC1', status: 'signed_off' }))], total: 1 }),
      }),
    )
    const view = renderApp('/audit/access?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'Record an access review' })).toHaveAttribute('href', '/audit/controls/1/test/new?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'Open access review test 7, Oct 2026' })).toHaveAttribute('href', '/audit/controls/tests/7?entity=MCUK')
    expect(screen.getByTestId('access-review-control')).toHaveTextContent('KC1 Quarterly user access review')
    view.unmount()

    mockApi(full(auditorMe, { [KEY]: ok({ items: [makeControl(1, { code: 'KC1', allowed_actions: [] })], total: 1 }) }))
    renderApp('/audit/access?entity=MCUK')
    expect(await screen.findByText('You cannot record a test of this control. You can read the reviews below.')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Record an access review' })).not.toBeInTheDocument()
  })

  it('keeps one failing section from hiding the others, with Retry', async () => {
    mockApi(full(auditorMe, { [SOD]: fail(500, 'server_error', 'The SoD report failed') }))
    renderApp('/audit/access?entity=MCUK')
    expect(await screen.findByText('Could not load the segregation-of-duties report')).toBeInTheDocument()
    expect(await screen.findByTestId('approval-band-1')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Retry' })).toHaveLength(1)
  })

  it('is restricted without access.read and requests nothing', async () => {
    const server = mockApi(routes(nobodyMe))
    renderApp('/audit/access?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('access.read')
    expect(server.calls.filter((call) => call.includes('/access') || call.includes('approval-matrix'))).toEqual([])
  })

  it('has no serious axe violation and no label-in-name problem', async () => {
    mockApi(full())
    const view = renderApp('/audit/access?entity=MCUK')
    await screen.findByTestId('approval-band-2')
    await screen.findByTestId('sod-conflict-owen.price-SOD2')
    const results = await axe.run(view.container, AXE_OPTIONS)
    expect(results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')).toEqual([])
    expect(await labelInNameProblems(view.container)).toEqual([])
  })
})
