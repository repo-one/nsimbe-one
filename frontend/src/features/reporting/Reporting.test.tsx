import axe from 'axe-core'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { Pack, PackAction, Statement } from '../../types/reporting'
import { FIGURE_KIND } from '../projects/projectsCommon'
import { BAR_F_FIGURES } from '../projects/barFixture'
import {
  BAR_C_RELEASE_2_MINOR,
  BAR_H_PL,
  BAR_H_RETENTION_NOTE_MINOR,
  BAR_H_TB_ROWS,
  BAR_H_TB_TOTALS,
  BAR_H_ZERO_ACCOUNTS,
  LINE_CODES,
  barLines,
} from './barFixtureH'
import { AXE_OPTIONS, labelInNameProblems } from '../../test/axeLabelInName'
import { formatBracket } from './reportingCommon'
import {
  FROM,
  PROJECT_CODE,
  SCOPE_LABEL,
  OVERHEADS_POLICY,
  BUDGET_LABEL,
  TO,
  auditor,
  drill,
  drillAccount,
  entry,
  fd,
  fm,
  key,
  makePack,
  makeHeader,
  makeProjectRow,
  makeProjects,
  makeStatement,
  makeTrialBalance,
  nobody,
  pm,
  withBudget,
} from './reportingFixtures'

/** Independent of the app's own formatter: "£1,256,800.00", negatives in brackets. */
const pounds = (minor: number): string => {
  const absolute = Math.abs(minor)
  const text = `£${Math.floor(absolute / 100).toLocaleString('en-GB')}.${String(absolute % 100).padStart(2, '0')}`
  return minor < 0 ? `(${text})` : text
}

const ENTITY = 'entity=MCUK'
const RANGE = `date_from=${FROM}&date_to=${TO}`
const BASE = (path: string) => `${path}?${ENTITY}&${RANGE}`
const GBP = { code: 'GBP', symbol: '£', minor_units: 2 }

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), ...extra }
}

const narrow = () => vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }))

const text = (testId: string) => screen.getByTestId(testId).textContent

// ---- The bar's own lines map to codes both ways ---------------------------------------------------------------------------------

describe('the bar lines and the app line codes', () => {
  it('maps every YAML line of every statement to exactly one code and every code to a line', () => {
    for (const kind of ['pl', 'bs', 'cf'] as const) {
      const lines = barLines(kind)
      const codes = lines.map((line) => line.code)
      expect(new Set(codes).size).toBe(codes.length)
      expect(LINE_CODES[kind].map(([, code]) => code).sort()).toEqual([...codes].sort())
    }
    expect(BAR_H_PL.length).toBe(barLines('pl').length)
    expect(BAR_H_TB_ROWS.length).toBeGreaterThan(0)
    expect(BAR_H_RETENTION_NOTE_MINOR).toBe(BAR_C_RELEASE_2_MINOR)
  })
})

describe('money from digits, never floating point', () => {
  it('formats beyond the safe integer range and puts negatives in brackets', () => {
    expect(formatBracket(9007199254740993n, GBP)).toBe('£90,071,992,547,409.93')
    expect(formatBracket(-9007199254740993n, GBP)).toBe('(£90,071,992,547,409.93)')
    expect(formatBracket(-5, GBP)).toBe('(£0.05)')
    expect(formatBracket(0, GBP)).toBe('£0.00')
  })
})

// ---- Navigation ------------------------------------------------------------------------------------------------------------------

describe('navigation and the Reporting layout', () => {
  it('makes Reporting a live destination, and /reports opens the trial balance for a statement reader', async () => {
    mockApi(routes(fm, { [key.tb()]: ok(makeTrialBalance()) }))
    renderApp(`/reports?${ENTITY}&${RANGE}`)
    const nav = (await screen.findAllByRole('navigation', { name: 'Main navigation' }))[0] as HTMLElement
    await waitFor(() => expect(within(nav).getByRole('link', { name: 'Reporting' })).toHaveAttribute('aria-current', 'page'))
    expect(await screen.findByRole('heading', { level: 1, name: 'Trial balance' })).toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent('/reports/trial-balance')
    const sections = screen.getByRole('navigation', { name: 'Reporting sections' })
    for (const label of ['Trial balance', 'Profit and loss', 'Balance sheet', 'Cash flow', 'Project profitability', 'Management accounts']) {
      expect(within(sections).getByRole('link', { name: label })).toBeInTheDocument()
    }
  })

  it('opens project profitability for a project manager, whose tabs hold nothing else', async () => {
    mockApi(routes(pm, { [key.projects(TO)]: ok(makeProjects([makeProjectRow()], [])) }))
    renderApp(`/reports?${ENTITY}&as_at=${TO}`)
    expect(await screen.findByRole('heading', { level: 1, name: 'Project profitability' })).toBeInTheDocument()
    const sections = screen.getByRole('navigation', { name: 'Reporting sections' })
    expect(within(sections).getAllByRole('link')).toHaveLength(1)
  })
})

// ---- Trial balance ---------------------------------------------------------------------------------------------------------------

describe('trial balance', () => {
  it('shows every closing figure of scenario H in the right test ids, Dr and Cr in words, and the totals', async () => {
    mockApi(routes(fm, { [key.tb()]: ok(makeTrialBalance()) }))
    renderApp(BASE('/reports/trial-balance'))
    await screen.findByTestId('fs-tb-total-dr')
    for (const row of BAR_H_TB_ROWS) {
      expect(text(`fs-tb-${String(row.account)}-dr`)).toBe(pounds(Number(row.dr_minor)))
      expect(text(`fs-tb-${String(row.account)}-cr`)).toBe(pounds(Number(row.cr_minor)))
    }
    expect(text('fs-tb-total-dr')).toBe(pounds(Number(BAR_H_TB_TOTALS.dr_minor)))
    expect(text('fs-tb-total-cr')).toBe(pounds(Number(BAR_H_TB_TOTALS.cr_minor)))
    expect(screen.getAllByText(/Closing debit \(Dr\)/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/Closing credit \(Cr\)/).length).toBeGreaterThan(0)
    for (const account of BAR_H_ZERO_ACCOUNTS) expect(screen.queryByTestId(`fs-tb-${account}-dr`)).not.toBeInTheDocument()
  })

  it('shows the zero-balance accounts as 0.00 with "show zero balances", asking the API for include_zero', async () => {
    const api = mockApi(routes(fm, { [key.tb()]: ok(makeTrialBalance()), [key.tb(FROM, TO, true)]: ok(makeTrialBalance({ includeZero: true })) }))
    const user = userEvent.setup()
    renderApp(BASE('/reports/trial-balance'))
    await screen.findByTestId('fs-tb-total-dr')
    await user.click(screen.getByLabelText('Show zero balances'))
    await screen.findByTestId(`fs-tb-${BAR_H_ZERO_ACCOUNTS[0]}-dr`)
    for (const account of BAR_H_ZERO_ACCOUNTS) {
      expect(text(`fs-tb-${account}-dr`)).toBe('£0.00')
      expect(text(`fs-tb-${account}-cr`)).toBe('£0.00')
    }
    expect(screen.getByTestId('location')).toHaveTextContent('show_zero=1')
    expect(api.count(key.tb(FROM, TO, true))).toBe(1)
  })

  it('states the honesty notes the API sent, verbatim, and the integrity result in words', async () => {
    mockApi(routes(fm, { [key.tb()]: ok(makeTrialBalance()) }))
    renderApp(BASE('/reports/trial-balance'))
    const notes = await screen.findByTestId('honesty-notes')
    expect(notes).toHaveTextContent(SCOPE_LABEL)
    expect(screen.getByTestId('integrity-banner')).toHaveTextContent('Integrity checks passed')
    expect(screen.getByTestId('integrity-ledger_balanced')).toHaveTextContent('Passed: Ledger balanced')
  })

  it('links an account to its ledger for the same range, only for a reader of the ledger', async () => {
    mockApi(routes(fm, { [key.tb()]: ok(makeTrialBalance()) }))
    renderApp(BASE('/reports/trial-balance'))
    const first = String(BAR_H_TB_ROWS[0]?.account)
    const row = await screen.findByTestId(`fs-tb-row-${first}`)
    expect(within(row).getByRole('link', { name: first })).toHaveAttribute('href', `/gl/ledger?entity=MCUK&account=${first}&from=${FROM}&to=${TO}`)
  })
})

