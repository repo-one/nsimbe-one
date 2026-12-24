# Day 2 plan and contract (stage lead)

Status: binding for every Day 2 builder and critic. Only the stage lead edits this file.
Spec sources: `MASTER_BUILD_PROMPT.md` PART 0A, PART 5.2-5.3, PART 6, PART 7, PART 8,
PART 9 Day 2, PART 12, PART 13, PART 14.3; `APPLICATION_BUILDING_STANDARD.md`; `docs/architecture/day-01-plan.md`
(Day 1 contract, still binding where Day 2 does not change it).

## The bar (frozen, v2) — never edit `docs/financial-rules/bar/`

- `docs/financial-rules/bar/CONVENTIONS.md` §2 (FY 1 Oct-30 Sep), §3 (integer minor units, `HALF_UP`), §4 (rate = functional per 1 transaction unit, 4 dp; GBP in a GBP entity = `1.0000`), §6 (journal rules), §8 (chart of accounts).
- `docs/financial-rules/bar/scenario-day2-materials-journal.md` / `.yaml`: the Day 2 acceptance bar.
  - `MJ-UK-2026-11-0001`, MCUK, GL date 2026-11-10, type accrual, Dr 5100 (project BTH, reference GRN-UK-2026-0877) / Cr 2160 (reference GRN-UK-2026-0877), 10000000 minor each. Draft -> Approved (second user) -> Posted.
  - Trial balance of MCUK as at 2026-11-10, starting from an empty ledger: exactly two rows, 5100 Dr 10000000, 2160 Cr 10000000; totals Dr 10000000 = Cr 10000000.
  - `MJ-UK-2026-11-0002`: same lines but Cr 9999900 -> status Rejected, imbalance (Dr - Cr) = 100 minor, nothing reaches the ledger, TB unchanged.
- Tests load the YAML (and, for the chart, the §8 table of CONVENTIONS.md) from the bar folder and assert against it. They never copy the bar figures into test code.
- A suspected bar error stops the piece and goes to the product owner (gauntlet limit 7).

## Day 2 acceptance criteria

- AC1 Chart of accounts: every CONVENTIONS §8 code exists with its exact name (text before any parenthetical; 1110 = `Contract asset – retentions`, en dash), type and normal side. Group-wide chart used by all three entities.
- AC2 Journals: header + lines persisted; integer minor units; each line one side (`Dr`/`Cr`) with a positive amount, transaction currency, transaction amount, rate (4 dp text), functional amount, and dimensions (project, cost centre, counterparty, line reference).
- AC3 Validation: `validate_journal()` enforces functional Dr = Cr, per-currency balance, conversion check, at least two lines with at least one Dr and one Cr, active accounts, counterparty on control accounts (1100 customer, 2100 supplier), dimensions belonging to the journal's company, and the period rule (AC7). An unbalanced journal is rejected with the exact imbalance in minor units.
- AC4 Approvals: Draft -> Awaiting approval -> Approved -> Posted, or -> Rejected. Approver must differ from preparer, enforced in the engine, the API (403 `segregation_of_duties`) and the database (CHECK). Permissions are checked per company.
- AC5 Posting: atomic; creates one immutable ledger entry per line; posted journals, their lines and ledger entries cannot be updated or deleted (SQLite triggers).
- AC6 Ledger and trial balance: account ledger with opening balance, running balance and closing balance; trial balance as at a date from ledger entries only (drafts and rejected journals never count); totals and a balanced flag.
- AC7 Period validation: GL date must fall in a Day 1 financial period of the company with status `open`. Closed -> `period_closed`; future -> `period_future`; no period -> `period_not_found`. Checked at submit, approve and post (and when creating a reversal).
- AC8 Reversals: a posted journal is corrected only by a reversal journal (sides swapped, same amounts and dimensions, `reverses_journal_id` set) that goes through approval and posting itself. One live reversal per journal; a reversal cannot itself be reversed.
- AC9 Bar demonstration end to end: the £100,000 journal and the rejection run through the real API and the real UI, with tests asserting the bar figures from the YAML.
- AC10 Audit: create, update, submit, rejection (validation or approver), approval, posting and reversal creation each write an `audit_logs` row.
- AC11 UI: General Ledger destination live: journals list, journal entry (create/edit draft), journal detail with workflow actions, chart of accounts, account ledger, trial balance. Loading, empty, error (retry) and permission-restricted states; usable at 1920, 1440, 768 and 390 px; keyboard operable; axe: no serious/critical violations.
- AC12 Tests: Pytest, Vitest and Playwright pass, actual output recorded. Day 1 suites still pass.
- AC13 Honesty (PART 8): no fake controls; anything not built is stated, not simulated.

