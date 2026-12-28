import { ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { RequirePermission } from '../../components/RequirePermission'
import { useResource } from '../../hooks/useResource'
import { payrollApi } from '../../services/payrollApi'
import type { ContractorRow, PayGroupRow, Workforce } from '../../types/workforce'
import { Chip, Figure, type RowColumn } from '../bank/bankUi'
import { ENGAGEMENT_LABEL, useCompany, useDocLink } from '../documents/documentCommon'
import { GuardedLink } from '../documents/DocumentUi'
import { RowList, Statement } from '../projects/projectsUi'
import { PayrollLink } from './payrollUi'

function PayGroups({ rows }: { rows: PayGroupRow[] }) {
  const columns: RowColumn<PayGroupRow>[] = [
    { key: 'group', header: 'Pay group', rowHeader: true, cell: (row) => <span className="code">{row.pay_group}</span> },
    { key: 'employees', header: 'Employees', align: 'right', cell: (row) => <span className="num">{row.employees}</span> },
    { key: 'processed', header: 'Payroll in the demo', cell: (row) => <Chip label={row.processed_in_demo ? 'Processed' : 'Not processed in the demo'} tone={row.processed_in_demo ? 'ok' : 'closed'} /> },
    { key: 'note', header: 'Note', cell: (row) => row.note },
  ]
  return <RowList label="Employees by pay group" rows={rows} columns={columns} rowKey={(row) => row.pay_group} testId="pay-groups" />
}

function Contractors({ rows }: { rows: ContractorRow[] }) {
  const link = useDocLink()
  const columns: RowColumn<ContractorRow>[] = [
    {
      key: 'contractor',
      header: 'Contractor',
      rowHeader: true,
      cell: (row) => (
        <>
          <GuardedLink permission="contractors.read" to={link(`/ap/contractors/${row.id}`)} className="code">
            {row.code}
          </GuardedLink>
          <br />
          <span>{row.name}</span>
        </>
      ),
    },
    { key: 'type', header: 'Engagement', cell: (row) => ENGAGEMENT_LABEL[row.engagement_type] ?? row.engagement_type },
    { key: 'active', header: 'Status', cell: (row) => <Chip label={row.is_active ? 'Active' : 'Inactive'} tone={row.is_active ? 'ok' : 'closed'} /> },
  ]
  return <RowList label="Contractors" rows={rows} columns={columns} rowKey={(row) => row.id} testId="contractors-table" />
}

function WorkforceView({ data }: { data: Workforce }) {
  return (
    <div className="space-y-5">
      <Statement testId="workforce-note">{data.note}</Statement>
      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-labelledby="employees-heading" className="min-w-0 space-y-3" data-testid="workforce-employees">
          <h2 id="employees-heading">Employees (on the payroll)</h2>
          <dl aria-labelledby="employees-heading" className="panel p-4 max-md:p-3">
            <Figure term="Employees" testId="workforce-employees-total">
              {data.employees.total}
            </Figure>
            <Figure term="Active" testId="workforce-employees-active">
              {data.employees.active}
            </Figure>
            <Figure term="Leavers" testId="workforce-employees-leavers">
              {data.employees.leavers}
            </Figure>
          </dl>
          <PayGroups rows={data.employees.by_pay_group} />
          <p>
            <PayrollLink to="/payroll/employees">All employees</PayrollLink>
          </p>
        </section>
        <section aria-labelledby="contractors-heading" className="min-w-0 space-y-3" data-testid="workforce-contractors">
          <h2 id="contractors-heading">Contractors (paid through accounts payable)</h2>
          {data.contractors === null ? (
            <p className="meta">Contractor figures are not shown to your role. They need contractors.read.</p>
          ) : (
            <>
              <dl aria-labelledby="contractors-heading" className="panel p-4 max-md:p-3">
                <Figure term="Contractors" testId="workforce-contractors-total">
                  {data.contractors.total}
                </Figure>
                <Figure term="Active" testId="workforce-contractors-active">
                  {data.contractors.active}
                </Figure>
              </dl>
              {data.contractors.items.length === 0 ? <p className="meta">No contractors.</p> : <Contractors rows={data.contractors.items} />}
              <p className="meta">Contractors are paid from approved timesheets through self-bills, not through payroll. Their pages are in Accounts Payable.</p>
            </>
          )}
        </section>
      </div>
    </div>
  )
}

function WorkforceBody() {
  const company = useCompany()
  const resource = useResource(`workforce:${company.id}`, (signal) => payrollApi.workforce(company.id, signal))
  return (
    <ResourceView resource={resource} what="the workforce overview" rows={6}>
      {(data) => <WorkforceView data={data} />}
    </ResourceView>
  )
}

export function WorkforcePage() {
  return (
    <>
      <PageHeader title="Workforce">Employees and contractors of this entity side by side. Employees are paid through payroll; contractors through approved timesheets and self-bills.</PageHeader>
      <RequirePermission permission="workforce.employees.read" what="the workforce overview">
        <WorkforceBody />
      </RequirePermission>
    </>
  )
}
