import { expect, type Locator, type Page } from '@playwright/test'
import { apiAs, companyIdOf, type UserApi } from './d4'
import { fxSentence, type Formatter } from './d3'
import { money } from './helpers'
import { journalOf, loadScenarioA, loadScenarioContract, loadScenarioE, loadScenarioH, type ScenarioJournal, type ScenarioLine } from './scenarios'

/**
 * Day 5 demo actors (docs/architecture/day-05-plan.md, "Demo actors (MCUK, bar)" and "MPME").
 * Everything bar-specific (figures, identifiers, dates, rates) is read from the YAML at run time; nothing is copied here.
 */
export const D5_USERS = {
  projectAccountant: 'hannah.doyle', // registers the contract, links milestone M1 (Project Accountant: contracts.manage, no fx.read)
  arOfficer: 'emma.whitfield', // K-J1 invoice and K-J2 receipt
  financeManager: 'james.holloway', // approves K-J1 and BF-J1
  financialController: 'richard.ashworth', // approves K-J2; sees (and does not click) Approve on E-J1
  treasury: 'harriet.lowe', // prepares E-J1
  apOfficer: 'sophie.hartley', // BF-J1 (Day 3 AP actor)
  groupFd: 'nicholas.ashdown',
  projectManager: 'michael.brennan', // contracts.read but no fx.read
  employee: 'maria.santos', // MPME employee: no Day 5 right at all
  auditor: 'samuel.fenwick', // MCUK auditor: fx.read and contracts.read, nothing to prepare or approve
  // MPME (non-bar FX close in the browser)
  mpmeArOfficer: 'rajesh.nair',
  mpmeFinanceManager: 'ahmed.alzaabi',
  mpmeTreasury: 'mariam.alhashimi',
  mpmeFinanceDirector: 'omar.haddad',
} as const

export const barE = () => loadScenarioE()
export const barK = () => loadScenarioContract()

// ---- Integer money arithmetic (HALF_UP on the absolute value, sign re-applied; CONVENTIONS section 3) ----------------------------------

/** "0.8725" -> { int: 8725n, scale: 10000n }; no float anywhere. */
function scaled(rate: string): { int: bigint; scale: bigint } {
  const [whole = '0', fraction = ''] = rate.split('.')
  return { int: BigInt(`${whole}${fraction}`), scale: 10n ** BigInt(fraction.length) }
}

/** HALF_UP(minor x rate) as an integer, sign re-applied. */
export function convertHalfUp(minor: number, rate: string): number {
  const { int, scale } = scaled(rate)
  const magnitude = BigInt(Math.abs(minor)) * int
  let quotient = magnitude / scale
  if ((magnitude % scale) * 2n >= scale) quotient += 1n
  return minor < 0 ? -Number(quotient) : Number(quotient)
}

/** Whether HALF_UP(minor x rate) landed exactly on a half (so the rounding rule, not truncation, decided it). */
export function isExactHalf(minor: number, rate: string): boolean {
  const { int, scale } = scaled(rate)
  return (BigInt(Math.abs(minor)) * int * 2n) % (scale * 2n) === scale
}

/** "EUR 750,000.00 Dr" / "£650,500.00 Dr" / "EUR 1,000.00 Cr": a signed balance as the screens write it. */
export function balanceText(minor: number, code: string, fmt: Formatter): string {
  if (minor === 0) return fmt(0, code)
  return `${fmt(Math.abs(minor), code)} ${minor > 0 ? 'Dr' : 'Cr'}`
}

export const signed = (minor: number, side: 'Dr' | 'Cr'): number => (side === 'Dr' ? minor : -minor)

// ---- E: the three items, as the bar states them -----------------------------------------------------------------------------------------

export interface ExpectedItem {
  item: string
  account: string
  currency: string
  /** The counterparty code or bank account code the item row shows. */
  party: string
  reference: string
  balanceMinor: number
  carryingMinor: number
  rate: string
  revaluedMinor: number
  unrealisedMinor: number
  kind: 'Bank' | 'Debtor' | 'Creditor'
}

const numberFigure = (figures: Record<string, number | string>, key: string): number => {
  const value = figures[key]
  if (typeof value !== 'number') throw new Error(`The bar has no numeric figure ${key}`)
  return value
}

