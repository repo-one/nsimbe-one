import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test, type Page, type TestInfo } from '@playwright/test'
import type { Formatter } from './d3'
import { apiAs, companyIdOf, type UserApi } from './d4'
import { REPO_ROOT, runDir } from './paths'
import { loadScenarioC, loadScenarioE, loadScenarioF, type ScenarioJournal } from './scenarios'

/**
 * Day 8 support (docs/architecture/day-08-plan.md): readers of scenarios H (financial statements), F (project profitability), E (E-J1) and
 * C (retention disclosure), the label to line-code maps of the plan (labels and codes only, never a figure), the on-screen checkers of the
 * trial balance and the three statements, the ledger-agreement checks (H6) through the API, the H7 timing guard of the shared e2e database,
 * and the ZIP reader. Every figure, account list, date and identifier is read from the YAML (converted to JSON by global setup) at run time.
 * Nothing bar-specific is typed here.
 */

export interface StatementYamlLine {
  line: string
  amount_minor: number
  note?: string
}
export interface BarH {
  entity: string
  functional_currency: string
  inputs: {
    period: { start: string; end: string }
    opening_trial_balance: { date: string; rows: { account: string; dr_minor: number; cr_minor: number }[]; totals: { dr_minor: number; cr_minor: number } }
    close_sequence: { before_attempt_1: { posted: string[] }; between_attempt_1_and_2: string[] }
  }
  expected: {
    journals: ScenarioJournal[]
    journals_from_other_scenarios: { id: string; scenario_file: string }[]
    closing_trial_balance: { date: string; rows: { account: string; name: string; dr_minor: number; cr_minor: number }[]; totals: { dr_minor: number; cr_minor: number }; zero_balance_accounts: string[] }
    profit_and_loss: StatementYamlLine[]
    balance_sheet: StatementYamlLine[]
    cash_flow: StatementYamlLine[]
    figures: { figure: string; value: string; minor: number | null }[]
  }
}

function readBar<T>(letter: string): T {
  return JSON.parse(readFileSync(path.join(runDir(), `bar-${letter}.json`), 'utf8')) as T
}

export const barH = () => readBar<BarH>('H')
export const barE = () => loadScenarioE()
export const barF = () => loadScenarioF()
export const barC = () => loadScenarioC()
export const demo8 = () =>
  JSON.parse(readFileSync(path.join(runDir(), 'demo-d8.json'), 'utf8')) as {
    actors: Record<string, string>
    forecast: { name: string; actuals_through: string; edits: { account_code: string; period: string; amount_minor: number }[] }
    scenario: { name: string; assumptions: { driver: string; value_pct: string; from_period: string; note: string }[] }
  }

/** The Day 8 demo actors (plan "Demo actors (MCUK)"). */
export const D8_USERS = {
  preparer: 'james.holloway', // FM: prepares journals H-J1..H-J4, budgets, forecasts, scenarios and the pack
  controller: 'richard.ashworth', // FC: approves the manual journals
  fd: 'alison.crowther', // FD: approves budget and forecast, issues the pack
  apOfficer: 'sophie.hartley', // AP: enters SC-J1's invoice
  pm: 'michael.brennan', // PM: project profitability only
  auditor: 'samuel.fenwick', // auditor: reads and exports
  groupFd: 'nicholas.ashdown',
  treasury: 'harriet.lowe',
  employee: 'maria.santos',
} as const

/** The Day 8 journals posted in the shared e2e database (D1), by their bar ids: SC-J1 through Day 3 AP, the rest as manual journals. */
export const D1_MANUAL_IDS = ['H-J1', 'H-J2', 'H-J3', 'H-J4'] as const
export const D1_IDS = ['SC-J1', ...D1_MANUAL_IDS] as const
/** The journal types the Day 2 form offers for H's manual journals (labels of the form, not figures). */
export const H_JOURNAL_TYPE: Record<string, string> = { 'H-J1': 'accrual', 'H-J2': 'prepayment', 'H-J3': 'standard', 'H-J4': 'standard' }

export function journalSpec(id: string): ScenarioJournal {
  const own = barH().expected.journals.find((journal) => journal.id === id)
  if (own) return own
  const other = barH().expected.journals_from_other_scenarios.find((entry) => entry.id === id)
  if (!other) throw new Error(`Scenario H names no journal ${id}`)
  const letter = SCENARIO_FILE_LETTER[other.scenario_file]
  if (!letter) throw new Error(`No converted scenario for ${other.scenario_file}`)
  const found = readBar<{ expected: { journals: ScenarioJournal[] } }>(letter).expected.journals.find((journal) => journal.id === id)
  if (!found) throw new Error(`${other.scenario_file} has no journal ${id}`)
  return found
}

