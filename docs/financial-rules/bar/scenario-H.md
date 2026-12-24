# Scenario H — Month-end close, MCUK October 2026 (bar v2)

The October 2026 close of Marrenby Construction UK Ltd: reconciliations, journals, accruals, prepayments, FX, payroll, WIP, financial statements, controls and period closure, including a blocked close that succeeds once the blockers are resolved. It contains every MCUK October journal from scenarios A, B, C, D, E, G and the €2m contract. Conventions: `CONVENTIONS.md`.

Bar items: Day 8 (financial statements), Day 9, Day 10.

## 1. Fixed inputs

**Entity and period:** MCUK (GBP), FY2026/27 period 01, 2026-10-01 to 2026-10-31. The FY2025/26 year-end close at 30 Sep 2026 is complete, so income and expense accounts open at zero.

### 1.1 Opening trial balance at 30 Sep 2026

| Account | Dr | Cr | Detail |
|---|---|---|---|
| 1010 Bank – GBP operating | 1,250,000.00 | | agrees to bank statement |
| 1020 Bank – EUR account | 215,000.00 | | €250,000.00 at Sep closing 0.8600 |
| 1100 Trade debtors | 45,800.00 | | Harbour Retail Ltd: INV-UK-1187 £36,000.00; INV-UK-1179 £9,800.00 |
| 1190 Employee loans | 1,650.00 | | season ticket loan, EMP-UK-0047 |
| 1200 Prepayments | 13,500.00 | | annual insurance £18,000.00 paid for 1 Jul 2026–30 Jun 2027, 9 months unexpired |
| 1210 Deposits and other receivables | 2,400.00 | | site utility connection deposit, Midlands Grid Connections Ltd, refundable |
| 1500 Plant and equipment – cost | 600,000.00 | | |
| 1510 Plant and equipment – accumulated depreciation | | 120,000.00 | |
| 2100 Trade creditors | | 38,370.00 | Kestrel Scaffolding £18,450.00; Northgate Plant Hire £7,320.00; Apex Electrical £12,600.00 |
| 3000 Share capital | | 1,000,000.00 | |
| 3100 Retained earnings | | 969,980.00 | balancing figure |
| **Total** | **2,128,350.00** | **2,128,350.00** | |

September payroll liabilities were settled by 30 Sep 2026 (simplification); no opening accruals.

### 1.2 October transactions not defined elsewhere

| Ref | Date | Item |
|---|---|---|
| L1 | 2026-10-02 | Receipt £36,000.00 from Harbour Retail for INV-UK-1187 |
| L2 | 2026-10-06 | Payment £18,450.00 to Kestrel Scaffolding (PAY-UK-3301) |
| L3 | 2026-10-14 | Payment £7,320.00 to Northgate Plant Hire (PAY-UK-3302) |
| L8 | 2026-10-30 | Payment £12,600.00 to Apex Electrical (PAY-UK-3315) |
| L9 | 2026-10-31 | Receipt £9,800.00 from Harbour Retail for INV-UK-1179 |
| SC | 2026-10-29 | Subcontractor invoice `MCS-2026-112`, Midland Civil Subcontractors Ltd, October valuation on LCT, **£880,000.00**, due 2026-11-28 (unpaid at month end) |
| BF | 2026-10-20 | Bayern Fertigteile GmbH invoice `BF-2026-3317`, precast units for LCT, **€40,122.00** at 0.8680 = £34,825.90 (unpaid; see scenario E) |
| H-J1 | 2026-10-31 | Accrual: LCT site electricity for October, not yet billed, **£3,200.00** |
| H-J2 | 2026-10-31 | Prepayment release: insurance £18,000.00 ÷ 12 = **£1,500.00** |
| H-J3 | 2026-10-31 | Depreciation: straight line, £600,000.00 ÷ 60 months = **£10,000.00** |
| H-J4 | 2026-10-31 | WIP: surveyor's valuation of work done on LCT to 31 Oct exceeds work applied for by **£64,000.00** → contract asset (illustrative revenue recognition) |
| H-J5 | 2026-10-31 | Suspense clearance: investigation identifies the £2,400.00 unidentified credit (BT-1004, scenario D) as the refund of the Midlands Grid Connections deposit → Dr 2900 / Cr 1210 |

