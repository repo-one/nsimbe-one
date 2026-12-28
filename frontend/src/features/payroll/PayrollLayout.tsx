import { Navigate, useLocation } from 'react-router'
import { useEntity } from '../../app/entity-context'
import { useCan } from '../../app/permissions'
import { SectionLayout } from '../documents/DocumentUi'
import { PAYROLL_SECTIONS } from './payrollCommon'

/** The sections this user may open in the selected entity: everyone gets "My pay"; the rest need their permission. */
function useSections() {
  const can = useCan()
  const { company } = useEntity()
  // In the group view nothing is judged (the layout asks for an entity first), so the full list is the entry.
  return company ? PAYROLL_SECTIONS.filter((section) => section.needs === null || can(section.needs)) : PAYROLL_SECTIONS
}

/** Payroll works in one entity at a time: the group view asks for an entity first. */
export function PayrollLayout() {
  const sections = useSections()
  return (
    <SectionLayout
      title="Payroll"
      intro="Payroll and Workforce work in one legal entity at a time. Payroll is built for the UK entity only, and its rules are illustrative."
      navLabel="Payroll sections"
      sections={sections}
    />
  )
}

/** `/payroll` opens the first section the user may use: runs, else employees, else their own pay. */
export function PayrollIndex() {
  const { search } = useLocation()
  const sections = useSections()
  const first = sections[0]?.path ?? '/payroll/my-pay'
  return <Navigate to={`${first}${search}`} replace />
}
