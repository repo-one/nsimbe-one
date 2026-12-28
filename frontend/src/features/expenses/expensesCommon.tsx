import type { ReactNode } from 'react'
import { AlertIcon, CheckIcon, ClockIcon, LockIcon, PencilIcon } from '../../components/icons'
import type { BatchStatus, ClaimStatus } from '../../types/workforce'
import { BATCH_STATUS_LABEL, CLAIM_STATUS_LABEL } from './expensesLogic'

/** The wording the reader must see on Expenses screens (PART 8): the screens own it; the server's own label is shown as well. */
export const ILLUSTRATIVE_STATEMENT = 'Policy limits and the mileage rate are illustrative, not company policy.'

export const NOT_BUILT_STATEMENT =
  'Not built: receipt images (only a receipt reference is recorded, nothing is stored or checked against it) and multi-currency claims (every claim is in the currency of the company).'

export const POSTING_STATEMENT =
  'Finance approval posts the claim: Dr the expense account of each line (with its project and cost centre) and Cr 2240 Employee expenses payable (counterparty: the employee). A reimbursement batch then posts Dr 2240 (employee) and Cr the bank account.'

type Tone = 'draft' | 'pending' | 'ok' | 'done' | 'bad'

const TONE: Record<Tone, { className: string; Icon: typeof CheckIcon }> = {
  draft: { className: 'status-closed', Icon: PencilIcon },
  pending: { className: 'status-future', Icon: ClockIcon },
  ok: { className: 'status-open', Icon: CheckIcon },
  done: { className: 'status-open', Icon: LockIcon },
  bad: { className: 'border-danger-700 bg-danger-50 text-danger-700', Icon: AlertIcon },
}

/** A status as words plus an icon of its own shape: never colour alone. */
export function StateBadge({ label, tone }: { label: string; tone: Tone }) {
  const { className, Icon } = TONE[tone]
  return (
    <span className={`status ${className}`}>
      <Icon />
      {label}
    </span>
  )
}

const CLAIM_TONE: Record<ClaimStatus, Tone> = { draft: 'draft', submitted: 'pending', manager_approved: 'pending', approved: 'ok', rejected: 'bad', paid: 'done' }

export function ClaimStatusBadge({ status }: { status: ClaimStatus }) {
  return <StateBadge label={CLAIM_STATUS_LABEL[status] ?? status} tone={CLAIM_TONE[status] ?? 'draft'} />
}

const BATCH_TONE: Record<BatchStatus, Tone> = { pending_approval: 'pending', approved: 'done', rejected: 'bad' }

export function BatchStatusBadge({ status }: { status: BatchStatus }) {
  return <StateBadge label={BATCH_STATUS_LABEL[status] ?? status} tone={BATCH_TONE[status] ?? 'draft'} />
}

/** Several statements in a row, each in its own note. */
export function Honesty({ children, testId }: { children: ReactNode; testId?: string }) {
  return (
    <p className="meta" data-testid={testId}>
      {children}
    </p>
  )
}
