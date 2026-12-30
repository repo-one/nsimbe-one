# Day 9 stage report — Audit, controls and period close

Stage lead: Opus 5.5 (builders and critics: Sonnet 5.5). Dates: 2026-11-28 (plan, Phase A) and 2026-12-01 to
2026-12-02 (build, Phase B, from "GO: Day 8 passed at 79b624c"). Bar: frozen **v2** (unchanged). Plan and contract:
`docs/architecture/day-09-plan.md` (BINDING, with "Phase B adjustments"). Round log:
`docs/stage-reports/day-09-rounds.md`. Backlog: `docs/stage-reports/day-09-backlog.md`.

## Gate: PASSED (2026-12-02)

PART 14.3 stage 9, "period closure and permissions work correctly", and the 0A.4 conditions:
- Every piece (P0-P10, P8b) stopped under gauntlet rule 2: no blocking finding open after the lead's ruling, and the
  piece's tests plus the full Pytest and Vitest run in that round passed. Rule 2b on Day 9 is the lead's **integrated
  full run per wave on a frozen snapshot** through the suite lock (the product owner's Day 7 decision, carried by the coordinator; logged
  as amendments in the round log). No escalations. No bar error suspected; no bar file edited.
- The Day 9 bar item — **scenario H's close** (C0-C9 below) — matches exactly, read from the bar YAML at run time, at
  engine, API and browser level.
- **Full gate run** (lead, through the suite lock): full Pytest **5484 passed, 0 failed (51 min 25 s)**; full Vitest **54 files / 1127 passed**; full
  Playwright, all projects (the four viewports with axe, then `d9-close`, then `d9-after-1920/1440/768/390`),
  **1645 passed, 84 skipped, 0 failed, 0 retries (2.1 h); axe 1429 scans, 0 blocking (serious/critical) violations; 593 screenshots**. Pytest and Vitest ran on snapshot `d9snap-w5` (core hash a7f10927ded7db1a); Playwright ran on the live
  tree with normal migrate + seed, started 54 minutes after the snapshot was frozen; the live tree's core hash at the end of the run is the snapshot's (a7f10927ded7db1a) and so is the hash of `frontend/tests/e2e` + `playwright.config.ts` (ef9d226b8f45b895).
  Evidence: `docs/test-evidence/day-09/gate-{pytest,vitest,playwright,snapshot}.txt`, `run-info.json`,
  `axe-results.json`, `screenshots/`, and the wave runs in `waves/`.

## Acceptance: period closure and permissions work correctly

- **Period closure.** Closing runs the nine controls CC1-CC9 on the live ledger, records every attempt with each
  control's measured values, blocks on any failure and closes the period only when all nine pass; afterwards any
  posting dated in the closed period is refused by the engines on every journal-producing route and by the
  `ledger_entries` trigger (C2, C5, C6). Reopen needs the Finance Director or Group FD, a reason, and a person other
  than the closer (engine and API tests).
- **Permissions.** Every state-changing route (176 non-GET operations in `openapi.json`, declared in
  `backend/tests/d9_routes.py`) is probed for every role lacking its permission: 403 (or 404) and no row changes
  (`test_d9_permission_matrix.py`); every segregation-of-duties-flagged route is attacked by the same user on both sides
  (`test_d9_permission_sod.py`); the approval matrix fails closed and enforces its bands on every hooked approve path
  (`test_approval_matrix*.py`, `test_approval_matrix_hooks_*.py`). In the browser, E-J1 and H-J5 are refused to their
  preparers (spec 29), and roles without a right see the restricted state or no action buttons on the Day 9 screens (spec 28).

## Bar match

What Day 9 asserts is fixed in the plan's "Exactly what Day 9 asserts" table (C0-C9). Every expected value is read from
`docs/financial-rules/bar/scenario-H.yaml` (and `scenario-E.yaml` for E-J1, `scenario-D.yaml` for D-J2's 2900 line,
`scenario-C.yaml` for the retention note) at run time. Engine level = `backend/tests/test_d9_bar_h.py` and
`test_close_after.py` in the isolated close world (`backend/tests/close_world.py`, built through the app); API level =
`test_api_d9_bar.py` over HTTP in the close world; browser level = e2e specs 29 (`d9-close`) and 30 (`d9-after-*`) in the
shared e2e database, which reaches H's `before_attempt_1` state through specs 01-27.