/** The converted JSON of each scenario file (global-setup names them bar-<letter>.json). */
const SCENARIO_FILE_LETTER: Record<string, string> = {
  'scenario-A.yaml': 'A',
  'scenario-B.yaml': 'B',
  'scenario-C.yaml': 'C',
  'scenario-D.yaml': 'D',
  'scenario-E.yaml': 'E',
  'scenario-G.yaml': 'G',
  'scenario-day5-eur-2m-contract.yaml': 'K',
}

// ---- Money text ---------------------------------------------------------------------------------------------------------------------------

/** A statement amount as the app shows it: negatives in brackets, never a minus sign. */
export const bracketed =
  (fmt: Formatter, code: string) =>
  (minor: number): string =>
    minor < 0 ? `(${fmt(-minor, code)})` : fmt(minor, code)

// ---- Label to line-code maps (plan "Exactly what Day 8 asserts"; labels and codes only) -----------------------------------------------------

/** A YAML label without its trailing working "(...)": "Cash at bank (1,608,597.13 + 654,375.00)" -> "Cash at bank". */
export const baseLabel = (label: string): string => label.replace(/\s*\(.*\)\s*$/, '').trim()

export const PL_CODES: Record<string, string> = {
  'Contract revenue': 'acct_4000',
  'Direct materials': 'acct_5100',
  'Subcontractor costs': 'acct_5200',
  'Gross profit': 'gross_profit',
  'Payroll costs': 'payroll_costs',
  Utilities: 'acct_6300',
  'Bank charges': 'acct_6500',
  Insurance: 'acct_6700',
  Depreciation: 'acct_6800',
  'Operating profit': 'operating_profit',
  'Realised FX gain': 'acct_7100',
  'Unrealised FX gain': 'acct_7200',
  'Profit before tax': 'profit_before_tax',
  Tax: 'tax',
  'Profit for the period': 'profit_for_period',
}
export const BS_CODES: Record<string, string> = {
  'Plant and equipment, net': 'ppe_net',
  'Non-current assets': 'non_current_assets',
  'Trade debtors': 'trade_debtors',
  'Contract asset – retentions': 'contract_asset_retentions',
  'Contract asset – unbilled work': 'contract_asset_unbilled',
  'Employee loans': 'employee_loans',
  Prepayments: 'prepayments',
  'Cash at bank': 'cash_at_bank',
  'Current assets': 'current_assets',
  'Total assets': 'total_assets',
  'Trade creditors': 'trade_creditors',
  Accruals: 'accruals',
  'PAYE and NIC payable': 'paye_nic_payable',
  'Pension contributions payable': 'pension_payable',
  'Current liabilities': 'current_liabilities',
  'Net assets': 'net_assets',
  'Share capital': 'share_capital',
  'Retained earnings brought forward': 'retained_earnings_bf',
  'Profit for the period': 'profit_for_period',
  'Total equity': 'total_equity',
}
export const CF_CODES: Record<string, string> = {
  'Profit for the period': 'profit_for_period',
  'Add back depreciation': 'addback_depreciation',
  'Less unrealised FX gain on cash': 'less_unrealised_fx_cash',
  'Increase in trade debtors': 'wc_trade_debtors',
  'Increase in contract asset - retentions': 'wc_retentions',
  'Increase in contract asset': 'wc_contract_asset',
  'Decrease in employee loans': 'wc_employee_loans',
  'Decrease in prepayments': 'wc_prepayments',
  'Decrease in deposits and other receivables': 'wc_deposits',
  'Increase in trade creditors': 'wc_trade_creditors',
  'Increase in accruals': 'wc_accruals',
  'Increase in payroll liabilities': 'wc_payroll_liabilities',
  'Net cash from operating activities': 'net_cash_operating',
  'Investing activities': 'investing',
  'Financing activities': 'financing',
  'Net increase in cash before FX': 'net_increase_before_fx',
  'Effect of exchange rate changes on cash': 'fx_effect_cash',
  'Net increase in cash': 'net_increase_cash',
  'Cash at 1 Oct 2026': 'cash_opening',
  'Cash at 31 Oct 2026': 'cash_closing',
}

export type StatementKind = 'pl' | 'bs' | 'cf'
const MAPS: Record<StatementKind, Record<string, string>> = { pl: PL_CODES, bs: BS_CODES, cf: CF_CODES }

export interface PlannedLine {
  code: string
  label: string
  minor: number
  note?: string
}

/**
 * The YAML lines of a statement in the YAML's order, each with its app code. Fails both ways: a YAML line with no code, and a code in the map with
 * no YAML line, both throw (plan risk 5).
 */
