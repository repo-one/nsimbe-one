# Day 7 plan and contract (stage lead)

Status: **BINDING — Phase B (GO received 2026-11-24: Day 6 passed at 17f8245).** Phase B checks done; see "Phase B
adjustments". Originally drafted in Phase A. Written 2026-11-22 while Day 6 finishes its gate. The product owner answered Q1-Q4
and the carried volumes question on 2026-11-22 ("Yes, use those", relayed by the coordinator); see "Decisions from the product owner". At GO the lead re-reads
`docs/stage-reports/day-06.md` and its backlog, adjusts this plan to what Day 6 actually delivered (marked "Phase B
check" below), and only then is it binding for every Day 7 builder and critic. Only the stage lead edits this file.

Spec sources: `MASTER_BUILD_PROMPT.md` PART 0A (0A.4 GAUNTLET LIMITS), 4.1, 4.3 (B, G), 5.2 (Payroll and expenses),
5.3, 6 (Payroll), 7, 8 (8.1, 8.5), 9 Day 7, 10.10 (Video 7), 12, 13, 14.2 (Contractor payment), 14.3, 16;
`APPLICATION_BUILDING_STANDARD.md`; `docs/architecture/day-01-plan.md` … `day-06-plan.md` (still binding where Day 7
does not change them).

## The bar (frozen, v2) — never edit `docs/financial-rules/bar/`

Day 7 bar items (0A.3): **G (payroll)** and **B (approved hours to ledger)**. Files: `scenario-G.{md,yaml}`,
`scenario-B.{md,yaml}`, `scenario-H.yaml` (inputs only: opening 1190, close sequence), `CONVENTIONS.md` §3 (minor
units; `HALF_UP` per component per employee, rounded once; **a rounded component feeds later components at its
rounded value**), §6 (journal lines; counterparty on control accounts), §7 (payroll rules are illustrative, not
statutory), §8 (chart: 1190, 2210, 2220, 2230, 6000, 6010, 6020, 6100, 6110), §9 (LCT site staff pay presented in
overheads; no holiday-pay accrual).

Tests load the YAML from the bar folder at run time and assert against it. They never copy bar figures, identifiers,
dates, rates or thresholds into test code. A figure that differs from the bar is always blocking and can never be
downgraded. A suspected bar error stops the piece and goes to the product owner (gauntlet limit 7, 0A.3 step 6).

### Exactly what Day 7 asserts (the gate)

Read from the YAML (key paths as in the files). Every row is asserted at **engine, API and browser** level unless
the row says otherwise.

| Scenario | Asserted on Day 7 (from the YAML) | Not asserted on Day 7 (owner) |
|---|---|---|
| G inputs | Run `inputs.run.id` for `inputs.run.entity`; pay period `pay_period_start`–`pay_period_end`; `pay_date`; `gl_date`; net pay from account `net_pay_paid_from`. Employees `inputs.employees[*]`: id, role, cost centre (= department name), annual salary, overtime hours, allowance name and amount, post-tax deduction name and amount. Rule set = `inputs.illustrative_rules` (1950-hour divisor, 1.5 overtime multiplier, the five `rate_pct` values, the three `threshold_minor` values, HALF_UP per component, chaining rule) — the seeded rule set equals the YAML (asserted). | — |
| G per employee | Every key of `expected.per_employee.<EMP>` for the 3 employees (12 keys × 3 = 36 values): salary, overtime, allowances, gross, employee pension, income tax, employee NIC, other deductions, net pay, employer NIC, employer pension, employer cost. Includes the exact-half case (EMP-UK-0103 pension £125.875 → £125.88) and the chaining case (EMP-UK-0103 tax uses the rounded pension → £268.82). | — |
| G totals and figures | Every key of `expected.totals` (12) and `expected.figures` (11): gross, overtime, allowances, total employee deductions, net pay, employer NIC, employer pension, total employer cost, PAYE/NIC payable at 31 Oct (2210 balance), pension payable at 31 Oct (2220 balance), net wages payable after payment (2230 balance = 0). | H's TB and statements (Day 8), CC7 in the close (Day 9). |
| G-J1 | Every line of `expected.journals[G-J1]`: account, side, currency, transaction amount, rate, functional amount, **dimensions empty** (no project, no counterparty), line order; totals Dr = Cr; GL date; status Posted; **posted by the payroll run** (source `payroll`), approver ≠ preparer. | — |
| G-J2 | **Shared e2e DB (and any DB holding Day 4's stand-in): the existing L5 is adopted, never re-posted** — L5's lines equal `expected.journals[G-J2]` line by line (incl. `bank_ref` BT-1007 on the 1010 line, from Day 4's match), it is linked to the run as its net-pay journal, and exactly one posted journal in MCUK carries the run's net pay (count asserted before and after). **Isolated DB with no stand-in:** the run posts G-J2 itself (source `payroll`) and its lines equal the YAML (the `bank_ref` dimension then comes only from a bank match: asserted absent before matching). | Bank matching of G-J2 (Day 4, done). |
| G scope warning | `inputs.scope_warning` shown verbatim on every payroll screen that shows a figure (run, payslip, employee pay, journal preview) and returned by the API on run/payslip responses. | — |
| B hours and figures | `inputs.hours_submitted`, `hours_approved`, `hours_disputed`, `dispute_reason`; every key of `expected.figures` (10): submitted value (not posted), **approved hours payable**, disputed value (not posted), **LCT subcontractor cost from this timesheet**, amount paid, contractor balance after payment, timesheet status. | — |
| B ledger and project cost | B-J1 and B-J2 every line (as Day 3/4 asserted) **re-read and linked** from the timesheet's cost-flow view: timesheet → self-bill `inputs.payable_document.id` → B-J1 → Day 6 project actual-cost line (project LCT, category subcontract, journal number and line) → payment `inputs.payment.id` → B-J2 (bank_ref BT-1008). Reconciliation: approved hours × rate = self-bill total = B-J1 5200 line = LCT actual from this timesheet = amount paid. **Never re-posted:** the number of journals referencing the timesheet/self-bill is unchanged by any Day 7 action (asserted). | B-J1/B-J2 posting (Day 3, done). |
| B disputed hours | No journal line, ledger entry, accrual, payable or payment exists for the 20 disputed hours (asserted: Σ ledger 5200/2100 for the contractor = approved value only; no 2150 accrual). The disputed value is shown as a **contingent liability, disclosed and not provided** (IAS 37.86 wording from `scenario-B.md`), with `dispute_reason`. | — |

Journal `description` strings in the YAML are labels, not figures; not asserted. H's opening 1190 (£1,650.00) is used
as the take-on balance of the season-ticket loan (input, not a Day 7 bar item); the loan balance after G-J1 is
checked against the ledger, not asserted as a bar figure (H is Day 8/9).

### How G comes into being in the shared e2e database (lead decision D1)

Day 4 posted **L5** as a manual stand-in for G-J2 (Dr 2230 / Cr 1010 £8,662.87, GL 2026-10-28, reference
`PAYROLL-UK-2026-10`, james.holloway prepared, richard.ashworth approved; matched to BT-1007). Day 7:
1. `lauren.nicholls` (HR/Payroll Officer, MCUK) creates run `PAYROLL-UK-2026-10`, enters October overtime hours,
   calculates, reviews payslips, submits.
2. `richard.ashworth` (FC) approves; approval posts **G-J1** (source `payroll`) dated `gl_date`.
3. Net pay: the engine finds L5 (posted, same company, reference = run number, GL date = pay date, exactly Dr 2230 /
   Cr 1010 net pay, no other lines, not linked) and **refuses to post a second net-pay journal** (409
   `net_pay_journal_exists`). `richard.ashworth` adopts L5 as the run's net-pay journal (a link + audit row; no posting).
   Run status → `paid`.
4. In isolated test databases with no stand-in, step 3 instead posts G-J2 through the run (source `payroll`, bank
   account `BA-UK-GBP-01` → 1010), so the full payroll lifecycle is proven without the stand-in.
The adoption rules are strict: any difference from the run's net pay (amount, accounts, date, reference, extra line,
dimension, status) → 409 `net_pay_journal_mismatch` with the differing field. A journal can be adopted by one run only
(UNIQUE).

### Payroll population (lead decision D2 — Q2 decided by the product owner 2026-11-22: as below)

PART 4.1 asks for 250 employees. The bar's October MCUK payroll is exactly three employees, and any further October
MCUK payroll journal would break scenario H's closing TB (the reason transaction volumes have not been seeded since
Day 3). Default: seed **250 employee records** (the 3 scenario-G employees exact, 247 generated across MCUK/MIEG/MPME
departments and cost centres, deterministic). Employees belong to a **pay group**; payroll runs are per company, pay
group and month. The three G employees form MCUK pay group `UK-MONTHLY-DEMO`; other MCUK employees are in
`UK-MONTHLY` which **is not processed in the demo ledger** (stated on screen and in `KNOWN_LIMITATIONS.md`). Payroll is
built for **MCUK only** (the illustrative rule set is UK-flavoured); MIEG/MPME employees are master data and can claim
expenses (stated).

### Cost allocation (lead decision D3 — Q4 decided by the product owner 2026-11-22: memo, not posted)

G-J1 is aggregated by account with **no dimensions** (bar), and `CONVENTIONS.md` §9 presents LCT site staff pay in
overheads. So payroll cost allocation to cost centres and Day 6 projects is a **management allocation, not posted**:
each employee has allocation shares (cost centre, optional project, % to 2 dp, Σ = 100.00); the run's allocation =
`HALF_UP(employer cost × share)` per line, residue to the largest share so every employee ties to the minor unit.
Labelled "Memo allocation — not posted to the ledger; not in project actual cost". It never changes a Day 6 figure.
Costs that **do** flow into Day 6 project actuals through the ledger: contractor self-bills (5200, project of the
assignment — B) and approved expense claim lines (expense accounts, project dimension). Non-bar demo input: EMP-UK-0012
100.00 % to Operations / LCT; EMP-UK-0047 100.00 % Commercial; EMP-UK-0103 100.00 % Finance (fixture, not bar).

### Where the non-bar demonstrations post (lead decision D4)

Nothing Day 7 adds may touch MCUK **October** balances other than G-J1 (H), MCUK 1010 (spec 16's guard), MIEG
(empty entity in specs 15/17), or project **BTH** (F). So in the shared e2e DB: expense claims are MCUK, **November
2026** (open), project **MRD** (non-bar), reimbursed from `BA-UK-GBP-02` (payroll bank, GL 1011); the requisition →
PO demo is MCUK, November, project MRD. E-J1 stays **Proposed** (Day 9). No future period is opened. Day 6's C-J3 and
L5 are untouched except for L5's link to the run.

## Day 7 acceptance criteria

- AC1 **Employees**: per company, `EMP-{CC}-{NNNN}` unique; name, job title, department and cost centre (same
  company), employment type (`permanent`/`fixed_term`), start/leave dates, pay group, annual salary (minor) with
  effective date history, standard allowances, post-tax deductions (e.g. season-ticket loan repayment), line manager
  (employee), linked user (optional, for self-service), allocation shares (D3). Status `active`/`leaver`. Created and
  edited by HR/Payroll (`workforce.employees.manage`); salary changes audited. Contractors stay Day 3's records:
  the Workforce view lists employees and contractors side by side (contractor rows link to Day 3 pages).
- AC2 **Payroll rules**: a stored rule set per company (`UK-ILLUSTRATIVE-2026`), labelled illustrative/not HMRC,
  carrying exactly the G rule inputs; read-only in the UI; engines read the stored rule set, never constants.
- AC3 **Payroll engine** (PART 6: `calculate_gross_pay`, `calculate_overtime`, `calculate_deductions`,
  `calculate_employer_costs`, `prepare_payroll_journal`): `Decimal` only; each component per employee rounded once
  `HALF_UP`; chaining per CONVENTIONS §3; thresholds floor at 0 (`max(0, …)`); net pay ≥ 0 or the run refuses with the
  employee named; a pure function of (employee inputs, rule set) with documented inputs/outputs/assumptions.
- AC4 **Payroll run workflow**: create (company, pay group, period, pay date, GL date in an open period, pay-from
  bank account) → inputs (overtime hours per employee, centi-hours, ≥ 0; one-off adjustments not built — stated) →
  calculate (stores per-employee payslip lines and totals; recalculation allowed until submitted) → submit → approve
  (≠ preparer; `payroll.approve`) which posts the payroll journal (G-J1 shape: aggregated by account, no dimensions;
  source `payroll`) → net pay posted (G-J2 shape) **or** an existing stand-in adopted (D1) → status `paid`. Reject
  returns to draft with a reason. One live run per company + pay group + period. Posted runs immutable; correction
  only by reversal of the run's journals (reversal not built on Day 7 — stated).
- AC5 **Liabilities and loans**: PAYE/NIC (2210), pension (2220) and net wages (2230) shown per run and as balances at
  an as-at date, reconciled to the ledger; their November settlement is not built (stated). Employee loans register:
  loan b/f (EMP-UK-0047 season-ticket loan = H opening 1190), repayments from payroll, balance; Σ loans = 1190 ledger.
- AC6 **Cost allocation** (D3): memo allocation per run by cost centre and by project, totals = run employer cost
  exactly; never posted; project rows link to the Day 6 project page.
- AC7 **Contractor timesheets to ledger (B)**: Day 3 timesheets gain a **cost-flow view** (hours → self-bill → journal
  → project actual → payment, every step linked, reconciliation figures, disputed hours as a contingent liability not
  provided). Read-only over Day 3/6 data; posts nothing; extends `engines/contractors`, not a parallel table.
- AC8 **Expenses**: claims `EXP-{CC}-{YYYY}-{NNNN}` by an employee (self-service via linked user, or HR on behalf) with
  lines: date, category (category → GL account), description, amount (company currency only on Day 7 — stated),
  project (optional, company's projects), cost centre (default employee's), receipt reference (text; no image
  storage — stated), mileage lines (miles × illustrative rate, labelled). Illustrative policy limits per category;
  over-limit lines need a justification. Workflow: draft → submitted → manager approved (the employee's line manager's
  user; ≠ claimant) → finance approved (`expenses.finance.approve`; ≠ claimant, ≠ manager approver) which **posts**:
  Dr expense account per line (project, cost centre on the line) / Cr 2240 Employee expenses payable (counterparty
  `employee`). Reject at either stage with a reason. Reimbursement batch: approved unpaid claims of a company → prepare
  (`expenses.reimburse.prepare`) → approve (≠ preparer) → post Dr 2240 (employee) / Cr bank GL of the chosen bank
  account. Claim lines with a project appear in Day 6 project actuals through the ledger (category from the account,
  Day 6 rule).
- AC9 **Procurement (requisitions — Q3 decided by the product owner 2026-11-22; contractor POs are out of scope)**: purchase requisitions `REQ-{CC}-{YYYY}-{NNNN}` raised by any
  employee user (`procurement.requisitions.create`) with lines (description, account, project, quantity, unit, unit
  price, suggested supplier); approved by a budget holder (≠ requester; `procurement.requisitions.approve`); converted
  by a procurement user into a **Day 3 draft PO** (`purchase_orders.requisition_id`), which then follows the Day 3 PO
  workflow unchanged. A requisition posts nothing and is not a commitment until its PO is approved (Day 6 rule).
- AC10 **Approvals**: `/approvals` adds payroll runs, expense claims (manager and finance stages), reimbursement
  batches, requisitions awaiting the caller; never the caller's own.
- AC11 **Traceability (Day 7 acceptance: workforce activity flows into the financial records)**: from a payroll run
  to G-J1/G-J2 and back (journal detail shows its source run); from an expense claim to its journal and project actual
  lines; from a timesheet to B-J1/B-J2 and the project actual; 2210/2220/2230/2240/1190 balances reconcile to their
  workforce sub-ledgers (difference shown, 0 for the bar data).
- AC12 **Security**: permissions per company; SoD in engine, API (403 `segregation_of_duties`) and database CHECKs
  (run approver ≠ preparer; claim manager approver ≠ claimant; finance approver ≠ claimant and ≠ manager approver;
  batch approver ≠ preparer; requisition approver ≠ requester); employees with role EMPLOYEE see **only their own**
  claims and payslips; salaries and payslips visible only to HR/Payroll, FC, FD, GROUP_FD, AUDITOR (and the employee
  for their own); audit rows for every create/submit/approve/reject/post/adopt/salary change.
- AC13 **UI**: **Payroll** (`/payroll`: runs, run detail with payslips and journal, employees, rules, allocation,
  liabilities and loans) and **Expenses** (`/expenses`: my claims, claim form, approvals, reimbursement batches) go
  live in "People and spend"; requisitions under Procurement; the timesheet cost-flow view under the Day 3 timesheet
  page. Loading, empty, error (retry) and permission-restricted states; 1920/1440/768/390 px; keyboard operable; axe no
  serious/critical; expense claim and approval usable on a 390 px phone.
- AC14 **Honesty (PART 8)**: G `scope_warning` verbatim (AC above); memo allocation labelled not posted; mileage and
  policy limits labelled illustrative; pay group not processed labelled; not-built items stated (statutory payroll,
  RTI/HMRC filing, liability payments, holiday pay, payroll reversal, multi-currency expenses, receipt images,
  employee timesheets).
- AC15 **Tests**: Pytest, Vitest, Playwright (4 viewports, axe) pass with actual output recorded; Day 1-6 suites still
  pass; Day 6's F and C figures unchanged (their tests in the full run are the proof).

## Phase B adjustments (2026-11-24, after reading `day-06.md` and `day-06-backlog.md`)

- **Head and counts at GO (17f8245):** Alembic head `0006_day6_project_finance`; 69 tables, 899 columns, 182
  triggers; seed `day06.1` (61 permissions, 269 grants); data quality 27 PASS / 0 FAIL / 23 N/A; Pytest 3194, Vitest
  36 files / 705, Playwright 1067 passed / 45 skipped. Day 7 pins move from these numbers.
- **Specs:** Day 6's last spec is 22 (22 runs on the second backend pair 8101/5175 with demo date 2027-12-31). Day 7
  specs are 23 and 24 on the main pair; spec 23's state-changing steps run once at desktop-1920 (Day 6 convention:
  each bar journey skips at the other viewports).
- **2240 control:** `chart_of_accounts.control_type` allows only `customer`/`supplier` (CHECK). Day 7 does **not**
  rebuild the chart table: 2240 has `control_type` NULL, and a P1 trigger requires every 2240 journal line to carry
  `counterparty_type = 'employee'` (and refuses `employee` on any other account except 1190). Stated in the data
  dictionary.
- **Day 6 project actuals:** cost categories come from `engines/projects/categories.py` (labour 6000-6110; other
  expense accounts → `other`). Expense claim lines with a project reach project actuals through the ledger with no
  Day 6 change; the B cost-flow view calls Day 6 `calculate_project_actuals` read-only.
- **Day 6 backlog touching Day 7:** B6-P6-5 (shared `RowList` not 390-safe) — Day 7 lists use the Day 6 card-list
  pattern, not the shared component; B6-P6-1 (as-at from browser date) — Day 7 screens take `?as_at=` like Day 6;
  nothing else in the backlog is in Day 7 scope.
- **Shared e2e DB (unchanged from Day 6):** C-J3 is Day 6's only journal there; F has no journal. Day 7 adds G-J1 and
  the MCUK November/MRD demos only.
- **Volumes (product owner, Q2/carried):** see "Decisions from the product owner".

## Fixed decisions

- Same stack, interpreter and conventions as Days 1-6. Python `backend\.venv\Scripts\python.exe` (absolute path).
  Builders never point Alembic or the seed at `data/db/nsimbe.sqlite3`: temp databases only.
- One Alembic revision `0007_day7_workforce_finance`, `down_revision = "0006_day6_project_finance"` (checked: Day 6
  head is `0006_day6_project_finance`; 182 triggers at head, 69 tables), written whole by P1. `ADD COLUMN` where possible; `journal_headers` (sources), `journal_lines`
  and `ledger_entries` (counterparty type `employee`) are rebuilt the Day 3-5 way, every existing trigger recreated
  and counted. Upgrade from a populated Day 6 DB keeps every row and trigger; downgrade works with no Day 7 rows and
  refuses clearly otherwise.
- New journal sources: `payroll` (run journal and net-pay journal), `expense_claim`, `expense_reimbursement`.
  Counterparty type `employee` (2240 is the employee control account; 2240 lines must carry it). Journals from these
  sources are not reversible manually (Day 4 rule). Series: payroll `PY`, expenses `EX`, added to `SERIES_BY_SOURCE` in
  `engines/ledger/subledger.py` (checked: journal series live there; `numbering.py` holds document series only).
- New accounts (chart +4; Day 6 added no account — P1/P4 pin the actual count): `2240` Employee expenses payable (liability, Cr, control
  `employee`), `6200` Travel and subsistence, `6210` Mileage, `6220` Tools, PPE and site sundries (expense, Dr). Day 6
  category mapping puts 6200-6220 in `other` (unchanged rule).
- Money: integer minor units; hours in centi-hours (Day 3); percentages as 2-dp strings; `Decimal` only, no float
  anywhere (frontend: strings/BigInt).
- Payroll rule set and the illustrative mileage rate and policy limits are seed data, labelled illustrative.
- **Demo actors (MCUK).** Payroll: `lauren.nicholls` (HR/Payroll) prepares; `richard.ashworth` (FC) approves and adopts
  L5. Expenses: `callum.reid` (Employee, linked to a generated MCUK employee whose line manager is linked to
  `michael.brennan`) claims; `michael.brennan` (PM) manager-approves; `james.holloway` (FM) finance-approves;
  `sophie.hartley` (AP) prepares the reimbursement batch; `richard.ashworth` approves it. Requisition: `rachel.stanton`
  (PM) raises, `james.holloway` approves, `hannah.doyle` converts to a draft PO. Timesheet cost flow: read by
  `hannah.doyle`. Auditor `samuel.fenwick` reads everything, changes nothing. (checked 2026-11-24 in `demo_data/people.py`:
  roles as stated.)

### Permissions added on Day 7 (judged per company)
| code | granted to |
|---|---|
| `workforce.employees.read` | GROUP_FD, FD, FC, FM, HR_PAYROLL, AUDITOR (PM and PA: name/role/cost centre only, no pay) |
| `workforce.employees.manage` | HR_PAYROLL |
| `payroll.read` (runs, payslips, liabilities, allocation) | GROUP_FD, FD, FC, HR_PAYROLL, AUDITOR |
| `payroll.prepare` | HR_PAYROLL |
| `payroll.approve` (approve run, post, adopt net pay) | GROUP_FD, FD, FC |
| `expenses.claim` (own claims) | every role with a linked employee, incl. EMPLOYEE |
| `expenses.read` (all claims of the company) | GROUP_FD, FD, FC, FM, AP_OFFICER, HR_PAYROLL, AUDITOR |
| `expenses.manager.approve` | judged by line-manager link, plus PROJECT_MANAGER, FM |
| `expenses.finance.approve` | FC, FM |
| `expenses.reimburse.prepare` | AP_OFFICER |
| `expenses.reimburse.approve` | FC, FM |
| `procurement.requisitions.create` | every role except AUDITOR, SYS_ADMIN |
| `procurement.requisitions.approve` | FM, FC, PROJECT_MANAGER |
SYS_ADMIN gets none. AUDITOR read-only everywhere.

## Tables (migration 0007, P1)

Builders may add columns, indexes or triggers with a reason; may not drop these. All `*_minor` integers.
- `employees(id, company_id, employee_number UNIQUE, first_name, last_name, job_title, department_id, cost_centre_id,
  employment_type, pay_group, start_date, leave_date NULL, status, line_manager_employee_id NULL, user_id NULL UNIQUE,
  …)`; `employee_salaries(id, employee_id, annual_salary_minor > 0, effective_from, UNIQUE(employee_id,
  effective_from))`; `employee_pay_elements(id, employee_id, kind IN ('allowance','post_tax_deduction'), name,
  monthly_minor > 0, account_id (allowance → 6020; deduction → 1190 or 2xxx), employee_loan_id NULL, effective_from,
  effective_to NULL)`; `employee_loans(id, employee_id, description, balance_bf_minor ≥ 0, bf_date, …)`;
  `employee_cost_allocations(id, employee_id, cost_centre_id, project_id NULL, share text 2 dp, effective_from;
  Σ shares = 100.00 per employee and date — trigger or engine + test)`.
- `payroll_rule_sets(id, company_id, code UNIQUE, label, is_illustrative = 1, effective_from, hours_divisor,
  overtime_multiplier text, employee_pension_pct, employer_pension_pct, income_tax_pct, income_tax_threshold_minor,
  employee_nic_pct, employee_nic_threshold_minor, employer_nic_pct, employer_nic_threshold_minor, scope_warning)`;
  immutable once used by a run.
- `payroll_runs(id, company_id, run_number UNIQUE, pay_group, period_id, pay_period_start/end, pay_date, gl_date,
  bank_account_id, rule_set_id, status IN ('draft','calculated','pending_approval','approved','paid','rejected'),
  totals columns, journal_id NULL UNIQUE, net_pay_journal_id NULL UNIQUE, net_pay_mode IN ('posted','adopted') NULL,
  prepared/submitted/approved/rejected/adopted by-at, CHECK approver ≠ preparer, partial UNIQUE(company_id, pay_group,
  period_id) WHERE status <> 'rejected')`; `payroll_employees(run_id, employee_id, overtime_hours_centi ≥ 0, UNIQUE)`
  (run membership and inputs); `payroll_components(id, run_id, employee_id, component, amount_minor ≥ 0, UNIQUE(run,
  employee, component))` (the payslip lines); `payroll_deductions` folded into `payroll_components` (stated);
  `payroll_cost_allocations(id, run_id, employee_id, cost_centre_id, project_id NULL, share, amount_minor)`.
- `expense_categories(id, company_id, code, name, account_id, policy_limit_minor NULL, per IN ('item','day','mile'),
  mileage_rate_minor NULL, is_illustrative)`; `expense_reports(id, company_id, claim_number UNIQUE, employee_id,
  purpose, status IN ('draft','submitted','manager_approved','approved','rejected','paid'), total_minor,
  submitted/manager_approved/approved/rejected by-at, journal_id NULL UNIQUE, reimbursement_batch_id NULL, CHECKs:
  manager approver ≠ claimant user, finance approver ≠ claimant user and ≠ manager approver)`; `expense_lines(id,
  report_id, line_number, expense_date, category_id, description, amount_minor > 0, miles_centi NULL, project_id NULL,
  cost_centre_id, receipt_reference NULL, over_policy bool, justification NULL — required when over_policy)`;
  `expense_approvals(id, report_id, stage IN ('manager','finance'), decision, by, at, reason)`;
  `expense_reimbursement_batches(id, company_id, batch_number UNIQUE, bank_account_id, payment_date, status, total,
  prepared/approved by-at, journal_id NULL UNIQUE, CHECK approver ≠ preparer)`.
- `purchase_requisitions(id, company_id, requisition_number UNIQUE, requested_by_user_id, needed_by, status IN
  ('draft','pending_approval','approved','rejected','converted','cancelled'), approved/rejected by-at, CHECK approver
  ≠ requester)`; `purchase_requisition_lines(…, account_id, project_id NULL, quantity_centi, unit, unit_price_minor,
  amount_minor, suggested_supplier_id NULL)`; `purchase_orders` + `requisition_id NULL` FK (`ADD COLUMN`).
- `timesheet_approvals` (PART 5.2) is **not** built: Day 3's timesheet row already holds the decision and approver;
  the cost-flow view reads it (stated). Employee timesheets are not built (stated; overtime hours are payroll inputs).
Triggers: approved/posted/paid rows immutable; payslip components frozen after submission; SoD CHECKs; no deletes of
approved rows; run GL date in an open period at approval (engine) — Day 2 period rule applies to the journal anyway.

## Engines (PART 6; UI-agnostic; DB session in, no HTTP; caller owns the transaction)
- `engines/payroll/` — `rules.py` (load rule set), `calculator.py` (`calculate_gross_pay`, `calculate_overtime`,
  `calculate_deductions`, `calculate_employer_costs`, per-employee payslip), `journal.py`
  (`prepare_payroll_journal`, net-pay journal), `runs.py` (create, set inputs, calculate, submit, approve/post, reject,
  post net pay, `adopt_net_pay_journal`), `loans.py`, `allocation.py` (memo allocation), `liabilities.py`
  (2210/2220/2230/1190 reconciliation at as-at).
- `engines/expenses/` — `claims.py` (create, lines, policy check, submit, manager approve/reject, finance approve →
  post, reject), `reimbursement.py` (batch prepare/approve/post), `balances.py` (2240 sub-ledger vs ledger).
- `engines/contractors/cost_flow.py` — `timesheet_cost_flow(session, timesheet_id)`: hours, values, self-bill,
  journals, project actual lines (through Day 6 `calculate_project_actuals`), payment, reconciliation, contingent
  liability. Read-only.
- `engines/ap/requisitions.py` (checked: Day 3 PO code is `engines/ap/purchase_orders.py`, model `models/procurement.py`) —
  create, submit, approve, reject, convert to draft PO.
Errors: `DocumentError`. Every workflow call writes `audit_logs`. Posting only through
`engines/ledger/subledger.post_subledger_journal`.

## API contract (`/api/v1`; Day 1 error envelope; Day 3 conventions)
404 inaccessible; 403 `forbidden`; 403 `segregation_of_duties`; 409 `invalid_status`; 409 `period_not_open`; 409
`net_pay_journal_exists`; 409 `net_pay_journal_mismatch`. Responses carry `allowed_actions`; lists `{items, total}`.
`frontend/src/types/workforce.ts` (written by the frontend piece from this contract) is the response-shape contract.

| Area | Endpoints |
|---|---|
| Employees | `GET /employees?company_id=&q=&status=` (pay fields only with `payroll.read`), `GET /employees/{id}`, `POST /employees`, `PUT /employees/{id}`, `POST /employees/{id}/salary`, `GET /workforce?company_id=` (employees + contractors summary) |
| Rules | `GET /payroll-rule-sets?company_id=` |
| Payroll runs | `GET /payroll-runs?company_id=`, `POST /payroll-runs`, `GET /payroll-runs/{id}` (totals, per-employee payslips, journal preview, `scope_warning`), `PUT /payroll-runs/{id}/inputs`, `POST …/{id}/calculate`, `…/submit`, `…/approve`, `…/reject` `{reason}`, `…/pay` (post net pay), `…/adopt-net-pay` `{journal_id}`, `GET …/{id}/net-pay-candidates`, `GET …/{id}/allocation`, `GET /payslips/{run_id}/{employee_id}` |
| Liabilities and loans | `GET /payroll-liabilities?company_id=&as_at=`, `GET /employee-loans?company_id=&as_at=` |
| Expenses | `GET /expense-categories?company_id=`, `GET /expense-claims?company_id=&mine=&status=`, `POST /expense-claims`, `GET/PUT /expense-claims/{id}`, `POST …/{id}/submit`, `…/manager-approve`, `…/finance-approve`, `…/reject` `{stage, reason}`, `GET/POST /expense-reimbursements`, `GET /expense-reimbursements/{id}`, `POST …/{id}/approve`, `…/reject`, `GET /expense-balances?company_id=&as_at=` |
| Timesheets | `GET /timesheets/{id}/cost-flow` |
| Requisitions | `GET/POST /purchase-requisitions`, `GET/PUT /purchase-requisitions/{id}`, `POST …/{id}/submit`, `…/approve`, `…/reject`, `…/convert` → 201 draft PO |
| Approvals | `GET /approvals` adds payroll runs, expense claims (both stages), reimbursement batches, requisitions |
| Journals | journal detail adds `source_document` for `payroll`, `expense_claim`, `expense_reimbursement` (link back) |

## Frontend contract
- **Payroll** (`/payroll`, navigation id `payroll`, live): runs list; run detail (status chain, inputs form for
  overtime hours, per-employee payslip table with every G component — stable test ids `pr-<EMP>-<yaml key>` and
  totals `pr-total-<yaml key>`; journal preview/posted journal with link; net-pay step showing the adoptable stand-in
  with its lines side by side with the run's net pay, or "Post net pay"); payslip page; employees list/detail (pay
  fields gated); rule set page; allocation (by cost centre, by project with links to `/projects/...`); liabilities and
  loans with ledger reconciliation. Scope warning banner (verbatim) on every figure screen.
- **Expenses** (`/expenses`, navigation id `expenses`, live): my claims; claim form (lines, categories, mileage
  calculator, project picker, policy flags + justification); manager and finance approval views; reimbursement
  batches; 2240 balance reconciliation. Mobile-first claim entry and approval (390 px).
- **Procurement**: Requisitions tab (list, form, approve, convert → PO link). **AP → Timesheets**: timesheet detail
  gains "Cost flow" (figures with test ids `wf-b-<yaml key>`, links to self-bill, B-J1, LCT project costs, payment,
  B-J2; contingent-liability note).
- **Workforce overview** inside Payroll: employees and contractors side by side (contractors link to Day 3 pages).
- Approvals page lists the new kinds. Money from strings/BigInt; Dr/Cr in text; no colour-only status.

## Pieces and file ownership

Git: builders and critics run **no state-changing git commands**. The lead stages explicit paths only.
**Suite lock:** every full Pytest, Vitest or Playwright run goes through
`<build-notes folder>\run_locked_d6.py`
(stale only when the owner process is dead; never take another session's live lock). `pytest -n 3`; Vitest
`--maxWorkers=3`. One Playwright run at a time. Never two builders on the same files at the same time; where a file
passes from one piece to another (App.tsx, navigation.ts), the hand-over is after the first builder's pass, logged.

| Piece | Owner files | Depends on | Volume help (Haiku) |
|---|---|---|---|
| P1 Schema, models, ledger sources, permission codes | `backend/migrations/versions/0007_day7_workforce_finance.py` (whole), `backend/app/models/**` (new `workforce.py`, `payroll.py`, `expenses.py`; `ledger.py` sources/counterparty types, `procurement.py` requisition column, `__init__.py`), `backend/app/engines/ledger/**` (source + counterparty registration only), `backend/app/engines/numbering.py` (series only), `backend/app/permissions/codes.py` (constants only), `backend/tests/test_d7_schema*.py`, migration-head/trigger-count pins in older tests | Day 6 head | — |
| P2 Payroll engine (G) | `backend/app/engines/payroll/**`, `backend/tests/test_payroll_*.py`, `backend/tests/test_d7_bar_g.py`, `backend/tests/payroll_world.py`, `backend/tests/fixtures/day7_demo.yaml` | P1 | payroll fixtures, edge-case tables |
| P3 Expenses, contractor cost flow (B), requisitions engines | `backend/app/engines/expenses/**`, `backend/app/engines/contractors/cost_flow.py` (+ `__init__` export), requisitions engine module, `backend/tests/test_expenses_*.py`, `test_d7_bar_b.py`, `test_requisitions*.py`, `backend/tests/expenses_world.py` | P1 (P2's fixture read-only) | expense-claim fixtures |
| P4 Seed `day07.1` and data quality | `backend/app/demo_data/**` (new `employees.py`, `payroll.py`, `expenses.py`, `day7_access.py`, `validation_day7.py`), `backend/tests/test_seed*.py`, `test_data_quality*.py`, seed/permission-count pins, `DEMO_DATA_SPECIFICATION.md` | P1 | 247 generated employees, category rows, data-dictionary rows |
| P5 Day 7 API | `backend/app/api/**` (new `payroll.py`, `expenses.py`, `workforce.py`, `requisitions.py`; `approvals.py`, `timesheets.py`, `gl.py` additions), `schemas/**`, `services/**`, `permissions/**` (except P1's constants), `main.py`, `backend/tests/test_api_*.py` (new `test_api_payroll*.py`, `test_api_expenses*.py`, `test_api_requisitions*.py`, `test_api_d7_bar.py`), `api_factories.py`, `bar_journeys.py` (Day 7 walk: G after the Day 4 stand-in, B cost flow), `docs/api/openapi.json` | P2-P4 | OpenAPI descriptions |
| P6 Frontend Payroll and Workforce | `frontend/src/features/payroll/**`, `frontend/src/services/payrollApi.ts`, `frontend/src/types/workforce.ts`, payroll/workforce entries in `App.tsx` and `app/navigation.ts`, `features/approvals/**`, `features/gl/**` (journal source link only), tests beside them | P5 contract | test scaffolding |
| P6b Frontend Expenses, Requisitions, timesheet cost flow | `frontend/src/features/expenses/**`, `frontend/src/services/expensesApi.ts`, requisition pages in `features/procurement/**`, cost-flow view in the Day 3 timesheet feature (`features/contractors/TimesheetsPages.tsx` and new files in `features/contractors/`), `App.tsx`/`navigation.ts` entries **after P6's builder pass**, tests beside them | P5 contract; P6 r1 builder done | test scaffolding |
| P7 Integration, e2e, scripts | `frontend/tests/e2e/**` (new `23-workforce-bar-journey.spec.ts` (G, B), `24-d7-screens.spec.ts` (expenses, requisition, screens at 4 viewports, axe, restricted, mobile claim/approval), `support/d7.ts`, global-setup bar copies), `frontend/playwright.config.ts`, `scripts/**`, `docs/test-evidence/day-07/**` (checked: Day 6's last spec is 22) | P1-P6b | evidence register rows |
| P8 Reference docs | `DATABASE_DESIGN.md`, `docs/database/**`, `API_SPECIFICATION.md`, `docs/video-series/video-07-workforce-finance.md`, `VIDEO_EVIDENCE_REGISTER.md`, `docs/enterprise/day-07-workforce-finance-comparison.md` (Workday, SAP SuccessFactors; unsourced claims flagged) | P1-P7 | data dictionary rows, endpoint tables |

The stage lead owns `README.md`, the Day 7 section of `PROJECT_STATUS.md`, `KNOWN_LIMITATIONS.md` (payroll
limitations section), `ARCHITECTURE.md`, `CHANGELOG.md`, `FINANCIAL_RULES.md`, `TEST_STRATEGY.md`,
`docs/architecture/day-07-plan.md` and `docs/stage-reports/day-07*.md`.

Waves: W1 P1 → W2 P2, P3, P4 in parallel → W3 P5 → W4 P6 then P6b (overlapping once P6's builder pass is done) →
W5 P7, P8 → gate. Haiku does the volume rows named above under the owning piece's builder; it never makes a financial,
accounting or design decision.

### E2E ordering rules (shared e2e DB)
- Day 7 specs run after Day 6's last spec. Projects run desktop-1920 → 1440 → 768 → 390 with one worker, so **after
  spec 23 posts G-J1 at desktop-1920, specs 10-22 run again at the other viewports with G-J1 posted.** P7 must check
  every earlier spec's assertions on MCUK October balances, 2210/2220/2230, 6000-6110, the TB or the P&L, and keep them
  true (state-changing Day 7 steps run once, desktop-1920 only, as on Days 3-6). Any earlier spec changed is logged in
  P7's round log.
- G-J1 is the only MCUK October journal Day 7 posts. L5 is linked, never re-posted or changed (its lines and
  `bank_ref` re-asserted after adoption). Expense and requisition demos: MCUK November, project MRD; reimbursement from
  `BA-UK-GBP-02` (1011). Nothing on BTH, MIEG, MCUK 1010 or future periods. E-J1 stays Proposed.

## Process (Phase B; Q1 decided: per-wave integrated suites)

- GAUNTLET LIMITS block (0A.4) pasted verbatim into every builder and critic prompt; 7-round cap per piece; a round
  stops under rule 2 only with actual Pytest and Vitest output; round 7 without rule 2 → one escalation in
  `PROJECT_STATUS.md`.
- Builders run their piece's targeted tests plus older test files their piece touches, and ruff. Critics are new and
  blind each round, run the piece's tests and probe edge cases in a temporary folder.
- **Rule 2b full suites (Q1, decided by the product owner 2026-11-22).** After a wave's critics, the lead runs one integrated
  full Pytest + Vitest on a frozen snapshot of the tree, through `run_locked_d6.py`. That run is the rule-2b evidence
  for every piece in the wave and is logged in `day-07-rounds.md` as an amendment. If a wave run fails, every
  affected piece goes another round (counted against its 7-round cap). Critics still run their piece's targeted tests.
- Logs: `docs/stage-reports/day-07-rounds.md` (every round, rule 8), `day-07-backlog.md` (non-blocking).
- Gate (14.3): every piece stopped under rule 2; every row of "Exactly what Day 7 asserts" matched at engine, API and
  browser level; full Pytest, Vitest and Playwright (all 4 viewports, axe) pass. Report `docs/stage-reports/day-07.md`
  with the gate result, the bar-match table and actual counts; evidence `docs/test-evidence/day-07/`.

## Risks

1. **Day 6 not yet gated.** Migration head, spec numbers, numbering series, chart count, Day 6 actuals API and any
   Day 6 late changes must be re-checked at GO (marked "Phase B check").
2. **Ledger table rebuild** (`journal_headers`, `journal_lines`, `ledger_entries`) for new sources and the `employee`
   counterparty type: every earlier trigger (≥ Day 6's count) must be recreated; P1's tests count them.
3. **G-J1 in the shared e2e DB** changes MCUK October balances under earlier specs that run again at later viewports
   (ordering rule above).
4. **Stand-in adoption** must be exact and must make a second net-pay posting impossible, not just unlikely.
5. **Day 6 figures**: any Day 7 posting on BTH or in MCUK October would move F or H. Guarded by D4 and the full
   Day 6 tests.
6. **Honesty of the population**: 250 employees with only 3 on the processed payroll must be stated, not hidden (Q2):
   on screen ("not processed in the demo"), in `KNOWN_LIMITATIONS.md` and in `day-07.md`.
7. **Machine load** makes suite time the critical path; per-wave runs (Q1) reduce it, but a piece whose wave run has
   not passed does not stop under rule 2.

## Decisions from the product owner (2026-11-22, "Yes, use those", relayed by the coordinator)
- **Q1 Full suites:** one integrated full Pytest + Vitest per wave, run by the lead on a frozen snapshot after that
  wave's critics, through `run_locked_d6.py`. It is the rule-2b evidence for every piece in the wave, logged as an
  amendment in `day-07-rounds.md`. If a wave run fails, every affected piece goes another round.
- **Q2 Employees:** create 250 employee records. Only scenario G's three (EMP-UK-0012, EMP-UK-0047, EMP-UK-0103) are
  on the processed October MCUK payroll. The rest are labelled plainly "not processed in the demo", and `day-07.md`
  says so.
- **Q3 Procurement:** employee purchase requisitions converted into Day 3 draft POs (AC9). Contractor POs are out of
  scope; no `purchase_orders` rebuild.
- **Q4 Payroll cost allocation:** memo allocation to cost centres and projects, not posted (D3). No journal is added to
  H's October.
- **Carried volumes:** PART 4.1 volumes (1,500 expense claims, 3,000 timesheets) are not seeded into the shared ledger
  on Day 7; Day 10 loads them as a separate demo dataset. Recorded in `day-07-backlog.md` when it is created at GO.
