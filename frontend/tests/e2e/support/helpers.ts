import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { expect, type Locator, type Page, type TestInfo } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { SCREENSHOT_DIR, runDir } from './paths'

/** Seeded synthetic identities (backend/app/demo_data/people.py). Names only; the password is per run. */
export const USERS = {
  groupFd: 'nicholas.ashdown', // Group Finance Director, group scope
  mcukFd: 'alison.crowther', // Finance Director, MCUK only
  projectManager: 'michael.brennan', // Project Manager, MCUK: no users.read / roles.read
} as const

/** Day 2 demo users: the preparer and the approver/poster for MCUK (backend/app/demo_data/people.py). */
export const GL_USERS = {
  preparer: 'hannah.doyle', // Project Accountant, MCUK
  approver: 'richard.ashworth', // Financial Controller, MCUK
} as const

/** The parts of the frozen Day 2 bar (scenario-day2-materials-journal.yaml) the journey reads. */
export interface BarLine {
  line: number
  account: string
  side: 'Dr' | 'Cr'
  txn_currency: string
  txn_amount_minor: number
  functional_amount_minor: number
  dimensions: { project?: string; grn?: string }
}
export interface BarJournal {
  id: string
  gl_date: string
  status: string
  description: string
  lines: BarLine[]
  totals: { dr_functional_minor: number; cr_functional_minor: number }
}
export interface Bar {
  entity: string
  functional_currency: string
  inputs: { journal: { type: string; project: string } }
  expected: {
    journals: BarJournal[]
    trial_balance: { account: string; dr_minor: number; cr_minor: number }[]
    figures: Record<string, number | string>
  }
}

/** The bar as converted from YAML to JSON by global setup (PyYAML in backend\.venv). Nothing here is a literal. */
export function loadBar(): Bar {
  return JSON.parse(readFileSync(path.join(runDir(), 'bar.json'), 'utf8')) as Bar
}

