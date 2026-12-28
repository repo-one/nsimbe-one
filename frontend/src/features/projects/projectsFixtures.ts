import { makeMe } from '../../test/glFixtures'
import type { ProjectRef } from '../../types/gl'
import type {
  ActualCosts,
  Billing,
  Commitments,
  CompanyRetention,
  CostReport,
  Portfolio,
  ProjectBudget,
  ProjectFinance,
  ProjectFigures,
  ProjectForecast,
  ProjectTakeOn,
  ProjectVariation,
  ProjectVariations,
  RetentionRelease,
  RetentionSchedule,
  UserRef,
  WipValuation,
} from '../../types/projects'
import { BAR_F_ACTUAL_BREAKDOWN, BAR_F_COMMITTED_BREAKDOWN, BAR_F_FIGURES, BAR_F_PROJECT, BAR_F_REPORTING_DATE } from './barFixture'

/**
 * Test data. The project figures come from the frozen bar's scenario F, read at run time (`barFixture.ts`): nothing
 * from the bar is typed here. Every other number is neutral and illustrative; no identifier is the bar's.
 */

export const AS_AT = BAR_F_REPORTING_DATE
export const PROJECT_ID = 5

const READS = ['projects.read', 'projects.finance.read', 'contracts.read', 'ar.read', 'ap.read', 'gl.journals.read']

/** Prepares budgets, take-ons, forecasts, variations, WIP; cannot approve. */
export const accountant = makeMe(31, 'hannah.doyle', 'Hannah Doyle', [...READS, 'projects.budgets.prepare', 'projects.take_on.prepare', 'projects.forecasts.prepare', 'projects.variations.prepare', 'projects.wip.prepare', 'projects.retention.prepare'])
/** Approves, prepares nothing. */
export const approver = makeMe(32, 'richard.ashworth', 'Richard Ashworth', [...READS, 'projects.finance.approve'])
/** Reads project finance and every source it links to (journals, invoices, purchase orders, contracts). */
export const reader = makeMe(37, 'sam.reader', 'Sam Reader', READS)
/** Reads only project finance (an auditor): no link to a journal, invoice or purchase order is offered. */
export const auditor = makeMe(33, 'ada.nyman', 'Ada Nyman', ['projects.finance.read'])
/** An AR officer: prepares retention releases, has no project-finance read. */
export const arOfficer = makeMe(34, 'emma.whitfield', 'Emma Whitfield', ['ar.read', 'gl.journals.read', 'projects.retention.prepare'])
export const noProjects = makeMe(40, 'owen.price', 'Owen Price', [])
/** Group scope, to show the entity prompt. */
export const groupReader = makeMe(7, 'helen.carter', 'Helen Carter', READS, true)

export const user = (id: number, full_name: string): UserRef => ({ id, full_name, job_title: 'Finance' })
export const hannahRef = user(31, 'Hannah Doyle')
export const richardRef = user(32, 'Richard Ashworth')

const audit = (preparedBy: UserRef = hannahRef) => ({
  prepared_by: preparedBy,
  prepared_at: '2026-10-20T09:00:00Z',
  approved_by: null,
  approved_at: null,
  rejected_by: null,
  rejected_at: null,
  rejection_reason: null,
})

export const projectRef: ProjectRef = { id: PROJECT_ID, code: BAR_F_PROJECT.code, name: BAR_F_PROJECT.name, company_id: 1, location: 'Test city', project_type: 'infrastructure', currency_code: 'GBP', status: 'active' }

// ---- Finance summary: the bar's figures ---------------------------------------------------------------------------

export const barFigures = BAR_F_FIGURES as unknown as ProjectFigures
const f = barFigures

