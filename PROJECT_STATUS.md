# Project status

> This is part 9 of 10. This page is the build record, kept as each stage wrote it: "current", "open" and "next" mean at that time.

Updated: 2026-11-19 by the Day 5 stage lead (Day 1-4 history kept as written).

## Current day
Day 9: Controls and month-end close. Its section is at the end of this page.

## Completed days
- Day 1 — Foundation and company infrastructure (gate passed 2026-11-16).
- Day 2 — General ledger and accounting (gate passed 2026-11-17).
- Day 3 — AP, AR and contractors (gate passed 2026-11-17).
- Day 4 — Banking and reconciliation (gate passed 2026-11-18).
- Day 5 — FX and treasury (committed 2026-11-19, gate HELD pending the full Playwright run).

## Current implementation
- FastAPI backend (`backend/`), SQLite via SQLAlchemy 2 + Alembic: `0001_day1_foundation` (13 tables) and
  `0002_day2_general_ledger` (6 tables, 7 immutability triggers) and `0003_day3_ap_ar_contractors` (ledger tables
  rebuilt with 4 hardening triggers; 21 sub-ledger tables, 74 document-integrity triggers; 85 triggers in total).
- Deterministic seed (`python -m app.demo_data.seed`, version `day02.1`): 3 entities, 4 currencies, 15 departments,
  39 cost centres, 13 roles, 13 permissions, 37 users, 108 financial periods, 33 accounts (bar §8), 12 projects;
  ledger empty; data-quality report 15 PASS / 0 FAIL / 5 N/A.
- Ledger engine `backend/app/engines/ledger/`: validation, approval workflow with segregation of duties,
  posting, reversals, numbering, trial balance and ledger.
- Financial year 1 October to 30 September for all entities, matching bar `CONVENTIONS.md` s.2
  (product-owner decision 2026-11-16): FY2025/26 closed, Oct-Nov 2026 open at the default demo date, later future.
- API `/api/v1`: health, auth (login/logout/me), companies, cost centres, departments, financial periods,
  currencies, users, roles; server-side sessions; company isolation; audit of login/logout. Day 2: accounts,
  projects, journals (create/update/submit/approve/reject/post/reverse), ledger, trial balance; per-entity permissions.
- React/TypeScript/Vite frontend: login, company selector (entities + group view), Finance Home,
  read-only Administration (users, roles, organisation, calendar), General Ledger (journals, entry, detail,
  chart of accounts, ledger, trial balance); 11 destinations shown "Not built yet".
- Day 3: seed `day03.1` adds 180 suppliers, 35 customers, 120 contractors and assignments (incl. all bar parties),
  8 synthetic EURGBP rates and 21 permissions (no transactions; ledger empty; data quality 20 PASS / 0 FAIL / 10 N/A).
  Engines `engines/ap`, `engines/ar`, `engines/contractors`, `fx_rates`, `numbering`; sub-ledger posting through
  `engines/ledger/subledger.py`. API +75 routes (100 operations). UI: Accounts Payable, Procurement, Accounts
  Receivable, Approvals live; per-entity gating (`Me.permissions_by_company`).
- Day 4: migration `0004_day4_banking_reconciliation` (journal_headers rebuilt with sources `opening_balance`,
  `bank_charges`, `bank_suspense`, `suspense_clearance`; `bank_ref` on lines/entries; 12 banking tables; 103
  triggers at head). Seed `day04.1`: 7 bank GL accounts (chart 40), 15 bank accounts with rules and CSV mappings,
  9 permissions; ledger still empty; data quality 24 PASS / 0 FAIL / 13 N/A. Engines `engines/banking`
  (import, R0-R5 matching, manual matches, adjustments, suspense, sign-off, balance sheet recs) and the
  opening-balance (take-on) journal. API +34 routes. UI: Banking and Reconciliation live; GL shows Bank ref.
- Day 5: migration `0005_day5_fx_treasury` (6 tables, sources fx_revaluation/fx_conversion/intercompany, bank account
  on settlements, insert-only rates; 132 triggers at head). Seed `day05.1`: chart 42, 10 permissions, 496 synthetic
  demo rates (no EURGBP added); ledger empty; data quality 26 PASS / 0 FAIL / 18 N/A. Engines `engines/fx`,
  `engines/treasury`, settlement bank choice and carrying amounts. API +28 routes. UI: FX and Treasury live; AP/AR
  bank selects. E-J1 is left Proposed in the e2e DB for Day 9.
