// Day 4 Banking and Reconciliation: request and response shapes, from docs/architecture/day-04-plan.md "API contract".
//
// P4 (the Day 4 API) MUST CONFORM TO THIS FILE. Conventions are those of Days 2-3:
//  - lists are `{items, total}` (`Page<T>`), paged with `limit`/`offset`;
//  - money is an integer number of minor units in `*_minor` fields (never a float, never a string), in the currency named
//    beside it; statement amounts are signed (+ money in, - money out), ledger amounts signed Dr + / Cr -;
//  - the only decimal STRINGS are the statement import request's opening/closing balance (decimal text, at most 2 dp);
//  - dates are "YYYY-MM-DD", timestamps ISO 8601 UTC;
//  - `allowed_actions: string[]` is computed by the server from the caller's permissions in the record's company, the
//    record's status and segregation of duties. The UI shows an action only when it is listed. The accepted values are
//    the unions below;
//  - a journal link is `{id, journal_number} | null` (`null` until posted).
// Where the plan leaves a body open (approve/reject bodies, preparing a BSR) the choice made here is stated beside it.

import type { DocRef, JournalLink, Page, UserRef } from './ap'

export type { DocRef, JournalLink, Page, UserRef }

export interface GlAccountRef {
  id: number
  code: string
  name: string
}

// ---- Bank accounts, rules and CSV mappings ---------------------------------------------------------------------

export type BankPurpose = 'operating' | 'payroll' | 'deposit' | 'foreign_currency'
export type CsvDelimiter = ',' | ';' | '\t'
export type CsvDateFormat = 'YYYY-MM-DD' | 'DD/MM/YYYY'

export type BankAccountAction = 'edit' | 'manage_mappings'

/** `GET /bank-accounts?company_id=` item. `ledger_balance_minor` is in the account's currency (see engine rule: transaction amounts). */
export interface BankAccountSummary {
  id: number
  company_id: number
  /** `BA-{UK|EU|ME}-{CCY}-{NN}` */
  code: string
  name: string
  /** Synthetic bank name, e.g. "Synthetic Bank plc (demo)". Never a real bank. */
  bank_name: string
  /** Masked synthetic number, e.g. "SYN-****0481". */
  masked_account_number: string
  currency_code: string
  purpose: BankPurpose
  gl_account: GlAccountRef
  is_active: boolean
  opened_on: string | null
  ledger_balance_minor: number
  /** Period end of the latest CLOSED reconciliation, or null. */
  last_reconciled_period_end: string | null
  allowed_actions: BankAccountAction[]
}

/** One row per bank account (`reconciliation_rules`). Read-only in the UI: the plan has no endpoint to change it. */
export interface ReconciliationRules {
  date_tolerance_days: number
  /** Comma separated, e.g. "FEE,CHARGE". */
  fee_keywords: string
  fee_account: GlAccountRef
  suspense_account: GlAccountRef
}

/**
 * `statement_import_mappings`. Column fields hold the column NAME when `has_header` is true, otherwise the 1-based column
 * index as text ("1"). Exactly one of `col_amount` or (`col_debit` and `col_credit`) is set.
 */
export interface StatementMapping {
  id: number
  bank_account_id: number
  name: string
  has_header: boolean
  delimiter: CsvDelimiter
  date_format: CsvDateFormat
  col_bank_txn_id: string
  col_date: string
  col_reference: string
  col_amount: string | null
  col_debit: string | null
  col_credit: string | null
}

export type StatementMappingInput = Omit<StatementMapping, 'id' | 'bank_account_id'>

/** `GET /bank-accounts/{id}`: the summary plus rules, mappings, statements and reconciliations of the account. */
export interface BankAccountDetail extends BankAccountSummary {
  rules: ReconciliationRules
  mappings: StatementMapping[]
  statements: BankStatementSummary[]
  reconciliations: ReconciliationSummary[]
}

/** `POST /bank-accounts` and `PUT /bank-accounts/{id}` (the code is fixed once created and ignored on PUT). */
export interface BankAccountInput {
  company_id: number
  code: string
  name: string
  bank_name: string
  masked_account_number: string
  currency_code: string
  purpose: BankPurpose
  gl_account_code: string
  is_active: boolean
  opened_on: string | null
}

export interface BankAccountRef {
  id: number
  code: string
  name: string
  currency_code: string
  gl_account: GlAccountRef
}

// ---- Statements ------------------------------------------------------------------------------------------------

