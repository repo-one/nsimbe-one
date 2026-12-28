# Day 5 backlog (non-blocking findings)

Non-blocking critic findings, logged under GAUNTLET LIMITS rule 5. They did not earn a round.

## P2 FX position and revaluation engine (round 1 critic)
- B5-P2-1 `test_fx_bar_e.py` / `fx_world.py` hard-code bar-adjacent inputs (K-J2 clearing rate "0.8660", dates
  2026-10-25/30, `BA-UK-EUR-01`); read them from the YAML (they are inputs, not asserted figures).
- B5-P2-2 Realised-FX register: the total and the "ledger 7100 movement" come from the same lines (near-tautology);
  the movement query has no posted-status filter; a payment with several 7100 lines repeats its settlement figures.

## P8 Frontend AP/AR bank choice (round 1 critic)
- B5-P8-1 Bank select: the "no usable account" message and the restricted/error states give the error-summary link
  no focusable target.
- B5-P8-2 The AR receipt form shows no carrying-cleared / realised-FX preview for a foreign part receipt (the server
  computes it on save; `OpenDocument` has no carrying fields).
- B5-P8-3 `AllocationRow.foreign` is dead; the bank hint says "the currency of the batch" for multi-currency batches.

## P3 Settlement and banking FX (round 1 critic)
- B5-P3-1 `test_a_foreign_currency_adjustment_needs_a_rate_for_the_period_end` relies on 2026-10-30 having no EUR rate;
  make the missing rate explicit in the test world.

## P1 Schema, ledger sources, rates (round 1 critic)
- B5-P1-1 `subledger._residue_line`: a proposal made only of transaction-0 foreign lines with a real functional
  imbalance gets an automatic "Rounding residue" line; skip the residue rule when every line has transaction 0.
- B5-P1-2 No trigger ties `fx_transactions.journal_id` / IC `from_/to_journal_id` to the record's company and source
  (fx_revaluations has one).
- B5-P8-4 (round 2) No test pins the "Carrying rate (synthetic)" / "Closing rate used (synthetic)" labels.
- B5-P8-5 (round 2) Fallback notice is a `role=status` that appears with its content (announced unreliably); no AR
  receipt test for the fallback/restricted bank-list states.
- B5-P8-6 (round 2) AP carrying fixture arithmetic inconsistent (4,000,000 × 0.8753 ≠ 3,501,234); cosmetic.

## P4 Treasury engines (round 1 critic)
- B5-P4-1 Contract FX summary counts only the 1100 item: retention held on 1110 in a foreign currency is left out of
  the debtor FX (Day 6 owns retention on contracts).
- B5-P4-2 Multi-allocation receipts: per-allocation realised FX is rounded separately and may differ by 1 minor unit
  from the ledger 7100 line.
- B5-P4-3 `contract_fx_summary` refuses (`rate_not_found`) an as-at date without a rate even for the non-FX figures.
- B5-P4-4 Liquidity forecast uses current AP open amounts, not as at the forecast date (stated in its assumptions).
- B5-P3-2 (round 2) `test_d5_settlement.py` uses bar rates "0.8650"/"0.8700" and the A payment date as inputs for
  invented amounts; read them from the YAML/CONVENTIONS.
- B5-P3-3 (round 2) The two-invoice stale-check fixture revalues the invoice net of its credit note; P2 stores
  invoice and note as separate items — use the production shape.
- B5-P4-5 (round 2) No sufficient-funds check on the IC lender's bank account; approvals (FX transaction, IC) do not
  re-check that the bank accounts are still active.
- B5-P4-6 (round 2) Milestone link does not check invoice date ≥ signing date or the invoice's project.
- B5-P4-7 (round 2) Two bank accounts on one GL account would double-count in cash/liquidity (stated; the seed gives
  each account its own GL).
- B5-P4-8 (round 2) `isinstance(x, int)` accepts `True` as an id; milestone `outstanding_minor` ignores credit notes.

## P5 Seed and data quality (round 1 critic)
- B5-P5-1 DQ revaluation check accepts `items_count` equal to all stored lines as well as non-zero items (ruling:
  non-zero only); no test with a zero-adjustment item.
- B5-P5-2 No unclaimed-journal DQ check for `fx_revaluation` journals (FX transactions and IC have one).
- B5-P5-3 Demo GBP→EUR rates imply EURGBP about 1 % away from the bar EURGBP rates on the bar dates; say so in the spec.

