import { expect, test } from '@playwright/test'
import { D3_USERS, detailValue, field, forcePost, hoursText, idFromUrl, moneyFormatter, openFromApprovals, shownDate, signInAs, switchUser, decide, expectGlJournal, expectResult } from './support/d3'
import { apiAs, expectJournalBankRefs, fullNameOf, rowWith, settlementBank } from './support/d4'
import {
  D7_USERS,
  barB,
  barG,
  componentKeys,
  demo7,
  expectApiJournalEquals,
  expectJournalLinesOnPage,
  expectPayslipTable,
  expectRunFigures,
  expectRunTotals,
  expectScopeWarning,
  journalG,
  journalHeads,
  ledgerBalance,
  netPayJournals,
  netPayMinor,
  expectRefusal,
  expectRunDetails,
  expectEmployeeFields,
} from './support/d7'
import { requireDaySixState } from './support/d6'
import { apiGet, evidenceShot, expectNoSeriousAxe, settled } from './support/helpers'
import { journalOf } from './support/scenarios'

/**
 * Day 7 bar journey, end to end in the real UI with the plan's demo actors: scenario G (the October payroll: run, overtime inputs,
 * calculation, approval and posting of G-J1, the net pay stand-in L5 adopted as G-J2) and scenario B at browser level (the cost-flow
 * view of the approved timesheet). Every figure, identifier, date and rule is read from scenario-G.yaml and scenario-B.yaml at run time;
 * the only non-bar input is the pay group (day7_demo.yaml). Runs once per run, in desktop-1920, after the Day 2-6 journeys.
 *
 * G-J1 (28 Oct 2026) is the ONLY MCUK October journal Day 7 posts. L5 (Day 4's stand-in for G-J2) is adopted, never re-posted: the
 * number of posted journals that carry the run's net pay is 1 before and 1 after. Nothing is posted for B: the cost-flow view is read-only.
 */
const g = barG()
const b = barB()
const demo = demo7()
const entity = g.entity
const run = g.inputs.run
const gj1 = journalG('G-J1')
const gj2 = journalG('G-J2')
const bJ1 = journalOf(b.expected.journals, 'B-J1')
const bJ2 = journalOf(b.expected.journals, 'B-J2')
const { timesheet, payable_document: selfBill, payment, dispute_reason: disputeReason } = b.inputs
const bf = b.expected.figures

/** The stored rule set must equal the bar's illustrative rules: the numbers are parsed from the YAML text at run time. */
function expectedRules() {
  const rules = g.inputs.illustrative_rules
  const divisor = /\/\s*(\d+)/.exec(rules.hourly_rate)?.[1]
  const multiplier = /x\s*(\d+(?:\.\d+)?)\s*x/.exec(rules.overtime)?.[1]
  if (!divisor || !multiplier) throw new Error('The bar names no hours divisor or overtime multiplier')
  return { divisor: Number(divisor), multiplier: Number(multiplier) }
}

