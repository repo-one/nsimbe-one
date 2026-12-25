# Data dictionary (migrations 0001_day1_foundation, 0002_day2_general_ledger and 0003_day3_ap_ar_contractors)

Source: `backend/migrations/versions/0001_day1_foundation.py` (13 tables), `backend/migrations/versions/0002_day2_general_ledger.py` (6 tables and 7 triggers) and `backend/migrations/versions/0003_day3_ap_ar_contractors.py` (rebuilds `journal_headers`, `journal_lines` and `ledger_entries`; creates 21 tables, 4 ledger-hardening triggers and 74 document-integrity triggers; recreates the 7 Day 2 triggers). Purpose text follows `docs/architecture/day-01-plan.md`, `day-02-plan.md` and `day-03-plan.md`; where the code differs from a plan, the code is described. Types are as declared in the migration. Nullability and defaults are as in the migrated SQLite schema.

Conventions used below:

- No foreign key declares `ON DELETE` or `ON UPDATE`, so SQLite's default `NO ACTION` applies to every FK.
- Primary key and UNIQUE constraints are backed by SQLite auto-indexes named `sqlite_autoindex_<table>_<n>`. They are listed here under their constraint names.
- `NULL` in the Default column means no default is declared.

Tables are listed in dependency order: the 13 Day 1 tables, then the 6 Day 2 tables (the three ledger tables as they are after revision 0003), then the 21 Day 3 tables, then the triggers (Day 2, Day 3 ledger hardening, Day 3 document integrity), then `alembic_version`. 41 tables in all: 40 application tables and `alembic_version`.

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

One row per journal: a manual journal, a reversal, or (from Day 3) a sub-ledger journal posted by AP or AR (`source` other than `manual`). Holds the workflow state, who did each step and when, the stored totals and the rejection record. Amounts are integer minor units in the company's functional currency. There is no separate approvals table: the approval history is the `approved_*`, `posted_*` and `rejected_*` columns plus the `audit_logs` rows.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed (company_id, status) and (company_id, gl_date) | Company that owns the journal. |
| journal_number | VARCHAR(30) | YES | NULL | UNIQUE | MJ-{entity prefix UK, EU or ME}-YYYY-MM-NNNN for manual journals; AP-{prefix}-YYYY-MM-NNNN or AR-{prefix}-YYYY-MM-NNNN for sub-ledger journals (series AP and AR in `journal_sequences`). NULL while the journal is a draft; assigned at first submission (or when a reversal is created), including for journals that are then rejected. |
| source | VARCHAR(20) | NO | 'manual' | CHECK ck_journal_headers_source_values | Origin of the journal: `manual`, `ap_invoice`, `ap_credit_note`, `ap_payment`, `ar_invoice` or `ar_receipt`. Sub-ledger journals cannot be reversed through the journal reverse endpoint (409 `subledger_journal`); the correction goes through the source document. |
| source_reference | VARCHAR(50) | YES | NULL | | Added by revision 0003. Reference of the source document: the supplier invoice number (the SB- number for a self-bill), the supplier credit note number, the payment number PAY-..., the customer invoice number or the receipt number; NULL for manual journals. With `source`, links a journal back to its document; the document's `journal_id` links forward. |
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
- CHECK `ck_journal_headers_source_values`: `source IN ('manual', 'ap_invoice', 'ap_credit_note', 'ap_payment', 'ar_invoice', 'ar_receipt')`
- CHECK `ck_journal_headers_journal_type_values`: `journal_type IN ('standard', 'accrual', 'prepayment', 'reclassification', 'correction', 'reversal')`
- CHECK `ck_journal_headers_status_values`: `status IN ('draft', 'pending_approval', 'approved', 'posted', 'rejected')`
- CHECK `ck_journal_headers_rejection_source_values`: `rejection_source IS NULL OR rejection_source IN ('validation', 'approver')`
- CHECK `ck_journal_headers_total_debit_non_negative`: `total_debit_minor >= 0`
- CHECK `ck_journal_headers_total_credit_non_negative`: `total_credit_minor >= 0`
- CHECK `ck_journal_headers_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id` (segregation of duties; NULL approver passes, see `DATABASE_DESIGN.md` section 3.4)
- CHECK `ck_journal_headers_approved_has_distinct_approver`: `status NOT IN ('approved', 'posted') OR (approved_by_user_id IS NOT NULL AND approved_by_user_id <> prepared_by_user_id)` (added by 0003: an approved or posted journal must have an approver, who is not the preparer; closes the NULL-approver gap)
- CHECK `ck_journal_headers_posted_has_poster`: `status <> 'posted' OR (posted_by_user_id IS NOT NULL AND posted_at IS NOT NULL)` (added by 0003)
- INDEX `ix_journal_headers_company_id_status` (company_id, status), non-unique
- INDEX `ix_journal_headers_company_id_gl_date` (company_id, gl_date), non-unique
- UNIQUE partial INDEX `uq_journal_headers_reverses_journal_id_live` (reverses_journal_id) WHERE `status <> 'rejected'`: at most one live (not rejected) reversal per journal
- Triggers: `trg_journal_headers_final_no_update`, `trg_journal_headers_draft_only_delete` (Day 2); `trg_journal_headers_insert_draft_only`, `trg_journal_headers_workflow_columns_only`, `trg_journal_headers_status_transitions` (Day 3) (see the trigger lists below)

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
| counterparty_type | VARCHAR(10) | YES | NULL | CHECK ck_journal_lines_counterparty_type_values | customer, supplier or contractor (contractor added by 0003). Required, with counterparty_code, on control accounts 1100, 1110 and 2100 (engine); from Day 3 the code must exist in the journal company's master data with that type (engine). |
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
- CHECK `ck_journal_lines_counterparty_type_values`: `counterparty_type IS NULL OR counterparty_type IN ('customer', 'supplier', 'contractor')`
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
| counterparty_type | VARCHAR(10) | YES | NULL | CHECK ck_ledger_entries_counterparty_type_values | Copied from the line: customer, supplier or contractor. The CHECK was added by 0003. |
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
- CHECK `ck_ledger_entries_counterparty_type_values`: `counterparty_type IS NULL OR counterparty_type IN ('customer', 'supplier', 'contractor')`
- Triggers: `trg_ledger_entries_no_update`, `trg_ledger_entries_no_delete` (Day 2); `trg_ledger_entries_match_line` (Day 3) (see the trigger lists below)

---

## exchange_rates

Synthetic daily exchange rates: functional-currency units per one unit of the transaction currency, one row per currency pair and date. Day 3 seeds exactly the eight EURGBP rows of the bar (`CONVENTIONS.md` section 4). Lookup is by exact date; there is no nearest-date fallback (Day 5 adds rate maintenance).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| from_currency | CHAR(3) | NO | NULL | FK to currencies.code; in UNIQUE uq_exchange_rates_from_currency_to_currency_rate_date; CHECK ck_exchange_rates_pair_differs | Transaction currency (the currency being converted). |
| to_currency | CHAR(3) | NO | NULL | FK to currencies.code; in UNIQUE uq_exchange_rates_from_currency_to_currency_rate_date; CHECK ck_exchange_rates_pair_differs | Functional currency the rate converts into. The CHECK requires it to differ from from_currency. |
| rate_date | DATE | NO | NULL | in UNIQUE uq_exchange_rates_from_currency_to_currency_rate_date; indexed | Date the rate applies to; documents use their own document date. |
| rate | VARCHAR(20) | NO | NULL | CHECK ck_exchange_rates_rate_format | Rate as 4 dp text, for example '0.8650'; greater than zero. Text so that no float enters the money path. |
| rate_type | VARCHAR(10) | NO | 'daily' | CHECK ck_exchange_rates_rate_type_values | daily or closing; informational on Day 3. |
| source | VARCHAR(30) | NO | NULL |  | Where the rate came from. `synthetic_bar` for the seeded rates; they are synthetic, not market data. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |

Constraints and indexes:

- PK `pk_exchange_rates` (id)
- FK `fk_exchange_rates_from_currency_currencies`: from_currency references `currencies (code)`
- FK `fk_exchange_rates_to_currency_currencies`: to_currency references `currencies (code)`
- UNIQUE `uq_exchange_rates_from_currency_to_currency_rate_date` (from_currency, to_currency, rate_date)
- CHECK `ck_exchange_rates_pair_differs`: `from_currency <> to_currency`
- CHECK `ck_exchange_rates_rate_format`: `rate GLOB '[0-9]*' AND rate NOT GLOB '*[^0-9.]*' AND rate NOT GLOB '*.*.*' AND rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(rate AS REAL) > 0`
- CHECK `ck_exchange_rates_rate_type_values`: `rate_type IN ('daily', 'closing')`
- INDEX `ix_exchange_rates_rate_date` (rate_date)

---

## suppliers

Suppliers of one company. The code is the journal counterparty code for AP postings and is unique across the whole group.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; in UNIQUE uq_suppliers_company_id_name; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| code | VARCHAR(30) | NO | NULL | UNIQUE; CHECK ck_suppliers_code_format | Supplier code SUP-{CC}-{X}: CC two upper-case letters, X 2 to 12 of A-Z0-9 (CHECK ck_suppliers_code_format). Unique group-wide; used as counterparty_code on journal lines. |
| name | VARCHAR(200) | NO | NULL | in UNIQUE uq_suppliers_company_id_name | Supplier name; unique within the company. |
| country_code | CHAR(2) | NO | NULL |  | Two-letter country code. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Currency the supplier invoices in; invoices must use it. |
| payment_terms_days | INTEGER | NO | NULL | CHECK ck_suppliers_payment_terms_range | Payment terms in days (0 to 180); due date defaults to invoice date plus this. |
| supplier_type | VARCHAR(20) | NO | NULL | CHECK ck_suppliers_supplier_type_values | materials, subcontractor, plant, services, utilities or other. |
| is_active | BOOLEAN | NO | 1 | indexed | Active flag; an inactive supplier is refused on new purchase orders and supplier invoices (engine rule). |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_suppliers` (id)
- FK `fk_suppliers_company_id_companies`: company_id references `companies (id)`
- FK `fk_suppliers_currency_code_currencies`: currency_code references `currencies (code)`
- UNIQUE `uq_suppliers_company_id_name` (company_id, name)
- UNIQUE `uq_suppliers_code` (code)
- CHECK `ck_suppliers_code_format`: `code GLOB 'SUP-[A-Z][A-Z]-*' AND substr(code, 8) NOT GLOB '*[^A-Z0-9]*' AND length(code) BETWEEN 9 AND 19`
- CHECK `ck_suppliers_payment_terms_range`: `payment_terms_days BETWEEN 0 AND 180`
- CHECK `ck_suppliers_supplier_type_values`: `supplier_type IN ('materials', 'subcontractor', 'plant', 'services', 'utilities', 'other')`
- INDEX `ix_suppliers_company_id_is_active` (company_id, is_active)

---

## customers

Customers of one company. The code is the journal counterparty code for AR postings (1100 and 1110) and is unique across the whole group.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; in UNIQUE uq_customers_company_id_name; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| code | VARCHAR(30) | NO | NULL | UNIQUE; CHECK ck_customers_code_format | Customer code CUS-{CC}-{X} (CHECK ck_customers_code_format). Unique group-wide; used as counterparty_code on journal lines. |
| name | VARCHAR(200) | NO | NULL | in UNIQUE uq_customers_company_id_name | Customer name; unique within the company. |
| country_code | CHAR(2) | NO | NULL |  | Two-letter country code. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Currency the customer is invoiced in. |
| payment_terms_days | INTEGER | NO | NULL | CHECK ck_customers_payment_terms_range | Payment terms in days (0 to 180); invoice due date defaults to invoice date plus this. |
| credit_limit_minor | INTEGER | YES | NULL | CHECK ck_customers_credit_limit | Optional credit limit in minor units of the customer's currency; NULL means none set. Recorded only: no Day 3 control enforces it. |
| is_active | BOOLEAN | NO | 1 | indexed | Active flag. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_customers` (id)
- FK `fk_customers_company_id_companies`: company_id references `companies (id)`
- FK `fk_customers_currency_code_currencies`: currency_code references `currencies (code)`
- UNIQUE `uq_customers_company_id_name` (company_id, name)
- UNIQUE `uq_customers_code` (code)
- CHECK `ck_customers_code_format`: `code GLOB 'CUS-[A-Z][A-Z]-*' AND substr(code, 8) NOT GLOB '*[^A-Z0-9]*' AND length(code) BETWEEN 9 AND 19`
- CHECK `ck_customers_payment_terms_range`: `payment_terms_days BETWEEN 0 AND 180`
- CHECK `ck_customers_credit_limit`: `credit_limit_minor IS NULL OR credit_limit_minor >= 0`
- INDEX `ix_customers_company_id_is_active` (company_id, is_active)

---

## contractors

