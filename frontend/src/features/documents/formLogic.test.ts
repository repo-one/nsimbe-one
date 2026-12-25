import { describe, expect, it } from 'vitest'
import { ApiError } from '../../services/api'
import { currencyFmt, makePo, makePoLine, proposal, proposedPayment } from '../../test/apFixtures'
import { assignmentFormIsValid } from '../../test/formHelpers'
import { docKey, previewPayments, validateBatch } from '../ap/batchForm'
import { validateCreditNote } from '../ap/creditNoteForm'
import { computedDueDate, emptyFreeLine, emptyInvoiceForm, functionalEquivalent, poLinesAsForm, previewMatch, validateInvoice, type InvoiceFormState } from '../ap/invoiceForm'
import { emptySupplierForm, validateSupplier } from '../ap/supplierForm'
import { computeApproval, emptyTimesheetForm, newWeek, validateTimesheet } from '../contractors/timesheetMath'
import { emptyPoForm, newPoLine, validatePo, validateReceipt } from '../procurement/poForm'
import { fxDirectionOf, fxWords, totalsByCurrency } from './documentCommon'
import { problemFromError, summaryItems } from './formState'

const GBP = currencyFmt('GBP', '£')
const EUR = currencyFmt('EUR', 'EUR ')

describe('error problems and the summary', () => {
  it('maps FastAPI 422 locations and domain error codes to fields, keeping the message', () => {
    const error = new ApiError(422, 'validation_error', 'The request was not valid.', null, [
      { loc: ['supplier_invoice_number'], message: 'String should have at most 40 characters' },
      { loc: ['lines', 0, 'amount_minor'], message: 'Input should be greater than 0' },
    ])
    const problem = problemFromError(error)
    expect(problem.fields).toEqual({
      supplier_invoice_number: 'String should have at most 40 characters',
      'lines.0.amount_minor': 'Input should be greater than 0',
    })
    const duplicate = problemFromError(new ApiError(409, 'duplicate_invoice', 'Invoice X already exists.', { existing_invoice_id: 9 }), {
      codeToField: { duplicate_invoice: 'supplier_invoice_number' },
    })
    expect(duplicate.fields.supplier_invoice_number).toBe('Invoice X already exists.')
    expect(duplicate.code).toBe('duplicate_invoice')
    expect(duplicate.detail?.existing_invoice_id).toBe(9)
    expect(problemFromError(new Error('boom'))).toMatchObject({ message: 'boom', code: null })
  })

  it('lists field problems in field order, then unmatched ones, then the server message once', () => {
    const items = summaryItems(
      [
        { key: 'a', label: 'Alpha', id: 'id-a' },
        { key: 'b', label: 'Beta', id: 'id-b' },
      ],
      { b: 'wrong', a: 'bad', other: 'stray' },
      'Server said no.',
    )
    expect(items).toEqual([
      { id: 'id-a', message: 'Alpha: bad' },
      { id: 'id-b', message: 'Beta: wrong' },
      { id: null, message: 'stray' },
      { id: null, message: 'Server said no.' },
    ])
    expect(summaryItems([{ key: 'a', label: 'Alpha', id: 'x' }], { a: 'Server said no.' }, 'Server said no.')).toHaveLength(1)
  })
})

describe('supplier form', () => {
  const company = { country_code: 'GB', functional_currency: { code: 'GBP' } }
  it('accepts a valid supplier and normalises the code', () => {
    const form = { ...emptySupplierForm(company), code: 'sup-de-rhein', name: ' Rhein Steel GmbH ', country_code: 'DE', currency_code: 'EUR', payment_terms_days: '30' }
    const { errors, input } = validateSupplier(form)
    expect(errors).toEqual({})
    expect(input).toMatchObject({ code: 'SUP-DE-RHEIN', name: 'Rhein Steel GmbH', currency_code: 'EUR', payment_terms_days: 30, is_active: true })
  })

  it('names every problem next to its field', () => {
    const { errors, input } = validateSupplier({ ...emptySupplierForm(company), code: 'RHEIN', name: '', country_code: 'D', payment_terms_days: '181' })
    expect(input).toBeNull()
    expect(Object.keys(errors).sort()).toEqual(['code', 'country_code', 'name', 'payment_terms_days'])
    expect(errors.payment_terms_days).toContain('180')
  })
})

