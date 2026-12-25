/** Calendar-date helpers on ISO "YYYY-MM-DD" text. No time zones: dates are never converted through Date's local time. */

const ISO = /^(\d{4})-(\d{2})-(\d{2})$/

export function isIsoDate(value: string): boolean {
  const match = ISO.exec(value)
  if (!match) return false
  const [, year, month, day] = match
  const date = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)))
  return date.getUTCFullYear() === Number(year) && date.getUTCMonth() === Number(month) - 1 && date.getUTCDate() === Number(day)
}

/** "2026-10-05" + 30 -> "2026-11-04". Returns "" when `iso` is not a valid date. */
export function addDays(iso: string, days: number): string {
  if (!isIsoDate(iso)) return ''
  const [year, month, day] = iso.split('-').map(Number) as [number, number, number]
  const date = new Date(Date.UTC(year, month - 1, day + days))
  return date.toISOString().slice(0, 10)
}

/** Whole days from `from` to `to` (negative when `to` is earlier). */
export function daysBetween(from: string, to: string): number {
  const [fy, fm, fd] = from.split('-').map(Number) as [number, number, number]
  const [ty, tm, td] = to.split('-').map(Number) as [number, number, number]
  return Math.round((Date.UTC(ty, tm - 1, td) - Date.UTC(fy, fm - 1, fd)) / 86_400_000)
}

/** The date part of an ISO timestamp ("2026-10-26T09:00:00Z" -> "2026-10-26"). */
export function datePart(timestamp: string): string {
  return timestamp.slice(0, 10)
}
