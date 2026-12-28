import { makeMe } from '../../test/glFixtures'
import type { CostCentre } from '../../types/api'
import type { ProjectRef } from '../../types/gl'
import type {
  Balances,
  Batch,
  BatchSummary,
  CategoryPage,
  Claim,
  ClaimLine,
  ClaimSummary,
  EmployeeRef,
  ExpenseCategory,
  Requisition,
  RequisitionLine,
  RequisitionSummary,
  UnpaidClaim,
  UserRef,
} from '../../types/workforce'

/**
 * Test data for the Day 7 expense and requisition screens. Every number, name and identifier here is neutral and
 * illustrative: none is a bar figure or a bar identifier (the cost-flow tests read the bar at run time instead).
 */

export const ref = (id: number, full_name: string, job_title = 'Staff'): UserRef => ({ id, full_name, job_title })

export const callumRef = ref(51, 'Callum Reid', 'Site engineer')
export const michaelRef = ref(52, 'Michael Brennan', 'Project manager')
export const jamesRef = ref(53, 'James Holloway', 'Finance manager')
export const sophieRef = ref(54, 'Sophie Hartley', 'AP officer')

export const callumEmployee: EmployeeRef = { id: 201, employee_number: 'EMP-UK-0201', full_name: 'Callum Reid', job_title: 'Site engineer' }
export const michaelEmployee: EmployeeRef = { id: 202, employee_number: 'EMP-UK-0202', full_name: 'Michael Brennan', job_title: 'Project manager' }

const CLAIM_READS = ['gl.journals.read', 'projects.read', 'projects.finance.read']

/** An employee with a linked record: claims expenses, nothing else. */
export const claimant = makeMe(51, 'callum.reid', 'Callum Reid', ['expenses.claim', ...CLAIM_READS])
/** The claimant's line manager: approves at the manager stage and raises and approves requisitions. */
export const manager = makeMe(52, 'michael.brennan', 'Michael Brennan', ['expenses.claim', 'expenses.manager.approve', 'procurement.requisitions.create', 'procurement.requisitions.approve', ...CLAIM_READS])
/** Finance manager: reads every claim, approves at finance, approves reimbursement batches, converts requisitions. */
export const financeUser = makeMe(53, 'james.holloway', 'James Holloway', [
  'expenses.claim',
  'expenses.read',
  'expenses.finance.approve',
  'expenses.manager.approve',
  'expenses.reimburse.approve',
  'procurement.requisitions.create',
  'procurement.requisitions.approve',
  'procurement.po.prepare',
  'ap.read',
  'gl.accounts.read',
  'bank.read',
  ...CLAIM_READS,
])
/** AP officer: prepares reimbursement batches, reads every claim; cannot read bank accounts. */
export const apPreparer = makeMe(54, 'sophie.hartley', 'Sophie Hartley', ['expenses.read', 'expenses.reimburse.prepare', 'ap.read', ...CLAIM_READS])
/** An auditor: reads, changes nothing. */
export const auditorUser = makeMe(55, 'samuel.fenwick', 'Samuel Fenwick', ['expenses.read', 'ap.read', 'procurement.po.prepare', ...CLAIM_READS])
/** Holds none of the expense permissions. */
export const noExpenses = makeMe(56, 'owen.price', 'Owen Price', [])
/** A plain employee: raises requisitions, reads no ledger lists. */
export const employeeOnly = makeMe(57, 'rachel.stanton', 'Rachel Stanton', ['procurement.requisitions.create'])

export const categories: ExpenseCategory[] = [
  { id: 1, company_id: 1, code: 'TRAVEL', name: 'Travel', account_code: '6200', account_name: 'Travel and subsistence', policy_limit_minor: 15000, per: 'item', mileage_rate_minor: null, is_illustrative: true, is_active: true },
  { id: 2, company_id: 1, code: 'MILEAGE', name: 'Mileage', account_code: '6210', account_name: 'Mileage', policy_limit_minor: null, per: 'mile', mileage_rate_minor: 45, is_illustrative: true, is_active: true },
  { id: 3, company_id: 1, code: 'SUBSISTENCE', name: 'Subsistence', account_code: '6200', account_name: 'Travel and subsistence', policy_limit_minor: 4000, per: 'day', mileage_rate_minor: null, is_illustrative: true, is_active: true },
]

