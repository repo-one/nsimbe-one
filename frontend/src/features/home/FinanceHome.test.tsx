import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { companies, costCentres, makePeriods, projectManager } from '../../test/fixtures'
import { defaultRoutes, fail, mockApi, ok } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'

const homeRoutes = () => ({ ...defaultRoutes(), 'GET /companies/1/cost-centres': ok(costCentres) })

function dataRows(table: HTMLElement): string[] {
  return within(table)
    .getAllByRole('row')
    .slice(1)
    .map((row) => row.textContent ?? '')
}

describe('Finance Home, entity view', () => {
  it('renders the entity header, current period and period calendar from the API', async () => {
    const server = mockApi(homeRoutes())
    renderApp('/?entity=MCUK')

    expect(await screen.findByRole('heading', { level: 1, name: 'Finance Home' })).toBeInTheDocument()
    const details = await screen.findByRole('region', { name: 'MCUK entity details' })
    expect(within(details).getByText('Marrenby Construction UK Ltd')).toBeInTheDocument()
    expect(within(details).getByText('Registration number (synthetic)')).toBeInTheDocument()
    expect(within(details).getByText('SYN-GB-0481516')).toBeInTheDocument()
    expect(within(details).getByText('United Kingdom')).toBeInTheDocument()
    expect(within(details).getByText(/GBP - Pound sterling/)).toBeInTheDocument()
    expect(within(details).getByText('Europe/London')).toBeInTheDocument()

    const current = screen.getByRole('region', { name: 'Current period' })
    expect(within(current).getByText('Nov 2026')).toBeInTheDocument()
    expect(within(current).getByText('Open')).toBeInTheDocument()
    expect(within(current).getByText(/01 Nov 2026 to 30 Nov 2026/)).toBeInTheDocument()

    const calendar = await screen.findByRole('table', { name: 'MCUK financial periods, FY2026/27' })
    const rows = dataRows(calendar)
    expect(rows).toHaveLength(12)
    expect(rows[0]).toContain('Oct 2026')
    expect(rows[1]).toContain('Current period')
    expect(rows[1]).toContain('Open')
    expect(rows[11]).toContain('Sep 2027')
    expect(rows[11]).toContain('Future')

    const roles = screen.getByRole('region', { name: 'Your roles in MCUK' })
    expect(within(roles).getByText('Group Finance Director')).toBeInTheDocument()
    expect(server.calls).toContain('GET /financial-periods?company_id=1&fiscal_year=2026')
  })

  it('lists cost centres grouped by department with owners and a visible row count', async () => {
    mockApi(homeRoutes())
    renderApp('/?entity=MCUK')

    const table = await screen.findByRole('table', { name: 'MCUK cost centres with budget owner' })
    expect(within(table).getByText('MCUK-FIN-100')).toBeInTheDocument()
    expect(within(table).getByText('Daniel Whitfield')).toBeInTheDocument()
    expect(within(table).getByText('Group Finance Director')).toBeInTheDocument()
    expect(within(table).getByText('No owner assigned')).toBeInTheDocument()
    expect(within(table).getAllByRole('rowgroup').length).toBeGreaterThan(1)
    expect(within(table).getByRole('columnheader', { name: /Owner/ })).toBeInTheDocument()
    expect(screen.getByText('Showing 6 of 6 cost centres')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('live-region')).toHaveTextContent('6 cost centres loaded'))
  })

  it('searches cost centres by owner, code or name and reports the count', async () => {
    mockApi(homeRoutes())
    const user = userEvent.setup()
    renderApp('/?entity=MCUK')

    await screen.findByRole('table', { name: 'MCUK cost centres with budget owner' })
    await user.type(screen.getByLabelText('Search cost centres'), 'owen')

    expect(screen.getByText('Showing 2 of 6 cost centres')).toBeInTheDocument()
    const table = screen.getByRole('table', { name: 'MCUK cost centres with budget owner' })
    expect(within(table).getByText('MCUK-OPS-200')).toBeInTheDocument()
    expect(within(table).getByText('MCUK-PM-200')).toBeInTheDocument()
    expect(within(table).queryByText('MCUK-FIN-100')).not.toBeInTheDocument()

    await user.clear(screen.getByLabelText('Search cost centres'))
    await user.type(screen.getByLabelText('Search cost centres'), 'zzz-nothing')
    expect(screen.getByText('No cost centres match these filters')).toBeInTheDocument()
    expect(screen.getByText('Showing 0 of 6 cost centres')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(screen.getByText('Showing 6 of 6 cost centres')).toBeInTheDocument()
  })

  it('filters cost centres by department', async () => {
    mockApi(homeRoutes())
    const user = userEvent.setup()
    renderApp('/?entity=MCUK')

    await screen.findByRole('table', { name: 'MCUK cost centres with budget owner' })
    await user.selectOptions(screen.getByLabelText('Department'), 'Operations')

    expect(screen.getByText('Showing 2 of 6 cost centres')).toBeInTheDocument()
  })

  it('sorts ungrouped cost centres by name and exposes the direction with aria-sort', async () => {
    mockApi(homeRoutes())
    const user = userEvent.setup()
    renderApp('/?entity=MCUK')

    await screen.findByRole('table', { name: 'MCUK cost centres with budget owner' })
    await user.click(screen.getByLabelText('Group by department'))
    const table = screen.getByRole('table', { name: 'MCUK cost centres with budget owner' })
    expect(within(table).getByRole('columnheader', { name: 'Code' })).toHaveAttribute('aria-sort', 'ascending')

    await user.click(within(table).getByRole('button', { name: 'Name' }))
    expect(within(table).getByRole('columnheader', { name: 'Name' })).toHaveAttribute('aria-sort', 'ascending')
    expect(dataRows(table)[0]).toContain('Accounts Payable')

    await user.click(within(table).getByRole('button', { name: 'Name' }))
    expect(within(table).getByRole('columnheader', { name: 'Name' })).toHaveAttribute('aria-sort', 'descending')
    expect(dataRows(table)[0]).toContain('Project Management - Major Projects')

    await user.click(within(table).getByRole('button', { name: 'Department' }))
    expect(dataRows(table)[0]).toContain('MCUK-AP-100')
  })

  it('shows an empty state when the entity has no cost centres', async () => {
    mockApi({ ...defaultRoutes(), 'GET /companies/1/cost-centres': ok([]) })
    renderApp('/?entity=MCUK')

    expect(await screen.findByText('No cost centres are defined for this entity')).toBeInTheDocument()
  })

  it('shows an error with a Retry that really refetches', async () => {
    let calls = 0
    const server = mockApi({
      ...defaultRoutes(),
      'GET /companies/1/cost-centres': () => (++calls === 1 ? fail(500, 'internal_error', 'The ledger database is unavailable.') : ok(costCentres)),
    })
    const user = userEvent.setup()
    renderApp('/?entity=MCUK')

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Could not load cost centres')
    expect(alert).toHaveTextContent('The ledger database is unavailable.')
    expect(server.count('GET /companies/1/cost-centres')).toBe(1)

    await user.click(within(alert).getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('MCUK-FIN-100')).toBeInTheDocument()
    expect(server.count('GET /companies/1/cost-centres')).toBe(2)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows the restricted state, not an error, when the API answers 403', async () => {
    mockApi({ ...defaultRoutes(projectManager), 'GET /companies/1/cost-centres': fail(403, 'forbidden', 'No access.') })
    renderApp('/?entity=MCUK')

    expect(await screen.findByText('Access to cost centres is restricted')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})

describe('Finance Home, period count', () => {
  it('derives "of N" from the periods the API returns, not a constant', async () => {
    mockApi({
      ...homeRoutes(),
      'GET /financial-periods?company_id=1&fiscal_year=2026': ok([...makePeriods(1, 2026), { ...makePeriods(1, 2026)[11]!, id: 99, period_number: 13, name: 'Adj 2027' }]),
    })
    renderApp('/?entity=MCUK')

    const current = await screen.findByRole('region', { name: 'Current period' })
    await waitFor(() => expect(current).toHaveTextContent('FY2026/27, period 2 of 13'))
  })
})

describe('Finance Home, group view', () => {
  it('lists the three entities with their own currencies and no cross-currency totals', async () => {
    const server = mockApi(defaultRoutes())
    renderApp('/?entity=GROUP')

    const table = await screen.findByRole('table', { name: 'Entities in the group' })
    const rows = dataRows(table)
    expect(rows).toHaveLength(3)
    for (const [index, company] of companies.entries()) {
      expect(rows[index]).toContain(company.code)
      expect(rows[index]).toContain(company.legal_name)
      expect(rows[index]).toContain(company.country_name)
      expect(rows[index]).toContain(company.functional_currency.code)
      expect(rows[index]).toContain('Nov 2026')
      expect(rows[index]).toContain('2 in FY2026/27')
    }
    expect(screen.queryByText(/total/i)).not.toBeInTheDocument()
    expect(table.textContent).not.toMatch(/[£€$]/)
    expect(server.calls).toContain('GET /financial-periods?company_id=3&fiscal_year=2026')
  })

  it('links each entity row to that entity home', async () => {
    mockApi({ ...defaultRoutes(), 'GET /companies/2/cost-centres': ok([]) })
    const user = userEvent.setup()
    renderApp('/?entity=GROUP')

    await user.click(await screen.findByRole('link', { name: /MIEG/ }))

    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/?entity=MIEG'))
    expect(await screen.findByRole('region', { name: 'MIEG entity details' })).toBeInTheDocument()
    expect(screen.getByText('SYN-DE-0234235')).toBeInTheDocument()
  })

  it('is not offered to callers without group scope', async () => {
    mockApi({ ...defaultRoutes(projectManager), 'GET /companies/1/cost-centres': ok(costCentres) })
    renderApp('/?entity=GROUP')

    expect(await screen.findByRole('region', { name: 'MCUK entity details' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/?entity=MCUK'))
  })
})
