import { makeMe } from '../../test/glFixtures'
import type {
  BankAccountDetail,
  BankAccountRef,
  BankAccountSummary,
  BankStatementSummary,
  ReconAdjustment,
  ReconException,
  ReconLedgerLine,
  ReconMatch,
  ReconStatementRow,
  Reconciliation,
  ReconciliationFigures,
  ReconciliationRules,
  StatementMapping,
  SuspenseItem,
  UserRef,
} from '../../types/bank'

/** Test data only: a reconciliation shaped like the October statement of the GBP operating account (11 rows, 1 duplicate). */

export const harriet = makeMe(21, 'harriet.lowe', 'Harriet Lowe', ['bank.read', 'bank.statements.import', 'bank.reconciliations.prepare', 'bank.accounts.manage', 'gl.account_recs.prepare'])
export const richard = makeMe(22, 'richard.ashworth', 'Richard Ashworth', ['bank.read', 'bank.reconciliations.approve', 'gl.account_recs.review'])
export const noBank = makeMe(40, 'owen.price', 'Owen Price', [])

export const userRef = (id: number, name: string): UserRef => ({ id, full_name: name, job_title: 'Finance' })
export const harrietRef = userRef(21, 'Harriet Lowe')
export const richardRef = userRef(22, 'Richard Ashworth')

export const gl1010 = { id: 10, code: '1010', name: 'Bank - GBP operating account' }
export const rules: ReconciliationRules = {
  date_tolerance_days: 3,
  fee_keywords: 'FEE,CHARGE',
  fee_account: { id: 65, code: '6500', name: 'Bank charges' },
  suspense_account: { id: 29, code: '2900', name: 'Suspense' },
}
export const bankAccountRef: BankAccountRef = { id: 1, code: 'BA-UK-GBP-01', name: 'GBP operating account', currency_code: 'GBP', gl_account: gl1010 }

const row = (n: number, txn: string, date: string, reference: string, amount: number, extra: Partial<ReconStatementRow> = {}): ReconStatementRow => ({
  id: 100 + n,
  row_number: n,
  bank_txn_id: txn,
  txn_date: date,
  reference,
  amount_minor: amount,
  status: 'unmatched',
  duplicate_of_id: null,
  ...extra,
})

export const rows: ReconStatementRow[] = [
  row(1, 'BT-1001', '2026-10-02', 'HARBOUR RETAIL INV-UK-1187', 7200000, { status: 'matched' }),
  row(2, 'BT-1002', '2026-10-06', 'PAY-UK-3301 KESTREL SCAFFOLDING', -3690000, { status: 'matched' }),
  row(3, 'BT-1002', '2026-10-06', 'PAY-UK-3301 KESTREL SCAFFOLDING', -3690000, { status: 'duplicate', duplicate_of_id: 102 }),
  row(4, 'BT-1003', '2026-10-14', 'PAY-UK-3320 NORTHGATE PLANT', -1464000),
  row(5, 'BT-1004', '2026-10-19', 'BACS CREDIT 77812', 480000),
  row(6, 'BT-1005', '2026-10-26', 'PAY-UK-3310 RHEINSTAHL EUR125000.00 FX0.8700', -21750000, { status: 'matched' }),
  row(7, 'BT-1006', '2026-10-26', 'INTL PAYMENT CHARGE PAY-UK-3310', -5000),
  row(8, 'BT-1007', '2026-10-28', 'PAYROLL-UK-2026-10 BACS', -1732574, { status: 'matched' }),
  row(9, 'BT-1008', '2026-10-30', 'PAY-UK-3312 OKAFOR SITE SERVICES', -1750000, { status: 'matched' }),
  row(10, 'BT-1009', '2026-10-30', 'THAMESIDE PROPERTY APP 7', 95000000),
  row(11, 'BT-1010', '2026-10-31', 'ACCOUNT MAINTENANCE FEE OCT', -9000),
]

const line = (n: number, date: string, reference: string, amount: number, extra: Partial<ReconLedgerLine> = {}): ReconLedgerLine => ({
  ledger_entry_id: 200 + n,
  gl_date: date,
  reference,
  description: `Ledger line L${n}`,
  amount_minor: amount,
  currency_code: 'GBP',
  journal: { id: 900 + n, journal_number: `MJ-UK-2026-10-000${n}` },
  source_document: null,
  bank_ref: null,
  ...extra,
})

