import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { companies, currencies, makePeriod, makePeriods, makeUsers, projectManager, roles } from '../../test/fixtures'
import { defaultRoutes, mockApi, ok } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'

describe('Administration: users', () => {
  it('shows the restricted state, and makes no users request, without users.read', async () => {
    const server = mockApi({ ...defaultRoutes(projectManager), 'GET /departments?company_id=1': ok([]) })
    renderApp('/admin/users?entity=MCUK')

    expect(await screen.findByRole('heading', { level: 1, name: 'Users' })).toBeInTheDocument()
    expect(screen.getByText('Access to user accounts is restricted')).toBeInTheDocument()
    expect(screen.getByText('users.read')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(server.calls).not.toContain('GET /users')
  })

  it('marks Users and Roles as restricted in the section navigation without the permissions', async () => {
    mockApi(defaultRoutes(projectManager))
    renderApp('/admin/calendar?entity=MCUK')

    const sections = await screen.findByRole('navigation', { name: 'Administration sections' })
    expect(within(sections).getByRole('link', { name: /Users/ })).toHaveTextContent('Restricted')
    expect(within(sections).getByRole('link', { name: /Roles/ })).toHaveTextContent('Restricted')
    expect(within(sections).getByRole('link', { name: /Organisation/ })).not.toHaveTextContent('Restricted')
  })

  it('opens Administration on Organisation when the caller cannot read users', async () => {
    mockApi({ ...defaultRoutes(projectManager), 'GET /departments?company_id=1': ok([]) })
    renderApp('/admin?entity=MCUK')

    expect(await screen.findByRole('heading', { level: 1, name: 'Organisation' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/admin/organisation?entity=MCUK'))
  })

  it('renders real users, 25 per page, with search and filters', async () => {
    mockApi({ ...defaultRoutes(), 'GET /users': ok(makeUsers(30)) })
    const user = userEvent.setup()
    renderApp('/admin/users?entity=MCUK')

    const table = await screen.findByRole('table', { name: /User accounts/ })
    expect(within(table).getAllByRole('row')).toHaveLength(26)
    expect(screen.getByText('Showing 1 to 25 of 30 users')).toBeInTheDocument()
    expect(within(table).getByText('Test User 01')).toBeInTheDocument()
    expect(within(table).getByText('Never signed in')).toBeInTheDocument()
    expect(within(table).queryByText('Test User 30')).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('live-region')).toHaveTextContent('30 users loaded'))
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()

    await user.click(screen.getByRole('button', { name: 'Next page' }))
    expect(screen.getByText('Showing 26 to 30 of 30 users')).toBeInTheDocument()
    expect(within(table).getByText('Test User 30')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()

    await user.selectOptions(within(screen.getByRole('main')).getByLabelText('Entity'), 'MIEG')
    expect(screen.getByText('Showing 1 to 10 of 10 users (30 in total)')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Role'), 'Project Accountant')
    expect(screen.getByText(/of 5 users/)).toBeInTheDocument()

    await user.type(screen.getByLabelText('Search users'), 'no-such-person')
    expect(screen.getByText('No users match these filters')).toBeInTheDocument()
  })

  it('sorts by last sign in with aria-sort', async () => {
    mockApi({ ...defaultRoutes(), 'GET /users': ok(makeUsers(5)) })
    const user = userEvent.setup()
    renderApp('/admin/users?entity=MCUK')

    const table = await screen.findByRole('table', { name: /User accounts/ })
    await user.click(within(table).getByRole('button', { name: 'Last sign in' }))
    expect(within(table).getByRole('columnheader', { name: 'Last sign in' })).toHaveAttribute('aria-sort', 'ascending')
    expect(within(table).getAllByRole('row')[1]).toHaveTextContent('Test User 01')
  })
})

describe('Administration: roles', () => {
  it('lists roles with permissions, user counts and group-scope status', async () => {
    mockApi({ ...defaultRoutes(), 'GET /roles': ok(roles) })
    renderApp('/admin/roles?entity=MCUK')

    const table = await screen.findByRole('table', { name: /Roles, their permissions/ })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows[0]).toHaveTextContent('Group Finance Director')
    expect(rows[0]).toHaveTextContent('users.read')
    expect(rows[0]).toHaveTextContent('Allowed')
    expect(rows[1]).toHaveTextContent('Employee')
    expect(rows[1]).toHaveTextContent('6')
    expect(rows[1]).toHaveTextContent('Not allowed')
  })

  it('shows the restricted state without roles.read', async () => {
    mockApi(defaultRoutes(projectManager))
    renderApp('/admin/roles?entity=MCUK')

    expect(await screen.findByText('Access to roles is restricted')).toBeInTheDocument()
  })
})

describe('Administration: calendar and currencies', () => {
  it('derives the fiscal years from the periods returned and switches between them', async () => {
    const all = [2025, 2026, 2027].flatMap((year) => makePeriods(1, year))
    const server = mockApi({ ...defaultRoutes(), 'GET /financial-periods?company_id=1': ok(all), 'GET /currencies': ok(currencies) })
    const user = userEvent.setup()
    renderApp('/admin/calendar?entity=MCUK')

    expect(await screen.findByRole('radio', { name: 'FY2026/27' })).toBeChecked()
    expect(screen.getAllByRole('radio').map((radio) => radio.getAttribute('value'))).toEqual(['2025', '2026', '2027'])
    expect(await screen.findByRole('table', { name: 'MCUK financial periods, FY2026/27' })).toBeInTheDocument()

    await user.click(screen.getByRole('radio', { name: 'FY2025/26' }))

    const table = await screen.findByRole('table', { name: 'MCUK financial periods, FY2025/26' })
    expect(within(table).getAllByText('Closed')).toHaveLength(12)
    expect(server.count('GET /financial-periods?company_id=1')).toBe(1)
  })

  it('offers whatever fiscal years the API holds, not a fixed list', async () => {
    const odd = [...makePeriods(1, 2028).slice(0, 4), ...makePeriods(1, 2029).slice(0, 4)]
    mockApi({ ...defaultRoutes(), 'GET /financial-periods?company_id=1': ok(odd), 'GET /currencies': ok(currencies) })
    renderApp('/admin/calendar?entity=MCUK')

    await screen.findByRole('radio', { name: 'FY2028/29' })
    expect(screen.getAllByRole('radio').map((radio) => radio.getAttribute('value'))).toEqual(['2028', '2029'])
    expect(screen.queryByRole('radio', { name: 'FY2026/27' })).not.toBeInTheDocument()
    expect(await screen.findByRole('table', { name: 'MCUK financial periods, FY2028/29' })).toBeInTheDocument()
  })

  it('labels a January-start company as a calendar year (FY2026), from its own start month', async () => {
    const calendarCompany = { ...companies[0]!, fiscal_year_start_month: 1, current_period: makePeriod(1, 2026, 11, 1) }
    const all = [2025, 2026].flatMap((year) => makePeriods(1, year, 1))
    mockApi({
      ...defaultRoutes(),
      'GET /companies': ok([calendarCompany, ...companies.slice(1)]),
      'GET /financial-periods?company_id=1': ok(all),
      'GET /currencies': ok(currencies),
    })
    renderApp('/admin/calendar?entity=MCUK')

    expect(await screen.findByRole('radio', { name: 'FY2026' })).toBeChecked()
    expect(screen.getByRole('radio', { name: 'FY2025' })).toBeInTheDocument()
    const table = await screen.findByRole('table', { name: 'MCUK financial periods, FY2026' })
    expect(within(table).getByText('Jan 2026')).toBeInTheDocument()
  })

  it('lists currencies with minor units', async () => {
    mockApi({ ...defaultRoutes(), 'GET /currencies': ok(currencies) })
    renderApp('/admin/calendar?entity=MCUK')

    const table = await screen.findByRole('table', { name: /Currencies and their minor units/ })
    expect(within(table).getAllByRole('row')).toHaveLength(5)
    expect(within(table).getByText('UAE dirham')).toBeInTheDocument()
    expect(within(table).getAllByText('2')).toHaveLength(4)
  })

  it('asks for a single entity in the group view instead of guessing one', async () => {
    mockApi({ ...defaultRoutes(), 'GET /currencies': ok(currencies) })
    renderApp('/admin/calendar?entity=GROUP')

    expect(await screen.findByText('Choose one entity to see its financial periods')).toBeInTheDocument()
    expect(await screen.findByRole('table', { name: /Currencies and their minor units/ })).toBeInTheDocument()
  })
})
