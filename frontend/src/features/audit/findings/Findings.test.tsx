import axe from 'axe-core'
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { AXE_OPTIONS, labelInNameProblems } from '../../../test/axeLabelInName'
import { makeMe } from '../../../test/glFixtures'
import { fail, mockApi, ok } from '../../../test/mockApi'
import { renderApp } from '../../../test/renderApp'
import { makeControl } from '../auditFixtures'
import { attachment, auditorMe, finding, findingAction, findingDetail, james, nobodyMe, ownerMe, priya, readerMe, routes, userAccess } from '../log/p8bFixtures'

const LIST = 'GET /audit-findings?company_id=1'
const USERS = 'GET /access/users?company_id=1'
const PDF = () => new File(['%PDF-1.4 x'], 'report.pdf', { type: 'application/pdf' })
const owners = ok({ items: [userAccess(48, 'james.holloway', ['findings.respond']), userAccess(49, 'priya.shah', ['audit.read'])], total: 2 })

describe('the findings list', () => {
  it('lists findings with status in words and an id per reference, and flags overdue actions', async () => {
    mockApi(
      routes(auditorMe, {
        [LIST]: ok({
          items: [
            finding(1, { status: 'responded', severity: 'high', action_count: 2, open_action_count: 1, overdue_action_count: 1, overdue: true }),
            finding(2, { status: 'closed', closed_by: priya, closed_at: '2026-11-10T10:00:00Z' }),
          ],
          total: 2,
        }),
      }),
    )
    renderApp('/audit/findings?entity=MCUK')

    expect(await screen.findByTestId('finding-AF-MCUK-2026-001-status')).toHaveTextContent('Responded')
    expect(screen.getByTestId('finding-AF-MCUK-2026-002-status')).toHaveTextContent('Closed')
    expect(screen.getByTestId('finding-AF-MCUK-2026-001-overdue')).toHaveTextContent('1 overdue action')
    expect(screen.getByTestId('findings-count')).toHaveTextContent('2 findings')
    expect(screen.getByRole('link', { name: 'Open finding AF-MCUK-2026-001' })).toHaveAttribute('href', '/audit/findings?entity=MCUK&finding=1')
    expect(screen.getByRole('link', { name: 'Raise a finding' })).toHaveAttribute('href', '/audit/findings?entity=MCUK&raise=1')
  })

  it('filters through the API and offers no raise button without findings.raise', async () => {
    const user = userEvent.setup()
    const server = mockApi(
      routes(readerMe, {
        [LIST]: ok({ items: [finding(1)], total: 1 }),
        [`${LIST}&status=open&severity=high&overdue=true`]: ok({ items: [], total: 0 }),
      }),
    )
    renderApp('/audit/findings?entity=MCUK')
    await screen.findByTestId('finding-AF-MCUK-2026-001-status')
    expect(screen.queryByRole('link', { name: 'Raise a finding' })).not.toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Status'), 'open')
    await user.selectOptions(screen.getByLabelText('Severity'), 'high')
    await user.click(screen.getByLabelText('Only findings with an overdue action'))
    expect(await screen.findByText('No findings match')).toBeInTheDocument()
    expect(server.calls).toContain(`${LIST}&status=open&severity=high&overdue=true`)
  })

  it('shows an empty state, an error with Retry, and the restricted state', async () => {
    const user = userEvent.setup()
    let calls = 0
    mockApi(
      routes(auditorMe, {
        [LIST]: () => {
          calls += 1
          return calls === 1 ? fail(500, 'server_error', 'No luck') : ok({ items: [], total: 0 })
        },
      }),
    )
    const view = renderApp('/audit/findings?entity=MCUK')
    expect(await screen.findByText('Could not load the findings')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No findings have been raised for MCUK')).toBeInTheDocument()
    view.unmount()

    const server = mockApi(routes(nobodyMe))
    renderApp('/audit/findings?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('findings.read')
    expect(server.calls.filter((call) => call.includes('audit-findings'))).toEqual([])
  })
})

describe('raising a finding', () => {
  const RAISE = '/audit/findings?entity=MCUK&raise=1&control_test_id=7&control_id=5'

  it('is prefilled from the control test link, lists only people who can respond as owners, and posts the links', async () => {
    const user = userEvent.setup()
    let sent: unknown
    mockApi(
      routes(auditorMe, {
        [USERS]: owners,
        'GET /controls?company_id=1': ok({ items: [makeControl(4), makeControl(5)], total: 2 }),
        'POST /audit-findings': ({ body }) => {
          sent = body
          return { status: 201, body: findingDetail(9, { control_id: 5, control_test_id: 7 }) }
        },
        'GET /audit-findings/9': ok(findingDetail(9, { control_id: 5, control_test_id: 7 })),
      }),
    )
    renderApp(RAISE)

    expect(await screen.findByTestId('raise-links')).toHaveTextContent('control test 7')
    const owner = await screen.findByLabelText(/^Owner/)
    await waitFor(() => expect(within(owner).getAllByRole('option')).toHaveLength(2))
    expect(within(owner).queryByText(/priya.shah/)).not.toBeInTheDocument()
    expect(await screen.findByLabelText(/^Linked control/)).toHaveValue('5')

    await user.click(screen.getByRole('button', { name: 'Raise the finding' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Title: Enter a title.')

    await user.type(screen.getByLabelText(/^Title/), 'Approver equals preparer')
    await user.selectOptions(screen.getByLabelText(/^Severity/), 'high')
    await user.type(screen.getByLabelText(/^Description/), 'Two journals were self-approved.')
    await user.type(screen.getByLabelText(/^Recommendation/), 'Enforce the rule.')
    await user.selectOptions(owner, '48')
    await user.click(screen.getByRole('button', { name: 'Raise the finding' }))

    expect(await screen.findByRole('heading', { level: 1, name: 'AF-MCUK-2026-009: Finding number 9' })).toBeInTheDocument()
    expect(within(screen.getByRole('main')).getByText('Finding AF-MCUK-2026-009 was raised.')).toBeInTheDocument()
    expect(sent).toEqual({
      company_id: 1,
      title: 'Approver equals preparer',
      severity: 'high',
      description: 'Two journals were self-approved.',
      recommendation: 'Enforce the rule.',
      owner_user_id: 48,
      control_id: 5,
      control_test_id: 7,
      close_attempt_id: null,
    })
  })

  it('shows the server refusing an owner who cannot respond (invalid_owner), on the owner field', async () => {
    const user = userEvent.setup()
    mockApi(
      routes(auditorMe, {
        [USERS]: owners,
        'GET /controls?company_id=1': ok({ items: [], total: 0 }),
        'POST /audit-findings': fail(422, 'invalid_owner', 'The owner must hold findings.respond in this company.'),
      }),
    )
    renderApp('/audit/findings?entity=MCUK&raise=1')
    await user.type(await screen.findByLabelText(/^Title/), 'T')
    await user.selectOptions(screen.getByLabelText(/^Severity/), 'low')
    await user.type(screen.getByLabelText(/^Description/), 'D')
    await user.type(screen.getByLabelText(/^Recommendation/), 'R')
    await waitFor(() => expect(within(screen.getByLabelText(/^Owner/)).getAllByRole('option').length).toBeGreaterThan(1))
    await user.selectOptions(screen.getByLabelText(/^Owner/), '48')
    await user.click(screen.getByRole('button', { name: 'Raise the finding' }))

    const summary = await screen.findByTestId('error-summary')
    expect(summary).toHaveTextContent('The owner must hold findings.respond in this company.')
    expect(screen.getByLabelText(/^Owner/)).toHaveAttribute('aria-invalid', 'true')
  })

  it('falls back to a typed user id when the people list needs access.read, and is restricted without findings.raise', async () => {
    const fm = makeMe(48, 'james.holloway', 'James Holloway', ['findings.read', 'findings.raise'])
    mockApi(routes(fm, { [USERS]: fail(403, 'forbidden', 'No access'), 'GET /controls?company_id=1': fail(403, 'forbidden', 'No') }))
    const view = renderApp('/audit/findings?entity=MCUK&raise=1')
    await waitFor(() => expect(screen.getByLabelText(/^Owner/)).toHaveAttribute('inputmode', 'numeric'))
    view.unmount()

    mockApi(routes(readerMe))
    renderApp('/audit/findings?entity=MCUK&raise=1')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('findings.raise')
  })
})

describe('one finding', () => {
  const ID = 'GET /audit-findings/5'

  it('lets the owner add an action (owner error shown), respond, and then lists the action', async () => {
    const user = userEvent.setup()
    let added: unknown
    let current = findingDetail(5, { allowed_actions: ['add_action', 'add_evidence'] })
    let responded = 0
    mockApi(
      routes(ownerMe, {
        [USERS]: owners,
        [ID]: () => ok(current),
        'POST /audit-findings/5/actions': ({ body }) => {
          added = body
          current = findingDetail(5, { allowed_actions: ['add_action', 'respond', 'add_evidence'], action_count: 1, open_action_count: 1, actions: [findingAction(11)] })
          return { status: 201, body: current }
        },
        'POST /audit-findings/5/respond': () => {
          responded += 1
          current = findingDetail(5, { status: 'responded', allowed_actions: ['add_action', 'add_evidence'], actions: [findingAction(11, { allowed_actions: ['complete'] })] })
          return ok(current)
        },
      }),
    )
    renderApp('/audit/findings?entity=MCUK&finding=5')

    expect(await screen.findByTestId('finding-AF-MCUK-2026-005-status')).toHaveTextContent('Open')
    expect(screen.queryByRole('button', { name: 'Respond to the finding' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Verify and close' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Add the action' }))
    expect(await screen.findByTestId('error-summary')).toHaveTextContent('Action: Describe what will be done.')

    await user.type(screen.getByLabelText(/^Action \(required\)/), 'Fix item 11')
    await waitFor(() => expect(within(screen.getByLabelText(/^Action owner/)).getAllByRole('option').length).toBeGreaterThan(1))
    await user.selectOptions(screen.getByLabelText(/^Action owner/), '48')
    await user.type(screen.getByLabelText(/^Due date/), '2026-11-20')
    await user.click(screen.getByRole('button', { name: 'Add the action' }))

    expect(await screen.findByText('Action added.')).toBeInTheDocument()
    expect(added).toEqual({ description: 'Fix item 11', owner_user_id: 48, due_date: '2026-11-20' })
    expect(screen.getByTestId('finding-action-11-status')).toHaveTextContent('Open')

    await user.click(await screen.findByRole('button', { name: 'Respond to the finding' }))
    const dialog = await screen.findByRole('dialog', { name: 'Respond to this finding?' })
    await user.click(within(dialog).getByRole('button', { name: 'Respond' }))
    expect(await screen.findByText('The finding is now responded.')).toBeInTheDocument()
    expect(responded).toBe(1)
    expect(await screen.findByTestId('finding-AF-MCUK-2026-005-status')).toHaveTextContent('Responded')
  })

  it('shows the server refusing an action owner who cannot respond (invalid_owner) on the owner field', async () => {
    const user = userEvent.setup()
    mockApi(
      routes(ownerMe, {
        [USERS]: owners,
        [ID]: ok(findingDetail(5, { allowed_actions: ['add_action'] })),
        'POST /audit-findings/5/actions': fail(422, 'invalid_owner', 'That person cannot own an action.'),
      }),
    )
    renderApp('/audit/findings?entity=MCUK&finding=5')
    await user.type(await screen.findByLabelText(/^Action \(required\)/), 'Do it')
    await waitFor(() => expect(within(screen.getByLabelText(/^Action owner/)).getAllByRole('option').length).toBeGreaterThan(1))
    await user.selectOptions(screen.getByLabelText(/^Action owner/), '48')
    await user.type(screen.getByLabelText(/^Due date/), '2026-11-20')
    await user.click(screen.getByRole('button', { name: 'Add the action' }))

    expect(await screen.findByTestId('error-summary')).toHaveTextContent('That person cannot own an action.')
    expect(screen.getByLabelText(/^Action owner/)).toHaveAttribute('aria-invalid', 'true')
  })

  it('completes an action with a note, and remediates once every action is done', async () => {
    const user = userEvent.setup()
    let sent: unknown
    let current = findingDetail(5, { status: 'responded', allowed_actions: ['add_action'], actions: [findingAction(11, { allowed_actions: ['complete'] })] })
    mockApi(
      routes(ownerMe, {
        [ID]: () => ok(current),
        'POST /audit-actions/11/complete': ({ body }) => {
          sent = body
          current = findingDetail(5, { status: 'responded', allowed_actions: ['remediate'], actions: [findingAction(11, { status: 'done', completed_by: james, completed_at: '2026-11-12T10:00:00Z', completion_note: 'Rule enforced' })] })
          return ok(current)
        },
        'POST /audit-findings/5/remediate': () => {
          current = findingDetail(5, { status: 'remediated', allowed_actions: [] })
          return ok(current)
        },
      }),
    )
    renderApp('/audit/findings?entity=MCUK&finding=5')

    await user.click(await screen.findByRole('button', { name: 'Complete action 11' }))
    const dialog = await screen.findByRole('dialog', { name: 'Complete action 11?' })
    await user.click(within(dialog).getByRole('button', { name: 'Complete the action' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Enter the completion note.')
    await user.type(within(dialog).getByLabelText(/^Completion note/), 'Rule enforced')
    await user.click(within(dialog).getByRole('button', { name: 'Complete the action' }))

    expect(await screen.findByText('The action was completed.')).toBeInTheDocument()
    expect(sent).toEqual({ note: 'Rule enforced', attachment_id: null })
    expect(await screen.findByTestId('finding-action-11-status')).toHaveTextContent('Done')

    await user.click(await screen.findByRole('button', { name: 'Declare it remediated' }))
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Declare remediated' }))
    expect(await screen.findByTestId('finding-AF-MCUK-2026-005-status')).toHaveTextContent('Remediated')
  })

  it('uploads evidence as base64 JSON, then attaches it, and refuses a wrong type before sending anything', async () => {
    const user = userEvent.setup()
    let upload: Record<string, unknown> = {}
    let attached: unknown
    const server = mockApi(
      routes(ownerMe, {
        [ID]: ok(findingDetail(5, { allowed_actions: ['add_evidence'], actions: [findingAction(11)] })),
        'POST /attachments': ({ body }) => {
          upload = body as Record<string, unknown>
          return { status: 201, body: attachment(77) }
        },
        'POST /audit-findings/5/evidence': ({ body }) => {
          attached = body
          return { status: 201, body: findingDetail(5, { allowed_actions: ['add_evidence'] }) }
        },
      }),
    )
    renderApp('/audit/findings?entity=MCUK&finding=5')
    await screen.findByRole('form', { name: 'Add evidence' })

    await user.upload(screen.getByLabelText(/^Evidence file/), new File(['MZ'], 'run.pdf', { type: 'application/pdf' }))
    expect(await screen.findByText('The content of this file is not a PDF, whatever its name says.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))
    expect(server.calls).not.toContain('POST /attachments')

    await user.upload(screen.getByLabelText(/^Evidence file/), PDF())
    await user.selectOptions(screen.getByLabelText(/^Evidence for/), '11')
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))

    expect(await screen.findByText('Evidence added.')).toBeInTheDocument()
    expect(upload).toMatchObject({ company_id: 1, filename: 'report.pdf', content_type: 'application/pdf' })
    expect(atob(upload.content_base64 as string)).toBe('%PDF-1.4 x')
    expect(attached).toEqual({ attachment_id: 77, action_id: 11 })
  })

  it('lists evidence with a download link and its hash', async () => {
    mockApi(
      routes(readerMe, {
        [ID]: ok(findingDetail(5, { evidence: [{ id: 1, action_id: null, added_by: james, added_at: '2026-11-04T10:00:00Z', attachment: { ...attachment(77), uploaded_by: 48 } }] })),
      }),
    )
    renderApp('/audit/findings?entity=MCUK&finding=5')
    const link = await screen.findByRole('link', { name: 'Download report.pdf' })
    expect(link).toHaveAttribute('href', '/api/v1/attachments/77/download')
    expect(screen.getByTestId('finding-evidence')).toHaveTextContent('b'.repeat(64))
  })

  it('lets the auditor close a remediated finding with a comment and shows a segregation-of-duties refusal', async () => {
    const user = userEvent.setup()
    let attempts = 0
    mockApi(
      routes(auditorMe, {
        [ID]: ok(findingDetail(5, { status: 'remediated', allowed_actions: ['close'] })),
        'POST /audit-findings/5/close': () => {
          attempts += 1
          return fail(403, 'segregation_of_duties', 'The closer cannot be the finding owner.')
        },
      }),
    )
    renderApp('/audit/findings?entity=MCUK&finding=5')

    await user.click(await screen.findByRole('button', { name: 'Verify and close' }))
    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText(/^Closing comment/), 'Checked the evidence')
    await user.click(within(dialog).getByRole('button', { name: 'Close the finding' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('The closer cannot be the finding owner.')
    expect(attempts).toBe(1)
  })

  it('tells an owner who is also an auditor that they cannot close their own finding, and offers no close button', async () => {
    const both = makeMe(48, 'james.holloway', 'James Holloway', ['findings.read', 'findings.respond', 'findings.close'])
    mockApi(routes(both, { [ID]: ok(findingDetail(5, { status: 'remediated', allowed_actions: ['add_evidence'] })) }))
    renderApp('/audit/findings?entity=MCUK&finding=5')

    expect(await screen.findByTestId('finding-sod-note')).toHaveTextContent('you cannot close it')
    expect(screen.queryByRole('button', { name: 'Verify and close' })).not.toBeInTheDocument()
  })

  it('shows a restricted role no actions at all', async () => {
    mockApi(routes(readerMe, { [ID]: ok(findingDetail(5, { status: 'responded', actions: [findingAction(11)] })) }))
    renderApp('/audit/findings?entity=MCUK&finding=5')

    expect(await screen.findByText('No actions are available to you on this finding right now.')).toBeInTheDocument()
    expect(within(screen.getByRole('region', { name: 'Actions' })).queryAllByRole('button')).toHaveLength(0)
    expect(screen.queryByRole('form', { name: 'Add an action' })).not.toBeInTheDocument()
    expect(screen.queryByRole('form', { name: 'Add evidence' })).not.toBeInTheDocument()
  })

  it('states a finding that belongs to another entity instead of showing it', async () => {
    mockApi(routes(readerMe, { [ID]: ok(findingDetail(5, { company_id: 2 })) }))
    renderApp('/audit/findings?entity=MCUK&finding=5')
    expect(await screen.findByTestId('wrong-entity')).toBeInTheDocument()
    expect(screen.queryByTestId('finding-AF-MCUK-2026-005-status')).not.toBeInTheDocument()
  })

  it('has no serious axe violation on a finding with actions and evidence', async () => {
    mockApi(
      routes(ownerMe, {
        [USERS]: owners,
        [ID]: ok(findingDetail(5, { status: 'responded', allowed_actions: ['add_action', 'add_evidence'], actions: [findingAction(11, { allowed_actions: ['complete'] })] })),
      }),
    )
    const view = renderApp('/audit/findings?entity=MCUK&finding=5')
    await screen.findByTestId('finding-action-11-status')
    const results = await axe.run(view.container, AXE_OPTIONS)
    expect(results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')).toEqual([])
    expect(await labelInNameProblems(view.container)).toEqual([])
  })
})
