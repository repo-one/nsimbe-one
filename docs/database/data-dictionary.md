# Data dictionary (migrations 0001_day1_foundation, 0002_day2_general_ledger, 0003_day3_ap_ar_contractors, 0004_day4_banking_reconciliation, 0005_day5_fx_treasury and 0006_day6_project_finance)

Source: `backend/migrations/versions/0001_day1_foundation.py` (13 tables), `backend/migrations/versions/0002_day2_general_ledger.py` (6 tables and 7 triggers) and `backend/migrations/versions/0003_day3_ap_ar_contractors.py` (rebuilds `journal_headers`, `journal_lines` and `ledger_entries`; creates 21 tables, 4 ledger-hardening triggers and 74 document-integrity triggers; recreates the 7 Day 2 triggers). Purpose text follows `docs/architecture/day-01-plan.md`, `day-02-plan.md` and `day-03-plan.md`; where the code differs from a plan, the code is described. Types are as declared in the migration. Nullability and defaults are as in the migrated SQLite schema. `backend/migrations/versions/0004_day4_banking_reconciliation.py` rebuilds `journal_headers` (new sources and a partial unique index), adds `bank_ref` to `journal_lines` and `ledger_entries`, recreates the 11 ledger triggers (only `trg_ledger_entries_match_line` changed), and creates 12 banking tables with 18 triggers. Purpose text follows `docs/architecture/day-04-plan.md` as well; where the code differs from a plan, the code is described. `backend/migrations/versions/0005_day5_fx_treasury.py` rebuilds `journal_headers` (three new sources), `exchange_rates` (a `created_by_user_id` column, a source CHECK, two insert-only triggers), `payment_batches` and `customer_receipts` (the `bank_account_code IN ('1010')` CHECK dropped, `bank_account_id` added and backfilled, bank-account triggers added), and creates six FX and treasury tables (`fx_revaluations`, `fx_revaluation_lines`, `contracts`, `contract_milestones`, `fx_transactions`, `intercompany_transactions`) with 29 triggers in all. Purpose text follows `docs/architecture/day-05-plan.md` as well. `backend/migrations/versions/0006_day6_project_finance.py` rebuilds no table: it adds columns to `projects` (5), `contracts` (5), `contract_milestones` (1) and `customer_invoices` (1) with `ALTER TABLE ... ADD COLUMN` (each new column NULL or defaulted, so every Day 5 row reads as Day 5) and creates ten project-finance tables (`project_budgets`, `project_budget_lines`, `project_take_ons`, `project_costs`, `project_revenue`, `project_variations`, `project_forecasts`, `project_forecast_lines`, `work_in_progress`, `project_retention`) with 50 triggers in all. Purpose text follows `docs/architecture/day-06-plan.md` as well. All rates and all amounts in the database are synthetic.

Conventions used below:

- No foreign key declares `ON DELETE` or `ON UPDATE`, so SQLite's default `NO ACTION` applies to every FK.
- Primary key and UNIQUE constraints are backed by SQLite auto-indexes named `sqlite_autoindex_<table>_<n>`. They are listed here under their constraint names.
- `NULL` in the Default column means no default is declared.

Tables are listed in dependency order: the 13 Day 1 tables, then the 6 Day 2 tables (the three ledger tables as they are after revision 0004), then the 21 Day 3 tables, then the 12 Day 4 banking tables, then the 6 Day 5 FX and treasury tables, then the 10 Day 6 project-finance tables, then the triggers (Day 2, Day 3 ledger hardening, Day 3 document integrity, Day 4 banking and reconciliation, Day 5 FX and treasury, Day 6 project finance), then `alembic_version`. 69 tables in all: 68 application tables and `alembic_version`; 182 triggers. The Day 6 columns added to the four existing tables are listed at the end of each of those tables (`projects`, `contracts`, `contract_milestones`, `customer_invoices`).

The Type, Null and Default columns of every table in this file were checked against `PRAGMA table_info` of a temporary SQLite database migrated to head, and the keys, constraints, indexes and triggers against the table DDL and `sqlite_master` (see `DATABASE_DESIGN.md` section 8 for how). Day 2 migration revision: `0002_day2_general_ledger` (down revision `0001_day1_foundation`).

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

Minimal project master data (the 12 projects of the Day 2 plan) so that journal lines and ledger entries carry a real project dimension. Day 6 adds the start and planned completion dates, the client customer, the project manager and a description (demonstration master data written by the seed for all 12 projects), and the project-finance tables refer to it.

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
| start_on | DATE | YES | NULL | CHECK ck_projects_completion_after_start | Project start date (Day 6 master data; NULL when not set). |
| planned_completion_on | DATE | YES | NULL | CHECK ck_projects_completion_after_start | Planned completion date; not before the start date when both are set (CHECK). |
| client_customer_id | INTEGER | YES | NULL | FK to customers.id | The project's client; must be a customer of the project's company (triggers). |
| project_manager_user_id | INTEGER | YES | NULL | FK to users.id | The project manager (a user). |
| description | VARCHAR(500) | YES | NULL |  | One-sentence description of the project (demonstration master data). |

Constraints and indexes:

- PK `pk_projects` (id)
- FK `fk_projects_company_id_companies`: company_id references `companies (id)`, no ON DELETE/UPDATE clause
- FK `fk_projects_currency_code_currencies`: currency_code references `currencies (code)`, no ON DELETE/UPDATE clause
- UNIQUE `uq_projects_code` (code)
- UNIQUE `uq_projects_name` (name)
- CHECK `ck_projects_status_values`: `status IN ('active', 'completed', 'on_hold')`
- INDEX `ix_projects_company_id` (company_id), non-unique
- FK `fk_projects_client_customer_id_customers`: client_customer_id references `customers (id)`
- FK `fk_projects_project_manager_user_id_users`: project_manager_user_id references `users (id)`
- CHECK `ck_projects_completion_after_start`: `planned_completion_on IS NULL OR start_on IS NULL OR planned_completion_on >= start_on`
- Triggers: `trg_projects_client_insert`, `trg_projects_client_update` (see the Day 6 trigger list below)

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

One row per journal: a manual journal, a reversal, a sub-ledger journal posted by AP or AR (`source` `ap_*` or `ar_*`, Day 3), an opening-balance (take-on) journal, a bank journal (`bank_charges`, `bank_suspense`, `suspense_clearance`, Day 4), or an FX and treasury journal (`fx_revaluation`, `fx_conversion`, `intercompany`, Day 5). Holds the workflow state, who did each step and when, the stored totals and the rejection record. Amounts are integer minor units in the company's functional currency. There is no separate approvals table: the approval history is the `approved_*`, `posted_*` and `rejected_*` columns plus the `audit_logs` rows.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed (company_id, status) and (company_id, gl_date) | Company that owns the journal. |
| journal_number | VARCHAR(30) | YES | NULL | UNIQUE | MJ-{entity prefix UK, EU or ME}-YYYY-MM-NNNN for manual journals; AP-{prefix}-YYYY-MM-NNNN or AR-{prefix}-YYYY-MM-NNNN for sub-ledger journals; OB-{prefix}-YYYY-MM-NNNN for the opening-balance journal; BK-{prefix}-YYYY-MM-NNNN for the three bank sources; FX-{prefix}-YYYY-MM-NNNN for `fx_revaluation` and `fx_conversion` journals, IC-{prefix}-YYYY-MM-NNNN for `intercompany` journals (series MJ, AP, AR, OB, BK, FX and IC in `journal_sequences`). NULL while the journal is a draft; assigned at first submission (or when a reversal is created), including for journals that are then rejected. |
| source | VARCHAR(20) | NO | 'manual' | CHECK ck_journal_headers_source_values; partial unique index | Origin of the journal: `manual`, `ap_invoice`, `ap_credit_note`, `ap_payment`, `ar_invoice`, `ar_receipt`, (added by 0004) `opening_balance`, `bank_charges`, `bank_suspense` or `suspense_clearance`, and (added by 0005) `fx_revaluation`, `fx_conversion` or `intercompany`. Only `manual` and `opening_balance` are created through the journal workflow; every other source is posted by an engine. Sub-ledger, opening-balance and bank journals cannot be reversed through the journal reverse endpoint (409 `subledger_journal`); the correction goes through the source process. The three Day 5 sources are also refused by the journal approve, reject and post endpoints (409 `subledger_journal`): their own workflows (revaluation, FX transaction, intercompany) approve and post them. At most one live (not rejected) `opening_balance` journal per company (partial unique index). |
| source_reference | VARCHAR(50) | YES | NULL | | Added by revision 0003. Reference of the source document: the supplier invoice number (the SB- number for a self-bill), the supplier credit note number, the payment number PAY-..., the customer invoice number or the receipt number; from Day 4 for a bank adjustment `{session number}/ADJ-{adjustment id}` and for a suspense clearance `SUSP-{bank transaction ID}`; NULL for manual and opening-balance journals. With `source`, links a journal back to its document; the document's `journal_id` links forward. |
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
- CHECK `ck_journal_headers_source_values`: `source IN ('manual', 'ap_invoice', 'ap_credit_note', 'ap_payment', 'ar_invoice', 'ar_receipt', 'opening_balance', 'bank_charges', 'bank_suspense', 'suspense_clearance', 'fx_revaluation', 'fx_conversion', 'intercompany')` (widened by 0004 and 0005)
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
- UNIQUE partial INDEX `uq_journal_headers_opening_balance_live` (company_id) WHERE `source = 'opening_balance' AND status <> 'rejected'`: at most one live opening-balance (take-on) journal per company (added by 0004)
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
| bank_ref | VARCHAR(30) | YES | NULL |  | Added by 0004 (appended as the last column). The bank transaction ID a line of a bank-source journal (`bank_charges`, `bank_suspense`, `suspense_clearance`) was posted from, 1 to 30 characters; NULL on every other line. The ledger engine refuses it on any other source (422 `bank_ref_not_allowed`). A cash-book line posted before its statement existed has none stored; the API shows the bank transaction ID of the active reconciliation match that clears it instead. |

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
| bank_ref | VARCHAR(30) | YES | NULL |  | Added by 0004 (appended as the last column). Copied from the journal line by the engine; trigger `trg_ledger_entries_match_line` requires it to equal the line's `bank_ref` (NULL-safe). The entry is immutable like the rest of the row, so a match made later never writes it. |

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
- Triggers: `trg_ledger_entries_no_update`, `trg_ledger_entries_no_delete` (Day 2); `trg_ledger_entries_match_line` (Day 3, extended by 0004 to tie `bank_ref`) (see the trigger lists below)

---

## exchange_rates

Synthetic exchange rates: functional-currency units per one unit of the transaction currency, one row per currency pair and date (for EURGBP, GBP per 1 EUR). Day 3 seeds the eight EURGBP rows of the bar (`CONVENTIONS.md` section 4, source `synthetic_bar`); Day 5 seeds deterministic demo rates for the other pairs (source `synthetic_demo`) and lets a Treasury Analyst or Financial Controller add a rate (source `manual`). No rate is market data. Lookup is by exact date; there is no nearest-date fallback and no inverse or cross-rate derivation (`rate_not_found`). The table is insert-only from 0005: two triggers refuse UPDATE and DELETE, so a wrong rate is never edited in place.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| from_currency | CHAR(3) | NO | NULL | FK to currencies.code; in UNIQUE uq_exchange_rates_from_currency_to_currency_rate_date; CHECK ck_exchange_rates_pair_differs | Transaction currency (the currency being converted). |
| to_currency | CHAR(3) | NO | NULL | FK to currencies.code; in UNIQUE uq_exchange_rates_from_currency_to_currency_rate_date; CHECK ck_exchange_rates_pair_differs | Functional currency the rate converts into. The CHECK requires it to differ from from_currency. |
| rate_date | DATE | NO | NULL | in UNIQUE uq_exchange_rates_from_currency_to_currency_rate_date; indexed | Date the rate applies to; documents use their own document date. |
| rate | VARCHAR(20) | NO | NULL | CHECK ck_exchange_rates_rate_format | Rate as 4 dp text, for example '0.8650'; greater than zero. Text so that no float enters the money path. |
| rate_type | VARCHAR(10) | NO | 'daily' | CHECK ck_exchange_rates_rate_type_values | daily or closing. A rate is looked up by pair and exact date whichever its type; a revaluation reads the rate of the period end date. |
| source | VARCHAR(30) | NO | NULL | CHECK ck_exchange_rates_source_values | `synthetic_bar` (the eight bar EURGBP rates), `synthetic_demo` (the Day 5 seed's generated rates) or `manual` (entered by a user through `POST /exchange-rates`). The CHECK was added by 0005; existing rows keep `synthetic_bar`. All are synthetic, not market data. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. No database default. |
| created_by_user_id | INTEGER | YES | NULL | FK to users.id | Added by 0005 (the last column). The user who entered a `manual` rate; NULL for seeded rates. |

Constraints and indexes:

- PK `pk_exchange_rates` (id)
- FK `fk_exchange_rates_from_currency_currencies`: from_currency references `currencies (code)`
- FK `fk_exchange_rates_to_currency_currencies`: to_currency references `currencies (code)`
- FK `fk_exchange_rates_created_by_user_id_users`: created_by_user_id references `users (id)`
- UNIQUE `uq_exchange_rates_from_currency_to_currency_rate_date` (from_currency, to_currency, rate_date)
- CHECK `ck_exchange_rates_pair_differs`: `from_currency <> to_currency`
- CHECK `ck_exchange_rates_rate_format`: `rate GLOB '[0-9]*' AND rate NOT GLOB '*[^0-9.]*' AND rate NOT GLOB '*.*.*' AND rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(rate AS REAL) > 0`
- CHECK `ck_exchange_rates_rate_type_values`: `rate_type IN ('daily', 'closing')`
- CHECK `ck_exchange_rates_source_values`: `source IN ('synthetic_bar', 'synthetic_demo', 'manual')` (added by 0005)
- INDEX `ix_exchange_rates_rate_date` (rate_date)
- Triggers: `trg_exchange_rates_no_delete`, `trg_exchange_rates_no_update` (see the Day 5 trigger list below)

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
| bank_account_code | VARCHAR(4) | NO | '1010' |  | GL code of the bank account's GL account. The Day 3 CHECK that limited it to 1010 was dropped by 0005; triggers `trg_payment_batches_bank_account_insert` and `_update` require it to equal the GL code of `bank_account_id`. Kept so Day 3 reads still work; for the bar it is 1010. |
| bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id; indexed | Added by 0005 (placed right after `bank_account_code`). The company bank account the batch pays from; must belong to the batch's company (trigger). Backfilled by the upgrade with the company's bank account on GL 1010 for existing batches. Frozen once released (trigger `trg_payment_batches_released_frozen`). |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Currency of the batch's bank account (the entity's functional currency or the document currency, engine `bank_currency_mismatch`); payments inside may be in other currencies. |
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
- FK `fk_payment_batches_bank_account_id_bank_accounts`: bank_account_id references `bank_accounts (id)`
- UNIQUE `uq_payment_batches_batch_number` (batch_number)
- CHECK `ck_payment_batches_status_values`: `status IN ('draft', 'pending_approval', 'approved', 'released', 'rejected', 'cancelled')`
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
- INDEX `ix_payment_batches_bank_account_id` (bank_account_id) (added by 0005)
- Triggers: `trg_payment_batches_bank_account_insert`, `trg_payment_batches_bank_account_update` (Day 5), `trg_payment_batches_count_matches_payments`, `trg_payment_batches_draft_only_delete`, `trg_payment_batches_insert_draft_only`, `trg_payment_batches_released_frozen`, `trg_payment_batches_total_matches_lines` (see the Day 3 and Day 5 trigger lists below)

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

Customer invoices with retention. Approval by a second user posts Dr 1100 (amount due), Dr 1110 (retention), Cr 4000. Amount due = gross less retention, where retention = HALF_UP(gross x rate / 100). Approved invoices are frozen. Day 6 adds `invoice_kind`: a `retention_release` invoice (created and posted only by the retention-release workflow, Dr 1100 / Cr 1110) has no retention, a project and one line on 1110, and is not billing.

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
| invoice_kind | VARCHAR(20) | NO | 'standard' | CHECK ck_customer_invoices_invoice_kind_values | `standard` (default) or `retention_release` (CHECK). Never changes (trigger). A `retention_release` invoice is created only by the retention workflow, has no retention and a project, and one line on account 1110 (triggers); the generic AR draft API refuses it. It is not billing. |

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
- CHECK `ck_customer_invoices_invoice_kind_values`: `invoice_kind IN ('standard', 'retention_release')`
- Triggers: `trg_customer_invoices_approved_frozen`, `trg_customer_invoices_draft_only_delete`, `trg_customer_invoices_insert_draft_only`, `trg_customer_invoices_kind_fixed`, `trg_customer_invoices_party_insert`, `trg_customer_invoices_party_update`, `trg_customer_invoices_release_shape`, `trg_customer_invoices_total_matches_lines` (see the Day 3 trigger list below and the Day 6 trigger list)

---

## customer_invoice_lines

Lines of a customer invoice, each credited to 4000 contract revenue with a project (a Day 6 `retention_release` invoice has one line, on 1110, with its project). Editable only while the invoice is a draft.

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
- Triggers: `trg_customer_invoice_lines_draft_only_delete`, `trg_customer_invoice_lines_draft_only_insert`, `trg_customer_invoice_lines_draft_only_update`, `trg_customer_invoice_lines_release_insert`, `trg_customer_invoice_lines_release_update` (see the Day 3 trigger list below and the Day 6 trigger list)

---

## customer_receipts

Customer receipts, recorded by one user and approved by another. Approval posts Dr the receipt's bank account (its GL account, in the bank account's currency), Cr 1100 per allocated invoice, and 7100 for realised FX. Since Day 5 the receipt chooses a bank account (`bank_account_id`) and may part-settle a foreign-currency invoice. The whole amount must still be allocated to invoices: unallocated cash is not supported.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company (legal entity) that owns the record. Every Day 3 document and party belongs to exactly one company. |
| receipt_number | VARCHAR(30) | NO | NULL | UNIQUE | RCT-{CC}-{NNNN}, unique. |
| customer_id | INTEGER | NO | NULL | FK to customers.id; indexed | Paying customer; must belong to the same company (trigger). |
| receipt_date | DATE | NO | NULL | indexed | Date cash was received; the GL date of the journal and the date of the settlement rate. |
| bank_account_code | VARCHAR(4) | NO | '1010' |  | GL code of the bank account's GL account. The Day 3 CHECK that limited it to 1010 was dropped by 0005; triggers `trg_customer_receipts_bank_account_insert` and `_update` require it to equal the GL code of `bank_account_id`. |
| bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id; indexed | Added by 0005 (placed right after `bank_account_code`). The company bank account the cash is received into; must belong to the receipt's company (trigger); its currency is the functional currency or the receipt currency (engine `bank_currency_mismatch`). Backfilled by the upgrade with the company's bank account on GL 1010. Frozen once approved (trigger `trg_customer_receipts_approved_frozen`). |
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
- FK `fk_customer_receipts_bank_account_id_bank_accounts`: bank_account_id references `bank_accounts (id)`
- UNIQUE `uq_customer_receipts_receipt_number` (receipt_number)
- UNIQUE `uq_customer_receipts_journal_id` (journal_id)
- CHECK `ck_customer_receipts_status_values`: `status IN ('draft', 'pending_approval', 'approved', 'rejected')`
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
- INDEX `ix_customer_receipts_bank_account_id` (bank_account_id) (added by 0005)
- Triggers: `trg_customer_receipts_approved_frozen`, `trg_customer_receipts_bank_account_insert`, `trg_customer_receipts_bank_account_update`, `trg_customer_receipts_draft_only_delete`, `trg_customer_receipts_insert_draft_only`, `trg_customer_receipts_party_insert`, `trg_customer_receipts_party_update`, `trg_customer_receipts_total_matches_lines` (see the Day 3 and Day 5 trigger lists below)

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

## bank_accounts

The company's bank accounts (Day 4). Each is linked to one asset account of the chart (`gl_account_id`, unique per company), is held in one currency, and is the unit that is reconciled. Names, bank names and masked numbers are synthetic (`SYN-****NNNN`). Foreign-currency accounts exist (EUR, USD, AED). Since Day 5 AP payment batches and AR receipts choose one of the company's bank accounts (`payment_batches.bank_account_id`, `customer_receipts.bank_account_id`), fee and suspense adjustments on a foreign-currency account post in the account's currency at the rate of the GL date, and the FX and treasury tables (`fx_transactions`, `intercompany_transactions`, `fx_revaluation_lines`) refer to bank accounts.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; UNIQUE with gl_account_id; indexed | Company (legal entity) that owns the bank account. |
| code | VARCHAR(12) | NO | NULL | UNIQUE; CHECK ck_bank_accounts_code_format, ck_bank_accounts_code_matches_currency | `BA-{UK|EU|ME}-{CCY}-{NN}`, unique. The prefix is the company's and the currency is the account's (CHECKs `code_format` and `code_matches_currency`; the engine also checks the prefix against the company). Fixed once created. |
| name | VARCHAR(100) | NO | NULL | CHECK ck_bank_accounts_name_not_blank | Account name, for example Operating account. Not blank. |
| bank_name | VARCHAR(100) | NO | NULL | CHECK ck_bank_accounts_bank_name_not_blank | Synthetic bank name, for example `Synthetic Bank plc (demo)`. Not blank. |
| masked_account_number | VARCHAR(20) | NO | NULL | CHECK ck_bank_accounts_masked_number_not_blank | Synthetic masked number written `SYN-****NNNN`, up to 20 characters (the engine refuses any other form with 422 `invalid_masked_number`; the CHECK only requires it not to be blank). No real account number is held. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code; CHECK ck_bank_accounts_code_matches_currency | Currency of the account. The account is reconciled in this currency. Cannot be changed (engine). |
| purpose | VARCHAR(20) | NO | NULL | CHECK ck_bank_accounts_purpose_values | operating, payroll, deposit or foreign_currency. |
| gl_account_id | INTEGER | NO | NULL | FK to chart_of_accounts.id; UNIQUE with company_id | Linked asset account of the chart (engine: active, type asset). UNIQUE with company_id, so a GL account belongs to one bank account per company. Cannot change once the account has a statement. |
| is_active | BOOLEAN | NO | 1 |  | Active flag. An inactive account cannot take a statement or start a reconciliation. |
| opened_on | DATE | YES | NULL |  | Date the account was opened, optional. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. |

