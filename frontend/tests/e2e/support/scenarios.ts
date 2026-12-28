import { readFileSync } from 'node:fs'
import path from 'node:path'
import { runDir } from './paths'

/**
 * The frozen Day 3 bar (scenario-A/B/C.yaml in docs/financial-rules/bar), converted from YAML to JSON by global setup.
 * Only the parts the journeys read are typed. Nothing here is a literal bar figure or identifier.
 */
export interface ScenarioLine {
  line: number
  account: string
  side: 'Dr' | 'Cr'
  txn_currency: string
  txn_amount_minor: number
  rate: string
  functional_amount_minor: number
  dimensions: Record<string, string>
}

export interface ScenarioJournal {
  id: string
  gl_date: string
  status: string
  description: string
  lines: ScenarioLine[]
  totals: { dr_functional_minor: number; cr_functional_minor: number }
}

export interface ScenarioA {
  entity: string
  functional_currency: string
  inputs: {
    supplier: { name: string; code: string; currency: string }
    project: { code: string; name: string }
    purchase_order: { id: string; date: string; lines: { description: string; quantity_tonnes: number; unit_price_minor: number; unit_price_currency: string; line_total_minor: number }[] }
    goods_received: { id: string; date: string; quantity_tonnes: number }
    supplier_invoice: { id: string; date: string; quantity_tonnes: number; unit_price_minor: number; amount_minor: number; currency: string; due_date: string }
    rate_at_invoice_gl_date: string
    payment: { id: string; date: string; from_account: string; bank_conversion_rate: string; eur_amount_minor: number }
    bank_statement_line: { id: string; date: string; amount_minor: number; currency: string; reference: string }
  }
  expected: {
    journals: ScenarioJournal[]
    figures: {
      invoice_amount_eur_minor: number
      invoice_gbp_at_0_8650_minor: number
      project_lct_materials_cost_minor: number
      open_po_commitment_after_invoice_eur_minor: number
      gbp_paid_at_0_8700_minor: number
      realised_fx_minor: number
      supplier_balance_after_payment_minor: number
      bank_reconciliation_bt_1005: { matched_to: string; difference_minor: number }
    }
  }
}

export interface ScenarioB {
  entity: string
  inputs: {
    contractor: { name: string; code: string }
    assignment: { id: string; description: string; start_date: string; end_date: string }
    rate: { hourly_rate_minor: number; currency: string }
    timesheet: { id: string; period_start: string; period_end: string; weeks: number; submitted_date: string }
    hours_submitted: number
    approval_date: string
    hours_approved: number
    hours_disputed: number
    dispute_reason: string
    payable_document: { id: string; date: string; basis: string }
    payment: { id: string; date: string; from_account: string }
  }
  expected: {
    journals: ScenarioJournal[]
    figures: {
      submitted_value_not_posted_minor: number
      approved_hours_payable_minor: number
      disputed_value_not_posted_minor: number
      project_lct_subcontractor_cost_minor: number
      amount_paid_minor: number
      contractor_balance_after_payment_minor: number
      hours_submitted: number
      hours_approved: number
      hours_disputed: number
      timesheet_status: string
    }
  }
}

export interface ScenarioC {
  entity: string
  inputs: {
    customer: { name: string; code: string }
    project: { code: string; name: string; contract: string }
    invoice: { id: string; description: string; gl_date: string; gross_value_minor: number }
    retention: { rate_pct: string }
    payment_terms: { due_date: string }
    receipt: { date: string; amount_minor: number; customer_reference: string }
    /** Day 6: the two retention releases (certificate, release invoice and the dates). */
    retention_release_1: ReleaseInput
    retention_release_2: ReleaseInput
  }
  expected: {
    journals: ScenarioJournal[]
    figures: {
      amount_invoiced_gross_minor: number
      retention_5pct_minor: number
      amount_due_inv_uk_1195_minor: number
      receipt_2026_10_30_minor: number
      trade_debtor_inv_uk_1195_after_receipt_minor: number
      retention_held_2026_10_31_minor: number
      release_1_2026_11_20_minor: number
      retention_held_after_release_1_minor: number
      release_2_2027_11_22_minor: number
      retention_held_after_release_2_minor: number
      total_cash_received_for_invoice_minor: number
    }
  }
}

