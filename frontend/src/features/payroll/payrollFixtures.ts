import { makeMe } from '../../test/glFixtures'
import type {
  Allocation,
  Components,
  Employee,
  EmployeeSummary,
  JournalLineView,
  JournalPreview,
  Liabilities,
  NetPayCandidate,
  PayslipDetail,
  Payslip,
  Run,
  RunAction,
  RunFigures,
  RunStatus,
  RuleSet,
  Totals,
  UserRef,
  Workforce,
} from '../../types/workforce'
import { BAR_G_FIGURES, BAR_G_J1_LINES, BAR_G_J2_LINES, BAR_G_PER_EMPLOYEE, BAR_G_RUN, BAR_G_SCOPE_WARNING, BAR_G_TOTALS, type BarJournalLine } from './barFixtureG'

/**
 * Test data. The payroll figures, the run's identifiers and dates, the scope warning and the journal lines come from the
 * frozen bar's scenario G, read at run time (`barFixtureG.ts`): none is typed here. Every other value is neutral.
 */

export const RUN_ID = 7
export const RUN_NUMBER = BAR_G_RUN.id
export const EMPLOYEE_NUMBERS = Object.keys(BAR_G_PER_EMPLOYEE)

const READS = ['gl.journals.read', 'projects.finance.read', 'contractors.read']

/** Prepares and reads payroll (HR/Payroll): no approval. */
export const hr = makeMe(51, 'una.preparer', 'Una Preparer', [...READS, 'payroll.read', 'payroll.prepare', 'workforce.employees.read'])
/** Approves and adopts (finance control): no preparation. */
export const fc = makeMe(52, 'ivan.approver', 'Ivan Approver', [...READS, 'payroll.read', 'payroll.approve', 'workforce.employees.read'])
/** Reads everything, changes nothing. */
export const auditor = makeMe(53, 'ada.reader', 'Ada Reader', ['payroll.read', 'workforce.employees.read', 'gl.journals.read'])
/** A project manager: names and roles, no pay. */
export const pm = makeMe(54, 'pat.manager', 'Pat Manager', ['workforce.employees.read'])
/** An EMPLOYEE-role user: may claim expenses, holds no payroll or workforce permission. */
export const employeeUser = makeMe(57, 'callum.reid', 'Callum Reid', ['expenses.claim'])
/** Nothing in Payroll. */
export const nobody = makeMe(55, 'nia.nobody', 'Nia Nobody', [])
/** A workforce reader without contractor access. */
export const hrNoContractors = makeMe(56, 'hal.noctr', 'Hal Nocontractors', ['payroll.read', 'workforce.employees.read'])

export const user = (id: number, full_name: string): UserRef => ({ id, full_name, job_title: 'Finance' })
export const unaRef = user(51, 'Una Preparer')
export const ivanRef = user(52, 'Ivan Approver')

const employeeId = (number: string) => 100 + EMPLOYEE_NUMBERS.indexOf(number)

export function makePayslip(number: string, calculated = true): Payslip {
  const bar = BAR_G_PER_EMPLOYEE[number] ?? {}
  const components = Object.fromEntries(Object.keys(bar).map((key) => [key, calculated ? (bar[key] as number) : null])) as unknown as Components
  return {
    run_id: RUN_ID,
    run_number: RUN_NUMBER,
    employee_id: employeeId(number),
    employee_number: number,
    employee_name: `Test Employee ${EMPLOYEE_NUMBERS.indexOf(number) + 1}`,
    job_title: 'Test role',
    cost_centre_id: 20,
    overtime_hours_centi: 0,
    components,
    scope_warning: BAR_G_SCOPE_WARNING,
  }
}

const viewLine = (line: BarJournalLine, dimensions: Record<string, unknown> = line.dimensions): JournalLineView => ({
  line: line.line,
  account: line.account,
  side: line.side,
  txn_currency: line.txn_currency,
  txn_amount_minor: line.txn_amount_minor,
  rate: line.rate,
  functional_amount_minor: line.functional_amount_minor,
  dimensions,
})

const sum = (lines: BarJournalLine[], side: 'Dr' | 'Cr') => lines.filter((line) => line.side === side).reduce((total, line) => total + line.functional_amount_minor, 0)