| # | Bar item (YAML) | Result | Engine | API | Browser |
|---|---|---|---|---|---|
| C0 | Starting state `before_attempt_1`: 23 posted MCUK October journals, E-J1 proposed (journal pending approval), no H-J5, P01 open | match | `test_c0_*` (5) | `test_c0_*` (3) | spec 29 "C0" |
| C1 | Control register = `inputs.close_controls`: 9 rows CC1..CC9 in order, `control` and `pass_condition` verbatim; nothing else gates the close | match | `test_c1_*` (3) | `test_c1_*` (3) | spec 29 "C1 and C2"; spec 28 control screens |
| C2 | Attempt 1 on C0: `blocked`, failing set exactly CC6 and CC8 (register order), other seven pass; measured values (CC8 = D-J2's 2900 line; CC6 names E-J1 `proposed`; CC3 EUR ledger vs statement) | match | `test_c2_*` (4) | `test_c2_*` (4) | spec 29 "C1 and C2" (screen + API) |
| C3 | E-J1: preparer refused (403 `segregation_of_duties`), another user approves, posted line by line = `scenario-E.yaml` | match | `test_c3_*` (2) | `test_c3_*` (2) | spec 29 "C3" |
| C4 | H-J5 through Day 4's suspense clearance: preparer ≠ approver, preparer refused, Dr 2900 / Cr 1210 = YAML, BT-1004 `cleared`, 2900 = 0 | match (`bank_ref` BT-1004 on both lines = known difference B8-L-1) | `test_c4_*` (2) | `test_c4_*` (2) | spec 29 "C4" |
| C5 | Attempt 2: `passed`, all nine pass, P01 Closed, `closed_at`, sign-off who/when; measured CC2/CC3/CC4/CC5/CC8/CC9 = H closing values; the close posts nothing | match | `test_c5_*` (4) | `test_c5_*` (4) | spec 29 "C5 and C8"; spec 30 "C5" |
| C6 | After close: any October-dated journal rejected — manual journal and one attempt per journal-producing route; a second close refused; November still accepts | match | `test_c6_*` (1) + `test_close_after.py` (19) | `test_c6_*` (12) | spec 30 "C6" (browser journal refused, posted count and TB unchanged) |
| C7 | Statements after close = H: TB 29 rows + totals, P&L 15 lines (profit for the period £203,686.92 = `figures` 20368692), BS 20 lines + retention note, CF 20 lines, the 9 numeric figures | match | `test_c7_*` (6) | `test_c7_*` (6) | spec 30 "C7" at 4 viewports |
| C8 | The two close rows of `expected.figures` (attempt 1 blocked by CC6 and CC8; attempt 2 passed, period Closed) from the attempt history | match | `test_c8_*` | `test_c8_*` | spec 29 "C5 and C8" |
| C9 | Trail for P01 in order with actors; `audit_logs` cannot be updated or deleted | match | `test_c9_*` (4) | `test_c9_*` (4) | spec 29 "C9" |

## What was built

- **Schema** `0009_day9_audit_controls_close`: 15 tables, 59 triggers (374 at head; 113 tables incl. `alembic_version`).
- **Engines**: close (`engines/close`), controls (`engines/controls`), access (`engines/access`: approval matrix, SoD,
  role matrix), assurance (`engines/assurance`: findings, compliance calendar), audit (`engines/audit`), backup
  (`engines/backup`); `engines/go_live.py`. Cross-day: Day 4's sub-ledger balance now includes posted FX revaluation
  adjustments (D14), and every earlier approve/release path calls the approval matrix.
- **Seed** `day09.1`: 101 permissions, 423 grants, control register (CC1-CC9, KC1-KC5 per company), approval matrix,
  SoD rules, compliance calendar; data quality 42 PASS / 0 FAIL / 30 N/A.
- **API**: 38 routes (API specification §28-30), plus the 11 matrix-hooked approve/release routes.
- **UI**: Audit and Controls (close, controls and tests, audit log, findings, compliance, access) and
  Administration > Backups. Every navigation destination is built.
- **Scripts**: `build_close_world_db.py`, `backup_db.py`, `restore_db.py`.
- **Docs**: Day 9 plan, round log, backlog, this report; DATABASE_DESIGN §15, data dictionary, ERD Diagram 18,
  API_SPECIFICATION §28-30, Video 9 script, enterprise comparison (`docs/enterprise/day-09-grc-comparison.md`, ServiceNow
  GRC and Diligent; every vendor statement sourced or flagged "not found in the sources read"), KNOWN_LIMITATIONS,
  FINANCIAL_RULES, ARCHITECTURE, README, CHANGELOG, TEST_STRATEGY, DEMO_DATA_SPECIFICATION, VIDEO_EVIDENCE_REGISTER.

## Day 1-8 files changed by Day 9 pieces (recorded in the round log)
Backend: `core/config.py` (`NSIMBE_BACKUP_DIR`), `main.py`, `models/__init__.py`, `permissions/codes.py`,
`demo_data/{__init__,banking,periods,seed,validation}.py`; engines `ap/{invoices,payments}`, `ar/{invoices,receipts}`,
`banking/{accounts,adjustments,balance_sheet,suspense}`, `expenses/claims`, `fx/revaluation`, `ledger/service`,
`payroll/runs`, `projects/take_on` (approval-matrix hooks, closed-period refusals, D14). Tests: the Day 1-8 test worlds
(`ap_world`, `ar_world`, `bank_world`, `expenses_world`, `fx_world`, `gl_world`, `payroll_world`, `project_world`) install
the matrix where they approve; `api_factories.py`, `test_api_contract.py`, `test_docs_openapi.py` (Day 9 routes);
`test_gl_migration_day3.py`, `test_payroll_engine.py`, `test_project_workflow.py`, `test_gl_hardening.py`; plus the
expected pin updates (migration head, triggers, seed version, permissions, grants, data-quality counts) in the Day 1-8
seed, schema, migration and data-quality tests. Frontend: `App.tsx`, `navigation.ts`, `AdminLayout.tsx`,
`styles/index.css` (new `.code-wrap` class only), `AppShell.test.tsx`, `day3.test.tsx`; e2e `04-restricted.spec.ts`,
`06-navigation.spec.ts`, `support/{global-setup,paths}.ts`, `playwright.config.ts`. Root: `.gitignore` (`data/backups/`,
`data/evidence/`).

## Test results (actual runs)

| Suite | Result | Run |
|---|---|---|
| Pytest (full, `-n 3`) | **5484 passed, 0 failed (51 min 25 s)** | gate, snapshot `d9snap-w5`; `gate-pytest.txt` |
| Vitest (full, `--maxWorkers=3`) | **54 files / 1127 passed** | gate, snapshot `d9snap-w5`; `gate-vitest.txt` |
| Playwright (full, Edge, all projects, axe) | **1645 passed, 84 skipped, 0 failed, 0 retries (2.1 h); axe 1429 scans, 0 blocking (serious/critical) violations; 593 screenshots** | gate, live tree; `gate-playwright.txt`, `run-info.json`, `axe-results.json` |
| Playwright per project | desktop-1920 413 / 7 skipped; laptop-1440 393 / 27; tablet-768 393 / 27; mobile-390 400 / 20; d9-close 9 / 0; d9-after-1920 10 / 0; d9-after-1440, -768, -390 9 / 1 each | passed / skipped; the skips are by design (one-time actions run once at desktop-1920, phone-only tests at 390, spec 30's API walk once at d9-after-1920) |
| Wave runs | W2: Pytest 26 failed / 4711 passed / 13 errors, Vitest 45 files / 1004 (routed to P1 r2 and P4 r3); W4: Pytest 5484 passed, Vitest 54 files / 1126 passed; W5 = the gate's Pytest and Vitest | `waves/w2-*.txt`, `waves/w4-*.txt`, `waves/w5-*.txt` |

## Gauntlet summary

| Piece | Rounds | Stop | Notes |
|---|---|---|---|
| P0 Cross-day close hardening (D14) | 1 | Rule 2 (W4) | |
| P1 Schema, models, permission codes | 2 | Rule 2 (W4) | r2 from the W2 run: 0009's downgrade guard refused seed configuration (lead ruling: configuration drops, activity refuses) |
| P2 Controls and close engine; close world; bar H close | 2 | Rule 2 (W4) | r1: lead upgraded a typed failing set (`["CC6","CC8"]` in tests) to blocking — now read from the YAML; r2: one blocking finding **downgraded** with a one-line reason in the round log (approve-after-close tested for two routes only; the required one-refusal-per-route test exists and the ledger trigger backs every route) |
| P3 Assurance engines | 1 | Rule 2 (W4) | |
| P4 Access, approval matrix, SoD | 3 | Rule 2 (W4) | r1: AC7 hooks not exercised through the real approve paths; r3 from the W2 run: a Day 3 test approved with no bands (fail-closed) |
| P5 Backup and restore | 1 | Rule 2 (W4) | |
| P6 Seed day09.1 and data quality | 1 | Rule 2 (W4) | |
| P7 API | 2 | Rule 2 (W4) | r1: lead upgraded to blocking — AC8 needs every state-changing route probed (Day 1-8 routes were declared, not probed) |
| P8 Frontend Close and Controls | 2 | Rule 2 (W5) | r2 from P9: axe `label-content-name-mismatch` on the control detail History link |
| P8b Frontend Audit log, Findings, Compliance, Access, Backups | 2 | Rule 2 (W5) | r2 from P9: `/audit/access` scrolled sideways at 390 px |
| P9 E2E (specs 28-30, D1 projects) | 1 | Rule 2 (W5) | |
| P10 Reference docs | 1 | Rule 2 (W4) | |

One downgrade (P2 r2, reason in the round log); no bar figure was ever involved. Every non-blocking finding is in the
backlog.

## Process notes
- Builders ran targeted tests; the lead ran one integrated full Pytest + Vitest per wave on a frozen snapshot (W2, W4,
  W5) through `run_locked_d6.py`. The P8, P8b and P9 critics also ran targeted locked Playwright on a copy of Day 8's
  gate shared database upgraded to head (development route, `NSIMBE_E2E_PREPARED_DB=1`, never set in a normal run);
  the gate run is the normal migrate + seed run.
- 13 Day 1-7 Vitest files (AP, approvals, AR, bank, cost flow, expenses, GL round 2, procurement, projects round 2, four
  treasury files) show as modified in `git status` with no content difference (line endings only); not in this commit.
- `docs/architecture/day-10-plan.md` (Day 10's lead), `docs/test-evidence/day-05/` and the root `LICENSE` are in the
  working tree and not in this commit.
- The gate's Playwright run was started with `--reporter=list`, which replaced the configured reporters, so the evidence reporter did not finish `run-info.json`; the lead completed it from the list log (per-project counts, end time) and says so in its `note` field. `axe-results.json` and `screenshots/` were written by the run itself.
- The W4 row of the round log was added at the gate: the original append was skipped by a duplicate check that matched an earlier row's text. Its figures are the W4 evidence in `waves/w4-*.txt`.
## Open for Day 10 (hand-over)
- **Shared e2e database: MCUK October (FY2026/27 P01) is Closed** after spec 29; the close is the last step. A Day 10
  spec that needs the closed state must join the `d9-after-*` chain, and `playwright.config.ts` must be edited for it:
  the viewport projects ignore only specs 29-30 and `d9-after-*` match spec 30 only (B9-P9-4), so a new post-close spec
  would otherwise run before the close.
- A browser journal dated in a closed period saves a draft and is rejected on submit, leaving a `rejected` record
  (B9-P9-3); nothing posts.
- Isolated close world: `scripts/build_close_world_db.py --out <file> [--closed] [--serve-port 8103]` (Video 9).
- Not built (D13, stated in KNOWN_LIMITATIONS): year-end close, close checklist tasks, approval requests table,
  document register, role editing.

## Open for the product owner
- **Video 9** script is written, not recorded (videos deferred to the end of the build).
- Enterprise comparison: ServiceNow's marketing pages refused automated reads (403); 9 ServiceNow and 5 Diligent rows are
  flagged "not found in the sources read" rather than asserted.
- Backlog `day-09-backlog.md`: non-blocking items from every piece.
- `docs/test-evidence/day-05/` (untracked) and the root `LICENSE` are not in the Day 9 commit.
