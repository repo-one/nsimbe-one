import type {
  AdjustmentKind,
  AdjustmentStatus,
  BankPurpose,
  BsrSource,
  BsrStatus,
  ExceptionStatus,
  ExceptionType,
  MatchRule,
  ReconciliationStatus,
  SuspenseStatus,
} from '../../types/bank'

export const SYNTHETIC_NOTE =
  'Bank names and account numbers are synthetic demonstration data. They are not real banks or real accounts, and no bank is contacted.'

export const PURPOSE_LABEL: Record<BankPurpose, string> = {
  operating: 'Operating',
  payroll: 'Payroll',
  deposit: 'Deposit',
  foreign_currency: 'Foreign currency',
}

export const RECON_STATUS_LABEL: Record<ReconciliationStatus, string> = {
  in_progress: 'In progress',
  pending_signoff: 'Awaiting sign-off',
  closed: 'Closed',
}

export const EXCEPTION_LABEL: Record<ExceptionType, string> = {
  duplicate_import: 'Duplicate imports (R0)',
  reference_mismatch: 'Reference mismatches (R2 proposals)',
  bank_fee: 'Bank fees (R3)',
  unmatched_bank: 'Unmatched bank items (R4)',
  unpresented_payment: 'Unpresented payments (R5)',
  deposit_in_transit: 'Deposits in transit (R5)',
  currency_mismatch: 'Currency mismatches',
}

export const EXCEPTION_SINGULAR: Record<ExceptionType, string> = {
  duplicate_import: 'Duplicate import',
  reference_mismatch: 'Reference mismatch',
  bank_fee: 'Bank fee',
  unmatched_bank: 'Unmatched bank item',
  unpresented_payment: 'Unpresented payment',
  deposit_in_transit: 'Deposit in transit',
  currency_mismatch: 'Currency mismatch',
}

export const EXCEPTION_ORDER: ExceptionType[] = [
  'duplicate_import',
  'reference_mismatch',
  'bank_fee',
  'unmatched_bank',
  'unpresented_payment',
  'deposit_in_transit',
  'currency_mismatch',
]

export const EXCEPTION_STATUS_LABEL: Record<ExceptionStatus, string> = {
  open: 'Open',
  resolved: 'Resolved',
  excluded: 'Excluded',
  timing: 'Timing difference',
  superseded: 'Superseded',
}

export const MATCH_RULE_LABEL: Record<MatchRule, string> = {
  R1: 'Auto match (R1)',
  manual: 'Manual match',
  R2_confirmed: 'Confirmed proposal (R2)',
  adjustment: 'Adjustment journal',
}

export const ADJUSTMENT_LABEL: Record<AdjustmentKind, string> = {
  bank_charges: 'Bank charges journal',
  suspense: 'Unidentified items to suspense journal',
}

export const ADJUSTMENT_STATUS_LABEL: Record<AdjustmentStatus, string> = {
  pending_approval: 'Awaiting approval',
  posted: 'Posted',
  rejected: 'Rejected',
}

export const SUSPENSE_STATUS_LABEL: Record<SuspenseStatus, string> = {
  open: 'Open',
  pending_clearance: 'Clearance awaiting approval',
  cleared: 'Cleared',
}

export const BSR_SOURCE_LABEL: Record<BsrSource, string> = {
  bank_reconciliation: 'Closed bank reconciliation',
  sub_ledger: 'Sub-ledger',
  suspense_register: 'Suspense register',
  manual: 'Manual figure',
}

export const BSR_STATUS_LABEL: Record<BsrStatus, string> = {
  prepared: 'Prepared, awaiting review',
  reviewed: 'Reviewed',
  rejected: 'Rejected',
}

/** In words, never by sign or colour alone. */
export const flowWord = (minor: number): string => (minor < 0 ? 'money out' : 'money in')
