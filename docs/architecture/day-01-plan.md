# Day 1 plan and contract (stage lead)

Status: binding for every Day 1 builder and critic. Only the stage lead edits this file.
Spec sources: `MASTER_BUILD_PROMPT.md` PART 9 Day 1, PART 18, PART 2, 3, 5, 7, 8, 12, 13;
`APPLICATION_BUILDING_STANDARD.md` (all 26 sections).

## Day 1 acceptance criteria (the Day 1 bar)

- AC1 Environment: Python 3.13 venv and Node 24 / npm 11 toolchain install from pinned files and start.
- AC2 Database: SQLite file created by `alembic upgrade head` from an empty folder; foreign keys enforced on every connection.
- AC3 Migrations: one Alembic revision creates every Day 1 table with FKs, unique, check constraints and indexes; downgrade works.
- AC4 Persisted data: deterministic seed loads 3 legal entities, 4 currencies, 15 departments, cost centres, 13 roles, users with role assignments and financial periods; re-running the seed with `--reset` gives identical data; a data-quality report runs after every seed and passes.
- AC5 API: the endpoints in "API contract" below exist, return the documented shapes from the database (not constants), enforce authentication and company isolation server-side, and are covered by Pytest.
- AC6 UI: login, company selector (3 entities + group view where allowed), Finance Home and Administration screens render genuine persisted data from the API; the 12 not-yet-built destinations are visible but disabled with an honest "not built yet" state.
- AC7 Responsive and accessible: usable at 1920x1080, 1440x900, 768x1024, 390x844; keyboard operable; visible focus; automated axe check with no serious/critical violations on Day 1 screens.
- AC8 Tests: Pytest, Vitest and Playwright suites run and pass, actual output recorded.
- AC9 Honesty: no fake controls, statistics or data; synthetic data is labelled as synthetic.

## Fixed decisions

- Repo root: `nsimbe-one/`. Backend in `backend/`, frontend in `frontend/`.
- Never create, edit, delete or `git add` anything under `docs/financial-rules/bar/` (Stage 0 owns it).
- Python: `<path to Python 3.13>\python.exe` (3.13.9) creates `backend/.venv`. The bare `python` on PATH is a Store stub; never use it. All deps pinned in `backend/requirements.txt` (exact `==` versions).
- Node v24.19.0, npm 11.17.0. `.nvmrc` at repo root contains `24.19.0`. `frontend/package.json` has `"engines"`.
- Database file: `data/db/nsimbe.sqlite3` (gitignored). Override with env `NSIMBE_DATABASE_URL`. Tests use a temp-file SQLite DB, never the dev DB.
- SQLite pragmas on every connection: `foreign_keys=ON`, `journal_mode=WAL` (file DBs only).
- Alembic: `backend/alembic.ini`, scripts in `backend/migrations/`, `render_as_batch=True`, first revision id `0001_day1_foundation`.
- Money: no monetary amounts on Day 1. Currency precision lives in `currencies.minor_units`. Rounding rules are set by the Stage 0 bar, not Day 1.
- Timestamps: UTC, stored ISO-8601; dates as `DATE`.
- Synthetic data only. Email domain `marrenby-construction.example` (reserved .example TLD). Registration numbers are synthetic and labelled so.
- No runtime AI, no external network calls from the app.

### Group structure
- `companies` holds the three legal entities only. Group facts live in `system_settings`: `group.name = Marrenby Construction Group`, `group.reporting_currency = GBP`.
- `subsidiaries` table is not built on Day 1 (no consumer yet; group consolidation arrives with reporting).

| code | legal_name | country | functional currency | timezone |
|---|---|---|---|---|
| MCUK | Marrenby Construction UK Ltd | GB | GBP | Europe/London |
| MIEG | Marrenby Infrastructure Europe GmbH | DE | EUR | Europe/Berlin |
| MPME | Marrenby Projects Middle East LLC | AE | AED | Asia/Dubai |

All three entities use a 1 October to 30 September financial year (`fiscal_year_start_month = 10`), so group periods align and match the frozen bar (`docs/financial-rules/bar/CONVENTIONS.md` s.2). Decided by the product owner 2026-11-16 (was calendar year).

### Currencies
GBP, EUR, USD, AED; all `minor_units = 2`. Exchange rates are Day 5, not Day 1.

