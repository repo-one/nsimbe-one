import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { expect, test } from '@playwright/test'
import {
  decide,
  detailValue,
  expectGlJournal,
  expectResult,
  field,
  forcePost,
  idFromUrl,
  moneyFormatter,
  openFromApprovals,
  shownDate,
  signInAs,
  switchUser,
} from './support/d3'
import {
  BEFORE_ADJUSTMENTS,
  D4_USERS,
  MAPPING_NAME,
  STATEMENT_REFERENCE,
  amountText,
  apiAs,
  barD,
  expectAdjustmentLines,
  expectFigures,
  expectJournalBankRefs,
  fullNameOf,
  ledgerLine,
  postLedgerSide,
  requireDayThreeBankLinesOnly,
  rowNumberOf,
  rowWith,
  statementCsv,
  statementRow,
} from './support/d4'
import { apiGet, evidenceShot, expectNoSeriousAxe, goToNavLink, settled } from './support/helpers'
import { journalOf, loadScenarioA } from './support/scenarios'

/**
 * Bar scenario D (bank reconciliation exception) and the bank part of scenario A, end to end in the real UI.
 * Every figure, identifier, date, reason and journal line is read from scenario-D.yaml (and scenario-A/G/H.yaml for the
 * ledger side and BT-1005); nothing is copied here. Runs once per run, in desktop-1920, after the Day 2 and Day 3
 * journeys (10, 12, 13, 14): the ledger side of D sits on their A-J2, B-J2 and C-J2 journals.
 *
 * Set-up through the API (an input, not the journey under test): the opening balances, L1/L2/L3/L8/L9 and the G-J2
 * stand-in. The journey proper is in the UI: harriet.lowe imports the CSV and reconciles, richard.ashworth approves the
 * two adjustment journals and signs off.
 */
const bar = barD()
const entity = bar.entity
const account = bar.inputs.account
const [journalD1, journalD2] = [journalOf(bar.expected.journals, 'D-J1'), journalOf(bar.expected.journals, 'D-J2')]
const a = loadScenarioA()
const journalA2 = journalOf(a.expected.journals, 'A-J2')
const names: Record<string, string> = {}