describe('supplier invoice form', () => {
  const minorUnits = 2
  const base = (): InvoiceFormState => ({
    ...emptyInvoiceForm('SUP-DE-RHEIN'),
    number: 'RB-7001',
    invoiceDate: '2026-10-05',
    lines: [{ ...emptyFreeLine(), account: '5100', description: 'Steel', amount: '40,000.00' }],
  })

  it('parses amounts from strings into integer minor units and totals them', () => {
    const result = validateInvoice(base(), 1, minorUnits)
    expect(result.errors).toEqual({})
    expect(result.totalMinor).toBe(4000000)
    expect(result.input?.lines).toEqual([{ account_code: '5100', description: 'Steel', amount_minor: 4000000 }])
    expect(result.input).toMatchObject({ company_id: 1, counterparty_code: 'SUP-DE-RHEIN', supplier_invoice_number: 'RB-7001', invoice_date: '2026-10-05' })
    expect(result.input).not.toHaveProperty('due_date')
  })

  it('refuses a missing supplier, number and date, and a bad amount, per field', () => {
    const state = { ...base(), supplierCode: '', number: ' ', invoiceDate: '', lines: [{ ...emptyFreeLine(), account: '', description: '', amount: '12.345' }] }
    const { errors, input } = validateInvoice(state, 1, minorUnits)
    expect(input).toBeNull()
    expect(errors.counterparty_code).toBeDefined()
    expect(errors.supplier_invoice_number).toBeDefined()
    expect(errors.invoice_date).toBeDefined()
    expect(errors['lines.0.account_code']).toBeDefined()
    expect(errors['lines.0.description']).toBeDefined()
    expect(errors['lines.0.amount_minor']).toContain('decimal')
  })

  it('refuses a due date before the invoice date and passes an overridden one through', () => {
    expect(validateInvoice({ ...base(), dueDate: '2026-10-01' }, 1, minorUnits).errors.due_date).toContain('before')
    expect(validateInvoice({ ...base(), dueDate: '2026-11-20' }, 1, minorUnits).input?.due_date).toBe('2026-11-20')
  })

  it('computes the due date from the invoice date and the payment terms', () => {
    expect(computedDueDate('2026-10-05', 30)).toBe('2026-11-04')
    expect(computedDueDate('', 30)).toBe('')
  })

  it('converts the functional equivalent line by line, HALF_UP', () => {
    expect(functionalEquivalent([4000000], '0.8650')).toBe(3460000)
    expect(functionalEquivalent([1, 1], '0.5000')).toBe(2) // each 0.5 rounds up separately
    expect(functionalEquivalent([100], 'x')).toBeNull()
  })

  it('offers PO lines prefilled with received-and-not-yet-invoiced quantity, and links the chosen ones', () => {
    const po = makePo(501)
    const lines = poLinesAsForm(po, minorUnits)
    expect(lines).toHaveLength(1)
    expect(lines[0]).toMatchObject({ poLineId: 701, include: false, quantity: '30.00', unitPrice: '625.00' })
    const state: InvoiceFormState = { ...base(), poId: '501', lines: [{ ...lines[0]!, include: true }] }
    const result = validateInvoice(state, 1, minorUnits)
    expect(result.errors).toEqual({})
    expect(result.input?.purchase_order_id).toBe(501)
    expect(result.input?.lines[0]).toMatchObject({ purchase_order_line_id: 701, quantity_centi: 3000, unit_price_minor: 62500 })
    expect(result.totalMinor).toBe(1875000)
  })

  it('needs at least one included PO line', () => {
    const lines = poLinesAsForm(makePo(501), minorUnits)
    const { errors } = validateInvoice({ ...base(), poId: '501', lines }, 1, minorUnits)
    expect(errors.lines).toContain('at least one')
  })

  it('previews the match: quantity against received-less-invoiced, price against the PO', () => {
    const line = makePoLine() // received 40.00, invoiced 10.00, price 625.00
    expect(previewMatch(line, 3000, 62500)).toEqual({ quantityVarianceCenti: 0, priceVarianceMinor: 0, matched: true })
    expect(previewMatch(line, 3500, 62500)).toMatchObject({ quantityVarianceCenti: 500, matched: false })
    expect(previewMatch(line, 3000, 63000)).toMatchObject({ priceVarianceMinor: 500, matched: false })
    expect(previewMatch(line, 2500, 62500).quantityVarianceCenti).toBe(-500)
  })
})

