import type {
  AssumptionInput,
  Budget,
  BudgetCreateInput,
  BudgetImportResult,
  BudgetPage,
  BudgetVarianceResult,
  Forecast,
  ForecastCopyInput,
  ForecastCreateInput,
  ForecastPage,
  LineInput,
  Scenario,
  ScenarioCreateInput,
  ScenarioPage,
} from '../types/fpa'
import { query, request } from './api'

const post = <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body })
const put = <T>(path: string, body: unknown) => request<T>(path, { method: 'PUT', body })

export interface VarianceParams {
  budget_id: number
  date_from: string
  date_to: string
  include_zero?: boolean
}

/** Day 8 FP&A endpoints: budgets, budget versus actual, forecast versions and what-if scenarios. */
export const fpaApi = {
  // Budgets
  budgets: (companyId: number, signal?: AbortSignal) => request<BudgetPage>(`/budgets${query({ company_id: companyId })}`, { signal }),
  budget: (id: number, signal?: AbortSignal) => request<Budget>(`/budgets/${id}`, { signal }),
  createBudget: (input: BudgetCreateInput) => post<Budget>('/budgets', input),
  setBudgetLines: (id: number, lines: LineInput[]) => put<Budget>(`/budgets/${id}/lines`, { lines }),
  /** `validateOnly` checks the file and returns its row errors (200) without importing anything. */
  importBudget: (id: number, csvText: string, validateOnly: boolean) => post<BudgetImportResult>(`/budgets/${id}/import`, { csv_text: csvText, validate_only: validateOnly }),
  submitBudget: (id: number) => post<Budget>(`/budgets/${id}/submit`),
  approveBudget: (id: number) => post<Budget>(`/budgets/${id}/approve`),
  rejectBudget: (id: number, reason: string) => post<Budget>(`/budgets/${id}/reject`, { reason }),
  variance: (companyId: number, params: VarianceParams, signal?: AbortSignal) =>
    request<BudgetVarianceResult>(
      `/budget-variance${query({ company_id: companyId, budget_id: params.budget_id, date_from: params.date_from, date_to: params.date_to, include_zero: params.include_zero ? 'true' : undefined })}`,
      { signal },
    ),

  // Forecast versions
  forecasts: (companyId: number, signal?: AbortSignal) => request<ForecastPage>(`/forecasts${query({ company_id: companyId })}`, { signal }),
  forecast: (id: number, signal?: AbortSignal) => request<Forecast>(`/forecasts/${id}`, { signal }),
  createForecast: (input: ForecastCreateInput) => post<Forecast>('/forecasts', input),
  setForecastLines: (id: number, lines: LineInput[]) => put<Forecast>(`/forecasts/${id}/lines`, { lines }),
  copyForecast: (id: number, input: ForecastCopyInput) => post<Forecast>(`/forecasts/${id}/copy`, input),
  submitForecast: (id: number) => post<Forecast>(`/forecasts/${id}/submit`),
  approveForecast: (id: number) => post<Forecast>(`/forecasts/${id}/approve`),
  rejectForecast: (id: number, reason: string) => post<Forecast>(`/forecasts/${id}/reject`, { reason }),

  // What-if scenarios
  scenarios: (companyId: number, signal?: AbortSignal) => request<ScenarioPage>(`/forecast-scenarios${query({ company_id: companyId })}`, { signal }),
  scenario: (id: number, signal?: AbortSignal) => request<Scenario>(`/forecast-scenarios/${id}`, { signal }),
  createScenario: (input: ScenarioCreateInput) => post<Scenario>('/forecast-scenarios', input),
  setAssumptions: (id: number, assumptions: AssumptionInput[]) => put<Scenario>(`/forecast-scenarios/${id}/assumptions`, { assumptions }),
  createVersion: (id: number, name: string) => post<Forecast>(`/forecast-scenarios/${id}/create-version`, { name }),
}

/** The CSV export of a forecast version: a plain link (the cookie session signs it; same engine call as the screen). */
export function forecastExportUrl(companyId: number, versionId: number): string {
  return `/api/v1/reports/forecast/export${query({ company_id: companyId, format: 'csv', version_id: versionId })}`
}