/** Integer minor units (2 dp) -> "£100,000.00", by string arithmetic only (no float in the money path). */
export function money(minor: number, symbol = '£'): string {
  const digits = String(Math.abs(minor)).padStart(3, '0')
  const whole = digits.slice(0, -2).replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${minor < 0 ? '-' : ''}${symbol}${whole}.${digits.slice(-2)}`
}

export function demoPassword(): string {
  const value = process.env.NSIMBE_E2E_PASSWORD
  if (!value) throw new Error('NSIMBE_E2E_PASSWORD is not set; run through playwright.config.ts')
  return value
}

export function runMeta(): { demoDate: string; seedVersion: string } {
  return JSON.parse(readFileSync(path.join(runDir(), 'meta.json'), 'utf8')) as { demoDate: string; seedVersion: string }
}

/** Minimal shapes of the API responses these journeys read. */
export interface ApiCurrency { code: string; name: string }
export interface ApiPeriod { id: number; fiscal_year: number; period_number: number; name: string; status: string }
export interface ApiCompany {
  id: number
  code: string
  legal_name: string
  short_name: string
  fiscal_year_start_month: number
  functional_currency: ApiCurrency
  current_period: ApiPeriod | null
}
export interface ApiCostCentre { id: number; code: string }
export interface ApiDepartment { id: number; code: string; cost_centres: { id: number; company_id: number }[] }
export interface ApiUser {
  id: number
  username: string
  full_name: string
  email: string
  job_title: string
  department: { name: string }
}
export interface ApiRole { code: string; name: string; user_count: number }
export interface ApiMe {
  user: { username: string; full_name: string }
  permissions: string[]
  has_group_scope: boolean
  accessible_company_ids: number[]
}

const API = '/api/v1'

/** Signs in through the API (the cookie lands in the page's browser context). */
export async function apiLogin(page: Page, username: string, password = demoPassword()): Promise<void> {
  const response = await page.request.post(`${API}/auth/login`, { data: { username, password } })
  expect(response.status(), `login as ${username}`).toBe(200)
}

/** GET as the signed-in user; the expected values in every journey come from here, never from constants. */
export async function apiGet<T>(page: Page, route: string): Promise<T> {
  const response = await page.request.get(`${API}${route}`)
  expect(response.status(), `GET ${route}`).toBe(200)
  return (await response.json()) as T
}

export function isMobile(testInfo: TestInfo): boolean {
  return (testInfo.project.use.viewport?.width ?? 1920) < 768
}

/** Signs in through the login form. */
export async function uiLogin(page: Page, username: string, password = demoPassword(), next?: string): Promise<void> {
  await page.goto(next ? `/login?next=${encodeURIComponent(next)}` : '/login')
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

/** Everything has finished loading: no skeleton, no pending request. */
export async function settled(page: Page): Promise<void> {
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0)
  await page.waitForLoadState('networkidle')
}

/**
 * The main navigation. On narrow screens it lives in the drawer, which this opens;
 * `close` is a no-op on wide screens.
 */
export async function openNavigation(page: Page): Promise<Locator> {
  const menu = page.getByRole('button', { name: 'Menu' })
  if (await menu.isVisible()) {
    await menu.click()
    return page.getByRole('dialog', { name: 'Main navigation' })
  }
  return page.getByRole('navigation', { name: 'Main navigation' })
}

export async function goToNavLink(page: Page, name: string): Promise<void> {
  const nav = await openNavigation(page)
  await nav.getByRole('link', { name, exact: true }).click()
}

export async function signOut(page: Page): Promise<void> {
  const menu = page.getByRole('button', { name: 'Menu' })
  if (await menu.isVisible()) {
    await menu.click()
    await page.getByRole('dialog', { name: 'Main navigation' }).getByRole('button', { name: 'Sign out' }).click()
  } else {
    await page.getByRole('button', { name: 'Sign out' }).click()
  }
}

/** Entity selector in the page header. */
export function entitySelector(page: Page): Locator {
  return page.locator('header').getByLabel('Entity')
}

export function entityParam(page: Page): string | null {
  return new URL(page.url()).searchParams.get('entity')
}

const BLOCKING_IMPACTS = new Set(['serious', 'critical'])

/**
 * Runs axe on the current page state, writes the scan to the run's axe folder (merged into
 * docs/test-evidence/day-NN/axe-results.json at the end of the run) and fails on any serious or critical violation.
 */
export async function expectNoSeriousAxe(page: Page, testInfo: TestInfo, name: string): Promise<void> {
  const results = await new AxeBuilder({ page }).analyze()
  const blocking = results.violations.filter((violation) => BLOCKING_IMPACTS.has(violation.impact ?? ''))
  const other = results.violations.filter((violation) => !BLOCKING_IMPACTS.has(violation.impact ?? ''))
  const summarise = (violation: (typeof results.violations)[number]) => ({
    id: violation.id,
    impact: violation.impact ?? null,
    help: violation.help,
    node_count: violation.nodes.length,
    targets: violation.nodes.slice(0, 5).map((node) => node.target),
  })
  const directory = path.join(runDir(), 'axe')
  mkdirSync(directory, { recursive: true })
  writeFileSync(
    path.join(directory, `${testInfo.project.name}__${name}.json`),
    JSON.stringify({
      project: testInfo.project.name,
      viewport: testInfo.project.use.viewport,
      page: name,
      rules_passed: results.passes.length,
      blocking_violations: blocking.map(summarise),
      other_violations: other.map(summarise),
    }),
  )
  if (other.length > 0) {
    testInfo.annotations.push({ type: 'axe-other', description: other.map((violation) => `${violation.id} (${violation.impact})`).join(', ') })
  }
  expect(blocking.map(summarise), `serious or critical axe violations on ${name}`).toEqual([])
}

/** Evidence screenshot of the current state into docs/test-evidence/day-NN/screenshots/. */
export async function evidenceShot(page: Page, name: string): Promise<void> {
  mkdirSync(SCREENSHOT_DIR, { recursive: true })
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${name}.png`), animations: 'disabled', caret: 'hide' })
}
