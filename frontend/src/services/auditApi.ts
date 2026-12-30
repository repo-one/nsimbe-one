import type {
  ActionComplete,
  ActionCreate,
  ApprovalMatrixPage,
  Attachment,
  AttachmentUpload,
  AuditLogFilters,
  AuditPage,
  Backup,
  BackupPage,
  CloseAttemptDetail,
  CloseAttemptResponse,
  ClosePage,
  ComplianceComplete,
  ComplianceFilters,
  CompliancePage,
  ControlCategory,
  ControlDetail,
  ControlPage,
  ControlTestCreate,
  ControlTestDetail,
  ControlTestPage,
  ControlTestUpdate,
  EvidenceCreate,
  FindingClose,
  FindingCreate,
  FindingDetail,
  FindingEvidenceCreate,
  FindingFilters,
  FindingPage,
  ReopenResponse,
  RolePermissionMatrix,
  SodConflictPage,
  TestStatus,
  TrailPage,
  UserAccessPage,
} from '../types/audit'
import { query, request } from './api'

const post = <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body })
const put = <T>(path: string, body?: unknown) => request<T>(path, { method: 'PUT', body })
/** A boolean filter is sent only when it is on: the server's default is off. */
const flag = (value: boolean | undefined): 'true' | undefined => (value ? 'true' : undefined)

const logParams = (filters: AuditLogFilters) => ({
  company_id: filters.company_id,
  user_id: filters.user_id,
  action: filters.action || undefined,
  entity_type: filters.entity_type || undefined,
  entity_id: filters.entity_id || undefined,
  date_from: filters.date_from || undefined,
  date_to: filters.date_to || undefined,
})

/** The audit log as a CSV download: a plain link, the cookie session signs the request and the server answers with an attachment. */
export function auditLogExportUrl(filters: AuditLogFilters): string {
  return `/api/v1/audit-logs/export${query(logParams(filters))}`
}

/** An evidence file's download link (an attachment with `nosniff`). */
export function attachmentDownloadUrl(id: number): string {
  return `/api/v1/attachments/${id}/download`
}

