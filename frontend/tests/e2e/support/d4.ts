import { expect, request as playwrightRequest, type APIRequestContext, type Locator, type Page } from '@playwright/test'
import { apiGet, demoPassword } from './helpers'
import { inputAmount, type Formatter } from './d3'
import {
  journalOf,
  loadScenarioA,
  loadScenarioB,
  loadScenarioC,
  loadScenarioD,
  loadScenarioG,
  loadScenarioH,
  type ScenarioJournal,
} from './scenarios'

/** Day 4 demo actors for MCUK (docs/architecture/day-04-plan.md, "Demo actors (MCUK)"). */
export const D4_USERS = {
  reconciler: 'harriet.lowe', // Treasury Analyst: import, match, manual match, prepare adjustments, submit
  financialController: 'richard.ashworth', // FC: approves adjustments, signs off; prepares the opening balances; approves L-journals
  financeDirector: 'alison.crowther', // FD: approves and posts the opening balances
  financeManager: 'james.holloway', // FM: prepares the L-journals and the G-J2 stand-in
  apOfficer: 'sophie.hartley', // AP Officer: no bank permissions at all
  projectManager: 'michael.brennan', // Project Manager: no bank permissions either
} as const

export const MAPPING_NAME = 'Standard CSV (Transaction ID, Date, Reference, Amount)'
export const STATEMENT_REFERENCE = 'MCUK-OCT-2026'

// ---- API as a named user (set-up only: the journey under test runs in the UI) ---------------------------------------

export interface UserApi {
  get<T>(route: string): Promise<T>
  post<T>(route: string, data?: unknown, status?: number): Promise<T>
  dispose(): Promise<void>
}

/** A separate API session for `username` (its own cookie jar; the page's session is untouched). */
export async function apiAs(baseURL: string, username: string): Promise<UserApi> {
  const context: APIRequestContext = await playwrightRequest.newContext({ baseURL })
  const login = await context.post('/api/v1/auth/login', { data: { username, password: demoPassword() } })
  expect(login.status(), `login as ${username}`).toBe(200)
  return {
    async get<T>(route: string) {
      const response = await context.get(`/api/v1${route}`)
      expect(response.status(), `GET ${route} as ${username}: ${await response.text()}`).toBe(200)
      return (await response.json()) as T
    },
    async post<T>(route: string, data?: unknown, status = 200) {
      const response = await context.post(`/api/v1${route}`, data === undefined ? undefined : { data })
      expect(response.status(), `POST ${route} as ${username}: ${await response.text()}`).toBe(status)
      return (await response.json()) as T
    },
    dispose: () => context.dispose(),
  }
}

// ---- The bar, read at run time ----------------------------------------------------------------------------------------

export const barD = () => loadScenarioD()

/**
 * Since Day 5 the payment screens name the bank ACCOUNT ("BA-UK-GBP-01"), not its ledger account ("1010"). The bar names the
 * ledger account of a payment; D's account block ties it to the bank account code.
 */
export function settlementBank(ledgerAccount: string): string {
  const account = barD().inputs.account
  if (account.ledger_account !== ledgerAccount) throw new Error(`The bar names no bank account for ledger account ${ledgerAccount}`)
  return account.bank_account
}

/** "1,260,000.00" text of an amount in an input box / CSV cell: -1845000 -> "-18450.00". */
export const amountText = inputAmount

/** The 1010 lines of the A-J2, B-J2 and C-J2 bar journals: what the ledger holds before scenario D's ledger side is posted. */
export function dayThreeBankLines(): { id: string; side: 'Dr' | 'Cr'; minor: number }[] {
  const pick = (id: string, journals: ScenarioJournal[]) =>
    journalOf(journals, id)
      .lines.filter((line) => line.account === barD().inputs.account.ledger_account)
      .map((line) => ({ id, side: line.side, minor: line.functional_amount_minor }))
  return [...pick('A-J2', loadScenarioA().expected.journals), ...pick('B-J2', loadScenarioB().expected.journals), ...pick('C-J2', loadScenarioC().expected.journals)]
}

interface LedgerEntry {
  id: number
  gl_date: string
  journal_number: string | null
  reference: string | null
  bank_ref: string | null
  debit_minor: number
  credit_minor: number
}
interface AccountLedger { entries: LedgerEntry[]; closing_balance_minor: number }

