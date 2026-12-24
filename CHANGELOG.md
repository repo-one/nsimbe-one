# Changelog

## Day 2 — General ledger and accounting (2026-11-17)

### Added
- Migration `0002_day2_general_ledger`: `projects`, `chart_of_accounts`, `journal_sequences`, `journal_headers`, `journal_lines`, `ledger_entries`, with CHECKs (incl. approver <> preparer), a partial unique index (one live reversal per journal) and 7 SQLite triggers that make posted journals, their lines and ledger entries immutable.
- Ledger engine `backend/app/engines/ledger/`: HALF_UP conversion, `validate_journal()` (double entry, per-currency balance, conversion check, control-account counterparty, dimensions, open-period rule), workflow (draft, submit, approve, reject, post, reverse) with segregation of duties, gapless `MJ-{UK|EU|ME}-YYYY-MM-NNNN` numbering, audit rows, trial balance and account ledger.
- Seed `day02.1`: the 33 bar accounts (CONVENTIONS §8, 1110 "Contract asset – retentions"), 12 projects, 7 GL permissions with per-role grants (`gl_access.py`); the ledger starts empty. `--reset` works on a database with posted journals. New data-quality checks (chart, projects, exact grants, one role per user, empty ledger, period names, October start).
- API: `/accounts`, `/projects`, `/journals` (list, get, create, update, submit, approve, reject, post, reverse), `/ledger`, `/trial-balance`; per-entity permissions; 422 `journal_rejected` with reasons and imbalance.
- UI: General Ledger live — journals list, journal entry with live totals and imbalance text, journal detail with approval actions, chart of accounts, account ledger, trial balance.
- Tests: engine, migration, triggers, workflow and API tests; the bar scenario at engine, API and browser level, all reading the frozen bar YAML; Playwright bar journey and GL screen checks at four viewports with axe.
- Docs: Day 2 plan, data dictionary and ERD for the GL tables, API specification for the 13 endpoints, Video 2 script, round log and backlog.

### Changed
- `requirements.txt`: `pytest-xdist==3.8.0`, `PyYAML==6.0.3`. Day 1 tests that pinned migration head 0001, the protected-route list and navigation counts now include Day 2.
- `docs/financial-rules/bar/` (frozen bar v2) is committed unchanged.


## Day 1 — Foundation and company infrastructure (2026-11-16)

### Added
- Repository layout, FastAPI backend, SQLite via SQLAlchemy 2 and Alembic (migration `0001_day1_foundation`, 13 tables, foreign keys enforced on every connection, WAL).
- Deterministic demo seed `day01.2` (`python -m app.demo_data.seed`): 3 legal entities (MCUK GBP, MIEG EUR, MPME AED), 4 currencies, 15 departments, 39 cost centres, 13 roles, 6 permissions, 37 users and 108 monthly financial periods. A data-quality report runs in the seed transaction and fails it on any FAIL.
- Financial year 1 October to 30 September for all entities, matching the frozen bar (`CONVENTIONS.md` s.2): FY2025/26 closed, FY2026/27 open to the demo month, later periods future.
- API `/api/v1`: health, sign-in/sign-out/me with server-side sessions (scrypt password hashes, HttpOnly cookie), companies, departments, cost centres, financial periods, currencies, users, roles. Company isolation is enforced server-side; sign-in and sign-out are audited.
- React/TypeScript/Vite/Tailwind frontend: sign-in, company selector with group view, Finance Home, read-only Administration (users, roles, organisation, calendar), responsive layouts at 1920, 1440, 768 and 390 px.
- Tests: Pytest (migration, constraints, security, seed, data quality, API, permissions, OpenAPI drift), Vitest, Playwright on installed Edge at four viewports with axe accessibility scans.
- Scripts: `setup.ps1`, `reset-db.ps1`, `dev.ps1`, `versions.ps1`. Reference docs: architecture, database design, data dictionary, ERD, API specification and OpenAPI export, demo data specification, test strategy, known limitations, video 1 script and evidence register.

### Changed
- Seed `day01.1` -> `day01.2`: financial periods moved from calendar years to the October-September year (product-owner decision, 2026-11-16).
