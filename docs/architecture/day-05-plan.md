# Day 5 plan and contract (stage lead)

Status: binding for every Day 5 builder and critic. Only the stage lead edits this file.
Spec sources: `MASTER_BUILD_PROMPT.md` PART 0A, 4.3 (E, A), 5.2 (FX and treasury), 5.3,
6 (FX and treasury engine), 7, 8, 9 Day 5, 10.8 (Video 5), 12, 13, 14.2 (International invoice ends in FX; FX close),
14.3; `APPLICATION_BUILDING_STANDARD.md`; `docs/architecture/day-01-plan.md` … `day-04-plan.md` (still binding where
Day 5 does not change them).

## The bar (frozen, v2) — never edit `docs/financial-rules/bar/`

Day 5 bar items (0A.3): **E (FX revaluation)**, **A (FX)** and the **€2m construction contract**
(`scenario-day5-eur-2m-contract`). Files: `scenario-E.{md,yaml}`, `scenario-A.{md,yaml}`,
`scenario-day5-eur-2m-contract.{md,yaml}`, `CONVENTIONS.md` §3 (minor units, `HALF_UP` incl. E's exact half
£35,006.445 → £35,006.45), §4 (rates: GBP per 1 EUR, 4 dp, the synthetic EURGBP table), §5 (FX policy), §6 (journal
lines; revaluation lines carry transaction amount 0 and are exempt from the conversion check), §8 (chart).
Inputs only (not Day 5 bar figures): `scenario-H.yaml` `inputs.opening_trial_balance` (incl. 1020 €250,000.00 @ 0.8600
= £215,000.00) and `expected.journals` BF-J1 (Bayern invoice); `inputs.close_sequence` (E-J1 stays **Proposed** until
H's close, Day 9).

Tests load the YAML from the bar folder and assert against it at run time. They never copy bar figures, identifiers,
dates or rates into test code.

### How E's ledger state comes into being (lead decision)

E revalues MCUK's foreign-currency monetary balances at 31 Oct 2026. They must exist in the ledger, posted by the
app. The seed stays **empty of transactions** (`day05.1`; open decision for the product owner unchanged). The bar journeys (pytest
and Playwright) build on the Day 2-4 journeys (shared e2e database) and add, through the app:

| E item | Ledger postings that create it | How Day 5 posts them |
|---|---|---|
| E1 1020 Bank – EUR (`BA-UK-EUR-01`) €750,000.00 / £650,500.00 | opening-balance journal line 1020 €250,000.00 @ 0.8600 (Day 4 bar journeys) + K-J2 line 1 €500,000.00 @ 0.8710 | OB: already posted by spec 16 / `bar_journeys.post_opening_balances`. K-J2: AR receipt into bank account `BA-UK-EUR-01` (new on Day 5: bank account choice; partial settlement of a foreign invoice) |
| E2 1100 Noordzee `INV-UK-1201` €300,000.00 / £259,800.00 | K-J1 (AR invoice, EUR, project CBE) − K-J2 line 2 (€500,000.00 cleared at 0.8660) | Day 3 AR invoice flow + Day 5 partial receipt |
| E3 2100 Bayern `BF-2026-3317` €40,122.00 / £34,825.90 | BF-J1 (scenario H: Dr 5100 LCT / Cr 2100, €40,122.00 @ 0.8680) | Day 3 AP invoice flow (no PO), EUR, project LCT |

A's EUR creditor (Rheinstahl, `RB-2026-88213`) nets to €0.00 / £0.00 after A-J1 and A-J2, so it is not an item.
The contract `CT-UK-2026-007` is registered through the app (Day 5 minimal contract register), and milestone M1 is
linked to `INV-UK-1201`.

Order in the shared e2e database: the Day 5 bar journey (spec 18) runs after spec 16 (D) and 17. Spec 16's guard
(MCUK 1010 holds only A-J2/B-J2/C-J2 before D) must keep passing: **no Day 5 spec or global setup posts anything
before spec 16**, and nothing Day 5 posts touches MCUK 1010. Day 5 leaves **E-J1 Proposed** (not approved, not
posted) in the e2e database for Day 9's close attempt 1 (H §1.4). The full FX close journey of 14.2 (approval and
posting) is demonstrated (a) for the bar's E-J1 at engine and API level in isolated databases, and (b) in the browser
on non-bar data in **MPME** (see P9). Non-bar Day 5 e2e postings never go to MIEG (specs 15 and 17 use MIEG as the
empty entity in every viewport project) and never to MCUK October.

### Exactly what Day 5 asserts (the gate)

