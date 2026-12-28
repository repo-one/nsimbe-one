import type {
  Allocation,
  Employee,
  EmployeeCreateInput,
  EmployeeFilters,
  EmployeePage,
  EmployeeUpdateInput,
  Liabilities,
  NetPayCandidatePage,
  PayslipDetail,
  Run,
  RunCreateInput,
  RunFilters,
  RunInputsBody,
  RunSummary,
  RuleSetPage,
  SalaryChangeInput,
  Workforce,
  Page,
} from '../types/workforce'
import { query, request } from './api'

const post = <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body })

/** Day 7 endpoints: workforce (employees, overview, rule sets) and payroll (runs, payslips, allocation, liabilities, loans). */
export const payrollApi = {
  // Workforce
  employees: (companyId: number, filters: EmployeeFilters, signal?: AbortSignal) =>
    request<EmployeePage>(`/employees${query({ company_id: companyId, q: filters.q || undefined, status: filters.status, pay_group: filters.pay_group || undefined, limit: filters.limit, offset: filters.offset })}`, { signal }),
  /** The caller's own employee record in this entity (404 when no employee is linked to the signed-in user). */
  ownEmployee: (companyId: number, signal?: AbortSignal) => request<Employee>(`/employees/me${query({ company_id: companyId })}`, { signal }),
  employee: (id: number, signal?: AbortSignal) => request<Employee>(`/employees/${id}`, { signal }),
  createEmployee: (input: EmployeeCreateInput) => post<Employee>('/employees', input),
  updateEmployee: (id: number, input: EmployeeUpdateInput) => request<Employee>(`/employees/${id}`, { method: 'PUT', body: input }),
  changeSalary: (id: number, input: SalaryChangeInput) => post<Employee>(`/employees/${id}/salary`, input),
  workforce: (companyId: number, signal?: AbortSignal) => request<Workforce>(`/workforce${query({ company_id: companyId })}`, { signal }),
  ruleSets: (companyId: number, signal?: AbortSignal) => request<RuleSetPage>(`/payroll-rule-sets${query({ company_id: companyId })}`, { signal }),

  // Runs
  runs: (companyId: number, filters: RunFilters, signal?: AbortSignal) =>
    request<Page<RunSummary>>(`/payroll-runs${query({ company_id: companyId, status: filters.status, limit: filters.limit, offset: filters.offset })}`, { signal }),
  createRun: (input: RunCreateInput) => post<Run>('/payroll-runs', input),
  run: (id: number, signal?: AbortSignal) => request<Run>(`/payroll-runs/${id}`, { signal }),
  setInputs: (id: number, body: RunInputsBody) => request<Run>(`/payroll-runs/${id}/inputs`, { method: 'PUT', body }),
  calculate: (id: number) => post<Run>(`/payroll-runs/${id}/calculate`),
  submit: (id: number) => post<Run>(`/payroll-runs/${id}/submit`),
  approve: (id: number) => post<Run>(`/payroll-runs/${id}/approve`),
  reject: (id: number, reason: string) => post<Run>(`/payroll-runs/${id}/reject`, { reason }),
  pay: (id: number) => post<Run>(`/payroll-runs/${id}/pay`),
  adoptNetPay: (id: number, journalId: number) => post<Run>(`/payroll-runs/${id}/adopt-net-pay`, { journal_id: journalId }),
  netPayCandidates: (id: number, signal?: AbortSignal) => request<NetPayCandidatePage>(`/payroll-runs/${id}/net-pay-candidates`, { signal }),
  allocation: (id: number, signal?: AbortSignal) => request<Allocation>(`/payroll-runs/${id}/allocation`, { signal }),
  payslip: (runId: number, employeeId: number, signal?: AbortSignal) => request<PayslipDetail>(`/payslips/${runId}/${employeeId}`, { signal }),

  // Liabilities and loans (the response carries the loan register with its ledger reconciliation)
  liabilities: (companyId: number, asAt: string, signal?: AbortSignal) =>
    request<Liabilities>(`/payroll-liabilities${query({ company_id: companyId, as_at: asAt })}`, { signal }),
}
