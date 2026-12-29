import axe from 'axe-core'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AXE_OPTIONS, labelInNameProblems } from '../../test/axeLabelInName'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { Drill } from '../../types/reporting'
import {
  BUDGET_LABEL,
  CSV_WITH_ERRORS,
  OUTTURN_NOTE,
  SCENARIO_LABEL,
  assumption,
  auditor,
  budgetHeader,
  budgetWith,
  employee,
  fd,
  fm,
  fmRef,
  forecastHeader,
  forecastWith,
  importResult,
  makeBudget,
  makeForecast,
  makeScenario,
  makeVariance,
  pm,
  rowErrors,
  scenarioHeader,
  scenarioWith,
} from './fpaFixtures'

const E = 'entity=MCUK'
const routes = (me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> => ({ ...defaultRoutes(me), ...extra })
const narrow = () => vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }))
const VAR = `GET /budget-variance?company_id=1&budget_id=1&date_from=2026-11-01&date_to=2026-11-30`
const VAR_URL = `/fpa/variance?${E}&budget_id=1&from=2026-11&to=2026-11`
const BUDGET_LIST = 'GET /budgets?company_id=1'
const FORECAST_LIST = 'GET /forecasts?company_id=1'

afterEach(() => vi.unstubAllGlobals())

// ---- Navigation and restricted states ------------------------------------------------------------------------------------

describe('navigation', () => {
  it('makes FP&A a live destination: /fpa opens the budgets and the four tabs are there', async () => {
    mockApi(routes(fm, { [BUDGET_LIST]: ok({ items: [budgetHeader()], total: 1 }) }))
    renderApp(`/fpa?${E}`)
    const nav = (await screen.findAllByRole('navigation', { name: 'Main navigation' }))[0] as HTMLElement
    await waitFor(() => expect(within(nav).getByRole('link', { name: 'FP&A' })).toHaveAttribute('aria-current', 'page'))
    expect(await screen.findByRole('heading', { level: 1, name: 'Budgets' })).toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent('/fpa/budgets')
    const tabs = screen.getByRole('navigation', { name: 'FP&A sections' })
    for (const label of ['Budgets', 'Budget versus actual', 'Forecasts', 'Scenarios']) expect(within(tabs).getByRole('link', { name: label })).toBeInTheDocument()
  })
})

describe('restricted views', () => {
  it.each([
    ['project manager', pm],
    ['employee', employee],
  ])('shows a %s a restricted panel on every FP&A page and fetches nothing from FP&A', async (_who, me) => {
    const api = mockApi(routes(me))
    for (const path of ['/fpa/budgets', '/fpa/variance', '/fpa/forecasts', '/fpa/scenarios', '/fpa/budgets/1', '/fpa/forecasts/1', '/fpa/scenarios/1']) {
      const view = renderApp(`${path}?${E}`)
      expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /New|Save|Submit|Approve/ })).not.toBeInTheDocument()
      view.unmount()
    }
    expect(api.calls.filter((call) => /budget|forecast/.test(call))).toEqual([])
  })
})

// ---- Budgets list and create ---------------------------------------------------------------------------------------------