describe('credit note form', () => {
  const form = { invoiceId: '301', number: 'CN-9001', date: '2026-10-12', amount: '1,000.00', reason: 'Damaged', account: '', project: '' }
  it('accepts an amount up to the invoice open amount and refuses more, naming the limit', () => {
    expect(validateCreditNote(form, 4000000, EUR).input).toMatchObject({ amount_minor: 100000, supplier_invoice_id: 301 })
    const over = validateCreditNote({ ...form, amount: '40,000.01' }, 4000000, EUR)
    expect(over.input).toBeNull()
    expect(over.errors.amount_minor).toContain('EUR 40,000.00')
    expect(validateCreditNote({ ...form, amount: '0' }, 4000000, EUR).errors.amount_minor).toContain('more than zero')
    expect(validateCreditNote({ ...form, reason: ' ' }, 4000000, EUR).errors.reason).toBeDefined()
  })
})

describe('payment batch selection and FX preview', () => {
  it('previews functional paid and realised FX on the same formula as the server (carrying - paid)', () => {
    const [preview] = previewPayments(proposal(), new Set(['invoice:301']))
    expect(preview).toMatchObject({ amountMinor: 4000000, functionalPaidMinor: 3480000, carryingMinor: 3460000, realisedFxMinor: -20000, direction: 'loss', problem: null })
  })

  it('shows a gain when the carrying amount is higher than what is paid', () => {
    const gain = proposal({ payments: [proposedPayment({ payment_rate: '0.8600' })] })
    const [preview] = previewPayments(gain, new Set(['invoice:301']))
    expect(preview?.functionalPaidMinor).toBe(3440000)
    expect(preview?.realisedFxMinor).toBe(20000)
    expect(preview?.direction).toBe('gain')
  })

  it('nets credit notes off and refuses a payment of credit notes alone', () => {
    const withCredit = proposal({
      payments: [
        proposedPayment({
          credit_notes: [{ id: 5, kind: 'credit_note', number: 'CN-1', document_date: '2026-10-12', due_date: null, exchange_rate: '0.8650', amount_minor: 500000, carrying_minor: 432500 }],
        }),
      ],
    })
    const both = previewPayments(withCredit, new Set(['invoice:301', 'credit_note:5']))[0]
    expect(both).toMatchObject({ amountMinor: 3500000, carryingMinor: 3027500 })
    const only = previewPayments(withCredit, new Set(['credit_note:5']))[0]
    expect(only?.problem).toContain('invoice')
  })

  it('builds the create body only from selected documents, with optional payment numbers', () => {
    const p = proposal()
    expect(validateBatch(p, new Set(), {}, '', 1).errors.documents).toBeDefined()
    const ok = validateBatch(p, new Set([docKey({ kind: 'invoice', id: 301 })]), { 'SUP-DE-RHEIN': ' PAY-UK-3001 ' }, '', 1)
    expect(ok.input).toEqual({
      company_id: 1,
      payment_date: '2026-11-04',
      bank_account_code: '1010',
      payments: [{ counterparty_code: 'SUP-DE-RHEIN', payment_number: 'PAY-UK-3001', invoice_ids: [301], credit_note_ids: [] }],
    })
  })
})

