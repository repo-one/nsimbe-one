import { useId, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { fpaApi, forecastExportUrl } from '../../services/fpaApi'
import type { BudgetHeader, Forecast, ForecastHeader } from '../../types/fpa'
import type { RowColumn } from '../bank/bankUi'
import { useCompany, useDocLink, type DetailResult } from '../documents/documentCommon'
import { ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { ConfirmDialog } from '../gl/GlUi'
import { RowList } from '../projects/projectsUi'
import { useNotice } from '../projects/useNotice'
import { Money, HonestyNotes } from '../reporting/reportingUi'
import { DRIVER_LABEL, fiscalYearLabel, monthsOfYear, NATURE_LABEL, NOT_BUILT, P_FORECASTS_MANAGE, P_FORECASTS_READ, shortMonth } from './fpaCommon'
import { GridProblems, MonthGrid, PctText, VarianceBadge, WorkflowBar, WorkflowMeta } from './fpaUi'
import { useGridEdits, type GridRow } from './gridEdits'

function labelsOf(items: readonly { labels: string[] }[]): string[] {
  return [...new Set(items.flatMap((item) => item.labels))]
}

// ---- List and create -----------------------------------------------------------------------------------------------------

function ForecastForm({ budgets, onCancel }: { budgets: BudgetHeader[]; onCancel: () => void }) {
  const base = useId()
  const company = useCompany()
  const link = useDocLink()
  const navigate = useNavigate()
  const submission = useSubmission()
  const approved = budgets.filter((budget) => budget.status === 'approved')
  const [name, setName] = useState('')
  const [budgetId, setBudgetId] = useState(String(approved[0]?.id ?? ''))
  const chosen = approved.find((budget) => String(budget.id) === budgetId)
  const months = chosen ? monthsOfYear(chosen.fiscal_year, company.fiscal_year_start_month) : []
  const [through, setThrough] = useState('')
  const actualsThrough = months.includes(through) ? through : (months[0] ?? '')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const ids = { name: `${base}-name`, budget: `${base}-budget`, through: `${base}-through` }

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (name.trim() === '') found.name = 'Enter a name, for example "Forecast v1".'
    if (!chosen) found.budget = 'Choose an approved budget.'
    setErrors(found)
    if (Object.keys(found).length > 0 || !chosen) {
      submission.stop()
      return
    }
    await submission.run(
      async () => {
        const created = await fpaApi.createForecast({ company_id: company.id, name: name.trim(), base_budget_id: chosen.id, actuals_through: actualsThrough })
        navigate(link(`/fpa/forecasts/${created.id}`))
      },
      { codeToField: { budget_not_approved: 'budget', period_not_in_year: 'through' }, locToField: (loc) => String(loc[0] ?? '') },
    )
  }
  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: string) => (submission.tried ? shown[key] : undefined)
  const items = summaryItems(
    [
      { key: 'name', label: 'Name', id: ids.name },
      { key: 'budget', label: 'Base budget', id: ids.budget },
      { key: 'through', label: 'Actuals through', id: ids.through },
    ],
    submission.tried ? shown : {},
    submission.problem?.message ?? null,
  )
  return (
    <form className="panel space-y-3 p-4" aria-label="New forecast version" onSubmit={(event) => void save(event)} noValidate>
      <h2 className="text-base font-semibold">New forecast version from a budget</h2>
      <p className="meta">The forecast months start as the base budget&apos;s months. Months up to and including &quot;actuals through&quot; are read from the ledger.</p>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-3 sm:grid-cols-3">
        <FormField id={ids.name} label="Name" required error={show('name')}>
          {(props) => <input {...props} className="field" value={name} maxLength={150} onChange={(event) => setName(event.target.value)} />}
        </FormField>
        <FormField id={ids.budget} label="Base budget" required error={show('budget')} hint={approved.length === 0 ? 'No budget is approved yet.' : undefined}>
          {(props) => (
            <select {...props} className="field" value={budgetId} onChange={(event) => setBudgetId(event.target.value)}>
              {approved.map((budget) => (
                <option key={budget.id} value={budget.id}>
                  {budget.code} - {budget.name}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={ids.through} label="Actuals through" required error={show('through')}>
          {(props) => (
            <select {...props} className="field" value={actualsThrough} onChange={(event) => setThrough(event.target.value)}>
              {months.map((month) => (
                <option key={month} value={month}>
                  {shortMonth(month)}
                </option>
              ))}
            </select>
          )}
        </FormField>
      </div>
      <FormActions busy={submission.busy} saveLabel="Create draft forecast">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </FormActions>
    </form>
  )
}

function ForecastsListBody() {
  const company = useCompany()
  const link = useDocLink()
  const can = useCan()
  const [creating, setCreating] = useState(false)
  const resource = useResource(`forecasts:${company.id}`, (signal) => fpaApi.forecasts(company.id, signal))
  const budgets = useResource(`forecast-budgets:${company.id}`, (signal) => fpaApi.budgets(company.id, signal))
  const columns: RowColumn<ForecastHeader>[] = [
    {
      key: 'code',
      header: 'Version',
      rowHeader: true,
      cell: (forecast) => (
        <Link to={link(`/fpa/forecasts/${forecast.id}`)} className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">
          {forecast.code}
        </Link>
      ),
    },
    { key: 'name', header: 'Name', cell: (forecast) => forecast.name },
    { key: 'year', header: 'Financial year', cell: (forecast) => fiscalYearLabel(forecast.fiscal_year) },
    { key: 'budget', header: 'Base budget', cell: (forecast) => <span className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">{forecast.base_budget_code}</span> },
    { key: 'through', header: 'Actuals through', cell: (forecast) => shortMonth(forecast.actuals_through) },
    { key: 'status', header: 'Status', cell: (forecast) => <StatusBadge status={forecast.status} /> },
  ]
  return (
    <div className="space-y-4">
      {can(P_FORECASTS_MANAGE) ? (
        creating && budgets.data ? (
          <ForecastForm budgets={budgets.data.items} onCancel={() => setCreating(false)} />
        ) : (
          <div>
            <button type="button" className="btn-primary" disabled={budgets.status !== 'success'} onClick={() => setCreating(true)}>
              New forecast from a budget
            </button>
          </div>
        )
      ) : null}
      <ResourceView resource={resource} what="forecast versions" rows={4}>
        {(page) =>
          page.total === 0 ? (
            <EmptyState title="No forecast versions yet">{can(P_FORECASTS_MANAGE) ? 'Create a version from an approved budget.' : 'No forecast version has been prepared for this entity.'}</EmptyState>
          ) : (
            <div className="space-y-3">
              <HonestyNotes labels={labelsOf(page.items)} />
              <RowList label="Forecast versions" rows={page.items} columns={columns} rowKey={(forecast) => forecast.id} testId="forecast-list" />
            </div>
          )
        }
      </ResourceView>
      <p className="meta">{NOT_BUILT}</p>
    </div>
  )
}

export function ForecastsListPage() {
  return (
    <>
      <PageHeader title="Forecasts">A forecast version is the budget&apos;s months after the actuals month, edited as the year unfolds. Months up to the actuals month come from the ledger. Versions follow the same workflow as budgets and an approved version cannot be edited.</PageHeader>
      <RequirePermission permission={P_FORECASTS_READ} what="forecasts">
        <ForecastsListBody />
      </RequirePermission>
    </>
  )
}

// ---- One version ---------------------------------------------------------------------------------------------------------

function CopyDialog({ forecast, months, onCancel, onCopied }: { forecast: Forecast; months: string[]; onCancel: () => void; onCopied: (copy: Forecast) => void }) {
  const base = useId()
  const [name, setName] = useState(`${forecast.name} (copy)`)
  const [through, setThrough] = useState('')
  return (
    <ConfirmDialog
      title={`Copy ${forecast.code}?`}
      description="The copy is a new draft version. The source is not changed."
      confirmLabel="Create copy"
      onCancel={onCancel}
      onConfirm={async () => {
        if (name.trim() === '') throw new Error('Enter a name for the copy.')
        onCopied(await fpaApi.copyForecast(forecast.id, { name: name.trim(), ...(through ? { actuals_through: through } : {}) }))
      }}
    >
      <FormField id={`${base}-name`} label="Name of the copy" required>
        {(props) => <input {...props} className="field" value={name} maxLength={150} onChange={(event) => setName(event.target.value)} />}
      </FormField>
      <FormField id={`${base}-through`} label="Actuals through" required={false} hint={`Left as it is, the copy keeps ${shortMonth(forecast.actuals_through)}.`}>
        {(props) => (
          <select {...props} className="field" value={through} onChange={(event) => setThrough(event.target.value)}>
            <option value="">Same as {forecast.code}</option>
            {months.map((month) => (
              <option key={month} value={month}>
                {shortMonth(month)}
              </option>
            ))}
          </select>
        )}
      </FormField>
    </ConfirmDialog>
  )
}

function gridRowsOf(forecast: Forecast): GridRow[] {
  const canEdit = forecast.allowed_actions.includes('edit_lines')
  return forecast.accounts.map((account) => ({
    code: account.account_code,
    name: account.account_name,
    cells: account.months.map((cell) => ({ period: cell.period, minor: cell.amount_minor, editable: canEdit && cell.source === 'forecast' && forecast.editable_months.includes(cell.period) })),
  }))
}

type OutturnRow = { key: string; label: string; nature?: string; actual: number; remaining: number | null; outturn: number; budget: number; variance: number; pct: string | null; reason: string | null; status: Forecast['profit']['status'] }

function OutturnTable({ forecast }: { forecast: Forecast }) {
  const code = forecast.currency_code
  const rows: OutturnRow[] = [
    ...forecast.accounts.map((account) => ({
      key: account.account_code,
      label: `${account.account_code} ${account.account_name}`,
      nature: account.nature,
      actual: account.actual_to_date_minor,
      remaining: account.forecast_remaining_minor,
      outturn: account.outturn_minor,
      budget: account.budget_minor,
      variance: account.variance_minor,
      pct: account.variance_pct,
      reason: account.variance_pct_reason,
      status: account.status,
    })),
    { key: 'profit', label: 'Profit (income less costs)', actual: forecast.profit.actual_to_date_minor, remaining: null, outturn: forecast.profit.outturn_minor, budget: forecast.profit.budget_minor, variance: forecast.profit.variance_minor, pct: forecast.profit.variance_pct, reason: forecast.profit.variance_pct_reason, status: forecast.profit.status },
  ]
  const columns: RowColumn<OutturnRow>[] = [
    { key: 'label', header: 'Account', rowHeader: true, cell: (row) => row.label },
    { key: 'nature', header: 'Nature', cell: (row) => (row.nature ? (NATURE_LABEL[row.nature] ?? row.nature) : '-') },
    { key: 'actual', header: 'Actual to date (ledger)', align: 'right', cell: (row) => <Money minor={row.actual} code={code} testId={`fo-actual-${row.key}`} /> },
    { key: 'remaining', header: 'Forecast remaining', align: 'right', cell: (row) => (row.remaining === null ? '-' : <Money minor={row.remaining} code={code} testId={`fo-remaining-${row.key}`} />) },
    { key: 'outturn', header: 'Full-year outturn', align: 'right', cell: (row) => <Money minor={row.outturn} code={code} testId={`fo-outturn-${row.key}`} strong /> },
    { key: 'budget', header: 'Budget', align: 'right', cell: (row) => <Money minor={row.budget} code={code} testId={`fo-budget-${row.key}`} /> },
    { key: 'variance', header: 'Variance', align: 'right', cell: (row) => <Money minor={row.variance} code={code} testId={`fo-variance-${row.key}`} /> },
    { key: 'pct', header: 'Variance %', align: 'right', cell: (row) => <PctText value={row.pct} reason={row.reason} /> },
    { key: 'result', header: 'Result', cell: (row) => <span data-testid={`fo-status-${row.key}`}><VarianceBadge status={row.status} /></span> },
  ]
  return <RowList label="Full-year outturn against budget" rows={rows} columns={columns} rowKey={(row) => row.key} testId="outturn-table" />
}

function ForecastBody({ initial }: { initial: Forecast }) {
  const link = useDocLink()
  const company = useCompany()
  const navigate = useNavigate()
  const notice = useNotice()
  const [forecast, setForecast] = useState(initial)
  const [copying, setCopying] = useState(false)
  const units = company.functional_currency.minor_units
  const edits = useGridEdits(gridRowsOf(forecast), units)
  const [saving, setSaving] = useState(false)
  const [problem, setProblem] = useState<DetailResult>(null)
  const editable = forecast.allowed_actions.includes('edit_lines')
  const noun = `forecast ${forecast.code}`
  const allMonths = forecast.months.map((month) => month.period)

  async function save() {
    setSaving(true)
    setProblem(null)
    try {
      const count = edits.changes.length
      const next = await fpaApi.setForecastLines(forecast.id, edits.changes)
      setForecast(next)
      edits.reset()
      notice.show(`Saved ${count} ${count === 1 ? 'change' : 'changes'} to ${forecast.code}.`)
    } catch (error) {
      setProblem({ tone: 'error', message: error instanceof Error ? error.message : 'That did not work. Try again.' })
    } finally {
      setSaving(false)
    }
  }
  const step = (action: () => Promise<Forecast>) => async () => setForecast(await action())
  return (
    <div className="space-y-4">
      <Link to={link('/fpa/forecasts')} className="max-md:inline-flex max-md:min-h-11 max-md:items-center">Back to forecasts</Link>
      <section aria-labelledby="forecast-title" className="panel space-y-3 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <h2 id="forecast-title" className="text-lg font-semibold">
            {forecast.name}
          </h2>
          <span className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">{forecast.code}</span>
          <StatusBadge status={forecast.status} />
          <span className="meta">
            {fiscalYearLabel(forecast.fiscal_year)}, {forecast.currency_code}. Base budget {forecast.base_budget_code}. Actuals through {shortMonth(forecast.actuals_through)}.
          </span>
        </div>
        <HonestyNotes labels={forecast.labels} />
        <WorkflowMeta record={forecast} />
        <WorkflowBar
          noun={noun}
          status={forecast.status}
          allowed={forecast.allowed_actions}
          preparedBy={forecast.prepared_by}
          onSubmit={step(() => fpaApi.submitForecast(forecast.id))}
          onApprove={step(() => fpaApi.approveForecast(forecast.id))}
          onReject={async (reason) => setForecast(await fpaApi.rejectForecast(forecast.id, reason))}
          onDone={notice.show}
        >
          {forecast.allowed_actions.includes('copy') ? (
            <button type="button" className="btn-secondary" onClick={() => setCopying(true)}>
              Copy version
              {' '}
              <span className="sr-only">{`(${noun})`}</span>
            </button>
          ) : null}
          {forecast.allowed_actions.includes('export') ? (
            <a className="btn-secondary no-underline" href={forecastExportUrl(company.id, forecast.id)} download data-testid="export-csv">
              Export forecast (CSV)
            </a>
          ) : null}
        </WorkflowBar>
        <ResultNotice result={notice.result} />
        {copying ? (
          <CopyDialog
            forecast={forecast}
            months={allMonths}
            onCancel={() => setCopying(false)}
            onCopied={(copy) => {
              setCopying(false)
              navigate(link(`/fpa/forecasts/${copy.id}`))
            }}
          />
        ) : null}
      </section>

      <section aria-labelledby="outturn-grid-title" className="space-y-3">
        <h2 id="outturn-grid-title" className="text-base font-semibold">
          Outturn by account and month
        </h2>
        <p className="meta">
          Months marked &quot;actual (ledger)&quot; are read live from the posted ledger and cannot be edited. {editable ? 'The forecast months of this draft can be edited.' : `This version is ${forecast.status}, so its forecast months cannot be edited.`} Amounts are normal-side: income and costs are both positive.
        </p>
        {edits.rows.length > 0 ? (
          <MonthGrid label="Forecast outturn by account and month" currency={forecast.currency_code} months={forecast.months} edits={edits} units={units} testId="forecast-grid" />
        ) : (
          <EmptyState title="No lines">This version has no accounts.</EmptyState>
        )}
        {editable ? (
          <>
            <GridProblems problems={edits.problems} />
            <ResultNotice result={problem} />
            <div className="flex flex-wrap gap-3">
              <button type="button" className="btn-primary" disabled={saving || edits.changes.length === 0 || edits.problems.length > 0} onClick={() => void save()}>
                {saving ? 'Saving...' : `Save changes${edits.changes.length > 0 ? ` (${edits.changes.length})` : ''}`}
              </button>
              <button type="button" className="btn-secondary" disabled={saving} onClick={edits.reset}>
                Discard changes
              </button>
            </div>
            <AddForecastRow months={forecast.editable_months} edits={edits} />
          </>
        ) : null}
      </section>

      <section aria-labelledby="outturn-title" className="space-y-2">
        <h2 id="outturn-title" className="text-base font-semibold">
          Full-year outturn against budget
        </h2>
        <p className="meta">{forecast.sign_convention}</p>
        <OutturnTable forecast={forecast} />
      </section>

      {forecast.assumptions.length > 0 ? (
        <section aria-labelledby="assumptions-title" className="space-y-2">
          <h2 id="assumptions-title" className="text-base font-semibold">
            Assumptions this version was built from
          </h2>
          <ul className="list-inside list-disc">
            {forecast.assumptions.map((assumption) => (
              <li key={assumption.driver}>
                {DRIVER_LABEL[assumption.driver]} {assumption.value_pct}% from {shortMonth(assumption.from_period)}
                {assumption.note ? ` (${assumption.note})` : ''}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <ul className="meta list-inside list-disc">
        {forecast.notes.map((text) => (
          <li key={text}>{text}</li>
        ))}
      </ul>
    </div>
  )
}

function AddForecastRow({ months, edits }: { months: string[]; edits: ReturnType<typeof useGridEdits> }) {
  const id = useId()
  const [code, setCode] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      aria-label="Add an account row"
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        const result = edits.addRow(code, months)
        setProblem(result)
        if (result === null) setCode('')
      }}
    >
      <FormField id={id} label="Account code" required={false} hint="A profit and loss account that is not yet in the grid." error={problem ?? undefined}>
        {(props) => <input {...props} className="field w-40" value={code} onChange={(event) => setCode(event.target.value)} />}
      </FormField>
      <button type="submit" className="btn-secondary">
        Add row
      </button>
    </form>
  )
}

function ForecastDetailPageLoader() {
  const { id } = useParams()
  const rowId = Number(id)
  const resource = useResource(`forecast:${rowId}`, (signal) => fpaApi.forecast(rowId, signal))
  return (
    <ResourceView resource={resource} what="the forecast version" rows={6}>
      {(forecast) => <ForecastBody key={`${forecast.id}:${forecast.status}`} initial={forecast} />}
    </ResourceView>
  )
}

export function ForecastDetailPage() {
  return (
    <>
      <PageHeader title="Forecast version">The outturn of one forecast version, its workflow and the full-year view against budget.</PageHeader>
      <RequirePermission permission={P_FORECASTS_READ} what="forecasts">
        <ForecastDetailPageLoader />
      </RequirePermission>
    </>
  )
}
