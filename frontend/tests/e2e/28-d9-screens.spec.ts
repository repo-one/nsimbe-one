import { createHash } from 'node:crypto'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test, type Locator, type Page } from '@playwright/test'
import { addDaysIso, decide, expectNoOverflow, field, forcePost } from './support/d3'
import { expectVisibleFocus, tabTo } from './support/d4'
import { barH, guardH7 } from './support/d8'
import {
  D9_USERS,
  auditRoute,
  baseUrlOf,
  closeControls,
  closeH,
  closePageOf,
  dayAfterHPeriod,
  expectMeasuredApi,
  hPeriod,
  measuredExpectation,
  periodContaining,
  sessionOf,
  setOwner,
  textEvidence,
  visit,
  visitRestricted,
} from './support/d9'
import { apiLogin, evidenceShot, expectNoSeriousAxe, isMobile, settled } from './support/helpers'
import { runDir } from './support/paths'

/**
 * Day 9 screens at all four viewports on the shared e2e database, BEFORE the close (plan D1, AC11): every Audit and Controls page (the close checklist
 * for MCUK October with its live statuses and no attempt yet, the control register and a control's live status, the audit log, findings, the compliance
 * calendar, access with the SoD report and the approval bands) and Administration's Backups render their content with no sideways page scroll and no
 * serious or critical axe violation; the loading, empty, error and restricted states; keyboard reachability; roles without a right see no action button
 * and the server refuses their writes. At desktop-1920 only, four one-time actions that touch no ledger row and never MCUK October: a manual control test
 * with its sign-off by a different user on a NOVEMBER period, a finding with an action and evidence, a compliance completion, and a backup created and
 * verified (and a corrupted one that fails verification) in the run's own backup folder (NSIMBE_BACKUP_DIR, set by playwright.config.ts).
 * Every control id, name, condition and figure is read from scenario-H.yaml at run time.
 */
const h = barH()
const yaml = closeH()
const entity = h.entity
const controls = closeControls()
const failingAtThisPoint = yaml.expected.close_attempts.attempt_1.failing_controls
// H7 on the shared e2e database before and after this file at every viewport: October stays open, E-J1 Proposed, no H-J5 (it changes nothing in October).
guardH7(entity)
const onceNote = 'State-changing Day 9 steps run once per run, in the desktop-1920 project (the database is shared by all projects); none touches MCUK October'
const MIN_TOUCH = 43.5

interface Ids {
  companyId: number
  octoberId: number
  octoberName: string
  novemberId: number
  novemberName: string
  controlIds: Record<string, number>
}
let found: Promise<Ids> | undefined

async function findIds(baseURL: string): Promise<Ids> {
  found ??= (async () => {
    const { api, companyId } = await sessionOf(baseURL, D9_USERS.closer, entity)
    try {
      const october = (await hPeriod(api, entity)).period
      const november = await periodContaining(api, companyId, dayAfterHPeriod())
      const register = await api.get<{ items: { id: number; code: string }[] }>(`/controls?company_id=${companyId}`)
      const attempts = (await closePageOf(api, companyId, october.id)).attempts
      if (attempts.length > 0) throw new Error('Ordering violated: October already has a close attempt. Spec 28 runs before spec 29 (project d9-close runs last).')
      return { companyId, octoberId: october.id, octoberName: october.name, novemberId: november.id, novemberName: november.name, controlIds: Object.fromEntries(register.items.map((item) => [item.code, item.id])) }
    } finally {
      await api.dispose()
    }
  })()
  return found
}

async function expectTouchHeight(target: Locator, label: string): Promise<void> {
  await target.scrollIntoViewIfNeeded()
  const box = await target.boundingBox()
  expect(box?.height ?? 0, `${label} is at least 44px tall`).toBeGreaterThanOrEqual(MIN_TOUCH)
}

interface Screen {
  name: string
  user: string
  route: (ids: Ids) => string
  heading: string | RegExp
  ready: (page: Page) => Locator
  extra?: (page: Page, ids: Ids, baseURL: string) => Promise<void>
}