| Scenario | Asserted on Day 5 (from the YAML) | Not asserted on Day 5 (owner) |
|---|---|---|
| E | The three items E1-E3: account, currency, counterparty / bank account / invoice, EUR balance and side, GBP carrying amount and side (`inputs.open_foreign_currency_monetary_balances`), closing rate (`inputs.closing_rate`, looked up from `exchange_rates`, not typed), and nothing else revalued. **E-J1** every line (account, side, transaction currency, transaction amount — 0 on lines 1, 3, 6 —, rate, functional amount, counterparty and invoice dimensions on lines 3 and 6, source item), line order, totals Dr = Cr 600555, GL date 2026-10-31, status **Proposed**. Every row of `expected.figures` (10): E1/E2/E3 revalued and unrealised, net unrealised 7200 +564445, journal total, status Proposed, items revalued 3. The exact half (E3 3,500,644.5 p → 3500645) through the app's `HALF_UP`. Preparer ≠ approver: the preparer cannot approve. At engine and API level only (isolated DB): approval by a second user posts E-J1 unchanged and the ledger then carries 1020 / E2 / E3 at the revalued amounts (`e1/e2/e3_revalued_minor`). | E-J1 approval and posting in the shared e2e DB (Day 9, H §1.4). H's CC3/CC6 and closing TB (Days 8-9). |
| A (FX) | A-J2 line 2: 7100 Dr GBP 62500 @ 1.0000; `expected.figures.realised_fx_minor` −62500 on the payment (realised FX shown on the payment and in the realised-FX register for MCUK October with sign "loss"); `gbp_paid_at_0_8700_minor` and `invoice_gbp_at_0_8650_minor` on the payment/invoice; not allocated to project cost (`project_lct_materials_cost_minor` = A-J1 5100 line only). Re-run of the Day 3 A path after the Day 5 AP changes produces A-J1/A-J2 unchanged. | A's bank part (Day 4, done). |
| €2m contract | **K-J1** and **K-J2** every line (account, side, currency, transaction amount, rate, functional amount, dimensions: customer/invoice on 1100, project CBE on 4000, bank account `BA-UK-EUR-01` on the 1020 line via the receipt's bank account), totals, GL dates, Posted. Every row of `expected.figures` (17) on the contract's FX summary at 2026-10-31: contract value, GBP at signing (rate looked up for `signed_date`), M1 invoiced EUR/GBP, receipt EUR/GBP, debtor cleared at carrying rate, **realised +250000**, open debtor EUR, carrying before revaluation, revalued at the closing rate, **unrealised on debtor +195000**, unbilled EUR, unbilled at signing / closing rate, **movement on unbilled exposure since signing +1620000 (not posted — no journal line anywhere carries it)**, recognised FX in October +445000. | Revenue recognition beyond milestone invoicing (Day 6). |

Inputs verified, not Day 5 bar items: BF-J1's lines (from `scenario-H.yaml expected.journals`), the OB journal.
Journal `description` strings in the YAML are labels, not figures; not asserted. A suspected bar error stops the piece
and goes to the product owner (gauntlet limit 7).

## Day 5 acceptance criteria

- AC1 Currencies and rates: currencies listed with precision and which entities use them as functional currency;
  exchange rates listed and filterable (pair, date range, type, source); a Treasury Analyst or FC can **add** a rate
  (pair, date, type daily/closing, rate > 0 with at most 4 dp, stored as 4 dp text, source `manual`); rates are
  **insert-only** (no edit, no delete: engine and trigger), duplicates (pair + date) refused; audited. Lookup stays
  exact-date only (`rate_not_found`), no inverse or cross-rate derivation (stated in the UI).
- AC2 `convert_currency()`: `HALF_UP` on the absolute value, sign re-applied (CONVENTIONS §3); same currency = 1.0000.
- AC3 Settlement (realised FX): AP payment batches and AR receipts choose a **bank account** of the company (default:
  the company's active operating account in its functional currency — MCUK `BA-UK-GBP-01`/1010, unchanged for the bar);
  the bank account's currency must be the functional currency or the document currency (`bank_currency_mismatch`).
  A foreign-currency bank line is posted in the bank account's currency at the GL-date rate (K-J2 line 1); a
  functional-currency bank line at the converted amount (A-J2 line 3). AR receipts may now **part-settle a
  foreign-currency invoice** (K-J2). Realised FX per CONVENTIONS §5 on the **carrying amount** (below), to 7100.
- AC4 Carrying amount of an open foreign document = its original functional amount − carrying cleared by earlier
  settlements + Σ adjustments of **posted** revaluation lines linked to it. A partial settlement clears
  `HALF_UP(amount × carrying rate)` where the carrying rate is the closing rate of the document's latest posted
  revaluation, else the document rate; a full settlement clears the remaining carrying amount exactly. Shown on the
  document (AP and AR) and used by the settlement preview.
- AC5 FX position (`calculate_fx_position()`): per company and as-at date, every foreign-currency **monetary item**:
  bank accounts (one item per bank account whose currency ≠ functional), and for accounts 1100, 1110, 1150, 1300,
  2100, 2150, 2160, 2300, 2900 one item per (account, transaction currency ≠ functional, counterparty type/code,
  line reference) with a non-zero transaction or functional balance. Each item: transaction balance and carrying
  amount (signed, Dr +), from the ledger (revaluation lines included), linked document where the reference is an open
  sub-ledger document of that counterparty. Net exposure per currency.
- AC6 Revaluation (`calculate_unrealised_fx()`, `prepare_fx_revaluation()`): for a company and an **open** period,
  at the period-end date and the `exchange_rates` rate of that date for each currency (missing → `rate_not_found`
  naming the pair): revalued = `HALF_UP(transaction balance × closing rate)`, unrealised = revalued − carrying (signed
  Dr +; gain > 0 on an asset, an increase of a liability is a loss — CONVENTIONS §5). Preview saves nothing; prepare
  creates the revaluation (status **proposed**, shown "Proposed") and its journal (source `fx_revaluation`, ledger
  status `pending_approval`) with one pair of lines per item with a non-zero adjustment, in item order (account
  code, then counterparty code, then reference), debit line first: asset gain Dr item / Cr 7200; asset loss Dr 7200 /
  Cr item; liability loss Dr 7200 / Cr item; liability gain Dr item / Cr 7200. Item lines: transaction amount 0, the
  item's currency, the closing rate, the counterparty and the reference of the item (bank items: reference = bank
  account code). 7200 lines: GBP (functional), rate 1.0000, reference = the item's reference. Approval by a different
  user with `fx.revaluations.approve` re-computes the items (changed since preparation → 409 `revaluation_stale`,
  reject and prepare again) and posts the journal unchanged; rejection (reason) rejects the journal. Not reversed next
  period. One live (proposed/posted) revaluation per company and period; refused if a later period has one or an
  earlier period's revaluation is still proposed. A posted revaluation is immutable.
- AC7 Realised-FX register: per company and date range, every posted 7100 line traced to its settlement (AP payment,
  AR receipt, FX transaction): document, currency, transaction amount, carrying cleared, functional settled, realised
  FX (gain/loss), journal; the register total equals the ledger's 7100 movement for the range (shown).
- AC8 Currency exposure: monetary exposure per currency (AC5) valued at the as-at rate where one exists (else "no
  rate for {pair} on {date}"), plus **economic exposure** of foreign-currency customer contracts: unbilled value,
  valued at the signing rate and at the as-at rate, and the movement since signing, labelled **not posted**.
- AC9 Contracts (Day 5 minimal register; Day 6 extends): a customer contract (company, number `CT-{UK|EU|ME}-YYYY-NNN`,
  customer, project, title, currency, value, signed date, signing rate looked up — not typed) with milestones (code,
  description, share %, amount; amounts add to the value, shares to 100.00); a milestone is linked to one approved
  customer invoice of the same company, customer and currency whose gross amount equals the milestone amount. The
  contract FX summary (all 17 €2m figures) is computed from the ledger, sub-ledger and rates at an as-at date.
- AC10 FX transactions (treasury conversions and transfers): between two active bank accounts of one company; sell
  amount and buy amount; journal (source `fx_conversion`): Dr buy-bank (buy currency, GL-date rate) / Cr sell-bank
  (sell currency, GL-date rate), difference to 7100 (realised FX on conversion); same-currency transfer: amounts must
  be equal, no 7100 line. Refused when the sell account's balance (account currency, at the trade date) is below the
  sell amount (`insufficient_funds`). Prepared by `treasury.transactions.prepare`, approved (≠ preparer) by
  `treasury.transactions.approve`, which posts.
- AC11 Intercompany records: a funding transfer from a bank account of company A to a bank account of company B in
  the same currency: A posts Dr 1300 Intercompany receivable / Cr bank; B posts Dr bank / Cr 2300 Intercompany
  payable, each in its own functional currency at the GL-date rate (source `intercompany`); both journals post in one
  transaction on approval by a user holding `treasury.intercompany.approve` in **both** companies (≠ preparer). The
  register shows both sides and whether 1300 (A) agrees with 2300 (B) in the transaction currency.
- AC12 Treasury: cash position per company (each bank account: balance in account currency, carrying amount in
  functional currency, latest statement closing and date, last reconciled period end) and for the group (each company
  in its functional currency; a group GBP total only when every needed rate exists for the as-at date, else the
  missing pairs are listed). `forecast_liquidity()`: per company and currency, opening cash at the as-at date, open AR
  receipts and open AP payments by due date in weekly buckets (overdue bucket first), closing per bucket; stated
  assumptions (no probability weighting; payroll and tax flows arrive with Day 7/never), computed live, not stored.
- AC13 Banking (Day 4 left to Day 5): fee and suspense adjustments on a foreign-currency bank account post in the
  account's currency at the rate of the GL date (period end) on both lines; revaluation lines (source
  `fx_revaluation`, transaction 0, account currency) are **not** reconciliation candidates and not `currency_mismatch`
  (they change the functional carrying amount only).
- AC14 Ledger integrity: every FX journal balances (functional, and per currency where all lines share it — §6),
  posts through the ledger engine, is traceable both ways (journal ↔ revaluation / FX transaction / IC record /
  payment / receipt), revaluation lines carry transaction 0 and pass the §6 exemption only on foreign lines.
- AC15 Security: permissions per company; SoD (revaluation, FX transaction and IC approver ≠ preparer) in engine, API
  and database CHECKs; audit rows for rate creation, revaluation prepared/approved/rejected/posted, FX transaction and
  IC prepared/approved/rejected/posted, contract created, milestone linked.
- AC16 UI: **FX and Treasury** destination live (`/treasury`); AP payment batch and AR receipt forms choose the bank
  account; AR receipt allows a partial foreign receipt; loading, empty, error (retry), permission-restricted states;
  usable at 1920, 1440, 768 and 390 px; keyboard operable; axe: no serious/critical.
- AC17 Tests: Pytest, Vitest and Playwright pass, actual output recorded. Day 1-4 suites still pass.
- AC18 Honesty (PART 8): every rate labelled synthetic (bar, demo or manually entered); no live market data; no
  hedge accounting; not-built items stated.

## Fixed decisions

- Same stack, interpreter and conventions as Days 1-4. Python: `backend\.venv\Scripts\python.exe`. Never bare `python`.
  Builders never point Alembic or the seed at `data/db/nsimbe.sqlite3`: temp databases only.
- One Alembic revision `0005_day5_fx_treasury`, `down_revision = "0004_day4_banking_reconciliation"`, written whole
  by P1 (every Day 5 table, column, CHECK and trigger below). Upgrade from a populated Day 4 database (posted A/B/C/D
  journals, a closed reconciliation) keeps every row and every Day 2-4 trigger; downgrade to 0004 works on a database
  with no Day 5 rows and refuses clearly otherwise.
- Money: integer minor units; signed only where stated (Dr +). Rates: 4 dp text. No float anywhere, frontend included.
- **Ledger (P1).** `journal_headers.source` adds `fx_revaluation`, `fx_conversion`, `intercompany` (table rebuild,
  all triggers recreated). Series: `FX` for `fx_revaluation` and `fx_conversion` (`FX-UK-2026-10-0001`), `IC` for
  `intercompany`. New ledger engine functions in `engines/ledger/subledger.py`: `propose_subledger_journal(...)`
  (validates fully, writes the journal in `pending_approval` with its preparer; no ledger entries),
  `approve_and_post_subledger_journal(session, journal_id, approver_user_id)` (approver ≠ preparer, period still
  open, re-validates, posts) and `reject_subledger_journal(session, journal_id, user_id, reason)`. The GL endpoints
  `/journals/{id}/approve|reject|post|reverse` refuse journals of these three sources with 409 `subledger_journal`
  (their own workflows own them). `post_subledger_journal` (Day 3/4) accepts `fx_conversion` and `intercompany`.
- **Rates (P1).** `exchange_rates` rebuilt: `source IN ('synthetic_bar','synthetic_demo','manual')`,
  `created_by_user_id` NULL FK, `rate` > 0 4 dp CHECK kept, triggers refusing UPDATE and DELETE (the seed's reset path
  may drop and recreate the table or use a documented trigger bypass; P5 decides and documents). Engine
  `engines/fx/rates.py`: `create_rate()`, `list_rates()`; `engines/fx_rates.rate_for` unchanged (exact date).
- **Realised FX formula (P1).** `calculate_realised_fx(carrying_minor, settled_functional_minor, kind)` moves to
  `engines/fx/realised.py` (asset: settled − carrying; liability: carrying − settled; positive = gain);
  `engines/ap/payments.py` and `engines/ar/receipts.py` import it from there (no second copy).
- **Bank account on settlements (P1 schema, P3 engine).** `payment_batches` and `customer_receipts` rebuilt: the
  `bank_account_code IN ('1010')` CHECKs are dropped; new `bank_account_id` FK `bank_accounts` NOT NULL (backfilled
  in the upgrade with the company's bank account on GL 1010 for existing rows); `bank_account_code` kept and tied by
  trigger to the GL code of `bank_account_id`'s GL account. All their Day 3 triggers recreated.
- **Monetary account codes** (`engines/fx/positions.py` `MONETARY_ACCOUNT_CODES`): every GL account linked to a bank
  account of the company, plus 1100, 1110, 1150, 1300, 2100, 2150, 2160, 2300, 2900. Everything else is not revalued.
- **Item key and carrying amount.** Bank item: (bank account) — ledger entries on its GL account in its currency
  (an entry in another currency on that GL account is excluded and reported as an anomaly). Other item: (account,
  transaction currency, counterparty type, counterparty code, line `reference`). Transaction balance = Σ signed
  transaction amounts; carrying = Σ signed functional amounts (revaluation lines included). Day 3 posts the invoice
  number as the line reference on every 1100/2100 line of invoices, payments, receipts and credit notes, so an open
  document is one item.
- **Revaluation numbering**: `FXR-{UK|EU|ME}-{YYYY}-{MM}-{NN}` (`FXR-UK-2026-10-01`); revaluation date = the
  period's end date; revaluation journal GL date = that date; description "FX revaluation {Month YYYY}".
- **Contracts (minimal, Day 6 extends).** Tables `contracts` and `contract_milestones` (5.2 names). Status `active`
  only on Day 5. The signing rate is looked up for `signed_on` (EUR→GBP 2026-09-15 = 0.8590 for the bar) and stored;
  a functional-currency contract stores 1.0000. A milestone link is set once (trigger).
- **FX transactions** numbered `FXT-{UK|EU|ME}-{YYYY}-{NNNN}`; **intercompany** `IC-{YYYY}-{NNNN}` (group-wide);
  statuses `pending_approval` → `posted` | `rejected`. Journal lines carry reference = the record number; 1300/2300
  lines carry reference `{IC number} {other company code}` (no counterparty dimension; 1300/2300 are not control
  accounts on Day 5).
- **Chart (P5).** +1300 Intercompany receivable (asset, Dr), +2300 Intercompany payable (liability, Cr): chart 40 → 42.
- **Synthetic demo rates (P5, seed).** Daily rates 2026-09-30 … 2026-11-30 for every pair a company needs except
  EURGBP: to GBP (USD, AED), to EUR (GBP, USD, AED), to AED (GBP, EUR, USD), source `synthetic_demo`, from a
  deterministic generator (cross-consistent around EURGBP 0.87, USDGBP 0.79, USDAED 3.6725), 4 dp. **No EURGBP row
  is added**: the 8 bar rates stay the only EURGBP rates (Day 3 tests and the bar depend on it). Tests that expected
  `rate_not_found` on a now-seeded pair/date move to a date outside the seeded range.
- **Demo actors (MCUK, bar).** Contract and milestone link: `hannah.doyle` (Project Accountant). K-J1: `emma.whitfield`
  prepares, `james.holloway` approves (as C-J1). K-J2: `emma.whitfield` records into `BA-UK-EUR-01`,
  `richard.ashworth` approves (as C-J2). BF-J1: the Day 3 AP actors (as A-J1). E: `harriet.lowe` (Group Treasury
  Analyst) prepares; `richard.ashworth` (FC) is the approver who sees Approve but does not click it in the shared e2e
  DB. MPME (non-bar FX close in the browser): `mariam.alhashimi` (Treasury Analyst) prepares, `omar.haddad` (FD)
  approves and posts.

### Permissions added on Day 5 (judged per company, as Days 2-4)
| code | granted to |
|---|---|
| `fx.read` (positions, exposure, revaluations, realised register, FX transactions, IC, cash position, liquidity) | GROUP_FD, FD, FC, FM, TREASURY_ANALYST, AUDITOR |
| `fx.rates.manage` | FC, TREASURY_ANALYST |
| `fx.revaluations.prepare` | FC, FM, TREASURY_ANALYST |
| `fx.revaluations.approve` | GROUP_FD, FD, FC |
| `treasury.transactions.prepare` (FX transactions) | FM, TREASURY_ANALYST |
| `treasury.transactions.approve` | GROUP_FD, FD, FC |
| `treasury.intercompany.prepare` | FC, TREASURY_ANALYST |
| `treasury.intercompany.approve` (needed in both companies) | GROUP_FD, FD |
| `contracts.read` | GROUP_FD, FD, FC, FM, TREASURY_ANALYST, AUDITOR, PROJECT_ACCOUNTANT, PROJECT_MANAGER, AR_OFFICER |
| `contracts.manage` | FC, FM, PROJECT_ACCOUNTANT |
Existing `fx.rates.read` keeps reading rates. AUDITOR read-only. SYS_ADMIN and EMPLOYEE get none.

## Tables (migration 0005, P1)

Builders may add columns or indexes with a reason; may not drop these. All `*_minor` integers.
- `journal_headers` rebuild (sources above). `exchange_rates` rebuild (above). `payment_batches`, `customer_receipts`
  rebuild (above).
- `fx_revaluations(id, company_id, period_id, revaluation_number UNIQUE, revaluation_date, status IN
  ('proposed','posted','rejected'), journal_id UNIQUE NOT NULL, items_count, total_gain_minor ≥ 0, total_loss_minor ≥ 0,
  net_unrealised_minor (= gain − loss, CHECK), prepared_by/at, approved_by/at NULL, rejected_by/at, rejection_reason,
  CHECK approved_by <> prepared_by; partial UNIQUE(company_id, period_id) WHERE status <> 'rejected')`.
- `fx_revaluation_lines(id, revaluation_id, item_number, item_kind IN ('bank','debtor','creditor','intercompany',
  'other'), account_id, currency_code, closing_rate, bank_account_id NULL, counterparty_type NULL, counterparty_code
  NULL, reference NULL, customer_invoice_id NULL, supplier_invoice_id NULL, supplier_credit_note_id NULL,
  transaction_balance_minor, carrying_minor, revalued_minor, adjustment_minor (= revalued − carrying, CHECK),
  item_journal_line_number NULL, fx_journal_line_number NULL, UNIQUE(revaluation_id, item_number))`. Insert-only.
- `contracts(id, company_id, contract_number UNIQUE, customer_id, project_id, title, currency_code, contract_value_minor
  > 0, signed_on, signing_rate, status, created_by/at)`; `contract_milestones(id, contract_id, code, description,
  share_percent text 2 dp, amount_minor > 0, customer_invoice_id NULL UNIQUE, linked_by/at, UNIQUE(contract_id, code))`.
- `fx_transactions(id, company_id, transaction_number UNIQUE, trade_date, sell_bank_account_id, sell_currency,
  sell_amount_minor > 0, buy_bank_account_id ≠ sell, buy_currency, buy_amount_minor > 0, sell_rate, buy_rate,
  realised_fx_minor, reference, status, prepared_by/at, approved_by/at, rejected_by/at, rejection_reason, journal_id
  NULL UNIQUE, CHECK approved_by <> prepared_by)`.
- `intercompany_transactions(id, ic_number UNIQUE, from_company_id ≠ to_company_id, to_company_id, transaction_date,
  currency_code, amount_minor > 0, from_bank_account_id, to_bank_account_id, description, status, prepared_by/at,
  approved_by/at, rejected_by/at, rejection_reason, from_journal_id NULL UNIQUE, to_journal_id NULL UNIQUE, CHECK
  approved_by <> prepared_by)`.
Triggers: revaluation lines insert-only; a posted revaluation, FX transaction or IC record is immutable; a posted
revaluation's journal is posted; milestone link set once; exchange rates insert-only.

## Engines (PART 6; UI-agnostic; DB session in, no HTTP; caller owns the transaction)
- `engines/fx/` — `rates.py` (P1), `realised.py` (`calculate_realised_fx`, P1; `realised_fx_register`, P2),
  `conversion.py` (`convert_currency`, P2), `positions.py` (`monetary_items(session, company_id, as_at, *,
  exclude_revaluation_dated=None)`, `calculate_fx_position`, P2), `revaluation.py` (`calculate_unrealised_fx`,
  `preview_fx_revaluation`, `prepare_fx_revaluation`, `approve_fx_revaluation`, `reject_fx_revaluation`, P2).
- `engines/ap`, `engines/ar`, `engines/banking` (P3): bank account choice, partial foreign receipts, carrying amount
  (AC4), foreign-currency bank adjustments, reconciliation candidates (AC13).
- `engines/treasury/` (P4) — `contracts.py` (register, milestones, link, `contract_fx_summary`), `exposure.py`
  (`currency_exposure`), `conversions.py` (FX transactions), `intercompany.py`, `cash.py` (`cash_position`),
  `liquidity.py` (`forecast_liquidity`).
Errors: `DocumentError`. Every workflow call writes `audit_logs` (`entity_type` `exchange_rate` / `fx_revaluation` /
`fx_transaction` / `intercompany_transaction` / `contract`; action `{type}.{created|prepared|approved|rejected|posted|
milestone_linked}`).

## API contract (`/api/v1`; Day 1 error envelope; Day 3 conventions)
404 inaccessible; 403 `forbidden`; 403 `segregation_of_duties`; 409 `invalid_status`; 409 `period_not_open`.
Responses carry server-computed `allowed_actions`; lists `{items, total}` with `limit/offset`. The frontend's
`frontend/src/types/treasury.ts` (written by P7 from this contract) is the response-shape contract the API maps to.

| Area | Endpoints |
|---|---|
| Currencies, rates | `GET /currencies` (+ functional-for entities), `GET /exchange-rates` (existing; + `rate_type`, `source`, `created_by`), `POST /exchange-rates` (201) |
| Revaluation | `GET /fx-revaluations?company_id=&status=`, `POST /fx-revaluations/preview` `{company_id, period_id}`, `POST /fx-revaluations` (201, Proposed), `GET /fx-revaluations/{id}` (items, journal lines, totals, allowed_actions), `POST /fx-revaluations/{id}/approve`, `POST /fx-revaluations/{id}/reject` `{reason}` |
| Positions / exposure | `GET /fx-exposure?company_id=&as_at=` (items, per-currency net and valuation, contract exposures) |
| Realised FX | `GET /fx-realised?company_id=&date_from=&date_to=` (rows, register total, ledger 7100 movement) |
| Contracts | `GET /contracts?company_id=`, `POST /contracts` (with milestones, 201), `GET /contracts/{id}`, `POST /contracts/{id}/milestones/{milestone_id}/link-invoice` `{customer_invoice_id}`, `GET /contracts/{id}/fx-summary?as_at=` |
| FX transactions | `GET /fx-transactions?company_id=`, `POST /fx-transactions` (201), `GET /fx-transactions/{id}`, `POST /fx-transactions/{id}/approve`, `POST /fx-transactions/{id}/reject` `{reason}` |
| Intercompany | `GET /intercompany-transactions?company_id=`, `POST /intercompany-transactions` (201), `GET /intercompany-transactions/{id}`, `POST …/{id}/approve`, `POST …/{id}/reject` `{reason}` |
| Treasury | `GET /treasury/cash-position?company_id=&as_at=` (company or group: omit company_id), `GET /treasury/liquidity-forecast?company_id=&as_at=&weeks=` (1-26, default 13) |
| AP / AR | payment batch create/update accepts `bank_account_id`; receipt draft accepts `bank_account_id`; responses add bank account code/name/currency; invoice detail adds `carrying_amount_minor` and `last_revaluation` |
| Journals | `JournalSummary.source` new values; GL approve/reject/post/reverse refuse them (409 `subledger_journal`) |
| Approvals | `GET /approvals` adds proposed revaluations, pending FX transactions and IC records awaiting the caller |

## Frontend contract
- Live destination **FX and Treasury** (`/treasury`; navigation id `fx`): tabs Cash position, Currencies and rates,
  Revaluation, Exposure, Contracts, FX transactions (conversions + realised-FX register), Liquidity, Intercompany.
  `?entity=` preserved; group view: cash position shows the group; other tabs ask for an entity.
- Rates: filters, table (pair, date, rate, type, source label "Synthetic (bar)" / "Synthetic (demo)" / "Entered"),
  add-rate form (`fx.rates.manage`), statement that lookups use the exact date only.
- Revaluation: list; new (period picker → preview: every item with account, currency, counterparty/bank, reference,
  transaction balance, carrying, closing rate, revalued, unrealised with gain/loss in text; totals; the journal lines
  it will propose) → Prepare; detail shows status "Proposed"/"Posted"/"Rejected", items, journal lines (txn 0 shown as
  "0.00 EUR (revaluation)"), journal link, who/when, Approve/Reject from `allowed_actions` with confirmation naming the
  net figure; SoD message for the preparer.
- Exposure: per currency (monetary assets, liabilities, net, value at the as-at rate), items, contract exposures
  ("Unbilled", "At signing rate", "At closing rate", "Movement since signing — not posted").
- Contracts: list, register form (milestones editable, amounts must add up), detail with milestones and link-invoice
  action, FX summary at an as-at date with every €2m figure labelled with a stable test id.
- FX transactions: list, new (sell/buy accounts, amounts, preview of journal and realised FX), detail with
  approve/reject; realised-FX register with totals and the ledger 7100 check.
- Liquidity: as-at, weeks, per currency table of buckets (opening, receipts, payments, closing; overdue first).
- Intercompany: list with both sides and agreement; new; approve/reject.
- AP payment batch form and AR receipt form: bank account select (code, name, currency); AR receipt allows a partial
  amount on a foreign invoice; invoice details show carrying amount and last revaluation.
- Money: integer minor units from strings; currency shown; gain/loss and Dr/Cr as text, not colour alone.

## Pieces and file ownership
Git: builders and critics run **no state-changing git commands**. The lead stages explicit paths only. Load:
`pytest -n 3`; **every full Pytest, Vitest or Playwright run goes through the suite lock**
`<build-notes folder>\run_locked.py`
(absolute Windows paths from PowerShell); one Playwright run at a time (ports 8100/5174); commands in the foreground.

| Piece | Owner files | Depends on |
|---|---|---|
| P1 Schema, ledger sources, rates, realised formula | `backend/migrations/versions/0005_day5_fx_treasury.py` (whole), `backend/app/models/**` (new `models/treasury.py`, `fx.py`, `ledger.py`, `payables.py`, `receivables.py`, `__init__.py`), `backend/app/engines/ledger/**`, `backend/app/engines/fx/{__init__,rates,realised}.py`, the import line in `engines/ap/payments.py` and `engines/ar/receipts.py`, `backend/tests/test_d5_schema*.py`, `test_d5_ledger*.py`, `test_fx_rates*.py`, migration-head/trigger-count pins in older tests | none |
| P2 FX position and revaluation engine | `backend/app/engines/fx/{conversion,positions,revaluation}.py`, `realised.py` (register function only), `backend/tests/test_fx_*.py` (not P1's), `backend/tests/fx_world.py`, `backend/tests/test_fx_bar_e.py` | P1 |
| P3 Settlement and banking FX | `backend/app/engines/ap/**`, `backend/app/engines/ar/**`, `backend/app/engines/banking/**`, their tests (`test_ap_*`, `test_ar_*`, `test_bank_*`), new `backend/tests/test_d5_settlement*.py`, `test_d5_bar_k.py` (K-J1, K-J2, BF-J1, A at engine level) | P1 |
| P4 Treasury engines | `backend/app/engines/treasury/**`, `backend/tests/test_treasury_*.py`, `backend/tests/test_d5_bar_contract.py` | P1, P2 (positions), P3 (receipts) for the bar test |
| P5 Seed `day05.1` and data quality | `backend/app/demo_data/**`, `backend/tests/test_seed*.py`, `test_data_quality*.py`, chart-count pins, `DEMO_DATA_SPECIFICATION.md` | P1 |
| P6 Day 5 API | `backend/app/api/**`, `schemas/**`, `services/**`, `permissions/**`, `main.py`, `backend/tests/test_api_*.py` (new `test_api_fx*.py`, `test_api_treasury*.py`, `test_api_d5_bar.py`), `api_factories.py`, `bar_journeys.py` (extend with the Day 5 walk), `docs/api/openapi.json` | P2-P5 |
| P7 Frontend FX and Treasury | `frontend/src/features/treasury/**`, `frontend/src/services/treasuryApi.ts`, `frontend/src/types/treasury.ts`, treasury entries in `App.tsx`/`navigation.ts`, approvals entries in `features/approvals/**`, GL source labels in `features/gl/**`, tests beside them | contract above (+ P6 for live runs) |
| P8 Frontend AP/AR bank choice | `frontend/src/features/ap/**`, `features/ar/**`, `frontend/src/types/{ap,ar}.ts`, `services/{apApi,arApi}.ts`, tests beside them | P3 contract (+ P6) |
| P9 Integration, e2e, scripts | `frontend/tests/e2e/**` (new `18-fx-bar-journey.spec.ts`, `19-d5-screens.spec.ts`, `support/d5.ts`, scenario loaders), `frontend/playwright.config.ts`, `scripts/**`, `docs/test-evidence/day-05/**` | P1-P8 |
| P10 Reference docs | `DATABASE_DESIGN.md`, `docs/database/**`, `API_SPECIFICATION.md`, `docs/video-series/video-05-fx-treasury.md`, `VIDEO_EVIDENCE_REGISTER.md` | P1-P8 |

The stage lead owns `README.md`, `PROJECT_STATUS.md`, `KNOWN_LIMITATIONS.md`, `ARCHITECTURE.md`, `CHANGELOG.md`,
`FINANCIAL_RULES.md`, `TEST_STRATEGY.md`, `docs/architecture/**` and `docs/stage-reports/**`.

### Notes for later days (from this plan)
- Day 6 extends `contracts` / `contract_milestones` (retention, variations, budgets); it must not rename them.
- Day 9: E-J1 is left **Proposed** in the e2e database; approve and post it through `/fx-revaluations/{id}/approve`
  between close attempts 1 and 2 (CC6 reads the revaluation/journal status).
