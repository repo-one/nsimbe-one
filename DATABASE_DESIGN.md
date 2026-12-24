# Database design (Day 1 and Day 2)

Scope: the SQLite schema created by Alembic revisions `0001_day1_foundation` and
`0002_day2_general_ledger`, as it exists after Day 2. This is a design document: it explains the
structure, the decisions behind it and where each rule is enforced. Column-by-column detail is not
repeated here; see:

- [`docs/database/data-dictionary.md`](docs/database/data-dictionary.md): every column, type, key,
  constraint, index and trigger.
- [`docs/database/erd.md`](docs/database/erd.md): the entity relationship diagram and the
  FK-derived load order.
- [`DEMO_DATA_SPECIFICATION.md`](DEMO_DATA_SPECIFICATION.md): what the seed loads, the demo date,
  the financial-period status rule and the data-quality checks.
- [`API_SPECIFICATION.md`](API_SPECIFICATION.md): how the API reads and writes these tables.

The code is the source of truth: `backend/migrations/versions/0001_day1_foundation.py` and
`0002_day2_general_ledger.py` (schema and triggers), `backend/app/models/` (ORM),
`backend/app/database/` (engine, naming convention), `backend/app/engines/ledger/` (the accounting
engine that writes the Day 2 tables), `backend/app/demo_data/` (seed and validation).

All data in the database is synthetic. `system_settings` holds `data.classification = synthetic`.

## 1. Domain map

