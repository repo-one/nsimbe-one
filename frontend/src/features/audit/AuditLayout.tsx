import { Navigate, useLocation } from 'react-router'
import { useEntity } from '../../app/entity-context'
import { useCan } from '../../app/permissions'
import { useMe } from '../../app/session-context'
import { SectionLayout } from '../documents/DocumentUi'
import { AUDIT_SECTIONS, auditLandingPath } from './auditCommon'

/** The sections this caller may open in the selected entity. In the group view nothing is judged (the layout asks for an entity first). */
function useSections() {
  const can = useCan()
  const { company } = useEntity()
  return company ? AUDIT_SECTIONS.filter((section) => can(section.needs)) : AUDIT_SECTIONS
}

/** Audit and Controls works in one legal entity at a time: controls, the close and findings are judged per company. */
export function AuditLayout() {
  const sections = useSections()
  return (
    <SectionLayout
      title="Audit and Controls"
      intro="Period close, the control register, the audit log, findings, the compliance calendar and access work in one legal entity at a time. Control results are read from the live ledger when you ask; nothing here posts a journal."
      navLabel="Audit and Controls sections"
      sections={sections}
    />
  )
}

/** `/audit` opens the first section the caller may open. */
export function AuditIndex() {
  const { search } = useLocation()
  const me = useMe()
  return <Navigate to={`${auditLandingPath(me.permissions)}${search}`} replace />
}
