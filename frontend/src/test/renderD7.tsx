import { render } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { RequireAuth } from '../app/RequireAuth'
import { SessionProvider } from '../app/SessionProvider'
import { AnnouncerProvider } from '../components/AnnouncerProvider'
import { AppShell } from '../layouts/AppShell'
import { TimesheetDetailPage } from '../features/contractors/TimesheetsPages'
import { ProcurementLayout } from '../features/procurement/ProcurementLayout'
import { PurchaseOrderDetailPage } from '../features/procurement/PurchaseOrdersPages'
import { requisitionRoutes } from '../features/procurement/requisitionRoutes'
import { expensesRoutes } from '../features/expenses/expensesRoutes'

function LocationProbe() {
  const location = useLocation()
  return <output data-testid="location">{`${location.pathname}${location.search}${location.hash}`}</output>
}

/**
 * Renders the Day 7 expense, requisition and timesheet routes inside the real providers and shell, exactly as App.tsx places
 * them, so these tests do not depend on how far `App.tsx` has been wired.
 */
export function renderD7(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <AnnouncerProvider>
        <SessionProvider>
          <Routes>
            <Route
              element={
                <RequireAuth>
                  <AppShell />
                </RequireAuth>
              }
            >
              {expensesRoutes}
              <Route path="ap/timesheets/:id" element={<TimesheetDetailPage />} />
              <Route path="procurement" element={<ProcurementLayout />}>
                {requisitionRoutes}
                <Route path="purchase-orders/:id" element={<PurchaseOrderDetailPage />} />
              </Route>
              <Route path="*" element={<p>Elsewhere</p>} />
            </Route>
          </Routes>
        </SessionProvider>
      </AnnouncerProvider>
      <LocationProbe />
    </MemoryRouter>,
  )
}
