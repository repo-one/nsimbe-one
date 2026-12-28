// Day 5 FX and Treasury: request and response shapes, from docs/architecture/day-05-plan.md "API contract" and ACs 1, 5-12.
//
// THE DAY 5 API (P6) MUST CONFORM TO THIS FILE. Conventions are those of Days 2-4:
//  - lists are `{items, total}` (`Page<T>`), paged with `limit`/`offset`;
//  - money is an integer number of minor units in `*_minor` fields (never a float, never a string), in the currency named
//    beside it. Signed fields say so: "Dr +" means debit positive / credit negative (ledger convention). Fields that
//    are magnitudes (`*_gain_minor`, `*_loss_minor`, receipts, payments) are >= 0;
//  - rates are 4 dp TEXT ("0.8650"), GBP per 1 EUR style: `from_currency` -> `to_currency`, "1 from = rate to";
//  - percentages are 2 dp TEXT ("40.00");
//  - dates are "YYYY-MM-DD", timestamps ISO 8601 UTC;
//  - `allowed_actions: string[]` is computed by the server from the caller's permissions in the record's company,
//    the record's status and segregation of duties. The UI shows an action only when it is listed;
//  - a journal link is `{id, journal_number} | null` (`journal_number` is null until the journal is posted);
//  - "gain" and "loss" follow CONVENTIONS section 5. For a signed Dr + adjustment, a positive value is ALWAYS a gain and a
//    negative value ALWAYS a loss (an asset worth more is a Dr gain; a liability that grows is a Cr increase = negative = loss);
//  - errors use the Day 1 envelope `{detail: {code, message}}`. Codes the UI relies on: `rate_not_found` (message names
//    the pair and date), `revaluation_stale` (409), `segregation_of_duties` (403), `insufficient_funds`,
//    `period_not_open`, `invalid_status`, `forbidden`, `subledger_journal` (409).

import type { ApprovalItem, DocRef, FxDirection, JournalLink, Page, UserRef } from './ap'
import type { Currency } from './api'

export type { DocRef, FxDirection, JournalLink, Page, UserRef }

export interface CodeRef {
  id: number
  code: string
  name: string
}

export interface CompanyCodeRef {
  id: number
  code: string
  short_name: string
}

// ---- Currencies and rates (AC1) -------------------------------------------------------------------------------------

/** `GET /currencies`: the Day 1 currency plus which entities use it as their functional currency. */
export interface CurrencyInfo extends Currency {
  /** Entities whose functional currency this is (empty when none). */
  functional_for: CompanyCodeRef[]
}

export type RateType = 'daily' | 'closing'
/** `synthetic_bar` shown "Synthetic (bar)", `synthetic_demo` "Synthetic (demo)", `manual` "Entered". */
export type RateSource = 'synthetic_bar' | 'synthetic_demo' | 'manual'

/**
 * `GET /exchange-rates` item (the Day 3 response plus `created_by`). Filters: `from`, `to` (currency codes),
 * `date_from`, `date_to`, `rate_type`, `source`, `limit`, `offset`. Newest date first, then pair.
 */
export interface FxRate {
  id: number
  from_currency: string
  to_currency: string
  rate_date: string
  /** 4 dp text. */
  rate: string
  rate_type: RateType
  source: RateSource
  /** True for every source (no live market data exists); `manual` rates are labelled "Entered". */
  is_synthetic: boolean
  /** Who entered a `manual` rate; null for seeded rates. */
  created_by: UserRef | null
}

/** `POST /exchange-rates` (201 -> FxRate). Source is set to `manual` by the server. Duplicate pair + date -> 409. Rates are insert-only. */
export interface FxRateInput {
  from_currency: string
  to_currency: string
  rate_date: string
  rate_type: RateType
  /** Positive, at most 4 dp, sent as text. */
  rate: string
}

// ---- FX position items (AC5) and revaluation items (AC6) ----------------------------------------------------------

