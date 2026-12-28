import { readFileSync } from 'node:fs'

// Read from disk (not imported) because the dev-server file allow-list stops at the frontend folder. Vitest runs from frontend/.
const scenarioF = readFileSync(`${process.cwd()}/../docs/financial-rules/bar/scenario-F.yaml`, 'utf-8')

/**
 * Reads the frozen bar at test time. Tests never copy a bar figure, identifier or date into code: they read it from
 * `docs/financial-rules/bar/scenario-F.yaml` (never edited here). This is a reader for the flat `key: value` and nested
 * block shape that file uses; an inline `{...}` or `[...]` value is kept as raw text.
 */
export type YamlValue = string | number | boolean | YamlMap
export interface YamlMap {
  [key: string]: YamlValue
}

function scalar(text: string): YamlValue {
  const value = text.trim()
  if (/^-?\d+$/.test(value)) return Number(value)
  if (value === 'true') return true
  if (value === 'false') return false
  if (value.length >= 2 && value.startsWith('"') && value.endsWith('"')) return value.slice(1, -1)
  return value
}

export function parseYamlMap(text: string): YamlMap {
  const root: YamlMap = {}
  const stack: { indent: number; map: YamlMap }[] = [{ indent: -1, map: root }]
  for (const raw of text.split(/\r?\n/)) {
    if (raw.trim() === '' || raw.trim().startsWith('#')) continue
    const indent = raw.length - raw.trimStart().length
    const match = /^([A-Za-z0-9_]+):(.*)$/.exec(raw.trim())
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

const bar = parseYamlMap(scenarioF)

const section = (name: string, parent: YamlMap): YamlMap => parent[name] as YamlMap

/** `expected.figures` of scenario F: the 24 figures, by their exact key names. */
export const BAR_F_FIGURES = section('figures', section('expected', bar)) as Record<string, number | string | boolean>
const inputs = section('inputs', bar)
export const BAR_F_REPORTING_DATE = inputs.reporting_date as string
export const BAR_F_PROJECT = section('project', inputs) as { code: string; name: string }

/** `inputs.actual_cost_breakdown` and `inputs.open_commitments_breakdown`, keyed by category (the YAML keys end `_minor`). */
function byCategory(map: YamlMap): Record<string, number> {
  return Object.fromEntries(Object.entries(map).map(([key, value]) => [key.replace(/_minor$/, ''), value as number]))
}
export const BAR_F_ACTUAL_BREAKDOWN = byCategory(section('actual_cost_breakdown', inputs))
export const BAR_F_COMMITTED_BREAKDOWN = byCategory(section('open_commitments_breakdown', inputs))
