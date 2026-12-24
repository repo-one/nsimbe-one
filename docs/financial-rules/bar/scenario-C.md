# Scenario C — Customer retention (bar v2)

A £500,000 customer invoice with 5% retention: amount invoiced, retention, amount due, receipt and the later release. Conventions: `CONVENTIONS.md`.

Bar items: Day 3 (invoice, retention, receipt), Day 6 (retention release), Day 10.

## 1. Fixed inputs

| Item | Value |
|---|---|
| Entity | MCUK (GBP) |
| Customer | Thameside Developments Ltd (customer code `CUS-UK-THAMES`) |
| Project / contract | TIU Thames Infrastructure Upgrade, contract `CT-UK-2025-004` |
| Invoice | `INV-UK-1195`, interim application 7, dated 2026-10-09 (GL date), gross value of work **£500,000.00** |
| Retention rate | **5%** of the gross invoice value, calculated per invoice, rounded `HALF_UP` to the penny |
| Payment terms | 30 days net on the amount due (due 2026-11-08) |
| Receipt | 2026-10-30, £475,000.00 into 1010 Bank – GBP operating; bank line `BT-1009`, customer reference `THAMESIDE PROPERTY APP 7` (does not quote INV-UK-1195; see scenario D) |
| Retention release trigger 1 | **50% of retention held** on the date the practical completion certificate is issued: certificate `PC-TIU-001`, **2026-11-20**. Release invoiced as `INV-UK-1240` the same day; received 2026-12-18. |
| Retention release trigger 2 | **Remaining 50%** on the date the certificate of making good defects is issued at the end of the 12-month defects period: certificate `MGD-TIU-001`, **2027-11-22**. Release invoiced as `INV-UK-1452` the same day; received 2027-12-20. |
| Revenue recognition | Illustrative: revenue recognised at the gross application value when invoiced. Not a full IFRS 15 implementation. |
| Retention accounting | Retention is a **contract asset** held in 1110 Contract asset – retentions, separate from trade debtors 1100: payment depends on the certificates, so the right is not yet unconditional (IFRS 15.107). On each certificate it becomes unconditional, is reclassified to 1100 and is then collected. |
| Presentation | Current asset under the operating-cycle rule (IAS 1.66(a)). At 31 Oct 2026, £12,500.00 of the £25,000.00 is due after more than one year (release 2, Nov 2027) and is disclosed. |
| Tax | VAT out of scope |

## 2. Workings

1. Amount invoiced (gross) = **£500,000.00** (50,000,000 minor).
2. Retention = 5% × 500,000.00 = **£25,000.00** (2,500,000 minor). Exact.
3. Amount due now = 500,000.00 − 25,000.00 = **£475,000.00** (47,500,000 minor).
4. Invoice journal C-J1: Dr trade debtors 475,000.00, Dr contract asset – retentions 25,000.00, Cr contract revenue 500,000.00.
5. Receipt journal C-J2 (2026-10-30): Dr bank 475,000.00, Cr trade debtors 475,000.00. Trade debtor for INV-UK-1195 = £0.00. Retention held = £25,000.00.
6. Release 1 = 50% × 25,000.00 = **£12,500.00**. Journal C-J3 (2026-11-20) reclassifies 12,500.00 from 1110 to 1100. Receipt C-J4 (2026-12-18). Retention held after release 1 = 25,000.00 − 12,500.00 = **£12,500.00**.
7. Release 2 = remaining **£12,500.00**. Journal C-J5 (2027-11-22) reclassification; receipt C-J6 (2027-12-20). Retention held after release 2 = **£0.00**.

## 3. Expected journals

All lines GBP, rate 1.0000, so transaction amount = GBP amount.

| Journal | GL date | # | Account | Dr/Cr | GBP | GBP minor | Dimensions |
|---|---|---|---|---|---|---|---|
| C-J1 invoice INV-UK-1195 | 2026-10-09 | 1 | 1100 Trade debtors | Dr | 475,000.00 | 47500000 | customer CUS-UK-THAMES |
| | | 2 | 1110 Contract asset – retentions | Dr | 25,000.00 | 2500000 | customer CUS-UK-THAMES, project TIU |
| | | 3 | 4000 Contract revenue | Cr | 500,000.00 | 50000000 | project TIU |
| C-J2 receipt | 2026-10-30 | 1 | 1010 Bank – GBP operating | Dr | 475,000.00 | 47500000 | bank ref BT-1009 |
| | | 2 | 1100 Trade debtors | Cr | 475,000.00 | 47500000 | customer CUS-UK-THAMES, INV-UK-1195 |
| C-J3 release 1 (INV-UK-1240) | 2026-11-20 | 1 | 1100 Trade debtors | Dr | 12,500.00 | 1250000 | customer CUS-UK-THAMES |
| | | 2 | 1110 Contract asset – retentions | Cr | 12,500.00 | 1250000 | customer CUS-UK-THAMES, project TIU |
| C-J4 release 1 receipt | 2026-12-18 | 1 | 1010 Bank – GBP operating | Dr | 12,500.00 | 1250000 | — |
| | | 2 | 1100 Trade debtors | Cr | 12,500.00 | 1250000 | customer CUS-UK-THAMES, INV-UK-1240 |
| C-J5 release 2 (INV-UK-1452) | 2027-11-22 | 1 | 1100 Trade debtors | Dr | 12,500.00 | 1250000 | customer CUS-UK-THAMES |
| | | 2 | 1110 Contract asset – retentions | Cr | 12,500.00 | 1250000 | customer CUS-UK-THAMES, project TIU |
| C-J6 release 2 receipt | 2027-12-20 | 1 | 1010 Bank – GBP operating | Dr | 12,500.00 | 1250000 | — |
| | | 2 | 1100 Trade debtors | Cr | 12,500.00 | 1250000 | customer CUS-UK-THAMES, INV-UK-1452 |

## 4. Expected outputs

| Figure | Value | Minor |
|---|---|---|
| Amount invoiced (gross) | £500,000.00 | 50000000 |
| Retention (5%) | £25,000.00 | 2500000 |
| Amount due on INV-UK-1195 | £475,000.00 | 47500000 |
| Receipt 2026-10-30 | £475,000.00 | 47500000 |
| Trade debtor on INV-UK-1195 after receipt | £0.00 | 0 |
| Retention held at 2026-10-31 | £25,000.00 | 2500000 |
| Release 1 (2026-11-20) | £12,500.00 | 1250000 |
| Retention held after release 1 | £12,500.00 | 1250000 |
| Release 2 (2027-11-22) | £12,500.00 | 1250000 |
| Retention held after release 2 | £0.00 | 0 |
| Total cash received over the contract for this invoice | £500,000.00 | 50000000 |