/** E1..E3 from scenario-E.yaml: balance, carrying, closing rate, revalued and unrealised (signed Dr +). Nothing typed. */
export function expectedItems(): ExpectedItem[] {
  const e = barE()
  const journal = journalOf(e.expected.journals, 'E-J1')
  const currency = journal.lines[0]?.txn_currency ?? 'EUR'
  return e.inputs.open_foreign_currency_monetary_balances.map((input) => {
    const key = input.item.toLowerCase()
    const sourceLines = journal.lines.filter((line) => (line.dimensions.source_item ?? '').split(' ')[0] === input.item && line.account === input.account)
    const itemLine = sourceLines[0]
    if (!itemLine) throw new Error(`E-J1 has no line for ${input.item}`)
    const party = itemLine.dimensions.customer ?? itemLine.dimensions.supplier ?? (itemLine.dimensions.source_item ?? '').split(' ')[1] ?? ''
    return {
      item: input.item,
      account: input.account,
      currency,
      party,
      reference: referenceOf(journal, itemLine),
      balanceMinor: signed(input.eur_balance_minor, input.eur_balance_side),
      carryingMinor: signed(input.gbp_carrying_minor, input.gbp_carrying_side),
      rate: e.inputs.closing_rate,
      revaluedMinor: signed(numberFigure(e.expected.figures, `${key}_revalued_minor`), input.gbp_carrying_side),
      unrealisedMinor: numberFigure(e.expected.figures, `${key}_unrealised_fx_minor`),
      kind: input.account === '1020' ? 'Bank' : input.account === '1100' ? 'Debtor' : 'Creditor',
    }
  })
}

/** The reference a revaluation line carries: the invoice, else the bank account code of its item (the pair partner for a 7200 line). */
export function referenceOf(journal: ScenarioJournal, line: ScenarioLine): string {
  const direct = line.dimensions.invoice ?? (line.dimensions.source_item ?? '').split(' ')[1]
  if (direct) return direct
  const item = (line.dimensions.source_item ?? '').split(' ')[0]
  const partner = journal.lines.find((other) => other !== line && (other.dimensions.source_item ?? '').split(' ')[0] === item && (other.dimensions.invoice ?? (other.dimensions.source_item ?? '').split(' ')[1]))
  if (!partner) return ''
  return partner.dimensions.invoice ?? (partner.dimensions.source_item ?? '').split(' ')[1] ?? ''
}

export const lineParty = (line: ScenarioLine): string => line.dimensions.customer ?? line.dimensions.supplier ?? line.dimensions.contractor ?? ''

// ---- Screens: the revaluation item table and journal-lines table ----------------------------------------------------------------------

/** The items table (preview "Items to revalue" or detail "Revalued items"): Item n / account / currency / party / reference / balance / carrying / closing rate / revalued / unrealised. */
export async function expectItemRows(region: Locator, items: ExpectedItem[], fmt: Formatter, functional: string, label: string): Promise<void> {
  const rows = region.locator('tbody tr')
  await expect(rows, `${label}: item count`).toHaveCount(items.length)
  for (const [index, item] of items.entries()) {
    const row = rows.nth(index)
    const at = `${label} ${item.item}`
    await expect(row.locator('th'), `${at} account`).toContainText(`Item ${index + 1}`)
    await expect(row.locator('th'), `${at} account`).toContainText(item.account)
    await expect(row.locator('th'), `${at} kind`).toContainText(item.kind)
    const cells = row.locator('td')
    await expect(cells.nth(0), `${at} currency`).toHaveText(item.currency)
    await expect(cells.nth(1), `${at} counterparty or bank account`).toContainText(item.party)
    await expect(cells.nth(2), `${at} reference`).toContainText(item.reference)
    await expect(cells.nth(3), `${at} transaction balance and side`).toHaveText(balanceText(item.balanceMinor, item.currency, fmt))
    await expect(cells.nth(4), `${at} carrying amount and side`).toHaveText(balanceText(item.carryingMinor, functional, fmt))
    await expect(cells.nth(5), `${at} closing rate`).toHaveText(item.rate)
    await expect(cells.nth(6), `${at} revalued and side`).toHaveText(balanceText(item.revaluedMinor, functional, fmt))
    await expect(cells.nth(7), `${at} unrealised FX`).toHaveText(fxSentence(item.unrealisedMinor, fmt, functional))
  }
}

export interface ExpectedLine {
  line: number
  account: string
  side: 'Dr' | 'Cr'
  currency: string
  transactionMinor: number
  rate: string
  functionalMinor: number
  party: string
  reference: string
}

export const expectedLinesOf = (journal: ScenarioJournal): ExpectedLine[] =>
  journal.lines.map((line) => ({
    line: line.line,
    account: line.account,
    side: line.side,
    currency: line.txn_currency,
    transactionMinor: line.txn_amount_minor,
    rate: line.rate,
    functionalMinor: line.functional_amount_minor,
    party: lineParty(line),
    reference: referenceOf(journal, line),
  }))

/**
 * Revaluation journal lines from items (the plan's AC6): a pair per item with a non-zero adjustment, debit line first, item
 * line transaction amount 0 in the item's currency at the closing rate, 7200 line in the functional currency at 1.0000.
 */
