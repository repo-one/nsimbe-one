import { Link, Navigate, Route, Routes, useLocation } from 'react-router'
import { AnnouncerProvider } from '../components/AnnouncerProvider'
import { PageHeader } from '../components/PageHeader'
import { AdminLayout } from '../features/admin/AdminLayout'
import { CalendarPage } from '../features/admin/CalendarPage'
import { OrganisationPage } from '../features/admin/OrganisationPage'
import { RolesPage } from '../features/admin/RolesPage'
import { UsersPage } from '../features/admin/UsersPage'
import { LoginPage } from '../features/auth/LoginPage'
import { AccountsPage } from '../features/gl/AccountsPage'
import { GlLayout } from '../features/gl/GlLayout'
import { JournalDetailPage } from '../features/gl/JournalDetailPage'
import { JournalEditPage, JournalNewPage } from '../features/gl/JournalFormPage'
import { JournalsPage } from '../features/gl/JournalsPage'
import { LedgerPage } from '../features/gl/LedgerPage'
import { TrialBalancePage } from '../features/gl/TrialBalancePage'
import { FinanceHome } from '../features/home/FinanceHome'
import { AppShell } from '../layouts/AppShell'
import { adminLandingPath } from './navigation'
import { RequireAuth } from './RequireAuth'
import { SessionProvider } from './SessionProvider'
import { useMe } from './session-context'

function AdminIndex() {
  const me = useMe()
  const { search } = useLocation()
  return <Navigate to={`${adminLandingPath(me.permissions)}${search}`} replace />
}

function GlIndex() {
  const { search } = useLocation()
  return <Navigate to={`/gl/journals${search}`} replace />
}

function NotFound() {
  const { search } = useLocation()
  return (
    <>
      <PageHeader title="Page not found">There is nothing at this address.</PageHeader>
      <Link to={`/${search}`}>Go to Finance Home</Link>
    </>
  )
}

export function App() {
  return (
    <AnnouncerProvider>
      <SessionProvider>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            element={
              <RequireAuth>
                <AppShell />
              </RequireAuth>
            }
          >
            <Route index element={<FinanceHome />} />
            <Route path="gl" element={<GlLayout />}>
              <Route index element={<GlIndex />} />
              <Route path="journals" element={<JournalsPage />} />
              <Route path="journals/new" element={<JournalNewPage />} />
              <Route path="journals/:id" element={<JournalDetailPage />} />
              <Route path="journals/:id/edit" element={<JournalEditPage />} />
              <Route path="accounts" element={<AccountsPage />} />
              <Route path="ledger" element={<LedgerPage />} />
              <Route path="trial-balance" element={<TrialBalancePage />} />
            </Route>
            <Route path="admin" element={<AdminLayout />}>
              <Route index element={<AdminIndex />} />
              <Route path="users" element={<UsersPage />} />
              <Route path="roles" element={<RolesPage />} />
              <Route path="organisation" element={<OrganisationPage />} />
              <Route path="calendar" element={<CalendarPage />} />
            </Route>
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </SessionProvider>
    </AnnouncerProvider>
  )
}
