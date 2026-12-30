import { useId, useState, type ChangeEvent, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { useCan } from '../../../app/permissions'
import { useMe } from '../../../app/session-context'
import { EmptyState } from '../../../components/DataState'
import { PageHeader } from '../../../components/PageHeader'
import { RequirePermission } from '../../../components/RequirePermission'
import { auditApi, attachmentDownloadUrl } from '../../../services/auditApi'
import { formatTimestamp } from '../../../services/format'
import type { ControlTestDetail } from '../../../types/audit'
import { entityLink, useCompany, useDocLink, type ActionSpec, type DetailContext } from '../../documents/documentCommon'
import { ActionBar, BackLink, DetailList, DetailShell, Field, Note, ResultNotice } from '../../documents/DocumentUi'
import { ErrorSummary, FormField } from '../../documents/FormKit'
import { summaryItems, useSubmission, type FieldErrors } from '../../documents/formState'
import {
  ACCESS_REVIEW_CODE,
  EVIDENCE_ACCEPT,
  EVIDENCE_HINT,
  P_CONTROLS_READ,
  P_CONTROLS_SIGNOFF,
  checkEvidenceFile,
  readFileBase64,
  readFileHead,
  sizeText,
} from '../auditCommon'
import { ResultChip, TestStatusChip } from '../auditUi'

// ---- Evidence --------------------------------------------------------------------------------------------------------------------

type FileState = { file: File; contentType: string } | { problem: string } | null

function EvidenceForm({ test, onAdded }: { test: ControlTestDetail; onAdded: (message: string) => void }) {
  const id = useId()
  const submission = useSubmission()
  const [description, setDescription] = useState('')
  const [snapshot, setSnapshot] = useState(false)
  const [chosen, setChosen] = useState<FileState>(null)
  const [errors, setErrors] = useState<FieldErrors>({})
  const fields = [
    { key: 'description', label: 'Description', id: `${id}-description` },
    { key: 'file', label: 'Evidence file', id: `${id}-file` },
  ]
  const accessReview = test.control_code === ACCESS_REVIEW_CODE

  async function onFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    if (!file) {
      setChosen(null)
      return
    }
    const head = await readFileHead(file)
    const check = checkEvidenceFile(file, head)
    setChosen(check.ok ? { file, contentType: check.contentType } : { problem: check.error })
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    const found: FieldErrors = {}
    const text = description.trim()
    if (text === '') found.description = 'Describe what this evidence shows.'
    else if (text.length > 500) found.description = 'Use at most 500 characters.'
    if (chosen && 'problem' in chosen) found.file = chosen.problem
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    const ok = await submission.run(async () => {
      let attachmentId: number | undefined
      if (chosen && 'file' in chosen && !snapshot) {
        const attachment = await auditApi.uploadAttachment({
          company_id: test.company_id,
          filename: chosen.file.name,
          content_type: chosen.contentType,
          content_base64: await readFileBase64(chosen.file),
        })
        attachmentId = attachment.id
      }
      await auditApi.addControlTestEvidence(test.id, { description: text, attachment_id: attachmentId ?? null, system_snapshot: snapshot })
    })
    if (ok) {
      setDescription('')
      setSnapshot(false)
      setChosen(null)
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
      <FormField id={fields[0]!.id} label="Description" required hint="What the evidence shows, for example the report or screenshot and its date." error={shown.description}>
        {(props) => <textarea {...props} className="field min-h-16 py-1" rows={2} maxLength={500} value={description} onChange={(event) => setDescription(event.target.value)} />}
      </FormField>
      {accessReview ? (
        <label className="flex items-start gap-2" data-testid="evidence-snapshot">
          <input type="checkbox" className="mt-1" checked={snapshot} onChange={(event) => setSnapshot(event.target.checked)} />
          <span>Attach the live access and segregation-of-duties report of this entity, taken now (as a text file with its SHA-256).</span>
        </label>
      ) : null}
      <FormField id={fields[1]!.id} label="Evidence file" required={false} hint={EVIDENCE_HINT} error={shown.file}>
        {(props) => <input {...props} type="file" className="field" accept={EVIDENCE_ACCEPT} disabled={snapshot} onChange={(event) => void onFile(event)} />}
      </FormField>
      {chosen && 'file' in chosen && !snapshot ? (
        <p className="meta" data-testid="evidence-file-ok">
          {chosen.file.name}, {sizeText(chosen.file.size)}, accepted as {chosen.contentType}. The server checks it again when it is uploaded.
        </p>
      ) : null}
      <button type="submit" className="btn-secondary" disabled={submission.busy}>
        {submission.busy ? 'Uploading...' : 'Add evidence'}
      </button>
    </form>
  )
}

function EvidenceList({ test }: { test: ControlTestDetail }) {
  if (test.evidence.length === 0) {
    return <EmptyState title="No evidence yet">A test cannot be submitted for sign-off without at least one piece of evidence.</EmptyState>
  }
  return (
    <ul className="space-y-2" aria-label="Evidence" data-testid="test-evidence">
      {test.evidence.map((item) => (
        <li key={item.id} className="rounded-md border border-line p-3">
          <p className="font-medium">{item.description}</p>
          <p className="meta">
            Added by {item.added_by.full_name}, {formatTimestamp(item.added_at)}
          </p>
          {item.attachment ? (
            <p className="mt-1 break-words">
              <a href={attachmentDownloadUrl(item.attachment.id)} download>
                {`Download ${item.attachment.filename}`}
              </a>{' '}
              <span className="meta">
                ({item.attachment.content_type}, {sizeText(item.attachment.size_bytes)})
              </span>
              <br />
              <span className="meta">SHA-256 </span>
              <span className="code break-all" style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>
                {item.attachment.sha256}
              </span>
            </p>
          ) : (
            <p className="meta">A note without a file.</p>
          )}
        </li>
      ))}
    </ul>
  )
}

// ---- The page ---------------------------------------------------------------------------------------------------------------

function Content({ test, context }: { test: ControlTestDetail; context: DetailContext }) {
  const link = useDocLink()
  const can = useCan()
  const me = useMe()
  const company = useCompany()
  const allowed = test.allowed_actions
  const mine = test.tested_by.id === me.user.id

  const specs: Record<string, ActionSpec> = {
    submit: {
      label: 'Submit for sign-off',
      title: 'Submit this test for sign-off?',
      description: 'After you submit, you cannot change the test. Another person with sign-off rights accepts it or returns it with a reason. It needs the sample, the steps and at least one piece of evidence.',
      confirmLabel: 'Submit for sign-off',
      variant: 'primary',
      run: async () => {
        await auditApi.submitControlTest(test.id)
        return { message: 'The test was submitted for sign-off.' }
      },
    },
    sign_off: {
      label: 'Sign off',
      title: 'Sign off this test?',
      description: 'Signing off accepts the result and freezes the test. You cannot sign off a test you recorded.',
      confirmLabel: 'Sign off',
      variant: 'primary',
      fields: [{ key: 'comment', label: 'Comment', type: 'textarea', required: false, max: 1000 }],
      run: async (values) => {
        await auditApi.signOffControlTest(test.id, values.comment || undefined)
        return { message: 'The test was signed off.' }
      },
    },
    return: {
      label: 'Return to the tester',
      title: 'Return this test to the tester?',
      description: 'The tester sees your reason, can change the test and submits it again.',
      confirmLabel: 'Return the test',
      fields: [{ key: 'reason', label: 'Reason', type: 'textarea', required: true, min: 3, max: 500, hint: '3 to 500 characters.' }],
      run: async (values) => {
        await auditApi.returnControlTest(test.id, values.reason ?? '')
        return { message: 'The test was returned to the tester.' }
      },
    },
  }

  const returned = test.signoffs.filter((signoff) => signoff.decision === 'returned').at(-1)
  return (
    <div className="space-y-5">
      <PageHeader title={`Control test ${test.id}: ${test.control_code}`}>
        {test.control_name}, {test.period_name}
      </PageHeader>
      <BackLink to={link('/audit/controls')}>Back to the controls</BackLink>
      <ResultNotice result={context.result} />

      <section aria-labelledby="test-summary-heading" className="panel p-4">
        <h2 id="test-summary-heading">The test</h2>
        <DetailList>
          <Field term="Control">
            <Link to={link(`/audit/controls/${test.control_id}`, { period: String(test.period_id) })}>{`${test.control_code} ${test.control_name}`}</Link>
          </Field>
          <Field term="Period">{test.period_name}</Field>
          <Field term="Result">
            <ResultChip result={test.result} testId="test-result" />
          </Field>
          <Field term="Status">
            <span data-testid="test-status">
              <TestStatusChip status={test.status} />
            </span>
          </Field>
          <Field term="Tested by">
            {test.tested_by.full_name}, {formatTimestamp(test.tested_at)}
          </Field>
          {test.submitted_at ? <Field term="Submitted">{formatTimestamp(test.submitted_at)}</Field> : null}
          <Field term="Sample tested">
            <span className="whitespace-pre-wrap" data-testid="test-sample">
              {test.sample_description ?? 'Not recorded'}
            </span>
          </Field>
          <Field term="Steps performed">
            <span className="whitespace-pre-wrap" data-testid="test-steps">
              {test.steps ?? 'Not recorded'}
            </span>
          </Field>
        </DetailList>
      </section>

      {test.status === 'returned' && returned ? (
        <Note testId="test-returned">
          Returned by {returned.signed_by.full_name}: {returned.comment ?? 'no reason given'}. Change the test, then submit it again.
        </Note>
      ) : null}
      {test.status === 'submitted' && mine && can(P_CONTROLS_SIGNOFF) ? (
        <Note testId="test-sod-note">You recorded this test, so you cannot sign it off or return it. A different person with sign-off rights must do that (segregation of duties, enforced by the server and the database).</Note>
      ) : null}
      {test.status === 'signed_off' ? <Note tone="info">This test is signed off and frozen.</Note> : null}

      <ActionBar allowed={allowed} order={['submit', 'sign_off', 'return']} specs={specs} onDone={context.done} emptyText="">
        {allowed.includes('edit') ? (
          <Link to={link(`/audit/controls/tests/${test.id}/edit`)} className="btn-secondary no-underline">
            Edit the test
          </Link>
        ) : null}
        {allowed.includes('raise_finding') ? (
          <Link
            to={entityLink(company.code, '/audit/findings', { raise: '1', control_test_id: String(test.id), control_id: String(test.control_id) })}
            className="btn-secondary no-underline"
          >
            Raise finding
          </Link>
        ) : null}
      </ActionBar>
      {test.status === 'signed_off' && test.result === 'deficient' && !allowed.includes('raise_finding') ? (
        <p className="meta">This test is deficient and signed off. Only an auditor can raise a finding from it.</p>
      ) : null}

      <section aria-labelledby="test-evidence-heading" className="space-y-3">
        <h2 id="test-evidence-heading">Evidence</h2>
        <EvidenceList test={test} />
        {allowed.includes('add_evidence') ? (
          <div className="panel p-4">
            <h3>Add evidence</h3>
            <EvidenceForm test={test} onAdded={context.done} />
          </div>
        ) : null}
      </section>

      <section aria-labelledby="test-signoffs-heading" className="space-y-2">
        <h2 id="test-signoffs-heading">Sign-offs</h2>
        {test.signoffs.length === 0 ? (
          <p className="meta" data-testid="test-no-signoffs">
            Not signed off yet.
          </p>
        ) : (
          <ul className="space-y-1" data-testid="test-signoffs">
            {test.signoffs.map((signoff) => (
              <li key={signoff.id}>
                <span className="font-semibold">{signoff.decision === 'accepted' ? 'Signed off' : 'Returned'}</span> by {signoff.signed_by.full_name} on {formatTimestamp(signoff.signed_at)}
                {signoff.comment ? `. ${signoff.comment}` : ''}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

/** `/audit/controls/tests/:testId`: a manual control test with its evidence, sign-offs and the actions the server allows. */
export function ControlTestDetailPage() {
  const { testId } = useParams()
  const id = Number(testId)
  return (
    <RequirePermission permission={P_CONTROLS_READ} what="manual control tests">
      {Number.isInteger(id) && id > 0 ? (
        <DetailShell<ControlTestDetail> id={id} what="control test" load={(testId2, signal) => auditApi.controlTest(testId2, signal)}>
          {(test, context) => <Content test={test} context={context} />}
        </DetailShell>
      ) : (
        <EmptyState title="Control test not found" />
      )}
    </RequirePermission>
  )
}