## Fixed decisions

- Same stack, paths, interpreter and conventions as Day 1 (`day-01-plan.md` "Fixed decisions"). Python: `backend\.venv\Scripts\python.exe`. Never the bare `python`.
- Alembic revision `0002_day2_general_ledger`, `down_revision = "0001_day1_foundation"`. Upgrade from a Day 1 database with data must work; downgrade must work.
- `pytest-xdist==3.8.0` is added to `backend/requirements.txt` (test runner only) so the full suite can run with `-n 6`. The full Day 1 suite takes ~7.5 min serially.
- Money: integers in minor units everywhere (DB, engine, API). Rates: `Decimal`, stored as 4 dp text (`"1.0000"`). Conversion `functional_minor = HALF_UP(transaction_minor × rate)` per CONVENTIONS §3/§4 (absolute value, sign re-applied). No float anywhere in the money path, including the frontend (parse strings to integer minor units).
- Manual journals on Day 2 are in the company's functional currency only (rate `1.0000`); the API refuses other currencies with 422 `foreign_currency_not_supported` (exchange rates arrive on Day 5). The engine itself validates foreign-currency lines generically (per-currency balance, conversion check, revaluation-line exemption) so Day 3-5 sub-ledgers can post through it. The rounding-residue rule of §6 is Day 5's; Day 2 reports a residue as `unbalanced`.
- The seed creates the chart of accounts and projects but **no journals**: the MCUK ledger starts empty, as the bar requires. Seed version `day02.1`.
- Number format `MJ-{entity}-{YYYY}-{MM}-{NNNN}`: entity prefix `UK` (MCUK), `EU` (MIEG), `ME` (MPME) from a constant in the engine; YYYY-MM = calendar month of the GL date; NNNN = gapless sequence per company and calendar month (`journal_sequences`). A number is assigned when a journal is first submitted (drafts show `Draft D-{id}`), so every number belongs to a journal that entered the control process, including rejected ones (bar: MJ-0002 is Rejected). Reversals get their number when created.
- Statuses (DB values): `draft`, `pending_approval` (UI "Awaiting approval"), `approved`, `posted`, `rejected`. The bar's Draft -> Approved -> Posted holds; `pending_approval` is the hand-off state between preparer and approver. A posted journal that has been reversed stays `posted`; the API exposes `reversed_by`.
- Rejection: any `validate_journal()` failure at submit or approve sets the journal to `rejected` (terminal) with `rejection_reasons` (list of `{code, message}`) and `rejection_source = 'validation'`. An approver's rejection sets `rejected` with `rejection_source = 'approver'` and the approver's reason. At post, a failing check (period no longer open) returns 409 and leaves the journal `approved` (Day 9 may reopen periods).
- Posting may be done by any user holding `gl.journals.post` in the company, including the preparer (the approval is the control). Approver ≠ preparer is the hard rule.
- Chart of accounts is group-wide and read-only in the app on Day 2 (maintained by the seed). Account maintenance screens: not built (KNOWN_LIMITATIONS).
- Projects: a minimal `projects` table (the 12 projects of PART 3.5) so journal lines carry a real project dimension. Day 6 extends it (budgets, contracts, etc.).
- Counterparty: `counterparty_type` (`customer`|`supplier`) + `counterparty_code` (text) until Day 3 creates supplier and customer master data; Day 3 adds the reference check.
- Trial balance and ledger are computed from `ledger_entries` on request. `account_balances`, `opening_balances`, `journal_approvals`, `journal_reversals`, `accruals`, `prepayments`, `fixed_assets`, `depreciation_runs`, `account_categories` are not built on Day 2 (no consumer yet; approval history is in `audit_logs`; the reversal link is `journal_headers.reverses_journal_id`; account category is `chart_of_accounts.account_type`).
- Year-end roll-forward of income/expense to retained earnings is Day 9's. The Day 2 TB is cumulative from the first ledger entry to `as_at` (there are no entries before FY2026/27).

### Chart of accounts (from CONVENTIONS §8, exactly)
`account_type` values: `asset`, `liability`, `equity`, `income`, `cost_of_sales`, `expense`, `finance`. `normal_side`: `Dr`, `Cr`, `either`. `is_contra` true only for 1510. `control_type`: `customer` for 1100, `supplier` for 2100, else NULL. The 33 accounts of §8, no others on Day 2.

