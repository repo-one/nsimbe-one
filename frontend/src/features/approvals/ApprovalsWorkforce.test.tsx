import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { financeManager } from '../../test/apFixtures'
import { defaultRoutes, mockApi, ok } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { ApprovalItem } from '../../types/ap'
import type { WorkforceApprovalItem } from '../../types/workforce'
import { APPROVAL_TYPE_LABEL, APPROVAL_TYPE_ORDER, APPROVAL_TYPE_SINGULAR, approvalActionLabel, approvalPath, countsByType } from './approvalsCommon'

/** Day 7: the approvals queue holds four new kinds, each opening on its own page. Neutral identifiers only. */

const item = (type: WorkforceApprovalItem['type'], id: number, number: string, action: WorkforceApprovalItem['action'] = 'approve'): WorkforceApprovalItem => ({
  type,
  id,
  number,
  counterparty: 'Test counterparty',
  currency_code: 'GBP',
  amount_minor: 1_234_500,
  action,
  submitted_at: '2026-10-20T09:00:00Z',
})

const queued: WorkforceApprovalItem[] = [
  item('payroll_run', 7, 'RUN-TEST-1'),
  item('expense_claim', 12, 'EXP-TEST-0001', 'manager_approve'),
  item('expense_claim', 13, 'EXP-TEST-0002', 'finance_approve'),
  item('expense_reimbursement', 4, 'REI-TEST-0001'),
  item('purchase_requisition', 9, 'REQ-TEST-0001'),
]

const asItems = (items: WorkforceApprovalItem[]) => items as unknown as ApprovalItem[]

describe('approval kinds of Day 7', () => {
  it('has a label, a singular and a place in the display order for each new kind', () => {
    for (const entry of queued) {
      expect(APPROVAL_TYPE_LABEL[entry.type]).toBeTruthy()
      expect(APPROVAL_TYPE_SINGULAR[entry.type]).toBeTruthy()
      expect(APPROVAL_TYPE_ORDER).toContain(entry.type)
    }
  })

  it('opens each kind on its own page', () => {
    expect(approvalPath(item('payroll_run', 7, 'x'))).toBe('/payroll/runs/7')
    expect(approvalPath(item('expense_claim', 12, 'x'))).toBe('/expenses/claims/12')
    expect(approvalPath(item('expense_reimbursement', 4, 'x'))).toBe('/expenses/reimbursements/4')
    expect(approvalPath(item('purchase_requisition', 9, 'x'))).toBe('/procurement/requisitions/9')
  })

  it('names the stage of an expense claim in the action words', () => {
    expect(approvalActionLabel(item('expense_claim', 12, 'x', 'manager_approve'))).toBe('Approve as line manager')
    expect(approvalActionLabel(item('expense_claim', 12, 'x', 'finance_approve'))).toBe('Approve as finance')
    expect(approvalActionLabel(item('payroll_run', 7, 'x'))).toBe('Approve')
  })

  it('counts each kind in the display order', () => {
    expect(countsByType(asItems(queued)).map((entry) => [entry.type, entry.count])).toEqual([
      ['payroll_run', 1],
      ['expense_claim', 2],
      ['expense_reimbursement', 1],
      ['purchase_requisition', 1],
    ])
  })

  it('lists the new kinds on the approvals page with links that keep the entity and the stage of each claim', async () => {
    mockApi({ ...defaultRoutes(financeManager), 'GET /approvals?company_id=1': ok({ company_id: 1, total: queued.length, items: queued }) })
    renderApp('/approvals?entity=MCUK')
    expect(await screen.findByTestId('approvals-total')).toHaveTextContent('5 items waiting for your decision in MCUK.')
    for (const heading of ['Payroll runs (1)', 'Expense claims (2)', 'Reimbursement batches (1)', 'Purchase requisitions (1)']) {
      expect(screen.getByRole('heading', { name: heading })).toBeInTheDocument()
    }
    expect(screen.getByRole('link', { name: 'RUN-TEST-1' })).toHaveAttribute('href', '/payroll/runs/7?entity=MCUK')
    expect(screen.getByRole('link', { name: 'EXP-TEST-0001' })).toHaveAttribute('href', '/expenses/claims/12?entity=MCUK')
    expect(screen.getByRole('link', { name: 'REI-TEST-0001' })).toHaveAttribute('href', '/expenses/reimbursements/4?entity=MCUK')
    expect(screen.getByRole('link', { name: 'REQ-TEST-0001' })).toHaveAttribute('href', '/procurement/requisitions/9?entity=MCUK')
    const claims = screen.getByRole('region', { name: 'Expense claims' })
    expect(within(claims).getByText('Approve as line manager')).toBeInTheDocument()
    expect(within(claims).getByText('Approve as finance')).toBeInTheDocument()
    expect(within(screen.getByRole('region', { name: 'Payroll runs' })).getByText('£12,345.00')).toBeInTheDocument()
  })
})
