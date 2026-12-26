# API specification (Day 1, Day 2, Day 3 and Day 4)

Base path: `/api/v1`. FastAPI app `Nsimbe One API` version `0.1.0`
(`backend/app/main.py`). JSON in, JSON out. All data is synthetic.

The machine-readable spec is [`docs/api/openapi.json`](docs/api/openapi.json), generated from the live
app. A test (`backend/tests/test_docs_openapi.py`) fails if the committed file differs from
`app.openapi()`, if an endpoint of the Day 1 or Day 2 plan's contract table is missing, or if the spec holds an endpoint that is in no plan table or in the Day 3 or Day 4 route lists. Regenerate after any
API change, from the repo root (PowerShell):

```powershell
backend\.venv\Scripts\python scripts\export_openapi.py
```

This document describes behaviour the OpenAPI file cannot (permissions, database and audit effects,
isolation). Everything here was checked against the routers in `backend/app/api/`, the services in
`backend/app/services/` and the permission code in `backend/app/permissions/`. Tables and columns are
described in [`DATABASE_DESIGN.md`](DATABASE_DESIGN.md) and
[`docs/database/data-dictionary.md`](docs/database/data-dictionary.md).

There are 134 endpoints: the 12 of Day 1 (sections 5 and 6), the 13 of Day 2 (section 8), the 75 of Day 3 (section 10) and the 34 of Day 4 (section 13: bank accounts and CSV mappings, bank statements, reconciliations, the suspense register and balance sheet reconciliations). Day 3's 75 (section 10: suppliers, customers, contractors and assignments, timesheets, purchase orders and goods receipts, supplier invoices and credit notes, payment batches, customer invoices and receipts, debtor ageing, the approval queue and exchange rates). Day 3 also changes two Day 2 responses (`GET /auth/me` gains `permissions_by_company`; the journal responses gain `source`, `source_reference` and `source_document`, see 10.16). The 75 and the 34 were counted from the committed `docs/api/openapi.json`, which has 134 operations. Day 4 also changes eleven existing endpoints (the journal workflow for opening-balance journals, the new journal sources and `bank_ref` on journal lines and ledger entries, the reversal refusal, and five new approval-queue item types; see 13.9). Day 1's
only writes are the ones login and logout make to `user_sessions`, `users.last_login_at` and
`audit_logs`. Day 2 adds the journal workflow: seven endpoints that create, change and post journals
and write audit rows (sections 8 and 9). Day 2 documents all nine PART 13 headings for every
endpoint (method, purpose, request schema, response schema, validation, permissions, error handling,
database effects, audit effects). Day 3 documents all nine headings for each of its 75 endpoints in section 10, and Day 4 does the same for its 34 endpoints and the 11 changed ones in section 13. Endpoints for the remaining PART 13 resources (FX transactions and revaluations, project budgets, costs and forecasts, employees, payroll, expenses, reports, budgets, controls, period close, imports, exports, integrations) do not exist yet; calling them returns the 404 envelope.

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

Day 4 adds the 34 rows above (details in section 13) and changes the journal, ledger and approvals endpoints listed in 13.9: `POST /journals` and the workflow steps take the opening-balance permissions for `source: opening_balance`, journal lines and ledger entries carry `bank_ref`, and `GET /approvals` lists five more item types.

## 7. Known limitations and open issues

Day 3 limits are listed in section 12 and Day 4 limits in section 15; the items below are from Days 1 and 2 and still stand unless section 12 or 15 says otherwise.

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
- **Purpose:** List the synthetic exchange rates (functional currency per 1 unit of transaction currency, 4 dp text), newest rate date first.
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
- **Validation:** `bank_account_code` must be `1010` (422 `invalid_bank_account`); at least one payment (422 `invalid_payment`); one payment per counterparty (422 `duplicate_counterparty`) and a document in one payment only (422 `duplicate_document`); each document must belong to the counterparty (422 `document_party_mismatch`), be `approved` (409 `invalid_status`), dated on or before the payment date (422 `payment_before_document`), and not already in a live batch (409 `already_in_batch`); a credit note must be paid with its invoice (422 `credit_note_needs_invoice`); all documents of a payment in one currency (422 `mixed_currency`); the net must be above zero (422 `nothing_open`); the rate for the payment date must exist (422 `rate_not_found`); optional `number` `PB-{CC}-{YYYY}-{NNNN}` and `payment_number` `PAY-{CC}-{NNNN}` must match the format and be unused (422 `invalid_number`, 409 `number_in_use`).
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
- **Purpose:** Approve a receipt and post Dr 1010 for the functional amount received, Cr 1100 per allocated invoice (at the invoice's rate and carrying amount, with a `Carrying amount adjustment` line if needed) and 7100 (Cr gain, Dr loss) when the realised FX is not zero. Bar C: GBP 475,000.00 received against INV-UK-1195.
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
- **Not built, by design:** requisitions, supplier and customer contacts, customer credit notes, contractor contracts, multi-level approvals, tolerances on the three-way match (zero tolerance), bank accounts other than 1010 (Day 4 builds bank accounts and reconciliation, section 13, but AP and AR still post to 1010), partial settlement of foreign-currency documents, cash on account, FX revaluation (Day 5) and rate maintenance (Day 5). Exchange rates are synthetic.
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
- **Validation:** Body `AdjustmentInput` `{kind}`. Session `in_progress` (409 `invalid_status`); the bank account must be in the company's functional currency (422 `foreign_currency_adjustment_not_supported`); one pending adjustment per kind (409 `adjustment_pending`, `detail.adjustment_id`); at least one open exception of the kind (422 `nothing_to_adjust`); the period of the period end must exist and be open (422 `period_not_found`, 409 `period_not_open`). The journal description is `Bank charges`, `Unidentified receipt to suspense`, `Unidentified payment to suspense` or `Unidentified items to suspense`.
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
- **Foreign-currency bank accounts** can be imported and matched, but an adjustment is refused (422 `foreign_currency_adjustment_not_supported`) and a ledger line in another currency raises `currency_mismatch`, which blocks sign-off. Revaluation and FX are Day 5.
- **Balance sheet reconciliation source names.** The API shows `bank_reconciliation`, `sub_ledger`, `suspense_register` and `manual`; the table stores `subledger` and `suspense` for the middle two.
- **Suspense clearance counterparties** are `customer` or `supplier` (the request schema), although the ledger also accepts `contractor`; a control account needs a counterparty code.
- **The opening-balance journal has no screen**: it is created through `POST /journals` with `source: opening_balance` and shown by the journal screens.
- **Opening open items** (the debtors and creditors in the opening balance) are not loaded into the AR and AP sub-ledgers; scenario D's L1, L2, L3, L8 and L9 are manual journals that clear them, so the sub-ledger support of 1100 and 2100 in a balance sheet reconciliation differs from the GL until Day 9.
- **Engine-internal codes.** `invalid_kind`, `rules_exist`, `rules_missing` and `journal_series_missing` exist in the banking engine but no Day 4 route can return them (the schema refuses a bad `kind`, the rules row is created with the account, and the numbering series is seeded); `adjustment_stale` with status 500 is an internal consistency guard, not an expected response.
- **Not built:** bank feeds and file formats other than CSV, editing the matching rules, re-opening a closed reconciliation, correcting an imported statement, other bank accounts in AP and AR (they post to 1010), foreign-currency adjustments, bank charges in another currency, a separate exceptions endpoint (exceptions are part of the reconciliation), delete endpoints (nothing is deleted; matches are reversed, adjustments rejected).
- **No CSRF token** on the Day 4 writes either; the Day 1 to Day 3 position in section 7 stands.

