# Financial rules

The binding expected figures and conventions for every finance stage are the frozen Stage 0 bar in
`docs/financial-rules/bar/` (owned by Stage 0; builders and critics never edit it). Where this file and
the bar differ, the bar wins.

## Rules in force at Day 1
- No monetary amounts exist on Day 1. Nothing is posted, converted or rounded.
- Currency precision is data: `currencies.minor_units` (GBP, EUR, USD, AED = 2).
- Posted amounts will be stored as integers in minor units; calculations will use `Decimal`. Rounding
  rules come from the bar (`docs/financial-rules/bar/CONVENTIONS.md`), not from Day 1.
- Each legal entity has a functional currency (MCUK GBP, MIEG EUR, MPME AED). Group reporting currency
  is GBP (`system_settings.group.reporting_currency`). Amounts in different currencies are never added
  without conversion; the group view shows entities side by side, never summed.
- Financial periods are per entity and monthly. The financial-year convention used by the seed is
  described in `DEMO_DATA_SPECIFICATION.md`; it must match the bar's `CONVENTIONS.md` section 2.

## Rules in force from Day 2 (general ledger)
Bar: `CONVENTIONS.md` §3, §4, §6, §8 and `scenario-day2-materials-journal.*`. Engine: `backend/app/engines/ledger/`.
- **Money.** Every posted amount is an integer in minor units (DB, engine, API, UI). No float anywhere in the
  money path; the UI parses typed amounts as strings. Rates are `Decimal`, stored as 4 dp text (`1.0000`).
  Conversion `functional_minor = HALF_UP(transaction_minor x rate)` on the absolute value, sign re-applied.
- **Chart of accounts.** The 33 bar accounts (§8) with the bar's codes, names, types and normal sides; one
  group-wide chart. 1100 is the customer control account and 2100 the supplier control account: lines on them
  must carry a counterparty of that type.
- **Double entry.** A journal has at least two lines, at least one Dr and one Cr, each line one side with a
  positive amount. It may be approved and posted only if total Dr = total Cr in functional minor units and,
  per transaction currency where all lines share it, in transaction minor units; every non-revaluation line
  must pass the conversion check. An unbalanced journal is rejected with the exact difference (bar: MJ-0002,
  100 minor units, debits exceed credits).
- **Lifecycle.** Draft -> Awaiting approval -> Approved -> Posted, or Rejected. The approver must differ from
  the preparer (engine, API and a database CHECK). A failed validation at submit or approval rejects the journal
  for good and records the reasons; nothing reaches the ledger.
- **Periods.** The GL date must fall in an `open` period of the entity (Day 1 calendar): closed and future
  periods are refused at submit, approval and posting.
- **Posting.** Atomic: one ledger entry per line, in one transaction. Posted journals, their lines and ledger
  entries cannot be changed or deleted (SQLite triggers).
- **Corrections.** Only by a reversal journal (same lines, sides swapped) that is itself approved and posted.
  One live reversal per journal; a reversal is not itself reversible.
- **Trial balance and ledger** come from posted ledger entries only, cumulative to the as-at date; drafts and
  rejected journals never count. Day 2 does not yet roll income and expense into retained earnings at year end
  (Day 9).
- **Not yet in force on Day 2:** foreign-currency manual journals (Day 5); sub-ledger postings from bank and payroll
  (Days 4 and 7, below). AP/AR postings and the rounding-residue rule arrived on Day 3 (below).

## Rules in force from Day 3 (AP, AR and contractors)
Bar: `scenario-A`, `scenario-B`, `scenario-C` (`.md`/`.yaml`), `CONVENTIONS.md` §3-§7. Engines:
`backend/app/engines/{ap,ar,contractors,fx_rates,numbering}` posting through `engines/ledger/subledger.py`.
Plan: `docs/architecture/day-03-plan.md`.
- **Sub-ledger journals.** Every approved supplier invoice, credit note, released supplier payment, approved
  customer invoice and approved receipt posts one journal through the Day 2 engine (`validate_journal`, open
  period, conversion check), numbered `AP-`/`AR-{UK|EU|ME}-YYYY-MM-NNNN`, walked draft -> awaiting approval ->
  approved -> posted in one transaction. Preparer = document preparer, approver = document approver (must
  differ), poster = approver or payment releaser. If validation fails nothing is saved. A sub-ledger journal is
  corrected through its document (credit note), never by a manual reversal. Journal <-> document links both ways.