export const finance: ProjectFinance = {
  project_id: PROJECT_ID,
  project_code: BAR_F_PROJECT.code,
  project_name: BAR_F_PROJECT.name,
  company_id: 1,
  as_at: AS_AT,
  currency_code: 'GBP',
  figures: { ...barFigures, current_budget_minor: f.original_budget_minor, actual_plus_committed_over_current_budget_minor: f.actual_plus_committed_over_original_budget_minor },
  reasons: {},
  contract_value_revised_minor: f.contract_value_minor,
  variation_revenue_change_minor: 0,
  contracts: [{ contract_id: 4, contract_number: 'CT-UK-2025-910', currency_code: 'GBP', contract_value_minor: f.contract_value_minor, functional_value_minor: f.contract_value_minor, signed_on: '2025-01-10' }],
  current_budget_minor: f.original_budget_minor,
  variation_cost_change_minor: 0,
  actual_cost_breakdown: { other: 0, ...BAR_F_ACTUAL_BREAKDOWN } as ProjectFinance['actual_cost_breakdown'],
  open_commitments_breakdown: { materials: 0, subcontract: 0, labour: 0, plant_and_preliminaries: 0, other: 0, ...BAR_F_COMMITTED_BREAKDOWN } as ProjectFinance['open_commitments_breakdown'],
  uncommitted_breakdown: { materials: 0, subcontract: 0, labour: f.uncommitted_estimate_to_complete_minor, plant_and_preliminaries: 0, other: 0, contingency: 0 },
  eac_by_category: { materials: 0, subcontract: 0, labour: 0, plant_and_preliminaries: 0, other: 0, contingency: 0 },
  actual_take_on_minor: f.actual_cost_to_date_minor,
  actual_ledger_minor: 0,
  billed_take_on_minor: f.billed_to_date_minor,
  billed_invoiced_minor: 0,
  ledger_revenue_minor: 0,
  contract_position: 'contract_asset',
  forecast_id: 3,
  forecast_date: AS_AT,
  commitments_excluded_count: 0,
  flags: [],
}

// ---- Portfolio ----------------------------------------------------------------------------------------------------

export const portfolio: Portfolio = {
  company_id: 1,
  as_at: AS_AT,
  currency_code: 'GBP',
  total: 2,
  items: [
    {
      project_id: PROJECT_ID,
      project_code: BAR_F_PROJECT.code,
      project_name: BAR_F_PROJECT.name,
      status: 'active',
      contract_value_minor: f.contract_value_minor,
      original_budget_minor: f.original_budget_minor,
      current_budget_minor: f.original_budget_minor,
      actual_cost_to_date_minor: f.actual_cost_to_date_minor,
      open_commitments_minor: f.open_commitments_minor,
      revised_estimated_total_cost_eac_minor: f.revised_estimated_total_cost_eac_minor,
      revised_forecast_margin_minor: f.revised_forecast_margin_minor,
      revised_margin_pct: f.revised_margin_pct,
      overrun_flag: f.overrun_flag,
    },
    {
      project_id: 9,
      project_code: 'DMO',
      project_name: 'Demo Depot',
      status: 'on_hold',
      contract_value_minor: 5_000_000,
      original_budget_minor: 4_000_000,
      current_budget_minor: 4_000_000,
      actual_cost_to_date_minor: 1_000_000,
      open_commitments_minor: 500_000,
      revised_estimated_total_cost_eac_minor: 3_900_000,
      revised_forecast_margin_minor: 1_100_000,
      revised_margin_pct: '22.00',
      overrun_flag: false,
    },
  ],
}

// ---- Costs, commitments, billing ---------------------------------------------------------------------------------------