### Projects (12; codes of the 4 bar projects are fixed by the bar)
| code | name | company | location | type | currency |
|---|---|---|---|---|---|
| LCT | London Commercial Tower | MCUK | London | Commercial | GBP |
| TIU | Thames Infrastructure Upgrade | MCUK | London | Infrastructure | GBP |
| BTH | Birmingham Transport Hub | MCUK | Birmingham | Infrastructure | GBP |
| MRD | Manchester Residential Development | MCUK | Manchester | Residential | GBP |
| CBE | Cross-Border Energy Project | MCUK | International | Energy | NULL (multi-currency) |
| FLC | Frankfurt Logistics Centre | MIEG | Frankfurt | Industrial | EUR |
| BEF | Berlin Energy Facility | MIEG | Berlin | Energy | EUR |
| MRE | Munich Rail Expansion | MIEG | Munich | Infrastructure | EUR |
| RPD | Rotterdam Port Development | MIEG | Rotterdam | Infrastructure | EUR |
| DWD | Dubai Waterfront Development | MPME | Dubai | Commercial | AED |
| ADA | Abu Dhabi Airport Extension | MPME | Abu Dhabi | Infrastructure | AED |
| RIC | Riyadh Industrial Complex | MPME | Riyadh | Industrial | USD |
CBE is booked in MCUK because every bar scenario that uses it books in MCUK.

### Permissions added on Day 2
| code | module | granted to |
|---|---|---|
| `gl.accounts.read` | general_ledger | GROUP_FD, FD, FC, FM, AP_OFFICER, AR_OFFICER, TREASURY_ANALYST, PROJECT_ACCOUNTANT, HR_PAYROLL, AUDITOR |
| `projects.read` | projects | GROUP_FD, FD, FC, FM, AP_OFFICER, AR_OFFICER, TREASURY_ANALYST, PROJECT_ACCOUNTANT, HR_PAYROLL, AUDITOR, PROJECT_MANAGER |
| `gl.journals.read` | general_ledger | GROUP_FD, FD, FC, FM, TREASURY_ANALYST, PROJECT_ACCOUNTANT, AUDITOR |
| `gl.journals.prepare` | general_ledger | FC, FM, PROJECT_ACCOUNTANT |
| `gl.journals.approve` | general_ledger | GROUP_FD, FD, FC |
| `gl.journals.post` | general_ledger | GROUP_FD, FD, FC, FM |
| `gl.ledger.read` (ledger and TB) | general_ledger | GROUP_FD, FD, FC, FM, TREASURY_ANALYST, PROJECT_ACCOUNTANT, AUDITOR |
SYS_ADMIN, EMPLOYEE get none. AUDITOR is read-only. Write permissions are judged **per company**: the caller must hold the permission through a role assigned in that company, or through a group-scope role.
Demo pair for the bar journal in MCUK: preparer `hannah.doyle` (Project Accountant), approver `richard.ashworth` (Financial Controller), poster `richard.ashworth` or `james.holloway` (Finance Manager).

