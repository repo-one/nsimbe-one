# Scenario B — Contractor dispute (bar v2)

A contractor submits 160 hours; the project manager approves 140 and disputes 20. The payable uses the approved hours only. Conventions: `CONVENTIONS.md`.

Bar items: Day 3, Day 7 (approved hours to ledger), Day 10.

## 1. Fixed inputs

| Item | Value |
|---|---|
| Entity | MCUK (GBP) |
| Contractor | Okafor Site Services Ltd (contractor code `CON-UK-OKAFOR`), engaged through its limited company |
| Assignment | `ASG-UK-2026-031`, site engineering on LCT London Commercial Tower, 2026-09-01 to 2026-12-18 |
| Rate | **£62.50 per hour**, GBP, no overtime premium |
| Timesheet | `TS-UK-2026-0457`, covering 2026-09-28 to 2026-10-23 (4 weeks), submitted 2026-10-23 |
| Hours submitted | 160.00 (4 × 40) |
| Approver | Project manager, LCT (approver ≠ contractor, ≠ AP preparer) |
| Approval date | 2026-10-26 |
| Hours approved | **140.00** |
| Hours disputed | **20.00**, reason: "20 hours in week of 2026-10-12 not supported by site sign-in records" |
| Payable document | Self-billed invoice `SB-UK-2026-0457`, 2026-10-26, for approved hours only |
| Payment | `PAY-UK-3312`, 2026-10-30, from 1010 Bank – GBP operating; bank line `BT-1008` |
| Dispute status at 2026-10-31 | Unresolved. Site sign-in records do not support the 20 h, so management judges the obligation **not probable**: no provision (IAS 37.14), no accrual and no payment. Disclosed as a contingent liability of £1,250.00 (IAS 37.86). |
| Hours after the timesheet | The contractor was **not on site 2026-10-26 to 2026-10-31** (input). So no further October cost exists and no accrual is needed at 31 Oct. |
| Tax | VAT out of scope; CIS out of scope (payment shown gross) |
| Cut-off | The whole approved amount is recognised on the approval date 2026-10-26, although 3 of the 20 working days (28–30 Sep) fall in the prior financial year. Accepted simplification; no September accrual exists (see scenario H). Because these days fall before the 30 Sep year end, a real close would accrue them as a prior-year cost. |

## 2. Workings

1. Submitted value = 160.00 h × £62.50 = £10,000.00 (information only, never posted).
2. Approved hours = 160.00 − 20.00 disputed = 140.00 h.
3. **Payable = approved hours × rate = 140.00 × £62.50 = £8,750.00** = 875,000 pence. Exact, no rounding.
4. Disputed value = 20.00 × £62.50 = £1,250.00. Held on the timesheet as disputed; not posted.
5. Check: payable + disputed = 8,750.00 + 1,250.00 = 10,000.00 = submitted value.
6. Journal B-J1 on approval/self-bill (2026-10-26): subcontractor cost to LCT, creditor for the contractor.
7. Journal B-J2 on payment (2026-10-30): clear creditor, credit bank. Bank line BT-1008 −£8,750.00 reference `PAY-UK-3312 OKAFOR SITE SERVICES` auto-matches (scenario D rule 1).

## 3. Expected journals

**B-J1 — Approved timesheet TS-UK-2026-0457 / SB-UK-2026-0457, GL date 2026-10-26**

| # | Account | Dr/Cr | Txn ccy | Txn amount | Rate | GBP | GBP minor | Dimensions |
|---|---|---|---|---|---|---|---|---|
| 1 | 5200 Subcontractor costs | Dr | GBP | 8,750.00 | 1.0000 | 8,750.00 | 875000 | project LCT |
| 2 | 2100 Trade creditors | Cr | GBP | 8,750.00 | 1.0000 | 8,750.00 | 875000 | contractor CON-UK-OKAFOR |

**B-J2 — Payment PAY-UK-3312, GL date 2026-10-30**

| # | Account | Dr/Cr | Txn ccy | Txn amount | Rate | GBP | GBP minor | Dimensions |
|---|---|---|---|---|---|---|---|---|
| 1 | 2100 Trade creditors | Dr | GBP | 8,750.00 | 1.0000 | 8,750.00 | 875000 | contractor CON-UK-OKAFOR |
| 2 | 1010 Bank – GBP operating | Cr | GBP | 8,750.00 | 1.0000 | 8,750.00 | 875000 | bank ref BT-1008 |

## 4. Expected outputs

| Figure | Value | Minor |
|---|---|---|
| Hours submitted | 160.00 | — |
| Hours approved | 140.00 | — |
| Hours disputed | 20.00 | — |
| Submitted value (not posted) | £10,000.00 | 1000000 |
| **Approved hours payable** | **£8,750.00** | 875000 |
| Disputed value (not posted) | £1,250.00 | 125000 |
| Project LCT subcontractor cost from this timesheet | £8,750.00 | 875000 |
| Amount paid | £8,750.00 | 875000 |
| Contractor balance after payment | £0.00 | 0 |
| Timesheet status | partially approved; 20.00 h disputed | — |