The EUR bank statement for `BA-UK-EUR-01` shows a closing balance of **€750,000.00** at 2026-10-31.

### 1.3 Close controls (all must pass before the period can close)

| ID | Control | Pass condition |
|---|---|---|
| CC1 | Every posted journal balances | Dr = Cr per journal |
| CC2 | GBP bank reconciliation 1010 | unreconciled difference = 0, signed off |
| CC3 | EUR bank reconciliation 1020 | ledger EUR balance = statement EUR balance |
| CC4 | AP sub-ledger = 2100 control | difference = 0 |
| CC5 | AR sub-ledger = 1100 control | difference = 0 |
| CC6 | FX revaluation posted | October revaluation journal status = Posted |
| CC7 | Payroll journal posted | G-J1 posted |
| CC8 | Suspense cleared | 2900 balance = 0 |
| CC9 | Trial balance balances | total Dr = total Cr |

### 1.4 Close sequence (fixed input)

| Point | Ledger state |
|---|---|
| Before close attempt 1 | Posted: A-J1, A-J2, B-J1, B-J2, C-J1, C-J2, K-J1, K-J2, BF-J1, L1, L2, L3, L8, L9, SC-J1, G-J1, G-J2, D-J1, D-J2, H-J1, H-J2, H-J3, H-J4. E-J1 generated with status **Proposed** (not posted). H-J5 **not yet created**. |
| Between attempts 1 and 2 | E-J1 approved (approver ≠ preparer) and posted. H-J5 created, approved and posted. |
| After close attempt 2 | Period FY2026/27 P01 status Closed; any journal with a GL date in October 2026 is rejected. |

### 1.5 Counterparty codes

Harbour Retail Ltd `CUS-UK-HARBR`; Thameside Developments Ltd `CUS-UK-THAMES`; Noordzee Energie B.V. `CUS-NL-NOORD`; Kestrel Scaffolding Ltd `SUP-UK-KESTR`; Northgate Plant Hire Ltd `SUP-UK-NORTH`; Apex Electrical Ltd `SUP-UK-APEX`; Midland Civil Subcontractors Ltd `SUP-UK-MIDCV`; Bayern Fertigteile GmbH `SUP-DE-BAYRN`; Rheinstahl Baustoffe GmbH `SUP-DE-RHEIN`; Okafor Site Services Ltd `CON-UK-OKAFOR`.

## 2. Workings

### 2.1 Close sequence and the blocked close

1. Post every October journal except E-J1 approval and H-J5: A-J1, A-J2, B-J1, B-J2, C-J1, C-J2, K-J1, K-J2, BF-J1, L1, L2, L3, L8, L9, SC-J1, G-J1, G-J2, D-J1, D-J2, H-J1, H-J2, H-J3, H-J4. Generate E-J1 (status Proposed).
2. **Close attempt 1 → BLOCKED.** Failing controls: **CC6** (E-J1 is Proposed, not Posted) and **CC8** (2900 Suspense = £2,400.00 Cr). All other controls pass.
3. Resolve: approve and post E-J1 (approver ≠ preparer); post H-J5.
4. **Close attempt 2 → PASSES.** All nine controls pass. Period status becomes **Closed**. Any later journal with a GL date in October 2026 is rejected.

### 2.2 Journals defined in H

All GBP, rate 1.0000 unless shown. Counterparty dimension on the 1100/2100 line: L1 and L9 `CUS-UK-HARBR` (invoice INV-UK-1187 / INV-UK-1179); L2 `SUP-UK-KESTR`; L3 `SUP-UK-NORTH`; L8 `SUP-UK-APEX`; SC-J1 `SUP-UK-MIDCV` (invoice MCS-2026-112); BF-J1 `SUP-DE-BAYRN` (invoice BF-2026-3317).

