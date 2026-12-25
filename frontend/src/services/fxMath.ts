/**
 * Rates are 4 dp text ("0.8650"). Conversion is exact integer arithmetic: functional = HALF_UP(amount x rate).
 * The server's figures are authoritative; these exist for previews and for the read-only "functional equivalent".
 */

/** "0.8650" -> 8650 (rate x 10,000), or null when it is not a positive rate with at most 4 decimal places. */
export function rateScaled(rate: string): number | null {
  if (!/^[0-9]+(\.[0-9]{1,4})?$/.test(rate.trim())) return null
  const [whole = '0', fraction = ''] = rate.trim().split('.')
  const scaled = Number(whole + fraction.padEnd(4, '0'))
  return scaled > 0 ? scaled : null
}

/** HALF_UP(minor x rate); null when the rate is not valid. */
export function convertMinor(minor: number, rate: string): number | null {
  const scaled = rateScaled(rate)
  if (scaled === null) return null
  const product = BigInt(minor) * BigInt(scaled)
  const half = product >= 0n ? 5000n : -5000n
  return Number((product + half) / 10000n)
}