/** The whole Day 9 API (38 routes): close, controls and tests, evidence, audit log, findings, compliance, access, backups. */
export const auditApi = {
  // ---- Period close (4)
  closePage: (companyId: number, periodId: number, signal?: AbortSignal) =>
    request<ClosePage>(`/period-close${query({ company_id: companyId, period_id: periodId })}`, { signal }),
  attemptClose: (companyId: number, periodId: number) =>
    post<CloseAttemptResponse>('/period-close/attempts', { company_id: companyId, period_id: periodId }),
  closeAttempt: (attemptId: number, signal?: AbortSignal) =>
    request<CloseAttemptDetail>(`/period-close/attempts/${attemptId}`, { signal }),
  reopenPeriod: (periodId: number, reason: string) => post<ReopenResponse>(`/periods/${periodId}/reopen`, { reason }),

  // ---- Controls and manual tests (10)
  controls: (companyId: number, category?: ControlCategory, signal?: AbortSignal) =>
    request<ControlPage>(`/controls${query({ company_id: companyId, category })}`, { signal }),
  control: (controlId: number, periodId?: number, signal?: AbortSignal) =>
    request<ControlDetail>(`/controls/${controlId}${query({ period_id: periodId })}`, { signal }),
  controlTests: (companyId: number, filters: { control_id?: number; period_id?: number; status?: TestStatus } = {}, signal?: AbortSignal) =>
    request<ControlTestPage>(`/control-tests${query({ company_id: companyId, control_id: filters.control_id, period_id: filters.period_id, status: filters.status })}`, { signal }),
  createControlTest: (input: ControlTestCreate) => post<ControlTestDetail>('/control-tests', input),
  controlTest: (testId: number, signal?: AbortSignal) => request<ControlTestDetail>(`/control-tests/${testId}`, { signal }),
  updateControlTest: (testId: number, input: ControlTestUpdate) => put<ControlTestDetail>(`/control-tests/${testId}`, input),
  addControlTestEvidence: (testId: number, input: EvidenceCreate) => post<ControlTestDetail>(`/control-tests/${testId}/evidence`, input),
  submitControlTest: (testId: number) => post<ControlTestDetail>(`/control-tests/${testId}/submit`),
  signOffControlTest: (testId: number, comment?: string) => post<ControlTestDetail>(`/control-tests/${testId}/signoff`, { comment: comment ?? null }),
  returnControlTest: (testId: number, reason: string) => post<ControlTestDetail>(`/control-tests/${testId}/return`, { reason }),

  // ---- Evidence files (3)
  uploadAttachment: (input: AttachmentUpload) => post<Attachment>('/attachments', input),
  attachment: (attachmentId: number, signal?: AbortSignal) => request<Attachment>(`/attachments/${attachmentId}`, { signal }),

  // ---- Audit log (3)
  auditLogs: (filters: AuditLogFilters, paging: { limit?: number; offset?: number } = {}, signal?: AbortSignal) =>
    request<AuditPage>(`/audit-logs${query({ ...logParams(filters), limit: paging.limit, offset: paging.offset })}`, { signal }),
  auditTrail: (entityType: string, entityId: string, companyId?: number, signal?: AbortSignal) =>
    request<TrailPage>(`/audit-trail${query({ entity_type: entityType, entity_id: entityId, company_id: companyId })}`, { signal }),

  // ---- Findings (8 + the action route)
  findings: (companyId: number, filters: FindingFilters = {}, signal?: AbortSignal) =>
    request<FindingPage>(
      `/audit-findings${query({ company_id: companyId, status: filters.status, severity: filters.severity, owner_user_id: filters.owner_user_id, overdue: flag(filters.overdue) })}`,
      { signal },
    ),
  raiseFinding: (input: FindingCreate) => post<FindingDetail>('/audit-findings', input),
  finding: (findingId: number, signal?: AbortSignal) => request<FindingDetail>(`/audit-findings/${findingId}`, { signal }),
  addFindingAction: (findingId: number, input: ActionCreate) => post<FindingDetail>(`/audit-findings/${findingId}/actions`, input),
  completeFindingAction: (actionId: number, input: ActionComplete) => post<FindingDetail>(`/audit-actions/${actionId}/complete`, input),
  addFindingEvidence: (findingId: number, input: FindingEvidenceCreate) => post<FindingDetail>(`/audit-findings/${findingId}/evidence`, input),
  respondToFinding: (findingId: number) => post<FindingDetail>(`/audit-findings/${findingId}/respond`),
  remediateFinding: (findingId: number) => post<FindingDetail>(`/audit-findings/${findingId}/remediate`),
  closeFinding: (findingId: number, input: FindingClose) => post<FindingDetail>(`/audit-findings/${findingId}/close`, input),

  // ---- Compliance calendar (2)
  complianceCalendar: (companyId: number, filters: ComplianceFilters = {}, signal?: AbortSignal) =>
    request<CompliancePage>(
      `/compliance-calendar${query({ company_id: companyId, date_from: filters.date_from, date_to: filters.date_to, status: filters.status })}`,
      { signal },
    ),
  completeComplianceItem: (itemId: number, input: ComplianceComplete) => post<unknown>(`/compliance-calendar/${itemId}/complete`, input),

  // ---- Access (4)
  rolePermissions: (signal?: AbortSignal) => request<RolePermissionMatrix>('/access/role-permissions', { signal }),
  accessUsers: (companyId: number, signal?: AbortSignal) => request<UserAccessPage>(`/access/users${query({ company_id: companyId })}`, { signal }),
  sodConflicts: (companyId: number, signal?: AbortSignal) => request<SodConflictPage>(`/access/sod-conflicts${query({ company_id: companyId })}`, { signal }),
  approvalMatrix: (companyId: number, signal?: AbortSignal) => request<ApprovalMatrixPage>(`/approval-matrix${query({ company_id: companyId })}`, { signal }),

  // ---- Backups (3)
  backups: (signal?: AbortSignal) => request<BackupPage>('/backups', { signal }),
  createBackup: () => post<Backup>('/backups'),
  verifyBackup: (backupId: number) => post<Backup>(`/backups/${backupId}/verify`),
}