Constraints and indexes:

- PK `pk_bank_accounts` (id)
- FK `fk_bank_accounts_company_id_companies`: company_id references `companies (id)`
- FK `fk_bank_accounts_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_bank_accounts_gl_account_id_chart_of_accounts`: gl_account_id references `chart_of_accounts (id)`
- UNIQUE `uq_bank_accounts_company_id_gl_account_id` (company_id, gl_account_id)
- UNIQUE `uq_bank_accounts_code` (code)
- CHECK `ck_bank_accounts_code_format`: `code GLOB 'BA-[A-Z][A-Z]-[A-Z][A-Z][A-Z]-[0-9][0-9]' AND substr(code, 4, 2) IN ('UK', 'EU', 'ME')`
- CHECK `ck_bank_accounts_code_matches_currency`: `substr(code, 7, 3) = currency_code`
- CHECK `ck_bank_accounts_purpose_values`: `purpose IN ('operating', 'payroll', 'deposit', 'foreign_currency')`
- CHECK `ck_bank_accounts_name_not_blank`: `length(trim(name)) > 0`
- CHECK `ck_bank_accounts_bank_name_not_blank`: `length(trim(bank_name)) > 0`
- CHECK `ck_bank_accounts_masked_number_not_blank`: `length(trim(masked_account_number)) > 0`
- INDEX `ix_bank_accounts_company_id` (company_id)

---

## reconciliation_rules

The matching parameters of one bank account (exactly one row per account, created with it): the date tolerance in days, the fee keywords, the fee expense account and the suspense account. Seeded with the scenario D values (3 days, `FEE,CHARGE`, 6500, 2900). The order of the rules R0 to R5 is fixed in code; only these parameters are data. There is no endpoint that edits a rules row on Day 4: the API creates the defaults with the account and displays them.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id; UNIQUE | The bank account these rules belong to. UNIQUE: one row per account. |
| date_tolerance_days | INTEGER | NO | '3' | CHECK ck_reconciliation_rules_date_tolerance_range | Calendar days between a statement row and a ledger line that still allow R1 and R2 to pair them, 0 to 31. Default 3 (scenario D). |
| fee_keywords | TEXT | NO | 'FEE,CHARGE' | CHECK ck_reconciliation_rules_fee_keywords_not_blank | Comma-separated keywords, upper case, no blanks or duplicates (engine). A remaining statement row whose normalised reference contains one is a `bank_fee` (R3). Default `FEE,CHARGE`. |
| fee_account_id | INTEGER | NO | NULL | FK to chart_of_accounts.id | Expense account debited by a bank charges adjustment (6500 Bank charges, seeded). Engine: active, not a bank GL account. |
| suspense_account_id | INTEGER | NO | NULL | FK to chart_of_accounts.id | Account that holds unidentified items (2900 Suspense, seeded). Engine: active, not a bank GL account. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. |

Constraints and indexes:

- PK `pk_reconciliation_rules` (id)
- FK `fk_reconciliation_rules_bank_account_id_bank_accounts`: bank_account_id references `bank_accounts (id)`
- FK `fk_reconciliation_rules_fee_account_id_chart_of_accounts`: fee_account_id references `chart_of_accounts (id)`
- FK `fk_reconciliation_rules_suspense_account_id_chart_of_accounts`: suspense_account_id references `chart_of_accounts (id)`
- UNIQUE `uq_reconciliation_rules_bank_account_id` (bank_account_id)
- CHECK `ck_reconciliation_rules_date_tolerance_range`: `date_tolerance_days BETWEEN 0 AND 31`
- CHECK `ck_reconciliation_rules_fee_keywords_not_blank`: `length(trim(fee_keywords)) > 0`

---

## statement_import_mappings

Saved CSV column mappings per bank account: header or no header, delimiter, date format, the columns holding the bank transaction ID, date and reference, and either one signed amount column or a debit and a credit column. Columns are header names or, with no header row, 1-based column indexes held as text. One standard mapping is seeded per account.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id; UNIQUE with name | Bank account the mapping is for. A statement can only be imported with a mapping of its own account. |
| name | VARCHAR(100) | NO | NULL | UNIQUE with bank_account_id; CHECK ck_statement_import_mappings_name_not_blank | Mapping name, unique within the bank account. Seeded: `Standard CSV (Transaction ID, Date, Reference, Amount)`. |
| has_header | BOOLEAN | NO | 1 |  | 1 if the first line of the file is a header row; columns are then header names (matched ignoring case) or 1-based indexes. |
| delimiter | VARCHAR(1) | NO | ',' | CHECK ck_statement_import_mappings_delimiter_values | Field delimiter: comma, semicolon or tab. |
| date_format | VARCHAR(12) | NO | NULL | CHECK ck_statement_import_mappings_date_format_values | `YYYY-MM-DD` or `DD/MM/YYYY`. |
| col_bank_txn_id | VARCHAR(100) | NO | NULL |  | Column holding the bank transaction ID (header name or 1-based index as text). |
| col_date | VARCHAR(100) | NO | NULL |  | Column holding the transaction date. |
| col_reference | VARCHAR(100) | NO | NULL |  | Column holding the statement reference. |
| col_amount | VARCHAR(100) | YES | NULL | CHECK ck_statement_import_mappings_amount_xor_debit_credit | Column holding one signed amount (positive money in, negative money out). NULL when debit and credit columns are used (CHECK `amount_xor_debit_credit`). |
| col_debit | VARCHAR(100) | YES | NULL | CHECK ck_statement_import_mappings_amount_xor_debit_credit | Column holding the debit amount (positive, money out). Set together with `col_credit`, never with `col_amount`. |
| col_credit | VARCHAR(100) | YES | NULL | CHECK ck_statement_import_mappings_amount_xor_debit_credit | Column holding the credit amount (positive, money in). Set together with `col_debit`. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. |
| updated_at | DATETIME | NO | NULL |  | Last update time, UTC. |

Constraints and indexes:

- PK `pk_statement_import_mappings` (id)
- FK `fk_statement_import_mappings_bank_account_id_bank_accounts`: bank_account_id references `bank_accounts (id)`
- UNIQUE `uq_statement_import_mappings_bank_account_id_name` (bank_account_id, name)
- CHECK `ck_statement_import_mappings_delimiter_values`: `delimiter IN (',', ';', char(9))`
- CHECK `ck_statement_import_mappings_date_format_values`: `date_format IN ('YYYY-MM-DD', 'DD/MM/YYYY')`
- CHECK `ck_statement_import_mappings_amount_xor_debit_credit`: `(col_amount IS NOT NULL AND col_debit IS NULL AND col_credit IS NULL) OR (col_amount IS NULL AND col_debit IS NOT NULL AND col_credit IS NOT NULL)`
- CHECK `ck_statement_import_mappings_name_not_blank`: `length(trim(name)) > 0`

---

## bank_statements

