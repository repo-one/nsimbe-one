import { vi } from 'vitest'
import { companies, groupFinanceDirector, makePeriods } from './fixtures'
import type { Me } from '../types/api'

export interface Reply {
  status?: number
  body?: unknown
}
export type Handler = Reply | ((request: { body: unknown }) => Reply | Promise<Reply>)

export interface MockApi {
  /** "METHOD /path?query" of every request made, in order. */
  calls: string[]
  /** Requests nobody mocked; a correct test leaves this empty. */
  unmatched: string[]
  count: (key: string) => number
}

export const ok = (body: unknown): Reply => ({ status: 200, body })
export const fail = (status: number, code: string, message: string): Reply => ({
  status,
  body: { detail: { code, message } },
})

/** Default responses for a signed-in Group Finance Director; tests override what they care about. */
export function defaultRoutes(me: Me = groupFinanceDirector): Record<string, Handler> {
  return {
    'GET /auth/me': ok(me),
    'GET /companies': ok(me.has_group_scope ? companies : companies.slice(0, 1)),
    // Finance Home shows the approvals panel; an empty queue unless a test says otherwise.
    ...Object.fromEntries(companies.map((company) => [`GET /approvals?company_id=${company.id}`, ok({ company_id: company.id, total: 0, items: [] })])),
    ...Object.fromEntries(
      companies.flatMap((company) =>
        [2025, 2026, 2027].map((year) => [
          `GET /financial-periods?company_id=${company.id}&fiscal_year=${year}`,
          ok(makePeriods(company.id, year)),
        ]),
      ),
    ),
  }
}

export function mockApi(routes: Record<string, Handler>): MockApi {
  const state: MockApi = {
    calls: [],
    unmatched: [],
    count: (key) => state.calls.filter((call) => call === key).length,
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      const path = String(input).replace(/^\/api\/v1/, '')
      const key = `${method} ${path}`
      state.calls.push(key)
      const handler = routes[key]
      if (!handler) {
        state.unmatched.push(key)
        throw new TypeError(`Unmocked request ${key}`)
      }
      const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined
      const reply = typeof handler === 'function' ? await handler({ body }) : handler
      const status = reply.status ?? 200
      return new Response(status === 204 ? null : JSON.stringify(reply.body ?? null), {
        status,
        headers: { 'Content-Type': 'application/json' },
      })
    }),
  )
  return state
}
