import { useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import { useMe } from '../../app/session-context'
import { EmptyState, ResourceView } from '../../components/DataState'
import { AlertIcon, CheckIcon, PencilIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { PeriodStatus } from '../../components/PeriodStatus'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { formatDate, formatTimestamp } from '../../services/format'
import { asJournalRejection, glApi, reasonsFromError } from '../../services/glApi'
import type { Journal, JournalAction } from '../../types/gl'
import { ConfirmDialog, JournalLinesTable, JournalSource, JournalStatusBadge, RejectionReasons, WrongEntity } from './GlUi'
import { TYPE_LABEL, useCurrencyFor, useGlCompany, useGlLink } from './glCommon'
import { signedImbalance } from './journalForm'

const ACTION_LABEL: Record<Exclude<JournalAction, 'edit'>, string> = {
  submit: 'Submit for approval',
  approve: 'Approve',
  reject: 'Reject',
  post: 'Post to ledger',
  reverse: 'Reverse',
}

type DialogAction = Exclude<JournalAction, 'edit'>

interface ActionDialogProps {
  action: DialogAction
  journal: Journal
  onCancel: () => void
  onDone: (message: string, navigateTo?: number) => void
  onRejected: (message: string) => void
}

function ActionDialog({ action, journal, onCancel, onDone, onRejected }: ActionDialogProps) {
  const [reason, setReason] = useState('')
  const [glDate, setGlDate] = useState(journal.gl_date)
  const [reasonInvalid, setReasonInvalid] = useState(false)
  const name = journal.display_number

  async function confirm() {
    try {
      if (action === 'reject') {
        const text = reason.trim()
        if (text.length < 3 || text.length > 500) {
          setReasonInvalid(true)
          throw new Error('Give a reason of 3 to 500 characters.')
        }
        await glApi.reject(journal.id, text)
        onDone(`Journal ${name} rejected.`)
      } else if (action === 'reverse') {
        const text = reason.trim()
        if (glDate === '') throw new Error('Enter the GL date for the reversal.')
        if (text.length < 3 || text.length > 500) {
          setReasonInvalid(true)
          throw new Error('Give a reason of 3 to 500 characters.')
        }
        const reversal = await glApi.reverse(journal.id, glDate, text)
        onDone(`Reversal ${reversal.display_number} created and awaiting approval.`, reversal.id)
      } else if (action === 'submit') {
        const updated = await glApi.submit(journal.id)
        onDone(`Journal ${updated.display_number} submitted for approval.`)
      } else if (action === 'approve') {
        const updated = await glApi.approve(journal.id)
        onDone(`Journal ${updated.display_number} approved.`)
      } else {
        const updated = await glApi.post(journal.id)
        onDone(`Journal ${updated.display_number} posted to the ledger.`)
      }
    } catch (error) {
      const rejected = asJournalRejection(error)
      if (rejected && action !== 'reverse') {
        onRejected(`Journal ${name} was rejected by validation. See the reasons below.`)
        return
      }
      if (action === 'reverse') {
        const reasons = reasonsFromError(error)
        if (reasons.length > 0) {
          const base = error instanceof Error ? error.message : 'The reversal was not created.'
          throw new Error(`${base} ${reasons.map((reason) => reason.message).join(' ')}`, { cause: error })
        }
      }
      if (error instanceof Error) throw error
      throw new Error('That did not work. Try again.', { cause: error })
    }
  }

  const copy: Record<DialogAction, { title: string; description: string; confirm: string }> = {
    submit: {
      title: `Submit ${name} for approval?`,
      description: 'The server validates the journal. If it fails validation it is rejected and cannot be reopened.',
      confirm: 'Submit for approval',
    },
    approve: {
      title: `Approve ${name}?`,
      description: 'You are confirming that you have reviewed this journal. It is validated again on approval.',
      confirm: 'Approve',
    },
    reject: {
      title: `Reject ${name}?`,
      description: 'A rejected journal is closed. The preparer will see your reason.',
      confirm: 'Reject journal',
    },
    post: {
      title: `Post ${name} to the ledger?`,
      description: 'Posting creates immutable ledger entries. A posted journal can only be corrected by a reversal.',
      confirm: 'Post to ledger',
    },
    reverse: {
      title: `Reverse ${name}?`,
      description: 'This creates a reversal journal with the sides swapped. It goes through approval and posting itself.',
      confirm: 'Create reversal',
    },
  }
  const { title, description, confirm: confirmLabel } = copy[action]

  return (
    <ConfirmDialog title={title} description={description} confirmLabel={confirmLabel} onConfirm={confirm} onCancel={onCancel}>
      {action === 'reverse' ? (
        <div>
          <label htmlFor="reverse-date" className="label">
            Reversal GL date
          </label>
          <input id="reverse-date" type="date" className="field" value={glDate} onChange={(event) => setGlDate(event.target.value)} />
        </div>
      ) : null}
      {action === 'reject' || action === 'reverse' ? (
        <div>
          <label htmlFor="action-reason" className="label">
            Reason
          </label>
          <textarea
            id="action-reason"
            className="field min-h-20 py-1"
            rows={3}
            maxLength={500}
            aria-required="true"
            aria-invalid={reasonInvalid ? true : undefined}
            aria-describedby="action-reason-hint"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
          <p id="action-reason-hint" className="meta mt-1">
            Required: 3 to 500 characters.
          </p>
        </div>
      ) : null}
    </ConfirmDialog>
  )
}

function Field({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="contents">
      <dt className="meta">{term}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  )
}

/** `focus`: move keyboard focus to the status line when it appears (the dialog that was open has gone). */
type Result = { tone: 'ok' | 'error'; message: string; focus?: boolean } | null

interface JournalViewProps {
  journal: Journal
  result: Result
  setResult: (result: Result) => void
  onChanged: () => void
}

function JournalView({ journal, result, setResult, onChanged }: JournalViewProps) {
  const currency = useCurrencyFor()(journal.currency_code)
  const me = useMe()
  const link = useGlLink()
  const navigate = useNavigate()
  const { announce } = useAnnouncer()
  const [dialog, setDialog] = useState<DialogAction | null>(null)

  const allowed = journal.allowed_actions
  const actions = (Object.keys(ACTION_LABEL) as DialogAction[]).filter((action) => allowed.includes(action))
  const preparedByMe = me.user.id === journal.prepared_by.id
  const showSod = preparedByMe && journal.status === 'pending_approval'
  const imbalance = signedImbalance(journal.imbalance_minor, journal)

  function done(message: string, navigateTo?: number) {
    setDialog(null)
    setResult({ tone: 'ok', message, focus: true })
    announce(message)
    if (navigateTo !== undefined) void navigate(link(`/gl/journals/${navigateTo}`), { state: { notice: message } })
    else onChanged()
  }
  function rejected(message: string) {
    setDialog(null)
    setResult({ tone: 'error', message, focus: true })
    announce(message)
    onChanged()
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="code text-lg" data-testid="journal-number">
          {journal.display_number}
        </h2>
        <JournalStatusBadge status={journal.status} />
      </div>

      {result ? (
        <p
          ref={(node) => {
            // After an action the dialog is gone; focus the status line rather than the unmounted opener.
            if (node && result.focus && node.dataset.focused !== 'true') {
              node.dataset.focused = 'true'
              node.focus()
            }
          }}
          tabIndex={-1}
          role="status"
          className={`flex items-start gap-2 rounded-md border p-3 ${
            result.tone === 'ok' ? 'border-ok-700 bg-ok-50 text-ok-700' : 'border-danger-700 bg-danger-50 text-danger-700'
          }`}
        >
          {result.tone === 'ok' ? <CheckIcon className="mt-0.5 size-5" /> : <AlertIcon className="mt-0.5 size-5" />}
          {result.message}
        </p>
      ) : null}

      {showSod ? (
        <p role="note" className="flex items-start gap-2 rounded-md border border-warn-700 bg-warn-50 p-3 text-warn-700">
          <AlertIcon className="mt-0.5 size-5" />
          You prepared this journal; another approver must approve it.
        </p>
      ) : null}

      {journal.status === 'rejected' ? (
        <section aria-labelledby="rejection-heading" className="panel border-danger-700 bg-danger-50 p-4 text-danger-700">
          <h2 id="rejection-heading">
            {journal.rejection_source === 'approver' ? 'Rejected by an approver' : 'Rejected by validation'}
          </h2>
          <div className="mt-2">
            <RejectionReasons reasons={journal.rejection_reasons} imbalanceMinor={imbalance} currency={currency} />
          </div>
        </section>
      ) : null}

      <section aria-label="Actions" className="flex flex-wrap items-center gap-2">
        {allowed.includes('edit') ? (
          <Link to={link(`/gl/journals/${journal.id}/edit`)} className="btn-secondary no-underline">
            <PencilIcon />
            Edit draft
          </Link>
        ) : null}
        {actions.map((action) => (
          <button
            key={action}
            type="button"
            className={action === 'approve' || action === 'post' || action === 'submit' ? 'btn-primary' : 'btn-secondary'}
            onClick={() => setDialog(action)}
          >
            {ACTION_LABEL[action]}
          </button>
        ))}
        {actions.length === 0 && !allowed.includes('edit') ? (
          <p className="meta">No actions are available to you on this journal right now.</p>
        ) : null}
        {journal.status === 'posted' ? (
          <Link to={link('/gl/trial-balance', { as_at: journal.gl_date })}>View trial balance as at {formatDate(journal.gl_date)}</Link>
        ) : null}
      </section>

      <section aria-labelledby="journal-details" className="panel p-4 max-md:p-3">
        <h2 id="journal-details">Details</h2>
        <dl className="mt-3 grid gap-x-6 gap-y-2 sm:grid-cols-[max-content_1fr]">
          <Field term="Source">
            <JournalSource journal={journal} />
          </Field>
          <Field term="Type">{TYPE_LABEL[journal.journal_type] ?? journal.journal_type}</Field>
          <Field term="GL date">
            <span className="num">{formatDate(journal.gl_date)}</span>
          </Field>
          <Field term="Period">
            <span className="inline-flex flex-wrap items-center gap-2">
              {journal.period.name}
              <PeriodStatus status={journal.period.status} />
            </span>
          </Field>
          <Field term="Description">{journal.description}</Field>
          {journal.reference ? <Field term="Reference">{journal.reference}</Field> : null}
          <Field term="Prepared by">
            {journal.prepared_by.full_name}, {formatTimestamp(journal.prepared_at)}
          </Field>
          {journal.submitted_at ? <Field term="Submitted">{formatTimestamp(journal.submitted_at)}</Field> : null}
          {journal.approved_by ? (
            <Field term="Approved by">
              {journal.approved_by.full_name}
              {journal.approved_at ? `, ${formatTimestamp(journal.approved_at)}` : ''}
            </Field>
          ) : null}
          {journal.posted_by ? (
            <Field term="Posted by">
              {journal.posted_by.full_name}
              {journal.posted_at ? `, ${formatTimestamp(journal.posted_at)}` : ''}
            </Field>
          ) : null}
          {journal.rejected_at ? (
            <Field term="Rejected">
              {journal.rejected_by ? `${journal.rejected_by.full_name}, ` : 'By validation, '}
              {formatTimestamp(journal.rejected_at)}
            </Field>
          ) : null}
          {journal.reverses ? (
            <Field term="Reverses">
              <Link to={link(`/gl/journals/${journal.reverses.id}`)}>{journal.reverses.journal_number ?? `Journal ${journal.reverses.id}`}</Link>
            </Field>
          ) : null}
          {journal.reversed_by ? (
            <Field term="Reversed by">
              <Link to={link(`/gl/journals/${journal.reversed_by.id}`)}>
                {journal.reversed_by.journal_number ?? `Journal ${journal.reversed_by.id}`}
              </Link>
            </Field>
          ) : null}
          {journal.reversal_reason ? <Field term="Reversal reason">{journal.reversal_reason}</Field> : null}
        </dl>
      </section>

      <JournalLinesTable journal={journal} currency={currency} />

      {dialog ? <ActionDialog action={dialog} journal={journal} onCancel={() => setDialog(null)} onDone={done} onRejected={rejected} /> : null}
    </div>
  )
}

function JournalBody({ id }: { id: number }) {
  const company = useGlCompany()
  const location = useLocation()
  const journal = useResource(`journal:${id}`, (signal) => glApi.journal(id, signal))
  // Held here so the result message survives the refetch that follows an action.
  const [result, setResult] = useState<Result>(() => {
    const notice = (location.state as { notice?: string } | null)?.notice
    return notice ? { tone: 'ok', message: notice, focus: true } : null
  })
  return (
    <ResourceView resource={journal} what="the journal">
      {(data) =>
        data.company_id !== company.id ? (
          <WrongEntity journalCompanyId={data.company_id} journalId={data.id} />
        ) : (
          <JournalView journal={data} result={result} setResult={setResult} onChanged={journal.retry} />
        )
      }
    </ResourceView>
  )
}

export function JournalDetailPage() {
  const params = useParams()
  const id = Number(params.id)
  const link = useGlLink()
  return (
    <>
      <PageHeader title="Journal">
        <Link to={link('/gl/journals')}>Back to journals</Link>
      </PageHeader>
      <RequirePermission permission="gl.journals.read" what="journals">
        {Number.isInteger(id) && id > 0 ? (
          <JournalBody key={id} id={id} />
        ) : (
          <EmptyState title="Journal not found">There is no journal at this address.</EmptyState>
        )}
      </RequirePermission>
    </>
  )
}
