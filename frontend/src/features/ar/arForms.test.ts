import { describe, expect, it } from 'vitest'
import type { OpenDocument } from '../../types/ap'
import { openInvoiceDoc } from '../../test/arFixtures'
import { parsePercent, previewRetention, retentionMinor } from './arMath'
import { validateCustomer, emptyCustomerForm } from './customerForm'
import { emptyInvoiceForm, emptyLine, validateInvoice, functionalEquivalent, type InvoiceFormState } from './invoiceForm'
import { emptyReceiptForm, validateReceipt, type ReceiptFormState } from './receiptForm'

describe('retention preview (HALF_UP, integer maths)', () => {
  it('is gross x rate / 100 in minor units', () => {
    expect(retentionMinor(1000000, '5')).toBe(50000)
    expect(retentionMinor(1000000, '5.00')).toBe(50000)
    expect(retentionMinor(1000000, '0')).toBe(0)
    expect(retentionMinor(1000000, '7.5')).toBe(75000)
  })

  it.each([
    [50, '5', 3], // 2.5 -> 3 (half rounds up)
    [30, '5', 2], // 1.5 -> 2
    [10, '5', 1], // 0.5 -> 1
    [9, '5', 0], // 0.45 -> 0
    [4, '12.5', 1], // 0.5 -> 1
    [3, '12.5', 0], // 0.375 -> 0
    [199, '2.5', 5], // 4.975 -> 5
    [100001, '7.5', 7500], // 7500.075 -> 7500
  ])('rounds half up: gross %i at %s%% gives %i', (gross, rate, expected) => {
    expect(retentionMinor(gross, rate)).toBe(expected)
  })

  it('stays exact at the largest amounts (no float)', () => {
    expect(retentionMinor(10_000_000_000_000, '20')).toBe(2_000_000_000_000)
    expect(retentionMinor(9_999_999_999_999, '19.99')).toBe(Number((9_999_999_999_999n * 1999n + 5000n) / 10000n))
  })

  it('gives amount due as gross less retention', () => {
    expect(previewRetention(50, '5')).toEqual({ grossMinor: 50, retentionMinor: 3, amountDueMinor: 47 })
    expect(previewRetention(1000000, 'x')).toBeNull()
  })

  it('accepts 0 to 20 with at most 2 decimal places and says why otherwise', () => {
    expect(parsePercent('0')).toEqual({ ok: true, hundredths: 0 })
    expect(parsePercent('20')).toEqual({ ok: true, hundredths: 2000 })
    expect(parsePercent('7.5')).toEqual({ ok: true, hundredths: 750 })
    for (const bad of ['', '20.01', '21', '5.555', '-1', '1e1', 'abc', '100']) expect(parsePercent(bad).ok).toBe(false)
    expect(parsePercent('21')).toEqual({ ok: false, error: 'Retention can be at most 20%.' })
  })
})

