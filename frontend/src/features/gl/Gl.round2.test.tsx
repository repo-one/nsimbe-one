import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { makePeriods } from '../../test/fixtures'
import { accounts, approver, groupPreparer, makeJournal, preparer, projects, trialBalance } from '../../test/glFixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { Journal } from '../../types/gl'

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return {
    ...defaultRoutes(me),
    'GET /accounts': ok(accounts),
    'GET /projects?company_id=1': ok(projects),
    'GET /projects?company_id=2': ok([]),
    'GET /companies/1/cost-centres': ok([]),
    'GET /companies/2/cost-centres': ok([]),
    'GET /financial-periods?company_id=1': ok(makePeriods(1, 2026)),
    'GET /financial-periods?company_id=2': ok(makePeriods(2, 2026)),
    ...extra,
  }
}

const named = { journal_number: 'MJ-UK-2026-11-0005', display_number: 'MJ-UK-2026-11-0005' }
const eur = (id: number, status: Parameters<typeof makeJournal>[1], allowed: Parameters<typeof makeJournal>[2]): Journal =>
  // A journal in the EUR functional currency has EUR lines too (rate 1.0000), so it shows no foreign-currency column.
  makeJournal(id, status, allowed, 10000000, {
    company_id: 2,
    currency_code: 'EUR',
    lines: makeJournal(id, status, allowed).lines.map((line) => ({ ...line, currency_code: 'EUR' })),
  })