export function statementPlan(kind: StatementKind): PlannedLine[] {
  const h = barH().expected
  const lines = kind === 'pl' ? h.profit_and_loss : kind === 'bs' ? h.balance_sheet : h.cash_flow
  const map = MAPS[kind]
  const plan = lines.map((line) => {
    const code = map[baseLabel(line.line)]
    if (!code) throw new Error(`Statement ${kind}: the YAML line "${line.line}" has no app line code in the map`)
    return { code, label: line.line, minor: line.amount_minor, ...(line.note ? { note: line.note } : {}) }
  })
  const bases = new Set(lines.map((line) => baseLabel(line.line)))
  for (const base of Object.keys(map)) {
    if (!bases.has(base)) throw new Error(`Statement ${kind}: the map holds "${base}" but the YAML has no such line`)
  }
  if (new Set(plan.map((line) => line.code)).size !== plan.length) throw new Error(`Statement ${kind}: two YAML lines map to one code`)
  return plan
}

/** The H "figures" rows with a number, each mapped to the on-screen places that show it (fails both ways). Close attempts (minor null) are Day 9. */
export const FIGURE_PLACES: Record<string, { page: 'tb' | 'pl' | 'bs' | 'cf'; testIds: string[] }[]> = {
  'Closing TB total Dr = Cr': [{ page: 'tb', testIds: ['fs-tb-total-dr', 'fs-tb-total-cr'] }],
  Revenue: [{ page: 'pl', testIds: ['fs-pl-acct_4000'] }],
  'Gross profit': [{ page: 'pl', testIds: ['fs-pl-gross_profit'] }],
  'Operating profit': [{ page: 'pl', testIds: ['fs-pl-operating_profit'] }],
  'Profit for the period': [
    { page: 'pl', testIds: ['fs-pl-profit_for_period'] },
    { page: 'bs', testIds: ['fs-bs-profit_for_period'] },
    { page: 'cf', testIds: ['fs-cf-profit_for_period'] },
  ],
  'Total assets': [{ page: 'bs', testIds: ['fs-bs-total_assets'] }],
  'Net assets = total equity': [{ page: 'bs', testIds: ['fs-bs-net_assets', 'fs-bs-total_equity'] }],
  'Cash at 31 Oct': [
    { page: 'bs', testIds: ['fs-bs-cash_at_bank'] },
    { page: 'cf', testIds: ['fs-cf-cash_closing'] },
  ],
  'Net increase in cash': [{ page: 'cf', testIds: ['fs-cf-net_increase_cash'] }],
}

export function figurePlan(): { figure: string; minor: number }[] {
  const numeric = barH().expected.figures.filter((figure) => figure.minor !== null)
  const plan = numeric.map((figure) => {
    if (!FIGURE_PLACES[figure.figure]) throw new Error(`H figure "${figure.figure}" has no on-screen place in the map`)
    return { figure: figure.figure, minor: figure.minor as number }
  })
  for (const key of Object.keys(FIGURE_PLACES)) {
    if (!numeric.some((figure) => figure.figure === key)) throw new Error(`The figure map holds "${key}" but the YAML has no such figure`)
  }
  return plan
}

/** The integer in the YAML balance-sheet note ("of which 1250000 minor due after more than one year"). */
export function retentionNoteMinor(): number {
  const line = barH().expected.balance_sheet.find((entry) => entry.note !== undefined)
  const match = /(\d+)\s*minor/.exec(line?.note ?? '')
  if (!match?.[1]) throw new Error('The YAML balance sheet carries no retention note with an amount')
  return Number(match[1])
}

// ---- Derived trial balance for the shared e2e database (H7: H closing - E-J1 - H-J5) -----------------------------------------------------

const netOf = (journal: ScenarioJournal): Map<string, number> => {
  const net = new Map<string, number>()
  for (const line of journal.lines) net.set(line.account, (net.get(line.account) ?? 0) + (line.side === 'Dr' ? 1 : -1) * line.functional_amount_minor)
  return net
}

export interface ExpectedTb {
  /** Net debit per account (debit positive); zero accounts are present with 0. */
  net: Map<string, number>
  totalDr: number
  totalCr: number
}

/** H's closing trial balance as net debit per account, from the YAML rows. */
export function hClosingTb(): ExpectedTb {
  const net = new Map<string, number>()
  for (const row of barH().expected.closing_trial_balance.rows) net.set(row.account, row.dr_minor - row.cr_minor)
  for (const account of barH().expected.closing_trial_balance.zero_balance_accounts) net.set(account, net.get(account) ?? 0)
  return withTotals(net)
}

