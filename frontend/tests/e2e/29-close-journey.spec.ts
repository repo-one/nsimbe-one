import { createHash } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'
import { addDaysIso, decide, expectGlJournal, expectNoOverflow, field, forcePost, inputAmount, moneyFormatter, signInAs } from './support/d3'
import { MAPPING_NAME } from './support/d4'
import { barE, barH, expectH7, journalSpec, octoberPosted, postedJournalsEqual } from './support/d8'
import {
  D9_USERS,
  auditRoute,
  baseUrlOf,
  closeControls,
  closeFigure,
  closeH,
  closePageOf,
  closedWord,
  codesText,
  controlAccount,
  expectMeasuredApi,
  expectMeasuredOnScreen,
  hPeriod,
  journalCounts,
  kJ2Receipt,
  periodContaining,
  sessionOf,
  setOwner,
  textEvidence,
  trailOf,
  visit,
  type ApiAuditRow,
} from './support/d9'
import { loadScenarioD } from './support/scenarios'
import { apiLogin, evidenceShot, expectNoSeriousAxe, settled } from './support/helpers'

/**
 * Day 9 close journey, project `d9-close` (desktop-1920, ONCE) on the SHARED e2e database: the only place MCUK October changes (plan D1, "E2E ordering
 * rules"). All four viewport projects have run, so the database is H's `before_attempt_1` state (C0). In order: the EUR bank statement import
 * (Phase B adjustment 5), close attempt 1 blocked by exactly the YAML's failing controls with the measured values shown (C2, C1 and C8 on screen), the
 * auditor raises a finding linked to attempt 1, E-J1 is approved by a user other than its preparer and posted unchanged (C3), H-J5 is prepared by the
 * finance manager and approved by the controller and posted (C4, Phase B adjustment 6), close attempt 2 passes and October closes (C5, C8), the trail
 * (C9), and the finding is completed by its owner and closed by the auditor with a comment naming attempt 2 and an attachment.
 * Every figure, control id, name, condition, account and date is read from scenario-H.yaml (and E, D and the EUR contract) at run time.
 */
const h = barH()
const yaml = closeH()
const entity = h.entity
const sequence = yaml.inputs.close_sequence
const attempts = yaml.expected.close_attempts
const controls = closeControls()
const SYNTHETIC_TXN_ID = 'SYN-EUR-0001' // a synthetic bank transaction id, labelled as such (not a bar value)
const STATEMENT_REFERENCE = 'SYNTHETIC-MCUK-EUR-OCT' // a synthetic statement reference (not a bar value)

test.describe.configure({ mode: 'serial' })

interface Shared {
  companyId: number
  periodId: number
  periodName: string
  attempt1Id: number
  attempt2Id: number
  findingId: number
  findingRef: string
  revaluationId: number
  revaluationNumber: string
  suspenseId: number
  suspenseTxn: string
  hJ5JournalId: number
  eJ1JournalId: number
  names: Record<string, string>
  userIds: Record<string, number>
  startedAudit: number
}
const shared = {} as Shared

const shot = (page: Page, name: string) => evidenceShot(page, `d9-close-${name}`)

// eslint-disable-next-line no-empty-pattern -- Playwright requires the object pattern as the first parameter
test('C0: the shared database holds H before_attempt_1 exactly: the 23 posted journals, E-J1 proposed, no H-J5, no attempt, October open', async ({}, testInfo) => {
  test.setTimeout(300_000)
  const { api, companyId } = await sessionOf(baseUrlOf(testInfo), D9_USERS.closer, entity)
  try {
    const order = 'Spec 29 runs in project d9-close after the four viewport projects: npx playwright test --project=d9-close (its dependencies run first). An earlier spec left a non-bar October journal or changed October.'
    try {
      expect(sequence.before_attempt_1.posted, 'the YAML lists the 23 journals posted before attempt 1').toHaveLength(23)
      for (const id of sequence.before_attempt_1.posted) expect(await postedJournalsEqual(api, companyId, journalSpec(id)), `${id} is posted exactly once, equal to the YAML`).toHaveLength(1)
      expect((await octoberPosted(api, companyId)).length, 'no other posted journal is dated in October').toBe(sequence.before_attempt_1.posted.length)
      await expectH7(api, entity, 'C0')
    } catch (error) {
      throw new Error(`C0 failed: ${String(error)}\n${order}`, { cause: error })
    }
    const { period } = await hPeriod(api, entity)
    expect(period.status, 'FY2026/27 P01 is open').toBe('open')
    const close = await closePageOf(api, companyId, period.id)
    expect(close.attempts, 'no close has been attempted').toEqual([])
    expect(close.signoffs).toEqual([])
    // E-J1 (proposed_not_posted): journal pending approval, revaluation proposed.
    for (const id of sequence.before_attempt_1.proposed_not_posted) expect(await postedJournalsEqual(api, companyId, journalSpec(id)), `${id} is not posted`).toEqual([])
    for (const id of sequence.before_attempt_1.not_yet_created) expect(await postedJournalsEqual(api, companyId, journalSpec(id)), `${id} does not exist`).toEqual([])
    // The EUR statement does not exist yet (decision D4): CC3 needs the import below.
    const eurAccount = (await api.get<{ items: { id: number; code: string }[] }>(`/bank-accounts?company_id=${companyId}`)).items.find((account) => account.code === yaml.inputs.eur_bank_statement_account)
    expect(eurAccount, `${yaml.inputs.eur_bank_statement_account} exists`).toBeTruthy()
    const statements = (await api.get<{ items: { bank_account?: { id: number }; bank_account_id?: number }[] }>(`/bank-statements?company_id=${companyId}&bank_account_id=${eurAccount?.id}`)).items
    expect(statements, 'no statement of the EUR account has been imported').toHaveLength(0)
    shared.companyId = companyId
    shared.periodId = period.id
    shared.periodName = period.name
    shared.startedAudit = (await api.get<{ total: number }>(`/audit-logs?company_id=${companyId}&limit=1`)).total
    const people = (await api.get<{ items: { user_id: number; username: string; full_name: string }[] }>(`/access/users?company_id=${companyId}`)).items
    shared.names = Object.fromEntries(people.map((person) => [person.username, person.full_name]))
    shared.userIds = Object.fromEntries(people.map((person) => [person.username, person.user_id]))
  } finally {
    await api.dispose()
  }
})

