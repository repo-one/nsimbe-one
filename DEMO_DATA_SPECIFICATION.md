# Demo data specification (Day 1 base, Day 2, Day 3, Day 4, Day 5, Day 6, Day 7, Day 8 and Day 9 additions)

All data is **synthetic**: fictional companies, people, registration numbers and e-mail
addresses (reserved domain `marrenby-construction.example`). Nothing is real, imported or
live. `system_settings` records `data.classification = synthetic`, and the data-quality
report fails if that label, the synthetic e-mail domain or the `SYN-` registration-number
prefix is missing.

## What the seed creates (seed version `day09.1`)

Code: `backend/app/demo_data/`. Contracts: `docs/architecture/day-01-plan.md` (Day 1 tables) and `docs/architecture/day-02-plan.md` (Day 2 additions) and `docs/architecture/day-03-plan.md` (Day 3 additions) and `docs/architecture/day-04-plan.md` (Day 4 additions, marked below) and `docs/architecture/day-05-plan.md` (Day 5 additions, marked below) and `docs/architecture/day-06-plan.md` (Day 6 additions, marked below) and `docs/architecture/day-07-plan.md` (Day 7 additions, marked below).

| Table | Rows | Source module | Notes |
|---|---:|---|---|
| currencies | 4 | `currencies.py` | GBP, EUR, USD, AED; 2 minor units each |
| companies | 3 | `companies.py` | MCUK (GBP), MIEG (EUR), MPME (AED); fiscal year 1 October to 30 September (`fiscal_year_start_month` 10) |
| departments | 15 | `companies.py` | one reporting tree rooted at EXE |
| cost_centres | 39 | `companies.py` | MCUK 17, MIEG 12, MPME 10; 22 have an owner, 17 have none |
| roles | 13 | `access.py` | 12 PART 12 roles + SYS_ADMIN |
| permissions | 74 | `access.py`, `gl_access.py`, `day3_access.py`, `day4_access.py`, `day5_access.py`, `day6_access.py`, `day7_access.py` | 6 Day 1 (companies.read, org.read, periods.read, currencies.read, users.read, roles.read) + 7 Day 2 + 21 Day 3 + 9 Day 4 + 10 Day 5 + 8 Day 6 + 13 Day 7 (see below) |
| role_permissions | 326 | `access.py`, `gl_access.py`, `day3_access.py`, `day4_access.py`, `day5_access.py`, `day6_access.py`, `day7_access.py` | 62 Day 1 (4 read permissions x 13 roles + users.read/roles.read for 5 roles) + 45 Day 2 + 80 Day 3 + 25 Day 4 + 35 Day 5 + 22 Day 6 + 57 Day 7 grants |
| users | 37 | `people.py` | one role assignment each, `valid_from` 2025-01-01 |
| user_roles | 37 | `people.py` | group scope (`company_id` NULL) only for GROUP_FD, AUDITOR, TREASURY_ANALYST, SYS_ADMIN |
| financial_periods | 108 | `periods.py` | 3 companies x FY2025/26, FY2026/27, FY2027/28 x 12 months (`fiscal_year` = start year; period 01 = October) |
| chart_of_accounts | 46 | `gl_reference.py` | Day 2: the 33 accounts of the group-wide chart of CONVENTIONS section 8, exactly (codes, names, types, normal sides, contra 1510, control accounts 1100 customer and 2100 supplier), all active. Day 4: plus 7 bank GL accounts (see "Day 4 bank accounts"). Day 5: plus 1300 Intercompany receivable and 2300 Intercompany payable (see "Day 5 additions"). Day 7: plus 2240 Employee expenses payable (liability, Cr, `control_type` NULL: the column's CHECK allows only customer and supplier, so a migration 0007 trigger requires every 2240 journal line to carry counterparty type `employee`) and 6200 Travel and subsistence, 6210 Mileage, 6220 Tools, PPE and site sundries (expense, Dr); the bar accounts are unchanged |
| projects | 12 | `gl_reference.py`, `project_master.py` | Day 2: the 12 projects of PART 3.5, each with its company and currency (CBE has no single currency; RIC is USD in MPME). Day 6: plus start date, planned completion date, client customer, project manager and description for all 12 (demo master data, see "Day 6 additions") |
| journal_headers, journal_lines, ledger_entries, journal_sequences | 0 | | Day 2: the ledger **starts empty**. The seed creates no journals; they are made through the app |
| exchange_rates | 504 | `exchange_rates.py` | Day 3: exactly the 8 synthetic EURGBP rates of CONVENTIONS section 4 (GBP per 1 EUR, 4 dp; `closing` for 2026-09-30 and 2026-10-31, else `daily`; source `synthetic_bar`). Day 5: plus 496 **synthetic demo** rates (source `synthetic_demo`; see "Day 5 additions"). No other EURGBP row exists |
| suppliers | 180 | `suppliers.py` | Day 3: see "Day 3 master data" below |
| customers | 35 | `customers.py` | Day 3 |
| contractors | 120 | `contractors.py` | Day 3 |
| contractor_assignments | 120 | `contractors.py` | Day 3: one per contractor |
| purchase orders, goods receipts, supplier invoices and credit notes, payment batches, payments, customer invoices, receipts, timesheets (and their lines) | 0 | | Day 3: **no transactions are seeded** (see below) |
| bank_accounts | 15 | `banking.py` | Day 4: see "Day 4 bank accounts" below |
| reconciliation_rules | 15 | `banking.py` | Day 4: one per bank account, the bar values |
| statement_import_mappings | 15 | `banking.py` | Day 4: one per bank account, "Standard CSV (Transaction ID, Date, Reference, Amount)" |
| bank_statements, bank_transactions, reconciliation_sessions, reconciliation_matches, reconciliation_match_items, reconciliation_adjustments, reconciliation_exceptions, suspense_items, balance_sheet_reconciliations | 0 | | Day 4: **no banking transactions are seeded** (see below) |
| fx_revaluations, fx_revaluation_lines, contracts, contract_milestones, fx_transactions, intercompany_transactions | 0 | | Day 5: **no FX or treasury records are seeded** (see "Day 5 additions") |
| system_settings | 5 | `seed.py` | group.name, group.reporting_currency=GBP, demo.date, seed.version=`day09.1`, data.classification |
| project_budgets, project_budget_lines, project_take_ons, project_costs, project_revenue, project_variations, project_forecasts, project_forecast_lines, work_in_progress, project_retention | 0 | | Day 6: **no project-finance workflow records are seeded** (see "Day 6 additions") |
| employees | 250 | `employees.py` | Day 7: the 3 scenario-G employees exactly (pay group `UK-MONTHLY-DEMO`) + 247 generated across MCUK 147, MIEG 62, MPME 38; see "Day 7 additions" |
| employee_salaries | 478 | `employees.py` | Day 7: 250 current rows + 228 earlier rows (salary history for employees who started before April 2025) |
| employee_pay_elements | 87 | `payroll.py` | Day 7: the G allowances (6020) and the EMP-UK-0047 loan repayment deduction (1190), plus demonstration allowances for site staff and managers |
| employee_loans | 1 | `payroll.py` | Day 7: EMP-UK-0047 season ticket loan, brought forward = scenario H opening of 1190 |
| employee_cost_allocations | 250 | `employees.py` | Day 7: one 100.00 % memo allocation per employee (not posted) |
| payroll_rule_sets | 1 | `payroll.py` | Day 7: `UK-ILLUSTRATIVE-2026` for MCUK, equal to scenario G `inputs.illustrative_rules` |
| expense_categories | 18 | `expenses.py` | Day 7: six categories per company mapped to 6200, 6210, 6220 |
| payroll_runs, payroll_employees, payroll_components, payroll_cost_allocations, expense_reports, expense_lines, expense_approvals, expense_reimbursement_batches, purchase_requisitions, purchase_requisition_lines | 0 | | Day 7: **no payroll or expense workflow records are seeded** (see "Day 7 additions") |
| control_register | 42 | `controls.py` | Day 9: 14 per company: close controls CC1..CC9 and 5 manual key controls; see "Day 9 additions" |
| approval_matrix | 69 | `access_controls.py` | Day 9: 23 bands per company over 13 document types; synthetic thresholds |
| sod_rules | 17 | `access_controls.py` | Day 9: segregation-of-duties rules |
| compliance_obligations, compliance_calendar | 11, 83 | `compliance.py` | Day 9: obligations and their FY2026/27 occurrences; illustrative deadlines |
| period_close_attempts, period_close_signoffs, control_tests, control_signoffs, control_evidence, attachments, audit_findings, audit_actions, audit_evidence, backup_history | 0 | | Day 9: **no workflow records are seeded** (see "Day 9 additions") |
| user_sessions, audit_logs | 0 | | written by the API at run time, never seeded (Day 9: the seed writes no audit row either) |

Nothing else is seeded on purpose (no journals, statements, invoices, timesheets, contracts, revaluations): those arrive
with the days that need them. Insert order is fixed: currencies, companies, departments, Day 1
access, Day 2 access, Day 3 access, Day 4 access, Day 5 access, Day 6 access, Day 7 access, Day 8 access, Day 9 access, chart of accounts, projects, users, cost centres,
periods, exchange rates, suppliers, customers, project master data (needs customers and users),
contractors and assignments, bank accounts (with their rules and mappings), employees (with salaries and
allocation shares), the payroll rule set and pay elements, expense categories, settings, then the Day 9 control register (it needs the bank accounts), approval matrix and SoD rules, and compliance obligations with occurrences.

Why: these are the reference and access records every later day builds on; they give the
login, company selector, Finance Home and Administration screens real persisted data.

### Day 2 permissions

Added by `gl_access.insert_gl_access` after the Day 1 access data. SYS_ADMIN and EMPLOYEE hold none;
AUDITOR is read-only. Write permissions are judged per company by the API.

| Permission | Roles |
|---|---|
| gl.accounts.read | GROUP_FD, FD, FC, FM, AP_OFFICER, AR_OFFICER, TREASURY_ANALYST, PROJECT_ACCOUNTANT, HR_PAYROLL, AUDITOR |
| projects.read | the roles above plus PROJECT_MANAGER |
| gl.journals.read, gl.ledger.read | GROUP_FD, FD, FC, FM, TREASURY_ANALYST, PROJECT_ACCOUNTANT, AUDITOR |
| gl.journals.prepare | FC, FM, PROJECT_ACCOUNTANT |
| gl.journals.approve | GROUP_FD, FD, FC |
| gl.journals.post | GROUP_FD, FD, FC, FM |

### Day 3 permissions

Added by `day3_access.insert_day3_access` after the Day 2 access data: the 21 permissions and 80
grants of the table "Permissions added on Day 3" in `docs/architecture/day-03-plan.md` (the tests
parse that table at run time and compare it with the database). SYS_ADMIN and EMPLOYEE hold none;
AUDITOR is read-only; PROJECT_MANAGER holds `timesheets.approve`, `contractors.read`,
`procurement.grn.record` and `fx.rates.read` but not `ap.read`. `fx.rates.read` goes to every role
except EMPLOYEE and SYS_ADMIN. Judged per company by the API, as Day 2.

### Day 4 permissions

Added by `day4_access.insert_day4_access` after the Day 3 access data: the 9 permissions and 25
grants of the table "Permissions added on Day 4" in `docs/architecture/day-04-plan.md` (the tests
parse that table at run time and compare it with the database). Judged per company by the API, as
Days 2 and 3. SYS_ADMIN and EMPLOYEE hold none; AUDITOR is read-only (`bank.read`).

| Permission (module) | Granted to |
|---|---|
| `bank.read` (banking) | GROUP_FD, FD, FC, FM, TREASURY_ANALYST, AUDITOR |
| `bank.accounts.manage` (banking) | FC, TREASURY_ANALYST |
| `bank.statements.import` (banking) | FM, TREASURY_ANALYST |
| `bank.reconciliations.prepare` (banking) | FM, TREASURY_ANALYST |
| `bank.reconciliations.approve` (banking) | GROUP_FD, FD, FC |
| `gl.opening_balances.prepare` (general_ledger) | FC |
| `gl.opening_balances.approve` (general_ledger) | GROUP_FD, FD |
| `gl.account_recs.prepare` (general_ledger) | FC, FM, TREASURY_ANALYST, PROJECT_ACCOUNTANT |
| `gl.account_recs.review` (general_ledger) | GROUP_FD, FD, FC |

### Day 4 bank accounts

Code: `banking.py` (data), created through the banking engine (`create_bank_account`,
`create_mapping`) so the seed passes the same validation as the app. **Seven bank GL accounts** are
added to the chart (asset, normal side Dr; the 33 bar accounts, including 1010 and 1020, are
unchanged): 1011 Bank – GBP payroll account, 1012 Bank – GBP deposit account, 1021 Bank – EUR payroll
account, 1022 Bank – EUR deposit account, 1030 Bank – AED operating account, 1031 Bank – AED payroll
account, 1040 Bank – USD account.

**15 bank accounts** (`UNIQUE(company, GL account)`; a GL account may be shared by accounts of
different companies):

| Company | Code | Currency | Purpose | GL account |
|---|---|---|---|---|
| MCUK | `BA-UK-GBP-01` | GBP | operating (**the bar account**, scenario D) | 1010 |
| MCUK | `BA-UK-GBP-02` | GBP | payroll | 1011 |
| MCUK | `BA-UK-GBP-03` | GBP | deposit | 1012 |
| MCUK | `BA-UK-EUR-01` | EUR | foreign_currency (scenario H's EUR account) | 1020 |
| MCUK | `BA-UK-USD-01` | USD | foreign_currency | 1040 |
| MIEG | `BA-EU-EUR-01` | EUR | operating | 1020 |
| MIEG | `BA-EU-EUR-02` | EUR | payroll | 1021 |
| MIEG | `BA-EU-EUR-03` | EUR | deposit | 1022 |
| MIEG | `BA-EU-GBP-01` | GBP | foreign_currency | 1010 |
| MIEG | `BA-EU-USD-01` | USD | foreign_currency | 1040 |
| MPME | `BA-ME-AED-01` | AED | operating | 1030 |
| MPME | `BA-ME-AED-02` | AED | payroll | 1031 |
| MPME | `BA-ME-USD-01` | USD | foreign_currency | 1040 |
| MPME | `BA-ME-EUR-01` | EUR | foreign_currency | 1020 |
| MPME | `BA-ME-GBP-01` | GBP | foreign_currency | 1010 |

- **Synthetic labels.** Names are `{company} {currency} {purpose} account`; bank names are
  "Synthetic Bank plc (demo)" (MCUK), "Synthetische Bank AG (demo)" (MIEG) and "Synthetic Gulf Bank
  PJSC (demo)" (MPME); account numbers are masked `SYN-****NNNN` (1001-1005 MCUK, 2001-2005 MIEG,
  3001-3005 MPME). The engine refuses any other number format. No real bank, branch, sort code or
  IBAN appears anywhere.
- **Matching rules.** One `reconciliation_rules` row per account with the bar values of scenario D:
  `date_tolerance_days` 3, `fee_keywords` "FEE,CHARGE", fee account 6500, suspense account 2900.
- **CSV mappings.** One mapping per account, "Standard CSV (Transaction ID, Date, Reference,
  Amount)": header row, comma delimiter, date format `YYYY-MM-DD`, columns `Transaction ID`, `Date`,
  `Reference` and one signed `Amount`.
