// Day 7 Payroll, Workforce, Expenses, Requisitions and the timesheet cost flow: response and request shapes.
// Mirrors docs/api/openapi.json and backend/app/schemas/{workforce,payroll,expenses,requisitions,contractors}.py (P5).
//
// Conventions of Days 2-6 apply:
//  - money is an integer number of minor units in `*_minor` fields (never a float); company currency unless a field says otherwise;
//  - hours are centi-hours (`*_centi`, integers) or 2 dp text; percentages and shares are 2 dp (or 4 dp) text;
//  - dates are "YYYY-MM-DD", timestamps ISO 8601 UTC; lists are `{items, total}`;
//  - `allowed_actions` is computed by the server (permission, status, segregation of duties): the UI shows an action
//    button only when it is listed;
//  - errors use the Day 1 envelope `{detail: {code, message, ...extra}}`. Codes the UI relies on: `segregation_of_duties`
//    (403), `forbidden`, `invalid_status`, `period_not_open`, `run_exists`, `net_pay_journal_exists` (extra `candidates`),
//    `net_pay_journal_mismatch` (extra `field`, `differences`), `nothing_to_pay`, `claim_not_payable` (409).
// P6b builds on the Expenses, Requisition and cost-flow shapes below.

import type { ApprovalItem, DimensionRef, DocRef, JournalLink, Page, UserRef } from './ap'

export type { DimensionRef, DocRef, JournalLink, Page, UserRef }

// ---- Approvals (AC10) -----------------------------------------------------------------------------------------

/**
 * Day 7 kinds in the approvals queue. `payroll_run`: id = run id, number = run number, counterparty = pay group, amount =
 * the employer cost the approval posts. `expense_claim`: id = claim id, action `manager_approve` or `finance_approve`,
 * counterparty = the employee. `expense_reimbursement`: id = batch id. `purchase_requisition`: id = requisition id,
 * counterparty = the requester.
 */
export type WorkforceApprovalType = 'payroll_run' | 'expense_claim' | 'expense_reimbursement' | 'purchase_requisition'

export type WorkforceApprovalAction = 'approve' | 'manager_approve' | 'finance_approve'

export type WorkforceApprovalItem = Omit<ApprovalItem, 'type' | 'action'> & { type: WorkforceApprovalType; action: WorkforceApprovalAction }

// ---- Workforce: employees, overview, rule sets ----------------------------------------------------------------------

export type EmploymentType = 'permanent' | 'fixed_term'
export type EmployeeStatus = 'active' | 'leaver'
export type EmployeeAction = 'edit' | 'change_salary'

export interface EmployeeRef {
  id: number
  employee_number: string
  full_name: string
  job_title: string
}

export interface SalaryRow {
  id: number
  annual_salary_minor: number
  effective_from: string
}

export interface PayElementRow {
  id: number
  kind: 'allowance' | 'post_tax_deduction'
  name: string
  monthly_minor: number
  account_code: string
  employee_loan_id: number | null
  effective_from: string
  effective_to: string | null
}

/** A memo allocation share (decision D3): never posted, not in project actual cost. */
export interface AllocationShare {
  cost_centre: DimensionRef
  project: DimensionRef | null
  share: string
  effective_from: string
}

export interface PayslipRef {
  run_id: number
  run_number: string
  pay_date: string
  status: string
}

export interface EmployeePay {
  salary_history: SalaryRow[]
  pay_elements: PayElementRow[]
  allocations: AllocationShare[]
  payslips: PayslipRef[]
  allocation_label: string
}

export interface EmployeeSummary {
  id: number
  company_id: number
  employee_number: string
  first_name: string
  last_name: string
  full_name: string
  job_title: string
  department: DimensionRef
  cost_centre: DimensionRef
  employment_type: EmploymentType
  pay_group: string
  /** False for a pay group the demo does not process (`pay_group_note` says so). */
  pay_group_processed: boolean
  pay_group_note: string | null
  status: EmployeeStatus
  start_date: string
  leave_date: string | null
  line_manager: EmployeeRef | null
  has_linked_user: boolean
  pay_visible: boolean
  /** Null unless the caller holds `payroll.read` or this is the caller's own record. */
  annual_salary_minor: number | null
  currency_code: string
  allowed_actions: EmployeeAction[]
}