describe('realised FX wording and totals', () => {
  it('says gain or loss in words, never by sign or colour alone', () => {
    expect(fxWords(-20000, 'loss', GBP)).toBe('Loss of £200.00')
    expect(fxWords(20000, 'gain', GBP)).toBe('Gain of £200.00')
    expect(fxWords(0, 'none', GBP)).toBe('No exchange difference')
    expect(fxDirectionOf(-1)).toBe('loss')
    expect(fxDirectionOf(1)).toBe('gain')
    expect(fxDirectionOf(0)).toBe('none')
  })

  it('totals by currency without mixing currencies', () => {
    const rows = [
      { c: 'EUR', m: 100 },
      { c: 'GBP', m: 50 },
      { c: 'EUR', m: 25 },
    ]
    expect(totalsByCurrency(rows, (row) => ({ currency: row.c, minor: row.m }))).toEqual([
      { currency: 'EUR', minor: 125 },
      { currency: 'GBP', minor: 50 },
    ])
  })
})

describe('purchase order form', () => {
  const filled = () => ({
    ...emptyPoForm(),
    supplierCode: 'SUP-DE-RHEIN',
    orderDate: '2026-09-20',
    lines: [{ ...newPoLine(), account: '5100', description: 'Steel', quantity: '200', unit: 'tonne' as const, unitPrice: '625.00' }],
  })
  it('values each line as quantity x unit price and totals them', () => {
    const result = validatePo(filled(), 1, 2, false)
    expect(result.errors).toEqual({})
    expect(result.lineValues).toEqual([12500000])
    expect(result.totalMinor).toBe(12500000)
    expect(result.input?.lines[0]).toMatchObject({ quantity_centi: 20000, unit_price_minor: 62500, unit: 'tonne' })
  })

  it('rounds a line value half up', () => {
    const state = { ...filled(), lines: [{ ...newPoLine(), account: '5100', description: 'x', quantity: '0.01', unit: 'each' as const, unitPrice: '0.50' }] }
    expect(validatePo(state, 1, 2, false).lineValues).toEqual([1])
  })

  it('reports per-line problems with the API field names', () => {
    const state = { ...filled(), lines: [{ ...newPoLine(), account: '', description: '', quantity: '0', unitPrice: '-1' }] }
    const { errors, input } = validatePo(state, 1, 2, false)
    expect(input).toBeNull()
    expect(Object.keys(errors)).toEqual(expect.arrayContaining(['lines.0.account_code', 'lines.0.description', 'lines.0.quantity_centi', 'lines.0.unit_price_minor']))
  })

  it('refuses a goods receipt above what is still to be received', () => {
    const open = { 701: 2400 }
    expect(validateReceipt([{ poLineId: 701, quantity: '24.01' }], open, '2026-10-03').errors['lines.0.quantity_received_centi']).toContain('over-receipt')
    const ok = validateReceipt([{ poLineId: 701, quantity: '24' }], open, '2026-10-03')
    expect(ok.input).toEqual({ receipt_date: '2026-10-03', lines: [{ purchase_order_line_id: 701, quantity_received_centi: 2400 }] })
    expect(validateReceipt([{ poLineId: 701, quantity: '' }], open, '2026-10-03').errors.lines).toBeDefined()
    expect(validateReceipt([{ poLineId: 701, quantity: '1' }], open, '').errors.receipt_date).toBeDefined()
  })
})

