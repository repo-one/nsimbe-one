import { describe, expect, it } from 'vitest'
import { claim, categories, postedClaim } from './expensesFixtures'
import { claimFormFrom, emptyClaimForm, mileageAmountMinor, newClaimLine, overLimit, validateClaim, type ClaimFormState, type ClaimLineForm } from './claimForm'
import { claimSteps, differenceWords } from './expensesLogic'

const line = (changes: Partial<ClaimLineForm>): ClaimLineForm => ({ ...newClaimLine(), date: '2026-11-03', description: 'Item', ...changes })
const form = (...lines: ClaimLineForm[]): ClaimFormState => ({ purpose: 'Site visit', lines })
const check = (state: ClaimFormState) => validateClaim(state, categories, 1, 2)

describe('mileage amount (miles x the illustrative rate)', () => {
  it('is HALF_UP of miles x rate in whole minor units, with no float arithmetic', () => {
    expect(mileageAmountMinor(2000, 45)).toBe(900) // 20.00 miles x 45
    expect(mileageAmountMinor(1250, 45)).toBe(563) // 12.50 x 45 = 562.5, rounded half up
    expect(mileageAmountMinor(1, 45)).toBe(0) // 0.01 mile x 45 = 0.45 -> 0
    expect(mileageAmountMinor(1111, 45)).toBe(500) // 499.95 -> 500
  })
})

describe('policy limits (illustrative)', () => {
  const travel = categories[0]
  it('flags only an amount above the limit', () => {
    expect(overLimit(15000, travel)).toBe(false)
    expect(overLimit(15001, travel)).toBe(true)
    expect(overLimit(99999999, categories[1])).toBe(false) // mileage has no limit
    expect(overLimit(1, undefined)).toBe(false)
  })

  it('requires a justification for an over-limit line and accepts it once given', () => {
    const over = check(form(line({ category: 'TRAVEL', amount: '150.01' })))
    expect(over.input).toBeNull()
    expect(over.errors['lines.0.justification']).toMatch(/justification/)
    expect(over.lines[0]?.over).toBe(true)
    const ok = check(form(line({ category: 'TRAVEL', amount: '150.01', justification: 'Client site, no cheaper train' })))
    expect(ok.input?.lines[0]).toMatchObject({ amount_minor: 15001, justification: 'Client site, no cheaper train' })
  })

  it('does not require one at the limit', () => {
    const atLimit = check(form(line({ category: 'TRAVEL', amount: '150.00' })))
    expect(atLimit.errors).toEqual({})
    expect(atLimit.input?.lines[0]).not.toHaveProperty('justification')
  })
})

describe('validateClaim', () => {
  it('sums integer minor units exactly (0.10 + 0.20 is 30, not 0.30000000000000004)', () => {
    const result = check(form(line({ category: 'TRAVEL', amount: '0.10' }), line({ category: 'TRAVEL', amount: '0.20' })))
    expect(result.totalMinor).toBe(30)
    expect(result.input?.lines.map((item) => item.amount_minor)).toEqual([10, 20])
  })

  it('sends miles, not an amount, for a mileage line, and the codes the API wants', () => {
    const result = check(form(line({ category: 'MILEAGE', miles: '12.50', project: 'MRD', costCentre: 'CC-OPS', receipt: ' R-1 ' })))
    expect(result.input).toEqual({
      company_id: 1,
      purpose: 'Site visit',
      lines: [{ expense_date: '2026-11-03', category_code: 'MILEAGE', description: 'Item', miles_centi: 1250, project_code: 'MRD', cost_centre_code: 'CC-OPS', receipt_reference: 'R-1' }],
    })
    expect(result.lines[0]?.amountMinor).toBe(563)
    expect(result.totalMinor).toBe(563)
  })

  it('names every missing or wrong field of a line', () => {
    const result = check({ purpose: ' ', lines: [{ ...newClaimLine(), amount: '12.345' }] })
    expect(result.input).toBeNull()
    expect(Object.keys(result.errors).sort()).toEqual(['lines.0.category_code', 'lines.0.description', 'lines.0.expense_date', 'purpose'])
    const money = check(form(line({ category: 'TRAVEL', amount: '12.345' })))
    expect(money.errors['lines.0.amount_minor']).toMatch(/at most 2 decimal/)
    const zero = check(form(line({ category: 'TRAVEL', amount: '0' })))
    expect(zero.errors['lines.0.amount_minor']).toMatch(/more than zero/)
    const miles = check(form(line({ category: 'MILEAGE', miles: '0' })))
    expect(miles.errors['lines.0.miles_centi']).toMatch(/more than zero/)
  })

  it('needs at least one line', () => {
    expect(check({ purpose: 'Trip', lines: [] }).errors.lines).toBe('Add at least one line.')
    expect(emptyClaimForm().lines).toHaveLength(1)
  })

  it('round-trips an existing claim into the form and back', () => {
    const state = claimFormFrom(claim(), 2)
    expect(state.lines[0]).toMatchObject({ category: 'TRAVEL', amount: '51.00', project: 'MRD', costCentre: 'CC-OPS', receipt: 'RCPT-77' })
    expect(state.lines[1]).toMatchObject({ category: 'MILEAGE', miles: '20.00', amount: '' })
    const result = check(state)
    expect(result.errors).toEqual({})
    expect(result.totalMinor).toBe(6000)
  })
})

describe('status chain', () => {
  const states = (c: ReturnType<typeof claim>) => Object.fromEntries(claimSteps(c).map((step) => [step.key, step.state]))

  it('marks where a submitted claim is', () => {
    expect(states(claim({ status: 'submitted', submitted_at: '2026-11-05T09:00:00Z' }))).toEqual({ created: 'done', submitted: 'done', manager: 'current', finance: 'waiting', reimbursed: 'waiting' })
  })

  it('marks a posted claim as waiting for a batch, and a paid one as done', () => {
    expect(states(postedClaim())).toEqual({ created: 'done', submitted: 'done', manager: 'done', finance: 'done', reimbursed: 'current' })
    expect(states(postedClaim({ status: 'paid' })).reimbursed).toBe('done')
  })

  it('shows the stage that rejected the claim and why', () => {
    const rejected = claim({
      status: 'rejected',
      submitted_at: '2026-11-05T09:00:00Z',
      rejected_by: { id: 52, full_name: 'Michael Brennan', job_title: 'PM' },
      rejection_reason: 'Receipt missing',
      approvals: [{ stage: 'manager', decision: 'rejected', by: { id: 52, full_name: 'Michael Brennan', job_title: 'PM' }, at: '2026-11-06T09:00:00Z', reason: 'Receipt missing' }],
    })
    const steps = claimSteps(rejected)
    expect(steps.find((step) => step.key === 'manager')).toMatchObject({ state: 'rejected' })
    expect(steps.find((step) => step.key === 'manager')?.detail).toContain('Receipt missing')
    expect(steps.find((step) => step.key === 'finance')?.state).toBe('waiting')
  })
})

describe('differenceWords', () => {
  const text = (minor: number) => `£${minor}`
  it('says no difference, or the size and direction in words', () => {
    expect(differenceWords(0, text)).toBe('No difference')
    expect(differenceWords(25, text)).toBe('Sub-ledger is £25 higher than the ledger')
    expect(differenceWords(-25, text)).toBe('Sub-ledger is £25 lower than the ledger')
  })
})
