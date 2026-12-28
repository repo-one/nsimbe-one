import { fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { page } from '../../test/apFixtures'
import { makeMe } from '../../test/glFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { CustomerSummary } from '../../types/ar'
import type { ContractFxSummary } from '../../types/treasury'
import { contract, fxSummary, treasurer } from './treasuryFixtures'

/** Day 6 (AC2): billing basis, retention terms, expected completion and milestone planned dates on contracts. */

const customer: CustomerSummary = {
  id: 8,
  company_id: 1,
  code: 'CUS-DEMO',
  name: 'Demo Customer BV',
  country_code: 'NL',
  currency_code: 'USD',
  payment_terms_days: 30,
  credit_limit_minor: null,
  is_active: true,
  allowed_actions: [],
  created_at: '2025-01-01T00:00:00Z',
  updated_at: '2025-01-01T00:00:00Z',
}
const currencies = [
  { code: 'GBP', name: 'Pound sterling', symbol: '£', minor_units: 2, functional_for: [] },
  { code: 'USD', name: 'US dollar', symbol: '$', minor_units: 2, functional_for: [] },
]
const today = new Date().toISOString().slice(0, 10)
const todaySummary: ContractFxSummary = { ...fxSummary, as_at: today }

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), ...extra }
}
const formRoutes = (extra: Record<string, Handler> = {}) =>
  routes(treasurer, { 'GET /customers?company_id=1&limit=100&offset=0': ok(page([customer])), 'GET /projects?company_id=1': ok([]), 'GET /currencies': ok(currencies), ...extra })

async function fillHeader(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText(/^Contract number/), 'CT-UK-2025-902')
  await user.selectOptions(screen.getByLabelText(/^Customer/), '8')
  await user.type(screen.getByLabelText(/^Title/), 'Road works')
  await user.type(screen.getByLabelText(/^Contract value/), '10,000.00')
  fireEvent.change(screen.getByLabelText(/^Signed on/), { target: { value: '2025-06-02' } })
}