export type FxItemKind = 'bank' | 'debtor' | 'creditor' | 'intercompany' | 'other'
export type CounterpartyKind = 'customer' | 'supplier' | 'contractor'

/** The open sub-ledger document an item belongs to, when its reference is one. */
export interface LinkedDocument {
  type: 'supplier_invoice' | 'supplier_credit_note' | 'customer_invoice'
  id: number
  number: string
}

/**
 * One foreign-currency monetary item of the FX position (`calculate_fx_position`). Bank item: one per bank account
 * whose currency is not the functional currency (`bank_account_code` set, `reference` = the bank account code).
 * Other item: one per (account, currency, counterparty, line reference).
 */
export interface FxPositionItem {
  item_kind: FxItemKind
  account_code: string
  account_name: string
  currency_code: string
  bank_account_code: string | null
  counterparty_type: CounterpartyKind | null
  counterparty_code: string | null
  counterparty_name: string | null
  reference: string | null
  linked_document: LinkedDocument | null
  /** Signed, Dr +, in `currency_code`: sum of the signed transaction amounts of the ledger lines. */
  transaction_balance_minor: number
  /** Signed, Dr +, in the functional currency: sum of the signed functional amounts (revaluation lines included). */
  carrying_minor: number
}

/**
 * An FX position item revalued at the period-end closing rate. `unrealised_fx_minor` is revalued - carrying,
 * signed Dr + (positive = gain, negative = loss); it is the `adjustment_minor` of `fx_revaluation_lines`.
 * `item_number` is the item's position in the revaluation (1-based; the order is account code, counterparty code, reference).
 */
export interface FxRevaluationItem extends FxPositionItem {
  item_number: number
  /** The `exchange_rates` closing rate for the pair on the revaluation date (looked up, not typed), 4 dp text. */
  closing_rate: string
  /** HALF_UP(transaction_balance_minor x closing_rate), signed Dr +, functional currency. */
  revalued_minor: number
  /** Signed Dr + functional adjustment. 0 means the item produces no journal lines. */
  unrealised_fx_minor: number
  /** Line numbers of this item's pair of lines in the revaluation journal (null for an item with no adjustment, or before it exists). */
  item_journal_line_number: number | null
  fx_journal_line_number: number | null
}

// ---- Journal lines of the FX journals --------------------------------------------------------------------------------

/** A journal line as the FX screens show it (revaluation, FX transaction, intercompany). Revaluation lines on a foreign item carry `transaction_amount_minor` 0. */
export interface TreasuryJournalLine {
  line_number: number
  account_code: string
  account_name: string
  side: 'Dr' | 'Cr'
  currency_code: string
  /** Always >= 0 (the side says the direction). 0 on a revaluation line of a foreign item. */
  transaction_amount_minor: number
  exchange_rate: string
  /** Always >= 0 (the side says the direction). */
  functional_amount_minor: number
  counterparty_type: CounterpartyKind | null
  counterparty_code: string | null
  reference: string | null
}

// ---- Revaluation (AC6) ------------------------------------------------------------------------------------------------

export type RevaluationStatus = 'proposed' | 'posted' | 'rejected'
export type RevaluationAction = 'approve' | 'reject'

export interface PeriodRef {
  id: number
  name: string
  start_date: string
  end_date: string
  status: 'future' | 'open' | 'closed'
}

/** `POST /fx-revaluations/preview` `{company_id, period_id}` -> nothing is saved. A missing closing rate is the error `rate_not_found` naming the pair. */
export interface RevaluationPreviewInput {
  company_id: number
  period_id: number
}

export interface RevaluationPreview {
  company_id: number
  period: PeriodRef
  /** The period's end date; also the GL date of the journal. */
  revaluation_date: string
  functional_currency: string
  /** Every item revalued, including items whose adjustment is 0. */
  items: FxRevaluationItem[]
  items_count: number
  /** Sum of positive adjustments (>= 0). */
  total_gain_minor: number
  /** Sum of the magnitude of negative adjustments (>= 0). */
  total_loss_minor: number
  /** total_gain_minor - total_loss_minor, signed (gain +). */
  net_unrealised_minor: number
  /** The lines the journal will carry: a pair per item with a non-zero adjustment, debit line first. */
  journal_lines: TreasuryJournalLine[]
  total_debit_minor: number
  total_credit_minor: number
  /** Ledger entries left out of an item (reported, not hidden), e.g. a bank entry in another currency. */
  anomalies: string[]
}