- **Deterministic and audit-free.** The seed writes no `audit_logs` rows for these records (the
  engine's audit rows are dropped: the seed is a baseline, not a user's actions) and fixes every
  `created_at`/`updated_at` to 2025-01-01, so two `--reset` runs are identical.

**No banking transactions on Day 4.** The seed stores no bank statements, bank transactions,
reconciliation sessions, matches, adjustments, exceptions, suspense items or balance sheet
reconciliations, and **no journals**: the ledger stays empty, as the Day 2 trial balance and scenario
H require. The ledger side of scenario D (the opening-balance journal, L1-L9, the payroll stand-in)
and the statement itself are created through the app by the bar journeys, in the order of "How the
scenario D ledger side comes into being" in `docs/architecture/day-04-plan.md`; the seed holds only the
accounts, rules and mappings those journeys need.

### Day 5 additions (seed `day05.1`)

Code: `day5_access.py` (permissions), `gl_reference.py` (chart), `exchange_rates.py` (rates).
Contract: `docs/architecture/day-05-plan.md`.

**Day 5 permissions.** Added by `day5_access.insert_day5_access` after the Day 4 access data: the 10
permissions and 35 grants of the table "Permissions added on Day 5" in the plan (the tests parse that
table at run time and compare it with the database). Judged per company by the API, as Days 2 to 4.
SYS_ADMIN and EMPLOYEE hold none; AUDITOR is read-only (`fx.read`, `contracts.read`).
`fx.rates.read` (Day 3) keeps reading rates.