## Day 2 tables (migration 0002)
Builders may add columns with a reason; may not drop these.
- `projects(id PK, code UNIQUE, name UNIQUE, company_id FK, location, project_type, currency_code FK currencies NULL, status CHECK IN ('active','completed','on_hold') default 'active')`, index company_id.
- `chart_of_accounts(id PK, code UNIQUE CHECK 4 digits, name UNIQUE, account_type CHECK, normal_side CHECK IN ('Dr','Cr','either'), is_contra BOOL, control_type CHECK IN ('customer','supplier') NULL, description NULL, is_active BOOL)`.
- `journal_sequences(company_id FK, series, year, month, last_number, PK(company_id, series, year, month))`.
- `journal_headers(id PK, company_id FK, journal_number UNIQUE NULL, source CHECK IN ('manual') (later days extend), journal_type CHECK IN ('standard','accrual','prepayment','reclassification','correction','reversal'), gl_date DATE, period_id FK financial_periods, description, reference NULL, currency_code FK (functional), status CHECK, total_debit_minor INT >= 0, total_credit_minor INT >= 0, prepared_by_user_id FK, prepared_at, submitted_at NULL, approved_by_user_id FK NULL, approved_at NULL, posted_by_user_id FK NULL, posted_at NULL, rejected_by_user_id FK NULL, rejected_at NULL, rejection_source CHECK IN ('validation','approver') NULL, rejection_reasons_json NULL, reverses_journal_id FK journal_headers NULL, reversal_reason NULL, created_at, updated_at, CHECK approved_by_user_id <> prepared_by_user_id)`; indexes (company_id, status), (company_id, gl_date); partial UNIQUE on reverses_journal_id WHERE status <> 'rejected'.
- `journal_lines(id PK, journal_id FK, line_number, account_id FK, side CHECK IN ('Dr','Cr'), currency_code FK, transaction_amount_minor INT >= 0, exchange_rate TEXT, functional_amount_minor INT >= 0, description NULL, project_id FK NULL, cost_centre_id FK NULL, counterparty_type NULL CHECK, counterparty_code NULL, reference NULL, UNIQUE(journal_id, line_number))`.
- `ledger_entries(id PK, company_id FK, journal_id FK, journal_line_id FK UNIQUE, account_id FK, period_id FK, gl_date, debit_minor INT >= 0, credit_minor INT >= 0, CHECK exactly one of debit/credit > 0, currency_code (functional), transaction_currency_code, transaction_amount_minor, project_id NULL, cost_centre_id NULL, counterparty_type NULL, counterparty_code NULL, reference NULL, posted_at)`; indexes (company_id, account_id, gl_date), (company_id, gl_date).
- Triggers (raw SQL in the migration, dropped on downgrade): `ledger_entries` no UPDATE, no DELETE; `journal_lines` no INSERT/UPDATE/DELETE unless the parent journal is `draft`; `journal_headers` no UPDATE or DELETE once `posted` or `rejected`, no DELETE unless `draft`.

## Engine (`backend/app/engines/ledger/`, UI-agnostic, PART 6)
- `money.py`: `convert_half_up(transaction_minor, rate) -> int`, rate parsing/quantising to 4 dp.
- `validation.py`: pure functions on plain dataclasses (no DB): `validate_journal(...) -> ValidationResult(ok, reasons, total_debit_minor, total_credit_minor, imbalance_minor)`. Reason codes: `too_few_lines`, `missing_debit_or_credit`, `unbalanced`, `currency_unbalanced`, `conversion_mismatch`, `zero_amount`, `account_inactive`, `counterparty_required`, `counterparty_type_mismatch`, `period_not_found`, `period_closed`, `period_future`, `dimension_wrong_company`. The `unbalanced` message states both totals and the difference, e.g. "Debits 100,000.00 do not equal credits 99,999.00: difference 1.00 (debits exceed credits)."
- `service.py` (DB session in, no HTTP): `create_draft`, `update_draft`, `submit`, `approve`, `reject`, `post`, `create_reversal`; raises `JournalError(code, message, http_status, extra)`. Writes audit rows. Numbering lives here.
- `queries.py`: `trial_balance(session, company_id, as_at, include_zero=False)`, `account_ledger(session, company_id, account_id, date_from, date_to)`.

## API contract (`/api/v1`; Day 1 error envelope `{"detail": {"code", "message", ...}}`)
Inaccessible company or a journal in an inaccessible company -> 404 `not_found`. Missing permission in that company -> 403 `forbidden`.

| Method, path | Permission | Behaviour |
|---|---|---|
| GET /accounts | gl.accounts.read | `Account[]` ordered by code; `?include_inactive=true` |
| GET /projects?company_id= | projects.read | `ProjectRef[]` of that company ordered by code |
| GET /journals?company_id=&status=&fiscal_year= | gl.journals.read | `JournalSummary[]`, newest GL date first then id desc |
| GET /journals/{id} | gl.journals.read | `Journal` |
| POST /journals | gl.journals.prepare | create draft -> 201 `Journal`. Structural errors (unknown account/project/cost-centre code, dimension of another company, non-functional currency, bad amount) -> 422, nothing saved |
| PUT /journals/{id} | gl.journals.prepare | replace header and lines of a draft; preparer only (403 `forbidden` otherwise); non-draft -> 409 `invalid_status` |
| POST /journals/{id}/submit | gl.journals.prepare | preparer only. Valid -> 200 `Journal` (`pending_approval`, number assigned). Invalid -> journal saved as `rejected`, response 422 `{"detail": {"code": "journal_rejected", "message", "reasons": [...], "imbalance_minor", "journal": Journal}}` |
| POST /journals/{id}/approve | gl.journals.approve | from `pending_approval`; caller = preparer -> 403 `segregation_of_duties`; re-validates (fail -> `rejected`, 422 as above) |
| POST /journals/{id}/reject `{reason}` | gl.journals.approve | from `pending_approval`; caller ≠ preparer; reason 3-500 chars |
| POST /journals/{id}/post | gl.journals.post | from `approved`; period no longer open -> 409 `period_not_open`, status unchanged |
| POST /journals/{id}/reverse `{gl_date, reason}` | gl.journals.prepare | from `posted`; already reversed -> 409 `already_reversed`; reversal of a reversal -> 409 `cannot_reverse_reversal`; invalid (e.g. closed period) -> 422 `journal_rejected`-style detail, nothing saved; ok -> 201 reversal `Journal` in `pending_approval` |
| GET /ledger?company_id=&account_code=&date_from=&date_to= | gl.ledger.read | `AccountLedger` |
| GET /trial-balance?company_id=&as_at=&include_zero= | gl.ledger.read | `TrialBalance`; `as_at` defaults to the demo date |