/** `POST /fx-revaluations` takes the same body as the preview and returns 201 with the `Revaluation` (status `proposed`). */
export type RevaluationCreateInput = RevaluationPreviewInput

/** `GET /fx-revaluations?company_id=&status=&limit=&offset=` item. */
export interface RevaluationSummary {
  id: number
  company_id: number
  /** `FXR-{UK|EU|ME}-{YYYY}-{MM}-{NN}`. */
  revaluation_number: string
  period: PeriodRef
  revaluation_date: string
  status: RevaluationStatus
  functional_currency: string
  items_count: number
  total_gain_minor: number
  total_loss_minor: number
  /** Signed, gain +. */
  net_unrealised_minor: number
  journal: JournalLink
  /** The ledger status of the journal: pending_approval, posted or rejected. */
  journal_status: 'pending_approval' | 'posted' | 'rejected'
  prepared_by: UserRef
  prepared_at: string
  allowed_actions: RevaluationAction[]
}

/** `GET /fx-revaluations/{id}`; approve and reject (`POST .../approve`, `POST .../reject {reason}`) return this. */
export interface Revaluation extends RevaluationSummary {
  items: FxRevaluationItem[]
  journal_lines: TreasuryJournalLine[]
  total_debit_minor: number
  total_credit_minor: number
  approved_by: UserRef | null
  approved_at: string | null
  posted_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  rejection_reason: string | null
}

// ---- Exposure (AC8) --------------------------------------------------------------------------------------------------

/** One currency of the monetary exposure. Every figure is in `currency_code` unless it says functional. */
export interface CurrencyExposure {
  currency_code: string
  /** Sum of the positive item balances (>= 0). */
  monetary_assets_minor: number
  /** Sum of the magnitude of the negative item balances (>= 0). */
  monetary_liabilities_minor: number
  /** Signed, Dr +: assets - liabilities. */
  net_exposure_minor: number
  /** Signed, Dr +, functional currency: the carrying amount of the items. */
  carrying_minor: number
  /** The rate on the as-at date, or null when none exists. */
  as_at_rate: string | null
  /** HALF_UP(net_exposure_minor x as_at_rate), signed, functional; null with no rate. */
  valued_minor: number | null
  /** Set when `as_at_rate` is null: "no rate for EURGBP on 2026-10-31". */
  missing_rate_message: string | null
}

/** Economic exposure of one foreign-currency customer contract (AC8). The movement is NOT posted anywhere. */
export interface ContractExposure {
  contract_id: number
  contract_number: string
  title: string
  customer_name: string
  currency_code: string
  contract_value_minor: number
  /** Contract value of the milestones with no linked invoice, in `currency_code`. */
  unbilled_minor: number
  signing_rate: string
  as_at_rate: string | null
  /** HALF_UP(unbilled_minor x signing_rate), functional. */
  unbilled_at_signing_rate_minor: number
  /** HALF_UP(unbilled_minor x as_at_rate), functional; null with no rate. */
  unbilled_at_as_at_rate_minor: number | null
  /** at as-at rate - at signing rate, signed (gain +); null with no rate. Never posted. */
  movement_since_signing_minor: number | null
  missing_rate_message: string | null
  /** The server's own words for the movement column, e.g. that it is not posted. */
  label: string
}

/** `GET /fx-exposure?company_id=&as_at=` */
export interface FxExposure {
  company_id: number
  as_at: string
  functional_currency: string
  currencies: CurrencyExposure[]
  items: FxPositionItem[]
  contracts: ContractExposure[]
  /** Ledger entries excluded from a bank item because they are in another currency than the account's (reported, not hidden). */
  anomalies: string[]
}

