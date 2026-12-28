import { readFileSync } from 'node:fs'
import { parseYamlMap, type YamlMap, type YamlValue } from '../projects/barFixture'

// Read from disk (not imported) because the dev-server file allow-list stops at the frontend folder. Vitest runs from frontend/.
const scenarioB = readFileSync(`${process.cwd()}/../docs/financial-rules/bar/scenario-B.yaml`, 'utf-8')

/**
 * Reads the frozen bar's scenario B at test time. Tests never copy a bar figure, identifier or date into code: they read it
 * from `docs/financial-rules/bar/scenario-B.yaml` (never edited here).
 */
const bar = parseYamlMap(scenarioB)
const section = (name: string, parent: YamlMap): YamlMap => parent[name] as YamlMap

/** An inline `{key: value, key: "text"}` value of the YAML as a map of text. */
export function inlineMap(value: YamlValue | undefined): Record<string, string> {
  if (typeof value !== 'string') throw new Error('Expected an inline map in the bar YAML')
  const out: Record<string, string> = {}
  for (const part of value.replace(/^\{/, '').replace(/\}$/, '').split(/,\s*(?=[A-Za-z_]+:)/)) {
    const at = part.indexOf(':')
    out[part.slice(0, at).trim()] = part
      .slice(at + 1)
      .trim()
      .replace(/^"|"$/g, '')
  }
  return out
}

const inputs = section('inputs', bar)

/** `expected.figures` of scenario B: the 10 figures, by their exact key names. */
export const BAR_B_FIGURES = section('figures', section('expected', bar)) as Record<string, number | string>
export const BAR_B_TIMESHEET = section('timesheet', inputs) as { id: string; period_start: string; period_end: string; submitted_date: string }
export const BAR_B_ASSIGNMENT = section('assignment', inputs) as { id: string }
export const BAR_B_CONTRACTOR = inlineMap(inputs.contractor) as { name: string; code: string }
export const BAR_B_RATE = inlineMap(inputs.rate)
export const BAR_B_SELF_BILL = inlineMap(inputs.payable_document)
export const BAR_B_PAYMENT = inlineMap(inputs.payment)
export const BAR_B_DISPUTE_REASON = inputs.dispute_reason as string
export const BAR_B_DISPUTE_STATUS = inputs.dispute_status_at_2026_10_31 as string
export const BAR_B_HOURS = { submitted: inputs.hours_submitted as string, approved: inputs.hours_approved as string, disputed: inputs.hours_disputed as string }
export const BAR_B_APPROVAL_DATE = inputs.approval_date as string

/** Hours as the API sends them: 2 dp text ("140.0" in the YAML becomes "140.00"). */
export const hours2dp = (value: number | string): string => {
  const [whole = '0', fraction = ''] = String(value).split('.')
  return `${whole}.${fraction.padEnd(2, '0').slice(0, 2)}`
}