Wrong status for an action -> 409 `invalid_status`. All amounts are integer `*_minor` plus a currency code.

Schemas:
- `Account = {id, code, name, account_type, normal_side, is_contra, control_type | null, description | null, is_active}`
- `ProjectRef = {id, code, name, company_id, location, project_type, currency_code | null, status}`
- `UserRef = {id, full_name, job_title}`
- `JournalSummary = {id, journal_number | null, display_number ("MJ-…" or "Draft D-{id}"), company_id, source, journal_type, gl_date, period: {id, name, fiscal_year, period_number, status}, description, reference | null, currency_code, status, total_debit_minor, total_credit_minor, prepared_by: UserRef, approved_by: UserRef | null, posted_by: UserRef | null, reverses: {id, journal_number} | null, reversed_by: {id, journal_number, status} | null}`
- `Journal = JournalSummary + {imbalance_minor, prepared_at, submitted_at, approved_at, posted_at, rejected_at, rejected_by: UserRef | null, rejection_source | null, rejection_reasons: [{code, message}], reversal_reason | null, lines: JournalLine[], allowed_actions: ("edit"|"submit"|"approve"|"reject"|"post"|"reverse")[]}` (`allowed_actions` computed server-side for the caller: status, per-company permission and SoD)
- `JournalLine = {id, line_number, account: {id, code, name}, side: "Dr"|"Cr", currency_code, transaction_amount_minor, exchange_rate: "1.0000", functional_amount_minor, description | null, project: {id, code, name} | null, cost_centre: {id, code, name} | null, counterparty_type | null, counterparty_code | null, reference | null}`
- `JournalInput = {company_id, journal_type (not 'reversal'), gl_date, description (1-500), reference? (≤50), lines: [{account_code, side, amount_minor (1..10^13), currency_code? (default functional), description? (≤200), project_code?, cost_centre_code?, counterparty_type?, counterparty_code? (≤30), reference? (≤50)}] (1-200 lines)}`
- `AccountLedger = {company_id, currency_code, account: Account, date_from | null, date_to | null, opening_balance_minor (signed, Dr positive), entries: [{id, gl_date, journal_id, journal_number, line_number, description, project_code | null, counterparty_code | null, reference | null, debit_minor, credit_minor, running_balance_minor}], total_debit_minor, total_credit_minor, closing_balance_minor}`
- `TrialBalance = {company_id, currency_code, as_at, rows: [{account_id, code, name, account_type, debit_minor, credit_minor}], total_debit_minor, total_credit_minor, is_balanced}`. A row's net balance goes in the debit column if Dr > Cr, else the credit column. Zero-balance accounts omitted unless `include_zero=true`.

Audit `action` values: `journal.created`, `journal.updated`, `journal.submitted`, `journal.rejected`, `journal.approved`, `journal.posted`, `journal.reversal_created`; `entity_type = 'journal'`, `detail_json` with number, totals, and reasons where relevant.

