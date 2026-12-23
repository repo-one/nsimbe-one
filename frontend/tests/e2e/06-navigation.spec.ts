import { expect, test } from '@playwright/test'
import { USERS, apiLogin, openNavigation, settled } from './support/helpers'

test('the 12 not-built destinations are not links and say "Not built yet"', async ({ page }) => {
  await apiLogin(page, USERS.groupFd)
  await page.goto('/?entity=GROUP')
  await settled(page)
  const nav = await openNavigation(page)

  const disabled = nav.locator('[aria-disabled="true"]')
  await expect(disabled).toHaveCount(12)
  for (const item of await disabled.all()) {
    await expect(item).toContainText('Not built yet')
    const inert = await item.evaluate(
      (element) => !element.closest('a') && !element.hasAttribute('href') && !element.hasAttribute('tabindex'),
    )
    expect(inert, `"${(await item.innerText()).split('\n')[0]}" is not focusable or linked`).toBe(true)
  }

  // Only the two live destinations are links.
  await expect(nav.getByRole('link')).toHaveCount(2)
  await expect(nav.getByRole('link', { name: 'Finance Home', exact: true })).toBeVisible()
  await expect(nav.getByRole('link', { name: 'Administration', exact: true })).toBeVisible()

  // Clicking a not-built item goes nowhere.
  const before = page.url()
  await disabled.first().click({ force: true })
  expect(page.url()).toBe(before)
})
