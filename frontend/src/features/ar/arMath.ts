import type { AgeingBucket } from '../../types/ar'

/**
 * Customer invoice retention, computed the way the server does it (engines/ar: `calculate_retention`):
 * retention = HALF_UP(gross x rate / 100), amount due = gross - retention. Integer (BigInt) arithmetic only, no float.
 * These figures are a PREVIEW while typing; the saved invoice carries the server's figures.
 */

/** The server's cap on a retention rate (percent). */
export const MAX_RETENTION_PERCENT = 20

export type ParsePercentResult = { ok: true; hundredths: number } | { ok: false; error: string }

/** "5", "5.00", "7.5" -> hundredths of a percent (500, 500, 750). 0 to 20, at most 2 decimal places. */
export function parsePercent(text: string): ParsePercentResult {
  const raw = text.trim()
  if (raw === '') return { ok: false, error: 'Enter the retention percentage, or 0 for none.' }
  if (!/^[0-9]{1,2}(\.[0-9]{1,2})?$/.test(raw)) {
    return { ok: false, error: 'Enter a percentage with at most 2 decimal places, for example 5 or 7.5.' }
  }
  const [whole = '0', fraction = ''] = raw.split('.')
  const hundredths = Number(whole) * 100 + Number(fraction.padEnd(2, '0'))
  if (hundredths > MAX_RETENTION_PERCENT * 100) return { ok: false, error: `Retention can be at most ${MAX_RETENTION_PERCENT}%.` }
  return { ok: true, hundredths }
}

/** HALF_UP(gross x rate / 100) in minor units, or null when the rate is not valid. */
export function retentionMinor(grossMinor: number, rate: string): number | null {
  const parsed = parsePercent(rate)
  if (!parsed.ok) return null
  const product = BigInt(grossMinor) * BigInt(parsed.hundredths)
  return Number((product + 5000n) / 10000n)
}

export interface RetentionPreview {
  grossMinor: number
  retentionMinor: number
  amountDueMinor: number
}

export function previewRetention(grossMinor: number, rate: string): RetentionPreview | null {
  const retention = retentionMinor(grossMinor, rate)
  return retention === null ? null : { grossMinor, retentionMinor: retention, amountDueMinor: grossMinor - retention }
}

export const BUCKET_LABEL: Record<AgeingBucket, string> = {
  not_due: 'Not due',
  '1_30': '1-30 days',
  '31_60': '31-60 days',
  '61_90': '61-90 days',
  over_90: 'Over 90 days',
}

export const BUCKET_ORDER: AgeingBucket[] = ['not_due', '1_30', '31_60', '61_90', 'over_90']

export const RETENTION_COLUMN_LABEL = 'Retention held (not aged — due on certificate)'
