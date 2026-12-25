# Day 3 backlog (non-blocking findings)

Non-blocking critic findings, logged under GAUNTLET LIMITS rule 5. They did not earn a round.

## Day 2 backlog closed by P0
B2-P1-1 (revaluation exemption only for foreign-currency lines), B2-P1-2 (approver required and different once
approved/posted: CHECKs + engine assert), B2-P1-3 (header insert only as draft; pending/approved headers change only
workflow columns; legal status transitions only; ledger entry insert only for an approved journal and equal to its
line), B2-P1-4 (`parse_rate` refuses > 4 dp and <= 0), B2-P1-5 (gl_access grants pinned to the Day 2 plan table).

## P0 Ledger hardening (round 1 critic)
- B3-P0-1 Trigger (d) ties a ledger entry to its line by journal, account, company, GL date, period, side and
  functional amount, but not currency, transaction amount, project, cost centre or counterparty (raw SQL only).
- B3-P0-2 The database does not check that a journal balances or has lines before `posted`; the engine does
  (`validate_journal`). A raw-SQL actor writing draft lines could walk a journal through the legal states.

## P1 Day 3 schema (round 1 critic)
- B3-P1-1 Documents and payment batches have no status-transition triggers: raw SQL can move a draft batch straight
  to `released` (three-user CHECKs still hold), an approved batch back to `draft`, or an invoice from `rejected` or
  `draft` to `approved`. The engines own the transitions; frozen-after-approval and SoD rules hold in the database.
- B3-P1-2 `validate_number` compares numbers as strings, so a zero-padded variant (`PO-UK-2026-00412` beside
  `PO-UK-2026-0412`, `ASG-UK-2026-0031`) is accepted as a different number. `next_number` uses the integer, so
  automatic numbering is unaffected. Compare by integer within the series.

## P3 AR and contractors engine (round 1 critic)
- B3-P3-1 A rejected or cancelled self-bill blocks its timesheet for good (`supplier_invoices.timesheet_id` is
  UNIQUE and the engine counts any invoice). The approved hours then have no route to a payable.
- B3-P3-2 Engines do not check role permissions (the API does); `submitted_date` is not checked against the
  timesheet period end; a `bool` passed as an invoice id is treated as 1.

## P2 AP and procurement engine (round 1 critic)
- B3-P2-1 Zero-tolerance matching blocks partial invoicing: with 200 t ordered and received, an invoice for 100 t
  fails `match_variance` (negative quantity variance). Tolerances and partial invoicing are later work.
- B3-P2-2 `reject_payment_batch` has no actor SoD check (the creator may reject their own batch); a rejected or
  cancelled supplier invoice number cannot be reused (`number_in_use` / unique key); a credit note or approval is
  refused while the invoice sits in a live batch (`invoice_in_batch`).
- B3-P2-3 `post_subledger_journal`: a caller line set that is out of balance by up to half a minor unit per foreign
  line is silently "fixed" by the residue line; transaction-0 foreign-currency lines are accepted on any account
  (today's callers are the AP/AR engines, which balance by construction and use control accounts only).
- B3-P3-3 Hours text accepts non-ASCII digits ("١٠", "１０" → 10.00) and surrounding whitespace; use `[0-9]`. The
  Cr branch of the receipt carrying-adjustment line is exercised by the critic's probe but not asserted by its own
  test.

## P4 Seed and data quality (round 1 critic)
- B3-P4-1 The data-quality tests build documents and journals by hand; no test drives the real AP/AR engines
  through a residue case (carrying adjustment lines) and asserts every sub-ledger check PASSES. The round 1 critic's
  probe did this and found no false FAIL; add it as a regression test.
- B3-P4-2 "General ledger starts empty", "Record counts against plan" and "Exchange rates equal the bar" are
  seed-time checks: they report FAIL on a database that has been used (posted journals, extra rates).

## P5 Day 3 API (round 1 critic)
- B3-P5-1 Customer search on customer invoices and receipts also matches `customer_id` digits (`like()` on an integer
  column; SQLAlchemy warns). Search number, code and name only.
- B3-P5-2 `allowed_actions` offers `cancel` on a PO with receipts or invoices (server: 409 `po_in_use`) and
  `record_goods_receipt` on a fully received PO.
- B3-P5-3 An assignment's named approver can be changed while a timesheet awaits decision (the rate change is
  blocked in that state; the approver change should be too). `unknown_approver` vs `approver_lacks_permission`
  reveals whether a username exists to a contractors manager.
- B3-P5-4 Request field names differ from the plan's prose (`hours_approved_centi`, `contractor_code`,
  `approver_username`); `docs/api/openapi.json` is the contract.

## P6 Frontend AP, Procurement, contractors, approvals (round 1 critic)
- B3-P6-1 An `offset` past `total` shows "Showing 51 to 50 of 10" with an empty table; no client check for the
  53-line timesheet maximum; pickers load at most 200 suppliers/contractors/assignments and silently truncate.
- B3-P6-2 Lists sort within the loaded page only (the API has no sort parameter; the caption says so). The JS bundle
  is one 555 kB chunk.

## P7 Frontend AR (round 1 critic)
- B3-P7-1 Editing a draft receipt silently drops allocations to invoices no longer open (only the generic "not
  allocated" error shows); customer/project pickers load at most 200 rows; AR forms gate on the write permission
  only (every seeded role holding it also holds `ar.read`). `ArRate.tsx` duplicates P6's private rate component.
- B3-P7-2 Synchronous live-region reads after an unrelated await remain in `ArLists.test.tsx:174` and
  `ArDocuments.test.tsx:142/348/637` (the pattern that flaked elsewhere; none has failed yet).

## P8 Integration, e2e (round 1 builder findings)
- B3-P8-1 The euro symbol shows as `€` for users who can see a euro entity and as `EUR ` for others (format derived
  from the user's visible companies).
- B3-P8-2 e2e files are linted but not type-checked by any tsconfig (B-P5-8 carried); the Day 2 ordering guard checks
  "a posted manual journal exists" rather than the Day 2 journey specifically; B's "no disputed value journal"
  check matches by amount; `evidence-reporter.ts` comment still says day-01; `versions.ps1` does not print the
  Alembic head or seed version.
- B3-P6-3 Payment batch/payment number server errors show in the summary but not on their field; invoice links on
  the contractor and timesheet pages are shown to users without `ap.read` (they land on the restricted page); the
  PO edit form does not offer the number (create does).
- B3-P8-3 e2e precision: the EUR 2100 net loop has no own line-count guard (the API entries check covers it); the
  1110 closing balance uses `toContainText`; the retention line is found by account prefix; `15-d3-screens` takes
  the first batch/receipt rather than a bar identifier.