// ---- Realised FX register (AC7) ----------------------------------------------------------------------------------

export type SettlementKind = 'ap_payment' | 'ar_receipt' | 'fx_transaction'

export interface RealisedFxRow {
  journal: { id: number; journal_number: string | null }
  journal_line_number: number
  gl_date: string
  /** Null (with `traced` false) for a 7100 line whose settlement cannot be found: shown as "Not traced". */
  settlement_kind: SettlementKind | null
  settlement_id: number | null
  /** The payment, receipt or FX transaction number (`ap_payment` has no page: link by number). May be empty when untraced. */
  settlement_number: string
  /** The document settled (invoice number), null for an FX transaction. */
  document_number: string | null
  counterparty_code: string | null
  currency_code: string
  /** Settled amount in `currency_code`, >= 0. */
  transaction_amount_minor: number
  /** Functional carrying amount cleared, >= 0. */
  carrying_cleared_minor: number
  /** Functional amount settled, >= 0. */
  functional_settled_minor: number
  /** Signed, gain +. */
  realised_fx_minor: number
  direction: FxDirection
  /** False when the 7100 line could not be traced to a settlement. */
  traced: boolean
}

/** `GET /fx-realised?company_id=&date_from=&date_to=` */
export interface RealisedFxRegister {
  company_id: number
  date_from: string
  date_to: string
  functional_currency: string
  rows: RealisedFxRow[]
  /** Sum of `realised_fx_minor`, signed, gain +. */
  register_total_minor: number
  /** The ledger's 7100 movement for the range, expressed the same way (credit - debit, gain +). */
  ledger_7100_movement_minor: number
  /** register_total_minor === ledger_7100_movement_minor. */
  agrees: boolean
}

// ---- Contracts (AC9) ------------------------------------------------------------------------------------------------

export type ContractAction = 'link_invoice'

/** Day 6 (AC2): `milestones` = invoiced on the milestones below; `applications` = interim applications (milestones are optional). */
export type BillingBasis = 'milestones' | 'applications'

export interface ContractMilestone {
  id: number
  code: string
  description: string
  /** 2 dp text. The shares of a contract add to "100.00". */
  share_percent: string
  amount_minor: number
  /** The linked approved customer invoice, or null. A link is set once. */
  customer_invoice: { id: number; invoice_number: string; gross_minor: number; status: string } | null
  linked_by: UserRef | null
  linked_at: string | null
  /** Day 6: the date the milestone is planned for, or null. */
  planned_on: string | null
}

export interface ContractSummary {
  id: number
  company_id: number
  /** `CT-{UK|EU|ME}-YYYY-NNN`. */
  contract_number: string
  customer: CodeRef
  project: CodeRef | null
  title: string
  currency_code: string
  contract_value_minor: number
  signed_on: string
  /** Looked up for `signed_on` at registration and stored (4 dp text); "1.0000" for a functional-currency contract. */
  signing_rate: string
  status: 'active'
  milestones_count: number
  milestones_linked_count: number
  created_by: UserRef
  created_at: string
  /** Day 6 (AC2). Day 5 contracts read as `milestones` with retention "0.00". */
  billing_basis: BillingBasis
  /** 2 dp text, 0.00 to 20.00. */
  retention_rate: string
  /** 2 dp text, above 0 and below 100: the share of the retention released on practical completion. */
  retention_release_1_share: string
  /** 0 to 60. */
  defects_period_months: number
  /** Expected practical completion, or null. */
  expected_completion_on: string | null
}

export interface Contract extends ContractSummary {
  milestones: ContractMilestone[]
  allowed_actions: ContractAction[]
}

export interface ContractMilestoneInput {
  code: string
  description: string
  /** 2 dp text. */
  share_percent: string
  amount_minor: number
  /** Day 6, optional. */
  planned_on?: string
}