test('bar G and B: payroll run, G-J1, L5 adopted as G-J2, every figure; the timesheet cost flow with its links, in the real UI', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'Bar journeys run once per run, in the desktop-1920 project (the database is shared by all projects)')
  test.setTimeout(900_000)
  const baseURL = testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174'
  const shot = (name: string) => evidenceShot(page, `d7-${name}`)
  let fmt: (minor: number, code: string) => string = () => ''
  let functional = ''
  const names: Record<string, string> = {}
  const as = async (username: string) => {
    await switchUser(page, username)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    names[username] = await fullNameOf(page)
  }
  const gbp = (minor: number) => fmt(minor, functional)
  let runId = 0
  let journalsBefore = 0
  let timesheetId = 0
  let flowJournalsBefore = 0
  let l5Id = 0
  let l5Number = ''

  await test.step('ordering guard: MCUK holds the Day 2-6 state, the L5 stand-in, and nothing of Day 7', async () => {
    const richard = await apiAs(baseURL, D7_USERS.controller)
    try {
      await requireDaySixState(richard, entity)
      const heads = await journalHeads(richard, entity)
      journalsBefore = heads.length
      expect(heads.filter((head) => head.source === 'payroll'), 'no payroll journal exists before the run is approved').toHaveLength(0)
      const standIns = await netPayJournals(richard, entity)
      expect(standIns, 'exactly one posted journal carries the run net pay before the run: the Day 4 stand-in L5 (spec 16 has run)').toHaveLength(1)
      l5Id = standIns[0]?.id ?? 0
      l5Number = standIns[0]?.journal_number ?? ''
      expect(standIns[0]?.source, 'L5 is a manual journal').toBe('manual')
      const l5Detail = await richard.get<{ reference: string | null }>(`/journals/${l5Id}`)
      expect(l5Detail.reference, 'L5 carries the run number as its journal reference (adoption rule)').toBe(run.id)
      const runs = await richard.get<{ items: { run_number: string }[] }>(`/payroll-runs?company_id=${(await richard.get<{ id: number; code: string }[]>('/companies')).find((c) => c.code === entity)?.id}`)
      expect(runs.items.map((item) => item.run_number), `run ${run.id} does not exist yet`).not.toContain(run.id)
    } finally {
      await richard.dispose()
    }
    const hannah = await apiAs(baseURL, D7_USERS.procurement)
    try {
      const company = (await hannah.get<{ id: number; code: string }[]>('/companies')).find((c) => c.code === entity)?.id
      const sheets = await hannah.get<{ items: { id: number; timesheet_number: string }[] }>(`/timesheets?company_id=${company}&search=${timesheet.id}`)
      timesheetId = sheets.items.find((item) => item.timesheet_number === timesheet.id)?.id ?? 0
      expect(timesheetId, `timesheet ${timesheet.id} exists (spec 13 has run)`).toBeGreaterThan(0)
      flowJournalsBefore = (await hannah.get<{ journals_referencing: { count: number } }>(`/timesheets/${timesheetId}/cost-flow`)).journals_referencing.count
      expect(flowJournalsBefore, 'B-J1 and B-J2 reference the timesheet').toBe(2)
    } finally {
      await hannah.dispose()
    }
    expect(demo.actors.preparer, 'the demo preparer is the plan actor').toBe(D7_USERS.hr)
    expect(demo.actors.approver, 'the demo approver is the plan actor').toBe(D7_USERS.controller)
  })

  await test.step('lauren.nicholls creates the run: pay group, period, dates and the net pay bank account from the bar', async () => {
    await signInAs(page, D7_USERS.hr)
    names[D7_USERS.hr] = await fullNameOf(page)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    expect(functional).toBe(g.functional_currency)
    await page.goto(`/payroll/runs?entity=${entity}`)
    await expect.soft(page.getByRole('heading', { level: 1, name: 'Payroll runs' })).toBeVisible()
    await settled(page)
    await expect.soft(page.getByTestId('not-built-statement')).toContainText('Not built on Day 7')
    await page.getByRole('link', { name: 'New payroll run', exact: true }).click()
    await expect.soft(page.getByRole('heading', { level: 1, name: 'New payroll run' })).toBeVisible()
    await field(page, 'Pay group').fill(demo.pay_group)
    await field(page, 'Run number', false).fill(run.id)
    await field(page, 'Pay period start').fill(run.pay_period_start)
    await field(page, 'Pay period end').fill(run.pay_period_end)
    await field(page, 'Pay date').fill(run.pay_date)
    await field(page, 'GL date').fill(run.gl_date)
    await field(page, 'Pay-from bank account code').fill(settlementBank(run.net_pay_paid_from))
    await shot('g-01-new-run')
    await page.getByRole('button', { name: 'Create draft run', exact: true }).click()
    await expect.soft(page).toHaveURL(/\/payroll\/runs\/\d+/)
    runId = idFromUrl(page, 'runs')
    await expect.soft(page.getByRole('heading', { level: 1, name: `Payroll run ${run.id}` })).toBeVisible()
    await expect.soft(page.getByTestId('status-chain').locator('[aria-current="step"]')).toContainText('Draft')
    await expectRunDetails(page)
    await expect.soft(page.getByTestId('payslip-table')).toBeVisible()
    for (const employee of g.inputs.employees) await expect.soft(page.getByTestId('payslip-table')).toContainText(employee.id)
    await expect.soft(page.getByText('The payslips have not been calculated yet.')).toBeVisible()
    await expectScopeWarning(page)
    await expectNoSeriousAxe(page, testInfo, 'd7-g-run-draft')
    await shot('g-02-run-draft')
  })

  await test.step('lauren.nicholls enters the October overtime hours from the bar, calculates and checks every payslip figure', async () => {
    for (const employee of g.inputs.employees) {
      await page.getByLabel(new RegExp(`\\(${employee.id}\\) \\(required\\)$`)).fill(hoursText(employee.overtime_hours))
    }
    await page.getByRole('button', { name: 'Save overtime hours', exact: true }).click()
    await expectResult(page, 'Overtime hours were saved.')
    await decide(page, 'Calculate payslips', `Calculate ${run.id}?`, 'Calculate')
    await expectResult(page, `The payslips of ${run.id} were calculated.`)
    await expect.soft(page.getByTestId('status-chain').locator('[aria-current="step"]')).toContainText('Calculated')
    const perEmployee = await expectPayslipTable(page, fmt, functional)
    expect(perEmployee, 'per-employee values checked (12 keys x 3 employees)').toBe(componentKeys().length * g.inputs.employees.length)
    expect(perEmployee).toBe(36)
    const totals = await expectRunTotals(page, fmt, functional)
    expect(totals, 'totals checked').toBe(Object.keys(g.expected.totals).length)
    expect(totals).toBe(12)
    await shot('g-03-payslips-calculated')
    await expectNoSeriousAxe(page, testInfo, 'd7-g-run-calculated')
  })

  await test.step('the journal preview is G-J1 line by line, with empty dimensions, and nothing is posted yet', async () => {
    const preview = page.getByTestId('journal-preview')
    await expect.soft(preview).toBeVisible()
    await expect.soft(preview).toContainText(shownDate(gj1.gl_date))
    await expectJournalLinesOnPage(page.getByRole('region', { name: 'Payroll journal preview' }), gj1, fmt, functional)
    await expect.soft(preview).toContainText(`Total Dr (debit) ${gbp(gj1.totals.dr_functional_minor)}; total Cr (credit) ${gbp(gj1.totals.cr_functional_minor)}`)
    await expect.soft(preview).toContainText('Nothing is posted until the run is approved')
    await expectScopeWarning(page)
    // The journal preview section and the verbatim scope warning are on the same run screen at the same time.
    await expect.soft(page.locator('section[aria-labelledby="journal-heading"]'), 'the journal preview section is shown').toBeVisible()
    await expect.soft(page.getByTestId('scope-warning').first(), 'the scope warning is shown with the preview').toBeVisible()
    await shot('g-04-journal-preview')
  })

  await test.step('the payslip, employee pay, rule set and allocation screens show the bar inputs and the scope warning verbatim', async () => {
    // Payslip of each employee: the 12 keys and the warning.
    for (const [employee, components] of Object.entries(g.expected.per_employee)) {
      await page.goto(`/payroll/runs/${runId}?entity=${entity}`)
      await page.getByRole('link', { name: employee, exact: true }).click()
      await expect.soft(page.getByRole('heading', { level: 1, name: 'Payslip' })).toBeVisible()
      await settled(page)
      await expectScopeWarning(page)
      for (const [key, minor] of Object.entries(components)) await expect.soft(page.getByTestId(`pr-${employee}-${key}`).locator('dd'), `payslip ${employee} ${key}`).toHaveText(gbp(minor))
      const input = g.inputs.employees.find((candidate) => candidate.id === employee)
      await expect.soft(detailValue(page, 'Overtime hours'), `${employee} overtime hours on the payslip`).toHaveText(hoursText(input?.overtime_hours ?? 0))
    }
    await shot('g-05-payslip')
    await expectNoSeriousAxe(page, testInfo, 'd7-g-payslip')

    // Employee pay: salary, role, allowance and deduction from the bar, through the screen and the API.
    const api = await apiAs(baseURL, D7_USERS.hr)
    try {
      const company = (await api.get<{ id: number; code: string }[]>('/companies')).find((c) => c.code === entity)?.id
      for (const employee of g.inputs.employees) {
        const found = await api.get<{ items: { id: number; employee_number: string; job_title: string; cost_centre: { code: string; name: string }; department: { name: string } }[] }>(`/employees?company_id=${company}&q=${employee.id}`)
        const row = found.items.find((item) => item.employee_number === employee.id)
        if (!row) throw new Error(`Employee ${employee.id} is not in the seed`)
        expect(row.job_title, `${employee.id} role`).toBe(employee.role)
        expect(row.department.name, `${employee.id} cost centre (department name)`).toBe(employee.cost_centre)
        const detail = await api.get<{ annual_salary_minor: number; pay: { pay_elements: { kind: string; name: string; monthly_minor: number }[] } }>(`/employees/${row.id}`)
        expect(detail.annual_salary_minor, `${employee.id} annual salary`).toBe(employee.annual_salary_minor)
        if (employee.allowance.monthly_minor > 0) {
          expect(detail.pay.pay_elements.filter((element) => element.kind === 'allowance').map((element) => [element.name, element.monthly_minor]), `${employee.id} allowance`).toContainEqual([employee.allowance.name, employee.allowance.monthly_minor])
        }
        if (employee.post_tax_deduction) {
          expect(detail.pay.pay_elements.filter((element) => element.kind === 'post_tax_deduction').map((element) => [element.name, element.monthly_minor]), `${employee.id} post-tax deduction`).toContainEqual([employee.post_tax_deduction.name, employee.post_tax_deduction.minor])
        }
        await page.goto(`/payroll/employees/${row.id}?entity=${entity}`)
        await expect.soft(page.getByTestId('employee-annual-salary').locator('dd')).toHaveText(gbp(employee.annual_salary_minor))
        await expectEmployeeFields(page, employee)
        await expectScopeWarning(page)
        // The pay-elements table: the allowance and the post-tax deduction of the bar, each by name, kind and monthly amount.
        const elements = page.getByRole('region', { name: 'Pay elements' })
        const allowance = employee.allowance
        const deduction = employee.post_tax_deduction
        const allowanceRows = elements.locator('tbody tr').filter({ hasText: 'Allowance (paid)' })
        const deductionRows = elements.locator('tbody tr').filter({ hasText: 'Post-tax deduction' })
        if (allowance.monthly_minor > 0) {
          const mine = allowanceRows.filter({ has: page.locator('th', { hasText: new RegExp(`^${allowance.name}$`) }) })
          await expect.soft(mine, `${employee.id} allowance ${allowance.name}`).toHaveCount(1)
          await expect.soft(mine.locator('td').nth(1), `${employee.id} allowance per month`).toHaveText(gbp(allowance.monthly_minor))
        } else {
          await expect.soft(allowanceRows, `${employee.id} has no allowance`).toHaveCount(0)
        }
        if (deduction) {
          const mine = deductionRows.filter({ has: page.locator('th', { hasText: new RegExp(`^${deduction.name}$`) }) })
          await expect.soft(mine, `${employee.id} deduction ${deduction.name}`).toHaveCount(1)
          await expect.soft(mine.locator('td').nth(1), `${employee.id} deduction per month`).toHaveText(gbp(deduction.minor))
        } else {
          await expect.soft(deductionRows, `${employee.id} has no post-tax deduction`).toHaveCount(0)
        }
      }
      // Rule set: the stored rules equal the bar's illustrative rules.
      const rules = g.inputs.illustrative_rules
      const { divisor, multiplier } = expectedRules()
      const sets = await api.get<{ items: Record<string, unknown>[]; scope_warning: string }>(`/payroll-rule-sets?company_id=${company}`)
      const stored = sets.items.find((item) => item.code === demo.rule_set.code)
      if (!stored) throw new Error(`Rule set ${demo.rule_set.code} is not stored`)
      expect(stored.is_illustrative).toBe(true)
      expect(Number(stored.hours_divisor)).toBe(divisor)
      expect(Number(stored.overtime_multiplier)).toBe(multiplier)
      for (const [name, key] of [['employee_pension', 'employee_pension_pct'], ['employer_pension', 'employer_pension_pct'], ['income_tax', 'income_tax_pct'], ['employee_nic', 'employee_nic_pct'], ['employer_nic', 'employer_nic_pct']] as const) {
        expect(Number(stored[key]), `rule ${name} rate`).toBe(Number(rules[name].rate_pct))
      }
      expect(stored.income_tax_threshold_minor).toBe(rules.income_tax.threshold_minor)
      expect(stored.employee_nic_threshold_minor).toBe(rules.employee_nic.threshold_minor)
      expect(stored.employer_nic_threshold_minor).toBe(rules.employer_nic.threshold_minor)
      expect(sets.scope_warning, 'the API returns the bar scope warning').toBe(g.inputs.scope_warning)
      const runApi = await api.get<{ scope_warning: string; run_number: string; pay_group: string; pay_period_start: string; pay_period_end: string; pay_date: string; gl_date: string; bank_account: { code: string; gl_account_code: string } }>(`/payroll-runs/${runId}`)
      expect(runApi.run_number, 'run number').toBe(run.id)
      expect(runApi.pay_group, 'pay group').toBe(demo.pay_group)
      expect(runApi.pay_period_start, 'pay period start').toBe(run.pay_period_start)
      expect(runApi.pay_period_end, 'pay period end').toBe(run.pay_period_end)
      expect(runApi.pay_date, 'pay date').toBe(run.pay_date)
      expect(runApi.gl_date, 'GL date').toBe(run.gl_date)
      expect(runApi.bank_account.code, 'net pay bank account').toBe(settlementBank(run.net_pay_paid_from))
      expect(runApi.bank_account.gl_account_code, 'net pay is paid from the bar account').toBe(run.net_pay_paid_from)
      expect(runApi.scope_warning, 'GET /payroll-runs/{id} returns the bar scope warning').toBe(g.inputs.scope_warning)
      const slipEmployee = (await api.get<{ items: { id: number; employee_number: string }[] }>(`/employees?company_id=${company}&q=${g.inputs.employees[0]?.id}`)).items[0]?.id
      const slipApi = await api.get<{ scope_warning: string }>(`/payslips/${runId}/${slipEmployee}`)
      expect(slipApi.scope_warning, 'GET /payslips/{run}/{employee} returns the bar scope warning').toBe(g.inputs.scope_warning)
    } finally {
      await api.dispose()
    }
    await page.goto(`/payroll/rules?entity=${entity}`)
    await expect.soft(page.getByTestId('rules-statement')).toBeVisible()
    await expectScopeWarning(page)
    const rules = g.inputs.illustrative_rules
    const card = page.getByTestId(`rule-set-${demo.rule_set.code}`)
    const ruleValue = (term: string) => card.locator('dl > div', { has: page.locator('dt', { hasText: term }) }).locator('dd')
    const { divisor, multiplier } = expectedRules()
    // Each rule by its own label and exact value; numbers are compared as numbers (the app may show "5" or "5.00"), money exactly.
    const expectNumber = async (term: string, expected: number, suffix = '') => {
      const text = ((await ruleValue(term).innerText()) ?? '').trim()
      expect.soft(suffix === '' || text.endsWith(suffix), `${term} is shown with ${suffix}`).toBe(true)
      expect.soft(Number(suffix ? text.slice(0, -suffix.length) : text), `${term}: ${text}`).toBe(expected)
    }
    await expectNumber('Hours divisor (annual salary divided by)', divisor)
    await expectNumber('Overtime multiplier', multiplier)
    await expectNumber('Employee pension, % of gross pay', Number(rules.employee_pension.rate_pct), '%')
    await expectNumber('Employer pension, % of gross pay', Number(rules.employer_pension.rate_pct), '%')
    await expectNumber('Income tax rate', Number(rules.income_tax.rate_pct), '%')
    await expect.soft(ruleValue('Income tax threshold (per month)'), 'income tax threshold').toHaveText(gbp(rules.income_tax.threshold_minor))
    await expectNumber('Employee NIC rate', Number(rules.employee_nic.rate_pct), '%')
    await expect.soft(ruleValue('Employee NIC threshold (per month)'), 'employee NIC threshold').toHaveText(gbp(rules.employee_nic.threshold_minor))
    await expectNumber('Employer NIC rate', Number(rules.employer_nic.rate_pct), '%')
    await expect.soft(ruleValue('Employer NIC threshold (per month)'), 'employer NIC threshold').toHaveText(gbp(rules.employer_nic.threshold_minor))
    await expectNoSeriousAxe(page, testInfo, 'd7-g-rules')
    await page.goto(`/payroll/runs/${runId}/allocation?entity=${entity}`)
    await expect.soft(page.getByTestId('allocation-statement')).toContainText('not posted')
    await expect.soft(page.getByTestId('alloc-employer-cost').locator('dd')).toHaveText(gbp(g.expected.totals.employer_cost_minor ?? 0))
    await expect.soft(page.getByTestId('alloc-total').locator('dd')).toHaveText(gbp(g.expected.totals.employer_cost_minor ?? 0))
    await expect.soft(page.getByTestId('alloc-difference').locator('dd')).toContainText(gbp(0))
    await expectScopeWarning(page)
    await shot('g-06-allocation')
  })

  await test.step('lauren.nicholls submits; she cannot approve her own run, and the server refuses (403)', async () => {
    await page.goto(`/payroll/runs/${runId}?entity=${entity}`)
    await decide(page, 'Submit for approval', `Submit ${run.id} for approval?`, 'Submit')
    await expectResult(page, `${run.id} was submitted for approval.`)
    await expect.soft(page.getByTestId('status-chain').locator('[aria-current="step"]')).toContainText('Awaiting approval')
    await expect.soft(page.getByTestId('sod-note')).toContainText('You cannot approve or reject this run')
    await expect.soft(page.getByRole('button', { name: /Approve and post payroll journal/ })).toHaveCount(0)
    expectRefusal(await forcePost(page, `/payroll-runs/${runId}/approve`), 403, 'forbidden', 'the preparer (HR/Payroll holds no payroll.approve) approving')
    expectRefusal(await forcePost(page, `/payroll-runs/${runId}/adopt-net-pay`, { journal_id: l5Id }), 403, 'forbidden', 'the preparer adopting the net pay journal')
    await shot('g-07-submitted-sod')
  })

  await test.step('richard.ashworth approves from his queue; G-J1 is posted by the run, dated the bar GL date, with no dimensions', async () => {
    await as(D7_USERS.controller)
    await openFromApprovals(page, entity, run.id)
    await expect.soft(page.getByRole('heading', { level: 1, name: `Payroll run ${run.id}` })).toBeVisible()
    await expect.soft(page.getByText(`Prepared by`).locator('xpath=..')).toContainText(names[D7_USERS.hr] ?? '')
    await decide(page, 'Approve and post payroll journal', `Approve ${run.id}?`, 'Approve')
    await expectResult(page, `${run.id} was approved and its payroll journal was posted.`)
    await expect.soft(page.getByTestId('status-chain').locator('[aria-current="step"]')).toContainText('Approved')
    await expect.soft(page.getByText('Approved by').locator('xpath=..')).toContainText(names[D7_USERS.controller] ?? '')
    expect(names[D7_USERS.controller]).not.toBe(names[D7_USERS.hr])
    await expect.soft(page.getByTestId('run-journal')).toContainText(shownDate(gj1.gl_date))
    await shot('g-08-approved')
    await page.getByTestId('run-journal').getByRole('link').click()
    const journalId = await expectGlJournal(page, gj1, { fmt, functional, sourceNumber: run.id })
    await expect.soft(page.getByTestId('journal-source')).toContainText('Payroll')
    await shot('g-09-journal-g-j1')
    await expectNoSeriousAxe(page, testInfo, 'd7-g-journal-g-j1')
    const richard = await apiAs(baseURL, D7_USERS.controller)
    try {
      await expectApiJournalEquals(richard, journalId, gj1)
      const heads = await journalHeads(richard, entity)
      expect(heads.filter((head) => head.source === 'payroll').map((head) => head.id), 'exactly one payroll-source journal: G-J1').toEqual([journalId])
      expect(heads.length, 'G-J1 is the only journal Day 7 has added to MCUK so far').toBe(journalsBefore + 1)
    } finally {
      await richard.dispose()
    }
  })

  await test.step('net pay: "Post net pay" is not offered, the stand-in L5 is shown beside the run net pay, a second net pay is refused (409)', async () => {
    await page.goto(`/payroll/runs/${runId}?entity=${entity}`)
    await expect.soft(page.getByRole('heading', { level: 2, name: 'Net pay' })).toBeVisible()
    await expect.soft(page.getByRole('button', { name: 'Post net pay', exact: true })).toHaveCount(0)
    const card = page.getByTestId(`candidate-${l5Id}`)
    await expect.soft(card).toBeVisible()
    await expect.soft(card).toContainText("It matches this run's net pay exactly")
    await expect.soft(card).toContainText(l5Number)
    await expect.soft(card.getByRole('region', { name: `Lines of existing journal ${l5Number}` })).toBeVisible()
    await expectJournalLinesOnPage(card.getByRole('region', { name: `Lines of existing journal ${l5Number}` }), gj2, fmt, functional)
    await expectJournalLinesOnPage(card.getByRole('region', { name: "Lines of this run's net pay journal" }), gj2, fmt, functional)
    await expect.soft(page.getByText(`Net pay to pay out: ${gbp(netPayMinor())}`)).toBeVisible()
    expectRefusal(await forcePost(page, `/payroll-runs/${runId}/pay`), 409, 'net_pay_journal_exists', 'posting a second net pay journal while L5 exists')
    const richard = await apiAs(baseURL, D7_USERS.controller)
    try {
      expect(await netPayJournals(richard, entity), 'still exactly one journal carries the net pay').toHaveLength(1)
    } finally {
      await richard.dispose()
    }
    await shot('g-10-net-pay-candidate')
    await expectNoSeriousAxe(page, testInfo, 'd7-g-net-pay-candidate')
  })

  await test.step('richard.ashworth adopts L5 as the net pay journal: the run is paid and nothing new is posted', async () => {
    await decide(page, `Adopt ${l5Number} as the net pay journal`, `Adopt ${l5Number}?`, 'Adopt journal')
    await expectResult(page, `Journal ${l5Number} was adopted as the net pay journal of ${run.id}.`)
    await expect.soft(page.getByTestId('status-chain').locator('[aria-current="step"]')).toContainText('Paid')
    await expect.soft(page.getByTestId('run-net-pay-journal')).toContainText('An existing manual journal was adopted')
    await expect.soft(page.getByTestId('run-net-pay-journal')).toContainText(l5Number)
    await expect.soft(page.getByRole('button', { name: /Adopt|Post net pay/ })).toHaveCount(0)
    await shot('g-11-paid')
  })

  await test.step('after adoption: all 11 figures, 12 totals and 36 payslip values on the paid run; L5 unchanged and linked as G-J2 with BT-1007', async () => {
    await page.reload()
    await settled(page)
    expect(await expectRunFigures(page, fmt, functional), '11 headline figures').toBe(11)
    expect(await expectRunTotals(page, fmt, functional)).toBe(12)
    expect(await expectPayslipTable(page, fmt, functional)).toBe(36)
    await expectScopeWarning(page)
    await expectNoSeriousAxe(page, testInfo, 'd7-g-run-paid')
    await shot('g-12-run-figures')
    await page.getByTestId('run-net-pay-journal').getByRole('link').click()
    const l5Page = await expectGlJournal(page, gj2, { fmt, functional, sourceNumber: run.id })
    expect(l5Page, 'the adopted journal is L5 itself').toBe(l5Id)
    await expectJournalBankRefs(page, gj2, functional)
    await expect.soft(page.getByTestId('journal-source')).toContainText(run.id)
    await shot('g-13-journal-g-j2-l5')
    const richard = await apiAs(baseURL, D7_USERS.controller)
    try {
      await expectApiJournalEquals(richard, l5Id, gj2, { bankRef: true })
      expect(await netPayJournals(richard, entity), 'still one net pay journal after adoption').toHaveLength(1)
      const heads = await journalHeads(richard, entity)
      expect(heads.length, 'adoption posted nothing: G-J1 is the only new journal').toBe(journalsBefore + 1)
      expect(heads.find((head) => head.id === l5Id)?.source, 'L5 stays a manual journal').toBe('manual')
      // The ledger agrees with the figures: 2210, 2220 and 2230 as credit balances, and the five expense accounts hold the G-J1 debits.
      const asAt = g.inputs.run.pay_period_end
      expect(0 - (await ledgerBalance(richard, entity, '2210', asAt)), '2210 at the period end').toBe(g.expected.figures.paye_and_nic_payable_at_31_oct_minor)
      expect(0 - (await ledgerBalance(richard, entity, '2220', asAt)), '2220 at the period end').toBe(g.expected.figures.pension_payable_at_31_oct_minor)
      expect(0 - (await ledgerBalance(richard, entity, '2230', asAt)), '2230 after payment').toBe(g.expected.figures.net_wages_payable_after_payment_minor)
      for (const line of gj1.lines.filter((candidate) => candidate.side === 'Dr')) {
        expect(await ledgerBalance(richard, entity, line.account, asAt), `ledger ${line.account} holds the G-J1 debit`).toBe(line.functional_amount_minor)
      }
      // The liabilities and loans screen: every account reconciles to the ledger, the loan register equals 1190.
      const liabilities = await richard.get<{ accounts: { account: string; difference_minor: number }[] }>(`/payroll-liabilities?company_id=${(await richard.get<{ id: number; code: string }[]>('/companies')).find((c) => c.code === entity)?.id}&as_at=${asAt}`)
      for (const account of liabilities.accounts) expect(account.difference_minor, `${account.account} sub-ledger difference`).toBe(0)
    } finally {
      await richard.dispose()
    }
    await page.goto(`/payroll/liabilities?entity=${entity}&as_at=${g.inputs.run.pay_period_end}`)
    await expect.soft(page.getByRole('heading', { level: 1, name: 'Liabilities and loans' })).toBeVisible()
    await settled(page)
    for (const account of ['2210', '2220', '2230', '1190']) await expect.soft(page.getByTestId(`liability-difference-${account}`)).toContainText('Reconciled')
    await expect.soft(page.getByTestId('loans-difference').locator('dd')).toContainText(gbp(0))
    await expectScopeWarning(page)
    await expectNoSeriousAxe(page, testInfo, 'd7-g-liabilities')
    await shot('g-14-liabilities')
  })

  await test.step('the run is paid and immutable: no action is offered to anyone, the server refuses a second approval and a second adoption', async () => {
    await page.goto(`/payroll/runs/${runId}?entity=${entity}`)
    await expect(page.getByRole('heading', { level: 1, name: `Payroll run ${run.id}` })).toBeVisible()
    await expect(page.getByTestId('status-chain').locator('[aria-current="step"]')).toContainText('Paid')
    await expect.soft(page.getByRole('button', { name: /Calculate|Submit|Approve|Reject|Adopt|Post net pay/ })).toHaveCount(0)
    expectRefusal(await forcePost(page, `/payroll-runs/${runId}/approve`), 409, 'invalid_status', 'a second approval of the paid run')
    expectRefusal(await forcePost(page, `/payroll-runs/${runId}/adopt-net-pay`, { journal_id: l5Id }), 409, 'invalid_status', 'a second adoption on the paid run')
    expectRefusal(await forcePost(page, `/payroll-runs/${runId}/pay`), 409, 'invalid_status', 'posting net pay on the paid run')
  })

  await test.step(`B at browser level: the cost flow of ${timesheet.id} shows all 10 figures, the five links, the contingent liability and posts nothing`, async () => {
    await as(D7_USERS.procurement)
    await page.goto(`/ap/timesheets/${timesheetId}?entity=${entity}`)
    await expect.soft(page.getByTestId('timesheet-number')).toHaveText(timesheet.id)
    // Every B input the timesheet screen shows, exactly: contractor, assignment, rate, period, submission date, weekly lines, dispute reason, self-bill.
    await expect.soft(detailValue(page, 'Contractor'), 'contractor code and name').toHaveText(`${b.inputs.contractor.code} ${b.inputs.contractor.name}`)
    await expect.soft(detailValue(page, 'Assignment'), 'assignment').toContainText(b.inputs.assignment.id)
    await expect.soft(detailValue(page, 'Assignment'), 'assignment project').toContainText(`project ${bJ1.lines[0]?.dimensions.project ?? ''}`)
    await expect.soft(detailValue(page, 'Hourly rate'), 'hourly rate').toHaveText(gbp(b.inputs.rate.hourly_rate_minor))
    await expect.soft(detailValue(page, 'Period'), 'timesheet period').toHaveText(`${shownDate(timesheet.period_start)} to ${shownDate(timesheet.period_end)}`)
    await expect.soft(detailValue(page, 'Submitted by the contractor'), 'submitted date').toHaveText(shownDate(timesheet.submitted_date))
    await expect.soft(page.getByRole('region', { name: 'Weekly lines' }).locator('tbody tr'), 'weekly lines').toHaveCount(timesheet.weeks)
    await expect.soft(page.getByTestId('dispute-reason'), 'dispute reason on the timesheet').toHaveText(disputeReason)
    await expect.soft(detailValue(page, 'Self-billed invoice'), 'self-billed invoice').toContainText(selfBill.id)
    // The contractor screen: name, and the assignment row (description, dates, rate).
    await detailValue(page, 'Contractor').getByRole('link').click()
    await expect.soft(page.locator('#main'), 'contractor code').toContainText(b.inputs.contractor.code)
    await expect.soft(detailValue(page, 'Name'), 'contractor name').toHaveText(b.inputs.contractor.name)
    const assignmentRow = page.getByRole('region', { name: 'Assignments' }).locator('tbody tr').filter({ has: page.locator('th', { hasText: b.inputs.assignment.id }) })
    await expect.soft(assignmentRow, 'the assignment row').toHaveCount(1)
    await expect.soft(assignmentRow.locator('td').nth(1), 'assignment description').toHaveText(b.inputs.assignment.description)
    await expect.soft(assignmentRow.locator('td').nth(2), 'assignment dates').toHaveText(`${shownDate(b.inputs.assignment.start_date)} to ${shownDate(b.inputs.assignment.end_date)}`)
    await expect.soft(assignmentRow.locator('td').nth(3), 'assignment rate').toHaveText(`${gbp(b.inputs.rate.hourly_rate_minor)} per hour`)
    await page.goto(`/ap/timesheets/${timesheetId}?entity=${entity}`)
    await expect.soft(page.getByRole('heading', { level: 2, name: 'Cost flow' })).toBeVisible()
    await page.getByRole('button', { name: 'Show cost flow', exact: true }).click()
    await expect.soft(page.getByTestId('wf-figures')).toBeVisible()
    const hours = (value: number) => `${hoursText(value)} h`
    await expect.soft(page.getByTestId('wf-b-hours_submitted')).toHaveText(hours(bf.hours_submitted))
    await expect.soft(page.getByTestId('wf-b-hours_approved')).toHaveText(hours(bf.hours_approved))
    await expect.soft(page.getByTestId('wf-b-hours_disputed')).toHaveText(hours(bf.hours_disputed))
    await expect.soft(page.getByTestId('wf-b-submitted_value_not_posted_minor')).toHaveText(gbp(bf.submitted_value_not_posted_minor))
    await expect.soft(page.getByTestId('wf-b-approved_hours_payable_minor')).toHaveText(gbp(bf.approved_hours_payable_minor))
    await expect.soft(page.getByTestId('wf-b-disputed_value_not_posted_minor')).toHaveText(gbp(bf.disputed_value_not_posted_minor))
    await expect.soft(page.getByTestId('wf-b-project_lct_subcontractor_cost_minor')).toHaveText(gbp(bf.project_lct_subcontractor_cost_minor))
    await expect.soft(page.getByTestId('wf-b-amount_paid_minor')).toHaveText(gbp(bf.amount_paid_minor))
    await expect.soft(page.getByTestId('wf-b-contractor_balance_after_payment_minor')).toHaveText(gbp(bf.contractor_balance_after_payment_minor))
    await expect.soft(page.getByTestId('wf-b-timesheet_status')).toHaveText(bf.timesheet_status)
    await expect.soft(page.locator('[data-testid^="wf-b-"]')).toHaveCount(Object.keys(bf).length)
    // Reconciliation: approved hours x rate = self-bill total = B-J1 5200 line = LCT actual from this timesheet = amount paid.
    for (const key of ['approved_hours_x_rate_minor', 'self_bill_total_minor', 'journal_5200_line_minor', 'project_actual_from_timesheet_minor', 'amount_paid_minor']) {
      await expect.soft(page.getByTestId(`wf-recon-${key}`)).toHaveText(gbp(bf.approved_hours_payable_minor))
    }
    await expect.soft(page.getByTestId('wf-recon-result')).toContainText('Reconciled: all five figures agree')
    // Contingent liability, disclosed and not provided, with the dispute reason; no books effect for the disputed hours.
    await expect.soft(page.getByTestId('wf-contingent-statement')).toContainText('IAS 37.86')
    await expect.soft(page.getByTestId('wf-contingent-statement')).toContainText(gbp(bf.disputed_value_not_posted_minor))
    await expect.soft(page.getByTestId('wf-disputed')).toContainText('disclosed, not provided')
    await expect.soft(page.getByTestId('wf-dispute-reason')).toHaveText(`Reason for the dispute: ${disputeReason}`)
    const stepTimesheet = page.getByTestId('flow-step-timesheet')
    for (const text of [timesheet.id, b.inputs.contractor.name, b.inputs.assignment.id, `${hoursText(b.inputs.hours_approved)} approved hours`, gbp(b.inputs.rate.hourly_rate_minor)]) await expect.soft(stepTimesheet, `cost flow timesheet step shows ${text}`).toContainText(text)
    await expect.soft(page.getByTestId('flow-step-self_bill'), 'self-bill date and basis').toContainText(`dated ${shownDate(selfBill.date)}`)
    await expect.soft(page.getByTestId('flow-step-self_bill')).toContainText(selfBill.basis)
    await expect.soft(page.getByTestId('flow-step-payment'), 'payment date').toContainText(`paid ${shownDate(payment.date)}`)
    await expect.soft(page.getByTestId('wf-no-books-effect')).toBeVisible()
    await expect.soft(page.getByTestId('wf-note')).toContainText('Read-only')
    await shot('b-01-cost-flow')
    await expectNoSeriousAxe(page, testInfo, 'd7-b-cost-flow')

    // The API returns the same ten figures, and the journals that reference the timesheet are unchanged.
    let bj1Number!: string
    let projectCode!: string
    let costLineNumber!: number
    const hannah = await apiAs(baseURL, D7_USERS.procurement)
    const richardApi = await apiAs(baseURL, D7_USERS.controller)
    try {
      const flow = await hannah.get<{
        project_actual: { project_code: string; category: string | null; from_this_timesheet_minor: number; lines: { project_code: string; journal_id: number | null; journal_number: string | null; line_number: number | null; account_code: string | null; category: string; amount_minor: number }[] }
        figures: Record<string, string | number>
        journals_referencing: { count: number }
        b_j1: { journal_id: number; journal_number: string }
        b_j2: { journal_id: number }
        hours: { disputed: string }
        disputed: { contingent_liability: { amount_minor: number; dispute_reason: string; hours_disputed: string } | null }
      }>(`/timesheets/${timesheetId}/cost-flow`)
      for (const [key, expected] of Object.entries(bf)) {
        const actual = flow.figures[key]
        if (typeof expected === 'number' && key.startsWith('hours_')) expect(Number(actual), `API ${key}`).toBe(expected)
        else expect(actual, `API ${key}`).toBe(expected)
      }
      expect(flow.journals_referencing.count, 'journals referencing the timesheet are unchanged by every Day 7 action').toBe(flowJournalsBefore)
      await expectApiJournalEquals(hannah, flow.b_j1.journal_id, bJ1)
      await expectApiJournalEquals(hannah, flow.b_j2.journal_id, bJ2, { bankRef: true })
      // The Day 6 project actual-cost line: the bar's project, category subcontract, the posted B-J1's own number (read from the journals API) and its 5200 line.
      const costBar = bJ1.lines.find((line) => line.side === 'Dr')
      if (!costBar?.dimensions.project) throw new Error('The bar B-J1 has no project cost line')
      const posted = (await journalHeads(richardApi, entity)).find((head) => head.id === flow.b_j1.journal_id)
      expect(posted?.journal_number, 'the posted B-J1 has a journal number').toBeTruthy()
      bj1Number = posted?.journal_number ?? ''
      projectCode = costBar.dimensions.project
      costLineNumber = costBar.line
      expect(flow.b_j1.journal_number, 'cost-flow B-J1 number equals the journals API number').toBe(bj1Number)
      expect(flow.project_actual.project_code, 'project actual: the bar project').toBe(projectCode)
      expect(flow.project_actual.category, 'project actual: category').toBe('subcontract')
      const actualLines = flow.project_actual.lines.filter((line) => line.journal_id === flow.b_j1.journal_id)
      expect(actualLines, 'exactly one project actual-cost line comes from B-J1').toHaveLength(1)
      expect(actualLines[0]?.journal_number, 'project actual line: journal number').toBe(bj1Number)
      expect(actualLines[0]?.line_number, 'project actual line: the 5200 line of B-J1').toBe(costLineNumber)
      expect(actualLines[0]?.account_code, 'project actual line: account').toBe(costBar.account)
      expect(actualLines[0]?.project_code, 'project actual line: project').toBe(projectCode)
      expect(actualLines[0]?.category, 'project actual line: category').toBe('subcontract')
      expect(actualLines[0]?.amount_minor, 'project actual line: the approved value').toBe(bf.approved_hours_payable_minor)
      expect(flow.project_actual.from_this_timesheet_minor, 'project actual from this timesheet').toBe(bf.project_lct_subcontractor_cost_minor)
      // The disputed fields of the API equal the bar: hours, value and reason.
      const contingent = flow.disputed.contingent_liability
      expect(contingent, 'a contingent liability is returned for the disputed hours').not.toBeNull()
      expect(Number(contingent?.hours_disputed), 'disputed hours').toBe(b.inputs.hours_disputed)
      expect(Number(flow.hours.disputed), 'disputed hours (hours block)').toBe(b.inputs.hours_disputed)
      expect(contingent?.amount_minor, 'disputed value').toBe(bf.disputed_value_not_posted_minor)
      expect(contingent?.dispute_reason, 'dispute reason').toBe(disputeReason)

      // The ledger, read independently of the cost-flow view: only the approved value exists for this contractor. Nothing for the disputed hours.
      const cost = bJ1.lines.find((line) => line.side === 'Dr')
      const payable = bJ1.lines.find((line) => line.side === 'Cr')
      if (!cost?.dimensions.project || !payable) throw new Error('The bar B-J1 has no project cost line or payable line')
      const company = (await richardApi.get<{ id: number; code: string }[]>('/companies')).find((c) => c.code === entity)?.id
      interface Entries {
        entries: { project_code: string | null; counterparty_code: string | null; description: string | null; reference: string | null; debit_minor: number; credit_minor: number }[]
      }
      const cost5200 = await richardApi.get<Entries>(`/ledger?company_id=${company}&account_code=${cost.account}`)
      const costOfProject = cost5200.entries.filter((entry) => entry.project_code === cost.dimensions.project)
      expect(costOfProject.reduce((sum, entry) => sum + entry.debit_minor - entry.credit_minor, 0), `ledger ${cost.account} for project ${cost.dimensions.project}: the approved value only`).toBe(bf.approved_hours_payable_minor)
      const payables = await richardApi.get<Entries>(`/ledger?company_id=${company}&account_code=${payable.account}`)
      const own = payables.entries.filter((entry) => entry.counterparty_code === b.inputs.contractor.code)
      expect(own.reduce((sum, entry) => sum + entry.credit_minor, 0), `ledger ${payable.account} credits for ${b.inputs.contractor.code}: the approved value only`).toBe(bf.approved_hours_payable_minor)
      expect(own.reduce((sum, entry) => sum + entry.credit_minor - entry.debit_minor, 0), `ledger ${payable.account} balance for ${b.inputs.contractor.code} after payment`).toBe(bf.contractor_balance_after_payment_minor)
      for (const entry of [...costOfProject, ...own]) {
        for (const amount of [entry.debit_minor, entry.credit_minor]) {
          expect([bf.disputed_value_not_posted_minor, bf.submitted_value_not_posted_minor], 'no ledger entry carries the disputed or the submitted value').not.toContain(amount)
        }
      }
      const accruals = await richardApi.get<Entries>(`/ledger?company_id=${company}&account_code=2150`)
      const accrued = accruals.entries.filter((entry) => entry.counterparty_code === b.inputs.contractor.code || [entry.description, entry.reference].some((text) => text?.includes(timesheet.id) || text?.includes(selfBill.id)))
      expect(accrued, 'no 2150 accrual exists for the contractor or the timesheet').toHaveLength(0)
      expect(accruals.entries.map((entry) => entry.debit_minor + entry.credit_minor), 'no 2150 entry carries the disputed value').not.toContain(bf.disputed_value_not_posted_minor)
    } finally {
      await Promise.all([hannah.dispose(), richardApi.dispose()])
    }

    // Links: self-bill, B-J1, project costs, payment, B-J2.
    const open = async () => {
      await page.goto(`/ap/timesheets/${timesheetId}?entity=${entity}#cost-flow`)
      await expect.soft(page.getByTestId('wf-figures')).toBeVisible()
    }
    await expect.soft(page.getByTestId('flow-link-self_bill')).toHaveText(selfBill.id)
    await page.getByTestId('flow-link-self_bill').click()
    await expect.soft(page).toHaveURL(/\/ap\/invoices\/\d+/)
    await expect.soft(page.getByTestId('invoice-number')).toHaveText(selfBill.id)
    await expect.soft(detailValue(page, 'Invoice date'), 'self-bill invoice date').toHaveText(shownDate(selfBill.date))
    await expect.soft(detailValue(page, 'Type'), 'self-bill type').toHaveText('Self-billed')
    await expect.soft(page.getByText('Only approved hours are billed'), 'self-bill basis: approved hours only').toBeVisible()
    await open()
    await page.getByTestId('flow-link-b_j1').getByRole('link').click()
    await expectGlJournal(page, bJ1, { fmt, functional, sourceNumber: selfBill.id })
    await shot('b-02-journal-b-j1')
    await open()
    const step = page.getByTestId('flow-step-project_actual')
    await expect.soft(step, 'the cost-flow step names the project, the journal and the line').toContainText(projectCode)
    await expect.soft(step).toContainText(bj1Number)
    await expect.soft(step).toContainText(`line ${costLineNumber}`)
    await expect.soft(step).toContainText('subcontract')
    await expect.soft(step).toContainText(gbp(bf.approved_hours_payable_minor))
    await page.getByTestId('flow-link-project_actual_costs').click()
    await expect.soft(page).toHaveURL(/\/projects\/\d+\/costs/)
    await expect.soft(page.getByRole('heading', { level: 1 }), 'the costs page is the project of B').toContainText(`${projectCode} - `)
    await expect.soft(page.getByTestId('cost-report')).toBeVisible()
    const actualRow = rowWith(page.getByTestId('actual-lines'), bj1Number)
    await expect.soft(actualRow, 'the costs page lists the B-J1 line').toHaveCount(1)
    await expect.soft(actualRow).toContainText(gbp(bf.approved_hours_payable_minor))
    await expect.soft(actualRow).toContainText(`line ${costLineNumber}`)
    await open()
    await expect.soft(page.getByTestId('flow-link-payment')).toHaveText(payment.id)
    await expect.soft(page.getByTestId('flow-link-payment')).toHaveAttribute('href', new RegExp(`/ap/payment-batches.*${payment.id}`))
    await open()
    await page.getByTestId('flow-link-b_j2').getByRole('link').click()
    await expectGlJournal(page, bJ2, { fmt, functional, sourceNumber: payment.id })
    await expectJournalBankRefs(page, bJ2, functional)
    await shot('b-03-journal-b-j2')
  })

  await test.step('MCUK October holds exactly one Day 7 journal (G-J1); the timesheet cost flow posted nothing; the project actual cost from the timesheet is unchanged', async () => {
    await as(D7_USERS.controller)
    const richard = await apiAs(baseURL, D7_USERS.controller)
    try {
      const heads = await journalHeads(richard, entity)
      expect(heads.length, 'journals after Day 7 spec 23').toBe(journalsBefore + 1)
      const october = heads.filter((head) => head.gl_date >= run.pay_period_start && head.gl_date <= run.pay_period_end && (head.source === 'payroll' || head.source === 'expense_claim' || head.source === 'expense_reimbursement'))
      expect(october.map((head) => head.source), 'the only Day 7 workforce journal in October is G-J1').toEqual(['payroll'])
    } finally {
      await richard.dispose()
    }
    await page.goto(`/gl/journals?entity=${entity}`)
    await expect.soft(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
    await settled(page)
    await expectNoSeriousAxe(page, testInfo, 'd7-gl-journals-after-payroll')
    // The apiGet export keeps the helper in use for read-backs through the page's own session.
    const me = await apiGet<{ user: { username: string } }>(page, '/auth/me')
    expect(me.user.username).toBe(D3_USERS.financialController)
  })
})