- **Exchange rates.** Synthetic rates only (the 8 EURGBP rows of §4), functional per 1 transaction unit, 4 dp,
  exact date: no rate for the document date means the document is refused (`rate_not_found`). The rate used is
  stored on the document and every line.
- **Supplier invoices.** Three-way match against PO and goods receipts with zero tolerance: any quantity or
  price variance blocks submission. Exact duplicates (same supplier, normalised number) are refused; same
  supplier, amount and date is flagged. Journal: one Dr per line, then Cr 2100 for the total (bar A-J1).
- **Contractor payables.** Only through a self-billed invoice for the **approved hours** of an approved or
  partially approved timesheet, at the assignment rate, on 5200 with the assignment's project. Disputed hours
  are held on the timesheet as disputed value and never reach the ledger (bar B: 140 of 160 h, £8,750.00).
  The timesheet approver is the assignment's named approver and differs from the recorder and from the
  self-bill preparer.
- **Customer invoices and retention.** Retention = HALF_UP(gross x rate / 100), rate 0-20 % per invoice; amount
  due = gross - retention. Journal: Dr 1100 amount due, Dr 1110 retention (contract asset, IFRS 15.107),
  Cr 4000 per line (bar C-J1). Release of retention: Day 6 rules below.
- **Payments.** Batches are created, approved and released by three different users (engine, API, database
  CHECKs). Release posts one journal per counterparty payment, all or nothing: Dr 2100 per document cleared at
  its carrying amount, realised FX to 7100, Cr 1010 for the functional amount paid (bar A-J2, B-J2).
  Foreign-currency documents are settled in full.
- **Receipts.** Allocated exactly in full to open invoices of one customer, approved by a second user: Dr 1010,
  Cr 1100 per invoice at carrying amount, realised FX to 7100 (bar C-J2).
- **Realised FX** (§5): liability carrying cleared - functional paid; asset functional received - carrying
  cleared; positive is a gain; not allocated to project cost. Carrying amount = what the document's posted
  journal put on the control account (no revaluation before Day 5).
- **Rounding residue** (§6): when separate line conversions leave a functional difference of at most half a
  minor unit per foreign line, one transaction-0 line on the largest foreign-currency line's account balances
  it. Clearing a document whose carrying amount differs from its converted amount adds a transaction-0
  "Carrying amount adjustment" line on the control account, so sub-ledger and control account always agree.
- **Debtor ageing** (not due, 1-30, 31-60, 61-90, over 90 days past due) on amount due less receipts as at a
  date; retention is shown separately and not aged.
- **Tax.** VAT and CIS out of scope (§7): no VAT or CIS lines; contractor payments shown gross.

## Rules in force from Day 4 (banking and reconciliation)
Bar: `scenario-D` and the bank part of `scenario-A` (`.md`/`.yaml`), `CONVENTIONS.md` §3, §6, §8. Engines:
`backend/app/engines/banking/` and `engines/ledger` (opening balances, bank sources). Plan:
`docs/architecture/day-04-plan.md`.
- **Opening balances (take-on).** One opening-balance journal per company, dated the end of the last closed period
  before the first open one (seeded data: 30 Sep 2026), balance-sheet accounts only, foreign-currency lines at the
  synthetic rate of that date, prepared by a holder of `gl.opening_balances.prepare` and approved by a different
  holder of `gl.opening_balances.approve`; allowed only while the ledger holds nothing on or before that date. The
  closed-period rule is waived for this source and that period only. Not reversible through the manual path.
- **Statement import.** CSV parsed through a saved mapping, amounts as decimals from text (at most 2 dp), no float.
  A file is refused unless its non-duplicate rows take the stated opening balance to the stated closing balance;
  the same file is refused twice; statement periods of one account may not overlap.
- **Matching (R0-R5, scenario D §1, fixed order, deterministic).** R0 duplicate bank transaction ID (within the file
  and against earlier statements) -> excluded. R1 auto-match one row to one ledger line: equal signed amount, dates
  within the account's tolerance (3 days), and a ledger reference contained in the normalised statement reference.
  R2 equal amount and date but no reference -> a proposal that only a person can confirm, with a reason. R3 `FEE` /
  `CHARGE` -> bank fee. R4 anything else -> unidentified, to suspense. R5 remaining ledger lines -> unpresented
  payments / deposits in transit (timing, no journal). Tie-breaks: smallest date gap, earliest GL date, lowest entry.