export const projects: ProjectRef[] = [
  { id: 7, code: 'MRD', name: 'Marlow Road Depot', company_id: 1, location: 'Test city', project_type: 'Building', currency_code: 'GBP', status: 'active' },
  { id: 8, code: 'WHF', name: 'Wharf Fit-out', company_id: 1, location: 'Test city', project_type: 'Building', currency_code: 'GBP', status: 'active' },
]

export const POLICY_LABEL = 'Policy limits and the mileage rate are illustrative, not company policy.'

export const categoryPage: CategoryPage = { items: categories, total: categories.length, policy_label: POLICY_LABEL }

export const costCentres: CostCentre[] = [
  { id: 11, code: 'CC-OPS', name: 'Operations', company_id: 1, department: { id: 5, code: 'OPS', name: 'Operations' }, owner: null, is_active: true },
  { id: 12, code: 'CC-FIN', name: 'Finance', company_id: 1, department: { id: 6, code: 'FIN', name: 'Finance' }, owner: null, is_active: true },
]

export const CLAIM_ID = 801

export const summary = (extra: Partial<ClaimSummary> = {}): ClaimSummary => ({
  id: CLAIM_ID,
  company_id: 1,
  claim_number: 'EXP-UK-2026-0900',
  status: 'draft',
  purpose: 'Site visit',
  total_minor: 6000,
  currency_code: 'GBP',
  employee: callumEmployee,
  claimant: callumRef,
  created_by: callumRef,
  submitted_at: null,
  line_count: 2,
  over_policy_lines: 0,
  reimbursement_batch: null,
  allowed_actions: [],
  ...extra,
})

const lines: ClaimLine[] = [
  {
    line_number: 1,
    expense_date: '2026-11-03',
    category: { id: 1, code: 'TRAVEL', name: 'Travel' },
    category_per: 'item',
    description: 'Train to site',
    amount_minor: 5100,
    miles_centi: null,
    project: { id: 7, code: 'MRD', name: 'Marlow Road Depot' },
    cost_centre: { id: 11, code: 'CC-OPS', name: 'Operations' },
    receipt_reference: 'RCPT-77',
    over_policy: false,
    policy_limit_minor: 15000,
    justification: null,
  },
  {
    line_number: 2,
    expense_date: '2026-11-04',
    category: { id: 2, code: 'MILEAGE', name: 'Mileage' },
    category_per: 'mile',
    description: 'Drive to client',
    amount_minor: 900,
    miles_centi: 2000,
    project: null,
    cost_centre: { id: 11, code: 'CC-OPS', name: 'Operations' },
    receipt_reference: null,
    over_policy: false,
    policy_limit_minor: null,
    justification: null,
  },
]

export const claim = (extra: Partial<Claim> = {}): Claim => ({
  ...summary(),
  lines,
  line_manager: michaelEmployee,
  manager_approver: null,
  manager_approved_at: null,
  finance_approver: null,
  approved_at: null,
  rejected_by: null,
  rejected_at: null,
  rejection_reason: null,
  approvals: [],
  journal: null,
  project_actual_lines: [],
  policy_label: POLICY_LABEL,
  ...extra,
})

/** A claim that finance has approved and posted, with one project line in the actual cost of its project. */
export const postedClaim = (extra: Partial<Claim> = {}): Claim =>
  claim({
    status: 'approved',
    submitted_at: '2026-11-05T09:00:00Z',
    manager_approver: michaelRef,
    manager_approved_at: '2026-11-06T09:00:00Z',
    finance_approver: jamesRef,
    approved_at: '2026-11-07T09:00:00Z',
    approvals: [
      { stage: 'manager', decision: 'approved', by: michaelRef, at: '2026-11-06T09:00:00Z', reason: null },
      { stage: 'finance', decision: 'approved', by: jamesRef, at: '2026-11-07T09:00:00Z', reason: null },
    ],
    journal: { id: 9001, journal_number: 'EX-UK-2026-0900' },
    project_actual_lines: [
      { project_code: 'MRD', source: 'ledger', journal_id: 9001, journal_number: 'EX-UK-2026-0900', line_number: 1, account_code: '6200', gl_date: '2026-11-07', category: 'other', counterparty_code: null, reference: 'EXP-UK-2026-0900', description: 'Train to site', amount_minor: 5100 },
    ],
    ...extra,
  })

