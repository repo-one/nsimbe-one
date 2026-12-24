# Fable bar check (bar v1) - one-time independent check

Date: 2026-11-16. Checker: Fable 5.2 subagent.
Method: every figure reworked from the YAML `inputs` + `CONVENTIONS.md` (Decimal, HALF_UP) before comparing with `expected`. Author `.md` workings were opened only by narrow search, and only for the three points flagged below (G EMP-UK-0103 tax, H close sequence, F reading of "£10m").
Amounts are minor units unless a currency symbol is shown.

## Summary

| Scenario | Figures checked | agrees | differs | input underspecified |
|---|---|---|---|---|
| A | 11 | 11 | 0 | 0 |
| B | 12 | 12 | 0 | 0 |
| C | 17 | 17 | 0 | 0 |
| D | 29 | 29 | 0 | 0 |
| E | 11 | 11 | 0 | 0 |
| F | 24 | 24 | 0 | 0 |
| G | 61 | 60 | 0 | 1 |
| H | 112 | 110 | 0 | 2 |
| Day 2 materials journal | 13 | 13 | 0 | 0 |
| Day 5 EUR 2m contract | 19 | 19 | 0 | 0 |
| **Total** | **309** | **306** | **0** | **3** |

Counting rule: a journal whose every line agrees counts as one figure; each named figure, classification, TB row and statement line counts as one.

No arithmetic or posting error found. Three items are underspecified in the YAML (one payroll rounding basis; the close-attempt-1 state, which appears twice in H). The expected values are what I get under the most natural reading in each case, so the fix is to add wording to the inputs, not to change a number.

---

## Scenario A - International supplier invoice

| Figure | Expected | Mine | Verdict |
|---|---|---|---|
| A-J1 (Dr 5100 / Cr 2100, EUR 12,500,000 @ 0.8650 = 10,812,500; totals) | as YAML | same | agrees |
| A-J2 (Dr 2100 EUR 12,500,000 @ 0.8650 = 10,812,500; Dr 7100 62,500; Cr 1010 10,875,000) | as YAML | same | agrees |
| invoice_amount_eur_minor | 12500000 | 200 t x 625.00 = 12500000 | agrees |
| invoice_gbp_at_0_8650_minor | 10812500 | 10812500 | agrees |
| project_lct_materials_cost_minor | 10812500 | 10812500 | agrees |
| open_po_commitment_after_invoice_eur_minor | 0 | 0 | agrees |
| gbp_paid_at_0_8700_minor | 10875000 | 10875000 | agrees |
| realised_fx_minor | -62500 | -62500 (loss: liability settled for more GBP than carrying) | agrees |
| supplier_balance_after_payment_minor | 0 | 0 | agrees |
| bank rec BT-1005 matched_to | PAY-UK-3310 | PAY-UK-3310 | agrees |
| bank rec BT-1005 difference_minor | 0 | 0 | agrees |

## Scenario B - Contractor dispute

| Figure | Expected | Mine | Verdict |
|---|---|---|---|
| B-J1 (Dr 5200 / Cr 2100, 875,000) | as YAML | same | agrees |
| B-J2 (Dr 2100 / Cr 1010, 875,000) | as YAML | same | agrees |
| hours_submitted / approved / disputed (3) | 160.0 / 140.0 / 20.0 | same | agrees |
| submitted_value_not_posted_minor | 1000000 | 160 x 62.50 | agrees |
| approved_hours_payable_minor | 875000 | 140 x 62.50 | agrees |
| disputed_value_not_posted_minor | 125000 | 20 x 62.50 | agrees |
| project_lct_subcontractor_cost_minor | 875000 | 875000 | agrees |
| amount_paid_minor | 875000 | 875000 | agrees |
| contractor_balance_after_payment_minor | 0 | 0 | agrees |
| timesheet_status | partially approved; 20.00 h disputed | same | agrees |

## Scenario C - Customer retention