export const costReport: CostReport = {
  project_id: PROJECT_ID,
  as_at: AS_AT,
  rows: [
    { category: 'materials', label: 'Materials', original_budget_minor: 3_000_000, current_budget_minor: 3_000_000, actual_minor: 2_000_000, committed_minor: 500_000, uncommitted_minor: 0, eac_minor: 2_500_000, variance_minor: -500_000 },
    { category: 'subcontract', label: 'Subcontract', original_budget_minor: 5_000_000, current_budget_minor: 5_000_000, actual_minor: 3_000_000, committed_minor: 2_500_000, uncommitted_minor: 0, eac_minor: 5_500_000, variance_minor: 500_000 },
    { category: 'labour', label: 'Labour', original_budget_minor: 900_000, current_budget_minor: 900_000, actual_minor: 600_000, committed_minor: 0, uncommitted_minor: 250_000, eac_minor: 850_000, variance_minor: -50_000 },
    { category: 'plant_and_preliminaries', label: 'Plant and preliminaries', original_budget_minor: 400_000, current_budget_minor: 400_000, actual_minor: 200_000, committed_minor: 0, uncommitted_minor: 0, eac_minor: 200_000, variance_minor: -200_000 },
    { category: 'other', label: 'Other', original_budget_minor: 0, current_budget_minor: 0, actual_minor: 0, committed_minor: 0, uncommitted_minor: 0, eac_minor: 0, variance_minor: 0 },
    { category: 'contingency', label: 'Contingency', original_budget_minor: 500_000, current_budget_minor: 500_000, actual_minor: 0, committed_minor: 0, uncommitted_minor: 100_000, eac_minor: 100_000, variance_minor: -400_000 },
  ],
  variations_row: { label: 'Approved variations (cost change, not split by category)', current_budget_minor: 70_000 },
  totals: { original_budget_minor: 9_800_000, current_budget_minor: 9_870_000, actual_minor: 5_800_000, committed_minor: 3_000_000, uncommitted_minor: 350_000, eac_minor: 9_150_000, variance_minor: -720_000 },
  statement: 'Actual cost is posted cost.',
}

export const actualCosts: ActualCosts = {
  project_id: PROJECT_ID,
  project_code: BAR_F_PROJECT.code,
  as_at: AS_AT,
  currency_code: 'GBP',
  total_minor: 1_500_000,
  by_category: { materials: 1_000_000, subcontract: 500_000, labour: 0, plant_and_preliminaries: 0, other: 0 },
  take_on_minor: 1_000_000,
  ledger_minor: 500_000,
  take_on: { take_on_id: 2, reference: 'TO-DEMO-1', label: 'Brought forward at go-live (30 Sep 2026) — not posted to this ledger' },
  lines: [
    { source: 'take_on', take_on_id: 2, journal_id: null, journal_number: null, line_number: null, account_code: null, gl_date: '2026-09-30', category: 'materials', counterparty_code: null, reference: 'TO-DEMO-1', description: 'Brought forward', amount_minor: 1_000_000 },
    { source: 'ledger', take_on_id: null, journal_id: 9, journal_number: 'AP-UK-2026-10-0007', line_number: 2, account_code: '5200', gl_date: '2026-10-14', category: 'subcontract', counterparty_code: 'SUP-DEMO-3', reference: 'RB-7002', description: 'Supplier invoice', amount_minor: 600_000 },
    { source: 'ledger', take_on_id: null, journal_id: 12, journal_number: 'GL-UK-2026-10-0012', line_number: 1, account_code: '5200', gl_date: '2026-10-20', category: 'subcontract', counterparty_code: 'SUP-DEMO-3', reference: 'RB-7002', description: 'Reversal', amount_minor: -100_000 },
  ],
}

