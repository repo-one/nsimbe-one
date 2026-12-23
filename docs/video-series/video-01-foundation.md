# Video 1: Foundation

Series: Building a Finance Department in 10 Days. Source brief: `MASTER_BUILD_PROMPT.md` PART 10.1 to 10.4, PART 10.14 and PART 9 Day 1.
Target length: 150 seconds (inside the 90 to 150 second target). Language: British English. Everything on screen is real and synthetic.

Truthfulness rules for this video (PART 8.3 and 10.3):

- Terminal shots: type the exact command listed and show the real output of that command. Never paste, retype or edit output.
- Figures quoted in this file come from `docs/test-evidence/day-01/README.md` or `docs/stage-reports/day-01-rounds.md` and are labelled "at time of writing". Re-read them from a fresh run before recording; if they have changed, change the on-screen caption and the narration.
- Only Finance Home and read-only Administration are built. The other 12 navigation destinations say "Not built yet". Do not click into, describe or imply any other module.
- Do not mention or show: money, journals, exchange rates, rate limiting or account lockout. None exist yet.
- Do not state the financial-year convention or name specific periods. Say "monthly financial periods per entity" and let the screen show them.
- Never show the demo password. Set it off camera, or set it on camera with the characters hidden.

## 1. Title

Video 1: Foundation. Three companies, one database, one authoritative API.
On-screen title card text: "Building a Finance Department in 10 Days. Day 1: Foundation". Subtitle from the series: "From database architecture to a complete international construction finance operating system." Footer on every shot of the application: the app's own "Synthetic demonstration data" band is visible.

## 2. Opening hook (0 to 10 s)

> "Day one of building a finance system. No money moves yet. First: three companies, one database, and a server that decides who sees what."

Visual: title card for 2 s, then the split of terminal (left) and Finance Home group view (right) cut from section 6.

## 3. Full narration (about 150 s, about 380 words)

Read at a steady pace. Section timings follow PART 10.2.

**Opening hook (0 to 10 s)**

"Day one of building a finance system. No money moves yet. First: three companies, one database, and a server that decides who sees what."

**Business context (10 to 25 s)**

"Marrenby is a fictional construction group: a UK company reporting in pounds, a German one in euros, a UAE one in dirhams. Everything you will see is synthetic data, and the application labels it as synthetic on every page."

**Engineering explanation (25 to 60 s)**

"Python owns the financial processing. One FastAPI service holds every business rule, so there is one authoritative API and no logic copied into a second language. Node.js is only the frontend toolchain: it builds, tests and serves the React app, and holds no financial logic. The database is SQLite, and every schema change is an Alembic migration, a versioned file rather than a manual edit. Foreign keys are switched on for every connection, because SQLite leaves them off by default. And company isolation is enforced on the server. The company selector in the browser is a convenience; the server decides what each user may see."

**Working application (60 to 95 s)**

"Signed in as the Group Finance Director, Finance Home lists all three entities with their currencies and current periods, read from the database. Pick an entity and its cost centres and monthly financial periods follow, and the entity stays in the address. Administration shows users, roles, departments and the calendar, read only. Now a project manager who belongs to the UK entity asks for the German one: the server returns not found, and the screen falls back to their own entity with a notice. On a phone-sized screen the navigation becomes a drawer. Every destination that is not built says so."

**Unlimited-budget alternative (95 to 120 s)**

"With an unlimited budget this would change. A managed cloud database with point-in-time recovery, cloud hosting, and enterprise identity: single sign-on, multi-factor authentication and automated user provisioning, plus central governance of audit and change. Today sign-in is local to the application. The boundaries chosen here, one API, server-side authorisation and migrations, are the ones that would carry over."

**Conclusion (120 to 150 s)**

"What exists today: the environments, the schema, three entities, a company selector, Finance Home and read-only Administration, all checked by automated tests. At time of writing, 210 backend tests and 113 browser tests passed, with 3 skipped by design. What does not exist yet: money, journals and exchange rates. Tomorrow, the general ledger."

## 4. Shot list

All paths are relative to the repository root `<repo>`. App URLs assume `scripts\dev.ps1` is running (web app `http://127.0.0.1:5173`, API `http://127.0.0.1:8000`).

