import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { page } from '../../test/apFixtures'
import { makePeriods } from '../../test/fixtures'
import { makeMe } from '../../test/glFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import { formatDate } from '../../services/format'
import { formatMoney } from '../../services/money'
import type { Me } from '../../types/api'
import { BAR_F_FIGURES } from './barFixture'
import { FIGURE_KIND, TAKE_ON_LABEL } from './projectsCommon'
import {
  accountant,
  actualCosts,
  approvedForecast,
  approvedVariation,
  approver,
  arOfficer,
  AS_AT,
  auditor,
  billing,
  commitments,
  companyRetention,
  costReport,
  finance,
  groupReader,
  noProjects,
  pendingBudget,
  pendingForecast,
  pendingRelease,
  pendingTakeOn,
  pendingVariation,
  pendingWip,
  portfolio,
  postedRelease,
  PROJECT_ID,
  projectRef,
  reader,
  releasedSchedule,
  schedule,
  variations,
} from './projectsFixtures'

const GBP = { code: 'GBP', symbol: '£', minor_units: 2 }
const pounds = (minor: number) => formatMoney(minor, GBP)
const P = `/projects/${PROJECT_ID}`
const q = `entity=MCUK&as_at=${AS_AT}`

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), 'GET /projects?company_id=1': ok([projectRef]), ...extra }
}

const FINANCE = `GET ${P}/finance?as_at=${AS_AT}`
const COSTS = `GET ${P}/cost-report?as_at=${AS_AT}`
const ACTUALS = `GET ${P}/actual-costs?as_at=${AS_AT}`
const COMMITMENTS = `GET ${P}/commitments?as_at=${AS_AT}`
const BILLING = `GET ${P}/billing?as_at=${AS_AT}`
const VARIATIONS = `GET ${P}/variations?as_at=${AS_AT}`
const RETENTION_LIST = `GET /retention?company_id=1&as_at=${AS_AT}`
const SCHEDULE = `GET /contracts/4/retention?as_at=${AS_AT}`

/** The outcome line is shown and also announced, so its text appears twice: it only has to be there. */
async function notice(text: string | RegExp) {
  expect((await screen.findAllByText(text)).length).toBeGreaterThan(0)
}

const lastBody = () => {
  let body: unknown
  return { set: (value: unknown) => (body = value), get: () => body }
}

// ---- Portfolio --------------------------------------------------------------------------------------------------------

describe('portfolio', () => {
  const PORTFOLIO = `GET /project-finance?company_id=1&as_at=${AS_AT}`

  it('lists each project with budget, actual, committed, EAC and revised margin, and says overrun in words', async () => {
    mockApi(routes(auditor, { [PORTFOLIO]: ok(portfolio), [RETENTION_LIST]: ok({ ...companyRetention, items: [], total: 0 }) }))
    renderApp(`/projects?${q}`)
    const table = await screen.findByRole('region', { name: 'Project portfolio' })
    const row = within(table).getByRole('row', { name: new RegExp(portfolio.items[0]?.project_code ?? '') })
    expect(row).toHaveTextContent(pounds(portfolio.items[0]?.contract_value_minor ?? 0))
    expect(row).toHaveTextContent(pounds(portfolio.items[0]?.revised_estimated_total_cost_eac_minor ?? 0))
    expect(row).toHaveTextContent(`${portfolio.items[0]?.revised_margin_pct}% of revised contract value`)
    expect(row).toHaveTextContent('Overrun: actual plus committed is over budget')
    const second = within(table).getByRole('row', { name: /DMO/ })
    expect(second).toHaveTextContent('Within budget')
    expect(second).toHaveTextContent('On hold')
    expect(within(table).getByRole('link', { name: portfolio.items[0]?.project_code ?? '' })).toHaveAttribute('href', `${P}/summary?entity=MCUK`)
    expect(screen.getByText(/Committed cost is approved purchase-order value that is not in the ledger/)).toBeInTheDocument()
  })

  it('shows the Project Finance destination as a live link in the navigation', async () => {
    mockApi(routes(auditor, { [PORTFOLIO]: ok(portfolio), [RETENTION_LIST]: ok({ ...companyRetention, items: [], total: 0 }) }))
    renderApp('/projects?entity=MCUK')
    const nav = (await screen.findAllByRole('navigation', { name: 'Main navigation' }))[0] as HTMLElement
    await waitFor(() => expect(within(nav).getByRole('link', { name: 'Project Finance' })).toHaveAttribute('href', '/projects?entity=MCUK'))
    expect(within(nav).getByRole('link', { name: 'Project Finance' })).toHaveAttribute('aria-current', 'page')
  })

  it('shows a loading state, then an error with Retry that really refetches', async () => {
    let attempts = 0
    const api = mockApi(
      routes(auditor, {
        [PORTFOLIO]: () => (++attempts === 1 ? fail(500, 'server_error', 'The server stumbled.') : ok(portfolio)),
        [RETENTION_LIST]: ok({ ...companyRetention, items: [], total: 0 }),
      }),
    )
    const user = userEvent.setup()
    renderApp(`/projects?${q}`)
    expect(await screen.findByText('Loading the project portfolio')).toBeInTheDocument()
    expect(await screen.findByText('Could not load the project portfolio')).toBeInTheDocument()
    await user.click(screen.getAllByRole('button', { name: 'Retry' })[0] as HTMLElement)
    expect(await screen.findByRole('region', { name: 'Project portfolio' })).toBeInTheDocument()
    expect(api.count(PORTFOLIO)).toBe(2)
  })

  it('says plainly when there are no projects', async () => {
    mockApi(routes(auditor, { [PORTFOLIO]: ok({ ...portfolio, items: [], total: 0 }), [RETENTION_LIST]: ok({ ...companyRetention, items: [], total: 0 }) }))
    renderApp(`/projects?${q}`)
    expect(await screen.findByText('No projects in this entity')).toBeInTheDocument()
    expect(await screen.findByText('No contracts with retention')).toBeInTheDocument()
  })

  it('is restricted without projects.finance.read or retention.prepare, and asks the server for nothing', async () => {
    const api = mockApi(routes(noProjects))
    renderApp(`/projects?${q}`)
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('projects.finance.read')
    expect(api.calls.some((call) => call.includes('project-finance') || call.includes('retention'))).toBe(false)
  })

  it('shows only the retention overview to a user who can prepare releases but cannot read the portfolio', async () => {
    const api = mockApi(routes(arOfficer, { [RETENTION_LIST]: ok(companyRetention) }))
    renderApp(`/projects?${q}`)
    expect(await screen.findByTestId('company-retention-held')).toHaveTextContent(pounds(companyRetention.held_minor))
    expect(screen.getByTestId('company-retention-due-after-one-year')).toHaveTextContent(pounds(companyRetention.due_after_one_year_minor))
    expect(screen.getByText(/only retention is shown/)).toBeInTheDocument()
    expect(api.calls.some((call) => call.startsWith('GET /project-finance'))).toBe(false)
  })

  it('asks for one entity in the group view', async () => {
    mockApi(routes(groupReader))
    renderApp('/projects?entity=GROUP')
    expect(await screen.findByRole('heading', { name: 'Choose an entity' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /MCUK/ })).toHaveAttribute('href', '/projects?entity=MCUK')
  })

  it('becomes cards below 768 px with no table', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }))
    mockApi(routes(auditor, { [PORTFOLIO]: ok(portfolio), [RETENTION_LIST]: ok({ ...companyRetention, items: [], total: 0 }) }))
    renderApp(`/projects?${q}`)
    const list = await screen.findByRole('list', { name: 'Project portfolio' })
    expect(within(list).getAllByTestId('list-card')).toHaveLength(2)
    expect(screen.queryByRole('table', { name: 'Project portfolio' })).not.toBeInTheDocument()
  })

  it('opens a project on its Summary tab with the as-at date kept', async () => {
    mockApi(routes(auditor, { [FINANCE]: ok(finance) }))
    renderApp(`${P}?${q}`)
    expect(await screen.findByTestId('pf-contract_value_minor')).toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent(`${P}/summary`)
    const tabs = screen.getByRole('navigation', { name: 'Project finance sections' })
    expect(within(tabs).getAllByRole('link').map((link) => link.textContent)).toEqual(['Summary', 'Costs', 'Commitments', 'Billing and WIP', 'Variations', 'Forecasts', 'Budget', 'Retention'])
    expect(within(tabs).getByRole('link', { name: 'Costs' })).toHaveAttribute('href', `${P}/costs?entity=MCUK&as_at=${AS_AT}`)
    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent(`${projectRef.code} - ${projectRef.name}: Summary`)
  })
})

