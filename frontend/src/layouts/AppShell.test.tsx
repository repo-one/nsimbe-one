import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { costCentres, departments, projectManager } from '../test/fixtures'
import { defaultRoutes, mockApi, ok } from '../test/mockApi'
import { renderApp } from '../test/renderApp'

const shellRoutes = () => ({
  ...defaultRoutes(),
  'GET /companies/1/cost-centres': ok(costCentres),
  'GET /companies/2/cost-centres': ok([]),
})

describe('entity selector', () => {
  it('lists the three entities and adds Group only for callers with group scope', async () => {
    mockApi(shellRoutes())
    renderApp('/?entity=MCUK')

    const select = await screen.findByRole('combobox', { name: 'Entity' })
    const options = within(select).getAllByRole('option').map((option) => option.textContent)
    expect(options).toEqual([
      'MCUK - Marrenby UK (GBP)',
      'MIEG - Marrenby Europe (EUR)',
      'MPME - Marrenby Middle East (AED)',
      'Group - all entities',
    ])
    expect(select).toHaveValue('MCUK')
  })

  it('omits Group when the caller has no group scope', async () => {
    mockApi({ ...defaultRoutes(projectManager), 'GET /companies/1/cost-centres': ok(costCentres) })
    renderApp('/?entity=MCUK')

    const select = await screen.findByRole('combobox', { name: 'Entity' })
    expect(within(select).queryByRole('option', { name: /Group/ })).not.toBeInTheDocument()
    expect(within(select).getAllByRole('option')).toHaveLength(1)
  })

  it('writes the choice to ?entity= and localStorage, and loads that entity', async () => {
    const server = mockApi(shellRoutes())
    const user = userEvent.setup()
    renderApp('/?entity=MCUK')

    await user.selectOptions(await screen.findByRole('combobox', { name: 'Entity' }), 'MIEG')

    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/?entity=MIEG'))
    expect(window.localStorage.getItem('nsimbe.entity')).toBe('MIEG')
    expect(await screen.findByRole('region', { name: 'MIEG entity details' })).toBeInTheDocument()
    expect(server.calls).toContain('GET /companies/2/cost-centres')
  })

  it('carries the entity across navigation to Administration', async () => {
    mockApi({ ...shellRoutes(), 'GET /users': ok([]) })
    const user = userEvent.setup()
    renderApp('/?entity=MIEG')

    await screen.findByRole('combobox', { name: 'Entity' })
    await user.click(screen.getByRole('link', { name: 'Administration' }))

    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/admin/users?entity=MIEG'))
    expect(screen.getByRole('combobox', { name: 'Entity' })).toHaveValue('MIEG')
  })

  it('reopens the last entity from localStorage when the URL has none', async () => {
    window.localStorage.setItem('nsimbe.entity', 'MPME')
    mockApi({ ...shellRoutes(), 'GET /companies/3/cost-centres': ok([]) })
    renderApp('/')

    expect(await screen.findByRole('region', { name: 'MPME entity details' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/?entity=MPME'))
  })

  it('falls back to the first accessible entity with a visible notice when the URL entity is invalid', async () => {
    mockApi(shellRoutes())
    renderApp('/?entity=ZZZZ')

    expect(await screen.findByRole('region', { name: 'MCUK entity details' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Entity' })).toHaveValue('MCUK')
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/?entity=MCUK'))
    expect(await screen.findByText(/"ZZZZ" is not an entity you can open. Showing MCUK instead./)).toBeInTheDocument()
  })
})

describe('navigation', () => {
  it('lists all 14 destinations; Finance Home, General Ledger, Accounts Payable, Accounts Receivable, Banking and Reconciliation, FX and Treasury, Project Finance, Payroll, Expenses, Procurement, Reporting, FP&A and Administration are links', async () => {
    mockApi(shellRoutes())
    renderApp('/?entity=MCUK')

    await screen.findByRole('combobox', { name: 'Entity' })
    const nav = screen.getAllByRole('navigation', { name: 'Main navigation' })[0] as HTMLElement
    expect(within(nav).getByRole('link', { name: 'Finance Home' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: 'Administration' })).toBeInTheDocument()

    expect(within(nav).getByRole('link', { name: 'Project Finance' })).toHaveAttribute('href', '/projects?entity=MCUK')
    expect(within(nav).getByRole('link', { name: 'Payroll' })).toHaveAttribute('href', '/payroll?entity=MCUK')
    expect(within(nav).getByRole('link', { name: 'Expenses' })).toHaveAttribute('href', '/expenses/claims?entity=MCUK')
    expect(within(nav).getByRole('link', { name: 'Reporting' })).toHaveAttribute('href', '/reports?entity=MCUK')
    expect(within(nav).getByRole('link', { name: 'FP&A' })).toHaveAttribute('href', '/fpa/budgets?entity=MCUK')
    const disabled = [
      'Audit and Controls',
    ]
    for (const label of disabled) {
      expect(within(nav).queryByRole('link', { name: label })).not.toBeInTheDocument()
      const item = within(nav).getByText(label)
      expect(item).toHaveAttribute('aria-disabled', 'true')
      expect(item).toHaveTextContent('Not built yet')
      expect(item).not.toHaveAttribute('tabindex')
    }
    expect(within(nav).getAllByText('Not built yet')).toHaveLength(1)
    expect(within(nav).getAllByRole('link')).toHaveLength(13)
    expect(within(nav).getByRole('link', { name: 'FX and Treasury' })).toHaveAttribute('href', '/treasury/cash?entity=MCUK')
  })

  it('has a skip link, one main landmark and one h1', async () => {
    mockApi(shellRoutes())
    renderApp('/?entity=MCUK')

    await screen.findByRole('heading', { level: 1, name: 'Finance Home' })
    expect(screen.getByRole('link', { name: 'Skip to main content' })).toHaveAttribute('href', '#main')
    expect(screen.getAllByRole('main')).toHaveLength(1)
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
  })
})

describe('mobile navigation drawer', () => {
  it('opens as a modal dialog, traps focus, closes on Escape and returns focus to the menu button', async () => {
    mockApi(shellRoutes())
    const user = userEvent.setup()
    renderApp('/?entity=MCUK')

    await screen.findByRole('combobox', { name: 'Entity' })
    const menu = screen.getByRole('button', { name: 'Menu' })
    await user.click(menu)

    const dialog = screen.getByRole('dialog', { name: 'Main navigation' })
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    const close = within(dialog).getByRole('button', { name: 'Close menu' })
    expect(close).toHaveFocus()
    expect(within(dialog).getAllByText('Not built yet')).toHaveLength(1)

    // Shift+Tab from the first control wraps to the last (Sign out); Tab wraps back.
    await user.tab({ shift: true })
    expect(within(dialog).getByRole('button', { name: 'Sign out' })).toHaveFocus()
    await user.tab()
    expect(close).toHaveFocus()

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(menu).toHaveFocus()
  })

  it('closes after a destination is chosen', async () => {
    mockApi({ ...shellRoutes(), 'GET /users': ok([]) })
    const user = userEvent.setup()
    renderApp('/?entity=MCUK')

    await screen.findByRole('combobox', { name: 'Entity' })
    await user.click(screen.getByRole('button', { name: 'Menu' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('link', { name: 'Administration' }))

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/admin/users?entity=MCUK'))
  })
})

describe('administration organisation page', () => {
  it('shows department reporting lines with cost centres per entity', async () => {
    mockApi({ ...shellRoutes(), 'GET /departments': ok(departments) })
    renderApp('/admin/organisation?entity=GROUP')

    const table = await screen.findByRole('table', { name: /Department reporting lines/ })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(4)
    expect(rows[0]).toHaveTextContent('EXE')
    expect(rows[0]).toHaveTextContent('Top of structure')
    expect(rows[1]).toHaveTextContent('FIN')
    expect(rows[1]).toHaveTextContent('Executive Management')
    expect(rows[1]).toHaveTextContent('MCUK (1)')
    expect(rows[1]).toHaveTextContent('MIEG (1)')
    expect(rows[1]).toHaveTextContent('MIEG-FIN-100')
    expect(rows[2]).toHaveTextContent('FCT')
    expect(rows[2]).toHaveTextContent('Finance')
    await waitFor(() => expect(screen.getByTestId('live-region')).toHaveTextContent('4 departments loaded'))
  })

  it('asks only for the selected entity when one is chosen', async () => {
    const server = mockApi({ ...shellRoutes(), 'GET /departments?company_id=2': ok([]) })
    renderApp('/admin/organisation?entity=MIEG')

    expect(await screen.findByText('No departments are defined')).toBeInTheDocument()
    expect(server.calls).toContain('GET /departments?company_id=2')
  })
})
