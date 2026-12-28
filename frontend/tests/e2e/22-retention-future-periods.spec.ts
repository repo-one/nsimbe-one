import { execFileSync } from 'node:child_process'
import path from 'node:path'
import { expect, test } from '@playwright/test'
import { detailValue, expectGlJournal, moneyFormatter, shownDate, signInAs, switchUser } from './support/d3'
import { apiAs, companyIdOf, fullNameOf } from './support/d4'
import {
  D6_USERS,
  addMonthsIso,
  approveReleaseUi,
  barC,
  expectJournalReferences,
  expectSchedule,
  expectSegregation,
  journalRows,
  keyDate,
  openRetention,
  postCJ1CJ2,
  prepareReleaseUi,
  projectIdOf,
  receiveReleaseUi,
  registerContractUi,
  tiuTerms,
} from './support/d6'
import { apiGet, demoPassword, evidenceShot, expectNoSeriousAxe, settled } from './support/helpers'
import { REPO_ROOT, runDir } from './support/paths'
import { journalOf } from './support/scenarios'

/**
 * Decision D2 (docs/architecture/day-06-plan.md): C-J4 to C-J6 fall in future periods of the shared database (Dec 2026, Nov 2027,
 * Dec 2027), and no Day 6 code opens a future period there. This spec runs the whole of C's retention story in the browser on a
 * SECOND backend and Vite pair (127.0.0.1:8101 / 5175, started by playwright.config.ts) over its own temporary database, migrated
 * and seeded here with NSIMBE_DEMO_DATE set to the end of the month of the last receipt (the existing demo-date setting), so
 * the existing period-status rule opens every month from Oct 2026 to then. No period is opened by hand. C-J1 and C-J2 are created
 * through the API (an input of the walk, as the backend walk does); C-J3, C-J4, C-J5 and C-J6 are walked in the UI with the
 * plan's actors and asserted line by line. The shared e2e database and the demo database are never touched.
 * desktop-1920 only: the database is created here once.
 */
const c = barC()
const entity = c.entity
const BASE_URL = 'http://127.0.0.1:5175'
const release1 = c.inputs.retention_release_1
const release2 = c.inputs.retention_release_2
const figures = c.expected.figures
const [journalC3, journalC4, journalC5, journalC6] = ['C-J3', 'C-J4', 'C-J5', 'C-J6'].map((id) => journalOf(c.expected.journals, id))
if (!journalC3 || !journalC4 || !journalC5 || !journalC6) throw new Error('The bar has no C-J3 to C-J6')
/** The ledger accounts of the release journals, read from the YAML lines: bank (C-J4 debit), debtors (C-J3 debit), retention (C-J3 credit). */
const accountOn = (journal: typeof journalC3, side: 'Dr' | 'Cr'): string => {
  const line = journal.lines.find((entry) => entry.side === side)
  if (!line) throw new Error(`${journal.id} has no ${side} line`)
  return line.account
}
const BANK = accountOn(journalC4, 'Dr')
const DEBTORS = accountOn(journalC3, 'Dr')
const RETENTION = accountOn(journalC3, 'Cr')

/** The last day of the month of an ISO date. */
function monthEndOf(iso: string): string {
  const [year = 0, month = 1] = iso.split('-').map(Number)
  return `${year}-${String(month).padStart(2, '0')}-${String(new Date(Date.UTC(year, month, 0)).getUTCDate()).padStart(2, '0')}`
}

const demoDate = monthEndOf(release2.received_date)

test.use({ baseURL: BASE_URL })

