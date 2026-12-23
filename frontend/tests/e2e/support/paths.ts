import path from 'node:path'

export const FRONTEND_ROOT = process.cwd() // Playwright runs from frontend/ (npm run e2e)
export const REPO_ROOT = path.resolve(FRONTEND_ROOT, '..')
export const EVIDENCE_DIR = path.join(REPO_ROOT, 'docs', 'test-evidence', 'day-01')
export const SCREENSHOT_DIR = path.join(EVIDENCE_DIR, 'screenshots')

/** Temporary folder holding this run's database and metadata (set by playwright.config.ts). */
export function runDir(): string {
  const dir = process.env.NSIMBE_E2E_DIR
  if (!dir) throw new Error('NSIMBE_E2E_DIR is not set; run through playwright.config.ts')
  return dir
}