One imported bank statement per file: period, the stated opening and closing balances, the number of rows imported and of duplicates excluded, the SHA-256 of the file text and who imported it. The same file cannot be imported twice for an account (UNIQUE on account and hash). Import refuses a file whose non-duplicate rows do not take the opening balance to the closing balance, and a period that overlaps an earlier statement of the account (engine). Statement rows are in `bank_transactions`.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company that owns the statement (the bank account's company). |
| bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id; UNIQUE with file_sha256 | Bank account the statement is for. |
| mapping_id | INTEGER | YES | NULL | FK to statement_import_mappings.id | CSV mapping used for the import. NULL is allowed by the schema; the API always sets it. |
| statement_reference | VARCHAR(50) | NO | NULL |  | Statement reference as typed at import, 1 to 50 characters. |
| period_start | DATE | NO | NULL | CHECK ck_bank_statements_period_ordered | First day of the statement period. |
| period_end | DATE | NO | NULL | CHECK ck_bank_statements_period_ordered | Last day of the statement period; not before `period_start`. Rows dated outside the period are import errors (engine). |
| opening_balance_minor | INTEGER | NO | NULL |  | Stated opening balance, signed integer minor units of the account currency (parsed with `Decimal` from text, at most 2 dp). |
| closing_balance_minor | INTEGER | NO | NULL |  | Stated closing balance, signed integer minor units. Import is refused unless opening plus the non-duplicate rows equals it. |
| file_name | VARCHAR(255) | NO | NULL |  | Name of the uploaded file, up to 255 characters (display only). |
| file_sha256 | VARCHAR(64) | NO | NULL | UNIQUE with bank_account_id; CHECK ck_bank_statements_file_sha256_length | SHA-256 (64 hex characters) of the file text. UNIQUE with the bank account: the same file is refused a second time (409 `statement_already_imported`). |
| rows_imported | INTEGER | NO | NULL | CHECK ck_bank_statements_counts_non_negative, ck_bank_statements_duplicates_within_rows | Number of data rows stored, duplicates included. |
| duplicates_excluded | INTEGER | NO | NULL | CHECK ck_bank_statements_counts_non_negative, ck_bank_statements_duplicates_within_rows | Number of those rows stored as R0 duplicates; not more than `rows_imported`. |
| imported_by_user_id | INTEGER | NO | NULL | FK to users.id | User who imported the statement. |
| imported_at | DATETIME | NO | NULL |  | Time of import, UTC. |

Constraints and indexes:

- PK `pk_bank_statements` (id)
- FK `fk_bank_statements_company_id_companies`: company_id references `companies (id)`
- FK `fk_bank_statements_bank_account_id_bank_accounts`: bank_account_id references `bank_accounts (id)`
- FK `fk_bank_statements_mapping_id_statement_import_mappings`: mapping_id references `statement_import_mappings (id)`
- FK `fk_bank_statements_imported_by_user_id_users`: imported_by_user_id references `users (id)`
- UNIQUE `uq_bank_statements_bank_account_id_file_sha256` (bank_account_id, file_sha256)
- CHECK `ck_bank_statements_period_ordered`: `period_end >= period_start`
- CHECK `ck_bank_statements_counts_non_negative`: `rows_imported >= 0 AND duplicates_excluded >= 0`
- CHECK `ck_bank_statements_duplicates_within_rows`: `duplicates_excluded <= rows_imported`
- CHECK `ck_bank_statements_file_sha256_length`: `length(file_sha256) = 64`
- INDEX `ix_bank_statements_company_id` (company_id)

---

## bank_transactions

The rows of an imported statement. `amount_minor` is signed: positive is money in, negative is money out. A row repeating an earlier bank transaction ID (R0) is stored with status `duplicate` and `duplicate_of_id`, and takes part in nothing else. Every column except `status` is immutable (trigger) and a row cannot be deleted; `status` moves between `unmatched` and `matched` as matches are made and undone.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id | Company that owns the row. |
| bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id; indexed with txn_date; partial unique index | Bank account of the statement. |
| statement_id | INTEGER | NO | NULL | FK to bank_statements.id; UNIQUE with row_number; indexed | Statement the row came from. |
| row_number | INTEGER | NO | NULL | UNIQUE with statement_id; CHECK ck_bank_transactions_row_number_positive | Position of the data row in the file, counting data rows only (header and blank lines excluded), from 1. UNIQUE with the statement. |
| bank_txn_id | VARCHAR(30) | NO | NULL | CHECK ck_bank_transactions_bank_txn_id_length; partial unique index | Bank transaction ID, 1 to 30 characters. Unique among the non-duplicate rows of a bank account (partial unique index); a repeat is stored as a duplicate. |
| txn_date | DATE | NO | NULL | indexed with bank_account_id | Transaction date from the statement. |
| reference | VARCHAR(200) | NO | NULL | CHECK ck_bank_transactions_reference_length | Statement reference with whitespace normalised, up to 200 characters. |
| amount_minor | INTEGER | NO | NULL | CHECK ck_bank_transactions_amount_non_zero | Signed integer minor units of the account currency: positive money in, negative money out; never 0. The ledger side of a match uses the same signs (debit positive). |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Currency of the row (the bank account's currency). |
| status | VARCHAR(10) | NO | 'unmatched' | CHECK ck_bank_transactions_status_values, ck_bank_transactions_duplicate_has_original | unmatched, matched or duplicate. The only column that can change after insert (trigger). |
| duplicate_of_id | INTEGER | YES | NULL | FK to bank_transactions.id; CHECK ck_bank_transactions_duplicate_has_original | For a duplicate, the earlier non-duplicate row it repeats (possibly in an earlier statement); NULL otherwise (CHECK `duplicate_has_original`: set exactly when the status is duplicate). |

Constraints and indexes:

- PK `pk_bank_transactions` (id)
- FK `fk_bank_transactions_company_id_companies`: company_id references `companies (id)`
- FK `fk_bank_transactions_bank_account_id_bank_accounts`: bank_account_id references `bank_accounts (id)`
- FK `fk_bank_transactions_statement_id_bank_statements`: statement_id references `bank_statements (id)`
- FK `fk_bank_transactions_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_bank_transactions_duplicate_of_id_bank_transactions`: duplicate_of_id references `bank_transactions (id)`
- UNIQUE `uq_bank_transactions_statement_id_row_number` (statement_id, row_number)
- CHECK `ck_bank_transactions_amount_non_zero`: `amount_minor <> 0`
- CHECK `ck_bank_transactions_status_values`: `status IN ('unmatched', 'matched', 'duplicate')`
- CHECK `ck_bank_transactions_duplicate_has_original`: `(status = 'duplicate') = (duplicate_of_id IS NOT NULL)`
- CHECK `ck_bank_transactions_row_number_positive`: `row_number >= 1`
- CHECK `ck_bank_transactions_bank_txn_id_length`: `length(bank_txn_id) BETWEEN 1 AND 30`
- CHECK `ck_bank_transactions_reference_length`: `length(reference) <= 200`
- INDEX `ix_bank_transactions_bank_account_id_txn_date` (bank_account_id, txn_date)
- INDEX `ix_bank_transactions_statement_id` (statement_id)
- UNIQUE partial INDEX `uq_bank_transactions_bank_account_id_bank_txn_id_live` (bank_account_id, bank_txn_id) WHERE `status <> 'duplicate'`
- Triggers: `trg_bank_transactions_immutable`, `trg_bank_transactions_no_delete` (see the Day 4 trigger list below)

---

## reconciliation_sessions

One reconciliation per imported statement (`statement_id` is UNIQUE), numbered `REC-{UK|EU|ME}-{YYYY}-{NNNN}`. Status `in_progress`, then `pending_signoff` after submission, then `closed` at sign-off; a rejected sign-off returns it to `in_progress` with a reason. While the session is open nothing about the ledger is stored: every figure is computed from the ledger on request. At sign-off the 19 figures are copied into the snapshot columns (NULL until then) in the same update that sets `closed`; from that moment the session, its matches, exceptions and adjustments are frozen by triggers. The preparer, the submitter and the signer must be different where the CHECKs say.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed with status | Company that owns the session. |
| bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id; indexed | Bank account being reconciled. |
| statement_id | INTEGER | NO | NULL | FK to bank_statements.id; UNIQUE | The statement reconciled. UNIQUE: one session per statement. |
| session_number | VARCHAR(30) | NO | NULL | UNIQUE | `REC-{UK|EU|ME}-{YYYY}-{NNNN}` (year of the statement period end; next number is 1 plus the highest used in that series), unique. |
| period_start | DATE | NO | NULL | CHECK ck_reconciliation_sessions_period_ordered | Copied from the statement. |
| period_end | DATE | NO | NULL | CHECK ck_reconciliation_sessions_period_ordered | Copied from the statement; the ledger cut-off of the figures and the GL date of adjustment journals. |
| status | VARCHAR(20) | NO | 'in_progress' | CHECK ck_reconciliation_sessions_status_values, ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed, ck_reconciliation_sessions_pending_has_submitter; indexed with company_id | in_progress, pending_signoff or closed. A closed session needs a signer, a sign-off time and the whole snapshot; the snapshot must be NULL in any other status; pending_signoff needs a submitter and a time (CHECKs). |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_reconciliation_sessions_signoff_not_preparer | User who started the reconciliation. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. |
| submitted_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_reconciliation_sessions_signoff_not_submitter, ck_reconciliation_sessions_pending_has_submitter | User who submitted it for sign-off; NULL again after a rejected sign-off. Required while pending_signoff. |
| submitted_at | DATETIME | YES | NULL | CHECK ck_reconciliation_sessions_pending_has_submitter | Time of submission, UTC. |
| signed_off_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_reconciliation_sessions_signoff_not_preparer, ck_reconciliation_sessions_signoff_not_submitter, ck_reconciliation_sessions_closed_has_signoff_and_snapshot | User who signed off. CHECKs: not the preparer and not the submitter. |
| signed_off_at | DATETIME | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot | Time of sign-off, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL |  | Reason given when a sign-off was rejected (5 to 500 characters, engine); cleared on the next submission. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id | User who rejected the sign-off. |
| rejected_at | DATETIME | YES | NULL |  | Time the sign-off was rejected, UTC. |
| statement_closing_minor | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the statement closing balance. |
| ledger_before_adjustments_minor | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the ledger balance before this session's adjustments: the signed sum (debit positive) of transaction amounts of entries on the bank GL account, GL date up to the period end, without the session's adjustment journals. |
| adjustments_minor | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the effect of the session's posted adjustment journals on the bank GL account (signed). |
| adjusted_ledger_minor | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the ledger balance before adjustments plus adjustments. |
| unadjusted_difference_minor | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the statement closing balance less the ledger balance before adjustments. |
| unpresented_payments_minor | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the total of the open unpresented payments (R5), shown positive. |
| deposits_in_transit_minor | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the total of the open deposits in transit (R5), shown positive. |
| reconciled_bank_minor | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the statement closing balance less unpresented payments plus deposits in transit. |
| unreconciled_difference_minor | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the reconciled bank balance less the adjusted ledger balance. Sign-off needs it to be 0 (engine). |
| statement_rows_imported | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the number of statement rows, duplicates included. |
| duplicate_rows_excluded | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the number of duplicate rows excluded. |
| auto_matched_pairs | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the number of active R1 matches. |
| reference_mismatch_count | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the number of R2 proposals raised, whatever their later resolution. |
| bank_fee_rows | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the number of R3 bank fee rows. |
| bank_fees_minor | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the sum of the absolute amounts of the bank fee rows. |
| unmatched_bank_rows | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the number of R4 unmatched bank rows. |
| unmatched_bank_minor | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the signed sum of the unmatched bank rows. |
| unpresented_payment_count | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the number of unpresented payments. |
| deposit_in_transit_count | INTEGER | YES | NULL | CHECK ck_reconciliation_sessions_closed_has_signoff_and_snapshot, ck_reconciliation_sessions_snapshot_only_when_closed | Snapshot of the number of deposits in transit. |

Constraints and indexes:

- PK `pk_reconciliation_sessions` (id)
- FK `fk_reconciliation_sessions_company_id_companies`: company_id references `companies (id)`
- FK `fk_reconciliation_sessions_bank_account_id_bank_accounts`: bank_account_id references `bank_accounts (id)`
- FK `fk_reconciliation_sessions_statement_id_bank_statements`: statement_id references `bank_statements (id)`
- FK `fk_reconciliation_sessions_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_reconciliation_sessions_submitted_by_user_id_users`: submitted_by_user_id references `users (id)`
- FK `fk_reconciliation_sessions_signed_off_by_user_id_users`: signed_off_by_user_id references `users (id)`
- FK `fk_reconciliation_sessions_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- UNIQUE `uq_reconciliation_sessions_statement_id` (statement_id)
- UNIQUE `uq_reconciliation_sessions_session_number` (session_number)
- CHECK `ck_reconciliation_sessions_status_values`: `status IN ('in_progress', 'pending_signoff', 'closed')`
- CHECK `ck_reconciliation_sessions_period_ordered`: `period_end >= period_start`
- CHECK `ck_reconciliation_sessions_signoff_not_preparer`: `signed_off_by_user_id <> prepared_by_user_id`
- CHECK `ck_reconciliation_sessions_signoff_not_submitter`: `signed_off_by_user_id <> submitted_by_user_id`
- CHECK `ck_reconciliation_sessions_closed_has_signoff_and_snapshot`: `status <> 'closed' OR (signed_off_by_user_id IS NOT NULL AND signed_off_at IS NOT NULL AND statement_closing_minor IS NOT NULL AND ledger_before_adjustments_minor IS NOT NULL AND adjustments_minor IS NOT NULL AND adjusted_ledger_minor IS NOT NULL AND unadjusted_difference_minor IS NOT NULL AND unpresented_payments_minor IS NOT NULL AND deposits_in_transit_minor IS NOT NULL AND reconciled_bank_minor IS NOT NULL AND unreconciled_difference_minor IS NOT NULL AND statement_rows_imported IS NOT NULL AND duplicate_rows_excluded IS NOT NULL AND auto_matched_pairs IS NOT NULL AND reference_mismatch_count IS NOT NULL AND bank_fee_rows IS NOT NULL AND bank_fees_minor IS NOT NULL AND unmatched_bank_rows IS NOT NULL AND unmatched_bank_minor IS NOT NULL AND unpresented_payment_count IS NOT NULL AND deposit_in_transit_count IS NOT NULL)`
- CHECK `ck_reconciliation_sessions_snapshot_only_when_closed`: `status = 'closed' OR (statement_closing_minor IS NULL AND ledger_before_adjustments_minor IS NULL AND adjustments_minor IS NULL AND adjusted_ledger_minor IS NULL AND unadjusted_difference_minor IS NULL AND unpresented_payments_minor IS NULL AND deposits_in_transit_minor IS NULL AND reconciled_bank_minor IS NULL AND unreconciled_difference_minor IS NULL AND statement_rows_imported IS NULL AND duplicate_rows_excluded IS NULL AND auto_matched_pairs IS NULL AND reference_mismatch_count IS NULL AND bank_fee_rows IS NULL AND bank_fees_minor IS NULL AND unmatched_bank_rows IS NULL AND unmatched_bank_minor IS NULL AND unpresented_payment_count IS NULL AND deposit_in_transit_count IS NULL)`
- CHECK `ck_reconciliation_sessions_pending_has_submitter`: `status <> 'pending_signoff' OR (submitted_by_user_id IS NOT NULL AND submitted_at IS NOT NULL)`
- INDEX `ix_reconciliation_sessions_bank_account_id` (bank_account_id)
- INDEX `ix_reconciliation_sessions_company_id_status` (company_id, status)
- Triggers: `trg_rec_sessions_closed_no_delete`, `trg_rec_sessions_closed_no_update` (see the Day 4 trigger list below)

---

## reconciliation_matches

A match between statement rows and ledger lines: type `auto` (rule R1), `manual` (rule `manual` or `R2_confirmed`, a reason of 5 to 500 characters is required) or `adjustment` (the ledger line of an approved adjustment journal matched to its statement row). A match is never deleted: undoing it sets status `reversed` with who, when and why, and its items become inactive. The rows and lines it joins are in `reconciliation_match_items`.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| session_id | INTEGER | NO | NULL | FK to reconciliation_sessions.id; indexed | Reconciliation session the match belongs to. |
| match_type | VARCHAR(12) | NO | NULL | CHECK ck_reconciliation_matches_match_type_values, ck_reconciliation_matches_type_matches_rule | auto, manual or adjustment (CHECK `type_matches_rule` ties type to rule). |
| rule | VARCHAR(14) | NO | NULL | CHECK ck_reconciliation_matches_rule_values, ck_reconciliation_matches_type_matches_rule, ck_reconciliation_matches_manual_has_reason | R1 (auto), manual or R2_confirmed (manual match), adjustment. |
| reason | VARCHAR(500) | YES | NULL | CHECK ck_reconciliation_matches_manual_has_reason | Reason typed by the reconciler, 5 to 500 characters once trimmed; required for rules manual and R2_confirmed (CHECK `manual_has_reason`), NULL for auto and adjustment matches. |
| status | VARCHAR(10) | NO | 'active' | CHECK ck_reconciliation_matches_status_values, ck_reconciliation_matches_reversed_has_who_when_why | active or reversed. A reversed match keeps its row and its inactive items. |
| created_by_user_id | INTEGER | NO | NULL | FK to users.id | User who made the match (for R1, the user who ran matching). |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. |
| reversed_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_reconciliation_matches_reversed_has_who_when_why | User who undid the match. |
| reversed_at | DATETIME | YES | NULL | CHECK ck_reconciliation_matches_reversed_has_who_when_why | Time the match was undone, UTC. |
| reversal_reason | VARCHAR(500) | YES | NULL | CHECK ck_reconciliation_matches_reversed_has_who_when_why | Reason for undoing it, 5 to 500 characters (engine). Who, when and why are required when reversed (CHECK). |

Constraints and indexes:

- PK `pk_reconciliation_matches` (id)
- FK `fk_reconciliation_matches_session_id_reconciliation_sessions`: session_id references `reconciliation_sessions (id)`
- FK `fk_reconciliation_matches_created_by_user_id_users`: created_by_user_id references `users (id)`
- FK `fk_reconciliation_matches_reversed_by_user_id_users`: reversed_by_user_id references `users (id)`
- CHECK `ck_reconciliation_matches_match_type_values`: `match_type IN ('auto', 'manual', 'adjustment')`
- CHECK `ck_reconciliation_matches_rule_values`: `rule IN ('R1', 'manual', 'R2_confirmed', 'adjustment')`
- CHECK `ck_reconciliation_matches_status_values`: `status IN ('active', 'reversed')`
- CHECK `ck_reconciliation_matches_type_matches_rule`: `(match_type = 'auto' AND rule = 'R1') OR (match_type = 'manual' AND rule IN ('manual', 'R2_confirmed')) OR (match_type = 'adjustment' AND rule = 'adjustment')`
- CHECK `ck_reconciliation_matches_manual_has_reason`: `rule NOT IN ('manual', 'R2_confirmed') OR (reason IS NOT NULL AND length(trim(reason)) BETWEEN 5 AND 500)`
- CHECK `ck_reconciliation_matches_reversed_has_who_when_why`: `status <> 'reversed' OR (reversed_by_user_id IS NOT NULL AND reversed_at IS NOT NULL AND reversal_reason IS NOT NULL)`
- INDEX `ix_reconciliation_matches_session_id` (session_id)
- Triggers: `trg_rec_matches_closed_delete`, `trg_rec_matches_closed_insert`, `trg_rec_matches_closed_update` (see the Day 4 trigger list below)

---

## reconciliation_match_items

The members of a match: each row names either one bank transaction or one ledger entry (CHECK: exactly one of the two). A match can have several of each side (a many-to-many manual match). Partial unique indexes allow a ledger entry, and a bank transaction, in at most one active item, so nothing is matched twice. Reversing a match sets `is_active` to 0.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| match_id | INTEGER | NO | NULL | FK to reconciliation_matches.id; indexed | Match the item belongs to. |
| bank_transaction_id | INTEGER | YES | NULL | FK to bank_transactions.id; CHECK ck_reconciliation_match_items_exactly_one_side; partial unique index | Statement row, or NULL when the item is a ledger line. At most one active item per row (partial unique index). |
| ledger_entry_id | INTEGER | YES | NULL | FK to ledger_entries.id; CHECK ck_reconciliation_match_items_exactly_one_side; partial unique index | Ledger entry (a line of a posted journal), or NULL when the item is a statement row. At most one active item per entry (partial unique index), so a ledger entry is in at most one active match. |
| is_active | BOOLEAN | NO | 1 |  | 1 while the match is active, 0 once it has been reversed. |

Constraints and indexes:

- PK `pk_reconciliation_match_items` (id)
- FK `fk_reconciliation_match_items_match_id_reconciliation_matches`: match_id references `reconciliation_matches (id)`
- FK `fk_reconciliation_match_items_bank_transaction_id_bank_transactions`: bank_transaction_id references `bank_transactions (id)`
- FK `fk_reconciliation_match_items_ledger_entry_id_ledger_entries`: ledger_entry_id references `ledger_entries (id)`
- CHECK `ck_reconciliation_match_items_exactly_one_side`: `(bank_transaction_id IS NULL) <> (ledger_entry_id IS NULL)`
- INDEX `ix_reconciliation_match_items_match_id` (match_id)
- UNIQUE partial INDEX `uq_reconciliation_match_items_bank_transaction_id_active` (bank_transaction_id) WHERE `is_active = 1`
- UNIQUE partial INDEX `uq_reconciliation_match_items_ledger_entry_id_active` (ledger_entry_id) WHERE `is_active = 1`
- Triggers: `trg_rec_match_items_closed_delete`, `trg_rec_match_items_closed_insert`, `trg_rec_match_items_closed_update` (see the Day 4 trigger list below)

---

## reconciliation_adjustments

A journal proposed by the reconciler from the open exceptions of a session: `bank_charges` (all open `bank_fee` exceptions) or `suspense` (all open `unmatched_bank` exceptions). The lines are not stored while it waits; they are rebuilt from the statement rows named by the exceptions, and the journal is posted through the ledger engine only when a second user approves (CHECK approver is not the preparer; a trigger refuses an approved or posted adjustment with no `journal_id`). Statuses `pending_approval`, `posted`, `rejected`.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| session_id | INTEGER | NO | NULL | FK to reconciliation_sessions.id; indexed | Reconciliation session the adjustment belongs to. |
| kind | VARCHAR(12) | NO | NULL | CHECK ck_reconciliation_adjustments_kind_values | bank_charges (Dr 6500 / Cr bank GL for money out) or suspense (Dr bank GL / Cr 2900 for money in). |
| gl_date | DATE | NO | NULL |  | GL date of the journal: the statement period end. |
| total_minor | INTEGER | NO | NULL | CHECK ck_reconciliation_adjustments_total_positive | Total of the absolute amounts of the rows adjusted, above 0. Rewritten at approval from the rows then current. |
| status | VARCHAR(20) | NO | 'pending_approval' | CHECK ck_reconciliation_adjustments_status_values, ck_reconciliation_adjustments_posted_has_approver, ck_reconciliation_adjustments_rejected_has_who_and_why | pending_approval, posted or rejected. Posted needs an approver (CHECK `posted_has_approver`); rejected needs who and why (CHECK). |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_reconciliation_adjustments_approver_not_preparer | User who proposed the adjustment (the reconciler). |
| prepared_at | DATETIME | NO | NULL |  | Time of proposal, UTC. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_reconciliation_adjustments_approver_not_preparer, ck_reconciliation_adjustments_posted_has_approver | Approver and poster of the journal. CHECK: not the preparer. |
| approved_at | DATETIME | YES | NULL | CHECK ck_reconciliation_adjustments_posted_has_approver | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_reconciliation_adjustments_rejected_has_who_and_why | User who rejected the adjustment. |
| rejected_at | DATETIME | YES | NULL |  | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_reconciliation_adjustments_rejected_has_who_and_why | Reason for the rejection, 5 to 500 characters (engine). |
| journal_id | INTEGER | YES | NULL | FK to journal_headers.id; UNIQUE | The posted journal (source bank_charges or bank_suspense). UNIQUE; NULL until approval. A trigger refuses an approved or posted adjustment without it. |

Constraints and indexes:

- PK `pk_reconciliation_adjustments` (id)
- FK `fk_reconciliation_adjustments_session_id_reconciliation_sessions`: session_id references `reconciliation_sessions (id)`
- FK `fk_reconciliation_adjustments_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_reconciliation_adjustments_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_reconciliation_adjustments_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- FK `fk_reconciliation_adjustments_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- UNIQUE `uq_reconciliation_adjustments_journal_id` (journal_id)
- CHECK `ck_reconciliation_adjustments_kind_values`: `kind IN ('bank_charges', 'suspense')`
- CHECK `ck_reconciliation_adjustments_status_values`: `status IN ('pending_approval', 'posted', 'rejected')`
- CHECK `ck_reconciliation_adjustments_total_positive`: `total_minor > 0`
- CHECK `ck_reconciliation_adjustments_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_reconciliation_adjustments_posted_has_approver`: `status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)`
- CHECK `ck_reconciliation_adjustments_rejected_has_who_and_why`: `status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejection_reason IS NOT NULL)`
- INDEX `ix_reconciliation_adjustments_session_id` (session_id)
- Triggers: `trg_rec_adjustments_closed_delete`, `trg_rec_adjustments_closed_insert`, `trg_rec_adjustments_closed_update`, `trg_rec_adjustments_posted_needs_journal_insert`, `trg_rec_adjustments_posted_needs_journal_update` (see the Day 4 trigger list below)

---

## reconciliation_exceptions

Every difference the matching finds, each traceable to its statement row and/or ledger line and the rule that raised it: `duplicate_import` (R0, status `excluded`), `reference_mismatch` (R2, a proposed pair), `bank_fee` (R3), `unmatched_bank` (R4), `unpresented_payment` and `deposit_in_transit` (R5, status `timing`, no journal), and `currency_mismatch`. Running matching again marks the open and timing ones `superseded` (kept) and creates the current ones; resolved and excluded ones are kept as they are.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| session_id | INTEGER | NO | NULL | FK to reconciliation_sessions.id; indexed with status | Reconciliation session the exception belongs to. |
| exception_type | VARCHAR(20) | NO | NULL | CHECK ck_reconciliation_exceptions_type_values, ck_reconciliation_exceptions_type_matches_rule | duplicate_import, reference_mismatch, bank_fee, unmatched_bank, unpresented_payment, deposit_in_transit or currency_mismatch. |
| rule | VARCHAR(10) | NO | NULL | CHECK ck_reconciliation_exceptions_rule_values, ck_reconciliation_exceptions_type_matches_rule | R0, R2, R3, R4, R5 or currency; CHECK `type_matches_rule` fixes which rule raises which type. |
| bank_transaction_id | INTEGER | YES | NULL | FK to bank_transactions.id; CHECK ck_reconciliation_exceptions_names_a_row_or_a_line; indexed | Statement row concerned, if any. At least one of row and ledger entry is set (CHECK `names_a_row_or_a_line`); a reference_mismatch names both. |
| ledger_entry_id | INTEGER | YES | NULL | FK to ledger_entries.id; CHECK ck_reconciliation_exceptions_names_a_row_or_a_line; indexed | Ledger entry concerned, if any. |
| amount_minor | INTEGER | NO | NULL |  | Signed amount (the row's, or the ledger line's transaction amount; debit positive). |
| status | VARCHAR(12) | NO | 'open' | CHECK ck_reconciliation_exceptions_status_values, ck_reconciliation_exceptions_resolved_has_who_and_when; indexed with session_id | open, resolved, excluded (a duplicate), timing (an R5 item, does not block sign-off) or superseded (replaced by a later run of matching). Resolved needs who and when (CHECK). |
| resolution | VARCHAR(500) | YES | NULL |  | How it was resolved, up to 500 characters (for example `Confirmed: <reason>`, `Rejected: <reason>`, or the adjustment journal number). |
| adjustment_id | INTEGER | YES | NULL | FK to reconciliation_adjustments.id | Adjustment that is to resolve (or has resolved) it; kept even if the exception is later superseded. |
| match_id | INTEGER | YES | NULL | FK to reconciliation_matches.id | Match that resolved it, if any (NULL for a rejected proposal). |
| created_by_user_id | INTEGER | NO | NULL | FK to users.id | User who ran the matching that raised it. |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. |
| resolved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_reconciliation_exceptions_resolved_has_who_and_when | User who resolved it (the approver of the adjustment, or the reconciler for a proposal). |
| resolved_at | DATETIME | YES | NULL | CHECK ck_reconciliation_exceptions_resolved_has_who_and_when | Time it was resolved, UTC. |
| note | VARCHAR(500) | YES | NULL |  | System note, for example which earlier transaction a duplicate repeats. |

Constraints and indexes:

- PK `pk_reconciliation_exceptions` (id)
- FK `fk_reconciliation_exceptions_session_id_reconciliation_sessions`: session_id references `reconciliation_sessions (id)`
- FK `fk_reconciliation_exceptions_bank_transaction_id_bank_transactions`: bank_transaction_id references `bank_transactions (id)`
- FK `fk_reconciliation_exceptions_ledger_entry_id_ledger_entries`: ledger_entry_id references `ledger_entries (id)`
- FK `fk_reconciliation_exceptions_adjustment_id_reconciliation_adjustments`: adjustment_id references `reconciliation_adjustments (id)`
- FK `fk_reconciliation_exceptions_match_id_reconciliation_matches`: match_id references `reconciliation_matches (id)`
- FK `fk_reconciliation_exceptions_created_by_user_id_users`: created_by_user_id references `users (id)`
- FK `fk_reconciliation_exceptions_resolved_by_user_id_users`: resolved_by_user_id references `users (id)`
- CHECK `ck_reconciliation_exceptions_type_values`: `exception_type IN ('duplicate_import', 'reference_mismatch', 'bank_fee', 'unmatched_bank', 'unpresented_payment', 'deposit_in_transit', 'currency_mismatch')`
- CHECK `ck_reconciliation_exceptions_rule_values`: `rule IN ('R0', 'R2', 'R3', 'R4', 'R5', 'currency')`
- CHECK `ck_reconciliation_exceptions_status_values`: `status IN ('open', 'resolved', 'excluded', 'timing', 'superseded')`
- CHECK `ck_reconciliation_exceptions_names_a_row_or_a_line`: `bank_transaction_id IS NOT NULL OR ledger_entry_id IS NOT NULL`
- CHECK `ck_reconciliation_exceptions_type_matches_rule`: `(exception_type = 'duplicate_import' AND rule = 'R0') OR (exception_type = 'reference_mismatch' AND rule = 'R2') OR (exception_type = 'bank_fee' AND rule = 'R3') OR (exception_type = 'unmatched_bank' AND rule = 'R4') OR (exception_type IN ('unpresented_payment', 'deposit_in_transit') AND rule = 'R5') OR (exception_type = 'currency_mismatch' AND rule = 'currency')`
- CHECK `ck_reconciliation_exceptions_resolved_has_who_and_when`: `status <> 'resolved' OR (resolved_by_user_id IS NOT NULL AND resolved_at IS NOT NULL)`
- INDEX `ix_reconciliation_exceptions_bank_transaction_id` (bank_transaction_id)
- INDEX `ix_reconciliation_exceptions_ledger_entry_id` (ledger_entry_id)
- INDEX `ix_reconciliation_exceptions_session_id_status` (session_id, status)
- Triggers: `trg_rec_exceptions_closed_delete`, `trg_rec_exceptions_closed_insert`, `trg_rec_exceptions_closed_update` (see the Day 4 trigger list below)

---

## suspense_items

The suspense register: one item per statement row posted to the suspense account by an approved `suspense` adjustment (`bank_transaction_id` is UNIQUE). `amount_minor` is signed like the bank row (positive: a receipt held in suspense). Clearing it to a named account is prepared by one user (`pending_clearance`) and approved by another (CHECK), which posts a `suspense_clearance` journal and sets `cleared`; rejecting the clearance returns the item to `open` and empties the clearing columns.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed with status | Company that owns the item. |
| bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id | Bank account the unidentified row arrived on. |
| bank_transaction_id | INTEGER | NO | NULL | FK to bank_transactions.id; UNIQUE | The statement row held in suspense. UNIQUE: a row opens at most one item. |
| session_id | INTEGER | NO | NULL | FK to reconciliation_sessions.id | Reconciliation session whose adjustment opened the item. |
| amount_minor | INTEGER | NO | NULL | CHECK ck_suspense_items_amount_non_zero | Signed amount of the bank row (positive: a receipt held in suspense); never 0. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Currency of the item (the bank account's). |
| opened_on | DATE | NO | NULL |  | GL date of the suspense journal; the item's age is counted from it. |
| journal_id | INTEGER | NO | NULL | FK to journal_headers.id | The posted `bank_suspense` journal that put the amount in suspense. |
| status | VARCHAR(20) | NO | 'open' | CHECK ck_suspense_items_status_values, ck_suspense_items_cleared_has_journal_and_approver, ck_suspense_items_clearance_has_target_and_preparer; indexed with company_id | open, pending_clearance or cleared. Cleared needs the clearing journal and an approver (CHECK); anything but open needs a target account and a preparer (CHECK). |
| clearing_account_id | INTEGER | YES | NULL | FK to chart_of_accounts.id; CHECK ck_suspense_items_clearance_has_target_and_preparer | Account the item is to be cleared to (any active account except the suspense account and bank GL accounts). NULL while open. |
| clearing_counterparty_type | VARCHAR(10) | YES | NULL |  | customer or supplier, when the target is an account with a control type (1100 or 2100). |
| clearing_counterparty_code | VARCHAR(30) | YES | NULL |  | Counterparty code for a control account target. |
| clearing_gl_date | DATE | YES | NULL |  | GL date chosen for the clearing journal (an open period, not before `opened_on`). |
| clearing_reason | VARCHAR(500) | YES | NULL | CHECK ck_suspense_items_clearing_reason_length | Reason for the clearance, 5 to 500 characters (CHECK). |
| clearance_prepared_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_suspense_items_clearance_approver_not_preparer, ck_suspense_items_clearance_has_target_and_preparer | User who prepared the clearance. |
| clearance_prepared_at | DATETIME | YES | NULL |  | Time the clearance was prepared, UTC. |
| clearance_approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_suspense_items_clearance_approver_not_preparer, ck_suspense_items_cleared_has_journal_and_approver | User who approved it and posted the journal. CHECK: not the preparer. |
| clearance_approved_at | DATETIME | YES | NULL |  | Time of approval, UTC. |
| clearing_journal_id | INTEGER | YES | NULL | FK to journal_headers.id; UNIQUE; CHECK ck_suspense_items_cleared_has_journal_and_approver | The posted `suspense_clearance` journal. UNIQUE; NULL until cleared. |

Constraints and indexes:

- PK `pk_suspense_items` (id)
- FK `fk_suspense_items_company_id_companies`: company_id references `companies (id)`
- FK `fk_suspense_items_bank_account_id_bank_accounts`: bank_account_id references `bank_accounts (id)`
- FK `fk_suspense_items_bank_transaction_id_bank_transactions`: bank_transaction_id references `bank_transactions (id)`
- FK `fk_suspense_items_session_id_reconciliation_sessions`: session_id references `reconciliation_sessions (id)`
- FK `fk_suspense_items_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_suspense_items_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- FK `fk_suspense_items_clearing_account_id_chart_of_accounts`: clearing_account_id references `chart_of_accounts (id)`
- FK `fk_suspense_items_clearance_prepared_by_user_id_users`: clearance_prepared_by_user_id references `users (id)`
- FK `fk_suspense_items_clearance_approved_by_user_id_users`: clearance_approved_by_user_id references `users (id)`
- FK `fk_suspense_items_clearing_journal_id_journal_headers`: clearing_journal_id references `journal_headers (id)`
- UNIQUE `uq_suspense_items_bank_transaction_id` (bank_transaction_id)
- UNIQUE `uq_suspense_items_clearing_journal_id` (clearing_journal_id)
- CHECK `ck_suspense_items_status_values`: `status IN ('open', 'pending_clearance', 'cleared')`
- CHECK `ck_suspense_items_amount_non_zero`: `amount_minor <> 0`
- CHECK `ck_suspense_items_clearance_approver_not_preparer`: `clearance_approved_by_user_id <> clearance_prepared_by_user_id`
- CHECK `ck_suspense_items_clearing_reason_length`: `clearing_reason IS NULL OR length(trim(clearing_reason)) BETWEEN 5 AND 500`
- CHECK `ck_suspense_items_cleared_has_journal_and_approver`: `status <> 'cleared' OR (clearing_journal_id IS NOT NULL AND clearance_approved_by_user_id IS NOT NULL)`
- CHECK `ck_suspense_items_clearance_has_target_and_preparer`: `status = 'open' OR (clearing_account_id IS NOT NULL AND clearance_prepared_by_user_id IS NOT NULL)`
- INDEX `ix_suspense_items_company_id_status` (company_id, status)

---

## balance_sheet_reconciliations

