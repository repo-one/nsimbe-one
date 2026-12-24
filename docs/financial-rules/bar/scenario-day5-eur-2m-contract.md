# Day 5 — €2m construction contract and month-end FX movement (bar v2)

A GBP entity signs a €2,000,000 construction contract, invoices the first milestone, receives part of it, and sees realised FX, unrealised FX and the FX movement on the unbilled exposure at month end. Conventions: `CONVENTIONS.md`.

Bar items: Day 5, Day 10.

## 1. Fixed inputs

| Item | Value |
|---|---|
| Contracting entity | MCUK (functional GBP) |
| Customer | Noordzee Energie B.V., Rotterdam, Netherlands (customer code `CUS-NL-NOORD`) |
| Project / contract | CBE Cross-Border Energy Project, contract `CT-UK-2026-007`, **€2,000,000.00**, signed **2026-09-15** |
| Rate at signing | 0.8590 GBP per EUR (exposure reference only; nothing is posted at signing) |
| Milestones | M1 40% = €800,000.00; M2 35% = €700,000.00; M3 25% = €500,000.00. No retention on this contract. |
| M1 invoice | `INV-UK-1201`, **€800,000.00**, GL date **2026-10-15**, rate **0.8660** |
| Receipt | **€500,000.00** on **2026-10-28** into 1020 Bank – EUR account (`BA-UK-EUR-01`), rate **0.8710**. Remaining €300,000.00 of M1 unpaid at month end. |
| Month-end closing rate | **0.8725** at 2026-10-31 |
| Revenue recognition | Illustrative: revenue recognised at the milestone invoice. Not a full IFRS 15 implementation. |
| Hedging | None. No hedge accounting. |
| Tax | VAT out of scope |

## 2. Workings

1. GBP value of the contract at signing = 2,000,000.00 × 0.8590 = **£1,718,000.00** (reference only).
2. **M1 invoice.** 80,000,000 c × 0.8660 = 69,280,000.0 p → **£692,800.00**. Journal K-J1: Dr 1100 / Cr 4000.
3. **Receipt.** Cash received: 50,000,000 c × 0.8710 = 43,550,000.0 p → **£435,500.00** (Dr 1020). Debtor cleared at its carrying rate 0.8660: 50,000,000 × 0.8660 = **£433,000.00** (Cr 1100). **Realised FX = 435,500.00 − 433,000.00 = +£2,500.00 gain** (Cr 7100). Journal K-J2.
4. **Open debtor at month end.** €800,000.00 − €500,000.00 = **€300,000.00**, carrying amount 692,800.00 − 433,000.00 = **£259,800.00** (= 300,000 × 0.8660).
5. **Unrealised FX on the open debtor.** 30,000,000 c × 0.8725 = **£261,750.00**; 261,750.00 − 259,800.00 = **+£1,950.00 gain**. Posted in scenario E journal E-J1 (lines 3–4), not duplicated here.
6. **EUR cash.** The €500,000.00 received adds £435,500.00 to the EUR bank carrying amount; its revaluation is part of scenario E item E1.
7. **Unbilled exposure (not posted).** Unbilled = €2,000,000.00 − €800,000.00 = **€1,200,000.00**. At signing rate: 1,200,000 × 0.8590 = £1,030,800.00. At closing rate: 1,200,000 × 0.8725 = **£1,047,000.00**. FX movement on the unbilled exposure **since signing** = 1,047,000.00 − 1,030,800.00 = **+£16,200.00** (favourable). October's movement alone (from the 30 Sep closing rate 0.8600) would be 1,047,000.00 − 1,032,000.00 = £15,000.00; that is not a bar figure. This is an economic exposure, not a monetary item: it is reported in currency exposure, never posted to the ledger.
8. **Total recognised FX from this contract in October** = realised +2,500.00 + unrealised on debtor +1,950.00 = **+£4,450.00** (the EUR cash revaluation is reported under scenario E item E1).

## 3. Expected journals

**K-J1 — Milestone 1 invoice INV-UK-1201, GL date 2026-10-15**

| # | Account | Dr/Cr | Txn ccy | Txn amount | Rate | GBP | GBP minor | Dimensions |
|---|---|---|---|---|---|---|---|---|
| 1 | 1100 Trade debtors | Dr | EUR | 800,000.00 | 0.8660 | 692,800.00 | 69280000 | customer CUS-NL-NOORD |
| 2 | 4000 Contract revenue | Cr | EUR | 800,000.00 | 0.8660 | 692,800.00 | 69280000 | project CBE |

**K-J2 — Receipt, GL date 2026-10-28**

| # | Account | Dr/Cr | Txn ccy | Txn amount | Rate | GBP | GBP minor | Dimensions |
|---|---|---|---|---|---|---|---|---|
| 1 | 1020 Bank – EUR account | Dr | EUR | 500,000.00 | 0.8710 | 435,500.00 | 43550000 | BA-UK-EUR-01 |
| 2 | 1100 Trade debtors | Cr | EUR | 500,000.00 | 0.8660 | 433,000.00 | 43300000 | customer CUS-NL-NOORD, INV-UK-1201 |
| 3 | 7100 Realised FX gains and losses | Cr | GBP | 2,500.00 | 1.0000 | 2,500.00 | 250000 | — |

Totals: Dr £435,500.00 = Cr £433,000.00 + £2,500.00 = £435,500.00. EUR: Dr €500,000.00 = Cr €500,000.00.

## 4. Expected outputs

| Figure | Value | Minor |
|---|---|---|
| Contract value | €2,000,000.00 | 200000000 |
| Contract GBP at signing (reference) | £1,718,000.00 | 171800000 |
| M1 invoiced (EUR) | €800,000.00 | 80000000 |
| M1 invoiced (GBP) | £692,800.00 | 69280000 |
| Receipt (EUR) | €500,000.00 | 50000000 |
| Receipt (GBP at 0.8710) | £435,500.00 | 43550000 |
| Debtor cleared at carrying rate | £433,000.00 | 43300000 |
| **Realised FX** | **+£2,500.00 gain** | 250000 |
| Open debtor at 31 Oct (EUR) | €300,000.00 | 30000000 |
| Open debtor carrying before revaluation | £259,800.00 | 25980000 |
| Open debtor revalued at 0.8725 | £261,750.00 | 26175000 |
| **Unrealised FX on debtor** | **+£1,950.00 gain** | 195000 |
| Unbilled contract value (EUR) | €1,200,000.00 | 120000000 |
| Unbilled exposure at signing rate | £1,030,800.00 | 103080000 |
| Unbilled exposure at closing rate | £1,047,000.00 | 104700000 |
| **FX movement on unbilled exposure since signing, measured at month end (not posted)** | **+£16,200.00** | 1620000 |
| Recognised FX from this contract in October | +£4,450.00 | 445000 |
