# Day 8 stage report — Reporting and FP&A

Stage lead: Opus 5.5 (builders and critics: Sonnet 5.5). Dates: 2026-11-28 (plan, Phase A) and 2026-11-28 to
2026-12-01 (build, Phase B, from "GO: Day 7 passed at 1a5c252"). Bar: frozen **v2** (unchanged). Plan and contract:
`docs/architecture/day-08-plan.md` (BINDING, with "Phase B adjustments"). Round log:
`docs/stage-reports/day-08-rounds.md`. Backlog: `docs/stage-reports/day-08-backlog.md`.

## Gate: PASSED (2026-12-01)

PART 14.3 stage 8, "reporting agrees to the underlying ledger", and the 0A.4 conditions:
- Every piece (P1-P8) stopped under gauntlet rule 2: no blocking finding open after the lead's ruling, and the piece's
  tests plus the full Pytest and Vitest run in that round passed. Rule 2b on Day 8 is the lead's **integrated full run
  per wave on a frozen snapshot** through the suite lock (the product owner's Day 7 decision, carried; logged as amendments in the
  round log). No escalations. No bar error suspected; no bar file edited.
- The Day 8 bar items — **scenario H** (financial statements: H0-H7) and **scenario F** (project profitability: F1) —
  match exactly, read from the bar YAML at run time, at engine, API and browser level (below).
- **Full gate run** (lead, through the suite lock): full Pytest **4090 passed**, 0 failed; full Vitest **45 files /
  1004 passed**; full Playwright, all four viewports with axe, **1462 passed, 0 failed, 66 skipped, 0 flaky** (1 h 37 min, exit 0;
  1251 axe scans, 0 serious or critical). Pytest ran on snapshot
  `d8snap-gate`, Vitest on `d8snap-gate2` (the final frontend after P6 r5 / P6b r3; its backend is identical to
  `d8snap-gate`'s, hash 8a2c1c2274130dab / 429 files). Playwright ran on the live tree, with the core code (backend,
  frontend `src`, scripts, bar) hashed before and after the run and equal to `d8snap-gate2`'s (04fba768f4fb7850).
  It was the fourth gate Playwright run (see Process notes).
  Evidence: `docs/test-evidence/day-08/gate-{pytest,vitest,playwright,snapshot,hashes}.txt`, `run-info.json`,
  `axe-results.json`, `screenshots/`, and the wave runs in `waves/`.

## Bar match

What Day 8 asserts is fixed in the plan's "Exactly what Day 8 asserts" table. Every expected value is read from
`docs/financial-rules/bar/scenario-H.yaml` / `scenario-F.yaml` (and `scenario-E.yaml`, `scenario-C.yaml` for E-J1 and
the retention disclosure) at run time; no test copies a bar figure. Statement lines are matched through a fixed
YAML-label → line-code map that fails both ways (a YAML line without a code, or a code without a line).

| Bar item | Expected (YAML) | Result | Engine | API | Browser |
|---|---|---|---|---|---|
| H0 posted set | `before_attempt_1.posted` (23 journals) + E-J1 (approved by a second user, posted) + H-J5 (suspense clearance, posted) = 25 MCUK October journals; opening TB at 2026-09-30; October open | isolated H DB built **through the app** (`backend/tests/h_world.py`): 25 journals, every line and every YAML dimension equal; opening rows and totals equal; October open | `test_d8_bar_h` | `test_api_d8_bar` | spec 27 (H pair 8102/5176) |
| H1 trial balance | 29 rows (account, Dr, Cr), totals Dr = Cr = £4,287,854.66; zero accounts 1210, 2160, 2230, 2900 | match, with and without "show zero balances"; Day 8 TB closing column = Day 2 TB engine | same | same | spec 27, 4 viewports |
| H2 profit and loss | 15 lines, amount and order, 1-31 Oct 2026; revenue £1,256,800.00, gross profit £225,099.10, operating profit £196,167.47, profit for the period £203,686.92 | match; every other displayed line 0; YTD column = October | same | same | spec 27 |
| H3 balance sheet | 20 lines as at 31 Oct 2026; total assets £3,097,222.13; net assets = total equity £2,173,666.92; retention note (> 1 year) = YAML = `scenario-C` release 2 | match; retention amount from Day 6's disclosure engine (not recomputed) | same | same | spec 27 |
| H4 cash flow | 20 lines, indirect; cash at 31 Oct £2,262,972.13; net increase £797,972.13 | match; opening + net increase = closing, no unclassified movement | same | same | spec 27 |
| H5 figures | the 9 numeric `expected.figures` rows | each read from the statement API/screen (not recomputed) | same | same | spec 27 |
| H6 ledger agreement | Σ drill accounts = line; Σ ledger entries = account; subtotals = Σ components; P&L profit = BS profit = CF first line | holds on every line incl. comparatives, unmapped/unclassified lines | same | same | specs 25 (shared DB) and 27 |
| H7 shared e2e DB timing | before and after every Day 8 spec: E-J1 Proposed, no H-J5, P01 open, no future period; TB = H closing − E-J1 − H-J5 (from the YAML) | holds; `guardH7` beforeAll/afterAll in specs 25 and 26 at every viewport | `test_d8_bar_h` (shared templates) | `test_api_d8_bar` | specs 25, 26 |
| F1 project profitability | BTH as at 2026-10-31: all 24 `expected.figures` (contract value £11,500,000.00 … contract asset under-billed £202,325.58) + `inputs.actual_cost_breakdown` (4) + `inputs.open_commitments_breakdown` (2) | match; the report row = Day 6's `project_finance_summary` / `portfolio` output for every project; WIP labelled illustrative; no BTH journal added | `test_d8_bar_f` | `test_api_d8_bar` | spec 25 (screen and CSV), 4 viewports |