export async function companyIdOf(api: UserApi, code: string): Promise<number> {
  const companies = await api.get<{ id: number; code: string }[]>('/companies')
  const found = companies.find((company) => company.code === code)
  if (!found) throw new Error(`Company ${code} not found`)
  return found.id
}

/**
 * Ordering guard for the Day 4 bar journey. Scenario D's ledger side sits on top of the Day 3 flows (A-J2, B-J2, C-J2),
 * so before it MCUK ledger 1010 must hold exactly those three lines and nothing else. Anything else is an ordering or
 * state problem; it fails loudly rather than letting a wrong ledger produce a confusing reconciliation.
 */
export async function requireDayThreeBankLinesOnly(api: UserApi, entity: string): Promise<void> {
  const bar = barD()
  const ledger = await api.get<AccountLedger>(`/ledger?company_id=${await companyIdOf(api, entity)}&account_code=${bar.inputs.account.ledger_account}`)
  const expected = dayThreeBankLines()
    .map((line) => `${line.side}:${line.minor}`)
    .sort()
  const actual = ledger.entries.map((entry) => (entry.debit_minor > 0 ? `Dr:${entry.debit_minor}` : `Cr:${entry.credit_minor}`)).sort()
  if (JSON.stringify(actual) !== JSON.stringify(expected)) {
    throw new Error(
      `Ordering violated: before scenario D, ${entity} ledger ${bar.inputs.account.ledger_account} must hold exactly the A-J2, B-J2 and C-J2 lines ${JSON.stringify(expected)}, but holds ${JSON.stringify(actual)}. Run the Day 2 and Day 3 bar journeys first in the same run, for example: npx playwright test tests/e2e/10-gl-bar-journey.spec.ts tests/e2e/12-ap-bar-journey-a.spec.ts tests/e2e/13-contractor-bar-journey-b.spec.ts tests/e2e/14-ar-bar-journey-c.spec.ts tests/e2e/16-bank-bar-journey-d.spec.ts --project=desktop-1920`,
    )
  }
}

// ---- Ledger set-up through the API (an input of scenario D, not the journey under test) ---------------------------------

interface LineInput {
  account_code: string
  side: 'Dr' | 'Cr'
  amount_minor: number
  currency_code?: string
  counterparty_type?: 'customer' | 'supplier'
  counterparty_code?: string
  reference?: string
}

const minorOf = (text: string): number => Number(text.replaceAll(',', '').replace('.', ''))

