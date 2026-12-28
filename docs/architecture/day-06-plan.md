# Day 6 plan and contract (stage lead)

Status: binding for every Day 6 builder and critic. Only the stage lead edits this file.
Spec sources: `MASTER_BUILD_PROMPT.md` PART 0A, 3.5, 4.3 (C, F), 5.2 (Projects and
contracts), 5.3, 6 (Project finance), 7, 8 (8.1, 8.5), 9 Day 6, 10.9 (Video 6), 12, 13, 14.2 (Project profitability),
14.3; `APPLICATION_BUILDING_STANDARD.md`; `docs/architecture/day-01-plan.md` … `day-05-plan.md` (still binding where
Day 6 does not change them).

## The bar (frozen, v2) — never edit `docs/financial-rules/bar/`

Day 6 bar items (0A.3): **F (project overrun)** and **C (retention release)**. Files: `scenario-F.{md,yaml}`,
`scenario-C.{md,yaml}`, `CONVENTIONS.md` §3 (minor units, `HALF_UP`; **percentages to 2 dp `HALF_UP` from unrounded
values**), §6 (journal lines, counterparty on 1100), §8 (chart: **1110 "Contract asset – retentions"**), §9 (retention is
a contract asset reclassified to 1100 on each certificate; **progress measure = cost-to-cost**, no wasted cost or
uninstalled materials in F).

Tests load the YAML from the bar folder and assert against it at run time. They never copy bar figures, identifiers,
dates or rates into test code. A suspected bar error stops the piece and goes to the product owner (gauntlet limit 7).

### Percentage-of-completion basis (CONVENTIONS §9 policy, named as required)
**Cost-to-cost input method**: % complete = actual cost to date ÷ revised estimated total cost (EAC), carried as an
exact fraction. Earned revenue = `HALF_UP(revised contract value × actual ÷ EAC)` to the minor unit; the displayed %
is `HALF_UP` to 2 dp of the same exact fraction. Capped at 100 %. No cost is excluded on Day 6 (wasted cost and
uninstalled materials are not modelled; F states there are none). Illustrative only, not a full IFRS 15 implementation
(PART 8.5) — the UI says so.

### Exactly what Day 6 asserts (the gate)

| Scenario | Asserted on Day 6 (from the YAML) | Not asserted on Day 6 (owner) |
|---|---|---|
| F | Every row of `expected.figures` (24 keys) for project BTH / contract `inputs.project.contract` at `inputs.reporting_date`, from the project-finance engine, API and browser: contract value, original budget, original margin and %, actual cost to date (and its four-category breakdown from `inputs.actual_cost_breakdown`), open commitments (and its two-category breakdown), actual + committed, over original budget, **overrun flag true**, uncommitted estimate, **EAC**, **ETC**, forecast overrun and % of budget, **revised margin and %**, margin erosion and pp, onerous provision 0, % complete, earned revenue, earned margin, billed, contract asset (under-billed). `expected.journals` is empty: **no journal is posted for F** (assert none). | Project profitability in reporting (Day 8). |
| C (release) | **C-J3** every line (account, side, currency, transaction amount, rate, functional amount, customer on both lines, project TIU on the 1110 line, line order), GL date = `retention_release_1.certificate_date`, release invoice number `retention_release_1.release_invoice`, certificate `retention_release_1.certificate`, Posted. Figures `release_1_2026_11_20_minor`, `retention_held_after_release_1_minor`. **C-J4** (receipt of the release invoice, invoice dimension = `INV-UK-1240`), **C-J5** (certificate `MGD-TIU-001`, invoice `INV-UK-1452`), **C-J6**, `release_2_2027_11_22_minor`, `retention_held_after_release_2_minor` (0), `total_cash_received_for_invoice_minor`. **Disclosure at 2026-10-31**: retention held `retention_held_2026_10_31_minor`, of which due after more than one year = `release_2_2027_11_22_minor` (its expected date falls after 2027-10-31), shown on the retention schedule. C-J1/C-J2 unchanged (re-read, never re-posted in the shared e2e DB). | C-J1/C-J2 posting (Day 3, done). H's balance-sheet note (Day 8). |

