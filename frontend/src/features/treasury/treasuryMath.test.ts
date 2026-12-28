import { describe, expect, it } from 'vitest'
import { CONTRACT_FIGURES, gainLossPhrase } from './treasuryCommon'
import { milestoneTotals, parsePositiveAmount, parseRate, parseShare, previewFxTransaction, revaluationZeroText, shareText } from './treasuryMath'

describe('rates', () => {
  it('pads to 4 decimal places and refuses 5, zero and text', () => {
    expect(parseRate('0.85')).toEqual({ ok: true, value: '0.8500' })
    expect(parseRate('1')).toEqual({ ok: true, value: '1.0000' })
    expect(parseRate('0.12345')).toMatchObject({ ok: false })
    expect(parseRate('0')).toMatchObject({ ok: false })
    expect(parseRate('0.0000')).toMatchObject({ ok: false })
    expect(parseRate('-1')).toMatchObject({ ok: false })
    expect(parseRate('abc')).toMatchObject({ ok: false })
    expect(parseRate('')).toMatchObject({ ok: false })
    expect(parseRate('12345678.5')).toEqual({ ok: true, value: '12345678.5000' })
    expect(parseRate('123456789.5')).toMatchObject({ ok: false })
  })
})

describe('shares and milestone totals', () => {
  it('parses shares to hundredths with at most 2 dp, up to 100.00', () => {
    expect(parseShare('40')).toEqual({ ok: true, value: 4000 })
    expect(parseShare('33.5')).toEqual({ ok: true, value: 3350 })
    expect(parseShare('12.25')).toEqual({ ok: true, value: 1225 })
    expect(parseShare('12.255')).toMatchObject({ ok: false })
    expect(parseShare('100.01')).toMatchObject({ ok: false })
    expect(parseShare('0')).toMatchObject({ ok: false })
    expect(shareText(4000)).toBe('40.00')
    expect(shareText(1225)).toBe('12.25')
  })

  it('adds amounts at the currency precision and shares exactly', () => {
    const rows = [
      { code: 'A', description: 'x', share: '33.33', amount: '333.33' },
      { code: 'B', description: 'y', share: '66.67', amount: '666.67' },
    ]
    expect(milestoneTotals(rows, 2)).toEqual({ amountMinor: 100000, shareCenti: 10000, allParsed: true })
    expect(milestoneTotals([...rows, { code: 'C', description: 'z', share: '', amount: '5' }], 2).allParsed).toBe(false)
    expect(parsePositiveAmount('0', 2)).toMatchObject({ ok: false })
    expect(parsePositiveAmount('1,000.5', 2)).toEqual({ ok: true, value: 100050 })
    expect(parsePositiveAmount('1000.555', 2)).toMatchObject({ ok: false })
  })
})

describe('FX transaction preview', () => {
  const base = { sellAccount: 'S', sellCurrency: 'GBP', sellRate: '1.0000', buyAccount: 'B', buyCurrency: 'USD', functional: 'GBP' }

  it('puts the difference to 7100 as a loss when the buy leg is worth less than the sell leg', () => {
    const preview = previewFxTransaction({ ...base, sellMinor: 10_000, buyMinor: 12_000, buyRate: '0.8000' })
    // buy leg HALF_UP(12000 x 0.8) = 9600; sell leg 10000: the entity loses 400.
    expect(preview?.realisedMinor).toBe(-400)
    expect(preview?.lines.map((entry) => [entry.side, entry.functionalMinor])).toEqual([['Dr', 9600], ['Cr', 10000], ['Dr', 400]])
    expect(preview?.debitMinor).toBe(preview?.creditMinor)
  })

  it('puts a gain to Cr 7100 and balances', () => {
    const preview = previewFxTransaction({ ...base, sellMinor: 10_000, buyMinor: 12_500, buyRate: '0.8000' })
    expect(preview?.realisedMinor).toBe(0)
    const gain = previewFxTransaction({ ...base, sellMinor: 10_000, buyMinor: 13_000, buyRate: '0.8000' })
    expect(gain?.realisedMinor).toBe(400)
    expect(gain?.lines[2]).toMatchObject({ side: 'Cr', functionalMinor: 400 })
    expect(gain?.debitMinor).toBe(gain?.creditMinor)
  })

  it('has no 7100 line for a transfer in the same currency', () => {
    const preview = previewFxTransaction({ ...base, buyCurrency: 'GBP', sellMinor: 5_000, buyMinor: 5_000, buyRate: '1.0000' })
    expect(preview?.lines).toHaveLength(2)
    expect(preview?.realisedMinor).toBe(0)
  })

  it('rounds each leg half up on the exact half', () => {
    // 5 x 0.5000 = 2.5 -> 3
    const preview = previewFxTransaction({ ...base, sellMinor: 3, buyMinor: 5, buyRate: '0.5000' })
    expect(preview?.lines[0]?.functionalMinor).toBe(3)
  })
})

describe('words and labels', () => {
  it('says a revaluation line has a zero transaction amount in its currency', () => {
    expect(revaluationZeroText('EUR', 2)).toBe('0.00 EUR (revaluation)')
    expect(revaluationZeroText('JPY', 0)).toBe('0 JPY (revaluation)')
  })

  it('states gain, loss and nothing in text', () => {
    const text = (minor: number) => `£${minor}`
    expect(gainLossPhrase(5, text)).toBe('a gain of £5')
    expect(gainLossPhrase(-5, text)).toBe('a loss of £5')
    expect(gainLossPhrase(0, text)).toBe('no gain or loss')
  })

  it('has 17 distinct figures, the unbilled movement marked not posted', () => {
    expect(CONTRACT_FIGURES).toHaveLength(17)
    expect(new Set(CONTRACT_FIGURES.map((spec) => spec.key)).size).toBe(17)
    expect(CONTRACT_FIGURES.find((spec) => spec.key === 'fx_movement_on_unbilled_exposure_since_signing_not_posted_minor')?.note).toMatch(/not posted/i)
  })
})