export const ledgerLines: ReconLedgerLine[] = [
  line(1, '2026-10-02', 'INV-UK-1187', 7200000),
  line(2, '2026-10-06', 'PAY-UK-3301', -3690000),
  line(3, '2026-10-14', 'PAY-UK-3302', -1464000),
  line(4, '2026-10-26', 'PAY-UK-3310', -21750000, { source_document: { type: 'supplier_payment', id: 40, number: 'PAY-UK-3310' } }),
  line(5, '2026-10-28', 'PAYROLL-UK-2026-10', -1732574),
  line(6, '2026-10-30', 'PAY-UK-3312', -1750000),
  line(7, '2026-10-30', 'INV-UK-1195', 95000000),
  line(8, '2026-10-30', 'PAY-UK-3315', -2520000),
  line(9, '2026-10-31', 'INV-UK-1179', 1960000),
]

const autoMatch = (id: number, bankId: number, lineId: number): ReconMatch => ({
  id,
  match_type: 'auto',
  rule: 'R1',
  reason: null,
  status: 'active',
  bank_transaction_ids: [bankId],
  ledger_entry_ids: [lineId],
  created_by: harrietRef,
  created_at: '2026-10-31T09:00:00Z',
  reversed_by: null,
  reversed_at: null,
  reversal_reason: null,
  allowed_actions: [],
})

export const autoMatches: ReconMatch[] = [autoMatch(1, 101, 201), autoMatch(2, 102, 202), autoMatch(3, 106, 204), autoMatch(4, 108, 205), autoMatch(5, 109, 206)]

const exception = (id: number, type: ReconException['exception_type'], rule: ReconException['rule'], status: ReconException['status'], bank: number | null, ledgerLine: number | null, amount: number, extra: Partial<ReconException> = {}): ReconException => ({
  id,
  exception_type: type,
  rule,
  status,
  bank_transaction_id: bank,
  ledger_entry_id: ledgerLine,
  amount_minor: amount,
  resolution: null,
  adjustment_id: null,
  match_id: null,
  resolved_by: null,
  resolved_at: null,
  note: null,
  allowed_actions: [],
  ...extra,
})

export const openExceptions: ReconException[] = [
  exception(1, 'duplicate_import', 'R0', 'excluded', 103, null, -3690000, { resolution: 'Repeats BT-1002 (row 2)' }),
  exception(2, 'reference_mismatch', 'R2', 'open', 104, 203, -1464000, { allowed_actions: ['confirm', 'reject'] }),
  exception(3, 'reference_mismatch', 'R2', 'open', 110, 207, 95000000, { allowed_actions: ['confirm', 'reject'] }),
  exception(4, 'bank_fee', 'R3', 'open', 107, null, -5000),
  exception(5, 'bank_fee', 'R3', 'open', 111, null, -9000),
  exception(6, 'unmatched_bank', 'R4', 'open', 105, null, 480000),
  exception(7, 'unpresented_payment', 'R5', 'timing', null, 208, -2520000),
  exception(8, 'deposit_in_transit', 'R5', 'timing', null, 209, 1960000),
]

export const openFigures: ReconciliationFigures = {
  currency_code: 'GBP',
  is_snapshot: false,
  statement_closing_balance_minor: 322279426,
  ledger_balance_before_adjustments_minor: 321253426,
  adjustments_minor: 0,
  adjusted_ledger_balance_minor: 321253426,
  unadjusted_difference_minor: 1026000,
  unpresented_payments_minor: 2520000,
  deposits_in_transit_minor: 1960000,
  reconciled_bank_balance_minor: 321719426,
  unreconciled_difference_minor: 466000,
  statement_rows_imported: 11,
  duplicate_rows_excluded: 1,
  auto_matched_pairs: 5,
  reference_mismatch_count: 2,
  bank_fee_rows: 2,
  bank_fees_minor: 14000,
  unmatched_bank_rows: 1,
  unmatched_bank_minor: 480000,
  unpresented_payment_count: 1,
  deposit_in_transit_count: 1,
}

export const finalFigures: ReconciliationFigures = {
  ...openFigures,
  adjustments_minor: 466000,
  adjusted_ledger_balance_minor: 321719426,
  unreconciled_difference_minor: 0,
}

