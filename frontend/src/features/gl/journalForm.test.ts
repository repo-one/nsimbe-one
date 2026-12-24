import { describe, expect, it } from 'vitest'
import { accounts } from '../../test/glFixtures'
import { balanceStatus, buildInput, computeTotals, emptyForm, hasErrors, validateForm, type FormLine } from './journalForm'

const GBP = { code: 'GBP', symbol: '£', minor_units: 2 }

function line(over: Partial<FormLine>): FormLine {
  return {
    key: 'k',
    accountCode: '',
    debit: '',
    credit: '',
    projectCode: '',
    costCentreCode: '',
    counterpartyCode: '',
    reference: '',
    description: '',
    ...over,
  }
}

describe('live totals and balance text', () => {
  it('says Balanced when debits equal credits', () => {
    const totals = computeTotals([line({ debit: '100,000.00' }), line({ credit: '100000' })], 2)
    expect(totals).toEqual({ debitMinor: 10000000, creditMinor: 10000000, hasInvalid: false })
    expect(balanceStatus(totals, GBP)).toEqual({ balanced: true, text: 'Balanced' })
  })

  it('says debits exceed credits by the exact difference', () => {
    const totals = computeTotals([line({ debit: '100000' }), line({ credit: '99999' })], 2)
    expect(balanceStatus(totals, GBP)).toEqual({
      balanced: false,
      text: 'Out of balance by £1.00 — debits exceed credits',
    })
  })

  it('says credits exceed debits', () => {
    const totals = computeTotals([line({ debit: '99999.99' }), line({ credit: '100000' })], 2)
    expect(balanceStatus(totals, GBP).text).toBe('Out of balance by £0.01 — credits exceed debits')
  })

  it('ignores invalid cells in the totals and flags them', () => {
    const totals = computeTotals([line({ debit: '12x' }), line({ credit: '5' })], 2)
    expect(totals).toEqual({ debitMinor: 0, creditMinor: 500, hasInvalid: true })
  })
})

describe('validation and payload', () => {
  const base = { ...emptyForm('2026-11-10'), description: 'Accrual' }

  it('requires a counterparty on control accounts', () => {
    const form = {
      ...base,
      lines: [line({ key: 'a', accountCode: '2100', credit: '10' }), line({ key: 'b', accountCode: '5100', debit: '10' })],
    }
    const { errors } = validateForm(form, accounts, 2)
    expect(errors.perLine.a?.counterparty).toMatch(/supplier code is required/)
    expect(errors.perLine.b).toBeUndefined()
    const fixed = { ...form, lines: [{ ...(form.lines[0] as FormLine), counterpartyCode: 'SUP-1' }, form.lines[1] as FormLine] }
    expect(hasErrors(validateForm(fixed, accounts, 2).errors)).toBe(false)
  })

  it('requires exactly one of debit or credit, greater than zero', () => {
    const form = {
      ...base,
      lines: [
        line({ key: 'a', accountCode: '5100', debit: '1', credit: '1' }),
        line({ key: 'b', accountCode: '2160' }),
        line({ key: 'c', accountCode: '2160', credit: '0' }),
      ],
    }
    const { errors } = validateForm(form, accounts, 2)
    expect(errors.perLine.a?.debit).toMatch(/not both/)
    expect(errors.perLine.b?.debit).toMatch(/Enter a debit or a credit/)
    expect(errors.perLine.c?.credit).toMatch(/greater than zero/)
  })

  it('builds integer minor-unit payloads and does not block an unbalanced journal', () => {
    const form = {
      ...base,
      lines: [
        line({ key: 'a', accountCode: '5100', debit: '100,000.00', projectCode: 'BTH', reference: 'GRN-UK-2026-0877' }),
        line({ key: 'b', accountCode: '2160', credit: '99,999.00', reference: 'GRN-UK-2026-0877' }),
      ],
    }
    const { errors, amounts } = validateForm(form, accounts, 2)
    expect(hasErrors(errors)).toBe(false)
    const input = buildInput(form, 1, accounts, amounts)
    expect(input.lines).toEqual([
      { account_code: '5100', side: 'Dr', amount_minor: 10000000, project_code: 'BTH', reference: 'GRN-UK-2026-0877' },
      { account_code: '2160', side: 'Cr', amount_minor: 9999900, reference: 'GRN-UK-2026-0877' },
    ])
    expect(input).toMatchObject({ company_id: 1, gl_date: '2026-11-10', journal_type: 'standard' })
  })
})
