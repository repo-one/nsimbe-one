# Day 8 plan and contract (stage lead)

Status: **BINDING** (Phase B, 2026-11-28). Written in Phase A on 2026-11-28; bound at GO ("GO: Day 7 passed at
1a5c252"). The Phase B checks and their results are in "Phase B adjustments" (end of file) and override anything
above them. The product owner's answers (defaults, relayed by the coordinator): Q1 yes, Q2 yes, Q3 no consolidation (named gap against
PART 3.2 "group reporting"; per-entity outputs kept clean for a later consolidation layer), Q4 CSV + ZIP + print, no
openpyxl, Q5 yes. Only the stage lead edits this file.

## The bar (frozen, v2) — never edit `docs/financial-rules/bar/`

Day 8 bar items (0A.3): **H (financial statements)** and **F (project profitability)**. Files: `scenario-H.{md,yaml}`,
`scenario-F.{md,yaml}`; also read, never edited: `scenario-E.yaml` (E-J1 lines), `scenario-C.yaml` (retention
disclosure), `CONVENTIONS.md` §3 (minor units, `HALF_UP`, percentages from unrounded values), §5 (FX below operating
profit; cash revaluation), §7 (VAT, CIS, corporation tax out of scope), §8 (chart), §9 (both sections: how the
scenarios connect; policies — LCT site costs in overheads, retention as contract asset with the >1-year disclosure,
project margin in H not meaningful, F standalone).

Tests load the YAML from the bar folder at run time. They never copy a bar figure, account list, date or rate into
test code. A figure that differs from the bar is always blocking and can never be downgraded. A suspected bar error
stops the piece and goes to the product owner (gauntlet limit 7, 0A.3 step 6).

### Exactly what Day 8 asserts (the gate)

Key paths are as in the YAML. "Isolated H DB" = a database in which H's posted set is reproduced through the app
(decision D2). Every row is asserted at **engine, API and browser** level unless the row says otherwise.

| # | Scenario | Asserted on Day 8 (from the YAML) | Where | Not asserted on Day 8 (owner) |
|---|---|---|---|---|
| H0 | H posted set | The isolated H DB holds exactly H's statement-date posted set: `inputs.close_sequence.before_attempt_1.posted` (23 journals) plus E-J1 (approved by a user ≠ preparer, then posted) and H-J5 (created, approved, posted) from `between_attempt_1_and_2` — 25 MCUK journals with an October 2026 GL date, each line equal to its YAML (H journals from `expected.journals`, others from the file named in `expected.journals_from_other_scenarios`). Opening balances at 2026-09-30 equal `inputs.opening_trial_balance.rows` and `totals`. October is **not** closed. | engine/API (pytest); the browser reads the same DB built by the same code | Close attempts 1 and 2, CC1-CC9, period close (Day 9) |
| H1 | H trial balance | Every row of `expected.closing_trial_balance.rows` (29 rows: account, Dr minor, Cr minor), `totals` (Dr = Cr = 428785466), and every account in `zero_balance_accounts` (1210, 2160, 2230, 2900) either absent or shown as 0.00 (asserted both with and without "show zero balances"). The Day 8 TB closing column equals the Day 2 TB engine for the same date. | isolated H DB | — |
| H2 | H profit and loss | Every line of `expected.profit_and_loss` (15 lines), amount and relative order, through the line-code map below. Every other displayed line is 0. Period 2026-10-01 to 2026-10-31 (= FY2026/27 YTD). | isolated H DB | — |
| H3 | H balance sheet | Every line of `expected.balance_sheet` (20 lines), amount and order, as at 2026-10-31; plus the retention note: due after more than one year = the integer in the YAML note **and** = `scenario-C.yaml` `release_2_2027_11_22_minor`, taken from Day 6's retention disclosure engine (not recomputed). Total assets = net assets + current liabilities; net assets = total equity. | isolated H DB | — |
| H4 | H cash flow | Every line of `expected.cash_flow` (20 lines), amount and order, period 2026-10-01 to 2026-10-31, indirect method. Cash at 31 Oct = balance-sheet cash; opening cash + net increase = closing cash with no unclassified movement. | isolated H DB | — |
| H5 | H figures | The 9 numeric rows of `expected.figures` (TB total, revenue, gross profit, operating profit, profit for the period, total assets, net assets = total equity, cash at 31 Oct, net increase in cash), each read from the statement API/screen, not recomputed. | isolated H DB | The two close-attempt rows (Day 9) |
| H6 | Ledger agreement (acceptance) | For every statement line: Σ drill-down accounts = the line; for every account in a drill-down: Σ ledger entries in the range = the account amount; every subtotal = Σ its components; P&L profit = BS "profit for the period" = CF first line. No figure comes from a stored balance. | isolated H DB **and** shared e2e DB | — |
| H7 | Shared e2e DB timing | Before and after every Day 8 spec: E-J1 status Proposed; no H-J5 (no `suspense_clearance` journal for BT-1004); FY2026/27 P01 open; no future period opened. Statements as at 2026-10-31 agree with the ledger as it stands (H6). **If D1 holds** (Phase B check): for every account, TB balance = H closing TB − the effect of E-J1's lines (`scenario-E.yaml`) − the effect of H-J5's lines, computed in the test from the YAML. | shared e2e DB (API + browser) | Posting E-J1 and H-J5, closing October (Day 9) |
| F1 | F project profitability | All 24 keys of `scenario-F.yaml` `expected.figures` for project `inputs.project.code` as at `inputs.reporting_date`, plus `actual_cost_breakdown` (4) and `open_commitments_breakdown` (2), shown in the Day 8 project-profitability report. The report calls Day 6's `project_finance_summary` / `portfolio` and adds nothing to the arithmetic; a test asserts the report row equals Day 6's output for every project. WIP figures labelled illustrative, not posted. `expected.journals` is empty: no Day 8 action posts a journal for BTH (journal count unchanged). | shared e2e DB (spec 20 built F there) and Day 6's isolated F world | F's own walk (Day 6, done) |

Journal `description` strings and YAML line labels are labels, not figures; amounts and line identity are asserted.

**YAML line → app line code** (fixed here; tests hold this map of labels to codes, never figures; a test fails if a
YAML line has no code or a code has no line):

