import type { ChipTone } from '../bank/bankMath'
import type { ComponentKey, RunFigures, RunStatus } from '../../types/workforce'

/** Employee create, edit and salary change exist in the API only on Day 7 (no screen, no fake button). */
export const EMPLOYEE_EDIT_STATEMENT =
  'Not built on Day 7: creating or editing an employee and changing a salary are not available on screen. They are available through the API only.'

/** What the memo allocation is (decision D3). The same words appear wherever an allocation is shown. */
export const ALLOCATION_STATEMENT = 'Memo allocation — not posted to the ledger; not in project actual cost'

/** Shown beside a pay group the demo ledger does not process, if the API sent no note of its own. */
export const NOT_PROCESSED_LABEL = 'Not processed in the demo'

/** What Day 7 does not build (PART 8 honesty): stated on the Payroll screens. */
export const NOT_BUILT_STATEMENT =
  'Not built on Day 7: statutory payroll, RTI or HMRC filing, payment of the PAYE/NIC and pension liabilities (their November settlement), holiday pay, one-off pay adjustments, creating or editing employees and changing salaries on screen (API only), and reversal of a posted run. Corrections would be made by reversing the run\'s journals, which is not built.'

export const RULES_STATEMENT = 'Illustrative rule set: flat rates and thresholds for the demonstration, not HMRC tax tables. It is read-only here and is used unchanged by every run.'

/** `needs` is the permission the section's screen requires; `null` means any signed-in user (their own pay). */
export const PAYROLL_SECTIONS = [
  { path: '/payroll/runs', label: 'Payroll runs', needs: 'payroll.read' },
  { path: '/payroll/employees', label: 'Employees', needs: 'workforce.employees.read' },
  { path: '/payroll/workforce', label: 'Workforce', needs: 'workforce.employees.read' },
  { path: '/payroll/rules', label: 'Rule set', needs: 'payroll.read' },
  { path: '/payroll/liabilities', label: 'Liabilities and loans', needs: 'payroll.read' },
  { path: '/payroll/my-pay', label: 'My pay', needs: null },
] as const

export const RUN_STATUS_LABEL: Record<RunStatus, string> = {
  draft: 'Draft',
  calculated: 'Calculated',
  pending_approval: 'Awaiting approval',
  approved: 'Approved, net pay not yet settled',
  paid: 'Paid',
}

/** The step names of the status chain. */
export const RUN_STEP_LABEL: Record<RunStatus, string> = { draft: 'Draft', calculated: 'Calculated', pending_approval: 'Awaiting approval', approved: 'Approved', paid: 'Paid' }

/** The statuses of the chain, in order. */
export const RUN_STATUS_ORDER: RunStatus[] = ['draft', 'calculated', 'pending_approval', 'approved', 'paid']

export const RUN_STATUS_TONE: Record<RunStatus, ChipTone> = { draft: 'closed', calculated: 'proposed', pending_approval: 'proposed', approved: 'ok', paid: 'ok' }

export const COMPONENT_LABEL: Record<ComponentKey, string> = {
  salary_minor: 'Salary',
  overtime_minor: 'Overtime',
  allowances_minor: 'Allowances',
  gross_pay_minor: 'Gross pay',
  employee_pension_minor: 'Employee pension',
  income_tax_minor: 'Income tax',
  employee_nic_minor: 'Employee NIC',
  other_deductions_minor: 'Other deductions',
  net_pay_minor: 'Net pay',
  employer_nic_minor: 'Employer NIC',
  employer_pension_minor: 'Employer pension',
  employer_cost_minor: 'Employer cost',
}

export const FIGURE_ORDER: (keyof RunFigures)[] = [
  'gross_pay_minor',
  'overtime_minor',
  'allowances_minor',
  'total_employee_deductions_minor',
  'net_pay_minor',
  'employer_nic_minor',
  'employer_pension_minor',
  'total_employer_cost_minor',
  'paye_and_nic_payable_minor',
  'pension_payable_minor',
  'net_wages_payable_after_payment_minor',
]

export const FIGURE_LABEL: Record<keyof RunFigures, string> = {
  gross_pay_minor: 'Gross pay',
  overtime_minor: 'Overtime',
  allowances_minor: 'Allowances',
  total_employee_deductions_minor: 'Total employee deductions',
  net_pay_minor: 'Net pay',
  employer_nic_minor: 'Employer NIC',
  employer_pension_minor: 'Employer pension',
  total_employer_cost_minor: 'Total employer cost',
  paye_and_nic_payable_minor: 'PAYE and NIC payable (account 2210 balance)',
  pension_payable_minor: 'Pension payable (account 2220 balance)',
  net_wages_payable_after_payment_minor: 'Net wages payable after payment (account 2230 balance)',
}

const MONTH_KEY = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'] as const

/**
 * The name a headline figure has in the bar (scenario G `expected.figures`): the two ledger balances that are read at the
 * pay period end carry the date in the key (`paye_and_nic_payable_at_31_oct_minor`); every other key is the API's own.
 * The date comes from the run's `figures_as_at`, so a later run is named for its own date.
 */
export function figureTestKey(key: keyof RunFigures, asAt: string): string {
  if (key !== 'paye_and_nic_payable_minor' && key !== 'pension_payable_minor') return key
  const [, month, day] = asAt.split('-')
  const monthKey = MONTH_KEY[Number(month) - 1]
  if (!monthKey || !day) return key
  return key.replace('_minor', `_at_${Number(day)}_${monthKey}_minor`)
}

/** The normal side of an account of the payroll chart: assets (1xxx) debit, liabilities (2xxx) credit. */
export function balanceSide(account: string, minor: number): { side: 'Dr' | 'Cr'; magnitude: number } {
  const normal = account.startsWith('1') ? 'Dr' : 'Cr'
  if (minor >= 0) return { side: normal, magnitude: minor }
  return { side: normal === 'Dr' ? 'Cr' : 'Dr', magnitude: -minor }
}

/** The dimensions of a journal line in words; a payroll journal carries none ("None"). */
export function describeDimensions(dimensions: Record<string, unknown>): string {
  const entries = Object.entries(dimensions)
  if (entries.length === 0) return 'None'
  return entries.map(([key, value]) => `${key}: ${typeof value === 'string' ? value : JSON.stringify(value)}`).join(', ')
}