/**
 * Body of `POST /bank-statements/preview` and `POST /bank-statements` (JSON, no multipart). Balances are decimal text
 * ("1250000.00", may be negative, at most 2 dp). `csv_text` is the file read as text (at most 1 MB, 5,000 rows).
 */
export interface StatementImportInput {
  bank_account_id: number
  mapping_id: number
  statement_reference: string
  period_start: string
  period_end: string
  opening_balance: string
  closing_balance: string
  file_name: string
  csv_text: string
}

export interface StatementPreviewRow {
  row_number: number
  bank_txn_id: string | null
  txn_date: string | null
  reference: string | null
  /** Signed; null when the row could not be parsed. */
  amount_minor: number | null
  /** R0: the bank transaction ID repeats an earlier row (or an earlier transaction of the account). */
  is_duplicate: boolean
  duplicate_of_row_number: number | null
  /** Parse errors of this row, in words. Empty when the row is fine. */
  errors: string[]
}

/** opening + the non-duplicate rows against the stated closing balance. */
export interface BalanceCheck {
  opening_balance_minor: number
  /** The stated closing balance. */
  closing_balance_minor: number
  /** Non-duplicate, error-free rows counted. */
  rows_counted: number
  rows_net_minor: number
  computed_closing_minor: number
  /** stated closing - computed closing. */
  difference_minor: number
  agrees: boolean
}

export interface StatementPreview {
  currency_code: string
  row_count: number
  duplicate_count: number
  error_count: number
  rows: StatementPreviewRow[]
  balance_check: BalanceCheck
  /** The same file (SHA-256 of the text) was already imported for this bank account. Import would be 409 `statement_already_imported`. */
  already_imported: boolean
}

export type BankTransactionStatus = 'unmatched' | 'matched' | 'duplicate'

export interface ReconciliationLink {
  id: number
  session_number: string
  status: ReconciliationStatus
}

export interface BankStatementSummary {
  id: number
  company_id: number
  bank_account: BankAccountRef
  statement_reference: string
  period_start: string
  period_end: string
  opening_balance_minor: number
  closing_balance_minor: number
  currency_code: string
  file_name: string
  rows_imported: number
  duplicates_excluded: number
  imported_by: UserRef
  imported_at: string
  /** The reconciliation started from this statement (at most one), or null. */
  reconciliation: ReconciliationLink | null
}

export interface BankTransactionRow {
  id: number
  row_number: number
  bank_txn_id: string
  txn_date: string
  reference: string
  amount_minor: number
  status: BankTransactionStatus
  duplicate_of_id: number | null
  /** Rule of the active match, if any. */
  match_rule: MatchRule | null
  /** Open exception type of the row, if any. */
  exception_type: ExceptionType | null
}

export type StatementAction = 'start_reconciliation'

/** `GET /bank-statements/{id}` and the 201 of `POST /bank-statements`. */
export interface BankStatement extends BankStatementSummary {
  rows: BankTransactionRow[]
  allowed_actions: StatementAction[]
}

// ---- Reconciliation sessions -----------------------------------------------------------------------------------

export type ReconciliationStatus = 'in_progress' | 'pending_signoff' | 'closed'
export type MatchRule = 'R1' | 'manual' | 'R2_confirmed' | 'adjustment'
export type MatchType = 'auto' | 'manual' | 'adjustment'
export type MatchStatus = 'active' | 'reversed'
export type ExceptionType =
  | 'duplicate_import'
  | 'reference_mismatch'
  | 'bank_fee'
  | 'unmatched_bank'
  | 'unpresented_payment'
  | 'deposit_in_transit'
  | 'currency_mismatch'
export type ExceptionRule = 'R0' | 'R2' | 'R3' | 'R4' | 'R5' | 'currency'
export type ExceptionStatus = 'open' | 'resolved' | 'excluded' | 'timing' | 'superseded'
export type AdjustmentKind = 'bank_charges' | 'suspense'
export type AdjustmentStatus = 'pending_approval' | 'posted' | 'rejected'

export type ReconciliationAction =
  | 'run_matching'
  | 'manual_match'
  | 'decide_proposal'
  | 'propose_adjustment'
  | 'submit'
  | 'sign_off'
  | 'reject_signoff'