export const batchSummary = (extra: Partial<BatchSummary> = {}): BatchSummary => ({
  id: 601,
  company_id: 1,
  batch_number: 'RMB-UK-2026-0900',
  status: 'pending_approval',
  payment_date: '2026-11-20',
  total_minor: 6000,
  currency_code: 'GBP',
  claim_count: 1,
  bank_account: { id: 3, code: 'BA-UK-GBP-02', name: 'Payroll account', gl_account_code: '1011' },
  prepared_by: sophieRef,
  prepared_at: '2026-11-18T10:00:00Z',
  allowed_actions: [],
  ...extra,
})

export const batch = (extra: Partial<Batch> = {}): Batch => ({
  ...batchSummary(),
  claims: [{ id: CLAIM_ID, claim_number: 'EXP-UK-2026-0900', employee: callumEmployee, total_minor: 6000, status: 'approved' }],
  approved_by: null,
  approved_at: null,
  rejected_by: null,
  rejected_at: null,
  rejection_reason: null,
  journal: null,
  ...extra,
})

export const unpaid: UnpaidClaim[] = [
  { id: CLAIM_ID, claim_number: 'EXP-UK-2026-0900', employee: callumEmployee, total_minor: 6000 },
  { id: CLAIM_ID + 1, claim_number: 'EXP-UK-2026-0901', employee: michaelEmployee, total_minor: 2500 },
]

export const balances = (extra: Partial<Balances> = {}): Balances => ({
  company_id: 1,
  as_at: '2026-11-30',
  account: '2240',
  currency_code: 'GBP',
  rows: [
    { employee_number: 'EMP-UK-0201', employee_name: 'Callum Reid', claimed_minor: 6000, reimbursed_minor: 0, subledger_minor: 6000, ledger_minor: 6000, difference_minor: 0 },
    { employee_number: 'EMP-UK-0202', employee_name: 'Michael Brennan', claimed_minor: 2500, reimbursed_minor: 2500, subledger_minor: 0, ledger_minor: 0, difference_minor: 0 },
  ],
  subledger_total_minor: 6000,
  ledger_total_minor: 6000,
  difference_total_minor: 0,
  note: 'The sub-ledger is claims posted less reimbursements posted.',
  ...extra,
})

// ---- Requisitions ----------------------------------------------------------------------------------------------------

export const REQ_ID = 701

export const requisitionSummary = (extra: Partial<RequisitionSummary> = {}): RequisitionSummary => ({
  id: REQ_ID,
  company_id: 1,
  requisition_number: 'REQ-UK-2026-0900',
  status: 'draft',
  needed_by: '2026-12-01',
  description: 'Fencing for the depot',
  total_minor: 30000,
  currency_code: 'GBP',
  requested_by: michaelRef,
  created_at: '2026-11-10T09:00:00Z',
  purchase_order: null,
  allowed_actions: [],
  ...extra,
})

const reqLines: RequisitionLine[] = [
  {
    line_number: 1,
    description: 'Heras fencing panels',
    account: { id: 30, code: '5100', name: 'Materials' },
    project: { id: 7, code: 'MRD', name: 'Marlow Road Depot' },
    quantity_centi: 1000,
    quantity: '10.00',
    unit: 'each',
    unit_price_minor: 3000,
    amount_minor: 30000,
    suggested_supplier: { id: 40, code: 'SUP-UK-FENCE', name: 'Fence Supplies Ltd' },
  },
]

export const requisition = (extra: Partial<Requisition> = {}): Requisition => ({
  ...requisitionSummary(),
  lines: reqLines,
  submitted_at: null,
  approved_by: null,
  approved_at: null,
  rejected_by: null,
  rejected_at: null,
  rejection_reason: null,
  converted_by: null,
  converted_at: null,
  ...extra,
})
