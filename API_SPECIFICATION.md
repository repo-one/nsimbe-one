# API specification (Day 1 and Day 2)

Base path: `/api/v1`. FastAPI app `Nsimbe One API` version `0.1.0`
(`backend/app/main.py`). JSON in, JSON out. All data is synthetic.

The machine-readable spec is [`docs/api/openapi.json`](docs/api/openapi.json), generated from the live
app. A test (`backend/tests/test_docs_openapi.py`) fails if the committed file differs from
`app.openapi()` or if an endpoint of the Day 1 or Day 2 plan's contract table is missing. Regenerate after any
API change, from the repo root (PowerShell):

```powershell
backend\.venv\Scripts\python scripts\export_openapi.py
```

This document describes behaviour the OpenAPI file cannot (permissions, database and audit effects,
isolation). Everything here was checked against the routers in `backend/app/api/`, the services in
`backend/app/services/` and the permission code in `backend/app/permissions/`. Tables and columns are
described in [`DATABASE_DESIGN.md`](DATABASE_DESIGN.md) and
[`docs/database/data-dictionary.md`](docs/database/data-dictionary.md).

There are 25 endpoints: the 12 of Day 1 (sections 5 and 6) and the 13 of Day 2 (section 8). Day 1's
only writes are the ones login and logout make to `user_sessions`, `users.last_login_at` and
`audit_logs`. Day 2 adds the journal workflow: seven endpoints that create, change and post journals
and write audit rows (sections 8 and 9). Day 2 documents all nine PART 13 headings for every
endpoint (method, purpose, request schema, response schema, validation, permissions, error handling,
database effects, audit effects). Endpoints for the other PART 13 resources (suppliers, customers,
exchange rates and so on) do not exist yet; calling them returns the 404 envelope.

## 1. Authentication

- `POST /auth/login` verifies the credentials and creates a server-side session row. The browser
  receives a random token in the `nsimbe_session` cookie. Only the SHA-256 hash of the token is
  stored (`user_sessions.token_hash`).
- Every endpoint except `GET /health` and `POST /auth/login` requires the cookie. The session is
  live only if its row exists, `revoked_at` is NULL, `expires_at` is in the future and the user is
  active. Anything else returns 401 `not_authenticated`. There is no bearer-token or API-key
  authentication.
- Cookie attributes:

| Attribute | Value |
|---|---|
| Name | `nsimbe_session` |
| Value | 43-character URL-safe random token (`secrets.token_urlsafe(32)`) |
| HttpOnly | yes |
| SameSite | `lax` |
| Path | `/` |
| Max-Age | whole seconds until the session expires (truncated, so 28799 for the default 8 hours) |
| Domain | not set (host-only) |
| Secure | only when env `NSIMBE_COOKIE_SECURE` is `1`, `true` or `yes` (case-insensitive), read on each login; unset for local http development |

- Session lifetime: `NSIMBE_SESSION_TTL_HOURS`, default 8, must be greater than 0. A fixed lifetime
  from login: there is no idle timeout and no renewal.
- Logout revokes the current session (`revoked_at`) and expires the cookie. Logging in again creates
  a new session and does not revoke earlier ones.
- Passwords are checked against scrypt hashes in constant time. For an unknown username a dummy
  hash is verified so response time does not reveal which usernames exist. The username is trimmed
  and lower-cased before lookup.

## 2. Error envelope

Application errors have one shape:

```json
{"detail": {"code": "<snake_case>", "message": "<human text>"}}
```

| Status | `code` | When | Message |
|---|---|---|---|
| 401 | `not_authenticated` | no cookie, unknown, expired or revoked session, or deactivated user | Authentication is required. |
| 401 | `invalid_credentials` | login with unknown user, wrong password or inactive user (one message for all three) | Invalid username or password. |
| 403 | `forbidden` | signed in but lacks the endpoint's permission | You do not have permission to perform this action. |
| 404 | `not_found` | company not accessible or not existing; any unmatched path under `/api/v1`; on Day 2 also an unknown journal or account code | The requested resource was not found. |

Day 2 adds more codes to the same envelope (409 `invalid_status`, `period_not_open`,
`already_reversed`, `cannot_reverse_reversal`; 403 `segregation_of_duties`; 422 `journal_rejected`,
`invalid_reason`, `invalid_date_range` and the structural-error codes). They are listed per endpoint
in section 8, and `journal_rejected`, whose `detail` also carries `reasons`, `imbalance_minor` and
`journal`, is described in 8.2. Envelope errors may therefore carry extra keys beside `code` and
`message`.

Responses that do not use that envelope:

- 422: FastAPI's request-validation body, `{"detail": [{"type", "loc", "msg", "input", ...}, ...]}`
  (a list, not an object). On protected endpoints authentication is resolved first, so an
  unauthenticated request with bad parameters gets 401, not 422.
- 405 for a wrong method on an existing path: `{"detail": "Method Not Allowed"}`.
- 503 from `GET /health` has the `Health` shape, not the envelope.

## 3. Company isolation and permissions

Access is computed per request from the database (`permissions/access.py`), never from the client.

- Role assignments count only if currently valid (`valid_from <= today <= valid_to or no end`, using
  the real UTC date, not the demo date).
- An assignment with `company_id` NULL is group scope. It counts only if its role has
  `allows_group_scope` true (seeded for `GROUP_FD`, `AUDITOR`, `TREASURY_ANALYST`, `SYS_ADMIN`). A
  group-scope assignment of any other role is ignored entirely: it grants no access, no permissions
  and does not appear in `/auth/me`.
- `accessible_company_ids` is every company if the user has at least one effective group-scope
  assignment, otherwise exactly the companies of their effective assignments.
- A company outside that set returns 404 `not_found`, the same as a non-existent id, so ids cannot be
  enumerated. A `company_id` query filter can narrow results, never widen them.
- For the Day 1 endpoints, permissions are the union of the permissions of all effective
  assignments. They are not scoped per company: a permission held through a role in one company
  applies to every company the user can access. **The Day 2 journal, ledger and trial-balance
  endpoints are different: they judge the permission in the company of the record** (a permission
  from a role assigned in that company, or from a group-scope role). The rule, with examples, is in
  8.1.
- 403 is only for a missing permission. Day 1 permissions: `companies.read`, `org.read`,
  `periods.read`, `currencies.read` (all roles) and `users.read`, `roles.read` (`SYS_ADMIN`,
  `GROUP_FD`, `FD`, `FC`, `AUDITOR`). Day 2 adds seven general-ledger permissions (8.1). A user with no effective assignment has no permissions and
  receives 403 on every permissioned endpoint.

Formats: dates are ISO `YYYY-MM-DD`. Datetimes are ISO-8601 without a zone suffix and are UTC
(for example `2026-11-16T16:03:44.012380`). Lists are not paginated; every list returns its full
result set (at most a few dozen rows on the seeded data).

## 4. Shared schemas

The Day 1 schemas are below; the general-ledger schemas (`Account`, `Journal`, `JournalInput`,
`AccountLedger`, `TrialBalance` and the rest) are in 8.3.

