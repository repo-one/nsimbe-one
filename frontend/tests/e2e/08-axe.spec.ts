import { mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { runDir } from './support/paths'
import { USERS, apiGet, apiLogin, settled, type ApiCompany } from './support/helpers'

/** Serious and critical violations fail the test. Everything else is recorded in axe-results.json. */
const BLOCKING = new Set(['serious', 'critical'])

interface Journey {
  name: string
  signedIn: boolean
  route: (firstCode: string) => string
}

const JOURNEYS: Journey[] = [
  { name: 'login', signedIn: false, route: () => '/login' },
  { name: 'finance-home-entity', signedIn: true, route: (code) => `/?entity=${code}` },
  { name: 'finance-home-group', signedIn: true, route: () => '/?entity=GROUP' },
  { name: 'admin-users', signedIn: true, route: () => '/admin/users?entity=GROUP' },
  { name: 'admin-roles', signedIn: true, route: () => '/admin/roles?entity=GROUP' },
  { name: 'admin-organisation', signedIn: true, route: (code) => `/admin/organisation?entity=${code}` },
  { name: 'admin-calendar', signedIn: true, route: (code) => `/admin/calendar?entity=${code}` },
]

for (const journey of JOURNEYS) {
  test(`axe: ${journey.name} has no serious or critical violations`, async ({ page }, testInfo) => {
    let firstCode = 'GROUP'
    if (journey.signedIn) {
      await apiLogin(page, USERS.groupFd)
      const companies = await apiGet<ApiCompany[]>(page, '/companies')
      firstCode = companies[0]?.code ?? 'GROUP'
    }
    await page.goto(journey.route(firstCode))
    await settled(page)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()

    const results = await new AxeBuilder({ page }).analyze()
    const blocking = results.violations.filter((violation) => BLOCKING.has(violation.impact ?? ''))
    const other = results.violations.filter((violation) => !BLOCKING.has(violation.impact ?? ''))

    const directory = path.join(runDir(), 'axe')
    mkdirSync(directory, { recursive: true })
    writeFileSync(
      path.join(directory, `${testInfo.project.name}__${journey.name}.json`),
      JSON.stringify({
        project: testInfo.project.name,
        viewport: testInfo.project.use.viewport,
        page: journey.name,
        rules_passed: results.passes.length,
        blocking_violations: blocking.map(summarise),
        other_violations: other.map(summarise),
      }),
    )
    if (other.length > 0) {
      testInfo.annotations.push({ type: 'axe-other', description: other.map((violation) => `${violation.id} (${violation.impact})`).join(', ') })
    }

    expect(blocking.map(summarise), 'serious or critical axe violations').toEqual([])
  })
}

function summarise(violation: { id: string; impact?: string | null; help: string; nodes: { target: unknown }[] }) {
  return {
    id: violation.id,
    impact: violation.impact ?? null,
    help: violation.help,
    node_count: violation.nodes.length,
    targets: violation.nodes.slice(0, 5).map((node) => node.target),
  }
}