Day 1 builds 13 tables and Day 2 adds 6 (plus Alembic's own `alembic_version`): 19 application
tables in all. PART 5.2 says to implement domains progressively rather than create unused empty
tables, so everything else is deliberately absent.

### 1.1 Day 1 tables

| PART 5.2 domain | Day 1 tables | Role |
|---|---|---|
| Company and organisation | `currencies`, `companies`, `system_settings`, `departments`, `cost_centres`, `financial_periods`, `users`, `roles`, `permissions`, `role_permissions`, `user_roles` | Reference and access data every later day depends on. |
| Audit and compliance (slice) | `audit_logs` | Day 1: login success, login failure and logout. Day 2 adds the journal actions. |
| Infrastructure (slice) | `user_sessions` | Server-side login sessions. `alembic_version` stands in for `schema_migrations`. |

### 1.2 Day 2 tables (revision 0002)

| PART 5.2 domain | Day 2 tables | Role |
|---|---|---|
| General ledger | `chart_of_accounts` | The group-wide chart: the 33 accounts of the bar (`CONVENTIONS.md` section 8), shared by all three entities. |
| General ledger | `journal_headers`, `journal_lines` | A manual journal: workflow state, who did each step, totals, rejection record, and its lines with transaction and functional amounts, rate and dimensions. |
| General ledger | `ledger_entries` | One immutable row per line of a posted journal. The only source of the trial balance and the account ledger. |
| General ledger (supporting) | `journal_sequences` | Gapless journal numbering per company, series, year and month. Not a PART 5.2 name; it is the counter behind `journal_number`. |
| Projects and contracts (slice) | `projects` | The 12 projects, so lines carry a real project dimension. Day 6 extends it (budgets, contracts and so on). |

Relationships in outline (full diagram in `erd.md`): `companies` is the hub. `cost_centres`,
`financial_periods`, `users` (home company) and `user_roles` (scope) point at it; `user_roles` ties
`users` to `roles` for one company or, with `company_id` NULL, for the whole group;
`role_permissions` ties `roles` to `permissions`; `departments` form a tree through
`parent_department_id`; `audit_logs` and `user_sessions` point at `users`. On Day 2,
`journal_headers` points at `companies`, `financial_periods`, `currencies` and `users` (preparer,
approver, poster, rejecter) and at itself (`reverses_journal_id`); `journal_lines` point at their
header, an account, a project and a cost centre; `ledger_entries` point at the header, the line
(UNIQUE, one entry per line), the account and the period.

### 1.3 Deliberately not built

Not built on Day 1 or Day 2 (each arrives with the day that has a consumer for it):

- In the Company and organisation domain: `subsidiaries` (see decision 2.7) and `exchange_rates`
  (exchange rates are Day 5; the Day 2 API refuses non-functional currencies, see 2.10).
- Whole domains: People and relationships; Projects and contracts (beyond the minimal `projects`);
  AP and procurement; AR; Banking and reconciliation; FX and treasury; Payroll and expenses;
  Reporting and FP&A.
- Remaining Audit and compliance tables (`audit_evidence`, `approval_matrix`, `control_register`,
  `period_close_tasks` and the rest).
- Remaining Infrastructure tables (`import_jobs`, `export_jobs`, `notifications`, `attachments`,
  `integration_configs`, `application_events`, `backup_history` and the rest).

**PART 5.2 General ledger tables not built on Day 2.** PART 5.2 lists 13 General ledger tables;
Day 2 builds `chart_of_accounts`, `journal_headers`, `journal_lines` and `ledger_entries`. The other
nine have no consumer yet, so none exists. The reason in each case is from the Day 2 plan
(`docs/architecture/day-02-plan.md`, "Fixed decisions"):

| PART 5.2 table | Why it is not built on Day 2 | Where the need is met instead |
|---|---|---|
| `account_balances` | A stored balance is a second copy of the truth that can drift from the entries. Day 2 has no consumer that needs speed. | Computed from `ledger_entries` on each request (`engines/ledger/queries.py`), indexed on (company_id, account_id, gl_date). |
| `opening_balances` | There are no entries before FY2026/27; the Day 2 trial balance is cumulative from the first entry, starting from an empty ledger. Year-end roll-forward is Day 9's. | The account ledger takes its opening balance as the signed sum of entries before `date_from`. |
| `journal_approvals` | One approval per journal; a separate table would repeat what the header holds. | `journal_headers.approved_by_user_id`, `approved_at`, `posted_*`, `rejected_*`, and the `audit_logs` rows (`journal.submitted`, `journal.approved`, `journal.rejected`, `journal.posted`). A multi-level approval matrix is Day 9. |
| `journal_reversals` | A reversal is itself a journal that goes through approval and posting. | `journal_headers.reverses_journal_id`, `reversal_reason`, journal type `reversal`, and a partial unique index allowing one live reversal per journal. |
| `account_categories` | Nothing groups accounts yet beyond the account type. | `chart_of_accounts.account_type` (asset, liability, equity, income, cost_of_sales, expense, finance). |
| `accruals` | No schedule or auto-reversal engine is built. | The bar's accrual is an ordinary manual journal of type `accrual`; the type is a label, not a schedule. |
| `prepayments` | As `accruals`. | Journal type `prepayment` (a label only). |
| `fixed_assets` | Fixed-asset register is not a Day 2 deliverable. | Only the accounts 1500, 1510 and 6800 exist in the chart. |
| `depreciation_runs` | No depreciation engine on Day 2. | None. |

## 2. Key design decisions

### 2.1 Money: integer minor units and Decimal rates

From Day 2 the database holds money. The rules, from MASTER_BUILD_PROMPT PART 5.3 and the bar's
`CONVENTIONS.md` sections 3 and 4:

- Every amount column is an `INTEGER` count of minor units (pence for GBP): `total_debit_minor`,
  `total_credit_minor`, `transaction_amount_minor`, `functional_amount_minor`, `debit_minor`,
  `credit_minor`. The API and the engine use integers throughout and the frontend parses typed
  amounts to integers; no float is accepted in the engine (`engines/ledger/money.py` raises
  `TypeError` for a float). `£100,000.00` is stored as `10000000`.
- Exchange rates are stored as 4-decimal-place **text** (`journal_lines.exchange_rate`, for example
  `1.0000`), meaning functional units per 1 transaction unit, and handled as `Decimal`. A
  functional-currency line in a functional-currency entity must carry `1.0000`.
- Conversion is `functional_minor = ROUND_HALF_UP(transaction_minor x rate)` on the absolute value
  with the sign re-applied (`convert_half_up`). On Day 2 every API-created line is in the company's
  functional currency at rate `1.0000`, so there is no conversion and no rounding in practice. The
  engine validates foreign-currency lines generically so later days can post through it; foreign
  currency through the API arrives with exchange rates on Day 5.
- SQLite `INTEGER` is a 64-bit signed integer. The API caps a line at 10^13 minor units and a journal
  at 200 lines, so a journal total cannot approach the limit.
- Amount columns have `>= 0` CHECKs; the sign of a line is carried by `side` (`Dr` or `Cr`), never by
  a negative amount. A ledger entry has exactly one of `debit_minor` and `credit_minor` greater than
  zero.

The database does not check that `functional_amount_minor` equals the converted transaction
amount, that `exchange_rate` is well formed, or that the totals equal the sum of the lines. The
engine's `validate_journal()` does (section 3.4).

### 2.2 Foreign keys on every connection

SQLite ignores foreign keys unless `PRAGMA foreign_keys=ON` is set on each connection. The only
engine factory, `create_db_engine` in `backend/app/database/session.py`, registers a `connect` event
that sets it, and Alembic's `env.py` and the seed use that same factory. No FK declares
`ON DELETE` or `ON UPDATE`, so SQLite's default `NO ACTION` applies: a referenced row cannot be
deleted while children exist. Tests assert the pragma is on for new connections.

### 2.3 WAL journal mode

`PRAGMA journal_mode=WAL` is set on every connection to a file database (not for `:memory:`). WAL lets
readers continue while one writer commits, which suits an API serving reads while a login writes a
session row. Consequence: a running database has `-wal` and `-shm` sidecar files next to the main
file (see section 7).

### 2.4 Naming convention

`NAMING_CONVENTION` in `backend/app/database/base.py` gives every constraint and index a
deterministic name: `pk_<table>`, `uq_<table>_<columns>`, `ck_<table>_<name>`,
`fk_<table>_<column>_<referred_table>`, `ix_<table>_<columns>`. Reason: SQLite batch migrations
(`render_as_batch=True`) recreate tables and need named constraints to drop or alter them later, and
named constraints produce readable integrity errors. A test confirms the migration matches the models
(and `alembic check` reports no drift, `test_gl_migration.py::test_alembic_check_reports_no_drift`).

### 2.5 Partial unique indexes

`user_roles` has `UNIQUE (user_id, role_id, company_id)`. In SQL a NULL is never equal to another
NULL, so that constraint does not stop two identical group-scope rows (`company_id` NULL). A partial
unique index, `uq_user_roles_user_id_role_id_group_scope` on `(user_id, role_id) WHERE company_id IS
NULL`, closes the gap. A group-scope and a company-scope assignment of the same role may coexist
(tested).

Day 2 uses the same technique for reversals: `uq_journal_headers_reverses_journal_id_live` is a
unique index on `journal_headers (reverses_journal_id) WHERE status <> 'rejected'`. A journal can
have only one reversal that is not rejected (a reversal is committed already
`pending_approval`; it exists as a draft only inside the creating transaction). Several rows with `reverses_journal_id` NULL are unaffected.
If a reversal is rejected, a new one may be created. Tested in
`test_gl_migration.py::test_partial_unique_index_on_live_reversals`.

### 2.6 Session token hashing

The browser holds a random token (`secrets.token_urlsafe(32)`) in an HttpOnly cookie. The database
stores only its SHA-256 hex digest in `user_sessions.token_hash` (UNIQUE, 64 characters), so a copy of
the database does not yield usable session cookies. Passwords are stored as
`scrypt$n$r$p$salt$hash` with a per-user random salt (`app/core/security.py`); the demo password is
never stored or committed.

### 2.7 Group facts in `system_settings`, no `subsidiaries` table

`companies` holds exactly the three legal entities. Facts about the group as a whole live as
`system_settings` rows: `group.name`, `group.reporting_currency`, plus `demo.date`, `seed.version`
and `data.classification`. A `subsidiaries` table has no consumer until group consolidation
(reporting days); building it now would create an empty table with guessed columns, which PART 5.2
tells us not to do. The cost is that settings are untyped text; the data-quality report checks that the
required keys exist and that the reporting currency is a real currency.

### 2.8 `audit_logs` scope

`audit_logs` is written by authentication (Day 1: `auth.login.succeeded`, `auth.login.failed`,
`auth.logout`) and, from Day 2, by the journal workflow: `journal.created`, `journal.updated`,
`journal.submitted`, `journal.rejected`, `journal.approved`, `journal.posted`,
`journal.reversal_created`, with `entity_type` `journal`, `entity_id` the journal id as text,
`company_id` the journal's company and `detail_json` holding the journal number, totals and, where
relevant, the rejection reasons (exact detail in `API_SPECIFICATION.md`). The audit row is written in
the same transaction as the change it records, so a rolled-back change leaves no audit row and a
recorded rejection keeps its row. Be aware of what is not true yet:

- The table is not tamper-proof. There are no triggers or permissions that make it append-only, and
  `seed --reset` deletes every row, audit logs and sessions included.
- `actor_user_id` is NULL for an unknown-username failure; `company_id` is the actor's home company
  for authentication events and the journal's company for journal events.
- A rejection by validation records the user who submitted or approved when it was found as the
  actor, although `journal_headers.rejected_by_user_id` stays NULL (the system rejected it).
- Reads are not audited. Account and role changes cannot be made through the API, so there is
  nothing else to log yet.

### 2.9 Timestamps and dates

Timestamps are naive UTC `DATETIME` values written by the application (`utc_now()` in
`database/base.py`); SQLite stores no zone. There are no database-side defaults for timestamps. Dates
(`start_date`, `end_date`, `valid_from`, `valid_to`, `gl_date`) are `DATE`. The seed writes the fixed
`SEED_TIMESTAMP` (2025-01-01 00:00) into `created_at`/`updated_at` so two seed runs are identical.

### 2.10 Chart of accounts, projects and currencies on Day 2

- The chart is group-wide: one `chart_of_accounts` table, no company column, used by all three
  entities. The 33 accounts, their names, types and normal sides are the bar's `CONVENTIONS.md`
  section 8, loaded by `backend/app/demo_data/gl_reference.py`. It is read-only through the API;
  there is no account maintenance screen (known limitation).
- `account_type` is one of `asset`, `liability`, `equity`, `income`, `cost_of_sales`, `expense`,
  `finance`; `normal_side` is `Dr`, `Cr` or `either` (7100 and 7200); `is_contra` is true only for
  1510; `control_type` is `customer` for 1100 and `supplier` for 2100.
- `projects` holds the 12 projects of the plan. CBE (Cross-Border Energy) is booked in MCUK with a
  NULL `currency_code` (multi-currency).
- Counterparty on a journal line is a type plus a free-text code (`counterparty_type`,
  `counterparty_code`) because suppliers and customers do not exist as tables until Day 3. Day 2
  checks that a control account line carries a counterparty of the right type, not that the code
  refers to a real supplier or customer.
- Manual journals are in the company's functional currency only: the API refuses another currency
  with 422 `foreign_currency_not_supported`. `journal_lines` and `ledger_entries` nevertheless carry
  transaction currency, rate and functional amount so the schema does not change when foreign
  currency arrives.

### 2.11 Journal numbering

`journal_headers.journal_number` is `MJ-{entity}-{YYYY}-{MM}-{NNNN}`: entity prefix `UK` (MCUK), `EU`
(MIEG) or `ME` (MPME) from a constant in the engine, year and month from the GL date, and a gapless
four-digit sequence per company and calendar month held in `journal_sequences` (primary key
company, series, year, month). A number is assigned the first time a journal is submitted (or, for a
reversal, when it is created). Drafts have a NULL number and are shown as `Draft D-{id}`. Rejected
journals keep the number they were given, so a rejected journal still occupies its place in the
sequence (the bar's rejected journal is `MJ-UK-2026-11-0002`). The engine increments the counter
with an `UPDATE` before reading it, which takes SQLite's write lock so two concurrent submitters
cannot be given the same number. The UNIQUE constraint on `journal_number` is the backstop. The one
unnumbered path is a reversal that fails validation: it saves nothing, so it consumes no number.

### 2.12 Immutability by trigger

Posted accounting records cannot be changed even by code that bypasses the engine. Seven SQLite
triggers (data dictionary, "Day 2 triggers") refuse: any UPDATE or DELETE of a `ledger_entries` row;
INSERT, UPDATE or DELETE of a `journal_lines` row whose parent journal is not `draft`; any UPDATE of
a `journal_headers` row whose status is `posted` or `rejected`; and DELETE of a header that is not a
draft. Consequences: a draft is freely editable and deletable; once submitted its lines are frozen;
a rejected journal is a permanent record; a posted journal is permanent and is corrected only by a
reversal journal. The triggers are created by raw SQL in the migration (they are not expressible in
the ORM models) and removed by `downgrade`. Tested in `backend/tests/test_gl_triggers.py`.

### 2.13 Balances are computed, not stored

The trial balance and the account ledger are queries over `ledger_entries` filtered by company and
GL date (`backend/app/engines/ledger/queries.py`). Nothing stores a running or closing balance, so
no stored balance can disagree with the entries. A row's net balance goes in the debit column if
debits exceed credits, else in the credit column. Day 2 has no year-end roll-forward of income and
expense to retained earnings (Day 9), so the trial balance is cumulative from the first entry to the
`as_at` date.

## 3. Where each integrity rule is enforced

PART 5.3's financial-integrity rules (balanced journals, closed-period protection, reversals) first
have something to attach to on Day 2. The rules are grouped by how strongly they are enforced.
Section 3.1 and the Day 2 database rules in 3.4 are enforced by the database itself.

### 3.1 Enforced by the database (migration constraints), Day 1 tables

| Rule | Mechanism |
|---|---|
| Every foreign key value points at an existing parent row | FK constraints plus `foreign_keys=ON` |
| Codes and names unique: company code and legal name; department code and name; cost-centre code; role code and name; permission code; user username and email; session `token_hash` | UNIQUE |
| One role assignment per (user, role, company), including the group-scope case | UNIQUE + partial unique index (2.5) |
| One period per (company, fiscal year, period number) | UNIQUE |
| Currency code has length 3 and equals its upper-case form (letters-only is checked by the data-quality report); `minor_units` is 0 to 4 | CHECK |
| `fiscal_year_start_month` is 1 to 12 | CHECK |
| A department is not its own parent | CHECK `parent_department_id <> id` |
| `period_number` is 1 to 12; `end_date >= start_date`; `status` is `future`, `open` or `closed` | CHECK |
| `valid_to >= valid_from` on role assignments | CHECK |
| NOT NULL on all required columns | column definitions |

Not enforced by the database even though they look like they could be: booleans have no CHECK
(SQLite stores them as integers); `closed_at` is not tied to `status`; period dates are not tied to
`period_number`; periods of one company are not forced to be contiguous or non-overlapping; role
assignment validity windows are not checked for overlap.

### 3.2 Enforced in application services (runtime)

| Rule | Where |
|---|---|
| A group-scope assignment (`user_roles.company_id` NULL) counts only if `roles.allows_group_scope` is true; otherwise it is ignored when access is computed | `permissions/access.py` (`effective_assignment`). The database would accept the bad row (see 3.3). |
| Only currently valid assignments count (`valid_from <= today <= valid_to`, judged on the real UTC date, not the demo date) | `permissions/access.py` (`valid_on`) |
| Company isolation: a user sees only companies where they hold an assignment, or all companies with a group-scope assignment; others return 404 | `permissions/access.py`, `services/organisation.py` |
| Day 2 write and read permissions are judged per company: the permission must be held through a role assigned in that company, or through a group-scope role | `permissions/access.py` (`permissions_for`, `has_permission`), `services/gl.py` (`require_company_permission`) |
| A session is live only if not revoked, not expired and its user is active | `services/auth.py` (`resolve_session`) |
| Login failures are audited without storing the password | `services/auth.py` |
| The current period of a company is the open period containing the demo date | `services/organisation.py` |

### 3.3 Checked only by the seed's data-quality report (no database or service guard)

These rules hold for the seeded data because `app/demo_data/validation.py` fails the seed and rolls it
back otherwise. Nothing stops a later direct database edit from breaking them, and no API can
create such data.

| Rule | Check |
|---|---|
| Group-scope assignments exist only for roles with `allows_group_scope` | Role scope |
| Every user has a role assignment; every role has a permission; every company has cost centres and periods | Missing references |
| Department tree has no cycles and exactly one root, EXE (the DB only forbids self-parent) | Department hierarchy |
| Each company has periods 1 to 12 in each of FY2025/26 to FY2027/28 (1 October to 30 September), contiguous, one calendar month each, period 1 starting in the company's `fiscal_year_start_month`, status per the demo-date rule, `closed_at` set exactly when `closed`, and an open period contains the demo date | Financial period consistency |
| Cost-centre owner belongs to the cost centre's company and does not hold AUDITOR or EMPLOYEE | Cost-centre owner rules |
| Functional currencies exist; currency codes and precision are valid (also partly in the DB) | Invalid currencies |
| Every FK resolves, checked by explicit query rather than the pragma | Entity relationships |
| Every user has an existing home company and department; every cost centre belongs to an existing company | Transaction ownership |
| Row counts equal the plan (3 companies, 4 currencies, 15 departments, 39 cost centres, 13 roles, 13 permissions, 107 role permissions, 37 users, 37 role assignments, 108 periods, 33 accounts, 12 projects, and 0 journal headers, lines, ledger entries and sequences) | Record counts against plan |
| The chart equals the 33 accounts defined in `gl_reference.py` (the bar's section 8 table itself is parsed at test time by `test_gl_chart.py`); the 12 projects match the plan; the Day 2 permission grants are exactly as planned; each user holds one role; the general ledger starts empty | Chart of accounts, Projects, Permission grants, One role per user, General ledger starts empty |
| Required settings exist, `seed.version` is current (`day02.1`), e-mail domain is `marrenby-construction.example`, registration numbers start `SYN-` | System settings and synthetic labelling |

Five further checks (Journal balancing, Payment allocation, Scenario completeness, Bank transaction
integrity, Project allocation integrity) are reported as NOT APPLICABLE with the reason, never as PASS,
because the data they would check does not exist at seed time. Journal balancing is not applicable
because the seed creates no journals: the ledger starts empty, as the bar requires. Journals exist
only once someone creates them through the app, and their balance is enforced by the engine (3.4).

Financial-period statuses are not restated here: the status rule is defined in
`DEMO_DATA_SPECIFICATION.md` and implemented in `backend/app/demo_data/periods.py`. Any change to the
financial-year convention is made there (and in the plan), not in this document.

### 3.4 Financial-integrity rules (Day 2)

The rules that make the ledger trustworthy, and for each the layer that enforces it. "Database"
means a constraint or trigger that applies to every writer; "engine" means
`backend/app/engines/ledger/` (and `validate_journal()`), which every journal write goes through;
"API" means `backend/app/api/gl.py` and `services/gl.py`.

| Rule | Database | Engine | API |
|---|---|---|---|
| Amounts are integer minor units, never negative | `INTEGER` columns; CHECK `>= 0` on header totals, line amounts and ledger amounts | Integers only; floats refused (`money.py`) | `amount_minor` is a strict integer, 1 to 10^13 |
| Each line is one side with a positive amount | CHECK `side IN ('Dr','Cr')`; ledger CHECK exactly one of debit and credit above zero | `zero_amount` reason for a zero functional amount | `amount_minor >= 1` |
| Rate is 4 dp text; functional = HALF_UP(transaction x rate) | Text column only; no format check | `convert_half_up`; `conversion_mismatch` reason; functional-currency line must carry `1.0000` | Rate is not an input; the API writes `1.0000` |
| Journal balances: functional debits equal credits | Not enforced | `unbalanced` reason with both totals and the difference in minor units; `imbalance_minor` returned | 422 `journal_rejected` |
| At least two lines, at least one debit and one credit | Not enforced | `too_few_lines`, `missing_debit_or_credit` | 422 `journal_rejected` |
| Per-currency balance (foreign currency) | Not enforced | `currency_unbalanced` (raised only for a journal wholly in one foreign currency; for a functional-currency journal it would repeat `unbalanced`) | Not reachable on Day 2 (functional currency only) |
| Accounts exist and are active; control accounts (1100, 2100) carry a counterparty of the matching type | FK to `chart_of_accounts` only | `account_inactive`, `counterparty_required`, `counterparty_type_mismatch` | 422 `unknown_account` for an unknown code at draft; `journal_rejected` for the rest |
| Project and cost centre belong to the journal's company | FK only; not company-aware | `dimension_wrong_company` | 422 `dimension_wrong_company` at draft |
| Period rule: GL date in an open financial period of the company, checked at submit, approve and post and when a reversal is created | `period_id` FK only | `period_not_found`, `period_closed`, `period_future`; `post` returns `period_not_open` | 422 `journal_rejected`, 409 `period_not_open` |
| Approver differs from preparer | CHECK `approved_by_user_id <> prepared_by_user_id` (a NULL approver passes the CHECK) | `segregation_of_duties` on approve and on reject | 403 `segregation_of_duties`; `allowed_actions` omits approve and reject for the preparer |
| Only the preparer can edit or submit a draft | Not enforced | `forbidden` (403) | 403 `forbidden` |
| Statuses move only draft to pending_approval to approved to posted, or to rejected | CHECK on the set of status values only. A `posted` or `rejected` header cannot change at all (trigger); other transitions are not guarded by the database | `invalid_status` (409) for an action in the wrong status | 409 `invalid_status` |
| Posting is atomic and creates one ledger entry per line | `journal_line_id` UNIQUE (a line posts once) | `post` writes all entries and the status change in one session; one transaction | Commit only on success |
| Posted journals, their lines and ledger entries are immutable | Triggers (2.12) | No update path exists | No update or delete endpoint exists |
| Correct a posted journal only by reversal; one live reversal per journal; a reversal cannot be reversed | Partial UNIQUE index on `reverses_journal_id` for non-rejected rows | Sides swapped, same amounts and dimensions, `reverses_journal_id` set; `already_reversed`, `cannot_reverse_reversal` | 409 for both; the reversal itself goes through approval and posting |
| Drafts, pending and rejected journals never reach the ledger or the trial balance | `ledger_entries` is written only at posting | Queries read `ledger_entries` only | Read-only endpoints |

Known gaps in the database layer, all unreachable through the application paths and logged in
`docs/stage-reports/day-02-backlog.md` (B2-P1-2, B2-P1-3, B2-P1-4):

- The approver CHECK passes when `approved_by_user_id` is NULL, and no CHECK ties status
  `approved` or `posted` to a non-NULL approver.
- Headers in `pending_approval` and `approved` can be edited by raw SQL (date, totals, period) before
  posting, and `ledger_entries` INSERT is not restricted by a trigger.
- Nothing in the database checks that header totals equal the sum of the lines, or that a posted
  journal balances. Balance is established by the engine before approval and again at approval; the
  ledger entries are then copied from the lines unchanged.
- `parse_rate` rounds a rate with more than four decimal places instead of refusing it (latent: Day 2
  writes only `1.0000`).

## 4. Migration procedure

Two revisions exist, in a linear chain:

| Revision | Down revision | Creates |
|---|---|---|
| `0001_day1_foundation` | none | the 13 Day 1 tables; `downgrade` drops them in reverse dependency order |
| `0002_day2_general_ledger` | `0001_day1_foundation` | `chart_of_accounts`, `journal_sequences`, `projects`, `journal_headers`, `journal_lines`, `ledger_entries`, their indexes and the 7 triggers; `downgrade` drops the triggers, then the tables in reverse order |

Alembic config: `backend/alembic.ini`; scripts in `backend/migrations/`; `render_as_batch=True`. The
database URL is `NSIMBE_DATABASE_URL`, default `data/db/nsimbe.sqlite3` under the repo root (the
folder is created on first connection). Revision 0002 adds no column to a Day 1 table, so a Day 1
database that holds data upgrades in place; a test upgrades a populated Day 1 database
(`test_gl_migration.py::test_upgrade_from_a_day1_database_that_holds_data`) and upgrade, downgrade,
upgrade is tested too.

From the repo root, in PowerShell:

```powershell
cd backend
.venv\Scripts\alembic upgrade head      # create or upgrade the schema
.venv\Scripts\alembic current           # shows 0002_day2_general_ledger (head)
.venv\Scripts\alembic downgrade -1      # undo Day 2 only: drops the GL tables and triggers
.venv\Scripts\alembic downgrade base    # drops every table (destroys the data)
```

To use a different database for one session, set the URL first (PowerShell):

```powershell
$env:NSIMBE_DATABASE_URL = "sqlite:///C:/path/to/other.sqlite3"
```

New schema changes are added as new revisions; an applied revision is not edited after it has been
applied to a database someone cares about. Tests migrate a fresh temp-file database with
`alembic upgrade head` and never touch `data/db/`.

## 5. Seed: dependency order and reset

The seed (`backend/app/demo_data/seed.py`, seed version `day02.1`) inserts in a fixed order so that
parents precede children and row ids are the same on every run:

1. `currencies`
2. `companies` (needs `currencies`)
3. `departments` (parents before children)
4. `roles`, `permissions`, then `role_permissions` (Day 1 access catalogue)
5. Day 2 permissions and their `role_permissions` (`gl_access.py`; needs the roles)
6. `chart_of_accounts` (33 accounts)
7. `projects` (12; needs `companies`)
8. `users` and their `user_roles` (needs `companies`, `departments`, `roles`)
9. `cost_centres` (needs `companies`, `departments`; `owner_user_id` needs `users`)
10. `financial_periods` (needs `companies`)
11. `system_settings`

`user_sessions` and `audit_logs` are never seeded; the API writes them. `journal_sequences`,
`journal_headers`, `journal_lines` and `ledger_entries` are never seeded either: the general ledger
starts empty and journals are created through the app. The generic FK-derived order is in
`docs/database/erd.md`.

Commands (PowerShell, from `backend/`; the password variable is required and must be at least 12
characters; the full behaviour and exit codes are in `DEMO_DATA_SPECIFICATION.md`):

```powershell
cd backend
$env:NSIMBE_DEMO_PASSWORD = "<choose-a-local-demo-password>"
.venv\Scripts\alembic upgrade head
.venv\Scripts\python -m app.demo_data.seed            # first load; refuses if data exists
.venv\Scripts\python -m app.demo_data.seed --reset    # delete every row, then reload
```

Reset procedure: `--reset` deletes all rows from every table (children before parents, including
`user_sessions`, `audit_logs` and any journals and ledger entries that were posted) and reloads, in one
transaction. The Day 2 triggers would refuse to delete posted journals and ledger entries, so
inside that same transaction the reset reads the trigger definitions from `sqlite_master`, drops
them, deletes the rows, and recreates them from the saved definitions. If anything fails, including
a failing data-quality check, the transaction rolls back: the previous data remains and the triggers
are restored, never left disabled. After a reset every active session is gone, so signed-in browsers
must log in again, and the ledger is empty again. To rebuild from nothing instead, delete the
database file (with its `-wal` and `-shm` files) while the API is stopped and run
`alembic upgrade head` again.

## 6. Validation scripts (data-quality report)

`backend/app/demo_data/validation.py` provides `run_data_quality(session)`. It is not a separate
command: the seed runs it after every load, prints the result, writes `data/db/seed-report.md` (beside
the database; `data/db/` is gitignored) and commits only if no check is FAIL. The checks and what each
covers are listed in `DEMO_DATA_SPECIFICATION.md` and summarised in section 3.3. There is no
command to run the report against a database without re-seeding it; it is exercised by
`backend/tests/test_data_quality.py` (each check is shown to FAIL on deliberately corrupted data) and
`backend/tests/test_seed.py`. The Day 2 integrity rules are exercised by `backend/tests/test_gl_*.py`
(migration, constraints, triggers, engine, bar) and `test_api_gl*.py`.

## 7. Backup and restore: not built

There is no backup procedure, no restore procedure, no `backup_history` table and no tested
recovery. Nothing in the project claims that the database is recoverable, and none should until a
backup has been restored successfully and the result verified (MASTER_BUILD_PROMPT PART 8.3). It is
listed as a known limitation. This now matters more than on Day 1, because the database can hold
posted journals that the seed cannot recreate. A practical caution for whoever builds it: because the
database runs in WAL mode, the main `.sqlite3` file alone is not a complete copy while the API is
running (committed data may still be in the `-wal` file), so a naive file copy is not a safe backup.

The only recovery path is regenerating synthetic data: `alembic upgrade head`, then `seed --reset`.
That recreates the seed data and discards everything else, including sessions, audit log rows and
every journal.

## 8. How the data dictionary was checked against the database

`docs/database/data-dictionary.md` is not hand-copied from the models. For Day 2 (P6):

1. A temporary SQLite file outside the repository was migrated with
   `NSIMBE_DATABASE_URL=sqlite:///<temp>.sqlite3 backend\.venv\Scripts\alembic upgrade head`
   (never the development database), giving `alembic_version` `0002_day2_general_ledger`.
2. The Type, Null and Default cells of every column were generated from `PRAGMA table_info`, the
   foreign keys from `PRAGMA foreign_key_list`, the indexes from `PRAGMA index_list` and
   `PRAGMA index_info`, and the CHECK and constraint names and expressions from the table DDL in
   `sqlite_master`; the trigger names and messages from `sqlite_master` and the migration.
3. A second script parsed the finished markdown and compared it with the database: for all 20
   tables (19 application tables and `alembic_version`) column names, order, type, nullability,
   default and primary-key flag; every foreign key (name, referenced table and column, and count);
   every named index and constraint; every CHECK expression; and all 7 trigger names. Result: 0
   differences over 169 columns.
