import { mkdirSync, mkdtempSync } from 'node:fs'
import { randomBytes } from 'node:crypto'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { defineConfig } from '@playwright/test'
import { hPairWanted } from './tests/e2e/support/cli-filters'

/**
 * Browser journeys against a real backend and a real database, isolated from development:
 *  - a fresh SQLite file in the OS temp folder (never data/db/nsimbe.sqlite3),
 *  - uvicorn on 127.0.0.1:8100 and Vite on 127.0.0.1:5174 (not the 8000/5173 dev ports),
 *  - a demo password generated per run and held only in process environment.
 * Browser: the installed Microsoft Edge (channel 'msedge'); no browser is downloaded.
 * Config is evaluated by the runner and again by each worker; ??= keeps one value per run
 * because workers inherit the runner's environment.
 *
 * Day 6 (decision D2, spec 22 only): a SECOND backend + Vite pair on 127.0.0.1:8101 / 5175 over its own temporary
 * database (a sub-folder of the run folder). The spec itself migrates and seeds it with NSIMBE_DEMO_DATE=2027-12-31 so
 * Oct 2026 to Dec 2027 are open; no other spec touches it, and the shared e2e and demo databases are never involved.
 * NSIMBE_E2E_RETENTION_PAIR=off starts only the first pair (spec 22 then fails loudly if it is run).
 *
 * Day 8 (decision D3, spec 27 only): a THIRD pair on 127.0.0.1:8102 / 5176 over the isolated H statement database. The
 * backend command is scripts/build_h_world_db.py --serve-port: it builds the database through the app (about a minute)
 * and only then starts uvicorn, so the server never serves an empty or unmigrated file. Playwright starts the servers in
 * order, so global setup runs after the build. NSIMBE_E2E_H_PAIR=off starts no third pair (spec 27 then fails loudly
 * if it is run). When test files are named on the command line and none of them is spec 27, the pair is left out too.
 * October is never closed there and it is never the shared e2e database.
 *
 * Day 9 (decision D1): the close runs LAST in the shared e2e database. The four viewport projects ignore specs 29 and 30; project d9-close
 * (desktop-1920) runs spec 29 (the close journey, the only place MCUK October changes) after all four viewport projects; d9-after-1920/1440/768/390
 * run spec 30 (read-only checks after the close, one refused October journal each) after d9-close. No new ports. The main backend also gets its own
 * backup and evidence folders inside the run folder (NSIMBE_BACKUP_DIR, NSIMBE_EVIDENCE_DIR), so spec 28 and 29 never write to data/backups or data/evidence.
 */
// Playwright is always run from frontend/ (npm run e2e), so the working directory is the frontend root.
const FRONTEND = process.cwd()
const ROOT = path.resolve(FRONTEND, '..')
const API_PORT = 8100
const WEB_PORT = 5174
const RETENTION_API_PORT = 8101
const RETENTION_WEB_PORT = 5175
const H_API_PORT = 8102
const H_WEB_PORT = 5176

process.env.NSIMBE_E2E_DIR ??= mkdtempSync(path.join(tmpdir(), 'nsimbe-e2e-'))
process.env.NSIMBE_E2E_PASSWORD ??= `E2e-${randomBytes(12).toString('hex')}`
const runDir = process.env.NSIMBE_E2E_DIR
const databaseUrl = `sqlite:///${path.join(runDir, 'e2e.sqlite3').replaceAll('\\', '/')}`

const python = path.join(ROOT, 'backend', '.venv', 'Scripts', 'python.exe')
const backupDir = path.join(runDir, 'backups')
const evidenceDir = path.join(runDir, 'evidence')
mkdirSync(backupDir, { recursive: true })
mkdirSync(evidenceDir, { recursive: true })

const retentionDir = path.join(runDir, 'retention')
mkdirSync(retentionDir, { recursive: true })
const retentionDatabaseUrl = `sqlite:///${path.join(retentionDir, 'e2e-retention.sqlite3').replaceAll('\\', '/')}`
const retentionPair = process.env.NSIMBE_E2E_RETENTION_PAIR !== 'off'

const hDir = path.join(runDir, 'h-world')
mkdirSync(hDir, { recursive: true })
const hDatabase = path.join(hDir, 'h-world.sqlite3')
// Only positional test-file filters count (never the value of --project, -g, --workers ...); a filter keeps the pair when it matches spec 27's path.
const hPair = hPairWanted(process.argv, process.env, path.join(FRONTEND, 'tests', 'e2e', '27-h-statements.spec.ts'))