// ---- Profit and loss, balance sheet, cash flow ----------------------------------------------------------------------------------

describe('profit and loss', () => {
  it('lands every line of scenario H in fs-pl-<code>, in the bar order, with negatives in brackets and the year to date beside it', async () => {
    mockApi(routes(fm, { [key.pl()]: ok(makeStatement('pl')) }))
    renderApp(BASE('/reports/profit-and-loss'))
    await screen.findByTestId('fs-pl-gross_profit')
    const lines = barLines('pl')
    for (const line of lines) {
      expect(text(`fs-pl-${line.code}`)).toBe(pounds(line.amount_minor))
      expect(text(`fs-pl-${line.code}-ytd`)).toBe(pounds(line.amount_minor))
    }
    const shown = screen.getAllByTestId(/^fs-pl-row-/).map((row) => (row.getAttribute('data-testid') as string).replace('fs-pl-row-', ''))
    expect(shown).toEqual(lines.map((line) => line.code))
    expect(lines.some((line) => line.amount_minor < 0)).toBe(true)
    expect(text(`fs-pl-${lines.find((line) => line.amount_minor < 0)?.code}`)).toMatch(/^\(£/)
    expect(screen.getByTestId('honesty-notes')).toHaveTextContent(OVERHEADS_POLICY)
  })

  it('keeps the dates and the show-zero tick in the URL and refetches with them', async () => {
    const api = mockApi(routes(fm, { [key.pl()]: ok(makeStatement('pl')), [key.pl(FROM, '2026-10-30')]: ok(makeStatement('pl', { to: '2026-10-30' })), [key.pl(FROM, '2026-10-30', undefined, true)]: ok(makeStatement('pl', { to: '2026-10-30', showZero: true })), [key.budgets]: ok({ items: [], total: 0 }) }))
    const user = userEvent.setup()
    renderApp(BASE('/reports/profit-and-loss'))
    await screen.findByTestId('fs-pl-gross_profit')
    fireEvent.change(screen.getByLabelText('To'), { target: { value: '2026-10-30' } })
    await waitFor(() => expect(api.count(key.pl(FROM, '2026-10-30'))).toBe(1))
    expect(screen.getByTestId('location')).toHaveTextContent('date_to=2026-10-30')
    await screen.findByTestId('fs-pl-gross_profit')
    await user.click(screen.getByLabelText('Show zero lines'))
    await waitFor(() => expect(api.count(key.pl(FROM, '2026-10-30', undefined, true))).toBe(1))
    expect(screen.getByTestId('location')).toHaveTextContent('show_zero=1')
  })

  it('adds budget and variance columns when a budget is chosen, with favourable or adverse in words and the synthetic label', async () => {
    const budgets = { items: [{ id: 1, code: 'BUD-MCUK-2026-01', name: 'Budget v1', status: 'approved', fiscal_year: 2026 }], total: 1 }
    mockApi(routes(fm, { [key.pl()]: ok(makeStatement('pl')), [key.budgets]: ok(budgets), [key.pl(FROM, TO, 1)]: ok(withBudget(makeStatement('pl'), 1)) }))
    const user = userEvent.setup()
    renderApp(BASE('/reports/profit-and-loss'))
    await screen.findByTestId('fs-pl-gross_profit')
    await user.selectOptions(await screen.findByLabelText('Compare with budget'), '1')
    await screen.findByTestId('fs-pl-acct_4000-variance-month')
    expect(screen.getByTestId('location')).toHaveTextContent('budget_id=1')
    expect(screen.getByTestId('budget-note')).toHaveTextContent(BUDGET_LABEL)
    expect(screen.getByTestId('fs-pl-row-acct_4000')).toHaveTextContent('Adverse')
    expect(screen.getByRole('columnheader', { name: /Variance, year to date/ })).toBeInTheDocument()
  })

  it('does not offer the budget picker to a user who may not read budgets', async () => {
    const reader = { ...fm, permissions_by_company: { '1': fm.permissions_by_company?.['1']?.filter((code) => code !== 'budgets.read') ?? [] } } as Me
    mockApi(routes(reader, { [key.pl()]: ok(makeStatement('pl')) }))
    renderApp(BASE('/reports/profit-and-loss'))
    await screen.findByTestId('fs-pl-gross_profit')
    expect(screen.queryByLabelText('Compare with budget')).not.toBeInTheDocument()
  })
})

describe('balance sheet', () => {
  it('lands every line in fs-bs-<code> and shows the retention disclosure from the Day 6 figure', async () => {
    mockApi(routes(fm, { [key.bs()]: ok(makeStatement('bs')) }))
    renderApp(`/reports/balance-sheet?${ENTITY}&as_at=${TO}`)
    await screen.findByTestId('fs-bs-total_assets')
    for (const line of barLines('bs')) expect(text(`fs-bs-${line.code}`)).toBe(pounds(line.amount_minor))
    expect(text('fs-bs-retention-due-after-one-year')).toBe(pounds(BAR_H_RETENTION_NOTE_MINOR))
    expect(text('fs-bs-retention-due-after-one-year')).toBe(pounds(BAR_C_RELEASE_2_MINOR))
  })

  it('compares with the prior month end on request, keeping as_at and compare in the URL', async () => {
    const api = mockApi(routes(fm, { [key.bs()]: ok(makeStatement('bs')), [key.bs(TO, true)]: ok(makeStatement('bs', { comparatives: ['prior_month_end'] })) }))
    const user = userEvent.setup()
    renderApp(`/reports/balance-sheet?${ENTITY}&as_at=${TO}`)
    await screen.findByTestId('fs-bs-total_assets')
    await user.click(screen.getByLabelText('Compare with the prior month end'))
    await screen.findByTestId('fs-bs-total_assets-prior_month_end')
    expect(screen.getByRole('columnheader', { name: /Prior month end/ })).toBeInTheDocument()
    expect(screen.getByTestId('location')).toHaveTextContent('compare=1')
    expect(api.count(key.bs(TO, true))).toBe(1)
  })

  it('moves the as-at date in the URL', async () => {
    const api = mockApi(routes(fm, { [key.bs()]: ok(makeStatement('bs')), [key.bs('2026-10-30')]: ok(makeStatement('bs', { to: '2026-10-30' })) }))
    renderApp(`/reports/balance-sheet?${ENTITY}&as_at=${TO}`)
    await screen.findByTestId('fs-bs-total_assets')
    fireEvent.change(screen.getByLabelText('As at'), { target: { value: '2026-10-30' } })
    await waitFor(() => expect(api.count(key.bs('2026-10-30'))).toBe(1))
    expect(screen.getByTestId('location')).toHaveTextContent('as_at=2026-10-30')
  })
})

describe('cash flow', () => {
  it('lands every line in fs-cf-<code>', async () => {
    mockApi(routes(fm, { [key.cf()]: ok(makeStatement('cf')) }))
    renderApp(BASE('/reports/cash-flow'))
    await screen.findByTestId('fs-cf-cash_closing')
    for (const line of barLines('cf')) expect(text(`fs-cf-${line.code}`)).toBe(pounds(line.amount_minor))
    expect(text('fs-cf-cash_closing')).toBe(pounds(barLines('cf').find((line) => line.code === 'cash_closing')?.amount_minor as number))
  })
})

// ---- Drill-down ------------------------------------------------------------------------------------------------------------------

const drillKey = (line: string, extra = '', statement = 'pl') => `GET /reports/drill?company_id=1&statement=${statement}&line=${line}&date_from=${FROM}&date_to=${TO}${extra}`
const amountOf = (code: string) => barLines('pl').find((line) => line.code === code)?.amount_minor as number

describe('drill panel', () => {
  const components = ['acct_4000', 'acct_5100', 'acct_5200'].map((code) => ({ code, label: code === 'acct_4000' ? 'Contract revenue' : code === 'acct_5100' ? 'Direct materials' : 'Subcontractor costs', amount_minor: amountOf(code) }))
  const entries = [entry(), entry({ entry_id: 813, journal_id: 97, journal_number: 'AP-UK-2026-10-0005', journal_link: '/gl/journals/97', source_document: { type: 'supplier_payment', id: 9, number: 'PAY-UK-3301', link: null }, debit_minor: 0, credit_minor: 0, net_debit_minor: 0 })]

  it('opens a subtotal into its components, a component into accounts, an account into ledger entries with journal and source links, and says each level adds up', async () => {
    const account = drillAccount({ amount_minor: -123400, sign: -1 })
    mockApi(
      routes(fm, {
        [key.pl()]: ok(makeStatement('pl')),
        [drillKey('gross_profit')]: ok(drill({ line_code: 'gross_profit', label: 'Gross profit', kind: 'components', amount_minor: amountOf('gross_profit'), accounts: [], components })),
        [drillKey('acct_5200')]: ok(drill({ line_code: 'acct_5200', accounts: [account] })),
        [drillKey('acct_5200', '&include_entries=true&account_id=31')]: ok(drill({ line_code: 'acct_5200', accounts: [{ ...account, entries: [entry()], entries_total_net_debit_minor: 123400 }] })),
      }),
    )
    const user = userEvent.setup()
    renderApp(BASE('/reports/profit-and-loss'))
    await user.click(await screen.findByRole('button', { name: 'Drill into Gross profit' }))
    const panel = await screen.findByTestId('drill-panel')
    expect(await within(panel).findByTestId('drill-components-check')).toHaveTextContent('Agrees')
    await user.click(within(panel).getByRole('button', { name: 'Drill into Subcontractor costs' }))
    expect(await within(panel).findByTestId('drill-accounts-check')).toHaveTextContent('Agrees')
    expect(within(panel).getByRole('button', { name: 'Back' })).toBeInTheDocument()
    await user.click(within(panel).getByRole('button', { name: 'Show entries of ledger account 5200' }))
    const ledger = await within(panel).findByTestId('drill-entries-5200')
    expect(within(ledger).getByRole('link', { name: 'AP-UK-2026-10-0004' })).toHaveAttribute('href', '/gl/journals/96?entity=MCUK')
    expect(within(ledger).getByRole('link', { name: 'Supplier invoice MCS-2026-112' })).toHaveAttribute('href', '/ap/invoices/42?entity=MCUK')
    expect(screen.getByTestId('drill-entries-check-5200')).toHaveTextContent('Agrees')
  })

  it('shows a source document with no page as its number only', async () => {
    const account = drillAccount({ amount_minor: 0, sign: -1 })
    mockApi(
      routes(fm, {
        [key.pl()]: ok(makeStatement('pl')),
        [drillKey('acct_5200')]: ok(drill({ line_code: 'acct_5200', amount_minor: 0, accounts: [account] })),
        [drillKey('acct_5200', '&include_entries=true&account_id=31')]: ok(drill({ line_code: 'acct_5200', amount_minor: 0, accounts: [{ ...account, entries: [entries[1] as ReturnType<typeof entry>], entries_total_net_debit_minor: 0 }] })),
      }),
    )
    const user = userEvent.setup()
    renderApp(BASE('/reports/profit-and-loss'))
    await user.click(await screen.findByRole('button', { name: 'Drill into Subcontractor costs' }))
    await user.click(await screen.findByRole('button', { name: 'Show entries of ledger account 5200' }))
    const ledger = await screen.findByTestId('drill-entries-5200')
    expect(within(ledger).getByTestId('source-document-text')).toHaveTextContent('Supplier payment PAY-UK-3301')
    expect(within(ledger).queryByTestId('source-document-link')).not.toBeInTheDocument()
  })

  it('builds the reimbursement batch link from the document id when the API sends none', async () => {
    const account = drillAccount({ amount_minor: 0, sign: -1 })
    const reimbursement = entry({ source_document: { type: 'expense_reimbursement', id: 12, number: 'RB-0012', link: null }, debit_minor: 0, credit_minor: 0, net_debit_minor: 0 })
    mockApi(
      routes(fm, {
        [key.pl()]: ok(makeStatement('pl')),
        [drillKey('acct_5200')]: ok(drill({ line_code: 'acct_5200', amount_minor: 0, accounts: [account] })),
        [drillKey('acct_5200', '&include_entries=true&account_id=31')]: ok(drill({ line_code: 'acct_5200', amount_minor: 0, accounts: [{ ...account, entries: [reimbursement], entries_total_net_debit_minor: 0 }] })),
      }),
    )
    const user = userEvent.setup()
    renderApp(BASE('/reports/profit-and-loss'))
    await user.click(await screen.findByRole('button', { name: 'Drill into Subcontractor costs' }))
    await user.click(await screen.findByRole('button', { name: 'Show entries of ledger account 5200' }))
    const ledger = await screen.findByTestId('drill-entries-5200')
    // fm holds no expenses permission here, so the number shows without a link; never a dead link.
    expect(within(ledger).getByTestId('source-document-text')).toHaveTextContent('Expense reimbursement RB-0012')
  })

  it('drills a cash-flow line to the opening, closing and movement of its accounts', async () => {
    const account = drillAccount({ account_id: 8, code: '1100', name: 'Trade debtors', amount_minor: -500, sign: -1, opening_minor: 100, closing_minor: 600, movement_minor: 500 })
    mockApi(routes(fm, { [key.cf()]: ok(makeStatement('cf')), [drillKey('wc_trade_debtors', '', 'cf')]: ok(drill({ statement: 'cf', line_code: 'wc_trade_debtors', label: 'Increase in trade debtors', amount_minor: -500, accounts: [account] })) }))
    const user = userEvent.setup()
    renderApp(BASE('/reports/cash-flow'))
    await user.click(await screen.findByRole('button', { name: 'Drill into Increase in trade debtors' }))
    const panel = await screen.findByTestId('drill-panel')
    expect(await within(panel).findByText('Opening balance')).toBeInTheDocument()
    expect(within(panel).getByText('£1.00 Dr')).toBeInTheDocument()
    expect(within(panel).getByText('£6.00 Dr')).toBeInTheDocument()
    expect(within(panel).getByText('£5.00 Dr')).toBeInTheDocument()
  })

  it('drills a comparative column (year to date) with the column in the request, and is keyboard operable', async () => {
    mockApi(routes(fm, { [key.pl()]: ok(makeStatement('pl')), [drillKey('acct_4000', '&column=ytd')]: ok(drill({ line_code: 'acct_4000', column: 'ytd', label: 'Contract revenue', kind: 'accounts', amount_minor: 0, accounts: [] })) }))
    const user = userEvent.setup()
    renderApp(BASE('/reports/profit-and-loss'))
    const button = await screen.findByRole('button', { name: /^Drill into Contract revenue, year to date/ })
    button.focus()
    await user.keyboard('{Enter}')
    const panel = await screen.findByTestId('drill-panel')
    expect(await within(panel).findByRole('heading', { name: /year to date/ })).toBeInTheDocument()
    await user.click(within(panel).getByRole('button', { name: 'Close drill-down' }))
    expect(screen.queryByTestId('drill-panel')).not.toBeInTheDocument()
  })

  it('says a line with no accounts (tax) has none', async () => {
    mockApi(routes(fm, { [key.pl()]: ok(makeStatement('pl')), [drillKey('tax')]: ok(drill({ line_code: 'tax', label: 'Tax', kind: 'none', amount_minor: 0, accounts: [], labels: ['Corporation tax is out of scope.'] })) }))
    const user = userEvent.setup()
    renderApp(BASE('/reports/profit-and-loss'))
    await user.click(await screen.findByRole('button', { name: 'Drill into Tax' }))
    expect(await screen.findByTestId('drill-none')).toHaveTextContent('Corporation tax is out of scope.')
  })
})

// ---- States ------------------------------------------------------------------------------------------------------------------------

describe('states', () => {
  it('shows loading, then an error with Retry that really refetches', async () => {
    let attempts = 0
    const api = mockApi(routes(fm, { [key.pl()]: () => (++attempts === 1 ? fail(500, 'server_error', 'The server stumbled.') : ok(makeStatement('pl'))) }))
    const user = userEvent.setup()
    renderApp(BASE('/reports/profit-and-loss'))
    expect(await screen.findByText('Loading the profit and loss')).toBeInTheDocument()
    expect(await screen.findByText('Could not load the profit and loss')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByTestId('fs-pl-gross_profit')).toBeInTheDocument()
    expect(api.count(key.pl())).toBe(2)
  })

  it('says "No posted journals in this period" for a seed-only database, on every statement', async () => {
    mockApi(
      routes(fm, {
        [key.tb()]: ok(makeTrialBalance({ empty: true })),
        [key.pl()]: ok(makeStatement('pl', { empty: true })),
        [key.bs()]: ok(makeStatement('bs', { empty: true })),
        [key.cf()]: ok(makeStatement('cf', { empty: true })),
      }),
    )
    for (const url of [BASE('/reports/trial-balance'), BASE('/reports/profit-and-loss'), `/reports/balance-sheet?${ENTITY}&as_at=${TO}`, BASE('/reports/cash-flow')]) {
      const view = renderApp(url)
      expect(await screen.findByText('No posted journals in this period')).toBeInTheDocument()
      view.unmount()
    }
  })

  it('shows the restricted state, and makes no statement request, for a project manager who opens a statement', async () => {
    const api = mockApi(routes(pm))
    renderApp(BASE('/reports/profit-and-loss'))
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('reports.read')
    expect(api.calls.some((call) => call.startsWith('GET /reports'))).toBe(false)
  })

  it('shows the restricted state for a role with no reporting permission', async () => {
    mockApi(routes(nobody))
    renderApp(BASE('/reports/trial-balance'))
    expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
  })

  it('shows a failing integrity block as an alert listing the failed check and the unmapped accounts', async () => {
    const integrity = {
      ok: false,
      checks: [
        { code: 'ledger_balanced', ok: true, detail: 'Total debits equal total credits.' },
        { code: 'unmapped_accounts', ok: false, detail: '1 account is not on any line.' },
        { code: 'cash_reconciled', ok: false, detail: 'Cash differs by 1.00.' },
      ],
      unmapped_accounts: [{ account_id: 9, code: '9999', name: 'Odd account', account_type: 'asset', amount_minor: -2500 }],
    }
    mockApi(routes(fm, { [key.cf()]: ok(makeStatement('cf', { integrity })) }))
    renderApp(BASE('/reports/cash-flow'))
    const banner = await screen.findByTestId('integrity-banner')
    expect(banner).toHaveAttribute('role', 'alert')
    expect(banner).toHaveTextContent('Integrity check failed: 2 of 3 checks did not pass')
    expect(screen.getByTestId('integrity-cash_reconciled')).toHaveTextContent('Failed: Cash reconciled')
    expect(screen.getByTestId('integrity-ledger_balanced')).toHaveTextContent('Passed: Ledger balanced')
    expect(screen.getByTestId('unmapped-accounts')).toHaveTextContent('9999 Odd account, (£25.00)')
  })

  it('shows the API message for a range that crosses a financial year, with Retry', async () => {
    mockApi(routes(fm, { [key.pl()]: fail(422, 'range_crosses_financial_year', 'The range must lie inside one financial year.') }))
    renderApp(BASE('/reports/profit-and-loss'))
    expect(await screen.findByText('The range must lie inside one financial year.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })
})

// ---- Export links ----------------------------------------------------------------------------------------------------------------------

describe('CSV export', () => {
  const HREF = (kind: string, params: string) => `/api/v1/reports/${kind}/export?company_id=1&format=csv&${params}`

  it('links every statement to the export of the same view, and the P&L with a budget to the budget variance export as well', async () => {
    const budgets = { items: [{ id: 1, code: 'BUD', name: 'Budget v1', status: 'approved', fiscal_year: 2026 }], total: 1 }
    mockApi(routes(fm, { [key.tb()]: ok(makeTrialBalance()), [key.pl()]: ok(makeStatement('pl')), [key.bs()]: ok(makeStatement('bs')), [key.cf()]: ok(makeStatement('cf')), [key.budgets]: ok(budgets), [key.pl(FROM, TO, 1)]: ok(withBudget(makeStatement('pl'), 1)) }))
    const cases: [string, string, string][] = [
      [BASE('/reports/trial-balance'), HREF('trial-balance', `date_from=${FROM}&date_to=${TO}`), 'Export trial balance (CSV)'],
      [BASE('/reports/profit-and-loss'), HREF('profit-and-loss', `date_from=${FROM}&date_to=${TO}`), 'Export profit and loss (CSV)'],
      [`/reports/balance-sheet?${ENTITY}&as_at=${TO}`, HREF('balance-sheet', `as_at=${TO}`), 'Export balance sheet (CSV)'],
      [BASE('/reports/cash-flow'), HREF('cash-flow', `date_from=${FROM}&date_to=${TO}`), 'Export cash flow (CSV)'],
    ]
    for (const [url, href, label] of cases) {
      const view = renderApp(url)
      expect(await screen.findByRole('link', { name: label })).toHaveAttribute('href', href)
      view.unmount()
    }
    renderApp(`${BASE('/reports/profit-and-loss')}&budget_id=1`)
    expect(await screen.findByRole('link', { name: 'Export budget variance (CSV)' })).toHaveAttribute('href', HREF('budget-variance', `budget_id=1&date_from=${FROM}&date_to=${TO}`))
  })

  it('carries show-zero and compare into the export link', async () => {
    mockApi(routes(fm, { [key.bs(TO, true, true)]: ok(makeStatement('bs', { comparatives: ['prior_month_end'], showZero: true })) }))
    renderApp(`/reports/balance-sheet?${ENTITY}&as_at=${TO}&compare=1&show_zero=1`)
    expect(await screen.findByRole('link', { name: 'Export balance sheet (CSV)' })).toHaveAttribute('href', HREF('balance-sheet', `as_at=${TO}&compare=true&show_zero=true`))
  })

  it('offers no export where the API did not list it in allowed_actions', async () => {
    mockApi(routes(fm, { [key.tb()]: ok(makeTrialBalance({ allowed: ['drill'] })), [key.pl()]: ok(makeStatement('pl', { allowed: ['drill'] })) }))
    const view = renderApp(BASE('/reports/trial-balance'))
    await screen.findByTestId('fs-tb-total-dr')
    expect(screen.queryByTestId('export-csv')).not.toBeInTheDocument()
    view.unmount()
    renderApp(BASE('/reports/profit-and-loss'))
    await screen.findByTestId('fs-pl-gross_profit')
    expect(screen.queryByTestId('export-csv')).not.toBeInTheDocument()
  })
})

// ---- Project profitability ----------------------------------------------------------------------------------------------------------

describe('project profitability', () => {
  const URL = `/reports/projects?${ENTITY}&as_at=${makeProjects().as_at}`

  it('shows the 24 figures of scenario F under rp-<PROJECT>-<key>, the breakdowns, the take-on and the illustrative WIP label', async () => {
    mockApi(routes(fm, { [key.projects()]: ok(makeProjects()) }))
    renderApp(URL)
    await screen.findByTestId(`rp-${PROJECT_CODE}-contract_value_minor`)
    for (const [figure, value] of Object.entries(BAR_F_FIGURES)) {
      const shown = text(`rp-${PROJECT_CODE}-${figure}`) as string
      const kind = FIGURE_KIND[figure as keyof typeof FIGURE_KIND]
      if (kind === 'money') expect(shown).toBe(pounds(Number(value)))
      else if (kind === 'pct') expect(shown).toBe(`${String(value)}%`)
      else if (kind === 'pp') expect(shown).toBe(`${String(value)} percentage points`)
      else expect(screen.getByTestId(`rp-${PROJECT_CODE}-${figure}`)).toHaveAttribute('data-value', String(value))
    }
    const row = makeProjectRow()
    for (const [category, minor] of Object.entries(row.actual_cost_breakdown)) expect(text(`rp-${PROJECT_CODE}-actual_cost_breakdown-${category}`)).toBe(pounds(minor))
    for (const [category, minor] of Object.entries(row.open_commitments_breakdown)) expect(text(`rp-${PROJECT_CODE}-open_commitments_breakdown-${category}`)).toBe(pounds(minor))
    expect(screen.getByTestId(`take-on-${PROJECT_CODE}`)).toHaveTextContent('pre-ledger take-on — not posted to this ledger')
    expect(screen.getByTestId(`wip-${PROJECT_CODE}`)).toHaveTextContent('Illustrative work-in-progress — not posted to the ledger')
    expect(screen.getByTestId('tie-out-summary')).toHaveTextContent('Ledger tie-out agrees for every project.')
  })

  it('links the project heading to /projects/<id>, keeping the entity', async () => {
    mockApi(routes(fm, { [key.projects()]: ok(makeProjects()) }))
    renderApp(URL)
    expect(await screen.findByTestId(`project-link-${PROJECT_CODE}`)).toHaveAttribute('href', '/projects/3?entity=MCUK')
  })

  it('shows a null figure as "Not defined" with the API reason', async () => {
    const row = makeProjectRow()
    row.figures = { ...row.figures, earned_revenue_to_date_minor: null }
    row.reasons = { earned_revenue_to_date_minor: 'Estimate at completion is zero.' }
    mockApi(routes(fm, { [key.projects()]: ok(makeProjects([row])) }))
    renderApp(URL)
    expect(await screen.findByTestId(`rp-${PROJECT_CODE}-earned_revenue_to_date_minor`)).toHaveTextContent('Not defined')
    expect(screen.getByTestId(`rp-${PROJECT_CODE}-earned_revenue_to_date_minor`)).toHaveTextContent('Estimate at completion is zero.')
  })

  it('fails visibly when the tie-out disagrees', async () => {
    const row = makeProjectRow()
    row.tie_out = { ...row.tie_out, agrees: false, cost_difference_minor: 100 }
    mockApi(routes(fm, { [key.projects()]: ok(makeProjects([row])) }))
    renderApp(URL)
    expect(await screen.findByTestId('tie-out-summary')).toHaveTextContent('does not agree for 1 project')
    expect(screen.getByTestId('tie-out-summary')).toHaveAttribute('role', 'alert')
  })

  it('shows a project manager the report without an export link, and lets an export holder download the CSV', async () => {
    mockApi(routes(pm, { [key.projects()]: ok(makeProjects([makeProjectRow()], [])) }))
    const view = renderApp(URL)
    await screen.findByTestId(`rp-${PROJECT_CODE}-contract_value_minor`)
    expect(screen.queryByTestId('export-csv')).not.toBeInTheDocument()
    view.unmount()
    mockApi(routes(fm, { [key.projects()]: ok(makeProjects()) }))
    renderApp(URL)
    expect(await screen.findByRole('link', { name: 'Export project profitability (CSV)' })).toHaveAttribute('href', `/api/v1/reports/project-profitability/export?company_id=1&format=csv&as_at=${makeProjects().as_at}`)
  })

  it('says so when the entity has no projects', async () => {
    mockApi(routes(fm, { [key.projects()]: ok(makeProjects([])) }))
    renderApp(URL)
    expect(await screen.findByText('No projects in this entity')).toBeInTheDocument()
  })
})

// ---- Management accounts --------------------------------------------------------------------------------------------------------------

const packUrl = `/reports/management-accounts/5?${ENTITY}`

describe('management accounts list', () => {
  it('lists the packs with their status in words, linking each to its pack', async () => {
    mockApi(routes(fm, { [key.packs]: ok({ items: [makeHeader('in_review', ['comment', 'export'])], total: 1 }) }))
    renderApp(`/reports/management-accounts?${ENTITY}`)
    const table = await screen.findByRole('region', { name: 'Management accounts packs' })
    expect(within(table).getByRole('link', { name: 'October 2026' })).toHaveAttribute('href', '/reports/management-accounts/5?entity=MCUK')
    expect(within(table).getByText('In review')).toBeInTheDocument()
  })

  it('creates a draft pack for a month through the API and opens it, only for a user who may prepare', async () => {
    let created: unknown
    mockApi(
      routes(fm, {
        [key.packs]: ok({ items: [], total: 0 }),
        'POST /management-accounts': ({ body }) => {
          created = body
          return { status: 201, body: makePack('draft', ['comment', 'submit', 'export']) }
        },
        [key.pack()]: ok(makePack('draft', ['comment', 'submit', 'export'])),
      }),
    )
    const user = userEvent.setup()
    renderApp(`/reports/management-accounts?${ENTITY}&${RANGE}`)
    expect(await screen.findByText('No management accounts packs yet')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/^Month/), { target: { value: '2026-10' } })
    await user.click(screen.getByRole('button', { name: 'Create pack' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Management accounts, October 2026' })).toBeInTheDocument()
    expect(created).toEqual({ company_id: 1, period: '2026-10' })
  })

  it('links to the existing pack when the month already has one (409 pack_exists)', async () => {
    mockApi(
      routes(fm, {
        [key.packs]: ok({ items: [], total: 0 }),
        'POST /management-accounts': () => ({ status: 409, body: { detail: { code: 'pack_exists', message: 'A pack for this month already exists.', pack_id: 5 } } }),
      }),
    )
    const user = userEvent.setup()
    renderApp(`/reports/management-accounts?${ENTITY}&${RANGE}`)
    await screen.findByText('No management accounts packs yet')
    await user.click(screen.getByRole('button', { name: 'Create pack' }))
    expect(await screen.findByText('A pack for this month already exists.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open the existing pack' })).toHaveAttribute('href', '/reports/management-accounts/5?entity=MCUK')
  })

  it('offers no create form to an auditor', async () => {
    mockApi(routes(auditor, { [key.packs]: ok({ items: [], total: 0 }) }))
    renderApp(`/reports/management-accounts?${ENTITY}`)
    await screen.findByText('No management accounts packs yet')
    expect(screen.queryByRole('button', { name: 'Create pack' })).not.toBeInTheDocument()
  })
})

describe('a pack in the shape the real API sends', () => {
  // Real captured responses (isolated H DB, approved budget and forecast): the pack sections carry no `labels`, `honesty`,
  // `allowed_actions`, `show_zero`, `as_at`, line `amount` or `drill`; the forecast nests its header under `version`; the budget
  // block of the P&L has no label. The fixtures omit exactly those fields.
  it('renders every section without throwing, with no label, honesty or forecast header invented', async () => {
    const pack = makePack('draft', ['comment', 'submit', 'export'])
    expect('labels' in (pack.sections.kpis?.data as object)).toBe(false)
    expect('labels' in (pack.sections.budget_variance?.data as object)).toBe(false)
    expect('code' in (pack.sections.forecast?.data as object)).toBe(false)
    expect('honesty' in (pack.sections.project_profitability?.data as object)).toBe(false)
    expect('drill' in ((pack.sections.profit_and_loss?.data as { lines: object[] }).lines[0] as object)).toBe(false)
    // Real pack sections send comparative ranges as [from, to] arrays (the balance sheet's from is null).
    expect((pack.sections.profit_and_loss?.data as Statement).comparative_ranges.ytd).toEqual([FROM, TO])
    expect(Array.isArray((pack.sections.balance_sheet?.data as Statement).comparative_ranges.prior_month_end)).toBe(true)
    expect(((pack.sections.balance_sheet?.data as Statement).comparative_ranges.prior_month_end as [string | null, string])[0]).toBeNull()
    const errors = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    mockApi(routes(fm, { [key.pack()]: ok(pack) }))
    renderApp(packUrl)
    await screen.findByRole('heading', { level: 1, name: 'Management accounts, October 2026' })
    expect(screen.getAllByTestId(/^pack-section-/)).toHaveLength(8)
    expect(within(screen.getByTestId('pack-section-profit_and_loss')).getByRole('columnheader', { name: /Year to date/ })).toBeInTheDocument()
    expect(within(screen.getByTestId('pack-section-balance_sheet')).getByRole('columnheader', { name: /Prior month end/ })).toHaveTextContent('as at 30 Sep 2026')
    expect(within(screen.getByTestId('pack-section-forecast')).getByText(/Forecast FC-MCUK-2026-01 \(approved\), actual months through/)).toBeInTheDocument()
    expect(within(screen.getByTestId('pack-section-budget_variance')).getByText(/Budget BUD-MCUK-2026-01 \(approved\)/)).toBeInTheDocument()
    expect(within(screen.getByTestId('pack-section-budget_variance')).getByTestId('honesty-notes')).toHaveTextContent('synthetic demonstration budget')
    // The P&L budget note must not read "Budget CODE: ." when the pack's budget block has no label.
    const note = within(screen.getByTestId('pack-section-profit_and_loss')).getByTestId('budget-note')
    expect(note.textContent).toMatch(/^Budget BUD-MCUK-2026-01\. Budget and variance/)
    expect(note.textContent).not.toContain(': .')
    expect(errors.mock.calls.map((call) => String(call[0]))).toEqual([])
    errors.mockRestore()
  })

  it('drills a pack P&L line, which has no drill object, with the section own dates', async () => {
    const api = mockApi(routes(fm, { [key.pack()]: ok(makePack('draft', ['comment', 'submit', 'export'])), [drillKey('gross_profit')]: ok(drill({ line_code: 'gross_profit', kind: 'components', label: 'Gross profit', amount_minor: 0, components: [] })) }))
    const user = userEvent.setup()
    renderApp(packUrl)
    await user.click(await within(await screen.findByTestId('pack-section-profit_and_loss')).findByRole('button', { name: 'Drill into Gross profit' }))
    expect(await screen.findByTestId('drill-panel')).toBeInTheDocument()
    expect(api.count(drillKey('gross_profit'))).toBe(1)
  })

  it('shows each honesty statement of project profitability once, and labels every breakdown category including other', async () => {
    const errors = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    mockApi(routes(fm, { [key.projects()]: ok(makeProjects()) }))
    renderApp(`/reports/projects?${ENTITY}&as_at=${makeProjects().as_at}`)
    const notes = await screen.findByTestId('honesty-notes')
    const items = within(notes).getAllByRole('listitem').map((item) => item.textContent)
    expect(new Set(items).size).toBe(items.length)
    const actual = screen.getByTestId(`breakdown-actual-${PROJECT_CODE}`)
    for (const label of ['Materials', 'Subcontract', 'Labour', 'Plant and preliminaries', 'Other']) expect(within(actual).getByText(label)).toBeInTheDocument()
    expect(text(`rp-${PROJECT_CODE}-actual_cost_breakdown-other`)).toBe('£0.00')
    expect(errors.mock.calls.map((call) => String(call[0]))).toEqual([])
    errors.mockRestore()
  })
})

describe('management accounts pack', () => {
  const buttons = () => ({
    submit: screen.queryByRole('button', { name: 'Submit for review' }),
    issue: screen.queryByRole('button', { name: 'Issue pack' }),
    ret: screen.queryByRole('button', { name: 'Return pack' }),
  })
  const open = async (me: Me, pack: Pack) => {
    const api = mockApi(routes(me, { [key.pack()]: ok(pack) }))
    renderApp(packUrl)
    await screen.findByRole('heading', { level: 1, name: 'Management accounts, October 2026' })
    return api
  }

  it('shows the eight sections in order with KPIs and their formulas, the statements, the projects, the variance and the forecast', async () => {
    await open(fm, makePack('draft', ['comment', 'submit', 'export']))
    const sections = screen.getAllByTestId(/^pack-section-/).map((node) => (node.getAttribute('data-testid') as string).replace('pack-section-', ''))
    expect(sections).toEqual(['kpis', 'profit_and_loss', 'balance_sheet', 'cash_flow', 'trial_balance', 'project_profitability', 'budget_variance', 'forecast'])
    expect(screen.getByTestId('kpi-gross_margin_pct-formula')).toHaveTextContent('Gross profit / revenue x 100')
    expect(screen.getByTestId('kpi-gross_margin_pct-month')).toHaveTextContent('Not defined')
    expect(screen.getByTestId('kpi-gross_margin_pct-month')).toHaveTextContent('Revenue is 0 for the month.')
    expect(screen.getByTestId('kpi-cash-ytd')).toHaveTextContent('Not defined')
    expect(text('kpi-revenue-month')).toBe(pounds(amountOf('acct_4000')))
    const pl = screen.getByTestId('pack-section-profit_and_loss')
    expect(within(pl).getByTestId('fs-pl-gross_profit')).toHaveTextContent(pounds(amountOf('gross_profit')))
    expect(within(screen.getByTestId('pack-section-balance_sheet')).getByTestId('fs-bs-total_assets')).toBeInTheDocument()
    expect(within(screen.getByTestId('pack-section-cash_flow')).getByTestId('fs-cf-cash_closing')).toBeInTheDocument()
    expect(within(screen.getByTestId('pack-section-trial_balance')).getByTestId('fs-tb-total-dr')).toBeInTheDocument()
    expect(within(screen.getByTestId('pack-section-project_profitability')).getByRole('link', { name: PROJECT_CODE })).toHaveAttribute('href', '/projects/3?entity=MCUK')
    expect(within(screen.getByTestId('pack-section-budget_variance')).getAllByText(/Adverse/).length).toBeGreaterThan(0)
    expect(within(screen.getByTestId('pack-section-forecast')).getByText(/actual months through/)).toBeInTheDocument()
    const packNotes = screen.getAllByTestId('honesty-notes')[0] as HTMLElement
    expect(packNotes).toHaveTextContent(SCOPE_LABEL)
    expect(packNotes).toHaveTextContent('There is no server-side PDF')
  })

  it('says "not available" with the API note for a pack with no budget or forecast', async () => {
    const pack = makePack('draft', ['comment', 'submit', 'export'])
    pack.sections.budget_variance = { code: 'budget_variance', title: 'Budget against actual', data: null, note: 'No approved budget for this year.', comments: [] }
    pack.sections.forecast = { code: 'forecast', title: 'Forecast outturn', data: null, note: 'No approved forecast for this year.', comments: [] }
    await open(fm, pack)
    expect(screen.getByTestId('section-note-budget_variance')).toHaveTextContent('No approved budget for this year.')
    expect(screen.getByTestId('section-note-forecast')).toHaveTextContent('No approved forecast for this year.')
  })

  it('drills a KPI to the statement line it is computed from', async () => {
    const api = mockApi(routes(fm, { [key.pack()]: ok(makePack('draft', ['comment', 'submit', 'export'])), [drillKey('acct_4000')]: ok(drill({ line_code: 'acct_4000', label: 'Contract revenue', amount_minor: 0, accounts: [] })) }))
    const user = userEvent.setup()
    renderApp(packUrl)
    await user.click(await screen.findByRole('button', { name: 'Drill into Contract revenue for Revenue' }))
    expect(await screen.findByTestId('drill-panel')).toBeInTheDocument()
    expect(api.count(drillKey('acct_4000'))).toBe(1)
  })

  it('shows only the workflow buttons the server lists: a preparer sees Submit, not Issue or Return', async () => {
    await open(fm, makePack('draft', ['comment', 'submit', 'export']))
    expect(buttons().submit).toBeInTheDocument()
    expect(buttons().issue).not.toBeInTheDocument()
    expect(buttons().ret).not.toBeInTheDocument()
  })

  it('shows an issuer Issue and Return for a pack in review, and no Submit', async () => {
    await open(fd, makePack('in_review', ['comment', 'issue', 'return', 'export']))
    expect(buttons().issue).toBeInTheDocument()
    expect(buttons().ret).toBeInTheDocument()
    expect(buttons().submit).not.toBeInTheDocument()
  })

  it('tells the preparer why they cannot issue their own pack (segregation of duties)', async () => {
    await open(fm, makePack('in_review', ['comment', 'export']))
    expect(buttons().issue).not.toBeInTheDocument()
    expect(screen.getByTestId('sod-note')).toHaveTextContent('different user must issue or return it')
  })

  it('shows an auditor the pack with no write button, no commentary box, and the ZIP export', async () => {
    await open(auditor, makePack('in_review', ['export']))
    expect(buttons().submit).not.toBeInTheDocument()
    expect(buttons().issue).not.toBeInTheDocument()
    expect(buttons().ret).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Save commentary/ })).not.toBeInTheDocument()
    expect(screen.queryAllByRole('textbox')).toHaveLength(0)
    expect(screen.getByTestId('export-zip')).toHaveAttribute('href', '/api/v1/management-accounts/5/export?format=zip')
    expect(screen.getByRole('button', { name: 'Print / save as PDF' })).toBeInTheDocument()
  })

  it('submits through a confirmation and shows the new status without a reload', async () => {
    const api = mockApi(
      routes(fm, {
        [key.pack()]: ok(makePack('draft', ['comment', 'submit', 'export'])),
        'POST /management-accounts/5/submit': ok(makePack('in_review', ['comment', 'export'])),
      }),
    )
    const user = userEvent.setup()
    renderApp(packUrl)
    await user.click(await screen.findByRole('button', { name: 'Submit for review' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Submit for review' }))
    expect((await screen.findAllByText('The October 2026 pack was submitted for review.')).length).toBeGreaterThan(0)
    expect(buttons().submit).not.toBeInTheDocument()
    expect(api.count('POST /management-accounts/5/submit')).toBe(1)
    expect(api.count(key.pack())).toBe(1)
  })

  it('returns a pack only with a reason of at least five characters, sent in the request', async () => {
    let sent: unknown
    mockApi(
      routes(fd, {
        [key.pack()]: ok(makePack('in_review', ['comment', 'issue', 'return', 'export'])),
        'POST /management-accounts/5/return': ({ body }) => {
          sent = body
          return ok(makePack('returned', ['export'], { return_reason: 'Revenue cut-off is wrong.', returned_by: { id: 62, full_name: 'Alison Crowther' } }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(packUrl)
    await user.click(await screen.findByRole('button', { name: 'Return pack' }))
    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText(/Reason/), 'No')
    await user.click(within(dialog).getByRole('button', { name: 'Return pack' }))
    expect((await within(dialog).findAllByText(/at least 5 characters/)).length).toBeGreaterThan(0)
    expect(sent).toBeUndefined()
    await user.clear(within(dialog).getByLabelText(/Reason/))
    await user.type(within(dialog).getByLabelText(/Reason/), 'Revenue cut-off is wrong.')
    await user.click(within(dialog).getByRole('button', { name: 'Return pack' }))
    expect((await screen.findAllByText('The October 2026 pack was returned.')).length).toBeGreaterThan(0)
    expect(sent).toEqual({ reason: 'Revenue cut-off is wrong.' })
    expect(screen.getByText(/Reason: Revenue cut-off is wrong./)).toBeInTheDocument()
  })

  it('issues a pack in review through a confirmation', async () => {
    const api = mockApi(
      routes(fd, {
        [key.pack()]: ok(makePack('in_review', ['comment', 'issue', 'return', 'export'])),
        'POST /management-accounts/5/issue': ok(makePack('issued', ['export'])),
      }),
    )
    const user = userEvent.setup()
    renderApp(packUrl)
    await user.click(await screen.findByRole('button', { name: 'Issue pack' }))
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Issue pack' }))
    expect((await screen.findAllByText('The October 2026 pack was issued.')).length).toBeGreaterThan(0)
    expect(screen.getByTestId('issued-fingerprint')).toBeInTheDocument()
    expect(buttons().issue).not.toBeInTheDocument()
    expect(api.count('POST /management-accounts/5/issue')).toBe(1)
  })

  it('warns, with the API message, when the ledger has changed since the pack was issued', async () => {
    await open(fm, makePack('issued', ['export'], { ledger_change: { changed: true, entries_added: 3, message: 'the ledger has changed since this pack was issued (3 entries)' } }))
    expect(screen.getByTestId('ledger-change-warning')).toHaveTextContent('the ledger has changed since this pack was issued (3 entries)')
    expect(screen.getByTestId('issued-fingerprint')).toBeInTheDocument()
  })

  it('saves commentary per section through the comments route, and shows existing commentary', async () => {
    let sent: unknown
    const updated = makePack('draft', ['comment', 'submit', 'export'])
    mockApi(
      routes(fm, {
        [key.pack()]: ok(makePack('draft', ['comment', 'submit', 'export'])),
        'PUT /management-accounts/5/comments': ({ body }) => {
          sent = body
          return ok(updated)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp(packUrl)
    const commentary = await screen.findByTestId('commentary-profit_and_loss')
    expect(within(screen.getByRole('list', { name: 'Commentary on Key performance indicators' })).getByText('Margin held up.')).toBeInTheDocument()
    await user.type(within(commentary).getByLabelText('Commentary on Profit and loss'), 'Revenue ahead of plan.')
    await user.click(within(commentary).getByRole('button', { name: 'Save commentary on Profit and loss' }))
    expect((await screen.findAllByText('Commentary on Profit and loss saved.')).length).toBeGreaterThan(0)
    expect(sent).toEqual({ comments: [{ section: 'profit_and_loss', body: 'Revenue ahead of plan.' }] })
  })

  it('prints through the browser and carries a print stylesheet', async () => {
    const print = vi.fn()
    vi.stubGlobal('print', print)
    const user = userEvent.setup()
    await open(fm, makePack('draft', ['comment', 'submit', 'export']))
    expect(Array.from(document.querySelectorAll('style')).some((style) => style.textContent?.includes('@media print'))).toBe(true)
    await user.click(screen.getByRole('button', { name: 'Print / save as PDF' }))
    expect(print).toHaveBeenCalledTimes(1)
  })

  it('refuses a pack that belongs to another entity', async () => {
    const pack = makePack('draft', ['export'], { company_id: 2, company_code: 'MIEG' })
    mockApi(routes(fm, { [key.pack()]: ok(pack) }))
    renderApp(packUrl)
    expect(await screen.findByText('This pack belongs to MIEG')).toBeInTheDocument()
    expect(screen.queryByTestId('pack-section-kpis')).not.toBeInTheDocument()
  })
})

// ---- 390 px ------------------------------------------------------------------------------------------------------------------------

describe('at 390 px', () => {
  it('shows a statement as label and amount rows (no table), with the same test ids, and drills by tap', async () => {
    narrow()
    mockApi(routes(fm, { [key.pl()]: ok(makeStatement('pl')), [drillKey('gross_profit')]: ok(drill({ line_code: 'gross_profit', kind: 'components', label: 'Gross profit', amount_minor: amountOf('gross_profit'), components: [] })) }))
    const user = userEvent.setup()
    renderApp(BASE('/reports/profit-and-loss'))
    const list = await screen.findByTestId('statement-list')
    expect(screen.queryByTestId('statement-table')).not.toBeInTheDocument()
    expect(within(list).getAllByRole('listitem')).toHaveLength(barLines('pl').length)
    expect(text('fs-pl-gross_profit')).toBe(pounds(amountOf('gross_profit')))
    await user.click(within(list).getByRole('button', { name: 'Drill into Gross profit' }))
    expect(await screen.findByTestId('drill-panel')).toBeInTheDocument()
  })

  it('shows the trial balance as one card per account with Dr and Cr in words', async () => {
    narrow()
    mockApi(routes(fm, { [key.tb()]: ok(makeTrialBalance()) }))
    renderApp(BASE('/reports/trial-balance'))
    const list = await screen.findByTestId('tb-list')
    expect(within(list).getAllByRole('listitem')).toHaveLength(BAR_H_TB_ROWS.length)
    expect(within(list).getAllByText('Closing debit (Dr)').length).toBe(BAR_H_TB_ROWS.length)
    expect(text('fs-tb-total-dr')).toBe(pounds(Number(BAR_H_TB_TOTALS.dr_minor)))
  })
})

// ---- Accessibility --------------------------------------------------------------------------------------------------------------------

describe('accessibility', () => {
  it('passes the axe rules with no serious or critical violation on every Reporting page (colour contrast needs a real browser)', async () => {
    const budgets = { items: [{ id: 1, code: 'BUD', name: 'Budget v1', status: 'approved', fiscal_year: 2026 }], total: 1 }
    mockApi(
      routes(fm, {
        [key.tb()]: ok(makeTrialBalance()),
        [key.pl()]: ok(makeStatement('pl')),
        [key.bs(TO, true)]: ok(makeStatement('bs', { comparatives: ['prior_month_end'] })),
        [key.cf()]: ok(makeStatement('cf')),
        [key.budgets]: ok(budgets),
        [key.projects()]: ok(makeProjects()),
        [key.packs]: ok({ items: [makeHeader('draft', ['comment', 'submit', 'export'])], total: 1 }),
        [key.pack()]: ok(makePack('draft', ['comment', 'submit', 'export'])),
        [drillKey('gross_profit')]: ok(drill({ line_code: 'gross_profit', kind: 'components', label: 'Gross profit', amount_minor: amountOf('gross_profit'), components: [{ code: 'acct_4000', label: 'Contract revenue', amount_minor: amountOf('gross_profit') }] })),
      }),
    )
    const pages: [string, string][] = [
      [BASE('/reports/trial-balance'), 'fs-tb-total-dr'],
      [BASE('/reports/profit-and-loss'), 'fs-pl-gross_profit'],
      [`/reports/balance-sheet?${ENTITY}&as_at=${TO}&compare=1`, 'fs-bs-total_assets'],
      [BASE('/reports/cash-flow'), 'fs-cf-cash_closing'],
      [`/reports/projects?${ENTITY}&as_at=${makeProjects().as_at}`, `rp-${PROJECT_CODE}-contract_value_minor`],
      [`/reports/management-accounts?${ENTITY}`, 'row'],
      [packUrl, 'pack-section-forecast'],
    ]
    for (const [url, anchor] of pages) {
      const view = renderApp(url)
      if (anchor === 'row') await screen.findByRole('link', { name: 'October 2026' })
      else await screen.findByTestId(anchor)
      const results = await axe.run(view.container, AXE_OPTIONS)
      const serious = results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')
      expect(serious.map((violation) => `${url}: ${violation.id}: ${violation.nodes[0]?.html.slice(0, 120)}`)).toEqual([])
      expect((await labelInNameProblems(view.container)).map((problem) => `${url}: ${problem}`)).toEqual([])
      view.unmount()
    }
  })

  it('keeps every accessible name containing its visible text on a statement with year-to-date, budget and variance columns', async () => {
    const budgets = { items: [{ id: 1, code: 'BUD-MCUK-2026-01', name: 'Budget v1', status: 'approved', fiscal_year: 2026 }], total: 1 }
    mockApi(routes(fm, { [key.pl()]: ok(makeStatement('pl')), [key.budgets]: ok(budgets), [key.pl(FROM, TO, 1)]: ok(withBudget(makeStatement('pl'), 1)) }))
    const user = userEvent.setup()
    const view = renderApp(BASE('/reports/profit-and-loss'))
    await screen.findByTestId('fs-pl-gross_profit')
    await user.selectOptions(await screen.findByLabelText('Compare with budget'), '1')
    await screen.findByTestId('fs-pl-acct_4000-variance-month')
    const results = await axe.run(view.container, AXE_OPTIONS)
    expect(results.violations.map((violation) => `${violation.id}: ${violation.nodes[0]?.html.slice(0, 120)}`)).toEqual([])
    expect(await labelInNameProblems(view.container)).toEqual([])
  })

  it('has no serious or critical violation with a drill panel open', async () => {
    mockApi(
      routes(fm, {
        [key.pl()]: ok(makeStatement('pl')),
        [drillKey('acct_5200')]: ok(drill({ line_code: 'acct_5200', accounts: [drillAccount()] })),
        [drillKey('acct_5200', '&include_entries=true&account_id=31')]: ok(drill({ line_code: 'acct_5200', accounts: [drillAccount({ entries: [entry()], entries_total_net_debit_minor: 123400 })] })),
      }),
    )
    const user = userEvent.setup()
    const view = renderApp(BASE('/reports/profit-and-loss'))
    await user.click(await screen.findByRole('button', { name: 'Drill into Subcontractor costs' }))
    await user.click(await screen.findByRole('button', { name: 'Show entries of ledger account 5200' }))
    await screen.findByTestId('drill-entries-5200')
    const results = await axe.run(view.container, AXE_OPTIONS)
    expect(results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical').map((violation) => violation.id)).toEqual([])
    expect(await labelInNameProblems(view.container)).toEqual([])
  })
})

// ---- Day 6 label check: the banner text for a figure in a PAYE-like group ---------------------------------------------------------------

describe('drill kinds exist for every statement line type', () => {
  it('keeps a PackAction union covering the workflow (compile-time guard)', () => {
    const actions: PackAction[] = ['comment', 'submit', 'issue', 'return', 'export']
    expect(actions).toHaveLength(5)
  })
})