Individual or company contractors engaged by one company, paid through self-billed invoices raised from approved timesheets. The code is the journal counterparty code (type contractor) on account 2100.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| code | VARCHAR(30) | NO | NULL | UNIQUE; CHECK ck_contractors_code_format | Contractor code CON-{CC}-{X} (CHECK ck_contractors_code_format). Unique group-wide. |
| name | VARCHAR(200) | NO | NULL |  | Contractor name (person or trading name). |
| contact_name | VARCHAR(100) | YES | NULL |  | Optional contact person. |
| engagement_type | VARCHAR(20) | NO | NULL | CHECK ck_contractors_engagement_values | limited_company, umbrella or sole_trader. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Currency the contractor is paid in. |
| payment_terms_days | INTEGER | NO | NULL | CHECK ck_contractors_payment_terms_range | Payment terms in days (0 to 180) for self-billed invoices. |
| is_active | BOOLEAN | NO | 1 | indexed | Active flag. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_contractors` (id)
- FK `fk_contractors_company_id_companies`: company_id references `companies (id)`
- FK `fk_contractors_currency_code_currencies`: currency_code references `currencies (code)`
- UNIQUE `uq_contractors_code` (code)
- CHECK `ck_contractors_code_format`: `code GLOB 'CON-[A-Z][A-Z]-*' AND substr(code, 8) NOT GLOB '*[^A-Z0-9]*' AND length(code) BETWEEN 9 AND 19`
- CHECK `ck_contractors_payment_terms_range`: `payment_terms_days BETWEEN 0 AND 180`
- CHECK `ck_contractors_engagement_values`: `engagement_type IN ('limited_company', 'umbrella', 'sole_trader')`
- INDEX `ix_contractors_company_id_is_active` (company_id, is_active)

---

## contractor_assignments

A contractor's assignment to a project: dates, hourly rate and the named user who approves their timesheets. Hours are valid only inside the assignment dates.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| assignment_number | VARCHAR(30) | NO | NULL | UNIQUE | ASG-{CC}-{YYYY}-{NNN}, unique; assigned by the application or entered to continue an old series. |
| contractor_id | INTEGER | NO | NULL | FK to contractors.id; indexed | The contractor. |
| project_id | INTEGER | NO | NULL | FK to projects.id; indexed | Project the work is charged to (the project dimension on the self-bill's 5200 line). |
| description | VARCHAR(200) | NO | NULL |  | Free-text description. |
| start_date | DATE | NO | NULL | CHECK ck_contractor_assignments_end_after_start | First day of the assignment. |
| end_date | DATE | NO | NULL | CHECK ck_contractor_assignments_end_after_start | Last day of the assignment; the CHECK requires it not to be before start_date. |
| hourly_rate_minor | INTEGER | NO | NULL | CHECK ck_contractor_assignments_hourly_rate_positive | Hourly rate in minor units of currency_code; greater than zero. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Currency of the rate. |
| approver_user_id | INTEGER | NO | NULL | FK to users.id | The only user who may approve timesheets of this assignment (also needs timesheets.approve in the company; must differ from the recorder, enforced on the timesheet). |
| status | VARCHAR(10) | NO | 'active' | CHECK ck_contractor_assignments_status_values; indexed | active or ended. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_contractor_assignments` (id)
- FK `fk_contractor_assignments_company_id_companies`: company_id references `companies (id)`
- FK `fk_contractor_assignments_contractor_id_contractors`: contractor_id references `contractors (id)`
- FK `fk_contractor_assignments_project_id_projects`: project_id references `projects (id)`
- FK `fk_contractor_assignments_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_contractor_assignments_approver_user_id_users`: approver_user_id references `users (id)`
- UNIQUE `uq_contractor_assignments_assignment_number` (assignment_number)
- CHECK `ck_contractor_assignments_end_after_start`: `end_date >= start_date`
- CHECK `ck_contractor_assignments_hourly_rate_positive`: `hourly_rate_minor > 0`
- CHECK `ck_contractor_assignments_status_values`: `status IN ('active', 'ended')`
- INDEX `ix_contractor_assignments_company_id_status` (company_id, status)
- INDEX `ix_contractor_assignments_contractor_id` (contractor_id)
- INDEX `ix_contractor_assignments_project_id` (project_id)

---

## purchase_orders

Purchase orders. Draft, then pending approval, then approved by a second user. Approved orders are frozen except for closing or cancelling. The total is the sum of the line values.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| po_number | VARCHAR(30) | NO | NULL | UNIQUE | PO-{CC}-{YYYY}-{NNNN} (order-date year), unique. |
| supplier_id | INTEGER | NO | NULL | FK to suppliers.id; indexed | Supplier ordered from; must belong to the same company (trigger). |
| order_date | DATE | NO | NULL | indexed | Order date; its year is the year of the PO number. |
| expected_delivery_date | DATE | YES | NULL |  | Optional expected delivery date. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Order currency; supplier invoices matched to the order must use it. |
| description | VARCHAR(500) | YES | NULL |  | Free-text description. |
| total_minor | INTEGER | NO | '0' | CHECK ck_purchase_orders_total_non_negative | Sum of the line amounts, minor units. Must equal the lines and be greater than zero on submission (trigger). |
| status | VARCHAR(20) | NO | 'draft' | CHECK ck_purchase_orders_status_values, ck_purchase_orders_approved_has_approver, ck_purchase_orders_rejected_has_reason; indexed | draft, pending_approval, approved, rejected, cancelled or closed (closed is allowed by the CHECK and the triggers but no Day 3 workflow sets it). |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_purchase_orders_approver_not_preparer | User who prepared the purchase order. The approver CHECK requires a different user. |
| prepared_at | DATETIME | NO | NULL |  | Time the draft purchase order was created, UTC. |
| submitted_at | DATETIME | YES | NULL |  | Time of submission for approval, UTC; NULL while a draft. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_purchase_orders_approver_not_preparer, ck_purchase_orders_approved_has_approver | Approving user. The CHECK requires it to differ from the preparer (it passes while this column is NULL). |
| approved_at | DATETIME | YES | NULL |  | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id | User who rejected the document. |
| rejected_at | DATETIME | YES | NULL |  | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_purchase_orders_rejected_has_reason | Reason given on rejection; a CHECK requires it when the status is rejected. |
| cancelled_at | DATETIME | YES | NULL |  | Time the document was cancelled, UTC. |
| closed_at | DATETIME | YES | NULL |  | Time the order was closed, UTC. Reserved: no Day 3 workflow closes an order, so it stays NULL (see Plan vs implementation in DATABASE_DESIGN.md). |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_purchase_orders` (id)
- FK `fk_purchase_orders_company_id_companies`: company_id references `companies (id)`
- FK `fk_purchase_orders_supplier_id_suppliers`: supplier_id references `suppliers (id)`
- FK `fk_purchase_orders_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_purchase_orders_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_purchase_orders_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_purchase_orders_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- UNIQUE `uq_purchase_orders_po_number` (po_number)
- CHECK `ck_purchase_orders_status_values`: `status IN ('draft', 'pending_approval', 'approved', 'rejected', 'cancelled', 'closed')`
- CHECK `ck_purchase_orders_total_non_negative`: `total_minor >= 0`
- CHECK `ck_purchase_orders_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_purchase_orders_approved_has_approver`: `status <> 'approved' OR approved_by_user_id IS NOT NULL`
- CHECK `ck_purchase_orders_rejected_has_reason`: `status <> 'rejected' OR rejection_reason IS NOT NULL`
- INDEX `ix_purchase_orders_company_id_order_date` (company_id, order_date)
- INDEX `ix_purchase_orders_company_id_status` (company_id, status)
- INDEX `ix_purchase_orders_supplier_id` (supplier_id)
- Triggers: `trg_purchase_orders_approved_frozen`, `trg_purchase_orders_draft_only_delete`, `trg_purchase_orders_insert_draft_only`, `trg_purchase_orders_party_insert`, `trg_purchase_orders_party_update`, `trg_purchase_orders_status_after_approval`, `trg_purchase_orders_total_matches_lines` (see the Day 3 trigger list below)

---

## purchase_order_lines

Lines of a purchase order. Editable only while the order is a draft (triggers). Amount = HALF_UP(quantity x unit price / 100) (CHECK).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| purchase_order_id | INTEGER | NO | NULL | FK to purchase_orders.id; in UNIQUE uq_purchase_order_lines_purchase_order_id_line_number | Parent order. |
| line_number | INTEGER | NO | NULL | in UNIQUE uq_purchase_order_lines_purchase_order_id_line_number | Line number within the order; unique per order. |
| description | VARCHAR(200) | NO | NULL |  | Line description (up to 200 characters). |
| account_id | INTEGER | NO | NULL | FK to chart_of_accounts.id | Expense or cost-of-sales account the line will be invoiced to (engine rule). |
| project_id | INTEGER | YES | NULL | FK to projects.id; indexed | Optional project of the same company; becomes the project dimension on the invoice journal. |
| quantity_centi | INTEGER | NO | NULL | CHECK ck_purchase_order_lines_quantity_positive, ck_purchase_order_lines_amount_matches | Ordered quantity in hundredths of the unit (200.00 t = 20000); greater than zero. |
| unit | VARCHAR(10) | NO | NULL | CHECK ck_purchase_order_lines_unit_values | tonne, m3, each, hour, day or lot. |
| unit_price_minor | INTEGER | NO | NULL | CHECK ck_purchase_order_lines_unit_price_positive, ck_purchase_order_lines_amount_matches | Unit price in minor units of the order currency (EUR 625.00 = 62500); greater than zero. |
| amount_minor | INTEGER | NO | NULL | CHECK ck_purchase_order_lines_amount_matches | Line value in minor units; CHECK ck_purchase_order_lines_amount_matches enforces HALF_UP(quantity_centi x unit_price_minor / 100). |

Constraints and indexes:

- PK `pk_purchase_order_lines` (id)
- FK `fk_purchase_order_lines_purchase_order_id_purchase_orders`: purchase_order_id references `purchase_orders (id)`
- FK `fk_purchase_order_lines_account_id_chart_of_accounts`: account_id references `chart_of_accounts (id)`
- FK `fk_purchase_order_lines_project_id_projects`: project_id references `projects (id)`
- UNIQUE `uq_purchase_order_lines_purchase_order_id_line_number` (purchase_order_id, line_number)
- CHECK `ck_purchase_order_lines_quantity_positive`: `quantity_centi > 0`
- CHECK `ck_purchase_order_lines_unit_price_positive`: `unit_price_minor > 0`
- CHECK `ck_purchase_order_lines_unit_values`: `unit IN ('tonne', 'm3', 'each', 'hour', 'day', 'lot')`
- CHECK `ck_purchase_order_lines_amount_matches`: `amount_minor = (quantity_centi * unit_price_minor + 50) / 100`
- INDEX `ix_purchase_order_lines_project_id` (project_id)
- Triggers: `trg_purchase_order_lines_draft_only_delete`, `trg_purchase_order_lines_draft_only_insert`, `trg_purchase_order_lines_draft_only_update` (see the Day 3 trigger list below)

---

## goods_receipts

Goods receipts: evidence that goods arrived against an approved purchase order. Insert-only: updates and deletes are refused by trigger.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| grn_number | VARCHAR(30) | NO | NULL | UNIQUE | GRN-{CC}-{YYYY}-{NNNN}, unique. |
| purchase_order_id | INTEGER | NO | NULL | FK to purchase_orders.id; indexed | Approved order of the same company that was delivered against (trigger). |
| received_date | DATE | NO | NULL | indexed | Date goods were received. |
| received_by_user_id | INTEGER | NO | NULL | FK to users.id | User who recorded the receipt (procurement.grn.record). |
| delivery_reference | VARCHAR(50) | YES | NULL |  | Optional supplier delivery note reference. |
| notes | VARCHAR(500) | YES | NULL |  | Optional notes. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |

Constraints and indexes:

- PK `pk_goods_receipts` (id)
- FK `fk_goods_receipts_company_id_companies`: company_id references `companies (id)`
- FK `fk_goods_receipts_purchase_order_id_purchase_orders`: purchase_order_id references `purchase_orders (id)`
- FK `fk_goods_receipts_received_by_user_id_users`: received_by_user_id references `users (id)`
- UNIQUE `uq_goods_receipts_grn_number` (grn_number)
- INDEX `ix_goods_receipts_company_id_received_date` (company_id, received_date)
- INDEX `ix_goods_receipts_purchase_order_id` (purchase_order_id)
- Triggers: `trg_goods_receipts_approved_po_only`, `trg_goods_receipts_no_delete`, `trg_goods_receipts_no_update` (see the Day 3 trigger list below)

---

## goods_receipt_lines

Quantities received per purchase order line. Insert-only; the sum received for a PO line may not exceed the ordered quantity (trigger).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| goods_receipt_id | INTEGER | NO | NULL | FK to goods_receipts.id; in UNIQUE uq_goods_receipt_lines_goods_receipt_id_purchase_order_line_id | Parent receipt. |
| purchase_order_line_id | INTEGER | NO | NULL | FK to purchase_order_lines.id; in UNIQUE uq_goods_receipt_lines_goods_receipt_id_purchase_order_line_id; indexed | Order line received against; must belong to the receipt's purchase order (trigger). One row per receipt and line. |
| quantity_received_centi | INTEGER | NO | NULL | CHECK ck_goods_receipt_lines_quantity_positive | Quantity received in hundredths of the unit; greater than zero. |

Constraints and indexes:

