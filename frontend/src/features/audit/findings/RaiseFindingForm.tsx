import { useId, useState, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { useAnnouncer } from '../../../hooks/useAnnouncer'
import { useResource } from '../../../hooks/useResource'
import { auditApi } from '../../../services/auditApi'
import { useCompany, useDocLink } from '../../documents/documentCommon'
import { BackLink, Note } from '../../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../../documents/FormKit'
import { summaryItems, useSubmission, type FieldErrors } from '../../documents/formState'
import { MAX_LONG, MAX_TITLE, SEVERITY_LABEL, findingLoc, ownerId } from './findingsCommon'
import { OwnerField } from './OwnerField'
import type { Severity } from '../../../types/audit'

const positive = (value: string | null): number | null => (value && /^[1-9][0-9]{0,9}$/.test(value) ? Number(value) : null)

function ControlChoice({ id, value, onChange, error }: { id: string; value: string; onChange: (value: string) => void; error?: string }) {
  const company = useCompany()
  const resource = useResource(`finding-controls:${company.id}`, (signal) => auditApi.controls(company.id, undefined, signal))
  const controls = resource.data?.items ?? []
  if (resource.status === 'error' || resource.status === 'restricted') {
    return (
      <p className="meta" data-testid="raise-control-unavailable">
        The control register could not be loaded, so the finding is linked only to what the link you followed named{value ? ` (control ${value})` : ''}.
      </p>
    )
  }
  return (
    <FormField id={id} label="Linked control" required={false} hint="The control this finding is about." error={error}>
      {(props) => (
        <select {...props} className="field" value={value} disabled={resource.status === 'loading'} onChange={(event) => onChange(event.target.value)}>
          <option value="">{resource.status === 'loading' ? 'Loading controls' : 'Not linked to a control'}</option>
          {controls.map((control) => (
            <option key={control.id} value={String(control.id)}>
              {`${control.code} ${control.name}`}
            </option>
          ))}
        </select>
      )}
    </FormField>
  )
}

/**
 * Raise a finding. The control test, control and close attempt it concerns arrive as query parameters
 * (`control_test_id`, `control_id`, `close_attempt_id`), for example from a deficient control test's "Raise finding" link.
 */
export function RaiseFindingForm() {
  const company = useCompany()
  const link = useDocLink()
  const navigate = useNavigate()
  const { announce } = useAnnouncer()
  const [params] = useSearchParams()
  const id = useId()
  const submission = useSubmission()
  const controlTestId = positive(params.get('control_test_id'))
  const closeAttemptId = positive(params.get('close_attempt_id'))
  const [title, setTitle] = useState('')
  const [severity, setSeverity] = useState<'' | Severity>('')
  const [description, setDescription] = useState('')
  const [recommendation, setRecommendation] = useState('')
  const [owner, setOwner] = useState('')
  const [control, setControl] = useState(String(positive(params.get('control_id')) ?? ''))
  const [errors, setErrors] = useState<FieldErrors>({})
  const fields = [
    { key: 'title', label: 'Title', id: `${id}-title` },
    { key: 'severity', label: 'Severity', id: `${id}-severity` },
    { key: 'description', label: 'Description', id: `${id}-description` },
    { key: 'recommendation', label: 'Recommendation', id: `${id}-recommendation` },
    { key: 'owner', label: 'Owner', id: `${id}-owner` },
  ]

  function check(): FieldErrors {
    const found: FieldErrors = {}
    if (title.trim() === '') found.title = 'Enter a title.'
    else if (title.trim().length > MAX_TITLE) found.title = `Use at most ${MAX_TITLE} characters.`
    if (severity === '') found.severity = 'Choose the severity.'
    if (description.trim() === '') found.description = 'Describe what was found.'
    else if (description.trim().length > MAX_LONG) found.description = `Use at most ${MAX_LONG} characters.`
    if (recommendation.trim() === '') found.recommendation = 'Say what should be done.'
    else if (recommendation.trim().length > MAX_LONG) found.recommendation = `Use at most ${MAX_LONG} characters.`
    if (ownerId(owner) === null) found.owner = 'Choose the person who will own the response.'
    return found
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    const found = check()
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    let raised = null as { id: number; reference: string } | null
    const ok = await submission.run(
      async () => {
        const detail = await auditApi.raiseFinding({
          company_id: company.id,
          title: title.trim(),
          severity: severity as Severity,
          description: description.trim(),
          recommendation: recommendation.trim(),
          owner_user_id: ownerId(owner) as number,
          control_id: positive(control),
          control_test_id: controlTestId,
          close_attempt_id: closeAttemptId,
        })
        raised = { id: detail.id, reference: detail.reference }
      },
      { codeToField: { invalid_owner: 'owner' }, locToField: findingLoc },
    )
    if (ok && raised) {
      const message = `Finding ${raised.reference} was raised.`
      announce(message)
      void navigate(link('/audit/findings', { finding: String(raised.id) }), { state: { notice: message } })
    }
  }

  const problem = submission.problem
  const shown = { ...(submission.tried ? errors : {}), ...(problem?.fields ?? {}) }
  const items = summaryItems(fields, shown, problem?.message ?? null)
  return (
    <div className="space-y-4">
      <BackLink to={link('/audit/findings')}>Back to the findings</BackLink>
      <form onSubmit={onSubmit} noValidate aria-label="Raise a finding" className="panel max-w-3xl space-y-4 p-4">
        <h2>Raise a finding in {company.code}</h2>
        <ErrorSummary items={items} attempt={submission.attempt} />
        {controlTestId || closeAttemptId ? (
          <Note tone="info" testId="raise-links">
            This finding will be linked to
            {controlTestId ? ` control test ${controlTestId}` : ''}
            {controlTestId && closeAttemptId ? ' and' : ''}
            {closeAttemptId ? ` close attempt ${closeAttemptId}` : ''}.
          </Note>
        ) : null}
        <FormField id={fields[0]!.id} label="Title" required error={shown.title}>
          {(props) => <input {...props} type="text" className="field" maxLength={MAX_TITLE} value={title} onChange={(event) => setTitle(event.target.value)} />}
        </FormField>
        <FormField id={fields[1]!.id} label="Severity" required error={shown.severity}>
          {(props) => (
            <select {...props} className="field" value={severity} onChange={(event) => setSeverity(event.target.value as '' | Severity)}>
              <option value="">Choose the severity</option>
              {Object.entries(SEVERITY_LABEL).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={fields[2]!.id} label="Description" required hint="What was found, and the evidence for it." error={shown.description}>
          {(props) => <textarea {...props} className="field min-h-24 py-1" rows={4} maxLength={MAX_LONG} value={description} onChange={(event) => setDescription(event.target.value)} />}
        </FormField>
        <FormField id={fields[3]!.id} label="Recommendation" required hint="What the owner should do about it." error={shown.recommendation}>
          {(props) => <textarea {...props} className="field min-h-20 py-1" rows={3} maxLength={MAX_LONG} value={recommendation} onChange={(event) => setRecommendation(event.target.value)} />}
        </FormField>
        <OwnerField id={fields[4]!.id} companyId={company.id} value={owner} onChange={setOwner} error={shown.owner} />
        <ControlChoice id={`${id}-control`} value={control} onChange={setControl} error={shown.control} />
        <FormActions busy={submission.busy} saveLabel="Raise the finding" />
      </form>
    </div>
  )
}