| Journal | Date | Dr account | Cr account | GBP | Minor |
|---|---|---|---|---|---|
| L1 | 2026-10-02 | 1010 Bank GBP | 1100 Trade debtors | 36,000.00 | 3600000 |
| L2 | 2026-10-06 | 2100 Trade creditors | 1010 Bank GBP | 18,450.00 | 1845000 |
| L3 | 2026-10-14 | 2100 Trade creditors | 1010 Bank GBP | 7,320.00 | 732000 |
| L8 | 2026-10-30 | 2100 Trade creditors | 1010 Bank GBP | 12,600.00 | 1260000 |
| L9 | 2026-10-31 | 1010 Bank GBP | 1100 Trade debtors | 9,800.00 | 980000 |
| SC-J1 | 2026-10-29 | 5200 Subcontractor costs (LCT) | 2100 Trade creditors | 880,000.00 | 88000000 |
| BF-J1 | 2026-10-20 | 5100 Direct materials (LCT), EUR 40,122.00 @ 0.8680 | 2100 Trade creditors, EUR 40,122.00 @ 0.8680 | 34,825.90 | 3482590 |
| H-J1 | 2026-10-31 | 6300 Utilities (LCT) | 2150 Accruals | 3,200.00 | 320000 |
| H-J2 | 2026-10-31 | 6700 Insurance | 1200 Prepayments | 1,500.00 | 150000 |
| H-J3 | 2026-10-31 | 6800 Depreciation | 1510 Accumulated depreciation | 10,000.00 | 1000000 |
| H-J4 | 2026-10-31 | 1150 Contract asset (LCT) | 4000 Contract revenue (LCT) | 64,000.00 | 6400000 |
| H-J5 | 2026-10-31 | 2900 Suspense | 1210 Deposits and other receivables | 2,400.00 | 240000 |

Journals taken from other scenarios, unchanged: A-J1, A-J2 (A); B-J1, B-J2 (B); C-J1, C-J2 (C; C-J3 onwards fall after October); K-J1, K-J2 (€2m contract); G-J1, G-J2 (G); D-J1, D-J2 (D); E-J1 (E).

### 2.3 Account roll-forward (opening → closing, GBP)

