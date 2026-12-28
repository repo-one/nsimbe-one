import type { ApprovalItem, ApprovalType } from '../../types/ap'
import type { ProjectApprovalType } from '../../types/projects'
import type { TreasuryApprovalType } from '../../types/treasury'
import type { WorkforceApprovalType } from '../../types/workforce'

/** Every kind the queue can hold: Days 3-4, the Day 5 treasury kinds (types/treasury.ts), the Day 6 project kinds (types/projects.ts) and the Day 7 workforce kinds (types/workforce.ts). */
export type AnyApprovalType = ApprovalType | TreasuryApprovalType | ProjectApprovalType | WorkforceApprovalType

export const APPROVAL_TYPE_LABEL: Record<AnyApprovalType, string> = {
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
  fx_revaluation: 'FX revaluations',
  fx_transaction: 'FX transactions',
  intercompany_transaction: 'Intercompany transfers',
  project_budget: 'Project budgets',
  project_take_on: 'Project take-ons',
  project_variation: 'Project variations',
  project_forecast: 'Project forecasts',
  work_in_progress: 'Work-in-progress valuations',
  retention_release: 'Retention releases',
  payroll_run: 'Payroll runs',
  expense_claim: 'Expense claims',
  expense_reimbursement: 'Reimbursement batches',
  purchase_requisition: 'Purchase requisitions',
}

export const APPROVAL_TYPE_SINGULAR: Record<AnyApprovalType, string> = {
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
  fx_revaluation: 'FX revaluation',
  fx_transaction: 'FX transaction',
  intercompany_transaction: 'Intercompany transfer',
  project_budget: 'Project budget',
  project_take_on: 'Project take-on',
  project_variation: 'Project variation',
  project_forecast: 'Project forecast',
  work_in_progress: 'Work-in-progress valuation',
  retention_release: 'Retention release',
  payroll_run: 'Payroll run',
  expense_claim: 'Expense claim',
  expense_reimbursement: 'Reimbursement batch',
  purchase_requisition: 'Purchase requisition',
}

/** Display order of the groups on the approvals page. */
export const APPROVAL_TYPE_ORDER: AnyApprovalType[] = [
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
  'fx_revaluation',
  'fx_transaction',
  'intercompany_transaction',
  'project_budget',
  'project_take_on',
  'project_variation',
  'project_forecast',
  'work_in_progress',
  'retention_release',
  'payroll_run',
  'expense_claim',
  'expense_reimbursement',
  'purchase_requisition',
]

/** Where each kind of document opens. A kind with no entry is shown as plain text, never as a link to nothing. */
const APPROVAL_PATH: Partial<Record<AnyApprovalType, (id: number) => string>> = {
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
  fx_revaluation: (id) => `/treasury/revaluations/${id}`,
  fx_transaction: (id) => `/treasury/transactions/${id}`,
  intercompany_transaction: (id) => `/treasury/intercompany/${id}`,
  // Day 7: each kind opens on its own page (the expenses and requisition pages are built by P6b).
  payroll_run: (id) => `/payroll/runs/${id}`,
  expense_claim: (id) => `/expenses/claims/${id}`,
  expense_reimbursement: (id) => `/expenses/reimbursements/${id}`,
  purchase_requisition: (id) => `/procurement/requisitions/${id}`,
}

/** Project kinds open under their project, so they need the item's `project_id`; without it the number is shown as text. */
const PROJECT_APPROVAL_PATH: Partial<Record<AnyApprovalType, (projectId: number, id: number) => string>> = {
  project_budget: (projectId) => `/projects/${projectId}/budget`,
  project_take_on: (projectId) => `/projects/${projectId}/budget`,
  project_variation: (projectId) => `/projects/${projectId}/variations`,
  project_forecast: (projectId) => `/projects/${projectId}/forecasts`,
  work_in_progress: (projectId) => `/projects/${projectId}/billing`,
  retention_release: (projectId, id) => `/projects/${projectId}/retention/releases/${id}`,
}

export function approvalPath(item: { type: AnyApprovalType; id: number; project_id?: number | null }): string | null {
  const projectPath = PROJECT_APPROVAL_PATH[item.type]
  if (projectPath) return item.project_id ? projectPath(item.project_id, item.id) : null
  return APPROVAL_PATH[item.type]?.(item.id) ?? null
}

/** Query parameters that go with `approvalPath` (the suspense list shows what waits for approval; a review opens its period). */
export function approvalParams(item: Pick<ApprovalItem, 'type' | 'period_id'>): Record<string, string> | undefined {
  if (item.type === 'suspense_clearance') return { status: 'pending_clearance' }
  if (item.type === 'bsr_review' && item.period_id) return { period: String(item.period_id) }
  return undefined
}

/** The action words of every kind; Day 7 adds the two stages of an expense claim (the API's `action`). */
const ACTION_LABEL: Record<string, string> = { approve: 'Approve', release: 'Release', sign_off: 'Sign off', review: 'Review', manager_approve: 'Approve as line manager', finance_approve: 'Approve as finance' }

export function approvalActionLabel(item: { action: string }): string {
  return ACTION_LABEL[item.action] ?? 'Approve'
}

/** Count per kind, in display order, skipping kinds with nothing waiting. */
export function countsByType(items: readonly ApprovalItem[]): { type: AnyApprovalType; count: number }[] {
  return APPROVAL_TYPE_ORDER.map((type) => ({ type, count: items.filter((item) => item.type === type).length })).filter((entry) => entry.count > 0)
}
