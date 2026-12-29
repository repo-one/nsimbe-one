import type {
  BudgetOptionPage,
  Drill,
  DrillRequest,
  Pack,
  PackCommentInput,
  PackCreateInput,
  PackPage,
  ProjectProfitability,
  Statement,
  TrialBalance,
} from '../types/reporting'
import { query, request } from './api'

const post = <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body })
/** A boolean option is sent only when it is on: the server's default is off. */
const flag = (value: boolean | undefined): 'true' | undefined => (value ? 'true' : undefined)

export interface RangeParams {
  date_from: string
  date_to: string
}

/** Day 8 endpoints: statements, drill-down, project profitability, exports and the management accounts pack. */
export const reportsApi = {
  trialBalance: (companyId: number, range: RangeParams & { include_zero?: boolean }, signal?: AbortSignal) =>
    request<TrialBalance>(`/reports/trial-balance${query({ company_id: companyId, date_from: range.date_from, date_to: range.date_to, include_zero: flag(range.include_zero) })}`, { signal }),
  profitAndLoss: (companyId: number, range: RangeParams & { budget_id?: number; show_zero?: boolean }, signal?: AbortSignal) =>
    request<Statement>(`/reports/profit-and-loss${query({ company_id: companyId, date_from: range.date_from, date_to: range.date_to, budget_id: range.budget_id, show_zero: flag(range.show_zero) })}`, { signal }),
  balanceSheet: (companyId: number, params: { as_at: string; compare?: boolean; show_zero?: boolean }, signal?: AbortSignal) =>
    request<Statement>(`/reports/balance-sheet${query({ company_id: companyId, as_at: params.as_at, compare: flag(params.compare), show_zero: flag(params.show_zero) })}`, { signal }),
  cashFlow: (companyId: number, range: RangeParams & { show_zero?: boolean }, signal?: AbortSignal) =>
    request<Statement>(`/reports/cash-flow${query({ company_id: companyId, date_from: range.date_from, date_to: range.date_to, show_zero: flag(range.show_zero) })}`, { signal }),
  /** A statement line's drill-down; with `include_entries` and `account_id` it also lists that account's ledger entries. */
  drill: (companyId: number, input: DrillRequest, signal?: AbortSignal) =>
    request<Drill>(
      `/reports/drill${query({
        company_id: companyId,
        statement: input.statement,
        line: input.line,
        date_from: input.date_from ?? undefined,
        date_to: input.statement === 'bs' ? undefined : input.date_to,
        as_at: input.as_at ?? (input.statement === 'bs' ? input.date_to : undefined),
        column: input.column && input.column !== 'amount' ? input.column : undefined,
        include_entries: flag(input.include_entries),
        account_id: input.account_id,
      })}`,
      { signal },
    ),
  projectProfitability: (companyId: number, asAt: string, signal?: AbortSignal) =>
    request<ProjectProfitability>(`/reports/project-profitability${query({ company_id: companyId, as_at: asAt })}`, { signal }),

  /** Budgets of a financial year, for the P&L budget picker and pack creation (needs budgets.read). */
  budgets: (companyId: number, fiscalYear: number, signal?: AbortSignal) =>
    request<BudgetOptionPage>(`/budgets${query({ company_id: companyId, fiscal_year: fiscalYear })}`, { signal }),

  // Management accounts
  packs: (companyId: number, signal?: AbortSignal) => request<PackPage>(`/management-accounts${query({ company_id: companyId })}`, { signal }),
  createPack: (input: PackCreateInput) => post<Pack>('/management-accounts', input),
  pack: (id: number, signal?: AbortSignal) => request<Pack>(`/management-accounts/${id}`, { signal }),
  saveComments: (id: number, comments: PackCommentInput[]) => request<Pack>(`/management-accounts/${id}/comments`, { method: 'PUT', body: { comments } }),
  submitPack: (id: number) => post<Pack>(`/management-accounts/${id}/submit`),
  issuePack: (id: number) => post<Pack>(`/management-accounts/${id}/issue`),
  returnPack: (id: number, reason: string) => post<Pack>(`/management-accounts/${id}/return`, { reason }),
}

export type ExportKind = 'trial-balance' | 'profit-and-loss' | 'balance-sheet' | 'cash-flow' | 'budget-variance' | 'project-profitability'

/**
 * The CSV export of a report: a plain link (the cookie session carries the sign-in and the server answers with an attachment).
 * `params` are exactly the ones the screen was loaded with, so the file is the same engine call as the figures on screen.
 */
export function exportUrl(kind: ExportKind, companyId: number, params: Record<string, string | number | boolean | undefined>): string {
  const cleaned: Record<string, string | number | undefined> = { company_id: companyId, format: 'csv' }
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === false) continue
    cleaned[key] = value === true ? 'true' : value
  }
  return `/api/v1/reports/${kind}/export${query(cleaned)}`
}

/** The management accounts pack as a ZIP of CSVs. */
export function packExportUrl(id: number): string {
  return `/api/v1/management-accounts/${id}/export?format=zip`
}
