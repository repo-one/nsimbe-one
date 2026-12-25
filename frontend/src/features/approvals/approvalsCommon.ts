import type { ApprovalItem, ApprovalType } from '../../types/ap'

export const APPROVAL_TYPE_LABEL: Record<ApprovalType, string> = {
  purchase_order: 'Purchase orders',
  supplier_invoice: 'Supplier invoices',
  supplier_credit_note: 'Supplier credit notes',
  payment_batch: 'Payment batches',
  timesheet: 'Timesheets',
  customer_invoice: 'Customer invoices',
  customer_receipt: 'Customer receipts',
}

export const APPROVAL_TYPE_SINGULAR: Record<ApprovalType, string> = {
  purchase_order: 'Purchase order',
  supplier_invoice: 'Supplier invoice',
  supplier_credit_note: 'Supplier credit note',
  payment_batch: 'Payment batch',
  timesheet: 'Timesheet',
  customer_invoice: 'Customer invoice',
  customer_receipt: 'Customer receipt',
}

/** Display order of the groups on the approvals page. */
export const APPROVAL_TYPE_ORDER: ApprovalType[] = [
  'timesheet',
  'purchase_order',
  'supplier_invoice',
  'supplier_credit_note',
  'payment_batch',
  'customer_invoice',
  'customer_receipt',
]

/** Where each kind of document opens. A kind with no entry is shown as plain text, never as a link to nothing. */
const APPROVAL_PATH: Partial<Record<ApprovalType, (id: number) => string>> = {
  purchase_order: (id) => `/procurement/purchase-orders/${id}`,
  supplier_invoice: (id) => `/ap/invoices/${id}`,
  supplier_credit_note: (id) => `/ap/credit-notes/${id}`,
  payment_batch: (id) => `/ap/payment-batches/${id}`,
  timesheet: (id) => `/ap/timesheets/${id}`,
  customer_invoice: (id) => `/ar/invoices/${id}`,
  customer_receipt: (id) => `/ar/receipts/${id}`,
}

export function approvalPath(item: Pick<ApprovalItem, 'type' | 'id'>): string | null {
  return APPROVAL_PATH[item.type]?.(item.id) ?? null
}

export function approvalActionLabel(item: Pick<ApprovalItem, 'action'>): string {
  return item.action === 'release' ? 'Release' : 'Approve'
}

/** Count per kind, in display order, skipping kinds with nothing waiting. */
export function countsByType(items: readonly ApprovalItem[]): { type: ApprovalType; count: number }[] {
  return APPROVAL_TYPE_ORDER.map((type) => ({ type, count: items.filter((item) => item.type === type).length })).filter((entry) => entry.count > 0)
}
