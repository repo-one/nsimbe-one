const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'] as const

const pad = (value: number) => String(value).padStart(2, '0')

/**
 * Fiscal year label. `fiscalYear` is the year the FY starts. A January start is a calendar year
 * ("FY2026"); any other start month spans two calendar years ("FY2026/27", "FY2099/00").
 */
export function formatFiscalYear(fiscalYear: number, startMonth: number): string {
  if (startMonth === 1) return `FY${fiscalYear}`
  return `FY${fiscalYear}/${pad((fiscalYear + 1) % 100)}`
}

/** "2026-11-01" -> "01 Nov 2026". Dates are calendar dates; no time zone shifting. */
export function formatDate(isoDate: string): string {
  const [year, month, day] = isoDate.split('-')
  const monthName = MONTHS[Number(month) - 1]
  if (!year || !day || !monthName) return isoDate
  return `${day} ${monthName} ${year}`
}

/** Timestamps are stored in UTC and shown in UTC, labelled as such. */
export function formatTimestamp(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const day = pad(date.getUTCDate())
  const month = MONTHS[date.getUTCMonth()]
  return `${day} ${month} ${date.getUTCFullYear()}, ${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())} UTC`
}

export function plural(count: number, singular: string, pluralForm = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : pluralForm}`
}
