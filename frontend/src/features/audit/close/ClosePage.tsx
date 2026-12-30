import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { useCan } from '../../../app/permissions'
import { AlertIcon, LockIcon } from '../../../components/icons'
import { ResourceView } from '../../../components/DataState'
import { PageHeader } from '../../../components/PageHeader'
import { RequirePermission } from '../../../components/RequirePermission'
import { useAnnouncer } from '../../../hooks/useAnnouncer'
import { useResource } from '../../../hooks/useResource'
import { formatDate, formatTimestamp, plural } from '../../../services/format'
import { auditApi } from '../../../services/auditApi'
import type { CloseAttempt, CloseAttemptResponse, ClosePage as ClosePageData, ControlOutcome } from '../../../types/audit'
import { useCompany, useDocLink, type ActionSpec, type DetailResult } from '../../documents/documentCommon'
import { ActionBar, Note, ResultNotice } from '../../documents/DocumentUi'
import { FIX_LINK, P_CONTROLS_READ, P_PERIODS_CLOSE, hasMeasured, useNumberParam } from '../auditCommon'
import { MeasuredValues, PeriodPicker, PeriodStatusWord, ResultChip } from '../auditUi'

/** Failing control codes in words: "CC6 and CC8", "CC6, CC8 and CC9". */
function codesText(codes: readonly string[]): string {
  if (codes.length <= 1) return codes.join('')
  return `${codes.slice(0, -1).join(', ')} and ${codes[codes.length - 1]}`
}

const attemptSentence = (attempt: Pick<CloseAttempt, 'attempt_number' | 'result' | 'failing_controls'>): string =>
  attempt.result === 'passed'
    ? `Attempt ${attempt.attempt_number} passed: every control passed and the period is closed.`
    : `Attempt ${attempt.attempt_number} was blocked by ${codesText(attempt.failing_controls)}. The period stays open.`

// ---- The checklist ---------------------------------------------------------------------------------------------------------------

function ControlCard({ control }: { control: ControlOutcome }) {
  const link = useDocLink()
  const fix = FIX_LINK[control.code]
  const id = `close-control-${control.code}`
  return (
    <li className="panel min-w-0 p-3" data-testid={id}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="min-w-0 break-words">
          <span className="code">{control.code}</span> <span data-testid={`${id}-name`}>{control.name}</span>
        </h3>
        <ResultChip result={control.status} testId={`${id}-status`} />
      </div>
      <dl className="mt-2 grid gap-x-4 gap-y-1 sm:grid-cols-[max-content_1fr]">
        <dt className="meta">Pass condition</dt>
        <dd data-testid={`${id}-condition`} className="min-w-0 break-words font-medium">
          {control.pass_condition ?? 'Not stated'}
        </dd>
        {control.message ? (
          <>
            <dt className="meta">Result</dt>
            <dd className="min-w-0 break-words">{control.message}</dd>
          </>
        ) : null}
        <dt className="meta">Owner and due</dt>
        <dd>
          {control.owner_role_code ? `Owner role ${control.owner_role_code}` : 'No owner role'}
          {control.due_working_day !== null ? `, due on working day ${control.due_working_day}` : ''}
        </dd>
      </dl>
      <div className="mt-2">
        <p className="meta">Measured now from the ledger</p>
        <MeasuredValues measured={control.measured} testId={`${id}-measured`} />
      </div>
      {!control.passed && fix ? (
        <p className="mt-2">
          <Link to={link(fix.path)}>{fix.label}</Link>
        </p>
      ) : null}
    </li>
  )
}

function Checklist({ controls }: { controls: readonly ControlOutcome[] }) {
  if (controls.length === 0) {
    return (
      <Note testId="close-no-controls">No active close controls are registered for this entity, so nothing can pass and the period cannot be closed here.</Note>
    )
  }
  return (
    <ul className="space-y-3" aria-label="Close controls">
      {controls.map((control) => (
        <ControlCard key={control.code} control={control} />
      ))}
    </ul>
  )
}

// ---- Attempts and sign-offs -----------------------------------------------------------------------------------------------------

function AttemptItem({ attempt }: { attempt: CloseAttempt }) {
  const id = `close-attempt-${attempt.attempt_number}`
  return (
    <li className="panel min-w-0 p-3" data-testid={id}>
      <h3>Attempt {attempt.attempt_number}</h3>
      <dl className="mt-2 grid gap-x-4 gap-y-1 sm:grid-cols-[max-content_1fr]">
        <dt className="meta">Result</dt>
        <dd>
          <ResultChip result={attempt.result} testId={`${id}-result`} />
        </dd>
        <dt className="meta">Failing controls</dt>
        <dd data-testid={`${id}-failing`} className="font-medium">
          {attempt.failing_controls.length === 0 ? 'None' : attempt.failing_controls.join(', ')}
        </dd>
        <dt className="meta">Attempted by</dt>
        <dd>
          {attempt.attempted_by.full_name}, {formatTimestamp(attempt.attempted_at)}
        </dd>
      </dl>
      <details className="mt-2">
        <summary className="cursor-pointer font-medium">Results of {plural(attempt.controls.length, 'control')} at this attempt</summary>
        <ul className="mt-2 space-y-2">
          {attempt.controls.map((control) => (
            <li key={control.code} className="rounded-md border border-line p-2" data-testid={`${id}-control-${control.code}`}>
              <p className="flex flex-wrap items-center gap-2 font-semibold">
                <span className="code">{control.code}</span> {control.name}
                <ResultChip result={control.status} />
              </p>
              {hasMeasured(control.measured) ? (
                <div className="mt-1">
                  <MeasuredValues measured={control.measured} testId={`${id}-control-${control.code}-measured`} />
                </div>
              ) : null}
            </li>
          ))}
        </ul>
      </details>
    </li>
  )
}

