# Scenario A — International supplier invoice (bar v2)

A €125,000 German supplier invoice for materials used on the London Commercial Tower project, from PO to bank reconciliation and FX. Conventions: `CONVENTIONS.md` (rounding `HALF_UP`, rates GBP per EUR, minor units).

Bar items: Day 3 (supplier to payment), Day 4 (bank movement and reconciliation), Day 5 (FX), Day 10.

## 1. Fixed inputs

| Item | Value |
|---|---|
| Buying entity | MCUK, Marrenby Construction UK Ltd (functional GBP) |
| Supplier | Rheinstahl Baustoffe GmbH, Duisburg, Germany (supplier code `SUP-DE-RHEIN`) |
| Supplier currency | EUR |
| Project | LCT London Commercial Tower |
| Purchase order | `PO-UK-2026-0412`, dated 2026-09-28: 1 line, reinforcing steel bar B500B, 200 tonnes × €625.00 = €125,000.00 |
| Goods received | `GRN-UK-2026-0791`, dated 2026-10-02, 200 tonnes |
| Supplier invoice | `RB-2026-88213`, dated 2026-10-05, 200 tonnes × €625.00 = **€125,000.00**, terms 30 days net (due 2026-11-04) |
| Invoice approval | 2026-10-07 (approver ≠ preparer) |
| GL date of invoice | 2026-10-05 (invoice date) |
| Rate at invoice GL date | 0.8650 GBP per EUR |
| Payment | `PAY-UK-3310`, 2026-10-26, from 1010 Bank – GBP operating account. The bank converts €125,000.00 to GBP at **0.8700** and debits GBP. |
| Bank statement line | `BT-1005`, 2026-10-26, −£108,750.00, reference `PAY-UK-3310 RHEINSTAHL EUR125000.00 FX0.8700` |
| Separate bank charge | `BT-1006`, −£25.00 international payment charge; handled in scenario D, not part of A |
| Tax | VAT out of scope (no import VAT or reverse-charge lines) |
| GRNI | Goods receipt is a non-posting matching step in A; no GRNI accrual is posted because receipt and invoice fall in the same period |

## 2. Workings

**Step 1. Three-way match.** PO €125,000.00 (200 t × €625.00) = GRN 200 t = invoice €125,000.00 (200 t × €625.00). Quantity variance 0 t, price variance €0.00. Match passes.

**Step 2. Invoice conversion.** €125,000.00 = 12,500,000 cents. 12,500,000 × 0.8650 = 10,812,500.0 pence, no rounding needed → **£108,125.00** (10,812,500 minor).

**Step 3. Invoice journal A-J1** (GL date 2026-10-05). Materials cost to project LCT; credit the supplier's creditor account.

**Step 4. Commitment.** PO opens a project commitment of €125,000.00 on LCT; the invoice relieves it in full. Open commitment on this PO after invoice: €0.00. (A GBP value for the commitment is not part of the bar.)

**Step 5. Payment conversion.** Bank pays €125,000.00 at 0.8700: 12,500,000 × 0.8700 = 10,875,000.0 pence → **£108,750.00** leaves 1010.

**Step 6. Realised FX.** The creditor is carried at £108,125.00 (no month-end crossed, no revaluation). Realised FX = carrying amount cleared − GBP paid = 108,125.00 − 108,750.00 = **−£625.00 (loss)**. It stays in 7100 and is **not** added to project cost.

**Step 7. Payment journal A-J2** (GL date 2026-10-26). Clear the creditor at its carrying amount (€125,000.00 at 0.8650), credit the bank with the GBP actually paid, post the difference to 7100.

**Step 8. Reconciliation.** Statement line BT-1005 −£108,750.00 contains ledger reference `PAY-UK-3310`, same amount, same date → auto-match under scenario D's rule 1. Difference £0.00.

## 3. Expected journals

**A-J1 — Supplier invoice RB-2026-88213, GL date 2026-10-05**

| # | Account | Dr/Cr | Txn ccy | Txn amount | Rate | GBP | GBP minor | Dimensions |
|---|---|---|---|---|---|---|---|---|
| 1 | 5100 Direct materials | Dr | EUR | 125,000.00 | 0.8650 | 108,125.00 | 10812500 | project LCT |
| 2 | 2100 Trade creditors | Cr | EUR | 125,000.00 | 0.8650 | 108,125.00 | 10812500 | supplier SUP-DE-RHEIN |

Totals: Dr £108,125.00 = Cr £108,125.00; Dr €125,000.00 = Cr €125,000.00.

**A-J2 — Payment PAY-UK-3310, GL date 2026-10-26**

| # | Account | Dr/Cr | Txn ccy | Txn amount | Rate | GBP | GBP minor | Dimensions |
|---|---|---|---|---|---|---|---|---|
| 1 | 2100 Trade creditors | Dr | EUR | 125,000.00 | 0.8650 | 108,125.00 | 10812500 | supplier SUP-DE-RHEIN |
| 2 | 7100 Realised FX gains and losses | Dr | GBP | 625.00 | 1.0000 | 625.00 | 62500 | — |
| 3 | 1010 Bank – GBP operating | Cr | GBP | 108,750.00 | 1.0000 | 108,750.00 | 10875000 | bank ref BT-1005 |

Totals: Dr £108,750.00 = Cr £108,750.00.

## 4. Expected outputs

| Figure | Value | Minor |
|---|---|---|
| Invoice amount (EUR) | €125,000.00 | 12500000 |
| Invoice GBP at 0.8650 | £108,125.00 | 10812500 |
| Project LCT materials cost from this invoice | £108,125.00 | 10812500 |
| Open PO commitment after invoice | €0.00 | 0 |
| GBP paid at 0.8700 | £108,750.00 | 10875000 |
| Realised FX | −£625.00 (loss) | −62500 |
| Supplier balance after payment | €0.00 / £0.00 | 0 |
| Bank reconciliation of BT-1005 | matched to PAY-UK-3310, difference £0.00 | 0 |
