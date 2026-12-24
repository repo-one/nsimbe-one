# Scenario D — Bank reconciliation exception (bar v2)

October 2026 reconciliation of MCUK's GBP operating account (ledger 1010) with normal transactions, fees, a duplicate, unmatched items and incorrect references. The system must find every difference. Conventions: `CONVENTIONS.md`.

Bar items: Day 4, Day 9 (via H), Day 10.

## 1. Fixed inputs

**Account:** MCUK, ledger account 1010 Bank – GBP operating account, bank account `BA-UK-GBP-01`, GBP. Statement period 2026-10-01 to 2026-10-31.

**Opening position:** 30 Sep 2026 ledger balance £1,250,000.00 = bank statement balance £1,250,000.00; no reconciling items brought forward.

**Ledger cash book lines posted to 1010 in October** (already posted by AP, AR, payroll and scenarios A, B, C, G):

| ID | Date | Reference | Description | Amount (GBP) |
|---|---|---|---|---|
| L1 | 2026-10-02 | INV-UK-1187 | Receipt, Harbour Retail Ltd | +36,000.00 |
| L2 | 2026-10-06 | PAY-UK-3301 | Payment, Kestrel Scaffolding Ltd | −18,450.00 |
| L3 | 2026-10-14 | PAY-UK-3302 | Payment, Northgate Plant Hire Ltd | −7,320.00 |
| L4 | 2026-10-26 | PAY-UK-3310 | Payment, Rheinstahl Baustoffe GmbH (scenario A) | −108,750.00 |
| L5 | 2026-10-28 | PAYROLL-UK-2026-10 | October net pay (scenario G) | −8,662.87 |
| L6 | 2026-10-30 | PAY-UK-3312 | Payment, Okafor Site Services Ltd (scenario B) | −8,750.00 |
| L7 | 2026-10-30 | INV-UK-1195 | Receipt, Thameside Developments Ltd (scenario C) | +475,000.00 |
| L8 | 2026-10-30 | PAY-UK-3315 | Payment, Apex Electrical Ltd | −12,600.00 |
| L9 | 2026-10-31 | INV-UK-1179 | Receipt, Harbour Retail Ltd | +9,800.00 |

**Imported bank statement file** (11 rows; stated closing balance on the statement **£1,611,397.13**):

| Row | Bank txn ID | Date | Statement reference | Amount (GBP) |
|---|---|---|---|---|
| S01 | BT-1001 | 2026-10-02 | HARBOUR RETAIL INV-UK-1187 | +36,000.00 |
| S02 | BT-1002 | 2026-10-06 | PAY-UK-3301 KESTREL SCAFFOLDING | −18,450.00 |
| S03 | BT-1002 | 2026-10-06 | PAY-UK-3301 KESTREL SCAFFOLDING | −18,450.00 |
| S04 | BT-1003 | 2026-10-14 | PAY-UK-3320 NORTHGATE PLANT | −7,320.00 |
| S05 | BT-1004 | 2026-10-19 | BACS CREDIT 77812 | +2,400.00 |
| S06 | BT-1005 | 2026-10-26 | PAY-UK-3310 RHEINSTAHL EUR125000.00 FX0.8700 | −108,750.00 |
| S07 | BT-1006 | 2026-10-26 | INTL PAYMENT CHARGE PAY-UK-3310 | −25.00 |
| S08 | BT-1007 | 2026-10-28 | PAYROLL-UK-2026-10 BACS | −8,662.87 |
| S09 | BT-1008 | 2026-10-30 | PAY-UK-3312 OKAFOR SITE SERVICES | −8,750.00 |
| S10 | BT-1009 | 2026-10-30 | THAMESIDE PROPERTY APP 7 | +475,000.00 |
| S11 | BT-1010 | 2026-10-31 | ACCOUNT MAINTENANCE FEE OCT | −45.00 |

**Matching rules** (applied in this order; deterministic):

- **R0 Duplicate import.** A row whose bank transaction ID equals an earlier row's ID is a duplicate: exclude it and raise exception `duplicate_import`. Check: opening + non-duplicate rows = stated closing balance.
- **R1 Auto-match.** One statement row to one ledger line when the amounts are equal (same sign), the dates are no more than 3 calendar days apart, and the ledger reference appears in the statement reference (case-insensitive, spaces collapsed).
- **R2 Reference mismatch.** Amounts equal and dates ≤ 3 days apart but the ledger reference does not appear: raise `reference_mismatch` with the proposed pair. It needs a manual match with a reason; it is never auto-matched.
- **R3 Bank fee.** Remaining statement rows whose reference contains `FEE` or `CHARGE`: raise `bank_fee`; propose a journal Dr 6500 / Cr 1010.
- **R4 Unmatched bank item.** Any other remaining statement row: raise `unmatched_bank`; post to 2900 Suspense pending investigation.
- **R5 Unmatched ledger item.** Remaining ledger lines are timing differences: payments = `unpresented_payment`, receipts = `deposit_in_transit`. No journal.

Manual matches confirmed by the reconciler on 2026-10-31: S04↔L3, reason "bank reference transposed 3302→3320"; S10↔L7, reason "customer quoted its own application number; amount and date agree to INV-UK-1195".

## 2. Workings