export const commitments: Commitments = {
  project_id: PROJECT_ID,
  project_code: BAR_F_PROJECT.code,
  as_at: AS_AT,
  currency_code: 'GBP',
  total_minor: 900_000,
  ordered_minor: 1_500_000,
  received_minor: 700_000,
  invoiced_minor: 600_000,
  by_category: { materials: 400_000, subcontract: 500_000, labour: 0, plant_and_preliminaries: 0, other: 0 },
  excluded_count: 1,
  flags: [`no rate for EURGBP on ${AS_AT}`],
  statement: 'Committed cost is approved purchase-order value not yet invoiced.',
  lines: [
    { purchase_order_id: 31, po_number: 'PO-UK-2026-0310', order_date: '2026-10-12', supplier_code: 'SUP-DEMO-3', supplier_name: 'Demo Subcontractors Ltd', line_id: 301, line_number: 1, description: 'Groundworks package', account_code: '5200', category: 'subcontract', currency_code: 'GBP', exchange_rate: '1.0000', ordered_transaction_minor: 1_000_000, received_transaction_minor: 300_000, invoiced_transaction_minor: 500_000, open_transaction_minor: 500_000, ordered_minor: 1_000_000, received_minor: 300_000, invoiced_minor: 500_000, open_minor: 500_000, flag: null, excluded: false },
    { purchase_order_id: 32, po_number: 'PO-UK-2026-0311', order_date: '2026-10-19', supplier_code: 'SUP-DEMO-4', supplier_name: 'Demo Steel GmbH', line_id: 302, line_number: 1, description: 'Reinforcement', account_code: '5100', category: 'materials', currency_code: 'EUR', exchange_rate: null, ordered_transaction_minor: 300_000, received_transaction_minor: 0, invoiced_transaction_minor: 0, open_transaction_minor: 300_000, ordered_minor: null, received_minor: null, invoiced_minor: null, open_minor: null, flag: `no rate for EURGBP on ${AS_AT}`, excluded: true },
    { purchase_order_id: 32, po_number: 'PO-UK-2026-0311', order_date: '2026-10-19', supplier_code: 'SUP-DEMO-4', supplier_name: 'Demo Steel GmbH', line_id: 303, line_number: 2, description: 'Mesh', account_code: '5100', category: 'materials', currency_code: 'GBP', exchange_rate: '1.0000', ordered_transaction_minor: 500_000, received_transaction_minor: 400_000, invoiced_transaction_minor: 100_000, open_transaction_minor: 400_000, ordered_minor: 500_000, received_minor: 400_000, invoiced_minor: 100_000, open_minor: 400_000, flag: null, excluded: false },
  ],
}

export const billing: Billing = {
  project_id: PROJECT_ID,
  as_at: AS_AT,
  currency_code: 'GBP',
  billed_minor: 2_300_000,
  take_on_billed_minor: 2_000_000,
  invoiced_minor: 300_000,
  ledger_revenue_minor: 250_000,
  note: 'Billed to date counts approved standard customer invoices only.',
  revenue_lines: [
    { journal_id: 812, journal_number: 'JNL-UK-2026-0412', gl_date: '2026-10-12', line_number: 2, account_code: '4000', account_name: 'Contract revenue', description: 'Stage 1 revenue', customer_code: 'CUS-DEMO', amount_minor: 100_000 },
    { journal_id: 813, journal_number: null, gl_date: '2026-10-20', line_number: 1, account_code: '4000', account_name: 'Contract revenue', description: null, customer_code: null, amount_minor: 150_000 },
  ],
  lines: [
    { source: 'take_on', take_on_id: 2, invoice_id: null, invoice_number: null, invoice_date: '2026-09-30', customer_code: null, reference: 'TO-DEMO-1', amount_minor: 2_000_000 },
    { source: 'invoice', take_on_id: null, invoice_id: 55, invoice_number: 'INV-DEMO-2041', invoice_date: '2026-10-15', customer_code: 'CUS-DEMO', reference: 'INV-DEMO-2041', amount_minor: 300_000 },
  ],
}

// ---- Workflow records ----------------------------------------------------------------------------------------------------

export const pendingVariation: ProjectVariation = {
  id: 61,
  project_id: PROJECT_ID,
  company_id: 1,
  contract_id: 4,
  variation_number: 'VO-DMO-001',
  description: 'Extra drainage run',
  revenue_change_minor: 120_000,
  cost_change_minor: -30_000,
  effective_on: '2026-10-25',
  status: 'pending_approval',
  effect: 'Not approved - not in the forecast',
  ...audit(user(35, 'Rachel Stanton')),
  allowed_actions: ['approve', 'reject'],
}

export const approvedVariation: ProjectVariation = {
  ...pendingVariation,
  id: 62,
  variation_number: 'VO-DMO-002',
  description: 'Additional kerbing',
  revenue_change_minor: 50_000,
  cost_change_minor: 40_000,
  status: 'approved',
  effect: 'included',
  approved_by: richardRef,
  approved_at: '2026-10-22T10:00:00Z',
  allowed_actions: [],
}

