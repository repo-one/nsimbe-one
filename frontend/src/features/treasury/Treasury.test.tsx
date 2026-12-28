import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { approvalItem, page } from '../../test/apFixtures'
import { makePeriod } from '../../test/fixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { CurrencyExposure, FxExposure, FxRate, LiquidityForecast, RevaluationSummary } from '../../types/treasury'
import { SOURCE_LABEL } from '../gl/glCommon'
import { approvalPath } from '../approvals/approvalsCommon'
import { approver, cashPosition, felixRef, noTreasury, preview, readOnly, revaluation, tessaRef, treasurer } from './treasuryFixtures'

const today = new Date().toISOString().slice(0, 10)

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), ...extra }
}

const currencies = [
  { code: 'GBP', name: 'Pound sterling', symbol: '£', minor_units: 2, functional_for: [{ id: 1, code: 'MCUK', short_name: 'Marrenby UK' }] },
  { code: 'EUR', name: 'Euro', symbol: '€', minor_units: 2, functional_for: [{ id: 2, code: 'MIEG', short_name: 'Marrenby Europe' }] },
  { code: 'USD', name: 'US dollar', symbol: '$', minor_units: 2, functional_for: [] },
]

const rate = (id: number, from: string, to: string, value: string, source: FxRate['source'], extra: Partial<FxRate> = {}): FxRate => ({
  id,
  from_currency: from,
  to_currency: to,
  rate_date: '2026-01-12',
  rate: value,
  rate_type: 'daily',
  source,
  is_synthetic: true,
  created_by: null,
  ...extra,
})

const txnTexts = (scope: HTMLElement) => within(scope).getAllByTestId('txn-cell').map((cell) => cell.textContent)

const RATES_KEY = 'GET /exchange-rates?limit=25&offset=0'

// ---- Cash position ------------------------------------------------------------------------------------------------------

