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

## Technology decisions (Day 2)

| Decision | Choice | Reason |
|---|---|---|
| Ledger engine | `backend/app/engines/ledger/`: pure validation (`validation.py`, `money.py`) plus a DB workflow service and queries; the API layer only maps errors to HTTP | PART 6 (UI-agnostic engines): AP, AR, bank, FX and payroll will post through the same validation and posting code. |
| Immutability | SQLite triggers on `journal_headers`, `journal_lines`, `ledger_entries`, plus CHECK approver <> preparer | Controls hold even against a stray SQL statement, not only through the API. |
| Ledger store | `ledger_entries` written at posting; trial balance and ledger computed on request | Drafts never touch the book; no cached balances to drift. Snapshots can come with reporting (Day 8). |
| Numbering | `MJ-{UK/EU/ME}-{YYYY}-{MM}-{NNNN}`, gapless per entity and month, assigned at first submit | Every number belongs to a journal that entered the control process (bar: rejected MJ-0002 is numbered). |
| Per-company permissions | `AccessContext.permissions_for(company_id)` from each role assignment; group-scope roles apply to all entities | A user can be preparer in one entity and approver in another; write rights must follow the entity. |
| Test tooling | `pytest-xdist` (full suite with `-n 6`, ~3 min instead of ~8), `PyYAML` (tests load the frozen bar YAML) | Faster gauntlet rounds; bar figures are read from the bar, never copied. |

## Enterprise comparison (Day 2)

SAP S/4HANA and Oracle Fusion Cloud ERP provide the same core ideas at enterprise scale: a configurable chart
of accounts, document/journal numbering ranges, parked or draft entries with approval workflow, period
open/close control, posting to a single ledger table, and reversal rather than deletion. This build implements
those ideas directly and visibly for a demonstration; it does not attempt their configurability (multiple
ledgers, document splitting, workflow designers) or scale.

## Enterprise comparison (Day 1)

An enterprise deployment would replace these choices with: a managed relational database
(PostgreSQL / Azure SQL / Aurora) with point-in-time recovery; cloud hosting behind a load
balancer; enterprise identity (Entra ID / Okta, SSO, MFA, SCIM provisioning) instead of local
passwords; and governance tooling (central audit log retention, change management, data
classification). The service boundaries chosen here (one API, server-side authorisation, migrations)
are the ones that would carry over.
