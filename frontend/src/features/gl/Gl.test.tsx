import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { costCentres, makePeriods } from '../../test/fixtures'
import { accounts, approver, groupGl, makeJournal, noGl, preparer, projects, trialBalance } from '../../test/glFixtures'
import { defaultRoutes, ok, mockApi, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { Journal } from '../../types/gl'

function glRoutes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return {
    ...defaultRoutes(me),
    'GET /accounts': ok(accounts),
    'GET /accounts?include_inactive=true': ok(accounts),
    'GET /projects?company_id=1': ok(projects),
    'GET /companies/1/cost-centres': ok(costCentres),
    'GET /financial-periods?company_id=1': ok([...makePeriods(1, 2025), ...makePeriods(1, 2026)]),
    ...extra,
  }
}

const rejectedReason = 'Debits 100,000.00 do not equal credits 99,999.00: difference 1.00 (debits exceed credits).'

async function fillJournal(user: ReturnType<typeof userEvent.setup>, credit: string) {
  await screen.findByLabelText('Line 1 account')
  fireEvent.change(screen.getByLabelText('GL date'), { target: { value: '2026-11-10' } })
  await user.selectOptions(screen.getByLabelText('Journal type'), 'accrual')
  fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Accrue structural steel under GRN-UK-2026-0877' } })
  await user.selectOptions(screen.getByLabelText('Line 1 account'), '5100')
  fireEvent.change(screen.getByLabelText('Line 1 debit'), { target: { value: '100,000.00' } })
  await user.selectOptions(screen.getByLabelText('Line 1 project'), 'BTH')
  fireEvent.change(screen.getByLabelText('Line 1 reference'), { target: { value: 'GRN-UK-2026-0877' } })
  await user.selectOptions(screen.getByLabelText('Line 2 account'), '2160')
  fireEvent.change(screen.getByLabelText('Line 2 credit'), { target: { value: credit } })
  fireEvent.change(screen.getByLabelText('Line 2 reference'), { target: { value: 'GRN-UK-2026-0877' } })
}

