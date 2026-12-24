# Scenario E — FX revaluation (bar v2)

Revalue MCUK's foreign-currency monetary balances at 31 October 2026 and generate a traceable proposed journal. Conventions: `CONVENTIONS.md` (non-reversing revaluation against carrying amount, `HALF_UP`).

Bar items: Day 5, Day 9 (via H), Day 10.

## 1. Fixed inputs

| Item | Value |
|---|---|
| Entity | MCUK (functional GBP) |
| Revaluation date | 2026-10-31 (period FY2026/27 P01) |
| Closing rate | **0.8725 GBP per EUR** |
| Scope | MCUK only. MIEG and MPME revaluations are not part of the bar. MCUK holds no USD or AED balances. |
| Journal status on generation | `Proposed` (requires approval before posting; approval and posting happen in scenario H) |

**Foreign-currency monetary balances open at 31 Oct 2026** (balances after all October transactions, before revaluation):

| Item | Account | Counterparty / source | EUR balance | GBP carrying amount | How the carrying amount arose |
|---|---|---|---|---|---|
| E1 | 1020 Bank – EUR account | `BA-UK-EUR-01` | €750,000.00 Dr | £650,500.00 Dr | €250,000.00 opening at Sep closing rate 0.8600 = £215,000.00, plus €500,000.00 receipt on 2026-10-28 at 0.8710 = £435,500.00 (€2m contract) |
| E2 | 1100 Trade debtors | Noordzee Energie B.V., `INV-UK-1201` (€2m contract milestone 1) | €300,000.00 Dr | £259,800.00 Dr | €800,000.00 invoiced 2026-10-15 at 0.8660 less €500,000.00 cleared at 0.8660 |
| E3 | 2100 Trade creditors | Bayern Fertigteile GmbH, invoice `BF-2026-3317` dated 2026-10-20 (precast units, project LCT), due 2026-11-19 | €40,122.00 Cr | £34,825.90 Cr | €40,122.00 at 0.8680 = 4,012,200 × 0.8680 = 3,482,589.6 p → £34,825.90 |

**Excluded (not monetary, not revalued):** the unbilled €1,200,000.00 of the €2m contract (see `scenario-day5-eur-2m-contract.md`); prepayments and plant (GBP, non-monetary).

## 2. Workings

For each item: revalued GBP = HALF_UP(EUR minor × 0.8725); adjustment = revalued − carrying. For assets a positive adjustment is a gain; for the liability an increase is a loss.

**E1 EUR bank.** 75,000,000 c × 0.8725 = 65,437,500.0 p → **£654,375.00**. Adjustment = 654,375.00 − 650,500.00 = **+£3,875.00 → gain**. Dr 1020 / Cr 7200.

**E2 EUR debtor.** 30,000,000 c × 0.8725 = 26,175,000.0 p → **£261,750.00**. Adjustment = 261,750.00 − 259,800.00 = **+£1,950.00 → gain**. Dr 1100 / Cr 7200.

**E3 EUR creditor.** 4,012,200 c × 0.8725 = 3,500,644.5 p. Exact half: `HALF_UP` → 3,500,645 p = **£35,006.45** (banker's rounding would give £35,006.44, which is wrong under this bar). Liability rises by 35,006.45 − 34,825.90 = **£180.55 → loss**. Dr 7200 / Cr 2100.

**Net unrealised FX** = +3,875.00 + 1,950.00 − 180.55 = **+£5,644.45 (net gain)**.

Journal: one pair of lines per revalued item so each adjustment traces to its source balance. Revaluation lines carry €0.00 transaction amount and the closing rate for reference.

## 3. Expected journal

**E-J1 — October 2026 FX revaluation, GL date 2026-10-31, status Proposed**

| # | Account | Dr/Cr | Txn ccy | Txn amount | Rate | GBP | GBP minor | Source item |
|---|---|---|---|---|---|---|---|---|
| 1 | 1020 Bank – EUR account | Dr | EUR | 0.00 | 0.8725 | 3,875.00 | 387500 | E1 BA-UK-EUR-01 |
| 2 | 7200 Unrealised FX gains and losses | Cr | GBP | 3,875.00 | 1.0000 | 3,875.00 | 387500 | E1 |
| 3 | 1100 Trade debtors | Dr | EUR | 0.00 | 0.8725 | 1,950.00 | 195000 | E2; customer CUS-NL-NOORD, INV-UK-1201 |
| 4 | 7200 Unrealised FX gains and losses | Cr | GBP | 1,950.00 | 1.0000 | 1,950.00 | 195000 | E2 |
| 5 | 7200 Unrealised FX gains and losses | Dr | GBP | 180.55 | 1.0000 | 180.55 | 18055 | E3 |
| 6 | 2100 Trade creditors | Cr | EUR | 0.00 | 0.8725 | 180.55 | 18055 | E3; supplier SUP-DE-BAYRN, BF-2026-3317 |

Totals: Dr 3,875.00 + 1,950.00 + 180.55 = **£6,005.55** = Cr 3,875.00 + 1,950.00 + 180.55 = **£6,005.55**. Net credit to 7200 = £5,644.45.

## 4. Expected outputs

| Figure | Value | Minor |
|---|---|---|
| E1 revalued | £654,375.00 | 65437500 |
| E1 unrealised FX | +£3,875.00 gain | 387500 |
| E2 revalued | £261,750.00 | 26175000 |
| E2 unrealised FX | +£1,950.00 gain | 195000 |
| E3 revalued | £35,006.45 | 3500645 |
| E3 unrealised FX | −£180.55 loss | −18055 |
| **Net unrealised FX (7200)** | **+£5,644.45 gain** | 564445 |
| Journal total Dr = Cr | £6,005.55 | 600555 |
| Journal status | Proposed | — |
| Items revalued | 3 | — |