/** Every figure of the reconciliation statement, in the bank account's currency (live while open, the snapshot once closed). */
export interface ReconciliationFigures {
  currency_code: string
  /** true once signed off: these are the stored snapshot, not live figures. */
  is_snapshot: boolean
  statement_closing_balance_minor: number
  ledger_balance_before_adjustments_minor: number
  adjustments_minor: number
  adjusted_ledger_balance_minor: number
  /** statement closing - ledger before adjustments. */
  unadjusted_difference_minor: number
  /** Totals of the open R5 items, shown positive. */
  unpresented_payments_minor: number
  deposits_in_transit_minor: number
  /** statement closing - unpresented + in transit. */
  reconciled_bank_balance_minor: number
  /** reconciled bank balance - adjusted ledger balance. */
  unreconciled_difference_minor: number
  // Counts and totals (plan, lead addition): live, and stored in the sign-off snapshot.
  /** All rows of the statement, duplicates included. */
  statement_rows_imported: number
  duplicate_rows_excluded: number
  /** Active R1 matches. */
  auto_matched_pairs: number
  /** R2 proposals raised, whatever their later resolution. */
  reference_mismatch_count: number
  bank_fee_rows: number
  /** Sum of |amount| of the R3 rows, positive. */
  bank_fees_minor: number
  unmatched_bank_rows: number
  /** Signed sum of the R4 rows. */
  unmatched_bank_minor: number
  unpresented_payment_count: number
  deposit_in_transit_count: number
}

export interface ReconciliationSummary {
  id: number
  company_id: number
  session_number: string
  bank_account: BankAccountRef
  statement_id: number
  statement_reference: string
  period_start: string
  period_end: string
  status: ReconciliationStatus
  prepared_by: UserRef
  created_at: string
  signed_off_by: UserRef | null
  signed_off_at: string | null
  unreconciled_difference_minor: number
  open_exceptions: number
}

/** A statement row as the workspace shows it. `id` is the bank transaction id used in matches and exceptions. */
export interface ReconStatementRow {
  id: number
  row_number: number
  bank_txn_id: string
  txn_date: string
  reference: string
  amount_minor: number
  status: BankTransactionStatus
  duplicate_of_id: number | null
}

/** A candidate ledger line on the bank GL account. `ledger_entry_id` is the id used in matches and exceptions. */
export interface ReconLedgerLine {
  ledger_entry_id: number
  gl_date: string
  /** Displayed reference: the line reference, else the header reference, else the source reference. */
  reference: string | null
  description: string | null
  /** Signed transaction amount in the account currency: Dr + (money in), Cr - (money out). */
  amount_minor: number
  currency_code: string
  journal: JournalLink | null
  source_document: { type: string; id: number; number: string } | null
  /** Stored on the line, or from the active match that cleared it. */
  bank_ref: string | null
}

export interface ReconMatch {
  id: number
  match_type: MatchType
  rule: MatchRule
  reason: string | null
  status: MatchStatus
  bank_transaction_ids: number[]
  ledger_entry_ids: number[]
  created_by: UserRef
  created_at: string
  reversed_by: UserRef | null
  reversed_at: string | null
  reversal_reason: string | null
  /** `reverse` while the session is open and the match is a manual or confirmed-proposal match. */
  allowed_actions: ('reverse')[]
}

export interface ReconException {
  id: number
  exception_type: ExceptionType
  rule: ExceptionRule
  status: ExceptionStatus
  bank_transaction_id: number | null
  ledger_entry_id: number | null
  /** Signed. */
  amount_minor: number
  resolution: string | null
  adjustment_id: number | null
  match_id: number | null
  resolved_by: UserRef | null
  resolved_at: string | null
  note: string | null
  /** `confirm` and `reject` on an open `reference_mismatch` proposal. */
  allowed_actions: ('confirm' | 'reject')[]
}

export interface AdjustmentLine {
  line_number: number
  account: GlAccountRef
  side: 'Dr' | 'Cr'
  /** Positive, in the bank account currency. */
  amount_minor: number
  bank_ref: string
}

export interface ReconAdjustment {
  id: number
  kind: AdjustmentKind
  gl_date: string
  total_minor: number
  status: AdjustmentStatus
  prepared_by: UserRef
  prepared_at: string
  approved_by: UserRef | null
  approved_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  rejection_reason: string | null
  journal: JournalLink | null
  lines: AdjustmentLine[]
  /** `approve` and `reject` for an approver other than the preparer while `pending_approval`. */
  allowed_actions: ('approve' | 'reject')[]
}

