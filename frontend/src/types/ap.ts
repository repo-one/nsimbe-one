// Mirrors docs/api/openapi.json (Day 3 API): suppliers, procurement, supplier invoices, credit notes, payment batches,
// contractors, timesheets, approvals and exchange rates. Money is integer minor units (`*_minor`); quantities and hours
// are integer hundredths (`*_centi`) with a 2 dp text twin; rates are 4 dp text.

export interface Page<T> {
  items: T[]
  total: number
}

export interface UserRef {
  id: number
  full_name: string
  job_title: string
}

export interface DimensionRef {
  id: number
  code: string
  name: string
}

export interface DocRef {
  id: number
  number: string
}

export interface JournalLink {
  id: number
  journal_number: string | null
}

export interface CounterpartyRef {
  id: number
  code: string
  name: string
  type: 'supplier' | 'contractor' | 'customer'
}

export interface CurrencyBalance {
  currency_code: string
  open_functional_minor: number
  open_minor: number
  retention_held_minor?: number
}

export interface OpenDocument {
  id: number
  number: string
  type: 'supplier_invoice' | 'customer_invoice'
  status: string
  currency_code: string
  document_date: string
  due_date: string | null
  open_minor: number
}

// ---- Suppliers and contractors ------------------------------------------------------------------

export type SupplierType = 'materials' | 'subcontractor' | 'plant' | 'services' | 'utilities' | 'other'
export type EngagementType = 'limited_company' | 'umbrella' | 'sole_trader'

export interface SupplierSummary {
  id: number
  company_id: number
  code: string
  name: string
  country_code: string
  currency_code: string
  payment_terms_days: number
  supplier_type: SupplierType
  is_active: boolean
  allowed_actions: string[]
  created_at: string
  updated_at: string
}

export interface Supplier extends SupplierSummary {
  balances: CurrencyBalance[]
  open_documents: OpenDocument[]
}

export interface SupplierInput {
  company_id: number
  code: string
  name: string
  country_code: string
  currency_code: string
  payment_terms_days: number
  supplier_type: SupplierType
  is_active: boolean
}

export interface ContractorSummary {
  id: number
  company_id: number
  code: string
  name: string
  contact_name: string | null
  engagement_type: EngagementType
  currency_code: string
  payment_terms_days: number
  is_active: boolean
  allowed_actions: string[]
  created_at: string
  updated_at: string
}

export interface AssignmentSummary {
  id: number
  company_id: number
  assignment_number: string
  contractor: DimensionRef
  project: DimensionRef
  description: string
  start_date: string
  end_date: string
  hourly_rate_minor: number
  currency_code: string
  approver: UserRef
  status: 'active' | 'ended'
  allowed_actions: string[]
}

export interface Contractor extends ContractorSummary {
  assignments: AssignmentSummary[]
  balances: CurrencyBalance[]
  open_documents: OpenDocument[]
}

export interface ContractorInput {
  company_id: number
  code: string
  name: string
  contact_name?: string
  engagement_type: EngagementType
  currency_code: string
  payment_terms_days: number
  is_active: boolean
}

export interface AssignmentInput {
  company_id: number
  contractor_code: string
  project_code: string
  description: string
  start_date: string
  end_date: string
  hourly_rate_minor: number
  approver_username: string
  assignment_number?: string
}

// ---- Timesheets --------------------------------------------------------------------------------

export type TimesheetStatus = 'submitted' | 'approved' | 'partially_approved' | 'rejected'
export type TimesheetAction = 'approve' | 'reject' | 'self_bill'

export interface TimesheetAssignment {
  id: number
  assignment_number: string
  contractor: DimensionRef
  project: DimensionRef
  hourly_rate_minor: number
  currency_code: string
  approver: UserRef
}

export interface TimesheetSummary {
  id: number
  company_id: number
  timesheet_number: string
  assignment: TimesheetAssignment
  period_start: string
  period_end: string
  submitted_date: string
  status: TimesheetStatus
  currency_code: string
  hours_submitted: string
  hours_submitted_centi: number
  hours_approved: string | null
  hours_approved_centi: number | null
  hours_disputed: string | null
  hours_disputed_centi: number | null
  submitted_value_minor: number
  approved_payable_minor: number
  disputed_value_minor: number
  allowed_actions: TimesheetAction[]
}

export interface TimesheetLine {
  id: number
  week_start: string
  hours: string
  hours_centi: number
  hours_approved: string | null
  hours_approved_centi: number | null
  hours_disputed: string | null
  hours_disputed_centi: number | null
}

export interface SelfBillRef {
  id: number
  number: string
  status: string
}

