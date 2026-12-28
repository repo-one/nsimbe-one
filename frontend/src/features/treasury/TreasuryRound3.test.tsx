import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { page } from '../../test/apFixtures'
import { makePeriod } from '../../test/fixtures'
import { defaultRoutes, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { LiquidityForecast, RealisedFxRegister } from '../../types/treasury'
import { bankAccount, cashPosition, contract, fxSummary, fxTransaction, gbpBank, intercompany, preview, readOnly, revaluation, treasurer, usdBank } from './treasuryFixtures'

const today = new Date().toISOString().slice(0, 10)
const monthStart = `${today.slice(0, 7)}-01`
const routes = (me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> => ({ ...defaultRoutes(me), ...extra })

describe('every screen that shows a rate carries the synthetic statement (AC18)', () => {
  const note = () => screen.findByTestId('synthetic-note')

  it('FX transaction detail', async () => {
    mockApi(routes(readOnly, { 'GET /fx-transactions/8': ok(fxTransaction) }))
    renderApp('/treasury/transactions/8?entity=MCUK')
    expect(await note()).toHaveTextContent('Every rate in Nsimbe One is synthetic')
  })

  it('intercompany list, detail and new form', async () => {
    mockApi(
      routes(treasurer, {
        'GET /intercompany-transactions?company_id=1&limit=25&offset=0': ok(page([intercompany])),
        'GET /intercompany-transactions/3': ok(intercompany),
        'GET /bank-accounts?company_id=1': ok(page([gbpBank, usdBank])),
      }),
    )
    const first = renderApp('/treasury/intercompany?entity=MCUK')
    expect(await note()).toHaveTextContent('synthetic')
    first.unmount()
    const second = renderApp('/treasury/intercompany/3?entity=MCUK')
    expect(await note()).toHaveTextContent('synthetic')
    second.unmount()
    renderApp('/treasury/intercompany/new?entity=MCUK')
    expect(await note()).toHaveTextContent('synthetic')
  })

  it('revaluation page and its preview', async () => {
    mockApi(
      routes(treasurer, {
        'GET /financial-periods?company_id=1': ok([{ ...makePeriod(1, 2025, 3), id: 1001, name: 'Dec 2025', status: 'open' }]),
        'POST /fx-revaluations/preview': ok(preview),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/revaluations/new?entity=MCUK')
    expect(await note()).toHaveTextContent('synthetic')
    await user.selectOptions(await screen.findByLabelText(/^Period/), '1001')
    await user.click(screen.getByRole('button', { name: 'Preview revaluation' }))
    expect(await screen.findByTestId('revaluation-preview')).toBeInTheDocument()
    expect(screen.getAllByTestId('synthetic-note')).toHaveLength(1)
  })

  it('liquidity', async () => {
    mockApi(routes(readOnly, { [`GET /treasury/liquidity-forecast?company_id=1&as_at=${today}&weeks=13`]: ok(forecast) }))
    renderApp('/treasury/liquidity?entity=MCUK')
    expect(await note()).toHaveTextContent('synthetic')
  })
})

const everyScreen: Record<string, Handler> = {
  'GET /currencies': ok([{ code: 'GBP', name: 'Pound', symbol: '£', minor_units: 2, functional_for: [] }]),
  'GET /exchange-rates?limit=25&offset=0': ok(page([])),
  'GET /fx-revaluations?company_id=1&limit=25&offset=0': ok(page([])),
  'GET /financial-periods?company_id=1': ok([]),
  'GET /fx-revaluations/5': ok(revaluation),
  [`GET /fx-exposure?company_id=1&as_at=${today}`]: ok({ company_id: 1, as_at: today, functional_currency: 'GBP', currencies: [], items: [], contracts: [], anomalies: [] }),
  'GET /contracts?company_id=1&limit=25&offset=0': ok(page([])),
  'GET /contracts/4': ok(contract),
  [`GET /contracts/4/fx-summary?as_at=${today}`]: ok(fxSummary),
  'GET /customers?company_id=1&limit=100&offset=0': ok(page([])),
  'GET /projects?company_id=1': ok([]),
  'GET /bank-accounts?company_id=1': ok(page([gbpBank, usdBank])),
  'GET /fx-transactions/8': ok(fxTransaction),
  'GET /intercompany-transactions?company_id=1&limit=25&offset=0': ok(page([])),
  'GET /intercompany-transactions/3': ok(intercompany),
  [`GET /treasury/liquidity-forecast?company_id=1&as_at=${today}&weeks=13`]: ok({ company_id: 1, as_at: today, weeks: 13, functional_currency: 'GBP', total_closing_functional_minor: null, currencies: [], assumptions: [] }),
  [`GET /treasury/cash-position?company_id=1&as_at=${today}`]: ok(cashPosition('company')),
}

describe('the synthetic statement is on every screen that shows a rate', () => {
  it.each([
    'cash',
    'rates',
    'revaluations',
    'revaluations/new',
    'revaluations/5',
    'exposure',
    'contracts',
    'contracts/new',
    'contracts/4',
    'transactions/new',
    'transactions/8',
    'liquidity',
    'intercompany',
    'intercompany/new',
    'intercompany/3',
  ])('/treasury/%s', async (path) => {
    mockApi(routes(treasurer, everyScreen))
    renderApp(`/treasury/${path}?entity=MCUK`)
    const notes = await screen.findAllByTestId('synthetic-note')
    expect(notes).toHaveLength(1)
    expect(notes[0]).toHaveTextContent('Every rate in Nsimbe One is synthetic')
    expect(notes[0]).toHaveTextContent('no hedge accounting')
  })
})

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
      buckets: [{ key: 'week_1', label: 'Week 1', start_date: '2026-02-01', end_date: '2026-02-07', opening_minor: 100_000, receipts_minor: 50_000, payments_minor: 20_000, closing_minor: 130_000 }],
    },
    {
      currency_code: 'AED',
      opening_cash_minor: 0,
      closing_minor: 0,
      beyond_horizon_receipts_minor: 0,
      beyond_horizon_payments_minor: 0,
      rate: null,
      opening_functional_minor: null,
      closing_functional_minor: null,
      buckets: [],
    },
  ],
  assumptions: ['No weighting.'],
}

describe('liquidity beyond the horizon and the indicative total', () => {
  it('shows receipts and payments beyond the last bucket and the indicative functional figures', async () => {
    mockApi(routes(readOnly, { [`GET /treasury/liquidity-forecast?company_id=1&as_at=${today}&weeks=13`]: ok(forecast) }))
    renderApp('/treasury/liquidity?entity=MCUK')
    const beyond = await screen.findByTestId('beyond-USD')
    expect(beyond).toHaveTextContent('receipts USD 70.00')
    expect(beyond).toHaveTextContent('payments USD 30.00')
    expect(screen.getByTestId('indicative-USD')).toHaveTextContent('Indicative at')
    expect(screen.getByTestId('indicative-USD')).toHaveTextContent('£790.00 Dr')
    expect(screen.getByTestId('indicative-total')).toHaveTextContent('indicative at')
    expect(screen.getByTestId('indicative-total')).toHaveTextContent('£1,027.00 Dr')
    expect(screen.queryByTestId('indicative-AED')).not.toBeInTheDocument()
    expect(screen.getByTestId('beyond-AED')).toHaveTextContent('Beyond the last bucket')
  })

  it('shows no indicative total when a currency has no rate', async () => {
    mockApi(routes(readOnly, { [`GET /treasury/liquidity-forecast?company_id=1&as_at=${today}&weeks=13`]: ok({ ...forecast, total_closing_functional_minor: null }) }))
    renderApp('/treasury/liquidity?entity=MCUK')
    await screen.findByTestId('beyond-USD')
    expect(screen.queryByTestId('indicative-total')).not.toBeInTheDocument()
  })
})

describe('realised FX register: untraced rows', () => {
  it('shows "Not traced" for a 7100 line with no settlement, never a blank', async () => {
    const register: RealisedFxRegister = {
      company_id: 1,
      date_from: monthStart,
      date_to: today,
      functional_currency: 'GBP',
      rows: [
        { journal: { id: 70, journal_number: 'X-1' }, journal_line_number: 3, gl_date: '2026-01-10', settlement_kind: null, settlement_id: null, settlement_number: '', document_number: null, counterparty_code: null, currency_code: 'GBP', transaction_amount_minor: 1_000, carrying_cleared_minor: 1_000, functional_settled_minor: 1_000, realised_fx_minor: -1_000, direction: 'loss', traced: false },
      ],
      register_total_minor: -1_000,
      ledger_7100_movement_minor: -1_000,
      agrees: true,
    }
    mockApi(
      routes(readOnly, {
        'GET /fx-transactions?company_id=1&limit=25&offset=0': ok(page([])),
        [`GET /fx-realised?company_id=1&date_from=${monthStart}&date_to=${today}`]: ok(register),
      }),
    )
    renderApp('/treasury/transactions?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'Realised FX register table' })
    expect(table).toHaveTextContent('Not traced')
    expect(table).toHaveTextContent('No settlement was found for this 7100 line')
    expect(table).toHaveTextContent('Loss of £10.00')
  })
})

describe('revaluation preview anomalies', () => {
  it('lists ledger entries left out of an item', async () => {
    mockApi(
      routes(treasurer, {
        'GET /financial-periods?company_id=1': ok([{ ...makePeriod(1, 2025, 3), id: 1001, name: 'Dec 2025', status: 'open' }]),
        'POST /fx-revaluations/preview': ok({ ...preview, anomalies: ['BA-UK-USD-09 holds one entry in EUR.'] }),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/revaluations/new?entity=MCUK')
    await user.selectOptions(await screen.findByLabelText(/^Period/), '1001')
    await user.click(screen.getByRole('button', { name: 'Preview revaluation' }))
    expect(await screen.findByTestId('preview-anomalies')).toHaveTextContent('BA-UK-USD-09 holds one entry in EUR.')
  })
})

describe('input lengths match the API', () => {
  it('limits the FX transaction reference to 50 characters', async () => {
    mockApi(routes(treasurer, { 'GET /bank-accounts?company_id=1': ok(page([gbpBank, usdBank, bankAccount(13, 'BA-UK-GBP-08', 'GBP', '1011', 0)])) }))
    renderApp('/treasury/transactions/new?entity=MCUK')
    expect(await screen.findByLabelText(/^Reference/)).toHaveAttribute('maxlength', '50')
  })

  it('limits the contract number and milestone code to 20 and the description to 200', async () => {
    mockApi(
      routes(treasurer, {
        'GET /customers?company_id=1&limit=100&offset=0': ok(page([])),
        'GET /projects?company_id=1': ok([]),
        'GET /currencies': ok([{ code: 'GBP', name: 'Pound', symbol: '£', minor_units: 2, functional_for: [] }]),
      }),
    )
    renderApp('/treasury/contracts/new?entity=MCUK')
    expect(await screen.findByLabelText(/^Contract number/)).toHaveAttribute('maxlength', '20')
    expect(screen.getByLabelText(/^Milestone 1 code/)).toHaveAttribute('maxlength', '20')
    expect(screen.getByLabelText(/^Milestone 1 description/)).toHaveAttribute('maxlength', '200')
    expect(screen.getByLabelText(/^Title/)).toHaveAttribute('maxlength', '200')
  })
})
