# Day 6 stage report — Construction project finance

Stage lead: Opus 5.5 (builders and critics: Sonnet 5.5). Dates: 2026-11-19 to 2026-11-22. Bar: frozen **v2**
(unchanged). Plan and contract: `docs/architecture/day-06-plan.md`. Round log: `docs/stage-reports/day-06-rounds.md`.
Backlog: `docs/stage-reports/day-06-backlog.md`.

## Gate: PASSED (2026-11-24)

PART 14.3 stage 6, "project costs and revenue are traceable", and the 0A.4 conditions:
- Every piece (P1-P8) stopped under gauntlet rule 2 (no blocking finding open after the lead's ruling; the piece's
  tests and the full Pytest and Vitest run in that round by a blind critic and passed). Standard process only (the
  Day 5 speed-ups were not used). No escalations. No bar error suspected; no bar file edited.
- The Day 6 bar items — **scenario F** (all 24 figures, no journal) and **scenario C releases** (C-J3..C-J6, held
  figures, the 31 Oct 2026 disclosure) — match exactly, read from the bar YAML at run time, at engine, API and
  browser level (below).
- **Full gate run** on the final tree (lead, through the suite lock, 2026-11-22 and 2026-11-24): Pytest **3194 passed**, 0 failed (32 min, exit 0, 2026-11-22); Vitest **36 files / 705 tests passed** (exit 0, 2026-11-22); Playwright, all specs at all four viewports with axe, **1067 passed, 0 failed, 0 flaky, 45 skipped** (1.2 h, exit 0, 2026-11-24). The first Playwright run (2026-11-22) was cut off at test 617 when the session ended, with no failure up to that point (`gate-playwright-cutoff-2026-11-22.txt`). It was re-run in full on the same tree: no file other than this report changed after the Pytest and Vitest runs. The 45 skips are by design: each bar journey (specs 10, 12-14, 16, 18, 20, 22) runs once at desktop-1920, plus the existing viewport-specific skips in specs 07, 17, 19 and 21.
  Evidence: `docs/test-evidence/day-06/gate-{pytest,vitest,playwright}.txt`, `run-info.json`, `axe-results.json`,
  `screenshots/`.

## Bar match

What Day 6 asserts is fixed in the plan's "Exactly what Day 6 asserts" table. Every expected value is read from
`docs/financial-rules/bar/scenario-F.yaml` / `scenario-C.yaml` at run time; no test copies a bar figure.

