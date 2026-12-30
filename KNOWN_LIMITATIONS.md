# Known limitations

Updated: Day 9 (2026-12-02). Each entry says what is missing, why, and when it is expected.

## Simulated / synthetic
- All company, user and organisation data is synthetic. Registration numbers carry a `SYN-` prefix; email addresses use the reserved `.example` domain. No real person or company is represented.

## Incomplete features
- Built: Finance Home, Administration (read-only), General Ledger (Day 2), Accounts Payable, Procurement, Accounts Receivable and an Approvals page (Day 3), Banking and Reconciliation (Day 4), FX and Treasury (Day 5), Project Finance (Day 6), Payroll and Expenses (Day 7), Reporting and FP&A (Day 8), Audit and Controls with period close (Day 9). Every navigation destination is built.
- No create/edit screens for users, roles, departments or periods on Day 1 (records come from the seed).
- `subsidiaries` table not built; group facts are `system_settings` rows until consolidation work needs a table.
- Exchange rates: exact date only, no inverse or cross-rate derivation; a missing pair/date is refused (`rate_not_found`). EURGBP has only the 8 bar rates (CONVENTIONS §4); other pairs have synthetic demo rates for 30 Sep – 30 Nov 2026; further rates are entered by hand (insert-only, no edit or delete). No live market data. Manual journals stay functional-currency only (`foreign_currency_not_supported`); sub-ledger documents may be in a foreign currency and apply the §6 rounding-residue rule.
- General ledger (Day 2): the chart of accounts is the 33 bar accounts, group-wide and read-only in the app (no account maintenance screens). Projects are the 12 reference projects for the journal project dimension; Day 6 added project master data, budgets, costs, commitments, forecasts and contracts (see Project finance (Day 6)). From Day 3 a counterparty code must exist in supplier, customer or contractor master data of the journal's company. Manual journals may still post to the control accounts 1100/2100 (a sub-ledger-only lock is not built; from Day 9 the close controls CC4 and CC5 reconcile each sub-ledger to its control account and block the close on a difference), which can put the sub-ledger out of step with the control account; the data-quality report detects it.
- Trial balance and ledger are cumulative from the first ledger entry; income and expense are not yet rolled into retained earnings at year end (Day 9). No cached balances or reporting snapshots (Day 8). No pagination on journal, ledger or account lists.
- Drafts cannot be deleted; a rejected journal is final (start a new one). No "copy journal" action.
- AP and AR post through the ledger engine from Day 3, bank adjustments and suspense clearances from Day 4, payroll runs, expense claims and expense reimbursements from Day 7.
- Day 2 database hardening B2-P1-1..5 closed on Day 3 (P0). Remaining raw-SQL gaps: a ledger entry is tied to its line by account, side and functional amount but not by currency, transaction amount or dimensions; the database does not itself check that a journal balances before `posted`; documents and payment batches have no status-transition triggers (the engines own the transitions) (backlog B3-P0-1/2, B3-P1-1).
- Financial periods: the financial year runs 1 October to 30 September (bar CONVENTIONS s.2). FY2025/26 is seeded `closed` (the 30 Sep 2026 year-end close is taken as done, not performed by the app) and Oct-Nov 2026 `open`; Day 9 adds the controlled period close (see Audit, controls and period close (Day 9)).
- `GET /health` on an existing but unmigrated database file returns 500 rather than a structured response (backlog B-P3-7).
- The 768-1023 px tablet layout is a narrowed desktop layout (no overflow, but crowded); text at 200% on 390 px overflows two filter rows (backlog B-P4-2, B-P4-6).
- The group view does not show the group reporting currency (GBP); no API field carries it yet (B-P4-1).

## AP, AR and contractors (Day 3)
- **No transaction demo data.** The seed holds master data only (180 suppliers, 35 customers, 120 contractors,
  120 assignments). PART 4.1's 1,000 POs, 2,500 supplier invoices, 800 customer invoices and 3,000 timesheets are
  not generated: posting them into MCUK October 2026 would break the bar's empty-ledger starting points (Day 2
  trial balance, scenario H). Open decision for the product owner.
- **Matching** is three-way with zero tolerance; partial invoicing of a fully received PO line is refused as a
  variance. No requisitions or multi-level approval.
