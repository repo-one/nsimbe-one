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

## Technology decisions (Day 3)

| Decision | Choice | Reason |
|---|---|---|
| Sub-ledger posting | One entry point, `engines/ledger/subledger.py` `post_subledger_journal`, used by the AP and AR engines; series `AP`/`AR` in `journal_sequences` | Sub-ledgers cannot bypass the Day 2 validation, period and immutability rules; one place enforces them. |
| Document engines | `engines/ap`, `engines/ar`, `engines/contractors`, plus shared `fx_rates`, `numbering`, `errors` | PART 6 engine functions are UI-agnostic and called by the API; the caller owns the transaction (release all-or-nothing by rollback). |
| Database controls | Ledger tables rebuilt in 0003 (insert as draft only, legal transitions, ledger entry must equal an approved line); 74 document triggers (lines editable only in draft, approved documents frozen); SoD CHECKs incl. three different users per payment batch | Day 2 backlog B2-P1-1..4 closed; controls hold against stray SQL, not only through the API. |
| Carrying amounts | Stored from the posted journal; clearing adds a transaction-0 adjustment line when needed | Sub-ledger and control accounts reconcile to the minor unit; the same shape serves Day 5 revaluation. |
| Document numbers | Fixed formats per entity; next = highest used + 1; a user may enter a number continuing a previous system | The bar's identifiers (PO-UK-2026-0412, PAY-UK-3310, ...) are reproducible without seeding sequence positions. |
| Seed | Master data only (180 suppliers, 35 customers, 120 contractors), no transactions | The Day 2 trial balance and scenario H start from an empty ledger; the bar journeys are created through the app. |
| Frontend | Shared document kit (`features/documents`) for lists, details, actions and forms; per-entity gating from `Me.permissions_by_company` | One interaction model across AP, Procurement and AR; write controls follow the selected entity. |

## Technology decisions (Day 4)

| Decision | Choice | Reason |
|---|---|---|
| Opening balances | A controlled `opening_balance` journal through the normal workflow, closed-period rule waived only for the take-on period, one per company | Scenario D (and H) start from a 30 Sep 2026 ledger; the seed stays empty and nothing is typed into the reconciliation |
| Bank journals | `post_subledger_journal` gains sources `bank_charges`, `bank_suspense`, `suspense_clearance` (series `BK`) and a `bank_ref` line dimension copied to ledger entries | One posting path with the Day 2/3 validation, period and immutability rules |
| `bank_ref` on earlier lines | Derived from the active reconciliation match, not written to the posted line | Posted lines are immutable; the match is the traceable link |
| Matching | R0-R5 in code, parameters per bank account in `reconciliation_rules`; re-runnable; proposals never auto-match | Deterministic and auditable, as scenario D requires |
| Figures | Computed from the ledger on read while open; snapshot at sign-off; triggers freeze a closed session | The ledger stays the single source; a signed-off reconciliation cannot drift |
| Chart | 7 bank GL accounts added (40 accounts); 15 bank accounts, one GL account each per company | A reconciliation is one bank account against one GL account |
| Test load | One lock (`run_locked.py`, outside the repo) serialises full Pytest/Vitest/Playwright runs across parallel agents | Day 3 lost hours to overlapping suite runs |

## Technology decisions (Day 5)

| Decision | Choice | Reason |
|---|---|---|
| Proposed journals | `propose_subledger_journal` writes a pending journal; the owning workflow approves and posts it (`approve_and_post_subledger_journal`); the GL manual workflow refuses the FX sources | Scenario E/H need a revaluation journal that waits as Proposed and is traceable before posting |
| Revaluation items | Built from the ledger: bank items per bank account, other monetary items per (account, currency, counterparty, line reference); revaluation lines carry the item's reference so they fold into its carrying amount | One source of truth; the next revaluation and any settlement measure against the last revalued amount |
| Carrying amount on settlement | `engines/carrying.py` reads posted revaluation lines linked to the document, as at the settlement date | Realised FX after a revaluation is measured against the revalued amount (CONVENTIONS §5) |
| Bank choice | `bank_account_id` on payment batches and receipts; `engines/settlement.py` picks the default and checks currency | Day 4 created 15 bank accounts; the €2m receipt lands in the EUR account |
| Contracts | Minimal `contracts` / `contract_milestones` for exposure (Day 6 extends them) | The €2m contract's unbilled exposure needs a contract value and a signing rate |
| Positions, exposure, liquidity | Computed live from the ledger and sub-ledgers; PART 5.2's `fx_positions`, `currency_exposures`, `liquidity_forecasts` etc. not stored | No stored figure can drift from the ledger |
| Rates | Insert-only; exact-date lookup; synthetic demo rates for non-EURGBP pairs, none for EURGBP | The bar's 8 EURGBP rates stay the only EURGBP rates |
| Test load | Builders run targeted tests; the lead runs one integrated full Pytest + Vitest per wave | Day 5 lost hours to a queue of full runs behind one lock |