A balance sheet account's reconciliation for a period: the GL balance at the period end, the supporting balance from the account's source, and the difference (CHECK: GL less supporting). The source is a closed bank reconciliation for a bank GL account, the sub-ledgers for 1100, 1110 and 2100, the suspense register for 2900, or a manual figure with an explanation for any other account. Prepared by one user and reviewed by another (CHECK); review is refused unless the difference is zero (CHECK and engine). One live (prepared or reviewed) row per company, account and period (partial unique index). Stored source values are `bank_reconciliation`, `subledger`, `suspense` and `manual`; the API shows `sub_ledger` and `suspense_register` for the middle two.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; partial unique index | Company that owns the reconciliation. |
| account_id | INTEGER | NO | NULL | FK to chart_of_accounts.id; partial unique index | Balance sheet account (asset, liability or equity; engine). |
| period_id | INTEGER | NO | NULL | FK to financial_periods.id; partial unique index | Financial period; the balances are at its end date. |
| gl_balance_minor | INTEGER | NO | NULL | CHECK ck_balance_sheet_reconciliations_difference_equals_gl_less_support | Snapshot at preparation of the GL balance at the period end, signed, debit positive. For a bank GL account it is the balance of the bank account's currency (transaction amounts); otherwise functional currency. |
| support_source | VARCHAR(20) | NO | NULL | CHECK ck_balance_sheet_reconciliations_support_source_values | bank_reconciliation, subledger, suspense or manual (the API names the middle two `sub_ledger` and `suspense_register`). |
| supporting_balance_minor | INTEGER | NO | NULL | CHECK ck_balance_sheet_reconciliations_difference_equals_gl_less_support | Snapshot of the supporting balance (signed, debit positive): the adjusted ledger balance of the closed reconciliation, the open sub-ledger balance, the open suspense items, or the manual figure. |
| difference_minor | INTEGER | NO | NULL | CHECK ck_balance_sheet_reconciliations_difference_equals_gl_less_support, ck_balance_sheet_reconciliations_reviewed_has_reviewer_and_agrees | GL balance less supporting balance (CHECK `difference_equals_gl_less_support`). Must be 0 to be reviewed. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Currency of the balances (the bank account's for a bank GL account, else the company's functional currency). |
| explanation | VARCHAR(1000) | YES | NULL | CHECK ck_balance_sheet_reconciliations_explanation_length | Preparer's explanation, up to 1000 characters; required for a manual account (5 to 1000, engine). |
| status | VARCHAR(10) | NO | 'prepared' | CHECK ck_balance_sheet_reconciliations_status_values, ck_balance_sheet_reconciliations_reviewed_has_reviewer_and_agrees, ck_balance_sheet_reconciliations_rejected_has_who_and_why | prepared, reviewed or rejected. Reviewed needs a reviewer and a difference of 0 (CHECK); rejected needs who and why (CHECK). |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_balance_sheet_reconciliations_reviewer_not_preparer | User who prepared it. |
| prepared_at | DATETIME | NO | NULL |  | Time of preparation, UTC. |
| reviewed_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_balance_sheet_reconciliations_reviewer_not_preparer, ck_balance_sheet_reconciliations_reviewed_has_reviewer_and_agrees | Reviewer. CHECK: not the preparer. |
| reviewed_at | DATETIME | YES | NULL |  | Time of review, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_balance_sheet_reconciliations_rejected_has_who_and_why | User who rejected it. |
| rejected_at | DATETIME | YES | NULL |  | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_balance_sheet_reconciliations_rejected_has_who_and_why | Reason for the rejection, 5 to 500 characters (engine). |

Constraints and indexes:

- PK `pk_balance_sheet_reconciliations` (id)
- FK `fk_balance_sheet_reconciliations_company_id_companies`: company_id references `companies (id)`
- FK `fk_balance_sheet_reconciliations_account_id_chart_of_accounts`: account_id references `chart_of_accounts (id)`
- FK `fk_balance_sheet_reconciliations_period_id_financial_periods`: period_id references `financial_periods (id)`
- FK `fk_balance_sheet_reconciliations_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_balance_sheet_reconciliations_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_balance_sheet_reconciliations_reviewed_by_user_id_users`: reviewed_by_user_id references `users (id)`
- FK `fk_balance_sheet_reconciliations_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- CHECK `ck_balance_sheet_reconciliations_support_source_values`: `support_source IN ('bank_reconciliation', 'subledger', 'suspense', 'manual')`
- CHECK `ck_balance_sheet_reconciliations_status_values`: `status IN ('prepared', 'reviewed', 'rejected')`
- CHECK `ck_balance_sheet_reconciliations_difference_equals_gl_less_support`: `difference_minor = gl_balance_minor - supporting_balance_minor`
- CHECK `ck_balance_sheet_reconciliations_reviewer_not_preparer`: `reviewed_by_user_id <> prepared_by_user_id`
- CHECK `ck_balance_sheet_reconciliations_reviewed_has_reviewer_and_agrees`: `status <> 'reviewed' OR (reviewed_by_user_id IS NOT NULL AND difference_minor = 0)`
- CHECK `ck_balance_sheet_reconciliations_rejected_has_who_and_why`: `status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejection_reason IS NOT NULL)`
- CHECK `ck_balance_sheet_reconciliations_explanation_length`: `length(explanation) <= 1000`
- UNIQUE partial INDEX `uq_balance_sheet_reconciliations_company_id_account_id_period_id_live` (company_id, account_id, period_id) WHERE `status <> 'rejected'`

---

## fx_revaluations

One period-end revaluation of a company's foreign-currency monetary items (Day 5). Created by the engine as `proposed` together with its journal (source `fx_revaluation`, ledger status `pending_approval`); approved by a different user, which posts the journal and sets `posted`; or rejected with a reason. The number is `FXR-{UK|EU|ME}-{YYYY}-{MM}-{NN}` and the revaluation date is the period end date, which is also the GL date of the journal. One live (proposed or posted) revaluation per company and period (partial unique index); a posted or rejected revaluation is frozen (trigger) and no revaluation is ever deleted. The approver is never the preparer (CHECK). `total_gain_minor` and `total_loss_minor` are non-negative and `net_unrealised_minor` is their difference (CHECK). Amounts are functional-currency minor units. All exchange rates behind it are synthetic.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed; partial unique index | Company whose items were revalued. |
| period_id | INTEGER | NO | NULL | FK to financial_periods.id; partial unique index | Open financial period revalued; one live revaluation per company and period. |
| revaluation_number | VARCHAR(30) | NO | NULL | UNIQUE; CHECK ck_fx_revaluations_number_format | `FXR-{UK|EU|ME}-{YYYY}-{MM}-{NN}`, for example the first October 2026 revaluation of MCUK. The prefix is checked against the company by the engine. |
| revaluation_date | DATE | NO | NULL |  | The period end date; the date of the closing rates and the GL date of the journal (trigger `journal_matches`). |
| status | VARCHAR(10) | NO | 'proposed' | CHECK ck_fx_revaluations_status_values, ck_fx_revaluations_posted_has_approver, ck_fx_revaluations_approver_only_when_posted, ck_fx_revaluations_rejected_has_who_and_why; indexed | proposed, posted or rejected. Inserted only as proposed (trigger); posted needs an approver and a posted journal; rejected needs who, when and why. Shown to users as Proposed, Posted or Rejected. |
| journal_id | INTEGER | NO | NULL | FK to journal_headers.id; UNIQUE | The revaluation journal (source `fx_revaluation`). NOT NULL and UNIQUE: created in the same transaction as the revaluation; a posted revaluation needs this journal posted (trigger). |
| items_count | INTEGER | NO | NULL | CHECK ck_fx_revaluations_items_positive | Number of items with a non-zero adjustment (at least 1): the items that have journal lines. Items with a zero adjustment are also saved in `fx_revaluation_lines` but are not counted. |
| total_gain_minor | INTEGER | NO | NULL | CHECK ck_fx_revaluations_gain_non_negative, ck_fx_revaluations_net_equals_gain_less_loss | Sum of the gains, functional minor units, not negative. |
| total_loss_minor | INTEGER | NO | NULL | CHECK ck_fx_revaluations_loss_non_negative, ck_fx_revaluations_net_equals_gain_less_loss | Sum of the losses, functional minor units, not negative. |
| net_unrealised_minor | INTEGER | NO | NULL | CHECK ck_fx_revaluations_net_equals_gain_less_loss | Gains less losses, signed (CHECK). A gain on an asset and a decrease of a liability are gains; a loss on an asset and an increase of a liability are losses. |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_fx_revaluations_approver_not_preparer, ck_fx_revaluations_rejector_not_preparer | User who prepared the revaluation (needs `fx.revaluations.prepare`). |
| prepared_at | DATETIME | NO | NULL |  | Time of preparation, UTC. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_fx_revaluations_approver_not_preparer, ck_fx_revaluations_posted_has_approver, ck_fx_revaluations_approver_only_when_posted | User who approved and posted it (needs `fx.revaluations.approve`). CHECK: not the preparer; passes while NULL, so paired with `posted_has_approver` and `approver_only_when_posted`. |
| approved_at | DATETIME | YES | NULL | CHECK ck_fx_revaluations_posted_has_approver, ck_fx_revaluations_approver_only_when_posted | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_fx_revaluations_rejector_not_preparer, ck_fx_revaluations_rejected_has_who_and_why | User who rejected it. CHECK: not the preparer. |
| rejected_at | DATETIME | YES | NULL | CHECK ck_fx_revaluations_rejected_has_who_and_why | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_fx_revaluations_rejected_has_who_and_why | Reason given on rejection (engine requires one); a CHECK requires it when the status is rejected. |

Constraints and indexes:

- PK `pk_fx_revaluations` (id)
- FK `fk_fx_revaluations_company_id_companies`: company_id references `companies (id)`
- FK `fk_fx_revaluations_period_id_financial_periods`: period_id references `financial_periods (id)`
- FK `fk_fx_revaluations_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- FK `fk_fx_revaluations_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_fx_revaluations_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_fx_revaluations_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- UNIQUE `uq_fx_revaluations_revaluation_number` (revaluation_number)
- UNIQUE `uq_fx_revaluations_journal_id` (journal_id)
- CHECK `ck_fx_revaluations_status_values`: `status IN ('proposed', 'posted', 'rejected')`
- CHECK `ck_fx_revaluations_number_format`: `revaluation_number GLOB 'FXR-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]' AND substr(revaluation_number, 5, 2) IN ('UK', 'EU', 'ME')`
- CHECK `ck_fx_revaluations_items_positive`: `items_count > 0`
- CHECK `ck_fx_revaluations_gain_non_negative`: `total_gain_minor >= 0`
- CHECK `ck_fx_revaluations_loss_non_negative`: `total_loss_minor >= 0`
- CHECK `ck_fx_revaluations_net_equals_gain_less_loss`: `net_unrealised_minor = total_gain_minor - total_loss_minor`
- CHECK `ck_fx_revaluations_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_fx_revaluations_rejector_not_preparer`: `rejected_by_user_id <> prepared_by_user_id`
- CHECK `ck_fx_revaluations_posted_has_approver`: `status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)`
- CHECK `ck_fx_revaluations_approver_only_when_posted`: `status = 'posted' OR (approved_by_user_id IS NULL AND approved_at IS NULL)`
- CHECK `ck_fx_revaluations_rejected_has_who_and_why`: `status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)`
- INDEX `ix_fx_revaluations_company_id_status` (company_id, status)
- UNIQUE partial INDEX `uq_fx_revaluations_company_id_period_id_live` (company_id, period_id) WHERE `status <> 'rejected'`
- Triggers: `trg_fx_revaluations_final_no_update`, `trg_fx_revaluations_insert_proposed`, `trg_fx_revaluations_journal_matches`, `trg_fx_revaluations_no_delete`, `trg_fx_revaluations_posted_needs_posted_journal` (see the Day 5 trigger list below)

---

## fx_revaluation_lines

The items a revaluation revalued, one row per foreign-currency monetary item (Day 5): the transaction balance, the functional carrying amount, the closing rate taken from `exchange_rates`, the revalued amount and the adjustment (revalued less carrying, signed, debit positive; CHECK). Insert-only: no update, no delete, and rows can only be added while the revaluation is `proposed` (three triggers). The journal line numbers of the item line and of the 7200 line are stored once the journal exists. A line links at most one sub-ledger document (CHECK); a bank item names its bank account (CHECK `bank_kind_has_account`).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| revaluation_id | INTEGER | NO | NULL | FK to fx_revaluations.id; in UNIQUE uq_fx_revaluation_lines_revaluation_id_item_number | Parent revaluation. |
| item_number | INTEGER | NO | NULL | in UNIQUE uq_fx_revaluation_lines_revaluation_id_item_number; CHECK ck_fx_revaluation_lines_item_number_positive | Position of the item, from 1, in item order (account code, then counterparty code, then reference). |
| item_kind | VARCHAR(15) | NO | NULL | CHECK ck_fx_revaluation_lines_item_kind_values, ck_fx_revaluation_lines_bank_kind_has_account | bank (a bank account's GL account), debtor (1100, 1110), creditor (2100), intercompany (1300, 2300) or other (1150, 2150, 2160, 2900), derived from the account by the engine. |
| account_id | INTEGER | NO | NULL | FK to chart_of_accounts.id | The monetary account revalued. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | The item's transaction currency (not the functional currency). |
| closing_rate | VARCHAR(20) | NO | NULL | CHECK ck_fx_revaluation_lines_closing_rate_format | Closing rate used, 4 dp text, looked up from `exchange_rates` at the revaluation date for the pair (GBP per 1 unit for MCUK); never typed. Synthetic. |
| bank_account_id | INTEGER | YES | NULL | FK to bank_accounts.id; CHECK ck_fx_revaluation_lines_bank_kind_has_account | For a bank item the bank account; NULL otherwise (CHECK `bank_kind_has_account`). |
| counterparty_type | VARCHAR(10) | YES | NULL | CHECK ck_fx_revaluation_lines_counterparty_type_values | customer, supplier or contractor for a sub-ledger item; NULL otherwise. |
| counterparty_code | VARCHAR(30) | YES | NULL |  | Customer, supplier or contractor code of the item; NULL for bank and intercompany items. |
| reference | VARCHAR(50) | YES | NULL |  | The item's line reference (the invoice number for a document; the bank account code for a bank item). |
| customer_invoice_id | INTEGER | YES | NULL | FK to customer_invoices.id; CHECK ck_fx_revaluation_lines_at_most_one_document; indexed | Open customer invoice the item is, when the reference is an open invoice of that counterparty; NULL otherwise. At most one of the three document columns is set. |
| supplier_invoice_id | INTEGER | YES | NULL | FK to supplier_invoices.id; CHECK ck_fx_revaluation_lines_at_most_one_document; indexed | Open supplier invoice the item is, as above. |
| supplier_credit_note_id | INTEGER | YES | NULL | FK to supplier_credit_notes.id; CHECK ck_fx_revaluation_lines_at_most_one_document; indexed | Open supplier credit note the item is, as above. |
| transaction_balance_minor | INTEGER | NO | NULL |  | Signed sum of the transaction amounts of the item in the ledger (debit positive) at the revaluation date, in the currency's minor units. |
| carrying_minor | INTEGER | NO | NULL | CHECK ck_fx_revaluation_lines_adjustment_equals_revalued_less_carrying | Signed functional carrying amount (debit positive): the ledger balance of the item before this revaluation, earlier revaluation lines included. |
| revalued_minor | INTEGER | NO | NULL | CHECK ck_fx_revaluation_lines_adjustment_equals_revalued_less_carrying | HALF_UP(transaction balance x closing rate), signed, functional minor units (sign applied after rounding the absolute value). |
| adjustment_minor | INTEGER | NO | NULL | CHECK ck_fx_revaluation_lines_adjustment_equals_revalued_less_carrying | Revalued less carrying, signed, debit positive (CHECK). Zero for an item that needs no journal lines (it is saved but listed without journal line numbers). |
| item_journal_line_number | INTEGER | YES | NULL | CHECK ck_fx_revaluation_lines_item_journal_line_positive | Line number of the item's line in the revaluation journal (the transaction amount of that line is 0); NULL for a zero-adjustment item. |
| fx_journal_line_number | INTEGER | YES | NULL | CHECK ck_fx_revaluation_lines_fx_journal_line_positive | Line number of the matching 7200 line in the journal; NULL for a zero-adjustment item. |

Constraints and indexes:

- PK `pk_fx_revaluation_lines` (id)
- FK `fk_fx_revaluation_lines_revaluation_id_fx_revaluations`: revaluation_id references `fx_revaluations (id)`
- FK `fk_fx_revaluation_lines_account_id_chart_of_accounts`: account_id references `chart_of_accounts (id)`
- FK `fk_fx_revaluation_lines_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_fx_revaluation_lines_bank_account_id_bank_accounts`: bank_account_id references `bank_accounts (id)`
- FK `fk_fx_revaluation_lines_customer_invoice_id_customer_invoices`: customer_invoice_id references `customer_invoices (id)`
- FK `fk_fx_revaluation_lines_supplier_invoice_id_supplier_invoices`: supplier_invoice_id references `supplier_invoices (id)`
- FK `fk_fx_revaluation_lines_supplier_credit_note_id_supplier_credit_notes`: supplier_credit_note_id references `supplier_credit_notes (id)`
- UNIQUE `uq_fx_revaluation_lines_revaluation_id_item_number` (revaluation_id, item_number)
- CHECK `ck_fx_revaluation_lines_item_number_positive`: `item_number >= 1`
- CHECK `ck_fx_revaluation_lines_item_kind_values`: `item_kind IN ('bank', 'debtor', 'creditor', 'intercompany', 'other')`
- CHECK `ck_fx_revaluation_lines_closing_rate_format`: `closing_rate GLOB '[0-9]*' AND closing_rate NOT GLOB '*[^0-9.]*' AND closing_rate NOT GLOB '*.*.*' AND closing_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(closing_rate AS REAL) > 0`
- CHECK `ck_fx_revaluation_lines_counterparty_type_values`: `counterparty_type IS NULL OR counterparty_type IN ('customer', 'supplier', 'contractor')`
- CHECK `ck_fx_revaluation_lines_adjustment_equals_revalued_less_carrying`: `adjustment_minor = revalued_minor - carrying_minor`
- CHECK `ck_fx_revaluation_lines_bank_kind_has_account`: `(item_kind = 'bank') = (bank_account_id IS NOT NULL)`
- CHECK `ck_fx_revaluation_lines_at_most_one_document`: `(customer_invoice_id IS NOT NULL) + (supplier_invoice_id IS NOT NULL) + (supplier_credit_note_id IS NOT NULL) <= 1`
- CHECK `ck_fx_revaluation_lines_item_journal_line_positive`: `item_journal_line_number IS NULL OR item_journal_line_number >= 1`
- CHECK `ck_fx_revaluation_lines_fx_journal_line_positive`: `fx_journal_line_number IS NULL OR fx_journal_line_number >= 1`
- INDEX `ix_fx_revaluation_lines_customer_invoice_id` (customer_invoice_id)
- INDEX `ix_fx_revaluation_lines_supplier_credit_note_id` (supplier_credit_note_id)
- INDEX `ix_fx_revaluation_lines_supplier_invoice_id` (supplier_invoice_id)
- Triggers: `trg_fx_revaluation_lines_insert_while_proposed`, `trg_fx_revaluation_lines_no_delete`, `trg_fx_revaluation_lines_no_update` (see the Day 5 trigger list below)

---

## contracts

Customer contracts, the Day 5 minimal register (Day 6 extends it without renaming it: the billing basis, `milestones` or `applications`, and the retention terms, rate, release-1 share, defects period and expected completion date; a Day 5 contract reads as `milestones` with retention 0.00). A contract belongs to one company, customer and project, is in one currency and has a value; the signing rate is looked up in `exchange_rates` for the signed date and stored, never typed (1.0000 for a functional-currency contract). The number is `CT-{UK|EU|ME}-{YYYY}-{NNN}`. The customer and the project must belong to the contract's company (trigger). Status is `active` on Day 5. Rows are never edited by the Day 5 application.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company that owns the contract. |
| contract_number | VARCHAR(20) | NO | NULL | UNIQUE; CHECK ck_contracts_number_format | `CT-{UK|EU|ME}-{YYYY}-{NNN}`, unique. The prefix is checked against the company by the engine. |
| customer_id | INTEGER | NO | NULL | FK to customers.id; indexed | The customer; must belong to the contract's company (trigger). |
| project_id | INTEGER | NO | NULL | FK to projects.id | The project the contract is for; must belong to the contract's company (trigger). |
| title | VARCHAR(200) | NO | NULL | CHECK ck_contracts_title_not_blank | Contract title, not blank. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Contract currency. |
| contract_value_minor | INTEGER | NO | NULL | CHECK ck_contracts_value_positive | Contract value in that currency's minor units, greater than zero. The milestone amounts add up to it (engine). |
| signed_on | DATE | NO | NULL |  | Date the contract was signed; the date of the signing rate. |
| signing_rate | VARCHAR(20) | NO | NULL | CHECK ck_contracts_signing_rate_format | Rate looked up in `exchange_rates` for `signed_on` (4 dp text) and stored; 1.0000 for a functional-currency contract. Not typed. |
| status | VARCHAR(15) | NO | 'active' | CHECK ck_contracts_status_values; indexed | active (the only status the Day 5 application writes), completed or cancelled. |
| created_by_user_id | INTEGER | NO | NULL | FK to users.id | User who registered the contract (needs `contracts.manage`). |
| created_at | DATETIME | NO | NULL |  | Creation time, UTC. |
| billing_basis | VARCHAR(12) | NO | 'milestones' | CHECK ck_contracts_billing_basis_values | `milestones` (Day 5 rule: at least one milestone, shares add to 100.00, amounts add to the value) or `applications` (interim applications, milestones optional). CHECK. |
| retention_rate | VARCHAR(6) | NO | '0.00' | CHECK ck_contracts_retention_rate_format | Retention rate on invoices, percentage as text with two decimals, 0.00 to 20.00 (CHECK); `0.00` for a Day 5 contract. A recorded contract term: Day 6 does not apply it to invoices (each Day 3 customer invoice carries its own retention rate); the company retention schedule lists a contract with a rate above 0 even before it holds retention. |
| retention_release_1_share | VARCHAR(6) | NO | '50.00' | CHECK ck_contracts_retention_release_1_share_format | Share of retention released on the practical completion certificate, text with two decimals, above 0 and below 100 (CHECK); default `50.00`. |
| defects_period_months | INTEGER | NO | '12' | CHECK ck_contracts_defects_period_range | Defects period in whole months, 0 to 60 (CHECK); default 12; the second tranche is expected this long after practical completion. |
| expected_completion_on | DATE | YES | NULL |  | Expected practical completion date, NULL when unknown; the first tranche's expected date while the certificate is not issued. |

Constraints and indexes:

- PK `pk_contracts` (id)
- FK `fk_contracts_company_id_companies`: company_id references `companies (id)`
- FK `fk_contracts_customer_id_customers`: customer_id references `customers (id)`
- FK `fk_contracts_project_id_projects`: project_id references `projects (id)`
- FK `fk_contracts_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_contracts_created_by_user_id_users`: created_by_user_id references `users (id)`
- UNIQUE `uq_contracts_contract_number` (contract_number)
- CHECK `ck_contracts_status_values`: `status IN ('active', 'completed', 'cancelled')`
- CHECK `ck_contracts_number_format`: `contract_number GLOB 'CT-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9]' AND substr(contract_number, 4, 2) IN ('UK', 'EU', 'ME')`
- CHECK `ck_contracts_value_positive`: `contract_value_minor > 0`
- CHECK `ck_contracts_signing_rate_format`: `signing_rate GLOB '[0-9]*' AND signing_rate NOT GLOB '*[^0-9.]*' AND signing_rate NOT GLOB '*.*.*' AND signing_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(signing_rate AS REAL) > 0`
- CHECK `ck_contracts_title_not_blank`: `length(trim(title)) > 0`
- INDEX `ix_contracts_company_id_status` (company_id, status)
- INDEX `ix_contracts_customer_id` (customer_id)
- CHECK `ck_contracts_billing_basis_values`: `billing_basis IN ('milestones', 'applications')`
- CHECK `ck_contracts_retention_rate_format`: `retention_rate GLOB '[0-9]*' AND retention_rate NOT GLOB '*[^0-9.]*' AND retention_rate NOT GLOB '*.*.*' AND retention_rate GLOB '*[0-9].[0-9][0-9]' AND CAST(retention_rate AS REAL) >= 0 AND CAST(retention_rate AS REAL) <= 20`
- CHECK `ck_contracts_retention_release_1_share_format`: `retention_release_1_share GLOB '[0-9]*' AND retention_release_1_share NOT GLOB '*[^0-9.]*' AND retention_release_1_share NOT GLOB '*.*.*' AND retention_release_1_share GLOB '*[0-9].[0-9][0-9]' AND CAST(retention_release_1_share AS REAL) > 0 AND CAST(retention_release_1_share AS REAL) < 100`
- CHECK `ck_contracts_defects_period_range`: `defects_period_months BETWEEN 0 AND 60`
- Triggers: `trg_contracts_party_insert` (see the Day 5 trigger list below and the Day 6 trigger list)

---

## contract_milestones

The milestones of a contract (Day 5): code, description, share of the contract value (two decimals, as text) and amount. The amounts add up to the contract value and the shares to 100.00 (engine). Day 6 adds an optional planned date. A milestone is linked once to one approved customer invoice of the same company, customer and currency whose gross amount equals the milestone amount (triggers); the link cannot be changed or removed and a linked milestone cannot be deleted. One invoice links at most one milestone (UNIQUE).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| contract_id | INTEGER | NO | NULL | FK to contracts.id; in UNIQUE uq_contract_milestones_contract_id_code | Parent contract; UNIQUE with the code. |
| code | VARCHAR(20) | NO | NULL | in UNIQUE uq_contract_milestones_contract_id_code; CHECK ck_contract_milestones_code_not_blank | Milestone code (for example M1), not blank, unique within the contract. |
| description | VARCHAR(200) | NO | NULL |  | What the milestone is. |
| share_percent | VARCHAR(6) | NO | NULL | CHECK ck_contract_milestones_share_percent_format | Share of the contract value as text with two decimals, greater than 0 and at most 100 (CHECK); the shares of a contract add to 100.00 (engine). |
| amount_minor | INTEGER | NO | NULL | CHECK ck_contract_milestones_amount_positive | Milestone amount in the contract currency's minor units, greater than zero; the amounts add up to the contract value (engine). A linked invoice's gross amount equals it (trigger). |
| customer_invoice_id | INTEGER | YES | NULL | FK to customer_invoices.id; UNIQUE; CHECK ck_contract_milestones_link_complete | The approved customer invoice that bills this milestone; NULL until linked. UNIQUE: an invoice bills one milestone. Set once (trigger). |
| linked_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_contract_milestones_link_complete | User who linked the invoice; set and cleared together with the link (CHECK). |
| linked_at | DATETIME | YES | NULL | CHECK ck_contract_milestones_link_complete | Time of linking, UTC. |
| planned_on | DATE | YES | NULL |  | Optional planned date of the milestone (Day 6). |

Constraints and indexes:

- PK `pk_contract_milestones` (id)
- FK `fk_contract_milestones_contract_id_contracts`: contract_id references `contracts (id)`
- FK `fk_contract_milestones_customer_invoice_id_customer_invoices`: customer_invoice_id references `customer_invoices (id)`
- FK `fk_contract_milestones_linked_by_user_id_users`: linked_by_user_id references `users (id)`
- UNIQUE `uq_contract_milestones_contract_id_code` (contract_id, code)
- UNIQUE `uq_contract_milestones_customer_invoice_id` (customer_invoice_id)
- CHECK `ck_contract_milestones_share_percent_format`: `share_percent GLOB '[0-9]*' AND share_percent NOT GLOB '*[^0-9.]*' AND share_percent NOT GLOB '*.*.*' AND share_percent GLOB '*[0-9].[0-9][0-9]' AND CAST(share_percent AS REAL) > 0 AND CAST(share_percent AS REAL) <= 100`
- CHECK `ck_contract_milestones_amount_positive`: `amount_minor > 0`
- CHECK `ck_contract_milestones_code_not_blank`: `length(trim(code)) > 0`
- CHECK `ck_contract_milestones_link_complete`: `(customer_invoice_id IS NULL) = (linked_by_user_id IS NULL) AND (customer_invoice_id IS NULL) = (linked_at IS NULL)`
- Triggers: `trg_contract_milestones_link_insert`, `trg_contract_milestones_link_set_once`, `trg_contract_milestones_link_update`, `trg_contract_milestones_linked_no_delete` (see the Day 5 trigger list below and the Day 6 trigger list)

---

## fx_transactions

Treasury conversions and same-currency transfers between two bank accounts of one company (Day 5). Prepared by a user with `treasury.transactions.prepare`, approved by a different user with `treasury.transactions.approve`, which posts the journal (source `fx_conversion`): debit the buy bank account, credit the sell bank account, the difference to 7100 as realised FX on conversion. A same-currency transfer has equal amounts and no realised FX (CHECK). The number is `FXT-{UK|EU|ME}-{YYYY}-{NNNN}`. Statuses `pending_approval`, `posted`, `rejected`; a posted or rejected row is frozen (trigger) and no row is deleted.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| company_id | INTEGER | NO | NULL | FK to companies.id; indexed | Company that holds both bank accounts. |
| transaction_number | VARCHAR(30) | NO | NULL | UNIQUE; CHECK ck_fx_transactions_number_format | `FXT-{UK|EU|ME}-{YYYY}-{NNNN}`, unique. |
| trade_date | DATE | NO | NULL | indexed | Trade date; the GL date of the journal and the date of the rates. |
| sell_bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id; CHECK ck_fx_transactions_accounts_differ | Bank account the currency is sold from (credited in the journal). Must belong to the company and be in `sell_currency` (trigger). Refused when its balance at the trade date is below the sell amount (engine, `insufficient_funds`). |
| sell_currency | CHAR(3) | NO | NULL | FK to currencies.code; CHECK ck_fx_transactions_transfer_has_equal_amounts_and_no_fx | Currency sold (the sell bank account's currency). |
| sell_amount_minor | INTEGER | NO | NULL | CHECK ck_fx_transactions_sell_amount_positive, ck_fx_transactions_transfer_has_equal_amounts_and_no_fx | Amount sold in the sell currency's minor units, greater than zero. |
| buy_bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id; CHECK ck_fx_transactions_accounts_differ | Bank account bought into; different from the sell account (CHECK); belongs to the company and is in `buy_currency` (trigger). |
| buy_currency | CHAR(3) | NO | NULL | FK to currencies.code; CHECK ck_fx_transactions_transfer_has_equal_amounts_and_no_fx | Currency bought (the buy bank account's currency). |
| buy_amount_minor | INTEGER | NO | NULL | CHECK ck_fx_transactions_buy_amount_positive, ck_fx_transactions_transfer_has_equal_amounts_and_no_fx | Amount bought in the buy currency's minor units, greater than zero. |
| sell_rate | VARCHAR(20) | NO | NULL | CHECK ck_fx_transactions_sell_rate_format | Rate of the sell currency to the functional currency at the trade date, 4 dp text, from `exchange_rates`. Synthetic. |
| buy_rate | VARCHAR(20) | NO | NULL | CHECK ck_fx_transactions_buy_rate_format | Rate of the buy currency to the functional currency at the trade date, 4 dp text, from `exchange_rates`. Synthetic. |
| realised_fx_minor | INTEGER | NO | '0' | CHECK ck_fx_transactions_transfer_has_equal_amounts_and_no_fx | Realised FX on the conversion, signed functional minor units (positive gain), posted to 7100; 0 for a same-currency transfer (CHECK). |
| reference | VARCHAR(50) | YES | NULL |  | Optional free reference, up to 50 characters. |
| status | VARCHAR(20) | NO | 'pending_approval' | CHECK ck_fx_transactions_status_values, ck_fx_transactions_posted_has_approver_and_journal, ck_fx_transactions_rejected_has_who_and_why; indexed | pending_approval, posted or rejected. Inserted only as pending_approval (trigger); posted needs an approver and a journal (CHECK); rejected needs who, when and why. |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_fx_transactions_approver_not_preparer, ck_fx_transactions_rejector_not_preparer | User who prepared it (needs `treasury.transactions.prepare`). |
| prepared_at | DATETIME | NO | NULL |  | Time of preparation, UTC. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_fx_transactions_approver_not_preparer, ck_fx_transactions_posted_has_approver_and_journal | Approver (needs `treasury.transactions.approve`). CHECK: not the preparer; passes while NULL. |
| approved_at | DATETIME | YES | NULL | CHECK ck_fx_transactions_posted_has_approver_and_journal | Time of approval and posting, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_fx_transactions_rejector_not_preparer, ck_fx_transactions_rejected_has_who_and_why | User who rejected it. CHECK: not the preparer. |
| rejected_at | DATETIME | YES | NULL | CHECK ck_fx_transactions_rejected_has_who_and_why | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_fx_transactions_rejected_has_who_and_why | Reason given on rejection; required by CHECK when the status is rejected. |
| journal_id | INTEGER | YES | NULL | FK to journal_headers.id; UNIQUE; CHECK ck_fx_transactions_posted_has_approver_and_journal | The posted journal (source `fx_conversion`); NULL until approval. UNIQUE; a posted transaction needs it posted (trigger). |

Constraints and indexes:

- PK `pk_fx_transactions` (id)
- FK `fk_fx_transactions_company_id_companies`: company_id references `companies (id)`
- FK `fk_fx_transactions_sell_bank_account_id_bank_accounts`: sell_bank_account_id references `bank_accounts (id)`
- FK `fk_fx_transactions_sell_currency_currencies`: sell_currency references `currencies (code)`
- FK `fk_fx_transactions_buy_bank_account_id_bank_accounts`: buy_bank_account_id references `bank_accounts (id)`
- FK `fk_fx_transactions_buy_currency_currencies`: buy_currency references `currencies (code)`
- FK `fk_fx_transactions_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_fx_transactions_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_fx_transactions_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- FK `fk_fx_transactions_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- UNIQUE `uq_fx_transactions_transaction_number` (transaction_number)
- UNIQUE `uq_fx_transactions_journal_id` (journal_id)
- CHECK `ck_fx_transactions_status_values`: `status IN ('pending_approval', 'posted', 'rejected')`
- CHECK `ck_fx_transactions_number_format`: `transaction_number GLOB 'FXT-[A-Z][A-Z]-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]' AND substr(transaction_number, 5, 2) IN ('UK', 'EU', 'ME')`
- CHECK `ck_fx_transactions_accounts_differ`: `sell_bank_account_id <> buy_bank_account_id`
- CHECK `ck_fx_transactions_sell_amount_positive`: `sell_amount_minor > 0`
- CHECK `ck_fx_transactions_buy_amount_positive`: `buy_amount_minor > 0`
- CHECK `ck_fx_transactions_sell_rate_format`: `sell_rate GLOB '[0-9]*' AND sell_rate NOT GLOB '*[^0-9.]*' AND sell_rate NOT GLOB '*.*.*' AND sell_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(sell_rate AS REAL) > 0`
- CHECK `ck_fx_transactions_buy_rate_format`: `buy_rate GLOB '[0-9]*' AND buy_rate NOT GLOB '*[^0-9.]*' AND buy_rate NOT GLOB '*.*.*' AND buy_rate GLOB '*[0-9].[0-9][0-9][0-9][0-9]' AND CAST(buy_rate AS REAL) > 0`
- CHECK `ck_fx_transactions_transfer_has_equal_amounts_and_no_fx`: `sell_currency <> buy_currency OR (sell_amount_minor = buy_amount_minor AND realised_fx_minor = 0)`
- CHECK `ck_fx_transactions_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_fx_transactions_rejector_not_preparer`: `rejected_by_user_id <> prepared_by_user_id`
- CHECK `ck_fx_transactions_posted_has_approver_and_journal`: `status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL AND journal_id IS NOT NULL)`
- CHECK `ck_fx_transactions_rejected_has_who_and_why`: `status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)`
- INDEX `ix_fx_transactions_company_id_status` (company_id, status)
- INDEX `ix_fx_transactions_company_id_trade_date` (company_id, trade_date)
- Triggers: `trg_fx_transactions_bank_accounts_insert`, `trg_fx_transactions_final_no_update`, `trg_fx_transactions_insert_pending`, `trg_fx_transactions_no_delete`, `trg_fx_transactions_posted_needs_posted_journal` (see the Day 5 trigger list below)

---

## intercompany_transactions

Intercompany funding transfers between a bank account of one company and a bank account of another, in one currency (Day 5). The lending company posts Dr 1300 Intercompany receivable and Cr its bank account, the borrowing company Dr its bank account and Cr 2300 Intercompany payable (source `intercompany`, one journal per company, both posted in one transaction on approval). The approver is never the preparer (CHECK); approval needs the permission in both companies (engine). The number is `IC-{YYYY}-{NNNN}`, group-wide. A posted or rejected row is frozen and no row is deleted.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| ic_number | VARCHAR(20) | NO | NULL | UNIQUE; CHECK ck_intercompany_transactions_number_format | `IC-{YYYY}-{NNNN}`, unique, numbered across the group. |
| from_company_id | INTEGER | NO | NULL | FK to companies.id; CHECK ck_intercompany_transactions_companies_differ; indexed | Company that sends the funds (posts Dr 1300 / Cr bank). Different from `to_company_id` (CHECK). |
| to_company_id | INTEGER | NO | NULL | FK to companies.id; CHECK ck_intercompany_transactions_companies_differ; indexed | Company that receives the funds (posts Dr bank / Cr 2300). |
| transaction_date | DATE | NO | NULL |  | Date of the transfer; the GL date of both journals and the date of each company's rate. |
| currency_code | CHAR(3) | NO | NULL | FK to currencies.code | Currency of the transfer; both bank accounts are in it (trigger). |
| amount_minor | INTEGER | NO | NULL | CHECK ck_intercompany_transactions_amount_positive | Amount in that currency's minor units, greater than zero. |
| from_bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id | Sending company's bank account; belongs to that company, in the transaction currency (trigger). |
| to_bank_account_id | INTEGER | NO | NULL | FK to bank_accounts.id | Receiving company's bank account; belongs to that company, in the transaction currency (trigger). |
| description | VARCHAR(200) | NO | NULL | CHECK ck_intercompany_transactions_description_not_blank | Purpose of the funding, not blank. |
| status | VARCHAR(20) | NO | 'pending_approval' | CHECK ck_intercompany_transactions_status_values, ck_intercompany_transactions_posted_has_approver_and_journals, ck_intercompany_transactions_rejected_has_who_and_why; indexed | pending_approval, posted or rejected. Inserted only as pending_approval (trigger); posted needs an approver and both journals (CHECK); rejected needs who, when and why. |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_intercompany_transactions_approver_not_preparer, ck_intercompany_transactions_rejector_not_preparer | User who prepared it (needs `treasury.intercompany.prepare`). |
| prepared_at | DATETIME | NO | NULL |  | Time of preparation, UTC. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_intercompany_transactions_approver_not_preparer, ck_intercompany_transactions_posted_has_approver_and_journals | Approver (needs `treasury.intercompany.approve` in both companies). CHECK: not the preparer; passes while NULL. |
| approved_at | DATETIME | YES | NULL | CHECK ck_intercompany_transactions_posted_has_approver_and_journals | Time of approval and posting, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_intercompany_transactions_rejector_not_preparer, ck_intercompany_transactions_rejected_has_who_and_why | User who rejected it. CHECK: not the preparer. |
| rejected_at | DATETIME | YES | NULL | CHECK ck_intercompany_transactions_rejected_has_who_and_why | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_intercompany_transactions_rejected_has_who_and_why | Reason given on rejection; required by CHECK when the status is rejected. |
| from_journal_id | INTEGER | YES | NULL | FK to journal_headers.id; UNIQUE; CHECK ck_intercompany_transactions_journals_differ, ck_intercompany_transactions_posted_has_approver_and_journals | Sending company's journal (source `intercompany`); NULL until approval. UNIQUE; must differ from `to_journal_id` (CHECK). |
| to_journal_id | INTEGER | YES | NULL | FK to journal_headers.id; UNIQUE; CHECK ck_intercompany_transactions_journals_differ, ck_intercompany_transactions_posted_has_approver_and_journals | Receiving company's journal (source `intercompany`); NULL until approval. UNIQUE. |

Constraints and indexes:

- PK `pk_intercompany_transactions` (id)
- FK `fk_intercompany_transactions_from_company_id_companies`: from_company_id references `companies (id)`
- FK `fk_intercompany_transactions_to_company_id_companies`: to_company_id references `companies (id)`
- FK `fk_intercompany_transactions_currency_code_currencies`: currency_code references `currencies (code)`
- FK `fk_intercompany_transactions_from_bank_account_id_bank_accounts`: from_bank_account_id references `bank_accounts (id)`
- FK `fk_intercompany_transactions_to_bank_account_id_bank_accounts`: to_bank_account_id references `bank_accounts (id)`
- FK `fk_intercompany_transactions_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_intercompany_transactions_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_intercompany_transactions_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- FK `fk_intercompany_transactions_from_journal_id_journal_headers`: from_journal_id references `journal_headers (id)`
- FK `fk_intercompany_transactions_to_journal_id_journal_headers`: to_journal_id references `journal_headers (id)`
- UNIQUE `uq_intercompany_transactions_ic_number` (ic_number)
- UNIQUE `uq_intercompany_transactions_from_journal_id` (from_journal_id)
- UNIQUE `uq_intercompany_transactions_to_journal_id` (to_journal_id)
- CHECK `ck_intercompany_transactions_status_values`: `status IN ('pending_approval', 'posted', 'rejected')`
- CHECK `ck_intercompany_transactions_number_format`: `ic_number GLOB 'IC-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9]'`
- CHECK `ck_intercompany_transactions_companies_differ`: `from_company_id <> to_company_id`
- CHECK `ck_intercompany_transactions_amount_positive`: `amount_minor > 0`
- CHECK `ck_intercompany_transactions_description_not_blank`: `length(trim(description)) > 0`
- CHECK `ck_intercompany_transactions_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_intercompany_transactions_rejector_not_preparer`: `rejected_by_user_id <> prepared_by_user_id`
- CHECK `ck_intercompany_transactions_journals_differ`: `from_journal_id IS NULL OR from_journal_id <> to_journal_id`
- CHECK `ck_intercompany_transactions_posted_has_approver_and_journals`: `status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL AND from_journal_id IS NOT NULL AND to_journal_id IS NOT NULL)`
- CHECK `ck_intercompany_transactions_rejected_has_who_and_why`: `status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)`
- INDEX `ix_intercompany_transactions_from_company_id_status` (from_company_id, status)
- INDEX `ix_intercompany_transactions_to_company_id_status` (to_company_id, status)
- Triggers: `trg_intercompany_bank_accounts_insert`, `trg_intercompany_final_no_update`, `trg_intercompany_insert_pending`, `trg_intercompany_no_delete`, `trg_intercompany_posted_needs_posted_journals` (see the Day 5 trigger list below)

---

## project_budgets