| Account | Opening | October movements | Closing |
|---|---|---|---|
| 1010 Bank GBP | 1,250,000.00 Dr | +36,000.00 L1 −18,450.00 L2 −7,320.00 L3 −108,750.00 A-J2 −8,662.87 G-J2 −8,750.00 B-J2 +475,000.00 C-J2 −12,600.00 L8 +9,800.00 L9 −70.00 D-J1 +2,400.00 D-J2 | **1,608,597.13 Dr** |
| 1020 Bank EUR | 215,000.00 Dr | +435,500.00 K-J2 +3,875.00 E-J1 | **654,375.00 Dr** (€750,000.00) |
| 1100 Trade debtors | 45,800.00 Dr | +475,000.00 C-J1 −475,000.00 C-J2 +692,800.00 K-J1 −433,000.00 K-J2 −36,000.00 L1 −9,800.00 L9 +1,950.00 E-J1 | **261,750.00 Dr** (= €300,000.00 Noordzee) |
| 1110 Contract asset – retentions | 0.00 | +25,000.00 C-J1 | **25,000.00 Dr** |
| 1150 Contract asset | 0.00 | +64,000.00 H-J4 | **64,000.00 Dr** |
| 1190 Employee loans | 1,650.00 Dr | −150.00 G-J1 | **1,500.00 Dr** |
| 1200 Prepayments | 13,500.00 Dr | −1,500.00 H-J2 | **12,000.00 Dr** |
| 1210 Deposits | 2,400.00 Dr | −2,400.00 H-J5 | **0.00** |
| 1500 Plant cost | 600,000.00 Dr | — | **600,000.00 Dr** |
| 1510 Accumulated depreciation | 120,000.00 Cr | +10,000.00 H-J3 | **130,000.00 Cr** |
| 2100 Trade creditors | 38,370.00 Cr | +108,125.00 A-J1 −108,125.00 A-J2 +8,750.00 B-J1 −8,750.00 B-J2 +34,825.90 BF-J1 −18,450.00 L2 −7,320.00 L3 −12,600.00 L8 +880,000.00 SC-J1 +180.55 E-J1 | **915,006.45 Cr** (Midland Civil £880,000.00 + Bayern €40,122.00 = £35,006.45) |
| 2150 Accruals | 0.00 | +3,200.00 H-J1 | **3,200.00 Cr** |
| 2210 PAYE and NIC payable | 0.00 | +3,832.18 G-J1 | **3,832.18 Cr** |
| 2220 Pension payable | 0.00 | +1,516.58 G-J1 | **1,516.58 Cr** |
| 2230 Net wages payable | 0.00 | +8,662.87 G-J1 −8,662.87 G-J2 | **0.00** |
| 2900 Suspense | 0.00 | +2,400.00 D-J2 −2,400.00 H-J5 | **0.00** |
| 3000 Share capital | 1,000,000.00 Cr | — | **1,000,000.00 Cr** |
| 3100 Retained earnings | 969,980.00 Cr | — | **969,980.00 Cr** |
| 4000 Contract revenue | 0.00 | 500,000.00 C-J1 + 692,800.00 K-J1 + 64,000.00 H-J4 | **1,256,800.00 Cr** |
| 5100 Direct materials | 0.00 | 108,125.00 A-J1 + 34,825.90 BF-J1 | **142,950.90 Dr** |
| 5200 Subcontractor costs | 0.00 | 8,750.00 B-J1 + 880,000.00 SC-J1 | **888,750.00 Dr** |
| 6000 Salaries | 0.00 | G-J1 | **10,375.00 Dr** |
| 6010 Overtime | 0.00 | G-J1 | **640.96 Dr** |
| 6020 Allowances | 0.00 | G-J1 | **650.00 Dr** |
| 6100 Employer NIC | 0.00 | G-J1 | **1,562.39 Dr** |
| 6110 Employer pension | 0.00 | G-J1 | **933.28 Dr** |
| 6300 Utilities | 0.00 | H-J1 | **3,200.00 Dr** |
| 6500 Bank charges | 0.00 | D-J1 | **70.00 Dr** |
| 6700 Insurance | 0.00 | H-J2 | **1,500.00 Dr** |
| 6800 Depreciation | 0.00 | H-J3 | **10,000.00 Dr** |
| 7100 Realised FX | 0.00 | Dr 625.00 A-J2, Cr 2,500.00 K-J2 | **1,875.00 Cr** (net gain) |
| 7200 Unrealised FX | 0.00 | E-J1 net | **5,644.45 Cr** (net gain) |

### 2.4 Reconciliation and control results at close attempt 2

- CC2: 1010 reconciled per scenario D: bank £1,611,397.13 − unpresented £12,600.00 + in transit £9,800.00 = £1,608,597.13 = ledger. Difference £0.00.
- CC3: 1020 ledger €250,000.00 + €500,000.00 = €750,000.00 = statement €750,000.00.
- CC4: AP sub-ledger open items: Midland Civil £880,000.00 + Bayern £35,006.45 = £915,006.45 = 2100.
- CC5: AR sub-ledger open items: Noordzee £261,750.00 = 1100. (Retention is in 1110, £25,000.00, Thameside.)
- CC8: 2900 = £0.00 after H-J5.

## 3. Expected closing trial balance at 31 Oct 2026

