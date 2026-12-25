# Day 3 plan and contract (stage lead)

Status: binding for every Day 3 builder and critic. Only the stage lead edits this file.
Spec sources: `MASTER_BUILD_PROMPT.md` PART 0A, 4.3 (A, B, C), 5.2 (AP, AR, people),
5.3, 6 (AP, AR engines), 7, 8, 9 Day 3, 12, 13, 14.2 (International invoice, Contractor payment), 14.3;
`APPLICATION_BUILDING_STANDARD.md`; `docs/architecture/day-01-plan.md` and `day-02-plan.md` (still binding where
Day 3 does not change them).

## The bar (frozen, v2) — never edit `docs/financial-rules/bar/`

Day 3 bar items (0A.3): **A (supplier to payment), B (contractor dispute), C (invoice, retention, receipt)**.
Files: `scenario-A.{md,yaml}`, `scenario-B.{md,yaml}`, `scenario-C.{md,yaml}`, `CONVENTIONS.md` §3 (minor units,
`HALF_UP`), §4 (rates, synthetic EURGBP table), §5 (realised FX formula and sign), §6 (journal lines, residue rule),
§7 (VAT and CIS out of scope), §8 (chart).

Tests load the YAML from the bar folder and assert against it at run time. They never copy bar figures into test
code. Document identifiers in the YAML `inputs` (PO-UK-2026-0412, RB-2026-88213, PAY-UK-3310, SB-UK-2026-0457,
TS-UK-2026-0457, INV-UK-1195, ...) are also read from the YAML.

### Exactly what Day 3 asserts (the gate)

