import { SectionLayout } from '../documents/DocumentUi'

const SECTIONS = [
  { path: '/bank/accounts', label: 'Bank accounts' },
  { path: '/bank/statements', label: 'Statements' },
  { path: '/bank/reconciliations', label: 'Reconciliations' },
  { path: '/bank/suspense', label: 'Suspense' },
  { path: '/bank/balance-sheet', label: 'Balance sheet recs' },
] as const

export function BankLayout() {
  return (
    <SectionLayout
      title="Banking and Reconciliation"
      intro="Banking and Reconciliation works in one legal entity at a time. Figures in different currencies are never added together."
      navLabel="Banking and Reconciliation sections"
      sections={SECTIONS}
    />
  )
}