The original cost budget of a project (Day 6). One live (pending or approved) original budget per project (partial unique index). Prepared by a user with `projects.budgets.prepare` and approved by a different user with `projects.finance.approve`; inserted `pending_approval` (trigger), and an approved or rejected budget is frozen and never deleted. Its lines are in `project_budget_lines` and can change only while the budget is pending; approval requires the total to equal the sum of the lines (trigger). Only the `original` budget is stored: the current budget (original plus approved variations' cost change) is computed on read.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| project_id | INTEGER | NO | NULL | FK to projects.id; partial unique index; indexed | The project the budget is for. |
| budget_type | VARCHAR(10) | NO | NULL | CHECK ck_project_budgets_budget_type_values; partial unique index | `original` (the only value on Day 6, CHECK). Variations do not create budget rows. |
| total_minor | INTEGER | NO | NULL | CHECK ck_project_budgets_total_positive | Budget total in the company's functional currency minor units, greater than zero (CHECK); equals the sum of the lines when approved (trigger). |
| status | VARCHAR(20) | NO | 'pending_approval' | CHECK ck_project_budgets_status_values, ck_project_budgets_approved_has_approver, ck_project_budgets_approver_only_when_approved, ck_project_budgets_rejected_has_who_and_why, ck_project_budgets_rejector_only_when_rejected; indexed | pending_approval, approved or rejected. Inserted only as pending_approval (trigger); approved needs an approver and a time; rejected needs who, when and why (CHECKs). An approved or rejected row is frozen and never deleted (triggers). |
| notes | VARCHAR(500) | YES | NULL |  | Optional preparer's note. |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_project_budgets_approver_not_preparer, ck_project_budgets_rejector_not_preparer | User who prepared the budget (needs `projects.budgets.prepare` in the project's company). |
| prepared_at | DATETIME | NO | NULL |  | Time of preparation, UTC. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_project_budgets_approver_not_preparer, ck_project_budgets_approved_has_approver, ck_project_budgets_approver_only_when_approved | User who approved it (needs `projects.finance.approve` in the project's company). CHECK: not the preparer; passes while NULL, so paired with `approved_has_approver` and `approver_only_when_approved`. |
| approved_at | DATETIME | YES | NULL | CHECK ck_project_budgets_approved_has_approver, ck_project_budgets_approver_only_when_approved | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_project_budgets_rejector_not_preparer, ck_project_budgets_rejected_has_who_and_why, ck_project_budgets_rejector_only_when_rejected | User who rejected it. CHECK: not the preparer. |
| rejected_at | DATETIME | YES | NULL | CHECK ck_project_budgets_rejected_has_who_and_why, ck_project_budgets_rejector_only_when_rejected | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_project_budgets_rejected_has_who_and_why, ck_project_budgets_rejector_only_when_rejected | Reason given on rejection (the engine requires 5 to 500 characters); a CHECK requires it when the status is rejected. |

Constraints and indexes:

- PK `pk_project_budgets` (id)
- FK `fk_project_budgets_project_id_projects`: project_id references `projects (id)`
- FK `fk_project_budgets_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_project_budgets_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_project_budgets_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- CHECK `ck_project_budgets_budget_type_values`: `budget_type IN ('original')`
- CHECK `ck_project_budgets_status_values`: `status IN ('pending_approval', 'approved', 'rejected')`
- CHECK `ck_project_budgets_total_positive`: `total_minor > 0`
- CHECK `ck_project_budgets_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_project_budgets_rejector_not_preparer`: `rejected_by_user_id <> prepared_by_user_id`
- CHECK `ck_project_budgets_approved_has_approver`: `status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)`
- CHECK `ck_project_budgets_approver_only_when_approved`: `status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL)`
- CHECK `ck_project_budgets_rejected_has_who_and_why`: `status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)`
- CHECK `ck_project_budgets_rejector_only_when_rejected`: `status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)`
- UNIQUE partial INDEX `uq_project_budgets_project_id_budget_type_live` (project_id, budget_type) WHERE `status <> 'rejected'`
- INDEX `ix_project_budgets_project_id_status` (project_id, status)
- Triggers: `trg_project_budgets_decided_no_delete`, `trg_project_budgets_decided_no_update`, `trg_project_budgets_insert_pending`, `trg_project_budgets_total_matches_lines` (see the Day 6 trigger list below)

---

## project_budget_lines

One budget line per cost category of a project budget (Day 6). Categories are fixed by `engines/projects/categories.py`: materials, subcontract, labour, plant_and_preliminaries, other and contingency (contingency exists in budgets and forecasts only). One line per category (UNIQUE). Lines can be added, changed or deleted only while the parent budget is `pending_approval` (three triggers).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| budget_id | INTEGER | NO | NULL | FK to project_budgets.id; in UNIQUE uq_project_budget_lines_budget_id_category | Parent budget; UNIQUE with the category. |
| category | VARCHAR(25) | NO | NULL | in UNIQUE uq_project_budget_lines_budget_id_category; CHECK ck_project_budget_lines_category_values | Cost category (CHECK list), unique within the budget. |
| amount_minor | INTEGER | NO | NULL | CHECK ck_project_budget_lines_amount_non_negative | Budgeted amount for the category in functional-currency minor units, not negative (CHECK). |

Constraints and indexes:

- PK `pk_project_budget_lines` (id)
- FK `fk_project_budget_lines_budget_id_project_budgets`: budget_id references `project_budgets (id)`
- UNIQUE `uq_project_budget_lines_budget_id_category` (budget_id, category)
- CHECK `ck_project_budget_lines_category_values`: `category IN ('materials', 'subcontract', 'labour', 'plant_and_preliminaries', 'other', 'contingency')`
- CHECK `ck_project_budget_lines_amount_non_negative`: `amount_minor >= 0`
- Triggers: `trg_project_budget_lines_delete_while_pending`, `trg_project_budget_lines_insert_while_pending`, `trg_project_budget_lines_update_while_pending` (see the Day 6 trigger list below)

---

## project_take_ons

A project take-on (Day 6, lead decision D1): the job-cost history of a project brought forward at go-live, cost to date by category and billed to date, dated in a closed period of the project's company (trigger). It is a sub-ledger record, not a journal: nothing is posted to the ledger, and every screen says "Brought forward at go-live (30 Sep 2026) - not posted to this ledger" (the server's label, `LABEL` in `engines/projects/take_on.py`, which the UI renders as it receives it). One live take-on per project (partial unique index). Prepared with `projects.take_on.prepare` and approved by a different user; the cost lines are `project_costs` and the billed line `project_revenue`.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| project_id | INTEGER | NO | NULL | FK to projects.id; partial unique index; indexed | The project taken on; one live take-on per project (partial unique index). |
| take_on_date | DATE | NO | NULL |  | Date of the take-on; must fall in a closed financial period of the project's company (triggers on insert and on a change of date or project). |
| reference | VARCHAR(50) | NO | NULL | CHECK ck_project_take_ons_reference_not_blank | Free-text reference of the take-on, not blank (CHECK), up to 50 characters. |
| notes | VARCHAR(500) | YES | NULL |  | Optional preparer's note. |
| status | VARCHAR(20) | NO | 'pending_approval' | CHECK ck_project_take_ons_status_values, ck_project_take_ons_approved_has_approver, ck_project_take_ons_approver_only_when_approved, ck_project_take_ons_rejected_has_who_and_why, ck_project_take_ons_rejector_only_when_rejected; indexed | pending_approval, approved or rejected. Inserted only as pending_approval (trigger); approved needs an approver and a time; rejected needs who, when and why (CHECKs). An approved or rejected row is frozen and never deleted (triggers). |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_project_take_ons_approver_not_preparer, ck_project_take_ons_rejector_not_preparer | User who prepared the take-on (needs `projects.take_on.prepare` in the project's company). |
| prepared_at | DATETIME | NO | NULL |  | Time of preparation, UTC. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_project_take_ons_approver_not_preparer, ck_project_take_ons_approved_has_approver, ck_project_take_ons_approver_only_when_approved | User who approved it (needs `projects.finance.approve` in the project's company). CHECK: not the preparer; passes while NULL, so paired with `approved_has_approver` and `approver_only_when_approved`. |
| approved_at | DATETIME | YES | NULL | CHECK ck_project_take_ons_approved_has_approver, ck_project_take_ons_approver_only_when_approved | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_project_take_ons_rejector_not_preparer, ck_project_take_ons_rejected_has_who_and_why, ck_project_take_ons_rejector_only_when_rejected | User who rejected it. CHECK: not the preparer. |
| rejected_at | DATETIME | YES | NULL | CHECK ck_project_take_ons_rejected_has_who_and_why, ck_project_take_ons_rejector_only_when_rejected | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_project_take_ons_rejected_has_who_and_why, ck_project_take_ons_rejector_only_when_rejected | Reason given on rejection (the engine requires 5 to 500 characters); a CHECK requires it when the status is rejected. |

Constraints and indexes:

- PK `pk_project_take_ons` (id)
- FK `fk_project_take_ons_project_id_projects`: project_id references `projects (id)`
- FK `fk_project_take_ons_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_project_take_ons_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_project_take_ons_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- CHECK `ck_project_take_ons_status_values`: `status IN ('pending_approval', 'approved', 'rejected')`
- CHECK `ck_project_take_ons_reference_not_blank`: `length(trim(reference)) > 0`
- CHECK `ck_project_take_ons_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_project_take_ons_rejector_not_preparer`: `rejected_by_user_id <> prepared_by_user_id`
- CHECK `ck_project_take_ons_approved_has_approver`: `status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)`
- CHECK `ck_project_take_ons_approver_only_when_approved`: `status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL)`
- CHECK `ck_project_take_ons_rejected_has_who_and_why`: `status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)`
- CHECK `ck_project_take_ons_rejector_only_when_rejected`: `status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)`
- UNIQUE partial INDEX `uq_project_take_ons_project_id_live` (project_id) WHERE `status <> 'rejected'`
- INDEX `ix_project_take_ons_project_id_status` (project_id, status)
- Triggers: `trg_project_take_ons_closed_period_insert`, `trg_project_take_ons_closed_period_update`, `trg_project_take_ons_decided_no_delete`, `trg_project_take_ons_decided_no_update`, `trg_project_take_ons_insert_pending` (see the Day 6 trigger list below)

---

## project_costs

Brought-forward cost of a take-on, one row per cost category (Day 6). A take-on cost is part of a project's actual cost to date while its take-on is approved and dated on or before the as-at date; it is not in the ledger. Contingency is not a take-on category (CHECK). Rows can change only while the take-on is pending, and carry the take-on's project (triggers). The engine writes one row per category given, including zero amounts.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| take_on_id | INTEGER | NO | NULL | FK to project_take_ons.id; indexed | Parent take-on. |
| project_id | INTEGER | NO | NULL | FK to projects.id; indexed | The project; must equal the take-on's project (triggers). |
| category | VARCHAR(25) | NO | NULL | CHECK ck_project_costs_category_values | Cost category: materials, subcontract, labour, plant_and_preliminaries or other (CHECK; no contingency). |
| amount_minor | INTEGER | NO | NULL | CHECK ck_project_costs_amount_non_negative | Cost to date for the category in functional-currency minor units, not negative (CHECK). |
| description | VARCHAR(200) | YES | NULL |  | Text written by the engine, "Brought forward: {category}". |

Constraints and indexes:

- PK `pk_project_costs` (id)
- FK `fk_project_costs_take_on_id_project_take_ons`: take_on_id references `project_take_ons (id)`
- FK `fk_project_costs_project_id_projects`: project_id references `projects (id)`
- CHECK `ck_project_costs_category_values`: `category IN ('materials', 'subcontract', 'labour', 'plant_and_preliminaries', 'other')`
- CHECK `ck_project_costs_amount_non_negative`: `amount_minor >= 0`
- INDEX `ix_project_costs_take_on_id` (take_on_id)
- INDEX `ix_project_costs_project_id` (project_id)
- Triggers: `trg_project_costs_delete_while_pending`, `trg_project_costs_insert_while_pending`, `trg_project_costs_project_insert`, `trg_project_costs_project_update`, `trg_project_costs_update_while_pending` (see the Day 6 trigger list below)

---

## project_revenue

Brought-forward billing of a take-on (Day 6): the gross billed to date before go-live. It counts toward a project's billed to date while the take-on is approved. Only the kind `billed` exists. Rows change only while the take-on is pending and carry the take-on's project (triggers).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| take_on_id | INTEGER | NO | NULL | FK to project_take_ons.id; indexed | Parent take-on. |
| project_id | INTEGER | NO | NULL | FK to projects.id; indexed | The project; must equal the take-on's project (triggers). |
| kind | VARCHAR(10) | NO | NULL | CHECK ck_project_revenue_kind_values | `billed` (the only value, CHECK). |
| amount_minor | INTEGER | NO | NULL | CHECK ck_project_revenue_amount_non_negative | Billed to date in functional-currency minor units, not negative (CHECK); the engine writes a row only when the amount is above zero. |

Constraints and indexes:

- PK `pk_project_revenue` (id)
- FK `fk_project_revenue_take_on_id_project_take_ons`: take_on_id references `project_take_ons (id)`
- FK `fk_project_revenue_project_id_projects`: project_id references `projects (id)`
- CHECK `ck_project_revenue_kind_values`: `kind IN ('billed')`
- CHECK `ck_project_revenue_amount_non_negative`: `amount_minor >= 0`
- INDEX `ix_project_revenue_take_on_id` (take_on_id)
- INDEX `ix_project_revenue_project_id` (project_id)
- Triggers: `trg_project_revenue_delete_while_pending`, `trg_project_revenue_insert_while_pending`, `trg_project_revenue_project_insert`, `trg_project_revenue_project_update`, `trg_project_revenue_update_while_pending` (see the Day 6 trigger list below)

---

## project_variations

A project variation (Day 6): a change to the contract's revenue and to the project's cost, effective from a date. Numbered `VO-{project code}-{NNN}` per project (CHECK and triggers). At least one of the two changes is not zero (CHECK). Prepared with `projects.variations.prepare` and approved by a different user; only an approved variation whose effective date is on or before the as-at date changes the revised contract value and the current budget. A pending variation changes no figure.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| project_id | INTEGER | NO | NULL | FK to projects.id; indexed | The project the variation is for. |
| contract_id | INTEGER | YES | NULL | FK to contracts.id | The contract varied, if any; must belong to the same project (triggers). The engine defaults to the project's only active contract. |
| variation_number | VARCHAR(30) | NO | NULL | UNIQUE; CHECK ck_project_variations_number_format | `VO-{project code}-{NNN}`, unique; the engine numbers it per project and the triggers check the project code. |
| description | VARCHAR(300) | NO | NULL | CHECK ck_project_variations_description_not_blank | What the variation is, not blank (CHECK). |
| revenue_change_minor | INTEGER | NO | NULL | CHECK ck_project_variations_not_both_zero | Change to the contract value in functional-currency minor units, signed; with the cost change not both zero (CHECK). |
| cost_change_minor | INTEGER | NO | NULL | CHECK ck_project_variations_not_both_zero | Change to the project cost budget in functional-currency minor units, signed; with the revenue change not both zero (CHECK). Not split by category. |
| effective_on | DATE | NO | NULL |  | Date from which an approved variation changes the figures. |
| status | VARCHAR(20) | NO | 'pending_approval' | CHECK ck_project_variations_status_values, ck_project_variations_approved_has_approver, ck_project_variations_approver_only_when_approved, ck_project_variations_rejected_has_who_and_why, ck_project_variations_rejector_only_when_rejected; indexed | pending_approval, approved or rejected. Inserted only as pending_approval (trigger); approved needs an approver and a time; rejected needs who, when and why (CHECKs). An approved or rejected row is frozen and never deleted (triggers). |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_project_variations_approver_not_preparer, ck_project_variations_rejector_not_preparer | User who prepared the variation (needs `projects.variations.prepare` in the project's company). |
| prepared_at | DATETIME | NO | NULL |  | Time of preparation, UTC. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_project_variations_approver_not_preparer, ck_project_variations_approved_has_approver, ck_project_variations_approver_only_when_approved | User who approved it (needs `projects.finance.approve` in the project's company). CHECK: not the preparer; passes while NULL, so paired with `approved_has_approver` and `approver_only_when_approved`. |
| approved_at | DATETIME | YES | NULL | CHECK ck_project_variations_approved_has_approver, ck_project_variations_approver_only_when_approved | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_project_variations_rejector_not_preparer, ck_project_variations_rejected_has_who_and_why, ck_project_variations_rejector_only_when_rejected | User who rejected it. CHECK: not the preparer. |
| rejected_at | DATETIME | YES | NULL | CHECK ck_project_variations_rejected_has_who_and_why, ck_project_variations_rejector_only_when_rejected | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_project_variations_rejected_has_who_and_why, ck_project_variations_rejector_only_when_rejected | Reason given on rejection (the engine requires 5 to 500 characters); a CHECK requires it when the status is rejected. |

Constraints and indexes:

- PK `pk_project_variations` (id)
- FK `fk_project_variations_project_id_projects`: project_id references `projects (id)`
- FK `fk_project_variations_contract_id_contracts`: contract_id references `contracts (id)`
- FK `fk_project_variations_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_project_variations_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_project_variations_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- UNIQUE `uq_project_variations_variation_number` (variation_number)
- CHECK `ck_project_variations_status_values`: `status IN ('pending_approval', 'approved', 'rejected')`
- CHECK `ck_project_variations_number_format`: `variation_number GLOB 'VO-*-[0-9][0-9][0-9]'`
- CHECK `ck_project_variations_description_not_blank`: `length(trim(description)) > 0`
- CHECK `ck_project_variations_not_both_zero`: `revenue_change_minor <> 0 OR cost_change_minor <> 0`
- CHECK `ck_project_variations_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_project_variations_rejector_not_preparer`: `rejected_by_user_id <> prepared_by_user_id`
- CHECK `ck_project_variations_approved_has_approver`: `status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)`
- CHECK `ck_project_variations_approver_only_when_approved`: `status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL)`
- CHECK `ck_project_variations_rejected_has_who_and_why`: `status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)`
- CHECK `ck_project_variations_rejector_only_when_rejected`: `status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)`
- INDEX `ix_project_variations_project_id_status` (project_id, status)
- Triggers: `trg_project_variations_contract_matches_project_insert`, `trg_project_variations_contract_matches_project_update`, `trg_project_variations_decided_no_delete`, `trg_project_variations_decided_no_update`, `trg_project_variations_insert_pending`, `trg_project_variations_number_matches_project_insert`, `trg_project_variations_number_matches_project_update` (see the Day 6 trigger list below)

---

## project_forecasts

A project cost-to-complete forecast (Day 6): the uncommitted estimate to complete by category at a forecast date. Prepared with `projects.forecasts.prepare` and approved by a different user. On approval the computed figures at the forecast date (actual, committed, uncommitted, estimate at completion, revised margin) are stored in the five snapshot columns, which is the forecast history; they are NULL while pending or rejected and an approved forecast must have all five (CHECK). The latest approved forecast dated on or before the as-at date supplies a project's uncommitted estimate (none gives 0, stated on screen).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| project_id | INTEGER | NO | NULL | FK to projects.id; indexed | The project forecast. |
| forecast_date | DATE | NO | NULL | indexed | Date of the forecast; an approved forecast counts for as-at dates on or after it. |
| commentary | VARCHAR(1000) | YES | NULL |  | Optional commentary, up to 1000 characters. |
| status | VARCHAR(20) | NO | 'pending_approval' | CHECK ck_project_forecasts_status_values, ck_project_forecasts_approved_has_snapshot, ck_project_forecasts_approved_has_approver, ck_project_forecasts_approver_only_when_approved, ck_project_forecasts_rejected_has_who_and_why, ck_project_forecasts_rejector_only_when_rejected; indexed | pending_approval, approved or rejected. Inserted only as pending_approval (trigger); approved needs an approver and a time; rejected needs who, when and why (CHECKs). An approved or rejected row is frozen and never deleted (triggers). |
| actual_minor | INTEGER | YES | NULL | CHECK ck_project_forecasts_approved_has_snapshot | Snapshot on approval: actual cost to date at the forecast date; NULL until approved. Functional-currency minor units. |
| committed_minor | INTEGER | YES | NULL | CHECK ck_project_forecasts_approved_has_snapshot, ck_project_forecasts_snapshot_non_negative | Snapshot on approval: open commitments at the forecast date, not negative (CHECK); NULL until approved. |
| uncommitted_minor | INTEGER | YES | NULL | CHECK ck_project_forecasts_approved_has_snapshot, ck_project_forecasts_snapshot_non_negative | Snapshot on approval: the uncommitted estimate (the sum of this forecast's lines), not negative (CHECK); NULL until approved. |
| eac_minor | INTEGER | YES | NULL | CHECK ck_project_forecasts_approved_has_snapshot | Snapshot on approval: the estimate at completion (actual plus committed plus uncommitted); NULL until approved. |
| revised_margin_minor | INTEGER | YES | NULL | CHECK ck_project_forecasts_approved_has_snapshot | Snapshot on approval: revised contract value less the estimate at completion, signed; NULL until approved. |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_project_forecasts_approver_not_preparer, ck_project_forecasts_rejector_not_preparer | User who prepared the forecast (needs `projects.forecasts.prepare` in the project's company). |
| prepared_at | DATETIME | NO | NULL |  | Time of preparation, UTC. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_project_forecasts_approver_not_preparer, ck_project_forecasts_approved_has_approver, ck_project_forecasts_approver_only_when_approved | User who approved it (needs `projects.finance.approve` in the project's company). CHECK: not the preparer; passes while NULL, so paired with `approved_has_approver` and `approver_only_when_approved`. |
| approved_at | DATETIME | YES | NULL | CHECK ck_project_forecasts_approved_has_approver, ck_project_forecasts_approver_only_when_approved | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_project_forecasts_rejector_not_preparer, ck_project_forecasts_rejected_has_who_and_why, ck_project_forecasts_rejector_only_when_rejected | User who rejected it. CHECK: not the preparer. |
| rejected_at | DATETIME | YES | NULL | CHECK ck_project_forecasts_rejected_has_who_and_why, ck_project_forecasts_rejector_only_when_rejected | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_project_forecasts_rejected_has_who_and_why, ck_project_forecasts_rejector_only_when_rejected | Reason given on rejection (the engine requires 5 to 500 characters); a CHECK requires it when the status is rejected. |

Constraints and indexes:

- PK `pk_project_forecasts` (id)
- FK `fk_project_forecasts_project_id_projects`: project_id references `projects (id)`
- FK `fk_project_forecasts_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_project_forecasts_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_project_forecasts_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- CHECK `ck_project_forecasts_status_values`: `status IN ('pending_approval', 'approved', 'rejected')`
- CHECK `ck_project_forecasts_approved_has_snapshot`: `status <> 'approved' OR (actual_minor IS NOT NULL AND committed_minor IS NOT NULL AND uncommitted_minor IS NOT NULL AND eac_minor IS NOT NULL AND revised_margin_minor IS NOT NULL)`
- CHECK `ck_project_forecasts_snapshot_non_negative`: `(committed_minor IS NULL OR committed_minor >= 0) AND (uncommitted_minor IS NULL OR uncommitted_minor >= 0)`
- CHECK `ck_project_forecasts_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_project_forecasts_rejector_not_preparer`: `rejected_by_user_id <> prepared_by_user_id`
- CHECK `ck_project_forecasts_approved_has_approver`: `status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)`
- CHECK `ck_project_forecasts_approver_only_when_approved`: `status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL)`
- CHECK `ck_project_forecasts_rejected_has_who_and_why`: `status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)`
- CHECK `ck_project_forecasts_rejector_only_when_rejected`: `status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)`
- INDEX `ix_project_forecasts_project_id_status` (project_id, status)
- INDEX `ix_project_forecasts_project_id_forecast_date` (project_id, forecast_date)
- Triggers: `trg_project_forecasts_decided_no_delete`, `trg_project_forecasts_decided_no_update`, `trg_project_forecasts_insert_pending` (see the Day 6 trigger list below)