/** `POST /contracts` (201 -> Contract). Amounts add to the value, shares to 100.00 (else 422). The signing rate is looked up server-side (`rate_not_found` when absent). Day 6: the billing basis `applications` allows an empty milestone list; retention terms are always sent (422 `invalid_billing_basis`, `invalid_retention_rate`, `invalid_release_share`, `invalid_defects_period`). */
export interface ContractInput {
  company_id: number
  contract_number: string
  customer_id: number
  project_id: number | null
  title: string
  currency_code: string
  contract_value_minor: number
  signed_on: string
  billing_basis: BillingBasis
  retention_rate: string
  retention_release_1_share: string
  defects_period_months: number
  expected_completion_on?: string
  milestones: ContractMilestoneInput[]
}

/** `POST /contracts/{id}/milestones/{milestone_id}/link-invoice` (-> Contract). Same company, customer and currency, approved, gross = milestone amount. */
export interface LinkInvoiceInput {
  customer_invoice_id: number
}

/**
 * `GET /contracts/{id}/fx-summary?as_at=`. The 17 figures of the EUR 2m contract, each its own field named as the YAML
 * keys of `scenario-day5-eur-2m-contract.yaml` `expected.figures`. The field NAMES carry the example's currency and
 * rates; the values are in the contract's currency (`*_eur_*`, "contract currency") or the functional currency, as the
 * label says in `treasuryCommon.CONTRACT_FIGURES`. All integers, minor units; realised and unrealised are signed (gain +).
 */
export interface ContractFxSummary {
  contract_id: number
  contract_number: string
  as_at: string
  currency_code: string
  functional_currency: string
  /** The rate stored at signing, 4 dp text. */
  signing_rate: string
  /** The `exchange_rates` closing rate on `as_at`, 4 dp text. */
  closing_rate: string
  contract_value_eur_minor: number
  contract_gbp_at_signing_reference_minor: number
  m1_invoiced_eur_minor: number
  m1_invoiced_gbp_minor: number
  receipt_eur_minor: number
  receipt_gbp_at_0_8710_minor: number
  debtor_cleared_at_carrying_rate_minor: number
  realised_fx_minor: number
  open_debtor_at_31_oct_eur_minor: number
  open_debtor_carrying_before_revaluation_minor: number
  open_debtor_revalued_at_0_8725_minor: number
  unrealised_fx_on_debtor_minor: number
  unbilled_contract_value_eur_minor: number
  unbilled_exposure_at_signing_rate_minor: number
  unbilled_exposure_at_closing_rate_minor: number
  /** Economic movement on the unbilled value since signing. NOT POSTED: no journal line carries it. */
  fx_movement_on_unbilled_exposure_since_signing_not_posted_minor: number
  recognised_fx_from_contract_in_october_minor: number
}

export type ContractFigureKey = Exclude<keyof ContractFxSummary, 'contract_id' | 'contract_number' | 'as_at' | 'currency_code' | 'functional_currency' | 'signing_rate' | 'closing_rate'>

// ---- FX transactions (AC10) ------------------------------------------------------------------------------------------

export type FxTransactionStatus = 'pending_approval' | 'posted' | 'rejected'
export type FxTransactionAction = 'approve' | 'reject'

export interface TreasuryBankRef {
  id: number
  code: string
  name: string
  currency_code: string
}

/** `GET /fx-transactions?company_id=&status=&limit=&offset=` item. */
export interface FxTransactionSummary {
  id: number
  company_id: number
  /** `FXT-{UK|EU|ME}-{YYYY}-{NNNN}`. */
  transaction_number: string
  trade_date: string
  sell_bank_account: TreasuryBankRef
  sell_currency: string
  sell_amount_minor: number
  buy_bank_account: TreasuryBankRef
  buy_currency: string
  buy_amount_minor: number
  /** Rates to the functional currency at the GL date (4 dp text; "1.0000" for the functional currency). */
  sell_rate: string
  buy_rate: string
  /** Signed, functional, gain + (0 for a same-currency transfer). */
  realised_fx_minor: number
  realised_fx_direction: FxDirection
  reference: string | null
  status: FxTransactionStatus
  journal: JournalLink | null
  prepared_by: UserRef
  prepared_at: string
  allowed_actions: FxTransactionAction[]
}

