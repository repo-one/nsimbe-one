import { useId, useState, type FormEvent } from 'react'
import { PageHeader } from '../../components/PageHeader'
import { EmptyState, ResourceView } from '../../components/DataState'
import { RequirePermission } from '../../components/RequirePermission'
import { useCan } from '../../app/permissions'
import { useResource } from '../../hooks/useResource'
import { isIsoDate } from '../../services/dates'
import { formatDate } from '../../services/format'
import { projectsApi } from '../../services/projectsApi'
import type { ProjectForecast } from '../../types/projects'
import { Figure, type RowColumn } from '../bank/bankUi'
import { useCompany } from '../documents/documentCommon'
import { Amount, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { BUDGET_CATEGORY_ORDER, CATEGORY_LABEL, parseCategoryDrafts, type CategoryDrafts } from './projectsMath'
import { CategoryAmountFields, RecordActions, Statement, WorkflowMeta, NoticeLine, RowList } from './projectsUi'
import { useNotice } from './useNotice'
import { useProject } from './projectsCommon'

const SNAPSHOT_NOTE = 'When a forecast is approved, the figures at its date are stored with it: that is the forecast history. The uncommitted estimate of the latest approved forecast dated on or before the as-at date feeds the estimate at completion; with none, it is 0.'

function ForecastCard({ forecast, code, onDone }: { forecast: ProjectForecast; code: string; onDone: (message: string) => void }) {
  const lines = forecast.lines.filter((line) => line.uncommitted_minor !== 0)
  return (
    <article className="panel space-y-3 p-4 max-md:p-3" aria-label={`Forecast dated ${formatDate(forecast.forecast_date)}`} data-testid={`forecast-${forecast.id}`}>
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-base font-semibold">Forecast dated {formatDate(forecast.forecast_date)}</h3>
        <StatusBadge status={forecast.status} />
      </div>
      {forecast.commentary ? <p>{forecast.commentary}</p> : null}
      <dl aria-label={`Uncommitted estimate by category, forecast of ${formatDate(forecast.forecast_date)}`}>
        {lines.length === 0 ? (
          <Figure term="Uncommitted estimate to complete">
            <Amount minor={0} code={code} />
          </Figure>
        ) : (
          lines.map((line) => (
            <Figure key={line.category} term={CATEGORY_LABEL[line.category]}>
              <Amount minor={line.uncommitted_minor} code={code} />
            </Figure>
          ))
        )}
        <Figure term="Uncommitted estimate to complete, total" testId={`forecast-total-${forecast.id}`} strong>
          <Amount minor={forecast.total_uncommitted_minor} code={code} />
        </Figure>
      </dl>
      <WorkflowMeta record={forecast} />
      <RecordActions
        noun={`forecast dated ${formatDate(forecast.forecast_date)}`}
        status={forecast.status}
        allowed={forecast.allowed_actions}
        preparedBy={forecast.prepared_by}
        onApprove={() => projectsApi.approveForecast(forecast.id)}
        onReject={(reason) => projectsApi.rejectForecast(forecast.id, reason)}
        onDone={onDone}
      />
    </article>
  )
}

function ForecastHistory({ forecasts, code }: { forecasts: ProjectForecast[]; code: string }) {
  const rows = forecasts.filter((forecast) => forecast.status === 'approved' && forecast.snapshot !== null)
  if (rows.length === 0) return null
  const columns: RowColumn<ProjectForecast>[] = [
    { key: 'date', header: 'Forecast date', rowHeader: true, cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.forecast_date)}</span> },
    { key: 'actual', header: 'Actual cost', align: 'right', cell: (row) => <Amount minor={row.snapshot?.actual_minor ?? 0} code={code} /> },
    { key: 'committed', header: 'Committed', align: 'right', cell: (row) => <Amount minor={row.snapshot?.committed_minor ?? 0} code={code} /> },
    { key: 'uncommitted', header: 'Uncommitted estimate', align: 'right', cell: (row) => <Amount minor={row.snapshot?.uncommitted_minor ?? 0} code={code} /> },
    { key: 'eac', header: 'Estimate at completion', align: 'right', cell: (row) => <Amount minor={row.snapshot?.eac_minor ?? 0} code={code} /> },
    { key: 'margin', header: 'Revised margin', align: 'right', cell: (row) => <Amount minor={row.snapshot?.revised_margin_minor ?? 0} code={code} /> },
  ]
  return (
    <section aria-labelledby="forecast-history-heading" className="space-y-2">
      <h3 id="forecast-history-heading" className="text-base font-semibold">
        History of approved forecasts
      </h3>
      <p className="meta">The figures stored when each forecast was approved. They do not change afterwards.</p>
      <RowList label="Forecast history" rows={rows} columns={columns} rowKey={(row) => row.id} testId="forecast-history" />
    </section>
  )
}

