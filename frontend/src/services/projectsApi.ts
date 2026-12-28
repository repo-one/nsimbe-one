import type {
  ActualCosts,
  Billing,
  Commitments,
  CompanyRetention,
  CostReport,
  Portfolio,
  ProjectBudget,
  ProjectBudgetInput,
  ProjectFinance,
  ProjectForecast,
  ProjectForecastInput,
  ProjectTakeOn,
  ProjectTakeOnInput,
  ProjectVariation,
  ProjectVariationInput,
  ProjectVariations,
  RetentionRelease,
  RetentionReleaseInput,
  RetentionSchedule,
  WipInput,
  WipValuation,
  Page,
} from '../types/projects'
import { query, request } from './api'

const post = <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body })

/** Day 6 endpoints: project finance, budgets, take-on, variations, forecasts, WIP and retention. */
export const projectsApi = {
  // Portfolio and project figures
  portfolio: (companyId: number, asAt: string, signal?: AbortSignal) =>
    request<Portfolio>(`/project-finance${query({ company_id: companyId, as_at: asAt })}`, { signal }),
  finance: (projectId: number, asAt: string, signal?: AbortSignal) =>
    request<ProjectFinance>(`/projects/${projectId}/finance${query({ as_at: asAt })}`, { signal }),
  costReport: (projectId: number, asAt: string, signal?: AbortSignal) =>
    request<CostReport>(`/projects/${projectId}/cost-report${query({ as_at: asAt })}`, { signal }),
  actualCosts: (projectId: number, asAt: string, category: string | undefined, signal?: AbortSignal) =>
    request<ActualCosts>(`/projects/${projectId}/actual-costs${query({ as_at: asAt, category: category || undefined })}`, { signal }),
  commitments: (projectId: number, asAt: string, signal?: AbortSignal) =>
    request<Commitments>(`/projects/${projectId}/commitments${query({ as_at: asAt })}`, { signal }),
  billing: (projectId: number, asAt: string, signal?: AbortSignal) =>
    request<Billing>(`/projects/${projectId}/billing${query({ as_at: asAt })}`, { signal }),

  // Budgets
  budgets: (projectId: number, signal?: AbortSignal) => request<Page<ProjectBudget>>(`/projects/${projectId}/budgets`, { signal }),
  createBudget: (projectId: number, input: ProjectBudgetInput) => post<ProjectBudget>(`/projects/${projectId}/budgets`, input),
  approveBudget: (id: number) => post<ProjectBudget>(`/project-budgets/${id}/approve`),
  rejectBudget: (id: number, reason: string) => post<ProjectBudget>(`/project-budgets/${id}/reject`, { reason }),

  // Take-on (brought forward at go-live)
  takeOns: (projectId: number, signal?: AbortSignal) => request<Page<ProjectTakeOn>>(`/projects/${projectId}/take-on`, { signal }),
  createTakeOn: (projectId: number, input: ProjectTakeOnInput) => post<ProjectTakeOn>(`/projects/${projectId}/take-on`, input),
  approveTakeOn: (id: number) => post<ProjectTakeOn>(`/project-take-ons/${id}/approve`),
  rejectTakeOn: (id: number, reason: string) => post<ProjectTakeOn>(`/project-take-ons/${id}/reject`, { reason }),

  // Variations
  variations: (projectId: number, asAt: string, signal?: AbortSignal) =>
    request<ProjectVariations>(`/projects/${projectId}/variations${query({ as_at: asAt })}`, { signal }),
  createVariation: (projectId: number, input: ProjectVariationInput) => post<ProjectVariation>(`/projects/${projectId}/variations`, input),
  approveVariation: (id: number) => post<ProjectVariation>(`/project-variations/${id}/approve`),
  rejectVariation: (id: number, reason: string) => post<ProjectVariation>(`/project-variations/${id}/reject`, { reason }),

  // Forecasts
  forecasts: (projectId: number, signal?: AbortSignal) => request<Page<ProjectForecast>>(`/projects/${projectId}/forecasts`, { signal }),
  createForecast: (projectId: number, input: ProjectForecastInput) => post<ProjectForecast>(`/projects/${projectId}/forecasts`, input),
  approveForecast: (id: number) => post<ProjectForecast>(`/project-forecasts/${id}/approve`),
  rejectForecast: (id: number, reason: string) => post<ProjectForecast>(`/project-forecasts/${id}/reject`, { reason }),

  // Work in progress
  wipList: (companyId: number, periodId: number | undefined, signal?: AbortSignal) =>
    request<Page<WipValuation>>(`/work-in-progress${query({ company_id: companyId, period_id: periodId })}`, { signal }),
  prepareWip: (projectId: number, input: WipInput) => post<WipValuation>(`/projects/${projectId}/wip`, input),
  wip: (id: number, signal?: AbortSignal) => request<WipValuation>(`/work-in-progress/${id}`, { signal }),
  approveWip: (id: number) => post<WipValuation>(`/work-in-progress/${id}/approve`),
  rejectWip: (id: number, reason: string) => post<WipValuation>(`/work-in-progress/${id}/reject`, { reason }),

  // Retention
  retentionSchedule: (contractId: number, asAt: string, signal?: AbortSignal) =>
    request<RetentionSchedule>(`/contracts/${contractId}/retention${query({ as_at: asAt })}`, { signal }),
  companyRetention: (companyId: number, asAt: string, signal?: AbortSignal) =>
    request<CompanyRetention>(`/retention${query({ company_id: companyId, as_at: asAt })}`, { signal }),
  prepareRelease: (contractId: number, input: RetentionReleaseInput) => post<RetentionRelease>(`/contracts/${contractId}/retention-releases`, input),
  release: (id: number, signal?: AbortSignal) => request<RetentionRelease>(`/retention-releases/${id}`, { signal }),
  approveRelease: (id: number) => post<RetentionRelease>(`/retention-releases/${id}/approve`),
  rejectRelease: (id: number, reason: string) => post<RetentionRelease>(`/retention-releases/${id}/reject`, { reason }),
}
