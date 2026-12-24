# Project status

> This is part 2 of 10. This page is the build record, kept as each stage wrote it: "current", "open" and "next" mean at that time.

Updated: 2026-11-17 by the Day 2 stage lead (Day 1 history kept as Day 1 wrote it).

## Current day
Day 2 — General ledger and accounting. **Gate: PASSED 2026-11-17** (PART 14.3 stage 2: every piece stopped
under gauntlet rule 2; the Day 2 bar item matches exactly). Report: `docs/stage-reports/day-02.md`.
Day 3 has not started; it starts when the launching session says so.

## Completed days
- Day 1 — Foundation and company infrastructure (gate passed 2026-11-16).
- Day 2 — General ledger and accounting (gate passed 2026-11-17).

## Current implementation
- FastAPI backend (`backend/`), SQLite via SQLAlchemy 2 + Alembic: `0001_day1_foundation` (13 tables) and
  `0002_day2_general_ledger` (6 tables, 7 immutability triggers).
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
- Tests: Pytest, Vitest, Playwright (installed Edge, four viewports, axe). Scripts in `scripts/`.

## Incomplete work / defects
- Non-blocking findings: `docs/stage-reports/day-01-backlog.md`, `docs/stage-reports/day-02-backlog.md`.
- Day 2 database hardening to do before sub-ledgers post through the engine: backlog B2-P1-1..4.
- Limitations in `KNOWN_LIMITATIONS.md`.

## Failed tests
None at the Day 2 gate runs: Pytest 481 passed, Vitest 132 passed, Playwright 214 passed / 6 skipped by design
(2026-11-17), axe 61 scans with 0 serious/critical (see `docs/stage-reports/day-02.md`).

## Versions
- Database: Alembic head `0002_day2_general_ledger`.
- Seed: `day02.1` (demo date default 2026-11-16).
- Bar: **v2, FROZEN** 2026-11-16 (`docs/financial-rules/bar/BAR_STATUS.md`; Fable: 306 of 309 figures agree,
  0 differ, 3 underspecified inputs closed; v2 changed wording only). Committed unchanged by Day 2.

## Architectural decisions
See `ARCHITECTURE.md` (technology decisions), `docs/architecture/day-01-plan.md` and `docs/architecture/day-02-plan.md`.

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
Round logs: `docs/stage-reports/day-01-rounds.md`, `docs/stage-reports/day-02-rounds.md`.

## Open escalations
None.

## Open decisions (product owner)
- Install Rust/Cargo before Day 10 (Tauri desktop packaging) — system software, the product owner's call.
- Raise scrypt work factor to N=2^17 before any non-demo use (backlog B-P1-1).
- Video 2: the SAP S/4HANA / Oracle Fusion comparison must be sourced or cut before recording (B2-P6-1).

## Next actions
1. Day 3 (AP, AR and contractors) starts when the launching session says so. Its bar items: scenarios A, B, C.
2. Before Day 3 sub-ledgers post through the ledger engine, close backlog B2-P1-1..4 (DB hardening).
3. Record Video 2 from `docs/video-series/video-02-accounting.md` (nothing recorded yet).
