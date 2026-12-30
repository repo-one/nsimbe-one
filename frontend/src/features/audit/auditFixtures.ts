import { readFileSync } from 'node:fs'
import { makeMe } from '../../test/glFixtures'
import type {
  AuditUserRef,
  CloseAttempt,
  CloseAttemptResponse,
  ClosePage,
  ClosePeriod,
  Control,
  ControlDetail,
  ControlOutcome,
  ControlTestDetail,
  ControlTestSummary,
  Measured,
} from '../../types/audit'

/**
 * Test data for the close and controls screens. The control register text, the failing set of attempt 1 and the result of
 * attempt 2 are READ from the frozen bar (scenario H) when the tests run: nothing from the bar is copied into code. Every
 * measured figure below is neutral synthetic data, not a bar figure.
 */
const scenarioH = readFileSync(`${process.cwd()}/../docs/financial-rules/bar/scenario-H.yaml`, 'utf-8')

export interface BarControl {
  id: string
  control: string
  pass_condition: string
}

/** `inputs.close_controls`: one flow-map line each, `- {id: CC1, control: "...", pass_condition: "..."}`. */
export const BAR_CLOSE_CONTROLS: BarControl[] = scenarioH
  .split(/\r?\n/)
  .filter((line) => /^\s+- \{id: CC\d+,/.test(line))
  .map((line) => {
    const match = /id: (CC\d+), control: "([^"]*)", pass_condition: "([^"]*)"/.exec(line)
    if (!match) throw new Error(`scenario-H.yaml close_controls line not understood: ${line}`)
    return { id: match[1] as string, control: match[2] as string, pass_condition: match[3] as string }
  })

/** `expected.close_attempts`. */
const attempts = /attempt_1: \{result: (\w+), failing_controls: \[([^\]]*)\]\}\s+attempt_2: \{result: (\w+), period_status: (\w+)\}/.exec(scenarioH)
if (!attempts) throw new Error('scenario-H.yaml expected.close_attempts not understood')
export const BAR_ATTEMPT_1 = { result: attempts[1] as 'blocked' | 'passed', failing: (attempts[2] as string).split(',').map((code) => code.trim()).filter(Boolean) }
export const BAR_ATTEMPT_2 = { result: attempts[3] as 'blocked' | 'passed', period_status: (attempts[4] as string).toLowerCase() }

// ---- People and sessions ----------------------------------------------------------------------------------------------------

export const person = (id: number, full_name: string, job_title = 'Finance'): AuditUserRef => ({ id, full_name, job_title })
export const richard = person(46, 'Richard Ashworth', 'Financial Controller')
export const alison = person(47, 'Alison Crowther', 'Finance Director')
export const harriet = person(43, 'Harriet Lowe', 'Treasury Analyst')

const CLOSE_READ = ['controls.read']
export const fc = makeMe(46, 'richard.ashworth', 'Richard Ashworth', [...CLOSE_READ, 'periods.close', 'controls.test', 'controls.signoff'])
export const fd = makeMe(47, 'alison.crowther', 'Alison Crowther', [...CLOSE_READ, 'periods.close', 'periods.reopen', 'controls.signoff'])
export const fm = makeMe(48, 'james.holloway', 'James Holloway', [...CLOSE_READ, 'controls.test'])
export const auditor = makeMe(49, 'priya.shah', 'Priya Shah', [...CLOSE_READ, 'controls.test', 'findings.raise', 'findings.read'])
export const nobody = makeMe(45, 'owen.price', 'Owen Price', [])

// ---- Periods ----------------------------------------------------------------------------------------------------------------

export const OCT = 1013
export const octoberPeriod = (status: ClosePeriod['status'] = 'open', closed_at: string | null = null): ClosePeriod => ({
  id: OCT,
  company_id: 1,
  name: 'Oct 2026',
  start_date: '2026-10-01',
  end_date: '2026-10-31',
  status,
  closed_at,
})

// ---- Close page -------------------------------------------------------------------------------------------------------------

/** Neutral measured values per control: money as integer minor units, a missing value as null. */
export function measuredFor(code: string, passed: boolean): Measured {
  switch (code) {
    case 'CC1':
      return { journals_checked: 31, unbalanced_count: 0 }
    case 'CC2':
      return { bank_account: 'BA-GBP-X', gl_account: '1010', currency: 'GBP', ledger_minor: 123456789, session_number: 'REC-1', session_status: 'closed', reconciled_ledger_minor: 123456789, unreconciled_difference_minor: 0 }
    case 'CC3':
      return { bank_account: 'BA-EUR-X', gl_account: '1020', currency: 'EUR', ledger_txn_minor: 7654321, statement_closing_minor: 7654321, statement_reference: 'STM-1', statement_date: '2026-10-31' }
    case 'CC4':
      return { account: '2100', control_balance_minor: -9150000, subledger_balance_minor: -9150000, difference_minor: 0 }
    case 'CC5':
      return { account: '1100', control_balance_minor: 2617500, subledger_balance_minor: 2617500, difference_minor: 0 }
    case 'CC6':
      return passed ? { revaluation_number: 'FXR-1', status: 'posted', journal_number: 'FX-1', journal_status: 'posted' } : { revaluation_number: 'FXR-1', status: 'proposed', journal_number: 'FX-1', journal_status: 'pending_approval' }
    case 'CC7':
      return { runs: [{ run_number: 'PR-1', run_status: 'approved', journal_number: 'MJ-1', journal_status: 'posted' }] }
    case 'CC8':
      return { account: '2900', balance_minor: passed ? 0 : -240000 }
    default:
      return { as_at: '2026-10-31', total_debit_minor: 99887766, total_credit_minor: 99887766 }
  }
}

