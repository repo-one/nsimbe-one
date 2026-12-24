# Bar status

**Status: FROZEN**
**Bar version: v2** (v1 frozen 2026-11-16; v2 re-frozen 2026-11-16 after the GAAP review)
**Frozen on: 2026-11-16**
**Fable verdict (one check, Fable 5.2):** 309 figures checked: 306 agree, 0 differ, 3 input underspecified. All 3 underspecified inputs are now closed without changing any figure.
**Fable GAAP review (v1 → v2):** no posted figure wrong under GAAP; 1 classification error (retention captioned as a receivable), 12 warnings, 5 notes. All resolved by captions, stated inputs or stated simplifications. **No figure changed:** all 687 numeric values in the YAML are identical to v1.

Under PART 0A.3 step 6 and gauntlet limit 7, builders and critics never edit this folder. A suspected bar error stops the piece and goes to the product owner. A change needs the product owner's approval, then one Fable re-check of the changed scenario.

## Files

| File | Content |
|---|---|
| `CONVENTIONS.md` | Entities, FY, minor units, rounding `HALF_UP`, rate convention, FX policy, journal rules, tax scope, chart-of-accounts codes, §9 accounting policies and accepted simplifications |
| `scenario-A.md` / `.yaml` | International supplier invoice: €125,000, realised FX −£625.00 |
| `scenario-B.md` / `.yaml` | Contractor dispute: 140 of 160 h approved, payable £8,750.00 |
| `scenario-C.md` / `.yaml` | Customer retention: £500,000 invoice, retention £25,000.00, due £475,000.00, two £12,500.00 releases |
| `scenario-D.md` / `.yaml` | Bank reconciliation exceptions: 1 duplicate, 2 reference mismatches, £70.00 fees, £2,400.00 to suspense; difference £0.00 |
| `scenario-E.md` / `.yaml` | FX revaluation: net unrealised gain £5,644.45 (includes a HALF_UP exact-half case) |
| `scenario-F.md` / `.yaml` | Project overrun: EAC £10,750,000.00, ETC £3,550,000.00, margin £750,000.00 (6.52%) |
| `scenario-G.md` / `.yaml` | Payroll: gross £11,665.96, net £8,662.87, employer cost £14,161.63 (illustrative rules, not statutory) |
| `scenario-H.md` / `.yaml` | MCUK October 2026 close: blocked then closed; TB £4,287,854.66; profit £203,686.92 |
| `scenario-day2-materials-journal.md` / `.yaml` | £100,000.00 materials accrual (Dr 5100 / Cr 2160) and unbalanced-journal rejection (£1.00) |
| `scenario-day5-eur-2m-contract.md` / `.yaml` | €2m contract: realised FX +£2,500.00, unrealised +£1,950.00, unbilled exposure movement +£16,200.00 (not posted) |
| `FABLE_CHECK_v1.md` | Fable's full per-figure report (arithmetic) |
| `FABLE_GAAP_REVIEW_v1.md` | Fable's GAAP review of the accounting treatment, which led to v2 |
| `BAR_STATUS.md` | This file |

## How the check ran

1. Opus 5.5 fixed the inputs and worked every figure by hand (`scenario-*.md`). A Python Decimal script checked the arithmetic only.
2. Sonnet subagents transcribed the .md figures into YAML. A checker script confirmed that every foreign-currency line converts under `HALF_UP`, all 31 journals balance, every minor-unit value in the YAML matches the .md, and H's closing TB rebuilds exactly from the opening TB plus its 25 October journals.
3. One Fable 5.2 subagent reworked every figure from the YAML inputs and `CONVENTIONS.md` without the workings: 306 agree, 0 differ, 3 underspecified.

## Changes made after the Fable check (no figure changed)