| Figure | Expected | Mine | Verdict |
|---|---|---|---|
| C-J1 (Dr 1100 47,500,000; Dr 1110 2,500,000; Cr 4000 50,000,000) | as YAML | same | agrees |
| C-J2 (Dr 1010 / Cr 1100 47,500,000) | as YAML | same | agrees |
| C-J3, C-J5 (Dr 1100 / Cr 1110 1,250,000 each) (2) | as YAML | same | agrees |
| C-J4, C-J6 (Dr 1010 / Cr 1100 1,250,000 each) (2) | as YAML | same | agrees |
| amount_invoiced_gross_minor | 50000000 | 50000000 | agrees |
| retention_5pct_minor | 2500000 | 2500000 | agrees |
| amount_due_inv_uk_1195_minor | 47500000 | 47500000 | agrees |
| receipt_2026_10_30_minor | 47500000 | 47500000 | agrees |
| trade_debtor_inv_uk_1195_after_receipt_minor | 0 | 0 | agrees |
| retention_held_2026_10_31_minor | 2500000 | 2500000 | agrees |
| release_1 / held after release 1 (2) | 1250000 / 1250000 | same | agrees |
| release_2 / held after release 2 (2) | 1250000 / 0 | same | agrees |
| total_cash_received_for_invoice_minor | 50000000 | 47,500,000 + 2 x 1,250,000 | agrees |

## Scenario D - Bank reconciliation exception

| Figure | Expected | Mine | Verdict |
|---|---|---|---|
| D-J1 (Dr 6500 / Cr 1010: 2,500 and 4,500; totals 7,000) | as YAML | same | agrees |
| D-J2 (Dr 1010 / Cr 2900 240,000) | as YAML | same | agrees |
| Duplicate excluded (R0) | S03 / BT-1002 | S03 | agrees |
| Auto-matches (R1) (5) | S01-L1, S02-L2, S06-L4, S08-L5, S09-L6 | same | agrees |
| Reference mismatches (R2) (2) | S04-L3, S10-L7 | same | agrees |
| Bank fees (R3) (2) | S07 -2500, S11 -4500 | same | agrees |
| Unmatched bank (R4) | S05 240000 | same | agrees |
| Unpresented payment (R5) | L8 -1260000 | same | agrees |
| Deposit in transit (R5) | L9 980000 | same | agrees |
| Statement rows imported | 11 | 11 | agrees |
| Duplicate rows excluded | 1 | 1 | agrees |
| Statement closing balance | 161139713 | 125,000,000 + 36,139,713 (non-duplicate rows) = 161139713 | agrees |
| Ledger balance before adjustments | 160626713 | 125,000,000 + 35,626,713 | agrees |
| Unadjusted difference (bank - ledger) | 513000 | 513000 | agrees |
| Auto-matched pairs count | 5 | 5 | agrees |
| Reference-mismatch count | 2 | 2 | agrees |
| Bank fees total | 7000 | 7000 | agrees |
| Unmatched to suspense | 240000 | 240000 | agrees |
| Unpresented payments | 1260000 | 1260000 | agrees |
| Deposits in transit | 980000 | 980000 | agrees |
| Adjusted ledger balance | 160859713 | 160,626,713 - 7,000 + 240,000 | agrees |
| Reconciled bank balance | 160859713 | 161,139,713 - 1,260,000 + 980,000 | agrees |
| Unreconciled difference | 0 | 0 | agrees |

## Scenario E - FX revaluation