test('EUR bank statement: imported for the YAML account with the YAML closing balance, through Day 4 import; it posts no journal', async ({ page }, testInfo) => {
  test.setTimeout(240_000)
  const baseURL = baseUrlOf(testInfo)
  const { api, companyId } = await sessionOf(baseURL, 'harriet.lowe', entity)
  try {
    const before = await journalCounts(api, companyId)
    const account = (await api.get<{ items: { id: number; code: string }[] }>(`/bank-accounts?company_id=${companyId}`)).items.find((candidate) => candidate.code === yaml.inputs.eur_bank_statement_account)
    if (!account) throw new Error('The EUR bank account is missing')
    const mapping = (await api.get<{ items: { id: number; name: string; col_bank_txn_id: string; col_date: string; col_reference: string; col_amount: string }[] }>(`/bank-accounts/${account.id}/mappings`)).items.find((candidate) => candidate.name === MAPPING_NAME)
    if (!mapping) throw new Error(`Mapping ${MAPPING_NAME} is missing`)
    // Opening = the 1020 EUR ledger balance at the day before the period, read through the API; one row = K-J2's EUR receipt; closing = the YAML.
    const dayBefore = addDaysIso(yaml.inputs.period.start, -1)
    const before30 = await periodContaining(api, companyId, dayBefore)
    const overview = await api.get<{ rows: { account: { code: string }; currency_code: string; gl_balance_minor: number }[] }>(`/balance-sheet-reconciliations?company_id=${companyId}&period_id=${before30.id}`)
    const row = overview.rows.find((candidate) => candidate.account.code === controlAccount('CC3'))
    expect(row?.currency_code, 'the EUR ledger account is read in euros').toBe('EUR')
    const opening = row?.gl_balance_minor ?? NaN
    const receipt = kJ2Receipt()
    expect(opening + receipt.amountMinor, 'opening plus the K-J2 receipt is the YAML closing balance').toBe(yaml.inputs.eur_bank_statement_closing_eur_minor)
    const csv = [
      [mapping.col_bank_txn_id, mapping.col_date, mapping.col_reference, mapping.col_amount].join(','),
      [SYNTHETIC_TXN_ID, receipt.date, `SYNTHETIC statement row for ${receipt.description} (K-J2)`.replaceAll(',', ';'), inputAmount(receipt.amountMinor)].join(','),
    ].join('\n')
    const body = {
      bank_account_id: account.id,
      mapping_id: mapping.id,
      statement_reference: STATEMENT_REFERENCE,
      period_start: yaml.inputs.period.start,
      period_end: yaml.inputs.eur_bank_statement_date,
      opening_balance: inputAmount(opening),
      closing_balance: inputAmount(yaml.inputs.eur_bank_statement_closing_eur_minor),
      file_name: 'mcuk-eur-2026-10-synthetic.csv',
      csv_text: csv,
    }
    await api.post('/bank-statements/preview', body)
    await api.post('/bank-statements', body, 201)
    expect(await journalCounts(api, companyId), 'the statement import posts no journal').toEqual(before)
  } finally {
    await api.dispose()
  }
  await visit(page, 'harriet.lowe', `/bank/statements?entity=${entity}`)
  await expect(page.getByText(STATEMENT_REFERENCE).first(), 'the imported statement is listed').toBeVisible()
  await shot(page, '01-eur-statement')
})