---

## project_forecast_lines

One uncommitted estimate-to-complete line per cost category of a forecast (Day 6); contingency is allowed. One line per category (UNIQUE). Lines can be added, changed or deleted only while the parent forecast is `pending_approval` (three triggers).

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| forecast_id | INTEGER | NO | NULL | FK to project_forecasts.id; in UNIQUE uq_project_forecast_lines_forecast_id_category | Parent forecast; UNIQUE with the category. |
| category | VARCHAR(25) | NO | NULL | in UNIQUE uq_project_forecast_lines_forecast_id_category; CHECK ck_project_forecast_lines_category_values | Cost category (CHECK list, contingency included), unique within the forecast. |
| uncommitted_minor | INTEGER | NO | NULL | CHECK ck_project_forecast_lines_uncommitted_non_negative | Estimated cost not yet ordered for the category, functional-currency minor units, not negative (CHECK). |

Constraints and indexes:

- PK `pk_project_forecast_lines` (id)
- FK `fk_project_forecast_lines_forecast_id_project_forecasts`: forecast_id references `project_forecasts (id)`
- UNIQUE `uq_project_forecast_lines_forecast_id_category` (forecast_id, category)
- CHECK `ck_project_forecast_lines_category_values`: `category IN ('materials', 'subcontract', 'labour', 'plant_and_preliminaries', 'other', 'contingency')`
- CHECK `ck_project_forecast_lines_uncommitted_non_negative`: `uncommitted_minor >= 0`
- Triggers: `trg_project_forecast_lines_delete_while_pending`, `trg_project_forecast_lines_insert_while_pending`, `trg_project_forecast_lines_update_while_pending` (see the Day 6 trigger list below)

---

## work_in_progress

A work-in-progress valuation (Day 6): a stored snapshot of a project's revenue figures at a period end, illustrative cost-to-cost percentage of completion (not a full IFRS 15 implementation). Prepared with `projects.wip.prepare` for an open or closed period of the project's company and approved by a different user; one live valuation per project and period (partial unique index). The period must belong to the project's company and contain the valuation date (trigger). `journal_id` is always NULL on Day 6: no WIP journal is posted. An approved valuation is frozen.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| project_id | INTEGER | NO | NULL | FK to projects.id; partial unique index; indexed | The project valued; one live valuation per project and period. |
| period_id | INTEGER | NO | NULL | FK to financial_periods.id; partial unique index; indexed | The financial period valued (open or closed, engine rule); must belong to the project's company and contain the valuation date (trigger). |
| valuation_date | DATE | NO | NULL |  | The period end date at which the figures were computed. |
| contract_value_minor | INTEGER | NO | NULL | CHECK ck_work_in_progress_amounts_non_negative | Revised contract value at the valuation date, functional-currency minor units, not negative (CHECK). |
| actual_minor | INTEGER | NO | NULL | CHECK ck_work_in_progress_amounts_non_negative | Actual cost to date at the valuation date, not negative (CHECK). |
| eac_minor | INTEGER | NO | NULL | CHECK ck_work_in_progress_amounts_non_negative | Estimate at completion at the valuation date, not negative (CHECK); a zero estimate is refused by the engine (`wip_not_computable`). |
| percent_complete | VARCHAR(6) | YES | NULL | CHECK ck_work_in_progress_percent_complete_format | Cost-to-cost percentage actual / estimate at completion, capped at 100, as text with two decimals (`HALF_UP` from the exact fraction); format CHECK. |
| earned_revenue_minor | INTEGER | NO | NULL | CHECK ck_work_in_progress_amounts_non_negative, ck_work_in_progress_position_equals_earned_less_billed | Earned revenue = `HALF_UP(contract value x actual / estimate at completion)`, not negative (CHECK). |
| billed_minor | INTEGER | NO | NULL | CHECK ck_work_in_progress_amounts_non_negative, ck_work_in_progress_position_equals_earned_less_billed | Billed to date at the valuation date, not negative (CHECK). |
| contract_position_minor | INTEGER | NO | NULL | CHECK ck_work_in_progress_position_equals_earned_less_billed | Earned less billed, signed: above zero is a contract asset (under-billed), below zero a contract liability (over-billed). CHECK equals earned less billed. |
| onerous_provision_minor | INTEGER | NO | NULL | CHECK ck_work_in_progress_amounts_non_negative | Display figure max(0, estimate at completion less contract value), not negative (CHECK). Not posted. |
| status | VARCHAR(20) | NO | 'pending_approval' | CHECK ck_work_in_progress_status_values, ck_work_in_progress_approved_has_approver, ck_work_in_progress_approver_only_when_approved, ck_work_in_progress_rejected_has_who_and_why, ck_work_in_progress_rejector_only_when_rejected; indexed | pending_approval, approved or rejected. Inserted only as pending_approval (trigger); approved needs an approver and a time; rejected needs who, when and why (CHECKs). An approved or rejected row is frozen and never deleted (triggers). |
| journal_id | INTEGER | YES | NULL | FK to journal_headers.id | Always NULL on Day 6: a valuation posts no journal. The column exists for a later day. |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_work_in_progress_approver_not_preparer, ck_work_in_progress_rejector_not_preparer | User who prepared the valuation (needs `projects.wip.prepare` in the project's company). |
| prepared_at | DATETIME | NO | NULL |  | Time of preparation, UTC. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_work_in_progress_approver_not_preparer, ck_work_in_progress_approved_has_approver, ck_work_in_progress_approver_only_when_approved | User who approved it (needs `projects.finance.approve` in the project's company). CHECK: not the preparer; passes while NULL, so paired with `approved_has_approver` and `approver_only_when_approved`. |
| approved_at | DATETIME | YES | NULL | CHECK ck_work_in_progress_approved_has_approver, ck_work_in_progress_approver_only_when_approved | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_work_in_progress_rejector_not_preparer, ck_work_in_progress_rejected_has_who_and_why, ck_work_in_progress_rejector_only_when_rejected | User who rejected it. CHECK: not the preparer. |
| rejected_at | DATETIME | YES | NULL | CHECK ck_work_in_progress_rejected_has_who_and_why, ck_work_in_progress_rejector_only_when_rejected | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_work_in_progress_rejected_has_who_and_why, ck_work_in_progress_rejector_only_when_rejected | Reason given on rejection (the engine requires 5 to 500 characters); a CHECK requires it when the status is rejected. |

Constraints and indexes:

- PK `pk_work_in_progress` (id)
- FK `fk_work_in_progress_project_id_projects`: project_id references `projects (id)`
- FK `fk_work_in_progress_period_id_financial_periods`: period_id references `financial_periods (id)`
- FK `fk_work_in_progress_journal_id_journal_headers`: journal_id references `journal_headers (id)`
- FK `fk_work_in_progress_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_work_in_progress_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_work_in_progress_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- CHECK `ck_work_in_progress_status_values`: `status IN ('pending_approval', 'approved', 'rejected')`
- CHECK `ck_work_in_progress_amounts_non_negative`: `contract_value_minor >= 0 AND actual_minor >= 0 AND eac_minor >= 0 AND earned_revenue_minor >= 0 AND billed_minor >= 0 AND onerous_provision_minor >= 0`
- CHECK `ck_work_in_progress_percent_complete_format`: `percent_complete IS NULL OR (percent_complete GLOB '[0-9]*' AND percent_complete NOT GLOB '*[^0-9.]*' AND percent_complete NOT GLOB '*.*.*' AND percent_complete GLOB '*[0-9].[0-9][0-9]' AND CAST(percent_complete AS REAL) >= 0 AND CAST(percent_complete AS REAL) <= 100)`
- CHECK `ck_work_in_progress_position_equals_earned_less_billed`: `contract_position_minor = earned_revenue_minor - billed_minor`
- CHECK `ck_work_in_progress_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_work_in_progress_rejector_not_preparer`: `rejected_by_user_id <> prepared_by_user_id`
- CHECK `ck_work_in_progress_approved_has_approver`: `status <> 'approved' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)`
- CHECK `ck_work_in_progress_approver_only_when_approved`: `status = 'approved' OR (approved_by_user_id IS NULL AND approved_at IS NULL)`
- CHECK `ck_work_in_progress_rejected_has_who_and_why`: `status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)`
- CHECK `ck_work_in_progress_rejector_only_when_rejected`: `status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)`
- UNIQUE partial INDEX `uq_work_in_progress_project_id_period_id_live` (project_id, period_id) WHERE `status <> 'rejected'`
- INDEX `ix_work_in_progress_project_id_status` (project_id, status)
- INDEX `ix_work_in_progress_period_id` (period_id)
- Triggers: `trg_work_in_progress_decided_no_delete`, `trg_work_in_progress_decided_no_update`, `trg_work_in_progress_insert_pending`, `trg_work_in_progress_period_matches_project` (see the Day 6 trigger list below)

---

## project_retention

A release of customer retention on a certificate (Day 6): practical completion (tranche 1, `HALF_UP(held x release-1 share)`) or making good defects (the whole remainder). Prepared with `projects.retention.prepare` and approved by a different user with `projects.finance.approve`. Approval creates and posts a customer invoice of kind `retention_release` (source `ar_invoice`; Dr 1100 / Cr 1110) and sets the release `posted` with that invoice; a trigger posts it only against its approved release invoice (same number, date, customer, project, company and gross). One live release per contract and certificate type (partial unique index). A posted or rejected release is frozen.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| contract_id | INTEGER | NO | NULL | FK to contracts.id; partial unique index | The contract; one live release per certificate type. |
| project_id | INTEGER | NO | NULL | FK to projects.id; indexed | The contract's project (checked against the contract by trigger). |
| customer_id | INTEGER | NO | NULL | FK to customers.id; indexed | The contract's customer (checked against the contract by trigger). |
| certificate_type | VARCHAR(25) | NO | NULL | CHECK ck_project_retention_certificate_type; partial unique index | `practical_completion` or `making_good_defects` (CHECK). |
| certificate_number | VARCHAR(50) | NO | NULL | CHECK ck_project_retention_certificate_not_blank | The certificate number, not blank (CHECK). |
| certificate_date | DATE | NO | NULL |  | Certificate date; equals the release invoice date and the GL date of its journal. |
| held_before_minor | INTEGER | NO | NULL | CHECK ck_project_retention_release_within_held | Retention held at the certificate date when prepared, functional-currency minor units; approval recomputes it and refuses a change (`retention_stale`). Not less than the release (CHECK). |
| release_minor | INTEGER | NO | NULL | CHECK ck_project_retention_release_positive, ck_project_retention_release_within_held | Amount released, greater than zero (CHECK) and not above the held amount. |
| release_invoice_number | VARCHAR(30) | NO | NULL | CHECK ck_project_retention_invoice_not_blank; partial unique index | Manual number of the release invoice (Day 3 `INV` rules), not blank (CHECK); unique among live releases (partial unique index). |
| customer_invoice_id | INTEGER | YES | NULL | FK to customer_invoices.id; UNIQUE; CHECK ck_project_retention_posted_has_invoice | The posted `retention_release` customer invoice; NULL until approved; UNIQUE; required when posted (CHECK). |
| status | VARCHAR(20) | NO | 'pending_approval' | CHECK ck_project_retention_status_values, ck_project_retention_posted_has_invoice, ck_project_retention_posted_has_approver, ck_project_retention_approver_only_when_posted, ck_project_retention_rejected_has_who_and_why, ck_project_retention_rejector_only_when_rejected; indexed | pending_approval, posted or rejected. Inserted only as pending_approval (trigger); posted needs an approver and the release invoice (CHECKs and trigger); rejected needs who, when and why. A posted or rejected row is frozen and never deleted (triggers). |
| prepared_by_user_id | INTEGER | NO | NULL | FK to users.id; CHECK ck_project_retention_approver_not_preparer, ck_project_retention_rejector_not_preparer | User who prepared the retention release (needs `projects.retention.prepare` in the project's company). |
| prepared_at | DATETIME | NO | NULL |  | Time of preparation, UTC. |
| approved_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_project_retention_approver_not_preparer, ck_project_retention_posted_has_approver, ck_project_retention_approver_only_when_posted | User who approved and posted it (needs `projects.finance.approve` in the project's company). CHECK: not the preparer; passes while NULL, so paired with `posted_has_approver` and `approver_only_when_posted`. |
| approved_at | DATETIME | YES | NULL | CHECK ck_project_retention_posted_has_approver, ck_project_retention_approver_only_when_posted | Time of approval, UTC. |
| rejected_by_user_id | INTEGER | YES | NULL | FK to users.id; CHECK ck_project_retention_rejector_not_preparer, ck_project_retention_rejected_has_who_and_why, ck_project_retention_rejector_only_when_rejected | User who rejected it. CHECK: not the preparer. |
| rejected_at | DATETIME | YES | NULL | CHECK ck_project_retention_rejected_has_who_and_why, ck_project_retention_rejector_only_when_rejected | Time of rejection, UTC. |
| rejection_reason | VARCHAR(500) | YES | NULL | CHECK ck_project_retention_rejected_has_who_and_why, ck_project_retention_rejector_only_when_rejected | Reason given on rejection (the engine requires 5 to 500 characters); a CHECK requires it when the status is rejected. |

Constraints and indexes:

- PK `pk_project_retention` (id)
- FK `fk_project_retention_contract_id_contracts`: contract_id references `contracts (id)`
- FK `fk_project_retention_project_id_projects`: project_id references `projects (id)`
- FK `fk_project_retention_customer_id_customers`: customer_id references `customers (id)`
- FK `fk_project_retention_customer_invoice_id_customer_invoices`: customer_invoice_id references `customer_invoices (id)`
- FK `fk_project_retention_prepared_by_user_id_users`: prepared_by_user_id references `users (id)`
- FK `fk_project_retention_approved_by_user_id_users`: approved_by_user_id references `users (id)`
- FK `fk_project_retention_rejected_by_user_id_users`: rejected_by_user_id references `users (id)`
- UNIQUE `uq_project_retention_customer_invoice_id` (customer_invoice_id)
- CHECK `ck_project_retention_certificate_type`: `certificate_type IN ('practical_completion', 'making_good_defects')`
- CHECK `ck_project_retention_status_values`: `status IN ('pending_approval', 'posted', 'rejected')`
- CHECK `ck_project_retention_certificate_not_blank`: `length(trim(certificate_number)) > 0`
- CHECK `ck_project_retention_invoice_not_blank`: `length(trim(release_invoice_number)) > 0`
- CHECK `ck_project_retention_release_positive`: `release_minor > 0`
- CHECK `ck_project_retention_release_within_held`: `held_before_minor >= release_minor`
- CHECK `ck_project_retention_posted_has_invoice`: `status <> 'posted' OR customer_invoice_id IS NOT NULL`
- CHECK `ck_project_retention_approver_not_preparer`: `approved_by_user_id <> prepared_by_user_id`
- CHECK `ck_project_retention_rejector_not_preparer`: `rejected_by_user_id <> prepared_by_user_id`
- CHECK `ck_project_retention_posted_has_approver`: `status <> 'posted' OR (approved_by_user_id IS NOT NULL AND approved_at IS NOT NULL)`
- CHECK `ck_project_retention_approver_only_when_posted`: `status = 'posted' OR (approved_by_user_id IS NULL AND approved_at IS NULL)`
- CHECK `ck_project_retention_rejected_has_who_and_why`: `status <> 'rejected' OR (rejected_by_user_id IS NOT NULL AND rejected_at IS NOT NULL AND rejection_reason IS NOT NULL)`
- CHECK `ck_project_retention_rejector_only_when_rejected`: `status = 'rejected' OR (rejected_by_user_id IS NULL AND rejected_at IS NULL AND rejection_reason IS NULL)`
- UNIQUE partial INDEX `uq_project_retention_release_invoice_number_live` (release_invoice_number) WHERE `status <> 'rejected'`
- UNIQUE partial INDEX `uq_project_retention_contract_id_certificate_type_live` (contract_id, certificate_type) WHERE `status <> 'rejected'`
- INDEX `ix_project_retention_project_id_status` (project_id, status)
- INDEX `ix_project_retention_customer_id` (customer_id)
- Triggers: `trg_project_retention_contract_matches`, `trg_project_retention_decided_no_delete`, `trg_project_retention_decided_no_update`, `trg_project_retention_insert_pending`, `trg_project_retention_posted_needs_release_invoice` (see the Day 6 trigger list below)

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

Four SQLite triggers added by `0003_day3_ap_ar_contractors` (closing Day 2 backlog B2-P1-3). The seven Day 2 triggers listed above are recreated unchanged after the ledger tables are rebuilt, so `journal_headers`, `journal_lines` and `ledger_entries` carry 11 triggers at head. Revision 0004 drops and recreates all 11; ten are unchanged and `trg_ledger_entries_match_line` also ties `bank_ref`. Each is `BEFORE` the event and ends in `RAISE(ABORT, ...)`.

| Trigger | Table and event | Fires when | Message | What it prevents |
|---|---|---|---|---|
| `trg_journal_headers_insert_draft_only` | `journal_headers`, INSERT | the new header's status is not `draft` | `a journal header can only be inserted as a draft` | Inserting a journal header that is already approved, posted or rejected (workflow bypass). |
| `trg_journal_headers_workflow_columns_only` | `journal_headers`, UPDATE | the old status is `pending_approval` or `approved` and any column other than the workflow columns changes (status, approved/posted/rejected by and at, rejection source and reasons, updated_at) | `a submitted journal can only change its workflow columns` | Editing the content (date, description, totals, reference, source and so on) of a submitted or approved journal. |
| `trg_journal_headers_status_transitions` | `journal_headers`, UPDATE | the status changes to anything other than draft to pending_approval or rejected, pending_approval to approved or rejected, approved to posted | `illegal journal status transition` | Illegal jumps such as draft to posted, or posted back to approved. |
| `trg_ledger_entries_match_line` | `ledger_entries`, INSERT | the new entry does not equal a line of its journal: journal approved, same line, company, GL date, period, account, `bank_ref` (NULL-safe, added by 0004), side and functional amount | `a ledger entry must equal a line of an approved journal` | Writing a ledger entry that is not a copy of a line of an approved journal. The engine inserts entries before it sets `posted`. |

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

## Day 4 triggers: banking and reconciliation

Eighteen SQLite triggers created in the banking section of `0004_day4_banking_reconciliation` by raw SQL (`_banking_triggers()`), dropped by its `downgrade` (which first refuses if any Day 4 banking table holds rows). They apply to every writer, including the seed and raw SQL. Each is `BEFORE` the event and ends in `RAISE(ABORT, ...)`. Counts by group: a closed reconciliation freezes its matches, exceptions, adjustments and match items (four tables, three triggers each) 12; the closed session row itself 2; bank transactions immutable except status, and never deleted 2; an approved or posted adjustment needs its journal 2. Total 18. The eleven ledger triggers (Day 2 and Day 3) are recreated by 0004 and listed above; only `trg_ledger_entries_match_line` changed (it also ties `bank_ref`).

| Trigger | Table and event | Fires when | Message | What it prevents |
|---|---|---|---|---|
| `trg_bank_transactions_immutable` | `bank_transactions`, UPDATE | any column other than `status` changes (NULL-safe comparison) | `bank transactions are immutable except their status` | Altering an imported statement row; only its matched or unmatched status moves. |
| `trg_bank_transactions_no_delete` | `bank_transactions`, DELETE | always | `bank transactions cannot be deleted` | Deleting an imported statement row. |
| `trg_rec_adjustments_closed_delete` | `reconciliation_adjustments`, DELETE | the row's session is `closed` | `the reconciliation session is closed: its adjustments are frozen` | Deleting adjustments of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_adjustments_closed_insert` | `reconciliation_adjustments`, INSERT | the row's session is `closed` | `the reconciliation session is closed: its adjustments are frozen` | Adding adjustments of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_adjustments_closed_update` | `reconciliation_adjustments`, UPDATE | the row's session is `closed` (old or new parent) | `the reconciliation session is closed: its adjustments are frozen` | Changing adjustments of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_adjustments_posted_needs_journal_insert` | `reconciliation_adjustments`, INSERT | `journal_id` is NULL and the status is `posted` or an approver is set | `an approved or posted adjustment needs its journal` | Inserting an approved or posted adjustment that has no journal. |
| `trg_rec_adjustments_posted_needs_journal_update` | `reconciliation_adjustments`, UPDATE | `journal_id` is NULL and the status is `posted` or an approver is set | `an approved or posted adjustment needs its journal` | Approving or posting an adjustment without its journal. |
| `trg_rec_exceptions_closed_delete` | `reconciliation_exceptions`, DELETE | the row's session is `closed` | `the reconciliation session is closed: its exceptions are frozen` | Deleting exceptions of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_exceptions_closed_insert` | `reconciliation_exceptions`, INSERT | the row's session is `closed` | `the reconciliation session is closed: its exceptions are frozen` | Adding exceptions of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_exceptions_closed_update` | `reconciliation_exceptions`, UPDATE | the row's session is `closed` (old or new parent) | `the reconciliation session is closed: its exceptions are frozen` | Changing exceptions of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_match_items_closed_delete` | `reconciliation_match_items`, DELETE | the match's session is `closed` | `the reconciliation session is closed: its match items are frozen` | Deleting match items of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_match_items_closed_insert` | `reconciliation_match_items`, INSERT | the match's session is `closed` | `the reconciliation session is closed: its match items are frozen` | Adding match items of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_match_items_closed_update` | `reconciliation_match_items`, UPDATE | the match's session is `closed` (old or new parent) | `the reconciliation session is closed: its match items are frozen` | Changing match items of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_matches_closed_delete` | `reconciliation_matches`, DELETE | the row's session is `closed` | `the reconciliation session is closed: its matches are frozen` | Deleting matches of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_matches_closed_insert` | `reconciliation_matches`, INSERT | the row's session is `closed` | `the reconciliation session is closed: its matches are frozen` | Adding matches of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_matches_closed_update` | `reconciliation_matches`, UPDATE | the row's session is `closed` (old or new parent) | `the reconciliation session is closed: its matches are frozen` | Changing matches of a signed-off reconciliation; the sign-off freezes them. |
| `trg_rec_sessions_closed_no_delete` | `reconciliation_sessions`, DELETE | the old row's status is `closed` | `a closed reconciliation session cannot be deleted` | Deleting a signed-off reconciliation session. |
| `trg_rec_sessions_closed_no_update` | `reconciliation_sessions`, UPDATE | the old row's status is `closed` | `a closed reconciliation session (and its snapshot figures) cannot be changed` | Any change to a closed session, its snapshot figures and sign-off columns included. |