export interface Timesheet extends TimesheetSummary {
  recorded_by: UserRef
  recorded_at: string
  approved_by: UserRef | null
  approved_at: string | null
  dispute_reason: string | null
  lines: TimesheetLine[]
  self_bill: SelfBillRef | null
  journal: JournalLink | null
}

export interface TimesheetInput {
  company_id: number
  assignment_id: number
  period_start: string
  period_end: string
  submitted_date: string
  number?: string
  lines: { week_start: string; hours: string }[]
}

export interface TimesheetApproveInput {
  lines: { line_id: number; hours_approved: string }[]
  dispute_reason?: string
}

// ---- Purchase orders ---------------------------------------------------------------------------

export type PoStatus = 'draft' | 'pending_approval' | 'approved' | 'rejected' | 'cancelled' | 'closed'
export type PoAction = 'edit' | 'submit' | 'approve' | 'reject' | 'cancel' | 'record_goods_receipt'
export type PoUnit = 'tonne' | 'm3' | 'each' | 'hour' | 'day' | 'lot'

export interface PurchaseOrderSummary {
  id: number
  company_id: number
  po_number: string
  supplier: DimensionRef
  currency_code: string
  order_date: string
  expected_delivery_date: string | null
  description: string | null
  status: PoStatus
  total_minor: number
  open_minor: number
  prepared_by: UserRef
  approved_by: UserRef | null
  allowed_actions: PoAction[]
}

export interface PoLine {
  id: number
  line_number: number
  description: string
  account: DimensionRef
  project: DimensionRef | null
  unit: string
  unit_price_minor: number
  ordered_centi: number
  ordered_quantity: string
  ordered_minor: number
  received_centi: number
  received_quantity: string
  received_minor: number
  invoiced_centi: number
  invoiced_quantity: string
  invoiced_minor: number
  open_centi: number
  open_quantity: string
  open_minor: number
}

export interface GoodsReceiptLine {
  id: number
  line_number: number
  purchase_order_line_id: number
  description: string
  quantity_received: string
  quantity_received_centi: number
}

export interface GoodsReceipt {
  id: number
  company_id: number
  grn_number: string
  purchase_order_id: number
  po_number: string
  received_date: string
  received_by: UserRef
  delivery_reference: string | null
  notes: string | null
  created_at: string
  lines: GoodsReceiptLine[]
}

export interface PurchaseOrder extends PurchaseOrderSummary {
  prepared_at: string
  submitted_at: string | null
  approved_at: string | null
  rejected_at: string | null
  rejected_by: UserRef | null
  rejection_reason: string | null
  cancelled_at: string | null
  lines: PoLine[]
  totals: { ordered_minor: number; received_minor: number; invoiced_minor: number; open_minor: number }
  goods_receipts: GoodsReceipt[]
}

export interface PoLineInput {
  account_code: string
  description: string
  project_code?: string
  quantity_centi: number
  unit: PoUnit
  unit_price_minor: number
}

export interface PoInput {
  company_id: number
  supplier_code: string
  order_date: string
  expected_delivery_date?: string
  description?: string
  number?: string
  lines: PoLineInput[]
}

export interface GoodsReceiptInput {
  receipt_date: string
  delivery_reference?: string
  notes?: string
  number?: string
  lines: { purchase_order_line_id: number; quantity_received_centi: number }[]
}

// ---- Supplier invoices and credit notes ------------------------------------------------------

export type DocStatus = 'draft' | 'pending_approval' | 'approved' | 'rejected' | 'cancelled'
export type MatchStatus = 'matched' | 'variance' | 'not_required'
export type PaymentStatus = 'unpaid' | 'in_batch' | 'paid' | 'credited'
export type InvoiceAction = 'edit' | 'submit' | 'approve' | 'reject' | 'cancel' | 'create_credit_note'
export type CreditNoteAction = 'edit' | 'submit' | 'approve' | 'reject'

export interface SupplierInvoiceSummary {
  id: number
  company_id: number
  counterparty: CounterpartyRef
  supplier_invoice_number: string
  invoice_type: 'standard' | 'self_billed'
  invoice_date: string
  due_date: string
  currency_code: string
  exchange_rate: string
  total_minor: number
  functional_total_minor: number
  open_minor: number
  status: DocStatus
  match_status: MatchStatus
  payment_status: PaymentStatus
  prepared_by: UserRef
  approved_by: UserRef | null
  journal: JournalLink | null
  allowed_actions: InvoiceAction[]
}

export interface InvoiceLine {
  id: number
  line_number: number
  description: string
  account: DimensionRef
  project: DimensionRef | null
  purchase_order_line_id: number | null
  quantity: string | null
  quantity_centi: number | null
  unit_price_minor: number | null
  amount_minor: number
  functional_amount_minor: number
}

