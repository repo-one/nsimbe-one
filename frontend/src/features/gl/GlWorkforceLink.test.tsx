import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { GL_READ, accounts, makeJournal, makeMe, projects } from '../../test/glFixtures'
import { defaultRoutes, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Journal, SourceDocument } from '../../types/gl'

/** Day 7: a journal posted from a payroll run, an expense claim or a reimbursement batch links back to it. */

function journalFrom(source: string, document: SourceDocument): Journal {
  const journal = makeJournal(5, 'posted', [])
  const [first, second] = journal.lines
  return { ...journal, source, source_document: document, lines: [{ ...first!, counterparty_type: 'employee', counterparty_code: 'EMP-TEST-0001' }, second!] } as unknown as Journal
}

function routes(journal: Journal): Record<string, Handler> {
  return { ...defaultRoutes(makeMe(81, 'pia.reader', 'Pia Reader', GL_READ)), 'GET /accounts': ok(accounts), 'GET /projects?company_id=1': ok(projects), 'GET /journals/5': ok(journal) }
}

describe('journal source links of Day 7', () => {
  it.each([
    ['payroll', { type: 'payroll_run', id: 7, number: 'RUN-TEST-1' }, 'Payroll', '/payroll/runs/7?entity=MCUK'],
    ['expense_claim', { type: 'expense_claim', id: 12, number: 'EXP-TEST-0001' }, 'Expense claim', '/expenses/claims/12?entity=MCUK'],
    ['expense_reimbursement', { type: 'expense_reimbursement', id: 4, number: 'REI-TEST-0001' }, 'Expense reimbursement', '/expenses/reimbursements/4?entity=MCUK'],
  ] as const)('links a %s journal to its source document, keeping the entity', async (source, document, label, href) => {
    mockApi(routes(journalFrom(source, document)))
    renderApp('/gl/journals/5?entity=MCUK')
    const origin = await screen.findByTestId('journal-source')
    expect(origin).toHaveTextContent(`${label}: ${document.number}`)
    expect(within(origin).getByRole('link', { name: document.number })).toHaveAttribute('href', href)
  })

  it('shows an employee counterparty on a line', async () => {
    mockApi(routes(journalFrom('payroll', { type: 'payroll_run', id: 7, number: 'RUN-TEST-1' })))
    renderApp('/gl/journals/5?entity=MCUK')
    const table = await screen.findByRole('region', { name: /^Lines of / })
    expect(within(table).getByText('EMP-TEST-0001 (employee)')).toBeInTheDocument()
  })
})
