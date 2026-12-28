import { formatTimestamp } from '../../services/format'
import type { BatchStatus, Claim, ClaimStatus } from '../../types/workforce'

export type StepState = 'done' | 'current' | 'waiting' | 'rejected'

export interface Step {
  key: string
  label: string
  state: StepState
  detail: string
}

export const STATE_WORD: Record<StepState, string> = { done: 'Done', current: 'Current', waiting: 'Waiting', rejected: 'Rejected' }

/** The status chain of a claim, from what the server says: created, submitted, manager approval, finance approval and posting, reimbursed. */
export function claimSteps(claim: Claim): Step[] {
  const lastRejection = [...claim.approvals].reverse().find((row) => row.decision === 'rejected')
  const rejectedAt = (stage: 'manager' | 'finance') => claim.status === 'rejected' && lastRejection?.stage === stage
  const reason = claim.rejection_reason ?? lastRejection?.reason ?? ''
  const managerName = claim.line_manager?.full_name ?? 'the line manager'
  const steps: Step[] = [
    { key: 'created', label: 'Created', state: 'done', detail: `By ${claim.created_by.full_name}` },
    {
      key: 'submitted',
      label: 'Submitted',
      state: claim.submitted_at ? 'done' : 'current',
      detail: claim.submitted_at ? formatTimestamp(claim.submitted_at) : 'Not submitted yet',
    },
    claim.manager_approver
      ? { key: 'manager', label: 'Manager approval', state: 'done', detail: `${claim.manager_approver.full_name}${claim.manager_approved_at ? `, ${formatTimestamp(claim.manager_approved_at)}` : ''}` }
      : rejectedAt('manager')
        ? { key: 'manager', label: 'Manager approval', state: 'rejected', detail: `${claim.rejected_by?.full_name ?? 'The manager'} rejected it${reason ? `: ${reason}` : ''}` }
        : { key: 'manager', label: 'Manager approval', state: claim.status === 'submitted' ? 'current' : 'waiting', detail: claim.status === 'submitted' ? `Waiting for ${managerName}` : 'Not yet' },
    claim.finance_approver
      ? { key: 'finance', label: 'Finance approval and posting', state: 'done', detail: `${claim.finance_approver.full_name}${claim.approved_at ? `, ${formatTimestamp(claim.approved_at)}` : ''}` }
      : rejectedAt('finance')
        ? { key: 'finance', label: 'Finance approval and posting', state: 'rejected', detail: `${claim.rejected_by?.full_name ?? 'Finance'} rejected it${reason ? `: ${reason}` : ''}` }
        : { key: 'finance', label: 'Finance approval and posting', state: claim.status === 'manager_approved' ? 'current' : 'waiting', detail: claim.status === 'manager_approved' ? 'Waiting for finance' : 'Not yet' },
    claim.status === 'paid'
      ? { key: 'reimbursed', label: 'Reimbursed', state: 'done', detail: claim.reimbursement_batch ? `In batch ${claim.reimbursement_batch.batch_number}` : 'Paid' }
      : claim.status === 'approved'
        ? { key: 'reimbursed', label: 'Reimbursed', state: 'current', detail: claim.reimbursement_batch ? `In batch ${claim.reimbursement_batch.batch_number}, awaiting approval` : 'Waiting for a reimbursement batch' }
        : { key: 'reimbursed', label: 'Reimbursed', state: 'waiting', detail: 'Not yet' },
  ]
  return steps
}

/** "No difference" or the size and direction of a difference in words (never colour or a sign alone). */
export function differenceWords(minor: number, text: (minor: number) => string): string {
  if (minor === 0) return 'No difference'
  return minor > 0 ? `Sub-ledger is ${text(minor)} higher than the ledger` : `Sub-ledger is ${text(-minor)} lower than the ledger`
}

export const CLAIM_STATUS_LABEL: Record<ClaimStatus, string> = {
  draft: 'Draft',
  submitted: 'Awaiting manager approval',
  manager_approved: 'Awaiting finance approval',
  approved: 'Approved and posted, not yet reimbursed',
  rejected: 'Rejected',
  paid: 'Reimbursed',
}

export const BATCH_STATUS_LABEL: Record<BatchStatus, string> = {
  pending_approval: 'Awaiting approval',
  approved: 'Approved and posted',
  rejected: 'Rejected',
}