export function outcome(control: BarControl, failing: readonly string[]): ControlOutcome {
  const passed = !failing.includes(control.id)
  return {
    control_id: Number(control.id.slice(2)),
    code: control.id,
    name: control.control,
    pass_condition: control.pass_condition,
    owner_role_code: 'FC',
    due_working_day: 3,
    passed,
    status: passed ? 'pass' : 'fail',
    measured: measuredFor(control.id, passed),
    message: passed ? `${control.id} is satisfied.` : `${control.id} is not satisfied: see the measured values.`,
  }
}

export const outcomes = (failing: readonly string[]): ControlOutcome[] => BAR_CLOSE_CONTROLS.map((control) => outcome(control, failing))

export function makeAttempt(n: number, failing: readonly string[], by: AuditUserRef = richard): CloseAttempt {
  return {
    id: 900 + n,
    company_id: 1,
    period_id: OCT,
    attempt_number: n,
    result: failing.length === 0 ? 'passed' : 'blocked',
    failing_controls: [...failing],
    attempted_by: by,
    attempted_at: `2026-11-0${n}T09:30:00Z`,
    controls: outcomes(failing),
  }
}

export function makeClosePage(extra: Partial<ClosePage> = {}, failing: readonly string[] = BAR_ATTEMPT_1.failing): ClosePage {
  return {
    company_id: 1,
    company_code: 'MCUK',
    period: octoberPeriod(),
    evaluation: { passed: failing.length === 0, failing_controls: [...failing], controls: outcomes(failing) },
    attempts: [],
    signoffs: [],
    closed_by: null,
    labels: ['Controls are evaluated against the live ledger when asked.'],
    allowed_actions: ['attempt_close'],
    ...extra,
  }
}

export function makeAttemptResponse(n: number, failing: readonly string[]): CloseAttemptResponse {
  const attempt = makeAttempt(n, failing)
  return {
    result: attempt.result,
    controls: attempt.controls,
    period_status: failing.length === 0 ? 'closed' : 'open',
    attempt,
    signoff: failing.length === 0 ? { id: 1, action: 'closed', close_attempt_id: attempt.id, reason: null, by: richard, at: attempt.attempted_at } : null,
    allowed_actions: [],
  }
}

// ---- Controls ---------------------------------------------------------------------------------------------------------------

export function makeControl(id: number, extra: Partial<Control> = {}): Control {
  return {
    id,
    company_id: 1,
    code: `KC${id}`,
    name: `Key control ${id}`,
    pass_condition: `Evidence of control ${id} is on file`,
    description: null,
    control_type: 'manual',
    category: 'key',
    evaluator: null,
    parameters: {},
    owner_role_code: 'FC',
    due_working_day: null,
    frequency: 'Monthly',
    risk: 'Medium',
    sort_order: id,
    is_active: true,
    allowed_actions: ['test'],
    ...extra,
  }
}

export function makeControlDetail(control: Control, extra: Partial<ControlDetail> = {}): ControlDetail {
  return { control, live: null, history: [], allowed_actions: control.allowed_actions, ...extra }
}

export function makeTest(id: number, extra: Partial<ControlTestDetail> = {}): ControlTestDetail {
  return {
    id,
    company_id: 1,
    company_code: 'MCUK',
    control_id: 5,
    control_code: 'KC5',
    control_name: 'Key control 5',
    period_id: OCT,
    period_name: 'Oct 2026',
    result: 'effective',
    status: 'draft',
    tested_by: richard,
    tested_at: '2026-11-02T10:00:00Z',
    submitted_at: null,
    can_raise_finding: false,
    allowed_actions: ['edit', 'add_evidence', 'submit'],
    sample_description: 'Twenty items drawn at random',
    steps: 'Traced each item to its source',
    evidence: [],
    signoffs: [],
    ...extra,
  }
}

export const summaryOf = (test: ControlTestDetail): ControlTestSummary => ({
  id: test.id,
  company_id: test.company_id,
  control_id: test.control_id,
  control_code: test.control_code,
  control_name: test.control_name,
  period_id: test.period_id,
  period_name: test.period_name,
  result: test.result,
  status: test.status,
  tested_by: test.tested_by,
  tested_at: test.tested_at,
  submitted_at: test.submitted_at,
  can_raise_finding: test.can_raise_finding,
  allowed_actions: test.allowed_actions,
})
