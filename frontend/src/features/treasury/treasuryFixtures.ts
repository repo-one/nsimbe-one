import { makeMe } from '../../test/glFixtures'
import type { BankAccountSummary } from '../../types/bank'
import type {
  CashPosition,
  Contract,
  ContractFxSummary,
  ContractSummary,
  FxRevaluationItem,
  FxTransaction,
  IntercompanyTransaction,
  Revaluation,
  RevaluationPreview,
  TreasuryJournalLine,
  UserRef,
} from '../../types/treasury'

/**
 * Test data only: neutral illustrative numbers and identifiers. Nothing here is a figure, rate, date or identifier of the frozen bar.
 */

const READ = ['fx.read', 'fx.rates.read', 'contracts.read', 'ar.read', 'ap.read', 'bank.read']

/** Prepares revaluations, FX transactions and intercompany transfers; manages rates and contracts. */
export const treasurer = makeMe(61, 'tessa.lindqvist', 'Tessa Lindqvist', [...READ, 'fx.rates.manage', 'fx.revaluations.prepare', 'treasury.transactions.prepare', 'treasury.intercompany.prepare', 'contracts.manage'], true)
/** Approves everything. */
export const approver = makeMe(62, 'felix.brandt', 'Felix Brandt', [...READ, 'fx.revaluations.approve', 'treasury.transactions.approve', 'treasury.intercompany.approve'], true)
export const readOnly = makeMe(63, 'ada.nyman', 'Ada Nyman', ['fx.read', 'contracts.read'], true)
export const noTreasury = makeMe(64, 'owen.price', 'Owen Price', [])

export const user = (id: number, full_name: string): UserRef => ({ id, full_name, job_title: 'Treasury' })
export const tessaRef = user(61, 'Tessa Lindqvist')
export const felixRef = user(62, 'Felix Brandt')

export const line = (n: number, code: string, name: string, side: 'Dr' | 'Cr', currency: string, txn: number, rate: string, functional: number, extra: Partial<TreasuryJournalLine> = {}): TreasuryJournalLine => ({
  line_number: n,
  account_code: code,
  account_name: name,
  side,
  currency_code: currency,
  transaction_amount_minor: txn,
  exchange_rate: rate,
  functional_amount_minor: functional,
  counterparty_type: null,
  counterparty_code: null,
  reference: null,
  ...extra,
})

// ---- Revaluation (a USD bank item gains, a USD creditor grows = loss) ------------------------------------------------------

export const reval1: FxRevaluationItem = {
  item_number: 1,
  item_kind: 'bank',
  account_code: '1030',
  account_name: 'Bank - USD',
  currency_code: 'USD',
  bank_account_code: 'BA-UK-USD-09',
  counterparty_type: null,
  counterparty_code: null,
  counterparty_name: null,
  reference: 'BA-UK-USD-09',
  linked_document: null,
  transaction_balance_minor: 1_000_000,
  carrying_minor: 780_000,
  closing_rate: '0.7900',
  revalued_minor: 790_000,
  unrealised_fx_minor: 10_000,
  item_journal_line_number: 1,
  fx_journal_line_number: 2,
}

export const reval2: FxRevaluationItem = {
  item_number: 2,
  item_kind: 'creditor',
  account_code: '2100',
  account_name: 'Trade payables',
  currency_code: 'USD',
  bank_account_code: null,
  counterparty_type: 'supplier',
  counterparty_code: 'SUP-DEMO-9',
  counterparty_name: 'Demo Supplier Inc',
  reference: 'DS-0042',
  linked_document: { type: 'supplier_invoice', id: 77, number: 'DS-0042' },
  transaction_balance_minor: -200_000,
  carrying_minor: -156_000,
  closing_rate: '0.7900',
  revalued_minor: -158_000,
  unrealised_fx_minor: -2_000,
  item_journal_line_number: 3,
  fx_journal_line_number: 4,
}

export const revalLines: TreasuryJournalLine[] = [
  line(1, '1030', 'Bank - USD', 'Dr', 'USD', 0, '0.7900', 10_000, { reference: 'BA-UK-USD-09' }),
  line(2, '7200', 'Unrealised FX', 'Cr', 'GBP', 10_000, '1.0000', 10_000, { reference: 'BA-UK-USD-09' }),
  line(3, '7200', 'Unrealised FX', 'Dr', 'GBP', 2_000, '1.0000', 2_000, { reference: 'DS-0042' }),
  line(4, '2100', 'Trade payables', 'Cr', 'USD', 0, '0.7900', 2_000, { counterparty_type: 'supplier', counterparty_code: 'SUP-DEMO-9', reference: 'DS-0042' }),
]

export const preview: RevaluationPreview = {
  company_id: 1,
  period: { id: 1001, name: 'Dec 2025', start_date: '2025-12-01', end_date: '2025-12-31', status: 'open' },
  revaluation_date: '2025-12-31',
  functional_currency: 'GBP',
  items: [reval1, reval2],
  items_count: 2,
  total_gain_minor: 10_000,
  total_loss_minor: 2_000,
  net_unrealised_minor: 8_000,
  journal_lines: revalLines,
  total_debit_minor: 12_000,
  total_credit_minor: 12_000,
  anomalies: [],
}

