import path from 'node:path'

/**
 * Which spec files did the command line name? `npx playwright test <filter>...` takes positional test-file filters (a path, a file name or any
 * regular expression matched against the file's path); every other argument is an option, and some options take a value in the NEXT argument
 * (`--project desktop-1920`, `-g text`, `--workers 1`). Those values are not file filters. Pure (no Playwright import) so it can be checked with node.
 */
const VALUE_OPTIONS = new Set([
  '--project',
  '-p',
  '--grep',
  '-g',
  '--grep-invert',
  '--workers',
  '-j',
  '--reporter',
  '--config',
  '-c',
  '--timeout',
  '--retries',
  '--repeat-each',
  '--max-failures',
  '--shard',
  '--output',
  '--trace',
  '--tsconfig',
  '--browser',
  '--global-timeout',
  '--ui-host',
  '--ui-port',
  '--tag',
  '--only-changed',
])
/** `--update-snapshots` (-u) takes an optional mode; the next argument is its value only when it is one of these. */
const UPDATE_MODES = new Set(['all', 'changed', 'missing', 'none'])

/** The positional file filters of a Playwright command line (`argv` as process.argv: node, script, then the arguments). */
export function fileFilters(argv: readonly string[]): string[] {
  const args = argv.slice(2)
  const start = args[0] === 'test' ? 1 : 0
  const filters: string[] = []
  for (let index = start; index < args.length; index += 1) {
    const argument = args[index] ?? ''
    if (argument === '--') continue
    if (argument.startsWith('-')) {
      if (argument.includes('=')) continue
      if (VALUE_OPTIONS.has(argument)) index += 1
      else if ((argument === '--update-snapshots' || argument === '-u') && UPDATE_MODES.has(args[index + 1] ?? '')) index += 1
      continue
    }
    filters.push(argument)
  }
  return filters
}

/** Playwright matches a filter, as a case-insensitive regular expression, against the absolute path of a spec file. */
export function filterMatches(filter: string, file: string): boolean {
  const forms = [file, file.replaceAll('\\', '/')]
  const literal = /^\/(.*)\/([a-z]*)$/.exec(filter)
  const sources = literal ? [literal[1] ?? ''] : [filter, filter.replaceAll('\\', '/')]
  return sources.some((source) => {
    try {
      const expression = new RegExp(source, 'i')
      return forms.some((form) => expression.test(form))
    } catch {
      return forms.some((form) => form.toLowerCase().includes(source.toLowerCase()))
    }
  })
}

/**
 * Whether the third (H statement) pair is needed: no spec filter at all (a whole run), or some filter matches spec 27. NSIMBE_E2E_H_PAIR=off
 * always leaves it out.
 */
export function hPairWanted(argv: readonly string[], env: Record<string, string | undefined>, specFile: string): boolean {
  if (env.NSIMBE_E2E_H_PAIR === 'off') return false
  const filters = fileFilters(argv)
  return filters.length === 0 || filters.some((filter) => filterMatches(filter, path.resolve(specFile)))
}