- **Settlement.** Foreign-currency documents are paid or received in full only; partial settlement is for
  functional-currency documents. No cash on account: a receipt must be allocated in full (unidentified receipts
  are Day 4's suspense flow). From Day 5 payments and receipts choose a bank account (functional or document currency); AR receipts may part-settle a foreign invoice; AP payments still settle in full.
  A fully credited invoice is closed as `credited`; any FX difference between it and its credit note stays in
  2100 until Day 5.
- **FX.** From Day 5 the carrying amount includes posted revaluations (as at the settlement date). Realised FX on
  settlement uses the synthetic rate of the payment/receipt date.
- **Credit notes** exist for suppliers only (no customer credit notes); a supplier credit note cannot be cancelled.
- **Numbers.** A rejected or cancelled supplier invoice number cannot be reused; a rejected self-bill blocks its
  timesheet for good (B3-P3-1). Zero-padded variants of a document number are accepted as distinct (B3-P1-2).
- **Retention release** (scenario C releases 1 and 2): built on Day 6 (see Project finance (Day 6)).
- **Tax.** VAT and CIS are out of scope (bar CONVENTIONS §7); no tax lines are produced.
- **Data-quality report** checks sub-ledger to control-account agreement (1100, 1110, 2100), payment allocation
  and journal traceability; three of its checks are seed-time checks that would FAIL on a database in use (B3-P4-2).
- **UI.** Lists sort within the loaded page (the API has no sort parameter); pickers load at most 200 records;
  one 640 kB JavaScript bundle. Customer search also matches customer ids (B3-P5-1). Further items:
  `docs/stage-reports/day-03-backlog.md`.

## Banking and reconciliation (Day 4)
- **No bank feeds.** Statements arrive only as CSV files imported through a saved column mapping; no bank API,
  no MT940/CAMT.053/BAI2 parsing, no automatic daily import. Bank names and account numbers are synthetic
  (`SYN-****NNNN`, "(demo)").
- **Matching rules** R0-R5 are fixed in code (scenario D order); their parameters (date tolerance, fee keywords,
  fee and suspense accounts) are seeded per bank account and shown read-only — no rule-editing screen. Matching is
  one-to-one automatically; one-to-many and many-to-many only by manual match with a reason.
- **Foreign-currency bank accounts** reconcile in their own currency; from Day 5 fee and suspense adjustments on them
  post at the period-end rate and revaluation lines are ignored; an entry in another currency on a bank GL account is
  raised as `currency_mismatch` and blocks sign-off.
- **Opening balances** are entered through the API only (no screen); one take-on journal per company, not
  reversible. Opening open items are not loaded into the AR/AP sub-ledgers, so scenario H's opening debtors and
  creditors (Harbour, Kestrel, Northgate, Apex) and their October settlements L1/L2/L3/L8/L9 are manual journals on
  1100/2100, not sub-ledger documents.
- **Payroll stand-in.** Scenario D's L5 (net pay PAYROLL-UK-2026-10, scenario G G-J2) is posted by the Day 4 bar
  journeys as a manual journal with G-J2's exact lines, until payroll exists (Day 7). Day 7 adopts it: the run posts
  G-J1 and links L5 as its net-pay journal (never re-posted); see Payroll limitations.
- **Displayed reference.** A receipt's cash-book line shows its receipt number (e.g. RCT-UK-0001); matching also
  uses the invoice numbers on the same journal.
- **Suspense clearing** works (preparer and approver) but the bar's clearance H-J5 is Day 9's; reopening a signed-off
  reconciliation is not supported (sign-off is final; corrections go in the next period).
- **Audit log.** `audit_logs` has no immutability trigger (Day 1 design); the seed removes the audit rows of its own
  setup calls to stay deterministic (backlog B4-P3-3). Audit-log protection is a Day 9 control.
- **CSV hardening.** Unquoted extra columns, non-ASCII digits and control characters are not refused at parse time
  (the balance check still refuses an inconsistent file) — backlog B4-P1-1..3.
- Further non-blocking items: `docs/stage-reports/day-04-backlog.md`.

## FX and treasury (Day 5)
- **Rates are synthetic** (bar, generated demo, or entered by hand); exact-date lookup only; no market feed, no
  triangulation; Treasury screens opened on a date without a rate say so (the contract FX summary shows it as a
  load failure — backlog B5-P4-3).
- **Revaluation** covers monetary items only (bank, 1100, 1110, 1150, 1300, 2100, 2150, 2160, 2300, 2900); one per
  company and period; not reversed. MIEG/MPME revaluations work but are not bar items. A settlement entered after a
  posted revaluation but dated before it is measured at the pre-revaluation carrying amount; the next revaluation
  absorbs any difference. A foreign-currency suspense clearance at the clearing-date rate leaves a functional residual
  on 2900 that the next revaluation absorbs.
- **E-J1 stays Proposed** in the shared e2e database; Day 9 approves and posts it in scenario H's close.
- **No hedge accounting**, no forward contracts, no FX scenarios/simulations (PART 5.2 `fx_scenarios` not built).
  Positions, exposure, realised register, cash position and liquidity forecast are computed live; PART 5.2's
  `fx_positions`, `fx_realised_gains_losses`, `currency_exposures`, `treasury_accounts`, `treasury_movements`,
  `liquidity_forecasts` are not stored tables.
- **Contracts** are a minimal register (value, signing rate, milestones linked to invoices) for exposure only; Day 6
  extended them (billing basis, retention terms, variations, budgets). Contract FX ignores retention held on 1110
  (B5-P4-1).
- **Liquidity forecast**: receipts/payments by due date only, no probability weighting, no payroll or tax flows; AP
  amounts are current, not as at the forecast date.
- **Intercompany**: funding transfers only (same currency, bank to bank); no settlement, recharge or elimination
  (Day 8 consolidation); no funds check on the lender's account. The e2e posts none in the shared database (every
  pair would touch MIEG or MCUK); intercompany posting is asserted at engine and API level.
