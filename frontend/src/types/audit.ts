/**
 * Day 9 API shapes (Audit and Controls): period close, control register and manual tests, evidence, audit log, findings,
 * compliance calendar, access and approval matrix, backups. They mirror `backend/app/schemas/*` and `docs/api/openapi.json`.
 * Money is never held here as a float: amounts are integer minor units (`*_minor`) or decimal strings.
 */

/** A person as the API names them (`UserRef`). */
export interface AuditUserRef {
  id: number
  full_name: string
  job_title: string
}

export type Actions = string[]

/** An evaluator's measured values: free JSON; keys ending `_minor` are integer minor units. */
export type Measured = Record<string, unknown>

// ---- Period close ---------------------------------------------------------------------------------------------------------------

export type CloseResult = 'blocked' | 'passed'
export type ClosePeriodStatus = 'future' | 'open' | 'closed'

export interface ClosePeriod {
  id: number
  company_id: number
  name: string
  start_date: string
  end_date: string
  status: ClosePeriodStatus
  closed_at: string | null
}

export interface ControlOutcome {
  control_id: number | null
  code: string
  name: string
  pass_condition: string | null
  owner_role_code: string | null
  due_working_day: number | null
  passed: boolean
  status: 'pass' | 'fail'
  measured: Measured
  /** Why it passed or failed (live results only). */
  message: string | null
}

export interface CloseAttempt {
  id: number
  company_id: number
  period_id: number
  attempt_number: number
  result: CloseResult
  failing_controls: string[]
  attempted_by: AuditUserRef
  attempted_at: string
  controls: ControlOutcome[]
}

export interface CloseSignoff {
  id: number
  action: 'closed' | 'reopened'
  close_attempt_id: number | null
  reason: string | null
  by: AuditUserRef
  at: string
}

export interface LiveEvaluation {
  passed: boolean
  failing_controls: string[]
  controls: ControlOutcome[]
}

export interface ClosePage {
  company_id: number
  company_code: string
  period: ClosePeriod
  evaluation: LiveEvaluation
  attempts: CloseAttempt[]
  signoffs: CloseSignoff[]
  closed_by: AuditUserRef | null
  labels: string[]
  /** `attempt_close`, `reopen`. */
  allowed_actions: Actions
}

export interface CloseAttemptResponse {
  result: CloseResult
  controls: ControlOutcome[]
  period_status: ClosePeriodStatus
  attempt: CloseAttempt
  signoff: CloseSignoff | null
  allowed_actions: Actions
}

export interface CloseAttemptDetail {
  attempt: CloseAttempt
  period: ClosePeriod
  allowed_actions: Actions
}

export interface ReopenResponse {
  period: ClosePeriod
  signoff: CloseSignoff
  allowed_actions: Actions
}

// ---- Control register and manual tests -----------------------------------------------------------------------------------------

export type ManualResult = 'effective' | 'deficient'
export type TestStatus = 'recorded' | 'draft' | 'submitted' | 'signed_off' | 'returned'
export type ControlCategory = 'close' | 'key'

export interface Control {
  id: number
  company_id: number
  code: string
  name: string
  pass_condition: string
  description: string | null
  control_type: 'automated' | 'manual'
  category: ControlCategory
  evaluator: string | null
  parameters: Record<string, unknown>
  owner_role_code: string
  due_working_day: number | null
  frequency: string
  risk: string
  sort_order: number
  is_active: boolean
  /** `test` when the caller may record a test of this control. */
  allowed_actions: Actions
}

export interface ControlPage {
  items: Control[]
  total: number
}

export interface StoredControlResult {
  id: number
  period_id: number
  period_name: string
  kind: 'automated' | 'manual'
  result: 'pass' | 'fail' | 'effective' | 'deficient'
  status: TestStatus
  close_attempt_id: number | null
  attempt_number: number | null
  measured: Measured | null
  tested_by: AuditUserRef
  tested_at: string
  submitted_at: string | null
}

export interface LiveControlStatus {
  period_id: number
  period_name: string
  passed: boolean
  status: 'pass' | 'fail'
  measured: Measured
  message: string
}

export interface ControlDetail {
  control: Control
  /** Evaluated against the live ledger now (automated controls, when a period is given). */
  live: LiveControlStatus | null
  history: StoredControlResult[]
  allowed_actions: Actions
}