export const variations: ProjectVariations = {
  items: [pendingVariation, approvedVariation],
  total: 2,
  project_id: PROJECT_ID,
  as_at: AS_AT,
  currency_code: 'GBP',
  approved_revenue_change_minor: 50_000,
  approved_cost_change_minor: 40_000,
  pending_revenue_change_minor: 120_000,
  pending_cost_change_minor: -30_000,
  impact: { contract_value_change_minor: 50_000, budget_change_minor: 40_000, forecast_margin_change_minor: 50_000 },
  pending_label: 'Not approved - not in the forecast',
  note: 'Forecast margin moves by the approved revenue change.',
}

export const pendingForecast: ProjectForecast = {
  id: 71,
  project_id: PROJECT_ID,
  company_id: 1,
  forecast_date: '2026-11-15',
  commentary: 'Labour tightens in November.',
  lines: [
    { category: 'labour', uncommitted_minor: 300_000 },
    { category: 'contingency', uncommitted_minor: 50_000 },
  ],
  total_uncommitted_minor: 350_000,
  status: 'pending_approval',
  snapshot: null,
  ...audit(),
  allowed_actions: ['approve', 'reject'],
}

export const approvedForecast: ProjectForecast = {
  ...pendingForecast,
  id: 70,
  forecast_date: AS_AT,
  commentary: null,
  lines: [{ category: 'labour', uncommitted_minor: 250_000 }],
  total_uncommitted_minor: 250_000,
  status: 'approved',
  snapshot: { actual_minor: 1_111_100, committed_minor: 222_200, uncommitted_minor: 250_000, eac_minor: 1_583_300, revised_margin_minor: 444_400 },
  approved_by: richardRef,
  approved_at: '2026-10-29T16:00:00Z',
  allowed_actions: [],
}

export const pendingBudget: ProjectBudget = {
  id: 81,
  project_id: PROJECT_ID,
  company_id: 1,
  budget_type: 'original',
  total_minor: 1_200_000,
  status: 'pending_approval',
  notes: 'Tender budget',
  lines: [
    { category: 'materials', amount_minor: 700_000 },
    { category: 'labour', amount_minor: 400_000 },
    { category: 'contingency', amount_minor: 100_000 },
  ],
  ...audit(),
  allowed_actions: ['approve', 'reject'],
}

export const pendingTakeOn: ProjectTakeOn = {
  id: 91,
  project_id: PROJECT_ID,
  company_id: 1,
  take_on_date: '2026-09-30',
  reference: 'TO-DEMO-1',
  notes: null,
  costs: [
    { category: 'materials', amount_minor: 600_000 },
    { category: 'labour', amount_minor: 150_000 },
  ],
  total_cost_minor: 750_000,
  billed_minor: 800_000,
  status: 'pending_approval',
  ...audit(),
  allowed_actions: ['approve', 'reject'],
}

export const pendingWip: WipValuation = {
  id: 101,
  project_id: PROJECT_ID,
  project_code: BAR_F_PROJECT.code,
  project_name: BAR_F_PROJECT.name,
  company_id: 1,
  period_id: 1002,
  period_name: 'Nov 2026',
  valuation_date: '2026-11-30',
  currency_code: 'GBP',
  contract_value_minor: 5_000_000,
  actual_minor: 2_000_000,
  eac_minor: 4_000_000,
  percent_complete: '50.00',
  earned_revenue_minor: 2_500_000,
  billed_minor: 3_000_000,
  contract_position_minor: -500_000,
  onerous_provision_minor: 0,
  status: 'pending_approval',
  journal_id: null,
  ...audit(),
  allowed_actions: ['approve', 'reject'],
}

// ---- Retention ------------------------------------------------------------------------------------------------------------

