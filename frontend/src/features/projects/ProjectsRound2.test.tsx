import axe from 'axe-core'
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { page } from '../../test/apFixtures'
import { defaultRoutes, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import { formatMoney } from '../../services/money'
import type { Me } from '../../types/api'
import { TAKE_ON_LABEL } from './projectsCommon'
import {
  accountant,
  actualCosts,
  AS_AT,
  auditor,
  billing,
  companyRetention,
  finance,
  pendingTakeOn,
  pendingWip,
  PROJECT_ID,
  projectRef,
  reader,
  schedule,
} from './projectsFixtures'
import { checkRelease } from './projectsMath'

const pounds = (minor: number) => formatMoney(minor, { code: 'GBP', symbol: '£', minor_units: 2 })
const P = `/projects/${PROJECT_ID}`
const q = `entity=MCUK&as_at=${AS_AT}`
const routes = (me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> => ({ ...defaultRoutes(me), 'GET /projects?company_id=1': ok([projectRef]), ...extra })
const FINANCE = `GET ${P}/finance?as_at=${AS_AT}`
const RETENTION_LIST = `GET /retention?company_id=1&as_at=${AS_AT}`

describe('summary accessibility (AC15)', () => {
  it('has the exact take-on wording', () => {
    expect(TAKE_ON_LABEL).toBe('Brought forward at go-live (30 Sep 2026) — not posted to this ledger')
  })

  it('never puts a definition list inside another, with every breakdown showing a non-zero category', async () => {
    mockApi(routes(auditor, { [FINANCE]: ok(finance) }))
    const { container } = renderApp(`${P}/summary?${q}`)
    await screen.findByTestId('pf-contract_value_minor')
    expect(container.querySelectorAll('[data-testid^="pf-breakdown-"]').length).toBeGreaterThan(0)
    expect(container.querySelectorAll('dl dl, dl > div > dl')).toHaveLength(0)
    // A figure's own test id is still there.
    expect(screen.getByTestId('pf-actual_cost_to_date_minor')).toBeInTheDocument()
  })

  it('passes the axe list rules and has no serious or critical violation (colour contrast needs a real browser)', async () => {
    mockApi(routes(auditor, { [FINANCE]: ok(finance) }))
    const { container } = renderApp(`${P}/summary?${q}`)
    await screen.findByTestId('pf-contract_value_minor')
    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    const serious = results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
    expect(serious.map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.html.slice(0, 80)).join(' | ')}`)).toEqual([])
    expect(results.violations.filter((violation) => ['definition-list', 'dlitem', 'list', 'listitem'].includes(violation.id))).toEqual([])
  })

  it('says over or under for the figure against the current budget, as for the original budget', async () => {
    const over = 123_400
    mockApi(routes(auditor, { [FINANCE]: ok({ ...finance, figures: { ...finance.figures, actual_plus_committed_over_current_budget_minor: over } }) }))
    renderApp(`${P}/summary?${q}`)
    expect(await screen.findByTestId('pf-actual_plus_committed_over_current_budget_minor')).toHaveTextContent(`Over budget by ${pounds(over)}`)
  })

  it('says under budget when negative', async () => {
    mockApi(routes(auditor, { [FINANCE]: ok({ ...finance, figures: { ...finance.figures, actual_plus_committed_over_current_budget_minor: -5_000 } }) }))
    renderApp(`${P}/summary?${q}`)
    expect(await screen.findByTestId('pf-actual_plus_committed_over_current_budget_minor')).toHaveTextContent(`Under budget by ${pounds(5_000)}`)
  })
})

describe('take-on label and links', () => {
  it('shows the label the server sent for the take-on lines, each linking to the take-on record on the Budget tab', async () => {
    mockApi(routes(reader, { [`GET ${P}/cost-report?as_at=${AS_AT}`]: ok({ rows: [], variations_row: { label: 'v', current_budget_minor: 0 }, totals: { original_budget_minor: 0, current_budget_minor: 0, actual_minor: 0, committed_minor: 0, uncommitted_minor: 0, eac_minor: 0, variance_minor: 0 }, project_id: PROJECT_ID, as_at: AS_AT, statement: '' }), [`GET ${P}/actual-costs?as_at=${AS_AT}`]: ok({ ...actualCosts, take_on: { ...(actualCosts.take_on as object), label: 'Server label: brought forward, not posted' } as typeof actualCosts.take_on }) }))
    renderApp(`${P}/costs?${q}`)
    const line = await screen.findByTestId('take-on-line')
    expect(line).toHaveTextContent('Server label: brought forward, not posted')
    expect(within(line).getByRole('link', { name: 'View the take-on record' })).toHaveAttribute('href', `${P}/budget?entity=MCUK#take-on-2`)
    expect(screen.getByTestId('take-on-statement')).toHaveTextContent('Server label: brought forward, not posted')
  })

  it('links a billing take-on line to the same record', async () => {
    mockApi(routes(reader, { [`GET ${P}/billing?as_at=${AS_AT}`]: ok(billing), [FINANCE]: ok(finance), 'GET /work-in-progress?company_id=1': ok(page([])) }))
    renderApp(`${P}/billing?${q}`)
    const line = await screen.findByTestId('billing-take-on-line')
    expect(line).toHaveTextContent(TAKE_ON_LABEL)
    expect(within(line).getByRole('link', { name: 'View the take-on record' })).toHaveAttribute('href', `${P}/budget?entity=MCUK#take-on-2`)
  })

  it('anchors each take-on record on the Budget tab and shows its own label when sent', async () => {
    mockApi(routes(auditor, { [`GET ${P}/budgets`]: ok(page([])), [`GET ${P}/take-on`]: ok(page([{ ...pendingTakeOn, label: 'Sent by the server — not posted' }])) }))
    renderApp(`${P}/budget?${q}#take-on-${pendingTakeOn.id}`)
    const card = await screen.findByTestId(`take-on-${pendingTakeOn.id}`)
    expect(card).toHaveAttribute('id', `take-on-${pendingTakeOn.id}`)
    expect(within(card).getByTestId(`take-on-label-${pendingTakeOn.id}`)).toHaveTextContent('Sent by the server — not posted')
  })
})

describe('release invoice number length', () => {
  it('allows 30 characters and refuses 31', () => {
    const base = { certificateType: 'practical_completion' as const, certificateNumber: 'C-1', certificateDate: '2026-11-02' }
    expect(checkRelease({ ...base, invoiceNumber: 'I'.repeat(30) })).toEqual({})
    expect(checkRelease({ ...base, invoiceNumber: 'I'.repeat(31) }).invoice).toBe('Use at most 30 characters.')
  })

  it('stops the box at 30 characters', async () => {
    mockApi(routes(accountant, { [RETENTION_LIST]: ok(companyRetention), [`GET /contracts/4/retention?as_at=${AS_AT}`]: ok(schedule) }))
    const user = userEvent.setup()
    renderApp(`${P}/retention?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Prepare a release' }))
    expect(screen.getByLabelText(/^Release invoice number/)).toHaveAttribute('maxlength', '30')
  })
})

describe('ambiguous retention contracts', () => {
  const ambiguousRow = { ...(companyRetention.items[0] as object), held_minor: 0, due_after_one_year_minor: 0, next_expected_date: null, ambiguous: true, ambiguity_reason: 'Two active contracts share this customer and project.' } as (typeof companyRetention.items)[number]
  const ambiguous = { ...companyRetention, items: [ambiguousRow], held_minor: 0, due_after_one_year_minor: 0 }

  it('says Ambiguous with the reason on the portfolio overview, not "Nothing held"', async () => {
    mockApi(routes(accountant, { [RETENTION_LIST]: ok(ambiguous), [`GET /project-finance?company_id=1&as_at=${AS_AT}`]: ok({ company_id: 1, as_at: AS_AT, currency_code: 'GBP', items: [], total: 0 }) }))
    renderApp(`/projects?${q}`)
    expect(await screen.findByTestId('ambiguous-4')).toHaveTextContent('Ambiguous: Two active contracts share this customer and project.')
    expect(screen.queryByText('Nothing held')).not.toBeInTheDocument()
  })

  it('says Ambiguous with the reason on the retention tab, and does not ask for a schedule it cannot get', async () => {
    const api = mockApi(routes(accountant, { [RETENTION_LIST]: ok(ambiguous) }))
    renderApp(`${P}/retention?${q}`)
    expect(await screen.findByTestId('ambiguous-4')).toHaveTextContent('Ambiguous: Two active contracts share this customer and project.')
    expect(api.calls.some((call) => call.startsWith('GET /contracts/4/retention'))).toBe(false)
    expect(screen.queryByText('Nothing held')).not.toBeInTheDocument()
  })
})

describe('WIP percent complete', () => {
  it('shows a dash and the reason when the server sends null, never 0', async () => {
    mockApi(routes(auditor, { [`GET ${P}/billing?as_at=${AS_AT}`]: ok(billing), [FINANCE]: ok(finance), 'GET /work-in-progress?company_id=1': ok(page([{ ...pendingWip, percent_complete: null, allowed_actions: [] }])) }))
    renderApp(`${P}/billing?${q}`)
    const cell = await screen.findByTestId(`wip-percent-${pendingWip.id}`)
    expect(cell).toHaveTextContent('-Not defined: the estimate at completion is 0.')
    expect(cell).not.toHaveTextContent('0.00%')
  })

  it('shows the percentage when there is one', async () => {
    mockApi(routes(auditor, { [`GET ${P}/billing?as_at=${AS_AT}`]: ok(billing), [FINANCE]: ok(finance), 'GET /work-in-progress?company_id=1': ok(page([{ ...pendingWip, allowed_actions: [] }])) }))
    renderApp(`${P}/billing?${q}`)
    expect(await screen.findByTestId(`wip-${pendingWip.id}`)).toHaveTextContent(`${pendingWip.percent_complete}%`)
  })
})