export interface MatchLine {
  line_number: number
  purchase_order_line_id: number | null
  variance: boolean
  po_line_number?: number | null
  ordered_centi?: number | null
  received_centi?: number | null
  already_invoiced_centi?: number | null
  invoiced_centi?: number | null
  po_unit_price_minor?: number | null
  invoice_unit_price_minor?: number | null
  quantity_variance_centi?: number | null
  price_variance_minor?: number | null
  value_variance_minor?: number | null
  reason?: string | null
}

/** Day 5 (AC4): the carrying amount of an open foreign-currency document and its latest posted revaluation. */
export interface LastRevaluation {
  revaluation_id: number
  revaluation_number: string
  revaluation_date: string
  /** 4 dp text. */
  closing_rate: string
  /** Signed, Dr + (functional currency). */
  adjustment_minor: number
}

export interface CarryingFields {
  /** Functional carrying amount of the open balance (original functional - cleared + posted revaluation adjustments). */
  carrying_amount_minor: number
  /**
   * Sum of the posted revaluation adjustments linked to the document; signed, Dr + (functional currency). A debit is a
   * gain and a credit a loss on either side: a payable's carrying amount grows on a credit (negative) adjustment, which
   * is a loss.
   */
  revaluation_adjustment_minor: number
  /** 4 dp text: the closing rate of the latest posted revaluation, else the document rate. */
  carrying_rate: string
  last_revaluation: LastRevaluation | null
}

export interface InvoiceBalance extends CarryingFields {
  currency_code: string
  total_minor: number
  credited_minor: number
  paid_minor: number
  open_minor: number
  open_carrying_minor: number
  payment_status: PaymentStatus
}

export interface InvoiceCreditNote {
  id: number
  credit_note_number: string
  credit_note_date: string
  amount_minor: number
  status: string
}

export interface InvoicePayment {
  payment_id: number
  payment_number: string
  payment_batch_id: number
  batch_number: string
  batch_status: string
  payment_date: string
  amount_cleared_minor: number
  realised_fx_minor: number
  journal: JournalLink | null
}

export interface SupplierInvoice extends SupplierInvoiceSummary {
  description: string | null
  purchase_order: DocRef | null
  timesheet: DocRef | null
  possible_duplicate_of: { id: number; number: string; status: string } | null
  lines: InvoiceLine[]
  match: { status: MatchStatus; lines: MatchLine[] }
  balance: InvoiceBalance
  credit_notes: InvoiceCreditNote[]
  payments: InvoicePayment[]
  prepared_at: string
  submitted_at: string | null
  approved_at: string | null
  rejected_at: string | null
  rejected_by: UserRef | null
  rejection_reason: string | null
  cancelled_at: string | null
}

export interface InvoiceLineInput {
  account_code: string
  description: string
  project_code?: string
  purchase_order_line_id?: number
  quantity_centi?: number
  unit_price_minor?: number
  amount_minor?: number
}

export interface SupplierInvoiceInput {
  company_id: number
  counterparty_code: string
  supplier_invoice_number: string
  invoice_date: string
  due_date?: string
  description?: string
  purchase_order_id?: number
  lines: InvoiceLineInput[]
}

export interface SupplierCreditNoteSummary {
  id: number
  company_id: number
  credit_note_number: string
  credit_note_date: string
  counterparty: CounterpartyRef
  supplier_invoice: DocRef
  currency_code: string
  exchange_rate: string
  amount_minor: number
  functional_amount_minor: number
  status: DocStatus
  prepared_by: UserRef
  approved_by: UserRef | null
  journal: JournalLink | null
  allowed_actions: CreditNoteAction[]
}

export interface SupplierCreditNote extends SupplierCreditNoteSummary {
  account: DimensionRef
  project: DimensionRef | null
  reason: string
  prepared_at: string
  submitted_at: string | null
  approved_at: string | null
  rejected_at: string | null
  rejected_by: UserRef | null
  rejection_reason: string | null
}

export interface CreditNoteInput {
  supplier_invoice_id: number
  credit_note_number: string
  credit_note_date: string
  amount_minor: number
  reason: string
  account_code?: string
  project_code?: string
}

// ---- Payment batches -------------------------------------------------------------------------

export type BatchStatus = 'draft' | 'pending_approval' | 'approved' | 'released' | 'rejected' | 'cancelled'
export type BatchAction = 'submit' | 'approve' | 'reject' | 'release' | 'cancel'
export type FxDirection = 'gain' | 'loss' | 'none'

export interface PaymentDocument {
  id: number
  kind: 'invoice' | 'credit_note'
  number: string
  document_date: string
  due_date: string | null
  exchange_rate: string
  /** Day 5: 4 dp text, the rate at which the carrying amount of the document is cleared (latest revaluation closing rate, else the document rate). */
  carrying_rate: string
  amount_minor: number
  carrying_minor: number
}

