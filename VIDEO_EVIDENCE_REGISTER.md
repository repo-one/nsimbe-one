# Video evidence register

Tracks, per video, whether every item that `MASTER_BUILD_PROMPT.md` PART 10 says the video must show exists in the repository and has been verified. A video is not filmed until every row is "ready". Nothing is marked ready on the basis of intention.

How to read the columns:

- Evidence: the file, command, URL route, username or screenshot that will be on screen.
- Verified how: the test that exercises it, or "manual" with what was checked. "Not run" means nobody has executed it for this register.
- Status: `ready` (evidence exists now and its verification is stated) or `not ready`.

Figures are quoted "at time of writing" from `docs/test-evidence/day-01/README.md` and `docs/stage-reports/day-01-rounds.md` and must be re-read from a fresh run before filming. Repository root: `<repo>`. All data is synthetic.

Terminology: the e2e column entries refer to files in `frontend/tests/e2e/`; backend tests are in `backend/tests/`.

## Video 1: Foundation (Day 1)

Production file: `docs/video-series/video-01-foundation.md`.

Source items: PART 10.4 (show: Node.js and Python environments, project structure, SQLite, migrations, three entities, company selector, Finance Home, mobile view; explain Node.js frontend toolchain and Python financial processing) and PART 9 Day 1 "Demonstrate" (environment starting, versions, database creation, initial migrations, three companies, company selector, user and department records, desktop and mobile views, technology decisions, enterprise comparison).

