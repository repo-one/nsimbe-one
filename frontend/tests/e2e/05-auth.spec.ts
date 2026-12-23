import { expect, test } from '@playwright/test'
import { USERS, demoPassword, signOut, uiLogin } from './support/helpers'

test('a wrong password shows the error and keeps the username', async ({ page, request }) => {
  const wrong = `wrong-${Date.now()}-password`
  const api = await request.post('/api/v1/auth/login', { data: { username: USERS.groupFd, password: wrong } })
  expect(api.status()).toBe(401)
  const message = ((await api.json()) as { detail: { message: string } }).detail.message

  await uiLogin(page, USERS.groupFd, wrong)
  await expect(page.getByRole('alert')).toContainText(message)
  await expect(page.getByLabel('Username')).toHaveValue(USERS.groupFd)
  await expect(page.getByLabel('Password')).toHaveValue('')
  await expect(page).toHaveURL(/\/login/)
})

test('logout ends the session on the server and protected URLs redirect to login with next', async ({
  page,
  playwright,
}, testInfo) => {
  await uiLogin(page, USERS.groupFd, demoPassword(), '/admin/roles?entity=GROUP')
  await expect(page).toHaveURL(/\/admin\/roles/)
  await expect(page.getByRole('heading', { level: 1, name: 'Roles' })).toBeVisible()

  const session = (await page.context().cookies()).find((cookie) => cookie.name === 'nsimbe_session')
  expect(session, 'session cookie was set').toBeDefined()
  expect((await page.request.get('/api/v1/auth/me')).status()).toBe(200)

  await signOut(page)
  await expect(page).toHaveURL(/\/login/)
  expect((await page.request.get('/api/v1/auth/me')).status()).toBe(401)

  // The old token is dead server-side, not just forgotten by the browser.
  const replay = await playwright.request.newContext({
    baseURL: testInfo.project.use.baseURL,
    extraHTTPHeaders: { cookie: `nsimbe_session=${session?.value}` },
  })
  expect((await replay.get('/api/v1/auth/me')).status()).toBe(401)
  await replay.dispose()

  await page.goto('/admin/roles?entity=GROUP')
  await expect(page).toHaveURL(/\/login\?/)
  const next = new URL(page.url()).searchParams.get('next')
  expect(next).toMatch(/^\/admin\/roles/)

  // Signing in again returns to the intended page.
  await page.getByLabel('Username').fill(USERS.groupFd)
  await page.getByLabel('Password').fill(demoPassword())
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/admin\/roles/)
})