| Schema | Fields |
|---|---|
| `CompanyRef` | `id` int, `code` str, `short_name` str |
| `DepartmentRef` | `id` int, `code` str, `name` str |
| `DepartmentCodeRef` | `code` str, `name` str |
| `Currency` | `code` str, `name` str, `symbol` str, `minor_units` int |
| `FinancialPeriod` | `id` int, `company_id` int, `fiscal_year` int, `period_number` int, `name` str, `start_date` date, `end_date` date, `status` str (`future`, `open` or `closed`) |
| `Me` | `user` (`id`, `username`, `full_name`, `email`, `job_title`, `home_company` CompanyRef, `department` DepartmentCodeRef), `roles` list of (`role_code`, `role_name`, `company` CompanyRef or null), `permissions` list of str, `has_group_scope` bool, `accessible_company_ids` list of int |
| `Company` | `id`, `code`, `legal_name`, `short_name`, `country_code`, `country_name`, `functional_currency` Currency, `registration_number`, `registered_address`, `timezone`, `fiscal_year_start_month` int, `current_period` FinancialPeriod or null |
| `CostCentre` | `id`, `code`, `name`, `company_id`, `department` DepartmentRef, `owner` (`id`, `full_name`, `job_title`) or null, `is_active` bool |
| `Department` | `id`, `code`, `name`, `description` str or null, `parent` DepartmentRef or null, `cost_centres` list of (`id`, `code`, `name`, `company_id`) |
| `UserSummary` | `id`, `username`, `full_name`, `email`, `job_title`, `home_company` CompanyRef, `department` DepartmentCodeRef, `roles` list of (`role_code`, `role_name`, `company_code` str or null), `is_active` bool, `last_login_at` datetime or null |
| `Role` | `code`, `name`, `description`, `allows_group_scope` bool, `permissions` list of str, `user_count` int |
| `Health` | `status` `ok` or `error`, `database` `ok` or `unreachable`, `migration_revision` str or null, `seed_version` str or null, `demo_date` str or null, `data_classification` always `synthetic` |

`fiscal_year` is the year the fiscal year starts: the seeded companies run 1 October to 30 September, so FY2026/27 has `fiscal_year` 2026, `period_number` 1 is October 2026 and 12 is September 2027.

`country_name` is mapped in code for GB (United Kingdom), DE (Germany) and AE (United Arab
Emirates); any other country code is echoed back unchanged. `current_period` is the company's `open`
period that contains the demo date, read from `system_settings` key `demo.date`, falling back to env
`NSIMBE_DEMO_DATE` (default 2026-11-16); it is null if none. How period statuses are assigned is
defined in `DEMO_DATA_SPECIFICATION.md` and the seed code, not here.

## 5. Endpoints

Sections 5.1 to 5.12 are the Day 1 endpoints. The Day 2 general-ledger endpoints are in section 8.

In every table below, "audit" means a row in `audit_logs`. Read endpoints write nothing, including
no audit row.

### 5.1 GET /api/v1/health

- Purpose: liveness and data-state report for tooling and the UI.
- Request: none.
- Response 200 `Health`: `status "ok"`, `database "ok"`, the current `alembic_version` revision (null if
  that table cannot be read), `seed.version` and `demo.date` from `system_settings` (null if absent),
  `data_classification "synthetic"`.
- Permission: none. Unauthenticated.
- Errors: 503 `Health` with `status "error"`, `database "unreachable"` and the other fields null, when
  `SELECT 1` fails. See section 7 for a case that returns 500 instead.
- Database effects: reads only: `SELECT 1`, `alembic_version`, two `system_settings` rows.
- Audit: none.

### 5.2 POST /api/v1/auth/login

- Purpose: sign in and set the session cookie.
- Request body `LoginRequest`: `username` str, 1 to 200 characters; `password` str, 1 to 1000
  characters. Both required.
- Response 200 `Me` (same as `GET /auth/me`) and `Set-Cookie: nsimbe_session=...` (section 1).
- Permission: none. Company isolation: not applicable (no company data returned beyond the caller's
  own roles).
- Errors: 401 `invalid_credentials` (identical for unknown username, wrong password and inactive user);
  422 for a missing field or length violation.
- Database effects on success: reads `users`; inserts a `user_sessions` row (`token_hash`,
  `created_at`, `expires_at` = now + TTL); updates `users.last_login_at` to now; inserts an audit row;
  then reads roles, permissions, companies and departments to build `Me`. On failure: inserts an
  audit row only.
- Audit (`entity_type` always `user`):

| Action | Actor and company | `entity_id` | `detail_json` |
|---|---|---|---|
| `auth.login.succeeded` | `actor_user_id` = the user; `company_id` = the user's home company | user id as text | `{"username": "<username>"}` |
| `auth.login.failed`, username exists | `actor_user_id` = that user; `company_id` = their home company | that user id as text | `{"reason": "bad_password" or "inactive_user", "username": "<username>"}` |
| `auth.login.failed`, username unknown | `actor_user_id` NULL; `company_id` NULL | NULL | `{"attempted_length": <int>, "reason": "unknown_user", "username_known": false}` |

The password is never written. For an unknown username the text typed is not stored either, only its
length, so a password typed into the username box cannot reach the log. `inactive_user` is recorded
only when the password was correct; a wrong password for an inactive user is recorded as `bad_password`.
Keys are stored in sorted order.

### 5.3 POST /api/v1/auth/logout

- Purpose: end the current session.
- Request: none (the cookie identifies the session).
- Response: 204, empty body, `Set-Cookie` that expires `nsimbe_session` (Max-Age 0, Path `/`).
- Permission: any valid session.
- Errors: 401 `not_authenticated`.
- Database effects: updates the session's `user_sessions.revoked_at`; inserts an audit row.
- Audit: `auth.logout`, `actor_user_id` = the user, `company_id` = home company, `entity_type` `user`,
  `entity_id` user id as text, `detail_json` `{"username": "<username>"}`.

### 5.4 GET /api/v1/auth/me

- Purpose: the signed-in user's identity, roles, permissions and company scope.
- Request: none.
- Response 200 `Me`. `roles` are the effective, currently valid assignments ordered by role code then
  company code; `company` is null for group scope. `permissions` and `accessible_company_ids` are
  sorted.
- Permission: any valid session.
- Errors: 401 `not_authenticated`.
- Database effects: reads `user_sessions`, `users`, `user_roles`, `roles`, `role_permissions`,
  `permissions`, `companies`, `departments`. No writes, no audit.

### 5.5 GET /api/v1/companies

- Purpose: the legal entities the caller may see.
- Request: none.
- Response 200 `Company[]` ordered by `code`.
- Permission: `companies.read`. Isolation: returns only `accessible_company_ids` (all three for
  group scope). Inactive companies are not filtered out (none exist on Day 1).
- Errors: 401, 403.
- Database effects: reads `companies`, `currencies`, `financial_periods`, `system_settings`. No audit.

### 5.6 GET /api/v1/companies/{company_id}

- Purpose: one company.
- Request: path `company_id` int. A non-integer gives 422.
- Response 200 `Company`.
- Permission: `companies.read`. Isolation: 404 if the company is not accessible or does not exist.
- Errors: 401, 403, 404 `not_found`, 422.
- Database effects: as 5.5, for one company. No audit.

### 5.7 GET /api/v1/companies/{company_id}/cost-centres

- Purpose: a company's cost centres with department and budget holder.
- Request: path `company_id` int.
- Response 200 `CostCentre[]` ordered by `code`, including inactive ones (`is_active` says which).
  `owner` is null where `owner_user_id` is NULL.