### Departments (group-level, 15) and reporting lines (`parent_department_id`)
| code | name | reports to |
|---|---|---|
| EXE | Executive Management | (none) |
| FIN | Finance | EXE |
| FCT | Financial Control | FIN |
| AP | Accounts Payable | FCT |
| AR | Accounts Receivable | FCT |
| TRS | Treasury | FIN |
| PRC | Procurement | COM |
| COM | Commercial | EXE |
| PM | Project Management | OPS |
| ENG | Engineering | OPS |
| OPS | Operations | EXE |
| HR | Human Resources | EXE |
| LEG | Legal | EXE |
| IT | Information Technology | EXE |
| HSE | Health and Safety | OPS |

### Cost centres (company-specific; `code = {ENTITY}-{DEPT}-{NNN}`)
- MCUK: one cost centre for each of the 15 departments, plus `MCUK-OPS-200 Operations - Northern Region` and `MCUK-PM-200 Project Management - Major Projects`.
- MIEG: EXE, FIN, FCT, AP, AR, PRC, COM, PM, ENG, OPS, HR, HSE (12). Treasury, Legal and IT are served from the UK.
- MPME: EXE, FIN, AP, AR, PRC, COM, PM, ENG, OPS, HSE (10). Financial Control, Treasury, HR, Legal and IT are served from the UK.
- Numbers: 100 for the first cost centre of a department. Each cost centre has an `owner_user_id` (budget holder) where a suitable user exists in that entity, else NULL.

### Roles (13): the 12 roles of PART 12 plus System Administrator
`GROUP_FD` Group Finance Director, `FD` Finance Director, `FC` Financial Controller, `FM` Finance Manager, `AP_OFFICER`, `AR_OFFICER`, `TREASURY_ANALYST`, `PROJECT_ACCOUNTANT`, `HR_PAYROLL` HR/Payroll Officer, `AUDITOR`, `PROJECT_MANAGER`, `EMPLOYEE`, `SYS_ADMIN` System Administrator.
SYS_ADMIN is added because user and role administration must belong to someone, and segregation of duties keeps it away from finance approval roles. It holds no finance permissions.
Group scope (role assignment with `company_id = NULL`) is allowed only for GROUP_FD, AUDITOR, TREASURY_ANALYST, SYS_ADMIN (`roles.allows_group_scope`).

### Permissions (Day 1 catalogue only; later days add their own)
| code | granted to |
|---|---|
| `companies.read` | all roles |
| `org.read` (departments, cost centres) | all roles |
| `periods.read` | all roles |
| `currencies.read` | all roles |
| `users.read` | SYS_ADMIN, GROUP_FD, FD, FC, AUDITOR |
| `roles.read` | SYS_ADMIN, GROUP_FD, FD, FC, AUDITOR |

### Users (approx. 40, synthetic)
- Group scope: 1 GROUP_FD, 2 AUDITOR (internal audit lead, external audit read-only), 1 TREASURY_ANALYST (group treasury), 1 SYS_ADMIN.
- MCUK: FD 1, FC 1, FM 1, AP_OFFICER 2, AR_OFFICER 1, PROJECT_ACCOUNTANT 2, HR_PAYROLL 1, PROJECT_MANAGER 2, EMPLOYEE 2.
- MIEG: FD 1, FC 1, FM 1, AP_OFFICER 1, AR_OFFICER 1, PROJECT_ACCOUNTANT 1, HR_PAYROLL 1, PROJECT_MANAGER 2, EMPLOYEE 1.
- MPME: FD 1, FM 1, AP_OFFICER 1, AR_OFFICER 1, TREASURY_ANALYST 1, PROJECT_ACCOUNTANT 1, HR_PAYROLL 1, PROJECT_MANAGER 1, EMPLOYEE 1.
- One role assignment per user on Day 1 (clean segregation of duties). Names realistic for the country of the home entity. Usernames `firstname.lastname` lower-case ASCII.
- Passwords: the seed reads the demo password from env `NSIMBE_DEMO_PASSWORD`; if unset the seed refuses to create users and says how to set it. `.env.example` documents the variable with a placeholder. Hashing: stdlib `hashlib.scrypt` (or PBKDF2-SHA256, >= 600k iterations) with per-user random salt, constant-time compare. No secret is committed.