describe('journal belongs to another entity', () => {
  it('detail: shows an honest state, offers no actions and no amounts', async () => {
    mockApi(routes(groupPreparer, { 'GET /journals/5': ok(makeJournal(5, 'pending_approval', ['approve', 'reject'], 10000000, named)) }))
    renderApp('/gl/journals/5?entity=MIEG')

    const state = await screen.findByTestId('wrong-entity')
    expect(state).toHaveTextContent('This journal belongs to MCUK')
    expect(within(state).getByRole('link', { name: 'Switch to MCUK to open this journal' })).toHaveAttribute('href', '/gl/journals/5?entity=MCUK')
    expect(within(state).getByRole('link', { name: 'Back to MIEG journals' })).toHaveAttribute('href', '/gl/journals?entity=MIEG')
    expect(screen.queryByRole('region', { name: 'Actions' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
    expect(screen.queryByText(/100,000\.00/)).not.toBeInTheDocument()
  })

  it('edit: shows the same state and never renders the form', async () => {
    mockApi(routes(groupPreparer, { 'GET /journals/5': ok(makeJournal(5, 'draft', ['edit', 'submit'])) }))
    renderApp('/gl/journals/5/edit?entity=MIEG')
    expect(await screen.findByTestId('wrong-entity')).toHaveTextContent('This journal belongs to MCUK')
    expect(screen.queryByLabelText('Line 1 account')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save draft' })).not.toBeInTheDocument()
  })
})

describe('amounts use the response currency', () => {
  it('formats a journal detail with the journal currency', async () => {
    mockApi(routes(groupPreparer, { 'GET /journals/8': ok(eur(8, 'pending_approval', [])) }))
    renderApp('/gl/journals/8?entity=MIEG')
    const lines = await screen.findByRole('table', { name: /Lines of/ })
    expect(within(lines).getAllByText('€100,000.00').length).toBeGreaterThanOrEqual(2)
    expect(screen.queryByText(/£/)).not.toBeInTheDocument()
  })

  it('formats list rows and the trial balance with the currency of the response', async () => {
    mockApi(
      routes(groupPreparer, {
        'GET /journals?company_id=2': ok([eur(8, 'posted', [])]),
        'GET /trial-balance?company_id=2': ok({ ...trialBalance, company_id: 2, currency_code: 'EUR' }),
      }),
    )
    const first = renderApp('/gl/journals?entity=MIEG')
    const table = await screen.findByRole('table', { name: /MIEG journals/ })
    expect(within(table).getAllByText('€100,000.00')).toHaveLength(2)
    first.unmount()
    renderApp('/gl/trial-balance?entity=MIEG')
    expect(await screen.findByTestId('tb-totals')).toHaveTextContent('€100,000.00')
  })

  it('edits an existing draft with PUT, using the journal company and currency', async () => {
    let sent: { company_id?: number; description?: string } = {}
    const draft = eur(8, 'draft', ['edit', 'submit'])
    mockApi(
      routes(groupPreparer, {
        'GET /journals/8': ok(draft),
        'PUT /journals/8': ({ body }) => {
          sent = body as typeof sent
          return ok(draft)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/8/edit?entity=MIEG')
    await screen.findByLabelText('Line 1 account')
    expect(screen.getByTestId('total-debit')).toHaveTextContent('€100,000.00')
    expect(screen.getByLabelText('Line 1 debit')).toHaveValue('100000.00')
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Changed description' } })
    await user.click(screen.getByRole('button', { name: 'Save draft' }))
    await waitFor(() => expect(sent.company_id).toBe(2))
    expect(sent.description).toBe('Changed description')
    expect(await screen.findByTestId('journal-number')).toBeInTheDocument()
  })
})

describe('journal form keyboard and field errors', () => {
  it('Enter in a text field does not submit (or save) anything', async () => {
    const server = mockApi(routes(preparer))
    const user = userEvent.setup()
    renderApp('/gl/journals/new?entity=MCUK')
    await screen.findByLabelText('Line 1 account')
    await user.type(screen.getByLabelText('Description'), 'Accrual{Enter}')
    await user.type(screen.getByLabelText('Line 1 debit'), '5{Enter}')
    expect(server.calls.some((call) => call.startsWith('POST') || call.startsWith('PUT'))).toBe(false)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('gives the credit field its own error, described by its own id', async () => {
    mockApi(routes(preparer))
    const user = userEvent.setup()
    renderApp('/gl/journals/new?entity=MCUK')
    await screen.findByLabelText('Line 1 account')
    fireEvent.change(screen.getByLabelText('GL date'), { target: { value: '2026-11-10' } })
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Test' } })
    await user.selectOptions(screen.getByLabelText('Line 1 account'), '5100')
    fireEvent.change(screen.getByLabelText('Line 1 debit'), { target: { value: '10' } })
    await user.selectOptions(screen.getByLabelText('Line 2 account'), '2160')
    fireEvent.change(screen.getByLabelText('Line 2 credit'), { target: { value: '10.123' } })
    await user.click(screen.getByRole('button', { name: 'Submit for approval' }))

    const credit = await screen.findByLabelText('Line 2 credit')
    const describedBy = credit.getAttribute('aria-describedby')
    expect(describedBy).toMatch(/-credit-error$/)
    expect(document.getElementById(describedBy as string)).toHaveTextContent('at most 2 decimal')
    expect(screen.getByLabelText('Line 2 debit')).not.toHaveAttribute('aria-describedby')
    expect(screen.getByLabelText('Line 2 debit')).not.toHaveAttribute('aria-invalid')
  })
})

describe('journal actions: results and failures', () => {
  const pending = makeJournal(5, 'pending_approval', ['approve', 'reject'], 10000000, named)
  const approved = makeJournal(5, 'approved', ['post'], 10000000, { ...named, approved_by: { id: 32, full_name: 'Richard Ashworth', job_title: 'FC' } })

  it('moves focus to the status line after a successful action; a confirm-only dialog starts on its primary action', async () => {
    let state: Journal = pending
    mockApi(
      routes(approver, {
        'GET /journals/5': () => ok(state),
        'POST /journals/5/approve': () => {
          state = approved
          return ok(approved)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByRole('button', { name: 'Approve' })).toHaveFocus()
    await user.click(within(dialog).getByRole('button', { name: 'Approve' }))
    await screen.findByRole('button', { name: 'Post to ledger' })
    await waitFor(() => expect(document.activeElement).toHaveAttribute('role', 'status'))
    expect(document.activeElement).toHaveTextContent('Journal MJ-UK-2026-11-0005 approved.')
  })

  it('posts, and offers the trial balance link afterwards', async () => {
    let state: Journal = approved
    mockApi(
      routes(approver, {
        'GET /journals/5': () => ok(state),
        'POST /journals/5/post': () => {
          state = makeJournal(5, 'posted', [], 10000000, { ...named, posted_by: { id: 32, full_name: 'Richard Ashworth', job_title: 'FC' } })
          return ok(state)
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Post to ledger' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Post to ledger' }))
    expect(await screen.findByRole('link', { name: /View trial balance as at 10 Nov 2026/ })).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('live-region')).toHaveTextContent('Journal MJ-UK-2026-11-0005 posted to the ledger.'))
  })

  it('shows the 409 period_not_open message in the dialog and leaves the journal as it was', async () => {
    mockApi(
      routes(approver, {
        'GET /journals/5': ok(approved),
        'POST /journals/5/post': fail(409, 'period_not_open', 'The period Nov 2026 is no longer open.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Post to ledger' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Post to ledger' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('The period Nov 2026 is no longer open.')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('shows the 403 segregation_of_duties message', async () => {
    mockApi(
      routes(approver, {
        'GET /journals/5': ok(pending),
        'POST /journals/5/approve': fail(403, 'segregation_of_duties', 'The approver must be a different person from the preparer.'),
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Approve' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('The approver must be a different person from the preparer.')
  })

  it('approve returning 422 journal_rejected closes the dialog and shows the reasons and the difference', async () => {
    const reason = 'Debits 100,000.00 do not equal credits 99,999.00: difference 1.00 (debits exceed credits).'
    const rejected = makeJournal(5, 'rejected', [], 9999900, {
      ...named,
      rejection_source: 'validation',
      rejection_reasons: [{ code: 'unbalanced', message: reason }],
    })
    let state: Journal = makeJournal(5, 'pending_approval', ['approve', 'reject'], 9999900, named)
    mockApi(
      routes(approver, {
        'GET /journals/5': () => ok(state),
        'POST /journals/5/approve': () => {
          state = rejected
          return {
            status: 422,
            body: {
              detail: {
                code: 'journal_rejected',
                message: 'Rejected.',
                reasons: [{ code: 'unbalanced', message: reason }],
                imbalance_minor: 100,
                journal: rejected,
              },
            },
          }
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve' }))
    expect(await screen.findByText('Rejected by validation')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByText(reason)).toBeInTheDocument()
    expect(screen.getByTestId('imbalance')).toHaveTextContent('Difference: £1.00 — debits exceed credits')
    await waitFor(() => expect(screen.getByTestId('live-region')).toHaveTextContent('rejected by validation'))
  })

  it('shows the reasons of a failed reversal in the dialog', async () => {
    mockApi(
      routes(preparer, {
        'GET /journals/5': ok(makeJournal(5, 'posted', ['reverse'], 10000000, named)),
        'POST /journals/5/reverse': {
          status: 422,
          body: {
            detail: {
              code: 'journal_rejected',
              message: 'The reversal could not be created.',
              reasons: [{ code: 'period_closed', message: 'Period Sep 2026 is closed.' }],
              imbalance_minor: 0,
              journal: null,
            },
          },
        },
      }),
    )
    const user = userEvent.setup()
    renderApp('/gl/journals/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reverse' }))
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Reversal GL date'), { target: { value: '2026-09-10' } })
    await user.type(within(dialog).getByLabelText('Reason'), 'Posted in error')
    await user.click(within(dialog).getByRole('button', { name: 'Create reversal' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Period Sep 2026 is closed.')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })
})

describe('Day 2 backlog B2-P4-7 and B2-P4-8', () => {
  it('B2-P4-7: the journal form error summary takes focus on every failed attempt, not only the first', async () => {
    mockApi(routes(preparer))
    const user = userEvent.setup()
    renderApp('/gl/journals/new?entity=MCUK')
    await screen.findByLabelText('Line 1 account')
    await user.click(screen.getByRole('button', { name: 'Submit for approval' }))
    const summary = await screen.findByRole('alert')
    expect(summary).toHaveFocus()
    ;(screen.getByLabelText('Description') as HTMLElement).focus()
    expect(summary).not.toHaveFocus()
    await user.click(screen.getByRole('button', { name: 'Submit for approval' }))
    await waitFor(() => expect(screen.getByRole('alert')).toHaveFocus())
  })

  it('B2-P4-8: a too-short reject reason marks the textarea invalid, and it is described by its requirement', async () => {
    mockApi(routes(approver, { 'GET /journals/5': ok(makeJournal(5, 'pending_approval', ['approve', 'reject'], 10000000, named)) }))
    const user = userEvent.setup()
    renderApp('/gl/journals/5?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog')
    const reason = within(dialog).getByLabelText('Reason')
    expect(reason).not.toHaveAttribute('aria-invalid')
    expect(reason).toHaveAccessibleDescription('Required: 3 to 500 characters.')
    await user.click(within(dialog).getByRole('button', { name: 'Reject journal' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Give a reason of 3 to 500 characters.')
    expect(reason).toHaveAttribute('aria-invalid', 'true')
  })
})