const richard = D9_USERS.closer
const SCREENS: Screen[] = [
  {
    name: 'close-october',
    user: richard,
    route: (ids) => auditRoute('close', entity, `period=${ids.octoberId}`),
    heading: 'Period close',
    ready: (page) => page.getByTestId('close-control-CC1-name'),
    extra: async (page, ids, baseURL) => {
      await expect(page.getByTestId('close-period-status')).toHaveText('Open')
      await expect(page.getByTestId('close-no-attempts'), 'attempt 1 has not run').toBeVisible()
      await expect(page.locator('[data-testid^="close-attempt-"][data-testid$="-result"]')).toHaveCount(0)
      const { api, companyId } = await sessionOf(baseURL, richard, entity)
      try {
        const live = (await closePageOf(api, companyId, ids.octoberId)).evaluation
        expect(live.controls.map((control) => control.code), 'the nine controls in register order').toEqual(controls.map((control) => control.id))
        for (const control of controls) {
          const card = `close-control-${control.id}`
          await expect(page.getByTestId(`${card}-name`)).toHaveText(control.control)
          await expect(page.getByTestId(`${card}-condition`)).toHaveText(control.pass_condition)
          const api_ = live.controls.find((entry) => entry.code === control.id)
          await expect(page.getByTestId(`${card}-status`), `${control.id} live status equals the API's`).toHaveText(api_?.passed ? 'Passed' : 'Failed')
        }
        // The two controls the YAML says block attempt 1 fail now, with the YAML measured values; the EUR statement is imported by spec 29 (CC3 needs it), so CC3 may fail here and is not asserted.
        for (const code of failingAtThisPoint) await expect(page.getByTestId(`close-control-${code}-status`), `${code} fails against the live ledger`).toHaveText('Failed')
        for (const code of failingAtThisPoint) {
          const outcome = live.controls.find((entry) => entry.code === code)
          if (outcome) expectMeasuredApi(outcome, 1, 'live checklist before attempt 1')
        }
        for (const code of controls.map((control) => control.id).filter((id) => !failingAtThisPoint.includes(id) && id !== 'CC3')) {
          await expect(page.getByTestId(`close-control-${code}-status`), `${code} passes against the live ledger`).toHaveText('Passed')
        }
        await expect(page.getByTestId('close-control-CC8-measured-balance_minor')).toHaveAttribute('data-minor', String(measuredExpectation('CC8', 1).minor.balance_minor))
        await expect(page.getByRole('link', { name: 'Open the suspense register' })).toBeVisible()
        await expect(page.getByRole('link', { name: 'Open the FX revaluations' })).toBeVisible()
        await expect(page.getByRole('button', { name: 'Attempt close', exact: true }), 'the controller may attempt the close').toBeVisible()
      } finally {
        await api.dispose()
      }
    },
  },
  {
    name: 'close-november',
    user: richard,
    route: (ids) => auditRoute('close', entity, `period=${ids.novemberId}`),
    heading: 'Period close',
    ready: (page) => page.getByTestId('close-period-status'),
    extra: async (page) => {
      await expect(page.getByRole('button', { name: 'Attempt close', exact: true }), 'periods close in order: no close while October is open').toHaveCount(0)
      await expect(page.getByTestId('close-no-action')).toContainText('an earlier period of this entity is still open')
    },
  },
  {
    name: 'controls',
    user: richard,
    route: () => auditRoute('controls', entity),
    heading: 'Controls',
    ready: (page) => page.getByTestId('controls-register'),
    extra: async (page, ids, baseURL) => {
      const { api, companyId } = await sessionOf(baseURL, richard, entity)
      try {
        const close = (await api.get<{ items: { code: string; name: string; pass_condition: string; control_type: string; is_active: boolean }[]; total: number }>(`/controls?company_id=${companyId}&category=close`)).items
        expect(close.map((item) => item.code), 'C1: the close controls are exactly the YAML ids, in order').toEqual(controls.map((control) => control.id))
        for (const control of controls) {
          const row = close.find((item) => item.code === control.id)
          expect([row?.name, row?.pass_condition], `C1: ${control.id} name and pass condition equal the YAML`).toEqual([control.control, control.pass_condition])
          expect(row?.control_type).toBe('automated')
          await expect(page.getByTestId(`control-${control.id}-name`)).toHaveText(control.control)
          await expect(page.getByTestId(`control-${control.id}-condition`)).toHaveText(control.pass_condition)
        }
        const all = await api.get<{ total: number }>(`/controls?company_id=${companyId}`)
        await expect(page.getByTestId('controls-count')).toHaveText(`${all.total} controls`)
        expect(all.total, 'nine close controls plus the manual key controls').toBeGreaterThan(controls.length)
        await page.getByLabel('Category').selectOption('close')
        await expect(page.getByTestId('controls-count')).toHaveText(`${controls.length} controls`)
        await page.getByLabel('Category').selectOption('key')
        await expect(page.getByTestId('controls-count')).toHaveText(`${all.total - controls.length} controls`)
        await expect(page.getByTestId('control-KC1-name')).toBeVisible()
        await expect(page.getByTestId('control-CC1-name')).toHaveCount(0)
        await page.getByLabel('Category').selectOption('all')
        await expect(page.getByTestId('controls-honesty')).toContainText('never block a close')
        expect(ids.controlIds.CC8).toBeGreaterThan(0)
      } finally {
        await api.dispose()
      }
    },
  },
  {
    name: 'control-detail-CC8',
    user: richard,
    route: (ids) => auditRoute(`controls/${ids.controlIds.CC8}`, entity, `period=${ids.octoberId}`),
    heading: /^CC8 /,
    ready: (page) => page.getByTestId('control-live'),
    extra: async (page) => {
      const cc8 = controls.find((control) => control.id === 'CC8')
      await expect(page.getByTestId('control-condition')).toHaveText(cc8?.pass_condition ?? '')
      await expect(page.getByTestId('control-live-status')).toHaveText('Failed')
      await expect(page.getByTestId('control-live-measured-balance_minor')).toHaveAttribute('data-minor', String(measuredExpectation('CC8', 1).minor.balance_minor))
    },
  },
  {
    name: 'control-detail-KC3',
    user: richard,
    route: (ids) => auditRoute(`controls/${ids.controlIds.KC3}`, entity),
    heading: /^KC3 /,
    ready: (page) => page.getByTestId('control-condition'),
    extra: async (page) => {
      await expect(page.getByTestId('control-live'), 'a manual key control has no live ledger status').toHaveCount(0)
      await expect(page.getByRole('link', { name: 'Record a test' }).first(), 'the controller may record a test of a key control').toBeVisible()
    },
  },
  {
    name: 'audit-log',
    user: D9_USERS.fd,
    route: () => auditRoute('log', entity),
    heading: 'Audit log',
    ready: (page) => page.getByTestId('trail-rows'),
    extra: async (page) => {
      await expect(page.getByTestId('audit-export'), 'the finance director may export').toBeVisible()
      await expect(page.getByTestId('audit-count')).toContainText('audit row')
      expect(await page.locator('[data-testid^="trail-row-"]').count(), 'rows are numbered from 1').toBeGreaterThan(0)
      await expect(page.getByTestId('trail-row-1')).toContainText(/\w+\.\w+/)
    },
  },
  {
    name: 'findings',
    user: D9_USERS.auditor,
    route: () => auditRoute('findings', entity),
    heading: 'Findings',
    ready: (page) => page.getByRole('link', { name: 'Raise a finding' }),
    extra: async (page) => {
      await expect(page.getByLabel('Status')).toBeVisible()
      await expect(page.getByLabel('Severity')).toBeVisible()
    },
  },
  {
    name: 'compliance',
    user: richard,
    route: () => auditRoute('compliance', entity),
    heading: 'Compliance calendar',
    ready: (page) => page.getByTestId('compliance-count'),
    extra: async (page) => {
      await expect(page.getByTestId('compliance-labels')).toContainText('not legal advice')
      await expect(page.getByTestId(`compliance-MONTH_END_CLOSE-${yaml.inputs.period.start.slice(0, 7)}-status`), 'the October month-end close is read live from the open period').toContainText('Read live from the period: open')
      const statuses = await page.locator('[data-testid^="compliance-"][data-testid$="-status"]').allInnerTexts()
      expect(statuses.length).toBeGreaterThan(5)
      for (const status of statuses) expect(status, 'every status is words').toMatch(/Upcoming|Due soon|Overdue|Completed/)
    },
  },
  {
    name: 'access',
    user: D9_USERS.auditor,
    route: () => auditRoute('access', entity),
    heading: 'Access and SoD',
    ready: (page) => page.getByTestId('role-matrix'),
    extra: async (page, ids, baseURL) => {
      await expect(page.getByTestId('access-no-editing')).toContainText('cannot be edited in the application')
      await expect(page.getByTestId('sod-summary')).toBeVisible()
      await expect(page.getByTestId('approval-labels')).toContainText('Synthetic')
      await expect(page.getByTestId('access-review-control')).toContainText('KC1')
      const { api } = await sessionOf(baseURL, D9_USERS.auditor, entity)
      try {
        const sod = await api.get<{ unmitigated_count: number; total: number }>(`/access/sod-conflicts?company_id=${ids.companyId}`)
        expect(sod.unmitigated_count, 'the seed has no unmitigated segregation-of-duties conflict').toBe(0)
        await expect(page.getByTestId('sod-unmitigated')).toHaveCount(0)
        const matrix = await api.get<{ items: { id: number }[]; total: number }>(`/approval-matrix?company_id=${ids.companyId}`)
        expect(matrix.total).toBeGreaterThan(0)
        for (const band of matrix.items) await expect(page.getByTestId(`approval-band-${band.id}`), `band ${band.id} is shown`).toBeVisible()
        const users = await api.get<{ total: number }>(`/access/users?company_id=${ids.companyId}`)
        await expect(page.getByTestId('access-users-count')).toContainText(`${users.total} users`)
      } finally {
        await api.dispose()
      }
    },
  },
  {
    name: 'backups',
    user: D9_USERS.sysAdmin,
    route: () => '/admin/backups',
    heading: 'Backups',
    ready: (page) => page.getByTestId('backup-restore-note'),
    extra: async (page, ids, baseURL) => {
      await expect(page.getByTestId('backup-restore-note')).toContainText('not available in the application')
      await expect(page.getByRole('button', { name: 'Create a backup', exact: true }), 'the system administrator may create a backup').toBeVisible()
      const { api } = await sessionOf(baseURL, D9_USERS.sysAdmin, entity)
      try {
        const page_ = await api.get<{ total: number }>('/backups')
        if (page_.total === 0) await expect(page.getByText('No backups have been made')).toBeVisible()
        else await expect(page.getByTestId('backups-count')).toContainText('backup')
        expect(ids.companyId).toBeGreaterThan(0)
      } finally {
        await api.dispose()
      }
    },
  },
]