| Bar item | Expected (YAML) | Result | Engine | API | Browser |
|---|---|---|---|---|---|
| F contract and budget | contract value £11,500,000.00; **original budget £10,000,000.00**; original margin £1,500,000.00 (**13.04 %**) | equal | `test_d6_bar_f.py` | `test_api_d6_bar.py` | spec 20 (`pf-*` ids) |
| F actual and committed | actual £7,200,000.00 (materials 2,950,000.00 / subcontract 3,400,000.00 / labour 610,000.00 / plant and prelims 240,000.00); open commitments £3,100,000.00 (subcontract 2,350,000.00 / materials 750,000.00); **actual + committed £10,300,000.00**; **over original budget £300,000.00**; **overrun flag true** | equal (committed never shown as actual; commitments are two approved BTH POs, not posted) | same | same | same |
| F forecast | uncommitted £450,000.00; **EAC £10,750,000.00**; **ETC £3,550,000.00**; **forecast overrun £750,000.00 (7.50 %)**; **revised margin £750,000.00 (6.52 %)**; margin erosion £750,000.00 / 6.52 pp; onerous provision £0.00 | equal | same | same | same |
| F WIP (illustrative, cost-to-cost) | % complete 66.98; earned revenue £7,702,325.58; earned margin £502,325.58; billed £7,500,000.00; contract asset (under-billed) £202,325.58 | equal (labelled illustrative, not posted) | same | same | same |
| F journals | none | **no journal posted** by the F walk (asserted) | same | same | same |
| F equivalence (D1) | the same 24 figures when BTH's history is posted through the ledger instead of the take-on | equal (isolated DB) | `test_d6_bar_f.py` | — | — |
| C-J3 (2026-11-20, Posted) | Dr 1100 £12,500.00 (CUS-UK-THAMES) / Cr 1110 £12,500.00 (CUS-UK-THAMES, project TIU), GBP @ 1.0000; release invoice INV-UK-1240, certificate PC-TIU-001 | equal line by line, order included | `test_d6_bar_c.py` | `test_api_d6_bar.py` | spec 20 (shared e2e DB) and spec 22 |
| Held after release 1 | £12,500.00 | equal | same | same | specs 20, 22 |
| C-J4 (2026-12-18) | receipt: Dr 1010 £12,500.00 / Cr 1100 £12,500.00 (CUS-UK-THAMES, invoice INV-UK-1240) | equal | isolated DB, future periods opened | isolated API DB | spec 22 (second backend, demo date 2027-12-31) |
| C-J5 (2027-11-22) | Dr 1100 / Cr 1110 £12,500.00 (TIU), certificate MGD-TIU-001, invoice INV-UK-1452 | equal | same | same | spec 22 |
| C-J6 (2027-12-20) | receipt: Dr 1010 / Cr 1100 £12,500.00 (invoice INV-UK-1452) | equal | same | same | spec 22 |
| Held after release 2; cash | held **£0.00**; total cash received for the invoice £500,000.00 | equal | same | same | spec 22 |
| Disclosure at 2026-10-31 | retention held £25,000.00, of which **£12,500.00 due after more than one year** (release 2 expected after 2027-10-31) | equal, on the retention schedule | `test_d6_bar_c.py` | `test_api_d6_bar.py` | spec 20 (retention schedule) |

C-J1/C-J2 (Day 3) were re-read, never re-posted, in the shared e2e DB. C-J3 is the only Day 6 journal in the shared
e2e DB; nothing Day 6 posts touches MCUK October balances (H), MCUK 1010 or MIEG.

### Lead decisions
- **D1 — F's history as a project take-on.** BTH's £7.2m cost and £7.5m billing predate the ledger (closed years);
  posting them would move H's October balances. They enter as an approved **project take-on** dated 30 Sep 2026,
  labelled "not posted to this ledger" on every screen. Actual cost = take-on + posted ledger entries with the project
  on cost accounts. An engine test proves the same 24 figures via the ledger path.
- **D2 — future periods.** C-J4..C-J6 fall in Dec 2026 – Dec 2027, which are future in the seed. They are asserted in
  isolated test databases with those periods opened, and in the browser on a second backend + Vite pair (8101/5175)
  seeded with demo date 2027-12-31. The shared demo and e2e databases never open a future period.

## Acceptance: traceability (AC13)
From every project figure a user reaches its sources, in the browser (spec 20 clicks each one): actual cost lines →
journal or take-on; commitments → PO and its lines; billing → customer invoices or the take-on; ledger revenue → its
ledger lines (`#ledger-revenue-lines`) and their journals; retention → the 1110 entries and the release journal;
variations, forecast and budget records; and from a journal line back to its project. Σ category actuals = actual
total; the ledger part = Σ ledger entries for the project on cost accounts (shown). The revenue-lines and
journal-line-to-project links were found missing by the e2e builder in P7 round 2 and built in P2 r2 / P5 r3 / P6 r4
(the lead ruled the gap blocking).

## What was built
- **P1 Schema** — migration `0006_day6_project_finance` (down_revision `0005_day5_fx_treasury`): ADD COLUMN only on
  existing tables (project master fields, contract billing basis and retention terms, milestone `planned_on`,
  customer invoice `invoice_kind`); 10 tables (`project_budgets`, `project_budget_lines`, `project_take_ons`,
  `project_costs`, `project_revenue`, `project_variations`, `project_forecasts`, `project_forecast_lines`,
  `work_in_progress`, `project_retentions`); 50 triggers (182 at head). Upgrade from a populated 0005 DB keeps every
  row and trigger; downgrade restores 0005.
