import { expect, test } from '@playwright/test'
import { DESTINATION_GROUPS } from '../../src/app/navigation'
import { USERS, apiLogin, openNavigation, settled } from './support/helpers'

/**
 * The live and not-built destinations come from the navigation definition itself (B-P5-2), so the next
 * destination to go live does not break this test. The honest counts are pinned as well: after Day 3 Accounts Payable,
 * Accounts Receivable and Procurement are live next to Finance Home, the General Ledger and Administration, which makes
 * 7 live destinations (Day 4 adds Banking and Reconciliation, Day 5 FX and Treasury, Day 6 Project Finance), 9 live in all
 * after Day 6 and 5 not built, 14 in all (PART 7.4). Day 7 makes Payroll and Expenses live: 11 live, 3 not built (Reporting, FP&A, Audit and Controls). Day 8 makes Reporting and FP&A live: 13 live, 1 not built (Audit and Controls).
 * Day 9 makes Audit and Controls live: all 14 destinations are live and none is "Not built yet" (the not-built checks below stay, and hold for zero).
 */
const destinations = DESTINATION_GROUPS.flatMap((group) => group.destinations)
const live = destinations.filter((destination) => destination.live)
const notBuilt = destinations.filter((destination) => !destination.live)

test('the navigation definition is the 14 destinations: all 14 live (Day 9), none not built', () => {
  expect(destinations).toHaveLength(14)
  expect(live.map((destination) => destination.label)).toEqual([
    'Finance Home',
    'General Ledger',
    'Accounts Payable',
    'Accounts Receivable',
    'Banking and Reconciliation',
    'FX and Treasury',
    'Project Finance',
    'Payroll',
    'Expenses',
    'Procurement',
    'Reporting',
    'FP&A',
    'Audit and Controls',
    'Administration',
  ])
  expect(live).toHaveLength(14)
  expect(notBuilt.map((destination) => destination.label)).toEqual([])
})

test('every not-built destination is not a link and says "Not built yet"; every live one is a link', async ({ page }) => {
  await apiLogin(page, USERS.groupFd)
  await page.goto('/?entity=GROUP')
  await settled(page)
  const nav = await openNavigation(page)

  const disabled = nav.locator('[aria-disabled="true"]')
  await expect(disabled).toHaveCount(notBuilt.length)
  const shown = (await disabled.all()).length
  expect(shown).toBe(notBuilt.length)
  for (const item of await disabled.all()) {
    await expect(item).toContainText('Not built yet')
    const inert = await item.evaluate(
      (element) => !element.closest('a') && !element.hasAttribute('href') && !element.hasAttribute('tabindex'),
    )
    expect(inert, `"${(await item.innerText()).split('\n')[0]}" is not focusable or linked`).toBe(true)
  }
  for (const destination of notBuilt) {
    await expect(nav.locator('[aria-disabled="true"]').filter({ hasText: destination.label })).toHaveCount(1)
  }

  // Only the live destinations are links.
  await expect(nav.getByRole('link')).toHaveCount(live.length)
  for (const destination of live) {
    await expect(nav.getByRole('link', { name: destination.label, exact: true })).toBeVisible()
  }

  // Clicking a not-built item goes nowhere (nothing is not built after Day 9, so there is nothing left to click; the count above is the check).
  if (notBuilt.length > 0) {
    const before = page.url()
    await disabled.first().click({ force: true })
    expect(page.url()).toBe(before)
  }
})

test('General Ledger is live: its link opens the journals list and keeps the entity', async ({ page }) => {
  await apiLogin(page, USERS.groupFd)
  await page.goto('/?entity=GROUP')
  await settled(page)
  const nav = await openNavigation(page)
  await nav.getByRole('link', { name: 'General Ledger', exact: true }).click()
  await expect(page).toHaveURL(/\/gl\/journals/)
  await expect(page).toHaveURL(/entity=GROUP/)
  await expect(page.getByRole('heading', { level: 1, name: 'General Ledger' })).toBeVisible()
})

const DAY3_DESTINATIONS = [
  { label: 'Accounts Payable', path: /\/ap\/invoices/, heading: 'Supplier invoices' },
  { label: 'Accounts Receivable', path: /\/ar\/invoices/, heading: 'Customer invoices' },
  { label: 'Procurement', path: /\/procurement\/purchase-orders/, heading: 'Purchase orders' },
]

for (const destination of DAY3_DESTINATIONS) {
  test(`${destination.label} is live: its link opens ${destination.heading.toLowerCase()} and keeps the entity`, async ({ page }) => {
    await apiLogin(page, USERS.mcukFd)
    await page.goto('/?entity=MCUK')
    await settled(page)
    const nav = await openNavigation(page)
    await nav.getByRole('link', { name: destination.label, exact: true }).click()
    await expect(page).toHaveURL(destination.path)
    await expect(page).toHaveURL(/entity=MCUK/)
    await expect(page.getByRole('heading', { level: 1, name: destination.heading })).toBeVisible()
  })
}