/** `pay` is null unless the caller holds `payroll.read` or this is the caller's own record. */
export interface Employee extends EmployeeSummary {
  pay: EmployeePay | null
  /** Verbatim from the stored rule set whenever `pay` is present; null when pay is hidden. */
  scope_warning: string | null
}

export interface EmployeePage extends Page<EmployeeSummary> {
  pay_visible: boolean
}

export interface EmployeeFilters {
  q?: string
  status?: EmployeeStatus
  pay_group?: string
  limit?: number
  offset?: number
}

export interface EmployeeCreateInput {
  company_id: number
  first_name: string
  last_name: string
  job_title: string
  cost_centre_id: number
  department_id?: number | null
  employment_type: EmploymentType
  pay_group: string
  start_date: string
  line_manager_employee_id?: number | null
  user_id?: number | null
  annual_salary_minor?: number | null
  salary_effective_from?: string | null
}

export type EmployeeUpdateInput = Partial<Omit<EmployeeCreateInput, 'company_id' | 'annual_salary_minor' | 'salary_effective_from'>> & {
  leave_date?: string | null
  status?: EmployeeStatus
}

export interface SalaryChangeInput {
  annual_salary_minor: number
  effective_from: string
}

export interface PayGroupRow {
  pay_group: string
  employees: number
  processed_in_demo: boolean
  note: string
}

export interface ContractorRow {
  id: number
  code: string
  name: string
  engagement_type: string
  is_active: boolean
}

export interface Workforce {
  company_id: number
  employees: { total: number; active: number; leavers: number; by_pay_group: PayGroupRow[] }
  /** Null without `contractors.read`. */
  contractors: { total: number; active: number; items: ContractorRow[] } | null
  note: string
}

export interface RuleSet {
  id: number
  company_id: number
  code: string
  label: string
  effective_from: string
  hours_divisor: number
  overtime_multiplier: string
  employee_pension_pct: string
  employer_pension_pct: string
  income_tax_pct: string
  income_tax_threshold_minor: number
  employee_nic_pct: string
  employee_nic_threshold_minor: number
  employer_nic_pct: string
  employer_nic_threshold_minor: number
  is_illustrative: boolean
  scope_warning: string
  in_use: boolean
}

export interface RuleSetPage extends Page<RuleSet> {
  scope_warning: string | null
}

// ---- Payroll (scenario G) ---------------------------------------------------------------------------------------------

export type RunStatus = 'draft' | 'calculated' | 'pending_approval' | 'approved' | 'paid'
export type RunAction = 'set_inputs' | 'calculate' | 'submit' | 'approve' | 'reject' | 'pay' | 'adopt_net_pay'
export type NetPayMode = 'posted' | 'adopted'

/** The twelve payslip components: the keys of scenario G `expected.per_employee`. Stable test ids `pr-<EMPLOYEE ID>-<key>`. */
export const COMPONENT_KEYS = [
  'salary_minor',
  'overtime_minor',
  'allowances_minor',
  'gross_pay_minor',
  'employee_pension_minor',
  'income_tax_minor',
  'employee_nic_minor',
  'other_deductions_minor',
  'net_pay_minor',
  'employer_nic_minor',
  'employer_pension_minor',
  'employer_cost_minor',
] as const
export type ComponentKey = (typeof COMPONENT_KEYS)[number]

/** Every key null before the run is calculated. */
export type Components = { [K in ComponentKey]: number | null }
/** Σ of every component: the keys of scenario G `expected.totals`. Test ids `pr-total-<key>`. */
export type Totals = { [K in ComponentKey]: number }

