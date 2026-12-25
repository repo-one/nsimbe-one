import { expect, type Locator, type Page } from '@playwright/test'
import { apiGet, loadBar, money, signOut, uiLogin } from './helpers'
import type { ScenarioJournal } from './scenarios'

/** Day 3 demo actors for MCUK (docs/architecture/day-03-plan.md, "Demo actors (MCUK)"). */
export const D3_USERS = {
  poPreparer: 'hannah.doyle', // Project Accountant: prepares the PO, records the timesheet
  financeManager: 'james.holloway', // Finance Manager: approves POs, invoices, self-bills, customer invoices
  projectManager: 'michael.brennan', // Project Manager (LCT): records the goods receipt, approves the timesheet
  apOfficer: 'sophie.hartley', // AP Officer: supplier invoice, self-bill, payment batches
  financialController: 'richard.ashworth', // Financial Controller: approves payment batches and receipts
  treasury: 'harriet.lowe', // Treasury Analyst: releases payment batches
  arOfficer: 'emma.whitfield', // AR Officer: customer invoices and receipts
  groupFd: 'nicholas.ashdown', // Group Finance Director (group scope)
} as const

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "2026-10-05" -> "05 Oct 2026", as the app shows dates. */
export function shownDate(iso: string): string {
  const [year, month, day] = iso.split('-')
  return `${day} ${MONTHS[Number(month) - 1]} ${year}`
}

/** Calendar-date arithmetic on ISO strings (UTC, no time zone shifting). */
export function addDaysIso(iso: string, days: number): string {
  const [year, month, day] = iso.split('-').map(Number)
  const date = new Date(Date.UTC(year ?? 0, (month ?? 1) - 1, (day ?? 1) + days))
  return date.toISOString().slice(0, 10)
}

/** Plain amount text for an input box: 12500000 -> "125000.00" (no symbol, no thousands separators). */
export function inputAmount(minor: number): string {
  return money(minor, '').replaceAll(',', '')
}

/** Hours (a decimal number in the YAML) as the 2 dp text the app shows: 160 -> "160.00". */
export function hoursText(hours: number): string {
  return hours.toFixed(2)
}

/** Formats an amount the way the app does: the entity's functional currency symbol, otherwise "EUR 125,000.00". */
export type Formatter = (minor: number, code: string) => string

/**
 * Symbols come from the API, exactly as the app derives them: the functional currency of any entity the signed-in user
 * can see carries its symbol ("£", and "€" where a euro entity is visible); any other code is shown as the code
 * ("EUR 125,000.00"). Call it again after signing in as a different user, since the set of visible entities differs.
 */
export async function moneyFormatter(page: Page, entity: string): Promise<{ fmt: Formatter; functional: string }> {
  const companies = await apiGet<{ code: string; functional_currency: { code: string; symbol: string } }[]>(page, '/companies')
  const company = companies.find((candidate) => candidate.code === entity)
  if (!company) throw new Error(`Company ${entity} not found`)
  const symbols = new Map(companies.map((candidate) => [candidate.functional_currency.code, candidate.functional_currency.symbol]))
  return {
    functional: company.functional_currency.code,
    fmt: (minor, code) => money(minor, symbols.get(code) ?? `${code} `),
  }
}

export async function companyId(page: Page, entity: string): Promise<number> {
  const companies = await apiGet<{ id: number; code: string }[]>(page, '/companies')
  const company = companies.find((candidate) => candidate.code === entity)
  if (!company) throw new Error(`Company ${entity} not found`)
  return company.id
}

/** Signs in through the login form and waits until the session is established. */
export async function signInAs(page: Page, username: string): Promise<void> {
  await uiLogin(page, username)
  await page.waitForURL((url) => !url.pathname.startsWith('/login'))
  await expect(page.getByRole('button', { name: 'Sign out' }).or(page.getByRole('button', { name: 'Menu' }))).toBeVisible()
}

