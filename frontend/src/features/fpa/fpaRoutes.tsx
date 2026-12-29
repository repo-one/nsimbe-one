import { Route } from 'react-router'
import { BudgetDetailPage, BudgetsListPage } from './BudgetsPages'
import { ForecastDetailPage, ForecastsListPage } from './ForecastsPages'
import { FpaIndex, FpaLayout } from './FpaLayout'
import { ScenarioDetailPage, ScenariosListPage } from './ScenariosPages'
import { VariancePage } from './VariancePage'

/** The `/fpa` route tree. App.tsx places it inside the authenticated shell. */
export const fpaRoutes = (
  <Route path="fpa" element={<FpaLayout />}>
    <Route index element={<FpaIndex />} />
    <Route path="budgets" element={<BudgetsListPage />} />
    <Route path="budgets/:id" element={<BudgetDetailPage />} />
    <Route path="variance" element={<VariancePage />} />
    <Route path="forecasts" element={<ForecastsListPage />} />
    <Route path="forecasts/:id" element={<ForecastDetailPage />} />
    <Route path="scenarios" element={<ScenariosListPage />} />
    <Route path="scenarios/:id" element={<ScenarioDetailPage />} />
  </Route>
)