- **FX transactions / IC approvals** do not re-check that the bank accounts are still active.
- Further non-blocking items: `docs/stage-reports/day-05-backlog.md`.

## Project finance (Day 6)
- **Revenue recognition is illustrative** (cost-to-cost percentage of completion, CONVENTIONS §9); not a full IFRS 15
  implementation. Earned revenue, contract asset/liability and the onerous-contract provision are computed and shown,
  **never posted**; WIP valuations are stored and approved without a journal (Day 9 may add WIP journals).
- **Project take-on.** Pre-go-live job-cost history (cost to date by category, billed to date) enters as an approved
  take-on record dated in a closed period, **not posted to this ledger** (FY2025/26 and earlier are closed). BTH (F)
  uses it. Actual cost = take-on + posted ledger entries with the project on cost_of_sales/expense accounts.
- **Cost categories** come from the GL account (5100 materials, 5200 subcontract, 6000-6110 labour, 6300/6700/6800
  plant and preliminaries, other cost accounts "other"); a labour-only contractor self-bill on 5200 shows as
  subcontract. No cost codes, phases (`project_phases`) or cost allocations (`project_cost_allocations`).
- **Commitments** are read live from approved purchase-order lines (open = ordered − invoiced as at the date); there
  is no separate subcontract-order entity and no commitment copy table; contractor assignments (hourly) are not
  commitments. Foreign POs use the as-at rate; a missing rate excludes the line (flagged).
- **Variations**: a variation's cost change moves the current budget, not the EAC, until the project manager updates
  the forecast; variation cost has no category. One original budget per project (no budget revisions other than
  approved variations).
- **Reporting currency** of every project figure is the company's functional currency.
- **Retention**: held = 1110 ledger entries for the contract's customer and project; actions need exactly one active
  contract per customer+project; releases only for functional-currency contracts; two tranches (practical completion
  share, then making-good-defects remainder). The contract's retention rate is a recorded term and is not applied to
  AR invoices automatically (each invoice carries its own rate, Day 3).
- **Future periods**: C-J4..C-J6 (Dec 2026 – Dec 2027) are demonstrated in test databases with those periods open and
  in a second Playwright backend seeded with demo date 2027-12-31; the shared demo/e2e databases never open them.
- Demo data: project master data is demo; budgets, take-ons, forecasts, variations, WIP and contracts exist only where
  the bar journeys create them. Non-blocking items: `docs/stage-reports/day-06-backlog.md`.

