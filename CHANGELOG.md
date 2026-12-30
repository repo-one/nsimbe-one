# Changelog

## Day 9 — Audit, controls and period close (2026-12-02)

### Added
- Migration `0009_day9_audit_controls_close`: 15 tables (control register, tests, sign-offs and evidence;
  attachments; period close attempts and sign-offs; approval matrix; SoD rules; audit findings, actions and evidence;
  compliance obligations and calendar; backup history) and 59 triggers (374 at head): insert-only rows, segregation
  of duties, status steps, cross-company refusal, and the closed-period guard on `ledger_entries`. The downgrade drops
  configuration and refuses while activity rows exist.
- Engines `engines/close` (runs CC1-CC9 on the live ledger, records every attempt with each control's measured
  values, blocks on any failure, closes the period, after which a posting dated in it is rejected; reopen by the
  Finance Director or Group FD with a reason, not the closer), `engines/controls` (evaluators, manual key-control
  tests KC1-KC5, sign-offs, evidence), `engines/access` (approval matrix, SoD rules and report, role matrix),
  `engines/assurance` (findings with actions and remediation, compliance calendar), `engines/audit`
  (`record_audit_event`), `engines/backup` (SQLite online backup, verified by a restore into a temporary database).
- Approval matrix on the earlier approve and release paths: fails closed when no band applies (`approval_matrix_missing`);
  above the band limit 403 `approval_limit_exceeded`; amounts above £1M need the Finance Director or Group FD.
- Seed `day09.1`: 101 permissions (+16), 423 grants (+54), the control register (CC1-CC9 and KC1-KC5 per company),
  approval matrix bands and SoD rules (synthetic), compliance obligations with FY2026/27 occurrences (illustrative
  deadlines, not legal advice). Data quality 42 PASS / 0 FAIL / 30 N/A.
- API: 38 routes (close attempts and reopen, controls and control tests, sign-offs, evidence as base64 JSON, audit log,
  findings and actions, compliance calendar, access/SoD report and access reviews, backups). Every state-changing
  route has a declared permission (`backend/tests/d9_routes.py`, checked against `openapi.json`) and is probed for
  every role lacking it.
- UI: Audit and Controls live (period close with attempt history and each control's measured values, controls and
  control tests with sign-off, audit log, findings with actions and evidence, compliance calendar, access and SoD) and
  Administration > Backups (create, verify). Every navigation destination is now built.
- Scripts: `scripts/build_close_world_db.py`, `scripts/backup_db.py`, `scripts/restore_db.py` (offline restore only).
- Tests: scenario H's close at engine, API and browser level from the YAML (attempt 1 blocked by exactly CC6 and CC8;
  E-J1 approved by a non-preparer and posted; H-J5 clears suspense 2900; attempt 2 passes; P01 Closed; October
  journals rejected; statements unchanged, profit for the period £203,686.92); `backend/tests/close_world.py`;
  e2e specs 28, 29 and 30 with Playwright projects `d9-close` and `d9-after-*`.
- Docs: Day 9 plan, round log, backlog, stage report; database design §15, data dictionary, ERD, API specification
  §28-30, Video 9 script, enterprise comparison (ServiceNow GRC, Diligent).

### Changed
- Day 4's sub-ledger balance includes posted FX revaluation adjustments, so CC4/CC5 reconcile after revaluation.
- Earlier approve paths call the approval matrix; Day 1-8 test worlds install it where they approve.
- Navigation: Audit live, no destination left "not built"; Administration gains Backups; pins for migration head
  0009, 374 triggers, permissions, grants and data-quality counts.
- The shared e2e database's October is closed by spec 29 (project `d9-close`), which runs after every viewport project.

## Day 8 — Reporting and FP&A (2026-11-29)

### Added
- Migration `0008_day8_reporting_fpa`: 12 tables (report definitions, lines and line-accounts; report runs; budgets
  and lines; forecast versions and lines; scenarios and assumptions; management packs and comments) and 47 triggers
  (315 at head) — SoD (budget/forecast approver and pack issuer ≠ preparer), status steps, frozen lines and comments,
  insert-only `report_runs`, cross-company refusal.
