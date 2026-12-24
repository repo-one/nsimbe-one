# Scenario F — Project overrun (bar v2)

A £10m-budget project whose actual plus committed cost already exceeds the original budget. Calculate the revised expected cost and the project margin. Conventions: `CONVENTIONS.md` (percentages `HALF_UP` to 2 dp from unrounded values).

Bar items: Day 6, Day 8 (project profitability), Day 10.

## 1. Fixed inputs

| Item | Value |
|---|---|
| Entity | MCUK (GBP) |
| Project | BTH Birmingham Transport Hub, contract `CT-UK-2024-011` with West Midlands Transit Partnership (customer code `CUS-UK-WMTP`) |
| Reporting date | 2026-10-31 |
| Contract value (no approved variations) | **£11,500,000.00** |
| Original cost budget ("the £10m project") | **£10,000,000.00** |
| Actual cost to date (posted to the ledger) | **£7,200,000.00**: materials 2,950,000.00; subcontract 3,400,000.00; labour 610,000.00; plant and preliminaries 240,000.00 |
| Open commitments (approved POs and subcontract orders, not yet received or invoiced) | **£3,100,000.00**: subcontract 2,350,000.00; materials 750,000.00 |
| Uncommitted estimate to complete (PM forecast of cost not yet ordered) | **£450,000.00** |
| Billed to date (gross applications) | **£7,500,000.00** |
| Revenue method (illustrative only, not a full IFRS 15 implementation) | Cost-to-cost percentage of completion: % complete = actual cost ÷ revised estimated total cost. This is the group progress policy (CONVENTIONS §9). |
| Costs excluded from progress | None: actual cost contains **no wasted cost** (rework, inefficiency) and **no uninstalled materials** (IFRS 15.B19), so all £7,200,000.00 counts toward progress |
| Tax | VAT out of scope |

Actual and committed cost are separate inputs and are never mixed (PART 8.5): committed cost is not posted to the ledger.

## 2. Workings

1. Original margin = 11,500,000.00 − 10,000,000.00 = **£1,500,000.00**. Original margin % = 1,500,000 ÷ 11,500,000 = 13.043478…% → **13.04%**.
2. Actual + committed = 7,200,000.00 + 3,100,000.00 = **£10,300,000.00**. This exceeds the original budget by 10,300,000.00 − 10,000,000.00 = **£300,000.00** before any uncommitted cost: overrun flag = true.
3. **Revised estimated total cost (EAC)** = actual + committed + uncommitted = 7,200,000.00 + 3,100,000.00 + 450,000.00 = **£10,750,000.00**.
4. **Cost to complete (ETC)** = EAC − actual = 10,750,000.00 − 7,200,000.00 = **£3,550,000.00** (= committed 3,100,000.00 + uncommitted 450,000.00).
5. Forecast overrun vs original budget = 10,750,000.00 − 10,000,000.00 = **£750,000.00**; as % of original budget = 750,000 ÷ 10,000,000 = **7.50%**.
6. **Revised forecast margin** = 11,500,000.00 − 10,750,000.00 = **£750,000.00**. Revised margin % = 750,000 ÷ 11,500,000 = 6.521739…% → **6.52%**.
7. Margin erosion = 1,500,000.00 − 750,000.00 = **£750,000.00**; in percentage points = 13.043478… − 6.521739… = 6.521739… → **6.52 pp**.
8. Loss-making contract? EAC 10,750,000.00 < contract value 11,500,000.00 → no onerous-contract provision; provision = £0.00.
9. % complete = 7,200,000 ÷ 10,750,000 = 66.976744…% → **66.98%** (display only; earned revenue below uses the exact fraction).
10. **Earned revenue to date** = 11,500,000.00 × 7,200,000 ÷ 10,750,000 = 7,702,325.581395… → `HALF_UP` → **£7,702,325.58**.
11. Earned margin to date = 7,702,325.58 − 7,200,000.00 = **£502,325.58**.
12. Contract position = earned revenue − billed = 7,702,325.58 − 7,500,000.00 = **+£202,325.58 → contract asset (under-billed / WIP)**.

No journal is part of scenario F's bar. (The BTH contract asset is a project-level figure; scenario H does not post it, because H's opening balances are a separate fixture.)

## 3. Expected outputs

| Figure | Value | Minor / % |
|---|---|---|
| Contract value | £11,500,000.00 | 1150000000 |
| Original budget | £10,000,000.00 | 1000000000 |
| Original margin | £1,500,000.00 | 150000000 |
| Original margin % | 13.04% | 13.04 |
| Actual cost to date | £7,200,000.00 | 720000000 |
| Open commitments | £3,100,000.00 | 310000000 |
| Actual + committed | £10,300,000.00 | 1030000000 |
| Actual + committed over original budget | £300,000.00 | 30000000 |
| Overrun flag | true | — |
| Uncommitted estimate to complete | £450,000.00 | 45000000 |
| **Revised estimated total cost (EAC)** | **£10,750,000.00** | 1075000000 |
| **Cost to complete (ETC)** | **£3,550,000.00** | 355000000 |
| Forecast overrun vs budget | £750,000.00 | 75000000 |
| Forecast overrun % of budget | 7.50% | 7.50 |
| **Revised forecast margin** | **£750,000.00** | 75000000 |
| **Revised margin %** | **6.52%** | 6.52 |
| Margin erosion | £750,000.00 / 6.52 pp | 75000000 |
| Onerous-contract provision | £0.00 | 0 |
| % complete (cost-to-cost) | 66.98% | 66.98 |
| Earned revenue to date | £7,702,325.58 | 770232558 |
| Earned margin to date | £502,325.58 | 50232558 |
| Billed to date | £7,500,000.00 | 750000000 |
| Contract asset (under-billed) | £202,325.58 | 20232558 |
