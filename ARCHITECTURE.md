# Architecture

Nsimbe One is a modular monolith: one FastAPI backend owns all business logic and the
SQLite database; one React/TypeScript frontend, built by the Node.js toolchain, talks to it over
a documented REST API. Desktop (Tauri) and mobile (PWA) are later packagings of the same frontend.

```text
Browser / Tauri / PWA  ──HTTP /api/v1──▶  FastAPI (Python 3.13)  ──SQLAlchemy──▶  SQLite (WAL, FKs on)
        ▲                                     │
   React + Vite (Node 24 toolchain)           ├─ engines/   deterministic financial logic (Day 2+)
                                              ├─ services/  use cases, authorisation, company isolation
                                              ├─ models/    SQLAlchemy 2.0 tables
                                              └─ migrations Alembic revisions
```

## Technology decisions (Day 1)

| Decision | Choice | Reason |
|---|---|---|
| Authoritative backend | Python + FastAPI | Financial logic needs `Decimal`, mature testing (Pytest) and typed request/response contracts (Pydantic, OpenAPI). One business API; no Node backend (PART 2.4). |
| Frontend toolchain | Node.js 24 LTS + npm, Vite, TypeScript strict | Node runs the build, dev server and tests only. It holds no financial logic, so nothing is duplicated across languages. |
| Database | SQLite, file at `data/db/nsimbe.sqlite3` | Zero-install, single-file, transactional; right for a single-backend demonstration. Foreign keys are switched on for every connection (SQLite leaves them off by default). WAL mode for concurrent reads. Only the backend opens the file (PART 2.5). |
| ORM and migrations | SQLAlchemy 2.0 + Alembic (batch mode) | Typed models; schema changes are versioned revisions, not ad hoc DDL. Batch mode because SQLite cannot `ALTER` most constraints. |
| Auth | Server-side sessions in `user_sessions`, HttpOnly SameSite=Lax cookie, scrypt password hashes (stdlib) | No extra crypto dependency; token stored only as a SHA-256 hash; revocable on logout. |
| Company isolation | Enforced in backend services from `user_roles` | The UI's company selector is a convenience; the server decides what a user may see. |
| Money | Integer minor units for posted amounts, `Decimal` for calculation (from Day 2) | Avoids binary floating-point error. Rounding rules come from the frozen Stage 0 bar. |
| Styling | Tailwind CSS v4, system font stack | No web-font download; design tokens in one place (`docs/application-standard/design-direction.md`). |
| Routing | React Router | 14 task destinations; selected entity and filters live in the URL so context survives navigation and reload. |

## Enterprise comparison (Day 1)

An enterprise deployment would replace these choices with: a managed relational database
(PostgreSQL / Azure SQL / Aurora) with point-in-time recovery; cloud hosting behind a load
balancer; enterprise identity (Entra ID / Okta, SSO, MFA, SCIM provisioning) instead of local
passwords; and governance tooling (central audit log retention, change management, data
classification). The service boundaries chosen here (one API, server-side authorisation, migrations)
are the ones that would carry over.