| Figure | Expected | Mine | Verdict |
|---|---|---|---|
| E-J1 (6 lines: Dr 1020 387,500 / Cr 7200; Dr 1100 195,000 / Cr 7200; Dr 7200 18,055 / Cr 2100; totals 600,555; status Proposed) | as YAML | same | agrees |
| e1_revalued_minor | 65437500 | 75,000,000 x 0.8725 | agrees |
| e1_unrealised_fx_minor | 387500 | 65,437,500 - 65,050,000 | agrees |
| e2_revalued_minor | 26175000 | 30,000,000 x 0.8725 | agrees |
| e2_unrealised_fx_minor | 195000 | 26,175,000 - 25,980,000 | agrees |
| e3_revalued_minor | 3500645 | 4,012,200 x 0.8725 = 3,500,644.5 -> HALF_UP 3500645 | agrees |
| e3_unrealised_fx_minor | -18055 | -(3,500,645 - 3,482,590), loss on a liability | agrees |
| net_unrealised_fx_7200_minor | 564445 | 387,500 + 195,000 - 18,055 | agrees |
| journal_total_dr_eq_cr_minor | 600555 | 600555 | agrees |
| journal_status | Proposed | Proposed | agrees |
| items_revalued | 3 | 3 | agrees |

Carrying amounts tie: E1 = H opening 1020 (21,500,000) + K-J2 (43,550,000); E2 = K-J1 less K-J2 debtor credit; E3 = BF-J1 in H (4,012,200 x 0.8680 = 3,482,589.6 -> 3482590).

## Scenario F - Project overrun

| Figure | Expected | Mine | Verdict |
|---|---|---|---|
| contract_value_minor | 1150000000 | input | agrees |
| original_budget_minor | 1000000000 | input | agrees |
| original_margin_minor | 150000000 | 150000000 | agrees |
| original_margin_pct | 13.04 | 13.0435 -> 13.04 | agrees |
| actual_cost_to_date_minor | 720000000 | breakdown sums to 720000000 | agrees |
| open_commitments_minor | 310000000 | breakdown sums to 310000000 | agrees |
| actual_plus_committed_minor | 1030000000 | 1030000000 | agrees |
| actual_plus_committed_over_original_budget_minor | 30000000 | 30000000 | agrees |
| overrun_flag | true | true | agrees |
| uncommitted_estimate_to_complete_minor | 45000000 | input | agrees |
| revised_estimated_total_cost_eac_minor | 1075000000 | 720m + 310m + 45m (pence) | agrees |
| cost_to_complete_etc_minor | 355000000 | EAC - actual | agrees |
| forecast_overrun_vs_budget_minor | 75000000 | 75000000 | agrees |
| forecast_overrun_pct_of_budget_pct | 7.50 | 7.50 | agrees |
| revised_forecast_margin_minor | 75000000 | 75000000 | agrees |
| revised_margin_pct | 6.52 | 6.5217 -> 6.52 | agrees |
| margin_erosion_minor | 75000000 | 75000000 | agrees |
| margin_erosion_pp | 6.52 | 13.0435 - 6.5217 = 6.5217 -> 6.52 (from unrounded) | agrees |
| onerous_contract_provision_minor | 0 | 0 (EAC < contract value) | agrees |
| percent_complete_cost_to_cost_pct | 66.98 | 66.9767 -> 66.98 | agrees |
| earned_revenue_to_date_minor | 770232558 | 1,150,000,000 x 720/1075 = 770,232,558.14 -> 770232558 | agrees |
| earned_margin_to_date_minor | 50232558 | 50232558 | agrees |
| billed_to_date_minor | 750000000 | input | agrees |
| contract_asset_under_billed_minor | 20232558 | 20232558 | agrees |

## Scenario G - Payroll adjustment

