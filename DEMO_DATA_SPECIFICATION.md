# Demo data specification (Day 1 base, Day 2, Day 3, Day 4, Day 5 and Day 6 additions)

All data is **synthetic**: fictional companies, people, registration numbers and e-mail
addresses (reserved domain `marrenby-construction.example`). Nothing is real, imported or
live. `system_settings` records `data.classification = synthetic`, and the data-quality
report fails if that label, the synthetic e-mail domain or the `SYN-` registration-number
prefix is missing.

## What the seed creates (seed version `day06.1`)

Code: `backend/app/demo_data/`. Contracts: `docs/architecture/day-01-plan.md` (Day 1 tables) and `docs/architecture/day-02-plan.md` (Day 2 additions) and `docs/architecture/day-03-plan.md` (Day 3 additions) and `docs/architecture/day-04-plan.md` (Day 4 additions, marked below) and `docs/architecture/day-05-plan.md` (Day 5 additions, marked below) and `docs/architecture/day-06-plan.md` (Day 6 additions, marked below).

| Table | Rows | Source module | Notes |
|---|---:|---|---|
| currencies | 4 | `currencies.py` | GBP, EUR, USD, AED; 2 minor units each |
| companies | 3 | `companies.py` | MCUK (GBP), MIEG (EUR), MPME (AED); fiscal year 1 October to 30 September (`fiscal_year_start_month` 10) |
| departments | 15 | `companies.py` | one reporting tree rooted at EXE |
| cost_centres | 39 | `companies.py` | MCUK 17, MIEG 12, MPME 10; 22 have an owner, 17 have none |
| roles | 13 | `access.py` | 12 PART 12 roles + SYS_ADMIN |
| permissions | 61 | `access.py`, `gl_access.py`, `day3_access.py`, `day4_access.py`, `day5_access.py`, `day6_access.py` | 6 Day 1 (companies.read, org.read, periods.read, currencies.read, users.read, roles.read) + 7 Day 2 + 21 Day 3 + 9 Day 4 + 10 Day 5 + 8 Day 6 (see below) |
| role_permissions | 269 | `access.py`, `gl_access.py`, `day3_access.py`, `day4_access.py`, `day5_access.py`, `day6_access.py` | 62 Day 1 (4 read permissions x 13 roles + users.read/roles.read for 5 roles) + 45 Day 2 + 80 Day 3 + 25 Day 4 + 35 Day 5 + 22 Day 6 grants |
| users | 37 | `people.py` | one role assignment each, `valid_from` 2025-01-01 |
| user_roles | 37 | `people.py` | group scope (`company_id` NULL) only for GROUP_FD, AUDITOR, TREASURY_ANALYST, SYS_ADMIN |
| financial_periods | 108 | `periods.py` | 3 companies x FY2025/26, FY2026/27, FY2027/28 x 12 months (`fiscal_year` = start year; period 01 = October) |
| chart_of_accounts | 42 | `gl_reference.py` | Day 2: the 33 accounts of the group-wide chart of CONVENTIONS section 8, exactly (codes, names, types, normal sides, contra 1510, control accounts 1100 customer and 2100 supplier), all active. Day 4: plus 7 bank GL accounts (see "Day 4 bank accounts"). Day 5: plus 1300 Intercompany receivable and 2300 Intercompany payable (see "Day 5 additions"); the bar accounts are unchanged |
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
| system_settings | 5 | `seed.py` | group.name, group.reporting_currency=GBP, demo.date, seed.version=`day06.1`, data.classification |
| project_budgets, project_budget_lines, project_take_ons, project_costs, project_revenue, project_variations, project_forecasts, project_forecast_lines, work_in_progress, project_retention | 0 | | Day 6: **no project-finance workflow records are seeded** (see "Day 6 additions") |
| user_sessions, audit_logs | 0 | | written by the API at run time, never seeded |

Nothing else is seeded on purpose (no journals, statements, invoices, timesheets, contracts, revaluations): those arrive
with the days that need them. Insert order is fixed: currencies, companies, departments, Day 1
access, Day 2 access, Day 3 access, Day 4 access, Day 5 access, Day 6 access, chart of accounts, projects, users, cost centres,
periods, exchange rates, suppliers, customers, project master data (needs customers and users),
contractors and assignments, bank accounts (with their rules and mappings), settings.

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
| Record counts against plan | 3 companies, 4 currencies, 15 departments, 39 cost centres, 13 roles, 53 permissions, 247 role permissions, 37 users, 37 role assignments, 108 periods, 42 accounts, 12 projects, 180 suppliers, 35 customers, 120 contractors, 120 assignments, 504 exchange rates (8 bar + 496 demo), 15 bank accounts, 15 rules rows, 15 mappings, and 0 of every ledger, Day 3 transaction, Day 4 banking transaction and Day 5 FX/treasury table |
| System settings and synthetic labelling | required settings present, seed version current, synthetic e-mail domain and registration prefix |
| Chart of accounts | the 42 rows (33 bar accounts, the 7 bank GL accounts and 1300, 2300) equal `CHART_OF_ACCOUNTS` exactly: no missing or extra account; code, name, type, normal side, contra flag, control type, description and active flag all as defined |
| Projects | the 12 rows equal `PROJECTS`: name, company, location, type, currency, status active |
| Permission grants | the permission catalogue (codes and modules), every role's `allows_group_scope` and every role's exact set of granted permissions equal the Day 1 to 5 definitions (a moved grant is caught even when the counts still match) |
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
| Scenario completeness | NOT APPLICABLE with the reason "no scenario records are seeded ...". Never reported as PASS (the former "Bank transaction integrity" placeholder is now the real Day 4 checks above) |

The seven sub-ledger checks (Payment allocation to Journal balancing) are real functions that return
NOT APPLICABLE when there is nothing to check, so a fresh seed (no transactions) reports them NOT
APPLICABLE, never PASS. The Day 3 checks live in `validation_day3.py` and are exercised against the bar
journeys written directly into a test database. The four Day 4 integrity checks (statements, bank
journals, matches, opening balances) are real functions in `validation_day4.py` that behave the same
way, and are exercised against a hand-built reconciliation world (statement, adjustments, suspense
clearance, match). The two Day 5 rate checks run on the seeded rates (PASS); the five Day 5 integrity checks (revaluations, contracts, FX transactions, intercompany, settlement bank accounts) are real functions in `validation_day5.py` that behave the same way and are exercised against a hand-built Day 5 world (an EUR invoice, a contract with a linked milestone, a posted and a proposed revaluation, a posted FX conversion, a posted intercompany transfer, a payment batch and a receipt). The six Day 6 integrity checks (allocation, budgets, take-ons, retention releases, WIP, segregation of duties) are real functions in `validation_day6.py` that behave the same way and are exercised against a hand-built Day 6 world (a standard invoice withholding retention and a release on it, a budget, take-on, variation, forecast and WIP valuation); they stay correct when the bar journeys add Day 6 records to the e2e database, and the Day 3 retention reconciliation (1110) subtracts approved release invoices. A healthy `day06.1` seed reports **27 PASS, 0 FAIL, 23 NOT APPLICABLE**.

Verified by `backend/tests/test_seed.py`, `test_seed_day3.py`, `test_seed_day4.py`,
`test_data_quality.py`, `test_data_quality_day3.py`, `test_data_quality_day4.py`, `test_seed_day5.py`
`test_data_quality_day5.py`, `test_seed_day6.py` and `test_data_quality_day6.py` (each check is shown to FAIL on deliberately corrupted data).