Journal `description` strings in the YAML are labels, not figures; not asserted.

### How F's state comes into being (lead decision D1)

F's BTH contract dates from 2024 (`CT-UK-2024-011`). Its £7,200,000.00 actual cost and £7,500,000.00 billing were posted
in FY2024/25–FY2025/26, which are **closed and not in this ledger**: the system's ledger starts with the Day 4
opening-balance (take-on) journal at 30 Sep 2026, whose income and expense accounts are already closed to retained
earnings (H). Scenario H has no BTH line in October and its closing TB is a bar figure, so BTH's history **must not**
be posted to the MCUK October ledger. Therefore:

- **Project take-on (brought forward).** A project's pre-go-live job-cost history is entered as a **project take-on**
  dated on or before 2026-09-30 (a closed period, before `FIRST_OPEN_DATE`): cost to date by category and billed to
  date, prepared by a Project Accountant and approved by a different user (FC/FD). It is a **sub-ledger record, not a
  journal**; every screen labels it "Brought forward at go-live (30 Sep 2026) — not posted to this ledger".
  One approved take-on per project. This is the standard construction-system migration of job-cost history
  (Procore/Vista/Sage 300 CRE job-cost history import); it is the only way F's history can coexist with H.
- **Actual cost to date** = approved take-on cost + **posted ledger entries** carrying the project on an account of
  type `cost_of_sales` or `expense`, GL date ≤ as-at. Every actual-cost line is traceable: take-on line → take-on
  record; ledger line → journal number and line (link). FX accounts (type finance) are never project cost (A).
- **Equivalence proof (engine, isolated DB):** P2 also builds F with **no take-on**, posting the £7.2m by category as
  October journals with project BTH and billing £7.5m through AR invoices, and asserts the same 24 figures. So the
  figures come from the ledger whenever the ledger holds the history.
- **Commitments** come from Day 3 purchase orders (below). F's £3.1m are two approved MCUK POs for BTH (non-bar order
  dates 2026-10-12 and 2026-10-19, before the reporting date): a subcontract order (account 5200, a `subcontractor`
  supplier) £2,350,000.00 and a materials order (5100) £750,000.00. Not posted (PO approval posts nothing).
- **Uncommitted estimate** comes from an approved project forecast dated 2026-10-31.
- **Original budget** and **contract value** come from an approved original budget and the registered contract.
- Non-bar demo inputs (not bar figures; tests take them from `backend/tests/fixtures/day6_demo.yaml`, which P2 writes
  and every Day 6 test and journey reuses — its totals must equal the bar inputs, asserted):
  BTH contract signed 2024-06-14, billing basis `applications`, retention 0.00 % (the bar's opening TB has no BTH
  retention); budget split materials 3,000,000.00 / subcontract 5,200,000.00 / labour 900,000.00 /
  plant_and_preliminaries 400,000.00 / contingency 500,000.00 (= £10,000,000.00); forecast uncommitted split labour
  250,000.00 / plant_and_preliminaries 200,000.00 (= £450,000.00); PO suppliers `SUP-UK-MIDCV` (subcontract) and a
  seeded MCUK materials supplier. TIU contract `CT-UK-2025-004` value £8,400,000.00 (demo), signed 2025-03-03,
  billing `applications`, retention 5.00 %, release 1 share 50.00 %, defects period 12 months, expected practical
  completion 2026-11-20.

### How C's releases are demonstrated (lead decision D2 — future periods)

In the seed only **Oct and Nov 2026 are open**; Dec 2026 onward is **future**. C-J3 (2026-11-20) is in an open period.
C-J4 (2026-12-18), C-J5 (2027-11-22) and C-J6 (2027-12-20) fall in future periods. **No Day 6 code or test opens a
future period in the shared demo database or the shared e2e database.**
- **Shared e2e DB (browser, spec 20):** C-J3 is posted through the app (certificate PC-TIU-001 → release invoice
  INV-UK-1240 → approval). Held after release 1 = £12,500.00. The retention schedule at 2026-10-31 shows held
  £25,000.00, of which £12,500.00 due after more than one year. The schedule also shows release 2 **expected**
  (not posted).