- Tests: Pytest, Vitest, Playwright (installed Edge, four viewports, axe). Scripts in `scripts/`.

## Incomplete work / defects
- Non-blocking findings: `docs/stage-reports/day-01-backlog.md`, `day-02-backlog.md`, `day-03-backlog.md`,
  `day-04-backlog.md`.
- Day 2 database hardening B2-P1-1..5 closed on Day 3 (piece P0).
- Limitations in `KNOWN_LIMITATIONS.md`.

## Failed tests
None in the Day 5 runs: Pytest 2774 passed / 0 failed, Vitest 30 files / 590 passed (lead integrated run 2026-11-18);
Playwright desktop-1920 + mobile-390 136 passed / 0 failed / 8 skipped by design (run 8). The full 4-viewport run was
in progress at commit.

## Versions
- Database: Alembic head `0005_day5_fx_treasury`.
- Seed: `day05.1` (demo date default 2026-11-16).
- Bar: **v2, FROZEN** 2026-11-16 (`docs/financial-rules/bar/BAR_STATUS.md`; Fable: 306 of 309 figures agree,
  0 differ, 3 underspecified inputs closed; v2 changed wording only). Unchanged by Days 2-5.

## Architectural decisions
See `ARCHITECTURE.md` (technology decisions), `docs/architecture/day-01-plan.md`, `day-02-plan.md`, `day-03-plan.md`,
`day-04-plan.md` and `day-05-plan.md`.

## Gauntlet summary
| Stage | Piece | Rounds | Stop reason |
|---|---|---|---|
| Day 1 | P1 Backend foundation and schema | 1 | Rule 2 |
| Day 1 | P2 Demo data and data-quality report | 2 | Rule 2 (reopened for the financial-year decision) |
| Day 1 | P3 API, auth, permissions | 2 | Rule 2 |
| Day 1 | P4 Frontend app | 3 | Rule 2 (reopened by a 768 px e2e finding, then for FY labels) |
| Day 1 | P5 Integration, e2e, scripts | 2 | Rule 2 |
| Day 1 | P6 Database and API reference docs | 1 | Rule 2 |
| Day 2 | P1 GL schema, reference data, permissions, engine | 1 | Rule 2 |
| Day 2 | P2 Seed and data quality | 1 | Rule 2 |
| Day 2 | P3 GL API | 1 | Rule 2 |
| Day 2 | P4 GL frontend | 2 | Rule 2 (round 1: journal shown in the selected entity's currency) |
| Day 2 | P5 Integration, e2e, scripts | 1 | Rule 2 |
| Day 2 | P6 Reference docs | 1 | Rule 2 |
| Day 3 | P0 Ledger hardening and sub-ledger posting | 1 | Rule 2 |
| Day 3 | P1 Schema, rates, numbering, counterparty check | 1 | Rule 2 |
| Day 3 | P2 AP and procurement engine | 2 | Rule 2 (round 1: carrying amount vs §6 residue; contractor approved-hours bypass) |
| Day 3 | P3 AR and contractors engine | 2 | Rule 2 (round 1: carrying amount vs §6 residue) |
| Day 3 | P4 Seed and data quality | 1 | Rule 2 |
| Day 3 | P5 Day 3 API | 1 | Rule 2 |
| Day 3 | P6 Frontend AP, Procurement, contractors, approvals | 4 | Rule 2 (test timeouts/race under load; reopened by e2e: GRN number field) |
| Day 3 | P7 Frontend AR | 1 | Rule 2 |
| Day 3 | P8 Integration, e2e, scripts | 2 | Rule 2 |
| Day 3 | P9 Reference docs | 1 | Rule 2 |
| Day 4 | P0 Ledger: sources, bank_ref, opening balances | 1 | Rule 2 |
| Day 4 | P1 Banking schema, import, matching | 1 | Rule 2 |
| Day 4 | P2 Banking workflow engine | 1 | Rule 2 |
| Day 4 | P3 Seed and data quality | 1 | Rule 2 |
| Day 4 | P4 Day 4 API | 1 | Rule 2 |
| Day 4 | P5 Frontend Banking | 3 | Rule 2 (round 1: 9 of 14 D figures shown; reopened by e2e: axe name mismatch, 390 px overflow) |
| Day 4 | P6 Integration, e2e, scripts | 1 | Rule 2 |
| Day 4 | P7 Reference docs | 2 | Rule 2 (round 1: Video 4 spoke a rounded bar figure) |
| Day 5 | P1 Schema, ledger sources, rates | 1 | Rule 2 |
| Day 5 | P2 FX position and revaluation engine | 1 | Rule 2 |
| Day 5 | P3 Settlement and banking FX | 2 | Rule 2 (round 1: false carrying_stale on multi-invoice payments) |
| Day 5 | P4 Treasury engines | 2 | Rule 2 (round 1: liquidity ignored an inactive funded account) |
| Day 5 | P5 Seed and data quality | 1 | Rule 2 |
| Day 5 | P6 Day 5 API | 1 | Rule 2 |
| Day 5 | P7 Frontend FX and Treasury | 4 | Rule 2 (390 px overflow; synthetic-rate labels) |
| Day 5 | P8 Frontend AP/AR bank choice | 2 | Rule 2 (officers could not choose a bank account) |
| Day 5 | P9 Integration, e2e, scripts | 2 | Rule 2 (a long test timed out at 390 px) |
| Day 5 | P10 Reference docs | 2 | Rule 2 (Video 5 realised-FX sign for a liability) |
Round logs: `docs/stage-reports/day-01-rounds.md`, `day-02-rounds.md`, `day-03-rounds.md`, `day-04-rounds.md`, `day-05-rounds.md`.

## Open escalations
None.

## Open decisions (product owner)
- Install Rust/Cargo before Day 10 (Tauri desktop packaging) — system software, the product owner's call.
- Raise scrypt work factor to N=2^17 before any non-demo use (backlog B-P1-1).
- Video 2: the SAP S/4HANA / Oracle Fusion comparison must be sourced or cut before recording (B2-P6-1).
- Video 3: the Coupa / Tipalti / Basware comparison is unsourced; source or cut before recording.
- Transaction demo volumes of PART 4.1 (POs, supplier/customer invoices, timesheets, 5,000 bank transactions) are
  not seeded: posting them into MCUK October 2026 would break the bar's empty-ledger starting points (Day 2 TB,
  scenario H). Where and when?