**Shared e2e database (D1, the product owner's Q1):** Day 8 posts, through the app at desktop-1920 once, **SC-J1** (as a Day 3 AP
supplier invoice from SUP-UK-MIDCV on LCT) and **H-J1..H-J4** (manual journals prepared by the FM and approved by the
FC), each line equal to the YAML. The shared e2e DB then holds H's `before_attempt_1` state: **E-J1 stays Proposed,
H-J5 is not created and October stays open** for Day 9. The FP&A and pack demos post nothing. Spec 25 checks H7 and the
derived TB before and after, at every viewport.

### Lead decisions and the product owner's decisions
- **Q1 / D1** — post SC-J1 and H-J1..H-J4 in the shared e2e DB (above). The coordinator tells Day 9.
- **Q2 / D3** — H's statements in the browser on a third backend + Vite pair (127.0.0.1:8102 / 5176) over an isolated
  DB built by `scripts/build_h_world_db.py` (refuses `data\db\nsimbe.sqlite3`; `--with-demo`, `--serve-port`).
- **Q3** — per-entity statements only; **group consolidation is a named gap against PART 3.2 "group reporting"**
  (`KNOWN_LIMITATIONS.md`); outputs carry company, currency and account-level amounts so a consolidation layer can sit
  on top later.
- **Q4** — exports are CSV, a ZIP of CSVs (stdlib `zipfile`) and print / save as PDF; no openpyxl, no server PDF.
- **Q5** — Video 8 is scripted from the isolated H DB (`docs/video-series/video-08-reporting.md`; not recorded).
- **D2** — H proved in an isolated DB reproduced through the app's own workflows (no figure typed in).
- **D4** — no copy of balances: every figure is computed from `ledger_entries` on request; `financial_kpis` and
  `reporting_snapshots` are not built; `report_runs` stores parameters and a ledger fingerprint only.
- **D5** — the MCUK FY2026/27 "Budget v1" is a synthetic demonstration budget (CSV fixture, loaded by the journeys).
- **D6** — statement mapping is seeded data with a coverage check: all 46 chart accounts mapped.

## Acceptance: reporting agrees to the underlying ledger (AC14)
Every statement line drills to its accounts, every account to its ledger entries for the range, every entry to its
journal and source document; Σ drill = figure on every line, comparative and subtotal (H6); the integrity block
(balanced, no unmapped accounts, cash reconciled, P&L profit = BS profit = CF first line) passes on every statement.
Asserted at engine, API and browser level in the isolated H DB and the shared e2e DB; the data-quality report gains the
mapping-coverage check.

## What was built
- **P1 Schema** — migration `0008_day8_reporting_fpa` (down_revision `0007_day7_workforce_finance`): 12 tables
  (report definitions, lines and line-accounts; report runs; budgets and lines; forecast versions and lines; scenarios
  and assumptions; management packs and comments), 47 triggers (315 at head) — SoD, status steps, frozen
  lines/comments, insert-only `report_runs`, cross-company refusal. Upgrade from a populated 0007 DB keeps every row and
  trigger; downgrade refuses when Day 8 rows exist.
- **P2 Statements engine and isolated H world** — `engines/reporting/{definitions,statements,cash_flow,drill,integrity}`
  (TB columns, P&L with month/YTD/budget/variance, BS with prior month-end, indirect CF, drill-down, integrity block);
  `backend/tests/h_world.py`.
- **P3 Project profitability, FP&A, pack, export, KPIs** — `engines/reporting/{projects,pack,export,kpis}`,
  `engines/fpa/{budgets,variance,forecasts,scenarios}`; Day 6's engine reused for F (ledger tie-out added only).
- **P4 Seed `day08.1`** — 85 permissions (+11), 369 grants, 3 report definitions (PL-STD, BS-STD, CF-INDIRECT; 70
  lines; all 46 accounts mapped), workflow tables empty, nothing posted; budget CSV fixture (156 rows). Data quality
  35 PASS / 0 FAIL / 30 N/A.