| # | Time | Section | Shot | Grounding (exists now) |
|---|---|---|---|---|
| 1 | 0 to 2 s | Hook | Title card | Text from section 1 |
| 2 | 2 to 10 s | Hook | Terminal and Finance Home group view side by side (reuse shots 14 and 16) | Section 6 |
| 3 | 10 to 25 s | Context | Group view of Finance Home, then pan to the three currencies column | Route `/` as `nicholas.ashdown`; evidence still `docs/test-evidence/day-01/screenshots/finance-home-group-desktop-1920.png` |
| 4 | 10 to 25 s | Context | Zoom on the "Synthetic demonstration data" band | Band in `frontend/src/layouts/AppShell.tsx` and login page; visible in every screenshot in `docs/test-evidence/day-01/screenshots/` |
| 5 | 25 to 33 s | Engineering | Terminal: tool versions | Command `.\scripts\versions.ps1`; show the real output |
| 6 | 33 to 40 s | Engineering | Project structure in the editor sidebar: `backend/`, `frontend/`, `scripts/`, `data/`, `docs/` | Top-level folders exist. Expand `backend/app/` (api, core, database, demo_data, models, permissions, schemas, services) and `frontend/src/` (app, components, features, hooks, layouts, services) |
| 7 | 40 to 46 s | Engineering | Code: Python is the business API | `backend/app/main.py` (FastAPI app), `backend/requirements.txt` (pinned Python dependencies) |
| 8 | 46 to 51 s | Engineering | Code: Node is the toolchain only | `frontend/package.json` (`scripts`: dev, build, test, lint, typecheck, e2e; `engines.node`), `.nvmrc` |
| 9 | 51 to 56 s | Engineering | Code: foreign keys on for every connection | `backend/app/database/session.py`, function `create_db_engine` (`PRAGMA foreign_keys=ON`) |
| 10 | 56 to 60 s | Engineering | Architecture diagram | `ARCHITECTURE.md`, the code block at the top (Browser, FastAPI, SQLAlchemy, SQLite) |
| 11 | 60 to 68 s | Working app | Terminal: create the database and run migrations and seed | Command `.\scripts\reset-db.ps1` with `NSIMBE_DEMO_PASSWORD` already set; show the real output (upgrade to head, seed counts, data-quality report) |
| 12 | 68 to 72 s | Working app | Terminal: confirm migration revision | Command `cd backend; .venv\Scripts\alembic current`; show the real output |
| 13 | 72 to 76 s | Working app | Database footage: schema and records | `docs/database/erd.md` (diagram), then Finance Home entity view, which is the persisted records |
| 14 | 76 to 82 s | Working app | Sign in and Finance Home, group view, then select each entity | `/login`, then `/`, username `nicholas.ashdown` (Group Finance Director, group scope); select entity in the header selector; URL shows `?entity=` |
| 15 | 82 to 86 s | Working app | Administration: Users, then Organisation, then Calendar | `/admin/users` (37 users, 25 per page, search), `/admin/organisation` (departments and cost centres), `/admin/calendar` (monthly financial periods per entity and currencies) |
| 16 | 86 to 91 s | Working app | Company isolation: sign out, sign in as `michael.brennan` (project manager, UK entity), open `/?entity=MIEG` | Falls back to the user's own entity with a notice; `/admin/users` shows Restricted. Covered by `frontend/tests/e2e/04-restricted.spec.ts` |
| 17 | 91 to 95 s | Working app | Mobile view | Edge DevTools device emulation at 390x844 on `/`; open the menu drawer; still `docs/test-evidence/day-01/screenshots/finance-home-entity-mobile-390.png` as a fallback |
| 18 | 95 to 120 s | Enterprise | Static slide, no application footage | Text taken from the "Enterprise comparison (Day 1)" section of `ARCHITECTURE.md` (managed database, cloud hosting, enterprise identity with SSO, MFA and SCIM, governance) |
| 19 | 120 to 130 s | Conclusion | Terminal: backend test run | Command `cd backend; .venv\Scripts\python -m pytest -q -p no:warnings`; show the real output (takes about 2 minutes, so cut to the final summary line; do not speed up so that it appears to run faster than it did) |
| 20 | 130 to 145 s | Conclusion | Navigation rail with 12 "Not built yet" entries, then axe and e2e evidence | Rail on `/`; `docs/test-evidence/day-01/README.md` result section; `docs/test-evidence/day-01/axe-results.json` |
| 21 | 145 to 150 s | Conclusion | End card | "Next: Day 2, General Ledger" |