test('bar D: import, reconcile, adjust, sign off a bank statement (and A: BT-1005 matched to PAY-UK-3310)', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-1920', 'Bar journeys run once per run, in the desktop-1920 project (the database is shared by all projects)')
  test.setTimeout(600_000)
  const baseURL = testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174'
  const shot = (name: string) => evidenceShot(page, `d4-d-${name}`)
  let fmt: (minor: number, code: string) => string = () => ''
  let functional = ''
  const as = async (username: string) => {
    await switchUser(page, username)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    names[username] = await fullNameOf(page)
  }
  const gbp = (minor: number) => fmt(minor, functional)
  let reconciliationId = 0
  let sessionNumber = ''
  const duplicateRows = bar.inputs.statement.rows.filter((row, index) => bar.inputs.statement.rows.findIndex((other) => other.bank_txn_id === row.bank_txn_id) < index)
  const nonDuplicateCount = bar.inputs.statement.rows.length - duplicateRows.length

  await test.step('ordering guard: before D, MCUK ledger 1010 holds exactly the A-J2, B-J2 and C-J2 lines', async () => {
    const richard = await apiAs(baseURL, D4_USERS.financialController)
    try {
      await requireDayThreeBankLinesOnly(richard, entity)
    } finally {
      await richard.dispose()
    }
  })

  await test.step('ledger side through the API: opening balances (H), L1 L2 L3 L8 L9 (H) and the G-J2 stand-in (G)', async () => {
    await postLedgerSide(baseURL, entity)
    const richard = await apiAs(baseURL, D4_USERS.financialController)
    try {
      const companies = await richard.get<{ id: number; code: string }[]>('/companies')
      const company = companies.find((candidate) => candidate.code === entity)
      const ledger = await richard.get<{ closing_balance_minor: number }>(`/ledger?company_id=${company?.id}&account_code=${account.ledger_account}&date_to=${account.statement_period_end}`)
      const before = bar.expected.figures.find((row) => row.figure.startsWith('Ledger balance before adjustments'))
      expect(ledger.closing_balance_minor, 'ledger 1010 at the statement end, before adjustments').toBe(before?.minor)
    } finally {
      await richard.dispose()
    }
  })

  await test.step('harriet.lowe opens Banking and Reconciliation: BA-UK-GBP-01 and its ledger balance', async () => {
    await signInAs(page, D4_USERS.reconciler)
    names[D4_USERS.reconciler] = await fullNameOf(page)
    const formatter = await moneyFormatter(page, entity)
    fmt = formatter.fmt
    functional = formatter.functional
    await goToNavLink(page, 'Banking and Reconciliation')
    await expect(page.getByRole('heading', { level: 1, name: 'Bank accounts' })).toBeVisible()
    await settled(page)
    const accounts = page.getByRole('region', { name: `${entity} bank accounts` })
    const row = rowWith(accounts, account.bank_account)
    await expect(row).toHaveCount(1)
    await expect(row).toContainText(account.ledger_account)
    const before = bar.expected.figures.find((figure) => figure.figure.startsWith('Ledger balance before adjustments'))
    await expect(row).toContainText(gbp(before?.minor ?? NaN))
    await expect(row).toContainText('Not yet reconciled')
    await expect(page.getByText('synthetic demonstration data', { exact: false }).first()).toBeVisible()
    await shot('01-bank-accounts')
    await expectNoSeriousAxe(page, testInfo, 'd4-d-bank-accounts')
  })

  await test.step('Statements: empty, then Import a statement; the CSV is generated from the YAML rows', async () => {
    await page.getByRole('navigation', { name: 'Banking and Reconciliation sections' }).getByRole('link', { name: 'Statements', exact: true }).click()
    await expect(page.getByRole('heading', { level: 1, name: 'Statements' })).toBeVisible()
    await expect(page.getByText(`No statements imported in ${entity} yet`)).toBeVisible()
    await page.getByRole('link', { name: 'Import a statement' }).click()
    await expect(page.getByRole('heading', { level: 1, name: 'Import a statement' })).toBeVisible()
    await settled(page)

    const directory = mkdtempSync(path.join(tmpdir(), 'nsimbe-d4-statement-'))
    const file = path.join(directory, 'mcuk-gbp-2026-10.csv')
    const csv = statementCsv()
    expect(csv.split('\n')[0]).toBe('Transaction ID,Date,Reference,Amount')
    writeFileSync(file, csv, 'utf8')

    const accountSelect = field(page, 'Bank account')
    const option = accountSelect.locator('option', { hasText: `${account.bank_account} - ` })
    await expect(option).toHaveCount(1)
    await accountSelect.selectOption((await option.getAttribute('value')) ?? '')
    const mappingSelect = field(page, 'CSV mapping')
    await expect(mappingSelect.locator('option', { hasText: MAPPING_NAME })).toHaveCount(1)
    await mappingSelect.selectOption({ label: MAPPING_NAME })
    await field(page, 'Statement reference').fill(STATEMENT_REFERENCE)
    await field(page, 'Period start').fill(account.statement_period_start)
    await field(page, 'Period end').fill(account.statement_period_end)
    await field(page, 'Opening balance').fill(amountText(bar.inputs.opening_balances.bank_statement_balance_minor))
    await field(page, 'Closing balance').fill(amountText(bar.inputs.statement.stated_closing_balance_minor))
    await field(page, 'Statement file (CSV)').setInputFiles(file)
    await expect(page.getByTestId('file-summary')).toContainText('mcuk-gbp-2026-10.csv')
    await shot('02-import-form')
    // Import is not offered before a preview.
    await expect(page.getByRole('button', { name: 'Import statement' })).toHaveCount(0)
    await page.getByRole('button', { name: 'Preview', exact: true }).click()

    await expect(page.getByTestId('preview-counts')).toContainText(`${bar.inputs.statement.rows.length} rows read, ${duplicateRows.length} duplicate excluded (R0), 0 row errors.`)
    const preview = page.getByTestId('preview-rows')
    await expect(preview.locator('tbody tr')).toHaveCount(bar.inputs.statement.rows.length)
    for (const duplicate of duplicateRows) {
      const first = bar.inputs.statement.rows.findIndex((row) => row.bank_txn_id === duplicate.bank_txn_id) + 1
      const row = preview.locator('tbody tr').nth(rowNumberOf(duplicate.row) - 1)
      await expect(row, `${duplicate.row} is flagged as a duplicate`).toContainText(`Duplicate of row ${first} (R0)`)
      await expect(row).toContainText(duplicate.bank_txn_id)
    }
    await expect(preview.locator('tbody tr', { hasText: 'Row is fine' })).toHaveCount(nonDuplicateCount)
    await expect(page.getByTestId('balance-check')).toHaveText(
      `Opening ${gbp(bar.inputs.opening_balances.bank_statement_balance_minor)} + ${nonDuplicateCount} rows = ${gbp(bar.inputs.statement.stated_closing_balance_minor)}, agrees to the stated closing balance`,
    )
    await expect(page.getByRole('button', { name: 'Import statement' })).toBeEnabled()
    await shot('03-import-preview')
    await expectNoSeriousAxe(page, testInfo, 'd4-d-import-preview')

    await page.getByRole('button', { name: 'Import statement' }).click()
    await expect(page.getByTestId('import-result')).toContainText(`${STATEMENT_REFERENCE}: ${bar.inputs.statement.rows.length} rows imported, ${duplicateRows.length} duplicate excluded.`)
    await shot('04-statement-imported')
    await page.getByRole('button', { name: `Start reconciliation for ${STATEMENT_REFERENCE}` }).click()
    await expect(page).toHaveURL(/\/bank\/reconciliations\/\d+/)
    reconciliationId = idFromUrl(page, 'reconciliations')
    await expect(page.getByRole('status').filter({ hasText: 'Matching has run.' })).toBeVisible()
    sessionNumber = (await page.locator('#session-heading .code').innerText()).trim()
  })

  await test.step('workspace: 5 auto pairs (R1), 2 proposals (R2), duplicate, fees, unidentified, timing items', async () => {
    await settled(page)
    const matches = page.getByRole('region', { name: 'Matches', exact: true })
    await expect(rowWith(matches, 'Auto match (R1)')).toHaveCount(bar.expected.auto_matches.length)
    for (const [statement, ledger] of bar.expected.auto_matches) {
      const s = statementRow(statement)
      const l = ledgerLine(ledger)
      await expect(rowWith(matches, 'Auto match (R1)', (s.bank_txn_id), l.reference), `${statement} ↔ ${ledger} (${s.bank_txn_id} ↔ ${l.reference})`).toHaveCount(1)
    }
    const statementRows = page.getByTestId('statement-rows')
    const ledgerLines = page.getByTestId('ledger-lines')
    await expect(statementRows.locator('tbody tr')).toHaveCount(bar.inputs.statement.rows.length)
    await expect(ledgerLines.locator('tbody tr')).toHaveCount(bar.inputs.ledger_lines.length)
    for (const [statement, ledger] of bar.expected.auto_matches) {
      await expect(rowWith(statementRows, (statementRow(statement).bank_txn_id)).first()).toContainText('Matched R1')
      await expect(rowWith(ledgerLines, ledgerLine(ledger).reference)).toContainText('Matched R1')
    }
    const duplicate = bar.expected.duplicates_excluded[0]
    if (!duplicate) throw new Error('The bar has no duplicate')
    await expect(statementRows.locator('tbody tr').nth(rowNumberOf(duplicate.statement_row) - 1)).toContainText('Duplicate – excluded')
    await expect(page.getByRole('region', { name: 'Duplicate import', exact: true })).toContainText(duplicate.bank_txn_id)

    const proposals = page.getByRole('region', { name: 'Reference mismatch', exact: true })
    await expect(proposals.locator('tbody tr')).toHaveCount(bar.expected.reference_mismatches.length)
    for (const mismatch of bar.expected.reference_mismatches) {
      const row = rowWith(proposals, statementRow(mismatch.statement_row).bank_txn_id, shownDate(ledgerLine(mismatch.ledger_id).date))
      await expect(row, `${mismatch.statement_row} / ${mismatch.ledger_id} is proposed by R2`).toHaveCount(1)
      await expect(row).toContainText('R2')
      await expect(row).toContainText('Open')
      await expect(row.getByRole('button', { name: `Confirm match for row ${rowNumberOf(mismatch.statement_row)}`, exact: true })).toBeVisible()
    }
    for (const fee of bar.expected.bank_fees) await expect(rowWith(page.getByRole('region', { name: 'Bank fee', exact: true }), fee.bank_txn_id)).toContainText('R3')
    for (const item of bar.expected.unmatched_bank) await expect(rowWith(page.getByRole('region', { name: 'Unmatched bank item', exact: true }), item.bank_txn_id)).toContainText('R4')
    for (const item of bar.expected.unpresented_payments) {
      await expect(rowWith(page.getByRole('region', { name: 'Unpresented payment', exact: true }), ledgerLine(item.ledger_id).reference)).toContainText('Timing difference')
    }
    for (const item of bar.expected.deposits_in_transit) {
      await expect(rowWith(page.getByRole('region', { name: 'Deposit in transit', exact: true }), ledgerLine(item.ledger_id).reference)).toContainText('Timing difference')
    }
    await expectFigures(page, fmt, functional, BEFORE_ADJUSTMENTS)
    await expect(page.getByTestId('signoff-blockers')).toBeVisible()
    await shot('05-workspace-after-matching')
    await expectNoSeriousAxe(page, testInfo, 'd4-d-workspace-matched')
  })

  await test.step('A (bank part): BT-1005 is matched by R1 to PAY-UK-3310 with difference 0', async () => {
    const statementLine = a.inputs.bank_statement_line
    const figure = a.expected.figures.bank_reconciliation_bt_1005
    const sRow = rowWith(page.getByTestId('statement-rows'), (statementLine.id))
    await expect(sRow).toContainText('Matched R1')
    await expect(sRow).toContainText(gbp(Math.abs(statementLine.amount_minor)))
    const lRow = rowWith(page.getByTestId('ledger-lines'), figure.matched_to)
    await expect(lRow).toContainText('Matched R1')
    await expect(lRow).toContainText(gbp(Math.abs(statementLine.amount_minor)))
    await expect(lRow, 'the ledger line shows the bank transaction that cleared it').toContainText(statementLine.id)
    await expect(rowWith(page.getByRole('region', { name: 'Matches', exact: true }), 'Auto match (R1)', statementLine.id, figure.matched_to)).toHaveCount(1)
    const rec = await apiGet<{ rows: { bank_txn_id: string; amount_minor: number }[]; ledger_lines: { reference: string | null; amount_minor: number; bank_ref: string | null }[] }>(page, `/reconciliations/${reconciliationId}`)
    const bank = rec.rows.find((row) => row.bank_txn_id === statementLine.id)
    const ledger = rec.ledger_lines.find((line) => line.reference === figure.matched_to)
    expect(bank?.amount_minor).toBe(statementLine.amount_minor)
    expect((bank?.amount_minor ?? NaN) - (ledger?.amount_minor ?? NaN), 'difference of the BT-1005 match').toBe(figure.difference_minor)
    expect(ledger?.bank_ref).toBe(statementLine.id)
    await rowWith(page.getByRole('region', { name: 'Matches', exact: true }), statementLine.id).scrollIntoViewIfNeeded()
    await shot('06-bt-1005-matched-to-pay-uk-3310')
  })

  await test.step('harriet.lowe confirms the two proposals with the reasons from the YAML', async () => {
    for (const wanted of bar.inputs.manual_matches.matches) {
      const row = rowNumberOf(wanted.statement_row)
      await page.getByRole('button', { name: `Confirm match for row ${row}`, exact: true }).click()
      const dialog = page.getByRole('dialog', { name: 'Confirm proposed match' })
      await expect(dialog).toBeVisible()
      await expect(dialog).toContainText(statementRow(wanted.statement_row).reference)
      await expect(dialog).toContainText(shownDate(ledgerLine(wanted.ledger_id).date).replace(/^0/, ''))
      await field(dialog, 'Reason').fill(wanted.reason)
      await shot(`07-confirm-proposal-${wanted.statement_row}`)
      await dialog.getByRole('button', { name: 'Confirm match', exact: true }).click()
      await expect(page.getByRole('dialog')).toHaveCount(0)
      await expectResult(page, 'Proposed match confirmed as a manual match.')
    }
    const matches = page.getByRole('region', { name: 'Matches', exact: true })
    for (const wanted of bar.inputs.manual_matches.matches) {
      const row = rowWith(matches, 'Confirmed proposal (R2)', statementRow(wanted.statement_row).bank_txn_id)
      await expect(row).toHaveCount(1)
      await expect(row).toContainText(wanted.reason)
      await expect(row).toContainText(names[D4_USERS.reconciler] ?? '')
      await expect(row).toContainText('Active')
    }
    await expect(page.getByRole('region', { name: 'Reference mismatch', exact: true }).locator('tbody tr', { hasText: 'Resolved' })).toHaveCount(bar.expected.reference_mismatches.length)
    await shot('08-proposals-confirmed')
  })

  await test.step('harriet.lowe proposes the bank charges journal (D-J1) and the suspense journal (D-J2): the lines are shown first', async () => {
    for (const [label, buttonName, expected] of [
      ['bank charges', 'Propose bank charges journal', journalD1],
      ['suspense', 'Propose suspense journal', journalD2],
    ] as const) {
      await page.getByRole('button', { name: buttonName, exact: true }).click()
      const dialog = page.getByRole('dialog', { name: buttonName })
      await expect(dialog).toBeVisible()
      await expectAdjustmentLines(dialog.getByRole('region', { name: 'Journal lines that will be prepared' }), expected, fmt, functional)
      await expect(dialog.getByTestId('proposal-total')).toContainText(`Total ${gbp(expected.totals.dr_functional_minor)} debit and ${gbp(expected.totals.cr_functional_minor)} credit`)
      await expect(dialog).toContainText(shownDate(expected.gl_date))
      await shot(`09-propose-${label.replace(' ', '-')}`)
      await dialog.getByRole('button', { name: 'Prepare journal for approval', exact: true }).click()
      await expect(page.getByRole('dialog')).toHaveCount(0)
      await expectResult(page, label === 'suspense' ? 'Suspense journal prepared for approval.' : 'Bank charges journal prepared for approval.')
    }
    const articles = page.getByRole('article')
    await expect(articles).toHaveCount(2)
    await expectAdjustmentLines(page.getByRole('region', { name: 'Lines of the bank charges journal' }), journalD1, fmt, functional)
    await expectAdjustmentLines(page.getByRole('region', { name: 'Lines of the unidentified items to suspense journal' }), journalD2, fmt, functional)
    for (const article of await articles.all()) {
      await expect(article).toContainText('Awaiting approval')
      await expect(article).toContainText(names[D4_USERS.reconciler] ?? '')
    }
    // Segregation of duties in the UI and at the server: the preparer cannot approve, and sign-off is not yet possible.
    await expect(page.getByRole('button', { name: 'Approve and post' })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Sign off', exact: true })).toHaveCount(0)
    const rec = await apiGet<{ adjustments: { id: number }[] }>(page, `/reconciliations/${reconciliationId}`)
    expect(rec.adjustments).toHaveLength(2)
    for (const adjustment of rec.adjustments) {
      const refused = await forcePost(page, `/reconciliations/${reconciliationId}/adjustments/${adjustment.id}/approve`)
      expect(refused.status, 'the preparer approving their own adjustment').toBe(403)
      expect(refused.code, 'the reconciler holds no approve right, so the permission check answers first').toBe('forbidden')
    }
    expect((await forcePost(page, `/reconciliations/${reconciliationId}/submit`)).status, 'submitting while adjustments are pending').toBe(409)
    await shot('10-adjustments-prepared-sod')
  })

  await test.step('richard.ashworth approves both adjustment journals from his Approvals queue', async () => {
    await as(D4_USERS.financialController)
    await openFromApprovals(page, entity, sessionNumber)
    await expect(page).toHaveURL(new RegExp(`/bank/reconciliations/${reconciliationId}`))
    await settled(page)
    for (const [name, expected] of [
      [/^Bank charges journal \d+$/, journalD1],
      [/^Unidentified items to suspense journal \d+$/, journalD2],
    ] as const) {
      const article = page.getByRole('article', { name })
      await expect(article).toContainText(names[D4_USERS.reconciler] ?? '')
      await article.getByRole('button', { name: 'Approve and post', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: 'Approve and post journal' })
      await expect(dialog).toBeVisible()
      await expectAdjustmentLines(dialog.getByRole('region', { name: 'Journal lines to be posted' }), expected, fmt, functional)
      await shot(`11-approve-${expected.id.toLowerCase()}`)
      await dialog.getByRole('button', { name: 'Approve and post', exact: true }).click()
      await expect(page.getByRole('dialog')).toHaveCount(0)
      await expectResult(page, 'Journal approved and posted.')
    }
    for (const [name, expected] of [
      [/^Bank charges journal \d+$/, journalD1],
      [/^Unidentified items to suspense journal \d+$/, journalD2],
    ] as const) {
      const article = page.getByRole('article', { name })
      await expect(article).toContainText('Posted')
      await expect(article).toContainText(shownDate(expected.gl_date))
      await expect(article).toContainText(names[D4_USERS.financialController] ?? '')
    }
    await expectFigures(page, fmt, functional, new Set(['Adjusted ledger balance', 'Reconciled bank balance', 'Unreconciled difference']))
    await expect(page.getByTestId('signoff-ready')).toBeVisible()
    await shot('12-adjustments-posted')
  })

  await test.step('harriet.lowe submits for sign-off; the reconciler has no sign-off button', async () => {
    await as(D4_USERS.reconciler)
    await page.goto(`/bank/reconciliations/${reconciliationId}?entity=${entity}`)
    await expect(page.locator('#session-heading')).toContainText(sessionNumber)
    await settled(page)
    await expect(page.getByTestId('signoff-ready')).toBeVisible()
    await decide(page, 'Submit for sign-off', 'Submit for sign-off', 'Submit for sign-off')
    await expectResult(page, `${sessionNumber} submitted for sign-off.`)
    await expect(page.getByRole('button', { name: 'Sign off', exact: true })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Reject sign-off', exact: true })).toHaveCount(0)
    await expect(detailValue(page, 'Submitted by')).toContainText(names[D4_USERS.reconciler] ?? '')
    const refused = await forcePost(page, `/reconciliations/${reconciliationId}/sign-off`)
    expect(refused.status, 'the preparer signing off').toBe(403)
    expect(refused.code, 'the reconciler holds no approve right, so the permission check answers first').toBe('forbidden')
    await shot('13-submitted-sod')
  })

  await test.step('richard.ashworth signs off, naming the unreconciled difference in the confirmation', async () => {
    await as(D4_USERS.financialController)
    await openFromApprovals(page, entity, sessionNumber)
    await expect(page).toHaveURL(new RegExp(`/bank/reconciliations/${reconciliationId}`))
    await settled(page)
    const difference = bar.expected.figures.find((figure) => figure.figure.startsWith('Unreconciled difference'))
    await page.getByRole('button', { name: 'Sign off', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: 'Sign off reconciliation' })
    await expect(dialog).toBeVisible()
    await expect(dialog).toContainText(`The unreconciled difference is ${gbp(difference?.minor ?? NaN)}`)
    await shot('14-sign-off-confirmation')
    await dialog.getByRole('button', { name: 'Sign off', exact: true }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expectResult(page, `${sessionNumber} signed off and closed.`)
  })

  await test.step('the closed reconciliation: all 14 figures of the bar, read-only, with who prepared and signed off', async () => {
    await page.reload()
    await settled(page)
    await expect(page.getByTestId('closed-note')).toContainText('closed and read-only')
    await expect(page.getByTestId('closed-note')).toContainText(names[D4_USERS.reconciler] ?? '')
    await expect(page.getByTestId('closed-note')).toContainText(names[D4_USERS.financialController] ?? '')
    await expect(detailValue(page, 'Signed off by')).toContainText(names[D4_USERS.financialController] ?? '')
    await expect(page.getByText('These are the figures stored at sign-off.')).toBeVisible()
    const count = await expectFigures(page, fmt, functional)
    expect(count).toBe(bar.expected.figures.length)
    expect(count).toBe(14)
    await expect(page.getByTestId('figure-unreconciled_difference_minor')).toContainText('(reconciled)')
    // read-only: no action, no selection, no proposal
    await expect(page.getByRole('button', { name: /Submit for sign-off|Sign off|Reject sign-off|Run matching again|Approve and post|Undo match|Confirm match|Propose/ })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Create manual match' })).toHaveCount(0)
    await shot('15-closed-figures')

    const duplicate = bar.expected.duplicates_excluded[0]
    if (!duplicate) throw new Error('The bar has no duplicate')
    const dupRow = rowWith(page.getByRole('region', { name: 'Duplicate import', exact: true }), duplicate.bank_txn_id)
    await expect(dupRow).toContainText(`row ${rowNumberOf(duplicate.statement_row)}`)
    await expect(dupRow).toContainText('R0')
    await expect(dupRow).toContainText('Excluded')
    for (const fee of bar.expected.bank_fees) {
      const row = rowWith(page.getByRole('region', { name: 'Bank fee', exact: true }), fee.bank_txn_id)
      await expect(row).toContainText(gbp(Math.abs(fee.amount_minor)))
      await expect(row).toContainText('R3')
      await expect(row).toContainText('Resolved')
    }
    for (const item of bar.expected.unmatched_bank) {
      const row = rowWith(page.getByRole('region', { name: 'Unmatched bank item', exact: true }), item.bank_txn_id)
      await expect(row).toContainText(gbp(Math.abs(item.amount_minor)))
      await expect(row).toContainText('R4')
      await expect(row).toContainText('Resolved')
    }
    for (const item of bar.expected.unpresented_payments) {
      const row = rowWith(page.getByRole('region', { name: 'Unpresented payment', exact: true }), ledgerLine(item.ledger_id).reference)
      await expect(row).toContainText(gbp(Math.abs(item.amount_minor)))
      await expect(row).toContainText('Timing difference')
    }
    for (const item of bar.expected.deposits_in_transit) {
      const row = rowWith(page.getByRole('region', { name: 'Deposit in transit', exact: true }), ledgerLine(item.ledger_id).reference)
      await expect(row).toContainText(gbp(Math.abs(item.amount_minor)))
      await expect(row).toContainText('Timing difference')
    }
    for (const mismatch of bar.expected.reference_mismatches) {
      await expect(rowWith(page.getByRole('region', { name: 'Reference mismatch', exact: true }), (statementRow(mismatch.statement_row).bank_txn_id))).toContainText('Resolved')
    }
    // adjustments: their ledger lines are matched to the statement rows (match type adjustment)
    const matches = page.getByRole('region', { name: 'Matches', exact: true })
    for (const fee of bar.expected.bank_fees) await expect(rowWith(matches, 'Adjustment journal', fee.bank_txn_id)).toHaveCount(1)
    for (const item of bar.expected.unmatched_bank) await expect(rowWith(matches, 'Adjustment journal', item.bank_txn_id)).toHaveCount(1)
    await shot('16-closed-exceptions')
    await expectNoSeriousAxe(page, testInfo, 'd4-d-reconciliation-closed')
  })

  await test.step('D-J1 and D-J2 open from the journal links: every line, GL date, Posted, preparer and approver', async () => {
    for (const [name, expected, sourceLabel] of [
      [/^Bank charges journal \d+$/, journalD1, 'Bank charges'],
      [/^Unidentified items to suspense journal \d+$/, journalD2, 'Bank suspense'],
    ] as const) {
      await page.goto(`/bank/reconciliations/${reconciliationId}?entity=${entity}`)
      await settled(page)
      await page.getByRole('article', { name }).getByRole('link').first().click()
      await expectGlJournal(page, expected, { fmt, functional })
      await expectJournalBankRefs(page, expected, functional)
      await expect(page.getByTestId('journal-source')).toContainText(sourceLabel)
      await expect(detailValue(page, 'Prepared by')).toContainText(names[D4_USERS.reconciler] ?? '')
      await expect(detailValue(page, 'Approved by')).toContainText(names[D4_USERS.financialController] ?? '')
      await expect(detailValue(page, 'GL date')).toHaveText(shownDate(expected.gl_date))
      const preparer = await detailValue(page, 'Prepared by').innerText()
      const approver = await detailValue(page, 'Approved by').innerText()
      expect(preparer.split(',')[0], 'approver differs from preparer').not.toBe(approver.split(',')[0])
      await shot(`17-journal-${expected.id.toLowerCase()}`)
      await expectNoSeriousAxe(page, testInfo, `d4-d-journal-${expected.id.toLowerCase()}`)
    }
  })

  await test.step('A (bank part): the A-J2 1010 line carries bank_ref BT-1005 in the GL journal and in the ledger view; B-J2, C-J2 and G-J2 carry theirs', async () => {
    const statementLine = a.inputs.bank_statement_line
    await page.goto(`/gl/ledger?entity=${entity}&account=${account.ledger_account}&to=${account.statement_period_end}`)
    await expect(page.getByRole('heading', { level: 2, name: new RegExp(account.ledger_account) })).toBeVisible()
    await settled(page)
    const entries = page.getByRole('region', { name: `Ledger entries for ${account.ledger_account}` })
    await expect(entries.getByRole('columnheader', { name: 'Bank ref' })).toBeVisible()
    for (const [statement, ledger] of bar.expected.auto_matches) {
      const s = statementRow(statement)
      const row = rowWith(entries, (s.bank_txn_id))
      await expect(row, `${ledger} (${ledgerLine(ledger).reference}) carries bank_ref ${s.bank_txn_id}`).toHaveCount(1)
      await expect(row).toContainText(shownDate(ledgerLine(ledger).date))
    }
    for (const wanted of bar.inputs.manual_matches.matches) {
      await expect(rowWith(entries, (statementRow(wanted.statement_row).bank_txn_id))).toHaveCount(1)
    }
    const aRow = rowWith(entries, (statementLine.id))
    await expect(aRow).toContainText(gbp(Math.abs(statementLine.amount_minor)))
    await shot('18-ledger-1010-bank-refs')
    await aRow.getByRole('link').first().click()
    await expectGlJournal(page, journalA2, { fmt, functional })
    await expectJournalBankRefs(page, journalA2, functional)
    await shot('19-journal-a-j2-bank-ref')
  })

  await test.step('after sign-off: the bank account shows last reconciled to the period end and the adjusted ledger balance', async () => {
    await page.goto(`/bank/accounts?entity=${entity}`)
    await settled(page)
    const row = rowWith(page.getByRole('region', { name: `${entity} bank accounts` }), account.bank_account)
    await expect(row).toContainText(shownDate(account.statement_period_end))
    const adjusted = bar.expected.figures.find((figure) => figure.figure.startsWith('Adjusted ledger balance'))
    await expect(row).toContainText(gbp(adjusted?.minor ?? NaN))
    await page.goto(`/bank/reconciliations?entity=${entity}`)
    await settled(page)
    const list = rowWith(page.getByRole('region', { name: 'Reconciliations', exact: true }), sessionNumber)
    await expect(list).toContainText('Closed')
    await expect(list).toContainText(names[D4_USERS.financialController] ?? '')
    await shot('20-reconciliations-list')
  })

  await test.step('the suspense register holds the unidentified receipt (D-J2) as an open item', async () => {
    await page.goto(`/bank/suspense?entity=${entity}`)
    await settled(page)
    const item = bar.expected.unmatched_bank[0]
    if (!item) throw new Error('The bar has no unmatched bank item')
    const row = page.locator('tbody tr, li[data-testid="list-card"]').filter({ hasText: item.bank_txn_id })
    await expect(row).toHaveCount(1)
    await expect(row).toContainText(gbp(item.amount_minor))
    await expect(row).toContainText('Open')
    await shot('21-suspense-register')
  })
})
