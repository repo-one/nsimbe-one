import { describe, expect, it } from 'vitest'
import { formatMinorPlain, formatMoney, minorToInputText, parseMoney } from './money'

const GBP = { code: 'GBP', symbol: '£', minor_units: 2 }

describe('parseMoney', () => {
  it.each([
    ['100000', 10000000],
    ['100,000', 10000000],
    ['100,000.00', 10000000],
    ['99999.5', 9999950],
    ['99,999.00', 9999900],
    ['0.01', 1],
    ['.5', 50],
    ['5.', 500],
    ['007', 700],
    ['  12.34  ', 1234],
    ['10000000000.00', 1000000000000],
    ['100000000000.00', 10000000000000],
  ])('accepts %s', (text, minor) => {
    expect(parseMoney(text, 2)).toEqual({ ok: true, minor })
  })

  it.each([
    ['', 'Enter an amount.'],
    ['-5', 'negative'],
    ['(5)', 'negative'],
    ['abc', 'digits only'],
    ['12a', 'digits only'],
    ['1e5', 'digits only'],
    ['£100', 'digits only'],
    ['1.234', 'at most 2 decimal'],
    ['1,00', 'groups of three'],
    ['12,34,567', 'groups of three'],
    ['0,001', 'groups of three'], // a leading 0 group is not a thousands separator (Day 2 backlog B2-P4-10)
    ['00,100', 'groups of three'],
    ['1.2.3', 'digits only'],
    ['100000000000.01', 'too large'],
    ['99999999999999999999', 'too large'],
  ])('rejects %j', (text, fragment) => {
    const result = parseMoney(text, 2)
    expect(result.ok).toBe(false)
    if (!result.ok) expect(result.error.toLowerCase()).toContain(fragment.toLowerCase())
  })

  it('respects the currency minor units', () => {
    expect(parseMoney('1.5', 0).ok).toBe(false)
    expect(parseMoney('15', 0)).toEqual({ ok: true, minor: 15 })
    expect(parseMoney('1.234', 3)).toEqual({ ok: true, minor: 1234 })
    expect(parseMoney('1.2345', 3).ok).toBe(false)
  })

  it('never loses a penny to floating point', () => {
    expect(parseMoney('0.29', 2)).toEqual({ ok: true, minor: 29 })
    expect(parseMoney('1.15', 2)).toEqual({ ok: true, minor: 115 })
    expect(parseMoney('4.35', 2)).toEqual({ ok: true, minor: 435 })
  })
})

describe('money formatting', () => {
  it('formats with symbol, grouping and fixed decimals', () => {
    expect(formatMoney(10000000, GBP)).toBe('£100,000.00')
    expect(formatMoney(9999900, GBP)).toBe('£99,999.00')
    expect(formatMoney(100, GBP)).toBe('£1.00')
    expect(formatMoney(5, GBP)).toBe('£0.05')
    expect(formatMoney(0, GBP)).toBe('£0.00')
    expect(formatMoney(-100, GBP)).toBe('-£1.00')
    expect(formatMoney(123456789012, GBP)).toBe('£1,234,567,890.12')
  })

  it('handles zero and three decimal currencies', () => {
    expect(formatMinorPlain(1500, 0)).toBe('1,500')
    expect(formatMinorPlain(1234567, 3)).toBe('1,234.567')
    expect(formatMinorPlain(7, 3)).toBe('0.007')
  })

  it('round-trips through input text', () => {
    expect(minorToInputText(10000000, 2)).toBe('100000.00')
    expect(parseMoney(minorToInputText(9999950, 2), 2)).toEqual({ ok: true, minor: 9999950 })
  })
})