/** `GET /reconciliations/{id}` and the response of every workflow POST on it. */
export interface Reconciliation extends ReconciliationSummary {
  figures: ReconciliationFigures
  rules: ReconciliationRules
  rows: ReconStatementRow[]
  ledger_lines: ReconLedgerLine[]
  matches: ReconMatch[]
  exceptions: ReconException[]
  adjustments: ReconAdjustment[]
  submitted_by: UserRef | null
  submitted_at: string | null
  /** The latest sign-off rejection (the session returned to `in_progress`), or null. */
  signoff_rejection: { reason: string; rejected_by: UserRef; rejected_at: string } | null
  allowed_actions: ReconciliationAction[]
}

/** `POST /reconciliations/{id}/manual-matches`. Reason 5-500 characters. Totals of both sides must be equal. */
export interface ManualMatchInput {
  bank_transaction_ids: number[]
  ledger_entry_ids: number[]
  reason: string
}

// ---- Suspense --------------------------------------------------------------------------------------------------

export type SuspenseStatus = 'open' | 'pending_clearance' | 'cleared'
export type SuspenseAction = 'prepare_clearance' | 'approve_clearance' | 'reject_clearance'

export interface SuspenseClearance {
  account: GlAccountRef
  counterparty_type: 'customer' | 'supplier' | null
  counterparty_code: string | null
  gl_date: string
  reason: string
  prepared_by: UserRef
  prepared_at: string
  approved_by: UserRef | null
  approved_at: string | null
  journal: JournalLink | null
}

export interface SuspenseItem {
  id: number
  company_id: number
  bank_account: BankAccountRef
  bank_transaction: { id: number; bank_txn_id: string; txn_date: string; reference: string }
  session: { id: number; session_number: string } | null
  /** Signed like the bank row: + money in, - money out. */
  amount_minor: number
  currency_code: string
  opened_on: string
  /** Whole days since `opened_on` as at the demo date, computed by the server. */
  age_days: number
  status: SuspenseStatus
  /** The suspense journal that opened the item. */
  journal: JournalLink | null
  clearance: SuspenseClearance | null
  allowed_actions: SuspenseAction[]
}

/** `POST /suspense-items/{id}/clearance`. Reason 5-500 characters. */
export interface ClearanceInput {
  account_code: string
  counterparty_type?: 'customer' | 'supplier'
  counterparty_code?: string
  gl_date: string
  reason: string
}

// ---- Balance sheet reconciliations -----------------------------------------------------------------------------

export type BsrSource = 'bank_reconciliation' | 'sub_ledger' | 'suspense_register' | 'manual'
export type BsrStatus = 'prepared' | 'reviewed' | 'rejected'
export type BsrAction = 'prepare' | 'review' | 'reject'

export interface BsrReconciliation {
  id: number
  status: BsrStatus
  gl_balance_minor: number
  supporting_balance_minor: number
  /** gl - supporting; review is refused unless 0. */
  difference_minor: number
  explanation: string
  prepared_by: UserRef
  prepared_at: string
  reviewed_by: UserRef | null
  reviewed_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  rejection_reason: string | null
}

export interface BsrRow {
  account: GlAccountRef & { account_type: string }
  /** Signed, Dr + / Cr -, in `currency_code`. The supporting balance follows the same sign convention. */
  gl_balance_minor: number
  support_source: BsrSource
  /** null when the source has no figure yet (no closed reconciliation, or a manual account not yet prepared). */
  supporting_balance_minor: number | null
  /** gl - supporting; null when there is no supporting figure. */
  difference_minor: number | null
  currency_code: string
  /** Words about the support, e.g. "Closed reconciliation REC-UK-2026-0001" or "No closed reconciliation for this period". */
  support_note: string | null
  /** The latest live (prepared or reviewed) or latest rejected record for this account and period. */
  reconciliation: BsrReconciliation | null
  /** `prepare` (no live record), `review` and `reject` (prepared, by someone other than the preparer). */
  allowed_actions: BsrAction[]
}

export interface BsrOverview {
  company_id: number
  period: { id: number; name: string; start_date: string; end_date: string; status: 'future' | 'open' | 'closed' }
  rows: BsrRow[]
}

/**
 * `POST /balance-sheet-reconciliations`. `supporting_balance_minor` is sent only for a `manual` source (signed like the GL
 * balance); for every other source the server takes the figure from the source. Explanation 1-1000 characters.
 */
export interface BsrPrepareInput {
  company_id: number
  period_id: number
  account_code: string
  supporting_balance_minor?: number
  explanation: string
}