| Permission (module) | Granted to |
|---|---|
| `fx.read` (fx) | GROUP_FD, FD, FC, FM, TREASURY_ANALYST, AUDITOR |
| `fx.rates.manage` (fx) | FC, TREASURY_ANALYST |
| `fx.revaluations.prepare` (fx) | FC, FM, TREASURY_ANALYST |
| `fx.revaluations.approve` (fx) | GROUP_FD, FD, FC |
| `treasury.transactions.prepare` (treasury) | FM, TREASURY_ANALYST |
| `treasury.transactions.approve` (treasury) | GROUP_FD, FD, FC |
| `treasury.intercompany.prepare` (treasury) | FC, TREASURY_ANALYST |
| `treasury.intercompany.approve` (treasury; needed in both companies) | GROUP_FD, FD |
| `contracts.read` (contracts) | GROUP_FD, FD, FC, FM, TREASURY_ANALYST, AUDITOR, PROJECT_ACCOUNTANT, PROJECT_MANAGER, AR_OFFICER |
| `contracts.manage` (contracts) | FC, FM, PROJECT_ACCOUNTANT |

**Chart 40 -> 42.** Two intercompany accounts are added (CONVENTIONS section 8 allows new accounts,
never a change to a bar code): `1300` Intercompany receivable (asset, normal side Dr) and `2300`
Intercompany payable (liability, normal side Cr). They are not control accounts on Day 5.

**Synthetic demo exchange rates (496 rows).** Source `synthetic_demo`, `created_by_user_id` NULL,
`created_at` 2025-01-01. One rate per calendar day from 2026-09-30 to 2026-11-30 inclusive (62 days)
for eight pairs: USD->GBP, AED->GBP, GBP->EUR, USD->EUR, AED->EUR, GBP->AED, EUR->AED, USD->AED. Type
`closing` on 2026-09-30, 2026-10-31 and 2026-11-30, `daily` otherwise. Quoted like every rate: the
second currency per 1 unit of the first, 4 dp text, exact-date lookup only (a pair or date with no
row is still `rate_not_found`; nothing is derived by inversion or crossing).

**These rates are synthetic. They are not market data**, were never taken from a feed, and mean
nothing outside this demonstration; the application labels them "Synthetic (demo)".

**No EURGBP row is added.** The 8 `synthetic_bar` EURGBP rates of CONVENTIONS section 4 stay the only
EURGBP rows, unchanged: the bar and the Day 3 tests depend on it (the data-quality report fails if any
other EURGBP row appears).

*The generator* (`exchange_rates.demo_rates_on`) is a fixed formula with no randomness and no floating
point (`Decimal`, precision 28), so every run and every `--reset` gives the same text. With `d` the
number of days since 2026-09-30:

```text
wave(d, period, phase) = 2 * smoothstep(triangle(((d + phase) mod period) / period)) - 1
    triangle(x) = 1 - |2x - 1|          smoothstep(t) = t * t * (3 - 2t)     -> between -1 and +1

gbp_per_usd(d) = 0.79 * (1 + 0.012 * wave(d, 44, 11))    starts at 0.79, within +-1.2%
gbp_per_eur(d) = 0.87 * (1 + 0.010 * wave(d, 36,  9))    starts at 0.87, within +-1.0%   (internal only)
usd_aed        = 3.6725                                  the fixed peg, every day

USD->GBP = gbp_per_usd                 AED->GBP = gbp_per_usd / 3.6725
GBP->EUR = 1 / gbp_per_eur             USD->EUR = gbp_per_usd / gbp_per_eur
AED->EUR = gbp_per_usd / 3.6725 / gbp_per_eur
GBP->AED = 3.6725 / gbp_per_usd        EUR->AED = 3.6725 * gbp_per_eur / gbp_per_usd
USD->AED = 3.6725
each rounded HALF_UP to 4 dp
```

Because all eight rates derive from the same three quantities, they are cross-consistent on every day
(within the rounding of 4 dp), around EURGBP 0.87, USDGBP 0.79 and USDAED 3.6725. `gbp_per_eur` is an
internal quantity: it is never stored (EURGBP has only the bar rows). Examples: 2026-09-30 USD->GBP
0.7900, AED->GBP 0.2151, GBP->EUR 1.1494; 2026-10-31 USD->GBP 0.7810, GBP->AED 4.7025; 2026-11-30
EUR->AED 3.9764 (the tests pin these so a change of formula is deliberate).

**Insert-only rates and `--reset`.** Migration 0005 makes `exchange_rates` insert-only (triggers
`trg_exchange_rates_no_update` / `_no_delete`), so a manually entered rate (source `manual`, added in
the app by `fx.rates.manage`) can never be edited or deleted, and `--reset` could not clear it with a
plain `DELETE`. The reset therefore uses the documented trigger bypass it already used for the posted
journals (see "Running the seed"): inside its one transaction it reads every trigger from
`sqlite_master`, drops them all, deletes every row, recreates every trigger from the saved text and
re-seeds. Nothing else may bypass the rate triggers; a failure rolls the data and the triggers back
together. `--reset` twice gives identical tables (verified by sha256 in the tests, also after a
manual rate was added).

**No Day 5 transactions.** The seed stores no contracts or milestones, no revaluations, no FX
transactions, no intercompany records, no journals. The ledger stays empty (Day 2 trial balance,
scenario H). The bar's E, A and EUR 2m-contract ledger state is posted through the app by the bar
journeys (see "How E's ledger state comes into being" in the plan).

### Day 6 additions (seed `day06.1`)

Code: `day6_access.py` (permissions), `project_master.py` (project master data). Contract:
`docs/architecture/day-06-plan.md`.

**Day 6 permissions.** Added by `day6_access.insert_day6_access` after the Day 5 access data: the 8
permissions (module `projects`) and 22 grants of the table "Permissions added on Day 6" in the plan (the
tests parse that table at run time and compare it with the database). Judged per company by the API.
SYS_ADMIN, EMPLOYEE and the AP officer hold none; the AR officer holds only `projects.retention.prepare`;
AUDITOR is read-only (`projects.finance.read`). `projects.read`, `contracts.read` and `contracts.manage`
are unchanged.

| Permission | Granted to |
|---|---|
| `projects.finance.read` | GROUP_FD, FD, FC, FM, PROJECT_ACCOUNTANT, PROJECT_MANAGER, AUDITOR |
| `projects.budgets.prepare` | FC, PROJECT_ACCOUNTANT |
| `projects.take_on.prepare` | FC, PROJECT_ACCOUNTANT |
| `projects.forecasts.prepare` | PROJECT_ACCOUNTANT, PROJECT_MANAGER |
| `projects.variations.prepare` | PROJECT_ACCOUNTANT, PROJECT_MANAGER |
| `projects.wip.prepare` | PROJECT_ACCOUNTANT |
| `projects.retention.prepare` | PROJECT_ACCOUNTANT, AR_OFFICER |
| `projects.finance.approve` | GROUP_FD, FD, FC, FM |

