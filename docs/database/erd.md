# Entity relationship diagram (Day 1 and Day 2)

Source: migrations `0001_day1_foundation` and `0002_day2_general_ledger`. Only PK and FK columns are shown. See `data-dictionary.md` for every column.

Cardinality reads from the parent: `||` means exactly one, `|o` means zero or one, `o{` means zero or many. A NOT NULL FK gives `||--o{`. A nullable FK gives `|o--o{`.

```mermaid
erDiagram
    currencies {
        CHAR code PK
    }
    system_settings {
        VARCHAR key PK
    }
    companies {
        INTEGER id PK
        CHAR functional_currency_code FK
    }
    departments {
        INTEGER id PK
        INTEGER parent_department_id FK
    }
    users {
        INTEGER id PK
        INTEGER home_company_id FK
        INTEGER department_id FK
    }
    cost_centres {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER department_id FK
        INTEGER owner_user_id FK
    }
    roles {
        INTEGER id PK
    }
    permissions {
        INTEGER id PK
    }
    role_permissions {
        INTEGER role_id PK,FK
        INTEGER permission_id PK,FK
    }
    user_roles {
        INTEGER id PK
        INTEGER user_id FK
        INTEGER role_id FK
        INTEGER company_id FK
    }
    financial_periods {
        INTEGER id PK
        INTEGER company_id FK
    }
    user_sessions {
        INTEGER id PK
        INTEGER user_id FK
    }
    audit_logs {
        INTEGER id PK
        INTEGER actor_user_id FK
        INTEGER company_id FK
    }
    projects {
        INTEGER id PK
        INTEGER company_id FK
        CHAR currency_code FK
    }
    chart_of_accounts {
        INTEGER id PK
    }
    journal_sequences {
        INTEGER company_id PK,FK
        VARCHAR series PK
        INTEGER year PK
        INTEGER month PK
    }
    journal_headers {
        INTEGER id PK
        INTEGER company_id FK
        CHAR currency_code FK
        INTEGER period_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER posted_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER reverses_journal_id FK
    }
    journal_lines {
        INTEGER id PK
        INTEGER journal_id FK
        INTEGER account_id FK
        CHAR currency_code FK
        INTEGER project_id FK
        INTEGER cost_centre_id FK
    }
    ledger_entries {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER journal_id FK
        INTEGER journal_line_id FK
        INTEGER account_id FK
        INTEGER period_id FK
        CHAR currency_code FK
        CHAR transaction_currency_code FK
        INTEGER project_id FK
        INTEGER cost_centre_id FK
    }

    currencies ||--o{ companies : "functional_currency_code (NOT NULL)"
    companies ||--o{ users : "home_company_id (NOT NULL)"
    departments ||--o{ users : "department_id (NOT NULL)"
    departments |o--o{ departments : "parent_department_id (self, nullable)"
    companies ||--o{ cost_centres : "company_id (NOT NULL)"
    departments ||--o{ cost_centres : "department_id (NOT NULL)"
    users |o--o{ cost_centres : "owner_user_id (nullable)"
    companies ||--o{ financial_periods : "company_id (NOT NULL)"
    roles ||--o{ role_permissions : "role_id (NOT NULL)"
    permissions ||--o{ role_permissions : "permission_id (NOT NULL)"
    users ||--o{ user_roles : "user_id (NOT NULL)"
    roles ||--o{ user_roles : "role_id (NOT NULL)"
    companies |o--o{ user_roles : "company_id (nullable; NULL = group scope)"
    users ||--o{ user_sessions : "user_id (NOT NULL)"
    users |o--o{ audit_logs : "actor_user_id (nullable)"
    companies |o--o{ audit_logs : "company_id (nullable)"
    companies ||--o{ projects : "company_id (NOT NULL)"
    currencies |o--o{ projects : "currency_code (nullable; NULL = multi-currency)"
    companies ||--o{ journal_sequences : "company_id (NOT NULL, part of PK)"
    companies ||--o{ journal_headers : "company_id (NOT NULL)"
    currencies ||--o{ journal_headers : "currency_code (NOT NULL)"
    financial_periods ||--o{ journal_headers : "period_id (NOT NULL)"
    users ||--o{ journal_headers : "prepared_by_user_id (NOT NULL)"
    users |o--o{ journal_headers : "approved_by_user_id (nullable)"
    users |o--o{ journal_headers : "posted_by_user_id (nullable)"
    users |o--o{ journal_headers : "rejected_by_user_id (nullable)"
    journal_headers |o--o| journal_headers : "reverses_journal_id (self, nullable; at most one live reversal)"
    journal_headers ||--o{ journal_lines : "journal_id (NOT NULL)"
    chart_of_accounts ||--o{ journal_lines : "account_id (NOT NULL)"
    currencies ||--o{ journal_lines : "currency_code (NOT NULL)"
    projects |o--o{ journal_lines : "project_id (nullable)"
    cost_centres |o--o{ journal_lines : "cost_centre_id (nullable)"
    companies ||--o{ ledger_entries : "company_id (NOT NULL)"
    journal_headers ||--o{ ledger_entries : "journal_id (NOT NULL)"
    journal_lines ||--o| ledger_entries : "journal_line_id (NOT NULL, UNIQUE)"
    chart_of_accounts ||--o{ ledger_entries : "account_id (NOT NULL)"
    financial_periods ||--o{ ledger_entries : "period_id (NOT NULL)"
    currencies ||--o{ ledger_entries : "currency_code and transaction_currency_code (NOT NULL)"
    projects |o--o{ ledger_entries : "project_id (nullable)"
    cost_centres |o--o{ ledger_entries : "cost_centre_id (nullable)"
```

