# API specification (Day 1, Day 2, Day 3, Day 4, Day 5, Day 6, Day 7, Day 8 and Day 9)

Base path: `/api/v1`. FastAPI app `Nsimbe One API` version `0.1.0`
(`backend/app/main.py`). JSON in, JSON out. All data is synthetic.

The machine-readable spec is [`docs/api/openapi.json`](docs/api/openapi.json), generated from the live
app. A test (`backend/tests/test_docs_openapi.py`) fails if the committed file differs from
`app.openapi()`, if an endpoint of the Day 1 or Day 2 plan's contract table is missing, or if the spec holds an endpoint that is in no plan table or in the Day 3 to Day 8 route lists. Regenerate after any
API change, from the repo root (PowerShell):

```powershell
backend\.venv\Scripts\python scripts\export_openapi.py
```

This document describes behaviour the OpenAPI file cannot (permissions, database and audit effects,
isolation). Everything here was checked against the routers in `backend/app/api/`, the services in
`backend/app/services/` and the permission code in `backend/app/permissions/`. Tables and columns are
described in [`DATABASE_DESIGN.md`](DATABASE_DESIGN.md) and
[`docs/database/data-dictionary.md`](docs/database/data-dictionary.md).

There are 281 endpoints: the 12 of Day 1 (sections 5 and 6), the 13 of Day 2 (section 8), the 75 of Day 3 (section 10), the 34 of Day 4 (section 13: bank accounts and CSV mappings, bank statements, reconciliations, the suspense register and balance sheet reconciliations) the 28 of Day 5 (section 16: exchange-rate creation, FX revaluation, exposure and the realised-FX register, contracts, FX transactions, intercompany records, the cash position and liquidity forecast, settlement bank accounts) the 33 of Day 6 (section 19: the project-finance portfolio and figures, budgets, the take-on, variations, forecasts, work in progress and retention) and the 47 of Day 7 (section 22: employees and the workforce overview, payroll runs, payslips, liabilities and loans, expense claims and reimbursements, purchase requisitions and the timesheet cost flow) and the 39 of Day 8 (section 25: the financial statements and trial balance, drill-down, KPIs, project profitability, exports, management accounts packs, budgets, budget versus actual, forecast versions and what-if scenarios). Day 3's 75 (section 10: suppliers, customers, contractors and assignments, timesheets, purchase orders and goods receipts, supplier invoices and credit notes, payment batches, customer invoices and receipts, debtor ageing, the approval queue and exchange rates). Day 3 also changes two Day 2 responses (`GET /auth/me` gains `permissions_by_company`; the journal responses gain `source`, `source_reference` and `source_document`, see 10.16). The 75, the 34, the 28, the 33 and the 47 were counted from the committed `docs/api/openapi.json`, which has 242 operations. Day 7 also changes 10 existing operations (the approval queue and the nine journal endpoints: new journal sources, the `employee` counterparty type and the `source_document` link; see 22.9). Day 5 also changes 50 existing operations (the currency and exchange-rate lists, AP payment batches, supplier and customer invoices, AR receipts, the journal endpoints, the approval queue, and the bank adjustments and reconciliations of foreign-currency accounts; see 16.11). Day 4 also changes eleven existing endpoints (the journal workflow for opening-balance journals, the new journal sources and `bank_ref` on journal lines and ledger entries, the reversal refusal, and five new approval-queue item types; see 13.9). Day 1's
only writes are the ones login and logout make to `user_sessions`, `users.last_login_at` and
`audit_logs`. Day 2 adds the journal workflow: seven endpoints that create, change and post journals
and write audit rows (sections 8 and 9). Day 2 documents all nine PART 13 headings for every
endpoint (method, purpose, request schema, response schema, validation, permissions, error handling,
database effects, audit effects). Day 3 documents all nine headings for each of its 75 endpoints in section 10, Day 4 does the same for its 34 endpoints and the 11 changed ones in section 13, Day 5 for its 28 endpoints and the 50 changed ones in section 16, Day 6 for its 33 endpoints and the 7 changed ones in section 19, Day 7 for its 47 endpoints and the 10 changed ones in section 22, and Day 8 for its 39 endpoints (it changes none) in section 25. Endpoints for the remaining PART 13 resources (reports, controls, period close, imports, exports, integrations) do not exist yet; calling them returns the 404 envelope.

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
`AccountLedger`, `TrialBalance` and the rest) are in 8.3, and the Day 3 request and response schemas are in 10.3.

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
- Day 3 change: the response also carries `permissions_by_company`, an object keyed by company id (as text) with the sorted permission codes the caller holds in each accessible company (group-scope grants count in every company). `permissions` remains the union across companies. The UI uses `permissions_by_company` to show or hide actions per selected entity; the server still judges every request itself.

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

**Day 3 endpoints (section 10).** Permission is judged in the company of the record (404 if the caller cannot access the company, 403 if the permission is not held there). "Writes" lists the first tables or effect named in the endpoint's "Database effects".

| Method and path | Permission | Writes | Audit action |
|---|---|---|---|
| GET /exchange-rates | `fx.rates.read`, judged as held anywhere (the rates are group-wide reference data, so there is no company parameter). | Read-only: `exchange_rates` | none |
| GET /suppliers | `ap.read` in `company_id`. | Read-only: `suppliers` | none |
| GET /suppliers/{supplier_id} | `ap.read` in the supplier's company. | Read-only: `suppliers`, `supplier_invoices`, `supplier_credit_notes`, `supplier_payments`, `payment_batch_lines` | none |
| POST /suppliers | `ap.suppliers.manage` in `company_id`. | Inserts one `suppliers` row (`is_active` true unless sent) and one `audit_logs` row | `supplier.created` |
| PUT /suppliers/{supplier_id} | `ap.suppliers.manage` in the supplier's company. | Updates the `suppliers` row (`updated_at`) and inserts one `audit_logs` row | `supplier.updated` |
| GET /customers | `ar.read` in `company_id`. | Read-only: `customers` | none |
| GET /customers/{customer_id} | `ar.read` in the customer's company. | Read-only: `customers`, `customer_invoices`, `customer_receipts`, `receipt_allocations` | none |
| POST /customers | `ar.customers.manage` in `company_id`. | Inserts one `customers` row and one `audit_logs` row | `customer.created` |
| PUT /customers/{customer_id} | `ar.customers.manage` in the customer's company. | Updates `customers`, inserts one `audit_logs` row | `customer.updated` |
| GET /customers/{customer_id}/statement | `ar.read` in the customer's company. | Read-only: `customers`, `customer_invoices`, `customer_receipts`, `receipt_allocations`, `system_settings` (demo date) | none |
| GET /contractors | `contractors.read` in `company_id`. | Read-only: `contractors` | none |
| GET /contractors/{contractor_id} | `contractors.read` in the contractor's company. | Read-only: `contractors`, `contractor_assignments`, `supplier_invoices` | none |
| POST /contractors | `contractors.manage` in `company_id`. | Inserts one `contractors` row and one `audit_logs` row | `contractor.created` |
| PUT /contractors/{contractor_id} | `contractors.manage` in the contractor's company. | Updates `contractors`, inserts one `audit_logs` row | `contractor.updated` |
| GET /contractor-assignments | `contractors.read` in `company_id`. | Read-only: `contractor_assignments` | none |
| GET /contractor-assignments/{assignment_id} | `contractors.read` in the assignment's company. | Read-only: `contractor_assignments`, `contractors`, `projects`, `users` | none |
| POST /contractor-assignments | `contractors.manage` in `company_id`. | Inserts one `contractor_assignments` row (`status` active) and one `audit_logs` row | `contractor_assignment.created` |
| PUT /contractor-assignments/{assignment_id} | `contractors.manage` in the assignment's company. | Updates `contractor_assignments`, inserts one `audit_logs` row | `contractor_assignment.updated` |
| GET /timesheets | `contractors.read` in `company_id`. | Read-only: `timesheets` | none |
| GET /timesheets/{timesheet_id} | `contractors.read` in the timesheet's company. | Read-only: `timesheets`, `timesheet_lines`, `contractor_assignments`, `supplier_invoices` | none |
| POST /timesheets | `timesheets.record` in `company_id` | Inserts one `timesheets` row (`status` submitted, `hours_submitted_centi` the sum of the lines) and one `timesheet_lines` row per week, and one `audit_logs` row | `timesheet.created` |
| POST /timesheets/{timesheet_id}/approve | `timesheets.approve` in the timesheet's company | Updates `timesheet_lines.hours_approved_centi` first, then the `timesheets` row (`status`, `hours_approved_centi`, `hours_disputed_centi`, `dispute_reason`, `approved_by_user_id`, `approved_at`), and inserts one `audit_logs` row | `timesheet.approved` |
| POST /timesheets/{timesheet_id}/reject | `timesheets.approve` in the timesheet's company; named approver; not the recorder. | Sets every line's approved hours to 0, then the timesheet (`status` rejected, approved 0, disputed = submitted, `dispute_reason` = reason, `approved_by_user_id`, `approved_at`), and inserts one `audit_logs` row | `timesheet.rejected` |
| POST /timesheets/{timesheet_id}/self-bill | `ap.invoices.prepare` in the timesheet's company; not the timesheet's approver. | Inserts one `supplier_invoices` row (`invoice_type` self_billed, `timesheet_id` set, `status` draft, `contractor_id`) with one `supplier_invoice_lines` row (quantity = approved hours, unit price = rate) and two `audit_logs` rows | `supplier_invoice.created`, `timesheet.self_billed` |
| GET /purchase-orders | `ap.read` or `procurement.grn.record` in `company_id` (the people who record goods need to see the order). | Read-only: `purchase_orders`, `purchase_order_lines`, `goods_receipt_lines`, `supplier_invoice_lines` | none |
| GET /purchase-orders/{po_id} | `ap.read` or `procurement.grn.record` in the order's company. | Read-only | none |
| POST /purchase-orders | `procurement.po.prepare` in `company_id` | Inserts one `purchase_orders` row (`status` draft, currency from the supplier, `total_minor` the sum of the lines) and its `purchase_order_lines`, and one `audit_logs` row | `purchase_order.created` |
| PUT /purchase-orders/{po_id} | `procurement.po.prepare` in the order's company | Updates `purchase_orders`, deletes and re-inserts `purchase_order_lines` (allowed by the triggers only while a draft), inserts one `audit_logs` row | `purchase_order.updated` |
| POST /purchase-orders/{po_id}/submit | `procurement.po.prepare`; the preparer only. | Sets `status` pending_approval and `submitted_at`; one `audit_logs` row | `purchase_order.submitted` |
| POST /purchase-orders/{po_id}/approve | `procurement.po.approve` in the order's company. | Sets `status` approved, `approved_by_user_id`, `approved_at`; one `audit_logs` row | `purchase_order.approved` |
| POST /purchase-orders/{po_id}/reject | `procurement.po.approve` in the order's company. | Sets `status` rejected, `rejected_by_user_id`, `rejected_at`, `rejection_reason`; one `audit_logs` row | `purchase_order.rejected` |
| POST /purchase-orders/{po_id}/cancel | `procurement.po.prepare`; the preparer only. | Sets `status` cancelled and `cancelled_at`; one `audit_logs` row | `purchase_order.cancelled` |
| POST /purchase-orders/{po_id}/goods-receipts | `procurement.grn.record` in the order's company. | Inserts one `goods_receipts` row and its `goods_receipt_lines`; both tables are insert-only (triggers) | `goods_receipt.created` |
| GET /goods-receipts | `ap.read` or `procurement.grn.record` in `company_id`. | Read-only: `goods_receipts`, `goods_receipt_lines` | none |
| GET /supplier-invoices | `ap.read` in `company_id`. | Read-only: `supplier_invoices` and the settlement tables | none |
| GET /supplier-invoices/{invoice_id} | `ap.read` in the invoice's company. | Read-only | none |
| POST /supplier-invoices | `ap.invoices.prepare` in `company_id` | Inserts one `supplier_invoices` row (`status` draft, `exchange_rate`, `total_minor`, `functional_total_minor`, `match_status`, `match_detail_json`, `possible_duplicate_of_id`) and its `supplier_invoice_lines` (with `functional_amount_minor`), and one `audit_logs` row | `supplier_invoice.created` |
| PUT /supplier-invoices/{invoice_id} | `ap.invoices.prepare` in the invoice's company; the caller is the preparer. | Updates `supplier_invoices`, deletes and re-inserts `supplier_invoice_lines`, inserts one `audit_logs` row | `supplier_invoice.updated` |
| POST /supplier-invoices/{invoice_id}/submit | `ap.invoices.prepare`; the preparer only. | Sets `status` pending_approval, `submitted_at`, `match_status`, `match_detail_json`; one `audit_logs` row | `supplier_invoice.submitted` |
| POST /supplier-invoices/{invoice_id}/approve | `ap.invoices.approve` in the invoice's company | One transaction | `journal.*`, `journal.created`, `journal.approved`, `journal.posted`, `supplier_invoice.approved` |
| POST /supplier-invoices/{invoice_id}/reject | `ap.invoices.approve` in the invoice's company. | Sets `status` rejected, `rejected_by_user_id`, `rejected_at`, `rejection_reason`; one `audit_logs` row | `supplier_invoice.rejected` |
| POST /supplier-invoices/{invoice_id}/cancel | `ap.invoices.prepare` in the invoice's company; the preparer only. | Sets `status` cancelled and `cancelled_at`; one `audit_logs` row | `supplier_invoice.cancelled` |
| GET /supplier-credit-notes | `ap.read` in `company_id`. | Read-only: `supplier_credit_notes` | none |
| GET /supplier-credit-notes/{note_id} | `ap.read` in the credit note's company. | Read-only | none |
| POST /supplier-credit-notes | `ap.invoices.prepare` in the credited invoice's company. | Inserts one `supplier_credit_notes` row (`status` draft) and one `audit_logs` row | `supplier_credit_note.created` |
| PUT /supplier-credit-notes/{note_id} | `ap.invoices.prepare` in the credit note's company; the preparer only. | Updates the `supplier_credit_notes` row; one `audit_logs` row | `supplier_credit_note.updated` |
| POST /supplier-credit-notes/{note_id}/submit | `ap.invoices.prepare`; the preparer only. | Sets `status` pending_approval and `submitted_at`; one `audit_logs` row | `supplier_credit_note.submitted` |
| POST /supplier-credit-notes/{note_id}/approve | `ap.invoices.approve` in the credit note's company. | Inserts a posted `journal_headers` row (`source` ap_credit_note, `source_reference` the credit note number) with lines and ledger entries, sets the credit note's `status`, `approved_by_user_id`, `approved_at`, `journal_id`, and `functional_amount_minor` as the net posted on 2100 | `journal.*`, `supplier_credit_note.approved` |
| POST /supplier-credit-notes/{note_id}/reject | `ap.invoices.approve` in the credit note's company. | Sets `status` rejected and the rejection columns; one `audit_logs` row | `supplier_credit_note.rejected` |
| GET /payment-batches/proposal | `ap.payments.prepare` in `company_id`. | Read-only: `supplier_invoices`, `supplier_credit_notes`, `payment_batch_lines`, `exchange_rates` | none |
| GET /payment-batches | `ap.read` in `company_id`. | Read-only: `payment_batches` | none |
| GET /payment-batches/{batch_id} | `ap.read` in the batch's company. | Read-only | none |
| POST /payment-batches | `ap.payments.prepare` in `company_id` | Inserts one `payment_batches` row (`status` draft, `created_by_user_id`, `payment_count`, `total_functional_minor`), one `supplier_payments` row per counterparty and one `payment_batch_lines` row per document (with `carrying_minor`), and one `audit_logs` row | `payment_batch.created` |
| POST /payment-batches/{batch_id}/submit | `ap.payments.prepare`; the creator only. | Sets `status` pending_approval and `submitted_at`; one `audit_logs` row | `payment_batch.submitted` |
| POST /payment-batches/{batch_id}/approve | `ap.payments.approve` in the batch's company. | Sets `status` approved, `approved_by_user_id`, `approved_at`; one `audit_logs` row | `payment_batch.approved` |
| POST /payment-batches/{batch_id}/reject | `ap.payments.approve` in the batch's company. | Sets `status` rejected and the rejection columns; one `audit_logs` row | `payment_batch.rejected` |
| POST /payment-batches/{batch_id}/release | `ap.payments.release` in the batch's company | One transaction | `journal.*`, `payment_batch.released` |
| POST /payment-batches/{batch_id}/cancel | `ap.payments.prepare` in the batch's company; the creator only. | Sets `status` cancelled and `cancelled_at`; one `audit_logs` row | `payment_batch.cancelled` |
| GET /customer-invoices | `ar.read` in `company_id`. | Read-only: `customer_invoices` | none |
| GET /customer-invoices/{invoice_id} | `ar.read` in the invoice's company. | Read-only: `customer_invoices`, `customer_invoice_lines`, `receipt_allocations` | none |
| POST /customer-invoices | `ar.invoices.prepare` in `company_id` | Inserts one `customer_invoices` row (`status` draft; gross, retention, amount due and their functional amounts) and its `customer_invoice_lines`, and one `audit_logs` row | `customer_invoice.created` |
| PUT /customer-invoices/{invoice_id} | `ar.invoices.prepare` in the invoice's company; the preparer only. | Updates `customer_invoices`, deletes and re-inserts the lines, inserts one `audit_logs` row | `customer_invoice.updated` |
| POST /customer-invoices/{invoice_id}/submit | `ar.invoices.prepare`; the preparer only. | Sets `status` pending_approval and `submitted_at`; one `audit_logs` row | `customer_invoice.submitted` |
| POST /customer-invoices/{invoice_id}/approve | `ar.invoices.approve` in the invoice's company. | Inserts a posted `journal_headers` row (`source` ar_invoice, `source_reference` the invoice number, number `AR-{UK|EU|ME}-YYYY-MM-NNNN`) with lines and ledger entries; sets the invoice's `status`, `approved_by_user_id`, `approved_at`, `journal_id` | `journal.*`, `customer_invoice.approved` |
| POST /customer-invoices/{invoice_id}/reject | `ar.invoices.approve` in the invoice's company. | Sets `status` rejected and the rejection columns; one `audit_logs` row | `customer_invoice.rejected` |
| POST /customer-invoices/{invoice_id}/cancel | `ar.invoices.prepare`; the preparer only. | Sets `status` cancelled and `cancelled_at`; one `audit_logs` row | `customer_invoice.cancelled` |
| GET /customer-receipts | `ar.read` in `company_id`. | Read-only: `customer_receipts` | none |
| GET /customer-receipts/{receipt_id} | `ar.read` in the receipt's company. | Read-only | none |
| POST /customer-receipts | `ar.receipts.record` in `company_id` | Inserts one `customer_receipts` row (`status` draft) and its `receipt_allocations`, and one `audit_logs` row | `customer_receipt.created` |
| PUT /customer-receipts/{receipt_id} | `ar.receipts.record` in the receipt's company; the recorder only. | Updates `customer_receipts`, deletes and re-inserts `receipt_allocations`, inserts one `audit_logs` row | `customer_receipt.updated` |
| POST /customer-receipts/{receipt_id}/submit | `ar.receipts.record`; the recorder only. | Updates `receipt_allocations.carrying_minor`, `receipt_rate`, `functional_amount_minor`, `carrying_amount_minor`, `realised_fx_minor`, then `status` pending_approval and `submitted_at`; one `audit_logs` row | `customer_receipt.submitted` |
| POST /customer-receipts/{receipt_id}/approve | `ar.receipts.approve` in the receipt's company. | Inserts a posted `journal_headers` row (`source` ar_receipt, `source_reference` the receipt number, series AR) with lines and ledger entries; sets the receipt's `status`, `approved_by_user_id`, `approved_at`, `journal_id` | `journal.*`, `customer_receipt.approved` |
| POST /customer-receipts/{receipt_id}/reject | `ar.receipts.approve` in the receipt's company. | Sets `status` rejected and the rejection columns; one `audit_logs` row | `customer_receipt.rejected` |
| GET /debtor-ageing | `ar.read` in `company_id`. | Read-only: `customer_invoices`, `customer_receipts`, `receipt_allocations`, `customers`, `system_settings` | none |
| GET /approvals | Company access only (no single permission code): each document type appears only if the caller holds its approve (or release) permission in that company. | Read-only | none |
| GET /bank-accounts | `bank.read` in `company_id`. | Read-only: `bank_accounts`, `chart_of_accounts`, `ledger_entries`, `reconciliation_sessions` | None |
| GET /bank-accounts/{account_id} | `bank.read` in the account's company. | Read-only: as the list, plus `reconciliation_rules`, `statement_import_mappings`, `bank_statements` | None |
| POST /bank-accounts | `bank.accounts.manage` in `company_id`. | One transaction | `bank_account.created`, `detail_json` `{code, currency, gl_account}`; `bank_account.rules_created` |
| PUT /bank-accounts/{account_id} | `bank.accounts.manage` in the account's company. | Updates the `bank_accounts` row (`updated_at`); one `audit_logs` row | `bank_account.updated`, `detail_json` `{changed: [field names]}` |
| GET /bank-accounts/{account_id}/mappings | `bank.read` in the account's company. | Read-only: `statement_import_mappings` | None |
| POST /bank-accounts/{account_id}/mappings | `bank.accounts.manage` in the account's company. | Inserts one `statement_import_mappings` row; one `audit_logs` row | `statement_mapping.created`, `detail_json` `{bank_account, name}` |
| PUT /statement-mappings/{mapping_id} | `bank.accounts.manage` in the mapping's company (the mapping's account decides it). | Updates the `statement_import_mappings` row; one `audit_logs` row | `statement_mapping.updated`, `detail_json` `{changed: [field names]}` |
| POST /bank-statements/preview | `bank.statements.import` in the bank account's company. | Read-only: `bank_accounts`, `statement_import_mappings`, `bank_transactions` (for R0), `bank_statements` | None |
| POST /bank-statements | `bank.statements.import` in the bank account's company. | One transaction | `bank_statement.imported`, `detail_json` `{bank_account, statement_reference, rows, duplicates, file_sha256, closing_balance_minor}` |
| GET /bank-statements | `bank.read` in `company_id`. | Read-only: `bank_statements`, `bank_accounts`, `reconciliation_sessions`, `users` | None |
| GET /bank-statements/{statement_id} | `bank.read` in the statement's company. | Read-only: `bank_statements`, `bank_transactions`, `reconciliation_matches`, `reconciliation_match_items`, `reconciliation_exceptions` | None |
| GET /reconciliations | `bank.read` in `company_id`. | Read-only: `reconciliation_sessions`, `bank_statements`, `bank_accounts`, `reconciliation_exceptions`, and `ledger_entries` for the live figures of open sessions | None |
| POST /reconciliations | `bank.reconciliations.prepare` in the statement's company. | One transaction | `reconciliation_session.created` `{session_number, bank_account, statement_reference}`; one `reconciliation_match.matched` per R1 pair `{rule: R1, bank_txn_id, ledger_entry_id, amount_minor, session_number}`; `reconciliation_session.matched` `{auto_matches, exceptions, superseded}` |
| GET /reconciliations/{reconciliation_id} | `bank.read` in the session's company. | Read-only: `reconciliation_*`, `bank_transactions`, `bank_statements`, `bank_accounts`, `ledger_entries`, `journal_headers`, `journal_lines`, the sub-ledger document tables (for `source_document`), `users` | None |
| POST /reconciliations/{reconciliation_id}/run-matching | `bank.reconciliations.prepare` in the session's company. | As start: new auto-matches and items, `bank_transactions.status`, superseded and new `reconciliation_exceptions` rows | One `reconciliation_match.matched` per new R1 pair and `reconciliation_session.matched` |
| POST /reconciliations/{reconciliation_id}/manual-matches | `bank.reconciliations.prepare` in the session's company. | Inserts one `reconciliation_matches` row (`match_type` manual, rule `manual`, the reason) and its items, sets the rows `matched`, recomputes the exceptions | `reconciliation_match.matched`, `detail_json` `{rule: manual, reason, session_number, bank_txn_ids, ledger_entry_ids, amount_minor}` |
| POST /reconciliations/{reconciliation_id}/matches/{match_id}/reverse | `bank.reconciliations.prepare` in the session's company. | Sets the match `status` reversed and `reversed_by_user_id`, `reversed_at`, `reversal_reason`; its items `is_active` 0; the rows `unmatched`; recomputes the exceptions | `reconciliation_match.unmatched`, `detail_json` `{rule, reason, session_number, bank_txn_ids, ledger_entry_ids}` |
| POST /reconciliations/{reconciliation_id}/exceptions/{exception_id}/confirm | `bank.reconciliations.prepare` in the session's company. | Inserts the match and its two items, sets the row `matched`, sets the exception `resolved` (`match_id`, `resolution` "Confirmed: <reason>", `resolved_by_user_id`, `resolved_at`), recomputes the exceptions | `reconciliation_match.matched` with rule `R2_confirmed` |
| POST /reconciliations/{reconciliation_id}/exceptions/{exception_id}/reject | `bank.reconciliations.prepare` in the session's company. | Sets the exception `resolved` (`match_id` null, `resolution` "Rejected: <reason>"), recomputes the exceptions | `reconciliation_session.proposal_rejected`, `detail_json` `{exception_id, reason, session_number, bank_txn_id, ledger_entry_id}` |
| POST /reconciliations/{reconciliation_id}/adjustments | `bank.reconciliations.prepare` in the session's company. The caller becomes the preparer. | Inserts one `reconciliation_adjustments` row (`pending_approval`, `total_minor` the sum of the absolute amounts) and sets `adjustment_id` on the exceptions it covers | `reconciliation_adjustment.prepared`, `detail_json` `{kind, session_number, total_minor, bank_txn_ids, gl_date}` |
| POST /reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/approve | `bank.reconciliations.approve` in the session's company. The journal is prepared by the adjustment's preparer, approved and posted by the caller. | One transaction | Three `journal.*` rows; `reconciliation_adjustment.approved` `{kind, session_number, journal_id, journal_number}` and `reconciliation_adjustment.posted`; per row `reconciliation_match.matched` (rule `adjustment`); for `suspense` one `suspense_item.created` per row |
| POST /reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/reject | `bank.reconciliations.approve` in the session's company. | Sets the adjustment `status` rejected, `rejected_by_user_id`, `rejected_at`, `rejection_reason` | `reconciliation_adjustment.rejected`, `detail_json` `{kind, reason, session_number}` |
| POST /reconciliations/{reconciliation_id}/submit | `bank.reconciliations.prepare` in the session's company. The submitter may be the preparer; the signer may be neither. | Sets `status` pending_signoff, `submitted_by_user_id`, `submitted_at`, and clears any earlier sign-off rejection | `reconciliation_session.submitted`, `detail_json` `{session_number}` |
| POST /reconciliations/{reconciliation_id}/sign-off | `bank.reconciliations.approve` in the session's company. | One UPDATE sets `status` closed, `signed_off_by_user_id`, `signed_off_at` and the 19 snapshot columns together (CHECKs `closed_has_signoff_and_snapshot`, `signoff_not_preparer`, `signoff_not_submitter`) | `reconciliation_session.signed_off`, `detail_json` `{session_number}` plus the 19 snapshot figures |
| POST /reconciliations/{reconciliation_id}/reject-signoff | `bank.reconciliations.approve` in the session's company. | Sets `status` in_progress, clears the submitter and submission time, stores `rejection_reason`, `rejected_by_user_id`, `rejected_at` (shown as `signoff_rejection`) | `reconciliation_session.rejected`, `detail_json` `{session_number, reason, submitted_by}` |
| GET /suspense-items | `bank.read` in `company_id`. | Read-only: `suspense_items`, `bank_transactions`, `reconciliation_sessions`, `bank_accounts`, `system_settings` | None |
| GET /suspense-items/{item_id} | `bank.read` in the item's company. | Read-only | None |
| POST /suspense-items/{item_id}/clearance | `bank.reconciliations.prepare` in the item's company. The caller becomes the preparer of the clearance. | Updates the `suspense_items` row: `status` pending_clearance and the clearing columns (account, counterparty, GL date, reason, preparer, time) | `suspense_item.prepared`, `detail_json` `{account_code, counterparty_code, gl_date, reason, amount_minor}` |
| POST /suspense-items/{item_id}/clearance/approve | `bank.reconciliations.approve` in the item's company. The journal is prepared by the clearance's preparer, approved and posted by the caller. | One transaction | Three `journal.*` rows; `suspense_item.approved` `{journal_id, journal_number}` and `suspense_item.cleared` `{account_code, journal_id, amount_minor, gl_date}` |
| POST /suspense-items/{item_id}/clearance/reject | `bank.reconciliations.approve` in the item's company. | Sets `status` open and clears `clearing_account_id`, counterparty, GL date, reason, preparer and time | `suspense_item.rejected`, `detail_json` `{reason, account_id, gl_date, prepared_by, prepared_reason}` |
| GET /balance-sheet-reconciliations | Any one of `bank.read`, `gl.account_recs.prepare`, `gl.account_recs.review` in `company_id`. | Read-only: `chart_of_accounts`, `ledger_entries`, `bank_accounts`, `reconciliation_sessions`, the sub-ledger document tables, `suspense_items`, `balance_sheet_reconciliations`, `financial_periods` | None |
| POST /balance-sheet-reconciliations | `gl.account_recs.prepare` in `company_id`. The caller becomes the preparer. | Inserts one `balance_sheet_reconciliations` row (`prepared`, `difference_minor` = GL less supporting; the CHECK and the partial unique index back the engine); one `audit_logs` row | `balance_sheet_reconciliation.prepared`, `detail_json` `{account_code, period, source, gl_balance_minor, supporting_balance_minor, difference_minor, currency_code}` |
| POST /balance-sheet-reconciliations/{record_id}/review | `gl.account_recs.review` in the record's company. | Sets `status` reviewed, `reviewed_by_user_id`, `reviewed_at` (CHECKs `reviewer_not_preparer`, `reviewed_has_reviewer_and_agrees`) | `balance_sheet_reconciliation.approved`, `detail_json` `{account_code, period, difference_minor}` |
| POST /balance-sheet-reconciliations/{record_id}/reject | `gl.account_recs.review` in the record's company. | Sets `status` rejected, `rejected_by_user_id`, `rejected_at`, `rejection_reason`; frees the partial unique index | `balance_sheet_reconciliation.rejected`, `detail_json` `{reason}` |
| POST /exchange-rates | `fx.rates.manage` in any company (`FC` and `TREASURY_ANALYST`); rates are group-wide, so the permission is not judged per company. | One transaction. Inserts one `exchange_rates` row (`source` `manual`, `created_by_user_id` the caller). The unique pair-and-date constraint backs the 409; the insert-only triggers forbid any later change. | `exchange_rate.created`, `detail_json` `{from_currency, to_currency, rate_date, rate, rate_type, source}`; `company_id` is null (group-wide). |
| GET /fx-revaluations | `fx.read` in `company_id`. | Read-only: `fx_revaluations`, `financial_periods`, `journal_headers`, `companies`, `users`. | None. |
| POST /fx-revaluations/preview | `fx.revaluations.prepare` in `company_id`. | Read-only: `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `bank_accounts`, `customers`, `suppliers`, `contractors`, the AP and AR document tables (to link an item to an open document), `exchange_rates`, `financial_periods`. Nothing is written, no number is consumed. | None. |
| POST /fx-revaluations | `fx.revaluations.prepare` in `company_id`. The caller becomes the preparer and can never approve or reject it. | One transaction. Inserts a `journal_headers` row (`fx_revaluation`, `pending_approval`, `source_reference` the revaluation number, numbered from the `FX` series in `journal_sequences`) and its `journal_lines` (no `ledger_entries`), one `fx_revaluations` row (`proposed`, totals, `net_unrealised_minor` = gain less loss) and one `fx_revaluation_lines` row per item (zero-adjustment items included, without journal line numbers). The CHECKs, the partial unique index and the triggers of `DATABASE_DESIGN.md` 11.6 back the engine rules. | `journal.created` (the journal) and `fx_revaluation.prepared`, `detail_json` `{revaluation_number, journal_id, net_unrealised_minor, period, items, items_revalued, journal_number}`. |
| GET /fx-revaluations/{revaluation_id} | `fx.read` in the revaluation's company. | Read-only: `fx_revaluations`, `fx_revaluation_lines`, `journal_headers`, `journal_lines`, `chart_of_accounts`, the party and document tables, `users`. | None. |
| POST /fx-revaluations/{revaluation_id}/approve | `fx.revaluations.approve` in the revaluation's company (`GROUP_FD`, `FD`, `FC`), and a user other than the preparer (database CHECK `ck_fx_revaluations_approver_not_preparer`, engine, API and `allowed_actions`). | One transaction. The journal goes `pending_approval` to `approved` to `posted` (approver, poster and times), inserts one `ledger_entries` row per journal line, and the revaluation becomes `posted` with `approved_by_user_id` and `approved_at`. A trigger refuses `posted` unless the journal is posted; a posted revaluation and its journal are frozen. | `journal.approved` and `journal.posted` (the journal), `fx_revaluation.approved` and `fx_revaluation.posted`, each with `detail_json` `{revaluation_number, journal_id, net_unrealised_minor, journal_number}`. |
| POST /fx-revaluations/{revaluation_id}/reject | `fx.revaluations.approve` in the revaluation's company; never the preparer. | Sets the journal `rejected` (`rejected_by_user_id`, `rejected_at`, reasons) and the revaluation `rejected` with `rejected_by_user_id`, `rejected_at`, `rejection_reason`. The revaluation lines stay. The CHECK `rejected_has_who_and_why` and the frozen-when-final trigger apply. | `journal.rejected` and `fx_revaluation.rejected`, `detail_json` `{revaluation_number, journal_id, net_unrealised_minor, reason}`. |
| GET /fx-exposure | `fx.read` in `company_id`. | Read-only: `ledger_entries`, `bank_accounts`, `chart_of_accounts`, `contracts`, `contract_milestones`, `customer_invoices`, `exchange_rates`, the party and document tables. | None. |
| GET /fx-realised | `fx.read` in `company_id`. | Read-only: `ledger_entries`, `journal_headers`, `journal_lines`, `supplier_payments`, `payment_batch_lines`, `customer_receipts`, `receipt_allocations`, `fx_transactions`, the invoice tables. | None. |
| GET /contracts | `contracts.read` in `company_id`. | Read-only: `contracts`, `contract_milestones`, `customers`, `projects`. | None. |
| POST /contracts | `contracts.manage` in `company_id` (`FC`, `FM`, `PROJECT_ACCOUNTANT`). Day 6 adds optional billing basis, retention terms, expected completion and milestone planned dates (19.11). | One transaction. Inserts one `contracts` row (`status` `active`, `signing_rate` the looked-up rate) and its `contract_milestones` rows. The CHECKs (number format, value and amounts above zero, share format) and the party-company trigger back the engine checks. | `contract.created`, `detail_json` `{contract_number, customer, project, currency_code, contract_value_minor, signing_rate, milestones}`. |
| GET /contracts/{contract_id} | `contracts.read` in the contract's company. | Read-only: `contracts`, `contract_milestones`, `customer_invoices`, `customers`, `projects`, `users`. | None. |
| POST /contracts/{contract_id}/milestones/{milestone_id}/link-invoice | `contracts.manage` in the contract's company. | Sets `customer_invoice_id`, `linked_by_user_id` and `linked_at` on the `contract_milestones` row. The triggers `link_update` and `link_set_once` and the UNIQUE constraint on `customer_invoice_id` back the engine. | `contract.milestone_linked`, `detail_json` `{contract_number, milestone, invoice_number, amount_minor}`. |
| GET /contracts/{contract_id}/fx-summary | `contracts.read` in the contract's company. | Read-only: `contracts`, `contract_milestones`, `customer_invoices`, `receipt_allocations`, `customer_receipts`, `ledger_entries`, `fx_revaluation_lines`, `exchange_rates`. | None. |
| GET /fx-transactions | `fx.read` in `company_id`. | Read-only: `fx_transactions`, `bank_accounts`, `journal_headers`, `users`. | None. |
| POST /fx-transactions | `treasury.transactions.prepare` in `company_id` (`FM`, `TREASURY_ANALYST`). The caller becomes the preparer. | One transaction. Inserts one `fx_transactions` row (`pending_approval`, both rates, `realised_fx_minor`, `journal_id` null). No journal and no ledger entry exist yet. The CHECKs (accounts differ, amounts above zero, transfer equal and no FX) and the bank-account trigger back the engine. | `fx_transaction.prepared`, `detail_json` `{transaction_number, sell, buy, realised_fx_minor}`. |
| GET /fx-transactions/{transaction_id} | `fx.read` in the transaction's company. | Read-only: `fx_transactions`, `bank_accounts`, `chart_of_accounts`, `journal_headers`, `journal_lines`, `users`. | None. |
| POST /fx-transactions/{transaction_id}/approve | `treasury.transactions.approve` in the transaction's company (`GROUP_FD`, `FD`, `FC`), and not the preparer (CHECK `ck_fx_transactions_approver_not_preparer`). | One transaction. Inserts a posted `journal_headers` row, its `journal_lines` and `ledger_entries`; sets `status` `posted`, `approved_by_user_id`, `approved_at` and `journal_id` on the `fx_transactions` row together (CHECK `posted_has_approver_and_journal`, trigger `posted_needs_posted_journal`). A posted transaction is frozen. | `journal.created`, `journal.approved`, `journal.posted` (the journal), `fx_transaction.approved` and `fx_transaction.posted`, each with `detail_json` `{transaction_number, journal_number}` (`posted` adds `realised_fx_minor`). |
| POST /fx-transactions/{transaction_id}/reject | `treasury.transactions.approve` in the transaction's company; never the preparer. | Sets `status` `rejected`, `rejected_by_user_id`, `rejected_at` and `rejection_reason` on the `fx_transactions` row (CHECK `rejected_has_who_and_why`); the row is then frozen. | `fx_transaction.rejected`, `detail_json` `{transaction_number, reason}`. |
| GET /intercompany-transactions | `fx.read` in `company_id`. | Read-only: `intercompany_transactions`, `companies`, `bank_accounts`, `ledger_entries` (for the agreement), `users`. | None. |
| POST /intercompany-transactions | `treasury.intercompany.prepare` in the lender's company (`FC`, `TREASURY_ANALYST`); the borrower's company need not be the caller's. | One transaction. Inserts one `intercompany_transactions` row (`pending_approval`, both journal ids null). No journal and no ledger entry yet. The CHECK (companies differ) and the bank-account trigger back the engine. | `intercompany_transaction.prepared`, `detail_json` `{ic_number, from_company, to_company, currency_code, amount_minor}`: one row for each of the two companies. |
| GET /intercompany-transactions/counterparty-accounts | `treasury.intercompany.prepare` in any company; the borrower company need not be accessible to the caller. | Read-only: `bank_accounts`, `companies`. | None. |
| GET /intercompany-transactions/{record_id} | `fx.read` in either of the two companies the caller can access. | Read-only: `intercompany_transactions`, `companies`, `bank_accounts`, `journal_headers`, `journal_lines`, `ledger_entries`, `users`. | None. |
| POST /intercompany-transactions/{record_id}/approve | `treasury.intercompany.approve` in both companies (`GROUP_FD`, `FD`), and not the preparer (CHECK `ck_intercompany_transactions_approver_not_preparer`). | One transaction. Inserts two posted `journal_headers` rows (one per company), their `journal_lines` and `ledger_entries`; sets `status` `posted`, `approved_by_user_id`, `approved_at`, `from_journal_id` and `to_journal_id` together (CHECK `posted_has_approver_and_journals`, trigger `posted_needs_posted_journals`). | `journal.created`, `journal.approved`, `journal.posted` for each journal, and `intercompany_transaction.approved` and `intercompany_transaction.posted` for each of the two companies, `detail_json` `{ic_number, from_journal_number, to_journal_number}`. |
| POST /intercompany-transactions/{record_id}/reject | `treasury.intercompany.approve` in both companies; never the preparer. | Sets `status` `rejected`, `rejected_by_user_id`, `rejected_at`, `rejection_reason` on the `intercompany_transactions` row; the row is then frozen. | `intercompany_transaction.rejected`, `detail_json` `{ic_number, reason}`: one row for each of the two companies. |
| GET /treasury/cash-position | `fx.read` in `company_id`, or, for the group view, in each company listed. | Read-only: `bank_accounts`, `ledger_entries`, `chart_of_accounts`, `bank_statements`, `reconciliation_sessions`, `exchange_rates`, `companies`. | None. |
| GET /treasury/liquidity-forecast | `fx.read` in `company_id`. | Read-only: `bank_accounts`, `ledger_entries`, `customer_invoices`, `receipt_allocations`, `supplier_invoices`, `supplier_credit_notes`, `payment_batch_lines`, `exchange_rates`. | None. |
| GET /settlement-bank-accounts | `ap.payments.prepare` in `company_id` for `kind=ap_payment`; `ar.receipts.record` in `company_id` for `kind=ar_receipt`. | Read-only: `bank_accounts`, `chart_of_accounts`, `companies`. | None. |
| GET /project-finance | `projects.finance.read` in `company_id`. | Read-only: `projects`, `project_budgets`, `project_budget_lines`, `project_variations`, `project_forecasts`, `project_forecast_lines`, `project_take_ons`, `project_costs`, `project_revenue`, `contracts`, `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `supplier_invoices`, `supplier_invoice_lines`, `customer_invoices`, `customer_invoice_lines`, `exchange_rates`, `companies`. Nothing is written. | None. |
| GET /projects/{project_id}/finance | `projects.finance.read` in the project's company. | Read-only: `projects`, `project_budgets`, `project_budget_lines`, `project_variations`, `project_forecasts`, `project_forecast_lines`, `project_take_ons`, `project_costs`, `project_revenue`, `contracts`, `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `supplier_invoices`, `supplier_invoice_lines`, `customer_invoices`, `customer_invoice_lines`, `exchange_rates`, `companies`. Nothing is written; no journal is created for any figure. | None. |
| GET /projects/{project_id}/cost-report | `projects.finance.read` in the project's company. | Read-only: `projects`, `project_budgets`, `project_budget_lines`, `project_variations`, `project_forecasts`, `project_forecast_lines`, `project_take_ons`, `project_costs`, `project_revenue`, `contracts`, `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `supplier_invoices`, `supplier_invoice_lines`, `customer_invoices`, `customer_invoice_lines`, `exchange_rates`, `companies`. Nothing is written. | None. |
| GET /projects/{project_id}/actual-costs | `projects.finance.read` in the project's company. | Read-only: `projects`, `project_take_ons`, `project_costs`, `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `companies`. | None. |
| GET /projects/{project_id}/commitments | `projects.finance.read` in the project's company. | Read-only: `projects`, `purchase_orders`, `purchase_order_lines`, `suppliers`, `chart_of_accounts`, `goods_receipts`, `goods_receipt_lines`, `supplier_invoices`, `supplier_invoice_lines`, `exchange_rates`, `companies`. Nothing is written (approving a purchase order posts nothing). | None. |
| GET /projects/{project_id}/billing | `projects.finance.read` in the project's company. | Read-only: `projects`, `project_take_ons`, `project_revenue`, `customer_invoices`, `customer_invoice_lines`, `customers`, `ledger_entries`, `chart_of_accounts`, `contracts`, `companies`. | None. |
| GET /projects/{project_id}/budgets | `projects.finance.read` in the project's company. | Read-only: `project_budgets`, `project_budget_lines`, `users`, `projects`. | None. |
| POST /projects/{project_id}/budgets | `projects.budgets.prepare` in the project's company (`FC`, `PROJECT_ACCOUNTANT`). The caller becomes the preparer and can never approve or reject it. | One transaction. Inserts one `project_budgets` row (`original`, `pending_approval`, `total_minor` = the sum of the lines) and one `project_budget_lines` row per category given (a zero amount is kept). The partial unique index `uq_project_budgets_project_id_budget_type_live` and the CHECKs and triggers of `DATABASE_DESIGN.md` 12.5 back the engine rules. | `project_budget.prepared`, `detail_json` `{project, total_minor}`. |
| POST /project-budgets/{budget_id}/approve | `projects.finance.approve` in the budget's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_project_budgets_approver_not_preparer`, engine, API and `allowed_actions`). | Sets `status` `approved` with `approved_by_user_id` and `approved_at` in one UPDATE (the trigger `total_matches_lines` refuses it if the total differs from the sum of the lines). The budget and its lines are frozen afterwards. Nothing is posted. | `project_budget.approved`, `detail_json` `{total_minor}`. |
| POST /project-budgets/{budget_id}/reject | `projects.finance.approve` in the budget's project's company; never the preparer. | Sets the budget `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted. | `project_budget.rejected`, `detail_json` `{reason}`. |
| GET /projects/{project_id}/take-on | `projects.finance.read` in the project's company. | Read-only: `project_take_ons`, `project_costs`, `project_revenue`, `users`, `projects`. | None. |
| POST /projects/{project_id}/take-on | `projects.take_on.prepare` in the project's company (`FC`, `PROJECT_ACCOUNTANT`). The caller becomes the preparer and can never approve or reject it. | One transaction. Inserts one `project_take_ons` row (`pending_approval`), one `project_costs` row per category given (zero amounts included) and, when `billed_minor` is above 0, one `project_revenue` row (kind `billed`). No `journal_headers`, `journal_lines` or `ledger_entries` row is written. | `project_take_on.prepared`, `detail_json` `{project, cost_minor, billed_minor}`. |
| POST /project-take-ons/{take_on_id}/approve | `projects.finance.approve` in the take-on's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_project_take_ons_approver_not_preparer`, engine, API and `allowed_actions`). | Sets `status` `approved` with `approved_by_user_id` and `approved_at`. The take-on and its lines are frozen. No journal is created. | `project_take_on.approved`, `detail_json` `{}` (no keys). |
| POST /project-take-ons/{take_on_id}/reject | `projects.finance.approve` in the take-on's project's company; never the preparer. | Sets the take-on `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted. | `project_take_on.rejected`, `detail_json` `{reason}`. |
| GET /projects/{project_id}/variations | `projects.finance.read` in the project's company. | Read-only: `project_variations`, `projects`, `contracts`, `users`, `companies`. | None. |
| POST /projects/{project_id}/variations | `projects.variations.prepare` in the project's company (`PROJECT_ACCOUNTANT`, `PROJECT_MANAGER`). The caller becomes the preparer and can never approve or reject it. | One transaction. Inserts one `project_variations` row (`pending_approval`, numbered from the highest existing number for the project plus one). The CHECKs and the triggers `number_matches_project` and `contract_matches_project` of `DATABASE_DESIGN.md` 12.5 apply. | `project_variation.prepared`, `detail_json` `{number, revenue_change_minor, cost_change_minor}`. |
| POST /project-variations/{variation_id}/approve | `projects.finance.approve` in the variation's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_project_variations_approver_not_preparer`, engine, API and `allowed_actions`). | Sets `status` `approved` with `approved_by_user_id` and `approved_at`; the row is frozen. Nothing is posted. | `project_variation.approved`, `detail_json` `{number}`. |
| POST /project-variations/{variation_id}/reject | `projects.finance.approve` in the variation's project's company; never the preparer. | Sets the variation `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted. | `project_variation.rejected`, `detail_json` `{reason}`. |
| GET /projects/{project_id}/forecasts | `projects.finance.read` in the project's company. | Read-only: `project_forecasts`, `project_forecast_lines`, `users`, `projects`. | None. |
| POST /projects/{project_id}/forecasts | `projects.forecasts.prepare` in the project's company (`PROJECT_ACCOUNTANT`, `PROJECT_MANAGER`). The caller becomes the preparer and can never approve or reject it. | One transaction. Inserts one `project_forecasts` row (`pending_approval`, snapshot columns NULL) and one `project_forecast_lines` row per category given. | `project_forecast.prepared`, `detail_json` `{project, uncommitted_minor}`. |
| POST /project-forecasts/{forecast_id}/approve | `projects.finance.approve` in the forecast's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_project_forecasts_approver_not_preparer`, engine, API and `allowed_actions`). | Sets `status` `approved`, `approved_by_user_id`, `approved_at` and the five snapshot columns in one UPDATE (CHECK `approved_has_snapshot`); the row and its lines are frozen afterwards. Nothing is posted. | `project_forecast.approved`, `detail_json` `{eac_minor, uncommitted_minor}`. |
| POST /project-forecasts/{forecast_id}/reject | `projects.finance.approve` in the forecast's project's company; never the preparer. | Sets the forecast `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted. | `project_forecast.rejected`, `detail_json` `{reason}`. |
| GET /work-in-progress | `projects.finance.read` in `company_id`. | Read-only: `work_in_progress`, `projects`, `financial_periods`, `companies`, `users`. | None. |
| POST /projects/{project_id}/wip | `projects.wip.prepare` in the project's company (`PROJECT_ACCOUNTANT`). The caller becomes the preparer and can never approve or reject it. | One transaction. Inserts one `work_in_progress` row (`pending_approval`, `journal_id` NULL). The trigger `period_matches_project` and the CHECKs (`position_equals_earned_less_billed`, non-negative amounts, percentage format) apply. No journal row is written. | `work_in_progress.prepared`, `detail_json` `{project, period, earned_revenue_minor, contract_position_minor}`. |
| GET /work-in-progress/{wip_id} | `projects.finance.read` in the valuation's project's company. | Read-only: `work_in_progress`, `projects`, `financial_periods`, `companies`, `users`. | None. |
| POST /work-in-progress/{wip_id}/approve | `projects.finance.approve` in the valuation's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_work_in_progress_approver_not_preparer`, engine, API and `allowed_actions`). | Sets `status` `approved` with `approved_by_user_id` and `approved_at`; the row is frozen. No journal is created. | `work_in_progress.approved`, `detail_json` `{}` (no keys). |
| POST /work-in-progress/{wip_id}/reject | `projects.finance.approve` in the valuation's project's company; never the preparer. | Sets the valuation `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted. | `work_in_progress.rejected`, `detail_json` `{reason}`. |
| GET /contracts/{contract_id}/retention | `projects.finance.read`, `projects.retention.prepare` or `contracts.read` in the contract's company. | Read-only: `contracts`, `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `project_retention`, `customer_invoices`, `customer_receipts`, `receipt_allocations`, `customers`, `projects`, `companies`. | None. |
| GET /retention | `projects.finance.read`, `projects.retention.prepare` or `contracts.read` in `company_id`. | Read-only: as `GET /contracts/{contract_id}/retention`, for every active contract of the company. | None. |
| POST /contracts/{contract_id}/retention-releases | `projects.retention.prepare` in the contract's company (`PROJECT_ACCOUNTANT`, `AR_OFFICER`). The caller becomes the preparer and can never approve or reject it. | One transaction. Inserts one `project_retention` row (`pending_approval`, `held_before_minor` and `release_minor` computed, `customer_invoice_id` NULL). The partial unique indexes on (`contract_id`, `certificate_type`) and on the release invoice number, the CHECKs and the trigger `contract_matches` apply. No invoice and no journal exist yet. | `project_retention.prepared`, `detail_json` `{contract_number, certificate_type, certificate_number, certificate_date, held_before_minor, release_minor, release_invoice_number}`. |
| GET /retention-releases/{release_id} | `projects.finance.read`, `projects.retention.prepare` or `contracts.read` in the release's company. | Read-only: `project_retention`, `customer_invoices`, `journal_headers`, `customer_receipts`, `receipt_allocations`, `contracts`, `customers`, `projects`, `users`. | None. |
| POST /retention-releases/{release_id}/approve | `projects.finance.approve` in the retention release's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_project_retention_approver_not_preparer`, engine, API and `allowed_actions`). | One transaction. The retention held at the certificate date is computed again: if it moved since the release was prepared the approval is refused (409 `retention_stale`, `detail.held_now_minor`, `detail.held_before_minor`: reject it and prepare it again). Then inserts the `customer_invoices` row (`retention_release`, gross = due = the release, retention 0; draft, submitted, approved), its one `customer_invoice_lines` row (line 1, account 1110, the project), the `journal_headers` row (source `ar_invoice`, `source_reference` the invoice number, numbered `AR-{UK|EU|ME}-YYYY-MM-NNNN` as on Day 3, posted), its two `journal_lines` and `ledger_entries`, and sets the release `posted` with `customer_invoice_id`, `approved_by_user_id` and `approved_at` (the trigger `posted_needs_release_invoice` checks the invoice). The release and its invoice are frozen. | `project_retention.approved` and `project_retention.posted`, each with `detail_json` `{contract_number, certificate_type, certificate_number, release_minor, invoice_number, journal_number}`; plus the Day 3 rows of an invoice and its posting (`customer_invoice.created`, `.submitted`, `.approved` and the three `journal.*` rows, section 11). |
| POST /retention-releases/{release_id}/reject | `projects.finance.approve` in the retention release's project's company; never the preparer. | Sets the retention release `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted. | `project_retention.rejected`, `detail_json` `{reason}`. |
| GET /reports/balance-sheet | `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored. Also the Day 6 retention schedule (`project_retention`, `contract_milestones`, read-only). | None. |
| GET /reports/cash-flow | `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored. | None. |
| GET /reports/drill | `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored. Plus the source documents named in `source_document` (supplier invoice, credit note, customer invoice, receipt, payroll run, expense claim), read-only. | None. |
| GET /reports/kpis | `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored. | None. |
| GET /reports/profit-and-loss | `reports.read` in the company; also `budgets.read` when `budget_id` is given (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored. With `budget_id` also `budgets` and `budget_lines`. | None. |
| GET /reports/trial-balance | `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored. | None. |
| GET /reports/project-profitability | `reports.projects.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`, `PROJECT_MANAGER`). A project manager gets 403 on every other report here. | Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored. Plus `projects`, `project_take_ons`, `project_budgets`, `project_forecasts`, `work_in_progress`, purchase orders (read by Day 6's engines). | None. |
| GET /exports | `reports.export` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `AUDITOR`). | Read-only: `report_runs`, `users`. | None. |
| GET /reports/{kind}/export | `reports.export` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `AUDITOR`) **and** the read permission of the kind: `reports.read` for trial-balance, profit-and-loss, balance-sheet and cash-flow; `budgets.read` for budget-variance; `reports.projects.read` for project-profitability; `forecasts.read` for forecast. | Writes one `report_runs` row (kind, parameters, format `csv`, the ledger fingerprint, the user and time; no figure) and one `audit_logs` row; reads the ledger as the screen does. Response headers `Content-Disposition`, `X-Report-Run-Id` and `X-Ledger-Fingerprint`. | `report_run.exported`, `detail_json` `{kind, format, management_account_id}`. |
| GET /management-accounts | `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `management_accounts`, `financial_periods`, `users`. | None. |
| POST /management-accounts | `management_accounts.prepare` in the company (`FC`, `FM`). | One transaction. Inserts one `management_accounts` row, status `draft`, preparer the caller. Stores no figure. | `management_account.created`, `detail_json` `{period, budget_id, forecast_version_id}`. |
| GET /management-accounts/{pack_id} | `reports.read` in the pack's company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `management_accounts`, `management_account_comments`, `budgets`, `budget_lines`, `forecast_versions`, `forecast_lines`, `ledger_entries` and the statement definitions. Nothing is written. | None. |
| PUT /management-accounts/{pack_id}/comments | `management_accounts.prepare` in the pack's company (`FC`, `FM`). | One transaction. Inserts, replaces or deletes `management_account_comments` rows of the pack. | `management_account.comments_set`, `detail_json` `{sections}`. |
| GET /management-accounts/{pack_id}/export | `reports.export` and `reports.read` in the pack's company (`GROUP_FD`, `FD`, `FC`, `FM`, `AUDITOR`). | Writes one `report_runs` row (kind `management-accounts`, format `zip`, linked to the pack) and one `audit_logs` row; reads the ledger as the pack does. | `report_run.exported`, `detail_json` `{kind, format, management_account_id}`. |
| POST /management-accounts/{pack_id}/issue | `management_accounts.issue` in the pack's company (`GROUP_FD`, `FD`, `FC`), and a user other than the preparer (database CHECK `ck_management_accounts_issuer_not_preparer`, engine, API and `allowed_actions`). | One transaction. Sets the pack `issued` with the issuer, time and `issued_fingerprint`; inserts one `report_runs` row (kind `management-accounts`, format `screen`, parameters `{pack_id, period, budget_id, forecast_version_id, event: issued}`). No journal is posted. | `management_account.issued`, `detail_json` `{ledger_fingerprint}`; and `report_run.generated`, `detail_json` `{kind, format, management_account_id}`. |
| POST /management-accounts/{pack_id}/return | `management_accounts.issue` in the pack's company (`GROUP_FD`, `FD`, `FC`). The preparer is not refused (backlog B8-P3-1). | One transaction. Sets the pack `returned` with who, when and the reason (CHECK `ck_management_accounts_returned_has_who_and_why`). | `management_account.returned`, `detail_json` `{reason}`. |
| POST /management-accounts/{pack_id}/submit | `management_accounts.prepare` in the pack's company (`FC`, `FM`). | One transaction. Sets the pack `in_review` with the submitter and time. | `management_account.submitted`, `detail_json` `{}`. |
| GET /budgets | `budgets.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `budgets`, `users`. | None. |
| POST /budgets | `budgets.manage` in the company (`FC`, `FM`). | One transaction. Inserts one `budgets` row, status `draft`. | `budget.created`, `detail_json` `{code, fiscal_year}`. |
| GET /budgets/{budget_id} | `budgets.read` in the budget's company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `budgets`, `budget_lines`, `chart_of_accounts`, `financial_periods`, `users`. | None. |
| POST /budgets/{budget_id}/approve | `budgets.approve` in the budget's company (`GROUP_FD`, `FD`), and a user other than the preparer (database CHECK `ck_budgets_approver_not_preparer`, engine, API and `allowed_actions`). | One transaction. Sets the budget `approved` with the approver and time. | `budget.approved`, `detail_json` `{}`. |
| POST /budgets/{budget_id}/import | `budgets.manage` in the budget's company (`FC`, `FM`). | One transaction. Replaces the `budget_lines` of the draft budget (all or nothing). | `budget.imported`, `detail_json` `{lines}` (not written for `validate_only`). |
| PUT /budgets/{budget_id}/lines | `budgets.manage` in the budget's company (`FC`, `FM`). | One transaction. Inserts, updates or deletes `budget_lines` of the draft budget. | `budget.lines_set`, `detail_json` `{changed, replace}`. |
| POST /budgets/{budget_id}/reject | `budgets.approve` in the budget's company (`GROUP_FD`, `FD`), and a user other than the preparer. | One transaction. Sets the budget `rejected` with who, when and the reason (CHECK `ck_budgets_rejected_has_who_and_why`). | `budget.rejected`, `detail_json` `{reason}`. |
| POST /budgets/{budget_id}/submit | `budgets.manage` in the budget's company (`FC`, `FM`). | One transaction. Sets the budget `submitted` with the submitter and time. | `budget.submitted`, `detail_json` `{}`. |
| GET /budget-variance | `budgets.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `budgets`, `budget_lines`, `ledger_entries`, `chart_of_accounts`, `financial_periods`, `report_lines`. | None. |
| GET /forecasts | `forecasts.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `forecast_versions`, `budgets`, `users`. | None. |
| POST /forecasts | `forecasts.manage` in the company (`FC`, `FM`). | One transaction. Inserts one `forecast_versions` row (draft) and its `forecast_lines` for the months after the actuals month. | `forecast_version.created`, `detail_json` `{code, base_budget_id, actuals_through}`. |
| GET /forecasts/{version_id} | `forecasts.read` in the version's company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `forecast_versions`, `forecast_lines`, `forecast_assumptions`, `budgets`, `budget_lines`, `ledger_entries`. | None. |
| POST /forecasts/{version_id}/approve | `forecasts.approve` in the version's company (`GROUP_FD`, `FD`), and a user other than the preparer (database CHECK `ck_forecast_versions_approver_not_preparer`, engine, API and `allowed_actions`). | One transaction. Sets the version `approved` with the approver and time. | `forecast_version.approved`, `detail_json` `{}`. |
| POST /forecasts/{version_id}/copy | `forecasts.manage` in the version's company (`FC`, `FM`). | One transaction. Inserts one `forecast_versions` row (draft, `copied_from_id` set) with its `forecast_lines` for the months after the actuals month. | `forecast_version.copied`, `detail_json` `{code, copied_from_id, actuals_through}`. |
| PUT /forecasts/{version_id}/lines | `forecasts.manage` in the version's company (`FC`, `FM`). | One transaction. Inserts, updates or deletes `forecast_lines` of the draft version. | `forecast_version.lines_set`, `detail_json` `{changed, replace}`. |
| POST /forecasts/{version_id}/reject | `forecasts.approve` in the version's company (`GROUP_FD`, `FD`), and a user other than the preparer. | One transaction. Sets the version `rejected` with who, when and the reason. | `forecast_version.rejected`, `detail_json` `{reason}`. |
| POST /forecasts/{version_id}/submit | `forecasts.manage` in the version's company (`FC`, `FM`). | One transaction. Sets the version `submitted` with the submitter and time. | `forecast_version.submitted`, `detail_json` `{}`. |
| GET /forecast-scenarios | `forecasts.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `forecast_scenarios`, `forecast_versions`, `users`. | None. |
| POST /forecast-scenarios | `forecasts.manage` in the company (`FC`, `FM`). | One transaction. Inserts one `forecast_scenarios` row. | `forecast_scenario.created`, `detail_json` `{code, base_version_id}`. |
| GET /forecast-scenarios/{scenario_id} | `forecasts.read` in the scenario's company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`). | Read-only: `forecast_scenarios`, `forecast_assumptions`, `forecast_versions`, `forecast_lines`, `ledger_entries`. Nothing is stored. | None. |
| PUT /forecast-scenarios/{scenario_id}/assumptions | `forecasts.manage` in the scenario's company (`FC`, `FM`). | One transaction. Replaces the scenario's `forecast_assumptions` rows. | `forecast_scenario.assumptions_set`, `detail_json` `{drivers}`. |
| POST /forecast-scenarios/{scenario_id}/create-version | `forecasts.manage` in the scenario's company (`FC`, `FM`). | One transaction. Copies the base version (a new `forecast_versions` row, draft, with its `forecast_lines`), overwrites the forecast months with the scenario's amounts and inserts the scenario's assumptions as `forecast_assumptions` owned by the new version. | `forecast_version.copied` (the copy of the base version) and `forecast_version.created_from_scenario`, `detail_json` `{scenario_id, scenario_code, base_version_id}`. |

Day 4 adds the 34 rows above (details in section 13) and changes the journal, ledger and approvals endpoints listed in 13.9: `POST /journals` and the workflow steps take the opening-balance permissions for `source: opening_balance`, journal lines and ledger entries carry `bank_ref`, and `GET /approvals` lists five more item types.

Day 5 adds the 28 rows above that follow the Day 4 rows (details in section 16, where the table's long cells are the nine PART 13 headings) and changes 50 existing operations listed in 16.11: payment batches, supplier and customer invoices and receipts carry the bank account and the carrying amount, the journal endpoints refuse the three new sources (409 `subledger_journal`), `GET /approvals` lists three more item types, `GET /currencies` gains `functional_for`, and `GET /exchange-rates` gains filters.

Day 6 adds the 33 rows that follow the Day 5 rows in this table (details in section 19, where each row is expanded under the nine PART 13 headings) and changes 7 existing operations listed in 19.11: `GET /projects` carries the project master data, `POST /contracts` and the two contract reads carry the billing basis and retention terms, `GET /approvals` lists six more item types, and `GET /debtor-ageing` and `GET /customers/{customer_id}/statement` reduce retention held by a retention release.

Day 8 adds the last 39 rows of this table (details in section 25, where each row is expanded under the nine PART 13 headings) and changes no existing operation.

Day 7 adds 47 rows (details in section 22, where each row is expanded under the nine PART 13 headings): `/employees` (6) and `/workforce`, `/payroll-rule-sets`, `/payroll-runs` (12), `/payslips/{run_id}/{employee_id}`, `/payroll-liabilities`, `/employee-loans`, `/expense-categories`, `/expense-claims` (8), `/expense-reimbursements` (5), `/expense-balances`, `/purchase-requisitions` (8) and `GET /timesheets/{timesheet_id}/cost-flow`. It changes 10 existing operations listed in 22.9: `GET /approvals` lists four more item types and the nine journal endpoints carry the new sources, the `employee` counterparty type and the `source_document` link.

## 7. Known limitations and open issues

Day 3 limits are listed in section 12, Day 4 limits in section 15, Day 5 limits in section 18, Day 6 limits in section 21, Day 7 limits in section 24 and Day 8 limits in section 27; the items below are from Days 1 and 2 and still stand unless section 12, 15, 18, 21, 24 or 27 says otherwise.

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
  `foreign_currency_not_supported` otherwise; Day 4's opening-balance journal is the one exception, 13.9); counterparty codes are free text with no reference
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

## 10. Day 3 endpoints: accounts payable, procurement, accounts receivable, contractors

Seventy-five endpoints under `/api/v1`, all requiring the session cookie. The accounting rules live in
`backend/app/engines/ap/`, `ar/`, `contractors/`, `fx_rates.py` and `numbering.py`; postings go through the
Day 2 ledger engine (`engines/ledger/subledger.py`). The API layer (`backend/app/api/{parties,timesheets,procurement,payables,receivables,approvals}.py`
and `backend/app/services/`) checks permissions per company, shapes the responses and owns the transaction. The OpenAPI file
has the same paths and schemas; this section adds the behaviour it cannot carry. Counts: 28 read endpoints and 47 that
write (create, update and workflow steps).

### 10.1 Conventions shared by every Day 3 endpoint

**Order of checks.** The first failing check decides the response:

1. No valid session: 401 `not_authenticated`, before request validation.
2. Request validation by the schema (types, bounds, patterns, unknown fields refused): 422 with FastAPI's list body (section 2).
3. Company and record: a record or company the caller cannot access is 404 `not_found`, identical to one that does not exist; a permission not held *in that company* is 403 `forbidden`.
4. Ownership and workflow guards in the service: only the preparer (creator, recorder) may edit, submit or cancel a draft (403 `forbidden`); the preparer cannot reject their own pending document (403 `segregation_of_duties`).
5. The engine: status (409 `invalid_status`), segregation of duties (403 `segregation_of_duties`), period (409 `period_not_open`), then the document rules (422 or 409 codes under each endpoint).

**Per-company permissions.** As Day 2: a permission is held in company X if a valid role assignment grants it for company X, or through a group-scope assignment (a role with `allows_group_scope`), which counts in every company. The only endpoint judged as "held anywhere" is `GET /exchange-rates`. `GET /approvals` needs only access to the company and filters by what the caller may decide.

**Transaction contract.** Every write runs in one transaction: success commits; any error rolls back everything, so a refused action leaves the document as it was. Posting a sub-ledger journal happens inside the same transaction as the document change, so a document is never approved without its journal, and a payment batch releases all its journals or none. A database IntegrityError that slips past the engine returns 409 `conflict` ("The change conflicts with existing data; reload and try again.").

**Statuses.** Documents move `draft` to `pending_approval` to `approved` (or `rejected`; `cancelled` from draft or rejected, and from pending for some types, see each endpoint). Payment batches add `released`. Timesheets are `submitted` then `approved`, `partially_approved` or `rejected`. Purchase orders add `cancelled` (the schema also allows `closed`, but no Day 3 workflow sets it). A document that is approved (released, for batches) is frozen by the database as well as the engine.

**Segregation of duties** (engine, API and database): invoice, credit note and purchase order approver is not the preparer; receipt approver is not the recorder; timesheet approver is the named approver of the assignment and not the recorder; self-bill preparer is not the timesheet approver; payment batch creator, approver and releaser are three different users (CHECK constraints on `payment_batches`); the journal's approver is not its preparer (`ck_journal_headers_approver_not_preparer` and the Day 3 `ck_journal_headers_approved_has_distinct_approver`).

**`allowed_actions`.** Every document response carries `allowed_actions`, computed on the server for the caller from status, per-company permission and segregation of duties (for example `edit`, `submit`, `cancel`, `approve`, `reject`, `release`, `create_credit_note`, `self_bill`, `record_goods_receipt`). The UI shows only these; the endpoints re-check everything. Each document also carries `journal`, `{id, journal_number}` or null.

**Posting.** A sub-ledger journal is validated by `validate_journal()` and then walked draft, pending approval, approved, posted inside the caller's transaction. It is numbered `AP-{UK|EU|ME}-YYYY-MM-NNNN` (invoices, credit notes, payments) or `AR-...` (invoices, receipts) from `journal_sequences`, and `source`, `source_reference` record the document. The journal's preparer is the document's preparer (a payment's creator), the approver and poster are the document's approver (the releaser posts a payment). If validation fails nothing is saved: 422 `journal_invalid` with `reasons` (and `imbalance_minor`), or 409 `period_not_open`. A rounding-residue line is added only when the converted lines differ by less than half a minor unit per foreign line (no bar journal needs it). Sub-ledger journals cannot be reversed through `POST /journals/{id}/reverse` (409 `subledger_journal`).

**Money, quantities, rates.** Amounts are integer `*_minor`; quantities and hours are integer hundredths (`*_centi`; 160.00 h is 16000; the schemas also accept `hours` strings with up to 2 dp); percentages are text with up to 2 dp (`"5"`, `"5.00"`); rates are 4 dp text. Line value is HALF_UP(quantity x unit price / 100). Foreign-currency documents use the rate of their document date from `exchange_rates` (same currency 1.0000; otherwise exact date or 422 `rate_not_found`, no nearest-date fallback). The rates are synthetic and are labelled so (`is_synthetic`). No float is accepted.

**Carrying amount and realised FX.** A document's stored functional carrying amount is the net functional amount its posted journal put on 1100, 1110 or 2100, rounding residue included. A payment or receipt clears each document at that carrying amount (adding a `Carrying amount adjustment` line when it differs from amount x rate) and books the difference between the carrying amount cleared and the functional amount paid or received to 7100: payable, carrying less paid; receivable, received less carrying; positive is a gain, shown as `gain`/`loss`/`none` in text. Foreign-currency documents are settled in full by one payment or receipt; part-settlement is allowed only for functional-currency documents.

**Document numbers.** The organisation issues `PO-UK-YYYY-NNNN`, `GRN-UK-YYYY-NNNN`, `PB-UK-YYYY-NNNN`, `PAY-UK-NNNN`, `INV-UK-NNNN`, `RCT-UK-NNNN`, `ASG-UK-YYYY-NNN`, `TS-UK-YYYY-NNNN`, `SB-UK-YYYY-NNNN` (prefix `UK`, `EU` or `ME` by company). A blank `number` is assigned as 1 + the highest used in that series, whatever its status; a supplied number must match the format, carry the document's year where the series has one, and be unused (422 `invalid_number`, 409 `number_in_use`). Supplier invoice and credit note numbers are the supplier's own (up to 40 characters); the duplicate check works on the normalised form (upper case, spaces, hyphens, slashes and dots removed).

**Lists.** Every list takes `company_id` (required), usually `status` and `search`, and `limit` (1 to 200, default 50) and `offset`; the response is `{items, total}`, newest document date first. `search` is up to 100 characters without control characters (422 `invalid_search`).

**Error envelope.** As section 2: `{"detail": {"code", "message", ...extra}}`. Extra keys sit beside `code` and `message` (for example `detail.lines` on `match_variance`, `detail.open_minor` on `credit_exceeds_open`, `detail.reasons` on `journal_invalid`).

**Common errors.** Each endpoint lists its own; these are shared.

| Status | `code` | When |
|---|---|---|
| 401 | `not_authenticated` | no live session |
| 403 | `forbidden` | permission not held in the record's company, or not the preparer on an owner-only action |
| 404 | `not_found` | the record or company does not exist or is not accessible |
| 409 | `invalid_status` | the action needs another status |
| 403 | `segregation_of_duties` | same person in two roles of one document |
| 409 | `period_not_open` | the GL date is in a closed or future period (also 422 `period_not_found` when no period contains it) |
| 422 | `journal_invalid` | the ledger engine refused the sub-ledger journal; nothing was saved |
| 409 | `conflict` | a database constraint refused the change |
| 422 | list body | request-schema violation |

### 10.2 Day 3 permission catalogue

Twenty-one permissions added by `backend/app/demo_data/day3_access.py`, judged per company. SYS_ADMIN and EMPLOYEE hold none; AUDITOR is read-only; PROJECT_MANAGER holds `timesheets.approve`, `contractors.read`, `procurement.grn.record` and `fx.rates.read` but not `ap.read`.

| Permission | Meaning | Granted to roles |
|---|---|---|
| `ap.read` | View suppliers, purchase orders, goods receipts, supplier invoices, credit notes and payment batches. | `GROUP_FD`, `FD`, `FC`, `FM`, `AP_OFFICER`, `TREASURY_ANALYST`, `PROJECT_ACCOUNTANT`, `AUDITOR` |
| `ap.suppliers.manage` | Create and edit suppliers. | `FM`, `AP_OFFICER` |
| `procurement.po.prepare` | Create, edit and submit purchase orders. | `FM`, `PROJECT_ACCOUNTANT`, `AP_OFFICER` |
| `procurement.po.approve` | Approve or reject purchase orders prepared by someone else. | `GROUP_FD`, `FD`, `FC`, `FM` |
| `procurement.grn.record` | Record goods receipts against approved purchase orders. | `AP_OFFICER`, `PROJECT_ACCOUNTANT`, `PROJECT_MANAGER` |
| `ap.invoices.prepare` | Create, edit and submit supplier invoices, credit notes and self-billed invoices. | `AP_OFFICER` |
| `ap.invoices.approve` | Approve or reject supplier invoices, credit notes and self-bills prepared by someone else. | `GROUP_FD`, `FD`, `FC`, `FM` |
| `ap.payments.prepare` | Propose and create payment batches. | `AP_OFFICER` |
| `ap.payments.approve` | Approve payment batches created by someone else. | `FD`, `FC`, `FM` |
| `ap.payments.release` | Release approved payment batches. | `GROUP_FD`, `FD`, `TREASURY_ANALYST` |
| `ar.read` | View customers, customer invoices, receipts, debtor ageing and statements. | `GROUP_FD`, `FD`, `FC`, `FM`, `AR_OFFICER`, `TREASURY_ANALYST`, `PROJECT_ACCOUNTANT`, `AUDITOR` |
| `ar.customers.manage` | Create and edit customers. | `FM`, `AR_OFFICER` |
| `ar.invoices.prepare` | Create, edit and submit customer invoices. | `AR_OFFICER`, `PROJECT_ACCOUNTANT` |
| `ar.invoices.approve` | Approve or reject customer invoices prepared by someone else. | `GROUP_FD`, `FD`, `FC`, `FM` |
| `ar.receipts.record` | Record and submit customer receipts with their allocations. | `AR_OFFICER`, `TREASURY_ANALYST` |
| `ar.receipts.approve` | Approve or reject customer receipts recorded by someone else. | `FD`, `FC`, `FM` |
| `contractors.read` | View contractors, assignments and timesheets. | `GROUP_FD`, `FD`, `FC`, `FM`, `AP_OFFICER`, `PROJECT_ACCOUNTANT`, `PROJECT_MANAGER`, `HR_PAYROLL`, `AUDITOR` |
| `contractors.manage` | Create and edit contractors and their assignments. | `FM`, `PROJECT_ACCOUNTANT`, `HR_PAYROLL` |
| `timesheets.record` | Record contractor timesheets as submitted. | `PROJECT_ACCOUNTANT`, `AP_OFFICER` |
| `timesheets.approve` | Approve or dispute hours on timesheets of assignments the user is named approver of. | `PROJECT_MANAGER`, `FM` |
| `fx.rates.read` | View exchange rates. | `GROUP_FD`, `FD`, `FC`, `FM`, `AP_OFFICER`, `AR_OFFICER`, `TREASURY_ANALYST`, `PROJECT_ACCOUNTANT`, `HR_PAYROLL`, `AUDITOR`, `PROJECT_MANAGER` |

In the demonstration data (MCUK) the bar journeys use: `hannah.doyle` (Project Accountant) and `james.holloway` (Finance Manager) for purchase orders; `michael.brennan` (Project Manager) for goods receipts and as named approver of ASG-UK-2026-031; `sophie.hartley` (AP Officer) to prepare invoices and self-bills and to create payment batches; `james.holloway` to approve invoices and self-bills; `richard.ashworth` (Financial Controller) to approve the payment batch and receipts; `harriet.lowe` (Treasury Analyst) to release; `emma.whitfield` (AR Officer) for customer invoices and receipts.

### 10.3 Day 3 schemas

Generated from the live OpenAPI components. Requests refuse unknown fields (422). Bounds are those of the schema; the engine may be stricter (stated per endpoint).

**Request schemas**

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `SupplierCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `SupplierCreate` | `code` | string (pattern `^SUP-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `SupplierCreate` | `name` | string (min length 1; max length 200) | yes |
| `SupplierCreate` | `country_code` | string (pattern `^[A-Z]{2}$`) | yes |
| `SupplierCreate` | `currency_code` | string (pattern `^[A-Z]{3}$`) | yes |
| `SupplierCreate` | `payment_terms_days` | integer (min 0; max 180) | yes |
| `SupplierCreate` | `supplier_type` | string (one of `materials`, `subcontractor`, `plant`, `services`, `utilities`, `other`) | no |
| `SupplierCreate` | `is_active` | boolean | no |
| `SupplierUpdate` | `company_id` | integer (min 1; max 2147483647) or null | no |
| `SupplierUpdate` | `code` | string (pattern `^SUP-[A-Z]{2}-[A-Z0-9]{2,12}$`) or null | no |
| `SupplierUpdate` | `name` | string (min length 1; max length 200) or null | no |
| `SupplierUpdate` | `country_code` | string (pattern `^[A-Z]{2}$`) or null | no |
| `SupplierUpdate` | `currency_code` | string (pattern `^[A-Z]{3}$`) or null | no |
| `SupplierUpdate` | `payment_terms_days` | integer (min 0; max 180) or null | no |
| `SupplierUpdate` | `supplier_type` | string (one of `materials`, `subcontractor`, `plant`, `services`, `utilities`, `other`) or null | no |
| `SupplierUpdate` | `is_active` | boolean or null | no |
| `CustomerCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `CustomerCreate` | `code` | string (pattern `^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `CustomerCreate` | `name` | string (min length 1; max length 200) | yes |
| `CustomerCreate` | `country_code` | string (pattern `^[A-Z]{2}$`) | yes |
| `CustomerCreate` | `currency_code` | string (pattern `^[A-Z]{3}$`) | yes |
| `CustomerCreate` | `payment_terms_days` | integer (min 0; max 180) | yes |
| `CustomerCreate` | `credit_limit_minor` | integer (min 0; max 10000000000000) or null | no |
| `CustomerCreate` | `is_active` | boolean | no |
| `CustomerUpdate` | `company_id` | integer (min 1; max 2147483647) or null | no |
| `CustomerUpdate` | `code` | string (pattern `^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$`) or null | no |
| `CustomerUpdate` | `name` | string (min length 1; max length 200) or null | no |
| `CustomerUpdate` | `country_code` | string (pattern `^[A-Z]{2}$`) or null | no |
| `CustomerUpdate` | `currency_code` | string (pattern `^[A-Z]{3}$`) or null | no |
| `CustomerUpdate` | `payment_terms_days` | integer (min 0; max 180) or null | no |
| `CustomerUpdate` | `credit_limit_minor` | integer (min 0; max 10000000000000) or null | no |
| `CustomerUpdate` | `is_active` | boolean or null | no |
| `ContractorCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `ContractorCreate` | `code` | string (pattern `^CON-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `ContractorCreate` | `name` | string (min length 1; max length 200) | yes |
| `ContractorCreate` | `contact_name` | string (min length 0; max length 100) or null | no |
| `ContractorCreate` | `engagement_type` | string (one of `limited_company`, `umbrella`, `sole_trader`) | yes |
| `ContractorCreate` | `currency_code` | string (pattern `^[A-Z]{3}$`) | yes |
| `ContractorCreate` | `payment_terms_days` | integer (min 0; max 180) | yes |
| `ContractorCreate` | `is_active` | boolean | no |
| `ContractorUpdate` | `company_id` | integer (min 1; max 2147483647) or null | no |
| `ContractorUpdate` | `code` | string (pattern `^CON-[A-Z]{2}-[A-Z0-9]{2,12}$`) or null | no |
| `ContractorUpdate` | `name` | string (min length 1; max length 200) or null | no |
| `ContractorUpdate` | `contact_name` | string (min length 0; max length 100) or null | no |
| `ContractorUpdate` | `engagement_type` | string (one of `limited_company`, `umbrella`, `sole_trader`) or null | no |
| `ContractorUpdate` | `currency_code` | string (pattern `^[A-Z]{3}$`) or null | no |
| `ContractorUpdate` | `payment_terms_days` | integer (min 0; max 180) or null | no |
| `ContractorUpdate` | `is_active` | boolean or null | no |
| `AssignmentCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `AssignmentCreate` | `contractor_code` | string (pattern `^CON-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `AssignmentCreate` | `project_code` | string (min length 1; max length 10) | yes |
| `AssignmentCreate` | `description` | string (min length 1; max length 200) | yes |
| `AssignmentCreate` | `start_date` | date | yes |
| `AssignmentCreate` | `end_date` | date | yes |
| `AssignmentCreate` | `hourly_rate_minor` | integer (min 1; max 10000000000000) | yes |
| `AssignmentCreate` | `currency_code` | string (pattern `^[A-Z]{3}$`) or null | no |
| `AssignmentCreate` | `approver_user_id` | integer (min 1; max 2147483647) or null | no |
| `AssignmentCreate` | `approver_username` | string (min length 1; max length 100) or null | no |
| `AssignmentCreate` | `assignment_number` | string (pattern `^ASG-[A-Z]{2}-[0-9]{4}-[0-9]{1,8}$`) or null | no |
| `AssignmentUpdate` | `description` | string (min length 1; max length 200) or null | no |
| `AssignmentUpdate` | `approver_user_id` | integer (min 1; max 2147483647) or null | no |
| `AssignmentUpdate` | `approver_username` | string (min length 1; max length 100) or null | no |
| `AssignmentUpdate` | `status` | string (one of `active`, `ended`) or null | no |
| `AssignmentUpdate` | `start_date` | date or null | no |
| `AssignmentUpdate` | `end_date` | date or null | no |
| `AssignmentUpdate` | `hourly_rate_minor` | integer (min 1; max 10000000000000) or null | no |
| `TimesheetCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `TimesheetCreate` | `assignment_id` | integer (min 1; max 2147483647) | yes |
| `TimesheetCreate` | `period_start` | date | yes |
| `TimesheetCreate` | `period_end` | date | yes |
| `TimesheetCreate` | `submitted_date` | date | yes |
| `TimesheetCreate` | `number` | string (min length 0; max length 50) or null | no |
| `TimesheetCreate` | `lines` | array of TimesheetLineInput | yes |
| `TimesheetLineInput` | `week_start` | date | yes |
| `TimesheetLineInput` | `hours` | string (pattern `^\d{1,3}(\.\d{1,2})?$`) or null | no |
| `TimesheetLineInput` | `hours_centi` | integer (min 1; max 16800) or null | no |
| `TimesheetApprove` | `lines` | array of ApprovedLineInput | yes |
| `TimesheetApprove` | `dispute_reason` | string (min length 3; max length 500) or null | no |
| `ApprovedLineInput` | `line_id` | integer (min 1; max 2147483647) | yes |
| `ApprovedLineInput` | `hours_approved` | string (pattern `^\d{1,3}(\.\d{1,2})?$`) or null | no |
| `ApprovedLineInput` | `hours_approved_centi` | integer (min 0; max 16800) or null | no |
| `SelfBillBody` | `invoice_date` | date | yes |
| `SelfBillBody` | `number` | string (min length 0; max length 50) or null | no |
| `PoCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `PoCreate` | `supplier_code` | string (pattern `^SUP-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `PoCreate` | `order_date` | date | yes |
| `PoCreate` | `expected_delivery_date` | date or null | no |
| `PoCreate` | `description` | string (min length 0; max length 500) or null | no |
| `PoCreate` | `number` | string (min length 0; max length 30) or null | no |
| `PoCreate` | `lines` | array of PoLineInput | yes |
| `PoUpdate` | `company_id` | integer (min 1; max 2147483647) or null | no |
| `PoUpdate` | `number` | string (min length 0; max length 30) or null | no |
| `PoUpdate` | `supplier_code` | string (pattern `^SUP-[A-Z]{2}-[A-Z0-9]{2,12}$`) or null | no |
| `PoUpdate` | `order_date` | date or null | no |
| `PoUpdate` | `expected_delivery_date` | date or null | no |
| `PoUpdate` | `description` | string (min length 0; max length 500) or null | no |
| `PoUpdate` | `lines` | array of PoLineInput or null | no |
| `PoLineInput` | `description` | string (min length 1; max length 200) | yes |
| `PoLineInput` | `account_code` | string (pattern `^[0-9]{4}$`) | yes |
| `PoLineInput` | `project_code` | string (min length 1; max length 10) or null | no |
| `PoLineInput` | `quantity_centi` | integer (min 1; max 10000000000) | yes |
| `PoLineInput` | `unit` | string (one of `tonne`, `m3`, `each`, `hour`, `day`, `lot`) | yes |
| `PoLineInput` | `unit_price_minor` | integer (min 1; max 10000000000000) | yes |
| `GoodsReceiptCreate` | `receipt_date` | date | yes |
| `GoodsReceiptCreate` | `number` | string (min length 0; max length 30) or null | no |
| `GoodsReceiptCreate` | `delivery_reference` | string (min length 0; max length 50) or null | no |
| `GoodsReceiptCreate` | `notes` | string (min length 0; max length 500) or null | no |
| `GoodsReceiptCreate` | `lines` | array of GoodsReceiptLineInput | yes |
| `GoodsReceiptLineInput` | `purchase_order_line_id` | integer (min 1; max 2147483647) or null | no |
| `GoodsReceiptLineInput` | `line_number` | integer (min 1; max 1000) or null | no |
| `GoodsReceiptLineInput` | `quantity_received_centi` | integer (min 1; max 10000000000) | yes |
| `SupplierInvoiceCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `SupplierInvoiceCreate` | `counterparty_code` | string (pattern `^SUP-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `SupplierInvoiceCreate` | `supplier_invoice_number` | string (min length 1; max length 40) | yes |
| `SupplierInvoiceCreate` | `invoice_date` | date | yes |
| `SupplierInvoiceCreate` | `due_date` | date or null | no |
| `SupplierInvoiceCreate` | `description` | string (min length 0; max length 500) or null | no |
| `SupplierInvoiceCreate` | `purchase_order_id` | integer (min 1; max 2147483647) or null | no |
| `SupplierInvoiceCreate` | `lines` | array of InvoiceLineInput | yes |
| `SupplierInvoiceUpdate` | `company_id` | integer (min 1; max 2147483647) or null | no |
| `SupplierInvoiceUpdate` | `counterparty_code` | string (pattern `^SUP-[A-Z]{2}-[A-Z0-9]{2,12}$`) or null | no |
| `SupplierInvoiceUpdate` | `supplier_invoice_number` | string (min length 1; max length 40) or null | no |
| `SupplierInvoiceUpdate` | `invoice_date` | date or null | no |
| `SupplierInvoiceUpdate` | `due_date` | date or null | no |
| `SupplierInvoiceUpdate` | `description` | string (min length 0; max length 500) or null | no |
| `SupplierInvoiceUpdate` | `purchase_order_id` | integer (min 1; max 2147483647) or null | no |
| `SupplierInvoiceUpdate` | `lines` | array of InvoiceLineInput or null | no |
| `InvoiceLineInput` | `description` | string (min length 1; max length 200) | yes |
| `InvoiceLineInput` | `account_code` | string (pattern `^[0-9]{4}$`) | yes |
| `InvoiceLineInput` | `project_code` | string (min length 1; max length 10) or null | no |
| `InvoiceLineInput` | `purchase_order_line_id` | integer (min 1; max 2147483647) or null | no |
| `InvoiceLineInput` | `quantity_centi` | integer (min 1; max 10000000000) or null | no |
| `InvoiceLineInput` | `unit_price_minor` | integer (min 1; max 10000000000000) or null | no |
| `InvoiceLineInput` | `amount_minor` | integer (min 1; max 10000000000000) or null | no |
| `CreditNoteCreate` | `supplier_invoice_id` | integer (min 1; max 2147483647) | yes |
| `CreditNoteCreate` | `credit_note_number` | string (min length 1; max length 40) | yes |
| `CreditNoteCreate` | `credit_note_date` | date | yes |
| `CreditNoteCreate` | `amount_minor` | integer (min 1; max 10000000000000) | yes |
| `CreditNoteCreate` | `reason` | string (min length 1; max length 500) | yes |
| `CreditNoteCreate` | `account_code` | string (pattern `^[0-9]{4}$`) or null | no |
| `CreditNoteCreate` | `project_code` | string (min length 1; max length 10) or null | no |
| `CreditNoteUpdate` | `supplier_invoice_id` | integer (min 1; max 2147483647) or null | no |
| `CreditNoteUpdate` | `credit_note_number` | string (min length 1; max length 40) or null | no |
| `CreditNoteUpdate` | `credit_note_date` | date or null | no |
| `CreditNoteUpdate` | `amount_minor` | integer (min 1; max 10000000000000) or null | no |
| `CreditNoteUpdate` | `reason` | string (min length 1; max length 500) or null | no |
| `CreditNoteUpdate` | `account_code` | string (pattern `^[0-9]{4}$`) or null | no |
| `CreditNoteUpdate` | `project_code` | string (min length 1; max length 10) or null | no |
| `PaymentBatchCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `PaymentBatchCreate` | `payment_date` | date | yes |
| `PaymentBatchCreate` | `bank_account_code` | string (pattern `^[0-9]{4}$`) | yes |
| `PaymentBatchCreate` | `number` | string (min length 0; max length 50) or null | no |
| `PaymentBatchCreate` | `payments` | array of PaymentInput | yes |
| `PaymentInput` | `counterparty_code` | string (pattern `^(SUP|CON)-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `PaymentInput` | `payment_number` | string (min length 0; max length 50) or null | no |
| `PaymentInput` | `invoice_ids` | array of integer (min 1; max 2147483647) | yes |
| `PaymentInput` | `credit_note_ids` | array of integer (min 1; max 2147483647) | no |
| `CustomerInvoiceCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `CustomerInvoiceCreate` | `customer_code` | string (pattern `^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `CustomerInvoiceCreate` | `invoice_date` | date | yes |
| `CustomerInvoiceCreate` | `due_date` | date or null | no |
| `CustomerInvoiceCreate` | `project_code` | string (min length 1; max length 10) or null | no |
| `CustomerInvoiceCreate` | `contract_reference` | string (min length 0; max length 50) or null | no |
| `CustomerInvoiceCreate` | `description` | string (min length 0; max length 500) or null | no |
| `CustomerInvoiceCreate` | `retention_rate` | string (pattern `^\d{1,2}(\.\d{1,2})?$`) | no |
| `CustomerInvoiceCreate` | `number` | string (min length 0; max length 30) or null | no |
| `CustomerInvoiceCreate` | `lines` | array of CustomerInvoiceLineInput | yes |
| `CustomerInvoiceUpdate` | `customer_code` | string (pattern `^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `CustomerInvoiceUpdate` | `invoice_date` | date | yes |
| `CustomerInvoiceUpdate` | `due_date` | date or null | no |
| `CustomerInvoiceUpdate` | `project_code` | string (min length 1; max length 10) or null | no |
| `CustomerInvoiceUpdate` | `contract_reference` | string (min length 0; max length 50) or null | no |
| `CustomerInvoiceUpdate` | `description` | string (min length 0; max length 500) or null | no |
| `CustomerInvoiceUpdate` | `retention_rate` | string (pattern `^\d{1,2}(\.\d{1,2})?$`) | no |
| `CustomerInvoiceUpdate` | `number` | string (min length 0; max length 30) or null | no |
| `CustomerInvoiceUpdate` | `company_id` | integer (min 1; max 2147483647) or null | no |
| `CustomerInvoiceUpdate` | `lines` | array of CustomerInvoiceLineInput | yes |
| `CustomerInvoiceLineInput` | `description` | string (min length 1; max length 200) | yes |
| `CustomerInvoiceLineInput` | `project_code` | string (min length 1; max length 10) | yes |
| `CustomerInvoiceLineInput` | `amount_minor` | integer (min 1; max 10000000000000) | yes |
| `CustomerReceiptCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `CustomerReceiptCreate` | `customer_code` | string (pattern `^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `CustomerReceiptCreate` | `receipt_date` | date | yes |
| `CustomerReceiptCreate` | `amount_minor` | integer (min 1; max 10000000000000) | yes |
| `CustomerReceiptCreate` | `currency_code` | string (pattern `^[A-Z]{3}$`) | yes |
| `CustomerReceiptCreate` | `payer_reference` | string (min length 1; max length 50) | yes |
| `CustomerReceiptCreate` | `number` | string (min length 0; max length 30) or null | no |
| `CustomerReceiptCreate` | `allocations` | array of AllocationInput | yes |
| `CustomerReceiptUpdate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `CustomerReceiptUpdate` | `customer_code` | string (pattern `^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `CustomerReceiptUpdate` | `receipt_date` | date | yes |
| `CustomerReceiptUpdate` | `amount_minor` | integer (min 1; max 10000000000000) | yes |
| `CustomerReceiptUpdate` | `currency_code` | string (pattern `^[A-Z]{3}$`) | yes |
| `CustomerReceiptUpdate` | `payer_reference` | string (min length 1; max length 50) | yes |
| `CustomerReceiptUpdate` | `number` | string (min length 0; max length 30) or null | no |
| `CustomerReceiptUpdate` | `allocations` | array of AllocationInput | yes |
| `AllocationInput` | `invoice_id` | integer (min 1; max 2147483647) | yes |
| `AllocationInput` | `amount_minor` | integer (min 1; max 10000000000000) | yes |
| `RejectBody` | `reason` | string (min length 3; max length 500) | yes |

**Response schemas** (fields of the top-level document; nested schemas such as `DimensionRef`, `UserRef`, `JournalLink`, `CounterpartyRef` are in `docs/api/openapi.json`)

| Schema | Field | Type | Always present |
|---|---|---|---|
| `Supplier` | `id` | integer | yes |
| `Supplier` | `company_id` | integer | yes |
| `Supplier` | `code` | string | yes |
| `Supplier` | `name` | string | yes |
| `Supplier` | `currency_code` | string | yes |
| `Supplier` | `payment_terms_days` | integer | yes |
| `Supplier` | `is_active` | boolean | yes |
| `Supplier` | `created_at` | string | yes |
| `Supplier` | `updated_at` | string | yes |
| `Supplier` | `allowed_actions` | array of string | yes |
| `Supplier` | `country_code` | string | yes |
| `Supplier` | `supplier_type` | string (one of `materials`, `subcontractor`, `plant`, `services`, `utilities`, `other`) | yes |
| `Supplier` | `open_documents` | array of OpenDocument | yes |
| `Supplier` | `balances` | array of CurrencyBalance | yes |
| `Customer` | `id` | integer | yes |
| `Customer` | `company_id` | integer | yes |
| `Customer` | `code` | string | yes |
| `Customer` | `name` | string | yes |
| `Customer` | `currency_code` | string | yes |
| `Customer` | `payment_terms_days` | integer | yes |
| `Customer` | `is_active` | boolean | yes |
| `Customer` | `created_at` | string | yes |
| `Customer` | `updated_at` | string | yes |
| `Customer` | `allowed_actions` | array of string | yes |
| `Customer` | `country_code` | string | yes |
| `Customer` | `credit_limit_minor` | integer or null | yes |
| `Customer` | `open_documents` | array of OpenDocument | yes |
| `Customer` | `balances` | array of CurrencyBalance | yes |
| `Contractor` | `id` | integer | yes |
| `Contractor` | `company_id` | integer | yes |
| `Contractor` | `code` | string | yes |
| `Contractor` | `name` | string | yes |
| `Contractor` | `currency_code` | string | yes |
| `Contractor` | `payment_terms_days` | integer | yes |
| `Contractor` | `is_active` | boolean | yes |
| `Contractor` | `created_at` | string | yes |
| `Contractor` | `updated_at` | string | yes |
| `Contractor` | `allowed_actions` | array of string | yes |
| `Contractor` | `contact_name` | string or null | yes |
| `Contractor` | `engagement_type` | string (one of `limited_company`, `umbrella`, `sole_trader`) | yes |
| `Contractor` | `assignments` | array of AssignmentSummary | yes |
| `Contractor` | `open_documents` | array of OpenDocument | yes |
| `Contractor` | `balances` | array of CurrencyBalance | yes |
| `AssignmentSummary` | `id` | integer | yes |
| `AssignmentSummary` | `company_id` | integer | yes |
| `AssignmentSummary` | `assignment_number` | string | yes |
| `AssignmentSummary` | `contractor` | DimensionRef | yes |
| `AssignmentSummary` | `project` | DimensionRef | yes |
| `AssignmentSummary` | `description` | string | yes |
| `AssignmentSummary` | `start_date` | date | yes |
| `AssignmentSummary` | `end_date` | date | yes |
| `AssignmentSummary` | `hourly_rate_minor` | integer | yes |
| `AssignmentSummary` | `currency_code` | string | yes |
| `AssignmentSummary` | `approver` | UserRef | yes |
| `AssignmentSummary` | `status` | string (one of `active`, `ended`) | yes |
| `AssignmentSummary` | `allowed_actions` | array of string | yes |
| `Timesheet` | `id` | integer | yes |
| `Timesheet` | `company_id` | integer | yes |
| `Timesheet` | `timesheet_number` | string | yes |
| `Timesheet` | `assignment` | TimesheetAssignment | yes |
| `Timesheet` | `period_start` | date | yes |
| `Timesheet` | `period_end` | date | yes |
| `Timesheet` | `submitted_date` | date | yes |
| `Timesheet` | `hours_submitted` | string | yes |
| `Timesheet` | `hours_submitted_centi` | integer | yes |
| `Timesheet` | `hours_approved` | string or null | yes |
| `Timesheet` | `hours_approved_centi` | integer or null | yes |
| `Timesheet` | `hours_disputed` | string or null | yes |
| `Timesheet` | `hours_disputed_centi` | integer or null | yes |
| `Timesheet` | `status` | string (one of `submitted`, `approved`, `partially_approved`, `rejected`) | yes |
| `Timesheet` | `currency_code` | string | yes |
| `Timesheet` | `submitted_value_minor` | integer | yes |
| `Timesheet` | `approved_payable_minor` | integer | yes |
| `Timesheet` | `disputed_value_minor` | integer | yes |
| `Timesheet` | `allowed_actions` | array of string (one of `approve`, `reject`, `self_bill`) | yes |
| `Timesheet` | `dispute_reason` | string or null | yes |
| `Timesheet` | `lines` | array of TimesheetLine | yes |
| `Timesheet` | `recorded_by` | UserRef | yes |
| `Timesheet` | `recorded_at` | string | yes |
| `Timesheet` | `approved_by` | UserRef or null | yes |
| `Timesheet` | `approved_at` | string or null | yes |
| `Timesheet` | `self_bill` | SelfBillRef or null | yes |
| `Timesheet` | `journal` | JournalLink or null | yes |
| `PurchaseOrder` | `id` | integer | yes |
| `PurchaseOrder` | `company_id` | integer | yes |
| `PurchaseOrder` | `po_number` | string | yes |
| `PurchaseOrder` | `supplier` | DimensionRef | yes |
| `PurchaseOrder` | `order_date` | date | yes |
| `PurchaseOrder` | `expected_delivery_date` | date or null | yes |
| `PurchaseOrder` | `currency_code` | string | yes |
| `PurchaseOrder` | `description` | string or null | yes |
| `PurchaseOrder` | `status` | string (one of `draft`, `pending_approval`, `approved`, `rejected`, `cancelled`, `closed`) | yes |
| `PurchaseOrder` | `total_minor` | integer | yes |
| `PurchaseOrder` | `open_minor` | integer | yes |
| `PurchaseOrder` | `prepared_by` | UserRef | yes |
| `PurchaseOrder` | `approved_by` | UserRef or null | yes |
| `PurchaseOrder` | `allowed_actions` | array of string (one of `edit`, `submit`, `approve`, `reject`, `cancel`, `record_goods_receipt`) | yes |
| `PurchaseOrder` | `lines` | array of PoLine | yes |
| `PurchaseOrder` | `totals` | PoTotals | yes |
| `PurchaseOrder` | `goods_receipts` | array of GoodsReceipt | yes |
| `PurchaseOrder` | `prepared_at` | string | yes |
| `PurchaseOrder` | `submitted_at` | string or null | yes |
| `PurchaseOrder` | `approved_at` | string or null | yes |
| `PurchaseOrder` | `rejected_by` | UserRef or null | yes |
| `PurchaseOrder` | `rejected_at` | string or null | yes |
| `PurchaseOrder` | `rejection_reason` | string or null | yes |
| `PurchaseOrder` | `cancelled_at` | string or null | yes |
| `GoodsReceipt` | `id` | integer | yes |
| `GoodsReceipt` | `company_id` | integer | yes |
| `GoodsReceipt` | `grn_number` | string | yes |
| `GoodsReceipt` | `purchase_order_id` | integer | yes |
| `GoodsReceipt` | `po_number` | string | yes |
| `GoodsReceipt` | `received_date` | date | yes |
| `GoodsReceipt` | `received_by` | UserRef | yes |
| `GoodsReceipt` | `delivery_reference` | string or null | yes |
| `GoodsReceipt` | `notes` | string or null | yes |
| `GoodsReceipt` | `created_at` | string | yes |
| `GoodsReceipt` | `lines` | array of GoodsReceiptLine | yes |
| `SupplierInvoice` | `id` | integer | yes |
| `SupplierInvoice` | `company_id` | integer | yes |
| `SupplierInvoice` | `invoice_type` | string (one of `standard`, `self_billed`) | yes |
| `SupplierInvoice` | `supplier_invoice_number` | string | yes |
| `SupplierInvoice` | `counterparty` | CounterpartyRef | yes |
| `SupplierInvoice` | `invoice_date` | date | yes |
| `SupplierInvoice` | `due_date` | date | yes |
| `SupplierInvoice` | `currency_code` | string | yes |
| `SupplierInvoice` | `exchange_rate` | string | yes |
| `SupplierInvoice` | `total_minor` | integer | yes |
| `SupplierInvoice` | `functional_total_minor` | integer | yes |
| `SupplierInvoice` | `status` | string (one of `draft`, `pending_approval`, `approved`, `rejected`, `cancelled`) | yes |
| `SupplierInvoice` | `match_status` | string (one of `matched`, `variance`, `not_required`) | yes |
| `SupplierInvoice` | `open_minor` | integer | yes |
| `SupplierInvoice` | `payment_status` | string (one of `unpaid`, `in_batch`, `paid`, `credited`) | yes |
| `SupplierInvoice` | `journal` | JournalLink or null | yes |
| `SupplierInvoice` | `prepared_by` | UserRef | yes |
| `SupplierInvoice` | `approved_by` | UserRef or null | yes |
| `SupplierInvoice` | `allowed_actions` | array of string (one of `edit`, `submit`, `approve`, `reject`, `cancel`, `create_credit_note`) | yes |
| `SupplierInvoice` | `description` | string or null | yes |
| `SupplierInvoice` | `purchase_order` | DocRef or null | yes |
| `SupplierInvoice` | `timesheet` | DocRef or null | yes |
| `SupplierInvoice` | `match` | Match | yes |
| `SupplierInvoice` | `possible_duplicate_of` | PossibleDuplicate or null | yes |
| `SupplierInvoice` | `lines` | array of InvoiceLine | yes |
| `SupplierInvoice` | `credit_notes` | array of InvoiceCreditNote | yes |
| `SupplierInvoice` | `payments` | array of InvoicePayment | yes |
| `SupplierInvoice` | `balance` | InvoiceBalance | yes |
| `SupplierInvoice` | `prepared_at` | string | yes |
| `SupplierInvoice` | `submitted_at` | string or null | yes |
| `SupplierInvoice` | `approved_at` | string or null | yes |
| `SupplierInvoice` | `rejected_by` | UserRef or null | yes |
| `SupplierInvoice` | `rejected_at` | string or null | yes |
| `SupplierInvoice` | `rejection_reason` | string or null | yes |
| `SupplierInvoice` | `cancelled_at` | string or null | yes |
| `SupplierCreditNote` | `id` | integer | yes |
| `SupplierCreditNote` | `company_id` | integer | yes |
| `SupplierCreditNote` | `credit_note_number` | string | yes |
| `SupplierCreditNote` | `counterparty` | CounterpartyRef | yes |
| `SupplierCreditNote` | `supplier_invoice` | DocRef | yes |
| `SupplierCreditNote` | `credit_note_date` | date | yes |
| `SupplierCreditNote` | `currency_code` | string | yes |
| `SupplierCreditNote` | `exchange_rate` | string | yes |
| `SupplierCreditNote` | `amount_minor` | integer | yes |
| `SupplierCreditNote` | `functional_amount_minor` | integer | yes |
| `SupplierCreditNote` | `status` | string (one of `draft`, `pending_approval`, `approved`, `rejected`, `cancelled`) | yes |
| `SupplierCreditNote` | `journal` | JournalLink or null | yes |
| `SupplierCreditNote` | `prepared_by` | UserRef | yes |
| `SupplierCreditNote` | `approved_by` | UserRef or null | yes |
| `SupplierCreditNote` | `allowed_actions` | array of string (one of `edit`, `submit`, `approve`, `reject`) | yes |
| `SupplierCreditNote` | `account` | DimensionRef | yes |
| `SupplierCreditNote` | `project` | DimensionRef or null | yes |
| `SupplierCreditNote` | `reason` | string | yes |
| `SupplierCreditNote` | `prepared_at` | string | yes |
| `SupplierCreditNote` | `submitted_at` | string or null | yes |
| `SupplierCreditNote` | `approved_at` | string or null | yes |
| `SupplierCreditNote` | `rejected_by` | UserRef or null | yes |
| `SupplierCreditNote` | `rejected_at` | string or null | yes |
| `SupplierCreditNote` | `rejection_reason` | string or null | yes |
| `PaymentBatch` | `id` | integer | yes |
| `PaymentBatch` | `company_id` | integer | yes |
| `PaymentBatch` | `batch_number` | string | yes |
| `PaymentBatch` | `payment_date` | date | yes |
| `PaymentBatch` | `bank_account_code` | string | yes |
| `PaymentBatch` | `currency_code` | string | yes |
| `PaymentBatch` | `status` | string (one of `draft`, `pending_approval`, `approved`, `released`, `rejected`, `cancelled`) | yes |
| `PaymentBatch` | `payment_count` | integer | yes |
| `PaymentBatch` | `total_functional_minor` | integer | yes |
| `PaymentBatch` | `created_by` | UserRef | yes |
| `PaymentBatch` | `approved_by` | UserRef or null | yes |
| `PaymentBatch` | `released_by` | UserRef or null | yes |
| `PaymentBatch` | `allowed_actions` | array of string (one of `submit`, `approve`, `reject`, `release`, `cancel`) | yes |
| `PaymentBatch` | `payments` | array of BatchPayment | yes |
| `PaymentBatch` | `total_realised_fx_minor` | integer | yes |
| `PaymentBatch` | `created_at` | string | yes |
| `PaymentBatch` | `submitted_at` | string or null | yes |
| `PaymentBatch` | `approved_at` | string or null | yes |
| `PaymentBatch` | `released_at` | string or null | yes |
| `PaymentBatch` | `rejected_by` | UserRef or null | yes |
| `PaymentBatch` | `rejected_at` | string or null | yes |
| `PaymentBatch` | `rejection_reason` | string or null | yes |
| `PaymentBatch` | `cancelled_at` | string or null | yes |
| `PaymentProposal` | `company_id` | integer | yes |
| `PaymentProposal` | `payment_date` | date | yes |
| `PaymentProposal` | `due_by` | date | yes |
| `PaymentProposal` | `functional_currency` | string | yes |
| `PaymentProposal` | `payments` | array of ProposedPayment | yes |
| `PaymentProposal` | `total_functional_minor` | integer | yes |
| `PaymentProposal` | `total_realised_fx_minor` | integer | yes |
| `CustomerInvoice` | `id` | integer | yes |
| `CustomerInvoice` | `company_id` | integer | yes |
| `CustomerInvoice` | `invoice_number` | string | yes |
| `CustomerInvoice` | `customer` | DimensionRef | yes |
| `CustomerInvoice` | `project` | DimensionRef or null | yes |
| `CustomerInvoice` | `contract_reference` | string or null | yes |
| `CustomerInvoice` | `invoice_date` | date | yes |
| `CustomerInvoice` | `due_date` | date | yes |
| `CustomerInvoice` | `currency_code` | string | yes |
| `CustomerInvoice` | `exchange_rate` | string | yes |
| `CustomerInvoice` | `gross_minor` | integer | yes |
| `CustomerInvoice` | `retention_rate` | string | yes |
| `CustomerInvoice` | `retention_minor` | integer | yes |
| `CustomerInvoice` | `amount_due_minor` | integer | yes |
| `CustomerInvoice` | `received_minor` | integer | yes |
| `CustomerInvoice` | `outstanding_minor` | integer | yes |
| `CustomerInvoice` | `retention_held_minor` | integer | yes |
| `CustomerInvoice` | `status` | string (one of `draft`, `pending_approval`, `approved`, `rejected`, `cancelled`) | yes |
| `CustomerInvoice` | `journal` | JournalLink or null | yes |
| `CustomerInvoice` | `prepared_by` | UserRef | yes |
| `CustomerInvoice` | `approved_by` | UserRef or null | yes |
| `CustomerInvoice` | `allowed_actions` | array of string (one of `edit`, `submit`, `approve`, `reject`, `cancel`) | yes |
| `CustomerInvoice` | `description` | string or null | yes |
| `CustomerInvoice` | `functional_gross_minor` | integer | yes |
| `CustomerInvoice` | `functional_retention_minor` | integer | yes |
| `CustomerInvoice` | `functional_amount_due_minor` | integer | yes |
| `CustomerInvoice` | `outstanding_functional_minor` | integer | yes |
| `CustomerInvoice` | `lines` | array of CustomerInvoiceLine | yes |
| `CustomerInvoice` | `receipts` | array of InvoiceReceipt | yes |
| `CustomerInvoice` | `prepared_at` | string | yes |
| `CustomerInvoice` | `submitted_at` | string or null | yes |
| `CustomerInvoice` | `approved_at` | string or null | yes |
| `CustomerInvoice` | `rejected_by` | UserRef or null | yes |
| `CustomerInvoice` | `rejected_at` | string or null | yes |
| `CustomerInvoice` | `rejection_reason` | string or null | yes |
| `CustomerInvoice` | `cancelled_at` | string or null | yes |
| `CustomerReceipt` | `id` | integer | yes |
| `CustomerReceipt` | `company_id` | integer | yes |
| `CustomerReceipt` | `receipt_number` | string | yes |
| `CustomerReceipt` | `customer` | DimensionRef | yes |
| `CustomerReceipt` | `receipt_date` | date | yes |
| `CustomerReceipt` | `currency_code` | string | yes |
| `CustomerReceipt` | `amount_minor` | integer | yes |
| `CustomerReceipt` | `payer_reference` | string | yes |
| `CustomerReceipt` | `status` | string (one of `draft`, `pending_approval`, `approved`, `rejected`) | yes |
| `CustomerReceipt` | `journal` | JournalLink or null | yes |
| `CustomerReceipt` | `recorded_by` | UserRef | yes |
| `CustomerReceipt` | `approved_by` | UserRef or null | yes |
| `CustomerReceipt` | `allowed_actions` | array of string (one of `edit`, `submit`, `approve`, `reject`) | yes |
| `CustomerReceipt` | `bank_account_code` | string | yes |
| `CustomerReceipt` | `receipt_rate` | string | yes |
| `CustomerReceipt` | `functional_amount_minor` | integer | yes |
| `CustomerReceipt` | `carrying_amount_minor` | integer | yes |
| `CustomerReceipt` | `realised_fx_minor` | integer | yes |
| `CustomerReceipt` | `realised_fx_direction` | string (one of `gain`, `loss`, `none`) | yes |
| `CustomerReceipt` | `allocations` | array of ReceiptAllocation | yes |
| `CustomerReceipt` | `recorded_at` | string | yes |
| `CustomerReceipt` | `submitted_at` | string or null | yes |
| `CustomerReceipt` | `approved_at` | string or null | yes |
| `CustomerReceipt` | `rejected_by` | UserRef or null | yes |
| `CustomerReceipt` | `rejected_at` | string or null | yes |
| `CustomerReceipt` | `rejection_reason` | string or null | yes |
| `CustomerStatement` | `customer_id` | integer | yes |
| `CustomerStatement` | `customer_code` | string | yes |
| `CustomerStatement` | `customer_name` | string | yes |
| `CustomerStatement` | `currency_code` | string | yes |
| `CustomerStatement` | `date_from` | date | yes |
| `CustomerStatement` | `date_to` | date | yes |
| `CustomerStatement` | `opening_balance_minor` | integer | yes |
| `CustomerStatement` | `entries` | array of StatementEntry | yes |
| `CustomerStatement` | `closing_balance_minor` | integer | yes |
| `CustomerStatement` | `retention_held_minor` | integer | yes |
| `DebtorAgeing` | `company_id` | integer | yes |
| `DebtorAgeing` | `as_at` | date | yes |
| `DebtorAgeing` | `functional_currency` | string | yes |
| `DebtorAgeing` | `buckets` | array of string (one of `not_due`, `1_30`, `31_60`, `61_90`, `over_90`) | yes |
| `DebtorAgeing` | `customers` | array of AgeingCustomer | yes |
| `DebtorAgeing` | `bucket_totals_functional_minor` | object | yes |
| `DebtorAgeing` | `outstanding_functional_minor` | integer | yes |
| `DebtorAgeing` | `retention_held_functional_minor` | integer | yes |
| `DebtorAgeing` | `retention_note` | string | yes |
| `ApprovalQueue` | `company_id` | integer | yes |
| `ApprovalQueue` | `items` | array of ApprovalItem | yes |
| `ApprovalQueue` | `total` | integer | yes |
| `ExchangeRate` | `id` | integer | yes |
| `ExchangeRate` | `from_currency` | string | yes |
| `ExchangeRate` | `to_currency` | string | yes |
| `ExchangeRate` | `rate_date` | date | yes |
| `ExchangeRate` | `rate` | string | yes |
| `ExchangeRate` | `rate_type` | string | yes |
| `ExchangeRate` | `source` | string | yes |
| `ExchangeRate` | `is_synthetic` | boolean | yes |
| `Match` | `status` | string (one of `matched`, `variance`, `not_required`) | yes |
| `Match` | `lines` | array of MatchLine | yes |
| `MatchLine` | `line_number` | integer | yes |
| `MatchLine` | `purchase_order_line_id` | integer or null | yes |
| `MatchLine` | `po_line_number` | integer or null | no |
| `MatchLine` | `reason` | string or null | no |
| `MatchLine` | `ordered_centi` | integer or null | no |
| `MatchLine` | `received_centi` | integer or null | no |
| `MatchLine` | `already_invoiced_centi` | integer or null | no |
| `MatchLine` | `invoiced_centi` | integer or null | no |
| `MatchLine` | `po_unit_price_minor` | integer or null | no |
| `MatchLine` | `invoice_unit_price_minor` | integer or null | no |
| `MatchLine` | `quantity_variance_centi` | integer or null | no |
| `MatchLine` | `price_variance_minor` | integer or null | no |
| `MatchLine` | `value_variance_minor` | integer or null | no |
| `MatchLine` | `variance` | boolean | yes |

### 10.4 Exchange rates

#### GET /api/v1/exchange-rates

- **Method:** GET. Success status: 200.
- **Purpose:** List the synthetic exchange rates (functional currency per 1 unit of transaction currency, 4 dp text), newest rate date first. (Day 5 adds the `rate_type` and `source` filters and the `rate_type`, `source` and `created_by` fields, moves the route to the FX router and adds `POST /exchange-rates`: 16.4 and 16.11.)
- **Request schema:** Query: `from`: string (pattern `^[A-Z]{3}$`) or null; `to`: string (pattern `^[A-Z]{3}$`) or null; `date_from`: date or null; `date_to`: date or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `ExchangeRatePage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** `from` and `to` are three upper-case letters; `date_from` and `date_to` are dates from 2000-01-01 to 2100-12-31; `date_from` after `date_to` is 422 `invalid_date_range`. Day 3 holds the eight EURGBP rows of the bar, all with `is_synthetic` true and source `synthetic_bar`.
- **Permissions:** `fx.rates.read`, judged as held anywhere (the rates are group-wide reference data, so there is no company parameter).
- **Error handling:** 401 `not_authenticated`; 403 `forbidden`; 422 `invalid_date_range`; 422 list body.
- **Database effects:** Read-only: `exchange_rates`.
- **Audit effects:** None.


### 10.5 Suppliers

#### GET /api/v1/suppliers

- **Method:** GET. Success status: 200.
- **Purpose:** List the suppliers of one company by name.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `active`, `inactive`) or null; `search`: string (max length 100) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `SupplierPage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** `company_id` required; `status` is `active` or `inactive`; `search` (up to 100 characters, no control characters: 422 `invalid_search`) matches code or name case-insensitively.
- **Permissions:** `ap.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_search`.
- **Database effects:** Read-only: `suppliers`.
- **Audit effects:** None.

#### POST /api/v1/suppliers

- **Method:** POST. Success status: 201.
- **Purpose:** Create a supplier. The code is the journal counterparty code and is unique across the whole group.
- **Request schema:** Body: `SupplierCreate` (section 10.3).
- **Response schema:** 201 `Supplier`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Schema: code `SUP-{CC}-{X}`, country two letters, currency three letters, payment terms 0 to 180, type one of the six. Engine: 409 `duplicate_code` (group-wide), 409 `duplicate_name` (per company), 422 `unknown_currency`, `inactive_currency`, `invalid_country`, `invalid_supplier_type`, `invalid_text`, `invalid_amount`.
- **Permissions:** `ap.suppliers.manage` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `duplicate_code`, `duplicate_name`; 422 as listed under validation.
- **Database effects:** Inserts one `suppliers` row (`is_active` true unless sent) and one `audit_logs` row.
- **Audit effects:** `supplier.created`, `detail_json` `{code, name}`.

#### GET /api/v1/suppliers/{supplier_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One supplier with its open documents and its open balance per currency.
- **Request schema:** Path: `supplier_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Supplier`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Path id only.
- **Permissions:** `ap.read` in the supplier's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `suppliers`, `supplier_invoices`, `supplier_credit_notes`, `supplier_payments`, `payment_batch_lines`.
- **Audit effects:** None.

#### PUT /api/v1/suppliers/{supplier_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Partial update of name, country, currency, terms, type or the active flag.
- **Request schema:** Body: `SupplierUpdate` (section 10.3). Path: `supplier_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Supplier`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** `company_id` and `code` may be echoed but not changed (422 `immutable_field`). The currency cannot change once documents exist (409 `currency_locked`). A new name must be unique in the company (409 `duplicate_name`). Same field rules as create.
- **Permissions:** `ap.suppliers.manage` in the supplier's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `currency_locked`, `duplicate_name`; 422 `immutable_field` and the create rules.
- **Database effects:** Updates the `suppliers` row (`updated_at`) and inserts one `audit_logs` row.
- **Audit effects:** `supplier.updated`, `detail_json` `{changed: {...}}` with the changed fields.


### 10.6 Customers and statements

#### GET /api/v1/customers

- **Method:** GET. Success status: 200.
- **Purpose:** List the customers of one company by name.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `active`, `inactive`) or null; `search`: string (max length 100) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `CustomerPage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** As GET /suppliers.
- **Permissions:** `ar.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_search`.
- **Database effects:** Read-only: `customers`.
- **Audit effects:** None.

#### POST /api/v1/customers

- **Method:** POST. Success status: 201.
- **Purpose:** Create a customer (code `CUS-{CC}-{X}`, unique group-wide).
- **Request schema:** Body: `CustomerCreate` (section 10.3).
- **Response schema:** 201 `Customer`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Schema as supplier plus optional `credit_limit_minor` (0 to 10^13; recorded only, no Day 3 control uses it). Engine: 409 `code_in_use`, 409 `name_in_use`, 422 `unknown_currency`, `invalid_country`, `invalid_text`, `invalid_amount`.
- **Permissions:** `ar.customers.manage` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `code_in_use`, `name_in_use`; 422 as listed.
- **Database effects:** Inserts one `customers` row and one `audit_logs` row.
- **Audit effects:** `customer.created`, `detail_json` `{code, name}`.

#### GET /api/v1/customers/{customer_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One customer with open invoices, outstanding amount and retention held per currency.
- **Request schema:** Path: `customer_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Customer`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Path id only.
- **Permissions:** `ar.read` in the customer's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `customers`, `customer_invoices`, `customer_receipts`, `receipt_allocations`.
- **Audit effects:** None.

#### PUT /api/v1/customers/{customer_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Partial update of a customer; code and company are fixed.
- **Request schema:** Body: `CustomerUpdate` (section 10.3). Path: `customer_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Customer`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** 422 `immutable_field` for a changed code or company; 409 `currency_locked` once invoices exist; 409 `name_in_use`.
- **Permissions:** `ar.customers.manage` in the customer's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `currency_locked`, `name_in_use`; 422 `immutable_field`.
- **Database effects:** Updates `customers`, inserts one `audit_logs` row.
- **Audit effects:** `customer.updated`, `detail_json` the changed fields.

#### GET /api/v1/customers/{customer_id}/statement

- **Method:** GET. Success status: 200.
- **Purpose:** Customer statement: opening balance, approved invoices (debit: amount due) and receipts (credit) in the date range with a running balance, the closing balance, and retention held (shown separately, not in the balance).
- **Request schema:** Query: `date_from`: date or null; `date_to`: date or null. Path: `customer_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerStatement`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** `date_from` and `date_to` optional dates; default `date_to` is the demo date and default `date_from` is 1 January of the `date_to` year; `date_from` after `date_to` is 422 `invalid_date_range`.
- **Permissions:** `ar.read` in the customer's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_date_range`.
- **Database effects:** Read-only: `customers`, `customer_invoices`, `customer_receipts`, `receipt_allocations`, `system_settings` (demo date). Computed on request; no snapshot table exists.
- **Audit effects:** None.


### 10.7 Contractors and assignments

#### GET /api/v1/contractors

- **Method:** GET. Success status: 200.
- **Purpose:** List the contractors of one company by name.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `active`, `inactive`) or null; `search`: string (max length 100) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `ContractorPage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** As GET /suppliers.
- **Permissions:** `contractors.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_search`.
- **Database effects:** Read-only: `contractors`.
- **Audit effects:** None.

#### POST /api/v1/contractors

- **Method:** POST. Success status: 201.
- **Purpose:** Create a contractor (code `CON-{CC}-{X}`, unique group-wide).
- **Request schema:** Body: `ContractorCreate` (section 10.3).
- **Response schema:** 201 `Contractor`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Schema as supplier with `engagement_type` one of `limited_company`, `umbrella`, `sole_trader` and optional `contact_name`. Engine: 409 `code_in_use`, 422 `invalid_engagement_type`, `unknown_currency`, `invalid_text`.
- **Permissions:** `contractors.manage` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `code_in_use`; 422 as listed.
- **Database effects:** Inserts one `contractors` row and one `audit_logs` row.
- **Audit effects:** `contractor.created`, `detail_json` `{code}`.

#### GET /api/v1/contractors/{contractor_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One contractor with assignments, open self-bills and open balance.
- **Request schema:** Path: `contractor_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Contractor`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Path id only.
- **Permissions:** `contractors.read` in the contractor's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `contractors`, `contractor_assignments`, `supplier_invoices`.
- **Audit effects:** None.

#### PUT /api/v1/contractors/{contractor_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Partial update of a contractor; code and company are fixed.
- **Request schema:** Body: `ContractorUpdate` (section 10.3). Path: `contractor_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Contractor`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** 422 `immutable_field` for a changed code or company; 409 `currency_locked` once documents exist.
- **Permissions:** `contractors.manage` in the contractor's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `currency_locked`; 422 `immutable_field`.
- **Database effects:** Updates `contractors`, inserts one `audit_logs` row.
- **Audit effects:** `contractor.updated`, `detail_json` the changed fields.

#### GET /api/v1/contractor-assignments

- **Method:** GET. Success status: 200.
- **Purpose:** List assignments of one company, newest start first.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `active`, `ended`) or null; `search`: string (max length 100) or null; `contractor_id`: integer (min 1; max 2147483647) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `AssignmentPage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** `status` is `active` or `ended`; `contractor_id` filters; `search` as GET /suppliers.
- **Permissions:** `contractors.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_search`.
- **Database effects:** Read-only: `contractor_assignments`.
- **Audit effects:** None.

#### POST /api/v1/contractor-assignments

- **Method:** POST. Success status: 201.
- **Purpose:** Assign a contractor to a project at an hourly rate between two dates, naming the user who approves their timesheets.
- **Request schema:** Body: `AssignmentCreate` (section 10.3).
- **Response schema:** 201 `AssignmentSummary`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** `contractor_code` must exist in the company and be active (422 `unknown_contractor`, `contractor_inactive`); `project_code` must be a project of the company (422 `unknown_project`); `end_date` not before `start_date` (422 `invalid_dates`); optional `currency_code` must equal the contractor's (422 `currency_mismatch`); the approver is given as `approver_user_id` or `approver_username` and must hold `timesheets.approve` in the company (422 `unknown_approver`, `invalid_approver`, `approver_lacks_permission`); optional `assignment_number` must match `ASG-{CC}-{YYYY}-{NNN}` and be unused (422 `invalid_number`, 409 `number_in_use`), otherwise the next number is assigned.
- **Permissions:** `contractors.manage` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `number_in_use`; 422 as listed.
- **Database effects:** Inserts one `contractor_assignments` row (`status` active) and one `audit_logs` row.
- **Audit effects:** `contractor_assignment.created`, `detail_json` `{number, contractor}`.

#### GET /api/v1/contractor-assignments/{assignment_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One assignment with its contractor, project, rate and named approver.
- **Request schema:** Path: `assignment_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `AssignmentSummary`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Path id only.
- **Permissions:** `contractors.read` in the assignment's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `contractor_assignments`, `contractors`, `projects`, `users`.
- **Audit effects:** None.

#### PUT /api/v1/contractor-assignments/{assignment_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Partial update of an assignment: description, approver, status, dates, rate.
- **Request schema:** Body: `AssignmentUpdate` (section 10.3). Path: `assignment_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `AssignmentSummary`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Dates and rate are fixed once timesheets exist (409 `assignment_in_use`); `invalid_dates`; `status` active or ended (422 `invalid_status_value`); a new approver is checked as on create.
- **Permissions:** `contractors.manage` in the assignment's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `assignment_in_use`; 422 `invalid_dates`, `invalid_status_value`, approver errors.
- **Database effects:** Updates `contractor_assignments`, inserts one `audit_logs` row.
- **Audit effects:** `contractor_assignment.updated`, `detail_json` the changed fields.


### 10.8 Timesheets and self-bills

#### GET /api/v1/timesheets

- **Method:** GET. Success status: 200.
- **Purpose:** List timesheets of one company, newest submitted date first.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `submitted`, `approved`, `partially_approved`, `rejected`) or null; `search`: string (max length 100) or null; `assignment_id`: integer (min 1; max 2147483647) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `TimesheetPage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** `status` one of `submitted`, `approved`, `partially_approved`, `rejected`; `search` matches the timesheet number, the assignment number, or the contractor code or name.
- **Permissions:** `contractors.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_search`.
- **Database effects:** Read-only: `timesheets`.
- **Audit effects:** None.

#### POST /api/v1/timesheets

- **Method:** POST. Success status: 201.
- **Purpose:** Record a timesheet as submitted by the contractor, with weekly lines. Hours are integer hundredths (`hours_centi` 16000 is 160.00 h) or a decimal string `hours` with up to 2 dp.
- **Request schema:** Body: `TimesheetCreate` (section 10.3).
- **Response schema:** 201 `Timesheet`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Assignment must exist in the company (404 `unknown_assignment`) and be active (409 `assignment_ended`); the period must lie inside the assignment dates (422 `outside_assignment`) and end after it starts (422 `invalid_dates`); 1 to MAX weekly lines, each 0.01 to 168.00 hours, one per week, week inside the period (422 `invalid_lines`, `invalid_hours`, `duplicate_week`, `outside_assignment`); the period may not overlap another non-rejected timesheet of the assignment (409 `overlapping_timesheet`); optional `number` must match `TS-{CC}-{YYYY}-{NNNN}` for the submitted year and be unused (422 `invalid_number`, 409 `number_in_use`).
- **Permissions:** `timesheets.record` in `company_id`. The caller becomes the recorder.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 404 `unknown_assignment`; 409 `assignment_ended`, `overlapping_timesheet`, `number_in_use`; 422 as listed.
- **Database effects:** Inserts one `timesheets` row (`status` submitted, `hours_submitted_centi` the sum of the lines) and one `timesheet_lines` row per week, and one `audit_logs` row.
- **Audit effects:** `timesheet.created`, `detail_json` `{number, assignment, hours_submitted_centi}`.

#### GET /api/v1/timesheets/{timesheet_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One timesheet with its weekly lines, assignment, payable value at the assignment rate, disputed value (not payable) and its self-bill.
- **Request schema:** Path: `timesheet_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Timesheet`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Path id only.
- **Permissions:** `contractors.read` in the timesheet's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `timesheets`, `timesheet_lines`, `contractor_assignments`, `supplier_invoices`.
- **Audit effects:** None.

#### POST /api/v1/timesheets/{timesheet_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Decide a submitted timesheet with approved hours per weekly line. Disputed hours (submitted less approved) never reach the ledger. Status becomes `approved` (nothing disputed) or `partially_approved`.
- **Request schema:** Body: `TimesheetApprove` (section 10.3). Path: `timesheet_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Timesheet`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status must be `submitted` (409 `invalid_status`). The caller must not be the recorder (403 `segregation_of_duties`) and must be the approver named on the assignment (403 `not_named_approver`). Every line must be given exactly once (422 `lines_missing`, `unknown_line`, `duplicate_line`); approved hours per line 0 to the submitted hours, given as `hours_approved` (decimal string) or `hours_approved_centi` (422 `invalid_hours`); at least some hours approved (422 `nothing_approved`: reject instead); a `dispute_reason` of 5 to 500 characters when anything is disputed (422 `dispute_reason_required`; the schema accepts 3 to 500, the engine requires 5).
- **Permissions:** `timesheets.approve` in the timesheet's company, and the caller is the assignment's named approver and not the recorder.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`, `not_named_approver`; 409 `invalid_status`; 422 as listed.
- **Database effects:** Updates `timesheet_lines.hours_approved_centi` first, then the `timesheets` row (`status`, `hours_approved_centi`, `hours_disputed_centi`, `dispute_reason`, `approved_by_user_id`, `approved_at`), and inserts one `audit_logs` row. The database independently refuses a decision that does not add up (`decided_hours_add_up`, `trg_timesheets_decision_matches_lines`) and an approver equal to the recorder.
- **Audit effects:** `timesheet.approved`, `detail_json` `{number, status, hours_approved_centi, hours_disputed_centi, dispute_reason}`.

#### POST /api/v1/timesheets/{timesheet_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a submitted timesheet: every hour is disputed and the status is `rejected`.
- **Request schema:** Body: `RejectBody` (section 10.3). Path: `timesheet_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Timesheet`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** As approve for status, recorder and named approver; `reason` 3 to 500 characters in the schema, 5 to 500 in the engine (422 `invalid_text`).
- **Permissions:** `timesheets.approve` in the timesheet's company; named approver; not the recorder.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`, `not_named_approver`; 409 `invalid_status`; 422 `invalid_text`.
- **Database effects:** Sets every line's approved hours to 0, then the timesheet (`status` rejected, approved 0, disputed = submitted, `dispute_reason` = reason, `approved_by_user_id`, `approved_at`), and inserts one `audit_logs` row.
- **Audit effects:** `timesheet.rejected`, `detail_json` `{number, reason}`.

#### POST /api/v1/timesheets/{timesheet_id}/self-bill

- **Method:** POST. Success status: 201.
- **Purpose:** Create the draft self-billed supplier invoice for the approved hours only, at the assignment rate, on account 5200 and the assignment's project. It then goes through the ordinary supplier-invoice submit and approve.
- **Request schema:** Body: `SelfBillBody` (section 10.3). Path: `timesheet_id` (integer, 1 to 2147483647).
- **Response schema:** 201 `SupplierInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Timesheet status must be `approved` or `partially_approved` (409 `invalid_status`); the caller must not be the timesheet's approver (403 `segregation_of_duties`); one self-bill per timesheet (409 `self_bill_exists`); `invoice_date` required; the number defaults to `SB-{CC}-{YYYY}-{NNNN}` with the timesheet's digits when the years match, or may be given; the exchange rate for the invoice date must exist when the contractor is not paid in the functional currency (422 `rate_not_found`). The invoice date is chosen by the user (the bar uses the approval date 2026-10-26).
- **Permissions:** `ap.invoices.prepare` in the timesheet's company; not the timesheet's approver.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `self_bill_exists`, `number_in_use`; 422 `rate_not_found`, `invalid_number`.
- **Database effects:** Inserts one `supplier_invoices` row (`invoice_type` self_billed, `timesheet_id` set, `status` draft, `contractor_id`) with one `supplier_invoice_lines` row (quantity = approved hours, unit price = rate) and two `audit_logs` rows. No journal yet: that is written when the invoice is approved.
- **Audit effects:** `supplier_invoice.created` (the AP engine) and `timesheet.self_billed`, `detail_json` `{number, self_bill, supplier_invoice_id, amount_minor}`.


### 10.9 Purchase orders and goods receipts

#### GET /api/v1/purchase-orders

- **Method:** GET. Success status: 200.
- **Purpose:** List purchase orders of one company, newest order date first, with ordered total and open (uninvoiced) value.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `draft`, `pending_approval`, `approved`, `rejected`, `cancelled`, `closed`) or null; `search`: string (max length 100) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `PurchaseOrderPage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** `status` one of the six PO statuses; `search` matches PO number, supplier code or name.
- **Permissions:** `ap.read` or `procurement.grn.record` in `company_id` (the people who record goods need to see the order).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_search`.
- **Database effects:** Read-only: `purchase_orders`, `purchase_order_lines`, `goods_receipt_lines`, `supplier_invoice_lines`.
- **Audit effects:** None.

#### POST /api/v1/purchase-orders

- **Method:** POST. Success status: 201.
- **Purpose:** Create a draft purchase order in the supplier's currency.
- **Request schema:** Body: `PoCreate` (section 10.3).
- **Response schema:** 201 `PurchaseOrder`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** `supplier_code` must be an active supplier of the company (422 `unknown_counterparty`, `party_inactive`); lines: 1 to the maximum, each with `account_code` of an active cost-of-sales or expense account (422 `unknown_account`, `inactive_account`, `invalid_account`), optional `project_code` of the company (422 `unknown_project`, `project_wrong_company`), `quantity_centi` and `unit_price_minor` at least 1, `unit` one of `tonne`, `m3`, `each`, `hour`, `day`, `lot` (422 `invalid_unit`, `invalid_lines`); line value is HALF_UP(quantity x unit price / 100); expected delivery not before order date (422 `invalid_date`); optional `number` must match `PO-{CC}-{YYYY}-{NNNN}` for the order year and be unused (422 `invalid_number`, 409 `number_in_use`).
- **Permissions:** `procurement.po.prepare` in `company_id`. The caller becomes the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `number_in_use`; 422 as listed.
- **Database effects:** Inserts one `purchase_orders` row (`status` draft, currency from the supplier, `total_minor` the sum of the lines) and its `purchase_order_lines`, and one `audit_logs` row.
- **Audit effects:** `purchase_order.created`, `detail_json` `{po_number, supplier, total_minor}`.

#### GET /api/v1/purchase-orders/{po_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One purchase order with each line's ordered, received, invoiced and open quantity and value, totals, goods receipts and the approval trail.
- **Request schema:** Path: `po_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PurchaseOrder`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Path id only.
- **Permissions:** `ap.read` or `procurement.grn.record` in the order's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only. Invoiced value counts approved supplier invoice lines matched to the PO line.
- **Audit effects:** None.

#### PUT /api/v1/purchase-orders/{po_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Replace fields and lines of a draft purchase order.
- **Request schema:** Body: `PoUpdate` (section 10.3). Path: `po_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PurchaseOrder`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status must be `draft` (409 `invalid_status`); only the preparer (403 `forbidden`); company and number cannot change (422 `immutable_field`); the order date must stay in the same year as the number (422 `invalid_date`); line and supplier rules as create.
- **Permissions:** `procurement.po.prepare` in the order's company, and the caller is the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 as create plus `immutable_field`.
- **Database effects:** Updates `purchase_orders`, deletes and re-inserts `purchase_order_lines` (allowed by the triggers only while a draft), inserts one `audit_logs` row.
- **Audit effects:** `purchase_order.updated`.

#### POST /api/v1/purchase-orders/{po_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Send a draft purchase order for approval.
- **Request schema:** Path: `po_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PurchaseOrder`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft`; at least one line (422 `empty_document`).
- **Permissions:** `procurement.po.prepare`; the preparer only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 `empty_document`.
- **Database effects:** Sets `status` pending_approval and `submitted_at`; one `audit_logs` row. The trigger `trg_purchase_orders_total_matches_lines` refuses a total that differs from the lines.
- **Audit effects:** `purchase_order.submitted`.

#### POST /api/v1/purchase-orders/{po_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a purchase order awaiting approval. The approver must differ from the preparer.
- **Request schema:** Path: `po_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PurchaseOrder`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `pending_approval` (409 `invalid_status`, checked first); approver is not the preparer (403 `segregation_of_duties`).
- **Permissions:** `procurement.po.approve` in the order's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`.
- **Database effects:** Sets `status` approved, `approved_by_user_id`, `approved_at`; one `audit_logs` row. CHECK `ck_purchase_orders_approver_not_preparer` refuses the same user.
- **Audit effects:** `purchase_order.approved`.

#### POST /api/v1/purchase-orders/{po_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a purchase order awaiting approval, with a reason.
- **Request schema:** Body: `RejectBody` (section 10.3). Path: `po_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PurchaseOrder`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Body `RejectBody` (`reason` 3 to 500 characters); status `pending_approval`; the preparer cannot reject their own order (403 `segregation_of_duties`).
- **Permissions:** `procurement.po.approve` in the order's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_text`.
- **Database effects:** Sets `status` rejected, `rejected_by_user_id`, `rejected_at`, `rejection_reason`; one `audit_logs` row.
- **Audit effects:** `purchase_order.rejected`, `detail_json` `{reason}`.

#### POST /api/v1/purchase-orders/{po_id}/cancel

- **Method:** POST. Success status: 200.
- **Purpose:** Cancel a draft, pending or approved purchase order.
- **Request schema:** Path: `po_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PurchaseOrder`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft`, `pending_approval` or `approved`; an approved order with goods receipts or live (draft, pending or approved) invoices cannot be cancelled (409 `po_in_use`).
- **Permissions:** `procurement.po.prepare`; the preparer only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `po_in_use`.
- **Database effects:** Sets `status` cancelled and `cancelled_at`; one `audit_logs` row.
- **Audit effects:** `purchase_order.cancelled`.

#### POST /api/v1/purchase-orders/{po_id}/goods-receipts

- **Method:** POST. Success status: 201.
- **Purpose:** Record goods received against an approved purchase order. A receipt is immutable evidence of delivery.
- **Request schema:** Body: `GoodsReceiptCreate` (section 10.3). Path: `po_id` (integer, 1 to 2147483647).
- **Response schema:** 201 `GoodsReceipt`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** The order must be `approved` (409 `invalid_status`); `receipt_date` not before the order date (422 `invalid_date`); each line names a PO line by `purchase_order_line_id` or `line_number` (422 `unknown_po_line`, `duplicate_line`, `invalid_lines`); cumulative received may not exceed ordered (422 `over_receipt`, `detail` lists the lines with ordered and already received); optional `number` `GRN-{CC}-{YYYY}-{NNNN}` (422 `invalid_number`, 409 `number_in_use`). The database also refuses over-receipt (`trg_goods_receipt_lines_no_over_receipt`).
- **Permissions:** `procurement.grn.record` in the order's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `number_in_use`; 422 as listed.
- **Database effects:** Inserts one `goods_receipts` row and its `goods_receipt_lines`; both tables are insert-only (triggers). One `audit_logs` row.
- **Audit effects:** `goods_receipt.created`, `detail_json` `{grn_number, po_number, quantity_centi}`.

#### GET /api/v1/goods-receipts

- **Method:** GET. Success status: 200.
- **Purpose:** List goods receipts of one company, newest first, optionally for one purchase order.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `purchase_order_id`: integer (min 1; max 2147483647) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `GoodsReceiptPage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** `purchase_order_id` optional filter.
- **Permissions:** `ap.read` or `procurement.grn.record` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `goods_receipts`, `goods_receipt_lines`.
- **Audit effects:** None.


### 10.10 Supplier invoices

#### GET /api/v1/supplier-invoices

- **Method:** GET. Success status: 200.
- **Purpose:** List supplier invoices (standard and self-billed) of one company, newest invoice date first, with open amount and payment status.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `draft`, `pending_approval`, `approved`, `rejected`, `cancelled`) or null; `search`: string (max length 100) or null; `counterparty_code`: string (pattern `^(SUP|CON)-[A-Z]{2}-[A-Z0-9]{2,12}$`) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `SupplierInvoicePage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** `status` one of `draft`, `pending_approval`, `approved`, `rejected`, `cancelled`; `search` matches the invoice number, party code or name.
- **Permissions:** `ap.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_search`.
- **Database effects:** Read-only: `supplier_invoices` and the settlement tables.
- **Audit effects:** None.

#### POST /api/v1/supplier-invoices

- **Method:** POST. Success status: 201.
- **Purpose:** Create a draft standard supplier invoice in the supplier's currency at the exchange rate of the invoice date. Contractors are paid only through self-bills (see POST /timesheets/{id}/self-bill).
- **Request schema:** Body: `SupplierInvoiceCreate` (section 10.3).
- **Response schema:** 201 `SupplierInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** `counterparty_code` must be an active supplier of the company (422 `unknown_counterparty`, `invalid_party_code`, `party_inactive`; a contractor code gives 422 `contractor_requires_self_bill`); the invoice number is the supplier's own, 1 to 40 characters (422 `invalid_text`, `invalid_number`); an exact duplicate (same supplier and normalised number on an invoice that is not cancelled or rejected) is 409 `duplicate_invoice` with `existing_invoice_id`; the number of a cancelled or rejected invoice cannot be reused (409 `number_in_use`, the database key still holds it); a same-supplier, same-amount, same-date invoice is saved and flagged in `possible_duplicate_of_id`; `due_date` defaults to invoice date plus the supplier's terms and may not precede it (422 `invalid_date`); the rate must exist for the invoice date (422 `rate_not_found`); an optional `purchase_order_id` must be an approved order of the same supplier and currency (422 `unknown_purchase_order`, `po_not_approved`, `po_supplier_mismatch`, `po_currency_mismatch`); each line has an active cost-of-sales or expense `account_code`, an optional project, and either `amount_minor` or `quantity_centi` with `unit_price_minor` (amount = HALF_UP(quantity x price / 100); 422 `invalid_line`, `amount_mismatch`, `invalid_lines`, `unknown_po_line`). The match is computed and stored but a variance blocks only at submit.
- **Permissions:** `ap.invoices.prepare` in `company_id`. The caller becomes the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `duplicate_invoice`, `number_in_use`; 422 as listed.
- **Database effects:** Inserts one `supplier_invoices` row (`status` draft, `exchange_rate`, `total_minor`, `functional_total_minor`, `match_status`, `match_detail_json`, `possible_duplicate_of_id`) and its `supplier_invoice_lines` (with `functional_amount_minor`), and one `audit_logs` row.
- **Audit effects:** `supplier_invoice.created`, `detail_json` `{number, counterparty, invoice_type, total_minor, possible_duplicate_of}`.

#### GET /api/v1/supplier-invoices/{invoice_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One supplier invoice with lines, the three-way match result, possible-duplicate warning, credit notes, payments, open amount and payment status (`unpaid`, `in_batch`, `paid`, `credited`).
- **Request schema:** Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SupplierInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Path id only.
- **Permissions:** `ap.read` in the invoice's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only. Open amount = total less approved credit notes less released payments, derived on request.
- **Audit effects:** None.

#### PUT /api/v1/supplier-invoices/{invoice_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Replace fields and lines of a draft invoice.
- **Request schema:** Body: `SupplierInvoiceUpdate` (section 10.3). Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SupplierInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft` (409 `invalid_status`); only the preparer (403 `forbidden`); company, counterparty, type and timesheet cannot change (422 `immutable_field`); then the create rules, re-run on the merged invoice (a changed invoice date without a due date recomputes the due date).
- **Permissions:** `ap.invoices.prepare` in the invoice's company; the caller is the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `duplicate_invoice`; 422 as create plus `immutable_field`.
- **Database effects:** Updates `supplier_invoices`, deletes and re-inserts `supplier_invoice_lines`, inserts one `audit_logs` row.
- **Audit effects:** `supplier_invoice.updated`, `detail_json` `{total_minor}`.

#### POST /api/v1/supplier-invoices/{invoice_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Send a draft invoice for approval after the three-way match.
- **Request schema:** Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SupplierInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft`; the GL date (invoice date) must be in an open period (409 `period_not_open`; 422 `period_not_found`); a linked purchase order must still be approved (422 `po_not_approved`); the match is recomputed: any per-line quantity variance (invoiced less received-not-yet-invoiced) or price variance (invoice unit price less PO unit price) is 422 `match_variance` with the per-line detail and the invoice stays a draft.
- **Permissions:** `ap.invoices.prepare`; the preparer only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `period_not_open`; 422 `match_variance`, `po_not_approved`, `period_not_found`.
- **Database effects:** Sets `status` pending_approval, `submitted_at`, `match_status`, `match_detail_json`; one `audit_logs` row. The trigger `trg_supplier_invoices_total_matches_lines` refuses a total that differs from the lines.
- **Audit effects:** `supplier_invoice.submitted`, `detail_json` `{match_status}`.

#### POST /api/v1/supplier-invoices/{invoice_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve an invoice and post its journal in one transaction: one Dr line per invoice line, then Cr 2100 for the total with the supplier or contractor counterparty and the invoice number as reference.
- **Request schema:** Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SupplierInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `pending_approval` (409 `invalid_status`, checked first); approver is not the preparer (403 `segregation_of_duties`); the period of the invoice date is open (409 `period_not_open`); the match is re-checked (422 `match_variance`); the ledger engine validates the journal (balance, accounts, counterparty exists with the right type, dimensions): a failure is 422 `journal_invalid` with `reasons` and nothing is saved.
- **Permissions:** `ap.invoices.approve` in the invoice's company. The journal is prepared by the invoice's preparer, approved and posted by the caller.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`; 422 `match_variance`, `journal_invalid`.
- **Database effects:** One transaction. Inserts a `journal_headers` row (`source` ap_invoice, `source_reference` the invoice number, number `AP-{UK|EU|ME}-YYYY-MM-NNNN` from `journal_sequences` series AP, GL date the invoice date) with its `journal_lines`, one `ledger_entries` row per line, then sets the invoice's `status` approved, `approved_by_user_id`, `approved_at`, `journal_id` and `functional_total_minor` (the net amount the journal put on 2100, rounding-residue line included: the carrying amount). Description is `Supplier invoice {number}`, or `Approved timesheet {TS} / {SB}` for a self-bill.
- **Audit effects:** Three `journal.*` rows from the ledger engine (`journal.created`, `journal.approved`, `journal.posted`, each with `source` and `source_reference`) and `supplier_invoice.approved`, `detail_json` `{journal_number, total_minor}`.

#### POST /api/v1/supplier-invoices/{invoice_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject an invoice awaiting approval, with a reason.
- **Request schema:** Body: `RejectBody` (section 10.3). Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SupplierInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Body `RejectBody`; status `pending_approval`; the preparer cannot reject (403 `segregation_of_duties`).
- **Permissions:** `ap.invoices.approve` in the invoice's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_text`.
- **Database effects:** Sets `status` rejected, `rejected_by_user_id`, `rejected_at`, `rejection_reason`; one `audit_logs` row. No journal.
- **Audit effects:** `supplier_invoice.rejected`, `detail_json` `{reason}`.

#### POST /api/v1/supplier-invoices/{invoice_id}/cancel

- **Method:** POST. Success status: 200.
- **Purpose:** Cancel a draft or rejected invoice. Its number stays used (the database key keeps it: re-entering it is 409 `number_in_use`) and, for a self-bill, its timesheet stays billed (one invoice per timesheet).
- **Request schema:** Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SupplierInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft` or `rejected` (409 `invalid_status`); only the preparer (403 `forbidden`).
- **Permissions:** `ap.invoices.prepare` in the invoice's company; the preparer only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`.
- **Database effects:** Sets `status` cancelled and `cancelled_at`; one `audit_logs` row.
- **Audit effects:** `supplier_invoice.cancelled`.


### 10.11 Supplier credit notes

#### GET /api/v1/supplier-credit-notes

- **Method:** GET. Success status: 200.
- **Purpose:** List supplier credit notes of one company, newest first.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `draft`, `pending_approval`, `approved`, `rejected`, `cancelled`) or null; `search`: string (max length 100) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `SupplierCreditNotePage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** `status`, `search` as for invoices.
- **Permissions:** `ap.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_search`.
- **Database effects:** Read-only: `supplier_credit_notes`.
- **Audit effects:** None.

#### POST /api/v1/supplier-credit-notes

- **Method:** POST. Success status: 201.
- **Purpose:** Create a draft credit note against one approved invoice, in the invoice's currency at the rate of the credit note date.
- **Request schema:** Body: `CreditNoteCreate` (section 10.3).
- **Response schema:** 201 `SupplierCreditNote`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** The invoice must exist (404 `not_found`), be `approved` (409 `invalid_status`) and not be in a live payment batch (409 `invoice_in_batch`); date not before the invoice date (422 `invalid_date`); amount at least 1 and not more than the invoice's open amount (422 `credit_exceeds_open`, `detail.open_minor`); `account_code` and `project_code` default to the invoice's first line; the rate for the date must exist (422 `rate_not_found`); the supplier's credit note number must be new for that supplier (409 `duplicate_credit_note`).
- **Permissions:** `ap.invoices.prepare` in the credited invoice's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `invoice_in_batch`, `duplicate_credit_note`; 422 `credit_exceeds_open`, `invalid_date`, `rate_not_found`, account and project errors.
- **Database effects:** Inserts one `supplier_credit_notes` row (`status` draft) and one `audit_logs` row.
- **Audit effects:** `supplier_credit_note.created`, `detail_json` `{number, invoice_id, amount_minor}`.

#### GET /api/v1/supplier-credit-notes/{note_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One credit note with the invoice it credits, its journal and approval trail.
- **Request schema:** Path: `note_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SupplierCreditNote`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Path id only.
- **Permissions:** `ap.read` in the credit note's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only.
- **Audit effects:** None.

#### PUT /api/v1/supplier-credit-notes/{note_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Change a draft credit note.
- **Request schema:** Body: `CreditNoteUpdate` (section 10.3). Path: `note_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SupplierCreditNote`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft`; only the preparer; `supplier_invoice_id` cannot change (422 `immutable_field`); the create rules on the merged values.
- **Permissions:** `ap.invoices.prepare` in the credit note's company; the preparer only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 as create; 422 `immutable_field` and the create rules.
- **Database effects:** Updates the `supplier_credit_notes` row; one `audit_logs` row.
- **Audit effects:** `supplier_credit_note.updated`.

#### POST /api/v1/supplier-credit-notes/{note_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Send a draft credit note for approval.
- **Request schema:** Path: `note_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SupplierCreditNote`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft`; open period for the credit note date (409 `period_not_open`); invoice still approved and not in a live batch; amount still within the open amount (422 `credit_exceeds_open`).
- **Permissions:** `ap.invoices.prepare`; the preparer only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `period_not_open`, `invoice_in_batch`; 422 `credit_exceeds_open`.
- **Database effects:** Sets `status` pending_approval and `submitted_at`; one `audit_logs` row.
- **Audit effects:** `supplier_credit_note.submitted`.

#### POST /api/v1/supplier-credit-notes/{note_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a credit note and post Dr 2100 (counterparty, reference the credit note number), Cr the credit note's account and project.
- **Request schema:** Path: `note_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SupplierCreditNote`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `pending_approval`; approver is not the preparer (403 `segregation_of_duties`); open period (409 `period_not_open`); ledger validation (422 `journal_invalid`).
- **Permissions:** `ap.invoices.approve` in the credit note's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`; 422 `journal_invalid`.
- **Database effects:** Inserts a posted `journal_headers` row (`source` ap_credit_note, `source_reference` the credit note number) with lines and ledger entries, sets the credit note's `status`, `approved_by_user_id`, `approved_at`, `journal_id`, and `functional_amount_minor` as the net posted on 2100. It reduces the invoice's open amount.
- **Audit effects:** Three `journal.*` rows and `supplier_credit_note.approved`, `detail_json` `{journal_number}`.

#### POST /api/v1/supplier-credit-notes/{note_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a credit note awaiting approval.
- **Request schema:** Body: `RejectBody` (section 10.3). Path: `note_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SupplierCreditNote`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Body `RejectBody`; status `pending_approval`; not the preparer.
- **Permissions:** `ap.invoices.approve` in the credit note's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`.
- **Database effects:** Sets `status` rejected and the rejection columns; one `audit_logs` row.
- **Audit effects:** `supplier_credit_note.rejected`, `detail_json` `{reason}`.


### 10.12 Payment batches

#### GET /api/v1/payment-batches/proposal

- **Method:** GET. Success status: 200.
- **Purpose:** Propose what to pay: approved invoices with an open amount, dated on or before the payment date, due on or before `due_by`, not in a live batch, grouped by counterparty with their uncleared credit notes. For each payment it shows the settlement rate for the payment date, the functional amount, the carrying amount and the realised FX (gain or loss) it would produce. Nothing is saved.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `payment_date` (required): date; `due_by` (required): date.
- **Response schema:** 200 `PaymentProposal`.
- **Validation:** `company_id`, `payment_date`, `due_by` required; the settlement rate must exist for each foreign currency on `payment_date` (422 `rate_not_found`); documents dated after the payment date are excluded.
- **Permissions:** `ap.payments.prepare` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `rate_not_found`, `invalid_date`.
- **Database effects:** Read-only: `supplier_invoices`, `supplier_credit_notes`, `payment_batch_lines`, `exchange_rates`.
- **Audit effects:** None.

#### GET /api/v1/payment-batches

- **Method:** GET. Success status: 200.
- **Purpose:** List payment batches of one company, newest payment date first.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `draft`, `pending_approval`, `approved`, `released`, `rejected`, `cancelled`) or null; `search`: string (max length 100) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `PaymentBatchPage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** `status` one of the six batch statuses; `search` matches the batch number, a payment number, or a counterparty code or name.
- **Permissions:** `ap.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_search`.
- **Database effects:** Read-only: `payment_batches`.
- **Audit effects:** None.

#### POST /api/v1/payment-batches

- **Method:** POST. Success status: 201.
- **Purpose:** Create a draft batch of payments, one per counterparty. Each payment settles all its documents in full at the settlement rate of the payment date; the rate, functional amount, carrying amount and realised FX are fixed now and stored.
- **Request schema:** Body: `PaymentBatchCreate` (section 10.3).
- **Response schema:** 201 `PaymentBatch`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** (Superseded by Day 5, 16.11: the bank account is chosen by `bank_account_id`, or the default operating account; 422 `unknown_bank_account`, `bank_currency_mismatch`; the Day 3 text follows.) `bank_account_code` must be `1010` (422 `invalid_bank_account`); at least one payment (422 `invalid_payment`); one payment per counterparty (422 `duplicate_counterparty`) and a document in one payment only (422 `duplicate_document`); each document must belong to the counterparty (422 `document_party_mismatch`), be `approved` (409 `invalid_status`), dated on or before the payment date (422 `payment_before_document`), and not already in a live batch (409 `already_in_batch`); a credit note must be paid with its invoice (422 `credit_note_needs_invoice`); all documents of a payment in one currency (422 `mixed_currency`); the net must be above zero (422 `nothing_open`); the rate for the payment date must exist (422 `rate_not_found`); optional `number` `PB-{CC}-{YYYY}-{NNNN}` and `payment_number` `PAY-{CC}-{NNNN}` must match the format and be unused (422 `invalid_number`, 409 `number_in_use`).
- **Permissions:** `ap.payments.prepare` in `company_id`. The caller becomes the batch creator.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `already_in_batch`, `number_in_use`; 422 as listed.
- **Database effects:** Inserts one `payment_batches` row (`status` draft, `created_by_user_id`, `payment_count`, `total_functional_minor`), one `supplier_payments` row per counterparty and one `payment_batch_lines` row per document (with `carrying_minor`), and one `audit_logs` row. The triggers `trg_payment_batch_lines_*` refuse a document that is unapproved, of another counterparty or currency, or already in another live batch.
- **Audit effects:** `payment_batch.created`, `detail_json` `{batch_number, payment_numbers, total_functional_minor}`.

#### GET /api/v1/payment-batches/{batch_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One batch with each payment (counterparty, currency, documents cleared, rate, functional paid, carrying amount, realised FX with `gain`/`loss`/`none`, journal) and who created, approved and released it.
- **Request schema:** Path: `batch_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PaymentBatch`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Path id only.
- **Permissions:** `ap.read` in the batch's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only.
- **Audit effects:** None.

#### POST /api/v1/payment-batches/{batch_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Send a draft batch for approval.
- **Request schema:** Path: `batch_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PaymentBatch`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft`; open period for the payment date (409 `period_not_open`); only the creator (403 `forbidden`).
- **Permissions:** `ap.payments.prepare`; the creator only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `period_not_open`.
- **Database effects:** Sets `status` pending_approval and `submitted_at`; one `audit_logs` row. Triggers check that the total and count equal the payments.
- **Audit effects:** `payment_batch.submitted`.

#### POST /api/v1/payment-batches/{batch_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a batch (second of three people).
- **Request schema:** Path: `batch_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PaymentBatch`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `pending_approval`; the approver is not the creator (403 `segregation_of_duties`).
- **Permissions:** `ap.payments.approve` in the batch's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`.
- **Database effects:** Sets `status` approved, `approved_by_user_id`, `approved_at`; one `audit_logs` row. CHECK `ck_payment_batches_approver_not_creator` refuses the creator.
- **Audit effects:** `payment_batch.approved`.

#### POST /api/v1/payment-batches/{batch_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a batch that is awaiting approval or approved but not yet released.
- **Request schema:** Body: `RejectBody` (section 10.3). Path: `batch_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PaymentBatch`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Body `RejectBody`; status `pending_approval` or `approved`; the creator cannot reject (403 `segregation_of_duties`).
- **Permissions:** `ap.payments.approve` in the batch's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`.
- **Database effects:** Sets `status` rejected and the rejection columns; one `audit_logs` row. Its documents are free to join another batch.
- **Audit effects:** `payment_batch.rejected`, `detail_json` `{reason}`.

#### POST /api/v1/payment-batches/{batch_id}/release

- **Method:** POST. Success status: 200.
- **Purpose:** Release an approved batch (third of three people): post one payment journal per payment and mark the batch released. All or nothing: any failure rolls back every journal.
- **Request schema:** Path: `batch_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PaymentBatch`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `approved` (409 `invalid_status`); the releaser must be neither the creator nor the approver (403 `segregation_of_duties`); the period of the payment date is open (409 `period_not_open`); each payment journal is validated by the ledger engine (422 `journal_invalid`).
- **Permissions:** `ap.payments.release` in the batch's company. The journals are prepared by the batch creator, approved by the batch approver and posted by the releaser.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`; 422 `journal_invalid`.
- **Database effects:** One transaction. Per payment inserts a posted `journal_headers` row (`source` ap_payment, `source_reference` the payment number, series AP) with Dr 2100 per invoice at its own rate and carrying amount, Cr 2100 per credit note, a `Carrying amount adjustment` line when carrying differs from converted, the realised FX line on 7100 (Dr loss, Cr gain) when non-zero, and Cr 1010 for the functional amount paid; sets `supplier_payments.journal_id` (the only change the triggers allow on a payment of an approved batch); then the batch `status` released, `released_by_user_id`, `released_at`. Invoices become `paid` by derivation, not by a column.
- **Audit effects:** Three `journal.*` rows per payment and `payment_batch.released`, `detail_json` `{journal_numbers, total_functional_minor}`.

#### POST /api/v1/payment-batches/{batch_id}/cancel

- **Method:** POST. Success status: 200.
- **Purpose:** Cancel a batch before release.
- **Request schema:** Path: `batch_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `PaymentBatch`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft`, `pending_approval` or `approved`; only the creator (403 `forbidden`).
- **Permissions:** `ap.payments.prepare` in the batch's company; the creator only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`.
- **Database effects:** Sets `status` cancelled and `cancelled_at`; one `audit_logs` row. Its documents are free again.
- **Audit effects:** `payment_batch.cancelled`.


### 10.13 Customer invoices

#### GET /api/v1/customer-invoices

- **Method:** GET. Success status: 200.
- **Purpose:** List customer invoices of one company, newest invoice date first.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `draft`, `pending_approval`, `approved`, `rejected`, `cancelled`) or null; `search`: string (max length 100) or null; `customer_code`: string (pattern `^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$`) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `CustomerInvoicePage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** `status`, `search` (number, customer code or name).
- **Permissions:** `ar.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_search`.
- **Database effects:** Read-only: `customer_invoices`.
- **Audit effects:** None.

#### POST /api/v1/customer-invoices

- **Method:** POST. Success status: 201.
- **Purpose:** Create a draft customer invoice in the customer's currency at the rate of the invoice date, with retention.
- **Request schema:** Body: `CustomerInvoiceCreate` (section 10.3).
- **Response schema:** 201 `CustomerInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** `customer_code` must be an active customer of the company (422 `unknown_customer`, `customer_inactive`); lines 1 to the maximum, each `description`, `project_code` of the company and `amount_minor` at least 1 (value-only lines; all go to 4000) (422 `invalid_lines`, `unknown_project`); `retention_rate` a decimal string with up to 2 dp from 0 to 20 (422 `invalid_retention_rate`); retention = HALF_UP(gross x rate / 100) and amount due = gross less retention; retention above zero needs the header `project_code` (422 `retention_needs_project`); due date defaults to invoice date plus terms and may not precede it (422 `invalid_due_date`); the rate must exist (422 `rate_not_found`); optional `number` `INV-{CC}-{NNNN}` (422 `invalid_number`, 409 `number_in_use`).
- **Permissions:** `ar.invoices.prepare` in `company_id`. The caller becomes the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `number_in_use`; 422 as listed.
- **Database effects:** Inserts one `customer_invoices` row (`status` draft; gross, retention, amount due and their functional amounts) and its `customer_invoice_lines`, and one `audit_logs` row.
- **Audit effects:** `customer_invoice.created`, `detail_json` `{number, customer, gross_minor, retention_minor}`.

#### GET /api/v1/customer-invoices/{invoice_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One customer invoice with lines, gross, retention rate and retention held, amount due, received and outstanding, the receipts allocated to it, and its journal.
- **Request schema:** Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Path id only.
- **Permissions:** `ar.read` in the invoice's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `customer_invoices`, `customer_invoice_lines`, `receipt_allocations`.
- **Audit effects:** None.

#### PUT /api/v1/customer-invoices/{invoice_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Replace the content of a draft invoice (the whole body is re-sent).
- **Request schema:** Body: `CustomerInvoiceUpdate` (section 10.3). Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft` (409 `invalid_status`); only the preparer (403 `forbidden`); the create rules.
- **Permissions:** `ar.invoices.prepare` in the invoice's company; the preparer only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 as create.
- **Database effects:** Updates `customer_invoices`, deletes and re-inserts the lines, inserts one `audit_logs` row.
- **Audit effects:** `customer_invoice.updated`, `detail_json` `{number, gross_minor, retention_minor}`.

#### POST /api/v1/customer-invoices/{invoice_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Send a draft invoice for approval.
- **Request schema:** Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft`; open period for the invoice date (409 `period_not_open`); only the preparer.
- **Permissions:** `ar.invoices.prepare`; the preparer only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `period_not_open`.
- **Database effects:** Sets `status` pending_approval and `submitted_at`; one `audit_logs` row. The trigger refuses a gross that differs from the lines.
- **Audit effects:** `customer_invoice.submitted`, `detail_json` `{number}`.

#### POST /api/v1/customer-invoices/{invoice_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve an invoice and post Dr 1100 for the amount due, Dr 1110 for the retention (when above zero, with the header project), then Cr 4000 per line with its project. Bar C: gross 500,000.00, retention 5% 25,000.00, due 475,000.00.
- **Request schema:** Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `pending_approval`; approver is not the preparer (403 `segregation_of_duties`); open period (409 `period_not_open`); ledger validation (422 `journal_invalid`).
- **Permissions:** `ar.invoices.approve` in the invoice's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`; 422 `journal_invalid`.
- **Database effects:** Inserts a posted `journal_headers` row (`source` ar_invoice, `source_reference` the invoice number, number `AR-{UK|EU|ME}-YYYY-MM-NNNN`) with lines and ledger entries; sets the invoice's `status`, `approved_by_user_id`, `approved_at`, `journal_id`.
- **Audit effects:** Three `journal.*` rows and `customer_invoice.approved`, `detail_json` `{number, journal_number}`.

#### POST /api/v1/customer-invoices/{invoice_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject an invoice awaiting approval.
- **Request schema:** Body: `RejectBody` (section 10.3). Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Body `RejectBody`; reason 5 to 500 characters (engine); status `pending_approval`; not the preparer.
- **Permissions:** `ar.invoices.approve` in the invoice's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_text` (reason of 3 or 4 characters); 403 `segregation_of_duties`; 409 `invalid_status`.
- **Database effects:** Sets `status` rejected and the rejection columns; one `audit_logs` row.
- **Audit effects:** `customer_invoice.rejected`, `detail_json` `{number, reason}`.

#### POST /api/v1/customer-invoices/{invoice_id}/cancel

- **Method:** POST. Success status: 200.
- **Purpose:** Cancel a draft, pending or rejected invoice.
- **Request schema:** Path: `invoice_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerInvoice`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft`, `pending_approval` or `rejected`; only the preparer.
- **Permissions:** `ar.invoices.prepare`; the preparer only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`.
- **Database effects:** Sets `status` cancelled and `cancelled_at`; one `audit_logs` row.
- **Audit effects:** `customer_invoice.cancelled`, `detail_json` `{number}`.


### 10.14 Customer receipts

#### GET /api/v1/customer-receipts

- **Method:** GET. Success status: 200.
- **Purpose:** List customer receipts of one company, newest first.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `draft`, `pending_approval`, `approved`, `rejected`) or null; `search`: string (max length 100) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `CustomerReceiptPage` (`{items, total}`: the page of rows and the count before paging).
- **Validation:** `status`, `search`.
- **Permissions:** `ar.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_search`.
- **Database effects:** Read-only: `customer_receipts`.
- **Audit effects:** None.

#### POST /api/v1/customer-receipts

- **Method:** POST. Success status: 201.
- **Purpose:** Record a draft receipt allocated to open invoices of the customer. The whole amount must be allocated: cash on account is not supported on Day 3.
- **Request schema:** Body: `CustomerReceiptCreate` (section 10.3).
- **Response schema:** 201 `CustomerReceipt`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** `customer_code` an active customer of the company (422 `unknown_customer`, `customer_inactive`); `currency_code` equals the invoices' currency (422 `currency_mismatch`); allocations at least one (422 `allocation_required`), no invoice twice (422 `duplicate_allocation`), each to an approved invoice of the customer dated on or before the receipt (422 `unknown_invoice`, `invoice_not_approved`, `receipt_before_invoice`, `invalid_allocation`), not above the invoice's outstanding amount (422 `over_allocated`), summing exactly to `amount_minor` (422 `allocation_mismatch`); a foreign-currency invoice must be settled in full (422 `partial_foreign_settlement`); the receipt rate for the receipt date must exist (422 `rate_not_found`); optional `number` `RCT-{CC}-{NNNN}`.
- **Permissions:** `ar.receipts.record` in `company_id`. The caller becomes the recorder.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `number_in_use`; 422 as listed.
- **Database effects:** Inserts one `customer_receipts` row (`status` draft) and its `receipt_allocations`, and one `audit_logs` row.
- **Audit effects:** `customer_receipt.created`, `detail_json` `{number, customer, amount_minor, payer_reference}`.

#### GET /api/v1/customer-receipts/{receipt_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One receipt with its allocations, rate, functional amount, carrying amount and realised FX.
- **Request schema:** Path: `receipt_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerReceipt`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Path id only.
- **Permissions:** `ar.read` in the receipt's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only.
- **Audit effects:** None.

#### PUT /api/v1/customer-receipts/{receipt_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Replace a draft receipt (the whole body is re-sent).
- **Request schema:** Body: `CustomerReceiptUpdate` (section 10.3). Path: `receipt_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerReceipt`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft`; only the recorder (403 `forbidden`); the create rules.
- **Permissions:** `ar.receipts.record` in the receipt's company; the recorder only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 as create.
- **Database effects:** Updates `customer_receipts`, deletes and re-inserts `receipt_allocations`, inserts one `audit_logs` row.
- **Audit effects:** `customer_receipt.updated`, `detail_json` `{number, amount_minor}`.

#### POST /api/v1/customer-receipts/{receipt_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Send a draft receipt for approval; the carrying amounts, functional amount and realised FX are fixed now.
- **Request schema:** Path: `receipt_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerReceipt`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `draft`; open period for the receipt date (409 `period_not_open`); the allocations are recomputed against the invoices' current outstanding amounts (422 as create); only the recorder.
- **Permissions:** `ar.receipts.record`; the recorder only.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `period_not_open`; 422 as create.
- **Database effects:** Updates `receipt_allocations.carrying_minor`, `receipt_rate`, `functional_amount_minor`, `carrying_amount_minor`, `realised_fx_minor`, then `status` pending_approval and `submitted_at`; one `audit_logs` row.
- **Audit effects:** `customer_receipt.submitted`, `detail_json` `{number}`.

#### POST /api/v1/customer-receipts/{receipt_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** (Day 5, 16.11: the debit goes to the GL account of the receipt's chosen bank account, in that account's currency.) Approve a receipt and post Dr 1010 for the functional amount received, Cr 1100 per allocated invoice (at the invoice's rate and carrying amount, with a `Carrying amount adjustment` line if needed) and 7100 (Cr gain, Dr loss) when the realised FX is not zero. Bar C: GBP 475,000.00 received against INV-UK-1195.
- **Request schema:** Path: `receipt_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerReceipt`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Status `pending_approval`; approver is not the recorder (403 `segregation_of_duties`); open period (409 `period_not_open`); the invoices' outstanding amounts must not have changed since submission (409 `allocation_stale`); ledger validation (422 `journal_invalid`).
- **Permissions:** `ar.receipts.approve` in the receipt's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`, `allocation_stale`; 422 `journal_invalid`.
- **Database effects:** Inserts a posted `journal_headers` row (`source` ar_receipt, `source_reference` the receipt number, series AR) with lines and ledger entries; sets the receipt's `status`, `approved_by_user_id`, `approved_at`, `journal_id`.
- **Audit effects:** Three `journal.*` rows and `customer_receipt.approved`, `detail_json` `{number, journal_number, realised_fx_minor}`.

#### POST /api/v1/customer-receipts/{receipt_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a receipt awaiting approval.
- **Request schema:** Body: `RejectBody` (section 10.3). Path: `receipt_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `CustomerReceipt`; every document carries `allowed_actions` computed for the caller and `journal` as `{id, journal_number}` or null.
- **Validation:** Body `RejectBody` (schema 3 to 500 characters; the engine requires 5, 422 `invalid_text`); status `pending_approval`; not the recorder.
- **Permissions:** `ar.receipts.approve` in the receipt's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_text`.
- **Database effects:** Sets `status` rejected and the rejection columns; one `audit_logs` row.
- **Audit effects:** `customer_receipt.rejected`, `detail_json` `{number, reason}`.


### 10.15 Debtor ageing and the approval queue

#### GET /api/v1/debtor-ageing

- **Method:** GET. Success status: 200.
- **Purpose:** Debtor ageing as at a date: per customer and invoice, amount due less receipts, in buckets not due, 1-30, 31-60, 61-90 and over 90 days past due, in functional currency; retention held is shown separately ("Not aged: retention held until the certificate").
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `as_at`: date or null.
- **Response schema:** 200 `DebtorAgeing`.
- **Validation:** `company_id` required; `as_at` optional date (default the demo date).
- **Permissions:** `ar.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `customer_invoices`, `customer_receipts`, `receipt_allocations`, `customers`, `system_settings`. Computed on request; there is no ageing table.
- **Audit effects:** None.

#### GET /api/v1/approvals

- **Method:** GET. Success status: 200.
- **Purpose:** The caller's approval queue in one company: purchase orders, supplier invoices and credit notes, payment batches (to approve or to release), submitted timesheets where the caller is the named approver, customer invoices and receipts. The caller's own documents, and documents their permissions or segregation of duties do not let them decide, are excluded. Oldest first.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647).
- **Response schema:** 200 `ApprovalQueue`.
- **Validation:** `company_id` required.
- **Permissions:** Company access only (no single permission code): each document type appears only if the caller holds its approve (or release) permission in that company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (company not accessible); 422 list body. A caller without any approve permission gets 200 with `items` empty.
- **Database effects:** Read-only.
- **Audit effects:** None.


### 10.16 Journal responses gain their source

`JournalSummary` and `Journal` (section 8) gain `source` (`manual`, `ap_invoice`, `ap_credit_note`, `ap_payment`, `ar_invoice` or `ar_receipt`), `source_reference` (the document number or null) and `source_document` (`{type, id, number}` or null), so the journal screens can link to the invoice, credit note, payment or receipt that produced a journal. The journals list and `GET /journals/{id}` otherwise behave as in 8.6 and 8.7. `POST /journals/{id}/reverse` on a sub-ledger journal returns 409 `subledger_journal` ("correct it through that document, not by reversal"); `PUT`, submit, approve, reject and post on sub-ledger journals are refused by status because they are created already posted. Manual journals may still post to 1100 and 2100 with a counterparty, but from Day 3 any counterparty code on any manual journal line must exist in the master data of the journal's company with the stated type: otherwise create and update return 422 `unknown_counterparty` (`detail.line` names the line) and save nothing. Account 2100 accepts a supplier or a contractor, account 1100 a customer (`counterparty_type_mismatch` at submit, as Day 2).

## 11. Day 3 audit actions

Every create, update, submit, approve, reject, release, cancel, goods receipt and self-bill writes to `audit_logs` in the same transaction as the change: `entity_type` is the document type, `action` is `{entity_type}.{verb}`, `entity_id` is the document id as text, `company_id` the document's company, `detail_json` a JSON object with sorted keys (null when empty). Reads and refused actions are not audited.

| `entity_type` | Verbs written | Typical `detail_json` keys |
|---|---|---|
| `supplier` | `created`, `updated` | `code`, `name`; `changed` |
| `customer` | `created`, `updated` | `code`, `name`; the changed fields |
| `contractor` | `created`, `updated` | `code`; the changed fields |
| `contractor_assignment` | `created`, `updated` | `number`, `contractor`; the changed fields |
| `timesheet` | `created`, `approved`, `rejected`, `self_billed` | `number`, `assignment`, `hours_submitted_centi`; `status`, `hours_approved_centi`, `hours_disputed_centi`, `dispute_reason`; `reason`; `self_bill`, `supplier_invoice_id`, `amount_minor` |
| `purchase_order` | `created`, `updated`, `submitted`, `approved`, `rejected`, `cancelled` | `po_number`, `supplier`, `total_minor`; `reason` |
| `goods_receipt` | `created` | `grn_number`, `po_number`, `quantity_centi` |
| `supplier_invoice` | `created`, `updated`, `submitted`, `approved`, `rejected`, `cancelled` | `number`, `counterparty`, `invoice_type`, `total_minor`, `possible_duplicate_of`; `match_status`; `journal_number`; `reason` |
| `supplier_credit_note` | `created`, `updated`, `submitted`, `approved`, `rejected` | `number`, `invoice_id`, `amount_minor`; `journal_number`; `reason` |
| `payment_batch` | `created`, `submitted`, `approved`, `rejected`, `cancelled`, `released` | `batch_number`, `payment_numbers`, `total_functional_minor`; `reason`; `journal_numbers` |
| `customer_invoice` | `created`, `updated`, `submitted`, `approved`, `rejected`, `cancelled` | `number`, `customer`, `gross_minor`, `retention_minor`; `journal_number`; `reason` |
| `customer_receipt` | `created`, `updated`, `submitted`, `approved`, `rejected` | `number`, `customer`, `amount_minor`, `payer_reference`; `journal_number`, `realised_fx_minor`; `reason` |
| `journal` | `created`, `approved`, `posted` (per sub-ledger posting) | `source`, `source_reference`, `line_count` |

A self-bill writes two rows (`supplier_invoice.created` and `timesheet.self_billed`). Each sub-ledger posting writes three `journal.*` rows (created by the preparer, approved and posted by the approver or releaser); it writes no `journal.submitted`. The audit table is not append-only (`DATABASE_DESIGN.md` 2.8).

## 12. Day 3 limits and plan versus implementation

Where the code differs from `docs/architecture/day-03-plan.md`, the code is described above. The differences:

- **Reject reasons.** The request schema accepts 3 to 500 characters; the timesheet, receipt and customer invoice engines require 5 to 500 (422 `invalid_text` for 3 or 4 characters). The plan did not state a length.
- **Duplicate-name codes differ by master.** Suppliers return 409 `duplicate_code` and `duplicate_name`; customers and contractors return 409 `code_in_use` and `name_in_use`.
- **Purchase order `closed`.** The status exists in the schema and the triggers, but no workflow closes an order, so `closed_at` stays NULL.
- **Customer invoice lines are value-only.** The table has optional quantity and unit price columns (as supplier invoice lines do), but the API accepts only `description`, `project_code` and `amount_minor`; every line goes to 4000.
- **Currency is never an input** on supplier invoices, purchase orders and customer invoices: it is the party's currency. Standard supplier invoices cannot be raised against a contractor; self-bills are created only from a timesheet.
- **Credit notes cannot be cancelled** (no endpoint); a draft that is no longer wanted stays a draft or is rejected after submission.
- **The approval queue has no permission code**: it needs company access and returns only what the caller may decide.
- **`GET /exchange-rates` is group-wide** (permission held anywhere, no company parameter) and paged.
- **Payment journals** are prepared by the batch creator, approved by the batch approver and posted by the releaser (the plan said `posted_by` = the releaser; the preparer and approver were not specified).
- **Not built, by design:** requisitions, supplier and customer contacts, customer credit notes, contractor contracts, multi-level approvals, tolerances on the three-way match (zero tolerance), bank accounts other than 1010 (built on Day 5, 16.11), partial settlement of foreign-currency documents (receipts: built on Day 5; AP pays in full only), cash on account, FX revaluation (built on Day 5, 16.5) and rate maintenance (built on Day 5, 16.4). Exchange rates are synthetic.
- **No CSRF token** on the Day 3 writes either; the Day 1 and Day 2 position in section 7 stands.
- **Lists are paged** (`limit`/`offset`, `total`), unlike the Day 2 journals list, which is not.

## 13. Day 4 endpoints: banking, reconciliation, suspense, balance sheet reconciliations, opening balances

Thirty-four endpoints under `/api/v1`, all requiring the session cookie: 7 for bank accounts and CSV mappings, 4 for bank statements, 14 for reconciliations, 5 for the suspense register and 4 for balance sheet reconciliations (11 that only read, the statement preview included, and 23 that write). The accounting rules live in `backend/app/engines/banking/` (statements, matching, manual matching, adjustments, suspense, sign-off, balance sheet reconciliations) and `backend/app/engines/ledger/` (the opening-balance rules, `bank_ref`, `account_balance`); postings go through the ledger engine (`engines/ledger/subledger.py`). The API layer (`backend/app/api/{bank,reconciliations,suspense}.py` and `backend/app/services/{bank,bank_common,reconciliations,suspense,bsr,approvals}.py`) checks permissions per company, shapes the responses and owns the transaction. The OpenAPI file has the same paths and schemas; this section adds the behaviour it cannot carry. Day 4 also changes the journal, ledger and approval endpoints (13.9). Tables and columns are in `DATABASE_DESIGN.md` section 10 and `docs/database/data-dictionary.md`.

Nothing in this section is simulated: every figure on a reconciliation is computed by the engine from imported statement rows and the posted ledger, and every state change is a database write inside one transaction. What is not built is listed in section 15.

### 13.1 Conventions shared by every Day 4 endpoint

**Order of checks.** The first failing check decides the response:

1. No valid session: 401 `not_authenticated`, before request validation.
2. Request validation by the schema (types, bounds, patterns, unknown fields refused): 422 with FastAPI's list body (section 2).
3. Company and record: a record or company the caller cannot access is 404 `not_found`, identical to one that does not exist; a permission not held *in that company* is 403 `forbidden`.
4. Service guards where they exist: the preparer of an adjustment, a suspense clearance, a balance sheet reconciliation, or the preparer or submitter of a submitted reconciliation cannot reject it (403 `segregation_of_duties`).
5. The engine: status (409 `invalid_status`), segregation of duties (403 `segregation_of_duties`), then the rules (the 409 and 422 codes under each endpoint).

**Per-company permissions.** As Days 2 and 3: a permission is held in company X if a valid role assignment grants it for company X, or through a group-scope assignment, which counts in every company. The nine Day 4 permissions are in 13.2. `GET /balance-sheet-reconciliations` is judged as any one of three permissions; `GET /approvals` needs only access to the company.

**Transaction contract.** Every write runs in one transaction: success commits; any error rolls back everything, so a refused action leaves the data as it was. Posting a journal (an adjustment, a suspense clearance) happens inside the same transaction as the change to the adjustment or item, so an adjustment is never approved without its journal and a journal never posts without its adjustment. A database IntegrityError that slips past the engine returns 409 `conflict` ("The change conflicts with existing data; reload and try again.").

**Statuses.**

| Record | Statuses | Moves |
|---|---|---|
| Reconciliation | `in_progress`, `pending_signoff`, `closed` | submit moves `in_progress` to `pending_signoff`; sign-off moves it to `closed`; rejecting a sign-off returns it to `in_progress`. `closed` is final: nothing reopens it. |
| Adjustment | `pending_approval`, `posted`, `rejected` | approve posts; reject ends it (a new one may be proposed). |
| Suspense item | `open`, `pending_clearance`, `cleared` | prepare moves `open` to `pending_clearance`; approve clears it; reject returns it to `open`. |
| Balance sheet reconciliation | `prepared`, `reviewed`, `rejected` | review or reject from `prepared`; a rejected one may be replaced. |
| Bank transaction (row) | `unmatched`, `matched`, `duplicate` | set by import (R0) and by matching. |
| Exception | `open`, `resolved`, `excluded`, `timing`, `superseded` | `excluded` is a duplicate; `timing` an unpresented payment or deposit in transit (does not block sign-off); `superseded` is an earlier run's open or timing row, kept. |

**Segregation of duties** (engine, API and database): the approver of an adjustment is not its preparer; the approver of a suspense clearance is not its preparer; the signer of a reconciliation is neither its preparer nor its submitter (the preparer may submit); the reviewer of a balance sheet reconciliation is not its preparer; the approver of an opening-balance journal is not its preparer (`ck_journal_headers_approver_not_preparer`). The CHECK constraints are listed in `DATABASE_DESIGN.md` 10.7. The approval queue and `allowed_actions` hide what the caller may not do; the endpoints re-check everything.

**`allowed_actions`.** Reconciliations, matches, exceptions, adjustments, statements, suspense items, bank accounts and balance sheet rows carry `allowed_actions`, computed on the server for the caller from status, per-company permission, segregation of duties and, for reconciliations, the blocking reasons. The UI shows only these.

**Money and signs.** Amounts are integer `*_minor`. `bank_transactions.amount_minor`, suspense `amount_minor`, exception `amount_minor`, and the figures that can be negative are signed: positive is money in (a debit on the bank GL account), negative is money out. Statement CSV amounts and the stated opening and closing balances are parsed with `Decimal` from text, optional sign, correctly placed thousands commas, at most two decimals, never float. Figures of a reconciliation are in the bank account's currency (the transaction amounts of its GL account); figures in different currencies are never added.

**Statement import.** The request is JSON, not multipart: the file is read by the client as text and sent as `csv_text` (at most 1,000,000 bytes of UTF-8 and 5,000 data rows). A UTF-8 byte-order mark and blank lines are ignored; `row_number` counts data rows from 1 (header and blank lines excluded); a row outside the statement period is a row error. A bank transaction ID repeated within the file, or already stored for the account, is an R0 duplicate (compared exactly after trimming). The file identity is the SHA-256 of the whole text, so only a byte-identical file is "the same file".

**Matching rules** (scenario D, applied in this order, deterministic, per bank account's tolerance, fee keywords and accounts): R0 duplicate import; R1 auto-match (same signed amount, within the tolerance in days, and a match key of the ledger line inside the statement reference, both normalised: upper case, whitespace removed; a line's match keys are every non-empty reference on its journal: header reference, source reference and each line reference); R2 reference mismatch (same amount and dates, no reference match: a proposal, never auto-matched); R3 bank fee (a remaining row whose reference contains a fee keyword); R4 unmatched bank item; R5 timing differences (a remaining ledger line: `unpresented_payment` for a credit to the bank GL account, `deposit_in_transit` for a debit; no journal). Candidate ledger lines are the entries of the account's GL account up to the period end, not in an active match and not from the opening-balance journal; an unmatched line of an earlier period carries forward. A line in another transaction currency, or a revaluation line (transaction amount 0), raises `currency_mismatch` and blocks sign-off.

**Reconciliation figures.** Live from the ledger while the session is open; the sign-off snapshot once closed. Statement closing balance; ledger balance before adjustments (signed sum of the transaction amounts of entries on the GL account to the period end, without this session's adjustment journals; the opening balance included); adjustments; adjusted ledger balance; unadjusted difference (statement closing less ledger before adjustments); unpresented payments and deposits in transit (open R5 totals, positive); reconciled bank balance (closing less unpresented plus in transit); unreconciled difference (reconciled bank less adjusted ledger); and ten counts and totals, eight counts and two totals (`statement_rows_imported`, `duplicate_rows_excluded`, `auto_matched_pairs`, `reference_mismatch_count`, `bank_fee_rows`, `bank_fees_minor`, `unmatched_bank_rows`, `unmatched_bank_minor`, `unpresented_payment_count`, `deposit_in_transit_count`); the nine balances and the ten counts and totals are the 19 snapshot columns of a closed session.

**Lists.** Every Day 4 list takes `company_id` (required) and `limit` (1 to 200, default 50) and `offset`; the response is `{items, total}`. `GET /bank-accounts/{id}/mappings` returns the same shape with every mapping and takes no paging parameters.

**Error envelope.** As section 2: `{"detail": {"code", "message", ...extra}}`. Extra keys sit beside `code` and `message`: `detail.reasons` on `reconciliation_blocked`; `detail.blocking`, `detail.errors` and `detail.balance` on the statement import refusals; `detail.session_id` on `reconciliation_exists` (reconciliation start); `detail.adjustment_id` on `adjustment_pending`; `detail.bank_txn_id` on `adjustment_stale`; `detail.bank_total_minor`, `ledger_total_minor`, `difference_minor` on `totals_differ`; `detail.difference_minor` on `difference_not_zero`.

**Common errors.** Each endpoint lists its own; these are shared.

| Status | `code` | When |
|---|---|---|
| 401 | `not_authenticated` | no live session |
| 403 | `forbidden` | permission not held in the record's company |
| 404 | `not_found` | the record or company does not exist or is not accessible |
| 409 | `invalid_status` | the action needs another status |
| 403 | `segregation_of_duties` | the same person in two roles of one record |
| 409 | `period_not_open` | a journal's GL date is in a closed or future period (also 422 `period_not_found`) |
| 422 | `journal_invalid` | the ledger engine refused the journal; nothing was saved |
| 409 | `conflict` | a database constraint refused the change |
| 422 | list body | request-schema violation |

### 13.2 Day 4 permission catalogue

Nine permissions added by `backend/app/demo_data/day4_access.py`, judged per company. SYS_ADMIN and EMPLOYEE hold none; AUDITOR holds `bank.read` only.

| Permission | Meaning | Granted to roles |
|---|---|---|
| `bank.read` | View bank accounts, statements, reconciliations, suspense items, matching rules and CSV mappings. | `GROUP_FD`, `FD`, `FC`, `FM`, `TREASURY_ANALYST`, `AUDITOR` |
| `bank.accounts.manage` | Create and edit bank accounts and their CSV mappings. | `FC`, `TREASURY_ANALYST` |
| `bank.statements.import` | Preview and import bank statements. | `FM`, `TREASURY_ANALYST` |
| `bank.reconciliations.prepare` | Start a reconciliation, run matching, match and unmatch by hand, decide proposals, propose adjustments, prepare suspense clearances, submit for sign-off. | `FM`, `TREASURY_ANALYST` |
| `bank.reconciliations.approve` | Approve or reject adjustments and suspense clearances prepared by someone else; sign off or reject a reconciliation. | `GROUP_FD`, `FD`, `FC` |
| `gl.opening_balances.prepare` | Create, edit and submit the opening-balance (take-on) journal (instead of `gl.journals.prepare`). | `FC` |
| `gl.opening_balances.approve` | Approve, reject and post an opening-balance journal prepared by someone else (instead of `gl.journals.approve` and `gl.journals.post`). | `GROUP_FD`, `FD` |
| `gl.account_recs.prepare` | Prepare balance sheet reconciliations. | `FC`, `FM`, `TREASURY_ANALYST`, `PROJECT_ACCOUNTANT` |
| `gl.account_recs.review` | Review or reject balance sheet reconciliations prepared by someone else. | `GROUP_FD`, `FD`, `FC` |

In the demonstration data (MCUK) the bar journey for scenario D uses: `richard.ashworth` (Financial Controller) to prepare the opening balances, and to approve adjustments, sign off and review; `alison.crowther` (Finance Director) to approve and post the opening balances; `james.holloway` (Finance Manager) to prepare the manual journals L1, L2, L3, L8, L9 and the payroll stand-in; `harriet.lowe` (Treasury Analyst) to import, match, confirm proposals, prepare adjustments and submit.

### 13.3 Day 4 schemas

Generated from the live OpenAPI components. The Day 4 request schemas refuse unknown fields (422); `JournalInput` and `JournalLineInput` are the Day 2 schemas and ignore unknown fields. Bounds are those of the schema; the engine may be stricter (stated per endpoint).

**Request schemas**

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `BankAccountInput` | `bank_name` | string (min length 1; max length 100) | yes |
| `BankAccountInput` | `code` | string (pattern `^BA-(UK|EU|ME)-[A-Z]{3}-[0-9]{2}$`) | yes |
| `BankAccountInput` | `company_id` | integer (min 1; max 2147483647) | yes |
| `BankAccountInput` | `currency_code` | string (pattern `^[A-Z]{3}$`) | yes |
| `BankAccountInput` | `gl_account_code` | string (pattern `^[0-9]{4}$`) | yes |
| `BankAccountInput` | `is_active` | boolean | no |
| `BankAccountInput` | `masked_account_number` | string (min length 1; max length 20) | yes |
| `BankAccountInput` | `name` | string (min length 1; max length 100) | yes |
| `BankAccountInput` | `opened_on` | date or null | no |
| `BankAccountInput` | `purpose` | string (one of `operating`, `payroll`, `deposit`, `foreign_currency`) | yes |
| `StatementMappingInput` | `col_amount` | string (min length 1; max length 100) or null | no |
| `StatementMappingInput` | `col_bank_txn_id` | string (min length 1; max length 100) | yes |
| `StatementMappingInput` | `col_credit` | string (min length 1; max length 100) or null | no |
| `StatementMappingInput` | `col_date` | string (min length 1; max length 100) | yes |
| `StatementMappingInput` | `col_debit` | string (min length 1; max length 100) or null | no |
| `StatementMappingInput` | `col_reference` | string (min length 1; max length 100) | yes |
| `StatementMappingInput` | `date_format` | string (one of `YYYY-MM-DD`, `DD/MM/YYYY`) | yes |
| `StatementMappingInput` | `delimiter` | string (one of `,`, `;`, `(tab)`) | yes |
| `StatementMappingInput` | `has_header` | boolean | yes |
| `StatementMappingInput` | `name` | string (min length 1; max length 100) | yes |
| `StatementImportInput` | `bank_account_id` | integer (min 1; max 2147483647) | yes |
| `StatementImportInput` | `closing_balance` | string (min length 1; max length 30) | yes |
| `StatementImportInput` | `csv_text` | string (max length 5000000) | yes |
| `StatementImportInput` | `file_name` | string (min length 1; max length 200) | yes |
| `StatementImportInput` | `mapping_id` | integer (min 1; max 2147483647) | yes |
| `StatementImportInput` | `opening_balance` | string (min length 1; max length 30) | yes |
| `StatementImportInput` | `period_end` | date | yes |
| `StatementImportInput` | `period_start` | date | yes |
| `StatementImportInput` | `statement_reference` | string (min length 1; max length 50) | yes |
| `StartReconciliationInput` | `statement_id` | integer (min 1; max 2147483647) | yes |
| `ManualMatchInput` | `bank_transaction_ids` | array of integer (min 1; max 2147483647), 1 to 500 items | yes |
| `ManualMatchInput` | `ledger_entry_ids` | array of integer (min 1; max 2147483647), 1 to 500 items | yes |
| `ManualMatchInput` | `reason` | string (min length 5; max length 500) | yes |
| `ReasonInput` | `reason` | string (min length 5; max length 500) | yes |
| `AdjustmentInput` | `kind` | string (one of `bank_charges`, `suspense`) | yes |
| `ClearanceInput` | `account_code` | string (pattern `^[0-9]{4}$`) | yes |
| `ClearanceInput` | `counterparty_code` | string (min length 0; max length 30) or null | no |
| `ClearanceInput` | `counterparty_type` | string (one of `customer`, `supplier`) or null | no |
| `ClearanceInput` | `gl_date` | date | yes |
| `ClearanceInput` | `reason` | string (min length 5; max length 500) | yes |
| `BsrPrepareInput` | `account_code` | string (pattern `^[0-9]{4}$`) | yes |
| `BsrPrepareInput` | `company_id` | integer (min 1; max 2147483647) | yes |
| `BsrPrepareInput` | `explanation` | string (min length 1; max length 1000) | yes |
| `BsrPrepareInput` | `period_id` | integer (min 1; max 2147483647) | yes |
| `BsrPrepareInput` | `supporting_balance_minor` | integer (min -10000000000000; max 10000000000000) or null | no |
| `JournalInput` | `company_id` | integer (min 1; max 2147483647) | yes |
| `JournalInput` | `description` | string (min length 1; max length 500) | yes |
| `JournalInput` | `gl_date` | date | yes |
| `JournalInput` | `journal_type` | string (one of `standard`, `accrual`, `prepayment`, `reclassification`, `correction`) | yes |
| `JournalInput` | `lines` | array of JournalLineInput, 1 to 200 items | yes |
| `JournalInput` | `reference` | string (max length 50) or null | no |
| `JournalInput` | `source` | string (one of `manual`, `opening_balance`) | no |
| `JournalLineInput` | `account_code` | string (pattern `^[0-9]{4}$`) | yes |
| `JournalLineInput` | `amount_minor` | integer (min 1; max 10000000000000) | yes |
| `JournalLineInput` | `cost_centre_code` | string (max length 30) or null | no |
| `JournalLineInput` | `counterparty_code` | string (max length 30) or null | no |
| `JournalLineInput` | `counterparty_type` | string (one of `customer`, `supplier`) or null | no |
| `JournalLineInput` | `currency_code` | string (pattern `^[A-Z]{3}$`) or null | no |
| `JournalLineInput` | `description` | string (max length 200) or null | no |
| `JournalLineInput` | `exchange_rate` | string (pattern `^[0-9]{1,9}([.][0-9]{1,4})?$`) or null | no |
| `JournalLineInput` | `project_code` | string (max length 20) or null | no |
| `JournalLineInput` | `reference` | string (max length 50) or null | no |
| `JournalLineInput` | `side` | string (one of `Dr`, `Cr`) | yes |

**Response schemas** (fields of the top-level document; nested schemas such as `UserRef`, `JournalLink` and `GlAccountRef` are in `docs/api/openapi.json`)

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `BankAccountSummary` | `allowed_actions` | array of string (one of `edit`, `manage_mappings`) | yes |
| `BankAccountSummary` | `bank_name` | string | yes |
| `BankAccountSummary` | `code` | string | yes |
| `BankAccountSummary` | `company_id` | integer | yes |
| `BankAccountSummary` | `currency_code` | string | yes |
| `BankAccountSummary` | `gl_account` | GlAccountRef | yes |
| `BankAccountSummary` | `id` | integer | yes |
| `BankAccountSummary` | `is_active` | boolean | yes |
| `BankAccountSummary` | `last_reconciled_period_end` | date or null | yes |
| `BankAccountSummary` | `ledger_balance_minor` | integer | yes |
| `BankAccountSummary` | `masked_account_number` | string | yes |
| `BankAccountSummary` | `name` | string | yes |
| `BankAccountSummary` | `opened_on` | date or null | yes |
| `BankAccountSummary` | `purpose` | string (one of `operating`, `payroll`, `deposit`, `foreign_currency`) | yes |
| `BankAccountDetail` | `allowed_actions` | array of string (one of `edit`, `manage_mappings`) | yes |
| `BankAccountDetail` | `bank_name` | string | yes |
| `BankAccountDetail` | `code` | string | yes |
| `BankAccountDetail` | `company_id` | integer | yes |
| `BankAccountDetail` | `currency_code` | string | yes |
| `BankAccountDetail` | `gl_account` | GlAccountRef | yes |
| `BankAccountDetail` | `id` | integer | yes |
| `BankAccountDetail` | `is_active` | boolean | yes |
| `BankAccountDetail` | `last_reconciled_period_end` | date or null | yes |
| `BankAccountDetail` | `ledger_balance_minor` | integer | yes |
| `BankAccountDetail` | `mappings` | array of StatementMapping | yes |
| `BankAccountDetail` | `masked_account_number` | string | yes |
| `BankAccountDetail` | `name` | string | yes |
| `BankAccountDetail` | `opened_on` | date or null | yes |
| `BankAccountDetail` | `purpose` | string (one of `operating`, `payroll`, `deposit`, `foreign_currency`) | yes |
| `BankAccountDetail` | `reconciliations` | array of ReconciliationSummary | yes |
| `BankAccountDetail` | `rules` | ReconciliationRules | yes |
| `BankAccountDetail` | `statements` | array of BankStatementSummary | yes |
| `ReconciliationRules` | `date_tolerance_days` | integer | yes |
| `ReconciliationRules` | `fee_account` | GlAccountRef | yes |
| `ReconciliationRules` | `fee_keywords` | string | yes |
| `ReconciliationRules` | `suspense_account` | GlAccountRef | yes |
| `StatementMapping` | `bank_account_id` | integer | yes |
| `StatementMapping` | `col_amount` | string or null | yes |
| `StatementMapping` | `col_bank_txn_id` | string | yes |
| `StatementMapping` | `col_credit` | string or null | yes |
| `StatementMapping` | `col_date` | string | yes |
| `StatementMapping` | `col_debit` | string or null | yes |
| `StatementMapping` | `col_reference` | string | yes |
| `StatementMapping` | `date_format` | string (one of `YYYY-MM-DD`, `DD/MM/YYYY`) | yes |
| `StatementMapping` | `delimiter` | string (one of `,`, `;`, `(tab)`) | yes |
| `StatementMapping` | `has_header` | boolean | yes |
| `StatementMapping` | `id` | integer | yes |
| `StatementMapping` | `name` | string | yes |
| `BankAccountRef` | `code` | string | yes |
| `BankAccountRef` | `currency_code` | string | yes |
| `BankAccountRef` | `gl_account` | GlAccountRef | yes |
| `BankAccountRef` | `id` | integer | yes |
| `BankAccountRef` | `name` | string | yes |
| `BankStatementSummary` | `bank_account` | BankAccountRef | yes |
| `BankStatementSummary` | `closing_balance_minor` | integer | yes |
| `BankStatementSummary` | `company_id` | integer | yes |
| `BankStatementSummary` | `currency_code` | string | yes |
| `BankStatementSummary` | `duplicates_excluded` | integer | yes |
| `BankStatementSummary` | `file_name` | string | yes |
| `BankStatementSummary` | `id` | integer | yes |
| `BankStatementSummary` | `imported_at` | date-time | yes |
| `BankStatementSummary` | `imported_by` | UserRef | yes |
| `BankStatementSummary` | `opening_balance_minor` | integer | yes |
| `BankStatementSummary` | `period_end` | date | yes |
| `BankStatementSummary` | `period_start` | date | yes |
| `BankStatementSummary` | `reconciliation` | ReconciliationLink or null | yes |
| `BankStatementSummary` | `rows_imported` | integer | yes |
| `BankStatementSummary` | `statement_reference` | string | yes |
| `BankStatement` | `allowed_actions` | array of string | yes |
| `BankStatement` | `bank_account` | BankAccountRef | yes |
| `BankStatement` | `closing_balance_minor` | integer | yes |
| `BankStatement` | `company_id` | integer | yes |
| `BankStatement` | `currency_code` | string | yes |
| `BankStatement` | `duplicates_excluded` | integer | yes |
| `BankStatement` | `file_name` | string | yes |
| `BankStatement` | `id` | integer | yes |
| `BankStatement` | `imported_at` | date-time | yes |
| `BankStatement` | `imported_by` | UserRef | yes |
| `BankStatement` | `opening_balance_minor` | integer | yes |
| `BankStatement` | `period_end` | date | yes |
| `BankStatement` | `period_start` | date | yes |
| `BankStatement` | `reconciliation` | ReconciliationLink or null | yes |
| `BankStatement` | `rows` | array of BankTransactionRow | yes |
| `BankStatement` | `rows_imported` | integer | yes |
| `BankStatement` | `statement_reference` | string | yes |
| `ReconciliationLink` | `id` | integer | yes |
| `ReconciliationLink` | `session_number` | string | yes |
| `ReconciliationLink` | `status` | string (one of `in_progress`, `pending_signoff`, `closed`) | yes |
| `StatementPreview` | `already_imported` | boolean | yes |
| `StatementPreview` | `balance_check` | BalanceCheck | yes |
| `StatementPreview` | `currency_code` | string | yes |
| `StatementPreview` | `duplicate_count` | integer | yes |
| `StatementPreview` | `error_count` | integer | yes |
| `StatementPreview` | `row_count` | integer | yes |
| `StatementPreview` | `rows` | array of StatementPreviewRow | yes |
| `StatementPreviewRow` | `amount_minor` | integer or null | yes |
| `StatementPreviewRow` | `bank_txn_id` | string or null | yes |
| `StatementPreviewRow` | `duplicate_of_row_number` | integer or null | yes |
| `StatementPreviewRow` | `errors` | array of string | yes |
| `StatementPreviewRow` | `is_duplicate` | boolean | yes |
| `StatementPreviewRow` | `reference` | string or null | yes |
| `StatementPreviewRow` | `row_number` | integer | yes |
| `StatementPreviewRow` | `txn_date` | date or null | yes |
| `BalanceCheck` | `agrees` | boolean | yes |
| `BalanceCheck` | `closing_balance_minor` | integer | yes |
| `BalanceCheck` | `computed_closing_minor` | integer | yes |
| `BalanceCheck` | `difference_minor` | integer | yes |
| `BalanceCheck` | `opening_balance_minor` | integer | yes |
| `BalanceCheck` | `rows_counted` | integer | yes |
| `BalanceCheck` | `rows_net_minor` | integer | yes |
| `BankTransactionRow` | `amount_minor` | integer | yes |
| `BankTransactionRow` | `bank_txn_id` | string | yes |
| `BankTransactionRow` | `duplicate_of_id` | integer or null | yes |
| `BankTransactionRow` | `exception_type` | string (one of `duplicate_import`, `reference_mismatch`, `bank_fee`, `unmatched_bank`, `unpresented_payment`, `deposit_in_transit`, `currency_mismatch`) or null | yes |
| `BankTransactionRow` | `id` | integer | yes |
| `BankTransactionRow` | `match_rule` | string (one of `R1`, `manual`, `R2_confirmed`, `adjustment`) or null | yes |
| `BankTransactionRow` | `reference` | string | yes |
| `BankTransactionRow` | `row_number` | integer | yes |
| `BankTransactionRow` | `status` | string (one of `unmatched`, `matched`, `duplicate`) | yes |
| `BankTransactionRow` | `txn_date` | date | yes |
| `ReconciliationSummary` | `bank_account` | BankAccountRef | yes |
| `ReconciliationSummary` | `company_id` | integer | yes |
| `ReconciliationSummary` | `created_at` | date-time | yes |
| `ReconciliationSummary` | `id` | integer | yes |
| `ReconciliationSummary` | `open_exceptions` | integer | yes |
| `ReconciliationSummary` | `period_end` | date | yes |
| `ReconciliationSummary` | `period_start` | date | yes |
| `ReconciliationSummary` | `prepared_by` | UserRef | yes |
| `ReconciliationSummary` | `session_number` | string | yes |
| `ReconciliationSummary` | `signed_off_at` | date-time or null | yes |
| `ReconciliationSummary` | `signed_off_by` | UserRef or null | yes |
| `ReconciliationSummary` | `statement_id` | integer | yes |
| `ReconciliationSummary` | `statement_reference` | string | yes |
| `ReconciliationSummary` | `status` | string (one of `in_progress`, `pending_signoff`, `closed`) | yes |
| `ReconciliationSummary` | `unreconciled_difference_minor` | integer | yes |
| `Reconciliation` | `adjustments` | array of ReconAdjustment | yes |
| `Reconciliation` | `allowed_actions` | array of string (one of `run_matching`, `manual_match`, `decide_proposal`, `propose_adjustment`, `submit`, `sign_off`, `reject_signoff`) | yes |
| `Reconciliation` | `bank_account` | BankAccountRef | yes |
| `Reconciliation` | `company_id` | integer | yes |
| `Reconciliation` | `created_at` | date-time | yes |
| `Reconciliation` | `exceptions` | array of ReconException | yes |
| `Reconciliation` | `figures` | ReconciliationFigures | yes |
| `Reconciliation` | `id` | integer | yes |
| `Reconciliation` | `ledger_lines` | array of ReconLedgerLine | yes |
| `Reconciliation` | `matches` | array of ReconMatch | yes |
| `Reconciliation` | `open_exceptions` | integer | yes |
| `Reconciliation` | `period_end` | date | yes |
| `Reconciliation` | `period_start` | date | yes |
| `Reconciliation` | `prepared_by` | UserRef | yes |
| `Reconciliation` | `rows` | array of ReconStatementRow | yes |
| `Reconciliation` | `rules` | ReconciliationRules | yes |
| `Reconciliation` | `session_number` | string | yes |
| `Reconciliation` | `signed_off_at` | date-time or null | yes |
| `Reconciliation` | `signed_off_by` | UserRef or null | yes |
| `Reconciliation` | `signoff_rejection` | SignoffRejection or null | yes |
| `Reconciliation` | `statement_id` | integer | yes |
| `Reconciliation` | `statement_reference` | string | yes |
| `Reconciliation` | `status` | string (one of `in_progress`, `pending_signoff`, `closed`) | yes |
| `Reconciliation` | `submitted_at` | date-time or null | yes |
| `Reconciliation` | `submitted_by` | UserRef or null | yes |
| `Reconciliation` | `unreconciled_difference_minor` | integer | yes |
| `ReconciliationFigures` | `adjusted_ledger_balance_minor` | integer | yes |
| `ReconciliationFigures` | `adjustments_minor` | integer | yes |
| `ReconciliationFigures` | `auto_matched_pairs` | integer | yes |
| `ReconciliationFigures` | `bank_fee_rows` | integer | yes |
| `ReconciliationFigures` | `bank_fees_minor` | integer | yes |
| `ReconciliationFigures` | `currency_code` | string | yes |
| `ReconciliationFigures` | `deposit_in_transit_count` | integer | yes |
| `ReconciliationFigures` | `deposits_in_transit_minor` | integer | yes |
| `ReconciliationFigures` | `duplicate_rows_excluded` | integer | yes |
| `ReconciliationFigures` | `is_snapshot` | boolean | yes |
| `ReconciliationFigures` | `ledger_balance_before_adjustments_minor` | integer | yes |
| `ReconciliationFigures` | `reconciled_bank_balance_minor` | integer | yes |
| `ReconciliationFigures` | `reference_mismatch_count` | integer | yes |
| `ReconciliationFigures` | `statement_closing_balance_minor` | integer | yes |
| `ReconciliationFigures` | `statement_rows_imported` | integer | yes |
| `ReconciliationFigures` | `unadjusted_difference_minor` | integer | yes |
| `ReconciliationFigures` | `unmatched_bank_minor` | integer | yes |
| `ReconciliationFigures` | `unmatched_bank_rows` | integer | yes |
| `ReconciliationFigures` | `unpresented_payment_count` | integer | yes |
| `ReconciliationFigures` | `unpresented_payments_minor` | integer | yes |
| `ReconciliationFigures` | `unreconciled_difference_minor` | integer | yes |
| `ReconStatementRow` | `amount_minor` | integer | yes |
| `ReconStatementRow` | `bank_txn_id` | string | yes |
| `ReconStatementRow` | `duplicate_of_id` | integer or null | yes |
| `ReconStatementRow` | `id` | integer | yes |
| `ReconStatementRow` | `reference` | string | yes |
| `ReconStatementRow` | `row_number` | integer | yes |
| `ReconStatementRow` | `status` | string (one of `unmatched`, `matched`, `duplicate`) | yes |
| `ReconStatementRow` | `txn_date` | date | yes |
| `ReconLedgerLine` | `amount_minor` | integer | yes |
| `ReconLedgerLine` | `bank_ref` | string or null | yes |
| `ReconLedgerLine` | `currency_code` | string | yes |
| `ReconLedgerLine` | `description` | string or null | yes |
| `ReconLedgerLine` | `gl_date` | date | yes |
| `ReconLedgerLine` | `journal` | JournalLink or null | yes |
| `ReconLedgerLine` | `ledger_entry_id` | integer | yes |
| `ReconLedgerLine` | `reference` | string or null | yes |
| `ReconLedgerLine` | `source_document` | LedgerSourceDocument or null | yes |
| `LedgerSourceDocument` | `id` | integer | yes |
| `LedgerSourceDocument` | `number` | string | yes |
| `LedgerSourceDocument` | `type` | string | yes |
| `ReconMatch` | `allowed_actions` | array of string | yes |
| `ReconMatch` | `bank_transaction_ids` | array of integer | yes |
| `ReconMatch` | `created_at` | date-time | yes |
| `ReconMatch` | `created_by` | UserRef | yes |
| `ReconMatch` | `id` | integer | yes |
| `ReconMatch` | `ledger_entry_ids` | array of integer | yes |
| `ReconMatch` | `match_type` | string (one of `auto`, `manual`, `adjustment`) | yes |
| `ReconMatch` | `reason` | string or null | yes |
| `ReconMatch` | `reversal_reason` | string or null | yes |
| `ReconMatch` | `reversed_at` | date-time or null | yes |
| `ReconMatch` | `reversed_by` | UserRef or null | yes |
| `ReconMatch` | `rule` | string (one of `R1`, `manual`, `R2_confirmed`, `adjustment`) | yes |
| `ReconMatch` | `status` | string (one of `active`, `reversed`) | yes |
| `ReconException` | `adjustment_id` | integer or null | yes |
| `ReconException` | `allowed_actions` | array of string (one of `confirm`, `reject`) | yes |
| `ReconException` | `amount_minor` | integer | yes |
| `ReconException` | `bank_transaction_id` | integer or null | yes |
| `ReconException` | `exception_type` | string (one of `duplicate_import`, `reference_mismatch`, `bank_fee`, `unmatched_bank`, `unpresented_payment`, `deposit_in_transit`, `currency_mismatch`) | yes |
| `ReconException` | `id` | integer | yes |
| `ReconException` | `ledger_entry_id` | integer or null | yes |
| `ReconException` | `match_id` | integer or null | yes |
| `ReconException` | `note` | string or null | yes |
| `ReconException` | `resolution` | string or null | yes |
| `ReconException` | `resolved_at` | date-time or null | yes |
| `ReconException` | `resolved_by` | UserRef or null | yes |
| `ReconException` | `rule` | string (one of `R0`, `R2`, `R3`, `R4`, `R5`, `currency`) | yes |
| `ReconException` | `status` | string (one of `open`, `resolved`, `excluded`, `timing`, `superseded`) | yes |
| `ReconAdjustment` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `ReconAdjustment` | `approved_at` | date-time or null | yes |
| `ReconAdjustment` | `approved_by` | UserRef or null | yes |
| `ReconAdjustment` | `gl_date` | date | yes |
| `ReconAdjustment` | `id` | integer | yes |
| `ReconAdjustment` | `journal` | JournalLink or null | yes |
| `ReconAdjustment` | `kind` | string (one of `bank_charges`, `suspense`) | yes |
| `ReconAdjustment` | `lines` | array of AdjustmentLine | yes |
| `ReconAdjustment` | `prepared_at` | date-time | yes |
| `ReconAdjustment` | `prepared_by` | UserRef | yes |
| `ReconAdjustment` | `rejected_at` | date-time or null | yes |
| `ReconAdjustment` | `rejected_by` | UserRef or null | yes |
| `ReconAdjustment` | `rejection_reason` | string or null | yes |
| `ReconAdjustment` | `status` | string (one of `pending_approval`, `posted`, `rejected`) | yes |
| `ReconAdjustment` | `total_minor` | integer | yes |
| `AdjustmentLine` | `account` | GlAccountRef | yes |
| `AdjustmentLine` | `amount_minor` | integer | yes |
| `AdjustmentLine` | `bank_ref` | string | yes |
| `AdjustmentLine` | `line_number` | integer | yes |
| `AdjustmentLine` | `side` | string (one of `Dr`, `Cr`) | yes |
| `SignoffRejection` | `reason` | string | yes |
| `SignoffRejection` | `rejected_at` | date-time | yes |
| `SignoffRejection` | `rejected_by` | UserRef | yes |
| `SuspenseItem` | `age_days` | integer | yes |
| `SuspenseItem` | `allowed_actions` | array of string (one of `prepare_clearance`, `approve_clearance`, `reject_clearance`) | yes |
| `SuspenseItem` | `amount_minor` | integer | yes |
| `SuspenseItem` | `bank_account` | BankAccountRef | yes |
| `SuspenseItem` | `bank_transaction` | SuspenseBankTransaction | yes |
| `SuspenseItem` | `clearance` | SuspenseClearance or null | yes |
| `SuspenseItem` | `company_id` | integer | yes |
| `SuspenseItem` | `currency_code` | string | yes |
| `SuspenseItem` | `id` | integer | yes |
| `SuspenseItem` | `journal` | JournalLink or null | yes |
| `SuspenseItem` | `opened_on` | date | yes |
| `SuspenseItem` | `session` | SuspenseSession or null | yes |
| `SuspenseItem` | `status` | string (one of `open`, `pending_clearance`, `cleared`) | yes |
| `SuspenseBankTransaction` | `bank_txn_id` | string | yes |
| `SuspenseBankTransaction` | `id` | integer | yes |
| `SuspenseBankTransaction` | `reference` | string | yes |
| `SuspenseBankTransaction` | `txn_date` | date | yes |
| `SuspenseSession` | `id` | integer | yes |
| `SuspenseSession` | `session_number` | string | yes |
| `SuspenseClearance` | `account` | GlAccountRef | yes |
| `SuspenseClearance` | `approved_at` | date-time or null | yes |
| `SuspenseClearance` | `approved_by` | UserRef or null | yes |
| `SuspenseClearance` | `counterparty_code` | string or null | yes |
| `SuspenseClearance` | `counterparty_type` | string (one of `customer`, `supplier`) or null | yes |
| `SuspenseClearance` | `gl_date` | date | yes |
| `SuspenseClearance` | `journal` | JournalLink or null | yes |
| `SuspenseClearance` | `prepared_at` | date-time | yes |
| `SuspenseClearance` | `prepared_by` | UserRef | yes |
| `SuspenseClearance` | `reason` | string | yes |
| `BsrOverview` | `company_id` | integer | yes |
| `BsrOverview` | `period` | BsrPeriod | yes |
| `BsrOverview` | `rows` | array of BsrRow | yes |
| `BsrPeriod` | `end_date` | date | yes |
| `BsrPeriod` | `id` | integer | yes |
| `BsrPeriod` | `name` | string | yes |
| `BsrPeriod` | `start_date` | date | yes |
| `BsrPeriod` | `status` | string (one of `future`, `open`, `closed`) | yes |
| `BsrRow` | `account` | BsrAccountRef | yes |
| `BsrRow` | `allowed_actions` | array of string (one of `prepare`, `review`, `reject`) | yes |
| `BsrRow` | `currency_code` | string | yes |
| `BsrRow` | `difference_minor` | integer or null | yes |
| `BsrRow` | `gl_balance_minor` | integer | yes |
| `BsrRow` | `reconciliation` | BsrReconciliation or null | yes |
| `BsrRow` | `support_note` | string or null | yes |
| `BsrRow` | `support_source` | string (one of `bank_reconciliation`, `sub_ledger`, `suspense_register`, `manual`) | yes |
| `BsrRow` | `supporting_balance_minor` | integer or null | yes |
| `BsrAccountRef` | `account_type` | string | yes |
| `BsrAccountRef` | `code` | string | yes |
| `BsrAccountRef` | `id` | integer | yes |
| `BsrAccountRef` | `name` | string | yes |
| `BsrReconciliation` | `difference_minor` | integer | yes |
| `BsrReconciliation` | `explanation` | string | yes |
| `BsrReconciliation` | `gl_balance_minor` | integer | yes |
| `BsrReconciliation` | `id` | integer | yes |
| `BsrReconciliation` | `prepared_at` | date-time | yes |
| `BsrReconciliation` | `prepared_by` | UserRef | yes |
| `BsrReconciliation` | `rejected_at` | date-time or null | yes |
| `BsrReconciliation` | `rejected_by` | UserRef or null | yes |
| `BsrReconciliation` | `rejection_reason` | string or null | yes |
| `BsrReconciliation` | `reviewed_at` | date-time or null | yes |
| `BsrReconciliation` | `reviewed_by` | UserRef or null | yes |
| `BsrReconciliation` | `status` | string (one of `prepared`, `reviewed`, `rejected`) | yes |
| `BsrReconciliation` | `supporting_balance_minor` | integer | yes |
| `ApprovalItem` | `action` | string (one of `approve`, `release`, `sign_off`, `review`) | yes |
| `ApprovalItem` | `amount_minor` | integer | yes |
| `ApprovalItem` | `counterparty` | string | yes |
| `ApprovalItem` | `currency_code` | string | yes |
| `ApprovalItem` | `id` | integer | yes |
| `ApprovalItem` | `number` | string | yes |
| `ApprovalItem` | `period_id` | integer or null | no |
| `ApprovalItem` | `submitted_at` | date-time or null | yes |
| `ApprovalItem` | `type` | string (one of `purchase_order`, `supplier_invoice`, `supplier_credit_note`, `payment_batch`, `timesheet`, `customer_invoice`, `customer_receipt`, `bank_adjustment`, `reconciliation_signoff`, `suspense_clearance`, `opening_balance_journal`, `bsr_review`) | yes |

### 13.4 Bank accounts and CSV mappings

#### GET /api/v1/bank-accounts

- **Method:** GET. Success status: 200.
- **Purpose:** List the bank accounts of one company by code, each with the ledger balance in the account's own currency, the period end of its latest closed reconciliation and the caller's `allowed_actions` (`edit`, `manage_mappings`).
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `Page[BankAccountSummary]` (`{items, total}`).
- **Validation:** `company_id` required; `limit` 1 to 200 (default 50), `offset` from 0. `ledger_balance_minor` is the signed sum (debit +, credit -) of the transaction amounts of every posted entry on the account's GL account in the account's currency, whatever the date. `last_reconciled_period_end` is the greatest period end of the account's `closed` sessions, or null.
- **Permissions:** `bank.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `bank_accounts`, `chart_of_accounts`, `ledger_entries`, `reconciliation_sessions`.
- **Audit effects:** None.

#### GET /api/v1/bank-accounts/{account_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One bank account with its matching rules (tolerance, fee keywords, fee account, suspense account), its CSV mappings, its statements (newest period first) and its reconciliations (newest first).
- **Request schema:** Path: `account_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `BankAccountDetail`.
- **Validation:** Path id only.
- **Permissions:** `bank.read` in the account's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: as the list, plus `reconciliation_rules`, `statement_import_mappings`, `bank_statements`.
- **Audit effects:** None.

#### POST /api/v1/bank-accounts

- **Method:** POST. Success status: 201.
- **Purpose:** Create a bank account and, with it, its matching rules (tolerance 3 days, fee keywords `FEE,CHARGE`, fee account 6500, suspense account 2900: the scenario D values).
- **Request schema:** Body: `BankAccountInput` (section 13.3).
- **Response schema:** 201 `BankAccountDetail`.
- **Validation:** The schema first: `code` matches `BA-{UK|EU|ME}-{CCY}-{NN}`, `gl_account_code` is four digits, unknown fields are refused. Then the engine, which stops at the first error and saves nothing: the code must carry the company's prefix and the account's currency (422 `invalid_bank_account_code`); the currency must exist and be active (422 `unknown_currency`, `inactive_currency`); `purpose` one of `operating`, `payroll`, `deposit`, `foreign_currency` (422 `invalid_purpose`); `masked_account_number` of the synthetic form `SYN-****NNNN` (422 `invalid_masked_number`); the GL account must exist, be active and be an asset account (422 `invalid_gl_account`); the code unused (409 `duplicate_code`); the GL account not already linked to a bank account of the company (409 `duplicate_gl_account`); the rules' accounts valid (422 `invalid_rule_account`, only if the chart lacks an active 6500 or 2900).
- **Permissions:** `bank.accounts.manage` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `duplicate_code`, `duplicate_gl_account`; 422 `invalid_bank_account_code`, `invalid_gl_account`, `unknown_currency`, `inactive_currency`, `invalid_purpose`, `invalid_masked_number`, `invalid_text`, `invalid_date`, `invalid_rule_account`.
- **Database effects:** One transaction. Inserts one `bank_accounts` row and one `reconciliation_rules` row, and two `audit_logs` rows. `UNIQUE (company_id, gl_account_id)` and the `code` CHECKs back the engine checks.
- **Audit effects:** `bank_account.created`, `detail_json` `{code, currency, gl_account}`; `bank_account.rules_created`.

#### PUT /api/v1/bank-accounts/{account_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Change a bank account's name, bank name, masked number, purpose, opening date, active flag or GL account. The body is the whole `BankAccountInput`: the code is required by the schema but is fixed and ignored, and an omitted `is_active` is read as true and an omitted `opened_on` as null (the call replaces those fields).
- **Request schema:** Body: `BankAccountInput` (section 13.3). Path: `account_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `BankAccountDetail`.
- **Validation:** As create for the fields it changes. `company_id` and `currency_code` must equal the stored values (422 `immutable_field`). The GL account cannot change once the account has a statement (409 `gl_account_locked`) and cannot move to a GL account that already belongs to another bank account of the company (409 `duplicate_gl_account`). `masked_account_number`, `purpose`, `gl_account_code` as create.
- **Permissions:** `bank.accounts.manage` in the account's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `gl_account_locked`, `duplicate_gl_account`; 422 `immutable_field`, `invalid_gl_account`, `invalid_purpose`, `invalid_masked_number`, `invalid_text`, `invalid_date`.
- **Database effects:** Updates the `bank_accounts` row (`updated_at`); one `audit_logs` row. The reconciliation rules are not touched.
- **Audit effects:** `bank_account.updated`, `detail_json` `{changed: [field names]}`.

#### GET /api/v1/bank-accounts/{account_id}/mappings

- **Method:** GET. Success status: 200.
- **Purpose:** List the CSV mappings saved for a bank account.
- **Request schema:** Path: `account_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Page[StatementMapping]` (`{items, total}`; not paged, every mapping of the account in id order).
- **Validation:** Path id only.
- **Permissions:** `bank.read` in the account's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `statement_import_mappings`.
- **Audit effects:** None.

#### POST /api/v1/bank-accounts/{account_id}/mappings

- **Method:** POST. Success status: 201.
- **Purpose:** Save a CSV mapping for a bank account: which columns hold the bank transaction ID, date, reference and amount.
- **Request schema:** Body: `StatementMappingInput` (section 13.3). Path: `account_id` (integer, 1 to 2147483647).
- **Response schema:** 201 `StatementMapping`.
- **Validation:** The schema first (`delimiter` one of comma, semicolon, tab; `date_format` `YYYY-MM-DD` or `DD/MM/YYYY`). Then the engine: either one signed `col_amount`, or both `col_debit` and `col_credit`, never both forms and never half (422 `invalid_mapping`); without a header row every column must be a 1-based number written as digits; every field needs its own column (422 `invalid_mapping`); the name must be unused on the account (409 `duplicate_name`).
- **Permissions:** `bank.accounts.manage` in the account's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `duplicate_name`; 422 `invalid_mapping`, `invalid_text`.
- **Database effects:** Inserts one `statement_import_mappings` row; one `audit_logs` row. CHECK `amount_xor_debit_credit` and `UNIQUE (bank_account_id, name)` back the engine.
- **Audit effects:** `statement_mapping.created`, `detail_json` `{bank_account, name}`.

#### PUT /api/v1/statement-mappings/{mapping_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Replace a CSV mapping's fields (the whole `StatementMappingInput`).
- **Request schema:** Body: `StatementMappingInput` (section 13.3). Path: `mapping_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `StatementMapping`.
- **Validation:** As create; the merged result is validated as a whole. A new name must be unused on the account (409 `duplicate_name`). A mapping already used by an imported statement can still be edited: the statement keeps its `mapping_id` and its rows are not re-read.
- **Permissions:** `bank.accounts.manage` in the mapping's company (the mapping's account decides it).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `duplicate_name`; 422 `invalid_mapping`, `invalid_text`.
- **Database effects:** Updates the `statement_import_mappings` row; one `audit_logs` row.
- **Audit effects:** `statement_mapping.updated`, `detail_json` `{changed: [field names]}`.


### 13.5 Bank statements

#### POST /api/v1/bank-statements/preview

- **Method:** POST. Success status: 200.
- **Purpose:** Parse a statement CSV with a saved mapping exactly as an import would, and report what would happen. Nothing is saved and nothing is audited. Shows every row with its parsed date, reference and signed amount, the errors of each row, the R0 duplicates (a repeated bank transaction ID within the file, in row order, or one already stored for the account) and the balance check: opening balance plus the non-duplicate rows against the stated closing balance.
- **Request schema:** Body: `StatementImportInput` (section 13.3).
- **Response schema:** 200 `StatementPreview`.
- **Validation:** Body `StatementImportInput`. File-level problems are errors (422 `missing_column`, `empty_file`, `no_rows`, `too_many_rows` (more than 5,000 data rows), `invalid_csv`, `invalid_period`; 413 `file_too_large` over 1,000,000 bytes). Row problems are returned in `rows[].errors` (the preview answers 200): a missing or over-long (more than 30 characters) transaction ID, a date that is not in the mapping's format or is outside the statement period, a reference over 200 characters, and an amount that is empty, has more than two decimals, is zero, is over the maximum, has both a debit and a credit, or has a negative debit or credit. Amounts are parsed with `Decimal` from text (optional sign, correctly placed thousands commas, at most two decimals), never float. `balance_check.agrees` is true only when the difference is zero and no row has an error. `already_imported` is true when the same file (SHA-256 of the text) was imported for the account; the preview does not report a period overlap, the import does.
- **Permissions:** `bank.statements.import` in the bank account's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 413 `file_too_large` (over 1,000,000 bytes of UTF-8); 422 `invalid_period`, `mapping_wrong_account`, `invalid_file`, `invalid_csv`, `empty_file`, `missing_column`, `no_rows`, `too_many_rows`, `invalid_text`, `invalid_date`, `invalid_amount`; 404 `not_found` (bank account or mapping); 409 `bank_account_inactive`.
- **Database effects:** Read-only: `bank_accounts`, `statement_import_mappings`, `bank_transactions` (for R0), `bank_statements`.
- **Audit effects:** None.

#### POST /api/v1/bank-statements

- **Method:** POST. Success status: 201.
- **Purpose:** Import a statement: store the statement and every row, duplicates included. A duplicate (R0) is stored with status `duplicate` and `duplicate_of_id` and takes no part in matching or in the balance check.
- **Request schema:** Body: `StatementImportInput` (section 13.3).
- **Response schema:** 201 `BankStatement` (rows with their status; no reconciliation yet).
- **Validation:** As the preview, then the import is refused, nothing saved, when: the same file was already imported for the account (409 `statement_already_imported`); the period overlaps an earlier statement of the account (409 `statement_period_overlap`); any row has an error (422 `statement_has_errors`); or opening balance plus the non-duplicate rows does not equal the stated closing balance (422 `statement_unbalanced`, the message carries the sentence "Opening ... + n rows (...) = ..., does not agree to the stated closing balance ... (difference ...)"). When several apply, the first of those in that order names the error; `detail.blocking` lists all of them, `detail.errors` the row errors (`{row_number, line_number, field, code, message}`) and `detail.balance` the balance check.
- **Permissions:** `bank.statements.import` in the bank account's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `statement_already_imported`, `statement_period_overlap`; 422 `statement_has_errors`, `statement_unbalanced`; and as the preview: 413 `file_too_large` (over 1,000,000 bytes of UTF-8); 422 `invalid_period`, `mapping_wrong_account`, `invalid_file`, `invalid_csv`, `empty_file`, `missing_column`, `no_rows`, `too_many_rows`, `invalid_text`, `invalid_date`, `invalid_amount`; 404 `not_found` (bank account or mapping); 409 `bank_account_inactive`.
- **Database effects:** One transaction. Inserts one `bank_statements` row (with `file_sha256`, `rows_imported`, `duplicates_excluded`) and one `bank_transactions` row per data row (status `unmatched` or `duplicate`), and one `audit_logs` row. `UNIQUE (bank_account_id, file_sha256)` and the partial unique index on (`bank_account_id`, `bank_txn_id`) WHERE `status <> 'duplicate'` back the engine; a database IntegrityError that gets past it is 409 `conflict`.
- **Audit effects:** `bank_statement.imported`, `detail_json` `{bank_account, statement_reference, rows, duplicates, file_sha256, closing_balance_minor}`.

#### GET /api/v1/bank-statements

- **Method:** GET. Success status: 200.
- **Purpose:** List the imported statements of one company, newest period first, optionally for one bank account. Each carries the link to its reconciliation, if one was started.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `bank_account_id`: integer (min 1; max 2147483647) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `Page[BankStatementSummary]` (`{items, total}`).
- **Validation:** `company_id` required; `bank_account_id` optional; `limit` 1 to 200 (default 50), `offset`.
- **Permissions:** `bank.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `bank_statements`, `bank_accounts`, `reconciliation_sessions`, `users`.
- **Audit effects:** None.

#### GET /api/v1/bank-statements/{statement_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One statement with every row: its status, the duplicate flag and original, the rule of its active match (`match_rule`) and its open or excluded exception type. Before a reconciliation exists the rows carry neither. `allowed_actions` is `start_reconciliation` when the statement has no reconciliation, the account is active and the caller holds `bank.reconciliations.prepare`.
- **Request schema:** Path: `statement_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `BankStatement`.
- **Validation:** Path id only.
- **Permissions:** `bank.read` in the statement's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `bank_statements`, `bank_transactions`, `reconciliation_matches`, `reconciliation_match_items`, `reconciliation_exceptions`.
- **Audit effects:** None.


### 13.6 Reconciliations

A reconciliation is the matching of one imported statement with the ledger entries of the bank account's GL account. Starting it runs matching; the reconciler then confirms or rejects proposals, matches by hand, and proposes the fee and suspense journals; a second user approves those; the reconciler submits; a third person signs off. The ledger side is read from the ledger every time and never stored or typed in.

#### GET /api/v1/reconciliations

- **Method:** GET. Success status: 200.
- **Purpose:** List the reconciliations of one company, newest first, with the unreconciled difference (live from the ledger while open, the snapshot once signed off) and the number of open exceptions.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `bank_account_id`: integer (min 1; max 2147483647) or null; `status`: string (one of `in_progress`, `pending_signoff`, `closed`) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `Page[ReconciliationSummary]` (`{items, total}`).
- **Validation:** `company_id` required; `bank_account_id` and `status` (`in_progress`, `pending_signoff`, `closed`) optional; `limit` 1 to 200 (default 50), `offset`.
- **Permissions:** `bank.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `reconciliation_sessions`, `bank_statements`, `bank_accounts`, `reconciliation_exceptions`, and `ledger_entries` for the live figures of open sessions.
- **Audit effects:** None.

#### POST /api/v1/reconciliations

- **Method:** POST. Success status: 201.
- **Purpose:** Start the reconciliation of an imported statement and run matching R0 to R5 at once: R1 matches are created, and R0, R2, R3, R4, R5 and currency exceptions are raised. The caller becomes the preparer.
- **Request schema:** Body: `StartReconciliationInput` (section 13.3).
- **Response schema:** 201 `Reconciliation`.
- **Validation:** Body `StartReconciliationInput` `{statement_id}`. One per statement (409 `reconciliation_exists`, `detail.session_id`); the bank account must be active (409 `bank_account_inactive`). The session number is `REC-{UK|EU|ME}-{YYYY}-{NNNN}` (year of the period end; 1 plus the highest used in the series).
- **Permissions:** `bank.reconciliations.prepare` in the statement's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `reconciliation_exists`, `bank_account_inactive`.
- **Database effects:** One transaction. Inserts one `reconciliation_sessions` row (status `in_progress`), one `reconciliation_matches` row (rule `R1`) and two `reconciliation_match_items` rows per auto-match, sets the matched `bank_transactions.status` to `matched`, inserts the `reconciliation_exceptions` rows, and writes the audit rows. The ledger is only read.
- **Audit effects:** `reconciliation_session.created` `{session_number, bank_account, statement_reference}`; one `reconciliation_match.matched` per R1 pair `{rule: R1, bank_txn_id, ledger_entry_id, amount_minor, session_number}`; `reconciliation_session.matched` `{auto_matches, exceptions, superseded}`.

#### GET /api/v1/reconciliations/{reconciliation_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Everything the workspace shows: the figures, the account's rules, every statement row, the candidate ledger lines, matches, exceptions, adjustments with their journal lines, who submitted and any sign-off rejection, and the caller's `allowed_actions`.
- **Request schema:** Path: `reconciliation_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Reconciliation`.
- **Validation:** Path id only. `figures` are computed from the ledger on every read while the session is `in_progress` or `pending_signoff` (`is_snapshot` false) and are the sign-off snapshot once `closed` (`is_snapshot` true). `ledger_lines` are the entries of the account's GL account up to the period end that are open or matched in this session (a line matched in an earlier session is not shown), each with its displayed reference (the line reference, else the header reference, else the source reference), its source document and its `bank_ref` (stored, or the bank transaction ID of the active match that clears it). `exceptions` omit `superseded` ones. A pending or rejected adjustment's `lines` are rebuilt from the statement rows its exceptions still name; a posted one's are its journal's lines. `allowed_actions`: with `bank.reconciliations.prepare` on an `in_progress` session `run_matching`, `manual_match`, `decide_proposal` (an open R2 proposal exists), `propose_adjustment` (an open fee or unmatched row without a pending adjustment of its kind, on a functional-currency account) and `submit` (nothing blocks); with `bank.reconciliations.approve` on a `pending_signoff` session, for a user who neither prepared nor submitted it, `sign_off` (nothing blocks) and `reject_signoff`.
- **Permissions:** `bank.read` in the session's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `reconciliation_*`, `bank_transactions`, `bank_statements`, `bank_accounts`, `ledger_entries`, `journal_headers`, `journal_lines`, the sub-ledger document tables (for `source_document`), `users`.
- **Audit effects:** None.

#### POST /api/v1/reconciliations/{reconciliation_id}/run-matching

- **Method:** POST. Success status: 200.
- **Purpose:** Run matching again. Active matches and resolved or excluded exceptions are kept; the open and timing exceptions are marked `superseded` (kept) and the current ones are created.
- **Request schema:** Path: `reconciliation_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Reconciliation`.
- **Validation:** The session must be `in_progress` (409 `invalid_status`). Deterministic: R1 then R2 walk the statement rows in (date, row number) order against the unmatched ledger lines with the same signed amount and a date within the account's tolerance (R1 also needs a match key of the line inside the normalised statement reference); ties go to the smallest date difference, then the earliest GL date, then the lowest ledger entry id; one row to one line. R2 raises a proposal, never a match; a proposal rejected earlier is not proposed again.
- **Permissions:** `bank.reconciliations.prepare` in the session's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`.
- **Database effects:** As start: new auto-matches and items, `bank_transactions.status`, superseded and new `reconciliation_exceptions` rows.
- **Audit effects:** One `reconciliation_match.matched` per new R1 pair and `reconciliation_session.matched`.

#### POST /api/v1/reconciliations/{reconciliation_id}/manual-matches

- **Method:** POST. Success status: 201.
- **Purpose:** Match one or more statement rows to one or more ledger lines of the account by hand. The totals must be equal to the minor unit.
- **Request schema:** Body: `ManualMatchInput` (section 13.3). Path: `reconciliation_id` (integer, 1 to 2147483647).
- **Response schema:** 201 `Reconciliation`.
- **Validation:** Body `ManualMatchInput` (at least one id each side, at most 500; `reason` 5 to 500 characters). The session must be `in_progress` (409 `invalid_status`). Each row must belong to the session's statement (422 `row_not_in_statement`), not be a duplicate (422 `row_is_duplicate`), be unmatched (409 `row_already_matched`) and not be in a pending adjustment (409 `row_in_pending_adjustment`); each ledger line must be an open line of the account (409 `line_already_matched`; 422 `line_not_available`: wrong account, dated after the period end, another currency, an opening balance); no id twice (422 `invalid_selection`); the signed totals equal (422 `totals_differ`, `detail.bank_total_minor`, `ledger_total_minor`, `difference_minor`).
- **Permissions:** `bank.reconciliations.prepare` in the session's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `row_already_matched`, `row_in_pending_adjustment`, `line_already_matched`; 422 `invalid_reason`, `invalid_selection`, `row_not_in_statement`, `row_is_duplicate`, `line_not_available`, `totals_differ`.
- **Database effects:** Inserts one `reconciliation_matches` row (`match_type` manual, rule `manual`, the reason) and its items, sets the rows `matched`, recomputes the exceptions.
- **Audit effects:** `reconciliation_match.matched`, `detail_json` `{rule: manual, reason, session_number, bank_txn_ids, ledger_entry_ids, amount_minor}`.

#### POST /api/v1/reconciliations/{reconciliation_id}/matches/{match_id}/reverse

- **Method:** POST. Success status: 200.
- **Purpose:** Undo a match before sign-off. The match is kept with status `reversed` (who, when, why); its items become inactive and its rows return to `unmatched`. A manual, an R2-confirmed and an auto match can be undone; an adjustment match cannot, because it ties a posted journal to its statement row.
- **Request schema:** Body: `ReasonInput` (section 13.3). Path: `reconciliation_id` (integer, 1 to 2147483647); `match_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Reconciliation`.
- **Validation:** Body `ReasonInput`. The session must be `in_progress` (409 `invalid_status`); the match must belong to it and be active (409 `invalid_status` otherwise); an `adjustment` match is refused (409 `adjustment_match_not_reversible`). A reversed pair may be matched or proposed again by a later run.
- **Permissions:** `bank.reconciliations.prepare` in the session's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 404 `not_found` (match not in this session); 409 `invalid_status`, `adjustment_match_not_reversible`; 422 `invalid_reason`.
- **Database effects:** Sets the match `status` reversed and `reversed_by_user_id`, `reversed_at`, `reversal_reason`; its items `is_active` 0; the rows `unmatched`; recomputes the exceptions.
- **Audit effects:** `reconciliation_match.unmatched`, `detail_json` `{rule, reason, session_number, bank_txn_ids, ledger_entry_ids}`.

#### POST /api/v1/reconciliations/{reconciliation_id}/exceptions/{exception_id}/confirm

- **Method:** POST. Success status: 200.
- **Purpose:** Confirm a proposed match (an open R2 `reference_mismatch` exception): it becomes a manual match with rule `R2_confirmed` and the reason.
- **Request schema:** Body: `ReasonInput` (section 13.3). Path: `reconciliation_id` (integer, 1 to 2147483647); `exception_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Reconciliation`.
- **Validation:** Body `ReasonInput`. Session `in_progress` (409 `invalid_status`); the exception must be in this session (404), be a `reference_mismatch` (409 `not_a_proposal`) and be open (409 `invalid_status`); the row and the ledger line must still be open (409 `proposal_stale`: run matching again).
- **Permissions:** `bank.reconciliations.prepare` in the session's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 404 `not_found`; 409 `invalid_status`, `not_a_proposal`, `proposal_stale`; 422 `invalid_reason`.
- **Database effects:** Inserts the match and its two items, sets the row `matched`, sets the exception `resolved` (`match_id`, `resolution` "Confirmed: <reason>", `resolved_by_user_id`, `resolved_at`), recomputes the exceptions.
- **Audit effects:** `reconciliation_match.matched` with rule `R2_confirmed`.

#### POST /api/v1/reconciliations/{reconciliation_id}/exceptions/{exception_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a proposed match: the exception is resolved without a match, the pair is never proposed again, and the row and the line fall through to the fee, unmatched and timing rules.
- **Request schema:** Body: `ReasonInput` (section 13.3). Path: `reconciliation_id` (integer, 1 to 2147483647); `exception_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Reconciliation`.
- **Validation:** As confirm, without the staleness check.
- **Permissions:** `bank.reconciliations.prepare` in the session's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 404 `not_found`; 409 `invalid_status`, `not_a_proposal`; 422 `invalid_reason`.
- **Database effects:** Sets the exception `resolved` (`match_id` null, `resolution` "Rejected: <reason>"), recomputes the exceptions.
- **Audit effects:** `reconciliation_session.proposal_rejected`, `detail_json` `{exception_id, reason, session_number, bank_txn_id, ledger_entry_id}`.

#### POST /api/v1/reconciliations/{reconciliation_id}/adjustments

- **Method:** POST. Success status: 201.
- **Purpose:** Propose an adjustment journal from the open exceptions: `bank_charges` takes all open `bank_fee` rows (per row Dr 6500 / Cr the bank GL account for money out, reversed for money in) and `suspense` takes all open `unmatched_bank` rows (per row Dr the bank GL account / Cr 2900 for money in, reversed for money out). In each row the debit line comes first; every line carries the row's bank transaction ID as `bank_ref`; GL date is the statement period end; the journal is in the account's currency at rate 1.0000. Nothing is posted: the adjustment waits for a second user.
- **Request schema:** Body: `AdjustmentInput` (section 13.3). Path: `reconciliation_id` (integer, 1 to 2147483647).
- **Response schema:** 201 `Reconciliation`.
- **Validation:** Body `AdjustmentInput` `{kind}`. Session `in_progress` (409 `invalid_status`); (Day 5, 16.11: a foreign-currency account is no longer refused; both lines post in the account's currency at the rate of the period end) ~~the bank account must be in the company's functional currency (422 `foreign_currency_adjustment_not_supported`)~~; one pending adjustment per kind (409 `adjustment_pending`, `detail.adjustment_id`); at least one open exception of the kind (422 `nothing_to_adjust`); the period of the period end must exist and be open (422 `period_not_found`, 409 `period_not_open`). The journal description is `Bank charges`, `Unidentified receipt to suspense`, `Unidentified payment to suspense` or `Unidentified items to suspense`.
- **Permissions:** `bank.reconciliations.prepare` in the session's company. The caller becomes the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `adjustment_pending`, `period_not_open`; 422 `foreign_currency_adjustment_not_supported`, `nothing_to_adjust`, `period_not_found`, `invalid_kind`.
- **Database effects:** Inserts one `reconciliation_adjustments` row (`pending_approval`, `total_minor` the sum of the absolute amounts) and sets `adjustment_id` on the exceptions it covers. No journal yet. The pending lines are not stored; they are shown in `adjustments[].lines`.
- **Audit effects:** `reconciliation_adjustment.prepared`, `detail_json` `{kind, session_number, total_minor, bank_txn_ids, gl_date}`.

#### POST /api/v1/reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a pending adjustment: post its journal through the ledger engine (source `bank_charges` or `bank_suspense`, series `BK`), match each bank GL line to its statement row (match type `adjustment`), resolve the exceptions and, for `suspense`, open one suspense item per row. All in one transaction.
- **Request schema:** Path: `reconciliation_id` (integer, 1 to 2147483647); `adjustment_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Reconciliation`.
- **Validation:** Session `in_progress` (409 `invalid_status`); the adjustment must be in this session (404) and `pending_approval` (409 `invalid_status`); the approver must not be the preparer (403 `segregation_of_duties`); every row it covers must still be unmatched with a current open exception of the right type (409 `adjustment_stale`, `detail.bank_txn_id`: reject it and propose again); the ledger engine validates the journal (422 `journal_invalid`; 409 `period_not_open` if the period has closed since).
- **Permissions:** `bank.reconciliations.approve` in the session's company. The journal is prepared by the adjustment's preparer, approved and posted by the caller.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 404 `not_found`; 409 `invalid_status`, `adjustment_stale`, `period_not_open`; 422 `foreign_currency_adjustment_not_supported`, `journal_invalid`.
- **Database effects:** One transaction. Inserts a posted `journal_headers` row (`source` `bank_charges` or `bank_suspense`, `source_reference` `{session number}/ADJ-{id}`, number `BK-{UK|EU|ME}-YYYY-MM-NNNN`), its `journal_lines` and `ledger_entries` (each with `bank_ref`); sets the adjustment `journal_id`, `status` posted, `approved_by_user_id`, `approved_at`, `total_minor`; per row inserts a `reconciliation_matches` row (`adjustment`) with two items, sets the row `matched` and the exception `resolved`; for `suspense` inserts one `suspense_items` row per row. The trigger refuses an approved adjustment without its journal.
- **Audit effects:** Three `journal.*` rows; `reconciliation_adjustment.approved` `{kind, session_number, journal_id, journal_number}` and `reconciliation_adjustment.posted`; per row `reconciliation_match.matched` (rule `adjustment`); for `suspense` one `suspense_item.created` per row.

#### POST /api/v1/reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a pending adjustment with a reason. Its exceptions stay open, so a new adjustment can be proposed.
- **Request schema:** Body: `ReasonInput` (section 13.3). Path: `reconciliation_id` (integer, 1 to 2147483647); `adjustment_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Reconciliation`.
- **Validation:** Body `ReasonInput`. Session `in_progress` (409 `invalid_status`); adjustment `pending_approval` (409 `invalid_status`); the preparer cannot reject their own (403 `segregation_of_duties`, checked in the service before the engine).
- **Permissions:** `bank.reconciliations.approve` in the session's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 404 `not_found`; 409 `invalid_status`; 422 `invalid_reason`.
- **Database effects:** Sets the adjustment `status` rejected, `rejected_by_user_id`, `rejected_at`, `rejection_reason`.
- **Audit effects:** `reconciliation_adjustment.rejected`, `detail_json` `{kind, reason, session_number}`.

#### POST /api/v1/reconciliations/{reconciliation_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Submit a reconciliation for sign-off.
- **Request schema:** Path: `reconciliation_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Reconciliation`.
- **Validation:** Session `in_progress` (409 `invalid_status`). Refused while anything blocks: 409 `reconciliation_blocked`: `detail.reasons` is a list of `{code, message, count, difference_minor?}` with every reason at once: `unreconciled_difference` (the difference is not 0), `open_reference_mismatch`, `open_bank_fee`, `open_unmatched_bank`, `open_currency_mismatch` (an open exception of that type) and `adjustment_pending` (an adjustment waiting for approval). The same check runs again at sign-off.
- **Permissions:** `bank.reconciliations.prepare` in the session's company. The submitter may be the preparer; the signer may be neither.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `reconciliation_blocked`.
- **Database effects:** Sets `status` pending_signoff, `submitted_by_user_id`, `submitted_at`, and clears any earlier sign-off rejection.
- **Audit effects:** `reconciliation_session.submitted`, `detail_json` `{session_number}`.

#### POST /api/v1/reconciliations/{reconciliation_id}/sign-off

- **Method:** POST. Success status: 200.
- **Purpose:** Sign off a reconciliation: snapshot every figure and close it. From then on the session, its matches, exceptions and adjustments are immutable (database triggers as well as the engine).
- **Request schema:** Path: `reconciliation_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Reconciliation`.
- **Validation:** Session `pending_signoff` (409 `invalid_status`); the signer is neither the preparer nor the submitter (403 `segregation_of_duties`); nothing blocks (409 `reconciliation_blocked`: `detail.reasons` is a list of `{code, message, count, difference_minor?}` with every reason at once: `unreconciled_difference` (the difference is not 0), `open_reference_mismatch`, `open_bank_fee`, `open_unmatched_bank`, `open_currency_mismatch` (an open exception of that type) and `adjustment_pending` (an adjustment waiting for approval).).
- **Permissions:** `bank.reconciliations.approve` in the session's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `reconciliation_blocked`.
- **Database effects:** One UPDATE sets `status` closed, `signed_off_by_user_id`, `signed_off_at` and the 19 snapshot columns together (CHECKs `closed_has_signoff_and_snapshot`, `signoff_not_preparer`, `signoff_not_submitter`). The 14 freeze triggers then apply.
- **Audit effects:** `reconciliation_session.signed_off`, `detail_json` `{session_number}` plus the 19 snapshot figures.

#### POST /api/v1/reconciliations/{reconciliation_id}/reject-signoff

- **Method:** POST. Success status: 200.
- **Purpose:** Send a submitted reconciliation back to `in_progress` with a reason.
- **Request schema:** Body: `ReasonInput` (section 13.3). Path: `reconciliation_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `Reconciliation`.
- **Validation:** Body `ReasonInput`. Session `pending_signoff` (409 `invalid_status`); the preparer and the submitter cannot reject it (403 `segregation_of_duties`, checked in the service while it is pending).
- **Permissions:** `bank.reconciliations.approve` in the session's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`.
- **Database effects:** Sets `status` in_progress, clears the submitter and submission time, stores `rejection_reason`, `rejected_by_user_id`, `rejected_at` (shown as `signoff_rejection`).
- **Audit effects:** `reconciliation_session.rejected`, `detail_json` `{session_number, reason, submitted_by}`.


### 13.7 Suspense register

#### GET /api/v1/suspense-items

- **Method:** GET. Success status: 200.
- **Purpose:** List the suspense register of one company, oldest first, with each item's age in days at the demonstration date (`age_days`, counted from `opened_on`, never negative).
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `open`, `pending_clearance`, `cleared`) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `Page[SuspenseItem]` (`{items, total}`).
- **Validation:** `company_id` required; `status` (`open`, `pending_clearance`, `cleared`) optional; `limit` 1 to 200 (default 50), `offset`.
- **Permissions:** `bank.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `suspense_items`, `bank_transactions`, `reconciliation_sessions`, `bank_accounts`, `system_settings`.
- **Audit effects:** None.

#### GET /api/v1/suspense-items/{item_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One suspense item with its bank row, session, journal, clearance (target account, reason, who prepared and approved, clearing journal) and the caller's `allowed_actions` (`prepare_clearance` on an open item with `bank.reconciliations.prepare`; `approve_clearance` and `reject_clearance` on a pending item with `bank.reconciliations.approve` for anyone but the preparer).
- **Request schema:** Path: `item_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SuspenseItem`.
- **Validation:** Path id only.
- **Permissions:** `bank.read` in the item's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only.
- **Audit effects:** None.

#### POST /api/v1/suspense-items/{item_id}/clearance

- **Method:** POST. Success status: 200.
- **Purpose:** Prepare the clearance of an open suspense item to a named account. The item becomes `pending_clearance` and waits for a second user. Nothing is posted yet.
- **Request schema:** Body: `ClearanceInput` (section 13.3). Path: `item_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SuspenseItem`.
- **Validation:** Body `ClearanceInput`. The item must be `open` (409 `invalid_status`); `reason` 5 to 500 characters (422 `invalid_reason`); the account must exist and be active (422 `unknown_account`, `account_inactive`) and not be the suspense account or a bank GL account (422 `invalid_clearing_account`); an account that has a control type (1100 and 2100; not 1110) needs a counterparty code, and a code needs a type (422 `counterparty_required`); the GL date is not before the day the item was opened (422 `invalid_gl_date`) and lies in an open period (422 `period_not_found`, 409 `period_not_open`).
- **Permissions:** `bank.reconciliations.prepare` in the item's company. The caller becomes the preparer of the clearance.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`, `period_not_open`; 422 `invalid_reason`, `unknown_account`, `account_inactive`, `invalid_clearing_account`, `counterparty_required`, `invalid_gl_date`, `period_not_found`, `invalid_date`, `invalid_text`.
- **Database effects:** Updates the `suspense_items` row: `status` pending_clearance and the clearing columns (account, counterparty, GL date, reason, preparer, time).
- **Audit effects:** `suspense_item.prepared`, `detail_json` `{account_code, counterparty_code, gl_date, reason, amount_minor}`.

#### POST /api/v1/suspense-items/{item_id}/clearance/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a prepared clearance and post the `suspense_clearance` journal: for a receipt Dr 2900 / Cr the target account, for a payment Dr the target account / Cr 2900; both lines in the item's currency at rate 1.0000 with `bank_ref` the bank transaction ID.
- **Request schema:** Path: `item_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SuspenseItem`.
- **Validation:** The item must be `pending_clearance` (409 `invalid_status`); the approver is not the preparer (403 `segregation_of_duties`); the ledger engine validates the journal (422 `journal_invalid`, including counterparty validation; 409 `period_not_open`).
- **Permissions:** `bank.reconciliations.approve` in the item's company. The journal is prepared by the clearance's preparer, approved and posted by the caller.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`; 422 `journal_invalid`.
- **Database effects:** One transaction. Inserts a posted `journal_headers` row (`source` `suspense_clearance`, `source_reference` `SUSP-{bank transaction ID}`, series `BK`) with two lines and entries; sets the item `clearing_journal_id`, `clearance_approved_by_user_id`, `clearance_approved_at` and `status` cleared. The clearing does not touch the bank GL account, so it does not change a reconciliation's figures.
- **Audit effects:** Three `journal.*` rows; `suspense_item.approved` `{journal_id, journal_number}` and `suspense_item.cleared` `{account_code, journal_id, amount_minor, gl_date}`.

#### POST /api/v1/suspense-items/{item_id}/clearance/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a prepared clearance with a reason; the item returns to `open` with the clearing columns emptied.
- **Request schema:** Body: `ReasonInput` (section 13.3). Path: `item_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `SuspenseItem`.
- **Validation:** Body `ReasonInput`. The item must be `pending_clearance` (409 `invalid_status`); the preparer cannot reject their own (403 `segregation_of_duties`, checked in the service).
- **Permissions:** `bank.reconciliations.approve` in the item's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`.
- **Database effects:** Sets `status` open and clears `clearing_account_id`, counterparty, GL date, reason, preparer and time.
- **Audit effects:** `suspense_item.rejected`, `detail_json` `{reason, account_id, gl_date, prepared_by, prepared_reason}`.


### 13.8 Balance sheet reconciliations

#### GET /api/v1/balance-sheet-reconciliations

- **Method:** GET. Success status: 200.
- **Purpose:** The balance sheet reconciliation overview of one company and period: every asset, liability and equity account (active, or with a balance) in code order, with its GL balance at the period end (signed, debit +), the source of its support, the supporting balance, the difference, the latest reconciliation and the caller's `allowed_actions` (`prepare`, `review`, `reject`).
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `period_id` (required): integer (min 1; max 2147483647).
- **Response schema:** 200 `BsrOverview`.
- **Validation:** `company_id` and `period_id` required (the period must belong to the company, else 404). Support source by account: a bank GL account of one of the company's bank accounts is `bank_reconciliation` (the adjusted ledger balance of the closed reconciliation whose period end is the period end, compared in the bank account's currency with the GL balance of that currency's transaction amounts; none closed means `supporting_balance_minor` null and a `support_note`); 1100, 1110 and 2100 are `sub_ledger` (open sub-ledger balances at the period end, functional currency); 2900 is `suspense_register` (the open suspense items at the period end, a receipt held being a credit); every other account is `manual`. A live (prepared or reviewed) reconciliation's figures replace the live ones. `prepare` is listed when no live reconciliation exists, the period is not future and the support is available (or manual); `review` and `reject` when a prepared one exists, the caller holds `gl.account_recs.review` and did not prepare it, whatever the difference (the screen shows review disabled and says why).
- **Permissions:** Any one of `bank.read`, `gl.account_recs.prepare`, `gl.account_recs.review` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `chart_of_accounts`, `ledger_entries`, `bank_accounts`, `reconciliation_sessions`, the sub-ledger document tables, `suspense_items`, `balance_sheet_reconciliations`, `financial_periods`.
- **Audit effects:** None.

#### POST /api/v1/balance-sheet-reconciliations

- **Method:** POST. Success status: 201.
- **Purpose:** Prepare the reconciliation of one account for a period. The supporting balance comes from the account's source; only a manual account takes a typed supporting balance. Both balances are copied into the row.
- **Request schema:** Body: `BsrPrepareInput` (section 13.3).
- **Response schema:** 201 `BsrReconciliation`.
- **Validation:** Body `BsrPrepareInput` (`explanation` 1 to 1,000 characters by the schema). The period must belong to the company (404) and not be future (409 `period_not_reconcilable`); the account must exist (404) and be an asset, liability or equity account (422 `not_balance_sheet_account`); one live reconciliation per account and period (409 `reconciliation_exists`, `detail.reconciliation_id`; a rejected one does not count). Manual account: `supporting_balance_minor` required (422 `supporting_balance_required`) and an explanation of at least 5 characters (422 `explanation_required`). Any other account: a typed balance is refused (422 `supporting_balance_not_editable`) and a bank GL account needs a closed reconciliation ending on the period end (409 `bank_reconciliation_not_closed`). An explanation over 1,000 characters is 422 `invalid_explanation`.
- **Permissions:** `gl.account_recs.prepare` in `company_id`. The caller becomes the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 404 `not_found`; 409 `period_not_reconcilable`, `reconciliation_exists`, `bank_reconciliation_not_closed`; 422 `not_balance_sheet_account`, `supporting_balance_required`, `supporting_balance_not_editable`, `explanation_required`, `invalid_explanation`.
- **Database effects:** Inserts one `balance_sheet_reconciliations` row (`prepared`, `difference_minor` = GL less supporting; the CHECK and the partial unique index back the engine); one `audit_logs` row.
- **Audit effects:** `balance_sheet_reconciliation.prepared`, `detail_json` `{account_code, period, source, gl_balance_minor, supporting_balance_minor, difference_minor, currency_code}`.

#### POST /api/v1/balance-sheet-reconciliations/{record_id}/review

- **Method:** POST. Success status: 200.
- **Purpose:** Review a prepared reconciliation. Refused unless the difference is nil and the balances still agree with the ledger and the source.
- **Request schema:** Path: `record_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `BsrReconciliation`.
- **Validation:** Status `prepared` (409 `invalid_status`); the reviewer is not the preparer (403 `segregation_of_duties`); the difference is 0 (409 `difference_not_zero`, `detail.difference_minor`); the GL balance and the supporting balance are unchanged since preparation (409 `balances_changed`: reject it and prepare again).
- **Permissions:** `gl.account_recs.review` in the record's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `difference_not_zero`, `balances_changed`.
- **Database effects:** Sets `status` reviewed, `reviewed_by_user_id`, `reviewed_at` (CHECKs `reviewer_not_preparer`, `reviewed_has_reviewer_and_agrees`).
- **Audit effects:** `balance_sheet_reconciliation.approved`, `detail_json` `{account_code, period, difference_minor}`.

#### POST /api/v1/balance-sheet-reconciliations/{record_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a prepared reconciliation with a reason; a new one may then be prepared.
- **Request schema:** Body: `ReasonInput` (section 13.3). Path: `record_id` (integer, 1 to 2147483647).
- **Response schema:** 200 `BsrReconciliation`.
- **Validation:** Body `ReasonInput`. Status `prepared` (409 `invalid_status`); the preparer cannot reject their own (403 `segregation_of_duties`, checked in the service).
- **Permissions:** `gl.account_recs.review` in the record's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`.
- **Database effects:** Sets `status` rejected, `rejected_by_user_id`, `rejected_at`, `rejection_reason`; frees the partial unique index.
- **Audit effects:** `balance_sheet_reconciliation.rejected`, `detail_json` `{reason}`.


### 13.9 Changed Day 2 and Day 3 endpoints

Eleven existing endpoints behave differently on Day 4. Their paths are unchanged and are described in sections 8 and 10; this section is the whole of what changes, under the nine headings.

#### POST /api/v1/journals (opening-balance journals)

- **Method:** POST. Success status: 201.
- **Purpose:** Create a draft journal. New on Day 4: `source` may be `opening_balance`, which creates the company's opening-balance (take-on) journal; a line may then be in a foreign currency.
- **Request schema:** Body: `JournalInput` (section 13.3): `source` (`manual` by default, or `opening_balance`); each line `JournalLineInput` gains `currency_code` (a foreign currency is accepted only on an opening-balance journal) and `exchange_rate` (opening-balance only; if given it must equal the `exchange_rates` rate of the GL date).
- **Response schema:** 201 `Journal`: `source` `opening_balance`, `source_reference` null; the rate and functional amount of each line are the rate of the GL date and `HALF_UP(transaction amount x rate)`.
- **Validation:** All the Day 2 and Day 3 validation applies (balance at submit, accounts, counterparty on 1100 and 2100 with the master-data check, `HALF_UP`). For an opening-balance journal, additionally: the GL date must be the last day of a **closed** period of the company and no later period may be closed (422 `opening_balance_date_invalid`; the closed-period rule is waived for this source and this period only); the company must have no posted ledger entry dated on or before that date (409 `opening_balance_ledger_not_empty`); the company must have no other live (not rejected) opening-balance journal (409 `opening_balance_exists`); every account must be an asset, liability or equity account (422 `opening_balance_account_type`, `detail.line` and `detail.reasons`); the rate of the GL date must exist (422 `rate_not_found`) and a rate sent by the client must equal it (422 `exchange_rate_mismatch`); an unknown currency is 422 `unknown_currency`. A manual journal with a foreign currency or a rate is refused (422 `foreign_currency_not_supported`, `exchange_rate_not_supported`). The same rules are re-judged at submit.
- **Permissions:** `gl.opening_balances.prepare` in `company_id` for `source: opening_balance` (instead of `gl.journals.prepare`). The caller becomes the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found`; 403 `forbidden`; 422 list body for schema violations; 409 `opening_balance_exists`, `opening_balance_ledger_not_empty`; 422 `opening_balance_date_invalid`, `opening_balance_account_type`, `rate_not_found`, `exchange_rate_mismatch`, `invalid_rate`, `unknown_currency`, `foreign_currency_not_supported`, `exchange_rate_not_supported`, and the Day 2 codes.
- **Database effects:** As Day 2: one `journal_headers` row (`status` draft, `source` opening_balance) and its `journal_lines`. The partial unique index `uq_journal_headers_opening_balance_live` backs the one-journal rule.
- **Audit effects:** `journal.created`, as Day 2.

#### PUT /api/v1/journals/{journal_id}, and submit, approve, reject, post

- **Method:** PUT 200; POST `/submit`, `/approve`, `/reject`, `/post` 200.
- **Purpose:** Walk a journal through its workflow. New on Day 4: an opening-balance journal takes its own permissions, and a journal cannot change its source.
- **Request schema:** As sections 8.9 to 8.13 (`JournalInput` for PUT, `RejectInput` for reject).
- **Response schema:** 200 `Journal`.
- **Validation:** As Day 2. PUT with a `source` different from the journal's is 422 `source_mismatch`. Submitting an opening-balance journal that breaks an opening-balance rule saves it as `rejected` (numbered `OB-{prefix}-YYYY-MM-NNNN`, with `reasons`) like any journal that fails validation; a rejected one no longer counts against the one-per-company index. The approver is not the preparer (403 `segregation_of_duties`); posting is by the approver permission.
- **Permissions:** For `source: opening_balance`: `gl.opening_balances.prepare` for PUT and submit; `gl.opening_balances.approve` for approve, reject and post. Manual journals as Day 2.
- **Error handling:** As Day 2, plus `source_mismatch` (422) and the opening-balance codes above.
- **Database effects:** As Day 2. The journal is numbered from the `OB` series at submission.
- **Audit effects:** `journal.updated`, `journal.submitted`, `journal.approved`, `journal.posted`, `journal.rejected`, as Day 2.

#### GET /api/v1/journals and GET /api/v1/journals/{journal_id} (new sources, `bank_ref`)

- **Method:** GET. Success status: 200.
- **Purpose:** As Day 2 and 10.16. New on Day 4: `source` has ten values (`manual`, `ap_invoice`, `ap_credit_note`, `ap_payment`, `ar_invoice`, `ar_receipt`, `opening_balance`, `bank_charges`, `bank_suspense`, `suspense_clearance`) and each line of a posted journal carries `bank_ref`.
- **Request schema:** As Day 2.
- **Response schema:** 200 `JournalSummary[]` and `Journal`. `JournalLine.bank_ref` is the bank transaction ID: the stored value on a line of a bank journal, and for a line posted before the statement existed (a payment, a receipt, a manual journal) the bank transaction ID of the active reconciliation match that clears its ledger entry, computed on read, null if unmatched or not posted. `source_document` is null for opening-balance and bank journals; a bank journal's `source_reference` is `{session number}/ADJ-{adjustment id}` or `SUSP-{bank transaction ID}`.
- **Validation:** As Day 2.
- **Permissions:** `gl.journals.read` in the company, as Day 2.
- **Error handling:** As Day 2.
- **Database effects:** Read-only; the match lookup reads `reconciliation_match_items`, `reconciliation_matches`, `bank_transactions`.
- **Audit effects:** None.

#### POST /api/v1/journals/{journal_id}/reverse

- **Method:** POST. Success status: 201.
- **Purpose:** Reverse a posted manual journal. New on Day 4: opening-balance and bank journals cannot be reversed here.
- **Request schema:** As 8.14.
- **Response schema:** 201 `Journal`.
- **Validation:** A journal whose `source` is not `manual` (the Day 3 sub-ledger sources, `opening_balance`, `bank_charges`, `bank_suspense`, `suspense_clearance`) is refused: 409 `subledger_journal` ("correct it through that document or process, not by reversal"); `detail.source` and `detail.source_reference` name it. `allowed_actions` lists `reverse` only for manual journals.
- **Permissions:** `gl.journals.prepare` in the journal's company, as Day 2.
- **Error handling:** As Day 2, with `subledger_journal` (409) now covering the Day 4 sources.
- **Database effects:** None when refused.
- **Audit effects:** None when refused.

#### GET /api/v1/ledger

- **Method:** GET. Success status: 200.
- **Purpose:** As 8.15. New on Day 4: each posted entry carries `bank_ref`.
- **Request schema:** As Day 2.
- **Response schema:** 200 `AccountLedger`; `LedgerEntry.bank_ref` is the stored value of a bank-journal entry, or the bank transaction ID of the active match that clears the entry, else null.
- **Validation:** As Day 2.
- **Permissions:** `gl.ledger.read` in the company.
- **Error handling:** As Day 2.
- **Database effects:** Read-only.
- **Audit effects:** None.

#### GET /api/v1/approvals (new item types)

- **Method:** GET. Success status: 200.
- **Purpose:** The caller's approval queue (10.15). New on Day 4: five more item types, each only for a caller who holds the approving permission in the company and is not the preparer.
- **Request schema:** Query: `company_id` (required).
- **Response schema:** 200 `ApprovalQueue`; `ApprovalItem.type` gains `bank_adjustment` (one item per reconciliation with an adjustment waiting; `id` the reconciliation id, `number` its session number, `amount_minor` the sum of the pending totals, `action` approve), `reconciliation_signoff` (a submitted reconciliation the caller neither prepared nor submitted; `id` the reconciliation id, `amount_minor` the statement closing balance, `action` sign_off), `suspense_clearance` (`id` the suspense item id, `number` the bank transaction ID, `amount_minor` the absolute amount, `action` approve), `opening_balance_journal` (a pending opening-balance journal; `id` the journal id, `action` approve) and `bsr_review` (a prepared balance sheet reconciliation; `id` its id, `number` `{account code} {period name}`, `period_id` set, `action` review). `ApprovalItem.action` gains `sign_off` and `review`; `period_id` appears only on `bsr_review` items. A bank adjustment item appears only while its reconciliation is `in_progress`.
- **Validation:** `company_id` required.
- **Permissions:** Company access only. `bank_adjustment`, `reconciliation_signoff` and `suspense_clearance` items need `bank.reconciliations.approve`; `opening_balance_journal` needs `gl.opening_balances.approve`; `bsr_review` needs `gl.account_recs.review`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (company not accessible); 422 list body. A caller with no approving permission gets 200 with `items` empty.
- **Database effects:** Read-only.
- **Audit effects:** None.

## 14. Day 4 audit actions

Every import, match, unmatch, proposal decision, adjustment step, sign-off step, clearance step and balance sheet reconciliation step writes to `audit_logs` in the same transaction as the change: `entity_type` is the record type, `action` is `{entity_type}.{verb}`, `entity_id` the record id as text, `company_id` the record's company, `detail_json` a JSON object with sorted keys. Reads and refused actions are not audited. A preview writes nothing.

| `entity_type` | Verbs written | Typical `detail_json` keys |
|---|---|---|
| `bank_account` | `created`, `updated`, `rules_created` | `code`, `gl_account`, `currency`; `changed` |
| `statement_mapping` | `created`, `updated` | `bank_account`, `name`; `changed` |
| `bank_statement` | `imported` | `bank_account`, `statement_reference`, `rows`, `duplicates`, `file_sha256`, `closing_balance_minor` |
| `reconciliation_session` | `created`, `matched`, `proposal_rejected`, `submitted`, `signed_off`, `rejected` | `session_number`, `bank_account`, `statement_reference`; `auto_matches`, `exceptions`, `superseded`; `exception_id`, `reason`, `bank_txn_id`, `ledger_entry_id`; the 19 snapshot figures on `signed_off`; `reason`, `submitted_by` on `rejected` (a rejected sign-off) |
| `reconciliation_match` | `matched`, `unmatched` | `rule` (`R1`, `manual`, `R2_confirmed`, `adjustment`), `reason`, `session_number`, `bank_txn_id` or `bank_txn_ids`, `ledger_entry_id` or `ledger_entry_ids`, `amount_minor`, `journal_id` |
| `reconciliation_adjustment` | `prepared`, `approved`, `posted`, `rejected` | `kind`, `session_number`, `total_minor`, `bank_txn_ids`, `gl_date`; `journal_id`, `journal_number`; `reason` |
| `suspense_item` | `created`, `prepared`, `approved`, `cleared`, `rejected` | `session_number`, `bank_txn_id`, `amount_minor`, `journal_id`; `account_code`, `counterparty_code`, `gl_date`, `reason`; `journal_number` |
| `balance_sheet_reconciliation` | `prepared`, `approved` (the review), `rejected` | `account_code`, `period`, `source`, `gl_balance_minor`, `supporting_balance_minor`, `difference_minor`, `currency_code`; `reason` |
| `journal` | `created`, `updated`, `submitted`, `approved`, `posted`, `rejected` for an opening-balance journal; `created`, `approved`, `posted` for each bank journal | as Day 2 and Day 3 |

A posted adjustment writes the three `journal.*` rows of its journal, two adjustment rows, one `reconciliation_match.matched` per row and, for suspense, one `suspense_item.created` per row. Starting a reconciliation writes `reconciliation_session.created`, one `reconciliation_match.matched` per R1 pair and `reconciliation_session.matched`. A manual match or a confirmed proposal writes one `reconciliation_match.matched` and does not write `reconciliation_session.matched`. The audit table is not append-only (`DATABASE_DESIGN.md` 2.8).

## 15. Day 4 limits and plan versus implementation

Where the code differs from `docs/architecture/day-04-plan.md`, the code is described above. The differences and limits:

- **`docs/api/openapi.json` and the code agree.** The committed file is checked against `create_app().openapi()` and against the export script's output by `backend/tests/test_docs_openapi.py` (134 operations at head); no difference was found while this section was written against the routers, services and engines.
- **Import is JSON, not multipart**, and the file text is hashed, not stored. A file over 1,000,000 bytes is 413 `file_too_large`; more than 5,000 rows is 422 `too_many_rows`.
- **The preview does not report a period overlap**; the import refuses it (409 `statement_period_overlap`). The preview does report `already_imported`.
- **`PUT /bank-accounts/{id}` replaces the fields** it carries: the required `code` is ignored, an omitted `is_active` becomes true and an omitted `opened_on` becomes null. A client that edits an inactive account must send `is_active: false`.
- **Matching rules cannot be edited through the API.** They are created with the bank account (defaults) and displayed; the tolerance, fee keywords and accounts have no endpoint. Amounts are matched to the minor unit with no tolerance.
- **Reconciliation blocking reasons** are `unreconciled_difference`, `open_reference_mismatch`, `open_bank_fee`, `open_unmatched_bank`, `open_currency_mismatch` and `adjustment_pending`. The plan's wording named the exception types and the pending adjustment; the codes are the engine's.
- **Rejecting a sign-off** returns the reconciliation to `in_progress` and clears the submitter, so it must be submitted again by someone who may; the rejection is shown as `signoff_rejection` until the next submission.
- **A match can be undone before sign-off by the preparer role**, including an auto (R1) match and an R2-confirmed one; an adjustment match cannot be undone. The plan (acceptance criterion AC4, as updated) says the same: auto matches can be undone with a reason, adjustment matches never.
- **Foreign-currency bank accounts** can be imported and matched, but an adjustment is refused (422 `foreign_currency_adjustment_not_supported`) and a ledger line in another currency raises `currency_mismatch`, which blocks sign-off. Revaluation and FX are Day 5. (Day 5 removes the adjustment refusal and exempts revaluation lines from `currency_mismatch`: 16.11.)
- **Balance sheet reconciliation source names.** The API shows `bank_reconciliation`, `sub_ledger`, `suspense_register` and `manual`; the table stores `subledger` and `suspense` for the middle two.
- **Suspense clearance counterparties** are `customer` or `supplier` (the request schema), although the ledger also accepts `contractor`; a control account needs a counterparty code.
- **The opening-balance journal has no screen**: it is created through `POST /journals` with `source: opening_balance` and shown by the journal screens.
- **Opening open items** (the debtors and creditors in the opening balance) are not loaded into the AR and AP sub-ledgers; scenario D's L1, L2, L3, L8 and L9 are manual journals that clear them, so the sub-ledger support of 1100 and 2100 in a balance sheet reconciliation differs from the GL until Day 9.
- **Engine-internal codes.** `invalid_kind`, `rules_exist`, `rules_missing` and `journal_series_missing` exist in the banking engine but no Day 4 route can return them (the schema refuses a bad `kind`, the rules row is created with the account, and the numbering series is seeded); `adjustment_stale` with status 500 is an internal consistency guard, not an expected response.
- **Not built:** bank feeds and file formats other than CSV, editing the matching rules, re-opening a closed reconciliation, correcting an imported statement, other bank accounts in AP and AR (they post to 1010; built on Day 5, 16.11), foreign-currency adjustments (built on Day 5, 16.11), bank charges in another currency, a separate exceptions endpoint (exceptions are part of the reconciliation), delete endpoints (nothing is deleted; matches are reversed, adjustments rejected).
- **No CSRF token** on the Day 4 writes either; the Day 1 to Day 3 position in section 7 stands.

## 16. Day 5 endpoints: FX, treasury, contracts and intercompany

28 new endpoints under `/api/v1`, all requiring the session cookie: 1 for exchange rates (`POST`; the list already existed, is changed and is documented again in 16.4, so 29 operations are described in 16.4 to 16.10), 6 for FX revaluation, 2 for exposure and the realised-FX register, 5 for contracts, 5 for FX transactions, 6 for intercompany records, 2 for the cash position and liquidity forecast and 1 for settlement bank accounts (16 that only read, the revaluation preview included, and 12 that write). Day 5 also changes 50 existing operations (16.11): the currency list, the exchange-rate list, AP payment batches, supplier and customer invoices, AR receipts, the journal endpoints, the approval queue and the bank adjustments and reconciliations of foreign-currency accounts. The accounting rules live in `backend/app/engines/fx/` (rates, realised FX, positions, revaluation), `backend/app/engines/treasury/` (contracts, exposure, FX transactions, intercompany, cash position, liquidity) and `backend/app/engines/{ap,ar,banking,settlement.py,carrying.py}` (bank account choice, carrying amount); postings go through the ledger engine (`engines/ledger/subledger.py`: `propose_subledger_journal`, `approve_and_post_subledger_journal`, `reject_subledger_journal`, `post_subledger_journal`). The API layer (`backend/app/api/{fx,treasury}.py` and `backend/app/services/{fx,revaluations,contracts,fx_transactions,intercompany,cash,treasury_common}.py`) checks permissions per company, shapes the responses and owns the transaction. The OpenAPI file has the same paths and schemas; this section adds the behaviour it cannot carry. Tables and columns are in `DATABASE_DESIGN.md` section 11 and `docs/database/data-dictionary.md`.

**Every exchange rate is synthetic** (the eight bar EURGBP rates, the 496 generated demo rates and the rates users type in); there is no live market data, no rate feed and no hedge accounting. Nothing in this section is simulated: every figure is computed by the engines from the posted ledger, the sub-ledgers and the stored rates, and every state change is a database write inside one transaction. What is not built is listed in section 18.

### 16.1 Conventions shared by every Day 5 endpoint

**Order of checks.** The first failing check decides the response:

1. No valid session: 401 `not_authenticated`, before request validation.
2. Request validation by the schema (types, bounds, patterns, unknown fields refused on the request bodies): 422 with FastAPI's list body (section 2).
3. Company and record: a record or company the caller cannot access is 404 `not_found`, identical to one that does not exist; a permission not held *in that company* is 403 `forbidden`.
4. Segregation of duties where the service checks it first: the preparer of a revaluation, FX transaction or intercompany record cannot approve or reject it (403 `segregation_of_duties`, before the permission check).
5. The engine: status (409 `invalid_status`), then the rules (the 409 and 422 codes under each endpoint).

**Per-company permissions.** As Days 2 to 4: a permission is held in company X if a valid role assignment grants it for company X, or through a group-scope assignment. The ten Day 5 permissions are in 16.2. Two exceptions are judged on the union of the caller's companies, not per company: rates are group-wide (`fx.rates.read`, `fx.rates.manage`) and `GET /intercompany-transactions/counterparty-accounts` needs `treasury.intercompany.prepare` in any company. An intercompany approval needs `treasury.intercompany.approve` in **both** companies of the record.

**Transaction contract.** Every write runs in one transaction: success commits; any error rolls back everything, so a refused action leaves the data as it was. Posting a journal happens inside the same transaction as the change to the revaluation, FX transaction or intercompany record: a record is never `posted` without its journal(s), and a journal never posts without its record; an intercompany approval posts two journals or none. A database IntegrityError that slips past the engine returns 409 `conflict` ("The change conflicts with existing data; reload and try again.").

**Statuses.**

| Record | Statuses | Moves |
|---|---|---|
| FX revaluation | `proposed` (shown "Proposed"), `posted`, `rejected` | prepare creates `proposed`; approve posts; reject ends it (a new revaluation may then be prepared for the period). `posted` and `rejected` are final. |
| FX transaction | `pending_approval`, `posted`, `rejected` | prepare creates `pending_approval` with no journal; approve posts its journal; reject ends it. |
| Intercompany record | `pending_approval`, `posted`, `rejected` | as FX transactions, with two journals. |
| Contract | `active` (the only status written on Day 5; the table also allows `completed`, `cancelled`) | no endpoint changes it. |
| Contract milestone | unlinked, linked | `link-invoice` links once; a link is never changed. |

**Segregation of duties** (engine, API and database): the approver of a revaluation, FX transaction or intercompany record is never its preparer, and neither is the user who rejects it (CHECKs `approver_not_preparer` and `rejector_not_preparer`, listed in `DATABASE_DESIGN.md` 11.9). The approval queue and `allowed_actions` hide what the caller may not do; the endpoints re-check everything.

**`allowed_actions`.** Revaluations, FX transactions, intercompany records and contracts carry `allowed_actions`, computed on the server for the caller from status, per-company permission and segregation of duties (`approve`, `reject`; `link_invoice` on a contract). The UI shows only these.

**Money, signs and rates.** Amounts are integer `*_minor`, never floats. Signed figures: balances, carrying amounts, adjustments and exposures are signed with debit positive (an asset positive, a liability negative); `net_unrealised_minor`, `unrealised_fx_minor` and `realised_fx_minor` are signed with a gain positive and a loss negative, and every response that shows one also shows the direction in words, never colour alone. Rates are 4 dp text, functional currency per 1 unit of the transaction currency, looked up by pair and exact date (no inverse, cross-rate or nearest-date derivation: a missing rate is 422 `rate_not_found` naming the pair and the date). `HALF_UP` is applied to the absolute value and the sign re-applied (`CONVENTIONS.md` section 3); scenario E's exact half, 3,500,644.5 minor units, becomes 3,500,645.

**Lists.** Every Day 5 company list (revaluations, contracts, FX transactions, intercompany records) takes `company_id` (required) and `limit` (1 to 200, default 50) and `offset`; the response is `{items, total}`. The cash position, liquidity forecast, exposure and realised register are reports, not lists.

**Error envelope.** As section 2: `{"detail": {"code", "message", ...extra}}`. Extra keys sit beside `code` and `message`: `detail.revaluation_number` on `revaluation_exists`, `later_revaluation_exists`, `earlier_revaluation_pending` and `revaluation_stale`; `detail.period` on `period_not_open`; `detail.balance_minor`, `required_minor`, `currency_code` on `insufficient_funds`; `detail.from_currency`, `to_currency`, `rate_date`, `existing_rate_id` on `rate_exists`; `detail.total`, `total_minor`, `contract_value_minor` on the milestone sums; `detail.invoice_gross_minor`, `milestone_amount_minor` on `amount_mismatch`; `detail.source`, `source_reference` on `subledger_journal`.

**Common errors.** Each endpoint lists its own; these are shared.

| Status | `code` | When |
|---|---|---|
| 401 | `not_authenticated` | no live session |
| 403 | `forbidden` | permission not held in the record's company |
| 404 | `not_found` | the record or company does not exist or is not accessible |
| 409 | `invalid_status` | the action needs another status |
| 403 | `segregation_of_duties` | the preparer tries to approve or reject |
| 409 | `period_not_open` | the date is in a closed or future period (also 422 `period_not_found`) |
| 422 | `rate_not_found` | no exact-date rate for the pair |
| 422 | `journal_invalid` | the ledger engine refused the journal; nothing was saved |
| 409 | `conflict` | a database constraint refused the change |
| 422 | list body | request-schema violation |

Engine codes that the request schema already makes unreachable (for example `invalid_date`, `invalid_amount`, `milestones_required`) are listed on the write endpoints for completeness, as on Day 4; they are not expected responses.

### 16.2 Day 5 permission catalogue

Ten permissions added by `backend/app/demo_data/day5_access.py`, judged per company (except as stated in 16.1). `SYS_ADMIN` and `EMPLOYEE` hold none; `AUDITOR` holds `fx.read` and `contracts.read` only. `fx.rates.read` (Day 3) keeps reading rates.

| Permission | Meaning | Granted to roles |
|---|---|---|
| `fx.read` | View positions and exposure, revaluations, the realised-FX register, FX transactions, intercompany records, the cash position and the liquidity forecast. | `GROUP_FD`, `FD`, `FC`, `FM`, `TREASURY_ANALYST`, `AUDITOR` |
| `fx.rates.manage` | Add exchange rates (insert-only). | `FC`, `TREASURY_ANALYST` |
| `fx.revaluations.prepare` | Preview and prepare a revaluation. | `FC`, `FM`, `TREASURY_ANALYST` |
| `fx.revaluations.approve` | Approve (and so post) or reject a revaluation prepared by someone else. | `GROUP_FD`, `FD`, `FC` |
| `treasury.transactions.prepare` | Prepare FX transactions. | `FM`, `TREASURY_ANALYST` |
| `treasury.transactions.approve` | Approve (and so post) or reject an FX transaction prepared by someone else. | `GROUP_FD`, `FD`, `FC` |
| `treasury.intercompany.prepare` | Prepare intercompany funding transfers. | `FC`, `TREASURY_ANALYST` |
| `treasury.intercompany.approve` | Approve or reject an intercompany record prepared by someone else; needed in both companies. | `GROUP_FD`, `FD` |
| `contracts.read` | View contracts and their FX summary. | `GROUP_FD`, `FD`, `FC`, `FM`, `TREASURY_ANALYST`, `AUDITOR`, `PROJECT_ACCOUNTANT`, `PROJECT_MANAGER`, `AR_OFFICER` |
| `contracts.manage` | Register contracts and link invoices to milestones. | `FC`, `FM`, `PROJECT_ACCOUNTANT` |

In the demonstration data (MCUK) the bar journeys use: `hannah.doyle` (Project Accountant) to register the €2m contract and link the milestone invoice; `emma.whitfield` to prepare and `james.holloway` to approve the milestone invoice; `emma.whitfield` to record the receipt into `BA-UK-EUR-01` and `richard.ashworth` (Financial Controller) to approve it; `harriet.lowe` (Group Treasury Analyst) to prepare the revaluation of scenario E, which `richard.ashworth` can approve (the bar leaves it Proposed in the shared database). The non-bar FX close in the browser uses MPME: `mariam.alhashimi` (Treasury Analyst) prepares and `omar.haddad` (Finance Director) approves and posts. These actors come from `docs/architecture/day-05-plan.md`; the permission checks above, not the names, are what the API enforces.

### 16.3 Day 5 schemas

Generated from the live OpenAPI components. The Day 5 request schemas refuse unknown fields (422). Bounds are those of the schema; the engine may be stricter (stated per endpoint). `RejectInput` is `app__schemas__fx__RejectInput` in the OpenAPI file (the name collides with the Day 2 journal `RejectInput`, which has the same field).


**Request schemas**

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `ExchangeRateInput` | `from_currency` | string (pattern `^[A-Z]{3}$`) | yes |
| `ExchangeRateInput` | `rate` | string (pattern `^[0-9]{1,8}(\.[0-9]{1,4})?$`; max length 14) | yes |
| `ExchangeRateInput` | `rate_date` | date | yes |
| `ExchangeRateInput` | `rate_type` | string (one of `daily`, `closing`) | yes |
| `ExchangeRateInput` | `to_currency` | string (pattern `^[A-Z]{3}$`) | yes |
| `RevaluationInput` | `company_id` | integer (min 1; max 2147483647) | yes |
| `RevaluationInput` | `period_id` | integer (min 1; max 2147483647) | yes |
| `RejectInput` | `reason` | string (min length 3; max length 500) | yes |
| `ContractInput` | `company_id` | integer (min 1; max 2147483647) | yes |
| `ContractInput` | `contract_number` | string (min length 1; max length 20) | yes |
| `ContractInput` | `contract_value_minor` | integer (min 1; max 10000000000000) | yes |
| `ContractInput` | `currency_code` | string (pattern `^[A-Z]{3}$`) | yes |
| `ContractInput` | `customer_id` | integer (min 1; max 2147483647) | yes |
| `ContractInput` | `milestones` | array of MilestoneInput, 1 to 50 items | yes |
| `ContractInput` | `project_id` | integer (min 1; max 2147483647) or null | no |
| `ContractInput` | `signed_on` | date | yes |
| `ContractInput` | `title` | string (min length 1; max length 200) | yes |
| `MilestoneInput` | `amount_minor` | integer (min 1; max 10000000000000) | yes |
| `MilestoneInput` | `code` | string (min length 1; max length 20) | yes |
| `MilestoneInput` | `description` | string (min length 1; max length 200) | yes |
| `MilestoneInput` | `share_percent` | string (pattern `^[0-9]{1,3}(\.[0-9]{1,2})?$`; max length 6) | yes |
| `LinkInvoiceInput` | `customer_invoice_id` | integer (min 1; max 2147483647) | yes |
| `FxTransactionInput` | `buy_amount_minor` | integer (min 1; max 10000000000000) | yes |
| `FxTransactionInput` | `buy_bank_account_id` | integer (min 1; max 2147483647) | yes |
| `FxTransactionInput` | `company_id` | integer (min 1; max 2147483647) | yes |
| `FxTransactionInput` | `reference` | string (min length 0; max length 50) or null | no |
| `FxTransactionInput` | `sell_amount_minor` | integer (min 1; max 10000000000000) | yes |
| `FxTransactionInput` | `sell_bank_account_id` | integer (min 1; max 2147483647) | yes |
| `FxTransactionInput` | `trade_date` | date | yes |
| `IntercompanyInput` | `amount_minor` | integer (min 1; max 10000000000000) | yes |
| `IntercompanyInput` | `currency_code` | string (pattern `^[A-Z]{3}$`) | yes |
| `IntercompanyInput` | `description` | string (min length 1; max length 200) | yes |
| `IntercompanyInput` | `from_bank_account_id` | integer (min 1; max 2147483647) | yes |
| `IntercompanyInput` | `from_company_id` | integer (min 1; max 2147483647) | yes |
| `IntercompanyInput` | `to_bank_account_id` | integer (min 1; max 2147483647) | yes |
| `IntercompanyInput` | `to_company_id` | integer (min 1; max 2147483647) | yes |
| `IntercompanyInput` | `transaction_date` | date | yes |

**Request schemas changed by Day 5 (only the Day 5 fields are new: `bank_account_id`, and on `PaymentBatchCreate` the now-optional `bank_account_code`; the full tables are in section 10)**

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `PaymentBatchCreate` | `bank_account_code` | string (pattern `^[0-9]{4}$`) or null | no |
| `PaymentBatchCreate` | `bank_account_id` | integer (min 1; max 2147483647) or null | no |
| `PaymentBatchCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `PaymentBatchCreate` | `number` | string (min length 0; max length 50) or null | no |
| `PaymentBatchCreate` | `payment_date` | date | yes |
| `PaymentBatchCreate` | `payments` | array of PaymentInput, 1 to 200 items | yes |
| `CustomerReceiptCreate` | `allocations` | array of AllocationInput, 1 to 200 items | yes |
| `CustomerReceiptCreate` | `amount_minor` | integer (min 1; max 10000000000000) | yes |
| `CustomerReceiptCreate` | `bank_account_id` | integer (min 1; max 2147483647) or null | no |
| `CustomerReceiptCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `CustomerReceiptCreate` | `currency_code` | string (pattern `^[A-Z]{3}$`) | yes |
| `CustomerReceiptCreate` | `customer_code` | string (pattern `^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `CustomerReceiptCreate` | `number` | string (min length 0; max length 30) or null | no |
| `CustomerReceiptCreate` | `payer_reference` | string (min length 1; max length 50) | yes |
| `CustomerReceiptCreate` | `receipt_date` | date | yes |
| `CustomerReceiptUpdate` | `allocations` | array of AllocationInput, 1 to 200 items | yes |
| `CustomerReceiptUpdate` | `amount_minor` | integer (min 1; max 10000000000000) | yes |
| `CustomerReceiptUpdate` | `bank_account_id` | integer (min 1; max 2147483647) or null | no |
| `CustomerReceiptUpdate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `CustomerReceiptUpdate` | `currency_code` | string (pattern `^[A-Z]{3}$`) | yes |
| `CustomerReceiptUpdate` | `customer_code` | string (pattern `^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$`) | yes |
| `CustomerReceiptUpdate` | `number` | string (min length 0; max length 30) or null | no |
| `CustomerReceiptUpdate` | `payer_reference` | string (min length 1; max length 50) | yes |
| `CustomerReceiptUpdate` | `receipt_date` | date | yes |

**Response schemas**

| Schema | Field | Type | Required |
|---|---|---|---|
| `ExchangeRate` | `created_by` | UserRef or null | yes |
| `ExchangeRate` | `from_currency` | string | yes |
| `ExchangeRate` | `id` | integer | yes |
| `ExchangeRate` | `is_synthetic` | boolean | yes |
| `ExchangeRate` | `rate` | string | yes |
| `ExchangeRate` | `rate_date` | date | yes |
| `ExchangeRate` | `rate_type` | string (one of `daily`, `closing`) | yes |
| `ExchangeRate` | `source` | string (one of `synthetic_bar`, `synthetic_demo`, `manual`) | yes |
| `ExchangeRate` | `to_currency` | string | yes |
| `ExchangeRatePage` | `items` | array of ExchangeRate | yes |
| `ExchangeRatePage` | `total` | integer | yes |
| `CurrencyInfo` | `code` | string | yes |
| `CurrencyInfo` | `functional_for` | array of CompanyCodeRef | yes |
| `CurrencyInfo` | `minor_units` | integer | yes |
| `CurrencyInfo` | `name` | string | yes |
| `CurrencyInfo` | `symbol` | string | yes |
| `CompanyCodeRef` | `code` | string | yes |
| `CompanyCodeRef` | `id` | integer | yes |
| `CompanyCodeRef` | `short_name` | string | yes |
| `CodeRef` | `code` | string | yes |
| `CodeRef` | `id` | integer | yes |
| `CodeRef` | `name` | string | yes |
| `PeriodRef` | `end_date` | date | yes |
| `PeriodRef` | `id` | integer | yes |
| `PeriodRef` | `name` | string | yes |
| `PeriodRef` | `start_date` | date | yes |
| `PeriodRef` | `status` | string (one of `future`, `open`, `closed`) | yes |
| `LinkedDocument` | `id` | integer | yes |
| `LinkedDocument` | `number` | string | yes |
| `LinkedDocument` | `type` | string (one of `supplier_invoice`, `supplier_credit_note`, `customer_invoice`) | yes |
| `FxPositionItem` | `account_code` | string | yes |
| `FxPositionItem` | `account_name` | string | yes |
| `FxPositionItem` | `bank_account_code` | string or null | yes |
| `FxPositionItem` | `carrying_minor` | integer | yes |
| `FxPositionItem` | `counterparty_code` | string or null | yes |
| `FxPositionItem` | `counterparty_name` | string or null | yes |
| `FxPositionItem` | `counterparty_type` | string (one of `customer`, `supplier`, `contractor`) or null | yes |
| `FxPositionItem` | `currency_code` | string | yes |
| `FxPositionItem` | `item_kind` | string (one of `bank`, `debtor`, `creditor`, `intercompany`, `other`) | yes |
| `FxPositionItem` | `linked_document` | LinkedDocument or null | yes |
| `FxPositionItem` | `reference` | string or null | yes |
| `FxPositionItem` | `transaction_balance_minor` | integer | yes |
| `FxRevaluationItem` | `account_code` | string | yes |
| `FxRevaluationItem` | `account_name` | string | yes |
| `FxRevaluationItem` | `bank_account_code` | string or null | yes |
| `FxRevaluationItem` | `carrying_minor` | integer | yes |
| `FxRevaluationItem` | `closing_rate` | string | yes |
| `FxRevaluationItem` | `counterparty_code` | string or null | yes |
| `FxRevaluationItem` | `counterparty_name` | string or null | yes |
| `FxRevaluationItem` | `counterparty_type` | string (one of `customer`, `supplier`, `contractor`) or null | yes |
| `FxRevaluationItem` | `currency_code` | string | yes |
| `FxRevaluationItem` | `fx_journal_line_number` | integer or null | yes |
| `FxRevaluationItem` | `item_journal_line_number` | integer or null | yes |
| `FxRevaluationItem` | `item_kind` | string (one of `bank`, `debtor`, `creditor`, `intercompany`, `other`) | yes |
| `FxRevaluationItem` | `item_number` | integer | yes |
| `FxRevaluationItem` | `linked_document` | LinkedDocument or null | yes |
| `FxRevaluationItem` | `reference` | string or null | yes |
| `FxRevaluationItem` | `revalued_minor` | integer | yes |
| `FxRevaluationItem` | `transaction_balance_minor` | integer | yes |
| `FxRevaluationItem` | `unrealised_fx_minor` | integer | yes |
| `TreasuryJournalLine` | `account_code` | string | yes |
| `TreasuryJournalLine` | `account_name` | string | yes |
| `TreasuryJournalLine` | `counterparty_code` | string or null | yes |
| `TreasuryJournalLine` | `counterparty_type` | string (one of `customer`, `supplier`, `contractor`) or null | yes |
| `TreasuryJournalLine` | `currency_code` | string | yes |
| `TreasuryJournalLine` | `exchange_rate` | string | yes |
| `TreasuryJournalLine` | `functional_amount_minor` | integer | yes |
| `TreasuryJournalLine` | `line_number` | integer | yes |
| `TreasuryJournalLine` | `reference` | string or null | yes |
| `TreasuryJournalLine` | `side` | string (one of `Dr`, `Cr`) | yes |
| `TreasuryJournalLine` | `transaction_amount_minor` | integer | yes |
| `RevaluationSummary` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `RevaluationSummary` | `company_id` | integer | yes |
| `RevaluationSummary` | `functional_currency` | string | yes |
| `RevaluationSummary` | `id` | integer | yes |
| `RevaluationSummary` | `items_count` | integer | yes |
| `RevaluationSummary` | `journal` | JournalLink | yes |
| `RevaluationSummary` | `journal_status` | string (one of `pending_approval`, `posted`, `rejected`) | yes |
| `RevaluationSummary` | `net_unrealised_minor` | integer | yes |
| `RevaluationSummary` | `period` | PeriodRef | yes |
| `RevaluationSummary` | `prepared_at` | date-time | yes |
| `RevaluationSummary` | `prepared_by` | UserRef | yes |
| `RevaluationSummary` | `revaluation_date` | date | yes |
| `RevaluationSummary` | `revaluation_number` | string | yes |
| `RevaluationSummary` | `status` | string (one of `proposed`, `posted`, `rejected`) | yes |
| `RevaluationSummary` | `total_gain_minor` | integer | yes |
| `RevaluationSummary` | `total_loss_minor` | integer | yes |
| `RevaluationPage` | `items` | array of RevaluationSummary | yes |
| `RevaluationPage` | `total` | integer | yes |
| `Revaluation` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `Revaluation` | `approved_at` | date-time or null | yes |
| `Revaluation` | `approved_by` | UserRef or null | yes |
| `Revaluation` | `company_id` | integer | yes |
| `Revaluation` | `functional_currency` | string | yes |
| `Revaluation` | `id` | integer | yes |
| `Revaluation` | `items` | array of FxRevaluationItem | yes |
| `Revaluation` | `items_count` | integer | yes |
| `Revaluation` | `journal` | JournalLink | yes |
| `Revaluation` | `journal_lines` | array of TreasuryJournalLine | yes |
| `Revaluation` | `journal_status` | string (one of `pending_approval`, `posted`, `rejected`) | yes |
| `Revaluation` | `net_unrealised_minor` | integer | yes |
| `Revaluation` | `period` | PeriodRef | yes |
| `Revaluation` | `posted_at` | date-time or null | yes |
| `Revaluation` | `prepared_at` | date-time | yes |
| `Revaluation` | `prepared_by` | UserRef | yes |
| `Revaluation` | `rejected_at` | date-time or null | yes |
| `Revaluation` | `rejected_by` | UserRef or null | yes |
| `Revaluation` | `rejection_reason` | string or null | yes |
| `Revaluation` | `revaluation_date` | date | yes |
| `Revaluation` | `revaluation_number` | string | yes |
| `Revaluation` | `status` | string (one of `proposed`, `posted`, `rejected`) | yes |
| `Revaluation` | `total_credit_minor` | integer | yes |
| `Revaluation` | `total_debit_minor` | integer | yes |
| `Revaluation` | `total_gain_minor` | integer | yes |
| `Revaluation` | `total_loss_minor` | integer | yes |
| `RevaluationPreview` | `anomalies` | array of string | yes |
| `RevaluationPreview` | `company_id` | integer | yes |
| `RevaluationPreview` | `functional_currency` | string | yes |
| `RevaluationPreview` | `items` | array of FxRevaluationItem | yes |
| `RevaluationPreview` | `items_count` | integer | yes |
| `RevaluationPreview` | `journal_lines` | array of TreasuryJournalLine | yes |
| `RevaluationPreview` | `net_unrealised_minor` | integer | yes |
| `RevaluationPreview` | `period` | PeriodRef | yes |
| `RevaluationPreview` | `revaluation_date` | date | yes |
| `RevaluationPreview` | `total_credit_minor` | integer | yes |
| `RevaluationPreview` | `total_debit_minor` | integer | yes |
| `RevaluationPreview` | `total_gain_minor` | integer | yes |
| `RevaluationPreview` | `total_loss_minor` | integer | yes |
| `CurrencyExposure` | `as_at_rate` | string or null | yes |
| `CurrencyExposure` | `carrying_minor` | integer | yes |
| `CurrencyExposure` | `currency_code` | string | yes |
| `CurrencyExposure` | `missing_rate_message` | string or null | yes |
| `CurrencyExposure` | `monetary_assets_minor` | integer | yes |
| `CurrencyExposure` | `monetary_liabilities_minor` | integer | yes |
| `CurrencyExposure` | `net_exposure_minor` | integer | yes |
| `CurrencyExposure` | `valued_minor` | integer or null | yes |
| `ContractExposure` | `as_at_rate` | string or null | yes |
| `ContractExposure` | `contract_id` | integer | yes |
| `ContractExposure` | `contract_number` | string | yes |
| `ContractExposure` | `contract_value_minor` | integer | yes |
| `ContractExposure` | `currency_code` | string | yes |
| `ContractExposure` | `customer_name` | string | yes |
| `ContractExposure` | `label` | string | yes |
| `ContractExposure` | `missing_rate_message` | string or null | yes |
| `ContractExposure` | `movement_since_signing_minor` | integer or null | yes |
| `ContractExposure` | `signing_rate` | string | yes |
| `ContractExposure` | `title` | string | yes |
| `ContractExposure` | `unbilled_at_as_at_rate_minor` | integer or null | yes |
| `ContractExposure` | `unbilled_at_signing_rate_minor` | integer | yes |
| `ContractExposure` | `unbilled_minor` | integer | yes |
| `FxExposure` | `anomalies` | array of string | yes |
| `FxExposure` | `as_at` | date | yes |
| `FxExposure` | `company_id` | integer | yes |
| `FxExposure` | `contracts` | array of ContractExposure | yes |
| `FxExposure` | `currencies` | array of CurrencyExposure | yes |
| `FxExposure` | `functional_currency` | string | yes |
| `FxExposure` | `items` | array of FxPositionItem | yes |
| `RegisterJournal` | `id` | integer | yes |
| `RegisterJournal` | `journal_number` | string or null | yes |
| `RealisedFxRow` | `carrying_cleared_minor` | integer | yes |
| `RealisedFxRow` | `counterparty_code` | string or null | yes |
| `RealisedFxRow` | `currency_code` | string | yes |
| `RealisedFxRow` | `direction` | string (one of `gain`, `loss`, `none`) | yes |
| `RealisedFxRow` | `document_number` | string or null | yes |
| `RealisedFxRow` | `functional_settled_minor` | integer | yes |
| `RealisedFxRow` | `gl_date` | date | yes |
| `RealisedFxRow` | `journal` | RegisterJournal | yes |
| `RealisedFxRow` | `journal_line_number` | integer | yes |
| `RealisedFxRow` | `realised_fx_minor` | integer | yes |
| `RealisedFxRow` | `settlement_id` | integer or null | yes |
| `RealisedFxRow` | `settlement_kind` | string (one of `ap_payment`, `ar_receipt`, `fx_transaction`) or null | yes |
| `RealisedFxRow` | `settlement_number` | string | yes |
| `RealisedFxRow` | `traced` | boolean | yes |
| `RealisedFxRow` | `transaction_amount_minor` | integer | yes |
| `RealisedFxRegister` | `agrees` | boolean | yes |
| `RealisedFxRegister` | `company_id` | integer | yes |
| `RealisedFxRegister` | `date_from` | date | yes |
| `RealisedFxRegister` | `date_to` | date | yes |
| `RealisedFxRegister` | `functional_currency` | string | yes |
| `RealisedFxRegister` | `ledger_7100_movement_minor` | integer | yes |
| `RealisedFxRegister` | `register_total_minor` | integer | yes |
| `RealisedFxRegister` | `rows` | array of RealisedFxRow | yes |
| `ContractSummary` | `company_id` | integer | yes |
| `ContractSummary` | `contract_number` | string | yes |
| `ContractSummary` | `contract_value_minor` | integer | yes |
| `ContractSummary` | `created_at` | date-time | yes |
| `ContractSummary` | `created_by` | UserRef | yes |
| `ContractSummary` | `currency_code` | string | yes |
| `ContractSummary` | `customer` | CodeRef | yes |
| `ContractSummary` | `id` | integer | yes |
| `ContractSummary` | `milestones_count` | integer | yes |
| `ContractSummary` | `milestones_linked_count` | integer | yes |
| `ContractSummary` | `project` | CodeRef or null | yes |
| `ContractSummary` | `signed_on` | date | yes |
| `ContractSummary` | `signing_rate` | string | yes |
| `ContractSummary` | `status` | string | yes |
| `ContractSummary` | `title` | string | yes |
| `ContractPage` | `items` | array of ContractSummary | yes |
| `ContractPage` | `total` | integer | yes |
| `ContractMilestone` | `amount_minor` | integer | yes |
| `ContractMilestone` | `code` | string | yes |
| `ContractMilestone` | `customer_invoice` | LinkedInvoice or null | yes |
| `ContractMilestone` | `description` | string | yes |
| `ContractMilestone` | `id` | integer | yes |
| `ContractMilestone` | `linked_at` | date-time or null | yes |
| `ContractMilestone` | `linked_by` | UserRef or null | yes |
| `ContractMilestone` | `share_percent` | string | yes |
| `LinkedInvoice` | `gross_minor` | integer | yes |
| `LinkedInvoice` | `id` | integer | yes |
| `LinkedInvoice` | `invoice_number` | string | yes |
| `LinkedInvoice` | `status` | string | yes |
| `Contract` | `allowed_actions` | array of string | yes |
| `Contract` | `company_id` | integer | yes |
| `Contract` | `contract_number` | string | yes |
| `Contract` | `contract_value_minor` | integer | yes |
| `Contract` | `created_at` | date-time | yes |
| `Contract` | `created_by` | UserRef | yes |
| `Contract` | `currency_code` | string | yes |
| `Contract` | `customer` | CodeRef | yes |
| `Contract` | `id` | integer | yes |
| `Contract` | `milestones` | array of ContractMilestone | yes |
| `Contract` | `milestones_count` | integer | yes |
| `Contract` | `milestones_linked_count` | integer | yes |
| `Contract` | `project` | CodeRef or null | yes |
| `Contract` | `signed_on` | date | yes |
| `Contract` | `signing_rate` | string | yes |
| `Contract` | `status` | string | yes |
| `Contract` | `title` | string | yes |
| `ContractFxSummary` | `as_at` | date | yes |
| `ContractFxSummary` | `closing_rate` | string | yes |
| `ContractFxSummary` | `contract_gbp_at_signing_reference_minor` | integer | yes |
| `ContractFxSummary` | `contract_id` | integer | yes |
| `ContractFxSummary` | `contract_number` | string | yes |
| `ContractFxSummary` | `contract_value_eur_minor` | integer | yes |
| `ContractFxSummary` | `currency_code` | string | yes |
| `ContractFxSummary` | `debtor_cleared_at_carrying_rate_minor` | integer | yes |
| `ContractFxSummary` | `functional_currency` | string | yes |
| `ContractFxSummary` | `fx_movement_on_unbilled_exposure_since_signing_not_posted_minor` | integer | yes |
| `ContractFxSummary` | `m1_invoiced_eur_minor` | integer | yes |
| `ContractFxSummary` | `m1_invoiced_gbp_minor` | integer | yes |
| `ContractFxSummary` | `open_debtor_at_31_oct_eur_minor` | integer | yes |
| `ContractFxSummary` | `open_debtor_carrying_before_revaluation_minor` | integer | yes |
| `ContractFxSummary` | `open_debtor_revalued_at_0_8725_minor` | integer | yes |
| `ContractFxSummary` | `realised_fx_minor` | integer | yes |
| `ContractFxSummary` | `receipt_eur_minor` | integer | yes |
| `ContractFxSummary` | `receipt_gbp_at_0_8710_minor` | integer | yes |
| `ContractFxSummary` | `recognised_fx_from_contract_in_october_minor` | integer | yes |
| `ContractFxSummary` | `signing_rate` | string | yes |
| `ContractFxSummary` | `unbilled_contract_value_eur_minor` | integer | yes |
| `ContractFxSummary` | `unbilled_exposure_at_closing_rate_minor` | integer | yes |
| `ContractFxSummary` | `unbilled_exposure_at_signing_rate_minor` | integer | yes |
| `ContractFxSummary` | `unrealised_fx_on_debtor_minor` | integer | yes |
| `TreasuryBankRef` | `code` | string | yes |
| `TreasuryBankRef` | `currency_code` | string | yes |
| `TreasuryBankRef` | `id` | integer | yes |
| `TreasuryBankRef` | `name` | string | yes |
| `FxTransactionSummary` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `FxTransactionSummary` | `buy_amount_minor` | integer | yes |
| `FxTransactionSummary` | `buy_bank_account` | TreasuryBankRef | yes |
| `FxTransactionSummary` | `buy_currency` | string | yes |
| `FxTransactionSummary` | `buy_rate` | string | yes |
| `FxTransactionSummary` | `company_id` | integer | yes |
| `FxTransactionSummary` | `id` | integer | yes |
| `FxTransactionSummary` | `journal` | JournalLink or null | yes |
| `FxTransactionSummary` | `prepared_at` | date-time | yes |
| `FxTransactionSummary` | `prepared_by` | UserRef | yes |
| `FxTransactionSummary` | `realised_fx_direction` | string (one of `gain`, `loss`, `none`) | yes |
| `FxTransactionSummary` | `realised_fx_minor` | integer | yes |
| `FxTransactionSummary` | `reference` | string or null | yes |
| `FxTransactionSummary` | `sell_amount_minor` | integer | yes |
| `FxTransactionSummary` | `sell_bank_account` | TreasuryBankRef | yes |
| `FxTransactionSummary` | `sell_currency` | string | yes |
| `FxTransactionSummary` | `sell_rate` | string | yes |
| `FxTransactionSummary` | `status` | string (one of `pending_approval`, `posted`, `rejected`) | yes |
| `FxTransactionSummary` | `trade_date` | date | yes |
| `FxTransactionSummary` | `transaction_number` | string | yes |
| `FxTransactionPage` | `items` | array of FxTransactionSummary | yes |
| `FxTransactionPage` | `total` | integer | yes |
| `FxTransaction` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `FxTransaction` | `approved_at` | date-time or null | yes |
| `FxTransaction` | `approved_by` | UserRef or null | yes |
| `FxTransaction` | `buy_amount_minor` | integer | yes |
| `FxTransaction` | `buy_bank_account` | TreasuryBankRef | yes |
| `FxTransaction` | `buy_currency` | string | yes |
| `FxTransaction` | `buy_rate` | string | yes |
| `FxTransaction` | `company_id` | integer | yes |
| `FxTransaction` | `functional_currency` | string | yes |
| `FxTransaction` | `id` | integer | yes |
| `FxTransaction` | `journal` | JournalLink or null | yes |
| `FxTransaction` | `journal_lines` | array of TreasuryJournalLine | yes |
| `FxTransaction` | `posted_at` | date-time or null | yes |
| `FxTransaction` | `prepared_at` | date-time | yes |
| `FxTransaction` | `prepared_by` | UserRef | yes |
| `FxTransaction` | `realised_fx_direction` | string (one of `gain`, `loss`, `none`) | yes |
| `FxTransaction` | `realised_fx_minor` | integer | yes |
| `FxTransaction` | `reference` | string or null | yes |
| `FxTransaction` | `rejected_at` | date-time or null | yes |
| `FxTransaction` | `rejected_by` | UserRef or null | yes |
| `FxTransaction` | `rejection_reason` | string or null | yes |
| `FxTransaction` | `sell_amount_minor` | integer | yes |
| `FxTransaction` | `sell_bank_account` | TreasuryBankRef | yes |
| `FxTransaction` | `sell_currency` | string | yes |
| `FxTransaction` | `sell_rate` | string | yes |
| `FxTransaction` | `status` | string (one of `pending_approval`, `posted`, `rejected`) | yes |
| `FxTransaction` | `total_credit_minor` | integer | yes |
| `FxTransaction` | `total_debit_minor` | integer | yes |
| `FxTransaction` | `trade_date` | date | yes |
| `FxTransaction` | `transaction_number` | string | yes |
| `IntercompanySide` | `bank_account` | TreasuryBankRef | yes |
| `IntercompanySide` | `company` | CompanyCodeRef | yes |
| `IntercompanySide` | `functional_amount_minor` | integer | yes |
| `IntercompanySide` | `functional_currency` | string | yes |
| `IntercompanySide` | `journal` | JournalLink or null | yes |
| `IntercompanySide` | `rate` | string | yes |
| `IntercompanyAgreement` | `agrees` | boolean | yes |
| `IntercompanyAgreement` | `difference_minor` | integer | yes |
| `IntercompanyAgreement` | `payable_2300_minor` | integer | yes |
| `IntercompanyAgreement` | `receivable_1300_minor` | integer | yes |
| `IntercompanyJournalLines` | `company` | CompanyCodeRef | yes |
| `IntercompanyJournalLines` | `functional_currency` | string | yes |
| `IntercompanyJournalLines` | `lines` | array of TreasuryJournalLine | yes |
| `IntercompanyJournalLines` | `total_credit_minor` | integer | yes |
| `IntercompanyJournalLines` | `total_debit_minor` | integer | yes |
| `IntercompanySummary` | `agreement` | IntercompanyAgreement or null | yes |
| `IntercompanySummary` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `IntercompanySummary` | `amount_minor` | integer | yes |
| `IntercompanySummary` | `currency_code` | string | yes |
| `IntercompanySummary` | `description` | string | yes |
| `IntercompanySummary` | `from_side` | IntercompanySide | yes |
| `IntercompanySummary` | `ic_number` | string | yes |
| `IntercompanySummary` | `id` | integer | yes |
| `IntercompanySummary` | `prepared_at` | date-time | yes |
| `IntercompanySummary` | `prepared_by` | UserRef | yes |
| `IntercompanySummary` | `status` | string (one of `pending_approval`, `posted`, `rejected`) | yes |
| `IntercompanySummary` | `to_side` | IntercompanySide | yes |
| `IntercompanySummary` | `transaction_date` | date | yes |
| `IntercompanyPage` | `items` | array of IntercompanySummary | yes |
| `IntercompanyPage` | `total` | integer | yes |
| `IntercompanyTransaction` | `agreement` | IntercompanyAgreement or null | yes |
| `IntercompanyTransaction` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `IntercompanyTransaction` | `amount_minor` | integer | yes |
| `IntercompanyTransaction` | `approved_at` | date-time or null | yes |
| `IntercompanyTransaction` | `approved_by` | UserRef or null | yes |
| `IntercompanyTransaction` | `currency_code` | string | yes |
| `IntercompanyTransaction` | `description` | string | yes |
| `IntercompanyTransaction` | `from_side` | IntercompanySide | yes |
| `IntercompanyTransaction` | `ic_number` | string | yes |
| `IntercompanyTransaction` | `id` | integer | yes |
| `IntercompanyTransaction` | `journals` | array of IntercompanyJournalLines | yes |
| `IntercompanyTransaction` | `posted_at` | date-time or null | yes |
| `IntercompanyTransaction` | `prepared_at` | date-time | yes |
| `IntercompanyTransaction` | `prepared_by` | UserRef | yes |
| `IntercompanyTransaction` | `rejected_at` | date-time or null | yes |
| `IntercompanyTransaction` | `rejected_by` | UserRef or null | yes |
| `IntercompanyTransaction` | `rejection_reason` | string or null | yes |
| `IntercompanyTransaction` | `status` | string (one of `pending_approval`, `posted`, `rejected`) | yes |
| `IntercompanyTransaction` | `to_side` | IntercompanySide | yes |
| `IntercompanyTransaction` | `transaction_date` | date | yes |
| `CounterpartyAccount` | `code` | string | yes |
| `CounterpartyAccount` | `currency_code` | string | yes |
| `CounterpartyAccount` | `id` | integer | yes |
| `CounterpartyAccount` | `name` | string | yes |
| `CounterpartyAccountList` | `items` | array of CounterpartyAccount | yes |
| `CashBankRef` | `code` | string | yes |
| `CashBankRef` | `currency_code` | string | yes |
| `CashBankRef` | `gl_account_code` | string | yes |
| `CashBankRef` | `id` | integer | yes |
| `CashBankRef` | `name` | string | yes |
| `CashAccount` | `balance_minor` | integer | yes |
| `CashAccount` | `bank_account` | CashBankRef | yes |
| `CashAccount` | `carrying_minor` | integer | yes |
| `CashAccount` | `last_reconciled_period_end` | date or null | yes |
| `CashAccount` | `latest_statement_closing_minor` | integer or null | yes |
| `CashAccount` | `latest_statement_date` | date or null | yes |
| `CashCompany` | `accounts` | array of CashAccount | yes |
| `CashCompany` | `company` | CompanyCodeRef | yes |
| `CashCompany` | `functional_currency` | string | yes |
| `CashCompany` | `rate_to_group` | string or null | yes |
| `CashCompany` | `total_functional_minor` | integer | yes |
| `CashCompany` | `total_group_minor` | integer or null | yes |
| `CashPosition` | `as_at` | date | yes |
| `CashPosition` | `companies` | array of CashCompany | yes |
| `CashPosition` | `group_currency` | string | yes |
| `CashPosition` | `group_total_minor` | integer or null | yes |
| `CashPosition` | `missing_rates` | array of string | yes |
| `CashPosition` | `scope` | string (one of `company`, `group`) | yes |
| `LiquidityBucket` | `closing_minor` | integer | yes |
| `LiquidityBucket` | `end_date` | date or null | yes |
| `LiquidityBucket` | `key` | string | yes |
| `LiquidityBucket` | `label` | string | yes |
| `LiquidityBucket` | `opening_minor` | integer | yes |
| `LiquidityBucket` | `payments_minor` | integer | yes |
| `LiquidityBucket` | `receipts_minor` | integer | yes |
| `LiquidityBucket` | `start_date` | date or null | yes |
| `LiquidityCurrency` | `beyond_horizon_payments_minor` | integer | yes |
| `LiquidityCurrency` | `beyond_horizon_receipts_minor` | integer | yes |
| `LiquidityCurrency` | `buckets` | array of LiquidityBucket | yes |
| `LiquidityCurrency` | `closing_functional_minor` | integer or null | yes |
| `LiquidityCurrency` | `closing_minor` | integer | yes |
| `LiquidityCurrency` | `currency_code` | string | yes |
| `LiquidityCurrency` | `opening_cash_minor` | integer | yes |
| `LiquidityCurrency` | `opening_functional_minor` | integer or null | yes |
| `LiquidityCurrency` | `rate` | string or null | yes |
| `LiquidityForecast` | `as_at` | date | yes |
| `LiquidityForecast` | `assumptions` | array of string | yes |
| `LiquidityForecast` | `company_id` | integer | yes |
| `LiquidityForecast` | `currencies` | array of LiquidityCurrency | yes |
| `LiquidityForecast` | `functional_currency` | string | yes |
| `LiquidityForecast` | `total_closing_functional_minor` | integer or null | yes |
| `LiquidityForecast` | `weeks` | integer | yes |
| `SettlementBankAccount` | `code` | string | yes |
| `SettlementBankAccount` | `currency_code` | string | yes |
| `SettlementBankAccount` | `gl_account_code` | string | yes |
| `SettlementBankAccount` | `id` | integer | yes |
| `SettlementBankAccount` | `is_default` | boolean | yes |
| `SettlementBankAccount` | `name` | string | yes |
| `SettlementBankAccountList` | `items` | array of SettlementBankAccount | yes |

**Fields added to existing response schemas** (see 16.11): `PaymentBatch`, `PaymentBatchSummary` and `CustomerReceipt` gain `bank_account_id` (integer), `bank_account_name` (string), `bank_account_currency` (string) and `bank_gl_account_code` (string), and their `bank_account_code` (string) now holds the bank account's code; `CustomerInvoice`, the `InvoiceBalance` block of supplier invoices, and `CustomerReceipt` gain `carrying_amount_minor` (integer); `CustomerInvoice` and `InvoiceBalance` also gain `revaluation_adjustment_minor` (integer), `carrying_rate` (string) and `last_revaluation` (`LastRevaluation` or null); `BatchPayment` gains `carrying_amount_minor` and `PaymentDocument` `carrying_minor` and `carrying_rate`; `Journal` and `JournalSummary` `source`, and `ApprovalItem.type`, gain the new values (16.11).

**New schema used by the carrying amount**

| Schema | Field | Type | Required |
|---|---|---|---|
| `LastRevaluation` | `adjustment_minor` | integer | yes |
| `LastRevaluation` | `closing_rate` | string | yes |
| `LastRevaluation` | `revaluation_date` | date | yes |
| `LastRevaluation` | `revaluation_id` | integer | yes |
| `LastRevaluation` | `revaluation_number` | string | yes |

### 16.4 Exchange rates

#### GET /api/v1/exchange-rates

- **Method:** GET. Success status: 200.
- **Purpose:** List exchange rates, newest date first, with the filters of the rates screen. The rate is functional-currency units per 1 unit of the first currency (EURGBP: GBP per 1 EUR) as 4 dp text. Every rate is synthetic or typed in by a user (`is_synthetic` is always true): the eight bar EURGBP rates (`synthetic_bar`), the 496 generated demo rates (`synthetic_demo`) and rates added through `POST /exchange-rates` (`manual`). There is no live market data. Lookup everywhere is by the exact date: the list shows what exists, nothing is derived.
- **Request schema:** Query: `from`: string (pattern `^[A-Z]{3}$`) or null; `to`: string (pattern `^[A-Z]{3}$`) or null; `date_from`: date or null; `date_to`: date or null; `rate_type`: string (one of `daily`, `closing`) or null; `source`: string (one of `synthetic_bar`, `synthetic_demo`, `manual`) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `ExchangeRatePage`.
- **Validation:** Filters `from`, `to` (three capital letters), `date_from`, `date_to` (YYYY-MM-DD, `date_from` not after `date_to`: 422 `invalid_date_range`), `rate_type` (`daily` or `closing`) and `source` (`synthetic_bar`, `synthetic_demo` or `manual`); an unknown `rate_type` or `source` is a schema violation (422 list body). `limit` 1 to 200 (default 50), `offset` from 0. Ordered by rate date descending, then id descending.
- **Permissions:** `fx.rates.read` (held in any company: rates are group-wide).
- **Error handling:** 401 `not_authenticated`; 403 `forbidden`; 422 list body for schema violations (section 2); 422 `invalid_date_range`.
- **Database effects:** Read-only: `exchange_rates`, `users`.
- **Audit effects:** None.

#### POST /api/v1/exchange-rates

- **Method:** POST. Success status: 201.
- **Purpose:** Add one exchange rate. Rates are insert-only (`DATABASE_DESIGN.md` 11.4): there is no edit and no delete, and a wrong rate cannot be corrected in place. The rate is stored at 4 dp with source `manual` and the caller as `created_by`. It is a synthetic, manually entered rate, never market data.
- **Request schema:** Body: `ExchangeRateInput` (section 16.3).
- **Response schema:** 201 `ExchangeRate`.
- **Validation:** Schema first (`ExchangeRateInput`: unknown fields refused, `rate` digits with at most 4 decimals, `rate_type` `daily` or `closing`). Then the engine, first error wins: each currency must exist and be active (422 `invalid_currency`); the two currencies must differ (422 `invalid_pair`); the date (422 `invalid_date`); the type (422 `invalid_rate_type`); the rate must be decimal text greater than zero with at most 4 decimal places, never a float or a signed or scientific value, and is stored padded to 4 dp, for example `0.87` as `0.8700` (422 `invalid_rate`); a second rate for the same pair and date is refused (409 `rate_exists`, `detail.from_currency`, `to_currency`, `rate_date`, `existing_rate_id`), because rates cannot be replaced.
- **Permissions:** `fx.rates.manage` in any company (`FC` and `TREASURY_ANALYST`); rates are group-wide, so the permission is not judged per company.
- **Error handling:** 401 `not_authenticated`; 403 `forbidden`; 422 list body for schema violations (section 2); 409 `rate_exists`; 422 `invalid_currency`, `invalid_pair`, `invalid_date`, `invalid_rate_type`, `invalid_rate`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `exchange_rates` row (`source` `manual`, `created_by_user_id` the caller). The unique pair-and-date constraint backs the 409; the insert-only triggers forbid any later change.
- **Audit effects:** `exchange_rate.created`, `detail_json` `{from_currency, to_currency, rate_date, rate, rate_type, source}`; `company_id` is null (group-wide).

### 16.5 FX revaluation

Every revaluation walks one path: preview (nothing saved) then prepare (Proposed, journal `pending_approval`) then a **different** user approves (journal posted, revaluation Posted) or rejects. The bar's scenario E (MCUK, 31 October 2026) is prepared this way; its journal is left Proposed in the shared end-to-end database for the close (Day 9) and is approved and posted at engine and API level in isolated databases.

#### GET /api/v1/fx-revaluations

- **Method:** GET. Success status: 200.
- **Purpose:** List the FX revaluations of one company, newest revaluation date first, with status, totals, the journal link and the caller's `allowed_actions` (`approve`, `reject`).
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `proposed`, `posted`, `rejected`) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `RevaluationPage`.
- **Validation:** `company_id` required; optional `status` (`proposed`, `posted`, `rejected`); `limit` 1 to 200 (default 50), `offset` from 0.
- **Permissions:** `fx.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `fx_revaluations`, `financial_periods`, `journal_headers`, `companies`, `users`.
- **Audit effects:** None.

#### POST /api/v1/fx-revaluations/preview

- **Method:** POST. Success status: 200.
- **Purpose:** Compute the revaluation of an open period without saving anything: every foreign-currency monetary item of the company at the period end date, its transaction balance, functional carrying amount, the closing rate looked up in `exchange_rates` for that exact date, the revalued amount (`HALF_UP(transaction balance x closing rate)`, sign re-applied) and the unrealised FX (revalued less carrying; a gain on an asset or a fall in a liability is a gain), the totals, and the journal lines that would be proposed (transaction amount 0 on the revalued item's own line; the 7200 line in the functional currency at 1.0000). Items whose ledger entries cannot be classed are listed in `anomalies`.
- **Request schema:** Body: `RevaluationInput` (section 16.3).
- **Response schema:** 200 `RevaluationPreview`.
- **Validation:** Body `RevaluationInput` `{company_id, period_id}`. The period must belong to the company (404 `not_found` otherwise) and be `open` (409 `period_not_open`, `detail.period`). Every currency of an item needs a rate for the period end date (422 `rate_not_found`, the message names the pair and the date); there is no inverse, cross-rate or nearest-date fallback. The monetary accounts are every GL account linked to a bank account of the company plus 1100, 1110, 1150, 1300, 2100, 2150, 2160, 2300 and 2900; everything else is not revalued. Items with a zero adjustment are listed and have no journal lines. A preview with no non-zero adjustment succeeds (the refusal `nothing_to_revalue` is made by prepare).
- **Permissions:** `fx.revaluations.prepare` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `period_not_open`; 422 `rate_not_found`.
- **Database effects:** Read-only: `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `bank_accounts`, `customers`, `suppliers`, `contractors`, the AP and AR document tables (to link an item to an open document), `exchange_rates`, `financial_periods`. Nothing is written, no number is consumed.
- **Audit effects:** None.

#### POST /api/v1/fx-revaluations

- **Method:** POST. Success status: 201.
- **Purpose:** Prepare the revaluation of a period: create the revaluation (status `proposed`, shown as Proposed) and its journal (source `fx_revaluation`, series `FX`, ledger status `pending_approval`, GL date the period end) in one transaction. One pair of lines per item with a non-zero adjustment, in item order (account code, then counterparty code, then reference), debit line first: an asset gain is Dr item / Cr 7200, an asset loss Dr 7200 / Cr item, a liability loss Dr 7200 / Cr item, a liability gain Dr item / Cr 7200. Nothing reaches the ledger until a second user approves. Not reversed in the next period.
- **Request schema:** Body: `RevaluationInput` (section 16.3).
- **Response schema:** 201 `Revaluation`.
- **Validation:** As the preview, then the ordering rules: one live (proposed or posted) revaluation per company and period (409 `revaluation_exists`, `detail.revaluation_number`); none may exist for a later period (409 `later_revaluation_exists`) and an earlier period's revaluation must not still be proposed (409 `earlier_revaluation_pending`); at least one item must have a non-zero adjustment (422 `nothing_to_revalue`); and whatever the ledger engine refuses for the proposed journal (422 `journal_invalid`, 409 `period_not_open`). A rejected revaluation does not block a new one for its period. The number is `FXR-{UK|EU|ME}-{YYYY}-{MM}-{NN}` (the first October 2026 revaluation of MCUK is `FXR-UK-2026-10-01`) and the description is `FX revaluation {Month YYYY}`.
- **Permissions:** `fx.revaluations.prepare` in `company_id`. The caller becomes the preparer and can never approve or reject it.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `period_not_open`, `revaluation_exists`, `later_revaluation_exists`, `earlier_revaluation_pending`; 422 `rate_not_found`, `nothing_to_revalue`, `journal_invalid`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts a `journal_headers` row (`fx_revaluation`, `pending_approval`, `source_reference` the revaluation number, numbered from the `FX` series in `journal_sequences`) and its `journal_lines` (no `ledger_entries`), one `fx_revaluations` row (`proposed`, totals, `net_unrealised_minor` = gain less loss) and one `fx_revaluation_lines` row per item (zero-adjustment items included, without journal line numbers). The CHECKs, the partial unique index and the triggers of `DATABASE_DESIGN.md` 11.6 back the engine rules.
- **Audit effects:** `journal.created` (the journal) and `fx_revaluation.prepared`, `detail_json` `{revaluation_number, journal_id, net_unrealised_minor, period, items, items_revalued, journal_number}`.

#### GET /api/v1/fx-revaluations/{revaluation_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One revaluation: header, status (Proposed, Posted or Rejected), totals, who and when, the items (each with its linked document), the journal lines as proposed or as posted (a transaction amount of 0 on the revalued item's own lines) with the debit and credit totals, the journal link and status, and the caller's `allowed_actions`.
- **Request schema:** Path: `revaluation_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `Revaluation`.
- **Validation:** Path id only. The items are the stored `fx_revaluation_lines`, so a posted revaluation shows exactly what was posted.
- **Permissions:** `fx.read` in the revaluation's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `fx_revaluations`, `fx_revaluation_lines`, `journal_headers`, `journal_lines`, `chart_of_accounts`, the party and document tables, `users`.
- **Audit effects:** None.

#### POST /api/v1/fx-revaluations/{revaluation_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a proposed revaluation and post its journal unchanged, in one transaction. The items are recomputed first from the ledger and the rates: if any balance, carrying amount or closing rate differs from what was prepared the approval is refused (409 `revaluation_stale`: reject it and prepare again). After posting, the ledger carries the revalued amounts and the open foreign-currency documents carry the adjustments in their carrying amount.
- **Request schema:** Path: `revaluation_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `Revaluation`.
- **Validation:** The preparer is refused first (403 `segregation_of_duties`, checked before the permission), then the permission. Status must be `proposed` (409 `invalid_status`); the period must still be open (409 `period_not_open`); the recomputed items must equal the stored ones (409 `revaluation_stale`, `detail.revaluation_number`); the ledger engine re-validates the journal (422 `journal_invalid`).
- **Permissions:** `fx.revaluations.approve` in the revaluation's company (`GROUP_FD`, `FD`, `FC`), and a user other than the preparer (database CHECK `ck_fx_revaluations_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`, `revaluation_stale`; 422 `journal_invalid`, `rate_not_found`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. The journal goes `pending_approval` to `approved` to `posted` (approver, poster and times), inserts one `ledger_entries` row per journal line, and the revaluation becomes `posted` with `approved_by_user_id` and `approved_at`. A trigger refuses `posted` unless the journal is posted; a posted revaluation and its journal are frozen.
- **Audit effects:** `journal.approved` and `journal.posted` (the journal), `fx_revaluation.approved` and `fx_revaluation.posted`, each with `detail_json` `{revaluation_number, journal_id, net_unrealised_minor, journal_number}`.

#### POST /api/v1/fx-revaluations/{revaluation_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a proposed revaluation with a reason; its journal is rejected too and nothing reaches the ledger. A new revaluation may then be prepared for the period.
- **Request schema:** Body: `RejectInput` (section 16.3). Path: `revaluation_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `Revaluation`.
- **Validation:** Body `RejectInput` `{reason}`: the schema allows 3 to 500 characters, the engine requires 5 to 500 after trimming (422 `invalid_reason`). Status `proposed` (409 `invalid_status`); the preparer cannot reject their own revaluation (403 `segregation_of_duties`).
- **Permissions:** `fx.revaluations.approve` in the revaluation's company; never the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets the journal `rejected` (`rejected_by_user_id`, `rejected_at`, reasons) and the revaluation `rejected` with `rejected_by_user_id`, `rejected_at`, `rejection_reason`. The revaluation lines stay. The CHECK `rejected_has_who_and_why` and the frozen-when-final trigger apply.
- **Audit effects:** `journal.rejected` and `fx_revaluation.rejected`, `detail_json` `{revaluation_number, journal_id, net_unrealised_minor, reason}`.

### 16.6 Currency exposure and the realised-FX register

#### GET /api/v1/fx-exposure

- **Method:** GET. Success status: 200.
- **Purpose:** Currency exposure of one company at an as-at date: for each foreign currency the monetary assets, liabilities, net exposure and carrying amount, valued at the `exchange_rates` rate of the as-at date where one exists (otherwise `missing_rate_message` reads, for example, `no rate for EUR to GBP on 2026-10-31`), the monetary items behind them, and the economic exposure of every active foreign-currency contract: unbilled value, valued at the signing rate and at the as-at rate, and the movement since signing, always labelled not posted (no journal line carries it).
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `as_at` (required): date.
- **Response schema:** 200 `FxExposure`.
- **Validation:** `company_id` and `as_at` (a date) required. Monetary items are those of 16.5 (bank accounts, 1100, 1110, 1150, 1300, 2100, 2150, 2160, 2300, 2900) with a non-zero transaction or functional balance, from posted ledger entries with a GL date up to `as_at`, revaluation lines included in the carrying amount. Contract unbilled value is the contract value less the gross of the linked approved invoices dated up to `as_at`; contracts signed after `as_at` are omitted. Ledger entries that cannot be classed are listed in `anomalies`. Read-only: nothing is posted.
- **Permissions:** `fx.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `ledger_entries`, `bank_accounts`, `chart_of_accounts`, `contracts`, `contract_milestones`, `customer_invoices`, `exchange_rates`, the party and document tables.
- **Audit effects:** None.

#### GET /api/v1/fx-realised

- **Method:** GET. Success status: 200.
- **Purpose:** The realised-FX register of one company for a date range: every posted 7100 line traced to its settlement (an AP payment, an AR receipt or an FX transaction) with the document, currency, transaction amount, carrying amount cleared, functional amount settled, realised FX (gain or loss) and journal, the register total, and the ledger's 7100 movement for the range. The two totals must be equal; both are returned so the screen can show the check.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `date_from` (required): date; `date_to` (required): date.
- **Response schema:** 200 `RealisedFxRegister`.
- **Validation:** `company_id`, `date_from` and `date_to` required; `date_from` after `date_to` is 422 `invalid_range`. The range is on the GL date of the 7100 line. Realised FX is signed: positive is a gain, negative a loss, in functional minor units; the register shows the direction in words.
- **Permissions:** `fx.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_range`.
- **Database effects:** Read-only: `ledger_entries`, `journal_headers`, `journal_lines`, `supplier_payments`, `payment_batch_lines`, `customer_receipts`, `receipt_allocations`, `fx_transactions`, the invoice tables.
- **Audit effects:** None.

### 16.7 Contracts

#### GET /api/v1/contracts

- **Method:** GET. Success status: 200.
- **Purpose:** List the customer contracts of one company, newest signed first, with milestone counts and linked-milestone counts.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `ContractPage`.
- **Validation:** `company_id` required; `limit` 1 to 200 (default 50), `offset` from 0.
- **Permissions:** `contracts.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `contracts`, `contract_milestones`, `customers`, `projects`.
- **Audit effects:** None.

#### POST /api/v1/contracts

- **Method:** POST. Success status: 201.
- **Purpose:** Register a customer contract with its milestones. The signing rate is looked up in `exchange_rates` for the signed date and stored (never typed; 1.0000 for a contract in the functional currency). Nothing is posted: a contract is a register entry, and revenue recognition beyond milestone invoicing is not built (Day 6).
- **Request schema:** Body: `ContractInput` (section 16.3).
- **Response schema:** 201 `Contract`.
- **Validation:** Schema first (`ContractInput`: unknown fields refused; 1 to 50 milestones). Then the engine, first error wins: the number must look like `CT-{UK|EU|ME}-YYYY-NNN` (422 `invalid_contract_number`) and carry the company's prefix (422 `contract_number_company_mismatch`) and be unused (409 `duplicate_contract_number`); the customer must be an active customer of the company (422 `unknown_customer`, `customer_inactive`); the project must be a project of the company (422 `unknown_project`; the schema allows null but the engine and the table require one); the currency must be active (422 `unknown_currency`); value and amounts whole minor units from 1 to 10^13 (422 `invalid_amount`); text lengths (422 `invalid_text`); dates (422 `invalid_date`); each share is text with two decimals above 0 and at most 100 (422 `invalid_share`); milestone codes unique (422 `milestone_code_duplicate`); the shares add to 100.00 (422 `milestone_shares_invalid`, `detail.total`) and the amounts add to the contract value (422 `milestone_amounts_invalid`, `detail.total_minor`, `contract_value_minor`); the rate of the signed date must exist (422 `rate_not_found`).
- **Permissions:** `contracts.manage` in `company_id` (`FC`, `FM`, `PROJECT_ACCOUNTANT`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `duplicate_contract_number`; 422 `invalid_contract_number`, `contract_number_company_mismatch`, `unknown_customer`, `customer_inactive`, `unknown_project`, `unknown_currency`, `invalid_amount`, `invalid_text`, `invalid_date`, `invalid_share`, `milestones_required`, `invalid_milestone`, `milestone_code_duplicate`, `milestone_shares_invalid`, `milestone_amounts_invalid`, `rate_not_found`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `contracts` row (`status` `active`, `signing_rate` the looked-up rate) and its `contract_milestones` rows. The CHECKs (number format, value and amounts above zero, share format) and the party-company trigger back the engine checks.
- **Audit effects:** `contract.created`, `detail_json` `{contract_number, customer, project, currency_code, contract_value_minor, signing_rate, milestones}`.

#### GET /api/v1/contracts/{contract_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One contract with its milestones, each with its linked invoice (if any) and the caller's `allowed_actions` (`link_invoice` for a caller who can manage contracts while an unlinked milestone remains).
- **Request schema:** Path: `contract_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `Contract`.
- **Validation:** Path id only.
- **Permissions:** `contracts.read` in the contract's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `contracts`, `contract_milestones`, `customer_invoices`, `customers`, `projects`, `users`.
- **Audit effects:** None.

#### POST /api/v1/contracts/{contract_id}/milestones/{milestone_id}/link-invoice

- **Method:** POST. Success status: 200.
- **Purpose:** Link an approved customer invoice to a milestone (once). The link is what lets the contract FX summary and the exposure treat the milestone as billed; it posts nothing.
- **Request schema:** Body: `LinkInvoiceInput` (section 16.3). Path: `contract_id` (integer (min 1; max 2147483647)); `milestone_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `Contract`.
- **Validation:** Body `LinkInvoiceInput` `{customer_invoice_id}`. The milestone must belong to the contract (404 `not_found`) and be unlinked (409 `milestone_already_linked`); the invoice must be of the contract's company (422 `unknown_invoice`), `approved` (422 `invoice_not_approved`), of the contract's customer (422 `customer_mismatch`) and currency (422 `currency_mismatch`), with a gross amount equal to the milestone amount (422 `amount_mismatch`, `detail.invoice_gross_minor`, `milestone_amount_minor`), and not already linked to another milestone (409 `invoice_already_linked`). A link cannot be changed or removed afterwards (trigger).
- **Permissions:** `contracts.manage` in the contract's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `milestone_already_linked`, `invoice_already_linked`; 422 `unknown_invoice`, `invoice_not_approved`, `customer_mismatch`, `currency_mismatch`, `amount_mismatch`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets `customer_invoice_id`, `linked_by_user_id` and `linked_at` on the `contract_milestones` row. The triggers `link_update` and `link_set_once` and the UNIQUE constraint on `customer_invoice_id` back the engine.
- **Audit effects:** `contract.milestone_linked`, `detail_json` `{contract_number, milestone, invoice_number, amount_minor}`.

#### GET /api/v1/contracts/{contract_id}/fx-summary

- **Method:** GET. Success status: 200.
- **Purpose:** The contract's FX summary at an as-at date, computed from the ledger, the sub-ledger and the rates (nothing stored): contract value, its value at the signing rate, the invoiced milestone in the contract currency and in the functional currency, the receipt, the debtor cleared at the carrying rate, the realised FX, the open debtor, its carrying amount before revaluation and revalued at the closing rate, the unrealised FX on the debtor, the unbilled value in the contract currency, the unbilled exposure at the signing rate and at the closing rate, the movement on the unbilled exposure since signing (**not posted**: no journal line carries it) and the FX recognised in the month of the as-at date. The 17 figure fields are named after the keys of the frozen bar `scenario-day5-eur-2m-contract.yaml` (`expected.figures`), so the bar check is a field-by-field comparison; the names are the contract's, not generic.
- **Request schema:** Query: `as_at` (required): date. Path: `contract_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `ContractFxSummary`.
- **Validation:** `as_at` (a date) required. The closing rate is the `exchange_rates` row of `as_at` (422 `rate_not_found` when absent); the signing rate is the stored one. A contract in the functional currency has no FX: rates are 1.0000 and every FX figure is 0. The unbilled movement is an economic exposure and is labelled as such.
- **Permissions:** `contracts.read` in the contract's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `rate_not_found`.
- **Database effects:** Read-only: `contracts`, `contract_milestones`, `customer_invoices`, `receipt_allocations`, `customer_receipts`, `ledger_entries`, `fx_revaluation_lines`, `exchange_rates`.
- **Audit effects:** None.

### 16.8 FX transactions

#### GET /api/v1/fx-transactions

- **Method:** GET. Success status: 200.
- **Purpose:** List the FX transactions (treasury conversions and same-currency transfers) of one company, newest trade date first, with status and the caller's `allowed_actions`.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `pending_approval`, `posted`, `rejected`) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `FxTransactionPage`.
- **Validation:** `company_id` required; optional `status` (`pending_approval`, `posted`, `rejected`); `limit` 1 to 200 (default 50), `offset` from 0.
- **Permissions:** `fx.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `fx_transactions`, `bank_accounts`, `journal_headers`, `users`.
- **Audit effects:** None.

#### POST /api/v1/fx-transactions

- **Method:** POST. Success status: 201.
- **Purpose:** Prepare a conversion or transfer between two different active bank accounts of one company: sell an amount from one, buy an amount into the other. Nothing is posted: the journal that approval will post is worked out and shown (Dr buy bank in the buy currency, Cr sell bank in the sell currency, the difference to 7100 as realised FX on conversion, no 7100 line when the difference is zero or for a transfer). Rates are the exact-date rates of the trade date to the functional currency; they are synthetic or entered by hand.
- **Request schema:** Body: `FxTransactionInput` (section 16.3).
- **Response schema:** 201 `FxTransaction`.
- **Validation:** Schema first (`FxTransactionInput`). Then the engine, first error wins: each bank account must be an account of the company (422 `unknown_bank_account`) and active (422 `bank_account_inactive`) and the two must differ (422 `same_bank_account`); amounts whole minor units from 1 to 10^13 (422 `invalid_amount`); a same-currency transfer needs equal amounts (422 `transfer_amounts_differ`); the trade date must be in an open period (422 `period_not_found`, 409 `period_not_open`); the trade-date rate to the functional currency must exist for both currencies (422 `rate_not_found`); the sell account's ledger balance in its own currency at the trade date, revaluation lines excluded, must be at least the sell amount (422 `insufficient_funds`, `detail.balance_minor`, `required_minor`, `currency_code`; other pending FX transactions are not reserved). The number is `FXT-{UK|EU|ME}-{YYYY}-{NNNN}`.
- **Permissions:** `treasury.transactions.prepare` in `company_id` (`FM`, `TREASURY_ANALYST`). The caller becomes the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `period_not_open`; 422 `unknown_bank_account`, `bank_account_inactive`, `same_bank_account`, `invalid_amount`, `invalid_text`, `invalid_date`, `transfer_amounts_differ`, `period_not_found`, `rate_not_found`, `insufficient_funds`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `fx_transactions` row (`pending_approval`, both rates, `realised_fx_minor`, `journal_id` null). No journal and no ledger entry exist yet. The CHECKs (accounts differ, amounts above zero, transfer equal and no FX) and the bank-account trigger back the engine.
- **Audit effects:** `fx_transaction.prepared`, `detail_json` `{transaction_number, sell, buy, realised_fx_minor}`.

#### GET /api/v1/fx-transactions/{transaction_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One FX transaction with both bank accounts, both rates, the realised FX, who prepared, approved or rejected it and when, the journal lines as they will be posted (or as posted) and the caller's `allowed_actions`.
- **Request schema:** Path: `transaction_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `FxTransaction`.
- **Validation:** Path id only.
- **Permissions:** `fx.read` in the transaction's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `fx_transactions`, `bank_accounts`, `chart_of_accounts`, `journal_headers`, `journal_lines`, `users`.
- **Audit effects:** None.

#### POST /api/v1/fx-transactions/{transaction_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a pending FX transaction and post its journal (source `fx_conversion`, series `FX`, GL date the trade date) through the ledger engine, in one transaction. Lines in order: 1 Dr buy bank GL (buy currency), 2 Cr sell bank GL (sell currency), 3 7100 (functional currency, rate 1.0000) when the difference is not zero: Cr for a gain, Dr for a loss. Realised FX is the functional amount bought less the functional amount sold, both at the trade-date rates.
- **Request schema:** Path: `transaction_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `FxTransaction`.
- **Validation:** The preparer is refused first (403 `segregation_of_duties`). Status `pending_approval` (409 `invalid_status`); the sell account's balance is checked again at approval (422 `insufficient_funds`); the period must be open (409 `period_not_open`); the ledger engine validates the journal (422 `journal_invalid`).
- **Permissions:** `treasury.transactions.approve` in the transaction's company (`GROUP_FD`, `FD`, `FC`), and not the preparer (CHECK `ck_fx_transactions_approver_not_preparer`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`; 422 `insufficient_funds`, `journal_invalid`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts a posted `journal_headers` row, its `journal_lines` and `ledger_entries`; sets `status` `posted`, `approved_by_user_id`, `approved_at` and `journal_id` on the `fx_transactions` row together (CHECK `posted_has_approver_and_journal`, trigger `posted_needs_posted_journal`). A posted transaction is frozen.
- **Audit effects:** `journal.created`, `journal.approved`, `journal.posted` (the journal), `fx_transaction.approved` and `fx_transaction.posted`, each with `detail_json` `{transaction_number, journal_number}` (`posted` adds `realised_fx_minor`).

#### POST /api/v1/fx-transactions/{transaction_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a pending FX transaction with a reason. No journal exists at this point, so nothing is reversed.
- **Request schema:** Body: `RejectInput` (section 16.3). Path: `transaction_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `FxTransaction`.
- **Validation:** Body `RejectInput` `{reason}` (schema 3 to 500 characters; the engine requires 5 to 500: 422 `invalid_reason`). Status `pending_approval` (409 `invalid_status`); the preparer cannot reject their own (403 `segregation_of_duties`).
- **Permissions:** `treasury.transactions.approve` in the transaction's company; never the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets `status` `rejected`, `rejected_by_user_id`, `rejected_at` and `rejection_reason` on the `fx_transactions` row (CHECK `rejected_has_who_and_why`); the row is then frozen.
- **Audit effects:** `fx_transaction.rejected`, `detail_json` `{transaction_number, reason}`.

### 16.9 Intercompany records

#### GET /api/v1/intercompany-transactions

- **Method:** GET. Success status: 200.
- **Purpose:** List the intercompany funding records in which the company is the lender or the borrower, newest first, with both sides and, once posted, whether the lender's 1300 agrees with the borrower's 2300 in the transaction currency.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `status`: string (one of `pending_approval`, `posted`, `rejected`) or null; `limit`: integer (min 1; max 200); `offset`: integer (min 0; max 10000000).
- **Response schema:** 200 `IntercompanyPage`.
- **Validation:** `company_id` required; optional `status` (`pending_approval`, `posted`, `rejected`); `limit` 1 to 200 (default 50), `offset` from 0.
- **Permissions:** `fx.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `intercompany_transactions`, `companies`, `bank_accounts`, `ledger_entries` (for the agreement), `users`.
- **Audit effects:** None.

#### POST /api/v1/intercompany-transactions

- **Method:** POST. Success status: 201.
- **Purpose:** Prepare a funding transfer from a bank account of the lender (the company in `from_company_id`) to a bank account of the borrower, in one currency. Nothing is posted: approval will post Dr 1300 Intercompany receivable / Cr the lender's bank in the lender's ledger and Dr the borrower's bank / Cr 2300 Intercompany payable in the borrower's, each line in the transaction currency at that company's rate of the date to its own functional currency.
- **Request schema:** Body: `IntercompanyInput` (section 16.3).
- **Response schema:** 201 `IntercompanyTransaction`.
- **Validation:** Schema first (`IntercompanyInput`). Then the engine, first error wins: the companies must differ (422 `same_company`); each bank account must belong to its company (422 `bank_account_company_mismatch`), be active (422 `bank_account_inactive`) and be in the transaction currency (422 `bank_currency_mismatch`); amount from 1 to 10^13 (422 `invalid_amount`); the date must fall in an open period of both companies (422 `period_not_found`, 409 `period_not_open`); each company's rate of the date to its functional currency must exist (422 `rate_not_found`; same currency is 1.0000). The number is `IC-{YYYY}-{NNNN}`, numbered across the group.
- **Permissions:** `treasury.intercompany.prepare` in the lender's company (`FC`, `TREASURY_ANALYST`); the borrower's company need not be the caller's.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `period_not_open`; 422 `same_company`, `bank_account_company_mismatch`, `bank_account_inactive`, `bank_currency_mismatch`, `invalid_amount`, `invalid_text`, `invalid_date`, `period_not_found`, `rate_not_found`, `unknown_currency`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `intercompany_transactions` row (`pending_approval`, both journal ids null). No journal and no ledger entry yet. The CHECK (companies differ) and the bank-account trigger back the engine.
- **Audit effects:** `intercompany_transaction.prepared`, `detail_json` `{ic_number, from_company, to_company, currency_code, amount_minor}`: one row for each of the two companies.

#### GET /api/v1/intercompany-transactions/counterparty-accounts

- **Method:** GET. Success status: 200.
- **Purpose:** The active bank accounts of another company that a lender may pay into, so the preparer can choose the borrower's account without holding `bank.read` there.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647).
- **Response schema:** 200 `CounterpartyAccountList`.
- **Validation:** `company_id` (the borrower) required; an unknown company is 404.
- **Permissions:** `treasury.intercompany.prepare` in any company; the borrower company need not be accessible to the caller.
- **Error handling:** 401 `not_authenticated`; 403 `forbidden`; 404 `not_found` (unknown company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `bank_accounts`, `companies`.
- **Audit effects:** None.

#### GET /api/v1/intercompany-transactions/{record_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One intercompany record with both sides (company, bank account, functional amount) and both journals as they will be, or were, posted, the agreement of 1300 and 2300 once posted, and the caller's `allowed_actions`.
- **Request schema:** Path: `record_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `IntercompanyTransaction`.
- **Validation:** Path id only.
- **Permissions:** `fx.read` in either of the two companies the caller can access.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2) (404 only when the caller can access neither company).
- **Database effects:** Read-only: `intercompany_transactions`, `companies`, `bank_accounts`, `journal_headers`, `journal_lines`, `ledger_entries`, `users`.
- **Audit effects:** None.

#### POST /api/v1/intercompany-transactions/{record_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a pending intercompany record and post **both** journals in one transaction (source `intercompany`, series `IC`, GL date the transaction date, each in its own company's ledger; every line's reference is `{IC number} {other company code}`; 1300 and 2300 carry no counterparty dimension on Day 5). If either journal is refused (for example a closed period) nothing is posted for either.
- **Request schema:** Path: `record_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `IntercompanyTransaction`.
- **Validation:** The preparer is refused first (403 `segregation_of_duties`). The caller must hold the approve permission in **both** companies (403 `forbidden` otherwise). Status `pending_approval` (409 `invalid_status`); the ledger engine validates each journal (422 `journal_invalid`, 409 `period_not_open`).
- **Permissions:** `treasury.intercompany.approve` in both companies (`GROUP_FD`, `FD`), and not the preparer (CHECK `ck_intercompany_transactions_approver_not_preparer`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`; 422 `journal_invalid`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts two posted `journal_headers` rows (one per company), their `journal_lines` and `ledger_entries`; sets `status` `posted`, `approved_by_user_id`, `approved_at`, `from_journal_id` and `to_journal_id` together (CHECK `posted_has_approver_and_journals`, trigger `posted_needs_posted_journals`).
- **Audit effects:** `journal.created`, `journal.approved`, `journal.posted` for each journal, and `intercompany_transaction.approved` and `intercompany_transaction.posted` for each of the two companies, `detail_json` `{ic_number, from_journal_number, to_journal_number}`.

#### POST /api/v1/intercompany-transactions/{record_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a pending intercompany record with a reason; nothing was posted.
- **Request schema:** Body: `RejectInput` (section 16.3). Path: `record_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `IntercompanyTransaction`.
- **Validation:** Body `RejectInput` `{reason}` (schema 3 to 500 characters; engine 5 to 500: 422 `invalid_reason`). Status `pending_approval` (409 `invalid_status`); the preparer cannot reject their own (403 `segregation_of_duties`); the approve permission is needed in both companies.
- **Permissions:** `treasury.intercompany.approve` in both companies; never the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets `status` `rejected`, `rejected_by_user_id`, `rejected_at`, `rejection_reason` on the `intercompany_transactions` row; the row is then frozen.
- **Audit effects:** `intercompany_transaction.rejected`, `detail_json` `{ic_number, reason}`: one row for each of the two companies.

### 16.10 Cash position, liquidity forecast and settlement bank accounts

#### GET /api/v1/treasury/cash-position

- **Method:** GET. Success status: 200.
- **Purpose:** The cash position at an as-at date. For each bank account: its balance in its own currency (posted entries up to the date, revaluation lines excluded), its carrying amount in the company's functional currency (revaluation lines included), the latest imported statement closing balance and date, and the last reconciled period end. Per company the carrying amounts are summed in its functional currency. With `company_id` omitted the response is the group: every company where the caller holds `fx.read`, each in its functional currency, plus a group total in GBP only when every needed exact-date rate exists; otherwise the total is null and `missing_rates` lists the pairs (for example `AEDGBP on 2026-10-31`). All rates are synthetic.
- **Request schema:** Query: `as_at` (required): date; `company_id`: integer (min 1; max 2147483647) or null.
- **Response schema:** 200 `CashPosition`.
- **Validation:** `as_at` required; `company_id` optional. With `company_id` the caller needs `fx.read` there; without it the scope is the caller's companies with `fx.read` (an empty list, total null, when there are none: not an error). A company already in GBP, or with a zero total, needs no rate. An inactive bank account is listed only while it still holds a balance.
- **Permissions:** `fx.read` in `company_id`, or, for the group view, in each company listed.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown company or one the caller cannot access); 403 `forbidden`; 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `bank_accounts`, `ledger_entries`, `chart_of_accounts`, `bank_statements`, `reconciliation_sessions`, `exchange_rates`, `companies`.
- **Audit effects:** None.

#### GET /api/v1/treasury/liquidity-forecast

- **Method:** GET. Success status: 200.
- **Purpose:** A liquidity forecast per currency: opening cash at the as-at date, then open customer receipts and supplier payments by due date in an overdue bucket and weekly buckets, with the closing balance of each bucket. Computed live and never stored; the stated assumptions are returned in `assumptions`.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `as_at` (required): date; `weeks`: integer (min 1; max 26).
- **Response schema:** 200 `LiquidityForecast`.
- **Validation:** `company_id` and `as_at` required; `weeks` 1 to 26 (default 13; the schema refuses other values). Receipts are approved customer invoices dated up to `as_at` with an outstanding amount, at their due date; payments are approved supplier invoices dated up to `as_at` that are still open, at their due date; items due after the last week are totalled in `beyond_horizon_*`. No probability weighting; payroll and tax flows are not forecast (Day 7). The functional value of opening and closing cash is shown at the as-at rate where one exists, else null.
- **Permissions:** `fx.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_weeks`.
- **Database effects:** Read-only: `bank_accounts`, `ledger_entries`, `customer_invoices`, `receipt_allocations`, `supplier_invoices`, `supplier_credit_notes`, `payment_batch_lines`, `exchange_rates`.
- **Audit effects:** None.

#### GET /api/v1/settlement-bank-accounts

- **Method:** GET. Success status: 200.
- **Purpose:** The bank accounts an AP payment batch or an AR receipt may use: the company's active bank accounts in its functional currency or in any of the given document currencies (all active accounts when no `currency` is given), with `is_default` marking the company's operating account in its functional currency. The AP batch and AR receipt forms use it for their bank account choice.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `kind` (required): string (one of `ap_payment`, `ar_receipt`); `currency`: array of string or null.
- **Response schema:** 200 `SettlementBankAccountList`.
- **Validation:** `company_id` and `kind` (`ap_payment` or `ar_receipt`) required; `currency` optional and repeatable, each three capital letters, at most 10 (422 `invalid_currency`). Judged by the settlement permission, not `bank.read`.
- **Permissions:** `ap.payments.prepare` in `company_id` for `kind=ap_payment`; `ar.receipts.record` in `company_id` for `kind=ar_receipt`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_currency`.
- **Database effects:** Read-only: `bank_accounts`, `chart_of_accounts`, `companies`.
- **Audit effects:** None.

### 16.11 Changed Day 2 to Day 4 endpoints

50 existing operations behave differently on Day 5, in 10 groups. Their paths are unchanged and are described in sections 5, 8, 10 and 13; this section is the whole of what changes, under the nine headings. Where a field says "As Day 3" the Day 3 description in section 10 applies unchanged.

#### GET /api/v1/currencies

- **Method:** `GET /api/v1/currencies`.
- **Purpose:** List the active currencies by code. New on Day 5: each carries `functional_for`, the companies the caller can access whose functional currency it is, so the currencies screen shows GBP, EUR, USD and AED with their precision and which entity uses each.
- **Request schema:** None (no parameters).
- **Response schema:** 200 array of `CurrencyInfo` (`code`, `name`, `symbol`, `minor_units`, `functional_for`: array of `CompanyCodeRef`).
- **Validation:** None.
- **Permissions:** `currencies.read` (as Day 1).
- **Error handling:** 401 `not_authenticated`; 403 `forbidden`.
- **Database effects:** Read-only: `currencies`, `companies`.
- **Audit effects:** None.

#### GET /api/v1/exchange-rates

- **Method:** `GET /api/v1/exchange-rates`.
- **Purpose:** List exchange rates. The route moved from the approvals router to the FX router and gained filters and fields: `rate_type` and `source` filters, and `rate_type`, `source` and `created_by` on each rate. Full behaviour is in 16.4.
- **Request schema:** As 16.4.
- **Response schema:** 200 `ExchangeRatePage`. See 16.4.
- **Validation:** As 16.4.
- **Permissions:** `fx.rates.read` (as Day 3).
- **Error handling:** As 16.4.
- **Database effects:** Read-only.
- **Audit effects:** None.

#### Payment batches (9 operations)

- **Method:** `POST /api/v1/payment-batches`; `GET /api/v1/payment-batches`; `GET /api/v1/payment-batches/proposal`; `GET /api/v1/payment-batches/{batch_id}`; `POST /api/v1/payment-batches/{batch_id}/submit`; `POST /api/v1/payment-batches/{batch_id}/approve`; `POST /api/v1/payment-batches/{batch_id}/reject`; `POST /api/v1/payment-batches/{batch_id}/release`; `POST /api/v1/payment-batches/{batch_id}/cancel`.
- **Purpose:** A payment batch now chooses the company's bank account it pays from. `POST /payment-batches` accepts `bank_account_id` (and still accepts the Day 3 `bank_account_code`, a GL code such as `1010`; when both are given they must agree and the id wins). Omitted, the default is the company's active operating bank account in its functional currency (MCUK: `BA-UK-GBP-01` on GL 1010), so the Day 3 and bar paths are unchanged. Each document is cleared at its **carrying amount** (original functional amount less carrying already cleared plus the adjustments of posted revaluations), its 2100 line at the carrying rate (the closing rate of its latest posted revaluation, else the document rate) with a transaction-0 line for any rounding difference; realised FX is posted to 7100 on the carrying amount. A foreign-currency bank account is posted in its own currency at the payment-date rate. AP still pays documents in full only.
- **Request schema:** `POST /payment-batches`: body `PaymentBatchCreate` (section 16.3): `bank_account_id` (integer or null) and `bank_account_code` (four digits or null) are new and optional. The other operations: as Day 3.
- **Response schema:** `PaymentBatch` and `PaymentBatchSummary` gain `bank_account_id`, `bank_account_name`, `bank_account_currency` and `bank_gl_account_code`; **`bank_account_code` now holds the bank account's own code** (`BA-UK-GBP-01`), and the GL code that field held on Day 3 (`1010`) is `bank_gl_account_code`. `BatchPayment` and `PaymentDocument` gain the carrying amount (`carrying_amount_minor`, `carrying_minor`, `carrying_rate`).
- **Validation:** The bank account must be an active account of the batch's company (422 `unknown_bank_account`, also at release if it has been deactivated since) and in the company's functional currency or in the currency of every payment of the batch (422 `bank_currency_mismatch`, `detail.bank_currency`, `document_currency`). A revaluation posted after the batch was created changes a document's carrying amount: approve and release refuse a stale batch (409 `carrying_stale`, `detail.payment_number`): cancel it and create it again. Everything else as Day 3.
- **Permissions:** As Day 3.
- **Error handling:** As Day 3, plus 422 `unknown_bank_account`, `bank_currency_mismatch`; 409 `carrying_stale`.
- **Database effects:** As Day 3, plus `payment_batches.bank_account_id` (NOT NULL) and `bank_account_code` (its GL code; triggers tie both to the company); the released payments' journals post the bank line to the chosen bank account's GL account.
- **Audit effects:** As Day 3 (section 11).

#### Supplier invoices and the self-bill (8 operations)

- **Method:** `POST /api/v1/supplier-invoices`; `GET /api/v1/supplier-invoices/{invoice_id}`; `PUT /api/v1/supplier-invoices/{invoice_id}`; `POST /api/v1/supplier-invoices/{invoice_id}/submit`; `POST /api/v1/supplier-invoices/{invoice_id}/approve`; `POST /api/v1/supplier-invoices/{invoice_id}/reject`; `POST /api/v1/supplier-invoices/{invoice_id}/cancel`; `POST /api/v1/timesheets/{timesheet_id}/self-bill`.
- **Purpose:** The invoice balance now carries the invoice's carrying amount, so a foreign-currency creditor shows what it is carried at after a posted revaluation.
- **Request schema:** As Day 3.
- **Response schema:** The `InvoiceBalance` block of the invoice (and of the self-billed invoice returned by `POST /timesheets/{timesheet_id}/self-bill`) gains `carrying_amount_minor` (the open invoice's functional carrying amount, a positive number: the functional total, less the debit-positive adjustments of posted revaluation lines linked to it, so a credit adjustment makes the liability grow, less the carrying of its approved credit notes, less the carrying cleared by released payments), `revaluation_adjustment_minor` (those adjustments, signed, debit positive), `carrying_rate` (4 dp text: the closing rate of the latest posted revaluation, else the invoice rate) and `last_revaluation` (`LastRevaluation` or null: revaluation id, number and date, closing rate and the adjustment).
- **Validation:** As Day 3. The carrying amount is computed on read; nothing is stored.
- **Permissions:** As Day 3.
- **Error handling:** As Day 3.
- **Database effects:** As Day 3 (read-only additions).
- **Audit effects:** As Day 3.

#### Customer invoices (7 operations)

- **Method:** `POST /api/v1/customer-invoices`; `GET /api/v1/customer-invoices/{invoice_id}`; `PUT /api/v1/customer-invoices/{invoice_id}`; `POST /api/v1/customer-invoices/{invoice_id}/submit`; `POST /api/v1/customer-invoices/{invoice_id}/approve`; `POST /api/v1/customer-invoices/{invoice_id}/reject`; `POST /api/v1/customer-invoices/{invoice_id}/cancel`.
- **Purpose:** The customer invoice response now carries the invoice's carrying amount, which the receipt form and the contract FX summary use.
- **Request schema:** As Day 3.
- **Response schema:** `CustomerInvoice` gains `carrying_amount_minor` (functional carrying amount of the open invoice: functional amount due less carrying cleared by approved receipts plus the adjustments of posted revaluation lines linked to it), `revaluation_adjustment_minor`, `carrying_rate` and `last_revaluation`, as for supplier invoices; its balance block gains `carrying_rate`, the rate a receipt would clear it at.
- **Validation:** As Day 3. The carrying amount is computed on read; nothing is stored.
- **Permissions:** As Day 3.
- **Error handling:** As Day 3.
- **Database effects:** As Day 3 (read-only additions).
- **Audit effects:** As Day 3.

#### Customer receipts (6 operations)

- **Method:** `POST /api/v1/customer-receipts`; `GET /api/v1/customer-receipts/{receipt_id}`; `PUT /api/v1/customer-receipts/{receipt_id}`; `POST /api/v1/customer-receipts/{receipt_id}/submit`; `POST /api/v1/customer-receipts/{receipt_id}/approve`; `POST /api/v1/customer-receipts/{receipt_id}/reject`.
- **Purpose:** A receipt now chooses the company bank account the cash goes into, and may **part-settle** a foreign-currency invoice (scenario K-J2: a EUR 500,000.00 receipt against a EUR 2,000,000.00 invoice). Omitted `bank_account_id` defaults to the company's active operating account in its functional currency (MCUK: GL 1010), so the Day 3 path is unchanged. The journal is Dr the bank account's GL account (a foreign-currency bank account in the receipt currency at the receipt-date rate; a functional-currency one at the converted amount), Cr 1100 per allocation at the carrying rate, and 7100 for the realised FX on the **carrying amount** cleared. A partial receipt clears `HALF_UP(amount x carrying rate)`; a full receipt clears the remaining carrying amount exactly. Whole-receipt allocation still applies: unallocated cash is not supported.
- **Request schema:** `POST /customer-receipts` and `PUT /customer-receipts/{receipt_id}`: bodies `CustomerReceiptCreate` and `CustomerReceiptUpdate` (section 16.3) gain the optional `bank_account_id`. Other operations: as Day 3.
- **Response schema:** `CustomerReceipt` gains `bank_account_id`, `bank_account_name`, `bank_account_currency` and `bank_gl_account_code`, and **`bank_account_code` now holds the bank account's own code**, not the GL code (the GL code is `bank_gl_account_code`); `carrying_amount_minor` is the functional carrying amount cleared and `realised_fx_minor` the realised FX (signed, gain positive).
- **Validation:** The bank account must be an active account of the receipt's company (422 `unknown_bank_account`) and in its functional currency or the receipt currency (422 `bank_currency_mismatch`). An allocation may not exceed the invoice's outstanding amount (422 `over_allocated`, `detail.outstanding_minor`); an allocation that equals it clears the remaining carrying amount exactly. Everything else as Day 3.
- **Permissions:** As Day 3.
- **Error handling:** As Day 3, plus 422 `unknown_bank_account`, `bank_currency_mismatch`.
- **Database effects:** As Day 3, plus `customer_receipts.bank_account_id` (NOT NULL) and `bank_account_code`; the approved receipt's journal posts the bank line to the chosen account's GL account.
- **Audit effects:** As Day 3 (section 11).

#### Journals (9 operations: new sources, own workflows)

- **Method:** `GET /api/v1/journals`; `POST /api/v1/journals`; `GET /api/v1/journals/{journal_id}`; `PUT /api/v1/journals/{journal_id}`; `POST /api/v1/journals/{journal_id}/submit`; `POST /api/v1/journals/{journal_id}/approve`; `POST /api/v1/journals/{journal_id}/reject`; `POST /api/v1/journals/{journal_id}/post`; `POST /api/v1/journals/{journal_id}/reverse`.
- **Purpose:** Three new journal sources, `fx_revaluation`, `fx_conversion` and `intercompany`, are created, approved and posted by their own workflows (16.5, 16.8, 16.9), never through the journal workflow. The journal list and detail show them (`source`, `source_reference` the revaluation, FX transaction or intercompany number, numbers from the `FX` and `IC` series). A revaluation journal's lines show a transaction amount of 0 on the revalued item's line.
- **Request schema:** As Day 2 and Day 4.
- **Response schema:** `Journal` and `JournalSummary` `source` gain `fx_revaluation`, `fx_conversion` and `intercompany`. `allowed_actions` of such a journal is empty.
- **Validation:** `POST /journals/{id}/approve`, `/reject`, `/post` and `/reverse` on a journal of one of the three sources are refused (409 `subledger_journal`, `detail.source`, `detail.source_reference`): approve, reject or post it through its revaluation, FX transaction or intercompany record; a posted one is corrected by a new revaluation or a new transaction, not by reversal. The other operations behave as before; these journals cannot be created or edited through `POST` and `PUT` (the `source` of a manual journal is `manual` or `opening_balance`).
- **Permissions:** As Day 2 and Day 4 (the permission checks are unchanged; the refusal comes after them).
- **Error handling:** As Day 2 and Day 4, plus 409 `subledger_journal` on `approve`, `reject`, `post` and `reverse`.
- **Database effects:** None new.
- **Audit effects:** None new.

#### GET /api/v1/approvals (new item types)

- **Method:** `GET /api/v1/approvals`.
- **Purpose:** The caller's approval queue (10.15, 13.9). New on Day 5: three more item types, each only for a caller who holds the approving permission in the company and is not the preparer.
- **Request schema:** Query: `company_id` (required).
- **Response schema:** 200 `ApprovalQueue`; `ApprovalItem.type` gains `fx_revaluation` (a proposed revaluation; `id` the revaluation id, `number` `FXR-...`, `counterparty` `{company code} {Month YYYY}`, `amount_minor` the journal total in the functional currency, `action` approve), `fx_transaction` (a pending FX transaction; `id` its id, `number` `FXT-...`, `counterparty` `{sell currency} to {buy currency}`, the sell amount and currency, `action` approve) and `intercompany_transaction` (a pending intercompany record; `id` its id, `number` `IC-...`, `counterparty` `{lender code} to {borrower code}`, the transfer amount and currency, `action` approve).
- **Validation:** `company_id` required. An intercompany record appears in the queue of either of its two companies, but only to a caller who holds `treasury.intercompany.approve` in both.
- **Permissions:** Company access only. `fx_revaluation` items need `fx.revaluations.approve`; `fx_transaction` items `treasury.transactions.approve`; `intercompany_transaction` items `treasury.intercompany.approve` in both companies.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (company not accessible); 422 list body. A caller with no approving permission gets 200 with `items` empty.
- **Database effects:** Read-only: `fx_revaluations`, `fx_transactions`, `intercompany_transactions`, `journal_headers`, `companies`.
- **Audit effects:** None.

#### Bank adjustments and suspense clearance on a foreign-currency account (4 operations)

- **Method:** `POST /api/v1/reconciliations/{reconciliation_id}/adjustments`; `POST /api/v1/reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/approve`; `POST /api/v1/suspense-items/{item_id}/clearance`; `POST /api/v1/suspense-items/{item_id}/clearance/approve`.
- **Purpose:** Fee and suspense adjustments, and suspense clearances, on a bank account whose currency is not the company's functional currency are no longer refused (Day 4 returned 422 `foreign_currency_adjustment_not_supported`; that code no longer exists). Both lines of the journal are in the account's currency at the `exchange_rates` rate of the GL date (the period end for an adjustment, the clearing GL date for a clearance), functional amount `HALF_UP`; a functional-currency account is unchanged at 1.0000.
- **Request schema:** As Day 4.
- **Response schema:** As Day 4.
- **Validation:** A missing rate for the account's currency on the GL date is 422 `rate_not_found` (naming the pair and the date). Everything else as Day 4.
- **Permissions:** As Day 4.
- **Error handling:** As Day 4, plus 422 `rate_not_found`; the code `foreign_currency_adjustment_not_supported` is no longer returned.
- **Database effects:** As Day 4; the posted journal's lines carry the account's currency and the looked-up rate.
- **Audit effects:** As Day 4.

#### Reconciliations and revaluation lines (4 operations)

- **Method:** `POST /api/v1/reconciliations`; `GET /api/v1/reconciliations`; `GET /api/v1/reconciliations/{reconciliation_id}`; `POST /api/v1/reconciliations/{reconciliation_id}/run-matching`.
- **Purpose:** The ledger side of a reconciliation of a foreign-currency bank account no longer includes revaluation lines. A posted revaluation line on the bank GL account (journal source `fx_revaluation`, transaction amount 0, the account's currency) changes only the functional carrying amount: it is not a matching candidate, is not listed, and does not raise `currency_mismatch`, so a revaluation does not block sign-off.
- **Request schema:** As Day 4.
- **Response schema:** As Day 4.
- **Validation:** As Day 4. Ledger lines of another transaction currency, or with a transaction amount of 0 that are not revaluation lines, still raise `currency_mismatch`.
- **Permissions:** As Day 4.
- **Error handling:** As Day 4.
- **Database effects:** As Day 4.
- **Audit effects:** As Day 4.

## 17. Day 5 audit actions

Every rate creation, revaluation step, FX transaction step, intercompany step, contract registration and milestone link writes to `audit_logs` in the same transaction as the change: `entity_type` is the record type, `action` is `{entity_type}.{verb}`, `entity_id` the record id as text, `company_id` the record's company, `detail_json` a JSON object with sorted keys. Reads, previews and refused actions are not audited. A preview writes nothing.

| `entity_type` | Verbs written | Typical `detail_json` keys |
|---|---|---|
| `exchange_rate` | `created` (`company_id` null: rates are group-wide) | `from_currency`, `to_currency`, `rate_date`, `rate`, `rate_type`, `source` |
| `fx_revaluation` | `prepared`, `approved`, `posted`, `rejected` | `revaluation_number`, `journal_id`, `net_unrealised_minor`; `period`, `items`, `items_revalued`, `journal_number` on `prepared`; `journal_number` on `approved` and `posted`; `reason` on `rejected` |
| `fx_transaction` | `prepared`, `approved`, `posted`, `rejected` | `transaction_number`; `sell`, `buy`, `realised_fx_minor` on `prepared`; `journal_number` on `approved` and `posted` (`posted` adds `realised_fx_minor`); `reason` on `rejected` |
| `intercompany_transaction` | `prepared`, `approved`, `posted`, `rejected`, one row for **each** of the two companies | `ic_number`; `from_company`, `to_company`, `currency_code`, `amount_minor` on `prepared`; `from_journal_number`, `to_journal_number` on `approved` and `posted`; `reason` on `rejected` |
| `contract` | `created`, `milestone_linked` | `contract_number`; `customer`, `project`, `currency_code`, `contract_value_minor`, `signing_rate`, `milestones` on `created`; `milestone`, `invoice_number`, `amount_minor` on `milestone_linked` |
| `journal` | `created`, `approved`, `posted` for each journal an approved FX transaction, intercompany record or revaluation posts (revaluation and FX transaction: one journal; intercompany: two); `created` when a revaluation is prepared; `rejected` when one is rejected | as Day 2 and Day 3, plus `source` and `source_reference` |

An approved revaluation writes the three journal rows, `fx_revaluation.approved` and `fx_revaluation.posted`. A prepared revaluation writes `journal.created` and `fx_revaluation.prepared`. A prepared FX transaction or intercompany record writes no journal rows: the journal is created at approval. The audit table is not append-only (`DATABASE_DESIGN.md` 2.8).

## 18. Day 5 limits and plan versus implementation

Where the code differs from `docs/architecture/day-05-plan.md`, the code is described above. The differences and limits:

- **`docs/api/openapi.json` and the code agree.** The committed file is checked against `create_app().openapi()` by `backend/tests/test_docs_openapi.py` and has 162 operations; every Day 5 operation in this document was compared with the file for method, path, success status, request and response schema and parameters while this section was written.
- **Two endpoints beyond the plan's table:** `GET /intercompany-transactions/counterparty-accounts` (the lender's preparer needs the borrower's bank accounts without `bank.read` there) and `GET /settlement-bank-accounts` (the bank account choice of the AP and AR forms). Currency positions are not a separate endpoint: the items are part of `GET /fx-exposure`.
- **`bank_account_code` changed meaning in responses.** On payment batches and receipts it was the GL code (`1010`); it is now the bank account's code (`BA-UK-GBP-01`) and the GL code is `bank_gl_account_code`. The Day 3 request field `bank_account_code` (a GL code) is still accepted on `POST /payment-batches` and the id wins; a client that read the old response field must change.
- **Rejection reasons.** The request schema allows 3 to 500 characters; the revaluation, FX transaction and intercompany engines require 5 to 500 after trimming (422 `invalid_reason`).
- **The contract FX summary's figure names** are the keys of the frozen bar's `expected.figures` (for example `open_debtor_revalued_at_0_8725_minor`), so a rate appears in a field name; they are the contract's names, and the values are computed from the stored rates, not hard-coded.
- **A contract's `project_id` is optional in the schema but required in practice:** the engine and the table refuse a contract without a project (422 `unknown_project`).
- **No update or delete endpoints.** A rate, a revaluation, an FX transaction, an intercompany record and a contract link cannot be edited or deleted (insert-only or frozen by trigger); a revaluation is rejected and prepared again, an FX transaction or intercompany record is rejected and prepared again. There is no endpoint that changes a contract's status or milestones.
- **A revaluation is not reversed in the next period;** the next revaluation starts from the carrying amount that already includes the posted one. A posted revaluation is corrected only by a later revaluation.
- **Revaluation preview and prepare read the ledger as it is.** An item that cannot be classed (an entry in another currency on a bank GL account) is reported in `anomalies` and excluded.
- **The unbilled movement on a contract is not posted.** It is an economic exposure, shown on `GET /fx-exposure` and `GET /contracts/{id}/fx-summary` and carried by no journal line.
- **Liquidity forecast assumptions** (returned with the forecast): no probability weighting; AP open amounts are current, AR is as at the date; retention held is not receivable; payroll and tax flows are not forecast; unapproved documents are not included.
- **Cash position group total** is in GBP only when every needed exact-date rate exists; otherwise the pairs are listed in `missing_rates`.
- **Intercompany** accounts 1300 and 2300 carry no counterparty dimension on Day 5: each line's reference is `{IC number} {other company code}`.
- **Not built:** live market rates, hedge accounting and derivatives, forward contracts, revenue recognition and retention on contracts (Day 6), project budgets, costs and forecasts, and the other PART 13 resources of Days 6 to 10 (`/project-budgets`, `/employees`, `/payroll` and so on): calling them returns the 404 envelope.
- **No CSRF token** on the Day 5 writes either; the Day 1 to Day 3 position in section 7 stands.

## 19. Day 6 endpoints: project finance, retention and contracts

33 new endpoints under `/api/v1`, all requiring the session cookie: 6 for the portfolio and the project figures, 4 for budgets, 4 for the take-on, 4 for variations, 4 for forecasts, 5 for work in progress and 6 for retention (14 that only read and 19 that write). Day 6 also changes 7 existing operations (19.11): the project list, the three contract operations, the approval queue, and the debtor ageing and customer statement (retention held now falls by a release), and adds one guard to the customer-invoice engine. `POST /contracts` is in the plan's contract table as an extension of Day 5, not a new route.

**Nothing in this section is simulated: every figure is computed by the engines from the posted ledger, the purchase orders, the customer invoices and the approved records, and every state change is a database write inside one transaction.** Three statements apply to the whole section and to every screen that shows these figures (PART 8):

1. **Revenue recognition is illustrative.** Earned revenue is cost-to-cost percentage of completion (actual cost to date over the estimate at completion, capped at 100 %), not a full IFRS 15 implementation. No cost is excluded from progress (wasted cost and uninstalled materials are not modelled).
2. **The onerous-contract provision and the work-in-progress valuation are shown (and the valuation stored) for information only; no journal is posted for either.** Scenario F has no journal.
3. **Actual and committed cost are never mixed.** Committed cost is approved purchase-order value that is not in the ledger; "actual plus committed" is a labelled sum, never actual cost.

What is not built is listed in section 21.

### 19.1 Conventions shared by every Day 6 endpoint

**Order of checks.** The first failing check decides the response:

1. No valid session: 401 `not_authenticated`, before request validation.
2. Request validation by the schema (types, bounds, patterns, unknown fields refused on the request bodies): 422 with FastAPI's list body (section 2).
3. Company and record: a record or company the caller cannot access is 404 `not_found`, identical to one that does not exist; a permission not held *in that company* is 403 `forbidden`. The company of a project-finance record is its project's company.
4. Segregation of duties, before the permission check on a decision: the preparer of a budget, take-on, variation, forecast, valuation or retention release cannot approve or reject it (403 `segregation_of_duties`).
5. The engine: status (409 `invalid_status`), then the rules (the 409 and 422 codes under each endpoint).

**Per-company permissions.** As Days 2 to 5: a permission is held in company X if a valid role assignment grants it for company X, or through a group-scope assignment. The eight Day 6 permissions are in 19.2. Every figure and every list needs `projects.finance.read` (retention reads also accept `projects.retention.prepare` or `contracts.read`, so an AR officer sees retention through the permission they prepare releases with); every approval or rejection needs `projects.finance.approve`; each preparation needs its own `.prepare` permission.

**Transaction contract.** Every write runs in one transaction: success commits; any error rolls back everything, so a refused action leaves the data as it was. Approving a retention release creates and posts its invoice and journal inside the same transaction as the change to the release: a release is never `posted` without its invoice, and the invoice never posts without its release. A database IntegrityError that slips past the engine returns 409 `conflict` ("The change conflicts with existing data; reload and try again.").

**Statuses.** All records are inserted `pending_approval`.

| Record | Statuses | Moves |
|---|---|---|
| Budget, take-on, variation, forecast, work-in-progress valuation | `pending_approval`, `approved`, `rejected` | prepare creates `pending_approval`; approve freezes it as `approved`; reject ends it with a reason (a new record of the same kind may then be prepared where one live record per project or period is allowed). `approved` and `rejected` are final. |
| Retention release | `pending_approval`, `posted`, `rejected` | prepare creates `pending_approval`; approve creates and posts the release invoice and sets `posted`; reject ends it (the certificate type and invoice number are free again). `posted` and `rejected` are final. |

**Segregation of duties** (engine, API and database): the approver of any Day 6 record is never its preparer, and neither is the user who rejects it (CHECKs `approver_not_preparer` and `rejector_not_preparer`, listed in `DATABASE_DESIGN.md` 12.7). The approval queue and `allowed_actions` hide what the caller may not do; the endpoints re-check everything.

**`allowed_actions`.** Every Day 6 record carries `allowed_actions`, computed on the server for the caller from status, per-company permission and segregation of duties: `approve` and `reject` on a pending record for a caller who holds `projects.finance.approve` in the project's company and is not the preparer. The retention schedule carries `prepare_release` when the caller holds `projects.retention.prepare`, the contract is active, retention is held and fewer than two live releases exist. The UI shows only these.

**Money, signs, percentages and dates.** Amounts are integer `*_minor`, never floats, in the company's functional currency (every response says which in `currency_code`). Signed figures: variation changes, the contract position (earned less billed: positive a contract asset, "under-billed"; negative a contract liability, "over-billed"), margins and erosion and the over-budget figures; every response that shows a sign also shows the direction in words, never colour alone. Percentages are text with two decimals, `HALF_UP` from the unrounded values (`CONVENTIONS.md` section 3). A figure that cannot be computed (a zero denominator) is `null` with its reason in `reasons`, never 0. `as_at` is a date and defaults to the demonstration date.

**Lists.** Budgets, take-ons, forecasts, variations and work in progress take `limit` (1 to 200, default 50) and `offset`; the portfolio and the company retention schedule default `limit` to 200. The response of a record list is `{items, total}`; the figure endpoints are reports, not lists. Work in progress and the portfolio take `company_id` (required).

**Error envelope.** As section 2: `{"detail": {"code", "message", ...extra}}`. Extra keys sit beside `code` and `message`: `detail.period` and `detail.period_status` on `period_not_valued`; `detail.held_minor` on `no_retention_held`; `detail.held_now_minor` and `detail.held_before_minor` on `retention_stale`; `detail.contracts` on `retention_contract_ambiguous`; `detail.status` on `invalid_status`.

**Common errors.** Each endpoint lists its own; these are shared.

| Status | `code` | When |
|---|---|---|
| 401 | `not_authenticated` | no live session |
| 403 | `forbidden` | permission not held in the record's company |
| 404 | `not_found` | the record or company does not exist or is not accessible |
| 409 | `invalid_status` | the action needs `pending_approval` |
| 403 | `segregation_of_duties` | the preparer tries to approve or reject |
| 409 | `period_not_open` | the release invoice date is in a closed or future period |
| 422 | `invalid_reason` | a rejection reason shorter than 5 or longer than 500 characters |
| 422 | `journal_invalid` | the ledger engine refused the release invoice's journal; nothing was saved |
| 409 | `conflict` | a database constraint refused the change |
| 422 | list body | request-schema violation |

Engine codes that the request schema already makes unreachable (for example `invalid_lines`, `invalid_category`, `contingency_not_allowed`, `invalid_certificate_type`, `unknown_contract`) are not listed as expected responses.

### 19.2 Day 6 permission catalogue

Eight permissions added by `backend/app/demo_data/day6_access.py`, judged per company. `SYS_ADMIN`, `EMPLOYEE` and the AP officer hold none; `AUDITOR` holds `projects.finance.read` only and is read-only; the AR officer holds `projects.retention.prepare` and reads retention through it. `projects.read`, `contracts.read` and `contracts.manage` (Day 5; contract retention terms need `contracts.manage`) are unchanged.

| Permission | Meaning | Granted to roles |
|---|---|---|
| `projects.finance.read` | View project finance: the portfolio, figures, cost report, actual costs, commitments, billing, budgets, take-on, variations, forecasts, work in progress and retention. | `GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `PROJECT_MANAGER`, `AUDITOR` |
| `projects.budgets.prepare` | Prepare the original budget. | `FC`, `PROJECT_ACCOUNTANT` |
| `projects.take_on.prepare` | Prepare a project take-on. | `FC`, `PROJECT_ACCOUNTANT` |
| `projects.forecasts.prepare` | Prepare a cost-to-complete forecast. | `PROJECT_ACCOUNTANT`, `PROJECT_MANAGER` |
| `projects.variations.prepare` | Prepare a variation. | `PROJECT_ACCOUNTANT`, `PROJECT_MANAGER` |
| `projects.wip.prepare` | Prepare a work-in-progress valuation. | `PROJECT_ACCOUNTANT` |
| `projects.retention.prepare` | Prepare a retention release. | `PROJECT_ACCOUNTANT`, `AR_OFFICER` |
| `projects.finance.approve` | Approve or reject a budget, take-on, variation, forecast, valuation or retention release prepared by someone else. | `GROUP_FD`, `FD`, `FC`, `FM` |

In the demonstration data (MCUK) the bar journeys use: `hannah.doyle` (Project Accountant) to prepare the BTH budget, take-on, forecast and valuation, with `richard.ashworth` (Financial Controller) approving the budget, take-on and valuation and `james.holloway` (Financial Manager) approving the forecast and variations; `hannah.doyle` raises and `james.holloway` approves the BTH purchase orders; `rachel.stanton` (Project Manager) prepares a variation that stays pending and changes no scenario F figure; `emma.whitfield` (AR officer) prepares the TIU retention release and `james.holloway` approves it (as scenario C's C-J1), with receipts recorded by `emma.whitfield` and approved by `richard.ashworth` (as C-J2). These are the actors of the plan; the permissions above are what the code checks.

### 19.3 Day 6 schemas

Generated from the live OpenAPI components. The Day 6 request schemas refuse unknown fields (422). Bounds are those of the schema; the engine may be stricter (stated per endpoint). `RejectInput` is `app__schemas__fx__RejectInput` in the OpenAPI file, as on Day 5. Amounts are integer `*_minor` in the company's functional currency; percentages are text with two decimals. `UserRef`, `JournalLink` and `Page` shapes are as on Days 2 to 5.

**Request schemas (new)**

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `ProjectBudgetInput` | `lines` | array of BudgetLineInput, 1 to 6 items | yes |
| `ProjectBudgetInput` | `notes` | string (min length 0; max length 500) or null | no |
| `BudgetLineInput` | `amount_minor` | integer (min 0; max 10000000000000) | yes |
| `BudgetLineInput` | `category` | string (one of `materials`, `subcontract`, `labour`, `plant_and_preliminaries`, `other`, `contingency`) | yes |
| `ProjectTakeOnInput` | `billed_minor` | integer (min 0; max 10000000000000) | no |
| `ProjectTakeOnInput` | `costs` | array of TakeOnCostInput, 1 to 5 items | yes |
| `ProjectTakeOnInput` | `notes` | string (min length 0; max length 500) or null | no |
| `ProjectTakeOnInput` | `reference` | string (min length 1; max length 50) | yes |
| `ProjectTakeOnInput` | `take_on_date` | date | yes |
| `TakeOnCostInput` | `amount_minor` | integer (min 0; max 10000000000000) | yes |
| `TakeOnCostInput` | `category` | string (one of `materials`, `subcontract`, `labour`, `plant_and_preliminaries`, `other`) | yes |
| `ProjectVariationInput` | `cost_change_minor` | integer (min -10000000000000; max 10000000000000) | no |
| `ProjectVariationInput` | `description` | string (min length 1; max length 300) | yes |
| `ProjectVariationInput` | `effective_on` | date | yes |
| `ProjectVariationInput` | `revenue_change_minor` | integer (min -10000000000000; max 10000000000000) | no |
| `ProjectForecastInput` | `commentary` | string (max length 1000) or null | no |
| `ProjectForecastInput` | `forecast_date` | date | yes |
| `ProjectForecastInput` | `lines` | array of ForecastLineInput, 1 to 6 items | yes |
| `ForecastLineInput` | `category` | string (one of `materials`, `subcontract`, `labour`, `plant_and_preliminaries`, `other`, `contingency`) | yes |
| `ForecastLineInput` | `uncommitted_minor` | integer (min 0; max 10000000000000) | yes |
| `WipInput` | `period_id` | integer (min 1; max 2147483647) | yes |
| `RetentionReleaseInput` | `certificate_date` | date | yes |
| `RetentionReleaseInput` | `certificate_number` | string (min length 1; max length 50) | yes |
| `RetentionReleaseInput` | `certificate_type` | string (one of `practical_completion`, `making_good_defects`) | yes |
| `RetentionReleaseInput` | `release_invoice_number` | string (min length 1; max length 30) | yes |

**Request schemas changed by Day 6 (the full tables; the Day 6 fields are `billing_basis`, `retention_rate`, `retention_release_1_share`, `defects_period_months`, `expected_completion_on` and, on a milestone, `planned_on`; `milestones` is no longer required and may be empty when the billing basis is `applications`)**

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `ContractInput` | `billing_basis` | string (one of `milestones`, `applications`) or null | no |
| `ContractInput` | `company_id` | integer (min 1; max 2147483647) | yes |
| `ContractInput` | `contract_number` | string (min length 1; max length 20) | yes |
| `ContractInput` | `contract_value_minor` | integer (min 1; max 10000000000000) | yes |
| `ContractInput` | `currency_code` | string (pattern `^[A-Z]{3}$`) | yes |
| `ContractInput` | `customer_id` | integer (min 1; max 2147483647) | yes |
| `ContractInput` | `defects_period_months` | integer (min 0; max 60) or null | no |
| `ContractInput` | `expected_completion_on` | date or null | no |
| `ContractInput` | `milestones` | array of MilestoneInput, 0 to 50 items | no |
| `ContractInput` | `project_id` | integer (min 1; max 2147483647) or null | no |
| `ContractInput` | `retention_rate` | string (pattern `^[0-9]{1,3}(\.[0-9]{1,2})?$`; max length 6) or null | no |
| `ContractInput` | `retention_release_1_share` | string (pattern `^[0-9]{1,3}(\.[0-9]{1,2})?$`; max length 6) or null | no |
| `ContractInput` | `signed_on` | date | yes |
| `ContractInput` | `title` | string (min length 1; max length 200) | yes |
| `MilestoneInput` | `amount_minor` | integer (min 1; max 10000000000000) | yes |
| `MilestoneInput` | `code` | string (min length 1; max length 20) | yes |
| `MilestoneInput` | `description` | string (min length 1; max length 200) | yes |
| `MilestoneInput` | `planned_on` | date or null | no |
| `MilestoneInput` | `share_percent` | string (pattern `^[0-9]{1,3}(\.[0-9]{1,2})?$`; max length 6) | yes |

**Response schemas (new)**

| Schema | Field | Type | Required |
|---|---|---|---|
| `ActualCostLine` | `account_code` | string or null | yes |
| `ActualCostLine` | `amount_minor` | integer | yes |
| `ActualCostLine` | `category` | string (one of `materials`, `subcontract`, `labour`, `plant_and_preliminaries`, `other`) | yes |
| `ActualCostLine` | `counterparty_code` | string or null | yes |
| `ActualCostLine` | `description` | string | yes |
| `ActualCostLine` | `gl_date` | date | yes |
| `ActualCostLine` | `journal_id` | integer or null | yes |
| `ActualCostLine` | `journal_number` | string or null | yes |
| `ActualCostLine` | `line_number` | integer or null | yes |
| `ActualCostLine` | `reference` | string or null | yes |
| `ActualCostLine` | `source` | string (one of `take_on`, `ledger`) | yes |
| `ActualCostLine` | `take_on_id` | integer or null | yes |
| `ActualCosts` | `as_at` | date | yes |
| `ActualCosts` | `by_category` | object (string keys to integer) | yes |
| `ActualCosts` | `currency_code` | string | yes |
| `ActualCosts` | `ledger_minor` | integer | yes |
| `ActualCosts` | `lines` | array of ActualCostLine | yes |
| `ActualCosts` | `project_code` | string | yes |
| `ActualCosts` | `project_id` | integer | yes |
| `ActualCosts` | `take_on` | TakeOnLink or null | yes |
| `ActualCosts` | `take_on_minor` | integer | yes |
| `ActualCosts` | `total_minor` | integer | yes |
| `Billing` | `as_at` | date | yes |
| `Billing` | `billed_minor` | integer | yes |
| `Billing` | `currency_code` | string | yes |
| `Billing` | `invoiced_minor` | integer | yes |
| `Billing` | `ledger_revenue_minor` | integer | yes |
| `Billing` | `lines` | array of BillingLine | yes |
| `Billing` | `note` | string | yes |
| `Billing` | `project_id` | integer | yes |
| `Billing` | `revenue_lines` | array of RevenueLine | yes |
| `Billing` | `take_on_billed_minor` | integer | yes |
| `BillingLine` | `amount_minor` | integer | yes |
| `BillingLine` | `customer_code` | string or null | yes |
| `BillingLine` | `invoice_date` | date | yes |
| `BillingLine` | `invoice_id` | integer or null | yes |
| `BillingLine` | `invoice_number` | string or null | yes |
| `BillingLine` | `reference` | string or null | yes |
| `BillingLine` | `source` | string (one of `take_on`, `invoice`) | yes |
| `BillingLine` | `take_on_id` | integer or null | yes |
| `CategoryLine` | `amount_minor` | integer | yes |
| `CategoryLine` | `category` | string (one of `materials`, `subcontract`, `labour`, `plant_and_preliminaries`, `other`, `contingency`) | yes |
| `CommitmentLine` | `account_code` | string | yes |
| `CommitmentLine` | `category` | string (one of `materials`, `subcontract`, `labour`, `plant_and_preliminaries`, `other`) | yes |
| `CommitmentLine` | `currency_code` | string | yes |
| `CommitmentLine` | `description` | string | yes |
| `CommitmentLine` | `exchange_rate` | string or null | yes |
| `CommitmentLine` | `excluded` | boolean | yes |
| `CommitmentLine` | `flag` | string or null | yes |
| `CommitmentLine` | `invoiced_minor` | integer or null | yes |
| `CommitmentLine` | `invoiced_transaction_minor` | integer | yes |
| `CommitmentLine` | `line_id` | integer | yes |
| `CommitmentLine` | `line_number` | integer | yes |
| `CommitmentLine` | `open_minor` | integer or null | yes |
| `CommitmentLine` | `open_transaction_minor` | integer | yes |
| `CommitmentLine` | `order_date` | date | yes |
| `CommitmentLine` | `ordered_minor` | integer or null | yes |
| `CommitmentLine` | `ordered_transaction_minor` | integer | yes |
| `CommitmentLine` | `po_number` | string | yes |
| `CommitmentLine` | `purchase_order_id` | integer | yes |
| `CommitmentLine` | `received_minor` | integer or null | yes |
| `CommitmentLine` | `received_transaction_minor` | integer | yes |
| `CommitmentLine` | `supplier_code` | string | yes |
| `CommitmentLine` | `supplier_name` | string | yes |
| `Commitments` | `as_at` | date | yes |
| `Commitments` | `by_category` | object (string keys to integer) | yes |
| `Commitments` | `currency_code` | string | yes |
| `Commitments` | `excluded_count` | integer | yes |
| `Commitments` | `flags` | array of string | yes |
| `Commitments` | `invoiced_minor` | integer | yes |
| `Commitments` | `lines` | array of CommitmentLine | yes |
| `Commitments` | `ordered_minor` | integer | yes |
| `Commitments` | `project_code` | string | yes |
| `Commitments` | `project_id` | integer | yes |
| `Commitments` | `received_minor` | integer | yes |
| `Commitments` | `statement` | string | yes |
| `Commitments` | `total_minor` | integer | yes |
| `CompanyRetention` | `as_at` | date | yes |
| `CompanyRetention` | `company_id` | integer | yes |
| `CompanyRetention` | `currency_code` | string | yes |
| `CompanyRetention` | `due_after_one_year_minor` | integer | yes |
| `CompanyRetention` | `due_within_one_year_minor` | integer | yes |
| `CompanyRetention` | `held_minor` | integer | yes |
| `CompanyRetention` | `items` | array of RetentionSummaryRow | yes |
| `CompanyRetention` | `total` | integer | yes |
| `CostReport` | `as_at` | date | yes |
| `CostReport` | `project_id` | integer | yes |
| `CostReport` | `rows` | array of CostReportRow | yes |
| `CostReport` | `statement` | string | yes |
| `CostReport` | `totals` | CostReportTotals | yes |
| `CostReport` | `variations_row` | VariationsRow | yes |
| `CostReportRow` | `actual_minor` | integer | yes |
| `CostReportRow` | `category` | string (one of `materials`, `subcontract`, `labour`, `plant_and_preliminaries`, `other`, `contingency`) | yes |
| `CostReportRow` | `committed_minor` | integer | yes |
| `CostReportRow` | `current_budget_minor` | integer | yes |
| `CostReportRow` | `eac_minor` | integer | yes |
| `CostReportRow` | `label` | string | yes |
| `CostReportRow` | `original_budget_minor` | integer | yes |
| `CostReportRow` | `uncommitted_minor` | integer | yes |
| `CostReportRow` | `variance_minor` | integer | yes |
| `CostReportTotals` | `actual_minor` | integer | yes |
| `CostReportTotals` | `committed_minor` | integer | yes |
| `CostReportTotals` | `current_budget_minor` | integer | yes |
| `CostReportTotals` | `eac_minor` | integer | yes |
| `CostReportTotals` | `original_budget_minor` | integer | yes |
| `CostReportTotals` | `uncommitted_minor` | integer | yes |
| `CostReportTotals` | `variance_minor` | integer | yes |
| `CustomerRef` | `code` | string | yes |
| `CustomerRef` | `id` | integer | yes |
| `CustomerRef` | `name` | string | yes |
| `ForecastLine` | `category` | string (one of `materials`, `subcontract`, `labour`, `plant_and_preliminaries`, `other`, `contingency`) | yes |
| `ForecastLine` | `uncommitted_minor` | integer | yes |
| `ForecastSnapshot` | `actual_minor` | integer | yes |
| `ForecastSnapshot` | `committed_minor` | integer | yes |
| `ForecastSnapshot` | `eac_minor` | integer | yes |
| `ForecastSnapshot` | `revised_margin_minor` | integer | yes |
| `ForecastSnapshot` | `uncommitted_minor` | integer | yes |
| `LinkedReleaseInvoice` | `id` | integer | yes |
| `LinkedReleaseInvoice` | `invoice_number` | string | yes |
| `Page_ProjectBudget_` | `items` | array of ProjectBudget | yes |
| `Page_ProjectBudget_` | `total` | integer | yes |
| `Page_ProjectForecast_` | `items` | array of ProjectForecast | yes |
| `Page_ProjectForecast_` | `total` | integer | yes |
| `Page_ProjectTakeOn_` | `items` | array of ProjectTakeOn | yes |
| `Page_ProjectTakeOn_` | `total` | integer | yes |
| `Page_WipValuation_` | `items` | array of WipValuation | yes |
| `Page_WipValuation_` | `total` | integer | yes |
| `Portfolio` | `as_at` | date | yes |
| `Portfolio` | `company_id` | integer | yes |
| `Portfolio` | `currency_code` | string or null | yes |
| `Portfolio` | `items` | array of PortfolioRow | yes |
| `Portfolio` | `total` | integer | yes |
| `PortfolioRow` | `actual_cost_to_date_minor` | integer | yes |
| `PortfolioRow` | `contract_value_minor` | integer | yes |
| `PortfolioRow` | `current_budget_minor` | integer | yes |
| `PortfolioRow` | `open_commitments_minor` | integer | yes |
| `PortfolioRow` | `original_budget_minor` | integer | yes |
| `PortfolioRow` | `overrun_flag` | boolean | yes |
| `PortfolioRow` | `project_code` | string | yes |
| `PortfolioRow` | `project_id` | integer | yes |
| `PortfolioRow` | `project_name` | string | yes |
| `PortfolioRow` | `revised_estimated_total_cost_eac_minor` | integer | yes |
| `PortfolioRow` | `revised_forecast_margin_minor` | integer | yes |
| `PortfolioRow` | `revised_margin_pct` | string or null | yes |
| `PortfolioRow` | `status` | string (one of `active`, `completed`, `on_hold`) | yes |
| `ProjectBudget` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `ProjectBudget` | `approved_at` | date-time or null | yes |
| `ProjectBudget` | `approved_by` | UserRef or null | yes |
| `ProjectBudget` | `budget_type` | string (`original`) | yes |
| `ProjectBudget` | `company_id` | integer | yes |
| `ProjectBudget` | `id` | integer | yes |
| `ProjectBudget` | `lines` | array of CategoryLine | yes |
| `ProjectBudget` | `notes` | string or null | yes |
| `ProjectBudget` | `prepared_at` | date-time | yes |
| `ProjectBudget` | `prepared_by` | UserRef | yes |
| `ProjectBudget` | `project_id` | integer | yes |
| `ProjectBudget` | `rejected_at` | date-time or null | yes |
| `ProjectBudget` | `rejected_by` | UserRef or null | yes |
| `ProjectBudget` | `rejection_reason` | string or null | yes |
| `ProjectBudget` | `status` | string (one of `pending_approval`, `approved`, `rejected`) | yes |
| `ProjectBudget` | `total_minor` | integer | yes |
| `ProjectClient` | `code` | string | yes |
| `ProjectClient` | `id` | integer | yes |
| `ProjectClient` | `name` | string | yes |
| `ProjectContractValue` | `contract_id` | integer | yes |
| `ProjectContractValue` | `contract_number` | string | yes |
| `ProjectContractValue` | `contract_value_minor` | integer | yes |
| `ProjectContractValue` | `currency_code` | string | yes |
| `ProjectContractValue` | `functional_value_minor` | integer | yes |
| `ProjectContractValue` | `signed_on` | date | yes |
| `ProjectFigures` | `actual_cost_to_date_minor` | integer | yes |
| `ProjectFigures` | `actual_plus_committed_minor` | integer | yes |
| `ProjectFigures` | `actual_plus_committed_over_current_budget_minor` | integer or null | no |
| `ProjectFigures` | `actual_plus_committed_over_original_budget_minor` | integer | yes |
| `ProjectFigures` | `billed_to_date_minor` | integer | yes |
| `ProjectFigures` | `contract_asset_under_billed_minor` | integer or null | yes |
| `ProjectFigures` | `contract_value_minor` | integer | yes |
| `ProjectFigures` | `cost_to_complete_etc_minor` | integer | yes |
| `ProjectFigures` | `current_budget_minor` | integer or null | no |
| `ProjectFigures` | `earned_margin_to_date_minor` | integer or null | yes |
| `ProjectFigures` | `earned_revenue_to_date_minor` | integer or null | yes |
| `ProjectFigures` | `forecast_overrun_pct_of_budget_pct` | string or null | yes |
| `ProjectFigures` | `forecast_overrun_vs_budget_minor` | integer | yes |
| `ProjectFigures` | `margin_erosion_minor` | integer | yes |
| `ProjectFigures` | `margin_erosion_pp` | string or null | yes |
| `ProjectFigures` | `onerous_contract_provision_minor` | integer | yes |
| `ProjectFigures` | `open_commitments_minor` | integer | yes |
| `ProjectFigures` | `original_budget_minor` | integer | yes |
| `ProjectFigures` | `original_margin_minor` | integer | yes |
| `ProjectFigures` | `original_margin_pct` | string or null | yes |
| `ProjectFigures` | `overrun_flag` | boolean | yes |
| `ProjectFigures` | `percent_complete_cost_to_cost_pct` | string or null | yes |
| `ProjectFigures` | `revised_estimated_total_cost_eac_minor` | integer | yes |
| `ProjectFigures` | `revised_forecast_margin_minor` | integer | yes |
| `ProjectFigures` | `revised_margin_pct` | string or null | yes |
| `ProjectFigures` | `uncommitted_estimate_to_complete_minor` | integer | yes |
| `ProjectFinance` | `actual_cost_breakdown` | object (string keys to integer) | yes |
| `ProjectFinance` | `actual_ledger_minor` | integer | yes |
| `ProjectFinance` | `actual_take_on_minor` | integer | yes |
| `ProjectFinance` | `as_at` | date | yes |
| `ProjectFinance` | `billed_invoiced_minor` | integer | yes |
| `ProjectFinance` | `billed_take_on_minor` | integer | yes |
| `ProjectFinance` | `commitments_excluded_count` | integer | yes |
| `ProjectFinance` | `company_id` | integer | yes |
| `ProjectFinance` | `contract_position` | string (one of `contract_asset`, `contract_liability`, `balanced`) or null | yes |
| `ProjectFinance` | `contract_value_revised_minor` | integer | yes |
| `ProjectFinance` | `contracts` | array of ProjectContractValue | yes |
| `ProjectFinance` | `currency_code` | string | yes |
| `ProjectFinance` | `current_budget_minor` | integer | yes |
| `ProjectFinance` | `eac_by_category` | object (string keys to integer) | yes |
| `ProjectFinance` | `figures` | ProjectFigures | yes |
| `ProjectFinance` | `flags` | array of string | yes |
| `ProjectFinance` | `forecast_date` | date or null | yes |
| `ProjectFinance` | `forecast_id` | integer or null | yes |
| `ProjectFinance` | `ledger_revenue_minor` | integer | yes |
| `ProjectFinance` | `open_commitments_breakdown` | object (string keys to integer) | yes |
| `ProjectFinance` | `project_code` | string | yes |
| `ProjectFinance` | `project_id` | integer | yes |
| `ProjectFinance` | `project_name` | string | yes |
| `ProjectFinance` | `reasons` | object (string keys to string) | yes |
| `ProjectFinance` | `statements` | ProjectStatements | yes |
| `ProjectFinance` | `uncommitted_breakdown` | object (string keys to integer) | yes |
| `ProjectFinance` | `variation_cost_change_minor` | integer | yes |
| `ProjectFinance` | `variation_revenue_change_minor` | integer | yes |
| `ProjectForecast` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `ProjectForecast` | `approved_at` | date-time or null | yes |
| `ProjectForecast` | `approved_by` | UserRef or null | yes |
| `ProjectForecast` | `commentary` | string or null | yes |
| `ProjectForecast` | `company_id` | integer | yes |
| `ProjectForecast` | `forecast_date` | date | yes |
| `ProjectForecast` | `id` | integer | yes |
| `ProjectForecast` | `lines` | array of ForecastLine | yes |
| `ProjectForecast` | `prepared_at` | date-time | yes |
| `ProjectForecast` | `prepared_by` | UserRef | yes |
| `ProjectForecast` | `project_id` | integer | yes |
| `ProjectForecast` | `rejected_at` | date-time or null | yes |
| `ProjectForecast` | `rejected_by` | UserRef or null | yes |
| `ProjectForecast` | `rejection_reason` | string or null | yes |
| `ProjectForecast` | `snapshot` | ForecastSnapshot or null | yes |
| `ProjectForecast` | `status` | string (one of `pending_approval`, `approved`, `rejected`) | yes |
| `ProjectForecast` | `total_uncommitted_minor` | integer | yes |
| `ProjectStatements` | `actual_vs_committed` | string | yes |
| `ProjectStatements` | `committed` | string | yes |
| `ProjectStatements` | `not_posted` | string | yes |
| `ProjectStatements` | `revenue_method` | string | yes |
| `ProjectTakeOn` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `ProjectTakeOn` | `approved_at` | date-time or null | yes |
| `ProjectTakeOn` | `approved_by` | UserRef or null | yes |
| `ProjectTakeOn` | `billed_minor` | integer | yes |
| `ProjectTakeOn` | `company_id` | integer | yes |
| `ProjectTakeOn` | `costs` | array of TakeOnCost | yes |
| `ProjectTakeOn` | `id` | integer | yes |
| `ProjectTakeOn` | `label` | string | yes |
| `ProjectTakeOn` | `notes` | string or null | yes |
| `ProjectTakeOn` | `prepared_at` | date-time | yes |
| `ProjectTakeOn` | `prepared_by` | UserRef | yes |
| `ProjectTakeOn` | `project_id` | integer | yes |
| `ProjectTakeOn` | `reference` | string | yes |
| `ProjectTakeOn` | `rejected_at` | date-time or null | yes |
| `ProjectTakeOn` | `rejected_by` | UserRef or null | yes |
| `ProjectTakeOn` | `rejection_reason` | string or null | yes |
| `ProjectTakeOn` | `status` | string (one of `pending_approval`, `approved`, `rejected`) | yes |
| `ProjectTakeOn` | `take_on_date` | date | yes |
| `ProjectTakeOn` | `total_cost_minor` | integer | yes |
| `ProjectVariation` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `ProjectVariation` | `approved_at` | date-time or null | yes |
| `ProjectVariation` | `approved_by` | UserRef or null | yes |
| `ProjectVariation` | `company_id` | integer | yes |
| `ProjectVariation` | `contract_id` | integer or null | yes |
| `ProjectVariation` | `cost_change_minor` | integer | yes |
| `ProjectVariation` | `description` | string | yes |
| `ProjectVariation` | `effect` | string | yes |
| `ProjectVariation` | `effective_on` | date | yes |
| `ProjectVariation` | `id` | integer | yes |
| `ProjectVariation` | `prepared_at` | date-time | yes |
| `ProjectVariation` | `prepared_by` | UserRef | yes |
| `ProjectVariation` | `project_id` | integer | yes |
| `ProjectVariation` | `rejected_at` | date-time or null | yes |
| `ProjectVariation` | `rejected_by` | UserRef or null | yes |
| `ProjectVariation` | `rejection_reason` | string or null | yes |
| `ProjectVariation` | `revenue_change_minor` | integer | yes |
| `ProjectVariation` | `status` | string (one of `pending_approval`, `approved`, `rejected`) | yes |
| `ProjectVariation` | `variation_number` | string | yes |
| `ProjectVariations` | `approved_cost_change_minor` | integer | yes |
| `ProjectVariations` | `approved_revenue_change_minor` | integer | yes |
| `ProjectVariations` | `as_at` | date | yes |
| `ProjectVariations` | `currency_code` | string | yes |
| `ProjectVariations` | `impact` | VariationImpact | yes |
| `ProjectVariations` | `items` | array of ProjectVariation | yes |
| `ProjectVariations` | `note` | string | yes |
| `ProjectVariations` | `pending_cost_change_minor` | integer | yes |
| `ProjectVariations` | `pending_label` | string | yes |
| `ProjectVariations` | `pending_revenue_change_minor` | integer | yes |
| `ProjectVariations` | `project_id` | integer | yes |
| `ProjectVariations` | `total` | integer | yes |
| `ReleaseInvoiceRef` | `id` | integer | yes |
| `ReleaseInvoiceRef` | `invoice_number` | string | yes |
| `ReleaseInvoiceRef` | `status` | string | yes |
| `RetentionHeldEntry` | `amount_minor` | integer | yes |
| `RetentionHeldEntry` | `gl_date` | date | yes |
| `RetentionHeldEntry` | `journal` | JournalLink | yes |
| `RetentionHeldEntry` | `journal_source` | string or null | no |
| `RetentionHeldEntry` | `line_number` | integer or null | no |
| `RetentionHeldEntry` | `reference` | string or null | yes |
| `RetentionReceipt` | `amount_minor` | integer | yes |
| `RetentionReceipt` | `id` | integer | yes |
| `RetentionReceipt` | `journal` | JournalLink or null | yes |
| `RetentionReceipt` | `receipt_number` | string | yes |
| `RetentionReceipt` | `status` | string | yes |
| `RetentionRelease` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `RetentionRelease` | `approved_at` | date-time or null | yes |
| `RetentionRelease` | `approved_by` | UserRef or null | yes |
| `RetentionRelease` | `certificate_date` | date | yes |
| `RetentionRelease` | `certificate_number` | string | yes |
| `RetentionRelease` | `certificate_type` | string (one of `practical_completion`, `making_good_defects`) | yes |
| `RetentionRelease` | `company_id` | integer | yes |
| `RetentionRelease` | `contract_id` | integer | yes |
| `RetentionRelease` | `contract_number` | string | yes |
| `RetentionRelease` | `currency_code` | string | yes |
| `RetentionRelease` | `customer` | CustomerRef | yes |
| `RetentionRelease` | `customer_invoice` | ReleaseInvoiceRef or null | yes |
| `RetentionRelease` | `held_after_minor` | integer | yes |
| `RetentionRelease` | `held_before_minor` | integer | yes |
| `RetentionRelease` | `id` | integer | yes |
| `RetentionRelease` | `journal` | JournalLink or null | yes |
| `RetentionRelease` | `prepared_at` | date-time | yes |
| `RetentionRelease` | `prepared_by` | UserRef | yes |
| `RetentionRelease` | `project_code` | string | yes |
| `RetentionRelease` | `project_id` | integer | yes |
| `RetentionRelease` | `receipt_status` | string (one of `not_received`, `part_received`, `received`) | yes |
| `RetentionRelease` | `receipts` | array of RetentionReceipt | yes |
| `RetentionRelease` | `rejected_at` | date-time or null | yes |
| `RetentionRelease` | `rejected_by` | UserRef or null | yes |
| `RetentionRelease` | `rejection_reason` | string or null | yes |
| `RetentionRelease` | `release_invoice_number` | string | yes |
| `RetentionRelease` | `release_minor` | integer | yes |
| `RetentionRelease` | `status` | string (one of `pending_approval`, `posted`, `rejected`) | yes |
| `RetentionReleaseRow` | `certificate_date` | date | yes |
| `RetentionReleaseRow` | `certificate_number` | string | yes |
| `RetentionReleaseRow` | `certificate_type` | string (one of `practical_completion`, `making_good_defects`) | yes |
| `RetentionReleaseRow` | `customer_invoice` | LinkedReleaseInvoice or null | yes |
| `RetentionReleaseRow` | `id` | integer | yes |
| `RetentionReleaseRow` | `journal` | JournalLink or null | yes |
| `RetentionReleaseRow` | `receipt_status` | string (one of `not_received`, `part_received`, `received`) | yes |
| `RetentionReleaseRow` | `release_invoice_number` | string | yes |
| `RetentionReleaseRow` | `release_minor` | integer | yes |
| `RetentionReleaseRow` | `status` | string (one of `pending_approval`, `posted`, `rejected`) | yes |
| `RetentionSchedule` | `allowed_actions` | array of string (`prepare_release`) | yes |
| `RetentionSchedule` | `as_at` | date | yes |
| `RetentionSchedule` | `company_id` | integer | yes |
| `RetentionSchedule` | `contract_id` | integer | yes |
| `RetentionSchedule` | `contract_number` | string | yes |
| `RetentionSchedule` | `currency_code` | string | yes |
| `RetentionSchedule` | `customer` | CustomerRef | yes |
| `RetentionSchedule` | `defects_period_months` | integer | yes |
| `RetentionSchedule` | `due_after_one_year_cutoff` | date | yes |
| `RetentionSchedule` | `due_after_one_year_minor` | integer | yes |
| `RetentionSchedule` | `due_within_one_year_minor` | integer | yes |
| `RetentionSchedule` | `expected_completion_on` | date or null | yes |
| `RetentionSchedule` | `held_entries` | array of RetentionHeldEntry | yes |
| `RetentionSchedule` | `held_minor` | integer | yes |
| `RetentionSchedule` | `project_code` | string | yes |
| `RetentionSchedule` | `project_id` | integer | yes |
| `RetentionSchedule` | `release_1_share` | string | yes |
| `RetentionSchedule` | `releases` | array of RetentionReleaseRow | yes |
| `RetentionSchedule` | `retention_rate` | string | yes |
| `RetentionSchedule` | `tranches` | array of RetentionTranche | yes |
| `RetentionSummaryRow` | `ambiguity_reason` | string or null | no |
| `RetentionSummaryRow` | `ambiguous` | boolean | no |
| `RetentionSummaryRow` | `contract_id` | integer | yes |
| `RetentionSummaryRow` | `contract_number` | string | yes |
| `RetentionSummaryRow` | `currency_code` | string | yes |
| `RetentionSummaryRow` | `customer` | CustomerRef | yes |
| `RetentionSummaryRow` | `due_after_one_year_minor` | integer | yes |
| `RetentionSummaryRow` | `held_minor` | integer | yes |
| `RetentionSummaryRow` | `next_expected_date` | date or null | yes |
| `RetentionSummaryRow` | `project_code` | string | yes |
| `RetentionSummaryRow` | `project_id` | integer | yes |
| `RetentionTranche` | `amount_minor` | integer | yes |
| `RetentionTranche` | `certificate_type` | string (one of `practical_completion`, `making_good_defects`) | yes |
| `RetentionTranche` | `due_after_one_year` | boolean | no |
| `RetentionTranche` | `expected_date` | date or null | yes |
| `RetentionTranche` | `expected_date_note` | string or null | no |
| `RetentionTranche` | `release_id` | integer or null | yes |
| `RetentionTranche` | `status` | string (one of `expected`, `released`) | yes |
| `RetentionTranche` | `tranche` | integer (one of `1`, `2`) | yes |
| `RevenueLine` | `account_code` | string | yes |
| `RevenueLine` | `account_name` | string | yes |
| `RevenueLine` | `amount_minor` | integer | yes |
| `RevenueLine` | `customer_code` | string or null | yes |
| `RevenueLine` | `description` | string or null | yes |
| `RevenueLine` | `gl_date` | date | yes |
| `RevenueLine` | `journal_id` | integer | yes |
| `RevenueLine` | `journal_number` | string or null | yes |
| `RevenueLine` | `line_number` | integer | yes |
| `TakeOnCost` | `amount_minor` | integer | yes |
| `TakeOnCost` | `category` | string (one of `materials`, `subcontract`, `labour`, `plant_and_preliminaries`, `other`) | yes |
| `TakeOnLink` | `label` | string | yes |
| `TakeOnLink` | `reference` | string | yes |
| `TakeOnLink` | `take_on_id` | integer | yes |
| `VariationImpact` | `budget_change_minor` | integer | yes |
| `VariationImpact` | `contract_value_change_minor` | integer | yes |
| `VariationImpact` | `forecast_margin_change_minor` | integer | yes |
| `VariationsRow` | `current_budget_minor` | integer | yes |
| `VariationsRow` | `label` | string | yes |
| `WipValuation` | `actual_minor` | integer | yes |
| `WipValuation` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `WipValuation` | `approved_at` | date-time or null | yes |
| `WipValuation` | `approved_by` | UserRef or null | yes |
| `WipValuation` | `billed_minor` | integer | yes |
| `WipValuation` | `company_id` | integer | yes |
| `WipValuation` | `contract_position_minor` | integer | yes |
| `WipValuation` | `contract_value_minor` | integer | yes |
| `WipValuation` | `currency_code` | string | yes |
| `WipValuation` | `eac_minor` | integer | yes |
| `WipValuation` | `earned_revenue_minor` | integer | yes |
| `WipValuation` | `id` | integer | yes |
| `WipValuation` | `journal_id` | integer or null | yes |
| `WipValuation` | `onerous_provision_minor` | integer | yes |
| `WipValuation` | `percent_complete` | string or null | yes |
| `WipValuation` | `period_id` | integer | yes |
| `WipValuation` | `period_name` | string | yes |
| `WipValuation` | `prepared_at` | date-time | yes |
| `WipValuation` | `prepared_by` | UserRef | yes |
| `WipValuation` | `project_code` | string | yes |
| `WipValuation` | `project_id` | integer | yes |
| `WipValuation` | `project_name` | string | yes |
| `WipValuation` | `rejected_at` | date-time or null | yes |
| `WipValuation` | `rejected_by` | UserRef or null | yes |
| `WipValuation` | `rejection_reason` | string or null | yes |
| `WipValuation` | `statement` | string | yes |
| `WipValuation` | `status` | string (one of `pending_approval`, `approved`, `rejected`) | yes |
| `WipValuation` | `valuation_date` | date | yes |

**Fields added to existing response schemas** (see 19.11)

| Schema | New field | Type | Required |
|---|---|---|---|
| `Contract` | `billing_basis` | string (one of `milestones`, `applications`) | yes |
| `Contract` | `defects_period_months` | integer | yes |
| `Contract` | `expected_completion_on` | date or null | yes |
| `Contract` | `retention_rate` | string | yes |
| `Contract` | `retention_release_1_share` | string | yes |
| `ContractSummary` | `billing_basis` | string (one of `milestones`, `applications`) | yes |
| `ContractSummary` | `defects_period_months` | integer | yes |
| `ContractSummary` | `expected_completion_on` | date or null | yes |
| `ContractSummary` | `retention_rate` | string | yes |
| `ContractSummary` | `retention_release_1_share` | string | yes |
| `ContractMilestone` | `planned_on` | date or null | yes |
| `ProjectRef` | `client` | ProjectClient or null | no |
| `ProjectRef` | `description` | string or null | no |
| `ProjectRef` | `planned_completion_on` | date or null | no |
| `ProjectRef` | `project_manager` | UserRef or null | no |
| `ProjectRef` | `start_on` | date or null | no |
| `ApprovalItem` | `project_id` | integer or null | no |

`ApprovalItem.type` also gains `project_budget`, `project_take_on`, `project_variation`, `project_forecast`, `work_in_progress` and `retention_release`.

### 19.4 Portfolio and project figures

Six read-only endpoints. Every figure is computed on read by the project-finance engines from the ledger, the purchase orders, the customer invoices and the approved records below; nothing is cached. The reporting currency of every figure is the **company's functional currency** (stated on each response as `currency_code`). Revenue figures are **illustrative cost-to-cost percentage of completion, not a full IFRS 15 implementation**, and the onerous-contract provision and work in progress are shown for information only: **no journal is posted for them**. Committed cost is never actual cost.

#### GET /api/v1/project-finance

- **Method:** GET. Success status: 200.
- **Purpose:** The project-finance portfolio of one company at an as-at date: one row per project of the company (ordered by project code) with its status, contract value (the revised value, after approved variations), original and current budget, actual cost, open commitments, estimate at completion (EAC), revised forecast margin and its percentage, and the overrun flag, in the company's functional currency. The same engines as the project page compute every row.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `as_at`: date or null; `limit`: integer (min 1; max 200) (default 200); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `Portfolio`.
- **Validation:** `company_id` required; `as_at` is optional and defaults to the demonstration date; it is a date, and every figure is as at that date (items dated later are not counted). `limit` 1 to 200 (default 200) and `offset` from 0 slice the full list; `total` is the number of projects of the company. A project with no approved budget or contract shows 0 for those figures and a null percentage (never 0).
- **Permissions:** `projects.finance.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `projects`, `project_budgets`, `project_budget_lines`, `project_variations`, `project_forecasts`, `project_forecast_lines`, `project_take_ons`, `project_costs`, `project_revenue`, `contracts`, `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `supplier_invoices`, `supplier_invoice_lines`, `customer_invoices`, `customer_invoice_lines`, `exchange_rates`, `companies`. Nothing is written.
- **Audit effects:** None.

#### GET /api/v1/projects/{project_id}/finance

- **Method:** GET. Success status: 200.
- **Purpose:** The project-profitability figures of one project at an as-at date: the 24 figures of the frozen scenario F (contract value, original budget, original margin and percentage, actual cost to date, open commitments, actual plus committed, over original budget, the overrun flag, the uncommitted estimate, EAC, cost to complete (ETC), forecast overrun and its percentage of budget, revised margin and percentage, margin erosion and percentage points, the onerous-contract provision, cost-to-cost percentage complete, earned revenue, earned margin, billed to date and the contract position), plus the current budget and actual plus committed over the current budget, the breakdowns by cost category (actual, commitments, uncommitted, EAC), the part of actual cost that comes from the take-on and the part from the ledger, the contracts counted, the forecast used, flags (for example no approved budget, no active contract, no approved forecast, a commitment excluded for want of a rate), a reason for every figure that is null, and the statements the screens must show (illustrative cost-to-cost revenue recognition; the onerous provision and WIP are not posted; actual and committed are never mixed).
- **Request schema:** Path: `project_id` (integer (min 1; max 2147483647)). Query: `as_at`: date or null.
- **Response schema:** 200 `ProjectFinance`.
- **Validation:** Path id only; `as_at` is optional and defaults to the demonstration date; it is a date, and every figure is as at that date (items dated later are not counted). Percentages are text with two decimals, `HALF_UP` from exact fractions. EAC = actual + committed + uncommitted; earned revenue = `HALF_UP(revised contract value x actual / EAC)`, percentage complete capped at 100; a division by zero gives a null figure with its reason in `reasons`, never 0. The figure names are the keys of the bar's `expected.figures` (for example `revised_estimated_total_cost_eac_minor`).
- **Permissions:** `projects.finance.read` in the project's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `projects`, `project_budgets`, `project_budget_lines`, `project_variations`, `project_forecasts`, `project_forecast_lines`, `project_take_ons`, `project_costs`, `project_revenue`, `contracts`, `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `supplier_invoices`, `supplier_invoice_lines`, `customer_invoices`, `customer_invoice_lines`, `exchange_rates`, `companies`. Nothing is written; no journal is created for any figure.
- **Audit effects:** None.

#### GET /api/v1/projects/{project_id}/cost-report

- **Method:** GET. Success status: 200.
- **Purpose:** The cost report of one project: per cost category (materials, subcontract, labour, plant and preliminaries, other, contingency) the original budget, current budget, actual cost, committed cost, uncommitted estimate, EAC and variance (EAC less the budget; positive is over budget), then a row for the cost change of approved variations (which is not split by category, so the category rows carry the original budget) and a totals row whose current budget includes it. Actual and committed are separate columns and are never added into one another except in EAC, which is labelled.
- **Request schema:** Path: `project_id` (integer (min 1; max 2147483647)). Query: `as_at`: date or null.
- **Response schema:** 200 `CostReport`.
- **Validation:** Path id only; `as_at` is optional and defaults to the demonstration date; it is a date, and every figure is as at that date (items dated later are not counted). Contingency has a budget and a forecast but no actual or committed cost.
- **Permissions:** `projects.finance.read` in the project's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `projects`, `project_budgets`, `project_budget_lines`, `project_variations`, `project_forecasts`, `project_forecast_lines`, `project_take_ons`, `project_costs`, `project_revenue`, `contracts`, `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`, `supplier_invoices`, `supplier_invoice_lines`, `customer_invoices`, `customer_invoice_lines`, `exchange_rates`, `companies`. Nothing is written.
- **Audit effects:** None.

#### GET /api/v1/projects/{project_id}/actual-costs

- **Method:** GET. Success status: 200.
- **Purpose:** The actual cost to date of one project with every line traceable: the approved take-on's brought-forward cost lines (each naming its take-on and labelled "Brought forward at go-live (30 Sep 2026) - not posted to this ledger", the server's `LABEL` in `engines/projects/take_on.py`, which the UI renders as it receives it) and the posted ledger entries that carry the project on an account of type `cost_of_sales` or `expense` (each with its journal id and number, line number, account, GL date, counterparty and reference; a reversal nets the original; accounts of type `finance` are never project cost). Each line has its cost category; the totals are by category, from the take-on and from the ledger.
- **Request schema:** Path: `project_id` (integer (min 1; max 2147483647)). Query: `as_at`: date or null; `category`: string (one of `materials`, `subcontract`, `labour`, `plant_and_preliminaries`, `other`) or null.
- **Response schema:** 200 `ActualCosts`.
- **Validation:** Path id only; `as_at` is optional and defaults to the demonstration date; it is a date, and every figure is as at that date (items dated later are not counted). `category` (one of `materials`, `subcontract`, `labour`, `plant_and_preliminaries`, `other`; `contingency` is a budget category only, 422) filters the lines; the totals stay whole. Take-on lines come first, then ledger lines by GL date, journal number and line.
- **Permissions:** `projects.finance.read` in the project's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `projects`, `project_take_ons`, `project_costs`, `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `companies`.
- **Audit effects:** None.

#### GET /api/v1/projects/{project_id}/commitments

- **Method:** GET. Success status: 200.
- **Purpose:** The open commitments of one project: for every **approved** purchase order (order date on or before the as-at date) line that carries the project, the ordered, received and invoiced values and the open committed value (the line amount less approved supplier-invoice lines matched to it and dated on or before the as-at date, never below 0), its cost category (account 5200 is subcontract), the supplier and a link key to the purchase order and line. A foreign-currency order is converted at the as-at exchange rate (exact date); a missing rate lists the line with the flag "no rate for {pair} on {date}", leaves it out of every total and counts it in `excluded_count`. Committed cost is not in the ledger and is never actual cost (the statement is returned).
- **Request schema:** Path: `project_id` (integer (min 1; max 2147483647)). Query: `as_at`: date or null.
- **Response schema:** 200 `Commitments`.
- **Validation:** Path id only; `as_at` is optional and defaults to the demonstration date; it is a date, and every figure is as at that date (items dated later are not counted). Unapproved, cancelled and closed orders are not commitments.
- **Permissions:** `projects.finance.read` in the project's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `projects`, `purchase_orders`, `purchase_order_lines`, `suppliers`, `chart_of_accounts`, `goods_receipts`, `goods_receipt_lines`, `supplier_invoices`, `supplier_invoice_lines`, `exchange_rates`, `companies`. Nothing is written (approving a purchase order posts nothing).
- **Audit effects:** None.

#### GET /api/v1/projects/{project_id}/billing

- **Method:** GET. Success status: 200.
- **Purpose:** Billed to date and contract value of one project: the approved take-on's billed amount plus the functional gross of approved **standard** customer invoice lines that carry the project (GL date on or before the as-at date), each line linked to its invoice or to the take-on, with the contracts counted and the ledger revenue (posted income entries with the project) shown **separately**, together with those income ledger lines as `revenue_lines` (journal, GL date, line, account, signed amount; they sum to `ledger_revenue_minor`). A `retention_release` invoice is a reclassification, not billing, and is not counted.
- **Request schema:** Path: `project_id` (integer (min 1; max 2147483647)). Query: `as_at`: date or null.
- **Response schema:** 200 `Billing`.
- **Validation:** Path id only; `as_at` is optional and defaults to the demonstration date; it is a date, and every figure is as at that date (items dated later are not counted). The note on the response states what counts as billing.
- **Permissions:** `projects.finance.read` in the project's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `projects`, `project_take_ons`, `project_revenue`, `customer_invoices`, `customer_invoice_lines`, `customers`, `ledger_entries`, `chart_of_accounts`, `contracts`, `companies`.
- **Audit effects:** None.

### 19.5 Budgets

Prepared by one user, approved by another. The original budget is the baseline of every overrun figure.

#### GET /api/v1/projects/{project_id}/budgets

- **Method:** GET. Success status: 200.
- **Purpose:** The budgets of one project, newest first: status, total, the lines by cost category, notes, who prepared, approved or rejected each and when, and the caller's `allowed_actions` (`approve`, `reject`). Only the `original` budget exists on Day 6; the current budget (original plus approved variations' cost change) is a figure of `GET /projects/{project_id}/cost-report`, not a stored budget.
- **Request schema:** Path: `project_id` (integer (min 1; max 2147483647)). Query: `limit`: integer (min 1; max 200) (default 50); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `Page_ProjectBudget_`.
- **Validation:** Path id; `limit` 1 to 200 (default 50), `offset` from 0.
- **Permissions:** `projects.finance.read` in the project's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `project_budgets`, `project_budget_lines`, `users`, `projects`.
- **Audit effects:** None.

#### POST /api/v1/projects/{project_id}/budgets

- **Method:** POST. Success status: 201.
- **Purpose:** Prepare the original budget of a project: lines by cost category (materials, subcontract, labour, plant_and_preliminaries, other, contingency) and optional notes. Status `pending_approval`; nothing is posted and no figure changes until a different user approves it. An approved budget is immutable.
- **Request schema:** Body: `ProjectBudgetInput` (section 19.3). Path: `project_id` (integer (min 1; max 2147483647)).
- **Response schema:** 201 `ProjectBudget`.
- **Validation:** Body `ProjectBudgetInput` (1 to 6 lines, amounts from 0, optional notes up to 500 characters; unknown fields refused). A category may appear once (422 `duplicate_category`); the total must be above 0 (422 `invalid_amount`); one live (pending or approved) original budget per project (409 `budget_exists`); a rejected budget frees the slot. `invalid_lines`, `invalid_category` and `contingency_not_allowed` are engine codes the request schema already makes unreachable.
- **Permissions:** `projects.budgets.prepare` in the project's company (`FC`, `PROJECT_ACCOUNTANT`). The caller becomes the preparer and can never approve or reject it.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `duplicate_category`, `invalid_amount`; 409 `budget_exists`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `project_budgets` row (`original`, `pending_approval`, `total_minor` = the sum of the lines) and one `project_budget_lines` row per category given (a zero amount is kept). The partial unique index `uq_project_budgets_project_id_budget_type_live` and the CHECKs and triggers of `DATABASE_DESIGN.md` 12.5 back the engine rules.
- **Audit effects:** `project_budget.prepared`, `detail_json` `{project, total_minor}`.

#### POST /api/v1/project-budgets/{budget_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a pending budget. On approval the budget becomes the project's original budget for every figure; the database checks that its total equals the sum of its lines.
- **Request schema:** Path: `budget_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `ProjectBudget`.
- **Validation:** Path id only. The preparer is refused first (403 `segregation_of_duties`, checked before the permission), then the permission. Status must be `pending_approval` (409 `invalid_status`).
- **Permissions:** `projects.finance.approve` in the budget's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_project_budgets_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets `status` `approved` with `approved_by_user_id` and `approved_at` in one UPDATE (the trigger `total_matches_lines` refuses it if the total differs from the sum of the lines). The budget and its lines are frozen afterwards. Nothing is posted.
- **Audit effects:** `project_budget.approved`, `detail_json` `{total_minor}`.

#### POST /api/v1/project-budgets/{budget_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a pending budget with a reason. The slot is freed: a new original budget may then be prepared.
- **Request schema:** Body: `app__schemas__fx__RejectInput` (section 19.3). Path: `budget_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `ProjectBudget`.
- **Validation:** Body `RejectInput` `{reason}`: the schema allows 3 to 500 characters, the engine requires 5 to 500 after trimming (422 `invalid_reason`). Status `pending_approval` (409 `invalid_status`); the preparer cannot reject their own budget (403 `segregation_of_duties`).
- **Permissions:** `projects.finance.approve` in the budget's project's company; never the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets the budget `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted.
- **Audit effects:** `project_budget.rejected`, `detail_json` `{reason}`.

### 19.6 Take-on (brought forward at go-live)

A take-on is the job-cost history of a project before go-live (cost to date by category and billed to date), entered as a sub-ledger record dated in a closed period. **It is not a journal and posts nothing**: every screen labels it with the server's `LABEL` ("Brought forward at go-live (30 Sep 2026) - not posted to this ledger", `engines/projects/take_on.py`), which the UI renders as it receives it. It is how scenario F's BTH history (posted in closed financial years that are not in this ledger) coexists with scenario H; the same figures are reproduced from the ledger alone in an isolated test database (`backend/tests/test_d6_bar_f.py::test_f_ledger_path_gives_the_same_figures`).

#### GET /api/v1/projects/{project_id}/take-on

- **Method:** GET. Success status: 200.
- **Purpose:** The take-ons of one project, newest first: the job-cost history brought forward at go-live (cost to date by category and billed to date), its date, reference, status, who prepared, approved or rejected it, the caller's `allowed_actions` and the label "Brought forward at go-live (30 Sep 2026) - not posted to this ledger" (the server's `LABEL`, rendered by the UI). A take-on is a sub-ledger record, not a journal.
- **Request schema:** Path: `project_id` (integer (min 1; max 2147483647)). Query: `limit`: integer (min 1; max 200) (default 50); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `Page_ProjectTakeOn_`.
- **Validation:** Path id; `limit` 1 to 200 (default 50), `offset` from 0.
- **Permissions:** `projects.finance.read` in the project's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `project_take_ons`, `project_costs`, `project_revenue`, `users`, `projects`.
- **Audit effects:** None.

#### POST /api/v1/projects/{project_id}/take-on

- **Method:** POST. Success status: 201.
- **Purpose:** Prepare the take-on of a project: the cost to date by category and the billed to date at go-live, dated in a closed period of the project's company. Status `pending_approval`; **nothing is posted to the ledger**, now or on approval (the ledger starts with the Day 4 opening-balance journal at 30 September 2026, whose income and expense accounts are already closed to retained earnings, so a project's earlier history cannot be posted into October). Once approved, the cost counts toward actual cost to date and the billing toward billed to date for as-at dates on or after the take-on date.
- **Request schema:** Body: `ProjectTakeOnInput` (section 19.3). Path: `project_id` (integer (min 1; max 2147483647)).
- **Response schema:** 201 `ProjectTakeOn`.
- **Validation:** Body `ProjectTakeOnInput`: `take_on_date`, `reference` (1 to 50 characters), optional notes, `costs` (1 to 5 lines; categories materials, subcontract, labour, plant_and_preliminaries, other; contingency is not a take-on category) and `billed_minor` (from 0, default 0). The date must fall in a closed period of the project's company (422 `take_on_period_not_closed`; also a database trigger); one live take-on per project (409 `take_on_exists`); cost and billing not both zero (422 `empty_take_on`); a category once (422 `duplicate_category`).
- **Permissions:** `projects.take_on.prepare` in the project's company (`FC`, `PROJECT_ACCOUNTANT`). The caller becomes the preparer and can never approve or reject it.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `take_on_period_not_closed`, `empty_take_on`, `duplicate_category`; 409 `take_on_exists`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `project_take_ons` row (`pending_approval`), one `project_costs` row per category given (zero amounts included) and, when `billed_minor` is above 0, one `project_revenue` row (kind `billed`). No `journal_headers`, `journal_lines` or `ledger_entries` row is written.
- **Audit effects:** `project_take_on.prepared`, `detail_json` `{project, cost_minor, billed_minor}`.

#### POST /api/v1/project-take-ons/{take_on_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a pending take-on. The approved take-on's cost and billing enter the project's figures from its take-on date. Approval posts nothing.
- **Request schema:** Path: `take_on_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `ProjectTakeOn`.
- **Validation:** Path id only. The preparer is refused first (403 `segregation_of_duties`, checked before the permission), then the permission. Status must be `pending_approval` (409 `invalid_status`).
- **Permissions:** `projects.finance.approve` in the take-on's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_project_take_ons_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets `status` `approved` with `approved_by_user_id` and `approved_at`. The take-on and its lines are frozen. No journal is created.
- **Audit effects:** `project_take_on.approved`, `detail_json` `{}` (no keys).

#### POST /api/v1/project-take-ons/{take_on_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a pending take-on with a reason. A new take-on may then be prepared for the project.
- **Request schema:** Body: `app__schemas__fx__RejectInput` (section 19.3). Path: `take_on_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `ProjectTakeOn`.
- **Validation:** Body `RejectInput` `{reason}`: the schema allows 3 to 500 characters, the engine requires 5 to 500 after trimming (422 `invalid_reason`). Status `pending_approval` (409 `invalid_status`); the preparer cannot reject their own take-on (403 `segregation_of_duties`).
- **Permissions:** `projects.finance.approve` in the take-on's project's company; never the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets the take-on `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted.
- **Audit effects:** `project_take_on.rejected`, `detail_json` `{reason}`.

### 19.7 Variations

A pending variation is shown as "Not approved - not in the forecast" and changes no figure.

#### GET /api/v1/projects/{project_id}/variations

- **Method:** GET. Success status: 200.
- **Purpose:** The variations of one project (`VO-{project code}-{NNN}`) with each one's status and its **effect at the as-at date** ("included" for an approved variation effective on or before it, "approved - effective after the as-at date", "Not approved - not in the forecast" for a pending one, "rejected"), the totals of the approved and the pending revenue and cost changes, and the impact of the approved ones on the contract value, the budget and the forecast margin. A pending variation changes no figure.
- **Request schema:** Path: `project_id` (integer (min 1; max 2147483647)). Query: `as_at`: date or null; `limit`: integer (min 1; max 200) (default 50); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `ProjectVariations`.
- **Validation:** Path id; `as_at` is optional and defaults to the demonstration date; it is a date, and every figure is as at that date (items dated later are not counted). `limit` 1 to 200 (default 50), `offset` from 0 over the variations ordered by number; `total` is the number of variations.
- **Permissions:** `projects.finance.read` in the project's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `project_variations`, `projects`, `contracts`, `users`, `companies`.
- **Audit effects:** None.

#### POST /api/v1/projects/{project_id}/variations

- **Method:** POST. Success status: 201.
- **Purpose:** Prepare a variation: a signed change to the contract's revenue and a signed change to the project's cost, from an effective date. The engine numbers it `VO-{project code}-{NNN}` per project and links it to the project's only active contract when there is exactly one. Status `pending_approval`; it changes no figure until a different user approves it, and then only for as-at dates on or after its effective date (revised contract value and current budget; the estimate at completion comes from the forecast, so a cost change moves the current budget until the forecast is updated).
- **Request schema:** Body: `ProjectVariationInput` (section 19.3). Path: `project_id` (integer (min 1; max 2147483647)). Query: `as_at`: date or null.
- **Response schema:** 201 `ProjectVariation`.
- **Validation:** Body `ProjectVariationInput`: `description` (1 to 300 characters), `effective_on`, `revenue_change_minor` and `cost_change_minor` (signed, default 0). Not both zero (422 `variation_empty`; also a database CHECK). The request schema has no `contract_id`; `unknown_contract` is an engine code it makes unreachable.
- **Permissions:** `projects.variations.prepare` in the project's company (`PROJECT_ACCOUNTANT`, `PROJECT_MANAGER`). The caller becomes the preparer and can never approve or reject it.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `variation_empty`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `project_variations` row (`pending_approval`, numbered from the highest existing number for the project plus one). The CHECKs and the triggers `number_matches_project` and `contract_matches_project` of `DATABASE_DESIGN.md` 12.5 apply.
- **Audit effects:** `project_variation.prepared`, `detail_json` `{number, revenue_change_minor, cost_change_minor}`.

#### POST /api/v1/project-variations/{variation_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a pending variation. An approved variation changes the revised contract value and the current budget from its effective date.
- **Request schema:** Path: `variation_id` (integer (min 1; max 2147483647)). Query: `as_at`: date or null.
- **Response schema:** 200 `ProjectVariation`.
- **Validation:** Path id only. The preparer is refused first (403 `segregation_of_duties`, checked before the permission), then the permission. Status must be `pending_approval` (409 `invalid_status`).
- **Permissions:** `projects.finance.approve` in the variation's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_project_variations_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets `status` `approved` with `approved_by_user_id` and `approved_at`; the row is frozen. Nothing is posted.
- **Audit effects:** `project_variation.approved`, `detail_json` `{number}`.

#### POST /api/v1/project-variations/{variation_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a pending variation with a reason. A rejected variation changes nothing.
- **Request schema:** Body: `app__schemas__fx__RejectInput` (section 19.3). Path: `variation_id` (integer (min 1; max 2147483647)). Query: `as_at`: date or null.
- **Response schema:** 200 `ProjectVariation`.
- **Validation:** Body `RejectInput` `{reason}`: the schema allows 3 to 500 characters, the engine requires 5 to 500 after trimming (422 `invalid_reason`). Status `pending_approval` (409 `invalid_status`); the preparer cannot reject their own variation (403 `segregation_of_duties`).
- **Permissions:** `projects.finance.approve` in the variation's project's company; never the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets the variation `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted.
- **Audit effects:** `project_variation.rejected`, `detail_json` `{reason}`.

### 19.8 Forecasts

The forecast is the project manager's estimate of the cost not yet ordered; approval freezes it with a snapshot of the figures at its date.

#### GET /api/v1/projects/{project_id}/forecasts

- **Method:** GET. Success status: 200.
- **Purpose:** The forecasts of one project, newest forecast date first (then newest id): the uncommitted estimate to complete by category, commentary, status, who prepared, approved or rejected each and, for an approved forecast, the **snapshot** of the figures at its date (actual, committed, uncommitted, EAC and revised margin): the forecast history.
- **Request schema:** Path: `project_id` (integer (min 1; max 2147483647)). Query: `limit`: integer (min 1; max 200) (default 50); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `Page_ProjectForecast_`.
- **Validation:** Path id; `limit` 1 to 200 (default 50), `offset` from 0.
- **Permissions:** `projects.finance.read` in the project's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `project_forecasts`, `project_forecast_lines`, `users`, `projects`.
- **Audit effects:** None.

#### POST /api/v1/projects/{project_id}/forecasts

- **Method:** POST. Success status: 201.
- **Purpose:** Prepare a cost-to-complete forecast: the cost not yet ordered, by category (contingency allowed), at a forecast date, with commentary. Status `pending_approval`; only an **approved** forecast gives a project's uncommitted estimate (the latest approved forecast dated on or before the as-at date; none gives 0, and the screens say so).
- **Request schema:** Body: `ProjectForecastInput` (section 19.3). Path: `project_id` (integer (min 1; max 2147483647)).
- **Response schema:** 201 `ProjectForecast`.
- **Validation:** Body `ProjectForecastInput`: `forecast_date`, optional `commentary` (up to 1000 characters) and `lines` (1 to 6; amounts from 0; each category once, 422 `duplicate_category`). Several forecasts may exist per project.
- **Permissions:** `projects.forecasts.prepare` in the project's company (`PROJECT_ACCOUNTANT`, `PROJECT_MANAGER`). The caller becomes the preparer and can never approve or reject it.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `duplicate_category`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `project_forecasts` row (`pending_approval`, snapshot columns NULL) and one `project_forecast_lines` row per category given.
- **Audit effects:** `project_forecast.prepared`, `detail_json` `{project, uncommitted_minor}`.

#### POST /api/v1/project-forecasts/{forecast_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a pending forecast. On approval the figures at the forecast date are computed with this forecast counted as the approved one and stored on the forecast (the snapshot).
- **Request schema:** Path: `forecast_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `ProjectForecast`.
- **Validation:** Path id only. The preparer is refused first (403 `segregation_of_duties`, checked before the permission), then the permission. Status must be `pending_approval` (409 `invalid_status`).
- **Permissions:** `projects.finance.approve` in the forecast's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_project_forecasts_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets `status` `approved`, `approved_by_user_id`, `approved_at` and the five snapshot columns in one UPDATE (CHECK `approved_has_snapshot`); the row and its lines are frozen afterwards. Nothing is posted.
- **Audit effects:** `project_forecast.approved`, `detail_json` `{eac_minor, uncommitted_minor}`.

#### POST /api/v1/project-forecasts/{forecast_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a pending forecast with a reason. A rejected forecast supplies no estimate.
- **Request schema:** Body: `app__schemas__fx__RejectInput` (section 19.3). Path: `forecast_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `ProjectForecast`.
- **Validation:** Body `RejectInput` `{reason}`: the schema allows 3 to 500 characters, the engine requires 5 to 500 after trimming (422 `invalid_reason`). Status `pending_approval` (409 `invalid_status`); the preparer cannot reject their own forecast (403 `segregation_of_duties`).
- **Permissions:** `projects.finance.approve` in the forecast's project's company; never the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets the forecast `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted.
- **Audit effects:** `project_forecast.rejected`, `detail_json` `{reason}`.

### 19.9 Work in progress

A valuation is a stored snapshot of a project's revenue figures at a period end (illustrative cost-to-cost). **It posts no journal.**

#### GET /api/v1/work-in-progress

- **Method:** GET. Success status: 200.
- **Purpose:** The work-in-progress valuations of the company's projects, newest valuation date first, optionally of one period: for each, the figures stored at the period end (revised contract value, actual cost, EAC, percentage complete, earned revenue, billed, contract position, onerous provision), status, who prepared or decided it, the caller's `allowed_actions` and the statement that it is illustrative and posts no journal.
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `period_id`: integer (min 1; max 2147483647) or null; `limit`: integer (min 1; max 200) (default 50); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `Page_WipValuation_`.
- **Validation:** `company_id` required; optional `period_id`; `limit` 1 to 200 (default 50), `offset` from 0.
- **Permissions:** `projects.finance.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `work_in_progress`, `projects`, `financial_periods`, `companies`, `users`.
- **Audit effects:** None.

#### POST /api/v1/projects/{project_id}/wip

- **Method:** POST. Success status: 201.
- **Purpose:** Prepare a work-in-progress valuation for a period: compute and store the project's figures at the period end date (revised contract value, actual cost, EAC, cost-to-cost percentage complete, earned revenue, billed, contract position (earned less billed: above 0 a contract asset, "under-billed", below 0 a contract liability, "over-billed") and the onerous provision). Illustrative cost-to-cost revenue recognition, not a full IFRS 15 implementation. Status `pending_approval`. **No journal is posted**, now or on approval (`journal_id` stays NULL).
- **Request schema:** Body: `WipInput` (section 19.3). Path: `project_id` (integer (min 1; max 2147483647)).
- **Response schema:** 201 `WipValuation`.
- **Validation:** Body `WipInput` `{period_id}`. The period must belong to the project's company (422 `unknown_period`) and be open or closed, not future (409 `period_not_valued`, `detail.period`, `detail.period_status`); one live valuation per project and period (409 `wip_exists`); a zero EAC cannot be valued (422 `wip_not_computable`).
- **Permissions:** `projects.wip.prepare` in the project's company (`PROJECT_ACCOUNTANT`). The caller becomes the preparer and can never approve or reject it.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `unknown_period`, `wip_not_computable`; 409 `period_not_valued`, `wip_exists`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `work_in_progress` row (`pending_approval`, `journal_id` NULL). The trigger `period_matches_project` and the CHECKs (`position_equals_earned_less_billed`, non-negative amounts, percentage format) apply. No journal row is written.
- **Audit effects:** `work_in_progress.prepared`, `detail_json` `{project, period, earned_revenue_minor, contract_position_minor}`.

#### GET /api/v1/work-in-progress/{wip_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One valuation with every stored figure, its status, who prepared or decided it and the caller's `allowed_actions`.
- **Request schema:** Path: `wip_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `WipValuation`.
- **Validation:** Path id only. The figures are the stored snapshot, not recomputed.
- **Permissions:** `projects.finance.read` in the valuation's project's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `work_in_progress`, `projects`, `financial_periods`, `companies`, `users`.
- **Audit effects:** None.

#### POST /api/v1/work-in-progress/{wip_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a pending valuation. An approved valuation is immutable. It posts no journal.
- **Request schema:** Path: `wip_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `WipValuation`.
- **Validation:** Path id only. The preparer is refused first (403 `segregation_of_duties`, checked before the permission), then the permission. Status must be `pending_approval` (409 `invalid_status`).
- **Permissions:** `projects.finance.approve` in the valuation's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_work_in_progress_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets `status` `approved` with `approved_by_user_id` and `approved_at`; the row is frozen. No journal is created.
- **Audit effects:** `work_in_progress.approved`, `detail_json` `{}` (no keys).

#### POST /api/v1/work-in-progress/{wip_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a pending valuation with a reason. A new valuation may then be prepared for the period.
- **Request schema:** Body: `app__schemas__fx__RejectInput` (section 19.3). Path: `wip_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `WipValuation`.
- **Validation:** Body `RejectInput` `{reason}`: the schema allows 3 to 500 characters, the engine requires 5 to 500 after trimming (422 `invalid_reason`). Status `pending_approval` (409 `invalid_status`); the preparer cannot reject their own valuation (403 `segregation_of_duties`).
- **Permissions:** `projects.finance.approve` in the valuation's project's company; never the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets the valuation `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted.
- **Audit effects:** `work_in_progress.rejected`, `detail_json` `{reason}`.

### 19.10 Retention

Retention is a contract asset held in account 1110 and reclassified to trade debtors 1100 on each certificate (`CONVENTIONS.md` sections 8 and 9). A release walks one path: prepare (`pending_approval`, nothing posted) then a **different** user approves (the release invoice is created and posted, the release is `posted`) or rejects. Scenario C's release 1 (C-J3) is posted this way in an open period; releases 2 (C-J5) and the receipts (C-J4, C-J6) fall in future periods and are exercised in isolated databases whose periods the test helper opens, never in the shared demonstration database.

#### GET /api/v1/contracts/{contract_id}/retention

- **Method:** GET. Success status: 200.
- **Purpose:** The retention schedule and disclosure of one contract at an as-at date: retention held (the signed 1110 ledger entries for the contract's customer and project), every such entry with its journal, the contract's retention terms, the two tranches with expected dates and amounts (tranche 1, practical completion: the released amount if released, else `HALF_UP(held x release-1 share)` expected on the contract's expected practical completion date; tranche 2, making good defects: the released amount if released, else the remainder expected on the practical completion date, actual or expected, plus the defects period), the amount **due after more than one year** (the unreleased tranches whose expected date is after the as-at date plus one year: the disclosure), the amount due within one year, the releases with invoice, journal and receipt status, and the caller's `allowed_actions` (`prepare_release`).
- **Request schema:** Path: `contract_id` (integer (min 1; max 2147483647)). Query: `as_at`: date or null.
- **Response schema:** 200 `RetentionSchedule`.
- **Validation:** Path id; `as_at` is optional and defaults to the demonstration date; it is a date, and every figure is as at that date (items dated later are not counted). A tranche with no derivable date says so and is not counted as due after one year. Retention actions need exactly one active contract per customer and project, because the ledger carries a customer and a project, not a contract (409 `retention_contract_ambiguous`, `detail.contracts`); a contract that is not active is 409 `contract_not_active`. Both 409 answers are real (the engine raises them) even where `docs/api/openapi.json` lists only 200, 401, 403, 404 and 422 for this operation: the OpenAPI file does not declare a 409 here, and this document is the place they are stated.
- **Permissions:** `projects.finance.read`, `projects.retention.prepare` or `contracts.read` in the contract's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `retention_contract_ambiguous`, `contract_not_active`.
- **Database effects:** Read-only: `contracts`, `ledger_entries`, `journal_headers`, `journal_lines`, `chart_of_accounts`, `project_retention`, `customer_invoices`, `customer_receipts`, `receipt_allocations`, `customers`, `projects`, `companies`.
- **Audit effects:** None.

#### GET /api/v1/retention

- **Method:** GET. Success status: 200.
- **Purpose:** The company retention schedule at an as-at date: per active contract that has retention terms, held retention or releases, the retention held, the amount due after more than one year, the next expected date, and company totals (held, due after more than one year, due within one year). A contract that shares its customer and project with another active contract is listed as `ambiguous` with a reason, shows 0 and is left out of the totals (never guessed).
- **Request schema:** Query: `company_id` (required): integer (min 1; max 2147483647); `as_at`: date or null; `limit`: integer (min 1; max 200) (default 200); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `CompanyRetention`.
- **Validation:** `company_id` required; `as_at` is optional and defaults to the demonstration date; it is a date, and every figure is as at that date (items dated later are not counted). `limit` 1 to 200 (default 200), `offset` from 0 slice the rows; the totals cover every row.
- **Permissions:** `projects.finance.read`, `projects.retention.prepare` or `contracts.read` in `company_id`.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: as `GET /contracts/{contract_id}/retention`, for every active contract of the company.
- **Audit effects:** None.

#### POST /api/v1/contracts/{contract_id}/retention-releases

- **Method:** POST. Success status: 201.
- **Purpose:** Prepare a release of retention on a certificate: `practical_completion` releases `HALF_UP(held x release-1 share)` of the retention held at the certificate date; `making_good_defects` releases all that remains. The release has a certificate number and date and a release invoice number (typed, Day 3 `INV` number rules). Status `pending_approval`; nothing is posted until a different user approves it. One release per certificate type per contract.
- **Request schema:** Body: `RetentionReleaseInput` (section 19.3). Path: `contract_id` (integer (min 1; max 2147483647)).
- **Response schema:** 201 `RetentionRelease`.
- **Validation:** Body `RetentionReleaseInput`: `certificate_type`, `certificate_number` (1 to 50 characters), `certificate_date`, `release_invoice_number` (1 to 30 characters). Refusals: nothing held at the certificate date (409 `no_retention_held`, `detail.held_minor`); a live release of the same type already exists (409 `retention_release_exists`); making good defects before a **posted** practical completion release, or dated before it (409 `making_good_before_practical_completion`); the invoice number malformed (422 `invalid_number`) or in use (409 `number_in_use`); a contract not in the company's functional currency (422 `retention_currency_unsupported`: the held balance is a functional-currency ledger figure); several active contracts for the customer and project (409 `retention_contract_ambiguous`) or an inactive contract (409 `contract_not_active`). `invalid_certificate_type` is an engine code the request schema makes unreachable.
- **Permissions:** `projects.retention.prepare` in the contract's company (`PROJECT_ACCOUNTANT`, `AR_OFFICER`). The caller becomes the preparer and can never approve or reject it.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_number`, `retention_currency_unsupported`; 409 `no_retention_held`, `retention_release_exists`, `making_good_before_practical_completion`, `number_in_use`, `retention_contract_ambiguous`, `contract_not_active`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `project_retention` row (`pending_approval`, `held_before_minor` and `release_minor` computed, `customer_invoice_id` NULL). The partial unique indexes on (`contract_id`, `certificate_type`) and on the release invoice number, the CHECKs and the trigger `contract_matches` apply. No invoice and no journal exist yet.
- **Audit effects:** `project_retention.prepared`, `detail_json` `{contract_number, certificate_type, certificate_number, certificate_date, held_before_minor, release_minor, release_invoice_number}`.

#### GET /api/v1/retention-releases/{release_id}

- **Method:** GET. Success status: 200.
- **Purpose:** One retention release: its certificate, held before and after, the release amount, the release invoice number and (once posted) the invoice, the journal (Dr 1100 / Cr 1110), the receipts allocated to the release invoice and the receipt status (`not_received`, `part_received`, `received`), who prepared and decided it, and the caller's `allowed_actions`.
- **Request schema:** Path: `release_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `RetentionRelease`.
- **Validation:** Path id only.
- **Permissions:** `projects.finance.read`, `projects.retention.prepare` or `contracts.read` in the release's company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `project_retention`, `customer_invoices`, `journal_headers`, `customer_receipts`, `receipt_allocations`, `contracts`, `customers`, `projects`, `users`.
- **Audit effects:** None.

#### POST /api/v1/retention-releases/{release_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a pending retention release. Approval creates and posts the release invoice (kind `retention_release`, one line on 1110, no retention, number and date from the release) whose journal (source `ar_invoice`, GL date the certificate date) is Dr 1100 trade debtors (customer, reference the invoice number) / Cr 1110 contract asset - retentions (customer, project, reference the invoice number), and sets the release `posted`. The receipt of the release invoice uses the Day 3 receipt flow unchanged.
- **Request schema:** Path: `release_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `RetentionRelease`.
- **Validation:** Path id only. The preparer is refused first (403 `segregation_of_duties`, checked before the permission), then the permission. Status must be `pending_approval` (409 `invalid_status`).
- **Permissions:** `projects.finance.approve` in the retention release's project's company (`GROUP_FD`, `FD`, `FC`, `FM`), and a user other than the preparer (database CHECK `ck_project_retention_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 409 `retention_stale`, `making_good_before_practical_completion`, `retention_contract_ambiguous`, `contract_not_active`, `period_not_open`; 422 `rate_not_found`, `journal_invalid`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. The retention held at the certificate date is computed again: if it moved since the release was prepared the approval is refused (409 `retention_stale`, `detail.held_now_minor`, `detail.held_before_minor`: reject it and prepare it again). Then inserts the `customer_invoices` row (`retention_release`, gross = due = the release, retention 0; draft, submitted, approved), its one `customer_invoice_lines` row (line 1, account 1110, the project), the `journal_headers` row (source `ar_invoice`, `source_reference` the invoice number, numbered `AR-{UK|EU|ME}-YYYY-MM-NNNN` as on Day 3, posted), its two `journal_lines` and `ledger_entries`, and sets the release `posted` with `customer_invoice_id`, `approved_by_user_id` and `approved_at` (the trigger `posted_needs_release_invoice` checks the invoice). The release and its invoice are frozen.
- **Audit effects:** `project_retention.approved` and `project_retention.posted`, each with `detail_json` `{contract_number, certificate_type, certificate_number, release_minor, invoice_number, journal_number}`; plus the Day 3 rows of an invoice and its posting (`customer_invoice.created`, `.submitted`, `.approved` and the three `journal.*` rows, section 11).

#### POST /api/v1/retention-releases/{release_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a pending retention release with a reason. The certificate type and the invoice number are free again.
- **Request schema:** Body: `app__schemas__fx__RejectInput` (section 19.3). Path: `release_id` (integer (min 1; max 2147483647)).
- **Response schema:** 200 `RetentionRelease`.
- **Validation:** Body `RejectInput` `{reason}`: the schema allows 3 to 500 characters, the engine requires 5 to 500 after trimming (422 `invalid_reason`). Status `pending_approval` (409 `invalid_status`); the preparer cannot reject their own retention release (403 `segregation_of_duties`).
- **Permissions:** `projects.finance.approve` in the retention release's project's company; never the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** Sets the retention release `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`. The CHECK `rejected_has_who_and_why` and the decided-row triggers apply: a rejected record is frozen and never deleted.
- **Audit effects:** `project_retention.rejected`, `detail_json` `{reason}`.

### 19.11 Changed Day 2 to Day 5 endpoints

7 existing operations behave differently on Day 6, and the customer-invoice engine gains one guard. Their paths are unchanged and are described in sections 5, 8, 10 and 16; this section is the whole of what changes, under the nine headings. Where a field says "As Day 5" the Day 5 description applies unchanged.

#### GET /api/v1/projects

- **Method:** `GET /api/v1/projects`.
- **Purpose:** List the company's projects. New on Day 6: each carries the project master data: `start_on`, `planned_completion_on`, `client` (`ProjectClient`: id, code, name), `project_manager` (`UserRef`) and `description`, all null when the project has none. The seed fills them for all 12 projects with demonstration values.
- **Request schema:** As Day 2.
- **Response schema:** 200 array of `ProjectRef` (new fields in 19.3).
- **Validation:** As Day 2.
- **Permissions:** As Day 2 (`projects.read`).
- **Error handling:** As Day 2.
- **Database effects:** Read-only: `projects`, `customers`, `users`.
- **Audit effects:** None.

#### POST /api/v1/contracts

- **Method:** `POST /api/v1/contracts`. Success status: 201.
- **Purpose:** Register a contract, as Day 5, now with its Day 6 terms: `billing_basis` (`milestones`, the default, or `applications`), `retention_rate` (0.00 to 20.00), `retention_release_1_share` (above 0 and below 100, default 50.00), `defects_period_months` (0 to 60, default 12), `expected_completion_on` (optional) and, on a milestone, an optional `planned_on`. A caller who sends none of them gets exactly the Day 5 behaviour and a Day 5 contract (`milestones`, retention 0.00).
- **Request schema:** Body: `ContractInput` (section 19.3).
- **Response schema:** 201 `Contract`.
- **Validation:** As Day 5, plus: `milestones` is required (at least one, shares adding to 100.00, amounts adding to the contract value) only when the basis is `milestones` (422 `milestones_required`); a contract on `applications` may have none, and any it has are validated as on Day 5. The retention rate must be 0.00 to 20.00 (422 `invalid_retention_rate`), the release share above 0 and below 100 (422 `invalid_release_share`) and the defects period 0 to 60 (422 `invalid_defects_period`). The retention rate is a recorded term: it is not applied to invoices. The signing rate is looked up as on Day 5.
- **Permissions:** As Day 5 (`contracts.manage`).
- **Error handling:** As Day 5, plus 422 `invalid_retention_rate`, `invalid_release_share`, `invalid_defects_period`.
- **Database effects:** As Day 5; the five new `contracts` columns and `contract_milestones.planned_on` are written.
- **Audit effects:** `contract.created`, `detail_json` as Day 5 plus `billing_basis`, `retention_rate`, `retention_release_1_share`, `defects_period_months` and `expected_completion_on`.

#### GET /api/v1/contracts and GET /api/v1/contracts/{contract_id}

- **Method:** `GET /api/v1/contracts`; `GET /api/v1/contracts/{contract_id}`.
- **Purpose:** As Day 5. New on Day 6: `ContractSummary` and `Contract` carry `billing_basis`, `retention_rate`, `retention_release_1_share`, `defects_period_months` and `expected_completion_on`, and each milestone (`ContractMilestone`) carries `planned_on`. A Day 5 contract reads as `milestones`, 0.00, 50.00, 12 and null.
- **Request schema:** As Day 5.
- **Response schema:** As Day 5, with the new fields (19.3).
- **Validation:** As Day 5.
- **Permissions:** As Day 5 (`contracts.read`).
- **Error handling:** As Day 5.
- **Database effects:** As Day 5.
- **Audit effects:** None.

#### GET /api/v1/approvals (new item types)

- **Method:** `GET /api/v1/approvals`.
- **Purpose:** The caller's approval queue. New on Day 6: six more item types, each only for a caller who holds `projects.finance.approve` in the company and is not the preparer: `project_budget` (`number` "{project} original budget", amount the budget total), `project_take_on` (`number` its reference, amount the total brought-forward cost), `project_variation` (`number` `VO-...`, amount the revenue change, or the cost change when the revenue change is 0), `project_forecast` (`number` "{project} forecast {date}", amount the uncommitted total), `work_in_progress` (`number` "{project} WIP {period}", amount the earned revenue) and `retention_release` (`number` the certificate number, amount the release). `counterparty` is the project code, `currency_code` the company's functional currency, and the new `project_id` names the project to open the item under. Every one has `action` `approve`.
- **Request schema:** As Day 5.
- **Response schema:** 200 `ApprovalQueue`; `ApprovalItem.type` gains the six values and the item gains the optional `project_id`.
- **Validation:** `company_id` required, as before.
- **Permissions:** Company access only; the items need `projects.finance.approve`.
- **Error handling:** As Day 5. A caller with no approving permission gets 200 with `items` empty.
- **Database effects:** Read-only: `project_budgets`, `project_take_ons`, `project_costs`, `project_variations`, `project_forecasts`, `project_forecast_lines`, `work_in_progress`, `financial_periods`, `project_retention`, `projects`, `companies`.
- **Audit effects:** None.

#### GET /api/v1/debtor-ageing and GET /api/v1/customers/{customer_id}/statement

- **Method:** `GET /api/v1/debtor-ageing`; `GET /api/v1/customers/{customer_id}/statement`.
- **Purpose:** A `retention_release` invoice (Day 6) is an ordinary debtor: it is aged like any invoice, and it reduces the retention held shown beside the debtors by its gross (the retention is no longer held). Neither report treats it as revenue or as retention.
- **Request schema:** As Day 3.
- **Response schema:** As Day 3; `retention_held_minor` (and its functional counterpart on the ageing) is the retention of invoices less the gross of release invoices.
- **Validation:** As Day 3.
- **Permissions:** As Day 3.
- **Error handling:** As Day 3.
- **Database effects:** Read-only, as Day 3 (`customer_invoices.invoice_kind` is read).
- **Audit effects:** None.

#### Customer invoices (Day 3 draft, update, submit, approve, reject and cancel)

- **Method:** `POST /api/v1/customer-invoices`; `PUT /api/v1/customer-invoices/{invoice_id}` and the other customer-invoice operations of section 10.
- **Purpose:** An invoice of kind `retention_release` is created and approved only by the retention-release workflow (19.10). The generic customer-invoice engine refuses to create or update that kind (an `invoice_kind` other than `standard` is 422 `invoice_kind_not_allowed`; an update of an existing release invoice is 409 `retention_release_locked`). The Day 3 request schemas carry no `invoice_kind` field, so a client cannot ask for one; the 422 is an engine guard, and the 409 is what an update of a release invoice returns. A release invoice appears in the customer-invoice list as an ordinary approved invoice.
- **Request schema:** As Day 3 (unchanged).
- **Response schema:** As Day 3 (unchanged; `invoice_kind` is not exposed).
- **Validation:** As Day 3.
- **Permissions:** As Day 3.
- **Error handling:** As Day 3, plus 409 `retention_release_locked` on an update of a release invoice.
- **Database effects:** As Day 3. The trigger `kind_fixed` makes the kind permanent.
- **Audit effects:** As Day 3.

## 20. Day 6 audit actions

Every budget, take-on, variation, forecast, valuation and retention-release step, and every contract registration, writes to `audit_logs` in the same transaction as the change: `entity_type` is the record type, `action` is `{entity_type}.{verb}`, `entity_id` the record id as text, `company_id` the project's (or contract's) company, `detail_json` a JSON object with sorted keys. Reads and refused actions are not audited.

| `entity_type` | Verbs written | Typical `detail_json` keys |
|---|---|---|
| `project_budget` | `prepared`, `approved`, `rejected` | `project`, `total_minor` on `prepared`; `total_minor` on `approved`; `reason` on `rejected` |
| `project_take_on` | `prepared`, `approved`, `rejected` | `project`, `cost_minor`, `billed_minor` on `prepared`; none on `approved`; `reason` on `rejected` |
| `project_variation` | `prepared`, `approved`, `rejected` | `number`, `revenue_change_minor`, `cost_change_minor` on `prepared`; `number` on `approved`; `reason` on `rejected` |
| `project_forecast` | `prepared`, `approved`, `rejected` | `project`, `uncommitted_minor` on `prepared`; `eac_minor`, `uncommitted_minor` on `approved`; `reason` on `rejected` |
| `work_in_progress` | `prepared`, `approved`, `rejected` | `project`, `period`, `earned_revenue_minor`, `contract_position_minor` on `prepared`; none on `approved`; `reason` on `rejected` |
| `project_retention` | `prepared`, `approved`, `posted`, `rejected` | `contract_number`, `certificate_type`, `certificate_number`, `certificate_date`, `held_before_minor`, `release_minor`, `release_invoice_number` on `prepared`; `contract_number`, `certificate_type`, `certificate_number`, `release_minor`, `invoice_number`, `journal_number` on `approved` and `posted`; `reason` on `rejected` |
| `contract` | `created` (unchanged) | as Day 5, plus `billing_basis`, `retention_rate`, `retention_release_1_share`, `defects_period_months`, `expected_completion_on` |
| `customer_invoice`, `journal` | the Day 3 rows | written for the release invoice that an approved retention release creates and posts (section 11): `customer_invoice.created`, `.submitted`, `.approved` and `journal.created`, `.approved`, `.posted` |

An approved retention release therefore writes `project_retention.approved` and `project_retention.posted` plus the Day 3 invoice and journal rows; the preparation of a release writes only `project_retention.prepared` (the invoice and journal are created at approval). Preparing, approving or rejecting a budget, take-on, variation, forecast or valuation writes exactly one row. No Day 6 record other than the release invoice's journal writes a journal row. The audit table is not append-only (`DATABASE_DESIGN.md` 2.8).

## 21. Day 6 limits and plan versus implementation

Where the code differs from `docs/architecture/day-06-plan.md`, the code is described above. The differences and limits:

- **`docs/api/openapi.json` and the code agree.** The committed file is checked against `create_app().openapi()` by `backend/tests/test_docs_openapi.py` and has 195 operations; every Day 6 operation in this document was compared with the file for method, path, success status, request and response schema and parameters while this section was written.
- **The plan's endpoint table is built as listed, with additions.** All 33 routes of the plan exist. Beyond the table's text: `GET /work-in-progress` takes an optional `period_id`; `GET /projects/{id}/actual-costs` takes an optional `category`; `GET /projects/{id}/variations` takes `as_at`, `limit` and `offset`. `GET /approvals` adds `project_id` to an item. The plan's "forecast history" is the snapshot on each approved forecast, read from `GET /projects/{id}/forecasts`; there is no separate history endpoint.
- **A variation is created without a `contract_id`.** `ProjectVariationInput` has no such field: the engine links the project's only active contract when there is exactly one, else none. The `effect` shown in the response of a variation that has just been prepared, approved or rejected is judged at the demonstration date; the list takes its own `as_at`.
- **Rejection reasons.** The request schema allows 3 to 500 characters; the engines require 5 to 500 after trimming (422 `invalid_reason`).
- **No update or delete endpoints.** A budget, take-on, variation, forecast, valuation or release cannot be edited or deleted: a pending one is rejected and prepared again, and a decided one is frozen by trigger. There is no endpoint to revise the budget, to prepare a second take-on for a project (a rejected one frees the slot), or to list the releases of a contract other than through the retention schedule and `GET /retention-releases/{id}`.
- **Commitments come from Day 3 purchase orders.** No project-finance endpoint creates or changes a purchase order; the BTH orders of scenario F are raised and approved through the Day 3 procurement endpoints with the project on the line.
- **The take-on is not a journal.** It posts nothing, so it does not appear in the general ledger, the trial balance or any report built from `ledger_entries`; every screen says so.
- **Work in progress and the onerous provision post nothing** (sections 19 intro and 19.9). The bar's WIP journal belongs to a later day.
- **The contract's `retention_rate` is not applied to invoices** (19.11): each customer invoice carries its own rate. Retention actions need exactly one active contract per customer and project (409 `retention_contract_ambiguous`).
- **Retention releases are functional-currency only** (422 `retention_currency_unsupported`).
- **The portfolio is computed whole and sliced.** `GET /project-finance` and `GET /retention` compute every row and apply `limit` and `offset` afterwards; `total` is the full count. With MCUK's 5 projects (MIEG has 4, MPME 3; 12 is the group) this is not an issue; it would be at the volume of an enterprise portfolio.
- **Rates for foreign-currency purchase orders.** A commitment in a currency with no exact-date rate for the as-at date is listed with a flag, left out of every total and counted in `excluded_count`; the figure endpoints do not fail.
- **Future periods.** Releases 2 and the receipts of scenario C fall in periods that are not open in the shared demonstration database. They are exercised through the engines and these endpoints in isolated databases whose periods are opened by a test helper, and in the browser on a second database seeded with a later demonstration date; no Day 6 code opens a period in the shared databases.

## 22. Day 7 endpoints: workforce, payroll, expenses and requisitions

47 new endpoints under `/api/v1`, all requiring the session cookie: 8 for employees, the workforce overview and the rule sets, 15 for payroll runs, payslips, liabilities and loans, 15 for expenses, 8 for purchase requisitions and 1 for the timesheet cost flow (21 that only read and 26 that write). Day 7 also changes 10 existing operations (22.9): the approval queue and the nine journal endpoints. The numbers are counted from the committed `docs/api/openapi.json`, which has 242 operations.

**Nothing in this section is simulated: every figure is computed by the engines from the stored rule set, the employee master data and the posted ledger, and every state change is a database write inside one transaction.** Statements that apply to the whole section and to every screen that shows these figures (PART 8):

1. **Payroll rules are illustrative, not HMRC.** The scope warning is returned verbatim on every payroll run and payslip response and shown on every payroll screen that shows a figure: *"Statutory payroll is outside the validated scope of this demonstration. The tax, NIC and pension rules are illustrative flat rules, not HMRC tax tables."* Statutory payroll, RTI and HMRC filing are not built.
2. **The cost allocation of payroll to cost centres and projects is a memo, not posted.** The payroll journal is aggregated by account with no dimensions (scenario G); the allocation is labelled "Memo allocation - not posted to the ledger; not in project actual cost" and changes no Day 6 figure. Costs that do reach Day 6 project actuals do so through the ledger: contractor self-bills (scenario B) and approved expense claim lines.
3. **The demonstration payroll processes three employees.** 250 employees are seeded; only the three scenario-G employees (pay group `UK-MONTHLY-DEMO`) are on the processed October payroll. The other 247 are master data, labelled "not processed in the demo". Payroll is built for the UK entity (MCUK) only; MIEG and MPME employees can claim expenses.
4. **Where the demonstration posts.** In the shared demonstration database the only MCUK October journal Day 7 posts is G-J1 (the payroll run). Day 4's manual stand-in L5 is adopted as the run's net-pay journal G-J2, never re-posted. Expense claims, reimbursements and requisitions are MCUK November 2026, project MRD, paid from bank account `BA-UK-GBP-02` (GL 1011).

What is not built is listed in section 24.

### 22.1 Conventions shared by every Day 7 endpoint

**Order of checks.** The first failing check decides the response: 1. no valid session: 401 `not_authenticated`, before request validation; 2. request validation by the schema (types, bounds; unknown fields refused on the request bodies): 422 with FastAPI's list body (section 2); 3. company and record: a record or company the caller cannot access is 404 `not_found`, identical to one that does not exist; a permission not held *in that company* is 403 `forbidden`; 4. segregation of duties, before the permission check on a decision: 403 `segregation_of_duties`; 5. the engine: status (409 `invalid_status`), then the rules (the codes under each endpoint).

**Per-company permissions.** As Days 2 to 6: a permission is held in company X if a valid role assignment grants it for company X, or through a group-scope assignment. The thirteen Day 7 permissions are in 22.2. `SYS_ADMIN` holds none; `AUDITOR` reads and changes nothing. Employees with the role `EMPLOYEE` see **only their own** claims, requisitions and payslips (a payslip or claim that is not theirs is 404). Salaries and payslips are visible only to the holders of `payroll.read` (`GROUP_FD`, `FD`, `FC`, `HR_PAYROLL`, `AUDITOR`) and, for their own record, to the employee.

**Transaction contract.** Every write runs in one transaction: success commits; any error rolls back everything, so a refused action leaves the data as it was. A posting (payroll approval and net pay, expense finance approval, reimbursement approval) inserts the journal, its lines and ledger entries inside the same transaction as the change to the workflow record: a run, claim or batch is never `approved` without its posted journal, and the journal never posts without it (database triggers back this). A database IntegrityError that slips past the engine returns 409 `conflict` ("The change conflicts with existing data; reload and try again.").

**Statuses.**

| Record | Statuses | Moves |
|---|---|---|
| Payroll run | `draft`, `calculated`, `pending_approval`, `approved`, `paid` | create gives `draft`; inputs and calculate give `calculated` (changing inputs returns to `draft`); submit gives `pending_approval`; approve posts the run journal and gives `approved`; pay (post net pay) or adopt-net-pay gives `paid`. Reject returns the run to `draft` with who, when and why kept. `paid` is final; a posted run is immutable and **reversal is not built** (correction would be a reversal of the run's journals). |
| Expense claim | `draft`, `submitted`, `manager_approved`, `approved`, `rejected`, `paid` | submit; manager approval; finance approval posts and gives `approved`; either stage may reject with a reason (a rejected claim reopens to `draft` when edited); a reimbursement batch's approval gives `paid`. |
| Reimbursement batch | `pending_approval`, `approved`, `rejected` | prepare creates `pending_approval`; approval posts the payment and marks its claims paid; reject releases the claims. `approved` and `rejected` are final. |
| Purchase requisition | `draft`, `pending_approval`, `approved`, `rejected`, `converted`, `cancelled` | submit; approve or reject; convert (approved only) creates the Day 3 draft purchase order and gives `converted`. Cancellation exists in the engine and the database; no Day 7 endpoint cancels a requisition. |

**Segregation of duties** (engine, API and database): the approver of a payroll run or a reimbursement batch is never its preparer; a claim's manager approver and finance approver are never the claimant and never the same user; a requisition's approver is never its requester. Each is a CHECK constraint (`DATABASE_DESIGN.md` 13.7) and is also checked by the engine and the API (403 `segregation_of_duties`); the approval queue and `allowed_actions` hide what the caller may not do, and the endpoints re-check everything.

**`allowed_actions`.** Every Day 7 record carries `allowed_actions`, computed on the server for the caller from status, per-company permission and segregation of duties. Payroll run: `set_inputs`, `calculate`, `submit` (with `payroll.prepare`); `approve`, `reject`, `pay`, `adopt_net_pay` (with `payroll.approve`, never for the preparer). Claim: `edit`, `submit`, `manager_approve`, `finance_approve`, `reject`. Batch: `approve`, `reject`. Requisition: `edit`, `submit`, `approve`, `reject`, `convert`. Employee: `edit`, `change_salary`. The UI shows only these.

**Money, hours and percentages.** Amounts are integer `*_minor`, never floats, in the company's functional currency (every response says which in `currency_code`). Overtime hours are integer centi-hours (hundredths of an hour) in requests (`overtime_hours_centi`); requisition quantities are centi-units. Percentages and shares are text with two decimals. Every payslip component is computed per employee, rounded once `HALF_UP` to the minor unit, and a rounded component feeds later components at its rounded value (`CONVENTIONS.md` section 3). `as_at` is `YYYY-MM-DD` only and defaults to the demonstration date.

**Lists.** Employees, runs, claims, batches and requisitions take `limit` (1 to 200, default 50) and `offset`; the response is `{items, total}` (employees add `pay_visible`; batches add `unpaid_claims`). Figure endpoints (liabilities, loans, balances, allocation, cost flow) are reports, not lists.

**Error envelope.** As section 2: `{"detail": {"code", "message", ...extra}}`. Extra keys sit beside `code` and `message`: `detail.candidates` on `net_pay_journal_exists`; `detail.field` and `detail.differences` on `net_pay_journal_mismatch`; `detail.run_id` and `detail.run_number` on `run_exists`; `detail.employee_number` on `negative_net_pay`, `no_salary`, `loan_overpaid` and `allocation_shares_invalid`; `detail.status` on `invalid_status`.

**Common errors.** Each endpoint lists its own; these are shared.

| Status | `code` | When |
|---|---|---|
| 401 | `not_authenticated` | no live session |
| 403 | `forbidden` | permission not held in the record's company |
| 404 | `not_found` | the record or company does not exist or is not accessible (including another person's payslip or claim) |
| 403 | `segregation_of_duties` | the preparer, requester, claimant or manager approver tries to decide a record they may not |
| 409 | `invalid_status` | the action does not fit the record's status |
| 409 | `period_not_open` | the GL date (or the pay date for net pay) is in a closed or future period |
| 409 | `net_pay_journal_exists` | a posted journal already references the run: adopt it instead of posting a second net pay |
| 409 | `net_pay_journal_mismatch` | the journal offered for adoption differs from the run's net pay (the field is named) |
| 422 | `invalid_reason` | a rejection reason shorter than 5 or longer than 500 characters |
| 422 | `journal_invalid` | the ledger engine refused the journal; nothing was saved |
| 409 | `conflict` | a database constraint refused the change |
| 422 | `list body` | request-schema violation |

### 22.2 Day 7 permission catalogue

Thirteen permissions added by `backend/app/demo_data/day7_access.py` (seed `day07.1`: 74 permissions and 326 role grants at head, 13 and 57 added), judged per company. The grants below were read from a temporary database seeded at head.

| Permission | Meaning | Granted to roles |
|---|---|---|
| `workforce.employees.read` | View employees: name, job title, department, cost centre and line manager (pay fields need `payroll.read`). | `GROUP_FD`, `FD`, `FC`, `FM`, `HR_PAYROLL`, `AUDITOR`, `PROJECT_MANAGER`, `PROJECT_ACCOUNTANT` |
| `workforce.employees.manage` | Create and edit employees, salary history, standard pay elements and allocation shares. | `HR_PAYROLL` |
| `payroll.read` | View payroll runs, payslips, employee pay, liabilities, loans and the cost allocation. | `GROUP_FD`, `FD`, `FC`, `HR_PAYROLL`, `AUDITOR` |
| `payroll.prepare` | Create, calculate and submit a payroll run. | `HR_PAYROLL` |
| `payroll.approve` | Approve or reject a payroll run prepared by someone else, which posts it, post the net pay and adopt the net pay journal. | `GROUP_FD`, `FD`, `FC` |
| `expenses.claim` | Create and submit expense claims for yourself (a linked employee is needed). | `GROUP_FD`, `FD`, `FC`, `FM`, `HR_PAYROLL`, `PROJECT_MANAGER`, `PROJECT_ACCOUNTANT`, `AP_OFFICER`, `AR_OFFICER`, `TREASURY_ANALYST`, `EMPLOYEE` |
| `expenses.read` | View all expense claims and reimbursement batches of the company. | `GROUP_FD`, `FD`, `FC`, `FM`, `HR_PAYROLL`, `AUDITOR`, `AP_OFFICER` |
| `expenses.manager.approve` | Approve or reject an expense claim as the line manager (also judged by the line-manager link), never your own claim. | `FM`, `PROJECT_MANAGER` |
| `expenses.finance.approve` | Give the finance approval of an expense claim, which posts it; not your own claim and not as the manager approver of the same claim. | `FC`, `FM` |
| `expenses.reimburse.prepare` | Prepare an expense reimbursement batch from approved, unpaid claims. | `AP_OFFICER` |
| `expenses.reimburse.approve` | Approve or reject a reimbursement batch prepared by someone else, which posts the payment. | `FC`, `FM` |
| `procurement.requisitions.create` | Raise and submit a purchase requisition. | `GROUP_FD`, `FD`, `FC`, `FM`, `HR_PAYROLL`, `PROJECT_MANAGER`, `PROJECT_ACCOUNTANT`, `AP_OFFICER`, `AR_OFFICER`, `TREASURY_ANALYST`, `EMPLOYEE` |
| `procurement.requisitions.approve` | Approve or reject a purchase requisition raised by someone else (budget holder). | `FC`, `FM`, `PROJECT_MANAGER` |

In the demonstration data (MCUK) the Day 7 journeys use: `lauren.nicholls` (HR/Payroll Officer) to create, calculate and submit the October run `PAYROLL-UK-2026-10`, with `richard.ashworth` (Financial Controller) approving it and adopting the stand-in L5; `callum.reid` (Employee) to claim, `michael.brennan` (Project Manager, the line manager) to approve at the manager stage, `james.holloway` (Financial Manager) at the finance stage, `sophie.hartley` (AP officer) to prepare the reimbursement batch and `richard.ashworth` to approve it; `rachel.stanton` (Project Manager) to raise a requisition, `james.holloway` to approve it and `hannah.doyle` to convert it; `hannah.doyle` to read the timesheet cost flow; `samuel.fenwick` (Auditor) reads everything and changes nothing. These are the actors of the plan; the permissions above are what the code checks.

### 22.3 Day 7 schemas

Generated from the live OpenAPI components: 98 schema names are new (the 17 request schemas first, then the 81 response schemas; two of the 81 are Day 3 and Day 4 schemas that FastAPI renamed, see below). The Day 7 request schemas refuse unknown fields (422). Bounds are those of the schema; the engine may be stricter (stated per endpoint). `RejectBody` is Day 3's existing schema (`reason`). Amounts are integer `*_minor` in the company's functional currency. `UserRef`, `JournalLink`, `DimensionRef` and `Page` shapes are as on Days 2 to 6. Two schema names collide with Day 7 names and FastAPI renames them in `openapi.json`, with no change of shape: Day 4's `BankAccountRef` is now `app__schemas__bank__BankAccountRef` and Day 3's `ContractorSummary` is now `app__schemas__parties__ContractorSummary`; the Day 7 `BankAccountRef` and `ContractorSummary` are `app__schemas__payroll__BankAccountRef` and `app__schemas__workforce__ContractorSummary`.

**Request schemas (new)**

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `AdoptBody` | `journal_id` | integer (min 1; max 2147483647) | yes |
| `BatchCreate` | `bank_account_code` | string (min length 0; max length 30) or null | no |
| `BatchCreate` | `bank_account_id` | integer (min 1; max 2147483647) or null | no |
| `BatchCreate` | `claim_ids` | array of integer (min 1; max 2147483647) or null | no |
| `BatchCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `BatchCreate` | `payment_date` | date | yes |
| `ClaimCreate` | `claim_date` | date or null | no |
| `ClaimCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `ClaimCreate` | `employee_id` | integer (min 1; max 2147483647) or null | no |
| `ClaimCreate` | `lines` | array of ClaimLineInput | no |
| `ClaimCreate` | `purpose` | string (min length 0; max length 200) | yes |
| `ClaimLineInput` | `amount_minor` | integer (min 1; max 10000000000000) or null | no |
| `ClaimLineInput` | `category_code` | string (min length 0; max length 30) or null | no |
| `ClaimLineInput` | `category_id` | integer (min 1; max 2147483647) or null | no |
| `ClaimLineInput` | `cost_centre_code` | string (min length 0; max length 30) or null | no |
| `ClaimLineInput` | `cost_centre_id` | integer (min 1; max 2147483647) or null | no |
| `ClaimLineInput` | `description` | string (min length 0; max length 200) | yes |
| `ClaimLineInput` | `expense_date` | date | yes |
| `ClaimLineInput` | `justification` | string (min length 0; max length 500) or null | no |
| `ClaimLineInput` | `miles_centi` | integer (min 1; max 10000000) or null | no |
| `ClaimLineInput` | `project_code` | string (min length 0; max length 30) or null | no |
| `ClaimLineInput` | `project_id` | integer (min 1; max 2147483647) or null | no |
| `ClaimLineInput` | `receipt_reference` | string (min length 0; max length 100) or null | no |
| `ClaimReject` | `reason` | string (min length 3; max length 500) | yes |
| `ClaimReject` | `stage` | string (one of `manager`, `finance`) | yes |
| `ClaimUpdate` | `lines` | array of ClaimLineInput or null | no |
| `ClaimUpdate` | `purpose` | string (min length 0; max length 200) or null | no |
| `ConvertBody` | `order_date` | date or null | no |
| `ConvertBody` | `supplier_code` | string (min length 0; max length 50) or null | no |
| `EmployeeCreate` | `annual_salary_minor` | integer (min 1; max 10000000000000) or null | no |
| `EmployeeCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `EmployeeCreate` | `cost_centre_id` | integer (min 1; max 2147483647) | yes |
| `EmployeeCreate` | `department_id` | integer (min 1; max 2147483647) or null | no |
| `EmployeeCreate` | `employment_type` | string (one of `permanent`, `fixed_term`) | yes |
| `EmployeeCreate` | `first_name` | string (min length 0; max length 100) | yes |
| `EmployeeCreate` | `job_title` | string (min length 0; max length 100) | yes |
| `EmployeeCreate` | `last_name` | string (min length 0; max length 100) | yes |
| `EmployeeCreate` | `line_manager_employee_id` | integer (min 1; max 2147483647) or null | no |
| `EmployeeCreate` | `pay_group` | string (min length 0; max length 30) | yes |
| `EmployeeCreate` | `salary_effective_from` | date or null | no |
| `EmployeeCreate` | `start_date` | date | yes |
| `EmployeeCreate` | `user_id` | integer (min 1; max 2147483647) or null | no |
| `EmployeeUpdate` | `cost_centre_id` | integer (min 1; max 2147483647) or null | no |
| `EmployeeUpdate` | `department_id` | integer (min 1; max 2147483647) or null | no |
| `EmployeeUpdate` | `employment_type` | string (one of `permanent`, `fixed_term`) or null | no |
| `EmployeeUpdate` | `first_name` | string (min length 0; max length 100) or null | no |
| `EmployeeUpdate` | `job_title` | string (min length 0; max length 100) or null | no |
| `EmployeeUpdate` | `last_name` | string (min length 0; max length 100) or null | no |
| `EmployeeUpdate` | `leave_date` | date or null | no |
| `EmployeeUpdate` | `line_manager_employee_id` | integer (min 1; max 2147483647) or null | no |
| `EmployeeUpdate` | `pay_group` | string (min length 0; max length 30) or null | no |
| `EmployeeUpdate` | `start_date` | date or null | no |
| `EmployeeUpdate` | `status` | string (one of `active`, `leaver`) or null | no |
| `EmployeeUpdate` | `user_id` | integer (min 1; max 2147483647) or null | no |
| `FinanceApproveBody` | `gl_date` | date or null | no |
| `OvertimeInput` | `employee_id` | integer (min 1; max 2147483647) or null | no |
| `OvertimeInput` | `employee_number` | string (min length 0; max length 30) or null | no |
| `OvertimeInput` | `overtime_hours_centi` | integer | yes |
| `RequisitionCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `RequisitionCreate` | `description` | string (min length 0; max length 500) or null | no |
| `RequisitionCreate` | `lines` | array of RequisitionLineInput | yes |
| `RequisitionCreate` | `needed_by` | date or null | no |
| `RequisitionCreate` | `requisition_date` | date or null | no |
| `RequisitionLineInput` | `account_code` | string (min length 0; max length 30) | yes |
| `RequisitionLineInput` | `description` | string (min length 0; max length 200) | yes |
| `RequisitionLineInput` | `project_code` | string (min length 0; max length 30) or null | no |
| `RequisitionLineInput` | `quantity_centi` | integer (min 1; max 10000000000) | yes |
| `RequisitionLineInput` | `suggested_supplier_code` | string (min length 0; max length 50) or null | no |
| `RequisitionLineInput` | `unit` | string (min length 0; max length 50) | yes |
| `RequisitionLineInput` | `unit_price_minor` | integer (min 1; max 10000000000000) | yes |
| `RequisitionUpdate` | `description` | string (min length 0; max length 500) or null | no |
| `RequisitionUpdate` | `lines` | array of RequisitionLineInput or null | no |
| `RequisitionUpdate` | `needed_by` | date or null | no |
| `RunCreate` | `bank_account_code` | string (min length 0; max length 30) or null | no |
| `RunCreate` | `bank_account_id` | integer (min 1; max 2147483647) or null | no |
| `RunCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `RunCreate` | `gl_date` | date | yes |
| `RunCreate` | `pay_date` | date | yes |
| `RunCreate` | `pay_group` | string (min length 0; max length 30) | yes |
| `RunCreate` | `pay_period_end` | date | yes |
| `RunCreate` | `pay_period_start` | date | yes |
| `RunCreate` | `rule_set_code` | string (min length 0; max length 30) or null | no |
| `RunCreate` | `run_number` | string (min length 0; max length 100) or null | no |
| `RunInputs` | `items` | array of OvertimeInput | yes |
| `SalaryChange` | `annual_salary_minor` | integer (min 1; max 10000000000000) | yes |
| `SalaryChange` | `effective_from` | date | yes |

**Response schemas (new)**

| Schema | Field | Type | Required |
|---|---|---|---|
| `Allocation` | `by_cost_centre` | array of AllocationByCostCentre | yes |
| `Allocation` | `by_project` | array of AllocationByProject | yes |
| `Allocation` | `difference_minor` | integer | yes |
| `Allocation` | `employer_cost_minor` | integer | yes |
| `Allocation` | `label` | string | yes |
| `Allocation` | `lines` | array of AllocationLine | yes |
| `Allocation` | `posted` | boolean | yes |
| `Allocation` | `run_id` | integer | yes |
| `Allocation` | `run_number` | string | yes |
| `Allocation` | `scope_warning` | string | yes |
| `Allocation` | `ties_to_employer_cost` | boolean | yes |
| `Allocation` | `total_minor` | integer | yes |
| `AllocationByCostCentre` | `amount_minor` | integer | yes |
| `AllocationByCostCentre` | `code` | string | yes |
| `AllocationByCostCentre` | `cost_centre_id` | integer | yes |
| `AllocationByProject` | `amount_minor` | integer | yes |
| `AllocationByProject` | `code` | string | yes |
| `AllocationByProject` | `project_id` | integer | yes |
| `AllocationLine` | `amount_minor` | integer | yes |
| `AllocationLine` | `cost_centre_code` | string | yes |
| `AllocationLine` | `cost_centre_id` | integer | yes |
| `AllocationLine` | `cost_centre_name` | string | yes |
| `AllocationLine` | `employee_id` | integer | yes |
| `AllocationLine` | `employee_number` | string | yes |
| `AllocationLine` | `project_code` | string or null | yes |
| `AllocationLine` | `project_id` | integer or null | yes |
| `AllocationLine` | `share` | string | yes |
| `AllocationShare` | `cost_centre` | DimensionRef | yes |
| `AllocationShare` | `effective_from` | date | yes |
| `AllocationShare` | `project` | DimensionRef or null | yes |
| `AllocationShare` | `share` | string | yes |
| `BalanceRow` | `claimed_minor` | integer | yes |
| `BalanceRow` | `difference_minor` | integer | yes |
| `BalanceRow` | `employee_name` | string or null | yes |
| `BalanceRow` | `employee_number` | string or null | yes |
| `BalanceRow` | `ledger_minor` | integer | yes |
| `BalanceRow` | `reimbursed_minor` | integer | yes |
| `BalanceRow` | `subledger_minor` | integer | yes |
| `Balances` | `account` | string | yes |
| `Balances` | `as_at` | date | yes |
| `Balances` | `company_id` | integer | yes |
| `Balances` | `currency_code` | string | yes |
| `Balances` | `difference_total_minor` | integer | yes |
| `Balances` | `ledger_total_minor` | integer | yes |
| `Balances` | `note` | string | yes |
| `Balances` | `rows` | array of BalanceRow | yes |
| `Balances` | `subledger_total_minor` | integer | yes |
| `Batch` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `Batch` | `approved_at` | date-time or null | yes |
| `Batch` | `approved_by` | UserRef or null | yes |
| `Batch` | `bank_account` | BatchBank | yes |
| `Batch` | `batch_number` | string | yes |
| `Batch` | `claim_count` | integer | yes |
| `Batch` | `claims` | array of BatchClaim | yes |
| `Batch` | `company_id` | integer | yes |
| `Batch` | `currency_code` | string | yes |
| `Batch` | `id` | integer | yes |
| `Batch` | `journal` | JournalLink or null | yes |
| `Batch` | `payment_date` | date | yes |
| `Batch` | `prepared_at` | date-time | yes |
| `Batch` | `prepared_by` | UserRef | yes |
| `Batch` | `rejected_at` | date-time or null | yes |
| `Batch` | `rejected_by` | UserRef or null | yes |
| `Batch` | `rejection_reason` | string or null | yes |
| `Batch` | `status` | string (one of `pending_approval`, `approved`, `rejected`) | yes |
| `Batch` | `total_minor` | integer | yes |
| `BatchBank` | `code` | string | yes |
| `BatchBank` | `gl_account_code` | string | yes |
| `BatchBank` | `id` | integer | yes |
| `BatchBank` | `name` | string | yes |
| `BatchClaim` | `claim_number` | string | yes |
| `BatchClaim` | `employee` | EmployeeRef | yes |
| `BatchClaim` | `id` | integer | yes |
| `BatchClaim` | `status` | string | yes |
| `BatchClaim` | `total_minor` | integer | yes |
| `BatchPage` | `items` | array of BatchSummary | yes |
| `BatchPage` | `total` | integer | yes |
| `BatchPage` | `unpaid_claims` | array of UnpaidClaim | yes |
| `BatchRef` | `batch_number` | string | yes |
| `BatchRef` | `id` | integer | yes |
| `BatchRef` | `status` | string | yes |
| `BatchSummary` | `allowed_actions` | array of string (one of `approve`, `reject`) | yes |
| `BatchSummary` | `bank_account` | BatchBank | yes |
| `BatchSummary` | `batch_number` | string | yes |
| `BatchSummary` | `claim_count` | integer | yes |
| `BatchSummary` | `company_id` | integer | yes |
| `BatchSummary` | `currency_code` | string | yes |
| `BatchSummary` | `id` | integer | yes |
| `BatchSummary` | `payment_date` | date | yes |
| `BatchSummary` | `prepared_at` | date-time | yes |
| `BatchSummary` | `prepared_by` | UserRef | yes |
| `BatchSummary` | `status` | string (one of `pending_approval`, `approved`, `rejected`) | yes |
| `BatchSummary` | `total_minor` | integer | yes |
| `Candidate` | `adoptable` | boolean | yes |
| `Candidate` | `blocks_posting` | boolean | yes |
| `Candidate` | `description` | string | yes |
| `Candidate` | `differences` | array of object | yes |
| `Candidate` | `gl_date` | date | yes |
| `Candidate` | `journal_id` | integer | yes |
| `Candidate` | `journal_number` | string or null | yes |
| `Candidate` | `lines` | array of JournalLineView | yes |
| `Candidate` | `reference` | string or null | yes |
| `CandidatePage` | `items` | array of Candidate | yes |
| `CandidatePage` | `net_pay_minor` | integer | yes |
| `CandidatePage` | `net_pay_preview` | JournalPreview or null | yes |
| `CandidatePage` | `run_id` | integer | yes |
| `CandidatePage` | `run_number` | string | yes |
| `CandidatePage` | `scope_warning` | string | yes |
| `CandidatePage` | `status` | string | yes |
| `CandidatePage` | `total` | integer | yes |
| `CategoryPage` | `items` | array of ExpenseCategory | yes |
| `CategoryPage` | `policy_label` | string | yes |
| `CategoryPage` | `total` | integer | yes |
| `Claim` | `allowed_actions` | array of string (one of `edit`, `submit`, `manager_approve`, `finance_approve`, `reject`) | yes |
| `Claim` | `approvals` | array of ClaimApprovalRow | yes |
| `Claim` | `approved_at` | date-time or null | yes |
| `Claim` | `claim_number` | string | yes |
| `Claim` | `claimant` | UserRef or null | yes |
| `Claim` | `company_id` | integer | yes |
| `Claim` | `created_by` | UserRef | yes |
| `Claim` | `currency_code` | string | yes |
| `Claim` | `employee` | EmployeeRef | yes |
| `Claim` | `finance_approver` | UserRef or null | yes |
| `Claim` | `id` | integer | yes |
| `Claim` | `journal` | JournalLink or null | yes |
| `Claim` | `line_count` | integer | yes |
| `Claim` | `line_manager` | EmployeeRef or null | yes |
| `Claim` | `lines` | array of ClaimLine | yes |
| `Claim` | `manager_approved_at` | date-time or null | yes |
| `Claim` | `manager_approver` | UserRef or null | yes |
| `Claim` | `over_policy_lines` | integer | yes |
| `Claim` | `policy_label` | string | yes |
| `Claim` | `project_actual_lines` | array of ProjectActualLine | yes |
| `Claim` | `purpose` | string | yes |
| `Claim` | `reimbursement_batch` | BatchRef or null | yes |
| `Claim` | `rejected_at` | date-time or null | yes |
| `Claim` | `rejected_by` | UserRef or null | yes |
| `Claim` | `rejection_reason` | string or null | yes |
| `Claim` | `status` | string (one of `draft`, `submitted`, `manager_approved`, `approved`, `rejected`, `paid`) | yes |
| `Claim` | `submitted_at` | date-time or null | yes |
| `Claim` | `total_minor` | integer | yes |
| `ClaimApprovalRow` | `at` | date-time | yes |
| `ClaimApprovalRow` | `by` | UserRef | yes |
| `ClaimApprovalRow` | `decision` | string (one of `approved`, `rejected`) | yes |
| `ClaimApprovalRow` | `reason` | string or null | yes |
| `ClaimApprovalRow` | `stage` | string (one of `manager`, `finance`) | yes |
| `ClaimLine` | `amount_minor` | integer | yes |
| `ClaimLine` | `category` | DimensionRef | yes |
| `ClaimLine` | `category_per` | string (one of `item`, `day`, `mile`) | yes |
| `ClaimLine` | `cost_centre` | DimensionRef | yes |
| `ClaimLine` | `description` | string | yes |
| `ClaimLine` | `expense_date` | date | yes |
| `ClaimLine` | `justification` | string or null | yes |
| `ClaimLine` | `line_number` | integer | yes |
| `ClaimLine` | `miles_centi` | integer or null | yes |
| `ClaimLine` | `over_policy` | boolean | yes |
| `ClaimLine` | `policy_limit_minor` | integer or null | yes |
| `ClaimLine` | `project` | DimensionRef or null | yes |
| `ClaimLine` | `receipt_reference` | string or null | yes |
| `ClaimPage` | `items` | array of ClaimSummary | yes |
| `ClaimPage` | `total` | integer | yes |
| `ClaimSummary` | `allowed_actions` | array of string (one of `edit`, `submit`, `manager_approve`, `finance_approve`, `reject`) | yes |
| `ClaimSummary` | `claim_number` | string | yes |
| `ClaimSummary` | `claimant` | UserRef or null | yes |
| `ClaimSummary` | `company_id` | integer | yes |
| `ClaimSummary` | `created_by` | UserRef | yes |
| `ClaimSummary` | `currency_code` | string | yes |
| `ClaimSummary` | `employee` | EmployeeRef | yes |
| `ClaimSummary` | `id` | integer | yes |
| `ClaimSummary` | `line_count` | integer | yes |
| `ClaimSummary` | `over_policy_lines` | integer | yes |
| `ClaimSummary` | `purpose` | string | yes |
| `ClaimSummary` | `reimbursement_batch` | BatchRef or null | yes |
| `ClaimSummary` | `status` | string (one of `draft`, `submitted`, `manager_approved`, `approved`, `rejected`, `paid`) | yes |
| `ClaimSummary` | `submitted_at` | date-time or null | yes |
| `ClaimSummary` | `total_minor` | integer | yes |
| `Components` | `allowances_minor` | integer or null | no |
| `Components` | `employee_nic_minor` | integer or null | no |
| `Components` | `employee_pension_minor` | integer or null | no |
| `Components` | `employer_cost_minor` | integer or null | no |
| `Components` | `employer_nic_minor` | integer or null | no |
| `Components` | `employer_pension_minor` | integer or null | no |
| `Components` | `gross_pay_minor` | integer or null | no |
| `Components` | `income_tax_minor` | integer or null | no |
| `Components` | `net_pay_minor` | integer or null | no |
| `Components` | `other_deductions_minor` | integer or null | no |
| `Components` | `overtime_minor` | integer or null | no |
| `Components` | `salary_minor` | integer or null | no |
| `ContingentLiability` | `amount_minor` | integer | yes |
| `ContingentLiability` | `currency_code` | string | yes |
| `ContingentLiability` | `dispute_reason` | string or null | yes |
| `ContingentLiability` | `hours_disputed` | string | yes |
| `ContingentLiability` | `recognition` | string (one of `disclosed_not_provided`) | yes |
| `ContingentLiability` | `standard` | string | yes |
| `ContingentLiability` | `statement` | string | yes |
| `ContractorRow` | `code` | string | yes |
| `ContractorRow` | `engagement_type` | string | yes |
| `ContractorRow` | `id` | integer | yes |
| `ContractorRow` | `is_active` | boolean | yes |
| `ContractorRow` | `name` | string | yes |
| `CostFlow` | `allowed_actions` | array of string (one of `approve`, `reject`, `self_bill`) | yes |
| `CostFlow` | `b_j1` | CostFlowJournal or null | yes |
| `CostFlow` | `b_j2` | CostFlowJournal or null | yes |
| `CostFlow` | `disputed` | CostFlowDisputed | yes |
| `CostFlow` | `figures` | CostFlowFigures | yes |
| `CostFlow` | `hours` | CostFlowHours | yes |
| `CostFlow` | `journals_referencing` | JournalsReferencing | yes |
| `CostFlow` | `links` | CostFlowLinks | yes |
| `CostFlow` | `note` | string | yes |
| `CostFlow` | `payment` | CostFlowPayment or null | yes |
| `CostFlow` | `project_actual` | CostFlowProjectActual | yes |
| `CostFlow` | `reconciliation` | CostFlowReconciliation | yes |
| `CostFlow` | `self_bill` | CostFlowSelfBill or null | yes |
| `CostFlow` | `timesheet` | CostFlowTimesheet | yes |
| `CostFlow` | `values` | CostFlowValues | yes |
| `CostFlowActualLine` | `account_code` | string or null | yes |
| `CostFlowActualLine` | `amount_minor` | integer | yes |
| `CostFlowActualLine` | `category` | string | yes |
| `CostFlowActualLine` | `counterparty_code` | string or null | yes |
| `CostFlowActualLine` | `description` | string | yes |
| `CostFlowActualLine` | `gl_date` | date or null | yes |
| `CostFlowActualLine` | `journal_id` | integer or null | yes |
| `CostFlowActualLine` | `journal_number` | string or null | yes |
| `CostFlowActualLine` | `line_number` | integer or null | yes |
| `CostFlowActualLine` | `project_code` | string | yes |
| `CostFlowActualLine` | `reference` | string or null | yes |
| `CostFlowActualLine` | `source` | string | yes |
| `CostFlowDisputed` | `accrual_2150_entries` | integer | yes |
| `CostFlowDisputed` | `contingent_liability` | ContingentLiability or null | yes |
| `CostFlowDisputed` | `has_no_books_effect` | boolean | yes |
| `CostFlowDisputed` | `paid_over_approved_minor` | integer | yes |
| `CostFlowDisputed` | `payable_2100_over_approved_minor` | integer | yes |
| `CostFlowDisputed` | `posted_5200_minor` | integer | yes |
| `CostFlowDisputed` | `posted_5200_over_approved_minor` | integer | yes |
| `CostFlowFigures` | `amount_paid_minor` | integer | yes |
| `CostFlowFigures` | `approved_hours_payable_minor` | integer | yes |
| `CostFlowFigures` | `contractor_balance_after_payment_minor` | integer or null | yes |
| `CostFlowFigures` | `disputed_value_not_posted_minor` | integer | yes |
| `CostFlowFigures` | `hours_approved` | string | yes |
| `CostFlowFigures` | `hours_disputed` | string | yes |
| `CostFlowFigures` | `hours_submitted` | string | yes |
| `CostFlowFigures` | `project_lct_subcontractor_cost_minor` | integer | yes |
| `CostFlowFigures` | `submitted_value_not_posted_minor` | integer | yes |
| `CostFlowFigures` | `timesheet_status` | string | yes |
| `CostFlowHours` | `approved` | string | yes |
| `CostFlowHours` | `approved_centi` | integer | yes |
| `CostFlowHours` | `disputed` | string | yes |
| `CostFlowHours` | `disputed_centi` | integer | yes |
| `CostFlowHours` | `submitted` | string | yes |
| `CostFlowHours` | `submitted_centi` | integer | yes |
| `CostFlowJournal` | `description` | string | yes |
| `CostFlowJournal` | `gl_date` | date | yes |
| `CostFlowJournal` | `journal_id` | integer | yes |
| `CostFlowJournal` | `journal_number` | string or null | yes |
| `CostFlowJournal` | `lines` | array of CostFlowJournalLine | yes |
| `CostFlowJournal` | `source` | string | yes |
| `CostFlowJournal` | `source_reference` | string or null | yes |
| `CostFlowJournal` | `status` | string | yes |
| `CostFlowJournal` | `total_credit_minor` | integer | yes |
| `CostFlowJournal` | `total_debit_minor` | integer | yes |
| `CostFlowJournalLine` | `account` | string | yes |
| `CostFlowJournalLine` | `bank_ref` | string or null | yes |
| `CostFlowJournalLine` | `counterparty_code` | string or null | yes |
| `CostFlowJournalLine` | `counterparty_type` | string or null | yes |
| `CostFlowJournalLine` | `currency_code` | string | yes |
| `CostFlowJournalLine` | `exchange_rate` | string | yes |
| `CostFlowJournalLine` | `functional_amount_minor` | integer | yes |
| `CostFlowJournalLine` | `line` | integer | yes |
| `CostFlowJournalLine` | `project` | string or null | yes |
| `CostFlowJournalLine` | `side` | string (one of `Dr`, `Cr`) | yes |
| `CostFlowJournalLine` | `transaction_amount_minor` | integer | yes |
| `CostFlowLink` | `id` | integer | yes |
| `CostFlowLink` | `number` | string or null | yes |
| `CostFlowLink` | `type` | string (one of `timesheet`, `supplier_invoice`, `journal`, `project`, `supplier_payment`) | yes |
| `CostFlowLinks` | `b_j1` | CostFlowLink or null | yes |
| `CostFlowLinks` | `b_j2` | CostFlowLink or null | yes |
| `CostFlowLinks` | `payment` | CostFlowLink or null | yes |
| `CostFlowLinks` | `project_actual_costs` | CostFlowLink or null | yes |
| `CostFlowLinks` | `self_bill` | CostFlowLink or null | yes |
| `CostFlowLinks` | `timesheet` | CostFlowLink | yes |
| `CostFlowPayment` | `amount_minor` | integer | yes |
| `CostFlowPayment` | `batch_number` | string or null | yes |
| `CostFlowPayment` | `batch_status` | string or null | yes |
| `CostFlowPayment` | `currency_code` | string | yes |
| `CostFlowPayment` | `id` | integer | yes |
| `CostFlowPayment` | `journal_id` | integer or null | yes |
| `CostFlowPayment` | `number` | string | yes |
| `CostFlowPayment` | `payment_date` | date or null | yes |
| `CostFlowProjectActual` | `as_at` | date | yes |
| `CostFlowProjectActual` | `category` | string or null | yes |
| `CostFlowProjectActual` | `from_this_timesheet_minor` | integer | yes |
| `CostFlowProjectActual` | `lines` | array of CostFlowActualLine | yes |
| `CostFlowProjectActual` | `project_code` | string | yes |
| `CostFlowReconciliation` | `amount_paid_minor` | integer or null | yes |
| `CostFlowReconciliation` | `approved_hours_x_rate_minor` | integer | yes |
| `CostFlowReconciliation` | `difference_minor` | integer | yes |
| `CostFlowReconciliation` | `journal_5200_line_minor` | integer or null | yes |
| `CostFlowReconciliation` | `missing` | array of string | yes |
| `CostFlowReconciliation` | `project_actual_from_timesheet_minor` | integer or null | yes |
| `CostFlowReconciliation` | `reconciled` | boolean | yes |
| `CostFlowReconciliation` | `self_bill_total_minor` | integer or null | yes |
| `CostFlowSelfBill` | `id` | integer | yes |
| `CostFlowSelfBill` | `invoice_date` | date | yes |
| `CostFlowSelfBill` | `journal_id` | integer or null | yes |
| `CostFlowSelfBill` | `number` | string | yes |
| `CostFlowSelfBill` | `status` | string | yes |
| `CostFlowSelfBill` | `total_minor` | integer | yes |
| `CostFlowTimesheet` | `approved_at` | date-time or null | yes |
| `CostFlowTimesheet` | `approved_by_user_id` | integer or null | yes |
| `CostFlowTimesheet` | `assignment_number` | string | yes |
| `CostFlowTimesheet` | `contractor_code` | string | yes |
| `CostFlowTimesheet` | `contractor_name` | string | yes |
| `CostFlowTimesheet` | `currency_code` | string | yes |
| `CostFlowTimesheet` | `dispute_reason` | string or null | yes |
| `CostFlowTimesheet` | `hourly_rate_minor` | integer | yes |
| `CostFlowTimesheet` | `id` | integer | yes |
| `CostFlowTimesheet` | `number` | string | yes |
| `CostFlowTimesheet` | `period_end` | date | yes |
| `CostFlowTimesheet` | `period_start` | date | yes |
| `CostFlowTimesheet` | `project_code` | string | yes |
| `CostFlowTimesheet` | `status` | string (one of `submitted`, `approved`, `partially_approved`, `rejected`) | yes |
| `CostFlowTimesheet` | `status_text` | string | yes |
| `CostFlowTimesheet` | `submitted_date` | date | yes |
| `CostFlowValues` | `approved_hours_payable_minor` | integer | yes |
| `CostFlowValues` | `disputed_value_not_posted_minor` | integer | yes |
| `CostFlowValues` | `submitted_value_not_posted_minor` | integer | yes |
| `Employee` | `allowed_actions` | array of string (one of `edit`, `change_salary`) | yes |
| `Employee` | `annual_salary_minor` | integer or null | yes |
| `Employee` | `company_id` | integer | yes |
| `Employee` | `cost_centre` | DimensionRef | yes |
| `Employee` | `currency_code` | string | yes |
| `Employee` | `department` | DimensionRef | yes |
| `Employee` | `employee_number` | string | yes |
| `Employee` | `employment_type` | string (one of `permanent`, `fixed_term`) | yes |
| `Employee` | `first_name` | string | yes |
| `Employee` | `full_name` | string | yes |
| `Employee` | `has_linked_user` | boolean | yes |
| `Employee` | `id` | integer | yes |
| `Employee` | `job_title` | string | yes |
| `Employee` | `last_name` | string | yes |
| `Employee` | `leave_date` | date or null | yes |
| `Employee` | `line_manager` | EmployeeRef or null | yes |
| `Employee` | `pay` | EmployeePay or null | yes |
| `Employee` | `pay_group` | string | yes |
| `Employee` | `pay_group_note` | string or null | yes |
| `Employee` | `pay_group_processed` | boolean | yes |
| `Employee` | `pay_visible` | boolean | yes |
| `Employee` | `scope_warning` | string or null | no |
| `Employee` | `start_date` | date | yes |
| `Employee` | `status` | string (one of `active`, `leaver`) | yes |
| `EmployeeCounts` | `active` | integer | yes |
| `EmployeeCounts` | `by_pay_group` | array of PayGroupRow | yes |
| `EmployeeCounts` | `leavers` | integer | yes |
| `EmployeeCounts` | `total` | integer | yes |
| `EmployeePage` | `items` | array of EmployeeSummary | yes |
| `EmployeePage` | `pay_visible` | boolean | yes |
| `EmployeePage` | `total` | integer | yes |
| `EmployeePay` | `allocation_label` | string | yes |
| `EmployeePay` | `allocations` | array of AllocationShare | yes |
| `EmployeePay` | `pay_elements` | array of PayElementRow | yes |
| `EmployeePay` | `payslips` | array of PayslipRef | yes |
| `EmployeePay` | `salary_history` | array of SalaryRow | yes |
| `EmployeeRef` | `employee_number` | string | yes |
| `EmployeeRef` | `full_name` | string | yes |
| `EmployeeRef` | `id` | integer | yes |
| `EmployeeRef` | `job_title` | string | yes |
| `EmployeeSummary` | `allowed_actions` | array of string (one of `edit`, `change_salary`) | yes |
| `EmployeeSummary` | `annual_salary_minor` | integer or null | yes |
| `EmployeeSummary` | `company_id` | integer | yes |
| `EmployeeSummary` | `cost_centre` | DimensionRef | yes |
| `EmployeeSummary` | `currency_code` | string | yes |
| `EmployeeSummary` | `department` | DimensionRef | yes |
| `EmployeeSummary` | `employee_number` | string | yes |
| `EmployeeSummary` | `employment_type` | string (one of `permanent`, `fixed_term`) | yes |
| `EmployeeSummary` | `first_name` | string | yes |
| `EmployeeSummary` | `full_name` | string | yes |
| `EmployeeSummary` | `has_linked_user` | boolean | yes |
| `EmployeeSummary` | `id` | integer | yes |
| `EmployeeSummary` | `job_title` | string | yes |
| `EmployeeSummary` | `last_name` | string | yes |
| `EmployeeSummary` | `leave_date` | date or null | yes |
| `EmployeeSummary` | `line_manager` | EmployeeRef or null | yes |
| `EmployeeSummary` | `pay_group` | string | yes |
| `EmployeeSummary` | `pay_group_note` | string or null | yes |
| `EmployeeSummary` | `pay_group_processed` | boolean | yes |
| `EmployeeSummary` | `pay_visible` | boolean | yes |
| `EmployeeSummary` | `start_date` | date | yes |
| `EmployeeSummary` | `status` | string (one of `active`, `leaver`) | yes |
| `ExpenseCategory` | `account_code` | string | yes |
| `ExpenseCategory` | `account_name` | string | yes |
| `ExpenseCategory` | `code` | string | yes |
| `ExpenseCategory` | `company_id` | integer | yes |
| `ExpenseCategory` | `id` | integer | yes |
| `ExpenseCategory` | `is_active` | boolean | yes |
| `ExpenseCategory` | `is_illustrative` | boolean | yes |
| `ExpenseCategory` | `mileage_rate_minor` | integer or null | yes |
| `ExpenseCategory` | `name` | string | yes |
| `ExpenseCategory` | `per` | string (one of `item`, `day`, `mile`) | yes |
| `ExpenseCategory` | `policy_limit_minor` | integer or null | yes |
| `Figures` | `allowances_minor` | integer | yes |
| `Figures` | `employer_nic_minor` | integer | yes |
| `Figures` | `employer_pension_minor` | integer | yes |
| `Figures` | `gross_pay_minor` | integer | yes |
| `Figures` | `net_pay_minor` | integer | yes |
| `Figures` | `net_wages_payable_after_payment_minor` | integer | yes |
| `Figures` | `overtime_minor` | integer | yes |
| `Figures` | `paye_and_nic_payable_minor` | integer | yes |
| `Figures` | `pension_payable_minor` | integer | yes |
| `Figures` | `total_employee_deductions_minor` | integer | yes |
| `Figures` | `total_employer_cost_minor` | integer | yes |
| `JournalLineView` | `account` | string | yes |
| `JournalLineView` | `dimensions` | object | yes |
| `JournalLineView` | `functional_amount_minor` | integer | yes |
| `JournalLineView` | `line` | integer | yes |
| `JournalLineView` | `rate` | string | yes |
| `JournalLineView` | `side` | string (one of `Dr`, `Cr`) | yes |
| `JournalLineView` | `txn_amount_minor` | integer | yes |
| `JournalLineView` | `txn_currency` | string | yes |
| `JournalPreview` | `company_id` | integer | yes |
| `JournalPreview` | `description` | string | yes |
| `JournalPreview` | `gl_date` | date | yes |
| `JournalPreview` | `lines` | array of JournalLineView | yes |
| `JournalPreview` | `run_number` | string | yes |
| `JournalPreview` | `source` | string | yes |
| `JournalPreview` | `totals` | JournalTotals | yes |
| `JournalTotals` | `cr_functional_minor` | integer | yes |
| `JournalTotals` | `dr_functional_minor` | integer | yes |
| `JournalsReferencing` | `count` | integer | yes |
| `JournalsReferencing` | `journal_ids` | array of integer | yes |
| `LastRejection` | `at` | date-time | yes |
| `LastRejection` | `by` | UserRef | yes |
| `LastRejection` | `reason` | string | yes |
| `Liabilities` | `accounts` | array of LiabilityAccount | yes |
| `Liabilities` | `as_at` | date | yes |
| `Liabilities` | `company_id` | integer | yes |
| `Liabilities` | `currency_code` | string | yes |
| `Liabilities` | `loans` | LoanRegister | yes |
| `Liabilities` | `note` | string | yes |
| `Liabilities` | `runs` | array of LiabilityRun | yes |
| `Liabilities` | `scope_warning` | string or null | yes |
| `LiabilityAccount` | `account` | string | yes |
| `LiabilityAccount` | `difference_minor` | integer | yes |
| `LiabilityAccount` | `ledger_minor` | integer | yes |
| `LiabilityAccount` | `name` | string | yes |
| `LiabilityAccount` | `subledger_minor` | integer | yes |
| `LiabilityRun` | `gl_date` | date | yes |
| `LiabilityRun` | `net_wages_minor` | integer | yes |
| `LiabilityRun` | `net_wages_paid_minor` | integer | yes |
| `LiabilityRun` | `net_wages_unpaid_minor` | integer | yes |
| `LiabilityRun` | `paye_nic_minor` | integer | yes |
| `LiabilityRun` | `pension_minor` | integer | yes |
| `LiabilityRun` | `run_id` | integer | yes |
| `LiabilityRun` | `run_number` | string | yes |
| `LiabilityRun` | `status` | string | yes |
| `Loan` | `balance_bf_minor` | integer | yes |
| `Loan` | `balance_minor` | integer | yes |
| `Loan` | `bf_date` | date | yes |
| `Loan` | `description` | string | yes |
| `Loan` | `employee_id` | integer | yes |
| `Loan` | `employee_number` | string | yes |
| `Loan` | `loan_id` | integer | yes |
| `Loan` | `repaid_minor` | integer | yes |
| `Loan` | `repayments` | array of LoanRepayment | yes |
| `LoanRegister` | `as_at` | date | yes |
| `LoanRegister` | `company_id` | integer | yes |
| `LoanRegister` | `currency_code` | string | yes |
| `LoanRegister` | `difference_minor` | integer | yes |
| `LoanRegister` | `ledger_1190_minor` | integer | yes |
| `LoanRegister` | `loans` | array of Loan | yes |
| `LoanRegister` | `scope_warning` | string or null | yes |
| `LoanRegister` | `total_balance_minor` | integer | yes |
| `LoanRepayment` | `amount_minor` | integer | yes |
| `LoanRepayment` | `gl_date` | date | yes |
| `LoanRepayment` | `run_id` | integer | yes |
| `LoanRepayment` | `run_number` | string | yes |
| `PayElementRow` | `account_code` | string | yes |
| `PayElementRow` | `effective_from` | date | yes |
| `PayElementRow` | `effective_to` | date or null | yes |
| `PayElementRow` | `employee_loan_id` | integer or null | yes |
| `PayElementRow` | `id` | integer | yes |
| `PayElementRow` | `kind` | string (one of `allowance`, `post_tax_deduction`) | yes |
| `PayElementRow` | `monthly_minor` | integer | yes |
| `PayElementRow` | `name` | string | yes |
| `PayGroupRow` | `employees` | integer | yes |
| `PayGroupRow` | `note` | string | yes |
| `PayGroupRow` | `pay_group` | string | yes |
| `PayGroupRow` | `processed_in_demo` | boolean | yes |
| `Payslip` | `components` | Components | yes |
| `Payslip` | `cost_centre_id` | integer | yes |
| `Payslip` | `employee_id` | integer | yes |
| `Payslip` | `employee_name` | string | yes |
| `Payslip` | `employee_number` | string | yes |
| `Payslip` | `job_title` | string | yes |
| `Payslip` | `overtime_hours_centi` | integer | yes |
| `Payslip` | `run_id` | integer | yes |
| `Payslip` | `run_number` | string | yes |
| `Payslip` | `scope_warning` | string | yes |
| `PayslipDetail` | `components` | Components | yes |
| `PayslipDetail` | `cost_centre` | DimensionRef | yes |
| `PayslipDetail` | `cost_centre_id` | integer | yes |
| `PayslipDetail` | `currency_code` | string | yes |
| `PayslipDetail` | `employee_id` | integer | yes |
| `PayslipDetail` | `employee_name` | string | yes |
| `PayslipDetail` | `employee_number` | string | yes |
| `PayslipDetail` | `job_title` | string | yes |
| `PayslipDetail` | `overtime_hours_centi` | integer | yes |
| `PayslipDetail` | `pay_date` | date | yes |
| `PayslipDetail` | `pay_period_end` | date | yes |
| `PayslipDetail` | `pay_period_start` | date | yes |
| `PayslipDetail` | `run_id` | integer | yes |
| `PayslipDetail` | `run_number` | string | yes |
| `PayslipDetail` | `run_status` | string | yes |
| `PayslipDetail` | `scope_warning` | string | yes |
| `PayslipRef` | `pay_date` | date | yes |
| `PayslipRef` | `run_id` | integer | yes |
| `PayslipRef` | `run_number` | string | yes |
| `PayslipRef` | `status` | string | yes |
| `ProjectActualLine` | `account_code` | string or null | yes |
| `ProjectActualLine` | `amount_minor` | integer | yes |
| `ProjectActualLine` | `category` | string | yes |
| `ProjectActualLine` | `counterparty_code` | string or null | yes |
| `ProjectActualLine` | `description` | string | yes |
| `ProjectActualLine` | `gl_date` | date or null | yes |
| `ProjectActualLine` | `journal_id` | integer or null | yes |
| `ProjectActualLine` | `journal_number` | string or null | yes |
| `ProjectActualLine` | `line_number` | integer or null | yes |
| `ProjectActualLine` | `project_code` | string | yes |
| `ProjectActualLine` | `reference` | string or null | yes |
| `ProjectActualLine` | `source` | string | yes |
| `Requisition` | `allowed_actions` | array of string (one of `edit`, `submit`, `approve`, `reject`, `convert`) | yes |
| `Requisition` | `approved_at` | date-time or null | yes |
| `Requisition` | `approved_by` | UserRef or null | yes |
| `Requisition` | `company_id` | integer | yes |
| `Requisition` | `converted_at` | date-time or null | yes |
| `Requisition` | `converted_by` | UserRef or null | yes |
| `Requisition` | `created_at` | date-time | yes |
| `Requisition` | `currency_code` | string | yes |
| `Requisition` | `description` | string or null | yes |
| `Requisition` | `id` | integer | yes |
| `Requisition` | `lines` | array of RequisitionLine | yes |
| `Requisition` | `needed_by` | date or null | yes |
| `Requisition` | `purchase_order` | DocRef or null | yes |
| `Requisition` | `rejected_at` | date-time or null | yes |
| `Requisition` | `rejected_by` | UserRef or null | yes |
| `Requisition` | `rejection_reason` | string or null | yes |
| `Requisition` | `requested_by` | UserRef | yes |
| `Requisition` | `requisition_number` | string | yes |
| `Requisition` | `status` | string (one of `draft`, `pending_approval`, `approved`, `rejected`, `converted`, `cancelled`) | yes |
| `Requisition` | `submitted_at` | date-time or null | yes |
| `Requisition` | `total_minor` | integer | yes |
| `RequisitionLine` | `account` | DimensionRef | yes |
| `RequisitionLine` | `amount_minor` | integer | yes |
| `RequisitionLine` | `description` | string | yes |
| `RequisitionLine` | `line_number` | integer | yes |
| `RequisitionLine` | `project` | DimensionRef or null | yes |
| `RequisitionLine` | `quantity` | string | yes |
| `RequisitionLine` | `quantity_centi` | integer | yes |
| `RequisitionLine` | `suggested_supplier` | DimensionRef or null | yes |
| `RequisitionLine` | `unit` | string | yes |
| `RequisitionLine` | `unit_price_minor` | integer | yes |
| `RequisitionPage` | `items` | array of RequisitionSummary | yes |
| `RequisitionPage` | `total` | integer | yes |
| `RequisitionSummary` | `allowed_actions` | array of string (one of `edit`, `submit`, `approve`, `reject`, `convert`) | yes |
| `RequisitionSummary` | `company_id` | integer | yes |
| `RequisitionSummary` | `created_at` | date-time | yes |
| `RequisitionSummary` | `currency_code` | string | yes |
| `RequisitionSummary` | `description` | string or null | yes |
| `RequisitionSummary` | `id` | integer | yes |
| `RequisitionSummary` | `needed_by` | date or null | yes |
| `RequisitionSummary` | `purchase_order` | DocRef or null | yes |
| `RequisitionSummary` | `requested_by` | UserRef | yes |
| `RequisitionSummary` | `requisition_number` | string | yes |
| `RequisitionSummary` | `status` | string (one of `draft`, `pending_approval`, `approved`, `rejected`, `converted`, `cancelled`) | yes |
| `RequisitionSummary` | `total_minor` | integer | yes |
| `RuleSet` | `code` | string | yes |
| `RuleSet` | `company_id` | integer | yes |
| `RuleSet` | `effective_from` | date | yes |
| `RuleSet` | `employee_nic_pct` | string | yes |
| `RuleSet` | `employee_nic_threshold_minor` | integer | yes |
| `RuleSet` | `employee_pension_pct` | string | yes |
| `RuleSet` | `employer_nic_pct` | string | yes |
| `RuleSet` | `employer_nic_threshold_minor` | integer | yes |
| `RuleSet` | `employer_pension_pct` | string | yes |
| `RuleSet` | `hours_divisor` | integer | yes |
| `RuleSet` | `id` | integer | yes |
| `RuleSet` | `in_use` | boolean | yes |
| `RuleSet` | `income_tax_pct` | string | yes |
| `RuleSet` | `income_tax_threshold_minor` | integer | yes |
| `RuleSet` | `is_illustrative` | boolean | yes |
| `RuleSet` | `label` | string | yes |
| `RuleSet` | `overtime_multiplier` | string | yes |
| `RuleSet` | `scope_warning` | string | yes |
| `RuleSetPage` | `items` | array of RuleSet | yes |
| `RuleSetPage` | `scope_warning` | string or null | yes |
| `RuleSetPage` | `total` | integer | yes |
| `Run` | `adopted_by` | UserRef or null | yes |
| `Run` | `allocation` | Allocation | yes |
| `Run` | `allowed_actions` | array of string (one of `set_inputs`, `calculate`, `submit`, `approve`, `reject`, `pay`, `adopt_net_pay`) | yes |
| `Run` | `approved_by` | UserRef or null | yes |
| `Run` | `bank_account` | app__schemas__payroll__BankAccountRef | yes |
| `Run` | `company_id` | integer | yes |
| `Run` | `currency_code` | string | yes |
| `Run` | `employee_count` | integer | yes |
| `Run` | `figures` | Figures | yes |
| `Run` | `figures_as_at` | date | yes |
| `Run` | `gl_date` | date | yes |
| `Run` | `id` | integer | yes |
| `Run` | `journal` | JournalLink or null | yes |
| `Run` | `journal_preview` | JournalPreview or null | yes |
| `Run` | `last_rejection` | LastRejection or null | yes |
| `Run` | `loan_repayments` | array of object | yes |
| `Run` | `net_pay_candidates` | array of Candidate | yes |
| `Run` | `net_pay_journal` | JournalLink or null | yes |
| `Run` | `net_pay_mode` | string (one of `posted`, `adopted`) or null | yes |
| `Run` | `net_pay_preview` | JournalPreview or null | yes |
| `Run` | `pay_date` | date | yes |
| `Run` | `pay_group` | string | yes |
| `Run` | `pay_period_end` | date | yes |
| `Run` | `pay_period_start` | date | yes |
| `Run` | `payslips` | array of Payslip | yes |
| `Run` | `period_id` | integer | yes |
| `Run` | `prepared_by` | UserRef | yes |
| `Run` | `rule_set` | RuleSet | yes |
| `Run` | `rule_set_code` | string | yes |
| `Run` | `run_number` | string | yes |
| `Run` | `scope_warning` | string | yes |
| `Run` | `status` | string (one of `draft`, `calculated`, `pending_approval`, `approved`, `paid`) | yes |
| `Run` | `submitted_by` | UserRef or null | yes |
| `Run` | `total_employer_cost_minor` | integer | yes |
| `Run` | `total_net_pay_minor` | integer | yes |
| `Run` | `totals` | Totals | yes |
| `RunPage` | `items` | array of RunSummary | yes |
| `RunPage` | `total` | integer | yes |
| `RunSummary` | `allowed_actions` | array of string (one of `set_inputs`, `calculate`, `submit`, `approve`, `reject`, `pay`, `adopt_net_pay`) | yes |
| `RunSummary` | `company_id` | integer | yes |
| `RunSummary` | `currency_code` | string | yes |
| `RunSummary` | `employee_count` | integer | yes |
| `RunSummary` | `gl_date` | date | yes |
| `RunSummary` | `id` | integer | yes |
| `RunSummary` | `pay_date` | date | yes |
| `RunSummary` | `pay_group` | string | yes |
| `RunSummary` | `pay_period_end` | date | yes |
| `RunSummary` | `pay_period_start` | date | yes |
| `RunSummary` | `rule_set_code` | string | yes |
| `RunSummary` | `run_number` | string | yes |
| `RunSummary` | `scope_warning` | string | yes |
| `RunSummary` | `status` | string (one of `draft`, `calculated`, `pending_approval`, `approved`, `paid`) | yes |
| `RunSummary` | `total_employer_cost_minor` | integer | yes |
| `RunSummary` | `total_net_pay_minor` | integer | yes |
| `SalaryRow` | `annual_salary_minor` | integer | yes |
| `SalaryRow` | `effective_from` | date | yes |
| `SalaryRow` | `id` | integer | yes |
| `Totals` | `allowances_minor` | integer | yes |
| `Totals` | `employee_nic_minor` | integer | yes |
| `Totals` | `employee_pension_minor` | integer | yes |
| `Totals` | `employer_cost_minor` | integer | yes |
| `Totals` | `employer_nic_minor` | integer | yes |
| `Totals` | `employer_pension_minor` | integer | yes |
| `Totals` | `gross_pay_minor` | integer | yes |
| `Totals` | `income_tax_minor` | integer | yes |
| `Totals` | `net_pay_minor` | integer | yes |
| `Totals` | `other_deductions_minor` | integer | yes |
| `Totals` | `overtime_minor` | integer | yes |
| `Totals` | `salary_minor` | integer | yes |
| `UnpaidClaim` | `claim_number` | string | yes |
| `UnpaidClaim` | `employee` | EmployeeRef | yes |
| `UnpaidClaim` | `id` | integer | yes |
| `UnpaidClaim` | `total_minor` | integer | yes |
| `Workforce` | `company_id` | integer | yes |
| `Workforce` | `contractors` | app__schemas__workforce__ContractorSummary or null | yes |
| `Workforce` | `employees` | EmployeeCounts | yes |
| `Workforce` | `note` | string | yes |
| `app__schemas__bank__BankAccountRef` | `code` | string | yes |
| `app__schemas__bank__BankAccountRef` | `currency_code` | string | yes |
| `app__schemas__bank__BankAccountRef` | `gl_account` | GlAccountRef | yes |
| `app__schemas__bank__BankAccountRef` | `id` | integer | yes |
| `app__schemas__bank__BankAccountRef` | `name` | string | yes |
| `app__schemas__parties__ContractorSummary` | `allowed_actions` | array of string (one of `edit`) | yes |
| `app__schemas__parties__ContractorSummary` | `code` | string | yes |
| `app__schemas__parties__ContractorSummary` | `company_id` | integer | yes |
| `app__schemas__parties__ContractorSummary` | `contact_name` | string or null | yes |
| `app__schemas__parties__ContractorSummary` | `created_at` | date-time | yes |
| `app__schemas__parties__ContractorSummary` | `currency_code` | string | yes |
| `app__schemas__parties__ContractorSummary` | `engagement_type` | string (one of `limited_company`, `umbrella`, `sole_trader`) | yes |
| `app__schemas__parties__ContractorSummary` | `id` | integer | yes |
| `app__schemas__parties__ContractorSummary` | `is_active` | boolean | yes |
| `app__schemas__parties__ContractorSummary` | `name` | string | yes |
| `app__schemas__parties__ContractorSummary` | `payment_terms_days` | integer | yes |
| `app__schemas__parties__ContractorSummary` | `updated_at` | date-time | yes |
| `app__schemas__payroll__BankAccountRef` | `code` | string | yes |
| `app__schemas__payroll__BankAccountRef` | `gl_account_code` | string | yes |
| `app__schemas__payroll__BankAccountRef` | `id` | integer | yes |
| `app__schemas__payroll__BankAccountRef` | `name` | string | yes |
| `app__schemas__workforce__ContractorSummary` | `active` | integer | yes |
| `app__schemas__workforce__ContractorSummary` | `items` | array of ContractorRow | yes |
| `app__schemas__workforce__ContractorSummary` | `total` | integer | yes |

**Fields added to existing response schemas** (see 22.9): `ApprovalItem.type` gains `payroll_run`, `expense_claim`, `expense_reimbursement` and `purchase_requisition`, and `ApprovalItem.action` gains `manager_approve` and `finance_approve`; `Journal.source` and `JournalSummary.source` gain `payroll`, `expense_claim` and `expense_reimbursement`; `JournalLine.counterparty_type` gains `employee`; `SourceDocument.type` gains `payroll_run`, `expense_claim` and `expense_reimbursement`. No existing field is removed or renamed.

### 22.4 Employees and the workforce overview

Employees are master data owned by HR/Payroll. **Creating and editing an employee and changing a salary are API-only on Day 7: no screen does it** (the employee pages are read-only). `GET /employees/me` is the caller's own record, read by the self-service screen `/payroll/my-pay`. Salaries and payslips are visible only to `payroll.read` holders and to the employee for their own record. Contractors stay Day 3's records; the workforce view lists them beside employees.

#### GET /api/v1/employees

- **Method:** GET. Success status: 200.
- **Purpose:** List employees. Employees of one company, by employee number (needs `workforce.employees.read` there). `q` matches the number, name or job title. Pay fields (`annual_salary_minor`) are null unless the caller holds `payroll.read` (`pay_visible`): project managers and project accountants see name, role and cost centre only. 250 employees are seeded; only pay groups with a payroll run are processed in the demo (`pay_group_processed`).
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `q`: string (max length 100) or null; `status`: string (one of `active`, `leaver`) or null; `pay_group`: string (max length 30) or null; `limit`: integer (min 1; max 200) (default 50); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `EmployeePage`.
- **Validation:** `company_id` required; `q` (search the number, name or job title), `status` (`active` or `leaver`), `pay_group` (up to 30 characters); `limit` 1 to 200 (default 50), `offset` from 0.
- **Permissions:** `workforce.employees.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `HR_PAYROLL`, `AUDITOR`; `PROJECT_MANAGER` and `PROJECT_ACCOUNTANT` see name, role and cost centre only). Pay fields (`annual_salary_minor`) are `null` unless the caller also holds `payroll.read` (`pay_visible`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `employees`, `employee_salaries`, `departments`, `cost_centres`, `payroll_runs` (to flag the pay groups that have a run).
- **Audit effects:** None.

#### POST /api/v1/employees

- **Method:** POST. Success status: 201.
- **Purpose:** Create an employee. Needs `workforce.employees.manage`. The number `EMP-{CC}-{NNNN}` is the next in the company's series. The cost centre must be the company's (the department is the cost centre's). An optional initial salary is dated `salary_effective_from` (default the start date). Audited.
- **Request schema:** Body: `EmployeeCreate` (section 22.3).
- **Response schema:** 201 `Employee`.
- **Validation:** Body `EmployeeCreate` (22.3). The cost centre must be the company's (422 `invalid_cost_centre`); the department is the cost centre's; a line manager must be an employee of the company and not the employee (422 `invalid_line_manager`); a linked user must exist (422 `invalid_user`) and not already be linked to another employee (409 `user_already_linked`); `salary_effective_from` needs `annual_salary_minor` (422 `salary_required`; default the start date); text fields not blank (422 `invalid_text`). The number `EMP-{CC}-{NNNN}` is the next in the company's series.
- **Permissions:** `workforce.employees.manage` in the company's company (`HR_PAYROLL`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `user_already_linked`; 422 `invalid_cost_centre`, `invalid_line_manager`, `invalid_user`, `salary_required`, `invalid_text`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `employees` row (status `active`) and, when a salary is given, one `employee_salaries` row. The database CHECKs and triggers of `DATABASE_DESIGN.md` 13.4 apply (cost centre and manager in the company, number format).
- **Audit effects:** `employee.created`, `detail_json` `{employee_number, salary_set}`.

#### GET /api/v1/employees/me

- **Method:** GET. Success status: 200.
- **Purpose:** Get my own employee record. The caller's own linked employee in the company, same shape as `GET /employees/{id}` (own pay, salary history and payslips included). Needs no workforce permission, only access to the company; 404 `not_found` when the caller has no linked employee there or the company is inaccessible. Never returns anyone else's record.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Employee`.
- **Validation:** `company_id` required (422 without it).
- **Permissions:** Access to the company only: no workforce permission is needed (a user with the role `EMPLOYEE` can call it). It returns the caller's own linked employee and never anyone else's.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (declared by the shared protected-route responses; this route itself returns 404, never 403, when the caller has no linked employee); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: as `GET /employees/{employee_id}` (`employees`, `employee_salaries`, `employee_pay_elements`, `employee_loans`, `employee_cost_allocations`, `payroll_runs`, `payroll_employees`). 404 `not_found` when the caller has no linked employee in the company or the company is inaccessible. The `id` it returns is the one to use for `GET /payslips/{run_id}/{employee_id}`; the self-service screen `/payroll/my-pay` reads it.
- **Audit effects:** None.

#### GET /api/v1/employees/{employee_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Get an employee. Needs `workforce.employees.read`, or the employee is the caller's own record. `pay` (salary history, standard pay elements, memo allocation shares, payslips of approved and paid runs) is null unless the caller holds `payroll.read` or it is their own record.
- **Request schema:** Path: `employee_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Employee`.
- **Validation:** Path id only.
- **Permissions:** `workforce.employees.read` in the company, or the employee is the caller's own record (their linked employee). `pay` (salary history, standard pay elements, memo allocation shares, payslips of approved and paid runs) is `null` unless the caller holds `payroll.read` or it is their own record; **when `pay` is present the response also carries `scope_warning`, verbatim from the stored rule set, and it is `null` when pay is hidden** (the same holds for `GET /employees/me` and the write responses).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `employees`, `employee_salaries`, `employee_pay_elements`, `employee_loans`, `employee_cost_allocations`, `payroll_runs`, `payroll_employees`.
- **Audit effects:** None.

#### PUT /api/v1/employees/{employee_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Edit an employee. Needs `workforce.employees.manage`. Only the fields sent change; the salary changes through `POST /employees/{id}/salary`. A leaver needs a leave date. Audited.
- **Request schema:** Body: `EmployeeUpdate` (section 22.3). Path: `employee_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Employee`.
- **Validation:** Body `EmployeeUpdate` (22.3): only the fields sent change; a non-nullable field sent as `null` is 422 `invalid_field`; a leaver needs a leave date (422 `leave_date_required`) not before the start date (422 `invalid_date`); the cost centre, line manager and linked user are checked as on create. The salary does not change here (`POST /employees/{id}/salary`); the number and company never change (trigger).
- **Permissions:** `workforce.employees.manage` in the employee's company (`HR_PAYROLL`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `user_already_linked`; 422 `invalid_field`, `leave_date_required`, `invalid_date`, `invalid_cost_centre`, `invalid_line_manager`, `invalid_user`, `invalid_text`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Updates the `employees` row.
- **Audit effects:** `employee.updated`, `detail_json` `{employee_number, changed}` (the names of the changed fields).

#### POST /api/v1/employees/{employee_id}/salary

- **Method:** POST. Success status: 201.
- **Purpose:** Change an employee's salary. Needs `workforce.employees.manage`. Adds a salary history row (insert-only) from `effective_from`; 409 `salary_exists` for a date already used. Audited with the old and new annual salary.
- **Request schema:** Body: `SalaryChange` (section 22.3). Path: `employee_id`: integer (min 1; max 2147483647).
- **Response schema:** 201 `Employee`.
- **Validation:** Body `SalaryChange` (22.3): `annual_salary_minor` above 0 and `effective_from`. A date already holding a salary is 409 `salary_exists`; only an active employee's salary can change (409 `invalid_status`).
- **Permissions:** `workforce.employees.manage` in the employee's company (`HR_PAYROLL`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `salary_exists`, `invalid_status`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `employee_salaries` row (the history is insert-only: triggers refuse every UPDATE and DELETE).
- **Audit effects:** `employee.salary_changed`, `detail_json` `{employee_number, from_minor, to_minor, effective_from}`.

#### GET /api/v1/payroll-rule-sets

- **Method:** GET. Success status: 200.
- **Purpose:** Payroll rule sets. The stored, illustrative (not HMRC) rule sets of the company, read-only: the engine reads these, never constants. Needs `payroll.read`.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `RuleSetPage`.
- **Validation:** `company_id` required.
- **Permissions:** `payroll.read` in the company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `payroll_rule_sets`, `payroll_runs` (to say whether a rule set is in use). The rule set is read-only in the API and the UI: there is no endpoint to create or change one, and a used rule set is immutable by trigger.
- **Audit effects:** None.

#### GET /api/v1/workforce

- **Method:** GET. Success status: 200.
- **Purpose:** Workforce overview. Employees (counts, pay groups and whether each is processed in the demo) and contractors (Day 3 records; null without `contractors.read`) side by side. Needs `workforce.employees.read`.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Workforce`.
- **Validation:** `company_id` required.
- **Permissions:** `workforce.employees.read` in the company. The contractor block is `null` unless the caller also holds `contractors.read` there.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `employees`, `payroll_runs`, `contractors`. Employees are counted by pay group with a note saying whether the group is processed in the demonstration ledger (only `UK-MONTHLY-DEMO`, the three scenario-G employees, is); contractors are the Day 3 records.
- **Audit effects:** None.

### 22.5 Payroll runs, payslips, liabilities and loans (scenario G)

**Every response that shows a figure carries `scope_warning`, verbatim from the stored rule set** (the scenario-G wording, 22.1).

#### GET /api/v1/employee-loans

- **Method:** GET. Success status: 200.
- **Purpose:** Employee loans register. Loans brought forward, repayments from approved and paid runs, balances and the total against the 1190 ledger balance at `as_at`. Needs `payroll.read`. Every response that shows a figure carries `scope_warning`, verbatim from the stored rule set: statutory payroll is outside the validated scope; the rules are illustrative.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `as_at`: date or null.
- **Response schema:** 200 `LoanRegister`.
- **Validation:** `company_id` required; `as_at` (YYYY-MM-DD only, default the demonstration date).
- **Permissions:** `payroll.read` in the company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `employee_loans`, `employee_pay_elements`, `payroll_runs`, `payroll_components`, `ledger_entries`. The loan brought forward, repayments from approved and paid runs, the balance, the total and the 1190 ledger balance at `as_at` with the difference.
- **Audit effects:** None.

#### GET /api/v1/payroll-liabilities

- **Method:** GET. Success status: 200.
- **Purpose:** Payroll liabilities. PAYE and NIC (2210), pension (2220), net wages (2230) and employee loans (1190) at `as_at` from the payroll sub-ledger against the ledger, with the difference (0 for the bar data), per run and the loans register. Settlement to HMRC and the pension provider is not built. Needs `payroll.read`. Every response that shows a figure carries `scope_warning`, verbatim from the stored rule set: statutory payroll is outside the validated scope; the rules are illustrative.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `as_at`: date or null.
- **Response schema:** 200 `Liabilities`.
- **Validation:** `company_id` required; `as_at` (YYYY-MM-DD only, default the demonstration date).
- **Permissions:** `payroll.read` in the company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `payroll_runs`, `payroll_components`, `employee_loans`, `ledger_entries`. PAYE and NIC (2210), pension (2220), net wages (2230) and employee loans (1190) at `as_at` from the payroll sub-ledger against the ledger, with the difference (0 for the bar data), per run, plus the loans register. Settlement of 2210 and 2220 (the November payments) is not built.
- **Audit effects:** None.

#### GET /api/v1/payroll-runs

- **Method:** GET. Success status: 200.
- **Purpose:** List payroll runs. Runs of the company, newest period first, `{items, total}`. Needs `payroll.read`. Every response that shows a figure carries `scope_warning`, verbatim from the stored rule set: statutory payroll is outside the validated scope; the rules are illustrative.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `status`: string (one of `draft`, `calculated`, `pending_approval`, `approved`, `paid`) or null; `limit`: integer (min 1; max 200) (default 50); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `RunPage`.
- **Validation:** `company_id` required; `status` (`draft`, `calculated`, `pending_approval`, `approved`, `paid`); `limit` 1 to 200 (default 50), `offset`.
- **Permissions:** `payroll.read` in the run's company (`GROUP_FD`, `FD`, `FC`, `HR_PAYROLL`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `payroll_runs`, `payroll_rule_sets`, `companies`.
- **Audit effects:** None.

#### POST /api/v1/payroll-runs

- **Method:** POST. Success status: 201.
- **Purpose:** Create a payroll run. Needs `payroll.prepare`. Company, pay group, pay period, pay date, GL date in an OPEN period (409 `period_not_open`) and the pay-from bank account (`bank_account_id` or `bank_account_code`, BA-UK-GBP-01 style). Every eligible employee of the pay group joins with 0 overtime hours. One live run per company, pay group and period (409 `run_exists`); no rule set in force is 422 `no_rule_set`. Status `draft`.
- **Request schema:** Body: `RunCreate` (section 22.3).
- **Response schema:** 201 `Run`.
- **Validation:** Body `RunCreate` (22.3). The pay period must not end before it starts (422 `invalid_period`); the GL date must be in an OPEN period of the company (409 `period_not_open`); the bank account (`bank_account_id` or `bank_account_code`) must belong to the company and be in its currency (422 `invalid_bank_account`); one live (not rejected) run per company, pay group and period (409 `run_exists`, with the existing run in the body); a given `run_number` must be unused (409 `run_number_exists`; default `PAYROLL-{CC}-{YYYY}-{MM}`); the stored rule set in force at the period end (422 `no_rule_set`); at least one active employee in the pay group (422 `no_employees`). Every eligible employee (active in the company and pay group, started by the period end, not left before the period start) joins with 0 overtime hours.
- **Permissions:** `payroll.prepare` in the run's company (`HR_PAYROLL`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `period_not_open`, `run_exists`, `run_number_exists`; 422 `invalid_period`, `invalid_bank_account`, `no_rule_set`, `no_employees`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `payroll_runs` row (`draft`, with the period of the GL date and the rule set) and one `payroll_employees` row per eligible employee. Posts nothing.
- **Audit effects:** `payroll_run.created`, `detail_json` `{run_number, pay_group, employees, rule_set}`.

#### GET /api/v1/payroll-runs/{run_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Get a payroll run. Totals and `figures` (scenario-G key names), per-employee payslip components, the journal preview (before approval) or the posted journal link, the net pay journal (posted by the run or an adopted stand-in) and, once approved, the net pay preview side by side with the `net_pay_candidates` (adoptable stand-ins), the memo allocation (not posted) and `allowed_actions` for the caller. Needs `payroll.read`. Every response that shows a figure carries `scope_warning`, verbatim from the stored rule set: statutory payroll is outside the validated scope; the rules are illustrative.
- **Request schema:** Path: `run_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Run`.
- **Validation:** Path id only.
- **Permissions:** `payroll.read` in the run's company (`GROUP_FD`, `FD`, `FC`, `HR_PAYROLL`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `payroll_runs`, `payroll_employees`, `payroll_components`, `payroll_cost_allocations`, `employees`, `journal_headers`, `journal_lines`, `bank_accounts`, `payroll_rule_sets`, `users`, and the ledger for the liabilities. Before approval the response carries `journal_preview` (the lines the approval will post); once approved it carries `net_pay_preview` and `net_pay_candidates`. `figures` use the scenario-G key names; the three ledger figures are as at `figures_as_at`. Every response carries `scope_warning`, verbatim from the stored rule set.
- **Audit effects:** None.

#### POST /api/v1/payroll-runs/{run_id}/adopt-net-pay

- **Method:** POST. Success status: 200.
- **Purpose:** Adopt an existing journal as the net pay. Needs `payroll.approve`, never the preparer. Links a posted stand-in journal as the run's net pay journal (no posting; audited) and the run becomes `paid`. Any difference from the run's net pay (amount, accounts, date, reference, extra line, dimension, status) is 409 `net_pay_journal_mismatch` naming the field. A journal belongs to one run only.
- **Request schema:** Body: `AdoptBody` (section 22.3). Path: `run_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Run`.
- **Validation:** Body `AdoptBody` (`journal_id`). Status `approved` (409 `invalid_status`). The journal must be posted, in the run's company, dated the pay date, referenced by the run number, with exactly the lines Dr 2230 / Cr the bank account's GL account for the run's net pay and no other line or dimension; **any difference is 409 `net_pay_journal_mismatch` naming the field and listing every difference**. A journal can be adopted by one run only (the same code, `already_adopted`). An unknown journal is 404.
- **Permissions:** `payroll.approve` in the run's company (`GROUP_FD`, `FD`, `FC`), and a user other than the preparer (database CHECK `ck_payroll_runs_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `net_pay_journal_mismatch`; 404 `not_found` (unknown journal); 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. **Posts nothing.** Sets `net_pay_journal_id` to the existing journal, `net_pay_mode` = `adopted`, `adopted_by_user_id`, `adopted_at`, `paid_at` and status `paid`. The journal is untouched (its lines, including a `bank_ref` from a bank match, are the stand-in's own); the journal detail then links back to the run through `source_document`. `UNIQUE` (`net_pay_journal_id`) makes a second adoption of the same journal impossible.
- **Audit effects:** `payroll_run.net_pay_adopted`, `detail_json` `{run_number, journal_id, journal_number, net_pay_minor}`.

#### GET /api/v1/payroll-runs/{run_id}/allocation

- **Method:** GET. Success status: 200.
- **Purpose:** Memo cost allocation of a run. Employer cost by cost centre and by project (HALF_UP, residue to the largest share, ties to the employer cost to the minor unit). A MEMO ALLOCATION: not posted to the ledger and not in project actual cost. Needs `payroll.read`. Every response that shows a figure carries `scope_warning`, verbatim from the stored rule set: statutory payroll is outside the validated scope; the rules are illustrative.
- **Request schema:** Path: `run_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Allocation`.
- **Validation:** Path id only.
- **Permissions:** `payroll.read` in the run's company (`GROUP_FD`, `FD`, `FC`, `HR_PAYROLL`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `payroll_cost_allocations`, `cost_centres`, `projects`. **A memo allocation, not posted to the ledger and not in project actual cost**: employer cost by cost centre and by project (HALF_UP of employer cost times share, the residue to the largest share so every employee ties to the minor unit); `ties_to_employer_cost` and `difference_minor` show the tie to the run's employer cost. Project rows carry the project code for the link to the Day 6 project page.
- **Audit effects:** None.

#### POST /api/v1/payroll-runs/{run_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a payroll run (posts the payroll journal). Needs `payroll.approve`, never the preparer (403 `segregation_of_duties`). Posts the run journal (G-J1 shape: aggregated by account, no dimensions; source `payroll`) dated the GL date; 409 `period_not_open` when its period is not open.
- **Request schema:** Path: `run_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Run`.
- **Validation:** Path id only. The preparer is refused first (403 `segregation_of_duties`), then the permission. Status `pending_approval` (409 `invalid_status`). The bank account must still belong to the company and be in its currency (409 `invalid_bank_account`), the GL date must be in an OPEN period (409 `period_not_open`) and in the run's period (409 `period_mismatch`). The journal lines are aggregated by account with no dimensions, in this order: expense debits 6000 salaries, 6010 overtime, 6020 allowances, 6100 employer NIC, 6110 employer pension; then credits 2210 PAYE and NIC payable, 2220 pension payable, the post-tax deduction accounts by code (1190 for the season-ticket loan) and 2230 net wages payable; zero lines are omitted and total Dr = total Cr = total employer cost.
- **Permissions:** `payroll.approve` in the run's company (`GROUP_FD`, `FD`, `FC`), and a user other than the preparer (database CHECK `ck_payroll_runs_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`, `period_mismatch`, `invalid_bank_account`; 422 `journal_invalid` (the ledger engine refused the journal; nothing is saved); 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Posts one journal through the one sub-ledger posting path (`post_subledger_journal`): inserts `journal_headers` (source `payroll`, series `PY`, status posted), `journal_lines` and `ledger_entries`, and increments `journal_sequences`; sets the run `approved` with `journal_id`, `approved_by_user_id` and `approved_at`. The run is then frozen except for the net-pay link and the paid step (triggers). A database trigger refuses `approved` without a posted `payroll` journal of the company.
- **Audit effects:** `payroll_run.approved`, `detail_json` `{run_number, journal_id, journal_number, employer_cost_minor}`; and the ledger rows `journal.created`, `journal.approved`, `journal.posted` for the run journal.

#### POST /api/v1/payroll-runs/{run_id}/calculate

- **Method:** POST. Success status: 200.
- **Purpose:** Calculate a payroll run. Needs `payroll.prepare`. Stores the twelve payslip components per employee from the stored rule set, the totals and the memo allocation; recalculation is allowed until submitted. A negative net pay refuses the run naming the employee (422).
- **Request schema:** Path: `run_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Run`.
- **Validation:** Path id only. Status `draft` or `calculated` (409 `invalid_status`). Every member needs a salary in force at the period end (422 `no_salary`, naming the employee); a negative net pay refuses the run, naming the employee (422 `negative_net_pay`); the run needs employees (422 `no_employees`); a loan repayment may not exceed the outstanding loan (422 `loan_overpaid`); an employee whose latest allocation shares do not add up to 100.00 refuses the run (422 `allocation_shares_invalid`); an employee with no shares is allocated 100.00 % to their own cost centre.
- **Permissions:** `payroll.prepare` in the run's company (`HR_PAYROLL`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 `no_salary`, `negative_net_pay`, `no_employees`, `loan_overpaid`, `allocation_shares_invalid`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Replaces the run's `payroll_components` (twelve per employee, each rounded once HALF_UP, chained at the rounded value) and `payroll_cost_allocations`, writes the totals on `payroll_runs`, sets `calculated` and `calculated_at`. Posts nothing: the engine is a pure function of the employee inputs and the stored rule set.
- **Audit effects:** `payroll_run.calculated`, `detail_json` `{run_number, employees, net_pay_minor, employer_cost_minor, rule_set}`.

#### PUT /api/v1/payroll-runs/{run_id}/inputs

- **Method:** PUT. Success status: 200.
- **Purpose:** Enter overtime hours. Needs `payroll.prepare`. Overtime hours in centi-hours per employee (`employee_id` or `employee_number`; 0 to 74400). Changing a calculated run returns it to draft: recalculate before submitting. Run status `draft` or `calculated` only (409 `invalid_status`). One-off adjustments are not built.
- **Request schema:** Body: `RunInputs` (section 22.3). Path: `run_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Run`.
- **Validation:** Body `RunInputs` (22.3): one or more `OvertimeInput` items, each with `employee_id` or `employee_number` and `overtime_hours_centi` (0 to 74400). An employee must be on the run (422 `not_in_run`) and appear once (422 `duplicate_input`); the list must not be empty (422 `invalid_inputs`). Run status `draft` or `calculated` only (409 `invalid_status`). One-off adjustments are not built.
- **Permissions:** `payroll.prepare` in the run's company (`HR_PAYROLL`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 `invalid_inputs`, `duplicate_input`, `not_in_run`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Updates `payroll_employees.overtime_hours_centi`; a calculated run returns to `draft` and its `payroll_components` and `payroll_cost_allocations` are deleted (recalculate before submitting). Posts nothing.
- **Audit effects:** `payroll_run.inputs_set`, `detail_json` `{run_number, overtime_hours_centi}` (by employee id).

#### GET /api/v1/payroll-runs/{run_id}/net-pay-candidates

- **Method:** GET. Success status: 200.
- **Purpose:** Net pay stand-in candidates. Posted manual journals of the company whose reference is the run number, each with its lines and its `differences` from the run's net pay (none = `adoptable`), and the run's net pay preview. Needs `payroll.read`. Every response that shows a figure carries `scope_warning`, verbatim from the stored rule set: statutory payroll is outside the validated scope; the rules are illustrative.
- **Request schema:** Path: `run_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `CandidatePage`.
- **Validation:** Path id only.
- **Permissions:** `payroll.read` in the run's company (`GROUP_FD`, `FD`, `FC`, `HR_PAYROLL`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `journal_headers`, `journal_lines`, `payroll_runs`. Lists the posted manual journals of the company whose reference is the run number, each with its lines and its `differences` from the run's net pay (none = `adoptable`; `blocks_posting` says it would refuse `pay`), and the run's `net_pay_preview` side by side.
- **Audit effects:** None.

#### POST /api/v1/payroll-runs/{run_id}/pay

- **Method:** POST. Success status: 200.
- **Purpose:** Post net pay. Needs `payroll.approve`, never the preparer. Posts the net pay journal (G-J2 shape, dated the pay date) through the run and the run becomes `paid`. Refused with 409 `net_pay_journal_exists` when a posted journal already references the run (a stand-in such as Day 4's L5): the engine never posts a second net pay; adopt the stand-in instead.
- **Request schema:** Path: `run_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Run`.
- **Validation:** Path id only. Status `approved` (409 `invalid_status`). **Refused with 409 `net_pay_journal_exists` when a posted journal of the company already carries the run number as its reference and is not linked** (a stand-in such as Day 4's L5), with the candidates in the body: the engine never posts a second net pay; adopt the stand-in instead. Net pay must be above 0 (409 `nothing_to_pay`); the pay date must be in an OPEN period (409 `period_not_open`).
- **Permissions:** `payroll.approve` in the run's company (`GROUP_FD`, `FD`, `FC`), and a user other than the preparer (database CHECK `ck_payroll_runs_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `net_pay_journal_exists`, `nothing_to_pay`, `period_not_open`, `invalid_bank_account`; 422 `journal_invalid`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Posts one net-pay journal through the one sub-ledger posting path (`post_subledger_journal`): inserts `journal_headers` (source `payroll`, series `PY`, status posted), `journal_lines` and `ledger_entries`, and increments `journal_sequences` (G-J2 shape: Dr 2230 / Cr the bank account's GL account, no dimensions, dated the pay date); sets `net_pay_journal_id`, `net_pay_mode` = `posted`, `paid_at` and status `paid`.
- **Audit effects:** `payroll_run.net_pay_posted`, `detail_json` `{run_number, journal_id, journal_number, net_pay_minor}`; and the ledger rows `journal.created`, `journal.approved`, `journal.posted`.

#### POST /api/v1/payroll-runs/{run_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a payroll run. Needs `payroll.approve`, never the preparer, and a reason. The run returns to `draft` and keeps who, when and why (`last_rejection`).
- **Request schema:** Body: `RejectBody` (existing schema, section 5). Path: `run_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Run`.
- **Validation:** Body `RejectBody` (`reason`); the engine requires 5 to 500 characters after trimming (422 `invalid_reason`). Status `pending_approval` (409 `invalid_status`); the preparer cannot reject their own run (403 `segregation_of_duties`).
- **Permissions:** `payroll.approve` in the run's company (`GROUP_FD`, `FD`, `FC`), and a user other than the preparer (database CHECK `ck_payroll_runs_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. The run takes `rejected_by_user_id`, `rejected_at` and `rejection_reason` and returns to `draft` (the CHECK `rejected_has_who_and_why` is satisfied while it passes through `rejected`; the row does not stay in `rejected`), so the preparer can correct and resubmit. The response carries `last_rejection` (who, when, why). Posts nothing.
- **Audit effects:** `payroll_run.rejected`, `detail_json` `{run_number, reason, returned_to}`.

#### POST /api/v1/payroll-runs/{run_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Submit a payroll run for approval. Needs `payroll.prepare`. `calculated` to `pending_approval`.
- **Request schema:** Path: `run_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Run`.
- **Validation:** Path id only. Status `calculated` (409 `invalid_status`).
- **Permissions:** `payroll.prepare` in the run's company (`HR_PAYROLL`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Sets `pending_approval` with `submitted_by_user_id` and `submitted_at`; the payslip components, inputs and allocation are frozen (triggers).
- **Audit effects:** `payroll_run.submitted`, `detail_json` `{run_number, net_pay_minor}`.

#### GET /api/v1/payslips/{run_id}/{employee_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Get a payslip. The twelve components keyed by the scenario-G names. Needs `payroll.read` in the run's company, or the payslip is the caller's own (their linked employee) and the run is approved or paid; any other payslip is 404. Every response that shows a figure carries `scope_warning`, verbatim from the stored rule set: statutory payroll is outside the validated scope; the rules are illustrative.
- **Request schema:** Path: `run_id`: integer (min 1; max 2147483647); `employee_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `PayslipDetail`.
- **Validation:** Path ids only.
- **Permissions:** `payroll.read` in the run's company, **or** the payslip is the caller's own (their linked employee) and the run is `approved` or `paid`. Any other payslip is 404 (an employee never learns that another payslip exists).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `payroll_components`, `payroll_employees`, `employees`, `payroll_runs`. The twelve components are keyed by the scenario-G names; the response carries `scope_warning`.
- **Audit effects:** None.

### 22.6 Expenses

Claims, the two approval stages, reimbursement batches and the 2240 balances. The policy limits and the mileage rate are illustrative, not company policy; amounts are in the company's currency (multi-currency claims are not built); no receipt image is stored.

#### GET /api/v1/expense-balances

- **Method:** GET. Success status: 200.
- **Purpose:** Employee expenses payable (2240) balances. The expense sub-ledger per employee against the 2240 ledger balance at `as_at`, with the difference (0 for consistent data). Positive = owed to the employee. Needs `expenses.read`.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `as_at`: date or null.
- **Response schema:** 200 `Balances`.
- **Validation:** `company_id` required; `as_at` (YYYY-MM-DD only, default the demonstration date).
- **Permissions:** `expenses.read` in the company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `expense_reports`, `expense_reimbursement_batches`, `ledger_entries`. Per employee: claimed (approved claims), reimbursed, the sub-ledger balance and the 2240 ledger balance at `as_at`, with the difference (0 for consistent data). Positive = owed to the employee.
- **Audit effects:** None.

#### GET /api/v1/expense-categories

- **Method:** GET. Success status: 200.
- **Purpose:** List expense categories. Categories of the company with their GL account, limit and mileage rate. Policy limits and the mileage rate are illustrative, not company policy. Needs `expenses.claim` or `expenses.read`.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `CategoryPage`.
- **Validation:** `company_id` required.
- **Permissions:** `expenses.claim` or `expenses.read` in the company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `expense_categories`, `chart_of_accounts`. The policy limits and the mileage rate are illustrative, not company policy (`policy_label`).
- **Audit effects:** None.

#### GET /api/v1/expense-claims

- **Method:** GET. Success status: 200.
- **Purpose:** List expense claims. Newest first, `{items, total}`. `mine=true` lists the caller's own claims. Holders of `expenses.read` see every claim of the company; anyone else sees only their own claims and those of the people they manage (an EMPLOYEE sees only their own).
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `mine`: boolean (default False); `status`: string (one of `draft`, `submitted`, `manager_approved`, `approved`, `rejected`, `paid`) or null; `limit`: integer (min 1; max 200) (default 50); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `ClaimPage`.
- **Validation:** `company_id` required; `mine` (boolean), `status`; `limit` 1 to 200 (default 50), `offset`.
- **Permissions:** `expenses.claim` or `expenses.read` in the company. Holders of `expenses.read` see every claim of the company; anyone else sees their own claims and those of the people they manage; an `EMPLOYEE` sees only their own.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `expense_reports`, `expense_lines`, `employees`, `users`.
- **Audit effects:** None.

#### POST /api/v1/expense-claims

- **Method:** POST. Success status: 201.
- **Purpose:** Create an expense claim. A draft `EXP-{CC}-{YYYY}-{NNNN}`. Needs `expenses.claim`; the claimant is the caller's own employee record in the company, or `employee_id` for HR creating on behalf (needs `workforce.employees.manage`). Lines: date, category, description, amount (or miles on a mileage category: miles x the category's illustrative rate), optional project and cost centre (default the employee's), receipt reference (text only, no image storage). A line over its illustrative policy limit needs a `justification` (422 `justification_required`). Amounts are in the company's currency. Policy limits and the mileage rate are illustrative, not company policy.
- **Request schema:** Body: `ClaimCreate` (section 22.3).
- **Response schema:** 201 `Claim`.
- **Validation:** Body `ClaimCreate` (22.3) with 1 to 100 `ClaimLineInput` lines (422 `invalid_lines` above 100). The claimant is the caller's own employee record in the company (422 `no_linked_employee` when there is none), or `employee_id` for HR creating on behalf (needs `workforce.employees.manage`); the employee must be active (409 `employee_not_active`). Each line: a category of the company that is active (422 `unknown_category`, `category_inactive`), a project and cost centre of the company when given (422 `unknown_project`, `project_wrong_company`, `unknown_cost_centre`), `amount_minor` above 0 in the company's currency, or on a mileage category `miles_centi` (miles x the category's illustrative rate; `miles_required`, `miles_not_allowed`, `mileage_amount_mismatch` otherwise). A line over its illustrative policy limit needs a `justification` (422 `justification_required`). No receipt image is stored: `receipt_reference` is text.
- **Permissions:** `expenses.claim` in the company (every role with a linked employee, including `EMPLOYEE`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `employee_not_active`; 422 `no_linked_employee`, `unknown_category`, `category_inactive`, `unknown_project`, `project_wrong_company`, `unknown_cost_centre`, `justification_required`, `miles_required`, `miles_not_allowed`, `mileage_amount_mismatch`, `invalid_amount`, `empty_document`, `invalid_lines` (more than 100 lines; the request schema sets no maximum); 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `expense_reports` row (`draft`, number `EXP-{CC}-{YYYY}-{NNNN}`, the claimant's linked user) and its `expense_lines`. Posts nothing.
- **Audit effects:** `expense_claim.created`, `detail_json` `{claim_number, employee, total_minor}`.

#### GET /api/v1/expense-claims/{claim_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Get an expense claim. Lines with policy flags, the approval history, the journal link and, once approved, the project actual-cost lines the journal produced. A claim the caller may not see is 404.
- **Request schema:** Path: `claim_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Claim`.
- **Validation:** Path id only.
- **Permissions:** Anyone who may see the claim (list rule above); a claim the caller may not see is 404.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `expense_reports`, `expense_lines`, `expense_approvals`, `employees`, `users`, `journal_headers`, `journal_lines`, and (once approved) the Day 6 project actual-cost lines the claim's journal produced.
- **Audit effects:** None.

#### PUT /api/v1/expense-claims/{claim_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Edit an expense claim. The claimant (or whoever created it) changes the purpose and/or replaces the lines of a draft. Editing a REJECTED claim reopens it to draft first so it can be corrected and resubmitted.
- **Request schema:** Body: `ClaimUpdate` (section 22.3). Path: `claim_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Claim`.
- **Validation:** Body `ClaimUpdate` (22.3): the purpose and/or the replacement set of lines (validated as on create). Status `draft`, or `rejected`, which is reopened to `draft` first so it can be corrected and resubmitted (409 `invalid_status` otherwise).
- **Permissions:** `expenses.claim` in the company, by the claimant or whoever created the claim.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 as on create; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Updates the purpose and replaces the `expense_lines` (triggers allow line changes only while the claim is a draft).
- **Audit effects:** `expense_claim.updated`; and `expense_claim.reopened` first when a rejected claim is reopened.

#### POST /api/v1/expense-claims/{claim_id}/finance-approve

- **Method:** POST. Success status: 200.
- **Purpose:** Finance approval of a claim (posts it). `manager_approved` to `approved`, POSTING Dr the category expense account per line (project and cost centre on the line) / Cr 2240 Employee expenses payable (counterparty the employee). Needs `expenses.finance.approve`; not the claimant and not the manager approver (403 `segregation_of_duties`). The GL date defaults to the claim's latest line date (`gl_date` in the optional body overrides it) and must be in an open period (409 `period_not_open`).
- **Request schema:** Body: optional `FinanceApproveBody` (section 22.3). Path: `claim_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Claim`.
- **Validation:** Optional body `FinanceApproveBody` (`gl_date`; default the latest line date of the claim). The claimant and the manager approver are refused (403 `segregation_of_duties`). Status `manager_approved` (409 `invalid_status`). The GL date must be in an OPEN period (409 `period_not_open`). Lines are posted per claim line: Dr the category's expense account with the line's project and cost centre; one Cr 2240 Employee expenses payable with counterparty type `employee` and the employee number.
- **Permissions:** `expenses.finance.approve` in the company (`FC`, `FM`); not the claimant and not the manager approver of the same claim (CHECKs `ck_expense_reports_finance_not_claimant` and `finance_not_manager`, triggers on `expense_approvals`, engine and API).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`; 422 `journal_invalid`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Posts one `expense_claim` journal (series `EX`) through the sub-ledger posting path (`journal_headers`, `journal_lines`, `ledger_entries`, `journal_sequences`); sets the claim `approved` with `journal_id`, `approved_by_user_id` and `approved_at`; inserts an `expense_approvals` row (stage `finance`). Claim lines with a project reach the Day 6 project actual cost through the ledger (the category comes from the account). A trigger refuses `approved` without the posted journal.
- **Audit effects:** `expense_claim.finance_approved`, `detail_json` `{claim_number, journal_number, total_minor}`; and the ledger rows `journal.created`, `journal.approved`, `journal.posted`.

#### POST /api/v1/expense-claims/{claim_id}/manager-approve

- **Method:** POST. Success status: 200.
- **Purpose:** Manager approval of a claim. `submitted` to `manager_approved`, by the claimant's line manager's user (also judged by `expenses.manager.approve`), never the claimant (403 `segregation_of_duties`).
- **Request schema:** Path: `claim_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Claim`.
- **Validation:** Path id only. The claimant is refused (403 `segregation_of_duties`). Status `submitted` (409 `invalid_status`).
- **Permissions:** The claimant's line manager's linked user, or `expenses.manager.approve` in the company (`FM`, `PROJECT_MANAGER`); never the claimant (CHECK `ck_expense_reports_manager_not_claimant`, trigger on `expense_approvals`, engine and API).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Sets `manager_approved` with `manager_approved_by_user_id` and `manager_approved_at`; inserts an `expense_approvals` row (stage `manager`, decision `approved`). Posts nothing.
- **Audit effects:** `expense_claim.manager_approved`.

#### POST /api/v1/expense-claims/{claim_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject an expense claim. At `stage` `manager` (a submitted claim) or `finance` (a manager-approved one) with a reason, by the same people who may approve at that stage. Nothing is posted.
- **Request schema:** Body: `ClaimReject` (section 22.3). Path: `claim_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Claim`.
- **Validation:** Body `ClaimReject` (22.3): `stage` (`manager` for a submitted claim, `finance` for a manager-approved one; 422 `invalid_stage` otherwise) and `reason`. Status must match the stage (409 `invalid_status`).
- **Permissions:** The same people as the approval at that stage (the manager stage: the line manager's user or `expenses.manager.approve`; the finance stage: `expenses.finance.approve`), never the claimant (403 `segregation_of_duties`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_stage`, `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Sets `rejected` with `rejected_by_user_id`, `rejected_at` and `rejection_reason`; inserts an `expense_approvals` row (decision `rejected`). Nothing is posted. The claimant can edit it (it reopens to draft) and resubmit.
- **Audit effects:** `expense_claim.rejected`, `detail_json` `{stage, reason}`.

#### POST /api/v1/expense-claims/{claim_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Submit an expense claim. `draft` to `submitted`. Needs at least one line, every over-limit line justified and a line manager with a user account (422 `no_manager_approver`).
- **Request schema:** Path: `claim_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Claim`.
- **Validation:** Path id only. Status `draft` (409 `invalid_status`). At least one line (422 `empty_document`), every over-limit line justified and the employee needs a line manager with a user account (422 `no_manager_approver`).
- **Permissions:** `expenses.claim` in the company (the claimant or creator).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 `empty_document`, `no_manager_approver`, `justification_required`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Sets `submitted` with `submitted_by_user_id` and `submitted_at`; the total equals the lines (trigger); the claim is frozen.
- **Audit effects:** `expense_claim.submitted`, `detail_json` `{claim_number, total_minor}`.

#### GET /api/v1/expense-reimbursements

- **Method:** GET. Success status: 200.
- **Purpose:** List reimbursement batches. Batches of the company, newest payment date first, plus `unpaid_claims` (approved claims in no batch). Needs `expenses.read` (or the reimbursement permissions).
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `status`: string (one of `pending_approval`, `approved`, `rejected`) or null; `limit`: integer (min 1; max 200) (default 50); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `BatchPage`.
- **Validation:** `company_id` required; `status` (`pending_approval`, `approved`, `rejected`); `limit` 1 to 200 (default 50), `offset`.
- **Permissions:** `expenses.read`, `expenses.reimburse.prepare` or `expenses.reimburse.approve` in the company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `expense_reimbursement_batches`, `expense_reports`, `bank_accounts`. `unpaid_claims` lists approved claims that are in no batch.
- **Audit effects:** None.

#### POST /api/v1/expense-reimbursements

- **Method:** POST. Success status: 201.
- **Purpose:** Prepare a reimbursement batch. Needs `expenses.reimburse.prepare`. Approved, unpaid claims (all of them, or `claim_ids`) paid from one bank account (`bank_account_id` or `bank_account_code`) on `payment_date`. Status `pending_approval`; nothing is posted yet.
- **Request schema:** Body: `BatchCreate` (section 22.3).
- **Response schema:** 201 `Batch`.
- **Validation:** Body `BatchCreate` (22.3): `bank_account_id` or `bank_account_code`, `payment_date`, optional `claim_ids` (default every approved unpaid claim). The bank account must exist (422 `unknown_bank_account`), be active (422 `bank_account_inactive`) and be in the company's currency (422 `currency_mismatch`); each claim must be approved, unpaid and of the company (409 `claim_not_payable`), and appear once (422 `duplicate_claim`); at least one claim (409 `nothing_to_pay`).
- **Permissions:** `expenses.reimburse.prepare` in the company (`AP_OFFICER`). The caller becomes the preparer and can never approve it.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `claim_not_payable`, `nothing_to_pay`, `number_in_use`; 422 `unknown_bank_account`, `bank_account_inactive`, `currency_mismatch`, `duplicate_claim`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `expense_reimbursement_batches` row (`pending_approval`, total = the claims) and attaches the claims (`expense_reports.reimbursement_batch_id`). Posts nothing yet.
- **Audit effects:** `expense_reimbursement.prepared`, `detail_json` `{batch_number, claims, total_minor}`.

#### GET /api/v1/expense-reimbursements/{batch_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Get a reimbursement batch. The batch with its claims, bank account, audit and journal link.
- **Request schema:** Path: `batch_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Batch`.
- **Validation:** Path id only.
- **Permissions:** As the list.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `expense_reimbursement_batches`, `expense_reports`, `bank_accounts`, `journal_headers`.
- **Audit effects:** None.

#### POST /api/v1/expense-reimbursements/{batch_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a reimbursement batch (posts the payment). Needs `expenses.reimburse.approve`, never the preparer or a claimant in the batch (403 `segregation_of_duties`). Posts Dr 2240 (employee) per claim / Cr the bank GL account on the payment date (409 `period_not_open`) and marks the claims paid.
- **Request schema:** Path: `batch_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Batch`.
- **Validation:** Path id only. The preparer, and a claimant in the batch, are refused (403 `segregation_of_duties`). Status `pending_approval` (409 `invalid_status`). The payment date must be in an OPEN period (409 `period_not_open`). Posted: Dr 2240 (counterparty the employee) per claim / Cr the bank account's GL account.
- **Permissions:** `expenses.reimburse.approve` in the company (`FC`, `FM`), not the preparer (CHECK `ck_expense_reimbursement_batches_approver_not_preparer`) and not a claimant in the batch.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `period_not_open`; 422 `journal_invalid`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Posts one `expense_reimbursement` journal (series `EX`) through the sub-ledger posting path; sets the batch `approved` with `journal_id`; sets the claims `paid`. The total equals the claims (trigger).
- **Audit effects:** `expense_reimbursement.approved`, `detail_json` `{batch_number, journal_number, total_minor}`; and the ledger rows `journal.created`, `journal.approved`, `journal.posted`.

#### POST /api/v1/expense-reimbursements/{batch_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a reimbursement batch. Needs `expenses.reimburse.approve`, never the preparer, and a reason. The claims are released to be batched again.
- **Request schema:** Body: `RejectBody` (existing schema, section 5). Path: `batch_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Batch`.
- **Validation:** Body `RejectBody` (`reason`, 5 to 500 characters after trimming: 422 `invalid_reason`). Status `pending_approval` (409 `invalid_status`).
- **Permissions:** `expenses.reimburse.approve` in the company, not the preparer (403 `segregation_of_duties`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Sets the batch `rejected` with who, when and why; the claims are released from the batch to be batched again. Nothing is posted.
- **Audit effects:** `expense_reimbursement.rejected`, `detail_json` `{batch_number, reason, claims}`.

### 22.7 Purchase requisitions

An employee's request, approved by a budget holder and converted into a Day 3 draft purchase order. A requisition posts nothing and is not a commitment until its purchase order is approved.

#### GET /api/v1/purchase-requisitions

- **Method:** GET. Success status: 200.
- **Purpose:** List purchase requisitions. Newest first, `{items, total}`. The requester sees their own; holders of `procurement.requisitions.approve`, `procurement.po.prepare` or `ap.read` see every requisition of the company. `mine=true` lists only the caller's own.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `mine`: boolean (default False); `status`: string (one of `draft`, `pending_approval`, `approved`, `rejected`, `converted`, `cancelled`) or null; `limit`: integer (min 1; max 200) (default 50); `offset`: integer (min 0; max 10000000) (default 0).
- **Response schema:** 200 `RequisitionPage`.
- **Validation:** `company_id` required; `mine` (boolean), `status`; `limit` 1 to 200 (default 50), `offset`.
- **Permissions:** `procurement.requisitions.create`, `procurement.requisitions.approve`, `procurement.po.prepare` or `ap.read` in the company. The requester sees their own; the holders of the approve, PO-prepare or `ap.read` permissions see every requisition of the company.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `purchase_requisitions`, `purchase_requisition_lines`, `purchase_orders`, `users`.
- **Audit effects:** None.

#### POST /api/v1/purchase-requisitions

- **Method:** POST. Success status: 201.
- **Purpose:** Raise a purchase requisition. A draft `REQ-{CC}-{YYYY}-{NNNN}`. Needs `procurement.requisitions.create`. Lines (description, expense account, optional project, quantity in hundredths, unit, unit price, suggested supplier) are validated as purchase order lines. A requisition posts nothing and is not a commitment.
- **Request schema:** Body: `RequisitionCreate` (section 22.3).
- **Response schema:** 201 `Requisition`.
- **Validation:** Body `RequisitionCreate` (22.3) with 1 or more `RequisitionLineInput` lines, validated as purchase-order lines (an expense account of the company, a project of the company when given, quantity in centi-units above 0, a Day 3 unit, unit price above 0, an optional suggested supplier of the company).
- **Permissions:** `procurement.requisitions.create` in the company (every role except `AUDITOR` and `SYS_ADMIN`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `unknown_counterparty`, `empty_document`, `invalid_amount`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `purchase_requisitions` row (`draft`, number `REQ-{CC}-{YYYY}-{NNNN}`) and its `purchase_requisition_lines`. **Posts nothing and is not a commitment** (a Day 6 commitment is an approved purchase order line).
- **Audit effects:** `purchase_requisition.created`, `detail_json` `{requisition_number, total_minor}`.

#### GET /api/v1/purchase-requisitions/{requisition_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Get a purchase requisition. Lines, approval trail and the converted purchase order link. A requisition the caller may not see is 404.
- **Request schema:** Path: `requisition_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Requisition`.
- **Validation:** Path id only.
- **Permissions:** Anyone who may see the requisition (list rule above); otherwise 404.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `purchase_requisitions`, `purchase_requisition_lines`, `purchase_orders`, `users`, `suppliers`.
- **Audit effects:** None.

#### PUT /api/v1/purchase-requisitions/{requisition_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Edit a purchase requisition. The requester changes a draft (needed by, description, lines).
- **Request schema:** Body: `RequisitionUpdate` (section 22.3). Path: `requisition_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Requisition`.
- **Validation:** Body `RequisitionUpdate` (22.3): needed-by date, description and/or the replacement set of lines. Status `draft` only (409 `invalid_status`).
- **Permissions:** `procurement.requisitions.create` in the company, by the requester.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 as on create, `immutable_field`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Updates the requisition and replaces its lines (triggers allow line changes only while it is a draft).
- **Audit effects:** `purchase_requisition.updated`.

#### POST /api/v1/purchase-requisitions/{requisition_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Approve a purchase requisition. Needs `procurement.requisitions.approve` (a budget holder), never the requester (403 `segregation_of_duties`). Posts nothing.
- **Request schema:** Path: `requisition_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Requisition`.
- **Validation:** Path id only. The requester is refused (403 `segregation_of_duties`). Status `pending_approval` (409 `invalid_status`).
- **Permissions:** `procurement.requisitions.approve` in the company (a budget holder: `FC`, `FM`, `PROJECT_MANAGER`), not the requester (CHECK `ck_purchase_requisitions_approver_not_requester`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Sets `approved` with `approved_by_user_id` and `approved_at`. Posts nothing.
- **Audit effects:** `purchase_requisition.approved`.

#### POST /api/v1/purchase-requisitions/{requisition_id}/convert

- **Method:** POST. Success status: 201.
- **Purpose:** Convert a requisition into a draft purchase order. Needs `procurement.po.prepare`. An approved requisition becomes ONE Day 3 draft purchase order (the caller is its preparer) which then follows the Day 3 workflow unchanged. The supplier is `supplier_code`, else the one suggested on every line (422 `supplier_required`); a supplier in another currency is 422 `currency_mismatch`. The requisition becomes `converted`.
- **Request schema:** Body: optional `ConvertBody` (section 22.3). Path: `requisition_id`: integer (min 1; max 2147483647).
- **Response schema:** 201 `PurchaseOrder` (existing schema).
- **Validation:** Optional body `ConvertBody` (`supplier_code`, `order_date`, default today). Status `approved` (409 `invalid_status`). The supplier is `supplier_code`, else the one suggested on every line (422 `supplier_required`); it must be a supplier of the company and in the company's currency (422 `currency_mismatch`, `unknown_counterparty`). Success status 201 with the new Day 3 purchase order.
- **Permissions:** `procurement.po.prepare` in the company (`hannah.doyle` in the demonstration data). The caller becomes the purchase order's preparer, so Day 3's approver rule applies to the order.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 `supplier_required`, `currency_mismatch`, `unknown_counterparty`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts ONE Day 3 `purchase_orders` draft (with `requisition_id`) and its `purchase_order_lines`, which then follows the Day 3 purchase-order workflow unchanged; sets the requisition `converted` with `converted_by_user_id` and `converted_at`. The order becomes a Day 6 commitment only when it is approved. A second conversion is refused (status) and by the unique index on `purchase_orders.requisition_id`.
- **Audit effects:** `purchase_requisition.converted`, `detail_json` `{purchase_order, purchase_order_id}`; and the Day 3 `created` audit row of the draft purchase order (`purchase_order.created`).

#### POST /api/v1/purchase-requisitions/{requisition_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Reject a purchase requisition. Same people as approve, with a reason.
- **Request schema:** Body: `RejectBody` (existing schema, section 5). Path: `requisition_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Requisition`.
- **Validation:** Body `RejectBody` (`reason`, 5 to 500 characters after trimming: 422 `invalid_reason`). Status `pending_approval` (409 `invalid_status`); the requester cannot reject their own requisition (403 `segregation_of_duties`).
- **Permissions:** `procurement.requisitions.approve` in the company, not the requester.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Sets `rejected` with who, when and why (CHECK `rejected_has_who_and_why`).
- **Audit effects:** `purchase_requisition.rejected`, `detail_json` `{reason}`.

#### POST /api/v1/purchase-requisitions/{requisition_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Submit a purchase requisition. The requester sends a draft with at least one line for approval.
- **Request schema:** Path: `requisition_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Requisition`.
- **Validation:** Path id only. Status `draft` (409 `invalid_status`) with at least one line (422 `empty_document`).
- **Permissions:** `procurement.requisitions.create` in the company, by the requester.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 `empty_document`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Sets `pending_approval` and `submitted_at`; the total equals the lines (trigger).
- **Audit effects:** `purchase_requisition.submitted`.

### 22.8 Timesheet cost flow (scenario B)

A read-only view over Day 3 and Day 6 data: it posts and re-posts nothing.

#### GET /api/v1/timesheets/{timesheet_id}/cost-flow

- **Method:** GET. Success status: 200.
- **Purpose:** Timesheet cost flow (hours to ledger and project cost). Day 7, scenario B: the timesheet's hours and values, its self-billed invoice, the B-J1 journal, the Day 6 project actual-cost line it produced, the payment and the B-J2 journal, every step linked, with the reconciliation (approved hours x rate = self-bill total = the 5200 line = project actual cost = amount paid), `figures` named as the scenario-B `expected.figures` keys, and the disputed hours as a contingent liability, disclosed and not provided (IAS 37.86). Read-only: nothing is posted. Needs `contractors.read`.
- **Request schema:** Path: `timesheet_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `CostFlow`.
- **Validation:** Path id only.
- **Permissions:** `contractors.read` in the timesheet's company (the same as `GET /timesheets/{id}`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** **Read-only; posts nothing and re-posts nothing** (the number of journals referencing the timesheet and its self-bill, `journals_referencing`, is unchanged by any Day 7 action). Reads `timesheets`, `timesheet_lines`, `supplier_invoices`, `supplier_payments`, `payment_batches`, `journal_headers`, `journal_lines`, `ledger_entries` and calls Day 6's `calculate_project_actuals` read-only. The chain: timesheet -> self-billed invoice -> its journal (B-J1) -> the Day 6 project actual-cost line it produced (project, category `subcontract`, journal number and line) -> payment -> its journal (B-J2). `reconciliation` ties approved hours x rate = self-bill total = the 5200 line = project actual from this timesheet = amount paid (`reconciled`, `missing`, `difference_minor`). The disputed hours appear only as `disputed.contingent_liability` (`recognition` = `disclosed_not_provided`): no journal line, ledger entry, accrual, payable or payment exists for them. `figures` are named as the scenario-B `expected.figures` keys; `links` give the type, id and number of each step.
- **Audit effects:** None.

### 22.9 Changed Day 2 to Day 6 endpoints

10 existing operations behave differently on Day 7: the approval queue and the nine journal endpoints. Their paths are unchanged and are described in sections 5, 8, 10 and 19; this section is the whole of what changes, under the nine headings. Where a field says "As Day 6" the Day 6 description applies unchanged. No Day 1 to Day 6 route changes path, method or status; the timesheet endpoints of Day 3 are unchanged (the cost flow is a new route).

#### GET /api/v1/approvals (new item types)

- **Method:** `GET /api/v1/approvals`.
- **Purpose:** The caller's approval queue. New on Day 7: four more item types, never the caller's own: `payroll_run` (`number` the run number, `counterparty` the pay group, amount the employer cost the approval posts; needs `payroll.approve`), `expense_claim` (`number` the claim number, `counterparty` the employee, amount the claim total; **two stages**: `action` `manager_approve` for the claimant's line manager's user while the claim is `submitted`, and `action` `finance_approve` for a holder of `expenses.finance.approve` while it is `manager_approved`, not the manager approver), `expense_reimbursement` (`number` the batch number, amount the batch total; needs `expenses.reimburse.approve`, not the preparer and not a claimant in the batch) and `purchase_requisition` (`number` the requisition number, `counterparty` the requester; needs `procurement.requisitions.approve`). `currency_code` is the company's functional currency.
- **Request schema:** As Day 6.
- **Response schema:** 200 `ApprovalQueue`; `ApprovalItem.type` gains the four values and `ApprovalItem.action` gains `manager_approve` and `finance_approve`.
- **Validation:** `company_id` required, as before.
- **Permissions:** Company access only; the items need the permissions above. A caller with no approving permission gets 200 with `items` empty.
- **Error handling:** As Day 6.
- **Database effects:** Read-only: `payroll_runs`, `expense_reports`, `expense_reimbursement_batches`, `purchase_requisitions`, `employees`, `users`, `companies`.
- **Audit effects:** None.

#### The journal endpoints: GET /api/v1/journals, POST /api/v1/journals, GET, PUT /api/v1/journals/{journal_id}, and POST .../submit, .../approve, .../reject, .../post, .../reverse

- **Method:** the nine operations above.
- **Purpose:** The journal responses (`Journal`, `JournalSummary`, `JournalLine`, `SourceDocument`) widen three value lists. `source` gains `payroll` (the payroll run journal and the run's own net-pay journal), `expense_claim` (finance approval of a claim) and `expense_reimbursement` (a reimbursement batch); `counterparty_type` on a line gains `employee` (the counterparty code is the employee number, on accounts 2240 and 1190 only); `source_document` gains the types `payroll_run`, `expense_claim` and `expense_reimbursement` (`{type, id, number}`), which is the link from a journal back to its run, claim or batch. **An adopted manual net-pay stand-in (Day 4's L5) is linked to its run through `source_document` too**, although its `source` stays `manual`. The three new sources are posted only by their engines: like every sub-ledger source they are refused by the journal approve, reject and post endpoints and cannot be reversed through the reverse endpoint (409 `subledger_journal`); the correction goes through the source process (payroll reversal is not built).
- **Request schema:** As Day 6. A manual journal line (`POST` and `PUT /journals`) may carry counterparty type `employee` with an employee number of the journal's company on accounts 2240 and 1190; any other account is refused (422 reason `counterparty_type_mismatch`), and a line on 2240 without an employee counterparty is refused (422 reason `counterparty_required`) (the database triggers `trg_journal_lines_employee_control_*` back the same rule). An unknown employee number or another company's is 422 `unknown_counterparty`.
- **Response schema:** As Day 6, with the widened values.
- **Validation:** As Day 6, plus the employee counterparty rule above.
- **Permissions:** As Day 6 (`gl.*` permissions).
- **Error handling:** As Day 6, plus 422 `counterparty_required`, `counterparty_type_mismatch` and `unknown_counterparty` for the employee rule.
- **Database effects:** As Day 6; `journal_headers.source` and `journal_lines.counterparty_type` accept the new values (migration 0007 rebuilds the three ledger tables and recreates every trigger verbatim).
- **Audit effects:** As Day 6.

## 23. Day 7 audit actions

Every create, submit, approve, reject, post, adopt and salary change writes to `audit_logs` in the same transaction as the change: `entity_type` is the record type, `action` is `{entity_type}.{verb}`, `entity_id` the record id as text, `company_id` the record's company, `detail_json` a JSON object with sorted keys. Reads and refused actions are not audited.

| `entity_type` | Verbs written | Typical `detail_json` keys |
|---|---|---|
| `employee` | `created`, `updated`, `salary_changed` | `employee_number`, `salary_set` on `created`; `employee_number`, `changed` on `updated`; `employee_number`, `from_minor`, `to_minor`, `effective_from` on `salary_changed` |
| `payroll_run` | `created`, `inputs_set`, `calculated`, `submitted`, `approved`, `rejected`, `net_pay_posted`, `net_pay_adopted` | `run_number`, `pay_group`, `employees`, `rule_set` on `created`; `overtime_hours_centi` on `inputs_set`; `net_pay_minor`, `employer_cost_minor` on `calculated`; `net_pay_minor` on `submitted`; `journal_id`, `journal_number`, `employer_cost_minor` on `approved`; `reason`, `returned_to` on `rejected`; `journal_id`, `journal_number`, `net_pay_minor` on `net_pay_posted` and `net_pay_adopted` |
| `expense_claim` | `created`, `updated`, `reopened`, `submitted`, `manager_approved`, `finance_approved`, `rejected` | `claim_number`, `employee`, `total_minor` on `created`; `claim_number`, `total_minor` on `submitted`; `claim_number`, `journal_number`, `total_minor` on `finance_approved`; `stage`, `reason` on `rejected` |
| `expense_reimbursement` | `prepared`, `approved`, `rejected` | `batch_number`, `claims`, `total_minor` on `prepared`; `batch_number`, `journal_number`, `total_minor` on `approved`; `batch_number`, `reason`, `claims` on `rejected` |
| `purchase_requisition` | `created`, `updated`, `submitted`, `approved`, `rejected`, `converted` | `requisition_number`, `total_minor` on `created`; `reason` on `rejected`; `purchase_order`, `purchase_order_id` on `converted` |
| `journal` | `created`, `approved`, `posted` (the Day 3 rows) | written for each journal a payroll approval, a net pay posting, a claim's finance approval or a reimbursement approval posts |
| `purchase_order` | `created` (the Day 3 row) | written for the draft order a requisition conversion creates |

A payroll approval therefore writes `payroll_run.approved` plus the three Day 3 journal rows; adopting a stand-in writes only `payroll_run.net_pay_adopted` (nothing is posted). Reading the timesheet cost flow, a payslip, the liabilities and every other `GET` writes nothing. The audit table is not append-only (`DATABASE_DESIGN.md` 2.8).

## 24. Day 7 limits and plan versus implementation

Where the code differs from `docs/architecture/day-07-plan.md`, the code is described above. The differences and limits:

- **`docs/api/openapi.json` and the code agree.** The committed file is checked against `create_app().openapi()` by `backend/tests/test_docs_openapi.py` and has 242 operations; every Day 7 operation in this document was compared with the file for method, path, success status, request and response schema and parameters while this section was written, and every schema field row in 22.3 was compared with the file.
- **The plan's endpoint table is built as listed, with additions.** All 47 routes exist; the plan's `GET /payroll-rule-sets` is tagged `payroll`. Beyond the plan's text: `GET /employees` takes `pay_group` and returns `pay_visible`; `GET /expense-claims` and `GET /purchase-requisitions` take `mine`; `POST .../finance-approve` takes an optional `gl_date`; `POST .../convert` takes an optional `supplier_code` and `order_date`; the expense claim and requisition `PUT` endpoints exist (the plan lists `GET/PUT`). The plan's `employees.salary` route is `POST /employees/{id}/salary` and returns 201.
- **A rejected payroll run returns to `draft`.** The `rejected` status exists in the CHECK and the trigger chain, but the engine moves the run on to `draft` inside the same transaction so the preparer can correct it; `last_rejection` keeps who, when and why. The partial unique index on live runs (`status <> 'rejected'`) therefore keeps a rejected-and-corrected run as the one live run.
- **Statutory payroll is not built.** The rules are the illustrative flat rules of scenario G (the scope warning above). RTI and HMRC filing, statutory pay (sick, maternity), student loans, tax codes, pension auto-enrolment, benefits in kind and year-end returns are not built, and nothing is pro-rated: a starter or leaver is paid a whole month (`engines/payroll/inputs.py`).
- **Liability payments are not built.** The November settlement of PAYE and NIC (2210) and pension (2220) is outside the demonstration; the balances at 31 October are shown and reconciled to the ledger.
- **Not built:** holiday pay and accruals (`CONVENTIONS.md` section 9), payroll reversal, one-off payroll adjustments (bonuses, deductions), payslip documents or e-mail, multi-currency expense claims and per-diem rules, receipt images (the receipt reference is text), employee-entered timesheets (the plan's `timesheet_approvals` table is not built: Day 3's timesheet row already holds the decision and approver, and overtime hours are payroll inputs), contractor purchase orders, and requisition cancellation or amendment after submission.
- **The payroll population.** 250 employees are seeded (MCUK 150, MIEG 62, MPME 38); payroll runs are per company, pay group and month and are built for MCUK only. The pay group `UK-MONTHLY` (147 MCUK employees) and the MIEG and MPME pay groups are **not processed in the demo ledger**, so processing them would add October payroll journals and break scenario H; `GET /employees` and `GET /workforce` say so in `pay_group_note` and `processed_in_demo`.
- **Memo allocation.** `GET /payroll-runs/{id}/allocation` is a management allocation, never posted and never in project actual cost; an employee with no shares is allocated 100 % to their own cost centre; the demonstration shares (EMP-UK-0012 100 % Operations and project LCT, EMP-UK-0047 100 % Commercial, EMP-UK-0103 100 % Finance) are non-bar demo inputs.
- **Where the stand-in comes from.** In the shared demonstration database the run's net pay is adopted from Day 4's manual journal L5 (reference `PAYROLL-UK-2026-10`); in an isolated database with no stand-in the run posts its own net-pay journal. Both paths are tested; `POST .../pay` refuses to post when a stand-in exists.
- **The 2240 control account.** The chart's `control_type` allows only customer and supplier, so 2240 has `control_type` NULL and a database trigger (and the ledger engine) require every 2240 line to carry the `employee` counterparty.
- **Policy limits and the mileage rate are illustrative.** They are seed data on `expense_categories`, labelled illustrative on every screen and in `GET /expense-categories` (`policy_label`).
- **Reimbursement is one bank account per batch** in the company's currency, and approval needs someone other than the preparer and every claimant in the batch.

## 25. Day 8 endpoints: reporting and FP&A

39 new endpoints under `/api/v1`, all requiring the session cookie: 6 for the statements, trial balance, drill-down and KPIs, 1 for project profitability, 2 for exports and the report-run log, 8 for management accounts packs, 8 for budgets, 1 for budget versus actual, 8 for forecast versions and 5 for what-if scenarios (19 `GET` routes, of which the two export routes, `GET /reports/{kind}/export` and `GET /management-accounts/{pack_id}/export`, also write one `report_runs` row (issuing a pack writes its row through `POST /management-accounts/{pack_id}/issue`), and 20 `POST` and `PUT` routes). Day 8 changes **no** existing operation. The numbers are counted from the committed `docs/api/openapi.json`, which has 281 operations (242 at Day 7) and 449 schema names (394 at Day 7: 55 are new).

**Nothing in this section is simulated: every figure is computed by the engines from `ledger_entries` when it is asked for, and no table stores a balance or a statement figure (plan D4).** There is no `financial_kpis` or `reporting_snapshots` table. Statements that apply to the whole section and to every screen that shows these figures (PART 8):

1. **Management information, unaudited.** The trial balance, the three statements, the drill-down, the KPIs and the pack responses carry the label "Management information — unaudited; VAT, CIS and corporation tax out of scope" in the JSON `labels` (project profitability in `honesty`), quoted exactly as the API returns it, with the em dash; the screens show it, and the pack ZIP carries it in `README.txt` and `manifest.json`. **The single-report CSV exports (`GET /reports/{kind}/export`) carry no label row**: `csv_statement` and the other CSV writers write none, so a CSV file on its own does not say it is unaudited. Corporation tax is not computed: the `tax` line is always 0.
2. **Policy: LCT site costs stay in overheads** (`CONVENTIONS.md` section 9). Project figures come from Day 6's engines on the project profitability report, not from the statements.
3. **The demonstration budget is synthetic.** The budget and budget-variance responses, the forecast and scenario responses and the profit and loss with a `budget_id` carry the label "Synthetic demonstration budget" in `labels`; the pack carries the sentence "Budgets in the demonstration data are a synthetic demonstration budget." The single-report CSV exports of budget variance, forecast and profit and loss carry neither text (the pack ZIP's `README.txt` carries the pack's labels). It is loaded by the demonstration journeys through the CSV import; the seed holds no budget, forecast, scenario or pack.
4. **Scenarios are not forecasts of record and post nothing.** A scenario result is computed on read and never stored; creating a forecast version from it makes a new draft. Nothing in Day 8 posts a journal: budgets, forecasts, scenarios, packs and exports write no journal and no ledger entry.
5. **Project work-in-progress is illustrative.** Earned revenue, contract asset and the onerous-contract provision on the project profitability report are Day 6's illustrative figures, not posted (label "Illustrative work-in-progress — not posted to the ledger"); Day 6 take-on amounts are shown separately (label "pre-ledger take-on — not posted to this ledger").
6. **Per entity, in the functional currency.** Nothing is translated, consolidated or eliminated: group reporting is a named gap (27).

What is not built is listed in section 27.

### 25.1 Conventions shared by every Day 8 endpoint

**Order of checks.** The first failing check decides the response: 1. no valid session: 401 `not_authenticated`, before request validation; 2. request validation by the schema: 422 with FastAPI's list body (section 2); 3. company and record: a record or company the caller cannot access is 404 `not_found`, identical to one that does not exist; a permission not held *in that company* is 403 `forbidden`; 4. the engine: status (409 `invalid_status`), then **segregation of duties (403 `segregation_of_duties`)**, then the rules (the codes under each endpoint). Unlike Day 7 (22.1), the permission check comes **before** the segregation-of-duties check on every Day 8 decision.

**Per-company permissions.** As Days 2 to 7: a permission is held in company X if a valid role assignment grants it for company X, or through a group-scope assignment. The eleven Day 8 permissions are in 25.2. `SYS_ADMIN` holds none; `AUDITOR` reads and exports and changes nothing; `PROJECT_MANAGER` holds only `reports.projects.read`.

**Transaction contract.** Every write runs in one transaction: success commits; any error rolls back everything. A database IntegrityError that slips past the engine returns 409 `conflict`. Reads and exports are not transactions of record: a report export commits its `report_runs` row and audit row, a screen read writes nothing.

**Statuses.**

| Record | Statuses | Moves |
|---|---|---|
| Budget | `draft`, `submitted`, `approved`, `rejected` | create gives `draft`; submit (needs lines); approve (approver other than preparer, one approved per company and year) or reject with a reason. `approved` is immutable. A rejected budget is final in this API. |
| Forecast version | `draft`, `submitted`, `approved`, `rejected` | create (from an approved budget), copy or create-from-scenario give `draft`; submit; approve (approver other than preparer) or reject with a reason. `approved` is immutable; its actual months still move with the ledger because they are read live. |
| Management accounts pack | `draft`, `in_review`, `issued`, `returned` | create gives `draft`; submit gives `in_review`; issue (issuer other than preparer, stores the ledger fingerprint) or return with a reason. `issued` and `returned` are final; a new pack may follow a returned one. |
| What-if scenario | none | a scenario has no status: it is a base version plus assumptions, edited in place and never approved. |

The engine also has `reopen_budget`, `reopen_forecast` (a rejected record back to draft) and `set_pack_references`; **no route exposes them** (27).

**Segregation of duties** (engine, API and database): a budget's approver and a forecast version's approver are never its preparer; a pack's issuer is never its preparer. Each is a CHECK constraint (`DATABASE_DESIGN.md` 14.7) and is also checked by the engine and the API (403 `segregation_of_duties`); `allowed_actions` hides what the caller may not do. Preparing, submitting and returning are not approvals and are not separated (a preparer may return a pack: backlog B8-P3-1; `FM` and `FC` may edit and submit each other's drafts).

**`allowed_actions`.** Every Day 8 record and statement carries `allowed_actions`, computed on the server for the caller. Statements: `drill`, `export` (with `reports.export`). Budget: `edit_lines`, `import`, `submit` (draft, `budgets.manage`); `approve` (not while another budget of the year is approved), `reject` (submitted, `budgets.approve`, not the preparer). Forecast version: `edit_lines`, `submit`, `approve`, `reject`, `copy`, `export`. Scenario: `edit_assumptions`, `create_version`. Pack: `comment`, `submit`, `issue`, `return`, `export`. The UI shows only these.

**Money, percentages and signs.** Amounts are integer `*_minor`, never floats, in the company's functional currency (every response says which in `currency_code`); an `amount` text beside a minor amount is major units with exactly two decimals, for display. Percentages are strings with two decimals computed from the unrounded integers, `HALF_UP`. Statement lines use **presentation signs**: profit and loss income +, costs -, FX net gain +; balance sheet assets +, liabilities -, equity +; cash flow inflow +, outflow -. Budget, forecast and account rows are **normal side** (income and costs both positive). Dr and Cr are stated in text on the trial balance.

**Dates.** Dates are `YYYY-MM-DD`; months are `YYYY-MM`. Several report routes declare their dates optional in OpenAPI but need them: a missing one is 422 `validation_error` (27).

**Lists.** The Day 8 lists (`/budgets`, `/forecasts`, `/forecast-scenarios`, `/management-accounts`, `/exports`) return `{items, total}` without `limit` or `offset`.

**Error envelope.** As section 2: `{"detail": {"code", "message", ...extra}}`. Extra keys sit beside `code` and `message`: `detail.errors` (a list of `{row, code, message}`) on a refused CSV import; `detail.financial_year_start` and `detail.financial_year_end` on `range_crosses_financial_year`; `detail.kinds` on `invalid_kind`; `detail.status` on `invalid_status`.

**Common errors.** Each endpoint lists its own; these are shared.

| Status | `code` | When |
|---|---|---|
| 401 | `not_authenticated` | no live session |
| 403 | `forbidden` | permission not held in the record's company |
| 404 | `not_found` | the record or company does not exist or is not accessible |
| 403 | `segregation_of_duties` | the preparer tries to approve a budget or forecast version or issue a pack |
| 409 | `invalid_status` | the action does not fit the record's status |
| 422 | `invalid_reason` | a rejection or return reason shorter than 5 or longer than 500 characters |
| 422 | `validation_error` | a rule of the request (a required date missing, a bad range, a row of an import) |
| 409 | `conflict` | a database constraint refused the change |
| 422 | `list body` | request-schema violation |

**Exports.** A report export answers `text/csv; charset=utf-8`, the pack export `application/zip`; both carry `Content-Disposition: attachment`, `X-Report-Run-Id` (the `report_runs` id) and `X-Ledger-Fingerprint`. The ledger fingerprint is `count:max_id:sum_debit` of the company's ledger entries with a GL date up to the report date.

### 25.2 Day 8 permission catalogue

Eleven permissions added by `backend/app/demo_data/day8_access.py` (seed `day08.1`: 85 permissions and 369 role grants at head, 11 and 43 added), judged per company. The grants below were read from a temporary database seeded at head and equal the plan's table.

| Permission | Meaning | Granted to roles |
|---|---|---|
| `budgets.approve` | Approve or reject a budget prepared by someone else. | `FD`, `GROUP_FD` |
| `budgets.manage` | Create, import, edit and submit a budget. | `FC`, `FM` |
| `budgets.read` | View budgets and the budget versus actual report. | `AUDITOR`, `FC`, `FD`, `FM`, `GROUP_FD`, `PROJECT_ACCOUNTANT` |
| `forecasts.approve` | Approve or reject a forecast version prepared by someone else. | `FD`, `GROUP_FD` |
| `forecasts.manage` | Create, copy, edit and submit forecast versions; create and edit what-if scenarios. | `FC`, `FM` |
| `forecasts.read` | View forecast versions, outturn and scenarios. | `AUDITOR`, `FC`, `FD`, `FM`, `GROUP_FD`, `PROJECT_ACCOUNTANT` |
| `management_accounts.issue` | Issue or return a management accounts pack prepared by someone else. | `FC`, `FD`, `GROUP_FD` |
| `management_accounts.prepare` | Create, comment on and submit a management accounts pack for review. | `FC`, `FM` |
| `reports.export` | Export statements, budget versus actual, project profitability and forecasts as CSV, and a pack as a ZIP. | `AUDITOR`, `FC`, `FD`, `FM`, `GROUP_FD` |
| `reports.projects.read` | View the project profitability report for the projects of the company. | `AUDITOR`, `FC`, `FD`, `FM`, `GROUP_FD`, `PROJECT_ACCOUNTANT`, `PROJECT_MANAGER` |
| `reports.read` | View the financial statements (trial balance, profit and loss, balance sheet, cash flow), drill-down, KPIs and management accounts packs. | `AUDITOR`, `FC`, `FD`, `FM`, `GROUP_FD`, `PROJECT_ACCOUNTANT` |

In the demonstration data (MCUK) the Day 8 journeys use: `james.holloway` (Financial Manager) to prepare the budget, forecast, scenario and pack; `alison.crowther` (Financial Director) to approve the budget and forecast and issue the pack; `michael.brennan` (Project Manager) who can read project profitability only; `samuel.fenwick` (Auditor) who reads and exports and changes nothing. `richard.ashworth` (Financial Controller) holds the preparing and issuing permissions.

### 25.3 Day 8 schemas

Generated from the live OpenAPI components: 55 schema names are new (12 request schemas first, then 43 response schemas). The Day 8 request schemas refuse unknown fields (422) where the schema says so. Bounds are those of the schema; the engine may be stricter (stated per endpoint). `UserRef` and `ErrorResponse` are as on Days 2 to 7. **Several engine payloads are typed in OpenAPI as `object`** (pack section `data`, statement `notes`, budget and forecast rows, drill and variance rows): their shapes are defined by the engines (`engines/reporting`, `engines/fpa`) and the frontend contract types `frontend/src/types/reporting.ts` and `fpa.ts`, not by this table. Amounts are integer `*_minor` in the company's functional currency.

**Request schemas (new)**

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `AssumptionsBody` | `assumptions` | array of AssumptionInput | yes |
| `BudgetCreate` | `code` | string (min length 1; max length 30) or null | no |
| `BudgetCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `BudgetCreate` | `fiscal_year` | integer (min 2000; max 2100) | yes |
| `BudgetCreate` | `name` | string (min length 1; max length 150) | yes |
| `BudgetImport` | `csv_text` | string (min length 1; max length 2000000) | yes |
| `BudgetImport` | `validate_only` | boolean | no |
| `ForecastCopy` | `actuals_through` | string (pattern `^\d{4}-(0[1-9]\|1[0-2])$`) or null | no |
| `ForecastCopy` | `code` | string (min length 1; max length 30) or null | no |
| `ForecastCopy` | `name` | string (min length 1; max length 150) | yes |
| `ForecastCreate` | `actuals_through` | string (pattern `^\d{4}-(0[1-9]\|1[0-2])$`) | yes |
| `ForecastCreate` | `base_budget_id` | integer (min 1; max 2147483647) | yes |
| `ForecastCreate` | `code` | string (min length 1; max length 30) or null | no |
| `ForecastCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `ForecastCreate` | `name` | string (min length 1; max length 150) | yes |
| `LinesBody` | `lines` | array of LineInput | yes |
| `LinesBody` | `replace` | boolean | no |
| `PackComments` | `comments` | array of PackCommentInput | yes |
| `PackCreate` | `budget_id` | integer (min 1; max 2147483647) or null | no |
| `PackCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `PackCreate` | `forecast_version_id` | integer (min 1; max 2147483647) or null | no |
| `PackCreate` | `period` | string (pattern `^\d{4}-(0[1-9]\|1[0-2])$`) | yes |
| `PackReturn` | `reason` | string (min length 1; max length 500) | yes |
| `ReasonBody` | `reason` | string (min length 1; max length 500) | yes |
| `ScenarioCreate` | `base_version_id` | integer (min 1; max 2147483647) | yes |
| `ScenarioCreate` | `code` | string (min length 1; max length 30) or null | no |
| `ScenarioCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `ScenarioCreate` | `name` | string (min length 1; max length 150) | yes |
| `ScenarioVersion` | `code` | string (min length 1; max length 30) or null | no |
| `ScenarioVersion` | `name` | string (min length 1; max length 150) | yes |

**Response schemas (new)**

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `AssumptionInput` | `driver` | string (one of `revenue_pct`, `cost_of_sales_pct`, `payroll_pct`, `overheads_pct`) | yes |
| `AssumptionInput` | `from_period` | string (pattern `^\d{4}-(0[1-9]\|1[0-2])$`) | yes |
| `AssumptionInput` | `note` | string (max length 300) or null | no |
| `AssumptionInput` | `value_pct` | string (pattern `^-?\d+\.\d{2}$`) | yes |
| `Budget` | `allowed_actions` | array of string (one of `edit_lines`, `import`, `submit`, `approve`, `reject`) | yes |
| `Budget` | `approved_at` | datetime or null | yes |
| `Budget` | `approved_by` | UserRef or null | yes |
| `Budget` | `code` | string | yes |
| `Budget` | `company_code` | string | yes |
| `Budget` | `company_id` | integer | yes |
| `Budget` | `currency_code` | string | yes |
| `Budget` | `fiscal_year` | integer | yes |
| `Budget` | `id` | integer | yes |
| `Budget` | `labels` | array of string | yes |
| `Budget` | `lines` | array of BudgetLine | yes |
| `Budget` | `months` | array of string | yes |
| `Budget` | `name` | string | yes |
| `Budget` | `note` | string | yes |
| `Budget` | `prepared_at` | datetime or null | yes |
| `Budget` | `prepared_by` | UserRef or null | yes |
| `Budget` | `reject_reason` | string or null | yes |
| `Budget` | `rejected_at` | datetime or null | yes |
| `Budget` | `rejected_by` | UserRef or null | yes |
| `Budget` | `status` | string (one of `draft`, `submitted`, `approved`, `rejected`) | yes |
| `Budget` | `submitted_at` | datetime or null | yes |
| `Budget` | `submitted_by` | UserRef or null | yes |
| `Budget` | `totals_by_account` | object of integer | yes |
| `BudgetHeader` | `allowed_actions` | array of string (one of `edit_lines`, `import`, `submit`, `approve`, `reject`) | yes |
| `BudgetHeader` | `approved_at` | datetime or null | yes |
| `BudgetHeader` | `approved_by` | UserRef or null | yes |
| `BudgetHeader` | `code` | string | yes |
| `BudgetHeader` | `company_code` | string | yes |
| `BudgetHeader` | `company_id` | integer | yes |
| `BudgetHeader` | `fiscal_year` | integer | yes |
| `BudgetHeader` | `id` | integer | yes |
| `BudgetHeader` | `labels` | array of string | yes |
| `BudgetHeader` | `name` | string | yes |
| `BudgetHeader` | `prepared_at` | datetime or null | yes |
| `BudgetHeader` | `prepared_by` | UserRef or null | yes |
| `BudgetHeader` | `reject_reason` | string or null | yes |
| `BudgetHeader` | `rejected_at` | datetime or null | yes |
| `BudgetHeader` | `rejected_by` | UserRef or null | yes |
| `BudgetHeader` | `status` | string (one of `draft`, `submitted`, `approved`, `rejected`) | yes |
| `BudgetHeader` | `submitted_at` | datetime or null | yes |
| `BudgetHeader` | `submitted_by` | UserRef or null | yes |
| `BudgetImportResult` | `budget` | Budget or null | no |
| `BudgetImportResult` | `budget_id` | integer | yes |
| `BudgetImportResult` | `errors` | array of object | yes |
| `BudgetImportResult` | `imported` | integer | yes |
| `BudgetImportResult` | `row_count` | integer | yes |
| `BudgetImportResult` | `valid` | boolean | yes |
| `BudgetLine` | `account_code` | string | yes |
| `BudgetLine` | `account_name` | string | yes |
| `BudgetLine` | `amount_minor` | integer | yes |
| `BudgetLine` | `period` | string | yes |
| `BudgetPage` | `items` | array of BudgetHeader | yes |
| `BudgetPage` | `total` | integer | yes |
| `BudgetVariance` | `accounts` | array of object | yes |
| `BudgetVariance` | `allowed_actions` | array of string (one of `drill`, `export`) | yes |
| `BudgetVariance` | `budget` | object | yes |
| `BudgetVariance` | `company_code` | string | yes |
| `BudgetVariance` | `company_id` | integer | yes |
| `BudgetVariance` | `currency_code` | string | yes |
| `BudgetVariance` | `date_from` | date | yes |
| `BudgetVariance` | `date_to` | date | yes |
| `BudgetVariance` | `labels` | array of string | yes |
| `BudgetVariance` | `lines` | array of object | yes |
| `BudgetVariance` | `lines_source` | string or null | yes |
| `BudgetVariance` | `months` | array of string | yes |
| `BudgetVariance` | `notes` | array of string | yes |
| `BudgetVariance` | `profit` | object | yes |
| `BudgetVariance` | `sign_convention` | string | yes |
| `BudgetVariance` | `ytd_from` | date | yes |
| `DateRange` | `date_from` | date or null | yes |
| `DateRange` | `date_to` | date | yes |
| `Drill` | `accounts` | array of DrillAccount | yes |
| `Drill` | `allowed_actions` | array of string (one of `drill`, `export`) | yes |
| `Drill` | `amount` | string | yes |
| `Drill` | `amount_minor` | integer | yes |
| `Drill` | `column` | string (one of `amount`, `ytd`, `prior_month_end`) | yes |
| `Drill` | `company_id` | integer | yes |
| `Drill` | `components` | array of DrillComponent | yes |
| `Drill` | `currency_code` | string | yes |
| `Drill` | `date_from` | date or null | yes |
| `Drill` | `date_to` | date | yes |
| `Drill` | `kind` | string (one of `accounts`, `components`, `none`) | yes |
| `Drill` | `label` | string | yes |
| `Drill` | `labels` | array of string | yes |
| `Drill` | `line_code` | string | yes |
| `Drill` | `statement` | string (one of `pl`, `bs`, `cf`) | yes |
| `DrillAccount` | `account_id` | integer | yes |
| `DrillAccount` | `account_type` | string | yes |
| `DrillAccount` | `amount_minor` | integer | yes |
| `DrillAccount` | `closing_minor` | integer or null | yes |
| `DrillAccount` | `code` | string | yes |
| `DrillAccount` | `date_from` | date or null | yes |
| `DrillAccount` | `date_to` | date | yes |
| `DrillAccount` | `entries` | array of DrillEntry or null | no |
| `DrillAccount` | `entries_total_net_debit_minor` | integer or null | no |
| `DrillAccount` | `movement_minor` | integer or null | yes |
| `DrillAccount` | `name` | string | yes |
| `DrillAccount` | `opening_minor` | integer or null | yes |
| `DrillAccount` | `sign` | integer | yes |
| `DrillAccount` | `source` | string or null | yes |
| `DrillComponent` | `amount_minor` | integer | yes |
| `DrillComponent` | `code` | string | yes |
| `DrillComponent` | `label` | string | yes |
| `DrillEntry` | `bank_ref` | string or null | yes |
| `DrillEntry` | `counterparty_code` | string or null | yes |
| `DrillEntry` | `credit_minor` | integer | yes |
| `DrillEntry` | `debit_minor` | integer | yes |
| `DrillEntry` | `description` | string or null | yes |
| `DrillEntry` | `entry_id` | integer | yes |
| `DrillEntry` | `gl_date` | date | yes |
| `DrillEntry` | `journal_id` | integer | yes |
| `DrillEntry` | `journal_link` | string | yes |
| `DrillEntry` | `journal_number` | string or null | yes |
| `DrillEntry` | `journal_source` | string | yes |
| `DrillEntry` | `line_number` | integer | yes |
| `DrillEntry` | `net_debit_minor` | integer | yes |
| `DrillEntry` | `project_code` | string or null | yes |
| `DrillEntry` | `reference` | string or null | yes |
| `DrillEntry` | `source_document` | DrillSourceDocument or null | yes |
| `DrillParams` | `date_from` | date or null | yes |
| `DrillParams` | `date_to` | date | yes |
| `DrillParams` | `line_code` | string | yes |
| `DrillParams` | `statement` | string (one of `pl`, `bs`, `cf`) | yes |
| `DrillSourceDocument` | `id` | integer | yes |
| `DrillSourceDocument` | `link` | string or null | yes |
| `DrillSourceDocument` | `number` | string | yes |
| `DrillSourceDocument` | `type` | string | yes |
| `ExportRun` | `company_id` | integer | yes |
| `ExportRun` | `format` | string (one of `csv`, `zip`, `screen`) | yes |
| `ExportRun` | `generated_at` | datetime | yes |
| `ExportRun` | `generated_by` | UserRef or null | yes |
| `ExportRun` | `id` | integer | yes |
| `ExportRun` | `kind` | string | yes |
| `ExportRun` | `ledger_fingerprint` | string | yes |
| `ExportRun` | `management_account_id` | integer or null | yes |
| `ExportRun` | `parameters` | object | yes |
| `ExportRunPage` | `items` | array of ExportRun | yes |
| `ExportRunPage` | `total` | integer | yes |
| `Forecast` | `accounts` | array of object | yes |
| `Forecast` | `actuals_through` | string | yes |
| `Forecast` | `allowed_actions` | array of string (one of `edit_lines`, `submit`, `approve`, `reject`, `copy`, `export`) | yes |
| `Forecast` | `approved_at` | datetime or null | yes |
| `Forecast` | `approved_by` | UserRef or null | yes |
| `Forecast` | `assumptions` | array of object | yes |
| `Forecast` | `base_budget_code` | string | yes |
| `Forecast` | `base_budget_id` | integer | yes |
| `Forecast` | `code` | string | yes |
| `Forecast` | `company_code` | string | yes |
| `Forecast` | `company_id` | integer | yes |
| `Forecast` | `copied_from_id` | integer or null | yes |
| `Forecast` | `currency_code` | string | yes |
| `Forecast` | `editable_months` | array of string | yes |
| `Forecast` | `fiscal_year` | integer | yes |
| `Forecast` | `id` | integer | yes |
| `Forecast` | `labels` | array of string | yes |
| `Forecast` | `months` | array of object | yes |
| `Forecast` | `name` | string | yes |
| `Forecast` | `notes` | array of string | yes |
| `Forecast` | `prepared_at` | datetime or null | yes |
| `Forecast` | `prepared_by` | UserRef or null | yes |
| `Forecast` | `profit` | object | yes |
| `Forecast` | `reject_reason` | string or null | yes |
| `Forecast` | `rejected_at` | datetime or null | yes |
| `Forecast` | `rejected_by` | UserRef or null | yes |
| `Forecast` | `sign_convention` | string | yes |
| `Forecast` | `status` | string (one of `draft`, `submitted`, `approved`, `rejected`) | yes |
| `Forecast` | `submitted_at` | datetime or null | yes |
| `Forecast` | `submitted_by` | UserRef or null | yes |
| `ForecastHeader` | `actuals_through` | string | yes |
| `ForecastHeader` | `allowed_actions` | array of string (one of `edit_lines`, `submit`, `approve`, `reject`, `copy`, `export`) | yes |
| `ForecastHeader` | `approved_at` | datetime or null | yes |
| `ForecastHeader` | `approved_by` | UserRef or null | yes |
| `ForecastHeader` | `base_budget_code` | string | yes |
| `ForecastHeader` | `base_budget_id` | integer | yes |
| `ForecastHeader` | `code` | string | yes |
| `ForecastHeader` | `company_code` | string | yes |
| `ForecastHeader` | `company_id` | integer | yes |
| `ForecastHeader` | `copied_from_id` | integer or null | yes |
| `ForecastHeader` | `fiscal_year` | integer | yes |
| `ForecastHeader` | `id` | integer | yes |
| `ForecastHeader` | `labels` | array of string | yes |
| `ForecastHeader` | `name` | string | yes |
| `ForecastHeader` | `prepared_at` | datetime or null | yes |
| `ForecastHeader` | `prepared_by` | UserRef or null | yes |
| `ForecastHeader` | `reject_reason` | string or null | yes |
| `ForecastHeader` | `rejected_at` | datetime or null | yes |
| `ForecastHeader` | `rejected_by` | UserRef or null | yes |
| `ForecastHeader` | `status` | string (one of `draft`, `submitted`, `approved`, `rejected`) | yes |
| `ForecastHeader` | `submitted_at` | datetime or null | yes |
| `ForecastHeader` | `submitted_by` | UserRef or null | yes |
| `ForecastPage` | `items` | array of ForecastHeader | yes |
| `ForecastPage` | `total` | integer | yes |
| `Integrity` | `checks` | array of IntegrityCheck | yes |
| `Integrity` | `ok` | boolean | yes |
| `Integrity` | `unmapped_accounts` | array of UnmappedAccount | yes |
| `IntegrityCheck` | `code` | string | yes |
| `IntegrityCheck` | `detail` | string | yes |
| `IntegrityCheck` | `ok` | boolean | yes |
| `Kpi` | `code` | string | yes |
| `Kpi` | `drill` | object | yes |
| `Kpi` | `formula` | string | yes |
| `Kpi` | `label` | string | yes |
| `Kpi` | `month` | integer or string or null | yes |
| `Kpi` | `reason` | string or null | yes |
| `Kpi` | `unit` | string (one of `minor`, `pct`) | yes |
| `Kpi` | `ytd` | integer or string or null | yes |
| `Kpi` | `ytd_reason` | string or null | yes |
| `Kpis` | `allowed_actions` | array of string (one of `drill`, `export`) | yes |
| `Kpis` | `company_code` | string | yes |
| `Kpis` | `company_id` | integer | yes |
| `Kpis` | `currency_code` | string | yes |
| `Kpis` | `date_from` | date | yes |
| `Kpis` | `date_to` | date | yes |
| `Kpis` | `integrity_ok` | boolean | yes |
| `Kpis` | `kpis` | array of Kpi | yes |
| `Kpis` | `labels` | array of string | yes |
| `Kpis` | `note` | string | yes |
| `Kpis` | `period` | string | yes |
| `LedgerChange` | `changed` | boolean | yes |
| `LedgerChange` | `entries_added` | integer | yes |
| `LedgerChange` | `message` | string or null | yes |
| `LineBudget` | `month` | VarianceCell | yes |
| `LineBudget` | `ytd` | VarianceCell | yes |
| `LineInput` | `account_code` | string (min length 1; max length 20) | yes |
| `LineInput` | `amount_minor` | integer (min -10000000000000; max 10000000000000) or null | no |
| `LineInput` | `period` | string (pattern `^\d{4}-(0[1-9]\|1[0-2])$`) | yes |
| `Pack` | `allowed_actions` | array of string (one of `comment`, `submit`, `issue`, `return`, `export`) | yes |
| `Pack` | `budget` | object or null | yes |
| `Pack` | `budget_id` | integer or null | yes |
| `Pack` | `company_code` | string | yes |
| `Pack` | `company_id` | integer | yes |
| `Pack` | `currency_code` | string | yes |
| `Pack` | `date_from` | date | yes |
| `Pack` | `date_to` | date | yes |
| `Pack` | `fiscal_year` | integer | yes |
| `Pack` | `forecast_version` | object or null | yes |
| `Pack` | `forecast_version_id` | integer or null | yes |
| `Pack` | `id` | integer | yes |
| `Pack` | `integrity` | Integrity | yes |
| `Pack` | `issued_at` | datetime or null | yes |
| `Pack` | `issued_by` | UserRef or null | yes |
| `Pack` | `issued_fingerprint` | string or null | yes |
| `Pack` | `labels` | array of string | yes |
| `Pack` | `ledger_change` | LedgerChange | yes |
| `Pack` | `ledger_fingerprint` | string | yes |
| `Pack` | `period` | string | yes |
| `Pack` | `period_id` | integer | yes |
| `Pack` | `prepared_at` | datetime or null | yes |
| `Pack` | `prepared_by` | UserRef or null | yes |
| `Pack` | `return_reason` | string or null | yes |
| `Pack` | `returned_at` | datetime or null | yes |
| `Pack` | `returned_by` | UserRef or null | yes |
| `Pack` | `section_order` | array of string (one of `kpis`, `profit_and_loss`, `balance_sheet`, `cash_flow`, `trial_balance`, `project_profitability`, `budget_variance`, `forecast`) | yes |
| `Pack` | `sections` | object of PackSectionOut | yes |
| `Pack` | `status` | string (one of `draft`, `in_review`, `issued`, `returned`) | yes |
| `Pack` | `submitted_at` | datetime or null | yes |
| `Pack` | `submitted_by` | UserRef or null | yes |
| `PackComment` | `author` | UserRef or null | yes |
| `PackComment` | `body` | string | yes |
| `PackComment` | `created_at` | datetime | yes |
| `PackComment` | `id` | integer | yes |
| `PackComment` | `line_code` | string or null | yes |
| `PackComment` | `section` | string | yes |
| `PackCommentInput` | `body` | string (max length 4000) | yes |
| `PackCommentInput` | `line_code` | string (min length 1; max length 60) or null | no |
| `PackCommentInput` | `section` | string (one of `kpis`, `profit_and_loss`, `balance_sheet`, `cash_flow`, `trial_balance`, `project_profitability`, `budget_variance`, `forecast`) | yes |
| `PackHeader` | `allowed_actions` | array of string (one of `comment`, `submit`, `issue`, `return`, `export`) | yes |
| `PackHeader` | `budget_id` | integer or null | yes |
| `PackHeader` | `company_code` | string | yes |
| `PackHeader` | `company_id` | integer | yes |
| `PackHeader` | `fiscal_year` | integer | yes |
| `PackHeader` | `forecast_version_id` | integer or null | yes |
| `PackHeader` | `id` | integer | yes |
| `PackHeader` | `issued_at` | datetime or null | yes |
| `PackHeader` | `issued_by` | UserRef or null | yes |
| `PackHeader` | `issued_fingerprint` | string or null | yes |
| `PackHeader` | `period` | string | yes |
| `PackHeader` | `period_id` | integer | yes |
| `PackHeader` | `prepared_at` | datetime or null | yes |
| `PackHeader` | `prepared_by` | UserRef or null | yes |
| `PackHeader` | `return_reason` | string or null | yes |
| `PackHeader` | `returned_at` | datetime or null | yes |
| `PackHeader` | `returned_by` | UserRef or null | yes |
| `PackHeader` | `status` | string (one of `draft`, `in_review`, `issued`, `returned`) | yes |
| `PackHeader` | `submitted_at` | datetime or null | yes |
| `PackHeader` | `submitted_by` | UserRef or null | yes |
| `PackPage` | `items` | array of PackHeader | yes |
| `PackPage` | `total` | integer | yes |
| `PackSectionOut` | `code` | string (one of `kpis`, `profit_and_loss`, `balance_sheet`, `cash_flow`, `trial_balance`, `project_profitability`, `budget_variance`, `forecast`) | yes |
| `PackSectionOut` | `comments` | array of PackComment | yes |
| `PackSectionOut` | `data` | any | yes |
| `PackSectionOut` | `note` | string or null | yes |
| `PackSectionOut` | `title` | string | yes |
| `ProjectProfitability` | `allowed_actions` | array of string (one of `drill`, `export`) | yes |
| `ProjectProfitability` | `as_at` | date | yes |
| `ProjectProfitability` | `company_code` | string | yes |
| `ProjectProfitability` | `company_id` | integer | yes |
| `ProjectProfitability` | `currency_code` | string | yes |
| `ProjectProfitability` | `honesty` | array of string | yes |
| `ProjectProfitability` | `items` | array of object | yes |
| `ProjectProfitability` | `labels` | object of string | yes |
| `ProjectProfitability` | `notes` | array of string | yes |
| `ProjectProfitability` | `tie_out_agrees` | boolean | yes |
| `ProjectProfitability` | `total` | integer | yes |
| `Scenario` | `accounts` | array of object | yes |
| `Scenario` | `allowed_actions` | array of string (one of `edit_assumptions`, `create_version`) | yes |
| `Scenario` | `assumptions` | array of object | yes |
| `Scenario` | `base_version` | object | yes |
| `Scenario` | `base_version_code` | string | yes |
| `Scenario` | `base_version_id` | integer | yes |
| `Scenario` | `by_driver` | object of object of integer | yes |
| `Scenario` | `code` | string | yes |
| `Scenario` | `company_code` | string | yes |
| `Scenario` | `company_id` | integer | yes |
| `Scenario` | `created_at` | datetime | yes |
| `Scenario` | `created_by` | UserRef or null | yes |
| `Scenario` | `currency_code` | string | yes |
| `Scenario` | `id` | integer | yes |
| `Scenario` | `label` | string | yes |
| `Scenario` | `labels` | array of string | yes |
| `Scenario` | `months` | array of object | yes |
| `Scenario` | `name` | string | yes |
| `Scenario` | `notes` | array of string | yes |
| `Scenario` | `profit` | object | yes |
| `ScenarioHeader` | `allowed_actions` | array of string (one of `edit_assumptions`, `create_version`) | yes |
| `ScenarioHeader` | `base_version_code` | string | yes |
| `ScenarioHeader` | `base_version_id` | integer | yes |
| `ScenarioHeader` | `code` | string | yes |
| `ScenarioHeader` | `company_code` | string | yes |
| `ScenarioHeader` | `company_id` | integer | yes |
| `ScenarioHeader` | `created_at` | datetime | yes |
| `ScenarioHeader` | `created_by` | UserRef or null | yes |
| `ScenarioHeader` | `id` | integer | yes |
| `ScenarioHeader` | `label` | string | yes |
| `ScenarioHeader` | `name` | string | yes |
| `ScenarioPage` | `items` | array of ScenarioHeader | yes |
| `ScenarioPage` | `total` | integer | yes |
| `Statement` | `allowed_actions` | array of string (one of `drill`, `export`) | yes |
| `Statement` | `as_at` | date or null | yes |
| `Statement` | `budget` | StatementBudget or null | no |
| `Statement` | `company_code` | string | yes |
| `Statement` | `company_id` | integer | yes |
| `Statement` | `comparative_ranges` | object of DateRange | yes |
| `Statement` | `currency_code` | string | yes |
| `Statement` | `date_from` | date or null | yes |
| `Statement` | `date_to` | date | yes |
| `Statement` | `definition_code` | string | yes |
| `Statement` | `integrity` | Integrity | yes |
| `Statement` | `labels` | array of string | yes |
| `Statement` | `lines` | array of StatementLine | yes |
| `Statement` | `notes` | object of integer or string | yes |
| `Statement` | `policies` | array of string | yes |
| `Statement` | `show_zero` | boolean | yes |
| `Statement` | `statement` | string (one of `pl`, `bs`, `cf`) | yes |
| `StatementBudget` | `available` | boolean | yes |
| `StatementBudget` | `budget_code` | string or null | no |
| `StatementBudget` | `budget_id` | integer or null | no |
| `StatementBudget` | `label` | string or null | no |
| `StatementBudget` | `lines` | object of LineBudget | yes |
| `StatementLine` | `amount` | string | yes |
| `StatementLine` | `amount_minor` | integer | yes |
| `StatementLine` | `code` | string | yes |
| `StatementLine` | `comparatives` | object of integer | yes |
| `StatementLine` | `drill` | DrillParams or null | no |
| `StatementLine` | `drillable` | boolean | yes |
| `StatementLine` | `label` | string | yes |
| `StatementLine` | `line_type` | string | yes |
| `TrialBalanceColumns` | `allowed_actions` | array of string (one of `drill`, `export`) | yes |
| `TrialBalanceColumns` | `closing_credit_total_minor` | integer | yes |
| `TrialBalanceColumns` | `closing_debit_total_minor` | integer | yes |
| `TrialBalanceColumns` | `company_code` | string | yes |
| `TrialBalanceColumns` | `company_id` | integer | yes |
| `TrialBalanceColumns` | `currency_code` | string | yes |
| `TrialBalanceColumns` | `date_from` | date | yes |
| `TrialBalanceColumns` | `date_to` | date | yes |
| `TrialBalanceColumns` | `include_zero` | boolean | yes |
| `TrialBalanceColumns` | `integrity` | Integrity | yes |
| `TrialBalanceColumns` | `labels` | array of string | yes |
| `TrialBalanceColumns` | `opening_credit_total_minor` | integer | yes |
| `TrialBalanceColumns` | `opening_debit_total_minor` | integer | yes |
| `TrialBalanceColumns` | `period_credit_total_minor` | integer | yes |
| `TrialBalanceColumns` | `period_debit_total_minor` | integer | yes |
| `TrialBalanceColumns` | `policies` | array of string | yes |
| `TrialBalanceColumns` | `rows` | array of TrialBalanceColumnsRow | yes |
| `TrialBalanceColumnsRow` | `account_id` | integer | yes |
| `TrialBalanceColumnsRow` | `account_type` | string | yes |
| `TrialBalanceColumnsRow` | `closing_credit_minor` | integer | yes |
| `TrialBalanceColumnsRow` | `closing_debit_minor` | integer | yes |
| `TrialBalanceColumnsRow` | `code` | string | yes |
| `TrialBalanceColumnsRow` | `name` | string | yes |
| `TrialBalanceColumnsRow` | `opening_credit_minor` | integer | yes |
| `TrialBalanceColumnsRow` | `opening_debit_minor` | integer | yes |
| `TrialBalanceColumnsRow` | `period_credit_minor` | integer | yes |
| `TrialBalanceColumnsRow` | `period_debit_minor` | integer | yes |
| `UnmappedAccount` | `account_id` | integer | yes |
| `UnmappedAccount` | `account_type` | string | yes |
| `UnmappedAccount` | `amount_minor` | integer | yes |
| `UnmappedAccount` | `code` | string | yes |
| `UnmappedAccount` | `name` | string | yes |
| `VarianceCell` | `actual_minor` | integer | yes |
| `VarianceCell` | `budget_minor` | integer | yes |
| `VarianceCell` | `status` | string (one of `favourable`, `adverse`, `on_budget`) | yes |
| `VarianceCell` | `variance_minor` | integer | yes |
| `VarianceCell` | `variance_pct` | string or null | yes |
| `VarianceCell` | `variance_pct_reason` | string or null | yes |

### 25.4 Statements, trial balance, drill-down and KPIs

Every figure is read from `ledger_entries` when asked, per company in its functional currency, with the integrity block, the honesty labels and `allowed_actions` on every response. A project manager holds none of these permissions.

#### GET /api/v1/reports/balance-sheet

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.read`. As at `as_at`, cumulative from the ledger. Assets positive, liabilities negative, equity positive; net assets equal total equity. With `compare=true` each line carries `comparatives.prior_month_end`. `notes.retention_due_after_more_than_one_year_minor` is Day 6's retention disclosure. Unmapped accounts appear on an "Unmapped accounts" line and fail the integrity block.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `as_at`: date or null; `compare`: boolean (default false); `show_zero`: boolean (default false).
- **Response schema:** 200 `Statement`.
- **Validation:** `company_id` required; `as_at` required by the service (422 `validation_error`). Cumulative from the ledger; `retained_earnings_bf` is account 3100 plus every P&L-account entry dated before the financial year start, and `profit_for_period` is the P&L from the year start to `as_at`, so the sheet balances before any year-end transfer exists. `compare=true` adds `comparatives.prior_month_end` to every line. `notes.retention_due_after_more_than_one_year_minor` is Day 6's retention schedule, not recomputed. Assets +, liabilities -, equity +.
- **Permissions:** `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `validation_error`.
- **Database effects:** Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored. Also the Day 6 retention schedule (`project_retention`, `contract_milestones`, read-only).
- **Audit effects:** None.

#### GET /api/v1/reports/cash-flow

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.read`. The period must lie within one financial year (422 `range_crosses_financial_year`). Opening cash + net increase = closing cash; any difference shows as an "Unclassified movement" line and fails integrity. Inflows positive, outflows negative. `comparatives.ytd` is the financial year to date.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `date_from`: date or null; `date_to`: date or null; `show_zero`: boolean (default false).
- **Response schema:** 200 `Statement`.
- **Validation:** `company_id` required; `date_from` and `date_to` required by the service (422 `validation_error`). The period must lie within one financial year (422 `range_crosses_financial_year`). Indirect method; opening cash is the balance the day before `date_from`; opening cash + net increase must equal the ledger's cash at `date_to`, else an `unclassified_movement` line appears and the integrity block fails. Stated simplifications: disposals are not modelled; realised FX on conversions between bank accounts stays in operating cash flow; intercompany and suspense movements are operating.
- **Permissions:** `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `validation_error`, `range_crosses_financial_year`.
- **Database effects:** Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored.
- **Audit effects:** None.

#### GET /api/v1/reports/drill

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.read`. A subtotal drills to its component lines; any other line to its accounts, and (with `include_entries=true`, or `account_id` for one account) to the ledger entries behind each account with journal links (`/gl/journals/{id}`) and the source document (supplier invoice, payment, customer invoice, receipt, payroll run, expense claim) where one exists. Use the `drill` parameters a statement line returns; add `column=ytd` (P&L, cash flow) or `column=prior_month_end` (balance sheet) for a comparative. Σ accounts = the line; Σ components = the subtotal; `sign * entries_total_net_debit_minor = amount_minor`. Balance sheet: pass `as_at` (or `date_to`); `date_from` is ignored.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `statement`: string (one of `pl`, `bs`, `cf`); `line`: string (min length 1; max length 60); `date_from`: date or null; `date_to`: date or null; `as_at`: date or null; `column`: string (one of `amount`, `ytd`, `prior_month_end`) (default amount); `include_entries`: boolean (default false); `account_id`: integer (min 1; max 2147483647) or null.
- **Response schema:** 200 `Drill`.
- **Validation:** `company_id`, `statement` (`pl`, `bs` or `cf`) and `line` (1 to 60 characters) required. P&L and cash flow need `date_from` and `date_to`; a balance sheet needs `as_at` (or `date_to`) and ignores `date_from`. `column`: `amount` (default), `ytd` (P&L, cash flow) or `prior_month_end` (balance sheet). `include_entries=true`, or `account_id` for one account, adds the ledger entries behind each account with `journal_link` (`/gl/journals/{id}`) and `source_document` where one exists. A subtotal drills to its component lines; the line `unmapped_accounts` to the accounts the definition does not cover; `tax` to nothing (`kind` `none`). Σ accounts = the line, Σ components = the subtotal, and `sign` x `entries_total_net_debit_minor` = `amount_minor`. An unknown line code is 404; an `account_id` not in the line is 404 `not_found`.
- **Permissions:** `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `validation_error`.
- **Database effects:** Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored. Plus the source documents named in `source_document` (supplier invoice, credit note, customer invoice, receipt, payroll run, expense claim), read-only.
- **Audit effects:** None.

#### GET /api/v1/reports/kpis

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.read`. Revenue, gross margin %, operating margin %, cash and net current assets for the month `period` (`YYYY-MM`), each with its stated formula and drill parameters. Percentages are 2-dp strings, null with a reason when revenue is 0. 404 for a month the company has no period for.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `period`: string (pattern `^\d{4}-(0[1-9]|1[0-2])$`) or null.
- **Response schema:** 200 `Kpis`.
- **Validation:** `company_id` required; `period` (`YYYY-MM`) required by the service (422 `validation_error`); a month the company has no period for is 404 `not_found`. Five KPIs, each with its stated `formula` and drill parameters: revenue (income lines of the P&L), gross margin % and operating margin % (profit / revenue x 100, 2 dp `HALF_UP` from the unrounded integers; `null` with a reason when revenue is 0), cash (`cash_at_bank` at the month end) and net current assets (`current_assets` + `current_liabilities`). Month and year to date. No KPI is stored and there is no KPI history.
- **Permissions:** `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `validation_error`; 409 `report_definition_missing`, `report_definition_incomplete` (the seeded statement definitions are absent or lack a line).
- **Database effects:** Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored.
- **Audit effects:** None.

#### GET /api/v1/reports/profit-and-loss

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.read` (and `budgets.read` with `budget_id`). The period `date_from`..`date_to` must lie within one financial year (422 `range_crosses_financial_year`). Each line carries `comparatives.ytd` (financial year start to `date_to`). With `budget_id` the response adds `budget`: per line code the month and year-to-date actual, budget, variance, variance % and favourable / adverse from the variance engine (the range must be whole months of the budget's year, 422 `range_not_period_aligned`); the integrity block then also checks that the variance actuals equal the statement. Income is positive, costs negative, FX gains positive. Policies, labels (incl. the synthetic budget label) and drill parameters per line are returned.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `date_from`: date or null; `date_to`: date or null; `budget_id`: integer (min 1; max 2147483647) or null; `show_zero`: boolean (default false).
- **Response schema:** 200 `Statement`.
- **Validation:** `company_id` required; `date_from` and `date_to` required by the service (422 `validation_error`). The period must lie within one financial year (422 `range_crosses_financial_year`, with `financial_year_start` and `financial_year_end` beside the code). With `budget_id` the variance engine also checks the range against the **budget's** financial year: a range that starts before or ends after that year is 422 `range_crosses_financial_year` even when it is a single whole month and lies inside one financial year of its own (for example October 2026 with a budget of another year); only a range inside the budget's year that does not start on the first day and end on the last day of months is 422 `range_not_period_aligned`. The budget must be of the company (404 `not_found`), and the integrity block gains `budget_variance_agrees_pl`. Lines whose amount is 0 in every column are hidden unless `show_zero`; subtotals, `tax`, `investing` and `financing` always show. Signs: income +, costs -, FX net gain +.
- **Permissions:** `reports.read` in the company; also `budgets.read` when `budget_id` is given (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `validation_error`, `range_crosses_financial_year`, `range_not_period_aligned`.
- **Database effects:** Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored. With `budget_id` also `budgets` and `budget_lines`.
- **Audit effects:** None.

#### GET /api/v1/reports/trial-balance

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.read` in the company. Opening, period debit and credit and closing columns for `date_from`..`date_to` from `ledger_entries`; the closing column equals Day 2's trial balance for `date_to` (`trial_balance_matches_ledger`). An account that cleared to 0.00 in the range still shows; `include_zero` adds every other 0.00 account. Carries the integrity block, the honesty labels and `allowed_actions`.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `date_from`: date or null; `date_to`: date or null; `include_zero`: boolean (default false).
- **Response schema:** 200 `TrialBalanceColumns`.
- **Validation:** `company_id` required. `date_from` and `date_to` are optional in OpenAPI but required by the service (422 `validation_error` "date_from is required."); `date_from` after `date_to` is 422 `validation_error`. The range may span financial years (Day 2 has no year-end roll-forward). An account that cleared to 0.00 in the range is still listed; `include_zero` adds every other 0.00 account. The integrity block's `trial_balance_matches_ledger` compares the closing columns with Day 2's trial balance for `date_to`.
- **Permissions:** `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `validation_error`.
- **Database effects:** Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored.
- **Audit effects:** None.

### 25.5 Project profitability (scenario F)

One row per project from Day 6's engines; the one report a project manager can read.

#### GET /api/v1/reports/project-profitability

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.projects.read` (project managers hold it; they do not hold `reports.read`, so they get 403 on the statements). One row per project as at `as_at`: Day 6's portfolio row and `project_finance_summary` figures unchanged (`figures` = the 24 scenario-F keys, plus the actual cost and open commitments breakdowns), the ledger tie-out per project and the take-on shown separately ("pre-ledger take-on — not posted to this ledger"). Work-in-progress, earned revenue and the onerous provision are illustrative and not posted. Rows link to `/projects/{id}`.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `as_at`: date or null.
- **Response schema:** 200 `ProjectProfitability`.
- **Validation:** `company_id` required; `as_at` required by the service (422 `validation_error`). One row per project of the company: Day 6's `portfolio` row and `project_finance_summary` figures unchanged (`figures` = the 24 scenario-F keys, plus `actual_cost_breakdown` and `open_commitments_breakdown`); this report adds no arithmetic to them. `tie_out` is an independent read of the ledger per project (posted actual cost and posted 4000 revenue) with `agrees`; `take_on` shows Day 6's take-on amounts separately as "pre-ledger take-on — not posted to this ledger". Work-in-progress, earned revenue and the onerous provision are labelled illustrative and not posted. Each row's `link` is `/projects/{id}`.
- **Permissions:** `reports.projects.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`, `PROJECT_MANAGER`). A project manager gets 403 on every other report here.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `validation_error`.
- **Database effects:** Read-only: `ledger_entries`, `journal_headers`, `chart_of_accounts`, `financial_periods`, `report_definitions`, `report_lines`, `report_line_accounts`. Nothing is written and no figure is stored. Plus `projects`, `project_take_ons`, `project_budgets`, `project_forecasts`, `work_in_progress`, purchase orders (read by Day 6's engines).
- **Audit effects:** None.

### 25.6 Exports and the report-run log

CSV for every report, the pack as a ZIP (25.7); each export is generated by the same engine call as the screen and writes a `report_runs` row.

#### GET /api/v1/exports

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.export`. The company's `report_runs`, newest first: kind, parameters, format (csv, zip or screen for an issued pack), who, when and the ledger fingerprint (`count:max_id:sum_debit` of the ledger entries up to the report date). A run holds no figure.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `ExportRunPage`.
- **Validation:** `company_id` required. Newest first, at most 200 rows; there is no `limit` or `offset`. A run holds no figure. Packs issued appear with format `screen`.
- **Permissions:** `reports.export` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `report_runs`, `users`.
- **Audit effects:** None.

#### GET /api/v1/reports/{kind}/export

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.export` plus the read permission of the report. `kind`: trial-balance, profit-and-loss, balance-sheet, cash-flow, budget-variance, project-profitability, forecast. `format` must be `csv` (422 `unsupported_format` otherwise; XLSX and server-side PDF are not built). Parameters as the screen: trial-balance `date_from`, `date_to`, `include_zero`; profit-and-loss and cash-flow `date_from`, `date_to`, `show_zero`; balance-sheet `as_at`, `compare`, `show_zero`; budget-variance `budget_id`, `date_from`, `date_to`; project-profitability `as_at`; forecast `version_id`. The file is generated by the same engine call as the screen (`text/csv`, `Content-Disposition`; headers `X-Report-Run-Id`, `X-Ledger-Fingerprint`) and writes a `report_runs` row (see `GET /exports`) and an audit row. Money columns are minor units plus a 2-decimal `amount`.
- **Request schema:** Path: `kind`: string. Query: `company_id`: integer (min 1; max 2147483647); `format`: string (max length 10) (default csv); `date_from`: date or null; `date_to`: date or null; `as_at`: date or null; `include_zero`: boolean (default false); `show_zero`: boolean (default false); `compare`: boolean (default false); `budget_id`: integer (min 1; max 2147483647) or null; `version_id`: integer (min 1; max 2147483647) or null.
- **Response schema:** 200 `text/csv` file.
- **Validation:** `kind` must be one of `trial-balance`, `profit-and-loss`, `balance-sheet`, `cash-flow`, `budget-variance`, `project-profitability`, `forecast` (422 `invalid_kind`, with `kinds`). `format` must be `csv` (422 `unsupported_format`; XLSX and server-side PDF are not built). Parameters as the screen: trial-balance `date_from`, `date_to`, `include_zero`; profit-and-loss and cash-flow `date_from`, `date_to`, `show_zero` (profit-and-loss also `budget_id`); balance-sheet `as_at`, `compare`, `show_zero`; budget-variance `budget_id`, `date_from`, `date_to`; project-profitability `as_at`; forecast `version_id`. A missing required date or id is an engine error (a 404 or a 422, not always the same code as the screen route). The file is generated by the same engine call as the screen: UTF-8, CRLF, a header row, money as `*_minor` plus a 2-decimal `amount`; a text cell starting `=`, `+`, `-` or `@` is prefixed with an apostrophe **unless it parses as a number** (`engines/reporting/export.py` `_safe`: `and not _is_number(text)`), so a numeric text such as `-5` or `+3.20` is written unchanged and a spreadsheet reads it as a number, not a formula.
- **Permissions:** `reports.export` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `AUDITOR`) **and** the read permission of the kind: `reports.read` for trial-balance, profit-and-loss, balance-sheet and cash-flow; `budgets.read` for budget-variance; `reports.projects.read` for project-profitability; `forecasts.read` for forecast.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `invalid_kind`, `unsupported_format`, plus the engine errors of the report's own route (`validation_error`, `range_crosses_financial_year`, `range_not_period_aligned`, `invalid_date`).
- **Database effects:** Writes one `report_runs` row (kind, parameters, format `csv`, the ledger fingerprint, the user and time; no figure) and one `audit_logs` row; reads the ledger as the screen does. Response headers `Content-Disposition`, `X-Report-Run-Id` and `X-Ledger-Fingerprint`.
- **Audit effects:** `report_run.exported`, `detail_json` `{kind, format, management_account_id}`.

### 25.7 Management accounts packs

The monthly pack is workflow state plus commentary; every figure is composed live when the pack is read.

#### GET /api/v1/management-accounts

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.read`. Newest month first. `allowed_actions`: comment, submit, issue (not for the preparer), return, export - what the server would accept from you.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `PackPage`.
- **Validation:** `company_id` required. Newest month first. `allowed_actions` per row: `comment`, `submit`, `issue`, `return`, `export`, what the server would accept from the caller now (`issue` is omitted for the preparer).
- **Permissions:** `reports.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `management_accounts`, `financial_periods`, `users`.
- **Audit effects:** None.

#### POST /api/v1/management-accounts

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `management_accounts.prepare`. A draft pack for the company and month (`YYYY-MM`); the budget and forecast version default to the year's approved budget and latest approved forecast. 409 `pack_exists` while a non-returned pack exists for the month (a returned pack is final). Audited.
- **Request schema:** Body: `PackCreate` (section 25.3).
- **Response schema:** 201 `Pack`.
- **Validation:** Body `PackCreate` (25.3): `company_id`, `period` (`YYYY-MM`), optional `budget_id` and `forecast_version_id`. The company needs a period for the month (404 `not_found`). The budget and forecast version, when given, must be of the company and the month's financial year (422 `validation_error`); when omitted they default to the year's approved budget and latest approved forecast version (or none). One non-returned pack per company and month (409 `pack_exists`; a returned pack is final and a new one may then be created). Created as a `draft`.
- **Permissions:** `management_accounts.prepare` in the company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `validation_error`; 409 `pack_exists`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Inserts one `management_accounts` row, status `draft`, preparer the caller. Stores no figure.
- **Audit effects:** `management_account.created`, `detail_json` `{period, budget_id, forecast_version_id}`.

#### GET /api/v1/management-accounts/{pack_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.read`. The pack is composed live from the ledger now: KPIs, P&L (month and YTD with budget and variance), balance sheet, cash flow, trial balance, project profitability, budget versus actual and the forecast outturn, each section with its commentary. An issued pack carries `ledger_change`: when the ledger has changed since issue (`changed`, `entries_added`, `message` "the ledger has changed since this pack was issued (n entries)"). The integrity block merges the statements' checks.
- **Request schema:** Path: `pack_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Pack`.
- **Validation:** Path id only. The pack is composed from the ledger at the moment of the read: eight sections (`kpis`, `profit_and_loss`, `balance_sheet`, `cash_flow`, `trial_balance`, `project_profitability`, `budget_variance`, `forecast`), each with its commentary. An issued pack recomputes the ledger fingerprint; when it differs from `issued_fingerprint`, `ledger_change` is `{changed: true, entries_added, message}` with the message "the ledger has changed since this pack was issued (n entries)". The integrity block merges the statements' checks. The pack stores no figure.
- **Permissions:** `reports.read` in the pack's company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `management_accounts`, `management_account_comments`, `budgets`, `budget_lines`, `forecast_versions`, `forecast_lines`, `ledger_entries` and the statement definitions. Nothing is written.
- **Audit effects:** None.

#### PUT /api/v1/management-accounts/{pack_id}/comments

- **Method:** PUT. Success status: 200.
- **Purpose:** Needs `management_accounts.prepare`. Each `{section, line_code?, body}` replaces the comment of the same section and line; an empty body removes it. Draft or in-review packs only (409 `invalid_status`). Audited.
- **Request schema:** Path: `pack_id`: integer (min 1; max 2147483647). Body: `PackComments` (section 25.3).
- **Response schema:** 200 `Pack`.
- **Validation:** Body `PackComments` (25.3): each `{section, line_code?, body}` replaces the comment of the same section and line; an empty body removes it. `section` must be one of the eight section codes; any other value is FastAPI's 422 list body (`loc`, `msg`, `type`; section 2), not a Day 8 code (the engine's `invalid_section` check sits behind the schema and is not reachable through the API; probed with TestClient). Draft or in-review packs only (409 `invalid_status`); an issued or returned pack is frozen (also a database trigger).
- **Permissions:** `management_accounts.prepare` in the pack's company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 409 `conflict`.
- **Database effects:** One transaction. Inserts, replaces or deletes `management_account_comments` rows of the pack.
- **Audit effects:** `management_account.comments_set`, `detail_json` `{sections}`.

#### GET /api/v1/management-accounts/{pack_id}/export

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `reports.export` and `reports.read`. `format=zip` (422 `unsupported_format` otherwise). One CSV per section written from the sections the pack composed, a README with the honesty labels and fingerprint, and a manifest with each file's SHA-256 (stdlib `zipfile`). Writes a `report_runs` row. Works for a pack in any status.
- **Request schema:** Path: `pack_id`: integer (min 1; max 2147483647). Query: `format`: string (max length 10) (default zip).
- **Response schema:** 200 `application/zip` file.
- **Validation:** Path id; `format` must be `zip` (422 `unsupported_format`). Works for a pack in any status. The ZIP holds one CSV per section that has data, written from the sections the pack composed (`01-kpis.csv` ... `08-forecast.csv`, names as in `engines/reporting/export.py` `PACK_FILES`), a `README.txt` with the honesty labels, the fingerprint and the commentary, and `manifest.json` with each file's SHA-256 (stdlib `zipfile`; entries are timestamped 1980-01-01 so the archive is reproducible). Response headers as for a report export. No server-side PDF is built: the pack page prints from the browser.
- **Permissions:** `reports.export` and `reports.read` in the pack's company (`GROUP_FD`, `FD`, `FC`, `FM`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `unsupported_format`.
- **Database effects:** Writes one `report_runs` row (kind `management-accounts`, format `zip`, linked to the pack) and one `audit_logs` row; reads the ledger as the pack does.
- **Audit effects:** `report_run.exported`, `detail_json` `{kind, format, management_account_id}`.

#### POST /api/v1/management-accounts/{pack_id}/issue

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `management_accounts.issue`. In review to issued by a user other than the preparer (403 `segregation_of_duties`). Stores the ledger fingerprint and writes a `report_runs` row. An issued pack is frozen. Audited.
- **Request schema:** Path: `pack_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Pack`.
- **Validation:** Path id only. The permission is judged first (403 `forbidden`), then status `in_review` (409 `invalid_status`), then the preparer is refused (403 `segregation_of_duties`). Stores the ledger fingerprint (`count:max_id:sum_debit` of the company's ledger entries up to the end of the pack's month). An issued pack is frozen, with its commentary.
- **Permissions:** `management_accounts.issue` in the pack's company (`GROUP_FD`, `FD`, `FC`), and a user other than the preparer (database CHECK `ck_management_accounts_issuer_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`.
- **Database effects:** One transaction. Sets the pack `issued` with the issuer, time and `issued_fingerprint`; inserts one `report_runs` row (kind `management-accounts`, format `screen`, parameters `{pack_id, period, budget_id, forecast_version_id, event: issued}`). No journal is posted.
- **Audit effects:** `management_account.issued`, `detail_json` `{ledger_fingerprint}`; and `report_run.generated`, `detail_json` `{kind, format, management_account_id}`.

#### POST /api/v1/management-accounts/{pack_id}/return

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `management_accounts.issue`. In review to returned with `reason` (5-500 characters, 422 `invalid_reason`). A returned pack is final; a new pack may then be created for the month. Audited.
- **Request schema:** Path: `pack_id`: integer (min 1; max 2147483647). Body: `PackReturn` (section 25.3).
- **Response schema:** 200 `Pack`.
- **Validation:** Body `PackReturn` (25.3): `reason` (the schema allows 1 to 500 characters; the engine refuses fewer than 5 or more than 500: 422 `invalid_reason`). Status `in_review` only (409 `invalid_status`). A returned pack is final: a new pack may then be created for the month.
- **Permissions:** `management_accounts.issue` in the pack's company (`GROUP_FD`, `FD`, `FC`). The preparer is not refused (backlog B8-P3-1).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 `invalid_reason`.
- **Database effects:** One transaction. Sets the pack `returned` with who, when and the reason (CHECK `ck_management_accounts_returned_has_who_and_why`).
- **Audit effects:** `management_account.returned`, `detail_json` `{reason}`.

#### POST /api/v1/management-accounts/{pack_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `management_accounts.prepare`. Draft to in review (409 `invalid_status` otherwise). Audited.
- **Request schema:** Path: `pack_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Pack`.
- **Validation:** Path id only. Status `draft` only (409 `invalid_status`). The submitter need not be the preparer.
- **Permissions:** `management_accounts.prepare` in the pack's company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`.
- **Database effects:** One transaction. Sets the pack `in_review` with the submitter and time.
- **Audit effects:** `management_account.submitted`, `detail_json` `{}`.

### 25.8 Budgets

Budgets by P&L account and month for a company and financial year. The demonstration budget is synthetic.

#### GET /api/v1/budgets

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `budgets.read`. By financial year and id. `allowed_actions` (edit_lines, import, submit, approve, reject) is what the server would accept from you now. Budget figures are a synthetic demonstration budget.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `fiscal_year`: integer (min 2000; max 2100) or null.
- **Response schema:** 200 `BudgetPage`.
- **Validation:** `company_id` required; optional `fiscal_year` filter. By financial year and id. `allowed_actions` per row: `edit_lines`, `import`, `submit` (draft, with `budgets.manage`); `approve`, `reject` (submitted, with `budgets.approve`, never for the preparer; `approve` is omitted while another budget of the company and year is approved).
- **Permissions:** `budgets.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `budgets`, `users`.
- **Audit effects:** None.

#### POST /api/v1/budgets

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `budgets.manage`. A draft budget for a company and financial year (the company needs the year's 12 periods, else 422 `validation_error`); code defaults to `BUD-{company}-{year}-{nn}`, 409 `duplicate_code`. Audited. Budget figures are a synthetic demonstration budget.
- **Request schema:** Body: `BudgetCreate` (section 25.3).
- **Response schema:** 201 `Budget`.
- **Validation:** Body `BudgetCreate` (25.3): `company_id`, `fiscal_year`, `name`, optional `code` (default `BUD-{company}-{year}-{nn}`; 409 `duplicate_code`). The company needs the year's twelve periods (422 `validation_error`). Created as a `draft`. Budgets are by P&L account and month only.
- **Permissions:** `budgets.manage` in the company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `validation_error`; 409 `duplicate_code`; 409 `conflict`.
- **Database effects:** One transaction. Inserts one `budgets` row, status `draft`.
- **Audit effects:** `budget.created`, `detail_json` `{code, fiscal_year}`.

#### GET /api/v1/budgets/{budget_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `budgets.read`. Lines by account and month in the account's normal-side direction (income and costs both positive), the total per account and the year's `months`. Budget figures are a synthetic demonstration budget.
- **Request schema:** Path: `budget_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Budget`.
- **Validation:** Path id only. Lines by account and month in the account's normal-side direction (income and costs both positive), the total per account and the year's `months`. Labelled "Synthetic demonstration budget" in the demonstration data.
- **Permissions:** `budgets.read` in the budget's company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `budgets`, `budget_lines`, `chart_of_accounts`, `financial_periods`, `users`.
- **Audit effects:** None.

#### POST /api/v1/budgets/{budget_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `budgets.approve`. Submitted to approved. The approver must be a different user from the preparer (403 `segregation_of_duties`). One approved budget per company and year (409 `budget_exists`); an approved budget is immutable. Audited.
- **Request schema:** Path: `budget_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Budget`.
- **Validation:** Path id only. The permission is judged first, then status `submitted` (409 `invalid_status`), then the preparer is refused (403 `segregation_of_duties`). One approved budget per company and year (409 `budget_exists`; partial unique index `uq_budgets_company_id_fiscal_year_approved`). An approved budget is immutable (engine and triggers).
- **Permissions:** `budgets.approve` in the budget's company (`GROUP_FD`, `FD`), and a user other than the preparer (database CHECK `ck_budgets_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`, `budget_exists`.
- **Database effects:** One transaction. Sets the budget `approved` with the approver and time.
- **Audit effects:** `budget.approved`, `detail_json` `{}`.

#### POST /api/v1/budgets/{budget_id}/import

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `budgets.manage`. `csv_text` with the exact header `account_code,period,amount` (period `YYYY-MM`, amount in major units with exactly 2 decimals). Every row is checked; any error refuses the whole file (422 `validation_error` with `errors`: `{row, code, message, ...}` where code is unknown_account, not_pl_account, period_not_in_year, bad_amount, duplicate_row, bad_header or bad_row; row 1 is the header). A valid import replaces the draft's lines. `validate_only=true` returns the same errors without importing (200, `valid` false). Draft only. Audited.
- **Request schema:** Path: `budget_id`: integer (min 1; max 2147483647). Body: `BudgetImport` (section 25.3).
- **Response schema:** 200 `BudgetImportResult`.
- **Validation:** Body `BudgetImport` (25.3): `csv_text` and `validate_only`. The exact header is `account_code,period,amount`; `period` is `YYYY-MM`; `amount` is major units with exactly two decimals. Every row is checked and any error refuses the whole file: 422 `validation_error` with `errors`, a list of `{row, code, message, ...}` (row 1 is the header, data rows are numbered from 2), codes `unknown_account`, `not_pl_account`, `period_not_in_year`, `bad_amount`, `duplicate_row`, `bad_header`, `bad_row`. A valid import **replaces** the draft's lines. `validate_only=true` returns the same errors without importing (200, `valid` false). Draft only (409 `invalid_status`). A BOM and CRLF are accepted.
- **Permissions:** `budgets.manage` in the budget's company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 `validation_error` (with `errors`).
- **Database effects:** One transaction. Replaces the `budget_lines` of the draft budget (all or nothing).
- **Audit effects:** `budget.imported`, `detail_json` `{lines}` (not written for `validate_only`).

#### PUT /api/v1/budgets/{budget_id}/lines

- **Method:** PUT. Success status: 200.
- **Purpose:** Needs `budgets.manage`. Each `{account_code, period, amount_minor}` is inserted or updated; `amount_minor: null` removes the line; `replace=true` clears the lines first. Profit and loss accounts only (422 `not_pl_account`), months of the year (422 `period_not_in_year`). Draft only: 409 `invalid_status` once submitted or decided. Audited.
- **Request schema:** Path: `budget_id`: integer (min 1; max 2147483647). Body: `LinesBody` (section 25.3).
- **Response schema:** 200 `Budget`.
- **Validation:** Body `LinesBody` (25.3): `lines` of `{account_code, period (YYYY-MM), amount_minor}` and `replace`. Each line is inserted or updated; `amount_minor: null` removes it; `replace=true` clears the lines first. Profit and loss accounts only (422 `not_pl_account`), months of the budget's year (422 `period_not_in_year`), known accounts (422 `unknown_account`), no duplicate account and month in the request (422 `duplicate_row`), `amount_minor` an integer within plus or minus 10^13 or null (a decimal, a string or a larger value is FastAPI's 422 list body (`loc`, `msg`, `type`; section 2), not a Day 8 code: `bad_amount` is not returned here; it is a row error of the CSV import only). Draft only (409 `invalid_status`; also database triggers).
- **Permissions:** `budgets.manage` in the budget's company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 `validation_error`, `unknown_account`, `not_pl_account`, `period_not_in_year`, `duplicate_row`.
- **Database effects:** One transaction. Inserts, updates or deletes `budget_lines` of the draft budget.
- **Audit effects:** `budget.lines_set`, `detail_json` `{changed, replace}`.

#### POST /api/v1/budgets/{budget_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `budgets.approve`. Submitted to rejected with `reason` (5-500 characters, 422 `invalid_reason`). The approver must be a different user from the preparer (403 `segregation_of_duties`). A rejected budget is final in this API; prepare a new one. Audited.
- **Request schema:** Path: `budget_id`: integer (min 1; max 2147483647). Body: `ReasonBody` (section 25.3).
- **Response schema:** 200 `Budget`.
- **Validation:** Body `ReasonBody` (25.3): `reason` (the schema allows 1 to 500 characters; the engine refuses fewer than 5 or more than 500: 422 `invalid_reason`). Status `submitted` only (409 `invalid_status`); the preparer is refused (403 `segregation_of_duties`). A rejected budget is final in this API: the engine has a reopen step back to draft that no route exposes, so the preparer prepares a new budget.
- **Permissions:** `budgets.approve` in the budget's company (`GROUP_FD`, `FD`), and a user other than the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`.
- **Database effects:** One transaction. Sets the budget `rejected` with who, when and the reason (CHECK `ck_budgets_rejected_has_who_and_why`).
- **Audit effects:** `budget.rejected`, `detail_json` `{reason}`.

#### POST /api/v1/budgets/{budget_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `budgets.manage`. Draft to submitted; 422 `no_lines` for an empty budget. Audited.
- **Request schema:** Path: `budget_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Budget`.
- **Validation:** Path id only. Status `draft` (409 `invalid_status`); a budget with no lines is 422 `no_lines`.
- **Permissions:** `budgets.manage` in the budget's company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 `no_lines`.
- **Database effects:** One transaction. Sets the budget `submitted` with the submitter and time.
- **Audit effects:** `budget.submitted`, `detail_json` `{}`.

### 25.9 Budget versus actual

#### GET /api/v1/budget-variance

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `budgets.read`. For the month range `date_from`..`date_to` (whole months of the budget's financial year, 422 `range_not_period_aligned`; within one year, 422 `range_crosses_financial_year`) and year to date: actual (ledger), budget, variance, variance % (2 dp half-up from unrounded values; null with `variance_pct_reason` when the budget is 0) and `status` favourable / adverse / on_budget in words, per P&L account (normal-side amounts) and per P&L line (presentation signs), plus profit. Drill with `GET /reports/drill`. Computed live; nothing stored. Budget figures are a synthetic demonstration budget.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `budget_id`: integer (min 1; max 2147483647); `date_from`: date or null; `date_to`: date or null; `include_zero`: boolean (default false).
- **Response schema:** 200 `BudgetVariance`.
- **Validation:** `company_id` and `budget_id` required; `date_from` and `date_to` required by the service (422 `validation_error`). The range must lie inside the budget's financial year (a range that starts before or ends after it is 422 `range_crosses_financial_year`, even for a single month of another year; checked first) and must then be whole months, starting on the first day and ending on the last day of a month (422 `range_not_period_aligned`); `date_to` before `date_from` is 422 `invalid_date`. Per P&L account (normal-side amounts) and per P&L line (presentation signs), plus profit: month and year-to-date actual (ledger), budget, variance, variance % (2 dp `HALF_UP` from unrounded values; `null` with `variance_pct_reason` when the budget is 0) and `status` `favourable`, `adverse` or `on_budget` in words. `include_zero` adds 0.00 rows. Nothing is stored.
- **Permissions:** `budgets.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `validation_error`, `invalid_date`, `range_not_period_aligned`, `range_crosses_financial_year`.
- **Database effects:** Read-only: `budgets`, `budget_lines`, `ledger_entries`, `chart_of_accounts`, `financial_periods`, `report_lines`.
- **Audit effects:** None.

### 25.10 Forecast versions

A forecast version's outturn is the live ledger actual up to its actuals month plus the stored forecast months.

#### GET /api/v1/forecasts

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `forecasts.read`. `allowed_actions`: edit_lines, submit, approve, reject, copy, export - what the server would accept from you now. Budget figures are a synthetic demonstration budget.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647); `fiscal_year`: integer (min 2000; max 2100) or null.
- **Response schema:** 200 `ForecastPage`.
- **Validation:** `company_id` required; optional `fiscal_year` filter. `allowed_actions` per row: `edit_lines`, `submit` (draft, with `forecasts.manage`); `approve`, `reject` (submitted, with `forecasts.approve`, never for the preparer); `copy` (`forecasts.manage`, any status); `export` (`reports.export`).
- **Permissions:** `forecasts.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `forecast_versions`, `budgets`, `users`.
- **Audit effects:** None.

#### POST /api/v1/forecasts

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `forecasts.manage`. A draft version whose lines start as the base budget's months after `actuals_through` (`YYYY-MM`). The base budget must be approved (409 `budget_not_approved`). Audited. Budget figures are a synthetic demonstration budget.
- **Request schema:** Body: `ForecastCreate` (section 25.3).
- **Response schema:** 201 `Forecast`.
- **Validation:** Body `ForecastCreate` (25.3): `company_id`, `base_budget_id`, `actuals_through` (`YYYY-MM`), `name`, optional `code`. The base budget must be of the company (404 `not_found`) and **approved** (409 `budget_not_approved`); `actuals_through` must be a month of the budget's year (422 `period_not_in_year`); a duplicate code is 409 `duplicate_code`. The version is a `draft` whose lines start as the budget's months after `actuals_through`.
- **Permissions:** `forecasts.manage` in the company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `budget_not_approved`, `duplicate_code`; 422 `validation_error`, `period_not_in_year`.
- **Database effects:** One transaction. Inserts one `forecast_versions` row (draft) and its `forecast_lines` for the months after the actuals month.
- **Audit effects:** `forecast_version.created`, `detail_json` `{code, base_budget_id, actuals_through}`.

#### GET /api/v1/forecasts/{version_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `forecasts.read`. Outturn per account and month: months up to and including `actuals_through` are `actual` (read live from the ledger, read-only), later months are `forecast` (stored; `editable_months`). Full-year outturn against the base budget (variance, variance %, favourable / adverse), the profit row and the assumptions. Budget figures are a synthetic demonstration budget.
- **Request schema:** Path: `version_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Forecast`.
- **Validation:** Path id only. Outturn per account and month: months up to and including `actuals_through` are `actual` (read live from the ledger, read-only, so they move with the ledger even for an approved version); later months are `forecast` (stored; `editable_months`). Full-year outturn against the base budget (variance, variance %, favourable or adverse), the profit row and the assumptions.
- **Permissions:** `forecasts.read` in the version's company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `forecast_versions`, `forecast_lines`, `forecast_assumptions`, `budgets`, `budget_lines`, `ledger_entries`.
- **Audit effects:** None.

#### POST /api/v1/forecasts/{version_id}/approve

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `forecasts.approve`. Submitted to approved. The approver must be a different user from the preparer (403 `segregation_of_duties`). An approved version is immutable. Audited.
- **Request schema:** Path: `version_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Forecast`.
- **Validation:** Path id only. The permission is judged first, then status `submitted` (409 `invalid_status`), then the preparer is refused (403 `segregation_of_duties`). An approved version is immutable (engine and triggers). The engine and the database have no one-approved rule for forecast versions (several versions of a year may be approved; only budgets have one); a pack uses the latest approved.
- **Permissions:** `forecasts.approve` in the version's company (`GROUP_FD`, `FD`), and a user other than the preparer (database CHECK `ck_forecast_versions_approver_not_preparer`, engine, API and `allowed_actions`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`.
- **Database effects:** One transaction. Sets the version `approved` with the approver and time.
- **Audit effects:** `forecast_version.approved`, `detail_json` `{}`.

#### POST /api/v1/forecasts/{version_id}/copy

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `forecasts.manage`. A draft copy of a version in any status, optionally with a different `actuals_through`. Audited.
- **Request schema:** Path: `version_id`: integer (min 1; max 2147483647). Body: `ForecastCopy` (section 25.3).
- **Response schema:** 201 `Forecast`.
- **Validation:** Body `ForecastCopy` (25.3): `name` (required), optional `code` and `actuals_through`. A draft copy of a version in any status, optionally with a different actuals-through month; a duplicate code is 409 `duplicate_code`. The copy has the caller as preparer and the same base budget. Only forecast months are copied (a source actual month that becomes a forecast month starts from the budget); **assumptions are not copied**.
- **Permissions:** `forecasts.manage` in the version's company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `duplicate_code`; 422 `validation_error`, `period_not_in_year`.
- **Database effects:** One transaction. Inserts one `forecast_versions` row (draft, `copied_from_id` set) with its `forecast_lines` for the months after the actuals month.
- **Audit effects:** `forecast_version.copied`, `detail_json` `{code, copied_from_id, actuals_through}`.

#### PUT /api/v1/forecasts/{version_id}/lines

- **Method:** PUT. Success status: 200.
- **Purpose:** Needs `forecasts.manage`. Each `{account_code, period, amount_minor}`; only months after `actuals_through` can be edited (422 `period_is_actual`: actual months come from the ledger). `amount_minor: null` removes a line. Draft only (409 `invalid_status`). Audited.
- **Request schema:** Path: `version_id`: integer (min 1; max 2147483647). Body: `LinesBody` (section 25.3).
- **Response schema:** 200 `Forecast`.
- **Validation:** Body `LinesBody` (25.3), as for a budget, except that only months **after** `actuals_through` can be edited (422 `period_is_actual`: actual months come from the ledger). 422 `unknown_account`, `not_pl_account`, `period_not_in_year`, `duplicate_row`; `amount_minor` must be an integer within plus or minus 10^13 or null, otherwise FastAPI's 422 list body (`loc`, `msg`, `type`; section 2), not a Day 8 code (`bad_amount` is not returned here). Draft only (409 `invalid_status`; also database triggers).
- **Permissions:** `forecasts.manage` in the version's company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`; 422 `validation_error`, `unknown_account`, `not_pl_account`, `period_not_in_year`, `period_is_actual`, `duplicate_row`.
- **Database effects:** One transaction. Inserts, updates or deletes `forecast_lines` of the draft version.
- **Audit effects:** `forecast_version.lines_set`, `detail_json` `{changed, replace}`.

#### POST /api/v1/forecasts/{version_id}/reject

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `forecasts.approve`. Submitted to rejected with `reason` (5-500 characters, 422 `invalid_reason`). The approver must be a different user from the preparer (403 `segregation_of_duties`). Audited.
- **Request schema:** Path: `version_id`: integer (min 1; max 2147483647). Body: `ReasonBody` (section 25.3).
- **Response schema:** 200 `Forecast`.
- **Validation:** Body `ReasonBody` (25.3): `reason` (the schema allows 1 to 500 characters; the engine refuses fewer than 5 or more than 500: 422 `invalid_reason`). Status `submitted` only (409 `invalid_status`); the preparer is refused (403 `segregation_of_duties`). Final in this API (the engine's reopen is not exposed).
- **Permissions:** `forecasts.approve` in the version's company (`GROUP_FD`, `FD`), and a user other than the preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 403 `segregation_of_duties`; 409 `invalid_status`; 422 `invalid_reason`.
- **Database effects:** One transaction. Sets the version `rejected` with who, when and the reason.
- **Audit effects:** `forecast_version.rejected`, `detail_json` `{reason}`.

#### POST /api/v1/forecasts/{version_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `forecasts.manage`. Draft to submitted. Audited.
- **Request schema:** Path: `version_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Forecast`.
- **Validation:** Path id only. Status `draft` only (409 `invalid_status`).
- **Permissions:** `forecasts.manage` in the version's company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `invalid_status`.
- **Database effects:** One transaction. Sets the version `submitted` with the submitter and time.
- **Audit effects:** `forecast_version.submitted`, `detail_json` `{}`.

### 25.11 What-if scenarios

Scenarios are computed live from a forecast version and driver assumptions; they are never posted and never a forecast of record.

#### GET /api/v1/forecast-scenarios

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `forecasts.read`. What-if scenario — not a forecast of record.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `ScenarioPage`.
- **Validation:** `company_id` required. Every row carries the label "What-if scenario — not a forecast of record" and `allowed_actions` (`edit_assumptions`, `create_version` with `forecasts.manage`).
- **Permissions:** `forecasts.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `forecast_scenarios`, `forecast_versions`, `users`.
- **Audit effects:** None.

#### POST /api/v1/forecast-scenarios

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `forecasts.manage`. A scenario is a base forecast version plus driver assumptions; it is never posted, never approved and never stored as figures. Audited.
- **Request schema:** Body: `ScenarioCreate` (section 25.3).
- **Response schema:** 201 `Scenario`.
- **Validation:** Body `ScenarioCreate` (25.3): `company_id`, `base_version_id`, `name`, optional `code`. The base version must be of the company (404 `not_found`); duplicate code per company 409 `duplicate_code`. A scenario is a base version plus assumptions: never posted, never approved, never stored as figures.
- **Permissions:** `forecasts.manage` in the company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `duplicate_code`; 422 `validation_error`.
- **Database effects:** One transaction. Inserts one `forecast_scenarios` row.
- **Audit effects:** `forecast_scenario.created`, `detail_json` `{code, base_version_id}`.

#### GET /api/v1/forecast-scenarios/{scenario_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `forecasts.read`. For every account and forecast month from the driver's start month the scenario amount is the base amount x (100 + pct) / 100, rounded half-up once per account and month; actual months are never changed. Shows base and scenario per month, totals by driver and the profit impact. What-if scenario — not a forecast of record.
- **Request schema:** Path: `scenario_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `Scenario`.
- **Validation:** Path id only. The result is computed live: for every account and every forecast month from the driver's start month, scenario amount = `HALF_UP`(base amount x (100 + pct) / 100), rounded once per account and month. Actual months are never changed (a driver starting inside the actual months applies from the first forecast month). Shows base and scenario per month, totals by driver and the profit impact (scenario profit less base profit; income +, costs -). Finance (FX) accounts have no driver and are unchanged. Labelled "What-if scenario — not a forecast of record".
- **Permissions:** `forecasts.read` in the scenario's company (`GROUP_FD`, `FD`, `FC`, `FM`, `PROJECT_ACCOUNTANT`, `AUDITOR`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2).
- **Database effects:** Read-only: `forecast_scenarios`, `forecast_assumptions`, `forecast_versions`, `forecast_lines`, `ledger_entries`. Nothing is stored.
- **Audit effects:** None.

#### PUT /api/v1/forecast-scenarios/{scenario_id}/assumptions

- **Method:** PUT. Success status: 200.
- **Purpose:** Needs `forecasts.manage`. Replaces the set: at most one per driver (`revenue_pct`, `cost_of_sales_pct`, `payroll_pct`, `overheads_pct`; 422 `invalid_driver`, `duplicate_driver`), `value_pct` a 2-dp percentage from -100.00 to 1000.00 (422 `invalid_percentage`), applied from `from_period` (`YYYY-MM`). Audited.
- **Request schema:** Path: `scenario_id`: integer (min 1; max 2147483647). Body: `AssumptionsBody` (section 25.3).
- **Response schema:** 200 `Scenario`.
- **Validation:** Body `AssumptionsBody` (25.3): `assumptions` of `{driver, value_pct, from_period, note?}`. The set is replaced. At most one per driver (422 `duplicate_driver`); `driver` one of `revenue_pct` (income accounts), `cost_of_sales_pct`, `payroll_pct` (6000, 6010, 6020, 6100, 6110), `overheads_pct` (every other expense account); any other driver is FastAPI's 422 list body (`loc`, `msg`, `type`; section 2), not a Day 8 code (`invalid_driver` is not reachable through the API); `value_pct` a string with exactly two decimals (`5.00`; `5.0` or `5` is FastAPI's 422 list body (`loc`, `msg`, `type`; section 2), not a Day 8 code, from the schema pattern) and, only for the range check, from -100.00 to 1000.00 (422 `invalid_percentage`, for example `1500.00` or `-100.01`); `from_period` a month of the base version's year (422 `period_not_in_year`).
- **Permissions:** `forecasts.manage` in the scenario's company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 422 `validation_error`, `duplicate_driver`, `invalid_percentage` (range only), `period_not_in_year`; 409 `conflict` (a database constraint refused the change).
- **Database effects:** One transaction. Replaces the scenario's `forecast_assumptions` rows.
- **Audit effects:** `forecast_scenario.assumptions_set`, `detail_json` `{drivers}`.

#### POST /api/v1/forecast-scenarios/{scenario_id}/create-version

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `forecasts.manage`. A new draft forecast version holding the scenario's forecast-month amounts and assumptions; it then follows the normal submit and approve workflow. Audited.
- **Request schema:** Path: `scenario_id`: integer (min 1; max 2147483647). Body: `ScenarioVersion` (section 25.3).
- **Response schema:** 201 `Forecast`.
- **Validation:** Body `ScenarioVersion` (25.3): `name` (required) and optional `code` of the new version (409 `duplicate_code`). Creates a new **draft** forecast version holding the scenario's forecast-month amounts and the assumptions recorded on it; it then follows the normal submit and approve workflow (approver other than the preparer). The scenario itself is unchanged and still not a forecast of record.
- **Permissions:** `forecasts.manage` in the scenario's company (`FC`, `FM`).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown record, or a company the caller cannot access); 403 `forbidden` (permission not held in the record's company); 422 list body for schema violations (section 2); 409 `duplicate_code`.
- **Database effects:** One transaction. Copies the base version (a new `forecast_versions` row, draft, with its `forecast_lines`), overwrites the forecast months with the scenario's amounts and inserts the scenario's assumptions as `forecast_assumptions` owned by the new version.
- **Audit effects:** `forecast_version.copied` (the copy of the base version) and `forecast_version.created_from_scenario`, `detail_json` `{scenario_id, scenario_code, base_version_id}`.

## 26. Day 8 audit actions

Every create, import, lines change, submit, approve, reject, issue, return, comment change, copy and export writes to `audit_logs` in the same transaction as the change: `entity_type` is the record type, `action` is `{entity_type}.{verb}`, `entity_id` the record id as text, `company_id` the record's company, `detail_json` a JSON object with sorted keys. Reads (statements, KPIs, drill-down, packs, lists) and refused actions are not audited. Day 8 posts no journal, so no `journal.*` row is written.

| `entity_type` | Verbs written | Typical `detail_json` keys |
|---|---|---|
| `budget` | `created`, `lines_set`, `imported`, `submitted`, `approved`, `rejected` | `code`, `fiscal_year` on `created`; `changed`, `replace` on `lines_set`; `lines` on `imported`; `reason` on `rejected` |
| `forecast_version` | `created`, `copied`, `lines_set`, `submitted`, `approved`, `rejected`, `created_from_scenario` | `code`, `base_budget_id`, `actuals_through` on `created`; `code`, `copied_from_id`, `actuals_through` on `copied`; `changed`, `replace` on `lines_set`; `reason` on `rejected`; `scenario_id`, `scenario_code`, `base_version_id` on `created_from_scenario` |
| `forecast_scenario` | `created`, `assumptions_set` | `code`, `base_version_id` on `created`; `drivers` on `assumptions_set` |
| `management_account` | `created`, `comments_set`, `submitted`, `issued`, `returned` | `period`, `budget_id`, `forecast_version_id` on `created`; `sections` on `comments_set`; `ledger_fingerprint` on `issued`; `reason` on `returned` |
| `report_run` | `exported`, `generated` | `kind`, `format`, `management_account_id`; `exported` for every CSV or ZIP export, `generated` when a pack is issued |

The engine also writes `budget.reopened`, `forecast_version.reopened` and `management_account.references_set` when those engine functions are called; no Day 8 route calls them. Issuing a pack therefore writes `management_account.issued` plus `report_run.generated` (and one `report_runs` row); exporting writes `report_run.exported` plus one `report_runs` row. The audit table is not append-only (`DATABASE_DESIGN.md` 2.8); `report_runs` is (a trigger refuses UPDATE and DELETE).

## 27. Day 8 limits and plan versus implementation

Where the code differs from `docs/architecture/day-08-plan.md`, the code is described above. The differences and limits:

- **`docs/api/openapi.json` and the code agree.** The committed file is checked against `create_app().openapi()` by `backend/tests/test_docs_openapi.py` and has 281 operations; every Day 8 operation in this document was compared with the file for method, path, success status, request and response schema and parameters while this section was written, and every schema field row in 25.3 was compared with the file.
- **The plan's endpoint table is built as listed.** All 39 routes exist (`DAY8_ROUTES`). Beyond the plan's text: `GET /budgets` and `GET /forecasts` take an optional `fiscal_year`; `POST /budgets/{id}/import` takes JSON `{csv_text, validate_only}` (the Day 4 convention) rather than a file upload; the pack and budget-variance routes carry the labels and `allowed_actions` described in 25.1.
- **Contract wart: dates are optional in OpenAPI but required.** `date_from`, `date_to`, `as_at` and `period` are declared optional on the report routes because the requirement depends on the statement or the kind; the service answers 422 `validation_error` when a needed one is missing.
- **Engine payloads are loosely typed in OpenAPI.** Large engine-defined payloads (pack section data, statement notes, outturn and variance rows, project rows) are `object` in the schema. The shapes are the engines' and the frontend contract types'; this document does not enumerate them.
- **Engine codes the API never returns.** The engines also raise `invalid_section` (pack comments), `invalid_driver` (scenario assumptions) and `bad_amount` (budget and forecast lines), but the request schemas (a `Literal` section and driver, a strict integer amount, a two-decimal pattern for `value_pct`) refuse those inputs first with FastAPI's 422 list body. Through the API, `invalid_percentage` means only a value outside -100.00 to 1000.00 and `bad_amount` appears only as a row error of the budget CSV import. Probed with `TestClient` on a seeded temporary database on 2026-11-28.
- **No reopen route.** A rejected budget or forecast version is final in the API; the engine's `reopen_budget` and `reopen_forecast` are not exposed. A returned pack is final by design.
- **Exports: CSV, ZIP and browser print only.** One CSV per report, the pack as a ZIP of CSVs with a README and a SHA-256 manifest, and the browser's print stylesheet on the pack page ("Print / save as PDF" uses the browser). **No server-side PDF and no XLSX** (the product owner's Q4; no new dependency). The pack's `02-profit-and-loss.csv` has no budget or variance columns although the screen shows them; those figures are in `07-budget-variance.csv` (backlog B8-P3-2).
- **A forecast needs an approved budget** (409 `budget_not_approved`) and a budget CSV import replaces all draft lines (backlog B8-P3-3).
- **A pack may reference a draft budget or forecast** and still be issued (backlog B8-P5-1); a budget or forecast id of another company on pack create is 422, not 404 (B8-P5-2).
- **The export errors differ from the screens'.** An export reports engine errors with the engine's code (for example `invalid_date`), and a forecast export without `version_id` is a 404 (B8-P5-4).
- **Drill entries are not paginated** (`include_entries`; B8-P5-9).
- **Not built (stated):** group consolidation (translation to a group currency and intercompany elimination: a named gap against PART 3.2 "group reporting", per the product owner's Q3; each entity is reported in its own functional currency and nothing is translated or eliminated), multi-currency translation, budgets by cost centre or project (Day 6 holds project budgets), rolling forecasts beyond one financial year, server-side PDF and XLSX, scheduled report distribution, KPI history, and the `financial_kpis`, `reporting_snapshots` and `export_jobs` tables (a stored KPI or snapshot would be a second source of balances).
- **Reporting on the seed-only demo database is empty.** With no posted journals every statement is empty ("No posted journals in this period"); the realistic demonstration is the isolated H database built by `scripts/build_h_world_db.py` (see `docs/video-series/video-08-reporting.md`).
- **Bar scope.** Scenario H's statement figures (trial balance, profit and loss, balance sheet, cash flow) and scenario F's project figures are asserted by the Day 8 tests from the bar YAML at run time against these routes in an isolated database; this document states no bar figure.

## 28. Day 9 endpoints: period close, controls, audit, findings, compliance, access and backups

38 new endpoints under `/api/v1`, all requiring the session cookie: 4 for the period close (the live close page, an attempt, one stored attempt, reopening), 10 for controls and manual control tests, 3 for evidence files, 3 for the audit log (viewer, CSV export, entity trail), 9 for audit findings, 2 for the compliance calendar, 4 for access (role by permission matrix, effective access per user, segregation-of-duties conflicts, the approval matrix) and 3 for backups (19 `GET` routes and 19 `POST` and `PUT` routes; one `PUT`: `PUT /control-tests/{id}`). Day 9 changes **no** existing operation's path, method or schema (`changed schemas = 0` against the Day 8 `openapi.json`), but **eleven existing approve and release operations can now also answer 403 `approval_limit_exceeded` or `approval_matrix_missing`**, and every journal-producing route answers a closed period with `period_not_open` (28.12). The committed `docs/api/openapi.json` has 319 operations (281 + 38), counted on 2026-12-02; each Day 9 operation in this document was compared with it for method, path, success status, parameters and request and response schema names.

**Nothing in this section is simulated.** Controls are evaluated against the live ledger when asked; a control result row stores only the measured values of that evaluation (evidence), never a balance another screen reads (plan D3, D5). The close posts **no** journal. Statements that apply to the whole section (PART 8):

1. **A backup is "recoverable" only after a verified restore.** `GET /backups` says `recoverable: true` only when the file was restored into a temporary database and compared (`verify_status` `verified`); every other backup says "Not yet verified" or "Verification failed". Restoring over the live database is an **offline command-line script** (`scripts/restore_db.py`), not an API: no route restores the live database.
2. **Approval thresholds are synthetic.** The approval matrix is a set of demonstration bands (up to 1,000,000.00 in the company's functional currency keeps today's approver roles; above that only FD or GROUP_FD). The matrix is **read-only**: it changes by migration or seed, not in the application.
3. **Compliance deadlines are illustrative, not legal advice.** The calendar lists filing dates only: no VAT, CIS, PAYE or corporation tax figure. `labels` carry that sentence and every item carries `illustrative: true`.
4. **The audit log is insert-only, not tamper-proof.** Triggers refuse UPDATE and DELETE (`DATABASE_DESIGN.md` 15.5); there is no hash chain.
5. **No role editing, no year-end close.** Access and the matrix are read-only views; the close handles monthly periods only.
6. **The compliance, approval-matrix and control texts quote the seed.** MCUK's close controls CC1 to CC9 carry the bar's control and pass-condition text (read by the tests from the YAML at run time); this document states no bar figure.

What is not built is listed in section 30.

### 28.1 Conventions shared by every Day 9 endpoint

**Order of checks.** The first failing check decides the response: 1. no valid session: 401 `not_authenticated`, before request validation; 2. request validation by the schema: 422 with FastAPI's list body (section 2); 3. company and record: a record or company the caller cannot access is 404 `not_found`, identical to one that does not exist; a permission not held *in that company* is 403 `forbidden`; 4. the engine: status (409 `invalid_status` and the other 409 codes below), then **segregation of duties (403 `segregation_of_duties`)** where the route has one, then the rules (the codes under each endpoint). On the close attempt and reopen, the **approval matrix check (403 `approval_limit_exceeded`) is the last engine check**, after the state checks; on every hooked Day 2 to Day 8 approve action it runs after the document's own segregation-of-duties check (28.12).

**Per-company permissions.** As Days 2 to 8: a permission is held in company X if a valid role assignment grants it for company X, or through a group-scope assignment (`GROUP_FD`). The sixteen Day 9 permissions are in 28.2. `AUDITOR` reads, records only the user access review test, raises and closes findings and changes nothing else; `SYS_ADMIN` holds `backups.manage` and the read permissions `access.read` and `backups.read` and **no finance permission**.

**Transaction contract.** Every write runs in one transaction: success commits; any refusal rolls back everything (the one exception: a failed backup verification is a *result*, answered 200 and stored). A database IntegrityError that slips past the engine returns 409 `conflict`. Reads write nothing, except `GET /audit-logs/export`, which writes one `audit_log.exported` row.

**Statuses.**

| Record | Statuses | Moves |
|---|---|---|
| Financial period | `future`, `open`, `closed` | Only `open` can be closed (a `future` period: 409 `period_not_closable`); close needs every earlier period closed (409 `earlier_period_open`); a closed period reopens only as the company's latest closed period (28.4). |
| Close attempt | `blocked`, `passed` | An attempt is stored either way. `passed` closes the period in the same transaction and writes a `closed` sign-off; `blocked` leaves it open. Attempts are numbered 1, 2, 3 per period. |
| Control test (manual) | `draft`, `submitted`, `signed_off`, `returned` (automated results: `recorded`) | create gives `draft`; the tester edits, adds evidence and submits (sample, steps and at least one piece of evidence needed); a different `controls.signoff` holder signs off or returns it with a reason; a returned test is edited and submitted again; `signed_off` is frozen. |
| Audit finding | `open`, `responded`, `remediated`, `closed` | raised `open` by the auditor; the owner adds actions and responds (needs an action); every action done, the owner declares it `remediated`; the auditor closes it (closer is not the owner); `closed` is frozen. |
| Audit action | `open`, `done` | added by the finding's owner while the finding is open or responded; completed by the action's owner or the finding's owner with a note. |
| Compliance item | `open`, `completed` in the database; `upcoming`, `due`, `overdue`, `completed` on the API | Computed on read against the demo date: `overdue` (open, due before the demo date), `due` (open, within 7 days), otherwise `upcoming`. The month-end close item completes by closing the period, not by hand. |
| Backup | `not_verified`, `verified`, `failed` | created `not_verified`; verified once: restored into a temporary database and compared. |

**Segregation of duties** (engine, API and, where one table can say it, the database): the signer of a control test is never its tester; a period is never reopened by the user who closed it; a finding is never closed by its owner; every approval hooked to the matrix keeps its own preparer-is-not-approver rule. Each is a 403 `segregation_of_duties` and, where the table says so, a database trigger or CHECK (`DATABASE_DESIGN.md` 15.6). `allowed_actions` hides what the caller may not do.

**`allowed_actions`.** Every Day 9 record carries `allowed_actions`, computed on the server for the caller: close page `attempt_close`, `reopen`; control `test`; control test `edit`, `add_evidence`, `submit`, `sign_off`, `return`, `raise_finding`; finding `add_action`, `respond`, `remediate`, `add_evidence`, `close`; action `complete`; compliance item `complete`; backups `create`, per backup `verify`; audit log `export`. The UI shows only these.

**Money, units and dates.** Amounts in control `measured` values and in the approval matrix are integer minor units of the company's functional currency; `min_amount` and `max_amount` are major-unit text for display. Dates are `YYYY-MM-DD`, times are ISO-8601 UTC.

**Lists.** The Day 9 lists (`/controls`, `/control-tests`, `/audit-findings`, `/compliance-calendar`, `/access/users`, `/access/sod-conflicts`, `/approval-matrix`, `/backups`) return `{items, total}` (compliance adds `demo_date` and `labels`, the SoD report `unmitigated_count`); only `/audit-logs` is paged (`limit` 1 to 200, default 50; `offset`).

**Error envelope.** As section 2: `{"detail": {"code", "message", ...extra}}`. Extra keys sit beside `code` and `message`: on a close refusal `detail.period`, `detail.period_status` or `detail.earlier_period`; on `approval_limit_exceeded` and `approval_matrix_missing` the band and roles (below).

**Common errors.** Each endpoint lists its own; these are shared.

| Status | `code` | When |
|---|---|---|
| 401 | `not_authenticated` | no live session |
| 403 | `forbidden` | permission not held in the record's company, or the caller is not the tester or owner the action needs |
| 404 | `not_found` | the record or company does not exist or is not accessible; a file or record of another company |
| 403 | `segregation_of_duties` | the signer is the tester; the reopener is the closer; the closer of a finding is its owner |
| 403 | `approval_limit_exceeded` | the approver holds none of the roles of the band that covers the document's functional amount; `detail` has `document_type`, `amount_minor`, `band_min_minor`, `band_max_minor`, `required_roles`, `approver_roles` and `reasons` (the list of every refusal reason, each `{code, message, detail}`) |
| 403 | `approval_matrix_missing` | no band covers the amount (fail closed: nobody may approve); `detail` has `document_type`, `amount_minor`, `reasons` |
| 409 | `invalid_status` | the action does not fit the record's status (`detail.status` where given) |
| 409 | `conflict` | a database constraint refused the change |
| 422 | `validation_error` | a rule of the request (a blank required text, both an attachment and a snapshot, an inactive owner) |
| 422 | `list body` | request-schema violation |

**Closed periods.** After a period closes, every journal-producing route refuses a GL date in it: 409 `period_not_open` (sub-ledger and engine routes) or 422 `period_closed` (Day 2 manual-journal validation), nothing saved; and the database refuses a direct `ledger_entries` insert into a non-open period with a trigger (`DATABASE_DESIGN.md` 15.5). Details in 28.12.

### 28.2 Day 9 permission catalogue

Sixteen permissions added by `backend/app/demo_data/day9_access.py` (seed `day09.1`: 101 permissions and 423 role grants at head, 16 and 54 added), judged per company. The grants below were read from a temporary database seeded at head on 2026-12-02 and equal the plan's table.

| Permission | Meaning | Granted to roles |
|---|---|---|
| `audit.read` | View the audit log and the trail of one record. | `AUDITOR`, `FC`, `FD`, `GROUP_FD` |
| `audit.export` | Export the filtered audit log as CSV. | `AUDITOR`, `FC`, `FD`, `GROUP_FD` |
| `controls.read` | View the control register, live status, stored history, manual tests and the close page. | `AUDITOR`, `FC`, `FD`, `FM`, `GROUP_FD` |
| `controls.test` | Record a manual control test and add evidence (the Auditor only for the user access review). | `AUDITOR`, `FC`, `FM` |
| `controls.signoff` | Sign off or return a manual control test recorded by someone else. | `FC`, `FD`, `GROUP_FD` |
| `periods.close` | Attempt to close a period. | `FC`, `FD`, `GROUP_FD` |
| `periods.reopen` | Reopen the latest closed period (not the closer). | `FD`, `GROUP_FD` |
| `findings.read` | View audit findings, actions and evidence. | `AUDITOR`, `FC`, `FD`, `FM`, `GROUP_FD` |
| `findings.raise` | Raise an audit finding. | `AUDITOR` |
| `findings.close` | Verify and close a remediated finding (not the owner). | `AUDITOR` |
| `findings.respond` | Own a finding: add actions, respond, complete actions, attach evidence, declare remediated. | `FC`, `FD`, `FM` |
| `compliance.read` | View the compliance calendar. | `AUDITOR`, `FC`, `FD`, `FM`, `GROUP_FD`, `HR_PAYROLL` |
| `compliance.complete` | Complete a compliance item with a reference or evidence. | `FC`, `FM`, `HR_PAYROLL` |
| `access.read` | View the role by permission matrix, effective access, SoD conflicts and the approval matrix. | `AUDITOR`, `FC`, `FD`, `GROUP_FD`, `SYS_ADMIN` |
| `backups.read` | View the backup history. | `AUDITOR`, `FC`, `FD`, `GROUP_FD`, `SYS_ADMIN` |
| `backups.manage` | Create and verify backups. | `SYS_ADMIN` |

In the demonstration data (MCUK) the Day 9 close journey uses: `richard.ashworth` (Financial Controller) to attempt the close; `alison.crowther` (Financial Director) to approve revaluation E-J1 (prepared by `harriet.lowe`); `james.holloway` (Financial Manager) to prepare the suspense clearance H-J5, approved by `richard.ashworth`; `samuel.fenwick` (Auditor) to raise and close findings; the System Administrator for backups. `PROJECT_MANAGER`, `EMPLOYEE`, `AP_OFFICER`, `AR_OFFICER`, `TREASURY_ANALYST` and `PROJECT_ACCOUNTANT` hold no Day 9 permission (an acceptance test asserts that every role without a route's permission gets 403, or 404 under company isolation, with no row changed).

### 28.3 Day 9 schemas

Generated from the live OpenAPI components: 56 schema names are new (14 request schemas first, then 42 response schemas). Day 9 changes no existing schema (`changed` = 0). The Day 9 request schemas refuse unknown fields (422). Bounds are those of the schema; the engine may be stricter (stated per endpoint). Free-text request fields are trimmed, bounded and refuse control characters (long text fields keep line breaks). `UserRef` is the Day 2 user reference. `allowed_actions` is `array of string`: what the server would accept from the caller now.

**Request schemas (new)**

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `ActionComplete` | `attachment_id` | integer (min 1; max 2147483647) or null | no |
| `ActionComplete` | `note` | string (min length 1; max length 2000) | yes |
| `ActionCreate` | `description` | string (min length 1; max length 2000) | yes |
| `ActionCreate` | `due_date` | date | yes |
| `ActionCreate` | `owner_user_id` | integer (min 1; max 2147483647) | yes |
| `AttachmentUpload` | `company_id` | integer (min 1; max 2147483647) | yes |
| `AttachmentUpload` | `content_base64` | string (min length 1; max length 3000000) | yes |
| `AttachmentUpload` | `content_type` | string (min length 0; max length 100) | yes |
| `AttachmentUpload` | `filename` | string (min length 0; max length 100) | yes |
| `CloseAttemptCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `CloseAttemptCreate` | `period_id` | integer (min 1; max 2147483647) | yes |
| `ComplianceComplete` | `attachment_id` | integer (min 1; max 2147483647) or null | no |
| `ComplianceComplete` | `reference` | string (min length 1; max length 100) or null | no |
| `ControlTestCreate` | `control_id` | integer (min 1; max 2147483647) | yes |
| `ControlTestCreate` | `period_id` | integer (min 1; max 2147483647) | yes |
| `ControlTestCreate` | `result` | string (one of `effective`, `deficient`) | yes |
| `ControlTestCreate` | `sample_description` | string (min length 1; max length 2000) or null | no |
| `ControlTestCreate` | `steps` | string (min length 1; max length 2000) or null | no |
| `ControlTestUpdate` | `result` | string (one of `effective`, `deficient`) or null | no |
| `ControlTestUpdate` | `sample_description` | string (min length 1; max length 2000) or null | no |
| `ControlTestUpdate` | `steps` | string (min length 1; max length 2000) or null | no |
| `EvidenceCreate` | `attachment_id` | integer (min 1; max 2147483647) or null | no |
| `EvidenceCreate` | `description` | string (min length 0; max length 500) | yes |
| `EvidenceCreate` | `system_snapshot` | boolean | no |
| `FindingClose` | `attachment_id` | integer (min 1; max 2147483647) or null | no |
| `FindingClose` | `comment` | string (min length 1; max length 1000) | yes |
| `FindingCreate` | `close_attempt_id` | integer (min 1; max 2147483647) or null | no |
| `FindingCreate` | `company_id` | integer (min 1; max 2147483647) | yes |
| `FindingCreate` | `control_id` | integer (min 1; max 2147483647) or null | no |
| `FindingCreate` | `control_test_id` | integer (min 1; max 2147483647) or null | no |
| `FindingCreate` | `description` | string (min length 1; max length 2000) | yes |
| `FindingCreate` | `owner_user_id` | integer (min 1; max 2147483647) | yes |
| `FindingCreate` | `recommendation` | string (min length 1; max length 2000) | yes |
| `FindingCreate` | `severity` | string (one of `low`, `medium`, `high`) | yes |
| `FindingCreate` | `title` | string (min length 1; max length 200) | yes |
| `FindingEvidenceCreate` | `action_id` | integer (min 1; max 2147483647) or null | no |
| `FindingEvidenceCreate` | `attachment_id` | integer (min 1; max 2147483647) | yes |
| `ReopenBody` | `reason` | string (min length 3; max length 500) | yes |
| `ReturnBody` | `reason` | string (min length 3; max length 500) | yes |
| `SignoffBody` | `comment` | string (min length 1; max length 1000) or null | no |

**Response schemas (new)**

| Schema | Field | Type and bounds | Required |
|---|---|---|---|
| `ActionView` | `allowed_actions` | array of string | yes |
| `ActionView` | `completed_at` | datetime or null | yes |
| `ActionView` | `completed_by` | UserRef or null | yes |
| `ActionView` | `completion_note` | string or null | yes |
| `ActionView` | `description` | string | yes |
| `ActionView` | `due_date` | date | yes |
| `ActionView` | `id` | integer | yes |
| `ActionView` | `overdue` | boolean | yes |
| `ActionView` | `owner` | UserRef | yes |
| `ActionView` | `status` | string (one of `open`, `done`) | yes |
| `ApprovalBand` | `approver_roles` | array of string | yes |
| `ApprovalBand` | `company_id` | integer | yes |
| `ApprovalBand` | `currency_code` | string | yes |
| `ApprovalBand` | `document_type` | string | yes |
| `ApprovalBand` | `id` | integer | yes |
| `ApprovalBand` | `label` | string | yes |
| `ApprovalBand` | `max_amount` | string or null | yes |
| `ApprovalBand` | `max_amount_minor` | integer or null | yes |
| `ApprovalBand` | `min_amount` | string | yes |
| `ApprovalBand` | `min_amount_minor` | integer | yes |
| `ApprovalBand` | `note` | string or null | yes |
| `ApprovalMatrixPage` | `items` | array of ApprovalBand | yes |
| `ApprovalMatrixPage` | `labels` | array of string | yes |
| `ApprovalMatrixPage` | `total` | integer | yes |
| `AttachmentSummary` | `company_id` | integer | yes |
| `AttachmentSummary` | `content_type` | string | yes |
| `AttachmentSummary` | `filename` | string | yes |
| `AttachmentSummary` | `id` | integer | yes |
| `AttachmentSummary` | `sha256` | string | yes |
| `AttachmentSummary` | `size_bytes` | integer | yes |
| `AttachmentSummary` | `uploaded_at` | datetime | yes |
| `AttachmentSummary` | `uploaded_by` | integer | yes |
| `AttachmentView` | `allowed_actions` | array of string | yes |
| `AttachmentView` | `company_id` | integer | yes |
| `AttachmentView` | `content_type` | string | yes |
| `AttachmentView` | `download_url` | string | yes |
| `AttachmentView` | `filename` | string | yes |
| `AttachmentView` | `id` | integer | yes |
| `AttachmentView` | `sha256` | string | yes |
| `AttachmentView` | `size_bytes` | integer | yes |
| `AttachmentView` | `uploaded_at` | datetime | yes |
| `AttachmentView` | `uploaded_by` | UserRef | yes |
| `AttemptDetail` | `allowed_actions` | array of string | yes |
| `AttemptDetail` | `attempt` | AttemptView | yes |
| `AttemptDetail` | `period` | PeriodView | yes |
| `AttemptView` | `attempt_number` | integer | yes |
| `AttemptView` | `attempted_at` | datetime | yes |
| `AttemptView` | `attempted_by` | UserRef | yes |
| `AttemptView` | `company_id` | integer | yes |
| `AttemptView` | `controls` | array of ControlOutcome | yes |
| `AttemptView` | `failing_controls` | array of string | yes |
| `AttemptView` | `id` | integer | yes |
| `AttemptView` | `period_id` | integer | yes |
| `AttemptView` | `result` | string (one of `blocked`, `passed`) | yes |
| `AuditPage` | `allowed_actions` | array of string | yes |
| `AuditPage` | `items` | array of AuditRow | yes |
| `AuditPage` | `limit` | integer | yes |
| `AuditPage` | `offset` | integer | yes |
| `AuditPage` | `total` | integer | yes |
| `AuditRow` | `action` | string | yes |
| `AuditRow` | `actor` | UserRef or null | yes |
| `AuditRow` | `company_id` | integer or null | yes |
| `AuditRow` | `detail` | object or null | yes |
| `AuditRow` | `entity_id` | string or null | yes |
| `AuditRow` | `entity_type` | string | yes |
| `AuditRow` | `id` | integer | yes |
| `AuditRow` | `occurred_at` | datetime | yes |
| `BackupPage` | `allowed_actions` | array of string | yes |
| `BackupPage` | `items` | array of BackupView | yes |
| `BackupPage` | `labels` | array of string | yes |
| `BackupPage` | `total` | integer | yes |
| `BackupView` | `alembic_revision` | string | yes |
| `BackupView` | `allowed_actions` | array of string | yes |
| `BackupView` | `created_at` | datetime | yes |
| `BackupView` | `created_by` | UserRef | yes |
| `BackupView` | `file_name` | string | yes |
| `BackupView` | `id` | integer | yes |
| `BackupView` | `ledger_fingerprint` | string | yes |
| `BackupView` | `recoverable` | boolean | yes |
| `BackupView` | `sha256` | string | yes |
| `BackupView` | `size_bytes` | integer | yes |
| `BackupView` | `status_text` | string | yes |
| `BackupView` | `table_counts` | object (values integer) | yes |
| `BackupView` | `verified_at` | datetime or null | yes |
| `BackupView` | `verified_by` | UserRef or null | yes |
| `BackupView` | `verify_detail` | string or null | yes |
| `BackupView` | `verify_status` | string (one of `not_verified`, `verified`, `failed`) | yes |
| `CloseAttemptResponse` | `allowed_actions` | array of string | yes |
| `CloseAttemptResponse` | `attempt` | AttemptView | yes |
| `CloseAttemptResponse` | `controls` | array of ControlOutcome | yes |
| `CloseAttemptResponse` | `period_status` | string (one of `future`, `open`, `closed`) | yes |
| `CloseAttemptResponse` | `result` | string (one of `blocked`, `passed`) | yes |
| `CloseAttemptResponse` | `signoff` | app__schemas__close__SignoffView or null | yes |
| `ClosePage` | `allowed_actions` | array of string | yes |
| `ClosePage` | `attempts` | array of AttemptView | yes |
| `ClosePage` | `closed_by` | UserRef or null | yes |
| `ClosePage` | `company_code` | string | yes |
| `ClosePage` | `company_id` | integer | yes |
| `ClosePage` | `evaluation` | LiveEvaluation | yes |
| `ClosePage` | `labels` | array of string | yes |
| `ClosePage` | `period` | PeriodView | yes |
| `ClosePage` | `signoffs` | array of app__schemas__close__SignoffView | yes |
| `ComplianceItem` | `allowed_actions` | array of string | yes |
| `ComplianceItem` | `attachment_id` | integer or null | yes |
| `ComplianceItem` | `authority` | string or null | yes |
| `ComplianceItem` | `company_code` | string | yes |
| `ComplianceItem` | `company_id` | integer | yes |
| `ComplianceItem` | `completed_at` | datetime or null | yes |
| `ComplianceItem` | `completed_by` | UserRef or null | yes |
| `ComplianceItem` | `days_until_due` | integer | yes |
| `ComplianceItem` | `due_date` | date | yes |
| `ComplianceItem` | `due_rule` | string or null | yes |
| `ComplianceItem` | `frequency` | string | yes |
| `ComplianceItem` | `id` | integer | yes |
| `ComplianceItem` | `illustrative` | boolean | yes |
| `ComplianceItem` | `name` | string | yes |
| `ComplianceItem` | `note` | string or null | yes |
| `ComplianceItem` | `obligation_code` | string | yes |
| `ComplianceItem` | `obligation_id` | integer | yes |
| `ComplianceItem` | `owner_role_code` | string or null | yes |
| `ComplianceItem` | `period_label` | string | yes |
| `ComplianceItem` | `period_status` | string or null | yes |
| `ComplianceItem` | `read_live_from_period` | boolean | yes |
| `ComplianceItem` | `reference` | string or null | yes |
| `ComplianceItem` | `status` | string (one of `upcoming`, `due`, `overdue`, `completed`) | yes |
| `CompliancePage` | `demo_date` | date | yes |
| `CompliancePage` | `items` | array of ComplianceItem | yes |
| `CompliancePage` | `labels` | array of string | yes |
| `CompliancePage` | `total` | integer | yes |
| `ControlDetail` | `allowed_actions` | array of string | yes |
| `ControlDetail` | `control` | ControlView | yes |
| `ControlDetail` | `history` | array of StoredControlResult | yes |
| `ControlDetail` | `live` | LiveControlStatus or null | yes |
| `ControlOutcome` | `code` | string | yes |
| `ControlOutcome` | `control_id` | integer or null | yes |
| `ControlOutcome` | `due_working_day` | integer or null | yes |
| `ControlOutcome` | `measured` | object | yes |
| `ControlOutcome` | `message` | string or null | yes |
| `ControlOutcome` | `name` | string | yes |
| `ControlOutcome` | `owner_role_code` | string or null | yes |
| `ControlOutcome` | `pass_condition` | string or null | yes |
| `ControlOutcome` | `passed` | boolean | yes |
| `ControlOutcome` | `status` | string (one of `pass`, `fail`) | yes |
| `ControlPage` | `items` | array of ControlView | yes |
| `ControlPage` | `total` | integer | yes |
| `ControlTestDetail` | `allowed_actions` | array of string | yes |
| `ControlTestDetail` | `can_raise_finding` | boolean | yes |
| `ControlTestDetail` | `company_code` | string | yes |
| `ControlTestDetail` | `company_id` | integer | yes |
| `ControlTestDetail` | `control_code` | string | yes |
| `ControlTestDetail` | `control_id` | integer | yes |
| `ControlTestDetail` | `control_name` | string | yes |
| `ControlTestDetail` | `evidence` | array of app__schemas__controls__EvidenceView | yes |
| `ControlTestDetail` | `id` | integer | yes |
| `ControlTestDetail` | `period_id` | integer | yes |
| `ControlTestDetail` | `period_name` | string | yes |
| `ControlTestDetail` | `result` | string (one of `effective`, `deficient`) | yes |
| `ControlTestDetail` | `sample_description` | string or null | yes |
| `ControlTestDetail` | `signoffs` | array of app__schemas__controls__SignoffView | yes |
| `ControlTestDetail` | `status` | string (one of `recorded`, `draft`, `submitted`, `signed_off`, `returned`) | yes |
| `ControlTestDetail` | `steps` | string or null | yes |
| `ControlTestDetail` | `submitted_at` | datetime or null | yes |
| `ControlTestDetail` | `tested_at` | datetime | yes |
| `ControlTestDetail` | `tested_by` | UserRef | yes |
| `ControlTestPage` | `items` | array of ControlTestSummary | yes |
| `ControlTestPage` | `total` | integer | yes |
| `ControlTestSummary` | `allowed_actions` | array of string | yes |
| `ControlTestSummary` | `can_raise_finding` | boolean | yes |
| `ControlTestSummary` | `company_id` | integer | yes |
| `ControlTestSummary` | `control_code` | string | yes |
| `ControlTestSummary` | `control_id` | integer | yes |
| `ControlTestSummary` | `control_name` | string | yes |
| `ControlTestSummary` | `id` | integer | yes |
| `ControlTestSummary` | `period_id` | integer | yes |
| `ControlTestSummary` | `period_name` | string | yes |
| `ControlTestSummary` | `result` | string (one of `effective`, `deficient`) | yes |
| `ControlTestSummary` | `status` | string (one of `recorded`, `draft`, `submitted`, `signed_off`, `returned`) | yes |
| `ControlTestSummary` | `submitted_at` | datetime or null | yes |
| `ControlTestSummary` | `tested_at` | datetime | yes |
| `ControlTestSummary` | `tested_by` | UserRef | yes |
| `ControlView` | `allowed_actions` | array of string | yes |
| `ControlView` | `category` | string (one of `close`, `key`) | yes |
| `ControlView` | `code` | string | yes |
| `ControlView` | `company_id` | integer | yes |
| `ControlView` | `control_type` | string (one of `automated`, `manual`) | yes |
| `ControlView` | `description` | string or null | yes |
| `ControlView` | `due_working_day` | integer or null | yes |
| `ControlView` | `evaluator` | string or null | yes |
| `ControlView` | `frequency` | string | yes |
| `ControlView` | `id` | integer | yes |
| `ControlView` | `is_active` | boolean | yes |
| `ControlView` | `name` | string | yes |
| `ControlView` | `owner_role_code` | string | yes |
| `ControlView` | `parameters` | object | yes |
| `ControlView` | `pass_condition` | string | yes |
| `ControlView` | `risk` | string | yes |
| `ControlView` | `sort_order` | integer | yes |
| `FindingDetail` | `action_count` | integer | yes |
| `FindingDetail` | `actions` | array of ActionView | yes |
| `FindingDetail` | `allowed_actions` | array of string | yes |
| `FindingDetail` | `close_attempt_id` | integer or null | yes |
| `FindingDetail` | `closed_at` | datetime or null | yes |
| `FindingDetail` | `closed_by` | UserRef or null | yes |
| `FindingDetail` | `closing_comment` | string or null | yes |
| `FindingDetail` | `company_id` | integer | yes |
| `FindingDetail` | `control_id` | integer or null | yes |
| `FindingDetail` | `control_test_id` | integer or null | yes |
| `FindingDetail` | `description` | string | yes |
| `FindingDetail` | `evidence` | array of app__schemas__findings__EvidenceView | yes |
| `FindingDetail` | `id` | integer | yes |
| `FindingDetail` | `open_action_count` | integer | yes |
| `FindingDetail` | `overdue` | boolean | yes |
| `FindingDetail` | `overdue_action_count` | integer | yes |
| `FindingDetail` | `owner` | UserRef | yes |
| `FindingDetail` | `raised_at` | datetime | yes |
| `FindingDetail` | `raised_by` | UserRef | yes |
| `FindingDetail` | `recommendation` | string | yes |
| `FindingDetail` | `reference` | string | yes |
| `FindingDetail` | `severity` | string (one of `low`, `medium`, `high`) | yes |
| `FindingDetail` | `status` | string (one of `open`, `responded`, `remediated`, `closed`) | yes |
| `FindingDetail` | `title` | string | yes |
| `FindingPage` | `items` | array of FindingSummary | yes |
| `FindingPage` | `total` | integer | yes |
| `FindingSummary` | `action_count` | integer | yes |
| `FindingSummary` | `allowed_actions` | array of string | yes |
| `FindingSummary` | `close_attempt_id` | integer or null | yes |
| `FindingSummary` | `closed_at` | datetime or null | yes |
| `FindingSummary` | `closed_by` | UserRef or null | yes |
| `FindingSummary` | `company_id` | integer | yes |
| `FindingSummary` | `control_id` | integer or null | yes |
| `FindingSummary` | `control_test_id` | integer or null | yes |
| `FindingSummary` | `id` | integer | yes |
| `FindingSummary` | `open_action_count` | integer | yes |
| `FindingSummary` | `overdue` | boolean | yes |
| `FindingSummary` | `overdue_action_count` | integer | yes |
| `FindingSummary` | `owner` | UserRef | yes |
| `FindingSummary` | `raised_at` | datetime | yes |
| `FindingSummary` | `raised_by` | UserRef | yes |
| `FindingSummary` | `reference` | string | yes |
| `FindingSummary` | `severity` | string (one of `low`, `medium`, `high`) | yes |
| `FindingSummary` | `status` | string (one of `open`, `responded`, `remediated`, `closed`) | yes |
| `FindingSummary` | `title` | string | yes |
| `LiveControlStatus` | `measured` | object | yes |
| `LiveControlStatus` | `message` | string | yes |
| `LiveControlStatus` | `passed` | boolean | yes |
| `LiveControlStatus` | `period_id` | integer | yes |
| `LiveControlStatus` | `period_name` | string | yes |
| `LiveControlStatus` | `status` | string (one of `pass`, `fail`) | yes |
| `LiveEvaluation` | `controls` | array of ControlOutcome | yes |
| `LiveEvaluation` | `failing_controls` | array of string | yes |
| `LiveEvaluation` | `passed` | boolean | yes |
| `PeriodView` | `closed_at` | datetime or null | yes |
| `PeriodView` | `company_id` | integer | yes |
| `PeriodView` | `end_date` | date | yes |
| `PeriodView` | `id` | integer | yes |
| `PeriodView` | `name` | string | yes |
| `PeriodView` | `start_date` | date | yes |
| `PeriodView` | `status` | string (one of `future`, `open`, `closed`) | yes |
| `PermissionView` | `code` | string | yes |
| `PermissionView` | `module` | string | yes |
| `PermissionView` | `roles` | array of string | yes |
| `ReopenResponse` | `allowed_actions` | array of string | yes |
| `ReopenResponse` | `period` | PeriodView | yes |
| `ReopenResponse` | `signoff` | app__schemas__close__SignoffView | yes |
| `RolePermissionMatrix` | `allowed_actions` | array of string | yes |
| `RolePermissionMatrix` | `permissions` | array of PermissionView | yes |
| `RolePermissionMatrix` | `roles` | array of RoleView | yes |
| `RoleView` | `code` | string | yes |
| `RoleView` | `name` | string | yes |
| `RoleView` | `permissions` | array of string | yes |
| `SodConflictPage` | `items` | array of SodConflictView | yes |
| `SodConflictPage` | `total` | integer | yes |
| `SodConflictPage` | `unmitigated_count` | integer | yes |
| `SodConflictView` | `company_code` | string | yes |
| `SodConflictView` | `company_id` | integer | yes |
| `SodConflictView` | `mitigated` | boolean | yes |
| `SodConflictView` | `mitigation` | string or null | yes |
| `SodConflictView` | `mitigation_text` | string | yes |
| `SodConflictView` | `permission_a` | string | yes |
| `SodConflictView` | `permission_b` | string | yes |
| `SodConflictView` | `risk` | string | yes |
| `SodConflictView` | `roles_a` | array of string | yes |
| `SodConflictView` | `roles_b` | array of string | yes |
| `SodConflictView` | `rule_code` | string | yes |
| `SodConflictView` | `rule_name` | string | yes |
| `SodConflictView` | `status` | string (one of `mitigated`, `unmitigated`) | yes |
| `SodConflictView` | `user_id` | integer | yes |
| `SodConflictView` | `username` | string | yes |
| `StoredControlResult` | `attempt_number` | integer or null | yes |
| `StoredControlResult` | `close_attempt_id` | integer or null | yes |
| `StoredControlResult` | `id` | integer | yes |
| `StoredControlResult` | `kind` | string (one of `automated`, `manual`) | yes |
| `StoredControlResult` | `measured` | object or null | yes |
| `StoredControlResult` | `period_id` | integer | yes |
| `StoredControlResult` | `period_name` | string | yes |
| `StoredControlResult` | `result` | string (one of `pass`, `fail`, `effective`, `deficient`) | yes |
| `StoredControlResult` | `status` | string (one of `recorded`, `draft`, `submitted`, `signed_off`, `returned`) | yes |
| `StoredControlResult` | `submitted_at` | datetime or null | yes |
| `StoredControlResult` | `tested_at` | datetime | yes |
| `StoredControlResult` | `tested_by` | UserRef | yes |
| `TrailPage` | `entity_id` | string | yes |
| `TrailPage` | `entity_type` | string | yes |
| `TrailPage` | `items` | array of AuditRow | yes |
| `TrailPage` | `total` | integer | yes |
| `UserAccess` | `company_code` | string | yes |
| `UserAccess` | `company_id` | integer | yes |
| `UserAccess` | `full_name` | string | yes |
| `UserAccess` | `permissions` | array of string | yes |
| `UserAccess` | `roles` | array of string | yes |
| `UserAccess` | `user_id` | integer | yes |
| `UserAccess` | `username` | string | yes |
| `UserAccessPage` | `items` | array of UserAccess | yes |
| `UserAccessPage` | `total` | integer | yes |
| `app__schemas__close__SignoffView` | `action` | string (one of `closed`, `reopened`) | yes |
| `app__schemas__close__SignoffView` | `at` | datetime | yes |
| `app__schemas__close__SignoffView` | `by` | UserRef | yes |
| `app__schemas__close__SignoffView` | `close_attempt_id` | integer or null | yes |
| `app__schemas__close__SignoffView` | `id` | integer | yes |
| `app__schemas__close__SignoffView` | `reason` | string or null | yes |
| `app__schemas__controls__EvidenceView` | `added_at` | datetime | yes |
| `app__schemas__controls__EvidenceView` | `added_by` | UserRef | yes |
| `app__schemas__controls__EvidenceView` | `attachment` | AttachmentSummary or null | yes |
| `app__schemas__controls__EvidenceView` | `description` | string | yes |
| `app__schemas__controls__EvidenceView` | `id` | integer | yes |
| `app__schemas__controls__SignoffView` | `comment` | string or null | yes |
| `app__schemas__controls__SignoffView` | `decision` | string (one of `accepted`, `returned`) | yes |
| `app__schemas__controls__SignoffView` | `id` | integer | yes |
| `app__schemas__controls__SignoffView` | `signed_at` | datetime | yes |
| `app__schemas__controls__SignoffView` | `signed_by` | UserRef | yes |
| `app__schemas__findings__EvidenceView` | `action_id` | integer or null | yes |
| `app__schemas__findings__EvidenceView` | `added_at` | datetime | yes |
| `app__schemas__findings__EvidenceView` | `added_by` | UserRef | yes |
| `app__schemas__findings__EvidenceView` | `attachment` | AttachmentSummary | yes |
| `app__schemas__findings__EvidenceView` | `id` | integer | yes |

Counts: 40 request field rows and 334 response field rows.

### 28.4 Period close

The close is the control list evaluated live: no stored checklist, no stored balance. Every attempt stores the nine (or however many are active) per-control results with their measured values as evidence.

#### GET /api/v1/period-close

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `controls.read`. The close page of one period: every active close control of the company **evaluated against the live ledger now** (a dry run: nothing is stored), the stored attempts with their per-control results, and the close and reopen sign-offs.
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647), required; `period_id`: integer (min 1; max 2147483647), required.
- **Response schema:** 200 `ClosePage`: `company_id`, `company_code`, `period` (`PeriodView`: name, dates, `status`, `closed_at`), `evaluation` (`passed`, `failing_controls` in register order, `controls[]` each with `code`, `name`, `pass_condition`, `owner_role_code`, `due_working_day`, `passed`, `status`, `measured`, `message`), `attempts[]` (`AttemptView` with the stored `controls[]`), `signoffs[]`, `closed_by`, `labels`, `allowed_actions`.
- **Validation:** the period must belong to the company (404 otherwise). The evaluation reads the ledger as it stands whatever the period's status, so on a closed period it says whether the controls would still pass now. `allowed_actions`: `attempt_close` (a `periods.close` holder, an open period, every earlier period closed) and `reopen` (a `periods.reopen` holder who did not close it; the company's latest closed period, never one before go-live).
- **Permissions:** `controls.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `AUDITOR`).
- **Segregation of duties:** none (a read).
- **Error handling:** 401 `not_authenticated`; 404 `not_found` (unknown period or company, or a company the caller cannot access); 403 `forbidden`; 422 list body for schema violations (section 2); 422 `no_close_controls` (the company has no active close controls).
- **Database effects:** Read-only: `control_register`, `financial_periods`, `period_close_attempts`, `control_tests`, `period_close_signoffs`, and for the evaluators `ledger_entries`, `journal_headers`, bank reconciliation and statement tables, sub-ledger balances, FX revaluations, payroll runs. Nothing is written and no balance is stored.
- **Audit effects:** None.

#### POST /api/v1/period-close/attempts

- **Method:** POST. Success status: 201 (also when the result is `blocked`: a blocked close is an outcome, not an error).
- **Purpose:** Needs `periods.close`. Evaluates every active close control against the ledger as it stands, stores the attempt (next attempt number for the period) and one result per control with its measured values, and audits it. `result` is `blocked` (the period stays `open`; `attempt.failing_controls` lists the failing control codes in register order) or `passed` (the period becomes `closed`, `closed_at` is set and a `closed` sign-off records who and when). **The close posts no journal.**
- **Request schema:** Body `CloseAttemptCreate`: `company_id`, `period_id` (integers, min 1; max 2147483647), both required.
- **Response schema:** 201 `CloseAttemptResponse`: `result` (`blocked` or `passed`), `controls[]` (this attempt's results), `period_status`, `attempt` (`AttemptView`), `signoff` (`SignoffView` or null; set when passed), `allowed_actions`.
- **Validation:** checked in this order: the period belongs to the company (404); `period_already_closed`; the period is `open` (a `future` period: `period_not_closable`); every earlier period of the company is closed (`earlier_period_open`); the approval matrix for document type `period_close` (band 0 to open-ended: `GROUP_FD`, `FD`, `FC`). Attempts are numbered 1, 2, 3 without gaps (a trigger). A control that fails does not stop the others: all are evaluated and stored.
- **Permissions:** `periods.close` in the company (`GROUP_FD`, `FD`, `FC`).
- **Segregation of duties:** the close itself has no preparer. Journal preparation and the close permission are a listed `sod_rules` conflict, mitigated by the per-document check that a journal's approver is never its preparer.
- **Error handling:** 401 `not_authenticated`; 404 `not_found`; 403 `forbidden`; 403 `approval_limit_exceeded` / `approval_matrix_missing` (an approver role outside the band, or a company with no `period_close` band); 409 `period_already_closed`; 409 `period_not_closable` (`detail.period_status`); 409 `earlier_period_open` (`detail.earlier_period`); 422 `no_close_controls`; 422 list body.
- **Database effects:** One transaction. Inserts one `period_close_attempts` row and one `control_tests` row per control (`kind` `automated`, `status` `recorded`, `result` `pass` or `fail`, `measured` JSON). If passed: updates `financial_periods.status` to `closed` and sets `closed_at`, and inserts a `period_close_signoffs` row (`closed`). After a pass the database refuses any `ledger_entries` insert into that period (trigger). No journal, ledger entry or balance is written.
- **Audit effects:** `period_close.attempted` (entity `financial_period`, id of the period; `detail_json` `{period, attempt_id, attempt_number, result, failing_controls, controls}`, where `controls` maps each control code to passed true/false), one `control_test.recorded` per control (entity `control_test`; `{control, result, attempt_id, period}`), and, when passed, `period.closed` (`{period, attempt_id, attempt_number, signoff_id}`).

#### GET /api/v1/period-close/attempts/{attempt_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `controls.read`. One stored attempt with its per-control results. The measured values are those stored with that attempt (the evidence of that evaluation), **not** a balance read now.
- **Request schema:** Path: `attempt_id`: integer (min 1; max 2147483647).
- **Response schema:** 200 `AttemptDetail`: `attempt` (`AttemptView`), `period` (`PeriodView`), `allowed_actions`.
- **Validation:** the attempt must be of a company the caller can access.
- **Permissions:** `controls.read` in the attempt's company.
- **Segregation of duties:** none.
- **Error handling:** 401; 404 `not_found`; 403 `forbidden`; 422 list body.
- **Database effects:** Read-only: `period_close_attempts`, `control_tests`, `control_register`, `financial_periods`.
- **Audit effects:** None.

#### POST /api/v1/periods/{period_id}/reopen

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `periods.reopen`. Reopens the company's **latest closed** period, never one before go-live, and never by the user who closed it. The attempt history is kept; a `reopened` sign-off records who, when and why. The ledger is untouched.
- **Request schema:** Path: `period_id`: integer (min 1; max 2147483647). Body `ReopenBody`: `reason`: string (min length 3; max length 500), required.
- **Response schema:** 200 `ReopenResponse`: `period`, `signoff`, `allowed_actions`.
- **Validation:** the period is `closed` (`period_not_closed`); it starts on or after go-live (`period_before_go_live`); no later period of the company is closed (`not_latest_closed_period`, `detail.latest_closed`); the reopener is not the user who last closed it; then the approval matrix for `period_reopen` (`GROUP_FD`, `FD`).
- **Permissions:** `periods.reopen` in the period's company (`GROUP_FD`, `FD`; a Financial Controller can close but not reopen).
- **Segregation of duties:** the reopener differs from the closer: 403 `segregation_of_duties` (engine and API) and a database trigger on `period_close_signoffs`.
- **Error handling:** 401; 404 `not_found`; 403 `forbidden`; 403 `segregation_of_duties`; 403 `approval_limit_exceeded` / `approval_matrix_missing`; 409 `period_not_closed`; 409 `period_before_go_live`; 409 `not_latest_closed_period`; 422 `reason_required` (checked by the engine before the period status, so a blank reason answers 422 even for an open period; the schema's 3-character minimum answers first with the 422 list body); 422 list body.
- **Database effects:** Updates `financial_periods.status` to `open` and clears `closed_at`; inserts a `period_close_signoffs` row (`reopened`, with the reason). Reopened periods accept journals again.
- **Audit effects:** `period.reopened` (entity `financial_period`; `{period, reason, signoff_id}`).

### 28.5 Controls and manual control tests

#### GET /api/v1/controls

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `controls.read`. The control register of a company: close controls (`category` `close`, automated, they gate the period close) and manual key controls (`category` `key`, tested and signed off by people, they never gate a close).
- **Request schema:** Query: `company_id`: integer (min 1; max 2147483647), required; `category`: `close` or `key`, optional (anything else is a 422 list body).
- **Response schema:** 200 `ControlPage`: `items[]` `ControlView` (id, `code`, `name`, `pass_condition`, `description`, `control_type`, `category`, `evaluator`, `parameters`, `owner_role_code`, `due_working_day`, `frequency`, `risk`, `sort_order`, `is_active`, `allowed_actions`), `total`. Ordered by category then register order.
- **Validation:** none beyond the schema. `allowed_actions`: `test` when the caller may record a test of that control (the user access review is the auditor's; the other key controls are `FC` and `FM`).
- **Permissions:** `controls.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `AUDITOR`).
- **Segregation of duties:** none.
- **Error handling:** 401; 404 `not_found` (company); 403 `forbidden`; 422 list body.
- **Database effects:** Read-only: `control_register`.
- **Audit effects:** None.

#### GET /api/v1/controls/{control_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `controls.read`. One control with, for an automated control and a `period_id`, its **live status for that period** (evaluated now; nothing stored), and its stored history.
- **Request schema:** Path: `control_id`; Query: `period_id`: integer or null (a period of the control's company).
- **Response schema:** 200 `ControlDetail`: `control`, `live` (`LiveControlStatus`: `period_id`, `period_name`, `passed`, `status`, `measured`, `message`; null for a manual control or without `period_id`), `history[]` (`StoredControlResult`: the measured values of each close attempt for an automated control, each manual test otherwise; newest first, at most 200; limited to the period when `period_id` is given), `allowed_actions`.
- **Validation:** the period must belong to the control's company.
- **Permissions:** `controls.read` in the control's company.
- **Segregation of duties:** none.
- **Error handling:** 401; 404 `not_found` (control, period or company not accessible); 403 `forbidden`; 422 list body.
- **Database effects:** Read-only (the evaluators read the ledger and the sub-ledgers).
- **Audit effects:** None.

#### GET /api/v1/control-tests

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `controls.read`. The manual control tests of a company, newest first. Automated close results are not tests here: read them from the close attempts.
- **Request schema:** Query: `company_id` (required); `control_id`, `period_id`: integers, optional; `status`: `draft`, `submitted`, `signed_off` or `returned`, optional.
- **Response schema:** 200 `ControlTestPage`: `items[]` `ControlTestSummary` (control code and name, period, `result`, `status`, tester, `tested_at`, `submitted_at`, `can_raise_finding`, `allowed_actions`), `total`.
- **Validation:** none beyond the schema.
- **Permissions:** `controls.read` in the company.
- **Segregation of duties:** none.
- **Error handling:** 401; 404; 403 `forbidden`; 422 list body.
- **Database effects:** Read-only: `control_tests`, `control_register`, `financial_periods`.
- **Audit effects:** None.

#### POST /api/v1/control-tests

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `controls.test`. The tester records a manual key control test for a period as a **draft**: sample, steps and a result (`effective` or `deficient`).
- **Request schema:** Body `ControlTestCreate`: `control_id`, `period_id` (required); `result`: `effective` or `deficient` (required); `sample_description`, `steps`: string (min length 1; max length 2000) or null.
- **Response schema:** 201 `ControlTestDetail` (the summary plus `company_code`, `sample_description`, `steps`, `evidence[]`, `signoffs[]`).
- **Validation:** the control and period exist and are of one company (404 otherwise); the control is a manual key control (409 `control_not_manual` for a close control); it is active (409 `control_inactive`); the period is not `future` (409 `period_not_testable`). **The user access review is recorded by the Auditor only; the Auditor records no other test (403 `forbidden`); the other key controls are `FC` and `FM`.**
- **Permissions:** `controls.test` in the control's company (`FC`, `FM`, `AUDITOR` for the access review only).
- **Segregation of duties:** the tester becomes the one who cannot sign it off.
- **Error handling:** 401; 404 `not_found`; 403 `forbidden`; 409 `control_not_manual`, `control_inactive`, `period_not_testable`; 422 `validation_error`; 422 list body.
- **Database effects:** Inserts one `control_tests` row (`kind` `manual`, `status` `draft`; a trigger refuses any other starting status).
- **Audit effects:** `control_test.created` (entity `control_test`; `{control, period_id, result}`).

#### GET /api/v1/control-tests/{test_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `controls.read`. One manual test with its evidence (attachments carry their SHA-256) and sign-offs.
- **Request schema:** Path: `test_id`.
- **Response schema:** 200 `ControlTestDetail`. `allowed_actions`: `edit`, `add_evidence`, `submit` (the tester, draft or returned), `sign_off`, `return` (a `controls.signoff` holder who is not the tester, submitted), `raise_finding` (a signed-off **deficient** test, for a `findings.raise` holder).
- **Validation:** the test must be of a company the caller can access.
- **Permissions:** `controls.read` in the test's company.
- **Segregation of duties:** none.
- **Error handling:** 401; 404 `not_found`; 403 `forbidden`; 422 list body.
- **Database effects:** Read-only: `control_tests`, `control_evidence`, `attachments`, `control_signoffs`.
- **Audit effects:** None.

#### PUT /api/v1/control-tests/{test_id}

- **Method:** PUT. Success status: 200.
- **Purpose:** Needs `controls.test`. Change the sample, steps or result of **your own draft or returned** test. A field left out is unchanged.
- **Request schema:** Path: `test_id`. Body `ControlTestUpdate`: `result`: `effective` or `deficient` or null; `sample_description`, `steps`: string (min length 1; max length 2000) or null. All optional.
- **Response schema:** 200 `ControlTestDetail`.
- **Validation:** the caller is the tester (403 `forbidden` otherwise); the test is a draft or returned (409 `invalid_status` afterwards: a submitted test's content is frozen, and the database enforces it).
- **Permissions:** `controls.test` in the test's company, and the same per-control rule as create.
- **Segregation of duties:** only the tester edits.
- **Error handling:** 401; 404 `not_found`; 403 `forbidden`; 409 `invalid_status`; 422 `validation_error`; 422 list body.
- **Database effects:** Updates `control_tests` (`result`, `sample_description`, `steps`).
- **Audit effects:** `control_test.updated` (`{control, changed, result}`).

#### POST /api/v1/control-tests/{test_id}/evidence

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `controls.test`. Add evidence to your draft or returned test: a note, optionally with an uploaded attachment of the same company (`POST /attachments`), or, **for the user access review only**, `system_snapshot=true`: the live segregation-of-duties and access report of the company taken now, stored as a TXT attachment with its SHA-256.
- **Request schema:** Path: `test_id`. Body `EvidenceCreate`: `description`: string (max length 500; the engine refuses a blank one), required; `attachment_id`: integer or null; `system_snapshot`: boolean (default false).
- **Response schema:** 201 `ControlTestDetail` (the new evidence is in `evidence[]`).
- **Validation:** the caller is the tester; the test is a draft or returned (409 `invalid_status`); an attachment of another company is 404; an attachment and a snapshot together is 422 `validation_error`; a snapshot on a control other than the user access review is 422 `snapshot_not_available`.
- **Permissions:** `controls.test` in the test's company.
- **Segregation of duties:** only the tester adds evidence; evidence cannot be added once the test is submitted (a trigger).
- **Error handling:** 401; 404 `not_found`; 403 `forbidden`; 409 `invalid_status`; 422 `validation_error`; 422 `snapshot_not_available`; 422 list body.
- **Database effects:** Inserts a `control_evidence` row; for a snapshot also an `attachments` row and its file.
- **Audit effects:** `control_test.evidence_added` (`{control, evidence_id, attachment_id, snapshot}`); a snapshot also writes `attachment.uploaded`.

#### POST /api/v1/control-tests/{test_id}/submit

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `controls.test`; the tester only. Draft or returned to `submitted`; the test is then frozen until it is signed off or returned.
- **Request schema:** Path: `test_id`. No body.
- **Response schema:** 200 `ControlTestDetail`.
- **Validation:** needs the sample (422 `validation_error`), the steps (422 `validation_error`) and at least one piece of evidence (422 `evidence_required`); status draft or returned (409 `invalid_status`).
- **Permissions:** `controls.test` in the test's company.
- **Segregation of duties:** the tester submits; someone else decides.
- **Error handling:** 401; 404; 403 `forbidden` (not the tester); 409 `invalid_status`; 422 `validation_error`, `evidence_required`.
- **Database effects:** Updates `control_tests` (`status`, `submitted_at`).
- **Audit effects:** `control_test.submitted` (`{control, was, result}`).

#### POST /api/v1/control-tests/{test_id}/signoff

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `controls.signoff`. Accept a submitted test: `submitted` to `signed_off`; the test is then frozen. A signed-off **deficient** test offers "Raise finding" to a `findings.raise` holder.
- **Request schema:** Path: `test_id`. Body `SignoffBody`: `comment`: string (min length 1; max length 1000) or null.
- **Response schema:** 200 `ControlTestDetail`.
- **Validation:** status `submitted` (409 `invalid_status`, checked first); then the signer is not the tester (403 `segregation_of_duties`).
- **Permissions:** `controls.signoff` in the test's company (`GROUP_FD`, `FD`, `FC`).
- **Segregation of duties:** the signer differs from the tester: engine, API and a database trigger (`trg_control_signoffs_signer_not_tester`).
- **Error handling:** 401; 404; 403 `forbidden`; 403 `segregation_of_duties`; 409 `invalid_status`; 422 list body.
- **Database effects:** Inserts a `control_signoffs` row (`accepted`), then updates `control_tests.status` to `signed_off` (a trigger refuses the status without the sign-off row).
- **Audit effects:** `control_test.signed_off` (`{control, decision, result, tested_by, comment}`).

#### POST /api/v1/control-tests/{test_id}/return

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `controls.signoff`. Return a submitted test to the tester with a reason: `submitted` to `returned`; the tester may change it and submit again.
- **Request schema:** Path: `test_id`. Body `ReturnBody`: `reason`: string (min length 3; max length 500), required.
- **Response schema:** 200 `ControlTestDetail`.
- **Validation:** as sign-off (status first, then not the tester); the reason is stored as the sign-off comment.
- **Permissions:** `controls.signoff` in the test's company.
- **Segregation of duties:** as sign-off.
- **Error handling:** 401; 404; 403 `forbidden`; 403 `segregation_of_duties`; 409 `invalid_status`; 422 list body.
- **Database effects:** Inserts a `control_signoffs` row (`returned`, with the comment), then updates `control_tests.status` to `returned`.
- **Audit effects:** `control_test.returned` (same `detail_json` keys as sign-off).

### 28.6 Evidence files

Files are uploaded as **base64 JSON** (no new dependency, plan D11): at most 2 MB; PDF, PNG, JPEG, CSV or TXT; stored content-addressed by SHA-256 under `NSIMBE_EVIDENCE_DIR`, never executed, never rendered.

#### POST /api/v1/attachments

- **Method:** POST. Success status: 201.
- **Purpose:** Needs a permission that attaches evidence in the company: `controls.test`, `findings.raise`, `findings.close`, `findings.respond` or `compliance.complete`. Upload an evidence file for later attachment to a control test, finding, action or compliance item.
- **Request schema:** Body `AttachmentUpload`: `company_id` (required); `filename`: string (max length 100); `content_type`: string (max length 100); `content_base64`: string (min length 1; max length 3000000). The schema declares `filename` and `content_type` with a minimum length of 0; the engine refuses an empty name or type (422 `attachment_rejected`).
- **Response schema:** 201 `AttachmentView`: `id`, `company_id`, `filename`, `content_type`, `size_bytes`, `sha256`, `uploaded_by`, `uploaded_at`, `download_url`, `allowed_actions`.
- **Validation:** the name is reduced to a safe basename (directories dropped, unsafe characters replaced by `_`, at most 100 characters, extension kept); the declared type is one of `application/pdf`, `image/png`, `image/jpeg`, `text/csv`, `text/plain`; the extension matches the type; the magic bytes match (a PDF, PNG or JPEG signature; a text file is valid UTF-8 without NUL bytes); the content is valid base64, not empty and at most 2 MB. Any failure is 422 `attachment_rejected` with the reason in `message`.
- **Permissions:** one of the five permissions above in the company.
- **Segregation of duties:** none.
- **Error handling:** 401; 404 `not_found` (company not accessible); 403 `forbidden`; 422 `attachment_rejected`; 422 list body.
- **Database effects:** Inserts one `attachments` row (insert-only) and writes the file once, atomically, at `<evidence dir>/<first two hex>/<sha256>`; an identical file is not written twice.
- **Audit effects:** `attachment.uploaded` (entity `attachment`; `{filename, content_type, size_bytes, sha256}`).

#### GET /api/v1/attachments/{attachment_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Needs a read permission in the file's company: `controls.read`, `findings.read`, `compliance.read` or `audit.read`. The file's details with its SHA-256.
- **Request schema:** Path: `attachment_id`.
- **Response schema:** 200 `AttachmentView`.
- **Validation:** a file of another company is 404.
- **Permissions:** any of the four read permissions in the file's company.
- **Segregation of duties:** none.
- **Error handling:** 401; 404 `not_found`; 403 `forbidden`; 422 list body.
- **Database effects:** Read-only: `attachments`.
- **Audit effects:** None.

#### GET /api/v1/attachments/{attachment_id}/download

- **Method:** GET. Success status: 200 (`application/octet-stream`).
- **Purpose:** As the details route. The stored bytes are re-checked against the recorded SHA-256 and sent as an attachment (`Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`); a browser never renders them.
- **Request schema:** Path: `attachment_id`.
- **Response schema:** 200 binary file.
- **Validation:** the stored file exists and still hashes to `sha256`.
- **Permissions:** as the details route.
- **Segregation of duties:** none.
- **Error handling:** 401; 404 `not_found`; 404 `attachment_file_missing` (the row exists, the file does not); 403 `forbidden`; 409 `attachment_integrity_failed` (the stored bytes changed); 422 list body.
- **Database effects:** Read-only; reads the file.
- **Audit effects:** None (a download is not audited).

### 28.7 Audit log

The audit log is **insert-only** (triggers), not tamper-proof. Every Day 9 action writes through the common `record_audit_event()`; the earlier per-module helpers keep working.

#### GET /api/v1/audit-logs

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `audit.read` (in `company_id` when given, else in at least one company). The audit log, filtered, newest first. The caller sees the rows of the companies where they hold `audit.read`; rows that belong to no company (logins, backups) are added for callers whose role is `AUDITOR` or `SYS_ADMIN` (in the seed only the Auditor holds `audit.read`, so only the Auditor reaches them).
- **Request schema:** Query: `company_id`, `user_id`: integers, optional; `action`: exact action name (max length 60); `entity_type`, `entity_id`: strings (max length 60); `date_from`, `date_to`: dates, inclusive days; `limit`: integer (min 1; max 200; default 50); `offset`: integer (min 0; max 10000000; default 0).
- **Response schema:** 200 `AuditPage`: `items[]` `AuditRow` (`id`, `occurred_at`, `actor` (`UserRef` or null), `company_id`, `action`, `entity_type`, `entity_id`, `detail` object or null), `total`, `limit`, `offset`, `allowed_actions` (`export` for an `audit.export` holder).
- **Validation:** `date_from` after `date_to` is 422 `invalid_date_range`.
- **Permissions:** `audit.read` (`GROUP_FD`, `FD`, `FC`, `AUDITOR`).
- **Segregation of duties:** none.
- **Error handling:** 401; 404 `not_found` (a `company_id` the caller cannot access); 403 `forbidden`; 422 `invalid_date_range`; 422 list body.
- **Database effects:** Read-only: `audit_logs`.
- **Audit effects:** None.

#### GET /api/v1/audit-logs/export

- **Method:** GET. Success status: 200 (`text/csv`, attachment `audit-log.csv`).
- **Purpose:** Needs `audit.export`. The same filters as the viewer without paging, at most 100,000 rows. Columns: `id`, `occurred_at`, `actor_user_id`, `company_id`, `action`, `entity_type`, `entity_id`, `detail_json`. Cells a spreadsheet could read as a formula (starting `=`, `+`, `-`, `@`, tab or carriage return) are prefixed with an apostrophe. Headers: `X-Row-Count`, `X-Truncated` (`true` when the file was cut at the limit), `X-Content-Type-Options: nosniff`.
- **Request schema:** Query as `/audit-logs`, without `limit` and `offset`: `company_id`, `user_id`, `action`, `entity_type`, `entity_id`, `date_from`, `date_to`, all optional.
- **Response schema:** 200 CSV text.
- **Validation:** `invalid_date_range` as above.
- **Permissions:** `audit.export` in the scope (`GROUP_FD`, `FD`, `FC`, `AUDITOR`).
- **Segregation of duties:** none.
- **Error handling:** 401; 404; 403 `forbidden`; 422 `invalid_date_range`; 422 list body.
- **Database effects:** Reads `audit_logs`, then inserts one audit row.
- **Audit effects:** `audit_log.exported` (entity `audit_log`; `{rows, total_matching, company_id, user_id, action, ...}`), written after the file is built, so it is not in the file.

#### GET /api/v1/audit-trail

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `audit.read`. Everything that happened to one record, **oldest first**, with the actor: for example `entity_type` `financial_period` and a period id (every close attempt, the close, a reopening), `control_test` and a test id (created, evidence added, submitted, signed off) or `journal_header` and a journal id (prepared, submitted, approved, posted).
- **Request schema:** Query: `entity_type`: string (min length 1; max length 60), required; `entity_id`: string (min length 1; max length 60), required; `company_id`: integer, optional.
- **Response schema:** 200 `TrailPage`: `entity_type`, `entity_id`, `items[]` `AuditRow`, `total`.
- **Validation:** the same scope as the viewer: rows of companies the caller may read, plus company-less rows for the Auditor.
- **Permissions:** `audit.read`.
- **Segregation of duties:** none.
- **Error handling:** 401; 404; 403 `forbidden`; 422 list body.
- **Database effects:** Read-only: `audit_logs`.
- **Audit effects:** None.

### 28.8 Audit findings

Raised by the Auditor; owned by a finance user who holds `findings.respond` (an auditor can never own a remediation); closed by the Auditor, never the owner. Status flow: `open`, `responded` (the owner, with at least one action), `remediated` (every action done), `closed` (then frozen). References are `AF-<entity>-<year>-<nnn>`. Overdue is computed against the demo date.

#### GET /api/v1/audit-findings

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `findings.read`. The findings of a company, newest first.
- **Request schema:** Query: `company_id` (required); `status`: `open`, `responded`, `remediated` or `closed`; `severity`: `low`, `medium` or `high`; `owner_user_id`: integer; `overdue`: boolean (default false; only findings with an open action due before the demo date).
- **Response schema:** 200 `FindingPage`: `items[]` `FindingSummary` (reference, title, severity, status, owner, raiser, closer, links, `action_count`, `open_action_count`, `overdue_action_count`, `overdue`, `allowed_actions`), `total`.
- **Validation:** none beyond the schema.
- **Permissions:** `findings.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `AUDITOR`).
- **Segregation of duties:** none.
- **Error handling:** 401; 404; 403 `forbidden`; 422 list body.
- **Database effects:** Read-only: `audit_findings`, `audit_actions`.
- **Audit effects:** None.

#### POST /api/v1/audit-findings

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `findings.raise`. Raise a finding with title, severity, description and recommendation, optionally linked to a control, a control test and/or a close attempt of the same company, with an owner.
- **Request schema:** Body `FindingCreate`: `company_id`, `title` (max 200), `severity`, `description`, `recommendation` (max 2000 each), `owner_user_id` (required); `control_id`, `control_test_id`, `close_attempt_id` (integers or null).
- **Response schema:** 201 `FindingDetail` (the summary plus `description`, `recommendation`, `actions[]`, `evidence[]`, `closing_comment`).
- **Validation:** the linked records exist in the company (404 otherwise; a control test of a different control is 422 `validation_error`); the owner is an active user who holds `findings.respond` in the company and is not the auditor raising it (422 `invalid_owner`: an auditor can never own a finding).
- **Permissions:** `findings.raise` in the company (`AUDITOR`).
- **Segregation of duties:** the raiser cannot own the finding; the closer will differ from the owner.
- **Error handling:** 401; 404 `not_found`; 403 `forbidden`; 422 `invalid_owner`; 422 `validation_error`; 422 list body.
- **Database effects:** Inserts one `audit_findings` row (`open`; a trigger refuses any other starting status; links must be of the finding's company).
- **Audit effects:** `audit_finding.raised` (entity `audit_finding`; `{reference, severity, owner_user_id, control_id, control_test_id, ...}`).

#### GET /api/v1/audit-findings/{finding_id}

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `findings.read`. One finding with its actions, evidence and closing comment. Each action and the finding carry `allowed_actions` (`add_action`, `respond`, `remediate`, `add_evidence`, `close`, `complete`): what the server would accept from the caller now.
- **Request schema:** Path: `finding_id`.
- **Response schema:** 200 `FindingDetail`.
- **Validation:** the finding must be of a company the caller can access.
- **Permissions:** `findings.read` in the finding's company.
- **Segregation of duties:** none.
- **Error handling:** 401; 404; 403 `forbidden`; 422 list body.
- **Database effects:** Read-only: `audit_findings`, `audit_actions`, `audit_evidence`, `attachments`.
- **Audit effects:** None.

#### POST /api/v1/audit-findings/{finding_id}/actions

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `findings.respond`; only the **finding's owner** adds actions. A remediation action with a description, an owner and a due date.
- **Request schema:** Path: `finding_id`. Body `ActionCreate`: `description` (max 2000), `owner_user_id`, `due_date` (all required).
- **Response schema:** 201 `FindingDetail`.
- **Validation:** the caller is the owner (403 `forbidden` otherwise); the action owner is an active user holding `findings.respond` in the company (422 `invalid_owner`); the finding is `open` or `responded` (409 `invalid_status`; a trigger refuses it on a remediated or closed finding).
- **Permissions:** `findings.respond` in the company (`FD`, `FC`, `FM`).
- **Segregation of duties:** an auditor cannot own an action.
- **Error handling:** 401; 404; 403 `forbidden`; 409 `invalid_status`; 422 `invalid_owner`; 422 `validation_error`; 422 list body.
- **Database effects:** Inserts one `audit_actions` row (`open`).
- **Audit effects:** `audit_action.added` (entity `audit_finding`; `{reference, action_id, owner_user_id, due_date}`).

#### POST /api/v1/audit-actions/{action_id}/complete

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `findings.respond`; the **action's owner or the finding's owner**. Completes an action with a note and an optional evidence attachment.
- **Request schema:** Path: `action_id`. Body `ActionComplete`: `note` (max 2000, required); `attachment_id`: integer or null (same company).
- **Response schema:** 200 `FindingDetail`.
- **Validation:** 409 `invalid_status` once the action is done or when the finding is remediated or closed; an attachment of another company is 404.
- **Permissions:** `findings.respond` in the company.
- **Segregation of duties:** none beyond ownership.
- **Error handling:** 401; 404; 403 `forbidden`; 409 `invalid_status`; 422 `validation_error`; 422 list body.
- **Database effects:** Updates `audit_actions` (`status` `done`, `completed_by`, `completed_at`); a given attachment is also linked as `audit_evidence`.
- **Audit effects:** `audit_action.completed` (entity `audit_action`; `{reference, finding_id, note, attachment_id}`).

#### POST /api/v1/audit-findings/{finding_id}/evidence

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `findings.respond`; the finding's owner or one of its action owners. Attach an uploaded file to the finding or to one of its actions.
- **Request schema:** Path: `finding_id`. Body `FindingEvidenceCreate`: `attachment_id` (required); `action_id`: integer or null.
- **Response schema:** 201 `FindingDetail`.
- **Validation:** the attachment belongs to the finding's company and the action to the finding (404 otherwise); not once the finding is closed (409).
- **Permissions:** `findings.respond` in the company.
- **Segregation of duties:** none.
- **Error handling:** 401; 404; 403 `forbidden`; 409 `invalid_status`; 422 list body.
- **Database effects:** Inserts one `audit_evidence` row (insert-only).
- **Audit effects:** `audit_finding.evidence_added` (`{reference, evidence_id, attachment_id, action_id}`).

#### POST /api/v1/audit-findings/{finding_id}/respond

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `findings.respond`; the finding's owner only. `open` to `responded`.
- **Request schema:** Path: `finding_id`. No body.
- **Response schema:** 200 `FindingDetail`.
- **Validation:** at least one action (422 `actions_required`); status `open` (409 `invalid_status`).
- **Permissions:** `findings.respond` in the company.
- **Segregation of duties:** none beyond ownership.
- **Error handling:** 401; 404; 403 `forbidden`; 409 `invalid_status`; 422 `actions_required`; 422 list body.
- **Database effects:** Updates `audit_findings.status` to `responded` (a trigger needs an action to exist).
- **Audit effects:** `audit_finding.responded` (`{reference}`).

#### POST /api/v1/audit-findings/{finding_id}/remediate

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `findings.respond`; the finding's owner only. Declares the finding remediated: `responded` to `remediated`.
- **Request schema:** Path: `finding_id`. No body.
- **Response schema:** 200 `FindingDetail`.
- **Validation:** every action must be done (409 `actions_open`); status `responded` (409 `invalid_status`).
- **Permissions:** `findings.respond` in the company.
- **Segregation of duties:** the owner declares it; the Auditor verifies and closes it.
- **Error handling:** 401; 404; 403 `forbidden`; 409 `invalid_status`; 409 `actions_open`; 422 list body.
- **Database effects:** Updates `audit_findings.status` to `remediated` (a trigger requires every action done).
- **Audit effects:** `audit_finding.remediated` (`{reference, actions}`).

#### POST /api/v1/audit-findings/{finding_id}/close

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `findings.close` (the Auditor). Verifies and closes a remediated finding with a closing comment and an optional evidence attachment (for example the close attempt that shows the fix): `remediated` to `closed`; a closed finding is frozen.
- **Request schema:** Path: `finding_id`. Body `FindingClose`: `comment` (max 1000, required); `attachment_id`: integer or null.
- **Response schema:** 200 `FindingDetail`.
- **Validation:** status `remediated` (409 `invalid_status`, checked first); the closer is not the owner (403 `segregation_of_duties`).
- **Permissions:** `findings.close` in the company (`AUDITOR`).
- **Segregation of duties:** the closer differs from the owner: engine, API and a database CHECK (`ck_audit_findings_closer_not_owner`).
- **Error handling:** 401; 404; 403 `forbidden`; 403 `segregation_of_duties`; 409 `invalid_status`; 422 list body.
- **Database effects:** Updates `audit_findings` (`status` `closed`, `closed_by`, `closed_at`); a given attachment is linked as `audit_evidence`.
- **Audit effects:** `audit_finding.closed` (`{reference, comment, attachment_id}`).

### 28.9 Compliance calendar

#### GET /api/v1/compliance-calendar

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `compliance.read`. The occurrences of a company's obligations (UK PAYE/RTI, CIS monthly return, VAT quarterly, Companies House confirmation statement and annual accounts, CT600, German UStVA, AE VAT, and the internal month-end close) from `date_from` to `date_to`, oldest first. **Deadlines are illustrative, not legal advice; only filing dates are listed.** The status is computed against the demo date.
- **Request schema:** Query: `company_id` (required); `date_from`, `date_to`: dates, optional; `status`: `upcoming`, `due`, `overdue` or `completed`, optional.
- **Response schema:** 200 `CompliancePage`: `items[]` `ComplianceItem` (obligation code and name, authority, frequency, due rule, owner role, `period_label`, `due_date`, `status`, `days_until_due`, completion fields, `read_live_from_period`, `period_status`, `illustrative`, `allowed_actions`), `total`, `demo_date`, `labels`.
- **Validation:** the month-end close item is completed when its period is closed (read live) and cannot be completed by hand.
- **Permissions:** `compliance.read` in the company (`GROUP_FD`, `FD`, `FC`, `FM`, `HR_PAYROLL`, `AUDITOR`).
- **Segregation of duties:** none.
- **Error handling:** 401; 404; 403 `forbidden`; 422 list body (an unknown `status`).
- **Database effects:** Read-only: `compliance_calendar`, `compliance_obligations`, `financial_periods`.
- **Audit effects:** None.

#### POST /api/v1/compliance-calendar/{item_id}/complete

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `compliance.complete`. Completes an item with a reference (for example a submission receipt number) and/or an evidence attachment of the same company.
- **Request schema:** Path: `item_id`. Body `ComplianceComplete`: `reference`: string (min length 1; max length 100) or null; `attachment_id`: integer or null. At least one is required.
- **Response schema:** 200 `ComplianceItem`.
- **Validation:** a reference or an attachment (422 `validation_error`); an attachment of another company is 404; 409 `invalid_status` when already completed; 409 `completed_by_period_close` for the month-end close item.
- **Permissions:** `compliance.complete` in the item's company (`FC`, `FM`, `HR_PAYROLL`).
- **Segregation of duties:** none (completing a filing record is not an approval).
- **Error handling:** 401; 404; 403 `forbidden`; 409 `invalid_status`; 409 `completed_by_period_close`; 422 `validation_error`; 422 list body.
- **Database effects:** Updates `compliance_calendar` (`status` `completed`, `completed_by`, `completed_at`, `reference`, `attachment_id`); a completed row is frozen (trigger).
- **Audit effects:** `compliance_item.completed` (entity `compliance_item`; `{obligation, period_label, due_date, reference, attachment_id}`).

### 28.10 Access and the approval matrix

All four routes are read-only: access and the matrix change by migration or seed, **not in the application** (no role editing).

#### GET /api/v1/access/role-permissions

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `access.read` in at least one company. Every role with the permissions it holds and every permission with the roles that hold it, read live from the grants.
- **Request schema:** none.
- **Response schema:** 200 `RolePermissionMatrix`: `roles[]` (`code`, `name`, `permissions[]`), `permissions[]` (`code`, `module`, `roles[]`), `allowed_actions`.
- **Validation:** none.
- **Permissions:** `access.read` (`GROUP_FD`, `FD`, `FC`, `AUDITOR`, `SYS_ADMIN`).
- **Segregation of duties:** none.
- **Error handling:** 401; 403 `forbidden`.
- **Database effects:** Read-only: `roles`, `permissions`, `role_permissions`.
- **Audit effects:** None.

#### GET /api/v1/access/users

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `access.read` in the company. For each active user with a role in force there today: the roles and every permission they give in that company (group-scope roles count in every company).
- **Request schema:** Query: `company_id` (required).
- **Response schema:** 200 `UserAccessPage`: `items[]` `UserAccess` (user, company, `roles[]`, `permissions[]`), `total`.
- **Validation:** none beyond the schema.
- **Permissions:** `access.read` in the company.
- **Segregation of duties:** none.
- **Error handling:** 401; 404; 403 `forbidden`; 422 list body.
- **Database effects:** Read-only: `users`, `user_roles`, `roles`, `role_permissions`.
- **Audit effects:** None.

#### GET /api/v1/access/sod-conflicts

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `access.read` in the company. Each user who effectively holds **both** permissions of a rule in `sod_rules` (17 seeded rules), with the risk and whether a per-document check mitigates it. Computed live; nothing is stored. A test requires **zero unmitigated conflicts** in the seed.
- **Request schema:** Query: `company_id` (required).
- **Response schema:** 200 `SodConflictPage`: `items[]` `SodConflictView` (user, rule code and name, the two permissions, `risk`, the roles that give each, `mitigation`, `mitigated`, `mitigation_text`, `status` `mitigated` or `unmitigated`), `total`, `unmitigated_count`.
- **Validation:** none beyond the schema.
- **Permissions:** `access.read` in the company.
- **Segregation of duties:** this is the report on them.
- **Error handling:** 401; 404; 403 `forbidden`; 422 list body.
- **Database effects:** Read-only: `sod_rules`, grants and assignments.
- **Audit effects:** None.

#### GET /api/v1/approval-matrix

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `access.read` in the company. For each document type the amount bands (functional currency, **inclusive**, a missing maximum is open-ended) and the roles that may approve in each. Enforced by `validate_approval()` in the approve action of every hooked document type (403 `approval_limit_exceeded`; no band covering the amount fails closed with `approval_matrix_missing`). **The thresholds are synthetic demonstration values.** Document types: `manual_journal`, `ap_invoice`, `ap_payment_approve`, `ap_payment_release`, `ar_invoice`, `ar_receipt`, `bank_adjustment`, `suspense_clearance`, `fx_revaluation`, `payroll_run`, `expense_claim_finance`, `period_close`, `period_reopen`.
- **Request schema:** Query: `company_id` (required).
- **Response schema:** 200 `ApprovalMatrixPage`: `items[]` `ApprovalBand` (`document_type`, `label`, `currency_code`, `min_amount_minor`, `max_amount_minor`, `min_amount`, `max_amount`, `approver_roles[]`, `note`), `total`, `labels` (the sentence that the thresholds are synthetic and change by migration or seed only).
- **Validation:** none beyond the schema.
- **Permissions:** `access.read` in the company.
- **Segregation of duties:** none (the per-document preparer-is-not-approver rules still apply separately).
- **Error handling:** 401; 404; 403 `forbidden`; 422 list body.
- **Database effects:** Read-only: `approval_matrix`.
- **Audit effects:** None.

### 28.11 Backups

#### GET /api/v1/backups

- **Method:** GET. Success status: 200.
- **Purpose:** Needs `backups.read`. The backup history, newest first. `recoverable` is true **only when the backup was restored into a temporary database and verified** (`verify_status` `verified`); `status_text` says so in words ("Recoverable - restored and verified at ...", "Not yet verified", "Verification failed").
- **Request schema:** none.
- **Response schema:** 200 `BackupPage`: `items[]` `BackupView` (`file_name`, `size_bytes`, `sha256`, `alembic_revision`, `table_counts`, `ledger_fingerprint`, creator, `created_at`, `verify_status`, verifier, `verified_at`, `verify_detail`, `recoverable`, `status_text`, `allowed_actions`), `total`, `allowed_actions` (`create` for a `backups.manage` holder), `labels`.
- **Validation:** none.
- **Permissions:** `backups.read` or `backups.manage` (`GROUP_FD`, `FD`, `FC`, `AUDITOR`, `SYS_ADMIN`).
- **Segregation of duties:** none.
- **Error handling:** 401; 403 `forbidden`.
- **Database effects:** Read-only: `backup_history`.
- **Audit effects:** None.

#### POST /api/v1/backups

- **Method:** POST. Success status: 201.
- **Purpose:** Needs `backups.manage` (the System Administrator). Takes an SQLite **online backup** of the running database into the backup directory (`NSIMBE_BACKUP_DIR`, default `data/backups/`) and records its size, SHA-256, Alembic revision, per-table row counts and the ledger fingerprint as `not_verified` (**not recoverable yet**).
- **Request schema:** none.
- **Response schema:** 201 `BackupView`.
- **Validation:** the directory must be usable and the database file-based (422 `backup_dir_unusable` when the directory cannot be used; 422 `backup_unsupported` for a non-file database).
- **Permissions:** `backups.manage` (`SYS_ADMIN`).
- **Segregation of duties:** the System Administrator holds no finance approval permission (eleven seeded `sod_rules` pair `backups.manage` with the finance approval permissions and `periods.close`, so the report would flag any user who held both).
- **Error handling:** 401; 403 `forbidden`; 422 `backup_dir_unusable`; 422 `backup_unsupported`.
- **Database effects:** Inserts one `backup_history` row and writes the backup file.
- **Audit effects:** `backup.created` (entity `backup`; `{file_name, size_bytes, sha256, alembic_revision, ledger_fingerprint}`; no company).

#### POST /api/v1/backups/{backup_id}/verify

- **Method:** POST. Success status: 200.
- **Purpose:** Needs `backups.manage`. Restores the file into a temporary database, runs `PRAGMA integrity_check` and compares the Alembic revision, row counts and ledger fingerprint with what was recorded: `verified` (recoverable) or `failed` (every difference listed in `verify_detail`). **A failed check is a result, returned with 200 and stored**; the temporary copy is always deleted.
- **Request schema:** Path: `backup_id`. No body.
- **Response schema:** 200 `BackupView`.
- **Validation:** a backup is verified once (409 `already_verified`); the file must exist (a missing or corrupted file gives a `failed` result, not an error).
- **Permissions:** `backups.manage`.
- **Segregation of duties:** none.
- **Error handling:** 401; 403 `forbidden`; 404 `not_found`; 409 `already_verified`; 422 `backup_dir_unusable` (the backup directory cannot be read or a temporary copy cannot be made); 422 list body.
- **Database effects:** Updates the verify columns of one `backup_history` row (`verify_status`, `verified_by`, `verified_at`, `verify_detail`) once; identity columns are frozen (trigger).
- **Audit effects:** `backup.verified` or `backup.verify_failed` (entity `backup`; `{file_name, result, detail}`).

### 28.12 Changed Day 2 to Day 8 endpoints

No path, method or schema changed. Two behaviours changed:

1. **Eleven approve and release operations now call the approval matrix** (`validate_approval()`; plan D9). After the route's own status and preparer-is-not-approver checks, the approver's roles in the company are checked against the band covering the document's **functional** amount; a refusal is **403 `approval_limit_exceeded`** (or `approval_matrix_missing`) with the band, the required roles and the approver's roles in `detail`, and **nothing changes**:

| Operation | Document type |
|---|---|
| `POST /journals/{journal_id}/approve` (source `manual` only; the opening-balance journal keeps its own permission) | `manual_journal` |
| `POST /supplier-invoices/{invoice_id}/approve` | `ap_invoice` |
| `POST /payment-batches/{batch_id}/approve` | `ap_payment_approve` |
| `POST /payment-batches/{batch_id}/release` | `ap_payment_release` |
| `POST /customer-invoices/{invoice_id}/approve` | `ar_invoice` |
| `POST /customer-receipts/{receipt_id}/approve` | `ar_receipt` |
| `POST /reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/approve` | `bank_adjustment` |
| `POST /suspense-items/{item_id}/clearance/approve` | `suspense_clearance` |
| `POST /fx-revaluations/{revaluation_id}/approve` | `fx_revaluation` |
| `POST /payroll-runs/{run_id}/approve` | `payroll_run` |
| `POST /expense-claims/{claim_id}/finance-approve` | `expense_claim_finance` |

   The seeded bands keep today's approver roles up to 1,000,000.00 (MIEG 1,150,000.00 EUR; MPME 4,600,000.00 AED) and allow only `FD` or `GROUP_FD` above. The largest approval in the frozen bar's journeys is below the first threshold, so every bar flow keeps its approver (`test_d9_bar_approvals.py`). `POST /period-close/attempts` and `POST /periods/{id}/reopen` use the same check (`period_close`, `period_reopen`).
2. **A closed period rejects every journal-producing route.** After a period closes, a journal dated in it is refused: a manual journal draft, submit or post (Day 2 validation reason `period_closed`, 422), and the AP invoice and payment, AR invoice and receipt, bank adjustment, suspense clearance, FX revaluation, payroll run, expense claim and project retention and work-in-progress routes (409 `period_not_open`), nothing saved. A second close of a closed period is 409 `period_already_closed`. A direct `ledger_entries` insert is refused by the database trigger. The following period (still open) keeps accepting journals.

## 29. Day 9 audit actions

Every Day 9 create, upload, edit, submit, sign-off, return, close attempt, close, reopen, finding step, completion, backup and verify writes to `audit_logs` in the same transaction as the change, through the common `record_audit_event(session, actor_user_id, company_id, action, entity_type, entity_id, detail)`: `action` is `{entity}.{verb}`, `entity_id` the record id as text, `company_id` the record's company (none for a backup), `detail_json` a JSON object. Reads (the close page, lists, trails, the matrix, downloads) and refused actions are **not** audited; the CSV export is. A refused action rolls back with its audit row. Day 9 posts no journal, so no `journal.*` row is written by it. From revision 0009 the audit table is insert-only (`DATABASE_DESIGN.md` 15.5): it is not tamper-proof.

| `entity_type` | `action` written | Written by | Typical `detail_json` keys |
|---|---|---|---|
| `financial_period` | `period_close.attempted` | `POST /period-close/attempts` | `period`, `attempt_id`, `attempt_number`, `result`, `failing_controls`, `controls` |
| `financial_period` | `period.closed` | `POST /period-close/attempts` (passed) | `period`, `attempt_id`, `attempt_number`, `signoff_id` |
| `financial_period` | `period.reopened` | `POST /periods/{id}/reopen` | `period`, `reason`, `signoff_id` |
| `control_test` | `control_test.recorded` | `POST /period-close/attempts` (one per control) | `control`, `result`, `attempt_id`, `period` |
| `control_test` | `control_test.created`, `control_test.updated`, `control_test.evidence_added`, `control_test.submitted`, `control_test.signed_off`, `control_test.returned` | the manual test routes | `control`, `period_id`, `result`; `changed`; `evidence_id`, `attachment_id`, `snapshot`; `was`; `decision`, `tested_by`, `comment` |
| `attachment` | `attachment.uploaded` | `POST /attachments` (and an access-review snapshot) | `filename`, `content_type`, `size_bytes`, `sha256` |
| `audit_finding` | `audit_finding.raised`, `audit_action.added`, `audit_finding.responded`, `audit_finding.evidence_added`, `audit_finding.remediated`, `audit_finding.closed` | the finding routes (`audit_action.added` is written against the finding) | `reference`, `severity`, `owner_user_id`, links; `action_id`, `owner_user_id`, `due_date`; `evidence_id`, `attachment_id`, `action_id`; `actions`; `comment`, `attachment_id` |
| `audit_action` | `audit_action.completed` | `POST /audit-actions/{id}/complete` | `reference`, `finding_id`, `note`, `attachment_id` |
| `compliance_item` | `compliance_item.completed` | `POST /compliance-calendar/{id}/complete` | `obligation`, `period_label`, `due_date`, `reference`, `attachment_id` |
| `backup` | `backup.created`, `backup.verified`, `backup.verify_failed` | `POST /backups`, `POST /backups/{id}/verify` | `file_name`, `size_bytes`, `sha256`, `alembic_revision`, `ledger_fingerprint`; `result`, `detail` |
| `audit_log` | `audit_log.exported` | `GET /audit-logs/export` | `rows`, `total_matching`, `company_id`, `user_id`, `action`, the filters |

The close story for a period is read with `GET /audit-trail?entity_type=financial_period&entity_id=<period id>` (attempts, close, reopen) together with the trails of the records that were fixed on the way (the revaluation, the suspense clearance), each in the order the actions happened, with the actor. The eleven approval decisions the approval matrix now guards keep their own audit actions (Days 2 to 8): a refusal writes nothing.

## 30. Day 9 limits and plan versus implementation

Where the code differs from `docs/architecture/day-09-plan.md`, the code is described above. The differences and limits:

- **`docs/api/openapi.json` and the code agree.** The committed file is checked against `create_app().openapi()` by `backend/tests/test_docs_openapi.py` and has 319 operations (281 + 38); `DAY9_ROUTES` lists the 38. Every Day 9 operation in this document was compared with the file for method, path, success status, parameters and request and response schema names on 2026-12-02, and the schema field rows in 28.3 were generated from the file's components (56 new schema names; no existing schema changed).
- **The plan's endpoint table is built as listed, plus two routes.** `PUT /control-tests/{test_id}` (edit your draft or returned test) and `POST /audit-findings/{finding_id}/remediate` (the owner's step between responded and closed; the plan's table listed respond and close only) exist. 38 routes in all.
- **Per-company permissions are checked inside the services**, not by a route-level declaration; the permission acceptance test holds a declared route-to-permission table (`backend/tests/d9_routes.py`) and asserts that it covers every non-GET route in `openapi.json`, then probes every role without the permission (403, or 404 under company isolation, with no row changed) and, for every approve-type route, the preparer (403 `segregation_of_duties`).
- **The auditor's evidence.** `controls.test` is granted to the Auditor so that the Auditor can record the **user access review** test; the service refuses the Auditor any other control (403 `forbidden`), and refuses the finance roles the access review.
- **Findings need an owner who can respond.** The owner and every action owner must hold `findings.respond` in the company (422 `invalid_owner`), which an auditor never does.
- **Schema quirks.** `AttachmentUpload.filename`, `content_type` and `EvidenceCreate.description` declare a minimum length of 0 in OpenAPI; the engines refuse blanks (422 `attachment_rejected`, 422 `validation_error`).
- **Company-less audit rows.** The viewer adds rows that belong to no company (logins, backups) for the `AUDITOR` and `SYS_ADMIN` roles; `SYS_ADMIN` does not hold `audit.read` in the seed, so in practice only the Auditor sees them.
- **Failed verification is a 200.** `POST /backups/{id}/verify` answers 200 with `verify_status` `failed` and the differences in `verify_detail`; only an unknown id (404) or a second verification (409 `already_verified`) are errors.
- **Not built (stated, plan D13):** year-end close and the retained-earnings transfer; `period_close_tasks`, `approval_requests` and `document_register` tables; **role editing** (access is a read-only view and a live SoD report; the quarterly user access review is a manual control whose evidence is the access report snapshot); multi-approver chains; an editable approval matrix (changes by migration or seed); a tamper-evident hash chain on the audit log; **restore through the API** (an offline script only: no route restores the live database); scheduled or off-machine backups; statutory compliance deadlines (the calendar is illustrative and lists filing dates only); multipart uploads (JSON base64, at most 2 MB, PDF, PNG, JPEG, CSV, TXT); group consolidation (a Day 8 gap).
- **Demonstration scale.** The demo data is small and synthetic; the close, the controls, the findings and the calendar were exercised on it, not on a production volume.
- **Bar scope.** Scenario H's close (the nine controls, close attempt 1 blocked by CC6 and CC8, attempt 2 passed, period closed, the journals E-J1 and H-J5 and the closing statements) is asserted by the Day 9 tests from the bar YAML at run time against these routes in an isolated close-world database; this document states no bar figure.