- **P2 Engines** (`engines/projects`) — budgets, take-on, actuals, commitments, variations, forecasts, billing (with
  revenue lines), WIP, margin maths on exact fractions with one HALF_UP.
- **P3 Contracts and retention** — `applications` billing and retention terms; retention schedule and disclosure;
  release invoices (`retention_release`, Dr 1100 / Cr 1110); 1110 balance-sheet sub-ledger and DQ check net of
  releases; foreign-currency releases refused (422 `retention_currency_unsupported`).
- **P4 Seed `day06.1`** — 61 permissions (+8 `projects.*`), 269 grants, project master data for all 12 projects;
  Day 6 workflow tables empty. Data quality 27 PASS / 0 FAIL / 23 N/A.
- **P5 API** — 33 routes (`API_SPECIFICATION.md` §19-21); approvals queue gains six project kinds.
- **P6 UI** — Project Finance live: portfolio, Summary (24-figure chain), Costs, Commitments, Budget, Variations,
  Forecasts, Billing and WIP (with ledger revenue lines), Retention (schedule, releases); contract register retention
  terms; journal-line project link; 390 px-safe card lists.
- **P7 E2E** — specs 20 (F walk + C release 1 + AC13 click-through), 21 (Day 6 screens at 4 viewports with axe,
  keyboard, states, permissions), 22 (C-J3..C-J6 on the second backend); spec 06 navigation update.
- **P8 Docs** — database design §12, data dictionary (0 differences vs a temp DB at head: 69 tables, 899 columns, 182
  triggers), ERD, API specification §19-21 (0 differences vs openapi.json), Video 6 script (not recorded), enterprise
  comparison `docs/enterprise/day-06-project-finance-comparison.md` (Procore and Viewpoint Vista partly sourced from
  vendor help pages; **every Sage 300 CRE claim unsourced** and flagged).

## Day 1-5 files changed by Day 6 pieces (recorded in the round log)
`test_gl_migration_day3.py` (raw-SQL project inserts), `validation_day3.py` and `validation_day5.py` (release
invoices; `applications` contracts), `test_data_quality.py`, `AppShell.test.tsx`, `day3.test.tsx`,
`TreasuryDocs.test.tsx`, `test_docs_openapi.py` (imports `DAY6_ROUTES`), `test_api_gl.py` (AC1 fields),
`engines/banking/balance_sheet.py` (1110 sub-ledger net of releases), `features/gl/GlUi.tsx` (project link), e2e
spec 06 (navigation); plus the expected pin updates (migration head, trigger count, seed version, permissions and
grants) in the Day 1-5 seed, schema and migration tests.

## Test results (actual runs)

| Suite | Result | Run |
|---|---|---|
| Pytest, full (gate) | 3194 passed, 0 failed | lead, `-n 3`, suite lock, 2026-11-22 (`gate-pytest.txt`) |
| Vitest, full (gate) | 36 files, 705 passed, 0 failed | lead, `--maxWorkers=3`, suite lock, 2026-11-22 (`gate-vitest.txt`) |
| Playwright, full (gate) | 1067 passed, 0 failed, 0 flaky, 45 skipped (desktop-1920 274/0/4, laptop-1440 263/0/15, tablet-768 263/0/15, mobile-390 267/0/11) | lead, suite lock, 2026-11-24 (`gate-playwright.txt`, `run-info.json`) |
| Playwright, first gate attempt | cut off at test 617 (session ended); no failure before it | 2026-11-22 (`gate-playwright-cutoff-2026-11-22.txt`) |
| Pytest, full (final critic) | 3194 passed | blind critic, final combined round (P2 r2 / P5 r3 / P6 r4 / P7 r2) |
| Vitest, full (final critic) | 36 files, 705 passed | same |
| Playwright, Day 6 specs and touched specs (final critic) | 197 passed, 27 skipped, 0 failed | same, live tree after a hash diff against the critic snapshot |
| Playwright, P7 builder run 6 | 103 passed, 9 skipped, 0 failed | P7 r2 builder |
| Seed `day06.1` | 61 permissions, 269 grants; data quality 27 PASS / 0 FAIL / 23 N/A | `test_seed_day6.py`, `test_data_quality_day6.py` |
| Data dictionary vs temp DB at head | 0 differences (69 tables, 899 columns, 182 triggers) | P8 |