- PK `pk_goods_receipt_lines` (id)
- FK `fk_goods_receipt_lines_goods_receipt_id_goods_receipts`: goods_receipt_id references `goods_receipts (id)`
- FK `fk_goods_receipt_lines_purchase_order_line_id_purchase_order_lines`: purchase_order_line_id references `purchase_order_lines (id)`
- UNIQUE `uq_goods_receipt_lines_goods_receipt_id_purchase_order_line_id` (goods_receipt_id, purchase_order_line_id)
- CHECK `ck_goods_receipt_lines_quantity_positive`: `quantity_received_centi > 0`
- INDEX `ix_goods_receipt_lines_purchase_order_line_id` (purchase_order_line_id)
- Triggers: `trg_goods_receipt_lines_no_delete`, `trg_goods_receipt_lines_no_over_receipt`, `trg_goods_receipt_lines_no_update`, `trg_goods_receipt_lines_same_po` (see the Day 3 trigger list below)

---

## supplier_invoices

Supplier invoices, including self-billed invoices generated from approved contractor timesheets. Exactly one of supplier_id and contractor_id is set. Approval by a second user posts the journal (Dr cost lines, Cr 2100). Approved invoices are frozen. Settlement (open amount, paid status) is derived from credit notes and payments, not stored.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; in UNIQUE uq_supplier_invoices_company_id_counterparty_code_normalised_number; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| invoice_type | VARCHAR(12) | NO | 'standard' | CHECK ck_supplier_invoices_invoice_type_values, ck_supplier_invoices_self_bill_needs_contractor_timesheet, ck_supplier_invoices_standard_has_no_timesheet | standard, or self_billed (contractor counterparty, linked to a timesheet). |
| supplier_id | INTEGER | YES | NULL | FK to suppliers.id; CHECK ck_supplier_invoices_exactly_one_party; indexed | Supplier; exactly one of supplier_id and contractor_id is set. |
| contractor_id | INTEGER | YES | NULL | FK to contractors.id; CHECK ck_supplier_invoices_exactly_one_party, ck_supplier_invoices_self_bill_needs_contractor_timesheet; indexed | Contractor for a self-billed invoice. |
| counterparty_code | VARCHAR(30) | NO | NULL | in UNIQUE uq_supplier_invoices_company_id_counterparty_code_normalised_number; indexed | Copy of the supplier's or contractor's code: the journal counterparty and part of the duplicate key. Triggers keep it equal to the party row and in the document's company. |
| supplier_invoice_number | VARCHAR(40) | NO | NULL |  | The supplier's own invoice number as entered, up to 40 characters; for a self-bill, SB-{CC}-{YYYY}-{NNNN}. |
| normalised_number | VARCHAR(40) | NO | NULL | in UNIQUE uq_supplier_invoices_company_id_counterparty_code_normalised_number | Duplicate-check form of the number: upper case with spaces, hyphens, slashes and dots removed. UNIQUE with company and counterparty, so the same invoice cannot be entered twice. |
| invoice_date | DATE | NO | NULL | CHECK ck_supplier_invoices_due_after_invoice; indexed | Invoice date; also the GL date of the journal. |
| due_date | DATE | NO | NULL | CHECK ck_supplier_invoices_due_after_invoice; indexed | Due date; defaults to invoice date plus payment terms; the CHECK requires it not to precede the invoice date. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Invoice currency (the supplier's). |
| exchange_rate | VARCHAR(20) | NO | NULL | CHECK ck_supplier_invoices_exchange_rate_format | Rate for the invoice date from exchange_rates, 4 dp text; 1.0000 for functional-currency invoices. |
| total_minor | INTEGER | NO | NULL | CHECK ck_supplier_invoices_total_positive; indexed | Invoice total in minor units of currency_code; must equal the lines and be greater than zero on submission (trigger). |
| functional_total_minor | INTEGER | NO | NULL | CHECK ck_supplier_invoices_functional_total_non_negative | Total in the company's functional currency as converted for the journal, including any rounding-residue line (the carrying amount on 2100). |
| description | VARCHAR(500) | YES | NULL |  | Free-text description. |
| purchase_order_id | INTEGER | YES | NULL | FK to purchase_orders.id; indexed | Optional purchase order the invoice is matched against. |
| timesheet_id | INTEGER | YES | NULL | FK to timesheets.id; UNIQUE; CHECK ck_supplier_invoices_self_bill_needs_contractor_timesheet, ck_supplier_invoices_standard_has_no_timesheet | Timesheet a self-bill was generated from; UNIQUE, so one self-bill per timesheet. |
| match_status | VARCHAR(15) | NO | 'not_required' | CHECK ck_supplier_invoices_match_status_values | Three-way match result: matched, variance (submission refused) or not_required (no PO). |
| match_detail_json | TEXT | YES | NULL |  | JSON of the per-line match result (quantity and price variance in minor units); NULL when no match was run. |
| possible_duplicate_of_id | INTEGER | YES | NULL | FK to supplier_invoices.id | Earlier invoice of the same supplier with the same amount and date, flagged as a possible duplicate (a warning, not a block). |
| status | VARCHAR(20) | NO | 'draft' | CHECK ck_supplier_invoices_status_values, ck_supplier_invoices_approved_has_approver_and_journal, ck_supplier_invoices_rejected_has_reason; indexed | draft, pending_approval, approved, rejected or cancelled. |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_supplier_invoices_approver_not_preparer | User who prepared the supplier invoice. The approver CHECK requires a different user. |
| prepared_at | DATETIME | NO | NULL |  | Time the draft supplier invoice was created, UTC. |
| submitted_at | DATETIME | YES | NULL |  | Time of submission for approval, UTC; NULL while a draft. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_supplier_invoices_approver_not_preparer, ck_supplier_invoices_approved_has_approver_and_journal | Approving user. The CHECK requires it to differ from the preparer (it passes while this column is NULL). |
| approved_at | DATETIME | YES | NULL |  | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id | User who rejected the document. |
| rejected_at | DATETIME | YES | NULL |  | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_supplier_invoices_rejected_has_reason | Reason given on rejection; a CHECK requires it when the status is rejected. |
| cancelled_at | DATETIME | YES | NULL |  | Time the document was cancelled, UTC. |
| journal_id | INTEGER | YES | NULL | FK to journal_headers.id; UNIQUE; CHECK ck_supplier_invoices_approved_has_approver_and_journal | Journal posted when the supplier invoice was approved; NULL until then. UNIQUE, so one journal belongs to at most one document; the journal's source_reference holds the document number (traceable both ways). |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_supplier_invoices` (id)
- FK `fk_supplier_invoices_company_id_companies`: company_id references `companies (id)`
- FK `fk_supplier_invoices_supplier_id_suppliers`: supplier_id references `suppliers (id)`
- FK `fk_supplier_invoices_contractor_id_contractors`: contractor_id references `contractors (id)`
- FK `fk_supplier_invoices_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_supplier_invoices_purchase_order_id_purchase_orders`: purchase_order_id references `purchase_orders (id)`
- FK `fk_supplier_invoices_timesheet_id_timesheets`: timesheet_id references `timesheets (id)`
- FK `fk_supplier_invoices_possible_duplicate_of_id_supplier_invoices`: possible_duplicate_of_id references `supplier_invoices (id)`
- FK `fk_supplier_invoices_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_supplier_invoices_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_supplier_invoices_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- FK `fk_supplier_invoices_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- UNIQUE `uq_supplier_invoices_company_id_counterparty_code_normalised_number` (company_id, counterparty_code, normalised_number)
- UNIQUE `uq_supplier_invoices_timesheet_id` (timesheet_id)
- UNIQUE `uq_supplier_invoices_journal_id` (journal_id)
- CHECK `ck_supplier_invoices_invoice_type_values`: `invoice_type IN ('standard', 'self_billed')`
- CHECK `ck_supplier_invoices_exactly_one_party`: `(supplier_id IS NULL) <> (contractor_id IS NULL)`
- CHECK `ck_supplier_invoices_self_bill_needs_contractor_timesheet`: `invoice_type <> 'self_billed' OR (contractor_id IS NOT NULL AND timesheet_id IS NOT NULL)`
- CHECK `ck_supplier_invoices_standard_has_no_timesheet`: `invoice_type <> 'standard' OR timesheet_id IS NULL`
- CHECK `ck_supplier_invoices_status_values`: `status IN ('draft', 'pending_approval', 'approved', 'rejected', 'cancelled')`
- CHECK `ck_supplier_invoices_match_status_values`: `match_status IN ('matched', 'variance', 'not_required')`
- CHECK `ck_supplier_invoices_exchange_rate_format`: `exchange_rate GLOB '[0-9]*' AND exchange_rate NOT GLOB '*[^0-9.]*' AND exchange_rate NOT GLOB '*.*.*' AND exchange_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(exchange_rate AS REAL) > 0`
- CHECK `ck_supplier_invoices_total_positive`: `total_minor > 0`
- CHECK `ck_supplier_invoices_functional_total_non_negative`: `functional_total_minor >= 0`
- CHECK `ck_supplier_invoices_due_after_invoice`: `due_date >= invoice_date`
- CHECK `ck_supplier_invoices_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_supplier_invoices_approved_has_approver_and_journal`: `status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)`
- CHECK `ck_supplier_invoices_rejected_has_reason`: `status <> 'rejected' OR rejection_reason IS NOT NULL`
- INDEX `ix_supplier_invoices_company_id_due_date` (company_id, due_date)
- INDEX `ix_supplier_invoices_company_id_invoice_date` (company_id, invoice_date)
- INDEX `ix_supplier_invoices_company_id_status` (company_id, status)
- INDEX `ix_supplier_invoices_contractor_id` (contractor_id)
- INDEX `ix_supplier_invoices_counterparty_code_total_minor_invoice_date` (counterparty_code, total_minor, invoice_date)
- INDEX `ix_supplier_invoices_purchase_order_id` (purchase_order_id)
- INDEX `ix_supplier_invoices_supplier_id` (supplier_id)
- Triggers: `trg_supplier_invoices_approved_frozen`, `trg_supplier_invoices_draft_only_delete`, `trg_supplier_invoices_insert_draft_only`, `trg_supplier_invoices_party_insert`, `trg_supplier_invoices_party_update`, `trg_supplier_invoices_total_matches_lines` (see the Day 3 trigger list below)

---

## supplier_invoice_lines

Lines of a supplier invoice. Editable only while the invoice is a draft. Each line becomes one debit line in the invoice journal.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| supplier_invoice_id | INTEGER | NO | NULL | FK to supplier_invoices.id; in UNIQUE uq_supplier_invoice_lines_supplier_invoice_id_line_number | Parent invoice. |
| line_number | INTEGER | NO | NULL | in UNIQUE uq_supplier_invoice_lines_supplier_invoice_id_line_number | Line number within the invoice; unique per invoice. |
| description | VARCHAR(200) | NO | NULL |  | Line description (up to 200 characters). |
| account_id | INTEGER | NO | NULL | FK to chart_of_accounts.id | Account debited (cost of sales or expense; 5200 for self-bills). |
| project_id | INTEGER | YES | NULL | FK to projects.id; indexed | Optional project dimension of the debit line. |
| purchase_order_line_id | INTEGER | YES | NULL | FK to purchase_order_lines.id; indexed | PO line this invoice line is matched against; NULL when there is no PO. |
| quantity_centi | INTEGER | YES | NULL | CHECK ck_supplier_invoice_lines_quantity_with_price, ck_supplier_invoice_lines_quantity_positive, ck_supplier_invoice_lines_amount_matches | Invoiced quantity in hundredths; NULL for a value-only line (then unit_price_minor is NULL too). |
| unit_price_minor | INTEGER | YES | NULL | CHECK ck_supplier_invoice_lines_quantity_with_price, ck_supplier_invoice_lines_unit_price_positive, ck_supplier_invoice_lines_amount_matches | Invoiced unit price in minor units; NULL with quantity_centi. |
| amount_minor | INTEGER | NO | NULL | CHECK ck_supplier_invoice_lines_amount_positive, ck_supplier_invoice_lines_amount_matches | Line amount in minor units of the invoice currency; when quantity and price are present it must equal HALF_UP(quantity_centi x unit_price_minor / 100) (CHECK). |
| functional_amount_minor | INTEGER | NO | NULL | CHECK ck_supplier_invoice_lines_functional_amount_non_negative | Line amount converted at the invoice rate, HALF_UP, functional minor units. |

Constraints and indexes:

- PK `pk_supplier_invoice_lines` (id)
- FK `fk_supplier_invoice_lines_supplier_invoice_id_supplier_invoices`: supplier_invoice_id references `supplier_invoices (id)`
- FK `fk_supplier_invoice_lines_account_id_chart_of_accounts`: account_id references `chart_of_accounts (id)`
- FK `fk_supplier_invoice_lines_project_id_projects`: project_id references `projects (id)`
- FK `fk_supplier_invoice_lines_purchase_order_line_id_purchase_order_lines`: purchase_order_line_id references `purchase_order_lines (id)`
- UNIQUE `uq_supplier_invoice_lines_supplier_invoice_id_line_number` (supplier_invoice_id, line_number)
- CHECK `ck_supplier_invoice_lines_amount_positive`: `amount_minor > 0`
- CHECK `ck_supplier_invoice_lines_functional_amount_non_negative`: `functional_amount_minor >= 0`
- CHECK `ck_supplier_invoice_lines_quantity_with_price`: `(quantity_centi IS NULL) = (unit_price_minor IS NULL)`
- CHECK `ck_supplier_invoice_lines_quantity_positive`: `quantity_centi IS NULL OR quantity_centi > 0`
- CHECK `ck_supplier_invoice_lines_unit_price_positive`: `unit_price_minor IS NULL OR unit_price_minor > 0`
- CHECK `ck_supplier_invoice_lines_amount_matches`: `quantity_centi IS NULL OR amount_minor = (quantity_centi * unit_price_minor + 50) / 100`
- INDEX `ix_supplier_invoice_lines_project_id` (project_id)
- INDEX `ix_supplier_invoice_lines_purchase_order_line_id` (purchase_order_line_id)
- Triggers: `trg_supplier_invoice_lines_draft_only_delete`, `trg_supplier_invoice_lines_draft_only_insert`, `trg_supplier_invoice_lines_draft_only_update` (see the Day 3 trigger list below)

---

## supplier_credit_notes

Supplier credit notes against one approved invoice (same supplier and currency, not more than the invoice's open amount). Approval by a second user posts Dr 2100, Cr the credit note's account.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; in UNIQUE uq_supplier_credit_notes_company_id_counterparty_code_normalised_number; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| credit_note_number | VARCHAR(40) | NO | NULL |  | The supplier's credit note number as entered, up to 40 characters. |
| normalised_number | VARCHAR(40) | NO | NULL | in UNIQUE uq_supplier_credit_notes_company_id_counterparty_code_normalised_number | Duplicate-check form of the number, as on supplier_invoices; UNIQUE with company and counterparty. |
| supplier_id | INTEGER | YES | NULL | FK to suppliers.id; CHECK ck_supplier_credit_notes_exactly_one_party; indexed | Supplier; exactly one of supplier_id and contractor_id is set. |
| contractor_id | INTEGER | YES | NULL | FK to contractors.id; CHECK ck_supplier_credit_notes_exactly_one_party; indexed | Contractor, for a credit note against a self-billed invoice. |
| counterparty_code | VARCHAR(30) | NO | NULL | in UNIQUE uq_supplier_credit_notes_company_id_counterparty_code_normalised_number | Copy of the party's code (journal counterparty); trigger-checked against the party row and company. |
| supplier_invoice_id | INTEGER | NO | NULL | FK to supplier_invoices.id; indexed | The approved invoice being credited. |
| credit_note_date | DATE | NO | NULL | indexed | Credit note date; the GL date of the journal. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Currency; must equal the invoice's. |
| exchange_rate | VARCHAR(20) | NO | NULL | CHECK ck_supplier_credit_notes_exchange_rate_format | Rate of the credit note's own date, 4 dp text. |
| amount_minor | INTEGER | NO | NULL | CHECK ck_supplier_credit_notes_amount_positive | Credited amount in minor units of currency_code; greater than zero. |
| functional_amount_minor | INTEGER | NO | NULL | CHECK ck_supplier_credit_notes_functional_amount_non_negative | Credited amount in functional minor units (carrying amount on 2100). |
| account_id | INTEGER | NO | NULL | FK to chart_of_accounts.id | Account credited by the journal (the cost or expense account being reversed). |
| project_id | INTEGER | YES | NULL | FK to projects.id | Optional project dimension of the credit line. |
| reason | VARCHAR(500) | NO | NULL |  | Reason for the credit note (up to 500 characters). |
| status | VARCHAR(20) | NO | 'draft' | CHECK ck_supplier_credit_notes_status_values, ck_supplier_credit_notes_approved_has_approver_and_journal, ck_supplier_credit_notes_rejected_has_reason; indexed | draft, pending_approval, approved, rejected or cancelled. |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_supplier_credit_notes_approver_not_preparer | User who prepared the supplier credit note. The approver CHECK requires a different user. |
| prepared_at | DATETIME | NO | NULL |  | Time the draft supplier credit note was created, UTC. |
| submitted_at | DATETIME | YES | NULL |  | Time of submission for approval, UTC; NULL while a draft. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_supplier_credit_notes_approver_not_preparer, ck_supplier_credit_notes_approved_has_approver_and_journal | Approving user. The CHECK requires it to differ from the preparer (it passes while this column is NULL). |
| approved_at | DATETIME | YES | NULL |  | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id | User who rejected the document. |
| rejected_at | DATETIME | YES | NULL |  | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_supplier_credit_notes_rejected_has_reason | Reason given on rejection; a CHECK requires it when the status is rejected. |
| cancelled_at | DATETIME | YES | NULL |  | Time the document was cancelled, UTC. |
| journal_id | INTEGER | YES | NULL | FK to journal_headers.id; UNIQUE; CHECK ck_supplier_credit_notes_approved_has_approver_and_journal | Journal posted when the supplier credit note was approved; NULL until then. UNIQUE, so one journal belongs to at most one document; the journal's source_reference holds the document number (traceable both ways). |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_supplier_credit_notes` (id)
- FK `fk_supplier_credit_notes_company_id_companies`: company_id references `companies (id)`
- FK `fk_supplier_credit_notes_supplier_id_suppliers`: supplier_id references `suppliers (id)`
- FK `fk_supplier_credit_notes_contractor_id_contractors`: contractor_id references `contractors (id)`
- FK `fk_supplier_credit_notes_supplier_invoice_id_supplier_invoices`: supplier_invoice_id references `supplier_invoices (id)`
- FK `fk_supplier_credit_notes_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_supplier_credit_notes_account_id_chart_of_accounts`: account_id references `chart_of_accounts (id)`
- FK `fk_supplier_credit_notes_project_id_projects`: project_id references `projects (id)`
- FK `fk_supplier_credit_notes_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_supplier_credit_notes_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_supplier_credit_notes_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- FK `fk_supplier_credit_notes_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- UNIQUE `uq_supplier_credit_notes_company_id_counterparty_code_normalised_number` (company_id, counterparty_code, normalised_number)
- UNIQUE `uq_supplier_credit_notes_journal_id` (journal_id)
- CHECK `ck_supplier_credit_notes_exactly_one_party`: `(supplier_id IS NULL) <> (contractor_id IS NULL)`
- CHECK `ck_supplier_credit_notes_status_values`: `status IN ('draft', 'pending_approval', 'approved', 'rejected', 'cancelled')`
- CHECK `ck_supplier_credit_notes_exchange_rate_format`: `exchange_rate GLOB '[0-9]*' AND exchange_rate NOT GLOB '*[^0-9.]*' AND exchange_rate NOT GLOB '*.*.*' AND exchange_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(exchange_rate AS REAL) > 0`
- CHECK `ck_supplier_credit_notes_amount_positive`: `amount_minor > 0`
- CHECK `ck_supplier_credit_notes_functional_amount_non_negative`: `functional_amount_minor >= 0`
- CHECK `ck_supplier_credit_notes_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_supplier_credit_notes_approved_has_approver_and_journal`: `status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)`
- CHECK `ck_supplier_credit_notes_rejected_has_reason`: `status <> 'rejected' OR rejection_reason IS NOT NULL`
- INDEX `ix_supplier_credit_notes_company_id_credit_note_date` (company_id, credit_note_date)
- INDEX `ix_supplier_credit_notes_company_id_status` (company_id, status)
- INDEX `ix_supplier_credit_notes_contractor_id` (contractor_id)
- INDEX `ix_supplier_credit_notes_supplier_id` (supplier_id)
- INDEX `ix_supplier_credit_notes_supplier_invoice_id` (supplier_invoice_id)
- Triggers: `trg_supplier_credit_notes_approved_frozen`, `trg_supplier_credit_notes_draft_only_delete`, `trg_supplier_credit_notes_insert_draft_only`, `trg_supplier_credit_notes_party_insert`, `trg_supplier_credit_notes_party_update` (see the Day 3 trigger list below)

---

## payment_batches

Payment batches. Three different users create, approve and release (database CHECKs). Release posts one payment journal per supplier payment, in one transaction. A released batch is frozen.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| batch_number | VARCHAR(30) | NO | NULL | UNIQUE | PB-{CC}-{YYYY}-{NNNN}, unique. |
| payment_date | DATE | NO | NULL | indexed | Payment date; the GL date of the payment journals and the date of the settlement rate. |
| bank_account_code | VARCHAR(4) | NO | '1010' | CHECK ck_payment_batches_bank_account | Bank GL account; only 1010 on Day 3 (CHECK). Bank accounts are Day 4. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Currency of the bank account (the entity's functional currency on Day 3); payments inside may be in other currencies. |
| total_functional_minor | INTEGER | NO | '0' | CHECK ck_payment_batches_total_non_negative | Sum of the payments' functional_paid_minor; must equal them and be greater than zero on submission (trigger). |
| payment_count | INTEGER | NO | '0' | CHECK ck_payment_batches_payment_count_non_negative | Number of supplier payments; must equal the actual count on submission (trigger). |
| status | VARCHAR(20) | NO | 'draft' | CHECK ck_payment_batches_status_values, ck_payment_batches_approved_has_approver, ck_payment_batches_released_has_releaser, ck_payment_batches_rejected_has_reason; indexed | draft, pending_approval, approved, released, rejected or cancelled. |
| created_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_payment_batches_approver_not_creator, ck_payment_batches_releaser_not_creator | User who created the batch; must differ from the approver and the releaser (CHECKs). |
| submitted_at | DATETIME | YES | NULL |  | Time of submission for approval, UTC; NULL while a draft. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_payment_batches_approver_not_creator, ck_payment_batches_releaser_not_approver, ck_payment_batches_approved_has_approver | Approving user; must differ from the creator (CHECK ck_payment_batches_approver_not_creator) and, once released, from the releaser. |
| approved_at | DATETIME | YES | NULL |  | Time of approval, UTC. |
| released_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_payment_batches_releaser_not_creator, ck_payment_batches_releaser_not_approver, ck_payment_batches_released_has_releaser | Releasing user; must differ from both the creator and the approver (CHECKs). The user who releases is the poster of the payment journals. |
| released_at | DATETIME | YES | NULL | CHECK ck_payment_batches_released_has_releaser | Time of release, UTC; required when the status is released (CHECK). |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id | User who rejected the document. |
| rejected_at | DATETIME | YES | NULL |  | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_payment_batches_rejected_has_reason | Reason given on rejection; a CHECK requires it when the status is rejected. |
| cancelled_at | DATETIME | YES | NULL |  | Time the document was cancelled, UTC. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_payment_batches` (id)
- FK `fk_payment_batches_company_id_companies`: company_id references `companies (id)`
- FK `fk_payment_batches_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_payment_batches_created_by_user_id_users`: created_by_user_id references `users (id)`
- FK `fk_payment_batches_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_payment_batches_released_by_user_id_users`: released_by_user_id references `users (id)`
- FK `fk_payment_batches_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- UNIQUE `uq_payment_batches_batch_number` (batch_number)
- CHECK `ck_payment_batches_status_values`: `status IN ('draft', 'pending_approval', 'approved', 'released', 'rejected', 'cancelled')`
- CHECK `ck_payment_batches_bank_account`: `bank_account_code IN ('1010')`
- CHECK `ck_payment_batches_total_non_negative`: `total_functional_minor >= 0`
- CHECK `ck_payment_batches_payment_count_non_negative`: `payment_count >= 0`
- CHECK `ck_payment_batches_approver_not_creator`: `approved_by_user_id <> created_by_user_id`
- CHECK `ck_payment_batches_releaser_not_creator`: `released_by_user_id <> created_by_user_id`
- CHECK `ck_payment_batches_releaser_not_approver`: `released_by_user_id <> approved_by_user_id`
- CHECK `ck_payment_batches_approved_has_approver`: `status NOT IN ('approved', 'released') OR approved_by_user_id IS NOT NULL`
- CHECK `ck_payment_batches_released_has_releaser`: `status <> 'released' OR (released_by_user_id IS NOT NULL AND released_at IS NOT NULL)`
- CHECK `ck_payment_batches_rejected_has_reason`: `status <> 'rejected' OR rejection_reason IS NOT NULL`
- INDEX `ix_payment_batches_company_id_payment_date` (company_id, payment_date)
- INDEX `ix_payment_batches_company_id_status` (company_id, status)
- Triggers: `trg_payment_batches_count_matches_payments`, `trg_payment_batches_draft_only_delete`, `trg_payment_batches_insert_draft_only`, `trg_payment_batches_released_frozen`, `trg_payment_batches_total_matches_lines` (see the Day 3 trigger list below)

---

## supplier_payments

One payment per counterparty in a batch, covering all that counterparty's selected invoices and credit notes in one currency. The payment journal is posted at release. Fields may change only to set journal_id once, at release (trigger).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| payment_batch_id | INTEGER | NO | NULL | FK to payment_batches.id; in UNIQUE uq_supplier_payments_payment_batch_id_counterparty_code | Parent batch. |
| payment_number | VARCHAR(30) | NO | NULL | UNIQUE | PAY-{CC}-{NNNN}, unique. |
| supplier_id | INTEGER | YES | NULL | FK to suppliers.id; CHECK ck_supplier_payments_exactly_one_party; indexed | Supplier paid; exactly one of supplier_id and contractor_id is set. |
| contractor_id | INTEGER | YES | NULL | FK to contractors.id; CHECK ck_supplier_payments_exactly_one_party; indexed | Contractor paid. |
| counterparty_code | VARCHAR(30) | NO | NULL | in UNIQUE uq_supplier_payments_payment_batch_id_counterparty_code | Copy of the party's code (journal counterparty); unique per batch with payment_batch_id. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Payment currency; equals the documents' currency (trigger on batch lines). |
| amount_minor | INTEGER | NO | NULL | CHECK ck_supplier_payments_amount_positive | Net amount cleared in minor units of currency_code (invoices less credit notes); greater than zero. |
| payment_rate | VARCHAR(20) | NO | NULL | CHECK ck_supplier_payments_payment_rate_format | Settlement rate for the payment date from exchange_rates, 4 dp text. |
| functional_paid_minor | INTEGER | NO | NULL | CHECK ck_supplier_payments_functional_paid_positive | Functional amount leaving the bank: HALF_UP(amount_minor x payment_rate). Credited to 1010. |
| carrying_amount_minor | INTEGER | NO | NULL | CHECK ck_supplier_payments_carrying_non_negative | Net functional carrying amount cleared on 2100 (invoices' carrying amounts less credit notes'). |
| realised_fx_minor | INTEGER | NO | '0' |  | Realised FX in functional minor units, signed: carrying cleared less functional paid; positive is a gain, negative a loss (booked to 7100). Zero for functional-currency payments. |
| journal_id | INTEGER | YES | NULL | FK to journal_headers.id; UNIQUE | Payment journal (source ap_payment); NULL until release. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_supplier_payments` (id)
- FK `fk_supplier_payments_company_id_companies`: company_id references `companies (id)`
- FK `fk_supplier_payments_payment_batch_id_payment_batches`: payment_batch_id references `payment_batches (id)`
- FK `fk_supplier_payments_supplier_id_suppliers`: supplier_id references `suppliers (id)`
- FK `fk_supplier_payments_contractor_id_contractors`: contractor_id references `contractors (id)`
- FK `fk_supplier_payments_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_supplier_payments_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- UNIQUE `uq_supplier_payments_payment_batch_id_counterparty_code` (payment_batch_id, counterparty_code)
- UNIQUE `uq_supplier_payments_payment_number` (payment_number)
- UNIQUE `uq_supplier_payments_journal_id` (journal_id)
- CHECK `ck_supplier_payments_exactly_one_party`: `(supplier_id IS NULL) <> (contractor_id IS NULL)`
- CHECK `ck_supplier_payments_payment_rate_format`: `payment_rate GLOB '[0-9]*' AND payment_rate NOT GLOB '*[^0-9.]*' AND payment_rate NOT GLOB '*.*.*' AND payment_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(payment_rate AS REAL) > 0`
- CHECK `ck_supplier_payments_amount_positive`: `amount_minor > 0`
- CHECK `ck_supplier_payments_functional_paid_positive`: `functional_paid_minor > 0`
- CHECK `ck_supplier_payments_carrying_non_negative`: `carrying_amount_minor >= 0`
- INDEX `ix_supplier_payments_company_id` (company_id)
- INDEX `ix_supplier_payments_contractor_id` (contractor_id)
- INDEX `ix_supplier_payments_supplier_id` (supplier_id)
- Triggers: `trg_supplier_payments_draft_only_delete`, `trg_supplier_payments_draft_only_insert`, `trg_supplier_payments_draft_only_update`, `trg_supplier_payments_party_insert`, `trg_supplier_payments_party_update` (see the Day 3 trigger list below)

---

## payment_batch_lines

The documents a supplier payment clears: exactly one of an invoice or a credit note per row. A document may sit in only one live (not rejected or cancelled) batch, and must be approved and match the payment's counterparty, currency and company (triggers).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| supplier_payment_id | INTEGER | NO | NULL | FK to supplier_payments.id; indexed | Payment this row belongs to. |
| supplier_invoice_id | INTEGER | YES | NULL | FK to supplier_invoices.id; CHECK ck_payment_batch_lines_exactly_one_document; indexed | Invoice cleared; exactly one of this and supplier_credit_note_id is set. |
| supplier_credit_note_id | INTEGER | YES | NULL | FK to supplier_credit_notes.id; CHECK ck_payment_batch_lines_exactly_one_document; indexed | Credit note cleared. |
| amount_minor | INTEGER | NO | NULL | CHECK ck_payment_batch_lines_amount_positive | Amount of the document cleared, in the document's currency, minor units. |
| carrying_minor | INTEGER | NO | NULL | CHECK ck_payment_batch_lines_carrying_non_negative | Functional carrying amount of the document being cleared (what its posted journal put on 2100). |

Constraints and indexes:

- PK `pk_payment_batch_lines` (id)
- FK `fk_payment_batch_lines_supplier_payment_id_supplier_payments`: supplier_payment_id references `supplier_payments (id)`
- FK `fk_payment_batch_lines_supplier_invoice_id_supplier_invoices`: supplier_invoice_id references `supplier_invoices (id)`
- FK `fk_payment_batch_lines_supplier_credit_note_id_supplier_credit_notes`: supplier_credit_note_id references `supplier_credit_notes (id)`
- CHECK `ck_payment_batch_lines_exactly_one_document`: `(supplier_invoice_id IS NULL) <> (supplier_credit_note_id IS NULL)`
- CHECK `ck_payment_batch_lines_amount_positive`: `amount_minor > 0`
- CHECK `ck_payment_batch_lines_carrying_non_negative`: `carrying_minor >= 0`
- INDEX `ix_payment_batch_lines_supplier_credit_note_id` (supplier_credit_note_id)
- INDEX `ix_payment_batch_lines_supplier_invoice_id` (supplier_invoice_id)
- INDEX `ix_payment_batch_lines_supplier_payment_id` (supplier_payment_id)
- Triggers: `trg_payment_batch_lines_draft_only_delete`, `trg_payment_batch_lines_draft_only_insert`, `trg_payment_batch_lines_draft_only_update`, `trg_payment_batch_lines_one_live_batch_insert`, `trg_payment_batch_lines_one_live_batch_update`, `trg_payment_batch_lines_payable_insert`, `trg_payment_batch_lines_payable_update` (see the Day 3 trigger list below)

---

## customer_invoices

Customer invoices with retention. Approval by a second user posts Dr 1100 (amount due), Dr 1110 (retention), Cr 4000. Amount due = gross less retention, where retention = HALF_UP(gross x rate / 100). Approved invoices are frozen.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| invoice_number | VARCHAR(30) | NO | NULL | UNIQUE | INV-{CC}-{NNNN}, unique. |
| customer_id | INTEGER | NO | NULL | FK to customers.id; indexed | Customer invoiced; must belong to the same company (trigger). |
| project_id | INTEGER | YES | NULL | FK to projects.id; CHECK ck_customer_invoices_retention_needs_project; indexed | Header project; required when retention is above zero because the 1110 line carries it (CHECK). |
| contract_reference | VARCHAR(50) | YES | NULL |  | Free-text contract reference until Day 6 contracts exist. |
| invoice_date | DATE | NO | NULL | CHECK ck_customer_invoices_due_after_invoice; indexed | Invoice date; the GL date of the journal. |
| due_date | DATE | NO | NULL | CHECK ck_customer_invoices_due_after_invoice; indexed | Due date; defaults to invoice date plus payment terms; not before the invoice date (CHECK). |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Invoice currency. |
| exchange_rate | VARCHAR(20) | NO | NULL | CHECK ck_customer_invoices_exchange_rate_format | Rate for the invoice date, 4 dp text. |
| gross_minor | INTEGER | NO | NULL | CHECK ck_customer_invoices_gross_positive, ck_customer_invoices_amount_due_equals_gross_less_retention | Gross invoice amount in minor units; must equal the sum of the lines and be greater than zero on submission (trigger). |
| retention_rate | VARCHAR(6) | NO | '0' | CHECK ck_customer_invoices_retention_rate_format | Retention percentage as text with up to 2 dp ('5', '5.00'), 0 to 20 (CHECK). |
| retention_minor | INTEGER | NO | '0' | CHECK ck_customer_invoices_retention_non_negative, ck_customer_invoices_amount_due_equals_gross_less_retention, ck_customer_invoices_retention_needs_project | Retention held, minor units: HALF_UP(gross x rate / 100). |
| amount_due_minor | INTEGER | NO | NULL | CHECK ck_customer_invoices_amount_due_non_negative, ck_customer_invoices_amount_due_equals_gross_less_retention | Amount due now: gross less retention (CHECK ck_customer_invoices_amount_due_equals_gross_less_retention). |
| functional_gross_minor | INTEGER | NO | NULL | CHECK ck_customer_invoices_functional_non_negative | Gross in functional minor units at the invoice rate. |
| functional_retention_minor | INTEGER | NO | '0' | CHECK ck_customer_invoices_functional_non_negative | Retention in functional minor units; the carrying amount on 1110. |
| functional_amount_due_minor | INTEGER | NO | NULL | CHECK ck_customer_invoices_functional_non_negative | Amount due in functional minor units; the carrying amount on 1100 (any rounding residue included). |
| description | VARCHAR(500) | YES | NULL |  | Free-text description. |
| status | VARCHAR(20) | NO | 'draft' | CHECK ck_customer_invoices_status_values, ck_customer_invoices_approved_has_approver_and_journal, ck_customer_invoices_rejected_has_reason; indexed | draft, pending_approval, approved, rejected or cancelled. |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_customer_invoices_approver_not_preparer | User who prepared the customer invoice. The approver CHECK requires a different user. |
| prepared_at | DATETIME | NO | NULL |  | Time the draft customer invoice was created, UTC. |
| submitted_at | DATETIME | YES | NULL |  | Time of submission for approval, UTC; NULL while a draft. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_customer_invoices_approver_not_preparer, ck_customer_invoices_approved_has_approver_and_journal | Approving user. The CHECK requires it to differ from the preparer (it passes while this column is NULL). |
| approved_at | DATETIME | YES | NULL |  | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id | User who rejected the document. |
| rejected_at | DATETIME | YES | NULL |  | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_customer_invoices_rejected_has_reason | Reason given on rejection; a CHECK requires it when the status is rejected. |
| cancelled_at | DATETIME | YES | NULL |  | Time the document was cancelled, UTC. |
| journal_id | INTEGER | YES | NULL | FK to journal_headers.id; UNIQUE; CHECK ck_customer_invoices_approved_has_approver_and_journal | Journal posted when the customer invoice was approved; NULL until then. UNIQUE, so one journal belongs to at most one document; the journal's source_reference holds the document number (traceable both ways). |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_customer_invoices` (id)
- FK `fk_customer_invoices_company_id_companies`: company_id references `companies (id)`
- FK `fk_customer_invoices_customer_id_customers`: customer_id references `customers (id)`
- FK `fk_customer_invoices_project_id_projects`: project_id references `projects (id)`
- FK `fk_customer_invoices_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_customer_invoices_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_customer_invoices_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_customer_invoices_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- FK `fk_customer_invoices_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- UNIQUE `uq_customer_invoices_invoice_number` (invoice_number)
- UNIQUE `uq_customer_invoices_journal_id` (journal_id)
- CHECK `ck_customer_invoices_status_values`: `status IN ('draft', 'pending_approval', 'approved', 'rejected', 'cancelled')`
- CHECK `ck_customer_invoices_exchange_rate_format`: `exchange_rate GLOB '[0-9]*' AND exchange_rate NOT GLOB '*[^0-9.]*' AND exchange_rate NOT GLOB '*.*.*' AND exchange_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(exchange_rate AS REAL) > 0`
- CHECK `ck_customer_invoices_retention_rate_format`: `retention_rate GLOB '[0-9]*' AND retention_rate NOT GLOB '*[^0-9.]*' AND retention_rate NOT GLOB '*.*.*' AND retention_rate NOT GLOB '*.' AND retention_rate NOT GLOB '*.[0-9][0-9][0-9]*' AND CAST(retention_rate AS REAL) BETWEEN 0 AND 20`
- CHECK `ck_customer_invoices_gross_positive`: `gross_minor > 0`
- CHECK `ck_customer_invoices_retention_non_negative`: `retention_minor >= 0`
- CHECK `ck_customer_invoices_amount_due_non_negative`: `amount_due_minor >= 0`
- CHECK `ck_customer_invoices_amount_due_equals_gross_less_retention`: `amount_due_minor = gross_minor - retention_minor`
- CHECK `ck_customer_invoices_retention_needs_project`: `retention_minor = 0 OR project_id IS NOT NULL`
- CHECK `ck_customer_invoices_functional_non_negative`: `functional_gross_minor >= 0 AND functional_retention_minor >= 0 AND functional_amount_due_minor >= 0`
- CHECK `ck_customer_invoices_due_after_invoice`: `due_date >= invoice_date`
- CHECK `ck_customer_invoices_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_customer_invoices_approved_has_approver_and_journal`: `status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)`
- CHECK `ck_customer_invoices_rejected_has_reason`: `status <> 'rejected' OR rejection_reason IS NOT NULL`
- INDEX `ix_customer_invoices_company_id_due_date` (company_id, due_date)
- INDEX `ix_customer_invoices_company_id_invoice_date` (company_id, invoice_date)
- INDEX `ix_customer_invoices_company_id_status` (company_id, status)
- INDEX `ix_customer_invoices_customer_id` (customer_id)
- INDEX `ix_customer_invoices_project_id` (project_id)
- Triggers: `trg_customer_invoices_approved_frozen`, `trg_customer_invoices_draft_only_delete`, `trg_customer_invoices_insert_draft_only`, `trg_customer_invoices_party_insert`, `trg_customer_invoices_party_update`, `trg_customer_invoices_total_matches_lines` (see the Day 3 trigger list below)

---

## customer_invoice_lines

Lines of a customer invoice, each credited to 4000 contract revenue with a project. Editable only while the invoice is a draft.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| customer_invoice_id | INTEGER | NO | NULL | FK to customer_invoices.id; in UNIQUE uq_customer_invoice_lines_customer_invoice_id_line_number | Parent invoice. |
| line_number | INTEGER | NO | NULL | in UNIQUE uq_customer_invoice_lines_customer_invoice_id_line_number | Line number within the invoice; unique per invoice. |
| description | VARCHAR(200) | NO | NULL |  | Line description (up to 200 characters). |
| account_id | INTEGER | NO | NULL | FK to chart_of_accounts.id | Income account credited (4000 on Day 3). |
| project_id | INTEGER | NO | NULL | FK to projects.id; indexed | Project dimension of the credit line (required on every line). |
| quantity_centi | INTEGER | YES | NULL | CHECK ck_customer_invoice_lines_quantity_with_price, ck_customer_invoice_lines_quantity_positive, ck_customer_invoice_lines_amount_matches | Optional quantity in hundredths; NULL for a value-only line (then unit_price_minor is NULL too). |
| unit_price_minor | INTEGER | YES | NULL | CHECK ck_customer_invoice_lines_quantity_with_price, ck_customer_invoice_lines_unit_price_positive, ck_customer_invoice_lines_amount_matches | Optional unit price in minor units; NULL with quantity_centi. |
| amount_minor | INTEGER | NO | NULL | CHECK ck_customer_invoice_lines_amount_positive, ck_customer_invoice_lines_amount_matches | Line amount in minor units of the invoice currency; equals HALF_UP(quantity_centi x unit_price_minor / 100) when both are present (CHECK). |
| functional_amount_minor | INTEGER | NO | NULL | CHECK ck_customer_invoice_lines_functional_amount_non_negative | Line amount converted at the invoice rate, functional minor units. |

Constraints and indexes:

- PK `pk_customer_invoice_lines` (id)
- FK `fk_customer_invoice_lines_customer_invoice_id_customer_invoices`: customer_invoice_id references `customer_invoices (id)`
- FK `fk_customer_invoice_lines_account_id_chart_of_accounts`: account_id references `chart_of_accounts (id)`
- FK `fk_customer_invoice_lines_project_id_projects`: project_id references `projects (id)`
- UNIQUE `uq_customer_invoice_lines_customer_invoice_id_line_number` (customer_invoice_id, line_number)
- CHECK `ck_customer_invoice_lines_amount_positive`: `amount_minor > 0`
- CHECK `ck_customer_invoice_lines_functional_amount_non_negative`: `functional_amount_minor >= 0`
- CHECK `ck_customer_invoice_lines_quantity_with_price`: `(quantity_centi IS NULL) = (unit_price_minor IS NULL)`
- CHECK `ck_customer_invoice_lines_quantity_positive`: `quantity_centi IS NULL OR quantity_centi > 0`
- CHECK `ck_customer_invoice_lines_unit_price_positive`: `unit_price_minor IS NULL OR unit_price_minor > 0`
- CHECK `ck_customer_invoice_lines_amount_matches`: `quantity_centi IS NULL OR amount_minor = (quantity_centi * unit_price_minor + 50) / 100`
- INDEX `ix_customer_invoice_lines_project_id` (project_id)
- Triggers: `trg_customer_invoice_lines_draft_only_delete`, `trg_customer_invoice_lines_draft_only_insert`, `trg_customer_invoice_lines_draft_only_update` (see the Day 3 trigger list below)

---

## customer_receipts

Customer receipts, recorded by one user and approved by another. Approval posts Dr 1010, Cr 1100 per allocated invoice, and 7100 for realised FX. The whole amount must be allocated to invoices: unallocated cash is not supported on Day 3.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| receipt_number | VARCHAR(30) | NO | NULL | UNIQUE | RCT-{CC}-{NNNN}, unique. |
| customer_id | INTEGER | NO | NULL | FK to customers.id; indexed | Paying customer; must belong to the same company (trigger). |
| receipt_date | DATE | NO | NULL | indexed | Date cash was received; the GL date of the journal and the date of the settlement rate. |
| bank_account_code | VARCHAR(4) | NO | '1010' | CHECK ck_customer_receipts_bank_account | Bank GL account; only 1010 on Day 3 (CHECK). |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Receipt currency; equals the allocated invoices' currency. |
| amount_minor | INTEGER | NO | NULL | CHECK ck_customer_receipts_amount_positive | Amount received in minor units of currency_code; must equal the sum of the allocations and be greater than zero on submission (trigger). |
| payer_reference | VARCHAR(50) | NO | NULL |  | Reference given by the payer (up to 50 characters). |
| receipt_rate | VARCHAR(20) | NO | NULL | CHECK ck_customer_receipts_receipt_rate_format | Settlement rate for the receipt date, 4 dp text. |
| functional_amount_minor | INTEGER | NO | NULL | CHECK ck_customer_receipts_functional_amount_positive | Functional amount received: HALF_UP(amount_minor x receipt_rate). Debited to 1010. |
| carrying_amount_minor | INTEGER | NO | '0' | CHECK ck_customer_receipts_carrying_non_negative | Functional carrying amount of the invoices cleared on 1100. |
| realised_fx_minor | INTEGER | NO | '0' |  | Realised FX in functional minor units, signed: functional received less carrying cleared; positive is a gain. Booked to 7100. |
| status | VARCHAR(20) | NO | 'draft' | CHECK ck_customer_receipts_status_values, ck_customer_receipts_approved_has_approver_and_journal, ck_customer_receipts_rejected_has_reason; indexed | draft, pending_approval, approved or rejected (receipts cannot be cancelled). |
| recorded_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_customer_receipts_approver_not_recorder | User who recorded the receipt; the approver must differ (CHECK). |
| recorded_at | DATETIME | NO | NULL |  | Time the receipt was recorded, UTC. |
| submitted_at | DATETIME | YES | NULL |  | Time of submission for approval, UTC; NULL while a draft. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_customer_receipts_approver_not_recorder, ck_customer_receipts_approved_has_approver_and_journal | Approving user. The CHECK requires it to differ from the recorder (it passes while this column is NULL). |
| approved_at | DATETIME | YES | NULL |  | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id | User who rejected the document. |
| rejected_at | DATETIME | YES | NULL |  | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_customer_receipts_rejected_has_reason | Reason given on rejection; a CHECK requires it when the status is rejected. |
| journal_id | INTEGER | YES | NULL | FK to journal_headers.id; UNIQUE; CHECK ck_customer_receipts_approved_has_approver_and_journal | Journal posted when the customer receipt was approved; NULL until then. UNIQUE, so one journal belongs to at most one document; the journal's source_reference holds the document number (traceable both ways). |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_customer_receipts` (id)
- FK `fk_customer_receipts_company_id_companies`: company_id references `companies (id)`
- FK `fk_customer_receipts_customer_id_customers`: customer_id references `customers (id)`
- FK `fk_customer_receipts_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_customer_receipts_recorded_by_user_id_users`: recorded_by_user_id references `users (id)`
- FK `fk_customer_receipts_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_customer_receipts_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- FK `fk_customer_receipts_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- UNIQUE `uq_customer_receipts_receipt_number` (receipt_number)
- UNIQUE `uq_customer_receipts_journal_id` (journal_id)
- CHECK `ck_customer_receipts_status_values`: `status IN ('draft', 'pending_approval', 'approved', 'rejected')`
- CHECK `ck_customer_receipts_bank_account`: `bank_account_code IN ('1010')`
- CHECK `ck_customer_receipts_receipt_rate_format`: `receipt_rate GLOB '[0-9]*' AND receipt_rate NOT GLOB '*[^0-9.]*' AND receipt_rate NOT GLOB '*.*.*' AND receipt_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(receipt_rate AS REAL) > 0`
- CHECK `ck_customer_receipts_amount_positive`: `amount_minor > 0`
- CHECK `ck_customer_receipts_functional_amount_positive`: `functional_amount_minor > 0`
- CHECK `ck_customer_receipts_carrying_non_negative`: `carrying_amount_minor >= 0`
- CHECK `ck_customer_receipts_approver_not_recorder`: `approved_by_user_id <> recorded_by_user_id`
- CHECK `ck_customer_receipts_approved_has_approver_and_journal`: `status <> 'approved' OR (approved_by_user_id IS NOT NULL AND journal_id IS NOT NULL)`
- CHECK `ck_customer_receipts_rejected_has_reason`: `status <> 'rejected' OR rejection_reason IS NOT NULL`
- INDEX `ix_customer_receipts_company_id_receipt_date` (company_id, receipt_date)
- INDEX `ix_customer_receipts_company_id_status` (company_id, status)
- INDEX `ix_customer_receipts_customer_id` (customer_id)
- Triggers: `trg_customer_receipts_approved_frozen`, `trg_customer_receipts_draft_only_delete`, `trg_customer_receipts_insert_draft_only`, `trg_customer_receipts_party_insert`, `trg_customer_receipts_party_update`, `trg_customer_receipts_total_matches_lines` (see the Day 3 trigger list below)

---

## receipt_allocations

How a receipt is split across customer invoices. Editable only while the receipt is a draft; one row per receipt and invoice.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| customer_receipt_id | INTEGER | NO | NULL | FK to customer_receipts.id; in UNIQUE uq_receipt_allocations_customer_receipt_id_customer_invoice_id | Receipt allocated. |
| customer_invoice_id | INTEGER | NO | NULL | FK to customer_invoices.id; in UNIQUE uq_receipt_allocations_customer_receipt_id_customer_invoice_id; indexed | Invoice cleared in whole or part. |
| amount_minor | INTEGER | NO | NULL | CHECK ck_receipt_allocations_amount_positive | Amount allocated in the invoice currency, minor units; greater than zero. |
| carrying_minor | INTEGER | NO | NULL | CHECK ck_receipt_allocations_carrying_non_negative | Functional carrying amount of the invoice portion cleared on 1100. |

Constraints and indexes:

- PK `pk_receipt_allocations` (id)
- FK `fk_receipt_allocations_customer_receipt_id_customer_receipts`: customer_receipt_id references `customer_receipts (id)`
- FK `fk_receipt_allocations_customer_invoice_id_customer_invoices`: customer_invoice_id references `customer_invoices (id)`
- UNIQUE `uq_receipt_allocations_customer_receipt_id_customer_invoice_id` (customer_receipt_id, customer_invoice_id)
- CHECK `ck_receipt_allocations_amount_positive`: `amount_minor > 0`
- CHECK `ck_receipt_allocations_carrying_non_negative`: `carrying_minor >= 0`
- INDEX `ix_receipt_allocations_customer_invoice_id` (customer_invoice_id)
- Triggers: `trg_receipt_allocations_draft_only_delete`, `trg_receipt_allocations_draft_only_insert`, `trg_receipt_allocations_draft_only_update` (see the Day 3 trigger list below)

---

## timesheets

Contractor timesheets for an assignment period, recorded as submitted and decided by the assignment's named approver. Hours are integer hundredths (160.00 h = 16000). Approved plus disputed must equal submitted once decided (CHECK). A decided timesheet is frozen and cannot be deleted (triggers).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| timesheet_number | VARCHAR(30) | NO | NULL | UNIQUE | TS-{CC}-{YYYY}-{NNNN}, unique. |
| assignment_id | INTEGER | NO | NULL | FK to contractor_assignments.id; indexed | Contractor assignment the hours are worked under. |
| period_start | DATE | NO | NULL | CHECK ck_timesheets_period_order | First day of the period. |
| period_end | DATE | NO | NULL | CHECK ck_timesheets_period_order | Last day of the period; not before period_start. |
| submitted_date | DATE | NO | NULL | indexed | Date the contractor submitted the timesheet. |
| hours_submitted_centi | INTEGER | NO | NULL | CHECK ck_timesheets_hours_submitted_positive, ck_timesheets_decided_hours_add_up | Total hours submitted, hundredths; equals the sum of the lines; greater than zero. |
| hours_approved_centi | INTEGER | YES | NULL | CHECK ck_timesheets_hours_approved_range, ck_timesheets_decided_hours_add_up, ck_timesheets_partial_has_both, ck_timesheets_rejected_has_no_approved_hours | Total hours approved, hundredths; NULL until decided; equals the sum of the approved line hours. |
| hours_disputed_centi | INTEGER | YES | NULL | CHECK ck_timesheets_hours_disputed_range, ck_timesheets_decided_hours_add_up, ck_timesheets_approved_has_no_dispute, ck_timesheets_partial_has_both, ck_timesheets_rejected_has_no_approved_hours, ck_timesheets_dispute_reason_required | Hours disputed (submitted less approved), hundredths; NULL until decided. Disputed hours never reach the ledger. |
| dispute_reason | VARCHAR(500) | YES | NULL | CHECK ck_timesheets_dispute_reason_required | Reason for the dispute, 5 to 500 characters; required when disputed hours are above zero (CHECK). |
| status | VARCHAR(20) | NO | 'submitted' | CHECK ck_timesheets_status_values, ck_timesheets_decided_hours_add_up, ck_timesheets_approved_has_no_dispute, ck_timesheets_partial_has_both, ck_timesheets_rejected_has_no_approved_hours; indexed | submitted, approved (nothing disputed), partially_approved or rejected (everything disputed). |
| recorded_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_timesheets_approver_not_recorder | User who recorded the timesheet; the approver must differ (CHECK). |
| recorded_at | DATETIME | NO | NULL |  | Time the timesheet was recorded, UTC. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_timesheets_approver_not_recorder, ck_timesheets_decided_hours_add_up | Deciding approver for every outcome, including a rejection; must be the assignment's approver (engine) and differ from the recorder (CHECK). |
| approved_at | DATETIME | YES | NULL | CHECK ck_timesheets_decided_hours_add_up | Time of the decision, UTC. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. No database default. |

Constraints and indexes:

- PK `pk_timesheets` (id)
- FK `fk_timesheets_company_id_companies`: company_id references `companies (id)`
- FK `fk_timesheets_assignment_id_contractor_assignments`: assignment_id references `contractor_assignments (id)`
- FK `fk_timesheets_recorded_by_user_id_users`: recorded_by_user_id references `users (id)`
- FK `fk_timesheets_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- UNIQUE `uq_timesheets_timesheet_number` (timesheet_number)
- CHECK `ck_timesheets_period_order`: `period_end >= period_start`
- CHECK `ck_timesheets_hours_submitted_positive`: `hours_submitted_centi > 0`
- CHECK `ck_timesheets_status_values`: `status IN ('submitted', 'approved', 'partially_approved', 'rejected')`
- CHECK `ck_timesheets_approver_not_recorder`: `approved_by_user_id <> recorded_by_user_id`
- CHECK `ck_timesheets_hours_approved_range`: `hours_approved_centi IS NULL OR hours_approved_centi >= 0`
- CHECK `ck_timesheets_hours_disputed_range`: `hours_disputed_centi IS NULL OR hours_disputed_centi >= 0`
- CHECK `ck_timesheets_decided_hours_add_up`: `status = 'submitted' OR (hours_approved_centi IS NOT NULL AND hours_disputed_centi IS NOT NULL AND hours_approved_centi + hours_disputed_centi = hours_submitted_centi AND approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)`
- CHECK `ck_timesheets_approved_has_no_dispute`: `status <> 'approved' OR hours_disputed_centi = 0`
- CHECK `ck_timesheets_partial_has_both`: `status <> 'partially_approved' OR (hours_approved_centi > 0 AND hours_disputed_centi > 0)`
- CHECK `ck_timesheets_rejected_has_no_approved_hours`: `status <> 'rejected' OR (hours_approved_centi = 0 AND hours_disputed_centi > 0)`
- CHECK `ck_timesheets_dispute_reason_required`: `hours_disputed_centi IS NULL OR hours_disputed_centi = 0 OR (dispute_reason IS NOT NULL AND length(trim(dispute_reason)) BETWEEN 5 AND 500)`
- INDEX `ix_timesheets_assignment_id` (assignment_id)
- INDEX `ix_timesheets_company_id_status` (company_id, status)
- INDEX `ix_timesheets_company_id_submitted_date` (company_id, submitted_date)
- Triggers: `trg_timesheets_decided_frozen`, `trg_timesheets_decision_matches_lines`, `trg_timesheets_delete_submitted_only`, `trg_timesheets_insert_submitted_only` (see the Day 3 trigger list below)

---

## timesheet_lines

Weekly lines of a timesheet. Submitted hours never change; approved hours can be set only while the timesheet is still submitted (triggers).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| timesheet_id | INTEGER | NO | NULL | FK to timesheets.id; in UNIQUE uq_timesheet_lines_timesheet_id_week_start | Parent timesheet. |
| week_start | DATE | NO | NULL | in UNIQUE uq_timesheet_lines_timesheet_id_week_start | First day of the week; unique per timesheet. |
| hours_centi | INTEGER | NO | NULL | CHECK ck_timesheet_lines_hours_positive, ck_timesheet_lines_hours_approved_range | Hours submitted for the week, hundredths; greater than zero. |
| hours_approved_centi | INTEGER | YES | NULL | CHECK ck_timesheet_lines_hours_approved_range | Hours approved for the week, hundredths; NULL until decided; 0 up to hours_centi (CHECK). |

Constraints and indexes:

- PK `pk_timesheet_lines` (id)
- FK `fk_timesheet_lines_timesheet_id_timesheets`: timesheet_id references `timesheets (id)`
- UNIQUE `uq_timesheet_lines_timesheet_id_week_start` (timesheet_id, week_start)
- CHECK `ck_timesheet_lines_hours_positive`: `hours_centi > 0`
- CHECK `ck_timesheet_lines_hours_approved_range`: `hours_approved_centi IS NULL OR (hours_approved_centi >= 0 AND hours_approved_centi <= hours_centi)`
- Triggers: `trg_timesheet_lines_approved_hours_while_submitted`, `trg_timesheet_lines_delete_submitted_only`, `trg_timesheet_lines_hours_immutable`, `trg_timesheet_lines_insert_submitted_only` (see the Day 3 trigger list below)

---

## Day 2 triggers

Seven SQLite triggers, created by raw SQL in `0002_day2_general_ledger` and dropped by its `downgrade`. Revision 0003 drops and recreates them, unchanged, when it rebuilds the three ledger tables (SQLite cannot alter a CHECK in place). They are the database's own immutability rules and apply to every writer, including the seed and raw SQL. Each is `BEFORE` the event and ends in `RAISE(ABORT, ...)`, so the statement fails with an integrity error.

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
- The Day 2 gap (a header in `pending_approval` or `approved` editable by raw SQL, any INSERT into `ledger_entries` allowed) is closed by the four Day 3 ledger-hardening triggers below (backlog B2-P1-3).
- `seed --reset` has to empty these tables. Inside its single transaction it reads the trigger definitions from `sqlite_master`, drops them, deletes every row, and recreates them; a failure rolls everything back, triggers included (`backend/app/demo_data/seed.py`, `delete_all_rows`).

---

## Day 3 triggers: ledger hardening

Four SQLite triggers added by `0003_day3_ap_ar_contractors` (closing Day 2 backlog B2-P1-3). The seven Day 2 triggers listed above are recreated unchanged after the ledger tables are rebuilt, so `journal_headers`, `journal_lines` and `ledger_entries` carry 11 triggers at head. Each is `BEFORE` the event and ends in `RAISE(ABORT, ...)`.

| Trigger | Table and event | Fires when | Message | What it prevents |
|---|---|---|---|---|
| `trg_journal_headers_insert_draft_only` | `journal_headers`, INSERT | the new header's status is not `draft` | `a journal header can only be inserted as a draft` | Inserting a journal header that is already approved, posted or rejected (workflow bypass). |
| `trg_journal_headers_workflow_columns_only` | `journal_headers`, UPDATE | the old status is `pending_approval` or `approved` and any column other than the workflow columns changes (status, approved/posted/rejected by and at, rejection source and reasons, updated_at) | `a submitted journal can only change its workflow columns` | Editing the content (date, description, totals, reference, source and so on) of a submitted or approved journal. |
| `trg_journal_headers_status_transitions` | `journal_headers`, UPDATE | the status changes to anything other than draft to pending_approval or rejected, pending_approval to approved or rejected, approved to posted | `illegal journal status transition` | Illegal jumps such as draft to posted, or posted back to approved. |
| `trg_ledger_entries_match_line` | `ledger_entries`, INSERT | the new entry does not equal a line of its journal: journal approved, same line, company, GL date, period, account, side and functional amount | `a ledger entry must equal a line of an approved journal` | Writing a ledger entry that is not a copy of a line of an approved journal. The engine inserts entries before it sets `posted`. |

---

## Day 3 triggers: document integrity

Seventy-four SQLite triggers created in the sub-ledger section of the same migration, by raw SQL (`_subledger_triggers()`), dropped by its `downgrade` (which first refuses if any Day 3 table holds rows). They apply to every writer, including the seed and raw SQL, and are the database's last line of defence behind the engines. Each is `BEFORE` the event and ends in `RAISE(ABORT, ...)`. Counts by group: draft-only child tables 18 (six child tables, three triggers each); draft-only header insert and delete 12 (six header tables); frozen once approved or released 6; total and count checks on submission 6; party and company checks 12; goods receipts 7; timesheets and timesheet lines 8; payment batch line checks 4; purchase order status after approval 1. Total 74.

| Trigger | Table and event | Fires when | Message | What it prevents |
|---|---|---|---|---|
| `trg_customer_invoice_lines_draft_only_delete` | `customer_invoice_lines`, DELETE | the parent document is not a `draft` | `customer invoice lines can only be deleted while the parent document is a draft` | Deleting customer invoice lines after the parent document was submitted. |
| `trg_customer_invoice_lines_draft_only_insert` | `customer_invoice_lines`, INSERT | the parent document is not a `draft` | `customer invoice lines can only be added while the parent document is a draft` | Adding customer invoice lines after the parent document was submitted. |
| `trg_customer_invoice_lines_draft_only_update` | `customer_invoice_lines`, UPDATE | the parent document is not a `draft` (old or new parent) | `customer invoice lines can only be changed while the parent document is a draft` | Changing (or moving) customer invoice lines after the parent document was submitted. |
| `trg_customer_invoices_approved_frozen` | `customer_invoices`, UPDATE | the old status is `approved` and any column other than updated_at changes (status included) | `an approved customer invoice cannot be changed` | Any change to an approved customer invoice; corrections go through a credit note or reversal path, not an edit. |
| `trg_customer_invoices_draft_only_delete` | `customer_invoices`, DELETE | the old row's status is not `draft` | `only a draft customer invoice can be deleted` | Deleting a customer invoice that has left draft. |
| `trg_customer_invoices_insert_draft_only` | `customer_invoices`, INSERT | the new row's status is not `draft` | `a customer invoice can only be inserted as a draft` | Inserting a customer invoice that already has a later status (workflow bypass). |
| `trg_customer_invoices_party_insert` | `customer_invoices`, INSERT | the party row is not in the document's company | `the party must belong to the document company` | A document whose party belongs to another company. |
| `trg_customer_invoices_party_update` | `customer_invoices`, UPDATE | the party row is not in the document's company | `the party must belong to the document company` | A document whose party belongs to another company. |
| `trg_customer_invoices_total_matches_lines` | `customer_invoices`, UPDATE | a draft becomes `pending_approval` or `approved` and the header total differs from the sum of its lines, or is zero | `the gross minor must equal the sum of the lines and be greater than zero when a document is submitted` | Submitting a document whose stored total does not equal its lines. |
| `trg_customer_receipts_approved_frozen` | `customer_receipts`, UPDATE | the old status is `approved` and any column other than updated_at changes (status included) | `an approved customer receipt cannot be changed` | Any change to an approved customer receipt; corrections go through a credit note or reversal path, not an edit. |
| `trg_customer_receipts_draft_only_delete` | `customer_receipts`, DELETE | the old row's status is not `draft` | `only a draft customer receipt can be deleted` | Deleting a customer receipt that has left draft. |
| `trg_customer_receipts_insert_draft_only` | `customer_receipts`, INSERT | the new row's status is not `draft` | `a customer receipt can only be inserted as a draft` | Inserting a customer receipt that already has a later status (workflow bypass). |
| `trg_customer_receipts_party_insert` | `customer_receipts`, INSERT | the party row is not in the document's company | `the party must belong to the document company` | A document whose party belongs to another company. |
| `trg_customer_receipts_party_update` | `customer_receipts`, UPDATE | the party row is not in the document's company | `the party must belong to the document company` | A document whose party belongs to another company. |
| `trg_customer_receipts_total_matches_lines` | `customer_receipts`, UPDATE | a draft becomes `pending_approval` or `approved` and the header total differs from the sum of its lines, or is zero | `the amount minor must equal the sum of the lines and be greater than zero when a document is submitted` | Submitting a document whose stored total does not equal its lines. |
| `trg_goods_receipt_lines_no_delete` | `goods_receipt_lines`, DELETE | always | `goods receipt lines are immutable: delete refused` | Changing or deleting a goods receipt line; receipts are evidence of delivery. |
| `trg_goods_receipt_lines_no_over_receipt` | `goods_receipt_lines`, INSERT | received to date plus the new quantity exceeds the ordered quantity of the PO line | `received quantity cannot exceed the ordered quantity` | Over-receipt. |
| `trg_goods_receipt_lines_no_update` | `goods_receipt_lines`, UPDATE | always | `goods receipt lines are immutable: update refused` | Changing or deleting a goods receipt line; receipts are evidence of delivery. |
| `trg_goods_receipt_lines_same_po` | `goods_receipt_lines`, INSERT | the PO line belongs to a different purchase order than the receipt | `a goods receipt line must belong to a line of the receipt purchase order` | A receipt line against another order's line. |
| `trg_goods_receipts_approved_po_only` | `goods_receipts`, INSERT | the purchase order is not `approved` or belongs to another company | `a goods receipt needs an approved purchase order of the same company` | Receiving goods against a draft, rejected, cancelled or foreign order. |
| `trg_goods_receipts_no_delete` | `goods_receipts`, DELETE | always | `goods receipts are immutable: delete refused` | Changing or deleting a goods receipt; receipts are evidence of delivery. |
| `trg_goods_receipts_no_update` | `goods_receipts`, UPDATE | always | `goods receipts are immutable: update refused` | Changing or deleting a goods receipt; receipts are evidence of delivery. |
| `trg_payment_batch_lines_draft_only_delete` | `payment_batch_lines`, DELETE | the parent document is not a `draft` | `payment batch lines can only be deleted while the parent document is a draft` | Deleting payment batch lines after the parent document was submitted. |
| `trg_payment_batch_lines_draft_only_insert` | `payment_batch_lines`, INSERT | the parent document is not a `draft` | `payment batch lines can only be added while the parent document is a draft` | Adding payment batch lines after the parent document was submitted. |
| `trg_payment_batch_lines_draft_only_update` | `payment_batch_lines`, UPDATE | the parent document is not a `draft` (old or new parent) | `payment batch lines can only be changed while the parent document is a draft` | Changing (or moving) payment batch lines after the parent document was submitted. |
| `trg_payment_batch_lines_one_live_batch_insert` | `payment_batch_lines`, INSERT | the invoice or credit note is already on a payment line of another batch that is not rejected or cancelled | `a document can be in one live payment batch only` | Paying a document twice through two live batches. |
| `trg_payment_batch_lines_one_live_batch_update` | `payment_batch_lines`, UPDATE | the invoice or credit note is already on a payment line of another batch that is not rejected or cancelled | `a document can be in one live payment batch only` | Paying a document twice through two live batches. |
| `trg_payment_batch_lines_payable_insert` | `payment_batch_lines`, INSERT | the document is not `approved`, or its counterparty, currency or company differs from the payment's | `a payment line needs an approved document of the payment counterparty and currency` | Putting an unapproved or mismatched document on a payment. |
| `trg_payment_batch_lines_payable_update` | `payment_batch_lines`, UPDATE | the document is not `approved`, or its counterparty, currency or company differs from the payment's | `a payment line needs an approved document of the payment counterparty and currency` | Putting an unapproved or mismatched document on a payment. |
| `trg_payment_batches_count_matches_payments` | `payment_batches`, UPDATE | a draft batch is submitted and `payment_count` differs from the number of its payments | `the payment count must equal the number of payments when a batch is submitted` | Submitting a batch whose payment count is wrong. |
| `trg_payment_batches_draft_only_delete` | `payment_batches`, DELETE | the old row's status is not `draft` | `only a draft payment batch can be deleted` | Deleting a payment batch that has left draft. |
| `trg_payment_batches_insert_draft_only` | `payment_batches`, INSERT | the new row's status is not `draft` | `a payment batch can only be inserted as a draft` | Inserting a payment batch that already has a later status (workflow bypass). |
| `trg_payment_batches_released_frozen` | `payment_batches`, UPDATE | the old status is `released` and any column other than updated_at changes | `a released payment batch cannot be changed` | Any change to a released payment batch. |
| `trg_payment_batches_total_matches_lines` | `payment_batches`, UPDATE | a draft becomes `pending_approval` or `approved` and the header total differs from the sum of its lines, or is zero | `the total functional minor must equal the sum of the lines and be greater than zero when a document is submitted` | Submitting a document whose stored total does not equal its lines. |
| `trg_purchase_order_lines_draft_only_delete` | `purchase_order_lines`, DELETE | the parent document is not a `draft` | `purchase order lines can only be deleted while the parent document is a draft` | Deleting purchase order lines after the parent document was submitted. |
| `trg_purchase_order_lines_draft_only_insert` | `purchase_order_lines`, INSERT | the parent document is not a `draft` | `purchase order lines can only be added while the parent document is a draft` | Adding purchase order lines after the parent document was submitted. |
| `trg_purchase_order_lines_draft_only_update` | `purchase_order_lines`, UPDATE | the parent document is not a `draft` (old or new parent) | `purchase order lines can only be changed while the parent document is a draft` | Changing (or moving) purchase order lines after the parent document was submitted. |
| `trg_purchase_orders_approved_frozen` | `purchase_orders`, UPDATE | the old status is `approved` or `closed` and any column other than status, closed_at, cancelled_at, updated_at changes | `an approved purchase order cannot be changed` | Editing an approved purchase order (it can only be closed or cancelled). |
| `trg_purchase_orders_draft_only_delete` | `purchase_orders`, DELETE | the old row's status is not `draft` | `only a draft purchase order can be deleted` | Deleting a purchase order that has left draft. |
| `trg_purchase_orders_insert_draft_only` | `purchase_orders`, INSERT | the new row's status is not `draft` | `a purchase order can only be inserted as a draft` | Inserting a purchase order that already has a later status (workflow bypass). |
| `trg_purchase_orders_party_insert` | `purchase_orders`, INSERT | the party row is not in the document's company | `the party must belong to the document company` | A document whose party belongs to another company. |
| `trg_purchase_orders_party_update` | `purchase_orders`, UPDATE | the party row is not in the document's company | `the party must belong to the document company` | A document whose party belongs to another company. |
| `trg_purchase_orders_status_after_approval` | `purchase_orders`, UPDATE | the old status is `approved` and the new one is not approved, closed or cancelled, or the old status is `closed` and the new one differs | `an approved purchase order can only be closed or cancelled` | Re-opening or re-routing an approved order. |
| `trg_purchase_orders_total_matches_lines` | `purchase_orders`, UPDATE | a draft becomes `pending_approval` or `approved` and the header total differs from the sum of its lines, or is zero | `the total minor must equal the sum of the lines and be greater than zero when a document is submitted` | Submitting a document whose stored total does not equal its lines. |
| `trg_receipt_allocations_draft_only_delete` | `receipt_allocations`, DELETE | the parent document is not a `draft` | `receipt allocations can only be deleted while the parent document is a draft` | Deleting receipt allocations after the parent document was submitted. |
| `trg_receipt_allocations_draft_only_insert` | `receipt_allocations`, INSERT | the parent document is not a `draft` | `receipt allocations can only be added while the parent document is a draft` | Adding receipt allocations after the parent document was submitted. |
| `trg_receipt_allocations_draft_only_update` | `receipt_allocations`, UPDATE | the parent document is not a `draft` (old or new parent) | `receipt allocations can only be changed while the parent document is a draft` | Changing (or moving) receipt allocations after the parent document was submitted. |
| `trg_supplier_credit_notes_approved_frozen` | `supplier_credit_notes`, UPDATE | the old status is `approved` and any column other than updated_at changes (status included) | `an approved supplier credit note cannot be changed` | Any change to an approved supplier credit note; corrections go through a credit note or reversal path, not an edit. |
| `trg_supplier_credit_notes_draft_only_delete` | `supplier_credit_notes`, DELETE | the old row's status is not `draft` | `only a draft supplier credit note can be deleted` | Deleting a supplier credit note that has left draft. |
| `trg_supplier_credit_notes_insert_draft_only` | `supplier_credit_notes`, INSERT | the new row's status is not `draft` | `a supplier credit note can only be inserted as a draft` | Inserting a supplier credit note that already has a later status (workflow bypass). |
| `trg_supplier_credit_notes_party_insert` | `supplier_credit_notes`, INSERT | neither the supplier nor the contractor row has the document's `counterparty_code` and company | `the counterparty must be a supplier or contractor of the document company` | A document pointing at a party of another company, or whose copied counterparty code does not match the party row. |
| `trg_supplier_credit_notes_party_update` | `supplier_credit_notes`, UPDATE | neither the supplier nor the contractor row has the document's `counterparty_code` and company | `the counterparty must be a supplier or contractor of the document company` | A document pointing at a party of another company, or whose copied counterparty code does not match the party row. |
| `trg_supplier_invoice_lines_draft_only_delete` | `supplier_invoice_lines`, DELETE | the parent document is not a `draft` | `supplier invoice lines can only be deleted while the parent document is a draft` | Deleting supplier invoice lines after the parent document was submitted. |
| `trg_supplier_invoice_lines_draft_only_insert` | `supplier_invoice_lines`, INSERT | the parent document is not a `draft` | `supplier invoice lines can only be added while the parent document is a draft` | Adding supplier invoice lines after the parent document was submitted. |
| `trg_supplier_invoice_lines_draft_only_update` | `supplier_invoice_lines`, UPDATE | the parent document is not a `draft` (old or new parent) | `supplier invoice lines can only be changed while the parent document is a draft` | Changing (or moving) supplier invoice lines after the parent document was submitted. |
| `trg_supplier_invoices_approved_frozen` | `supplier_invoices`, UPDATE | the old status is `approved` and any column other than updated_at changes (status included) | `an approved supplier invoice cannot be changed` | Any change to an approved supplier invoice; corrections go through a credit note or reversal path, not an edit. |
| `trg_supplier_invoices_draft_only_delete` | `supplier_invoices`, DELETE | the old row's status is not `draft` | `only a draft supplier invoice can be deleted` | Deleting a supplier invoice that has left draft. |
| `trg_supplier_invoices_insert_draft_only` | `supplier_invoices`, INSERT | the new row's status is not `draft` | `a supplier invoice can only be inserted as a draft` | Inserting a supplier invoice that already has a later status (workflow bypass). |
| `trg_supplier_invoices_party_insert` | `supplier_invoices`, INSERT | neither the supplier nor the contractor row has the document's `counterparty_code` and company | `the counterparty must be a supplier or contractor of the document company` | A document pointing at a party of another company, or whose copied counterparty code does not match the party row. |
| `trg_supplier_invoices_party_update` | `supplier_invoices`, UPDATE | neither the supplier nor the contractor row has the document's `counterparty_code` and company | `the counterparty must be a supplier or contractor of the document company` | A document pointing at a party of another company, or whose copied counterparty code does not match the party row. |
| `trg_supplier_invoices_total_matches_lines` | `supplier_invoices`, UPDATE | a draft becomes `pending_approval` or `approved` and the header total differs from the sum of its lines, or is zero | `the total minor must equal the sum of the lines and be greater than zero when a document is submitted` | Submitting a document whose stored total does not equal its lines. |
| `trg_supplier_payments_draft_only_delete` | `supplier_payments`, DELETE | the parent document is not a `draft` | `supplier payments can only be deleted while the parent document is a draft` | Deleting supplier payments after the parent document was submitted. |
| `trg_supplier_payments_draft_only_insert` | `supplier_payments`, INSERT | the parent document is not a `draft` | `supplier payments can only be added while the parent document is a draft` | Adding supplier payments after the parent document was submitted. |
| `trg_supplier_payments_draft_only_update` | `supplier_payments`, UPDATE | the parent document is not a `draft` (old or new parent) | `supplier payments can only be changed while the parent document is a draft` | Changing (or moving) supplier payments after the parent document was submitted. Exception: at release, `journal_id` may be set once (NULL to a value) on the payments of an approved batch and nothing else may change. |
| `trg_supplier_payments_party_insert` | `supplier_payments`, INSERT | neither the supplier nor the contractor row has the document's `counterparty_code` and company | `the counterparty must be a supplier or contractor of the document company` | A document pointing at a party of another company, or whose copied counterparty code does not match the party row. |
| `trg_supplier_payments_party_update` | `supplier_payments`, UPDATE | neither the supplier nor the contractor row has the document's `counterparty_code` and company | `the counterparty must be a supplier or contractor of the document company` | A document pointing at a party of another company, or whose copied counterparty code does not match the party row. |
| `trg_timesheet_lines_approved_hours_while_submitted` | `timesheet_lines`, UPDATE | approved hours change and the parent timesheet is not `submitted` | `approved hours can only change while the timesheet is submitted` | Changing approved hours after the decision. |
| `trg_timesheet_lines_delete_submitted_only` | `timesheet_lines`, DELETE | the parent timesheet is not `submitted` | `timesheet lines can only be deleted while the timesheet is submitted` | Deleting lines of a decided timesheet. |
| `trg_timesheet_lines_hours_immutable` | `timesheet_lines`, UPDATE | hours_centi, timesheet_id or week_start changes | `submitted hours of a timesheet line never change` | Altering the hours the contractor submitted. |
| `trg_timesheet_lines_insert_submitted_only` | `timesheet_lines`, INSERT | the parent timesheet is not `submitted` | `timesheet lines can only be added while the timesheet is submitted` | Adding lines to a decided timesheet. |
| `trg_timesheets_decided_frozen` | `timesheets`, UPDATE | the old status is not `submitted` and any column other than updated_at changes | `a decided timesheet cannot be changed` | Changing a decided timesheet. |
| `trg_timesheets_decision_matches_lines` | `timesheets`, UPDATE | a submitted timesheet is decided and the submitted hours differ from the lines, any line has no approved hours, or the approved hours differ from the sum of the lines' approved hours | `timesheet hours must equal the sum of its lines when the timesheet is decided` | Deciding a timesheet whose totals do not equal its lines. |
| `trg_timesheets_delete_submitted_only` | `timesheets`, DELETE | the old status is not `submitted` | `a decided timesheet cannot be deleted` | Deleting a decided timesheet. |
| `trg_timesheets_insert_submitted_only` | `timesheets`, INSERT | the new timesheet's status is not `submitted` | `a timesheet is recorded as submitted` | Recording a timesheet that is already decided. |

---

## alembic_version

Alembic's revision table. It stands in for `schema_migrations` named in the Day 1 plan. After `alembic upgrade head` it holds one row with `version_num` = `0003_day3_ap_ar_contractors` (`0002_day2_general_ledger` after revision 0002, `0001_day1_foundation` after revision 0001 only). It is created by Alembic, not by revision 0001, so it is not in any migration's `upgrade()`.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| version_num | VARCHAR(32) | NO | NULL | PK (`alembic_version_pkc`) | Current revision identifier. |

Constraints and indexes:

- PK `alembic_version_pkc` (version_num)