/** The run's headline figures (API names). The bar's names for the ledger ones carry the date: see `FIGURE_BAR_KEY` in features/payroll. */
export interface RunFigures {
  gross_pay_minor: number
  overtime_minor: number
  allowances_minor: number
  total_employee_deductions_minor: number
  net_pay_minor: number
  employer_nic_minor: number
  employer_pension_minor: number
  total_employer_cost_minor: number
  paye_and_nic_payable_minor: number
  pension_payable_minor: number
  net_wages_payable_after_payment_minor: number
}

export interface JournalLineView {
  line: number
  account: string
  side: 'Dr' | 'Cr'
  txn_currency: string
  txn_amount_minor: number
  rate: string
  functional_amount_minor: number
  dimensions: Record<string, unknown>
}

export interface JournalPreview {
  run_number: string
  company_id: number
  gl_date: string
  description: string
  source: string
  lines: JournalLineView[]
  totals: { dr_functional_minor: number; cr_functional_minor: number }
}

export interface Payslip {
  run_id: number
  run_number: string
  employee_id: number
  employee_number: string
  employee_name: string
  job_title: string
  cost_centre_id: number
  overtime_hours_centi: number
  components: Components
  scope_warning: string
}

export interface PayslipDetail extends Payslip {
  run_status: string
  pay_period_start: string
  pay_period_end: string
  pay_date: string
  currency_code: string
  cost_centre: DimensionRef
}

/** A posted manual journal that references the run: a stand-in for its net pay (for example Day 4's L5). */
export interface NetPayCandidate {
  journal_id: number
  journal_number: string | null
  gl_date: string
  reference: string | null
  description: string
  lines: JournalLineView[]
  adoptable: boolean
  differences: Record<string, unknown>[]
  blocks_posting: boolean
}

export interface NetPayCandidatePage extends Page<NetPayCandidate> {
  run_id: number
  run_number: string
  status: string
  net_pay_minor: number
  net_pay_preview: JournalPreview | null
  scope_warning: string
}

export interface BankAccountRef {
  id: number
  code: string
  name: string
  gl_account_code: string
}

export interface AllocationLine {
  employee_id: number
  employee_number: string
  cost_centre_id: number
  cost_centre_code: string
  cost_centre_name: string
  project_id: number | null
  project_code: string | null
  share: string
  amount_minor: number
}

/** Memo allocation (decision D3): NOT posted to the ledger and not in project actual cost. */
export interface Allocation {
  run_id: number
  run_number: string
  label: string
  posted: boolean
  lines: AllocationLine[]
  by_cost_centre: { cost_centre_id: number; code: string; amount_minor: number }[]
  by_project: { project_id: number; code: string; amount_minor: number }[]
  total_minor: number
  employer_cost_minor: number
  difference_minor: number
  ties_to_employer_cost: boolean
  scope_warning: string
}

export interface RunSummary {
  id: number
  company_id: number
  run_number: string
  pay_group: string
  pay_period_start: string
  pay_period_end: string
  pay_date: string
  gl_date: string
  status: RunStatus
  employee_count: number
  currency_code: string
  total_net_pay_minor: number
  total_employer_cost_minor: number
  rule_set_code: string
  /** Shown verbatim on every screen that shows a figure. */
  scope_warning: string
  allowed_actions: RunAction[]
}

export interface Run extends RunSummary {
  period_id: number
  bank_account: BankAccountRef
  rule_set: RuleSet
  totals: Totals
  figures: RunFigures
  /** The date the ledger balances in `figures` are read at (the pay period end). */
  figures_as_at: string
  payslips: Payslip[]
  /** G-J1 once approved. */
  journal: JournalLink | null
  /** G-J2: posted by the run, or an adopted manual stand-in. */
  net_pay_journal: JournalLink | null
  net_pay_mode: NetPayMode | null
  /** Before approval. */
  journal_preview: JournalPreview | null
  /** When approved and the net pay is not yet settled. */
  net_pay_preview: JournalPreview | null
  net_pay_candidates: NetPayCandidate[]
  prepared_by: UserRef
  submitted_by: UserRef | null
  approved_by: UserRef | null
  adopted_by: UserRef | null
  last_rejection: { by: UserRef; at: string; reason: string } | null
  allocation: Allocation
  loan_repayments: Record<string, unknown>[]
}