**Project master data (AC1), demo values.** All 12 projects gain a start date, a planned completion
date, a client customer (a seeded customer of the project's company), a project manager (a
PROJECT_MANAGER user of that company) and a one-sentence description, written by
`project_master.insert_project_master` after customers and users exist. **These are deterministic demo
master data, not bar figures and not real projects**; the dates, clients and descriptions are invented.
Where the bar names a customer the seed uses it: TIU `CUS-UK-THAMES` (scenario C), BTH `CUS-UK-WMTP`
(scenario F), CBE `CUS-NL-NOORD` (the Day 5 EUR 2m contract). BTH starts 2024-07-01 (contract
`CT-UK-2024-011`, signed 2024-06-14) and TIU 2025-04-01 (contract `CT-UK-2025-004`, signed 2025-03-03,
planned completion 2026-11-20 = the contract's expected practical completion). Status stays `active`.

| Project | Start | Planned completion | Client | Project manager |
|---|---|---|---|---|
| LCT | 2025-04-07 | 2028-03-31 | CUS-UK-BEACON2 | michael.brennan |
| TIU | 2025-04-01 | 2026-11-20 | CUS-UK-THAMES | rachel.stanton |
| BTH | 2024-07-01 | 2027-03-31 | CUS-UK-WMTP | rachel.stanton |
| MRD | 2025-09-01 | 2027-12-17 | CUS-UK-JUBILE | michael.brennan |
| CBE | 2026-09-15 | 2028-06-30 | CUS-NL-NOORD | rachel.stanton |
| FLC | 2025-06-02 | 2027-05-28 | CUS-DE-RHEING | tobias.fischer |
| BEF | 2026-02-02 | 2028-01-28 | CUS-DE-FRANKE2 | tobias.fischer |
| MRE | 2025-10-01 | 2027-09-30 | CUS-NL-DELTA | melanie.braun |
| RPD | 2026-03-02 | 2028-03-31 | CUS-NL-HAVENP2 | melanie.braun |
| DWD | 2025-05-05 | 2027-06-30 | CUS-AE-ALREEM | yousef.khoury |
| ADA | 2025-11-03 | 2028-02-29 | CUS-AE-ALFALA | yousef.khoury |
| RIC | 2026-01-12 | 2027-12-17 | CUS-SA-NAJRAN | yousef.khoury |

**The seed stays empty of transactions and of Day 6 workflow records.** No budgets, take-ons,
variations, forecasts, WIP valuations, retention releases or contracts, no journals and no ledger
entries: the 10 new Day 6 tables (`project_budgets`, `project_budget_lines`, `project_take_ons`,
`project_costs`, `project_revenue`, `project_variations`, `project_forecasts`,
`project_forecast_lines`, `work_in_progress`, `project_retention`) hold 0 rows, and `contracts` stays at
0 as on Day 5. The bar journeys (F and C) create all of them through the app, so the seed cannot
disturb scenario H or the Day 4 opening balances. The data-quality report lists these tables as the
Day 6 transaction tables, like Day 5's.

### Day 7 additions (seed `day07.1`)

Code: `day7_access.py` (permissions), `employees.py` (employees, salary history, allocation shares),
`payroll.py` (rule set, pay elements, the loan), `expenses.py` (categories), `gl_reference.py` (4
accounts). Contract: `docs/architecture/day-07-plan.md`.

**Day 7 permissions.** Added by `day7_access.insert_day7_access`: 13 permissions (modules `workforce`,
`payroll`, `expenses`, `procurement`) and 57 grants, exactly the table "Permissions added on Day 7" in
the plan (the tests parse that table at run time). Judged per company by the API. SYS_ADMIN holds none;
AUDITOR holds the three read permissions only. `expenses.claim` and `procurement.requisitions.create`
go to every role that has a linked employee (all roles except AUDITOR and SYS_ADMIN, EMPLOYEE
included); `expenses.manager.approve` is also judged by the line-manager link at run time.

| Permission | Granted to |
|---|---|
| `workforce.employees.read` | GROUP_FD, FD, FC, FM, HR_PAYROLL, AUDITOR; PROJECT_MANAGER and PROJECT_ACCOUNTANT (name, role, cost centre only; pay needs `payroll.read`) |
| `workforce.employees.manage` | HR_PAYROLL |
| `payroll.read` | GROUP_FD, FD, FC, HR_PAYROLL, AUDITOR |
| `payroll.prepare` | HR_PAYROLL |
| `payroll.approve` | GROUP_FD, FD, FC |
| `expenses.claim` | every role with a linked employee (11 roles) |
| `expenses.read` | GROUP_FD, FD, FC, FM, AP_OFFICER, HR_PAYROLL, AUDITOR |
| `expenses.manager.approve` | PROJECT_MANAGER, FM (and the line manager, judged at run time) |
| `expenses.finance.approve` | FC, FM |
| `expenses.reimburse.prepare` | AP_OFFICER |
| `expenses.reimburse.approve` | FC, FM |
| `procurement.requisitions.create` | every role with a linked employee (11 roles) |
| `procurement.requisitions.approve` | FM, FC, PROJECT_MANAGER |

**250 employees (decision D2, Q2).** `EMP-{CC}-{NNNN}` (CC = UK, DE, AE for MCUK, MIEG, MPME), unique.
The three scenario-G employees come exactly from `scenario-G.yaml` `inputs.employees` (id, role,
cost centre = department, annual salary; allowance and post-tax deduction in `payroll.py`): EMP-UK-0012
Site Manager LCT (Operations), EMP-UK-0047 Quantity Surveyor (Commercial), EMP-UK-0103 Finance
Assistant (Finance), pay group `UK-MONTHLY-DEMO`. Their names and start dates are invented demo
values. The other 247 are generated deterministically (no random numbers, no clock): MCUK 147, MIEG
62, MPME 38, spread over the 39 cost centres of their own company (every cost centre has people), with
a cost centre manager each and the company's Managing Director at the top of the line-manager chain.
34 of the 247 are the people behind the demo users (every user except the two auditors and the system
administrator): same name, job title and department, and `user_id` set (a linked user for
self-service). `callum.reid` is linked to a generated MCUK Engineering employee whose line manager is
the employee linked to `michael.brennan`. A few generated employees are leavers (with a leave date;
nobody reports to them) or fixed-term.

**Pay groups, and what is NOT processed in the demo.** Only the three scenario-G employees are in the
processed pay group `UK-MONTHLY-DEMO` (the October 2026 MCUK payroll). The other 147 MCUK employees are
pay group `UK-MONTHLY`, MIEG `DE-MONTHLY` and MPME `AE-MONTHLY`: **not processed in the demo** (no
payroll run exists for them, and payroll is built for MCUK only because the rule set is UK-flavoured;
they are master data and can claim expenses). `employees.PAY_GROUPS` carries the label for the screens.

**Salaries, pay elements, allocation shares.** Salaries are in the company's currency, demo values
(MIEG at 105 %, MPME at 420 % of a GBP base, rounded to 500); employees who started before April 2025
have two salary rows (the history), the G employees one row equal to the YAML salary. Pay elements:
the G allowances (account 6020: Site allowance 0012, Car allowance 0047) and EMP-UK-0047's post-tax
deduction "Season ticket loan repayment" on 1190, linked to its `employee_loans` row whose brought-
forward balance is the scenario-H opening of 1190 (a test reads `scenario-H.yaml`); no other loan exists,
so the loans register equals 1190. Demonstration allowances (site staff, managers) are demo values.
Every employee has one 100.00 % allocation (decision D3, a management allocation, not posted): 0012 to
Operations and project LCT, 0047 to Commercial, 0103 to Finance (fixture, not bar), the others to their
own cost centre.

**Payroll rule set.** `UK-ILLUSTRATIVE-2026` (MCUK, `is_illustrative` 1) carries the hours divisor,
overtime multiplier, five percentages, three thresholds and the scope warning of `scenario-G.yaml`
`inputs.illustrative_rules` and `inputs.scope_warning`, verbatim. The values are carried in `payroll.py`
and `tests/test_seed_day7.py` asserts seeded == YAML for every rule value and the warning.

**Expense categories.** Six per company (TRAVEL, ACCOMMODATION, SUBSISTENCE, PARKING on 6200; MILEAGE on
6210; TOOLS on 6220), `is_illustrative` 1: the policy limits and the mileage rate are **illustrative
demonstration values** (GBP base, scaled to EUR and AED), not a real policy and not HMRC rates.

**The seed stays empty of transactions and of Day 7 workflow records.** No payroll runs, payslip
components, payroll allocations, expense claims, lines, approvals, reimbursement batches or
requisitions, no journals and no ledger entries (`DAY7_WORKFLOW_TABLES` pins the 10 tables at 0). The
journeys create them through the app, so the seed cannot disturb scenario H (the loan b/f is not
posted: the take-on journal is posted in the app).

### Day 3 master data

Everything is fictional and deterministic (fixed pools, `random.Random` seeded with fixed strings,
`created_at` of 2025-01-01). Codes are `SUP|CUS|CON-{CC}-{X}`, valid per
`engines/numbering.validate_party_code` and unique group-wide; `CC` follows the plan (`UK` for the
United Kingdom, while `country_code` holds ISO `GB`). Every party belongs to one company. About one
generated supplier in 30 and one generated customer in 17 is inactive, to exercise the active flag
(never a bar party; all contractors are active).

| | MCUK | MIEG | MPME | Total |
|---|---|---|---|---:|
| Suppliers | 120: 100 GBP, 20 EUR (DE, NL, FR, IE) | 35 EUR (DE, NL, AT) | 25: 18 AED (AE), 7 USD (SA, IN, US) | 180 |
| Customers | 20: 18 GBP, 2 EUR | 8 EUR | 7: 5 AED, 2 USD | 35 |
| Contractors | 70 GBP | 25 EUR | 25: 18 AED, 7 USD | 120 |

Suppliers carry a type (materials, subcontractor, plant, services, utilities, other) and 30, 45 or 60
day terms; customers carry a credit limit and terms; contractors are limited companies, umbrella
(MCUK only) or sole traders.

**Bar counterparties** are seeded first with the bar's exact codes, names, currencies and 30-day
terms, all in MCUK (the tests read the bar YAML at run time): SUP-DE-RHEIN Rheinstahl Baustoffe GmbH
(EUR); SUP-UK-KESTR Kestrel Scaffolding Ltd, SUP-UK-NORTH Northgate Plant Hire Ltd, SUP-UK-APEX Apex
Electrical Ltd, SUP-UK-MIDCV Midland Civil Subcontractors Ltd (GBP); SUP-DE-BAYRN Bayern Fertigteile
GmbH (EUR); CON-UK-OKAFOR Okafor Site Services Ltd (limited company, GBP); CUS-UK-THAMES Thameside
Developments Ltd, CUS-UK-HARBR Harbour Retail Ltd, CUS-UK-WMTP West Midlands Transit Partnership
(GBP); CUS-NL-NOORD Noordzee Energie B.V. (EUR). The bar states the "Ltd" of Kestrel, Apex and
Harbour (scenario D); for Northgate Plant Hire scenario H gives no legal suffix, so "Ltd" is an
assumption.

**Assignments.** One per contractor, on a project of the contractor's company (AED contractors on
DWD or ADA, USD contractors on RIC), with an hourly rate, dates in 2026 and a named approver who
holds `timesheets.approve` in that company: michael.brennan (LCT, TIU) or rachel.stanton (BTH, MRD,
CBE) in MCUK; tobias.fischer (FLC, RPD) or melanie.braun (BEF, MRE) in MIEG; yousef.khoury in MPME.
Numbers are `ASG-{UK|EU|ME}-2026-{NNN}`, 001 upward per company. `ASG-UK-2026-031` is scenario B's:
CON-UK-OKAFOR on LCT, GBP 62.50 an hour (6250 minor), 2026-09-01 to 2026-12-18, approver
michael.brennan. Status is `ended` when the end date is before the demonstration date, else `active`.