## Gauntlet summary

| Piece | Rounds | Stop | Notes |
|---|---|---|---|
| P1 Schema, models, permission codes | 1 | Rule 2 | |
| P2 Project finance engines | 2 | Rule 2 | r2 reopened by AC13: `revenue_lines` on billing |
| P3 Contracts and retention | 2 | Rule 2 | r1: Day 4 1110 balance-sheet rec ignored release invoices; foreign-currency customer release at the wrong amount |
| P4 Seed and data quality | 1 | Rule 2 | |
| P5 Day 6 API | 3 | Rule 2 | r1: `test_api_gl` exact-shape pin broken by AC1 fields; r3 reopened by AC13 (revenue lines) |
| P6 Frontend Project Finance | 4 | Rule 2 | r1: nested `<dl>` (axe serious); r3: portfolio overflow at 390 px (found by e2e); r4: flaky fixture (`ok({})`) and the AC13 links |
| P7 Integration, e2e, scripts | 2 | Rule 2 | r2: AC13 click-through; one AC15 coverage gap downgraded (B6-P7-3) |
| P8 Reference docs | 2 | Rule 2 | r1: MCUK project count, a cited test name; r2: one stale sentence downgraded (B6-P8-1) |

Downgrades (reasons in the round log): P8 r2 §21 stale sentence (prose only); P7 r2 populated revenue-lines section
not overflow/axe-checked at 768/390 (same component measured populated on four other tabs at every width).

## Process notes
- The machine slept, stalled or restarted three times (19 Nov, and twice on 21 Nov); every lost run was re-queued
  and re-run, never claimed. Full Pytest took 42-54 min on a quiet machine, 2 h 13 min under load, and 3 h 46 min
  when two suites overlapped after an old lock script broke a live lock; `run_locked_d6.py` now releases only a lock it owns and treats a lock as stale only when its process is
  gone. Day 5 shared the lock and ports with Day 6 and closed its own gate on 22 Nov (5347dec).
- Critics ran full suites on frozen snapshots (`d6snap-w1..w9`) so parallel builds could not change the code under
  test; the last critic ran Playwright on the live tree after a hash diff showed it equal to its snapshot.
- Full Vitest runs use `--maxWorkers=3` on this machine (more workers caused load timeouts).
- The e2e again found what unit tests missed: the 390 px portfolio overflow and the two missing traceability links.

## Open for the product owner
- **Video 6** script is written, not recorded; the Sage 300 CRE comparison is unsourced (vendor site refused
  automated access) — source it or cut it before recording.
- Backlog `day-06-backlog.md`: non-blocking items from every piece (e.g. making-good release allowed the day after
  practical completion — no minimum defects-period rule; a `completed` contract drops out of the retention schedule;
  the local `RowList` copy to fold into the shared component; e2e populated revenue-lines viewport check).
- `docs/test-evidence/day-05/` holds untracked screenshots/axe/run-info from Day 5's runs; Day 6 did not commit them.
- Carried from earlier days: Videos 2-5 vendor comparisons, transaction demo volumes, opening-balance/payroll
  stand-in, Rust/Cargo for Day 10, scrypt work factor.
