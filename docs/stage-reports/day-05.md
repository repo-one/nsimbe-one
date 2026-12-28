# Day 5 stage report — FX and treasury

Stage lead: Opus 5.5. Date: 2026-11-18. Bar: frozen **v2** (unchanged).
Plan and contract: `docs/architecture/day-05-plan.md`. Round log: `docs/stage-reports/day-05-rounds.md`.
Backlog: `docs/stage-reports/day-05-backlog.md`.

## Gate: PASSED (2026-11-22)

PART 14.3 stage 5, "FX works", and the 0A.4 conditions:
- Every piece stopped under gauntlet rule 2 (no blocking finding open after the lead's ruling; piece tests, Pytest
  and Vitest run in that round and passed). No escalations.
- The Day 5 bar items (0A.3) — **E**, **A (FX)** and the **€2m construction contract** — match exactly, asserted
  from the bar YAML at engine, API and browser level (below).
- **Full gate run green** on the Day 5 code plus the ageing fix (P8 round 3), run in an isolated worktree because
  Day 6 is building in the main folder: Pytest **2774 passed / 0 failed**; Vitest **30 files / 590 passed**;
  Playwright, all 4 viewports with axe, **908 passed / 0 failed / 36 skipped by design (1.1 h)**. Evidence:
  `docs/test-evidence/day-05/gate-{pytest,vitest,playwright}.txt`.
