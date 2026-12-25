import { describe, expect, it } from 'vitest'
import { addDays, daysBetween, datePart, isIsoDate } from './dates'
import { convertMinor, rateScaled } from './fxMath'
import { centiToInputText, formatCenti, hoursValueMinor, lineValueMinor, parseCenti } from './quantity'

describe('quantities and hours (integer hundredths)', () => {
  it('parses text to hundredths without floating point', () => {
    expect(parseCenti('200')).toEqual({ ok: true, centi: 20000 })
    expect(parseCenti('140.5')).toEqual({ ok: true, centi: 14050 })
    expect(parseCenti('0.07')).toEqual({ ok: true, centi: 7 })
    expect(parseCenti('.25')).toEqual({ ok: true, centi: 25 })
    expect(parseCenti(' 8 ')).toEqual({ ok: true, centi: 800 })
  })

  it('refuses empty, negative, letters, 3 decimal places and absurd sizes, with a message', () => {
    expect(parseCenti('')).toMatchObject({ ok: false })
    expect(parseCenti('-1')).toMatchObject({ ok: false, error: expect.stringContaining('negative') })
    expect(parseCenti('1e3')).toMatchObject({ ok: false })
    expect(parseCenti('1.234')).toMatchObject({ ok: false, error: expect.stringContaining('2 decimal') })
    expect(parseCenti('99999999999')).toMatchObject({ ok: false, error: expect.stringContaining('too large') })
  })

  it('formats hundredths with thousands separators and 2 dp', () => {
    expect(formatCenti(20000)).toBe('200.00')
    expect(formatCenti(14050)).toBe('140.50')
    expect(formatCenti(7)).toBe('0.07')
    expect(formatCenti(123456789)).toBe('1,234,567.89')
    expect(centiToInputText(123456)).toBe('1234.56')
  })

  it('values a line as HALF_UP(quantity x unit price / 100), exactly', () => {
    expect(lineValueMinor(20000, 62500)).toBe(12500000) // 200.00 x 625.00 = 125,000.00
    expect(lineValueMinor(1, 50)).toBe(1) // 0.01 x 0.50 = 0.005 -> rounds half up to 0.01
    expect(lineValueMinor(1, 49)).toBe(0)
    expect(lineValueMinor(333, 100)).toBe(333)
    // A product beyond 2^53 stays exact until the final division.
    expect(lineValueMinor(10_000_000_000, 10_000_000_000_000)).toBe(1e21)
  })

  it('values hours at an hourly rate with the same rule', () => {
    expect(hoursValueMinor(14000, 6250)).toBe(875000) // 140.00 h x 62.50
    expect(hoursValueMinor(2000, 6250)).toBe(125000)
    expect(hoursValueMinor(1, 6250)).toBe(63) // 0.01 h x 62.50 = 0.625 -> 0.63
  })
})

describe('rates and conversion (4 dp text, HALF_UP)', () => {
  it('reads a 4 dp rate as a scaled integer and refuses anything else', () => {
    expect(rateScaled('0.8650')).toBe(8650)
    expect(rateScaled('1')).toBe(10000)
    expect(rateScaled('0.865')).toBe(8650)
    expect(rateScaled('0.86501')).toBeNull()
    expect(rateScaled('0')).toBeNull()
    expect(rateScaled('abc')).toBeNull()
  })

  it('converts minor units HALF_UP', () => {
    expect(convertMinor(4000000, '0.8650')).toBe(3460000)
    expect(convertMinor(1, '0.5000')).toBe(1) // 0.5 -> 1
    expect(convertMinor(1, '0.4999')).toBe(0)
    expect(convertMinor(100, 'bad')).toBeNull()
  })
})

describe('calendar dates', () => {
  it('adds days without time-zone shifts, across month and year ends', () => {
    expect(addDays('2026-10-05', 30)).toBe('2026-11-04')
    expect(addDays('2026-12-20', 30)).toBe('2027-01-19')
    expect(addDays('2026-02-27', 2)).toBe('2026-03-01')
    expect(addDays('nonsense', 3)).toBe('')
  })

  it('validates real dates only', () => {
    expect(isIsoDate('2026-02-29')).toBe(false)
    expect(isIsoDate('2028-02-29')).toBe(true)
    expect(isIsoDate('2026-13-01')).toBe(false)
    expect(isIsoDate('')).toBe(false)
  })

  it('counts days between and takes the date part of a timestamp', () => {
    expect(daysBetween('2026-10-05', '2026-11-04')).toBe(30)
    expect(daysBetween('2026-11-04', '2026-10-05')).toBe(-30)
    expect(datePart('2026-10-26T09:00:00Z')).toBe('2026-10-26')
  })
})