test('retention in future periods (second database): C-J3, C-J4, C-J5 and C-J6 walked in the browser, line by line', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'Created once, in the desktop-1920 project')
  test.setTimeout(1_200_000)
  const shot = (name: string) => evidenceShot(page, `d6-retention-${name}`)
  let fmt: (minor: number, code: string) => string = () => ''
  let functional = ''
  const names: Record<string, string> = {}
  const as = async (username: string) => {
    await switchUser(page, username)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    names[username] = await fullNameOf(page)
  }
  const gbp = (minor: number) => fmt(minor, functional)
  const tiu = { id: 0, contractId: 0 }

  await test.step(`the second database is migrated and seeded with demo date ${demoDate}; every period from Oct 2026 to then is open by the existing rule`, async () => {
    const backend = path.join(REPO_ROOT, 'backend')
    const python = path.join(backend, '.venv', 'Scripts', 'python.exe')
    const databaseUrl = `sqlite:///${path.join(runDir(), 'retention', 'e2e-retention.sqlite3').replaceAll('\\', '/')}`
    expect(databaseUrl, 'the second database is not the shared e2e database').not.toContain('e2e.sqlite3')
    const env = { ...process.env, NSIMBE_DATABASE_URL: databaseUrl, NSIMBE_DEMO_PASSWORD: demoPassword(), NSIMBE_DEMO_DATE: demoDate }
    const run = (args: string[]) => execFileSync(python, args, { cwd: backend, env, encoding: 'utf8' })
    run(['-m', 'alembic', 'upgrade', 'head'])
    const seeded = run(['-m', 'app.demo_data.seed', '--reset'])
    expect(seeded).toContain(`Seed complete: demo date ${demoDate}`)
    // The servers see the file (they opened it lazily): periods through the demo month are open, later ones are future.
    await signInAs(page, D6_USERS.controller)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    const companies = await apiGet<{ id: number; code: string }[]>(page, '/companies')
    const company = companies.find((candidate) => candidate.code === entity)
    if (!company) throw new Error(`Company ${entity} not found`)
    const periods = await apiGet<{ start_date: string; end_date: string; status: string }[]>(page, `/financial-periods?company_id=${company.id}`)
    for (const journal of [journalC3, journalC4, journalC5, journalC6]) {
      const period = periods.find((entry) => entry.start_date <= journal.gl_date && journal.gl_date <= entry.end_date)
      expect(period?.status, `the period of ${journal.id} (${journal.gl_date}) is open`).toBe('open')
    }
    const closed = periods.filter((entry) => entry.end_date < '2026-10-01')
    expect(closed.length > 0 && closed.every((entry) => entry.status === 'closed'), 'FY2025/26 stays closed').toBe(true)
    const afterDemoMonth = periods.find((entry) => entry.start_date === addMonthsIso(`${demoDate.slice(0, 7)}-01`, 1))
    expect(afterDemoMonth?.status, 'the month after the demo month is a future period').toBe('future')
  })

  await test.step('C-J1 and C-J2 are posted through the API (as the backend walk does): INV-UK-1195 with 5% retention and its receipt', async () => {
    await postCJ1CJ2(BASE_URL, entity)
    const richard = await apiAs(BASE_URL, D6_USERS.controller)
    try {
      const journals = await journalRows(richard, entity)
      expect(journals.filter((journal) => journal.source === 'ar_invoice' && journal.description.includes(c.inputs.invoice.id))).toHaveLength(1)
      expect(journals.filter((journal) => journal.source === 'ar_receipt')).toHaveLength(1)
      const company = await companyIdOf(richard, entity)
      const ledger = await richard.get<{ closing_balance_minor: number }>(`/ledger?company_id=${company}&account_code=${RETENTION}`)
      expect(ledger.closing_balance_minor, 'retention held after C-J1').toBe(figures.retention_held_2026_10_31_minor)
    } finally {
      await richard.dispose()
    }
  })

  await test.step('hannah.doyle registers the TIU contract; the schedule at the month end shows the held amount and what is due after more than one year', async () => {
    await as(D6_USERS.preparer)
    const registered = await registerContractUi(page, tiuTerms(), fmt, functional, { preparer: names[D6_USERS.preparer] ?? '' })
    tiu.id = registered.projectId
    tiu.contractId = registered.contractId
    expect(tiu.id).toBe(await projectIdOf(await apiAs(BASE_URL, D6_USERS.controller), entity, c.inputs.project.code))
    const monthEnd = keyDate('retention_held_2026_10_31_minor')
    await openRetention(page, entity, tiu.id, monthEnd)
    await expectSchedule(
      page,
      {
        heldMinor: figures.retention_held_2026_10_31_minor,
        dueAfterYearMinor: figures.release_2_2027_11_22_minor,
        tranches: [
          { amountMinor: figures.release_1_2026_11_20_minor, status: 'Expected, not yet released' },
          { amountMinor: figures.release_2_2027_11_22_minor, status: 'Expected, not yet released' },
        ],
      },
      functional,
      fmt,
    )
    await shot('01-schedule-month-end')
  })

  let release1Id = 0
  await test.step(`C-J3: emma.whitfield prepares ${release1.certificate}, james.holloway approves, the journal is posted on ${release1.certificate_date}`, async () => {
    await as(D6_USERS.arOfficer)
    release1Id = await prepareReleaseUi(page, entity, tiu.id, 'practical_completion', release1, { heldMinor: figures.retention_held_2026_10_31_minor, releaseMinor: figures.release_1_2026_11_20_minor }, functional, fmt)
    await expectSegregation(page, `retention release ${release1.certificate}`, `/retention-releases/${release1Id}/approve`)
    await as(D6_USERS.financeManager)
    await page.goto(`/projects/${tiu.id}/retention/releases/${release1Id}?entity=${entity}`)
    await approveReleaseUi(page, release1, figures.retention_held_after_release_1_minor, functional, fmt)
    await expectGlJournal(page, journalC3, { fmt, functional, sourceNumber: release1.release_invoice })
    await expectJournalReferences(page, release1.release_invoice, journalC3.lines.length)
    await shot('02-journal-c-j3')
  })

  await test.step(`C-J4: emma.whitfield records the receipt of ${release1.release_invoice} dated ${release1.received_date}, richard.ashworth approves it`, async () => {
    const receiptNumber = await receiveReleaseUi(page, entity, release1.received_date, figures.release_1_2026_11_20_minor, release1.release_invoice, { code: c.inputs.customer.code, reference: `THAMESIDE RELEASE ${release1.certificate}` }, functional, fmt, as)
    await page.locator('a[href*="/gl/journals/"]').first().click()
    await expectGlJournal(page, journalC4, { fmt, functional, sourceNumber: receiptNumber })
    await expect(detailValue(page, 'Approved by')).toContainText(names[D6_USERS.controller] ?? '')
    await shot('03-journal-c-j4')
    // The release shows as received in full and held is the bar figure.
    await page.goto(`/projects/${tiu.id}/retention/releases/${release1Id}?entity=${entity}`)
    await expect(page.getByTestId('receipt-status')).toHaveText('Received in full')
    await expect(page.getByTestId('release-held-after').locator('dd')).toHaveText(gbp(figures.retention_held_after_release_1_minor))
    await expect(page.getByRole('list', { name: 'Receipts of the release invoice' })).toContainText(receiptNumber)
  })

  let release2Id = 0
  await test.step(`C-J5: emma.whitfield prepares ${release2.certificate} (making good defects), james.holloway approves, the journal is posted on ${release2.certificate_date}`, async () => {
    await as(D6_USERS.arOfficer)
    release2Id = await prepareReleaseUi(page, entity, tiu.id, 'making_good_defects', release2, { heldMinor: figures.retention_held_after_release_1_minor, releaseMinor: figures.release_2_2027_11_22_minor }, functional, fmt)
    await expectSegregation(page, `retention release ${release2.certificate}`, `/retention-releases/${release2Id}/approve`)
    await as(D6_USERS.financeManager)
    await page.goto(`/projects/${tiu.id}/retention/releases/${release2Id}?entity=${entity}`)
    await approveReleaseUi(page, release2, figures.retention_held_after_release_2_minor, functional, fmt)
    await expectGlJournal(page, journalC5, { fmt, functional, sourceNumber: release2.release_invoice })
    await expectJournalReferences(page, release2.release_invoice, journalC5.lines.length)
    await shot('04-journal-c-j5')
  })

  await test.step(`C-J6: emma.whitfield records the receipt of ${release2.release_invoice} dated ${release2.received_date}, richard.ashworth approves it`, async () => {
    const receiptNumber = await receiveReleaseUi(page, entity, release2.received_date, figures.release_2_2027_11_22_minor, release2.release_invoice, { code: c.inputs.customer.code, reference: `THAMESIDE RELEASE ${release2.certificate}` }, functional, fmt, as)
    await page.locator('a[href*="/gl/journals/"]').first().click()
    await expectGlJournal(page, journalC6, { fmt, functional, sourceNumber: receiptNumber })
    await shot('05-journal-c-j6')
  })

  await test.step('the whole retention story: held is nil, both tranches are released and received, cash received for the invoice is the bar total, ledger 1100 and 1110 are clear', async () => {
    await as(D6_USERS.controller)
    await openRetention(page, entity, tiu.id, demoDate)
    await expectSchedule(
      page,
      {
        heldMinor: figures.retention_held_after_release_2_minor,
        dueAfterYearMinor: 0,
        tranches: [
          { amountMinor: figures.release_1_2026_11_20_minor, status: 'Released' },
          { amountMinor: figures.release_2_2027_11_22_minor, status: 'Released' },
        ],
      },
      functional,
      fmt,
    )
    const releases = page.getByTestId('retention-releases').locator('tbody tr')
    await expect(releases).toHaveCount(2)
    for (const [index, release] of [release1, release2].entries()) {
      await expect(releases.nth(index)).toContainText(release.certificate)
      await expect(releases.nth(index)).toContainText(release.release_invoice)
      await expect(releases.nth(index)).toContainText(shownDate(release.certificate_date))
      await expect(releases.nth(index)).toContainText('Received in full')
    }
    await shot('06-schedule-after-release-2')
    await expectNoSeriousAxe(page, testInfo, 'd6-retention-final-schedule')

    const company = await companyIdOf(await apiAs(BASE_URL, D6_USERS.controller), entity)
    const ledger = await apiGet<{ entries: { debit_minor: number; credit_minor: number }[]; closing_balance_minor: number }>(page, `/ledger?company_id=${company}&account_code=${BANK}`)
    expect(
      ledger.entries.reduce((total, entry) => total + entry.debit_minor, 0),
      'total cash received for the invoice (bank receipts: C-J2, C-J4 and C-J6)',
    ).toBe(figures.total_cash_received_for_invoice_minor)
    for (const [account, expected] of [
      [BANK, figures.total_cash_received_for_invoice_minor],
      [DEBTORS, figures.trade_debtor_inv_uk_1195_after_receipt_minor],
      [RETENTION, figures.retention_held_after_release_2_minor],
    ] as const) {
      await page.goto(`/gl/ledger?entity=${entity}&account=${account}&to=${demoDate}`)
      await expect(page.getByRole('heading', { level: 2, name: new RegExp(account) })).toBeVisible()
      await settled(page)
      const closing = page.locator('dt', { hasText: 'Closing balance' }).locator('xpath=following-sibling::dd[1]')
      await expect(closing, `ledger ${account} closing balance`).toContainText(gbp(expected))
    }
    // Each release invoice is a customer invoice for the release, paid in full.
    for (const [release, minor] of [[release1, figures.release_1_2026_11_20_minor], [release2, figures.release_2_2027_11_22_minor]] as const) {
      await page.goto(`/ar/invoices?entity=${entity}`)
      await page.getByRole('link', { name: release.release_invoice, exact: true }).click()
      await expect(page.getByTestId('invoice-number')).toHaveText(release.release_invoice)
      await expect(page.getByTestId('gross')).toHaveText(gbp(minor))
      await expect(page.getByTestId('outstanding')).toHaveText(gbp(0))
    }
    // C-J1 and C-J2 were posted once and not touched again.
    const journals = await journalRows(await apiAs(BASE_URL, D6_USERS.controller), entity)
    expect(journals.filter((journal) => journal.description.includes(c.inputs.invoice.id) || journal.source_reference === c.inputs.invoice.id)).toHaveLength(1)
  })
})