- History: committed with the gate HELD on 2026-11-19 (the product owner's choice; the full run was slow at ~93 % CPU). The first
  full run gave 907 passed / 1 failed: the Debtor ageing page overflowed at 390 px with the Day 5 EUR customer. The product owner
  and the coordinator said fix it in Day 5; P8 was reopened (round 3), fixed, critic-reviewed and re-run in full.

## Bar match

What Day 5 asserts is fixed in the plan's "Exactly what Day 5 asserts" table. Every figure below is read from
`docs/financial-rules/bar/scenario-{E,A,day5-eur-2m-contract}.yaml` at run time; no test copies it.

| Bar item | Expected (YAML) | Result | Where asserted |
|---|---|---|---|
| E items | E1 1020 `BA-UK-EUR-01` €750,000.00 Dr / £650,500.00; E2 1100 Noordzee `INV-UK-1201` €300,000.00 Dr / £259,800.00; E3 2100 Bayern `BF-2026-3317` €40,122.00 Cr / £34,825.90; closing rate 0.8725 looked up; nothing else revalued (A's Rheinstahl nets to 0) | equal | engine `test_fx_bar_e.py`, API `test_api_d5_bar.py`, browser `18-fx-bar-journey` |
| E figures (10) | E1 revalued £654,375.00 / +£3,875.00; E2 £261,750.00 / +£1,950.00; E3 £35,006.45 / −£180.55 (exact half £35,006.445 → HALF_UP); net unrealised 7200 **+£5,644.45**; journal total £6,005.55; status Proposed; items revalued 3 | all equal | engine, API, browser |
| E-J1 (2026-10-31, **Proposed**) | 6 lines: 1020 Dr EUR 0 @ 0.8725 £3,875.00; 7200 Cr £3,875.00; 1100 Dr EUR 0 £1,950.00 (CUS-NL-NOORD, INV-UK-1201); 7200 Cr £1,950.00; 7200 Dr £180.55; 2100 Cr EUR 0 £180.55 (SUP-DE-BAYRN, BF-2026-3317); Dr = Cr 600555 | equal line by line, order included; preparer (harriet.lowe) refused approval (403 SoD); approver (richard.ashworth) sees Approve and does **not** click it in the shared e2e DB | engine, API, browser |
| E posting (isolated DB only) | after approval by a second user: 1020 = £654,375.00, E2 = £261,750.00, E3 = £35,006.45 | equal | engine, API |
| A (FX) | A-J2 line 2: 7100 Dr £625.00 @ 1.0000; realised FX **−£625.00** (loss) on PAY-UK-3310 and in the MCUK October realised-FX register; invoice £108,125.00 at 0.8650; paid £108,750.00 at 0.8700; not in project cost | equal; A-J1/A-J2 unchanged after the Day 5 AP changes; reconciles to the A-J2 already posted (never re-posted) | engine `test_d5_bar_k.py`, API, browser (register) |
| €2m: K-J1 (2026-10-15) | 1100 Dr / 4000 Cr EUR 800,000.00 @ 0.8660 = £692,800.00 (customer; project CBE) | equal line by line | engine, API, browser |
| €2m: K-J2 (2026-10-28) | 1020 Dr EUR 500,000.00 @ 0.8710 £435,500.00 (bank account BA-UK-EUR-01); 1100 Cr EUR 500,000.00 @ 0.8660 £433,000.00; 7100 Cr £2,500.00 | equal line by line (part receipt into the EUR bank account chosen in the new bank select) | engine, API, browser |
| €2m figures (17) | contract €2,000,000.00; GBP at signing £1,718,000.00; M1 €800,000.00 / £692,800.00; receipt €500,000.00 / £435,500.00; debtor cleared £433,000.00; **realised +£2,500.00**; open debtor €300,000.00, carrying £259,800.00, revalued £261,750.00; **unrealised +£1,950.00**; unbilled €1,200,000.00, at signing £1,030,800.00, at closing £1,047,000.00; **movement since signing +£16,200.00 (not posted)**; recognised in October +£4,450.00 | all 17 equal (identical with the October revaluation absent, proposed and posted); no journal line carries the unbilled movement; the £15,000.00 October-only movement is not used anywhere | engine `test_d5_bar_contract.py`, API, browser (contract FX summary test ids) |

Inputs verified, not Day 5 bar items: BF-J1 (scenario H) line by line; the Day 4 opening-balance journal.
Not asserted on Day 5, by plan: E-J1's approval and posting in the shared e2e DB and H's CC3/CC6 (Day 9); H's
statements (Day 8). No bar file was edited. No bar error is suspected.

### How E's ledger state was created (lead decision, see the plan)
The seed stays empty of transactions. The bar journeys post, through the app, on top of the Day 2-4 journeys: the
€2m contract register (hannah.doyle), K-J1 (emma.whitfield / james.holloway), milestone M1 linked to INV-UK-1201,
K-J2 as a part receipt into `BA-UK-EUR-01` (emma.whitfield / richard.ashworth), BF-J1 (Day 3 AP actors), then
harriet.lowe prepares the October revaluation → E-J1 **Proposed**. **Day 9 approves and posts E-J1** between close
attempts 1 and 2. The full 14.2 FX close (approve → post) runs in the browser on non-bar **MPME** data.

## What was built

- **Schema and ledger (P1)** — migration `0005_day5_fx_treasury` (sources `fx_revaluation`, `fx_conversion`,
  `intercompany`; insert-only rates; bank account on payment batches and receipts; 6 FX/treasury tables; 29
  triggers, 132 at head); proposed sub-ledger journals; rate maintenance; one realised-FX formula.
- **FX engine (P2)** — `convert_currency`, `calculate_fx_position` (monetary items from the ledger),
  `calculate_unrealised_fx`, `prepare_fx_revaluation` (preview, Proposed journal, approval with stale check,
  reject), realised-FX register.
- **Settlement and banking FX (P3)** — bank account choice in AP/AR, part receipts on foreign invoices, carrying
  amount after posted revaluations (as at the settlement date), foreign-currency bank adjustments, revaluation
  lines outside reconciliation.
- **Treasury engines (P4)** — minimal contracts and milestones with the contract FX summary, currency exposure
  (monetary + unbilled contract exposure), FX transactions (conversions/transfers), intercompany funding (both
  journals atomically), cash position (company and group), `forecast_liquidity`.
- **Seed (P5)** `day05.1` — chart 42, 10 permissions / 35 grants, 496 synthetic demo rates (no EURGBP added);
  ledger empty. Data quality 26 PASS / 0 FAIL / 18 N/A.
- **API (P6)** — 28 routes plus AP/AR/approvals/GL/currency/rate changes (below).
- **UI (P7, P8)** — FX and Treasury destination (8 tabs); synthetic-rate statement on every rate screen; AP/AR bank
  selects (via `/settlement-bank-accounts`, so AP/AR officers can choose) and carrying sections.
- **E2E (P9)** — the Day 5 bar journey in the real UI; Treasury screens at 4 viewports with axe; MPME FX close.
- **Docs (P10)** — database design §11, data dictionary (0 differences vs a temp DB at head), ERD 6-8, API
  specification §16-18 (0 differences vs openapi.json), Video 5 script (every figure = bar; not recorded; vendor
  comparison flagged unsourced).

## Migrations
`0005_day5_fx_treasury` (down_revision `0004_day4_banking_reconciliation`): rebuilds `journal_headers`,
`exchange_rates`, `payment_batches`, `customer_receipts` (every earlier trigger recreated; existing settlements
backfilled with their company's 1010 bank account); adds `fx_revaluations`, `fx_revaluation_lines`, `contracts`,
`contract_milestones`, `fx_transactions`, `intercompany_transactions`; 29 triggers (132 at head). Upgrade from a
populated Day 4 database keeps every row and trigger; downgrade restores 0004 exactly and is refused while Day 5
rows exist.

## Endpoints (new, `/api/v1`)
`POST /exchange-rates`; `GET/POST /fx-revaluations`, `POST /fx-revaluations/preview`, `GET /fx-revaluations/{id}`,
`POST …/{id}/approve|reject`; `GET /fx-exposure`; `GET /fx-realised`; `GET/POST /contracts`, `GET /contracts/{id}`,
`POST /contracts/{id}/milestones/{mid}/link-invoice`, `GET /contracts/{id}/fx-summary`; `GET/POST /fx-transactions`,
`GET /fx-transactions/{id}`, `POST …/{id}/approve|reject`; `GET/POST /intercompany-transactions`,
`GET /intercompany-transactions/counterparty-accounts`, `GET …/{id}`, `POST …/{id}/approve|reject`;
`GET /treasury/cash-position`; `GET /treasury/liquidity-forecast`; `GET /settlement-bank-accounts` — 28 routes.
Changed: `/currencies` (`functional_for`), `/exchange-rates` (type, source, creator, filters), payment batches and
receipts (`bank_account_id`, bank fields), invoice details (carrying fields), `/approvals` (new kinds), journals
(new sources; GL actions refused). Full list with the nine PART 13 headings: `API_SPECIFICATION.md` §16-18.

## Test results (actual runs)

| Suite | Result | Run |
|---|---|---|
| Pytest (full, `-n 3`) | **2774 passed, 0 failed** (7 warnings: httpx/Starlette deprecations), 2138.8 s | lead integrated run 2026-11-18 18:11-18:48, after every backend piece's last critic round; evidence `docs/test-evidence/day-05/lead-integrated-pytest.txt` |
| Vitest | **30 files / 590 passed, 0 failed** | same run; `lead-integrated-vitest.txt` |
| Targeted piece runs | P1 208 + 475 older; P2 41; P3 401; P4 87; P5 273; P6 409 + 356 Day 3/4 API; P7 156; P8 215 — all passed | critics' final rounds |
| Ruff / TypeScript / ESLint / build | clean / clean / clean / OK (chunk-size warning) | critics' final rounds |
| Playwright (installed Edge, 4 viewports) | Targeted run 8 (desktop-1920 + mobile-390; specs 06, 10, 12, 13, 14, 16, 18, 19): **136 passed, 0 failed, 8 skipped by design**. Full 4-viewport gate run (944 tests, 2026-11-19 00:27-01:33): **907 passed, 1 failed, 36 skipped by design (1.1 h)** — the failure is `15-d3-screens` *ar-ageing* at mobile-390: the Debtor ageing page overflows (scrollWidth 409 > 390) because the per-customer bucket totals of the Day 5 EUR customer (Noordzee, EUR 300,000.00) do not wrap — a Day 3 screen defect exposed by Day 5 data. **Gate re-run after the fix (P8 round 3): 908 passed, 0 failed, 36 skipped by design (1.1 h)**, spec 15 *ar-ageing* passes at all 4 viewports; Vitest 590/590 and Pytest 2774/0 on the same code | P9 round 2, 2026-11-19 ~00:00 (run 8); first full run 00:22; gate re-run 2026-11-22 in the worktree (`gate-*.txt`) |
| axe | run 6: 148 scans, 0 serious/critical (desktop + mobile); gate re-run: every axe test passes at all 4 viewports | same run; gate re-run 2026-11-22 |
| Seed CLI on a temp DB | 26 PASS / 0 FAIL / 18 N/A; `--reset` twice identical | P5 builder and critic |
| Data dictionary vs schema | 0 differences (59 tables, 769 columns, 235 FKs, 253 CHECKs, 71 UNIQUEs, 89 indexes, 132 triggers) | P10 builder and both critics |

## Gauntlet summary

| Piece | Rounds | Stop | Notes |
|---|---|---|---|
| P1 Schema, ledger sources, rates, realised formula | 1 | Rule 2 | 29 extra integrity triggers accepted |
| P2 FX position and revaluation engine | 1 | Rule 2 | |
| P3 Settlement and banking FX | 2 | Rule 2 | r1: false `carrying_stale` on multi-invoice payments with credit notes (Day 3 regression) |
| P4 Treasury engines | 2 | Rule 2 | r1: liquidity opening cash ignored an inactive funded account |
| P5 Seed and data quality | 1 | Rule 2 | |
| P6 Day 5 API | 1 | Rule 2 | |
| P7 Frontend FX and Treasury | 4 | Rule 2 | r1: 390 px journal-line overflow; r2-r3: rates shown without the synthetic statement (AC18) |
| P8 Frontend AP/AR bank choice | 3 | Rule 2 | r1: AP/AR officers could not choose a bank account (no `bank.read`); unlabelled synthetic rates; r3 (reopened by the gate run): Debtor ageing overflow at 390 px |
| P9 Integration, e2e, scripts | 2 | Rule 2 | r1: one test made 8 sequential logins and timed out at 390 px; AP bank select not exercised |
| P10 Reference docs | 2 | Rule 2 | r1: Video 5 explained realised FX with the wrong sign for a liability |

## Process notes
- The suite lock serialised everything but became the bottleneck (full Pytest took 35-43 min under load). From the
  afternoon, builders and critics ran targeted tests and the lead ran one integrated full Pytest + Vitest per wave
  (amendments recorded in the round log). That run is the rule-2b evidence for P1-P8.
- One e2e run died mid-way (processes gone, stale lock); the lock was cleared and the run repeated.
- The e2e again found what unit tests missed: the AP release dialog now names the bank account, and the contract
  summary needs a rated as-at date.

## Open for the product owner
- **Gate PASSED** (2026-11-22) after the Debtor ageing fix; nothing is open from the gate.
- **Speed-ups proposed for Day 6 on** (not applied; your call, two change 0A.4): fewer, bigger pieces (5-6);
  the lead fixes a cheap blocking finding directly and logs it instead of ordering a new round; builders and critics
  run targeted tests only and the lead runs one integrated full Pytest + Vitest per wave (used from mid Day 5);
  desktop + mobile Playwright during rounds, all 4 viewports only at the gate; a quiet machine during test runs.
- **E-J1 is left Proposed** in the e2e database; Day 9 approves and posts it (H §1.4). No action needed now.
- **Contracts** are a minimal Day 5 register; Day 6 must extend `contracts` / `contract_milestones`, not replace them.
- **Intercompany** posting is not exercised in the browser (every pair would touch MIEG or MCUK, which earlier specs
  rely on); it is asserted at engine and API level.
- Video 5: the Kyriba / FIS Quantum comparison is unsourced; source it or cut it before recording.
- Carried: transaction demo volumes (PART 4.1), opening-balance/payroll stand-in decision, Rust/Cargo for Day 10,
  scrypt work factor, Videos 2-4 vendor comparisons.
