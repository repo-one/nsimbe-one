import { useId, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { useCan } from '../../../app/permissions'
import { useMe } from '../../../app/session-context'
import { EmptyState } from '../../../components/DataState'
import { PageHeader } from '../../../components/PageHeader'
import { attachmentDownloadUrl, auditApi } from '../../../services/auditApi'
import { formatDate, formatTimestamp } from '../../../services/format'
import type { FindingAction, FindingDetail } from '../../../types/audit'
import { Chip } from '../../bank/bankUi'
import { useCompany, useDocLink, type ActionSpec, type DetailContext } from '../../documents/documentCommon'
import { ActionBar, BackLink, DetailList, DetailShell, Field, Note, ResultNotice } from '../../documents/DocumentUi'
import { ErrorSummary, FormField } from '../../documents/FormKit'
import { summaryItems, useSubmission, type FieldErrors } from '../../documents/formState'
import { sizeText } from '../auditCommon'
import { RowTable } from '../log/RowTable'
import { EvidenceFileField, NoteFileDialog } from './evidenceFile'
import { fileProblem, hasFile, uploadChosen, useChosenFile } from './evidenceUpload'
import { FINDING_STEPS, MAX_COMMENT, MAX_LONG, P_FINDINGS_CLOSE, findingLoc, ownerId } from './findingsCommon'
import { FindingStatusChip, SeverityChip } from './FindingsList'
import { OwnerField } from './OwnerField'

// ---- Add an action ---------------------------------------------------------------------------------------------------------------

function AddActionForm({ finding, onAdded }: { finding: FindingDetail; onAdded: (message: string) => void }) {
  const id = useId()
  const submission = useSubmission()
  const [description, setDescription] = useState('')
  const [owner, setOwner] = useState('')
  const [due, setDue] = useState('')
  const [errors, setErrors] = useState<FieldErrors>({})
  const fields = [
    { key: 'description', label: 'Action', id: `${id}-description` },
    { key: 'owner', label: 'Action owner', id: `${id}-owner` },
    { key: 'due_date', label: 'Due date', id: `${id}-due` },
  ]

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    const found: FieldErrors = {}
    if (description.trim() === '') found.description = 'Describe what will be done.'
    else if (description.trim().length > MAX_LONG) found.description = `Use at most ${MAX_LONG} characters.`
    if (ownerId(owner) === null) found.owner = 'Choose who will do it.'
    if (due === '') found.due_date = 'Choose the due date.'
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    const ok = await submission.run(
      async () => {
        await auditApi.addFindingAction(finding.id, { description: description.trim(), owner_user_id: ownerId(owner) as number, due_date: due })
      },
      { codeToField: { invalid_owner: 'owner' }, locToField: findingLoc },
    )
    if (ok) {
      setDescription('')
      setOwner('')
      setDue('')
      setErrors({})
      onAdded('Action added.')
    }
  }

  const problem = submission.problem
  const shown = { ...(submission.tried ? errors : {}), ...(problem?.fields ?? {}) }
  const items = summaryItems(fields, shown, problem?.message ?? null)
  return (
    <form onSubmit={onSubmit} noValidate className="space-y-3" aria-label="Add an action">
      <ErrorSummary items={items} attempt={submission.attempt} />
      <FormField id={fields[0]!.id} label="Action" required error={shown.description}>
        {(props) => <textarea {...props} className="field min-h-16 py-1" rows={2} maxLength={MAX_LONG} value={description} onChange={(event) => setDescription(event.target.value)} />}
      </FormField>
      <OwnerField id={fields[1]!.id} companyId={finding.company_id} label="Action owner" value={owner} onChange={setOwner} error={shown.owner} />
      <FormField id={fields[2]!.id} label="Due date" required error={shown.due_date}>
        {(props) => <input {...props} type="date" className="field" value={due} onChange={(event) => setDue(event.target.value)} />}
      </FormField>
      <button type="submit" className="btn-secondary" disabled={submission.busy}>
        {submission.busy ? 'Adding...' : 'Add the action'}
      </button>
    </form>
  )
}

// ---- Evidence --------------------------------------------------------------------------------------------------------------------