- **Ledger side.** The reconciliation's ledger balance is the ledger (sum of the bank GL account's entries to the
  period end, in the account's currency), never a stored or typed figure. Reconciled bank = statement closing -
  unpresented + in transit; difference = reconciled bank - adjusted ledger.
- **Adjustments.** Fees: Dr 6500 / Cr bank GL (D-J1); unidentified receipts: Dr bank GL / Cr 2900 suspense (D-J2);
  reversed for the opposite sign. GL date = statement period end; `bank_ref` on every line; prepared by the
  reconciler, approved by a different user; posted through the ledger engine (`BK-` series) and then matched to the
  rows. Foreign-currency bank accounts: no adjustments until Day 5.
- **Suspense.** Each suspense line opens a suspense item; clearing it to a named account needs a preparer and a
  different approver (journal Dr/Cr 2900).
- **Sign-off.** Submit by a reconciler; sign-off by a user who is neither the preparer nor the submitter, only with
  difference 0.00, no open proposal, fee, unidentified or currency-mismatch item and no pending adjustment. Sign-off
  stores a snapshot; the session, its matches, exceptions and adjustments are then frozen by database triggers.
- **Balance sheet reconciliations.** GL balance vs supporting balance (closed bank reconciliation, sub-ledger,
  suspense register or a manual figure with explanation), preparer and different reviewer, review only at
  difference 0.

## Rules in force from Day 5 (FX and treasury)
Bar: `scenario-E`, `scenario-A` (FX), `scenario-day5-eur-2m-contract` (`.md`/`.yaml`), `CONVENTIONS.md` §3-§6.
Engines: `backend/app/engines/fx/`, `engines/treasury/`, `engines/settlement.py`, `engines/carrying.py`. Plan:
`docs/architecture/day-05-plan.md`.
- **Rates.** Functional currency per 1 unit of transaction currency, 4 dp text, exact date only (no fallback, no
  inverse or cross derivation). Every rate is synthetic: the 8 bar EURGBP rates, generated demo rates for the other
  pairs (30 Sep – 30 Nov 2026), or rates entered by a Treasury Analyst / FC. Rates are insert-only.
- **Conversion.** `HALF_UP` on the absolute value, sign re-applied (E3: £35,006.445 → £35,006.45).
- **Settlement (realised FX, 7100).** Asset: functional received − carrying cleared; liability: carrying cleared −
  functional paid; positive = gain. A foreign bank line is posted in the bank's currency at the GL-date rate (K-J2);
  a functional bank line at the converted amount (A-J2). The bank account must be in the functional or document
  currency. AR receipts may part-settle a foreign invoice; AP payments still settle in full.
- **Carrying amount.** Original functional amount − carrying cleared + posted revaluation adjustments, measured as at
  the settlement date. A part settlement clears `HALF_UP(amount × carrying rate)` (latest posted closing rate, else
  the document rate); a full settlement clears the remainder exactly.
- **Revaluation (unrealised FX, 7200).** At the end of an open period, for every foreign-currency monetary item
  (bank accounts; 1100, 1110, 1150, 1300, 2100, 2150, 2160, 2300, 2900 per account, currency, counterparty and
  reference): revalued = `HALF_UP(balance × closing rate)`; adjustment = revalued − carrying (Dr +). One pair of
  lines per item, debit first, item line with transaction 0 at the closing rate. Prepared → **Proposed**; approved
  and posted by a different user (re-computed; stale → refused); not reversed next period. Not revalued:
  non-monetary items and unbilled contract value.
- **Economic exposure.** Unbilled contract value is valued at the signing and as-at rates; the movement since
  signing is reported, never posted (€2m contract: +£16,200.00).
- **FX transactions.** Two bank accounts of one company; both legs at the trade-date rate; the difference is
  realised FX; funds checked at preparation and approval; preparer ≠ approver.
- **Intercompany funding.** Lender Dr 1300 / Cr bank, borrower Dr bank / Cr 2300, each in its own functional
  currency, both posted in one transaction by a user with approval rights in both companies (≠ preparer).
- **Bank reconciliation (Day 4 amended).** Fee and suspense adjustments on a foreign-currency account post in its
  currency at the period-end rate; revaluation lines are not reconciliation items.

## Rules in force from Day 6 (construction project finance)
- **Basis.** Every project figure is in the company's functional currency, as at a date. Percentages: 2 dp `HALF_UP`
  from unrounded values (CONVENTIONS §3).
