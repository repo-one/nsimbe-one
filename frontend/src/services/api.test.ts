import { describe, expect, it, vi } from 'vitest'
import { ApiError, api, setUnauthorizedHandler } from './api'
import { fail, mockApi, ok } from '../test/mockApi'
import { companies } from '../test/fixtures'

describe('api client', () => {
  it('parses the {detail:{code,message}} error shape into an ApiError', async () => {
    mockApi({ 'GET /companies/9/cost-centres': fail(404, 'not_found', 'Company not found.') })
    const error = await api.costCentres(9).catch((caught: unknown) => caught)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 404, code: 'not_found', message: 'Company not found.' })
  })

  it('falls back to a generic message when the body is not the contract shape', async () => {
    mockApi({ 'GET /roles': { status: 500, body: 'oops' } })
    await expect(api.roles()).rejects.toMatchObject({ status: 500, code: 'http_500' })
  })

  it('summarises FastAPI 422 validation errors without leaking the raw array', async () => {
    mockApi({ 'GET /users': { status: 422, body: { detail: [{ loc: ['query', 'company_id'], msg: 'bad', type: 'x' }] } } })
    await expect(api.users()).rejects.toMatchObject({ status: 422, code: 'validation_error' })
  })

  it('reports an unreachable server as a network_error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(api.currencies()).rejects.toMatchObject({ status: 0, code: 'network_error' })
  })

  it('sends same-origin credentials and a JSON body on login, and returns parsed data', async () => {
    const server = mockApi({ 'POST /auth/login': ok({ user: { username: 'jane.doe' } }) })
    const result = await api.login('jane.doe', 'pw')
    expect(result).toEqual({ user: { username: 'jane.doe' } })
    const fetchMock = vi.mocked(fetch)
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/v1/auth/login')
    expect(init).toMatchObject({ method: 'POST', credentials: 'same-origin', body: JSON.stringify({ username: 'jane.doe', password: 'pw' }) })
    expect(server.unmatched).toEqual([])
  })

  it('builds query strings for periods and the optional department filter', async () => {
    const server = mockApi({
      'GET /financial-periods?company_id=2&fiscal_year=2027': ok([]),
      'GET /departments': ok([]),
      'GET /departments?company_id=1': ok([]),
    })
    await api.financialPeriods(2, 2027)
    await api.departments()
    await api.departments(companies[0]?.id)
    expect(server.unmatched).toEqual([])
  })

  it('treats 204 as success with no body', async () => {
    mockApi({ 'POST /auth/logout': { status: 204 } })
    await expect(api.logout()).resolves.toBeUndefined()
  })

  it('calls the unauthorized handler on 401, except for login', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    mockApi({
      'GET /auth/me': fail(401, 'not_authenticated', 'Sign in required.'),
      'POST /auth/login': fail(401, 'invalid_credentials', 'Username or password is incorrect.'),
    })
    await expect(api.me()).rejects.toMatchObject({ code: 'not_authenticated' })
    expect(handler).toHaveBeenCalledTimes(1)
    await expect(api.login('a', 'b')).rejects.toMatchObject({ code: 'invalid_credentials' })
    expect(handler).toHaveBeenCalledTimes(1)
    setUnauthorizedHandler(null)
  })
})
