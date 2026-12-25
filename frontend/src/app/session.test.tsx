import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { groupFinanceDirector } from '../test/fixtures'
import { defaultRoutes, fail, mockApi, ok } from '../test/mockApi'
import { renderApp } from '../test/renderApp'

describe('session', () => {
  it('sends an unauthenticated visitor to /login with the intended URL preserved', async () => {
    mockApi({ ...defaultRoutes(), 'GET /auth/me': fail(401, 'not_authenticated', 'Sign in required.') })
    renderApp('/admin/roles?entity=MIEG')

    expect(await screen.findByRole('heading', { level: 1, name: /Sign in/ })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/login?next=%2Fadmin%2Froles%3Fentity%3DMIEG'))
  })

  it('redirects to /login when any request returns 401 mid-session', async () => {
    mockApi({ ...defaultRoutes(), 'GET /roles': fail(401, 'not_authenticated', 'Your session has expired.') })
    renderApp('/admin/roles?entity=MCUK')

    expect(await screen.findByRole('heading', { level: 1, name: /Sign in/ })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/login?next=%2Fadmin%2Froles%3Fentity%3DMCUK'))
  })

  it('shows a retryable error, not the login page, when the session check itself fails', async () => {
    let attempts = 0
    mockApi({
      ...defaultRoutes(),
      'GET /companies/1/cost-centres': ok([]),
      'GET /auth/me': () => (++attempts === 1 ? fail(503, 'unavailable', 'The service is starting.') : ok(groupFinanceDirector)),
    })
    const user = userEvent.setup()
    renderApp('/')

    expect(await screen.findByRole('alert')).toHaveTextContent('The service is starting.')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Finance Home' })).toBeInTheDocument()
    expect(attempts).toBe(2)
  })

  it('sign out really calls POST /auth/logout and returns to /login', async () => {
    const server = mockApi({
      ...defaultRoutes(),
      'GET /companies/1/cost-centres': ok([]),
      'GET /companies/2/cost-centres': ok([]),
      'POST /auth/logout': { status: 204 },
    })
    const user = userEvent.setup()
    renderApp('/?entity=MCUK')

    await screen.findByRole('combobox', { name: 'Entity' })
    await user.click(screen.getByRole('button', { name: 'Sign out' }))

    expect(await screen.findByRole('heading', { level: 1, name: /Sign in/ })).toBeInTheDocument()
    expect(server.calls).toContain('POST /auth/logout')
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(/^\/login$/))
  })

  it('shows the signed-in name, role and the synthetic-data label in the top bar', async () => {
    mockApi({ ...defaultRoutes(), 'GET /companies/1/cost-centres': ok([]) })
    renderApp('/?entity=MCUK')

    const banner = await screen.findByRole('banner')
    expect(banner).toHaveTextContent('Synthetic demonstration data')
    expect(banner).toHaveTextContent('Helen Carter')
    expect(banner).toHaveTextContent('Group Finance Director')
  })
})
