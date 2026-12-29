import { readFileSync } from 'node:fs'

// Read from disk (not imported): the dev-server file allow-list stops at the frontend folder. Vitest runs from frontend/.
const bar = (name: string): string => readFileSync(`${process.cwd()}/../docs/financial-rules/bar/${name}`, 'utf-8')
const scenarioH = bar('scenario-H.yaml')
const scenarioC = bar('scenario-C.yaml')

/**
 * Reads the frozen bar at test time (scenario H, and scenario C for the retention disclosure). Tests never copy a bar figure,
 * account, date or wording into code: they read it from `docs/financial-rules/bar/` (never edited here). The YAML rows of H are
 * flow maps on one line each (`- {line: "...", amount_minor: 1}`), which this reader parses.
 */
export interface BarRow {
  [key: string]: string | number | undefined
}

/** The lines of `expected.<name>` (the block that starts with two spaces of indent under `expected:`). */
function block(name: string): string[] {
  const lines = scenarioH.split(/\r?\n/)
  const expectedAt = lines.findIndex((line) => line === 'expected:')
  const start = lines.findIndex((line, index) => index > expectedAt && line.startsWith(`  ${name}:`))
  if (expectedAt < 0 || start < 0) throw new Error(`scenario-H.yaml has no expected.${name}`)
  const out: string[] = []
  for (const line of lines.slice(start + 1)) {
    if (line.trim() !== '' && !line.startsWith('   ')) break
    out.push(line)
  }
  return out
}

function parseFlow(text: string): BarRow {
  const inner = text.slice(text.indexOf('{') + 1, text.lastIndexOf('}'))
  const row: BarRow = {}
  for (const match of inner.matchAll(/(\w+):\s*("([^"]*)"|[^,}]+)/g)) {
    const [, key = '', raw = '', quoted] = match
    row[key] = quoted !== undefined ? quoted : /^-?\d+$/.test(raw.trim()) ? Number(raw.trim()) : raw.trim()
  }
  return row
}

const rowsOf = (lines: string[]): BarRow[] => lines.filter((line) => line.trim().startsWith('- {')).map(parseFlow)

/** A statement's rows in file order. */
export const BAR_H_PL = rowsOf(block('profit_and_loss'))
export const BAR_H_BS = rowsOf(block('balance_sheet'))
export const BAR_H_CF = rowsOf(block('cash_flow'))

const tbLines = block('closing_trial_balance')
export const BAR_H_TB_ROWS = rowsOf(tbLines.slice(tbLines.findIndex((line) => line.trim() === 'rows:') + 1).filter((line) => line.trim().startsWith('- {')))
export const BAR_H_TB_TOTALS = parseFlow(tbLines.find((line) => line.trim().startsWith('totals:')) ?? '')
export const BAR_H_ZERO_ACCOUNTS: string[] = [...(tbLines.find((line) => line.trim().startsWith('zero_balance_accounts:')) ?? '').matchAll(/"(\d+)"/g)].map((match) => match[1] as string)

/** `inputs.period`: the statement period (also the year to date: it is the first month of the year). */
const yamlValue = (key: string, source = scenarioH): string => new RegExp(`^\\s+${key}:\\s*"?([^"\\n]+)"?\\s*$`, 'm').exec(source)?.[1]?.trim() ?? ''
export const BAR_H_PERIOD = { start: yamlValue('start'), end: yamlValue('end') }

/** The retention row's note ("of which N minor due after more than one year"), and scenario C's own figure for the same release. */
export const BAR_H_RETENTION_NOTE_MINOR = Number(/(\d+) minor due after more than one year/.exec(BAR_H_BS.find((row) => typeof row.note === 'string')?.note as string)?.[1] ?? Number.NaN)
export const BAR_C_RELEASE_2_MINOR = Number(yamlValue('release_2_2027_11_22_minor', scenarioC))

/**
 * YAML line label -> app line code (plan, "YAML line -> app line code"). The labels embed workings in brackets, so a rule matches
 * the label text before the brackets. A line with no rule, or a rule with no line, fails the coverage test.
 */
