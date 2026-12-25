# Day 3 stage report — AP, AR and contractors

Stage lead: Opus 5.5. Date: 2026-11-17. Bar: frozen **v2** (unchanged).
Plan and contract: `docs/architecture/day-03-plan.md`. Round log: `docs/stage-reports/day-03-rounds.md`.
Backlog: `docs/stage-reports/day-03-backlog.md`.

## Gate: PASSED (2026-11-17)

PART 14.3 stage 3, "AP, AR and contractor workflows work", and the 0A.4 conditions:
- Every piece stopped under gauntlet rule 2 (no blocking finding open after the lead's ruling; piece tests,
  Pytest and Vitest run in that round and passed). No escalations.
- The 15 Playwright skips: the Day 2 and Day 3 bar journeys outside desktop-1920 (12; the journeys run once per
  run because all projects share one database) and the mobile-drawer test outside 390 px (3).
- The Day 3 bar items (0A.3) — A (supplier to payment), B (contractor dispute), C (invoice, retention,
  receipt) — match exactly, asserted from the bar YAML at engine, API and browser level (below).

## Bar match

What Day 3 asserts (and what it leaves to later days) is fixed in the plan's "Exactly what Day 3 asserts" table.
Every figure below is read from `docs/financial-rules/bar/scenario-{A,B,C}.yaml` at run time; no test copies it.

| Bar item | Expected (YAML) | Result | Where asserted |
|---|---|---|---|
| A three-way match | PO 200 t × €625.00 = GRN 200 t = invoice; variances 0 | matched, quantity and price variance none | engine `test_ap_bar.py`, API `test_api_d3_bar.py`, browser `12-ap-bar-journey-a` |
| A due date | 2026-11-04 (30 days) | 2026-11-04 | engine, API, browser |
| A-J1 (2026-10-05, Posted) | 5100 Dr EUR 12500000 @ 0.8650 = 10812500, project LCT; 2100 Cr same, supplier SUP-DE-RHEIN | equal line by line, totals 10812500 = 10812500 | P0 `test_gl_subledger.py`, engine, API, browser (UI incl. transaction column) |
| A-J2 (2026-10-26, Posted) | 2100 Dr EUR 12500000 @ 0.8650 = 10812500; 7100 Dr GBP 62500; 1010 Cr GBP 10875000 | equal line by line, totals 10875000 = 10875000 | P0, engine, API, browser |
| A figures | invoice €125,000.00; £108,125.00; LCT materials £108,125.00; open PO commitment €0.00; paid £108,750.00; realised FX −£625.00; supplier balance 0 | all equal (supplier balance 0 in sub-ledger, ledger 2100 GBP and EUR) | engine, API, browser |
| A SoD | approver ≠ preparer; batch created/approved/released by 3 users | enforced in engine, API (403), database CHECKs; UI offers no button to the wrong user | engine, API, browser |
| B hours | 160.00 submitted, 140.00 approved, 20.00 disputed, bar reason; partially approved | equal | engine `test_contractors_bar.py`, API, browser `13-contractor-bar-journey-b` (approval on a 390 px page) |
| B figures | submitted value £10,000.00 (not posted); payable £8,750.00; disputed £1,250.00 (not posted); LCT subcontractor cost £8,750.00; paid £8,750.00; contractor balance 0 | equal; no journal or ledger entry for the disputed hours | engine, API, browser |
| B-J1 (2026-10-26) / B-J2 (2026-10-30) | 5200 Dr / 2100 Cr 875000 (contractor CON-UK-OKAFOR); 2100 Dr / 1010 Cr 875000 | equal line by line | P0, engine, API, browser |
| C figures | gross £500,000.00; retention 5 % £25,000.00; amount due £475,000.00 (due 2026-11-08); receipt £475,000.00; debtor after receipt 0; retention held at 2026-10-31 £25,000.00 | equal (retention held in sub-ledger, ledger 1110, customer page and ageing) | engine `test_ar_bar.py`, API, browser `14-ar-bar-journey-c` |
| C-J1 (2026-10-09) / C-J2 (2026-10-30) | 1100 Dr 47500000, 1110 Dr 2500000 (customer, TIU), 4000 Cr 50000000 (TIU); 1010 Dr / 1100 Cr 47500000 (INV-UK-1195) | equal line by line | P0, engine, API, browser |