| Figure | Expected | Mine | Verdict |
|---|---|---|---|
| EMP-UK-0012: salary 450000, overtime 49846, allowances 25000, gross 524846, ee pension 26242, tax 78771, ee NIC 33604, other 0, net 386229, er NIC 72477, er pension 41988, er cost 639311 (12) | as YAML | same | agrees |
| EMP-UK-0047: 350000, 0, 40000, 390000, 19500, 53150, 22816, 15000, 279534, 52250, 31200, 473450 (12) | as YAML | same | agrees |
| EMP-UK-0103: salary 237500, overtime 14250, allowances 0, gross 251750, ee pension 12588, ee NIC 11756, other 0, net 200524, er NIC 31512, er pension 20140, er cost 303402 (11) | as YAML | same | agrees (net and cost conditional on the tax row below) |
| EMP-UK-0103 income_tax_minor | 26882 | 26882 using the rounded pension (125.88); 26883 using the unrounded pension (125.875) | input underspecified |
| Totals: salary 1037500, overtime 64096, allowances 65000, gross 1166596, ee pension 58330, tax 158803, ee NIC 68176, other 15000, net 866287, er NIC 156239, er pension 93328, er cost 1416163 (12) | as YAML | same | agrees (tax and net conditional on the row above) |
| G-J1 (Dr 6000 1,037,500; 6010 64,096; 6020 65,000; 6100 156,239; 6110 93,328; Cr 2210 383,218; 2220 151,658; 1190 15,000; 2230 866,287; totals 1,416,163) | as YAML | same | agrees |
| G-J2 (Dr 2230 / Cr 1010 866,287) | as YAML | same | agrees |
| gross_pay / overtime / allowances (3) | 1166596 / 64096 / 65000 | same | agrees |
| total_employee_deductions_minor | 300309 | 58,330 + 158,803 + 68,176 + 15,000 | agrees |
| net_pay_minor | 866287 | 866287 | agrees |
| employer_nic / employer_pension (2) | 156239 / 93328 | same | agrees |
| total_employer_cost_minor | 1416163 | 1416163 | agrees |
| paye_and_nic_payable_at_31_oct_minor | 383218 | 158,803 + 68,176 + 156,239 | agrees |
| pension_payable_at_31_oct_minor | 151658 | 58,330 + 93,328 | agrees |
| net_wages_payable_after_payment_minor | 0 | 0 | agrees |

### Underspecified: EMP-UK-0103 income tax

- Rule in the YAML: tax = 20% x max(0, gross - employee pension - 1,047.50). CONVENTIONS section 3 says to round once per payroll component and that intermediate values "are carried exactly and never rounded first".
- EMP-UK-0103 employee pension is 5% x 2,517.50 = 125.875, an exact half, rounded to 125.88.
  - Tax on the rounded pension component: 20% x (2,517.50 - 125.88 - 1,047.50) = 268.824 -> **268.82** (the bar).
  - Tax on the unrounded pension: 20% x (2,517.50 - 125.875 - 1,047.50) = 268.825 -> **268.83**.
- Neither the YAML rule nor the conventions says whether a rounded component feeding another component counts as an "intermediate value". The author's workings use the rounded 125.88 but that choice is only in the `.md`, which tests do not load.
- I think the bar value (26882) is the right one: tax should be computed on the pension actually deducted. But a builder following "never rounded first" literally gets 26883, then net pay 200523, total net 866286, 2210 = 383219, and that breaks D line L5 / BT-1007 (866287) and H.
- What is missing: one sentence in `illustrative_rules` (and ideally CONVENTIONS section 3), e.g. "Where a component is the basis of another component (gross pay, employee pension), the rounded component is used." Gross pay is unaffected in this data (overtime rounded vs unrounded gives the same downstream pennies for all three employees); only this one figure moves.

## Scenario H - Month-end close