/** The lines of the 30 Sep 2026 opening-balance journal, from scenario H `opening_trial_balance` (the rows' detail text names the open items). */
export function openingLines(): LineInput[] {
  const h = loadScenarioH()
  const journals = h.expected.journals
  const customer = journals
    .find((journal) => journal.id === 'L1')
    ?.lines.map((line) => line.dimensions.customer)
    .find((value) => value !== undefined)
  const supplierByName = new Map<string, string>()
  for (const id of ['L2', 'L3', 'L8']) {
    const journal = journalOf(journals, id)
    const code = journal.lines.map((line) => line.dimensions.supplier).find((value) => value !== undefined)
    const name = /Payment to (.+?) \(/.exec(journal.description)?.[1]
    if (!code || !name) throw new Error(`H ${id} has no supplier or payee name`)
    supplierByName.set(name, code)
  }
  if (!customer) throw new Error('H L1 has no customer')
  const lines: LineInput[] = []
  for (const row of h.inputs.opening_trial_balance.rows) {
    const side = row.dr_minor ? 'Dr' : 'Cr'
    const amount = row.dr_minor || row.cr_minor
    const base = { account_code: row.account, side } as const
    if (row.account === '1100') {
      const parts = [...row.detail.matchAll(/(INV-UK-\d+) £([\d,]+\.\d{2})/g)].map((match) => ({ reference: match[1] ?? '', minor: minorOf(match[2] ?? '') }))
      expect(parts.reduce((sum, part) => sum + part.minor, 0), '1100 open items add up to the row').toBe(amount)
      for (const part of parts) lines.push({ ...base, amount_minor: part.minor, counterparty_type: 'customer', counterparty_code: customer, reference: part.reference })
    } else if (row.account === '2100') {
      const parts = [...row.detail.matchAll(/([A-Za-z ]+?) £([\d,]+\.\d{2})/g)].map((match) => ({ name: (match[1] ?? '').trim(), minor: minorOf(match[2] ?? '') }))
      expect(parts.reduce((sum, part) => sum + part.minor, 0), '2100 open items add up to the row').toBe(amount)
      for (const part of parts) {
        const code = supplierByName.get(part.name)
        if (!code) throw new Error(`No supplier code for ${part.name}`)
        lines.push({ ...base, amount_minor: part.minor, counterparty_type: 'supplier', counterparty_code: code })
      }
    } else if (row.account === '1020') {
      const euros = /€([\d,]+\.\d{2})/.exec(row.detail)?.[1]
      if (!euros) throw new Error('The 1020 opening row names no euro amount')
      lines.push({ ...base, amount_minor: minorOf(euros), currency_code: 'EUR' })
    } else {
      lines.push({ ...base, amount_minor: amount })
    }
  }
  return lines
}

async function walk(preparer: UserApi, approver: UserApi, body: Record<string, unknown>, poster: UserApi = approver): Promise<number> {
  const draft = await preparer.post<{ id: number }>('/journals', body, 201)
  await preparer.post(`/journals/${draft.id}/submit`)
  await approver.post(`/journals/${draft.id}/approve`)
  await poster.post(`/journals/${draft.id}/post`)
  return draft.id
}

/** A manual journal with the lines of a bar journal; header reference (and the counterparty line reference) = the D ledger reference. */
function manualBody(companyId: number, spec: ScenarioJournal, dReference: string, description?: string) {
  const lines: LineInput[] = spec.lines.map((line) => {
    const kind = (['customer', 'supplier'] as const).find((key) => line.dimensions[key] !== undefined)
    const entry: LineInput = { account_code: line.account, side: line.side, amount_minor: line.txn_amount_minor }
    if (kind) {
      entry.counterparty_type = kind
      entry.counterparty_code = line.dimensions[kind]
      entry.reference = dReference
    }
    return entry
  })
  return { company_id: companyId, journal_type: 'standard', gl_date: spec.gl_date, description: description ?? spec.description, reference: dReference, lines }
}

/**
 * Posts scenario D's ledger side as the plan table says: opening balances (richard.ashworth prepares, alison.crowther
 * approves and posts), then L1, L2, L3, L8, L9 from H and the G-J2 stand-in (james.holloway prepares, richard.ashworth
 * approves and posts). The A/B/C lines are already there from the Day 3 journeys.
 */
export async function postLedgerSide(baseURL: string, entity: string): Promise<void> {
  const bar = barD()
  const richard = await apiAs(baseURL, D4_USERS.financialController)
  const alison = await apiAs(baseURL, D4_USERS.financeDirector)
  const james = await apiAs(baseURL, D4_USERS.financeManager)
  try {
    const companyId = await companyIdOf(richard, entity)
    const opening = loadScenarioH().inputs.opening_trial_balance
    await walk(
      richard,
      alison,
      {
        company_id: companyId,
        source: 'opening_balance',
        journal_type: 'standard',
        gl_date: opening.date,
        description: 'Opening balances (take-on)',
        reference: `OPENING-${opening.date}`,
        lines: openingLines(),
      },
      alison,
    )
    const reference = Object.fromEntries(bar.inputs.ledger_lines.map((line) => [line.id, line.reference]))
    const hJournals = loadScenarioH().expected.journals
    for (const id of ['L1', 'L2', 'L3', 'L8', 'L9']) {
      await walk(james, richard, manualBody(companyId, journalOf(hJournals, id), reference[id] ?? ''))
    }
    const g = journalOf(loadScenarioG().expected.journals, 'G-J2')
    await walk(james, richard, manualBody(companyId, g, reference.L5 ?? '', 'October net pay (scenario G G-J2) - manual stand-in until payroll (Day 7)'))
  } finally {
    await Promise.all([richard.dispose(), alison.dispose(), james.dispose()])
  }
}

// ---- The statement file --------------------------------------------------------------------------------------------------

/** The scenario D statement as CSV text, generated from the YAML rows with the standard mapping's header. */
export function statementCsv(): string {
  const rows = barD().inputs.statement.rows
  const quote = (text: string) => (/[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text)
  return [['Transaction ID', 'Date', 'Reference', 'Amount'], ...rows.map((row) => [row.bank_txn_id, row.date, row.reference, amountText(row.amount_minor)])]
    .map((cells) => cells.map(quote).join(','))
    .join('\n')
    .concat('\n')
}

/** Row number (1-based, file order) of a YAML statement row label such as "S04". */
export function rowNumberOf(label: string): number {
  const index = barD().inputs.statement.rows.findIndex((row) => row.row === label)
  if (index < 0) throw new Error(`The bar has no statement row ${label}`)
  return index + 1
}

export function statementRow(label: string) {
  const row = barD().inputs.statement.rows.find((candidate) => candidate.row === label)
  if (!row) throw new Error(`The bar has no statement row ${label}`)
  return row
}

export function ledgerLine(label: string) {
  const line = barD().inputs.ledger_lines.find((candidate) => candidate.id === label)
  if (!line) throw new Error(`The bar has no ledger line ${label}`)
  return line
}

// ---- The 14 figures of `expected.figures` -------------------------------------------------------------------------------------

/**
 * YAML figure label (start of the text) -> the `figure-*` test id(s) on the reconciliation page. `count` ids show a whole
 * number, `money` ids show the amount, `both` ids show "N rows, £x". The mapping is the only thing written here; a
 * check proves every YAML row is mapped and every mapping used.
 */
type FigureShape = { kind: 'count'; id: string } | { kind: 'money'; id: string; suffix?: string } | { kind: 'both'; id: string } | { kind: 'money+count'; money: string; count: string }
export const FIGURE_MAP: Record<string, FigureShape> = {
  'Statement rows imported': { kind: 'count', id: 'figure-statement_rows_imported' },
  'Duplicate rows excluded': { kind: 'count', id: 'figure-duplicate_rows_excluded' },
  'Statement closing balance': { kind: 'money', id: 'figure-statement_closing_balance_minor' },
  'Ledger balance before adjustments': { kind: 'money', id: 'figure-ledger_balance_before_adjustments_minor' },
  'Unadjusted difference': { kind: 'money', id: 'figure-unadjusted_difference_minor' },
  'Auto-matched pairs': { kind: 'count', id: 'figure-auto_matched_pairs' },
  'Reference-mismatch exceptions': { kind: 'count', id: 'figure-reference_mismatch_count' },
  'Bank fees': { kind: 'both', id: 'figure-bank_fees' },
  'Unmatched bank items to suspense': { kind: 'both', id: 'figure-unmatched_bank' },
  'Unpresented payments': { kind: 'money+count', money: 'figure-unpresented_payments_minor', count: 'figure-unpresented_payment_count' },
  'Deposits in transit': { kind: 'money+count', money: 'figure-deposits_in_transit_minor', count: 'figure-deposit_in_transit_count' },
  'Adjusted ledger balance': { kind: 'money', id: 'figure-adjusted_ledger_balance_minor' },
  'Reconciled bank balance': { kind: 'money', id: 'figure-reconciled_bank_balance_minor' },
  'Unreconciled difference': { kind: 'money', id: 'figure-unreconciled_difference_minor' },
}

const countOf = (text: string): number => Number(/^\d+/.exec(text)?.[0])

/** Every row of `expected.figures` against the figures panel on screen (the closed reconciliation's snapshot). */
export async function expectFigures(page: Page, fmt: Formatter, functional: string, only?: ReadonlySet<string>): Promise<number> {
  const figures = barD().expected.figures
  const used = new Set<string>()
  for (const row of figures) {
    const key = Object.keys(FIGURE_MAP).find((label) => row.figure.startsWith(label))
    if (!key) throw new Error(`The bar figure "${row.figure}" is not mapped to a figure-* test id`)
    used.add(key)
    if (only && !only.has(key)) continue
    const shape = FIGURE_MAP[key] as FigureShape
    const label = row.figure
    const money = (minor: number | null) => {
      if (minor === null) throw new Error(`${label} has no minor value`)
      return fmt(minor, functional)
    }
    if (shape.kind === 'count') {
      await expect(page.getByTestId(shape.id).locator('dd'), label).toHaveText(String(countOf(row.value)))
    } else if (shape.kind === 'money') {
      await expect(page.getByTestId(shape.id).locator('dd'), label).toContainText(money(row.minor))
      // exactly the amount (the unreconciled difference adds "(reconciled)")
      const text = (await page.getByTestId(shape.id).locator('dd').innerText()).trim()
      expect(text.startsWith(money(row.minor)), `${label}: "${text}" starts with ${money(row.minor)}`).toBe(true)
    } else if (shape.kind === 'both') {
      const count = countOf(row.value)
      await expect(page.getByTestId(shape.id).locator('dd'), label).toHaveText(`${count} ${count === 1 ? 'row' : 'rows'}, ${money(row.minor)}`)
    } else {
      await expect(page.getByTestId(shape.money).locator('dd'), label).toHaveText(money(row.minor))
      await expect(page.getByTestId(shape.count).locator('dd'), `${label} (count)`).toHaveText(String(countOf(row.value)))
    }
  }
  expect([...used].sort(), 'every mapped figure is used by a bar row').toEqual(Object.keys(FIGURE_MAP).sort())
  return only ? [...used].filter((key) => only.has(key)).length : figures.length
}

// ---- Page helpers ---------------------------------------------------------------------------------------------------------------

/** The table row (or card, below 768 px) of a RowList region holding a given text in one of its cells. */
export function rowWith(region: Locator, ...texts: (string | RegExp)[]): Locator {
  let row = region.locator('tbody tr, li[data-testid="list-card"]')
  for (const text of texts) row = row.filter({ hasText: text })
  return row
}

/** Names of the signed-in user, as the app shows them (from /auth/me). */
export async function fullNameOf(page: Page): Promise<string> {
  const me = await apiGet<{ user: { full_name: string } }>(page, '/auth/me')
  return me.user.full_name
}

export const symbolFor = (fmt: Formatter, functional: string): string => fmt(0, functional).replace(/[0-9.,]+$/, '')

/** The figures that exist before any adjustment journal is posted (the other three need D-J1 and D-J2). */
export const BEFORE_ADJUSTMENTS: ReadonlySet<string> = new Set([
  'Statement rows imported',
  'Duplicate rows excluded',
  'Statement closing balance',
  'Ledger balance before adjustments',
  'Unadjusted difference',
  'Auto-matched pairs',
  'Reference-mismatch exceptions',
  'Bank fees',
  'Unmatched bank items to suspense',
  'Unpresented payments',
  'Deposits in transit',
])

/** Journal lines as listed in a RowList of adjustment lines (the proposal dialog and the posted adjustment): # | account | Dr/Cr | amount | bank ref. */
export async function expectAdjustmentLines(region: Locator, expected: ScenarioJournal, fmt: Formatter, functional: string): Promise<void> {
  const rows = region.locator('tbody tr')
  await expect(rows).toHaveCount(expected.lines.length)
  for (const [index, line] of expected.lines.entries()) {
    const row = rows.nth(index)
    const label = `${expected.id} line ${line.line}`
    await expect(row.locator('th'), `${label} number`).toHaveText(String(line.line))
    await expect(row.locator('td').nth(0), `${label} account`).toContainText(line.account)
    await expect(row.locator('td').nth(1), `${label} side`).toHaveText(line.side)
    await expect(row.locator('td').nth(2), `${label} amount`).toHaveText(fmt(line.functional_amount_minor, functional))
    await expect(row.locator('td').nth(3), `${label} bank ref`).toHaveText(line.dimensions.bank_ref ?? '')
  }
}

/** The "Bank ref" column of a journal's lines table (after the Reference column): the bar's bank_ref dimension, or empty. */
export async function expectJournalBankRefs(page: Page, expected: ScenarioJournal, functional: string): Promise<void> {
  const region = page.getByRole('region', { name: /^Lines of / })
  const foreign = expected.lines.some((line) => line.txn_currency !== functional)
  const shift = foreign ? 1 : 0
  await expect(region.getByRole('columnheader', { name: 'Bank ref' })).toBeVisible()
  for (const [index, line] of expected.lines.entries()) {
    await expect(region.locator('tbody tr').nth(index).locator('td').nth(7 + shift), `${expected.id} line ${line.line} bank_ref`).toHaveText(line.dimensions.bank_ref ?? '')
  }
}

// ---- Day 4 screens: an open reconciliation for read-mostly checks ------------------------------------------------------------------

export const SECOND_ACCOUNT = 'BA-UK-GBP-02'
export const SECOND_STATEMENT_REFERENCE = 'MCUK-PAYROLL-OCT-2026'

/**
 * Makes sure MCUK has one reconciliation that is still open, so the screens spec can check the workspace's working state
 * (selection, proposal dialogs, narrow card mode) without touching the bar's closed reconciliation. It uses the payroll
 * account BA-UK-GBP-02 (ledger 1011, no ledger lines): a two-row statement made here, one receipt nobody can identify and
 * one fee, so the workspace has an unmatched bank item and a bank fee. Idempotent; never posts a journal.
 */
export async function ensureOpenReconciliation(baseURL: string, entity: string): Promise<{ accountId: number; reconciliationId: number }> {
  const harriet = await apiAs(baseURL, D4_USERS.reconciler)
  try {
    const companyId = await companyIdOf(harriet, entity)
    const accounts = (await harriet.get<{ items: { id: number; code: string }[] }>(`/bank-accounts?company_id=${companyId}`)).items
    const account = accounts.find((candidate) => candidate.code === SECOND_ACCOUNT)
    if (!account) throw new Error(`Bank account ${SECOND_ACCOUNT} not found`)
    const existing = (await harriet.get<{ items: { id: number; status: string; bank_account: { id: number } }[] }>(`/reconciliations?company_id=${companyId}&bank_account_id=${account.id}`)).items
    const open = existing.find((candidate) => candidate.status === 'in_progress')
    if (open) return { accountId: account.id, reconciliationId: open.id }
    const mappings = (await harriet.get<{ items: { id: number; name: string }[] }>(`/bank-accounts/${account.id}/mappings`)).items
    const mapping = mappings.find((candidate) => candidate.name === MAPPING_NAME)
    if (!mapping) throw new Error(`Mapping ${MAPPING_NAME} not found on ${SECOND_ACCOUNT}`)
    const period = barD().inputs.account
    const csv = ['Transaction ID,Date,Reference,Amount', 'BT-2001,2026-10-05,BACS CREDIT 99001,100.00', 'BT-2002,2026-10-12,ACCOUNT MAINTENANCE FEE,-5.00'].join('\n').concat('\n')
    const statement = await harriet.post<{ id: number }>(
      '/bank-statements',
      {
        bank_account_id: account.id,
        mapping_id: mapping.id,
        statement_reference: SECOND_STATEMENT_REFERENCE,
        period_start: period.statement_period_start,
        period_end: period.statement_period_end,
        opening_balance: '0.00',
        closing_balance: '95.00',
        file_name: 'mcuk-gbp-payroll-2026-10.csv',
        csv_text: csv,
      },
      201,
    )
    const rec = await harriet.post<{ id: number }>('/reconciliations', { statement_id: statement.id }, 201)
    return { accountId: account.id, reconciliationId: rec.id }
  } finally {
    await harriet.dispose()
  }
}

/** Presses Tab until `target` has focus (at most `limit` presses). */
export async function tabTo(page: Page, target: Locator, limit = 120): Promise<void> {
  for (let press = 0; press < limit; press += 1) {
    await page.keyboard.press('Tab')
    if (await target.evaluate((element) => element === document.activeElement)) return
  }
  throw new Error(`Tab did not reach the target within ${limit} presses`)
}

/** Keyboard focus must be drawn: an outline of at least 2px, or a box shadow. */
export async function expectVisibleFocus(target: Locator, label: string): Promise<void> {
  const style = await target.evaluate((element) => {
    const computed = getComputedStyle(element)
    return { outlineStyle: computed.outlineStyle, outlineWidth: computed.outlineWidth, boxShadow: computed.boxShadow }
  })
  const outline = style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) >= 2
  expect(outline || style.boxShadow !== 'none', `${label} shows a focus indicator (${JSON.stringify(style)})`).toBe(true)
}
