# Database design (Day 1)

Scope: the SQLite schema created by Alembic revision `0001_day1_foundation`, as it exists after
Day 1. This is a design document: it explains the structure, the decisions behind it and where each
rule is enforced. Column-by-column detail is not repeated here; see:

- [`docs/database/data-dictionary.md`](docs/database/data-dictionary.md): every column, type, key,
  constraint and index.
- [`docs/database/erd.md`](docs/database/erd.md): the entity relationship diagram and the
  FK-derived load order.
- [`DEMO_DATA_SPECIFICATION.md`](DEMO_DATA_SPECIFICATION.md): what the seed loads, the demo date,
  the financial-period status rule and the data-quality checks.
- [`API_SPECIFICATION.md`](API_SPECIFICATION.md): how the API reads and writes these tables.

The code is the source of truth: `backend/migrations/versions/0001_day1_foundation.py` (schema),
`backend/app/models/` (ORM), `backend/app/database/` (engine, naming convention),
`backend/app/demo_data/` (seed and validation).

All data in the database is synthetic. `system_settings` holds `data.classification = synthetic`.

## 1. Domain map

Day 1 builds 13 tables (plus Alembic's own `alembic_version`) from two of the PART 5.2 domains and
a slice of a third. PART 5.2 says to implement domains progressively rather than create unused empty
tables, so everything else is deliberately absent.

| PART 5.2 domain | Day 1 tables | Role in Day 1 |
|---|---|---|
| Company and organisation | `currencies`, `companies`, `system_settings`, `departments`, `cost_centres`, `financial_periods`, `users`, `roles`, `permissions`, `role_permissions`, `user_roles` | Reference and access data every later day depends on. |
| Audit and compliance (slice) | `audit_logs` | Records login success, login failure and logout only. |
| Infrastructure (slice) | `user_sessions` | Server-side login sessions. `alembic_version` stands in for `schema_migrations`. |

Not built on Day 1 (each arrives with the day that has a consumer for it):

- In the Company and organisation domain: `subsidiaries` (see decision 6) and `exchange_rates`
  (exchange rates are Day 5).
- Whole domains: People and relationships; Projects and contracts; General ledger; AP and
  procurement; AR; Banking and reconciliation; FX and treasury; Payroll and expenses; Reporting and
  FP&A.
- Remaining Audit and compliance tables (`audit_evidence`, `approval_matrix`, `control_register`,
  `period_close_tasks` and the rest).
- Remaining Infrastructure tables (`import_jobs`, `export_jobs`, `notifications`, `attachments`,
  `integration_configs`, `application_events`, `backup_history` and the rest).

Relationships in outline (full diagram in `erd.md`): `companies` is the hub. `cost_centres`,
`financial_periods`, `users` (home company) and `user_roles` (scope) point at it; `user_roles` ties
`users` to `roles` for one company or, with `company_id` NULL, for the whole group;
`role_permissions` ties `roles` to `permissions`; `departments` form a tree through
`parent_department_id`; `audit_logs` and `user_sessions` point at `users`.

## 2. Key design decisions

### 2.1 Money: minor units and Decimal, and no money on Day 1

No table stores a monetary amount on Day 1. The only precision information is
`currencies.minor_units` (CHECK 0 to 4; 2 for GBP, EUR, USD and AED). The policy for the days that
add amounts, from MASTER_BUILD_PROMPT PART 5.3:

- posted amounts are stored as integers in the currency's minor unit;
- calculations use Python `Decimal`, never binary floating point;
- rounding rules come from the frozen Stage 0 bar, not from this document.

Nothing on Day 1 exercises that policy, so it is a stated design rule, not a tested behaviour yet.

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
named constraints produce readable integrity errors. A test confirms the migration matches the models.

### 2.5 Partial unique index for group-scope roles

`user_roles` has `UNIQUE (user_id, role_id, company_id)`. In SQL a NULL is never equal to another
NULL, so that constraint does not stop two identical group-scope rows (`company_id` NULL). A partial
unique index, `uq_user_roles_user_id_role_id_group_scope` on `(user_id, role_id) WHERE company_id IS
NULL`, closes the gap. A group-scope and a company-scope assignment of the same role may coexist
(tested).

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

### 2.8 `audit_logs` scope on Day 1

`audit_logs` is written only by authentication: `auth.login.succeeded`, `auth.login.failed`,
`auth.logout` (exact detail in `API_SPECIFICATION.md`). There are no data-change audit events because
Day 1 has no write endpoints other than login and logout. Be aware of what is not true yet:

- The table is not tamper-proof. There are no triggers or permissions that make it append-only, and
  `seed --reset` deletes every row, audit logs and sessions included.
- `actor_user_id` is NULL for an unknown-username failure; `company_id` is the actor's home company,
  not a transaction company.
- Roles, users, periods and settings cannot be changed through the API, so there is nothing else to log.
  The audit scope grows with the first write features.

### 2.9 Timestamps and dates

Timestamps are naive UTC `DATETIME` values written by the application (`utc_now()` in
`database/base.py`); SQLite stores no zone. There are no database-side defaults for timestamps. Dates
(`start_date`, `end_date`, `valid_from`, `valid_to`) are `DATE`. The seed writes the fixed
`SEED_TIMESTAMP` (2025-01-01 00:00) into `created_at`/`updated_at` so two seed runs are identical.

## 3. Where each integrity rule is enforced

PART 5.3's financial-integrity rules (balanced journals, closed-period protection, reversals) have
nothing to attach to until there are journals and postings (Day 2 onwards). The rules below are the
Day 1 rules, grouped by how strongly they are enforced. Only the first group is enforced by the
database itself.

### 3.1 Enforced by the database (migration constraints)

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
| A session is live only if not revoked, not expired and its user is active | `services/auth.py` (`resolve_session`) |
| Login failures are audited without storing the password | `services/auth.py` |
| The current period of a company is the open period containing the demo date | `services/organisation.py` |

### 3.3 Checked only by the seed's data-quality report (no database or service guard)

These rules hold for the seeded data because `app/demo_data/validation.py` fails the seed and rolls it
back otherwise. Nothing stops a later direct database edit from breaking them, and no Day 1 API can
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
| Row counts equal the plan (3, 4, 15, 39, 13, 6, 62, 37, 37, 108) | Record counts against plan |
| Required settings exist, `seed.version` is current, e-mail domain is `marrenby-construction.example`, registration numbers start `SYN-` | System settings and synthetic labelling |

Five further checks (Journal balancing, Payment allocation, Scenario completeness, Bank transaction
integrity, Project allocation integrity) are reported as NOT APPLICABLE with the reason, never as PASS,
because the data they would check does not exist before Days 2 to 6.

Financial-period statuses are not restated here: the status rule is defined in
`DEMO_DATA_SPECIFICATION.md` and implemented in `backend/app/demo_data/periods.py`. Any change to the
financial-year convention is made there (and in the plan), not in this document.

## 4. Migration procedure

One revision exists: `0001_day1_foundation` (creates the 13 tables; `downgrade` drops them in reverse
dependency order). Alembic config: `backend/alembic.ini`; scripts in `backend/migrations/`;
`render_as_batch=True`. The database URL is `NSIMBE_DATABASE_URL`, default
`data/db/nsimbe.sqlite3` under the repo root (the folder is created on first connection).

From the repo root, in PowerShell:

```powershell
cd backend
.venv\Scripts\alembic upgrade head      # create or upgrade the schema
.venv\Scripts\alembic current           # shows 0001_day1_foundation (head)
.venv\Scripts\alembic downgrade base    # drops every Day 1 table (destroys the data)
```

To use a different database for one session, set the URL first (PowerShell):

```powershell
$env:NSIMBE_DATABASE_URL = "sqlite:///C:/path/to/other.sqlite3"
```

New schema changes are added as new revisions; revision 0001 is not edited after it has been applied
to a database someone cares about. Tests migrate a fresh temp-file database with
`alembic upgrade head` and never touch `data/db/`.

## 5. Seed: dependency order and reset

The seed (`backend/app/demo_data/seed.py`) inserts in a fixed order so that parents precede children
and row ids are the same on every run:

1. `currencies`
2. `companies` (needs `currencies`)
3. `departments` (parents before children)
4. `roles`, `permissions`, then `role_permissions` (access catalogue)
5. `users` and their `user_roles` (needs `companies`, `departments`, `roles`)
6. `cost_centres` (needs `companies`, `departments`; `owner_user_id` needs `users`)
7. `financial_periods` (needs `companies`)
8. `system_settings`

`user_sessions` and `audit_logs` are never seeded; the API writes them. The generic FK-derived order
is in `docs/database/erd.md`.

Commands (PowerShell, from `backend/`; the password variable is required and must be at least 12
characters; the full behaviour and exit codes are in `DEMO_DATA_SPECIFICATION.md`):

```powershell
cd backend
$env:NSIMBE_DEMO_PASSWORD = "<choose-a-local-demo-password>"
.venv\Scripts\alembic upgrade head
.venv\Scripts\python -m app.demo_data.seed            # first load; refuses if data exists
.venv\Scripts\python -m app.demo_data.seed --reset    # delete every row, then reload
```

Reset procedure: `--reset` deletes all rows from every Day 1 table (children before parents,
including `user_sessions` and `audit_logs`) and reloads, in one transaction. If anything fails,
including a failing data-quality check, the transaction rolls back and the previous data remains.
After a reset every active session is gone, so signed-in browsers must log in again. To rebuild from
nothing instead, delete the database file (with its `-wal` and `-shm` files) while the API is
stopped and run `alembic upgrade head` again.

## 6. Validation scripts (data-quality report)

`backend/app/demo_data/validation.py` provides `run_data_quality(session)`. It is not a separate
command: the seed runs it after every load, prints the result, writes `data/db/seed-report.md` (beside
the database; `data/db/` is gitignored) and commits only if no check is FAIL. The checks and what each
covers are listed in `DEMO_DATA_SPECIFICATION.md` and summarised in section 3.3. There is no
Day 1 command to run the report against a database without re-seeding it; it is exercised by
`backend/tests/test_data_quality.py` (each check is shown to FAIL on deliberately corrupted data) and
`backend/tests/test_seed.py`.

## 7. Backup and restore: not built on Day 1

There is no backup procedure, no restore procedure, no `backup_history` table and no tested
recovery. Nothing in the project claims that the database is recoverable, and none should until a
backup has been restored successfully and the result verified (MASTER_BUILD_PROMPT PART 8.3). It is
listed as a known limitation. A practical caution for whoever builds it: because the database runs in
WAL mode, the main `.sqlite3` file alone is not a complete copy while the API is running (committed
data may still be in the `-wal` file), so a naive file copy is not a safe backup.

On Day 1 the only recovery path is regenerating synthetic data: `alembic upgrade head`, then
`seed --reset`. That recreates the seed data and discards everything else, including sessions and
audit log rows.