export const journalPreview: JournalPreview = {
  run_number: RUN_NUMBER,
  company_id: 1,
  gl_date: BAR_G_RUN.gl_date,
  description: 'Payroll journal of the run',
  source: 'payroll',
  lines: BAR_G_J1_LINES.map((line) => viewLine(line)),
  totals: { dr_functional_minor: sum(BAR_G_J1_LINES, 'Dr'), cr_functional_minor: sum(BAR_G_J1_LINES, 'Cr') },
}

/** What the run would post as net pay: the bar's second journal, with no bank reference (a match adds that later). */
export const netPayPreview: JournalPreview = {
  run_number: RUN_NUMBER,
  company_id: 1,
  gl_date: BAR_G_RUN.pay_date,
  description: 'Net pay of the run',
  source: 'payroll',
  lines: BAR_G_J2_LINES.map((line) => viewLine(line, {})),
  totals: { dr_functional_minor: sum(BAR_G_J2_LINES, 'Dr'), cr_functional_minor: sum(BAR_G_J2_LINES, 'Cr') },
}

export const STAND_IN_ID = 31
export const standIn: NetPayCandidate = {
  journal_id: STAND_IN_ID,
  journal_number: 'JNL-TEST-0031',
  gl_date: BAR_G_RUN.pay_date,
  reference: RUN_NUMBER,
  description: 'Manual net pay journal',
  lines: BAR_G_J2_LINES.map((line) => viewLine(line)),
  adoptable: true,
  differences: [],
  blocks_posting: true,
}

export const mismatched: NetPayCandidate = {
  ...standIn,
  journal_id: 32,
  journal_number: 'JNL-TEST-0032',
  adoptable: false,
  differences: [{ field: 'amount', run: BAR_G_TOTALS.net_pay_minor, journal: (BAR_G_TOTALS.net_pay_minor ?? 0) + 100 }],
  blocks_posting: true,
}

const totals = BAR_G_TOTALS as unknown as Totals

/** The figures with the API's key names; the two ledger balances are the bar's `..._at_<date>_...` keys. */
const figures: RunFigures = {
  gross_pay_minor: BAR_G_FIGURES.gross_pay_minor as number,
  overtime_minor: BAR_G_FIGURES.overtime_minor as number,
  allowances_minor: BAR_G_FIGURES.allowances_minor as number,
  total_employee_deductions_minor: BAR_G_FIGURES.total_employee_deductions_minor as number,
  net_pay_minor: BAR_G_FIGURES.net_pay_minor as number,
  employer_nic_minor: BAR_G_FIGURES.employer_nic_minor as number,
  employer_pension_minor: BAR_G_FIGURES.employer_pension_minor as number,
  total_employer_cost_minor: BAR_G_FIGURES.total_employer_cost_minor as number,
  paye_and_nic_payable_minor: Object.entries(BAR_G_FIGURES).find(([key]) => key.startsWith('paye_and_nic_payable_at_'))?.[1] as number,
  pension_payable_minor: Object.entries(BAR_G_FIGURES).find(([key]) => key.startsWith('pension_payable_at_'))?.[1] as number,
  net_wages_payable_after_payment_minor: BAR_G_FIGURES.net_wages_payable_after_payment_minor as number,
}

export const ruleSet: RuleSet = {
  id: 3,
  company_id: 1,
  code: 'TEST-RULES',
  label: 'Test illustrative rules',
  effective_from: '2026-04-01',
  hours_divisor: 2000,
  overtime_multiplier: '1.75',
  employee_pension_pct: '4.50',
  employer_pension_pct: '7.25',
  income_tax_pct: '19.00',
  income_tax_threshold_minor: 111100,
  employee_nic_pct: '7.00',
  employee_nic_threshold_minor: 122200,
  employer_nic_pct: '14.00',
  employer_nic_threshold_minor: 33300,
  is_illustrative: true,
  scope_warning: BAR_G_SCOPE_WARNING,
  in_use: true,
}