| Account | Dr | Cr | Dr minor | Cr minor |
|---|---|---|---|---|
| 1010 Bank – GBP operating | 1,608,597.13 | | 160859713 | |
| 1020 Bank – EUR account | 654,375.00 | | 65437500 | |
| 1100 Trade debtors | 261,750.00 | | 26175000 | |
| 1110 Contract asset – retentions | 25,000.00 | | 2500000 | |
| 1150 Contract asset – unbilled work | 64,000.00 | | 6400000 | |
| 1190 Employee loans | 1,500.00 | | 150000 | |
| 1200 Prepayments | 12,000.00 | | 1200000 | |
| 1500 Plant and equipment – cost | 600,000.00 | | 60000000 | |
| 1510 Accumulated depreciation | | 130,000.00 | | 13000000 |
| 2100 Trade creditors | | 915,006.45 | | 91500645 |
| 2150 Accruals | | 3,200.00 | | 320000 |
| 2210 PAYE and NIC payable | | 3,832.18 | | 383218 |
| 2220 Pension contributions payable | | 1,516.58 | | 151658 |
| 3000 Share capital | | 1,000,000.00 | | 100000000 |
| 3100 Retained earnings | | 969,980.00 | | 96998000 |
| 4000 Contract revenue | | 1,256,800.00 | | 125680000 |
| 5100 Direct materials | 142,950.90 | | 14295090 | |
| 5200 Subcontractor costs | 888,750.00 | | 88875000 | |
| 6000 Salaries | 10,375.00 | | 1037500 | |
| 6010 Overtime | 640.96 | | 64096 | |
| 6020 Allowances | 650.00 | | 65000 | |
| 6100 Employer NIC | 1,562.39 | | 156239 | |
| 6110 Employer pension contributions | 933.28 | | 93328 | |
| 6300 Utilities | 3,200.00 | | 320000 | |
| 6500 Bank charges | 70.00 | | 7000 | |
| 6700 Insurance | 1,500.00 | | 150000 | |
| 6800 Depreciation | 10,000.00 | | 1000000 | |
| 7100 Realised FX gains and losses | | 1,875.00 | | 187500 |
| 7200 Unrealised FX gains and losses | | 5,644.45 | | 564445 |
| **Total** | **4,287,854.66** | **4,287,854.66** | **428785466** | **428785466** |

Accounts with a zero closing balance (1210, 2160, 2230, 2900) are omitted from the TB listing; a TB that lists them must show 0.00.

## 4. Expected financial statements

### 4.1 Profit and loss, October 2026 (= FY2026/27 year to date)

| Line | GBP | Minor |
|---|---|---|
| Contract revenue (4000) | 1,256,800.00 | 125680000 |
| Direct materials (5100) | (142,950.90) | −14295090 |
| Subcontractor costs (5200) | (888,750.00) | −88875000 |
| **Gross profit** | **225,099.10** | 22509910 |
| Payroll costs (6000, 6010, 6020, 6100, 6110) | (14,161.63) | −1416163 |
| Utilities (6300) | (3,200.00) | −320000 |
| Bank charges (6500) | (70.00) | −7000 |
| Insurance (6700) | (1,500.00) | −150000 |
| Depreciation (6800) | (10,000.00) | −1000000 |
| **Operating profit** | **196,167.47** | 19616747 |
| Realised FX gain (7100) | 1,875.00 | 187500 |
| Unrealised FX gain (7200) | 5,644.45 | 564445 |
| **Profit before tax** | **203,686.92** | 20368692 |
| Tax (out of scope) | 0.00 | 0 |
| **Profit for the period** | **203,686.92** | 20368692 |

Workings: gross profit 1,256,800.00 − 142,950.90 − 888,750.00 = 225,099.10. Overheads 14,161.63 + 3,200.00 + 70.00 + 1,500.00 + 10,000.00 = 28,931.63. Operating profit 225,099.10 − 28,931.63 = 196,167.47. Plus FX 1,875.00 + 5,644.45 = 7,519.45 → 203,686.92.

Presentation policies (CONVENTIONS §5 and §9): FX is shown below operating profit; LCT site utilities, site pay and depreciation are in overheads, not cost of sales; project-level margin is not meaningful in this fixture. No expected credit loss allowance or holiday-pay accrual is modelled.

