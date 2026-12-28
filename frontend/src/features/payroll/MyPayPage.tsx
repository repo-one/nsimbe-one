import { EmptyState, ResourceView } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'
import { useResource } from '../../hooks/useResource'
import { ApiError } from '../../services/api'
import { payrollApi } from '../../services/payrollApi'
import { useCompany } from '../documents/documentCommon'
import { Statement } from '../projects/projectsUi'
import { EmployeeView } from './EmployeesPages'

/**
 * Self-service: the signed-in user's own employee record, pay and payslips, for any user with a linked employee.
 * The record comes from `GET /employees/me`; the server decides what may be read and answers 404 when no employee
 * is linked to the user in this entity (shown as an honest empty state, never a guess).
 */
function MyPayBody() {
  const company = useCompany()
  const resource = useResource(`my-employee:${company.id}`, async (signal) => {
    try {
      return await payrollApi.ownEmployee(company.id, signal)
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null
      throw error
    }
  })
  return (
    <ResourceView resource={resource} what="my employee record" rows={4}>
      {(employee) =>
        employee === null ? (
          <EmptyState title="No employee record linked to you in this entity">
            No employee record is linked to your sign-in in {company.code}. Ask HR/Payroll to link your user to your employee record.
          </EmptyState>
        ) : (
          <div className="space-y-4">
            <Statement testId="my-pay-statement">Only your own record and your own payslips are shown here. A payslip appears once its payroll run is approved.</Statement>
            <EmployeeView employee={employee} own />
          </div>
        )
      }
    </ResourceView>
  )
}

export function MyPayPage() {
  return (
    <>
      <PageHeader title="My pay">Your own employee record, pay and payslips in this entity.</PageHeader>
      <MyPayBody />
    </>
  )
}