---

## Day 5 triggers: FX and treasury

Twenty-nine SQLite triggers created or recreated by `0005_day5_fx_treasury` by raw SQL (`_rate_triggers()`, `_settlement_triggers()` and `_new_triggers()`), dropped by its `downgrade`. They apply to every writer, including the seed and raw SQL. Each is `BEFORE` the event and ends in `RAISE(ABORT, ...)`. Counts by group: insert-only exchange rates 2; bank account tied to the company and to `bank_account_code` on payment batches and customer receipts 4; revaluations 5; revaluation lines 3; contracts 1; contract milestones 4; FX transactions 5; intercompany records 5. Total 29. The other 103 triggers are carried over unchanged: 0005 rebuilds `journal_headers`, `exchange_rates`, `payment_batches` and `customer_receipts`, and recreates every existing trigger on them verbatim except `trg_payment_batches_released_frozen` and `trg_customer_receipts_approved_frozen`, which now also refuse a change to `bank_account_id`. The two exchange-rate triggers are the only bypass of the insert-only rule: a caller that must clear or correct the table (the seed's reset, a test) drops them first and recreates them afterwards with the statements in `_rate_triggers()`. The two settlement bank-account triggers contain two checks each, so their message cell shows both messages separated by ` / `.

| Trigger | Table and event | Fires when | Message | What it prevents |
|---|---|---|---|---|
| `trg_contract_milestones_link_insert` | `contract_milestones`, INSERT | an invoice is given and it is not an approved invoice of the contract's company, customer and currency with a gross amount equal to the milestone amount | `a milestone links an approved invoice of the contract company, customer and currency with the same gross amount` | A milestone created already linked to a mismatching invoice. |
| `trg_contract_milestones_link_set_once` | `contract_milestones`, UPDATE | the old row has an invoice and the invoice, the linking user or time, the amount or the contract changes | `a milestone invoice link is set once and cannot be changed` | Changing or removing a link once set, or changing a linked milestone's amount. |
| `trg_contract_milestones_link_update` | `contract_milestones`, UPDATE | the invoice changes to a non-NULL value that is not an approved invoice of the contract's company, customer and currency with a gross amount equal to the milestone amount | `a milestone links an approved invoice of the contract company, customer and currency with the same gross amount` | Linking a milestone to an unapproved, foreign, other-currency or different-amount invoice. |
| `trg_contract_milestones_linked_no_delete` | `contract_milestones`, DELETE | the old row has an invoice | `a linked milestone cannot be deleted` | Deleting a linked milestone. |
| `trg_contracts_party_insert` | `contracts`, INSERT | the customer or the project is not in the contract's company | `the customer and the project must belong to the contract company` | A contract whose customer or project belongs to another company. |
| `trg_customer_receipts_bank_account_insert` | `customer_receipts`, INSERT | the bank account is not an account of the receipt's company, or `bank_account_code` is not the GL code of the bank account | `the bank account must belong to the receipt company / bank_account_code must be the GL code of the bank account` | A receipt into another company's bank account, or with a code that disagrees with its bank account. |
| `trg_customer_receipts_bank_account_update` | `customer_receipts`, UPDATE | as on insert | `the bank account must belong to the receipt company / bank_account_code must be the GL code of the bank account` | The same, on update. |
| `trg_exchange_rates_no_delete` | `exchange_rates`, DELETE | always | `exchange rates are insert-only: delete refused` | Deleting a rate. The seed's reset and the tests drop and recreate these two triggers (the only bypass). |
| `trg_exchange_rates_no_update` | `exchange_rates`, UPDATE | always | `exchange rates are insert-only: update refused` | Editing a rate. Rates are insert-only: a wrong rate is never corrected in place. |
| `trg_fx_revaluation_lines_insert_while_proposed` | `fx_revaluation_lines`, INSERT | the parent revaluation is not `proposed` | `revaluation lines can only be added while the revaluation is proposed` | Adding items to a posted or rejected revaluation. |
| `trg_fx_revaluation_lines_no_delete` | `fx_revaluation_lines`, DELETE | always | `revaluation lines are insert-only: delete refused` | Deleting a revalued item. |
| `trg_fx_revaluation_lines_no_update` | `fx_revaluation_lines`, UPDATE | always | `revaluation lines are insert-only: update refused` | Changing a revalued item. |
| `trg_fx_revaluations_final_no_update` | `fx_revaluations`, UPDATE | the old status is `posted` or `rejected` | `a posted or rejected revaluation cannot be changed` | Any change to a posted or rejected revaluation. |
| `trg_fx_revaluations_insert_proposed` | `fx_revaluations`, INSERT | the new row's status is not `proposed` | `a revaluation can only be inserted as proposed` | Creating a revaluation that is already posted or rejected (workflow bypass). |
| `trg_fx_revaluations_journal_matches` | `fx_revaluations`, INSERT | the journal is not an `fx_revaluation` journal of the same company, period and GL date as the revaluation date | `the journal must be an fx_revaluation journal of the same company, period and date` | A revaluation tied to a journal of another company, period, date or source. |
| `trg_fx_revaluations_no_delete` | `fx_revaluations`, DELETE | always | `revaluations cannot be deleted` | Deleting a revaluation. |
| `trg_fx_revaluations_posted_needs_posted_journal` | `fx_revaluations`, UPDATE | the new status is `posted` and the journal's status is not `posted` | `a revaluation can only be posted when its journal is posted` | Marking a revaluation posted while its journal is not posted. |
| `trg_fx_transactions_bank_accounts_insert` | `fx_transactions`, INSERT | either bank account is not in the transaction's company or its currency differs from the stated sell or buy currency | `both bank accounts must belong to the company and match the sell and buy currencies` | A conversion between accounts of another company, or whose currencies are not the accounts' currencies. |
| `trg_fx_transactions_final_no_update` | `fx_transactions`, UPDATE | the old status is `posted` or `rejected` | `a posted or rejected FX transaction cannot be changed` | Any change to a posted or rejected FX transaction. |
| `trg_fx_transactions_insert_pending` | `fx_transactions`, INSERT | the new row's status is not `pending_approval` | `an FX transaction can only be inserted as pending_approval` | Creating an FX transaction that is already posted or rejected (workflow bypass). |
| `trg_fx_transactions_no_delete` | `fx_transactions`, DELETE | always | `FX transactions cannot be deleted` | Deleting an FX transaction. |
| `trg_fx_transactions_posted_needs_posted_journal` | `fx_transactions`, UPDATE | the new status is `posted` and the journal's status is not `posted` | `an FX transaction can only be posted when its journal is posted` | Marking an FX transaction posted while its journal is not posted. |
| `trg_intercompany_bank_accounts_insert` | `intercompany_transactions`, INSERT | either bank account is not in its own company or is not in the transaction currency | `each bank account must belong to its company and be in the transaction currency` | A transfer whose accounts belong to the wrong company or are in another currency. |
| `trg_intercompany_final_no_update` | `intercompany_transactions`, UPDATE | the old status is `posted` or `rejected` | `a posted or rejected intercompany record cannot be changed` | Any change to a posted or rejected intercompany record. |
| `trg_intercompany_insert_pending` | `intercompany_transactions`, INSERT | the new row's status is not `pending_approval` | `an intercompany record can only be inserted as pending_approval` | Creating an intercompany record that is already posted or rejected (workflow bypass). |
| `trg_intercompany_no_delete` | `intercompany_transactions`, DELETE | always | `intercompany records cannot be deleted` | Deleting an intercompany record. |
| `trg_intercompany_posted_needs_posted_journals` | `intercompany_transactions`, UPDATE | the new status is `posted` and either journal is not `posted` | `an intercompany record can only be posted when both journals are posted` | Marking an intercompany record posted while either journal is not posted. |
| `trg_payment_batches_bank_account_insert` | `payment_batches`, INSERT | the bank account is not an account of the batch's company, or `bank_account_code` is not the GL code of the bank account | `the bank account must belong to the payment batch company / bank_account_code must be the GL code of the bank account` | A payment batch settling into another company's bank account, or with a code that disagrees with its bank account. |
| `trg_payment_batches_bank_account_update` | `payment_batches`, UPDATE | as on insert | `the bank account must belong to the payment batch company / bank_account_code must be the GL code of the bank account` | The same, on update. |


---

## Day 6 triggers: project finance

Fifty SQLite triggers created by `0006_day6_project_finance` by raw SQL (`_workflow_triggers()` and `_rule_triggers()`), dropped by its `downgrade`. They apply to every writer, including the seed and raw SQL. Each is `BEFORE` the event and ends in `RAISE(ABORT, ...)`. Counts by group: records inserted pending, and decided records frozen and never deleted, 18 (three on each of the six workflow tables: budgets, take-ons, variations, forecasts, WIP valuations, retention releases); lines frozen once the parent is decided, 12 (insert, update and delete on budget lines, forecast lines, take-on costs and take-on revenue); budget total 1; take-on date in a closed period 2; take-on line carries the take-on's project 4; variation number 2 and variation contract 2; WIP period 1; retention release contract 1 and posted-needs-invoice 1; project client 2; release-invoice kind and shape 4 (`kind_fixed`, `release_shape`, and the two release-line triggers). Total 50. The other 132 triggers are carried over untouched: 0006 rebuilds no table on upgrade (it adds columns and tables only), so every Day 1 to Day 5 trigger is unchanged. The segregation-of-duties rules (approver and rejector differ from the preparer) are CHECK constraints on the tables, not triggers.

| Trigger | Table and event | Fires when | Message | What it prevents |
|---|---|---|---|---|
| `trg_customer_invoice_lines_release_insert` | `customer_invoice_lines`, INSERT | a line of a `retention_release` invoice is not line 1, not on account 1110, or not carrying the invoice's project | `a retention release invoice has one line, on account 1110, with its project` | A release invoice with a revenue line, a second line, or another project. |
| `trg_customer_invoice_lines_release_update` | `customer_invoice_lines`, UPDATE | as on insert, when a line is updated | `a retention release invoice has one line, on account 1110, with its project` | Changing a release invoice's line away from account 1110 or its project. |
| `trg_customer_invoices_kind_fixed` | `customer_invoices`, UPDATE | the invoice kind changes | `the invoice kind cannot be changed` | Turning a standard invoice into a release invoice, or the reverse. |
| `trg_customer_invoices_release_shape` | `customer_invoices`, INSERT | a `retention_release` invoice is inserted with retention or without a project | `a retention release invoice carries no retention and has a project` | A release invoice that holds retention or has no project. |
| `trg_project_budget_lines_delete_while_pending` | `project_budget_lines`, DELETE | the parent budget's status is not `pending_approval` | `budget lines can only be deleted while the parent record is pending_approval` | Budget lines deleted after the budget was approved or rejected. |
| `trg_project_budget_lines_insert_while_pending` | `project_budget_lines`, INSERT | the parent budget's status is not `pending_approval` | `budget lines can only be added while the parent record is pending_approval` | Budget lines added after the budget was approved or rejected. |
| `trg_project_budget_lines_update_while_pending` | `project_budget_lines`, UPDATE | the parent budget's status is not `pending_approval` (the old or the new parent on update) | `budget lines can only be changed while the parent record is pending_approval` | Budget lines changed after the budget was approved or rejected. |
| `trg_project_budgets_decided_no_delete` | `project_budgets`, DELETE | the old status is not `pending_approval` | `an approved or rejected budget cannot be deleted` | Deleting a decided budget. |
| `trg_project_budgets_decided_no_update` | `project_budgets`, UPDATE | the old status is not `pending_approval` (the budget is approved or rejected) | `an approved or rejected budget cannot be changed` | Any change to a decided budget; the decision is made by the one UPDATE that moves it out of `pending_approval`. |
| `trg_project_budgets_insert_pending` | `project_budgets`, INSERT | the new row's status is not `pending_approval` | `a budget can only be inserted as pending_approval` | Creating a budget that is already approved or rejected (workflow bypass). |
| `trg_project_budgets_total_matches_lines` | `project_budgets`, UPDATE | a pending budget becomes approved and `total_minor` differs from the sum of its lines | `the budget total must equal the sum of its lines when it is approved` | Approving a budget whose total is not the sum of its lines. |
| `trg_project_costs_delete_while_pending` | `project_costs`, DELETE | the parent take-on's status is not `pending_approval` | `take-on costs can only be deleted while the parent record is pending_approval` | Take-on costs deleted after the take-on was approved or rejected. |
| `trg_project_costs_insert_while_pending` | `project_costs`, INSERT | the parent take-on's status is not `pending_approval` | `take-on costs can only be added while the parent record is pending_approval` | Take-on costs added after the take-on was approved or rejected. |
| `trg_project_costs_project_insert` | `project_costs`, INSERT | the row's project is not the project of its take-on | `a take-on line must carry the project of its take-on` | A cost row that carries another project than its take-on. |
| `trg_project_costs_project_update` | `project_costs`, UPDATE | as on insert, when the row is updated | `a take-on line must carry the project of its take-on` | Re-pointing a cost row at another project. |
| `trg_project_costs_update_while_pending` | `project_costs`, UPDATE | the parent take-on's status is not `pending_approval` (the old or the new parent on update) | `take-on costs can only be changed while the parent record is pending_approval` | Take-on costs changed after the take-on was approved or rejected. |
| `trg_project_forecast_lines_delete_while_pending` | `project_forecast_lines`, DELETE | the parent forecast's status is not `pending_approval` | `forecast lines can only be deleted while the parent record is pending_approval` | Forecast lines deleted after the forecast was approved or rejected. |
| `trg_project_forecast_lines_insert_while_pending` | `project_forecast_lines`, INSERT | the parent forecast's status is not `pending_approval` | `forecast lines can only be added while the parent record is pending_approval` | Forecast lines added after the forecast was approved or rejected. |
| `trg_project_forecast_lines_update_while_pending` | `project_forecast_lines`, UPDATE | the parent forecast's status is not `pending_approval` (the old or the new parent on update) | `forecast lines can only be changed while the parent record is pending_approval` | Forecast lines changed after the forecast was approved or rejected. |
| `trg_project_forecasts_decided_no_delete` | `project_forecasts`, DELETE | the old status is not `pending_approval` | `an approved or rejected forecast cannot be deleted` | Deleting a decided forecast. |
| `trg_project_forecasts_decided_no_update` | `project_forecasts`, UPDATE | the old status is not `pending_approval` (the forecast is approved or rejected) | `an approved or rejected forecast cannot be changed` | Any change to a decided forecast; the decision is made by the one UPDATE that moves it out of `pending_approval`. |
| `trg_project_forecasts_insert_pending` | `project_forecasts`, INSERT | the new row's status is not `pending_approval` | `a forecast can only be inserted as pending_approval` | Creating a forecast that is already approved or rejected (workflow bypass). |
| `trg_project_retention_contract_matches` | `project_retention`, INSERT | the contract's customer or project differs from the release's customer or project | `a retention release must carry the customer and project of its contract` | A release carrying another customer or project than its contract. |
| `trg_project_retention_decided_no_delete` | `project_retention`, DELETE | the old status is not `pending_approval` | `a posted or rejected retention release cannot be deleted` | Deleting a decided retention release. |
| `trg_project_retention_decided_no_update` | `project_retention`, UPDATE | the old status is not `pending_approval` (the retention release is posted or rejected) | `a posted or rejected retention release cannot be changed` | Any change to a decided retention release; the decision is made by the one UPDATE that moves it out of `pending_approval`. |
| `trg_project_retention_insert_pending` | `project_retention`, INSERT | the new row's status is not `pending_approval` | `a retention release can only be inserted as pending_approval` | Creating a retention release that is already posted or rejected (workflow bypass). |
| `trg_project_retention_posted_needs_release_invoice` | `project_retention`, UPDATE | the new status is `posted` and there is no approved `retention_release` invoice of the contract's company with the release's customer, project, gross amount, number and date | `a retention release is posted only against its approved release invoice` | Marking a release posted without its matching approved release invoice. |
| `trg_project_revenue_delete_while_pending` | `project_revenue`, DELETE | the parent take-on's status is not `pending_approval` | `take-on revenue lines can only be deleted while the parent record is pending_approval` | Take-on revenue lines deleted after the take-on was approved or rejected. |
| `trg_project_revenue_insert_while_pending` | `project_revenue`, INSERT | the parent take-on's status is not `pending_approval` | `take-on revenue lines can only be added while the parent record is pending_approval` | Take-on revenue lines added after the take-on was approved or rejected. |
| `trg_project_revenue_project_insert` | `project_revenue`, INSERT | the row's project is not the project of its take-on | `a take-on line must carry the project of its take-on` | A billed row that carries another project than its take-on. |
| `trg_project_revenue_project_update` | `project_revenue`, UPDATE | as on insert, when the row is updated | `a take-on line must carry the project of its take-on` | Re-pointing a billed row at another project. |
| `trg_project_revenue_update_while_pending` | `project_revenue`, UPDATE | the parent take-on's status is not `pending_approval` (the old or the new parent on update) | `take-on revenue lines can only be changed while the parent record is pending_approval` | Take-on revenue lines changed after the take-on was approved or rejected. |
| `trg_project_take_ons_closed_period_insert` | `project_take_ons`, INSERT | the take-on date is not in a closed financial period of the project's company | `a take-on must be dated in a closed period of the project company` | A take-on dated in an open, future or non-existent period. |
| `trg_project_take_ons_closed_period_update` | `project_take_ons`, UPDATE | the date or the project changes and the new date is not in a closed period of the project's company | `a take-on must be dated in a closed period of the project company` | Moving a pending take-on into an open period. |
| `trg_project_take_ons_decided_no_delete` | `project_take_ons`, DELETE | the old status is not `pending_approval` | `an approved or rejected take-on cannot be deleted` | Deleting a decided take-on. |
| `trg_project_take_ons_decided_no_update` | `project_take_ons`, UPDATE | the old status is not `pending_approval` (the take-on is approved or rejected) | `an approved or rejected take-on cannot be changed` | Any change to a decided take-on; the decision is made by the one UPDATE that moves it out of `pending_approval`. |
| `trg_project_take_ons_insert_pending` | `project_take_ons`, INSERT | the new row's status is not `pending_approval` | `a take-on can only be inserted as pending_approval` | Creating a take-on that is already approved or rejected (workflow bypass). |
| `trg_project_variations_contract_matches_project_insert` | `project_variations`, INSERT | a contract is given and it is not a contract of the variation's project | `the variation contract must belong to the variation project` | A variation against another project's contract. |
| `trg_project_variations_contract_matches_project_update` | `project_variations`, UPDATE | as on insert, when the row is updated | `the variation contract must belong to the variation project` | Re-pointing a variation at another project's contract. |
| `trg_project_variations_decided_no_delete` | `project_variations`, DELETE | the old status is not `pending_approval` | `an approved or rejected variation cannot be deleted` | Deleting a decided variation. |
| `trg_project_variations_decided_no_update` | `project_variations`, UPDATE | the old status is not `pending_approval` (the variation is approved or rejected) | `an approved or rejected variation cannot be changed` | Any change to a decided variation; the decision is made by the one UPDATE that moves it out of `pending_approval`. |
| `trg_project_variations_insert_pending` | `project_variations`, INSERT | the new row's status is not `pending_approval` | `a variation can only be inserted as pending_approval` | Creating a variation that is already approved or rejected (workflow bypass). |
| `trg_project_variations_number_matches_project_insert` | `project_variations`, INSERT | the number is not `VO-` + the project code + `-` + three characters | `the variation number must be VO-{project code}-{NNN} for the variation project` | A variation numbered for another project. |
| `trg_project_variations_number_matches_project_update` | `project_variations`, UPDATE | as on insert, when the row is updated | `the variation number must be VO-{project code}-{NNN} for the variation project` | Renumbering a variation for another project. |
| `trg_projects_client_insert` | `projects`, INSERT | a client customer is given and it is not a customer of the project's company | `the project client must be a customer of the project company` | A project whose client belongs to another company. |
| `trg_projects_client_update` | `projects`, UPDATE | as on insert, when the project is updated | `the project client must be a customer of the project company` | Pointing an existing project at another company's customer. |
| `trg_work_in_progress_decided_no_delete` | `work_in_progress`, DELETE | the old status is not `pending_approval` | `an approved or rejected WIP valuation cannot be deleted` | Deleting a decided WIP valuation. |
| `trg_work_in_progress_decided_no_update` | `work_in_progress`, UPDATE | the old status is not `pending_approval` (the WIP valuation is approved or rejected) | `an approved or rejected WIP valuation cannot be changed` | Any change to a decided WIP valuation; the decision is made by the one UPDATE that moves it out of `pending_approval`. |
| `trg_work_in_progress_insert_pending` | `work_in_progress`, INSERT | the new row's status is not `pending_approval` | `a WIP valuation can only be inserted as pending_approval` | Creating a WIP valuation that is already approved or rejected (workflow bypass). |
| `trg_work_in_progress_period_matches_project` | `work_in_progress`, INSERT | the period is not a period of the project's company, or the valuation date is outside the period | `the WIP period must belong to the project company and contain the valuation date` | A valuation of another company's period or a date outside its period. |

---

## alembic_version

Alembic's revision table. It stands in for `schema_migrations` named in the Day 1 plan. After `alembic upgrade head` it holds one row with `version_num` = `0006_day6_project_finance` (`0005_day5_fx_treasury` after revision 0005, `0004_day4_banking_reconciliation` after revision 0004, `0003_day3_ap_ar_contractors` after revision 0003, `0002_day2_general_ledger` after revision 0002, `0001_day1_foundation` after revision 0001 only). It is created by Alembic, not by revision 0001, so it is not in any migration's `upgrade()`.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| version_num | VARCHAR(32) | NO | NULL | PK (`alembic_version_pkc`) | Current revision identifier. |

Constraints and indexes:

- PK `alembic_version_pkc` (version_num)