- Engines `engines/reporting` (TB columns, P&L with month/YTD/budget/variance, balance sheet with prior month-end,
  indirect cash flow, drill-down to accounts, ledger entries, journals and source documents, integrity block, project
  profitability with a ledger tie-out on Day 6's engine, KPIs, management accounts pack, CSV/ZIP export with a ledger
  fingerprint) and `engines/fpa` (budgets with CSV import, budget versus actual, forecast versions with live actual
  months, what-if scenarios). Nothing stores a balance; every figure is computed from `ledger_entries` on request.
- Seed `day08.1`: 85 permissions (+11), 369 grants, report definitions PL-STD, BS-STD and CF-INDIRECT (70 lines; all
  46 chart accounts mapped); budget CSV fixture for the synthetic MCUK FY2026/27 Budget v1. Data quality 35 PASS /
  0 FAIL / 30 N/A (mapping coverage, report-run parameters hold no figures).
- API: 39 routes (statements, drill, KPIs, project profitability, packs and comments, exports, budgets, variance,
  forecasts, scenarios); SoD 403 `segregation_of_duties`, workflow 409s, audit rows.
- UI: Reporting live (TB, P&L, balance sheet, cash flow — label/amount rows and drill by tap on a phone — drill panel,
  project profitability, management accounts packs with commentary, review, issue/return, print / save as PDF,
  exports) and FP&A live (budgets, budget versus actual, forecasts, scenarios).
- Tests: scenario H (H0-H7: 25-journal posted set, TB, P&L, balance sheet with the retention note, cash flow, figures,
  ledger agreement, shared-DB timing) and scenario F (F1: 24 figures and breakdowns) at engine, API and browser level
  from the YAML; `backend/tests/h_world.py` (isolated H DB built through the app); e2e specs 25, 26 and 27; a third
  backend + Vite pair (8102/5176) for H's statements; `scripts/build_h_world_db.py`.
- Docs: Day 8 plan, round log, backlog, stage report; database design §14, data dictionary, ERD, API specification
  §25-27, Video 8 script, enterprise comparison (Anaplan, OneStream, Power BI).

### Changed
- The shared e2e journey posts H's remaining pre-close journals SC-J1 and H-J1..H-J4 through the app (E-J1 stays
  Proposed, no H-J5, October stays open for Day 9); navigation shows Reporting and FP&A live (1 destination not built
  yet); pins for migration head 0008, 315 triggers, the new permissions, grants and data-quality counts; Playwright's
  phone project has touch enabled.

## Day 7 — Workforce finance (2026-11-28)

### Added
- Migration `0007_day7_workforce_finance`: 17 tables (employees, salaries, pay elements, loans, cost allocations;
  payroll rule sets, runs, run employees, payslip components, run cost allocations; expense categories, reports,
  lines, approvals, reimbursement batches; purchase requisitions and lines), `purchase_orders.requisition_id`, journal
  sources `payroll`, `expense_claim`, `expense_reimbursement` (series PY, EX), counterparty type `employee`, and 86
  triggers (268 at head) — SoD, immutability, the 2240 employee-counterparty rule.
- Engines `engines/payroll` (illustrative calculator, runs, payroll and net-pay journals, adoption of a stand-in
  net-pay journal, loans, memo allocation, liabilities), `engines/expenses` (claims, reimbursement, 2240 balances),
  `engines/ap/requisitions.py` (requisition → Day 3 draft PO), `engines/contractors/cost_flow.py` (read-only).
