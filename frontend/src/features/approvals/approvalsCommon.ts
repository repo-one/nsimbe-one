import type { ApprovalItem, ApprovalType } from '../../types/ap'

export const APPROVAL_TYPE_LABEL: Record<ApprovalType, string> = {
  purchase_order: 'Purchase orders',
  supplier_invoice: 'Supplier invoices',
  supplier_credit_note: 'Supplier credit notes',
  payment_batch: 'Payment batches',
  timesheet: 'Timesheets',
  customer_invoice: 'Customer invoices',
  customer_receipt: 'Customer receipts',
  bank_adjustment: 'Bank adjustment journals',
  reconciliation_signoff: 'Reconciliation sign-offs',
  suspense_clearance: 'Suspense clearances',
  opening_balance_journal: 'Opening balance journals',
  bsr_review: 'Balance sheet reconciliation reviews',
}

export const APPROVAL_TYPE_SINGULAR: Record<ApprovalType, string> = {
  purchase_order: 'Purchase order',
  supplier_invoice: 'Supplier invoice',
  supplier_credit_note: 'Supplier credit note',
  payment_batch: 'Payment batch',
  timesheet: 'Timesheet',
  customer_invoice: 'Customer invoice',
  customer_receipt: 'Customer receipt',
  bank_adjustment: 'Bank adjustment journal',
  reconciliation_signoff: 'Reconciliation sign-off',
  suspense_clearance: 'Suspense clearance',
  opening_balance_journal: 'Opening balance journal',
  bsr_review: 'Balance sheet reconciliation review',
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
  'bank_adjustment',
  'reconciliation_signoff',
  'suspense_clearance',
  'opening_balance_journal',
  'bsr_review',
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
  // The reconciliation page holds both the adjustment journals and the sign-off.
  bank_adjustment: (id) => `/bank/reconciliations/${id}`,
  reconciliation_signoff: (id) => `/bank/reconciliations/${id}`,
  suspense_clearance: () => '/bank/suspense',
  opening_balance_journal: (id) => `/gl/journals/${id}`,
  bsr_review: () => '/bank/balance-sheet',
}

export function approvalPath(item: Pick<ApprovalItem, 'type' | 'id'>): string | null {
  return APPROVAL_PATH[item.type]?.(item.id) ?? null
}

/** Query parameters that go with `approvalPath` (the suspense list shows what waits for approval; a review opens its period). */
export function approvalParams(item: Pick<ApprovalItem, 'type' | 'period_id'>): Record<string, string> | undefined {
  if (item.type === 'suspense_clearance') return { status: 'pending_clearance' }
  if (item.type === 'bsr_review' && item.period_id) return { period: String(item.period_id) }
  return undefined
}

const ACTION_LABEL: Record<ApprovalItem['action'], string> = { approve: 'Approve', release: 'Release', sign_off: 'Sign off', review: 'Review' }

export function approvalActionLabel(item: Pick<ApprovalItem, 'action'>): string {
  return ACTION_LABEL[item.action] ?? 'Approve'
}

/** Count per kind, in display order, skipping kinds with nothing waiting. */
export function countsByType(items: readonly ApprovalItem[]): { type: ApprovalType; count: number }[] {
  return APPROVAL_TYPE_ORDER.map((type) => ({ type, count: items.filter((item) => item.type === type).length })).filter((entry) => entry.count > 0)
}
