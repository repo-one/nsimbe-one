# Data dictionary (migrations 0001_day1_foundation and 0002_day2_general_ledger)

Source: `backend/migrations/versions/0001_day1_foundation.py` (13 tables) and `backend/migrations/versions/0002_day2_general_ledger.py` (6 tables and 7 triggers, listed after `audit_logs`). Purpose text follows `docs/architecture/day-01-plan.md` and `docs/architecture/day-02-plan.md`. Types are as declared in the migration. Nullability and defaults are as in the migrated SQLite schema.

Conventions used below:

- No foreign key declares `ON DELETE` or `ON UPDATE`, so SQLite's default `NO ACTION` applies to every FK.
- Primary key and UNIQUE constraints are backed by SQLite auto-indexes named `sqlite_autoindex_<table>_<n>`. They are listed here under their constraint names.
- `NULL` in the Default column means no default is declared.

Tables are listed in dependency order: the 13 Day 1 tables first, then the 6 Day 2 tables, then the Day 2 triggers.

The Type, Null and Default columns of every table in this file were checked against `PRAGMA table_info` of a temporary SQLite database migrated to head (see `DATABASE_DESIGN.md` section 8 for how). Day 2 migration revision: `0002_day2_general_ledger` (down revision `0001_day1_foundation`).

---

## currencies

Reference list of currencies with display symbol and minor-unit precision (GBP, EUR, USD, AED on Day 1).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| code | CHAR(3) | NO | NULL | PK; CHECK ck_currencies_code_format | ISO currency code, three upper-case letters. |
| name | VARCHAR(100) | NO | NULL | | Currency name. |
| symbol | VARCHAR(8) | NO | NULL | | Display symbol. |
| minor_units | INTEGER | NO | NULL | CHECK ck_currencies_minor_units_range | Decimal places in the minor unit, 0 to 4. |
| is_active | BOOLEAN | NO | 1 | | Active flag. |

Constraints and indexes:

- PK `pk_currencies` (code)
- CHECK `ck_currencies_code_format`: `length(code) = 3 AND code = upper(code)`
- CHECK `ck_currencies_minor_units_range`: `minor_units BETWEEN 0 AND 4`
- No FK, no UNIQUE beyond the PK, no secondary index.

---

## system_settings

Key-value store for group and demo settings (for example `group.name`, `group.reporting_currency`, `demo.date`).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| key | VARCHAR(100) | NO | NULL | PK | Setting key. |
| value | TEXT | NO | NULL | | Setting value, stored as text. |
| description | TEXT | YES | NULL | | Optional description of the setting. |
| updated_at | DATETIME | NO | NULL | | Last update time, UTC, ISO-8601. No database default. |

Constraints and indexes:

- PK `pk_system_settings` (key)
- No FK, no UNIQUE beyond the PK, no CHECK, no secondary index.

---

## companies