/** `GET /fx-transactions/{id}`; approve and reject (`POST .../approve`, `POST .../reject {reason}`) return this. */
export interface FxTransaction extends FxTransactionSummary {
  functional_currency: string
  posted_at: string | null
  journal_lines: TreasuryJournalLine[]
  total_debit_minor: number
  total_credit_minor: number
  approved_by: UserRef | null
  approved_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  rejection_reason: string | null
}

/** `POST /fx-transactions` (201 -> FxTransaction, status `pending_approval`). Refusals: `insufficient_funds`, `rate_not_found`, same-currency amounts unequal. */
export interface FxTransactionInput {
  company_id: number
  trade_date: string
  sell_bank_account_id: number
  sell_amount_minor: number
  buy_bank_account_id: number
  buy_amount_minor: number
  reference: string | null
}

// ---- Intercompany (AC11) --------------------------------------------------------------------------------------------

export type IntercompanyStatus = 'pending_approval' | 'posted' | 'rejected'
export type IntercompanyAction = 'approve' | 'reject'

/** The two sides' agreement in the transaction currency. Null until both journals are posted. */
export interface IntercompanyAgreement {
  /** 1300 Intercompany receivable of the lender, transaction currency, Dr +. */
  receivable_1300_minor: number
  /** 2300 Intercompany payable of the borrower, transaction currency, shown as a positive magnitude. */
  payable_2300_minor: number
  /** receivable_1300_minor - payable_2300_minor. */
  difference_minor: number
  agrees: boolean
}

export interface IntercompanySide {
  company: CompanyCodeRef
  functional_currency: string
  bank_account: TreasuryBankRef
  /** Own-currency functional amount of this side's journal (HALF_UP at the GL date rate). */
  functional_amount_minor: number
  rate: string
  journal: JournalLink | null
}

/** `GET /intercompany-transactions?company_id=&status=&limit=&offset=` (a record is listed for both companies) item. */
export interface IntercompanySummary {
  id: number
  /** `IC-{YYYY}-{NNNN}` (group-wide). */
  ic_number: string
  transaction_date: string
  currency_code: string
  amount_minor: number
  description: string
  status: IntercompanyStatus
  /** Lender (company A: Dr 1300 / Cr bank). */
  from_side: IntercompanySide
  /** Borrower (company B: Dr bank / Cr 2300). */
  to_side: IntercompanySide
  agreement: IntercompanyAgreement | null
  prepared_by: UserRef
  prepared_at: string
  allowed_actions: IntercompanyAction[]
}

export interface IntercompanyJournalLines {
  company: CompanyCodeRef
  functional_currency: string
  lines: TreasuryJournalLine[]
  total_debit_minor: number
  total_credit_minor: number
}

/** `GET /intercompany-transactions/{id}`; approve and reject (`POST .../approve`, `POST .../reject {reason}`) return this. */
export interface IntercompanyTransaction extends IntercompanySummary {
  /** Both journals as they will be (or were) posted: lender first, borrower second. */
  journals: IntercompanyJournalLines[]
  posted_at: string | null
  approved_by: UserRef | null
  approved_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  rejection_reason: string | null
}

/** `GET /intercompany-transactions/counterparty-accounts?company_id=` -> `{items}`: the active bank accounts of another company that a lender may pay into (needs `treasury.intercompany.prepare` in the caller's own company). */
export interface CounterpartyAccount {
  id: number
  code: string
  name: string
  currency_code: string
}

/** `POST /intercompany-transactions` (201 -> IntercompanyTransaction, status `pending_approval`). Same currency on both bank accounts. */
export interface IntercompanyInput {
  from_company_id: number
  to_company_id: number
  transaction_date: string
  currency_code: string
  amount_minor: number
  from_bank_account_id: number
  to_bank_account_id: number
  description: string
}

