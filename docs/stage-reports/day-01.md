# Day 1 gate report — Foundation and company infrastructure

**Gate: PASSED, 2026-11-16.** PART 14.3 stage 1 ("application, environment, entities and data work"): all six pieces stopped under gauntlet rule 2; no escalations. Day 1 has no bar figures (no money).

## Built
- Backend: FastAPI, SQLite (foreign keys on every connection, WAL), SQLAlchemy 2, Alembic `0001_day1_foundation` (13 tables, constraints, downgrade).
- Seed `day01.2`: 3 entities (MCUK GBP, MIEG EUR, MPME AED), 4 currencies, 15 departments, 39 cost centres, 13 roles, 6 permissions, 37 users, and 108 periods. The financial year runs 1 Oct to 30 Sep, matching bar CONVENTIONS s.2 (the product owner's decision): FY2025/26 closed, Oct–Nov 2026 open, later periods future. The seed runs as one transaction with a data-quality report, and any FAIL rolls it back.
- API `/api/v1`:
  - health, login, logout and me, with server-side scrypt/HttpOnly sessions;
  - companies, departments, cost centres, periods, currencies, users and roles;
  - company isolation enforced on the server, and login/logout audited.
- Frontend: React/TS/Vite/Tailwind. It has login, the entity and group selector, Finance Home, read-only Administration, 12 destinations disabled with "Not built yet", and responsive layouts at 1920, 1440, 768 and 390 px.
- Scripts are `setup`, `reset-db`, `dev` and `versions` (`.ps1`). Docs cover the architecture, the database design, a data dictionary and ERD, the API spec and OpenAPI, the demo data, test strategy, known limitations, CHANGELOG and video 1.

## Tests (actual output, final runs this round)
| Suite | Result |
|---|---|
| Pytest (full) | `220 passed, 1 warning` (starlette/httpx deprecation); ruff `All checks passed!` |
| Vitest | `Test Files 7 passed (7)`, `Tests 57 passed (57)`; typecheck, lint, build clean |
| Playwright, installed Edge 157, retries 0 | `129 passed, 3 skipped (11.8m)`, 0 failed, 0 flaky. 32/33/32/33 passed per viewport; the 3 skips are the drawer test, which runs only at 390 px |
| axe | 28 scans, 0 violations of any level |
| Seed data-quality | 10 PASS, 0 FAIL, 5 NOT APPLICABLE (Day 2–6 checks) |

The evidence is in `docs/test-evidence/day-01/`: run-info.json, axe-results.json and 12 screenshots, all written by the lead's run.

## Rounds
| Piece | Rounds |
|---|---|
| P1 | 1 |
| P2 | 2 |
| P3 | 2 |
| P4 | 3 |
| P5 | 2 |
| P6 | 1 |

Blocking findings fixed:
- A NULL-company assignment of a non-group role granted all companies (P3).
- The page overflowed at 768 px (P4).
- The stale evidence README (P5).
- The calendar-year periods conflicted with the bar (P2, P4).

In P4 round 3, the critic's full e2e run failed 2 mobile tests on a heavily loaded machine. Both passed alone, and the lead's full run passed every test. It was resolved on that evidence, not downgraded. The log is in `day-01-rounds.md`.

## Open issues (non-blocking)
These are all in `day-01-backlog.md` and `KNOWN_LIMITATIONS.md`:
- scrypt N=2^14 (B-P1-1);
- `/docs` served without a session;
- `/health` returns 500 on an unmigrated database;
- the 768 px layout is a narrowed desktop;
- the group view does not show GBP;
- the data-quality check does not check period names;
- 7 moderate npm audit findings, dev toolchain only;
- e2e files are not type-checked;
- a possible mobile flake under heavy load (B-P4-11).

## Escalations and decisions
There are no escalations. The financial year was decided (Oct–Sep). Open for the product owner:
- Install Rust/Cargo before Day 10 (Tauri).
- Raise the scrypt work factor before any non-demo use.

## Video readiness
The Video 1 script is at `docs/video-series/video-01-foundation.md`. Most register rows are ready. Three are **not ready**: the `setup.ps1` walkthrough, the `dev.ps1` start (ports were in use when the register was written) and the live SQLite query shot. They need one rehearsal before filming.