**No transactions on Day 3.** The seed creates no purchase orders, goods receipts, invoices, credit
notes, payments, receipts, timesheets or journals. The ledger stays empty because the Day 2 bar trial
balance starts from an empty ledger and scenario H's October close must contain only the bar's own
journals: the bar journeys are created through the app. The PART 4.1 transaction volumes (1,000 POs,
2,500 supplier invoices, 800 customer invoices, 3,000 timesheets) are **not** seeded on Day 3; this is
an open decision for the product owner (they must not post into MCUK October 2026 or they would break scenario H).

### Cost-centre owners (budget holders)

Rule, applied in `companies.derive_cost_centre_owners()` and re-checked independently by
the data-quality report:

1. Never a user whose role is AUDITOR (audit independence) or EMPLOYEE (not a budget holder).
2. Candidates are users with the same home company and department, ranked FD, FC, FM,
   PROJECT_MANAGER, then other roles. With several cost centres in one department, the
   n-th cost centre takes the n-th candidate.
3. Otherwise, for FIN, FCT, AP, AR, TRS and EXE cost centres, the entity's Finance Director.
4. Otherwise no owner (`owner_user_id` NULL).

### Demo date D and period status

D defaults to `2026-11-16`; override with `--demo-date YYYY-MM-DD` or env
`NSIMBE_DEMO_DATE` (the flag wins). D must lie in 2026-10-01 to 2028-09-30 so that an open
period contains it. Stored as `system_settings.demo.date`.

- FY2025/26 periods (Oct 2025 to Sep 2026, `fiscal_year` 2025): `closed`, `closed_at` = midnight at the start of the day after the period ends.
- Periods from Oct 2026 (period 01 of FY2026/27) to the month of D: `open`.
- Every later period: `future`.

Day 1 does not pretend to have closed any FY2026/27 period (the 30 September 2026 year-end close is complete, per the frozen bar); the close workflow is Day 9. A
company's current period is the open period containing D (`periods.current_period`).
Example: D = 2026-11-16 gives Oct and Nov 2026 open (periods 01 and 02 of FY2026/27), Dec 2026 to Sep 2027 and all of FY2027/28 future, and Sep 2026 and earlier closed.

### Day 8 (seed version `day08.1`): reporting and FP&A

**Permissions.** 11 new permissions (85 in total) and 43 new grants (369 in total), judged per company, exactly as the Day 8 plan table. `reports.read` and `budgets.read` / `forecasts.read`: GROUP_FD, FD, FC, FM, PROJECT_ACCOUNTANT, AUDITOR. `reports.projects.read`: those plus PROJECT_MANAGER (project profitability, not the statements). `reports.export`: GROUP_FD, FD, FC, FM, AUDITOR. `management_accounts.prepare`, `budgets.manage`, `forecasts.manage`: FM, FC. `management_accounts.issue`: GROUP_FD, FD, FC. `budgets.approve`, `forecasts.approve`: GROUP_FD, FD. SYS_ADMIN holds none; AUDITOR reads and exports only.

**Statement definitions (data).** Written by `reporting.seed_report_definitions`: `PL-STD` (profit and loss), `BS-STD` (balance sheet) and `CF-INDIRECT` (cash flow, indirect). Every chart account (46) is mapped to exactly one line of PL-STD (income, cost of sales, expense and finance types) or of BS-STD (asset, liability and equity types); every balance-sheet account carries a cash-flow role; all bank GL accounts are on `cash_at_bank`. Definition rows carry the fixed seed timestamp, so a reset gives identical tables. An account added later must be mapped: the data-quality check and a test fail otherwise.

**Synthetic budget fixture.** `backend/app/demo_data/fixtures/budget_mcuk_fy2027.csv`: header `account_code,period,amount`, 156 rows (13 P&L accounts x the 12 months 2026-10 to 2027-09), amounts in major units with 2 decimals in the account's normal-side direction, phased evenly from the plan's annual amounts (4000 15,000,000.00; 5100 1,800,000.00; 5200 11,400,000.00; 6000 126,000.00; 6010 7,200.00; 6020 7,800.00; 6100 18,600.00; 6110 11,400.00; 6200 6,000.00; 6300 36,000.00; 6500 1,200.00; 6700 18,000.00; 6800 120,000.00; 7100 and 7200 no rows). It is demonstration data, not a bar figure, labelled "Synthetic demonstration budget" by the screens. It is **not seeded**: the journeys load it through the budget import, so `budgets`, `budget_lines`, `forecast_versions`, `forecast_lines`, `forecast_scenarios`, `forecast_assumptions`, `management_accounts`, `management_account_comments` and `report_runs` are empty after the seed. The seed posts nothing; the ledger stays empty.

### Day 9 additions (seed version `day09.1`): audit, controls, close, access and compliance

Code: `day9_access.py` (permissions and grants), `controls.py`, `access_controls.py`, `compliance.py`
(data modules owned by the engine pieces, registered in `seed.py`), `validation_day9.py` (data
quality). Contract: `docs/architecture/day-09-plan.md`. Everything below is **synthetic
demonstration data**; no workflow table holds a row and the seed writes no `audit_logs` row.

