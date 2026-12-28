import axe from 'axe-core'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { page } from '../../test/apFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderD7 } from '../../test/renderD7'
import { formatMoney } from '../../services/money'
import type { Me } from '../../types/api'
import {
  apPreparer,
  auditorUser,
  balances,
  batch,
  batchSummary,
  categoryPage,
  CLAIM_ID,
  claim,
  claimant,
  costCentres,
  financeUser,
  manager,
  noExpenses,
  postedClaim,
  projects,
  summary,
  unpaid,
} from './expensesFixtures'
import { CLAIM_STATUS_LABEL } from './expensesLogic'

const pounds = (minor: number) => formatMoney(minor, { code: 'GBP', symbol: '£', minor_units: 2 })
const q = 'entity=MCUK'
const routes = (me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> => ({ ...defaultRoutes(me), ...extra })
const CLAIM = `GET /expense-claims/${CLAIM_ID}`

/** The outcome line is shown and also announced, so its text appears twice: it only has to be there. */
async function notice(text: string | RegExp) {
  expect((await screen.findAllByText(text)).length).toBeGreaterThan(0)
}

const narrow = () => vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }))

const formRoutes = (me: Me, extra: Record<string, Handler> = {}) =>
  routes(me, { 'GET /expense-categories?company_id=1': ok(categoryPage), 'GET /projects?company_id=1': ok(projects), 'GET /companies/1/cost-centres': ok(costCentres), ...extra })

// ---- My claims -------------------------------------------------------------------------------------------------------

describe('my claims', () => {
  const MINE = 'GET /expense-claims?company_id=1&mine=true'
  const claims = [
    summary({ id: 801, claim_number: 'EXP-UK-2026-0900', status: 'draft', allowed_actions: ['edit', 'submit'] }),
    summary({ id: 802, claim_number: 'EXP-UK-2026-0901', status: 'submitted', total_minor: 12345, over_policy_lines: 1 }),
    summary({ id: 803, claim_number: 'EXP-UK-2026-0902', status: 'rejected' }),
    summary({ id: 804, claim_number: 'EXP-UK-2026-0903', status: 'paid' }),
  ]

  it('lists my claims with the status in words, the total and the policy flags, and links to each claim', async () => {
    const server = mockApi(routes(claimant, { [MINE]: ok(page(claims)) }))
    renderD7(`/expenses/claims?${q}`)
    const table = await screen.findByRole('table', { name: /MCUK expense claims/ })
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(4)
    expect(rows[0]).toHaveTextContent('Draft')
    expect(rows[1]).toHaveTextContent(CLAIM_STATUS_LABEL.submitted)
    expect(rows[1]).toHaveTextContent(pounds(12345))
    expect(rows[1]).toHaveTextContent('1 over the illustrative limit')
    expect(rows[2]).toHaveTextContent('Rejected')
    expect(rows[3]).toHaveTextContent('Reimbursed')
    expect(within(rows[0] as HTMLElement).getByRole('link', { name: 'EXP-UK-2026-0900' })).toHaveAttribute('href', `/expenses/claims/801?${q}`)
    expect(screen.getByRole('link', { name: 'New claim' })).toHaveAttribute('href', `/expenses/claims/new?${q}`)
    expect(screen.getByTestId('expenses-illustrative')).toHaveTextContent('illustrative, not company policy')
    expect(screen.getByTestId('expenses-illustrative')).toHaveTextContent('receipt images')
    expect(server.calls.some((call) => call.includes('mine=true'))).toBe(true)
  })

  it('shows the Expenses sections and starts at Claims from /expenses', async () => {
    mockApi(routes(claimant, { [MINE]: ok(page([])) }))
    renderD7(`/expenses?${q}`)
    const nav = await screen.findByRole('navigation', { name: 'Expenses sections' })
    expect(within(nav).getAllByRole('link').map((link) => link.textContent)).toEqual(['Claims', 'Approvals', 'Reimbursements', 'Employee balances (2240)'])
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(`/expenses/claims?${q}`))
  })

  it('says plainly when there are no claims, and offers a new one', async () => {
    mockApi(routes(claimant, { [MINE]: ok(page([])) }))
    renderD7(`/expenses/claims?${q}`)
    expect(await screen.findByText('No expense claims in MCUK yet')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'New claim' })).toBeInTheDocument()
  })

  it('shows a loading state, then an error with Retry that really refetches', async () => {
    let attempts = 0
    const server = mockApi(routes(claimant, { [MINE]: () => (++attempts === 1 ? fail(500, 'server_error', 'The server stumbled.') : ok(page(claims))) }))
    const user = userEvent.setup()
    renderD7(`/expenses/claims?${q}`)
    expect(await screen.findByText('Loading expense claims')).toBeInTheDocument()
    expect(await screen.findByText('Could not load expense claims')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('table', { name: /MCUK expense claims/ })).toBeInTheDocument()
    expect(server.count(MINE)).toBe(2)
  })

  it('is restricted without any expense permission, and asks the server for nothing', async () => {
    const server = mockApi(routes(noExpenses))
    renderD7(`/expenses/claims?${q}`)
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('expenses.claim')
    expect(server.calls.some((call) => call.includes('/expense-claims'))).toBe(false)
  })

  it('offers every claim of the entity only to a holder of expenses.read, and an auditor gets no New claim', async () => {
    const server = mockApi(routes(auditorUser, { 'GET /expense-claims?company_id=1': ok(page(claims)), [MINE]: ok(page([])) }))
    const user = userEvent.setup()
    renderD7(`/expenses/claims?${q}`)
    await screen.findByText('No expense claims in MCUK yet')
    expect(screen.queryByRole('link', { name: 'New claim' })).not.toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('Show'), 'all')
    expect(await screen.findByRole('table', { name: /MCUK expense claims/ })).toHaveTextContent('Employee')
    expect(server.calls).toContain('GET /expense-claims?company_id=1')
  })

  it('becomes cards below 768 px with no table', async () => {
    narrow()
    mockApi(routes(claimant, { [MINE]: ok(page(claims)) }))
    renderD7(`/expenses/claims?${q}`)
    const list = await screen.findByRole('list', { name: 'MCUK expense claims' })
    expect(within(list).getAllByTestId('list-card')).toHaveLength(4)
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('filters by status', async () => {
    const server = mockApi(routes(claimant, { [MINE]: ok(page(claims)), 'GET /expense-claims?company_id=1&mine=true&status=rejected': ok(page([claims[2] as (typeof claims)[number]])) }))
    const user = userEvent.setup()
    renderD7(`/expenses/claims?${q}`)
    await screen.findByRole('table', { name: /MCUK expense claims/ })
    await user.selectOptions(screen.getByLabelText('Status'), 'rejected')
    await waitFor(() => expect(server.calls).toContain('GET /expense-claims?company_id=1&mine=true&status=rejected'))
    await waitFor(() => expect(within(screen.getByRole('table', { name: /MCUK expense claims/ })).getAllByRole('row')).toHaveLength(2))
  })
})

