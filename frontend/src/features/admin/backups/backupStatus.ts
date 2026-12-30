import { formatTimestamp } from '../../../services/format'
import type { Backup } from '../../../types/audit'

const NOT_RECOVERABLE = 'Not yet verified'

/**
 * A backup is "recoverable" ONLY when the server says so AND the verification is recorded as verified with a time
 * (PART 8.3): anything else reads "Not yet verified" or "Verification failed". Never inferred from the file existing.
 */
export function backupStatus(backup: Backup): { recoverable: boolean; text: string } {
  if (backup.recoverable && backup.verify_status === 'verified' && backup.verified_at) {
    const text = backup.status_text.startsWith('Recoverable') ? backup.status_text : `Recoverable, restored and verified at ${formatTimestamp(backup.verified_at)}`
    return { recoverable: true, text }
  }
  if (backup.verify_status === 'failed') return { recoverable: false, text: 'Verification failed, not recoverable' }
  return { recoverable: false, text: NOT_RECOVERABLE }
}
