import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, type Locator, type Page, type TestInfo } from '@playwright/test'
import { runDir } from './paths'

/** Seeded synthetic identities (backend/app/demo_data/people.py). Names only; the password is per run. */
export const USERS = {
  groupFd: 'nicholas.ashdown', // Group Finance Director, group scope
  mcukFd: 'alison.crowther', // Finance Director, MCUK only
  projectManager: 'michael.brennan', // Project Manager, MCUK: no users.read / roles.read
} as const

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