- Permission: `org.read`. Isolation: 404 if the company is not accessible or does not exist.
- Errors: 401, 403, 404, 422.
- Database effects: reads `cost_centres`, `departments`, `users` (owner). No audit.

Permission order: the permission check runs before the company check, so a user lacking the permission gets 403 even
for a company they cannot access. A user with the permission and no access gets 404.

### 5.8 GET /api/v1/departments

- Purpose: the department tree (flat list with parent links) with cost centres.
- Request: query `company_id` int, optional.
- Response 200 `Department[]` ordered by `code`. Every department is returned (departments are
  group-level and not company-scoped); each department's `cost_centres` lists only cost centres of
  companies the caller can access, or only those of `company_id` when given. `parent` is null for the
  root.
- Permission: `org.read`. Isolation: with `company_id`, 404 if not accessible; the cost-centre list
  never includes an inaccessible company.
- Errors: 401, 403, 404, 422.
- Database effects: reads `departments`, `cost_centres`. No audit.

### 5.9 GET /api/v1/financial-periods

- Purpose: a company's financial periods.
- Request: query `company_id` int, required (missing gives 422); `fiscal_year` int, optional.
- Response 200 `FinancialPeriod[]` ordered by `start_date`.
- Permission: `periods.read`. Isolation: 404 if the company is not accessible or does not exist.
- Errors: 401, 403, 404, 422.
- Database effects: reads `financial_periods`. No audit.

### 5.10 GET /api/v1/currencies

- Purpose: currencies and their minor-unit precision.
- Request: none.
- Response 200 `Currency[]` ordered by `code`, active currencies only.
- Permission: `currencies.read`. Reference data, not company-scoped: every authenticated user with
  the permission sees the same list.
- Errors: 401, 403.
- Database effects: reads `currencies`. No audit.

### 5.11 GET /api/v1/users

- Purpose: user directory for administration.
- Request: query `company_id` int, optional.
- Response 200 `UserSummary[]` ordered by `username`, inactive users included (`is_active`).
  A user is listed if their home company is in the caller's scope, or they hold a currently valid
  effective assignment in a company in scope. Scope is `accessible_company_ids`, or just `company_id`
  when given. A group-scope caller has every company in scope and therefore sees every user,
  including group-scope users. An entity caller does not see users of other entities, and does not
  see group-scope users unless their home company is in scope.
- Each user's `roles` list shows only effective, currently valid assignments, ordered by role code then
  company; roles held in a company the caller cannot access are omitted. A group-scope assignment
  shows `company_code` null. `last_login_at` is the last successful login.
- Permission: `users.read`. Isolation: 404 when `company_id` is not accessible.
- Errors: 401, 403, 404, 422.
- Database effects: reads `users`, `companies`, `departments`, `user_roles`, `roles`. No audit.

### 5.12 GET /api/v1/roles

- Purpose: role catalogue with permissions, for administration.
- Request: none.
- Response 200 `Role[]` ordered by `code`; `permissions` sorted. `user_count` is the number of distinct
  users the caller can see in `GET /users` who hold the role through a currently valid effective
  assignment whose scope is group or a company the caller can access. It is therefore relative to the
  caller, not a global head-count.
- Permission: `roles.read`. Isolation: roles and permissions are global; only `user_count` is scoped.
- Errors: 401, 403.
- Database effects: reads `roles`, `role_permissions`, `permissions`, `user_roles`, `users`. No audit.

## 6. Endpoint summary

| Method and path | Permission | Writes | Audit action |
|---|---|---|---|
| GET /health | none | none | none |
| POST /auth/login | none | `user_sessions`, `users.last_login_at`, `audit_logs` | `auth.login.succeeded`, `auth.login.failed` |
| POST /auth/logout | valid session | `user_sessions.revoked_at`, `audit_logs` | `auth.logout` |
| GET /auth/me | valid session | none | none |
| GET /companies | `companies.read` | none | none |
| GET /companies/{company_id} | `companies.read` | none | none |
| GET /companies/{company_id}/cost-centres | `org.read` | none | none |
| GET /departments | `org.read` | none | none |
| GET /financial-periods | `periods.read` | none | none |
| GET /currencies | `currencies.read` | none | none |
| GET /users | `users.read` | none | none |
| GET /roles | `roles.read` | none | none |
| GET /accounts | `gl.accounts.read` (any role) | none | none |
| GET /projects | `projects.read` (any role), company accessible | none | none |
| GET /journals | `gl.journals.read` in the company | none | none |
| GET /journals/{id} | `gl.journals.read` in the company | none | none |
| POST /journals | `gl.journals.prepare` in the company | `journal_headers`, `journal_lines`, `audit_logs` | `journal.created` |
| PUT /journals/{id} | `gl.journals.prepare` in the company, preparer only | `journal_headers`, `journal_lines`, `audit_logs` | `journal.updated` |
| POST /journals/{id}/submit | `gl.journals.prepare` in the company, preparer only | `journal_sequences`, `journal_headers`, `audit_logs` | `journal.submitted` or `journal.rejected` |
| POST /journals/{id}/approve | `gl.journals.approve` in the company, not the preparer | `journal_headers`, `audit_logs` | `journal.approved` or `journal.rejected` |
| POST /journals/{id}/reject | `gl.journals.approve` in the company, not the preparer | `journal_headers`, `audit_logs` | `journal.rejected` |
| POST /journals/{id}/post | `gl.journals.post` in the company | `ledger_entries`, `journal_headers`, `audit_logs` | `journal.posted` |
| POST /journals/{id}/reverse | `gl.journals.prepare` in the company | `journal_sequences`, `journal_headers`, `journal_lines`, `audit_logs` | `journal.reversal_created` |
| GET /ledger | `gl.ledger.read` in the company | none | none |
| GET /trial-balance | `gl.ledger.read` in the company | none | none |

## 7. Known limitations and open issues

- `/docs`, `/redoc` and `/openapi.json` are FastAPI's defaults: served at the application root (not
  under `/api/v1`) and unauthenticated. Acceptable for local development on synthetic data; they should
  be disabled or protected before any shared deployment.
- No rate limiting, no account lockout, no password reset, no MFA or SSO.
- No CORS configuration: in development the Vite server proxies `/api`, so the browser sees one origin.
- No idle timeout. Expired and revoked `user_sessions` rows are never purged.
- No CSRF token. The cookie is `SameSite=Lax`, which stops a cross-site POST from carrying it in
  current browsers. Day 2 adds state-changing endpoints (journals, section 8) that are protected only
  by that attribute and the session; there is no token and no `Origin` check. Any further write
  endpoint needs a deliberate CSRF decision.
- `GET /health` is unauthenticated and discloses the migration revision, seed version and demo date.
- `GET /health` returns 503 only when `SELECT 1` fails. If the database file exists but has not been
  migrated (no `system_settings` table), the endpoint raises and returns a plain 500 instead of the
  documented 503 `Health` body (observed by calling it against an empty SQLite file). The fix belongs in
  `backend/app/api/health.py`.
- Role validity is judged on the real UTC date while period statuses follow the configurable demo
  date, so changing the demo date does not move role validity.
- Lists are unpaginated, have a fixed sort order and no search or filtering beyond the parameters
  above.
- Read-only reference data: there are no endpoints to create or change users, roles, departments,
  cost centres, periods, accounts or projects; those records come from the seed.