**Step 1. Duplicate check (R0).** S03 repeats bank txn ID BT-1002 → duplicate, excluded.
Sum of all 11 rows = +513,400.00 receipts − 170,452.87 payments = +342,947.13 → opening + rows = 1,592,947.13 ≠ stated 1,611,397.13. Difference 18,450.00 = S03.
Sum of the 10 rows excluding S03: receipts 36,000.00 + 2,400.00 + 475,000.00 = 513,400.00; payments 18,450.00 + 7,320.00 + 108,750.00 + 25.00 + 8,662.87 + 8,750.00 + 45.00 = 152,002.87. Opening 1,250,000.00 + 513,400.00 − 152,002.87 = **1,611,397.13** = stated closing. ✓

**Step 2. Auto-match (R1).** S01↔L1, S02↔L2, S06↔L4, S08↔L5, S09↔L6. 5 pairs, total +36,000.00 − 18,450.00 − 108,750.00 − 8,662.87 − 8,750.00 = −108,612.87.

**Step 3. Reference mismatch (R2).** S04 (PAY-UK-3320) vs L3 (PAY-UK-3302), −7,320.00, same date. S10 (no invoice ref) vs L7 (INV-UK-1195), +475,000.00, same date. 2 exceptions; both then manually matched.

**Step 4. Fees (R3).** S07 −25.00, S11 −45.00. Total **£70.00**. Journal D-J1.

**Step 5. Unmatched bank (R4).** S05 +2,400.00 "BACS CREDIT 77812", payer unknown. Journal D-J2 to suspense.

**Step 6. Unmatched ledger (R5).** L8 −12,600.00 unpresented payment (Apex Electrical, issued 2026-10-30). L9 +9,800.00 deposit in transit (Harbour Retail, banked 2026-10-31).

**Step 7. Ledger balance before adjustments.** Receipts 36,000.00 + 475,000.00 + 9,800.00 = 520,800.00. Payments 18,450.00 + 7,320.00 + 108,750.00 + 8,662.87 + 8,750.00 + 12,600.00 = 164,532.87. 1,250,000.00 + 520,800.00 − 164,532.87 = **£1,606,267.13**.
Unadjusted difference (bank − ledger) = 1,611,397.13 − 1,606,267.13 = **£5,130.00**, explained by +2,400.00 unidentified receipt − 70.00 fees + 12,600.00 unpresented − 9,800.00 in transit = 5,130.00. ✓

**Step 8. Adjusted ledger balance.** 1,606,267.13 − 70.00 + 2,400.00 = **£1,608,597.13**.

**Step 9. Reconciliation statement.** Bank 1,611,397.13 − unpresented 12,600.00 + in transit 9,800.00 = **£1,608,597.13** = adjusted ledger. **Unreconciled difference £0.00.**

## 3. Expected journals

**D-J1 — Bank charges, GL date 2026-10-31**

| # | Account | Dr/Cr | Txn ccy | Txn amount | Rate | GBP | GBP minor | Dimensions |
|---|---|---|---|---|---|---|---|---|
| 1 | 6500 Bank charges | Dr | GBP | 25.00 | 1.0000 | 25.00 | 2500 | bank ref BT-1006 |
| 2 | 1010 Bank – GBP operating | Cr | GBP | 25.00 | 1.0000 | 25.00 | 2500 | bank ref BT-1006 |
| 3 | 6500 Bank charges | Dr | GBP | 45.00 | 1.0000 | 45.00 | 4500 | bank ref BT-1010 |
| 4 | 1010 Bank – GBP operating | Cr | GBP | 45.00 | 1.0000 | 45.00 | 4500 | bank ref BT-1010 |

**D-J2 — Unidentified receipt to suspense, GL date 2026-10-31**

| # | Account | Dr/Cr | Txn ccy | Txn amount | Rate | GBP | GBP minor | Dimensions |
|---|---|---|---|---|---|---|---|---|
| 1 | 1010 Bank – GBP operating | Dr | GBP | 2,400.00 | 1.0000 | 2,400.00 | 240000 | bank ref BT-1004 |
| 2 | 2900 Suspense | Cr | GBP | 2,400.00 | 1.0000 | 2,400.00 | 240000 | bank ref BT-1004 |

(Scenario H later identifies the £2,400.00 and clears suspense.)

## 4. Expected outputs

| Figure | Value | Minor |
|---|---|---|
| Statement rows imported | 11 | — |
| Duplicate rows excluded | 1 (S03, BT-1002) | — |
| Statement closing balance | £1,611,397.13 | 161139713 |
| Ledger balance before adjustments | £1,606,267.13 | 160626713 |
| Unadjusted difference (bank − ledger) | £5,130.00 | 513000 |
| Auto-matched pairs | 5: S01-L1, S02-L2, S06-L4, S08-L5, S09-L6 | — |
| Reference-mismatch exceptions | 2: S04-L3, S10-L7 (manually matched) | — |
| Bank fees | 2 rows, £70.00 | 7000 |
| Unmatched bank items to suspense | 1 row (S05), £2,400.00 | 240000 |
| Unpresented payments | 1 (L8), £12,600.00 | 1260000 |
| Deposits in transit | 1 (L9), £9,800.00 | 980000 |
| Adjusted ledger balance | £1,608,597.13 | 160859713 |
| Reconciled bank balance | £1,608,597.13 | 160859713 |
| Unreconciled difference | £0.00 | 0 |