export const revaluation: Revaluation = {
  id: 5,
  company_id: 1,
  revaluation_number: 'FXR-UK-2025-12-01',
  period: preview.period,
  revaluation_date: '2025-12-31',
  status: 'proposed',
  functional_currency: 'GBP',
  items_count: 2,
  total_gain_minor: 10_000,
  total_loss_minor: 2_000,
  net_unrealised_minor: 8_000,
  journal: { id: 90, journal_number: 'FX-UK-2025-12-0001' },
  journal_status: 'pending_approval',
  prepared_by: tessaRef,
  prepared_at: '2026-01-05T09:00:00Z',
  allowed_actions: ['approve', 'reject'],
  items: [reval1, reval2],
  journal_lines: revalLines,
  total_debit_minor: 12_000,
  total_credit_minor: 12_000,
  approved_by: null,
  approved_at: null,
  posted_at: null,
  rejected_by: null,
  rejected_at: null,
  rejection_reason: null,
}

// ---- Bank accounts, cash, FX transactions, intercompany ---------------------------------------------------------------

export const bankAccount = (id: number, code: string, currency: string, glCode: string, balance: number, extra: Partial<BankAccountSummary> = {}): BankAccountSummary => ({
  id,
  company_id: 1,
  code,
  name: `${currency} account ${id}`,
  bank_name: 'Synthetic Bank plc (demo)',
  masked_account_number: `SYN-****0${id}00`,
  currency_code: currency,
  purpose: currency === 'GBP' ? 'operating' : 'foreign_currency',
  gl_account: { id: id + 100, code: glCode, name: `Bank - ${currency}` },
  is_active: true,
  opened_on: '2024-01-01',
  ledger_balance_minor: balance,
  last_reconciled_period_end: null,
  allowed_actions: [],
  ...extra,
})

export const gbpBank = bankAccount(11, 'BA-UK-GBP-09', 'GBP', '1010', 5_000_000)
export const usdBank = bankAccount(12, 'BA-UK-USD-09', 'USD', '1030', 1_000_000)
export const gbpBank2 = bankAccount(13, 'BA-UK-GBP-08', 'GBP', '1011', 300_000)

export const cashPosition = (scope: 'company' | 'group', extra: Partial<CashPosition> = {}): CashPosition => ({
  scope,
  as_at: '2026-01-31',
  group_currency: 'GBP',
  group_total_minor: scope === 'group' ? 7_100_000 : null,
  missing_rates: [],
  companies: [
    {
      company: { id: 1, code: 'MCUK', short_name: 'Marrenby UK' },
      functional_currency: 'GBP',
      accounts: [
        { bank_account: { id: 11, code: 'BA-UK-GBP-09', name: 'GBP account 11', currency_code: 'GBP', gl_account_code: '1010' }, balance_minor: 5_000_000, carrying_minor: 5_000_000, latest_statement_closing_minor: 4_900_000, latest_statement_date: '2026-01-30', last_reconciled_period_end: '2025-12-31' },
        { bank_account: { id: 12, code: 'BA-UK-USD-09', name: 'USD account 12', currency_code: 'USD', gl_account_code: '1030' }, balance_minor: 1_000_000, carrying_minor: 790_000, latest_statement_closing_minor: null, latest_statement_date: null, last_reconciled_period_end: null },
      ],
      total_functional_minor: 5_790_000,
      rate_to_group: null,
      total_group_minor: scope === 'group' ? 5_790_000 : null,
    },
  ],
  ...extra,
})

export const fxTransaction: FxTransaction = {
  id: 8,
  company_id: 1,
  transaction_number: 'FXT-UK-2026-0900',
  trade_date: '2026-01-15',
  sell_bank_account: { id: 11, code: 'BA-UK-GBP-09', name: 'GBP account 11', currency_code: 'GBP' },
  sell_currency: 'GBP',
  sell_amount_minor: 790_000,
  buy_bank_account: { id: 12, code: 'BA-UK-USD-09', name: 'USD account 12', currency_code: 'USD' },
  buy_currency: 'USD',
  buy_amount_minor: 1_000_000,
  sell_rate: '1.0000',
  buy_rate: '0.7850',
  realised_fx_minor: -5_000,
  realised_fx_direction: 'loss',
  reference: 'Demo conversion',
  status: 'pending_approval',
  journal: null,
  prepared_by: tessaRef,
  prepared_at: '2026-01-15T10:00:00Z',
  allowed_actions: ['approve', 'reject'],
  functional_currency: 'GBP',
  posted_at: null,
  journal_lines: [
    line(1, '1030', 'Bank - USD', 'Dr', 'USD', 1_000_000, '0.7850', 785_000),
    line(2, '7100', 'Realised FX', 'Dr', 'GBP', 5_000, '1.0000', 5_000),
    line(3, '1010', 'Bank - GBP', 'Cr', 'GBP', 790_000, '1.0000', 790_000),
  ],
  total_debit_minor: 790_000,
  total_credit_minor: 790_000,
  approved_by: null,
  approved_at: null,
  rejected_by: null,
  rejected_at: null,
  rejection_reason: null,
}