| Statement | YAML `line` | App code |
|---|---|---|
| P&L | Contract revenue (4000) / Direct materials (5100) / Subcontractor costs (5200) | `acct_4000` / `acct_5100` / `acct_5200` |
| P&L | Gross profit / Payroll costs (6000, 6010, 6020, 6100, 6110) | `gross_profit` / `payroll_costs` |
| P&L | Utilities (6300) / Bank charges (6500) / Insurance (6700) / Depreciation (6800) | `acct_6300` / `acct_6500` / `acct_6700` / `acct_6800` |
| P&L | Operating profit / Realised FX gain (7100) / Unrealised FX gain (7200) | `operating_profit` / `acct_7100` / `acct_7200` |
| P&L | Profit before tax / Tax (out of scope) / Profit for the period | `profit_before_tax` / `tax` / `profit_for_period` |
| BS | Plant and equipment, net (…) / Non-current assets | `ppe_net` / `non_current_assets` |
| BS | Trade debtors / Contract asset – retentions / Contract asset – unbilled work / Employee loans / Prepayments / Cash at bank (…) | `trade_debtors` / `contract_asset_retentions` / `contract_asset_unbilled` / `employee_loans` / `prepayments` / `cash_at_bank` |
| BS | Current assets / Total assets | `current_assets` / `total_assets` |
| BS | Trade creditors / Accruals / PAYE and NIC payable / Pension contributions payable / Current liabilities / Net assets | `trade_creditors` / `accruals` / `paye_nic_payable` / `pension_payable` / `current_liabilities` / `net_assets` |
| BS | Share capital / Retained earnings brought forward / Profit for the period / Total equity | `share_capital` / `retained_earnings_bf` / `profit_for_period` / `total_equity` |
| CF | Profit for the period / Add back depreciation / Less unrealised FX gain on cash (shown below) | `profit_for_period` / `addback_depreciation` / `less_unrealised_fx_cash` |
| CF | Increase in trade debtors (…) / Increase in contract asset - retentions / Increase in contract asset | `wc_trade_debtors` / `wc_retentions` / `wc_contract_asset` |
| CF | Decrease in employee loans / Decrease in prepayments / Decrease in deposits and other receivables | `wc_employee_loans` / `wc_prepayments` / `wc_deposits` |
| CF | Increase in trade creditors (…) / Increase in accruals / Increase in payroll liabilities (…) | `wc_trade_creditors` / `wc_accruals` / `wc_payroll_liabilities` |
| CF | Net cash from operating activities / Investing activities / Financing activities | `net_cash_operating` / `investing` / `financing` |
| CF | Net increase in cash before FX / Effect of exchange rate changes on cash / Net increase in cash | `net_increase_before_fx` / `fx_effect_cash` / `net_increase_cash` |
| CF | Cash at 1 Oct 2026 (…) / Cash at 31 Oct 2026 | `cash_opening` / `cash_closing` |

Presentation signs follow the YAML: P&L income +, costs −, FX net (gain +); BS assets +, liabilities −, equity +;
CF inflow +, outflow −. The API returns these signed presentation amounts in minor units; the UI shows negatives in
brackets and says Dr/Cr in text on the TB.

### Lead decisions

- **D1 — H's pre-close journals in the shared e2e DB (Q1; default if the product owner has not answered by GO: yes).** Nobody
  has posted SC-J1 or H-J1..H-J4 yet (checked 2026-11-28: they appear only in plans). They belong to H's
  `before_attempt_1` posted set, which Day 9 needs before its first close attempt, and without them Day 8's October
  pack shows no subcontract valuation, accrual, prepayment release, depreciation or WIP. Day 8's shared-DB journey
  (spec 25, desktop-1920 once) posts them **through the app**: SC-J1 as a Day 3 AP supplier invoice from
  `SUP-UK-MIDCV` on project LCT (so AP sub-ledger = 2100 control holds); H-J1..H-J4 as manual journals prepared by
  `james.holloway` (FM) and approved by `richard.ashworth` (FC), lines exactly as the YAML. The shared e2e DB then holds
  exactly H's `before_attempt_1` state. E-J1 stays Proposed, H-J5 is not created, October stays open; Day 9 inherits
  this. The launching session must tell Day 9. If the product owner says no: shared-DB assertions are H6/H7 ledger agreement only.
- **D2 — H's statements are proved in an isolated DB built through the app.** `backend/tests/h_world.py` builds an
  isolated DB by running the existing bar walks over HTTP (`bar_journeys.py`: A, B, C; Day 4 opening balances,
  L-journals, L5 stand-in, D reconciliation; Day 5 K-J1, K-J2, BF-J1, E-J1 proposed; Day 7 payroll run posting G-J1 and
  adopting L5 as G-J2), then the Day 8 steps: SC-J1 and H-J1..H-J4 (as D1), E-J1 approved and posted through Day 5's
  approval route by a second user, H-J5 through Day 4's suspense-clearance route. It returns a map of bar journal id →
  app journal id, and H0 is asserted on it. It is built once per test session into a template SQLite file and copied
  per module (speed). The same builder backs the browser (D3). No figure is typed into it: every line comes from the
  YAML through the app's own workflows.