| Scenario | Asserted on Day 3 | Not asserted on Day 3 (owner) |
|---|---|---|
| A | Three-way match passes (PO 200 t × €625.00 = GRN 200 t = invoice; quantity and price variance 0). Due date 2026-11-04 from 30-day terms. **A-J1** every line (account, side, transaction currency, transaction amount, rate, functional amount, project LCT, supplier SUP-DE-RHEIN), totals, GL date 2026-10-05, Posted. **A-J2** every line (2100 Dr EUR 12500000 @ 0.8650 = 10812500 supplier SUP-DE-RHEIN; 7100 Dr GBP 62500; 1010 Cr GBP 10875000), totals, GL date 2026-10-26, Posted. Figures `invoice_amount_eur_minor`, `invoice_gbp_at_0_8650_minor`, `project_lct_materials_cost_minor` (ledger 5100, project LCT), `open_po_commitment_after_invoice_eur_minor` (PO uninvoiced value), `gbp_paid_at_0_8700_minor`, `realised_fx_minor` (−62500, on the payment and in 7100), `supplier_balance_after_payment_minor` (sub-ledger open balance and ledger 2100 for SUP-DE-RHEIN, EUR and GBP). Approver ≠ preparer. | `bank_ref: BT-1005` dimension on A-J2 line 3 and `bank_reconciliation_bt_1005` (Day 4). FX revaluation and FX positions (Day 5; Day 5 re-judges A's FX). |
| B | Hours 160.00 submitted, 140.00 approved, 20.00 disputed with the bar reason; status partially approved; figures `submitted_value_not_posted_minor`, `approved_hours_payable_minor` (875000), `disputed_value_not_posted_minor`, `project_lct_subcontractor_cost_minor` (ledger 5200, project LCT), `amount_paid_minor`, `contractor_balance_after_payment_minor`. **B-J1**, **B-J2** every line (contractor dimension CON-UK-OKAFOR on 2100), totals, GL dates, Posted. Nothing for the 20 disputed hours reaches the ledger. Timesheet approver ≠ recorder ≠ self-bill preparer; self-bill approver ≠ preparer. | `bank_ref: BT-1008` dimension (Day 4). Day 7 re-judges approved hours to ledger in the workforce context. |
| C | Figures `amount_invoiced_gross_minor`, `retention_5pct_minor`, `amount_due_inv_uk_1195_minor`, due date 2026-11-08, `receipt_2026_10_30_minor`, `trade_debtor_inv_uk_1195_after_receipt_minor`, `retention_held_2026_10_31_minor` (sub-ledger and ledger 1110 for CUS-UK-THAMES as at 2026-10-31). **C-J1**, **C-J2** every line (C-J2 line 2 reference INV-UK-1195), totals, GL dates, Posted. | `bank_ref: BT-1009` dimension (Day 4). Releases C-J3..C-J6, `release_*`, `retention_held_after_release_*`, `total_cash_received_for_invoice_minor` (Day 6). |

Journal `description` strings in the YAML are labels, not figures; they are not asserted (the app writes the
descriptions below, which match A-J1, A-J2, B-J1 and C-J1 anyway).

A suspected bar error stops the piece and goes to the product owner (gauntlet limit 7).

## Day 3 acceptance criteria

- AC1 Ledger hardening first: Day 2 backlog B2-P1-1..5 closed in the database and the engine before any
  sub-ledger posts (piece P0).
- AC2 Master data: suppliers, customers, contractors and contractor assignments per company, with codes unique
  group-wide, a currency, payment terms and an active flag; create, edit and list in the app.
- AC3 Procurement: purchase orders (lines with quantity, unit, unit price, account, project) go draft → awaiting
  approval → approved (approver ≠ preparer); goods receipts record received quantities against approved PO lines
  (no over-receipt). The PO shows ordered, received, invoiced and open (uninvoiced) quantity and value.
- AC4 Supplier invoices: captured in the supplier's currency with the rate for the invoice date from
  `exchange_rates`; duplicate check (same supplier and normalised number refused; same supplier, amount and date
  flagged); three-way match against PO and goods receipts (any quantity or price variance blocks submission);
  approval by a second user posts the journal through the ledger engine.
- AC5 Credit notes: a supplier credit note against one approved invoice (same supplier and currency, not more than
  the invoice's open amount), approved by a second user, posts its journal and reduces the open amount.
- AC6 Payment batches: proposal of approved, unpaid invoices due by a date; batch created by one user, approved by
  a second, released by a third (three different users: engine, API and database). Release posts one payment
  journal per supplier/contractor payment, with realised FX on foreign-currency documents, and marks them paid.
- AC7 Contractors: assignment (project, hourly rate, dates, named approver); timesheet recorded with weekly lines;
  approval by the assignment's approver with approved hours per week and a dispute reason when hours are
  disputed; self-billed invoice generated for **approved hours only**; it flows through invoice approval and
  payment like any supplier invoice. Disputed hours never reach the ledger.
- AC8 Customer invoices: lines to contract revenue with project; retention rate per invoice, retention =
  `HALF_UP(gross × rate / 100)`, amount due = gross − retention; approval by a second user posts Dr 1100 amount
  due, Dr 1110 retention, Cr 4000.
- AC9 Receipts: recorded with payer reference and allocated to open invoices of that customer; approval by a second
  user posts the receipt journal (realised FX on foreign-currency invoices).
- AC10 Debtor ageing as at a date (not due, 1-30, 31-60, 61-90, over 90 days past due) from amount due less
  receipts, retention shown separately; customer statement for a date range.
- AC11 Bar: A, B and C as in the table above, end to end through engine, API and the real UI, asserted from the
  YAML.
- AC12 Ledger integrity: every sub-ledger journal balances, is traceable to its source document (journal ↔
  document both ways) and posts through the Day 2 engine; open sub-ledger balances reconcile to 1100, 1110 and
  2100 by counterparty (data-quality check).
- AC13 Security: permissions per company; SoD rules above enforced in engine, API and database; audit rows for
  every create, update, submit, approve, reject, release, receipt and self-bill.
- AC14 UI: Accounts Payable, Procurement and Accounts Receivable destinations live; loading, empty, error (retry),
  permission-restricted states; usable at 1920, 1440, 768 and 390 px (timesheet and invoice approval designed for
  mobile); keyboard operable; axe: no serious/critical violations.
- AC15 Tests: Pytest, Vitest and Playwright pass, actual output recorded. Day 1 and Day 2 suites still pass.
- AC16 Honesty (PART 8): synthetic rates labelled; anything not built is stated, not simulated.

## Fixed decisions

- Same stack, interpreter and conventions as Days 1-2. Python: `backend\.venv\Scripts\python.exe`. Never bare `python`.
- One Alembic revision `0003_day3_ap_ar_contractors`, `down_revision = "0002_day2_general_ledger"`. P0 creates it
  (ledger section); P1 appends the sub-ledger tables. Upgrade from a seeded Day 2 database with posted journals must
  work; downgrade to 0002 must work on a database with no Day 3 rows (it refuses clearly otherwise).
- Money: integer minor units everywhere. Rates: 4 dp text. Quantities and hours: integer hundredths
  (`*_centi`, 160.00 h = 16000). Line value = `HALF_UP(quantity_centi × unit_price_minor / 100)`.
  Percentages: text with up to 2 dp (`"5"`, `"5.00"`), Decimal in code. No float anywhere in the money path,
  frontend included.
- **Exchange rates** (`exchange_rates`, new): `from_currency` (transaction) → `to_currency` (functional), `rate_date`,
  `rate` (4 dp text, > 0), `rate_type` (`daily`|`closing`, informational), `source` (`synthetic_bar`). One row per
  pair and date. Seed: exactly the 8 EURGBP rows of CONVENTIONS §4. Lookup: same currency → `1.0000`; otherwise
  the row for that exact date or 422 `rate_not_found` (no nearest-date fallback; Day 5 adds rate maintenance).
  The rate used is stored on the document and its journal lines and shown in the UI labelled "synthetic rate".
- **Sub-ledger journals** post through `engines/ledger` (P0's `post_subledger_journal`): validated by
  `validate_journal()`, numbered `AP-{UK|EU|ME}-{YYYY}-{MM}-{NNNN}` (sources `ap_*`) or `AR-…` (sources `ar_*`)
  from `journal_sequences` (series `AP`/`AR`), and taken draft → awaiting approval → approved → posted inside one
  transaction. `prepared_by` = document preparer, `approved_by` = document approver, `posted_by` = approver (or the
  releaser for payments). A sub-ledger journal is never rejected-and-kept: if validation fails nothing is saved
  and the document keeps its state. Sub-ledger journals cannot be reversed through `/journals/{id}/reverse`
  (409 `subledger_journal`); corrections go through the document (credit note).
- `journal_headers.source` values: `manual`, `ap_invoice`, `ap_credit_note`, `ap_payment`, `ar_invoice`,
  `ar_receipt`; new column `source_reference` (document number). Counterparty type adds `contractor`; 2100 accepts
  `supplier` or `contractor`, 1100 accepts `customer`. From Day 3 a counterparty code on any journal line (manual
  ones included) must exist in master data of the journal's company with that type (closes the Day 2 promise).
- Rounding residue (CONVENTIONS §6) for sub-ledger journals: when every line is converted separately and the
  functional totals differ while each transaction currency balances, one extra line is added on the account of
  the largest **foreign-currency** line (by functional amount; ties → lowest line number; lead ruling P0 round 1:
  a transaction-0 line is only legal in a foreign currency), side that balances, currency and rate of that line,
  transaction amount 0, functional amount = |residue|, description "Rounding residue (CONVENTIONS §6)". It uses
  the foreign-currency-only revaluation-line exemption. A residue larger than half a minor unit per foreign line
  is not a rounding residue and is refused as `unbalanced`. No bar journal triggers it.
- Manual journals: unchanged (functional currency only). Manual journals may still post to 1100/2100 with a valid
  counterparty; a sub-ledger/control-account lock is a Day 9 control (KNOWN_LIMITATIONS).
- **Document numbers.** Organisation-issued numbers have a fixed format per company prefix (UK, EU, ME):
  `PO-UK-{YYYY}-{NNNN}` (order-date year), `GRN-UK-{YYYY}-{NNNN}`, `PB-UK-{YYYY}-{NNNN}` (payment batch),
  `PAY-UK-{NNNN}` (supplier payment), `INV-UK-{NNNN}` (customer invoice), `RCT-UK-{NNNN}` (receipt),
  `ASG-UK-{YYYY}-{NNN}`, `TS-UK-{YYYY}-{NNNN}`, `SB-UK-{YYYY}-{NNNN}` (self-bill; same digits as its timesheet).
  If the user leaves the number blank the app assigns 1 + the highest number already used in that series and
  company (year-scoped series per year). The user may enter a number (continuing numbering from a previous
  system); it must match the format and be unused. Supplier invoice and credit note numbers are the supplier's own
  (free text ≤ 40, duplicate check on the normalised form: upper case, spaces/hyphens/slashes/dots removed).
- **Party codes** `SUP-{CC}-{X}`, `CUS-{CC}-{X}`, `CON-{CC}-{X}` (CC = 2-letter country, X = 2-12 of A-Z0-9), unique
  group-wide (they are the journal counterparty codes). Parties belong to one company.
- **Due dates**: document date + party payment terms (days); the user may override on supplier invoices. Bar A:
  2026-10-05 + 30 = 2026-11-04; bar C: 2026-10-09 + 30 = 2026-11-08.
- **Approval, GL date, periods**: a document's GL date is its document date (invoice date, credit note date,
  payment date, receipt date). Submit and approve/release check the period is `open` (else 409
  `period_not_open`, document unchanged). Approval timestamps are real time; GL dates are document dates.
- **Purchase orders**: statuses `draft`, `pending_approval`, `approved`, `rejected`, `cancelled`, `closed`.
  Lines carry an account (cost of sales or expense type only), optional project (of the same company), quantity,
  unit (`tonne`, `m3`, `each`, `hour`, `day`, `lot`), unit price. Total = sum of line values. Goods receipts only on
  approved POs; cumulative received ≤ ordered per line. Open (uninvoiced) value per line = line value − value of
  approved invoice lines matched to it.
- **Three-way match** (`match_purchase_order`): per invoice line linked to a PO line, quantity variance =
  invoiced quantity − (received − already invoiced) and price variance = invoice unit price − PO unit price, in
  minor units. Status `matched` (all zero), `variance` (any non-zero; submission refused 422 `match_variance` with
  the per-line detail), `not_required` (no PO). Invoice currency must equal PO currency and supplier must match.
  Tolerances are zero on Day 3 (KNOWN_LIMITATIONS).
- **Supplier invoices**: `invoice_type` `standard` or `self_billed` (generated from a timesheet; counterparty is the
  contractor). Statuses `draft`, `pending_approval`, `approved`, `rejected`, `cancelled`. Settlement is derived:
  open amount = total − approved credit notes − released payments; `payment_status` `unpaid`, `in_batch`,
  `paid`, `credited`. An invoice can be in one live (not rejected/cancelled) batch only.
- **Journals produced** (line order is part of the contract; it reproduces the bar):
  - Supplier invoice (`ap_invoice`), description `Supplier invoice {number}` (self-billed:
    `Approved timesheet {TS} / {SB}`): one Dr line per invoice line (account, project, currency, amount, rate),
    then one Cr 2100 for the total (counterparty, reference = invoice number). Bar A-J1, B-J1.
  - Credit note (`ap_credit_note`), `Supplier credit note {number}`: Dr 2100 (counterparty, reference), Cr the
    credit note's account (project).
  - Supplier payment (`ap_payment`), `Payment {PAY}`: per invoice cleared, Dr 2100 (invoice currency, the invoice
    amount cleared, the invoice rate, its functional carrying amount, counterparty, reference = invoice number);
    per credit note cleared, Cr 2100 likewise; then the realised FX line 7100 in functional currency (Dr loss / Cr
    gain) if non-zero; then Cr 1010 for the functional amount paid (reference = payment number). Bar A-J2, B-J2.
  - Customer invoice (`ar_invoice`), `Invoice {INV}`: Dr 1100 amount due (customer, reference invoice), Dr 1110
    retention if > 0 (customer, header project), then one Cr 4000 per line (project). Bar C-J1.
  - Receipt (`ar_receipt`), `Receipt {RCT}`: Dr 1010 functional amount received (reference receipt number), per
    invoice allocated Cr 1100 (invoice currency, amount allocated, invoice rate, carrying amount, customer,
    reference = invoice number), then 7100 (Cr gain / Dr loss) if non-zero. Bar C-J2.
- **Carrying amount and clearing** (lead ruling, P3 round 1): a document's stored functional carrying amount is
  the net functional amount its posted journal put on the control account (1100, 1110 or 2100), residue line
  included. A payment or receipt clears a document at that carrying amount: the normal control-account line
  (document amount, document rate, converted functional) plus, when the two differ, a "Carrying amount adjustment"
  line on the same control account (document currency, transaction amount 0, document rate, functional = the
  difference). Day 5 revaluation will use the same shape.
- **Realised FX** (`calculate_realised_fx` inside the AP/AR engines, CONVENTIONS §5): liability: carrying cleared −
  functional paid; asset: functional received − carrying cleared. Positive = gain. Carrying amount = the
  document's posted functional amount (no revaluation exists until Day 5; Day 5 changes "carrying amount" to the
  last revalued amount). Settlement rate = `exchange_rates` rate for the payment/receipt date; functional paid =
  `HALF_UP(transaction amount × rate)`. Foreign-currency documents are settled in full (one payment clears the
  whole open amount); partial settlement is allowed only for functional-currency documents (KNOWN_LIMITATIONS).
- **Banking**: payments and receipts go through GL account `1010` in the entity's functional currency (the only
  bank account option on Day 3). Bank accounts, statements and reconciliation are Day 4.
