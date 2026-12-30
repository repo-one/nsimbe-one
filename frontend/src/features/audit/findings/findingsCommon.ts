import type { FindingStatus, Severity } from '../../../types/audit'
import type { ChipTone } from '../../bank/bankMath'

export const P_FINDINGS_RESPOND = 'findings.respond'
export const P_FINDINGS_CLOSE = 'findings.close'

export const SEVERITY_LABEL: Record<Severity, string> = { low: 'Low', medium: 'Medium', high: 'High' }
export const SEVERITY_TONE: Record<Severity, ChipTone> = { low: 'closed', medium: 'proposed', high: 'attention' }

export const FINDING_STATUS_LABEL: Record<FindingStatus, string> = { open: 'Open', responded: 'Responded', remediated: 'Remediated', closed: 'Closed' }
export const FINDING_STATUS_TONE: Record<FindingStatus, ChipTone> = { open: 'attention', responded: 'proposed', remediated: 'proposed', closed: 'ok' }

/** The status flow in words, with who moves a finding on. */
export const FINDING_STEPS: { status: FindingStatus; label: string; who: string }[] = [
  { status: 'open', label: 'Open', who: 'raised by the auditor' },
  { status: 'responded', label: 'Responded', who: 'the owner, with at least one action' },
  { status: 'remediated', label: 'Remediated', who: 'the owner, once every action is done' },
  { status: 'closed', label: 'Closed', who: 'the auditor, never the owner' },
]

export const MAX_TITLE = 200
export const MAX_LONG = 2000
export const MAX_COMMENT = 1000

/** Request body field -> form field key, for the 422 problems the server ties to a field. */
export function findingLoc(loc: (string | number)[]): string {
  const last = String(loc[loc.length - 1] ?? '')
  return last === 'owner_user_id' ? 'owner' : last === 'control_id' ? 'control' : last
}

/** The owner as a user id from the field, or null when it is not a positive whole number. */
export const ownerId = (value: string): number | null => (/^[1-9][0-9]{0,9}$/.test(value.trim()) ? Number(value.trim()) : null)