- **P5 API** — 39 routes (`API_SPECIFICATION.md` §25-26): statements, drill, KPIs, project profitability, packs and
  comments, exports and `GET /exports`, budgets (CSV validate/import), variance, forecasts, scenarios; SoD 403s,
  workflow 409s, audit rows.
- **P6 UI Reporting** (`/reports`) — TB, P&L, BS, CF (tables on desktop, label/amount rows on a phone), drill panel,
  project profitability, management accounts packs (sections, commentary, review/issue/return, fingerprint warning,
  print stylesheet), exports.
- **P6b UI FP&A** (`/fpa`) — budgets (CSV preview with row errors, lines grid, workflow), budget versus actual,
  forecasts (live actual months + forecast months), scenarios (drivers, result beside the base, create draft version).
- **P7 E2E and scripts** — spec 25 (FP&A walk and pack; D1 postings; H6/H7; derived TB; F1; variance/outturn/scenario
  arithmetic; ZIP = screen), spec 26 (every Day 8 screen at 4 viewports with axe, states, PM/auditor, keyboard, touch
  targets and tap), spec 27 (H0-H7 on the H pair), `support/d8.ts`, `support/cli-filters.ts`, the third pair in
  `playwright.config.ts`, `scripts/build_h_world_db.py`; spec 06 navigation update.
- **P8 Docs** — database design §14, data dictionary (0 differences vs a temp DB at head: 98 tables, 1,232 columns,
  315 triggers), ERD, API specification §25-26 (0 differences vs openapi.json), demo data specification, Video 8 script
  (not recorded), enterprise comparison `docs/enterprise/day-08-reporting-fpa-comparison.md` (Anaplan, OneStream,
  Power BI; every vendor row quote-anchored to its source).
- **Lead** — KNOWN_LIMITATIONS (reporting and FP&A, incl. the consolidation gap), FINANCIAL_RULES (Day 8 rules),
  ARCHITECTURE, TEST_STRATEGY, README, CHANGELOG.

## Day 1-7 files changed by Day 8 pieces (recorded in the round log)
Backend: `main.py` (routers), `models/__init__.py`, `permissions/codes.py`, `demo_data/{__init__,seed,validation}.py`.
Frontend: `App.tsx`, `navigation.ts` (Reporting and FP&A live). Tests: `api_factories.py` (`d7_ledger_template` for the
H world), `test_api_contract.py` and `test_docs_openapi.py` (`DAY8_ROUTES`), `AppShell.test.tsx`, `day3.test.tsx`, e2e
spec 06 and support files (`global-setup.ts`, `paths.ts`), `playwright.config.ts` (third pair; `hasTouch` on the phone
project); plus the expected pin updates (migration head, trigger count, seed version, permissions, grants, data-quality
counts) in the Day 1-7 seed, schema, migration and data-quality tests. New shared test helper
`frontend/src/test/axeLabelInName.ts`.

## Test results (actual runs)

| Suite | Result | Run |
|---|---|---|
| Pytest (full, `-n 3`) | **4090 passed**, 0 failed, 12 warnings (39 min 36 s), exit 0 | gate, snapshot `d8snap-gate`, 2026-11-29 07:55-08:35; `gate-pytest.txt` |
| Vitest (full, `--maxWorkers=3`) | **45 files / 1004 passed**, exit 0 | gate, snapshot `d8snap-gate2`, 2026-12-01 17:41-17:46; `gate-vitest.txt` (also 45 files / 1004 passed on `d8snap-gate`, 2026-11-29, before P6 r5 / P6b r3) |
| Playwright (full, Edge, 4 projects, axe) | **1462 passed, 0 failed, 66 skipped, 0 flaky** (1 h 37 min), exit 0: desktop-1920 376/0/6, laptop-1440 360/0/22, tablet-768 360/0/22, mobile-390 366/0/16; axe 1251 scans, 0 serious/critical | gate run 4, live tree, 2026-12-01 19:58-21:35 (core, backend and e2e hashes unchanged before/after, `gate-hashes.txt`); `gate-playwright.txt`, `run-info.json` (run_status passed), `axe-results.json`, 508 screenshots |
| Wave runs | W2: Pytest 4090, Vitest 43 files / 886; W4: Pytest 4090, Vitest 45 files / 1003 (re-run after one Day 7 loading-state flake, B8-L-3) | `waves/w2-*.txt`, `waves/w4-*.txt` |

## Gauntlet summary

