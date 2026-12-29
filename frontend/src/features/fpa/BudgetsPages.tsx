import { useId, useState, type ChangeEvent, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { ApiError } from '../../services/api'
import { fpaApi } from '../../services/fpaApi'
import type { Budget, BudgetHeader, ImportRowError } from '../../types/fpa'
import type { RowColumn } from '../bank/bankUi'
import { useCompany, useDocLink, type DetailResult } from '../documents/documentCommon'
import { ResultNotice, StatusBadge } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { RowList } from '../projects/projectsUi'
import { useNotice } from '../projects/useNotice'
import { fiscalYearOf } from '../reporting/reportingCommon'
import { HonestyNotes } from '../reporting/reportingUi'
import { csvAccountOfRow, fiscalYearLabel, NOT_BUILT, P_BUDGETS_MANAGE, P_BUDGETS_READ, rowErrorExtras, rowErrorsOf } from './fpaCommon'
import { GridProblems, MonthGrid, WorkflowBar, WorkflowMeta } from './fpaUi'
import { useGridEdits, type GridRow } from './gridEdits'

const WHAT = 'budgets'

function labelsOf(items: readonly { labels: string[] }[]): string[] {
  return [...new Set(items.flatMap((item) => item.labels))]
}

// ---- List and create -----------------------------------------------------------------------------------------------------

function BudgetForm({ onCancel }: { onCancel: () => void }) {
  const base = useId()
  const company = useCompany()
  const link = useDocLink()
  const navigate = useNavigate()
  const submission = useSubmission()
  const current = fiscalYearOf(new Date().toISOString().slice(0, 10), company.fiscal_year_start_month)
  const [name, setName] = useState('')
  const [year, setYear] = useState(String(current))
  const [code, setCode] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const ids = { name: `${base}-name`, year: `${base}-year`, code: `${base}-code` }

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (name.trim() === '') found.name = 'Enter a name, for example "Budget v1".'
    else if (name.trim().length > 150) found.name = 'Use at most 150 characters.'
    if (code.trim().length > 30) found.code = 'Use at most 30 characters.'
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    await submission.run(
      async () => {
        const created = await fpaApi.createBudget({ company_id: company.id, fiscal_year: Number(year), name: name.trim(), ...(code.trim() ? { code: code.trim() } : {}) })
        navigate(link(`/fpa/budgets/${created.id}`))
      },
      { codeToField: { duplicate_code: 'code' }, locToField: (loc) => String(loc[0] ?? '') },
    )
  }

  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: string) => (submission.tried ? shown[key] : undefined)
  const items = summaryItems(
    [
      { key: 'name', label: 'Name', id: ids.name },
      { key: 'code', label: 'Code', id: ids.code },
    ],
    submission.tried ? shown : {},
    submission.problem?.message ?? null,
  )
  const years = [current - 1, current, current + 1]
  return (
    <form className="panel space-y-3 p-4" aria-label="New budget" onSubmit={(event) => void save(event)} noValidate>
      <h2 className="text-base font-semibold">New budget</h2>
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-3 sm:grid-cols-3">
        <FormField id={ids.name} label="Name" required error={show('name')}>
          {(props) => <input {...props} className="field" value={name} maxLength={150} onChange={(event) => setName(event.target.value)} />}
        </FormField>
        <FormField id={ids.year} label="Financial year" required hint="The year the financial year starts in.">
          {(props) => (
            <select {...props} className="field" value={year} onChange={(event) => setYear(event.target.value)}>
              {years.map((value) => (
                <option key={value} value={value}>
                  {fiscalYearLabel(value)}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField id={ids.code} label="Code" required={false} hint="Left empty, the system assigns one." error={show('code')}>
          {(props) => <input {...props} className="field" value={code} maxLength={30} onChange={(event) => setCode(event.target.value)} />}
        </FormField>
      </div>
      <FormActions busy={submission.busy} saveLabel="Create draft budget">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
      </FormActions>
    </form>
  )
}

function BudgetsListBody() {
  const company = useCompany()
  const link = useDocLink()
  const can = useCan()
  const [creating, setCreating] = useState(false)
  const resource = useResource(`budgets:${company.id}`, (signal) => fpaApi.budgets(company.id, signal))
  const columns: RowColumn<BudgetHeader>[] = [
    {
      key: 'code',
      header: 'Budget',
      rowHeader: true,
      cell: (budget) => (
        <Link to={link(`/fpa/budgets/${budget.id}`)} className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">
          {budget.code}
        </Link>
      ),
    },
    { key: 'name', header: 'Name', cell: (budget) => budget.name },
    { key: 'year', header: 'Financial year', cell: (budget) => fiscalYearLabel(budget.fiscal_year) },
    { key: 'status', header: 'Status', cell: (budget) => <StatusBadge status={budget.status} /> },
    { key: 'by', header: 'Prepared by', cell: (budget) => budget.prepared_by?.full_name ?? '-' },
  ]
  return (
    <div className="space-y-4">
      {can(P_BUDGETS_MANAGE) ? (
        creating ? (
          <BudgetForm onCancel={() => setCreating(false)} />
        ) : (
          <div>
            <button type="button" className="btn-primary" onClick={() => setCreating(true)}>
              New budget
            </button>
          </div>
        )
      ) : null}
      <ResourceView resource={resource} what={WHAT} rows={4}>
        {(page) =>
          page.total === 0 ? (
            <EmptyState title="No budgets yet">{can(P_BUDGETS_MANAGE) ? 'Create a draft budget, then type the lines or import a CSV file.' : 'No budget has been prepared for this entity.'}</EmptyState>
          ) : (
            <div className="space-y-3">
              <HonestyNotes labels={labelsOf(page.items)} />
              <RowList label="Budgets" rows={page.items} columns={columns} rowKey={(budget) => budget.id} testId="budget-list" />
            </div>
          )
        }
      </ResourceView>
      <p className="meta">{NOT_BUILT}</p>
    </div>
  )
}

export function BudgetsListPage() {
  return (
    <>
      <PageHeader title="Budgets">A budget is prepared by account and month for one financial year, submitted, then approved by someone other than its preparer. One budget per year can be approved, and an approved budget cannot be edited.</PageHeader>
      <RequirePermission permission={P_BUDGETS_READ} what="budgets">
        <BudgetsListBody />
      </RequirePermission>
    </>
  )
}

// ---- CSV import ----------------------------------------------------------------------------------------------------------

function ImportErrors({ errors, csv, rowCount }: { errors: ImportRowError[]; csv: string; rowCount: number | null }) {
  const columns: RowColumn<ImportRowError>[] = [
    { key: 'row', header: 'Row', rowHeader: true, cell: (error) => <span className="num whitespace-nowrap" data-testid={`import-error-row-${error.row}`}>Row {error.row}</span> },
    { key: 'account', header: 'Account code', cell: (error) => <span className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">{error.account_code ?? csvAccountOfRow(csv, error.row) ?? '-'}</span> },
    {
      key: 'problem',
      header: 'Problem',
      cell: (error) => (
        <>
          <span className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">{error.code}</span> {error.message}
          {rowErrorExtras(error) ? <span className="meta block">{rowErrorExtras(error)}</span> : null}
        </>
      ),
    },
  ]
  return (
    <div className="space-y-2" data-testid="import-errors">
      <p role="alert" className="font-semibold text-danger-700">
        The file has {errors.length} {errors.length === 1 ? 'error' : 'errors'}{rowCount !== null ? ` in ${rowCount} data rows` : ''}. Nothing was imported. Row 1 is the header row.
      </p>
      <RowList label="Import errors" rows={errors} columns={columns} rowKey={(error) => `${error.row}-${error.code}`} />
    </div>
  )
}

const CSV_HELP = 'The header must be exactly account_code,period,amount. The period is YYYY-MM (a month of this financial year), the amount is in major units with exactly 2 decimals, for example 4000,2026-10,1250000.00. Profit and loss accounts only. Importing replaces every line of this draft.'

function CsvImport({ budget, onImported }: { budget: Budget; onImported: (budget: Budget, count: number) => void }) {
  const base = useId()
  const [csv, setCsv] = useState('')
  const [errors, setErrors] = useState<{ list: ImportRowError[]; rowCount: number | null; csv: string } | null>(null)
  const [outcome, setOutcome] = useState<DetailResult>(null)
  const [busy, setBusy] = useState(false)

  async function readFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    if (file) setCsv(await file.text())
  }

  async function run(validateOnly: boolean) {
    if (csv.trim() === '') {
      setErrors(null)
      setOutcome({ tone: 'error', message: 'Paste the CSV text or choose a file first.' })
      return
    }
    setBusy(true)
    setOutcome(null)
    setErrors(null)
    try {
      const result = await fpaApi.importBudget(budget.id, csv, validateOnly)
      if (!result.valid) {
        setErrors({ list: result.errors, rowCount: result.row_count, csv })
      } else if (validateOnly) {
        setOutcome({ tone: 'ok', message: `The file is valid: ${result.row_count} ${result.row_count === 1 ? 'row' : 'rows'} would be imported. Nothing has been imported yet.` })
      } else if (result.budget) {
        onImported(result.budget, result.imported)
        setCsv('')
      }
    } catch (error) {
      const list = error instanceof ApiError ? rowErrorsOf(error.detail) : []
      if (list.length > 0) setErrors({ list, rowCount: typeof (error as ApiError).detail?.row_count === 'number' ? ((error as ApiError).detail?.row_count as number) : null, csv })
      else setOutcome({ tone: 'error', message: error instanceof Error ? error.message : 'That did not work. Try again.' })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby={`${base}-title`} className="panel space-y-3 p-4" data-testid="csv-import">
      <h2 id={`${base}-title`} className="text-base font-semibold">
        Import lines from CSV
      </h2>
      <p className="meta">{CSV_HELP}</p>
      <FormField id={`${base}-text`} label="CSV text" required={false}>
        {(props) => <textarea {...props} className="field min-h-32 py-1 font-mono" rows={6} spellCheck={false} value={csv} onChange={(event) => setCsv(event.target.value)} />}
      </FormField>
      <div>
        <label htmlFor={`${base}-file`} className="label">
          Or choose a CSV file
        </label>
        <input id={`${base}-file`} type="file" accept=".csv,text/csv" className="field" onChange={(event) => void readFile(event)} />
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-secondary" disabled={busy} onClick={() => void run(true)}>
          Check file (no import)
        </button>
        <button type="button" className="btn-primary" disabled={busy} onClick={() => void run(false)}>
          Import file
        </button>
      </div>
      <ResultNotice result={outcome} />
      {errors ? <ImportErrors errors={errors.list} csv={errors.csv} rowCount={errors.rowCount} /> : null}
    </section>
  )
}

// ---- One budget ----------------------------------------------------------------------------------------------------------

/** The saved lines as grid rows: one per account in code order, one cell per month of the year. */
function gridRowsOf(budget: Budget): GridRow[] {
  const editable = budget.allowed_actions.includes('edit_lines')
  const names = new Map<string, string>()
  const amounts = new Map<string, number>()
  for (const line of budget.lines) {
    names.set(line.account_code, line.account_name)
    amounts.set(`${line.account_code}|${line.period}`, line.amount_minor)
  }
  return [...names.keys()]
    .sort()
    .map((code) => ({ code, name: names.get(code) ?? '', cells: budget.months.map((period) => ({ period, minor: amounts.get(`${code}|${period}`) ?? null, editable })) }))
}

function AddRow({ months, edits, onAdd }: { months: string[]; edits: ReturnType<typeof useGridEdits>; onAdd?: () => void }) {
  const id = useId()
  const [code, setCode] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  function add(event: FormEvent) {
    event.preventDefault()
    const result = edits.addRow(code, months)
    setProblem(result)
    if (result === null) {
      setCode('')
      onAdd?.()
    }
  }
  return (
    <form className="flex flex-wrap items-end gap-2" aria-label="Add an account row" onSubmit={add} noValidate>
      <FormField id={id} label="Account code" required={false} hint="A profit and loss account, for example 6300." error={problem ?? undefined}>
        {(props) => <input {...props} className="field w-40" value={code} onChange={(event) => setCode(event.target.value)} />}
      </FormField>
      <button type="submit" className="btn-secondary">
        Add row
      </button>
    </form>
  )
}

function BudgetBody({ initial }: { initial: Budget }) {
  const link = useDocLink()
  const company = useCompany()
  const notice = useNotice()
  const [budget, setBudget] = useState(initial)
  const units = company.functional_currency.minor_units
  const edits = useGridEdits(gridRowsOf(budget), units)
  const [saving, setSaving] = useState(false)
  const [problem, setProblem] = useState<DetailResult>(null)
  const editable = budget.allowed_actions.includes('edit_lines')
  const noun = `budget ${budget.code}`

  function replace(next: Budget, message: string) {
    setBudget(next)
    edits.reset()
    setProblem(null)
    notice.show(message)
  }

  async function save() {
    setSaving(true)
    setProblem(null)
    try {
      const next = await fpaApi.setBudgetLines(budget.id, edits.changes)
      replace(next, `Saved ${edits.changes.length} ${edits.changes.length === 1 ? 'change' : 'changes'} to ${budget.code}.`)
    } catch (error) {
      setProblem({ tone: 'error', message: error instanceof Error ? error.message : 'That did not work. Try again.' })
    } finally {
      setSaving(false)
    }
  }

  const workflow = (action: () => Promise<Budget>) => async () => setBudget(await action())
  const hasRows = edits.rows.length > 0
  return (
    <div className="space-y-4">
      <Link to={link('/fpa/budgets')} className="max-md:inline-flex max-md:min-h-11 max-md:items-center">Back to budgets</Link>
      <section aria-labelledby="budget-title" className="panel space-y-3 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <h2 id="budget-title" className="text-lg font-semibold">
            {budget.name}
          </h2>
          <span className="code max-md:inline-flex max-md:min-h-11 max-md:items-center">{budget.code}</span>
          <StatusBadge status={budget.status} />
          <span className="meta">{fiscalYearLabel(budget.fiscal_year)}, {budget.currency_code}</span>
        </div>
        <HonestyNotes labels={budget.labels} extra={[budget.note]} />
        <WorkflowMeta record={budget} />
        <WorkflowBar
          noun={noun}
          status={budget.status}
          allowed={budget.allowed_actions}
          preparedBy={budget.prepared_by}
          onSubmit={workflow(() => fpaApi.submitBudget(budget.id))}
          onApprove={workflow(() => fpaApi.approveBudget(budget.id))}
          onReject={async (reason) => setBudget(await fpaApi.rejectBudget(budget.id, reason))}
          onDone={notice.show}
        />
        <ResultNotice result={notice.result} />
      </section>

      <section aria-labelledby="grid-title" className="space-y-3">
        <h2 id="grid-title" className="text-base font-semibold">
          Lines by account and month
        </h2>
        <p className="meta">
          Amounts are in {budget.currency_code}, normal-side: income and costs are both positive. {editable ? 'This budget is a draft, so the amounts can be edited.' : `This budget is ${budget.status}, so its lines cannot be edited.`}
        </p>
        {hasRows ? (
          <MonthGrid label="Budget lines by account and month" currency={budget.currency_code} months={budget.months.map((period) => ({ period }))} edits={edits} units={units} testId="budget-grid" />
        ) : (
          <EmptyState title="No lines yet">{editable ? 'Add an account row below, or import a CSV file.' : 'This budget has no lines.'}</EmptyState>
        )}
        {editable ? (
          <>
            <GridProblems problems={edits.problems} />
            <ResultNotice result={problem} />
            <div className="flex flex-wrap items-end gap-3">
              <button type="button" className="btn-primary" disabled={saving || edits.changes.length === 0 || edits.problems.length > 0} onClick={() => void save()}>
                {saving ? 'Saving...' : `Save changes${edits.changes.length > 0 ? ` (${edits.changes.length})` : ''}`}
              </button>
              <button type="button" className="btn-secondary" disabled={saving} onClick={edits.reset}>
                Discard changes
              </button>
            </div>
            <AddRow months={budget.months} edits={edits} />
          </>
        ) : null}
      </section>

      {budget.allowed_actions.includes('import') ? <CsvImport budget={budget} onImported={(next, count) => replace(next, `Imported ${count} ${count === 1 ? 'line' : 'lines'} into ${budget.code}. The draft's earlier lines were replaced.`)} /> : null}
    </div>
  )
}

function BudgetDetailPageLoader() {
  const { id } = useParams()
  const rowId = Number(id)
  const resource = useResource(`budget:${rowId}`, (signal) => fpaApi.budget(rowId, signal))
  return (
    <ResourceView resource={resource} what="the budget" rows={6}>
      {(budget) => <BudgetBody key={`${budget.id}:${budget.status}:${budget.lines.length}`} initial={budget} />}
    </ResourceView>
  )
}

export function BudgetDetailPage() {
  return (
    <>
      <PageHeader title="Budget">The lines of one budget, its workflow and the CSV import.</PageHeader>
      <RequirePermission permission={P_BUDGETS_READ} what="budgets">
        <BudgetDetailPageLoader />
      </RequirePermission>
    </>
  )
}
