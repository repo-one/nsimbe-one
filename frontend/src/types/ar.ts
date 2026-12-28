// Mirrors docs/api/openapi.json (Day 3 API): customers, customer invoices, customer receipts, debtor ageing and
// customer statements. Money is integer minor units (`*_minor`); rates are 4 dp text; percentages are text with up to 2 dp.

import type { BankAccountFields, CarryingFields, CurrencyBalance, DimensionRef, FxDirection, JournalLink, OpenDocument, UserRef } from './ap'

// ---- Customers ------------------------------------------------------------------------------------

export interface CustomerSummary {
  id: number
  company_id: number
  code: string
  name: string
  country_code: string
  currency_code: string
  payment_terms_days: number
  credit_limit_minor: number | null
  is_active: boolean
  allowed_actions: string[]
  created_at: string
  updated_at: string
}

export interface Customer extends CustomerSummary {
  balances: CurrencyBalance[]
  open_documents: OpenDocument[]
}

export interface CustomerInput {
  company_id: number
  code: string
  name: string
  country_code: string
  currency_code: string
  payment_terms_days: number
  credit_limit_minor?: number
  is_active: boolean
}

// ---- Customer invoices ----------------------------------------------------------------------------

export type CustomerInvoiceStatus = 'draft' | 'pending_approval' | 'approved' | 'rejected' | 'cancelled'
export type CustomerInvoiceAction = 'edit' | 'submit' | 'approve' | 'reject' | 'cancel'

export interface CustomerInvoiceLine {
  id: number
  line_number: number
  description: string
  account: DimensionRef
  project: DimensionRef
  amount_minor: number
  functional_amount_minor: number
}

export interface InvoiceReceipt {
  receipt_id: number
  receipt_number: string
  receipt_date: string
  amount_minor: number
}

export interface CustomerInvoiceSummary {
  id: number
  company_id: number
  invoice_number: string
  customer: DimensionRef
  project: DimensionRef | null
  contract_reference: string | null
  invoice_date: string
  due_date: string
  currency_code: string
  exchange_rate: string
  gross_minor: number
  retention_rate: string
  retention_minor: number
  amount_due_minor: number
  received_minor: number
  outstanding_minor: number
  retention_held_minor: number
  status: CustomerInvoiceStatus
  journal: JournalLink | null
  prepared_by: UserRef
  approved_by: UserRef | null
  allowed_actions: CustomerInvoiceAction[]
}

/** Day 5: `carrying_*` and `last_revaluation` describe the outstanding amount (AC4); the carrying amount is in the functional currency. */
export interface CustomerInvoice extends CustomerInvoiceSummary, CarryingFields {
  description: string | null
  functional_gross_minor: number
  functional_retention_minor: number
  functional_amount_due_minor: number
  outstanding_functional_minor: number
  lines: CustomerInvoiceLine[]
  receipts: InvoiceReceipt[]
  prepared_at: string
  submitted_at: string | null
  approved_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  rejection_reason: string | null
  cancelled_at: string | null
}

export interface CustomerInvoiceLineInput {
  description: string
  project_code: string
  amount_minor: number
}

export interface CustomerInvoiceInput {
  company_id: number
  customer_code: string
  invoice_date: string
  due_date?: string
  project_code?: string
  contract_reference?: string
  description?: string
  retention_rate: string
  number?: string
  lines: CustomerInvoiceLineInput[]
}

// ---- Customer receipts ----------------------------------------------------------------------------

export type ReceiptStatus = 'draft' | 'pending_approval' | 'approved' | 'rejected'
export type ReceiptAction = 'edit' | 'submit' | 'approve' | 'reject'

export interface ReceiptAllocation {
  invoice_id: number
  invoice_number: string
  amount_minor: number
  carrying_minor: number
}

export interface CustomerReceiptSummary {
  id: number
  company_id: number
  receipt_number: string
  customer: DimensionRef
  receipt_date: string
  currency_code: string
  amount_minor: number
  payer_reference: string
  status: ReceiptStatus
  journal: JournalLink | null
  recorded_by: UserRef
  approved_by: UserRef | null
  allowed_actions: ReceiptAction[]
}

export interface CustomerReceipt extends CustomerReceiptSummary, BankAccountFields {
  receipt_rate: string
  functional_amount_minor: number
  carrying_amount_minor: number
  realised_fx_minor: number
  realised_fx_direction: FxDirection
  allocations: ReceiptAllocation[]
  recorded_at: string
  submitted_at: string | null
  approved_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  rejection_reason: string | null
}

export interface CustomerReceiptInput {
  company_id: number
  customer_code: string
  receipt_date: string
  amount_minor: number
  currency_code: string
  payer_reference: string
  /** Omitted: the server uses the company's operating account in its functional currency. 422 `bank_currency_mismatch` / `unknown_bank_account` otherwise. */
  bank_account_id?: number
  number?: string
  allocations: { invoice_id: number; amount_minor: number }[]
}

// ---- Debtor ageing and statements -----------------------------------------------------------------

export type AgeingBucket = 'not_due' | '1_30' | '31_60' | '61_90' | 'over_90'

export interface AgeingRow {
  invoice_id: number
  invoice_number: string
  invoice_date: string
  due_date: string
  currency_code: string
  days_past_due: number
  bucket: AgeingBucket
  amount_due_minor: number
  received_minor: number
  outstanding_minor: number
  outstanding_functional_minor: number
}

export interface AgeingCustomer {
  customer_id: number
  customer_code: string
  customer_name: string
  currency_code: string
  rows: AgeingRow[]
  bucket_totals_minor: Record<AgeingBucket, number>
  bucket_totals_functional_minor: Record<AgeingBucket, number>
  outstanding_minor: number
  outstanding_functional_minor: number
  retention_held_minor: number
  retention_held_functional_minor: number
}

export interface DebtorAgeing {
  company_id: number
  as_at: string
  functional_currency: string
  buckets: AgeingBucket[]
  customers: AgeingCustomer[]
  bucket_totals_functional_minor: Record<AgeingBucket, number>
  outstanding_functional_minor: number
  retention_held_functional_minor: number
  retention_note: string
}

export interface StatementEntry {
  entry_date: string
  kind: 'invoice' | 'receipt'
  number: string
  description: string | null
  reference: string | null
  debit_minor: number
  credit_minor: number
  balance_minor: number
  document_id: number
}

export interface CustomerStatement {
  customer_id: number
  customer_code: string
  customer_name: string
  currency_code: string
  date_from: string
  date_to: string
  opening_balance_minor: number
  entries: StatementEntry[]
  closing_balance_minor: number
  retention_held_minor: number
}