The three legal entities (MCUK, MIEG, MPME). Each uses a 1 October to 30 September fiscal year on Day 1 (`fiscal_year_start_month` = 10 in the seed; the column default of 1 is the schema default only).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| code | VARCHAR(10) | NO | NULL | UNIQUE | Entity code, for example MCUK. |
| legal_name | VARCHAR(200) | NO | NULL | UNIQUE | Registered legal name. |
| short_name | VARCHAR(100) | NO | NULL | | Short display name. |
| country_code | CHAR(2) | NO | NULL | | Two-letter country code (GB, DE, AE on Day 1). |
| functional_currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Functional currency of the entity. |
| registration_number | VARCHAR(50) | NO | NULL | | Registration number. Synthetic on Day 1. |
| registered_address | TEXT | NO | NULL | | Registered address. |
| timezone | VARCHAR(50) | NO | NULL | | IANA timezone name, for example Europe/London. |
| fiscal_year_start_month | INTEGER | NO | '1' | CHECK ck_companies_fiscal_year_start_month | Month in which the fiscal year starts, 1 to 12. |
| is_active | BOOLEAN | NO | 1 | | Active flag. |
| created_at | DATETIME | NO | NULL | | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL | | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_companies` (id)
- FK `fk_companies_functional_currency_code_currencies`: functional_currency_code references `currencies (code)`, no ON DELETE/UPDATE clause
- UNIQUE `uq_companies_code` (code)
- UNIQUE `uq_companies_legal_name` (legal_name)
- CHECK `ck_companies_fiscal_year_start_month`: `fiscal_year_start_month BETWEEN 1 AND 12`
- No secondary index.

---

## departments

Group-level departments (15 on Day 1), with an optional reporting line to a parent department.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| code | VARCHAR(10) | NO | NULL | UNIQUE | Department code, for example FIN. |
| name | VARCHAR(100) | NO | NULL | UNIQUE | Department name. |
| parent_department_id | INTEGER | YES | NULL | FK to departments.id; CHECK ck_departments_not_own_parent | Parent department in the reporting line. NULL for a top-level department. |
| description | TEXT | YES | NULL | | Optional description. |

Constraints and indexes:

- PK `pk_departments` (id)
- FK `fk_departments_parent_department_id_departments`: parent_department_id references `departments (id)` (self-reference), no ON DELETE/UPDATE clause
- UNIQUE `uq_departments_code` (code)
- UNIQUE `uq_departments_name` (name)
- CHECK `ck_departments_not_own_parent`: `parent_department_id <> id`
- No secondary index.

---

## users

Synthetic user accounts. Each user has one home company and one department.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| username | VARCHAR(60) | NO | NULL | UNIQUE | Login name, for example firstname.lastname. |
| email | VARCHAR(200) | NO | NULL | UNIQUE | Email address. |
| full_name | VARCHAR(150) | NO | NULL | | Full name. |
| job_title | VARCHAR(150) | NO | NULL | | Job title. |
| home_company_id | INTEGER | NO | NULL | FK to companies.id | Home legal entity. |
| department_id | INTEGER | NO | NULL | FK to departments.id | Department. |
| password_hash | VARCHAR(255) | NO | NULL | | Salted password hash. The password itself is not stored. |
| is_active | BOOLEAN | NO | 1 | | Active flag. |
| last_login_at | DATETIME | YES | NULL | | Time of last successful login, UTC. |
| created_at | DATETIME | NO | NULL | | Creation time, UTC. No database default. |

Constraints and indexes:

- PK `pk_users` (id)
- FK `fk_users_home_company_id_companies`: home_company_id references `companies (id)`, no ON DELETE/UPDATE clause
- FK `fk_users_department_id_departments`: department_id references `departments (id)`, no ON DELETE/UPDATE clause
- UNIQUE `uq_users_username` (username)
- UNIQUE `uq_users_email` (email)
- No CHECK, no secondary index.

---

## cost_centres

Cost centres per legal entity. Code format on Day 1 is `{ENTITY}-{DEPT}-{NNN}`.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| code | VARCHAR(30) | NO | NULL | UNIQUE | Cost centre code. |
| name | VARCHAR(150) | NO | NULL | | Cost centre name. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Owning legal entity. |
| department_id | INTEGER | NO | NULL | FK to departments.id | Department served. |
| owner_user_id | INTEGER | YES | NULL | FK to users.id | Budget holder. NULL where no suitable user exists in the entity. |
| is_active | BOOLEAN | NO | 1 | | Active flag. |

Constraints and indexes:

- PK `pk_cost_centres` (id)
- FK `fk_cost_centres_company_id_companies`: company_id references `companies (id)`, no ON DELETE/UPDATE clause
- FK `fk_cost_centres_department_id_departments`: department_id references `departments (id)`, no ON DELETE/UPDATE clause
- FK `fk_cost_centres_owner_user_id_users`: owner_user_id references `users (id)`, no ON DELETE/UPDATE clause
- UNIQUE `uq_cost_centres_code` (code)
- INDEX `ix_cost_centres_company_id` (company_id), non-unique

---

## roles

Roles (13 on Day 1, including SYS_ADMIN).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| code | VARCHAR(40) | NO | NULL | UNIQUE | Role code, for example FD. |
| name | VARCHAR(100) | NO | NULL | UNIQUE | Role name. |
| description | TEXT | NO | NULL | | Role description. |
| allows_group_scope | BOOLEAN | NO | '0' | | Whether the role may be assigned at group scope (user_roles.company_id NULL). |

Constraints and indexes:

- PK `pk_roles` (id)
- UNIQUE `uq_roles_code` (code)
- UNIQUE `uq_roles_name` (name)
- No FK, no CHECK, no secondary index.

---

## permissions

Permission catalogue. After the Day 2 seed it holds 13 codes: 6 from Day 1 plus the 7 Day 2 codes `gl.accounts.read`, `projects.read`, `gl.journals.read`, `gl.journals.prepare`, `gl.journals.approve`, `gl.journals.post` and `gl.ledger.read`. The Day 2 codes are inserted by `backend/app/demo_data/gl_access.py`; `access.py` is unchanged.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| code | VARCHAR(60) | NO | NULL | UNIQUE | Permission code, for example companies.read. |
| module | VARCHAR(40) | NO | NULL | | Module that owns the permission. |
| description | TEXT | NO | NULL | | Permission description. |

Constraints and indexes:

- PK `pk_permissions` (id)
- UNIQUE `uq_permissions_code` (code)
- No FK, no CHECK, no secondary index.

---

## role_permissions

Many-to-many link between roles and permissions.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| role_id | INTEGER | NO | NULL | PK (composite); FK to roles.id | Role. |
| permission_id | INTEGER | NO | NULL | PK (composite); FK to permissions.id | Permission granted to the role. |

Constraints and indexes:

- PK `pk_role_permissions` (role_id, permission_id)
- FK `fk_role_permissions_role_id_roles`: role_id references `roles (id)`, no ON DELETE/UPDATE clause
- FK `fk_role_permissions_permission_id_permissions`: permission_id references `permissions (id)`, no ON DELETE/UPDATE clause
- No secondary index.

---

## user_roles

Role assignments. A row with `company_id` NULL is a group-scope assignment.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| user_id | INTEGER | NO | NULL | FK to users.id | Assigned user. |
| role_id | INTEGER | NO | NULL | FK to roles.id | Assigned role. |
| company_id | INTEGER | YES | NULL | FK to companies.id; partial unique index | Company scope of the assignment. NULL means group scope. |
| valid_from | DATE | NO | NULL | CHECK ck_user_roles_valid_to_after_valid_from | First date the assignment applies. |
| valid_to | DATE | YES | NULL | CHECK ck_user_roles_valid_to_after_valid_from | Last date the assignment applies. NULL when not set. |

Constraints and indexes:

- PK `pk_user_roles` (id)
- FK `fk_user_roles_user_id_users`: user_id references `users (id)`, no ON DELETE/UPDATE clause
- FK `fk_user_roles_role_id_roles`: role_id references `roles (id)`, no ON DELETE/UPDATE clause
- FK `fk_user_roles_company_id_companies`: company_id references `companies (id)`, no ON DELETE/UPDATE clause
- UNIQUE `uq_user_roles_user_id_role_id_company_id` (user_id, role_id, company_id)
- CHECK `ck_user_roles_valid_to_after_valid_from`: `valid_to >= valid_from`
- UNIQUE partial INDEX `uq_user_roles_user_id_role_id_group_scope` (user_id, role_id) WHERE `company_id IS NULL`

---

## financial_periods

Monthly fiscal periods per legal entity (FY2025/26 to FY2027/28, 12 periods each, on Day 1 seed). `fiscal_year` is the year the fiscal year starts (FY2026/27 is 2026); period 1 is October of that year and period 12 is September of the next.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Legal entity the period belongs to. |
| fiscal_year | INTEGER | NO | NULL | UNIQUE with company_id, period_number | Start year of the fiscal year (FY2026/27 -> 2026). |
| period_number | INTEGER | NO | NULL | CHECK ck_financial_periods_period_number_range | Period number within the fiscal year, 1 to 12. |
| name | VARCHAR(30) | NO | NULL | | Period label, for example Oct 2026. |
| start_date | DATE | NO | NULL | Indexed with company_id | First day of the period. |
| end_date | DATE | NO | NULL | CHECK ck_financial_periods_end_after_start | Last day of the period. |
| status | VARCHAR(10) | NO | NULL | CHECK ck_financial_periods_status_values | Period status: future, open or closed. |
| closed_at | DATETIME | YES | NULL | | Time the period was closed, UTC. |

Constraints and indexes:

- PK `pk_financial_periods` (id)
- FK `fk_financial_periods_company_id_companies`: company_id references `companies (id)`, no ON DELETE/UPDATE clause
- UNIQUE `uq_financial_periods_company_id_fiscal_year_period_number` (company_id, fiscal_year, period_number)
- CHECK `ck_financial_periods_status_values`: `status IN ('future', 'open', 'closed')`
- CHECK `ck_financial_periods_end_after_start`: `end_date >= start_date`
- CHECK `ck_financial_periods_period_number_range`: `period_number BETWEEN 1 AND 12`
- INDEX `ix_financial_periods_company_id_start_date` (company_id, start_date), non-unique

---

## user_sessions

Server-side login sessions.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| token_hash | VARCHAR(64) | NO | NULL | UNIQUE | SHA-256 hash of the session token. The token itself is not stored. |
| user_id | INTEGER | NO | NULL | FK to users.id | Session owner. |
| created_at | DATETIME | NO | NULL | | Creation time, UTC. No database default. |
| expires_at | DATETIME | NO | NULL | | Expiry time, UTC. |
| revoked_at | DATETIME | YES | NULL | | Revocation time, UTC. NULL when not revoked. |

Constraints and indexes:

- PK `pk_user_sessions` (id)
- FK `fk_user_sessions_user_id_users`: user_id references `users (id)`, no ON DELETE/UPDATE clause
- UNIQUE `uq_user_sessions_token_hash` (token_hash)
- No secondary index.

---

## audit_logs

Audit trail. Day 1 records login success, login failure (no password in detail) and logout. Day 2 adds seven journal actions (`journal.created`, `journal.updated`, `journal.submitted`, `journal.rejected`, `journal.approved`, `journal.posted`, `journal.reversal_created`). No schema change: the table is unchanged by revision 0002.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| occurred_at | DATETIME | NO | NULL | | Time of the event, UTC. No database default. |
| actor_user_id | INTEGER | YES | NULL | FK to users.id | User who performed the action. NULL when no user is identified. |
| company_id | INTEGER | YES | NULL | FK to companies.id | Company context of the event, if any. |
| action | VARCHAR(60) | NO | NULL | | Action code. Day 1 values: `auth.login.succeeded`, `auth.login.failed`, `auth.logout`. Day 2 values: the seven `journal.*` actions listed above. |
| entity_type | VARCHAR(60) | NO | NULL | | Type of entity acted upon: `user` for authentication events, `journal` for journal actions. |
| entity_id | VARCHAR(60) | YES | NULL | | Identifier of the entity acted upon, as text. |
| detail_json | TEXT | YES | NULL | | Event detail as JSON text. |

Constraints and indexes:

- PK `pk_audit_logs` (id)
- FK `fk_audit_logs_actor_user_id_users`: actor_user_id references `users (id)`, no ON DELETE/UPDATE clause
- FK `fk_audit_logs_company_id_companies`: company_id references `companies (id)`, no ON DELETE/UPDATE clause
- No UNIQUE, no CHECK, no secondary index.

---

## projects

Minimal project master data (the 12 projects of the Day 2 plan) so that journal lines and ledger entries carry a real project dimension. Day 6 extends it.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| code | VARCHAR(10) | NO | NULL | UNIQUE | Project code, for example BTH. |
| name | VARCHAR(150) | NO | NULL | UNIQUE | Project name. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Legal entity that books the project. CBE is booked in MCUK. |
| location | VARCHAR(100) | NO | NULL |  | Location, for example Birmingham. |
| project_type | VARCHAR(50) | NO | NULL |  | Free-text project type, for example Infrastructure. |
| currency_code | CHAR(3) | YES | NULL | FK to currencies.code | Project currency. NULL for a multi-currency project (CBE). |
| status | VARCHAR(20) | NO | 'active' | CHECK ck_projects_status_values | Project status: active, completed or on_hold. |

Constraints and indexes:

- PK `pk_projects` (id)
- FK `fk_projects_company_id_companies`: company_id references `companies (id)`, no ON DELETE/UPDATE clause
- FK `fk_projects_currency_code_currencies`: currency_code references `currencies (code)`, no ON DELETE/UPDATE clause
- UNIQUE `uq_projects_code` (code)
- UNIQUE `uq_projects_name` (name)
- CHECK `ck_projects_status_values`: `status IN ('active', 'completed', 'on_hold')`
- INDEX `ix_projects_company_id` (company_id), non-unique

---

## chart_of_accounts

The group-wide chart of accounts: the 33 accounts of the bar's `CONVENTIONS.md` section 8, used by all three entities. Read-only in the application on Day 2; maintained by the seed.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| code | VARCHAR(4) | NO | NULL | UNIQUE; CHECK ck_chart_of_accounts_code_four_digits | Account code, exactly four digits. |
| name | VARCHAR(150) | NO | NULL | UNIQUE | Account name (the text before any parenthetical in the bar table). |
| account_type | VARCHAR(20) | NO | NULL | CHECK ck_chart_of_accounts_account_type_values | asset, liability, equity, income, cost_of_sales, expense or finance. |
| normal_side | VARCHAR(6) | NO | NULL | CHECK ck_chart_of_accounts_normal_side_values | Normal balance side: Dr, Cr or either. |
| is_contra | BOOLEAN | NO | '0' |  | True only for 1510, accumulated depreciation. No CHECK; SQLite stores 0 or 1. |
| control_type | VARCHAR(10) | YES | NULL | CHECK ck_chart_of_accounts_control_type_values | customer (1100) or supplier (2100) for a control account, else NULL. A journal line on a control account must carry a matching counterparty (engine). |
| description | TEXT | YES | NULL |  | Optional description, for example AR control. |
| is_active | BOOLEAN | NO | 1 |  | Active flag. A line on an inactive account fails journal validation. |

Constraints and indexes:

- PK `pk_chart_of_accounts` (id)
- UNIQUE `uq_chart_of_accounts_code` (code)
- UNIQUE `uq_chart_of_accounts_name` (name)
- CHECK `ck_chart_of_accounts_code_four_digits`: `code GLOB '[0-9][0-9][0-9][0-9]'`
- CHECK `ck_chart_of_accounts_account_type_values`: `account_type IN ('asset', 'liability', 'equity', 'income', 'cost_of_sales', 'expense', 'finance')`
- CHECK `ck_chart_of_accounts_normal_side_values`: `normal_side IN ('Dr', 'Cr', 'either')`
- CHECK `ck_chart_of_accounts_control_type_values`: `control_type IS NULL OR control_type IN ('customer', 'supplier')`
- No FK, no secondary index.

---

## journal_sequences

Last journal number issued per company, series, year and calendar month. Gives the gapless `MJ-{entity}-{YYYY}-{MM}-{NNNN}` numbering. A row is created when the first journal of a month is numbered, and updated by an `UPDATE ... last_number + 1` before it is read, so the SQLite write lock serialises two submitters.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| company_id | INTEGER | NO | NULL | PK (composite); FK to companies.id | Company the sequence belongs to. |
| series | VARCHAR(10) | NO | NULL | PK (composite) | Number series. `MJ` (manual journal) is the only series. |
| year | INTEGER | NO | NULL | PK (composite) | Calendar year of the journal's GL date. |
| month | INTEGER | NO | NULL | PK (composite) | Calendar month (1 to 12) of the journal's GL date. No CHECK. |
| last_number | INTEGER | NO | NULL |  | Last sequence number issued. No CHECK. |

Constraints and indexes:

- PK `pk_journal_sequences` (company_id, series, year, month)
- FK `fk_journal_sequences_company_id_companies`: company_id references `companies (id)`, no ON DELETE/UPDATE clause
- No CHECK, no secondary index.

---

## journal_headers

One row per manual journal or reversal. Holds the workflow state, who did each step and when, the stored totals and the rejection record. Amounts are integer minor units in the company's functional currency. There is no separate approvals table: the approval history is the `approved_*`, `posted_*` and `rejected_*` columns plus the `audit_logs` rows.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed (company_id, status) and (company_id, gl_date) | Company that owns the journal. |
| journal_number | VARCHAR(30) | YES | NULL | UNIQUE | MJ-{entity prefix UK, EU or ME}-YYYY-MM-NNNN. NULL while the journal is a draft; assigned at first submission (or when a reversal is created), including for journals that are then rejected. |
| source | VARCHAR(20) | NO | 'manual' | CHECK ck_journal_headers_source_values | Origin of the journal. `manual` is the only value on Day 2. |
| journal_type | VARCHAR(20) | NO | NULL | CHECK ck_journal_headers_journal_type_values | standard, accrual, prepayment, reclassification, correction or reversal. The API refuses reversal as an input type; it is set only by the reverse action. |
| gl_date | DATE | NO | NULL | indexed with company_id | General ledger date; decides the financial period. |
| period_id | INTEGER | NO | NULL | FK to financial_periods.id | Financial period containing gl_date. Refreshed when a draft is edited. |
| description | VARCHAR(500) | NO | NULL |  | Journal description, 1 to 500 characters (enforced by the API and engine, not the database). |
| reference | VARCHAR(50) | YES | NULL |  | Optional header reference, up to 50 characters (API and engine). A reversal carries the original's journal number. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | The company's functional currency; every Day 2 journal is in it. |
| status | VARCHAR(20) | NO | 'draft' | CHECK ck_journal_headers_status_values; indexed with company_id | draft, pending_approval, approved, posted or rejected. |
| total_debit_minor | INTEGER | NO | '0' | CHECK ck_journal_headers_total_debit_non_negative | Sum of debit lines, functional minor units. Written when lines are saved and recomputed at submit. |
| total_credit_minor | INTEGER | NO | '0' | CHECK ck_journal_headers_total_credit_non_negative | Sum of credit lines, functional minor units. |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; in CHECK ck_journal_headers_approver_not_preparer | User who prepared the journal. |
| prepared_at | DATETIME | NO | NULL |  | Time the draft was created, UTC. |
| submitted_at | DATETIME | YES | NULL |  | Time of submission, UTC. Set even when the submission is rejected by validation. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; in CHECK ck_journal_headers_approver_not_preparer | Approver. The CHECK requires it to differ from prepared_by_user_id; it passes while this column is NULL. |
| approved_at | DATETIME | YES | NULL |  | Time of approval, UTC. |
| posted_by_user_id | INTEGER | YES | NULL | FK to users.id | User who posted the journal. May be the preparer. |
| posted_at | DATETIME | YES | NULL |  | Time of posting, UTC; equals posted_at on its ledger entries. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id | Approver who rejected the journal. NULL for a validation rejection (the system rejected it). |
| rejected_at | DATETIME | YES | NULL |  | Time of rejection, UTC. |
| rejection_source | VARCHAR(20) | YES | NULL | CHECK ck_journal_headers_rejection_source_values | validation or approver; NULL unless rejected. |
| rejection_reasons_json | TEXT | YES | NULL |  | JSON list of {code, message} objects explaining the rejection; NULL unless rejected. |
| reverses_journal_id | INTEGER | YES | NULL | FK to journal_headers.id (self); partial UNIQUE index | For a reversal, the posted journal it reverses; NULL otherwise. |
| reversal_reason | VARCHAR(500) | YES | NULL |  | Reason given when the reversal was requested, 3 to 500 characters (engine). |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_journal_headers` (id)
- FK `fk_journal_headers_company_id_companies`: company_id references `companies (id)`
- FK `fk_journal_headers_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_journal_headers_period_id_financial_periods`: period_id references `financial_periods (id)`
- FK `fk_journal_headers_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_journal_headers_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_journal_headers_posted_by_user_id_users`: posted_by_user_id references `users (id)`
- FK `fk_journal_headers_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- FK `fk_journal_headers_reverses_journal_id_journal_headers`: reverses_journal_id references `journal_headers (id)` (self-reference). None of the FKs has an ON DELETE/UPDATE clause.
- UNIQUE `uq_journal_headers_journal_number` (journal_number). Several NULLs (drafts) are allowed because NULLs are distinct in SQLite.
- CHECK `ck_journal_headers_source_values`: `source IN ('manual')`
- CHECK `ck_journal_headers_journal_type_values`: `journal_type IN ('standard', 'accrual', 'prepayment', 'reclassification', 'correction', 'reversal')`
- CHECK `ck_journal_headers_status_values`: `status IN ('draft', 'pending_approval', 'approved', 'posted', 'rejected')`
- CHECK `ck_journal_headers_rejection_source_values`: `rejection_source IS NULL OR rejection_source IN ('validation', 'approver')`
- CHECK `ck_journal_headers_total_debit_non_negative`: `total_debit_minor >= 0`
- CHECK `ck_journal_headers_total_credit_non_negative`: `total_credit_minor >= 0`
- CHECK `ck_journal_headers_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id` (segregation of duties; NULL approver passes, see `DATABASE_DESIGN.md` section 3.4)
- INDEX `ix_journal_headers_company_id_status` (company_id, status), non-unique
- INDEX `ix_journal_headers_company_id_gl_date` (company_id, gl_date), non-unique
- UNIQUE partial INDEX `uq_journal_headers_reverses_journal_id_live` (reverses_journal_id) WHERE `status <> 'rejected'`: at most one live (not rejected) reversal per journal
- Triggers: `trg_journal_headers_final_no_update`, `trg_journal_headers_draft_only_delete` (see the trigger list below)

---

## journal_lines

Lines of a journal. Each line is one side (Dr or Cr) of one account with a positive amount, its transaction currency and amount, the rate used (4 dp text), the functional amount and the analysis dimensions.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| journal_id | INTEGER | NO | NULL | FK to journal_headers.id; UNIQUE with line_number | Parent journal. |
| line_number | INTEGER | NO | NULL | UNIQUE with journal_id | Position in the journal, from 1. |
| account_id | INTEGER | NO | NULL | FK to chart_of_accounts.id | Account posted to. |
| side | VARCHAR(2) | NO | NULL | CHECK ck_journal_lines_side_values | Dr or Cr. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Transaction currency. The API accepts only the company's functional currency on Day 2. |
| transaction_amount_minor | INTEGER | NO | NULL | CHECK ck_journal_lines_transaction_amount_non_negative | Amount in the transaction currency, integer minor units. The API requires 1 to 10^13. |
| exchange_rate | VARCHAR(20) | NO | NULL |  | Functional units per 1 transaction unit as 4 dp text, for example 1.0000. Text, never a float. The database does not check the format. |
| functional_amount_minor | INTEGER | NO | NULL | CHECK ck_journal_lines_functional_amount_non_negative | Amount in the company's functional currency, integer minor units: HALF_UP(transaction amount x rate). |
| description | VARCHAR(200) | YES | NULL |  | Optional line description, up to 200 characters (API and engine). |
| project_id | INTEGER | YES | NULL | FK to projects.id | Project dimension. Must belong to the journal's company (engine). |
| cost_centre_id | INTEGER | YES | NULL | FK to cost_centres.id | Cost centre dimension. Must belong to the journal's company (engine). |
| counterparty_type | VARCHAR(10) | YES | NULL | CHECK ck_journal_lines_counterparty_type_values | customer or supplier. Required, with counterparty_code, on control accounts 1100 and 2100 (engine). |
| counterparty_code | VARCHAR(30) | YES | NULL |  | Customer or supplier code as text, up to 30 characters. No reference check until Day 3 creates the master data. |
| reference | VARCHAR(50) | YES | NULL |  | Optional line reference, up to 50 characters, for example GRN-UK-2026-0877. |

Constraints and indexes:

- PK `pk_journal_lines` (id)
- FK `fk_journal_lines_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- FK `fk_journal_lines_account_id_chart_of_accounts`: account_id references `chart_of_accounts (id)`
- FK `fk_journal_lines_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_journal_lines_project_id_projects`: project_id references `projects (id)`
- FK `fk_journal_lines_cost_centre_id_cost_centres`: cost_centre_id references `cost_centres (id)`. None of the FKs has an ON DELETE/UPDATE clause.
- UNIQUE `uq_journal_lines_journal_id_line_number` (journal_id, line_number); its auto-index also serves lookups by journal_id
- CHECK `ck_journal_lines_side_values`: `side IN ('Dr', 'Cr')`
- CHECK `ck_journal_lines_counterparty_type_values`: `counterparty_type IS NULL OR counterparty_type IN ('customer', 'supplier')`
- CHECK `ck_journal_lines_transaction_amount_non_negative`: `transaction_amount_minor >= 0`
- CHECK `ck_journal_lines_functional_amount_non_negative`: `functional_amount_minor >= 0`
- No secondary index.
- Triggers: `trg_journal_lines_draft_only_insert`, `trg_journal_lines_draft_only_update`, `trg_journal_lines_draft_only_delete` (see the trigger list below)

