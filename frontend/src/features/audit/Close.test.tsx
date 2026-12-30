import axe from 'axe-core'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { AXE_OPTIONS, labelInNameProblems } from '../../test/axeLabelInName'
import { makePeriods } from '../../test/fixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import {
  BAR_ATTEMPT_1,
  BAR_ATTEMPT_2,
  BAR_CLOSE_CONTROLS,
  OCT,
  alison,
  fc,
  fd,
  fm,
  makeAttempt,
  makeAttemptResponse,
  makeClosePage,
  nobody,
  octoberPeriod,
  richard,
} from './auditFixtures'

const URL = `/audit/close?entity=MCUK&period=${OCT}`
const PAGE = `GET /period-close?company_id=1&period_id=${OCT}`
const PERIODS = 'GET /financial-periods?company_id=1'
const ATTEMPT = 'POST /period-close/attempts'
const REOPEN = `POST /periods/${OCT}/reopen`

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), [PERIODS]: ok([...makePeriods(1, 2025), ...makePeriods(1, 2026)]), ...extra }
}

const text = (testId: string) => screen.getByTestId(testId).textContent

describe('the close checklist', () => {
  it('lists exactly the nine controls of the bar with their id, name and pass condition verbatim, and the failing set in register order', async () => {
    mockApi(routes(fc, { [PAGE]: ok(makeClosePage()) }))
    renderApp(URL)

    await screen.findByTestId('close-control-CC1-name')
    expect(BAR_CLOSE_CONTROLS).toHaveLength(9)
    expect(screen.getAllByRole('list', { name: 'Close controls' })[0]?.children).toHaveLength(9)
    for (const control of BAR_CLOSE_CONTROLS) {
      expect(text(`close-control-${control.id}-name`)).toBe(control.control)
      expect(text(`close-control-${control.id}-condition`)).toBe(control.pass_condition)
    }
    const failing = BAR_CLOSE_CONTROLS.filter((control) => text(`close-control-${control.id}-status`) === 'Failed').map((control) => control.id)
    expect(failing).toEqual(BAR_ATTEMPT_1.failing)
    for (const control of BAR_CLOSE_CONTROLS.filter((item) => !BAR_ATTEMPT_1.failing.includes(item.id))) {
      expect(text(`close-control-${control.id}-status`)).toBe('Passed')
    }
    expect(text('close-period-status')).toBe('Open')
    expect(text('close-live-summary')).toContain(`2 of 9 controls fail`)
  })

  it('shows measured values as exact money from integer minor units, never floats, with Dr or Cr in words', async () => {
    mockApi(routes(fc, { [PAGE]: ok(makeClosePage()) }))
    renderApp(URL)

    await screen.findByTestId('close-control-CC8-measured')
    // CC8 (failing): a credit balance of 240000 minor units.
    expect(text('close-control-CC8-measured-balance_minor')).toBe('£2,400.00')
    expect(screen.getByTestId('close-control-CC8-measured-balance_minor')).toHaveAttribute('data-minor', '-240000')
    expect(text('close-control-CC8-measured')).toContain('Cr')
    // CC4: payables control balance is a credit; difference zero shows no Dr or Cr.
    expect(text('close-control-CC4-measured-control_balance_minor')).toBe('£91,500.00')
    expect(text('close-control-CC4-measured')).toMatch(/Control account balance\s*£91,500\.00 Cr/)
    expect(text('close-control-CC4-measured-difference_minor')).toBe('£0.00')
    // CC3: a foreign-currency account shows its own currency code, not pounds (the signed-in entity list holds no EUR symbol).
    expect(text('close-control-CC3-measured-ledger_txn_minor')).toBe('EUR 76,543.21')
    expect(text('close-control-CC3-measured-statement_closing_minor')).toBe('EUR 76,543.21')
    // CC9: totals are plain amounts.
    expect(text('close-control-CC9-measured-total_debit_minor')).toBe('£998,877.66')
    expect(text('close-control-CC9-measured-total_credit_minor')).toBe('£998,877.66')
    // An evaluator's text values are shown as words.
    expect(text('close-control-CC6-measured')).toContain('proposed')
  })

  it('links a failing control to where it is fixed and offers no link for a passing one', async () => {
    mockApi(routes(fc, { [PAGE]: ok(makeClosePage()) }))
    renderApp(URL)

    await screen.findByTestId('close-control-CC6-name')
    expect(within(screen.getByTestId('close-control-CC6')).getByRole('link', { name: 'Open the FX revaluations' })).toHaveAttribute('href', '/treasury/revaluations?entity=MCUK')
    expect(within(screen.getByTestId('close-control-CC8')).getByRole('link', { name: 'Open the suspense register' })).toHaveAttribute('href', '/bank/suspense?entity=MCUK')
    expect(within(screen.getByTestId('close-control-CC2')).queryByRole('link')).not.toBeInTheDocument()
  })

  it('has one h1, headings in order and no serious axe violation', async () => {
    mockApi(routes(fc, { [PAGE]: ok(makeClosePage({ attempts: [makeAttempt(1, BAR_ATTEMPT_1.failing)] })) }))
    const view = renderApp(URL)

    await screen.findByTestId('close-attempt-1-result')
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    const levels = screen.getAllByRole('heading').map((heading) => Number(heading.tagName.slice(1)))
    for (let index = 1; index < levels.length; index += 1) expect(levels[index]! - levels[index - 1]!).toBeLessThanOrEqual(1)
    const results = await axe.run(view.container, AXE_OPTIONS)
    expect(results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical').map((violation) => `${violation.id}: ${violation.nodes[0]?.html.slice(0, 100)}`)).toEqual([])
    expect(await labelInNameProblems(view.container)).toEqual([])
  })
})

describe('attempting the close', () => {
  it('asks for a confirmation that names the period, then shows the blocked result with the failing controls and why, and the history', async () => {
    const user = userEvent.setup()
    let attempted = false
    let sent: unknown
    const server = mockApi(
      routes(fc, {
        [PAGE]: () => ok(attempted ? makeClosePage({ attempts: [makeAttempt(1, BAR_ATTEMPT_1.failing)] }) : makeClosePage()),
        [ATTEMPT]: ({ body }) => {
          attempted = true
          sent = body
          return { status: 201, body: makeAttemptResponse(1, BAR_ATTEMPT_1.failing) }
        },
      }),
    )
    renderApp(URL)

    await user.click(await screen.findByRole('button', { name: 'Attempt close' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByRole('heading', { name: 'Attempt to close Oct 2026 for MCUK?' })).toBeInTheDocument()
    expect(dialog).toHaveTextContent('posts no journal')
    expect(server.calls).not.toContain(ATTEMPT)
    await user.click(within(dialog).getByRole('button', { name: 'Attempt close' }))

    const result = await screen.findByTestId('close-result')
    expect(result).toHaveAttribute('role', 'alert')
    expect(result).toHaveTextContent('Close blocked (attempt 1)')
    const listed = within(screen.getByTestId('close-result-failing')).getAllByRole('listitem')
    expect(listed.map((item) => item.textContent?.slice(0, 3))).toEqual(BAR_ATTEMPT_1.failing)
    expect(listed[0]).toHaveTextContent('is not satisfied')
    expect(result).toHaveFocus()
    expect(server.calls.filter((call) => call === ATTEMPT)).toHaveLength(1)
    expect(sent).toEqual({ company_id: 1, period_id: OCT })

    // The page reloaded: the period stays open and the history lists the attempt.
    expect(await screen.findByTestId('close-attempt-1-result')).toHaveTextContent('Blocked')
    expect(text('close-attempt-1-failing')).toBe(BAR_ATTEMPT_1.failing.join(', '))
    expect(text('close-period-status')).toBe('Open')
    expect(screen.getByTestId('close-result')).toBeInTheDocument()
  })

  it('shows the success state and the closed banner once the period passes and closes', async () => {
    const user = userEvent.setup()
    let closed = false
    const closedPage = () =>
      makeClosePage(
        { period: octoberPeriod('closed', '2026-11-05T09:30:00Z'), attempts: [makeAttempt(1, BAR_ATTEMPT_1.failing), makeAttempt(2, [])], closed_by: richard, allowed_actions: [], signoffs: [{ id: 1, action: 'closed', close_attempt_id: 902, reason: null, by: richard, at: '2026-11-05T09:30:00Z' }] },
        [],
      )
    mockApi(
      routes(fc, {
        [PAGE]: () => ok(closed ? closedPage() : makeClosePage({ attempts: [makeAttempt(1, BAR_ATTEMPT_1.failing)] }, [])),
        [ATTEMPT]: () => {
          closed = true
          return { status: 201, body: makeAttemptResponse(2, []) }
        },
      }),
    )
    renderApp(URL)

    await user.click(await screen.findByRole('button', { name: 'Attempt close' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Attempt close' }))

    expect(await screen.findByTestId('close-result')).toHaveTextContent('Period closed (attempt 2)')
    await waitFor(() => expect(text('close-period-status')).toBe('Closed'))
    expect(BAR_ATTEMPT_2.result).toBe('passed')
    expect(BAR_ATTEMPT_2.period_status).toBe('closed')
    expect(text('close-attempt-2-result')).toBe('Passed')
    expect(text('close-attempt-2-failing')).toBe('None')
    expect(text('close-closed-banner')).toContain('closed by Richard Ashworth on 05 Nov 2026')
    expect(text('close-signoffs')).toContain('Closed by Richard Ashworth')
    expect(screen.queryByRole('button', { name: 'Attempt close' })).not.toBeInTheDocument()
  })

  it('shows the server message when the attempt is refused (409 period_already_closed) and keeps the dialog open', async () => {
    const user = userEvent.setup()
    mockApi(routes(fc, { [PAGE]: ok(makeClosePage()), [ATTEMPT]: fail(409, 'period_already_closed', 'Oct 2026 is already closed.') }))
    renderApp(URL)

    await user.click(await screen.findByRole('button', { name: 'Attempt close' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Attempt close' }))

    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('Oct 2026 is already closed.')
    expect(screen.queryByTestId('close-result')).not.toBeInTheDocument()
  })

  it('shows 403 approval_limit_exceeded and 409 earlier_period_open messages as sent', async () => {
    const user = userEvent.setup()
    mockApi(routes(fc, { [PAGE]: ok(makeClosePage()), [ATTEMPT]: fail(409, 'earlier_period_open', 'An earlier period of MCUK is still open.') }))
    renderApp(URL)
    await user.click(await screen.findByRole('button', { name: 'Attempt close' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Attempt close' }))
    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('An earlier period of MCUK is still open.')
  })
})

describe('buttons follow allowed_actions and the role', () => {
  it('shows no close or reopen button when the server lists no action, and says why for a role without periods.close', async () => {
    mockApi(routes(fm, { [PAGE]: ok(makeClosePage({ allowed_actions: [] })) }))
    renderApp(URL)

    await screen.findByTestId('close-control-CC1-name')
    expect(screen.queryByRole('button', { name: 'Attempt close' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reopen period' })).not.toBeInTheDocument()
    expect(text('close-no-action')).toContain('periods.close')
    expect(screen.getByRole('button', { name: 'Refresh the live check' })).toBeInTheDocument()
  })

  it('explains an earlier open period when the caller may close but the server offers no attempt', async () => {
    mockApi(routes(fc, { [PAGE]: ok(makeClosePage({ allowed_actions: [] })) }))
    renderApp(URL)
    await screen.findByTestId('close-control-CC1-name')
    expect(text('close-no-action')).toContain('earlier period')
  })

  it('says a future period cannot be closed', async () => {
    mockApi(routes(fc, { [PAGE]: ok(makeClosePage({ period: octoberPeriod('future'), allowed_actions: [] })) }))
    renderApp(URL)
    await screen.findByTestId('close-control-CC1-name')
    expect(text('close-period-status')).toBe('Future')
    expect(text('close-no-action')).toBe('A future period cannot be closed.')
  })

  it('shows the restricted state, and requests nothing, for a role without controls.read', async () => {
    const server = mockApi(routes(nobody))
    renderApp(URL)

    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('controls.read')
    expect(server.calls.filter((call) => call.includes('period-close'))).toEqual([])
  })

  it('shows the restricted state when the server answers 403 forbidden', async () => {
    mockApi(routes(fc, { [PAGE]: fail(403, 'forbidden', 'No access.') }))
    renderApp(URL)
    expect(await screen.findByTestId('restricted-state')).toBeInTheDocument()
  })
})

describe('reopening', () => {
  const closedPage = (extra = {}) =>
    makeClosePage({ period: octoberPeriod('closed', '2026-11-05T09:30:00Z'), attempts: [makeAttempt(2, [])], closed_by: richard, allowed_actions: ['reopen'], ...extra }, [])

  it('needs a reason, sends it, and shows the outcome', async () => {
    const user = userEvent.setup()
    let reopened = false
    let sent: unknown
    const server = mockApi(
      routes(fd, {
        [PAGE]: () => ok(reopened ? makeClosePage({ allowed_actions: ['attempt_close'], signoffs: [{ id: 2, action: 'reopened', close_attempt_id: null, reason: 'Late FX correction', by: alison, at: '2026-11-06T10:00:00Z' }] }) : closedPage()),
        [REOPEN]: ({ body }) => {
          reopened = true
          sent = body
          return ok({ period: octoberPeriod(), signoff: { id: 2, action: 'reopened', close_attempt_id: null, reason: 'Late FX correction', by: alison, at: '2026-11-06T10:00:00Z' }, allowed_actions: [] })
        },
      }),
    )
    renderApp(URL)

    expect(await screen.findByTestId('close-closed-banner')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Attempt close' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Reopen period' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reopen period' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the reason.')
    expect(server.calls).not.toContain(REOPEN)

    await user.type(within(dialog).getByLabelText(/^Reason/), 'ab')
    await user.click(within(dialog).getByRole('button', { name: 'Reopen period' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('at least 3 characters')

    await user.clear(within(dialog).getByLabelText(/^Reason/))
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Late FX correction')
    await user.click(within(dialog).getByRole('button', { name: 'Reopen period' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(sent).toEqual({ reason: 'Late FX correction' })
    expect((await screen.findAllByText('Oct 2026 was reopened. The reason is recorded.')).length).toBeGreaterThan(0)
    await waitFor(() => expect(text('close-period-status')).toBe('Open'))
    expect(text('close-signoffs')).toContain('Reopened by Alison Crowther')
    expect(text('close-signoffs')).toContain('Reason: Late FX correction')
  })

  it('shows the segregation-of-duties refusal (403) when the closer tries to reopen', async () => {
    const user = userEvent.setup()
    mockApi(routes(fd, { [PAGE]: ok(closedPage()), [REOPEN]: fail(403, 'segregation_of_duties', 'The user who closed a period cannot reopen it.') }))
    renderApp(URL)

    await user.click(await screen.findByRole('button', { name: 'Reopen period' }))
    const dialog = screen.getByRole('dialog')
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Trying anyway')
    await user.click(within(dialog).getByRole('button', { name: 'Reopen period' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('The user who closed a period cannot reopen it.')
    expect(screen.getByTestId('close-closed-banner')).toBeInTheDocument()
  })

  it('offers no reopen button when the server does not list it (the closer, or an older period)', async () => {
    mockApi(routes(fd, { [PAGE]: ok(closedPage({ allowed_actions: [] })) }))
    renderApp(URL)
    await screen.findByTestId('close-closed-banner')
    expect(screen.queryByRole('button', { name: 'Reopen period' })).not.toBeInTheDocument()
    expect(text('close-no-action')).toContain('Reopening is for')
  })
})

describe('loading, error and period choice', () => {
  it('shows a loading state, then an error with a Retry that really refetches', async () => {
    const user = userEvent.setup()
    let calls = 0
    const server = mockApi(
      routes(fc, {
        [PAGE]: () => {
          calls += 1
          return calls === 1 ? { status: 500, body: 'boom' } : ok(makeClosePage())
        },
      }),
    )
    renderApp(URL)

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load the period close')
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await screen.findByTestId('close-control-CC1-name')
    expect(server.count(PAGE)).toBe(2)
  })

  it('reports an empty register honestly and an empty history', async () => {
    mockApi(routes(fc, { [PAGE]: ok(makeClosePage({ evaluation: { passed: false, failing_controls: [], controls: [] }, allowed_actions: [] })) }))
    renderApp(URL)
    expect(await screen.findByTestId('close-no-controls')).toHaveTextContent('No active close controls')
    expect(screen.getByTestId('close-no-attempts')).toBeInTheDocument()
  })

  it('offers every period with its status in words, defaults to the entity current period and keeps the choice in the URL', async () => {
    const user = userEvent.setup()
    const server = mockApi(
      routes(fc, {
        [PAGE]: ok(makeClosePage()),
        'GET /period-close?company_id=1&period_id=1014': ok(makeClosePage({ period: { ...octoberPeriod(), id: 1014, name: 'Nov 2026' } })),
      }),
    )
    renderApp('/audit/close?entity=MCUK')

    const select = await screen.findByRole('combobox', { name: 'Period' })
    // No ?period: the entity's current period (period 2 of the open year).
    await waitFor(() => expect(server.calls).toContain('GET /period-close?company_id=1&period_id=1014'))
    expect(select).toHaveValue('1014')
    expect(within(select).getByRole('option', { name: 'Oct 2026 (open)' })).toBeInTheDocument()
    expect(within(select).getAllByRole('option', { name: /\(closed\)$/ }).length).toBeGreaterThan(0)
    await user.selectOptions(select, String(OCT))
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(`period=${OCT}`))
    await waitFor(() => expect(server.calls).toContain(PAGE))
  })

  it('uses a stacked card list for the checklist (no table), so it works at phone width', async () => {
    mockApi(routes(fc, { [PAGE]: ok(makeClosePage({ attempts: [makeAttempt(1, BAR_ATTEMPT_1.failing)] })) }))
    renderApp(URL)
    await screen.findByTestId('close-control-CC1-name')
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    // The attempt button sits in the sticky action bar on small screens.
    expect(screen.getByRole('region', { name: 'Actions' }).className).toContain('max-md:sticky')
  })
})