export function makeRec(overrides: Partial<Reconciliation> = {}): Reconciliation {
  return {
    id: 7,
    company_id: 1,
    session_number: 'REC-UK-2026-0001',
    bank_account: bankAccountRef,
    statement_id: 5,
    statement_reference: 'STMT-2026-10',
    period_start: '2026-10-01',
    period_end: '2026-10-31',
    status: 'in_progress',
    prepared_by: harrietRef,
    created_at: '2026-10-31T09:00:00Z',
    signed_off_by: null,
    signed_off_at: null,
    unreconciled_difference_minor: 466000,
    open_exceptions: 5,
    figures: openFigures,
    rules,
    rows,
    ledger_lines: ledgerLines,
    matches: autoMatches,
    exceptions: openExceptions,
    adjustments: [],
    submitted_by: null,
    submitted_at: null,
    signoff_rejection: null,
    allowed_actions: ['run_matching', 'manual_match', 'decide_proposal', 'propose_adjustment', 'submit'],
    ...overrides,
  }
}

export const mapping: StatementMapping = {
  id: 3,
  bank_account_id: 1,
  name: 'Standard CSV (Transaction ID, Date, Reference, Amount)',
  has_header: true,
  delimiter: ',',
  date_format: 'YYYY-MM-DD',
  col_bank_txn_id: 'Transaction ID',
  col_date: 'Date',
  col_reference: 'Reference',
  col_amount: 'Amount',
  col_debit: null,
  col_credit: null,
}

export const accountSummary: BankAccountSummary = {
  id: 1,
  company_id: 1,
  code: 'BA-UK-GBP-01',
  name: 'GBP operating account',
  bank_name: 'Synthetic Bank plc (demo)',
  masked_account_number: 'SYN-****0481',
  currency_code: 'GBP',
  purpose: 'operating',
  gl_account: gl1010,
  is_active: true,
  opened_on: '2024-01-15',
  ledger_balance_minor: 321253426,
  last_reconciled_period_end: '2026-09-30',
  allowed_actions: ['edit', 'manage_mappings'],
}

export const accountDetail: BankAccountDetail = { ...accountSummary, rules, mappings: [mapping], statements: [], reconciliations: [] }

export const statementSummary: BankStatementSummary = {
  id: 5,
  company_id: 1,
  bank_account: bankAccountRef,
  statement_reference: 'STMT-2026-10',
  period_start: '2026-10-01',
  period_end: '2026-10-31',
  opening_balance_minor: 250000000,
  closing_balance_minor: 322279426,
  currency_code: 'GBP',
  file_name: 'october.csv',
  rows_imported: 11,
  duplicates_excluded: 1,
  imported_by: harrietRef,
  imported_at: '2026-10-31T08:00:00Z',
  reconciliation: null,
}

export const adjustment: ReconAdjustment = {
  id: 11,
  kind: 'bank_charges',
  gl_date: '2026-10-31',
  total_minor: 14000,
  status: 'pending_approval',
  prepared_by: harrietRef,
  prepared_at: '2026-10-31T10:00:00Z',
  approved_by: null,
  approved_at: null,
  rejected_by: null,
  rejected_at: null,
  rejection_reason: null,
  journal: null,
  lines: [
    { line_number: 1, account: rules.fee_account, side: 'Dr', amount_minor: 5000, bank_ref: 'BT-1006' },
    { line_number: 2, account: gl1010, side: 'Cr', amount_minor: 5000, bank_ref: 'BT-1006' },
    { line_number: 3, account: rules.fee_account, side: 'Dr', amount_minor: 9000, bank_ref: 'BT-1010' },
    { line_number: 4, account: gl1010, side: 'Cr', amount_minor: 9000, bank_ref: 'BT-1010' },
  ],
  allowed_actions: [],
}

export const suspenseItem: SuspenseItem = {
  id: 31,
  company_id: 1,
  bank_account: bankAccountRef,
  bank_transaction: { id: 105, bank_txn_id: 'BT-1004', txn_date: '2026-10-19', reference: 'BACS CREDIT 77812' },
  session: { id: 7, session_number: 'REC-UK-2026-0001' },
  amount_minor: 480000,
  currency_code: 'GBP',
  opened_on: '2026-10-31',
  age_days: 17,
  status: 'open',
  journal: { id: 950, journal_number: 'BK-UK-2026-10-0002' },
  clearance: null,
  allowed_actions: ['prepare_clearance'],
}