export const allocation: Allocation = {
  run_id: RUN_ID,
  run_number: RUN_NUMBER,
  label: 'Memo allocation — not posted to the ledger; not in project actual cost',
  posted: false,
  lines: EMPLOYEE_NUMBERS.map((number, index) => ({
    employee_id: employeeId(number),
    employee_number: number,
    cost_centre_id: 20 + index,
    cost_centre_code: `CC${index + 1}`,
    cost_centre_name: `Centre ${index + 1}`,
    project_id: index === 0 ? 5 : null,
    project_code: index === 0 ? 'ZZP' : null,
    share: '100.00',
    amount_minor: BAR_G_PER_EMPLOYEE[number]?.employer_cost_minor ?? 0,
  })),
  by_cost_centre: EMPLOYEE_NUMBERS.map((number, index) => ({ cost_centre_id: 20 + index, code: `CC${index + 1}`, amount_minor: BAR_G_PER_EMPLOYEE[number]?.employer_cost_minor ?? 0 })),
  by_project: [{ project_id: 5, code: 'ZZP', amount_minor: BAR_G_PER_EMPLOYEE[EMPLOYEE_NUMBERS[0] ?? '']?.employer_cost_minor ?? 0 }],
  total_minor: totals.employer_cost_minor,
  employer_cost_minor: totals.employer_cost_minor,
  difference_minor: 0,
  ties_to_employer_cost: true,
  scope_warning: BAR_G_SCOPE_WARNING,
}

export function makeRun(status: RunStatus, allowed: RunAction[], extra: Partial<Run> = {}): Run {
  const calculated = status !== 'draft'
  return {
    id: RUN_ID,
    company_id: 1,
    run_number: RUN_NUMBER,
    pay_group: 'TEST-GROUP',
    pay_period_start: BAR_G_RUN.pay_period_start,
    pay_period_end: BAR_G_RUN.pay_period_end,
    pay_date: BAR_G_RUN.pay_date,
    gl_date: BAR_G_RUN.gl_date,
    status,
    employee_count: EMPLOYEE_NUMBERS.length,
    currency_code: 'GBP',
    total_net_pay_minor: totals.net_pay_minor,
    total_employer_cost_minor: totals.employer_cost_minor,
    rule_set_code: ruleSet.code,
    scope_warning: BAR_G_SCOPE_WARNING,
    allowed_actions: allowed,
    period_id: 9,
    bank_account: { id: 8, code: 'BA-TEST-01', name: 'Test payroll account', gl_account_code: BAR_G_RUN.net_pay_paid_from },
    rule_set: ruleSet,
    totals,
    figures,
    figures_as_at: BAR_G_RUN.pay_period_end,
    payslips: EMPLOYEE_NUMBERS.map((number) => makePayslip(number, calculated)),
    journal: null,
    net_pay_journal: null,
    net_pay_mode: null,
    journal_preview: calculated ? journalPreview : null,
    net_pay_preview: null,
    net_pay_candidates: [],
    prepared_by: unaRef,
    submitted_by: null,
    approved_by: null,
    adopted_by: null,
    last_rejection: null,
    allocation,
    loan_repayments: [],
    ...extra,
  }
}

export function makePayslipDetail(number: string): PayslipDetail {
  return {
    ...makePayslip(number),
    run_status: 'approved',
    pay_period_start: BAR_G_RUN.pay_period_start,
    pay_period_end: BAR_G_RUN.pay_period_end,
    pay_date: BAR_G_RUN.pay_date,
    currency_code: 'GBP',
    cost_centre: { id: 20, code: 'CC1', name: 'Centre 1' },
  }
}

export function makeEmployee(id: number, number: string, extra: Partial<EmployeeSummary> = {}): EmployeeSummary {
  return {
    id,
    company_id: 1,
    employee_number: number,
    first_name: 'Test',
    last_name: `Employee ${id}`,
    full_name: `Test Employee ${id}`,
    job_title: 'Test role',
    department: { id: 3, code: 'OPS', name: 'Operations' },
    cost_centre: { id: 20, code: 'CC1', name: 'Centre 1' },
    employment_type: 'permanent',
    pay_group: 'TEST-GROUP',
    pay_group_processed: true,
    pay_group_note: null,
    status: 'active',
    start_date: '2024-01-15',
    leave_date: null,
    line_manager: null,
    has_linked_user: false,
    pay_visible: true,
    annual_salary_minor: 3_000_000,
    currency_code: 'GBP',
    allowed_actions: [],
    ...extra,
  }
}

export const NOT_PROCESSED_NOTE = 'Not processed in the demo: this pay group has no payroll run in the ledger.'

export const employees: EmployeeSummary[] = [
  makeEmployee(101, EMPLOYEE_NUMBERS[0] ?? 'EMP-1'),
  makeEmployee(150, 'EMP-TEST-0150', { pay_group: 'OTHER-GROUP', pay_group_processed: false, pay_group_note: NOT_PROCESSED_NOTE }),
]