- **Engine and API (isolated test DBs):** the test sets Dec 2026, Nov 2027 and Dec 2027 to `open` with the existing
  test helper (`gl_world.set_period_status`) in its own temporary database, then posts C-J3 → C-J4 → C-J5 → C-J6
  through the engines / HTTP API and asserts every line and figure.
- **Browser, second database (spec 22):** Playwright starts a **second backend + Vite pair** (ports 8101/5175) on its
  own temporary database seeded with `NSIMBE_DEMO_DATE=2027-12-31` (the existing demo-date setting: every period from
  Oct 2026 to Dec 2027 is then open by the existing period-status rule). Spec 22 (desktop-1920 only) creates C-J1/C-J2
  through the API helper, then walks C-J3, C-J4, C-J5, C-J6 in the browser and asserts every line and figure. The
  shared demo/e2e databases are untouched. If P7 finds this infeasible it stops and reports to the lead (no silent
  downgrade).

## Day 6 acceptance criteria

- AC1 **Project records**: projects gain start date, planned completion date, client (customer), project manager
  (user), description (seeded for all 12, demo master data). Status `active`/`completed`/`on_hold` unchanged.
  Reporting currency of every project figure = the **company's functional currency** (stated on screen).
- AC2 **Contracts (extend Day 5)**: `billing_basis` `milestones` (Day 5 rule: ≥1 milestone, shares 100.00, amounts add
  to value) or `applications` (interim applications; milestones optional); retention terms: rate (0-20 %, 2 dp),
  release-1 share (default 50.00 %), defects period months (default 12), expected practical completion date; milestone
  `planned_on` (optional). Day 5 contracts read as `milestones` with retention 0. Day 5 behaviour and the €2m figures
  unchanged.
- AC3 **Budgets**: one **original** budget per project (lines by cost category; total = Σ lines > 0), prepared
  (`projects.budgets.prepare`) and approved by a different user (`projects.finance.approve`); approved budgets are
  immutable. **Current budget** = original + approved variations' cost change (effective date ≤ as-at).
- AC4 **Cost categories** (fixed, `engines/projects/categories.py`): `materials` (5100), `subcontract` (5200), `labour`
  (6000, 6010, 6020, 6100, 6110), `plant_and_preliminaries` (6300, 6700, 6800), `other` (every other cost_of_sales or
  expense account), and `contingency` (budget and forecast only). Mapping by account code; stated on screen.
- AC5 **Actual costs** (D1): take-on + ledger; per category; every line traceable (take-on record / journal number,
  line, account, GL date, counterparty, reference). Only **posted** entries; reversals net.
- AC6 **Commitments** (`calculate_project_commitments`): for each **approved** PO (order date ≤ as-at; not
  cancelled/closed) line carrying the project: open committed = line amount − approved supplier-invoice lines matched
  to it with invoice GL date ≤ as-at (never < 0); also shown: received (GRN) value and invoiced value. Category from
  the line account (5200 → subcontract). Foreign-currency POs converted at the as-at rate (`rate_for`; missing →
  the line is listed with "no rate for {pair} on {date}" and excluded from totals, flagged). **Actual and committed are
  never mixed** (PART 8.5): committed is not in the ledger; "actual + committed" is a labelled sum only.
- AC7 **Variations** (`calculate_variation_impact`): `VO-{project code}-{NNN}`; description, revenue change and cost
  change (signed minor, at least one non-zero), effective date; pending → approved/rejected (approver ≠ preparer).
  Approved: revised contract value and current budget change from the effective date; pending: shown as "Not approved
  — not in the forecast". Impact = change in contract value, budget, forecast margin.
- AC8 **Forecasts**: a forecast (forecast date, uncommitted estimate to complete by category, commentary) prepared
  (`projects.forecasts.prepare`) and approved (≠ preparer). The latest approved forecast dated ≤ as-at gives the
  uncommitted estimate (none → 0, stated). On approval the computed figures are snapshotted (forecast history).
