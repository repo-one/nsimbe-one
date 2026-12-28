import axe from 'axe-core'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import { formatDate } from '../../services/format'
import { formatMoney } from '../../services/money'
import type { Me } from '../../types/api'
import type { Run, RunAction, RunSummary } from '../../types/workforce'
import { COMPONENT_KEYS } from '../../types/workforce'
import { BAR_G_FIGURES, BAR_G_PER_EMPLOYEE, BAR_G_SCOPE_WARNING, BAR_G_TOTALS } from './barFixtureG'
import { ALLOCATION_STATEMENT, EMPLOYEE_EDIT_STATEMENT, NOT_PROCESSED_LABEL } from './payrollCommon'
import {
  allocation,
  auditor,
  employeeDetail,
  employeeUser,
  employees,
  EMPLOYEE_NUMBERS,
  fc,
  hr,
  hrNoContractors,
  journalPreview,
  liabilities,
  makePayslipDetail,
  makeRun,
  mismatched,
  netPayPreview,
  nobody,
  pm,
  RUN_ID,
  RUN_NUMBER,
  ruleSet,
  standIn,
  STAND_IN_ID,
  workforce,
} from './payrollFixtures'

const GBP = { code: 'GBP', symbol: '£', minor_units: 2 }
const pounds = (minor: number) => formatMoney(minor, GBP)
const R = `/payroll/runs/${RUN_ID}`
const A = `/payroll-runs/${RUN_ID}`
const RUN = `GET ${A}`
const RULES = 'GET /payroll-rule-sets?company_id=1'
const rulesReply = ok({ items: [ruleSet], total: 1, scope_warning: BAR_G_SCOPE_WARNING })

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), [RULES]: rulesReply, ...extra }
}

const summary = (run: Run): RunSummary => ({
  id: run.id,
  company_id: run.company_id,
  run_number: run.run_number,
  pay_group: run.pay_group,
  pay_period_start: run.pay_period_start,
  pay_period_end: run.pay_period_end,
  pay_date: run.pay_date,
  gl_date: run.gl_date,
  status: run.status,
  employee_count: run.employee_count,
  currency_code: run.currency_code,
  total_net_pay_minor: run.total_net_pay_minor,
  total_employer_cost_minor: run.total_employer_cost_minor,
  rule_set_code: run.rule_set_code,
  scope_warning: run.scope_warning,
  allowed_actions: run.allowed_actions,
})

const button = (name: string | RegExp) => screen.queryByRole('button', { name })

/** Opens an action: the button, then the confirmation. */
async function confirmAction(user: ReturnType<typeof userEvent.setup>, openName: string, confirmName: string) {
  await user.click(await screen.findByRole('button', { name: openName }))
  const dialog = await screen.findByRole('dialog')
  await user.click(within(dialog).getByRole('button', { name: confirmName }))
}

// ---- Runs list ---------------------------------------------------------------------------------------------------------------