for (const screen of SCREENS) {
  test(`d9 ${screen.name}: renders its content, no sideways scroll, no serious axe violation`, async ({ page }, testInfo) => {
    const baseURL = baseUrlOf(testInfo)
    const ids = await findIds(baseURL)
    await visit(page, screen.user, screen.route(ids))
    await expect(page.getByRole('heading', { level: 1, name: screen.heading }).first()).toBeVisible()
    await expect(screen.ready(page).first()).toBeVisible()
    await expect(page.getByTestId('restricted-state')).toHaveCount(0)
    await expect(page.getByRole('alert').filter({ hasText: 'Could not load' })).toHaveCount(0)
    if (screen.extra) await screen.extra(page, ids, baseURL)
    await expectNoOverflow(page, screen.name)
    await expectNoSeriousAxe(page, testInfo, `d9-${screen.name}`)
    if (['close-october', 'controls', 'audit-log', 'findings', 'compliance', 'access', 'backups'].includes(screen.name)) await evidenceShot(page, `d9-screen-${screen.name}-${testInfo.project.name}`)
  })
}

test('d9 section tabs: Audit and Controls opens on the Period close tab and lists the six sections it may open, reachable by keyboard', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, richard, `/audit?entity=${entity}`)
  await expect(page).toHaveURL(/\/audit\/close/)
  const tabs = page.getByRole('navigation', { name: 'Audit and Controls sections' })
  await expect(tabs.getByRole('link')).toHaveText(['Period close', 'Controls', 'Audit log', 'Findings', 'Compliance calendar', 'Access and SoD'])
  await expect(tabs.getByRole('link', { name: 'Period close' })).toHaveAttribute('aria-current', 'page')
  await tabTo(page, tabs.getByRole('link', { name: 'Compliance calendar' }))
  await expectVisibleFocus(tabs.getByRole('link', { name: 'Compliance calendar' }), 'the Compliance calendar tab')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/audit\/compliance/)
  await expect(page.getByRole('heading', { level: 1, name: 'Compliance calendar' })).toBeVisible()
  expect(ids.companyId).toBeGreaterThan(0)
})