export interface ProposedPayment {
  counterparty_code: string
  counterparty_name: string
  counterparty_type: 'supplier' | 'contractor'
  currency_code: string
  amount_minor: number
  payment_rate: string
  functional_paid_minor: number
  carrying_minor: number
  realised_fx_minor: number
  realised_fx_direction: FxDirection
  invoices: PaymentDocument[]
  credit_notes: PaymentDocument[]
}

export interface PaymentProposal {
  company_id: number
  payment_date: string
  due_by: string
  functional_currency: string
  payments: ProposedPayment[]
  total_functional_minor: number
  total_realised_fx_minor: number
}

/** `GET /settlement-bank-accounts?company_id=&kind=&currency=` item (Day 5, served to AP and AR officers without `bank.read`). */
export interface SettlementBankAccount {
  id: number
  code: string
  name: string
  currency_code: string
  gl_account_code: string
  /** The company's operating account in its functional currency (the server's default for the kind). */
  is_default: boolean
}

export type SettlementBankKind = 'ap_payment' | 'ar_receipt'

/** Day 5 (AC3): the bank account a batch pays from or a receipt pays into. */
export interface BankAccountFields {
  bank_account_id: number
  /** The bank account code, `BA-{UK|EU|ME}-{CCY}-{NN}`. */
  bank_account_code: string
  /** The GL account code of the bank account (what `bank_account_code` was on Day 3, for example `1010`). */
  bank_gl_account_code: string
  bank_account_name: string
  bank_account_currency: string
}

export interface PaymentBatchSummary extends BankAccountFields {
  id: number
  company_id: number
  batch_number: string
  payment_date: string
  currency_code: string
  status: BatchStatus
  payment_count: number
  total_functional_minor: number
  created_by: UserRef
  approved_by: UserRef | null
  released_by: UserRef | null
  allowed_actions: BatchAction[]
}

export interface BatchPayment {
  id: number
  payment_number: string
  counterparty: CounterpartyRef
  currency_code: string
  amount_minor: number
  payment_rate: string
  functional_paid_minor: number
  carrying_amount_minor: number
  realised_fx_minor: number
  realised_fx_direction: FxDirection
  documents: PaymentDocument[]
  journal: JournalLink | null
}

export interface PaymentBatch extends PaymentBatchSummary {
  created_at: string
  submitted_at: string | null
  approved_at: string | null
  released_at: string | null
  rejected_at: string | null
  rejected_by: UserRef | null
  rejection_reason: string | null
  cancelled_at: string | null
  total_realised_fx_minor: number
  payments: BatchPayment[]
}

export interface PaymentBatchInput {
  company_id: number
  payment_date: string
  /** Omitted: the server uses the company's operating account in its functional currency. 422 `bank_currency_mismatch` / `unknown_bank_account` otherwise. */
  bank_account_id?: number
  number?: string
  payments: { counterparty_code: string; payment_number?: string; invoice_ids: number[]; credit_note_ids: number[] }[]
}

// ---- Approvals and rates ---------------------------------------------------------------------

export type ApprovalType =
  | 'purchase_order'
  | 'supplier_invoice'
  | 'supplier_credit_note'
  | 'payment_batch'
  | 'timesheet'
  | 'customer_invoice'
  | 'customer_receipt'
  // Day 4 (see types/bank.ts): for `bank_adjustment` and `reconciliation_signoff` the item `id` is the
  // reconciliation id and `number` its session number; `suspense_clearance` id = suspense item id; `opening_balance_journal`
  // id = journal id; `bsr_review` id = the balance sheet reconciliation id and `period_id` is set.
  | 'bank_adjustment'
  | 'reconciliation_signoff'
  | 'suspense_clearance'
  | 'opening_balance_journal'
  | 'bsr_review'
  // Day 5 (see types/treasury.ts)
  | 'fx_revaluation'
  | 'fx_transaction'
  | 'intercompany_transaction'

export interface ApprovalItem {
  type: ApprovalType
  id: number
  number: string
  counterparty: string
  currency_code: string
  amount_minor: number
  action: 'approve' | 'release' | 'sign_off' | 'review'
  submitted_at: string | null
  /** Day 4: the financial period of a `bsr_review` item. */
  period_id?: number | null
}

export interface ApprovalQueue {
  company_id: number
  total: number
  items: ApprovalItem[]
}

export interface ExchangeRate {
  id: number
  from_currency: string
  to_currency: string
  rate_date: string
  rate: string
  rate_type: string
  source: string
  is_synthetic: boolean
}