- AC9 **Cost to complete and margin** (`calculate_cost_to_complete`, `calculate_project_margin`): EAC = actual +
  committed + uncommitted; ETC = EAC − actual; forecast overrun = EAC − original budget, % of original budget;
  original margin = contract value (original, before variations) − original budget, % of it; revised margin =
  revised contract value − EAC, % of revised contract value; margin erosion = original − revised margin, pp =
  difference of unrounded %; **overrun flag** = actual + committed > original budget (bar wording); also shown:
  over current budget. Onerous provision = max(0, EAC − revised contract value) (display only, not posted; stated).
  Division by zero → figure null with a reason, never 0.
- AC10 **Revenue and WIP**: billed to date = take-on billed + functional gross of approved **standard** customer
  invoice lines carrying the project (GL date ≤ as-at); retention-release invoices are not billing. Earned revenue
  (cost-to-cost, above); earned margin; contract position = earned − billed (> 0 contract asset "under-billed / WIP",
  < 0 contract liability "over-billed"). Ledger revenue (4000 with the project) shown separately. **WIP valuation**:
  per project and period, a stored snapshot of these figures at the period end, prepared (`projects.wip.prepare`) and
  approved (≠ preparer), immutable once approved, one live per project and period. **No WIP journal is posted on
  Day 6** (stated: F has no journal; H-J4 is the bar's only WIP journal).
- AC11 **Retention** (`calculate_retention`): per contract, retention held = Σ signed 1110 ledger entries with the
  contract's customer and project, GL date ≤ as-at (exactly one active contract per customer+project is required for
  retention actions: else 409 `retention_contract_ambiguous`). **Release** on a certificate: type
  `practical_completion` (tranche 1: `HALF_UP(held × release-1 share)`) or `making_good_defects` (final: all remaining
  held); certificate number, certificate date (= release invoice date = GL date), release invoice number (manual, Day 3
  `INV` series rules); prepared (`projects.retention.prepare`) and approved (≠ preparer, `projects.finance.approve`).
  Approval creates and posts a customer invoice of kind `retention_release` (gross = due = release, retention 0) whose
  journal (source `ar_invoice`) is: Dr 1100 (customer, reference invoice number) / Cr 1110 (customer, project,
  reference invoice number) — C-J3/C-J5. Its receipt uses the **Day 3 AR receipt flow unchanged** (C-J4/C-J6). One
  release per certificate type per contract; nothing to release → 409 `no_retention_held`.
- AC12 **Retention schedule and disclosure**: per contract and company at an as-at date: held; tranches with expected
  dates (tranche 1: PC certificate date if released, else expected practical completion; tranche 2: MGD date if
  released, else (actual or expected PC date) + defects months) and amounts (unreleased tranche 1 = `HALF_UP(held ×
  share)`, tranche 2 = held − tranche 1); **due after more than one year** = Σ unreleased tranche amounts whose
  expected date is after as-at + 1 year; released tranches with invoice, journal and receipt status.
- AC13 **Traceability (Day 6 acceptance)**: from every project figure a user can reach its sources — actual cost
  lines → journal (or take-on), commitments → PO and lines, billing → customer invoices (or take-on), revenue → ledger
  lines, retention → 1110 entries and release journals, variations, forecast, budget; and from a journal line back to
  its project. Project costs and revenue reconcile: Σ category actuals = actual total; ledger part = Σ ledger entries
  for the project on cost accounts (shown).
- AC14 **Security**: permissions per company; SoD (approver ≠ preparer) in engine, API and database CHECKs; audit rows
  (`project_budget`, `project_take_on`, `project_variation`, `project_forecast`, `work_in_progress`,
  `project_retention`, `contract`: `.created|prepared|approved|rejected|posted`).
- AC15 **UI**: **Project Finance** destination live (`/projects`, navigation id `projects`); loading, empty, error
  (retry), permission-restricted states; 1920/1440/768/390 px; keyboard operable; axe no serious/critical.