// ---- Loading, empty, error -----------------------------------------------------------------------------------------------------------------

test('d9 loading state: the period close shows a busy placeholder while it loads, then the checklist', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await apiLogin(page, richard)
  await page.route('**/api/v1/period-close?*', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500))
    await route.continue()
  })
  await page.goto(auditRoute('close', entity, `period=${ids.octoberId}`))
  await expect(page.locator('[aria-busy="true"]').first()).toBeVisible()
  await expectNoOverflow(page, 'loading state')
  await expectNoSeriousAxe(page, testInfo, 'd9-loading-close')
  await expect(page.getByTestId('close-control-CC1-name')).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0)
})

test('d9 error state: a failed control register load says so and Retry recovers (no control is shown meanwhile)', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await apiLogin(page, richard)
  let failing = true
  await page.route('**/api/v1/controls?*', async (route) => {
    if (failing) await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: { code: 'internal_error', message: 'Something went wrong.' } }) })
    else await route.continue()
  })
  await page.goto(auditRoute('controls', entity))
  const alert = page.getByRole('alert').filter({ hasText: 'Could not load the control register' })
  await expect(alert).toBeVisible()
  await expect(page.locator('[data-testid^="control-CC"]')).toHaveCount(0)
  await expectNoOverflow(page, 'error state')
  await expectNoSeriousAxe(page, testInfo, 'd9-error-controls')
  failing = false
  await alert.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByTestId('controls-register')).toBeVisible()
  await expect(alert).toHaveCount(0)
})

test('d9 error state: a failed period close load says so and Retry recovers', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await apiLogin(page, richard)
  let failing = true
  await page.route('**/api/v1/period-close?*', async (route) => {
    if (failing) await route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: { code: 'internal_error', message: 'Something went wrong.' } }) })
    else await route.continue()
  })
  await page.goto(auditRoute('close', entity, `period=${ids.octoberId}`))
  const alert = page.getByRole('alert').filter({ hasText: 'Could not load the period close' })
  await expect(alert).toBeVisible()
  await expect(page.locator('[data-testid^="close-control-"]')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Attempt close', exact: true }), 'no close button while the checklist is unavailable').toHaveCount(0)
  await expectNoSeriousAxe(page, testInfo, 'd9-error-close')
  failing = false
  await alert.getByRole('button', { name: 'Retry' }).click()
  await expect(page.getByTestId('close-control-CC1-name')).toBeVisible()
})

test('d9 empty states: an action no row has, and a finding status nobody holds, say so in words', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, D9_USERS.fd, auditRoute('log', entity))
  await field(page, 'Action', false).fill('period_close.attempted')
  await page.getByRole('button', { name: 'Apply filters', exact: true }).click()
  await expect(page.getByText('No audit rows match', { exact: true })).toBeVisible()
  await expectNoOverflow(page, 'empty audit log')
  await expectNoSeriousAxe(page, testInfo, 'd9-empty-audit-log')
  await visit(page, D9_USERS.auditor, auditRoute('findings', entity))
  await page.getByLabel('Status').selectOption('closed')
  await expect(page.getByText('No findings match', { exact: true })).toBeVisible()
  await expectNoOverflow(page, 'empty findings')
  await expectNoSeriousAxe(page, testInfo, 'd9-empty-findings')
})

// ---- Restricted and read-only roles ------------------------------------------------------------------------------------------------------

