import { mkdtempSync } from 'node:fs'
import { randomBytes } from 'node:crypto'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { defineConfig } from '@playwright/test'

/**
 * Browser journeys against a real backend and a real database, isolated from development:
 *  - a fresh SQLite file in the OS temp folder (never data/db/nsimbe.sqlite3),
 *  - uvicorn on 127.0.0.1:8100 and Vite on 127.0.0.1:5174 (not the 8000/5173 dev ports),
 *  - a demo password generated per run and held only in process environment.
 * Browser: the installed Microsoft Edge (channel 'msedge'); no browser is downloaded.
 * Config is evaluated by the runner and again by each worker; ??= keeps one value per run
 * because workers inherit the runner's environment.
 */
// Playwright is always run from frontend/ (npm run e2e), so the working directory is the frontend root.
const FRONTEND = process.cwd()
const ROOT = path.resolve(FRONTEND, '..')
const API_PORT = 8100
const WEB_PORT = 5174

process.env.NSIMBE_E2E_DIR ??= mkdtempSync(path.join(tmpdir(), 'nsimbe-e2e-'))
process.env.NSIMBE_E2E_PASSWORD ??= `E2e-${randomBytes(12).toString('hex')}`
const runDir = process.env.NSIMBE_E2E_DIR
const databaseUrl = `sqlite:///${path.join(runDir, 'e2e.sqlite3').replaceAll('\\', '/')}`

const python = path.join(ROOT, 'backend', '.venv', 'Scripts', 'python.exe')

const viewports = [
  { name: 'desktop-1920', width: 1920, height: 1080 },
  { name: 'laptop-1440', width: 1440, height: 900 },
  { name: 'tablet-768', width: 768, height: 1024 },
  { name: 'mobile-390', width: 390, height: 844 },
]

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
  projects: viewports.map(({ name, width, height }) => ({
    name,
    use: { viewport: { width, height } },
  })),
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
  ],
})

