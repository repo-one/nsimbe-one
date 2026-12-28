import type { CostFlow } from '../types/workforce'
import { request } from './api'

/** Day 7 timesheet cost flow: how an approved timesheet reaches the books (accrual, invoice, payment, dispute). */
export const timesheetsApi = {
  costFlow: (timesheetId: number, signal?: AbortSignal) => request<CostFlow>(`/timesheets/${timesheetId}/cost-flow`, { signal }),
}
