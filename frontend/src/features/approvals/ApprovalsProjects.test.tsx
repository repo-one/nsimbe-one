import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { financeManager } from '../../test/apFixtures'
import { defaultRoutes, mockApi, ok } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { ApprovalItem } from '../../types/ap'
import type { ProjectApprovalItem } from '../../types/projects'
import { APPROVAL_TYPE_LABEL, APPROVAL_TYPE_ORDER, APPROVAL_TYPE_SINGULAR, approvalPath, countsByType } from './approvalsCommon'

/** Day 6: the approvals queue holds six new kinds, each opening under its project. Neutral identifiers only. */

const item = (type: ProjectApprovalItem['type'], id: number, number: string, projectId: number | null = 5): ProjectApprovalItem => ({
  type,
  id,
  number,
  counterparty: 'DMO',
  currency_code: 'GBP',
  amount_minor: 1_234_500,
  action: 'approve',
  submitted_at: '2026-10-20T09:00:00Z',
  project_id: projectId,
})

const queued: ProjectApprovalItem[] = [
  item('project_budget', 81, 'Original budget DMO'),
  item('project_take_on', 91, 'TO-DEMO-1'),
  item('project_variation', 61, 'VO-DMO-001'),
  item('project_forecast', 71, 'Forecast 2026-11-15'),
  item('work_in_progress', 101, 'WIP Nov 2026'),
  item('retention_release', 42, 'PC-DEMO-002'),
]

const asItems = (items: ProjectApprovalItem[]) => items as unknown as ApprovalItem[]

describe('approval kinds of Day 6', () => {
  it('has a label, a singular and a place in the display order for each new kind', () => {
    for (const entry of queued) {
      expect(APPROVAL_TYPE_LABEL[entry.type]).toBeTruthy()
      expect(APPROVAL_TYPE_SINGULAR[entry.type]).toBeTruthy()
      expect(APPROVAL_TYPE_ORDER).toContain(entry.type)
    }
  })

  it('opens each kind under its project, and the release on its own page', () => {
    expect(approvalPath(item('project_budget', 81, 'x'))).toBe('/projects/5/budget')
    expect(approvalPath(item('project_take_on', 91, 'x'))).toBe('/projects/5/budget')
    expect(approvalPath(item('project_variation', 61, 'x'))).toBe('/projects/5/variations')
    expect(approvalPath(item('project_forecast', 71, 'x'))).toBe('/projects/5/forecasts')
    expect(approvalPath(item('work_in_progress', 101, 'x'))).toBe('/projects/5/billing')
    expect(approvalPath(item('retention_release', 42, 'x'))).toBe('/projects/5/retention/releases/42')
  })

  it('gives no link, rather than a wrong one, when the server sent no project', () => {
    for (const entry of queued) expect(approvalPath({ ...entry, project_id: null })).toBeNull()
  })

  it('counts each kind in the display order', () => {
    expect(countsByType(asItems(queued)).map((entry) => entry.type)).toEqual(['project_budget', 'project_take_on', 'project_variation', 'project_forecast', 'work_in_progress', 'retention_release'])
  })

  it('lists the new kinds on the approvals page with links that keep the entity', async () => {
    mockApi({ ...defaultRoutes(financeManager), 'GET /approvals?company_id=1': ok({ company_id: 1, total: queued.length, items: queued }) })
    renderApp('/approvals?entity=MCUK')
    expect(await screen.findByTestId('approvals-total')).toHaveTextContent('6 items waiting for your decision in MCUK.')
    for (const heading of ['Project budgets (1)', 'Project take-ons (1)', 'Project variations (1)', 'Project forecasts (1)', 'Work-in-progress valuations (1)', 'Retention releases (1)']) {
      expect(screen.getByRole('heading', { name: heading })).toBeInTheDocument()
    }
    expect(screen.getByRole('link', { name: 'VO-DMO-001' })).toHaveAttribute('href', '/projects/5/variations?entity=MCUK')
    expect(screen.getByRole('link', { name: 'PC-DEMO-002' })).toHaveAttribute('href', '/projects/5/retention/releases/42?entity=MCUK')
    const retention = screen.getByRole('region', { name: 'Retention releases' })
    expect(within(retention).getByText('£12,345.00')).toBeInTheDocument()
  })

  it('shows the number as plain text when the server sent no project to open it under', async () => {
    mockApi({ ...defaultRoutes(financeManager), 'GET /approvals?company_id=1': ok({ company_id: 1, total: 1, items: [item('retention_release', 42, 'PC-DEMO-002', null)] }) })
    renderApp('/approvals?entity=MCUK')
    expect(await screen.findByText('PC-DEMO-002')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'PC-DEMO-002' })).not.toBeInTheDocument()
  })
})