export interface RunFilters {
  status?: RunStatus
  limit?: number
  offset?: number
}

export interface RunCreateInput {
  company_id: number
  pay_group: string
  pay_period_start: string
  pay_period_end: string
  pay_date: string
  gl_date: string
  bank_account_id?: number
  bank_account_code?: string
  run_number?: string
  rule_set_code?: string
}

export interface RunInputsBody {
  items: { employee_id?: number; employee_number?: string; overtime_hours_centi: number }[]
}

export interface LiabilityAccount {
  account: string
  name: string
  ledger_minor: number
  subledger_minor: number
  difference_minor: number
}

export interface LiabilityRun {
  run_id: number
  run_number: string
  status: string
  gl_date: string
  paye_nic_minor: number
  pension_minor: number
  net_wages_minor: number
  net_wages_paid_minor: number
  net_wages_unpaid_minor: number
}

export interface Loan {
  loan_id: number
  employee_id: number
  employee_number: string
  description: string
  bf_date: string
  balance_bf_minor: number
  repayments: { run_id: number; run_number: string; gl_date: string; amount_minor: number }[]
  repaid_minor: number
  balance_minor: number
}

export interface LoanRegister {
  company_id: number
  as_at: string
  currency_code: string
  loans: Loan[]
  total_balance_minor: number
  ledger_1190_minor: number
  difference_minor: number
  scope_warning: string | null
}

export interface Liabilities {
  company_id: number
  as_at: string
  currency_code: string
  accounts: LiabilityAccount[]
  runs: LiabilityRun[]
  loans: LoanRegister
  note: string
  scope_warning: string | null
}

// ---- Expenses (AC8) -----------------------------------------------------------------------------------------------------

export type ClaimStatus = 'draft' | 'submitted' | 'manager_approved' | 'approved' | 'rejected' | 'paid'
export type ClaimAction = 'edit' | 'submit' | 'manager_approve' | 'finance_approve' | 'reject'
export type ClaimStage = 'manager' | 'finance'
export type CategoryPer = 'item' | 'day' | 'mile'

export interface ExpenseCategory {
  id: number
  company_id: number
  code: string
  name: string
  account_code: string
  account_name: string
  policy_limit_minor: number | null
  per: CategoryPer
  /** Illustrative mileage rate per mile (minor units) for `per: 'mile'` categories. */
  mileage_rate_minor: number | null
  is_illustrative: boolean
  is_active: boolean
}

export interface CategoryPage extends Page<ExpenseCategory> {
  policy_label: string
}

export interface ClaimLine {
  line_number: number
  expense_date: string
  category: DimensionRef
  category_per: CategoryPer
  description: string
  amount_minor: number
  miles_centi: number | null
  project: DimensionRef | null
  cost_centre: DimensionRef
  receipt_reference: string | null
  over_policy: boolean
  policy_limit_minor: number | null
  justification: string | null
}

export interface ClaimApprovalRow {
  stage: ClaimStage
  decision: 'approved' | 'rejected'
  by: UserRef
  at: string
  reason: string | null
}

export interface BatchRef {
  id: number
  batch_number: string
  status: string
}

export interface ClaimSummary {
  id: number
  company_id: number
  claim_number: string
  status: ClaimStatus
  purpose: string
  total_minor: number
  currency_code: string
  employee: EmployeeRef
  claimant: UserRef | null
  created_by: UserRef
  submitted_at: string | null
  line_count: number
  over_policy_lines: number
  reimbursement_batch: BatchRef | null
  allowed_actions: ClaimAction[]
}

/** A Day 6 project actual-cost line that the claim's journal produced. */
export interface ProjectActualLine {
  project_code: string
  source: string
  journal_id: number | null
  journal_number: string | null
  line_number: number | null
  account_code: string | null
  gl_date: string | null
  category: string
  counterparty_code: string | null
  reference: string | null
  description: string
  amount_minor: number
}