| Figure | Expected | Mine | Verdict |
|---|---|---|---|
| Journals L1, L2, L3, L8, L9 (5) | as YAML | same | agrees |
| SC-J1 (Dr 5200 / Cr 2100 88,000,000) | as YAML | same | agrees |
| BF-J1 (Dr 5100 / Cr 2100 EUR 4,012,200 @ 0.8680 = 3,482,590) | as YAML | same | agrees |
| H-J1 (Dr 6300 / Cr 2150 320,000) | as YAML | same | agrees |
| H-J2 (Dr 6700 / Cr 1200 150,000) | as YAML | 1,800,000 / 12 | agrees |
| H-J3 (Dr 6800 / Cr 1510 1,000,000) | as YAML | 60,000,000 / 60 | agrees |
| H-J4 (Dr 1150 / Cr 4000 6,400,000) | as YAML | same | agrees |
| H-J5 (Dr 2900 / Cr 1210 240,000) | as YAML | same | agrees |
| journals_from_other_scenarios (13 listed; every October journal in A, B, C, D, E, G, day5 is included, none from November or later) | as YAML | same set | agrees |
| Closing TB, 29 rows (1010 160859713 Dr; 1020 65437500 Dr; 1100 26175000 Dr; 1110 2500000 Dr; 1150 6400000 Dr; 1190 150000 Dr; 1200 1200000 Dr; 1500 60000000 Dr; 1510 13000000 Cr; 2100 91500645 Cr; 2150 320000 Cr; 2210 383218 Cr; 2220 151658 Cr; 3000 100000000 Cr; 3100 96998000 Cr; 4000 125680000 Cr; 5100 14295090 Dr; 5200 88875000 Dr; 6000 1037500; 6010 64096; 6020 65000; 6100 156239; 6110 93328; 6300 320000; 6500 7000; 6700 150000; 6800 1000000 Dr; 7100 187500 Cr; 7200 564445 Cr) (29) | as YAML | rebuilt from opening TB + all 25 October journals: every row identical | agrees |
| Closing TB totals | 428785466 / 428785466 | 428785466 / 428785466 | agrees |
| Zero-balance accounts | 1210, 2160, 2230, 2900 | same | agrees |
| P&L, 15 lines (revenue 125680000; materials -14295090; subcontract -88875000; gross profit 22509910; payroll -1416163; utilities -320000; bank charges -7000; insurance -150000; depreciation -1000000; operating profit 19616747; realised FX 187500; unrealised FX 564445; PBT 20368692; tax 0; profit 20368692) (15) | as YAML | same | agrees |
| Balance sheet, 20 lines (PPE net 47000000; NCA 47000000; debtors 26175000; retention 2500000; contract asset 6400000; loans 150000; prepayments 1200000; cash 226297213; current assets 262722213; total assets 309722213; creditors -91500645; accruals -320000; PAYE/NIC -383218; pension -151658; current liabilities -92355521; net assets 217366692; share capital 100000000; RE b/f 96998000; profit 20368692; total equity 217366692) (20) | as YAML | same | agrees |
| Cash flow, 20 lines (profit 20368692; depreciation 1000000; unrealised FX on cash -387500; debtors -21595000; retention -2500000; contract asset -6400000; loans 15000; prepayments 150000; deposits 240000; creditors 87663645; accruals 320000; payroll liabilities 534876; operating 79409713; investing 0; financing 0; before FX 79409713; FX effect 387500; net increase 79797213; opening cash 146500000; closing cash 226297213) (20) | as YAML | same; cross-check 1010 +35,859,713 and 1020 +43,937,500 = 79,797,213 | agrees |
| close_attempts.attempt_1 | blocked, failing [CC6, CC8] | cannot be derived from the YAML inputs; given the sequence in the author's .md I get the same | input underspecified |
| close_attempts.attempt_2 | passed, Closed | all nine controls pass once every listed journal is posted | agrees |
| figures list: "Close attempt 1" | Blocked by CC6 and CC8 | same point as above | input underspecified |
| figures list: remaining 10 (attempt 2; TB total 428785466; revenue 125680000; gross profit 22509910; operating profit 19616747; profit 20368692; total assets 309722213; net assets 217366692; cash 226297213; net increase in cash 79797213) (10) | as YAML | same | agrees |

### Underspecified: close attempt 1

- The YAML inputs give the nine controls and the full list of October journals, but not the ledger state at the moment of attempt 1. Which controls fail depends entirely on which journals are posted at that moment.
- The author's `.md` section 2.1 fixes it: attempt 1 is made with E-J1 still Proposed and before H-J5, with everything else (including D-J1 and D-J2) posted. Under that sequence I agree: CC6 fails (revaluation not posted) and CC8 fails (2900 = 240,000 Cr); CC1-CC5, CC7 and CC9 pass.
- What is missing: the sequence in the YAML `inputs`, e.g. a `close_sequence` block: "attempt 1 is made after every October journal is posted except E-J1 (status Proposed) and H-J5; attempt 2 after E-J1 is approved and posted and H-J5 is posted". Without it a test loading only the YAML cannot reproduce [CC6, CC8] (for example, if D-J2 were also unposted, CC2 would fail and CC8 would pass).