// ---- The page -----------------------------------------------------------------------------------------------------------------

function OutcomePanel({ outcome }: { outcome: CloseAttemptResponse }) {
  const failing = outcome.controls.filter((control) => !control.passed)
  return (
    <section
      aria-labelledby="close-result-heading"
      data-testid="close-result"
      role={outcome.result === 'blocked' ? 'alert' : 'status'}
      tabIndex={-1}
      ref={(node) => {
        if (node && node.dataset.focused !== 'true') {
          node.dataset.focused = 'true'
          node.focus()
        }
      }}
      className={`rounded-md border p-3 ${outcome.result === 'blocked' ? 'border-danger-700 bg-danger-50' : 'border-ok-700 bg-ok-50'}`}
    >
      <h2 id="close-result-heading" className="flex items-center gap-2">
        {outcome.result === 'blocked' ? <AlertIcon className="size-5" /> : <LockIcon className="size-5" />}
        {outcome.result === 'blocked' ? `Close blocked (attempt ${outcome.attempt.attempt_number})` : `Period closed (attempt ${outcome.attempt.attempt_number})`}
      </h2>
      <p className="mt-1">{attemptSentence(outcome.attempt)}</p>
      {failing.length > 0 ? (
        <ul className="mt-2 list-disc space-y-1 pl-5" data-testid="close-result-failing">
          {failing.map((control) => (
            <li key={control.code}>
              <span className="font-semibold">
                {control.code} {control.name}
              </span>
              : {control.message ?? `condition not met (${control.pass_condition ?? 'see the checklist'})`}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}

interface Held {
  outcome: CloseAttemptResponse | null
  setOutcome: (outcome: CloseAttemptResponse | null) => void
  result: DetailResult
  setResult: (result: DetailResult) => void
}

/** The attempt result and the status line live above the page's loading state, so the reload after an action does not erase them. */
function CloseContent({ data, reload, held }: { data: ClosePageData; reload: () => void; held: Held }) {
  const company = useCompany()
  const can = useCan()
  const { announce } = useAnnouncer()
  const { outcome, setOutcome, result, setResult } = held
  const attempted = useRef(false)
  const { period } = data
  const closed = period.status === 'closed'
  const failing = data.evaluation.failing_controls

  const specs: Record<string, ActionSpec> = {
    attempt_close: {
      label: 'Attempt close',
      title: `Attempt to close ${period.name} for ${company.code}?`,
      description: `This checks all ${plural(data.evaluation.controls.length, 'close control')} against the ledger as it stands now. If every control passes, ${period.name} is closed and journals dated in it are rejected. If one fails, the period stays open and the failing controls are listed. The close posts no journal.`,
      confirmLabel: 'Attempt close',
      variant: 'primary',
      run: async () => {
        const response = await auditApi.attemptClose(company.id, period.id)
        attempted.current = true
        setOutcome(response)
        return { message: attemptSentence(response.attempt) }
      },
    },
    reopen: {
      label: 'Reopen period',
      title: `Reopen ${period.name} for ${company.code}?`,
      description: 'Reopening lets the period accept journals again. It is recorded with your name and the reason, the attempt history is kept, and it cannot be done by the person who closed the period.',
      confirmLabel: 'Reopen period',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await auditApi.reopenPeriod(period.id, values.reason ?? '')
        attempted.current = false
        setOutcome(null)
        return { message: `${period.name} was reopened. The reason is recorded.` }
      },
    },
  }

  const closing = data.allowed_actions.includes('attempt_close')
  const noButtonReason = (() => {
    if (data.allowed_actions.length > 0) return null
    if (period.status === 'future') return 'A future period cannot be closed.'
    if (period.status === 'open') {
      return can(P_PERIODS_CLOSE)
        ? 'The close is not available now: an earlier period of this entity is still open and periods close in order.'
        : 'You can read the checklist and the history. Closing a period needs the periods.close permission, which your role does not include here.'
    }
    return 'This period is closed. Reopening is for a Finance Director or Group Finance Director who did not close it, and only for the latest closed period.'
  })()

  return (
    <div className="space-y-5">
      <section aria-labelledby="close-status-heading" className="panel space-y-2 p-4">
        <h2 id="close-status-heading">Status of {period.name}</h2>
        <p className="flex flex-wrap items-center gap-2">
          <PeriodStatusWord status={period.status} testId="close-period-status" />
          <span className="meta">
            {formatDate(period.start_date)} to {formatDate(period.end_date)}
          </span>
        </p>
        {closed ? (
          <p className="flex items-start gap-2 rounded-md border border-ok-700 bg-ok-50 p-3 text-ok-700" data-testid="close-closed-banner">
            <LockIcon className="mt-0.5 size-5" />
            <span>
              {period.name} is closed
              {data.closed_by ? ` by ${data.closed_by.full_name}` : ''}
              {period.closed_at ? ` on ${formatTimestamp(period.closed_at)}` : ''}. Journals dated in this period are rejected.
            </span>
          </p>
        ) : period.status === 'open' ? (
          <p data-testid="close-live-summary">
            {data.evaluation.passed
              ? `Every one of the ${plural(data.evaluation.controls.length, 'control')} passes against the live ledger now.`
              : `${failing.length} of ${plural(data.evaluation.controls.length, 'control')} fail against the live ledger now: ${codesText(failing)}.`}
          </p>
        ) : null}
      </section>

      <ResultNotice result={outcome ? null : result} />
      {outcome ? <OutcomePanel key={outcome.attempt.id} outcome={outcome} /> : null}

      <ActionBar
        allowed={data.allowed_actions}
        order={['attempt_close', 'reopen']}
        specs={specs}
        emptyText=""
        onDone={(message) => {
          // After an attempt the result panel takes focus; after a reopen the status line does.
          setResult({ tone: 'ok', message, focus: !attempted.current })
          announce(message)
          reload()
        }}
      >
        <button type="button" className="btn-secondary" onClick={reload}>
          Refresh the live check
        </button>
      </ActionBar>
      {noButtonReason ? <p className="meta" data-testid="close-no-action">{noButtonReason}</p> : null}
      {closing && failing.length > 0 ? <p className="meta">Attempting the close now will be blocked while {codesText(failing)} fail, and the attempt is recorded.</p> : null}

      <section aria-labelledby="close-checklist-heading" className="space-y-3">
        <h2 id="close-checklist-heading">Close checklist</h2>
        <p className="meta">
          {closed
            ? 'Evaluated against the ledger as it stands now, after the close.'
            : 'Each control is evaluated against the live ledger when the page loads. Nothing here is a stored pass.'}
        </p>
        <Checklist controls={data.evaluation.controls} />
      </section>

      <section aria-labelledby="close-attempts-heading" className="space-y-3">
        <h2 id="close-attempts-heading">Attempt history</h2>
        {data.attempts.length === 0 ? (
          <p className="meta" data-testid="close-no-attempts">
            No close has been attempted for this period.
          </p>
        ) : (
          <ul className="space-y-3" aria-label="Close attempts">
            {data.attempts.map((attempt) => (
              <AttemptItem key={attempt.id} attempt={attempt} />
            ))}
          </ul>
        )}
      </section>

      {data.signoffs.length > 0 ? (
        <section aria-labelledby="close-signoffs-heading" className="space-y-2">
          <h2 id="close-signoffs-heading">Close and reopen sign-offs</h2>
          <ul className="space-y-1" data-testid="close-signoffs">
            {data.signoffs.map((signoff) => (
              <li key={signoff.id}>
                <span className="font-semibold">{signoff.action === 'closed' ? 'Closed' : 'Reopened'}</span> by {signoff.by.full_name} on {formatTimestamp(signoff.at)}
                {signoff.action === 'reopened' && signoff.reason ? `. Reason: ${signoff.reason}` : ''}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {data.labels.length > 0 ? (
        <Note tone="info" testId="close-labels">
          {data.labels.join(' ')}
        </Note>
      ) : null}
    </div>
  )
}

function CloseBody({ periodId }: { periodId: number }) {
  const company = useCompany()
  const resource = useResource(`close:${company.id}:${periodId}`, (signal) => auditApi.closePage(company.id, periodId, signal))
  const [outcome, setOutcome] = useState<CloseAttemptResponse | null>(null)
  const [result, setResult] = useState<DetailResult>(null)
  return (
    <ResourceView resource={resource} what="the period close" rows={9}>
      {(data) => <CloseContent data={data} reload={resource.retry} held={{ outcome, setOutcome, result, setResult }} />}
    </ResourceView>
  )
}

/** `/audit/close?entity=MCUK&period=<id>`: the close checklist, attempt history and the close and reopen actions. */
export function ClosePage() {
  const [requested, setRequested] = useNumberParam('period')
  return (
    <RequirePermission permission={P_CONTROLS_READ} what="the period close">
      <PageHeader title="Period close">
        A period closes only when every close control passes against the live ledger. Each attempt, blocked or passed, is stored with the measured values and written to the audit log.
      </PageHeader>
      <div className="space-y-4">
        <PeriodPicker requested={requested} onChange={setRequested}>
          {(period) => <CloseBody key={period.id} periodId={period.id} />}
        </PeriodPicker>
      </div>
    </RequirePermission>
  )
}