const SECTIONS = ['close', 'controls', 'log', 'findings', 'compliance', 'access'] as const
for (const [user, label] of [
  [D9_USERS.pm, 'project manager'],
  [D9_USERS.apOfficer, 'AP officer'],
] as const) {
  for (const section of SECTIONS) {
    test(`d9 restricted: ${section} for the ${label} shows the restricted state and no data`, async ({ page }, testInfo) => {
      await findIds(baseUrlOf(testInfo))
      await visitRestricted(page, user, auditRoute(section, entity))
      const restricted = page.getByTestId('restricted-state').first()
      await expect(restricted).toBeVisible()
      await expect(restricted).toContainText('is restricted')
      await expect(page.locator('[data-testid^="close-control-"], [data-testid="controls-register"], [data-testid="trail-rows"], [data-testid="findings-list"], [data-testid="role-matrix"]')).toHaveCount(0)
      await expect(page.getByRole('button', { name: /^(Attempt close|Raise|Complete|Create|Verify)/ })).toHaveCount(0)
      await expectNoOverflow(page, `restricted ${section} ${label}`)
      await expectNoSeriousAxe(page, testInfo, `d9-restricted-${section}-${label.replaceAll(' ', '-')}`)
    })
  }
}

test('d9 restricted: Backups for the project manager shows the restricted state', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visitRestricted(page, D9_USERS.pm, '/admin/backups')
  await expect(page.getByTestId('restricted-state').first()).toContainText('is restricted')
  await expect(page.getByRole('button', { name: /Create a backup|Verify/ })).toHaveCount(0)
  await expectNoSeriousAxe(page, testInfo, 'd9-restricted-backups')
})

test('d9 read-only: the auditor, the finance manager and the system administrator see the close checklist but are offered no Attempt close, and the server refuses it', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  for (const [user, read] of [
    [D9_USERS.auditor, true],
    [D9_USERS.fm, true],
    [D9_USERS.sysAdmin, false],
  ] as const) {
    if (read) await visit(page, user, auditRoute('close', entity, `period=${ids.octoberId}`))
    else await visitRestricted(page, user, auditRoute('close', entity, `period=${ids.octoberId}`))
    if (read) {
      await expect(page.getByTestId('close-control-CC1-name'), `${user} reads the checklist`).toBeVisible()
      await expect(page.getByTestId('close-no-action')).toContainText('periods.close')
    } else await expect(page.getByTestId('restricted-state').first(), `${user} holds no controls.read`).toBeVisible()
    await expect(page.getByRole('button', { name: 'Attempt close', exact: true }), `${user}: no Attempt close`).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Reopen period', exact: true }), `${user}: no Reopen`).toHaveCount(0)
    expect(await forcePost(page, '/period-close/attempts', { company_id: ids.companyId, period_id: ids.octoberId }), `${user} attempting the close`).toEqual({ status: 403, code: 'forbidden' })
    await expectNoSeriousAxe(page, testInfo, `d9-readonly-close-${user.replace('.', '-')}`)
  }
  // Nothing changed: still no attempt.
  const { api } = await sessionOf(baseUrlOf(testInfo), richard, entity)
  try {
    expect((await closePageOf(api, ids.companyId, ids.octoberId)).attempts, 'the refused attempts stored nothing').toEqual([])
  } finally {
    await api.dispose()
  }
})

test('d9 read-only: the auditor may record a test only of the access review and has no Complete button; the controller has no backup button', async ({ page }, testInfo) => {
  await findIds(baseUrlOf(testInfo))
  await visit(page, D9_USERS.auditor, auditRoute('controls', entity))
  const links = page.getByRole('link', { name: /^Record a test of / })
  await expect(links, 'the auditor may test the access review only').toHaveCount(1)
  await expect(links.first()).toHaveAccessibleName(/KC1/)
  await visit(page, D9_USERS.auditor, auditRoute('compliance', entity))
  await expect(page.getByRole('button', { name: /^Complete / }), 'the auditor completes no obligation').toHaveCount(0)
  await visit(page, richard, '/admin/backups')
  await expect(page.getByRole('button', { name: 'Create a backup', exact: true }), 'the controller reads the backup history only').toHaveCount(0)
  await expect(page.getByText('You can read the backup history')).toBeVisible()
  await expectNoSeriousAxe(page, testInfo, 'd9-readonly-backups-controller')
  expect(await forcePost(page, '/backups'), 'the controller creating a backup').toEqual({ status: 403, code: 'forbidden' })
})

// ---- Keyboard ----------------------------------------------------------------------------------------------------------------------------

test('d9 keyboard: Attempt close is reached with Tab, opens a confirmation that names the period with Enter, and Escape cancels without attempting', async ({ page }, testInfo) => {
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, richard, auditRoute('close', entity, `period=${ids.octoberId}`))
  const button = page.getByRole('button', { name: 'Attempt close', exact: true })
  await tabTo(page, button, 200)
  await expectVisibleFocus(button, 'Attempt close')
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: `Attempt to close ${ids.octoberName} for ${entity}?` })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('The close posts no journal')
  await expectNoSeriousAxe(page, testInfo, 'd9-keyboard-close-dialog')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(button, 'focus returns to the button that opened the dialog').toBeFocused()
  await expect(page.getByTestId('close-no-attempts'), 'Escape attempted nothing').toBeVisible()
  const { api } = await sessionOf(baseUrlOf(testInfo), richard, entity)
  try {
    expect((await closePageOf(api, ids.companyId, ids.octoberId)).attempts).toEqual([])
  } finally {
    await api.dispose()
  }
})