## Day 2 - GBP 100,000 materials journal

| Figure | Expected | Mine | Verdict |
|---|---|---|---|
| MJ-UK-2026-11-0001 (Dr 5100 / Cr 2160 10,000,000; Posted) | as YAML | same | agrees |
| MJ-UK-2026-11-0002 (Dr 10,000,000 / Cr 9,999,900; Rejected) | as YAML | same | agrees |
| Trial balance rows 5100 Dr, 2160 Cr (2) | 10000000 each | same | agrees |
| mj_0001_total_debits / credits (2) | 10000000 / 10000000 | same | agrees |
| mj_0001_final_status | Posted | Posted | agrees |
| tb_5100_dr / tb_2160_cr / tb_totals (3) | 10000000 each | same | agrees |
| mj_0002_validation | Rejected: unbalanced | same | agrees |
| mj_0002_imbalance_dr_minus_cr_minor | 100 | 100 | agrees |
| mj_0002_ledger_impact_minor | 0 | 0 | agrees |

## Day 5 - EUR 2m construction contract

| Figure | Expected | Mine | Verdict |
|---|---|---|---|
| K-J1 (Dr 1100 / Cr 4000 EUR 80,000,000 @ 0.8660 = 69,280,000) | as YAML | same | agrees |
| K-J2 (Dr 1020 EUR 50,000,000 @ 0.8710 = 43,550,000; Cr 1100 EUR 50,000,000 @ 0.8660 = 43,300,000; Cr 7100 250,000) | as YAML | same | agrees |
| contract_value_eur_minor | 200000000 | milestones sum to 200000000 | agrees |
| contract_gbp_at_signing_reference_minor | 171800000 | 171800000 | agrees |
| m1_invoiced_eur / gbp (2) | 80000000 / 69280000 | same | agrees |
| receipt_eur / receipt_gbp_at_0_8710 (2) | 50000000 / 43550000 | same | agrees |
| debtor_cleared_at_carrying_rate_minor | 43300000 | 43300000 | agrees |
| realised_fx_minor | 250000 | 250000 (gain) | agrees |
| open_debtor_at_31_oct_eur_minor | 30000000 | 30000000 | agrees |
| open_debtor_carrying_before_revaluation_minor | 25980000 | 25980000 | agrees |
| open_debtor_revalued_at_0_8725_minor | 26175000 | 26175000 | agrees |
| unrealised_fx_on_debtor_minor | 195000 | 195000 | agrees |
| unbilled_contract_value_eur_minor | 120000000 | 120000000 | agrees |
| unbilled_exposure_at_signing_rate_minor | 103080000 | 103080000 | agrees |
| unbilled_exposure_at_closing_rate_minor | 104700000 | 104700000 | agrees |
| month_end_fx_movement_on_unbilled_exposure_not_posted_minor | 1620000 | 1620000 | agrees |
| recognised_fx_from_contract_in_october_minor | 445000 | 250,000 + 195,000 | agrees |

---

## Cross-scenario ties (all hold)

- D ledger lines L4 / L5 / L6 / L7 = A-J2 bank credit 10,875,000 / G net pay 866,287 / B payment 875,000 / C receipt 47,500,000.
- D opening ledger 125,000,000 = H opening 1010; D adjusted ledger 160,859,713 = H closing 1010.
- E carrying amounts = H opening 1020 + K-J2, K-J1 less K-J2, and BF-J1.
- E-J1 net 564,445 = H 7200; A loss 62,500 and K gain 250,000 net to H 7100 187,500 Cr.
- H 1100 closing 26,175,000 = the revalued Noordzee debtor only (Harbour and Thameside fully collected); H 2100 closing 91,500,645 = Midland 88,000,000 + Bayern revalued 3,500,645.
- H 1020 ledger EUR 750,000.00 = statement EUR 750,000.00 (CC3).
- H includes exactly the October journals of the other scenarios; C-J3 to C-J6 and the Day 2 journals are correctly excluded.