- **Payment batch SoD**: `created_by`, `approved_by`, `released_by` all different (DB CHECKs), and each holds the
  permission in the batch's company. Statuses `draft`, `pending_approval`, `approved`, `released`, `rejected`,
  `cancelled`. A batch holds one payment per counterparty (all that counterparty's selected documents, same
  currency). Release posts every payment journal in one transaction; any failure releases nothing.
- **Timesheets**: one per assignment period, weekly lines (`week_start`, hours). Recorded (as submitted by the
  contractor on `submitted_date`) by a user with `timesheets.record`; approved only by the assignment's named
  approver (who must hold `timesheets.approve` in the company and must not be the recorder). Approval gives approved
  hours per line (0 ≤ approved ≤ submitted); disputed = submitted − approved; a dispute reason (5-500 chars) is
  required when disputed > 0. Status `submitted` → `approved` (none disputed), `partially_approved`, or `rejected`
  (all disputed, reason required). Self-bill: a user with `ap.invoices.prepare`, not the timesheet approver, creates
  the self-billed invoice (approved hours × assignment rate, account 5200, project of the assignment) dated by
  the user (bar: approval date 2026-10-26). One self-bill per timesheet. Hours outside the assignment dates refused.
- **Customer invoices**: statuses as supplier invoices. Lines go to 4000 Contract revenue (only income account in
  the chart) with project. `contract_reference` free text until Day 6 contracts exist. Retention rate 0-20 %.
  If retention > 0, the header project is required (the 1110 line carries it).