## 5. Screen recording instructions

- Resolution 1920x1080, browser Microsoft Edge (the version the evidence run used is recorded in `docs/test-evidence/day-01/run-info.json`). Browser zoom 100 percent. Hide bookmarks and extensions.
- Terminal: PowerShell, font size large enough to read at 1080p, window width about 100 columns. Working directory is the repository root. Clear the screen before each command.
- Environment before recording (off camera): `.\scripts\setup.ps1` already run; `data\db\` does not exist, so shot 11 creates the database on camera.
- Set the demo password off camera: `$env:NSIMBE_DEMO_PASSWORD = '<chosen, 12+ characters>'`. Do not display it. When signing in, type it with the recording paused or crop the field.
- Record shots 5 and 11 to 12 as a single terminal take if possible; otherwise record each separately and do not reorder their output.
- Start `.\scripts\dev.ps1` before shot 14. Wait until `http://127.0.0.1:8000/api/v1/health` responds before opening the app.
- Mobile: use Edge DevTools device toolbar, custom size 390x844. Reload after changing the size.
- Do not run `npm run e2e` while recording the app: it uses its own ports (8100 and 5174) and a temporary database, so it will not disturb the demo, but it is slow and noisy. Use the committed evidence instead.

## 6. Code footage

Show each file for 4 to 6 seconds with the relevant lines highlighted. Do not scroll quickly.

| Shot | File | What to highlight |
|---|---|---|
| 7 | `backend/app/main.py` | The FastAPI application object and router registration |
| 7 | `backend/requirements.txt` | The pinned Python dependencies (FastAPI, SQLAlchemy, Alembic) |
| 8 | `frontend/package.json` | `engines.node` and the `scripts` block |
| 9 | `backend/app/database/session.py` | `create_db_engine` and its `PRAGMA foreign_keys=ON` |
| optional | `backend/migrations/versions/0001_day1_foundation.py` | The first revision, the only one at time of writing |
| optional | `backend/app/permissions/access.py` | `accessible_company_ids` logic (the server decides which companies a user may see) |
| optional | `frontend/src/app/navigation.ts` | The `live: true` flag on Finance Home and Administration only |

## 7. Database footage

- Create: `.\scripts\reset-db.ps1` (header: "Rebuild the demo database: alembic upgrade head, then seed --reset"). Show the real output.
- Revision: `cd backend; .venv\Scripts\alembic current`. Show the real output.
- Schema: `docs/database/erd.md` and, briefly, `docs/database/data-dictionary.md`.
- Records: the application pages are the persisted records. Optionally also show `data\db\seed-report.md` (the data-quality report the seed writes beside the database file).
- Optional direct query (not yet rehearsed; run it once off camera before including it, and drop the shot if it fails): from `backend/`, `.venv\Scripts\python -c "import sqlite3; c=sqlite3.connect('file:../data/db/nsimbe.sqlite3?mode=ro', uri=True); print(c.execute('select code, legal_name from companies order by code').fetchall())"`. Show the real output.

## 8. Working demonstration (script for shots 14 to 17)

1. Open `http://127.0.0.1:5173`. The login page shows the synthetic data label. Sign in as `nicholas.ashdown`.
2. Finance Home, group view (`/`): a table of the three entities with functional currency, current period and open-period count, all from `GET /api/v1/companies`.
3. Use the entity selector to choose each entity in turn. Show the entity header, the monthly financial periods and the cost centres. Point at `?entity=` in the address bar. Reload to show the entity persists.
4. Click Administration. Show Users (37 users, search, 25 per page), then Organisation, then Calendar. These pages are read-only; do not suggest that anything can be edited.
5. Sign out. Sign in as `michael.brennan`. Open `http://127.0.0.1:5173/?entity=MIEG`. Show the fallback notice. Open Administration, Users: it shows Restricted.
6. Mobile: set the window to 390x844, open `/`, open the menu button to show the drawer, close it.
7. Show the navigation rail: Finance Home and Administration are links; the other 12 read "Not built yet". Do not click them.