## Accounting observations

1. **Blocking (wording, not a number): G income-tax basis.** See the underspecified item above. One sentence is needed saying components feed other components at their rounded value. The current figure 26882 should stay.
2. **Blocking (wording, not a number): H close sequence missing from the YAML.** See above. Add the sequence to `inputs`; the expected outcome [CC6, CC8] should stay.
3. **Non-blocking, for the product owner to confirm: F reading of "A £10m project".** Section 4.3 says "A £10m project with actual and committed expenditure exceeding the original forecast". The bar reads £10m as the original cost budget and sets the contract value at £11.5m. The more common reading of "a £10m project" is a £10m contract value. The author's reading is defensible (it makes "exceeding the original forecast" work directly against the £10m and 0A.3 lists the original budget as an open input), and the arithmetic is right for the inputs chosen, but the choice changes every F figure, so it should be a conscious sign-off.
4. **Non-blocking: FX sign formulas in CONVENTIONS section 5 are asset-oriented.** "Realised FX = GBP settled - GBP carrying" and "Unrealised FX = revalued - carrying" give a positive number for the scenario A creditor (+62,500) and E3 creditor (+18,055), yet both are losses and the bar correctly shows -62500 and -18055. The "positive = gain" line resolves it, but a builder coding the formula literally will get the wrong sign for liabilities. Suggest adding "for liabilities the sign is reversed".
5. **Non-blocking: revaluation line rate.** E-J1 lines 1, 3 and 6 carry txn amount 0 with rate 0.8725 and a non-zero functional amount. This is the stated convention (section 6), but a generic validator "functional = HALF_UP(txn x rate)" will reject these lines; builders need an explicit exemption for revaluation lines.
6. **Non-blocking: counterparty dimensions are incomplete on control-account lines.** BF-J1 and SC-J1 (2100), L1-L9 (1100/2100), and C-J4/C-J6 (1100 credit, invoice only) have no supplier/customer dimension, while A, B, C-J1 and K do. CC4 and CC5 (sub-ledger = control) need a counterparty on every 1100/2100 line; tests that assert `dimensions` exactly would enforce the gaps.
7. **Non-blocking: payroll journal carries no cost-centre or project dimension** although each employee has a cost centre, and the LCT site manager's cost goes to overheads (6000) rather than project cost. Acceptable as illustrative; note it if Day 7 expects cost-centre reporting.
8. **Non-blocking: B cut-off.** The timesheet period starts 2026-09-28, so three working days fall in September (the closed prior financial year), but the whole £8,750.00 is expensed on 2026-10-26 and H states there are no opening accruals. Immaterial and consistent across B and H, but strictly a cut-off simplification.
9. **Non-blocking: F does not tie to the H ledger.** F reports a BTH contract asset (under-billing) of £202,325.58 at 2026-10-31, but H's 1150 balance at that date is £64,000.00 (LCT only) and H has no BTH postings. F has no journals, so nothing breaks, but F is a standalone project-reporting fixture, not something the Day 8 report can derive from the H ledger.
10. **Non-blocking: GL dates of bank-driven journals.** D-J1 (charges dated 26 and 31 Oct on the statement) and D-J2 (credit dated 19 Oct) are all GL-dated 2026-10-31. Fine for the month-end result; note it if any test asserts daily bank balances.
11. **Non-blocking: revenue recognition is illustrative** (C gross at invoice, K at milestone invoice, H-J4 by surveyor's valuation, F cost-to-cost). All are labelled as such in the fixtures; no IFRS 15 claim is made.
12. No wrong account, wrong side or wrong carrying amount found. Realised FX in A and K-J2 and unrealised FX in E are measured against the correct carrying amounts; every journal balances in functional currency; every foreign-currency line converts to the stated functional amount under HALF_UP.