describe('register a contract: billing basis and retention terms', () => {
  it('starts on milestones with no retention and the default first-tranche share and defects period', async () => {
    mockApi(formRoutes())
    renderApp('/treasury/contracts/new?entity=MCUK')
    expect(await screen.findByLabelText(/^Billing basis/)).toHaveValue('milestones')
    expect(screen.getByLabelText(/^Retention rate/)).toHaveValue('0.00')
    expect(screen.getByLabelText(/^Released on practical completion/)).toHaveValue('50.00')
    expect(screen.getByLabelText(/^Defects period/)).toHaveValue('12')
  })

  it('registers an interim-applications contract with no milestones, sending the terms as 2 dp text and months as a number', async () => {
    let body: Record<string, unknown> | undefined
    mockApi(
      formRoutes({
        'POST /contracts': ({ body: sent }) => {
          body = sent as Record<string, unknown>
          return { status: 201, body: { ...contract, billing_basis: 'applications', milestones: [], milestones_count: 0 } }
        },
        'GET /contracts/4': ok({ ...contract, billing_basis: 'applications', milestones: [], milestones_count: 0, allowed_actions: [] }),
        [`GET /contracts/4/fx-summary?as_at=${today}`]: ok(todaySummary),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/contracts/new?entity=MCUK')
    await fillHeader(user)
    await user.selectOptions(screen.getByLabelText(/^Billing basis/), 'applications')
    expect(screen.getByRole('heading', { name: 'Milestones (optional)' })).toBeInTheDocument()
    await user.clear(screen.getByLabelText(/^Retention rate/))
    await user.type(screen.getByLabelText(/^Retention rate/), '5')
    await user.clear(screen.getByLabelText(/^Released on practical completion/))
    await user.type(screen.getByLabelText(/^Released on practical completion/), '40')
    await user.clear(screen.getByLabelText(/^Defects period/))
    await user.type(screen.getByLabelText(/^Defects period/), '18')
    fireEvent.change(screen.getByLabelText(/^Expected practical completion/), { target: { value: '2026-12-15' } })
    expect(screen.getByTestId('amounts-total')).toHaveTextContent('no milestones entered')
    await user.click(screen.getByRole('button', { name: 'Register contract' }))
    await waitFor(() => expect(body).toBeDefined())
    expect(body).toEqual({
      company_id: 1,
      contract_number: 'CT-UK-2025-902',
      customer_id: 8,
      project_id: null,
      title: 'Road works',
      currency_code: 'USD',
      contract_value_minor: 1_000_000,
      signed_on: '2025-06-02',
      billing_basis: 'applications',
      retention_rate: '5.00',
      retention_release_1_share: '40.00',
      defects_period_months: 18,
      expected_completion_on: '2026-12-15',
      milestones: [],
    })
  })

  it('still needs milestones when the basis is milestones', async () => {
    const api = mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/treasury/contracts/new?entity=MCUK')
    await fillHeader(user)
    await user.click(screen.getByRole('button', { name: 'Register contract' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Milestone 1 code: Enter a code.')
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)
  })

  it('checks a milestone given under interim applications by the Day 5 rules, and sends its planned date', async () => {
    let body: Record<string, unknown> | undefined
    mockApi(
      formRoutes({
        'POST /contracts': ({ body: sent }) => {
          body = sent as Record<string, unknown>
          return { status: 201, body: contract }
        },
        'GET /contracts/4': ok({ ...contract, allowed_actions: [] }),
        [`GET /contracts/4/fx-summary?as_at=${today}`]: ok(todaySummary),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/contracts/new?entity=MCUK')
    await fillHeader(user)
    await user.selectOptions(screen.getByLabelText(/^Billing basis/), 'applications')
    await user.type(screen.getByLabelText(/^Milestone 1 code/), 'A1')
    await user.click(screen.getByRole('button', { name: 'Register contract' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Milestone 1 description: Enter a description.')
    expect(body).toBeUndefined()
    await user.type(screen.getByLabelText(/^Milestone 1 description/), 'Whole job')
    await user.type(screen.getByLabelText(/^Milestone 1 share/), '100')
    await user.type(screen.getByLabelText(/^Milestone 1 amount/), '10,000.00')
    fireEvent.change(screen.getByLabelText(/^Milestone 1 planned date/), { target: { value: '2026-01-31' } })
    await user.click(screen.getByRole('button', { name: 'Register contract' }))
    await waitFor(() => expect(body).toBeDefined())
    expect(body?.milestones).toEqual([{ code: 'A1', description: 'Whole job', share_percent: '100.00', amount_minor: 1_000_000, planned_on: '2026-01-31' }])
  })

  it('refuses a retention rate above 20, a share of 100 and a defects period above 60, and sends nothing', async () => {
    const api = mockApi(formRoutes())
    const user = userEvent.setup()
    renderApp('/treasury/contracts/new?entity=MCUK')
    await fillHeader(user)
    await user.selectOptions(screen.getByLabelText(/^Billing basis/), 'applications')
    await user.clear(screen.getByLabelText(/^Retention rate/))
    await user.type(screen.getByLabelText(/^Retention rate/), '25')
    await user.clear(screen.getByLabelText(/^Released on practical completion/))
    await user.type(screen.getByLabelText(/^Released on practical completion/), '100')
    await user.clear(screen.getByLabelText(/^Defects period/))
    await user.type(screen.getByLabelText(/^Defects period/), '61')
    await user.click(screen.getByRole('button', { name: 'Register contract' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('The retention rate cannot be more than 20.00%.')
    expect(summary).toHaveTextContent('The share must be above 0 and below 100.')
    expect(summary).toHaveTextContent('The defects period cannot be more than 60 months.')
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)
    expect(screen.getByLabelText(/^Retention rate/)).toHaveAttribute('aria-invalid', 'true')
  })

  it('shows the server\'s refusal of the retention terms and keeps what was typed', async () => {
    mockApi(formRoutes({ 'POST /contracts': fail(422, 'invalid_retention_rate', 'retention_rate must be between 0 and 20.') }))
    const user = userEvent.setup()
    renderApp('/treasury/contracts/new?entity=MCUK')
    await fillHeader(user)
    await user.selectOptions(screen.getByLabelText(/^Billing basis/), 'applications')
    await user.click(screen.getByRole('button', { name: 'Register contract' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('retention_rate must be between 0 and 20.')
    expect(screen.getByLabelText(/^Title/)).toHaveValue('Road works')
  })
})

describe('contract detail: terms and the way to project finance', () => {
  const detail = { ...contract, allowed_actions: [], billing_basis: 'applications' as const, retention_rate: '5.00', retention_release_1_share: '40.00', defects_period_months: 18, expected_completion_on: '2026-12-15' }
  const reader = makeMe(66, 'pia.reader', 'Pia Reader', ['contracts.read', 'projects.finance.read'])
  const treasuryOnly = makeMe(67, 'tom.reader', 'Tom Reader', ['contracts.read'])
  const detailRoutes = (me: Me, value = detail) => routes(me, { 'GET /contracts/4': ok(value), [`GET /contracts/4/fx-summary?as_at=${today}`]: ok(todaySummary) })

  it('shows the billing basis, the retention terms and the expected completion, and each milestone\'s planned date', async () => {
    mockApi(detailRoutes(reader, { ...detail, milestones: [{ ...(contract.milestones[0] as object), planned_on: '2026-02-27' } as (typeof contract.milestones)[number], contract.milestones[1] as (typeof contract.milestones)[number]] }))
    renderApp('/treasury/contracts/4?entity=MCUK')
    expect(await screen.findByTestId('billing-basis')).toHaveTextContent('Interim applications')
    expect(screen.getByTestId('retention-terms')).toHaveTextContent('5.00% held; 40.00% released on practical completion, the rest after a defects period of 18 months')
    expect(screen.getByTestId('expected-completion')).toHaveTextContent('15 Dec 2026')
    expect(screen.getByText('27 Feb 2026')).toBeInTheDocument()
    expect(screen.getByText('Not set', { selector: 'span.meta' })).toBeInTheDocument()
  })

  it('links to the project summary and the retention schedule for a user who may read project finance', async () => {
    mockApi(detailRoutes(reader))
    renderApp('/treasury/contracts/4?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'DMO summary' })).toHaveAttribute('href', '/projects/3/summary?entity=MCUK')
    expect(screen.getByRole('link', { name: 'retention schedule' })).toHaveAttribute('href', '/projects/3/retention?entity=MCUK')
  })

  it('does not offer a link the caller may not follow, and omits the retention link when there is no retention', async () => {
    mockApi(detailRoutes(treasuryOnly, { ...detail, retention_rate: '0.00' }))
    renderApp('/treasury/contracts/4?entity=MCUK')
    const links = await screen.findByTestId('project-links')
    expect(links).toHaveTextContent('Project finance: DMO summary')
    expect(links.querySelectorAll('a')).toHaveLength(0)
    expect(screen.queryByText('retention schedule')).not.toBeInTheDocument()
  })

  it('says a contract billed on interim applications has no milestones', async () => {
    mockApi(detailRoutes(reader, { ...detail, milestones: [], milestones_count: 0 }))
    renderApp('/treasury/contracts/4?entity=MCUK')
    expect(await screen.findByText('No milestones')).toBeInTheDocument()
  })
})