## Security limitations
- Local username/password only; no SSO, MFA, password reset or account lockout. No login rate limiting.
- Sessions are 8-hour server-side sessions with no idle timeout.
- The dev server runs over plain HTTP on localhost; the cookie is not `Secure` in development.
- `/docs`, `/redoc` and `/openapi.json` are served without a session (local development convenience; B-P3-1).
- Password hashing uses scrypt N=2^14, below the OWASP N=2^17 recommendation; acceptable for synthetic demo users only (B-P1-1).
- Day 2 journal permissions are judged per entity on the server, and approver ≠ preparer is enforced by the engine, the API and a database CHECK. From Day 3 the UI gates on the permissions held in the selected entity (`Me.permissions_by_company`; B2-P4-5 closed). `GET /projects` checks company access but not `projects.read` per entity (B2-P3-1).

## Environment and deployment limitations
- Rust/Cargo is not installed on this machine. Tauri desktop packaging (Day 10) needs it; installing system software is the product owner's decision.
- No PWA manifest or service worker yet; mobile on Day 1 is the responsive web layout.
- No backup and restore procedure yet (PART 5.1); nothing claims recoverability.
- Playwright runs against the installed Microsoft Edge (channel `msedge`) rather than a downloaded Chromium build.
- `npm ci` reports 7 moderate audit findings, all in the development toolchain (ESLint's minimatch); production dependencies report 0 (B-P5-3).
- The Playwright e2e files are linted but not type-checked (B-P5-8).

## Payroll limitations
- **Illustrative rules, not statutory payroll.** The rule set `UK-ILLUSTRATIVE-2026` holds exactly scenario G's
  illustrative inputs (flat rates and thresholds, `HALF_UP` per component, CONVENTIONS §7). It is not HMRC PAYE or NIC:
  no tax codes, cumulative tax, student loans, statutory pay, auto-enrolment rules or RTI/HMRC filing. G's
  `scope_warning` is shown verbatim on every payroll screen that shows a figure.
- **Who is paid.** Payroll is built for MCUK only. Of the 250 seeded employees, only the 3 scenario-G employees (pay
  group `UK-MONTHLY-DEMO`) are on the processed October run; the other 147 MCUK employees (`UK-MONTHLY`) are labelled
  "not processed in the demo", because any further October MCUK payroll journal would change scenario H. MIEG (62)
  and MPME (38) employees are master data only (they can claim expenses); their salaries are shown to pay-visible
  roles without a scope warning, as no rule set exists there (B7-P5-5).
- **Inputs.** Overtime hours are the only run input; one-off adjustments, bonuses and back pay are not built. Pay
  elements and allocation shares are not pro-rated for starters, leavers or mid-month changes (B7-P2-5).
- **Not built:** reversal or correction of a posted run; settlement of PAYE/NIC (2210) and pension (2220) liabilities;
  holiday pay accrual (CONVENTIONS §9); employee timesheets (overtime hours are entered on the run); employee
  create/edit and salary-change screens (API only on Day 7); a bank-account picker on the new-run form (typed code,
  B7-P6-1).
- **Net pay.** Where Day 4's stand-in L5 exists (shared demo and e2e databases) the run adopts it as G-J2 and refuses
  to post a second net-pay journal (409 `net_pay_journal_exists`); in a database with no stand-in the run posts G-J2
  itself.
- **Cost allocation is a memo.** Payroll cost by cost centre and project is a management allocation, not posted and
  not in Day 6 project actual cost (G-J1 has no dimensions; CONVENTIONS §9). Project actual cost from people comes
  through the ledger only: contractor self-bills (scenario B) and approved expense-claim lines with a project.

## Expenses, requisitions and timesheet cost flow (Day 7)
- **Expenses.** Claims are in the company's currency only; receipts are a text reference (no image storage); the
  mileage rate and category policy limits are illustrative seed data. HR claiming on behalf of an employee is API
  only. A claim's GL date defaults to its latest line date and nothing in the engine stops an October line posting
  into an open MCUK October (the demos use November; B7-P3-1, B7-P5-1). A reimbursement batch's payment date is not
  checked against its claims' GL dates (B7-P3-3).
- **Volumes.** PART 4.1's 1,500 expense claims and 3,000 timesheets are not seeded on Day 7 (seeding them would move
  scenario H); Day 10 loads them as a separate demo dataset (B7-L-1).