const viewports = [
  { name: 'desktop-1920', width: 1920, height: 1080 },
  { name: 'laptop-1440', width: 1440, height: 900 },
  { name: 'tablet-768', width: 768, height: 1024 },
  { name: 'mobile-390', width: 390, height: 844 },
]

const CLOSE_JOURNEY = '**/29-close-journey.spec.ts'
const AFTER_CLOSE = '**/30-after-close.spec.ts'
const CLOSE_SPECS = [CLOSE_JOURNEY, AFTER_CLOSE]

export default defineConfig({
  testDir: './tests/e2e',
  globalSetup: './tests/e2e/support/global-setup.ts',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: true,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  reporter: [['list'], ['html', { open: 'never' }], ['./tests/e2e/support/evidence-reporter.ts']],
  outputDir: 'test-results',
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    channel: 'msedge',
    // No traces: they would record the login request body, which holds the per-run demo password.
    trace: 'off',
    screenshot: 'only-on-failure',
    actionTimeout: 10_000,
  },
  projects: [
    ...viewports.map(({ name, width, height }) => ({
      name,
      testIgnore: CLOSE_SPECS,
      use: { viewport: { width, height }, hasTouch: width < 768 },
    })),
    {
      name: 'd9-close',
      testMatch: CLOSE_JOURNEY,
      dependencies: viewports.map(({ name }) => name),
      use: { viewport: { width: 1920, height: 1080 }, hasTouch: false },
    },
    ...viewports.map(({ name, width, height }) => ({
      name: `d9-after-${name.split('-')[1]}`,
      testMatch: AFTER_CLOSE,
      dependencies: ['d9-close'],
      use: { viewport: { width, height }, hasTouch: width < 768 },
    })),
  ],
  webServer: [
    {
      // Ready as soon as the port accepts connections; global setup then migrates and seeds
      // the database before any test runs.
      command: `"${python}" -m uvicorn app.main:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: path.join(ROOT, 'backend'),
      port: API_PORT,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        NSIMBE_DATABASE_URL: databaseUrl,
        NSIMBE_BACKUP_DIR: backupDir,
        NSIMBE_EVIDENCE_DIR: evidenceDir,
      },
    },
    {
      command: 'npm run dev -- --host 127.0.0.1 --strictPort',
      cwd: FRONTEND,
      port: WEB_PORT,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        NSIMBE_API_URL: `http://127.0.0.1:${API_PORT}`,
        NSIMBE_DEV_PORT: String(WEB_PORT),
      },
    },
    ...(retentionPair
      ? [
          {
            command: `"${python}" -m uvicorn app.main:app --host 127.0.0.1 --port ${RETENTION_API_PORT}`,
            cwd: path.join(ROOT, 'backend'),
            port: RETENTION_API_PORT,
            reuseExistingServer: false,
            timeout: 60_000,
            env: { NSIMBE_DATABASE_URL: retentionDatabaseUrl },
          },
          {
            command: 'npm run dev -- --host 127.0.0.1 --strictPort',
            cwd: FRONTEND,
            port: RETENTION_WEB_PORT,
            reuseExistingServer: false,
            timeout: 60_000,
            env: { NSIMBE_API_URL: `http://127.0.0.1:${RETENTION_API_PORT}`, NSIMBE_DEV_PORT: String(RETENTION_WEB_PORT) },
          },
        ]
      : []),
    ...(hPair
      ? [
          {
            command: `"${python}" "${path.join(ROOT, 'scripts', 'build_h_world_db.py')}" --out "${hDatabase}" --serve-port ${H_API_PORT}`,
            cwd: ROOT,
            port: H_API_PORT,
            reuseExistingServer: false,
            timeout: 900_000,
            env: {},
          },
          {
            command: 'npm run dev -- --host 127.0.0.1 --strictPort',
            cwd: FRONTEND,
            port: H_WEB_PORT,
            reuseExistingServer: false,
            timeout: 60_000,
            env: { NSIMBE_API_URL: `http://127.0.0.1:${H_API_PORT}`, NSIMBE_DEV_PORT: String(H_WEB_PORT) },
          },
        ]
      : []),
  ],
})

