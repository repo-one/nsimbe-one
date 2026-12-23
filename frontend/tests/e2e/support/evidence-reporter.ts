import { readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import type { FullResult, Reporter, Suite } from '@playwright/test/reporter'
import { EVIDENCE_DIR } from './paths'

interface Counts { passed: number; failed: number; skipped: number; flaky: number }

/**
 * Finishes docs/test-evidence/day-01/run-info.json at the end of every run with the real figures:
 * end time, overall status and passed/failed/skipped counts per viewport project, taken from the
 * Playwright results themselves. global-setup writes the start time, Edge and seed facts first.
 */
export default class EvidenceReporter implements Reporter {
  private suite: Suite | undefined

  onBegin(_config: unknown, suite: Suite): void {
    this.suite = suite
  }

  onEnd(result: FullResult): void {
    if (!this.suite) return
    const projects: Record<string, Counts> = {}
    for (const test of this.suite.allTests()) {
      const name = test.parent.project()?.name ?? 'unknown'
      const counts = (projects[name] ??= { passed: 0, failed: 0, skipped: 0, flaky: 0 })
      const outcome = test.outcome()
      if (outcome === 'expected') counts.passed += 1
      else if (outcome === 'skipped') counts.skipped += 1
      else if (outcome === 'flaky') counts.flaky += 1
      else counts.failed += 1
    }
    const total: Counts = { passed: 0, failed: 0, skipped: 0, flaky: 0 }
    for (const counts of Object.values(projects)) {
      for (const key of Object.keys(total) as (keyof Counts)[]) total[key] += counts[key]
    }
    const file = path.join(EVIDENCE_DIR, 'run-info.json')
    let info: Record<string, unknown> = {}
    try {
      info = JSON.parse(readFileSync(file, 'utf8')) as Record<string, unknown>
    } catch {
      // Global setup did not run (for example a configuration error); record what we have.
    }
    delete info.status
    writeFileSync(
      file,
      `${JSON.stringify(
        {
          ...info,
          finished_at: new Date().toISOString(),
          run_status: result.status,
          duration_seconds: Math.round(result.duration / 1000),
          totals: total,
          projects,
        },
        null,
        2,
      )}\n`,
    )
  }
}