/** One retention release of scenario C (`retention_release_1`, `retention_release_2`). */
export interface ReleaseInput {
  trigger: string
  share_pct: string
  certificate: string
  certificate_date: string
  release_invoice: string
  release_invoice_date: string
  received_date: string
}

/** Scenario F (project overrun), Day 6. Only the parts the journey reads are typed. */
export interface ScenarioF {
  entity: string
  functional_currency: string
  inputs: {
    project: { code: string; name: string; contract: string; customer: string; customer_code: string }
    reporting_date: string
    contract_value_minor: number
    original_cost_budget_minor: number
    actual_cost_to_date_minor: number
    actual_cost_breakdown: Record<string, number>
    open_commitments_minor: number
    open_commitments_breakdown: Record<string, number>
    uncommitted_estimate_to_complete_minor: number
    billed_to_date_minor: number
  }
  expected: {
    journals: ScenarioJournal[]
    figures: Record<string, number | string | boolean>
  }
}

/** `backend/tests/fixtures/day6_demo.yaml`: the non-bar demo inputs shared by every Day 6 test (converted by global setup). */
export interface Day6Demo {
  bth: {
    project_code: string
    contract: { contract_number: string; signed_on: string; billing_basis: string; retention_rate: string }
    take_on: { take_on_date: string; reference: string; notes: string }
    budget_lines: Record<string, number>
    forecast: { forecast_date: string; commentary: string; lines: Record<string, number> }
    purchase_orders: { key: string; supplier_code: string; order_date: string; account_code: string; description: string; amount_minor: number }[]
    demo_users: Record<string, string>
  }
  tiu: {
    project_code: string
    contract: {
      contract_number: string
      contract_value_minor: number
      signed_on: string
      billing_basis: string
      retention_rate: string
      retention_release_1_share: string
      defects_period_months: number
      expected_completion_on: string
    }
  }
}

/** Scenario D (bank reconciliation exception), Day 4. Only the parts the journey reads are typed. */
export interface ScenarioD {
  entity: string
  inputs: {
    account: { entity: string; ledger_account: string; bank_account: string; currency: string; statement_period_start: string; statement_period_end: string }
    opening_balances: { date: string; ledger_balance_minor: number; bank_statement_balance_minor: number }
    ledger_lines: { id: string; date: string; reference: string; description: string; amount_minor: number }[]
    statement: { stated_closing_balance_minor: number; rows: { row: string; bank_txn_id: string; date: string; reference: string; amount_minor: number }[] }
    manual_matches: { confirmed_by: string; confirmed_on: string; matches: { statement_row: string; ledger_id: string; reason: string }[] }
  }
  expected: {
    journals: ScenarioJournal[]
    duplicates_excluded: { statement_row: string; bank_txn_id: string; exception: string }[]
    auto_matches: [string, string][]
    reference_mismatches: { statement_row: string; ledger_id: string; manually_matched: boolean }[]
    bank_fees: { statement_row: string; bank_txn_id: string; amount_minor: number; journal: string }[]
    unmatched_bank: { statement_row: string; bank_txn_id: string; amount_minor: number; journal: string }[]
    unpresented_payments: { ledger_id: string; amount_minor: number }[]
    deposits_in_transit: { ledger_id: string; amount_minor: number }[]
    figures: { figure: string; value: string; minor: number | null }[]
  }
}

/** Scenario H: only its 30 Sep 2026 opening trial balance and the L-journals scenario D's ledger side needs. */
export interface ScenarioH {
  inputs: { opening_trial_balance: { date: string; rows: { account: string; dr_minor: number; cr_minor: number; detail: string }[] } }
  expected: { journals: ScenarioJournal[] }
}