/** Signs the current user out and signs another one in, all through the UI. */
export async function switchUser(page: Page, username: string): Promise<void> {
  await signOut(page)
  await expect(page).toHaveURL(/\/login/)
  await signInAs(page, username)
}

/** The status badge of the document on screen. */
export const statusBadge = (page: Page): Locator => page.locator('span.status').first()

/** A form control found by its exact visible label, e.g. field(page, 'Invoice date') for "Invoice date (required)". */
export function field(scope: Page | Locator, label: string, required = true): Locator {
  return scope.getByLabel(`${label} (${required ? 'required' : 'optional'})`, { exact: true })
}

/** Id of the document in the current URL, e.g. idFromUrl(page, 'invoices') for /ap/invoices/12. */
export function idFromUrl(page: Page, segment: string): number {
  const match = new RegExp(`/${segment}/(\\d+)`).exec(new URL(page.url()).pathname)
  const id = Number(match?.[1])
  if (!Number.isInteger(id) || id <= 0) throw new Error(`No ${segment} id in ${page.url()}`)
  return id
}

/** Clicks an action button, then confirms in the dialog it opens; waits for the dialog to close. */
export async function decide(page: Page, action: string, dialogTitle: string | RegExp, confirm: string): Promise<void> {
  await page.getByRole('button', { name: action, exact: true }).click()
  const dialog = page.getByRole('dialog', { name: dialogTitle })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: confirm, exact: true }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
}

/** The result line after an action ("Invoice X approved and posted as ..."). */
export async function expectResult(page: Page, text: string | RegExp): Promise<void> {
  await expect(page.locator('#main').getByRole('status').filter({ hasText: text })).toBeVisible()
}

/** POSTs as the signed-in user and returns the status and the Day 1 error code. */
export async function forcePost(page: Page, route: string, data?: Record<string, unknown>): Promise<{ status: number; code: string }> {
  const response = await page.request.post(`/api/v1${route}`, data ? { data } : undefined)
  let code = ''
  try {
    const body = (await response.json()) as { detail?: { code?: string } }
    code = body.detail?.code ?? ''
  } catch {
    // Not JSON.
  }
  return { status: response.status(), code }
}

/**
 * Ordering guard for the Day 3 bar journeys (backlog B2-P5-1). They post October 2026 journals into the shared database,
 * so the Day 2 journey (10-gl-bar-journey), which asserts the MCUK trial balance from an empty ledger, must already have
 * run, and no sub-ledger journal may exist yet. Playwright runs the files of one project in file-name order with one
 * worker; this turns a filtered or re-ordered run into a loud failure instead of a silently skipped check.
 */
export async function requireDay2JourneyFirst(page: Page, entity: string, expectSubLedgerEmpty: boolean): Promise<void> {
  const bar = loadBar()
  const journals = await apiGet<{ journal_number: string | null; source: string; status: string }[]>(page, `/journals?company_id=${await companyId(page, entity)}`)
  const day2 = bar.expected.journals[0]
  const posted = journals.filter((journal) => journal.source === 'manual' && journal.status === 'posted')
  if (posted.length === 0 || !day2) {
    throw new Error(
      'Ordering violated: the Day 2 bar journey has not run yet (no posted manual journal in MCUK). Run it first in the same run, for example: npx playwright test tests/e2e/10-gl-bar-journey.spec.ts tests/e2e/12-ap-bar-journey-a.spec.ts --project=desktop-1920',
    )
  }
  if (expectSubLedgerEmpty && journals.some((journal) => journal.source !== 'manual')) {
    throw new Error('Ordering violated: sub-ledger journals already exist in MCUK, so this journey is not the first Day 3 journey to run.')
  }
}

/** Normalises "0.865000" and "0.8650" to the same text without any float. */
export function sameRate(actual: string, expected: string): boolean {
  const strip = (value: string) => (value.includes('.') ? value.replace(/0+$/, '').replace(/\.$/, '') : value)
  return strip(actual) === strip(expected)
}

