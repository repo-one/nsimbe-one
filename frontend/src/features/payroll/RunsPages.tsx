import { useId, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useCan } from '../../app/permissions'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { isIsoDate } from '../../services/dates'
import { formatDate, plural } from '../../services/format'
import { payrollApi } from '../../services/payrollApi'
import type { RunStatus, RunSummary } from '../../types/workforce'
import { type RowColumn } from '../bank/bankUi'
import { PAGE_SIZE, useCompany, useDocLink } from '../documents/documentCommon'
import { Amount, BackLink, Pager } from '../documents/DocumentUi'
import { ErrorSummary, FormActions, FormField } from '../documents/FormKit'
import { summaryItems, useSubmission } from '../documents/formState'
import { RowList, Statement } from '../projects/projectsUi'
import { NOT_BUILT_STATEMENT, RUN_STATUS_LABEL, RUN_STATUS_ORDER } from './payrollCommon'
import { PayrollLink, RunStatusChip, ScopeWarning } from './payrollUi'

function RunsTable({ runs }: { runs: RunSummary[] }) {
  const columns: RowColumn<RunSummary>[] = [
    {
      key: 'run',
      header: 'Run',
      rowHeader: true,
      cell: (row) => (
        <PayrollLink to={`/payroll/runs/${row.id}`} className="code">
          {row.run_number}
        </PayrollLink>
      ),
    },
    { key: 'group', header: 'Pay group', cell: (row) => <span className="code">{row.pay_group}</span> },
    {
      key: 'period',
      header: 'Pay period',
      cell: (row) => (
        <span className="num">
          {formatDate(row.pay_period_start)} to {formatDate(row.pay_period_end)}
        </span>
      ),
    },
    { key: 'pay', header: 'Pay date', cell: (row) => <span className="num whitespace-nowrap">{formatDate(row.pay_date)}</span> },
    { key: 'status', header: 'Status', cell: (row) => <RunStatusChip status={row.status} /> },
    { key: 'employees', header: 'Employees', align: 'right', cell: (row) => <span className="num">{row.employee_count}</span> },
    { key: 'net', header: 'Net pay', align: 'right', cell: (row) => <Amount minor={row.total_net_pay_minor} code={row.currency_code} /> },
    { key: 'cost', header: 'Employer cost', align: 'right', cell: (row) => <Amount minor={row.total_employer_cost_minor} code={row.currency_code} /> },
  ]
  return <RowList label="Payroll runs" rows={runs} columns={columns} rowKey={(row) => row.id} testId="runs-table" />
}

function RunsBody() {
  const company = useCompany()
  const can = useCan()
  const [status, setStatus] = useState<RunStatus | ''>('')
  const [offset, setOffset] = useState(0)
  const statusId = useId()
  const resource = useResource(`payroll-runs:${company.id}:${status}:${offset}`, (signal) => payrollApi.runs(company.id, { status: status || undefined, limit: PAGE_SIZE, offset }, signal))
  const summary = resource.data ? (resource.data.total === 0 ? 'No payroll runs.' : `${plural(resource.data.total, 'payroll run')}.`) : null
  useAnnouncement(summary)
  return (
    <div className="space-y-4">
      <Statement testId="not-built-statement">{NOT_BUILT_STATEMENT}</Statement>
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor={statusId} className="label">
            Status
          </label>
          <select
            id={statusId}
            className="field w-56"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value as RunStatus | '')
              setOffset(0)
            }}
          >
            <option value="">All statuses</option>
            {RUN_STATUS_ORDER.map((value) => (
              <option key={value} value={value}>
                {RUN_STATUS_LABEL[value]}
              </option>
            ))}
          </select>
        </div>
        {can('payroll.prepare') ? (
          <PayrollLink to="/payroll/runs/new" className="btn-primary no-underline hover:text-white">
            New payroll run
          </PayrollLink>
        ) : null}
      </div>
      <ResourceView resource={resource} what="payroll runs" rows={5}>
        {(page) =>
          page.total === 0 ? (
            <EmptyState title="No payroll runs">{status ? `No run has the status ${RUN_STATUS_LABEL[status as RunStatus].toLowerCase()}.` : `Payroll runs of ${company.legal_name} appear here. A run is prepared by HR/Payroll and approved by someone else.`}</EmptyState>
          ) : (
            <div className="space-y-3">
              <ScopeWarning value={page.items[0]?.scope_warning} />
              <RunsTable runs={page.items} />
              <Pager total={page.total} offset={offset} limit={PAGE_SIZE} shown={page.items.length} what="Payroll runs" onPage={setOffset} />
              <p className="meta">
                Runs are per company, pay group and month. <PayrollLink to="/payroll/employees">Employees</PayrollLink> in a pay group that is not processed in the demo have no run.
              </p>
            </div>
          )
        }
      </ResourceView>
    </div>
  )
}

export function RunsPage() {
  return (
    <>
      <PageHeader title="Payroll runs">Monthly payroll runs: overtime inputs, calculation, approval, the payroll journal and net pay. All rules are illustrative.</PageHeader>
      <RequirePermission permission="payroll.read" what="payroll runs">
        <RunsBody />
      </RequirePermission>
    </>
  )
}

