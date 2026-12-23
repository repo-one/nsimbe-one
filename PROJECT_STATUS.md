# Project status

> This is part 1 of 10. This page is the build record, kept as each stage wrote it: "current", "open" and "next" mean at that time.

Updated: 2026-11-16 by the Day 1 stage lead (Day 1 sections); Day 2 section by the Day 2 lead.

## Current day
Day 1 — Foundation and company infrastructure. **Gate: PASSED 2026-11-16** (PART 14.3 stage 1: every
piece stopped under gauntlet rule 2). Report: `docs/stage-reports/day-01.md`. Day 2 is in progress (below).

## Completed days
- Day 1 — Foundation and company infrastructure (gate passed 2026-11-16).

## Current implementation
- FastAPI backend (`backend/`), SQLite via SQLAlchemy 2 + Alembic, migration `0001_day1_foundation` (13 tables).
- Deterministic seed (`python -m app.demo_data.seed`): 3 entities, 4 currencies, 15 departments,
  39 cost centres, 13 roles, 6 permissions, 37 users, 108 financial periods, data-quality report.
- Financial year 1 October to 30 September for all entities, matching bar `CONVENTIONS.md` s.2
  (product-owner decision 2026-11-16): FY2025/26 closed, Oct-Nov 2026 open at the default demo date, later future.
- API `/api/v1`: health, auth (login/logout/me), companies, cost centres, departments, financial periods,
  currencies, users, roles; server-side sessions; company isolation; audit of login/logout.
- React/TypeScript/Vite frontend: login, company selector (entities + group view), Finance Home,
  read-only Administration (users, roles, organisation, calendar); 12 destinations shown "Not built yet".
- Tests: Pytest, Vitest, Playwright (installed Edge, four viewports, axe). Scripts in `scripts/`.

## Incomplete work / defects
- Non-blocking findings are listed in `docs/stage-reports/day-01-backlog.md`.
- Limitations in `KNOWN_LIMITATIONS.md`.

## Failed tests
None at the gate runs: Pytest 220 passed, Vitest 57 passed, Playwright 129 passed / 3 skipped by design,
axe 0 violations (see `docs/stage-reports/day-01.md`).

## Versions
- Database: Alembic head `0001_day1_foundation`.
- Seed: `day01.2` (demo date default 2026-11-16).
- Bar: frozen by Stage 0 (`docs/financial-rules/bar/BAR_STATUS.md`); committed by Day 2.

## Architectural decisions
See `ARCHITECTURE.md` (technology decisions) and `docs/architecture/day-01-plan.md` (Day 1 contract).

## Gauntlet summary
| Stage | Piece | Rounds | Stop reason |
|---|---|---|---|
| Day 1 | P1 Backend foundation and schema | 1 | Rule 2 |
| Day 1 | P2 Demo data and data-quality report | 2 | Rule 2 (reopened for the financial-year decision) |
| Day 1 | P3 API, auth, permissions | 2 | Rule 2 |
| Day 1 | P4 Frontend app | 3 | Rule 2 (reopened by a 768 px e2e finding, then for FY labels) |
| Day 1 | P5 Integration, e2e, scripts | 2 | Rule 2 |
| Day 1 | P6 Database and API reference docs | 1 | Rule 2 |
Round log: `docs/stage-reports/day-01-rounds.md`.

## Open escalations
None.

## Open decisions (product owner)
- Install Rust/Cargo before Day 10 (Tauri desktop packaging) — system software, the product owner's call.
- Raise scrypt work factor to N=2^17 before any non-demo use (backlog B-P1-1).

## Next actions
1. Day 2 (general ledger) continues under its own lead.

## Day 2 (written by the Day 2 stage lead only)
- Status: IN PROGRESS, started 2026-11-16 on the product owner's instruction "start Day 2". Plan:
  `docs/architecture/day-02-plan.md`. Round log: `docs/stage-reports/day-02-rounds.md`. Bar: v2.
- Day 1 is still finishing its own gate in this folder; Day 2 does not edit Day 1 files or the Day 1
  sections of this file, and builds in new files until Day 1's gate is declared.
