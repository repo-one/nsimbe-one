import type { Page } from '../types/ap'
import type {
  Customer,
  CustomerInput,
  CustomerInvoice,
  CustomerInvoiceInput,
  CustomerInvoiceSummary,
  CustomerReceipt,
  CustomerReceiptInput,
  CustomerReceiptSummary,
  CustomerStatement,
  CustomerSummary,
  DebtorAgeing,
} from '../types/ar'
import type { ListParams } from './apApi'
import { query, request } from './api'

function listQuery(params: ListParams, extra: Record<string, string | number | undefined> = {}): string {
  return query({
    company_id: params.companyId,
    status: params.status || undefined,
    search: params.search?.trim() || undefined,
    limit: params.limit,
    offset: params.offset,
    ...extra,
  })
}

const post = <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body })
const put = <T>(path: string, body: unknown) => request<T>(path, { method: 'PUT', body })

/** Day 3 endpoints for Accounts Receivable: customers, customer invoices, receipts, debtor ageing, statements. */
export const arApi = {
  // Customers
  customers: (params: ListParams, signal?: AbortSignal) => request<Page<CustomerSummary>>(`/customers${listQuery(params)}`, { signal }),
  customer: (id: number, signal?: AbortSignal) => request<Customer>(`/customers/${id}`, { signal }),
  createCustomer: (input: CustomerInput) => post<Customer>('/customers', input),
  updateCustomer: (id: number, input: Partial<CustomerInput>) => put<Customer>(`/customers/${id}`, input),
  statement: (id: number, dateFrom?: string, dateTo?: string, signal?: AbortSignal) =>
    request<CustomerStatement>(`/customers/${id}/statement${query({ date_from: dateFrom, date_to: dateTo })}`, { signal }),

  // Customer invoices
  invoices: (params: ListParams, signal?: AbortSignal) =>
    request<Page<CustomerInvoiceSummary>>(`/customer-invoices${listQuery(params)}`, { signal }),
  invoice: (id: number, signal?: AbortSignal) => request<CustomerInvoice>(`/customer-invoices/${id}`, { signal }),
  createInvoice: (input: CustomerInvoiceInput) => post<CustomerInvoice>('/customer-invoices', input),
  updateInvoice: (id: number, input: CustomerInvoiceInput) => put<CustomerInvoice>(`/customer-invoices/${id}`, input),
  invoiceAction: (id: number, action: 'submit' | 'approve' | 'cancel') => post<CustomerInvoice>(`/customer-invoices/${id}/${action}`),
  rejectInvoice: (id: number, reason: string) => post<CustomerInvoice>(`/customer-invoices/${id}/reject`, { reason }),

  // Customer receipts
  receipts: (params: ListParams, signal?: AbortSignal) =>
    request<Page<CustomerReceiptSummary>>(`/customer-receipts${listQuery(params)}`, { signal }),
  receipt: (id: number, signal?: AbortSignal) => request<CustomerReceipt>(`/customer-receipts/${id}`, { signal }),
  createReceipt: (input: CustomerReceiptInput) => post<CustomerReceipt>('/customer-receipts', input),
  updateReceipt: (id: number, input: CustomerReceiptInput) => put<CustomerReceipt>(`/customer-receipts/${id}`, input),
  receiptAction: (id: number, action: 'submit' | 'approve') => post<CustomerReceipt>(`/customer-receipts/${id}/${action}`),
  rejectReceipt: (id: number, reason: string) => post<CustomerReceipt>(`/customer-receipts/${id}/reject`, { reason }),

  // Debtor ageing (as_at omitted = the demo date, chosen by the server)
  ageing: (companyId: number, asAt?: string, signal?: AbortSignal) =>
    request<DebtorAgeing>(`/debtor-ageing${query({ company_id: companyId, as_at: asAt })}`, { signal }),
}
