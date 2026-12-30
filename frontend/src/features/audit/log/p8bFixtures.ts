import { makeMe } from '../../../test/glFixtures'
import { defaultRoutes, ok, type Handler } from '../../../test/mockApi'
import type { Me } from '../../../types/api'
import type {
  AccessPermission,
  AccessRole,
  ApprovalBand,
  Attachment,
  AuditRow,
  Backup,
  ComplianceItem,
  FindingAction,
  FindingDetail,
  FindingSummary,
  SodConflict,
  UserAccess,
} from '../../../types/audit'
import { alison, harriet, person, richard } from '../auditFixtures'

/** Neutral synthetic data for the Day 9 audit-log, findings, compliance, access and backup screens. Nothing here is a bar figure. */

export const priya = person(49, 'Priya Shah', 'Internal Auditor')
export const james = person(48, 'James Holloway', 'Financial Manager')

const READ = ['audit.read', 'access.read', 'findings.read', 'controls.read', 'compliance.read']
export const auditorMe = makeMe(49, 'priya.shah', 'Priya Shah', [...READ, 'audit.export', 'findings.raise', 'findings.close', 'controls.test'])
export const ownerMe = makeMe(48, 'james.holloway', 'James Holloway', ['findings.read', 'findings.respond', 'controls.read', 'compliance.read', 'compliance.complete'])
export const readerMe = makeMe(46, 'richard.ashworth', 'Richard Ashworth', ['audit.read', 'findings.read', 'controls.read', 'compliance.read'])
export const nobodyMe = makeMe(45, 'owen.price', 'Owen Price', [])
export const sysAdminMe = makeMe(60, 'sam.admin', 'Sam Admin', ['backups.read', 'backups.manage'])
export const backupReaderMe = makeMe(61, 'ava.reader', 'Ava Reader', ['backups.read'])

export const routes = (me: Me, extra: Record<string, Handler> = {}): Record<string, Handler> => ({ ...defaultRoutes(me), ...extra })

// ---- Audit log -----------------------------------------------------------------------------------------------------------

export const auditRow = (id: number, extra: Partial<AuditRow> = {}): AuditRow => ({
  id,
  occurred_at: `2026-11-0${(id % 9) + 1}T09:${String(10 + id).padStart(2, '0')}:00Z`,
  actor: richard,
  company_id: 1,
  action: 'period.closed',
  entity_type: 'financial_period',
  entity_id: '1013',
  detail: { attempt_number: 2, note: 'all controls passed' },
  ...extra,
})

// ---- Findings ------------------------------------------------------------------------------------------------------------

export const finding = (id: number, extra: Partial<FindingSummary> = {}): FindingSummary => ({
  id,
  company_id: 1,
  reference: `AF-MCUK-2026-00${id}`,
  title: `Finding number ${id}`,
  severity: 'medium',
  status: 'open',
  owner: james,
  raised_by: priya,
  raised_at: '2026-11-03T08:00:00Z',
  closed_by: null,
  closed_at: null,
  control_id: null,
  control_test_id: null,
  close_attempt_id: null,
  action_count: 0,
  open_action_count: 0,
  overdue_action_count: 0,
  overdue: false,
  allowed_actions: [],
  ...extra,
})

export const findingAction = (id: number, extra: Partial<FindingAction> = {}): FindingAction => ({
  id,
  description: `Fix item ${id}`,
  owner: james,
  due_date: '2026-11-20',
  status: 'open',
  completed_by: null,
  completed_at: null,
  overdue: false,
  completion_note: null,
  allowed_actions: [],
  ...extra,
})

export const findingDetail = (id: number, extra: Partial<FindingDetail> = {}): FindingDetail => ({
  ...finding(id),
  description: 'Two journals were approved by their preparer.',
  recommendation: 'Enforce the approval rule.',
  actions: [],
  evidence: [],
  closing_comment: null,
  ...extra,
})

export const attachment = (id = 77): Attachment => ({
  id,
  company_id: 1,
  filename: 'report.pdf',
  content_type: 'application/pdf',
  size_bytes: 9,
  sha256: 'b'.repeat(64),
  uploaded_by: james,
  uploaded_at: '2026-11-04T10:00:00Z',
  download_url: `/api/v1/attachments/${id}/download`,
  allowed_actions: ['download'],
})

