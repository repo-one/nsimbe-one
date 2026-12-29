import { Navigate, useLocation } from 'react-router'
import { SectionLayout } from '../documents/DocumentUi'
import { FPA_SECTIONS } from './fpaCommon'

/** FP&A works in one legal entity at a time, in its functional currency: nothing is consolidated or translated. */
export function FpaLayout() {
  return (
    <SectionLayout
      title="FP&A"
      intro="Budgets, budget versus actual, forecast versions and what-if scenarios work in one legal entity at a time, in its functional currency. Actual figures are read from the posted ledger when you ask for them; nothing here posts a journal."
      navLabel="FP&A sections"
      sections={FPA_SECTIONS}
    />
  )
}

/** `/fpa` opens the budgets. */
export function FpaIndex() {
  const { search } = useLocation()
  return <Navigate to={`/fpa/budgets${search}`} replace />
}