test('C1 and C2 on screen: the checklist is the YAML register; attempt 1 is blocked by exactly the YAML failing controls with the measured values shown', async ({ page }, testInfo) => {
  test.setTimeout(300_000)
  const baseURL = baseUrlOf(testInfo)
  const failing = attempts.attempt_1.failing_controls
  await signInAs(page, D9_USERS.closer)
  const { fmt, functional } = await moneyFormatter(page, entity)
  void fmt
  void functional
  const { api, companyId } = await sessionOf(baseURL, D9_USERS.closer, entity)
  try {
    // Before the attempt: the live checklist (C1: control id, name and pass condition equal the YAML; C2: the live statuses are the YAML's).
    await page.goto(auditRoute('close', entity, `period=${shared.periodId}`))
    await expect(page.getByRole('heading', { level: 2, name: `Status of ${shared.periodName}` })).toBeVisible()
    await settled(page)
    await expect(page.getByTestId('close-period-status')).toHaveText('Open')
    await expect(page.getByTestId('close-no-attempts')).toBeVisible()
    await expect(page.getByTestId('close-live-summary')).toContainText(`${failing.length} of 9 controls fail against the live ledger now: ${codesText(failing)}`)
    for (const control of controls) {
      const id = `close-control-${control.id}`
      await expect(page.getByTestId(`${id}-name`), `${control.id} name`).toHaveText(control.control)
      await expect(page.getByTestId(`${id}-condition`), `${control.id} pass condition`).toHaveText(control.pass_condition)
      await expect(page.getByTestId(`${id}-status`), `${control.id} live status`).toHaveText(failing.includes(control.id) ? 'Failed' : 'Passed')
    }
    expect(await page.locator('[data-testid^="close-control-"][data-testid$="-name"]').count(), 'exactly the nine YAML controls are listed').toBe(controls.length)
    const live = await closePageOf(api, companyId, shared.periodId)
    expect(live.evaluation.controls.map((control) => control.code), 'the nine controls in register order').toEqual(controls.map((control) => control.id))
    expect(live.evaluation.failing_controls, 'the live failing set').toEqual(failing)
    await shot(page, '02-close-before-attempt-1')
    await expectNoSeriousAxe(page, testInfo, 'd9-close-before-attempt-1')
    await expectNoOverflow(page, 'close page before attempt 1')

    // Attempt 1: the confirmation names the period; confirming stores the attempt and shows the blocked result.
    await decide(page, 'Attempt close', `Attempt to close ${shared.periodName} for ${entity}?`, 'Attempt close')
    const result = page.getByTestId('close-result')
    await expect(result).toBeVisible()
    await expect(result).toContainText('Close blocked (attempt 1)')
    await expect(result).toContainText(new RegExp(closeFigure('Close attempt 1'), 'i'))
    for (const code of failing) await expect(page.getByTestId('close-result-failing')).toContainText(code)
    await expect(page.getByTestId('close-result-failing').locator('li')).toHaveCount(failing.length)
    await expect(page.getByTestId('close-period-status'), 'the period stays open').toHaveText('Open')
    await expect(page.getByTestId('close-attempt-1-result')).toHaveText(attempts.attempt_1.result.replace(/^./, (c) => c.toUpperCase()))
    await expect(page.getByTestId('close-attempt-1-failing')).toHaveText(failing.join(', '))
    await shot(page, '03-attempt-1-blocked')
    await expectNoSeriousAxe(page, testInfo, 'd9-close-attempt-1-blocked')

    // Measured values on screen (checklist) and in the attempt history (stored with the attempt).
    for (const control of controls) await expectMeasuredOnScreen(page, `close-control-${control.id}`, control.id, 1, 'attempt 1 checklist')
    await page.getByTestId('close-attempt-1').locator('summary').click()
    for (const control of controls) {
      await expect(page.getByTestId(`close-attempt-1-control-${control.id}`)).toContainText(control.id)
      await expectMeasuredOnScreen(page, `close-attempt-1-control-${control.id}`, control.id, 1, 'attempt 1 history')
    }
    await shot(page, '04-attempt-1-measured')

    // API: the attempt and its nine results are stored.
    const stored = await closePageOf(api, companyId, shared.periodId)
    expect(stored.period.status, 'P01 stays open').toBe('open')
    expect(stored.attempts).toHaveLength(1)
    const attempt = stored.attempts[0]
    if (!attempt) throw new Error('No attempt stored')
    shared.attempt1Id = attempt.id
    expect(attempt.result, 'attempt 1 result').toBe(attempts.attempt_1.result)
    expect(attempt.failing_controls, 'failing controls, as a set and in register order').toEqual(failing)
    expect(attempt.controls.map((control) => control.code)).toEqual(controls.map((control) => control.id))
    for (const outcome of attempt.controls) {
      expect(outcome.passed, `${outcome.code} at attempt 1`).toBe(!failing.includes(outcome.code))
      expectMeasuredApi(outcome, 1, 'attempt 1')
    }
    // CC6 names E-J1's revaluation and its status; CC1 counted the 23 posted journals.
    const revaluations = (await api.get<{ items: { id: number; revaluation_number: string; status: string; revaluation_date: string }[] }>(`/fx-revaluations?company_id=${companyId}`)).items
    const revaluation = revaluations.find((item) => item.revaluation_date === barE().inputs.revaluation_date)
    if (!revaluation) throw new Error('E-J1 revaluation not found')
    shared.revaluationId = revaluation.id
    shared.revaluationNumber = revaluation.revaluation_number
    const cc6 = attempt.controls.find((control) => control.code === 'CC6')
    expect(cc6?.measured.revaluation_number, 'CC6 names E-J1\'s revaluation').toBe(revaluation.revaluation_number)
    expect(cc6?.measured.status, 'CC6 shows its status').toBe('proposed')
    await expect(page.getByTestId('close-control-CC6-measured-revaluation_number')).toHaveText(revaluation.revaluation_number)
    await expect(page.getByTestId('close-control-CC6-measured-status')).toHaveText('proposed')
    expect(attempt.controls.find((control) => control.code === 'CC1')?.measured.journals_checked, 'CC1 counted the posted journals of the period').toBe(sequence.before_attempt_1.posted.length)
    // C8 (row 1): the attempt history API/screen says what the YAML figures row says.
    expect(`${attempt.result} by ${codesText(attempt.failing_controls)}`.toLowerCase(), 'figures row "Close attempt 1"').toBe(closeFigure('Close attempt 1').toLowerCase())
    expect((await octoberPosted(api, companyId)).length, 'the blocked close posted nothing').toBe(sequence.before_attempt_1.posted.length)
  } finally {
    await api.dispose()
  }
})

