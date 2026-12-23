# Day 1 backlog (non-blocking findings)

Non-blocking critic findings, logged under GAUNTLET LIMITS rule 5. They did not earn a round.

## P1 Backend foundation and schema (round 1 critic)
- B-P1-1 scrypt work factor is N=2^14; OWASP minimum is N=2^17 (needs `maxmem` raised). Self-describing hash format makes the upgrade cheap; do it before any non-demo use.
- B-P1-2 `migrations/env.py` has an untested `config.attributes["connection"]` branch; use it in tests or remove it.
- B-P1-3 Timestamps are stored as SQLAlchemy naive-UTC `YYYY-MM-DD HH:MM:SS.ffffff`, not ISO-8601 with `T`. Treated as UTC by convention.
- B-P1-4 `server_default` written inconsistently (`sa.text("1")` vs `"1"`) in migration 0001; equivalent behaviour.
- B-P1-5 No indexes on `user_sessions.user_id`, `audit_logs.occurred_at` / `actor_user_id`, `user_roles.user_id`; username/email uniqueness is case-sensitive.
- B-P1-6 Test gaps: CHECK constraints are not compared by `alembic check`; no test of settings env override; no oversized-N malformed hash test.

## P3 API, auth, permissions (round 1 critic)
- B-P3-1 `/docs`, `/redoc`, `/openapi.json` are served without a session (dev convenience); disable or protect outside local development.
- B-P3-2 Timing-equalising dummy password verify is implemented but not asserted by a test.

## P2 Demo data and data-quality report (round 1 critic)
- B-P2-1 Runtime data-quality report checks role/permission/user-role counts only: a moved permission grant, `allows_group_scope` flipped on a non-group role, a changed functional currency or timezone, or a second role per user would still report PASS (tests in `test_seed.py` do assert these). Add exact-grant and one-role-per-user checks to `validation.py`.
- B-P2-2 No data-quality test for an owner from another department that is not the FD fallback.
- B-P2-3 `.env.example` password placeholder is 41 characters and would pass the length check if copied literally.
- B-P3-3 `GET /financial-periods?fiscal_year=<huge int>` raises OverflowError -> unhandled 500; bound `fiscal_year` with `Query(ge=1900, le=9999)` for a 422.
- B-P3-4 `last_login_at` serialised as a naive datetime (no `Z`); browsers read it as local time. Attach UTC on serialisation.
- B-P3-5 Failed-login audit stores `attempted_length` of an unknown username (low risk); consider dropping.
- B-P3-6 Hardening: login does not revoke an existing session; expired session rows never purged; 405 bodies use FastAPI's default shape.

## P4 Frontend app (round 1 critic)
- B-P4-1 Group view omits the group reporting currency (GBP); no API field carries it. Add `group.reporting_currency` to an API response, then show it.
- B-P4-2 At 200% text on 390 px, filter controls with rem `min-w-*` widths overflow the page (scrollWidth 408 vs 390) (`CostCentresSection.tsx:92,105`, `UsersPage.tsx:84,100,122`).
- B-P4-3 Sort header accessible names omit the direction words; the default sort is not stated.
- B-P4-4 `CalendarPage.tsx:12` hard-codes fiscal years [2025, 2026, 2027]; `EntityHome.tsx:50` hard-codes "of 12". Derive from API data.
- B-P4-5 No "your session ended" message on login after expiry; last entity kept in localStorage after sign-out; Administration link below the fold at 800x600 in the rail; duplicated caption/region label in group table; mobile bar is one row, design says two.
- B-P3-7 `GET /health` on an existing but unmigrated SQLite file returns 500 (unguarded `get_setting`), not a structured response; contract's 503 covers an unreachable DB only. Guard settings reads and report `migration_revision: null`. (Found by P6 builder; documented in API_SPECIFICATION.md section 7.)

## P6 Database and API reference docs (round 1 critic)
- B-P6-1 API_SPECIFICATION.md has no explicit per-endpoint "Validation" line (rules sit under Request/Errors); several Response lines name a shared schema only.
- B-P6-2 `current_period` also falls back to Settings when stored `demo.date` is not a valid date; undocumented.
- B-P6-3 PART 5.1 backup/restore process and a standalone database-validation command are not built (stated honestly in DATABASE_DESIGN.md and KNOWN_LIMITATIONS.md).

## P4 Frontend app (round 2 critic)
- B-P4-6 Tablet 768-1023 layout is a narrowed desktop: 224 px rail with three-line wrapped items, header split over two rows, period dates wrapping, Users Role filter orphaned. Consider an icon/collapsed rail or drawer up to 1023 px (standard s.17, PART 7.8 "do not simply shrink desktop screens").
- B-P4-7 No e2e test at 200% text / reflow; N1 fix unproven by test.
- B-P4-8 Two `nav` landmarks named "Main navigation" can coexist if the viewport widens while the drawer is open.

## P5 Integration, e2e, scripts (round 1 critic)
- B-P5-1 `04-restricted.spec.ts` checks exact `/api/v1/users` and `/api/v1/roles` paths only for the no-request assertion.
- B-P5-2 `06-navigation.spec.ts` hard-codes 12 not-built / 2 live destinations (spec numbers).
- B-P5-3 `npm ci` reports 7 moderate audit findings, all in the dev toolchain (eslint's minimatch); production dependencies 0.

## P5 Integration, e2e, scripts (round 2 critic)
- B-P5-4 If global setup fails before rewriting evidence, the reporter merges the previous run's `run-info.json` metadata with new counts; write a "running" marker and delete axe results before the fallible steps.
- B-P5-5 Filtered runs (`--grep`, single project) overwrite evidence with partial totals without saying so.
- B-P5-6 Empty `nsimbe-e2e-*` temp directories are left in `%TEMP%` after each run.
- B-P5-7 `02-finance-home.spec.ts` period assertions sit inside `if (company.current_period)` and would pass silently if current periods disappeared.
- B-P5-8 e2e files are linted but not type-checked (`@types/node` not a dependency).

## P2 Demo data and data-quality report (round 2 critic)
- B-P2-4 Data-quality period check does not compare `financial_periods.name` with the period's month; a wrong label passes.
- B-P2-5 The period check reads `fiscal_year_start_month` from the database rather than the bar convention (10); a consistent rewrite of a company and its periods to January would pass.
- B-P2-6 Schema default `fiscal_year_start_month = 1` (`models/organisation.py:33`) differs from the seeded 10; a company created outside the seed would get a calendar year. Revisit when company creation exists.

## P4 Frontend app (round 3 critic)
- B-P4-9 `src/test/fixtures.ts` hard-codes 2026 in its period status rule (`fiscalYear < 2026`); fixtures need updating if the demo date moves.
- B-P4-10 No e2e screenshot of the Administration calendar; its FY switcher coverage rests on `03-admin.spec.ts` and Vitest.
- B-P4-11 Under heavy machine load (42 min run) two mobile-390 `03-admin` tests timed out (context teardown; FY radio label not 'stable'); both pass alone and in the lead's full run. Watch for flakiness; consider longer timeouts or `workers: 1` on loaded machines.