## P7 Frontend FX and Treasury (round 2 critic)
- B5-P7-1 As-at dates default to today, so EURGBP screens open on "no rate" outside the 8 bar dates (honest message);
  the IC borrower list shows only companies the lender can see; link-invoice candidates capped at 100 with no notice.
- B5-P7-2 (round 3) IC description requires 3 characters in the UI (API: 1); the cash-position note says only "Rates
  are synthetic." (shorter than the standard statement).
- B5-P7-3 (round 4) `Treasury.test.tsx:72` uses 0.8700 (a bar EURGBP rate) as a fixture rate; use a neutral rate.
- B5-P7-4 (round 4) Contract form maps `duplicate_contract`; the engine raises `duplicate_contract_number`, so the
  number field is not marked (the message is shown in the error summary).
- B5-P7-5 (round 4) The "recognised FX in the period" figure includes the unrealised part even while the revaluation
  is only proposed; say so in its note.

## P6 Day 5 API (round 1 critic)
- B5-P6-1 `test_api_d5_bar.py` hard-codes `date_from="2026-10-01"`; derive it from the revaluation period.
- B5-P6-2 A's figures `invoice_gbp_at_0_8650_minor`, `gbp_paid_at_0_8700_minor`, `project_lct_materials_cost_minor`
  are asserted by the Day 3 bar test and A-J1/A-J2 lines, not again in the Day 5 HTTP walk.
- B5-P6-3 Contract exposure in `/fx-exposure` is gated on `fx.read` only (all fx.read roles hold contracts.read today).
- B5-P6-4 Group cash for a caller with access to some companies: label the total as "listed companies"; IC detail
  shows the other company's side to a one-sided reader (types require both sides).

## P10 Reference docs (round 1 critic)
- B5-P10-1 Video 5 script: the 95-120 s unlimited-budget slot has only an unsourced placeholder; pacing too dense in
  the working-application section; no recording set-up for the October bar ledger in the demo database or for
  MPME's non-bar balances (the e2e builds them in a temp DB).
- B5-P10-2 (round 2) Stale pre-Day-5 statements without a supersession note: API_SPECIFICATION §10.14 (foreign
  receipts "settled in full", `partial_foreign_settlement`), §10.12 release "Cr 1010", §10.3 `PaymentBatchCreate`
  fields, response `bank_account_code` meaning at ~1402/1477; DATABASE_DESIGN §5 (seed day03.1, 33 accounts, 8
  rates, trigger count), §9.3 (no revaluation / full settlement), §9.8 (1010 CHECK), §10.11 ("still post to 1010").
- B5-P10-3 (round 2) Reset-path wording: the seed drops and recreates every trigger from `sqlite_master`, not from
  `_rate_triggers()`; Video 5 code shot shows "revalued less carrying" without "signed, Dr positive" (a liability
  gains when carrying exceeds revalued); "only an estimate" wording; shot-range and word-count slips.
- B5-P10-4 (round 2) `InvoiceBalance.open_carrying_minor` undocumented; liquidity assumptions paraphrased.

## P9 Integration, e2e (round 1 critic)
- B5-P9-1 E-J1 "source item" link (item ↔ journal line numbers) not asserted in the e2e; closing rate checked
  against the YAML, not against `/exchange-rates`.
- B5-P9-2 Refusal assertions match loose regexes on any alert (duplicate rate, second revaluation); approvals row
  only needs "Approve"; a step title in spec 19 is wrong.
- B5-P9-3 Keyboard coverage misses the contract form, link-invoice dialog and FX-transaction form; spec 18 runs at
  desktop only (by design); intercompany and liquidity only render in the e2e.
- B5-P9-4 (round 2) Remaining literal counts (register rows 2, item cards 3, 'FX revaluations (1)'), FXR prefixes
  and account codes 1020/1100/2100 in specs 18/19 and d5.ts; `toContainText(String(n))` item count; conditional
  skips when realised FX is 0; 403 checks without the error code.
- B5-P9-5 (round 2) Contract-detail screen test pins the "no rate for today" default (B5-P4-3); spec 06 header
  comment garbled.
- B5-P8-7 (round 3) Same `grid-cols-[max-content_1fr]` + nowrap amount pattern remains in the Debtor ageing
  per-invoice card, StatementPage details (no `min-w-0`/`break-words`) and `DocumentList` narrow cards; no overflow
  with current data; harden to `minmax(0,1fr)_auto` and add a unit test that the retention label wraps.