export interface ControlTestCreate {
  control_id: number
  period_id: number
  sample_description?: string | null
  steps?: string | null
  result: ManualResult
}

export interface ControlTestUpdate {
  sample_description?: string | null
  steps?: string | null
  result?: ManualResult
}

export interface EvidenceCreate {
  description: string
  attachment_id?: number | null
  /** User access review only: attach the live SoD and access report taken now. */
  system_snapshot?: boolean
}

export interface AttachmentSummary {
  id: number
  company_id: number
  filename: string
  content_type: string
  size_bytes: number
  sha256: string
  uploaded_by: number
  uploaded_at: string
}

export interface ControlEvidence {
  id: number
  description: string
  added_by: AuditUserRef
  added_at: string
  attachment: AttachmentSummary | null
}

export interface ControlSignoff {
  id: number
  decision: 'accepted' | 'returned'
  comment: string | null
  signed_by: AuditUserRef
  signed_at: string
}

export interface ControlTestSummary {
  id: number
  company_id: number
  control_id: number
  control_code: string
  control_name: string
  period_id: number
  period_name: string
  result: ManualResult
  status: TestStatus
  tested_by: AuditUserRef
  tested_at: string
  submitted_at: string | null
  can_raise_finding: boolean
  /** `edit`, `add_evidence`, `submit`, `sign_off`, `return`, `raise_finding`. */
  allowed_actions: Actions
}

export interface ControlTestPage {
  items: ControlTestSummary[]
  total: number
}

export interface ControlTestDetail extends ControlTestSummary {
  company_code: string
  sample_description: string | null
  steps: string | null
  evidence: ControlEvidence[]
  signoffs: ControlSignoff[]
}

// ---- Evidence files (base64 JSON, plan D11) -----------------------------------------------------------------------------------

export interface AttachmentUpload {
  company_id: number
  filename: string
  content_type: string
  content_base64: string
}

export interface Attachment {
  id: number
  company_id: number
  filename: string
  content_type: string
  size_bytes: number
  sha256: string
  uploaded_by: AuditUserRef
  uploaded_at: string
  download_url: string
  allowed_actions: Actions
}

// ---- Audit log -----------------------------------------------------------------------------------------------------------------

export interface AuditRow {
  id: number
  occurred_at: string
  actor: AuditUserRef | null
  company_id: number | null
  action: string
  entity_type: string
  entity_id: string | null
  detail: Record<string, unknown> | null
}

export interface AuditPage {
  items: AuditRow[]
  total: number
  limit: number
  offset: number
  allowed_actions: Actions
}

export interface TrailPage {
  entity_type: string
  entity_id: string
  items: AuditRow[]
  total: number
}

export interface AuditLogFilters {
  company_id?: number
  user_id?: number
  action?: string
  entity_type?: string
  entity_id?: string
  date_from?: string
  date_to?: string
}

// ---- Findings ------------------------------------------------------------------------------------------------------------------

export type Severity = 'low' | 'medium' | 'high'
export type FindingStatus = 'open' | 'responded' | 'remediated' | 'closed'

export interface FindingCreate {
  company_id: number
  title: string
  severity: Severity
  description: string
  recommendation: string
  owner_user_id: number
  control_id?: number | null
  control_test_id?: number | null
  close_attempt_id?: number | null
}

export interface ActionCreate {
  description: string
  owner_user_id: number
  due_date: string
}

export interface ActionComplete {
  note: string
  attachment_id?: number | null
}

export interface FindingEvidenceCreate {
  attachment_id: number
  action_id?: number | null
}

export interface FindingClose {
  comment: string
  attachment_id?: number | null
}

export interface FindingSummary {
  id: number
  company_id: number
  reference: string
  title: string
  severity: Severity
  status: FindingStatus
  owner: AuditUserRef
  raised_by: AuditUserRef
  raised_at: string
  closed_by: AuditUserRef | null
  closed_at: string | null
  control_id: number | null
  control_test_id: number | null
  close_attempt_id: number | null
  action_count: number
  open_action_count: number
  overdue_action_count: number
  overdue: boolean
  allowed_actions: Actions
}

