import { expect, test, type Locator, type Page } from '@playwright/test'
import {
  GL_USERS,
  apiGet,
  apiLogin,
  expectNoSeriousAxe,
  loadBar,
  settled,
  type ApiCompany,
} from './support/helpers'

/**
 * General Ledger screens at all four viewports: no sideways page scroll, keyboard reachability of the main
 * controls with a visible focus indicator, and axe with no serious or critical violations.
 *
 * File order puts this after 10-gl-bar-journey, and the journey runs in the first project, so by the time the
 * other viewports get here the database holds the bar's two journals. The checks are read-only: they never
 * create data, because the bar needs an empty MCUK ledger before the journey. When no journal exists (for
 * example one viewport is run alone) the journal-detail page is skipped, visibly, rather than faked.
 */
const bar = loadBar()
const entity = bar.entity

interface GlPage {
  name: string
  user: string
  heading: string
  route: (journalId: number | null) => string
  needsJournal?: boolean
  /** Main controls in DOM order; each must be reachable with Tab and show focus. */
  controls: (page: Page) => Locator[]
}

const exact = { exact: true } as const

const PAGES: GlPage[] = [
  {
    name: 'journals',
    user: GL_USERS.preparer,
    heading: 'Journals',
    route: () => `/gl/journals?entity=${entity}`,
    controls: (page) => [
      page.getByRole('navigation', { name: 'General Ledger sections' }).getByRole('link', { name: 'Trial balance', ...exact }),
      page.getByRole('link', { name: 'New journal', ...exact }),
      page.getByLabel('Status', exact),
    ],
  },
  {
    name: 'journal-form',
    user: GL_USERS.preparer,
    heading: 'New journal',
    route: () => `/gl/journals/new?entity=${entity}`,
    controls: (page) => [
      page.getByLabel('GL date', exact),
      page.getByLabel('Journal type', exact),
      page.getByLabel('Description', exact),
      page.getByLabel('Line 1 account', exact),
      page.getByLabel('Line 1 debit', exact),
      page.getByLabel('Line 1 credit', exact),
      page.getByLabel('Line 1 project', exact),
      page.getByRole('button', { name: 'Add line', ...exact }),
      page.getByRole('button', { name: 'Save draft', ...exact }),
      page.getByRole('button', { name: 'Submit for approval', ...exact }),
    ],
  },
  {
    name: 'journal-detail',
    user: GL_USERS.approver,
    heading: 'Journal',
    needsJournal: true,
    route: (id) => `/gl/journals/${id}?entity=${entity}`,
    controls: (page) => [
      page.getByRole('link', { name: 'Back to journals', ...exact }),
      page.getByRole('region', { name: /^Lines of / }),
    ],
  },
  {
    name: 'accounts',
    user: GL_USERS.approver,
    heading: 'Chart of accounts',
    route: () => `/gl/accounts?entity=${entity}`,
    controls: (page) => [
      page.getByLabel('Search accounts', exact),
      page.getByLabel('Account type', exact),
      page.getByRole('region', { name: 'Chart of accounts' }).getByRole('link').first(),
    ],
  },
  {
    name: 'ledger',
    user: GL_USERS.approver,
    heading: 'Ledger',
    route: () => `/gl/ledger?entity=${entity}&account=2160`,
    controls: (page) => [
      page.getByLabel('Account', exact),
      page.getByLabel('From', exact),
      page.getByLabel('To', exact),
      page.getByRole('button', { name: 'Show ledger', ...exact }),
    ],
  },
  {
    name: 'trial-balance',
    user: GL_USERS.approver,
    heading: 'Trial balance',
    route: () => `/gl/trial-balance?entity=${entity}&as_at=${bar.expected.journals[0]?.gl_date}`,
    controls: (page) => [
      page.getByLabel('As at', exact),
      page.getByRole('button', { name: 'Update', ...exact }),
      page.getByLabel('Include zero-balance accounts', exact),
    ],
  },
]

async function firstJournalId(page: Page): Promise<number | null> {
  const companies = await apiGet<ApiCompany[]>(page, '/companies')
  const company = companies.find((candidate) => candidate.code === entity)
  if (!company) throw new Error(`Company ${entity} not found`)
  const journals = await apiGet<{ id: number }[]>(page, `/journals?company_id=${company.id}`)
  return journals[0]?.id ?? null
}

async function open(page: Page, glPage: GlPage): Promise<void> {
  await apiLogin(page, glPage.user)
  let journalId: number | null = null
  if (glPage.needsJournal) {
    journalId = await firstJournalId(page)
    test.skip(journalId === null, 'No journal exists in this run yet (the bar journey creates it in desktop-1920); not creating one here')
  }
  await page.goto(glPage.route(journalId))
  await expect(page.getByRole('heading', { level: 1, name: glPage.heading })).toBeVisible()
  await settled(page)
  await page.evaluate(() => document.fonts.ready)
  if (glPage.needsJournal) await expect(page.getByTestId('journal-number')).toBeVisible()
}

async function tabTo(page: Page, target: Locator, label: string, limit = 150): Promise<void> {
  for (let press = 0; press < limit; press += 1) {
    await page.keyboard.press('Tab')
    if (await target.evaluate((element) => element === document.activeElement)) return
  }
  throw new Error(`Tab did not reach ${label} within ${limit} presses`)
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

for (const glPage of PAGES) {
  test(`gl ${glPage.name}: no horizontal page overflow`, async ({ page }) => {
    await open(page, glPage)
    const { scrollWidth, innerWidth } = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }))
    expect(scrollWidth, `scrollWidth ${scrollWidth} must not exceed innerWidth ${innerWidth}`).toBeLessThanOrEqual(innerWidth)
  })

  test(`gl ${glPage.name}: main controls are reachable with Tab and show focus`, async ({ page }) => {
    await open(page, glPage)
    const controls = glPage.controls(page)
    for (const [index, control] of controls.entries()) {
      const target = control.first()
      const label = `${glPage.name} control ${index + 1}`
      await expect(target, `${label} exists`).toBeVisible()
      await tabTo(page, target, label)
      await expectVisibleFocus(target, label)
    }
  })

  test(`gl ${glPage.name}: axe has no serious or critical violations`, async ({ page }, testInfo) => {
    await open(page, glPage)
    await expectNoSeriousAxe(page, testInfo, `gl-${glPage.name}`)
  })
}

test('gl journal form: the validation error summary has no serious or critical axe violations and takes focus', async ({ page }, testInfo) => {
  await apiLogin(page, GL_USERS.preparer)
  await page.goto(`/gl/journals/new?entity=${entity}`)
  await expect(page.getByRole('heading', { level: 1, name: 'New journal' })).toBeVisible()
  await settled(page)
  await page.getByRole('button', { name: 'Submit for approval', exact: true }).click()
  const summary = page.getByRole('alert').filter({ hasText: 'There is a problem with this journal' })
  await expect(summary).toBeVisible()
  await expect(summary).toBeFocused()
  await expectNoSeriousAxe(page, testInfo, 'gl-journal-form-errors')
})