---

## ledger_entries

The general ledger: one immutable row per line of a posted journal, written in the same transaction that posts the journal. The trial balance and the account ledger are computed from this table only, so drafts, pending and rejected journals never appear in them.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed (company_id, account_id, gl_date) and (company_id, gl_date) | Company the entry belongs to. |
| journal_id | INTEGER | NO | NULL | FK to journal_headers.id | Posted journal the entry came from. |
| journal_line_id | INTEGER | NO | NULL | UNIQUE; FK to journal_lines.id | Source journal line. Unique: a line reaches the ledger at most once. |
| account_id | INTEGER | NO | NULL | FK to chart_of_accounts.id; indexed with company_id, gl_date | Account. |
| period_id | INTEGER | NO | NULL | FK to financial_periods.id | Financial period of the GL date. |
| gl_date | DATE | NO | NULL | indexed (company_id, account_id, gl_date) and (company_id, gl_date) | General ledger date of the journal. |
| debit_minor | INTEGER | NO | NULL | CHECK ck_ledger_entries_amounts_non_negative; CHECK ck_ledger_entries_exactly_one_side | Debit amount, functional minor units; 0 on a credit entry. |
| credit_minor | INTEGER | NO | NULL | CHECK ck_ledger_entries_amounts_non_negative; CHECK ck_ledger_entries_exactly_one_side | Credit amount, functional minor units; 0 on a debit entry. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Functional currency of the company (the currency of debit_minor and credit_minor). |
| transaction_currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Transaction currency of the source line. |
| transaction_amount_minor | INTEGER | NO | NULL |  | Transaction amount of the source line, integer minor units. |
| project_id | INTEGER | YES | NULL | FK to projects.id | Project dimension, copied from the line. |
| cost_centre_id | INTEGER | YES | NULL | FK to cost_centres.id | Cost centre dimension, copied from the line. |
| counterparty_type | VARCHAR(10) | YES | NULL |  | Copied from the line. No CHECK on this table. |
| counterparty_code | VARCHAR(30) | YES | NULL |  | Copied from the line. |
| reference | VARCHAR(50) | YES | NULL |  | Line reference, copied from the line. |
| posted_at | DATETIME | NO | NULL |  | Time of posting, UTC. No database default. |