describe('customer invoice validation', () => {
  const form = (changes: Partial<InvoiceFormState> = {}): InvoiceFormState => ({
    ...emptyInvoiceForm('CUS-GB-THAMES'),
    invoiceDate: '2026-10-09',
    project: 'LCT',
    retentionRate: '5',
    lines: [{ ...emptyLine('LCT'), description: 'Valuation 3', amount: '10,000.00' }],
    ...changes,
  })

  it('builds the request with the retention rate as text and amounts in minor units', () => {
    const result = validateInvoice(form(), 1, 2)
    expect(result.errors).toEqual({})
    expect(result.input).toEqual({
      company_id: 1,
      customer_code: 'CUS-GB-THAMES',
      invoice_date: '2026-10-09',
      project_code: 'LCT',
      retention_rate: '5',
      lines: [{ description: 'Valuation 3', project_code: 'LCT', amount_minor: 1000000 }],
    })
    expect(result.preview).toEqual({ grossMinor: 1000000, retentionMinor: 50000, amountDueMinor: 950000 })
  })

  it('asks for the header project when retention is above zero, but not when it is zero', () => {
    expect(validateInvoice(form({ project: '' }), 1, 2).errors.project_code).toMatch(/header project/)
    expect(validateInvoice(form({ project: '', retentionRate: '0' }), 1, 2).input).not.toBeNull()
  })

  it('sums valid lines even while another line is incomplete, and names the line that is wrong', () => {
    const result = validateInvoice(form({ lines: [{ ...emptyLine('LCT'), description: 'A', amount: '10.00' }, { ...emptyLine(), description: '', amount: 'x' }] }), 1, 2)
    expect(result.grossMinor).toBe(1000)
    expect(result.input).toBeNull()
    expect(result.errors['lines.1.description']).toBeDefined()
    expect(result.errors['lines.1.project_code']).toBeDefined()
    expect(result.errors['lines.1.amount_minor']).toBeDefined()
  })

  it('rejects a bad rate, no customer, no date, zero amounts', () => {
    const result = validateInvoice(form({ customerCode: '', invoiceDate: '', retentionRate: '25', lines: [{ ...emptyLine('LCT'), description: 'A', amount: '0' }] }), 1, 2)
    expect(Object.keys(result.errors).sort()).toEqual(['customer_code', 'invoice_date', 'lines.0.amount_minor', 'retention_rate'])
  })

  it('converts the lines one by one for the functional equivalent', () => {
    expect(functionalEquivalent([1000000], '0.8650')).toBe(865000)
    expect(functionalEquivalent([1, 1], '0.5000')).toBe(2) // each half rounds up: 1 + 1
    expect(functionalEquivalent([100], 'x')).toBeNull()
  })
})

