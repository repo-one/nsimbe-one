import { expect, test } from '@playwright/test'
import {
  USERS,
  apiGet,
  apiLogin,
  settled,
  type ApiCompany,
  type ApiCurrency,
  type ApiDepartment,
  type ApiPeriod,
  type ApiRole,
  type ApiUser,
} from './support/helpers'

const PAGE_SIZE = 25

test.beforeEach(async ({ page }) => {
  await apiLogin(page, USERS.groupFd)
})

test('users: count, 25 per page, pagination and search match the API', async ({ page }) => {
  const users = await apiGet<ApiUser[]>(page, '/users')
  const total = users.length
  await page.goto('/admin/users?entity=GROUP')

  const rows = page.getByRole('region', { name: 'Users' }).locator('tbody tr')
  const first = Math.min(PAGE_SIZE, total)
  await expect(rows).toHaveCount(first)
  await expect(page.getByText(`Showing 1 to ${first} of ${total} user`)).toBeVisible()

  const pages = Math.ceil(total / PAGE_SIZE)
  const next = page.getByRole('button', { name: 'Next page' })
  if (pages > 1) {
    await expect(page.getByText(`Page 1 of ${pages}`)).toBeVisible()
    await next.click()
    await expect(page.getByText(`Page 2 of ${pages}`)).toBeVisible()
    await expect(rows).toHaveCount(Math.min(PAGE_SIZE, total - PAGE_SIZE))
    await page.getByRole('button', { name: 'Previous page' }).click()
    await expect(rows).toHaveCount(first)
  } else {
    await expect(next).toHaveCount(0)
  }

  const probe = users[Math.floor(total / 2)]
  if (!probe) throw new Error('No users returned')
  const needle = probe.username.toLowerCase()
  const expected = users.filter((user) =>
    [user.full_name, user.username, user.email, user.job_title, user.department.name].join(' ').toLowerCase().includes(needle),
  )
  await page.getByLabel('Search users').fill(probe.username)
  await expect(rows).toHaveCount(expected.length)
  await expect(rows.first()).toContainText(probe.username)
  await expect(page.getByText(`Showing 1 to ${expected.length} of ${expected.length} user`)).toBeVisible()

  await page.getByLabel('Search users').fill('zz-no-such-person-zz')
  await expect(page.getByText('No users match these filters')).toBeVisible()
})

test('roles: every role and its user count match the API', async ({ page }) => {
  const roles = await apiGet<ApiRole[]>(page, '/roles')
  await page.goto('/admin/roles?entity=GROUP')
  const rows = page.getByRole('region', { name: 'Roles' }).locator('tbody tr')
  await expect(rows).toHaveCount(roles.length)
  for (const [index, role] of roles.entries()) {
    await expect(rows.nth(index).locator('th')).toContainText(role.name)
    await expect(rows.nth(index).locator('td').nth(2)).toHaveText(String(role.user_count))
  }
})

test('organisation: departments and cost centres match the API for an entity and for the group', async ({ page }) => {
  const companies = await apiGet<ApiCompany[]>(page, '/companies')
  const company = companies[0]
  if (!company) throw new Error('No companies returned')

  const scoped = await apiGet<ApiDepartment[]>(page, `/departments?company_id=${company.id}`)
  await page.goto(`/admin/organisation?entity=${company.code}`)
  const region = page.getByRole('region', { name: 'Departments' })
  await expect(region.locator('tbody tr')).toHaveCount(scoped.length)
  const scopedCentres = scoped.reduce((sum, department) => sum + department.cost_centres.length, 0)
  await expect(region.locator('tbody td li')).toHaveCount(scopedCentres)

  const all = await apiGet<ApiDepartment[]>(page, '/departments')
  await page.goto('/admin/organisation?entity=GROUP')
  await expect(region.locator('tbody tr')).toHaveCount(all.length)
  const allCentres = all.reduce((sum, department) => sum + department.cost_centres.length, 0)
  await expect(region.locator('tbody td li')).toHaveCount(allCentres)
})

test('calendar: periods for every offered fiscal year and the currencies match the API', async ({ page }) => {
  const companies = await apiGet<ApiCompany[]>(page, '/companies')
  const company = companies[companies.length - 1]
  if (!company?.current_period) throw new Error('No company with a current period')
  await page.goto(`/admin/calendar?entity=${company.code}`)
  await settled(page)

  const years = page.locator('fieldset label')
  const yearCount = await years.count()
  expect(yearCount).toBeGreaterThan(0)
  for (let index = 0; index < yearCount; index += 1) {
    const label = years.nth(index)
    const fiscalYear = Number(await label.locator('input').getAttribute('value'))
    await label.click()
    const periods = await apiGet<ApiPeriod[]>(page, `/financial-periods?company_id=${company.id}&fiscal_year=${fiscalYear}`)
    // Same label rule as the UI: January start -> "FY2026", otherwise "FY2026/27".
    const fiscalLabel =
      company.fiscal_year_start_month === 1 ? `FY${fiscalYear}` : `FY${fiscalYear}/${String((fiscalYear + 1) % 100).padStart(2, '0')}`
    const region = page.getByRole('region', { name: `${company.code} financial periods, ${fiscalLabel}` })
    await expect(region.locator('tbody tr')).toHaveCount(periods.length)
    for (const [row, period] of periods.entries()) {
      await expect(region.locator('tbody tr').nth(row)).toContainText(period.name)
    }
  }

  const currencies = await apiGet<ApiCurrency[]>(page, '/currencies')
  const currencyRows = page.getByRole('region', { name: 'Currencies' }).locator('tbody tr')
  await expect(currencyRows).toHaveCount(currencies.length)
  for (const [row, currency] of currencies.entries()) {
    await expect(currencyRows.nth(row).locator('th')).toHaveText(currency.code)
  }
})