- **Actual cost** = approved project take-on (brought forward, not posted) + posted ledger entries carrying the project
  on cost_of_sales/expense accounts, GL date ≤ as-at. Finance accounts (FX 7100/7200) are never project cost.
- **Committed cost** = open value of approved PO lines carrying the project (ordered − approved invoices matched to the
  line, invoice date ≤ as-at). Never posted; never mixed with actual (PART 8.5).
- **EAC** = actual + committed + uncommitted estimate (latest approved forecast ≤ as-at); **ETC** = EAC − actual.
- **Margins.** Original margin = original contract value − original budget; revised margin = revised contract value
  (+ approved variations) − EAC; margin erosion = original − revised. Overrun flag: actual + committed > original
  budget. Onerous-contract provision (shown, not posted) = max(0, EAC − revised contract value).
- **Progress (policy named, CONVENTIONS §9):** cost-to-cost input method; % complete = actual ÷ EAC (exact fraction,
  capped at 100 %); earned revenue = `HALF_UP`(revised contract value × actual ÷ EAC). Contract position = earned −
  billed (asset "under-billed / WIP" if positive, liability if negative). Illustrative; not posted.
- **Billed to date** = take-on billed + approved standard customer-invoice lines carrying the project; retention-release
  invoices are not billing.
- **Retention release.** On a certificate: practical completion releases `HALF_UP`(held × release-1 share); making good
  defects releases all remaining held. Approval (≠ preparer) creates and posts a retention-release invoice: Dr 1100
  (customer) / Cr 1110 (customer, project) — bar C-J3/C-J5; its receipt uses the Day 3 receipt flow (C-J4/C-J6).
  Retention due after more than one year (tranche expected after as-at + 1 year) is disclosed (bar C: £12,500.00 at
  31 Oct 2026).
- **Workflows.** Budgets, take-ons, forecasts, variations, WIP valuations and retention releases are prepared and then
  approved by a different user; approved records are immutable.

## Rules in force from Day 7 (workforce finance)
- **Payroll rules are illustrative** (CONVENTIONS §7): the stored rule set `UK-ILLUSTRATIVE-2026` carries scenario G's
  inputs; engines read the stored rule set, never constants. Payroll runs are per company, pay group and month (one
  live run per company + pay group + period); built for MCUK only.
- **Calculation** (per employee, `Decimal` only, each component rounded once `HALF_UP` to the minor unit; a rounded
  component feeds later components at its rounded value — CONVENTIONS §3):
  salary = annual ÷ 12; overtime = hours × multiplier × (annual ÷ hours divisor), the hourly rate not rounded;
  gross = salary + overtime + allowances; employee pension = gross × rate; income tax = rate × max(0, gross − rounded
  employee pension − threshold); employee NIC = rate × max(0, gross − threshold); net pay = gross − pension − tax − NIC
  − post-tax deductions (a negative net pay refuses the run, naming the employee); employer NIC = rate × max(0, gross
  − threshold); employer pension = gross × rate; employer cost = gross + employer NIC + employer pension.
- **Payroll journal** (bar G-J1): posted when the run is approved by a user other than the preparer; aggregated by
  account with no dimensions: Dr 6000 salaries, 6010 overtime, 6020 allowances, 6100 employer NIC, 6110 employer
  pension / Cr 2210 PAYE and NIC (tax + both NICs), 2220 pension (both), each post-tax deduction's account
  (season-ticket loan repayment → 1190), 2230 net wages. Source `payroll`, series PY; not reversible manually.
- **Net pay** (bar G-J2): Dr 2230 / Cr the bank GL of the run's bank account, dated the pay date. Where a matching
  posted stand-in exists (same company, reference = run number, GL date = pay date, exactly Dr 2230 / Cr bank net pay,
  no other lines, not linked) the run adopts it and refuses to post a second one; any difference → 409
  `net_pay_journal_mismatch`. A journal can be adopted by one run only.
- **Liabilities and loans.** 2210/2220/2230 per run and as balances at a date, reconciled to the ledger; employee loan
  balance = brought-forward balance − payroll repayments; Σ loans = 1190 ledger balance.
- **Cost allocation** = `HALF_UP`(employer cost × share) per allocation line, residue to the largest share so each
  employee ties to the minor unit. A memo: never posted, never in project actual cost.