// ---- Summary ----------------------------------------------------------------------------------------------------------

describe('summary', () => {
  it('renders every figure of the bar with its own test id, from the bar read at run time', async () => {
    mockApi(routes(auditor, { [FINANCE]: ok(finance) }))
    renderApp(`${P}/summary?${q}`)
    await screen.findByTestId('pf-contract_value_minor')
    const keys = Object.keys(BAR_F_FIGURES)
    expect(keys).toHaveLength(24)
    for (const key of keys) {
      const value = BAR_F_FIGURES[key]
      const kind = FIGURE_KIND[key as keyof typeof FIGURE_KIND]
      const element = screen.getByTestId(`pf-${key}`)
      if (kind === 'money') expect(element, key).toHaveTextContent(pounds(value as number))
      else if (kind === 'pct') expect(element, key).toHaveTextContent(`${value}%`)
      else if (kind === 'pp') expect(element, key).toHaveTextContent(`${value} percentage points`)
      else expect(element, key).toHaveTextContent(value ? 'Yes' : 'No')
    }
  })

  it('follows the profitability chain and says the overrun and the contract position in words', async () => {
    mockApi(routes(auditor, { [FINANCE]: ok(finance) }))
    renderApp(`${P}/summary?${q}`)
    await screen.findByTestId('pf-contract_value_minor')
    const chain = screen.getByRole('list', { name: 'Project profitability, from budget to forecast margin' })
    expect(within(chain).getAllByRole('heading', { level: 2 }).map((heading) => heading.textContent)).toEqual(['1. Budget', '2. Commitments', '3. Actual cost', '4. Revenue', '5. Variations', '6. Forecast margin'])
    expect(screen.getByTestId('pf-overrun_flag')).toHaveTextContent('Yes: actual plus committed is over the original budget')
    expect(screen.getByTestId('pf-actual_plus_committed_over_original_budget_minor')).toHaveTextContent('Over budget by')
    expect(screen.getByTestId('pf-contract_asset_under_billed_minor')).toHaveTextContent('Contract asset (under-billed, work in progress)')
    expect(screen.getByTestId('pf-actual_plus_committed_minor')).toHaveTextContent('A labelled sum, not actual cost')
  })

  it('states the revenue basis, that committed is not in the ledger, what was brought forward and what is not posted', async () => {
    mockApi(routes(auditor, { [FINANCE]: ok(finance) }))
    renderApp(`${P}/summary?${q}`)
    expect(await screen.findByTestId('poc-statement')).toHaveTextContent('Illustrative only, not a full IFRS 15 implementation')
    expect(screen.getByTestId('poc-statement')).toHaveTextContent('Cost-to-cost')
    expect(screen.getByTestId('committed-statement')).toHaveTextContent('not in the ledger')
    expect(screen.getByTestId('take-on-statement')).toHaveTextContent(TAKE_ON_LABEL)
    expect(screen.getByTestId('not-posted-statement')).toHaveTextContent('No journal is posted')
    expect(screen.getByText(/functional currency of this entity/)).toBeInTheDocument()
    expect(screen.getByTestId('forecast-source')).toHaveTextContent('Uncommitted estimate from the approved forecast dated')
  })

  it('shows a figure that cannot be computed as "Not defined" with its reason, never as 0', async () => {
    const reason = 'Revised contract value is zero.'
    mockApi(
      routes(auditor, {
        [FINANCE]: ok({ ...finance, figures: { ...finance.figures, revised_margin_pct: null, earned_revenue_to_date_minor: null, contract_asset_under_billed_minor: null }, reasons: { revised_margin_pct: reason, earned_revenue_to_date_minor: 'EAC is zero.', contract_asset_under_billed_minor: 'EAC is zero.' }, forecast_id: null, forecast_date: null }),
      }),
    )
    renderApp(`${P}/summary?${q}`)
    expect(await screen.findByTestId('pf-revised_margin_pct')).toHaveTextContent(`Not defined${reason}`)
    expect(screen.getByTestId('pf-earned_revenue_to_date_minor')).toHaveTextContent('Not defined')
    expect(screen.getByTestId('pf-earned_revenue_to_date_minor')).not.toHaveTextContent('£0.00')
    expect(screen.getByTestId('forecast-source')).toHaveTextContent('uncommitted estimate is 0')
  })

  it('lists the notices the server raised, and links the contract', async () => {
    mockApi(routes(reader, { [FINANCE]: ok({ ...finance, flags: ['No approved original budget: original budget is 0.'] }) }))
    renderApp(`${P}/summary?${q}`)
    expect(await screen.findByTestId('project-flags')).toHaveTextContent('No approved original budget')
    expect(screen.getByRole('link', { name: 'CT-UK-2025-910' })).toHaveAttribute('href', '/treasury/contracts/4?entity=MCUK')
  })

  it('changes the as-at date and asks again for that date', async () => {
    const api = mockApi(routes(auditor, { [FINANCE]: ok(finance), [`GET ${P}/finance?as_at=2026-01-15`]: ok({ ...finance, as_at: '2026-01-15' }) }))
    renderApp(`${P}/summary?${q}`)
    await screen.findByTestId('pf-contract_value_minor')
    fireEvent.change(screen.getByLabelText('As at'), { target: { value: '2026-01-15' } })
    await waitFor(() => expect(api.count(`GET ${P}/finance?as_at=2026-01-15`)).toBe(1))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('as_at=2026-01-15'))
  })

  it('is restricted without projects.finance.read', async () => {
    const api = mockApi(routes(noProjects))
    renderApp(`${P}/summary?${q}`)
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('projects.finance.read')
    expect(api.calls.some((call) => call.includes('/finance'))).toBe(false)
  })

  it('treats a server refusal as the restricted state, not as an error', async () => {
    mockApi(routes(auditor, { [FINANCE]: fail(403, 'forbidden', 'No access.') }))
    renderApp(`${P}/summary?${q}`)
    expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
  })
})

// ---- Costs ------------------------------------------------------------------------------------------------------------

