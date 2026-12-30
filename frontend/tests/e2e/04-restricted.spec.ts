import { expect, test } from '@playwright/test'
import {
  USERS,
  apiGet,
  apiLogin,
  demoPassword,
  entitySelector,
  goToNavLink,
  type ApiCompany,
  type ApiMe,
} from './support/helpers'

test('a project manager sees Restricted on Users and Roles and no /users or /roles request is made', async ({ page }) => {
  await apiLogin(page, USERS.projectManager)
  const me = await apiGet<ApiMe>(page, '/auth/me')
  expect(me.permissions).not.toContain('users.read')
  expect(me.permissions).not.toContain('roles.read')

  const requested: string[] = []
  page.on('request', (request) => requested.push(new URL(request.url()).pathname))

  await page.goto('/admin/users')
  await expect(page.getByTestId('restricted-state')).toContainText('Access to user accounts is restricted')
  await goToNavLink(page, 'Administration')
  await page.goto('/admin/roles')
  await expect(page.getByTestId('restricted-state')).toContainText('Access to roles is restricted')

  // Day 9 adds the Backups tab (backups.read), which is Restricted for a project manager as well: Users, Roles and Backups.
  const adminTabs = page.getByRole('navigation', { name: 'Administration sections' })
  await expect(adminTabs.getByText('Restricted')).toHaveCount(3)
  for (const tab of ['Users', 'Roles', 'Backups']) await expect(adminTabs.getByRole('link', { name: new RegExp(`^${tab}`) })).toContainText('Restricted')

  expect(
    requested.some((route) => route.startsWith('/api/v1/companies')),
    'the request listener saw API traffic',
  ).toBe(true)
  expect(requested.filter((route) => route === '/api/v1/users' || route === '/api/v1/roles')).toEqual([])

  // The server refuses too, not only the screen.
  const direct = await page.request.get('/api/v1/users')
  expect(direct.status()).toBe(403)
})

test('an entity the user cannot open falls back to their own with a notice, and the server hides it', async ({
  page,
  playwright,
}, testInfo) => {
  // Find the id of MIEG as the Group Finance Director, in a separate session.
  const admin = await playwright.request.newContext({ baseURL: testInfo.project.use.baseURL })
  const login = await admin.post('/api/v1/auth/login', { data: { username: USERS.groupFd, password: demoPassword() } })
  expect(login.status()).toBe(200)
  const all = (await (await admin.get('/api/v1/companies')).json()) as ApiCompany[]
  await admin.dispose()
  const forbidden = all.find((company) => company.code === 'MIEG')
  if (!forbidden) throw new Error('MIEG is not in the seeded companies')

  await apiLogin(page, USERS.mcukFd)
  const mine = await apiGet<ApiCompany[]>(page, '/companies')
  expect(mine.map((company) => company.code)).not.toContain('MIEG')
  const fallback = mine[0]
  if (!fallback) throw new Error('User has no company')

  await page.goto('/?entity=MIEG')
  await expect(page.getByText(`"MIEG" is not an entity you can open. Showing ${fallback.code} instead.`)).toBeVisible()
  await expect(page).toHaveURL(new RegExp(`[?&]entity=${fallback.code}(&|$)`))
  await expect(entitySelector(page)).toHaveValue(fallback.code)
  await expect(entitySelector(page).locator('option', { hasText: 'MIEG' })).toHaveCount(0)
  await expect(entitySelector(page).locator('option', { hasText: 'Group' })).toHaveCount(0)

  const direct = await page.request.get(`/api/v1/companies/${forbidden.id}`)
  expect(direct.status()).toBe(404)
})
