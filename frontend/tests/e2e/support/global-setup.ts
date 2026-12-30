import { execFileSync } from 'node:child_process'
import { mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { chromium, type FullConfig } from '@playwright/test'
import { EVIDENCE_DIR, FRONTEND_ROOT, REPO_ROOT, runDir } from './paths'

/**
 * Builds the isolated database (alembic upgrade head, then the seed), proves Microsoft Edge can
 * be launched, and records run facts for the evidence folder. The webServer entries are already
 * up when this runs; uvicorn opens the database lazily, so it sees the migrated file.
 */
export default async function globalSetup(_config: FullConfig) {
  void _config
  const backend = path.join(REPO_ROOT, 'backend')
  const python = path.join(backend, '.venv', 'Scripts', 'python.exe')
  const dir = runDir()
  const env = {
    ...process.env,
    NSIMBE_DATABASE_URL: `sqlite:///${path.join(dir, 'e2e.sqlite3').replaceAll('\\', '/')}`,
    NSIMBE_DEMO_PASSWORD: process.env.NSIMBE_E2E_PASSWORD,
  }
  const run = (args: string[]) => execFileSync(python, args, { cwd: backend, env, encoding: 'utf8' })

  // Day 9 (development only, opt-in): NSIMBE_E2E_PREPARED_DB=1 means the run folder already holds a prepared e2e.sqlite3 (a copy of an earlier
  // gate run's shared database, upgraded to head with the Day 9 seed additions), so neither the migration nor the seed runs. A normal run never sets it.
  const prepared = process.env.NSIMBE_E2E_PREPARED_DB === '1'
  let demoDate = process.env.NSIMBE_E2E_PREPARED_DEMO_DATE ?? '2026-11-16'
  let seedVersion = 'prepared-copy'
  if (!prepared) {
    run(['-m', 'alembic', 'upgrade', 'head'])
    const seedOutput = run(['-m', 'app.demo_data.seed', '--reset'])
    const seeded = /Seed complete: demo date (\d{4}-\d{2}-\d{2}), seed version (\S+)\.\s*$/m.exec(seedOutput)
    if (!seeded) throw new Error(`The seed did not report completion:\n${seedOutput}`)
    demoDate = seeded[1] ?? demoDate
    seedVersion = seeded[2] ?? seedVersion
  }

  // The bar journeys read their expected figures and identifiers from the frozen bar at run time. PyYAML (backend\.venv)
  // converts each YAML to JSON in the run folder (Day 2: bar.json; Day 3: bar-A.json, bar-B.json, bar-C.json; Day 4: bar-D.json, bar-G.json, bar-H.json; Day 5: bar-E.json, bar-K.json). The
  // bar files themselves are only read, never written.
  const barDir = path.join(REPO_ROOT, 'docs', 'financial-rules', 'bar')
  const conversions: [string, string][] = [
    ['scenario-day2-materials-journal.yaml', 'bar.json'],
    ['scenario-A.yaml', 'bar-A.json'],
    ['scenario-B.yaml', 'bar-B.json'],
    ['scenario-C.yaml', 'bar-C.json'],
    // Day 4: D (the bar under test), H (opening balances and L1/L2/L3/L8/L9) and G (G-J2) are inputs of D's ledger side.
    ['scenario-D.yaml', 'bar-D.json'],
    ['scenario-G.yaml', 'bar-G.json'],
    ['scenario-H.yaml', 'bar-H.json'],
    // Day 5: E (FX revaluation) and the EUR 2m contract (K-J1, K-J2, the 17 contract figures); A (above) and H (BF-J1) are read again.
    ['scenario-E.yaml', 'bar-E.json'],
    ['scenario-day5-eur-2m-contract.yaml', 'bar-K.json'],
    // Day 6: F (project overrun) is the bar under test; C (above) also carries the retention releases (C-J3 to C-J6).
    ['scenario-F.yaml', 'bar-F.json'],
  ]
  const convert = (source: string, jsonName: string) =>
    execFileSync(
      python,
      [
        '-c',
        'import json, sys, yaml; data = yaml.safe_load(open(sys.argv[1], encoding="utf-8")); open(sys.argv[2], "w", encoding="utf-8").write(json.dumps(data, default=str))',
        source,
        path.join(dir, jsonName),
      ],
      { cwd: backend, env, encoding: 'utf8' },
    )
  for (const [yamlName, jsonName] of conversions) convert(path.join(barDir, yamlName), jsonName)
  // Day 6: the non-bar demo inputs (BTH contract, take-on, budget split, forecast split, POs, TIU terms) shared with the backend tests.
  convert(path.join(backend, 'tests', 'fixtures', 'day6_demo.yaml'), 'demo-d6.json')
  // Day 7: G (payroll: bar-G.json above, now read whole) and B (bar-B.json above, now with the cost-flow figures) are the bars under test; the
  // non-bar payroll demo inputs (pay group, actors) are shared with the backend tests.
  convert(path.join(backend, 'tests', 'fixtures', 'day7_demo.yaml'), 'demo-d7.json')
  // Day 8: H (statements: bar-H.json above, read whole), F (bar-F.json) and C (retention disclosure) are the bars under test, E (E-J1) is read;
  // the non-bar FP&A demo inputs (actors, forecast edits, scenario drivers) are shared with the backend tests. The demo budget CSV is the
  // app's own fixture (backend/app/demo_data/fixtures/budget_mcuk_fy2027.csv), read directly by spec 25.
  convert(path.join(backend, 'tests', 'fixtures', 'day8_demo.yaml'), 'demo-d8.json')

  // Fail fast, with a clear message, if Edge cannot be launched. Nothing is downloaded.
  const browser = await chromium.launch({ channel: 'msedge' })
  const edgeVersion = browser.version()
  await browser.close()

  const playwrightVersion = (
    JSON.parse(readFileSync(path.join(FRONTEND_ROOT, 'node_modules', '@playwright', 'test', 'package.json'), 'utf8')) as {
      version: string
    }
  ).version
  mkdirSync(EVIDENCE_DIR, { recursive: true })
  rmSync(path.join(EVIDENCE_DIR, 'axe-results.json'), { force: true }) // never leave a previous run's scans behind
  writeFileSync(
    path.join(EVIDENCE_DIR, 'run-info.json'),
    `${JSON.stringify(
      {
        started_at: new Date().toISOString(),
        status: 'running (replaced by the reporter at the end of the run)',
        edge_version: edgeVersion,
        playwright_version: playwrightVersion,
        seed_demo_date: demoDate,
        seed_version: seedVersion,
        database: 'temporary SQLite file outside the repository (removed after the run)',
      },
      null,
      2,
    )}\n`,
  )
  writeFileSync(path.join(dir, 'meta.json'), JSON.stringify({ demoDate, seedVersion }))

  return async () => {
    // Merge the per-test axe results into one summary, then remove the temporary database.
    const axeDir = path.join(dir, 'axe')
    try {
      const files = readdirSync(axeDir).sort()
      if (files.length > 0) {
        const results = files.map(
          (file) => JSON.parse(readFileSync(path.join(axeDir, file), 'utf8')) as { blocking_violations?: unknown[] },
        )
        const blocking = results.reduce((sum, result) => sum + (result.blocking_violations?.length ?? 0), 0)
        writeFileSync(
          path.join(EVIDENCE_DIR, 'axe-results.json'),
          `${JSON.stringify({ scans: results.length, blocking_violations: blocking, results }, null, 2)}\n`,
        )
      }
    } catch {
      // No axe tests ran in this invocation.
    }
    try {
      rmSync(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
    } catch {
      // The API server may still hold the file; it is in the OS temp folder, so leaving it is harmless.
    }
  }
}