- Day 4 lead decision to review: scenario D's ledger side is created by the bar journeys through a new opening-balance
  (take-on) journal in the closed 30 Sep 2026 period (H's opening TB), manual journals for H's L1/L2/L3/L8/L9, and a
  manual stand-in with G-J2's exact lines for payroll line L5 until Day 7.
- Video 4: the BlackLine comparison is unsourced; source or cut before recording.
- Video 5: the Kyriba / FIS Quantum comparison is unsourced; source or cut before recording.
- Day 5 gate HELD: record the full 4-viewport Playwright result (in progress at commit).
- Process speed-ups proposed for Day 6 on (see `docs/stage-reports/day-05.md`, Open for the product owner).

## Next actions
1. Record the Day 5 full Playwright gate run; the gate turns PASSED when it is green.
2. Day 6 (project finance) starts when the launching session says so. Its bar items: F; C (retention release). Day 6
   extends `contracts` / `contract_milestones` (do not replace them).
3. Day 7 must adopt the G-J2 stand-in (post G-J1, not G-J2 again). Day 9 approves and posts E-J1 (left Proposed).
4. Record Videos 2-5 from `docs/video-series/` (nothing recorded yet).

## Day 6 — Construction project finance (Day 6 stage lead; only this section is Day 6's)
Status: **GATE PASSED (2026-11-24)** (started 2026-11-19 ~01:00, after the product owner chose to start Day 6 with Day 5's gate HELD).
Stage report: `docs/stage-reports/day-06.md`. Plan and contract: `docs/architecture/day-06-plan.md`.
Round log: `docs/stage-reports/day-06-rounds.md`. Backlog: `docs/stage-reports/day-06-backlog.md`.
Gate run (lead, suite lock): Pytest 3194 passed (2026-11-22); Vitest 36 files / 705 passed (2026-11-22); Playwright
all specs, 4 viewports, axe: 1067 passed, 0 failed, 45 skipped by design (2026-11-24; the 22 Nov attempt was cut
off at test 617 when the session ended and was re-run in full on the unchanged tree).
Versions: migration head `0006_day6_project_finance` (69 tables, 182 triggers); seed `day06.1` (61 permissions,
269 grants; data quality 27 PASS / 0 FAIL / 23 N/A).
Gauntlet: P1 1, P2 2, P3 2, P4 1, P5 3, P6 4, P7 2, P8 2 rounds; every piece stopped under rule 2; no escalations;
two findings downgraded with reasons (B6-P8-1, B6-P7-3).
Open: Video 6 not recorded; Sage 300 CRE comparison unsourced; non-blocking backlog items in `day-06-backlog.md`.
Bar items: F (project overrun), C (retention releases C-J3..C-J6, disclosure). Lead decisions recorded in the plan:
D1 F's pre-go-live history enters as a project take-on (not posted to the ledger, so H's October is untouched);
D2 C-J4..C-J6 fall in future periods: asserted in isolated test databases with those periods opened and in a second
Playwright backend seeded with demo date 2027-12-31; the shared demo/e2e databases never open a future period.

## Day 7 — Workforce finance (Day 7 stage lead; only this section is Day 7's)
Status: **PASSED** (gate 2026-11-28; Phase B started 2026-11-24 on GO from the coordinator: Day 6 passed at 17f8245).
Stage report: `docs/stage-reports/day-07.md`. Plan and contract: `docs/architecture/day-07-plan.md`. Round log: `docs/stage-reports/day-07-rounds.md`.
Backlog: `docs/stage-reports/day-07-backlog.md`.
Scope: employees, payroll and payroll journals, expenses and approvals, procurement requisitions → Day 3 draft POs,
memo payroll cost allocation, contractor timesheet cost flow. Bar items: scenario G (October MCUK payroll; G-J1
posted by the payroll run, Day 4's L5 adopted as G-J2, never posted twice) and scenario B (approved hours flow to
ledger and project cost; B-J1/B-J2 re-read, never re-posted; disputed hours create no liability).
The product owner's decisions (2026-11-22): per-wave integrated full Pytest + Vitest as rule-2b evidence; 250 employees, only
G's three on the processed October payroll; procurement = requisitions → Day 3 draft POs; payroll allocation memo
only (no journal added to H's October); PART 4.1 volumes go to Day 10's separate demo dataset.
Progress: every piece STOPPED under rule 2, no escalation — P1 (2 rounds), P2, P3, P4 (W2 run: Pytest 3401, Vitest 705); P5 (2 rounds), P6 (3 rounds), P6b (2 rounds) (W4 run: Pytest 3637, Vitest 43 files / 886); P8 (2 rounds), P7 (5 rounds) (gate run).
Gate run (2026-11-28, through the suite lock): full Pytest **3637 passed**, 0 failed; full Vitest **43 files / 886 passed**; full Playwright, four viewports with axe, **1226 passed, 0 failed, 54 skipped** (desktop-1920 315/0/5, laptop-1440 302/0/18, tablet-768 302/0/18, mobile-390 307/0/13). Bar items G and B match at engine, API and browser level. Evidence: `docs/test-evidence/day-07/`. Open for the product owner: Video 7 not recorded; payroll scope limits in `KNOWN_LIMITATIONS.md`; non-blocking items in `day-07-backlog.md`.

## Day 8 — Reporting and FP&A (Day 8 stage lead; only this section is Day 8's)
Status: **PASSED** (gate 2026-12-01; Phase B started 2026-11-28 on GO from the coordinator: Day 7 passed at 1a5c252).
Stage report: `docs/stage-reports/day-08.md`. Plan and contract: `docs/architecture/day-08-plan.md` (BINDING). Round log: `docs/stage-reports/day-08-rounds.md`.
Backlog: `docs/stage-reports/day-08-backlog.md`.
Scope: financial statements (TB with columns, P&L, balance sheet, indirect cash flow) per entity from the ledger with
drill-down, project profitability (Day 6's engine), budgets, budget versus actual, forecast versions, what-if
scenarios, monthly management accounts pack, CSV/ZIP export and print. Bar items: scenario H (statements, proved in an
isolated database built through the app; browser on a third pair 8102/5176) and scenario F (project profitability).
Decisions (the product owner's defaults via the coordinator, 2026-11-28): Day 8 posts SC-J1 and H-J1..H-J4 in the shared e2e DB (E-J1
stays Proposed, no H-J5, October open — Day 9 inherits this); no group consolidation (named gap); exports CSV, ZIP and
print-to-PDF (no openpyxl); Video 8 from the isolated H DB; rule 2b = one integrated full Pytest + Vitest per wave.
Progress: every piece STOPPED under rule 2, no escalation — P1, P2 (3 rounds), P3, P4, P5 (W2 run: Pytest 4090, Vitest 43 files / 886); P6 (5 rounds), P6b (3 rounds), P7 (2 rounds), P8 (5 rounds) (W4 and gate runs). P6 r5 / P6b r3 were opened by gate Playwright run 1 (pack pages scrolled sideways at tablet-768).
Gate run (through the suite lock): full Pytest **4090 passed**, 0 failed (`d8snap-gate`, 2026-11-29); full Vitest **45 files / 1004 passed** (`d8snap-gate2`, 2026-12-01); full Playwright, four viewports with axe, **1462 passed, 0 failed, 66 skipped** (desktop-1920 376/0/6, laptop-1440 360/0/22, tablet-768 360/0/22, mobile-390 366/0/16; 1251 axe scans, 0 serious/critical; run 4 of 4, earlier runs logged: one defect, one void after a reboot, one login timeout). Bar items H (H0-H7) and F (F1) match at engine, API and browser level. Evidence: `docs/test-evidence/day-08/`.
Open for Day 9: shared e2e DB holds SC-J1 and H-J1..H-J4 posted, E-J1 Proposed, no H-J5, October open; H-J5 via Day 4's suspense clearance carries `bank_ref` BT-1004 (B8-L-1); an issued October pack, approved Budget v1 and forecast, a draft forecast from the scenario and a November pack in review. Open for the product owner: Video 8 not recorded; consolidation a named gap; non-blocking items in `day-08-backlog.md`.

## Day 9 — Audit, controls and period close (Day 9 stage lead; only this section is Day 9's)
Status: **PASSED** (gate 2026-12-02; Phase B started 2026-12-01 on GO from the coordinator: Day 8 passed at 79b624c).
Stage report: `docs/stage-reports/day-09.md`. Plan and contract: `docs/architecture/day-09-plan.md` (BINDING). Round log: `docs/stage-reports/day-09-rounds.md`.
Backlog: `docs/stage-reports/day-09-backlog.md`.
Scope: roles, permissions, approval matrix, segregation of duties, audit logs, evidence, control tests, sign-offs,
period close, compliance calendar, audit findings, backup and restore. Bar item: scenario H close (CC1-CC9; attempt 1
blocked by CC6 and CC8; E-J1 approved and posted; H-J5 created, approved and posted; attempt 2 passes; P01 Closed;
October journals rejected; statements still match H).
Decisions (the product owner's defaults via the coordinator, 2026-12-01): the close runs as the last Playwright step in the shared e2e DB
(after all four viewports); evidence uploads as base64 JSON (no new dependency); reopen by FD/Group FD with a reason,
not the closer; synthetic approval limits (above £1,000,000 only FD/Group FD); no year-end close; backups verified by
restore into a temporary DB, live restore CLI-only; no role editing (SoD report and access review instead); Video 9
from an isolated close DB. Phase B finding D14: Day 4's `subledger_balance` ignores posted revaluation adjustments
(CC4/CC5 would fail after E-J1); fixed in P0 as a recorded cross-day change.
Progress: every piece STOPPED under rule 2, no escalation — P0 (1 round), P1 (2), P2 (2), P3 (1), P4 (3), P5 (1), P6 (1), P7 (2), P10 (1) (W4 run d9snap-w4: Pytest 5484, Vitest 1126); P8 (2), P8b (2), P9 (1) (W5 run d9snap-w5). One downgrade (P2 r2, reason in the round log); no bar figure involved.
Gate run (through the suite lock, 2026-12-02): full Pytest **5484 passed**, 0 failed, and full Vitest **54 files / 1127 passed** (snapshot `d9snap-w5`, core hash a7f10927ded7db1a); full Playwright, four viewports with axe then `d9-close` and `d9-after-*`, **1645 passed, 0 failed, 84 skipped** (axe 1429 scans, 0 blocking). Bar H close C0-C9 matches at engine, API and browser level. Evidence `docs/test-evidence/day-09/`.
Open for Day 10: shared e2e DB has MCUK October (FY2026/27 P01) **Closed** after spec 29; a new post-close spec must join the `d9-after-*` chain and edit `playwright.config.ts` (B9-P9-4); a browser journal dated in a closed period leaves a `rejected` record (B9-P9-3); Video 9 script written, not recorded (from `scripts/build_close_world_db.py`).