describe('cash position', () => {
  it('shows each bank account in its own currency, the carrying amount, the statement and the last reconciliation', async () => {
    mockApi(routes(treasurer, { [`GET /treasury/cash-position?company_id=1&as_at=${today}`]: ok(cashPosition('company')) }))
    renderApp('/treasury/cash?entity=MCUK')

    const region = await screen.findByRole('region', { name: 'MCUK bank accounts' })
    expect(within(region).getAllByText('£50,000.00 Dr')).toHaveLength(2) // balance and carrying amount
    expect(within(region).getByText('USD 10,000.00 Dr')).toBeInTheDocument()
    expect(within(region).getByText('£7,900.00 Dr')).toBeInTheDocument()
    expect(within(region).getByText('No statement imported')).toBeInTheDocument()
    expect(within(region).getByText('Not yet reconciled')).toBeInTheDocument()
    expect(screen.getByTestId('cash-total-MCUK')).toHaveTextContent('Total carrying amount in GBP: £57,900.00')
    expect(screen.queryByTestId('group-total')).not.toBeInTheDocument()
  })

  it('shows the group, with a group total only when every rate exists, otherwise the missing pairs', async () => {
    mockApi(routes(treasurer, { [`GET /treasury/cash-position?as_at=${today}`]: ok(cashPosition('group', { group_total_minor: null, missing_rates: ['AEDGBP on 2026-01-31'] })) }))
    renderApp('/treasury/cash?entity=GROUP')

    const total = await screen.findByTestId('group-total')
    expect(total).toHaveTextContent('A group total cannot be shown.')
    expect(within(total).getByRole('list', { name: 'Missing rates' })).toHaveTextContent('AEDGBP on 2026-01-31')
    expect(screen.getByRole('heading', { name: 'MCUK - Marrenby UK (GBP)' })).toBeInTheDocument()
  })

  it('shows each entity in its own currency in the group view, with its group-currency value and rate', async () => {
    const base = cashPosition('group')
    const mieg = { company: { id: 2, code: 'MIEG', short_name: 'Marrenby Europe' }, functional_currency: 'EUR', accounts: [], total_functional_minor: 120_000, rate_to_group: '0.8700', total_group_minor: 104_400 }
    mockApi(routes(treasurer, { [`GET /treasury/cash-position?as_at=${today}`]: ok({ ...base, companies: [...base.companies, mieg] }) }))
    renderApp('/treasury/cash?entity=GROUP')
    expect(await screen.findByTestId('cash-total-MIEG')).toHaveTextContent('€1,200.00')
    expect(screen.getByTestId('cash-total-MIEG')).toHaveTextContent('£1,044.00 at 0.8700')
    expect(screen.getByText('No bank accounts in MIEG')).toBeInTheDocument()
  })

  it('shows a group total when the rates exist', async () => {
    mockApi(routes(treasurer, { [`GET /treasury/cash-position?as_at=${today}`]: ok(cashPosition('group')) }))
    renderApp('/treasury/cash?entity=GROUP')
    expect(await screen.findByTestId('group-total')).toHaveTextContent('£71,000.00')
  })

  it('is restricted without fx.read and never asks the server', async () => {
    const api = mockApi(routes(noTreasury))
    renderApp('/treasury/cash?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('fx.read')
    expect(api.calls.some((call) => call.includes('cash-position'))).toBe(false)
  })

  it('offers a retry after an error', async () => {
    const key = `GET /treasury/cash-position?company_id=1&as_at=${today}`
    let attempts = 0
    mockApi(routes(treasurer, { [key]: () => (++attempts === 1 ? fail(500, 'server_error', 'The server stumbled.') : ok(cashPosition('company'))) }))
    const user = userEvent.setup()
    renderApp('/treasury/cash?entity=MCUK')
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load the cash position')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('region', { name: 'MCUK bank accounts' })).toBeInTheDocument()
  })

  it('asks for an entity on the other tabs in the group view, and lists all eight tabs', async () => {
    mockApi(routes(treasurer))
    renderApp('/treasury/rates?entity=GROUP')
    expect(await screen.findByRole('heading', { name: 'Choose an entity' })).toBeInTheDocument()
    const tabs = screen.getByRole('navigation', { name: 'FX and Treasury sections' })
    expect(within(tabs).getAllByRole('link').map((link) => link.textContent)).toEqual([
      'Cash position',
      'Currencies and rates',
      'Revaluation',
      'Exposure',
      'Contracts',
      'FX transactions',
      'Liquidity',
      'Intercompany',
    ])
  })

  it.each(['revaluations', 'revaluations/new', 'exposure', 'contracts', 'contracts/new', 'transactions', 'transactions/new', 'liquidity', 'intercompany', 'intercompany/new', 'revaluations/5'])(
    'asks for an entity instead of failing on %s in the group view',
    async (path) => {
      const api = mockApi(routes(treasurer))
      renderApp(`/treasury/${path}?entity=GROUP`)
      expect(await screen.findByRole('heading', { name: 'Choose an entity' })).toBeInTheDocument()
      expect(api.calls.filter((call) => /treasury|fx-|contracts|intercompany/.test(call))).toEqual([])
    },
  )

  it('opens from the navigation and from the bare /treasury address', async () => {
    mockApi(routes(treasurer, { [`GET /treasury/cash-position?company_id=1&as_at=${today}`]: ok(cashPosition('company')) }))
    renderApp('/treasury?entity=MCUK')
    expect(await screen.findByRole('heading', { level: 1, name: 'Cash position' })).toBeInTheDocument()
    const nav = screen.getAllByRole('navigation', { name: 'Main navigation' })[0] as HTMLElement
    expect(within(nav).getByRole('link', { name: 'FX and Treasury' })).toHaveAttribute('aria-current', 'page')
  })
})

// ---- Currencies and rates -----------------------------------------------------------------------------------------------

describe('currencies and rates', () => {
  const list = page([rate(1, 'EUR', 'GBP', '0.8500', 'synthetic_bar'), rate(2, 'USD', 'GBP', '0.7900', 'synthetic_demo'), rate(3, 'EUR', 'USD', '1.0800', 'manual', { created_by: tessaRef })])

  it('lists currencies with precision and functional use, and every rate with its source label and the exact-date statement', async () => {
    mockApi(routes(readOnly, { 'GET /currencies': ok(currencies), [RATES_KEY]: ok(list) }))
    renderApp('/treasury/rates?entity=MCUK')

    const table = await screen.findByRole('region', { name: 'Exchange rate list' })
    expect(within(table).getByText('Synthetic (bar)')).toBeInTheDocument()
    expect(within(table).getByText('Synthetic (demo)')).toBeInTheDocument()
    expect(within(table).getByText(/Entered/)).toHaveTextContent('by Tessa Lindqvist')
    expect(within(table).getByText('EUR to GBP')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Currency list' })).toHaveTextContent('MCUK')
    expect(screen.getByText(/looked up for the exact date only/)).toBeInTheDocument()
    expect(screen.getByText(/Every rate in Nsimbe One is synthetic/)).toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Add a rate' })).not.toBeInTheDocument()
  })

  it('filters by pair through the server', async () => {
    const api = mockApi(routes(readOnly, { 'GET /currencies': ok(currencies), [RATES_KEY]: ok(list), 'GET /exchange-rates?from=USD&limit=25&offset=0': ok(page([list.items[1] as FxRate])) }))
    const user = userEvent.setup()
    renderApp('/treasury/rates?entity=MCUK')
    const filters = await screen.findByRole('form', { name: 'Rate filters' })
    await user.selectOptions(within(filters).getByLabelText('From currency'), 'USD')
    await waitFor(() => expect(api.calls).toContain('GET /exchange-rates?from=USD&limit=25&offset=0'))
    await waitFor(() => expect(within(screen.getByRole('region', { name: 'Exchange rate list' })).queryByText('EUR to GBP')).not.toBeInTheDocument())
  })

  it('adds a rate as 4 dp text and reloads the list', async () => {
    let posted: unknown
    const api = mockApi(
      routes(treasurer, {
        'GET /currencies': ok(currencies),
        [RATES_KEY]: ok(list),
        'POST /exchange-rates': ({ body }) => {
          posted = body
          return { status: 201, body: rate(9, 'EUR', 'GBP', '0.8500', 'manual') }
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/rates?entity=MCUK')
    const form = await screen.findByRole('form', { name: 'Add a rate' })
    fireEvent.change(within(form).getByLabelText(/^Rate date/), { target: { value: '2026-01-13' } })
    await user.type(within(form).getByLabelText(/^Rate \(/), '0.85')
    await user.click(within(form).getByRole('button', { name: 'Add rate' }))

    await waitFor(() => expect(posted).toEqual({ from_currency: 'EUR', to_currency: 'GBP', rate_date: '2026-01-13', rate_type: 'daily', rate: '0.8500' }))
    expect(await screen.findByText(/Rate EUR to GBP for 13 Jan 2026 added: 0.8500/)).toBeInTheDocument()
    await waitFor(() => expect(api.count(RATES_KEY)).toBe(2))
  })

  it('refuses 5 decimal places, a zero rate and the same currency twice before sending', async () => {
    const api = mockApi(routes(treasurer, { 'GET /currencies': ok(currencies), [RATES_KEY]: ok(list) }))
    const user = userEvent.setup()
    renderApp('/treasury/rates?entity=MCUK')
    const form = await screen.findByRole('form', { name: 'Add a rate' })
    fireEvent.change(within(form).getByLabelText(/^Rate date/), { target: { value: '2026-01-13' } })
    await user.type(within(form).getByLabelText(/^Rate \(/), '0.12345')
    await user.click(within(form).getByRole('button', { name: 'Add rate' }))
    expect(await screen.findAllByText(/Use at most 4 decimal places/)).not.toHaveLength(0)
    await user.clear(within(form).getByLabelText(/^Rate \(/))
    await user.type(within(form).getByLabelText(/^Rate \(/), '0')
    await user.selectOptions(within(form).getByLabelText(/^To currency/), 'EUR')
    await user.click(within(form).getByRole('button', { name: 'Add rate' }))
    expect(await screen.findAllByText(/Choose a different currency from the first/)).not.toHaveLength(0)
    expect(api.calls.some((call) => call.startsWith('POST'))).toBe(false)
  })

  it('shows the server message when a pair and date already has a rate', async () => {
    mockApi(
      routes(treasurer, {
        'GET /currencies': ok(currencies),
        [RATES_KEY]: ok(list),
        'POST /exchange-rates': fail(409, 'rate_exists', 'A EUR to GBP rate already exists for 2026-01-13.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/rates?entity=MCUK')
    const form = await screen.findByRole('form', { name: 'Add a rate' })
    fireEvent.change(within(form).getByLabelText(/^Rate date/), { target: { value: '2026-01-13' } })
    await user.type(within(form).getByLabelText(/^Rate \(/), '0.85')
    await user.click(within(form).getByRole('button', { name: 'Add rate' }))
    expect((await screen.findAllByText('A EUR to GBP rate already exists for 2026-01-13.')).length).toBeGreaterThan(0)
  })

  it('is empty and restricted in words', async () => {
    mockApi(routes(readOnly, { 'GET /currencies': ok(currencies), [RATES_KEY]: ok(page([])) }))
    renderApp('/treasury/rates?entity=MCUK')
    expect(await screen.findByText('No exchange rates match')).toBeInTheDocument()
  })

  it('is restricted without fx.rates.read or fx.read', async () => {
    mockApi(routes(noTreasury))
    renderApp('/treasury/rates?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('fx.rates.read or fx.read')
  })
})

// ---- Revaluation -----------------------------------------------------------------------------------------------------------

const summaryOf = (): RevaluationSummary => revaluation

describe('revaluation list and new', () => {
  it('lists revaluations with status in words, net gain or loss in words and the journal', async () => {
    mockApi(routes(readOnly, { 'GET /fx-revaluations?company_id=1&limit=25&offset=0': ok(page([summaryOf()])) }))
    renderApp('/treasury/revaluations?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'FX revaluations' })
    expect(within(table).getByRole('link', { name: 'FXR-UK-2025-12-01' })).toHaveAttribute('href', '/treasury/revaluations/5?entity=MCUK')
    expect(table).toHaveTextContent('Proposed')
    expect(table).toHaveTextContent('Gain of £80.00')
    expect(table).toHaveTextContent('FX-UK-2025-12-0001')
    expect(screen.queryByRole('link', { name: /Prepare a revaluation/ })).not.toBeInTheDocument()
  })

  it('offers Prepare a revaluation only with fx.revaluations.prepare', async () => {
    mockApi(routes(treasurer, { 'GET /fx-revaluations?company_id=1&limit=25&offset=0': ok(page([summaryOf()])) }))
    renderApp('/treasury/revaluations?entity=MCUK')
    expect(await screen.findByRole('link', { name: /Prepare a revaluation/ })).toHaveAttribute('href', '/treasury/revaluations/new?entity=MCUK')
  })

  it('shows who posted a revaluation and when', async () => {
    mockApi(routes(readOnly, { 'GET /fx-revaluations/5': ok({ ...revaluation, status: 'posted', allowed_actions: [], approved_by: felixRef, approved_at: '2026-01-06T09:00:00Z', posted_at: '2026-01-06T09:00:04Z' }) }))
    renderApp('/treasury/revaluations/5?entity=MCUK')
    expect(await screen.findByText('Posted', { selector: 'dt' })).toBeInTheDocument()
    expect(screen.getByText(/Felix Brandt, 06 Jan 2026/)).toBeInTheDocument()
  })

  it('previews every item and the journal, then prepares and opens the Proposed revaluation', async () => {
    let previewBody: unknown
    let createBody: unknown
    mockApi(
      routes(treasurer, {
        'GET /financial-periods?company_id=1': ok([{ ...makePeriod(1, 2025, 3), id: 1001, name: 'Dec 2025', start_date: '2025-12-01', end_date: '2025-12-31', status: 'open' }, makePeriod(1, 2025, 1)]),
        'POST /fx-revaluations/preview': ({ body }) => {
          previewBody = body
          return ok(preview)
        },
        'POST /fx-revaluations': ({ body }) => {
          createBody = body
          return { status: 201, body: revaluation }
        },
        'GET /fx-revaluations/5': ok(revaluation),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/revaluations/new?entity=MCUK')

    const select = await screen.findByLabelText(/^Period/)
    expect(within(select).getAllByRole('option')).toHaveLength(2) // placeholder + the one open period
    await user.selectOptions(select, '1001')
    await user.click(screen.getByRole('button', { name: 'Preview revaluation' }))

    const panel = await screen.findByTestId('revaluation-preview')
    expect(previewBody).toEqual({ company_id: 1, period_id: 1001 })
    expect(screen.getByTestId('preview-items')).toHaveTextContent('2')
    expect(screen.getByTestId('preview-gain')).toHaveTextContent('£100.00')
    expect(screen.getByTestId('preview-loss')).toHaveTextContent('£20.00')
    expect(screen.getByTestId('preview-net')).toHaveTextContent('Gain of £80.00')
    const items = within(panel).getByRole('region', { name: 'Items to revalue' })
    expect(items).toHaveTextContent('Gain of £100.00')
    expect(items).toHaveTextContent('Loss of £20.00')
    expect(items).toHaveTextContent('USD 10,000.00 Dr')
    expect(items).toHaveTextContent('USD 2,000.00 Cr')
    expect(items).toHaveTextContent('0.7900')
    const lines = within(panel).getByRole('region', { name: 'Proposed revaluation journal lines' })
    expect(txnTexts(lines).filter((text) => text === '0.00 USD (revaluation) @ 0.7900')).toHaveLength(2)
    expect(lines).toHaveTextContent('Debit (Dr)')
    expect(lines).toHaveTextContent('Credit (Cr)')
    expect(screen.getByTestId('journal-totals')).toHaveTextContent('The journal balances.')
    expect(createBody).toBeUndefined()

    await user.click(screen.getByRole('button', { name: 'Prepare revaluation' }))
    expect(await screen.findByTestId('revaluation-number')).toHaveTextContent('FXR-UK-2025-12-01')
    expect(createBody).toEqual({ company_id: 1, period_id: 1001 })
    expect(screen.getByTestId('revaluation-status')).toHaveTextContent('Proposed')
    expect(screen.getAllByText(/prepared\. It is Proposed until a different person approves it/).length).toBeGreaterThan(0)
  })

  it('says which closing rate is missing and prepares nothing', async () => {
    const api = mockApi(
      routes(treasurer, {
        'GET /financial-periods?company_id=1': ok([{ ...makePeriod(1, 2025, 3), id: 1001, name: 'Dec 2025', status: 'open' }]),
        'POST /fx-revaluations/preview': fail(422, 'rate_not_found', 'No USDGBP rate for 2025-12-31.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/revaluations/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Period/), '1001')
    await user.click(screen.getByRole('button', { name: 'Preview revaluation' }))
    expect(await screen.findByText('No USDGBP rate for 2025-12-31.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Prepare revaluation' })).not.toBeInTheDocument()
    expect(api.calls.filter((call) => call === 'POST /fx-revaluations')).toHaveLength(0)
  })

  it('does not offer preparing without fx.revaluations.prepare', async () => {
    mockApi(routes(approver))
    renderApp('/treasury/revaluations/new?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('fx.revaluations.prepare')
  })
})

describe('revaluation detail', () => {
  const detailKey = 'GET /fx-revaluations/5'

  it('shows the items, the journal lines with transaction 0 as a revaluation, who prepared it, and the preparer cannot approve', async () => {
    mockApi(routes(treasurer, { [detailKey]: ok({ ...revaluation, allowed_actions: [] }) }))
    renderApp('/treasury/revaluations/5?entity=MCUK')

    expect(await screen.findByTestId('revaluation-number')).toHaveTextContent('FXR-UK-2025-12-01')
    expect(screen.getByTestId('revaluation-status')).toHaveTextContent('Proposed')
    expect(screen.getByTestId('revaluation-net')).toHaveTextContent('Gain of £80.00')
    expect(screen.getByRole('region', { name: 'Revalued items' })).toHaveTextContent('DS-0042')
    expect(txnTexts(screen.getByRole('region', { name: 'Revaluation journal lines' })).filter((text) => text === '0.00 USD (revaluation) @ 0.7900')).toHaveLength(2)
    expect(screen.getByRole('link', { name: 'FX-UK-2025-12-0001' })).toHaveAttribute('href', '/gl/journals/90?entity=MCUK')
    expect(screen.getByTestId('sod-note')).toHaveTextContent('You prepared this revaluation')
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reject' })).not.toBeInTheDocument()
  })

  it('lets an approver approve after a confirmation that names the net figure, and shows Posted', async () => {
    let approved = false
    mockApi(
      routes(approver, {
        [detailKey]: () => ok(approved ? { ...revaluation, status: 'posted', allowed_actions: [], journal_status: 'posted', approved_by: felixRef } : revaluation),
        'POST /fx-revaluations/5/approve': () => {
          approved = true
          return ok({ ...revaluation, status: 'posted', journal: { id: 90, journal_number: 'FX-UK-2025-12-0001' } })
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/revaluations/5?entity=MCUK')
    expect(screen.queryByTestId('sod-note')).not.toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog', { name: 'Approve revaluation FXR-UK-2025-12-01?' })
    expect(dialog).toHaveTextContent('a gain of £80.00')
    expect(dialog).toHaveTextContent('2 items')
    await user.click(within(dialog).getByRole('button', { name: 'Approve and post' }))
    expect((await screen.findAllByText(/approved and posted as FX-UK-2025-12-0001/)).length).toBeGreaterThan(0)
    await waitFor(() => expect(screen.getByTestId('revaluation-status')).toHaveTextContent('Posted'))
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  })

  it('tells the approver to reject and prepare again when the ledger has changed', async () => {
    mockApi(routes(approver, { [detailKey]: ok(revaluation), 'POST /fx-revaluations/5/approve': fail(409, 'revaluation_stale', 'stale') }))
    const user = userEvent.setup()
    renderApp('/treasury/revaluations/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve and post' }))
    expect(await screen.findByText(/The ledger has changed since this revaluation was prepared.*Reject it and prepare it again/)).toBeInTheDocument()
  })

  it('refuses a reject without a reason and sends the reason when given', async () => {
    let body: unknown
    mockApi(
      routes(approver, {
        [detailKey]: ok(revaluation),
        'POST /fx-revaluations/5/reject': ({ body: sent }) => {
          body = sent
          return ok({ ...revaluation, status: 'rejected' })
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/revaluations/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog', { name: 'Reject revaluation FXR-UK-2025-12-01?' })
    await user.click(within(dialog).getByRole('button', { name: 'Reject revaluation' }))
    expect((await within(dialog).findAllByText('Enter the reason.')).length).toBeGreaterThan(0)
    expect(body).toBeUndefined()
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Rates not final')
    await user.click(within(dialog).getByRole('button', { name: 'Reject revaluation' }))
    await waitFor(() => expect(body).toEqual({ reason: 'Rates not final' }))
  })

  it('shows a rejected revaluation with its reason', async () => {
    mockApi(routes(readOnly, { [detailKey]: ok({ ...revaluation, status: 'rejected', allowed_actions: [], rejected_by: felixRef, rejection_reason: 'Rates not final' }) }))
    renderApp('/treasury/revaluations/5?entity=MCUK')
    expect(await screen.findByRole('heading', { name: 'Rejected by Felix Brandt' })).toBeInTheDocument()
    expect(screen.getByText('Rates not final')).toBeInTheDocument()
    expect(screen.getByTestId('revaluation-status')).toHaveTextContent('Rejected')
  })

  it('shows the revaluation as belonging elsewhere when another entity is selected', async () => {
    mockApi(routes(approver, { [detailKey]: ok(revaluation) }))
    renderApp('/treasury/revaluations/5?entity=MIEG')
    expect(await screen.findByTestId('wrong-entity')).toHaveTextContent('belongs to MCUK')
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  })
})

// ---- Exposure ---------------------------------------------------------------------------------------------------------------

describe('exposure', () => {
  const usd: CurrencyExposure = { currency_code: 'USD', monetary_assets_minor: 1_000_000, monetary_liabilities_minor: 200_000, net_exposure_minor: 800_000, carrying_minor: 624_000, as_at_rate: '0.7900', valued_minor: 632_000, missing_rate_message: null }
  const aed: CurrencyExposure = { currency_code: 'AED', monetary_assets_minor: 50_000, monetary_liabilities_minor: 0, net_exposure_minor: 50_000, carrying_minor: 10_000, as_at_rate: null, valued_minor: null, missing_rate_message: 'no rate for AEDGBP on 2026-01-31' }
  const exposure: FxExposure = {
    company_id: 1,
    as_at: today,
    functional_currency: 'GBP',
    currencies: [usd, aed],
    items: [],
    contracts: [
      { contract_id: 4, contract_number: 'CT-UK-2025-900', title: 'Demo works', customer_name: 'Demo Customer BV', currency_code: 'USD', contract_value_minor: 1_000_000, unbilled_minor: 600_000, signing_rate: '0.7700', as_at_rate: '0.7900', unbilled_at_signing_rate_minor: 462_000, unbilled_at_as_at_rate_minor: 474_000, movement_since_signing_minor: 12_000, missing_rate_message: null, label: 'Movement since signing — not posted' },
    ],
    anomalies: [],
  }

  it('shows each currency on its own, a missing rate in words, and the contract movement as not posted', async () => {
    mockApi(routes(readOnly, { [`GET /fx-exposure?company_id=1&as_at=${today}`]: ok(exposure) }))
    renderApp('/treasury/exposure?entity=MCUK')

    const byCurrency = await screen.findByRole('region', { name: 'Currency exposure figures' })
    expect(byCurrency).toHaveTextContent('USD 8,000.00 Dr')
    expect(byCurrency).toHaveTextContent('£6,320.00 Dr')
    expect(byCurrency).toHaveTextContent('no rate for AEDGBP on 2026-01-31')
    const contracts = screen.getByRole('region', { name: 'Contract exposures' })
    for (const header of ['Unbilled', 'At signing rate', 'At closing rate', 'Movement since signing — not posted']) {
      expect(within(contracts).getByRole('columnheader', { name: header })).toBeInTheDocument()
    }
    expect(screen.getByTestId('contract-movement-CT-UK-2025-900')).toHaveTextContent('Gain of £120.00 (not posted)')
    expect(screen.getByText('No items')).toBeInTheDocument()
  })

  it('is empty in words when there is nothing foreign', async () => {
    mockApi(routes(readOnly, { [`GET /fx-exposure?company_id=1&as_at=${today}`]: ok({ ...exposure, currencies: [], contracts: [] }) }))
    renderApp('/treasury/exposure?entity=MCUK')
    expect(await screen.findByText('No foreign-currency monetary items')).toBeInTheDocument()
    expect(screen.getByText('No foreign-currency contracts')).toBeInTheDocument()
  })
})

// ---- Liquidity ---------------------------------------------------------------------------------------------------------------

describe('liquidity', () => {
  const forecast: LiquidityForecast = {
    company_id: 1,
    as_at: today,
    weeks: 13,
    functional_currency: 'GBP',
    total_closing_functional_minor: 102_700,
    currencies: [
      {
        currency_code: 'USD',
        opening_cash_minor: 100_000,
        closing_minor: 130_000,
        beyond_horizon_receipts_minor: 7_000,
        beyond_horizon_payments_minor: 3_000,
        rate: '0.7900',
        opening_functional_minor: 79_000,
        closing_functional_minor: 102_700,
        buckets: [
          { key: 'overdue', label: 'Overdue', start_date: null, end_date: null, opening_minor: 100_000, receipts_minor: 50_000, payments_minor: 10_000, closing_minor: 140_000 },
          { key: 'week_1', label: 'Week 1', start_date: '2026-02-01', end_date: '2026-02-07', opening_minor: 140_000, receipts_minor: 0, payments_minor: 10_000, closing_minor: 130_000 },
        ],
      },
    ],
    assumptions: ['No probability weighting is applied.', 'Payroll and tax flows are not included.'],
  }

  it('puts overdue first, shows opening, receipts, payments and closing, and states the assumptions', async () => {
    mockApi(routes(readOnly, { [`GET /treasury/liquidity-forecast?company_id=1&as_at=${today}&weeks=13`]: ok(forecast) }))
    renderApp('/treasury/liquidity?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'USD liquidity by week' })
    const rows = within(table).getAllByRole('row')
    expect(rows[1]).toHaveTextContent('Overdue')
    expect(rows[2]).toHaveTextContent('Week 1')
    expect(rows[1]).toHaveTextContent('USD 500.00')
    expect(rows[1]).toHaveTextContent('USD 1,400.00 Dr')
    expect(screen.getByTestId('liquidity-USD')).toHaveTextContent('Opening cash')
    expect(screen.getByText('No probability weighting is applied.')).toBeInTheDocument()
    expect(screen.getByText('Payroll and tax flows are not included.')).toBeInTheDocument()
  })

  it('sends the number of weeks asked for and refuses a number outside 1 to 26', async () => {
    const api = mockApi(
      routes(readOnly, {
        [`GET /treasury/liquidity-forecast?company_id=1&as_at=${today}&weeks=13`]: ok(forecast),
        [`GET /treasury/liquidity-forecast?company_id=1&as_at=${today}&weeks=4`]: ok({ ...forecast, weeks: 4 }),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/liquidity?entity=MCUK')
    const weeks = await screen.findByLabelText('Weeks ahead')
    await user.clear(weeks)
    await user.type(weeks, '40')
    expect(await screen.findByText('Enter a whole number of weeks from 1 to 26.')).toBeInTheDocument()
    expect(api.calls.filter((call) => call.includes('weeks=40'))).toHaveLength(0)
    await user.clear(weeks)
    await user.type(weeks, '4')
    await waitFor(() => expect(api.calls).toContain(`GET /treasury/liquidity-forecast?company_id=1&as_at=${today}&weeks=4`))
  })

  it('is empty in words', async () => {
    mockApi(routes(readOnly, { [`GET /treasury/liquidity-forecast?company_id=1&as_at=${today}&weeks=13`]: ok({ ...forecast, currencies: [] }) }))
    renderApp('/treasury/liquidity?entity=MCUK')
    expect(await screen.findByText('No cash, receipts or payments to forecast')).toBeInTheDocument()
  })
})

// ---- Approvals and General Ledger labels ---------------------------------------------------------------------------------------

describe('approvals and journal labels', () => {
  it('lists the three treasury kinds in the approvals queue and links each to its page', async () => {
    const items = [
      approvalItem({ type: 'fx_revaluation' as never, id: 5, number: 'FXR-UK-2025-12-01', counterparty: 'MCUK December 2025', currency_code: 'GBP', amount_minor: 12_000 }),
      approvalItem({ type: 'fx_transaction' as never, id: 8, number: 'FXT-UK-2026-0900', counterparty: 'GBP to USD', currency_code: 'GBP', amount_minor: 790_000 }),
      approvalItem({ type: 'intercompany_transaction' as never, id: 3, number: 'IC-2026-0900', counterparty: 'MCUK to MIEG', currency_code: 'USD', amount_minor: 250_000 }),
    ]
    mockApi(routes(approver, { 'GET /approvals?company_id=1': ok({ company_id: 1, total: 3, items }) }))
    renderApp('/approvals?entity=MCUK')
    expect(await screen.findByTestId('approvals-total')).toHaveTextContent('3 items waiting')
    expect(screen.getByRole('link', { name: 'FXR-UK-2025-12-01' })).toHaveAttribute('href', '/treasury/revaluations/5?entity=MCUK')
    expect(screen.getByRole('link', { name: 'FXT-UK-2026-0900' })).toHaveAttribute('href', '/treasury/transactions/8?entity=MCUK')
    expect(screen.getByRole('link', { name: 'IC-2026-0900' })).toHaveAttribute('href', '/treasury/intercompany/3?entity=MCUK')
    expect(screen.getByRole('heading', { name: 'FX revaluations (1)' })).toBeInTheDocument()
    expect(approvalPath({ type: 'intercompany_transaction', id: 3 })).toBe('/treasury/intercompany/3')
  })

  it('labels the three new journal sources', () => {
    expect(SOURCE_LABEL.fx_revaluation).toBe('FX revaluation')
    expect(SOURCE_LABEL.fx_conversion).toBe('FX transaction')
    expect(SOURCE_LABEL.intercompany).toBe('Intercompany')
  })
})
