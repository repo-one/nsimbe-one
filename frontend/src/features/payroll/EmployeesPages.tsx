import { useId, useState, type FormEvent } from 'react'
import { useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useAnnouncement } from '../../hooks/useAnnouncer'
import { useResource } from '../../hooks/useResource'
import { formatDate, plural } from '../../services/format'
import { payrollApi } from '../../services/payrollApi'
import type { Employee, EmployeeStatus, EmployeeSummary } from '../../types/workforce'
import { Chip, Figure, type RowColumn } from '../bank/bankUi'
import { PAGE_SIZE, useCompany, useDocLink } from '../documents/documentCommon'
import { Amount, BackLink, DetailList, DetailShell, Field, Pager } from '../documents/DocumentUi'
import { RowList, Statement } from '../projects/projectsUi'
import { ALLOCATION_STATEMENT, EMPLOYEE_EDIT_STATEMENT, NOT_PROCESSED_LABEL, RUN_STATUS_LABEL } from './payrollCommon'
import { PayrollLink, ScopeWarning } from './payrollUi'

const EMPLOYMENT_LABEL: Record<string, string> = { permanent: 'Permanent', fixed_term: 'Fixed term' }
const STATUS_TEXT: Record<EmployeeStatus, string> = { active: 'Active', leaver: 'Leaver' }

/** The pay group of an employee, with the "not processed in the demo" label the API sends for a group the demo does not run. */
export function PayGroup({ employee }: { employee: Pick<EmployeeSummary, 'pay_group' | 'pay_group_processed' | 'pay_group_note'> }) {
  return (
    <span>
      <span className="code">{employee.pay_group}</span>
      {employee.pay_group_processed ? null : <span className="meta block">{employee.pay_group_note ?? NOT_PROCESSED_LABEL}</span>}
    </span>
  )
}

function EmployeesTable({ items, payVisible, code }: { items: EmployeeSummary[]; payVisible: boolean; code: string }) {
  const columns: RowColumn<EmployeeSummary>[] = [
    {
      key: 'employee',
      header: 'Employee',
      rowHeader: true,
      cell: (row) => (
        <>
          <PayrollLink to={`/payroll/employees/${row.id}`} className="code">
            {row.employee_number}
          </PayrollLink>
          <br />
          <span>{row.full_name}</span>
        </>
      ),
    },
    { key: 'title', header: 'Job title', cell: (row) => row.job_title },
    { key: 'dept', header: 'Department and cost centre', cell: (row) => `${row.department.name}, ${row.cost_centre.code}` },
    { key: 'group', header: 'Pay group', cell: (row) => <PayGroup employee={row} /> },
    { key: 'status', header: 'Status', cell: (row) => <Chip label={STATUS_TEXT[row.status]} tone={row.status === 'active' ? 'ok' : 'closed'} /> },
    ...(payVisible
      ? [
          {
            key: 'salary',
            header: 'Annual salary',
            align: 'right' as const,
            cell: (row: EmployeeSummary) => (row.annual_salary_minor === null ? <span className="meta">Not shown</span> : <Amount minor={row.annual_salary_minor} code={code} />),
          },
        ]
      : []),
  ]
  return <RowList label="Employees" rows={items} columns={columns} rowKey={(row) => row.id} testId="employees-table" />
}