- **Expense claims.** Category → GL account; mileage = miles × illustrative rate; lines over the illustrative policy
  limit need a justification. Manager approval by the claimant's line manager (≠ claimant); finance approval (≠
  claimant, ≠ manager approver) posts Dr expense account per line (project, cost centre on the line) / Cr 2240
  Employee expenses payable (counterparty `employee`). Lines with a project reach Day 6 project actuals through the
  ledger (category from the account).
- **Reimbursement.** A batch of approved unpaid claims, prepared and approved by different users, posts Dr 2240 per
  employee / Cr the bank GL of the chosen bank account. 2240 lines must carry an `employee` counterparty (database
  trigger); `employee` is allowed only on 2240 and 1190.
- **Requisitions** post nothing and are not commitments; approved by a budget holder (≠ requester) and converted to a
  Day 3 draft PO, which becomes a commitment only when approved (Day 6 rule).
- **Contractor hours (bar B).** Approved hours × rate = self-bill = B-J1 5200 line = project actual cost from the
  timesheet = amount paid. Disputed hours create no journal, payable or accrual: they are a contingent liability,
  disclosed and not provided (IAS 37.86).

## Rules in force from Day 8 (reporting and FP&A)
- **Source of every figure.** Statements, KPIs, budget versus actual, forecast actual months, packs and exports are
  computed from `ledger_entries` (posted journals only) at request time, per company in its functional currency, in
  integer minor units. Nothing stores a balance.
- **Mapping is data.** Seeded report definitions map every chart account to exactly one line: P&L `PL-STD` (income,
  cost of sales, expense, finance types) or balance sheet `BS-STD` (asset, liability, equity types), and every
  balance-sheet account to a cash-flow role. An unmapped account is never dropped: it appears as "Unmapped accounts"
  and the statement's integrity block fails; a data-quality check requires full coverage.
- **Presentation signs.** P&L income +, costs -, FX net (gain +); balance sheet assets +, liabilities -, equity +; cash
  flow inflow +, outflow -. Negatives shown in brackets; Dr/Cr stated in text on the trial balance.
- **P&L** (`PL-STD`): revenue, cost of sales, gross profit, payroll costs (6000, 6010, 6020, 6100, 6110), other
  expenses by account, operating profit, finance (7100 realised FX, 7200 unrealised FX; FX below operating profit,
  CONVENTIONS section 5), profit before tax, tax (0, out of scope), profit for the period. LCT site costs stay in
  overheads (CONVENTIONS section 9).
- **Balance sheet** (`BS-STD`, as at a date): retained earnings brought forward = 3100 + all P&L-account entries dated
  before the financial year start; profit for the period = P&L from the year start to the as-at date; cash at bank =
  every bank account's GL account. Retentions are a contract asset; the amount due after more than one year is
  disclosed from Day 6's retention schedule (not recomputed).
- **Cash flow** (`CF-INDIRECT`, indirect method, a range within one financial year): profit for the period, plus
  depreciation added back (credit movement on 1510), less unrealised FX on cash (cash-account entries of
  `fx_revaluation` journals), plus working-capital lines (each = minus the change in an asset or plus the change in a
  liability over the range, at GBP carrying amounts) = net cash from operating activities; investing = minus the
  change in 1500; financing = the change in 3000; plus the effect of exchange rates on cash (the same revaluation
  entries) = net increase in cash. Opening cash + net increase must equal the ledger cash balance at the end date; any
  difference is shown as "Unclassified movement" and fails integrity.
- **Trial balance** columns (opening, period Dr, period Cr, closing) come from the same entries; closing equals Day
  2's trial balance for the end date.
- **Integrity block** on every statement: balanced, no unmapped accounts, cash reconciled, P&L profit = balance-sheet
  profit = cash-flow first line.
- **Project profitability** is Day 6's engine (`portfolio`, `project_finance_summary`) per project, with a ledger
  tie-out (posted cost and revenue by project); Day 6 take-on amounts are shown as "pre-ledger take-on - not posted to
  this ledger"; WIP is illustrative and not posted.
- **Budget versus actual**: variance = actual - budget in presentation sign (positive = favourable on a line);
  variance % = variance / |budget| to 2 dp `HALF_UP` from unrounded values, null with a reason when the budget is 0;
  favourable/adverse by the line's nature, in words. Ranges are whole months within one financial year.
- **Forecast outturn** per account and month = live ledger actuals through the version's actuals month + stored
  forecast lines after it (actual months are never stored). Scenario drivers apply a 2-dp percentage from a chosen
  month, each line and month rounded `HALF_UP` once; scenarios are never posted.
