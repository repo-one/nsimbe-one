import { Navigate, useLocation } from 'react-router'
import { SectionLayout } from '../documents/DocumentUi'

const SECTIONS = [
  { path: '/expenses/claims', label: 'Claims' },
  { path: '/expenses/approvals', label: 'Approvals' },
  { path: '/expenses/reimbursements', label: 'Reimbursements' },
  { path: '/expenses/balances', label: 'Employee balances (2240)' },
] as const

export function ExpensesLayout() {
  return (
    <SectionLayout
      title="Expenses"
      intro="Expenses work in one legal entity at a time. Claims are approved by the claimant's line manager, then by finance, which posts them; reimbursement batches pay them."
      navLabel="Expenses sections"
      sections={SECTIONS}
    />
  )
}

export function ExpensesIndex() {
  const { search } = useLocation()
  return <Navigate to={`/expenses/claims${search}`} replace />
}