Not asserted on Day 3, by plan: `bank_ref` dimensions and the BT-1005 reconciliation (Day 4), FX revaluation and
positions (Day 5; Day 5 re-judges A's FX), retention releases C-J3..C-J6 and their figures (Day 6). Day 7 re-judges
B's approved hours to ledger.

No bar file was edited. No bar error is suspected.

## What was built

- **Ledger hardening (P0)** — Day 2 backlog B2-P1-1..5 closed before any sub-ledger posting: approver required and
  different on approved/posted journals (CHECKs); headers inserted only as draft; pending/approved headers change
  only workflow columns; legal status transitions only; a ledger entry may be inserted only for an approved journal
  and must equal its line; revaluation exemption limited to foreign-currency lines; rates with > 4 dp refused.
  New entry point `post_subledger_journal` (AP/AR series, foreign currency, CONVENTIONS §6 residue).
- **Schema (P1)** — 21 tables, 74 document-integrity triggers, SoD CHECKs incl. three different users per payment
  batch; exchange rates; document numbering; counterparty codes checked against master data.
- **Engines (P2, P3)** — `engines/ap` (suppliers, PO, goods receipts, three-way match, duplicate check, invoices,
  credit notes, payment proposal and batches, realised FX), `engines/ar` (customers, invoices with retention,
  receipts and allocation, outstanding balance, debtor ageing, statements), `engines/contractors` (contractors,
  assignments, timesheets with disputed hours, self-billing of approved hours only). Carrying amounts come from the
  posted journal; clearing adds a transaction-0 adjustment line where needed, so sub-ledgers reconcile to 1100,
  1110 and 2100 to the minor unit (a defect found by the critics in round 1 of P2 and P3).
- **Seed (P4)** `day03.1` — 180 suppliers, 35 customers, 120 contractors and assignments (all bar parties exact),
  the 8 synthetic EURGBP rates, 21 permissions; no transactions, ledger empty. Data quality 20 PASS / 0 FAIL / 10 N/A.
- **API (P5)** — 75 routes; per-company permissions; SoD 403s; `Me.permissions_by_company`; journals link to their
  source documents; approvals queue.
- **UI (P6, P7)** — Accounts Payable (invoices, credit notes, payment batches, suppliers, contractors, timesheets),
  Procurement (purchase orders, goods receipts), Accounts Receivable (invoices with retention preview, receipts with
  allocation, debtor ageing, customers and statements), Approvals; per-entity gating; mobile timesheet approval;
  GL journal detail shows source document and transaction currency/amount/rate.
- **E2E (P8)** — bar journeys A, B, C in the real UI by the demo actors; 33 Day 3 pages at 4 viewports with axe.
- **Docs (P9)** — database design §9, data dictionary (0 differences against PRAGMA), ERD, API specification §10-12
  (75 endpoints × nine PART 13 headings), Video 3 script (nothing recorded).

## Migrations
`0003_day3_ap_ar_contractors` (down_revision `0002_day2_general_ledger`): rebuilds `journal_headers`,
`journal_lines`, `ledger_entries` with data and all Day 2 triggers kept; adds 21 tables and 78 triggers (85 in the
database at head). Upgrade from a populated Day 2 database and downgrade (refused while Day 3 rows exist) tested.

## Endpoints (new, `/api/v1`)
Suppliers, customers (+ statement), contractors, contractor assignments, timesheets (+ approve, reject, self-bill),
purchase orders (+ submit, approve, reject, cancel, goods receipts), goods receipts, supplier invoices (+ submit,
approve, reject, cancel), supplier credit notes (+ submit, approve, reject), payment batches (+ proposal, submit,
approve, reject, release, cancel), customer invoices (+ submit, approve, reject, cancel), customer receipts (+ submit,
approve, reject), debtor ageing, approvals, exchange rates — 75 routes, 100 operations in `docs/api/openapi.json`.
Full list with the nine PART 13 headings: `API_SPECIFICATION.md` §10-12.

## Test results (actual runs)

| Suite | Result | Run |
|---|---|---|
| Pytest (full, `-n 3`) | 1315 passed, 0 failed (7 warnings: httpx/SQLAlchemy deprecations) | P5 builder and critic, P6/P7/P8/P9 critics, 2026-11-17 (488-903 s depending on load) |
| Ruff | check clean; format clean (164 files) | P5 builder and critic |
| Vitest | 22 files / 402 passed, 0 failed (repeatedly, incl. under concurrent pytest load) | P6 round 4 critic ×2, P8 round 2 critic |
| TypeScript / ESLint / build | clean / clean / OK (641 kB chunk warning) | P6 round 4 critic |
| Playwright (installed Edge, 4 viewports) | 513 passed, 0 failed, 15 skipped by design (42.6 min) | lead, 2026-11-17 22:13-22:55 UTC; evidence `docs/test-evidence/day-03/` |
| axe | 363 scans, 0 serious/critical | same run |
| Seed CLI on temp DB | 20 PASS / 0 FAIL / 10 N/A; `--reset` twice identical | P4 builder and critic |

## Gauntlet summary

| Piece | Rounds | Stop | Notes |
|---|---|---|---|
| P0 Ledger hardening and sub-ledger posting | 1 | Rule 2 | B2-P1-1..5 closed; raw-SQL probes held |
| P1 Day 3 schema, rates, numbering, counterparty check | 1 | Rule 2 | critic stalled once (stream), resumed |
| P2 AP and procurement engine | 2 | Rule 2 | round 1: carrying amount off by the §6 residue on 2100; contractor payables could bypass the approved-hours cap — both fixed |
| P3 AR and contractors engine | 2 | Rule 2 | round 1: carrying amount off by the residue on 1100 — fixed with the same rule |
| P4 Seed and data quality | 1 | Rule 2 | |
| P5 Day 3 API | 1 | Rule 2 | builder stalled once, resumed; ~500 malformed-input probes, no 500 |
| P6 Frontend AP, Procurement, contractors, approvals | 4 | Rule 2 | rounds 1-2: Vitest timeouts and a race under load; round 4 reopened by the e2e run (D3-P8-1: no GRN number field) |
| P7 Frontend AR | 1 | Rule 2 | |
| P8 Integration, e2e, scripts | 2 | Rule 2 | round 1 found D3-P8-1 in the UI; round 2 tightened assertions |
| P9 Reference docs | 1 | Rule 2 | lead corrected five small passages |

## Process notes
- Three subagents stalled at the same moment once (stream watchdog), two more later; all were resumed with no work
  lost. Several builders' full-suite runs overlapped and slowed each other (pytest 2-15 min); one builder was stopped
  to cut load. A lead e2e run was stopped mid-way when specs had to change, and its orphaned servers cleaned up.
- The e2e bar journey found a real UI gap (GRN number not enterable) that unit and API tests could not.

## Open for the product owner
- **Transaction demo volumes** (PART 4.1: 1,000 POs, 2,500 supplier invoices, 800 customer invoices, 3,000
  timesheets) are not seeded: posting them into MCUK October 2026 would break the bar's empty-ledger starting points
  (Day 2 TB, scenario H). Decide where and when they go (e.g. other entities or periods, or a separate demo DB).
- **Gauntlet cost.** Most Day 3 wall time went to every builder and critic re-running the full Pytest suite and to
  stalls, not to defects. An option for Day 4+: critics run their piece's tests; the lead runs the full suites and
  Playwright once per wave. That would change 0A.4 rule 2b; asked on 2026-11-17, the product owner said to continue as is.
- Video 3: the Coupa / Tipalti / Basware comparison is unsourced; source it or cut it before recording.
- Carried: Rust/Cargo for Day 10; scrypt work factor before non-demo use; Video 2 vendor comparison.