function withTotals(net: Map<string, number>): ExpectedTb {
  let totalDr = 0
  let totalCr = 0
  for (const value of net.values()) {
    if (value > 0) totalDr += value
    else totalCr += -value
  }
  return { net, totalDr, totalCr }
}

/** What the shared e2e database must show at the H date: H closing less the lines of E-J1 (still Proposed) and of H-J5 (not yet created). */
export function derivedSharedTb(): ExpectedTb {
  const net = new Map(hClosingTb().net)
  for (const id of ['E-J1', 'H-J5']) {
    for (const [account, effect] of netOf(journalSpec(id))) net.set(account, (net.get(account) ?? 0) - effect)
  }
  return withTotals(net)
}

// ---- The trial balance and statements on screen --------------------------------------------------------------------------------------------

const testIdsOf = (page: Page, prefix: string): Promise<string[]> =>
  page.locator(`[data-testid^="${prefix}"]`).evaluateAll((elements) => elements.map((element) => element.getAttribute('data-testid') ?? ''))

/**
 * The trial balance page against an expected closing position: every non-zero account's Dr and Cr cell and the totals; a zero account is either
 * absent or shows 0.00 on both sides (and is listed when "show zero balances" is on); any other row is an error. Returns the row count.
 */
export async function expectTrialBalanceOnScreen(page: Page, expected: ExpectedTb, fmt: Formatter, functional: string, options: { showZero: boolean; label: string }): Promise<number> {
  const money = (minor: number) => fmt(minor, functional)
  const rows = (await testIdsOf(page, 'fs-tb-row-')).map((id) => id.replace('fs-tb-row-', ''))
  expect(new Set(rows).size, `${options.label}: no account is listed twice`).toBe(rows.length)
  for (const [account, net] of expected.net) {
    if (net === 0) {
      if (rows.includes(account)) {
        await expect(page.getByTestId(`fs-tb-${account}-dr`), `${options.label}: ${account} Dr`).toHaveText(money(0))
        await expect(page.getByTestId(`fs-tb-${account}-cr`), `${options.label}: ${account} Cr`).toHaveText(money(0))
      } else {
        expect(options.showZero, `${options.label}: zero account ${account} is listed when show-zero is on`).toBe(false)
      }
      continue
    }
    expect(rows, `${options.label}: ${account} is listed`).toContain(account)
    await expect(page.getByTestId(`fs-tb-${account}-dr`), `${options.label}: ${account} Dr`).toHaveText(money(net > 0 ? net : 0))
    await expect(page.getByTestId(`fs-tb-${account}-cr`), `${options.label}: ${account} Cr`).toHaveText(money(net < 0 ? -net : 0))
  }
  for (const account of rows) {
    if (expected.net.has(account)) continue
    // Not in the expected position at all: it must be a zero row (only shown with show-zero, or when it cleared inside the range).
    await expect(page.getByTestId(`fs-tb-${account}-dr`), `${options.label}: unexpected row ${account} Dr`).toHaveText(money(0))
    await expect(page.getByTestId(`fs-tb-${account}-cr`), `${options.label}: unexpected row ${account} Cr`).toHaveText(money(0))
  }
  await expect(page.getByTestId('fs-tb-total-dr'), `${options.label}: total Dr`).toHaveText(money(expected.totalDr))
  await expect(page.getByTestId('fs-tb-total-cr'), `${options.label}: total Cr`).toHaveText(money(expected.totalCr))
  expect(expected.totalDr, `${options.label}: expected Dr = Cr`).toBe(expected.totalCr)
  return rows.length
}

/**
 * One statement page against the YAML lines: every line's amount through the code map, the YAML's relative order, and every other displayed line
 * equal to 0. Returns the number of YAML lines checked. For the profit and loss the year-to-date column equals the period (the period is the
 * financial year to date).
 */
export async function expectStatementOnScreen(page: Page, kind: StatementKind, fmt: Formatter, functional: string, label: string): Promise<number> {
  const plan = statementPlan(kind)
  const show = bracketed(fmt, functional)
  const prefix = `fs-${kind}`
  const displayed = (await testIdsOf(page, `${prefix}-row-`)).map((id) => id.replace(`${prefix}-row-`, ''))
  const known = new Set(plan.map((line) => line.code))
  for (const line of plan) {
    expect(displayed, `${label}: "${line.label}" (${line.code}) is displayed`).toContain(line.code)
    await expect(page.getByTestId(`${prefix}-${line.code}`), `${label}: ${line.label}`).toHaveText(show(line.minor))
    // The profit and loss always carries the year-to-date comparative (statements.py: comparatives["ytd"]); the period is the financial year to date, so it is the YAML amount.
    if (kind === 'pl') await expect(page.getByTestId(`${prefix}-${line.code}-ytd`), `${label}: ${line.label}, year to date = the period`).toHaveText(show(line.minor))
  }
  expect(
    displayed.filter((code) => known.has(code)),
    `${label}: the YAML lines are displayed in the YAML's order`,
  ).toEqual(plan.map((line) => line.code))
  for (const code of displayed) {
    if (known.has(code)) continue
    await expect(page.getByTestId(`${prefix}-${code}`), `${label}: the other line ${code} is 0`).toHaveText(show(0))
    if (kind === 'pl') await expect(page.getByTestId(`${prefix}-${code}-ytd`), `${label}: the other line ${code}, year to date, is 0`).toHaveText(show(0))
  }
  return plan.length
}

