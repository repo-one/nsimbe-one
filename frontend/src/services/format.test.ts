import { describe, expect, it } from 'vitest'
import { formatFiscalYear } from './format'

describe('formatFiscalYear', () => {
  it('shows a January start as a calendar year', () => {
    expect(formatFiscalYear(2026, 1)).toBe('FY2026')
  })

  it('shows any other start month as two calendar years', () => {
    expect(formatFiscalYear(2026, 10)).toBe('FY2026/27')
    expect(formatFiscalYear(2025, 4)).toBe('FY2025/26')
  })

  it('keeps a two-digit second year at century boundaries', () => {
    expect(formatFiscalYear(2099, 10)).toBe('FY2099/00')
    expect(formatFiscalYear(2008, 10)).toBe('FY2008/09')
  })
})