function ForecastForm({ onDone, onCancel }: { onDone: (message: string) => void; onCancel: () => void }) {
  const base = useId()
  const company = useCompany()
  const project = useProject()
  const submission = useSubmission()
  const units = company.functional_currency.minor_units
  const code = company.functional_currency.code
  const [date, setDate] = useState('')
  const [commentary, setCommentary] = useState('')
  const [drafts, setDrafts] = useState<CategoryDrafts>({})
  const [errors, setErrors] = useState<Record<string, string>>({})
  const parsed = parseCategoryDrafts(drafts, BUDGET_CATEGORY_ORDER, units)
  const ids = { date: `${base}-date`, commentary: `${base}-commentary`, lines: `${base}-materials` }

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (!isIsoDate(date)) found.date = 'Enter the forecast date.'
    if (commentary.trim().length > 1000) found.commentary = 'Use at most 1,000 characters.'
    if (Object.keys(parsed.errors).length > 0) found.lines = 'Correct the amounts marked below.'
    else if (parsed.lines.length === 0) found.lines = 'Enter an uncommitted estimate for at least one category (0 is allowed).'
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    await submission.run(
      async () => {
        const created = await projectsApi.createForecast(project.id, { forecast_date: date, ...(commentary.trim() ? { commentary: commentary.trim() } : {}), lines: parsed.lines.map((line) => ({ category: line.category, uncommitted_minor: line.amount_minor })) })
        onDone(`The forecast dated ${formatDate(created.forecast_date)} was prepared and now waits for approval.`)
      },
      { locToField: (loc) => ({ forecast_date: 'date', commentary: 'commentary', lines: 'lines' })[String(loc[0])] ?? '' },
    )
  }
  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: string) => (submission.tried ? shown[key] : undefined)
  const items = summaryItems(
    [
      { key: 'date', label: 'Forecast date', id: ids.date },
      { key: 'commentary', label: 'Commentary', id: ids.commentary },
      { key: 'lines', label: 'Uncommitted estimate', id: ids.lines },
    ],
    submission.tried ? shown : {},
    submission.problem?.message ?? null,
  )
  return (
    <form onSubmit={save} noValidate className="panel space-y-3 p-4" aria-label="New forecast">
      <h3 className="text-base font-semibold">New forecast</h3>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-3 sm:grid-cols-2">
        <FormField id={ids.date} label="Forecast date" required error={show('date')}>
          {(props) => <input {...props} type="date" className="field w-44" value={date} onChange={(event) => setDate(event.target.value)} />}
        </FormField>
        <FormField id={ids.commentary} label="Commentary" required={false} error={show('commentary')}>
          {(props) => <textarea {...props} className="field min-h-20 py-1" rows={3} maxLength={1000} value={commentary} onChange={(event) => setCommentary(event.target.value)} />}
        </FormField>
      </div>
      <CategoryAmountFields
        idBase={base}
        legend="Uncommitted estimate to complete, by category"
        categories={BUDGET_CATEGORY_ORDER}
        drafts={drafts}
        errors={parsed.errors}
        currency={code}
        onChange={(category, text) => setDrafts((current) => ({ ...current, [category]: text }))}
      />
      {show('lines') ? <p className="text-[0.8125rem] font-medium text-danger-700">{show('lines')}</p> : null}
      <p className="meta" data-testid="forecast-form-total">
        Total uncommitted estimate: <Amount minor={parsed.totalMinor} code={code} />. This is the cost not yet ordered; it is separate from open commitments.
      </p>
      <FormActions busy={submission.busy} saveLabel="Prepare forecast">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </FormActions>
    </form>
  )
}

function ForecastsBody() {
  const company = useCompany()
  const project = useProject()
  const can = useCan()
  const notice = useNotice()
  const [adding, setAdding] = useState(false)
  const resource = useResource(`pf-forecasts:${company.id}:${project.id}`, (signal) => projectsApi.forecasts(project.id, signal))
  const code = company.functional_currency.code
  const done = (message: string) => {
    notice.show(message)
    setAdding(false)
    resource.retry()
  }
  return (
    <div className="space-y-4">
      <NoticeLine notice={notice} />
      <Statement testId="forecast-note">{SNAPSHOT_NOTE}</Statement>
      {can('projects.forecasts.prepare') && !adding ? (
        <p>
          <button type="button" className="btn-primary" onClick={() => setAdding(true)}>
            New forecast
          </button>
        </p>
      ) : null}
      {adding ? <ForecastForm onDone={done} onCancel={() => setAdding(false)} /> : null}
      <ResourceView resource={resource} what="forecasts" rows={4}>
        {(page) =>
          page.total === 0 ? (
            <EmptyState title="No forecasts yet">A forecast is the project manager's estimate of cost not yet ordered. Until one is approved the uncommitted estimate is 0.</EmptyState>
          ) : (
            <div className="space-y-4">
              <ForecastHistory forecasts={page.items} code={code} />
              <div className="space-y-3">
                {page.items.map((forecast) => (
                  <ForecastCard key={forecast.id} forecast={forecast} code={code} onDone={done} />
                ))}
              </div>
            </div>
          )
        }
      </ResourceView>
    </div>
  )
}

export function ForecastsPage() {
  const project = useProject()
  return (
    <>
      <PageHeader title={`${project.label}: Forecasts`}>The estimate of cost still to be ordered, with the history of approved forecasts.</PageHeader>
      <RequirePermission permission="projects.finance.read" what="project forecasts">
        <ForecastsBody />
      </RequirePermission>
    </>
  )
}