## Technology decisions (Day 9)
- **Close controls as data, evaluated live** (`engines/controls`, `engines/close`): a control register per company
  (scenario H's CC1-CC9 for MCUK plus manual key controls) with one evaluator function per control. A close attempt
  evaluates every control from the ledger and sub-ledgers at that moment and stores only the measured values as
  evidence; nothing another screen reads is stored (plan D5). The close posts no journal.
- **Closed means closed, in the database too**: migration 0009 adds a `ledger_entries` insert trigger that refuses a
  closed period (waiving only the `opening_balance` take-on journal), on top of engine and API checks; plus
  insert-only, status-step and segregation-of-duties triggers on the Day 9 tables (59 triggers, 374 at head).
- **One audit entry point**: `record_audit_event()` (`engines/audit/log.py`) for every Day 9 action; earlier modules'
  audit helpers stay. `audit_logs` is insert-only by trigger (not a hash chain).
- **Approval matrix and SoD as seeded data checked in the engines** (`engines/access`): `require_approval()` is called
  from eleven approve/release paths of Days 2-7 and from close/reopen, fails closed when no band covers an amount, and
  raises the module's own error type; SoD rules carry a named mitigating check. Permissions stay per company inside
  services (no route-level metadata); the AC8 test keeps a declared route → permission table checked against
  `openapi.json` and probes every state-changing route.
- **Evidence without a new dependency**: uploads are base64 JSON (no `python-multipart`), ≤ 2 MB, type checked by
  extension and leading bytes, stored once by SHA-256 under `data/evidence/` (plan D11).
- **Backups with SQLite's online backup API** (`engines/backup`, `scripts/backup_db.py`, `scripts/restore_db.py`):
  verified by restoring into a temporary database and comparing integrity, head, row counts and ledger fingerprint;
  live restore is CLI-only (plan D12).
- **Close proved in an isolated close world** (`backend/tests/close_world.py`, `scripts/build_close_world_db.py`, from
  Day 8's H world before attempt 1), and in the browser as the **last** step of the shared e2e database through
  Playwright project dependencies (`d9-close` after the four viewport projects, then `d9-after-*`), with no new ports
  (plan D1).

## Enterprise comparison (Day 9)
See `docs/enterprise/day-09-grc-comparison.md` (ServiceNow GRC and Diligent; every vendor statement sourced with a
retrieval date or flagged unsourced; several ServiceNow marketing pages refused automated retrieval, so those rows are
flagged rather than assumed).

## Technology decisions (Day 8)
- **Statements from the ledger at request time** (`engines/reporting`): no balance, KPI or snapshot table (plan D4);
  `report_runs` logs parameters and a ledger fingerprint for exports and issued packs. Reasons: one source of truth;
  an issued pack can prove whether the ledger has moved since issue.
- **Statement mapping as seeded data** (`report_definitions`, `report_lines`, `report_line_accounts`) with a coverage
  check, so an account added later must be mapped and is never silently dropped (plan D6).
- **Bar H proved in an isolated database built through the app** (`backend/tests/h_world.py`, `scripts/build_h_world_db.py`)
  and, for the browser, a third backend + Vite pair on 8102/5176 (Day 6's second pair is the precedent). The shared
  e2e database keeps H's pre-close timing (E-J1 Proposed, no H-J5, October open) for Day 9 (plan D1-D3).
- **Project profitability reuses Day 6's engine**; Day 8 adds only a ledger tie-out (no second calculation of F).
- **FP&A engines** (`engines/fpa`): budgets, budget versus actual, forecast versions (live actuals + stored forecast
  months), what-if scenarios; workflow and segregation of duties in engine, API and database.
- **Exports without a new dependency**: CSV and stdlib `zipfile`; print stylesheet for PDF via the browser (the product owner's
  Q4 default; openpyxl not installed).
- **Per-entity statements; no consolidation** (the product owner's Q3 default): outputs carry company, currency and account-level
  amounts so a translation/elimination layer can sit on top later.

## Enterprise comparison (Day 8)
See `docs/enterprise/day-08-reporting-fpa-comparison.md` (Anaplan, OneStream, Power BI; every vendor statement
sourced or flagged unsourced).

## Technology decisions (Day 7)

| Decision | Choice | Reason |
|---|---|---|
| Payroll engine | `engines/payroll/`: pure calculator functions of (employee inputs, stored rule set), `Decimal` only, one `HALF_UP` per component; runs, journal, loans, allocation and liabilities modules; posting only through `post_subledger_journal` (source `payroll`, series PY) | PART 6 UI-agnostic engines; bar G to the penny |
| Rule set | Stored per company (`payroll_rule_sets`, `UK-ILLUSTRATIVE-2026`), equal to scenario G's inputs, immutable once used; the scope warning is stored with it and returned on every pay response | Engines never hold rates as constants; honesty text has one source |
| Day 4's stand-in L5 | Adopted as the run's net-pay journal (strict match, link + audit row, no posting); a second net-pay journal is refused | Posting G-J2 again would double the October bank movement and break scenario H |
| Population | 250 employees seeded; only scenario G's three in the processed pay group; others labelled not processed | Any further October MCUK payroll journal would move scenario H's closing TB |
| Cost allocation | Memo per run (cost centre, project), never posted | G-J1 has no dimensions (bar); CONVENTIONS §9 keeps site staff pay in overheads |
| Employee control account | 2240 with a trigger requiring an `employee` counterparty (no chart-table rebuild; `control_type` stays NULL) | The chart CHECK allows only customer/supplier control types |
| Expenses and requisitions | `engines/expenses/` (claims, reimbursement, 2240 balances); `engines/ap/requisitions.py` converts into Day 3 draft POs | Reuse the Day 3 PO workflow; one posting path |
| Contractor cost flow (B) | Read-only `engines/contractors/cost_flow.py` over Day 3/4/6 records (calls Day 6 project actuals) | Shows traceability without re-posting B-J1/B-J2 |
| Test load | Builders run targeted tests; the lead runs one integrated full Pytest + Vitest per wave on a frozen snapshot through the suite lock (product owner, 2026-11-22) | Avoids a queue of full runs behind one lock |

## Enterprise comparison (Day 7)

Workday and SAP SuccessFactors: `docs/enterprise/day-07-workforce-finance-comparison.md`. Vendor statements cite the
vendors' public documentation read on 2026-11-24; where a row describes another SAP product (Concur, S/4HANA,
Fieldglass) it says so; unsourced statements are flagged and must not be used as fact.

## Technology decisions (Day 6)

| Decision | Choice | Reason |
|---|---|---|
| Pre-go-live project history | A **project take-on** (dated 30 Sep 2026, closed period) carries BTH's cost and billing to date; it is never posted to the ledger and is labelled not-in-ledger on every screen | F's history predates the ledger; posting it would move H's October balances |
| Actual cost | Take-on + posted ledger lines carrying the project on cost-of-sales/expense accounts; an equivalence test posts F through the ledger instead | One rule for both paths; costs stay traceable to journals or the take-on |
| Commitments | Approved, not-yet-received PO lines (subcontract and materials); never posted, never mixed with actual | Bar note: committed cost is not posted |
| Margin and WIP | Pure arithmetic on exact fractions (`margin_math.py`), HALF_UP once at the end; cost-to-cost % complete capped at 100 %; WIP and onerous provision computed and labelled not posted | Bar F figures to the penny; illustrative revenue only (not IFRS 15) |
| Retention | Held = signed 1110 ledger entries per contract; releases are AR invoices of kind `retention_release` (Dr 1100 / Cr 1110); receipts use the Day 3 flow; balance-sheet and data-quality sub-ledgers subtract release invoices | Ledger stays the single source; no parallel retention balance |
| Future periods (C-J4..C-J6) | Asserted in isolated test databases with those periods opened, and in a second Playwright backend + Vite pair (8101/5175) seeded with demo date 2027-12-31 | The shared demo and e2e databases never open a future period |
| Test load | Builders run targeted tests; each critic runs full Pytest + Vitest on a frozen snapshot of the tree through `run_locked_d6.py` (pid-based staleness) | Standard gauntlet process; snapshots keep critics' runs stable while other pieces build |

## Enterprise comparison (Day 6)

Procore, Viewpoint Vista and Sage 300 CRE: `docs/enterprise/day-06-project-finance-comparison.md`. Procore and Vista
claims cite vendor help pages; every Sage 300 CRE claim is unsourced (the vendor site refused automated access) and is
flagged as such, to be sourced or cut before Video 6 is recorded.

## Enterprise comparison (Day 5)

Kyriba and FIS Quantum are the comparison named by the build prompt (PART 9 Day 5). No vendor documentation was
checked on Day 5, so no feature claim about them is made here; the Video 5 script flags the comparison as
unsourced, to be sourced or cut before recording.

## Enterprise comparison (Day 4)

BlackLine and specialist treasury and banking platforms are the comparison named by the build prompt (PART 9 Day 4).
No vendor documentation was checked on Day 4, so no feature claim about them is made here; the Video 4 script flags
the comparison as unsourced, to be sourced or cut before recording.

## Enterprise comparison (Day 3)

Coupa, Tipalti and Basware are the comparison named by the build prompt (PART 9 Day 3). No vendor documentation
was checked on Day 3, so no feature claim about them is made here; the Video 3 script flags the comparison as
unsourced, to be sourced or cut before recording.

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
