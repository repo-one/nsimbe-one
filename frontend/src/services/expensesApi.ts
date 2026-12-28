import type { Balances, Batch, BatchCreateInput, BatchPage, CategoryPage, Claim, ClaimCreateInput, ClaimStage, ClaimSummary, ClaimUpdateInput, Page } from '../types/workforce'
import { query, request } from './api'

const post = <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body })

export interface ClaimListParams {
  companyId: number
  /** Only the caller's own claims. */
  mine?: boolean
  status?: string
}

/** Day 7 expense endpoints: categories, claims, reimbursement batches and the 2240 balance reconciliation. */
export const expensesApi = {
  categories: (companyId: number, signal?: AbortSignal) => request<CategoryPage>(`/expense-categories${query({ company_id: companyId })}`, { signal }),

  claims: (params: ClaimListParams, signal?: AbortSignal) =>
    request<Page<ClaimSummary>>(`/expense-claims${query({ company_id: params.companyId, mine: params.mine ? 'true' : undefined, status: params.status || undefined })}`, { signal }),
  claim: (id: number, signal?: AbortSignal) => request<Claim>(`/expense-claims/${id}`, { signal }),
  createClaim: (input: ClaimCreateInput) => post<Claim>('/expense-claims', input),
  updateClaim: (id: number, input: ClaimUpdateInput) => request<Claim>(`/expense-claims/${id}`, { method: 'PUT', body: input }),
  submitClaim: (id: number) => post<Claim>(`/expense-claims/${id}/submit`),
  managerApprove: (id: number) => post<Claim>(`/expense-claims/${id}/manager-approve`),
  financeApprove: (id: number, glDate?: string) => post<Claim>(`/expense-claims/${id}/finance-approve`, glDate ? { gl_date: glDate } : undefined),
  rejectClaim: (id: number, stage: ClaimStage, reason: string) => post<Claim>(`/expense-claims/${id}/reject`, { stage, reason }),

  batches: (companyId: number, signal?: AbortSignal) => request<BatchPage>(`/expense-reimbursements${query({ company_id: companyId })}`, { signal }),
  batch: (id: number, signal?: AbortSignal) => request<Batch>(`/expense-reimbursements/${id}`, { signal }),
  createBatch: (input: BatchCreateInput) => post<Batch>('/expense-reimbursements', input),
  approveBatch: (id: number) => post<Batch>(`/expense-reimbursements/${id}/approve`),
  rejectBatch: (id: number, reason: string) => post<Batch>(`/expense-reimbursements/${id}/reject`, { reason }),

  balances: (companyId: number, asAt: string, signal?: AbortSignal) => request<Balances>(`/expense-balances${query({ company_id: companyId, as_at: asAt })}`, { signal }),
}
