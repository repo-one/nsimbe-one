import { SectionLayout } from '../documents/DocumentUi'

const SECTIONS = [
  { path: '/procurement/purchase-orders', label: 'Purchase orders' },
  { path: '/procurement/requisitions', label: 'Requisitions' },
] as const

export function ProcurementLayout() {
  return (
    <SectionLayout
      title="Procurement"
      intro="Procurement works in one legal entity at a time. Purchase orders are approved by a second person; goods receipts are recorded against approved orders."
      navLabel="Procurement sections"
      sections={SECTIONS}
    />
  )
}