interface ApiJournal {
  gl_date: string
  status: string
  source: string
  total_debit_minor: number
  total_credit_minor: number
  lines: {
    line_number: number
    account: { code: string }
    side: 'Dr' | 'Cr'
    currency_code: string
    transaction_amount_minor: number
    exchange_rate: string
    functional_amount_minor: number
    counterparty_code: string | null
    project: { code: string } | null
  }[]
}

const COUNTERPARTY_KEYS = ['supplier', 'contractor', 'customer'] as const

/**
 * The journal on screen equals the bar's expected journal: header, every line (account, Dr/Cr, GBP amount, project,
 * counterparty, reference) and the totals, read from the page. Foreign-currency journals also show the
 * transaction currency, amount and rate per line, asserted in the UI; all of them are cross-checked through the API.
 */
export async function expectGlJournal(
  page: Page,
  expected: ScenarioJournal,
  options: { fmt: Formatter; functional: string; sourceNumber?: string },
): Promise<number> {
  const { fmt, functional } = options
  await expect(page).toHaveURL(/\/gl\/journals\/\d+/)
  const id = idFromUrl(page, 'journals')
  await expect(page.getByTestId('journal-number')).toBeVisible()
  await expect(statusBadge(page)).toHaveText(expected.status)
  const details = page.locator('#journal-details').locator('xpath=..')
  await expect(details).toContainText(shownDate(expected.gl_date))
  if (options.sourceNumber) await expect(page.getByTestId('journal-source')).toContainText(options.sourceNumber)

  const region = page.getByRole('region', { name: /^Lines of / })
  const rows = region.locator('tbody tr')
  await expect(rows).toHaveCount(expected.lines.length)
  // The Transaction column appears when a line is in another currency than the journal's (A-J1, A-J2).
  const foreign = expected.lines.some((line) => line.txn_currency !== functional)
  const shift = foreign ? 1 : 0
  if (foreign) await expect(region.getByRole('columnheader', { name: 'Transaction (currency, amount, rate)' })).toBeVisible()
  else await expect(region.getByRole('columnheader', { name: /^Transaction/ })).toHaveCount(0)
  for (const [index, line] of expected.lines.entries()) {
    const row = rows.nth(index)
    const cells = row.locator('td')
    const label = `${expected.id} line ${line.line}`
    await expect(cells.nth(0), `${label} number`).toHaveText(String(line.line))
    await expect(row.locator('th'), `${label} account`).toContainText(line.account)
    // td 1 = debit, 2 = credit, [3 = transaction when shown], then project, cost centre, counterparty, reference
    await expect(cells.nth(1), `${label} debit`).toHaveText(line.side === 'Dr' ? fmt(line.functional_amount_minor, functional) : '')
    await expect(cells.nth(2), `${label} credit`).toHaveText(line.side === 'Cr' ? fmt(line.functional_amount_minor, functional) : '')
    if (foreign) {
      const transaction = page.getByTestId(`transaction-${line.line}`)
      const text = (await transaction.innerText()).trim()
      const [amount = '', rate = ''] = text.split(' @ ')
      expect(amount, `${label} transaction currency and amount`).toBe(fmt(line.txn_amount_minor, line.txn_currency))
      expect(sameRate(rate.trim(), line.rate), `${label} rate shown ${rate} vs ${line.rate}`).toBe(true)
    }
    if (line.dimensions.project) await expect(cells.nth(3 + shift), `${label} project`).toContainText(line.dimensions.project)
    else await expect(cells.nth(3 + shift), `${label} project`).toHaveText('')
    const counterparty = COUNTERPARTY_KEYS.map((key) => line.dimensions[key]).find((value) => value !== undefined)
    if (counterparty) await expect(cells.nth(5 + shift), `${label} counterparty`).toContainText(counterparty)
    else await expect(cells.nth(5 + shift), `${label} counterparty`).toHaveText('')
    if (line.dimensions.invoice) await expect(cells.nth(6 + shift), `${label} reference`).toContainText(line.dimensions.invoice)
  }
  const totals = region.locator('tfoot td')
  await expect(totals.nth(0)).toHaveText(fmt(expected.totals.dr_functional_minor, functional))
  await expect(totals.nth(1)).toHaveText(fmt(expected.totals.cr_functional_minor, functional))

  const journal = await apiGet<ApiJournal>(page, `/journals/${id}`)
  expect(journal.gl_date).toBe(expected.gl_date)
  expect(journal.lines).toHaveLength(expected.lines.length)
  expect(journal.total_debit_minor).toBe(expected.totals.dr_functional_minor)
  expect(journal.total_credit_minor).toBe(expected.totals.cr_functional_minor)
  for (const [index, line] of expected.lines.entries()) {
    const actual = journal.lines[index]
    const label = `${expected.id} line ${line.line} (API)`
    if (!actual) throw new Error(`${label} is missing`)
    expect(actual.line_number, label).toBe(line.line)
    expect(actual.account.code, label).toBe(line.account)
    expect(actual.side, label).toBe(line.side)
    expect(actual.currency_code, `${label} transaction currency`).toBe(line.txn_currency)
    expect(actual.transaction_amount_minor, `${label} transaction amount`).toBe(line.txn_amount_minor)
    expect(sameRate(actual.exchange_rate, line.rate), `${label} rate ${actual.exchange_rate} vs ${line.rate}`).toBe(true)
    expect(actual.functional_amount_minor, `${label} functional amount`).toBe(line.functional_amount_minor)
    const dimension = COUNTERPARTY_KEYS.map((key) => line.dimensions[key]).find((value) => value !== undefined)
    expect(actual.counterparty_code, `${label} counterparty`).toBe(dimension ?? null)
    expect(actual.project?.code ?? null, `${label} project`).toBe(line.dimensions.project ?? null)
  }
  return id
}

