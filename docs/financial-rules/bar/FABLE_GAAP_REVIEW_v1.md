# Fable GAAP review of bar v1

- **Reviewer:** Fable 5.2 (one pass, read-only), 2026-11-16.
- **Requested by:** the product owner.
- **Scope:** accounting treatment only. Arithmetic is covered by `FABLE_CHECK_v1.md`.
- **Framework:** UK-adopted IFRS, with FRS 102 and US GAAP differences noted. VAT, CIS, corporation tax and statutory payroll are out of scope.
- **Lead verification (Opus):** the findings that cite file content were checked against the files and match: H line 44 and lines 112/218, H's P&L layout at lines 198–209, Day 5 line 31, and CONVENTIONS lines 37 and 56. The £15,000 alternative in finding 8 recomputes correctly: €1.2m × (0.8725 − 0.8600).
- **Effect on the bar:** none. The bar stays frozen at v1. Applying any finding needs the product owner's approval, then one Fable re-check and a v2 re-freeze (0A.3 step 6).

## Overall verdict

No treatment produces a wrong posted figure. There is one classification error and eleven warnings, and every warning can be resolved by stating a simplification or fixing wording.

The one error: retention is captioned as a receivable, but IFRS 15 treats it as a contract asset. The amount does not change.

## Findings

| ID | Scenario | Severity | Bar treatment | GAAP | Recommended change | Figure change? |
|---|---|---|---|---|---|---|
| 1 | C, H | **Error** (classification) | Retention in 1110 is captioned "Retention receivable" | Retention that is conditional on certificates is a **contract asset**, not a receivable (IFRS 15.105, .107, .108; ASC 606 is the same; revised FRS 102 s23 applies from 1 Jan 2026) | Caption and map 1110 as "Contract asset – retentions". C-J3 and C-J5 reclasses stay as they are | No (captions in C and H) |
| 2 | C, H | Warning | All £25,000 of retention is shown as current | Current is acceptable under the operating-cycle rule (IAS 1.66(a)), but the amount due after 12 months must be disclosed (IAS 1.61) | Note "of which due after more than one year £12,500.00" | No |
| 3 | H | Warning | Project-level P&L does not hang together: TIU and CBE have revenue with no cost; LCT has £64k of revenue against about £1.03m of cost; H-J4 is a plug | Revenue follows progress (IFRS 15.39–41); a loss-making project prompts an onerous-contract test (IAS 37.66–69) | State that project margin is not meaningful in this fixture | No if stated |
| 4 | B, H | Warning | No accrual for Okafor's work on 26–31 Oct, though the assignment runs to 18 Dec | Cost is recognised as the service is received (IAS 1.27–28) | Add the input "no hours worked 26–31 Oct", or state it as a simplification | No if stated (yes, £2,500, if accrued) |
| 5 | B | Warning | Three September days are expensed in October (already disclosed) | This is a prior-year cut-off point, not an interim one | Add that a real close would accrue them at 30 Sep | No |
| 6 | B | Warning | The bar states as a rule that disputed hours create no liability | Whether to provide is a judgement under IAS 37.14–16 and .27–28 | Reword: no provision because the obligation is not probable; £1,250 is a contingent liability | No |
| 7 | Conventions §5 | Warning | Only bank, debtors and creditors are listed as monetary items | A foreign-currency contract asset, retention and accruals/GRNI are monetary; advances are non-monetary (IAS 21.8, .16; IFRIC 22) | Reword §5. The bar holds no foreign-currency balances of these kinds | No |
| 8 | Day 5 | Warning | "Month-end FX movement on unbilled exposure +£16,200" | It is measured from the signing rate, so it is the movement since signing. October's movement alone (from 0.8600) would be £15,000 | Relabel to "since signing" | No (label only) |
| 9 | A, Day 5, Conventions §4 | Warning | Transaction rate is taken at the invoice or GL date | The transaction date is when the item first qualifies for recognition, i.e. delivery or performance (IAS 21.22) | Declare GL date as a simplification; GRNI uses the receipt-date rate | No |
| 10 | H | Warning | All FX is shown below operating profit | No IAS 21 rule; trade FX is normally operating; IFRS 18.B65 from 2027 | State this as a presentation policy | No if stated |
| 11 | H | Warning | LCT electricity, site pay and depreciation sit in overheads | These are directly related contract costs, so cost of sales (IFRS 15.95–97; IAS 37.68A) | Declare as a simplification | No if stated |
| 12 | F, H | Warning | F uses cost-to-cost (input method); H-J4 uses a valuation (output method) | The same method must be used for similar obligations (IFRS 15.40) | Make F the policy and call H-J4 illustrative | No |
| 13 | F | Warning | All actual cost drives % complete | Wasted cost and uninstalled materials are excluded (IFRS 15.B19) | Add the input "none included" | No |
| 14 | A, Day 2 | Note | Materials are expensed on delivery | IAS 2 / IFRS 15.B19(b) | Optional disclosure | No |
| 15 | H | Note | No expected credit loss allowance and no holiday-pay accrual | IFRS 9.5.5.15; IAS 19.13 | Optional disclosure | No |
| 16 | H | Note | Employee loan repayment is shown as operating cash | Arguably investing (IAS 7.16(f)); immaterial | None | No |
| 17 | F | Note | Onerous test compares EAC with contract value | Correct (IAS 37.68A) | None | No |
| 18 | E, H | Note | Realised and unrealised FX are split | IFRS does not require the split (IAS 21.28), but it is useful | None | No |

## Open items

1. **F, "£10m project":** no concrete reason to reopen; keep the cost-budget reading.
   - The bar's reading makes F a profitable contract with no provision.
   - Reading £10m as the contract value would make F onerous: an expected loss of £750k, recognised in full under IAS 37.66–69. That is a different scenario, not a correction.
   - Fable suggests adding a loss-making F variant in a later bar version.
2. **Financial year October–September:** no GAAP reason against it; keep it.
   - Add to Conventions that MIEG and MPME share the 30 September year end, which consolidation needs (IFRS 10.B92–B93).

## Checked and found correct

- **A:** spot-rate recognition and realised FX against carrying amount; no embedded derivative.
- **B:** payable is based on approved hours.
- **C:** revenue is gross of retention; no financing component (IFRS 15.62(c)); reclass to debtors on certificate.
- **D:** reconciliation treatment, including suspense held as a liability.
- **E:** closing-rate revaluation of monetary items through P&L, with correct signs.
- **Day 5:** nothing posted at signing; settlement at carrying rate; unbilled amounts not revalued.
- **F:** EAC, ETC and cost-to-cost progress; contract asset netted per contract.
- **G:** journal structure; defined-contribution pension.
- **Day 2:** GRNI accrual; imbalance rejection.
- **H:** accruals, prepayment and depreciation; indirect cash flow; FX effect on cash (IAS 7.25, .28).