export function revaluationLinesOf(items: { account: string; currency: string; rate: string; unrealisedMinor: number; party: string; reference: string }[], functional: string): ExpectedLine[] {
  const lines: ExpectedLine[] = []
  for (const item of items) {
    if (item.unrealisedMinor === 0) continue
    const magnitude = Math.abs(item.unrealisedMinor)
    const itemLine = (side: 'Dr' | 'Cr'): ExpectedLine => ({ line: 0, account: item.account, side, currency: item.currency, transactionMinor: 0, rate: item.rate, functionalMinor: magnitude, party: item.party.startsWith('BA-') ? '' : item.party, reference: item.reference })
    const fxLine = (side: 'Dr' | 'Cr'): ExpectedLine => ({ line: 0, account: '7200', side, currency: functional, transactionMinor: magnitude, rate: '1.0000', functionalMinor: magnitude, party: '', reference: item.reference })
    if (item.unrealisedMinor > 0) lines.push(itemLine('Dr'), fxLine('Cr'))
    else lines.push(fxLine('Dr'), itemLine('Cr'))
  }
  return lines.map((line, index) => ({ ...line, line: index + 1 }))
}

/** The journal-lines table of an FX document ("Revaluation journal lines", "Proposed revaluation journal lines", ...), line by line. */
export async function expectFxJournalLines(region: Locator, lines: ExpectedLine[], fmt: Formatter, functional: string, label: string): Promise<void> {
  const rows = region.locator('tbody tr')
  await expect(rows, `${label}: line count`).toHaveCount(lines.length)
  for (const [index, line] of lines.entries()) {
    const row = rows.nth(index)
    const at = `${label} line ${line.line}`
    await expect(row.locator('th'), `${at} number`).toHaveText(String(line.line))
    const cells = row.locator('td')
    await expect(cells.nth(0), `${at} account`).toContainText(line.account)
    await expect(cells.nth(1), `${at} side`).toHaveText(line.side === 'Dr' ? 'Debit (Dr)' : 'Credit (Cr)')
    await expect(cells.nth(2), `${at} functional amount`).toHaveText(fmt(line.functionalMinor, functional))
    const transaction = line.transactionMinor === 0 && line.currency !== functional ? `0.00 ${line.currency} (revaluation)` : `${money(line.transactionMinor, '')} ${line.currency}`
    await expect(cells.nth(3), `${at} transaction amount and rate`).toHaveText(`${transaction} @ ${line.rate}`)
    await expect(cells.nth(4), `${at} counterparty`).toHaveText(line.party === '' ? 'None' : line.party)
    await expect(cells.nth(5), `${at} reference`).toContainText(line.reference === '' ? 'None' : line.reference)
  }
}

interface ApiFxLine {
  line_number: number
  account_code: string
  side: 'Dr' | 'Cr'
  currency_code: string
  transaction_amount_minor: number
  exchange_rate: string
  functional_amount_minor: number
  counterparty_code: string | null
  reference: string | null
}

const sameRateText = (actual: string, expected: string): boolean => {
  const strip = (value: string) => (value.includes('.') ? value.replace(/0+$/, '').replace(/\.$/, '') : value)
  return strip(actual) === strip(expected)
}

/** The API's journal lines equal the expected ones (account, side, currency, transaction amount, rate, functional amount, counterparty, reference). */
export function expectApiLines(actual: ApiFxLine[], expected: ExpectedLine[], label: string): void {
  expect(actual, `${label} (API) line count`).toHaveLength(expected.length)
  for (const [index, line] of expected.entries()) {
    const found = actual[index]
    const at = `${label} line ${line.line} (API)`
    if (!found) throw new Error(`${at} is missing`)
    expect(found.line_number, `${at} number`).toBe(line.line)
    expect(found.account_code, `${at} account`).toBe(line.account)
    expect(found.side, `${at} side`).toBe(line.side)
    expect(found.currency_code, `${at} currency`).toBe(line.currency)
    expect(found.transaction_amount_minor, `${at} transaction amount`).toBe(line.transactionMinor)
    expect(sameRateText(found.exchange_rate, line.rate), `${at} rate ${found.exchange_rate} vs ${line.rate}`).toBe(true)
    expect(found.functional_amount_minor, `${at} functional amount`).toBe(line.functionalMinor)
    expect(found.counterparty_code, `${at} counterparty`).toBe(line.party === '' ? null : line.party)
    expect(found.reference ?? '', `${at} reference`).toBe(line.reference)
  }
}

// ---- The €2m contract: the 17 figures -------------------------------------------------------------------------------------------------------

/** Where the YAML names a figure's currency ("..._eur_...") the amount is in the contract's currency; otherwise in the functional currency. */
export function figureCurrency(key: string, contractCurrency: string, functional: string): string {
  return key.includes(`_${contractCurrency.toLowerCase()}_`) ? contractCurrency : functional
}

