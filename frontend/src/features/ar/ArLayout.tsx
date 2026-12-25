import { SectionLayout } from '../documents/DocumentUi'

const SECTIONS = [
  { path: '/ar/invoices', label: 'Invoices' },
  { path: '/ar/receipts', label: 'Receipts' },
  { path: '/ar/ageing', label: 'Debtor ageing' },
  { path: '/ar/customers', label: 'Customers' },
] as const

export function ArLayout() {
  return (
    <SectionLayout
      title="Accounts Receivable"
      intro="Accounts Receivable works in one legal entity at a time. Figures in different currencies are never added together."
      navLabel="Accounts Receivable sections"
      sections={SECTIONS}
    />
  )
}