export interface Claim extends ClaimSummary {
  lines: ClaimLine[]
  line_manager: EmployeeRef | null
  manager_approver: UserRef | null
  manager_approved_at: string | null
  finance_approver: UserRef | null
  approved_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  rejection_reason: string | null
  approvals: ClaimApprovalRow[]
  journal: JournalLink | null
  project_actual_lines: ProjectActualLine[]
  policy_label: string
}

export interface ClaimLineInput {
  expense_date: string
  category_id?: number
  category_code?: string
  description: string
  amount_minor?: number
  miles_centi?: number
  project_id?: number
  project_code?: string
  cost_centre_id?: number
  cost_centre_code?: string
  receipt_reference?: string
  justification?: string
}

export interface ClaimCreateInput {
  company_id: number
  employee_id?: number
  purpose: string
  claim_date?: string
  lines: ClaimLineInput[]
}

export interface ClaimUpdateInput {
  purpose?: string
  lines?: ClaimLineInput[]
}

export type BatchStatus = 'pending_approval' | 'approved' | 'rejected'
export type BatchAction = 'approve' | 'reject'

export interface BatchClaim {
  id: number
  claim_number: string
  employee: EmployeeRef
  total_minor: number
  status: string
}

export interface BatchSummary {
  id: number
  company_id: number
  batch_number: string
  status: BatchStatus
  payment_date: string
  total_minor: number
  currency_code: string
  claim_count: number
  bank_account: BankAccountRef
  prepared_by: UserRef
  prepared_at: string
  allowed_actions: BatchAction[]
}

export interface Batch extends BatchSummary {
  claims: BatchClaim[]
  approved_by: UserRef | null
  approved_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  rejection_reason: string | null
  journal: JournalLink | null
}

export interface UnpaidClaim {
  id: number
  claim_number: string
  employee: EmployeeRef
  total_minor: number
}

export interface BatchPage extends Page<BatchSummary> {
  /** Approved claims in no batch: the candidates for a new batch. */
  unpaid_claims: UnpaidClaim[]
}

export interface BatchCreateInput {
  company_id: number
  bank_account_id?: number
  bank_account_code?: string
  payment_date: string
  claim_ids?: number[]
}

export interface BalanceRow {
  employee_number: string | null
  employee_name: string | null
  claimed_minor: number
  reimbursed_minor: number
  subledger_minor: number
  ledger_minor: number
  difference_minor: number
}

export interface Balances {
  company_id: number
  as_at: string
  account: string
  currency_code: string
  rows: BalanceRow[]
  subledger_total_minor: number
  ledger_total_minor: number
  difference_total_minor: number
  note: string
}

// ---- Purchase requisitions (AC9) ------------------------------------------------------------------------------------------

export type RequisitionStatus = 'draft' | 'pending_approval' | 'approved' | 'rejected' | 'converted' | 'cancelled'
export type RequisitionAction = 'edit' | 'submit' | 'approve' | 'reject' | 'convert'

export interface RequisitionLine {
  line_number: number
  description: string
  account: DimensionRef
  project: DimensionRef | null
  quantity_centi: number
  quantity: string
  unit: string
  unit_price_minor: number
  amount_minor: number
  suggested_supplier: DimensionRef | null
}

export interface RequisitionSummary {
  id: number
  company_id: number
  requisition_number: string
  status: RequisitionStatus
  needed_by: string | null
  description: string | null
  total_minor: number
  currency_code: string
  requested_by: UserRef
  created_at: string
  purchase_order: DocRef | null
  allowed_actions: RequisitionAction[]
}

export interface Requisition extends RequisitionSummary {
  lines: RequisitionLine[]
  submitted_at: string | null
  approved_by: UserRef | null
  approved_at: string | null
  rejected_by: UserRef | null
  rejected_at: string | null
  rejection_reason: string | null
  converted_by: UserRef | null
  converted_at: string | null
}

export interface RequisitionLineInput {
  description: string
  account_code: string
  project_code?: string
  quantity_centi: number
  unit: string
  unit_price_minor: number
  suggested_supplier_code?: string
}