describe('receipt allocation validation', () => {
  const gbp = { code: 'GBP', symbol: '£', minor_units: 2 }
  const eur = { code: 'EUR', symbol: '€', minor_units: 2 }
  const docs: OpenDocument[] = [openInvoiceDoc(401, 'INV-UK-0001', 950000), openInvoiceDoc(402, 'INV-UK-0002', 200000)]
  const form = (allocations: Record<string, string>, changes: Partial<ReceiptFormState> = {}): ReceiptFormState => ({
    ...emptyReceiptForm('CUS-GB-THAMES'),
    receiptDate: '2026-11-02',
    amount: '11,500.00',
    payerReference: 'BACS 88123',
    allocations,
    ...changes,
  })
  const check = (f: ReceiptFormState, list = docs, currency = gbp, code = 'GBP') => validateReceipt(f, 1, code, currency, 'GBP', list)

  it('accepts an amount allocated exactly in full and builds the request', () => {
    const result = check(form({ '401': '9,500.00', '402': '2000.00' }))
    expect(result.errors).toEqual({})
    expect(result.allocatedMinor).toBe(1150000)
    expect(result.unallocatedMinor).toBe(0)
    expect(result.input).toEqual({
      company_id: 1,
      customer_code: 'CUS-GB-THAMES',
      receipt_date: '2026-11-02',
      amount_minor: 1150000,
      currency_code: 'GBP',
      payer_reference: 'BACS 88123',
      allocations: [
        { invoice_id: 401, amount_minor: 950000 },
        { invoice_id: 402, amount_minor: 200000 },
      ],
    })
  })

  it('allows a part payment of a functional-currency invoice', () => {
    const result = check(form({ '401': '4000.00' }, { amount: '4,000.00' }))
    expect(result.input?.allocations).toEqual([{ invoice_id: 401, amount_minor: 400000 }])
  })

  it('refuses an allocation above what is outstanding on the invoice', () => {
    const result = check(form({ '402': '2000.01' }, { amount: '2,000.01' }))
    expect(result.rows[1]?.error).toBe('More than the £2,000.00 outstanding on this invoice.')
    expect(result.errors['allocation.402']).toBeDefined()
    expect(result.input).toBeNull()
  })

  it('refuses a receipt that is not allocated in full, and says how much is left', () => {
    const result = check(form({ '401': '9,500.00' }))
    expect(result.unallocatedMinor).toBe(200000)
    expect(result.errors.allocations).toBe('£2,000.00 is not allocated. A receipt must be allocated in full: there is no cash on account on Day 3.')
    expect(result.input).toBeNull()
  })

  it('refuses allocations that add up to more than the receipt', () => {
    const result = check(form({ '401': '9,500.00', '402': '2000.00' }, { amount: '10,000.00' }))
    expect(result.unallocatedMinor).toBe(-150000)
    expect(result.errors.allocations).toBe('The allocations are £1,500.00 more than the receipt amount.')
  })

  it('needs at least one allocation', () => {
    const result = check(form({}))
    expect(result.errors.allocations).toBe('Allocate the receipt to at least one open invoice.')
  })

  it('lets a foreign-currency invoice be part-settled, but never above what is outstanding', () => {
    const foreign = [openInvoiceDoc(403, 'INV-UK-0003', 1000000, { currency_code: 'EUR' })]
    const partial = check(form({ '403': '5,000.00' }, { amount: '5,000.00' }), foreign, eur, 'EUR')
    expect(partial.errors).toEqual({})
    expect(partial.input).toMatchObject({ currency_code: 'EUR', amount_minor: 500000, allocations: [{ invoice_id: 403, amount_minor: 500000 }] })

    const over = check(form({ '403': '10000.01' }, { amount: '10,000.01' }), foreign, eur, 'EUR')
    expect(over.rows[0]?.error).toBe('More than the €10,000.00 outstanding on this invoice.')
    expect(over.input).toBeNull()
  })

  it('sends the bank account only when one is in force, and refuses when none can be used', () => {
    const foreign = [openInvoiceDoc(403, 'INV-UK-0003', 1000000, { currency_code: 'EUR' })]
    const state = form({ '403': '10000.00' }, { amount: '10,000.00' })
    const withBank = validateReceipt(state, 1, 'EUR', eur, 'GBP', foreign, { id: 13 })
    expect(withBank.input).toMatchObject({ bank_account_id: 13 })
    const without = validateReceipt(state, 1, 'EUR', eur, 'GBP', foreign)
    expect(without.input).not.toHaveProperty('bank_account_id')
    const blocked = validateReceipt(state, 1, 'EUR', eur, 'GBP', foreign, { id: null, problem: 'No active bank account can be used for this receipt.' })
    expect(blocked.input).toBeNull()
    expect(blocked.errors.bank_account_id).toBe('No active bank account can be used for this receipt.')
  })

  it('refuses a receipt dated before the invoice, a zero allocation, and a missing payer reference', () => {
    expect(check(form({ '401': '9,500.00' }, { amount: '9,500.00', receiptDate: '2026-10-01' })).rows[0]?.error).toBe('The receipt date is before the invoice date.')
    expect(check(form({ '401': '0' }, { amount: '1.00' })).rows[0]?.error).toMatch(/above zero/)
    expect(check(form({ '401': '9,500.00' }, { amount: '9,500.00', payerReference: ' ' })).errors.payer_reference).toBeDefined()
  })
})

describe('customer validation', () => {
  const base = { ...emptyCustomerForm({ country_code: 'GB', functional_currency: { code: 'GBP' } }), code: 'cus-gb-thames', name: 'Thames Estates Ltd' }

  it('builds the request, with the credit limit in minor units', () => {
    const result = validateCustomer({ ...base, credit_limit: '500,000.00' }, 2)
    expect(result.input).toEqual({ code: 'CUS-GB-THAMES', name: 'Thames Estates Ltd', country_code: 'GB', currency_code: 'GBP', payment_terms_days: 30, credit_limit_minor: 50000000, is_active: true })
  })

  it('leaves the limit out when blank, and refuses a bad code and terms', () => {
    expect(validateCustomer(base, 2).input).not.toHaveProperty('credit_limit_minor')
    const bad = validateCustomer({ ...base, code: 'THAMES', payment_terms_days: '181' }, 2)
    expect(Object.keys(bad.errors).sort()).toEqual(['code', 'payment_terms_days'])
  })

  it('does not let an existing credit limit be blanked (the API cannot clear it)', () => {
    expect(validateCustomer(base, 2, true).errors.credit_limit_minor).toMatch(/cannot be removed/)
  })
})
