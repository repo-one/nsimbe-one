import { describe, expect, it } from 'vitest'
import type { CurrencyFormat } from '../../services/money'
import { adjustmentSources, balanceCheckSentence, lineChip, parseSignedMoney, previewAdjustmentLines, reasonProblem, rowChip, selectionTotals, signoffBlockers } from './bankMath'
import { bankAccountRef, finalFigures, gl1010, ledgerLines, makeRec, openFigures, rows, rules } from './bankFixtures'

const gbp: CurrencyFormat = { code: 'GBP', symbol: '£', minor_units: 2 }

describe('parseSignedMoney', () => {
  it('turns balance text into minor units and the plain decimal text the API wants, without floats', () => {
    expect(parseSignedMoney('2,500,000.00', 2)).toEqual({ ok: true, minor: 250000000, text: '2500000.00' })
    expect(parseSignedMoney('3222794.26', 2)).toEqual({ ok: true, minor: 322279426, text: '3222794.26' })
    expect(parseSignedMoney('-4,000.5', 2)).toEqual({ ok: true, minor: -400050, text: '-4000.50' })
    expect(parseSignedMoney('0', 2)).toEqual({ ok: true, minor: 0, text: '0.00' })
    expect(parseSignedMoney('0.10', 2)).toEqual({ ok: true, minor: 10, text: '0.10' })
  })

  it('refuses text that is not an amount', () => {
    for (const bad of ['', 'abc', '1.234', '12,34.00', '--5', '1e3']) {
      expect(parseSignedMoney(bad, 2).ok).toBe(false)
    }
  })
})

describe('balanceCheckSentence', () => {
  it('states the agreement or the disagreement with the amounts', () => {
    const check = { opening_balance_minor: 250000000, closing_balance_minor: 322279426, rows_counted: 10, rows_net_minor: 72279426, computed_closing_minor: 322279426, difference_minor: 0, agrees: true }
    expect(balanceCheckSentence(check, gbp)).toBe('Opening £2,500,000.00 + 10 rows = £3,222,794.26, agrees to the stated closing balance')
    expect(balanceCheckSentence({ ...check, rows_counted: 1, computed_closing_minor: 100, difference_minor: 5, agrees: false }, gbp)).toBe(
      'Opening £2,500,000.00 + 1 row = £1.00, does NOT agree to the stated closing balance of £3,222,794.26 (difference £0.05)',
    )
  })
})

describe('selectionTotals and reasons', () => {
  it('sums signed amounts per side and reports the difference', () => {
    const totals = selectionTotals(rows, ledgerLines, new Set([104]), new Set([203]))
    expect(totals).toEqual({ bankMinor: -1464000, ledgerMinor: -1464000, differenceMinor: 0 })
    expect(selectionTotals(rows, ledgerLines, new Set([105]), new Set([209])).differenceMinor).toBe(480000 - 1960000)
    expect(selectionTotals(rows, ledgerLines, new Set(), new Set())).toEqual({ bankMinor: 0, ledgerMinor: 0, differenceMinor: 0 })
  })

  it('wants a reason of 5 to 500 characters', () => {
    expect(reasonProblem('')).toMatch(/Enter a reason/)
    expect(reasonProblem('  abcd ')).toMatch(/at least 5/)
    expect(reasonProblem('abcde')).toBeNull()
    expect(reasonProblem('x'.repeat(501))).toMatch(/at most 500/)
  })
})

describe('status chips', () => {
  const rec = makeRec()
  it('names the rule or the exception in words', () => {
    const chip = (n: number) => rowChip(rows[n - 1]!, rec.matches, rec.exceptions).label
    expect(chip(1)).toBe('Matched R1')
    expect(chip(3)).toBe('Duplicate – excluded')
    expect(chip(4)).toBe('Proposed (R2)')
    expect(chip(5)).toBe('Unidentified')
    expect(chip(7)).toBe('Bank fee')
    const line = (n: number) => lineChip(ledgerLines[n - 1]!, rec.matches, rec.exceptions).label
    expect(line(1)).toBe('Matched R1')
    expect(line(3)).toBe('Proposed (R2)')
    expect(line(8)).toBe('Unpresented')
    expect(line(9)).toBe('In transit')
  })

  it('a reversed match no longer holds its row', () => {
    const matches = rec.matches.map((match) => (match.id === 1 ? { ...match, status: 'reversed' as const } : match))
    expect(rowChip(rows[0]!, matches, rec.exceptions).label).toBe('Not matched yet')
  })
})

describe('adjustment journal preview', () => {
  it('lists the debit line first for each fee row: Dr bank charges / Cr bank', () => {
    const sources = adjustmentSources(rec(), 'bank_charges')
    expect(sources.map((row) => row.bank_txn_id)).toEqual(['BT-1006', 'BT-1010'])
    const lines = previewAdjustmentLines('bank_charges', sources, rules, gl1010)
    expect(lines.map((line) => [line.line_number, line.account.code, line.side, line.amount_minor, line.bank_ref])).toEqual([
      [1, '6500', 'Dr', 5000, 'BT-1006'],
      [2, '1010', 'Cr', 5000, 'BT-1006'],
      [3, '6500', 'Dr', 9000, 'BT-1010'],
      [4, '1010', 'Cr', 9000, 'BT-1010'],
    ])
  })

  it('puts an unidentified receipt Dr bank / Cr suspense and an unidentified payment the other way', () => {
    const receipt = previewAdjustmentLines('suspense', adjustmentSources(rec(), 'suspense'), rules, gl1010)
    expect(receipt.map((line) => [line.account.code, line.side, line.amount_minor])).toEqual([
      ['1010', 'Dr', 480000],
      ['2900', 'Cr', 480000],
    ])
    const payment = previewAdjustmentLines('suspense', [{ ...rows[4]!, amount_minor: -5000 }], rules, gl1010)
    expect(payment.map((line) => [line.account.code, line.side])).toEqual([
      ['2900', 'Dr'],
      ['1010', 'Cr'],
    ])
    const refund = previewAdjustmentLines('bank_charges', [{ ...rows[4]!, amount_minor: 100 }], rules, gl1010)
    expect(refund.map((line) => [line.account.code, line.side])).toEqual([
      ['1010', 'Dr'],
      ['6500', 'Cr'],
    ])
  })

  it('has no sources once the exceptions are resolved', () => {
    const resolved = makeRec({ exceptions: makeRec().exceptions.map((exception) => ({ ...exception, status: exception.status === 'open' ? ('resolved' as const) : exception.status })) })
    expect(adjustmentSources(resolved, 'bank_charges')).toEqual([])
  })
})

describe('signoffBlockers', () => {
  it('lists open blocking exceptions, pending journals and a difference; timing items do not block', () => {
    const blockers = signoffBlockers(makeRec(), '£2,330.00')
    expect(blockers).toEqual(['2 open reference mismatch exceptions', '2 open bank fee exceptions', '1 open unmatched bank exception', 'an unreconciled difference of £2,330.00'])
    const clean = makeRec({ figures: finalFigures, exceptions: makeRec().exceptions.filter((exception) => exception.status !== 'open') })
    expect(signoffBlockers(clean, '£0.00')).toEqual([])
    expect(openFigures.unreconciled_difference_minor).not.toBe(0)
    expect(bankAccountRef.gl_account.code).toBe('1010')
  })
})

function rec() {
  return makeRec()
}