**Permissions.** 16 new permissions (101 in total) and 54 new grants (423 in total), judged per
company, exactly as the Day 9 plan table. `audit.read`, `audit.export`: GROUP_FD, FD, FC, AUDITOR.
`controls.read`, `findings.read`: GROUP_FD, FD, FC, FM, AUDITOR. `controls.test`: FC, FM, AUDITOR
(the auditor tests the access review only, enforced by the control). `controls.signoff`,
`periods.close`: GROUP_FD, FD, FC. `periods.reopen`: GROUP_FD, FD. `findings.raise`,
`findings.close`: AUDITOR. `findings.respond`: FD, FC, FM. `compliance.read`: GROUP_FD, FD, FC, FM,
HR_PAYROLL, AUDITOR. `compliance.complete`: FC, FM, HR_PAYROLL. `access.read`, `backups.read`:
GROUP_FD, FD, FC, AUDITOR, SYS_ADMIN. `backups.manage`: SYS_ADMIN. SYS_ADMIN holds only
`access.read`, `backups.read` and `backups.manage`: it runs backups and has no finance, audit or
control permission.

**Control register (42 rows).** Per company, nine close controls CC1..CC9 (automated, each with an
evaluator, owner role and due working day) and five manual key controls KC1..KC5 (quarterly user
access review, supplier bank-detail change verification, manual journal review, balance-sheet
reconciliation review, backup restore test). MCUK's nine close controls carry the `control` and
`pass_condition` text of scenario H `inputs.close_controls` verbatim (a test compares them with the
YAML). CC2 and CC3 are bound to a bank account of the company (MCUK: BA-UK-GBP-01 and BA-UK-EUR-01;
MIEG and MPME to their own accounts); CC4, CC5 and CC8 to accounts 2100, 1100 and 2900. **The manual
key controls are synthetic** (wording and owners are illustrative); they are tested and signed off
by people and never gate a close. Nothing outside CC1..CC9 can block a company's close.

**Approval matrix (69 rows) and thresholds.** For each company and each of 13 document types
(manual journal, supplier invoice, payment batch approval and release, customer invoice, customer
receipt, bank adjustment, suspense clearance, FX revaluation, payroll run, expense claim finance
stage, period close, period reopening) the lower band (from 0) names exactly the roles that hold the
document's approve permission; the upper band names FD and GROUP_FD only. Close and reopen carry no
amount, so each has one open band. The expense claim finance stage has no upper band because
neither FD nor GROUP_FD holds that permission (an amount above the threshold fails closed). **The
thresholds are synthetic**: GBP 1,000,000 (MCUK), EUR 1,150,000 (MIEG), AED 4,600,000 (MPME),
functional currency; every band note says so. They are not a real delegation of authority, and the
matrix is read-only in the application (it changes by seed or migration).

**Segregation-of-duties rules (17).** Pairs of permissions one person should not hold together:
system administration (`backups.manage`) with each finance approval permission (eleven rules), payment batch approval with release, supplier
master maintenance with payment release, payment preparation with payment release, employee master
maintenance with payroll approval, bank statement import with reconciliation sign-off, journal
preparation with period close. A rule names the per-document check that mitigates it where one
exists; the seed has zero unmitigated conflicts (a data-quality check and a test).

**Compliance obligations (11) and occurrences (83).** MCUK: PAYE and RTI monthly, CIS monthly return,
VAT quarterly, Companies House confirmation statement and annual accounts, CT600. MIEG: UStVA
monthly. MPME: UAE VAT quarterly. Each company also has the internal month-end close (12 occurrences,
completed when the period closes, read live). **The deadlines are illustrative, labelled "Illustrative
deadline - not legal advice"**; only filing dates are listed (no VAT, CIS or tax figures), the UAE
tax periods are assumed and the Companies House review date is synthetic. Occurrences cover
FY2026/27 (October 2026 to September 2027) and all start `open`.

**Empty after the seed.** Close attempts and sign-offs, control tests, sign-offs and evidence,
attachments, findings, actions and finding evidence, backup history and `audit_logs`: people create
them through the app. The seed is deterministic (two runs give identical rows and ids) and
idempotent for the register, matrix, rules and compliance data.

## Running the seed

Prerequisites: backend venv installed. Run from `backend/` in PowerShell. Use your own
password; it is never printed or stored in plain text (each user gets a salted scrypt hash).

```powershell
cd backend
$env:NSIMBE_DEMO_PASSWORD = "<choose-a-local-demo-password>"   # at least 12 characters
.venv\Scripts\alembic upgrade head                 # create / upgrade the schema
.venv\Scripts\python -m app.demo_data.seed         # first load
.venv\Scripts\python -m app.demo_data.seed --reset # wipe all data, then reload
.venv\Scripts\python -m app.demo_data.seed --reset --demo-date 2026-03-31
```

The database is `data/db/nsimbe.sqlite3` unless `NSIMBE_DATABASE_URL` is set.

Behaviour:

- Refuses (exit 2, nothing written) if the password variable is unset or under 12 characters,
  if the schema is not at the Alembic head (run `alembic upgrade head`), if D is out of range,
  or if data already exists and `--reset` was not given.
- `--reset` deletes every row of every table (children before parents, including sessions,
  audit logs, journals and ledger entries) and re-inserts, all in one transaction. Migration
  0002 and 0003's SQLite triggers refuse to change or delete posted or rejected journals and ledger
  entries (and 0005's make exchange rates insert-only and freeze posted revaluations, FX transactions
  and intercompany records), so inside that transaction the reset reads every trigger definition from
  `sqlite_master`, drops the triggers, deletes the rows, and recreates the triggers from the
  saved definitions. It works on a development database where journals were posted through
  the app. A failure rolls back the data and the triggers together (verified by tests); the
  triggers are never left disabled.
- The whole seed is one transaction: any error, or any failing data-quality check, rolls back
  everything (a failed `--reset` leaves the previous data intact).
- Deterministic: fixed insert order, no randomness except password-hash salts, fixed
  `created_at`/`updated_at` of 2025-01-01. Two `--reset` runs with the same D give identical
  rows and ids in every table (excluding `password_hash`).
- Exit codes: 0 success, 1 failure or failed data-quality check, 2 refused.

## Data-quality report

Run after every seed, printed, and written to `data/db/seed-report.md` (beside the database
file; `data/db/` is gitignored). `validation.run_data_quality(session)` returns one line per
check, each PASS, FAIL or NOT APPLICABLE with a count checked and the details of failures.