Counts shown on screen (3 entities, 37 users, 13 roles) come from the seed (`DEMO_DATA_SPECIFICATION.md`) and are read from the API by the e2e tests; read them off the live screen rather than from this file.

## 9. Technical explanation (for the voice-over and for on-screen captions)

- Why two languages: Python owns financial processing because the later days need exact decimal arithmetic, mature testing and typed API contracts. Node.js runs the build, the dev server and the tests and holds no financial logic, so nothing is duplicated across languages (`ARCHITECTURE.md`, Technology decisions).
- Why SQLite: zero install, one file, transactional; suitable for a single-backend demonstration. Only the backend opens the file. Foreign keys are enabled on each connection and a test asserts it (`backend/tests/test_foundation_migration.py::test_foreign_keys_pragma_is_on_for_new_connections`).
- Why Alembic: schema changes are versioned revisions. Tests assert that upgrade creates the Day 1 tables, that downgrade removes them and that the migration matches the models (same test file).
- Company isolation: a company a user cannot access returns 404 on every company-scoped endpoint, the same as a company that does not exist (`backend/tests/test_api_access.py::test_other_company_is_404_on_every_company_scoped_endpoint`; browser journey in `04-restricted.spec.ts`).
- Synthetic labelling: `system_settings` records `data.classification = synthetic`, the seed's data-quality report fails if the label, the synthetic e-mail domain or the registration-number prefix is missing, and the app shows the label on every page.
- Limits to state if asked: sign-in is local passwords with server-side sessions; no rate limiting, lockout, MFA or SSO; no backup or restore procedure yet; the database is regenerated, not recovered (`API_SPECIFICATION.md` section 7, `DATABASE_DESIGN.md` section 7).

## 10. Enterprise alternative

From `ARCHITECTURE.md`, "Enterprise comparison (Day 1)". No prices. Show as a slide of four short lines:

- Managed relational database with point-in-time recovery, in place of a single SQLite file.
- Cloud hosting behind a load balancer, in place of a local development server.
- Enterprise identity with SSO, MFA and SCIM provisioning, in place of local passwords.
- Governance: central audit log retention, change management, data classification.

Closing line for this section: the service boundaries (one API, server-side authorisation, migrations) carry over.

## 11. Closing (120 to 150 s)

Narration as in section 3. Final on-screen text: "Day 1 complete: persisted, synthetic company data. Not built yet: money, journals, exchange rates." Then: "Day 2: General Ledger".

## 12. Required completed features

All present at time of writing (see the evidence register, Video 1 table):

- Python and Node.js environments (`scripts\setup.ps1`, `scripts\versions.ps1`).
- FastAPI backend, SQLite database, SQLAlchemy models, Alembic migration `0001_day1_foundation`.
- Seed with three companies, departments, cost centres, users, roles, currencies and monthly financial periods per entity.
- Login, server-side company isolation, company selector, Finance Home (group and entity views), read-only Administration (Users, Roles, Organisation, Calendar).
- Mobile layout with navigation drawer.

Not required and not to be shown: any of the other 12 destinations, any posting, any payment, any rate.

## 13. Evidence checklist

Tick each item only after the footage has been shot from the real system. Verification status for each item is tracked in `VIDEO_EVIDENCE_REGISTER.md`.

- [ ] `.\scripts\versions.ps1` real output on screen.
- [ ] Project structure shown from the real folders.
- [ ] `.\scripts\reset-db.ps1` real output on screen (database created, migration applied, seed, data-quality report).
- [ ] `alembic current` real output on screen.
- [ ] Code shown: `backend/app/main.py`, `backend/app/database/session.py`, `frontend/package.json`.
- [ ] ERD from `docs/database/erd.md`.
- [ ] Login, group Finance Home, each of the three entities via the selector.
- [ ] Administration: Users, Organisation, Calendar.
- [ ] Isolation journey as `michael.brennan` with `?entity=MIEG`.
- [ ] Mobile view at 390x844 with the drawer.
- [ ] Rail showing 12 "Not built yet" destinations.
- [ ] Test summary lines from a real run, or from `docs/test-evidence/day-01/README.md`, labelled "at time of writing".
- [ ] Enterprise slide matches `ARCHITECTURE.md`, no prices.
- [ ] No password, token or cookie visible in any shot.
- [ ] No mention of the financial-year convention or named periods.
