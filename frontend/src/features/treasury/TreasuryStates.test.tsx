import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { page } from '../../test/apFixtures'
import { defaultRoutes, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import { approver, contractSummary, felixRef, fxTransaction, intercompany, readOnly, revaluation } from './treasuryFixtures'
import { TransactionAmount } from './treasuryUi'

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), ...extra }
}

describe('narrow layout', () => {
  it('lets the transaction amount and rate wrap before the rate, keeping each part in one piece', () => {
    render(<TransactionAmount amount="0.00 EUR (revaluation)" rate="0.6150" />)
    const cell = screen.getByTestId('txn-cell')
    expect(cell).not.toHaveClass('whitespace-nowrap')
    expect(cell.textContent).toBe('0.00 EUR (revaluation) @ 0.6150')
    expect(within(cell).getByText('0.00 EUR (revaluation)')).toHaveClass('whitespace-nowrap')
    expect(within(cell).getByText('@ 0.6150')).toHaveClass('whitespace-nowrap')
  })

  it('shows journal lines as cards below 768 px with a wrappable transaction cell', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }))
    mockApi(routes(readOnly, { 'GET /fx-revaluations/5': ok(revaluation) }))
    renderApp('/treasury/revaluations/5?entity=MCUK')
    const lines = await screen.findByRole('list', { name: 'Revaluation journal lines' })
    const cells = within(lines).getAllByTestId('txn-cell')
    expect(cells.length).toBeGreaterThan(0)
    for (const cell of cells) expect(cell).not.toHaveClass('whitespace-nowrap')
    expect(within(lines).getAllByTestId('list-card')).toHaveLength(4)
  })
})

describe('contracts pager', () => {
  it('pages the list with limit and offset', async () => {
    const many = Array.from({ length: 25 }, (_, index) => ({ ...contractSummary, id: 100 + index, contract_number: `CT-UK-2025-${String(index + 1).padStart(3, '0')}` }))
    const api = mockApi(
      routes(readOnly, {
        'GET /contracts?company_id=1&limit=25&offset=0': ok(page(many, 30)),
        'GET /contracts?company_id=1&limit=25&offset=25': ok(page([{ ...contractSummary, id: 200, contract_number: 'CT-UK-2025-026' }], 30)),
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/contracts?entity=MCUK')
    expect(await screen.findByTestId('pager-summary')).toHaveTextContent('Showing 1 to 25 of 30')
    await user.click(screen.getByRole('button', { name: 'Next page' }))
    expect(await screen.findByRole('link', { name: 'CT-UK-2025-026' })).toBeInTheDocument()
    expect(api.calls).toContain('GET /contracts?company_id=1&limit=25&offset=25')
  })
})

describe('FX transaction states', () => {
  it('rejects with a reason', async () => {
    let body: unknown
    mockApi(
      routes(approver, {
        'GET /fx-transactions/8': ok(fxTransaction),
        'POST /fx-transactions/8/reject': ({ body: sent }) => {
          body = sent
          return ok({ ...fxTransaction, status: 'rejected' })
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/transactions/8?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog', { name: 'Reject FX transaction FXT-UK-2026-0900?' })
    await user.click(within(dialog).getByRole('button', { name: 'Reject transaction' }))
    expect((await within(dialog).findAllByText('Enter the reason.')).length).toBeGreaterThan(0)
    expect(body).toBeUndefined()
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Wrong account')
    await user.click(within(dialog).getByRole('button', { name: 'Reject transaction' }))
    await waitFor(() => expect(body).toEqual({ reason: 'Wrong account' }))
  })

  it('shows a posted transaction with who approved it and when it posted, and no actions', async () => {
    mockApi(
      routes(approver, {
        'GET /fx-transactions/8': ok({ ...fxTransaction, status: 'posted', allowed_actions: [], journal: { id: 91, journal_number: 'FX-UK-2026-01-0002' }, approved_by: felixRef, approved_at: '2026-01-16T09:30:00Z', posted_at: '2026-01-16T09:30:05Z' }),
      }),
    )
    renderApp('/treasury/transactions/8?entity=MCUK')
    expect(await screen.findByText('Posted', { selector: 'dt' })).toBeInTheDocument()
    expect(screen.getByText(/Felix Brandt, 16 Jan 2026/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'FX-UK-2026-01-0002' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  })

  it('shows a rejected transaction with who, when and why', async () => {
    mockApi(routes(readOnly, { 'GET /fx-transactions/8': ok({ ...fxTransaction, status: 'rejected', allowed_actions: [], rejected_by: felixRef, rejected_at: '2026-01-16T10:00:00Z', rejection_reason: 'Wrong account' }) }))
    renderApp('/treasury/transactions/8?entity=MCUK')
    expect(await screen.findByRole('heading', { name: 'Rejected by Felix Brandt' })).toBeInTheDocument()
    expect(screen.getByText('Wrong account')).toBeInTheDocument()
    expect(screen.getByText(/16 Jan 2026/)).toBeInTheDocument()
  })
})

describe('intercompany states', () => {
  it('rejects with a reason', async () => {
    let body: unknown
    mockApi(
      routes(approver, {
        'GET /intercompany-transactions/3': ok(intercompany),
        'POST /intercompany-transactions/3/reject': ({ body: sent }) => {
          body = sent
          return ok({ ...intercompany, status: 'rejected' })
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/treasury/intercompany/3?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog', { name: 'Reject intercompany transfer IC-2026-0900?' })
    await user.click(within(dialog).getByRole('button', { name: 'Reject transfer' }))
    expect((await within(dialog).findAllByText('Enter the reason.')).length).toBeGreaterThan(0)
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Not agreed')
    await user.click(within(dialog).getByRole('button', { name: 'Reject transfer' }))
    await waitFor(() => expect(body).toEqual({ reason: 'Not agreed' }))
  })

  it('shows a posted transfer with both journals linked and when it posted', async () => {
    const side = (s: typeof intercompany.from_side, id: number) => ({ ...s, journal: { id, journal_number: `IC-J-${id}` } })
    mockApi(
      routes(approver, {
        'GET /intercompany-transactions/3': ok({
          ...intercompany,
          status: 'posted',
          allowed_actions: [],
          from_side: side(intercompany.from_side, 1),
          to_side: side(intercompany.to_side, 2),
          approved_by: felixRef,
          approved_at: '2026-01-21T09:00:00Z',
          posted_at: '2026-01-21T09:00:03Z',
          agreement: { receivable_1300_minor: 250_000, payable_2300_minor: 250_000, difference_minor: 0, agrees: true },
        }),
      }),
    )
    renderApp('/treasury/intercompany/3?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'IC-J-1' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'IC-J-2' })).toBeInTheDocument()
    expect(screen.getByText('Posted', { selector: 'dt' })).toBeInTheDocument()
    expect(screen.getByTestId('agreement-IC-2026-0900')).toHaveTextContent('Agrees')
  })

  it('shows a rejected transfer with who, when and why', async () => {
    mockApi(routes(readOnly, { 'GET /intercompany-transactions/3': ok({ ...intercompany, status: 'rejected', allowed_actions: [], rejected_by: felixRef, rejected_at: '2026-01-21T10:00:00Z', rejection_reason: 'Not agreed' }) }))
    renderApp('/treasury/intercompany/3?entity=MCUK')
    expect(await screen.findByRole('heading', { name: 'Rejected by Felix Brandt' })).toBeInTheDocument()
    expect(screen.getByText('Not agreed')).toBeInTheDocument()
    expect(screen.getByText(/21 Jan 2026/)).toBeInTheDocument()
  })
})
