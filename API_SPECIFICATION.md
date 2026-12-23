# API specification (Day 1)

Base path: `/api/v1`. FastAPI app `Nsimbe One API` version `0.1.0`
(`backend/app/main.py`). JSON in, JSON out. All data is synthetic.

The machine-readable spec is [`docs/api/openapi.json`](docs/api/openapi.json), generated from the live
app. A test (`backend/tests/test_docs_openapi.py`) fails if the committed file differs from
`app.openapi()` or if an endpoint of the Day 1 plan's contract table is missing. Regenerate after any
API change, from the repo root (PowerShell):

```powershell
backend\.venv\Scripts\python scripts\export_openapi.py
```

This document describes behaviour the OpenAPI file cannot (permissions, database and audit effects,
isolation). Everything here was checked against the routers in `backend/app/api/`, the services in
`backend/app/services/` and the permission code in `backend/app/permissions/`. Tables and columns are
described in [`DATABASE_DESIGN.md`](DATABASE_DESIGN.md) and
[`docs/database/data-dictionary.md`](docs/database/data-dictionary.md).

Day 1 has 12 endpoints, all but two read-only. The only writes are the ones login and logout make to
`user_sessions`, `users.last_login_at` and `audit_logs`. Endpoints for the other PART 13 resources
(accounts, journals, suppliers and so on) do not exist yet; calling them returns the 404 envelope.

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
| 404 | `not_found` | company not accessible or not existing; any unmatched path under `/api/v1` | The requested resource was not found. |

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
- Permissions are the union of the permissions of all effective assignments. They are not scoped
  per company: a permission held through a role in one company applies to every company the user can
  access.
- 403 is only for a missing permission. Day 1 permissions: `companies.read`, `org.read`,
  `periods.read`, `currencies.read` (all roles) and `users.read`, `roles.read` (`SYS_ADMIN`,
  `GROUP_FD`, `FD`, `FC`, `AUDITOR`). A user with no effective assignment has no permissions and
  receives 403 on every permissioned endpoint.

Formats: dates are ISO `YYYY-MM-DD`. Datetimes are ISO-8601 without a zone suffix and are UTC
(for example `2026-11-16T16:03:44.012380`). Lists are not paginated; every list returns its full
result set (at most a few dozen rows on the seeded data).

## 4. Shared schemas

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

## 7. Known limitations and open issues

- `/docs`, `/redoc` and `/openapi.json` are FastAPI's defaults: served at the application root (not
  under `/api/v1`) and unauthenticated. Acceptable for local development on synthetic data; they should
  be disabled or protected before any shared deployment.
- No rate limiting, no account lockout, no password reset, no MFA or SSO.
- No CORS configuration: in development the Vite server proxies `/api`, so the browser sees one origin.
- No idle timeout. Expired and revoked `user_sessions` rows are never purged.
- No CSRF token. The cookie is `SameSite=Lax`, and the only state-changing endpoints are login and
  logout. Any future write endpoint needs a deliberate CSRF decision.
- `GET /health` is unauthenticated and discloses the migration revision, seed version and demo date.
- `GET /health` returns 503 only when `SELECT 1` fails. If the database file exists but has not been
  migrated (no `system_settings` table), the endpoint raises and returns a plain 500 instead of the
  documented 503 `Health` body (observed by calling it against an empty SQLite file). The fix belongs in
  `backend/app/api/health.py`.
- Role validity is judged on the real UTC date while period statuses follow the configurable demo
  date, so changing the demo date does not move role validity.
- Lists are unpaginated, have a fixed sort order and no search or filtering beyond the parameters
  above.
- Read-only: Day 1 has no endpoints to create or change users, roles, departments, cost centres or
  periods; those records come from the seed.