| Check | Passes when |
|---|---|
| Entity relationships | every foreign key value resolves to a parent row (explicit query, not just the SQLite pragma) |
| Missing references | every user has a role, every role a permission, every company a cost centre and periods |
| Invalid currencies | codes are three capital letters, minor units 0-4, each functional currency exists |
| Transaction ownership | every user has an existing home company and department; every cost centre an existing company and department |
| Role scope | group-scope assignments only for roles allowing it; entity assignments reference existing companies |
| Cost-centre owner rules | owner's home company equals the cost centre's company; owner role is not AUDITOR or EMPLOYEE |
| Financial period consistency | every company's `fiscal_year_start_month` is 10 (fixed by the bar, not read from the database); per company and fiscal year exactly 12 contiguous monthly periods starting in October; each period's name matches its month; statuses follow the D rule; closed periods have `closed_at`; an open period contains D |
| Department hierarchy | no cycles, every parent exists, single root EXE |
| Record counts against plan | 3 companies, 4 currencies, 15 departments, 39 cost centres, 13 roles, 74 permissions, 326 role permissions, 37 users, 37 role assignments, 108 periods, 46 accounts, 12 projects, 180 suppliers, 35 customers, 120 contractors, 120 assignments, 504 exchange rates (8 bar + 496 demo), 15 bank accounts, 15 rules rows, 15 mappings, 250 employees, 1 loan, 1 rule set, 18 expense categories, and 0 of every ledger, Day 3 transaction, Day 4 banking transaction, Day 5 FX/treasury, Day 6 project-finance and Day 7 workflow table |
| System settings and synthetic labelling | required settings present, seed version current, synthetic e-mail domain and registration prefix |
| Chart of accounts | the 46 rows (33 bar accounts, the 7 bank GL accounts, 1300, 2300, and 2240, 6200, 6210, 6220) equal `CHART_OF_ACCOUNTS` exactly: no missing or extra account; code, name, type, normal side, contra flag, control type, description and active flag all as defined |
| Projects | the 12 rows equal `PROJECTS`: name, company, location, type, currency, status active |
| Permission grants | the permission catalogue (codes and modules), every role's `allows_group_scope` and every role's exact set of granted permissions equal the Day 1 to 7 definitions (a moved grant is caught even when the counts still match) |
| One role per user | every user holds exactly one role assignment |
| General ledger starts empty | no journal headers, lines, ledger entries or journal sequences exist after the seed |
| Party codes valid and unique | Day 3: every supplier, customer and contractor code passes `validate_party_code` for its type; no code is used twice across the three tables |
| Party company and currency | Day 3: each party's company exists, its currency exists and suits the company (MCUK GBP or EUR, MIEG EUR, MPME AED or USD); suppliers and customers carry a 2-letter country |
| Bar parties and assignment | Day 3: the 11 bar counterparties exist with the bar's company, name, currency and terms, and ASG-UK-2026-031 matches scenario B |
| Contractor assignments | Day 3: every contractor has an assignment; contractor, project and approver belong to the assignment's company; the approver holds `timesheets.approve` there; the number is `ASG-{prefix}-{start year}-{NNN}` |
| Exchange rates equal the bar | Day 3: the EURGBP rows and the `synthetic_bar` rows are exactly the 8 rows of CONVENTIONS section 4 (rate, type, source); the Day 5 demo and manual rates on other pairs are checked by the two Day 5 rate checks below |
| Payment allocation | Day 3 sub-ledger: a supplier payment equals its lines (invoices less credit notes cleared), amount and carrying; a receipt equals its allocations; no supplier invoice, credit note or customer invoice is settled for more than its value; no clearing of another counterparty's or customer's document |
| AP sub-ledger to control account 2100 | Day 3: per company and counterparty, approved invoices less approved credit notes less released payments' invoice lines plus their credit-note lines (and, from Day 5, the functional adjustments of posted FX revaluations) equal the ledger 2100 balance, in functional and transaction currency |
| AR sub-ledger to control account 1100 | Day 3: open amount due per customer (approved invoices less approved receipts' allocations, plus from Day 5 the functional adjustments of posted FX revaluations) equals the ledger 1100 balance |
| Retention held to control account 1110 | Day 3: retention held per customer (plus the adjustments of posted revaluations of 1110) equals the ledger 1110 balance |
| Document and journal traceability | Day 3: every approved document (released payment) has a posted journal of the right `source` whose `source_reference` is the document number; unapproved documents have no journal; every sub-ledger journal is claimed by exactly one document (opening-balance, bank-source and, from Day 5, revaluation, FX conversion and intercompany journals are traced by their own checks) |
| Timesheet hours identity | Day 3: lines sum to the submitted hours; approved + disputed = submitted; status, dispute reason, named approver (not the recorder) and assignment dates agree; a self-bill equals approved hours x rate |
| Journal balancing | non-draft journals balance in functional currency, header totals equal their lines, every posted line has a ledger entry |
| Bank accounts equal the plan | Day 4: each of the 15 planned accounts exists with its company, currency and GL account; every account carries its company's prefix and its currency in its code, a masked `SYN-****NNNN` number and a "(demo)" bank name |
| Bank account GL links and currency | Day 4: each active bank account is linked to an active asset GL account, unique per company; its currency exists and matches the GL account's naming family ("Bank – GBP ..." is a GBP account) |
| Reconciliation rules | Day 4: exactly one rules row per bank account; tolerance 0-31 days, non-blank keywords, an active expense or finance fee account, a usable liability or asset suspense account other than the bank's own |
| Statement import mappings | Day 4: at least one mapping per bank account, each valid under the import rules (`validate_mapping`) |
| Bank statement and transaction integrity | Day 4: each statement and transaction sits on its bank account's company, in its currency; recorded row and duplicate counts equal the stored rows; opening + non-duplicate rows = closing; a session sits on its statement's account. NOT APPLICABLE until a statement exists |
| Bank journal traceability | Day 4: every posted `bank_charges`, `bank_suspense` and `suspense_clearance` journal is in the BK series and traces to a posted adjustment, suspense item or clearance of the same company, and vice versa; a cleared suspense item has a clearing journal. NOT APPLICABLE until one exists |
| Reconciliation match integrity | Day 4: every active match item names an existing bank transaction or ledger entry of its session's company and bank account (ledger entries on the account's GL account); no ledger entry or bank row is in two active matches; an active match has both sides, a reversed one none. NOT APPLICABLE until a match exists |
| Opening balance journals | Day 4: at most one live (not rejected) opening-balance journal per company, in the company's OB series. NOT APPLICABLE until one exists |
| Exchange rate rules | Day 5: every rate is between two different existing currencies, positive with exactly 4 dp, of a known type (daily/closing) and source (synthetic_bar/synthetic_demo/manual); the 8 bar EURGBP rates exist with source `synthetic_bar`, the rate and type of CONVENTIONS section 4, and no other EURGBP row (any date, any source) exists |
| Synthetic demo rates equal the generator | Day 5: the `synthetic_demo` rows equal `exchange_rates.demo_rows()` exactly (496 rows: every pair, every day 2026-09-30 to 2026-11-30, rate, type), nothing missing and nothing extra |
| FX revaluation integrity | Day 5: a revaluation sits on a period of its company and is dated at the period end; its journal (source `fx_revaluation`, same company, GL date = revaluation date, status posted/pending_approval/rejected for posted/proposed/rejected) holds exactly the item line and the 7200 line of each stored item (account, side, currency, transaction 0 on the item line, closing rate, functional amount, counterparty, reference) and nothing else, with debit = credit = the items' adjustments; gain, loss, net and item count agree with the items; at most one live (not rejected) revaluation per company and period; an item that names a document names one of that counterparty, company and currency. NOT APPLICABLE until one exists |
| Contract and milestone integrity | Day 5: a contract carries its company's number prefix, a customer and project of its company and (foreign currency) the signing-date rate of `exchange_rates` (1.0000 in the functional currency); milestone amounts add to the contract value and shares to 100.00; a linked invoice is approved, of the same company, customer and currency, with gross = the milestone amount. NOT APPLICABLE until one exists |
| FX transaction integrity | Day 5: bank accounts belong to the company and currencies of the record; posted <=> its journal posted (source `fx_conversion`, same company; a pending record's journal is pending, a rejected one's rejected); a posted journal credits the sell account and debits the buy account in their currencies and amounts and carries a 7100 line of the stated realised FX (none when it is 0); every posted `fx_conversion` journal belongs to a record. NOT APPLICABLE until one exists |
| Intercompany journals and 1300 / 2300 agreement | Day 5: bank accounts belong to the two companies in the record's currency; posted <=> both journals posted (source `intercompany`, one per company); per record the sending company's 1300 debit agrees with the receiving company's 2300 credit in the record's currency and amount, each beside its bank line; every posted `intercompany` journal belongs to a record. NOT APPLICABLE until one exists |
| Settlement bank accounts | Day 5: a payment batch or customer receipt settles through a bank account of its own company, and its `bank_account_code` is the GL code of that bank account. NOT APPLICABLE until one exists |
| Project master data | Day 6: every project's planned completion is not before its start; its client customer belongs to the project's company and its project manager holds PROJECT_MANAGER in that company; the 12 seeded projects carry exactly the demo master data of `project_master.py`. Runs on the seed (PASS, 12 checked) |
| Project allocation integrity | Day 6 (was a static "no project cost records exist before Day 6" placeholder): every ledger entry that carries a project belongs to a project of the same company. NOT APPLICABLE until a ledger entry carries a project |
| Project budget integrity | Day 6: an approved budget's total equals the sum of its lines (non-negative, one per category); at most one live budget per project and type. NOT APPLICABLE until one exists |
| Project take-on integrity | Day 6: an approved take-on is dated in a closed period of the project's company; its cost and billed rows belong to the project and are not negative; one live take-on per project. NOT APPLICABLE until one exists |
| Retention release integrity | Day 6: a posted release is tied to an approved `retention_release` invoice (same company, customer, project, number, amount and certificate date, no retention withheld) whose posted `ar_invoice` journal credits 1110 (with the project) and debits 1100 by the release amount; a release never exceeds the retention held. NOT APPLICABLE until one exists |
| WIP valuation integrity | Day 6: a WIP row has no journal (Day 6 posts none), its position is earned revenue less billed, and its period is a period of the project's company containing the valuation date. NOT APPLICABLE until one exists |
| Project finance segregation of duties | Day 6: on every budget, take-on, variation, forecast, WIP valuation and retention release the approver and the rejector differ from the preparer and an approved or posted record names its approver. NOT APPLICABLE until one exists |
| Employee master integrity | Day 7: numbers are `EMP-{CC}-{NNNN}` with the company's country code and unique; the cost centre belongs to the employee's company and department; the line manager and linked user belong to the company; nobody is their own manager, in a manager loop or reports to a leaver; a leaver has a leave date; the seed holds 250 employees and exactly the three G employees in `UK-MONTHLY-DEMO`. Runs on the seed (PASS, 250 checked) |
| Employee pay data | Day 7: every employee has positive salaries with unique effective dates starting no later than the start date; an allowance is on 6020, a deduction on 1190 or a 2xxx account, a loan repayment on 1190 and linked to a loan of the same employee; no negative loan b/f. PASS on the seed (338 checked) |
| Payroll rule set | Day 7: every stored rule set is illustrative with a scope warning and valid divisor, multiplier and percentages; `UK-ILLUSTRATIVE-2026` equals its seed values (which a test compares with scenario G). PASS on the seed (1 checked) |
| Allocation shares | Day 7: every employee's shares of one effective date add up to exactly 100.00, in cost centres and projects of the employee's company; every employee has an allocation. PASS on the seed (250 checked) |
| Expense categories | Day 7: every company has the six categories mapped to 6200, 6210 or 6220, illustrative, with the seed limits; only a per-mile category has a rate. PASS on the seed (18 checked) |
| Employee loans to ledger 1190 | Day 7: per company, loan register (b/f less repayments deducted in approved or paid runs) equals the ledger 1190 balance. NOT APPLICABLE while the ledger holds no 1190 entry (the take-on is posted in the app) |
| Employee expenses payable to ledger 2240 | Day 7: per company and employee, approved unpaid claims equal the ledger 2240 credit balance; every approved or paid claim has its journal; every 2240 entry carries an employee. NOT APPLICABLE with no claims and no 2240 entries |
| Payroll run journal ties | Day 7: every approved or paid run has a posted, balanced journal of its company, without dimensions, whose debits equal the run's employer cost and whose 2230 credit equals its net pay; a net pay journal debits 2230 by the net pay; a paid run has one. NOT APPLICABLE until a run is approved |
| Workforce journal traceability | Day 7: every journal of source `payroll`, `expense_claim` or `expense_reimbursement` is claimed by exactly one payroll run (journal or net pay journal), expense claim or reimbursement batch of the same company, and every journal a record names exists with the right source (an adopted net pay stand-in is a manual journal and exempt). These sources are excluded from the Day 3 AP/AR traceability check, which would otherwise report them unclaimed. NOT APPLICABLE until one exists |
| Workforce segregation of duties | Day 7: on payroll runs, expense claims and reimbursement batches the approver is not the preparer (or claimant), the finance approver is not the manager approver, an approved record names its approver. NOT APPLICABLE until one exists |
| Close controls per company | Day 9: every company has exactly nine active close controls CC1..CC9 in order, automated with a known evaluator and resolvable bindings (CC2 and CC3 to a bank account of the company, CC4, CC5 and CC8 to a chart account; CC3 may be unbound only where the company has no foreign-currency bank account). PASS on the seed (27 checked) |
| Approval matrix covers every amount | Day 9: every company x matrix document type has bands from 0 with no gap or overlap and an open last band; the one stated exception (expense claim finance stage: no FD or GROUP_FD holds the permission, so it fails closed above the threshold) is named in the note. PASS on the seed (39 checked) |
| Approval matrix roles equal permission holders | Day 9: each lower band names exactly the roles that hold the document's approve permission in the seeded grants; each upper band is FD or GROUP_FD only, holding it. PASS on the seed (39 checked) |
| Segregation of duties conflicts | Day 9: rules exist and name real permissions; the live conflict report has zero unmitigated conflicts. PASS on the seed (17 checked) |
| Compliance occurrences for FY2026/27 | Day 9: every obligation has occurrences, at least one due inside FY2026/27 and none before it, each of its own company. PASS on the seed (11 checked) |
| Day 9 workflow tables empty | Day 9: close attempts and sign-offs, control tests, sign-offs and evidence, attachments, findings, actions, finding evidence and backup history hold no row after the seed. PASS on the seed (10 checked); FAILS on a database in use, like the ledger-starts-empty check |
| Audit log empty after the seed | Day 9: `audit_logs` holds no row after the seed (the seed writes none). PASS on the seed |
| Scenario completeness | NOT APPLICABLE with the reason "no scenario records are seeded ...". Never reported as PASS (the former "Bank transaction integrity" placeholder is now the real Day 4 checks above) |

