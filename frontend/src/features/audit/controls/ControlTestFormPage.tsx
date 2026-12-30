import { useId, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { EmptyState, ResourceView } from '../../../components/DataState'
import { PageHeader } from '../../../components/PageHeader'
import { RequirePermission } from '../../../components/RequirePermission'
import { useAnnouncer } from '../../../hooks/useAnnouncer'
import { useResource } from '../../../hooks/useResource'
import { api } from '../../../services/api'
import { auditApi } from '../../../services/auditApi'
import type { FinancialPeriod } from '../../../types/api'
import type { Control, ControlTestDetail, ManualResult } from '../../../types/audit'
import { useCompany, useDocLink } from '../../documents/documentCommon'
import { ErrorSummary, FormActions, FormField } from '../../documents/FormKit'
import { summaryItems, useSubmission, type FieldErrors } from '../../documents/formState'
import { BackLink, DetailList, Field, Note } from '../../documents/DocumentUi'
import { MANUAL_RESULT_LABEL, P_CONTROLS_TEST, useNumberParam } from '../auditCommon'

const MAX_TEXT = 2000

interface Values {
  periodId: string
  sample: string
  steps: string
  result: '' | ManualResult
}

function validate(values: Values, needsPeriod: boolean): FieldErrors {
  const errors: FieldErrors = {}
  if (needsPeriod && values.periodId === '') errors.period = 'Choose the period that was tested.'
  if (values.sample.trim() === '') errors.sample = 'Describe the sample that was tested.'
  else if (values.sample.trim().length > MAX_TEXT) errors.sample = `Use at most ${MAX_TEXT} characters.`
  if (values.steps.trim() === '') errors.steps = 'Describe the steps that were performed.'
  else if (values.steps.trim().length > MAX_TEXT) errors.steps = `Use at most ${MAX_TEXT} characters.`
  if (values.result === '') errors.result = 'Choose Effective or Deficient.'
  return errors
}

function TestForm({
  heading,
  periods,
  fixedPeriod,
  initial,
  saveLabel,
  cancelTo,
  save,
}: {
  heading: string
  periods: FinancialPeriod[]
  fixedPeriod?: string
  initial: Values
  saveLabel: string
  cancelTo: string
  save: (values: Values) => Promise<ControlTestDetail>
}) {
  const id = useId()
  const link = useDocLink()
  const navigate = useNavigate()
  const { announce } = useAnnouncer()
  const submission = useSubmission()
  const [values, setValues] = useState<Values>(initial)
  const [errors, setErrors] = useState<FieldErrors>({})
  const fields = [
    { key: 'period', label: 'Period', id: `${id}-period` },
    { key: 'sample', label: 'Sample tested', id: `${id}-sample` },
    { key: 'steps', label: 'Steps performed', id: `${id}-steps` },
    { key: 'result', label: 'Result', id: `${id}-result` },
  ]
  const set = (patch: Partial<Values>) => setValues((current) => ({ ...current, ...patch }))

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    const found = validate(values, fixedPeriod === undefined)
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    let saved = null as ControlTestDetail | null
    const ok = await submission.run(async () => {
      saved = await save(values)
    }, { locToField: (loc) => ({ sample_description: 'sample', steps: 'steps', result: 'result', period_id: 'period' })[String(loc[0])] ?? '' })
    if (ok && saved) {
      const message = 'The test was saved as a draft. Add evidence, then submit it for sign-off.'
      announce(message)
      void navigate(link(`/audit/controls/tests/${saved.id}`), { state: { notice: message } })
    }
  }

  const problem = submission.problem
  const shown = { ...(submission.tried ? errors : {}), ...(problem?.fields ?? {}) }
  const items = summaryItems(fields, shown, problem?.message ?? null)
  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label={heading}>
      <ErrorSummary items={items} attempt={submission.attempt} />
      {fixedPeriod === undefined ? (
        <FormField id={fields[0]!.id} label="Period" required hint="The period the sample was drawn from. A future period cannot be tested." error={shown.period}>
          {(props) => (
            <select {...props} className="field w-full sm:w-auto sm:min-w-72" value={values.periodId} onChange={(event) => set({ periodId: event.target.value })}>
              <option value="">Choose a period</option>
              {periods
                .filter((period) => period.status !== 'future')
                .map((period) => (
                  <option key={period.id} value={period.id}>
                    {`${period.name} (${period.status})`}
                  </option>
                ))}
            </select>
          )}
        </FormField>
      ) : (
        <DetailList>
          <Field term="Period">{fixedPeriod}</Field>
        </DetailList>
      )}
      <FormField id={fields[1]!.id} label="Sample tested" required hint="What was examined: which items, how many, how they were chosen." error={shown.sample}>
        {(props) => <textarea {...props} className="field min-h-24 py-1" rows={4} maxLength={MAX_TEXT} value={values.sample} onChange={(event) => set({ sample: event.target.value })} />}
      </FormField>
      <FormField id={fields[2]!.id} label="Steps performed" required hint="What you did, in order. Both the sample and the steps are needed before the test can be submitted." error={shown.steps}>
        {(props) => <textarea {...props} className="field min-h-24 py-1" rows={4} maxLength={MAX_TEXT} value={values.steps} onChange={(event) => set({ steps: event.target.value })} />}
      </FormField>
      <fieldset aria-describedby={shown.result ? `${fields[3]!.id}-error` : undefined}>
        <legend className="label">
          Result <span className="font-normal text-ink-600">(required)</span>
        </legend>
        <div className="flex flex-wrap gap-4">
          {(['effective', 'deficient'] as const).map((choice) => (
            <label key={choice} className="flex min-h-9 items-center gap-2">
              <input type="radio" name={`${id}-result`} value={choice} checked={values.result === choice} onChange={() => set({ result: choice })} id={choice === 'effective' ? fields[3]!.id : undefined} />
              {MANUAL_RESULT_LABEL[choice]}
            </label>
          ))}
        </div>
        {shown.result ? (
          <p id={`${fields[3]!.id}-error`} className="mt-1 text-[0.8125rem] font-medium text-danger-700">
            {shown.result}
          </p>
        ) : null}
      </fieldset>
      <Note tone="info">Evidence is added after the draft is saved. A deficient result that is signed off can be raised as a finding.</Note>
      <FormActions busy={submission.busy} saveLabel={saveLabel}>
        <Link to={cancelTo} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

// ---- New --------------------------------------------------------------------------------------------------------------------

function NewTest({ control }: { control: Control }) {
  const company = useCompany()
  const link = useDocLink()
  const [requested] = useNumberParam('period')
  const periods = useResource(`audit-periods:${company.id}`, (signal) => api.financialPeriods(company.id, undefined, signal))
  if (control.company_id !== company.id) return <EmptyState title="This control belongs to another entity" />
  if (control.control_type !== 'manual') {
    return (
      <>
        <PageHeader title="Record a control test" />
        <EmptyState title={`${control.code} is an automated close control`}>It is evaluated by the period close against the live ledger, so there is nothing to test by hand.</EmptyState>
        <p className="mt-3">
          <BackLink to={link(`/audit/controls/${control.id}`)}>Back to {control.code}</BackLink>
        </p>
      </>
    )
  }
  if (!control.allowed_actions.includes('test')) {
    return (
      <>
        <PageHeader title="Record a control test" />
        <EmptyState title="You cannot record a test of this control">Your role may not test {control.code} {control.name} in {company.code}.</EmptyState>
        <p className="mt-3">
          <BackLink to={link(`/audit/controls/${control.id}`)}>Back to {control.code}</BackLink>
        </p>
      </>
    )
  }
  return (
    <>
      <PageHeader title={`Record a test of ${control.code}`}>
        {control.name}. Pass condition: {control.pass_condition}
      </PageHeader>
      <ResourceView resource={periods} what="financial periods" rows={2}>
        {(list) => {
          const testable = list.filter((period) => period.status !== 'future')
          const chosen = testable.find((period) => period.id === requested) ?? testable.find((period) => period.id === company.current_period?.id)
          return testable.length === 0 ? (
            <EmptyState title="There is no period to test yet">Every period of this entity is in the future.</EmptyState>
          ) : (
            <TestForm
              heading={`Record a test of ${control.code}`}
              periods={list}
              initial={{ periodId: chosen ? String(chosen.id) : '', sample: '', steps: '', result: '' }}
              saveLabel="Save draft test"
              cancelTo={link(`/audit/controls/${control.id}`)}
              save={(values) =>
                auditApi.createControlTest({ control_id: control.id, period_id: Number(values.periodId), sample_description: values.sample.trim(), steps: values.steps.trim(), result: values.result as ManualResult })
              }
            />
          )
        }}
      </ResourceView>
    </>
  )
}

function NewLoader({ controlId }: { controlId: number }) {
  const resource = useResource(`control:${controlId}`, (signal) => auditApi.control(controlId, undefined, signal))
  return (
    <ResourceView resource={resource} what="the control" rows={4}>
      {(data) => <NewTest control={data.control} />}
    </ResourceView>
  )
}

// ---- Edit -------------------------------------------------------------------------------------------------------------------

function EditTest({ test }: { test: ControlTestDetail }) {
  const company = useCompany()
  const link = useDocLink()
  if (test.company_id !== company.id) return <EmptyState title="This test belongs to another entity" />
  const back = link(`/audit/controls/tests/${test.id}`)
  if (!test.allowed_actions.includes('edit')) {
    return (
      <>
        <PageHeader title="Edit control test" />
        <EmptyState title="This test can no longer be edited by you">Only the tester can change a test, and only while it is a draft or returned.</EmptyState>
        <p className="mt-3">
          <BackLink to={back}>Back to the test</BackLink>
        </p>
      </>
    )
  }
  return (
    <>
      <PageHeader title={`Edit the test of ${test.control_code}`}>
        {test.control_name}, {test.period_name}
      </PageHeader>
      <TestForm
        heading={`Edit the test of ${test.control_code}`}
        periods={[]}
        fixedPeriod={test.period_name}
        initial={{ periodId: String(test.period_id), sample: test.sample_description ?? '', steps: test.steps ?? '', result: test.result }}
        saveLabel="Save changes"
        cancelTo={back}
        save={(values) => auditApi.updateControlTest(test.id, { sample_description: values.sample.trim(), steps: values.steps.trim(), result: values.result as ManualResult })}
      />
    </>
  )
}

function EditLoader({ testId }: { testId: number }) {
  const resource = useResource(`control-test:${testId}`, (signal) => auditApi.controlTest(testId, signal))
  return (
    <ResourceView resource={resource} what="the control test" rows={4}>
      {(test) => <EditTest test={test} />}
    </ResourceView>
  )
}

/** `/audit/controls/:controlId/test/new` records a draft test; `/audit/controls/tests/:testId/edit` changes your draft or returned test. */
export function ControlTestFormPage() {
  const { controlId, testId } = useParams()
  const id = Number(testId ?? controlId)
  return (
    <RequirePermission permission={P_CONTROLS_TEST} what="manual control tests">
      {Number.isInteger(id) && id > 0 ? testId !== undefined ? <EditLoader testId={id} /> : <NewLoader controlId={id} /> : <EmptyState title="Not found" />}
    </RequirePermission>
  )
}