| Fable point | Resolution |
|---|---|
| Underspecified: G, EMP-UK-0103 income tax (rounded or unrounded pension?) | Rule added to `CONVENTIONS.md` §3, `scenario-G.md` and `scenario-G.yaml`: a rounded component feeds later components at its rounded value. The bar figure £268.82 stands. |
| Underspecified: H close attempt 1 ledger state (twice) | Close sequence added as a fixed input: `scenario-H.md` §1.4 and `scenario-H.yaml` `inputs.close_sequence`. Expected outcome (blocked by CC6, CC8) stands. |
| FX sign formulas read asset-only | `CONVENTIONS.md` §5 now gives separate asset and liability formulas. |
| Revaluation lines fail a generic conversion check | `CONVENTIONS.md` §6 exempts revaluation lines from the conversion check. |
| Missing counterparty on some 1100/2100 lines | Counterparty dimensions added to H (L1–L9, SC-J1, BF-J1), C (C-J4, C-J6) and E (E-J1 lines 3, 6); rule added to `CONVENTIONS.md` §6. |
| B cut-off (3 September days expensed in October) | Stated as an accepted simplification in scenario B. |

Fable's other non-blocking notes (payroll journal has no cost-centre split; F is standalone and does not tie to H; D adjusting journals dated 31 Oct; illustrative revenue recognition) are already stated in the scenario files and need no change.

## Changes in v2 (from the Fable GAAP review; no figure changed)

| Finding | Change |
|---|---|
| 1 Error: retention is a contract asset (IFRS 15.107), not a receivable | 1110 renamed **Contract asset – retentions** in `CONVENTIONS.md` §8, scenario C and scenario H (TB, balance sheet, cash flow captions, .md and .yaml). Day 2 must create 1110 with this name. |
| 2 Retention due after one year | Scenario C and H balance sheet disclose £12,500.00 due after more than one year |
| 3, 11, 10, 15 H presentation | `CONVENTIONS.md` §5/§9 and scenario H state the policies: FX below operating profit; LCT site costs in overheads; project margin not meaningful; no ECL or holiday-pay accrual |
| 4, 5, 6 B cut-off and dispute | Scenario B: input "not on site 26–31 Oct" (no accrual needed); September days noted as prior-year cut-off; disputed £1,250.00 is a contingent liability, not provided (IAS 37) |
| 7 Monetary items | `CONVENTIONS.md` §5 lists 1110/1150/2150/2160 FX balances as monetary; unperformed contract value and advances are not revalued |
| 8 Day 5 label | "Month-end FX movement" relabelled **since signing**; YAML key renamed to `fx_movement_on_unbilled_exposure_since_signing_not_posted_minor` (value 1620000 unchanged) |
| 9 Transaction date | `CONVENTIONS.md` §4 states the GL-date simplification and the GRNI receipt-date rule |
| 12, 13 Progress measure | Cost-to-cost is the group policy (`CONVENTIONS.md` §9, scenario F); F input states no wasted cost or uninstalled materials |
| FY note | `CONVENTIONS.md` §2: MIEG and MPME share the 30 September year end |

Verification: the YAML checker re-ran with no errors (31 journals balance, conversions pass, H TB rebuilds from 25 journals). A numeric diff of every value in the 10 YAML files against v1 shows no change. The product owner waived the 0A.3 Fable re-check for v2 ("override whatever and move on"), because no figure changed.

## Open items for the product owner

**Closed.** the product owner said "keep the bar" on both items. The GAAP review found no reason to reopen either. For the record:

1. **F, reading of "a £10m project".** The bar takes £10m as the **original cost budget**, with contract value £11.5m. Fable calls this defensible but notes that the commoner reading is a £10m **contract value**. The cost-budget reading stays. The GAAP review found no problem with it: the contract is profitable and needs no provision. Reading £10m as the contract value would make F onerous, a different scenario. A loss-making F variant is a candidate for a later bar version.
2. **Financial year 1 October – 30 September.** H needs a clean period 1 (October 2026 = FY2026/27 P01) so its P&L opens at zero. Kept. Day 1 is configuring October–September periods. The GAAP review found no accounting reason against it.

Nothing blocks Day 2.
