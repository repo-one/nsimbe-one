# Video 3: AP, AR and contractors

Series: Building a Finance Department in 10 Days. Source brief: `MASTER_BUILD_PROMPT.md` PART 10.2, 10.3, 10.6 and 10.14, PART 9 Day 3, and the frozen bar scenarios A, B and C (`docs/financial-rules/bar/scenario-A.yaml`, `scenario-B.yaml`, `scenario-C.yaml`, v2) with `CONVENTIONS.md` sections 3 to 6.
Target length: 150 seconds (inside the 90 to 150 second target). Language: British English. Everything on screen is real and synthetic: the companies, suppliers, customers, contractors, users and the exchange rates (labelled "synthetic rate" in the application) are fictional demonstration data.

**Status: script only. Nothing has been recorded.** No footage, screenshot or terminal capture for this video exists yet, and no Day 3 browser run has been read or relied on. Every shot below is marked "Not recorded". Screen routes were checked against `frontend/src/app/App.tsx` and the tab labels against `frontend/src/features/{ap,procurement,ar}/*Layout.tsx`: they exist in code. Button and field wording quoted from the screens is from the source and must still be read off the live screen when recording. Backend behaviour, field names and error codes are taken from the code that exists now.

Truthfulness rules for this video (PART 8.3 and 10.3):

