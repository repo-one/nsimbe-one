import { SectionLayout } from '../documents/DocumentUi'

const SECTIONS = [
  { path: '/ap/invoices', label: 'Invoices' },
  { path: '/ap/credit-notes', label: 'Credit notes' },
  { path: '/ap/payment-batches', label: 'Payment batches' },
  { path: '/ap/suppliers', label: 'Suppliers' },
  { path: '/ap/contractors', label: 'Contractors' },
  { path: '/ap/timesheets', label: 'Timesheets' },
] as const

export function ApLayout() {
  return (
    <SectionLayout
      title="Accounts Payable"
      intro="Accounts Payable works in one legal entity at a time. Figures in different currencies are never added together."
      navLabel="Accounts Payable sections"
      sections={SECTIONS}
    />
  )
}
