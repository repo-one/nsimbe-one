import { mkdirSync } from 'node:fs'
import path from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { SCREENSHOT_DIR } from './support/paths'
import { USERS, apiGet, apiLogin, settled, type ApiCompany } from './support/helpers'

interface View {
  name: string
  heading: string
  signedIn?: boolean
  route: (firstCode: string) => string
}

const VIEWS: View[] = [
  { name: 'finance-home-entity', heading: 'Finance Home', route: (code) => `/?entity=${code}` },
  { name: 'finance-home-group', heading: 'Finance Home', route: () => '/?entity=GROUP' },
  { name: 'users', heading: 'Users', route: () => '/admin/users?entity=GROUP' },
]

/** Pages checked for sideways scrolling: the screenshot views plus the other Day 1 screens. */
const OVERFLOW_VIEWS: View[] = [
  ...VIEWS,
  { name: 'roles', heading: 'Roles', route: () => '/admin/roles?entity=GROUP' },
  { name: 'organisation', heading: 'Organisation', route: (code) => `/admin/organisation?entity=${code}` },
  { name: 'calendar', heading: 'Calendar and currencies', route: (code) => `/admin/calendar?entity=${code}` },
  { name: 'login', heading: 'Sign in to Nsimbe One', signedIn: false, route: () => '/login' },
]

async function open(page: Page, view: View): Promise<void> {
  let firstCode = 'GROUP'
  if (view.signedIn !== false) {
    await apiLogin(page, USERS.groupFd)
    const companies = await apiGet<ApiCompany[]>(page, '/companies')
    firstCode = companies[0]?.code ?? 'GROUP'
  }
  await page.goto(view.route(firstCode))
  await expect(page.getByRole('heading', { level: 1, name: view.heading })).toBeVisible()
  await settled(page)
  await page.evaluate(() => document.fonts.ready)
}

for (const view of OVERFLOW_VIEWS) {
  test(`no horizontal page overflow: ${view.name}`, async ({ page }) => {
    await open(page, view)
    const { scrollWidth, innerWidth } = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }))
    expect(scrollWidth, `scrollWidth ${scrollWidth} must not exceed innerWidth ${innerWidth}`).toBeLessThanOrEqual(innerWidth)
  })
}

for (const view of VIEWS) {
  test(`screenshot: ${view.name}`, async ({ page }, testInfo) => {
    await open(page, view)
    mkdirSync(SCREENSHOT_DIR, { recursive: true })
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, `${view.name}-${testInfo.project.name}.png`),
      animations: 'disabled',
      caret: 'hide',
    })
  })
}