// ---- API: ledger agreement (H6) -------------------------------------------------------------------------------------------------------------

interface ApiLine {
  code: string
  label: string
  amount_minor: number
  line_type: string
  drillable: boolean
  drill: { statement: string; line_code: string; date_from: string | null; date_to: string } | null
}
interface ApiStatement {
  lines: ApiLine[]
  notes: Record<string, number>
  integrity: { ok: boolean; unmapped_accounts: unknown[] }
}
interface ApiDrill {
  kind: string
  amount_minor: number
  accounts: { account_id: number; code: string; amount_minor: number; sign: number; source: string | null; date_from: string | null; date_to: string | null; entries: { net_debit_minor: number; debit_minor: number; credit_minor: number }[] | null; entries_total_net_debit_minor: number | null }[]
  components: { code: string; amount_minor: number }[]
}

export const statementRoute = (kind: StatementKind, companyId: number, from: string, to: string): string =>
  kind === 'bs' ? `/reports/balance-sheet?company_id=${companyId}&as_at=${to}` : `/reports/${kind === 'pl' ? 'profit-and-loss' : 'cash-flow'}?company_id=${companyId}&date_from=${from}&date_to=${to}`

/**
 * H6 through the API for the three statements over [from, to] (BS as at `to`): every drillable line's accounts add up to the line, every
 * account's ledger entries (include_entries) add up to the account (and to Day 2's account ledger), every subtotal equals its components, and the
 * profit of the P&L = the balance sheet's profit for the period = the first cash-flow line. Returns the number of accounts whose entries were checked.
 */
export async function expectLedgerAgreement(api: UserApi, companyId: number, from: string, to: string): Promise<{ lines: number; accounts: number }> {
  const statements = {} as Record<StatementKind, ApiStatement>
  let lines = 0
  let accounts = 0
  for (const kind of ['pl', 'bs', 'cf'] as const) {
    const statement = await api.get<ApiStatement>(statementRoute(kind, companyId, from, to))
    statements[kind] = statement
    expect(statement.integrity.ok, `${kind}: integrity block passes`).toBe(true)
    expect(statement.integrity.unmapped_accounts, `${kind}: no unmapped accounts`).toEqual([])
    const byCode = new Map(statement.lines.map((line) => [line.code, line.amount_minor]))
    for (const line of statement.lines) {
      if (!line.drillable || !line.drill) continue
      const query = `company_id=${companyId}&statement=${kind}&line=${line.drill.line_code}${kind === 'bs' ? `&as_at=${to}` : `&date_from=${line.drill.date_from ?? from}&date_to=${line.drill.date_to}`}`
      const drill = await api.get<ApiDrill>(`/reports/drill?${query}`)
      lines += 1
      expect(drill.amount_minor, `${kind} ${line.code}: the drill amount is the line`).toBe(line.amount_minor)
      if (drill.kind === 'components') {
        expect(
          drill.components.reduce((sum, component) => sum + component.amount_minor, 0),
          `${kind} ${line.code}: the components add up to the subtotal`,
        ).toBe(line.amount_minor)
        // A component that is not a displayed line is a hidden zero line (zero lines are omitted unless show-zero): it must be 0.
        for (const component of drill.components) expect(byCode.get(component.code) ?? 0, `${kind} ${line.code}: component ${component.code} is the statement's own line (or a hidden zero line)`).toBe(component.amount_minor)
      } else if (drill.kind === 'accounts') {
        expect(
          drill.accounts.reduce((sum, account) => sum + account.amount_minor, 0),
          `${kind} ${line.code}: the accounts add up to the line`,
        ).toBe(line.amount_minor)
        for (const account of drill.accounts) {
          const withEntries = await api.get<ApiDrill>(`/reports/drill?${query}&include_entries=true&account_id=${account.account_id}`)
          const detail = withEntries.accounts.find((candidate) => candidate.account_id === account.account_id)
          if (!detail?.entries) throw new Error(`${kind} ${line.code} ${account.code}: no ledger entries returned`)
          const net = detail.entries.reduce((sum, entry) => sum + entry.net_debit_minor, 0)
          expect(detail.sign * net || 0, `${kind} ${line.code} ${account.code}: the ledger entries add up to the account`).toBe(detail.amount_minor)
          expect(net, `${kind} ${line.code} ${account.code}: the entries total is stated`).toBe(detail.entries_total_net_debit_minor)
          // A drill narrowed to one journal source (the cash-flow FX lines) is a subset of the account ledger, so Day 2's full ledger is compared only for unnarrowed drills.
          if (detail.source === null) {
            const range = `${detail.date_from ? `&date_from=${detail.date_from}` : ''}${detail.date_to ? `&date_to=${detail.date_to}` : ''}`
            const day2 = await api.get<{ entries: { debit_minor: number; credit_minor: number }[] }>(`/ledger?company_id=${companyId}&account_code=${account.code}${range}`)
            expect(
              day2.entries.reduce((sum, entry) => sum + entry.debit_minor - entry.credit_minor, 0),
              `${kind} ${line.code} ${account.code}: Day 2's account ledger agrees with the drill entries`,
            ).toBe(net)
          }
          accounts += 1
        }
      }
    }
  }
  const profit = (statement: ApiStatement, code: string) => statement.lines.find((line) => line.code === code)?.amount_minor
  expect(profit(statements.bs, 'profit_for_period'), 'balance sheet profit = P&L profit').toBe(profit(statements.pl, 'profit_for_period'))
  expect(statements.cf.lines[0]?.code, 'the first cash-flow line is the profit').toBe('profit_for_period')
  expect(statements.cf.lines[0]?.amount_minor, 'cash flow profit = P&L profit').toBe(profit(statements.pl, 'profit_for_period'))
  const total = (code: string) => profit(statements.bs, code) ?? NaN
  expect(total('total_assets') + total('current_liabilities'), 'total assets + current liabilities (negative) = net assets').toBe(total('net_assets'))
  expect(total('net_assets'), 'net assets = total equity').toBe(total('total_equity'))
  return { lines, accounts }
}