describe('General Ledger shell', () => {
  it('shows an honest choose-an-entity prompt in the group view, without requesting any figures', async () => {
    const server = mockApi(glRoutes(groupGl))
    renderApp('/gl/journals?entity=GROUP')

    expect(await screen.findByRole('heading', { level: 2, name: 'Choose an entity' })).toBeInTheDocument()
    const link = screen.getByRole('link', { name: /MCUK - Marrenby UK/ })
    expect(link).toHaveAttribute('href', '/gl/journals?entity=MCUK')
    expect(screen.getByRole('link', { name: /MIEG/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /MPME/ })).toBeInTheDocument()
    expect(server.calls.filter((call) => call.includes('/journals') || call.includes('/trial-balance'))).toEqual([])
  })

  it('redirects /gl to the journals list and shows the four sub-sections', async () => {
    mockApi(glRoutes(preparer, { 'GET /journals?company_id=1': ok([]) }))
    renderApp('/gl?entity=MCUK')

    expect(await screen.findByRole('heading', { level: 1, name: 'Journals' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/gl/journals?entity=MCUK'))
    const nav = screen.getByRole('navigation', { name: 'General Ledger sections' })
    expect(within(nav).getAllByRole('link').map((item) => item.textContent)).toEqual([
      'Journals',
      'Chart of accounts',
      'Ledger',
      'Trial balance',
    ])
    expect(await screen.findByText('No journals in MCUK yet')).toBeInTheDocument()
  })

  it('shows the restricted state, and fires no data request, for a user without GL permissions', async () => {
    const server = mockApi(glRoutes(noGl))
    renderApp('/gl/accounts?entity=MCUK')

    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('Access to the chart of accounts is restricted')
    expect(server.calls.some((call) => call.includes('/accounts'))).toBe(false)
  })
})

describe('journals list', () => {
  const list = [
    makeJournal(1, 'posted', ['reverse'], 10000000, { journal_number: 'MJ-UK-2026-11-0001', display_number: 'MJ-UK-2026-11-0001' }),
    makeJournal(2, 'rejected', [], 9999900),
    makeJournal(3, 'draft', ['edit', 'submit']),
  ]

  it('lists journals with status text and filters by status', async () => {
    mockApi(glRoutes(preparer, { 'GET /journals?company_id=1': ok(list) }))
    const user = userEvent.setup()
    renderApp('/gl/journals?entity=MCUK')

    const table = await screen.findByRole('table', { name: /MCUK journals/ })
    expect(within(table).getAllByRole('row')).toHaveLength(4)
    expect(within(table).getByText('Posted')).toBeInTheDocument()
    expect(within(table).getByText('Rejected')).toBeInTheDocument()
    expect(within(table).getByRole('link', { name: 'Draft D-3' })).toHaveAttribute('href', '/gl/journals/3?entity=MCUK')

    await user.selectOptions(screen.getByLabelText('Status'), 'rejected')
    const filtered = screen.getByRole('table', { name: /MCUK journals/ })
    expect(within(filtered).getAllByRole('row')).toHaveLength(2)
    expect(within(filtered).getByText('£99,999.00')).toBeInTheDocument()
    expect(screen.getByTestId('journal-count')).toHaveTextContent('Showing 1 journal with status Rejected of 3.')
  })

  it('offers New journal only to a caller with gl.journals.prepare', async () => {
    mockApi(glRoutes(preparer, { 'GET /journals?company_id=1': ok(list) }))
    const { unmount } = renderApp('/gl/journals?entity=MCUK')
    expect(await screen.findByRole('link', { name: 'New journal' })).toHaveAttribute('href', '/gl/journals/new?entity=MCUK')
    unmount()

    mockApi(glRoutes(approver, { 'GET /journals?company_id=1': ok(list) }))
    renderApp('/gl/journals?entity=MCUK')
    await screen.findByRole('table', { name: /MCUK journals/ })
    expect(screen.queryByRole('link', { name: 'New journal' })).not.toBeInTheDocument()
  })

  it('shows an error with a working retry', async () => {
    let attempt = 0
    mockApi(
      glRoutes(preparer, {
        'GET /journals?company_id=1': () => (++attempt === 1 ? { status: 500, body: {} } : ok(list)),
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals?entity=MCUK')

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load journals')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('table', { name: /MCUK journals/ })).toBeInTheDocument()
  })
})

describe('journal entry form', () => {
  it('shows live totals, Balanced and the exact out-of-balance text', async () => {
    mockApi(glRoutes(preparer))
    const user = userEvent.setup()
    renderApp('/gl/journals/new?entity=MCUK')

    await screen.findByLabelText('Line 1 account')
    await user.type(screen.getByLabelText('Line 1 debit'), '100,000.00')
    await user.type(screen.getByLabelText('Line 2 credit'), '99999')
    expect(screen.getByTestId('total-debit')).toHaveTextContent('£100,000.00')
    expect(screen.getByTestId('total-credit')).toHaveTextContent('£99,999.00')
    expect(screen.getByTestId('balance-status')).toHaveTextContent('Out of balance by £1.00 — debits exceed credits')

    await user.clear(screen.getByLabelText('Line 2 credit'))
    await user.type(screen.getByLabelText('Line 2 credit'), '100000.01')
    expect(screen.getByTestId('balance-status')).toHaveTextContent('Out of balance by £0.01 — credits exceed debits')

    await user.clear(screen.getByLabelText('Line 2 credit'))
    await user.type(screen.getByLabelText('Line 2 credit'), '100,000')
    expect(screen.getByTestId('balance-status')).toHaveTextContent(/^Balanced$/)
  })

  it('shows the period name and status of the chosen GL date', async () => {
    mockApi(glRoutes(preparer))
    renderApp('/gl/journals/new?entity=MCUK')
    await screen.findByLabelText('Line 1 account')
    fireEvent.change(screen.getByLabelText('GL date'), { target: { value: '2026-11-10' } })
    expect(screen.getByTestId('period-note')).toHaveTextContent('Nov 2026')
    expect(screen.getByTestId('period-note')).toHaveTextContent('Open')
    fireEvent.change(screen.getByLabelText('GL date'), { target: { value: '2026-09-10' } })
    expect(screen.getByTestId('period-note')).toHaveTextContent('Closed')
  })

  it('requires a counterparty for control accounts and summarises errors without calling the API', async () => {
    const server = mockApi(glRoutes(preparer))
    const user = userEvent.setup()
    renderApp('/gl/journals/new?entity=MCUK')

    await screen.findByLabelText('Line 1 account')
    expect(screen.queryByLabelText(/Line 1 counterparty/)).not.toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('Line 1 account'), '2100')
    expect(screen.getByLabelText(/Line 1 counterparty \(supplier code, required\)/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('GL date'), { target: { value: '2026-11-10' } })
    await user.type(screen.getByLabelText('Description'), 'Supplier accrual')
    await user.type(screen.getByLabelText('Line 1 credit'), '10')
    await user.selectOptions(screen.getByLabelText('Line 2 account'), '5100')
    await user.type(screen.getByLabelText('Line 2 debit'), '10')
    await user.click(screen.getByRole('button', { name: 'Submit for approval' }))

    const summary = await screen.findByRole('alert')
    expect(within(summary).getByRole('link', { name: /Line 1 counterparty: A supplier code is required/ })).toBeInTheDocument()
    expect(screen.getByLabelText(/Line 1 counterparty/)).toHaveAttribute('aria-invalid', 'true')
    expect(server.calls.some((call) => call.startsWith('POST'))).toBe(false)

    await user.type(screen.getByLabelText(/Line 1 counterparty/), 'SUP-0001')
    expect(screen.queryByText(/supplier code is required/)).not.toBeInTheDocument()
  })

  it('adds and removes lines from the keyboard', async () => {
    mockApi(glRoutes(preparer))
    const user = userEvent.setup()
    renderApp('/gl/journals/new?entity=MCUK')
    await screen.findByLabelText('Line 1 account')

    expect(screen.getByRole('button', { name: 'Remove line 1' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Add line' }))
    expect(screen.getByLabelText('Line 3 account')).toHaveFocus()
    await user.click(screen.getByRole('button', { name: 'Remove line 3' }))
    expect(screen.queryByLabelText('Line 3 account')).not.toBeInTheDocument()
  })

  it('creates the draft, submits it, and moves to the journal on success', async () => {
    let created: unknown
    const draft = makeJournal(1, 'draft', ['edit', 'submit'])
    const pending = makeJournal(1, 'pending_approval', [], 10000000, { journal_number: 'MJ-UK-2026-11-0001', display_number: 'MJ-UK-2026-11-0001' })
    const server = mockApi(
      glRoutes(preparer, {
        'POST /journals': ({ body }) => {
          created = body
          return { status: 201, body: draft }
        },
        'POST /journals/1/submit': ok(pending),
        'GET /journals/1': ok(pending),
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/new?entity=MCUK')
    await fillJournal(user, '100,000.00')
    expect(screen.getByTestId('balance-status')).toHaveTextContent(/^Balanced$/)
    await user.click(screen.getByRole('button', { name: 'Submit for approval' }))

    expect(await screen.findByTestId('journal-number')).toHaveTextContent('MJ-UK-2026-11-0001')
    expect(screen.getByText('Journal MJ-UK-2026-11-0001 submitted for approval.', { selector: 'p' })).toBeInTheDocument()
    expect(created).toEqual({
      company_id: 1,
      journal_type: 'accrual',
      gl_date: '2026-11-10',
      description: 'Accrue structural steel under GRN-UK-2026-0877',
      lines: [
        { account_code: '5100', side: 'Dr', amount_minor: 10000000, project_code: 'BTH', reference: 'GRN-UK-2026-0877' },
        { account_code: '2160', side: 'Cr', amount_minor: 10000000, reference: 'GRN-UK-2026-0877' },
      ],
    })
    expect(server.calls).toContain('POST /journals/1/submit')
  })

  it('shows the server rejection of an out-of-balance journal: reasons, the £1.00 difference, and the rejected journal', async () => {
    const rejected = makeJournal(2, 'rejected', [], 9999900, {
      rejection_source: 'validation',
      rejection_reasons: [{ code: 'unbalanced', message: rejectedReason }],
    })
    mockApi(
      glRoutes(preparer, {
        'POST /journals': { status: 201, body: makeJournal(2, 'draft', ['edit', 'submit'], 9999900) },
        'POST /journals/2/submit': {
          status: 422,
          body: {
            detail: {
              code: 'journal_rejected',
              message: 'The journal failed validation and was rejected.',
              reasons: [{ code: 'unbalanced', message: rejectedReason }],
              imbalance_minor: 100,
              journal: rejected,
            },
          },
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/new?entity=MCUK')
    await fillJournal(user, '99,999.00')
    expect(screen.getByTestId('balance-status')).toHaveTextContent('Out of balance by £1.00 — debits exceed credits')
    // Out of balance does not block Submit: the server records the rejection.
    await user.click(screen.getByRole('button', { name: 'Submit for approval' }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Journal MJ-UK-2026-11-0002 was rejected')
    expect(within(alert).getByTestId('imbalance')).toHaveTextContent('Difference: £1.00 — debits exceed credits')
    expect(within(alert).getByText(rejectedReason)).toBeInTheDocument()
    expect(within(alert).getByText('unbalanced')).toBeInTheDocument()
    const lines = screen.getByRole('table', { name: 'Lines of MJ-UK-2026-11-0002' })
    expect(within(lines).getAllByText('£99,999.00')).toHaveLength(2)
    expect(screen.getByRole('link', { name: /View rejected journal MJ-UK-2026-11-0002/ })).toHaveAttribute('href', '/gl/journals/2?entity=MCUK')
    await waitFor(() => expect(screen.getByTestId('live-region')).toHaveTextContent(/rejected/i))
  })
})

describe('journal detail', () => {
  const pending = (extra: Partial<Journal> = {}) =>
    makeJournal(5, 'pending_approval', ['approve', 'reject'], 10000000, { journal_number: 'MJ-UK-2026-11-0005', display_number: 'MJ-UK-2026-11-0005', ...extra })

  it('renders only the actions listed in allowed_actions', async () => {
    mockApi(glRoutes(approver, { 'GET /journals/5': ok(pending()) }))
    renderApp('/gl/journals/5?entity=MCUK')

    await screen.findByTestId('journal-number')
    const actions = screen.getByRole('region', { name: 'Actions' })
    expect(within(actions).getAllByRole('button').map((button) => button.textContent)).toEqual(['Approve', 'Reject'])
    expect(within(actions).queryByRole('link', { name: /Edit draft/ })).not.toBeInTheDocument()
    expect(screen.getByText('Awaiting approval')).toBeInTheDocument()
  })

  it('renders edit and submit for a draft, reverse for a posted journal, nothing for a read-only caller', async () => {
    mockApi(glRoutes(preparer, { 'GET /journals/5': ok(makeJournal(5, 'draft', ['edit', 'submit'])) }))
    const first = renderApp('/gl/journals/5?entity=MCUK')
    const draftActions = await screen.findByRole('region', { name: 'Actions' })
    expect(within(draftActions).getByRole('link', { name: 'Edit draft' })).toHaveAttribute('href', '/gl/journals/5/edit?entity=MCUK')
    expect(within(draftActions).getAllByRole('button').map((button) => button.textContent)).toEqual(['Submit for approval'])
    first.unmount()

    mockApi(glRoutes(preparer, { 'GET /journals/5': ok(makeJournal(5, 'posted', ['reverse'], 10000000, { journal_number: 'MJ-UK-2026-11-0005', display_number: 'MJ-UK-2026-11-0005', reversed_by: { id: 6, journal_number: 'MJ-UK-2026-11-0006', status: 'pending_approval' } })) }))
    const second = renderApp('/gl/journals/5?entity=MCUK')
    const postedActions = await screen.findByRole('region', { name: 'Actions' })
    expect(within(postedActions).getAllByRole('button').map((button) => button.textContent)).toEqual(['Reverse'])
    expect(within(postedActions).getByRole('link', { name: /View trial balance as at 10 Nov 2026/ })).toHaveAttribute(
      'href',
      '/gl/trial-balance?entity=MCUK&as_at=2026-11-10',
    )
    expect(screen.getByRole('link', { name: 'MJ-UK-2026-11-0006' })).toHaveAttribute('href', '/gl/journals/6?entity=MCUK')
    second.unmount()

    mockApi(glRoutes(preparer, { 'GET /journals/5': ok(makeJournal(5, 'posted', [])) }))
    renderApp('/gl/journals/5?entity=MCUK')
    const none = await screen.findByRole('region', { name: 'Actions' })
    expect(within(none).queryAllByRole('button')).toHaveLength(0)
    expect(within(none).getByText(/No actions are available/)).toBeInTheDocument()
  })

  it('explains segregation of duties to the preparer', async () => {
    mockApi(glRoutes(preparer, { 'GET /journals/5': ok(pending({ allowed_actions: [] })) }))
    renderApp('/gl/journals/5?entity=MCUK')
    expect(await screen.findByText('You prepared this journal; another approver must approve it.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  })

  it('confirms before approving, closes on Escape, then approves, refreshes and announces', async () => {
    let state: Journal = pending()
    const server = mockApi(
      glRoutes(approver, {
        'GET /journals/5': () => ok(state),
        'POST /journals/5/approve': () => {
          state = makeJournal(5, 'approved', ['post'], 10000000, { journal_number: 'MJ-UK-2026-11-0005', display_number: 'MJ-UK-2026-11-0005' })
          return ok(state)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/5?entity=MCUK')

    const approve = await screen.findByRole('button', { name: 'Approve' })
    await user.click(approve)
    const dialog = screen.getByRole('dialog', { name: 'Approve MJ-UK-2026-11-0005?' })
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(within(dialog).getByRole('button', { name: 'Approve' })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(approve).toHaveFocus()
    expect(server.calls).not.toContain('POST /journals/5/approve')

    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve' }))
    expect(await screen.findByRole('button', { name: 'Post to ledger' })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('live-region')).toHaveTextContent('Journal MJ-UK-2026-11-0005 approved.'))
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  })

  it('traps focus inside the dialog', async () => {
    mockApi(glRoutes(approver, { 'GET /journals/5': ok(pending()) }))
    const user = userEvent.setup()
    renderApp('/gl/journals/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog', { name: /Reject/ })
    expect(within(dialog).getByLabelText('Reason')).toHaveFocus()
    await user.tab({ shift: true })
    expect(within(dialog).getByRole('button', { name: 'Close dialog' })).toHaveFocus()
    await user.tab({ shift: true })
    expect(within(dialog).getByRole('button', { name: 'Reject journal' })).toHaveFocus()
    await user.tab()
    expect(within(dialog).getByRole('button', { name: 'Close dialog' })).toHaveFocus()
  })

  it('asks for a reason when rejecting and sends it', async () => {
    let sent: unknown
    mockApi(
      glRoutes(approver, {
        'GET /journals/5': ok(pending()),
        'POST /journals/5/reject': ({ body }) => {
          sent = body
          return ok(makeJournal(5, 'rejected', [], 10000000, { rejection_source: 'approver', rejection_reasons: [{ code: 'approver_rejected', message: 'Wrong project' }] }))
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reject journal' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Give a reason')
    expect(sent).toBeUndefined()
    await user.type(within(dialog).getByLabelText('Reason'), 'Wrong project')
    await user.click(within(dialog).getByRole('button', { name: 'Reject journal' }))
    await waitFor(() => expect(sent).toEqual({ reason: 'Wrong project' }))
  })

  it('asks for a GL date (defaulting to the original) and a reason when reversing', async () => {
    let sent: unknown
    mockApi(
      glRoutes(preparer, {
        'GET /journals/5': ok(makeJournal(5, 'posted', ['reverse'], 10000000, { journal_number: 'MJ-UK-2026-11-0005', display_number: 'MJ-UK-2026-11-0005' })),
        'POST /journals/5/reverse': ({ body }) => {
          sent = body
          return { status: 201, body: makeJournal(6, 'pending_approval', [], 10000000, { journal_number: 'MJ-UK-2026-11-0006', display_number: 'MJ-UK-2026-11-0006' }) }
        },
        'GET /journals/6': ok(makeJournal(6, 'pending_approval', [], 10000000, { journal_number: 'MJ-UK-2026-11-0006', display_number: 'MJ-UK-2026-11-0006' })),
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reverse' }))
    const dialog = screen.getByRole('dialog', { name: 'Reverse MJ-UK-2026-11-0005?' })
    expect(within(dialog).getByLabelText('Reversal GL date')).toHaveValue('2026-11-10')
    await user.type(within(dialog).getByLabelText('Reason'), 'Posted in error')
    await user.click(within(dialog).getByRole('button', { name: 'Create reversal' }))
    expect(await screen.findByText('MJ-UK-2026-11-0006', { selector: 'h2' })).toBeInTheDocument()
    expect(sent).toEqual({ gl_date: '2026-11-10', reason: 'Posted in error' })
  })

  it('shows the rejection reasons and the difference on a rejected journal', async () => {
    mockApi(
      glRoutes(preparer, {
        'GET /journals/2': ok(
          makeJournal(2, 'rejected', [], 9999900, { rejection_source: 'validation', rejection_reasons: [{ code: 'unbalanced', message: rejectedReason }] }),
        ),
      }),
    )
    renderApp('/gl/journals/2?entity=MCUK')
    expect(await screen.findByText('Rejected by validation')).toBeInTheDocument()
    expect(screen.getByTestId('imbalance')).toHaveTextContent('Difference: £1.00 — debits exceed credits')
    expect(screen.getByText(rejectedReason)).toBeInTheDocument()
  })
})

describe('trial balance, ledger and chart of accounts', () => {
  it('renders rows, totals, the balanced statement and links to the ledger', async () => {
    const server = mockApi(glRoutes(approver, { 'GET /trial-balance?company_id=1': ok(trialBalance) }))
    renderApp('/gl/trial-balance?entity=MCUK')

    const table = await screen.findByRole('table', { name: /MCUK trial balance as at 16 Nov 2026/ })
    const rows = within(table).getAllByRole('row')
    expect(rows).toHaveLength(4)
    expect(rows[1]).toHaveTextContent('5100')
    expect(rows[1]).toHaveTextContent('£100,000.00')
    expect(rows[2]).toHaveTextContent('2160')
    const totals = screen.getByTestId('tb-totals')
    expect(within(totals).getAllByText('£100,000.00')).toHaveLength(2)
    expect(screen.getByTestId('tb-balance')).toHaveTextContent('Debits equal credits')
    expect(within(table).getByRole('link', { name: '5100, open ledger' })).toHaveAttribute(
      'href',
      '/gl/ledger?entity=MCUK&account=5100&to=2026-11-16',
    )
    expect(screen.getByLabelText('As at')).toHaveValue('2026-11-16')
    expect(server.unmatched).toEqual([])
  })

  it('states the difference in text when the trial balance does not balance, and requests zero balances on demand', async () => {
    const unbalanced = { ...trialBalance, total_credit_minor: 9999900, is_balanced: false }
    const server = mockApi(
      glRoutes(approver, {
        'GET /trial-balance?company_id=1': ok(unbalanced),
        'GET /trial-balance?company_id=1&include_zero=true': ok(trialBalance),
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/trial-balance?entity=MCUK')
    expect(await screen.findByTestId('tb-balance')).toHaveTextContent('difference £1.00 — debits exceed credits')
    await user.click(screen.getByLabelText('Include zero-balance accounts'))
    await waitFor(() => expect(server.calls).toContain('GET /trial-balance?company_id=1&include_zero=true'))
    expect(await screen.findByText('Debits equal credits')).toBeInTheDocument()
  })

  it('shows an empty trial balance honestly', async () => {
    mockApi(glRoutes(approver, { 'GET /trial-balance?company_id=1': ok({ ...trialBalance, rows: [], total_debit_minor: 0, total_credit_minor: 0 }) }))
    renderApp('/gl/trial-balance?entity=MCUK')
    expect(await screen.findByText(/No balances in MCUK/)).toBeInTheDocument()
  })

  it('shows the ledger of an account with opening, running and closing balances and journal links', async () => {
    mockApi(
      glRoutes(approver, {
        'GET /ledger?company_id=1&account_code=5100&date_to=2026-11-16': ok({
          company_id: 1,
          currency_code: 'GBP',
          account: accounts[3],
          date_from: null,
          date_to: '2026-11-16',
          opening_balance_minor: 0,
          entries: [
            { id: 1, gl_date: '2026-11-10', journal_id: 1, journal_number: 'MJ-UK-2026-11-0001', line_number: 1, description: null, project_code: 'BTH', counterparty_code: null, reference: 'GRN-UK-2026-0877', debit_minor: 10000000, credit_minor: 0, running_balance_minor: 10000000 },
          ],
          total_debit_minor: 10000000,
          total_credit_minor: 0,
          closing_balance_minor: 10000000,
        }),
      }),
    )
    renderApp('/gl/ledger?entity=MCUK&account=5100&to=2026-11-16')
    const table = await screen.findByRole('table', { name: /entry for account 5100/ })
    expect(within(table).getByRole('link', { name: 'MJ-UK-2026-11-0001' })).toHaveAttribute('href', '/gl/journals/1?entity=MCUK')
    expect(within(table).getAllByText('£100,000.00 Dr').length).toBeGreaterThanOrEqual(2)
    expect(screen.getByText('Opening balance').nextElementSibling).toHaveTextContent('£0.00')
  })

  it('lists the chart of accounts and filters it', async () => {
    mockApi(glRoutes(approver))
    const user = userEvent.setup()
    renderApp('/gl/accounts?entity=MCUK')
    const table = await screen.findByRole('region', { name: 'Chart of accounts' })
    expect(within(table).getAllByRole('row')).toHaveLength(5)
    expect(within(table).getByText('Supplier control')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Search accounts'), 'materials')
    expect(within(screen.getByRole('region', { name: 'Chart of accounts' })).getAllByRole('row')).toHaveLength(2)
    await user.clear(screen.getByLabelText('Search accounts'))
    await user.selectOptions(screen.getByLabelText('Account type'), 'liability')
    expect(within(screen.getByRole('region', { name: 'Chart of accounts' })).getAllByRole('row')).toHaveLength(3)
  })
})