test('the auditor raises a finding linked to attempt 1; its owner adds an action and responds; the auditor cannot respond and the owner cannot close', async ({ page }, testInfo) => {
  test.setTimeout(300_000)
  const baseURL = baseUrlOf(testInfo)
  const failingFirst = attempts.attempt_1.failing_controls[0] ?? ''
  const { api } = await sessionOf(baseURL, D9_USERS.auditor, entity)
  try {
    const register = await api.get<{ items: { id: number; code: string; name: string }[] }>(`/controls?company_id=${shared.companyId}`)
    const control = register.items.find((item) => item.code === failingFirst)
    if (!control) throw new Error(`Control ${failingFirst} is not in the register`)
    const controlId = control.id
    await visit(page, D9_USERS.auditor, auditRoute('findings', entity, `raise=1&close_attempt_id=${shared.attempt1Id}&control_id=${controlId}`))
    await expect(page.getByTestId('raise-links')).toContainText(`close attempt ${shared.attempt1Id}`)
    await field(page, 'Title').fill(`Close attempt 1 of ${shared.periodName} was blocked by ${codesText(attempts.attempt_1.failing_controls)}`)
    await field(page, 'Severity').selectOption('high')
    await field(page, 'Description').fill(`${closeFigure('Close attempt 1')}. Measured values are on the stored close attempt.`)
    await field(page, 'Recommendation').fill('Resolve the open items (approve the revaluation and clear the suspense item), then attempt the close again.')
    await setOwner(field(page, 'Owner'), shared.userIds[D9_USERS.fm] ?? 0)
    await expect(field(page, 'Linked control', false)).toHaveValue(String(controlId))
    await shot(page, '05-raise-finding')
    await expectNoSeriousAxe(page, testInfo, 'd9-raise-finding')
    await page.getByRole('button', { name: 'Raise the finding', exact: true }).click()
    await expect(page).toHaveURL(/[?&]finding=\d+/)
    shared.findingId = Number(new URL(page.url()).searchParams.get('finding'))
    const finding = await api.get<{ reference: string; status: string; close_attempt_id: number | null; control_id: number | null; owner: { id: number }; raised_by: { id: number } }>(`/audit-findings/${shared.findingId}`)
    shared.findingRef = finding.reference
    expect(finding.status).toBe('open')
    expect(finding.close_attempt_id, 'the finding is linked to attempt 1').toBe(shared.attempt1Id)
    expect(finding.control_id).toBe(controlId)
    expect(finding.owner.id).toBe(shared.userIds[D9_USERS.fm])
    await expect(page.getByTestId(`finding-${finding.reference}-status`)).toHaveText('Open')
    await expect(page.getByText(`Close attempt ${shared.attempt1Id}`).first()).toBeVisible()
    await shot(page, '06-finding-raised')
    // The auditor cannot respond (only the owner does).
    expect(await forcePost(page, `/audit-findings/${shared.findingId}/respond`), 'the auditor responding').toEqual({ status: 403, code: 'forbidden' })
  } finally {
    await api.dispose()
  }
  // The owner (finance manager) adds an action and responds.
  await visit(page, D9_USERS.fm, auditRoute('findings', entity, `finding=${shared.findingId}`))
  await expect(page.getByTestId(`finding-${shared.findingRef}-status`)).toHaveText('Open')
  await field(page, 'Action').fill('Approve the October revaluation and clear the suspense item through the existing screens, then ask for another close attempt.')
  await setOwner(field(page, 'Action owner'), shared.userIds[D9_USERS.fm] ?? 0)
  await field(page, 'Due date').fill(addDaysIso(yaml.inputs.period.end, 60))
  await page.getByRole('button', { name: 'Add the action', exact: true }).click()
  await expect(page.getByTestId('finding-actions')).toBeVisible()
  await decide(page, 'Respond to the finding', 'Respond to this finding?', 'Respond')
  await expect(page.getByTestId(`finding-${shared.findingRef}-status`)).toHaveText('Responded')
  // The owner cannot close the finding (findings.close is the auditor's alone).
  expect(await forcePost(page, `/audit-findings/${shared.findingId}/close`, { comment: 'The owner closing their own finding' }), 'the owner closing').toEqual({ status: 403, code: 'forbidden' })
  await shot(page, '07-finding-responded')
})