Notes on the Day 2 relationships: `currencies` is related to `journal_lines` and `ledger_entries` through two columns on `ledger_entries` (`currency_code`, the functional currency, and `transaction_currency_code`), shown as one line. `journal_headers` points at `users` four times (preparer, approver, poster and rejecter), shown as separate lines. The self-reference `reverses_journal_id` is zero or one live reversal per journal, enforced by the partial unique index `uq_journal_headers_reverses_journal_id_live` (status other than `rejected`), not by the foreign key. The seven immutability triggers are not drawn; see `data-dictionary.md`. Nothing in `ledger_entries` or `journal_lines` stores a balance: balances are computed on request.

`system_settings` has no foreign keys and no relationships in this schema. `alembic_version` is Alembic's own table and is not shown.

## Seed dependency order

Derived from the FKs. A table must be loaded after every table it references.

1. `currencies`, `system_settings`, `roles`, `permissions` and `departments` have no FK to another table. Within `departments`, load a parent row before any row that names it as `parent_department_id`.
2. `companies` after `currencies` (functional_currency_code).
3. `role_permissions` after `roles` and `permissions`.
4. `users` after `companies` (home_company_id) and `departments` (department_id).
5. `financial_periods` after `companies`.
6. `cost_centres` after `companies` and `departments`. `owner_user_id` also needs `users` loaded first, or is left NULL.
7. `user_roles` after `users`, `roles`, and `companies` when company_id is not NULL.
8. `user_sessions` after `users`. `audit_logs` after `users` and `companies` where those IDs are set. Both are written at runtime rather than seeded.

Day 2 additions (the seed inserts `chart_of_accounts` and `projects`; the other four are never seeded, so the ledger starts empty):

9. `chart_of_accounts` has no FK to another table and can be loaded at any point. The Day 2 permissions in `permissions` and `role_permissions` are loaded after the Day 1 access catalogue (`gl_access.py`, after `access.py`).
10. `projects` after `companies` and `currencies`.
11. `journal_sequences` after `companies`. Written at runtime when a journal is numbered.
12. `journal_headers` after `companies`, `currencies`, `financial_periods` and `users`; a reversal row also needs the journal it reverses.
13. `journal_lines` after `journal_headers`, `chart_of_accounts`, `currencies`, and `projects` and `cost_centres` where those are set.
14. `ledger_entries` after `journal_lines` (and so after `journal_headers`), `financial_periods`, `projects` and `cost_centres`. Written only by posting.

`seed --reset` deletes every table's rows in the reverse of the models' foreign-key dependency order (children before parents, so `ledger_entries` and `journal_lines` before `journal_headers`); it suspends and restores the triggers inside its transaction (see `DATABASE_DESIGN.md` section 5).
