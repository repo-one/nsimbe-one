import { Navigate, useLocation } from 'react-router'
import { useEntity } from '../../app/entity-context'
import { useCan } from '../../app/permissions'
import { SectionLayout } from '../documents/DocumentUi'
import { REPORT_SECTIONS } from './reportingCommon'

/** The sections this user may open in the selected entity. In the group view nothing is judged (the layout asks for an entity first). */
function useSections() {
  const can = useCan()
  const { company } = useEntity()
  return company ? REPORT_SECTIONS.filter((section) => can(section.needs)) : REPORT_SECTIONS
}

/** Reporting works in one legal entity at a time, in its functional currency: nothing is consolidated or translated. */
export function ReportingLayout() {
  const sections = useSections()
  return (
    <SectionLayout
      title="Reporting"
      intro="Financial statements, project profitability and the monthly management accounts work in one legal entity at a time, in its functional currency. Every figure is computed from the posted ledger when you ask for it."
      navLabel="Reporting sections"
      sections={sections}
    />
  )
}

/** `/reports` opens the first section the user may open (a project manager lands on project profitability). */
export function ReportingIndex() {
  const { search } = useLocation()
  const sections = useSections()
  const first = sections[0]?.path ?? '/reports/trial-balance'
  return <Navigate to={`${first}${search}`} replace />
}
