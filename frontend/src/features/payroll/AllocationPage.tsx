import { useParams } from 'react-router'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { payrollApi } from '../../services/payrollApi'
import type { Allocation, AllocationLine } from '../../types/workforce'
import { Figure, type RowColumn } from '../bank/bankUi'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { Amount, BackLink, GuardedLink } from '../documents/DocumentUi'
import { RowList, Statement } from '../projects/projectsUi'
import { ALLOCATION_STATEMENT } from './payrollCommon'
import { PayrollLink, ScopeWarning } from './payrollUi'

function AllocationView({ data, code }: { data: Allocation; code: string }) {
  const link = useDocLink()
  const byCentre: RowColumn<Allocation['by_cost_centre'][number]>[] = [
    { key: 'code', header: 'Cost centre', rowHeader: true, cell: (row) => <span className="code">{row.code}</span> },
    { key: 'amount', header: 'Allocated employer cost', align: 'right', cell: (row) => <Amount minor={row.amount_minor} code={code} /> },
  ]
  const byProject: RowColumn<Allocation['by_project'][number]>[] = [
    {
      key: 'code',
      header: 'Project',
      rowHeader: true,
      cell: (row) => (
        <GuardedLink permission="projects.finance.read" to={link(`/projects/${row.project_id}`)} className="code">
          {row.code}
        </GuardedLink>
      ),
    },
    { key: 'amount', header: 'Allocated employer cost', align: 'right', cell: (row) => <Amount minor={row.amount_minor} code={code} /> },
  ]
  const lines: RowColumn<AllocationLine>[] = [
    { key: 'employee', header: 'Employee', rowHeader: true, cell: (row) => <span className="code">{row.employee_number}</span> },
    { key: 'centre', header: 'Cost centre', cell: (row) => `${row.cost_centre_code} ${row.cost_centre_name}` },
    { key: 'project', header: 'Project', cell: (row) => (row.project_code ? <span className="code">{row.project_code}</span> : <span className="meta">None</span>) },
    { key: 'share', header: 'Share', align: 'right', cell: (row) => <span className="num">{row.share}%</span> },
    { key: 'amount', header: 'Amount', align: 'right', cell: (row) => <Amount minor={row.amount_minor} code={code} /> },
  ]
  return (
    <div className="space-y-5">
      <BackLink to={link(`/payroll/runs/${data.run_id}`)}>Back to payroll run {data.run_number}</BackLink>
      <ScopeWarning value={data.scope_warning} />
      <Statement testId="allocation-statement">{ALLOCATION_STATEMENT}</Statement>
      {data.label && data.label !== ALLOCATION_STATEMENT ? <p className="meta">{data.label}</p> : null}
      <section aria-labelledby="alloc-total-heading" className="space-y-1">
        <h2 id="alloc-total-heading">Tie to the run</h2>
        <dl aria-labelledby="alloc-total-heading" className="panel p-4 max-md:p-3">
          <Figure term="Employer cost of the run" testId="alloc-employer-cost">
            <Amount minor={data.employer_cost_minor} code={code} />
          </Figure>
          <Figure term="Total allocated" testId="alloc-total">
            <Amount minor={data.total_minor} code={code} />
          </Figure>
          <Figure term="Difference" testId="alloc-difference">
            <Amount minor={data.difference_minor} code={code} />
            <span className="meta block text-right font-normal">{data.ties_to_employer_cost ? 'The allocation ties to the employer cost exactly.' : 'The allocation does not tie to the employer cost.'}</span>
          </Figure>
          <Figure term="Posted to the ledger">{data.posted ? 'Yes' : 'No, memo only'}</Figure>
        </dl>
      </section>
      <section aria-labelledby="alloc-centre-heading" className="space-y-2">
        <h2 id="alloc-centre-heading">By cost centre</h2>
        {data.by_cost_centre.length === 0 ? <p className="meta">No cost centre allocation.</p> : <RowList label="Allocation by cost centre" rows={data.by_cost_centre} columns={byCentre} rowKey={(row) => row.cost_centre_id} testId="alloc-by-cost-centre" />}
      </section>
      <section aria-labelledby="alloc-project-heading" className="space-y-2">
        <h2 id="alloc-project-heading">By project</h2>
        <p className="meta">Project allocation is a management view. It is not part of any project's actual cost in Project Finance.</p>
        {data.by_project.length === 0 ? <p className="meta">No part of this run is allocated to a project.</p> : <RowList label="Allocation by project" rows={data.by_project} columns={byProject} rowKey={(row) => row.project_id} testId="alloc-by-project" />}
      </section>
      <section aria-labelledby="alloc-lines-heading" className="space-y-2">
        <h2 id="alloc-lines-heading">By employee</h2>
        <RowList label="Allocation by employee" rows={data.lines} columns={lines} rowKey={(row) => `${row.employee_id}-${row.cost_centre_id}-${row.project_id ?? 0}`} />
      </section>
    </div>
  )
}

function AllocationBody({ id }: { id: number }) {
  const company = useCompany()
  const resource = useResource(`payroll-allocation:${company.id}:${id}`, (signal) => payrollApi.allocation(id, signal))
  return (
    <ResourceView resource={resource} what="the cost allocation" rows={5}>
      {(data) => <AllocationView data={data} code={company.functional_currency.code} />}
    </ResourceView>
  )
}

export function AllocationPage() {
  const id = Number(useParams().id)
  if (!Number.isInteger(id) || id <= 0) {
    return (
      <EmptyState title="Payroll run not found">
        That address is not a payroll run. <PayrollLink to="/payroll/runs">Back to payroll runs</PayrollLink>
      </EmptyState>
    )
  }
  return (
    <>
      <PageHeader title="Payroll cost allocation">The employer cost of a run split to cost centres and projects by each employee's allocation shares.</PageHeader>
      <RequirePermission permission="payroll.read" what="payroll cost allocation">
        <AllocationBody id={id} />
      </RequirePermission>
    </>
  )
}