- Day 2 journal limits: manual journals only, in the company's functional currency (422
  `foreign_currency_not_supported` otherwise); counterparty codes are free text with no reference
  check until Day 3; one approver, no approval matrix; lists are not paginated; the trial balance has
  no year-end roll-forward. `GET /projects` checks company access but not a per-company
  `projects.read`. The journals list shows every journal of the company, other users' drafts
  included, to anyone with `gl.journals.read`. The permission list in `/auth/me` is the union
  across companies, so a client cannot tell from it in which company a permission applies (the
  `allowed_actions` of a journal does).

## 8. Day 2 general ledger endpoints

Thirteen endpoints, all under `/api/v1`, all requiring the session cookie. Six are reads (accounts,
projects, journals list, one journal, ledger, trial balance). Seven write: create, update, submit,
approve, reject, post and reverse change `journal_headers`, `journal_lines`, `journal_sequences`,
`ledger_entries` and `audit_logs` (summary table in section 6). The accounting rules live in
`backend/app/engines/ledger/`; the API layer (`backend/app/api/gl.py`, `backend/app/services/gl.py`)
checks permissions per company, maps the engine's results onto the schemas below and decides the
transaction: it commits a successful action and a recorded rejection, and rolls back every other
error. The OpenAPI file has the same paths and schemas; this section adds the behaviour it cannot
carry.

### 8.1 Conventions shared by every Day 2 endpoint

**Order of checks.** The first failing check decides the response:

1. No valid session: 401 `not_authenticated`. This happens before request validation: an
   unauthenticated request with a malformed body gets 401, not 422.
2. The caller holds the endpoint's permission through no valid role assignment anywhere: 403
   `forbidden`.
3. Request validation (types, bounds, patterns): 422 with FastAPI's list body (section 2).
4. Company and record checks (this is the per-company rule, below): unknown journal, or a journal or
   company the caller cannot access: 404 `not_found`; permission not held in that company: 403
   `forbidden`.
5. The engine's rules: 409 for a wrong status, 403 `segregation_of_duties` or `forbidden`, 422 for
   structural errors, or a recorded rejection (422 `journal_rejected`).

**Per-company permission rule.** On Day 2 the write and journal/ledger read permissions are judged in
the company of the record, not as a union across companies (this replaces the Day 1 statement in
section 3 for these permissions). The caller holds a permission in company X if a currently valid
role assignment grants it and either that assignment is for company X, or it is a group-scope
assignment (company NULL, only effective for roles with `allows_group_scope`), which grants its
permissions in every company. If the caller cannot access company X at all, the answer is 404
`not_found`, identical to a company that does not exist; if they can access it but lack the
permission there, 403 `forbidden`. Example: a Financial Controller assigned only in MCUK, trying to
approve a MIEG journal, gets 404; a user who holds `gl.journals.read` in MCUK and
`gl.journals.prepare` only in MIEG gets 403 when preparing in MCUK. `GET /accounts` and
`GET /projects` are the exceptions: `gl.accounts.read` and `projects.read` are checked only as "held
somewhere" (the chart is group-wide; projects need only company access, see 8.4 and 8.5).

**Permission catalogue (Day 2, seeded in `backend/app/demo_data/gl_access.py`).**

| Permission | Granted to roles |
|---|---|
| `gl.accounts.read` | `GROUP_FD`, `FD`, `FC`, `FM`, `AP_OFFICER`, `AR_OFFICER`, `TREASURY_ANALYST`, `PROJECT_ACCOUNTANT`, `HR_PAYROLL`, `AUDITOR` |
| `projects.read` | the roles above plus `PROJECT_MANAGER` |
| `gl.journals.read` | `GROUP_FD`, `FD`, `FC`, `FM`, `TREASURY_ANALYST`, `PROJECT_ACCOUNTANT`, `AUDITOR` |
| `gl.ledger.read` (ledger and trial balance) | same as `gl.journals.read` |
| `gl.journals.prepare` (create, edit, submit, request reversal) | `FC`, `FM`, `PROJECT_ACCOUNTANT` |
| `gl.journals.approve` (approve, reject) | `GROUP_FD`, `FD`, `FC` |
| `gl.journals.post` | `GROUP_FD`, `FD`, `FC`, `FM` |

`SYS_ADMIN` and `EMPLOYEE` hold none of these; `AUDITOR` is read-only. A group-scope assignment
counts only for a role with `allows_group_scope` (`GROUP_FD`, `AUDITOR`, `TREASURY_ANALYST`,
`SYS_ADMIN`): a group-scope `GROUP_FD` may approve and post in every company, and a group-scope
`AUDITOR` or `TREASURY_ANALYST` reads in every company. In the demonstration data (MCUK): `hannah.doyle` (Project Accountant) prepares,
`richard.ashworth` (Financial Controller) prepares, approves and posts, `james.holloway` (Finance
Manager) prepares and posts. Because the Financial Controller holds both prepare and approve, the
segregation-of-duties rule below is what stops them approving their own journal.