- Terminal shots: type the exact command listed and show the real output of that command. Never paste, retype or edit output.
- The three journeys are created on camera through the real screens on a freshly reset database. The seed creates master data only (suppliers, customers, contractors, assignments, the eight synthetic EURGBP rates) and **no transactions**, so there is no pre-built ledger to show. Do not show a pre-built ledger.
- Every figure comes from the bar YAML or from the live screen, never from memory: read the figures off the screen and check them against the YAML before narrating them. They are listed in section 9 with the YAML field they come from.
- Figures and dates are synthetic. Say "synthetic" or show the application's "Synthetic demonstration data" band; the exchange rates are labelled synthetic in the application and in the narration.
- Do not show or imply anything that is not built (section 12): bank reconciliation of the payments (Day 4: the bar's `BT-1005`, `BT-1008` and `BT-1009` bank lines are not matched on Day 3), foreign-exchange revaluation and rate maintenance (Day 5), retention releases (Day 6: only the first invoice with 5% retention held and the receipt are shown), VAT and CIS (out of scope in the bar), customer credit notes, contracts, bank accounts other than 1010, multi-level approval matrices.
- Do not say the app "pays" anyone: it records, approves and releases payments in the ledger. No bank payment is sent.
- Never show the demo password. Set it off camera, or set it on camera with the characters hidden.

## 1. Title

Video 3: AP, AR and contractors. One transaction lifecycle: PO, goods receipt, match, approval, journal, payment.
On-screen title card text: "Building a Finance Department in 10 Days. Day 3: AP, AR and Contractors". Footer on every shot of the application: the app's own "Synthetic demonstration data" band is visible.

## 2. Opening hook (0 to 10 s)

> "Day three: payables, receivables and contractors. A EUR 125,000 steel invoice gets paid, and the exchange rate moves between the invoice and the payment. Where does the 625 pounds go?"

Visual: title card for 2 s, then the payment batch detail showing the realised loss line (cut from shot 15), then the posted payment journal with the 7100 line (cut from shot 17).

## 3. Full narration (about 150 s, about 400 words)

Read at a steady pace. Section timings follow PART 10.2. Figures in square brackets are read off the live screen and checked against the bar YAML before they are narrated.

**Opening hook (0 to 10 s)**

"Day three: payables, receivables and contractors. A hundred and twenty-five thousand euro steel invoice gets paid, and the exchange rate moves between invoice and payment. Where does the six hundred and twenty-five pounds go?"

**Business context (10 to 25 s)**

"A construction company buys steel from Germany, pays a contractor by the hour, and invoices a client who holds back five percent until the works are certified. Three different money flows, and one rule: nothing reaches the ledger until a second person has approved it."

**Engineering explanation (25 to 60 s)**

"Every document is a draft first. The purchase order, the goods receipt and the supplier invoice are matched on quantity and price, and any difference blocks the invoice. Approval by someone other than the preparer posts the journal through the same engine as Day two, so a supplier invoice is just a journal with a source and a document number. A payment batch needs three different people: one creates it, one approves it, a third releases it, and the database itself has CHECK constraints that refuse the same person twice. Payments clear the invoice at the amount it was booked at, and the difference to what the bank actually paid is booked as realised exchange gain or loss. The exchange rates are synthetic. Amounts are whole pence; quantities and hours are whole hundredths. No floating point."

**Working application (60 to 95 s)**

"Purchase order for 200 tonnes at 625 euro. Goods received. The invoice for [EUR 125,000.00] matches with no variance; approved, it posts [108,125.00 pounds] at 0.8650. A payment batch: Sophie creates it, Richard approves it, Harriet releases it. At 0.8700 the bank takes [108,750.00 pounds], and [625.00 pounds] goes to realised exchange loss. The contractor submitted [160 hours]; the approver confirms [140] and disputes [20] with a reason. The self-billed invoice is for the approved hours only: [8,750.00 pounds]. Nothing is booked for the disputed twenty hours. And the client invoice for [500,000.00 pounds] holds back five percent: [25,000.00] goes to retention, [475,000.00] is due, and the receipt clears it."

**Unlimited-budget alternative (95 to 120 s)**

"With an unlimited budget this would be a procure-to-pay and invoice automation suite, for example Coupa, Tipalti or Basware. [Comparison to be sourced before recording, see section 10.]"

**Conclusion (120 to 150 s)**

"What exists today: suppliers, customers and contractors, purchase orders and goods receipts, supplier invoices and credit notes, payment batches with three-person control, customer invoices with retention, receipts, and contractor timesheets with disputed hours, all tested against the frozen figures through the API. Not built yet: bank reconciliation, which is Day four, and foreign-exchange revaluation, Day five. [At time of writing, N backend tests pass: re-read from a fresh run, see `VIDEO_EVIDENCE_REGISTER.md`.]"

Word-count check before recording: read the narration aloud with a timer. Three journeys do not fit in 35 seconds if shown in full: use the cut-downs in section 4 (each journey about 10 seconds of screen), or move the contractor journey to a follow-up clip. If it runs past 150 s, cut the engineering explanation (section 3) first and keep the realised FX line, the disputed hours and the retention line, which are the three bar figures that make the point.

## 4. Shot list

All paths are relative to the repository root `<repo>`. App URLs assume `scripts\dev.ps1` is running (web app `http://127.0.0.1:5173`, API `http://127.0.0.1:8000`). Screen routes are the real routes in `frontend/src/app/App.tsx` (verified in code, not yet seen running). "Evidence needed" says what must be captured from the real system. **Every shot: Not recorded.**

| # | Time | Section | Shot | Grounding (code or plan) | Evidence needed | Status |
|---|---|---|---|---|---|---|
| 1 | 0 to 2 s | Hook | Title card | Text from section 1 | None (text card) | Not recorded |
| 2 | 2 to 10 s | Hook | Split: payment batch detail with the realised loss, and the payment journal with the 7100 line | Cut from shots 15 and 17 | Footage from shots 15 and 17 | Not recorded |
| 3 | 10 to 20 s | Context | Explainer card: three flows (supplier in euro, contractor by the hour, customer with retention) and the rule "no posting without a second person" | Drawn from the bar scenarios A, B, C; label it "illustration" | Slide made for the video | Not recorded |
| 4 | 20 to 25 s | Context | The master data on screen: supplier Rheinstahl (EUR, 30 days), contractor Okafor, customer Thameside | Routes `/ap/suppliers`, `/ap/contractors`, `/ar/customers`; seed `backend/app/demo_data/suppliers.py`, `contractors.py`, `customers.py` (bar parties SUP-DE-RHEIN, CON-UK-OKAFOR, CUS-UK-THAMES) | Screen recording of the three records | Not recorded |
| 5 | 25 to 33 s | Engineering | Code: the three-way match | `backend/app/engines/ap/invoices.py`: `match_purchase_order` (quantity and price variance in minor units; `match_variance` blocks submission) | Screen recording of the function, lines highlighted | Not recorded |
| 6 | 33 to 41 s | Engineering | Code: approval posts through the ledger engine | `backend/app/engines/ap/invoices.py` `approve_invoice` (Dr per line, Cr 2100; `post_journal`); `backend/app/engines/ledger/subledger.py` `post_subledger_journal` | Screen recording of the two functions | Not recorded |
| 7 | 41 to 49 s | Engineering | Code: realised exchange gain or loss | `backend/app/engines/ap/payments.py` `calculate_realised_fx` and `_journal_lines` (carrying amount cleared less functional paid; 7100 line) | Screen recording | Not recorded |
| 8 | 49 to 56 s | Engineering | Database: three people, three CHECKs | `backend/migrations/versions/0003_day3_ap_ar_contractors.py`: `ck_payment_batches_approver_not_creator`, `ck_payment_batches_releaser_not_creator`, `ck_payment_batches_releaser_not_approver`; `docs/database/data-dictionary.md` section `payment_batches` | Screen recording of the migration lines | Not recorded |
| 9 | 56 to 60 s | Engineering | Architecture and ERD: the Day 3 tables | `docs/database/erd.md` (Day 3 diagrams, rendered) | Rendered diagram on screen | Not recorded |
| 10 | 60 to 62 s | Working app | Terminal: fresh database | Command `.\scripts\reset-db.ps1` with `NSIMBE_DEMO_PASSWORD` already set; show the real output (migration head `0003_day3_ap_ar_contractors`, seed counts including 180 suppliers, 35 customers, 120 contractors, ledger empty). Cut to the summary lines; do not speed up. | Real terminal output | Not recorded |
| 11 | 62 to 66 s | Working app | As `hannah.doyle` (Project Accountant, MCUK): new purchase order PO-UK-2026-0412 to Rheinstahl, order date 2026-09-28, 200.00 tonne at EUR 625.00; submit. As `james.holloway` (Finance Manager): approve | `/procurement/purchase-orders`, `/procurement/purchase-orders/new`, `/procurement/purchase-orders/:id`; `POST /api/v1/purchase-orders`, `/submit`, `/approve` (`procurement.po.prepare`, `procurement.po.approve`); the preparer cannot approve (403 `segregation_of_duties`) | Screen recording; figures read off screen | Not recorded |
| 12 | 66 to 69 s | Working app | As `michael.brennan` (Project Manager, LCT): record goods receipt GRN-UK-2026-0791, 2026-10-02, 200.00 tonne | PO detail `/procurement/purchase-orders/:id` (button "Record goods receipt"); `POST /api/v1/purchase-orders/{id}/goods-receipts` (`procurement.grn.record`) | Screen recording | Not recorded |
| 13 | 69 to 75 s | Working app | As `sophie.hartley` (AP Officer): supplier invoice RB-2026-88213, 2026-10-05, 200.00 tonne at EUR 625.00, linked to the PO; the screen shows the synthetic rate 0.8650, the GBP equivalent, due date 2026-11-04 and the match table with zero variances; submit. As `james.holloway`: approve | `/ap/invoices/new`, `/ap/invoices/:id` (buttons "Submit for approval", "Approve and post"); `POST /api/v1/supplier-invoices`, `/submit`, `/approve`; `GET /api/v1/exchange-rates` | Screen recording; EUR 125,000.00, rate 0.8650 and GBP 108,125.00 read off the screen | Not recorded |
| 14 | 75 to 79 s | Working app | The invoice journal (number of the form `AP-UK-2026-10-NNNN`; read it off the screen): Dr 5100 EUR 125,000.00 project LCT; Cr 2100 supplier SUP-DE-RHEIN; GL date 2026-10-05; the PO's open commitment is now zero | Invoice detail journal link; `GET /api/v1/journals/{id}` (`source` `ap_invoice`, `source_document`); bar A-J1 | Screen recording; journal number read off the screen, not assumed | Not recorded |
| 15 | 79 to 87 s | Working app | Payment batch dated 2026-10-26: as `sophie.hartley` the proposal shows rate 0.8700, GBP 108,750.00 and a realised loss of 625.00 in words; create and submit; as `richard.ashworth` approve; as `harriet.lowe` release | `/ap/payment-batches/new`, `/ap/payment-batches/:id` (button "Release payments"); `GET /api/v1/payment-batches/proposal`, `POST /api/v1/payment-batches`, `/submit`, `/approve`, `/release`; PAY-UK-3310 | Screen recording of the three users in turn | Not recorded |
| 16 | 87 to 89 s | Working app | The creator cannot approve their own batch: the action is absent for `sophie.hartley` (`allowed_actions`) | `allowed_actions` on the batch; 403 `segregation_of_duties` | Screen recording | Not recorded |
| 17 | 89 to 92 s | Working app | The payment journal for PAY-UK-3310: Dr 2100 EUR 125,000.00 at 0.8650; Dr 7100 625.00 (62500 minor units); Cr 1010 108,750.00; supplier balance zero | Journal detail; bar A-J2 and figures `realised_fx_minor` -62500, `supplier_balance_after_payment_minor` 0 | Screen recording; figures read off the screen | Not recorded |
| 18 | 92 to 100 s | Working app | Contractor Okafor: timesheet TS-UK-2026-0457 recorded by `hannah.doyle` (160.00 h over four weeks); as `michael.brennan` approve with 140.00 h and the dispute reason; the screen shows payable 8,750.00 and disputed value 1,250.00 not payable | `/ap/timesheets/new`, `/ap/timesheets/:id` (button "Approve timesheet"), mobile layout designed for approval; `POST /api/v1/timesheets`, `/approve` (named approver of ASG-UK-2026-031); status "partially approved" | Screen recording; hours and values read off the screen | Not recorded |
| 19 | 100 to 106 s | Working app | Self-bill SB-UK-2026-0457 dated 2026-10-26 by `sophie.hartley` for the approved hours only; `james.holloway` approves; journal Dr 5200 8,750.00 project LCT, Cr 2100 contractor CON-UK-OKAFOR. Nothing for the 20 disputed hours | `POST /api/v1/timesheets/{id}/self-bill`, then invoice `/submit`, `/approve`; bar B-J1; figure `submitted_value_not_posted_minor` 1000000 vs `approved_hours_payable_minor` 875000 | Screen recording; ledger 5200 for LCT shows 8,750.00 only | Not recorded |
| 20 | 106 to 112 s | Working app | Customer invoice INV-UK-1195 to Thameside dated 2026-10-09: 500,000.00 on project TIU, retention 5%: the screen shows retention 25,000.00, amount due 475,000.00, due 2026-11-08; `emma.whitfield` submits, `james.holloway` approves | `/ar/invoices/new`, `/ar/invoices/:id`; `POST /api/v1/customer-invoices`, `/submit`, `/approve`; bar C-J1 | Screen recording; figures read off the screen | Not recorded |
| 21 | 112 to 117 s | Working app | Receipt of 475,000.00 on 2026-10-30, payer reference "THAMESIDE PROPERTY APP 7", allocated to INV-UK-1195 by `emma.whitfield`; `richard.ashworth` approves; trade debtor for the invoice is zero and retention held reads 25,000.00 | `/ar/receipts/new`, `/ar/receipts/:id`; `POST /api/v1/customer-receipts`, `/submit`, `/approve`; bar C-J2; figures `trade_debtor_inv_uk_1195_after_receipt_minor` 0, `retention_held_2026_10_31_minor` 2500000 | Screen recording; debtor ageing "not aged: retention held" if shown | Not recorded |
| 22 | 117 to 120 s | Working app | The approval queue: what each person may still decide, never their own documents | `/approvals`; `GET /api/v1/approvals` | Screen recording (optional, cut if over time) | Not recorded |
| 23 | 120 to 135 s | Enterprise | Static slide, no application footage | Text from section 10 below, **after sourcing** | Slide made for the video; no prices; no product screenshots | Not recorded |
| 24 | 135 to 140 s | Conclusion | Terminal: backend test run | Command `cd backend; .venv\Scripts\python -m pytest -n 6 -q -p no:warnings`; show the real output, cut to the final summary line. Do not speed up. | Real terminal output | Not recorded |
| 25 | 140 to 148 s | Conclusion | Test evidence and the "not built yet" list | `docs/test-evidence/day-03/` (written by piece P8; verify it exists and read figures from it); `KNOWN_LIMITATIONS.md` Day 3 entries | The evidence files themselves, if they exist at recording time | Not recorded |
| 26 | 148 to 150 s | Conclusion | End card | "Next: Day 4, bank reconciliation" | None (text card) | Not recorded |

Timings are a starting plan; the nine on-camera steps for Hannah, James, Michael, Sophie, Richard, Harriet and Emma will not fit in 60 seconds unless each is a hard cut. Record each step as a separate clip and edit.

## 5. Screen recording instructions

- Resolution 1920x1080, browser Microsoft Edge, zoom 100 percent, bookmarks and extensions hidden. Terminal: PowerShell, large font, about 100 columns, working directory the repository root, screen cleared before each command.
- Environment before recording (off camera): `.\scripts\setup.ps1` already run; the demo date is the default 2026-11-16 (`NSIMBE_DEMO_DATE` unset), so October and November 2026 are open periods (the bar's October documents must be dated in an open period); `NSIMBE_DEMO_PASSWORD` set to a 12+ character value that is not displayed.
- Shot 10 recreates the database on camera. The ledger must be empty before shot 11, otherwise journal numbers will not start at 0001 and the figures will not be the bar's. If a rehearsal has posted documents, run `.\scripts\reset-db.ps1` again (it deletes every row, including posted journals, and restores all triggers; see `DATABASE_DESIGN.md` section 5).
- Start `.\scripts\dev.ps1` before shot 11 and wait until `http://127.0.0.1:8000/api/v1/health` responds.
- Seven people are involved: `hannah.doyle`, `james.holloway`, `michael.brennan`, `sophie.hartley`, `richard.ashworth`, `harriet.lowe`, `emma.whitfield` (all MCUK). Use separate browser profiles or private windows for as many as practical and pre-position the sign-ins so the switches are quick and visible. Sign-in shows the username only; crop or pause when typing the password.
- Enter the bar's document identifiers and dates exactly as in the YAML (PO-UK-2026-0412, GRN-UK-2026-0791, RB-2026-88213, PAY-UK-3310, ASG-UK-2026-031, TS-UK-2026-0457, SB-UK-2026-0457, INV-UK-1195). The application assigns the numbers it issues itself (batch number, payment number, journal numbers); the bar's `PAY-UK-3310` can be entered as the payment number when creating the batch. Do not assume the journal numbers: read them off the screen.
- The scenarios carry GL dates in October 2026 and some on the 30th and 26th, so each document must be created with the bar's document date; approval timestamps are real time and need not match the bar's approval dates.
- Do not run `npm run e2e` while recording: it uses its own ports and a temporary database and is slow and noisy. Use committed evidence instead.
- Type amounts as £ or EUR text in the form; the app parses them to whole minor units. Do not paste figures from this file into any field before reading them against the bar.

## 6. Code footage

Show each file for 4 to 6 seconds with the relevant lines highlighted. Do not scroll quickly.

| Shot | File | What to highlight |
|---|---|---|
| 5 | `backend/app/engines/ap/invoices.py` | `match_purchase_order` and `_check_match` raising `match_variance` |
| 6 | `backend/app/engines/ap/invoices.py`, `backend/app/engines/ledger/subledger.py` | `approve_invoice` building the journal lines and calling `post_journal`; `post_subledger_journal` (validates, numbers, posts inside the caller's transaction) |
| 7 | `backend/app/engines/ap/payments.py` | `calculate_realised_fx`; the 7100 line in `_journal_lines` |
| 8 | `backend/migrations/versions/0003_day3_ap_ar_contractors.py` | the three `ck_payment_batches_*` CHECK lines |
| optional | `backend/app/engines/contractors/timesheets.py` | `approve_timesheet`: approved plus disputed equals submitted; reason required |
| optional | `backend/app/engines/ar/invoices.py` | `calculate_retention` (HALF_UP) and the journal order Dr 1100, Dr 1110, Cr 4000 |
| optional | `backend/app/api/payables.py`, `backend/app/services/payables.py` | `batch_actions` (which button each person is offered) |

## 7. Database footage

- Create: `.\scripts\reset-db.ps1` (shot 10). Show the real output.
- Revision: `cd backend; .venv\Scripts\alembic current` should print `0003_day3_ap_ar_contractors (head)`. Not run for this script; run it once off camera.
- Schema: `docs/database/erd.md` (Day 3 diagrams) and, briefly, `docs/database/data-dictionary.md` ("payment_batches" and "Day 3 triggers: document integrity").
- Records after the demonstration (optional, not rehearsed; run it once off camera and drop the shot if it fails). From `backend/`, read-only, against the demonstration database with `?mode=ro`:
  `.venv\Scripts\python -c "import sqlite3; c=sqlite3.connect('file:../data/db/nsimbe.sqlite3?mode=ro', uri=True); print(c.execute('select source, source_reference, journal_number, status from journal_headers order by id').fetchall())"`
  Expected shape (not recorded output): one posted journal per posted document with `source` in `ap_invoice`, `ap_payment`, `ar_invoice`, `ar_receipt`. Show only what the command really prints.
- Immutability and the three-person rule, optional: `backend/tests/test_d3_schema.py::test_payment_batch_segregation_of_duties_is_a_database_check`. If filming it, run that test and show the real output. Do not attempt an UPDATE on the demonstration database on camera unless it has been rehearsed on a copy.

## 8. Working demonstration (script for shots 10 to 22)

Starting state: freshly reset database, `dev.ps1` running. Document dates are the bar's, entered by the user.

1. **Supplier journey (scenario A).** `hannah.doyle` creates PO-UK-2026-0412 to SUP-DE-RHEIN (EUR, 30 days), order date 2026-09-28, 200.00 tonne at EUR 625.00 for project LCT, and submits it. `james.holloway` approves it (the PO shows EUR 125,000.00, status approved). `michael.brennan` records GRN-UK-2026-0791, 2026-10-02, 200.00 tonne: received 200.00, open (uninvoiced) EUR 125,000.00.
2. `sophie.hartley` enters invoice RB-2026-88213 dated 2026-10-05 against the PO: the screen shows the synthetic rate 0.8650 and the GBP equivalent, the due date 2026-11-04 (30 days), and a match table with quantity and price variance both zero. Submit. `james.holloway` approves: the journal posts (Dr 5100 for LCT, Cr 2100 for the supplier, EUR 125,000.00 at 0.8650, GBP 108,125.00). The PO's open commitment is now zero.
3. Payment: `sophie.hartley` opens Payment batches, chooses 2026-10-26 and the proposal (set "due by" and select documents so that only the Rheinstahl invoice is paid in this batch) lists the invoice with the rate 0.8700, GBP 108,750.00 and a realised loss of GBP 625.00. She creates the batch (payment number PAY-UK-3310) and submits it. `richard.ashworth` approves. `harriet.lowe` releases: the payment journal posts (Dr 2100 EUR 125,000.00 at 0.8650, Dr 7100 625.00, Cr 1010 108,750.00). The supplier balance is zero in EUR and in GBP. Show that Sophie is not offered Approve or Release on her own batch.
4. **Contractor journey (scenario B).** `hannah.doyle` records TS-UK-2026-0457 for ASG-UK-2026-031 (CON-UK-OKAFOR, project LCT, GBP 62.50 an hour): four weekly lines, 160.00 h in total. `michael.brennan`, the named approver, approves with 140.00 h and the reason "20 hours in week of 2026-10-12 not supported by site sign-in records". The screen shows approved 140.00, disputed 20.00, payable 8,750.00, disputed value 1,250.00 not payable, status partially approved. `sophie.hartley` creates the self-bill SB-UK-2026-0457 dated 2026-10-26 for the approved hours; `james.holloway` approves; the journal posts Dr 5200 (LCT) and Cr 2100 for CON-UK-OKAFOR, GBP 8,750.00. Nothing is booked for the 20 disputed hours. The payment PAY-UK-3312 on 2026-10-30 goes through a second batch with the same three people; the contractor balance is zero afterwards.
5. **Customer journey (scenario C).** `emma.whitfield` creates INV-UK-1195 to CUS-UK-THAMES dated 2026-10-09, one line of 500,000.00 on project TIU, retention 5%, and submits. The screen shows retention 25,000.00, amount due 475,000.00, due date 2026-11-08. `james.holloway` approves: Dr 1100 475,000.00, Dr 1110 25,000.00, Cr 4000 500,000.00. `emma.whitfield` records the receipt of 475,000.00 dated 2026-10-30 (payer reference "THAMESIDE PROPERTY APP 7"), allocates it to INV-UK-1195 and submits; `richard.ashworth` approves. The invoice is settled; retention held reads 25,000.00 at 2026-10-31. Do not show retention releases: they are Day 6.
6. Optional: the approval queue for each user, and debtor ageing as at 2026-10-31 with the retention column labelled "not aged".

Counts and figures shown on screen come from the live app and the bar (`scenario-A.yaml`, `scenario-B.yaml`, `scenario-C.yaml`), not from this file.

## 9. Technical explanation (for the voice-over and on-screen captions)

Figures, with the bar field each comes from (read the live screen against the YAML before narrating; both must agree):

| Figure (synthetic) | Value | Bar source |
|---|---|---|
| Supplier invoice | EUR 125,000.00 | scenario A `figures.invoice_amount_eur_minor` 12500000 |
| At the invoice date rate 0.8650 | GBP 108,125.00 | `invoice_gbp_at_0_8650_minor` 10812500 |
| Paid at the bank rate 0.8700 | GBP 108,750.00 | `gbp_paid_at_0_8700_minor` 10875000 |
| Realised exchange result | loss of GBP 625.00 | `realised_fx_minor` -62500 |
| Open PO commitment after the invoice | EUR 0.00 | `open_po_commitment_after_invoice_eur_minor` 0 |
| Supplier balance after payment | 0 | `supplier_balance_after_payment_minor` 0 |
| Contractor hours submitted, approved, disputed | 160.00, 140.00, 20.00 | scenario B `figures.hours_*` |
| Approved hours payable | GBP 8,750.00 | `approved_hours_payable_minor` 875000 |
| Submitted value not posted | GBP 10,000.00 | `submitted_value_not_posted_minor` 1000000 |
| Disputed value not posted | GBP 1,250.00 | `disputed_value_not_posted_minor` 125000 |
| Customer invoice, gross | GBP 500,000.00 | scenario C `figures.amount_invoiced_gross_minor` 50000000 |
| Retention at 5% | GBP 25,000.00 | `retention_5pct_minor` 2500000 |
| Amount due | GBP 475,000.00 | `amount_due_inv_uk_1195_minor` 47500000 |
| Retention held at 2026-10-31 | GBP 25,000.00 | `retention_held_2026_10_31_minor` 2500000 |

- **One lifecycle, one ledger:** a document is a draft, is submitted, is approved by a second user, and only then posts a journal through the same engine as Day 2 (`post_subledger_journal`): validated by `validate_journal()`, numbered `AP-...` or `AR-...`, and traceable both ways (the document holds the journal id; the journal holds the source and the document number).
- **Three-way match:** purchase order, goods receipt and invoice agree on quantity and price. Variances are computed in minor units, and any non-zero variance refuses submission (422 `match_variance`) with the detail. Tolerances are zero on Day 3.
- **Duplicate check:** the same supplier and the same normalised invoice number are refused; the same supplier, amount and date is flagged as a possible duplicate.
- **Segregation of duties, in three layers:** the engine refuses (`segregation_of_duties`), the API returns 403 and hides the action (`allowed_actions`), and the database has CHECK constraints (the approver differs from the preparer; the creator, approver and releaser of a payment batch are three different users). Limits to state if asked: the database does not check that a timesheet approver is the named approver, or that each user holds the permission; those are the engine and the API.
- **Realised exchange result:** a payment clears the invoice at the amount it was booked at (the carrying amount), and the difference between that and the functional amount actually paid goes to account 7100, as a loss when more is paid. The rates in this demonstration are synthetic and entered for the bar; there is no live rate feed and no revaluation until Day 5.
- **Contractors and disputed hours:** hours are stored as integer hundredths. The approver, named on the assignment and not the person who recorded the timesheet, approves hours per week. The self-billed invoice is generated for approved hours at the assignment rate and cannot contain anything else (the engine refuses a different quantity or rate). Disputed hours have no liability, no accrual and no payment.
- **Retention:** retention is calculated per invoice, HALF_UP to the penny, and posted to a separate receivable (1110) so it is not mixed with trade debtors (1100) and is not aged.
- **Why integers:** pence and cents are whole numbers; rates are 4 dp text converted with `Decimal`; HALF_UP rounding on the absolute value. No floating point is accepted anywhere in the money path.
- **Limits to state if asked:** bank statements and reconciliation (Day 4); revaluation and rate maintenance (Day 5); retention releases (Day 6, and contracts); VAT and CIS (out of scope in the bar); customer credit notes and contacts; approval matrices; foreign-currency documents are settled in full by one payment or receipt. There is no backup procedure (`DATABASE_DESIGN.md` section 7). The seed has master data only: the PART 4.1 transaction volumes are not loaded.

## 10. Enterprise alternative

Comparison required by PART 9 Day 3: Coupa, Tipalti and Basware. No prices. **Everything on this slide is unsourced.** This script deliberately makes no statement about how any of the three products is built, which features or versions it has, what it costs, how it performs or how many customers it has, because none of it has been checked against current public vendor documentation.

Candidate slide content, as general categories of what an enterprise procure-to-pay or invoice-automation suite typically adds to a build like this (these are not claims about Coupa, Tipalti or Basware, and must not be presented as such):

- Invoice capture from documents and e-invoicing networks, in place of typed entry.
- Configurable, multi-level approval workflows and delegation, in place of one approver and one rule.
- Supplier onboarding, payment execution and bank connectivity, in place of recording a release in the ledger.
- Tax handling and audit controls beyond a synthetic demonstration.

Closing line for this section: the core is what carries over: a match before the invoice posts, approvals by a second person, a payment that needs three, and journals that trace back to their documents.

**Before recording: for each vendor, check every line of this slide against that vendor's current public documentation, and delete any line, or any vendor, that cannot be sourced. If none can be sourced, cut the section and use the time elsewhere.** Do not show product logos or screenshots without checking the vendors' usage terms. Nothing on this slide has been checked yet.

## 11. Closing (120 to 150 s)

Narration as in section 3. Final on-screen text: "Day 3 complete: suppliers, purchase orders, invoices, three-person payments, contractors and customer receipts. Not built yet: bank reconciliation, FX revaluation, retention releases." Then: "Day 4: bank reconciliation".

## 12. Required completed features

Required by PART 10.6 and PART 9 Day 3, all to be demonstrated from the real system (status of each is tracked in `VIDEO_EVIDENCE_REGISTER.md`):

- Supplier records.
- Purchase order with approval, and goods receipt.
- Supplier invoice with three-way match, duplicate check and approval posting a journal.
- Payment batch with creator, approver and releaser all different, and realised FX on a foreign-currency invoice.
- Customer invoice with retention, and customer receipt allocated to the invoice.
- Contractor timesheet with approved and disputed hours, and a self-billed invoice for approved hours only.
- The connected transaction lifecycle explained in plain terms.

Not required and not to be shown or implied: bank statement matching (the bar's `BT-1005`, `BT-1008`, `BT-1009`), FX revaluation or rate maintenance, retention releases, VAT or CIS, customer credit notes, contracts, any claim that a payment was sent to a bank, and any claim that the database is backed up or recoverable.

## 13. Evidence checklist

Tick each item only after the footage has been shot from the real system. Nothing is ticked at the time of writing. Verification status for each item is tracked in `VIDEO_EVIDENCE_REGISTER.md`.

- [ ] `.\scripts\reset-db.ps1` real output on screen (head `0003_day3_ap_ar_contractors`, ledger empty).
- [ ] Master data on screen: Rheinstahl (EUR), Okafor, Thameside.
- [ ] PO-UK-2026-0412 prepared by `hannah.doyle`, approved by `james.holloway`; GRN-UK-2026-0791 recorded by `michael.brennan`.
- [ ] Invoice RB-2026-88213: synthetic rate 0.8650, due 2026-11-04, match with zero variances, approved by a second user, journal posted.
- [ ] Payment batch: proposal shows 0.8700, GBP 108,750.00 and the loss of 625.00; created by `sophie.hartley`, approved by `richard.ashworth`, released by `harriet.lowe`; the creator is not offered Approve or Release.
- [ ] Payment journal with the 7100 line; supplier balance zero.
- [ ] Timesheet TS-UK-2026-0457: 160.00 submitted, 140.00 approved, 20.00 disputed with the reason; payable 8,750.00.
- [ ] Self-bill SB-UK-2026-0457 for approved hours only; journal 5200 / 2100; nothing for the disputed hours.
- [ ] Invoice INV-UK-1195: retention 25,000.00, amount due 475,000.00, due 2026-11-08; receipt 475,000.00; retention held 25,000.00.
- [ ] Code shown: `invoices.py` (match, approval), `payments.py` (realised FX), the Day 3 migration CHECKs.
- [ ] ERD from `docs/database/erd.md` showing the Day 3 tables.
- [ ] Test summary lines from a real run, or from `docs/test-evidence/day-03/`, labelled "at time of writing".
- [ ] Enterprise slide: every line sourced from current public vendor documentation for Coupa, Tipalti and Basware, or cut; no prices; no logos without permission.
- [ ] Every figure on screen read against the bar YAML; every rate labelled synthetic.
- [ ] No password, token or cookie visible in any shot.
- [ ] No statement that bank reconciliation, FX revaluation or retention release exists.
