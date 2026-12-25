/**
 * Money helpers. Amounts are integer minor units (pence, cents, fils). Nothing here uses floating
 * point: user text is parsed digit by digit as a string, and display splits the integer's digits.
 */

export interface CurrencyFormat {
  code: string
  symbol: string
  minor_units: number
}

/** Matches the API: amount_minor is 1..10^13. */
export const MAX_MINOR = 10_000_000_000_000
const MAX_MINOR_TEXT = String(MAX_MINOR)

export type ParseMoneyResult = { ok: true; minor: number } | { ok: false; error: string }

/**
 * "100000", "100,000", "100,000.00", "99999.5" -> integer minor units. Rejects negatives, letters,
 * more decimal places than the currency has, malformed thousands separators and absurd sizes.
 * Zero parses (to 0); whether zero is allowed is the caller's rule.
 */
export function parseMoney(text: string, minorUnits: number): ParseMoneyResult {
  const raw = text.trim()
  if (raw === '') return { ok: false, error: 'Enter an amount.' }
  if (raw.startsWith('-') || raw.startsWith('(')) {
    return { ok: false, error: 'Amounts cannot be negative. Use the other column for the opposite side.' }
  }
  if (!/^[0-9][0-9,]*(\.[0-9]*)?$|^\.[0-9]+$/.test(raw)) {
    return { ok: false, error: 'Enter digits only, for example 100,000.00.' }
  }
  const [wholeRaw = '', fraction = ''] = raw.split('.')
  if (wholeRaw.includes(',') && !/^[1-9][0-9]{0,2}(,[0-9]{3})+$/.test(wholeRaw)) {
    return { ok: false, error: 'Thousands separators must be in groups of three, for example 100,000.' }
  }
  if (fraction.length > minorUnits) {
    return {
      ok: false,
      error:
        minorUnits === 0
          ? 'This currency has no decimal places.'
          : `Use at most ${minorUnits} decimal place${minorUnits === 1 ? '' : 's'}.`,
    }
  }
  const whole = wholeRaw.replaceAll(',', '')
  const digits = (whole + fraction.padEnd(minorUnits, '0')).replace(/^0+(?=\d)/, '')
  if (digits.length > MAX_MINOR_TEXT.length || (digits.length === MAX_MINOR_TEXT.length && digits > MAX_MINOR_TEXT)) {
    return { ok: false, error: 'That amount is too large.' }
  }
  return { ok: true, minor: Number(digits) }
}

function groupThousands(digits: string): string {
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

/** 10000000, 2 -> "100,000.00" (no symbol). Signed values get a leading minus. */
export function formatMinorPlain(minor: number, minorUnits: number): string {
  const negative = minor < 0
  const digits = String(Math.abs(minor)).padStart(minorUnits + 1, '0')
  const whole = digits.slice(0, digits.length - minorUnits)
  const fraction = minorUnits > 0 ? `.${digits.slice(digits.length - minorUnits)}` : ''
  return `${negative ? '-' : ''}${groupThousands(whole)}${fraction}`
}

/** 10000000, GBP -> "£100,000.00"; -100 -> "-£1.00". */
export function formatMoney(minor: number, currency: CurrencyFormat): string {
  const plain = formatMinorPlain(Math.abs(minor), currency.minor_units)
  return `${minor < 0 ? '-' : ''}${currency.symbol}${plain}`
}

/** Plain text for an input box: 10000000 -> "100000.00". */
export function minorToInputText(minor: number, minorUnits: number): string {
  return formatMinorPlain(minor, minorUnits).replaceAll(',', '')
}