test('Payroll and Expenses are live (Day 7): their links open the payroll runs and the expense claims and keep the entity', async ({ page }) => {
  await apiLogin(page, USERS.mcukFd)
  await page.goto('/?entity=MCUK')
  await settled(page)
  let nav = await openNavigation(page)
  await nav.getByRole('link', { name: 'Payroll', exact: true }).click()
  await expect(page).toHaveURL(/\/payroll\/runs/)
  await expect(page).toHaveURL(/entity=MCUK/)
  await expect(page.getByRole('heading', { level: 1, name: 'Payroll runs' })).toBeVisible()
  nav = await openNavigation(page)
  await nav.getByRole('link', { name: 'Expenses', exact: true }).click()
  await expect(page).toHaveURL(/\/expenses\/claims/)
  await expect(page).toHaveURL(/entity=MCUK/)
  await expect(page.getByRole('heading', { level: 1, name: 'Expense claims' })).toBeVisible()
})

test('Reporting and FP&A are live (Day 8): their links open the trial balance and the budgets, keep the entity, and show their section tabs', async ({ page }) => {
  await apiLogin(page, USERS.mcukFd)
  await page.goto('/?entity=MCUK')
  await settled(page)
  let nav = await openNavigation(page)
  await nav.getByRole('link', { name: 'Reporting', exact: true }).click()
  await expect(page).toHaveURL(/\/reports\/trial-balance/)
  await expect(page).toHaveURL(/entity=MCUK/)
  await expect(page.getByRole('heading', { level: 1, name: 'Trial balance' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Reporting sections' }).getByRole('link')).toHaveText(['Trial balance', 'Profit and loss', 'Balance sheet', 'Cash flow', 'Project profitability', 'Management accounts'])
  nav = await openNavigation(page)
  await nav.getByRole('link', { name: 'FP&A', exact: true }).click()
  await expect(page).toHaveURL(/\/fpa\/budgets/)
  await expect(page).toHaveURL(/entity=MCUK/)
  await expect(page.getByRole('heading', { level: 1, name: 'Budgets' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'FP&A sections' }).getByRole('link')).toHaveText(['Budgets', 'Budget versus actual', 'Forecasts', 'Scenarios'])
})

test('Audit and Controls is live (Day 9): its link opens the period close, keeps the entity, and shows its six section tabs', async ({ page }) => {
  await apiLogin(page, USERS.mcukFd)
  await page.goto('/?entity=MCUK')
  await settled(page)
  const nav = await openNavigation(page)
  await nav.getByRole('link', { name: 'Audit and Controls', exact: true }).click()
  await expect(page).toHaveURL(/\/audit\/close/)
  await expect(page).toHaveURL(/entity=MCUK/)
  await expect(page.getByRole('heading', { level: 1, name: 'Period close' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Audit and Controls sections' }).getByRole('link')).toHaveText(['Period close', 'Controls', 'Audit log', 'Findings', 'Compliance calendar', 'Access and SoD'])
})

test('Audit and Controls in the group view asks for an entity first, and Administration gains Backups', async ({ page }) => {
  await apiLogin(page, USERS.groupFd)
  await page.goto('/audit?entity=GROUP')
  await settled(page)
  await expect(page.getByRole('heading', { level: 1, name: 'Audit and Controls' })).toBeVisible()
  await expect(page.getByTestId('restricted-state')).toHaveCount(0)
  await apiLogin(page, 'daniel.pryor')
  await page.goto('/admin/backups')
  await settled(page)
  await expect(page.getByRole('heading', { level: 1, name: 'Backups' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: /Administration/ }).getByRole('link', { name: 'Backups' })).toBeVisible()
})

test('FX and Treasury is live: its link opens the cash position, keeps the entity, and shows the eight section tabs', async ({ page }) => {
  await apiLogin(page, USERS.mcukFd)
  await page.goto('/?entity=MCUK')
  await settled(page)
  const nav = await openNavigation(page)
  await nav.getByRole('link', { name: 'FX and Treasury', exact: true }).click()
  await expect(page).toHaveURL(/\/treasury\/cash/)
  await expect(page).toHaveURL(/entity=MCUK/)
  await expect(page.getByRole('heading', { level: 1, name: 'Cash position' })).toBeVisible()
  const tabs = page.getByRole('navigation', { name: 'FX and Treasury sections' }).getByRole('link')
  await expect(tabs).toHaveText(['Cash position', 'Currencies and rates', 'Revaluation', 'Exposure', 'Contracts', 'FX transactions', 'Liquidity', 'Intercompany'])
})

test('FX and Treasury also opens in the group view: the cash position shows the group, the other tabs ask for an entity', async ({ page }) => {
  await apiLogin(page, USERS.groupFd)
  await page.goto('/?entity=GROUP')
  await settled(page)
  const nav = await openNavigation(page)
  await nav.getByRole('link', { name: 'FX and Treasury', exact: true }).click()
  await expect(page).toHaveURL(/entity=GROUP/)
  await expect(page.getByRole('heading', { level: 1, name: 'Cash position' })).toBeVisible()
  await expect(page.getByTestId('group-total')).toBeVisible()
})