Constraints and indexes:

- PK `pk_ledger_entries` (id)
- FK `fk_ledger_entries_company_id_companies`: company_id references `companies (id)`
- FK `fk_ledger_entries_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- FK `fk_ledger_entries_journal_line_id_journal_lines`: journal_line_id references `journal_lines (id)`
- FK `fk_ledger_entries_account_id_chart_of_accounts`: account_id references `chart_of_accounts (id)`
- FK `fk_ledger_entries_period_id_financial_periods`: period_id references `financial_periods (id)`
- FK `fk_ledger_entries_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_ledger_entries_transaction_currency_code_currencies`: transaction_currency_code references `currencies (code)`
- FK `fk_ledger_entries_project_id_projects`: project_id references `projects (id)`
- FK `fk_ledger_entries_cost_centre_id_cost_centres`: cost_centre_id references `cost_centres (id)`. None of the FKs has an ON DELETE/UPDATE clause.
- UNIQUE `uq_ledger_entries_journal_line_id` (journal_line_id)
- CHECK `ck_ledger_entries_amounts_non_negative`: `debit_minor >= 0 AND credit_minor >= 0`
- CHECK `ck_ledger_entries_exactly_one_side`: `(debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0)`
- INDEX `ix_ledger_entries_company_id_account_id_gl_date` (company_id, account_id, gl_date), non-unique: serves the account ledger and the trial balance
- INDEX `ix_ledger_entries_company_id_gl_date` (company_id, gl_date), non-unique
- Triggers: `trg_ledger_entries_no_update`, `trg_ledger_entries_no_delete` (see the trigger list below)

---

## Day 2 triggers

Seven SQLite triggers, created by raw SQL in `0002_day2_general_ledger` and dropped by its `downgrade`. They are the database's own immutability rules and apply to every writer, including the seed and raw SQL. Each is `BEFORE` the event and ends in `RAISE(ABORT, ...)`, so the statement fails with an integrity error.

| Trigger | Table and event | Fires when | Message | What it prevents |
|---|---|---|---|---|
| `trg_ledger_entries_no_update` | `ledger_entries`, UPDATE | always | `ledger_entries are immutable: update refused` | Any change to a posted ledger entry. |
| `trg_ledger_entries_no_delete` | `ledger_entries`, DELETE | always | `ledger_entries are immutable: delete refused` | Deleting a ledger entry. |
| `trg_journal_lines_draft_only_insert` | `journal_lines`, INSERT | the new line's parent journal is not `draft` | `journal lines can only be added to a draft journal` | Adding a line to a submitted, approved, posted or rejected journal. |
| `trg_journal_lines_draft_only_update` | `journal_lines`, UPDATE | the parent journal of the old row or of the new row is not `draft` | `journal lines can only be changed while the journal is a draft` | Editing a line after submission, or moving a line into a non-draft journal. |
| `trg_journal_lines_draft_only_delete` | `journal_lines`, DELETE | the parent journal is not `draft` | `journal lines can only be deleted while the journal is a draft` | Deleting lines of a non-draft journal. |
| `trg_journal_headers_final_no_update` | `journal_headers`, UPDATE | the old row's status is `posted` or `rejected` | `a posted or rejected journal cannot be changed` | Any change to a posted or rejected journal header (including its status). |
| `trg_journal_headers_draft_only_delete` | `journal_headers`, DELETE | the old row's status is not `draft` | `only a draft journal can be deleted` | Deleting a submitted, approved, posted or rejected journal. |

Consequences worth knowing:

- A posted journal, all of its lines and all of its ledger entries are frozen. The only correction is a reversal journal.
- The database does not stop a header in `pending_approval` or `approved` being edited by raw SQL, and it does not restrict INSERT into `ledger_entries`. The application paths cannot do either (logged in `docs/stage-reports/day-02-backlog.md`, B2-P1-3).
- `seed --reset` has to empty these tables. Inside its single transaction it reads the trigger definitions from `sqlite_master`, drops them, deletes every row, and recreates them; a failure rolls everything back, triggers included (`backend/app/demo_data/seed.py`, `delete_all_rows`).

---

## alembic_version

Alembic's revision table. It stands in for `schema_migrations` named in the Day 1 plan. After `alembic upgrade head` it holds one row with `version_num` = `0002_day2_general_ledger` (`0001_day1_foundation` after revision 0001 only). It is created by Alembic, not by revision 0001, so it is not in either migration's `upgrade()`.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| version_num | VARCHAR(32) | NO | NULL | PK (`alembic_version_pkc`) | Current revision identifier. |