- AC16 **Tests**: Pytest, Vitest, Playwright pass with actual output recorded; Day 1-5 suites still pass.
- AC17 **Honesty (PART 8)**: illustrative revenue recognition labelled; take-on labelled not-in-ledger; committed
  never shown as actual; onerous provision and WIP labelled not posted; not-built items stated.

## Fixed decisions

- Same stack, interpreter and conventions as Days 1-5. Python: `backend\.venv\Scripts\python.exe` (absolute path).
  Builders never point Alembic or the seed at `data/db/nsimbe.sqlite3`: temp databases only.
- One Alembic revision `0006_day6_project_finance`, `down_revision = "0005_day5_fx_treasury"`, written whole by P1.
  Prefer `ALTER TABLE … ADD COLUMN` for new columns on existing tables (projects, contracts, contract_milestones,
  customer_invoices); rebuild only if SQLite forces it (then recreate every trigger). Upgrade from a populated Day 5
  DB keeps every row and trigger; downgrade to 0005 works with no Day 6 rows and refuses clearly otherwise.
- Money: integer minor units; signed only where stated. Percentages: strings, 2 dp, `HALF_UP`, from exact `Decimal`
  fractions. No float anywhere (frontend included: BigInt/strings).
- **No new journal source.** Release invoices post with source `ar_invoice`. `customer_invoices.invoice_kind IN
  ('standard','retention_release')` default `standard`; the generic AR draft API refuses `retention_release` (only the
  retention workflow creates them). A release invoice has one line: account 1110, project, amount = release.
- Numbering: variations `VO-{project}-{NNN}` per project; budgets, take-ons, forecasts, WIP and releases use ids plus
  the business keys above (no new series). Release invoice numbers follow Day 3 `INV` manual-number rules.
- As-at default on screens: the demo date; every figure endpoint takes `as_at`.
- **Demo actors (MCUK).** Contracts, budgets, take-on, forecasts, WIP: `hannah.doyle` (Project Accountant)
  prepares; approvals by `richard.ashworth` (FC) — budget, take-on, WIP; `james.holloway` (FM) — forecast,
  variations. BTH POs: `hannah.doyle` raises, `james.holloway` approves (as A's PO). Retention: `emma.whitfield` (AR
  officer) prepares the release, `james.holloway` approves (as C-J1); receipts C-J4/C-J6: `emma.whitfield` records,
  `richard.ashworth` approves (as C-J2). Variation demo (pending, BTH): `rachel.stanton` (PM) prepares; it stays
  pending and must not change any F figure.

### Permissions added on Day 6 (judged per company)
| code | granted to |
|---|---|
| `projects.finance.read` | GROUP_FD, FD, FC, FM, PROJECT_ACCOUNTANT, PROJECT_MANAGER, AUDITOR |
| `projects.budgets.prepare` | FC, PROJECT_ACCOUNTANT |
| `projects.take_on.prepare` | FC, PROJECT_ACCOUNTANT |
| `projects.forecasts.prepare` | PROJECT_ACCOUNTANT, PROJECT_MANAGER |
| `projects.variations.prepare` | PROJECT_ACCOUNTANT, PROJECT_MANAGER |
| `projects.wip.prepare` | PROJECT_ACCOUNTANT |
| `projects.retention.prepare` | PROJECT_ACCOUNTANT, AR_OFFICER |
| `projects.finance.approve` | GROUP_FD, FD, FC, FM |
Existing `projects.read`, `contracts.read`, `contracts.manage` unchanged (contract retention terms need
`contracts.manage`). AUDITOR read-only. SYS_ADMIN, EMPLOYEE, AP/AR officers get no project-finance read (AR officer
gets retention prepare and sees retention through it).

## Tables (migration 0006, P1)

Builders may add columns, indexes or triggers with a reason; may not drop these. All `*_minor` integers.
- `projects` + `start_on`, `planned_completion_on`, `client_customer_id` NULL FK customers, `project_manager_user_id`
  NULL FK users, `description`.
