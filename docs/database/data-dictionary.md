# Data dictionary (migration 0001_day1_foundation)

Source: `backend/migrations/versions/0001_day1_foundation.py`. Purpose text follows `docs/architecture/day-01-plan.md`. Types are as declared in the migration. Nullability and defaults are as in the migrated SQLite schema.

Conventions used below:

- No foreign key declares `ON DELETE` or `ON UPDATE`, so SQLite's default `NO ACTION` applies to every FK.
- Primary key and UNIQUE constraints are backed by SQLite auto-indexes named `sqlite_autoindex_<table>_<n>`. They are listed here under their constraint names.
- `NULL` in the Default column means no default is declared.

Tables are listed in dependency order.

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

Permission catalogue. Day 1 contains the Day 1 codes only.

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

Audit trail. Day 1 records login success, login failure (no password in detail) and logout.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| id | INTEGER | NO | NULL | PK | Surrogate primary key. |
| occurred_at | DATETIME | NO | NULL | | Time of the event, UTC. No database default. |
| actor_user_id | INTEGER | YES | NULL | FK to users.id | User who performed the action. NULL when no user is identified. |
| company_id | INTEGER | YES | NULL | FK to companies.id | Company context of the event, if any. |
| action | VARCHAR(60) | NO | NULL | | Action code. Day 1 values: `auth.login.succeeded`, `auth.login.failed`, `auth.logout`. |
| entity_type | VARCHAR(60) | NO | NULL | | Type of entity acted upon. Day 1: always `user`. |
| entity_id | VARCHAR(60) | YES | NULL | | Identifier of the entity acted upon, as text. |
| detail_json | TEXT | YES | NULL | | Event detail as JSON text. |

Constraints and indexes:

- PK `pk_audit_logs` (id)
- FK `fk_audit_logs_actor_user_id_users`: actor_user_id references `users (id)`, no ON DELETE/UPDATE clause
- FK `fk_audit_logs_company_id_companies`: company_id references `companies (id)`, no ON DELETE/UPDATE clause
- No UNIQUE, no CHECK, no secondary index.

---

## alembic_version

Alembic's revision table. It stands in for `schema_migrations` named in the Day 1 plan. After `alembic upgrade head` it holds one row with `version_num` = `0001_day1_foundation`. It is created by Alembic, not by revision 0001, so it is not in the migration's `upgrade()`.

| Column | Type | Null | Default | Key / constraint | Description |
|---|---|---|---|---|---|
| version_num | VARCHAR(32) | NO | NULL | PK (`alembic_version_pkc`) | Current revision identifier. |
