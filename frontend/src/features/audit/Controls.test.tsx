import axe from 'axe-core'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { AXE_OPTIONS, labelInNameProblems } from '../../test/axeLabelInName'
import { makePeriods } from '../../test/fixtures'
import { defaultRoutes, fail, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { Attachment, ControlTestDetail } from '../../types/audit'
import {
  BAR_CLOSE_CONTROLS,
  OCT,
  auditor,
  fc,
  fd,
  fm,
  harriet,
  makeAttempt,
  makeControl,
  makeControlDetail,
  makeTest,
  measuredFor,
  nobody,
  richard,
  summaryOf,
} from './auditFixtures'

const PERIODS = 'GET /financial-periods?company_id=1'
const REGISTER = 'GET /controls?company_id=1'
const TESTS = 'GET /control-tests?company_id=1'

function routes(me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> {
  return { ...defaultRoutes(me), [PERIODS]: ok([...makePeriods(1, 2025), ...makePeriods(1, 2026)]), ...extra }
}

const text = (testId: string) => screen.getByTestId(testId).textContent
const closeControls = BAR_CLOSE_CONTROLS.map((control, index) =>
  makeControl(index + 1, { code: control.id, name: control.control, pass_condition: control.pass_condition, category: 'close', control_type: 'automated', evaluator: 'x', allowed_actions: [] }),
)
const keyControl = makeControl(5, { allowed_actions: ['test'] })
const ATTACHMENT: Attachment = {
  id: 77,
  company_id: 1,
  filename: 'report.pdf',
  content_type: 'application/pdf',
  size_bytes: 9,
  sha256: 'a'.repeat(64),
  uploaded_by: richard,
  uploaded_at: '2026-11-02T10:05:00Z',
  download_url: '/api/v1/attachments/77/download',
  allowed_actions: ['download'],
}
const PDF = () => new File(['%PDF-1.4 x'], 'report.pdf', { type: 'application/pdf' })

// ---- Register -------------------------------------------------------------------------------------------------------------------

describe('the control register', () => {
  it('lists the register with the name and pass condition of each control verbatim, a test link only where allowed, and the manual tests', async () => {
    mockApi(
      routes(fc, {
        [REGISTER]: ok({ items: [...closeControls, keyControl], total: 10 }),
        [TESTS]: ok({ items: [summaryOf(makeTest(7, { status: 'submitted', allowed_actions: ['sign_off', 'return'], tested_by: harriet }))], total: 1 }),
      }),
    )
    renderApp('/audit/controls?entity=MCUK')

    await screen.findByTestId('control-CC1-name')
    for (const control of BAR_CLOSE_CONTROLS) {
      expect(text(`control-${control.id}-name`)).toBe(control.control)
      expect(text(`control-${control.id}-condition`)).toBe(control.pass_condition)
    }
    expect(text('controls-count')).toBe('10 controls')
    expect(screen.getAllByRole('link', { name: /^Record a test of/ })).toHaveLength(1)
    expect(screen.getByRole('link', { name: 'Record a test of KC5 Key control 5' })).toHaveAttribute('href', '/audit/controls/5/test/new?entity=MCUK')
    expect(screen.getByRole('link', { name: 'CC6' })).toHaveAttribute('href', '/audit/controls/6?entity=MCUK')
    expect(await screen.findByTestId('control-tests')).toHaveTextContent('Sign off or return')
    expect(screen.getByTestId('control-tests')).toHaveTextContent('Submitted for sign-off')
    expect(screen.getByTestId('controls-honesty')).toHaveTextContent('never block a close')
  })

  it('filters by category through the API', async () => {
    const user = userEvent.setup()
    const server = mockApi(
      routes(fc, {
        [REGISTER]: ok({ items: [keyControl], total: 1 }),
        [`${REGISTER}&category=close`]: ok({ items: closeControls, total: 9 }),
        [TESTS]: ok({ items: [], total: 0 }),
      }),
    )
    renderApp('/audit/controls?entity=MCUK')

    await screen.findByTestId('control-KC5-name')
    await user.selectOptions(screen.getByLabelText('Category'), 'close')
    await screen.findByTestId('control-CC1-name')
    expect(server.calls).toContain(`${REGISTER}&category=close`)
    expect(await screen.findByText('No manual control tests yet')).toBeInTheDocument()
  })

  it('shows an empty state, an error with Retry, and the restricted state', async () => {
    const user = userEvent.setup()
    let calls = 0
    mockApi(
      routes(fc, {
        [REGISTER]: () => {
          calls += 1
          return calls === 1 ? { status: 500, body: null } : ok({ items: [], total: 0 })
        },
        [TESTS]: ok({ items: [], total: 0 }),
      }),
    )
    renderApp('/audit/controls?entity=MCUK')
    expect(await screen.findByText('Could not load the control register')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No controls match')).toBeInTheDocument()
  })

  it('is restricted without controls.read and requests nothing', async () => {
    const server = mockApi(routes(nobody))
    renderApp('/audit/controls?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('controls.read')
    expect(server.calls.filter((call) => call.includes('/controls'))).toEqual([])
  })
})

// ---- Detail ------------------------------------------------------------------------------------------------------------------

describe('a control', () => {
  it('shows an automated control live for the chosen period and its stored history', async () => {
    const cc6 = closeControls[5]!
    const attempt = makeAttempt(1, ['CC6', 'CC8'])
    const history = [{ id: 1, period_id: OCT, period_name: 'Oct 2026', kind: 'automated' as const, result: 'fail' as const, status: 'recorded' as const, close_attempt_id: attempt.id, attempt_number: 1, measured: measuredFor('CC6', false), tested_by: richard, tested_at: attempt.attempted_at, submitted_at: null }]
    mockApi(
      routes(fc, {
        'GET /controls/6': ok(makeControlDetail(cc6, { history })),
        [`GET /controls/6?period_id=${OCT}`]: ok(makeControlDetail(cc6, { history, live: { period_id: OCT, period_name: 'Oct 2026', passed: false, status: 'fail', measured: measuredFor('CC6', false), message: 'Revaluation FXR-1 is proposed, not posted.' } })),
      }),
    )
    renderApp(`/audit/controls/6?entity=MCUK&period=${OCT}`)

    expect(await screen.findByRole('heading', { level: 1, name: 'CC6 FX revaluation posted' })).toBeInTheDocument()
    expect(text('control-condition')).toBe(cc6.pass_condition)
    expect(await screen.findByTestId('control-live-status')).toHaveTextContent('Failed')
    expect(screen.getByTestId('control-live')).toHaveTextContent('Revaluation FXR-1 is proposed, not posted.')
    expect(text('control-live-measured')).toContain('proposed')
    expect(screen.getByRole('link', { name: 'Open the FX revaluations' })).toHaveAttribute('href', '/treasury/revaluations?entity=MCUK')
    const row = within(screen.getByTestId('control-history')).getByRole('row', { name: /Close attempt 1/ })
    expect(row).toHaveTextContent('Failed')
  })

  it('offers a manual control test and no live status for a manual control', async () => {
    const server = mockApi(routes(fc, { 'GET /controls/5': ok(makeControlDetail(keyControl)) }))
    renderApp('/audit/controls/5?entity=MCUK')

    expect(await screen.findByRole('link', { name: 'Record a test' })).toHaveAttribute('href', '/audit/controls/5/test/new?entity=MCUK')
    expect(screen.queryByTestId('control-live')).not.toBeInTheDocument()
    expect(screen.getByText('No stored results yet')).toBeInTheDocument()
    expect(server.calls.filter((call) => call.includes('period_id'))).toEqual([])
  })

  it('links a manual test in the history with an accessible name that contains its visible text', async () => {
    const history = [{ id: 7, period_id: OCT, period_name: 'Oct 2026', kind: 'manual' as const, result: 'pass' as const, status: 'recorded' as const, close_attempt_id: null, attempt_number: null, measured: null, tested_by: richard, tested_at: '2026-10-31T10:00:00Z', submitted_at: null }]
    mockApi(routes(fc, { 'GET /controls/5': ok(makeControlDetail(keyControl, { history })) }))
    const view = renderApp('/audit/controls/5?entity=MCUK')
    const link = await within(await screen.findByTestId('control-history')).findByRole('link', { name: 'Open test 7' })
    expect(link).toHaveAttribute('href', '/audit/controls/tests/7?entity=MCUK')
    expect(link).toHaveTextContent('Open test 7')
    expect(link).not.toHaveAttribute('aria-label')
    expect(await labelInNameProblems(view.container)).toEqual([])
  })

  it('has no serious axe violation', async () => {
    mockApi(routes(fc, { 'GET /controls/5': ok(makeControlDetail(keyControl)) }))
    const view = renderApp('/audit/controls/5?entity=MCUK')
    await screen.findByRole('link', { name: 'Record a test' })
    const results = await axe.run(view.container, AXE_OPTIONS)
    expect(results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical').map((violation) => violation.id)).toEqual([])
    expect(await labelInNameProblems(view.container)).toEqual([])
  })
})

// ---- Manual test form -----------------------------------------------------------------------------------------------------

describe('recording a manual control test', () => {
  const url = `/audit/controls/5/test/new?entity=MCUK&period=${OCT}`
  const base = (extra: Record<string, Handler> = {}) => routes(fc, { 'GET /controls/5': ok(makeControlDetail(keyControl)), ...extra })

  it('validates before sending, then saves a draft with the sample, steps and result and opens it', async () => {
    const user = userEvent.setup()
    let sent: unknown
    const server = mockApi(
      base({
        'POST /control-tests': ({ body }) => {
          sent = body
          return { status: 201, body: makeTest(7) }
        },
        'GET /control-tests/7': ok(makeTest(7)),
      }),
    )
    renderApp(url)

    await user.click(await screen.findByRole('button', { name: 'Save draft test' }))
    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('Sample tested: Describe the sample that was tested.')
    expect(summary).toHaveTextContent('Result: Choose Effective or Deficient.')
    expect(summary).toHaveFocus()
    expect(server.calls).not.toContain('POST /control-tests')

    await user.type(screen.getByLabelText(/^Sample tested/), 'Twenty items')
    await user.type(screen.getByLabelText(/^Steps performed/), 'Traced each item')
    await user.click(screen.getByRole('radio', { name: 'Deficient' }))
    await user.click(screen.getByRole('button', { name: 'Save draft test' }))

    expect(await screen.findByRole('heading', { level: 1, name: /Control test 7/ })).toBeInTheDocument()
    expect(sent).toEqual({ control_id: 5, period_id: OCT, sample_description: 'Twenty items', steps: 'Traced each item', result: 'deficient' })
    expect(await screen.findAllByText(/saved as a draft/)).not.toHaveLength(0)
  })

  it('shows the server refusal (403 forbidden) and keeps what was typed', async () => {
    const user = userEvent.setup()
    mockApi(base({ 'POST /control-tests': fail(403, 'forbidden', 'The auditor tests only the user access review, not this control.') }))
    renderApp(url)

    await user.type(await screen.findByLabelText(/^Sample tested/), 'Twenty items')
    await user.type(screen.getByLabelText(/^Steps performed/), 'Traced each item')
    await user.click(screen.getByRole('radio', { name: 'Effective' }))
    await user.click(screen.getByRole('button', { name: 'Save draft test' }))

    expect(await screen.findByTestId('error-summary')).toHaveTextContent('The auditor tests only the user access review')
    expect(screen.getByLabelText(/^Sample tested/)).toHaveValue('Twenty items')
  })

  it('shows 409 period_not_testable and a 422 validation issue next to its field', async () => {
    const user = userEvent.setup()
    const replies: Handler[] = [fail(409, 'period_not_testable', 'A future period cannot be tested.'), { status: 422, body: { detail: [{ loc: ['body', 'steps'], msg: 'String should have at most 2000 characters', type: 'string_too_long' }] } }]
    mockApi(base({ 'POST /control-tests': () => (replies.shift() as { status: number; body: unknown }) }))
    renderApp(url)

    await user.type(await screen.findByLabelText(/^Sample tested/), 'x')
    await user.type(screen.getByLabelText(/^Steps performed/), 'y')
    await user.click(screen.getByRole('radio', { name: 'Effective' }))
    await user.click(screen.getByRole('button', { name: 'Save draft test' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('A future period cannot be tested.')
    await user.click(screen.getByRole('button', { name: 'Save draft test' }))
    await waitFor(() => expect(screen.getByTestId('error-summary')).toHaveTextContent('Steps performed: String should have at most 2000 characters'))
  })

  it('says an automated close control is not tested by hand', async () => {
    mockApi(routes(fc, { 'GET /controls/6': ok(makeControlDetail(closeControls[5]!)) }))
    renderApp('/audit/controls/6/test/new?entity=MCUK')
    expect(await screen.findByText('CC6 is an automated close control')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save draft test' })).not.toBeInTheDocument()
  })

  it('says so when the server does not list the test action for this caller', async () => {
    mockApi(routes(fc, { 'GET /controls/5': ok(makeControlDetail(makeControl(5, { allowed_actions: [] }))) }))
    renderApp('/audit/controls/5/test/new?entity=MCUK')
    expect(await screen.findByText('You cannot record a test of this control')).toBeInTheDocument()
  })

  it('edits a draft with PUT and only offers the form while the server lists edit', async () => {
    const user = userEvent.setup()
    let sent: unknown
    mockApi(
      routes(fc, {
        'GET /control-tests/7': ok(makeTest(7)),
        'PUT /control-tests/7': ({ body }) => {
          sent = body
          return ok(makeTest(7, { steps: 'New steps' }))
        },
      }),
    )
    renderApp('/audit/controls/tests/7/edit?entity=MCUK')

    const steps = await screen.findByLabelText(/^Steps performed/)
    expect(steps).toHaveValue('Traced each item to its source')
    await user.clear(steps)
    await user.type(steps, 'New steps')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    await screen.findByRole('heading', { level: 1, name: /Control test 7/ })
    expect(sent).toEqual({ sample_description: 'Twenty items drawn at random', steps: 'New steps', result: 'effective' })
  })

  it('refuses to edit a test that is no longer editable', async () => {
    mockApi(routes(fc, { 'GET /control-tests/7': ok(makeTest(7, { status: 'submitted', allowed_actions: [] })) }))
    renderApp('/audit/controls/tests/7/edit?entity=MCUK')
    expect(await screen.findByText('This test can no longer be edited by you')).toBeInTheDocument()
  })
})

// ---- Test detail, evidence, submit, sign-off -----------------------------------------------------------------------

describe('a manual control test', () => {
  const page = (test: ControlTestDetail, extra: Record<string, Handler> = {}) => ({ 'GET /control-tests/7': ok(test), ...extra })

  it('shows its status in words, the sample and steps, its evidence with the SHA-256 and a download link', async () => {
    const test = makeTest(7, {
      evidence: [{ id: 1, description: 'Screenshot of the report', added_by: richard, added_at: '2026-11-02T10:06:00Z', attachment: { id: 77, company_id: 1, filename: 'report.pdf', content_type: 'application/pdf', size_bytes: 2048, sha256: 'a'.repeat(64), uploaded_by: 46, uploaded_at: '2026-11-02T10:05:00Z' } }],
    })
    mockApi(routes(fc, page(test)))
    renderApp('/audit/controls/tests/7?entity=MCUK')

    await screen.findByTestId('test-status')
    expect(text('test-status')).toBe('Draft')
    expect(text('test-result')).toBe('Effective')
    expect(text('test-sample')).toBe('Twenty items drawn at random')
    const evidence = screen.getByTestId('test-evidence')
    expect(within(evidence).getByRole('link', { name: 'Download report.pdf' })).toHaveAttribute('href', '/api/v1/attachments/77/download')
    expect(evidence).toHaveTextContent('a'.repeat(64))
    expect(evidence).toHaveTextContent('2 KB')
    expect(screen.getByRole('link', { name: 'Edit the test' })).toBeInTheDocument()
  })

  it('adds a note as evidence', async () => {
    const user = userEvent.setup()
    let sent: unknown
    mockApi(
      routes(fc, page(makeTest(7), { 'POST /control-tests/7/evidence': ({ body }) => { sent = body; return { status: 201, body: makeTest(7) } } })),
    )
    renderApp('/audit/controls/tests/7?entity=MCUK')

    await user.click(await screen.findByRole('button', { name: 'Add evidence' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Describe what this evidence shows.')
    await user.type(screen.getByLabelText(/^Description/), 'Walkthrough notes')
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))
    await waitFor(() => expect(sent).toEqual({ description: 'Walkthrough notes', attachment_id: null, system_snapshot: false }))
  })

  it('uploads a file as base64 JSON with the type taken from its extension, then attaches it', async () => {
    const user = userEvent.setup()
    let uploaded: Record<string, unknown> | undefined
    let attached: unknown
    mockApi(
      routes(
        fc,
        page(makeTest(7), {
          'POST /attachments': ({ body }) => {
            uploaded = body as Record<string, unknown>
            return { status: 201, body: ATTACHMENT }
          },
          'POST /control-tests/7/evidence': ({ body }) => {
            attached = body
            return { status: 201, body: makeTest(7) }
          },
        }),
      ),
    )
    renderApp('/audit/controls/tests/7?entity=MCUK')

    await user.type(await screen.findByLabelText(/^Description/), 'The report')
    await user.upload(screen.getByLabelText(/^Evidence file/), PDF())
    expect(await screen.findByTestId('evidence-file-ok')).toHaveTextContent('report.pdf, 10 bytes, accepted as application/pdf')
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))

    await waitFor(() => expect(attached).toEqual({ description: 'The report', attachment_id: 77, system_snapshot: false }))
    expect(uploaded).toEqual({ company_id: 1, filename: 'report.pdf', content_type: 'application/pdf', content_base64: btoa('%PDF-1.4 x') })
  })

  it('rejects a wrong type, a wrong body, an empty file and a file over 2 MB before sending, and says so', async () => {
    const user = userEvent.setup({ applyAccept: false })
    const server = mockApi(routes(fc, page(makeTest(7))))
    renderApp('/audit/controls/tests/7?entity=MCUK')
    const input = await screen.findByLabelText(/^Evidence file/)
    await user.type(screen.getByLabelText(/^Description/), 'Anything')

    await user.upload(input, new File(['MZ'], 'tool.exe', { type: 'application/x-msdownload' }))
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('This type of file is not accepted')

    await user.upload(input, new File(['\x89PNG\r\n\x1a\n'], 'fake.pdf', { type: 'application/pdf' }))
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))
    await waitFor(() => expect(screen.getByTestId('error-summary')).toHaveTextContent('The content of this file is not a PDF, whatever its name says.'))

    await user.upload(input, new File([], 'empty.txt', { type: 'text/plain' }))
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))
    await waitFor(() => expect(screen.getByTestId('error-summary')).toHaveTextContent('The file is empty.'))

    await user.upload(input, new File([new Uint8Array(2 * 1024 * 1024 + 1)], 'big.txt', { type: 'text/plain' }))
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))
    await waitFor(() => expect(screen.getByTestId('error-summary')).toHaveTextContent('The file is larger than 2 MB.'))

    expect(server.calls.filter((call) => call.startsWith('POST'))).toEqual([])
  })

  it('shows the server rejection (422 attachment_rejected) and does not attach evidence', async () => {
    const user = userEvent.setup()
    const server = mockApi(routes(fc, page(makeTest(7), { 'POST /attachments': fail(422, 'attachment_rejected', 'The file is not a PDF.') })))
    renderApp('/audit/controls/tests/7?entity=MCUK')

    await user.type(await screen.findByLabelText(/^Description/), 'The report')
    await user.upload(screen.getByLabelText(/^Evidence file/), PDF())
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('The file is not a PDF.')
    expect(server.calls).not.toContain('POST /control-tests/7/evidence')
  })

  it('offers the live access report only for the user access review', async () => {
    const user = userEvent.setup()
    let sent: unknown
    mockApi(
      routes(auditor, page(makeTest(7, { control_code: 'KC1', control_name: 'Quarterly user access review' }), { 'POST /control-tests/7/evidence': ({ body }) => { sent = body; return { status: 201, body: makeTest(7) } } })),
    )
    renderApp('/audit/controls/tests/7?entity=MCUK')

    await user.type(await screen.findByLabelText(/^Description/), 'Access report')
    await user.click(screen.getByLabelText(/Attach the live access and segregation-of-duties report/))
    expect(screen.getByLabelText(/^Evidence file/)).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))
    await waitFor(() => expect(sent).toEqual({ description: 'Access report', attachment_id: null, system_snapshot: true }))
  })

  it('does not offer the access report on another control', async () => {
    mockApi(routes(fc, page(makeTest(7))))
    renderApp('/audit/controls/tests/7?entity=MCUK')
    await screen.findByLabelText(/^Description/)
    expect(screen.queryByTestId('evidence-snapshot')).not.toBeInTheDocument()
  })

  it('submits for sign-off after a confirmation, and shows the server message when it is refused (422 evidence needed)', async () => {
    const user = userEvent.setup()
    const replies = [fail(422, 'evidence_required', 'Add at least one piece of evidence before submitting.'), ok(makeTest(7, { status: 'submitted', allowed_actions: [] }))]
    let submitted = false
    mockApi(
      routes(fc, {
        'GET /control-tests/7': () => ok(submitted ? makeTest(7, { status: 'submitted', allowed_actions: [] }) : makeTest(7)),
        'POST /control-tests/7/submit': () => {
          const reply = replies.shift() as { status?: number; body?: unknown }
          if (!reply.status || reply.status === 200) submitted = true
          return reply
        },
      }),
    )
    renderApp('/audit/controls/tests/7?entity=MCUK')

    await user.click(await screen.findByRole('button', { name: 'Submit for sign-off' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Submit for sign-off' }))
    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('Add at least one piece of evidence before submitting.')
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Submit for sign-off' }))
    await waitFor(() => expect(text('test-status')).toBe('Submitted for sign-off'))
    expect(screen.queryByRole('button', { name: 'Submit for sign-off' })).not.toBeInTheDocument()
  })

  it('shows 409 invalid_status as sent', async () => {
    const user = userEvent.setup()
    mockApi(routes(fc, page(makeTest(7), { 'POST /control-tests/7/submit': fail(409, 'invalid_status', 'Only a draft or returned test can be submitted.') })))
    renderApp('/audit/controls/tests/7?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Submit for sign-off' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Submit for sign-off' }))
    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('Only a draft or returned test can be submitted.')
  })

  const submitted = (extra: Partial<ControlTestDetail> = {}) => makeTest(7, { status: 'submitted', tested_by: harriet, allowed_actions: ['sign_off', 'return'], ...extra })

  it('lets a different person sign off, with an optional comment', async () => {
    const user = userEvent.setup()
    let sent: unknown
    let signed = false
    mockApi(
      routes(fd, {
        'GET /control-tests/7': () => ok(signed ? submitted({ status: 'signed_off', allowed_actions: [], signoffs: [{ id: 1, decision: 'accepted', comment: 'Looks right', signed_by: { id: 47, full_name: 'Alison Crowther', job_title: 'Finance Director' }, signed_at: '2026-11-03T09:00:00Z' }] }) : submitted()),
        'POST /control-tests/7/signoff': ({ body }) => {
          sent = body
          signed = true
          return ok(submitted({ status: 'signed_off' }))
        },
      }),
    )
    renderApp('/audit/controls/tests/7?entity=MCUK')

    await user.click(await screen.findByRole('button', { name: 'Sign off' }))
    await user.type(within(screen.getByRole('dialog')).getByLabelText(/^Comment/), 'Looks right')
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Sign off' }))
    await waitFor(() => expect(text('test-status')).toBe('Signed off'))
    expect(sent).toEqual({ comment: 'Looks right' })
    expect(text('test-signoffs')).toContain('Signed off by Alison Crowther')
    expect(screen.queryByRole('button', { name: 'Sign off' })).not.toBeInTheDocument()
  })

  it('shows the segregation-of-duties refusal (403) when the server refuses the sign-off', async () => {
    const user = userEvent.setup()
    mockApi(routes(fd, page(submitted(), { 'POST /control-tests/7/signoff': fail(403, 'segregation_of_duties', 'The tester cannot sign off their own test.') })))
    renderApp('/audit/controls/tests/7?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Sign off' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Sign off' }))
    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('The tester cannot sign off their own test.')
  })

  it('offers the tester no sign-off or return and explains why', async () => {
    mockApi(routes(fc, page(makeTest(7, { status: 'submitted', tested_by: richard, allowed_actions: [] }))))
    renderApp('/audit/controls/tests/7?entity=MCUK')
    expect(await screen.findByTestId('test-sod-note')).toHaveTextContent('You recorded this test, so you cannot sign it off')
    expect(screen.queryByRole('button', { name: 'Sign off' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Return to the tester' })).not.toBeInTheDocument()
  })

  it('returns a test with a reason, and shows the reason to the tester', async () => {
    const user = userEvent.setup()
    let sent: unknown
    const server = mockApi(routes(fd, page(submitted(), { 'POST /control-tests/7/return': ({ body }) => { sent = body; return ok(submitted({ status: 'returned' })) } })))
    renderApp('/audit/controls/tests/7?entity=MCUK')

    await user.click(await screen.findByRole('button', { name: 'Return to the tester' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Return the test' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the reason.')
    expect(server.calls).not.toContain('POST /control-tests/7/return')
    await user.type(within(dialog).getByLabelText(/^Reason/), 'Sample too small')
    await user.click(within(dialog).getByRole('button', { name: 'Return the test' }))
    await waitFor(() => expect(sent).toEqual({ reason: 'Sample too small' }))
  })

  it('shows the return reason on a returned test, and offers edit and submit to the tester', async () => {
    mockApi(
      routes(fc, page(makeTest(7, { status: 'returned', allowed_actions: ['edit', 'add_evidence', 'submit'], signoffs: [{ id: 2, decision: 'returned', comment: 'Sample too small', signed_by: { id: 47, full_name: 'Alison Crowther', job_title: 'Finance Director' }, signed_at: '2026-11-03T09:00:00Z' }] }))),
    )
    renderApp('/audit/controls/tests/7?entity=MCUK')
    expect(await screen.findByTestId('test-returned')).toHaveTextContent('Returned by Alison Crowther: Sample too small')
    expect(screen.getByRole('button', { name: 'Submit for sign-off' })).toBeInTheDocument()
  })

  it('offers Raise finding for a signed-off deficient test, only when the server lists it', async () => {
    mockApi(routes(auditor, page(makeTest(7, { status: 'signed_off', result: 'deficient', can_raise_finding: true, allowed_actions: ['raise_finding'] }))))
    renderApp('/audit/controls/tests/7?entity=MCUK')
    const link = await screen.findByRole('link', { name: 'Raise finding' })
    expect(link).toHaveAttribute('href', '/audit/findings?entity=MCUK&raise=1&control_test_id=7&control_id=5')
    expect(screen.queryByRole('button', { name: 'Submit for sign-off' })).not.toBeInTheDocument()
  })

  it('does not offer Raise finding to a caller the server did not allow', async () => {
    mockApi(routes(fm, page(makeTest(7, { status: 'signed_off', result: 'deficient', can_raise_finding: true, allowed_actions: [] }))))
    renderApp('/audit/controls/tests/7?entity=MCUK')
    await screen.findByTestId('test-status')
    expect(screen.queryByRole('link', { name: 'Raise finding' })).not.toBeInTheDocument()
    expect(screen.getByText(/Only an auditor can raise a finding/)).toBeInTheDocument()
  })

  it('shows another entity message instead of amounts or actions when the test belongs to another company', async () => {
    mockApi(routes(fc, page(makeTest(7, { company_id: 2 }))))
    renderApp('/audit/controls/tests/7?entity=MCUK')
    expect(await screen.findByTestId('wrong-entity')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Submit for sign-off' })).not.toBeInTheDocument()
  })

  it('shows an error with Retry when the test cannot be loaded', async () => {
    const user = userEvent.setup()
    let calls = 0
    mockApi(routes(fc, { 'GET /control-tests/7': () => { calls += 1; return calls === 1 ? { status: 500, body: null } : ok(makeTest(7)) } }))
    renderApp('/audit/controls/tests/7?entity=MCUK')
    expect(await screen.findByText('Could not load control test')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await screen.findByTestId('test-status')
  })

  it('has no serious axe violation on a submitted test with evidence', async () => {
    mockApi(routes(fd, page(submitted({ evidence: [{ id: 1, description: 'A note', added_by: harriet, added_at: '2026-11-02T10:06:00Z', attachment: null }] }))))
    const view = renderApp('/audit/controls/tests/7?entity=MCUK')
    await screen.findByTestId('test-status')
    const results = await axe.run(view.container, AXE_OPTIONS)
    expect(results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical').map((violation) => violation.id)).toEqual([])
    expect(await labelInNameProblems(view.container)).toEqual([])
  })
})