| Required item | Evidence (file / command / route / screenshot) | Verified how | Status |
|---|---|---|---|
| Node.js and Python versions | Command `.\scripts\versions.ps1` (prints Python, SQLite library, Node, npm, git, Edge) | Manual: run by the author of this register on 2026-11-16; printed Python 3.13.9, SQLite 3.51.0, Node v24.19.0, npm 11.17.0, Edge 157.0.4341.60. Re-run on camera. | ready |
| Node.js and Python environments set up | Command `.\scripts\setup.ps1` (creates `backend\.venv`, installs `backend\requirements.txt`, runs `npm ci`); files `.nvmrc`, `backend/requirements.txt`, `frontend/package.json` (`engines.node`) | Files read. `setup.ps1` header read; not run for this register (it reinstalls dependencies). Real output must be filmed from a run or the shot dropped. | not ready |
| Environment starting | Command `.\scripts\dev.ps1` (API `http://127.0.0.1:8000`, web app `http://127.0.0.1:5173`, health `http://127.0.0.1:8000/api/v1/health`) | Not run: ports 8000 and 5173 are reserved for developers and may be in use. Equivalent stack is started by `frontend/playwright.config.ts` on 8100 and 5174 and exercised by `01-health.spec.ts` (health through the web proxy). Rehearse `dev.ps1` before filming. | not ready |
| Project structure | Folders `backend/` (`app/` with api, core, database, demo_data, models, permissions, schemas, services; `migrations/`; `tests/`), `frontend/` (`src/`, `tests/e2e/`), `scripts/`, `data/`, `docs/`; diagram in `ARCHITECTURE.md` | Manual: folder listing read on 2026-11-16 | ready |
| One authoritative API, Python owns financial processing (explain) | `backend/app/main.py`, `backend/requirements.txt`; text in `ARCHITECTURE.md` "Technology decisions" | Manual: documents read. `docs/api/openapi.json` is checked against the live app by `backend/tests/test_docs_openapi.py`. | ready |
| Node.js is the frontend toolchain only (explain) | `frontend/package.json` (`scripts`: dev, build, test, lint, typecheck, e2e); `ARCHITECTURE.md` | Manual: file read. `npm run typecheck`, `npm run lint` and `npm run test` recorded as passing in `docs/test-evidence/day-01/README.md` (at time of writing). | ready |
| SQLite | `backend/app/database/session.py` (`create_db_engine`: `PRAGMA foreign_keys=ON`, WAL for file databases); `DATABASE_DESIGN.md` sections 2.2 and 2.3 | `backend/tests/test_foundation_migration.py::test_foreign_keys_pragma_is_on_for_new_connections` (pytest 210 passed at time of writing, `docs/stage-reports/day-01-rounds.md`) | ready |
| Foreign keys on for every connection (explain) | Same as above | Same test as above | ready |
| Database creation | Command `.\scripts\reset-db.ps1` with `NSIMBE_DEMO_PASSWORD` set (12+ characters); `data\db\` does not exist at time of writing, so the database is created on camera | The same commands (`alembic upgrade head`, `seed --reset`) run in `frontend/tests/e2e/support/global-setup.ts` and passed (113 passed, 3 skipped, `docs/test-evidence/day-01/README.md`). `reset-db.ps1` itself was not run for this register. | ready |
| Initial migrations | Command `cd backend; .venv\Scripts\alembic current` after reset; file `backend/migrations/versions/0001_day1_foundation.py`; `DATABASE_DESIGN.md` section 4 | `backend/tests/test_foundation_migration.py` (`test_upgrade_creates_exactly_the_day1_tables`, `test_upgrade_records_revision_0001`, `test_downgrade_to_base_removes_all_tables`, `test_migration_matches_models`) | ready |
| Database schema (footage) | `docs/database/erd.md`, `docs/database/data-dictionary.md` | Data dictionary compared with SQLite PRAGMA output with 0 differences (P6 round 1, `docs/stage-reports/day-01-rounds.md`) | ready |
| Three entities | Routes `/` (group view) and `/?entity=MCUK`, `/?entity=MIEG`, `/?entity=MPME`; `GET /api/v1/companies`; seed `backend/app/demo_data/companies.py` | `02-finance-home.spec.ts` ("group view lists exactly the companies the API returns", "selecting each entity shows that entity, its cost centres and keeps the URL in step"); screenshots `docs/test-evidence/day-01/screenshots/finance-home-group-desktop-1920.png` and `finance-home-entity-desktop-1920.png` | ready |
| Company selector | Header entity selector on `/`; `frontend/src/components/CompanySelect.tsx`; URL `?entity=` | `02-finance-home.spec.ts` ("the entity in the URL survives reload and a round trip through Administration"); `07-keyboard.spec.ts` (Tab reaches the selector) | ready |
| Finance Home | Route `/` signed in as `nicholas.ashdown` (Group Finance Director, group scope); `frontend/src/features/home/` | `02-finance-home.spec.ts`; `08-axe.spec.ts` (0 serious or critical violations on all 28 scans at time of writing, `axe-results.json`); screenshots `finance-home-group-*.png` and `finance-home-entity-*.png` in `docs/test-evidence/day-01/screenshots/` | ready |
| Monthly financial periods per entity | Route `/admin/calendar`, and the periods table on the entity view of `/`; `GET /api/v1/financial-periods?company_id=` | `03-admin.spec.ts` ("calendar: periods for every offered fiscal year and the currencies match the API"); `backend/tests/test_data_quality.py` (financial period consistency). The video must not state the financial-year convention or name periods. | ready |
| User and department records | Routes `/admin/users`, `/admin/organisation`; `GET /api/v1/users`, `GET /api/v1/departments`; seed `backend/app/demo_data/people.py`, `companies.py` | `03-admin.spec.ts` ("users: count, 25 per page, pagination and search match the API", "organisation: departments and cost centres match the API for an entity and for the group", "roles: every role and its user count match the API"); screenshots `users-*.png` | ready |
| Company isolation enforced on the server (explain and demonstrate) | Sign in as `michael.brennan` (project manager, MCUK), open `/?entity=MIEG` and `/admin/users`; `backend/app/permissions/access.py` | `04-restricted.spec.ts` (both tests: Restricted with no `/users` or `/roles` request and server 403; foreign entity falls back with notice and server 404); `backend/tests/test_api_access.py::test_other_company_is_404_on_every_company_scoped_endpoint` | ready |
| Desktop view | Screenshots `finance-home-entity-desktop-1920.png`, `finance-home-entity-laptop-1440.png`, `finance-home-group-desktop-1920.png`, `users-desktop-1920.png` in `docs/test-evidence/day-01/screenshots/`; live app at 1920x1080 | `09-layout-and-screenshots.spec.ts` (screenshots and no horizontal page overflow at all four viewports) | ready |
| Mobile view | Screenshots `finance-home-entity-mobile-390.png`, `finance-home-group-mobile-390.png`, `users-mobile-390.png`; live app in Edge device emulation at 390x844 with the menu drawer | `09-layout-and-screenshots.spec.ts` (mobile-390 project), `07-keyboard.spec.ts` (drawer focus trap, Escape and focus return; runs at mobile-390 only) | ready |
| Synthetic data labelling | "Synthetic demonstration data" band on every page (`frontend/src/layouts/AppShell.tsx`, `frontend/src/features/auth/LoginPage.tsx`); `system_settings` `data.classification = synthetic`; `GET /api/v1/health` returns `data_classification` | `frontend/src/app/session.test.tsx` (band text); `backend/tests/test_api_contract.py::test_health_reports_settings_and_synthetic_classification`; `backend/tests/test_data_quality.py` (settings and synthetic labelling check); every screenshot shows the band | ready |
| Not-built destinations shown honestly | Navigation rail: 12 entries labelled "Not built yet" (`frontend/src/app/navigation.ts`) | `06-navigation.spec.ts` ("the 12 not-built destinations are not links and say \"Not built yet\"") | ready |
| Test output (PART 10.3) | `docs/test-evidence/day-01/README.md` (113 passed, 3 skipped e2e; pytest 210 passed; typecheck and lint exit 0, at time of writing); command `cd backend; .venv\Scripts\python -m pytest -q -p no:warnings` | Pytest 210 passed and e2e 113 passed, 3 skipped are in both the evidence README and the round log. The Vitest count is inconsistent: the README says 51 passed, the round log (P4 round 2) says 53. Do not quote a Vitest figure until `npm run test` has been run again. | ready (quote pytest and e2e only) |
| Actual code (PART 10.3) | `backend/app/main.py`, `backend/app/database/session.py`, `backend/migrations/versions/0001_day1_foundation.py`, `backend/app/permissions/access.py`, `frontend/package.json`, `frontend/src/app/navigation.ts` | Manual: files exist and were read | ready |
| Architecture (PART 10.3) | `ARCHITECTURE.md` diagram; `docs/database/erd.md` | Manual: documents read | ready |
| Enterprise alternative | `ARCHITECTURE.md` "Enterprise comparison (Day 1)": managed cloud database, cloud hosting, enterprise identity (SSO, MFA, SCIM) and governance; no prices | Manual: text read; narration contains no prices | ready |
| Accessibility claim (only if mentioned) | `docs/test-evidence/day-01/axe-results.json` | 28 scans, 0 serious or critical at time of writing; automated checks only, not a conformance claim | ready |

Overall Video 1 status: not ready to film until `setup.ps1` and `dev.ps1` have been rehearsed (two rows above) and the figures re-read from a fresh run.

## Video 2: Accounting (Day 2)

Production file: `docs/video-series/video-02-accounting.md` (not yet created). Not yet built: no chart of accounts, journal, posting, ledger or trial balance exists.

| Required item (PART 10.5) | Evidence | Verified how | Status |
|---|---|---|---|
| Chart of accounts | not yet built | not yet built | not ready |
| Journal | not yet built | not yet built | not ready |
| Validation | not yet built | not yet built | not ready |
| Posting | not yet built | not yet built | not ready |
| Ledger | not yet built | not yet built | not ready |
| Trial balance | not yet built | not yet built | not ready |
| Invalid journal rejection | not yet built | not yet built | not ready |
| Explain double-entry accounting | not yet built | not yet built | not ready |

## Video 3: AP, AR and contractors (Day 3)

Production file: `docs/video-series/video-03-ap-ar-contractors.md` (not yet created). Not yet built.

| Required item (PART 10.6) | Evidence | Verified how | Status |
|---|---|---|---|
| Supplier | not yet built | not yet built | not ready |
| Purchase order | not yet built | not yet built | not ready |
| Invoice | not yet built | not yet built | not ready |
| Approval | not yet built | not yet built | not ready |
| Payment batch | not yet built | not yet built | not ready |
| Customer receipt | not yet built | not yet built | not ready |
| Contractor timesheet | not yet built | not yet built | not ready |
| Explain the connected transaction lifecycle | not yet built | not yet built | not ready |

## Video 4: Reconciliation (Day 4)

Production file: `docs/video-series/video-04-reconciliation.md` (not yet created). Not yet built.

| Required item (PART 10.7) | Evidence | Verified how | Status |
|---|---|---|---|
| Bank statement import | not yet built | not yet built | not ready |
| Matching | not yet built | not yet built | not ready |
| Unmatched records | not yet built | not yet built | not ready |
| Exceptions | not yet built | not yet built | not ready |
| Manual matching | not yet built | not yet built | not ready |
| Completion | not yet built | not yet built | not ready |
| Explain how financial control is maintained | not yet built | not yet built | not ready |

## Video 5: FX and treasury (Day 5)

Production file: `docs/video-series/video-05-fx-treasury.md` (not yet created). Not yet built: no exchange rates exist (the `exchange_rates` table is deliberately absent, `DATABASE_DESIGN.md` section 1). Only the four currency records exist.

| Required item (PART 10.8) | Evidence | Verified how | Status |
|---|---|---|---|
| GBP, EUR, USD and AED | Currency records exist (`GET /api/v1/currencies`, `/admin/calendar`), but the video needs them in FX use | Day 1 only: `03-admin.spec.ts` calendar and currencies test. Not an FX feature. | not ready |
| Exchange rates | not yet built | not yet built | not ready |
| Foreign currency transaction | not yet built | not yet built | not ready |
| Revaluation | not yet built | not yet built | not ready |
| FX journal | not yet built | not yet built | not ready |
| Exposure | not yet built | not yet built | not ready |
| Explain realised and unrealised FX | not yet built | not yet built | not ready |

## Video 6: Construction project finance (Day 6)

Production file: `docs/video-series/video-06-project-finance.md` (not yet created). Not yet built.

| Required item (PART 10.9) | Evidence | Verified how | Status |
|---|---|---|---|
| Budget | not yet built | not yet built | not ready |
| Purchase commitments | not yet built | not yet built | not ready |
| Labour | not yet built | not yet built | not ready |
| Materials | not yet built | not yet built | not ready |
| Variations | not yet built | not yet built | not ready |
| Actual costs | not yet built | not yet built | not ready |
| Cost to complete | not yet built | not yet built | not ready |
| Project margin | not yet built | not yet built | not ready |
| Explain construction project profitability | not yet built | not yet built | not ready |

## Video 7: Workforce finance (Day 7)

Production file: `docs/video-series/video-07-workforce-finance.md` (not yet created). Not yet built (users exist as login records only; there are no employee, contractor, payroll, timesheet or expense records).

| Required item (PART 10.10) | Evidence | Verified how | Status |
|---|---|---|---|
| Employees | not yet built | not yet built | not ready |
| Contractors | not yet built | not yet built | not ready |
| Payroll | not yet built | not yet built | not ready |
| Timesheets | not yet built | not yet built | not ready |
| Expenses | not yet built | not yet built | not ready |
| Project allocation | not yet built | not yet built | not ready |
| Explain how workforce operations feed finance | not yet built | not yet built | not ready |

## Video 8: Reporting (Day 8)

Production file: `docs/video-series/video-08-reporting-fpa.md` (not yet created). Not yet built.

| Required item (PART 10.11) | Evidence | Verified how | Status |
|---|---|---|---|
| P&L | not yet built | not yet built | not ready |
| Balance sheet | not yet built | not yet built | not ready |
| Cash flow | not yet built | not yet built | not ready |
| Project margin | not yet built | not yet built | not ready |
| Budget variance | not yet built | not yet built | not ready |
| Forecast | not yet built | not yet built | not ready |
| Drill-down | not yet built | not yet built | not ready |
| Explain how reporting derives from the ledger | not yet built | not yet built | not ready |

## Video 9: Controls (Day 9)

Production file: `docs/video-series/video-09-audit-controls.md` (not yet created). Not yet built beyond Day 1 foundations: permissions and an authentication-only audit log exist (login success, login failure, logout), but there are no approvals, control tests or period close. Day 1 role-based access is read-only evidence, not the Video 9 deliverable.

| Required item (PART 10.12) | Evidence | Verified how | Status |
|---|---|---|---|
| Permissions | Day 1 foundation exists (`backend/app/permissions/access.py`, `/admin/roles`) but the video needs the finished control set | Day 1: `04-restricted.spec.ts`, `03-admin.spec.ts`. Not the Day 9 feature. | not ready |
| Approval | not yet built | not yet built | not ready |
| Audit logs | Authentication events only (`audit_logs`: `auth.login.succeeded`, `auth.login.failed`, `auth.logout`); no data-change audit | Day 1 only: `backend/tests/test_auth.py`. Not sufficient for the video. | not ready |
| Control tests | not yet built | not yet built | not ready |
| Reconciliations | not yet built | not yet built | not ready |
| Period close | not yet built (period status values exist; no close workflow) | not yet built | not ready |
| Explain why a finance system must show what happened and who approved it | not yet built | not yet built | not ready |

## Video 10: Launch (Day 10)

Production file: `docs/video-series/video-10-platform-launch.md` (not yet created). Not yet built: 12 of 14 destinations show "Not built yet".

| Required item (PART 10.13) | Evidence | Verified how | Status |
|---|---|---|---|
| All modules | not yet built (2 of 14 destinations live) | `06-navigation.spec.ts` confirms the 12 not-built destinations | not ready |
| Desktop | not yet built (Day 1 screens only) | not yet built | not ready |
| Mobile | not yet built (Day 1 screens only) | not yet built | not ready |
| Connected transaction journey | not yet built | not yet built | not ready |
| Test results | not yet built (final run) | not yet built | not ready |
| Architecture | `ARCHITECTURE.md` exists at Day 1 scope; needs the final version | Manual | not ready |
| Explain what works, what is simulated and what an enterprise extension would require | not yet built | not yet built | not ready |

Also required for the series (PART 10.14): `production-checklist.md` and `docs/video-series/video-evidence-register.md` are listed in the PART 10.14 tree. This file is the register at the repository root; no `production-checklist.md` exists yet.