The seven sub-ledger checks (Payment allocation to Journal balancing) are real functions that return
NOT APPLICABLE when there is nothing to check, so a fresh seed (no transactions) reports them NOT
APPLICABLE, never PASS. The Day 3 checks live in `validation_day3.py` and are exercised against the bar
journeys written directly into a test database. The four Day 4 integrity checks (statements, bank
journals, matches, opening balances) are real functions in `validation_day4.py` that behave the same
way, and are exercised against a hand-built reconciliation world (statement, adjustments, suspense
clearance, match). The two Day 5 rate checks run on the seeded rates (PASS); the five Day 5 integrity checks (revaluations, contracts, FX transactions, intercompany, settlement bank accounts) are real functions in `validation_day5.py` that behave the same way and are exercised against a hand-built Day 5 world (an EUR invoice, a contract with a linked milestone, a posted and a proposed revaluation, a posted FX conversion, a posted intercompany transfer, a payment batch and a receipt). The six Day 6 integrity checks (allocation, budgets, take-ons, retention releases, WIP, segregation of duties) are real functions in `validation_day6.py` that behave the same way and are exercised against a hand-built Day 6 world (a standard invoice withholding retention and a release on it, a budget, take-on, variation, forecast and WIP valuation); they stay correct when the bar journeys add Day 6 records to the e2e database, and the Day 3 retention reconciliation (1110) subtracts approved release invoices. The five Day 7 master-data checks run on the seeded data (PASS); the five Day 7 integrity checks (1190 loans, 2240 sub-ledger, payroll run journals, workforce journal traceability, segregation of duties) are real functions in `validation_day7.py` that behave the same way and are exercised against a hand-built Day 7 world (a loan take-on, a paid payroll run with its two journals, an approved and a reimbursed claim with their journals and a reimbursement batch). The three Day 8 checks (statement mapping coverage, bank accounts on the cash at bank line, budget fixture) run on the seed (PASS); the two Day 8 integrity checks (report runs hold no figures, reporting segregation of duties) are real functions in `validation_day8.py`, NOT APPLICABLE on a seed with no report runs, budgets, forecast versions or packs, and exercised against a hand-built Day 8 world and corruption probes in `test_data_quality_day8.py`. The seven Day 9 checks (close controls, approval matrix bands and roles, segregation of duties, compliance occurrences, Day 9 workflow tables and the audit log empty) run on the seed (PASS) and are exercised against corruption probes in `test_data_quality_day9.py`. A healthy `day09.1` seed reports **42 PASS, 0 FAIL, 30 NOT APPLICABLE**.

Verified by `backend/tests/test_seed.py`, `test_seed_day3.py`, `test_seed_day4.py`,
`test_data_quality.py`, `test_data_quality_day3.py`, `test_data_quality_day4.py`, `test_seed_day5.py`
`test_data_quality_day5.py`, `test_seed_day6.py`, `test_data_quality_day6.py`, `test_seed_day7.py`, `test_data_quality_day7.py`, `test_seed_day8.py`, `test_data_quality_day8.py`, `test_seed_day9.py` and `test_data_quality_day9.py` (each check is shown to FAIL on deliberately corrupted data).
