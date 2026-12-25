# Project status

> This is part 3 of 10. This page is the build record, kept as each stage wrote it: "current", "open" and "next" mean at that time.

Updated: 2026-11-17 by the Day 3 stage lead (Day 1 and Day 2 history kept as written).

## Current day
Day 3 — AP, AR and contractors. **Gate: PASSED 2026-11-17** (PART 14.3 stage 3: every piece stopped under
gauntlet rule 2; bar items A (supplier to payment), B and C (invoice, retention, receipt) match exactly).
Report: `docs/stage-reports/day-03.md`. Day 4 has not started; it starts when the launching session says so.

## Completed days
- Day 1 — Foundation and company infrastructure (gate passed 2026-11-16).
- Day 2 — General ledger and accounting (gate passed 2026-11-17).
- Day 3 — AP, AR and contractors (gate passed 2026-11-17).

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
- Tests: Pytest, Vitest, Playwright (installed Edge, four viewports, axe). Scripts in `scripts/`.

## Incomplete work / defects
- Non-blocking findings: `docs/stage-reports/day-01-backlog.md`, `day-02-backlog.md`, `day-03-backlog.md`.
- Day 2 database hardening B2-P1-1..5 closed on Day 3 (piece P0).
- Limitations in `KNOWN_LIMITATIONS.md`.

## Failed tests
None at the Day 3 gate runs (2026-11-17): Pytest 1315 passed, Vitest 22 files / 402 passed, Playwright 513 passed /
15 skipped by design / 0 failed (42.6 min), axe 363 scans with 0 serious/critical (see `docs/stage-reports/day-03.md`).

## Versions
- Database: Alembic head `0003_day3_ap_ar_contractors`.
- Seed: `day03.1` (demo date default 2026-11-16).
- Bar: **v2, FROZEN** 2026-11-16 (`docs/financial-rules/bar/BAR_STATUS.md`; Fable: 306 of 309 figures agree,
  0 differ, 3 underspecified inputs closed; v2 changed wording only). Unchanged by Days 2 and 3.

## Architectural decisions
See `ARCHITECTURE.md` (technology decisions), `docs/architecture/day-01-plan.md`, `day-02-plan.md` and `day-03-plan.md`.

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
Round logs: `docs/stage-reports/day-01-rounds.md`, `day-02-rounds.md`, `day-03-rounds.md`.

## Open escalations
None.

## Open decisions (product owner)
- Install Rust/Cargo before Day 10 (Tauri desktop packaging) — system software, the product owner's call.
- Raise scrypt work factor to N=2^17 before any non-demo use (backlog B-P1-1).
- Video 2: the SAP S/4HANA / Oracle Fusion comparison must be sourced or cut before recording (B2-P6-1).
- Video 3: the Coupa / Tipalti / Basware comparison is unsourced; source or cut before recording.
- Transaction demo volumes of PART 4.1 (POs, supplier/customer invoices, timesheets) are not seeded: posting them
  into MCUK October 2026 would break the bar's empty-ledger starting points (Day 2 TB, scenario H). Where and when?

## Next actions
1. Day 4 (banking and reconciliation) starts when the launching session says so. Its bar items: D; A (bank movement
   and reconciliation: BT-1005 matched to PAY-UK-3310, the `bank_ref` dimensions Day 3 left open).
2. Day 4 introduces bank accounts; Day 3 payments and receipts use GL account 1010 only.
3. Record Videos 2 and 3 from `docs/video-series/` (nothing recorded yet).
