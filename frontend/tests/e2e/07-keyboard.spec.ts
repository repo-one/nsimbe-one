import { expect, test, type Locator, type Page } from '@playwright/test'
import { USERS, apiLogin, isMobile, settled } from './support/helpers'

async function tabTo(page: Page, target: Locator, limit = 60): Promise<void> {
  for (let press = 0; press < limit; press += 1) {
    await page.keyboard.press('Tab')
    if (await target.evaluate((element) => element === document.activeElement)) return
  }
  throw new Error(`Tab did not reach the target within ${limit} presses`)
}

/** Keyboard focus must be drawn: an outline of at least 2px, or a box shadow. */
async function expectVisibleFocus(target: Locator, label: string): Promise<void> {
  const style = await target.evaluate((element) => {
    const computed = getComputedStyle(element)
    return { outlineStyle: computed.outlineStyle, outlineWidth: computed.outlineWidth, boxShadow: computed.boxShadow }
  })
  const outline = style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) >= 2
  const shadow = style.boxShadow !== 'none'
  expect(outline || shadow, `${label} shows a focus indicator (${JSON.stringify(style)})`).toBe(true)
}

test.beforeEach(async ({ page }) => {
  await apiLogin(page, USERS.groupFd)
  await page.goto('/?entity=GROUP')
  await settled(page)
})

test('the skip link is first, shows when focused and moves focus to the main content', async ({ page }) => {
  await page.keyboard.press('Tab')
  const skip = page.getByRole('link', { name: 'Skip to main content' })
  await expect(skip).toBeFocused()
  await expect(skip).toBeVisible()
  await expectVisibleFocus(skip, 'skip link')
  await page.keyboard.press('Enter')
  await expect(page.locator('#main')).toBeFocused()
})

test('Tab reaches the entity selector and the navigation, each with visible focus', async ({ page }, testInfo) => {
  const selector = page.locator('header').getByLabel('Entity')
  await tabTo(page, selector)
  await expectVisibleFocus(selector, 'entity selector')

  // Start again from the top of the page.
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur())
  if (isMobile(testInfo)) {
    const menu = page.getByRole('button', { name: 'Menu' })
    await tabTo(page, menu)
    await expectVisibleFocus(menu, 'Menu button')
  } else {
    const nav = page.getByRole('navigation', { name: 'Main navigation' })
    for (const name of ['Finance Home', 'Administration']) {
      const link = nav.getByRole('link', { name, exact: true })
      await tabTo(page, link)
      await expectVisibleFocus(link, `${name} link`)
    }
  }
})

test('the mobile drawer traps focus, Escape closes it and focus returns to the menu button', async ({ page }, testInfo) => {
  test.skip(!isMobile(testInfo), 'The drawer exists below 768px only')
  const menu = page.getByRole('button', { name: 'Menu' })
  await menu.focus()
  await page.keyboard.press('Enter')

  const dialog = page.getByRole('dialog', { name: 'Main navigation' })
  await expect(dialog).toBeVisible()
  const close = dialog.getByRole('button', { name: 'Close menu' })
  await expect(close).toBeFocused()

  const focusable = await dialog.locator('a[href], button:not([disabled])').count()
  for (let press = 0; press < focusable + 3; press += 1) {
    await page.keyboard.press('Tab')
    const inside = await dialog.evaluate((element) => element.contains(document.activeElement))
    expect(inside, `Tab press ${press + 1} stays inside the drawer`).toBe(true)
  }
  await close.focus()
  await page.keyboard.press('Shift+Tab')
  expect(await dialog.evaluate((element) => element.contains(document.activeElement))).toBe(true)
  await expect(dialog.getByRole('button', { name: 'Sign out' })).toBeFocused()

  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(menu).toBeFocused()
})
