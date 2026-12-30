# Database design (Day 1, Day 2, Day 3, Day 4, Day 5, Day 6, Day 7, Day 8 and Day 9)

Scope: the SQLite schema created by Alembic revisions `0001_day1_foundation`,
`0002_day2_general_ledger`, `0003_day3_ap_ar_contractors`, `0004_day4_banking_reconciliation`,
`0005_day5_fx_treasury`, `0006_day6_project_finance`, `0007_day7_workforce_finance` and `0008_day8_reporting_fpa`, as it exists after Day 8 (98 tables including `alembic_version`, 315 triggers). Sections 1 to 8
are the Day 1 and Day 2 design, updated where later days change them; section 9 is the Day 3 design, section 10 the
Day 4 design, section 11 the Day 5 design, section 12 the Day 6 design, section 13 the Day 7 design and section 14 the Day 8 design. This is a design document: it explains the
structure, the decisions behind it and where each rule is enforced. Column-by-column detail is not
repeated here; see:

- [`docs/database/data-dictionary.md`](docs/database/data-dictionary.md): every column, type, key,
  constraint, index and trigger.
- [`docs/database/erd.md`](docs/database/erd.md): the entity relationship diagram and the
  FK-derived load order.
- [`DEMO_DATA_SPECIFICATION.md`](DEMO_DATA_SPECIFICATION.md): what the seed loads, the demo date,
  the financial-period status rule and the data-quality checks.
- [`API_SPECIFICATION.md`](API_SPECIFICATION.md): how the API reads and writes these tables.

The code is the source of truth: `backend/migrations/versions/0001_day1_foundation.py`,
`0002_day2_general_ledger.py`, `0003_day3_ap_ar_contractors.py`, `0004_day4_banking_reconciliation.py`, `0005_day5_fx_treasury.py`, `0006_day6_project_finance.py`, `0007_day7_workforce_finance.py` and `0008_day8_reporting_fpa.py` (schema and triggers), `backend/app/models/` (ORM),
`backend/app/database/` (engine, naming convention), `backend/app/engines/ledger/` (the accounting
engine that writes the Day 2 tables), `backend/app/engines/{ap,ar,contractors}/` and `fx_rates.py`, `numbering.py` (the Day 3 engines), `backend/app/engines/banking/` (the Day 4 engines), `backend/app/engines/fx/` and `backend/app/engines/treasury/` (the Day 5 engines), `backend/app/engines/projects/` (Day 6), `backend/app/engines/payroll/`, `backend/app/engines/expenses/`, `backend/app/engines/ap/requisitions.py` and `backend/app/engines/contractors/cost_flow.py` (the Day 7 engines), `backend/app/demo_data/` (seed and validation).

All data in the database is synthetic. `system_settings` holds `data.classification = synthetic`.

**Day 7 (P8)** repeated the method for all 86 tables:

1. A temporary SQLite file outside the repository was migrated with Alembic (`upgrade head`, never the development database), giving `alembic_version` `0007_day7_workforce_finance`, and a second one to `0006_day6_project_finance`; a third was seeded (`python -m app.demo_data.seed --reset` with `NSIMBE_DATABASE_URL` pointing at the temporary file) to read the seed counts quoted in 13.10.
2. A generator script read `PRAGMA table_info`, the table DDL and `sqlite_master` (constraints, CHECK expressions, UNIQUE and FK constraints, the 136 named indexes with partial-index WHERE clauses, and the 268 triggers with table, event and `RAISE(ABORT, ...)` messages) and wrote the 17 Day 7 table sections, the Day 7 trigger table and the four ERD diagrams (from the foreign-key list: 68 new foreign keys, each drawn once, asserted equal to the database). Only the meanings (purposes, column descriptions, "fires when" and "what it prevents") are hand-written. The changed tables (`journal_headers`, `journal_lines`, `ledger_entries`, `purchase_orders`) were edited by hand and are covered by the comparison.
3. A separate comparison script parsed the finished markdown and compared it with the database for **every** table, the Day 1 to Day 6 sections included (the same checks as for Day 6). Run against the Day 6 dictionary and the 0006 database it reports 0 differences over 69 tables, 899 columns, 273 foreign keys, 326 CHECKs, 75 UNIQUEs, 107 indexes and 182 triggers (the script reads the older sections correctly). It was checked to detect errors by deliberately corrupting a copy of the Day 7 dictionary (a changed type, a flipped nullability, a changed CHECK, a deleted foreign key, a changed trigger message, a removed trigger row, a deleted index and a changed default: 8 of 8 found). Result on the finished file: 0 differences over 86 tables, 1,113 columns, 341 foreign keys, 422 CHECK constraints, 92 UNIQUE constraints, 136 indexes and 268 triggers. The comparison found one error in a first draft (the unique index on `purchase_orders.requisition_id` was described as partial; it is a plain unique index) which was corrected before the final run.
4. As before, the scripts are scratch files, not part of the repository, and no test in the repository compares the dictionary with the database. Statements about when a trigger fires and what it prevents, and every column description, are hand-written and are not machine-checked.

## 1. Domain map

Day 1 builds 13 tables, Day 2 adds 6 and Day 3 adds 21 (plus Alembic's own `alembic_version`): 40 application
tables in all (the three Day 2 ledger tables are also rebuilt by Day 3, see section 9). Day 4 adds 12 (section 10), Day 5 adds 6 (section 11) and Day 6 adds 10 (section 12) and Day 7 adds 17 (section 13) and Day 8 adds 12 (section 14): 97 application tables after Day 8. PART 5.2 says to implement domains progressively rather than create unused empty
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
| Projects and contracts (slice) | `projects` | The 12 projects, so lines carry a real project dimension. Day 6 adds the project master columns (dates, client, project manager, description) and the project-finance tables that refer to it (section 12). |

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

Not built on Day 1 or Day 2 (each arrives with the day that has a consumer for it). Day 3 has since built
`exchange_rates` and the AP, procurement, AR and contractor slices (section 9; what Day 3 left out is listed in 9.10), and
Day 4 has built the Banking and reconciliation domain (section 10; what Day 4 left out is listed in 10.11) and Day 5 the FX and treasury tables, the minimal contract register and intercompany records (section 11; what Day 5 left out is listed in 11.13), and Day 6 the project-finance tables (budgets, take-on, variations, forecasts, work in progress and retention releases, section 12; what Day 6 left out is listed in 12.12).

- In the Company and organisation domain: `subsidiaries` (see decision 2.7). `exchange_rates` was built on Day 3
  (synthetic bar rates only on Day 3; Day 5 adds demo rates, manual rates and insert-only triggers, section 11.4).
- Whole domains: none remain unbuilt by name: Reporting and FP&A was built on Day 8, section 14, apart from the tables listed in 14.12 (`financial_kpis`, `reporting_snapshots`, `export_jobs`). (People and relationships beyond the Day 3 `contractors`, and Payroll and expenses, were built on Day 7, section 13, apart from the tables listed in 13.12.)
  (FX and treasury was built on Day 5, section 11; the Projects and contracts domain was built on Day 6, section 12, apart from the tables listed in 12.12.)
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
  `counterparty_code`) because suppliers and customers did not exist as tables on Day 2. Day 2
  checked that a control account line carries a counterparty of the right type, not that the code
  refers to a real supplier or customer. From Day 3 the engine also requires the code to exist in
  `suppliers`, `customers` or `contractors` of the journal's company (no foreign key: the column stays a
  type plus a code, see 9.4).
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
reversal journal (a sub-ledger journal is corrected through its document). Day 3 adds four more triggers on the same tables, so a
pending or approved journal can change only its workflow columns and a ledger entry can only be a copy of a line of an approved
journal (9.5). The triggers are created by raw SQL in the migration (they are not expressible in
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

Known gaps in the database layer on Day 2, all unreachable through the application paths and logged in
`docs/stage-reports/day-02-backlog.md` (B2-P1-2, B2-P1-3, B2-P1-4). **Day 3 closed the first two** (migration 0003:
CHECKs `ck_journal_headers_approved_has_distinct_approver` and `ck_journal_headers_posted_has_poster`, and the four
ledger-hardening triggers, see 9.5) **and `parse_rate` now refuses more than four decimal places** (B2-P1-4). Still
open: nothing in the database checks that header totals equal the sum of the lines, or that a posted journal
balances. The list as it stood on Day 2:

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

Four revisions exist, in a linear chain:

| Revision | Down revision | Creates |
|---|---|---|
| `0001_day1_foundation` | none | the 13 Day 1 tables; `downgrade` drops them in reverse dependency order |
| `0002_day2_general_ledger` | `0001_day1_foundation` | `chart_of_accounts`, `journal_sequences`, `projects`, `journal_headers`, `journal_lines`, `ledger_entries`, their indexes and the 7 triggers; `downgrade` drops the triggers, then the tables in reverse order |
| `0003_day3_ap_ar_contractors` | `0002_day2_general_ledger` | rebuilds `journal_headers`, `journal_lines`, `ledger_entries` (new CHECKs, `source_reference`), 4 ledger-hardening triggers, 21 new tables, their indexes and 74 document-integrity triggers; behaviour of `upgrade` and `downgrade` in 9.9 |
| `0004_day4_banking_reconciliation` | `0003_day3_ap_ar_contractors` | rebuilds `journal_headers` (four new sources, one partial unique index), adds `bank_ref` to `journal_lines` and `ledger_entries`, recreates the 11 ledger triggers (`trg_ledger_entries_match_line` also ties `bank_ref`), creates 12 banking tables, 17 indexes and 18 triggers; `downgrade` refuses if any Day 4 row or `bank_ref` exists (10.9) |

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
.venv\Scripts\alembic current           # shows 0004_day4_banking_reconciliation (head)
.venv\Scripts\alembic downgrade -1      # undo Day 4 only: refuses if any Day 4 row exists (10.9)
.venv\Scripts\alembic downgrade 0001_day1_foundation   # undo Days 2 to 4 (each step refuses if it holds data): drops the GL tables and triggers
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

The seed (`backend/app/demo_data/seed.py`, seed version `day03.1`) inserts in a fixed order so that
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

Day 3 inserts (`seed.py` `insert_all`), after the periods and before the settings: the Day 3 permissions and grants
(`day3_access.py`, after the Day 2 access data), `exchange_rates` (the eight EURGBP rows of the bar), `suppliers` (180),
`customers` (35), `contractors` (120) with one `contractor_assignments` row each. Master data only: the seed creates
no purchase orders, goods receipts, invoices, credit notes, payments, receipts or timesheets, so the ledger stays
empty (the bar's starting points hold). See `DEMO_DATA_SPECIFICATION.md`.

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
transaction. The triggers (11 on the ledger tables and, from Day 3, 74 more on the document tables) would refuse to delete posted
journals, ledger entries, approved documents and goods receipts, so
inside that same transaction the reset reads every trigger definition from `sqlite_master`, drops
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
(migration, constraints, triggers, engine, bar) and `test_api_gl*.py`. The Day 3 checks live in
`backend/app/demo_data/validation_day3.py` (party codes, bar parties, assignments, exchange rates, and the sub-ledger
integrity checks that report NOT APPLICABLE on a seed with no transactions) and are exercised by
`test_data_quality_day3.py` and `test_seed_day3.py`; the checks are listed in `DEMO_DATA_SPECIFICATION.md`.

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

**Day 3 (P9)** repeated the method for all 41 tables:

1. A temporary SQLite file in a scratch folder was migrated with `NSIMBE_DATABASE_URL=sqlite:///<temp>.sqlite3
   backend\.venv\Scripts\python.exe -m alembic upgrade head` (never the development database), giving
   `alembic_version` `0003_day3_ap_ar_contractors`.
2. A generator script read `PRAGMA table_info` for type, nullability, default and primary key; the table DDL in
   `sqlite_master` for constraint names, CHECK expressions, UNIQUE and FK constraints (a parser that splits the DDL
   at top-level commas); `PRAGMA index_info` and `sqlite_master` for the 58 named indexes (partial-index WHERE
   clauses included); and `sqlite_master` for the 85 triggers (table, event and the `RAISE(ABORT, ...)` message). It
   wrote the 21 Day 3 table sections and the two Day 3 trigger tables. Only the meanings (purposes and column
   descriptions) are hand-written. The rebuilt ledger tables' changes were applied to the existing sections by hand.
3. A separate comparison script parsed the finished markdown and compared it with the database. It was checked to
   detect errors by deliberately corrupting a copy (a changed type, a changed CHECK, a changed trigger event: 3 of 3
   found). Result on the finished file: 0 differences over 41 tables, 480 columns, 134 foreign keys, 142 CHECK constraints, 49 UNIQUE constraints, 41 primary keys, 58 indexes and 85 triggers (the Day 1 and Day 2 sections included).
4. The scripts are scratch files, not part of the repository. To repeat the check, regenerate a temporary database and
   compare the Type, Null, Default, PK, FK, UNIQUE, CHECK, index and trigger cells by hand or with a script of your own.

**Day 4 (P7)** repeated the method for all 53 tables:

1. A temporary SQLite file in a scratch folder was migrated with `NSIMBE_DATABASE_URL=sqlite:///<temp>.sqlite3
   backend\.venv\Scripts\python.exe -m alembic upgrade head` (never the development database), giving
   `alembic_version` `0004_day4_banking_reconciliation`.
2. A generator script read `PRAGMA table_info` for type, nullability, default and primary key, the table DDL in
   `sqlite_master` for constraint names, CHECK expressions, UNIQUE and FK constraints, `sqlite_master` for the 76 named
   indexes (partial-index WHERE clauses included) and the 103 triggers (table, event and the `RAISE(ABORT, ...)` message),
   and wrote the 12 Day 4 table sections and the Day 4 trigger table. Only the meanings (purposes and column descriptions)
   are hand-written. The changes to the three ledger tables' existing sections (`source`, the new index, `bank_ref`, the
   changed trigger) were applied by hand.
3. A separate comparison script parsed the finished markdown and compared it with the database for **every** table, the
   Day 1 to Day 3 sections included. It was checked to detect errors by deliberately corrupting a copy (a changed type, a
   changed CHECK, a changed trigger event: 3 of 3 found). Result on the finished file: 0 differences over 53 tables, 663
   columns, 192 foreign keys, 203 CHECK constraints, 60 UNIQUE constraints, 53 primary keys, 76 indexes and 103
   triggers.
4. As on Day 3, the scripts are scratch files, not part of the repository, and no test in the repository compares the
   dictionary with the database (the `test_docs_*` test covers the OpenAPI file only). Statements about when a trigger fires
   and what it prevents, and every column description, are hand-written and are not machine-checked.

**Day 5 (P10)** repeated the method for all 59 tables:

1. A temporary SQLite file outside the repository was migrated with `NSIMBE_DATABASE_URL=sqlite:///<temp>.sqlite3
   backend\.venv\Scripts\python.exe -m alembic upgrade head` (never the development database), giving
   `alembic_version` `0005_day5_fx_treasury`.
2. A generator script read `PRAGMA table_info` for type, nullability, default and primary key, the table DDL in
   `sqlite_master` for constraint names, CHECK expressions, UNIQUE and FK constraints, `sqlite_master` for the 89 named
   indexes (partial-index WHERE clauses included) and the 132 triggers (table, event and the `RAISE(ABORT, ...)` messages),
   and wrote the six Day 5 table sections and the Day 5 trigger table, and the three ERD diagrams from
   `PRAGMA foreign_key_list`. Only the meanings (purposes, column descriptions, "fires when" and "what it prevents") are
   hand-written. The changes to the existing sections of `journal_headers`, `exchange_rates`, `payment_batches` and
   `customer_receipts` were applied by hand.
3. A separate comparison script parsed the finished markdown and compared it with the database for **every** table, the
   Day 1 to Day 4 sections included: column names, order, type, nullability, default and primary-key flag; the primary
   key, every foreign key (name, columns, referenced table and columns), CHECK (name and expression), UNIQUE and index
   (name, columns, uniqueness, partial WHERE clause); each table's trigger list; every trigger's table, event and
   message in the trigger tables; and the Alembic head. It was checked to detect errors by deliberately corrupting a copy (a
   changed type, a changed CHECK, a changed trigger event: 3 of 3 found). Result on the finished file: 0 differences over
   59 tables, 769 columns, 235 foreign keys, 253 CHECK constraints, 71 UNIQUE constraints, 59 primary keys, 89 indexes and
   132 triggers.
4. As before, the scripts are scratch files, not part of the repository, and no test in the repository compares the
   dictionary with the database. Statements about when a trigger fires and what it prevents, and every column description,
   are hand-written and are not machine-checked.

**Day 6 (P8)** repeated the method for all 69 tables:

1. A temporary SQLite file outside the repository was migrated with `NSIMBE_DATABASE_URL=sqlite:///<temp>.sqlite3
   backend\.venv\Scripts\python.exe -m alembic upgrade head` (never the development database), giving
   `alembic_version` `0006_day6_project_finance`.
2. A generator script read `PRAGMA table_info` for type, nullability, default and primary key, the table DDL in
   `sqlite_master` for constraint names, CHECK expressions, UNIQUE and FK constraints (the CHECKs and foreign keys that
   `ALTER TABLE ... ADD COLUMN` writes inline in a column definition included), `sqlite_master` for the 107 named
   indexes (partial-index WHERE clauses included) and the 182 triggers (table, event and the `RAISE(ABORT, ...)` messages),
   and wrote the ten Day 6 table sections, the new columns, constraints and trigger names of the four extended tables, the
   Day 6 trigger table and the two ERD diagrams (from `PRAGMA foreign_key_list`). Only the meanings (purposes, column
   descriptions, "fires when" and "what it prevents") are hand-written.
3. A separate comparison script parsed the finished markdown and compared it with the database for **every** table, the
   Day 1 to Day 5 sections included: column names, order, type, nullability, default and primary-key flag; the primary key,
   every foreign key (name, columns, referenced table and columns), CHECK (name and expression), UNIQUE and index (name,
   columns, uniqueness, partial WHERE clause); each table's trigger list; every trigger's table, event and message in the
   trigger tables; and the Alembic head. Before the Day 6 text was added, the same script run against the Day 5 dictionary
   reported differences only in the Day 6 objects (a check that the script reads the Day 1 to Day 5 sections correctly). It
   was checked to detect errors by deliberately corrupting a copy (a changed type, a changed CHECK, a changed trigger event,
   a changed default and a changed partial-index WHERE clause: 5 of 5 found). Result on the finished file: 0 differences over
   69 tables, 899 columns, 273 foreign keys, 326 CHECK constraints, 75 UNIQUE constraints, 69 primary keys, 107 indexes and
   182 triggers.
4. As before, the scripts are scratch files, not part of the repository, and no test in the repository compares the
   dictionary with the database. Statements about when a trigger fires and what it prevents, and every column description,
   are hand-written and are not machine-checked.

**Day 8 (P8)** repeated the method for all 98 tables:

1. A temporary SQLite file outside the repository was migrated with Alembic (`upgrade head`, never the development database), giving `alembic_version` `0008_day8_reporting_fpa`, and a second copy of it was seeded (`python -m app.demo_data.seed` with `NSIMBE_DEMO_PASSWORD` set, day08.1) to read the seeded row counts and the role grants.
2. A generator script read `PRAGMA table_info`, the table DDL and `sqlite_master` (constraints, CHECK expressions, UNIQUE and FK constraints, the 20 Day 8 named indexes with partial-index WHERE clauses, and the 47 Day 8 triggers with table, event and `RAISE(ABORT, ...)` messages) and wrote the 12 Day 8 table sections, the Day 8 trigger table and the three ERD diagrams (from `PRAGMA foreign_key_list`). Only the meanings (purposes, column descriptions, "fires when" and "what it prevents") are hand-written.
3. A separate comparison script parsed the finished markdown and compared it with the database for **every** table, the Day 1 to Day 7 sections included: column names, order, type, nullability, default and primary-key flag; the primary key, every foreign key (name, columns, referenced table and columns), CHECK (name and expression), UNIQUE and index (name, columns, uniqueness, partial WHERE clause); each table's trigger list; every trigger's table, event and message in the trigger tables; and the Alembic head. Run against the finished file it reports **0 differences over 98 tables, 1,232 columns, 383 foreign keys, 459 CHECK constraints, 100 UNIQUE constraints, 98 primary keys, 156 indexes and 315 triggers**. It was checked to detect errors by deliberately corrupting a copy (a changed type, a changed nullability, a changed default, a changed CHECK, a changed trigger event, a changed trigger message, a changed partial-index WHERE clause, a changed foreign-key target, a renamed column and a changed Day 7 CHECK: 10 of 10 found). A second script compared the ERD with `PRAGMA foreign_key_list`: the 42 Day 8 foreign keys drawn in diagrams 15 to 17 equal the 42 in the database (name, parent, child, column and nullability).
4. As before, the scripts are scratch files, not part of the repository, and no test in the repository compares the dictionary with the database. Statements about when a trigger fires and what it prevents, and every column description, are hand-written and are not machine-checked.

## 9. Day 3: accounts payable, procurement, accounts receivable, contractors, and ledger hardening (revision 0003)

Source: `backend/migrations/versions/0003_day3_ap_ar_contractors.py`, `backend/app/models/{fx,parties,procurement,payables,receivables,contractors,checks}.py`,
`backend/app/engines/{ap,ar,contractors}/`, `fx_rates.py`, `numbering.py`, `engines/ledger/subledger.py`. Column-level detail is in
`docs/database/data-dictionary.md`; the diagrams are in `docs/database/erd.md`; the endpoints are in `API_SPECIFICATION.md`
section 10. All data is synthetic, and so are the exchange rates.

### 9.1 What Day 3 adds

| Domain | Tables | Role |
|---|---|---|
| Reference | `exchange_rates` | Synthetic daily rates, one row per currency pair and date, exact-date lookup. |
| Parties | `suppliers`, `customers`, `contractors`, `contractor_assignments` | Counterparties per company with group-unique codes; assignments tie a contractor to a project, a rate, dates and a named timesheet approver. |
| Procurement | `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines` | Orders, and immutable evidence of delivery against approved orders. |
| Accounts payable | `supplier_invoices`, `supplier_invoice_lines`, `supplier_credit_notes`, `payment_batches`, `supplier_payments`, `payment_batch_lines` | Invoices (standard and self-billed), credit notes, and three-person payment batches with one payment per counterparty. |
| Accounts receivable | `customer_invoices`, `customer_invoice_lines`, `customer_receipts`, `receipt_allocations` | Invoices with retention, receipts, and their allocation to invoices. |
| Contractors | `timesheets`, `timesheet_lines` | Weekly hours submitted, approved and disputed. |
| Ledger (rebuilt) | `journal_headers`, `journal_lines`, `ledger_entries` | New `source_reference`, sub-ledger sources, contractor counterparty type, new CHECKs and triggers. |

21 new tables, 93 foreign keys from them, 78 new triggers (4 on the ledger tables, 74 on the document tables) and the
indexes listed in the dictionary. Counterparty codes on journal lines are still not foreign keys (9.4).

Relationships in outline (diagrams in `erd.md`): every party and document points at `companies`; `suppliers`,
`customers` and `contractors` point at `currencies`; an assignment points at a contractor, a project and a user (the
approver); a timesheet points at an assignment, a recorder and an approver; a purchase order points at a supplier and
has lines; a goods receipt points at an approved order and has lines pointing at order lines; a supplier invoice
points at exactly one of a supplier or a contractor, optionally at an order and a timesheet, and at a journal; a credit
note points at one invoice; a payment batch has payments, a payment has batch lines naming exactly one invoice or one
credit note; a customer invoice, receipt and allocation follow the same pattern; every posting document points at
`journal_headers` through a unique `journal_id`.

### 9.2 Money, quantities and rates (additions to 2.1)

- Money is still integer minor units (`*_minor`). Quantities and hours are integer hundredths (`*_centi`): 200.00 t is
  20000, 160.00 h is 16000. Line value is `HALF_UP(quantity_centi x unit_price_minor / 100)`, and the CHECK
  `amount_matches` on order, supplier invoice and customer invoice lines enforces it in integer arithmetic
  (`(q * p + 50) / 100`) when quantity and price are present. Those lines may also be value-only (quantity and price
  both NULL, a CHECK keeps the pair together).
- Exchange rates are 4 dp text (`rate`, `exchange_rate`, `payment_rate`, `receipt_rate`), enforced by a GLOB CHECK
  (digits, one dot, exactly four decimals, greater than zero). The rate on a document is copied from `exchange_rates`
  at the document date and stored with it, never looked up again. Same-currency documents carry `1.0000`.
- Percentages (`customer_invoices.retention_rate`) are text with up to two decimals between 0 and 20, enforced by a
  GLOB CHECK; retention is `HALF_UP(gross x rate / 100)`, and `amount_due_minor = gross_minor - retention_minor` is a
  CHECK.
- Realised FX is stored signed in functional minor units (`supplier_payments.realised_fx_minor`,
  `customer_receipts.realised_fx_minor`): positive is a gain.
- No float is used anywhere in the money path. SQLite `CAST(... AS REAL)` appears only inside the rate and percentage range CHECKs.

### 9.3 The carrying-amount rule

A document's stored functional carrying amount is the net functional amount its posted journal put on the control
account (1100, 1110 or 2100), a rounding-residue line included: `supplier_invoices.functional_total_minor`,
`supplier_credit_notes.functional_amount_minor`, `customer_invoices.functional_amount_due_minor` and
`functional_retention_minor`. A payment or receipt clears each document at that carrying amount, not at `amount x rate`:
the normal control-account line (document amount, document rate, converted functional amount) plus, when the two
differ, a `Carrying amount adjustment` line on the same account (transaction amount 0, the document's currency and rate,
functional amount the difference). The cleared carrying amounts are stored on `payment_batch_lines.carrying_minor`,
`receipt_allocations.carrying_minor` and rolled up in `supplier_payments.carrying_amount_minor` and
`customer_receipts.carrying_amount_minor`. Realised FX is the carrying amount cleared less the functional amount paid
(liability) or the functional amount received less the carrying amount cleared (asset). Before Day 5 there is no
revaluation, so the carrying amount is the posted amount; Day 5 will use the last revalued amount in the same shape.
Foreign-currency documents are settled in full by one payment or receipt; part-settlement is allowed only for
functional-currency documents (engine rule, not a database rule). Open balances are never stored: open amount is
derived from approved credit notes and released payments or approved receipts.

### 9.4 Counterparties and identifiers

- Party codes `SUP-{CC}-{X}`, `CUS-{CC}-{X}`, `CON-{CC}-{X}` (CC two upper-case letters, X 2 to 12 of A-Z0-9) are enforced
  by a CHECK per table (`code_format`) and are `UNIQUE` on the party table, so a code is unique group-wide across its
  own table, and the three prefixes keep the three kinds apart. A party belongs to one company; names are
  unique within the company for suppliers and customers.
- `journal_lines.counterparty_type` accepts `contractor` as well as `customer` and `supplier` (CHECK on `journal_lines`
  and, new on Day 3, on `ledger_entries`). Account 2100 accepts a supplier or a contractor and 1100 a customer (engine
  rule). From Day 3 the ledger engine refuses a counterparty code that is not in the master data of the journal's
  company with that type (422 `unknown_counterparty`), for manual and sub-ledger journals alike. This is not a foreign
  key, because the same two columns carry three party kinds.
- `supplier_invoices`, `supplier_credit_notes` and `supplier_payments` carry either `supplier_id` or `contractor_id`
  (CHECK `exactly_one_party`) and a copy `counterparty_code`. Triggers (`trg_*_party_insert`, `trg_*_party_update`)
  keep the copy equal to the party row and the party in the document's company; the copy is the journal counterparty
  and the key of the duplicate check.
- Organisation-issued document numbers are unique per table (`po_number`, `grn_number`, `batch_number`,
  `payment_number`, `invoice_number`, `receipt_number`, `assignment_number`, `timesheet_number`) and have fixed formats
  (`PO-UK-YYYY-NNNN` and so on, in `API_SPECIFICATION.md` 10.1); the format and year are enforced by the engine
  (`engines/numbering.py`), the uniqueness by the database. The next number is 1 + the highest used in the series, read
  from the table, so there is no counter table (unlike `journal_sequences`). A self-billed invoice number lives in
  `supplier_invoices.supplier_invoice_number` with `invoice_type = 'self_billed'`.
- Supplier invoice and credit note numbers are the supplier's own. `normalised_number` (upper case; spaces, hyphens,
  slashes and dots removed) with company and counterparty is UNIQUE, so the same invoice cannot be entered twice. The
  engine's duplicate check ignores cancelled and rejected invoices and reports a live duplicate as 409
  `duplicate_invoice`; the number of a cancelled or rejected invoice stays held by the UNIQUE key and is refused as 409
  `number_in_use`, so a rejected invoice has to be re-entered under a new number (a known limitation). A possible duplicate (same supplier, amount and date) is flagged in `possible_duplicate_of_id`, not
  blocked.

