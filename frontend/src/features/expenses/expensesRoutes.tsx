import { Route } from 'react-router'
import { BalancesPage } from './BalancesPage'
import { ClaimEditPage, ClaimNewPage } from './ClaimFormPage'
import { ClaimDetailPage, ClaimsPage } from './ClaimsPages'
import { ExpenseApprovalsPage } from './ExpenseApprovalsPage'
import { ExpensesIndex, ExpensesLayout } from './ExpensesLayout'
import { ReimbursementDetailPage, ReimbursementsPage } from './ReimbursementsPages'

/** The `/expenses` route tree. App.tsx places it inside the authenticated shell. */
export const expensesRoutes = (
  <Route path="expenses" element={<ExpensesLayout />}>
    <Route index element={<ExpensesIndex />} />
    <Route path="claims" element={<ClaimsPage />} />
    <Route path="claims/new" element={<ClaimNewPage />} />
    <Route path="claims/:id" element={<ClaimDetailPage />} />
    <Route path="claims/:id/edit" element={<ClaimEditPage />} />
    <Route path="approvals" element={<ExpenseApprovalsPage />} />
    <Route path="reimbursements" element={<ReimbursementsPage />} />
    <Route path="reimbursements/:id" element={<ReimbursementDetailPage />} />
    <Route path="balances" element={<BalancesPage />} />
  </Route>
)