describe('budgets list', () => {
  const list = { items: [budgetHeader(), budgetHeader({ id: 2, code: 'BUD-MCUK-2026-02', name: 'Budget v2', status: 'approved' })], total: 2 }

  it('lists budgets with status in words and the API label, and offers New budget to a preparer only', async () => {
    mockApi(routes(fm, { [BUDGET_LIST]: ok(list) }))
    renderApp(`/fpa/budgets?${E}`)
    const table = await screen.findByRole('region', { name: 'Budgets' })
    expect(within(table).getByRole('link', { name: 'BUD-MCUK-2026-01' })).toHaveAttribute('href', `/fpa/budgets/1?${E}`)
    expect(within(table).getByText('Draft')).toBeInTheDocument()
    expect(within(table).getByText('Approved')).toBeInTheDocument()
    expect(within(table).getAllByText('FY2026/27')).toHaveLength(2)
    expect(screen.getByTestId('honesty-notes')).toHaveTextContent(BUDGET_LABEL)
    expect(screen.getByRole('button', { name: 'New budget' })).toBeInTheDocument()
  })

  it('gives an auditor the list and no write button', async () => {
    mockApi(routes(auditor, { [BUDGET_LIST]: ok(list) }))
    renderApp(`/fpa/budgets?${E}`)
    await screen.findByRole('region', { name: 'Budgets' })
    expect(screen.queryByRole('button', { name: 'New budget' })).not.toBeInTheDocument()
  })

  it('shows the empty state, and the error state with a working retry', async () => {
    let calls = 0
    mockApi(routes(fm, { [BUDGET_LIST]: () => (++calls === 1 ? fail(500, 'boom', 'Server down') : ok({ items: [], total: 0 })) }))
    const user = userEvent.setup()
    renderApp(`/fpa/budgets?${E}`)
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load budgets')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No budgets yet')).toBeInTheDocument()
  })

  it('creates a draft budget and opens it', async () => {
    const created = makeBudget({ id: 7, code: 'BUD-MCUK-2026-03', name: 'Budget v3', allowed_actions: ['edit_lines', 'import', 'submit'], lines: [], totals_by_account: {} })
    const api = mockApi(
      routes(fm, {
        [BUDGET_LIST]: ok({ items: [], total: 0 }),
        'POST /budgets': ({ body }) => {
          expect(body).toEqual({ company_id: 1, fiscal_year: 2026, name: 'Budget v3' })
          return ok(created)
        },
        'GET /budgets/7': ok(created),
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/budgets?${E}`)
    await user.click(await screen.findByRole('button', { name: 'New budget' }))
    await user.type(screen.getByLabelText(/^Name/), 'Budget v3')
    await user.click(screen.getByRole('button', { name: 'Create draft budget' }))
    expect(await screen.findByRole('heading', { name: 'Budget v3' })).toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent('/fpa/budgets/7')
    expect(api.unmatched).toEqual([])
  })
})

// ---- Budget detail: grid editability, save, workflow ---------------------------------------------------------------------------

describe('budget grid editability by status', () => {
  it('a draft with edit_lines shows number boxes for every month and a Save button', async () => {
    mockApi(routes(fm, { 'GET /budgets/1': ok(budgetWith('draft', ['edit_lines', 'import', 'submit'])) }))
    renderApp(`/fpa/budgets/1?${E}`)
    const grid = await screen.findByTestId('budget-grid')
    expect(within(grid).getAllByRole('textbox')).toHaveLength(24)
    expect(screen.getByRole('button', { name: /^Save changes/ })).toBeDisabled()
    expect(within(grid).getByTestId('total-4000')).toHaveTextContent('£12,000,000.00')
  })

  it.each([
    ['submitted', []],
    ['approved', []],
    ['rejected', []],
  ] as const)('a %s budget has no number box and no Save button', async (status, actions) => {
    mockApi(routes(fd, { 'GET /budgets/1': ok(budgetWith(status, [...actions])) }))
    renderApp(`/fpa/budgets/1?${E}`)
    const grid = await screen.findByTestId('budget-grid')
    expect(within(grid).queryByRole('textbox')).not.toBeInTheDocument()
    expect(within(grid).getByTestId('cell-4000-2026-10')).toHaveTextContent('£1,000,000.00')
    expect(screen.queryByRole('button', { name: /^Save changes/ })).not.toBeInTheDocument()
    expect(screen.queryByTestId('csv-import')).not.toBeInTheDocument()
  })

  it('an auditor on a draft sees the figures read-only (allowed_actions is empty)', async () => {
    mockApi(routes(auditor, { 'GET /budgets/1': ok(budgetWith('draft', [])) }))
    renderApp(`/fpa/budgets/1?${E}`)
    const grid = await screen.findByTestId('budget-grid')
    expect(within(grid).queryByRole('textbox')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Save|Submit|Approve|Reject/ })).not.toBeInTheDocument()
    expect(screen.queryByTestId('csv-import')).not.toBeInTheDocument()
  })

  it('saves only the changed cells as minor units, and shows the new total', async () => {
    const saved = makeBudget({ allowed_actions: ['edit_lines', 'import', 'submit'], lines: makeBudget().lines.map((line) => (line.account_code === '4000' && line.period === '2026-10' ? { ...line, amount_minor: 123_456 } : line)) })
    const api = mockApi(
      routes(fm, {
        'GET /budgets/1': ok(budgetWith('draft', ['edit_lines', 'import', 'submit'])),
        'PUT /budgets/1/lines': ({ body }) => {
          expect(body).toEqual({ lines: [{ account_code: '4000', period: '2026-10', amount_minor: 123456 }] })
          return ok(saved)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/budgets/1?${E}`)
    const box = await screen.findByLabelText('4000 Oct 2026, GBP')
    await user.clear(box)
    await user.type(box, '1,234.56')
    expect(screen.getByTestId('total-4000')).toHaveTextContent('£11,001,234.56')
    await user.click(screen.getByRole('button', { name: 'Save changes (1)' }))
    expect((await screen.findAllByText('Saved 1 change to BUD-MCUK-2026-01.')).length).toBeGreaterThan(0)
    expect(api.calls).toContain('PUT /budgets/1/lines')
  })

  it('refuses a malformed amount in the cell and keeps Save off', async () => {
    const api = mockApi(routes(fm, { 'GET /budgets/1': ok(budgetWith('draft', ['edit_lines', 'import', 'submit'])) }))
    const user = userEvent.setup()
    renderApp(`/fpa/budgets/1?${E}`)
    const box = await screen.findByLabelText('6300 Nov 2026, GBP')
    await user.clear(box)
    await user.type(box, '12.345')
    expect(box).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByTestId('grid-problems')).toHaveTextContent('6300 Nov 2026')
    expect(screen.getByRole('button', { name: /^Save changes/ })).toBeDisabled()
    expect(api.calls.some((call) => call.startsWith('PUT'))).toBe(false)
  })
})