export const employeeDetail: Employee = {
  ...employees[0]!,
  line_manager: { id: 150, employee_number: 'EMP-TEST-0150', full_name: 'Test Employee 150', job_title: 'Manager' },
  pay: {
    salary_history: [
      { id: 1, annual_salary_minor: 3_000_000, effective_from: '2026-04-01' },
      { id: 2, annual_salary_minor: 2_800_000, effective_from: '2025-04-01' },
    ],
    pay_elements: [
      { id: 1, kind: 'allowance', name: 'Test allowance', monthly_minor: 12_300, account_code: '6020', employee_loan_id: null, effective_from: '2025-04-01', effective_to: null },
      { id: 2, kind: 'post_tax_deduction', name: 'Test loan repayment', monthly_minor: 4_500, account_code: '1190', employee_loan_id: 4, effective_from: '2025-04-01', effective_to: null },
    ],
    allocations: [{ cost_centre: { id: 20, code: 'CC1', name: 'Centre 1' }, project: { id: 5, code: 'ZZP', name: 'Sample Depot' }, share: '100.00', effective_from: '2025-04-01' }],
    payslips: [{ run_id: RUN_ID, run_number: RUN_NUMBER, pay_date: BAR_G_RUN.pay_date, status: 'paid' }],
    allocation_label: 'Memo allocation — not posted to the ledger; not in project actual cost',
  },
  scope_warning: BAR_G_SCOPE_WARNING,
}

export const workforce: Workforce = {
  company_id: 1,
  employees: {
    total: 250,
    active: 245,
    leavers: 5,
    by_pay_group: [
      { pay_group: 'TEST-GROUP', employees: 3, processed_in_demo: true, note: 'Processed through the demo payroll.' },
      { pay_group: 'OTHER-GROUP', employees: 247, processed_in_demo: false, note: NOT_PROCESSED_NOTE },
    ],
  },
  contractors: {
    total: 2,
    active: 1,
    items: [
      { id: 61, code: 'CTR-TEST-1', name: 'Test Contractor One', engagement_type: 'limited_company', is_active: true },
      { id: 62, code: 'CTR-TEST-2', name: 'Test Contractor Two', engagement_type: 'sole_trader', is_active: false },
    ],
  },
  note: 'Employees are paid through payroll; contractors through approved timesheets.',
}

export const liabilities: Liabilities = {
  company_id: 1,
  as_at: BAR_G_RUN.pay_period_end,
  currency_code: 'GBP',
  accounts: [
    { account: '2210', name: 'PAYE and NIC payable', ledger_minor: figures.paye_and_nic_payable_minor, subledger_minor: figures.paye_and_nic_payable_minor, difference_minor: 0 },
    { account: '2220', name: 'Pension payable', ledger_minor: figures.pension_payable_minor, subledger_minor: figures.pension_payable_minor, difference_minor: 0 },
    { account: '2230', name: 'Net wages payable', ledger_minor: 5_000, subledger_minor: 4_000, difference_minor: 1_000 },
    { account: '1190', name: 'Employee loans', ledger_minor: 172_000, subledger_minor: 172_000, difference_minor: 0 },
  ],
  runs: [{ run_id: RUN_ID, run_number: RUN_NUMBER, status: 'paid', gl_date: BAR_G_RUN.gl_date, paye_nic_minor: figures.paye_and_nic_payable_minor, pension_minor: figures.pension_payable_minor, net_wages_minor: 5_000, net_wages_paid_minor: 4_000, net_wages_unpaid_minor: 1_000 }],
  loans: {
    company_id: 1,
    as_at: BAR_G_RUN.pay_period_end,
    currency_code: 'GBP',
    loans: [
      {
        loan_id: 4,
        employee_id: 101,
        employee_number: EMPLOYEE_NUMBERS[1] ?? 'EMP-2',
        description: 'Test season ticket loan',
        bf_date: '2026-09-30',
        balance_bf_minor: 187_000,
        repayments: [{ run_id: RUN_ID, run_number: RUN_NUMBER, gl_date: BAR_G_RUN.gl_date, amount_minor: 13_000 }],
        repaid_minor: 13_000,
        balance_minor: 172_000,
      },
    ],
    total_balance_minor: 172_000,
    ledger_1190_minor: 172_000,
    difference_minor: 0,
    scope_warning: BAR_G_SCOPE_WARNING,
  },
  note: 'The November settlement of the liabilities is not built.',
  scope_warning: BAR_G_SCOPE_WARNING,
}
