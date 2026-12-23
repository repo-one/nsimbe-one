# Changelog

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