**Workflow and statuses.** `draft` (editable, no number) to `pending_approval` (UI "Awaiting
approval", numbered) to `approved` to `posted`; or to `rejected` (terminal) from draft (validation
at submit), from pending_approval (validation at approve, or an approver's reject). A posted journal
is corrected by a reversal journal that runs through the same flow. Posted and rejected journals, their
lines and the ledger entries cannot be changed or deleted, by the application or by the database
(triggers, `DATABASE_DESIGN.md` 2.12). A posted journal that has been reversed stays `posted`;
`reversed_by` on the response says so.

**Allowed actions.** The `Journal` response carries `allowed_actions`, computed on the server for the
caller from status, per-company permission and segregation of duties:

| Status | Caller | `allowed_actions` |
|---|---|---|
| `draft` | holds `gl.journals.prepare` in the company and is the preparer | `edit`, `submit` |
| `pending_approval` | holds `gl.journals.approve` in the company and is not the preparer | `approve`, `reject` |
| `approved` | holds `gl.journals.post` in the company (the preparer and approver may post) | `post` |
| `posted` | holds `gl.journals.prepare`, the journal is not itself a reversal and has no live reversal | `reverse` |
| anything else | | empty |

The UI shows only these actions. Calling an action that is not allowed returns the errors listed
under each endpoint; the list is a convenience, never the control.

**Money and rates.** Every amount is an integer `*_minor` (pence for GBP) with a currency code.
`exchange_rate` is text with four decimal places. On Day 2 every journal is in the company's
functional currency at rate `1.0000`, with `functional_amount_minor` equal to
`transaction_amount_minor`. Totals and balances are integers; a balance's sign is explicit in the field
name or documented as "signed, debit positive".

**Numbers.** `journal_number` is `MJ-{UK|EU|ME}-YYYY-MM-NNNN` for MCUK, MIEG and MPME, from the GL
date's calendar month, gapless per company and month. It is NULL while a journal is a draft, and
`display_number` is then `Draft D-{id}`. The number is assigned the first time a journal is
submitted, including a submission that is rejected, so a rejected journal keeps its number. A
reversal is numbered when it is created.

**Common errors.** Each endpoint below lists its own; these are shared.

| Status | `code` | When |
|---|---|---|
| 401 | `not_authenticated` | no live session |
| 403 | `forbidden` | permission not held (anywhere, or in the record's company) |
| 404 | `not_found` | the journal, company or account code does not exist, or the company is not accessible to the caller |
| 409 | `invalid_status` | the action needs another status. `detail` carries `status` (the journal's current status); message "The journal is {status}; this action needs {allowed}." |
| 403 | `segregation_of_duties` | the caller prepared the journal and tries to approve or reject it |
| 422 | `journal_rejected` | validation failed; see 8.2 |
| 422 | list body | request-schema violation (section 2) |

### 8.2 The 422 `journal_rejected` body

Raised by submit and approve when `validate_journal()` fails, and by reverse when the reversal would
be invalid. HTTP 422 with:

```json
{
  "detail": {
    "code": "journal_rejected",
    "message": "Journal rejected: Debits 100,000.00 do not equal credits 99,999.00: difference 1.00 (debits exceed credits).",
    "reasons": [
      {"code": "unbalanced",
       "message": "Debits 100,000.00 do not equal credits 99,999.00: difference 1.00 (debits exceed credits)."}
    ],
    "imbalance_minor": 100,
    "journal": { "...": "the full Journal, now status rejected" }
  }
}
```

- `message` is `Journal rejected: ` plus the first reason's message, plus ` (and N more)` when there
  are further reasons.
- `reasons` lists every failure found, in the order the engine checks: the journal-level checks
  (`too_few_lines` or `missing_debit_or_credit`, `unbalanced`, `currency_unbalanced`), then each
  line's (`zero_amount`, `conversion_mismatch`, `account_inactive`, `counterparty_required`,
  `counterparty_type_mismatch`, `dimension_wrong_company`), then the period
  (`period_not_found`, `period_closed`, `period_future`). Each is `{code, message}`.
- `imbalance_minor` is total debits minus total credits in functional minor units: positive when
  debits exceed credits, negative when credits exceed debits, 0 when equal. The example is the bar's
  rejection case: 10000000 debit against 9999900 credit gives `100`.
- `journal` is the recorded rejected journal for submit and approve. **The journal is saved** with
  status `rejected`, `rejection_source` `validation`, the reasons, its number (for a first submission) and
  an audit row, and the response is still 422. For reverse, `journal` is `null`: nothing is saved
  and no number is consumed.
- No ledger entry is ever created by a rejection.

Reason codes and what they mean:

| Code | Meaning |
|---|---|
| `too_few_lines` | fewer than two lines |
| `missing_debit_or_credit` | two or more lines but no debit or no credit |
| `unbalanced` | functional debits differ from credits; message states both totals and the difference |
| `currency_unbalanced` | one foreign currency throughout, transaction debits differ from credits (not reachable on Day 2) |
| `conversion_mismatch` | functional amount is not HALF_UP(transaction amount x rate), or a functional-currency line's rate is not `1.0000` |
| `zero_amount` | a line's functional amount is not greater than zero |
| `account_inactive` | the account is inactive (or missing) |
| `counterparty_required` | a line on control account 1100 or 2100 has no counterparty type and code |
| `counterparty_type_mismatch` | counterparty type differs from the account's control type (1100 customer, 2100 supplier) |
| `dimension_wrong_company` | a project or cost centre belongs to another company |
| `period_not_found` | no financial period of the company contains the GL date |
| `period_closed` | the period containing the GL date is `closed` |
| `period_future` | the period is `future` (not open yet) |

### 8.3 Shared Day 2 schemas

| Schema | Fields |
|---|---|
| `Account` | `id`, `code` str (4 digits), `name`, `account_type` (`asset`, `liability`, `equity`, `income`, `cost_of_sales`, `expense`, `finance`), `normal_side` (`Dr`, `Cr`, `either`), `is_contra` bool, `control_type` (`customer`, `supplier`) or null, `description` or null, `is_active` bool |
| `ProjectRef` | `id`, `code`, `name`, `company_id`, `location`, `project_type`, `currency_code` or null (multi-currency), `status` |
| `UserRef` | `id`, `full_name`, `job_title` |
| `DimensionRef` | `id`, `code`, `name` |
| `JournalPeriod` | `id`, `name`, `fiscal_year`, `period_number`, `status` (`future`, `open`, `closed`) |
| `RejectionReason` | `code`, `message` |
| `JournalSummary` | `id`, `journal_number` or null, `display_number` (`MJ-...` or `Draft D-{id}`), `company_id`, `source` (`manual`), `journal_type` (`standard`, `accrual`, `prepayment`, `reclassification`, `correction`, `reversal`), `gl_date`, `period` JournalPeriod, `description`, `reference` or null, `currency_code`, `status` (`draft`, `pending_approval`, `approved`, `posted`, `rejected`), `total_debit_minor`, `total_credit_minor`, `prepared_by` UserRef, `approved_by` UserRef or null, `posted_by` UserRef or null, `reverses` (`id`, `journal_number`) or null, `reversed_by` (`id`, `journal_number`, `status`) or null |
| `JournalLine` | `id`, `line_number` (from 1), `account` DimensionRef, `side` (`Dr`, `Cr`), `currency_code`, `transaction_amount_minor`, `exchange_rate` str (`"1.0000"`), `functional_amount_minor`, `description` or null, `project` DimensionRef or null, `cost_centre` DimensionRef or null, `counterparty_type` (`customer`, `supplier`) or null, `counterparty_code` or null, `reference` or null |
| `Journal` | `JournalSummary` plus `imbalance_minor` (total debits minus total credits), `prepared_at`, `submitted_at`, `approved_at`, `posted_at`, `rejected_at` (each datetime or null), `rejected_by` UserRef or null (null for a validation rejection), `rejection_source` (`validation`, `approver`) or null, `rejection_reasons` RejectionReason[] (empty unless rejected), `reversal_reason` or null, `lines` JournalLine[] (by line number), `allowed_actions` (`edit`, `submit`, `approve`, `reject`, `post`, `reverse`)[] |
| `JournalInput` | `company_id` int, `journal_type` (`standard`, `accrual`, `prepayment`, `reclassification`, `correction`; not `reversal`), `gl_date`, `description`, `reference` optional, `lines` JournalLineInput[] |
| `JournalLineInput` | `account_code`, `side`, `amount_minor`, `currency_code` optional, `description` optional, `project_code` optional, `cost_centre_code` optional, `counterparty_type` optional, `counterparty_code` optional, `reference` optional |
| `RejectInput` | `reason` str |
| `ReverseInput` | `gl_date`, `reason` str |
| `LedgerEntry` | `id`, `gl_date`, `journal_id`, `journal_number` or null, `line_number`, `description` or null, `project_code` or null, `counterparty_code` or null, `reference` or null, `debit_minor`, `credit_minor`, `running_balance_minor` (signed, debit positive) |
| `AccountLedger` | `company_id`, `currency_code`, `account` Account, `date_from` or null, `date_to` or null, `opening_balance_minor` (signed), `entries` LedgerEntry[], `total_debit_minor`, `total_credit_minor` (of the entries shown), `closing_balance_minor` (signed) |
| `TrialBalanceRow` | `account_id`, `code`, `name`, `account_type`, `debit_minor`, `credit_minor` |
| `TrialBalance` | `company_id`, `currency_code`, `as_at`, `rows` TrialBalanceRow[], `total_debit_minor`, `total_credit_minor`, `is_balanced` bool |

Request bounds, enforced by the schema (a violation is a 422 list body):

| Field | Rule |
|---|---|
| `company_id` (body and query), `{journal_id}` (path) | integer from 1 to 2147483647; in the body it must be a true integer (a string, float or boolean is refused) |
| `journal_type` | one of the five input types; `reversal` is refused |
| `gl_date`, `date_from`, `date_to`, `as_at`, reverse `gl_date` | ISO date from 2000-01-01 to 2100-12-31 |
| `description` | 1 to 500 characters (a whitespace-only description passes the schema and is refused by the engine as `invalid_description`) |
| `reference` (header, line) | at most 50 characters |
| `lines` | 1 to 200 items |
| `account_code` | exactly four digits |
| `side` | `Dr` or `Cr` |
| `amount_minor` | strict integer from 1 to 10000000000000 (10^13); floats such as `100.5`, booleans and strings are refused |
| `currency_code` | three upper-case letters; if present and not the company's functional currency the engine refuses (422 `foreign_currency_not_supported`) |
| line `description` | at most 200 characters |
| `project_code` | at most 20 characters |
| `cost_centre_code` | at most 30 characters |
| `counterparty_type` | `customer` or `supplier` |
| `counterparty_code` | at most 30 characters |
| `reason` (reject, reverse) | 3 to 500 characters (after trimming the engine requires 3 to 500 again: 422 `invalid_reason`) |
| `account_code` (ledger query) | exactly four digits |
| `fiscal_year` | integer from 2000 to 2100 |
| `status` | one of the five statuses |

Unknown extra fields in a body are ignored.

### 8.4 GET /api/v1/accounts

- **Method:** GET.
- **Purpose:** the group-wide chart of accounts.
- **Request schema:** query `include_inactive` bool, default false.
- **Response schema:** 200 `Account[]` ordered by `code`; inactive accounts only with `include_inactive=true`. The seed holds 33 accounts, all active.
- **Validation:** `include_inactive` must be a boolean (a non-boolean gives 422).
- **Permissions:** `gl.accounts.read`, held through any valid assignment. Not company-scoped: the chart is the same for every entity.
- **Error handling:** 401 `not_authenticated`; 403 `forbidden`; 422 for a bad query value.
- **Database effects:** reads `chart_of_accounts`. No writes.
- **Audit effects:** none.

### 8.5 GET /api/v1/projects

- **Method:** GET.
- **Purpose:** the projects of one company, for the project dimension on journal lines.
- **Request schema:** query `company_id` int, required.
- **Response schema:** 200 `ProjectRef[]` ordered by `code`.
- **Validation:** `company_id` 1 to 2147483647; missing or out of range gives 422.
- **Permissions:** `projects.read`, held through any valid assignment, and the company must be accessible to the caller. The permission is not judged per company on this endpoint.
- **Error handling:** 401; 403 `forbidden` (no `projects.read` anywhere); 404 `not_found` (company not accessible or not existing); 422.
- **Database effects:** reads `projects`. No writes.
- **Audit effects:** none.

### 8.6 GET /api/v1/journals

- **Method:** GET.
- **Purpose:** the journals of one company, for the journals list.
- **Request schema:** query `company_id` int, required; `status` optional (`draft`, `pending_approval`, `approved`, `posted`, `rejected`); `fiscal_year` int optional (the year the fiscal year starts, as in `FinancialPeriod`; the period of the journal's GL date decides).
- **Response schema:** 200 `JournalSummary[]`, newest GL date first, then newest id first. All statuses, including other users' drafts, are listed to anyone who may read journals in the company. Not paginated.
- **Validation:** as the bounds table: `company_id` 1 to 2147483647; `status` an exact status value; `fiscal_year` 2000 to 2100.
- **Permissions:** `gl.journals.read` in the company (per-company rule).
- **Error handling:** 401; 403 `forbidden` (permission not held, anywhere or in that company); 404 `not_found` (company not accessible or not existing); 422.
- **Database effects:** reads `journal_headers`, `financial_periods`, `users`. No writes.
- **Audit effects:** none.

### 8.7 GET /api/v1/journals/{journal_id}

- **Method:** GET.
- **Purpose:** one journal with its lines, rejection reasons and the actions the caller may take.
- **Request schema:** path `journal_id` int.
- **Response schema:** 200 `Journal`.
- **Validation:** `journal_id` 1 to 2147483647 (422 otherwise).
- **Permissions:** `gl.journals.read` in the journal's company.
- **Error handling:** 401; 403 `forbidden`; 404 `not_found` (no such journal, or its company is not accessible to the caller); 422.
- **Database effects:** reads `journal_headers`, `journal_lines`, `chart_of_accounts`, `projects`, `cost_centres`, `financial_periods`, `users`. No writes.
- **Audit effects:** none.

### 8.8 POST /api/v1/journals

- **Method:** POST. Status 201 on success.
- **Purpose:** create a draft manual journal. A draft may be unbalanced: balance is judged at submit.
- **Request schema:** `JournalInput` (section 8.3). Example, the bar's journal:

```json
{"company_id": 1, "journal_type": "accrual", "gl_date": "2026-11-10",
 "description": "Accrue structural steel delivered to Birmingham Transport Hub under GRN-UK-2026-0877; supplier invoice not yet received",
 "lines": [
   {"account_code": "5100", "side": "Dr", "amount_minor": 10000000, "currency_code": "GBP",
    "project_code": "BTH", "reference": "GRN-UK-2026-0877"},
   {"account_code": "2160", "side": "Cr", "amount_minor": 10000000, "currency_code": "GBP",
    "reference": "GRN-UK-2026-0877"}]}
```

- **Response schema:** 201 `Journal`: status `draft`, `journal_number` null, `display_number` `Draft D-{id}`, `prepared_by` the caller, line numbers 1..n in the order sent, rate `"1.0000"`, functional amount equal to the transaction amount, header totals the sums of the Dr and Cr lines, `allowed_actions` `["edit", "submit"]`.
- **Validation:** the schema bounds (8.3), then the engine's structural checks, which stop at the first error and save nothing:

| Status | `code` | When |
|---|---|---|
| 422 | `invalid_description` | description is empty after trimming |
| 422 | `period_not_found` | no financial period of the company contains `gl_date` (a draft in a closed or future period is allowed and is rejected at submit) |
| 422 | `foreign_currency_not_supported` | a line's `currency_code` is not the company's functional currency; `detail.line` is the line number |
| 422 | `unknown_account` | `account_code` is not in the chart; `detail.line` |
| 422 | `unknown_project` | `project_code` does not exist; `detail.line` |
| 422 | `unknown_cost_centre` | `cost_centre_code` does not exist; `detail.line` |
| 422 | `dimension_wrong_company` | the project or cost centre belongs to another company; `detail.line` |

  The engine also guards `invalid_journal_type`, `invalid_reference`, `invalid_lines`, `invalid_side`, `invalid_amount`, `invalid_counterparty_type` and `invalid_text` (all 422, envelope body); the request schema catches those cases first, so the API does not normally return them.
- **Permissions:** `gl.journals.prepare` in `company_id` (per-company rule). The caller becomes the preparer.
- **Error handling:** 401; 403 `forbidden`; 404 `not_found` (company not accessible or not existing); 422 as above (list body for schema violations, envelope for engine checks).
- **Database effects:** one transaction. Reads `companies`, `financial_periods`, `chart_of_accounts`, `projects`, `cost_centres`. Inserts one `journal_headers` row (`status` `draft`, `source` `manual`, `currency_code` the company's functional currency, `period_id` the period of the GL date, `prepared_at` now, totals) and one `journal_lines` row per line, then one `audit_logs` row. A refused request writes nothing.
- **Audit effects:** `journal.created`: `actor_user_id` the caller, `company_id` the journal's company, `entity_type` `journal`, `entity_id` the journal id as text, `detail_json` `{"journal_number": null, "line_count": n, "total_credit_minor": ..., "total_debit_minor": ...}` (keys sorted).

### 8.9 PUT /api/v1/journals/{journal_id}

- **Method:** PUT.
- **Purpose:** replace the header fields and all lines of a draft.
- **Request schema:** `JournalInput`; `company_id` must equal the journal's company.
- **Response schema:** 200 `Journal` (still a draft). The old lines are deleted and the new lines inserted, so line ids change.
- **Validation:** as POST /journals, plus: the journal must be a draft, the caller must be its preparer, and the company cannot change.
- **Permissions:** `gl.journals.prepare` in the journal's company, and the caller must be the preparer.
- **Error handling:** 401; 403 `forbidden` (no permission in the company, or the caller is not the preparer: message "Only the preparer can edit a draft."); 404 `not_found` (no such journal or company not accessible); 409 `invalid_status` (not a draft; checked before the preparer rule); 422 `company_mismatch` ("A journal cannot move to another company.") and every structural error of POST /journals; 422 list body for schema violations.
- **Database effects:** updates the `journal_headers` row (`journal_type`, `gl_date`, `period_id`, `description`, `reference`, totals, `updated_at`), deletes the old `journal_lines` rows and inserts the new ones, inserts one `audit_logs` row. Allowed by the triggers only because the journal is a draft.
- **Audit effects:** `journal.updated`, `detail_json` `{"journal_number": null, "line_count": n, "total_credit_minor", "total_debit_minor"}`.

### 8.10 POST /api/v1/journals/{journal_id}/submit

- **Method:** POST (no body).
- **Purpose:** validate a draft and send it for approval. This is where the accounting rules are applied.
- **Request schema:** none.
- **Response schema:** 200 `Journal` with status `pending_approval`, a `journal_number`, `submitted_at`, totals set; `allowed_actions` for the caller is empty (the preparer cannot approve). If validation fails, 422 `journal_rejected` (8.2) with the journal saved as `rejected`.
- **Validation:** `validate_journal()` over the saved lines and the period: balance, at least two lines with a debit and a credit, per-currency balance, conversion check, zero amounts, active accounts, counterparties on control accounts, dimensions of the journal's company, and the period rule (GL date in an `open` period; the period's status is re-read at this moment).
- **Permissions:** `gl.journals.prepare` in the journal's company, and the caller must be the preparer.
- **Error handling:** 401; 403 `forbidden`; 404 `not_found`; 409 `invalid_status` (not a draft, including a journal already rejected); 422 `journal_rejected` (the journal is saved as rejected: this is the one error that persists a change).
- **Database effects:** one transaction. Reads the lines, accounts, projects, cost centres and the period. Updates `journal_sequences` (inserts the row for the company, `MJ`, year and month if it does not exist, otherwise increments `last_number`), sets `journal_headers.journal_number`, `submitted_at` and the totals. Valid: `status` to `pending_approval`. Invalid: `status` to `rejected`, `rejection_source` `validation`, `rejection_reasons_json`, `rejected_at` now, `rejected_by_user_id` NULL. Inserts one `audit_logs` row. No `ledger_entries`.
- **Audit effects:** valid: `journal.submitted` with `detail_json` `{"journal_number", "total_debit_minor", "total_credit_minor"}`. Invalid: `journal.rejected` with `detail_json` `{"imbalance_minor", "journal_number", "reasons": [{code, message}], "source": "validation", "total_credit_minor", "total_debit_minor"}`; `actor_user_id` is the submitter.

### 8.11 POST /api/v1/journals/{journal_id}/approve

- **Method:** POST (no body).
- **Purpose:** approve a journal awaiting approval. The approver must be a different user from the preparer.
- **Request schema:** none.
- **Response schema:** 200 `Journal` with status `approved`, `approved_by` and `approved_at` set; or 422 `journal_rejected` if the journal fails validation again, in which case it is saved as `rejected` (`rejection_source` `validation`).
- **Validation:** status must be `pending_approval`; the caller must not be the preparer; the journal is re-validated with the period status read now (a period closed since submission rejects it: reason `period_closed`).
- **Permissions:** `gl.journals.approve` in the journal's company.
- **Error handling:** 401; 403 `forbidden` (no approve permission in the company); 403 `segregation_of_duties` ("The approver must be a different user from the preparer."); 404 `not_found`; 409 `invalid_status` (not `pending_approval`; checked before the segregation rule); 422 `journal_rejected`.
- **Database effects:** reads as submit. Success: updates `journal_headers` (`status` `approved`, `approved_by_user_id`, `approved_at`), inserts an `audit_logs` row. The database independently refuses an approver equal to the preparer (CHECK `ck_journal_headers_approver_not_preparer`). Validation failure: updates the header to `rejected` with the reasons and inserts an `audit_logs` row (committed).
- **Audit effects:** `journal.approved` (`detail_json` journal number and totals), or `journal.rejected` with `source` `validation`, `reasons` and `imbalance_minor`; `actor_user_id` the approver.

### 8.12 POST /api/v1/journals/{journal_id}/reject

- **Method:** POST.
- **Purpose:** an approver rejects a journal awaiting approval, with a reason. The journal becomes terminal.
- **Request schema:** `RejectInput` `{"reason": "<3 to 500 characters>"}`.
- **Response schema:** 200 `Journal` with status `rejected`, `rejection_source` `approver`, `rejected_by` the caller, `rejected_at`, `rejection_reasons` `[{"code": "approver_rejected", "message": "<reason>"}]`.
- **Validation:** `reason` 3 to 500 characters in the schema; the engine trims it and requires 3 to 500 again (a blank or 2-character trimmed reason gives 422 `invalid_reason`, "A rejection reason of 3 to 500 characters is required.").
- **Permissions:** `gl.journals.approve` in the journal's company; the caller must not be the preparer.
- **Error handling:** 401; 403 `forbidden`; 403 `segregation_of_duties`; 404 `not_found`; 409 `invalid_status` (not `pending_approval`); 422 `invalid_reason`; 422 list body (missing body, reason outside 3 to 500).
- **Database effects:** updates `journal_headers` (`status` `rejected`, `rejection_source` `approver`, `rejection_reasons_json`, `rejected_by_user_id`, `rejected_at`); inserts an `audit_logs` row. The journal keeps its number. Lines and ledger are untouched.
- **Audit effects:** `journal.rejected`, `detail_json` `{"journal_number", "reasons": [{code, message}], "source": "approver", "total_credit_minor", "total_debit_minor"}`; `actor_user_id` the approver.

### 8.13 POST /api/v1/journals/{journal_id}/post

- **Method:** POST (no body).
- **Purpose:** post an approved journal to the general ledger.
- **Request schema:** none.
- **Response schema:** 200 `Journal` with status `posted`, `posted_by` and `posted_at` set.
- **Validation:** status must be `approved`; the period of the GL date must still be `open` (read now). The approver and preparer are not restricted here: any holder of the post permission may post, including the preparer, because the approval is the control.
- **Permissions:** `gl.journals.post` in the journal's company.
- **Error handling:** 401; 403 `forbidden`; 404 `not_found`; 409 `invalid_status` (not `approved`); 409 `period_not_open` ("Period {name} is {status}; the journal cannot be posted.", with `detail.period_status`): nothing changes and the journal stays `approved`.
- **Database effects:** one transaction. Inserts one `ledger_entries` row per journal line (`debit_minor` or `credit_minor` the line's functional amount, the other 0; transaction currency and amount, dimensions and reference copied; `posted_at` the same instant for all), updates the header (`status` `posted`, `posted_by_user_id`, `posted_at`), inserts an `audit_logs` row. Either all of it commits or none: a failure leaves no entries. After this the triggers freeze the header, its lines and the entries.
- **Audit effects:** `journal.posted`, `detail_json` journal number and totals; `actor_user_id` the poster.

### 8.14 POST /api/v1/journals/{journal_id}/reverse

- **Method:** POST. Status 201 on success.
- **Purpose:** request the reversal of a posted journal. A posted journal is never edited; the reversal is a new journal with every line's side swapped, the same amounts, accounts and dimensions, which then goes through approval and posting like any other.
- **Request schema:** `ReverseInput` `{"gl_date": "YYYY-MM-DD", "reason": "<3 to 500 characters>"}`. The reversal's GL date may differ from the original's.
- **Response schema:** 201 `Journal`: type `reversal`, status `pending_approval`, numbered, `reverses` the original (`id`, `journal_number`), `reversal_reason`, `description` "Reversal of {original number}: {original description}" (cut to 500 characters), `reference` the original's journal number, `prepared_by` the caller. The original gains `reversed_by` and stays `posted`.
- **Validation:** original status `posted`; the original must not itself be a reversal; no live reversal may exist (a reversal that is not `rejected`); `reason` 3 to 500 characters after trimming; a financial period must exist for `gl_date`; the reversal is then validated like a submission (so a closed or future period rejects it). The caller need not be the original's preparer.
- **Permissions:** `gl.journals.prepare` in the journal's company.
- **Error handling:** 401; 403 `forbidden`; 404 `not_found`; 409 `invalid_status` (original not posted); 409 `cannot_reverse_reversal`; 409 `already_reversed` (message names the existing reversal; `detail.reversed_by_id`); 422 `invalid_reason`; 422 `period_not_found`; 422 `journal_rejected` with `journal` null (the reversal would be invalid, for example the period is closed or future); 422 list body. In every error case nothing is saved and no number is consumed.
- **Database effects:** inserts a `journal_headers` row (`journal_type` `reversal`, `reverses_journal_id`, `reversal_reason`, the original's totals and currency, `status` `pending_approval`, number from `journal_sequences` for the reversal's GL month, `submitted_at`), one `journal_lines` row per original line with `side` swapped, and an `audit_logs` row. The partial unique index on `reverses_journal_id` is the database's guard for one live reversal per journal. The original row is not touched.
- **Audit effects:** `journal.reversal_created`, `entity_id` the reversal's id, `detail_json` `{"journal_number" (the reversal's), "reason", "reverses_journal_id", "reverses_journal_number", "total_credit_minor", "total_debit_minor"}`; `actor_user_id` the caller.

### 8.15 GET /api/v1/ledger

- **Method:** GET.
- **Purpose:** the account ledger: posted entries of one account in one company with opening, running and closing balances.
- **Request schema:** query `company_id` int, `account_code` four-digit str (both required); `date_from`, `date_to` optional dates (inclusive).
- **Response schema:** 200 `AccountLedger`. `opening_balance_minor` is the signed sum (debits minus credits) of the account's entries before `date_from` (0 when `date_from` is absent); `entries` are the posted entries in the range ordered by GL date then id, each with the running balance after it; `total_debit_minor` and `total_credit_minor` sum the entries shown; `closing_balance_minor` is the last running balance (the opening balance when there are no entries). Positive means debit. Only `ledger_entries` are read, so drafts, pending, approved and rejected journals never appear. Inactive accounts can be queried.
- **Validation:** `account_code` exactly four digits (422 otherwise); dates within 2000-01-01 and 2100-12-31; `date_from` after `date_to` gives 422 `invalid_date_range` ("date_from must not be after date_to.", envelope body).
- **Permissions:** `gl.ledger.read` in the company.
- **Error handling:** 401; 403 `forbidden`; 404 `not_found` (company not accessible or not existing, or a four-digit account code that is not in the chart); 422 list body; 422 `invalid_date_range`.
- **Database effects:** reads `ledger_entries`, `journal_headers`, `journal_lines`, `projects`, `chart_of_accounts`, `companies`. No writes.
- **Audit effects:** none.

### 8.16 GET /api/v1/trial-balance

- **Method:** GET.
- **Purpose:** the trial balance of one company as at a date, from posted ledger entries only.
- **Request schema:** query `company_id` int (required); `as_at` optional date, default the demo date (`system_settings` `demo.date`, else `NSIMBE_DEMO_DATE`, default 2026-11-16); `include_zero` bool, default false.
- **Response schema:** 200 `TrialBalance`. `rows` have one row per account with a non-zero net balance (every account when `include_zero=true`), ordered by code. The balance is cumulative from the first entry to `as_at` (Day 2 has no year-end roll-forward). A row's net balance (debits minus credits) goes in `debit_minor` when positive, in `credit_minor` when negative (the other is 0). `total_debit_minor` and `total_credit_minor` sum the rows; `is_balanced` is true when they are equal. With no entries, `rows` is empty and the totals are 0. For the bar's journal as at 2026-11-10: rows 5100 (debit 10000000) and 2160 (credit 10000000), totals 10000000 and 10000000, `is_balanced` true.
- **Validation:** `as_at` within 2000-01-01 and 2100-12-31; `include_zero` boolean.
- **Permissions:** `gl.ledger.read` in the company.
- **Error handling:** 401; 403 `forbidden`; 404 `not_found`; 422 list body.
- **Database effects:** reads `ledger_entries` (aggregated by account), `chart_of_accounts`, `companies`, `system_settings`. No writes.
- **Audit effects:** none.

## 9. Day 2 audit actions

Journal actions write to `audit_logs` in the same transaction as the change; `entity_type` is `journal`, `entity_id` is the journal's id as text, `company_id` is the journal's company, and `detail_json` is a JSON object with sorted keys that always holds `journal_number`, `total_debit_minor` and `total_credit_minor` plus the extra keys shown. A request that is refused without a recorded rejection (403, 404, 409, structural 422, reversal 422) writes no audit row.

| Action | Written by | `actor_user_id` | Extra `detail_json` keys |
|---|---|---|---|
| `journal.created` | POST /journals | the preparer | `line_count` |
| `journal.updated` | PUT /journals/{id} | the preparer | `line_count` |
| `journal.submitted` | submit, valid | the preparer | none |
| `journal.rejected` (validation) | submit or approve, invalid | the submitter or approver who triggered the check | `source` `validation`, `reasons`, `imbalance_minor` |
| `journal.rejected` (approver) | reject | the approver | `source` `approver`, `reasons` |
| `journal.approved` | approve | the approver | none |
| `journal.posted` | post | the poster | none |
| `journal.reversal_created` | reverse | the requester | `reason`, `reverses_journal_id`, `reverses_journal_number` |

Reads, failed permission checks and 409 errors are not audited. The audit table is not append-only
(`DATABASE_DESIGN.md` 2.8).
