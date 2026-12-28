import type {
  ApprovalQueue,
  AssignmentInput,
  AssignmentSummary,
  Contractor,
  ContractorInput,
  ContractorSummary,
  CreditNoteInput,
  ExchangeRate,
  GoodsReceipt,
  GoodsReceiptInput,
  Page,
  PaymentBatch,
  PaymentBatchInput,
  PaymentBatchSummary,
  PaymentProposal,
  PoInput,
  SettlementBankAccount,
  SettlementBankKind,
  PurchaseOrder,
  PurchaseOrderSummary,
  Supplier,
  SupplierCreditNote,
  SupplierCreditNoteSummary,
  SupplierInput,
  SupplierInvoice,
  SupplierInvoiceInput,
  SupplierInvoiceSummary,
  SupplierSummary,
  Timesheet,
  TimesheetApproveInput,
  TimesheetInput,
  TimesheetSummary,
} from '../types/ap'
import { query, request } from './api'

/** Server-side paging, search and status filter shared by every document list (`limit`, `offset`, `total`). */
export interface ListParams {
  companyId: number
  status?: string
  search?: string
  limit: number
  offset: number
}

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

/** Day 3 endpoints for Accounts Payable, Procurement, contractors, timesheets, approvals and rates. */
export const apApi = {
  // Suppliers
  suppliers: (params: ListParams, signal?: AbortSignal) =>
    request<Page<SupplierSummary>>(`/suppliers${listQuery(params)}`, { signal }),
  supplier: (id: number, signal?: AbortSignal) => request<Supplier>(`/suppliers/${id}`, { signal }),
  createSupplier: (input: SupplierInput) => post<Supplier>('/suppliers', input),
  updateSupplier: (id: number, input: Partial<SupplierInput>) => put<Supplier>(`/suppliers/${id}`, input),

  // Contractors and assignments
  contractors: (params: ListParams, signal?: AbortSignal) =>
    request<Page<ContractorSummary>>(`/contractors${listQuery(params)}`, { signal }),
  contractor: (id: number, signal?: AbortSignal) => request<Contractor>(`/contractors/${id}`, { signal }),
  createContractor: (input: ContractorInput) => post<Contractor>('/contractors', input),
  updateContractor: (id: number, input: Partial<ContractorInput>) => put<Contractor>(`/contractors/${id}`, input),
  assignments: (params: ListParams & { contractorId?: number }, signal?: AbortSignal) =>
    request<Page<AssignmentSummary>>(`/contractor-assignments${listQuery(params, { contractor_id: params.contractorId })}`, { signal }),
  createAssignment: (input: AssignmentInput) => post<AssignmentSummary>('/contractor-assignments', input),

  // Timesheets
  timesheets: (params: ListParams, signal?: AbortSignal) =>
    request<Page<TimesheetSummary>>(`/timesheets${listQuery(params)}`, { signal }),
  timesheet: (id: number, signal?: AbortSignal) => request<Timesheet>(`/timesheets/${id}`, { signal }),
  createTimesheet: (input: TimesheetInput) => post<Timesheet>('/timesheets', input),
  approveTimesheet: (id: number, input: TimesheetApproveInput) => post<Timesheet>(`/timesheets/${id}/approve`, input),
  rejectTimesheet: (id: number, reason: string) => post<Timesheet>(`/timesheets/${id}/reject`, { reason }),
  selfBill: (id: number, invoiceDate: string, number?: string) =>
    post<SupplierInvoice>(`/timesheets/${id}/self-bill`, { invoice_date: invoiceDate, ...(number ? { number } : {}) }),

  // Purchase orders and goods receipts
  purchaseOrders: (params: ListParams, signal?: AbortSignal) =>
    request<Page<PurchaseOrderSummary>>(`/purchase-orders${listQuery(params)}`, { signal }),
  purchaseOrder: (id: number, signal?: AbortSignal) => request<PurchaseOrder>(`/purchase-orders/${id}`, { signal }),
  createPurchaseOrder: (input: PoInput) => post<PurchaseOrder>('/purchase-orders', input),
  updatePurchaseOrder: (id: number, input: Partial<PoInput>) => put<PurchaseOrder>(`/purchase-orders/${id}`, input),
  poAction: (id: number, action: 'submit' | 'approve' | 'cancel') => post<PurchaseOrder>(`/purchase-orders/${id}/${action}`),
  rejectPurchaseOrder: (id: number, reason: string) => post<PurchaseOrder>(`/purchase-orders/${id}/reject`, { reason }),
  recordGoodsReceipt: (id: number, input: GoodsReceiptInput) => post<GoodsReceipt>(`/purchase-orders/${id}/goods-receipts`, input),

  // Supplier invoices
  invoices: (params: ListParams & { counterpartyCode?: string }, signal?: AbortSignal) =>
    request<Page<SupplierInvoiceSummary>>(`/supplier-invoices${listQuery(params, { counterparty_code: params.counterpartyCode })}`, { signal }),
  invoice: (id: number, signal?: AbortSignal) => request<SupplierInvoice>(`/supplier-invoices/${id}`, { signal }),
  createInvoice: (input: SupplierInvoiceInput) => post<SupplierInvoice>('/supplier-invoices', input),
  updateInvoice: (id: number, input: Partial<SupplierInvoiceInput>) => put<SupplierInvoice>(`/supplier-invoices/${id}`, input),
  invoiceAction: (id: number, action: 'submit' | 'approve' | 'cancel') => post<SupplierInvoice>(`/supplier-invoices/${id}/${action}`),
  rejectInvoice: (id: number, reason: string) => post<SupplierInvoice>(`/supplier-invoices/${id}/reject`, { reason }),

  // Credit notes
  creditNotes: (params: ListParams, signal?: AbortSignal) =>
    request<Page<SupplierCreditNoteSummary>>(`/supplier-credit-notes${listQuery(params)}`, { signal }),
  creditNote: (id: number, signal?: AbortSignal) => request<SupplierCreditNote>(`/supplier-credit-notes/${id}`, { signal }),
  createCreditNote: (input: CreditNoteInput) => post<SupplierCreditNote>('/supplier-credit-notes', input),
  updateCreditNote: (id: number, input: Partial<CreditNoteInput>) => put<SupplierCreditNote>(`/supplier-credit-notes/${id}`, input),
  creditNoteAction: (id: number, action: 'submit' | 'approve') => post<SupplierCreditNote>(`/supplier-credit-notes/${id}/${action}`),
  rejectCreditNote: (id: number, reason: string) => post<SupplierCreditNote>(`/supplier-credit-notes/${id}/reject`, { reason }),

  // Payment batches
  /** Bank accounts usable for a payment batch or receipt; `currencies` are the document currencies (omit for all). Needs only the AP/AR permission, not `bank.read`. */
  settlementBankAccounts: (companyId: number, kind: SettlementBankKind, currencies: readonly string[], signal?: AbortSignal) => {
    const search = new URLSearchParams({ company_id: String(companyId), kind })
    for (const currency of currencies) search.append('currency', currency)
    return request<{ items: SettlementBankAccount[] }>(`/settlement-bank-accounts?${search.toString()}`, { signal })
  },
  proposal: (companyId: number, paymentDate: string, dueBy: string, signal?: AbortSignal) =>
    request<PaymentProposal>(`/payment-batches/proposal${query({ company_id: companyId, payment_date: paymentDate, due_by: dueBy })}`, { signal }),
  batches: (params: ListParams, signal?: AbortSignal) =>
    request<Page<PaymentBatchSummary>>(`/payment-batches${listQuery(params)}`, { signal }),
  batch: (id: number, signal?: AbortSignal) => request<PaymentBatch>(`/payment-batches/${id}`, { signal }),
  createBatch: (input: PaymentBatchInput) => post<PaymentBatch>('/payment-batches', input),
  batchAction: (id: number, action: 'submit' | 'approve' | 'release' | 'cancel') => post<PaymentBatch>(`/payment-batches/${id}/${action}`),
  rejectBatch: (id: number, reason: string) => post<PaymentBatch>(`/payment-batches/${id}/reject`, { reason }),

  // Approvals and exchange rates
  approvals: (companyId: number, signal?: AbortSignal) =>
    request<ApprovalQueue>(`/approvals${query({ company_id: companyId })}`, { signal }),
  exchangeRate: (from: string, to: string, date: string, signal?: AbortSignal) =>
    request<Page<ExchangeRate>>(`/exchange-rates${query({ from, to, date_from: date, date_to: date, limit: 1 })}`, { signal }),
}