- `contracts` + `billing_basis IN ('milestones','applications')` default `milestones`, `retention_rate` text 2 dp
  (0-20) default `0.00`, `retention_release_1_share` text 2 dp (0 < s < 100) default `50.00`,
  `defects_period_months` int (0-60) default 12, `expected_completion_on` NULL.
  `contract_milestones` + `planned_on` NULL.
- `customer_invoices` + `invoice_kind IN ('standard','retention_release')` default `standard`.
- `project_budgets(id, project_id, budget_type IN ('original'), total_minor > 0, status IN
  ('pending_approval','approved','rejected'), notes, prepared_by/at, approved_by/at, rejected_by/at, rejection_reason,
  CHECK approved_by <> prepared_by; partial UNIQUE(project_id, budget_type) WHERE status <> 'rejected')`;
  `project_budget_lines(id, budget_id, category, amount_minor ≥ 0, UNIQUE(budget_id, category))`.
- `project_take_ons(id, project_id, take_on_date (must fall in a closed period of the project's company — trigger),
  reference, notes, status, prepared/approved/rejected
  …, partial UNIQUE(project_id) WHERE status <> 'rejected')`; `project_costs(id, take_on_id, project_id, category,
  amount_minor ≥ 0, description)` (b/f cost by category); `project_revenue(id, take_on_id, project_id, kind IN
  ('billed'), amount_minor ≥ 0)`.
- `project_variations(id, project_id, contract_id NULL, variation_number UNIQUE, description, revenue_change_minor,
  cost_change_minor, effective_on, status, prepared/approved/rejected …, CHECK not both zero)`.
- `project_forecasts(id, project_id, forecast_date, commentary, status, prepared/approved/rejected …, snapshot columns
  set on approval: actual_minor, committed_minor, uncommitted_minor, eac_minor, revised_margin_minor)`;
  `project_forecast_lines(id, forecast_id, category, uncommitted_minor ≥ 0, UNIQUE(forecast_id, category))`.
- `work_in_progress(id, project_id, period_id, valuation_date, contract_value_minor, actual_minor, eac_minor,
  percent_complete text, earned_revenue_minor, billed_minor, contract_position_minor, onerous_provision_minor, status,
  prepared/approved/rejected …, journal_id NULL (always NULL on Day 6), partial UNIQUE(project_id, period_id) WHERE
  status <> 'rejected')`.
- `project_retention(id, contract_id, project_id, customer_id, certificate_type IN
  ('practical_completion','making_good_defects'), certificate_number, certificate_date, held_before_minor,
  release_minor > 0, release_invoice_number, customer_invoice_id NULL UNIQUE, status IN
  ('pending_approval','posted','rejected'), prepared/approved/rejected …, partial UNIQUE(contract_id,
  certificate_type) WHERE status <> 'rejected')`.
Triggers: approved/posted records immutable; lines of an approved budget/forecast/take-on frozen; take-on date in a
closed period; SoD CHECKs; no deletes of approved rows. Not built (stated): `project_phases`,
`project_cost_allocations`, a `project_commitments` copy table (commitments are read live from POs).

## Engines (PART 6; UI-agnostic; DB session in, no HTTP; caller owns the transaction)
`engines/projects/` — `categories.py`, `budgets.py` (`calculate_project_budget`), `take_on.py`, `actuals.py`
(`calculate_project_actuals`, with traceable lines), `commitments.py` (`calculate_project_commitments`),
`variations.py` (`calculate_variation_impact`), `forecasts.py`, `margin.py` (`calculate_cost_to_complete`,
`calculate_project_margin`, `project_finance_summary(session, project_id, as_at)` returning every F key), `wip.py`,
`retention.py` (`calculate_retention`, `retention_schedule`, `prepare_retention_release`,
`approve_retention_release`, `reject_retention_release`). Contract extension in `engines/treasury/contracts.py`.
Errors: `DocumentError`. Every workflow call writes `audit_logs`.