- **Segregation of duties**: budget and forecast approver differs from the preparer; the management-accounts pack
  issuer differs from the preparer (engine, API 403 `segregation_of_duties`, database CHECK). Approved budgets and
  forecasts and issued packs are immutable.
- **Ledger fingerprint** (exports and issued packs) = count, highest id and sum of debits of the company's ledger
  entries up to the report date; a pack whose fingerprint has changed says so when opened.

## Rules in force from Day 9 (audit, controls and period close)
- **Period close is a controlled event.** A period moves `open` → `closed` only through a close attempt that evaluates
  the company's close controls live from the ledger and sub-ledgers at that moment. For MCUK these are scenario H's
  CC1-CC9 (every posted journal balances; GBP bank reconciliation 1010 signed off with difference 0; EUR ledger balance
  on 1020 = the imported statement balance; AP sub-ledger = 2100; AR sub-ledger = 1100; the month's FX revaluation
  posted; the month's payroll journal posted; suspense 2900 = 0; trial balance balances). Any failing control blocks
  the close and the attempt records which controls failed and their measured values; a passing attempt closes the
  period and records a close sign-off. The close posts no journal. Sub-ledger balances include posted FX revaluation
  adjustments to 1100, 2100 and 1110 up to the as-at date (D14).
- **Order.** Periods close in date order; a future period (start after the demo date) cannot close.
- **A closed period accepts no new ledger entries** (database trigger on `ledger_entries`, plus every engine and route
  that approves or posts a document dated in it: `period_not_open`). The only database waiver is the
  `opening_balance` take-on journal. Documents still pending with a closed-period date must be re-dated.
- **Reopen** needs `periods.reopen` (FD or Group FD in the seed), a reason (3-500 characters), and a user other than
  the one who last closed the period (engine, API 403 `segregation_of_duties`, database trigger). Reopening is audited;
  it does not delete earlier attempts or sign-offs.
- **Approval matrix.** Each approve or release of a matrix document type (manual journal, AP invoice, AP payment
  approve and release, AR invoice, AR receipt, bank adjustment, suspense clearance, FX revaluation, payroll run,
  expense claim finance approval, period close and reopen) checks the company's band for the document's functional
  amount in minor units: inclusive bands, the approver must hold a role the band names, and an amount no band covers
  is refused (`approval_matrix_missing`); a role outside the band gets 403 `approval_limit_exceeded`. In the seed,
  amounts above £1,000,000 (and the entity-currency equivalents) need FD or Group FD. The approver always differs from
  the preparer (`segregation_of_duties`).
- **Segregation of duties** (data: `sod_rules`): a control test's signer differs from its tester; a finding's closer
  differs from its owner; the closer of a period differs from its reopener; payment approve and release are by
  different users. The SoD report lists every user holding both sides of a rule per company and whether the rule is
  mitigated by a named system check; the seed has no unmitigated conflict.
- **Controls and tests.** Automated controls store each evaluation's measured values as evidence (never a balance
  another screen reads). A manual control test records sample, steps, result (`effective` / `deficient`) and evidence;
  it is signed off (or returned with a reason) by a different user holding `controls.signoff`. A deficient signed-off
  test can raise an audit finding.
- **Audit findings** move open → responded → remediated → closed: raised by the AUDITOR; the owner responds with
  actions (owner, due date); actions are completed with a note and may carry evidence; only the AUDITOR closes, never
  the owner. Overdue actions are flagged against the demo date.
- **Audit log.** Every Day 9 action writes an insert-only `audit_logs` row (actor, company, action, entity, detail).
  The viewer filters by company, user, action, entity and date; export is CSV with formula-injection guarding.
- **Evidence** is stored once by SHA-256 of its content, at most 2 MB, PDF/PNG/JPEG/CSV/TXT checked by extension and
  leading bytes; attachments are insert-only and opened only by users who may see their company.
- **Backups** are "recoverable" only after a restore into a temporary database has been verified (integrity check,
  migration head, row counts, ledger fingerprint, SHA-256 and size all equal). Live restore is a CLI operation.
- **Compliance calendar** deadlines are illustrative, not legal or tax advice; completing an occurrence needs a
  reference or evidence and is final.

## Added by later stages
- Year-end close and the transfer of profit to retained earnings are not built (see KNOWN_LIMITATIONS).