function AddEvidenceForm({ finding, onAdded }: { finding: FindingDetail; onAdded: (message: string) => void }) {
  const id = useId()
  const submission = useSubmission()
  const file = useChosenFile()
  const [target, setTarget] = useState('')
  const [errors, setErrors] = useState<FieldErrors>({})
  const fields = [{ key: 'file', label: 'Evidence file', id: `${id}-file` }]

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    const found: FieldErrors = {}
    if (!hasFile(file.chosen)) found.file = fileProblem(file.chosen) ?? 'Choose the file to attach.'
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    const ok = await submission.run(async () => {
      const attachmentId = (await uploadChosen(file.chosen, finding.company_id)) as number
      await auditApi.addFindingEvidence(finding.id, { attachment_id: attachmentId, action_id: target === '' ? null : Number(target) })
    })
    if (ok) {
      file.reset()
      setTarget('')
      setErrors({})
      onAdded('Evidence added.')
    }
  }

  const problem = submission.problem
  const shown = { ...(submission.tried ? errors : {}), ...(problem?.fields ?? {}) }
  const items = summaryItems(fields, shown, problem?.message ?? null)
  return (
    <form onSubmit={onSubmit} noValidate className="space-y-3" aria-label="Add evidence">
      <ErrorSummary items={items} attempt={submission.attempt} />
      <FormField id={`${id}-target`} label="Evidence for" required={false}>
        {(props) => (
          <select {...props} className="field" value={target} onChange={(event) => setTarget(event.target.value)}>
            <option value="">The finding as a whole</option>
            {finding.actions.map((action) => (
              <option key={action.id} value={String(action.id)}>
                {`Action ${action.id}: ${action.description.slice(0, 60)}`}
              </option>
            ))}
          </select>
        )}
      </FormField>
      <EvidenceFileField chosen={file.chosen} onChange={(event) => void file.onChange(event)} required error={shown.file} />
      <button type="submit" className="btn-secondary" disabled={submission.busy}>
        {submission.busy ? 'Uploading...' : 'Add evidence'}
      </button>
    </form>
  )
}

function EvidenceList({ finding }: { finding: FindingDetail }) {
  if (finding.evidence.length === 0) return <EmptyState title="No evidence yet">Evidence is attached by the owner or an action owner, and shown here with its SHA-256.</EmptyState>
  return (
    <ul className="space-y-2" aria-label="Evidence" data-testid="finding-evidence">
      {finding.evidence.map((item) => (
        <li key={item.id} className="rounded-md border border-line p-3">
          <p className="break-words font-medium">
            <a href={attachmentDownloadUrl(item.attachment.id)} download>
              {`Download ${item.attachment.filename}`}
            </a>{' '}
            <span className="meta">
              ({item.attachment.content_type}, {sizeText(item.attachment.size_bytes)})
            </span>
          </p>
          <p className="meta">
            For {item.action_id === null ? 'the finding as a whole' : `action ${item.action_id}`}. Added by {item.added_by.full_name}, {formatTimestamp(item.added_at)}
          </p>
          <p className="meta">
            SHA-256{' '}
            <span className="code break-all" style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>
              {item.attachment.sha256}
            </span>
          </p>
        </li>
      ))}
    </ul>
  )
}

// ---- Status flow -----------------------------------------------------------------------------------------------------------------

function Flow({ status }: { status: FindingDetail['status'] }) {
  const current = FINDING_STEPS.findIndex((step) => step.status === status)
  return (
    <ol className="grid gap-2 sm:grid-cols-4" aria-label="Status flow">
      {FINDING_STEPS.map((step, index) => (
        <li key={step.status} aria-current={index === current ? 'step' : undefined} className={`rounded-md border p-2 ${index === current ? 'border-accent-600 bg-sunken font-semibold' : 'border-line'}`}>
          {`${index + 1}. ${step.label}`}
          <span className="meta block font-normal">
            {index < current ? 'Done' : index === current ? 'Now' : 'Next'}: {step.who}
          </span>
        </li>
      ))}
    </ol>
  )
}

// ---- Page ------------------------------------------------------------------------------------------------------------------------

type Dialog = { kind: 'complete'; action: FindingAction } | { kind: 'close' } | null