// ---- Treasury: cash position and liquidity (AC12) ---------------------------------------------------------------------

export interface CashAccount {
  bank_account: TreasuryBankRef & { gl_account_code: string }
  /** Ledger balance in the account's currency, signed Dr +. */
  balance_minor: number
  /** Carrying amount in the company's functional currency, signed Dr +. */
  carrying_minor: number
  latest_statement_closing_minor: number | null
  latest_statement_date: string | null
  last_reconciled_period_end: string | null
}

export interface CashCompany {
  company: CompanyCodeRef
  functional_currency: string
  accounts: CashAccount[]
  /** Sum of `carrying_minor`, in the functional currency. */
  total_functional_minor: number
  /** The rate functional -> group currency on the as-at date; null when the company's currency is the group's ("1.0000") or no rate exists. */
  rate_to_group: string | null
  /** HALF_UP(total_functional_minor x rate_to_group); null when no rate exists. */
  total_group_minor: number | null
}

/** `GET /treasury/cash-position?as_at=&company_id=` ; omit `company_id` for the group (then `scope` is `group`). */
export interface CashPosition {
  scope: 'company' | 'group'
  as_at: string
  /** One entry for a company view; one per accessible company for the group. */
  companies: CashCompany[]
  group_currency: string
  /** Set only when every needed rate exists; otherwise null and `missing_rates` lists the pairs. */
  group_total_minor: number | null
  /** e.g. "AEDGBP on 2026-10-31". */
  missing_rates: string[]
}

/** `overdue` first, then `week_1` .. `week_N`. */
export interface LiquidityBucket {
  key: string
  /** "Overdue", "Week 1" ... */
  label: string
  /** null for overdue (start) . */
  start_date: string | null
  end_date: string | null
  opening_minor: number
  /** Open AR receipts due in the bucket, >= 0, in the currency. */
  receipts_minor: number
  /** Open AP payments due in the bucket, >= 0, in the currency. */
  payments_minor: number
  /** opening + receipts - payments. */
  closing_minor: number
}

export interface LiquidityCurrency {
  currency_code: string
  /** Cash in bank accounts of this currency at the as-at date. */
  opening_cash_minor: number
  buckets: LiquidityBucket[]
  closing_minor: number
  /** Open receipts and payments due after the last bucket: not in any bucket, so shown on their own (>= 0). */
  beyond_horizon_receipts_minor: number
  beyond_horizon_payments_minor: number
  /** Rate currency -> functional on the as-at date, or null when none exists (then the functional figures are null). */
  rate: string | null
  opening_functional_minor: number | null
  closing_functional_minor: number | null
}

/** `GET /treasury/liquidity-forecast?company_id=&as_at=&weeks=` (weeks 1-26, default 13). Computed live, never stored. */
export interface LiquidityForecast {
  company_id: number
  as_at: string
  weeks: number
  functional_currency: string
  currencies: LiquidityCurrency[]
  /** Sum of the functional closing figures, an INDICATIVE value at the as-at date's rates; null unless every currency has a rate. */
  total_closing_functional_minor: number | null
  /** Stated assumptions, shown verbatim. */
  assumptions: string[]
}

// ---- Approvals additions ----------------------------------------------------------------------------------------------

/**
 * `GET /approvals` adds items of these three types. `id` is the record id, `number` its number, `counterparty` a short
 * description ("MCUK October 2026", "EUR to GBP", "MCUK to MIEG"), `currency_code` / `amount_minor`: revaluation = the
 * functional currency and the journal's total debit; FX transaction = the sell currency and sell amount; intercompany =
 * the transaction currency and amount. `action` is `approve`. They are `ApprovalItem` shapes with a wider `type`.
 */
export type TreasuryApprovalType = 'fx_revaluation' | 'fx_transaction' | 'intercompany_transaction'

export type TreasuryApprovalItem = Omit<ApprovalItem, 'type'> & { type: TreasuryApprovalType }