export const LINE_CODES: Record<'pl' | 'bs' | 'cf', [RegExp, string][]> = {
  pl: [
    [/^Contract revenue/, 'acct_4000'],
    [/^Direct materials/, 'acct_5100'],
    [/^Subcontractor costs/, 'acct_5200'],
    [/^Gross profit/, 'gross_profit'],
    [/^Payroll costs/, 'payroll_costs'],
    [/^Utilities/, 'acct_6300'],
    [/^Bank charges/, 'acct_6500'],
    [/^Insurance/, 'acct_6700'],
    [/^Depreciation/, 'acct_6800'],
    [/^Operating profit/, 'operating_profit'],
    [/^Realised FX gain/, 'acct_7100'],
    [/^Unrealised FX gain/, 'acct_7200'],
    [/^Profit before tax/, 'profit_before_tax'],
    [/^Tax/, 'tax'],
    [/^Profit for the period/, 'profit_for_period'],
  ],
  bs: [
    [/^Plant and equipment, net/, 'ppe_net'],
    [/^Non-current assets/, 'non_current_assets'],
    [/^Trade debtors/, 'trade_debtors'],
    [/^Contract asset . retentions/, 'contract_asset_retentions'],
    [/^Contract asset . unbilled work/, 'contract_asset_unbilled'],
    [/^Employee loans/, 'employee_loans'],
    [/^Prepayments/, 'prepayments'],
    [/^Cash at bank/, 'cash_at_bank'],
    [/^Current assets/, 'current_assets'],
    [/^Total assets/, 'total_assets'],
    [/^Trade creditors/, 'trade_creditors'],
    [/^Accruals/, 'accruals'],
    [/^PAYE and NIC payable/, 'paye_nic_payable'],
    [/^Pension contributions payable/, 'pension_payable'],
    [/^Current liabilities/, 'current_liabilities'],
    [/^Net assets/, 'net_assets'],
    [/^Share capital/, 'share_capital'],
    [/^Retained earnings brought forward/, 'retained_earnings_bf'],
    [/^Profit for the period/, 'profit_for_period'],
    [/^Total equity/, 'total_equity'],
  ],
  cf: [
    [/^Profit for the period/, 'profit_for_period'],
    [/^Add back depreciation/, 'addback_depreciation'],
    [/^Less unrealised FX gain on cash/, 'less_unrealised_fx_cash'],
    [/^Increase in trade debtors/, 'wc_trade_debtors'],
    [/^Increase in contract asset - retentions/, 'wc_retentions'],
    [/^Increase in contract asset$/, 'wc_contract_asset'],
    [/^Decrease in employee loans/, 'wc_employee_loans'],
    [/^Decrease in prepayments/, 'wc_prepayments'],
    [/^Decrease in deposits and other receivables/, 'wc_deposits'],
    [/^Increase in trade creditors/, 'wc_trade_creditors'],
    [/^Increase in accruals/, 'wc_accruals'],
    [/^Increase in payroll liabilities/, 'wc_payroll_liabilities'],
    [/^Net cash from operating activities/, 'net_cash_operating'],
    [/^Investing activities/, 'investing'],
    [/^Financing activities/, 'financing'],
    [/^Net increase in cash before FX/, 'net_increase_before_fx'],
    [/^Effect of exchange rate changes on cash/, 'fx_effect_cash'],
    [/^Net increase in cash$/, 'net_increase_cash'],
    [/^Cash at 1 /, 'cash_opening'],
    [/^Cash at 31 /, 'cash_closing'],
  ],
}

/** The statement's rows as `{code, label, amount_minor}` in file order; throws when a YAML line matches no rule or more than one. */
export function barLines(kind: 'pl' | 'bs' | 'cf'): { code: string; label: string; amount_minor: number; note?: string }[] {
  const rows = kind === 'pl' ? BAR_H_PL : kind === 'bs' ? BAR_H_BS : BAR_H_CF
  return rows.map((row) => {
    const label = String(row.line)
    const matches = LINE_CODES[kind].filter(([pattern]) => pattern.test(label))
    if (matches.length !== 1) throw new Error(`scenario H ${kind} line "${label}" matches ${matches.length} rules`)
    return { code: (matches[0] as [RegExp, string])[1], label: label.replace(/\s*\(.*\)\s*$/, ''), amount_minor: Number(row.amount_minor), note: typeof row.note === 'string' ? row.note : undefined }
  })
}
