import type { Page, Requisition, RequisitionCreateInput, RequisitionSummary, RequisitionUpdateInput } from '../types/workforce'
import type { PurchaseOrder } from '../types/ap'
import { query, request } from './api'

const post = <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body })

export interface ConvertInput {
  supplier_code?: string
  order_date?: string
}

export interface RequisitionListParams {
  companyId: number
  mine?: boolean
  status?: string
}

/** Day 7 purchase requisitions (a requisition posts nothing; its converted PO is a Day 3 draft). */
export const requisitionsApi = {
  list: (params: RequisitionListParams, signal?: AbortSignal) =>
    request<Page<RequisitionSummary>>(`/purchase-requisitions${query({ company_id: params.companyId, mine: params.mine ? 'true' : undefined, status: params.status || undefined })}`, { signal }),
  get: (id: number, signal?: AbortSignal) => request<Requisition>(`/purchase-requisitions/${id}`, { signal }),
  create: (input: RequisitionCreateInput) => post<Requisition>('/purchase-requisitions', input),
  update: (id: number, input: RequisitionUpdateInput) => request<Requisition>(`/purchase-requisitions/${id}`, { method: 'PUT', body: input }),
  submit: (id: number) => post<Requisition>(`/purchase-requisitions/${id}/submit`),
  approve: (id: number) => post<Requisition>(`/purchase-requisitions/${id}/approve`),
  reject: (id: number, reason: string) => post<Requisition>(`/purchase-requisitions/${id}/reject`, { reason }),
  convert: (id: number, input: ConvertInput = {}) => post<PurchaseOrder>(`/purchase-requisitions/${id}/convert`, input),
}
