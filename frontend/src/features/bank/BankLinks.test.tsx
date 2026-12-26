import { screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { approvalItem } from '../../test/apFixtures'
import { companies } from '../../test/fixtures'
import { accounts, approver, makeJournal, makeLine } from '../../test/glFixtures'
import { defaultRoutes, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { Journal } from '../../types/gl'
import { approvalActionLabel, approvalPath, countsByType } from '../approvals/approvalsCommon'
import { harriet, richard } from './bankFixtures'

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), ...extra }
}

const PERIOD = companies[0]?.current_period?.id ?? 0

describe('approvals: Day 4 kinds', () => {
  const items = [
    approvalItem({ type: 'bank_adjustment', id: 7, number: 'REC-UK-2026-0001', counterparty: 'BA-UK-GBP-01', currency_code: 'GBP', amount_minor: 7000 }),
    approvalItem({ type: 'reconciliation_signoff', id: 7, number: 'REC-UK-2026-0001', counterparty: 'BA-UK-GBP-01', currency_code: 'GBP', amount_minor: 0, action: 'sign_off' }),
    approvalItem({ type: 'suspense_clearance', id: 31, number: 'BT-1004', counterparty: 'BA-UK-GBP-01', currency_code: 'GBP', amount_minor: 240000 }),
    approvalItem({ type: 'opening_balance_journal', id: 12, number: 'OB-UK-2026-09-0001', counterparty: 'Opening balances', currency_code: 'GBP', amount_minor: 500000000 }),
    approvalItem({ type: 'bsr_review', id: 3, number: 'BSR 1300 Nov 2026', counterparty: '1300 Prepayments', currency_code: 'GBP', amount_minor: 0, action: 'review', period_id: PERIOD }),
  ]

  it('lists the new kinds and links each to its page, keeping the entity', async () => {
    mockApi(routes(richard, { 'GET /approvals?company_id=1': ok({ company_id: 1, total: items.length, items }) }))
    renderApp('/approvals?entity=MCUK')
    expect(await screen.findByTestId('approvals-total')).toHaveTextContent('5 items waiting for your decision in MCUK.')

    const adjustments = screen.getByRole('table', { name: /Bank adjustment journals awaiting/ })
    expect(within(adjustments).getByRole('link', { name: 'REC-UK-2026-0001' })).toHaveAttribute('href', '/bank/reconciliations/7?entity=MCUK')
    const signoffs = screen.getByRole('table', { name: /Reconciliation sign-offs awaiting/ })
    expect(within(signoffs).getByRole('link', { name: 'REC-UK-2026-0001' })).toHaveAttribute('href', '/bank/reconciliations/7?entity=MCUK')
    expect(signoffs).toHaveTextContent('Sign off')
    const suspense = screen.getByRole('table', { name: /Suspense clearances awaiting/ })
    expect(within(suspense).getByRole('link', { name: 'BT-1004' })).toHaveAttribute('href', '/bank/suspense?entity=MCUK&status=pending_clearance')
    const opening = screen.getByRole('table', { name: /Opening balance journals awaiting/ })
    expect(within(opening).getByRole('link', { name: 'OB-UK-2026-09-0001' })).toHaveAttribute('href', '/gl/journals/12?entity=MCUK')
    const reviews = screen.getByRole('table', { name: /Balance sheet reconciliation reviews awaiting/ })
    expect(within(reviews).getByRole('link', { name: 'BSR 1300 Nov 2026' })).toHaveAttribute('href', `/bank/balance-sheet?entity=MCUK&period=${PERIOD}`)
    expect(reviews).toHaveTextContent('Review')
    expect(screen.queryByText(/page not built yet/)).not.toBeInTheDocument()
  })

  it('counts and labels them without disturbing the existing kinds', () => {
    expect(countsByType(items).map((entry) => entry.type)).toEqual(['bank_adjustment', 'reconciliation_signoff', 'suspense_clearance', 'opening_balance_journal', 'bsr_review'])
    expect(approvalPath({ type: 'supplier_invoice', id: 3 })).toBe('/ap/invoices/3')
    expect(approvalActionLabel({ action: 'release' })).toBe('Release')
    expect(approvalActionLabel({ action: 'approve' })).toBe('Approve')
    expect(approvalActionLabel({ action: 'sign_off' })).toBe('Sign off')
  })
})

