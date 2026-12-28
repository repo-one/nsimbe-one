// Mirrors docs/architecture/day-02-plan.md "API contract" schemas. Money is integer minor units (`*_minor`).

export type AccountType = 'asset' | 'liability' | 'equity' | 'income' | 'cost_of_sales' | 'expense' | 'finance'
export type NormalSide = 'Dr' | 'Cr' | 'either'
export type ControlType = 'customer' | 'supplier'
export type Side = 'Dr' | 'Cr'
export type JournalStatus = 'draft' | 'pending_approval' | 'approved' | 'posted' | 'rejected'
export type JournalType = 'standard' | 'accrual' | 'prepayment' | 'reclassification' | 'correction' | 'reversal'
export type JournalAction = 'edit' | 'submit' | 'approve' | 'reject' | 'post' | 'reverse'

export interface Account {
  id: number
  code: string
  name: string
  account_type: AccountType
  normal_side: NormalSide
  is_contra: boolean
  control_type: ControlType | null
  description: string | null
  is_active: boolean
}

export interface ProjectRef {
  id: number
  code: string
  name: string
  company_id: number
  location: string
  project_type: string
  currency_code: string | null
  status: string
}

export interface UserRef {
  id: number
  full_name: string
  job_title: string
}

export interface JournalPeriod {
  id: number
  name: string
  fiscal_year: number
  period_number: number
  status: 'future' | 'open' | 'closed'
}

/** The sub-ledger document a journal was posted from. Customer documents have no page until Accounts Receivable is built. */
export interface SourceDocument {
  type: 'supplier_invoice' | 'supplier_credit_note' | 'supplier_payment' | 'customer_invoice' | 'customer_receipt' | 'payroll_run' | 'expense_claim' | 'expense_reimbursement'
  id: number
  number: string
}

export interface JournalSummary {
  id: number
  journal_number: string | null
  display_number: string
  company_id: number
  /** `manual`, `ap_invoice`, `ap_credit_note`, `ap_payment`, `ar_invoice`, `ar_receipt`, `opening_balance`, `bank_charges`, `bank_suspense`, `suspense_clearance`. */
  source: string
  source_reference: string | null
  source_document: SourceDocument | null
  journal_type: JournalType
  gl_date: string
  period: JournalPeriod
  description: string
  reference: string | null
  currency_code: string
  status: JournalStatus
  total_debit_minor: number
  total_credit_minor: number
  prepared_by: UserRef
  approved_by: UserRef | null
  posted_by: UserRef | null
  reverses: { id: number; journal_number: string | null } | null
  reversed_by: { id: number; journal_number: string | null; status: JournalStatus } | null
}

export interface RejectionReason {
  code: string
  message: string
}

export interface DimensionRef {
  id: number
  code: string
  name: string
}

export interface JournalLine {
  id: number
  line_number: number
  account: DimensionRef
  side: Side
  currency_code: string
  transaction_amount_minor: number
  exchange_rate: string
  functional_amount_minor: number
  description: string | null
  project: DimensionRef | null
  cost_centre: DimensionRef | null
  /** Day 7 adds `employee` (the 2240 and 1190 lines of expense and payroll journals). */
  counterparty_type: ControlType | 'employee' | null
  counterparty_code: string | null
  reference: string | null
  /** Day 4: the bank transaction ID tied to this line (stored, or from the reconciliation match that cleared it). */
  bank_ref?: string | null
}

export interface Journal extends JournalSummary {
  imbalance_minor: number
  prepared_at: string
  submitted_at: string | null
  approved_at: string | null
  posted_at: string | null
  rejected_at: string | null
  rejected_by: UserRef | null
  rejection_source: 'validation' | 'approver' | null
  rejection_reasons: RejectionReason[]
  reversal_reason: string | null
  lines: JournalLine[]
  allowed_actions: JournalAction[]
}

export interface JournalLineInput {
  account_code: string
  side: Side
  amount_minor: number
  currency_code?: string
  description?: string
  project_code?: string
  cost_centre_code?: string
  counterparty_type?: ControlType
  counterparty_code?: string
  reference?: string
}

export interface JournalInput {
  company_id: number
  journal_type: Exclude<JournalType, 'reversal'>
  gl_date: string
  description: string
  reference?: string
  lines: JournalLineInput[]
}

export interface LedgerEntry {
  id: number
  gl_date: string
  journal_id: number
  journal_number: string | null
  line_number: number
  description: string | null
  project_code: string | null
  counterparty_code: string | null
  reference: string | null
  /** Day 4: the bank transaction ID tied to this entry. */
  bank_ref?: string | null
  debit_minor: number
  credit_minor: number
  running_balance_minor: number
}

export interface AccountLedger {
  company_id: number
  currency_code: string
  account: Account
  date_from: string | null
  date_to: string | null
  opening_balance_minor: number
  entries: LedgerEntry[]
  total_debit_minor: number
  total_credit_minor: number
  closing_balance_minor: number
}

export interface TrialBalanceRow {
  account_id: number
  code: string
  name: string
  account_type: AccountType
  debit_minor: number
  credit_minor: number
}

export interface TrialBalance {
  company_id: number
  currency_code: string
  as_at: string
  rows: TrialBalanceRow[]
  total_debit_minor: number
  total_credit_minor: number
  is_balanced: boolean
}

/** The 422 `journal_rejected` detail: the server recorded the rejection and returns the rejected journal. */
export interface JournalRejection {
  message: string
  reasons: RejectionReason[]
  imbalance_minor: number
  journal: Journal | null
}