function EmployeesBody() {
  const company = useCompany()
  const ids = { q: useId(), status: useId(), group: useId() }
  const [draft, setDraft] = useState({ q: '', status: '' as EmployeeStatus | '', pay_group: '' })
  const [applied, setApplied] = useState(draft)
  const [offset, setOffset] = useState(0)
  const resource = useResource(`employees:${company.id}:${applied.q}:${applied.status}:${applied.pay_group}:${offset}`, (signal) =>
    payrollApi.employees(company.id, { q: applied.q.trim(), status: applied.status || undefined, pay_group: applied.pay_group.trim(), limit: PAGE_SIZE, offset }, signal),
  )
  const summary = resource.data ? (resource.data.total === 0 ? 'No employees.' : `${plural(resource.data.total, 'employee')}.`) : null
  useAnnouncement(summary)
  function search(event: FormEvent) {
    event.preventDefault()
    setApplied(draft)
    setOffset(0)
  }
  return (
    <div className="space-y-4">
      <Statement testId="employee-edit-statement">{EMPLOYEE_EDIT_STATEMENT}</Statement>
      <Statement testId="population-statement">
        Employee records are master data for the whole entity. Only the pay group shown as processed has payroll runs in the demo ledger; employees in any other pay group are marked "{NOT_PROCESSED_LABEL}".
      </Statement>
      <form onSubmit={search} className="flex flex-wrap items-end gap-3" aria-label="Find employees">
        <div>
          <label htmlFor={ids.q} className="label">
            Name, number or title
          </label>
          <input id={ids.q} className="field w-60" value={draft.q} onChange={(event) => setDraft({ ...draft, q: event.target.value })} />
        </div>
        <div>
          <label htmlFor={ids.status} className="label">
            Status
          </label>
          <select id={ids.status} className="field w-40" value={draft.status} onChange={(event) => setDraft({ ...draft, status: event.target.value as EmployeeStatus | '' })}>
            <option value="">All</option>
            <option value="active">Active</option>
            <option value="leaver">Leaver</option>
          </select>
        </div>
        <div>
          <label htmlFor={ids.group} className="label">
            Pay group
          </label>
          <input id={ids.group} className="field w-44" value={draft.pay_group} onChange={(event) => setDraft({ ...draft, pay_group: event.target.value })} />
        </div>
        <button type="submit" className="btn-secondary">
          Search
        </button>
      </form>
      <ResourceView resource={resource} what="employees" rows={6}>
        {(page) =>
          page.total === 0 ? (
            <EmptyState title="No employees found">Change the search or the filters.</EmptyState>
          ) : (
            <div className="space-y-3">
              {page.pay_visible ? <ScopeWarning /> : <p className="meta">Pay details are visible only to HR/Payroll, finance, auditors and the employee.</p>}
              <EmployeesTable items={page.items} payVisible={page.pay_visible} code={company.functional_currency.code} />
              <Pager total={page.total} offset={offset} limit={PAGE_SIZE} shown={page.items.length} what="Employees" onPage={setOffset} />
            </div>
          )
        }
      </ResourceView>
    </div>
  )
}

export function EmployeesPage() {
  return (
    <>
      <PageHeader title="Employees">The employee master data of this entity: role, cost centre, pay group and line manager. Pay appears only for users who may see it.</PageHeader>
      <RequirePermission permission="workforce.employees.read" what="employees">
        <EmployeesBody />
      </RequirePermission>
    </>
  )
}

// ---- Detail ------------------------------------------------------------------------------------------------------------------------

export function PaySection({ employee }: { employee: Employee }) {
  const pay = employee.pay
  if (pay === null) return <p className="meta">Pay details are not shown to you. They are visible to HR/Payroll, finance, auditors and the employee.</p>
  const code = employee.currency_code
  return (
    <div className="space-y-5" data-testid="employee-pay">
      <ScopeWarning value={employee.scope_warning} />
      <section aria-labelledby="salary-heading" className="space-y-1">
        <h2 id="salary-heading">Salary</h2>
        <dl aria-labelledby="salary-heading" className="panel p-4 max-md:p-3">
          <Figure term="Annual salary now" testId="employee-annual-salary">
            {employee.annual_salary_minor === null ? <span className="meta">None on record</span> : <Amount minor={employee.annual_salary_minor} code={code} />}
          </Figure>
        </dl>
        {pay.salary_history.length > 0 ? (
          <RowList
            label="Salary history"
            rows={pay.salary_history}
            rowKey={(row) => row.id}
            columns={[
              { key: 'from', header: 'Effective from', rowHeader: true, cell: (row) => <span className="num">{formatDate(row.effective_from)}</span> },
              { key: 'salary', header: 'Annual salary', align: 'right', cell: (row) => <Amount minor={row.annual_salary_minor} code={code} /> },
            ]}
          />
        ) : null}
      </section>
      <section aria-labelledby="elements-heading" className="space-y-2">
        <h2 id="elements-heading">Allowances and deductions</h2>
        {pay.pay_elements.length === 0 ? (
          <p className="meta">No allowances or post-tax deductions.</p>
        ) : (
          <RowList
            label="Pay elements"
            rows={pay.pay_elements}
            rowKey={(row) => row.id}
            columns={[
              { key: 'name', header: 'Name', rowHeader: true, cell: (row) => row.name },
              { key: 'kind', header: 'Kind', cell: (row) => (row.kind === 'allowance' ? 'Allowance (paid)' : 'Post-tax deduction') },
              { key: 'amount', header: 'Per month', align: 'right', cell: (row) => <Amount minor={row.monthly_minor} code={code} /> },
              { key: 'account', header: 'Account', cell: (row) => <span className="code">{row.account_code}</span> },
              { key: 'from', header: 'From', cell: (row) => <span className="num">{formatDate(row.effective_from)}</span> },
            ]}
          />
        )}
      </section>
      <section aria-labelledby="alloc-heading" className="space-y-2">
        <h2 id="alloc-heading">Cost allocation shares</h2>
        <Statement>{pay.allocation_label || ALLOCATION_STATEMENT}</Statement>
        {pay.allocations.length === 0 ? (
          <p className="meta">No allocation shares.</p>
        ) : (
          <RowList
            label="Allocation share lines"
            rows={pay.allocations}
            rowKey={(row) => `${row.cost_centre.id}-${row.project?.id ?? 0}-${row.effective_from}`}
            columns={[
              { key: 'centre', header: 'Cost centre', rowHeader: true, cell: (row) => `${row.cost_centre.code} ${row.cost_centre.name}` },
              { key: 'project', header: 'Project', cell: (row) => (row.project ? <span className="code">{row.project.code}</span> : <span className="meta">None</span>) },
              { key: 'share', header: 'Share', align: 'right', cell: (row) => <span className="num">{row.share}%</span> },
              { key: 'from', header: 'From', cell: (row) => <span className="num">{formatDate(row.effective_from)}</span> },
            ]}
          />
        )}
      </section>
      <section aria-labelledby="payslips-heading" className="space-y-2">
        <h2 id="payslips-heading">Payslips</h2>
        {pay.payslips.length === 0 ? (
          <p className="meta">No payslips yet.</p>
        ) : (
          <RowList
            label="Payslips of this employee"
            rows={pay.payslips}
            rowKey={(row) => row.run_id}
            columns={[
              {
                key: 'run',
                header: 'Run',
                rowHeader: true,
                cell: (row) => (
                  <PayrollLink to={`/payroll/runs/${row.run_id}/payslips/${employee.id}`} className="code">
                    {row.run_number}
                  </PayrollLink>
                ),
              },
              { key: 'date', header: 'Pay date', cell: (row) => <span className="num">{formatDate(row.pay_date)}</span> },
              { key: 'status', header: 'Run status', cell: (row) => RUN_STATUS_LABEL[row.status as keyof typeof RUN_STATUS_LABEL] ?? row.status },
            ]}
          />
        )}
      </section>
    </div>
  )
}

