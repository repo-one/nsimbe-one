# Entity relationship diagram (Day 1)

Source: migration `0001_day1_foundation`. Only PK and FK columns are shown. See `data-dictionary.md` for every column.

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
```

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