export interface RequisitionCreateInput {
  company_id: number
  needed_by?: string
  description?: string
  requisition_date?: string
  lines: RequisitionLineInput[]
}

export interface RequisitionUpdateInput {
  needed_by?: string
  description?: string
  lines?: RequisitionLineInput[]
}

// ---- Timesheet cost flow (scenario B, AC7) ---------------------------------------------------------------------------------

export interface CostFlowJournalLine {
  line: number
  account: string
  side: 'Dr' | 'Cr'
  currency_code: string
  transaction_amount_minor: number
  exchange_rate: string
  functional_amount_minor: number
  project: string | null
  counterparty_type: string | null
  counterparty_code: string | null
  bank_ref: string | null
}

export interface CostFlowJournal {
  journal_id: number
  journal_number: string | null
  source: string
  source_reference: string | null
  gl_date: string
  status: string
  description: string
  total_debit_minor: number
  total_credit_minor: number
  lines: CostFlowJournalLine[]
}

export type CostFlowActualLine = ProjectActualLine

export interface ContingentLiability {
  hours_disputed: string
  amount_minor: number
  currency_code: string
  dispute_reason: string | null
  recognition: 'disclosed_not_provided'
  standard: string
  statement: string
}

/** The keys of scenario B `expected.figures`. Test ids `wf-b-<key>`; hours are 2 dp text. */
export interface CostFlowFigures {
  hours_submitted: string
  hours_approved: string
  hours_disputed: string
  submitted_value_not_posted_minor: number
  approved_hours_payable_minor: number
  disputed_value_not_posted_minor: number
  project_lct_subcontractor_cost_minor: number
  amount_paid_minor: number
  contractor_balance_after_payment_minor: number | null
  timesheet_status: string
}

export interface CostFlowLink {
  type: 'timesheet' | 'supplier_invoice' | 'journal' | 'project' | 'supplier_payment'
  id: number
  number: string | null
}

export interface CostFlow {
  timesheet: {
    id: number
    number: string
    status: string
    status_text: string
    period_start: string
    period_end: string
    submitted_date: string
    approved_by_user_id: number | null
    approved_at: string | null
    dispute_reason: string | null
    assignment_number: string
    contractor_code: string
    contractor_name: string
    project_code: string
    hourly_rate_minor: number
    currency_code: string
  }
  hours: { submitted_centi: number; approved_centi: number; disputed_centi: number; submitted: string; approved: string; disputed: string }
  values: { submitted_value_not_posted_minor: number; approved_hours_payable_minor: number; disputed_value_not_posted_minor: number }
  self_bill: { id: number; number: string; status: string; invoice_date: string; total_minor: number; journal_id: number | null } | null
  b_j1: CostFlowJournal | null
  project_actual: { project_code: string; as_at: string; category: string | null; lines: CostFlowActualLine[]; from_this_timesheet_minor: number }
  payment: {
    id: number
    number: string
    amount_minor: number
    currency_code: string
    payment_date: string | null
    batch_number: string | null
    batch_status: string | null
    journal_id: number | null
  } | null
  b_j2: CostFlowJournal | null
  reconciliation: {
    approved_hours_x_rate_minor: number
    self_bill_total_minor: number | null
    journal_5200_line_minor: number | null
    project_actual_from_timesheet_minor: number | null
    amount_paid_minor: number | null
    reconciled: boolean
    missing: string[]
    difference_minor: number
  }
  disputed: {
    contingent_liability: ContingentLiability | null
    posted_5200_minor: number
    posted_5200_over_approved_minor: number
    payable_2100_over_approved_minor: number
    paid_over_approved_minor: number
    accrual_2150_entries: number
    has_no_books_effect: boolean
  }
  journals_referencing: { count: number; journal_ids: number[] }
  figures: CostFlowFigures
  links: {
    timesheet: CostFlowLink
    self_bill: CostFlowLink | null
    b_j1: CostFlowLink | null
    project_actual_costs: CostFlowLink | null
    payment: CostFlowLink | null
    b_j2: CostFlowLink | null
  }
  allowed_actions: string[]
  note: string
}
