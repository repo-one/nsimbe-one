import { readFileSync } from 'node:fs'

// Read from disk (not imported): the dev-server file allow-list stops at the frontend folder. Vitest runs from frontend/.
const text = readFileSync(`${process.cwd()}/../docs/financial-rules/bar/scenario-G.yaml`, 'utf-8')

/**
 * Reads the frozen bar at test time. Tests never copy a bar figure, identifier, date or wording into code: they read it
 * from `docs/financial-rules/bar/scenario-G.yaml` (never edited here).
 */
type YamlValue = string | number | boolean | YamlMap
interface YamlMap {
  [key: string]: YamlValue
}

function scalar(value: string): YamlValue {
  const trimmed = value.trim()
  if (/^-?\d+$/.test(trimmed)) return Number(trimmed)
  if (trimmed.length >= 2 && trimmed.startsWith('"') && trimmed.endsWith('"')) return trimmed.slice(1, -1)
  return trimmed
}

/** Reads the nested "key: value" blocks of the file; keys may hold hyphens (employee ids). List items are skipped and an inline {...} value is kept as raw text. */
function parseYamlMap(source: string): YamlMap {
  const root: YamlMap = {}
  const stack: { indent: number; map: YamlMap }[] = [{ indent: -1, map: root }]
  for (const raw of source.split(/\r?\n/)) {
    if (raw.trim() === '' || raw.trim().startsWith('#')) continue
    const indent = raw.length - raw.trimStart().length
    const match = /^([A-Za-z0-9_][A-Za-z0-9_-]*):(.*)$/.exec(raw.trim())
    if (!match) continue
    const [, key = '', rest = ''] = match
    while (stack.length > 1 && (stack[stack.length - 1] as { indent: number }).indent >= indent) stack.pop()
    const parent = (stack[stack.length - 1] as { map: YamlMap }).map
    if (rest.trim() === '') {
      const child: YamlMap = {}
      parent[key] = child
      stack.push({ indent, map: child })
    } else {
      parent[key] = scalar(rest)
    }
  }
  return root
}

const bar = parseYamlMap(text)
const map = (name: string, parent: YamlMap): YamlMap => parent[name] as YamlMap

const inputs = map('inputs', bar)
const expected = map('expected', bar)

export const BAR_G_SCOPE_WARNING = inputs.scope_warning as string
export const BAR_G_RUN = map('run', inputs) as { id: string; pay_period_start: string; pay_period_end: string; pay_date: string; gl_date: string; net_pay_paid_from: string }

/** `expected.per_employee`: employee id -> the twelve component values, by their YAML key names. */
export const BAR_G_PER_EMPLOYEE = map('per_employee', expected) as unknown as Record<string, Record<string, number>>
/** `expected.totals`. */
export const BAR_G_TOTALS = map('totals', expected) as unknown as Record<string, number>
/** `expected.figures`: the bar's own key names (the two ledger balances carry the date). */
export const BAR_G_FIGURES = map('figures', expected) as unknown as Record<string, number>

export interface BarJournalLine {
  line: number
  account: string
  side: 'Dr' | 'Cr'
  txn_currency: string
  txn_amount_minor: number
  rate: string
  functional_amount_minor: number
  dimensions: Record<string, string>
}

/** `expected.journals[*].lines`: the inline `- {line: 1, account: "6000", ...}` rows, by journal id (`G-J1`, `G-J2`). */
function journalLines(): Record<string, BarJournalLine[]> {
  const found: Record<string, BarJournalLine[]> = {}
  let current = ''
  for (const raw of text.split(/\r?\n/)) {
    const id = /^\s*- id: (G-J\d+)\s*$/.exec(raw)
    if (id) {
      current = id[1] as string
      found[current] = []
      continue
    }
    const line = /^\s*- \{line: (\d+), account: "(\d+)", side: (Dr|Cr), txn_currency: (\w+), txn_amount_minor: (\d+), rate: "([\d.]+)", functional_amount_minor: (\d+), dimensions: \{(.*)\}\}\s*$/.exec(raw)
    if (line && current) {
      const dimensions: Record<string, string> = {}
      for (const part of (line[8] ?? '').split(',').filter((entry) => entry.trim() !== '')) {
        const [key = '', value = ''] = part.split(':')
        dimensions[key.trim()] = value.trim()
      }
      found[current]?.push({
        line: Number(line[1]),
        account: line[2] as string,
        side: line[3] as 'Dr' | 'Cr',
        txn_currency: line[4] as string,
        txn_amount_minor: Number(line[5]),
        rate: line[6] as string,
        functional_amount_minor: Number(line[7]),
        dimensions,
      })
    }
  }
  return found
}

const lines = journalLines()
export const BAR_G_J1_LINES = lines['G-J1'] ?? []
export const BAR_G_J2_LINES = lines['G-J2'] ?? []