/** The Day 8 trial balance's closing column equals Day 2's trial balance at the same date, account by account (H1). */
export async function expectDay2TrialBalanceEquals(api: UserApi, companyId: number, from: string, to: string): Promise<number> {
  const tb = await api.get<{ rows: { code: string; closing_debit_minor: number; closing_credit_minor: number }[]; closing_debit_total_minor: number; closing_credit_total_minor: number }>(
    `/reports/trial-balance?company_id=${companyId}&date_from=${from}&date_to=${to}`,
  )
  const day2 = await api.get<{ rows: { code: string; debit_minor: number; credit_minor: number }[]; total_debit_minor: number; total_credit_minor: number }>(`/trial-balance?company_id=${companyId}&as_at=${to}`)
  const nonZero = tb.rows.filter((row) => row.closing_debit_minor !== 0 || row.closing_credit_minor !== 0)
  expect(
    nonZero.map((row) => [row.code, row.closing_debit_minor, row.closing_credit_minor]),
    "the Day 8 closing column equals Day 2's trial balance",
  ).toEqual(day2.rows.filter((row) => row.debit_minor !== 0 || row.credit_minor !== 0).map((row) => [row.code, row.debit_minor, row.credit_minor]))
  expect([tb.closing_debit_total_minor, tb.closing_credit_total_minor]).toEqual([day2.total_debit_minor, day2.total_credit_minor])
  return nonZero.length
}

// ---- Journals as the API holds them ---------------------------------------------------------------------------------------------------------

export interface JournalHead {
  id: number
  journal_number: string | null
  gl_date: string
  status: string
  source: string
  description: string
}
interface JournalDetail {
  gl_date: string
  lines: { line_number: number; account: { code: string }; side: string; currency_code: string; transaction_amount_minor: number; functional_amount_minor: number }[]
}

export const journalHeadsOf = async (api: UserApi, companyId: number): Promise<JournalHead[]> => api.get<JournalHead[]>(`/journals?company_id=${companyId}`)

const signatureOfSpec = (spec: ScenarioJournal): string =>
  JSON.stringify([spec.gl_date, [...spec.lines].sort((a, b) => a.line - b.line).map((line) => [line.account, line.side, line.txn_currency, line.txn_amount_minor, line.functional_amount_minor])])
const signatureOfApi = (journal: JournalDetail): string =>
  JSON.stringify([journal.gl_date, [...journal.lines].sort((a, b) => a.line_number - b.line_number).map((line) => [line.account.code, line.side, line.currency_code, line.transaction_amount_minor, line.functional_amount_minor])])