describe('payroll runs list', () => {
  const LIST = 'GET /payroll-runs?company_id=1&limit=25&offset=0'
  const calculated = makeRun('calculated', ['calculate', 'submit'])

  it('lists each run with its status in words, its net pay and employer cost, and the scope warning verbatim', async () => {
    mockApi(routes(hr, { [LIST]: ok({ items: [summary(calculated)], total: 1 }) }))
    renderApp('/payroll/runs?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'Payroll runs' })
    const row = within(table).getByRole('row', { name: new RegExp(RUN_NUMBER) })
    expect(row).toHaveTextContent('Calculated')
    expect(row).toHaveTextContent(pounds(BAR_G_TOTALS.net_pay_minor as number))
    expect(row).toHaveTextContent(pounds(BAR_G_TOTALS.employer_cost_minor as number))
    expect(within(table).getByRole('link', { name: RUN_NUMBER })).toHaveAttribute('href', `${R}?entity=MCUK`)
    expect(screen.getByTestId('scope-warning')).toHaveTextContent(BAR_G_SCOPE_WARNING)
    expect(screen.getByTestId('not-built-statement')).toHaveTextContent('statutory payroll')
  })

  it('makes Payroll a live destination and /payroll opens the runs', async () => {
    mockApi(routes(hr, { [LIST]: ok({ items: [], total: 0 }) }))
    renderApp('/payroll?entity=MCUK')
    const nav = (await screen.findAllByRole('navigation', { name: 'Main navigation' }))[0] as HTMLElement
    await waitFor(() => expect(within(nav).getByRole('link', { name: 'Payroll' })).toHaveAttribute('aria-current', 'page'))
    expect(await screen.findByRole('heading', { level: 1, name: 'Payroll runs' })).toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent('/payroll/runs?entity=MCUK')
  })

  it('offers "New payroll run" only to a user who may prepare payroll', async () => {
    mockApi(routes(hr, { [LIST]: ok({ items: [], total: 0 }) }))
    const first = renderApp('/payroll/runs?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'New payroll run' })).toHaveAttribute('href', '/payroll/runs/new?entity=MCUK')
    first.unmount()
    mockApi(routes(auditor, { [LIST]: ok({ items: [], total: 0 }) }))
    renderApp('/payroll/runs?entity=MCUK')
    await screen.findByText('No payroll runs')
    expect(screen.queryByRole('link', { name: 'New payroll run' })).not.toBeInTheDocument()
  })

  it('shows loading, then an error with Retry that really refetches', async () => {
    let attempts = 0
    const api = mockApi(routes(hr, { [LIST]: () => (++attempts === 1 ? fail(500, 'server_error', 'The server stumbled.') : ok({ items: [summary(calculated)], total: 1 })) }))
    const user = userEvent.setup()
    renderApp('/payroll/runs?entity=MCUK')
    expect(await screen.findByText('Loading payroll runs')).toBeInTheDocument()
    expect(await screen.findByText('Could not load payroll runs')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('region', { name: 'Payroll runs' })).toBeInTheDocument()
    expect(api.count(LIST)).toBe(2)
  })

  it('says plainly when there are no runs, and when the role has no payroll access', async () => {
    mockApi(routes(hr, { [LIST]: ok({ items: [], total: 0 }) }))
    const first = renderApp('/payroll/runs?entity=MCUK')
    expect(await screen.findByText('No payroll runs')).toBeInTheDocument()
    first.unmount()
    const api = mockApi(routes(nobody))
    renderApp('/payroll/runs?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('payroll.read')
    expect(api.calls.some((call) => call.startsWith('GET /payroll-runs'))).toBe(false)
  })

  it('shows the permission-restricted state when the server refuses the list', async () => {
    mockApi(routes(hr, { [LIST]: fail(403, 'forbidden', 'You may not read payroll.') }))
    renderApp('/payroll/runs?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
  })
})

describe('new payroll run', () => {
  it('creates a draft run from the form and opens it', async () => {
    let sent: unknown
    const draft = makeRun('draft', ['set_inputs', 'calculate'])
    mockApi(
      routes(hr, {
        'POST /payroll-runs': ({ body }) => {
          sent = body
          return { status: 201, body: draft }
        },
        [RUN]: ok(draft),
      }),
    )
    const user = userEvent.setup()
    renderApp('/payroll/runs/new?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Create draft run' }))
    expect(await screen.findByText('There are 6 problems to fix')).toBeInTheDocument()
    await user.type(screen.getByLabelText(/Pay group/), 'TEST-GROUP')
    await user.type(screen.getByLabelText(/Pay period start/), '2026-10-01')
    await user.type(screen.getByLabelText(/Pay period end/), '2026-10-31')
    await user.type(screen.getByLabelText(/^Pay date/), '2026-10-28')
    await user.type(screen.getByLabelText(/GL date/), '2026-10-28')
    await user.type(screen.getByLabelText(/Pay-from bank account code/), 'BA-TEST-01')
    await user.click(screen.getByRole('button', { name: 'Create draft run' }))
    expect(await screen.findByRole('heading', { level: 1, name: `Payroll run ${RUN_NUMBER}` })).toBeInTheDocument()
    expect(sent).toMatchObject({ company_id: 1, pay_group: 'TEST-GROUP', pay_period_start: '2026-10-01', bank_account_code: 'BA-TEST-01' })
    expect(screen.getAllByText(`Payroll run ${RUN_NUMBER} was created as a draft.`).length).toBeGreaterThan(0)
  })

  it('is restricted for a user who may not prepare payroll', async () => {
    mockApi(routes(auditor))
    renderApp('/payroll/runs/new?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('payroll.prepare')
  })
})

// ---- Run detail: every scenario-G component -------------------------------------------------------------------------------

describe('run detail figures', () => {
  const calculated = makeRun('calculated', ['calculate', 'submit', 'set_inputs'])

  it('shows every payslip component of every employee under its stable test id, as the bar has it', async () => {
    mockApi(routes(hr, { [RUN]: ok(calculated) }))
    renderApp(`${R}?entity=MCUK`)
    await screen.findByTestId('payslip-table')
    expect(EMPLOYEE_NUMBERS.length).toBeGreaterThan(0)
    for (const employee of EMPLOYEE_NUMBERS) {
      const bar = BAR_G_PER_EMPLOYEE[employee] as Record<string, number>
      expect(Object.keys(bar).sort()).toEqual([...COMPONENT_KEYS].sort())
      for (const key of Object.keys(bar)) expect(screen.getByTestId(`pr-${employee}-${key}`)).toHaveTextContent(pounds(bar[key] as number))
    }
  })

  it('shows every total and every headline figure under the bar\'s key names', async () => {
    mockApi(routes(hr, { [RUN]: ok(calculated) }))
    renderApp(`${R}?entity=MCUK`)
    await screen.findByTestId('payslip-table')
    for (const [key, value] of Object.entries(BAR_G_TOTALS)) expect(screen.getByTestId(`pr-total-${key}`)).toHaveTextContent(pounds(value))
    expect(Object.keys(BAR_G_FIGURES).length).toBeGreaterThan(0)
    for (const [key, value] of Object.entries(BAR_G_FIGURES)) expect(screen.getByTestId(`pr-figure-${key}`)).toHaveTextContent(pounds(value))
  })

  it('shows the scope warning verbatim, the status chain, the rule set as illustrative and the dates', async () => {
    mockApi(routes(hr, { [RUN]: ok(calculated) }))
    renderApp(`${R}?entity=MCUK`)
    expect(await screen.findByTestId('scope-warning')).toHaveTextContent(BAR_G_SCOPE_WARNING)
    const chain = screen.getByTestId('status-chain')
    expect(within(chain).getByRole('listitem', { current: 'step' })).toHaveTextContent('Calculated')
    expect(within(chain).getAllByRole('listitem')).toHaveLength(5)
    expect(screen.getAllByText(formatDate(calculated.pay_date), { selector: 'dd' }).length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: ruleSet.code })).toHaveAttribute('href', '/payroll/rules?entity=MCUK')
  })

  it('says "Not calculated" for a draft run and shows no totals', async () => {
    mockApi(routes(hr, { [RUN]: ok(makeRun('draft', ['set_inputs', 'calculate'])) }))
    renderApp(`${R}?entity=MCUK`)
    const first = EMPLOYEE_NUMBERS[0] as string
    expect(await screen.findByTestId(`pr-${first}-net_pay_minor`)).toHaveTextContent('Not calculated')
    expect(screen.queryByTestId('pr-total-net_pay_minor')).not.toBeInTheDocument()
    expect(screen.getByText('The payslips have not been calculated yet.')).toBeInTheDocument()
  })

  it('shows the not-found, error and restricted states of a run', async () => {
    mockApi(routes(hr, { [RUN]: fail(404, 'not_found', 'There is no such payroll run.') }))
    const first = renderApp(`${R}?entity=MCUK`)
    expect(await screen.findByText('Could not load payroll run')).toBeInTheDocument()
    first.unmount()
    mockApi(routes(nobody))
    renderApp(`${R}?entity=MCUK`)
    expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
  })

  it('passes the axe rules with no serious or critical violation (colour contrast needs a real browser)', async () => {
    mockApi(routes(hr, { [RUN]: ok(calculated) }))
    const { container } = renderApp(`${R}?entity=MCUK`)
    await screen.findByTestId('payslip-table')
    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    const serious = results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
    expect(serious.map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.html.slice(0, 80)).join(' | ')}`)).toEqual([])
    expect(results.violations.filter((violation) => ['definition-list', 'dlitem', 'list', 'listitem'].includes(violation.id))).toEqual([])
  })
})

// ---- Actions follow allowed_actions -----------------------------------------------------------------------------------------

describe('run actions', () => {
  it('offers only the actions the server lists: a draft shows the overtime form and Calculate, nothing to approve', async () => {
    mockApi(routes(hr, { [RUN]: ok(makeRun('draft', ['set_inputs', 'calculate'])) }))
    renderApp(`${R}?entity=MCUK`)
    expect(await screen.findByRole('button', { name: 'Calculate payslips' })).toBeInTheDocument()
    expect(screen.getByRole('form', { name: 'Overtime hours' })).toBeInTheDocument()
    for (const name of ['Submit for approval', 'Approve and post payroll journal', 'Reject']) expect(button(name)).not.toBeInTheDocument()
  })

  it('offers no action and no overtime form to a reader whose run lists none', async () => {
    mockApi(routes(auditor, { [RUN]: ok(makeRun('calculated', [])) }))
    renderApp(`${R}?entity=MCUK`)
    await screen.findByTestId('payslip-table')
    expect(screen.queryByRole('form', { name: 'Overtime hours' })).not.toBeInTheDocument()
    for (const name of ['Calculate payslips', 'Submit for approval', 'Approve and post payroll journal', 'Reject', 'Post net pay']) expect(button(name)).not.toBeInTheDocument()
  })

  it('states segregation of duties and shows no decision button when a pending run lists no approval', async () => {
    mockApi(routes(hr, { [RUN]: ok(makeRun('pending_approval', [])) }))
    renderApp(`${R}?entity=MCUK`)
    expect(await screen.findByTestId('sod-note')).toHaveTextContent('segregation of duties')
    expect(button('Approve and post payroll journal')).not.toBeInTheDocument()
    expect(button('Reject')).not.toBeInTheDocument()
  })

  it('calculates after a confirmation, sends the request and reloads the run', async () => {
    let calculated = false
    const draft = makeRun('draft', ['set_inputs', 'calculate'])
    const api = mockApi(
      routes(hr, {
        [RUN]: () => ok(calculated ? makeRun('calculated', ['calculate', 'submit']) : draft),
        [`POST ${A}/calculate`]: () => {
          calculated = true
          return ok(makeRun('calculated', ['calculate', 'submit']))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`${R}?entity=MCUK`)
    await confirmAction(user, 'Calculate payslips', 'Calculate')
    expect((await screen.findAllByText(`The payslips of ${RUN_NUMBER} were calculated.`)).length).toBeGreaterThan(0)
    expect(api.count(`POST ${A}/calculate`)).toBe(1)
    expect(await screen.findByRole('button', { name: 'Submit for approval' })).toBeInTheDocument()
    expect(api.count(RUN)).toBe(2)
  })

  it('submits for approval', async () => {
    const api = mockApi(routes(hr, { [RUN]: ok(makeRun('calculated', ['submit'])), [`POST ${A}/submit`]: ok(makeRun('pending_approval', [])) }))
    const user = userEvent.setup()
    renderApp(`${R}?entity=MCUK`)
    await confirmAction(user, 'Submit for approval', 'Submit')
    await waitFor(() => expect(api.count(`POST ${A}/submit`)).toBe(1))
  })

  it('approves a pending run: the confirmation says it posts the journal, and the request is sent', async () => {
    const api = mockApi(routes(fc, { [RUN]: ok(makeRun('pending_approval', ['approve', 'reject'])), [`POST ${A}/approve`]: ok(makeRun('approved', [])) }))
    const user = userEvent.setup()
    renderApp(`${R}?entity=MCUK`)
    await user.click(await screen.findByRole('button', { name: 'Approve and post payroll journal' }))
    expect(within(await screen.findByRole('dialog')).getByText(/posts the payroll journal dated/)).toBeInTheDocument()
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(api.count(`POST ${A}/approve`)).toBe(1))
  })

  it('rejects only with a reason, sends it, and a rejected run shows who rejected it and why', async () => {
    let body: unknown
    mockApi(
      routes(fc, {
        [RUN]: ok(makeRun('pending_approval', ['approve', 'reject'])),
        [`POST ${A}/reject`]: (request) => {
          body = request.body
          return ok(makeRun('draft', []))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`${R}?entity=MCUK`)
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reject' }))
    expect((await within(dialog).findAllByText(/Enter the reason/)).length).toBeGreaterThan(0)
    expect(body).toBeUndefined()
    await user.type(within(dialog).getByRole('textbox'), 'Overtime hours look wrong')
    await user.click(within(dialog).getByRole('button', { name: 'Reject' }))
    await waitFor(() => expect(body).toEqual({ reason: 'Overtime hours look wrong' }))
  })

  it('shows the last rejection with its reason on the returned draft', async () => {
    mockApi(routes(hr, { [RUN]: ok(makeRun('draft', ['set_inputs', 'calculate'], { last_rejection: { by: { id: 52, full_name: 'Ivan Approver', job_title: 'FC' }, at: '2026-10-27T10:00:00Z', reason: 'Wrong overtime' } })) }))
    renderApp(`${R}?entity=MCUK`)
    expect(await screen.findByTestId('last-rejection')).toHaveTextContent('Rejected by Ivan Approver')
    expect(screen.getByTestId('last-rejection')).toHaveTextContent('Wrong overtime')
  })

  it('keeps the dialog open and shows the server message when an action fails', async () => {
    mockApi(routes(fc, { [RUN]: ok(makeRun('pending_approval', ['approve'])), [`POST ${A}/approve`]: fail(403, 'segregation_of_duties', 'You prepared this run.') }))
    const user = userEvent.setup()
    renderApp(`${R}?entity=MCUK`)
    await confirmAction(user, 'Approve and post payroll journal', 'Approve')
    expect(await screen.findByText('You prepared this run.')).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })
})

describe('overtime inputs', () => {
  it('sends every employee\'s hours as whole centi-hours and refuses text that is not hours', async () => {
    let body: { items: { employee_id: number; overtime_hours_centi: number }[] } | undefined
    mockApi(
      routes(hr, {
        [RUN]: ok(makeRun('draft', ['set_inputs', 'calculate'])),
        [`PUT ${A}/inputs`]: (request) => {
          body = request.body as typeof body
          return ok(makeRun('draft', ['set_inputs', 'calculate']))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`${R}?entity=MCUK`)
    const form = await screen.findByRole('form', { name: 'Overtime hours' })
    const boxes = within(form).getAllByRole('textbox')
    expect(boxes).toHaveLength(EMPLOYEE_NUMBERS.length)
    await user.clear(boxes[0] as HTMLElement)
    await user.type(boxes[0] as HTMLElement, '12.5x')
    await user.click(within(form).getByRole('button', { name: 'Save overtime hours' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Enter the overtime hours as digits')
    expect(body).toBeUndefined()
    await user.clear(boxes[0] as HTMLElement)
    await user.type(boxes[0] as HTMLElement, '12.5')
    await user.click(within(form).getByRole('button', { name: 'Save overtime hours' }))
    await waitFor(() => expect(body).toBeDefined())
    expect(body?.items).toHaveLength(EMPLOYEE_NUMBERS.length)
    expect(body?.items[0]?.overtime_hours_centi).toBe(1250)
    expect(body?.items.every((item) => Number.isInteger(item.overtime_hours_centi))).toBe(true)
  })
})

// ---- Journal ------------------------------------------------------------------------------------------------------------------

describe('payroll journal', () => {
  it('shows the preview before approval with Dr and Cr in words and the totals, and posts nothing', async () => {
    mockApi(routes(hr, { [RUN]: ok(makeRun('calculated', ['submit'])) }))
    renderApp(`${R}?entity=MCUK`)
    const preview = await screen.findByTestId('journal-preview')
    const table = within(preview).getByRole('region', { name: 'Payroll journal preview' })
    expect(within(table).getAllByRole('row')).toHaveLength(journalPreview.lines.length + 1)
    expect(within(table).getAllByText('Dr (debit)').length).toBeGreaterThan(0)
    expect(within(table).getAllByText('Cr (credit)').length).toBeGreaterThan(0)
    expect(preview).toHaveTextContent(`Total Dr (debit) ${pounds(journalPreview.totals.dr_functional_minor)}`)
    expect(preview).toHaveTextContent(`total Cr (credit) ${pounds(journalPreview.totals.cr_functional_minor)}`)
    expect(preview).toHaveTextContent('Nothing is posted until the run is approved')
  })

  it('links the posted journal to the General Ledger for a user who may read journals, and shows plain text otherwise', async () => {
    const run = makeRun('approved', [], { journal: { id: 55, journal_number: 'JNL-TEST-0055' }, journal_preview: null })
    mockApi(routes(hr, { [RUN]: ok(run) }))
    const first = renderApp(`${R}?entity=MCUK`)
    const text = await screen.findByTestId('run-journal')
    expect(within(text).getByRole('link', { name: 'JNL-TEST-0055' })).toHaveAttribute('href', '/gl/journals/55?entity=MCUK')
    first.unmount()
    mockApi(routes(hrNoContractors, { [RUN]: ok(run) }))
    renderApp(`${R}?entity=MCUK`)
    const plain = await screen.findByTestId('run-journal')
    expect(plain).toHaveTextContent('JNL-TEST-0055')
    expect(within(plain).queryByRole('link', { name: 'JNL-TEST-0055' })).not.toBeInTheDocument()
  })
})

// ---- Net pay: adopt the stand-in or post --------------------------------------------------------------------------------

describe('net pay step', () => {
  const approved = (candidates: Run['net_pay_candidates'], allowed: RunAction[]) =>
    makeRun('approved', allowed, { journal: { id: 55, journal_number: 'JNL-TEST-0055' }, journal_preview: null, net_pay_preview: netPayPreview, net_pay_candidates: candidates })

  it('shows the adoptable stand-in beside the run\'s net pay, and adopts it on confirmation without posting', async () => {
    let paid = false
    let body: unknown
    const api = mockApi(
      routes(fc, {
        [RUN]: () => ok(paid ? makeRun('paid', [], { journal: { id: 55, journal_number: 'JNL-TEST-0055' }, net_pay_journal: { id: STAND_IN_ID, journal_number: standIn.journal_number }, net_pay_mode: 'adopted', adopted_by: { id: 52, full_name: 'Ivan Approver', job_title: 'FC' } }) : approved([standIn], ['adopt_net_pay'])),
        [`POST ${A}/adopt-net-pay`]: (request) => {
          body = request.body
          paid = true
          return ok(makeRun('paid', []))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`${R}?entity=MCUK`)
    const card = await screen.findByTestId(`candidate-${STAND_IN_ID}`)
    expect(within(card).getByText(/matches this run's net pay exactly/)).toBeInTheDocument()
    expect(within(card).getByRole('region', { name: `Lines of existing journal ${standIn.journal_number}` })).toBeInTheDocument()
    expect(within(card).getByRole('region', { name: "Lines of this run's net pay journal" })).toBeInTheDocument()
    expect(button('Post net pay')).not.toBeInTheDocument()
    await confirmAction(user, `Adopt ${standIn.journal_number} as the net pay journal`, 'Adopt journal')
    await waitFor(() => expect(body).toEqual({ journal_id: STAND_IN_ID }))
    expect(api.count(`POST ${A}/pay`)).toBe(0)
    const settled = await screen.findByTestId('run-net-pay-journal')
    expect(settled).toHaveTextContent('An existing manual journal was adopted as the net pay journal')
    expect(settled).toHaveTextContent('Adopted by Ivan Approver')
    expect(within(settled).getByRole('link', { name: standIn.journal_number as string })).toHaveAttribute('href', `/gl/journals/${STAND_IN_ID}?entity=MCUK`)
  })

  it('offers no adopt button when the server does not list adopt_net_pay', async () => {
    mockApi(routes(auditor, { [RUN]: ok(approved([standIn], [])) }))
    renderApp(`${R}?entity=MCUK`)
    await screen.findByTestId(`candidate-${STAND_IN_ID}`)
    expect(button(/Adopt /)).not.toBeInTheDocument()
    expect(button('Post net pay')).not.toBeInTheDocument()
  })

  it('names the difference of a stand-in that does not match, offers no adopt button and withholds Post net pay', async () => {
    mockApi(routes(fc, { [RUN]: ok(approved([mismatched], ['adopt_net_pay', 'pay'])) }))
    renderApp(`${R}?entity=MCUK`)
    const card = await screen.findByTestId(`candidate-${mismatched.journal_id}`)
    expect(within(card).getByText(/does not match this run's net pay/)).toBeInTheDocument()
    expect(within(card).getByRole('list', { name: "Differences from the run's net pay" })).toHaveTextContent('amount')
    expect(button(/Adopt /)).not.toBeInTheDocument()
    expect(button('Post net pay')).not.toBeInTheDocument()
    expect(within(card).getByText(/cannot post a second one/)).toBeInTheDocument()
  })

  it('shows Post net pay with the run\'s own net pay journal when there is no stand-in, and posts it on confirmation', async () => {
    const api = mockApi(routes(fc, { [RUN]: ok(approved([], ['pay'])), [`POST ${A}/pay`]: ok(makeRun('paid', [])) }))
    const user = userEvent.setup()
    renderApp(`${R}?entity=MCUK`)
    const preview = await screen.findByTestId('net-pay-preview')
    expect(within(preview).getByRole('region', { name: 'Net pay journal preview' })).toBeInTheDocument()
    await confirmAction(user, 'Post net pay', 'Post net pay')
    await waitFor(() => expect(api.count(`POST ${A}/pay`)).toBe(1))
  })

  it('shows a paid run\'s own net pay journal as posted by the run', async () => {
    mockApi(routes(hr, { [RUN]: ok(makeRun('paid', [], { journal: { id: 55, journal_number: 'JNL-TEST-0055' }, journal_preview: null, net_pay_journal: { id: 56, journal_number: 'JNL-TEST-0056' }, net_pay_mode: 'posted' })) }))
    renderApp(`${R}?entity=MCUK`)
    expect(await screen.findByTestId('run-net-pay-journal')).toHaveTextContent('Posted by this run: JNL-TEST-0056')
  })
})

// ---- Payslip ------------------------------------------------------------------------------------------------------------------

describe('payslip', () => {
  const employee = EMPLOYEE_NUMBERS[0] as string
  const id = 100
  const URL = `GET /payslips/${RUN_ID}/${id}`

  it('shows every component under its stable test id, the scope warning verbatim and a way back to the run', async () => {
    mockApi(routes(hr, { [URL]: ok(makePayslipDetail(employee)) }))
    renderApp(`${R}/payslips/${id}?entity=MCUK`)
    expect(await screen.findByTestId('scope-warning')).toHaveTextContent(BAR_G_SCOPE_WARNING)
    const bar = BAR_G_PER_EMPLOYEE[employee] as Record<string, number>
    for (const key of Object.keys(bar)) expect(screen.getByTestId(`pr-${employee}-${key}`)).toHaveTextContent(pounds(bar[key] as number))
    expect(screen.getByRole('link', { name: `Back to payroll run ${RUN_NUMBER}` })).toHaveAttribute('href', `${R}?entity=MCUK`)
  })

  it('passes the axe rules with no serious or critical violation', async () => {
    mockApi(routes(hr, { [URL]: ok(makePayslipDetail(employee)) }))
    const { container } = renderApp(`${R}/payslips/${id}?entity=MCUK`)
    await screen.findByTestId(`pr-${employee}-net_pay_minor`)
    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    const serious = results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
    expect(serious.map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.html.slice(0, 80)).join(' | ')}`)).toEqual([])
  })

  it('says a payslip is not available when the server answers not found', async () => {
    mockApi(routes(hr, { [URL]: fail(404, 'not_found', 'There is no such payslip.') }))
    renderApp(`${R}/payslips/${id}?entity=MCUK`)
    expect(await screen.findByText('Could not load the payslip')).toBeInTheDocument()
  })
})