/** href of the first link to a journal inside `scope` (document pages link their journal). */
export async function journalHref(scope: Page | Locator): Promise<string> {
  const link = scope.locator('a[href*="/gl/journals/"]').first()
  await expect(link).toBeVisible()
  const href = await link.getAttribute('href')
  if (!href) throw new Error('The journal link has no href')
  return href
}

/** Sideways page scroll is a failure: the document must not be wider than the viewport. */
export async function expectNoOverflow(page: Page, label: string): Promise<void> {
  const { scrollWidth, innerWidth } = await page.evaluate(() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth }))
  expect(scrollWidth, `${label}: scrollWidth ${scrollWidth} must not exceed innerWidth ${innerWidth}`).toBeLessThanOrEqual(innerWidth)
}

function escapeRegExp(text: string): string {
  return text.replace(/[\\^$.*+?()[\]{}|]/g, '\\$&')
}

/** The value next to a term in a document's details list: detailValue(page, 'Due date'). */
export function detailValue(page: Page, term: string): Locator {
  const exact = new RegExp(`^${escapeRegExp(term)}$`)
  return page.locator('dl > div', { has: page.locator('dt', { hasText: exact }) }).locator('dd')
}

/** Opens a document from the Approvals page of the signed-in user, by its number: the real route to a decision. */
export async function openFromApprovals(page: Page, entity: string, number: string): Promise<void> {
  await page.goto(`/approvals?entity=${entity}`)
  await expect(page.getByRole('heading', { level: 1, name: 'Approvals' })).toBeVisible()
  await expect(page.getByTestId('approvals-total')).toBeVisible()
  await page.getByRole('link', { name: number, exact: true }).click()
}

/** "Loss of £625.00" / "Gain of £625.00" for a signed realised FX amount (positive is a gain, CONVENTIONS section 5). */
export function fxSentence(signedMinor: number, fmt: Formatter, functional: string): string {
  if (signedMinor === 0) return 'No exchange difference'
  return `${signedMinor > 0 ? 'Gain' : 'Loss'} of ${fmt(Math.abs(signedMinor), functional)}`
}
