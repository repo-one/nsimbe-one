import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { groupFinanceDirector, roles } from '../../test/fixtures'
import { defaultRoutes, fail, mockApi, ok, type Reply } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'

const signedOut = fail(401, 'not_authenticated', 'Sign in required.')

describe('login', () => {
  it('signs in and goes to the page named in ?next=', async () => {
    const server = mockApi({
      ...defaultRoutes(),
      'GET /auth/me': signedOut,
      'POST /auth/login': ok(groupFinanceDirector),
      'GET /roles': ok(roles),
    })
    const user = userEvent.setup()
    renderApp('/login?next=%2Fadmin%2Froles%3Fentity%3DMIEG')

    await user.type(await screen.findByLabelText(/^Username/), 'helen.carter')
    await user.type(screen.getByLabelText(/^Password/), 'correct horse')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('heading', { level: 1, name: 'Roles' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/admin/roles?entity=MIEG'))
    expect(server.calls).toContain('POST /auth/login')
    expect(await screen.findByText('Self-service access')).toBeInTheDocument()
  })

  it('shows the API message inline, keeps the username and does not redirect on failure', async () => {
    const server = mockApi({
      ...defaultRoutes(),
      'GET /auth/me': signedOut,
      'POST /auth/login': fail(401, 'invalid_credentials', 'The username or password is not correct.'),
    })
    const user = userEvent.setup()
    renderApp('/login')

    await user.type(await screen.findByLabelText(/^Username/), 'helen.carter')
    await user.type(screen.getByLabelText(/^Password/), 'wrong')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('The username or password is not correct.')
    expect(screen.getByLabelText(/^Username/)).toHaveValue('helen.carter')
    expect(screen.getByLabelText(/^Password/)).toHaveValue('')
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/login'))
    expect(server.count('GET /auth/me')).toBe(1)
  })

  it('disables submit while pending and shows nothing successful before the API answers', async () => {
    let answer: (reply: Reply) => void = () => undefined
    mockApi({
      ...defaultRoutes(),
      'GET /auth/me': signedOut,
      'POST /auth/login': () => new Promise<Reply>((resolve) => (answer = resolve)),
    })
    const user = userEvent.setup()
    renderApp('/login')

    await user.type(await screen.findByLabelText(/^Username/), 'helen.carter')
    await user.type(screen.getByLabelText(/^Password/), 'pw')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(screen.getByRole('button', { name: 'Signing in' })).toBeDisabled()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/login'))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    answer(fail(401, 'invalid_credentials', 'The username or password is not correct.'))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled())
    expect(screen.getByRole('alert')).toHaveTextContent('not correct')
  })

  it('names the missing field instead of calling the API when a field is empty', async () => {
    const server = mockApi({ ...defaultRoutes(), 'GET /auth/me': signedOut })
    const user = userEvent.setup()
    renderApp('/login')

    await user.click(await screen.findByRole('button', { name: 'Sign in' }))

    expect(screen.getByText('Enter your username.')).toBeInTheDocument()
    expect(screen.getByLabelText(/^Username/)).toHaveAccessibleDescription('Enter your username.')
    expect(server.calls).not.toContain('POST /auth/login')
  })

  it('refuses an off-site ?next= and goes to Finance Home instead', async () => {
    mockApi({ ...defaultRoutes(), 'GET /auth/me': signedOut, 'POST /auth/login': ok(groupFinanceDirector) })
    const user = userEvent.setup()
    renderApp('/login?next=%2F%2Fevil.example')

    await user.type(await screen.findByLabelText(/^Username/), 'helen.carter')
    await user.type(screen.getByLabelText(/^Password/), 'pw')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('heading', { level: 1, name: 'Finance Home' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(/^\/\?entity=/))
  })
})