### Financial periods
- Per company, FY2025/26, FY2026/27, FY2027/28: 12 monthly periods each (108 rows). `fiscal_year` stores the year the FY starts (FY2026/27 -> 2026); period 01 = October, period 12 = September. `name` like `Oct 2026`. UI label `FY2026/27` (formatted from `fiscal_year` and the company's `fiscal_year_start_month`; a start month of 1 would format as `FY2026`).
- Status from the demo date D: FY2025/26 periods `closed` (the 30 Sep 2026 year-end close is complete, per the bar); periods from Oct 2026 to the month of D `open`; later periods `future`. At D = 2026-11-16: Oct and Nov 2026 open (bar scenarios E, H and the Day 2 journal need both). Valid D: 2026-10-01 to 2028-09-30.
- Demo date default `2026-11-16`, configurable by `--demo-date` and env `NSIMBE_DEMO_DATE`. Stored in `system_settings` as `demo.date`.
- "Current period" of a company = the open period containing D.

## Day 1 tables (migration 0001)
`currencies`, `companies`, `system_settings`, `departments`, `cost_centres`, `users`, `roles`, `permissions`, `role_permissions`, `user_roles`, `financial_periods`, `user_sessions`, `audit_logs`. (`alembic_version` stands in for `schema_migrations`.)

Key columns and constraints (builders may add columns with reason; may not drop these):
- `currencies(code CHAR(3) PK CHECK length 3 upper, name, symbol, minor_units INT CHECK 0..4, is_active)`
- `companies(id PK, code UNIQUE, legal_name UNIQUE, short_name, country_code CHAR(2), functional_currency_code FK currencies, registration_number, registered_address, timezone, fiscal_year_start_month CHECK 1..12, is_active, created_at, updated_at)`
- `system_settings(key PK, value, description, updated_at)`
- `departments(id PK, code UNIQUE, name UNIQUE, parent_department_id FK departments NULL, description, CHECK parent <> id)`
- `cost_centres(id PK, code UNIQUE, name, company_id FK, department_id FK, owner_user_id FK users NULL, is_active)`, index on company_id
- `users(id PK, username UNIQUE, email UNIQUE, full_name, job_title, home_company_id FK, department_id FK, password_hash, is_active, last_login_at, created_at)`
- `roles(id PK, code UNIQUE, name UNIQUE, description, allows_group_scope BOOL)`
- `permissions(id PK, code UNIQUE, module, description)`; `role_permissions(role_id, permission_id) PK both`
- `user_roles(id PK, user_id FK, role_id FK, company_id FK NULL, valid_from DATE, valid_to DATE NULL, CHECK valid_to >= valid_from)`; unique (user_id, role_id, company_id) including a partial unique index for the NULL company case
- `financial_periods(id PK, company_id FK, fiscal_year, period_number CHECK 1..12, name, start_date, end_date CHECK >= start_date, status CHECK IN ('future','open','closed'), closed_at NULL)`, UNIQUE(company_id, fiscal_year, period_number), index (company_id, start_date)
- `user_sessions(id PK, token_hash UNIQUE, user_id FK, created_at, expires_at, revoked_at NULL)` (store SHA-256 of the token, never the token)
- `audit_logs(id PK, occurred_at, actor_user_id FK NULL, company_id FK NULL, action, entity_type, entity_id NULL, detail_json NULL)`; Day 1 records login success, login failure (no password in detail), logout.

## API contract (`/api/v1`, FastAPI, Pydantic response schemas; never return ORM models)
Errors: `{"detail": {"code": "<snake_case>", "message": "<human text>"}}` with 401 `not_authenticated`, 403 `forbidden`, 404 `not_found`; FastAPI's own 422 for request validation.
Auth: HttpOnly cookie `nsimbe_session`, SameSite=Lax, 8 h expiry, server-side session row. Every endpoint except `GET /health` and `POST /auth/login` requires a valid session. Company isolation: a user can see a company only if they hold a role in it or a group-scope role; inaccessible company ids return 404 (no enumeration).

| Method, path | Permission | Response |
|---|---|---|
| GET /health | none | `{status, database, migration_revision, seed_version, demo_date, data_classification:"synthetic"}`; `database` is a real `SELECT 1`; 503 if DB unreachable |
| POST /auth/login `{username, password}` | none | sets cookie; returns `Me`; 401 `invalid_credentials` with one generic message for unknown user, wrong password or inactive user |
| POST /auth/logout | session | 204; revokes session; clears cookie |
| GET /auth/me | session | `Me` |
| GET /companies | companies.read | `Company[]` accessible to the user, ordered by code |
| GET /companies/{id} | companies.read | `Company` |
| GET /companies/{id}/cost-centres | org.read | `CostCentre[]` ordered by code |
| GET /departments | org.read | `Department[]` ordered by code; each with `cost_centres` limited to companies the user can access; optional `?company_id=` filter |
| GET /financial-periods?company_id=&fiscal_year= | periods.read | `FinancialPeriod[]` ordered by start_date; `company_id` required |
| GET /currencies | currencies.read | `Currency[]` |
| GET /users?company_id= | users.read | `UserSummary[]` for users whose home company or role assignment is in a company the caller can access (group-scope users appear for callers with group scope); optional company filter |
| GET /roles | roles.read | `Role[]` with permission codes and `user_count` |

Schemas:
- `Me = {user: {id, username, full_name, email, job_title, home_company: {id, code, short_name}, department: {code, name}}, roles: [{role_code, role_name, company: {id, code, short_name} | null}], permissions: [code], has_group_scope: bool, accessible_company_ids: [int]}`
- `Currency = {code, name, symbol, minor_units}`
- `PeriodRef/FinancialPeriod = {id, company_id, fiscal_year, period_number, name, start_date, end_date, status}`
- `Company = {id, code, legal_name, short_name, country_code, country_name, functional_currency: Currency, registration_number, registered_address, timezone, fiscal_year_start_month, current_period: FinancialPeriod | null}`
- `CostCentre = {id, code, name, company_id, department: {id, code, name}, owner: {id, full_name, job_title} | null, is_active}`
- `Department = {id, code, name, description, parent: {id, code, name} | null, cost_centres: [{id, code, name, company_id}]}`
- `UserSummary = {id, username, full_name, email, job_title, home_company: {id, code, short_name}, department: {code, name}, roles: [{role_code, role_name, company_code | null}], is_active, last_login_at | null}`
- `Role = {code, name, description, allows_group_scope, permissions: [code], user_count}`

## Frontend contract
- Vite dev server proxies `/api` to `http://127.0.0.1:8000`, so the cookie is same-origin. No CORS in dev.
- Routes: `/login`, `/` Finance Home, `/admin/users`, `/admin/roles`, `/admin/organisation` (departments and cost centres), `/admin/calendar` (financial periods and currencies).
- Selected entity is held in the URL query `?entity=MCUK` (or `?entity=GROUP`), mirrored to localStorage, preserved across navigation.
- Navigation: the 14 destinations of PART 7.4. Day 1 live: Finance Home, Administration. The other 12 are listed, disabled, with text (not colour alone) saying they are not built yet. They never navigate to empty screens.
- Finance Home (entity): entity header (legal name, registration number labelled synthetic, country, functional currency, timezone), current period and its status, FY of D period calendar (12 months with status as text and icon), cost centres table grouped by department with owner (search, sort), the caller's roles in this entity.
- Finance Home (group view, only with group scope): table of the three entities (code, legal name, country, functional currency, current period, count of open periods), group reporting currency from `/health` or settings note "GBP". No totals that add different currencies.
- Every screen: loading, empty, error (with retry) and permission-restricted states. Session expiry returns the user to `/login` with the intended URL preserved.
- A visible "Synthetic demonstration data" label in the app chrome.

## Pieces and file ownership
| Piece | Owner files | Depends on |
|---|---|---|
| P1 Backend foundation and schema | `backend/` except `app/demo_data/`, `app/api/routes_*`, `app/schemas/`, `app/services/`, `app/permissions/` | none |
| P2 Demo data and data-quality report | `backend/app/demo_data/**`, `backend/tests/test_seed*.py`, `backend/tests/test_data_quality*.py`, `DEMO_DATA_SPECIFICATION.md`, `.env.example` | P1 |
| P3 API, auth, permissions | `backend/app/api/**` (routers), `backend/app/schemas/**`, `backend/app/services/**`, `backend/app/permissions/**`, `backend/tests/test_api*.py`, `backend/tests/test_auth*.py` | P1 |
| P4 Frontend app | `frontend/**`, `.nvmrc`, `docs/application-standard/design-direction.md` | contract above |
| P5 Integration, e2e, scripts | `scripts/**`, `frontend/tests/e2e/**`, `frontend/playwright.config.ts`, `docs/test-evidence/**` | P1-P4 |
| P6 Reference docs | `DATABASE_DESIGN.md`, `docs/database/**`, `API_SPECIFICATION.md`, `docs/api/**`, `docs/video-series/video-01-foundation.md`, `VIDEO_EVIDENCE_REGISTER.md` | P1-P4 |

The stage lead owns the root status docs (`README.md`, `PROJECT_STATUS.md`, `KNOWN_LIMITATIONS.md`, `ARCHITECTURE.md`, `CHANGELOG.md`, `FINANCIAL_RULES.md`, `TEST_STRATEGY.md`) and `docs/stage-reports/`.
