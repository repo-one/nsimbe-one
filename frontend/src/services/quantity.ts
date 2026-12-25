/**
 * Quantities and hours are integer hundredths ("centi"): 160.00 h is 16000, 200.00 t is 20000. User text is parsed
 * digit by digit as a string, and values are computed with BigInt, so no floating point enters the money path.
 */

export type ParseCentiResult = { ok: true; centi: number } | { ok: false; error: string }

const MAX_CENTI = 10_000_000_000

/**
 * "200", "200.5", "0.25" -> hundredths. At most 2 decimal places, digits only, no negatives. Zero parses (to 0);
 * whether zero is allowed is the caller's rule.
 */
export function parseCenti(text: string, label = 'quantity'): ParseCentiResult {
  const raw = text.trim()
  if (raw === '') return { ok: false, error: `Enter the ${label}.` }
  if (raw.startsWith('-')) return { ok: false, error: `The ${label} cannot be negative.` }
  if (!/^[0-9]+(\.[0-9]*)?$|^\.[0-9]+$/.test(raw)) return { ok: false, error: `Enter the ${label} as digits, for example 200.00.` }
  const [whole = '', fraction = ''] = raw.split('.')
  if (fraction.length > 2) return { ok: false, error: `Use at most 2 decimal places for the ${label}.` }
  const digits = (whole + fraction.padEnd(2, '0')).replace(/^0+(?=\d)/, '')
  if (digits.length > String(MAX_CENTI).length || Number(digits) > MAX_CENTI) {
    return { ok: false, error: `That ${label} is too large.` }
  }
  return { ok: true, centi: Number(digits) }
}

/** 20000 -> "200.00"; 14050 -> "140.50". */
export function formatCenti(centi: number): string {
  const digits = String(Math.abs(centi)).padStart(3, '0')
  const whole = digits.slice(0, -2).replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${centi < 0 ? '-' : ''}${whole}.${digits.slice(-2)}`
}

/** Input text for a box: 14050 -> "140.50" (no thousands separators). */
export function centiToInputText(centi: number): string {
  return formatCenti(centi).replaceAll(',', '')
}

/** Line value = HALF_UP(quantity_centi x unit_price_minor / 100), exact integer arithmetic. */
export function lineValueMinor(quantityCenti: number, unitPriceMinor: number): number {
  const product = BigInt(quantityCenti) * BigInt(unitPriceMinor)
  const half = product >= 0n ? 50n : -50n
  return Number((product + half) / 100n)
}

/** Hours (hundredths) at an hourly rate (minor units): the value payable or disputed. Same HALF_UP rule. */
export function hoursValueMinor(hoursCenti: number, hourlyRateMinor: number): number {
  return lineValueMinor(hoursCenti, hourlyRateMinor)
}