## Frontend contract
- Nav "General Ledger" becomes live. Routes: `/gl` (-> `/gl/journals`), `/gl/journals`, `/gl/journals/new`, `/gl/journals/:id`, `/gl/journals/:id/edit`, `/gl/accounts`, `/gl/ledger?account=&from=&to=`, `/gl/trial-balance?as_at=`. `?entity=` preserved as on Day 1.
- The GL works in one entity at a time. In the group view it shows an honest prompt to choose an entity (links to MCUK/MIEG/MPME), no blended figures.
- Sub-navigation: Journals, Chart of accounts, Ledger, Trial balance.
- Journal entry: GL date (with the period name and status shown once chosen), type, description, reference; lines with Account (code — name), Debit, Credit (exactly one per line), Project, Cost centre, Counterparty (required when the account has a control type), Reference, Description; add/remove line; live totals with "Balanced" or "Out of balance by £1.00 — debits exceed credits" in text. Save draft; Submit for approval. Submit stays available when out of balance: the server is the control and records the rejection; the UI shows the rejection reasons returned.
- Journal detail: number, status (text, not colour alone), type, GL date and period, description, prepared/approved/posted/rejected by and when, lines with Debit/Credit columns and totals, rejection reasons, reversal links, actions from `allowed_actions` only, each with a confirmation step (reject and reverse ask for a reason; reverse asks for the GL date, default the original's).
- Chart of accounts: code, name, type, normal side, control account, status; search and type filter.
- Ledger: account picker, date range, opening balance, entries with Debit, Credit, Running balance (Dr/Cr suffix), closing balance; each entry links to its journal.
- Trial balance: as-at date (default demo date), code, name, type, Debit, Credit, totals row, "Debits equal credits" or the difference in text; include-zero toggle; each account links to its ledger.
- Money: parse user input as strings into integer minor units (no float); display `£100,000.00` style with the entity currency, right-aligned tabular numbers.
- Permission-restricted states: a user without `gl.accounts.read` sees an honest restricted message.

## Pieces and file ownership
**Co-existence with Day 1 (lead ruling, 2026-11-16).** Day 2 builders worked in scratch copies until Day 1 declared and committed its gate (commit `5c662ae`). From then on Day 2 works in the repo; new files were copied in and edits to existing files re-applied on the committed versions. Agreed Day 2 edits to Day 1 files: migration head pin in `test_foundation_migration.py`, `models/__init__.py`, `seed.py`/`validation.py` GL wiring, GL live in `navigation.ts`/`App.tsx`, `06-navigation.spec.ts` counts (B-P5-2). `backend/app/demo_data/access.py` (Day 1's permission catalogue) is never edited; Day 2 permissions live in `gl_access.py`. (`backend/app/permissions/access.py` is P3's and is extended for per-company permissions.) Git: stage explicit paths only (`docs/financial-rules/bar/` and Day 2 files), never `git add -A` / `git add .`.

| Piece | Owner files | Depends on |
|---|---|---|
| P1 GL schema, reference data, permissions, engine | `backend/app/models/**`, `backend/migrations/**`, `backend/app/engines/**`, `backend/app/demo_data/gl_reference.py` (new), `backend/app/demo_data/gl_access.py` (new: Day 2 permissions and grants; Day 1's `access.py` is never edited), `backend/requirements.txt`, `backend/tests/test_gl_*.py` (engine, migration, triggers, bar at engine level) | none |
| P2 Seed and data quality | `backend/app/demo_data/**` except `gl_reference.py`, `gl_access.py` and `access.py`, `backend/tests/test_seed*.py`, `backend/tests/test_data_quality*.py`, `DEMO_DATA_SPECIFICATION.md`, `.env.example` | P1 |
| P3 GL API | `backend/app/api/**`, `backend/app/schemas/**`, `backend/app/services/**`, `backend/app/permissions/**`, `backend/app/main.py`, `backend/tests/test_api_gl*.py`, `backend/tests/api_factories.py`, `backend/tests/test_docs_openapi.py`, `docs/api/openapi.json` | P1 |
| P4 GL frontend | `frontend/src/**` | contract above |
| P5 Integration, e2e, scripts | `frontend/tests/e2e/**`, `frontend/playwright.config.ts`, `scripts/**`, `docs/test-evidence/day-02/**` | P1-P4 |
| P6 Reference docs | `DATABASE_DESIGN.md`, `docs/database/**`, `API_SPECIFICATION.md`, `docs/video-series/video-02-accounting.md`, `VIDEO_EVIDENCE_REGISTER.md` | P1-P4 |

The stage lead owns `README.md`, `PROJECT_STATUS.md`, `KNOWN_LIMITATIONS.md`, `ARCHITECTURE.md`, `CHANGELOG.md`, `FINANCIAL_RULES.md`, `TEST_STRATEGY.md`, `docs/architecture/**` and `docs/stage-reports/**`.