function Content({ finding, context }: { finding: FindingDetail; context: DetailContext }) {
  const link = useDocLink()
  const company = useCompany()
  const can = useCan()
  const me = useMe()
  const [dialog, setDialog] = useState<Dialog>(null)
  const allowed = finding.allowed_actions
  const owner = finding.owner.id === me.user.id

  const specs: Record<string, ActionSpec> = {
    respond: {
      label: 'Respond to the finding',
      title: 'Respond to this finding?',
      description: 'This tells the auditor the owner has accepted the finding and has a plan: the actions listed. You can still add actions and complete them afterwards.',
      confirmLabel: 'Respond',
      variant: 'primary',
      run: async () => {
        await auditApi.respondToFinding(finding.id)
        return { message: 'The finding is now responded.' }
      },
    },
    remediate: {
      label: 'Declare it remediated',
      title: 'Declare this finding remediated?',
      description: 'Every action is done. The auditor will then check the evidence and close the finding. You cannot close your own finding.',
      confirmLabel: 'Declare remediated',
      variant: 'primary',
      run: async () => {
        await auditApi.remediateFinding(finding.id)
        return { message: 'The finding is now remediated and waits for the auditor to verify and close it.' }
      },
    },
  }

  return (
    <div className="space-y-5">
      <PageHeader title={`${finding.reference}: ${finding.title}`}>{company.code} audit finding</PageHeader>
      <BackLink to={link('/audit/findings')}>Back to the findings</BackLink>
      <ResultNotice result={context.result} />

      <section aria-labelledby="finding-summary-heading" className="panel space-y-3 p-4">
        <h2 id="finding-summary-heading">The finding</h2>
        <Flow status={finding.status} />
        <DetailList>
          <Field term="Status">
            <FindingStatusChip reference={finding.reference} status={finding.status} />
          </Field>
          <Field term="Severity">
            <SeverityChip severity={finding.severity} />
          </Field>
          <Field term="Owner">{finding.owner.full_name}</Field>
          <Field term="Raised by">
            {finding.raised_by.full_name}, {formatTimestamp(finding.raised_at)}
          </Field>
          {finding.control_id !== null ? (
            <Field term="Control">
              <Link to={link(`/audit/controls/${finding.control_id}`)}>{`Control ${finding.control_id}`}</Link>
            </Field>
          ) : null}
          {finding.control_test_id !== null ? (
            <Field term="Control test">
              <Link to={link(`/audit/controls/tests/${finding.control_test_id}`)}>{`Control test ${finding.control_test_id}`}</Link>
            </Field>
          ) : null}
          {finding.close_attempt_id !== null ? <Field term="Close attempt">{`Close attempt ${finding.close_attempt_id}`}</Field> : null}
          {finding.closed_by && finding.closed_at ? (
            <Field term="Closed by">
              {finding.closed_by.full_name}, {formatTimestamp(finding.closed_at)}
            </Field>
          ) : null}
          {finding.closing_comment ? (
            <Field term="Closing comment">
              <span className="whitespace-pre-wrap break-words">{finding.closing_comment}</span>
            </Field>
          ) : null}
        </DetailList>
        {finding.overdue ? (
          <p className="font-semibold" data-testid="finding-overdue">
            <Chip label={`${finding.overdue_action_count} overdue ${finding.overdue_action_count === 1 ? 'action' : 'actions'}`} tone="attention" />
          </p>
        ) : null}
      </section>

      {finding.status === 'remediated' && owner && can(P_FINDINGS_CLOSE) ? (
        <Note testId="finding-sod-note">You own this finding, so you cannot close it. A different auditor must verify and close it (segregation of duties, enforced by the server and the database).</Note>
      ) : null}
      {finding.status === 'closed' ? <Note tone="info">This finding is closed and frozen.</Note> : null}

      <ActionBar allowed={allowed} order={['respond', 'remediate']} specs={specs} onDone={context.done} emptyText="No actions are available to you on this finding right now.">
        {allowed.includes('close') ? (
          <button type="button" className="btn-primary" onClick={() => setDialog({ kind: 'close' })}>
            Verify and close
          </button>
        ) : null}
      </ActionBar>

      <section aria-labelledby="finding-text-heading" className="panel space-y-3 p-4">
        <h2 id="finding-text-heading">What was found</h2>
        <p className="whitespace-pre-wrap break-words" data-testid="finding-description">
          {finding.description}
        </p>
        <h3>Recommendation</h3>
        <p className="whitespace-pre-wrap break-words" data-testid="finding-recommendation">
          {finding.recommendation}
        </p>
      </section>

      <section aria-labelledby="finding-actions-heading" className="space-y-3">
        <h2 id="finding-actions-heading">Remediation actions</h2>
        {finding.actions.length === 0 ? (
          <EmptyState title="No actions yet">The owner adds the actions that fix the finding, each with an owner and a due date, then responds.</EmptyState>
        ) : (
          <RowTable<FindingAction>
            label={`Actions of ${finding.reference}`}
            testId="finding-actions"
            rows={finding.actions}
            rowKey={(action) => action.id}
            columns={[
              { key: 'description', header: 'Action', rowHeader: true, cell: (action) => <span className="whitespace-pre-wrap break-words">{action.description}</span> },
              { key: 'owner', header: 'Owner', cell: (action) => action.owner.full_name },
              { key: 'due', header: 'Due', cell: (action) => formatDate(action.due_date) },
              {
                key: 'status',
                header: 'Status',
                cell: (action) => (
                  <span data-testid={`finding-action-${action.id}-status`}>
                    {action.status === 'done' ? 'Done' : action.overdue ? 'Open, overdue' : 'Open'}
                    {action.status === 'done' && action.completed_by && action.completed_at ? <span className="meta block">{`${action.completed_by.full_name}, ${formatTimestamp(action.completed_at)}`}</span> : null}
                    {action.completion_note ? <span className="meta block">{action.completion_note}</span> : null}
                  </span>
                ),
              },
              {
                key: 'do',
                header: 'Next',
                cell: (action) =>
                  action.allowed_actions.includes('complete') ? (
                    <button type="button" className="btn-secondary" onClick={() => setDialog({ kind: 'complete', action })} aria-label={`Complete action ${action.id}`}>
                      Complete
                    </button>
                  ) : (
                    <span className="meta">No action</span>
                  ),
              },
            ]}
          />
        )}
        {allowed.includes('add_action') ? (
          <div className="panel p-4">
            <h3>Add an action</h3>
            <p className="meta mb-3">Only the owner of the finding adds actions. The action owner must be able to respond to findings in this entity.</p>
            <AddActionForm finding={finding} onAdded={context.done} />
          </div>
        ) : null}
      </section>

      <section aria-labelledby="finding-evidence-heading" className="space-y-3">
        <h2 id="finding-evidence-heading">Evidence</h2>
        <EvidenceList finding={finding} />
        {allowed.includes('add_evidence') ? (
          <div className="panel p-4">
            <h3>Add evidence</h3>
            <AddEvidenceForm finding={finding} onAdded={context.done} />
          </div>
        ) : null}
      </section>

      {dialog?.kind === 'complete' ? (
        <NoteFileDialog
          title={`Complete action ${dialog.action.id}?`}
          description="A completion note is required. An evidence file is optional."
          confirmLabel="Complete the action"
          noteLabel="Completion note"
          noteHint={`What was done. Up to ${MAX_LONG} characters.`}
          maxLength={MAX_LONG}
          companyId={finding.company_id}
          onCancel={() => setDialog(null)}
          onSubmit={async (note, attachmentId) => {
            await auditApi.completeFindingAction(dialog.action.id, { note, attachment_id: attachmentId ?? null })
            setDialog(null)
            context.done('The action was completed.')
          }}
        />
      ) : null}
      {dialog?.kind === 'close' ? (
        <NoteFileDialog
          title={`Verify and close ${finding.reference}?`}
          description="Closing freezes the finding. You confirm the actions are done and the evidence supports it. The owner cannot close their own finding."
          confirmLabel="Close the finding"
          noteLabel="Closing comment"
          noteHint={`What you checked. Up to ${MAX_COMMENT} characters.`}
          maxLength={MAX_COMMENT}
          companyId={finding.company_id}
          onCancel={() => setDialog(null)}
          onSubmit={async (note, attachmentId) => {
            await auditApi.closeFinding(finding.id, { comment: note, attachment_id: attachmentId ?? null })
            setDialog(null)
            context.done(`${finding.reference} was closed.`)
          }}
        />
      ) : null}
    </div>
  )
}

/** One finding with its actions, evidence and the actions the server allows. */
export function FindingDetailView({ id }: { id: number }) {
  return (
    <DetailShell<FindingDetail> id={id} what="finding" load={(findingId, signal) => auditApi.finding(findingId, signal)}>
      {(finding, context) => <Content finding={finding} context={context} />}
    </DetailShell>
  )
}