| Piece | Rounds | Stop | Notes |
|---|---|---|---|
| P1 Schema, models, permission codes | 1 | Rule 2 | |
| P2 Statements engine and isolated H world | 3 | Rule 2 | r1: CF "Unmapped accounts" items not drillable; H0 did not assert every YAML dimension; r2: H7 "no future period opened" not asserted |
| P3 Project profitability, FP&A, pack, export, KPIs | 1 | Rule 2 | |
| P4 Seed and data quality | 1 | Rule 2 | |
| P5 Day 8 API | 1 | Rule 2 | |
| P6 Frontend Reporting | 5 | Rule 2 | r1: pack sections crashed on the real API shape (fixtures had invented fields); r2: pack `comparative_ranges` arrays; r3: clear; r4 (opened from P7): axe `label-content-name-mismatch` on drill buttons and the 22.5 px phone drill button; r5 (opened by gate run 1): the r4 `sr-only` drill context escaped the table's scroll box and widened the pack pages at tablet-768 |
| P6b Frontend FP&A | 3 | Rule 2 | r2 (opened from P7): axe `label-content-name-mismatch` on variance drill and workflow Submit/Copy buttons; r3: the same `sr-only` containment fix (variance drill, forecast grid cell) |
| P7 E2E and scripts | 2 | Rule 2 | r1: its own tests failed on two frontend defects it found (axe `label-content-name-mismatch`; 22.5 px phone drill button → P6 r4 / P6b r2); spec 26 did not check H7 before and after; r2: clear |
| P8 Reference docs | 5 | Rule 2 | r1-r4: vendor statements worded wider than their sources (fixed by quote-anchoring every row); r4: an export-label claim untrue of the code; r5: clear |

No downgrades of a blocking finding. Every non-blocking finding is in the backlog.

## Process notes
- Builders ran targeted tests; the lead ran one integrated full Pytest + Vitest per wave on a frozen snapshot (W2, W4,
  gate) through `run_locked_d6.py`. P6 r4-r5, P6b r2-r3, P7 and P8's rule 2b evidence is the gate run: P7's later rounds and
  P8 change no file Pytest or Vitest reads (e2e specs, Playwright config and docs only) after the gate snapshot.
- The P6/P6b fix builder and the P7 builders each ran specs 06 and 10-27 at desktop-1920 and mobile-390 through the
  lock (643 passed / 21 skipped / 0 failed each time) before the gate run.
- 13 Day 1-7 Vitest files (AP, approvals, AR, bank, cost flow, expenses, GL round 2, procurement, projects round 2,
  four treasury files) show as modified in `git status` but have no content difference (`git diff` is empty: line
  endings only); they are not part of the Day 8 commit.
- The Day 9 lead's `docs/architecture/day-09-plan.md` exists in the working tree; it is not part of this commit.

- Gate Playwright took four runs, all logged in the round log with their evidence (`gate-playwright-run*`,
  `run-info-run*`):
  - run 1 (2026-11-29): 1460 passed, **2 failed**: the pack pages scrolled sideways at tablet-768 → P6 r5 / P6b r3
    (builder, blind critic 0 blocking, new static Vitest guard);
  - run 2 (2026-11-29): **void**: the machine was overloaded and then rebooted mid-run (Day 1-7 Vitest timeouts,
    10-48 s per Playwright test);
  - run 3 (2026-12-01): Vitest 1004 passed; Playwright 1461 passed, **1 failed**: a Day 6 empty-state test whose
    login request timed out after 10 s (passed at the other three viewports and in run 1), ruled infrastructure;
  - run 4 (2026-12-01): **1462 passed, 0 failed** on the same tree.

## Open for Day 9 (hand-over)
- Shared e2e DB: SC-J1 and H-J1..H-J4 posted (H's `before_attempt_1` state); **E-J1 Proposed, no H-J5, October open**.
- Day 4's suspense clearance stamps `bank_ref` **BT-1004** on both H-J5 lines; scenario H's YAML lists no dimension
  there (B8-L-1). Statements are unaffected.
- The shared e2e DB also holds Day 8 FP&A records: an **issued October pack** (Day 9 will meet `pack_exists` for
  October), an approved Budget v1 and an approved forecast, a draft forecast version made from the scenario, and a
  November pack in review prepared by richard.ashworth.

## Open for the product owner
- **Video 8** script is written, not recorded.
- **Consolidation** (PART 3.2 group reporting) is a named gap; no translation, elimination or group statements.
- Backlog `day-08-backlog.md`: non-blocking items from every piece (e.g. single-report CSVs carry no "unaudited" label
  row B8-P3-4; the preparer of a pack in review is not told why it cannot be issued B8-P6-5; a Day 7 Vitest loading
  test raced once under load B8-L-3).
- `docs/test-evidence/day-05/` (untracked) and the root `LICENSE` (the product owner's MIT choice) are not in the Day 8 commit.
- Carried from earlier days: Videos 2-7 vendor comparisons, Rust/Cargo for Day 10, scrypt work factor; Day 7 backlog.