describe('timesheet approval maths', () => {
  const lines = [
    { id: 1, week_start: '2026-10-05', hours_centi: 4000 },
    { id: 2, week_start: '2026-10-12', hours_centi: 4000 },
    { id: 3, week_start: '2026-10-19', hours_centi: 4000 },
    { id: 4, week_start: '2026-10-26', hours_centi: 4000 },
  ]
  const rate = 6250

  it('approves everything by default: nothing disputed, payable = hours x rate, no reason needed', () => {
    const result = computeApproval(lines, {}, rate, '')
    expect(result).toMatchObject({ submittedCenti: 16000, approvedCenti: 16000, disputedCenti: 0, payableMinor: 1000000, disputedValueMinor: 0, hasDispute: false })
    expect(result.input).toEqual({ lines: lines.map((line) => ({ line_id: line.id, hours_approved: '40.00' })) })
  })

  it('computes disputed hours per line and in total, the payable value and the disputed value', () => {
    const result = computeApproval(lines, { 3: '30', 4: '30' }, rate, 'Two weeks short')
    expect(result.lines.map((line) => line.disputedCenti)).toEqual([0, 0, 1000, 1000])
    expect(result).toMatchObject({ approvedCenti: 14000, disputedCenti: 2000, payableMinor: 875000, disputedValueMinor: 125000, hasDispute: true })
    expect(result.input?.dispute_reason).toBe('Two weeks short')
    expect(result.input?.lines[2]).toEqual({ line_id: 3, hours_approved: '30.00' })
  })

  it('requires a reason only when hours are disputed', () => {
    expect(computeApproval(lines, { 4: '39.5' }, rate, '').errors.reason).toBeDefined()
    expect(computeApproval(lines, { 4: '39.5' }, rate, '   ').input).toBeNull()
    expect(computeApproval(lines, { 4: '39.5' }, rate, 'abc').errors.reason).toContain('5')
    expect(computeApproval(lines, { 4: '39.5' }, rate, 'Site records show 39.5').input).not.toBeNull()
    expect(computeApproval(lines, {}, rate, '').errors.reason).toBeUndefined()
  })

  it('refuses approved hours above submitted or not a number, naming the week', () => {
    const over = computeApproval(lines, { 1: '41' }, rate, '')
    expect(over.errors['line.1']).toContain('40.00')
    expect(over.input).toBeNull()
    expect(computeApproval(lines, { 2: 'abc' }, rate, '').errors['line.2']).toBeDefined()
    expect(computeApproval(lines, { 2: '-1' }, rate, '').input).toBeNull()
  })

  it('values hours with HALF_UP like the server', () => {
    const result = computeApproval([{ id: 1, week_start: '2026-10-05', hours_centi: 1 }], {}, 6250, '')
    expect(result.payableMinor).toBe(63)
  })
})

describe('recording a timesheet', () => {
  const asg = { start_date: '2026-09-01', end_date: '2026-12-31', hourly_rate_minor: 6250 }
  const form = () => ({
    ...emptyTimesheetForm('61'),
    periodStart: '2026-10-05',
    periodEnd: '2026-10-25',
    submittedDate: '2026-10-26',
    lines: [
      { ...newWeek('2026-10-05'), hours: '40' },
      { ...newWeek('2026-10-12'), hours: '40.5' },
    ],
  })

  it('sends hours as 2 dp text and totals them with the submitted value', () => {
    const result = validateTimesheet(form(), asg, 1)
    expect(result.errors).toEqual({})
    expect(result.totalCenti).toBe(8050)
    expect(result.valueMinor).toBe(503125)
    expect(result.input?.lines).toEqual([
      { week_start: '2026-10-05', hours: '40.00' },
      { week_start: '2026-10-12', hours: '40.50' },
    ])
  })

  it('refuses a period outside the assignment, a repeated week and impossible hours', () => {
    expect(validateTimesheet({ ...form(), periodEnd: '2027-01-02' }, asg, 1).errors.period_end).toContain('ends on')
    const repeated = { ...form(), lines: [{ ...newWeek('2026-10-05'), hours: '40' }, { ...newWeek('2026-10-05'), hours: '10' }] }
    expect(validateTimesheet(repeated, asg, 1).errors['lines.1.week_start']).toContain('already')
    const huge = { ...form(), lines: [{ ...newWeek('2026-10-05'), hours: '168.01' }] }
    expect(validateTimesheet(huge, asg, 1).errors['lines.0.hours']).toContain('168')
  })
})

describe('contractor assignment form', () => {
  it('needs an approver username, a positive rate and an end date not before the start', () => {
    expect(assignmentFormIsValid({ approver: '' })).toBe(false)
    expect(assignmentFormIsValid({ rate: '0' })).toBe(false)
    expect(assignmentFormIsValid({ endDate: '2026-08-31' })).toBe(false)
    expect(assignmentFormIsValid({})).toBe(true)
  })
})