export const summaryRef = (detail: FindingDetail): FindingSummary => {
  const { description, recommendation, actions, evidence, closing_comment, ...summary } = detail
  void description
  void recommendation
  void actions
  void evidence
  void closing_comment
  return summary
}

// ---- Compliance ----------------------------------------------------------------------------------------------------------

export const complianceItem = (id: number, extra: Partial<ComplianceItem> = {}): ComplianceItem => ({
  id,
  company_id: 1,
  company_code: 'MCUK',
  obligation_id: id,
  obligation_code: `OB${id}`,
  name: `Filing ${id}`,
  authority: 'The authority',
  frequency: 'monthly',
  due_rule: 'Due by the 19th',
  owner_role_code: 'FC',
  note: null,
  period_label: `2026-1${id}`,
  due_date: '2026-11-19',
  status: 'upcoming',
  days_until_due: 10,
  completed_by: null,
  completed_at: null,
  reference: null,
  attachment_id: null,
  read_live_from_period: false,
  period_status: null,
  illustrative: true,
  allowed_actions: [],
  ...extra,
})

// ---- Access --------------------------------------------------------------------------------------------------------------

export const roles: AccessRole[] = [
  { code: 'FC', name: 'Financial Controller', permissions: ['controls.read', 'gl.journals.read'] },
  { code: 'AUDITOR', name: 'Internal Auditor', permissions: ['audit.read'] },
]
export const permissionRows: AccessPermission[] = [
  { code: 'controls.read', module: 'controls', roles: ['FC'] },
  { code: 'gl.journals.read', module: 'gl', roles: ['FC'] },
  { code: 'audit.read', module: 'audit', roles: ['AUDITOR'] },
  { code: 'unused.permission', module: 'misc', roles: [] },
]

export const userAccess = (id: number, username: string, permissions: string[]): UserAccess => ({
  user_id: id,
  username,
  full_name: `Person ${id}`,
  company_id: 1,
  company_code: 'MCUK',
  roles: ['FC'],
  permissions,
})

export const conflict = (username: string, rule: string, mitigated: boolean): SodConflict => ({
  user_id: 9,
  username,
  company_id: 1,
  company_code: 'MCUK',
  rule_code: rule,
  rule_name: `Rule ${rule}`,
  permission_a: 'a.prepare',
  permission_b: 'b.release',
  risk: 'One person could prepare and release',
  roles_a: ['FC'],
  roles_b: ['FC'],
  mitigation: mitigated ? 'doc_check' : null,
  mitigated,
  mitigation_text: mitigated ? 'Mitigated by per-document SoD: the approver is never the preparer.' : 'Unmitigated: no per-document check stands between the person and the risk.',
  status: mitigated ? 'mitigated' : 'unmitigated',
})

export const band = (id: number, extra: Partial<ApprovalBand> = {}): ApprovalBand => ({
  id,
  company_id: 1,
  document_type: 'manual_journal',
  label: 'Manual journals',
  currency_code: 'GBP',
  min_amount_minor: 0,
  max_amount_minor: 100000000,
  min_amount: '0.00',
  max_amount: '1000000.00',
  approver_roles: ['FC', 'FD'],
  note: null,
  ...extra,
})

// ---- Backups -------------------------------------------------------------------------------------------------------------

export const backup = (id: number, extra: Partial<Backup> = {}): Backup => ({
  id,
  file_name: `nsimbe-backup-${id}.sqlite3`,
  size_bytes: 2_500_000,
  sha256: 'c'.repeat(64),
  alembic_revision: '0009_day9_audit_controls_close',
  table_counts: { journal_headers: 12, audit_logs: 40 },
  ledger_fingerprint: 'count=10;max_id=10;debit=100',
  created_by: person(60, 'Sam Admin', 'System Administrator'),
  created_at: '2026-11-05T07:00:00Z',
  verify_status: 'not_verified',
  verified_by: null,
  verified_at: null,
  verify_detail: null,
  recoverable: false,
  status_text: 'Not yet verified',
  allowed_actions: ['verify'],
  ...extra,
})

export { alison, harriet, ok }