export function EmployeeView({ employee, own = false }: { employee: Employee; own?: boolean }) {
  const link = useDocLink()
  const can = useCan()
  // Another employee's page is only reachable with workforce.employees.read; a caller reading their own record may not hold it.
  const mayOpenEmployees = can('workforce.employees.read')
  return (
    <div className="space-y-5">
      {own ? null : <BackLink to={link('/payroll/employees')}>Back to employees</BackLink>}
      <section aria-labelledby="employee-heading">
        <h2 id="employee-heading">Employee</h2>
        <DetailList>
          <Field term="Employee number">
            <span className="code">{employee.employee_number}</span>
          </Field>
          <Field term="Job title">{employee.job_title}</Field>
          <Field term="Department">{employee.department.name}</Field>
          <Field term="Cost centre">
            {employee.cost_centre.code} {employee.cost_centre.name}
          </Field>
          <Field term="Employment">{EMPLOYMENT_LABEL[employee.employment_type] ?? employee.employment_type}</Field>
          <Field term="Pay group">
            <PayGroup employee={employee} />
          </Field>
          <Field term="Status">{STATUS_TEXT[employee.status]}</Field>
          <Field term="Start date">{formatDate(employee.start_date)}</Field>
          {employee.leave_date ? <Field term="Leave date">{formatDate(employee.leave_date)}</Field> : null}
          <Field term="Line manager">
            {employee.line_manager && !mayOpenEmployees ? (
              <span>
                {employee.line_manager.full_name} ({employee.line_manager.employee_number})
              </span>
            ) : employee.line_manager ? (
              <PayrollLink to={`/payroll/employees/${employee.line_manager.id}`}>
                {employee.line_manager.full_name} ({employee.line_manager.employee_number})
              </PayrollLink>
            ) : (
              <span className="meta">None</span>
            )}
          </Field>
          <Field term="Linked user">{employee.has_linked_user ? 'Yes, can use self-service' : 'No'}</Field>
        </DetailList>
      </section>
      <PaySection employee={employee} />
    </div>
  )
}

export function EmployeeDetailPage() {
  const id = Number(useParams().id)
  if (!Number.isInteger(id) || id <= 0) {
    return (
      <EmptyState title="Employee not found">
        That address is not an employee. <PayrollLink to="/payroll/employees">Back to employees</PayrollLink>
      </EmptyState>
    )
  }
  return (
    <>
      <PageHeader title="Employee">One employee's record. Pay is shown only when the server returns it for your role.</PageHeader>
      <RequirePermission permission="workforce.employees.read" what="employees">
        <Statement testId="employee-edit-statement">{EMPLOYEE_EDIT_STATEMENT}</Statement>
        <DetailShell id={id} what="employee" load={(employeeId, signal) => payrollApi.employee(employeeId, signal)}>
          {(employee) => <EmployeeView employee={employee} />}
        </DetailShell>
      </RequirePermission>
    </>
  )
}