- Seed `day07.1`: 74 permissions (+13), 326 grants, chart +4 accounts (2240, 6200, 6210, 6220), 250 employees (MCUK
  150, MIEG 62, MPME 38; scenario G's three in pay group `UK-MONTHLY-DEMO`), salaries, pay elements, the 0047
  season-ticket loan (brought forward = H opening 1190), allocation shares, rule set `UK-ILLUSTRATIVE-2026`, 18
  illustrative expense categories, 34 users linked to employees. Data quality 32 PASS / 0 FAIL / 28 N/A.
- API: 47 routes (employees incl. `GET /employees/me`, workforce, rule sets, payroll runs and payslips, net-pay
  adoption, allocation, liabilities and loans, expense claims and reimbursements, 2240 balances, requisitions,
  timesheet cost flow); approvals queue gains payroll runs, both claim stages, reimbursement batches, requisitions;
  journal detail links back to payroll runs, claims and batches.
- UI: Payroll live (runs, run detail with payslips, journal preview and net-pay step, employees, rules, allocation
  memo, liabilities and loans, My pay), Expenses live (claims, claim form usable at 390 px, approvals, reimbursement
  batches, balances), Procurement requisitions, timesheet "Show cost flow".
- Tests: scenario G (36 per-employee values, 12 totals, 11 figures, G-J1, L5 adopted as G-J2) and scenario B (10
  figures, cost-flow links, disputed hours not provided) at engine, API and browser level from the YAML; e2e specs 23
  and 24.
- Docs: Day 7 plan, round log, backlog, stage report; database design §13, data dictionary, ERD, API specification
  §22-24, Video 7 script, enterprise comparison (Workday, SAP SuccessFactors).

### Changed
- Day 4's stand-in L5 is linked to run `PAYROLL-UK-2026-10` as its net-pay journal (no posting); timesheets show a
  cost-flow section; the Day 3 procurement layout gains a Requisitions tab; navigation shows Payroll and Expenses
  live (3 destinations not built yet); pins for migration head 0007, 268 triggers, the new permissions and accounts.

## Day 6 — Construction project finance (2026-11-22)

### Added
- Migration `0006_day6_project_finance` (ADD COLUMN only on existing tables): project master fields (start, planned
  completion, client, project manager, description), contract `billing_basis` and retention terms, milestone
  `planned_on`, customer invoice `invoice_kind` (`standard` / `retention_release`); 10 tables — project budgets and
  lines, project take-ons, project costs/revenue links, variations, forecasts and lines, work in progress, project
  retention — and 50 triggers (182 at head).
- Engines `engines/projects` (budgets, take-on, actual cost from take-on + ledger, commitments from approved POs,
  variations, forecasts, billing, cost-to-cost WIP, margin maths on exact fractions with HALF_UP, retention schedule
  and releases); AR release invoice `create_and_post_retention_release_invoice` (Dr 1100 / Cr 1110, source
  `ar_invoice`); contracts gain `applications` billing and retention terms.
- Seed `day06.1`: 61 permissions (+8 `projects.*`), 269 grants, project master data for all 12 projects; no Day 6
  workflow rows. Data quality 27 PASS / 0 FAIL / 23 N/A ("Project master data", "Project allocation integrity").
- API: 33 routes (portfolio, project finance summary and cost/commitment/billing/WIP/forecast/variation/budget/
  take-on views and workflows, retention schedule and releases); approvals queue gains six project kinds.
- UI: Project Finance live (portfolio, project summary with the 24-figure chain, costs, commitments, budgets,
  variations, forecasts, billing and WIP, retention; release form and detail); contract register retention terms.
- Tests: F's 24 figures and C's releases (C-J3..C-J6, held figures, 31 Oct disclosure) at engine, API and browser
  level from the YAML; spec 22 runs a second backend + Vite pair (8101/5175, demo date 2027-12-31) for C-J4..C-J6.
- Docs: Day 6 plan, round log, backlog, stage report; database design §12, data dictionary, ERD, API specification
  §19-21, Video 6 script, enterprise comparison (Procore, Viewpoint Vista, Sage 300 CRE).

### Changed
- Day 4 balance-sheet reconciliation and the Day 3 retention data-quality check subtract approved retention-release
  invoices from the 1110 sub-ledger; Day 5 contract integrity accepts `applications` contracts without milestones.
- `GET /projects` items gain the AC1 fields; pins for migration head 0006 and 182 triggers; navigation shows
  Project Finance live (5 destinations not built yet).

## Day 5 — FX and treasury (2026-11-18)

### Added
- Migration `0005_day5_fx_treasury`: `journal_headers` rebuilt with sources `fx_revaluation`, `fx_conversion`,
  `intercompany` (series `FX`, `IC`); `exchange_rates` rebuilt (source `synthetic_bar` / `synthetic_demo` /
  `manual`, `created_by_user_id`, insert-only triggers); `payment_batches` and `customer_receipts` rebuilt with
  `bank_account_id` (the 1010-only CHECKs dropped, existing rows backfilled); 6 tables — `fx_revaluations`,
  `fx_revaluation_lines`, `contracts`, `contract_milestones`, `fx_transactions`, `intercompany_transactions` — and
  29 triggers (132 at head).
- Ledger: `propose_subledger_journal` / `approve_and_post_subledger_journal` / `reject_subledger_journal` (a journal
  can wait as Proposed); the GL manual workflow refuses the three new sources.
- Engines `engines/fx` (`convert_currency`, `calculate_realised_fx`, `calculate_unrealised_fx`,
  `calculate_fx_position`, `prepare_fx_revaluation`, approve/reject, realised-FX register, rate maintenance) and
  `engines/treasury` (contracts and milestones with the contract FX summary, currency exposure, FX transactions,
  intercompany funding, cash position, `forecast_liquidity`).
- AP/AR: bank account choice on payment batches and receipts (default: the operating account in the functional
  currency); part receipts on foreign-currency invoices; carrying amount = last posted revaluation; banking
  fee/suspense adjustments on foreign-currency accounts; revaluation lines ignored by reconciliation.
- Seed `day05.1`: chart 42 (1300, 2300), 10 permissions / 35 grants, 496 synthetic demo rates (8 non-EURGBP pairs,
  30 Sep – 30 Nov 2026); no EURGBP row added; ledger still empty. Data quality 26 PASS / 0 FAIL / 18 N/A.
- API: 28 routes (exchange-rate create, revaluations, exposure, realised register, contracts, FX transactions,
  intercompany, cash position, liquidity, settlement bank accounts); AP/AR bank and carrying fields; approvals
  queue gains revaluations, FX transactions and intercompany records.
- UI: FX and Treasury live (cash position, currencies and rates, revaluation, exposure, contracts, FX transactions
  with the realised-FX register, liquidity, intercompany); AP/AR bank-account selects and carrying sections.
- Tests: E, A (FX) and the €2m contract at engine, API and browser level from the YAML; Day 5 screens at four
  viewports with axe; an FX close (prepare, approve, post) in the browser on non-bar MPME data.
- Docs: Day 5 plan, round log, backlog, stage report; database design §11, data dictionary, ERD 6-8, API
  specification §16-18, Video 5 script.

### Changed
- Pins for migration head 0005, chart 42, 504 rates, trigger count 132; AP release dialogs name the bank account;
  the Day 3 "foreign invoices settled in full" receipt rule and the Day 4 "no foreign-currency adjustment" refusal
  are replaced by the Day 5 behaviour.

## Day 4 — Banking and reconciliation (2026-11-18)

### Added
- Migration `0004_day4_banking_reconciliation`: `journal_headers` rebuilt with sources `opening_balance`,
  `bank_charges`, `bank_suspense`, `suspense_clearance` and a one-live-opening-balance-per-company index; `bank_ref`
  on `journal_lines` and `ledger_entries` (tied by the line-equality trigger); 12 banking tables — bank accounts,
  reconciliation rules, statement import mappings, bank statements, bank transactions, reconciliation sessions,
  matches and match items, exceptions, adjustments, suspense items, balance sheet reconciliations — with 18
  triggers that freeze a signed-off reconciliation and keep bank transactions immutable.
- Ledger: opening-balance (take-on) journal through the normal workflow (closed take-on period only, balance-sheet
  accounts, synthetic rate, SoD, new permissions); bank sources through `post_subledger_journal` (series `BK`);
  `account_balance` query.
- Engine `engines/banking`: CSV statement parsing with saved mappings, preview and import (balance check, duplicate
  and overlap refusals), matching R0-R5 of scenario D, manual matches, proposal confirm/reject, match reversal,
  fee and suspense adjustments with approval, suspense register and clearance, submit/sign-off with snapshot,
  balance sheet reconciliations.
- Seed `day04.1`: 7 bank GL accounts (chart 40), 15 bank accounts with rules and a standard CSV mapping, 9
  permissions / 25 grants; ledger still empty. Data quality 24 PASS / 0 FAIL / 13 N/A.
- API: 34 routes (bank accounts, mappings, statements, reconciliations, suspense, balance sheet reconciliations);
  journals accept `source: "opening_balance"`; `bank_ref` on journal lines and ledger rows (stored or from the
  match); approvals queue gains bank adjustments, sign-offs, clearances, opening balances and BSR reviews.
- UI: Banking and Reconciliation live (accounts, statement import with preview, reconciliation workspace with every
  figure, suspense, balance sheet recs); GL shows the new sources and a Bank ref column.
- Tests: scenario D and A's BT-1005 at engine, API and browser level from the YAML; Day 4 screens at four
  viewports with axe.
- Docs: Day 4 plan, round log, backlog, stage report; database design §10, data dictionary, ERD, API
  specification §13-15, Video 4 script.

### Changed
- Day 2/3 tests updated for migration head 0004, chart 40, trigger count 103, the new Bank ref ledger column and
  the live Banking destination; the Day 3 bar API walk moved to `tests/bar_journeys.py` (assertions unchanged).
- `RestrictedState` renders each permission code as its own wrapping element (390 px).

## Day 3 — AP, AR and contractors (2026-11-17)

### Added
- Migration `0003_day3_ap_ar_contractors`: ledger tables rebuilt (source values for sub-ledgers, `source_reference`, counterparty type `contractor`, approver-required CHECKs, 4 hardening triggers) and 21 new tables — exchange rates, suppliers, customers, contractors, assignments, purchase orders and lines, goods receipts and lines, supplier invoices and lines, supplier credit notes, payment batches, supplier payments, payment batch lines, customer invoices and lines, customer receipts, receipt allocations, timesheets and lines — with SoD CHECKs (three different users per payment batch) and 74 document-integrity triggers.
- Ledger: `post_subledger_journal` (AP/AR series, foreign currency, CONVENTIONS §6 rounding residue); counterparty codes checked against master data.
- Engines `engines/ap`, `engines/ar`, `engines/contractors`, `fx_rates`, `numbering`: PO and goods receipts, three-way match, duplicate check, invoice approval posting, credit notes, payment proposal/batches with realised FX, customer invoices with retention, receipts and allocation, debtor ageing, statements, assignments, timesheets with disputed hours, self-billing for approved hours only; carrying amounts from posted journals with adjustment lines on clearing.
- Seed `day03.1`: 180 suppliers, 35 customers, 120 contractors with assignments (incl. all bar parties and ASG-UK-2026-031), the 8 synthetic EURGBP rates, 21 permissions; ledger still empty. Data quality 20 PASS / 0 FAIL / 10 N/A, with sub-ledger ↔ control-account checks.
- API: 75 routes (suppliers, customers, contractors, assignments, timesheets, purchase orders, goods receipts, supplier invoices, credit notes, payment batches, customer invoices, receipts, debtor ageing, statements, approvals, exchange rates); `Me.permissions_by_company`; `source_document` on journals.
- UI: Accounts Payable, Procurement, Accounts Receivable and Approvals live; per-entity gating; GL journal detail shows source documents and transaction currency/amount/rate.
- Tests: bar A, B, C at engine, API and browser level from the YAML; Day 3 screens and axe at four viewports.
- Docs: Day 3 plan, round log, backlog, database design §9, data dictionary, ERD, API specification §10-12, Video 3 script.

### Changed
- Day 2 backlog B2-P1-1..5 (ledger database hardening) and B2-P4-5, -7, -8, -10 closed.
- Day 1/2 tests updated for migration head 0003, route set, navigation counts, real counterparty codes; Vitest per-test timeout 20 s and async-read races fixed.

## Day 2 — General ledger and accounting (2026-11-17)

### Added
- Migration `0002_day2_general_ledger`: `projects`, `chart_of_accounts`, `journal_sequences`, `journal_headers`, `journal_lines`, `ledger_entries`, with CHECKs (incl. approver <> preparer), a partial unique index (one live reversal per journal) and 7 SQLite triggers that make posted journals, their lines and ledger entries immutable.
- Ledger engine `backend/app/engines/ledger/`: HALF_UP conversion, `validate_journal()` (double entry, per-currency balance, conversion check, control-account counterparty, dimensions, open-period rule), workflow (draft, submit, approve, reject, post, reverse) with segregation of duties, gapless `MJ-{UK|EU|ME}-YYYY-MM-NNNN` numbering, audit rows, trial balance and account ledger.
- Seed `day02.1`: the 33 bar accounts (CONVENTIONS §8, 1110 "Contract asset – retentions"), 12 projects, 7 GL permissions with per-role grants (`gl_access.py`); the ledger starts empty. `--reset` works on a database with posted journals. New data-quality checks (chart, projects, exact grants, one role per user, empty ledger, period names, October start).
- API: `/accounts`, `/projects`, `/journals` (list, get, create, update, submit, approve, reject, post, reverse), `/ledger`, `/trial-balance`; per-entity permissions; 422 `journal_rejected` with reasons and imbalance.
- UI: General Ledger live — journals list, journal entry with live totals and imbalance text, journal detail with approval actions, chart of accounts, account ledger, trial balance.
- Tests: engine, migration, triggers, workflow and API tests; the bar scenario at engine, API and browser level, all reading the frozen bar YAML; Playwright bar journey and GL screen checks at four viewports with axe.
- Docs: Day 2 plan, data dictionary and ERD for the GL tables, API specification for the 13 endpoints, Video 2 script, round log and backlog.

### Changed
- `requirements.txt`: `pytest-xdist==3.8.0`, `PyYAML==6.0.3`. Day 1 tests that pinned migration head 0001, the protected-route list and navigation counts now include Day 2.
- `docs/financial-rules/bar/` (frozen bar v2) is committed unchanged.


## Day 1 — Foundation and company infrastructure (2026-11-16)

### Added
- Repository layout, FastAPI backend, SQLite via SQLAlchemy 2 and Alembic (migration `0001_day1_foundation`, 13 tables, foreign keys enforced on every connection, WAL).
- Deterministic demo seed `day01.2` (`python -m app.demo_data.seed`): 3 legal entities (MCUK GBP, MIEG EUR, MPME AED), 4 currencies, 15 departments, 39 cost centres, 13 roles, 6 permissions, 37 users and 108 monthly financial periods. A data-quality report runs in the seed transaction and fails it on any FAIL.
- Financial year 1 October to 30 September for all entities, matching the frozen bar (`CONVENTIONS.md` s.2): FY2025/26 closed, FY2026/27 open to the demo month, later periods future.
- API `/api/v1`: health, sign-in/sign-out/me with server-side sessions (scrypt password hashes, HttpOnly cookie), companies, departments, cost centres, financial periods, currencies, users, roles. Company isolation is enforced server-side; sign-in and sign-out are audited.
- React/TypeScript/Vite/Tailwind frontend: sign-in, company selector with group view, Finance Home, read-only Administration (users, roles, organisation, calendar), responsive layouts at 1920, 1440, 768 and 390 px.
- Tests: Pytest (migration, constraints, security, seed, data quality, API, permissions, OpenAPI drift), Vitest, Playwright on installed Edge at four viewports with axe accessibility scans.
- Scripts: `setup.ps1`, `reset-db.ps1`, `dev.ps1`, `versions.ps1`. Reference docs: architecture, database design, data dictionary, ERD, API specification and OpenAPI export, demo data specification, test strategy, known limitations, video 1 script and evidence register.

### Changed
- Seed `day01.1` -> `day01.2`: financial periods moved from calendar years to the October-September year (product-owner decision, 2026-11-16).