test('d9 phone: the control rows are cards and the Attempt close button is reachable and large enough to touch', async ({ page }, testInfo) => {
  test.skip(!isMobile(testInfo), 'phone width only')
  const ids = await findIds(baseUrlOf(testInfo))
  await visit(page, richard, auditRoute('close', entity, `period=${ids.octoberId}`))
  await expect(page.locator('[data-testid^="close-control-"][data-testid$="-name"]')).toHaveCount(controls.length)
  const button = page.getByRole('button', { name: 'Attempt close', exact: true })
  await expectTouchHeight(button, 'Attempt close')
  await expect(button).toBeInViewport()
  await visit(page, richard, auditRoute('controls', entity))
  expect(await page.locator('[data-testid="list-card"]').count(), 'the register is a list of cards below 768 px').toBeGreaterThan(controls.length)
  await expect(page.locator('table')).toHaveCount(0)
})

// ---- One-time actions (desktop-1920 only; no ledger row, never MCUK October) ----------------------------------------------------------------

test('d9 manual control test on November: recorded by the finance manager with evidence, submitted, signed off by a different user; the tester cannot sign off', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', onceNote)
  test.setTimeout(300_000)
  const ids = await findIds(baseUrlOf(testInfo))
  const control = 'KC3'
  await visit(page, D9_USERS.fm, auditRoute('controls', entity))
  await page.getByRole('link', { name: /^Record a test of KC3/ }).click()
  await expect(page.getByRole('heading', { level: 1, name: `Record a test of ${control}` })).toBeVisible()
  await field(page, 'Period').selectOption(String(ids.novemberId))
  await field(page, 'Sample tested').fill('Ten manual journals posted in the period, chosen by size from the journal list.')
  await field(page, 'Steps performed').fill('Opened each journal, compared its lines with the support held, and checked preparer and approver were different people.')
  await page.getByRole('radio', { name: 'Effective' }).check()
  await page.getByRole('button', { name: 'Save draft test', exact: true }).click()
  await expect(page).toHaveURL(/\/audit\/controls\/tests\/\d+/)
  const testId = Number(/\/tests\/(\d+)/.exec(page.url())?.[1])
  await expect(page.getByTestId('test-status')).toHaveText('Draft')
  await expect(page.getByText('A test cannot be submitted for sign-off without at least one piece of evidence.')).toBeVisible()
  await field(page, 'Description').fill('Journal review sheet for the sample, with the reviewer notes.')
  await page.getByLabel(/^Evidence file/).setInputFiles(textEvidence('manual-journal-review.txt', `Sample review for ${ids.novemberName}: all ten journals agreed to support.\n`))
  await expect(page.getByTestId('evidence-file-ok')).toContainText('accepted as text/plain')
  await page.getByRole('button', { name: 'Add evidence', exact: true }).click()
  await expect(page.getByTestId('test-evidence')).toContainText('SHA-256')
  await evidenceShot(page, 'd9-control-test-evidence')
  await decide(page, 'Submit for sign-off', 'Submit this test for sign-off?', 'Submit for sign-off')
  await expect(page.getByTestId('test-status')).toHaveText('Submitted for sign-off')
  // The tester holds no sign-off right and the server refuses; a user with the right signs off.
  await expect(page.getByRole('button', { name: 'Sign off', exact: true })).toHaveCount(0)
  expect(await forcePost(page, `/control-tests/${testId}/signoff`, { comment: null }), 'the tester signing off').toMatchObject({ status: 403 })
  await visit(page, richard, auditRoute(`controls/tests/${testId}`, entity))
  await decide(page, 'Sign off', 'Sign off this test?', 'Sign off')
  await expect(page.getByTestId('test-status')).toHaveText('Signed off')
  await expect(page.getByTestId('test-signoffs')).toContainText('Signed off by Richard Ashworth')
  await expectNoSeriousAxe(page, testInfo, 'd9-control-test-signed-off')
  await evidenceShot(page, 'd9-control-test-signed-off')
  const { api, companyId } = await sessionOf(baseUrlOf(testInfo), richard, entity)
  try {
    const detail = await api.get<{ period_id: number; period_name: string; status: string; tested_by: { id: number }; signoffs: { signed_by: { id: number }; decision: string }[] }>(`/control-tests/${testId}`)
    expect(detail.period_id, 'the test is on the November period').toBe(ids.novemberId)
    expect(detail.period_id).not.toBe(ids.octoberId)
    expect(detail.status).toBe('signed_off')
    expect(detail.signoffs).toHaveLength(1)
    expect(detail.signoffs[0]?.signed_by.id, 'signed off by a different user than the tester').not.toBe(detail.tested_by.id)
    expect(detail.signoffs[0]?.decision).toBe('accepted')
    expect((await closePageOf(api, companyId, ids.octoberId)).attempts, 'October is untouched').toEqual([])
  } finally {
    await api.dispose()
  }
})