const FIELD_KEYS = ['pay_group', 'run_number', 'pay_period_start', 'pay_period_end', 'pay_date', 'gl_date', 'bank_account_code'] as const
type FieldKey = (typeof FIELD_KEYS)[number]

function NewRunForm() {
  const company = useCompany()
  const link = useDocLink()
  const navigate = useNavigate()
  const base = useId()
  const submission = useSubmission()
  const [values, setValues] = useState<Record<FieldKey, string>>({ pay_group: '', run_number: '', pay_period_start: '', pay_period_end: '', pay_date: '', gl_date: '', bank_account_code: '' })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const ids = Object.fromEntries(FIELD_KEYS.map((key) => [key, `${base}-${key}`])) as Record<FieldKey, string>
  const set = (key: FieldKey, text: string) => setValues((current) => ({ ...current, [key]: text }))
  const LABELS: Record<FieldKey, string> = {
    pay_group: 'Pay group',
    run_number: 'Run number',
    pay_period_start: 'Pay period start',
    pay_period_end: 'Pay period end',
    pay_date: 'Pay date',
    gl_date: 'GL date',
    bank_account_code: 'Pay-from bank account code',
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    const found: Record<string, string> = {}
    if (values.pay_group.trim() === '') found.pay_group = 'Enter the pay group.'
    for (const key of ['pay_period_start', 'pay_period_end', 'pay_date', 'gl_date'] as const) if (!isIsoDate(values[key])) found[key] = 'Enter a valid date.'
    if (values.bank_account_code.trim() === '') found.bank_account_code = 'Enter the code of the bank account that pays the net pay.'
    setErrors(found)
    if (Object.keys(found).length > 0) {
      submission.stop()
      return
    }
    await submission.run(
      async () => {
        const created = await payrollApi.createRun({
          company_id: company.id,
          pay_group: values.pay_group.trim(),
          pay_period_start: values.pay_period_start,
          pay_period_end: values.pay_period_end,
          pay_date: values.pay_date,
          gl_date: values.gl_date,
          bank_account_code: values.bank_account_code.trim(),
          ...(values.run_number.trim() ? { run_number: values.run_number.trim() } : {}),
        })
        void navigate(link(`/payroll/runs/${created.id}`), { state: { notice: `Payroll run ${created.run_number} was created as a draft.` } })
      },
      { locToField: (loc) => (FIELD_KEYS as readonly string[]).includes(String(loc[0])) ? String(loc[0]) : '' },
    )
  }
  const shown = { ...errors, ...(submission.problem?.fields ?? {}) }
  const show = (key: FieldKey) => (submission.tried ? shown[key] : undefined)
  const items = summaryItems(
    FIELD_KEYS.map((key) => ({ key, label: LABELS[key], id: ids[key] })),
    submission.tried ? shown : {},
    submission.problem?.message ?? null,
  )
  return (
    <form onSubmit={save} noValidate className="panel space-y-3 p-4" aria-label="New payroll run">
      <ErrorSummary items={items} attempt={submission.attempt} />
      <div className="grid gap-3 sm:grid-cols-2">
        <FormField id={ids.pay_group} label={LABELS.pay_group} required error={show('pay_group')} hint="For example the pay group of the employees this run pays.">
          {(props) => <input {...props} className="field" value={values.pay_group} onChange={(event) => set('pay_group', event.target.value)} />}
        </FormField>
        <FormField id={ids.run_number} label={LABELS.run_number} required={false} error={show('run_number')} hint="Left empty, the server numbers the run.">
          {(props) => <input {...props} className="field" value={values.run_number} onChange={(event) => set('run_number', event.target.value)} />}
        </FormField>
        {(['pay_period_start', 'pay_period_end', 'pay_date', 'gl_date'] as const).map((key) => (
          <FormField key={key} id={ids[key]} label={LABELS[key]} required error={show(key)}>
            {(props) => <input {...props} type="date" className="field w-44" value={values[key]} onChange={(event) => set(key, event.target.value)} />}
          </FormField>
        ))}
        <FormField id={ids.bank_account_code} label={LABELS.bank_account_code} required error={show('bank_account_code')} hint="The bank account the net pay is paid from.">
          {(props) => <input {...props} className="field" value={values.bank_account_code} onChange={(event) => set('bank_account_code', event.target.value)} />}
        </FormField>
      </div>
      <p className="meta">The GL date must be in an open period. One live run is allowed per pay group and month. The run uses the entity's illustrative rule set.</p>
      <FormActions busy={submission.busy} saveLabel="Create draft run" />
    </form>
  )
}

export function RunNewPage() {
  const link = useDocLink()
  return (
    <>
      <PageHeader title="New payroll run">A run starts as a draft. Overtime hours are entered, the payslips calculated and the run submitted for approval by someone else.</PageHeader>
      <BackLink to={link('/payroll/runs')}>Back to payroll runs</BackLink>
      <div className="mt-3">
        <RequirePermission permission="payroll.prepare" what="preparing payroll runs">
          <NewRunForm />
        </RequirePermission>
      </div>
    </>
  )
}