### 4.2 Balance sheet at 31 Oct 2026

| Line | GBP | Minor |
|---|---|---|
| Plant and equipment, net (600,000.00 − 130,000.00) | 470,000.00 | 47000000 |
| **Non-current assets** | **470,000.00** | 47000000 |
| Trade debtors | 261,750.00 | 26175000 |
| Contract asset – retentions (of which £12,500.00 due after more than one year) | 25,000.00 | 2500000 |
| Contract asset – unbilled work | 64,000.00 | 6400000 |
| Employee loans | 1,500.00 | 150000 |
| Prepayments | 12,000.00 | 1200000 |
| Cash at bank (1,608,597.13 + 654,375.00) | 2,262,972.13 | 226297213 |
| **Current assets** | **2,627,222.13** | 262722213 |
| **Total assets** | **3,097,222.13** | 309722213 |
| Trade creditors | (915,006.45) | −91500645 |
| Accruals | (3,200.00) | −320000 |
| PAYE and NIC payable | (3,832.18) | −383218 |
| Pension contributions payable | (1,516.58) | −151658 |
| **Current liabilities** | **(923,555.21)** | −92355521 |
| **Net assets** | **2,173,666.92** | 217366692 |
| Share capital | 1,000,000.00 | 100000000 |
| Retained earnings brought forward | 969,980.00 | 96998000 |
| Profit for the period | 203,686.92 | 20368692 |
| **Total equity** | **2,173,666.92** | 217366692 |

### 4.3 Cash flow statement, October 2026 (indirect method)

Working-capital movements use GBP carrying amounts (which include revaluation), so only the revaluation of cash itself is shown separately as the effect of exchange rates.

| Line | GBP | Minor |
|---|---|---|
| Profit for the period | 203,686.92 | 20368692 |
| Add back depreciation | 10,000.00 | 1000000 |
| Less unrealised FX gain on cash (shown below) | (3,875.00) | −387500 |
| Increase in trade debtors (261,750.00 − 45,800.00) | (215,950.00) | −21595000 |
| Increase in contract asset – retentions | (25,000.00) | −2500000 |
| Increase in contract asset | (64,000.00) | −6400000 |
| Decrease in employee loans | 150.00 | 15000 |
| Decrease in prepayments | 1,500.00 | 150000 |
| Decrease in deposits and other receivables | 2,400.00 | 240000 |
| Increase in trade creditors (915,006.45 − 38,370.00) | 876,636.45 | 87663645 |
| Increase in accruals | 3,200.00 | 320000 |
| Increase in payroll liabilities (3,832.18 + 1,516.58) | 5,348.76 | 534876 |
| **Net cash from operating activities** | **794,097.13** | 79409713 |
| Investing activities | 0.00 | 0 |
| Financing activities | 0.00 | 0 |
| **Net increase in cash before FX** | **794,097.13** | 79409713 |
| Effect of exchange rate changes on cash | 3,875.00 | 387500 |
| **Net increase in cash** | **797,972.13** | 79797213 |
| Cash at 1 Oct 2026 (1,250,000.00 + 215,000.00) | 1,465,000.00 | 146500000 |
| **Cash at 31 Oct 2026** | **2,262,972.13** | 226297213 |

## 5. Expected outputs (summary)

| Figure | Value | Minor |
|---|---|---|
| Close attempt 1 | Blocked by CC6 and CC8 | — |
| Close attempt 2 | Passed; period Closed | — |
| Closing TB total Dr = Cr | £4,287,854.66 | 428785466 |
| Revenue | £1,256,800.00 | 125680000 |
| Gross profit | £225,099.10 | 22509910 |
| Operating profit | £196,167.47 | 19616747 |
| Profit for the period | £203,686.92 | 20368692 |
| Total assets | £3,097,222.13 | 309722213 |
| Net assets = total equity | £2,173,666.92 | 217366692 |
| Cash at 31 Oct | £2,262,972.13 | 226297213 |
| Net increase in cash | £797,972.13 | 79797213 |