/** Scenario G (payroll), Day 7: the run, the three employees, the stored rules, every expected figure and both journals (G-J2 is the net pay Day 4 posted as L5). */
export interface ScenarioG {
  entity: string
  functional_currency: string
  inputs: {
    scope_warning: string
    run: { id: string; entity: string; pay_period_start: string; pay_period_end: string; pay_date: string; gl_date: string; net_pay_paid_from: string }
    employees: {
      id: string
      role: string
      cost_centre: string
      annual_salary_minor: number
      overtime_hours: number
      allowance: { name: string; monthly_minor: number }
      post_tax_deduction?: { name: string; minor: number }
      post_tax_deduction_minor?: number
    }[]
    illustrative_rules: {
      hourly_rate: string
      overtime: string
      employee_pension: { rate_pct: string }
      employer_pension: { rate_pct: string }
      income_tax: { rate_pct: string; threshold_minor: number }
      employee_nic: { rate_pct: string; threshold_minor: number }
      employer_nic: { rate_pct: string; threshold_minor: number }
    }
  }
  expected: {
    per_employee: Record<string, Record<string, number>>
    totals: Record<string, number>
    journals: ScenarioJournal[]
    figures: Record<string, number>
  }
}

/** `backend/tests/fixtures/day7_demo.yaml`: the non-bar Day 7 demo inputs (pay group, actors), converted by global setup. */
export interface Day7Demo {
  pay_group: string
  unprocessed_pay_group: string
  rule_set: { code: string; label: string; effective_from: string }
  actors: { preparer: string; approver: string }
}

/** Scenario E (FX revaluation), Day 5. Only the parts the journeys read are typed. */
export interface ScenarioE {
  entity: string
  functional_currency: string
  inputs: {
    revaluation_date: string
    period: string
    closing_rate: string
    open_foreign_currency_monetary_balances: {
      item: string
      account: string
      counterparty: string
      eur_balance_minor: number
      eur_balance_side: 'Dr' | 'Cr'
      gbp_carrying_minor: number
      gbp_carrying_side: 'Dr' | 'Cr'
      invoice_date_rate?: string
    }[]
  }
  expected: {
    journals: ScenarioJournal[]
    figures: Record<string, number | string>
  }
}

/** The EUR 2m construction contract (K-J1, K-J2 and the 17 contract figures), Day 5. */
export interface ScenarioContract {
  entity: string
  functional_currency: string
  inputs: {
    customer: { name: string; code: string }
    project: { code: string; name: string; contract: string; contract_value_eur_minor: number; signed_date: string }
    rate_at_signing: string
    milestones: { id: string; share_pct: string; eur_minor: number }[]
    m1_invoice: { id: string; eur_minor: number; gl_date: string; rate: string }
    receipt: { eur_minor: number; date: string; account: string; bank_account: string; rate: string }
    month_end_closing_rate: string
    month_end_date: string
  }
  expected: {
    journals: ScenarioJournal[]
    figures: Record<string, number>
  }
}

function load<T>(id: 'A' | 'B' | 'C' | 'D' | 'E' | 'F' | 'G' | 'H' | 'K'): T {
  return JSON.parse(readFileSync(path.join(runDir(), `bar-${id}.json`), 'utf8')) as T
}

export const loadScenarioF = () => load<ScenarioF>('F')

/** The Day 7 demo inputs (day7_demo.yaml), converted to JSON by global setup. Not bar figures. */
export const loadDay7Demo = () => JSON.parse(readFileSync(path.join(runDir(), 'demo-d7.json'), 'utf8')) as Day7Demo

/** The Day 6 demo inputs (day6_demo.yaml), converted to JSON by global setup. Not bar figures. */
export const loadDay6Demo = () => JSON.parse(readFileSync(path.join(runDir(), 'demo-d6.json'), 'utf8')) as Day6Demo

export const loadScenarioA = () => load<ScenarioA>('A')
export const loadScenarioB = () => load<ScenarioB>('B')
export const loadScenarioC = () => load<ScenarioC>('C')
export const loadScenarioD = () => load<ScenarioD>('D')
export const loadScenarioE = () => load<ScenarioE>('E')
export const loadScenarioContract = () => load<ScenarioContract>('K')
export const loadScenarioG = () => load<ScenarioG>('G')
export const loadScenarioH = () => load<ScenarioH>('H')

/** The journal with the given bar id ("A-J1"). Throws when the bar has none, so a renamed bar fails loudly. */
export function journalOf(journals: ScenarioJournal[], id: string): ScenarioJournal {
  const found = journals.find((journal) => journal.id === id)
  if (!found) throw new Error(`The bar has no journal ${id}`)
  return found
}