- **Receipts**: statuses `draft`, `pending_approval`, `approved` (posted), `rejected`. Allocations sum exactly to the
  receipt amount (unallocated cash on account is not supported on Day 3: an unidentified receipt is Day 4's
  suspense flow). Receipt currency = invoice currency. Recorded by `ar.receipts.record`, approved by a second user
  holding `ar.receipts.approve`.
- **Debtor ageing / statements** are computed on request from approved documents (no snapshot tables; Day 8).
- **Seed** `day03.1`: master data only, **no transactions**, so the ledger stays empty and the bar's starting points
  hold (Day 2 TB from an empty ledger; scenario H's October close containing only bar journals). The bar journeys
  are created through the app. PART 4.1 transaction volumes (1,000 POs, 2,500 supplier invoices, 800 customer
  invoices, 3,000 timesheets) are **not** seeded on Day 3: open decision for the product owner (they must not post into MCUK
  October 2026 or they break scenario H).
- `debtor_ageing`, `customer_statements`, `timesheet_approvals`, `purchase_approvals`, `requisitions`,
  `supplier_contacts`, `customer_contacts`, `contractor_contracts`, `customer_credit_notes` are not built on Day 3
  (computed on request, approval history in `audit_logs`, or no consumer yet). Customer credit notes: KNOWN_LIMITATIONS.
- Frontend: same patterns as the GL (Day 2). One entity at a time; group view asks for an entity. `Me` gains
  `permissions_by_company` and the UI gates per selected entity (closes B2-P4-5).

### Demo actors (MCUK)
| Step | User | Role |
|---|---|---|
| PO prepare / approve | `hannah.doyle` / `james.holloway` | Project Accountant / Finance Manager |
| Goods receipt | `michael.brennan` | Project Manager (LCT) |
| Supplier invoice and self-bill prepare / approve | `sophie.hartley` / `james.holloway` | AP Officer / FM |
| Payment batch create / approve / release | `sophie.hartley` / `richard.ashworth` / `harriet.lowe` | AP Officer / FC / Treasury Analyst |
| Timesheet record / approve | `hannah.doyle` / `michael.brennan` (named approver on ASG-UK-2026-031) | Project Accountant / PM |
| Customer invoice prepare / approve | `emma.whitfield` / `james.holloway` | AR Officer / FM |
| Receipt record / approve | `emma.whitfield` / `richard.ashworth` | AR Officer / FC |

### Permissions added on Day 3 (judged per company, as Day 2)
| code | granted to |
|---|---|
| `ap.read` (suppliers, POs, GRNs, invoices, credit notes, batches) | GROUP_FD, FD, FC, FM, AP_OFFICER, TREASURY_ANALYST, PROJECT_ACCOUNTANT, AUDITOR |
| `ap.suppliers.manage` | FM, AP_OFFICER |
| `procurement.po.prepare` | FM, PROJECT_ACCOUNTANT, AP_OFFICER |
| `procurement.po.approve` | GROUP_FD, FD, FC, FM |
| `procurement.grn.record` | AP_OFFICER, PROJECT_ACCOUNTANT, PROJECT_MANAGER |
| `ap.invoices.prepare` (invoices, credit notes, self-bills) | AP_OFFICER |
| `ap.invoices.approve` | GROUP_FD, FD, FC, FM |
| `ap.payments.prepare` | AP_OFFICER |
| `ap.payments.approve` | FD, FC, FM |
| `ap.payments.release` | GROUP_FD, FD, TREASURY_ANALYST |
| `ar.read` (customers, invoices, receipts, ageing, statements) | GROUP_FD, FD, FC, FM, AR_OFFICER, TREASURY_ANALYST, PROJECT_ACCOUNTANT, AUDITOR |
| `ar.customers.manage` | FM, AR_OFFICER |
| `ar.invoices.prepare` | AR_OFFICER, PROJECT_ACCOUNTANT |
| `ar.invoices.approve` | GROUP_FD, FD, FC, FM |
| `ar.receipts.record` | AR_OFFICER, TREASURY_ANALYST |
| `ar.receipts.approve` | FD, FC, FM |
| `contractors.read` (contractors, assignments, timesheets) | GROUP_FD, FD, FC, FM, AP_OFFICER, PROJECT_ACCOUNTANT, PROJECT_MANAGER, HR_PAYROLL, AUDITOR |
| `contractors.manage` (contractors, assignments) | FM, PROJECT_ACCOUNTANT, HR_PAYROLL |
| `timesheets.record` | PROJECT_ACCOUNTANT, AP_OFFICER |
| `timesheets.approve` | PROJECT_MANAGER, FM |
| `fx.rates.read` | every role except EMPLOYEE and SYS_ADMIN |
PROJECT_MANAGER does not get `ap.read`; recording a goods receipt needs the PO, so PO reads accept `ap.read` OR
`procurement.grn.record`. AUDITOR is read-only. SYS_ADMIN and EMPLOYEE get none.

## Tables (migration 0003)

Builders may add columns or indexes with a reason; may not drop these. All `*_minor` integers; CHECKs where stated.

Ledger (P0): rebuild `journal_headers` (+`source_reference` String(50) NULL; source CHECK above; CHECK `status NOT IN
('approved','posted') OR (approved_by_user_id IS NOT NULL AND approved_by_user_id <> prepared_by_user_id)`; CHECK
`status <> 'posted' OR (posted_by_user_id IS NOT NULL AND posted_at IS NOT NULL)`), `journal_lines` and
`ledger_entries` (counterparty_type adds `contractor`); triggers listed under P0.

Reference: `exchange_rates(id, from_currency FK, to_currency FK, rate_date, rate, rate_type, source,
UNIQUE(from_currency, to_currency, rate_date), CHECK from <> to)`.

Parties: `suppliers(id, company_id FK, code UNIQUE, name, country_code CHAR(2), currency_code FK, payment_terms_days
0-180, supplier_type IN ('materials','subcontractor','plant','services','utilities','other'), is_active, created_at,
updated_at, UNIQUE(company_id, name))`; `customers(id, company_id, code UNIQUE, name, country_code, currency_code,
payment_terms_days, credit_limit_minor NULL >= 0, is_active, ..., UNIQUE(company_id, name))`; `contractors(id,
company_id, code UNIQUE, name, contact_name, engagement_type IN ('limited_company','umbrella','sole_trader'),
currency_code, payment_terms_days, is_active, ...)`; `contractor_assignments(id, company_id, assignment_number
UNIQUE, contractor_id FK, project_id FK, description, start_date, end_date >= start_date, hourly_rate_minor > 0,
currency_code, approver_user_id FK users, status IN ('active','ended'))`.

Procurement/AP: `purchase_orders`, `purchase_order_lines`, `goods_receipts`, `goods_receipt_lines`,
`supplier_invoices` (supplier_id or contractor_id, exactly one; `invoice_type`; `supplier_invoice_number`,
`normalised_number`; UNIQUE(company_id, counterparty_code, normalised_number); `invoice_date`, `due_date`,
`currency_code`, `exchange_rate`, `total_minor`, `functional_total_minor`, `purchase_order_id` NULL, `timesheet_id`
NULL UNIQUE, `match_status`, `match_detail_json`, `possible_duplicate_of_id` NULL, `status`, prepared/approved/
rejected by+at, CHECK approved_by <> prepared_by, `journal_id` NULL UNIQUE), `supplier_invoice_lines` (account,
project, `purchase_order_line_id` NULL, `quantity_centi` NULL, `unit_price_minor` NULL, `amount_minor` > 0,
`functional_amount_minor`), `supplier_credit_notes` (one invoice, amount, rate of its own date, account, project,
reason, status, SoD CHECK, journal_id), `payment_batches` (batch_number, payment_date, bank_account_code '1010',
currency_code, status, created/approved/released by+at, CHECKs approved_by <> created_by, released_by <> created_by,
released_by <> approved_by, totals), `supplier_payments` (batch, payment_number UNIQUE, counterparty
(supplier_id or contractor_id), currency_code, amount_minor, payment_rate, functional_paid_minor,
carrying_amount_minor, realised_fx_minor signed, journal_id NULL UNIQUE), `payment_batch_lines` (payment, invoice or
credit note — exactly one, amount_minor, carrying_minor).

AR: `customer_invoices` (invoice_number UNIQUE, customer, project NULL, contract_reference NULL, invoice_date,
due_date, currency, exchange_rate, gross_minor, retention_rate text, retention_minor, amount_due_minor, CHECK
amount_due = gross − retention, functional_* amounts, status, SoD CHECK, journal_id), `customer_invoice_lines`,
`customer_receipts` (receipt_number UNIQUE, customer, receipt_date, bank_account_code, currency, amount_minor,
payer_reference, receipt_rate, functional_amount_minor, carrying_amount_minor, realised_fx_minor, status, recorded/
approved by+at, SoD CHECK, journal_id), `receipt_allocations` (receipt, customer_invoice, amount_minor > 0,
carrying_minor).

Contractors: `timesheets` (timesheet_number UNIQUE, assignment, period_start, period_end, submitted_date,
hours_submitted_centi, hours_approved_centi NULL, hours_disputed_centi NULL, dispute_reason NULL, status, recorded/
approved by+at, CHECK approved_by <> recorded_by, CHECK approved + disputed = submitted once decided),
`timesheet_lines` (week_start, hours_centi, hours_approved_centi NULL).

## Engines (PART 6; UI-agnostic; DB session in, no HTTP; caller owns the transaction as Day 2)
- `engines/ledger/subledger.py` (P0): `post_subledger_journal(...)`.
- `engines/fx_rates.py` (P1): `rate_for(session, from_ccy, to_ccy, on) -> str`.
- `engines/ap/` (P2): `validate_supplier_invoice()`, `check_duplicate_invoice()`, `match_purchase_order()`,
  `calculate_invoice_balance()`, `prepare_payment_batch()`, `allocate_supplier_payment()` (+ `calculate_realised_fx`),
  PO and GRN workflow, credit notes, batch workflow, numbering helper (shared with AR via `engines/numbering.py`, P1).
- `engines/ar/` (P3): `validate_customer_invoice()`, `calculate_retention()`, `allocate_receipt()`,
  `calculate_debtor_ageing()`, `calculate_outstanding_balance()`, `generate_customer_statement()`.
- `engines/contractors/` (P3): assignment, `record_timesheet()`, `approve_timesheet()`,
  `calculate_approved_payable()`, `create_self_bill()` (calls the AP engine's invoice creation).
Errors: a `DocumentError(code, message, http_status, extra)` per engine package or shared (P1 defines it in
`engines/errors.py`). Every workflow call writes `audit_logs` rows: `entity_type` = document type, `action` =
`{type}.{created|updated|submitted|approved|rejected|released|cancelled|self_billed}`.

## API contract (`/api/v1`; Day 1 error envelope)
Inaccessible company or record → 404 `not_found`; missing permission in that company → 403 `forbidden`; SoD → 403
`segregation_of_duties`; wrong status → 409 `invalid_status`; closed period → 409 `period_not_open`. Every document
response carries `allowed_actions` computed server-side for the caller (status, per-company permission, SoD), and
`journal: {id, journal_number} | null`. Lists filter by `company_id` (required), `status`, `search` (number, party
code or name); ordered newest document date first; `limit`/`offset` with `total` in the response
(`{items, total}`).

| Area | Endpoints |
|---|---|
| Me | `GET /auth/me` adds `permissions_by_company: {"<company_id>": [codes]}` |
| Rates | `GET /exchange-rates?from=&to=&date_from=&date_to=` (fx.rates.read) |
| Suppliers | `GET /suppliers`, `GET /suppliers/{id}` (+ open documents and open balance per currency), `POST /suppliers`, `PUT /suppliers/{id}` |
| Customers | `GET /customers`, `GET /customers/{id}`, `POST`, `PUT`, `GET /customers/{id}/statement?date_from=&date_to=` |
| Contractors | `GET /contractors`, `GET /contractors/{id}`, `POST`, `PUT`; `GET /contractor-assignments`, `GET /contractor-assignments/{id}`, `POST /contractor-assignments`, `PUT /contractor-assignments/{id}` |
| Timesheets | `GET /timesheets`, `GET /timesheets/{id}`, `POST /timesheets`, `POST /timesheets/{id}/approve` `{lines: [{line_id, hours_approved}], dispute_reason?}`, `POST /timesheets/{id}/reject` `{reason}`, `POST /timesheets/{id}/self-bill` `{invoice_date, number?}` → 201 supplier invoice (draft) |
| Purchase orders | `GET /purchase-orders`, `GET /purchase-orders/{id}` (lines with ordered/received/invoiced/open quantity and value), `POST`, `PUT /{id}` (draft), `POST /{id}/submit|approve|reject|cancel`, `POST /{id}/goods-receipts`, `GET /goods-receipts?company_id=&purchase_order_id=` |
| Supplier invoices | `GET /supplier-invoices`, `GET /{id}` (lines, match result, duplicate warning, credit notes, payments, open amount, payment_status), `POST` (exact duplicate → 409 `duplicate_invoice`), `PUT /{id}`, `POST /{id}/submit|approve|reject|cancel` |
| Credit notes | `GET /supplier-credit-notes`, `GET /{id}`, `POST`, `PUT /{id}`, `POST /{id}/submit|approve|reject` |
| Payment batches | `GET /payment-batches/proposal?company_id=&payment_date=&due_by=` (approved unpaid documents, grouped by counterparty, with functional amounts at the payment-date rate and the realised FX each would produce), `GET /payment-batches`, `GET /{id}`, `POST` `{company_id, payment_date, bank_account_code, payments: [{counterparty_code, payment_number?, invoice_ids, credit_note_ids}]}`, `POST /{id}/submit|approve|reject|release|cancel` |
| Customer invoices | `GET /customer-invoices`, `GET /{id}`, `POST`, `PUT /{id}`, `POST /{id}/submit|approve|reject|cancel` |
| Receipts | `GET /customer-receipts`, `GET /{id}`, `POST` `{company_id, customer_code, receipt_date, amount_minor, currency_code, payer_reference, number?, allocations: [{invoice_id, amount_minor}]}`, `PUT /{id}`, `POST /{id}/submit|approve|reject` |
| Ageing | `GET /debtor-ageing?company_id=&as_at=` (per customer and invoice: buckets, outstanding, retention held; totals) |
| Approvals | `GET /approvals?company_id=` items awaiting the caller's decision (POs, invoices, credit notes, batches to approve or release, timesheets, customer invoices, receipts), excluding the caller's own |
| Journals | `JournalSummary` gains `source`, `source_reference`, `source_document: {type, id, number} | null` |

## Frontend contract
- Live destinations: **Accounts Payable** (`/ap`: Invoices, Credit notes, Payment batches, Suppliers, Contractors,
  Timesheets), **Procurement** (`/procurement`: Purchase orders, PO detail with goods receipts), **Accounts
  Receivable** (`/ar`: Invoices, Receipts, Debtor ageing, Customers with statement), and **Approvals** (`/approvals`,
  linked from Finance Home). `?entity=` preserved; group view asks for an entity.
- Document lists: search, status filter, sort, pagination (server `limit/offset`), totals of the visible rows with
  currency stated, status in text, row → detail.
- Supplier invoice entry: supplier picker (shows currency and terms), supplier invoice number, invoice date, due
  date (computed, overridable), currency (supplier's), the synthetic rate for the date shown read-only (or the
  `rate_not_found` message), optional PO; with a PO, its lines are offered with ordered/received/already invoiced and
  a match column; functional equivalent shown; duplicate warning shown before submit.
- Invoice detail: three-way match table (PO qty/price, received, invoiced, variances), approval actions from
  `allowed_actions` with confirmation, journal link, credit notes, payments, open amount, payment status.
- Payment batch: proposal → select documents → optional payment numbers → create; detail shows per payment the
  document amounts, rate, functional paid, carrying, realised FX (gain/loss in words), and who created/approved/
  released; release confirmation names the bank account and total.
- Timesheet approval (mobile-first): weekly lines, approved hours inputs, disputed hours computed, dispute reason
  required when disputed > 0, payable at the rate (approved hours × rate) and disputed value (not payable) shown.
- Customer invoice entry: lines, retention % → retention and amount due live; detail shows gross, retention held,
  amount due, received, outstanding.
- Receipt entry: customer, date, amount, payer reference, allocation table of open invoices (amount due less
  received), "allocated / unallocated" running total; must allocate in full.
- Debtor ageing: as-at date, buckets, retention held column (labelled "not aged: retention held until
  certificate"), totals; customer → statement.
- Money: integer minor units parsed from strings; show currency code/symbol; functional equivalent beside foreign
  amounts; realised FX shows "loss"/"gain" in text, not colour alone.

## Pieces and file ownership
Git: builders run **no state-changing git commands** (no checkout, stash, reset, add, commit). The lead stages
explicit paths only. Never `git add -A` / `git add .`. Load: `pytest -n 3`; one Playwright run at a time
(fixed ports 8100/5174); critics run commands in the foreground.

| Piece | Owner files | Depends on |
|---|---|---|
| P0 Ledger hardening and sub-ledger posting entry point | `backend/migrations/versions/0003_day3_ap_ar_contractors.py` (create; ledger section), `backend/app/models/ledger.py`, `backend/app/engines/ledger/**`, `backend/app/schemas/gl.py` + `backend/app/services/gl.py` (only to expose `source`, `source_reference`), `docs/api/openapi.json` (regenerate), `backend/tests/test_gl_*.py`, `backend/tests/gl_world.py`, migration head pins in Day 1/2 tests, Day 2 seed tests that insert journals directly | none |
| P1 Day 3 schema, rates, numbering, master-data reference check | migration 0003 (append), `backend/app/models/**` (new modules), `backend/app/engines/fx_rates.py`, `backend/app/engines/numbering.py`, `backend/app/engines/errors.py`, `backend/app/engines/ledger/service.py` (counterparty reference check only), `backend/tests/test_d3_schema*.py` | P0 |
| P2 AP and procurement engine | `backend/app/engines/ap/**`, `backend/tests/test_ap_*.py` | P1 |
| P3 AR and contractors engine | `backend/app/engines/ar/**`, `backend/app/engines/contractors/**`, `backend/tests/test_ar_*.py`, `backend/tests/test_contractors_*.py` | P1 (+ P2's invoice creation for self-bills) |
| P4 Seed and data quality | `backend/app/demo_data/**` except Day 1 `access.py` and Day 2 `gl_access.py`/`gl_reference.py` (new `day3_access.py`, `suppliers.py`, `customers.py`, `contractors.py`, `exchange_rates.py`), `backend/tests/test_seed*.py`, `backend/tests/test_data_quality*.py`, `DEMO_DATA_SPECIFICATION.md` | P1 |
| P5 Day 3 API | `backend/app/api/**`, `backend/app/schemas/**`, `backend/app/services/**`, `backend/app/permissions/**`, `backend/app/main.py`, `backend/tests/test_api_*.py` (new `test_api_ap*.py`, `test_api_ar*.py`, `test_api_contractors*.py`, `test_api_d3_bar.py`), `backend/tests/api_factories.py`, `test_api_contract.py` route pin, `docs/api/openapi.json` | P2, P3, P4 |
| P6 Frontend AP, Procurement, contractors, approvals | `frontend/src/**` except `features/ar/**`, `services/arApi.ts`, `types/ar.ts` | contract above |
| P7 Frontend AR | `frontend/src/features/ar/**`, `services/arApi.ts`, `types/ar.ts`, and only the AR entries in `App.tsx` / `navigation.ts` | P6 |
| P8 Integration, e2e, scripts | `frontend/tests/e2e/**`, `frontend/playwright.config.ts`, `scripts/**`, `docs/test-evidence/day-03/**` | P0-P7 |
| P9 Reference docs | `DATABASE_DESIGN.md`, `docs/database/**`, `API_SPECIFICATION.md`, `docs/video-series/video-03-ap-ar-contractors.md`, `VIDEO_EVIDENCE_REGISTER.md` | P0-P7 |

The stage lead owns `README.md`, `PROJECT_STATUS.md`, `KNOWN_LIMITATIONS.md`, `ARCHITECTURE.md`, `CHANGELOG.md`,
`FINANCIAL_RULES.md`, `TEST_STRATEGY.md`, `docs/architecture/**` and `docs/stage-reports/**`.

## P0 detail (Day 2 backlog B2-P1-1..5)
- B2-P1-1: the revaluation exemption (transaction 0, functional > 0) applies only to lines whose currency differs
  from the journal's functional currency; a functional-currency line with transaction 0 fails `zero_amount`.
- B2-P1-2: the two CHECKs above on `journal_headers`; `post()` also asserts an approver ≠ preparer exists.
- B2-P1-3: triggers — (a) INSERT on `journal_headers` only with status `draft`; (b) UPDATE while `pending_approval`
  or `approved` may change only workflow columns (status, approved/posted/rejected by+at, rejection_source,
  rejection_reasons_json, updated_at); (c) status transitions limited to draft→pending_approval|rejected,
  pending_approval→approved|rejected, approved→posted (plus unchanged status); (d) INSERT on `ledger_entries` only
  when the parent journal is `approved` and the entry equals its journal line (same journal, account, company, GL
  date, period, side and functional amount); the engine inserts entries before setting `posted`. Existing Day 2
  immutability triggers kept (recreated after the table rebuild).
- B2-P1-4: `parse_rate` refuses more than 4 dp and rates ≤ 0 (no silent rounding).
- B2-P1-5: a test pins `gl_access.py` grants to the Day 2 plan table.
- Table rebuild in SQLite inside Alembic's transaction: use `PRAGMA defer_foreign_keys = ON` (works inside a
  transaction; `foreign_keys = OFF` does not). Data survives; triggers recreated.