export interface FindingPage {
  items: FindingSummary[]
  total: number
}

export interface FindingAction {
  id: number
  description: string
  owner: AuditUserRef
  due_date: string
  status: 'open' | 'done'
  completed_by: AuditUserRef | null
  completed_at: string | null
  overdue: boolean
  completion_note: string | null
  allowed_actions: Actions
}

export interface FindingEvidence {
  id: number
  action_id: number | null
  added_by: AuditUserRef
  added_at: string
  attachment: AttachmentSummary
}

export interface FindingDetail extends FindingSummary {
  description: string
  recommendation: string
  actions: FindingAction[]
  evidence: FindingEvidence[]
  closing_comment: string | null
}

export interface FindingFilters {
  status?: FindingStatus
  severity?: Severity
  owner_user_id?: number
  overdue?: boolean
}

// ---- Compliance calendar ------------------------------------------------------------------------------------------------------

export type ComplianceStatus = 'upcoming' | 'due' | 'overdue' | 'completed'

export interface ComplianceComplete {
  reference?: string | null
  attachment_id?: number | null
}

export interface ComplianceItem {
  id: number
  company_id: number
  company_code: string
  obligation_id: number
  obligation_code: string
  name: string
  authority: string | null
  frequency: string
  due_rule: string | null
  owner_role_code: string | null
  note: string | null
  period_label: string
  due_date: string
  status: ComplianceStatus
  days_until_due: number
  completed_by: AuditUserRef | null
  completed_at: string | null
  reference: string | null
  attachment_id: number | null
  read_live_from_period: boolean
  period_status: string | null
  illustrative: boolean
  allowed_actions: Actions
}

export interface CompliancePage {
  items: ComplianceItem[]
  total: number
  demo_date: string
  labels: string[]
}

export interface ComplianceFilters {
  date_from?: string
  date_to?: string
  status?: ComplianceStatus
}

// ---- Access, SoD and the approval matrix --------------------------------------------------------------------------------------

export interface AccessRole {
  code: string
  name: string
  permissions: string[]
}

export interface AccessPermission {
  code: string
  module: string
  roles: string[]
}

export interface RolePermissionMatrix {
  roles: AccessRole[]
  permissions: AccessPermission[]
  allowed_actions: Actions
}

export interface UserAccess {
  user_id: number
  username: string
  full_name: string
  company_id: number
  company_code: string
  roles: string[]
  permissions: string[]
}

export interface UserAccessPage {
  items: UserAccess[]
  total: number
}

export interface SodConflict {
  user_id: number
  username: string
  company_id: number
  company_code: string
  rule_code: string
  rule_name: string
  permission_a: string
  permission_b: string
  risk: string
  roles_a: string[]
  roles_b: string[]
  mitigation: string | null
  mitigated: boolean
  mitigation_text: string
  status: 'mitigated' | 'unmitigated'
}

export interface SodConflictPage {
  items: SodConflict[]
  total: number
  unmitigated_count: number
}

export interface ApprovalBand {
  id: number
  company_id: number
  document_type: string
  label: string
  currency_code: string
  min_amount_minor: number
  max_amount_minor: number | null
  min_amount: string
  max_amount: string | null
  approver_roles: string[]
  note: string | null
}

export interface ApprovalMatrixPage {
  items: ApprovalBand[]
  total: number
  labels: string[]
}

// ---- Backups -------------------------------------------------------------------------------------------------------------------

export type VerifyStatus = 'not_verified' | 'verified' | 'failed'

export interface Backup {
  id: number
  file_name: string
  size_bytes: number
  sha256: string
  alembic_revision: string
  table_counts: Record<string, number>
  ledger_fingerprint: string
  created_by: AuditUserRef
  created_at: string
  verify_status: VerifyStatus
  verified_by: AuditUserRef | null
  verified_at: string | null
  verify_detail: string | null
  /** True only after a restore of the file has been verified (PART 8.3). */
  recoverable: boolean
  status_text: string
  /** `verify` on a not-yet-verified backup, for a `backups.manage` holder. */
  allowed_actions: Actions
}

export interface BackupPage {
  items: Backup[]
  total: number
  /** `create` for a `backups.manage` holder. */
  allowed_actions: Actions
  labels: string[]
}