// ---- Allocation -------------------------------------------------------------------------------------------------------------

describe('cost allocation', () => {
  const ALLOC = `GET ${A}/allocation`

  it('labels the allocation as memo, ties it to the employer cost, and links projects to their page', async () => {
    mockApi(routes(fc, { [ALLOC]: ok(allocation) }))
    renderApp(`${R}/allocation?entity=MCUK`)
    expect(await screen.findByTestId('allocation-statement')).toHaveTextContent(ALLOCATION_STATEMENT)
    expect(screen.getByTestId('scope-warning')).toHaveTextContent(BAR_G_SCOPE_WARNING)
    expect(screen.getByTestId('alloc-total')).toHaveTextContent(pounds(allocation.total_minor))
    expect(screen.getByTestId('alloc-employer-cost')).toHaveTextContent(pounds(allocation.employer_cost_minor))
    expect(screen.getByTestId('alloc-difference')).toHaveTextContent('The allocation ties to the employer cost exactly.')
    expect(screen.getByText('No, memo only')).toBeInTheDocument()
    const byProject = screen.getByRole('region', { name: 'Allocation by project' })
    expect(within(byProject).getByRole('link', { name: 'ZZP' })).toHaveAttribute('href', '/projects/5?entity=MCUK')
    expect(within(screen.getByRole('region', { name: 'Allocation by cost centre' })).getAllByRole('row')).toHaveLength(allocation.by_cost_centre.length + 1)
  })

  it('shows a project as plain text to a user who may not read project finance', async () => {
    mockApi(routes(hrNoContractors, { [ALLOC]: ok(allocation) }))
    renderApp(`${R}/allocation?entity=MCUK`)
    const byProject = await screen.findByRole('region', { name: 'Allocation by project' })
    expect(within(byProject).getByText('ZZP')).toBeInTheDocument()
    expect(within(byProject).queryByRole('link', { name: 'ZZP' })).not.toBeInTheDocument()
  })

  it('says so when the allocation does not tie', async () => {
    mockApi(routes(auditor, { [ALLOC]: ok({ ...allocation, total_minor: allocation.total_minor - 1, difference_minor: 1, ties_to_employer_cost: false }) }))
    renderApp(`${R}/allocation?entity=MCUK`)
    expect(await screen.findByTestId('alloc-difference')).toHaveTextContent('does not tie')
  })
})