test('d9 finding with an action and evidence: raised by the auditor against a control, the owner adds an action and attaches evidence with its hash; it stays open', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', onceNote)
  test.setTimeout(300_000)
  const ids = await findIds(baseUrlOf(testInfo))
  const { api } = await sessionOf(baseUrlOf(testInfo), D9_USERS.auditorTwo, entity)
  const made = { findingId: 0, reference: '', ownerId: 0 }
  try {
    const people = (await api.get<{ items: { user_id: number; username: string }[] }>(`/access/users?company_id=${ids.companyId}`)).items
    made.ownerId = people.find((person) => person.username === D9_USERS.fm)?.user_id ?? 0
    expect(made.ownerId).toBeGreaterThan(0)
    await visit(page, D9_USERS.auditorTwo, auditRoute('findings', entity, `raise=1&control_id=${ids.controlIds.KC2}`))
    await field(page, 'Title').fill('Supplier bank-detail change verification is not evidenced for every change')
    await field(page, 'Severity').selectOption('medium')
    await field(page, 'Description').fill('A sample of supplier bank-detail changes showed no record of the second-person verification.')
    await field(page, 'Recommendation').fill('Record the verifier and the date on every change, and keep the call-back evidence.')
    await setOwner(field(page, 'Owner'), made.ownerId)
    await expect(field(page, 'Linked control', false)).toHaveValue(String(ids.controlIds.KC2))
    await page.getByRole('button', { name: 'Raise the finding', exact: true }).click()
    await expect(page).toHaveURL(/[?&]finding=\d+/)
    made.findingId = Number(new URL(page.url()).searchParams.get('finding'))
    made.reference = (await api.get<{ reference: string }>(`/audit-findings/${made.findingId}`)).reference
    await expect(page.getByTestId(`finding-${made.reference}-status`)).toHaveText('Open')
  } finally {
    await api.dispose()
  }
  await visit(page, D9_USERS.fm, auditRoute('findings', entity, `finding=${made.findingId}`))
  await field(page, 'Action').fill('Add the verifier and the date to the supplier change form and retrain the team.')
  await setOwner(field(page, 'Action owner'), made.ownerId)
  await field(page, 'Due date').fill(addDaysIso(yaml.inputs.period.end, 45))
  await page.getByRole('button', { name: 'Add the action', exact: true }).click()
  await expect(page.getByTestId('finding-actions')).toBeVisible()
  const evidence = textEvidence('supplier-change-form-template.txt', 'Supplier bank-detail change form: verifier name, verifier date, call-back number.\n')
  await page.getByLabel(/^Evidence file/).last().setInputFiles(evidence)
  await expect(page.getByTestId('evidence-file-ok')).toContainText('accepted as text/plain')
  await page.getByRole('button', { name: 'Add evidence', exact: true }).click()
  const list = page.getByTestId('finding-evidence')
  await expect(list).toContainText(`Download ${evidence.name}`)
  await expect(list).toContainText(createHash('sha256').update(evidence.buffer).digest('hex'))
  await expect(page.getByTestId(`finding-${made.reference}-status`), 'adding an action and evidence does not move the finding on').toHaveText('Open')
  await expectNoSeriousAxe(page, testInfo, 'd9-finding-action-evidence')
  await evidenceShot(page, 'd9-finding-action-evidence')
  // The auditor of the finding cannot add the action (only the owner does).
  await apiLogin(page, D9_USERS.auditorTwo)
  expect(await forcePost(page, `/audit-findings/${made.findingId}/actions`, { description: 'An auditor adding the owner\'s action', owner_user_id: made.ownerId, due_date: addDaysIso(yaml.inputs.period.end, 45) }), 'the auditor adding an action').toMatchObject({ status: 403 })
})

test('d9 compliance completion: an owner completes one filing with a reference, the status reads Completed and the reference is shown', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', onceNote)
  test.setTimeout(240_000)
  const ids = await findIds(baseUrlOf(testInfo))
  const { api } = await sessionOf(baseUrlOf(testInfo), D9_USERS.hr, entity)
  try {
    const items = (await api.get<{ items: { id: number; obligation_code: string; name: string; period_label: string; status: string; allowed_actions: string[] }[] }>(`/compliance-calendar?company_id=${ids.companyId}`)).items
    const item = items.find((candidate) => candidate.allowed_actions.includes('complete') && candidate.status !== 'completed')
    if (!item) throw new Error('The HR and payroll officer has no obligation to complete')
    await visit(page, D9_USERS.hr, auditRoute('compliance', entity))
    await page.getByRole('button', { name: `Complete ${item.name} for ${item.period_label}`, exact: true }).click()
    const dialog = page.getByRole('dialog', { name: `Complete ${item.name}, ${item.period_label}?` })
    await expect(dialog).toBeVisible()
    await expect(dialog).toContainText('it does not file anything for you')
    await field(dialog, 'Reference', false).fill('SYNTHETIC-RECEIPT-0001')
    await dialog.getByRole('button', { name: 'Mark as completed', exact: true }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    const status = page.getByTestId(`compliance-${item.obligation_code}-${item.period_label}-status`)
    await expect(status).toContainText('Completed')
    await expect(page.getByText('Reference SYNTHETIC-RECEIPT-0001')).toBeVisible()
    await expectNoSeriousAxe(page, testInfo, 'd9-compliance-completed')
    await evidenceShot(page, 'd9-compliance-completed')
    const after = (await api.get<{ items: { id: number; status: string; reference: string | null; completed_by: { id: number } | null }[] }>(`/compliance-calendar?company_id=${ids.companyId}`)).items.find((candidate) => candidate.id === item.id)
    expect(after?.status).toBe('completed')
    expect(after?.reference).toBe('SYNTHETIC-RECEIPT-0001')
    expect(after?.completed_by, 'who completed it is recorded').toBeTruthy()
  } finally {
    await api.dispose()
  }
})