/** The ids of the posted journals whose date, lines, sides, currencies and amounts equal the YAML spec (0 before the step, exactly 1 after). */
export async function postedJournalsEqual(api: UserApi, companyId: number, spec: ScenarioJournal): Promise<number[]> {
  const heads = (await journalHeadsOf(api, companyId)).filter((head) => head.status === 'posted' && head.gl_date === spec.gl_date)
  const found: number[] = []
  for (const head of heads) {
    const detail = await api.get<JournalDetail>(`/journals/${head.id}`)
    if (signatureOfApi(detail) === signatureOfSpec(spec)) found.push(head.id)
  }
  return found
}

// ---- H7: the shared e2e database timing ----------------------------------------------------------------------------------------------------

interface Period {
  name: string
  start_date: string
  end_date: string
  status: string
}

/**
 * H7 before and after every Day 8 spec on the shared e2e database: E-J1 is Proposed (journal pending approval), no H-J5 (no suspense_clearance journal,
 * the suspense item still open), the October period is open, and no MCUK period after the one that follows it is open. Returns the E-J1 revaluation id.
 */
export async function expectH7(api: UserApi, entity: string, label: string): Promise<number> {
  const h = barH()
  const e = barE()
  const companyId = await companyIdOf(api, entity)
  type Revaluation = { status: string; journal_status: string; revaluation_date: string; total_debit_minor: number; total_credit_minor: number }
  const revaluations = (await api.get<{ items: { id: number }[] }>(`/fx-revaluations?company_id=${companyId}`)).items
  const details: (Revaluation & { id: number })[] = []
  for (const item of revaluations) details.push({ id: item.id, ...(await api.get<Revaluation>(`/fx-revaluations/${item.id}`)) })
  const october = details.filter((item) => item.revaluation_date === e.inputs.revaluation_date)
  expect(october, `${label}: exactly one revaluation on the E-J1 date`).toHaveLength(1)
  const detail = october[0]
  if (!detail) throw new Error('unreachable')
  const eJ1 = journalSpec('E-J1')
  expect(detail.status, `${label}: E-J1 is Proposed`).toBe('proposed')
  expect(detail.journal_status, `${label}: E-J1's journal is not posted`).toBe('pending_approval')
  expect([detail.total_debit_minor, detail.total_credit_minor], `${label}: E-J1 equals the bar`).toEqual([eJ1.totals.dr_functional_minor, eJ1.totals.cr_functional_minor])
  const heads = await journalHeadsOf(api, companyId)
  expect(heads.filter((head) => head.source === 'suspense_clearance'), `${label}: no H-J5 (no suspense clearance journal)`).toHaveLength(0)
  expect(await postedJournalsEqual(api, companyId, journalSpec('H-J5')), `${label}: no journal equals H-J5`).toEqual([])
  const periods = (await api.get<Period[]>(`/financial-periods?company_id=${companyId}`)).sort((a, b) => a.start_date.localeCompare(b.start_date))
  const index = periods.findIndex((period) => period.start_date <= h.inputs.period.start && period.end_date >= h.inputs.period.end)
  expect(index, `${label}: the H period exists`).toBeGreaterThanOrEqual(0)
  expect(periods[index]?.status, `${label}: the H period (October) is open, never closed`).toBe('open')
  const later = periods.slice(index + 2).filter((period) => period.status === 'open')
  expect(later.map((period) => period.name), `${label}: no period after the month following October is open`).toEqual([])
  return detail.id
}

/**
 * Registers H7 for a whole spec file on the SHARED e2e database: beforeAll and afterAll run `expectH7` in every project (viewport) that runs any test of
 * the file, so a skipped or reordered test cannot skip the guard, and a failure fails the file's tests (before) or the run (after). Call once at the top level.
 */
export function guardH7(entity: string): void {
  const check = async (testInfo: TestInfo, when: string) => {
    test.setTimeout(180_000)
    const api = await apiAs(testInfo.project.use.baseURL ?? 'http://127.0.0.1:5174', D8_USERS.controller)
    try {
      await expectH7(api, entity, `H7 ${when} ${path.basename(testInfo.file)} (${testInfo.project.name})`)
    } finally {
      await api.dispose()
    }
  }
  // eslint-disable-next-line no-empty-pattern -- Playwright requires the object pattern as the first parameter of a hook
  test.beforeAll(async ({}, testInfo) => check(testInfo, 'before'))
  // eslint-disable-next-line no-empty-pattern
  test.afterAll(async ({}, testInfo) => check(testInfo, 'after'))
}

