import { useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { ResourceView } from '../../components/DataState'
import { PlusIcon } from '../../components/icons'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { addDays } from '../../services/dates'
import { apApi } from '../../services/apApi'
import { formatDate } from '../../services/format'
import { formatCenti } from '../../services/quantity'
import type { Company } from '../../types/api'
import type { AssignmentSummary } from '../../types/ap'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { Amount } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField, ReadOnlyField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { TIMESHEET_CODE_FIELDS, emptyTimesheetForm, newWeek, validateTimesheet, type TimesheetFormState, type TimesheetLineForm } from './timesheetMath'

function TimesheetForm({ company, assignments, initialAssignment }: { company: Company; assignments: AssignmentSummary[]; initialAssignment: string }) {
  const base = useId()
  const navigate = useNavigate()
  const link = useDocLink()
  const { announce } = useAnnouncer()
  const submission = useSubmission()
  const [form, setForm] = useState<TimesheetFormState>(() => emptyTimesheetForm(initialAssignment))
  const assignment = assignments.find((item) => String(item.id) === form.assignmentId) ?? null
  const validated = useMemo(() => validateTimesheet(form, assignment, company.id), [form, assignment, company.id])
  const errors = { ...(submission.tried ? validated.errors : {}), ...(submission.problem?.fields ?? {}) }
  const id = (name: string) => `${base}-${name}`
  const items = summaryItems(
    [
      { key: 'assignment_id', label: 'Assignment', id: id('assignment') },
      { key: 'period_start', label: 'Period start', id: id('start') },
      { key: 'period_end', label: 'Period end', id: id('end') },
      { key: 'submitted_date', label: 'Date submitted', id: id('submitted') },
      { key: 'number', label: 'Timesheet number', id: id('number') },
      { key: 'lines', label: 'Weeks', id: id('weeks') },
      ...form.lines.flatMap((line, index) => [
        { key: `lines.${index}.week_start`, label: `Week ${index + 1} start`, id: `${base}-${line.key}-week` },
        { key: `lines.${index}.hours`, label: `Week ${index + 1} hours`, id: `${base}-${line.key}-hours` },
      ]),
    ],
    errors,
    submission.problem?.message ?? null,
  )
  const set = <K extends keyof TimesheetFormState>(key: K, value: TimesheetFormState[K]) => setForm((current) => ({ ...current, [key]: value }))
  const setLine = (key: string, changes: Partial<TimesheetLineForm>) => setForm((current) => ({ ...current, lines: current.lines.map((line) => (line.key === key ? { ...line, ...changes } : line)) }))

  function addWeek() {
    setForm((current) => {
      const last = current.lines[current.lines.length - 1]
      const next = last && last.weekStart !== '' ? addDays(last.weekStart, 7) : current.periodStart
      return { ...current, lines: [...current.lines, newWeek(next)] }
    })
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!validated.input) {
      submission.stop()
      return
    }
    const input = validated.input
    await submission.run(
      async () => {
        const saved = await apApi.createTimesheet(input)
        const message = `Timesheet ${saved.timesheet_number} recorded with ${saved.hours_submitted} hours. ${saved.assignment.approver.full_name} approves it.`
        announce(message)
        await navigate(link(`/ap/timesheets/${saved.id}`), { state: { notice: message } })
      },
      { codeToField: TIMESHEET_CODE_FIELDS },
    )
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4" aria-label="Record timesheet">
      <ErrorSummary items={items} attempt={submission.attempt} />
      <section className="panel grid gap-4 p-4 md:grid-cols-2">
        <FormField id={id('assignment')} label="Assignment" required error={errors.assignment_id} className="md:col-span-2">
          {(props) => (
            <select {...props} className="field" value={form.assignmentId} onChange={(event) => set('assignmentId', event.target.value)}>
              <option value="">Choose an assignment</option>
              {assignments.map((item) => (
                <option key={item.id} value={String(item.id)}>
                  {item.assignment_number} - {item.contractor.name}, {item.project.code}
                </option>
              ))}
            </select>
          )}
        </FormField>
        {assignment ? (
          <div className="md:col-span-2" data-testid="assignment-summary">
            <ReadOnlyField label="Assignment terms">
              <span>
                {assignment.project.code} {assignment.project.name}, <Amount minor={assignment.hourly_rate_minor} code={assignment.currency_code} /> an hour, {formatDate(assignment.start_date)} to{' '}
                {formatDate(assignment.end_date)}. Approver: {assignment.approver.full_name}.
              </span>
            </ReadOnlyField>
          </div>
        ) : null}
        <FormField id={id('start')} label="Period start" required error={errors.period_start}>
          {(props) => <input {...props} type="date" className="field w-48" value={form.periodStart} onChange={(event) => set('periodStart', event.target.value)} />}
        </FormField>
        <FormField id={id('end')} label="Period end" required error={errors.period_end}>
          {(props) => <input {...props} type="date" className="field w-48" value={form.periodEnd} onChange={(event) => set('periodEnd', event.target.value)} />}
        </FormField>
        <FormField id={id('submitted')} label="Date submitted by the contractor" required error={errors.submitted_date}>
          {(props) => <input {...props} type="date" className="field w-48" value={form.submittedDate} onChange={(event) => set('submittedDate', event.target.value)} />}
        </FormField>
        <FormField id={id('number')} label="Timesheet number" required={false} error={errors.number} hint="Left blank, the next number in the series is assigned (TS-UK-2026-0457 form).">
          {(props) => <input {...props} className="field w-56" maxLength={50} value={form.number} onChange={(event) => set('number', event.target.value)} />}
        </FormField>
      </section>

      <section aria-labelledby={id('weeks')} className="space-y-3">
        <h2 id={id('weeks')} tabIndex={-1}>
          Weekly hours
        </h2>
        {errors.lines ? (
          <p role="alert" className="text-danger-700">
            {errors.lines}
          </p>
        ) : null}
        <ol className="space-y-3">
          {form.lines.map((line, index) => {
            const n = index + 1
            return (
              <li key={line.key}>
                <fieldset className="panel grid gap-3 p-3 sm:grid-cols-2">
                  <legend className="px-1 text-sm font-semibold">Week {n}</legend>
                  <FormField id={`${base}-${line.key}-week`} label="First day of the week" required error={errors[`lines.${index}.week_start`]}>
                    {(props) => <input {...props} type="date" className="field w-48" value={line.weekStart} onChange={(event) => setLine(line.key, { weekStart: event.target.value })} />}
                  </FormField>
                  <FormField id={`${base}-${line.key}-hours`} label="Hours submitted" required error={errors[`lines.${index}.hours`]} hint="Up to 2 decimal places, at most 168.">
                    {(props) => <input {...props} className="field num w-32 text-right" inputMode="decimal" value={line.hours} onChange={(event) => setLine(line.key, { hours: event.target.value })} />}
                  </FormField>
                  {form.lines.length > 1 ? (
                    <div className="sm:col-span-2">
                      <button type="button" className="btn-quiet" onClick={() => setForm((current) => ({ ...current, lines: current.lines.filter((item) => item.key !== line.key) }))}>
                        Remove week {n}
                      </button>
                    </div>
                  ) : null}
                </fieldset>
              </li>
            )
          })}
        </ol>
        <button type="button" className="btn-secondary" onClick={addWeek}>
          <PlusIcon />
          Add a week
        </button>
      </section>

      <section className="panel p-4" aria-label="Timesheet total">
        <p className="font-semibold" data-testid="timesheet-total">
          Total hours: <span className="num">{formatCenti(validated.totalCenti)}</span>
          {assignment ? (
            <>
              {' '}
              at <Amount minor={assignment.hourly_rate_minor} code={assignment.currency_code} /> an hour is a submitted value of <Amount minor={validated.valueMinor} code={assignment.currency_code} />.
            </>
          ) : null}
        </p>
        <p className="meta mt-1">The submitted value is not posted. Only the hours the named approver approves become payable.</p>
      </section>

      <FormActions busy={submission.busy} saveLabel="Record timesheet">
        <Link to={link('/ap/timesheets')} className="btn-secondary no-underline">
          Cancel
        </Link>
      </FormActions>
    </form>
  )
}

function TimesheetFormLoader() {
  const company = useCompany()
  const [params] = useSearchParams()
  const assignments = useResource(`timesheet-form:${company.id}`, (signal) => apApi.assignments({ companyId: company.id, status: 'active', limit: 200, offset: 0 }, signal))
  return (
    <ResourceView resource={assignments} what="assignments" rows={4}>
      {(page) => <TimesheetForm company={company} assignments={page.items} initialAssignment={params.get('assignment') ?? ''} />}
    </ResourceView>
  )
}

export function TimesheetNewPage() {
  const company = useCompany()
  return (
    <>
      <PageHeader title="Record timesheet">Record the hours a contractor submitted for {company.code}. The named approver of the assignment then approves or disputes them.</PageHeader>
      <RequirePermission permission="timesheets.record" what="timesheet recording">
        <TimesheetFormLoader />
      </RequirePermission>
    </>
  )
}