### 9.5 Ledger hardening and the journal tables

Closes Day 2 backlog B2-P1-1 to B2-P1-4. Changes to the three Day 2 ledger tables (SQLite cannot alter a CHECK in
place, so 0003 rebuilds them, see 9.9):

- `journal_headers` gains `source_reference` (String 50, NULL) and the `source` CHECK allows `manual`, `ap_invoice`,
  `ap_credit_note`, `ap_payment`, `ar_invoice`, `ar_receipt`. Two new CHECKs: `approved_has_distinct_approver` (an
  `approved` or `posted` journal has an approver who is not the preparer, closing the NULL-approver gap) and
  `posted_has_poster` (a `posted` journal has `posted_by_user_id` and `posted_at`).
- `journal_lines.counterparty_type` and `ledger_entries.counterparty_type` accept `contractor`.
- Four new triggers (the Day 2 seven are recreated unchanged): `trg_journal_headers_insert_draft_only`,
  `trg_journal_headers_workflow_columns_only` (a pending or approved journal may change only its workflow columns),
  `trg_journal_headers_status_transitions` (draft to pending or rejected, pending to approved or rejected, approved to
  posted) and `trg_ledger_entries_match_line` (a ledger entry may be inserted only as a copy of a line of an approved
  journal: same journal, line, company, GL date, period, account, side and functional amount). The engine writes the
  entries while the journal is `approved` and sets `posted` last.
- Engine changes with no schema effect: the revaluation exemption (transaction amount 0 with a functional amount above
  0) applies only to foreign-currency lines, so a functional-currency line with transaction 0 fails `zero_amount`;
  `parse_rate` refuses more than four decimal places and rates not above zero; `post()` asserts an approver other than
  the preparer exists.
- Sub-ledger journals are posted through `post_subledger_journal` (`engines/ledger/subledger.py`) inside the caller's
  transaction: validated by `validate_journal()`, numbered `AP-{UK|EU|ME}-YYYY-MM-NNNN` or `AR-...` from
  `journal_sequences` (series `AP` and `AR`), walked draft, pending, approved, posted. They are never saved if validation
  fails. They cannot be reversed through the journal reverse endpoint; the correction goes through the document.
  When every transaction currency balances and the functional totals differ only by conversion rounding, one extra line
  (`Rounding residue (CONVENTIONS section 6)`, transaction amount 0) is added to the foreign-currency line with the
  largest functional amount; a larger difference is refused as `unbalanced`. No bar journal triggers it.
- Document-to-journal traceability is two-way by value and by key: the document's `journal_id` is a UNIQUE foreign key
  to `journal_headers`; the journal's `source` and `source_reference` name the document (supplier invoice number, credit
  note number, payment number, customer invoice number, receipt number).

### 9.6 Segregation of duties in the database

CHECK constraints (each passes while the approver column is NULL, so each is paired with an "approved has approver"
CHECK or a status rule):

| Table | CHECK | Rule |
|---|---|---|
| `journal_headers` | `approver_not_preparer`, `approved_has_distinct_approver` | approver is not the preparer; approved or posted needs an approver |
| `purchase_orders` | `approver_not_preparer`, `approved_has_approver` | as above |
| `supplier_invoices`, `supplier_credit_notes`, `customer_invoices` | `approver_not_preparer`, `approved_has_approver_and_journal` | approver is not the preparer; approved needs an approver and a journal |
| `customer_receipts` | `approver_not_recorder`, `approved_has_approver_and_journal` | approver is not the recorder |
| `timesheets` | `approver_not_recorder`, `decided_hours_add_up` | the deciding user is not the recorder |
| `payment_batches` | `approver_not_creator`, `releaser_not_creator`, `releaser_not_approver`, `approved_has_approver`, `released_has_releaser` | creator, approver and releaser are three different users |

Rules the database does not enforce, only the engine and API do: that the timesheet approver is the named approver of
the assignment (`contractor_assignments.approver_user_id`), that the self-bill preparer is not the timesheet approver,
that each user holds the permission in the document's company, and that an approver does not reject their own
document. These are in `API_SPECIFICATION.md` 10.1.

### 9.7 The 78 Day 3 triggers

The full list, with the event, the condition and the message of each, is in `docs/database/data-dictionary.md`
("Day 3 triggers: ledger hardening" and "Day 3 triggers: document integrity"). What they enforce, by group:

| Group | Count | Enforces |
|---|---|---|
| Ledger hardening (9.5) | 4 | Journal headers inserted only as drafts; submitted journals change only workflow columns; legal status transitions; ledger entries equal a line of an approved journal. |
| Draft-only child tables | 18 | `purchase_order_lines`, `supplier_invoice_lines`, `customer_invoice_lines`, `receipt_allocations`, `supplier_payments`, `payment_batch_lines` change (insert, update, delete) only while the parent document is a draft. Exception: at release, `supplier_payments.journal_id` may be set once on a payment of an approved batch and nothing else may change. |
| Draft-only headers | 12 | The six header tables (orders, supplier invoices, credit notes, customer invoices, receipts, payment batches) are inserted only as drafts and deleted only while drafts. |
| Frozen once approved or released | 6 | An approved supplier invoice, credit note, customer invoice or receipt, and a released payment batch, cannot change in any column but `updated_at`; an approved or closed purchase order can change only `status`, `closed_at`, `cancelled_at` and `updated_at`. |
| Totals on submission | 6 | When a draft becomes pending or approved, the header total equals the sum of its lines and is above zero (order, supplier invoice, customer invoice, receipt, payment batch), and a batch's `payment_count` equals its payments. |
| Party and company | 12 | The party of a document is in the document's company; for supplier invoices, credit notes and payments the copied `counterparty_code` equals the party row. |
| Goods receipts | 7 | Receipts and their lines are insert-only; a receipt needs an approved order of the same company; a line belongs to the receipt's order; received quantity never exceeds ordered. |
| Timesheets | 8 | Inserted only as `submitted`; a decided timesheet is frozen and cannot be deleted; at decision the hours equal the lines (every line has approved hours); line hours never change and approved hours change only while submitted. |
| Payment batch lines | 4 | A document is in one live (not rejected or cancelled) batch only; a payment line names an approved document of the payment's counterparty, currency and company. |
| Purchase order status | 1 | An approved order can only move to closed or cancelled; a closed order stays closed. |

The counts add up to 4 + 74 = 78 (18 + 12 + 6 + 6 + 12 + 7 + 8 + 4 + 1 = 74). Triggers are raw SQL in the migration
(`_subledger_triggers()`), not expressible in the ORM. They apply to every writer, including the seed (whose reset
saves and recreates all 85) and raw SQL.

### 9.8 Other CHECK constraints

Beyond SoD and the money rules above: status value sets on every workflow table; `exactly_one_party` and
`exactly_one_document` pairs; `exchange_rates.pair_differs` (from and to currency differ) and one rate per pair and
date; due date not before invoice date (supplier and customer invoices); `retention_needs_project`
(`retention_minor = 0 OR project_id IS NOT NULL`); `self_bill_needs_contractor_timesheet` and
`standard_has_no_timesheet` on supplier invoices (a self-bill has a contractor and a timesheet, and a timesheet is used
by at most one invoice because `timesheet_id` is UNIQUE); `rejected_has_reason` on workflow tables; payment batch
`bank_account` is `1010`; `decided_hours_add_up`, `approved_has_no_dispute`, `partial_has_both`,
`rejected_has_no_approved_hours` and `dispute_reason_required` (5 to 500 characters) on timesheets; `credit_limit`
non-negative on customers; assignment `end_after_start` and `hourly_rate_positive`. Rules that are not in the database:
that an order line's account is a cost-of-sales or expense account, that a project belongs to the document's company,
that a credit note is not more than the invoice's open amount, that allocations sum to the receipt amount (checked by
the engine, and for the header total by the submission trigger), that the document date lies in an open period, and
the three-way match.

### 9.9 Migration 0003: upgrade and downgrade behaviour

`upgrade()` runs `_upgrade_ledger()` then `_upgrade_subledger()`.

- **Ledger rebuild.** Opens an explicit transaction (`BEGIN`; pysqlite starts none for DDL and Alembic does not for
  SQLite) and sets `PRAGMA defer_foreign_keys = ON` (it works inside a transaction; `foreign_keys = OFF` does not). It
  drops all triggers on the three tables, copies each table to a scratch table (`CREATE TABLE _old_x AS SELECT`),
  drops `ledger_entries`, `journal_lines` and `journal_headers` (children first), creates the new tables with the same
  column, index, partial-index and constraint names, copies the rows back in id order, drops the scratch tables and
  recreates the seven Day 2 triggers and the four Day 3 triggers. A failure (for example a Day 2 row that breaks a new
  CHECK, such as an approved journal with no approver) rolls the whole rebuild back and leaves the Day 2 tables
  untouched (`test_a_failed_upgrade_rolls_back_completely`).
- **Sub-ledger section.** Creates the 21 tables from `CREATE TABLE` text compiled from the models and frozen in the
  migration (a migration does not follow later model edits), then the indexes, then the 74 triggers. A test checks the
  models and the migration agree (`alembic check` finds no drift).
- **Upgrade of a database that holds data.** A seeded Day 2 database with posted journals upgrades with its journals,
  lines and ledger entries intact, and the new tables empty (`test_gl_migration_day3.py`,
  `test_d3_schema.py::test_a_populated_day2_database_upgrades_with_empty_day3_tables_and_downgrades_back`).
- **`downgrade()`** first calls `_check_downgrade_allowed()` (refuses if any journal has a source other than `manual`, or
  any journal line or ledger entry has the `contractor` counterparty type) and `_check_subledger_tables_empty()`
  (refuses if any of the 21 Day 3 tables holds a row, naming the tables and counts), both before anything changes; it
  raises `RuntimeError` with the message "Cannot downgrade 0003_day3_ap_ar_contractors to 0002_day2_general_ledger ...
  Restore a Day 2 backup instead." On a database with no Day 3 rows it drops the 74 triggers, the 21 tables (children
  first) and rebuilds the ledger tables to their Day 2 shape (dropping `source_reference`, which only manual journals
  can lack), keeping the manual journals. Downgrade is therefore a development convenience, not a rollback for a
  database in use: there is no backup procedure (section 7).
- Upgrade, downgrade, upgrade is tested (`test_gl_migration_day3.py`); the rebuild statements are explicit SQL.

### 9.10 Not built on Day 3

`debtor_ageing`, `customer_statements`, `timesheet_approvals`, `purchase_approvals`, `requisitions`,
`supplier_contacts`, `customer_contacts`, `contractor_contracts` and `customer_credit_notes` do not exist: ageing and
statements are computed on request, approval history is in `audit_logs`, and the others have no consumer yet. There are
no bank account tables (payments and receipts use account 1010 only, Day 4), no exchange-rate maintenance (Day 5), no
tolerance table for the three-way match (zero tolerance), no approval matrix, and no transaction volumes in the seed (the
PART 4.1 volumes are an open decision for the product owner).

### 9.11 Plan versus implementation (schema)

Where the code differs from `docs/architecture/day-03-plan.md`, the code is what this document and the dictionary
describe:

- Columns and constraints beyond the plan's lists: `normalised_number` and a UNIQUE on supplier credit notes as well as
  invoices; `payment_batches.payment_count`; `closed_at` and `cancelled_at` on purchase orders; `cancelled_at` on
  invoices, credit notes and batches; `exchange_rates.created_at`; many named CHECKs (value sets, positivity, format) and
  secondary indexes.
- `purchase_orders.status = 'closed'` is allowed by the CHECK and the triggers, but no Day 3 workflow sets it, so
  `closed_at` stays NULL.
- `timesheets.approved_by_user_id` and `approved_at` record the deciding approver for every outcome, including a
  rejection (the plan named them for approval).
- `supplier_payments` is not frozen by `trg_supplier_payments_draft_only_update` at release: the trigger allows exactly
  one change after approval, setting `journal_id` from NULL.
- `customer_invoice_lines.quantity_centi` and `unit_price_minor` exist (as on supplier invoice lines) but the API accepts
  only value lines, so they stay NULL.
- `chart_of_accounts.control_type` still allows only `customer` and `supplier`; account 2100 accepts a contractor
  counterparty through the engine rule, not through the chart.
- The plan's trigger count (74 plus 4) is as built: 85 triggers at head including the seven Day 2 triggers.

## 10. Day 4: banking, reconciliation and the opening-balance journal (revision 0004)