// ---- Employees ------------------------------------------------------------------------------------------------------------------

describe('employees', () => {
  const LIST = 'GET /employees?company_id=1&limit=25&offset=0'

  it('lists employees with the "not processed in the demo" label the API sends, and salaries when the API returns them', async () => {
    mockApi(routes(hr, { [LIST]: ok({ items: employees, total: 2, pay_visible: true }) }))
    renderApp('/payroll/employees?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'Employees' })
    expect(within(table).getAllByRole('row')).toHaveLength(3)
    expect(within(table).getByText(employees[1]?.pay_group_note as string)).toBeInTheDocument()
    expect(within(table).getByRole('columnheader', { name: 'Annual salary' })).toBeInTheDocument()
    expect(within(table).getAllByText(pounds(employees[0]?.annual_salary_minor as number)).length).toBeGreaterThan(0)
    expect(await screen.findByTestId('scope-warning')).toHaveTextContent(BAR_G_SCOPE_WARNING)
    expect(screen.getByTestId('population-statement')).toHaveTextContent(NOT_PROCESSED_LABEL)
    expect(within(table).getByRole('link', { name: employees[0]?.employee_number as string })).toHaveAttribute('href', '/payroll/employees/101?entity=MCUK')
  })

  it('shows no pay column and no scope warning when the API withholds pay (a project manager)', async () => {
    const hidden = employees.map((employee) => ({ ...employee, pay_visible: false, annual_salary_minor: null }))
    mockApi(routes(pm, { [LIST]: ok({ items: hidden, total: 2, pay_visible: false }) }))
    renderApp('/payroll/employees?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'Employees' })
    expect(within(table).queryByRole('columnheader', { name: 'Annual salary' })).not.toBeInTheDocument()
    expect(screen.queryByTestId('scope-warning')).not.toBeInTheDocument()
    expect(screen.getByText(/Pay details are visible only to HR\/Payroll/)).toBeInTheDocument()
  })

  it('searches by name when the form is submitted, not on every keystroke', async () => {
    const api = mockApi(routes(hr, { [LIST]: ok({ items: employees, total: 2, pay_visible: true }), 'GET /employees?company_id=1&q=Test&limit=25&offset=0': ok({ items: [employees[0]], total: 1, pay_visible: true }) }))
    const user = userEvent.setup()
    renderApp('/payroll/employees?entity=MCUK')
    await screen.findByRole('region', { name: 'Employees' })
    await user.type(screen.getByLabelText('Name, number or title'), 'Test')
    expect(api.count('GET /employees?company_id=1&q=Test&limit=25&offset=0')).toBe(0)
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await waitFor(() => expect(api.count('GET /employees?company_id=1&q=Test&limit=25&offset=0')).toBe(1))
  })

  it('states loading, empty, error with retry and restricted', async () => {
    let attempts = 0
    mockApi(routes(hr, { [LIST]: () => (++attempts === 1 ? fail(500, 'server_error', 'Down.') : ok({ items: [], total: 0, pay_visible: true })) }))
    const user = userEvent.setup()
    const first = renderApp('/payroll/employees?entity=MCUK')
    expect(await screen.findByText('Could not load employees')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No employees found')).toBeInTheDocument()
    first.unmount()
    mockApi(routes(nobody))
    renderApp('/payroll/employees?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('workforce.employees.read')
  })

  it('shows the pay of an employee when the API returns it: salary history, allowances, deductions, memo allocation and payslips', async () => {
    mockApi(routes(hr, { 'GET /employees/101': ok(employeeDetail) }))
    renderApp('/payroll/employees/101?entity=MCUK')
    const pay = await screen.findByTestId('employee-pay')
    expect(await within(pay).findByTestId('scope-warning')).toHaveTextContent(BAR_G_SCOPE_WARNING)
    expect(within(pay).getByTestId('employee-annual-salary')).toHaveTextContent(pounds(employeeDetail.annual_salary_minor as number))
    expect(within(pay).getByRole('region', { name: 'Salary history' })).toBeInTheDocument()
    expect(within(pay).getByText('Test loan repayment')).toBeInTheDocument()
    expect(within(pay).getByText(ALLOCATION_STATEMENT)).toBeInTheDocument()
    expect(within(pay).getByRole('link', { name: RUN_NUMBER })).toHaveAttribute('href', `${R}/payslips/101?entity=MCUK`)
    expect(screen.getByRole('link', { name: /Test Employee 150/ })).toHaveAttribute('href', '/payroll/employees/150?entity=MCUK')
  })

  it('shows no pay section when the API returns pay as null, and says the pay group is not processed', async () => {
    mockApi(routes(pm, { 'GET /employees/150': ok({ ...employees[1], pay: null, pay_visible: false, annual_salary_minor: null }) }))
    renderApp('/payroll/employees/150?entity=MCUK')
    expect(await screen.findByText(/Pay details are not shown to you/)).toBeInTheDocument()
    expect(screen.queryByTestId('employee-pay')).not.toBeInTheDocument()
    expect(screen.getByText(employees[1]?.pay_group_note as string)).toBeInTheDocument()
  })
})

// ---- Rule set -----------------------------------------------------------------------------------------------------------------

describe('rule set', () => {
  it('shows the rule set read-only, labelled illustrative, with the scope warning verbatim', async () => {
    mockApi(routes(auditor))
    renderApp('/payroll/rules?entity=MCUK')
    const card = await screen.findByRole('article', { name: `Rule set ${ruleSet.code}` })
    expect(screen.getByTestId('scope-warning')).toHaveTextContent(BAR_G_SCOPE_WARNING)
    expect(screen.getByTestId('rules-statement')).toHaveTextContent('Illustrative rule set')
    expect(card).toHaveTextContent('Illustrative, not HMRC tax tables.')
    expect(card).toHaveTextContent(`${ruleSet.income_tax_pct}%`)
    expect(card).toHaveTextContent(pounds(ruleSet.income_tax_threshold_minor))
    expect(card).toHaveTextContent(String(ruleSet.hours_divisor))
    expect(within(card).queryByRole('button')).not.toBeInTheDocument()
    expect(within(card).queryByRole('textbox')).not.toBeInTheDocument()
  })
})

// ---- Liabilities and loans -------------------------------------------------------------------------------------------------

describe('liabilities and loans', () => {
  const AS_AT = liabilities.as_at
  const LIAB = `GET /payroll-liabilities?company_id=1&as_at=${AS_AT}`

  it('shows each account against the ledger with its difference, the loan register against 1190, and honest labels', async () => {
    mockApi(routes(auditor, { [LIAB]: ok(liabilities) }))
    renderApp(`/payroll/liabilities?entity=MCUK&as_at=${AS_AT}`)
    const accounts = await screen.findByRole('region', { name: 'Liability balances against the ledger' })
    expect(within(accounts).getAllByRole('row')).toHaveLength(liabilities.accounts.length + 1)
    expect(screen.getByTestId('liability-difference-2210')).toHaveTextContent('Reconciled')
    expect(screen.getByTestId('liability-difference-2230')).toHaveTextContent(`${pounds(1_000)}Not reconciled`)
    expect(within(accounts).getAllByText('Cr (credit)').length).toBeGreaterThan(0)
    expect(within(accounts).getAllByText('Dr (debit)').length).toBeGreaterThan(0)
    expect(screen.getByTestId('loans-total')).toHaveTextContent(pounds(liabilities.loans.total_balance_minor))
    expect(screen.getByTestId('loans-ledger-1190')).toHaveTextContent(pounds(liabilities.loans.ledger_1190_minor))
    expect(screen.getByTestId('loans-difference')).toHaveTextContent('Reconciled: the register equals the ledger.')
    expect(screen.getByTestId('scope-warning')).toHaveTextContent(BAR_G_SCOPE_WARNING)
    expect(screen.getByText(/payment of the PAYE\/NIC and pension liabilities/)).toBeInTheDocument()
  })

  it('takes the as-at date from the address and asks the server for it', async () => {
    const api = mockApi(routes(auditor, { [LIAB]: ok(liabilities) }))
    renderApp(`/payroll/liabilities?entity=MCUK&as_at=${AS_AT}`)
    await screen.findByRole('region', { name: 'Liability balances against the ledger' })
    expect(api.count(LIAB)).toBe(1)
    expect(screen.getByLabelText('As at')).toHaveValue(AS_AT)
  })

  it('shows a non-zero loan difference as not reconciled', async () => {
    mockApi(routes(auditor, { [LIAB]: ok({ ...liabilities, loans: { ...liabilities.loans, ledger_1190_minor: liabilities.loans.ledger_1190_minor + 500, difference_minor: -500 } }) }))
    renderApp(`/payroll/liabilities?entity=MCUK&as_at=${AS_AT}`)
    expect(await screen.findByTestId('loans-difference')).toHaveTextContent('Not reconciled')
  })
})

// ---- Workforce overview ----------------------------------------------------------------------------------------------------

describe('workforce overview', () => {
  const WF = 'GET /workforce?company_id=1'

  it('shows employees and contractors side by side, with pay groups that are not processed, and contractor rows linking to Accounts Payable', async () => {
    mockApi(routes(hr, { [WF]: ok(workforce) }))
    renderApp('/payroll/workforce?entity=MCUK')
    const employeesPanel = await screen.findByTestId('workforce-employees')
    const contractorsPanel = screen.getByTestId('workforce-contractors')
    expect(within(employeesPanel).getByTestId('workforce-employees-total')).toHaveTextContent(String(workforce.employees.total))
    expect(within(employeesPanel).getAllByText('Not processed in the demo').length).toBeGreaterThan(0)
    expect(within(contractorsPanel).getByTestId('workforce-contractors-total')).toHaveTextContent(String(workforce.contractors?.total))
    expect(within(contractorsPanel).getByRole('link', { name: 'CTR-TEST-1' })).toHaveAttribute('href', '/ap/contractors/61?entity=MCUK')
    expect(within(contractorsPanel).getByText('Sole trader')).toBeInTheDocument()
  })

  it('does not link a contractor to a page the caller may not open, and says when contractors are withheld', async () => {
    mockApi(routes(hrNoContractors, { [WF]: ok(workforce) }))
    const first = renderApp('/payroll/workforce?entity=MCUK')
    const panel = await screen.findByTestId('workforce-contractors')
    expect(within(panel).getByText('CTR-TEST-1')).toBeInTheDocument()
    expect(within(panel).queryByRole('link', { name: 'CTR-TEST-1' })).not.toBeInTheDocument()
    first.unmount()
    mockApi(routes(hr, { [WF]: ok({ ...workforce, contractors: null }) }))
    renderApp('/payroll/workforce?entity=MCUK')
    expect(await screen.findByText(/Contractor figures are not shown to your role/)).toBeInTheDocument()
  })
})

// ---- Self-service: an employee's own pay ---------------------------------------------------------------------------------------

describe('my pay (self-service)', () => {
  const ME = 'GET /employees/me?company_id=1'
  const own = { ...employeeDetail, has_linked_user: true }
  const mine = ok(own)

  it('opens /payroll on My pay for an employee with no payroll permission, and shows only that section', async () => {
    const api = mockApi(routes(employeeUser, { [ME]: mine }))
    renderApp('/payroll?entity=MCUK')
    expect(await screen.findByRole('heading', { level: 1, name: 'My pay' })).toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent('/payroll/my-pay?entity=MCUK')
    const sections = screen.getByRole('navigation', { name: 'Payroll sections' })
    expect(within(sections).getAllByRole('link').map((link) => link.textContent)).toEqual(['My pay'])
    expect(api.calls.some((call) => call.startsWith('GET /payroll-runs') || call.startsWith('GET /employees?'))).toBe(false)
  })

  it('shows the own record with the pay the API returns, and the own payslips, with no link to other employees', async () => {
    mockApi(routes(employeeUser, { [ME]: mine }))
    renderApp('/payroll/my-pay?entity=MCUK')
    const pay = await screen.findByTestId('employee-pay')
    expect(within(pay).getByTestId('employee-annual-salary')).toHaveTextContent(pounds(own.annual_salary_minor as number))
    expect(within(pay).getByRole('link', { name: RUN_NUMBER })).toHaveAttribute('href', `${R}/payslips/101?entity=MCUK`)
    expect(screen.getByTestId('my-pay-statement')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Back to employees' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Test Employee 150/ })).not.toBeInTheDocument()
    expect(screen.getByText(/Test Employee 150/)).toBeInTheDocument()
  })

  it('opens an own payslip and goes back to My pay, not to the run the employee may not read', async () => {
    mockApi(routes(employeeUser, { [ME]: mine, [`GET /payslips/${RUN_ID}/101`]: ok(makePayslipDetail(EMPLOYEE_NUMBERS[0] as string)) }))
    const user = userEvent.setup()
    renderApp('/payroll/my-pay?entity=MCUK')
    await user.click(await within(await screen.findByTestId('employee-pay')).findByRole('link', { name: RUN_NUMBER }))
    expect(await screen.findByTestId(`pr-${EMPLOYEE_NUMBERS[0]}-net_pay_minor`)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to my pay' })).toHaveAttribute('href', '/payroll/my-pay?entity=MCUK')
    expect(screen.queryByRole('link', { name: RUN_NUMBER })).not.toBeInTheDocument()
  })

  it('cannot reach other employees, the runs or the other sections: restricted states, and no request for them', async () => {
    const api = mockApi(routes(employeeUser, { [ME]: mine }))
    for (const path of ['/payroll/employees/150', '/payroll/employees', '/payroll/runs', '/payroll/workforce', '/payroll/rules', '/payroll/liabilities']) {
      const view = renderApp(`${path}?entity=MCUK`)
      expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
      view.unmount()
    }
    expect(api.calls.some((call) => call.startsWith('GET /employees') || call.startsWith('GET /payroll'))).toBe(false)
  })

  it('says no employee record is linked (404), without any claims lookup, and never guesses an id', async () => {
    const api = mockApi(routes(employeeUser, { [ME]: fail(404, 'not_found', 'No employee.') }))
    renderApp('/payroll/my-pay?entity=MCUK')
    expect(await screen.findByText('No employee record linked to you in this entity')).toBeInTheDocument()
    expect(api.calls.some((call) => call.startsWith('GET /expense-claims') || call.startsWith('GET /employees/1'))).toBe(false)
  })

  it('shows an error with Retry when the lookup fails, and the record after retrying', async () => {
    let attempts = 0
    mockApi(routes(employeeUser, { [ME]: () => (++attempts === 1 ? fail(500, 'server_error', 'Down.') : ok(own)) }))
    const user = userEvent.setup()
    renderApp('/payroll/my-pay?entity=MCUK')
    expect(await screen.findByText('Could not load my employee record')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByTestId('employee-pay')).toBeInTheDocument()
  })

  it('shows the server refusal when the own record cannot be read', async () => {
    mockApi(routes(employeeUser, { [ME]: fail(403, 'forbidden', 'No.') }))
    renderApp('/payroll/my-pay?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
    expect(screen.queryByTestId('employee-pay')).not.toBeInTheDocument()
  })

  it('shows the API scope warning verbatim on My pay whenever pay is present', async () => {
    mockApi(routes(employeeUser, { [ME]: mine }))
    renderApp('/payroll/my-pay?entity=MCUK')
    const pay = await screen.findByTestId('employee-pay')
    expect(within(pay).getByTestId('scope-warning')).toHaveTextContent(BAR_G_SCOPE_WARNING)
  })

  it('shows the API scope warning text it is given, not a fixed sentence', async () => {
    mockApi(routes(employeeUser, { [ME]: ok({ ...own, scope_warning: 'Text from the API.' }) }))
    renderApp('/payroll/my-pay?entity=MCUK')
    expect(await screen.findByTestId('scope-warning')).toHaveTextContent('Text from the API.')
    expect(screen.queryByText(/outside the validated scope/)).not.toBeInTheDocument()
  })

  it('shows no scope warning when pay is hidden (a project manager)', async () => {
    mockApi(routes(pm, { 'GET /employees/150': ok({ ...employees[1], pay: null, pay_visible: false, annual_salary_minor: null, scope_warning: null }) }))
    renderApp('/payroll/employees/150?entity=MCUK')
    expect(await screen.findByText(/Pay details are not shown to you/)).toBeInTheDocument()
    expect(screen.queryByTestId('scope-warning')).not.toBeInTheDocument()
  })

  it('shows no scope warning for a payroll reader when the response carries none and the stored rule set has none', async () => {
    mockApi(routes(hr, { [RULES]: ok({ items: [], total: 0, scope_warning: null }), 'GET /employees/101': ok({ ...employeeDetail, scope_warning: null }) }))
    renderApp('/payroll/employees/101?entity=MCUK')
    await screen.findByTestId('employee-pay')
    expect(screen.queryByTestId('scope-warning')).not.toBeInTheDocument()
  })

  it('states on the employees pages that create, edit and salary change are API only, with no such button', async () => {
    mockApi(routes(hr, { 'GET /employees?company_id=1&limit=25&offset=0': ok({ items: employees, total: 2, pay_visible: true }), 'GET /employees/101': ok(employeeDetail) }))
    const first = renderApp('/payroll/employees?entity=MCUK')
    expect(await screen.findByTestId('employee-edit-statement')).toHaveTextContent(EMPLOYEE_EDIT_STATEMENT)
    expect(screen.queryByRole('button', { name: /add employee|new employee|edit|change salary/i })).not.toBeInTheDocument()
    first.unmount()
    renderApp('/payroll/employees/101?entity=MCUK')
    expect(await screen.findByTestId('employee-edit-statement')).toHaveTextContent('API only')
  })

  it('keeps every section for a payroll reader and lists My pay as well', async () => {
    mockApi(routes(hr, { 'GET /payroll-runs?company_id=1&limit=25&offset=0': ok({ items: [], total: 0 }) }))
    renderApp('/payroll?entity=MCUK')
    const sections = await screen.findByRole('navigation', { name: 'Payroll sections' })
    expect(within(sections).getAllByRole('link').map((link) => link.textContent)).toEqual(['Payroll runs', 'Employees', 'Workforce', 'Rule set', 'Liabilities and loans', 'My pay'])
  })
})
