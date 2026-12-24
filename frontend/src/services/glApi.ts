import type { CostCentre, FinancialPeriod } from '../types/api'
import type {
  Account,
  AccountLedger,
  Journal,
  JournalInput,
  JournalRejection,
  JournalStatus,
  JournalSummary,
  ProjectRef,
  RejectionReason,
  TrialBalance,
} from '../types/gl'
import { ApiError, api, query, request } from './api'

/** Day 2 General Ledger endpoints (docs/architecture/day-02-plan.md "API contract"). */
export const glApi = {
  accounts: (includeInactive = false, signal?: AbortSignal) =>
    request<Account[]>(`/accounts${query({ include_inactive: includeInactive ? 'true' : undefined })}`, { signal }),
  projects: (companyId: number, signal?: AbortSignal) =>
    request<ProjectRef[]>(`/projects${query({ company_id: companyId })}`, { signal }),
  costCentres: (companyId: number, signal?: AbortSignal) => api.costCentres(companyId, signal) as Promise<CostCentre[]>,
  periods: (companyId: number, signal?: AbortSignal) =>
    api.financialPeriods(companyId, undefined, signal) as Promise<FinancialPeriod[]>,
  journals: (companyId: number, status?: JournalStatus, signal?: AbortSignal) =>
    request<JournalSummary[]>(`/journals${query({ company_id: companyId, status })}`, { signal }),
  journal: (id: number, signal?: AbortSignal) => request<Journal>(`/journals/${id}`, { signal }),
  createJournal: (input: JournalInput) => request<Journal>('/journals', { method: 'POST', body: input }),
  updateJournal: (id: number, input: JournalInput) => request<Journal>(`/journals/${id}`, { method: 'PUT', body: input }),
  submit: (id: number) => request<Journal>(`/journals/${id}/submit`, { method: 'POST' }),
  approve: (id: number) => request<Journal>(`/journals/${id}/approve`, { method: 'POST' }),
  reject: (id: number, reason: string) => request<Journal>(`/journals/${id}/reject`, { method: 'POST', body: { reason } }),
  post: (id: number) => request<Journal>(`/journals/${id}/post`, { method: 'POST' }),
  reverse: (id: number, glDate: string, reason: string) =>
    request<Journal>(`/journals/${id}/reverse`, { method: 'POST', body: { gl_date: glDate, reason } }),
  ledger: (companyId: number, accountCode: string, dateFrom?: string, dateTo?: string, signal?: AbortSignal) =>
    request<AccountLedger>(
      `/ledger${query({ company_id: companyId, account_code: accountCode, date_from: dateFrom, date_to: dateTo })}`,
      { signal },
    ),
  trialBalance: (companyId: number, asAt?: string, includeZero = false, signal?: AbortSignal) =>
    request<TrialBalance>(
      `/trial-balance${query({ company_id: companyId, as_at: asAt, include_zero: includeZero ? 'true' : undefined })}`,
      { signal },
    ),
}

function isReason(value: unknown): value is RejectionReason {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as RejectionReason).code === 'string' &&
    typeof (value as RejectionReason).message === 'string'
  )
}

/** Reasons carried by any error detail (e.g. a 422 on reverse), or an empty list. */
export function reasonsFromError(error: unknown): RejectionReason[] {
  if (!(error instanceof ApiError) || !error.detail || !Array.isArray(error.detail.reasons)) return []
  return error.detail.reasons.filter(isReason)
}

/**
 * The structured 422 `journal_rejected` detail (reasons, imbalance_minor, journal), or null when the
 * error is anything else. The server has already recorded the rejection when this is returned.
 */
export function asJournalRejection(error: unknown): JournalRejection | null {
  if (!(error instanceof ApiError) || error.status !== 422 || error.code !== 'journal_rejected' || !error.detail) return null
  const { reasons, imbalance_minor: imbalance, journal } = error.detail
  return {
    message: error.message,
    reasons: Array.isArray(reasons) ? reasons.filter(isReason) : [],
    imbalance_minor: typeof imbalance === 'number' ? imbalance : 0,
    journal: typeof journal === 'object' && journal !== null ? (journal as Journal) : null,
  }
}