export const intercompany: IntercompanyTransaction = {
  id: 3,
  ic_number: 'IC-2026-0900',
  transaction_date: '2026-01-20',
  currency_code: 'USD',
  amount_minor: 250_000,
  description: 'Demo funding',
  status: 'pending_approval',
  from_side: { company: { id: 1, code: 'MCUK', short_name: 'Marrenby UK' }, functional_currency: 'GBP', bank_account: { id: 12, code: 'BA-UK-USD-09', name: 'USD account 12', currency_code: 'USD' }, functional_amount_minor: 197_500, rate: '0.7900', journal: null },
  to_side: { company: { id: 2, code: 'MIEG', short_name: 'Marrenby Europe' }, functional_currency: 'EUR', bank_account: { id: 31, code: 'BA-EU-USD-09', name: 'USD account 31', currency_code: 'USD' }, functional_amount_minor: 228_000, rate: '0.9120', journal: null },
  agreement: null,
  posted_at: null,
  prepared_by: tessaRef,
  prepared_at: '2026-01-20T10:00:00Z',
  allowed_actions: ['approve', 'reject'],
  journals: [
    { company: { id: 1, code: 'MCUK', short_name: 'Marrenby UK' }, functional_currency: 'GBP', lines: [line(1, '1300', 'Intercompany receivable', 'Dr', 'GBP', 197_500, '1.0000', 197_500), line(2, '1030', 'Bank - USD', 'Cr', 'USD', 250_000, '0.7900', 197_500)], total_debit_minor: 197_500, total_credit_minor: 197_500 },
    { company: { id: 2, code: 'MIEG', short_name: 'Marrenby Europe' }, functional_currency: 'EUR', lines: [line(1, '1030', 'Bank - USD', 'Dr', 'USD', 250_000, '0.9120', 228_000), line(2, '2300', 'Intercompany payable', 'Cr', 'EUR', 228_000, '1.0000', 228_000)], total_debit_minor: 228_000, total_credit_minor: 228_000 },
  ],
  approved_by: null,
  approved_at: null,
  rejected_by: null,
  rejected_at: null,
  rejection_reason: null,
}

// ---- Contracts --------------------------------------------------------------------------------------------------------------

export const contractSummary: ContractSummary = {
  id: 4,
  company_id: 1,
  contract_number: 'CT-UK-2025-900',
  customer: { id: 8, code: 'CUS-DEMO', name: 'Demo Customer BV' },
  project: { id: 3, code: 'DMO', name: 'Demo Project' },
  title: 'Demo works',
  currency_code: 'USD',
  contract_value_minor: 1_000_000,
  signed_on: '2025-06-02',
  signing_rate: '0.7700',
  status: 'active',
  milestones_count: 2,
  milestones_linked_count: 0,
  created_by: tessaRef,
  created_at: '2025-06-03T09:00:00Z',
  billing_basis: 'milestones',
  retention_rate: '0.00',
  retention_release_1_share: '50.00',
  defects_period_months: 12,
  expected_completion_on: null,
}

export const contract: Contract = {
  ...contractSummary,
  allowed_actions: ['link_invoice'],
  milestones: [
    { id: 41, code: 'A1', description: 'First stage', share_percent: '40.00', amount_minor: 400_000, customer_invoice: null, linked_by: null, linked_at: null, planned_on: null },
    { id: 42, code: 'A2', description: 'Second stage', share_percent: '60.00', amount_minor: 600_000, customer_invoice: null, linked_by: null, linked_at: null, planned_on: null },
  ],
}

/** 17 figures with distinct neutral values (1111, 2222 ...), so a mislabelled figure shows up. */
export const fxSummary: ContractFxSummary = {
  contract_id: 4,
  contract_number: 'CT-UK-2025-900',
  as_at: '2025-12-31',
  currency_code: 'USD',
  functional_currency: 'GBP',
  signing_rate: '0.7700',
  closing_rate: '0.7900',
  contract_value_eur_minor: 111_100,
  contract_gbp_at_signing_reference_minor: 222_200,
  m1_invoiced_eur_minor: 333_300,
  m1_invoiced_gbp_minor: 444_400,
  receipt_eur_minor: 555_500,
  receipt_gbp_at_0_8710_minor: 666_600,
  debtor_cleared_at_carrying_rate_minor: 777_700,
  realised_fx_minor: -8_800,
  open_debtor_at_31_oct_eur_minor: 999_900,
  open_debtor_carrying_before_revaluation_minor: 101_010,
  open_debtor_revalued_at_0_8725_minor: 121_210,
  unrealised_fx_on_debtor_minor: 1_300,
  unbilled_contract_value_eur_minor: 141_400,
  unbilled_exposure_at_signing_rate_minor: 151_500,
  unbilled_exposure_at_closing_rate_minor: 161_600,
  fx_movement_on_unbilled_exposure_since_signing_not_posted_minor: 1_700,
  recognised_fx_from_contract_in_october_minor: -7_500,
}