Source: `backend/migrations/versions/0004_day4_banking_reconciliation.py`, `backend/app/models/{ledger,banking}.py`,
`backend/app/engines/banking/`, `backend/app/engines/ledger/{service,subledger,queries}.py`, seed
`backend/app/demo_data/{banking,day4_access,validation_day4}.py`. Column-level detail is in
`docs/database/data-dictionary.md`; the diagrams (4 and 5) are in `docs/database/erd.md`; the endpoints are in
`API_SPECIFICATION.md` sections 13 to 15. All data is synthetic: the bank names are fictional ("Synthetic Bank plc
(demo)"), the account numbers are masked `SYN-****NNNN`, and no real bank detail is held anywhere.

### 10.1 What Day 4 adds

| Part | Tables or columns | Role |
|---|---|---|
| Ledger | `journal_headers` (rebuilt), `journal_lines.bank_ref`, `ledger_entries.bank_ref` | Four new journal sources, one partial unique index, and the bank transaction ID carried on bank journals. |
| Bank master data | `bank_accounts`, `reconciliation_rules`, `statement_import_mappings` | The accounts that are reconciled, their matching parameters and their saved CSV column mappings. |
| Statements | `bank_statements`, `bank_transactions` | An imported statement and its rows (signed amounts, duplicates marked). |
| Reconciliation | `reconciliation_sessions`, `reconciliation_matches`, `reconciliation_match_items`, `reconciliation_exceptions` | One session per statement, the matches (auto, manual, adjustment) and the exceptions every rule raises. |
| Adjustments and suspense | `reconciliation_adjustments`, `suspense_items` | The fee and suspense journals proposed from exceptions, and the register that clears suspense to a named account. |
| Balance sheet | `balance_sheet_reconciliations` | A balance sheet account's period reconciliation with its supporting figure. |

12 new tables, 58 foreign keys from them, 18 new triggers and 18 new indexes (17 on the banking tables, 1 on
`journal_headers`). At head the database has 53 tables including `alembic_version` (52 application tables), 663
columns, 76 named indexes and 103 triggers. All nine PART 5.2 banking tables exist (`bank_accounts`,
`bank_statements`, `bank_transactions`, `reconciliation_sessions`, `reconciliation_matches`,
`reconciliation_exceptions`, `reconciliation_rules`, `suspense_items`, `balance_sheet_reconciliations`); three more
are added (`statement_import_mappings`, `reconciliation_match_items` and `reconciliation_adjustments`).

### 10.2 Money and signs

Money is still integer minor units. Signed columns on Day 4: `bank_transactions.amount_minor` (positive is money in, negative is money out, never 0),
`suspense_items.amount_minor` (the same sign as its bank row), `reconciliation_exceptions.amount_minor`,
`bank_statements.opening_balance_minor` and `closing_balance_minor`, the snapshot columns `statement_closing_minor`,
`ledger_before_adjustments_minor`, `adjustments_minor`, `adjusted_ledger_minor`, `unadjusted_difference_minor`,
`reconciled_bank_minor`, `unreconciled_difference_minor` and `unmatched_bank_minor`, and on
`balance_sheet_reconciliations` `gl_balance_minor`, `supporting_balance_minor` and `difference_minor` (debit positive).
Every other Day 4 amount is positive or a count: `unpresented_payments_minor`, `deposits_in_transit_minor`,
`bank_fees_minor` (sum of absolute amounts) and `reconciliation_adjustments.total_minor`. A statement CSV is parsed in the engine with `Decimal` from text:
optional sign, digits with correctly placed thousands commas, at most two decimals, otherwise a row error. The stated
opening and closing balances of a statement are decimal strings in the API and are parsed the same way. No float
touches the parse, the figures or the storage.

The ledger side of a match is signed from the entry: debit is positive (money in), credit is negative (money out),
using the entry's **transaction** amount and currency, so a statement row and a ledger line of the same account are
compared in the account's own currency.

### 10.3 Ledger changes (the first part of 0004)

SQLite cannot alter a CHECK in place, so the migration rebuilds `journal_headers` exactly as 0003 rebuilt the three
ledger tables: an explicit transaction, `PRAGMA defer_foreign_keys = ON`, the eleven ledger triggers dropped, rows
copied to a scratch table, the table dropped and created again with the same column, index and constraint names, the
rows copied back in id order (ids are preserved, so the child tables' references hold again at commit) and the
triggers recreated. `journal_lines` and `ledger_entries` are not rebuilt: `bank_ref` is added to
them with `ALTER TABLE ADD COLUMN`, which is why it is the last column of each.

- **New sources.** The `source` CHECK allows `opening_balance`, `bank_charges`, `bank_suspense` and
  `suspense_clearance` as well as the six Day 3 values. Series: `OB` for the opening-balance journal (`OB-UK-2026-09-0001`)
  and `BK` for the three bank sources (`BK-UK-2026-10-0001`), numbered per company, series and GL month from
  `journal_sequences` like `MJ`, `AP` and `AR`.
- **One take-on journal per company.** The partial unique index `uq_journal_headers_opening_balance_live`
  (`company_id` WHERE `source = 'opening_balance' AND status <> 'rejected'`) allows at most one live opening-balance
  journal per company. A rejected one does not count, so it can be replaced.
- **`bank_ref`.** `journal_lines.bank_ref` and `ledger_entries.bank_ref` are `VARCHAR(30)` NULL. The engine writes
  it only on lines of the three bank sources (422 `bank_ref_not_allowed` on any other source, 422 `invalid_bank_ref`
  for a blank or over-long value), copies it from the line to the ledger entry, and the extended trigger
  `trg_ledger_entries_match_line` requires the entry's `bank_ref` to equal the line's (NULL-safe, `IS`), so the two cannot
  disagree. The other ten ledger triggers are recreated unchanged. There is no foreign key: `bank_ref` is the bank
  transaction ID as text, which is unique only among the non-duplicate rows of one bank account.
- **Two kinds of `bank_ref`.** A journal line posted before the statement existed (the Day 3 payments, the receipts,
  the manual journals) is immutable, so it can never gain a `bank_ref`; the API shows the bank transaction ID of the
  active reconciliation match that clears it (`resolve_bank_refs`, computed on read, never stored). A journal created from a bank row
  (the fee and suspense adjustments, the suspense clearance) stores it on the line and the entry.
- **Opening-balance rules** live in the engine (`engines/ledger/service.py`, `opening_balance_reasons`), not in
  CHECKs: the GL date is the last day of a **closed** period and no later period is closed (the closed-period rule is
  waived for this source and this period only); the company has no posted ledger entry on or before that date; the
  accounts are asset, liability or equity; foreign-currency lines use the `exchange_rates` rate of the GL date;
  permissions `gl.opening_balances.prepare` and `gl.opening_balances.approve` apply instead of the manual-journal ones. The
  database enforces only the source value, the single-live-journal index and the usual approver-is-not-preparer
  CHECKs. In the seeded calendar the last closed period ends 30 September 2026.
- Bank-source journals are posted by the banking engines through `post_subledger_journal` (draft, pending, approved,
  posted in one transaction, preparer and approver given), so they are validated like every other journal and are
  never saved if validation fails. They cannot be reversed through `POST /journals/{id}/reverse` (409
  `subledger_journal`), nor can the opening-balance journal.

### 10.4 The banking tables

- **`bank_accounts`** (code `BA-{UK|EU|ME}-{CCY}-{NN}`, CHECKs tie the prefix format and the currency to the code; the
  engine ties the prefix to the company). `UNIQUE (company_id, gl_account_id)` gives a GL account to one bank account
  per company. The seed creates 15 (five for MCUK, five for MIEG and five for MPME) over nine GL accounts: the chart
  gains seven bank accounts (`1011`, `1012`, `1021`, `1022`, `1030`, `1031`, `1040`), joining the Day 2 accounts 1010 and 1020, and has 40 accounts after Day 4.
  Day 3 payments and receipts still post to 1010 whichever bank account exists on Day 4; since Day 5 they choose a bank account (section 11.5).
- **`reconciliation_rules`** (one row per bank account, UNIQUE): `date_tolerance_days` 0 to 31, `fee_keywords`, the fee
  expense account and the suspense account. The seeded values are scenario D's (3, `FEE,CHARGE`, 6500, 2900). Only
  the parameters are data; the order R0 to R5 is fixed in `engines/banking/matching.py`.
- **`statement_import_mappings`**: header or not, delimiter, date format, and the bank transaction ID, date and reference
  columns plus either one signed amount column or a debit and a credit column (CHECK `amount_xor_debit_credit`).
- **`bank_statements`**: one per file; `UNIQUE (bank_account_id, file_sha256)` makes the same file unimportable twice
  (409 `statement_already_imported`); `rows_imported` and `duplicates_excluded` are counted. The engine refuses an import
  whose non-duplicate rows do not take the opening balance to the closing balance and one whose period overlaps an
  earlier statement of the account; the database enforces neither.
- **`bank_transactions`**: `UNIQUE (statement_id, row_number)`; a partial unique index on
  (`bank_account_id`, `bank_txn_id`) WHERE `status <> 'duplicate'` makes a bank transaction ID unique per account among
  live rows (R0). A duplicate is stored with `status = 'duplicate'` and `duplicate_of_id` (a CHECK ties the two). Every
  column except `status` is immutable and rows cannot be deleted (two triggers).
- **`reconciliation_sessions`**: `statement_id` UNIQUE (one session per statement), `session_number`
  `REC-{UK|EU|ME}-{YYYY}-{NNNN}` UNIQUE, status `in_progress`, `pending_signoff`, `closed`. 19 snapshot columns, all NULL
  until sign-off (10.6).
- **`reconciliation_matches` and `reconciliation_match_items`**: a match header with the rule (`R1`, `manual`,
  `R2_confirmed`, `adjustment`; CHECK `type_matches_rule`), a reason of 5 to 500 characters for manual matches (CHECK
  `manual_has_reason`) and the reversal record (CHECK `reversed_has_who_when_why`). Each item names exactly one statement
  row or one ledger entry (CHECK `exactly_one_side`). Two partial unique indexes (WHERE `is_active = 1`) put a ledger
  entry and a statement row in at most one active match; undoing a match sets `status = 'reversed'` and its items
  inactive, and keeps both rows for audit.
- **`reconciliation_exceptions`**: type and rule tied by CHECK `type_matches_rule`; at least one of statement row and ledger
  entry (CHECK `names_a_row_or_a_line`); status `open`, `resolved`, `excluded`, `timing`, `superseded`. Running matching
  again supersedes the `open` and `timing` rows (kept, never deleted) and creates the current ones.
- **`reconciliation_adjustments`**: kind `bank_charges` or `suspense`, `journal_id` UNIQUE, CHECKs for the approver and
  for a total above zero, and two triggers that refuse an approved or posted adjustment without a journal.
- **`suspense_items`**: one per statement row posted to suspense (`bank_transaction_id` UNIQUE); the clearing target,
  GL date, reason, preparer and approver, and the clearing journal (`clearing_journal_id` UNIQUE).
- **`balance_sheet_reconciliations`**: `difference_minor = gl_balance_minor - supporting_balance_minor` (CHECK), a
  reviewed row needs a reviewer and a difference of 0 (CHECK), and one live row per company, account and period (partial
  unique index WHERE `status <> 'rejected'`).

### 10.5 How a reconciliation's ledger side is computed

Nothing about the ledger is stored while a reconciliation is open, and nothing can be typed in. `reconciliation_figures()`
(`engines/banking/sessions.py`) asks the ledger every time, through `account_balance()`
(`engines/ledger/queries.py`): the signed sum (debit +, credit -) of the **transaction** amounts of the entries of the
company on the bank account's GL account, with transaction currency equal to the account's currency, GL date up to the
period end. In that sum:

| Figure | How it is computed |
|---|---|
| Statement closing balance | The stated closing balance of the statement (verified at import against opening plus rows). |
| Ledger balance before adjustments | `account_balance` as above, excluding the journals of this session's posted adjustments (the opening-balance journal is included, so it is the full balance of the account). |
| Adjustments | The same balance with those journals included, less the balance without them. |
| Adjusted ledger balance | Before adjustments plus adjustments (equals the ledger balance at the period end once the adjustments are posted). |
| Unadjusted difference | Statement closing less ledger before adjustments. |
| Unpresented payments, deposits in transit | The totals (shown positive) of the open R5 exceptions of the two types (status `timing`). |
| Reconciled bank balance | Statement closing less unpresented payments plus deposits in transit. |
| Unreconciled difference | Reconciled bank balance less adjusted ledger balance. Must be 0 to submit and to sign off. |
| Counts and totals | Statement rows (duplicates included), duplicates excluded, active R1 matches, R2 proposals raised (whatever their later resolution), R3 fee rows and their absolute total, R4 rows and their signed total, unpresented and in-transit counts. |

A ledger entry in another transaction currency, or a revaluation entry with a transaction amount of 0, is not a
candidate for matching and is raised as a `currency_mismatch` exception, which blocks sign-off (Day 5 owns the
revaluation of foreign-currency bank accounts). The matching candidates are the entries of the account up to the
period end that are not in an active match and are not from the opening-balance journal, so an unmatched line of an
earlier period carries forward into the next session.

### 10.6 Immutability and sign-off

Sign-off (`close_reconciliation`) writes the 19 figures into the session's snapshot columns, `status = 'closed'` and
the signer in one UPDATE. Four CHECKs hold the shape together: a closed session has a signer, a time and all 19 snapshot
columns (`closed_has_signoff_and_snapshot`); a session that is not closed has none (`snapshot_only_when_closed`); a
pending session has a submitter and a time (`pending_has_submitter`); and the signer is neither the preparer nor the
submitter (`signoff_not_preparer`, `signoff_not_submitter`). From that moment 14 triggers freeze the reconciliation:
no insert, update or delete of its matches, match items, exceptions and adjustments (12 triggers), no update or delete of
the session row (2). A closed session answers with its snapshot, so its figures do not move even if the ledger does. The
engine never reopens a closed session, and there is no endpoint that does.

The snapshot is the figures; the evidence behind them is protected separately. Statement rows are immutable except
`status`, ledger entries are immutable, and the matches and exceptions of a closed session are frozen. A raw SQL update
could still flip the `status` of a statement row of a closed session (the trigger allows that column); the engine never
does.

### 10.7 Segregation of duties in the database

CHECK constraints (each passes while the approver column is NULL, so each is paired with a status rule or a trigger):

| Table | CHECK | Rule |
|---|---|---|
| `reconciliation_sessions` | `signoff_not_preparer`, `signoff_not_submitter`, `closed_has_signoff_and_snapshot`, `pending_has_submitter` | the signer is neither the preparer nor the submitter; closed needs a signer; pending needs a submitter |
| `reconciliation_adjustments` | `approver_not_preparer`, `posted_has_approver` | the approver is not the preparer; posted needs an approver |
| `suspense_items` | `clearance_approver_not_preparer`, `cleared_has_journal_and_approver`, `clearance_has_target_and_preparer` | the approver of a clearance is not its preparer; cleared needs a journal and an approver; a clearance has a target and a preparer |
| `balance_sheet_reconciliations` | `reviewer_not_preparer`, `reviewed_has_reviewer_and_agrees` | the reviewer is not the preparer; reviewed needs a reviewer and a difference of 0 |
| `journal_headers` | `approver_not_preparer`, `approved_has_distinct_approver` (Day 3) | covers the opening-balance journal and the bank journals |

Not enforced by the database, only by the engine and the API: that each user holds the permission in the record's company,
that the preparer does not reject their own pending item (403 `segregation_of_duties`), that a sign-off rejecter is
neither preparer nor submitter, and the statement checks of 10.4.

### 10.8 The 18 Day 4 triggers

The full list, with the event, the condition and the message of each, is in `docs/database/data-dictionary.md` ("Day 4
triggers: banking and reconciliation"). By group:

| Group | Count | Enforces |
|---|---|---|
| Closed session freezes its children | 12 | `reconciliation_matches`, `reconciliation_exceptions`, `reconciliation_adjustments` and `reconciliation_match_items` take no insert, update or delete once the session is `closed` (an update is refused if the old or the new parent is closed). |
| Closed session row | 2 | A closed session, snapshot figures and sign-off columns included, cannot be updated or deleted. |
| Bank transactions | 2 | A bank transaction changes only its `status` (every other column compared NULL-safe) and is never deleted. |
| Adjustment needs its journal | 2 | An adjustment with an approver, or with status `posted`, must have `journal_id` (insert and update). |

The ledger now carries 11 triggers (Day 2 and Day 3), so the database has 85 + 18 = 103. As on Day 3, the triggers are raw
SQL in the migration (`_banking_triggers()`), apply to every writer including the seed, and the seed's reset saves and
recreates all of them from `sqlite_master`.

### 10.9 Migration 0004: upgrade and downgrade behaviour

`upgrade()` runs `_upgrade_ledger()` and then `_upgrade_banking()`.

- **Ledger section.** As 10.3. A failure rolls the whole rebuild back.
- **Banking section.** Creates the 12 tables from `CREATE TABLE` text compiled from the models and frozen in the migration, the
  17 banking indexes, and the 18 triggers. A test checks the models and the migration agree (`alembic check` finds no drift).
- **Upgrade of a database that holds data.** A seeded Day 3 database with posted A, B and C journals upgrades with every
  journal, line and ledger entry intact (existing `bank_ref` is NULL), every Day 2 and Day 3 trigger kept, and the
  banking tables empty.
- **`downgrade()`** first calls `_check_downgrade_allowed()` (refuses if any journal has one of the four new sources or any
  journal line or ledger entry carries a `bank_ref`) and `_check_banking_tables_empty()` (refuses if any of the 12 banking
  tables holds a row, naming the tables and counts), both before anything changes, with `RuntimeError` "Cannot downgrade
  0004_day4_banking_reconciliation to 0003_day3_ap_ar_contractors ... Restore a Day 3 backup instead." On a database with
  no Day 4 rows it drops the banking triggers and tables (children first), then the ledger triggers, the two `bank_ref`
  columns and the opening-balance index, rebuilds `journal_headers` to its Day 3 shape and recreates the eleven triggers.
  As on Day 3, downgrade is a development convenience, not a rollback for a database in use: there is no backup
  procedure (section 7).
- Upgrade from 0003, downgrade and upgrade again are tested (`backend/tests/test_d4_ledger_migration.py` and
  `test_d4_schema*.py`).

### 10.10 What the seed does and does not load

Seed version `day04.1` adds the nine Day 4 permissions and their role grants, the seven bank GL accounts, 15 bank accounts
with their 15 `reconciliation_rules` rows and 15 standard CSV mappings. It loads **no** statement, bank transaction, session,
journal or opening balance: the ledger stays empty, because the Day 2 trial balance and scenario H depend on it. The
scenario D ledger (opening balances, the AP and AR journals, the manual journals L1, L2, L3, L8, L9 and the payroll stand-in)
is created through the application by the bar journeys. The Day 4 data-quality checks (`validation_day4.py`: the bank account
plan, GL links, rules, mappings, statement integrity, bank journal traceability, match integrity, opening-balance journals)
run on the master data, and report NOT APPLICABLE on a fresh seed for the checks that need transactions.

### 10.11 Not built on Day 4

- **Bank feeds and other file formats**: only CSV text sent in the request body (at most 1 MB and 5,000 rows); no OFX, MT940,
  CAMT or bank API, no file storage (the file text is hashed, not kept).
- **Editing the matching rules**: the `reconciliation_rules` row is created with its account and displayed; no endpoint
  edits it, and the thresholds R1 to R5 have no amount tolerance (equal to the minor unit).
- **Foreign-currency adjustments and revaluation**: an adjustment on a bank account whose currency is not the company's
  functional currency is refused (422 `foreign_currency_adjustment_not_supported`); a ledger entry in another currency or a
  revaluation line raises `currency_mismatch`. Realised and unrealised FX on bank accounts is Day 5.
- **Other bank accounts in AP and AR**: payments and receipts still post to 1010.
- **Opening open items** (the debtors and creditors in the opening balance) are not loaded into the AR and AP sub-ledgers; the
  scenario D journals L1, L2, L3, L8 and L9 are manual journals that clear them, as the plan decided.
- **Re-opening a closed reconciliation** and **correcting an imported statement** (a corrected file with the same transaction
  IDs is a different file whose every row is an R0 duplicate of the first import).
- **A screen to enter the opening-balance journal** (API only; the journal screens show it).
- **Day 5 to Day 10 tables** as in 1.3.

### 10.12 Plan versus implementation (schema)

Where the code differs from `docs/architecture/day-04-plan.md`, the code is what this document and the dictionary describe:

- Columns and indexes beyond the plan's lists: `bank_statements.mapping_id`; `bank_accounts.created_at` and `updated_at`;
  `statement_import_mappings.created_at` and `updated_at`; `reconciliation_rules.updated_at`;
  `reconciliation_sessions.created_at`; `reconciliation_exceptions.created_by_user_id`, `created_at` and `note`;
  `suspense_items.session_id` and `bank_account_id`; `balance_sheet_reconciliations.currency_code`; and 61 named CHECKs
  on the new tables for value sets, positivity, lengths, the state patterns ("reversed or rejected has who, when and why") and segregation of duties.
- `balance_sheet_reconciliations.support_source` is stored as `bank_reconciliation`, `subledger`, `suspense` or `manual`; the API
  names the middle two `sub_ledger` and `suspense_register`.
- The plan's trigger list ("closed session freezes its children; bank transactions immutable except status; an approved
  adjustment needs its journal") is as built (18 triggers); the plan froze the snapshot columns of a closed session; the built trigger
  `trg_rec_sessions_closed_no_update` refuses any update of a closed session row, and a second refuses its deletion.
- `reconciliation_exceptions.status` includes `superseded` (kept rows replaced by a later run of matching), which the
  plan's list also had; `timing` marks R5 items so they do not block sign-off.

## 11. Day 5: FX, treasury, contracts and intercompany (revision 0005)

Source: `backend/migrations/versions/0005_day5_fx_treasury.py`, `backend/app/models/{treasury,fx,ledger,payables,receivables}.py`,
`backend/app/engines/fx/`, `backend/app/engines/treasury/`, `backend/app/engines/ledger/{service,subledger}.py`, seed
`backend/app/demo_data/{exchange_rates,day5_access,validation_day5}.py`. Column-level detail is in
`docs/database/data-dictionary.md`; the diagrams (6 to 8) are in `docs/database/erd.md`; the endpoints are in
`API_SPECIFICATION.md` sections 16 to 18. **Every exchange rate in the database is synthetic** (the eight bar rates, the 496
generated demo rates, and any rate a user types): no market data, no live feed. No hedge accounting is built.

### 11.1 What Day 5 adds

| Part | Tables or columns | Role |
|---|---|---|
| Ledger | `journal_headers` (rebuilt) | Three new journal sources, `fx_revaluation`, `fx_conversion` and `intercompany`. |
| Rates | `exchange_rates` (rebuilt) | A `created_by_user_id` author, a `source` CHECK (`synthetic_bar`, `synthetic_demo`, `manual`) and two triggers that make the table insert-only. |
| Settlement | `payment_batches`, `customer_receipts` (rebuilt) | A `bank_account_id` (NOT NULL) replaces the "only 1010" CHECK; triggers tie the bank account to the company and to `bank_account_code`. |
| Revaluation | `fx_revaluations`, `fx_revaluation_lines` | One revaluation per company and period, the items it revalued, and its journal. |
| Contracts | `contracts`, `contract_milestones` | The minimal customer contract register: value, currency, signing rate, milestones linked to invoices. Day 6 extends them. |
| Treasury | `fx_transactions`, `intercompany_transactions` | Conversions and transfers between bank accounts; funding transfers between companies. |

6 new tables, 43 new foreign keys (40 from the new tables, 3 on rebuilt ones), 13 new indexes (11 on the new tables, 2 on
the settlement tables), 50 net new CHECKs (51 on the new tables, one on `exchange_rates`, two dropped from the settlement
tables), 106 new columns and 29 new triggers. At head the database has 59 tables including `alembic_version` (58
application tables), 769 columns, 89 named indexes and 132 triggers. The five tables the Day 5 plan names exist (`fx_revaluations`, `contracts`, `contract_milestones`, `fx_transactions`, `intercompany_transactions`); one is added (`fx_revaluation_lines`).

### 11.2 Money, signs and rates

Money is integer minor units. Signed columns on Day 5, all functional-currency or transaction-currency minor units with
debit positive: `fx_revaluation_lines.transaction_balance_minor`, `carrying_minor`, `revalued_minor` and `adjustment_minor`,
`fx_revaluations.net_unrealised_minor` (gain positive) and `fx_transactions.realised_fx_minor` (gain positive; also
`customer_receipts.realised_fx_minor` from Day 3). Every other Day 5 amount is positive (CHECK): `total_gain_minor` and
`total_loss_minor` are not negative; `contract_value_minor`, the milestone `amount_minor`, `sell_amount_minor`,
`buy_amount_minor` and the intercompany `amount_minor` are greater than zero. Rates are 4 dp text (`closing_rate`,
`signing_rate`, `sell_rate`, `buy_rate`, `exchange_rates.rate`) with the same GLOB CHECK as `exchange_rates.rate`; the share of a
milestone is text with two decimals. No float is stored or computed: HALF_UP on the absolute value with the sign re-applied
(`CONVENTIONS.md` section 3, the same function as every earlier day). A rate is looked up by pair and exact date; there is no
nearest-date fallback and no inverse or cross-rate derivation, so a missing pair and date is `rate_not_found`.

### 11.3 Ledger changes

SQLite cannot alter a CHECK in place, so the migration rebuilds `journal_headers` as 0004 did, but generically: every index
and trigger on the table is read from `sqlite_master` and recreated verbatim, so the ledger rules of 0004 are kept exactly. The
`source` CHECK allows `fx_revaluation`, `fx_conversion` and `intercompany` as well as the ten earlier values. Series: `FX` for
`fx_revaluation` and `fx_conversion` (`FX-UK-2026-10-0001`), `IC` for `intercompany`, numbered per company, series and GL month
from `journal_sequences`. `journal_lines` and `ledger_entries` are not touched.

The three sources are written by `engines/ledger/subledger.py`: `propose_subledger_journal` validates the journal fully and
stores it as `pending_approval` with its preparer (no ledger entries), `approve_and_post_subledger_journal` (approver is not
the preparer, period still open, re-validated) posts it, and `reject_subledger_journal` rejects it with a reason.
`post_subledger_journal` (Day 3 and Day 4) also accepts `fx_conversion` and `intercompany`. The journal endpoints
`/journals/{id}/approve|reject|post|reverse` refuse these three sources with 409 `subledger_journal`: the revaluation, FX
transaction and intercompany workflows own them. The database enforces only the source value and the existing
approver-is-not-preparer CHECKs on the journal; the rest is engine.

A revaluation line is exempt from the line-conversion check of `CONVENTIONS.md` section 6: it carries the item's currency, a
transaction amount of 0 and the closing rate, and changes only the functional amount. That exemption lives in the engine, not
in a CHECK (`journal_lines` has no conversion CHECK).

### 11.4 Insert-only exchange rates

`trg_exchange_rates_no_update` and `trg_exchange_rates_no_delete` refuse every UPDATE and DELETE. A wrong rate is never edited:
the pair and date are unique (`uq_exchange_rates_from_currency_to_currency_rate_date`), so it can only be left as it is. There is
exactly one bypass, the reset path: a caller that must clear or correct the table (the seed's reset, a test) drops those two
triggers first and recreates them afterwards with the statements in the migration's `_rate_triggers()`. The seed's
`delete_all_rows` does this for every trigger inside one transaction, so a failure restores the triggers with the data.
`created_by_user_id` is the author of a `manual` rate and NULL for seeded rates; the Day 3 `source` text values are kept
(`synthetic_bar`), and the seed adds 496 `synthetic_demo` rates for eight pairs, never EURGBP: the eight bar rates stay the
only EURGBP rows.

### 11.5 The settlement bank account

The two "bank_account_code IN ('1010')" CHECKs are dropped and `bank_account_id` (NOT NULL, FK `bank_accounts`) is added after
`bank_account_code` in `payment_batches` and `customer_receipts`. The upgrade backfills it with the company's bank account whose
GL account is 1010, and refuses (changing nothing) when a company that has batches or receipts has no such account. Two triggers
per table (insert and update) require the bank account to belong to the document's company and `bank_account_code` to equal the
GL code of the bank account's GL account; the two "frozen once released / approved" triggers now also freeze `bank_account_id`.
That the bank account's currency is the company's functional currency or the document currency (`bank_currency_mismatch`) is an
engine rule, not a CHECK.

### 11.6 The revaluation tables

- **`fx_revaluations`** (`FXR-{UK|EU|ME}-{YYYY}-{MM}-{NN}`): created `proposed` (trigger) with a journal of source `fx_revaluation` of
  the same company, period and GL date (trigger `journal_matches`); a partial unique index (`company_id`, `period_id` WHERE
  `status <> 'rejected'`) allows one live revaluation per company and period; `journal_id` is NOT NULL and UNIQUE. CHECKs:
  gain and loss are not negative, `net_unrealised_minor = total_gain_minor - total_loss_minor`, the approver and the rejecter
  are not the preparer, a posted row has an approver and a time and an approver exists only when posted, a rejected row has who,
  when and why. Posting needs the journal posted (trigger); a posted or rejected revaluation is frozen and no revaluation is deleted.
  Whether a later period already has a revaluation, or an earlier one is still proposed, is an engine rule (409).
- **`fx_revaluation_lines`**: UNIQUE (`revaluation_id`, `item_number`); `adjustment_minor = revalued_minor - carrying_minor` (CHECK);
  a bank item names its bank account and no other kind does (CHECK `bank_kind_has_account`); at most one of the three document
  columns is set (CHECK). Rows can be added only while the revaluation is `proposed` and are never updated or deleted (three
  triggers). The journal line numbers of the item and of its 7200 line are stored as plain integers.
- **How the items are computed** (engine, not stored while previewing): the monetary account codes are every GL account linked to
  a bank account of the company plus 1100, 1110, 1150, 1300, 2100, 2150, 2160, 2300 and 2900. A bank item is the entries of the bank
  account's GL account in its own currency; any other item is one (account, transaction currency other than functional,
  counterparty type, counterparty code, line reference) with a non-zero transaction or functional balance, read from
  `ledger_entries` including earlier revaluation lines. Revalued is `HALF_UP(|transaction balance| x closing rate)` with the
  balance's sign; the adjustment is revalued less carrying. The preview writes nothing.
- **The carrying amount of an open foreign document** is not a column: it is the document's original functional amount less the
  carrying cleared by earlier settlements plus the adjustments of **posted** revaluation lines linked to the document
  (`fx_revaluation_lines.customer_invoice_id` and the two supplier columns), computed on read. A partial settlement clears
  `HALF_UP(amount x carrying rate)`, the carrying rate being the closing rate of the document's latest posted revaluation, else
  the document rate; a full settlement clears the remaining carrying amount exactly.

### 11.7 Contracts

`contracts` (`CT-{UK|EU|ME}-{YYYY}-{NNN}`) holds the value, currency, signed date and the **signing rate**, looked up in
`exchange_rates` for the signed date by the engine and stored (1.0000 for a functional-currency contract), never typed. CHECKs: the
number format, value greater than zero, the rate format, title not blank, status in (`active`, `completed`, `cancelled`); the
Day 5 application writes only `active`. A trigger requires the customer and the project to belong to the contract's company.
`contract_milestones` has UNIQUE (`contract_id`, `code`), a share (two-decimal text, above 0 and at most 100) and an amount above
zero; that the amounts add up to the contract value and the shares to 100.00 is an engine rule. The invoice link is nullable and
UNIQUE; four triggers require, when it is set, an **approved** invoice of the contract's company, customer and currency whose
gross amount equals the milestone amount, refuse any later change to the link, the linking user, the time, the amount or the
contract, and refuse deleting a linked milestone. The contract FX summary (unbilled value, the movement since signing) is
computed on read from the ledger, the sub-ledger and `exchange_rates`; nothing about it is stored, and the movement on the unbilled
exposure is **not posted** to any journal.

### 11.8 FX transactions and intercompany records

- **`fx_transactions`** (`FXT-{UK|EU|ME}-{YYYY}-{NNNN}`): both bank accounts belong to the company and are in the stated currencies
  (trigger), the accounts differ (CHECK), amounts above zero, the two rates in 4 dp text. A same-currency transfer has equal
  amounts and no realised FX (CHECK `transfer_has_equal_amounts_and_no_fx`). `realised_fx_minor` is the difference posted to 7100.
  Sufficiency of the sell account's balance (`insufficient_funds`) is an engine rule. Created `pending_approval`; posted needs
  an approver and a journal (CHECK) and the journal posted (trigger); then frozen.
- **`intercompany_transactions`** (`IC-{YYYY}-{NNNN}`, group-wide): two different companies (CHECK), one bank account in each, in the
  transaction currency (trigger), two journals (each nullable and UNIQUE, and different: CHECK). Approval posts both journals in
  one transaction (sending company Dr 1300 / Cr bank, receiving company Dr bank / Cr 2300) and needs
  `treasury.intercompany.approve` in both companies (engine). The register's "1300 agrees with 2300" figure is computed on read.

### 11.9 Segregation of duties in the database

| Table | CHECK | Rule |
|---|---|---|
| `fx_revaluations` | `approver_not_preparer`, `rejector_not_preparer`, `posted_has_approver`, `approver_only_when_posted`, `rejected_has_who_and_why` | the approver and the rejecter are not the preparer; posted needs an approver; rejected needs who, when and why |
| `fx_transactions` | `approver_not_preparer`, `rejector_not_preparer`, `posted_has_approver_and_journal`, `rejected_has_who_and_why` | as above, and posted needs a journal |
| `intercompany_transactions` | `approver_not_preparer`, `rejector_not_preparer`, `posted_has_approver_and_journals`, `rejected_has_who_and_why` | as above, and posted needs both journals |
| `journal_headers` | `approver_not_preparer`, `approved_has_distinct_approver` (Day 3) | covers the three Day 5 journal sources |

Each approver CHECK passes while the approver column is NULL, so each is paired with a status rule. Not enforced by the
database, only by the engine and the API: that the user holds the permission in the record's company (and in both companies for
an intercompany approval), and 403 `segregation_of_duties` as the answer when the preparer tries to approve.

### 11.10 The 29 Day 5 triggers

The full list, with the event, the condition and the message of each, is in `docs/database/data-dictionary.md` ("Day 5 triggers: FX
and treasury"). By group:

| Group | Count | Enforces |
|---|---|---|
| Exchange rates insert-only | 2 | No UPDATE, no DELETE (the reset path of 11.4 drops and recreates them). |
| Settlement bank account | 4 | `payment_batches` and `customer_receipts` (insert and update each): the bank account belongs to the document's company and `bank_account_code` is its GL code. |
| Revaluations | 5 | Inserted `proposed`; the journal matches company, period, date and source; posted only with a posted journal; a posted or rejected one is frozen; never deleted. |
| Revaluation lines | 3 | Insert-only, and only while the revaluation is `proposed`. |
| Contracts | 1 | The customer and the project belong to the contract's company. |
| Contract milestones | 4 | The linked invoice matches (insert and update); the link is set once; a linked milestone is not deleted. |
| FX transactions | 5 | Inserted pending; accounts of the company in the stated currencies; posted only with a posted journal; frozen when final; never deleted. |
| Intercompany records | 5 | As FX transactions, with one bank account per company and two journals. |

The ledger and Day 3 and Day 4 triggers (103) are carried over: each rebuilt table's triggers are recreated verbatim, except the two
"frozen" triggers named in 11.5.

### 11.11 Migration 0005: upgrade and downgrade behaviour

`upgrade()` first calls `_check_upgrade_allowed()`, then opens one transaction with foreign-key checks deferred to commit.

- **Rebuilds.** `journal_headers`, `exchange_rates`, `payment_batches` and `customer_receipts` are rebuilt by one generic helper: rows
  are copied to a scratch table, the table is dropped and created again from its edited `CREATE TABLE` text, rows are copied back in
  id order (ids are preserved, so every child table's references hold again at commit), and every index and trigger is read from
  `sqlite_master` and recreated verbatim (the two frozen triggers edited). The settlement tables take `bank_account_id` from the
  company's bank account on GL 1010.
- **New objects.** The six tables are created from `CREATE TABLE` text frozen in the migration (not compiled from the models at run
  time), then the 11 indexes and the triggers.
- **Refusals before anything changes.** The upgrade refuses a database with a payment batch or receipt whose company has no bank
  account on GL 1010. The downgrade refuses (`RuntimeError`, "Cannot downgrade 0005_day5_fx_treasury to
  0004_day4_banking_reconciliation ... Restore a Day 4 backup instead.") when any of these exist: a row in any of the six new tables
  (named with counts), a journal with one of the three new sources, a manually entered exchange rate (`source = 'manual'` or an
  author), or a payment batch or receipt settling into a bank account other than GL 1010. Rates with source `synthetic_demo` do not
  block it and are kept (the 0004 table has no source CHECK).
- **Upgrade of a database that holds data.** A populated Day 4 database (posted journals, payment batches, receipts, rates, a reconciliation)
  upgrades with every row, index and Day 2 to Day 4 trigger kept (`test_a_populated_day4_database_upgrades_keeping_every_row_index_and_trigger`).
- **`downgrade()`** on a database with no Day 5 rows drops the new triggers and tables (children first), rebuilds the two settlement
  tables, `exchange_rates` and `journal_headers` to their 0004 shape, and the 0004 schema returns exactly; upgrade after downgrade works
  (`test_the_downgrade_restores_the_0004_schema_and_rows_exactly_and_can_go_up_again`). As on Day 3 and Day 4, downgrade is a
  development convenience, not a rollback for a database in use: there is no backup procedure (section 7).
- Tests: `backend/tests/test_d5_schema.py` (migration, triggers, CHECKs) and `test_d5_ledger.py`.

### 11.12 What the seed does and does not load

Seed version `day05.1` adds the 10 Day 5 permissions and their role grants, the two intercompany GL accounts (1300 and 2300; the
chart goes from 40 to 42 accounts) and 496 `synthetic_demo` exchange rates (one per day from 2026-09-30 to 2026-11-30 for eight
pairs, from a deterministic formula with no randomness and no floating point). It loads **no** row into the six Day 5 tables and no
journal: the ledger stays empty. The bar journeys create the contract, the invoices, the receipt, the revaluation and the rest
through the application. The Day 5 data-quality checks (`validation_day5.py`) run on the master data and report NOT APPLICABLE on a
fresh seed where they need transactions (never a PASS on empty data).

### 11.13 Not built on Day 5

- **Live market rates or any rate feed**, rate approval workflows, and inverse or cross-rate derivation: rates are inserted one pair
  and date at a time and looked up by the exact date.
- **Hedge accounting, derivatives and forward contracts**: the `fx_transactions` table holds spot conversions and transfers only.
- **Reversal of a revaluation in the next period**: a posted revaluation is not reversed; the next revaluation starts from the carrying
  amount that already includes it.
- **Revenue recognition on a contract** beyond milestone invoicing, retention, variations and budgets (Day 6; the contract tables are
  extended, not renamed).
- **Unallocated cash** on a receipt, as before.
- **Payroll and tax cash flows** in the liquidity forecast (Day 7 or never); the forecast is computed live and not stored.
- **Day 6 to Day 10 tables** as in 1.3.

- **PART 5.2 FX and treasury tables not built because the figures are computed live:** `fx_positions` (`engines/fx/positions.py` `calculate_fx_position`, from `ledger_entries`), `fx_realised_gains_losses` (`engines/fx/realised.py` `realised_fx_register`, from the 7100 ledger lines), `fx_scenarios` (none: no scenario or sensitivity feature is built), `currency_exposures` (`engines/treasury/exposure.py` `currency_exposure`), `treasury_accounts` (the Day 4 `bank_accounts`), `treasury_movements` (`fx_transactions`, `intercompany_transactions` and the bank-account ledger entries) and `liquidity_forecasts` (`engines/treasury/liquidity.py` `forecast_liquidity`, computed on request, never stored). A stored copy would be a second copy of the truth that can drift from the ledger.

### 11.14 Plan versus implementation (schema)

Where the code differs from `docs/architecture/day-05-plan.md`, the code is what this document and the dictionary describe:

- Columns and CHECKs beyond the plan's lists: the `rejector_not_preparer`, `approver_only_when_posted`, `posted_has_approver*` and
  `rejected_has_who_and_why` state CHECKs on the three workflow tables; `fx_revaluations` stores `journal_id` NOT NULL and the number
  format CHECKs; `contract_milestones.linked_by_user_id` and `linked_at` with a `link_complete` CHECK; `contracts.status` allows
  `completed` and `cancelled` although the application writes only `active`.
- All items of a revaluation are saved in `fx_revaluation_lines`, including those whose adjustment is zero (they have no journal
  line numbers); `fx_revaluations.items_count` counts only the items that have journal lines.
- The plan's `ck_..._approver` rule for the revaluation is two CHECKs (`approver_not_preparer` and `rejector_not_preparer`).
- The plan's trigger list ("revaluation lines insert-only; a posted revaluation, FX transaction or IC record is immutable; a posted
  revaluation's journal is posted; milestone link set once; exchange rates insert-only") is as built, with the additions of the
  settlement bank-account triggers, the party and bank-account insert checks and the no-delete triggers: 29 in all.

## 12. Day 6: project finance and retention (revision 0006)

Source: `backend/migrations/versions/0006_day6_project_finance.py`, `backend/app/models/project_finance.py` (and `projects.py`, `treasury.py`, `receivables.py`), `backend/app/engines/projects/`, `backend/app/engines/treasury/contracts.py`, `backend/app/engines/ar/invoices.py`, seed `backend/app/demo_data/{project_master,day6_access,validation_day6}.py`. Column-level detail is in `docs/database/data-dictionary.md`; the diagrams (9 and 10) are in `docs/database/erd.md`; the endpoints are in `API_SPECIFICATION.md` sections 19 to 21. **Every figure the project-finance tables hold is synthetic**, and the revenue figures are **illustrative cost-to-cost percentage of completion, not a full IFRS 15 implementation** (PART 8.5): the work-in-progress valuation and the onerous-contract provision are shown and stored for information, and **no journal is posted for either** on Day 6.

### 12.1 What Day 6 adds

| Part | Tables or columns | Role |
|---|---|---|
| Project master | `projects` (+5 columns) | Start date, planned completion date, client customer, project manager and a description. |
| Contract terms | `contracts` (+5 columns), `contract_milestones` (+1 column) | Billing basis (`milestones` or `applications`), retention rate, release-1 share, defects period, expected practical completion; an optional planned date on a milestone. |
| Release invoices | `customer_invoices` (+1 column) | `invoice_kind`: `standard` or `retention_release`. |
| Budget | `project_budgets`, `project_budget_lines` | The original budget by cost category. |
| Take-on | `project_take_ons`, `project_costs`, `project_revenue` | Job-cost history brought forward at go-live: a sub-ledger record, not a journal. |
| Variations | `project_variations` | Signed revenue and cost changes with an effective date. |
| Forecasts | `project_forecasts`, `project_forecast_lines` | The uncommitted estimate to complete by category, with a snapshot of the figures on approval. |
| Work in progress | `work_in_progress` | A stored period-end snapshot of a project's revenue figures. |
| Retention | `project_retention` | A release of retention on a certificate, tied to its release invoice. |

10 new tables, 38 new foreign keys (36 from the new tables, 2 on `projects`), 18 new indexes (all on the new tables; 5 of them partial unique), 73 net new CHECKs (67 on the new tables, 6 on the extended tables), 4 new UNIQUE constraints, 130 new columns (118 in the new tables, 12 added to existing ones) and 50 new triggers (44 on the new tables, 6 on `projects`, `customer_invoices` and `customer_invoice_lines`). At head the database has 69 tables including `alembic_version` (68 application tables), 899 columns, 273 foreign keys, 326 CHECKs, 75 UNIQUE constraints, 107 named indexes and 182 triggers. The tables the Day 6 plan names all exist; none is added beyond them. The plan's `project_phases`, `project_cost_allocations` and a `project_commitments` copy table are not built (12.12).

### 12.2 Money, signs and percentages

Money is integer minor units in the **company's functional currency** (the figures are stated in that currency on screen). Signed columns on Day 6: `project_variations.revenue_change_minor` and `cost_change_minor` (a change may be negative), `work_in_progress.contract_position_minor` (earned less billed: above zero a contract asset, "under-billed", below zero a contract liability, "over-billed") and `project_forecasts.actual_minor`, `eac_minor` and `revised_margin_minor` (the snapshot; a margin can be negative). Every other Day 6 amount is not negative or above zero (CHECK): `total_minor` of a budget and `release_minor` of a retention release are greater than zero; budget, forecast, take-on and WIP amounts are not negative. Percentages are text with two decimals (`retention_rate`, `retention_release_1_share`, `work_in_progress.percent_complete`) with the same GLOB format CHECK as the Day 5 milestone share, `HALF_UP` from exact fractions (`engines/projects/margin_math.py`, integers and `Fraction`; no float anywhere). Division by zero gives a null figure with a stated reason, never 0.

**The percentage-of-completion basis** (`CONVENTIONS.md` section 9, named as required): cost-to-cost input method. % complete = actual cost to date / estimate at completion (EAC), kept as an exact fraction and capped at 100 %; earned revenue = `HALF_UP(revised contract value x actual / EAC)` to the minor unit, and the displayed percentage is the same fraction rounded `HALF_UP` to two decimals. No cost is excluded from progress: wasted cost and uninstalled materials are not modelled. This is a demonstration of project profitability, not a complete revenue-recognition standard.

### 12.3 Changes to existing tables

Nothing is rebuilt. The migration uses `ALTER TABLE ... ADD COLUMN` (SQLite accepts a named column CHECK and REFERENCES there, so the value lists are real constraints, not emulating triggers), and every new column is NULL or defaulted, so a Day 5 row reads as Day 5:

| Table | New columns | Constraints |
|---|---|---|
| `projects` | `start_on`, `planned_completion_on`, `client_customer_id` (FK `customers`), `project_manager_user_id` (FK `users`), `description` | CHECK `completion_after_start`; triggers `client_insert` and `client_update` (the client is a customer of the project's company). |
| `contracts` | `billing_basis` (`milestones` default), `retention_rate` (`0.00`), `retention_release_1_share` (`50.00`), `defects_period_months` (12), `expected_completion_on` | CHECKs `billing_basis_values`, `retention_rate_format` (0 to 20), `retention_release_1_share_format` (above 0, below 100), `defects_period_range` (0 to 60). |
| `contract_milestones` | `planned_on` | none. |
| `customer_invoices` | `invoice_kind` (`standard` default) | CHECK `invoice_kind_values`; triggers `kind_fixed` (never changes), `release_shape` (a release invoice has no retention and a project) and, on `customer_invoice_lines`, `release_insert` and `release_update` (a release invoice has one line, number 1, on account 1110, with the invoice's project). |

Day 3 has no trigger or CHECK that refuses a customer invoice line on a non-income account, so nothing from Day 3 had to be relaxed for release invoices. The generic AR draft API refuses `retention_release` (422 `invoice_kind_not_allowed`, 409 `retention_release_locked`); only the retention workflow creates one. **The contract's `retention_rate` is a recorded term**: Day 6 does not apply it to invoices (each Day 3 customer invoice carries its own retention rate and holds it in 1110 as before); the retention that has actually been held is the ledger balance of 1110 for the contract's customer and project.

### 12.4 The shared workflow shape

Six tables are workflow records: `project_budgets`, `project_take_ons`, `project_variations`, `project_forecasts`, `work_in_progress` (statuses `pending_approval`, `approved`, `rejected`) and `project_retention` (`pending_approval`, `posted`, `rejected`: a release is posted by its approval). They share one pattern, enforced in the database by generated CHECKs and triggers:

- Inserted only as `pending_approval` (`insert_pending`, six triggers).
- The one UPDATE that moves a pending row to approved (or posted) or rejected is allowed; any later UPDATE or DELETE of a decided row is refused (`decided_no_update` and `decided_no_delete`, twelve triggers). So a decided record, and for a forecast its snapshot, is immutable.
- Segregation of duties as CHECKs on every table: `approver_not_preparer` and `rejector_not_preparer`; plus `approved_has_approver` (or `posted_has_approver`) and `approver_only_when_approved` (or `..._posted`), and `rejected_has_who_and_why` and `rejector_only_when_rejected`, because an approver CHECK passes while the approver is NULL.
- The lines of a budget, a forecast or a take-on (`project_budget_lines`, `project_forecast_lines`, `project_costs`, `project_revenue`) can be inserted, changed or deleted only while the parent is `pending_approval` (twelve triggers). The engine writes the header first and then its lines, so the header can be approved only when the lines are complete.

The engine owns the permission and the company (the new tables have no `company_id`: a record's company is its project's company). The API answers 403 `segregation_of_duties` when the preparer tries to decide their own record; the database refuses the same thing even to raw SQL.

### 12.5 The tables

- **`project_budgets` and `project_budget_lines`.** One live (pending or approved) original budget per project: partial unique (`project_id`, `budget_type` WHERE `status <> 'rejected'`). `budget_type` allows only `original`. Total greater than zero (CHECK); the trigger `total_matches_lines` refuses an approval where the total differs from the sum of the lines, which is a check made at the decision so the insert order (header, then lines) is not constrained. Lines are by cost category (materials, subcontract, labour, plant_and_preliminaries, other, contingency), UNIQUE (`budget_id`, `category`), amount not negative. **Current budget** is not stored: it is the original budget plus the cost change of approved variations whose effective date is on or before the as-at date, computed on read (a variation's cost change is not split by category).
- **`project_take_ons`, `project_costs` and `project_revenue`** (lead decision D1). A project's pre-go-live job-cost history is entered as a take-on dated in a **closed period** of the project's company (triggers on insert and on a change of date or project), and is a **sub-ledger record, not a journal**: it posts nothing, and every screen says "Brought forward at go-live (30 Sep 2026) - not posted to this ledger" (the server's label, `LABEL` in `engines/projects/take_on.py`, which the UI renders as it receives it). The reason is that the ledger starts with the Day 4 opening-balance journal at 30 September 2026, whose income and expense accounts are already closed to retained earnings; posting a project's history into October would change the October bar figures. One live take-on per project (partial unique). `project_costs` holds one row per category (no contingency: CHECK) and `project_revenue` the billed-to-date amount (kind `billed`); both carry the take-on's project (four triggers keep them equal).
- **`project_variations`.** `variation_number` is `VO-{project code}-{NNN}` (CHECK on the shape, UNIQUE; triggers check the project code, and the engine numbers it per project). At least one of the revenue and cost changes is not zero (CHECK). `contract_id` is nullable and, when set, belongs to the variation's project (triggers). Only an approved variation whose effective date is on or before the as-at date changes the revised contract value and the current budget; a pending one changes nothing and is shown as "Not approved - not in the forecast".
- **`project_forecasts` and `project_forecast_lines`.** A forecast is the uncommitted estimate to complete by category at a forecast date (contingency allowed); several may exist per project (an index, not a UNIQUE). The five snapshot columns are NULL until the approval writes them in the same UPDATE that sets `approved` (the row is frozen afterwards), and CHECK `approved_has_snapshot` requires all five when approved: this is the forecast history. The latest approved forecast dated on or before the as-at date gives a project's uncommitted estimate; none gives 0, and the screens say so.
- **`work_in_progress`.** A stored snapshot of a project's figures at a period end (contract value, actual, EAC, % complete, earned revenue, billed, contract position, onerous provision). CHECKs: the amounts are not negative; `contract_position_minor = earned_revenue_minor - billed_minor`; `percent_complete` is two-decimal text between 0 and 100 or NULL. The trigger `period_matches_project` requires the period to be a period of the project's company that contains the valuation date. One live valuation per project and period (partial unique). **`journal_id` is always NULL on Day 6**: a WIP valuation posts no journal (the bar's only WIP journal, H-J4, belongs to a later day). That the period is open or closed (not future) is an engine rule.
- **`project_retention`.** A release on a `practical_completion` or `making_good_defects` certificate: certificate number and date, `held_before_minor` (the retention held at the certificate date when prepared; approval recomputes it and refuses a change, `retention_stale`), `release_minor` (greater than zero and not above the held amount: CHECK), the manual `release_invoice_number` (Day 3 `INV` rules; unique among live releases) and `customer_invoice_id` (nullable and UNIQUE until posted). One live release per contract and certificate type (partial unique). Triggers: `contract_matches` (the customer and project are the contract's) and `posted_needs_release_invoice` (a release can be `posted` only against an **approved** `retention_release` invoice of the contract's company with the same customer, project, gross amount, number and date as the release). The release invoice's journal (source `ar_invoice`; Dr 1100 / Cr 1110, GL date the certificate date) is written by the Day 3 invoice engine, so **no new journal source exists**; its receipt uses the Day 3 receipt flow unchanged.

### 12.6 What is computed on read, and what is deliberately not stored

Nothing about a project's cost or revenue is stored where it could drift from the ledger or the sub-ledgers. Computed on read, per project and as-at date (`engines/projects/`):

- **Actual cost to date** = the approved take-on's cost (take-on date on or before the as-at date) plus **posted** ledger entries that carry the project on an account of type `cost_of_sales` or `expense`, GL date on or before the as-at date (reversals net; accounts of type `finance`, the FX gains and losses, are never project cost). Each line is traceable: a take-on line to its take-on, a ledger line to its journal number and line. The cost categories are fixed by account code: materials 5100; subcontract 5200; labour 6000, 6010, 6020, 6100, 6110; plant and preliminaries 6300, 6700, 6800; other = every other cost-of-sales or expense account; contingency exists in budgets and forecasts only.
- **Open commitments** = for each **approved** purchase order (order date on or before the as-at date) line carrying the project, the line amount less the approved supplier-invoice lines matched to it with an invoice date on or before the as-at date, never below 0, converted at the as-at rate when the order is in another currency (a missing rate lists the line with its reason and leaves it out of the totals). Commitments come from the Day 3 purchase-order tables: **there is no copy table**. **Actual and committed are never mixed** (PART 8.5): committed cost is not in the ledger, and "actual + committed" is shown only as a labelled sum.
- **Estimate at completion, cost to complete and margin**: EAC = actual + committed + uncommitted (the latest approved forecast); ETC = EAC - actual; forecast overrun = EAC - original budget; revised margin = revised contract value - EAC; the overrun flag is actual + committed above the original budget; the onerous provision is max(0, EAC - revised contract value), **display only and not posted**.
- **Billed to date** = the approved take-on's billed amount plus the functional gross of approved **standard** customer invoice lines carrying the project (a `retention_release` invoice is not billing). Ledger revenue (4000 with the project) is shown separately.
- **Retention held** = the signed 1110 ledger entries for the contract's customer and project, GL date on or before the as-at date. Exactly one active contract per customer and project is required for a retention action (409 `retention_contract_ambiguous` otherwise), because the ledger carries a customer and a project, not a contract. The retention schedule's tranches and the amount **due after more than one year** (the disclosure) are computed from the held balance, the contract's terms and the releases.

These figures reproduce the frozen bar's scenario F and scenario C releases exactly; they are asserted from the YAML at run time by the Day 6 tests, not copied into code.

### 12.7 Segregation of duties in the database

| Table | CHECKs | Rule |
|---|---|---|
| `project_budgets`, `project_take_ons`, `project_variations`, `project_forecasts`, `work_in_progress` | `approver_not_preparer`, `rejector_not_preparer`, `approved_has_approver`, `approver_only_when_approved`, `rejected_has_who_and_why`, `rejector_only_when_rejected` | the approver and the rejecter are not the preparer; approved needs an approver and a time and only approved has them; rejected needs who, when and why and only rejected has them |
| `project_retention` | `approver_not_preparer`, `rejector_not_preparer`, `posted_has_approver`, `approver_only_when_posted`, `rejected_has_who_and_why`, `rejector_only_when_rejected`, `posted_has_invoice` | as above, with `posted` in place of `approved`, and a posted release has its release invoice |
| `journal_headers` | `approver_not_preparer`, `approved_has_distinct_approver` (Day 3) | covers the release invoice's journal; the retention engine passes the release's preparer and approver to the invoice, so the invoice's own approver is the release's approver |

Not enforced by the database, only by the engine and the API: that the user holds the permission in the record's company (`projects.finance.approve` for every approval or rejection, and the matching `.prepare` permission to create), and the 403 `segregation_of_duties` answer when the preparer tries to decide.

### 12.8 The 50 Day 6 triggers

The full list, with the event, the condition and the message of each, is in `docs/database/data-dictionary.md` ("Day 6 triggers: project finance"). By group:

| Group | Count | Enforces |
|---|---|---|
| Inserted pending | 6 | Budgets, take-ons, variations, forecasts, WIP valuations and retention releases are created `pending_approval`. |
| Decided rows frozen | 12 | A decided record cannot be updated or deleted (`decided_no_update`, `decided_no_delete`). |
| Lines of a pending parent | 12 | Budget lines, forecast lines, take-on costs and take-on revenue can be inserted, updated and deleted only while the parent is pending. |
| Budget total | 1 | The total equals the sum of the lines when the budget is approved. |
| Take-on | 6 | The date is in a closed period of the project's company (insert and update); a cost or revenue row carries the take-on's project (insert and update on each of the two tables). |
| Variations | 4 | The number is `VO-{project code}-{NNN}` and the contract belongs to the project (insert and update each). |
| Work in progress | 1 | The period is the project company's and contains the valuation date. |
| Retention releases | 2 | The customer and project are the contract's; a release is posted only against its approved release invoice. |
| Projects | 2 | The client is a customer of the project's company (insert and update). |
| Release invoices | 4 | The invoice kind never changes; a release invoice has no retention and a project (`customer_invoices`); its one line is line 1 on 1110 with the invoice's project (`customer_invoice_lines`, insert and update). |

The 132 earlier triggers are unchanged (no table is rebuilt).

### 12.9 Migration 0006: upgrade and downgrade behaviour

`upgrade()` opens one transaction with foreign-key checks deferred to commit, then `ALTER TABLE ... ADD COLUMN` for the 12 added columns, the ten `CREATE TABLE` statements (frozen text in the migration, not compiled from the models at run time), the 18 indexes and the 50 triggers.

- **Upgrade of a database that holds data.** A populated Day 5 database (posted journals, contracts, invoices, receipts, a revaluation) upgrades with every row, index and Day 1 to Day 5 trigger kept, and every existing contract reads as `milestones` with retention `0.00`, release share `50.00`, defects period 12 months and no expected completion (`test_d6_schema.py::test_a_populated_day5_database_upgrades_keeping_every_row_index_and_trigger`, `::test_existing_rows_read_as_day5_after_the_upgrade`, `::test_the_day1_to_day5_triggers_still_work_after_the_upgrade`).
- **`downgrade()` refuses, changing nothing** (`RuntimeError`, "Cannot downgrade 0006_day6_project_finance to 0005_day5_fx_treasury ... Restore a Day 5 backup instead."), when any of these exist: a row in any of the ten new tables (named with counts), a contract with non-default Day 6 terms, a milestone with a planned date, or a `retention_release` invoice (`test_downgrade_refuses_when_a_day6_table_holds_a_row`, `test_downgrade_refuses_each_kind_of_day6_contract_term`, `test_downgrade_refuses_a_milestone_with_a_planned_date`, `test_downgrade_refuses_a_retention_release_invoice`). The project master columns do not block it: they are demonstration master data written by the seed, not a Day 6 record, and are dropped with their values (`test_downgrade_keeps_default_contracts_and_drops_project_master_columns`).
- **Otherwise** it drops the 50 triggers, drops the ten tables (children first) and rebuilds `customer_invoices`, `contract_milestones`, `contracts` and `projects` without the added columns (rows copied by id, every index and trigger read from `sqlite_master` and recreated verbatim), so the 0005 schema returns exactly and upgrade after downgrade works (`::test_the_downgrade_restores_the_0005_schema_and_rows_exactly_and_can_go_up_again`, `::test_the_empty_database_round_trips_exactly`). As on Day 3 to Day 5, downgrade is a development convenience, not a rollback for a database in use: there is no backup procedure (section 7).
- Tests: `backend/tests/test_d6_schema.py` (migration, CHECKs, triggers, constraints of each table) and the older migration-head and trigger-count pins.

### 12.10 What the seed does and does not load

Seed version `day06.1` adds the 8 Day 6 permissions and their 22 role grants (judged per company; `projects.finance.read`, `projects.budgets.prepare`, `projects.take_on.prepare`, `projects.forecasts.prepare`, `projects.variations.prepare`, `projects.wip.prepare`, `projects.retention.prepare`, `projects.finance.approve`) and the **project master data of all 12 projects** (start and planned completion dates, client customer, project manager and a one-sentence description: deterministic **demonstration values**, not bar figures). It loads **no** row into the ten new tables, **no** contract, **no** purchase order and no journal: the ledger stays empty. The bar journeys create the BTH budget, take-on, purchase orders, forecast and valuation and the TIU contract and retention releases through the application. The Day 6 data-quality checks (`validation_day6.py`) run on the master data and report NOT APPLICABLE on a fresh seed where they need transactions (never a PASS on empty data).

### 12.11 Scenario F and scenario C: where the history lives

Scenario F's BTH contract dates from 2024 and its cost and billing were posted in closed financial years that are not in this ledger, so they are **not** posted to the MCUK October ledger (that would break scenario H, whose closing trial balance is a bar figure). They enter as an approved **take-on** dated on or before 30 September 2026 (12.5), and the 24 figures of scenario F come from the take-on, the BTH purchase orders (open commitments), an approved original budget, the registered contract and an approved forecast at 31 October 2026. The engine's equivalence test builds the same figures from the ledger alone, with no take-on, in an isolated database. Scenario F has no journal. Scenario C's release 1 (C-J3) is posted through the retention workflow in an open period; releases 2 and their receipts fall in future periods and are exercised in isolated databases whose periods are opened by the test helper, never in the shared demonstration database (see the Day 6 plan, decision D2).

### 12.12 Not built on Day 6

- **A WIP journal and an onerous-contract provision journal.** The valuation and the provision are computed, stored (valuation only) and shown; nothing is posted. The bar's WIP journal (H-J4) belongs to a later day.
- **Full revenue recognition.** Only the cost-to-cost method, with no exclusion of wasted cost or uninstalled materials, no output or milestone method, no variable consideration or contract modification accounting. Not a full IFRS 15 implementation.
- **Project phases and cost allocation.** `project_phases` and `project_cost_allocations` (PART 5.2) are not built: there is no work breakdown structure and no allocation of overhead or payroll to a project beyond the project dimension on a journal line (payroll is Day 7).
- **A stored commitments table.** `project_commitments` is not built: commitments are read live from the Day 3 purchase orders (a stored copy would be a second copy of the truth).
- **Subcontract applications, certificates of payment and pay-less notices** on the supplier side; **interim payment applications on the customer side** beyond the ordinary customer invoice; **retention on the supplier side** (payables retention); **advance payments and bonds**.
- **Cost-to-complete by category for approved variations** (a variation's cost change moves the current budget in total only) and **a budget revision workflow** beyond variations (only the original budget is stored; an approved budget cannot be edited).
- **Foreign-currency retention.** A release is refused when the contract is not in the company's functional currency (422 `retention_currency_unsupported`): the held balance is a functional-currency ledger figure.
- **Application of the contract's retention rate to invoices** (12.3), and several active contracts for one customer and project (retention actions refuse with 409 `retention_contract_ambiguous`).
- **Day 7 to Day 10 tables** as in 1.3.

### 12.13 Plan versus implementation (schema)

Where the code differs from `docs/architecture/day-06-plan.md`, the code is what this document and the dictionary describe:

- Columns, CHECKs and triggers beyond the plan's lists: `rejector_not_preparer`, `approved_has_approver`, `approver_only_when_approved`, `rejected_has_who_and_why` and `rejector_only_when_rejected` on every workflow table; the `project_retention` CHECKs `release_within_held`, `posted_has_invoice`, `certificate_not_blank` and `invoice_not_blank`; the partial unique index on `project_retention.release_invoice_number`; the `work_in_progress` CHECKs for non-negative amounts, the percentage format and `position_equals_earned_less_billed`; the forecast CHECKs `approved_has_snapshot` and `snapshot_non_negative`; the trigger `total_matches_lines` and the project, variation and contract-match triggers; and the `projects` CHECK `completion_after_start`.
- The plan's list of triggers ("approved/posted records immutable; lines of an approved budget/forecast/take-on frozen; take-on date in a closed period; SoD CHECKs; no deletes of approved rows") is as built, with the additions above: 50 triggers in all.
- The plan lists `project_costs.category` and `project_revenue.kind`; `project_costs` allows five categories (no contingency) and `project_revenue` only `billed`. `project_take_ons` gets a `reference` (not blank).
- `work_in_progress.percent_complete` is nullable text (the engine refuses a valuation whose EAC is zero rather than storing a null percentage), and `project_forecasts` has no `unique` on the forecast date: several forecasts may share a project.
- The plan's "`contracts` + `billing_basis` ... `defects_period_months` int (0-60) default 12" is built as a `NOT NULL DEFAULT '12'` integer column (SQLite stores the default text `'12'`); the same default appears in the data dictionary as `'12'`.

## 13. Day 7: workforce finance (revision 0007)

Source: `backend/migrations/versions/0007_day7_workforce_finance.py`, `backend/app/models/{workforce,payroll,expenses,requisitions}.py` (and `ledger.py`, `procurement.py`), `backend/app/engines/payroll/`, `backend/app/engines/expenses/`, `backend/app/engines/ap/requisitions.py`, `backend/app/engines/contractors/cost_flow.py`, `backend/app/engines/ledger/` (the new sources and the employee counterparty), seed `backend/app/demo_data/{employees,payroll,expenses,day7_access,validation_day7}.py`. Column-level detail is in `docs/database/data-dictionary.md`; the diagrams (11 to 14) are in `docs/database/erd.md`; the endpoints are in `API_SPECIFICATION.md` sections 22 to 24. **Every figure the workforce tables hold is synthetic, and the payroll rules are illustrative, not HMRC**: the stored rule set carries the warning "Statutory payroll is outside the validated scope of this demonstration. The tax, NIC and pension rules are illustrative flat rules, not HMRC tax tables." (`payroll_rule_sets.scope_warning`, returned verbatim on every payroll screen that shows a figure). The cost allocation of payroll to cost centres and projects is a **memo, not posted to the ledger**, and 247 of the 250 seeded employees are **not processed in the demo**.

### 13.1 What Day 7 adds

| Part | Tables or columns | Role |
|---|---|---|
| Employees | `employees`, `employee_salaries`, `employee_pay_elements`, `employee_loans`, `employee_cost_allocations` | Employee master data, insert-only salary history, standard allowances and post-tax deductions, loans, and the memo allocation shares. |
| Payroll | `payroll_rule_sets`, `payroll_runs`, `payroll_employees`, `payroll_components`, `payroll_cost_allocations` | The stored illustrative rule set, the run workflow, the run's membership and overtime inputs, the payslip lines (deductions folded in) and the memo allocation of the run. |
| Expenses | `expense_categories`, `expense_reports`, `expense_lines`, `expense_approvals`, `expense_reimbursement_batches` | Claim categories with illustrative limits, the claim with its two approvals, its lines, the decision records and the reimbursement batch. |
| Requisitions | `purchase_requisitions`, `purchase_requisition_lines`, `purchase_orders` (+1 column) | An employee's request, approved by a budget holder and converted into a Day 3 draft purchase order. |
| Ledger | `journal_headers`, `journal_lines`, `ledger_entries` (rebuilt) | Three new sources (`payroll`, `expense_claim`, `expense_reimbursement`) and the `employee` counterparty type; four triggers make 2240 the employee control account. |
| Chart (seed) | four accounts | `2240` Employee expenses payable; `6200` Travel and subsistence, `6210` Mileage and `6220` Tools, PPE and site sundries. |

There are 17 new tables (85 application tables and `alembic_version` at head: 86 tables, 1,113 columns, 341 foreign keys, 422 CHECK constraints, 92 UNIQUE constraints, 136 named indexes and 268 triggers). The plan's `timesheet_approvals` is **not** built: Day 3's timesheet row already holds the decision and the approver, and the cost-flow view reads it (13.12).

### 13.2 Money, units and percentages

Money is integer minor units in the **company's functional currency** (a Day 7 expense claim is in the company's currency only; multi-currency claims are not built). Overtime hours are **centi-hours** (`overtime_hours_centi`, a whole number of hundredths of an hour), mileage is **centi-miles**, requisition quantities are **centi-units**, all integers. Percentages and shares are **text with two decimals** (a CHECK on the shape and the range): the five payroll percentages (up to 2 dp, 0 to 100), the `overtime_multiplier` (positive decimal text) and the allocation `share` (above 0, at most 100.00). Nothing is a float in the database or the engines. Every payslip component is computed per employee and rounded once `HALF_UP` to the minor unit; a rounded component feeds later components at its rounded value (`CONVENTIONS.md` section 3): the exact-half case (EMP-UK-0103's employee pension, 125.875 to 125.88) and the chaining case (income tax from the rounded pension) are asserted from the bar by the Day 7 tests.

### 13.3 Changes to existing tables

`journal_headers`, `journal_lines` and `ledger_entries` are rebuilt the Day 3 to Day 5 way (SQLite cannot alter a CHECK in place): every index and every trigger is read from `sqlite_master` and recreated verbatim, so no earlier ledger rule changes. `purchase_orders` gains one column with `ALTER TABLE ... ADD COLUMN`.

| Table | Change | Constraints |
|---|---|---|
| `journal_headers` | `source` CHECK also allows `payroll`, `expense_claim`, `expense_reimbursement` | CHECK `source_values`; the series are `PY` (payroll) and `EX` (both expense sources) in `engines/ledger/subledger.py`. The three sources are posted only by their engines and cannot be reversed manually (409 `subledger_journal`). |
| `journal_lines`, `ledger_entries` | `counterparty_type` CHECK also allows `employee` | The counterparty code is the employee number (`EMP-{CC}-{NNNN}`); no foreign key, as for every counterparty type: the ledger engine validates it against `employees` of the journal's company (`check_counterparty`), and an employee row referenced by a ledger entry cannot be deleted (trigger). |
| `journal_lines`, `ledger_entries` | four triggers `trg_{journal_lines,ledger_entries}_employee_control_{insert,update}` | **The 2240 rule.** `chart_of_accounts.control_type` allows only `customer` and `supplier` (CHECK) and the chart table is not rebuilt on Day 7, so 2240 has `control_type` NULL; these triggers require every line on 2240 to carry counterparty type `employee` and a code, and refuse `employee` on any account other than 2240 and 1190. The accounts are seed data, so the triggers look the code up in `chart_of_accounts`. |
| `purchase_orders` | `requisition_id` (FK `purchase_requisitions`, NULL) | Unique index `uq_purchase_orders_requisition_id` (at most one order per requisition; NULLs are distinct); triggers `requisition_insert` (the requisition must be approved or converted and of the order's company) and `requisition_fixed` (the link never changes). A Day 6 commitment is an approved order line, so a requisition becomes a commitment only through its approved order. |

### 13.4 The tables

- **`employees`.** `employee_number` is `EMP-{CC}-{NNNN}` (CHECK, UNIQUE across companies); name, title, department and cost centre; `employment_type` (`permanent`, `fixed_term`); `pay_group`; start and leave dates (a leaver needs a leave date, CHECK); `line_manager_employee_id` (a self-reference; an employee of the same company and not themself); `user_id` (UNIQUE, so one user is one employee: the self-service link for claims and payslips). Triggers keep the cost centre and manager in the employee's company, fix the company and number for life, and refuse a delete when the ledger carries the employee. **Pay is not on this table**: salary is the dated, insert-only history `employee_salaries` (UNIQUE (`employee_id`, `effective_from`), amount above 0; triggers refuse every UPDATE and DELETE; a change is a new row, audited). The payroll engine reads the salary in force on the period end.
- **`employee_pay_elements` and `employee_loans`.** A standard monthly allowance (account 6020) or post-tax deduction (account 1190 or a 2xxx account), CHECKed and trigger-checked; a deduction may repay a loan of the same employee. A loan has a balance brought forward and a date; **the balance is computed on read** (brought forward less repayments from approved and paid runs) and reconciled to account 1190 (difference shown, 0 for the bar data). Scenario H's opening 1190 (£1,650.00, EMP-UK-0047's season-ticket loan) is the take-on balance; its repayment of £150.00 is scenario G's `other_deductions_minor`.
- **`employee_cost_allocations`.** Memo shares of an employee's cost to a cost centre and optionally a project, per effective date. The database refuses shares that add up to more than 100.00 (triggers on insert and update); the engine requires exactly 100.00 when a run is calculated (422 `allocation_shares_invalid`) and treats an employee with no shares as 100.00 % to their own cost centre. The cost centre and project are in the employee's company (triggers).
- **`payroll_rule_sets`.** `UK-ILLUSTRATIVE-2026`: hours divisor, overtime multiplier, five percentages and three thresholds, `is_illustrative = 1` (CHECK) and the scope warning. A rule set that a run uses is immutable (update and delete triggers). The seeded values equal scenario G's `inputs.illustrative_rules` (asserted from the YAML at run time by `test_d7_bar_g.py::test_stored_rule_set_equals_the_yaml` and `test_api_d7_bar.py::test_the_stored_rule_set_equals_the_yaml_rules`); the engines read this row, never constants.
- **`payroll_runs`, `payroll_employees`, `payroll_components`, `payroll_cost_allocations`.** One live run per company, pay group and period (partial unique index `uq_payroll_runs_company_id_pay_group_period_id_live` WHERE `status <> 'rejected'`). The status chain is draft, calculated, pending_approval, approved, paid; **a rejected run keeps who, when and why and is moved back to `draft` in the same transaction** (the CHECK `rejected_has_who_and_why` is satisfied while it passes through `rejected`), so the row does not stay `rejected`. `journal_id` (G-J1 shape) and `net_pay_journal_id` (G-J2 shape) are UNIQUE nullable foreign keys to `journal_headers`: a journal belongs to at most one run, so a second adoption of the same journal is impossible by the database, not only by the engine. `net_pay_mode` is `posted` (the run posted G-J2, source `payroll`) or `adopted` (an existing journal, Day 4's L5 in the shared demonstration database, was linked; nothing was posted), set exactly when the link is set (CHECK). Totals are stored when the run is calculated and frozen from submission; approved and paid runs are frozen except for the net-pay link and the paid step; a delete is refused once a run is pending approval or later; the approval needs a posted `payroll` journal of the company (trigger). Deductions are folded into `payroll_components` (one row per run, employee and component key, the twelve scenario-G keys), not a separate `payroll_deductions` table.
- **`expense_categories`, `expense_reports`, `expense_lines`, `expense_approvals`.** A category maps to an expense or cost-of-sales account (triggers) and carries an illustrative per-item, per-day or per-mile limit and, for mileage, an illustrative rate; the mileage rate exists exactly for `per = 'mile'` (CHECK). A claim is `EXP-{CC}-{YYYY}-{NNNN}` with the claimant's linked user (`claimant_user_id`, the employee's `user_id`) and three different people on its approvals (13.7). A line over its limit sets `over_policy` and needs a justification (CHECK). `expense_approvals` is insert-only (UPDATE and DELETE are refused by trigger). **Finance approval posts** Dr the category's expense account per line (with the line's project and cost centre) and one Cr 2240 with counterparty type `employee`; the claim carries the journal in `journal_id` (UNIQUE) and a trigger refuses `approved` without a posted `expense_claim` journal of the company.
- **`expense_reimbursement_batches`.** Approved unpaid claims of one company paid from one bank account on a payment date (the demonstration uses `BA-UK-GBP-02`, GL 1011). Inserted `pending_approval`; the total equals the claims at approval (trigger); approval posts Dr 2240 per claim (counterparty the employee) / Cr the bank GL account and the claims become paid (a trigger refuses `paid` without an approved batch). A decided batch is frozen and never deleted.
- **`purchase_requisitions` and `purchase_requisition_lines`.** `REQ-{CC}-{YYYY}-{NNNN}`; a requisition is inserted as a draft, lines change only while it is a draft, `total_minor` equals the lines at submission (trigger), the line amount follows the Day 3 order-line rule (`quantity_centi x unit_price_minor / 100`, rounded half up, CHECK), and the line's project and suggested supplier belong to the requisition's company. An approved requisition can only become `converted`; a pending one can only be approved, rejected or cancelled; a delete is refused unless it is a draft or cancelled.

### 13.5 What is computed on read, and what is deliberately not stored

- **Payslips and the payroll journal lines are derived from stored components**, not stored twice: the journal preview is built from `payroll_components` and the pay elements by `prepare_payroll_journal`; the posted journal is the ledger's record. The `figures` of a run (PAYE and NIC payable, pension payable, net wages payable after payment) are ledger balances at the as-at date, read live.
- **Loan balances, 2210/2220/2230/1190/2240 sub-ledger balances and their differences from the ledger** are computed on read (`engines/payroll/liabilities.py`, `loans.py`, `engines/expenses/balances.py`); nothing is a stored balance that could drift.
- **The memo allocation of a run** is stored in `payroll_cost_allocations` (it is a snapshot of the shares in force at the calculation), labelled "Memo allocation - not posted to the ledger; not in project actual cost" and never in a journal. Its lines tie to the run's employer cost to the minor unit (HALF_UP per share, the residue to the largest share).
- **The timesheet cost flow (scenario B) is a read-only view**, not a table: `engines/contractors/cost_flow.py` reads the Day 3 timesheet, its self-billed invoice, the journals B-J1 and B-J2, the Day 6 project actual-cost line (through `calculate_project_actuals`) and the payment, and reconciles approved hours x rate = self-bill total = the 5200 line = project cost from this timesheet = amount paid. The disputed hours exist nowhere in the books: they are shown as a contingent liability, disclosed and not provided (IAS 37.86, wording from `scenario-B.md`).

### 13.6 The journals Day 7 posts

| Journal | Source | Shape | Dimensions |
|---|---|---|---|
| Payroll run (G-J1) | `payroll` | Dr 6000 salaries, 6010 overtime, 6020 allowances, 6100 employer NIC, 6110 employer pension; Cr 2210 PAYE and NIC payable, 2220 pension payable, 1190 employee loans (post-tax deduction accounts by code), 2230 net wages payable; zero lines omitted, aggregated by account, total Dr = total Cr = total employer cost | **none** (scenario G): no project, cost centre or counterparty |
| Net pay (G-J2) | `payroll` (posted) or `manual` (adopted L5) | Dr 2230 / Cr the bank account's GL account (1010), dated the pay date, reference the run number | none; the `bank_ref` on the 1010 line comes only from a bank match (BT-1007 on L5, from Day 4) |
| Expense claim | `expense_claim` | Dr the category account per line, one Cr 2240 | project and cost centre on each Dr line; employee counterparty on the Cr line |
| Reimbursement | `expense_reimbursement` | Dr 2240 per claim, one Cr bank GL account | employee counterparty on each Dr line |

Costs that reach a Day 6 project's actual cost do so **through the ledger**: approved expense claim lines with a project (the category comes from the account, the Day 6 rule) and contractor self-bills (scenario B's 5200 line with project LCT, posted on Day 3). **Payroll does not**: G-J1 has no project dimension, and `CONVENTIONS.md` section 9 presents LCT site staff pay in overheads. The memo allocation is the management view of payroll by cost centre and project, and it never changes a Day 6 figure (`test_api_d7_bar.py::test_payroll_cost_is_not_in_project_actual_cost`, `::test_day_6_f_and_c_figures_are_unchanged`).

### 13.7 Segregation of duties in the database

| Table | CHECKs and triggers | Rule |
|---|---|---|
| `payroll_runs` | CHECK `approver_not_preparer`, `approved_has_approver_and_journal`, `rejected_has_who_and_why`, `adopted_has_adopter`, `adopter_only_when_adopted` | the approver is not the preparer; approved and paid need an approver, a time and the posted journal; a rejection and an adoption record who and when |
| `expense_reports` | CHECK `manager_not_claimant`, `finance_not_claimant`, `finance_not_manager`, `manager_approved_has_approver`, `approved_has_approver_and_journal` | claimant, manager approver and finance approver are three different users (a CHECK passes while a column is NULL, so each is paired with a `..._has_approver` CHECK) |
| `expense_approvals` | triggers `not_claimant`, `finance_not_manager`, `no_update`, `no_delete` | the decider is not the claimant, a finance decision is not by the manager approver of the same claim, and decisions are insert-only (the claimant is known only through the employee, hence a trigger) |
| `expense_reimbursement_batches` | CHECK `approver_not_preparer`, `approved_has_approver_and_journal`, `approver_only_when_approved` | the approver is not the preparer |
| `purchase_requisitions` | CHECK `approver_not_requester`, `approved_has_approver`, `rejected_has_who_and_why` | the approver is not the requester |

Not enforced by the database, only by the engine and the API: that the user holds the permission in the record's company (13 Day 7 permissions, `API_SPECIFICATION.md` 22.2); that the approver of a batch is not a claimant in it; that an employee with the role `EMPLOYEE` sees only their own claims and payslips; that salaries and payslips are visible only to the holders of `payroll.read` and the employee themself; and the 403 `segregation_of_duties` answer.

### 13.8 The 86 Day 7 triggers

The full list, with the event, the condition and the message of each, is in `docs/database/data-dictionary.md` ("Day 7 triggers: workforce finance"). By group:

| Group | Count | Enforces |
|---|---|---|
| Employees | 6 | Cost centre and line manager in the employee's company (insert and update each); company and number fixed; no delete with ledger entries. |
| Salary history | 2 | Insert-only. |
| Pay elements | 4 | Allowance on 6020, deduction on 1190 or a 2xxx account; a loan of the same employee (insert and update each). |
| Allocation shares | 4 | Cost centre and project in the company; shares not above 100.00 (insert and update each). |
| Payroll runs | 10 | Inserted as a draft; legal status steps; pending, approved and paid runs frozen; no delete once pending; approval needs the posted `payroll` journal; the net-pay journal is posted in the company; period contains the GL date; bank account and rule set in the company. |
| Run inputs, payslip components, run allocations | 12 | Change only while the run is draft or calculated; the employee is in the run and in its pay group. |
| Rule sets | 2 | A used rule set cannot be changed or deleted. |
| Expense categories | 2 | The account is an expense or cost-of-sales account. |
| Expense claims | 12 | Inserted as a draft; legal status steps; frozen when submitted, approved and paid; total equals the lines; approval needs the posted `expense_claim` journal; the batch is of the company; paid needs an approved batch; identity fixed; the claimant is the employee's linked user. |
| Expense lines | 5 | Change only while the claim is a draft; dimensions in the claim's company. |
| Expense approvals | 4 | Insert-only; the claimant and the manager approver cannot decide. |
| Reimbursement batches | 6 | Inserted pending; total equals the claims; approval needs the posted `expense_reimbursement` journal; decided batches frozen; bank account in the company. |
| Requisitions and lines | 11 | Inserted as a draft; legal status steps; frozen when pending or decided; total equals the lines; lines change only while a draft; project and supplier in the company. |
| Purchase orders | 2 | The requisition is approved and of the company; the link never changes. |
| The 2240 rule | 4 | Insert and update on `journal_lines` and `ledger_entries`. |

The 182 earlier triggers are unchanged: the three rebuilt ledger tables' 11 triggers are dropped and recreated verbatim (`test_d7_schema.py::test_the_earlier_ledger_triggers_still_work_after_the_upgrade`, `::test_the_trigger_set_grows_by_exactly_the_day7_triggers`).

### 13.9 Migration 0007: upgrade and downgrade behaviour

`upgrade()` opens one transaction with foreign-key checks deferred to commit, rebuilds the three ledger tables (frozen text, indexes and triggers read from `sqlite_master`), adds the `purchase_orders` column and its index, then creates the 17 tables (frozen text in the migration, not compiled from the models at run time), their 29 named indexes and the 86 triggers.

- **Upgrade of a database that holds data.** A populated Day 6 database (posted journals, contracts, invoices, receipts, a project take-on) upgrades with every row, index and Day 1 to Day 6 trigger kept (`test_d7_schema.py::test_a_populated_day6_database_upgrades_keeping_every_row_index_and_trigger`, `::test_the_earlier_ledger_triggers_still_work_after_the_upgrade`).
- **`downgrade()` refuses, changing nothing** (`RuntimeError`, "Cannot downgrade 0007_day7_workforce_finance to 0006_day6_project_finance ... Restore a Day 6 backup instead."), when any of these exist: a row in any of the 17 new tables (named with counts), a journal with a Day 7 source, a journal line or ledger entry with counterparty type `employee`, or a purchase order that came from a requisition (`::test_downgrade_refuses_when_a_day7_table_holds_a_row`, `::test_downgrade_refuses_a_journal_with_a_day7_source`, `::test_downgrade_refuses_a_purchase_order_from_a_requisition`).
- **Otherwise** it drops the 86 triggers, drops the 17 tables (children first), rebuilds `purchase_orders` without the column and the three ledger tables with the 0006 CHECKs, so the 0006 schema returns exactly and upgrade after downgrade works (`::test_the_downgrade_restores_the_0006_schema_and_rows_exactly_and_can_go_up_again`, `::test_the_empty_database_round_trips_exactly`). As on Day 3 to Day 6, downgrade is a development convenience, not a rollback for a database in use: there is no backup procedure (section 7).
- Tests: `backend/tests/test_d7_schema.py` (migration, CHECKs, triggers, constraints of each table; `::test_head_is_0007_with_the_day7_table_and_trigger_counts` pins 86 tables and 268 triggers) and the older migration-head and trigger-count pins.

### 13.10 What the seed does and does not load

Seed version `day07.1` loads: **250 employees** (EMP-UK-0012, EMP-UK-0047 and EMP-UK-0103, the scenario-G employees on pay group `UK-MONTHLY-DEMO`, exactly as the bar; 247 generated, deterministic: MCUK 150 in total, MIEG 62, MPME 38; 34 of the 250 are linked to a user, among them `callum.reid`, whose line manager's user is `michael.brennan`), their 478 salary rows, 87 pay elements, one loan (the season-ticket loan, balance brought forward £1,650.00, equal to scenario H's opening 1190), 250 allocation shares (the three G employees 100.00 % to Operations with project LCT, Commercial and Finance: demonstration inputs, not bar figures), the illustrative rule set, 18 expense categories (six per company, illustrative limits and the mileage rate), the 13 Day 7 permissions (57 role grants: 74 permissions and 326 grants in all) and the four accounts. It loads **no** payroll run, claim, batch, requisition or journal: the ledger stays empty, and the data-quality report counts 32 PASS, 0 FAIL and 28 not applicable on the fresh seed (the integrity checks over runs, claims and journals are "not applicable", never a pass). The bar journeys create the run, the claim, the batch and the requisition through the application.

### 13.11 Scenario G and scenario B: where the history lives

Scenario G's three employees, their salaries, allowances, the loan repayment and the rule set are **seed data equal to the bar's inputs**; the October run `PAYROLL-UK-2026-10` is created in the application by `lauren.nicholls`, approved by `richard.ashworth`, who posts G-J1 (source `payroll`, dated 28 October 2026). Day 4 had already posted **L5** as a manual stand-in for G-J2 (Dr 2230 / Cr 1010, reference `PAYROLL-UK-2026-10`, matched to BT-1007), so in the shared demonstration database the engine refuses to post a second net pay (409 `net_pay_journal_exists`) and the approver **adopts L5** as the run's net-pay journal (a link and an audit row; any difference from the run's net pay is 409 `net_pay_journal_mismatch` naming the field). In an isolated database with no stand-in the run posts G-J2 itself. Scenario B's journals B-J1 and B-J2 were posted on Day 3 and Day 4; Day 7 only reads and links them. The expense and requisition demonstrations post to MCUK **November** 2026, project MRD, with reimbursement from `BA-UK-GBP-02`: nothing Day 7 adds touches MCUK October other than G-J1, MCUK 1010, MIEG, project BTH or a future period, so scenarios F, C and H are unmoved.

### 13.12 Not built on Day 7

- **Statutory payroll.** Tax codes, RTI and HMRC filing, statutory pay, student loans, pension auto-enrolment, benefits in kind, year-end returns. The rules are illustrative flat rules (the scope warning above). Nothing is pro-rated: a starter or leaver is paid a whole month.
- **Payment of the payroll liabilities.** The November settlement of PAYE and NIC (2210) and pension (2220) is outside the demonstration; the balances are shown and reconciled.
- **Holiday pay and accruals** (`CONVENTIONS.md` section 9), **payroll reversal** (a posted run is immutable; correction would be a reversal of its journals), and **one-off adjustments** (bonuses, ad hoc deductions): overtime hours are the only per-run input.
- **Processing the other 247 employees.** The pay groups `UK-MONTHLY`, `DE-MONTHLY` and `AE-MONTHLY` are master data; processing them would add October payroll journals and break scenario H. Payroll is built for the UK entity only.
- **Multi-currency expense claims, per-diem rules and receipt images.** `receipt_reference` is text; there is no `expense_receipts` table.
- **Employee timesheets and `timesheet_approvals`.** Contractor timesheets are Day 3's; overtime hours are payroll inputs.
- **Contractor purchase orders and requisition cancellation or amendment after submission.** No Day 7 endpoint cancels a requisition (the engine and the database support it).
- **Project cost allocation of payroll in the ledger** (`project_cost_allocations`, PART 5.2): the allocation is a memo, never posted.
- **Day 8 to Day 10 tables** as in 1.3.

### 13.13 Plan versus implementation (schema)

Where the code differs from `docs/architecture/day-07-plan.md`, the code is what this document and the dictionary describe:

- Columns and CHECKs beyond the plan's lists: `payroll_runs` gets `calculated_at`, `adopted_by_user_id`, `adopted_at`, `paid_at` and `rejection_reason`, and the CHECKs `net_pay_mode_with_journal`, `adopter_only_when_adopted`, `adopted_has_adopter` and `journals_differ`; `expense_reports` gets `claimant_user_id`, `created_by_user_id` and `created_at`; `expense_categories` gets `is_active`; `purchase_requisitions` gets `converted_by_user_id`, `converted_at`, `cancelled_at` and `description`; `payroll_employees` carries only the overtime input.
- The plan's `payroll_deductions` is folded into `payroll_components` (stated in the plan). `payroll_journals` (PART 5.2) is not a table: the journals are linked from `payroll_runs.journal_id` and `net_pay_journal_id`.
- The plan says "Σ shares = 100.00 per employee and date: trigger or engine + test". It is built as **both**: the triggers refuse more than 100.00 and the engine refuses a calculation when the shares do not add up to exactly 100.00.
- `payroll_runs.status` includes `rejected` as the plan lists, but the engine returns a rejected run to `draft` in the same transaction (13.4); the partial unique index on live runs is as the plan specifies.
- The plan's trigger list ("approved/posted/paid rows immutable; payslip components frozen after submission; SoD CHECKs; no deletes of approved rows; run GL date in an open period at approval (engine)") is as built, with the additions above: 86 triggers in all. The open-period check at approval is in the engine and again in the ledger engine's posting, not a trigger (the database checks the period on insert of the run only: `trg_payroll_runs_period_matches`).
- The plan's 2240 note ("P1 trigger requires every 2240 journal line to carry `counterparty_type = 'employee'`") is built as four triggers (insert and update on `journal_lines` and `ledger_entries`).

## 14. Day 8: reporting and FP&A (revision 0008)

Source: `backend/migrations/versions/0008_day8_reporting_fpa.py`, `backend/app/models/{reporting,fpa}.py`, `backend/app/engines/reporting/` (`definitions`, `statements`, `cash_flow`, `drill`, `integrity`, `projects`, `kpis`, `pack`, `export`), `backend/app/engines/fpa/` (`budgets`, `variance`, `forecasts`, `scenarios`), seed `backend/app/demo_data/{reporting,day8_access,validation_day8}.py`, `backend/app/demo_data/fixtures/budget_mcuk_fy2027.csv`. Column-level detail is in `docs/database/data-dictionary.md`; the diagrams (15 to 17) are in `docs/database/erd.md`; the endpoints are in `API_SPECIFICATION.md` sections 25 to 27. **Management information, unaudited: VAT, CIS and corporation tax are out of scope.** The demonstration budget is synthetic. **No Day 8 table stores a balance or a statement figure** (plan D4): every statement, KPI, variance, outturn, pack and export figure is computed from `ledger_entries` when it is asked for, so the reports cannot drift from the ledger.

### 14.1 What Day 8 adds

| Part | Tables | Role |
|---|---|---|
| Statement definitions | `report_definitions`, `report_lines`, `report_line_accounts` | The layout of the profit and loss, balance sheet and cash flow, and the mapping of every chart account to one line, as **data** (decision D6). Seeded. |
| Budgets | `budgets`, `budget_lines` | A budget per company and financial year by P&L account and month, with a draft, submitted, approved or rejected workflow. |
| Forecasts and scenarios | `forecast_versions`, `forecast_lines`, `forecast_scenarios`, `forecast_assumptions` | Forecast versions (live actuals plus stored forecast months), what-if scenarios and their driver assumptions. |
| Management accounts | `management_accounts`, `management_account_comments` | The monthly pack: workflow state and commentary only. |
| Report log | `report_runs` | Insert-only log of exports and issued packs with a ledger fingerprint; no figures. |

There are 12 new tables (97 application tables and `alembic_version` at head: 98 tables, 1,232 columns, 383 foreign keys, 459 CHECK constraints, 100 UNIQUE constraints, 156 named indexes and 315 triggers). **Day 8 changes no existing table**: no ledger table is rebuilt, no journal source or counterparty type is added and no chart account is created.

### 14.2 Money, units, percentages and signs

Money is integer minor units in the **company's functional currency** (`*_minor`); nothing is translated to another currency. A budget or forecast amount is stored in the account's **normal-side direction** (income and costs are both entered as positive amounts; the account's side decides whether it is a gain or a cost). Statements and profit use **presentation signs** computed on read: profit and loss income +, costs -, FX net gain +; balance sheet assets +, liabilities -, equity +; cash flow inflow +. Percentages are text: a scenario `value_pct` has exactly two decimals and a signed range of -100.00 to 1000.00 (a CHECK on the shape and the range); variance and margin percentages are two-decimal strings computed on read from the unrounded integers with `HALF_UP`, `null` with a stated reason when the base is 0. Nothing is a float in the database or the engines.

### 14.3 Changes to existing tables

None. The Day 8 tables reference `companies`, `users`, `financial_periods` and `chart_of_accounts` by foreign key and nothing references them back. No Day 8 table has a foreign key to `journal_headers`, `journal_lines` or `ledger_entries`: the engines join the mapped accounts to the ledger at read time (`test_d8_schema.py::test_no_ledger_table_is_touched_and_no_balance_is_stored`).

### 14.4 The tables

- **`report_definitions`, `report_lines`, `report_line_accounts`.** Three definitions: `PL-STD` (profit and loss), `BS-STD` (balance sheet) and `CF-INDIRECT` (indirect cash flow). A line has a code, a label, a type (`accounts`, `group`, `subtotal`, `fixed`, `note`), a sort order, for a subtotal the JSON list of the line codes it adds up (`components`, CHECKed valid JSON) and `always_show`. `report_line_accounts` maps a chart account to **one line per definition** (UNIQUE `(definition_id, account_id)`, trigger: the line belongs to the same definition) and, on the balance sheet, names its cash-flow role (`cash`, `retained_earnings`, or the code of the cash-flow line its movement feeds). An account with no mapping is never dropped: the statement shows an "Unmapped accounts" line, its integrity block fails, and the data-quality report fails (14.10). The mapping is the lead's accounting decision (plan D6), seeded as data from `backend/app/demo_data/reporting.py`.
- **`budgets`, `budget_lines`.** One budget per company and financial year may be **approved** (partial unique index `uq_budgets_company_id_fiscal_year_approved`); `(company_id, fiscal_year, code)` is UNIQUE. `draft` -> `submitted` -> `approved` or `rejected`; the approver differs from the preparer (CHECK); a rejected row needs who, when and a non-blank reason (CHECK). A line is an amount for an account and a period: the period must belong to the budget's company and fiscal year and the account must be an income, cost-of-sales, expense or finance account (triggers); lines change only while the budget is a draft (triggers). Budgets are by account and month only: there is no cost-centre or project dimension (Day 6 holds project budgets).
- **`forecast_versions`, `forecast_lines`.** A version has a base budget (NOT NULL, of the same company and year; the engine requires it to be approved), an optional `copied_from_id`, and an **actuals-through period**: months up to it are read live from the ledger and never stored, months after it are stored `forecast_lines` (trigger: the line's period must start after the actuals-through period ends). The outturn of an account is live actual plus stored forecast. Same workflow, SoD CHECK and freezing as a budget; `code` is unique across companies. Several versions of a year may be approved (only budgets have a one-approved rule).
- **`forecast_scenarios`, `forecast_assumptions`.** A scenario is a base version plus assumptions; it holds no result. An assumption is a driver (`revenue_pct`, `cost_of_sales_pct`, `payroll_pct`, `overheads_pct`), a signed two-decimal percentage and a start period, owned by **exactly one** of a scenario or a version (CHECK). Scenario assumptions are not frozen (a scenario is never approved); a version's assumptions change only while it is a draft (triggers). The result of a scenario is computed on read, never stored and never posted; "Create forecast version from scenario" copies the base version into a new draft and records the assumptions on it.
- **`management_accounts`, `management_account_comments`.** One non-returned pack per company and month (partial unique index `uq_management_accounts_company_id_period_id_live`). `draft` -> `in_review` -> `issued` or `returned` (a returned pack is final; a new pack may then be created). The issuer differs from the preparer (CHECK); an issued row needs the issuer, time and `issued_fingerprint` (CHECK); a returned row needs who, when and a reason (CHECK). The row holds **no figure**: the pack is composed live when it is read. Comments are text by section and optional line code, frozen once the pack is issued (triggers).
- **`report_runs`.** One row per CSV export, per pack ZIP export and per pack issue (format `screen`), with the request parameters as JSON text (CHECK valid JSON), the format (`csv`, `zip`, `screen`), the user, the time and the **ledger fingerprint**. Insert-only (triggers refuse UPDATE and DELETE). It has no amount column; `parameters` holds request parameters only, and the data-quality report inspects the JSON keys for figure-like names (a database cannot refuse arbitrary JSON: backlog B8-P1-1).

### 14.5 What is computed on read, and what is deliberately not stored

- **Every figure.** Trial balance columns, the three statements, KPIs, variance, outturn, project profitability, pack sections and export files are computed from `ledger_entries` (and, for plan figures, budget and forecast lines) per request. Nothing is a copy that could differ from the ledger. `financial_kpis` and `reporting_snapshots` (PART 5.2) are **not built** for that reason, and there is no KPI history.
- **The ledger fingerprint.** `report_runs.ledger_fingerprint` and `management_accounts.issued_fingerprint` are the text `count:max_id:sum_debit` of the company's ledger entries with a GL date up to the report date (up to the end of the pack's month for a pack). Opening an issued pack recomputes it; if it differs the pack says "the ledger has changed since this pack was issued (n entries)". It records *that* the ledger moved, not what the figures were: an issued pack's figures are recomputed from the live ledger, not frozen.
- **Forecast actual months** are read live even in an approved version, so an approved version's outturn moves with the ledger; only the forecast months are stored and immutable.
- **Statement integrity** is a response block, not a table: ledger balanced, no unmapped accounts, P&L profit equal to the ledger's income less costs, net assets equal total equity, cash reconciled (balance-sheet cash covers every bank GL account and equals the ledger; on the cash flow, opening cash plus net increase equals the ledger's cash with no "Unclassified movement"), trial balance closing columns equal Day 2's trial balance.
- **Project profitability** is Day 6's `portfolio` and `project_finance_summary` unchanged, with a ledger tie-out per project; Day 8 adds no project arithmetic.

### 14.6 The statement definitions and their mapping

Every chart account (46 after Day 7) maps to exactly one line: 17 on `PL-STD` and 29 on `BS-STD` (46 `report_line_accounts` rows); `CF-INDIRECT` has lines only, computed from the balance-sheet cash-flow roles. The seed holds 70 lines (`PL-STD` 18, `BS-STD` 27, `CF-INDIRECT` 25). Stated policies, shown on screen: LCT site costs stay in overheads (`CONVENTIONS.md` section 9); retention is a contract asset with the part due after more than one year disclosed from Day 6's retention schedule; `tax` is always 0; `retained_earnings_bf` is account 3100 plus every P&L-account entry dated before the financial year start (so the balance sheet balances before any year-end transfer exists); a statement period or cash-flow range must lie within one financial year (422 `range_crosses_financial_year`).

### 14.7 Segregation of duties in the database

| Table | CHECKs and triggers | Rule |
|---|---|---|
| `budgets` | CHECK `ck_budgets_approver_not_preparer`, `ck_budgets_approved_has_approver`, `ck_budgets_rejected_has_who_and_why`; partial unique index | the approver is not the preparer; an approved or rejected budget records who, when and (rejected) why; one approved budget per company and year |
| `forecast_versions` | CHECK `ck_forecast_versions_approver_not_preparer`, `ck_forecast_versions_approved_has_approver`, `ck_forecast_versions_rejected_has_who_and_why` | the approver is not the preparer |
| `management_accounts` | CHECK `ck_management_accounts_issuer_not_preparer`, `ck_management_accounts_issued_has_issuer_and_fingerprint`, `ck_management_accounts_returned_has_who_and_why` | the issuer is not the preparer |

A CHECK passes while a column is NULL, so each is paired with a "has approver" CHECK. Not enforced by the database, only by the engine and the API: that the user holds the permission in the record's company (11 Day 8 permissions, `API_SPECIFICATION.md` 25.2); that a **submitter or rejecter may be the preparer** and that **a preparer may return their own pack** (backlog B8-P1-2, B8-P3-1: submitting and returning are not approvals); that a PM sees project profitability but not the statements; and the 403 `segregation_of_duties` answer.

### 14.8 The 47 Day 8 triggers

The full list, with the event, the condition and the message of each, is in `docs/database/data-dictionary.md` ("Day 8 triggers: reporting and FP&A"). By group:

| Group | Count | Enforces |
|---|---|---|
| Budgets | 5 | Inserted as a draft; legal status steps (draft to submitted, submitted to approved or rejected, rejected to draft); an approved budget is frozen; only a draft is deleted; company and year fixed while the budget has lines or is a forecast base. |
| Budget lines | 7 | Period in the budget's company and fiscal year, P&L account only (insert and update each); lines change only while the budget is a draft (insert, update, delete). |
| Forecast versions | 7 | The same four workflow triggers; base budget and actuals period in the version's company and year, copied-from in the company (insert and update); the company, year and actuals period cannot move past stored lines. |
| Forecast lines | 7 | Period in the year and after the actuals-through period, P&L account only (insert and update each); frozen unless the version is a draft (insert, update, delete). |
| Scenarios | 2 | The base version is of the scenario's company (insert and update). |
| Assumptions | 5 | Start period in the owner's company and year (insert and update); a version's assumptions change only while it is a draft (insert, update, delete). |
| Report line accounts | 2 | The line belongs to the definition (insert and update). |
| Management accounts | 6 | Inserted as a draft; legal steps (draft to in_review, in_review to issued or returned); issued and returned frozen; only a draft deleted; period, budget and forecast in the pack's company (insert and update). |
| Pack comments | 3 | Frozen once the pack is issued (insert, update, delete). |
| Report runs | 3 | Insert-only (update, delete refused); the pack is of the run's company. |

The 268 earlier triggers are unchanged (`test_d8_schema.py::test_the_trigger_set_grows_by_exactly_the_day8_triggers`).

### 14.9 Migration 0008: upgrade and downgrade behaviour

`upgrade()` opens one transaction with foreign-key checks deferred to commit, creates the 12 tables (frozen text in the migration, not compiled from the models at run time), their 20 named indexes (two partial unique) and the 47 triggers. No table is rebuilt and nothing is copied or backfilled.

- **Upgrade of a database that holds data.** A populated Day 7 database upgrades with every row, index and Day 1 to Day 7 trigger kept (`test_d8_schema.py::test_a_populated_day7_database_upgrades_keeping_every_row_index_and_trigger`).
- **`downgrade()` refuses, changing nothing** (`RuntimeError`, "Cannot downgrade 0008_day8_reporting_fpa to 0007_day7_workforce_finance: the database holds Day 8 data (...). Downgrading would destroy it. Restore a Day 7 backup instead."), when **any** of the 12 tables holds a row. That includes the three statement-definition tables the seed fills, so a seeded database does not downgrade; only a database with no Day 8 row does (`::test_downgrade_refuses_when_a_definition_row_exists`, `::test_downgrade_refuses_when_only_a_report_run_exists`, `::test_downgrade_refuses_when_a_budget_with_lines_exists`).
- **Otherwise** it drops the 47 triggers and the 12 tables (children first), so the 0007 schema returns exactly and upgrade after downgrade works (`::test_the_downgrade_restores_the_0007_schema_and_rows_exactly_and_can_go_up_again`, `::test_the_empty_database_round_trips_exactly`). As on Days 3 to 7, downgrade is a development convenience, not a rollback for a database in use (section 7).
- Tests: `backend/tests/test_d8_schema.py` (`::test_head_is_0008_with_the_day8_table_and_trigger_counts` pins the table and trigger counts, `::test_alembic_has_one_head_and_it_is_0008`) and the older migration-head and trigger-count pins.

### 14.10 What the seed does and does not load

Seed version `day08.1` loads: the **statement definitions** (3 definitions, 70 lines, 46 account mappings) through the idempotent `seed_report_definitions`, and 11 Day 8 permissions with 43 role grants (85 permissions and 369 grants in all). It loads **no budget, forecast version, scenario, pack, comment or report run**: the Day 8 workflow tables are empty at seed time, as the Day 6 and Day 7 workflow tables are, and nothing is posted. The synthetic demonstration budget (`budget_mcuk_fy2027.csv`: 156 rows, 13 P&L accounts by 12 months of FY2026/27, MCUK) is imported **through the application** by the journeys, never seeded. Data quality (`validation_day8.py`) adds checks for statement-mapping coverage (every chart account on exactly one line, every balance-sheet account with a cash-flow role), every bank GL account on the `cash_at_bank` line, report runs holding no figure-like key, reporting segregation of duties (approver or issuer differs from the preparer), the budget fixture and scenario completeness; on the seed the run is 35 PASS, 0 FAIL, 30 NOT APPLICABLE (the checks on empty workflow tables report NOT APPLICABLE, never PASS on empty data). **Reporting on the seed-only database is empty** ("No posted journals in this period"): the realistic demonstration is the isolated H database (14.11).

### 14.11 The journals Day 8 posts and where H's statements are proved

Day 8 adds no journal source, no posting engine and no posting route; nothing in the Day 8 tables, engines or routes posts a journal. The only journals the Day 8 journeys post are scenario H's pre-close set, through the **existing** routes: SC-J1 as a Day 3 supplier invoice and H-J1 to H-J4 as manual journals (plan decision D1, in the shared end-to-end database), and, in an isolated database only, E-J1 approved and posted and H-J5 posted through Day 4's suspense-clearance route (decision D2). `backend/tests/h_world.py` builds that isolated database by running the existing bar walks over HTTP and the Day 8 steps; every line comes from the bar YAML through the application's own workflows. The Day 8 tests prove scenario H's trial balance, profit and loss, balance sheet, cash flow and figures, and scenario F's project figures, against the frozen bar YAML at run time (this document states no bar figure). The browser demonstration of Video 8 is recorded from the same isolated database written to a file by `scripts/build_h_world_db.py` (see `docs/video-series/video-08-reporting.md`).

### 14.12 Not built on Day 8

- **Group consolidation.** Translation of MCUK, MIEG and MPME to a group currency and intercompany elimination are **not built**: a named gap against PART 3.2 "group reporting" (the product owner's Q3). Each entity is reported separately in its functional currency; the per-entity outputs carry company, currency and period so that a later consolidation layer can use them.
- **Multi-currency translation** of any kind, and **budgets by cost centre or project** (Day 6 holds project budgets).
- **Rolling forecasts beyond one financial year**, and any KPI history.
- **`financial_kpis`, `reporting_snapshots` and `export_jobs`** (D4; exports are synchronous and `report_runs` logs them).
- **Server-side PDF and XLSX.** CSV, a ZIP of CSVs and the browser's print stylesheet only (the product owner's Q4; no new dependency).
- **Scheduled report distribution**, and corporation tax, VAT and CIS (out of scope; `tax` is always 0).
- **Reopening a rejected budget or forecast** through the API (the engine has the step; no route exposes it).
- **Day 9 and Day 10 tables** as in 1.3 (period close, year-end transfer, the remaining audit and infrastructure tables).

### 14.13 Plan versus implementation (schema)

Where the code differs from `docs/architecture/day-08-plan.md` ("Tables"), the code is what this document and the dictionary describe:

- Columns and CHECKs beyond the plan's lists: `created_at` on every table except `report_runs` (which has `generated_at`), and `updated_at` on budgets, forecast versions and packs; who, when and why CHECKs on rejected budgets and forecast versions and returned packs; `json_valid` CHECKs on `report_lines.components` and `report_runs.parameters`; a driver CHECK on assumptions; a fiscal-year range CHECK; non-blank CHECKs on codes, names, sections and bodies; UNIQUE `(company_id, fiscal_year, code)` on budgets and UNIQUE `(company_id, code)` on scenarios; `forecast_versions.base_budget_id` is NOT NULL; `value_pct` allows a negative value (-100.00 to 1000.00); `report_runs.generated_by_user_id` is the plan's `generated_by`.
- Triggers beyond the plan's list: status-step, insert-as-draft, frozen and delete-draft-only triggers on budgets, forecast versions and packs; a budget in use keeps its company and year; an actuals boundary cannot move past stored lines; the pack on a report run is of the run's company. All are tested in `test_d8_schema.py`.
- The plan's `report_line_accounts` trigger ("`line_id` belongs to `definition_id`") is built as two triggers (insert and update).
- `forecast_scenarios` and `forecast_assumptions` are not in PART 5.2; they keep what-ifs apart from versions of record (plan "Tables").
- `export_jobs`, `financial_kpis` and `reporting_snapshots` are not built (14.5, 14.12).

## 15. Day 9: audit, controls and period close (revision 0009)

Source: `backend/migrations/versions/0009_day9_audit_controls_close.py`, `backend/app/models/{controls,close,assurance,backup}.py`, `backend/app/engines/{audit,controls,close,access,assurance,backup}/`, seed `backend/app/demo_data/{controls,access_controls,day9_access,compliance,validation_day9}.py` (seed `day09.1`). Column-level detail is in `docs/database/data-dictionary.md`; the diagram (18) is in `docs/database/erd.md`; the endpoints are in `API_SPECIFICATION.md` sections 28 to 30. Pins: `backend/tests/test_d9_schema.py`. **The synthetic approval thresholds and the compliance deadlines are demonstration values, not advice.** **No Day 9 table stores a balance**: a control result row stores only the measured values of one evaluation (evidence), and every control is evaluated against the live ledger when it is asked (plan D3, D5).

### 15.1 What Day 9 adds

| Part | Tables | Role |
|---|---|---|
| Controls | `control_register`, `control_tests`, `control_signoffs`, `control_evidence` | The control register per company (9 automated close controls CC1 to CC9 and 5 manual key controls KC1 to KC5), stored results (the automated rows are the per-control results of a close attempt) and the manual test workflow with sign-off and evidence. |
| Evidence | `attachments` | Evidence files: metadata and SHA-256 only; the bytes sit content-addressed on disk under `NSIMBE_EVIDENCE_DIR` (plan D11). Insert-only. |
| Close | `period_close_attempts`, `period_close_signoffs` | Every close attempt (result, failing controls) and every close or reopen sign-off. Insert-only. |
| Access | `approval_matrix`, `sod_rules` | The synthetic approval bands per company and document type, and the conflicting permission pairs of the segregation-of-duties report. Seeded, read-only in the app. |
| Assurance | `audit_findings`, `audit_actions`, `audit_evidence` | Findings raised by the auditor, owner actions, evidence. |
| Compliance | `compliance_obligations`, `compliance_calendar` | Seeded filing obligations per entity and their FY2026/27 occurrences (illustrative deadlines, "not legal advice"). |
| Backups | `backup_history` | One row per backup file: size, SHA-256, Alembic head, per-table row counts, ledger fingerprint and the verify result. |

There are 15 new tables. At head the database has **113 tables including `alembic_version` (112 application tables, the figure `test_d9_schema.py` pins: 97 + 15), 1,378 columns, 424 foreign keys, 538 CHECK constraints, 109 UNIQUE constraints, 182 named indexes and 374 triggers** (Day 8: 98 tables, 1,232 columns, 383 foreign keys, 459 CHECK constraints, 100 UNIQUE constraints, 156 named indexes and 315 triggers; Day 9 adds 15 tables, 146 columns, 41 foreign keys, 79 CHECK constraints, 9 UNIQUE constraints, 26 named indexes and 59 triggers). The totals were counted on a temporary database migrated to head with the method of section 8, on 2026-12-02. **No existing table is rebuilt, no journal source or chart account is added and no column is added to a Day 1 to Day 8 table.** Two existing tables gain triggers only: `ledger_entries` (1) and `audit_logs` (2).

Not built (plan D13, stated): `period_close_tasks` (the close checklist is the control list evaluated live), `approval_requests` (each document keeps its own approval state; Day 3's queue lists them), `document_register`, year-end close and the profit-and-loss transfer to retained earnings, role editing, multi-approver chains, a tamper-evident hash chain on `audit_logs` (triggers only), group consolidation, restore through the API.

### 15.2 The 15 tables, by model module

| Module | Tables |
|---|---|
| `models/controls.py` | `control_register`, `control_tests`, `control_signoffs`, `control_evidence`, `attachments` |
| `models/close.py` | `period_close_attempts`, `period_close_signoffs`, `approval_matrix`, `sod_rules` |
| `models/assurance.py` | `audit_findings`, `audit_actions`, `audit_evidence`, `compliance_obligations`, `compliance_calendar` |
| `models/backup.py` | `backup_history` |

Beyond the plan's column lists (stated in the migration): `created_at` on `control_register`, `approval_matrix`, `sod_rules` and `compliance_obligations`; UNIQUE `(file_name)` on `backup_history` and UNIQUE `(permission_a, permission_b)` on `sod_rules`; the extra CHECKs (non-blank text, JSON shape, status and kind combinations) and triggers below.

### 15.3 Relationships

Foreign keys (41, `docs/database/erd.md` Diagram 18). Nothing references the Day 9 tables from a Day 1 to Day 8 table.

- **Company, user and period.** `control_register`, `period_close_attempts`, `period_close_signoffs`, `approval_matrix`, `compliance_obligations`, `compliance_calendar`, `audit_findings` and `attachments` carry `company_id`. `control_tests`, `period_close_attempts` and `period_close_signoffs` reference `financial_periods`. Every actor column (tester, signer, uploader, attempter, raiser, owner, closer, creator, verifier) references `users`.
- **Controls.** `control_tests.control_id` references `control_register`; `control_signoffs.control_test_id` and `control_evidence.control_test_id` reference `control_tests`; `control_evidence.attachment_id` references `attachments` (nullable: a note without a file).
- **Close.** `control_tests.close_attempt_id` (nullable: set on the automated rows, which are the stored per-control results of an attempt; a manual test has none, CHECK `manual_has_no_attempt`) references `period_close_attempts`; `period_close_signoffs.close_attempt_id` references `period_close_attempts` (required for `closed`, CHECK).
- **Assurance.** `audit_findings.control_id`, `.control_test_id` and `.close_attempt_id` (each nullable: what the finding is about) reference the control, test and attempt; `audit_actions.finding_id` references `audit_findings`; `audit_evidence.finding_id`, `.action_id` (nullable) and `.attachment_id` reference finding, action and attachment.
- **Compliance.** `compliance_calendar.obligation_id` references `compliance_obligations`; `.attachment_id` (nullable) references `attachments`.
- **No other FK** from `approval_matrix` or `sod_rules`: `document_type` and the permission codes are text keys checked by the engines, not by the database.
- **No FK to `journal_headers`, `journal_lines` or `ledger_entries`.** Controls read the ledger when asked (`test_d9_schema.py::test_only_audit_logs_and_ledger_entries_gain_triggers_among_the_old_tables`).

### 15.4 Money, evidence and what is stored

`approval_matrix.min_amount_minor` and `max_amount_minor` are **integer minor units of the company's functional currency**, both ends inclusive, a NULL maximum open-ended; no float anywhere. The seeded bands (synthetic, labelled) run from 0 to 100,000,000 minor units for MCUK (1,000,000.00 GBP), 115,000,000 for MIEG (EUR) and 460,000,000 for MPME (AED) with today's approver roles, and above that FD or GROUP_FD only (plan D9). `control_tests.measured` holds the measured values of one evaluation as JSON (CHECK valid JSON; the figures are minor-unit integers produced by the evaluators); it is evidence of that evaluation, not a balance another screen reads. `backup_history.table_counts` is a JSON object of row counts per table and `ledger_fingerprint` is the text `count:max_id:sum_debit` (Day 8's definition). An attachment row holds `filename` (reduced to a safe basename), `content_type`, `size_bytes` (CHECK 1 to 2,097,152), `sha256` (CHECK 64 lower-case hex) and `storage_key`; the file is never in the database.

### 15.5 The 59 Day 9 triggers, by purpose

Every trigger is `BEFORE` the event and ends in `RAISE(ABORT, ...)`: it applies to every writer, including the seed and raw SQL. The full list with message and condition is in `docs/database/data-dictionary.md` ("Day 9 triggers: audit, controls and close"). Counts per table are pinned by `test_d9_schema.py::test_the_day9_triggers_by_table`.

| Purpose | Count | Triggers |
|---|---|---|
| **Closed-period ledger insert** | 1 | `trg_ledger_entries_period_open` on `ledger_entries` INSERT: refused ("ledger entry refused: the financial period is not open") when the entry's period is not `open` (closed or future), **except** when the journal's source is `opening_balance` (the Day 4 take-on waiver into the last closed period; `test_an_opening_balance_journal_may_post_into_a_closed_period`, `test_the_waiver_is_for_the_opening_balance_source_only`). The engines' `period_not_open` and Day 2's `period_closed` checks still refuse first; the trigger is the backstop for a direct insert. |
| **Insert-only tables** | 15 | UPDATE and DELETE refused on `audit_logs` (2), `period_close_attempts` (2), `period_close_signoffs` (2), `attachments` (2), `control_signoffs` (2), `audit_evidence` (2) and the **automated** rows of `control_tests` (2); UPDATE refused on `control_evidence` (1; a delete is allowed only while the test is open, see below). |
| **`backup_history` freezing** | 3 | Identity columns (file, size, hash, revision, counts, fingerprint, creator, time) cannot change; the verify columns change once, only from `not_verified`; a row is never deleted. |
| **Status steps and lifecycle** | 26 | `control_tests` (manual): inserted as a draft, identity (control, period, kind, tester) fixed, `draft -> submitted -> signed_off or returned`, `returned -> submitted`, content frozen while submitted, a signed-off row frozen, only a draft deleted, signed off or returned only after a sign-off row of that decision exists (8). `audit_findings`: inserted open, `open -> responded -> remediated -> closed`, responded needs an action, remediated needs every action done, a closed row frozen, company, reference and raiser fixed, only an open finding deleted (7). `audit_actions`: inserted open, only while the finding is open or responded, a done action frozen, cannot move finding, only an open action deleted (5). `compliance_calendar`: a completed row frozen and not deleted (2). `control_evidence`: only on a manual test that is a draft or returned, deleted only while open (2). `audit_evidence`: not on a closed finding (1). `control_signoffs`: only on a submitted manual test (1). |
| **Segregation of duties** | 2 | `trg_control_signoffs_signer_not_tester` (the signer of a control test is not its tester) and `trg_period_close_signoffs_reopener_not_closer` (a period is not reopened by the user who closed it, plan D8). Beside the CHECK `ck_audit_findings_closer_not_owner` (a finding's closer is not its owner). |
| **Same company, same period, no gaps** | 10 | `period_close_attempts`: period belongs to the company, and attempt numbers run 1, 2, 3 without gaps (2); `period_close_signoffs`: period and passed attempt belong to the company and period (1); `control_tests`: period, attempt and kind match the control (1); `control_evidence`: attachment of the control's company (1); `compliance_calendar`: obligation and attachment of the row's company (insert and update, 2); `audit_findings`: control, test and attempt links stay in the company (insert and update, 2); `audit_evidence`: action belongs to the finding, attachment to the company (1). |
| **Band overlap** | 2 | `trg_approval_matrix_band_overlap_insert` and `_update`: the bands of one (company, document type) must not overlap (both ends inclusive; a NULL maximum is open-ended). |

The 315 earlier triggers are unchanged (`test_the_trigger_set_grows_by_exactly_the_day9_triggers`). **Period status transitions are not a trigger** (plan D7): the engine and API enforce them (periods close in order, a `future` period cannot close, reopen only the latest closed period) and write audit rows, because nine existing test files flip `financial_periods.status` directly to set up `period_not_open` cases and a transition trigger would force rewriting them. A direct `UPDATE financial_periods SET status = 'closed'` therefore still works at database level; what the database does guarantee is that no ledger entry can then be inserted into that period (the trigger above). This is stated in `KNOWN_LIMITATIONS.md`.

### 15.6 Segregation of duties in the database

| Table | Rule | Where |
|---|---|---|
| `control_signoffs` | the signer is not the tester | trigger `trg_control_signoffs_signer_not_tester` (plus the engine's 403 `segregation_of_duties`) |
| `period_close_signoffs` | a reopener is not the user who last closed the period; `closed` needs an attempt, `reopened` needs a reason | trigger `trg_period_close_signoffs_reopener_not_closer`; CHECKs `ck_period_close_signoffs_closed_has_attempt`, `_reopened_has_reason` |
| `audit_findings` | the closer is not the owner; `closed` needs closer and time together | CHECKs `ck_audit_findings_closer_not_owner`, `_closed_has_closer`, `_closer_and_time_together` |
| `control_tests`, `compliance_calendar`, `audit_actions`, `backup_history` | a submitted, completed, done or verified row records who and when | CHECKs `submitted_has_time`, `completed_has_who`, `done_has_who`, `verified_has_who` |

A CHECK passes while a column is NULL, so each is paired with a "has who" CHECK. **Not enforced by the database**, only by the engines and API: that the user holds the permission in the record's company; the approval-matrix role check (403 `approval_limit_exceeded`); that a journal's preparer may also hold the close permission (the pair is a seeded `sod_rules` conflict, mitigated by the per-document approver check, not prevented); and that an owner of a finding holds `findings.respond` (422 `invalid_owner`).

### 15.7 What the seed does and does not load

Seed version `day09.1` loads: 16 Day 9 permissions with 54 role grants (**101 permissions and 423 grants** at head: 85 + 16 and 369 + 54); the **control register** (42 rows: per company 9 close controls CC1 to CC9 with an evaluator and parameters bound to that company's bank accounts and control accounts, and 5 manual key controls KC1 to KC5; MCUK's `name` and `pass_condition` text are the bar's `inputs.close_controls` strings, compared by the tests at run time); the **approval matrix** (69 bands) and **17 SoD rules**; **11 compliance obligations** and **83 FY2026/27 occurrences** (MCUK 43, MIEG 24, MPME 16; deadlines illustrative, "not legal advice", filing dates only: no VAT, CIS, PAYE or corporation tax figure is stored). It loads **no** attempt, control test, sign-off, evidence, attachment, finding, action, completed calendar row, backup or `audit_logs` row: the Day 9 workflow tables are empty at seed time (the app writes them when people act) and nothing is posted. The seed's own bank-account audit rows are no longer written and then deleted (backlog B4-P3-3): the seeding path uses `audit=False`, because `audit_logs` is insert-only from this revision. Data quality (`validation_day9.py`) adds the Day 9 checks, with the same rule as before: a check on an empty workflow table is NOT APPLICABLE, never PASS.

### 15.8 Migration 0009: upgrade and downgrade behaviour

`upgrade()` opens one transaction with foreign-key checks deferred to commit, creates the 15 tables (frozen text in the migration, not compiled from the models at run time), their named indexes and the 59 triggers. Nothing is rebuilt, copied or backfilled. `down_revision` is `0008_day8_reporting_fpa`.

- **Upgrade of a database that holds data.** A populated Day 8 database upgrades with every row, index and Day 1 to Day 8 trigger kept (`test_a_populated_day8_database_upgrades_keeping_every_row_index_and_trigger`). `alembic check` finds no difference between the models and the migrated schema.
- **Downgrade rule.** The seed-owned configuration that no Day 9 route edits (`control_register`, `approval_matrix`, `sod_rules`, `compliance_obligations` and the **open** `compliance_calendar` rows) is **dropped without refusal**; **any activity row refuses**. `downgrade()` raises `RuntimeError` ("Cannot downgrade 0009_day9_audit_controls_close to 0008_day8_reporting_fpa: the database holds Day 9 data (`<table>: <n>`, ...). Downgrading would destroy it. Restore a Day 8 backup instead.") and changes nothing when any of `attachments`, `period_close_attempts`, `control_tests`, `control_signoffs`, `control_evidence`, `period_close_signoffs`, `audit_findings`, `audit_actions`, `audit_evidence` or `backup_history` holds a row, or a **completed** calendar row exists (`test_downgrade_refuses_for_each_activity_table_and_changes_nothing`, `::test_downgrade_counts_only_completed_calendar_rows`, `::test_downgrade_refuses_listing_every_activity_table_that_holds_rows`). Rows in `audit_logs` (a Day 1 table) do not block it (`::test_downgrade_works_when_only_audit_logs_hold_rows`). The migration's own docstring says it refuses "when any Day 9 table holds a row"; the code and the tests above are the rule stated here, so a seeded database with no activity does downgrade (unlike Day 8's).
- **Otherwise** it drops the 59 triggers (including those on `ledger_entries` and `audit_logs`) and the 15 tables (children first), so the 0008 schema returns exactly, compared statement by statement with a fresh 0008 database, and upgrade after downgrade works (`::test_downgrade_drops_seeded_configuration_and_is_exact`, `::test_the_downgrade_restores_the_0008_schema_and_rows_exactly_and_can_go_up_again`, `::test_the_empty_database_round_trips_exactly`). As on Days 3 to 8, downgrade is a development convenience, not a rollback for a database in use (section 7).
- Tests: `backend/tests/test_d9_schema.py` (`::test_head_is_0009_with_the_day9_table_and_trigger_counts` pins 112 application tables and 374 triggers; `::test_alembic_has_one_head_and_it_is_0009`) and the older migration-head pins.

### 15.9 What this section supersedes

- **Section 2.8 ("the audit table is not append-only")** is superseded: from revision 0009 `audit_logs` rows cannot be updated or deleted (triggers), for every writer. There is still **no hash chain**: someone with file access can alter the SQLite file, and a migration can drop the triggers. The honest claim is "insert-only through the database connection", not "tamper-proof".
- **Section 7 ("Backup and restore: not built")** is superseded in part: Day 9 builds an online SQLite backup, a **verify by restoring into a temporary database** and a CLI-only restore over the live file (`scripts/restore_db.py`: refuses while the API is reachable, takes a safety backup first, verifies the source, swaps the file, verifies again). A backup is called recoverable only after a verified restore (PART 8.3). There is no scheduled backup, no off-machine copy, no point-in-time recovery and no restore through the API.
- **Section 1.3's list of Day 9 tables** is now built, except the three named in 15.1.

### 15.10 Plan versus implementation (schema)

- Columns, CHECKs and triggers beyond the plan's lists are in 15.2 and 15.5. `control_signoffs` has a CHECK that a returned decision carries a comment, and `control_evidence` allows a NULL attachment (a note).
- The plan's "CHECK signed_by differs from the tester" is a **trigger** (the tester is on another table), not a CHECK; the finding closer rule is a CHECK as planned.
- `sod_rules` is not in PART 5.2; it holds plan D10's rules.

### 15.11 How the Day 9 dictionary and diagram were checked

On 2026-12-02 a temporary database was migrated to head (never the development database) and the Day 9 sections of `docs/database/data-dictionary.md` were compared with it by a script: for each of the 15 tables, the column names and order, Type, Null and Default (`PRAGMA table_info`), the foreign keys, the named CHECK and UNIQUE constraints, the named indexes and the triggers; and, for the 59 triggers, the table, event and `RAISE(ABORT, ...)` message. Result: **0 differences**. The 41 foreign keys of Diagram 18 in `docs/database/erd.md` were generated from `PRAGMA foreign_key_list` of the same database. The column, foreign key, CHECK, UNIQUE, index and trigger totals in 15.1 were counted with the same method as 14.1 on a database at 0008 (which reproduced Day 8's figures: 98 tables, 1,232 columns, 383 foreign keys, 459 CHECKs, 100 UNIQUEs, 156 indexes, 315 triggers) and at head. The meanings (purposes, column descriptions, "fires when" and "what it prevents") are hand-written; the "fires when" texts were read against each trigger's `WHEN` clause.