- **Requisitions** convert into a Day 3 draft purchase order, which then follows the Day 3 PO workflow; a requisition
  posts nothing and is not a commitment until its PO is approved (Day 6 rule). Contractor purchase orders are out of
  scope.
- **Timesheet cost flow** is a read-only view over Day 3, 4 and 6 records (it posts nothing); `timesheet_approvals`
  is not a separate table (Day 3's timesheet row holds the decision). Disputed hours are shown as a contingent
  liability, disclosed and not provided.
- Further non-blocking items: `docs/stage-reports/day-07-backlog.md`.

## Reporting and FP&A (Day 8)
- **Per-entity statements only.** Statements are produced per company in its functional currency (MCUK GBP, MIEG EUR,
  MPME AED). **Group consolidation is not built**: no translation at closing/average rates, no intercompany
  elimination, no group statements. This is a named gap against PART 3.2 "group reporting" (the product owner's Q3 default,
  2026-11-28). The statement engine's outputs (company, currency, account-level amounts, period) are kept clean so a
  consolidation layer can be added later without reworking them.
- **No copy of balances.** Every statement, KPI, variance, outturn, pack and export figure is computed from
  `ledger_entries` when asked. `financial_kpis` and `reporting_snapshots` (PART 5.2) are not built; there is no KPI
  history. `report_runs` stores parameters and a ledger fingerprint only, so an issued pack is re-computed when
  opened and warns if the ledger has changed since issue.
- **Exports** are CSV, a ZIP of CSVs and the browser's print / save as PDF (print stylesheet). No server-side PDF or
  XLSX (no new dependency; the product owner's Q4 default). No scheduled distribution.
- **Statement scope.** Management information, unaudited; VAT, CIS and corporation tax out of scope (the tax line is
  always 0, CONVENTIONS section 7). Cash-flow simplifications: disposals not modelled (1500/1510 movements are
  purchases and depreciation); realised FX on conversions stays in operating cash flow; intercompany and suspense are
  operating; only cash revaluation is separated as the effect of exchange rates; a range crossing a financial year is
  refused. Retained earnings brought forward = 3100 + all P&L-account entries before the year start (Day 9's year-end
  transfer does not exist yet).
- **Budgets and forecasts.** Budgets by account and month only (no cost-centre or project budgets here; Day 6 holds
  project budgets); one financial year per budget and forecast; no rolling forecasts beyond one year. A forecast needs
  an approved base budget. Budget CSV import replaces all draft lines. A rejected budget or forecast is final through
  the API (create a new one or copy a version). The MCUK FY2026/27 budget is a **synthetic demonstration budget**
  (fixture, loaded by the journeys, not seeded).
- **Scenarios** are what-ifs on a forecast version (four percentage drivers), never posted, labelled "What-if
  scenario - not a forecast of record"; "Create forecast version from scenario" makes a draft.
- **Drill-down** reaches accounts, ledger entries, the journal and the source document for statement, budget-versus-
  actual and KPI figures. The pack's forecast-outturn section and compact project rows do not drill (project rows link
  to the project page; forecast months are stored inputs) (B8-P6-3).
- **Shared demo/e2e state.** In the shared e2e database Day 8 posts SC-J1 and H-J1..H-J4 (H's remaining pre-close
  journals); E-J1 stays Proposed, H-J5 is not created and October stays open. Day 9 posts them and closes. H's
  statements as at 31 October are proved in an isolated database built through the app (`scripts/build_h_world_db.py`),
  which is also the source for Video 8. The seed-only demo database shows empty statements ("No posted journals in
  this period").
- Day 4's suspense clearance stamps `bank_ref` (BT-1004) on both H-J5 lines; scenario H's YAML lists no dimension
  there. Statements are unaffected (B8-L-1).
- Further non-blocking items: `docs/stage-reports/day-08-backlog.md`.

## Audit, controls and period close (Day 9)
- **Not built (D13).** Year-end close and the P&L → retained-earnings transfer (FY2025/26 stays seeded `closed`;
  Day 8 derives retained earnings b/f by date); period-close task lists; a generic approval-request table (each
  document keeps its own approval state); a document register; **role editing** (roles and grants come from the seed;
  the Access screen shows the role × permission matrix, effective access, the SoD conflict report and an access review,
  read-only); multi-approver chains; a tamper-evident hash chain on `audit_logs` (insert-only triggers only); group
  consolidation (Day 8 gap); **restore through the API** (live restore is `scripts/restore_db.py` only).
- **Close scope.** The close evaluates the nine bar controls CC1-CC9 live from the ledger and sub-ledgers. It does not
  block on documents still pending with an October date; after the close they cannot post (`period_not_open`) and must
  be re-dated (B9-P2-5). Periods close in order and future periods cannot close. Reopen is by FD or Group FD with a
  reason, never by the person who last closed the period. The closed-period ledger trigger waives `opening_balance`
  journals (the take-on path), so that waiver is broad at database level. WIP valuations may still be recorded for a
  closed October because they post no journal. Day 6's take-on rule (no take-on dated on or after go-live) is enforced
  in the engine only; a raw-SQL insert is not refused (B9-P0-3).
- **Approval matrix.** One band set per company and document type, inclusive bands, the upper band open-ended; an amount
  no band covers fails closed (`approval_matrix_missing`). Expense-claim finance approval has no upper band (FD and Group
  FD do not hold that permission), so a claim above the threshold cannot be approved (B9-P4-3). AP credit notes,
  reimbursements, FX conversions and intercompany are not matrix document types; the Day 3 approvals queue and
  `allowed_actions` do not consult the matrix (the approve call does) (B9-P4-4). Bands, SoD rules, the control register
  and compliance obligations are seed configuration with no edit screens.
- **Segregation of duties.** SoD rules carry a mitigation reference; "mitigated" means the named system check exists
  (e.g. approver ≠ preparer), not a compensating manual review. The journal-prepare + period-close pairing held by the
  Finance Controller is reported as mitigated by the close controls (B9-P4-2).
- **Audit log.** Day 9 actions write `audit_logs` through `record_audit_event()`; earlier modules keep their own audit
  helpers, so coverage of Days 1-8 actions is what those days built. Entity-less rows (sign-ins, backups, all-company exports)
  are shown only to an auditor or system administrator who also holds `audit.read`; in the seed that is the AUDITOR
  alone (SYS_ADMIN has no `audit.read`). The data-quality checks "audit log empty after the seed" and "Day 9
  workflow tables empty" fail on any database in use (they are seed-time checks; B9-P6-1).
- **Findings.** Only the finding's owner adds actions and responds; the owner or an action owner adds evidence; the
  auditor closes (never the owner). A finding whose owner is deactivated cannot be responded to (no reassignment
  screen). A close attempt can be linked when the finding is raised, not when it is closed (B9-P7-2).
- **Evidence.** Uploads are base64 JSON (no multipart dependency), at most 2 MB, PDF/PNG/JPEG/CSV/TXT checked by
  extension and leading bytes, stored once by content hash under `data/evidence/` (git-ignored). Filenames are display
  only; Windows reserved names are not rejected (B9-P3-1). No virus scanning, no retention policy, no deletion.
- **Compliance calendar.** Obligations and deadlines are **illustrative, not legal or tax advice**; the calendar does
  not compute statutory deadlines, file returns or connect to HMRC, Revenue or the FTA. A completed item is final.
- **Backups.** SQLite online backup to `data/backups/` (`NSIMBE_BACKUP_DIR`), verified by restoring into a temporary
  database and comparing integrity, migration head, row counts, the ledger fingerprint, SHA-256 and size; a backup is
  "recoverable" only after that verification passes, and a failed verification is final (take a new backup). No
  scheduling, retention, encryption or off-site copy. Backup history and table row counts are system-wide, so a Finance
  Controller of one company can see them (B9-P7-3).
- **Shared demo/e2e state.** In the shared e2e database Day 9's close journey (spec 29) imports the EUR statement,
  approves and posts E-J1, creates and posts H-J5 and closes MCUK October; every later spec sees October closed
  (`d9-after-*` projects). The engine and API bar proof runs in an isolated close world
  (`scripts/build_close_world_db.py`), also the source for Video 9. The seed-only demo database has October open.
- Further non-blocking items: `docs/stage-reports/day-09-backlog.md`.

## External integration limitations
- None built. No external network calls are made by the application.
