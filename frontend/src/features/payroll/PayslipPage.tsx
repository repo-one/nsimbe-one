import { useParams } from 'react-router'
import { useCan } from '../../app/permissions'
import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { useResource } from '../../hooks/useResource'
import { formatDate } from '../../services/format'
import { formatCenti } from '../../services/quantity'
import { payrollApi } from '../../services/payrollApi'
import type { ComponentKey, PayslipDetail } from '../../types/workforce'
import { Figure } from '../bank/bankUi'
import { useCompany, useDocLink } from '../documents/documentCommon'
import { Amount, BackLink, DetailList, Field } from '../documents/DocumentUi'
import { COMPONENT_LABEL, RUN_STATUS_LABEL } from './payrollCommon'
import { PayrollLink, ScopeWarning } from './payrollUi'

const GROUPS: { id: string; title: string; keys: ComponentKey[] }[] = [
  { id: 'earnings', title: 'Earnings', keys: ['salary_minor', 'overtime_minor', 'allowances_minor', 'gross_pay_minor'] },
  { id: 'deductions', title: 'Deductions from pay', keys: ['employee_pension_minor', 'income_tax_minor', 'employee_nic_minor', 'other_deductions_minor'] },
  { id: 'net', title: 'Net pay', keys: ['net_pay_minor'] },
  { id: 'employer', title: 'Employer costs, not paid to the employee', keys: ['employer_nic_minor', 'employer_pension_minor', 'employer_cost_minor'] },
]

function PayslipView({ slip }: { slip: PayslipDetail }) {
  const link = useDocLink()
  // A caller without payroll.read is reading their own payslip: the run page is not theirs to open.
  const mayOpenRun = useCan()('payroll.read')
  const status = RUN_STATUS_LABEL[slip.run_status as keyof typeof RUN_STATUS_LABEL] ?? slip.run_status
  return (
    <div className="space-y-5">
      {mayOpenRun ? <BackLink to={link(`/payroll/runs/${slip.run_id}`)}>Back to payroll run {slip.run_number}</BackLink> : <BackLink to={link('/payroll/my-pay')}>Back to my pay</BackLink>}
      <ScopeWarning value={slip.scope_warning} />
      <DetailList>
        <Field term="Employee">
          <span className="code">{slip.employee_number}</span> {slip.employee_name}, {slip.job_title}
        </Field>
        <Field term="Payroll run">
          {mayOpenRun ? (
            <PayrollLink to={`/payroll/runs/${slip.run_id}`} className="code">
              {slip.run_number}
            </PayrollLink>
          ) : (
            <span className="code">{slip.run_number}</span>
          )}{' '}
          <span className="meta">{status}</span>
        </Field>
        <Field term="Pay period">
          {formatDate(slip.pay_period_start)} to {formatDate(slip.pay_period_end)}
        </Field>
        <Field term="Pay date">{formatDate(slip.pay_date)}</Field>
        <Field term="Cost centre">
          {slip.cost_centre.code} {slip.cost_centre.name}
        </Field>
        <Field term="Overtime hours">
          <span className="num">{formatCenti(slip.overtime_hours_centi)}</span>
        </Field>
      </DetailList>
      {GROUPS.map((group) => (
        <section key={group.id} aria-labelledby={`slip-${group.id}`} className="space-y-1">
          <h2 id={`slip-${group.id}`}>{group.title}</h2>
          <dl aria-labelledby={`slip-${group.id}`} className="panel p-4 max-md:p-3">
            {group.keys.map((key) => {
              const value = slip.components[key]
              return (
                <Figure key={key} term={COMPONENT_LABEL[key]} testId={`pr-${slip.employee_number}-${key}`} strong={key === 'net_pay_minor' || key === 'gross_pay_minor'}>
                  {value === null ? <span className="meta">Not calculated</span> : <Amount minor={value} code={slip.currency_code} />}
                </Figure>
              )
            })}
          </dl>
        </section>
      ))}
      <p className="meta">Income tax, NIC and pension are computed with illustrative flat rules. Each component is rounded once, half up, to the penny.</p>
    </div>
  )
}

function PayslipBody({ runId, employeeId }: { runId: number; employeeId: number }) {
  const company = useCompany()
  const resource = useResource(`payslip:${company.id}:${runId}:${employeeId}`, (signal) => payrollApi.payslip(runId, employeeId, signal))
  return (
    <ResourceView resource={resource} what="the payslip" rows={6}>
      {(slip) => <PayslipView slip={slip} />}
    </ResourceView>
  )
}

export function PayslipPage() {
  const params = useParams()
  const runId = Number(params.runId)
  const employeeId = Number(params.employeeId)
  if (!Number.isInteger(runId) || runId <= 0 || !Number.isInteger(employeeId) || employeeId <= 0) {
    return (
      <EmptyState title="Payslip not found">
        That address is not a payslip. <PayrollLink to="/payroll/my-pay">Back to my pay</PayrollLink>
      </EmptyState>
    )
  }
  return (
    <>
      <PageHeader title="Payslip">One employee's pay for one payroll run. A payslip is visible once the run is approved to the employee, and always to payroll and finance users.</PageHeader>
      <PayslipBody runId={runId} employeeId={employeeId} />
    </>
  )
}
