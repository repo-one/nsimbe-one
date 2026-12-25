import type {
  Company,
  CostCentre,
  Currency,
  Department,
  FinancialPeriod,
  Me,
  Role,
  UserSummary,
} from '../types/api'

const BASE = '/api/v1'

/** One FastAPI 422 validation entry: where it happened (`loc`, without the leading "body") and what is wrong. */
export interface ValidationIssue {
  loc: (string | number)[]
  message: string
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  /** The raw `detail` object of the error envelope (e.g. reasons, imbalance_minor, journal), when there was one. */
  readonly detail: Record<string, unknown> | null
  /** Per-field problems of a 422 request-validation error (empty for every other error). */
  readonly issues: ValidationIssue[]

  constructor(
    status: number,
    code: string,
    message: string,
    detail: Record<string, unknown> | null = null,
    issues: ValidationIssue[] = [],
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.detail = detail
    this.issues = issues
  }
}

type UnauthorizedHandler = () => void
let unauthorizedHandler: UnauthorizedHandler | null = null

/** The session provider registers here so any 401 returns the user to /login. */
export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT'
  body?: unknown
  signal?: AbortSignal
  /** Login must show "invalid credentials" inline rather than redirect. */
  skipUnauthorizedHandler?: boolean
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function issuesOf(payload: unknown): ValidationIssue[] {
  if (!isRecord(payload) || !Array.isArray(payload.detail)) return []
  const issues: ValidationIssue[] = []
  for (const entry of payload.detail as unknown[]) {
    if (!isRecord(entry) || !Array.isArray(entry.loc) || typeof entry.msg !== 'string') continue
    const loc = (entry.loc as unknown[]).filter((part): part is string | number => typeof part === 'string' || typeof part === 'number')
    issues.push({ loc: loc[0] === 'body' ? loc.slice(1) : loc, message: entry.msg })
  }
  return issues
}

async function toApiError(response: Response): Promise<ApiError> {
  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    payload = undefined
  }
  if (isRecord(payload) && isRecord(payload.detail)) {
    const { code, message } = payload.detail
    if (typeof code === 'string' && typeof message === 'string') {
      return new ApiError(response.status, code, message, payload.detail)
    }
  }
  if (response.status === 422) {
    return new ApiError(422, 'validation_error', 'The request was not valid. Check the values and try again.', null, issuesOf(payload))
  }
  return new ApiError(
    response.status,
    `http_${response.status}`,
    `The server could not complete the request (status ${response.status}).`,
  )
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, signal, skipUnauthorizedHandler = false } = options
  let response: Response
  try {
    response = await fetch(`${BASE}${path}`, {
      method,
      credentials: 'same-origin',
      headers: {
        Accept: 'application/json',
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(0, 'network_error', 'Could not reach the server. Check your connection and try again.')
  }
  if (!response.ok) {
    const error = await toApiError(response)
    if (response.status === 401 && !skipUnauthorizedHandler) unauthorizedHandler?.()
    throw error
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export const api = {
  login: (username: string, password: string) =>
    request<Me>('/auth/login', { method: 'POST', body: { username, password }, skipUnauthorizedHandler: true }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  me: (signal?: AbortSignal) => request<Me>('/auth/me', { signal }),
  companies: (signal?: AbortSignal) => request<Company[]>('/companies', { signal }),
  costCentres: (companyId: number, signal?: AbortSignal) =>
    request<CostCentre[]>(`/companies/${companyId}/cost-centres`, { signal }),
  departments: (companyId?: number, signal?: AbortSignal) =>
    request<Department[]>(`/departments${query({ company_id: companyId })}`, { signal }),
  financialPeriods: (companyId: number, fiscalYear: number | undefined, signal?: AbortSignal) =>
    request<FinancialPeriod[]>(`/financial-periods${query({ company_id: companyId, fiscal_year: fiscalYear })}`, {
      signal,
    }),
  currencies: (signal?: AbortSignal) => request<Currency[]>('/currencies', { signal }),
  users: (signal?: AbortSignal) => request<UserSummary[]>('/users', { signal }),
  roles: (signal?: AbortSignal) => request<Role[]>('/roles', { signal }),
}