test('d9 backups: a backup is created and says "Not yet verified", becomes recoverable only after a verified restore, and a corrupted file fails verification', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', onceNote)
  test.setTimeout(300_000)
  const ids = await findIds(baseUrlOf(testInfo))
  const backupDir = path.join(runDir(), 'backups')
  await visit(page, D9_USERS.sysAdmin, '/admin/backups')
  const known = new Set<number>()
  const { api } = await sessionOf(baseUrlOf(testInfo), D9_USERS.sysAdmin, entity)
  try {
    for (const backup of (await api.get<{ items: { id: number }[] }>('/backups')).items) known.add(backup.id)
    const create = async (): Promise<{ id: number; file_name: string; sha256: string; size_bytes: number }> => {
      await page.getByRole('button', { name: 'Create a backup', exact: true }).click()
      await expect(page.getByRole('dialog', { name: 'Create a backup now?' })).toBeVisible()
      await page.getByRole('dialog').getByRole('button', { name: 'Create the backup', exact: true }).click()
      await expect(page.getByRole('dialog')).toHaveCount(0)
      const list = (await api.get<{ items: { id: number; file_name: string; sha256: string; size_bytes: number }[] }>('/backups')).items
      const made = list.find((backup) => !known.has(backup.id))
      if (!made) throw new Error('The backup was not listed')
      known.add(made.id)
      return made
    }
    // 1. A good backup: not recoverable until verified.
    const good = await create()
    await expect(page.locator('#main').getByRole('status').filter({ hasText: 'is not yet verified, so it is not recoverable yet' })).toBeVisible()
    await expect(page.getByTestId(`backup-${good.id}-verify-status`)).toHaveText('Not yet verified')
    await expect(page.getByTestId(`backup-${good.id}-verify-status`), 'never called recoverable before a verified restore').not.toContainText('Recoverable')
    const file = path.join(backupDir, good.file_name)
    expect(existsSync(file), 'the backup file is in the run\'s own backup folder (NSIMBE_BACKUP_DIR)').toBe(true)
    expect(createHash('sha256').update(readFileSync(file)).digest('hex'), 'the recorded SHA-256 is the file\'s').toBe(good.sha256)
    await evidenceShot(page, 'd9-backup-not-verified')
    await page.getByRole('button', { name: `Verify ${good.file_name}`, exact: true }).click()
    await expect(page.getByRole('dialog', { name: `Verify ${good.file_name}?` })).toBeVisible()
    await page.getByRole('dialog').getByRole('button', { name: 'Restore and verify', exact: true }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.getByTestId(`backup-${good.id}-verify-status`)).toContainText(/Recoverable/)
    await expect(page.locator('#main').getByRole('status').filter({ hasText: 'was restored into a temporary database and verified' })).toBeVisible()
    const verified = await api.get<{ recoverable: boolean; verify_status: string; verified_at: string | null }>('/backups').then((result) => (result as unknown as { items: { id: number; recoverable: boolean; verify_status: string; verified_at: string | null }[] }).items.find((backup) => backup.id === good.id))
    expect(verified?.recoverable).toBe(true)
    expect(verified?.verify_status).toBe('verified')
    expect(verified?.verified_at).toBeTruthy()
    await expectNoSeriousAxe(page, testInfo, 'd9-backup-verified')
    await evidenceShot(page, 'd9-backup-verified')
    // 2. A corrupted backup fails verification and is never called recoverable.
    const bad = await create()
    writeFileSync(path.join(backupDir, bad.file_name), 'this file is not a database')
    await page.getByRole('button', { name: `Verify ${bad.file_name}`, exact: true }).click()
    await page.getByRole('dialog').getByRole('button', { name: 'Restore and verify', exact: true }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.getByTestId(`backup-${bad.id}-verify-status`)).toContainText('Verification failed, not recoverable')
    await expect(page.getByTestId(`backup-${bad.id}-verify-detail`)).toBeVisible()
    await expect(page.getByTestId(`backup-${bad.id}-verify-status`)).not.toContainText(/^Recoverable/)
    await expect(page.locator('#main').getByRole('status', { name: '' }).or(page.locator('#main').getByRole('alert')).filter({ hasText: 'did not succeed' }).first()).toBeVisible()
    await evidenceShot(page, 'd9-backup-failed')
    expect(ids.companyId).toBeGreaterThan(0)
  } finally {
    await api.dispose()
  }
})

void settled
void expectMeasuredApi