## API contract (`/api/v1`; Day 1 error envelope; Day 3 conventions)
404 inaccessible; 403 `forbidden`; 403 `segregation_of_duties`; 409 `invalid_status`; 409 `period_not_open`.
Responses carry server-computed `allowed_actions`; lists `{items, total}`. `frontend/src/types/projects.ts` (written by
P6 from this contract) is the response-shape contract the API maps to (as Day 5).

| Area | Endpoints |
|---|---|
| Portfolio | `GET /project-finance?company_id=&as_at=` (per project: contract value, budgets, actual, committed, EAC, revised margin and %, overrun flag) |
| Project | `GET /projects/{id}/finance?as_at=` (every F key + reasons for nulls), `GET /projects/{id}/cost-report?as_at=` (per category: original and current budget, actual, committed, uncommitted, EAC, variance), `GET /projects/{id}/actual-costs?as_at=&category=` (traceable lines), `GET /projects/{id}/commitments?as_at=`, `GET /projects/{id}/billing?as_at=` |
| Budgets | `GET /projects/{id}/budgets`, `POST /projects/{id}/budgets`, `POST /project-budgets/{id}/approve`, `…/reject` `{reason}` |
| Take-on | `GET /projects/{id}/take-on`, `POST /projects/{id}/take-on`, `POST /project-take-ons/{id}/approve`, `…/reject` |
| Variations | `GET /projects/{id}/variations`, `POST /projects/{id}/variations`, `POST /project-variations/{id}/approve`, `…/reject` |
| Forecasts | `GET /projects/{id}/forecasts`, `POST /projects/{id}/forecasts`, `POST /project-forecasts/{id}/approve`, `…/reject` |
| WIP | `GET /work-in-progress?company_id=&period_id=`, `POST /projects/{id}/wip` `{period_id}`, `GET /work-in-progress/{id}`, `POST …/{id}/approve`, `…/reject` |
| Retention | `GET /contracts/{id}/retention?as_at=` (schedule, tranches, disclosure), `GET /retention?company_id=&as_at=` (company schedule and totals), `POST /contracts/{id}/retention-releases`, `GET /retention-releases/{id}`, `POST /retention-releases/{id}/approve`, `…/reject` |
| Contracts | `POST /contracts` accepts billing basis, retention terms, expected completion, milestone `planned_on`; `GET` returns them |
| Approvals | `GET /approvals` adds pending budgets, take-ons, variations, forecasts, WIP, retention releases awaiting the caller |

## Frontend contract
- Live destination **Project Finance** (`/projects`; navigation id `projects`): portfolio (as-at; per project status,
  contract value, current budget, actual, committed, EAC, revised margin %, overrun shown in text + icon, not colour
  alone). `?entity=` preserved; group view asks for an entity.
- Project page tabs: **Summary** (the 14.2 project-profitability chain: budget → commitments → actuals → revenue →
  variations → forecast margin; every F figure with a stable test id `pf-<yaml key>`; POC basis statement),
  **Costs** (category table; actual-cost lines with journal links / take-on label), **Commitments** (PO lines, links
  to POs), **Billing and WIP** (billing lines, contract position, WIP valuations and prepare/approve), **Variations**,
  **Forecasts**, **Budget** (+ take-on), **Retention** (schedule, disclosure, release form, release detail with
  journal and receipt status).
- Contracts (Treasury pages, Day 5): register form gains billing basis, retention terms, expected completion; detail
  shows them and links to the project.
- Approvals page lists the new kinds. Money from strings/BigInt; currency shown; Dr/Cr, over/under as text.

## Pieces and file ownership
Git: builders and critics run **no state-changing git commands**. The lead stages explicit paths only.
**Suite lock (Day 6):** every full Pytest, Vitest or Playwright run goes through
`<build-notes folder>\run_locked_d6.py`
(same lock directory as Days 4-5; stale only when the owner process is gone). `pytest -n 3`. One Playwright run at a
time. **Until Day 5's gate Playwright run has finished (`docs/stage-reports/day-05.md` records it), nobody edits
`frontend/**` or runs Playwright** (its Vite server serves the files live).