test('C3: E-J1 is refused to its preparer, approved by a different user and posted unchanged, line by line equal to scenario E', async ({ page }, testInfo) => {
  test.setTimeout(300_000)
  const baseURL = baseUrlOf(testInfo)
  const eJ1 = { ...journalSpec('E-J1'), status: barH().expected.journals[0]?.status ?? 'Posted' }
  // The preparer is refused: no Approve button, and the server answers 403 segregation_of_duties.
  await visit(page, D9_USERS.eJ1Preparer, `/treasury/revaluations/${shared.revaluationId}?entity=${entity}`)
  await expect(page.getByTestId('sod-note')).toContainText('You prepared this revaluation, so you cannot approve it')
  await expect(page.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
  expect(await forcePost(page, `/fx-revaluations/${shared.revaluationId}/approve`), 'the preparer approving').toEqual({ status: 403, code: 'segregation_of_duties' })
  await shot(page, '08-e-j1-preparer-refused')
  // A different user (the finance director) approves it.
  await visit(page, D9_USERS.eJ1Approver, `/treasury/revaluations/${shared.revaluationId}?entity=${entity}`)
  await decide(page, 'Approve', `Approve revaluation ${shared.revaluationNumber}?`, 'Approve and post')
  await expect(page.getByTestId('revaluation-status')).toHaveText(/posted/i)
  await settled(page)
  await shot(page, '09-e-j1-approved')
  const { fmt, functional } = await moneyFormatter(page, entity)
  await page.locator('a[href*="/gl/journals/"]').first().click()
  shared.eJ1JournalId = await expectGlJournal(page, eJ1, { fmt, functional })
  const { api, companyId } = await sessionOf(baseURL, D9_USERS.closer, entity)
  try {
    const detail = await api.get<{ status: string; total_debit_minor: number; total_credit_minor: number }>(`/fx-revaluations/${shared.revaluationId}`)
    expect(detail.status, 'revaluation status').toBe('posted')
    expect([detail.total_debit_minor, detail.total_credit_minor], 'E-J1 totals equal the YAML').toEqual([eJ1.totals.dr_functional_minor, eJ1.totals.cr_functional_minor])
    expect(await postedJournalsEqual(api, companyId, journalSpec('E-J1')), 'E-J1 is posted exactly once, equal to the YAML').toHaveLength(1)
  } finally {
    await api.dispose()
  }
  await shot(page, '10-e-j1-posted-journal')
})

test('C4: H-J5 is prepared by the finance manager, refused to its preparer, approved by the controller and posted; the BT-1004 suspense item is cleared', async ({ page }, testInfo) => {
  test.setTimeout(300_000)
  const baseURL = baseUrlOf(testInfo)
  const hJ5 = barH().expected.journals.find((journal) => journal.id === 'H-J5')
  const credit = hJ5?.lines.find((line) => line.side === 'Cr')
  if (!hJ5 || !credit) throw new Error('The YAML has no H-J5 credit line')
  const suspense = loadSuspenseTxn()
  shared.suspenseTxn = suspense
  await visit(page, D9_USERS.hJ5Preparer, `/bank/suspense?entity=${entity}`)
  await page.getByRole('button', { name: `Clear to account for ${suspense}`, exact: true }).click()
  const dialog = page.getByRole('dialog', { name: `Clear ${suspense} to an account` })
  await expect(dialog).toBeVisible()
  await field(dialog, 'Account to clear to').fill(credit.account)
  await field(dialog, 'GL date').fill(hJ5.gl_date)
  await field(dialog, 'Reason').fill(hJ5.description)
  await dialog.getByRole('button', { name: 'Prepare clearance', exact: true }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.locator('#main').getByRole('status').filter({ hasText: `Clearance of ${suspense} prepared for approval` })).toBeVisible()
  await shot(page, '11-h-j5-prepared')
  const { api, companyId } = await sessionOf(baseURL, D9_USERS.hJ5Preparer, entity)
  try {
    const items = (await api.get<{ items: { id: number; status: string; bank_transaction: { bank_txn_id: string } }[] }>(`/suspense-items?company_id=${companyId}`)).items
    const item = items.find((candidate) => candidate.bank_transaction.bank_txn_id === suspense)
    if (!item) throw new Error(`Suspense item ${suspense} not found`)
    shared.suspenseId = item.id
    expect(item.status).toBe('pending_clearance')
  } finally {
    await api.dispose()
  }
  // The preparer is refused: no Approve button, and the server refuses the approval.
  await expect(page.getByRole('button', { name: `Approve clearance of ${suspense}`, exact: true })).toHaveCount(0)
  const refused = await forcePost(page, `/suspense-items/${shared.suspenseId}/clearance/approve`)
  expect(refused.status, 'the preparer approving the clearance').toBe(403)
  expect(['forbidden', 'segregation_of_duties'], `refusal code ${refused.code}`).toContain(refused.code)
  // The controller approves.
  await visit(page, D9_USERS.hJ5Approver, `/bank/suspense?entity=${entity}`)
  await decide(page, `Approve clearance of ${suspense}`, 'Approve clearance', 'Approve clearance')
  await expect(page.locator('#main').getByRole('status').filter({ hasText: `Clearance of ${suspense} approved and posted` })).toBeVisible()
  await shot(page, '12-h-j5-approved')
  const { fmt, functional } = await moneyFormatter(page, entity)
  const sessionApi = await sessionOf(baseURL, D9_USERS.hJ5Approver, entity)
  try {
    const item = await sessionApi.api.get<{ status: string; clearance: { journal: { id: number } } }>(`/suspense-items/${shared.suspenseId}`)
    expect(item.status, 'the BT-1004 suspense item is cleared').toBe('cleared')
    shared.hJ5JournalId = item.clearance.journal.id
    await page.goto(`/gl/journals/${shared.hJ5JournalId}?entity=${entity}`)
    await expectGlJournal(page, hJ5, { fmt, functional })
    await expect(page.getByTestId('journal-source')).toContainText(/Suspense clearance/i)
    expect(await postedJournalsEqual(sessionApi.api, sessionApi.companyId, journalSpec('H-J5')), 'H-J5 is posted exactly once, equal to the YAML').toHaveLength(1)
    // Known difference B8-L-1: Day 4's clearance records bank_ref BT-1004 on both lines (the YAML's dimensions are empty). Recorded, not failed.
    const ledger = await sessionApi.api.get<{ entries: { journal_number: string | null; bank_ref: string | null }[] }>(`/ledger?company_id=${sessionApi.companyId}&account_code=${credit.account}`)
    const head = await sessionApi.api.get<{ journal_number: string | null }>(`/journals/${shared.hJ5JournalId}`)
    const entry = ledger.entries.find((candidate) => candidate.journal_number === head.journal_number)
    testInfo.annotations.push({ type: 'known-difference-B8-L-1', description: `H-J5 line on ${credit.account} carries bank_ref ${entry?.bank_ref ?? 'none'}; account, side, amount and date equal the YAML` })
  } finally {
    await sessionApi.api.dispose()
  }
  await shot(page, '13-h-j5-posted-journal')
})

test('C5 and C8 on screen: attempt 2 passes, October is Closed with who and when, every control shows the YAML measured values', async ({ page }, testInfo) => {
  test.setTimeout(300_000)
  const baseURL = baseUrlOf(testInfo)
  await visit(page, D9_USERS.closer, auditRoute('close', entity, `period=${shared.periodId}`))
  await expect(page.getByTestId('close-live-summary')).toContainText('Every one of the 9 controls passes against the live ledger now')
  for (const control of controls) await expect(page.getByTestId(`close-control-${control.id}-status`), `${control.id} live status`).toHaveText('Passed')
  for (const control of controls) await expectMeasuredOnScreen(page, `close-control-${control.id}`, control.id, 2, 'attempt 2 live checklist')
  await shot(page, '14-close-before-attempt-2')
  await decide(page, 'Attempt close', `Attempt to close ${shared.periodName} for ${entity}?`, 'Attempt close')
  const result = page.getByTestId('close-result')
  await expect(result).toContainText('Period closed (attempt 2)')
  const [figureResult = '', figureStatus = ''] = closeFigure('Close attempt 2').split(';').map((part) => part.trim())
  await expect(page.getByTestId('close-attempt-2-result'), 'figures row "Close attempt 2": passed').toHaveText(new RegExp(`^${figureResult}$`, 'i'))
  await expect(page.getByTestId('close-attempt-2-failing')).toHaveText('None')
  await expect(page.getByTestId('close-period-status'), 'figures row "Close attempt 2": the period status').toHaveText(new RegExp(`^${closedWord()}$`, 'i'))
  expect(figureStatus.toLowerCase(), 'the YAML figure names the period status').toContain(closedWord().toLowerCase())
  await expect(page.getByTestId('close-closed-banner')).toContainText(shared.names[D9_USERS.closer] ?? '')
  await expect(page.getByTestId('close-closed-banner')).toContainText(/ on \d/)
  await expect(page.getByTestId('close-signoffs')).toContainText(`Closed by ${shared.names[D9_USERS.closer]}`)
  await expect(page.getByRole('button', { name: 'Attempt close', exact: true }), 'a closed period offers no second close').toHaveCount(0)
  await shot(page, '15-attempt-2-closed')
  await expectNoSeriousAxe(page, testInfo, 'd9-close-attempt-2-closed')
  await page.getByTestId('close-attempt-2').locator('summary').click()
  for (const control of controls) await expectMeasuredOnScreen(page, `close-attempt-2-control-${control.id}`, control.id, 2, 'attempt 2 history')
  await expect(page.getByTestId('close-attempt-1-result'), 'attempt 1 stays in the history').toHaveText('Blocked')
  await expectNoOverflow(page, 'close page after attempt 2')

  const { api, companyId } = await sessionOf(baseURL, D9_USERS.closer, entity)
  try {
    const stored = await closePageOf(api, companyId, shared.periodId)
    expect(stored.attempts.map((attempt) => attempt.attempt_number)).toEqual([1, 2])
    const attempt = stored.attempts[1]
    if (!attempt) throw new Error('No attempt 2 stored')
    shared.attempt2Id = attempt.id
    expect(attempt.result, 'attempt 2 result').toBe(attempts.attempt_2.result)
    expect(attempt.failing_controls).toEqual([])
    for (const outcome of attempt.controls) {
      expect(outcome.passed, `${outcome.code} at attempt 2`).toBe(true)
      expectMeasuredApi(outcome, 2, 'attempt 2')
    }
    expect(attempt.controls.find((control) => control.code === 'CC1')?.measured.journals_checked, 'CC1 counted the 23 plus E-J1 and H-J5').toBe(sequence.before_attempt_1.posted.length + sequence.between_attempt_1_and_2.length)
    expect(stored.period.status, 'P01 status').toBe(closedWord().toLowerCase())
    expect(stored.period.closed_at, 'closed_at is set').toBeTruthy()
    expect(stored.signoffs).toHaveLength(1)
    expect(stored.signoffs[0]?.action).toBe('closed')
    expect(stored.signoffs[0]?.close_attempt_id).toBe(attempt.id)
    expect(stored.closed_by?.full_name).toBe(shared.names[D9_USERS.closer])
    expect(`${attempt.result}; period ${stored.period.status}`.toLowerCase(), 'figures row "Close attempt 2"').toBe(closeFigure('Close attempt 2').toLowerCase())
    expect(await journalCounts(api, companyId), 'the close posted nothing: 23 + E-J1 + H-J5').toMatchObject({ posted: sequence.before_attempt_1.posted.length + sequence.between_attempt_1_and_2.length })
  } finally {
    await api.dispose()
  }
})

test('C9: the audit trail lists attempt 1, E-J1 approve and post, H-J5 prepare, approve and clear, attempt 2 and the close sign-off, in order, with their actors', async ({ page }, testInfo) => {
  test.setTimeout(300_000)
  const baseURL = baseUrlOf(testInfo)
  const { api, companyId } = await sessionOf(baseURL, D9_USERS.auditor, entity)
  try {
    const name = (user: string) => shared.names[user]
    const period = await trailOf(api, companyId, 'financial_period', shared.periodId)
    const reval = await trailOf(api, companyId, 'fx_revaluation', shared.revaluationId)
    const suspense = await trailOf(api, companyId, 'suspense_item', shared.suspenseId)
    const merged = [...period, ...reval, ...suspense].sort((a, b) => a.id - b.id)
    const pick = (rows: ApiAuditRow[], action: RegExp, nth = 0) => rows.filter((row) => action.test(row.action))[nth]
    const steps: { label: string; row: ApiAuditRow | undefined; actor: string | undefined }[] = [
      { label: 'attempt 1', row: pick(merged, /^period_close\.attempted$/, 0), actor: name(D9_USERS.closer) },
      { label: 'E-J1 approved', row: pick(merged, /^fx_revaluation\.approved$/), actor: name(D9_USERS.eJ1Approver) },
      { label: 'E-J1 posted', row: pick(merged, /^fx_revaluation\.posted$/), actor: name(D9_USERS.eJ1Approver) },
      { label: 'H-J5 prepared', row: pick(merged, /^suspense_item\.prepared$/), actor: name(D9_USERS.hJ5Preparer) },
      { label: 'H-J5 approved', row: pick(merged, /^suspense_item\.approved$/), actor: name(D9_USERS.hJ5Approver) },
      { label: 'H-J5 cleared', row: pick(merged, /^suspense_item\.cleared$/), actor: name(D9_USERS.hJ5Approver) },
      { label: 'attempt 2', row: pick(merged, /^period_close\.attempted$/, 1), actor: name(D9_USERS.closer) },
      { label: 'close sign-off', row: pick(merged, /^period\.closed$/), actor: name(D9_USERS.closer) },
    ]
    for (const step of steps) {
      expect(step.row, `the trail has a row for ${step.label}`).toBeTruthy()
      expect(step.row?.actor?.full_name, `${step.label}: actor`).toBe(step.actor)
    }
    const ids = steps.map((step) => step.row?.id ?? 0)
    expect(ids, 'the steps are in the order they happened').toEqual([...ids].sort((a, b) => a - b))
    expect(new Set(ids).size, 'eight distinct rows').toBe(8)
    expect(pick(merged, /^period_close\.attempted$/, 0)?.detail?.failing_controls, 'attempt 1 row records the failing controls').toEqual(attempts.attempt_1.failing_controls)
    // Insert-only: the API offers no way to change or remove a row.
    for (const method of ['put', 'patch', 'delete'] as const) {
      const response = await page.request[method](`/api/v1/audit-logs/${ids[0]}`)
      expect([404, 405], `${method.toUpperCase()} /audit-logs/{id} is not an operation`).toContain(response.status())
    }
    const rowsAdded = (await api.get<{ total: number }>(`/audit-logs?company_id=${companyId}&limit=1`)).total - shared.startedAudit
    expect(rowsAdded, 'the close journey wrote audit rows').toBeGreaterThan(20)
  } finally {
    await api.dispose()
  }
  // Browser: the audit log screen shows the period's trail, oldest first, with who did what.
  await visit(page, D9_USERS.auditor, auditRoute('log', entity))
  await field(page, 'Entity type', false).fill('financial_period')
  await field(page, 'Record id', false).fill(String(shared.periodId))
  await page.getByRole('button', { name: 'Apply filters', exact: true }).click()
  await expect(page.getByTestId('trail-heading')).toHaveText(`Trail of financial_period ${shared.periodId}`)
  const rows = page.getByTestId('trail-rows').locator('tr[data-testid^="trail-row-"]')
  await expect(rows).toHaveCount(3)
  await expect(page.getByTestId('trail-row-1')).toContainText('period_close.attempted')
  await expect(page.getByTestId('trail-row-2')).toContainText('period_close.attempted')
  await expect(page.getByTestId('trail-row-3')).toContainText('period.closed')
  for (const index of [1, 2, 3]) await expect(page.getByTestId(`trail-row-${index}`)).toContainText(shared.names[D9_USERS.closer] ?? '')
  await expectNoSeriousAxe(page, testInfo, 'd9-audit-trail')
  await shot(page, '16-trail-of-period')
})

test('the finding is completed by its owner, declared remediated, and closed by the auditor with a comment naming attempt 2 and an attachment', async ({ page }, testInfo) => {
  test.setTimeout(300_000)
  const baseURL = baseUrlOf(testInfo)
  const evidence = textEvidence('close-attempt-2-evidence.txt', `${shared.periodName}: close attempt 2 passed and the period is closed. E-J1 and H-J5 were posted between the attempts.\n`)
  // The owner completes the action with evidence and declares the finding remediated.
  await visit(page, D9_USERS.fm, auditRoute('findings', entity, `finding=${shared.findingId}`))
  await page.getByRole('button', { name: /^Complete action \d+$/ }).click()
  const complete = page.getByRole('dialog', { name: /^Complete action \d+\?/ })
  await field(complete, 'Completion note').fill('The revaluation was approved and posted and the suspense item cleared; close attempt 2 passed.')
  await complete.getByLabel(/^Evidence file/).setInputFiles(evidence)
  await expect(complete.getByTestId('evidence-file-ok')).toContainText('accepted as text/plain')
  await complete.getByRole('button', { name: 'Complete the action', exact: true }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByTestId('finding-actions')).toContainText('Done')
  await decide(page, 'Declare it remediated', 'Declare this finding remediated?', 'Declare remediated')
  await expect(page.getByTestId(`finding-${shared.findingRef}-status`)).toHaveText('Remediated')
  // The owner has no close right; the auditor does.
  await expect(page.getByRole('button', { name: 'Verify and close', exact: true })).toHaveCount(0)
  await visit(page, D9_USERS.auditor, auditRoute('findings', entity, `finding=${shared.findingId}`))
  await page.getByRole('button', { name: 'Verify and close', exact: true }).click()
  const closing = page.getByRole('dialog', { name: `Verify and close ${shared.findingRef}?` })
  const comment = `Verified: attempt 2 of ${shared.periodName} passed (attempt ${shared.attempt2Id} in the history) and the period is closed. The evidence is attached.`
  await field(closing, 'Closing comment').fill(comment)
  const attachment = textEvidence('attempt-2-verification.txt', `Close attempt 2 (id ${shared.attempt2Id}) passed; ${shared.periodName} is closed.\n`)
  await closing.getByLabel(/^Evidence file/).setInputFiles(attachment)
  await closing.getByRole('button', { name: 'Close the finding', exact: true }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByTestId(`finding-${shared.findingRef}-status`)).toHaveText('Closed')
  await expect(page.getByText(`Closed by ${shared.names[D9_USERS.auditor]}`).or(page.getByText(shared.names[D9_USERS.auditor] ?? '').first()).first()).toBeVisible()
  await expect(page.getByText(comment)).toBeVisible()
  await shot(page, '17-finding-closed')
  await expectNoSeriousAxe(page, testInfo, 'd9-finding-closed')
  const { api } = await sessionOf(baseURL, D9_USERS.auditor, entity)
  try {
    const finding = await api.get<{
      status: string
      close_attempt_id: number | null
      closing_comment: string | null
      closed_by: { id: number } | null
      owner: { id: number }
      evidence: { attachment: { id: number; filename: string; sha256: string } }[]
    }>(`/audit-findings/${shared.findingId}`)
    expect(finding.status).toBe('closed')
    expect(finding.closing_comment, 'the closing comment names attempt 2').toContain('attempt 2')
    expect(finding.close_attempt_id, 'closing carries no close_attempt_id of its own: the link to attempt 1 stays').toBe(shared.attempt1Id)
    expect(finding.closed_by?.id, 'closed by the auditor').toBe(shared.userIds[D9_USERS.auditor])
    expect(finding.closed_by?.id, 'not the owner').not.toBe(finding.owner.id)
    const closingFile = finding.evidence.find((item) => item.attachment.filename === attachment.name)
    expect(closingFile, 'the closing attachment is on the finding').toBeTruthy()
    expect(closingFile?.attachment.sha256, 'the stored hash is the SHA-256 of the uploaded bytes').toBe(createHash('sha256').update(attachment.buffer).digest('hex'))
    const download = await page.request.get(`/api/v1/attachments/${closingFile?.attachment.id}/download`)
    expect(download.status()).toBe(200)
    expect(Buffer.from(await download.body()).equals(attachment.buffer), 'the download returns the uploaded bytes').toBe(true)
    expect(download.headers()['x-content-type-options']).toBe('nosniff')
    expect(download.headers()['content-disposition']).toContain('attachment')
  } finally {
    await api.dispose()
  }
  await apiLogin(page, D9_USERS.closer)
  // The period report's own screenshot after everything is done (evidence for the report).
  await page.goto(auditRoute('close', entity, `period=${shared.periodId}`))
  await settled(page)
  await shot(page, '18-close-final')
})

/** The bank transaction id of the unidentified credit D-J2 put into suspense (scenario D), the item H-J5 clears. */
function loadSuspenseTxn(): string {
  const txn = loadScenarioD().expected.unmatched_bank.find((entry) => entry.journal === 'D-J2')?.bank_txn_id
  if (!txn) throw new Error('Scenario D lists no unmatched bank item for D-J2')
  return txn
}