- **D3 — browser level for H on a third backend pair (Q2).** Playwright global setup runs
  `scripts/build_h_world_db.py` (calls `h_world` against a temporary DB) and starts a third uvicorn + Vite pair on
  127.0.0.1:**8102 / 5176** over that DB (Day 6's 8101/5175 pair is the precedent; ports **Phase B check** against
  8100/5174, 8101/5175 and other projects' 8765/8795). Spec 27 asserts H1-H5 on it. This DB is never the shared e2e DB
  and never closes October.
- **D4 — no copy of balances.** Every statement, KPI, variance, outturn and pack figure is computed from
  `ledger_entries` when asked. `financial_kpis` and `reporting_snapshots` (PART 5.2) are **not built** (a snapshot
  would be a second source of balances; stated). `report_runs` records only parameters, who, when, format and a
  **ledger fingerprint** (count, max id and Σ debit of the company's ledger entries up to the report date). Opening an
  issued pack recomputes it and, if the fingerprint differs, says "the ledger has changed since this pack was issued
  (n entries)". Forecast lines are stored only for months after the version's actuals month; actual months are read
  live from the ledger.
- **D5 — demo budget (non-bar, synthetic, labelled).** MCUK FY2026/27 "Budget v1", by account and month, loaded by the
  journeys from `backend/app/demo_data/fixtures/budget_mcuk_fy2027.csv` through the budget import (not seeded as an
  approved record: Day 6's convention of empty workflow tables in the seed). Annual amounts, phased evenly (÷ 12, all
  divisible): 4000 £15,000,000; 5100 £1,800,000; 5200 £11,400,000; 6000 £126,000; 6010 £7,200; 6020 £7,800; 6100
  £18,600; 6110 £11,400; 6200 £6,000; 6300 £36,000; 6500 £1,200; 6700 £18,000; 6800 £120,000; 7100/7200 nil. Shown
  "Synthetic demonstration budget" wherever a budget figure appears. Forecast and scenario demos are built on it in the
  journeys (fixture `backend/tests/fixtures/day8_demo.yaml`, non-bar).
- **D6 — statement mapping is data.** A seeded report definition maps every chart account to exactly one line of the
  P&L (income, cost of sales, expense, finance types) or the balance sheet (asset, liability, equity types), and every
  balance-sheet account to one cash-flow role. An unmapped account is never dropped: the statement shows an
  "Unmapped accounts" line and its integrity block fails. A data-quality check and a test enforce full coverage, so an
  account added on Day 9 or 10 must be mapped. The mapping is below (lead's accounting decision).

### Statement definitions (seeded by P4; account list **Phase B check** against Day 7's final chart)

Lines whose amount is zero in every displayed column are hidden unless "show zero lines" is on; subtotals, `tax`,
`investing` and `financing` always show.

**P&L `PL-STD`** (period within one financial year): `acct_4000` (and one line per further income account) →
`acct_5100`, `acct_5200` (one line per cost-of-sales account) → `gross_profit` → `payroll_costs` (6000, 6010, 6020,
6100, 6110) → one line per other expense account in code order (6200, 6210, 6220, 6300, 6500, 6700, 6800) →
`operating_profit` → `acct_7100`, `acct_7200` (finance) → `profit_before_tax` → `tax` (always 0: corporation tax out of
scope, §7) → `profit_for_period`. LCT site costs stay in overheads (§9 policy, stated on screen).

**Balance sheet `BS-STD`** (as at a date): `ppe_net` (1500 + 1510) → `non_current_assets` → `trade_debtors` (1100),
`contract_asset_retentions` (1110, with the >1-year note from Day 6's disclosure), `contract_asset_unbilled` (1150),
`employee_loans` (1190), `prepayments` (1200), `deposits_other_receivables` (1210), `intercompany_receivable` (1300),
`cash_at_bank` (every bank GL account: 1010, 1011, 1012, 1020, 1021, 1022, 1030, 1031, 1040) → `current_assets` →
`total_assets` → `trade_creditors` (2100), `accruals` (2150), `grni` (2160), `paye_nic_payable` (2210),
`pension_payable` (2220), `net_wages_payable` (2230), `employee_expenses_payable` (2240), `intercompany_payable`
(2300), `suspense` (2900) → `current_liabilities` → `net_assets` → `share_capital` (3000), `retained_earnings_bf`
(3100 + all P&L-account entries dated before the financial year start, so the sheet balances before Day 9's year-end
transfer exists) → `profit_for_period` (P&L, FY start to as-at) → `total_equity`. A data-quality check requires every
bank account's GL account to be in `cash_at_bank`.

**Cash flow `CF-INDIRECT`** (period within one financial year; opening = balances at the day before the start):
`profit_for_period` → `addback_depreciation` (credit movement on 1510) → `less_unrealised_fx_cash` (− Σ entries on
cash accounts from `fx_revaluation` journals) → working-capital lines, each = −Δ asset or +Δ liability over the
period: `wc_trade_debtors` (1100), `wc_retentions` (1110), `wc_contract_asset` (1150), `wc_employee_loans` (1190),
`wc_prepayments` (1200), `wc_deposits` (1210), `wc_intercompany` (1300, 2300), `wc_trade_creditors` (2100),
`wc_accruals` (2150), `wc_grni` (2160), `wc_payroll_liabilities` (2210, 2220, 2230), `wc_employee_expenses` (2240),
`wc_suspense` (2900) → `net_cash_operating` → `investing` (−Δ 1500) → `financing` (Δ 3000) →
`net_increase_before_fx` → `fx_effect_cash` (+ the same revaluation entries) → `net_increase_cash` → `cash_opening` →
`cash_closing`. Working-capital lines use GBP carrying amounts, so only cash revaluation is separated (H §4.3).
Identity check: `cash_opening + net_increase_cash` must equal the ledger cash balance at the end date; any difference
appears as an "Unclassified movement" line and fails integrity. Stated simplifications: disposals not modelled
(1500/1510 movements are purchases and depreciation); realised FX on conversions between bank accounts stays in
operating cash flow; intercompany and suspense are operating; a range crossing a financial year is refused (422
`range_crosses_financial_year`).

**Trial balance**: Day 2's `queries.trial_balance` is the source; Day 8 adds opening, period Dr, period Cr and closing
columns for a date range from the same `ledger_entries` (closing = Day 2's TB, asserted).

## Day 8 acceptance criteria

- AC1 **Statements** (PART 6: `generate_profit_and_loss`, `generate_balance_sheet`, `generate_cash_flow`, plus the TB):
  per company in its functional currency, from `ledger_entries` only; documented inputs, outputs, policies; integrity
  block (balanced, unmapped accounts, cash reconciled, P&L = BS profit) on every response.
- AC2 **Comparatives**: P&L month and YTD with budget and variance columns; BS with prior month-end; CF month and YTD.
- AC3 **Drill-down** (Day 8 demonstration): every figure on every statement, the pack, budget-versus-actual and the
  KPIs drills to its accounts → ledger entries (Day 2 account ledger for the range) → journal detail (Day 2 page) →
  source document where one exists (Days 3-7 links). Subtotals drill to their component lines. Cash-flow lines drill to
  the opening, closing and movement of their balance-sheet accounts. Σ drill = figure, asserted (H6).
- AC4 **Project profitability** (`generate_project_profitability`): per company and as-at, one row per project from Day
  6's `portfolio` / `project_finance_summary` (no second calculation), with a ledger tie-out per project: posted actual
  cost = Σ ledger entries on cost accounts with the project; posted revenue = Σ 4000 entries with the project; Day 6
  take-on amounts shown separately as "pre-ledger take-on — not posted to this ledger". Rows link to `/projects/…`.
- AC5 **Budgets**: per company and financial year, by account (P&L accounts only) and month; draft → submitted →
  approved (≠ preparer) / rejected; one approved budget per company and year; approved budgets immutable; CSV import
  with row-level validation errors (account, period, amount format); lines editable in draft.
- AC6 **Budget versus actual** (`generate_budget_variance`): per account and P&L line, month and YTD: actual (ledger),
  budget, variance, variance % (2 dp `HALF_UP` from unrounded values; null with a reason when budget is 0),
  favourable/adverse by the line's nature. Drill-down as AC3.
- AC7 **Forecast versions**: name, base budget, actuals-through month; outturn per account = live actuals through that
  month + stored forecast lines after it; create (from budget or by copying a version), edit lines, submit, approve
  (≠ preparer), reject; approved versions immutable. Full-year outturn vs budget shown.
- AC8 **Scenario modelling**: a scenario = a base forecast version + assumptions (`revenue_pct`, `cost_of_sales_pct`,
  `payroll_pct`, `overheads_pct`, each a 2-dp percentage from a chosen month); result computed live (each line and
  month `HALF_UP` once), shown beside the base with the profit impact; never posted; "Create forecast version from
  scenario" makes a new **draft** version. Labelled "What-if scenario — not a forecast of record".
- AC9 **Management accounts** (Day 8 demonstration: monthly pack): per company and month: KPIs (revenue, gross margin %,
  operating margin %, cash, net current assets — formulas stated, computed live), P&L month/YTD vs budget, BS, CF, TB,
  project profitability, budget-versus-actual, latest approved forecast outturn, and commentary per section. Draft →
  submitted for review → issued (FD or FC; issuer ≠ preparer) or returned with a reason. Issuing records a
  `report_runs` row with the ledger fingerprint (D4). Every figure drills down (AC3).
- AC10 **Export**: CSV for every statement, TB, budget-versus-actual, project profitability and forecast; the pack as a
  ZIP of those CSVs (stdlib `zipfile`); print stylesheet for the pack page ("Print / save as PDF" uses the browser; no
  server PDF library — stated). Every export is generated by the same engine call as the screen (test: export figures =
  API figures, and = H's figures in the isolated DB). Each export writes a `report_runs` row (`GET /exports`). XLSX
  only if the product owner approves a dependency (Q4).
- AC11 **Security**: permissions per company (table below); SoD in engine, API (403 `segregation_of_duties`) and DB
  CHECKs (budget approver ≠ preparer; forecast approver ≠ preparer; pack issuer ≠ preparer); PM sees project
  profitability for the company's projects but not statements (403); auditor reads and exports, changes nothing; audit
  rows for every create/import/submit/approve/reject/issue/return/export.
- AC12 **UI**: **Reporting** (`/reports`, nav id `reporting`) and **FP&A** (`/fpa`, nav id `fpa`) go live in the
  navigation. Loading, empty ("No posted journals in this period" — e.g. the seed-only demo DB), error (retry) and
  permission-restricted states; 1920/1440/768/390 px with no page overflow; keyboard operable; axe no serious/critical;
  statements readable on a 390 px phone (label/amount rows, drill by tap).
- AC13 **Honesty (PART 8)**: statements labelled "Management information — unaudited; VAT, CIS and corporation tax out
  of scope"; the §9 overheads policy; synthetic budget; scenarios not posted; F WIP illustrative; take-on not posted;
  not built (stated): group consolidation, intercompany elimination, multi-currency translation, budgets by cost
  centre/project (Day 6 holds project budgets), rolling forecasts beyond one year, server-side PDF, scheduled report
  distribution, KPI history.
- AC14 **Ledger agreement (Day 8 acceptance: reporting agrees to the underlying ledger)**: H6 and H7 in the shared e2e
  DB and the isolated H DB; the data-quality report gains the mapping-coverage check.
- AC15 **Tests**: Pytest, Vitest, Playwright (4 viewports, axe) pass with actual output recorded; Days 1-7 suites still
  pass, and with them every earlier bar figure (A-G, the €2m contract, the £100,000 journal).

## Fixed decisions

- Same stack, interpreter and conventions as Days 1-7. Python `backend\.venv\Scripts\python.exe` (absolute path).
  Builders never point Alembic or the seed at `data/db/nsimbe.sqlite3`: temp databases only.
- One Alembic revision `0008_day8_reporting_fpa`, `down_revision` = Day 7's head (**Phase B check**; planned as
  `0007_day7_workforce_finance`), written whole by P1. No ledger-table rebuild: Day 8 adds no journal source and no
  counterparty type (manual journals and existing routes post SC-J1, H-J1..H-J5). Upgrade from a populated Day 7 DB
  keeps every row and trigger; downgrade works with no Day 8 rows.
- No new chart accounts. Money in integer minor units; percentages as 2-dp strings; `Decimal` only, no float (frontend:
  strings/BigInt per Day 7 convention).
- No new dependency (openpyxl is not installed; XLSX waits for Q4).
- **Demo actors (MCUK)**: `james.holloway` (FM) prepares budgets, forecasts, scenarios and the pack and posts H-J1..H-J4;
  `richard.ashworth` (FC) approves the manual journals; `alison.crowther` (FD) approves budget and forecast and issues
  the pack; `sophie.hartley` (AP) enters SC-J1's invoice, approved per Day 3 rules; `michael.brennan` (PM) reads project
  profitability only; `samuel.fenwick` (auditor) reads and exports. (Roles checked 2026-11-28 in `demo_data/people.py`.)

### Permissions added on Day 8 (judged per company; grants **Phase B check** against Day 7's role grants)
| code | granted to |
|---|---|
| `reports.read` (statements, TB, drill-down, KPIs, pack read) | GROUP_FD, FD, FC, FM, PROJECT_ACCOUNTANT, AUDITOR |
| `reports.projects.read` (project profitability) | the above + PROJECT_MANAGER |
| `reports.export` | GROUP_FD, FD, FC, FM, AUDITOR |
| `management_accounts.prepare` (create, comment, submit) | FM, FC |
| `management_accounts.issue` (issue, return) | GROUP_FD, FD, FC |
| `budgets.read` / `forecasts.read` | GROUP_FD, FD, FC, FM, PROJECT_ACCOUNTANT, AUDITOR |
| `budgets.manage` / `forecasts.manage` (incl. scenarios) | FM, FC |
| `budgets.approve` / `forecasts.approve` | GROUP_FD, FD |
SYS_ADMIN gets none. AUDITOR read and export only.

## Tables (migration 0008, P1)

Builders may add columns, indexes or triggers with a reason; may not drop these. All `*_minor` integers.
- `report_definitions(id, code UNIQUE, statement IN ('pl','bs','cf'), name, is_active)`;
  `report_lines(id, definition_id, code, label, line_type IN ('accounts','group','subtotal','fixed','note'),
  sort_order, components (subtotal line codes, JSON text), always_show, UNIQUE(definition_id, code))`;
  `report_line_accounts(id, definition_id, line_id, account_id, cash_flow_role NULL, UNIQUE(definition_id,
  account_id))` (trigger: `line_id` belongs to `definition_id`).
- `budgets(id, company_id, fiscal_year, code, name, status IN ('draft','submitted','approved','rejected'),
  prepared/submitted/approved/rejected by-at, reject_reason, CHECK approver ≠ preparer, partial UNIQUE(company_id,
  fiscal_year) WHERE status = 'approved')`; `budget_lines(id, budget_id, account_id, period_id, amount_minor
  (normal-side direction), UNIQUE(budget_id, account_id, period_id))`. Triggers: period belongs to the company and the
  budget's year; account is a P&L type; lines frozen unless draft.
- `forecast_versions(id, company_id, fiscal_year, code UNIQUE, name, base_budget_id, copied_from_id NULL,
  actuals_through_period_id, status (as budgets), by-at columns, CHECK approver ≠ preparer)`; `forecast_lines(id,
  version_id, account_id, period_id, amount_minor, UNIQUE(version, account, period))` (trigger: period after
  actuals-through and in the year; frozen unless draft); `forecast_scenarios(id, company_id, base_version_id, code,
  name, created_by-at)` (not in PART 5.2; holds what-ifs apart from versions of record);
  `forecast_assumptions(id, version_id NULL, scenario_id NULL, driver, value_pct (2-dp text), from_period_id, note,
  CHECK exactly one of version_id/scenario_id)`.
- `management_accounts(id, company_id, period_id, status IN ('draft','in_review','issued','returned'), budget_id NULL,
  forecast_version_id NULL, prepared/submitted/issued/returned by-at, return_reason, issued_fingerprint, CHECK issuer ≠
  preparer, partial UNIQUE(company_id, period_id) WHERE status <> 'returned')`;
  `management_account_comments(id, pack_id, section, line_code NULL, body, author_user_id, created_at)` (frozen once
  issued).
- `report_runs(id, company_id, kind, parameters (JSON text), format IN ('csv','zip','screen'), ledger_fingerprint,
  management_account_id NULL, generated_by, generated_at)` — insert-only, **no figures** (D4). Serves `/exports`.
Not built: `financial_kpis`, `reporting_snapshots` (D4), `export_jobs` (exports are synchronous; `report_runs` logs
them). Stated in the data dictionary.

## Engines (PART 6; UI-agnostic; DB session in, no HTTP; caller owns the transaction)
- `engines/reporting/definitions.py` (load a definition, coverage check), `statements.py`
  (`generate_trial_balance_columns`, `generate_profit_and_loss`, `generate_balance_sheet`), `cash_flow.py`
  (`generate_cash_flow`), `drill.py` (`drill_line`, `drill_account`), `integrity.py`. A `Statement` result =
  `{company, currency, range/as_at, lines: [{code, label, amount_minor, comparatives, line_type, drillable}],
  integrity, policies}`. P2's signatures are fixed in its first pass and copied into the common brief for P3.
- `engines/reporting/projects.py` (`generate_project_profitability`), `pack.py` (management accounts workflow and
  composition), `export.py` (CSV/ZIP writers, `report_runs`, fingerprint), `kpis.py`.
- `engines/fpa/budgets.py` (create, import CSV, lines, submit, approve, reject), `variance.py`
  (`generate_budget_variance`), `forecasts.py` (versions, outturn, copy, workflow), `scenarios.py` (assumptions, live
  result, create version).
`engines/reporting/__init__.py` holds a docstring only (callers import modules), so P2 and P3 never share a file.
Errors: `DocumentError` (Day 3). Every workflow call writes `audit_logs`. Nothing here posts a journal.

## API contract (`/api/v1`; Day 1 error envelope; Day 3 conventions)
404 inaccessible; 403 `forbidden`; 403 `segregation_of_duties`; 409 `invalid_status`; 422 `validation_error`; 422
`range_crosses_financial_year`. Responses carry `allowed_actions`; lists `{items, total}`.
`frontend/src/types/reporting.ts` and `types/fpa.ts` (written by the frontend pieces from this contract) are the
response-shape contracts.

| Area | Endpoints |
|---|---|
| Statements | `GET /reports/trial-balance?company_id=&date_from=&date_to=&include_zero=`, `GET /reports/profit-and-loss?company_id=&date_from=&date_to=&budget_id=`, `GET /reports/balance-sheet?company_id=&as_at=&compare=`, `GET /reports/cash-flow?company_id=&date_from=&date_to=`, `GET /reports/drill?company_id=&statement=&line=&date_from=&date_to=` (or `as_at=`), `GET /reports/kpis?company_id=&period=` |
| Projects | `GET /reports/project-profitability?company_id=&as_at=` |
| Export | `GET /reports/{kind}/export?format=csv&…` (kind: trial-balance, profit-and-loss, balance-sheet, cash-flow, budget-variance, project-profitability, forecast), `GET /exports?company_id=` (report runs) |
| Management accounts | `GET/POST /management-accounts`, `GET /management-accounts/{id}` (pack composed live; fingerprint warning), `PUT …/{id}/comments`, `POST …/{id}/submit`, `…/issue`, `…/return` `{reason}`, `GET …/{id}/export?format=zip` |
| Budgets | `GET/POST /budgets`, `GET /budgets/{id}`, `PUT /budgets/{id}/lines`, `POST /budgets/{id}/import` (CSV), `…/submit`, `…/approve`, `…/reject` `{reason}`, `GET /budget-variance?company_id=&budget_id=&date_from=&date_to=` |
| Forecasts | `GET/POST /forecasts`, `GET /forecasts/{id}` (outturn), `PUT …/{id}/lines`, `POST …/{id}/copy`, `…/submit`, `…/approve`, `…/reject` |
| Scenarios | `GET/POST /forecast-scenarios`, `GET /forecast-scenarios/{id}` (live result vs base), `PUT …/{id}/assumptions`, `POST …/{id}/create-version` |
Day 2's `/trial-balance` and `/ledger` are unchanged and remain the drill target for entries.

## Frontend contract
- **Reporting** (`/reports`): statement pages for TB, P&L, BS, CF with company and period / as-at pickers kept in the
  URL (`?company_id=&date_from=&date_to=` / `as_at=`; Day 6 convention, B6-P6-1 still open), show-zero toggle,
  comparatives, integrity banner, honesty notes; drill panel (accounts → entries → links to `/gl/journals/{id}` and
  source documents); **Project profitability** (`/reports/projects`); **Management accounts** (`/reports/management-
  accounts`: list, pack with sections, commentary, submit/issue/return, export ZIP, print). Test ids: `fs-tb-<account>-dr`
  / `-cr`, `fs-tb-total-dr` / `-cr`, `fs-pl-<code>`, `fs-bs-<code>`, `fs-cf-<code>`, `fs-bs-retention-due-after-one-year`,
  `rp-<PROJECT>-<yaml key>`.
- **FP&A** (`/fpa`): Budgets (list, CSV import with row errors, lines grid, workflow), Budget versus actual, Forecasts
  (outturn grid: actual months read-only and marked "actual (ledger)", forecast months editable; workflow; copy),
  Scenarios (drivers form, base vs scenario, profit impact, create version).
- Wide grids (12 months) collapse to per-account cards at 390 px (Day 6 card-list pattern, not the shared `RowList`;
  B6-P6-5). Money from strings/BigInt; Dr/Cr in text; no colour-only status (favourable/adverse in words).

## Pieces and file ownership

Git: builders and critics run **no state-changing git commands**. The lead stages explicit paths only.
**Suite lock:** every full Pytest, Vitest or Playwright run goes through
`<build-notes folder>\run_locked_d6.py`
(never take another session's live lock). `pytest -n 3`; Vitest `--maxWorkers=3`. One Playwright run at a time. A run in
a separate worktree needs `npm ci` in that worktree's frontend first (a linked `node_modules` makes Vite serve a blank
page). Never two builders on the same files at the same time; hand-overs (App.tsx, navigation.ts) are logged.

| Piece | Owner files | Depends on | Volume help (Haiku) |
|---|---|---|---|
| P1 Schema, models, permission codes | `backend/migrations/versions/0008_day8_reporting_fpa.py` (whole), `backend/app/models/reporting.py`, `backend/app/models/fpa.py`, `backend/app/models/__init__.py`, `backend/app/permissions/codes.py` (constants only), `backend/tests/test_d8_schema*.py`, migration-head/table/trigger pins in older tests | Day 7 head | — |
| P2 Statements engine and the isolated H world (H0-H6) | `backend/app/engines/reporting/{__init__,definitions,statements,cash_flow,drill,integrity}.py`, `backend/tests/h_world.py`, `backend/tests/test_reporting_*.py`, `backend/tests/test_d8_bar_h.py` | P1; P4's definitions (P2 tests may load P4's seed module read-only; until P4 lands, a test fixture builds the same definition) | — |
| P3 Project profitability (F1), FP&A, pack, export, KPI engines | `backend/app/engines/reporting/{projects,pack,export,kpis}.py`, `backend/app/engines/fpa/**`, `backend/tests/test_fpa_*.py`, `test_pack_*.py`, `test_export_*.py`, `test_d8_bar_f.py`, `backend/tests/fixtures/day8_demo.yaml` (pack/export/KPI work after P2's builder pass, logged) | P1, P2 signatures | demo budget/forecast fixture rows, variance edge-case tables |
| P4 Seed `day08.1` and data quality | `backend/app/demo_data/{reporting.py,day8_access.py,validation_day8.py}`, `backend/app/demo_data/fixtures/budget_mcuk_fy2027.csv`, seed registration in `seed.py`/`__init__.py`, `backend/tests/test_seed*.py`, `test_data_quality*.py`, seed/permission pins, `DEMO_DATA_SPECIFICATION.md` | P1 | mapping rows, budget CSV, data-dictionary rows |
| P5 Day 8 API | `backend/app/api/{reports.py,fpa.py}`, `backend/app/schemas/{reports.py,fpa.py}`, `backend/app/services/{reports.py,fpa.py}`, `backend/app/permissions/**` (except P1's constants), `backend/app/main.py`, `backend/tests/test_api_reports*.py`, `test_api_fpa*.py`, `test_api_d8_bar.py`, `api_factories.py`, `test_docs_openapi.py` (`DAY8_ROUTES`), `docs/api/openapi.json` | P2-P4 | OpenAPI descriptions |
| P6 Frontend Reporting | `frontend/src/features/reporting/**`, `frontend/src/services/reportsApi.ts`, `frontend/src/types/reporting.ts`, reporting entries in `App.tsx` and `app/navigation.ts`, tests beside them | P5 contract | test scaffolding |
| P6b Frontend FP&A | `frontend/src/features/fpa/**`, `frontend/src/services/fpaApi.ts`, `frontend/src/types/fpa.ts`, FP&A entries in `App.tsx`/`navigation.ts` **after P6's builder pass**, tests beside them | P5 contract; P6 r1 builder done | test scaffolding |
| P7 Integration, e2e, scripts | `frontend/tests/e2e/**` (new `25-reporting-bar-journey.spec.ts` (D1 postings, H6/H7, F1, budget → forecast → scenario → pack issue/export, drill-down), `26-d8-screens.spec.ts` (Day 8 screens at 4 viewports, axe, keyboard, states, restricted PM/auditor), `27-h-statements.spec.ts` (H1-H5 on the 8102/5176 pair), `support/d8.ts`, global-setup), `frontend/playwright.config.ts`, `scripts/build_h_world_db.py`, `scripts/**`, `docs/test-evidence/day-08/**` (spec numbers **Phase B check**) | P1-P6b | evidence register rows |
| P8 Reference docs | `DATABASE_DESIGN.md`, `docs/database/**`, `API_SPECIFICATION.md`, `docs/video-series/video-08-reporting.md`, `VIDEO_EVIDENCE_REGISTER.md`, `docs/enterprise/day-08-reporting-fpa-comparison.md` (Anaplan, OneStream, Power BI: every vendor statement carries a source URL and retrieval date, or is flagged "unsourced") | P1-P7 | data-dictionary rows, endpoint tables |

The stage lead owns `README.md`, the Day 8 section of `PROJECT_STATUS.md`, `KNOWN_LIMITATIONS.md` (reporting section),
`ARCHITECTURE.md`, `CHANGELOG.md`, `FINANCIAL_RULES.md` (statement policies), `TEST_STRATEGY.md`,
`docs/architecture/day-08-plan.md` and `docs/stage-reports/day-08*.md`.

Waves: W1 P1 → W2 P2, P4, P3 (P3's pack/export after P2's builder pass) → W3 P5 → W4 P6 then P6b (overlapping once
P6's builder pass is done) → W5 P7, P8 → gate. Haiku does the volume rows named above under the owning piece's
builder; it never makes a financial, accounting or design decision.

### E2E ordering rules (shared e2e DB)
- Day 8 specs run after Day 7's last spec. Projects run desktop-1920 → 1440 → 768 → 390 with one worker, so **after
  spec 25 posts SC-J1 and H-J1..H-J4 at desktop-1920, specs 10-24 run again at the other viewports with them posted.**
  P7 checks every earlier spec's assertions on MCUK October balances, 2100/2150/1150/1200/1510, 4000/5200/6300/6700/
  6800, LCT project actuals/revenue (Day 6 portfolio, Day 7 B cost flow), the TB and FX positions, and keeps them true;
  any earlier spec changed is logged in P7's round log. State-changing Day 8 steps run once, desktop-1920 only.
- SC-J1 and H-J1..H-J4 are the only MCUK October journals Day 8 posts there. Budget, forecast, scenario and pack demos
  post nothing. Nothing on BTH, MIEG, MCUK 1010 or future periods. E-J1 stays Proposed; no H-J5; October open (H7).

## Process (Phase B)

- GAUNTLET LIMITS block (0A.4) pasted verbatim into every builder and critic prompt (via the Day 8 common brief in the
  shared notes folder); 7-round cap per piece; a round stops under rule 2 only with actual Pytest and Vitest output;
  round 7 without rule 2 → one escalation in `PROJECT_STATUS.md` and a message to the launching session.
- Builders run their piece's targeted tests plus older test files their piece touches, and ruff. Critics are new and
  blind each round, run the piece's tests and probe edge cases in a temporary folder.
- **Rule 2b (the product owner's Day 7 decision, carried forward):** after a wave's critics, the lead runs one integrated full
  Pytest + Vitest on a frozen snapshot of the tree through `run_locked_d6.py`; that run is the rule-2b evidence for
  every piece in the wave, logged in `day-08-rounds.md` as an amendment. If it fails, every affected piece goes another
  round (counted against its cap).
- Logs: `docs/stage-reports/day-08-rounds.md` (every round, rule 8), `day-08-backlog.md` (non-blocking).
- Gate (14.3): every piece stopped under rule 2; every row of "Exactly what Day 8 asserts" matched at engine, API and
  browser level; full Pytest, Vitest and Playwright (all 4 viewports, axe) pass. Report `docs/stage-reports/day-08.md`
  with the gate result, bar-match table and actual counts; evidence `docs/test-evidence/day-08/`.

## Phase B checks (at GO, before the plan binds)
1. Day 7's head revision name, table/column/trigger counts, seed version, permission and grant counts, chart count and
   codes (mapping above), journal sources, Pytest/Vitest/Playwright counts; Day 7's last spec number.
2. Run (or read from Day 7's evidence) the list of MCUK posted journals with October 2026 GL dates in the shared e2e DB
   after specs 10-24. D1's derived TB check (H7) holds only if that list is exactly `before_attempt_1.posted` minus
   SC-J1 and H-J1..H-J4 (L5 counting as G-J2). Any extra non-bar October journal → H7 falls back to ledger agreement and
   the difference is logged.
3. SC-J1 through Day 3 AP: does a subcontractor invoice from `SUP-UK-MIDCV` need a PO? If so, the document chain must
   still produce exactly SC-J1's two lines (and the effect on LCT commitments is checked).
4. Manual journals on 1150/4000 with project LCT (H-J4) and on 2150/1200/1510 are accepted by Days 2-7 validation.
5. Day 4's suspense-clearance route produces H-J5's lines exactly (incl. whether it adds a `bank_ref` dimension that
   H-J5's YAML does not carry; if it does, report it — statements are unaffected — and tell Day 9).
6. Ports 8102/5176 free; Day 7 changes to `bar_journeys.py` (G walk) reusable by `h_world`.
7. Day 7 backlog items touching reporting (e.g. 2240/1190 reconciliations, payroll liabilities).

## Risks
1. **Day 7 not yet gated** — everything under "Phase B checks".
2. **The isolated H world depends on every earlier walk.** Any drift in an earlier day's journey breaks H0 (good: it
   is caught) but costs rounds; the template-DB cache keeps the cost to one walk per test session.
3. **D1 changes MCUK October balances under earlier specs** re-run at later viewports (ordering rule).
4. **Cash-flow classification**: an account added later without a role, or an unexpected movement (3100, disposals),
   would make the identity fail; surfaced as "Unclassified movement", never absorbed.
5. **Label-to-code map**: matching by code is needed because YAML labels embed workings; the map is fixed in this plan
   and tested both ways so no YAML line is skipped.
6. **Second source of truth**: packs, forecasts and exports must never hold balances (D4); critics check for stored
   figures.
7. **Machine load** makes suites the critical path (W1-W5 = five integrated runs plus the gate).
8. **Demo DB is seed-only**: Reporting there shows empty statements (stated). The H pair DB is the realistic demo
   (Q5).

## Open questions for the product owner
- **Q1 (D1)** May Day 8 post H's remaining pre-close journals (SC-J1, H-J1, H-J2, H-J3, H-J4) in the shared e2e DB,
  so Day 9 inherits H's exact "before close attempt 1" state? E-J1 stays Proposed, H-J5 is not created, October stays
  open. Recommended: yes. Default at GO if unanswered: yes, and the launching session tells Day 9.
- **Q2 (D3)** Prove H's statements in the browser on a third backend + Vite pair (8102/5176) over an isolated DB built
  through the app (Day 6's second-pair precedent)? Recommended: yes.
- **Q3** Group consolidation (MCUK + MIEG + MPME in GBP, intercompany elimination) is not named in Day 8's scope or the
  bar. Recommended: not built on Day 8; statements per entity in functional currency; stated in KNOWN_LIMITATIONS.
- **Q4** Exports: CSV, a ZIP pack and browser print-to-PDF with no new dependency (recommended), or add `openpyxl`
  for XLSX packs?
- **Q5** Video 8: record from the isolated H DB (a complete October with budget, forecast and pack built by the walk)
  rather than the seed-only demo DB? Recommended: yes; `scripts/build_h_world_db.py` can write it to a named file.

## Phase B adjustments (2026-11-28, binding)

Checked against Day 7's commit 1a5c252, its report and backlog, and a read-only copy of Day 7's gate e2e database
(the shared e2e DB after the full four-viewport run).

1. **Day 7 head**: migration `0007_day7_workforce_finance` → Day 8's `down_revision`. 86 tables, 268 triggers, 74
   permissions, 326 grants, seed `day07.1`, 13 roles. Chart = the 46 accounts this plan maps (incl. 2240, 6200, 6210,
   6220); no change to the mapping. Bank GL accounts = 1010, 1011, 1012, 1020, 1021, 1022, 1030, 1031, 1040. Last spec
   24 → Day 8 specs **25, 26, 27**. Day 7 gate: Pytest 3637, Vitest 43 files / 886, Playwright 1226/0/54.
2. **Shared e2e DB October**: exactly 18 posted MCUK journals with an October 2026 GL date = `before_attempt_1.posted`
   minus SC-J1 and H-J1..H-J4 (L5 = G-J2, MJ-UK-2026-10-0006; G-J1 = PY-UK-2026-10-0001). E-J1 =
   FX-UK-2026-10-0001 `pending_approval`. Open MCUK periods: FY2026 P01 (Oct) and P02 (Nov); MCUK November holds Day
   2's accrual demo, Day 6's C-J3 (2026-11-20) and Day 7's two expense journals — none affects October. **H7's derived
   TB check holds** (H closing − E-J1 − H-J5, from the YAML). "No future period opened" = no MCUK period after FY2026
   P02 becomes open.
3. **SC-J1 through Day 3 AP**: a purchase order is optional (match status `not_required`); no approval amount limit;
   `SUP-UK-MIDCV` is seeded (MCUK, GBP, subcontractor). SC-J1 = one standard invoice MCS-2026-112, dated 2026-10-29,
   one line 5200 / project LCT, entered by the AP officer and approved by a second user per Day 3; the posted journal
   must equal SC-J1's two lines (asserted in H0).
4. **Manual journals**: Day 2 validation restricts only control accounts (1100, 2100) and the 2240 employee rule;
   H-J1..H-J4 on 6300/2150, 6700/1200, 6800/1510, 1150/4000 with project LCT are accepted (proved by `h_world`).
5. **H-J5 through Day 4's suspense clearance** (isolated H DB only): produces Dr 2900 / Cr 1210 £2,400.00 GBP, but
   both lines carry `bank_ref` BT-1004 (YAML dimensions `{}`) and the description reads "Suspense clearance BT-1004:
   <reason>". Amount/account/side identity is asserted; `bank_ref` is recorded as a known difference that does not
   affect statements. **Tell Day 9** (it posts H-J5 in the shared DB).
6. **Ports** 8102/5176 free (8765 in use by another project; 8100/8101/5174/5175 free between runs).
   `bar_journeys.py` provides `walk_abc`, `post_opening_balances`, `post_ledger_side`, `adjust_bar_reconciliation`,
   `walk_day5` + `prepare_bar_revaluation`/`approve_bar_revaluation`, `walk_day6` (F, then C-J3 dated 20 Nov 2026 —
   after the H statement date, harmless) and `walk_day7` (G-J1 + L5 adoption, B cost flow). `h_world` reuses them;
   existing `*_world.py` helpers are the pattern for the cached template DB.
7. **Day 7 backlog touching reporting**: B7-P3-1 / B7-P5-1 (an expense claim could post into MCUK October) — Day 8's
   demos post nothing there and H7 would catch an extra journal. No other item affects Day 8.
8. **Ordering (risk 3)**: Day 7 posted G-J1 at desktop-1920 in spec 23 with specs 10-22 re-running at later viewports
   — the precedent for D1. P7's first task is a survey of every spec 10-24 assertion that SC-J1 (5200/2100, LCT,
   SUP-UK-MIDCV) or H-J1..H-J4 (6300/2150, 6700/1200, 6800/1510, 1150/4000 LCT) would change at laptop/tablet/mobile,
   and each fix is logged.
9. **Q3 consolidation**: statement engine outputs carry company, functional currency, account-level amounts and the
   period; nothing is translated or eliminated. KNOWN_LIMITATIONS names the gap against PART 3.2.