| Piece | Owner files | Depends on |
|---|---|---|
| P1 Schema, models, permission codes | `backend/migrations/versions/0006_day6_project_finance.py` (whole), `backend/app/models/**` (new `models/project_finance.py`; `projects.py`, `treasury.py`, `receivables.py`, `__init__.py`), `backend/app/permissions/codes.py` (constants only), `backend/tests/test_d6_schema*.py`, migration-head/trigger-count pins in older tests | none |
| P2 Project finance engines | `backend/app/engines/projects/**` except `retention.py`, `backend/tests/test_project_*.py`, `backend/tests/project_world.py`, `backend/tests/fixtures/day6_demo.yaml`, `backend/tests/test_d6_bar_f.py` | P1 |
| P3 Contracts and retention | `backend/app/engines/projects/retention.py`, `backend/app/engines/treasury/contracts.py`, `backend/app/engines/ar/**`, `backend/tests/test_d6_retention*.py`, `backend/tests/test_d6_bar_c.py`, Day 3/5 AR and contract tests it must adapt | P1 (P2's `project_world.py` / fixture read-only) |
| P4 Seed `day06.1` and data quality | `backend/app/demo_data/**`, `backend/tests/test_seed*.py`, `test_data_quality*.py`, seed/permission-count pins, `DEMO_DATA_SPECIFICATION.md` | P1 |
| P5 Day 6 API | `backend/app/api/**`, `schemas/**`, `services/**`, `permissions/**` (except P1's constants), `main.py`, `backend/tests/test_api_*.py` (new `test_api_projects*.py`, `test_api_d6_bar.py`), `api_factories.py`, `bar_journeys.py` (Day 6 walk), `docs/api/openapi.json` | P2-P4 |
| P6 Frontend Project Finance | `frontend/src/features/projects/**`, `frontend/src/services/projectsApi.ts`, `frontend/src/types/projects.ts`, projects entries in `App.tsx`/`app/navigation.ts`, contract form/detail in `features/treasury/ContractsPages.tsx` (+ its tests, `types/treasury.ts` contract fields), `features/approvals/**`, tests beside them | contract above; after Day 5's Playwright run |
| P7 Integration, e2e, scripts | `frontend/tests/e2e/**` (new `20-project-bar-journey.spec.ts`, `21-d6-screens.spec.ts`, `22-retention-future-periods.spec.ts`, `support/d6.ts`), `frontend/playwright.config.ts`, `scripts/**`, `docs/test-evidence/day-06/**` | P1-P6 |
| P8 Reference docs | `DATABASE_DESIGN.md`, `docs/database/**`, `API_SPECIFICATION.md`, `docs/video-series/video-06-project-finance.md`, `VIDEO_EVIDENCE_REGISTER.md`, `docs/enterprise/day-06-project-finance-comparison.md` (Procore, Viewpoint Vista, Sage 300 CRE; unsourced claims flagged) | P1-P7 |

The stage lead owns `README.md`, the Day 6 section of `PROJECT_STATUS.md`, `KNOWN_LIMITATIONS.md`, `ARCHITECTURE.md`,
`CHANGELOG.md`, `FINANCIAL_RULES.md`, `TEST_STRATEGY.md`, `docs/architecture/**` and `docs/stage-reports/**`.

### E2E ordering rules (shared e2e DB)
- Day 6 specs run after spec 19. Nothing Day 6 posts may touch MCUK October ledger balances (H), MCUK 1010 (spec 16's
  guard), or MIEG (empty entity in specs 15/17). C-J3 (Nov 2026, Dr 1100 / Cr 1110) is the only Day 6 journal in the
  shared e2e DB. BTH's POs, budget, take-on, forecast, WIP and contract post nothing.
- E-J1 stays **Proposed** (Day 9). The L5 payroll stand-in and the opening-balance journal are untouched.

### Notes for later days
- Day 8 (F project profitability) reuses `project_finance_summary` and the take-on; Day 9 may add WIP journals.