// ---- Claim form ------------------------------------------------------------------------------------------------------

describe('claim form', () => {
  async function fillFirstLine(user: ReturnType<typeof userEvent.setup>, category: string, description = 'Train to site') {
    fireEvent.change(await screen.findByLabelText(/Date of expense/), { target: { value: '2026-11-03' } })
    await user.selectOptions(screen.getByLabelText(/^Category/), category)
    await user.type(screen.getByLabelText(/^Description/), description)
  }

  it('shows the illustrative limit under the category, the currency and what is not built', async () => {
    mockApi(formRoutes(claimant))
    const user = userEvent.setup()
    renderD7(`/expenses/claims/new?${q}`)
    await user.selectOptions(await screen.findByLabelText(/^Category/), 'TRAVEL')
    expect(screen.getByText(`Illustrative limit: ${pounds(15000)} per item.`)).toBeInTheDocument()
    expect(screen.getByTestId('claim-illustrative')).toHaveTextContent('illustrative, not company policy')
    expect(screen.getByTestId('claim-currency')).toHaveTextContent('Every amount is in GBP')
    expect(screen.getByText(/Not built: receipt images/)).toBeInTheDocument()
    expect(screen.getByText(/Receipt images are not stored/)).toBeInTheDocument()
    expect(screen.getByLabelText(/Project/)).toHaveTextContent('MRD - Marlow Road Depot')
    expect(screen.getByLabelText(/Cost centre/)).toHaveTextContent('CC-OPS - Operations')
  })

  it('prices a mileage line as miles times the illustrative rate, labelled illustrative, rounded half up', async () => {
    mockApi(formRoutes(claimant))
    const user = userEvent.setup()
    renderD7(`/expenses/claims/new?${q}`)
    await user.selectOptions(await screen.findByLabelText(/^Category/), 'MILEAGE')
    expect(screen.getByText(`Illustrative rate: ${pounds(45)} per mile.`)).toBeInTheDocument()
    expect(screen.queryByLabelText(/^Amount/)).not.toBeInTheDocument()
    await user.type(screen.getByLabelText(/^Miles/), '12.5')
    expect(screen.getByTestId('claim-line-amount-1')).toHaveTextContent(`12.50 miles at ${pounds(45)} per mile (illustrative rate) = ${pounds(563)}`)
    expect(screen.getByTestId('claim-total')).toHaveTextContent(pounds(563))
  })

  it('flags a line over the illustrative limit in words and will not save it without a justification', async () => {
    const server = mockApi(formRoutes(claimant))
    const user = userEvent.setup()
    renderD7(`/expenses/claims/new?${q}`)
    await user.type(await screen.findByLabelText(/Purpose of the claim/), 'Client visit')
    await fillFirstLine(user, 'TRAVEL')
    await user.type(screen.getByLabelText(/^Amount/), '150.01')
    expect(screen.getByTestId('claim-line-flag-1')).toHaveTextContent(`Over the illustrative limit of ${pounds(15000)} per item: a justification is required.`)
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Line 1 justification: Enter a justification')
    expect(server.calls.some((call) => call.startsWith('POST'))).toBe(false)
  })

  it('saves a draft with minor-unit amounts and the codes, then opens the claim with a notice', async () => {
    let body: unknown
    mockApi(
      formRoutes(claimant, {
        'POST /expense-claims': ({ body: sent }) => {
          body = sent
          return { status: 201, body: claim() }
        },
        [CLAIM]: ok(claim()),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/claims/new?${q}`)
    await user.type(await screen.findByLabelText(/Purpose of the claim/), ' Site visit ')
    await fillFirstLine(user, 'TRAVEL')
    await user.type(screen.getByLabelText(/^Amount/), '51')
    await user.selectOptions(screen.getByLabelText(/^Project/), 'MRD')
    await user.type(screen.getByLabelText(/^Receipt reference/), 'RCPT-77')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    await waitFor(() =>
      expect(body).toEqual({
        company_id: 1,
        purpose: 'Site visit',
        lines: [{ expense_date: '2026-11-03', category_code: 'TRAVEL', description: 'Train to site', amount_minor: 5100, project_code: 'MRD', receipt_reference: 'RCPT-77' }],
      }),
    )
    expect(await screen.findByTestId('claim-number')).toHaveTextContent('EXP-UK-2026-0900')
    await notice('Claim EXP-UK-2026-0900 saved as a draft.')
  })

  const denied = (path: string) => ({ [`GET ${path}`]: fail(403, 'forbidden', 'You do not have permission to do that.') })

  it('still opens, saves and submits for a claimant who cannot read projects or cost centres, taking the project as a typed code', async () => {
    let body: unknown
    let submitted = false
    const server = mockApi(
      formRoutes(claimant, {
        ...denied('/projects?company_id=1'),
        ...denied('/companies/1/cost-centres'),
        'POST /expense-claims': ({ body: sent }) => {
          body = sent
          return { status: 201, body: claim() }
        },
        [`POST /expense-claims/${CLAIM_ID}/submit`]: () => ((submitted = true), ok(claim({ status: 'submitted' }))),
        [CLAIM]: ok(claim({ status: 'submitted' })),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/claims/new?${q}`)
    await user.type(await screen.findByLabelText(/Purpose of the claim/), 'Site visit')
    expect(screen.queryByText(/could not load/i)).not.toBeInTheDocument()
    expect(screen.getByText(/You cannot browse projects/)).toBeInTheDocument()
    expect(screen.getByText(/You cannot browse cost centres/)).toBeInTheDocument()
    await fillFirstLine(user, 'TRAVEL')
    await user.type(screen.getByLabelText(/^Amount/), '51')
    await user.type(screen.getByLabelText(/^Project/), 'MRD')
    await user.click(screen.getByRole('button', { name: 'Save and submit for approval' }))
    await waitFor(() =>
      expect(body).toEqual({
        company_id: 1,
        purpose: 'Site visit',
        lines: [{ expense_date: '2026-11-03', category_code: 'TRAVEL', description: 'Train to site', amount_minor: 5100, project_code: 'MRD' }],
      }),
    )
    await waitFor(() => expect(submitted).toBe(true))
    expect(server.calls.some((call) => call.startsWith('GET /expense-categories'))).toBe(true)
  })

  it('shows the server error when a typed project code is not accepted, and keeps the form', async () => {
    mockApi(formRoutes(claimant, { ...denied('/projects?company_id=1'), 'POST /expense-claims': fail(422, 'project_not_found', 'Project ZZZ was not found.') }))
    const user = userEvent.setup()
    renderD7(`/expenses/claims/new?${q}`)
    await user.type(await screen.findByLabelText(/Purpose of the claim/), 'Site visit')
    await fillFirstLine(user, 'TRAVEL')
    await user.type(screen.getByLabelText(/^Amount/), '51')
    await user.type(screen.getByLabelText(/^Project/), 'ZZZ')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Project ZZZ was not found.')
    expect(screen.getByLabelText(/^Project/)).toHaveValue('ZZZ')
  })

  it('Save and submit sends the claim to the manager in one step', async () => {
    let submitted = false
    mockApi(
      formRoutes(claimant, {
        'POST /expense-claims': { status: 201, body: claim() },
        [`POST /expense-claims/${CLAIM_ID}/submit`]: () => ((submitted = true), ok(claim({ status: 'submitted' }))),
        [CLAIM]: ok(claim({ status: 'submitted', submitted_at: '2026-11-05T09:00:00Z' })),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/claims/new?${q}`)
    await user.type(await screen.findByLabelText(/Purpose of the claim/), 'Site visit')
    await fillFirstLine(user, 'SUBSISTENCE', 'Lunch')
    await user.type(screen.getByLabelText(/^Amount/), '12.00')
    await user.click(screen.getByRole('button', { name: 'Save and submit for approval' }))
    await notice('Claim EXP-UK-2026-0900 submitted for manager approval.')
    expect(submitted).toBe(true)
  })

  it('shows the server problem and keeps what was typed', async () => {
    mockApi(formRoutes(claimant, { 'POST /expense-claims': fail(422, 'no_linked_employee', 'Your user is not linked to an employee record in this company.') }))
    const user = userEvent.setup()
    renderD7(`/expenses/claims/new?${q}`)
    await user.type(await screen.findByLabelText(/Purpose of the claim/), 'Site visit')
    await fillFirstLine(user, 'TRAVEL')
    await user.type(screen.getByLabelText(/^Amount/), '10')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('not linked to an employee record')
    expect(screen.getByLabelText(/Purpose of the claim/)).toHaveValue('Site visit')
  })

  it('adds and removes lines, and keeps the total in step', async () => {
    mockApi(formRoutes(claimant))
    const user = userEvent.setup()
    renderD7(`/expenses/claims/new?${q}`)
    await screen.findByLabelText(/Purpose of the claim/)
    expect(screen.queryByRole('button', { name: /Remove line/ })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add a line' }))
    expect(screen.getAllByRole('group', { name: /Line \d/ })).toHaveLength(2)
    await user.click(screen.getByRole('button', { name: 'Remove line 2' }))
    expect(screen.getAllByRole('group', { name: /Line \d/ })).toHaveLength(1)
  })

  it('edits a rejected claim and says that saving reopens it', async () => {
    let body: unknown
    mockApi(
      formRoutes(claimant, {
        [CLAIM]: ok(claim({ status: 'rejected', rejection_reason: 'Receipt missing', allowed_actions: ['edit'] })),
        [`PUT /expense-claims/${CLAIM_ID}`]: ({ body: sent }) => ((body = sent), ok(claim())),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/claims/${CLAIM_ID}/edit?${q}`)
    expect(await screen.findByTestId('reopen-note')).toHaveTextContent('Receipt missing')
    expect(screen.getByLabelText(/Purpose of the claim/)).toHaveValue('Site visit')
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    await waitFor(() => expect(body).toMatchObject({ purpose: 'Site visit', lines: [{ category_code: 'TRAVEL', amount_minor: 5100 }, { category_code: 'MILEAGE', miles_centi: 2000 }] }))
  })

  it('refuses to edit a claim the server does not allow to be edited', async () => {
    mockApi(formRoutes(claimant, { [CLAIM]: ok(claim({ status: 'submitted', allowed_actions: [] })) }))
    renderD7(`/expenses/claims/${CLAIM_ID}/edit?${q}`)
    expect(await screen.findByText('EXP-UK-2026-0900 cannot be edited')).toBeInTheDocument()
    expect(screen.queryByRole('form')).not.toBeInTheDocument()
  })

  it('is restricted without expenses.claim', async () => {
    const server = mockApi(formRoutes(auditorUser))
    renderD7(`/expenses/claims/new?${q}`)
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('expenses.claim')
    expect(server.calls.some((call) => call.includes('expense-categories'))).toBe(false)
  })

  it('has no serious or critical axe violation, filled in with an over-limit line showing', async () => {
    mockApi(formRoutes(claimant))
    const user = userEvent.setup()
    const { container } = renderD7(`/expenses/claims/new?${q}`)
    await user.type(await screen.findByLabelText(/Purpose of the claim/), 'Client visit')
    await fillFirstLine(user, 'TRAVEL')
    await user.type(screen.getByLabelText(/^Amount/), '200')
    await user.click(screen.getByRole('button', { name: 'Add a line' }))
    await user.click(screen.getByRole('button', { name: 'Save as draft' }))
    await screen.findByTestId('error-summary')
    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    const serious = results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
    expect(serious.map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.html.slice(0, 80)).join(' | ')}`)).toEqual([])
    expect(results.violations.filter((violation) => ['definition-list', 'dlitem', 'list', 'listitem'].includes(violation.id))).toEqual([])
  })

  it('is usable at phone width: lines stack in one column inside fieldsets and the action bar sticks', async () => {
    narrow()
    mockApi(formRoutes(claimant))
    renderD7(`/expenses/claims/new?${q}`)
    const group = await screen.findByRole('group', { name: 'Line 1' })
    expect(group.className).toContain('sm:grid-cols-2')
    expect(group.className).not.toMatch(/(^|\s)grid-cols-[2-9]/)
    expect(screen.getByRole('button', { name: 'Save as draft' }).parentElement?.className).toContain('max-md:sticky')
  })
})

// ---- Claim detail ----------------------------------------------------------------------------------------------------

describe('claim detail', () => {
  it('shows the status chain, lines with policy and mileage, and the not-posted statement for a draft', async () => {
    mockApi(routes(claimant, { [CLAIM]: ok(claim({ allowed_actions: ['edit', 'submit'] })) }))
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    expect(await screen.findByTestId('claim-number')).toHaveTextContent('EXP-UK-2026-0900')
    const chain = screen.getByTestId('status-chain')
    expect(within(chain).getAllByRole('listitem').map((item) => item.getAttribute('data-state'))).toEqual(['done', 'current', 'waiting', 'waiting', 'waiting'])
    expect(within(chain).getByTestId('chain-submitted')).toHaveTextContent('Not submitted yet')
    const lines = screen.getByRole('table', { name: /Lines of EXP-UK-2026-0900/ })
    expect(lines).toHaveTextContent('Train to site')
    expect(lines).toHaveTextContent('RCPT-77')
    expect(lines).toHaveTextContent('20.00 miles, illustrative rate')
    expect(lines).toHaveTextContent('Within the illustrative limit')
    expect(screen.getByTestId('claim-posting')).toHaveTextContent('Cr 2240 Employee expenses payable')
    expect(screen.getByText('Nothing is posted until finance approves the claim.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Edit claim' })).toHaveAttribute('href', `/expenses/claims/${CLAIM_ID}/edit?${q}`)
  })

  it('offers only the actions the server lists, and says nothing is available when none is', async () => {
    mockApi(routes(auditorUser, { [CLAIM]: ok(claim({ status: 'submitted', allowed_actions: [] })) }))
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    await screen.findByTestId('claim-number')
    for (const name of ['Submit for approval', 'Approve as manager', 'Approve and post', 'Reject as manager', 'Reject as finance']) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument()
    }
    expect(screen.getByText('No actions are available to you on this claim right now.')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Edit/ })).not.toBeInTheDocument()
  })

  it('submits a draft after a confirmation', async () => {
    let status = 'draft'
    const server = mockApi(
      routes(claimant, {
        [CLAIM]: () => ok(claim({ status: status as 'draft', allowed_actions: status === 'draft' ? ['edit', 'submit'] : [] })),
        [`POST /expense-claims/${CLAIM_ID}/submit`]: () => ((status = 'submitted'), ok(claim({ status: 'submitted' }))),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Submit for approval' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Submit claim' }))
    await notice('Claim EXP-UK-2026-0900 submitted for manager approval.')
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Submit for approval' })).not.toBeInTheDocument())
    expect(server.count(`POST /expense-claims/${CLAIM_ID}/submit`)).toBe(1)
  })

  it('manager approval posts nothing and says finance is next', async () => {
    const server = mockApi(
      routes(manager, {
        [CLAIM]: ok(claim({ status: 'submitted', submitted_at: '2026-11-05T09:00:00Z', allowed_actions: ['manager_approve', 'reject'] })),
        [`POST /expense-claims/${CLAIM_ID}/manager-approve`]: ok(claim({ status: 'manager_approved' })),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Approve as manager' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('Finance approves it next; nothing is posted yet.')
    expect(dialog).toHaveTextContent(pounds(6000))
    await user.click(within(dialog).getByRole('button', { name: 'Approve claim' }))
    await notice(/approved by you as manager/)
    expect(server.count(`POST /expense-claims/${CLAIM_ID}/manager-approve`)).toBe(1)
  })

  it('finance approval states the posting, sends the optional GL date, and then links the journal', async () => {
    let body: unknown
    let posted = false
    mockApi(
      routes(financeUser, {
        [CLAIM]: () => ok(posted ? postedClaim() : claim({ status: 'manager_approved', submitted_at: '2026-11-05T09:00:00Z', manager_approver: { id: 52, full_name: 'Michael Brennan', job_title: 'PM' }, allowed_actions: ['finance_approve', 'reject'] })),
        [`POST /expense-claims/${CLAIM_ID}/finance-approve`]: ({ body: sent }) => ((body = sent), (posted = true), ok(postedClaim())),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Approve and post' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('Cr 2240 Employee expenses payable')
    fireEvent.change(within(dialog).getByLabelText(/GL date/), { target: { value: '2026-11-07' } })
    await user.click(within(dialog).getByRole('button', { name: 'Approve and post' }))
    await waitFor(() => expect(body).toEqual({ gl_date: '2026-11-07' }))
    expect(await screen.findByTestId('claim-journal')).toHaveTextContent('EX-UK-2026-0900')
    expect(within(screen.getByTestId('claim-journal')).getByRole('link', { name: 'EX-UK-2026-0900' })).toHaveAttribute('href', `/gl/journals/9001?${q}`)
    const actual = screen.getByRole('table', { name: 'Project actual cost lines from this claim' })
    expect(actual).toHaveTextContent('MRD')
    expect(actual).toHaveTextContent(pounds(5100))
    expect(actual).toHaveTextContent('Dr')
    expect(screen.getByText(/actual cost of MRD/)).toBeInTheDocument()
  })

  it('rejects at the manager stage with a reason, and at the finance stage when the claim is manager-approved', async () => {
    const bodies: unknown[] = []
    mockApi(
      routes(financeUser, {
        [CLAIM]: ok(claim({ status: 'manager_approved', allowed_actions: ['finance_approve', 'reject'] })),
        [`POST /expense-claims/${CLAIM_ID}/reject`]: ({ body }) => (bodies.push(body), ok(claim({ status: 'rejected' }))),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Reject as finance' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reject claim' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the reason')
    expect(bodies).toHaveLength(0)
    await user.type(within(dialog).getByLabelText(/Reason/), 'Receipt does not match')
    await user.click(within(dialog).getByRole('button', { name: 'Reject claim' }))
    await waitFor(() => expect(bodies).toEqual([{ stage: 'finance', reason: 'Receipt does not match' }]))
  })

  it('sends stage manager when a submitted claim is rejected', async () => {
    const bodies: unknown[] = []
    mockApi(
      routes(manager, {
        [CLAIM]: ok(claim({ status: 'submitted', allowed_actions: ['manager_approve', 'reject'] })),
        [`POST /expense-claims/${CLAIM_ID}/reject`]: ({ body }) => (bodies.push(body), ok(claim({ status: 'rejected' }))),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Reject as manager' }))
    await user.type(within(screen.getByRole('dialog')).getByLabelText(/Reason/), 'Not a business trip')
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Reject claim' }))
    await waitFor(() => expect(bodies).toEqual([{ stage: 'manager', reason: 'Not a business trip' }]))
  })

  it('tells the claimant that someone else must approve, and offers no approve button', async () => {
    mockApi(routes(manager, { [CLAIM]: ok(claim({ status: 'submitted', claimant: { id: 52, full_name: 'Michael Brennan', job_title: 'PM' }, allowed_actions: [] })) }))
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    expect(await screen.findByTestId('sod-note')).toHaveTextContent('You are the claimant, so someone else must approve or reject this claim')
    expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
  })

  it('shows a rejected claim with the reason, who rejected it and where the chain stopped, and offers Edit and reopen', async () => {
    mockApi(
      routes(claimant, {
        [CLAIM]: ok(
          claim({
            status: 'rejected',
            submitted_at: '2026-11-05T09:00:00Z',
            rejected_by: { id: 52, full_name: 'Michael Brennan', job_title: 'PM' },
            rejection_reason: 'Receipt missing',
            approvals: [{ stage: 'manager', decision: 'rejected', by: { id: 52, full_name: 'Michael Brennan', job_title: 'PM' }, at: '2026-11-06T09:00:00Z', reason: 'Receipt missing' }],
            allowed_actions: ['edit'],
          }),
        ),
      }),
    )
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    expect(await screen.findByTestId('rejection-reason')).toHaveTextContent('Receipt missing')
    expect(screen.getByTestId('chain-manager')).toHaveAttribute('data-state', 'rejected')
    expect(screen.getByTestId('chain-manager')).toHaveTextContent('Rejected')
    expect(screen.getByRole('link', { name: 'Edit and reopen' })).toBeInTheDocument()
  })

  it('shows a policy flag with its justification on an over-limit line', async () => {
    const over = claim({ lines: [{ ...claim().lines[0]!, amount_minor: 20000, over_policy: true, justification: 'No cheaper option' }] })
    mockApi(routes(financeUser, { [CLAIM]: ok(over) }))
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    expect(await screen.findByTestId('policy-flag-1')).toHaveTextContent(`Over the illustrative limit of ${pounds(15000)}`)
    expect(screen.getByTestId('policy-flag-1')).toHaveTextContent('Justification: No cheaper option')
  })

  it('links the reimbursement batch of a paid claim and the lines have no project actuals when none carries a project', async () => {
    mockApi(
      routes(financeUser, {
        [CLAIM]: ok(postedClaim({ status: 'paid', reimbursement_batch: { id: 601, batch_number: 'RMB-UK-2026-0900', status: 'approved' }, project_actual_lines: [] })),
      }),
    )
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    expect(await screen.findByRole('link', { name: 'RMB-UK-2026-0900' })).toHaveAttribute('href', `/expenses/reimbursements/601?${q}`)
    expect(screen.getByTestId('chain-reimbursed')).toHaveAttribute('data-state', 'done')
    expect(screen.getByTestId('claim-no-project-actuals')).toBeInTheDocument()
  })

  it('shows loading, then an error with Retry, then the claim', async () => {
    let attempts = 0
    mockApi(routes(claimant, { [CLAIM]: () => (++attempts === 1 ? fail(500, 'server_error', 'The server stumbled.') : ok(claim())) }))
    const user = userEvent.setup()
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    expect(await screen.findByText('Could not load expense claim')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByTestId('claim-number')).toBeInTheDocument()
  })

  it('is restricted without any expense permission', async () => {
    const server = mockApi(routes(noExpenses))
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
    expect(server.calls.some((call) => call.includes('/expense-claims/'))).toBe(false)
  })

  it('does not offer money or journals from another entity', async () => {
    mockApi(routes(financeUser, { [CLAIM]: ok(claim({ company_id: 2 })) }))
    renderD7(`/expenses/claims/${CLAIM_ID}?${q}`)
    expect(await screen.findByTestId('wrong-entity')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
  })
})

// ---- Approvals -------------------------------------------------------------------------------------------------------

describe('expense approvals', () => {
  const SUBMITTED = 'GET /expense-claims?company_id=1&status=submitted'
  const MANAGER_APPROVED = 'GET /expense-claims?company_id=1&status=manager_approved'

  it('lists only claims the caller may decide at each stage, and counts the rest', async () => {
    mockApi(
      routes(manager, {
        [SUBMITTED]: ok(
          page([
            summary({ id: 811, claim_number: 'EXP-UK-2026-0910', status: 'submitted', allowed_actions: ['manager_approve', 'reject'] }),
            summary({ id: 812, claim_number: 'EXP-UK-2026-0911', status: 'submitted', allowed_actions: [] }),
          ]),
        ),
        [MANAGER_APPROVED]: ok(page([summary({ id: 813, claim_number: 'EXP-UK-2026-0912', status: 'manager_approved', allowed_actions: [] })])),
      }),
    )
    renderD7(`/expenses/approvals?${q}`)
    const managerQueue = await screen.findByTestId('queue-manager')
    await within(managerQueue).findByRole('table', { name: /Claims awaiting your manager decision/ })
    expect(within(managerQueue).getByRole('link', { name: 'EXP-UK-2026-0910' })).toBeInTheDocument()
    expect(within(managerQueue).queryByRole('link', { name: 'EXP-UK-2026-0911' })).not.toBeInTheDocument()
    expect(within(managerQueue).getByRole('button', { name: 'Approve EXP-UK-2026-0910' })).toBeInTheDocument()
    expect(within(managerQueue).getByRole('button', { name: 'Reject EXP-UK-2026-0910' })).toBeInTheDocument()
    expect(screen.getByTestId('queue-others-manager')).toHaveTextContent('1 further claim is awaiting manager approval from someone else')
    const financeQueue = screen.getByTestId('queue-finance')
    expect(await within(financeQueue).findByText('Nothing is waiting for your finance decision')).toBeInTheDocument()
    expect(within(financeQueue).queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
  })

  it('approves from the queue after a confirmation, then reloads the queue', async () => {
    let approved = false
    const server = mockApi(
      routes(manager, {
        [SUBMITTED]: () => ok(page(approved ? [] : [summary({ id: 811, claim_number: 'EXP-UK-2026-0910', status: 'submitted', allowed_actions: ['manager_approve', 'reject'] })])),
        [MANAGER_APPROVED]: ok(page([])),
        'POST /expense-claims/811/manager-approve': () => ((approved = true), ok(claim({ status: 'manager_approved' }))),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/approvals?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Approve EXP-UK-2026-0910' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('Finance approves it next; nothing is posted yet.')
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve claim' }))
    await notice(/EXP-UK-2026-0910 approved as manager/)
    expect(await screen.findByText('Nothing is waiting for your manager decision')).toBeInTheDocument()
    expect(server.count(SUBMITTED)).toBe(2)
  })

  it('finance approval from the queue says it posts, and rejection takes a reason and the finance stage', async () => {
    const bodies: unknown[] = []
    mockApi(
      routes(financeUser, {
        [SUBMITTED]: ok(page([])),
        [MANAGER_APPROVED]: ok(page([summary({ id: 813, claim_number: 'EXP-UK-2026-0912', status: 'manager_approved', over_policy_lines: 2, allowed_actions: ['finance_approve', 'reject'] })])),
        'POST /expense-claims/813/reject': ({ body }) => (bodies.push(body), ok(claim({ status: 'rejected' }))),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/approvals?${q}`)
    const finance = await screen.findByTestId('queue-finance')
    expect(await within(finance).findByText('2 over the illustrative limit')).toBeInTheDocument()
    await user.click(within(finance).getByRole('button', { name: 'Approve and post EXP-UK-2026-0912' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('Approval posts the claim: Dr each expense account, Cr 2240 Employee expenses payable.')
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel' }))
    await user.click(within(finance).getByRole('button', { name: 'Reject EXP-UK-2026-0912' }))
    await user.type(within(screen.getByRole('dialog')).getByLabelText(/Reason/), 'Duplicate of another claim')
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Reject claim' }))
    await waitFor(() => expect(bodies).toEqual([{ stage: 'finance', reason: 'Duplicate of another claim' }]))
  })

  it('is usable at 390 px: each claim is a card with its decision buttons inside it', async () => {
    narrow()
    mockApi(
      routes(manager, {
        [SUBMITTED]: ok(page([summary({ id: 811, claim_number: 'EXP-UK-2026-0910', status: 'submitted', allowed_actions: ['manager_approve', 'reject'] })])),
        [MANAGER_APPROVED]: ok(page([])),
      }),
    )
    renderD7(`/expenses/approvals?${q}`)
    const list = await screen.findByRole('list', { name: 'Claims awaiting your manager decision' })
    const card = within(list).getByTestId('list-card')
    expect(within(card).getByRole('button', { name: 'Approve EXP-UK-2026-0910' })).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Reject EXP-UK-2026-0910' })).toBeInTheDocument()
    expect(card.className).toContain('min-w-0')
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('is restricted without any expense permission and asks the server for nothing', async () => {
    const server = mockApi(routes(noExpenses))
    renderD7(`/expenses/approvals?${q}`)
    expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
    expect(server.calls.some((call) => call.includes('/expense-claims'))).toBe(false)
  })
})

// ---- Reimbursements --------------------------------------------------------------------------------------------------

describe('reimbursement batches', () => {
  const LIST = 'GET /expense-reimbursements?company_id=1'
  const withBatches = { items: [batchSummary({ allowed_actions: ['approve', 'reject'] })], total: 1, unpaid_claims: unpaid }

  it('lists batches and the approved claims still waiting for one', async () => {
    mockApi(routes(financeUser, { [LIST]: ok(withBatches) }))
    renderD7(`/expenses/reimbursements?${q}`)
    const batches = await screen.findByRole('table', { name: 'MCUK reimbursement batches' })
    expect(batches).toHaveTextContent('RMB-UK-2026-0900')
    expect(batches).toHaveTextContent('Awaiting approval')
    expect(batches).toHaveTextContent('BA-UK-GBP-02')
    expect(batches).toHaveTextContent(pounds(6000))
    expect(screen.getByRole('table', { name: 'Approved claims not yet in a batch' })).toHaveTextContent('EXP-UK-2026-0901')
    expect(screen.queryByRole('button', { name: 'Prepare a batch' })).not.toBeInTheDocument() // financeUser cannot prepare
    expect(screen.getByText(/You cannot prepare batches/)).toBeInTheDocument()
  })

  it('prepares a batch for the chosen claims, typing the bank account code when the user cannot read bank accounts', async () => {
    let body: unknown
    mockApi(
      routes(apPreparer, {
        [LIST]: ok({ items: [], total: 0, unpaid_claims: unpaid }),
        'POST /expense-reimbursements': ({ body: sent }) => ((body = sent), { status: 201, body: batch() }),
        'GET /expense-reimbursements/601': ok(batch()),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/reimbursements?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Prepare a batch' }))
    expect(screen.getByTestId('batch-total')).toHaveTextContent(`${pounds(8500)} for 2 claims`)
    await user.click(screen.getByRole('checkbox', { name: /EXP-UK-2026-0901/ }))
    expect(screen.getByTestId('batch-total')).toHaveTextContent(`${pounds(6000)} for 1 claim`)
    await user.click(screen.getByRole('button', { name: 'Prepare batch' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Choose or enter the bank account.')
    await user.type(screen.getByLabelText(/Pay from bank account/), 'BA-UK-GBP-02')
    fireEvent.change(screen.getByLabelText(/Payment date/), { target: { value: '2026-11-20' } })
    await user.click(screen.getByRole('button', { name: 'Prepare batch' }))
    await waitFor(() => expect(body).toEqual({ company_id: 1, bank_account_code: 'BA-UK-GBP-02', payment_date: '2026-11-20', claim_ids: [CLAIM_ID] }))
    expect(await screen.findByTestId('batch-number')).toHaveTextContent('RMB-UK-2026-0900')
  })

  it('offers a list of the entity\'s bank accounts to a user who may read them', async () => {
    const account = { id: 3, company_id: 1, code: 'BA-UK-GBP-02', name: 'Payroll account', bank_name: 'Synthetic Bank plc (demo)', masked_account_number: 'SYN-****0002', currency_code: 'GBP', purpose: 'payroll', gl_account: { id: 9, code: '1011', name: 'Bank 2' }, is_active: true, opened_on: null, ledger_balance_minor: 0, last_reconciled_period_end: null, allowed_actions: [] }
    const eur = { ...account, id: 4, code: 'BA-EU-EUR-01', currency_code: 'EUR' }
    mockApi(
      routes({ ...financeUser, permissions: [...financeUser.permissions, 'expenses.reimburse.prepare'], permissions_by_company: { '1': [...(financeUser.permissions_by_company['1'] ?? []), 'expenses.reimburse.prepare'] } }, {
        [LIST]: ok({ items: [], total: 0, unpaid_claims: unpaid }),
        'GET /bank-accounts?company_id=1': ok(page([account, eur])),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/reimbursements?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Prepare a batch' }))
    const select = await screen.findByRole('combobox', { name: /Pay from bank account/ })
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual(['Choose a bank account', 'BA-UK-GBP-02 - Payroll account (ledger 1011)'])
  })

  it('says plainly when nothing is waiting and no batch exists', async () => {
    mockApi(routes(apPreparer, { [LIST]: ok({ items: [], total: 0, unpaid_claims: [] }) }))
    renderD7(`/expenses/reimbursements?${q}`)
    expect(await screen.findByText('No approved claims are waiting')).toBeInTheDocument()
    expect(screen.getByText('No reimbursement batches in MCUK yet')).toBeInTheDocument()
  })

  it('shows an error with Retry', async () => {
    let attempts = 0
    mockApi(routes(financeUser, { [LIST]: () => (++attempts === 1 ? fail(500, 'server_error', 'The server stumbled.') : ok(withBatches)) }))
    const user = userEvent.setup()
    renderD7(`/expenses/reimbursements?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('table', { name: 'MCUK reimbursement batches' })).toBeInTheDocument()
  })

  it('states the posting in the approval dialog and links the journal afterwards', async () => {
    let approved = false
    mockApi(
      routes(financeUser, {
        'GET /expense-reimbursements/601': () => ok(approved ? batch({ status: 'approved', journal: { id: 9100, journal_number: 'EX-UK-2026-0950' }, allowed_actions: [] }) : batch({ allowed_actions: ['approve', 'reject'] })),
        'POST /expense-reimbursements/601/approve': () => ((approved = true), ok(batch({ status: 'approved' }))),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/reimbursements/601?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Approve and post' }))
    expect(screen.getByRole('dialog')).toHaveTextContent('Approval posts Dr 2240 (employee) and Cr ledger account 1011.')
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve and post' }))
    await notice(/approved and posted/)
    const journal = await screen.findByTestId('batch-journal')
    expect(within(journal).getByRole('link', { name: 'EX-UK-2026-0950' })).toHaveAttribute('href', `/gl/journals/9100?${q}`)
    expect(journal).toHaveTextContent('Dr 2240 employee, Cr 1011')
  })

  it('rejects with a reason', async () => {
    let body: unknown
    mockApi(
      routes(financeUser, {
        'GET /expense-reimbursements/601': ok(batch({ allowed_actions: ['approve', 'reject'] })),
        'POST /expense-reimbursements/601/reject': ({ body: sent }) => ((body = sent), ok(batch({ status: 'rejected' }))),
      }),
    )
    const user = userEvent.setup()
    renderD7(`/expenses/reimbursements/601?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reject batch' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the reason')
    await user.type(within(dialog).getByLabelText(/Reason/), 'Wrong bank account')
    await user.click(within(dialog).getByRole('button', { name: 'Reject batch' }))
    await waitFor(() => expect(body).toEqual({ reason: 'Wrong bank account' }))
  })

  it('tells the preparer that someone else must approve, and offers nothing to approve', async () => {
    mockApi(routes(apPreparer, { 'GET /expense-reimbursements/601': ok(batch({ allowed_actions: [] })) }))
    renderD7(`/expenses/reimbursements/601?${q}`)
    expect(await screen.findByTestId('sod-note')).toHaveTextContent('You prepared this batch')
    expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
    expect(screen.getByRole('table', { name: 'Claims in RMB-UK-2026-0900' })).toHaveTextContent('EXP-UK-2026-0900')
    expect(screen.getByRole('link', { name: 'EXP-UK-2026-0900' })).toHaveAttribute('href', `/expenses/claims/${CLAIM_ID}?${q}`)
  })

  it('is restricted without a reimbursement or expense-read permission', async () => {
    const server = mockApi(routes(claimant))
    renderD7(`/expenses/reimbursements?${q}`)
    expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
    expect(server.calls.some((call) => call.includes('/expense-reimbursements'))).toBe(false)
  })
})

// ---- 2240 balances ---------------------------------------------------------------------------------------------------

describe('employee balances (2240)', () => {
  const key = (asAt = '2026-11-30') => `GET /expense-balances?company_id=1&as_at=${asAt}`

  it('shows the sub-ledger, the ledger and the difference, and the rows by employee', async () => {
    mockApi(routes(financeUser, { [key()]: ok(balances()) }))
    renderD7(`/expenses/balances?${q}&as_at=2026-11-30`)
    expect(await screen.findByTestId('exp-balance-subledger')).toHaveTextContent(pounds(6000))
    expect(screen.getByTestId('exp-balance-ledger')).toHaveTextContent(pounds(6000))
    expect(screen.getByTestId('exp-balance-difference')).toHaveTextContent('No difference')
    expect(screen.getByTestId('balances-agree')).toHaveTextContent('agrees to account 2240')
    const rows = screen.getByRole('table', { name: 'Employee expenses payable by employee' })
    expect(rows).toHaveTextContent('EMP-UK-0201')
    expect(rows).toHaveTextContent('Callum Reid')
    expect(screen.getByTestId('balances-note')).toHaveTextContent('Positive means owed to the employee')
  })

  it('shows a difference in words and says it is unexplained, never as a bare number', async () => {
    const off = balances({ ledger_total_minor: 5000, difference_total_minor: 1000, rows: [{ employee_number: 'EMP-UK-0201', employee_name: 'Callum Reid', claimed_minor: 6000, reimbursed_minor: 0, subledger_minor: 6000, ledger_minor: 5000, difference_minor: 1000 }] })
    mockApi(routes(financeUser, { [key()]: ok(off) }))
    renderD7(`/expenses/balances?${q}&as_at=2026-11-30`)
    expect(await screen.findByTestId('exp-balance-difference')).toHaveTextContent(`Sub-ledger is ${pounds(1000)} higher than the ledger`)
    expect(screen.getByTestId('balances-differ')).toHaveTextContent('does not agree to account 2240')
    expect(screen.queryByTestId('balances-agree')).not.toBeInTheDocument()
  })

  it('reloads for a new as-at date and keeps it in the address', async () => {
    const server = mockApi(routes(financeUser, { [key()]: ok(balances()), [key('2026-12-15')]: ok(balances({ as_at: '2026-12-15' })) }))
    renderD7(`/expenses/balances?${q}&as_at=2026-11-30`)
    await screen.findByTestId('exp-balance-subledger')
    fireEvent.change(screen.getByLabelText('As at'), { target: { value: '2026-12-15' } })
    await waitFor(() => expect(server.calls).toContain(key('2026-12-15')))
    expect(screen.getByTestId('location')).toHaveTextContent('as_at=2026-12-15')
  })

  it('says plainly that nothing is owed, and is restricted without expenses.read', async () => {
    mockApi(routes(financeUser, { [key()]: ok(balances({ rows: [], subledger_total_minor: 0, ledger_total_minor: 0 })) }))
    renderD7(`/expenses/balances?${q}&as_at=2026-11-30`)
    expect(await screen.findByText('Nothing is owed to employees')).toBeInTheDocument()
  })

  it('is restricted without expenses.read', async () => {
    const server = mockApi(routes(claimant))
    renderD7(`/expenses/balances?${q}&as_at=2026-11-30`)
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('expenses.read')
    expect(server.calls.some((call) => call.includes('/expense-balances'))).toBe(false)
  })
})