describe('costs', () => {
  const costRoutes = (me: Me = auditor, extra: Record<string, Handler> = {}) => routes(me, { [COSTS]: ok(costReport), [ACTUALS]: ok(actualCosts), ...extra })

  it('shows a row for each category including contingency, the variations row and a total, with over/under in words', async () => {
    mockApi(costRoutes())
    renderApp(`${P}/costs?${q}`)
    const table = await screen.findByRole('region', { name: 'Cost report by category' })
    for (const category of ['materials', 'subcontract', 'labour', 'plant_and_preliminaries', 'other', 'contingency']) expect(within(table).getByTestId(`cost-row-${category}`)).toBeInTheDocument()
    expect(within(table).getByTestId('cost-row-contingency')).toHaveTextContent(pounds(500_000))
    expect(within(table).getByTestId('cost-row-subcontract')).toHaveTextContent('Over budget by £5,000.00')
    expect(within(table).getByTestId('cost-row-materials')).toHaveTextContent('Under budget by £5,000.00')
    expect(within(table).getByTestId('cost-row-variations')).toHaveTextContent(pounds(70_000))
    expect(within(table).getByTestId('cost-row-total')).toHaveTextContent(pounds(costReport.totals.eac_minor))
    expect(screen.getByTestId('category-mapping')).toHaveTextContent('Contingency exists in budgets and forecasts only')
    expect(screen.getByTestId('committed-statement')).toHaveTextContent('never part of actual cost')
  })

  it('links each ledger cost line to its journal, labels the brought-forward line, and shows Dr and Cr in words', async () => {
    mockApi(costRoutes(reader))
    renderApp(`${P}/costs?${q}`)
    const lines = await screen.findByRole('region', { name: 'Actual cost lines' })
    expect(within(lines).getByTestId('take-on-line')).toHaveTextContent(TAKE_ON_LABEL)
    expect(within(lines).getByRole('link', { name: 'AP-UK-2026-10-0007' })).toHaveAttribute('href', '/gl/journals/9?entity=MCUK')
    const reversal = within(lines).getByRole('row', { name: /GL-UK-2026-10-0012/ })
    expect(reversal).toHaveTextContent('£1,000.00 Cr')
    expect(within(lines).getByRole('row', { name: /AP-UK-2026-10-0007/ })).toHaveTextContent('£6,000.00 Dr')
    expect(screen.getByTestId('actual-total')).toHaveTextContent(pounds(actualCosts.total_minor))
    expect(screen.getByTestId('actual-take-on')).toHaveTextContent(pounds(actualCosts.take_on_minor))
    expect(screen.getByTestId('actual-ledger')).toHaveTextContent(pounds(actualCosts.ledger_minor))
  })

  it('does not link a journal the caller may not read', async () => {
    const noGl = makeMe(36, 'ivan.pike', 'Ivan Pike', ['projects.finance.read'])
    mockApi(routes(noGl, { [COSTS]: ok(costReport), [ACTUALS]: ok(actualCosts) }))
    renderApp(`${P}/costs?${q}`)
    const lines = await screen.findByRole('region', { name: 'Actual cost lines' })
    expect(within(lines).getByText('AP-UK-2026-10-0007')).toBeInTheDocument()
    expect(within(lines).queryByRole('link', { name: 'AP-UK-2026-10-0007' })).not.toBeInTheDocument()
  })

  it('filters the lines by category on the server', async () => {
    const api = mockApi(costRoutes(auditor, { [`${ACTUALS}&category=labour`]: ok({ ...actualCosts, lines: [], total_minor: 0 }) }))
    const user = userEvent.setup()
    renderApp(`${P}/costs?${q}`)
    await screen.findByRole('region', { name: 'Actual cost lines' })
    await user.selectOptions(screen.getByLabelText('Category'), 'labour')
    expect(await screen.findByText('No actual cost lines')).toBeInTheDocument()
    expect(api.count(`${ACTUALS}&category=labour`)).toBe(1)
  })

  it('shows an error for the cost report with Retry, without hiding the rest', async () => {
    let n = 0
    mockApi(costRoutes(auditor, { [COSTS]: () => (++n === 1 ? fail(500, 'server_error', 'Down.') : ok(costReport)) }))
    const user = userEvent.setup()
    renderApp(`${P}/costs?${q}`)
    expect(await screen.findByText('Could not load the cost report')).toBeInTheDocument()
    expect(await screen.findByRole('region', { name: 'Actual cost lines' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('region', { name: 'Cost report by category' })).toBeInTheDocument()
  })
})

// ---- Commitments ------------------------------------------------------------------------------------------------------

describe('commitments', () => {
  it('lists PO lines with links, received, invoiced and open, and says committed is not in the ledger', async () => {
    mockApi(routes(reader, { [COMMITMENTS]: ok(commitments) }))
    renderApp(`${P}/commitments?${q}`)
    const lines = await screen.findByRole('region', { name: 'Purchase order lines' })
    expect(within(lines).getAllByRole('link', { name: 'PO-UK-2026-0310' })[0]).toHaveAttribute('href', '/procurement/purchase-orders/31?entity=MCUK')
    const first = within(lines).getByRole('row', { name: /PO-UK-2026-0310/ })
    expect(first).toHaveTextContent(pounds(1_000_000))
    expect(first).toHaveTextContent(pounds(300_000))
    expect(first).toHaveTextContent(pounds(500_000))
    expect(screen.getByTestId('commit-open')).toHaveTextContent(pounds(commitments.total_minor))
    expect(screen.getByTestId('committed-statement')).toHaveTextContent('not in the ledger')
    expect(screen.getByTestId('commit-open-subcontract')).toHaveTextContent(pounds(500_000))
  })

  it('lists a line with no rate, says why, and leaves it out of the totals', async () => {
    mockApi(routes(auditor, { [COMMITMENTS]: ok(commitments) }))
    renderApp(`${P}/commitments?${q}`)
    expect(await screen.findByTestId('excluded-notice')).toHaveTextContent('1 line has no exchange rate')
    expect(screen.getByTestId('commitment-flag')).toHaveTextContent(`no rate for EURGBP on ${AS_AT}. Excluded from every total.`)
    const row = screen.getByRole('row', { name: /Reinforcement/ })
    expect(row).toHaveTextContent('Excluded')
    expect(row).toHaveTextContent('EUR 3,000.00')
  })

  it('says plainly when nothing is committed', async () => {
    mockApi(routes(auditor, { [COMMITMENTS]: ok({ ...commitments, lines: [], excluded_count: 0, flags: [], total_minor: 0 }) }))
    renderApp(`${P}/commitments?${q}`)
    expect(await screen.findByText('No open purchase-order commitments')).toBeInTheDocument()
  })
})

// ---- Billing and WIP ---------------------------------------------------------------------------------------------------

describe('billing and WIP', () => {
  const wipRoutes = (me: Me, extra: Record<string, Handler> = {}) =>
    routes(me, { [BILLING]: ok(billing), [FINANCE]: ok(finance), 'GET /work-in-progress?company_id=1': ok(page([pendingWip, { ...pendingWip, id: 102, project_id: 99, period_name: 'Other' }])), ...extra })

  it('shows billing lines with invoice links and the brought-forward label, and the contract position in words', async () => {
    mockApi(wipRoutes(reader))
    renderApp(`${P}/billing?${q}`)
    const lines = await screen.findByRole('region', { name: 'Billing lines' })
    expect(within(lines).getByTestId('billing-take-on-line')).toHaveTextContent('Brought forward at go-live')
    expect(within(lines).getByRole('link', { name: 'INV-DEMO-2041' })).toHaveAttribute('href', '/ar/invoices/55?entity=MCUK')
    expect(screen.getByTestId('billed-total')).toHaveTextContent(pounds(billing.billed_minor))
    expect(await screen.findByTestId('bw-position')).toHaveTextContent('Contract asset (under-billed, work in progress)')
    expect(screen.getByTestId('bw-earned')).toHaveTextContent(pounds(finance.figures.earned_revenue_to_date_minor ?? 0))
    expect(screen.getByTestId('poc-statement')).toHaveTextContent('Illustrative only')
  })

  it('names a contract liability when over-billed', async () => {
    mockApi(wipRoutes(auditor, { [FINANCE]: ok({ ...finance, figures: { ...finance.figures, contract_asset_under_billed_minor: -123_400 } }) }))
    renderApp(`${P}/billing?${q}`)
    expect(await screen.findByTestId('bw-position')).toHaveTextContent('Contract liability (over-billed) of £1,234.00')
  })

  it('lists only this project\'s valuations, states that nothing is posted, and offers decisions only when the server allows them', async () => {
    mockApi(wipRoutes(approver))
    renderApp(`${P}/billing?${q}`)
    const card = await screen.findByTestId('wip-101')
    expect(screen.queryByText('Other')).not.toBeInTheDocument()
    expect(card).toHaveTextContent('Nov 2026')
    expect(within(card).getByTestId('wip-position-101')).toHaveTextContent('Contract liability (over-billed) of £5,000.00')
    expect(card).toHaveTextContent('Not posted: no work-in-progress journal')
    expect(screen.getByTestId('wip-not-posted')).toHaveTextContent('No journal is posted')
    expect(within(card).getByRole('button', { name: 'Approve valuation for Nov 2026' })).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Reject valuation for Nov 2026' })).toBeInTheDocument()
  })

  it('shows the segregation-of-duties reason instead of buttons when the caller prepared the valuation', async () => {
    mockApi(wipRoutes(accountant, { 'GET /work-in-progress?company_id=1': ok(page([{ ...pendingWip, allowed_actions: [] }])) }))
    renderApp(`${P}/billing?${q}`)
    const card = await screen.findByTestId('wip-101')
    expect(within(card).queryByRole('button', { name: /Approve|Reject/ })).not.toBeInTheDocument()
    expect(within(card).getByTestId('sod-note')).toHaveTextContent('You prepared this valuation for Nov 2026, so a different user must approve or reject it')
  })

  it('approves a valuation after confirmation, and rejects it only with a reason', async () => {
    const reject = lastBody()
    const api = mockApi(
      wipRoutes(approver, {
        'POST /work-in-progress/101/approve': ok({ ...pendingWip, status: 'approved', allowed_actions: [] }),
        'POST /work-in-progress/101/reject': ({ body }) => {
          reject.set(body)
          return ok({ ...pendingWip, status: 'rejected', allowed_actions: [] })
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`${P}/billing?${q}`)
    const card = await screen.findByTestId('wip-101')
    await user.click(within(card).getByRole('button', { name: 'Reject valuation for Nov 2026' }))
    const dialog = screen.getByRole('dialog', { name: 'Reject valuation for Nov 2026?' })
    await user.click(within(dialog).getByRole('button', { name: 'Reject' }))
    expect((await within(dialog).findAllByText(/reason/i)).length).toBeGreaterThan(0)
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Wrong period')
    await user.click(within(dialog).getByRole('button', { name: 'Reject' }))
    await waitFor(() => expect(reject.get()).toEqual({ reason: 'Wrong period' }))
    await notice('The valuation for Nov 2026 was rejected.')
  })

  it('opens the approve dialog from the keyboard, closes it with Escape and returns focus to the button', async () => {
    mockApi(wipRoutes(approver))
    const user = userEvent.setup()
    renderApp(`${P}/billing?${q}`)
    const card = await screen.findByTestId('wip-101')
    const button = within(card).getByRole('button', { name: 'Approve valuation for Nov 2026' })
    button.focus()
    await user.keyboard('{Enter}')
    expect(screen.getByRole('dialog', { name: 'Approve valuation for Nov 2026?' })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(button).toHaveFocus()
  })

  it('prepares a valuation for a period that can be valued and sends only the period', async () => {
    const body = lastBody()
    const periods = makePeriods(1, 2026)
    const november = periods.find((period) => period.name === 'Nov 2026')
    mockApi(
      wipRoutes(accountant, {
        'GET /financial-periods?company_id=1': ok(periods),
        'POST /projects/5/wip': ({ body: sent }) => {
          body.set(sent)
          return { status: 201, body: { ...pendingWip, allowed_actions: [] } }
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`${P}/billing?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Prepare a valuation' }))
    const select = await screen.findByLabelText(/^Period/)
    expect(within(select).queryByRole('option', { name: 'Dec 2026' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Prepare valuation' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Choose the period to value.')
    expect(body.get()).toBeUndefined()
    await user.selectOptions(select, 'Nov 2026')
    await user.click(screen.getByRole('button', { name: 'Prepare valuation' }))
    await waitFor(() => expect(body.get()).toEqual({ period_id: november?.id }))
    await notice(/prepared and now waits for approval. Nothing was posted/)
  })

  it('shows the server\'s reason when a valuation already exists for the period, and keeps the choice', async () => {
    mockApi(wipRoutes(accountant, { 'GET /financial-periods?company_id=1': ok(makePeriods(1, 2026)), 'POST /projects/5/wip': fail(409, 'wip_exists', 'Project DMO already has a valuation for Nov 2026.') }))
    const user = userEvent.setup()
    renderApp(`${P}/billing?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Prepare a valuation' }))
    await user.selectOptions(await screen.findByLabelText(/^Period/), 'Nov 2026')
    await user.click(screen.getByRole('button', { name: 'Prepare valuation' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('already has a valuation')
    expect(screen.getByLabelText(/^Period/)).toHaveDisplayValue('Nov 2026')
  })

  it('hides the prepare button from a user who cannot prepare', async () => {
    mockApi(wipRoutes(approver))
    renderApp(`${P}/billing?${q}`)
    await screen.findByTestId('wip-101')
    expect(screen.queryByRole('button', { name: 'Prepare a valuation' })).not.toBeInTheDocument()
  })
})

// ---- Variations ---------------------------------------------------------------------------------------------------------

describe('variations', () => {
  const varRoutes = (me: Me, extra: Record<string, Handler> = {}) => routes(me, { [VARIATIONS]: ok(variations), ...extra })

  it('labels a pending variation as not approved and not in the forecast, and shows what the approved one changes', async () => {
    mockApi(varRoutes(auditor))
    renderApp(`${P}/variations?${q}`)
    expect(await screen.findByTestId('variation-effect-VO-DMO-001')).toHaveTextContent('Not approved — not in the forecast')
    expect(screen.getByTestId('variation-effect-VO-DMO-002')).toHaveTextContent('Included in the revised contract value and the current budget')
    const pending = screen.getByTestId('variation-VO-DMO-001')
    expect(pending).toHaveTextContent('Revenue increase of £1,200.00')
    expect(pending).toHaveTextContent('Cost decrease of £300.00')
    expect(pending).toHaveTextContent('Awaiting approval')
    expect(screen.getByTestId('var-approved-revenue')).toHaveTextContent(pounds(variations.approved_revenue_change_minor))
    expect(screen.getByTestId('var-pending-revenue')).toHaveTextContent('Not approved')
    expect(within(screen.getByTestId('variation-VO-DMO-002')).queryByRole('button')).not.toBeInTheDocument()
    expect(approvedVariation.status).toBe('approved')
  })

  it('offers decisions only where allowed_actions lists them, and says why not for your own variation', async () => {
    mockApi(varRoutes(accountant, { [VARIATIONS]: ok({ ...variations, items: [{ ...pendingVariation, allowed_actions: [], prepared_by: { id: 31, full_name: 'Hannah Doyle', job_title: 'Finance' } }] }) }))
    renderApp(`${P}/variations?${q}`)
    const card = await screen.findByTestId('variation-VO-DMO-001')
    expect(within(card).queryByRole('button')).not.toBeInTheDocument()
    expect(within(card).getByTestId('sod-note')).toHaveTextContent('You prepared this variation VO-DMO-001')
  })

  it('approves with a confirmation and reloads the list', async () => {
    const api = mockApi(varRoutes(approver, { 'POST /project-variations/61/approve': ok({ ...pendingVariation, status: 'approved' }) }))
    const user = userEvent.setup()
    renderApp(`${P}/variations?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Approve variation VO-DMO-001' }))
    const dialog = screen.getByRole('dialog', { name: 'Approve variation VO-DMO-001?' })
    await user.click(within(dialog).getByRole('button', { name: 'Approve' }))
    await notice('The variation VO-DMO-001 was approved.')
    await waitFor(() => expect(api.count(VARIATIONS)).toBe(2))
  })

  it('keeps the dialog open and shows the server\'s refusal when separation of duties is breached', async () => {
    mockApi(varRoutes(approver, { 'POST /project-variations/61/approve': fail(403, 'segregation_of_duties', 'The variation must be approved or rejected by a different user from the preparer.') }))
    const user = userEvent.setup()
    renderApp(`${P}/variations?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Approve variation VO-DMO-001' }))
    const dialog = screen.getByRole('dialog', { name: 'Approve variation VO-DMO-001?' })
    await user.click(within(dialog).getByRole('button', { name: 'Approve' }))
    expect(await within(dialog).findByText(/different user from the preparer/)).toBeInTheDocument()
    expect(screen.queryByText('The variation VO-DMO-001 was approved.')).not.toBeInTheDocument()
  })

  it('refuses an empty variation, then sends signed minor units', async () => {
    const body = lastBody()
    const api = mockApi(
      varRoutes(accountant, {
        'POST /projects/5/variations': ({ body: sent }) => {
          body.set(sent)
          return { status: 201, body: { ...pendingVariation, variation_number: 'VO-DMO-003' } }
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`${P}/variations?${q}`)
    await user.click(await screen.findByRole('button', { name: 'New variation' }))
    await user.click(screen.getByRole('button', { name: 'Prepare variation' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Enter what the variation changes.')
    expect(summary).toHaveTextContent('they cannot both be 0')
    expect(summary).toHaveTextContent('Enter the date the variation takes effect.')
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)

    await user.type(screen.getByLabelText(/^Description/), 'Added piling')
    await user.type(screen.getByLabelText(/^Revenue change/), '-1,250.50')
    await user.type(screen.getByLabelText(/^Cost change/), '300')
    fireEvent.change(screen.getByLabelText(/^Effective on/), { target: { value: '2026-11-05' } })
    await user.click(screen.getByRole('button', { name: 'Prepare variation' }))
    await waitFor(() => expect(body.get()).toEqual({ description: 'Added piling', revenue_change_minor: -125_050, cost_change_minor: 30_000, effective_on: '2026-11-05' }))
    await notice(/Variation VO-DMO-003 was prepared. It is not approved, so it changes nothing yet./)
  })

  it('shows a server field error beside the field and keeps what was typed', async () => {
    mockApi(varRoutes(accountant, { 'POST /projects/5/variations': fail(422, 'variation_empty', 'A variation needs a revenue change or a cost change (not both 0).') }))
    const user = userEvent.setup()
    renderApp(`${P}/variations?${q}`)
    await user.click(await screen.findByRole('button', { name: 'New variation' }))
    await user.type(screen.getByLabelText(/^Description/), 'Added piling')
    await user.type(screen.getByLabelText(/^Revenue change/), '5')
    fireEvent.change(screen.getByLabelText(/^Effective on/), { target: { value: '2026-11-05' } })
    await user.click(screen.getByRole('button', { name: 'Prepare variation' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('not both 0')
    expect(screen.getByLabelText(/^Description/)).toHaveValue('Added piling')
  })

  it('hides New variation from a user who cannot prepare one', async () => {
    mockApi(varRoutes(approver))
    renderApp(`${P}/variations?${q}`)
    await screen.findByTestId('variation-VO-DMO-001')
    expect(screen.queryByRole('button', { name: 'New variation' })).not.toBeInTheDocument()
  })

  it('says plainly when there are no variations', async () => {
    mockApi(varRoutes(auditor, { [VARIATIONS]: ok({ ...variations, items: [], total: 0 }) }))
    renderApp(`${P}/variations?${q}`)
    expect(await screen.findByText('No variations yet')).toBeInTheDocument()
  })
})

// ---- Forecasts ----------------------------------------------------------------------------------------------------------

describe('forecasts', () => {
  const FORECASTS = `GET ${P}/forecasts`
  const forecastRoutes = (me: Me, extra: Record<string, Handler> = {}) => routes(me, { [FORECASTS]: ok(page([pendingForecast, approvedForecast])), ...extra })

  it('lists forecasts with their lines and keeps a history of the figures stored on approval', async () => {
    mockApi(forecastRoutes(auditor))
    renderApp(`${P}/forecasts?${q}`)
    const history = await screen.findByRole('region', { name: 'Forecast history' })
    expect(within(history).getAllByRole('row')).toHaveLength(2)
    expect(history).toHaveTextContent(pounds(approvedForecast.snapshot?.eac_minor ?? 0))
    const pending = screen.getByTestId(`forecast-${pendingForecast.id}`)
    expect(pending).toHaveTextContent('Awaiting approval')
    expect(pending).toHaveTextContent('Contingency')
    expect(within(pending).getByTestId(`forecast-total-${pendingForecast.id}`)).toHaveTextContent(pounds(pendingForecast.total_uncommitted_minor))
    expect(screen.getByTestId('forecast-note')).toHaveTextContent('The uncommitted estimate of the latest approved forecast')
  })

  it('approves a forecast through the confirmation', async () => {
    mockApi(forecastRoutes(approver, { 'POST /project-forecasts/71/approve': ok({ ...pendingForecast, status: 'approved' }) }))
    const user = userEvent.setup()
    renderApp(`${P}/forecasts?${q}`)
    await user.click(await screen.findByRole('button', { name: /^Approve forecast dated/ }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve' }))
    await notice(/The forecast dated .* was approved\./)
  })

  it('prepares a forecast with category lines in minor units, contingency included', async () => {
    const body = lastBody()
    const api = mockApi(
      forecastRoutes(accountant, {
        'POST /projects/5/forecasts': ({ body: sent }) => {
          body.set(sent)
          return { status: 201, body: pendingForecast }
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`${P}/forecasts?${q}`)
    await user.click(await screen.findByRole('button', { name: 'New forecast' }))
    await user.click(screen.getByRole('button', { name: 'Prepare forecast' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Enter the forecast date.')
    expect(summary).toHaveTextContent('Enter an uncommitted estimate for at least one category')
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)

    fireEvent.change(screen.getByLabelText(/^Forecast date \(/), { target: { value: '2026-11-30' } })
    await user.type(screen.getByLabelText(/^Labour/), '3,000.00')
    await user.type(screen.getByLabelText(/^Contingency/), '500')
    await user.type(screen.getByLabelText(/^Commentary/), '  Tight labour  ')
    expect(screen.getByTestId('forecast-form-total')).toHaveTextContent('£3,500.00')
    await user.click(screen.getByRole('button', { name: 'Prepare forecast' }))
    await waitFor(() =>
      expect(body.get()).toEqual({
        forecast_date: '2026-11-30',
        commentary: 'Tight labour',
        lines: [
          { category: 'labour', uncommitted_minor: 300_000 },
          { category: 'contingency', uncommitted_minor: 50_000 },
        ],
      }),
    )
  })

  it('marks a bad amount beside its category', async () => {
    mockApi(forecastRoutes(accountant))
    const user = userEvent.setup()
    renderApp(`${P}/forecasts?${q}`)
    await user.click(await screen.findByRole('button', { name: 'New forecast' }))
    fireEvent.change(screen.getByLabelText(/^Forecast date \(/), { target: { value: '2026-11-30' } })
    await user.type(screen.getByLabelText(/^Labour/), '12.345')
    await user.click(screen.getByRole('button', { name: 'Prepare forecast' }))
    expect(await screen.findByText('Use at most 2 decimal places.')).toBeInTheDocument()
  })

  it('says plainly that until one is approved the uncommitted estimate is 0', async () => {
    mockApi(forecastRoutes(auditor, { [FORECASTS]: ok(page([])) }))
    renderApp(`${P}/forecasts?${q}`)
    expect(await screen.findByText('No forecasts yet')).toBeInTheDocument()
  })
})

// ---- Budget and take-on ----------------------------------------------------------------------------------------------

describe('budget', () => {
  const BUDGETS = `GET ${P}/budgets`
  const TAKE_ONS = `GET ${P}/take-on`
  const budgetRoutes = (me: Me, extra: Record<string, Handler> = {}) => routes(me, { [BUDGETS]: ok(page([])), [TAKE_ONS]: ok(page([])), ...extra })

  it('refuses a budget with no amounts, then sends category lines including contingency', async () => {
    const body = lastBody()
    const api = mockApi(
      budgetRoutes(accountant, {
        'POST /projects/5/budgets': ({ body: sent }) => {
          body.set(sent)
          return { status: 201, body: pendingBudget }
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`${P}/budget?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Create the original budget' }))
    await user.click(screen.getByRole('button', { name: 'Prepare budget' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('The budget total must be above 0')
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)

    await user.type(screen.getByLabelText(/^Materials/), '7,000.00')
    await user.type(screen.getByLabelText(/^Contingency/), '1,000.50')
    expect(screen.getByTestId('budget-form-total')).toHaveTextContent('£8,000.50')
    await user.click(screen.getByRole('button', { name: 'Prepare budget' }))
    await waitFor(() =>
      expect(body.get()).toEqual({
        lines: [
          { category: 'materials', amount_minor: 700_000 },
          { category: 'contingency', amount_minor: 100_050 },
        ],
      }),
    )
    await notice(/original budget was prepared and now waits for approval/)
  })

  it('shows a pending budget by category and explains why another cannot be created', async () => {
    mockApi(budgetRoutes(accountant, { [BUDGETS]: ok(page([pendingBudget])) }))
    renderApp(`${P}/budget?${q}`)
    const card = await screen.findByTestId(`budget-${pendingBudget.id}`)
    expect(within(card).getByTestId(`budget-${pendingBudget.id}-contingency`)).toHaveTextContent(pounds(100_000))
    expect(within(card).getByTestId(`budget-total-${pendingBudget.id}`)).toHaveTextContent(pounds(pendingBudget.total_minor))
    expect(screen.getByTestId('budget-exists-note')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Create the original budget' })).not.toBeInTheDocument()
  })

  it('approves the budget as a different user, and says an approved one cannot be changed', async () => {
    const api = mockApi(budgetRoutes(approver, { [BUDGETS]: ok(page([pendingBudget])), 'POST /project-budgets/81/approve': ok({ ...pendingBudget, status: 'approved' }) }))
    const user = userEvent.setup()
    renderApp(`${P}/budget?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Approve original budget' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve' }))
    await notice('The original budget was approved.')
    expect(api.count(`POST /project-budgets/81/approve`)).toBe(1)
  })

  it('explains an approved budget is immutable', async () => {
    mockApi(budgetRoutes(auditor, { [BUDGETS]: ok(page([{ ...pendingBudget, status: 'approved', allowed_actions: [] }])) }))
    renderApp(`${P}/budget?${q}`)
    expect(await screen.findByText(/An approved budget cannot be changed/)).toBeInTheDocument()
  })

  it('labels a take-on as brought forward and not posted, and shows its cost and billing', async () => {
    mockApi(budgetRoutes(auditor, { [TAKE_ONS]: ok(page([pendingTakeOn])) }))
    renderApp(`${P}/budget?${q}`)
    const card = await screen.findByTestId(`take-on-${pendingTakeOn.id}`)
    expect(within(card).getByTestId(`take-on-label-${pendingTakeOn.id}`)).toHaveTextContent(TAKE_ON_LABEL)
    expect(within(card).getByTestId(`take-on-cost-${pendingTakeOn.id}`)).toHaveTextContent(pounds(pendingTakeOn.total_cost_minor))
    expect(within(card).getByTestId(`take-on-billed-${pendingTakeOn.id}`)).toHaveTextContent(pounds(pendingTakeOn.billed_minor))
  })

  it('records a take-on with cost categories (no contingency) and billed to date', async () => {
    const body = lastBody()
    const api = mockApi(
      budgetRoutes(accountant, {
        'POST /projects/5/take-on': ({ body: sent }) => {
          body.set(sent)
          return { status: 201, body: pendingTakeOn }
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`${P}/budget?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Record a take-on' }))
    const form = screen.getByRole('form', { name: 'Record a take-on' })
    expect(within(form).queryByLabelText(/^Contingency/)).not.toBeInTheDocument()
    await user.click(within(form).getByRole('button', { name: 'Prepare take-on' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Enter the take-on date.')
    expect(summary).toHaveTextContent('Enter a reference.')
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)

    fireEvent.change(within(form).getByLabelText(/^Take-on date/), { target: { value: '2026-08-31' } })
    await user.type(within(form).getByLabelText(/^Reference/), ' TO-1 ')
    await user.type(within(form).getByLabelText(/^Materials/), '6,000.00')
    await user.type(within(form).getByLabelText(/^Labour/), '1,500.00')
    await user.type(within(form).getByLabelText(/^Billed to date/), '8,000.00')
    await user.click(within(form).getByRole('button', { name: 'Prepare take-on' }))
    await waitFor(() =>
      expect(body.get()).toEqual({
        take_on_date: '2026-08-31',
        reference: 'TO-1',
        costs: [
          { category: 'materials', amount_minor: 600_000 },
          { category: 'labour', amount_minor: 150_000 },
        ],
        billed_minor: 800_000,
      }),
    )
  })

  it('shows the server\'s closed-period refusal beside the date', async () => {
    mockApi(budgetRoutes(accountant, { 'POST /projects/5/take-on': fail(422, 'take_on_period_not_closed', 'The take-on date 2026-11-01 must fall in a closed period.') }))
    const user = userEvent.setup()
    renderApp(`${P}/budget?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Record a take-on' }))
    const form = screen.getByRole('form', { name: 'Record a take-on' })
    fireEvent.change(within(form).getByLabelText(/^Take-on date/), { target: { value: '2026-11-01' } })
    await user.type(within(form).getByLabelText(/^Reference/), 'TO-2')
    await user.type(within(form).getByLabelText(/^Materials/), '10')
    await user.click(within(form).getByRole('button', { name: 'Prepare take-on' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('must fall in a closed period')
    expect(within(form).getByLabelText(/^Take-on date/)).toHaveAttribute('aria-invalid', 'true')
  })
})

// ---- Retention ---------------------------------------------------------------------------------------------------------------

describe('retention', () => {
  const retentionRoutes = (me: Me, extra: Record<string, Handler> = {}) => routes(me, { [RETENTION_LIST]: ok(companyRetention), [SCHEDULE]: ok(schedule), ...extra })

  it('shows the amount held, the amount due after more than one year with its own test id, and the tranches with expected dates', async () => {
    mockApi(retentionRoutes(reader))
    renderApp(`${P}/retention?${q}`)
    expect(await screen.findByTestId('retention-held')).toHaveTextContent(pounds(schedule.held_minor))
    expect(screen.getByTestId('retention-due-after-one-year')).toHaveTextContent(pounds(schedule.due_after_one_year_minor))
    expect(screen.getByTestId('retention-disclosure')).toHaveTextContent('due after more than one year')
    const tranches = screen.getByRole('region', { name: 'Retention tranches of CT-UK-2025-910' })
    const [one, two] = schedule.tranches
    expect(within(tranches).getByRole('row', { name: /1\. Practical completion certificate/ })).toHaveTextContent(pounds(one?.amount_minor ?? 0))
    expect(within(tranches).getByRole('row', { name: /1\. Practical completion certificate/ })).toHaveTextContent('Expected, not yet released')
    expect(within(tranches).getByRole('row', { name: /2\. Making good defects certificate/ })).toHaveTextContent(pounds(two?.amount_minor ?? 0))
    expect(within(tranches).getAllByText(/\d{2} [A-Z][a-z]{2} \d{4}/)).toHaveLength(2)
    expect(screen.getByText('Nothing released yet')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'AR-UK-2026-09-0004' })).toHaveAttribute('href', '/gl/journals/21?entity=MCUK')
  })

  it('shows released tranches with their invoice, journal and receipt status, and links to the release', async () => {
    mockApi(retentionRoutes(reader, { [SCHEDULE]: ok(releasedSchedule) }))
    renderApp(`${P}/retention?${q}`)
    const releases = await screen.findByRole('region', { name: 'Retention releases of CT-UK-2025-910' })
    const row = within(releases).getByRole('row', { name: /PC-DEMO-001/ })
    expect(within(row).getByRole('link', { name: 'INV-DEMO-5240' })).toHaveAttribute('href', '/ar/invoices/77?entity=MCUK')
    expect(within(row).getByRole('link', { name: 'AR-UK-2026-11-0009' })).toHaveAttribute('href', '/gl/journals/88?entity=MCUK')
    expect(within(row).getByTestId('receipt-status')).toHaveTextContent('Partly received')
    expect(within(row).getByRole('link', { name: 'PC-DEMO-001' })).toHaveAttribute('href', `${P}/retention/releases/41?entity=MCUK`)
    const tranches = screen.getByRole('region', { name: 'Retention tranches of CT-UK-2025-910' })
    expect(within(tranches).getByRole('row', { name: /1\. Practical completion certificate/ })).toHaveTextContent('Released')
  })

  it('shows nothing to release when the project holds no retention', async () => {
    mockApi(retentionRoutes(auditor, { [RETENTION_LIST]: ok({ ...companyRetention, items: [], total: 0 }) }))
    renderApp(`${P}/retention?${q}`)
    expect(await screen.findByText('No retention on this project')).toBeInTheDocument()
  })

  it('offers a release only when the server lists prepare_release', async () => {
    mockApi(retentionRoutes(auditor, { [SCHEDULE]: ok({ ...schedule, allowed_actions: [] }) }))
    renderApp(`${P}/retention?${q}`)
    await screen.findByTestId('retention-held')
    expect(screen.queryByRole('button', { name: 'Prepare a release' })).not.toBeInTheDocument()
  })

  it('validates the release form, previews the server amount, sends the certificate and opens the release', async () => {
    const body = lastBody()
    const api = mockApi(
      retentionRoutes(accountant, {
        'POST /contracts/4/retention-releases': ({ body: sent }) => {
          body.set(sent)
          return { status: 201, body: pendingRelease }
        },
        'GET /retention-releases/42': ok(pendingRelease),
      }),
    )
    const user = userEvent.setup()
    renderApp(`${P}/retention?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Prepare a release' }))
    expect(screen.getByTestId('release-preview')).toHaveTextContent(`${pounds(320_000)} would be released, out of ${pounds(schedule.held_minor)} held`)
    await user.click(screen.getByRole('button', { name: 'Prepare release' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Enter the certificate number.')
    expect(summary).toHaveTextContent('Enter the certificate date')
    expect(summary).toHaveTextContent('Enter the release invoice number.')
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)

    await user.type(screen.getByLabelText(/^Certificate number/), ' PC-DEMO-002 ')
    fireEvent.change(screen.getByLabelText(/^Certificate date/), { target: { value: '2026-11-21' } })
    await user.type(screen.getByLabelText(/^Release invoice number/), 'INV-DEMO-5241')
    await user.click(screen.getByRole('button', { name: 'Prepare release' }))
    await waitFor(() => expect(body.get()).toEqual({ certificate_type: 'practical_completion', certificate_number: 'PC-DEMO-002', certificate_date: '2026-11-21', release_invoice_number: 'INV-DEMO-5241' }))
    expect(await screen.findByTestId('release-certificate')).toHaveTextContent('PC-DEMO-002')
    expect(screen.getByTestId('location')).toHaveTextContent(`${P}/retention/releases/42`)
    await notice(/waits for approval by a different user. Nothing is posted yet./)
  })

  it('previews all that is held for the final certificate and removes a certificate that is already used', async () => {
    mockApi(retentionRoutes(accountant, { [SCHEDULE]: ok(releasedSchedule) }))
    const user = userEvent.setup()
    renderApp(`${P}/retention?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Prepare a release' }))
    const select = screen.getByLabelText(/^Certificate \(/)
    expect(within(select).getAllByRole('option').map((option) => option.textContent)).toEqual(['Choose a certificate', 'Making good defects certificate (final)'])
    expect(screen.getByTestId('release-preview')).toHaveTextContent(`${pounds(releasedSchedule.held_minor)} would be released`)
  })

  it('shows the server\'s reason when nothing is held, and keeps the form', async () => {
    mockApi(retentionRoutes(accountant, { 'POST /contracts/4/retention-releases': fail(409, 'no_retention_held', 'There is no retention held on this contract to release.') }))
    const user = userEvent.setup()
    renderApp(`${P}/retention?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Prepare a release' }))
    await user.type(screen.getByLabelText(/^Certificate number/), 'PC-1')
    fireEvent.change(screen.getByLabelText(/^Certificate date/), { target: { value: '2026-11-21' } })
    await user.type(screen.getByLabelText(/^Release invoice number/), 'INV-1')
    await user.click(screen.getByRole('button', { name: 'Prepare release' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('There is no retention held on this contract to release.')
    expect(screen.getByLabelText(/^Certificate number/)).toHaveValue('PC-1')
  })

  it('shows a pending release with its amounts, says no journal exists yet, and approves it', async () => {
    const api = mockApi(routes(approver, { 'GET /retention-releases/42': ok(pendingRelease), 'POST /retention-releases/42/approve': ok({ ...pendingRelease, status: 'posted' }) }))
    const user = userEvent.setup()
    renderApp(`${P}/retention/releases/42?${q}`)
    expect(await screen.findByTestId('release-amount')).toHaveTextContent(pounds(pendingRelease.release_minor))
    expect(screen.getByTestId('release-held-before')).toHaveTextContent(pounds(pendingRelease.held_before_minor))
    expect(screen.getByTestId('release-held-after')).toHaveTextContent(pounds(pendingRelease.held_after_minor))
    expect(screen.getByText('Created and posted when the release is approved')).toBeInTheDocument()
    expect(screen.getByText('Not posted')).toBeInTheDocument()
    expect(screen.getByText(/debits the customer's debtor account \(1100\) and credits contract asset/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Approve retention release PC-DEMO-002' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve' }))
    await notice('The retention release PC-DEMO-002 was approved.')
    expect(api.count('POST /retention-releases/42/approve')).toBe(1)
  })

  it('shows a posted release with its invoice, journal and receipt, and no decision buttons', async () => {
    mockApi(routes(approver, { 'GET /retention-releases/41': ok(postedRelease) }))
    renderApp(`${P}/retention/releases/41?${q}`)
    expect(await screen.findByRole('link', { name: 'INV-DEMO-5240' })).toHaveAttribute('href', '/ar/invoices/77?entity=MCUK')
    expect(screen.getByRole('link', { name: 'AR-UK-2026-11-0009' })).toHaveAttribute('href', '/gl/journals/88?entity=MCUK')
    expect(screen.getByTestId('receipt-status')).toHaveTextContent('Received in full')
    expect(screen.getByRole('link', { name: 'RCT-DEMO-0014' })).toHaveAttribute('href', '/ar/receipts/14?entity=MCUK')
    expect(screen.queryByRole('button', { name: /Approve|Reject/ })).not.toBeInTheDocument()
  })

  it('says the preparer cannot approve their own release', async () => {
    mockApi(routes(arOfficer, { 'GET /retention-releases/42': ok({ ...pendingRelease, allowed_actions: [] }) }))
    renderApp(`${P}/retention/releases/42?${q}`)
    expect(await screen.findByTestId('sod-note')).toHaveTextContent('You prepared this retention release PC-DEMO-002, so a different user must approve or reject it')
    expect(screen.queryByRole('button', { name: /Approve|Reject/ })).not.toBeInTheDocument()
  })

  it('rejects a release with a reason', async () => {
    const body = lastBody()
    mockApi(
      routes(approver, {
        'GET /retention-releases/42': ok(pendingRelease),
        'POST /retention-releases/42/reject': ({ body: sent }) => {
          body.set(sent)
          return ok({ ...pendingRelease, status: 'rejected' })
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`${P}/retention/releases/42?${q}`)
    await user.click(await screen.findByRole('button', { name: 'Reject retention release PC-DEMO-002' }))
    await user.type(within(screen.getByRole('dialog')).getByLabelText(/^Reason/), 'Certificate not signed')
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Reject' }))
    await waitFor(() => expect(body.get()).toEqual({ reason: 'Certificate not signed' }))
  })

  it('shows another entity\'s release as belonging to it, with no amounts or actions', async () => {
    mockApi(routes(approver, { 'GET /retention-releases/42': ok({ ...pendingRelease, company_id: 2 }) }))
    renderApp(`${P}/retention/releases/42?${q}`)
    expect(await screen.findByTestId('wrong-entity')).toBeInTheDocument()
    expect(screen.queryByTestId('release-amount')).not.toBeInTheDocument()
  })
})

// ---- AC13: revenue to ledger lines ------------------------------------------------------------------------------------

describe('revenue lines behind the ledger revenue figure', () => {
  const billingRoutes = (me: Me, value = billing) => routes(me, { [BILLING]: ok(value), [FINANCE]: ok(finance), 'GET /work-in-progress?company_id=1': ok(page([])) })

  it('lists each ledger line with a journal link and a total equal to the figure', async () => {
    mockApi(billingRoutes(reader))
    renderApp(`${P}/billing?${q}`)
    const section = await screen.findByTestId('ledger-revenue-lines')
    expect(section).toHaveAttribute('id', 'ledger-revenue-lines')
    const lines = within(section).getByRole('region', { name: 'Revenue ledger lines' })
    expect(within(lines).getByRole('link', { name: 'JNL-UK-2026-0412' })).toHaveAttribute('href', '/gl/journals/812?entity=MCUK')
    expect(within(lines).getByRole('link', { name: 'Journal 813' })).toHaveAttribute('href', '/gl/journals/813?entity=MCUK')
    expect(within(lines).getAllByText('Contract revenue', { exact: false })).toHaveLength(2)
    expect(within(lines).getByText(pounds(100_000))).toBeInTheDocument()
    expect(within(lines).getByText(pounds(150_000))).toBeInTheDocument()
    const sum = billing.revenue_lines.reduce((total, line) => total + line.amount_minor, 0)
    expect(sum).toBe(billing.ledger_revenue_minor)
    expect(screen.getByTestId('revenue-lines-total')).toHaveTextContent(pounds(billing.ledger_revenue_minor))
    expect(screen.getByTestId('billed-ledger-revenue')).toHaveTextContent(pounds(billing.ledger_revenue_minor))
  })

  it('says so when no revenue is posted to the ledger for the project', async () => {
    mockApi(billingRoutes(auditor, { ...billing, ledger_revenue_minor: 0, revenue_lines: [] }))
    renderApp(`${P}/billing?${q}`)
    expect(await screen.findByText(`No revenue posted to the ledger for this project at ${formatDate(AS_AT)}`)).toBeInTheDocument()
    expect(screen.queryByTestId('revenue-lines-total')).toBeNull()
  })

  it('links the Summary figure to the section, keeping the entity and the as-at date', async () => {
    mockApi(routes(auditor, { [FINANCE]: ok(finance) }))
    renderApp(`${P}/summary?${q}`)
    const figure = await screen.findByTestId('pf-ledger-revenue')
    expect(within(figure).getByRole('link', { name: 'View the ledger lines behind this revenue' })).toHaveAttribute('href', `${P}/billing?entity=MCUK&as_at=${AS_AT}#ledger-revenue-lines`)
  })
})
