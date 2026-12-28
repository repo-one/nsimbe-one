import axe from 'axe-core'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { AP_READ, makeTimesheet, projectManagerAp } from '../../test/apFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderD7 } from '../../test/renderD7'
import { makeMe } from '../../test/glFixtures'
import { formatMoney } from '../../services/money'
import type { Me } from '../../types/api'
import type { CostFlow, CostFlowJournal } from '../../types/workforce'
import { BAR_B_APPROVAL_DATE, BAR_B_ASSIGNMENT, BAR_B_CONTRACTOR, BAR_B_DISPUTE_REASON, BAR_B_DISPUTE_STATUS, BAR_B_FIGURES, BAR_B_HOURS, BAR_B_PAYMENT, BAR_B_RATE, BAR_B_SELF_BILL, BAR_B_TIMESHEET, hours2dp } from './barFixtureB'

const pounds = (minor: number) => formatMoney(minor, { code: 'GBP', symbol: '£', minor_units: 2 })
const num = (key: string) => BAR_B_FIGURES[key] as number
const q = 'entity=MCUK'
/** Reads timesheets, journals and project finance: every link of the cost flow is offered. */
const financeManager = makeMe(42, 'james.holloway', 'James Holloway', [...AP_READ, 'contractors.read', 'gl.journals.read', 'projects.finance.read'])
const TS = 71
const decided = () => makeTimesheet({ id: TS, status: 'partially_approved', hours_approved: '140.00', hours_approved_centi: 14000, hours_disputed: '20.00', hours_disputed_centi: 2000, allowed_actions: [] })
const routes = (me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> => ({ ...defaultRoutes(me), [`GET /timesheets/${TS}`]: ok(decided()), ...extra })
const FLOW = `GET /timesheets/${TS}/cost-flow`

/**
 * The scenario-B cost flow as the API returns it. Every figure, identifier and date that belongs to the bar is read from
 * `scenario-B.yaml` at run time (`barFixtureB.ts`); the account codes and ids of the journals are neutral and unrelated to the bar.
 */
const approved = num('approved_hours_payable_minor')
const journal = (id: number, number: string, glDate: string, lines: CostFlowJournal['lines']): CostFlowJournal => ({
  journal_id: id,
  journal_number: number,
  source: 'supplier_invoice',
  source_reference: null,
  gl_date: glDate,
  status: 'posted',
  description: 'Journal',
  total_debit_minor: approved,
  total_credit_minor: approved,
  lines,
})
const dims = { exchange_rate: '1.0000', currency_code: 'GBP', project: null, counterparty_type: null, counterparty_code: null, bank_ref: null }

const costFlow = (extra: Partial<CostFlow> = {}): CostFlow => ({
  timesheet: {
    id: TS,
    number: BAR_B_TIMESHEET.id,
    status: 'partially_approved',
    status_text: String(BAR_B_FIGURES.timesheet_status),
    period_start: BAR_B_TIMESHEET.period_start,
    period_end: BAR_B_TIMESHEET.period_end,
    submitted_date: BAR_B_TIMESHEET.submitted_date,
    approved_by_user_id: 44,
    approved_at: `${BAR_B_APPROVAL_DATE}T09:00:00Z`,
    dispute_reason: BAR_B_DISPUTE_REASON,
    assignment_number: BAR_B_ASSIGNMENT.id,
    contractor_code: BAR_B_CONTRACTOR.code,
    contractor_name: BAR_B_CONTRACTOR.name,
    project_code: 'ZZP',
    hourly_rate_minor: Number(BAR_B_RATE.hourly_rate_minor),
    currency_code: 'GBP',
  },
  hours: { submitted_centi: 0, approved_centi: 0, disputed_centi: 0, submitted: hours2dp(BAR_B_HOURS.submitted), approved: hours2dp(BAR_B_HOURS.approved), disputed: hours2dp(BAR_B_HOURS.disputed) },
  values: { submitted_value_not_posted_minor: num('submitted_value_not_posted_minor'), approved_hours_payable_minor: approved, disputed_value_not_posted_minor: num('disputed_value_not_posted_minor') },
  self_bill: { id: 310, number: BAR_B_SELF_BILL.id as string, status: 'approved', invoice_date: BAR_B_SELF_BILL.date as string, total_minor: approved, journal_id: 9201 },
  b_j1: journal(9201, 'AP-UK-2026-0900', BAR_B_SELF_BILL.date as string, [
    { line: 1, account: '5999', side: 'Dr', transaction_amount_minor: approved, functional_amount_minor: approved, ...dims, project: 'ZZP' },
    { line: 2, account: '2999', side: 'Cr', transaction_amount_minor: approved, functional_amount_minor: approved, ...dims, counterparty_type: 'contractor', counterparty_code: BAR_B_CONTRACTOR.code },
  ]),
  project_actual: {
    project_code: 'ZZP',
    as_at: BAR_B_PAYMENT.date as string,
    category: 'subcontract',
    lines: [{ project_code: 'ZZP', source: 'ledger', journal_id: 9201, journal_number: 'AP-UK-2026-0900', line_number: 1, account_code: '5999', gl_date: BAR_B_SELF_BILL.date as string, category: 'subcontract', counterparty_code: null, reference: BAR_B_SELF_BILL.id as string, description: 'Subcontract', amount_minor: approved }],
    from_this_timesheet_minor: num('project_lct_subcontractor_cost_minor'),
  },
  payment: { id: 330, number: BAR_B_PAYMENT.id as string, amount_minor: num('amount_paid_minor'), currency_code: 'GBP', payment_date: BAR_B_PAYMENT.date as string, batch_number: 'PB-UK-2026-0900', batch_status: 'released', journal_id: 9202 },
  b_j2: journal(9202, 'AP-UK-2026-0901', BAR_B_PAYMENT.date as string, [
    { line: 1, account: '2999', side: 'Dr', transaction_amount_minor: approved, functional_amount_minor: approved, ...dims, counterparty_type: 'contractor', counterparty_code: BAR_B_CONTRACTOR.code },
    { line: 2, account: '1999', side: 'Cr', transaction_amount_minor: approved, functional_amount_minor: approved, ...dims, bank_ref: BAR_B_PAYMENT.bank_line as string },
  ]),
  reconciliation: { approved_hours_x_rate_minor: approved, self_bill_total_minor: approved, journal_5200_line_minor: approved, project_actual_from_timesheet_minor: num('project_lct_subcontractor_cost_minor'), amount_paid_minor: num('amount_paid_minor'), reconciled: true, missing: [], difference_minor: 0 },
  disputed: {
    contingent_liability: { hours_disputed: hours2dp(BAR_B_HOURS.disputed), amount_minor: num('disputed_value_not_posted_minor'), currency_code: 'GBP', dispute_reason: BAR_B_DISPUTE_REASON, recognition: 'disclosed_not_provided', standard: 'IAS 37.86', statement: BAR_B_DISPUTE_STATUS },
    posted_5200_minor: approved,
    posted_5200_over_approved_minor: 0,
    payable_2100_over_approved_minor: 0,
    paid_over_approved_minor: 0,
    accrual_2150_entries: 0,
    has_no_books_effect: true,
  },
  journals_referencing: { count: 2, journal_ids: [9201, 9202] },
  figures: {
    hours_submitted: hours2dp(BAR_B_HOURS.submitted),
    hours_approved: hours2dp(BAR_B_HOURS.approved),
    hours_disputed: hours2dp(BAR_B_HOURS.disputed),
    submitted_value_not_posted_minor: num('submitted_value_not_posted_minor'),
    approved_hours_payable_minor: num('approved_hours_payable_minor'),
    disputed_value_not_posted_minor: num('disputed_value_not_posted_minor'),
    project_lct_subcontractor_cost_minor: num('project_lct_subcontractor_cost_minor'),
    amount_paid_minor: num('amount_paid_minor'),
    contractor_balance_after_payment_minor: num('contractor_balance_after_payment_minor'),
    timesheet_status: String(BAR_B_FIGURES.timesheet_status),
  },
  links: {
    timesheet: { type: 'timesheet', id: TS, number: BAR_B_TIMESHEET.id },
    self_bill: { type: 'supplier_invoice', id: 310, number: BAR_B_SELF_BILL.id as string },
    b_j1: { type: 'journal', id: 9201, number: 'AP-UK-2026-0900' },
    project_actual_costs: { type: 'project', id: 3, number: 'ZZP' },
    payment: { type: 'supplier_payment', id: 330, number: BAR_B_PAYMENT.id as string },
    b_j2: { type: 'journal', id: 9202, number: 'AP-UK-2026-0901' },
  },
  allowed_actions: [],
  note: 'Hours reach the ledger only through the approved self-billed invoice.',
  ...extra,
})

const narrow = () => vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }))

