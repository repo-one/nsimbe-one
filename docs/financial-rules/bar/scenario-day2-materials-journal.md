# Day 2 — £100,000 materials journal and unbalanced-journal rejection (bar v2)

The Day 2 demonstration: post a £100,000 materials journal through draft, approval and posting, show it in the trial balance, and show an unbalanced journal being rejected. Conventions: `CONVENTIONS.md`.

Bar items: Day 2.

## 1. Fixed inputs

| Item | Value |
|---|---|
| Entity | MCUK (GBP) |
| Journal | `MJ-UK-2026-11-0001`, manual journal, type Accrual |
| GL date | **2026-11-10** (FY2026/27 P02, November 2026: open). Deliberately outside October so it does not alter scenario H. |
| Description | Accrue structural steel delivered to Birmingham Transport Hub under `GRN-UK-2026-0877`; supplier invoice not yet received |
| Project | BTH Birmingham Transport Hub |
| Amount | **£100,000.00** |
| Preparer / approver | Different users (approver ≠ preparer) |
| Starting ledger | Empty ledger for MCUK (the trial balance below is the TB of this journal alone) |
| Tax | VAT out of scope |
| Rejection case | Journal `MJ-UK-2026-11-0002`, same lines except the credit line is £99,999.00 |

## 2. Workings

1. Amount £100,000.00 = 10,000,000 pence. GBP in a GBP entity: rate 1.0000; no conversion, no rounding.
2. Accrual for goods received not invoiced: Dr 5100 Direct materials (project BTH), Cr 2160 Goods received not invoiced.
3. Validation: Dr 10,000,000 = Cr 10,000,000 → balanced → may be approved and posted.
4. Lifecycle: Draft → Approved (by a second user) → Posted. After posting the journal is immutable; correction would be by reversal.
5. Trial balance (MCUK, as at 2026-11-10, this journal only): 5100 Dr 100,000.00; 2160 Cr 100,000.00. Totals Dr 100,000.00 = Cr 100,000.00.
6. Rejection case: Dr 10,000,000 vs Cr 9,999,900 → difference 100 pence = £1.00 (debits exceed credits). `validate_journal()` fails; the journal cannot be approved or posted; nothing reaches the ledger; the trial balance is unchanged.

## 3. Expected journal

**MJ-UK-2026-11-0001 — GL date 2026-11-10, status Posted**

| # | Account | Dr/Cr | Txn ccy | Txn amount | Rate | GBP | GBP minor | Dimensions |
|---|---|---|---|---|---|---|---|---|
| 1 | 5100 Direct materials | Dr | GBP | 100,000.00 | 1.0000 | 100,000.00 | 10000000 | project BTH, GRN-UK-2026-0877 |
| 2 | 2160 Goods received not invoiced | Cr | GBP | 100,000.00 | 1.0000 | 100,000.00 | 10000000 | GRN-UK-2026-0877 |

**MJ-UK-2026-11-0002 — rejected (never posted)**

| # | Account | Dr/Cr | GBP | GBP minor |
|---|---|---|---|---|
| 1 | 5100 Direct materials | Dr | 100,000.00 | 10000000 |
| 2 | 2160 Goods received not invoiced | Cr | 99,999.00 | 9999900 |

## 4. Expected outputs

| Figure | Value | Minor |
|---|---|---|
| MJ-0001 total debits | £100,000.00 | 10000000 |
| MJ-0001 total credits | £100,000.00 | 10000000 |
| MJ-0001 final status | Posted | — |
| TB 5100 | £100,000.00 Dr | 10000000 |
| TB 2160 | £100,000.00 Cr | 10000000 |
| TB totals | Dr £100,000.00 = Cr £100,000.00 | 10000000 |
| MJ-0002 validation | Rejected: unbalanced | — |
| MJ-0002 imbalance (Dr − Cr) | £1.00 | 100 |
| MJ-0002 ledger impact | none; TB unchanged | 0 |