/**
 * What H7 means on the ISOLATED H database (spec 27, third pair): the plan's H7 row names the shared e2e database only (there E-J1 is Proposed and H-J5 absent;
 * here E-J1 is approved and posted and H-J5 is cleared, by construction). The isolated database must instead be unchanged by a read-only spec: before and after
 * the file, every journal of the H posted set (the 23, E-J1 and H-J5) is posted exactly once equal to the YAML, October holds exactly those 25 posted journals,
 * the whole journal list is the same length, and October is open. Registered with beforeAll and afterAll at every viewport.
 */
export function guardIsolatedH(baseURL: string, entity: string): void {
  const snapshot = async (when: string): Promise<{ journals: number; october: number }> => {
    test.setTimeout(300_000)
    const h = barH()
    const api = await apiAs(baseURL, D8_USERS.controller)
    try {
      const id = await companyIdOf(api, entity)
      const ids = [...h.inputs.close_sequence.before_attempt_1.posted, 'E-J1', 'H-J5']
      for (const journalId of ids) expect(await postedJournalsEqual(api, id, journalSpec(journalId)), `isolated H ${when}: ${journalId} is posted exactly once, equal to the YAML`).toHaveLength(1)
      const october = (await octoberPosted(api, id)).length
      expect(october, `isolated H ${when}: October holds exactly the ${ids.length} journals of the H set`).toBe(ids.length)
      const periods = await api.get<Period[]>(`/financial-periods?company_id=${id}`)
      expect(periods.find((period) => period.start_date <= h.inputs.period.start && period.end_date >= h.inputs.period.end)?.status, `isolated H ${when}: October is open`).toBe('open')
      return { journals: (await journalHeadsOf(api, id)).length, october }
    } finally {
      await api.dispose()
    }
  }
  let before: { journals: number; october: number } | undefined
  // eslint-disable-next-line no-empty-pattern -- Playwright requires the object pattern as the first parameter of a hook
  test.beforeAll(async ({}) => {
    before = await snapshot('before the spec')
  })
  // eslint-disable-next-line no-empty-pattern
  test.afterAll(async ({}) => {
    expect(before, 'the before snapshot was taken').toBeDefined()
    expect(await snapshot('after the spec'), 'the isolated H database is unchanged by the read-only spec').toEqual(before)
  })
}

/** The number of posted MCUK journals in the H period that Day 8 must find before D1: before_attempt_1 less the D1 journals (L5 counts as G-J2). */
export function octoberPostedBeforeD1(): number {
  return barH().inputs.close_sequence.before_attempt_1.posted.length - D1_IDS.length
}

export async function octoberPosted(api: UserApi, companyId: number): Promise<JournalHead[]> {
  const { start, end } = barH().inputs.period
  return (await journalHeadsOf(api, companyId)).filter((head) => head.status === 'posted' && head.gl_date >= start && head.gl_date <= end)
}

// ---- Reading a ZIP (stdlib in the backend's Python; no dependency) ---------------------------------------------------------------------------

/** The text of every file in a ZIP, by name. */
export function readZip(file: string): Record<string, string> {
  const python = path.join(REPO_ROOT, 'backend', '.venv', 'Scripts', 'python.exe')
  const output = execFileSync(
    python,
    ['-I', '-c', 'import json, sys, zipfile; z = zipfile.ZipFile(sys.argv[1]); print(json.dumps({n: z.read(n).decode("utf-8") for n in z.namelist()}))', file],
    { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 },
  )
  return JSON.parse(output) as Record<string, string>
}

/** A CSV with a header row into records (quoted cells and doubled quotes handled; CRLF or LF). */
export function parseCsv(text: string): Record<string, string>[] {
  const rows: string[][] = []
  let row: string[] = []
  let cell = ''
  let quoted = false
  for (let index = 0; index < text.length; index += 1) {
    const character = text.charAt(index)
    if (quoted) {
      if (character === '"' && text.charAt(index + 1) === '"') {
        cell += '"'
        index += 1
      } else if (character === '"') quoted = false
      else cell += character
    } else if (character === '"') quoted = true
    else if (character === ',') {
      row.push(cell)
      cell = ''
    } else if (character === '\n' || character === '\r') {
      if (character === '\r' && text.charAt(index + 1) === '\n') index += 1
      row.push(cell)
      cell = ''
      if (row.some((value) => value !== '')) rows.push(row)
      row = []
    } else cell += character
  }
  if (cell !== '' || row.length > 0) {
    row.push(cell)
    rows.push(row)
  }
  const [header, ...body] = rows
  if (!header) return []
  return body.map((values) => Object.fromEntries(header.map((name, index) => [name, values[index] ?? ''])))
}

export { apiAs, companyIdOf }
