import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { GL_READ, accounts, makeJournal, makeMe, projects } from '../../test/glFixtures'
import { defaultRoutes, mockApi, ok, type Handler } from '../../test/mockApi'
import { renderApp } from '../../test/renderApp'
import type { Me } from '../../types/api'
import type { Journal } from '../../types/gl'

/** Day 6 (AC13): a journal line that carries a project links to the project's summary when the caller may read project finance. */

const withProject: Journal = (() => {
  const journal = makeJournal(5, 'posted', [])
  const [first, second] = journal.lines
  return { ...journal, lines: [{ ...first!, project: { id: 7, code: 'ZZP', name: 'Sample Depot' } }, second!] }
})()

function routes(me: Me): Record<string, Handler> {
  return { ...defaultRoutes(me), 'GET /accounts': ok(accounts), 'GET /projects?company_id=1': ok(projects), 'GET /journals/5': ok(withProject) }
}

describe('journal line project link', () => {
  it('links the project to its summary, keeping the entity, for a user who may read project finance', async () => {
    mockApi(routes(makeMe(81, 'pia.reader', 'Pia Reader', [...GL_READ, 'projects.finance.read'])))
    renderApp('/gl/journals/5?entity=MCUK')
    const table = await screen.findByRole('region', { name: /^Lines of / })
    expect(within(table).getByRole('link', { name: 'ZZP Sample Depot' })).toHaveAttribute('href', '/projects/7/summary?entity=MCUK')
  })

  it('shows the project as plain text for a user who may not read project finance', async () => {
    mockApi(routes(makeMe(82, 'gil.reader', 'Gil Reader', GL_READ)))
    renderApp('/gl/journals/5?entity=MCUK')
    const table = await screen.findByRole('region', { name: /^Lines of / })
    expect(within(table).getByText('ZZP Sample Depot')).toBeInTheDocument()
    expect(within(table).queryByRole('link', { name: 'ZZP Sample Depot' })).toBeNull()
  })
})