describe('General Ledger: Day 4 sources and bank_ref', () => {
  const glRoutes = (extra: Record<string, Handler>) => routes(approver, { 'GET /accounts': ok(accounts), ...extra })

  it('labels the new journal sources on the journal list and detail', async () => {
    const list = ['opening_balance', 'bank_charges', 'bank_suspense', 'suspense_clearance'].map((source, index) => {
      const journal = makeJournal(index + 1, 'posted', [], 10000000, { source })
      const { lines: _lines, allowed_actions: _actions, ...summary } = journal
      void _lines
      void _actions
      return summary
    })
    mockApi(glRoutes({ 'GET /journals?company_id=1': ok(list) }))
    const view = renderApp('/gl/journals?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'MCUK journals' })
    for (const label of ['Opening balance', 'Bank charges', 'Bank suspense', 'Suspense clearance']) {
      expect(within(table).getByText(label)).toBeInTheDocument()
    }
    view.unmount()

    mockApi(glRoutes({ 'GET /journals/3': ok(makeJournal(3, 'posted', [], 10000000, { source: 'bank_suspense', source_reference: 'REC-UK-2026-0001' })) }))
    renderApp('/gl/journals/3?entity=MCUK')
    expect(await screen.findByTestId('journal-source')).toHaveTextContent('Bank suspense: REC-UK-2026-0001')
  })

  it('shows a bank_ref column on journal lines', async () => {
    const journal: Journal = makeJournal(4, 'posted', [], 10000000, {
      source: 'bank_charges',
      lines: [{ ...makeLine(1, '6500', 'Bank charges', 'Dr', 10000000), bank_ref: 'BT-1006' }, { ...makeLine(2, '1010', 'Bank - GBP operating account', 'Cr', 10000000), bank_ref: 'BT-1006' }],
    })
    mockApi(glRoutes({ 'GET /journals/4': ok(journal) }))
    renderApp('/gl/journals/4?entity=MCUK')
    const table = await screen.findByRole('table', { name: /Lines of/ })
    expect(within(table).getByRole('columnheader', { name: 'Bank ref' })).toBeInTheDocument()
    expect(within(table).getAllByText('BT-1006')).toHaveLength(2)
  })

  it('shows bank_ref on the account ledger', async () => {
    mockApi(
      glRoutes({
        'GET /ledger?company_id=1&account_code=5100': ok({
          company_id: 1,
          currency_code: 'GBP',
          account: accounts[3],
          date_from: null,
          date_to: null,
          opening_balance_minor: 0,
          entries: [
            { id: 1, gl_date: '2026-10-26', journal_id: 1, journal_number: 'MJ-UK-2026-10-0001', line_number: 1, description: null, project_code: null, counterparty_code: null, reference: 'PAY-UK-3310', bank_ref: 'BT-1005', debit_minor: 0, credit_minor: 10875000, running_balance_minor: -10875000 },
          ],
          total_debit_minor: 0,
          total_credit_minor: 10875000,
          closing_balance_minor: -10875000,
        }),
      }),
    )
    renderApp('/gl/ledger?entity=MCUK&account=5100')
    const table = await screen.findByRole('table', { name: /entry for account 5100/ })
    expect(within(table).getByRole('columnheader', { name: 'Bank ref' })).toBeInTheDocument()
    expect(within(table).getByText('BT-1005')).toBeInTheDocument()
  })
})

describe('navigation', () => {
  it('makes Banking and Reconciliation a live destination that opens the bank accounts', async () => {
    mockApi(routes(harriet))
    renderApp('/?entity=MCUK')
    const nav = (await screen.findAllByRole('navigation', { name: 'Main navigation' }))[0] as HTMLElement
    await waitFor(() => expect(within(nav).getByRole('link', { name: 'Banking and Reconciliation' })).toHaveAttribute('href', '/bank/accounts?entity=MCUK'))
  })
})
