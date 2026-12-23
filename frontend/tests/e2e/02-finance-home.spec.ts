import { expect, test } from '@playwright/test'
import {
  USERS,
  apiGet,
  apiLogin,
  entityParam,
  entitySelector,
  goToNavLink,
  settled,
  type ApiCompany,
  type ApiCostCentre,
  type ApiPeriod,
} from './support/helpers'

test.beforeEach(async ({ page }) => {
  await apiLogin(page, USERS.groupFd)
})

test('group view lists exactly the companies the API returns', async ({ page }) => {
  const companies = await apiGet<ApiCompany[]>(page, '/companies')
  expect(companies.length).toBeGreaterThan(0)
  await page.goto('/?entity=GROUP')

  const table = page.getByRole('table', { name: 'Entities in the group' })
  const rows = table.locator('tbody tr')
  await expect(rows).toHaveCount(companies.length)

  for (const [index, company] of companies.entries()) {
    const row = rows.nth(index)
    await expect(row.locator('th')).toContainText(company.code)
    await expect(row.locator('td').nth(0)).toHaveText(company.legal_name)
    await expect(row.locator('td').nth(2)).toHaveText(company.functional_currency.code)
    if (company.current_period) {
      await expect(row.locator('td').nth(3)).toContainText(company.current_period.name)
      const periods = await apiGet<ApiPeriod[]>(
        page,
        `/financial-periods?company_id=${company.id}&fiscal_year=${company.current_period.fiscal_year}`,
      )
      const open = periods.filter((period) => period.status === 'open').length
      await expect(row.locator('td').nth(4)).toHaveText(new RegExp(`^${open}\\b`))
    }
  }
})

test('selecting each entity shows that entity, its cost centres and keeps the URL in step', async ({ page }) => {
  const companies = await apiGet<ApiCompany[]>(page, '/companies')
  await page.goto('/')
  await expect(entitySelector(page)).toBeVisible()
  await settled(page)

  for (const company of companies) {
    await entitySelector(page).selectOption(company.code)
    await expect(page).toHaveURL(new RegExp(`[?&]entity=${company.code}(&|$)`))
    await expect(page.getByRole('heading', { level: 1, name: 'Finance Home' })).toBeVisible()
    await expect(page.getByRole('heading', { level: 2, name: `${company.code} entity details` })).toBeVisible()
    await expect(page.getByText(company.legal_name, { exact: true }).first()).toBeVisible()
    await expect(page.locator('section[aria-labelledby="entity-details"]')).toContainText(company.functional_currency.code)
    if (company.current_period) {
      await expect(page.locator('section[aria-labelledby="current-period"]')).toContainText(company.current_period.name)
    }

    const costCentres = await apiGet<ApiCostCentre[]>(page, `/companies/${company.id}/cost-centres`)
    const region = page.getByRole('region', { name: `${company.code} cost centres` })
    await expect(region.locator('tbody th[scope="row"]')).toHaveCount(costCentres.length)
    await expect(page.getByText(`Showing ${costCentres.length} of ${costCentres.length} cost centre`)).toBeVisible()
  }
})

test('the entity in the URL survives reload and a round trip through Administration', async ({ page }) => {
  const companies = await apiGet<ApiCompany[]>(page, '/companies')
  const target = companies[companies.length - 1]
  if (!target) throw new Error('No companies returned')
  await page.goto(`/?entity=${target.code}`)
  await expect(page.getByRole('heading', { level: 2, name: `${target.code} entity details` })).toBeVisible()

  await page.reload()
  expect(entityParam(page)).toBe(target.code)
  await expect(entitySelector(page)).toHaveValue(target.code)
  await expect(page.getByRole('heading', { level: 2, name: `${target.code} entity details` })).toBeVisible()

  await goToNavLink(page, 'Administration')
  await expect(page).toHaveURL(/\/admin\//)
  expect(entityParam(page)).toBe(target.code)
  await expect(entitySelector(page)).toHaveValue(target.code)

  await goToNavLink(page, 'Finance Home')
  await expect(page).toHaveURL(new RegExp(`/\\?entity=${target.code}$`))
  await expect(entitySelector(page)).toHaveValue(target.code)
  await expect(page.getByRole('heading', { level: 2, name: `${target.code} entity details` })).toBeVisible()
})
