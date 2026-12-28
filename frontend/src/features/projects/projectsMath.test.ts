import { describe, expect, it } from 'vitest'
import { formatMoney } from '../../services/money'
import { BAR_F_FIGURES, parseYamlMap } from './barFixture'
import { FIGURE_KIND, FIGURE_LABEL } from './projectsCommon'
import { schedule } from './projectsFixtures'
import {
  BUDGET_CATEGORY_ORDER,
  changeWords,
  checkRelease,
  checkVariation,
  COST_CATEGORY_ORDER,
  parseCategoryDrafts,
  parseDefectsMonths,
  parseOptionalAmount,
  parseReleaseShare,
  parseRetentionRate,
  parseSignedAmount,
  positionWords,
  previewMinor,
  varianceWords,
} from './projectsMath'

const GBP = { code: 'GBP', symbol: '£', minor_units: 2 }
const text = (minor: number) => formatMoney(minor, GBP)

describe('the bar reader and the figure table', () => {
  it('reads every figure of scenario F at run time, and the screens know how to show each one', () => {
    const keys = Object.keys(BAR_F_FIGURES)
    expect(keys).toHaveLength(24)
    for (const key of keys) {
      expect(Object.keys(FIGURE_KIND), `no display kind for ${key}`).toContain(key)
      expect(Object.keys(FIGURE_LABEL), `no label for ${key}`).toContain(key)
    }
    expect(Object.keys(FIGURE_KIND)).toHaveLength(keys.length)
  })

  it('parses nested blocks, quoted text, numbers and booleans', () => {
    const map = parseYamlMap('a:\n  b: 12\n  c: "x y"\n  d: true\ne: {k: v}\n')
    expect(map).toEqual({ a: { b: 12, c: 'x y', d: true }, e: '{k: v}' })
  })
})

describe('amounts', () => {
  it('parses optional amounts to minor units with no float, empty meaning 0', () => {
    expect(parseOptionalAmount('', 2)).toEqual({ ok: true, value: 0 })
    expect(parseOptionalAmount('1,234.50', 2)).toEqual({ ok: true, value: 123_450 })
    expect(parseOptionalAmount('0.1', 2)).toEqual({ ok: true, value: 10 })
    expect(parseOptionalAmount('1.005', 2).ok).toBe(false)
    expect(parseOptionalAmount('-5', 2).ok).toBe(false)
  })

  it('parses signed amounts: a leading minus is a reduction', () => {
    expect(parseSignedAmount('-12,500.00', 2)).toEqual({ ok: true, value: -1_250_000 })
    expect(parseSignedAmount('12.34', 2)).toEqual({ ok: true, value: 1_234 })
    expect(parseSignedAmount('-0', 2)).toEqual({ ok: true, value: 0 })
    expect(parseSignedAmount('abc', 2).ok).toBe(false)
  })

  it('collects category lines in order, keeps a typed 0 and reports bad boxes by category', () => {
    const parsed = parseCategoryDrafts({ labour: '10.00', materials: '5', contingency: '0', other: 'x' }, BUDGET_CATEGORY_ORDER, 2)
    expect(parsed.lines).toEqual([
      { category: 'materials', amount_minor: 500 },
      { category: 'labour', amount_minor: 1_000 },
      { category: 'contingency', amount_minor: 0 },
    ])
    expect(parsed.errors.other).toBeDefined()
    expect(parsed.totalMinor).toBe(1_500)
    expect(parseCategoryDrafts({ contingency: '9' }, COST_CATEGORY_ORDER, 2).lines).toEqual([])
  })
})