/** Realised, unrealised, movement and recognised FX are signed figures shown in words ("Gain of ..."). */
export const isGainLossFigure = (key: string): boolean => /(^|_)fx(_|$)/.test(key)

export function contractFigureText(key: string, minor: number, contractCurrency: string, functional: string, fmt: Formatter): string {
  const code = figureCurrency(key, contractCurrency, functional)
  return isGainLossFigure(key) ? fxSentence(minor, fmt, functional) : fmt(minor, code)
}

/** All 17 `expected.figures` of the contract YAML against the figures panel, by test id `figure-{yaml key}`. Returns how many were checked. */
export async function expectContractFigures(page: Page, fmt: Formatter, functional: string): Promise<number> {
  const contract = barK()
  const currency = journalOf(contract.expected.journals, 'K-J1').lines[0]?.txn_currency ?? ''
  const entries = Object.entries(contract.expected.figures)
  for (const [key, minor] of entries) {
    const figure = page.getByTestId(`figure-${key}`)
    await expect(figure, `figure ${key} is on screen`).toHaveCount(1)
    const text = contractFigureText(key, minor, currency, functional, fmt)
    await expect(figure.locator('dd'), `figure ${key}`).toContainText(text)
    const shown = (await figure.locator('dd').innerText()).trim()
    expect(shown.startsWith(text), `${key}: "${shown}" starts with "${text}"`).toBe(true)
  }
  return entries.length
}

// ---- Ordering guard for the Day 5 bar journey --------------------------------------------------------------------------------------------------

interface JournalRow {
  journal_number: string | null
  source: string
  status: string
  source_reference: string | null
  description: string
}

/**
 * Before Day 5: MCUK holds the opening-balance journal, the A/B/C journals, the L-journals and G-J2 stand-in and D's two
 * adjustment journals, and NOT K-J1, K-J2, BF-J1 or any revaluation. Anything else is an ordering or state problem; it fails loudly.
 */
export async function requireDayFourStateOnly(api: UserApi, entity: string): Promise<void> {
  const a = loadScenarioA()
  const h = loadScenarioH()
  const k = barK()
  const bf = journalOf(h.expected.journals, 'BF-J1').lines.map((line) => line.dimensions.invoice).find((value) => value !== undefined)
  if (!bf) throw new Error('BF-J1 names no invoice')
  const journals = await api.get<JournalRow[]>(`/journals?company_id=${await companyIdOf(api, entity)}`)
  const sources = new Set(journals.filter((journal) => journal.status === 'posted').map((journal) => journal.source))
  const problems: string[] = []
  for (const source of ['opening_balance', 'manual', 'ap_invoice', 'ap_payment', 'ar_invoice', 'ar_receipt', 'bank_charges', 'bank_suspense']) {
    if (!sources.has(source)) problems.push(`no posted ${source} journal (the Day 2-4 journeys have not all run)`)
  }
  const referenced = (reference: string) => journals.some((journal) => journal.source_reference === reference || journal.description.includes(reference))
  if (!referenced(a.inputs.supplier_invoice.id)) problems.push(`A-J1 (${a.inputs.supplier_invoice.id}) is missing`)
  for (const [what, reference] of [['K-J1', k.inputs.m1_invoice.id], ['BF-J1', bf]] as const) {
    if (referenced(reference)) problems.push(`${what} (${reference}) already exists`)
  }
  const day5 = journals.filter((journal) => ['fx_revaluation', 'fx_conversion', 'intercompany'].includes(journal.source))
  if (day5.length > 0) problems.push(`${day5.length} Day 5 journal(s) already exist (${day5.map((journal) => journal.source).join(', ')})`)
  if (problems.length > 0) {
    throw new Error(
      `Ordering violated before the Day 5 bar journey in ${entity}: ${problems.join('; ')}. Run the Day 2-4 journeys first in the same run, for example: npx playwright test tests/e2e/10-gl-bar-journey.spec.ts tests/e2e/12-ap-bar-journey-a.spec.ts tests/e2e/13-contractor-bar-journey-b.spec.ts tests/e2e/14-ar-bar-journey-c.spec.ts tests/e2e/16-bank-bar-journey-d.spec.ts tests/e2e/18-fx-bar-journey.spec.ts --project=desktop-1920`,
    )
  }
}

/** Opens the Treasury tab by its name from the section tabs. */
export async function openTreasuryTab(page: Page, tab: string): Promise<void> {
  await page.getByRole('navigation', { name: 'FX and Treasury sections' }).getByRole('link', { name: tab, exact: true }).click()
}

export { apiAs, companyIdOf }