describe('budget workflow buttons follow allowed_actions', () => {
  it('a draft offers Submit only; submitting calls the API and the status becomes Submitted', async () => {
    const api = mockApi(
      routes(fm, {
        'GET /budgets/1': ok(budgetWith('draft', ['edit_lines', 'import', 'submit'])),
        'POST /budgets/1/submit': ok(budgetWith('submitted', [], { submitted_by: fmRef })),
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/budgets/1?${E}`)
    await user.click(await screen.findByRole('button', { name: 'Submit for approval (budget BUD-MCUK-2026-01)' }))
    expect((await screen.findAllByText('The budget BUD-MCUK-2026-01 was submitted for approval.')).length).toBeGreaterThan(0)
    expect(api.calls).toContain('POST /budgets/1/submit')
    expect(screen.queryByRole('button', { name: /Approve|Reject/ })).not.toBeInTheDocument()
  })

  it('a submitted budget offers Approve and Reject to an approver and no Submit', async () => {
    mockApi(routes(fd, { 'GET /budgets/1': ok(budgetWith('submitted', ['approve', 'reject'])) }))
    renderApp(`/fpa/budgets/1?${E}`)
    expect(await screen.findByRole('button', { name: 'Approve budget BUD-MCUK-2026-01' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reject budget BUD-MCUK-2026-01' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Submit/ })).not.toBeInTheDocument()
  })

  it("the preparer of a submitted budget gets no approve button and is told why (segregation of duties)", async () => {
    mockApi(routes(fm, { 'GET /budgets/1': ok(budgetWith('submitted', [])) }))
    renderApp(`/fpa/budgets/1?${E}`)
    expect(await screen.findByTestId('sod-note')).toHaveTextContent('You prepared this budget BUD-MCUK-2026-01, so a different user must approve or reject it')
    expect(screen.queryByRole('button', { name: /Approve|Reject|Submit/ })).not.toBeInTheDocument()
  })

  it('approves through a confirmation dialog', async () => {
    const api = mockApi(
      routes(fd, {
        'GET /budgets/1': ok(budgetWith('submitted', ['approve', 'reject'])),
        'POST /budgets/1/approve': ok(budgetWith('approved', [], { approved_by: fdRef() })),
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/budgets/1?${E}`)
    await user.click(await screen.findByRole('button', { name: 'Approve budget BUD-MCUK-2026-01' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve' }))
    expect((await screen.findAllByText('The budget BUD-MCUK-2026-01 was approved.')).length).toBeGreaterThan(0)
    expect(api.calls).toContain('POST /budgets/1/approve')
    expect(screen.queryByRole('button', { name: /^Approve/ })).not.toBeInTheDocument()
  })

  it('rejects only with a reason of at least 5 characters, and a rejected budget is final', async () => {
    const api = mockApi(
      routes(fd, {
        'GET /budgets/1': ok(budgetWith('submitted', ['approve', 'reject'])),
        'POST /budgets/1/reject': ({ body }) => {
          expect(body).toEqual({ reason: 'Revenue phasing is wrong' })
          return ok(budgetWith('rejected', [], { reject_reason: 'Revenue phasing is wrong', rejected_by: fdRef() }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/budgets/1?${E}`)
    await user.click(await screen.findByRole('button', { name: 'Reject budget BUD-MCUK-2026-01' }))
    const dialog = screen.getByRole('dialog')
    await user.type(within(dialog).getByLabelText(/Reason/), 'No')
    await user.click(within(dialog).getByRole('button', { name: 'Reject' }))
    expect(api.calls.some((call) => call === 'POST /budgets/1/reject')).toBe(false)
    await user.clear(within(dialog).getByLabelText(/Reason/))
    await user.type(within(dialog).getByLabelText(/Reason/), 'Revenue phasing is wrong')
    await user.click(within(dialog).getByRole('button', { name: 'Reject' }))
    expect((await screen.findAllByText('The budget BUD-MCUK-2026-01 was rejected.')).length).toBeGreaterThan(0)
    expect(screen.getByText('A rejected budget BUD-MCUK-2026-01 is final. Prepare a new one.')).toBeInTheDocument()
    expect(screen.getByText('Reason: Revenue phasing is wrong')).toBeInTheDocument()
  })

  it('shows the label wherever a budget figure appears', async () => {
    mockApi(routes(fm, { 'GET /budgets/1': ok(budgetWith('approved', [])) }))
    renderApp(`/fpa/budgets/1?${E}`)
    await screen.findByTestId('budget-grid')
    expect(screen.getByTestId('honesty-notes')).toHaveTextContent(BUDGET_LABEL)
  })
})

function fdRef() {
  return { id: 72, full_name: 'Alison Crowther', job_title: 'Finance Director' }
}

// ---- CSV import with validate-only preview ----------------------------------------------------------------------------

describe('CSV import', () => {
  const draft = budgetWith('draft', ['edit_lines', 'import', 'submit'])

  it('checks the file without importing and shows every row error against its row number and code', async () => {
    const api = mockApi(
      routes(fm, {
        'GET /budgets/1': ok(draft),
        'POST /budgets/1/import': ({ body }) => {
          expect(body).toEqual({ csv_text: CSV_WITH_ERRORS, validate_only: true })
          return ok(importResult({ valid: false, imported: 0, row_count: 5, errors: rowErrors }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/budgets/1?${E}`)
    await screen.findByTestId('csv-import')
    fireEvent.change(screen.getByLabelText(/CSV text/), { target: { value: CSV_WITH_ERRORS } })
    await user.click(screen.getByRole('button', { name: 'Check file (no import)' }))
    const errors = await screen.findByTestId('import-errors')
    expect(errors).toHaveTextContent('The file has 3 errors in 5 data rows. Nothing was imported.')
    const row3 = within(errors).getByTestId('import-error-row-3').closest('tr') as HTMLElement
    expect(row3).toHaveTextContent('Row 3')
    expect(row3).toHaveTextContent('9999')
    expect(row3).toHaveTextContent('unknown_account')
    const row4 = within(errors).getByTestId('import-error-row-4').closest('tr') as HTMLElement
    expect(row4).toHaveTextContent('4000') // the account is read from the CSV row when the API sends none
    expect(row4).toHaveTextContent('bad_amount')
    expect(within(errors).getByTestId('import-error-row-6').closest('tr')).toHaveTextContent('first seen on row 2')
    expect(api.calls.filter((call) => call === 'POST /budgets/1/import')).toHaveLength(1)
  })

  it('says a valid file is valid and that nothing has been imported yet', async () => {
    mockApi(routes(fm, { 'GET /budgets/1': ok(draft), 'POST /budgets/1/import': ok(importResult({ row_count: 2 })) }))
    const user = userEvent.setup()
    renderApp(`/fpa/budgets/1?${E}`)
    await screen.findByTestId('csv-import')
    fireEvent.change(screen.getByLabelText(/CSV text/), { target: { value: 'account_code,period,amount\n4000,2026-10,1.00\n6300,2026-10,2.00' } })
    await user.click(screen.getByRole('button', { name: 'Check file (no import)' }))
    expect(await screen.findByText(/The file is valid: 2 rows would be imported. Nothing has been imported yet./)).toBeInTheDocument()
  })

  it('imports a valid file, replaces the grid and reports the count', async () => {
    const imported = makeBudget({ allowed_actions: ['edit_lines', 'import', 'submit'], lines: [{ account_code: '4000', account_name: 'Contract revenue', period: '2026-10', amount_minor: 555_500 }], totals_by_account: { '4000': 555_500 } })
    mockApi(
      routes(fm, {
        'GET /budgets/1': ok(draft),
        'POST /budgets/1/import': ({ body }) => {
          expect((body as { validate_only: boolean }).validate_only).toBe(false)
          return ok(importResult({ imported: 1, row_count: 1, budget: imported }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/budgets/1?${E}`)
    await screen.findByTestId('csv-import')
    fireEvent.change(screen.getByLabelText(/CSV text/), { target: { value: 'account_code,period,amount\n4000,2026-10,5555.00' } })
    await user.click(screen.getByRole('button', { name: 'Import file' }))
    expect((await screen.findAllByText(/Imported 1 line into BUD-MCUK-2026-01/)).length).toBeGreaterThan(0)
    expect(screen.getByTestId('cell-4000-2026-10')).toHaveValue('5555.00')
    expect(screen.queryByTestId('cell-6300-2026-10')).not.toBeInTheDocument()
  })

  it('shows the row errors of a refused real import (422 validation_error with errors)', async () => {
    mockApi(
      routes(fm, {
        'GET /budgets/1': ok(draft),
        'POST /budgets/1/import': { status: 422, body: { detail: { code: 'validation_error', message: 'The budget CSV has 3 error(s); nothing was imported.', errors: rowErrors, row_count: 5 } } },
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/budgets/1?${E}`)
    await screen.findByTestId('csv-import')
    fireEvent.change(screen.getByLabelText(/CSV text/), { target: { value: CSV_WITH_ERRORS } })
    await user.click(screen.getByRole('button', { name: 'Import file' }))
    expect(await screen.findByTestId('import-errors')).toHaveTextContent('Row 3')
  })
})

// ---- Budget versus actual ----------------------------------------------------------------------------------------------

describe('budget versus actual', () => {
  const routesWithVariance = (me: Me = fm, data = makeVariance()) => routes(me, { [BUDGET_LIST]: ok({ items: [budgetWith('approved', [])], total: 1 }), [VAR]: ok(data) })

  it('says favourable and adverse in words, per line and per account, and brackets negatives', async () => {
    mockApi(routesWithVariance())
    renderApp(VAR_URL)
    await screen.findByTestId('va-lines-table')
    expect(screen.getByTestId('va-status-acct_4000')).toHaveTextContent('Favourable')
    expect(screen.getByTestId('va-status-acct_6300')).toHaveTextContent('Adverse')
    expect(screen.getByTestId('va-status-profit')).toHaveTextContent('Favourable')
    expect(screen.getByTestId('va-status-6300')).toHaveTextContent('Adverse')
    expect(screen.getByTestId('va-actual-acct_6300')).toHaveTextContent('(£4,500.00)')
    expect(screen.getByTestId('va-variance-acct_6300')).toHaveTextContent('(£1,500.00)')
    expect(screen.getByTestId('va-actual-4000')).toHaveTextContent('£1,256,800.00')
    expect(screen.getByTestId('va-pct-4000')).toHaveTextContent('25.68%')
    expect(screen.getByTestId('honesty-notes')).toHaveTextContent(BUDGET_LABEL)
  })

  it('shows a null variance % as "Not defined" with the API reason, and on-budget in words', async () => {
    const data = makeVariance()
    data.accounts[1] = { ...data.accounts[1]!, month: { ...data.accounts[1]!.month, status: 'on_budget', variance_minor: 0 } }
    mockApi(routesWithVariance(fm, data))
    renderApp(VAR_URL)
    await screen.findByTestId('va-accounts-table')
    const pct = screen.getByTestId('va-pct-5100')
    expect(pct).toHaveTextContent('Not defined')
    expect(pct).toHaveTextContent('The budget is 0.')
    expect(screen.getByTestId('va-status-5100')).toHaveTextContent('On budget')
  })

  it('keeps the budget and month range in the URL and refetches when they change', async () => {
    const api = mockApi(
      routes(fm, {
        [BUDGET_LIST]: ok({ items: [budgetWith('approved', [])], total: 1 }),
        [VAR]: ok(makeVariance()),
        'GET /budget-variance?company_id=1&budget_id=1&date_from=2026-11-01&date_to=2027-01-31': ok(makeVariance({ date_to: '2027-01-31', months: ['2026-11', '2026-12', '2027-01'] })),
      }),
    )
    const user = userEvent.setup()
    renderApp(VAR_URL)
    await screen.findByTestId('va-lines-table')
    await user.selectOptions(screen.getByLabelText('To month'), '2027-01')
    await waitFor(() => expect(api.calls).toContain('GET /budget-variance?company_id=1&budget_id=1&date_from=2026-11-01&date_to=2027-01-31'))
    expect(screen.getByTestId('location')).toHaveTextContent('to=2027-01')
    expect(screen.getByTestId('location')).toHaveTextContent('budget_id=1')
  })

  it('drills an actual P&L line into the reports drill, and links an account actual to the GL ledger', async () => {
    const drill: Drill = {
      company_id: 1,
      currency_code: 'GBP',
      statement: 'pl',
      line_code: 'acct_4000',
      label: 'Contract revenue',
      column: 'amount',
      date_from: '2026-11-01',
      date_to: '2026-11-30',
      kind: 'components',
      amount_minor: 125_680_000,
      amount: '1256800.00',
      accounts: [],
      components: [{ code: 'acct_x', label: 'Part of revenue', amount_minor: 125_680_000 }],
      labels: [],
      allowed_actions: ['drill'],
    }
    const api = mockApi(
      routes(fm, {
        [BUDGET_LIST]: ok({ items: [budgetWith('approved', [])], total: 1 }),
        [VAR]: ok(makeVariance()),
        'GET /reports/drill?company_id=1&statement=pl&line=acct_4000&date_from=2026-11-01&date_to=2026-11-30': ok(drill),
      }),
    )
    const user = userEvent.setup()
    renderApp(VAR_URL)
    await user.click(await screen.findByRole('button', { name: /^Drill into actual of Contract revenue/ }))
    expect(await screen.findByTestId('drill-panel')).toHaveTextContent('Part of revenue')
    expect(api.unmatched).toEqual([])
    expect(within(screen.getByTestId('va-accounts-table')).getAllByRole('link', { name: /£/ })[0]).toHaveAttribute('href', `/gl/ledger?entity=MCUK&account=4000&from=2026-11-01&to=2026-11-30`)
  })

  it('uses the year-to-date column on request and offers the CSV export only when the API lists export', async () => {
    mockApi(routesWithVariance(auditor, makeVariance({ allowed_actions: ['drill'] })))
    renderApp(`${VAR_URL}&basis=ytd`)
    await screen.findByTestId('va-lines-table')
    expect(screen.getByTestId('va-variance-acct_4000')).toHaveTextContent('(£743,200.00)')
    expect(screen.getByTestId('variance-basis')).toHaveTextContent('Year to date')
    expect(screen.queryByTestId('export-csv')).not.toBeInTheDocument()
  })

  it('links the export with exactly the screen parameters', async () => {
    mockApi(routesWithVariance())
    renderApp(VAR_URL)
    expect(await screen.findByTestId('export-csv')).toHaveAttribute('href', '/api/v1/reports/budget-variance/export?company_id=1&format=csv&budget_id=1&date_from=2026-11-01&date_to=2026-11-30')
  })

  it('is empty without a budget, and an error with retry when the figures fail', async () => {
    mockApi(routes(fm, { [BUDGET_LIST]: ok({ items: [], total: 0 }) }))
    const view = renderApp(VAR_URL)
    expect(await screen.findByText('No budget to compare with')).toBeInTheDocument()
    view.unmount()
    mockApi(routes(fm, { [BUDGET_LIST]: ok({ items: [budgetWith('approved', [])], total: 1 }), [VAR]: fail(500, 'boom', 'Engine failure') }))
    renderApp(VAR_URL)
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load budget versus actual')
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })
})

// ---- Forecasts ------------------------------------------------------------------------------------------------------

describe('forecasts', () => {
  it('lists versions with the actuals month and status in words', async () => {
    mockApi(routes(fm, { [FORECAST_LIST]: ok({ items: [forecastHeader(), forecastHeader({ id: 2, code: 'FC-MCUK-2026-02', status: 'approved' })], total: 2 }), [BUDGET_LIST]: ok({ items: [budgetWith('approved', [])], total: 1 }) }))
    renderApp(`/fpa/forecasts?${E}`)
    const table = await screen.findByRole('region', { name: 'Forecast versions' })
    expect(within(table).getByRole('link', { name: 'FC-MCUK-2026-02' })).toBeInTheDocument()
    expect(within(table).getAllByText('Oct 2026')).toHaveLength(2)
    expect(screen.getByTestId('honesty-notes')).toHaveTextContent(OUTTURN_NOTE)
    expect(screen.getByRole('button', { name: 'New forecast from a budget' })).toBeEnabled()
  })

  it('creates a version from an approved budget and opens it', async () => {
    const created = makeForecast({ id: 5, code: 'FC-MCUK-2026-05', name: 'F5', allowed_actions: ['edit_lines', 'submit', 'copy'] })
    mockApi(
      routes(fm, {
        [FORECAST_LIST]: ok({ items: [], total: 0 }),
        [BUDGET_LIST]: ok({ items: [budgetWith('approved', [])], total: 1 }),
        'POST /forecasts': ({ body }) => {
          expect(body).toEqual({ company_id: 1, name: 'F5', base_budget_id: 1, actuals_through: '2026-10' })
          return ok(created)
        },
        'GET /forecasts/5': ok(created),
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/forecasts?${E}`)
    await user.click(await screen.findByRole('button', { name: 'New forecast from a budget' }))
    await user.type(screen.getByLabelText(/^Name/), 'F5')
    await user.click(screen.getByRole('button', { name: 'Create draft forecast' }))
    expect(await screen.findByRole('heading', { name: 'F5' })).toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent('/fpa/forecasts/5')
  })

  const draft = forecastWith('draft', ['edit_lines', 'submit', 'copy', 'export'])

  it('marks actual months "actual (ledger)" and read-only, and makes only forecast months editable in a draft', async () => {
    mockApi(routes(fm, { 'GET /forecasts/1': ok(draft) }))
    renderApp(`/fpa/forecasts/1?${E}`)
    const grid = await screen.findByTestId('forecast-grid')
    expect(within(grid).getAllByText('actual (ledger)').length).toBeGreaterThan(0)
    const actual = within(grid).getByTestId('cell-4000-2026-10')
    expect(actual).toHaveAttribute('data-source', 'actual')
    expect(actual).toHaveTextContent('£1,256,800.00')
    expect(actual.querySelector('input')).toBeNull()
    expect(within(grid).getByLabelText('4000 Nov 2026, GBP')).toBeEnabled()
    expect(within(grid).getAllByRole('textbox')).toHaveLength(3 * 11)
  })

  it('has no editable cell in a submitted or approved version and an auditor cannot edit', async () => {
    mockApi(routes(auditor, { 'GET /forecasts/1': ok(forecastWith('submitted', ['export'])) }))
    renderApp(`/fpa/forecasts/1?${E}`)
    const grid = await screen.findByTestId('forecast-grid')
    expect(within(grid).queryByRole('textbox')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Save|Submit|Approve|Reject|Copy/ })).not.toBeInTheDocument()
    expect(screen.getByTestId('export-csv')).toHaveAttribute('href', '/api/v1/reports/forecast/export?company_id=1&format=csv&version_id=1')
  })

  it('saves an edited forecast month and refreshes the outturn', async () => {
    const after = makeForecast({ allowed_actions: ['edit_lines', 'submit', 'copy', 'export'] })
    after.accounts[1] = { ...after.accounts[1]!, outturn_minor: 9_999_999 }
    const api = mockApi(
      routes(fm, {
        'GET /forecasts/1': ok(draft),
        'PUT /forecasts/1/lines': ({ body }) => {
          expect(body).toEqual({ lines: [{ account_code: '6300', period: '2026-12', amount_minor: 500000 }] })
          return ok(after)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/forecasts/1?${E}`)
    const box = await screen.findByLabelText('6300 Dec 2026, GBP')
    await user.clear(box)
    await user.type(box, '5000')
    await user.click(screen.getByRole('button', { name: 'Save changes (1)' }))
    expect((await screen.findAllByText('Saved 1 change to FC-MCUK-2026-01.')).length).toBeGreaterThan(0)
    expect(screen.getByTestId('fo-outturn-6300')).toHaveTextContent('£99,999.99')
    expect(api.calls).toContain('PUT /forecasts/1/lines')
  })

  it('shows the full-year outturn against budget with words and the null % reason', async () => {
    mockApi(routes(fd, { 'GET /forecasts/1': ok(forecastWith('submitted', ['approve', 'reject', 'export'])) }))
    renderApp(`/fpa/forecasts/1?${E}`)
    await screen.findByTestId('outturn-table')
    expect(screen.getByTestId('fo-status-4000')).toHaveTextContent('Favourable')
    expect(screen.getByTestId('fo-status-6300')).toHaveTextContent('Adverse')
    expect(screen.getByTestId('fo-status-profit')).toHaveTextContent('Adverse')
    expect(screen.getByTestId('fo-variance-profit')).toHaveTextContent('(£614,000.00)')
    expect(within(screen.getByTestId('outturn-table')).getByText('The budget is 0.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Approve forecast FC-MCUK-2026-01' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reject forecast FC-MCUK-2026-01' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Submit|Copy/ })).not.toBeInTheDocument()
  })

  it('submits a draft through the workflow button', async () => {
    const api = mockApi(routes(fm, { 'GET /forecasts/1': ok(draft), 'POST /forecasts/1/submit': ok(forecastWith('submitted', ['export'], { submitted_by: fmRef })) }))
    const user = userEvent.setup()
    renderApp(`/fpa/forecasts/1?${E}`)
    await user.click(await screen.findByRole('button', { name: 'Submit for approval (forecast FC-MCUK-2026-01)' }))
    expect((await screen.findAllByText('The forecast FC-MCUK-2026-01 was submitted for approval.')).length).toBeGreaterThan(0)
    expect(api.calls).toContain('POST /forecasts/1/submit')
    await waitFor(() => expect(screen.queryByTestId('forecast-grid')?.querySelector('input')).toBeNull())
  })

  it('copies a version into a new draft and opens it', async () => {
    const copy = makeForecast({ id: 9, code: 'FC-MCUK-2026-09', name: 'Forecast v1 (copy)', allowed_actions: ['edit_lines', 'submit', 'copy'], copied_from_id: 1 })
    mockApi(
      routes(fm, {
        'GET /forecasts/1': ok(forecastWith('approved', ['copy', 'export'])),
        'POST /forecasts/1/copy': ({ body }) => {
          expect(body).toEqual({ name: 'Forecast v1 (copy)' })
          return ok(copy)
        },
        'GET /forecasts/9': ok(copy),
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/forecasts/1?${E}`)
    await user.click(await screen.findByRole('button', { name: 'Copy version (forecast FC-MCUK-2026-01)' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Create copy' }))
    expect(await screen.findByRole('heading', { name: 'Forecast v1 (copy)' })).toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent('/fpa/forecasts/9')
  })
})

// ---- Scenarios ------------------------------------------------------------------------------------------------------

describe('scenarios', () => {
  const full = scenarioWith(['edit_assumptions', 'create_version'])

  it('lists scenarios with the not-a-forecast-of-record label', async () => {
    mockApi(routes(fm, { 'GET /forecast-scenarios?company_id=1': ok({ items: [scenarioHeader()], total: 1 }), [FORECAST_LIST]: ok({ items: [forecastHeader()], total: 1 }) }))
    renderApp(`/fpa/scenarios?${E}`)
    const table = await screen.findByRole('region', { name: 'Scenarios' })
    expect(within(table).getByRole('link', { name: 'SC-MCUK-2026-01' })).toBeInTheDocument()
    expect(screen.getByTestId('honesty-notes')).toHaveTextContent(SCENARIO_LABEL)
  })

  it('shows base against scenario side by side with the profit impact in words', async () => {
    mockApi(routes(fm, { 'GET /forecast-scenarios/1': ok(full) }))
    renderApp(`/fpa/scenarios/1?${E}`)
    await screen.findByTestId('profit-impact')
    expect(screen.getByTestId('honesty-notes')).toHaveTextContent(SCENARIO_LABEL)
    expect(screen.getByTestId('sc-base-4000')).toHaveTextContent('£12,256,800.00')
    expect(screen.getByTestId('sc-scenario-4000')).toHaveTextContent('£13,356,800.00')
    expect(screen.getByTestId('sc-diff-4000')).toHaveTextContent('£1,100,000.00')
    expect(screen.getByTestId('impact-difference')).toHaveTextContent('£1,100,000.00')
    expect(screen.getByTestId('impact-words')).toHaveTextContent('Full-year profit improves by £1,100,000.00.')
    expect(within(screen.getByTestId('scenario-months')).getAllByText(/actual \(ledger\)|forecast/).length).toBeGreaterThan(0)
  })

  it('says a negative impact in words, not by sign', async () => {
    mockApi(routes(fm, { 'GET /forecast-scenarios/1': ok(scenarioWith([], { profit: { ...makeScenario().profit, impact_minor: -250_000 } })) }))
    renderApp(`/fpa/scenarios/1?${E}`)
    expect(await screen.findByTestId('impact-words')).toHaveTextContent('Full-year profit falls by £2,500.00.')
    expect(screen.getByTestId('impact-difference')).toHaveTextContent('(£2,500.00)')
  })

  it('validates a driver to 2 decimals, then applies the set through the API', async () => {
    const next = scenarioWith(['edit_assumptions', 'create_version'], { assumptions: [assumption(), assumption({ driver: 'payroll_pct', value_pct: '-2.50', from_period: '2027-01', note: null })] })
    const api = mockApi(
      routes(fm, {
        'GET /forecast-scenarios/1': ok(full),
        'PUT /forecast-scenarios/1/assumptions': ({ body }) => {
          expect(body).toEqual({
            assumptions: [
              { driver: 'revenue_pct', value_pct: '10.00', from_period: '2026-11', note: 'Pipeline' },
              { driver: 'payroll_pct', value_pct: '-2.50', from_period: '2027-01' },
            ],
          })
          return ok(next)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/scenarios/1?${E}`)
    const payroll = await screen.findByLabelText(/Payroll change %/)
    await user.type(payroll, '-2.5')
    await user.click(screen.getByRole('button', { name: 'Apply drivers' }))
    expect(await screen.findAllByText(/exactly 2 decimals, for example/)).not.toHaveLength(0)
    expect(api.calls.some((call) => call.startsWith('PUT'))).toBe(false)
    await user.type(payroll, '0')
    await user.selectOptions(screen.getByLabelText(/Payroll from month/), '2027-01')
    await user.click(screen.getByRole('button', { name: 'Apply drivers' }))
    expect((await screen.findAllByText(/The drivers were applied/)).length).toBeGreaterThan(0)
    expect(api.calls).toContain('PUT /forecast-scenarios/1/assumptions')
  })

  it('creates a forecast version from the scenario and navigates to the new draft', async () => {
    const created = makeForecast({ id: 12, code: 'FC-MCUK-2026-12', name: 'Revenue up 10% version', allowed_actions: ['edit_lines', 'submit', 'copy'], assumptions: [assumption()] })
    const api = mockApi(
      routes(fm, {
        'GET /forecast-scenarios/1': ok(full),
        'POST /forecast-scenarios/1/create-version': ({ body }) => {
          expect(body).toEqual({ name: 'Revenue up 10% version' })
          return ok(created)
        },
        'GET /forecasts/12': ok(created),
      }),
    )
    const user = userEvent.setup()
    renderApp(`/fpa/scenarios/1?${E}`)
    await user.click(await screen.findByRole('button', { name: 'Create forecast version from scenario' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Create draft version' }))
    expect(await screen.findByRole('heading', { name: 'Revenue up 10% version' })).toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent('/fpa/forecasts/12')
    expect(screen.getByText('Draft')).toBeInTheDocument()
    expect(screen.getByText(/Revenue 10.00% from Nov 2026 \(Pipeline\)/)).toBeInTheDocument()
    expect(api.unmatched).toEqual([])
  })

  it('an auditor sees the result and the drivers read-only, with no create or apply button', async () => {
    mockApi(routes(auditor, { 'GET /forecast-scenarios/1': ok(scenarioWith([])) }))
    renderApp(`/fpa/scenarios/1?${E}`)
    await screen.findByTestId('profit-impact')
    expect(screen.queryByRole('button', { name: /Create|Apply/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Scenario drivers' })).not.toBeInTheDocument()
    expect(screen.getByText(/Revenue 10.00% from Nov 2026/)).toBeInTheDocument()
  })
})

// ---- 390 px cards ------------------------------------------------------------------------------------------------------

describe('12-month grids at 390 px', () => {
  it('collapse to one card per account, with a line per month and no table (budget)', async () => {
    narrow()
    mockApi(routes(fm, { 'GET /budgets/1': ok(budgetWith('draft', ['edit_lines', 'import', 'submit'])) }))
    renderApp(`/fpa/budgets/1?${E}`)
    const grid = await screen.findByRole('list', { name: 'Budget lines by account and month' })
    const cards = within(grid).getAllByTestId('grid-card')
    expect(cards).toHaveLength(2)
    expect(within(cards[0] as HTMLElement).getByLabelText('4000 Oct 2026, GBP')).toBeInTheDocument()
    expect(within(cards[0] as HTMLElement).getAllByRole('textbox')).toHaveLength(12)
    expect(within(grid).queryByRole('table')).not.toBeInTheDocument()
  })

  it('marks actual months on the card and keeps them read-only (forecast)', async () => {
    narrow()
    mockApi(routes(fm, { 'GET /forecasts/1': ok(forecastWith('draft', ['edit_lines', 'submit'])) }))
    renderApp(`/fpa/forecasts/1?${E}`)
    const grid = await screen.findByRole('list', { name: 'Forecast outturn by account and month' })
    const card = within(grid).getAllByTestId('grid-card')[0] as HTMLElement
    expect(within(card).getByTestId('cell-4000-2026-10')).toHaveTextContent('actual (ledger)')
    expect(within(card).getAllByRole('textbox')).toHaveLength(11)
  })
})

// ---- Accessibility -----------------------------------------------------------------------------------------------------

describe('accessibility', () => {
  const pages: { name: string; url: string; routes: Record<string, Handler> }[] = [
    { name: 'budgets', url: `/fpa/budgets?${E}`, routes: { [BUDGET_LIST]: ok({ items: [budgetHeader()], total: 1 }) } },
    { name: 'a draft budget', url: `/fpa/budgets/1?${E}`, routes: { 'GET /budgets/1': ok(budgetWith('draft', ['edit_lines', 'import', 'submit'])) } },
    { name: 'budget versus actual', url: VAR_URL, routes: { [BUDGET_LIST]: ok({ items: [budgetWith('approved', [])], total: 1 }), [VAR]: ok(makeVariance()) } },
    { name: 'forecasts', url: `/fpa/forecasts?${E}`, routes: { [FORECAST_LIST]: ok({ items: [forecastHeader()], total: 1 }), [BUDGET_LIST]: ok({ items: [], total: 0 }) } },
    { name: 'a draft forecast', url: `/fpa/forecasts/1?${E}`, routes: { 'GET /forecasts/1': ok(forecastWith('draft', ['edit_lines', 'submit', 'copy', 'export'])) } },
    { name: 'scenarios', url: `/fpa/scenarios?${E}`, routes: { 'GET /forecast-scenarios?company_id=1': ok({ items: [scenarioHeader()], total: 1 }), [FORECAST_LIST]: ok({ items: [forecastHeader()], total: 1 }) } },
    { name: 'a scenario', url: `/fpa/scenarios/1?${E}`, routes: { 'GET /forecast-scenarios/1': ok(scenarioWith(['edit_assumptions', 'create_version'])) } },
  ]
  it.each(pages)('has no serious or critical axe violation on $name (colour contrast needs a real browser)', async ({ url, routes: extra }) => {
    mockApi(routes(fm, extra))
    const view = renderApp(url)
    await screen.findByRole('heading', { level: 1 })
    await waitFor(() => expect(screen.queryByText(/^Loading /)).not.toBeInTheDocument())
    const results = await axe.run(view.container, AXE_OPTIONS)
    const bad = results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
    expect(bad.map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(' | ')}`)).toEqual([])
    // Label in name (WCAG 2.5.3): every aria-label contains the visible text of its control.
    expect(await labelInNameProblems(view.container)).toEqual([])
  })
})