describe('words, never colour or sign alone', () => {
  it('says over or under budget', () => {
    expect(varianceWords(250_000, text)).toBe('Over budget by £2,500.00')
    expect(varianceWords(-250_000, text)).toBe('Under budget by £2,500.00')
    expect(varianceWords(0, text)).toBe('On budget')
  })

  it('says contract asset or liability', () => {
    expect(positionWords(1_000, text)).toContain('Contract asset (under-billed, work in progress) of £10.00')
    expect(positionWords(-1_000, text)).toContain('Contract liability (over-billed) of £10.00')
    expect(positionWords(0, text)).toContain('Balanced')
  })

  it('says increase or decrease of a change', () => {
    expect(changeWords(5_000, text, 'revenue')).toBe('Revenue increase of £50.00')
    expect(changeWords(-5_000, text, 'cost')).toBe('Cost decrease of £50.00')
    expect(changeWords(0, text, 'cost')).toBe('No cost change')
  })
})

describe('variation and release forms', () => {
  it('needs a description, a valid amount, one non-zero change and a date', () => {
    expect(checkVariation({ description: '', revenue: '', cost: '', effectiveOn: '' }, 2).errors).toMatchObject({ description: expect.any(String), revenue: expect.stringContaining('cannot both be 0'), effective: expect.any(String) })
    const good = checkVariation({ description: 'Extra work', revenue: '-100.00', cost: '', effectiveOn: '2026-11-01' }, 2)
    expect(good.errors).toEqual({})
    expect(good.revenueMinor).toBe(-10_000)
    expect(good.costMinor).toBe(0)
    expect(checkVariation({ description: 'x', revenue: '1.234', cost: '', effectiveOn: '2026-11-01' }, 2).errors.revenue).toContain('decimal')
  })

  it('needs a certificate, numbers and a real date', () => {
    expect(Object.keys(checkRelease({ certificateType: '', certificateNumber: '', certificateDate: '2026-02-30', invoiceNumber: '' }))).toEqual(['type', 'number', 'date', 'invoice'])
    expect(checkRelease({ certificateType: 'practical_completion', certificateNumber: 'C-1', certificateDate: '2026-11-02', invoiceNumber: 'INV-1' })).toEqual({})
  })

  it('previews the server schedule amount, and all that is held for a final certificate prepared before the first', () => {
    expect(previewMinor(schedule, 'practical_completion')).toBe(320_000)
    expect(previewMinor(schedule, 'making_good_defects')).toBe(schedule.held_minor)
    const afterFirst = { ...schedule, held_minor: 320_000, tranches: schedule.tranches.map((tranche) => (tranche.tranche === 1 ? { ...tranche, status: 'released' as const } : tranche)) }
    expect(previewMinor(afterFirst, 'making_good_defects')).toBe(320_000)
  })
})

describe('contract retention terms', () => {
  it('keeps the retention rate between 0 and 20 with two decimals, as 2 dp text', () => {
    expect(parseRetentionRate('5')).toEqual({ ok: true, value: '5.00' })
    expect(parseRetentionRate('2.5')).toEqual({ ok: true, value: '2.50' })
    expect(parseRetentionRate('0')).toEqual({ ok: true, value: '0.00' })
    expect(parseRetentionRate('20.00')).toEqual({ ok: true, value: '20.00' })
    expect(parseRetentionRate('20.01').ok).toBe(false)
    expect(parseRetentionRate('1.234').ok).toBe(false)
    expect(parseRetentionRate('-1').ok).toBe(false)
    expect(parseRetentionRate('').ok).toBe(false)
  })

  it('keeps the first-tranche share above 0 and below 100', () => {
    expect(parseReleaseShare('50')).toEqual({ ok: true, value: '50.00' })
    expect(parseReleaseShare('0.01')).toEqual({ ok: true, value: '0.01' })
    expect(parseReleaseShare('99.99')).toEqual({ ok: true, value: '99.99' })
    expect(parseReleaseShare('0').ok).toBe(false)
    expect(parseReleaseShare('100').ok).toBe(false)
  })

  it('keeps the defects period at whole months from 0 to 60', () => {
    expect(parseDefectsMonths('0')).toEqual({ ok: true, value: 0 })
    expect(parseDefectsMonths('60')).toEqual({ ok: true, value: 60 })
    expect(parseDefectsMonths('61').ok).toBe(false)
    expect(parseDefectsMonths('1.5').ok).toBe(false)
  })
})