export const schedule: RetentionSchedule = {
  contract_id: 4,
  contract_number: 'CT-UK-2025-910',
  company_id: 1,
  project_id: PROJECT_ID,
  project_code: BAR_F_PROJECT.code,
  customer: { id: 8, code: 'CUS-DEMO', name: 'Demo Customer Ltd' },
  as_at: AS_AT,
  currency_code: 'GBP',
  held_minor: 640_000,
  retention_rate: '4.00',
  release_1_share: '50.00',
  defects_period_months: 12,
  expected_completion_on: '2026-12-04',
  tranches: [
    { tranche: 1, certificate_type: 'practical_completion', expected_date: '2026-12-04', amount_minor: 320_000, status: 'expected', release_id: null },
    { tranche: 2, certificate_type: 'making_good_defects', expected_date: '2027-12-04', amount_minor: 320_000, status: 'expected', release_id: null },
  ],
  due_after_one_year_minor: 320_000,
  due_after_one_year_cutoff: `${Number(AS_AT.slice(0, 4)) + 1}${AS_AT.slice(4)}`,
  held_entries: [{ journal: { id: 21, journal_number: 'AR-UK-2026-09-0004' }, gl_date: '2026-09-30', amount_minor: 640_000, reference: 'INV-DEMO-1001' }],
  releases: [],
  allowed_actions: ['prepare_release'],
}

export const releasedSchedule: RetentionSchedule = {
  ...schedule,
  held_minor: 320_000,
  tranches: [
    { tranche: 1, certificate_type: 'practical_completion', expected_date: '2026-11-18', amount_minor: 320_000, status: 'released', release_id: 41 },
    { tranche: 2, certificate_type: 'making_good_defects', expected_date: '2027-11-18', amount_minor: 320_000, status: 'expected', release_id: null },
  ],
  releases: [
    { id: 41, certificate_type: 'practical_completion', certificate_number: 'PC-DEMO-001', certificate_date: '2026-11-18', release_minor: 320_000, release_invoice_number: 'INV-DEMO-5240', customer_invoice: { id: 77, invoice_number: 'INV-DEMO-5240' }, journal: { id: 88, journal_number: 'AR-UK-2026-11-0009' }, receipt_status: 'part_received', status: 'posted' },
  ],
}

export const companyRetention: CompanyRetention = {
  company_id: 1,
  as_at: AS_AT,
  currency_code: 'GBP',
  items: [{ contract_id: 4, contract_number: 'CT-UK-2025-910', project_id: PROJECT_ID, project_code: BAR_F_PROJECT.code, customer: { id: 8, code: 'CUS-DEMO', name: 'Demo Customer Ltd' }, currency_code: 'GBP', held_minor: 640_000, due_after_one_year_minor: 320_000, next_expected_date: '2026-12-04' }],
  total: 1,
  held_minor: 640_000,
  due_after_one_year_minor: 320_000,
}

export const pendingRelease: RetentionRelease = {
  id: 42,
  contract_id: 4,
  contract_number: 'CT-UK-2025-910',
  company_id: 1,
  project_id: PROJECT_ID,
  project_code: BAR_F_PROJECT.code,
  customer: { id: 8, code: 'CUS-DEMO', name: 'Demo Customer Ltd' },
  currency_code: 'GBP',
  certificate_type: 'practical_completion',
  certificate_number: 'PC-DEMO-002',
  certificate_date: '2026-11-21',
  held_before_minor: 640_000,
  release_minor: 320_000,
  held_after_minor: 320_000,
  release_invoice_number: 'INV-DEMO-5241',
  customer_invoice: null,
  journal: null,
  receipt_status: 'not_received',
  receipts: [],
  status: 'pending_approval',
  ...audit(user(34, 'Emma Whitfield')),
  allowed_actions: ['approve', 'reject'],
}

export const postedRelease: RetentionRelease = {
  ...pendingRelease,
  id: 41,
  certificate_number: 'PC-DEMO-001',
  release_invoice_number: 'INV-DEMO-5240',
  customer_invoice: { id: 77, invoice_number: 'INV-DEMO-5240', status: 'approved' },
  journal: { id: 88, journal_number: 'AR-UK-2026-11-0009' },
  receipt_status: 'received',
  receipts: [{ id: 14, receipt_number: 'RCT-DEMO-0014', status: 'approved', amount_minor: 320_000, journal: { id: 89, journal_number: 'AR-UK-2026-12-0003' } }],
  status: 'posted',
  approved_by: richardRef,
  approved_at: '2026-11-21T10:00:00Z',
  allowed_actions: [],
}