async function open(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole('button', { name: 'Show cost flow' }))
  return screen.findByTestId('wf-figures')
}

describe('timesheet cost flow (scenario B)', () => {
  it('is closed until asked for: the timesheet page makes no cost-flow request on its own', async () => {
    const server = mockApi(routes(financeManager, { [FLOW]: ok(costFlow()) }))
    renderD7(`/ap/timesheets/${TS}?${q}`)
    const button = await screen.findByRole('button', { name: 'Show cost flow' })
    expect(button).toHaveAttribute('aria-expanded', 'false')
    expect(screen.getByRole('heading', { name: 'Cost flow' })).toBeInTheDocument()
    expect(server.calls.some((call) => call.includes('cost-flow'))).toBe(false)
  })

  it('shows every one of the ten scenario-B figures under wf-b-<key>, with the values read from the bar at run time', async () => {
    mockApi(routes(financeManager, { [FLOW]: ok(costFlow()) }))
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await open(user)
    const keys = Object.keys(BAR_B_FIGURES)
    expect(keys).toHaveLength(10)
    for (const key of keys) {
      const value = BAR_B_FIGURES[key]
      const element = screen.getByTestId(`wf-b-${key}`)
      if (key.startsWith('hours_')) expect(element, key).toHaveTextContent(`${hours2dp(value as number)} h`)
      else if (key === 'timesheet_status') expect(element, key).toHaveTextContent(String(value))
      else expect(element, key).toHaveTextContent(pounds(value as number))
    }
    expect(screen.getByTestId('wf-b-submitted_value_not_posted_minor').parentElement).toHaveTextContent('Not posted')
    expect(screen.getByTestId('wf-b-disputed_value_not_posted_minor').parentElement).toHaveTextContent('Not posted and not payable')
  })

  it('links every step: self-bill, B-J1, the project costs page, the payment and B-J2', async () => {
    mockApi(routes(financeManager, { [FLOW]: ok(costFlow()), 'GET /projects?company_id=1': ok([]) }))
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await open(user)
    expect(screen.getByTestId('flow-link-self_bill')).toHaveAttribute('href', `/ap/invoices/310?${q}`)
    expect(screen.getByTestId('flow-link-self_bill')).toHaveTextContent(BAR_B_SELF_BILL.id as string)
    expect(within(screen.getByTestId('flow-link-b_j1')).getByRole('link')).toHaveAttribute('href', `/gl/journals/9201?${q}`)
    expect(within(screen.getByTestId('flow-link-project_actual_costs').closest('a') as HTMLElement).getByText(/Open the costs page of project ZZP/)).toBeInTheDocument()
    expect(screen.getByTestId('flow-link-project_actual_costs').closest('a')).toHaveAttribute('href', `/projects/3/costs?${q}`)
    expect(screen.getByTestId('flow-link-payment')).toHaveAttribute('href', `/ap/payment-batches?entity=MCUK&search=${BAR_B_PAYMENT.id}`)
    expect(within(screen.getByTestId('flow-link-b_j2')).getByRole('link')).toHaveAttribute('href', `/gl/journals/9202?${q}`)
    expect(within(screen.getByRole('list', { name: 'Cost flow steps' })).getAllByRole('listitem')).toHaveLength(6)
  })

  it('shows both journals with Dr and Cr in words, the amounts and the bank line', async () => {
    mockApi(routes(financeManager, { [FLOW]: ok(costFlow()) }))
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await open(user)
    const j1 = screen.getByTestId('flow-b_j1')
    const rows = within(j1).getAllByRole('row').slice(1)
    expect(rows[0]).toHaveTextContent('Dr (debit)')
    expect(rows[0]).toHaveTextContent(pounds(approved))
    expect(rows[1]).toHaveTextContent('Cr (credit)')
    expect(rows[1]).toHaveTextContent(`contractor ${BAR_B_CONTRACTOR.code}`)
    expect(j1).toHaveTextContent(`Total debits ${pounds(approved)} and total credits ${pounds(approved)}`)
    expect(screen.getByTestId('flow-b_j2')).toHaveTextContent(`Bank line ${BAR_B_PAYMENT.bank_line}`)
    const actual = screen.getByRole('table', { name: 'Project actual cost lines from this timesheet' })
    expect(actual).toHaveTextContent(pounds(approved))
    expect(actual).toHaveTextContent('Dr')
  })

  it('reconciles approved hours x rate = self-bill = journal line = project actual = amount paid, and says so', async () => {
    mockApi(routes(financeManager, { [FLOW]: ok(costFlow()) }))
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await open(user)
    for (const key of ['approved_hours_x_rate_minor', 'self_bill_total_minor', 'journal_5200_line_minor', 'project_actual_from_timesheet_minor', 'amount_paid_minor']) {
      expect(screen.getByTestId(`wf-recon-${key}`), key).toHaveTextContent(pounds(approved))
    }
    expect(screen.getByTestId('wf-recon-result')).toHaveTextContent('Reconciled: all five figures agree.')
  })

  it('discloses the disputed hours as a contingent liability, not provided, with the dispute reason, and shows they touch no books', async () => {
    mockApi(routes(financeManager, { [FLOW]: ok(costFlow()) }))
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await open(user)
    const box = screen.getByTestId('wf-disputed')
    expect(box).toHaveTextContent('contingent liability, disclosed and not provided')
    expect(screen.getByTestId('wf-contingent-statement')).toHaveTextContent(BAR_B_DISPUTE_STATUS)
    expect(box).toHaveTextContent(`${hours2dp(BAR_B_HOURS.disputed)} h disputed, valued at ${pounds(num('disputed_value_not_posted_minor'))}`)
    expect(box).toHaveTextContent('Recognition: disclosed, not provided (IAS 37.86)')
    expect(screen.getByTestId('wf-dispute-reason')).toHaveTextContent(BAR_B_DISPUTE_REASON)
    expect(screen.getByTestId('wf-no-books-effect')).toHaveTextContent('no journal line, ledger entry, accrual (0 entries in 2150), payable or payment exists for them')
    expect(screen.getByTestId('wf-note')).toHaveTextContent('Read-only: opening this view posts nothing')
    expect(screen.getByTestId('wf-note')).toHaveTextContent('2 journals reference this timesheet')
  })

  it('warns when the books carry more than the approved hours', async () => {
    const flow = costFlow()
    mockApi(routes(financeManager, { [FLOW]: ok(costFlow({ disputed: { ...flow.disputed, has_no_books_effect: false, posted_5200_over_approved_minor: 125000 } })) }))
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await open(user)
    expect(screen.getByTestId('wf-books-effect')).toHaveTextContent('The books carry more than the approved hours')
    expect(screen.queryByTestId('wf-no-books-effect')).not.toBeInTheDocument()
  })

  it('shows steps that have not happened as "Not yet", with nothing posted, and the reconciliation as not reconciled', async () => {
    const flow = costFlow()
    mockApi(
      routes(financeManager, {
        [FLOW]: ok(
          costFlow({
            self_bill: null,
            b_j1: null,
            b_j2: null,
            payment: null,
            project_actual: { ...flow.project_actual, lines: [], from_this_timesheet_minor: 0 },
            reconciliation: { approved_hours_x_rate_minor: approved, self_bill_total_minor: null, journal_5200_line_minor: null, project_actual_from_timesheet_minor: null, amount_paid_minor: null, reconciled: false, missing: ['self_bill', 'payment'], difference_minor: approved },
            figures: { ...flow.figures, project_lct_subcontractor_cost_minor: 0, amount_paid_minor: 0, contractor_balance_after_payment_minor: null },
            journals_referencing: { count: 0, journal_ids: [] },
            links: { ...flow.links, self_bill: null, b_j1: null, payment: null, b_j2: null, project_actual_costs: null },
          }),
        ),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await open(user)
    for (const name of ['self_bill', 'b_j1', 'project_actual', 'payment', 'b_j2']) expect(screen.getByTestId(`flow-step-${name}`)).toHaveAttribute('data-done', 'false')
    expect(screen.getByTestId('flow-step-timesheet')).toHaveAttribute('data-done', 'true')
    expect(screen.getByTestId('flow-step-b_j1')).toHaveTextContent('Nothing is posted until the self-billed invoice is approved.')
    expect(screen.getByTestId('flow-step-b_j2')).toHaveTextContent('Nothing is posted until the payment is made.')
    expect(screen.getByTestId('wf-recon-self_bill_total_minor')).toHaveTextContent('None yet')
    expect(screen.getByTestId('wf-recon-result')).toHaveTextContent('Not reconciled yet: self_bill, payment not available')
    expect(screen.getByTestId('wf-b-contractor_balance_after_payment_minor')).toHaveTextContent('Not known until the invoice is posted')
    expect(screen.queryByTestId('flow-link-self_bill')).not.toBeInTheDocument()
  })

  it('says no hours are disputed when none are', async () => {
    const flow = costFlow()
    mockApi(routes(financeManager, { [FLOW]: ok(costFlow({ disputed: { ...flow.disputed, contingent_liability: null } })) }))
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await open(user)
    expect(screen.getByTestId('wf-disputed')).toHaveTextContent('No hours are disputed on this timesheet.')
  })

  it('offers journal and project links only to a user who may open them', async () => {
    const reader = makeMe(61, 'ada.nyman', 'Ada Nyman', ['contractors.read'])
    mockApi(routes(reader, { [FLOW]: ok(costFlow()) }))
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await open(user)
    expect(within(screen.getByTestId('flow-link-b_j1')).queryByRole('link')).not.toBeInTheDocument()
    expect(screen.getByTestId('flow-link-b_j1')).toHaveTextContent('AP-UK-2026-0900')
    expect(screen.getByTestId('flow-link-project_actual_costs').closest('a')).toBeNull()
  })

  it('shows an error with Retry that really refetches', async () => {
    let attempts = 0
    const server = mockApi(routes(financeManager, { [FLOW]: () => (++attempts === 1 ? fail(500, 'server_error', 'The server stumbled.') : ok(costFlow())) }))
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Show cost flow' }))
    expect(await screen.findByText('Could not load the cost flow')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByTestId('wf-figures')).toBeInTheDocument()
    expect(server.count(FLOW)).toBe(2)
  })

  it('is restricted: without contractors.read the timesheet page asks for nothing', async () => {
    const nobody = makeMe(62, 'owen.price', 'Owen Price', [])
    const server = mockApi(routes(nobody))
    renderD7(`/ap/timesheets/${TS}?${q}`)
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('contractors.read')
    expect(server.calls.some((call) => call.includes('cost-flow'))).toBe(false)
  })

  it('opens by itself when the address ends #cost-flow, and closes again', async () => {
    mockApi(routes(financeManager, { [FLOW]: ok(costFlow()) }))
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}#cost-flow`)
    expect(await screen.findByTestId('wf-figures')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Hide cost flow' }))
    expect(screen.queryByTestId('wf-figures')).not.toBeInTheDocument()
  })

  it('is not offered while the hours are still being approved', async () => {
    mockApi(routes(projectManagerAp, { [`GET /timesheets/${TS}`]: ok(makeTimesheet({ id: TS, allowed_actions: ['approve', 'reject'] })) }))
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await screen.findByRole('form', { name: 'Approve timesheet' })
    expect(screen.queryByTestId('cost-flow-section')).not.toBeInTheDocument()
  })

  it('becomes cards below 768 px: journal lines are cards, there is no table', async () => {
    narrow()
    mockApi(routes(financeManager, { [FLOW]: ok(costFlow()) }))
    const user = userEvent.setup()
    renderD7(`/ap/timesheets/${TS}?${q}`)
    await open(user)
    const j1 = screen.getByTestId('flow-b_j1')
    expect(within(j1).getAllByTestId('list-card')).toHaveLength(2)
    expect(within(screen.getByTestId('cost-flow-section')).queryByRole('table')).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('wf-figures')).toBeInTheDocument())
  })

  it('has no serious or critical axe violation and no nested definition lists', async () => {
    mockApi(routes(financeManager, { [FLOW]: ok(costFlow()) }))
    const user = userEvent.setup()
    const { container } = renderD7(`/ap/timesheets/${TS}?${q}`)
    await open(user)
    expect(container.querySelectorAll('dl dl, dl > div > dl')).toHaveLength(0)
    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    const serious = results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
    expect(serious.map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.html.slice(0, 80)).join(' | ')}`)).toEqual([])
    expect(results.violations.filter((violation) => ['definition-list', 'dlitem', 'list', 'listitem'].includes(violation.id))).toEqual([])
  })
})
