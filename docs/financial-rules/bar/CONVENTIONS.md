# Bar conventions (bar v2)

These conventions apply to every `scenario-*.md` / `scenario-*.yaml` in this folder. They are part of the frozen bar: builders load them and may not change them (PART 0A.3).

All exchange rates, names, references and amounts here are **synthetic demonstration data**, not live market information.

## 1. Entities, currencies, projects

| Code | Entity | Functional currency |
|---|---|---|
| MCUK | Marrenby Construction UK Ltd | GBP |
| MIEG | Marrenby Infrastructure Europe GmbH | EUR |
| MPME | Marrenby Projects Middle East LLC | AED |

Every bar scenario is booked in **MCUK** (functional currency GBP).

Project codes used by the bar: `LCT` London Commercial Tower, `TIU` Thames Infrastructure Upgrade, `BTH` Birmingham Transport Hub, `CBE` Cross-Border Energy Project.

## 2. Financial year and periods

- Financial year runs **1 October to 30 September**. FY2026/27 period 01 = October 2026; period 02 = November 2026.
- The 30 September 2026 year-end close is complete: income and expense accounts open October 2026 at zero (scenario H).
- Monthly periods; period end = last calendar day of the month.
- MIEG and MPME use the same 30 September year end, so all three entities are coterminous for consolidation (IFRS 10.B92–B93).

## 3. Money, precision and rounding

- GBP, EUR, USD and AED all have **2 decimal places**. Posted amounts are integers in **minor units** (pence, cents, fils). In the YAML, `*_minor` fields are integers.
- **Rounding rule `HALF_UP`**: round to the nearest minor unit; an exact half rounds away from zero (Python `Decimal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)` applied to the absolute value, sign re-applied). Not banker's rounding. Scenario E contains a deliberate exact half (£35,006.445 → £35,006.45) that banker's rounding would get wrong.
- Round **once**, at the point a figure is produced (each journal line conversion, each payroll component per employee). Intermediate values inside one figure's calculation (hourly rates, unrounded products) are carried exactly and never rounded first.
- Once a figure has been produced and rounded, any later figure that uses it uses the **rounded** value. Example: scenario G income tax uses the rounded employee pension (£125.88, not £125.875); net pay is gross minus the rounded deductions.
- Percentages are reported to 2 decimal places using `HALF_UP`, computed from unrounded values (never from already-rounded percentages).

## 4. Exchange rates

- Rates are quoted as **functional currency per 1 unit of transaction currency**. For MCUK and EUR: GBP per 1 EUR (market quote EURGBP). Stored to 4 decimal places.
- Conversion: `functional_minor = HALF_UP(transaction_minor × rate)`.
- The rate for a transaction is the synthetic daily rate for its **GL date**. Month-end revaluation uses the **closing rate** for the period-end date.
- Simplification: IAS 21.22 dates a transaction when it first qualifies for recognition (delivery of goods, performance of work). The bar uses the GL (invoice) date. A goods-received-not-invoiced posting (2160) uses the rate for the receipt date. No bar scenario has a separate receipt-date rate, so no figure depends on this.

Synthetic EURGBP rates used by the bar:

| Date | Rate (GBP per EUR) | Used for |
|---|---|---|
| 2026-09-15 | 0.8590 | €2m contract signing (exposure reference only) |
| 2026-09-30 | 0.8600 | September closing rate (opening EUR bank carrying amount) |
| 2026-10-05 | 0.8650 | Scenario A invoice |
| 2026-10-15 | 0.8660 | €2m contract milestone 1 invoice |
| 2026-10-20 | 0.8680 | Bayern Fertigteile invoice (scenario E) |
| 2026-10-26 | 0.8700 | Scenario A payment (bank conversion rate) |
| 2026-10-28 | 0.8710 | €2m contract receipt |
| 2026-10-31 | 0.8725 | October closing rate |

GBP lines in a GBP entity carry rate `1.0000`.

## 5. FX policy

- **Monetary items** in a foreign currency are revalued at the month-end closing rate (IAS 21.23(a)). Monetary items are bank, trade debtors, trade creditors and any foreign-currency balance on 1110, 1150, 2150 or 2160 (rights or obligations to a fixed currency amount, IAS 21.8, 16). The bar holds foreign-currency balances only on 1020, 1100 and 2100.
- **Not revalued:** non-monetary items (plant, prepayments, advances paid or received, IFRIC 22) and **unperformed** contract value (unbilled and not yet earned), which is off balance sheet.
- **Revaluation journals are not reversed** next period. Each revaluation adjusts the item's GBP carrying amount; the next revaluation, and any realised FX on settlement, is measured against that carrying amount.
- Realised FX on settlement (posted to 7100):
  - asset (debtor, cash): gain/(loss) = GBP amount received at the settlement rate − GBP carrying amount cleared;
  - liability (creditor): gain/(loss) = GBP carrying amount cleared − GBP amount paid at the settlement rate.
- Unrealised FX on revaluation (posted to 7200):
  - asset: gain/(loss) = GBP revalued amount − GBP carrying amount;
  - liability: gain/(loss) = GBP carrying amount − GBP revalued amount.
- Sign convention in the YAML: FX figures are **positive for a gain, negative for a loss** (scenario A: −62500; scenario E item E3: −18055).
- Realised and unrealised FX are **not** allocated to project cost. Presentation policy: both are shown below operating profit (scenario H). IAS 21 does not prescribe the line; IFRS 18.B65 would move FX on trade items into operating profit for periods beginning on or after 1 Jan 2027.

## 6. Journal line convention

- Each line has one side: `Dr` or `Cr`, with a positive amount. A journal posts only if total Dr = total Cr in **functional minor units**, and, for each transaction currency, Dr = Cr in transaction minor units where all lines are in that currency.
- Every line records: account, side, transaction currency, transaction amount (minor), rate, functional amount (minor), and dimensions (project, counterparty) where relevant.
- Revaluation lines carry a transaction amount of 0 in the foreign currency, the closing rate for reference, and a non-zero functional amount. They are **exempt** from the line conversion check `functional = HALF_UP(transaction × rate)`; every other foreign-currency line must pass it.
- Every line on a control account (1100 Trade debtors, 2100 Trade creditors) carries a counterparty dimension (`customer` or `supplier` code), so sub-ledgers can be reconciled to control accounts.
- Journal lifecycle: Draft → Approved → Posted. Approver must differ from preparer. Posted journals are corrected by reversal, never edited.
- Rounding residue rule: if converting the lines of one foreign-currency journal separately ever produces a functional imbalance, the residue is posted to the largest line's account. No bar journal triggers this rule (every bar journal balances after line conversion).

## 7. Tax

- **VAT: out of scope** for every bar scenario. All amounts are VAT-exclusive and no VAT lines are posted. (In reality, import VAT, the construction domestic reverse charge and output VAT would apply.)
- **CIS: out of scope.** Contractor and subcontractor payments are shown gross with no CIS deduction. (In reality CIS deductions of 20%/30% or gross payment status would apply.)
- **Corporation tax: out of scope.** No tax charge in the scenario H statements.
- **Payroll taxes**: scenario G uses illustrative flat rules, labelled as outside the validated scope of the demonstration. They are not HMRC statutory calculations.

## 8. Chart of accounts (bar subset)

Day 2 must create these accounts with these codes and meanings. Further accounts may be added; these may not be renumbered.

| Code | Name | Type | Normal side |
|---|---|---|---|
| 1010 | Bank – GBP operating account | Asset | Dr |
| 1020 | Bank – EUR account (EUR-denominated) | Asset | Dr |
| 1100 | Trade debtors (AR control) | Asset | Dr |
| 1110 | Contract asset – retentions (retention held by customers, conditional on certificates; IFRS 15.107) | Asset | Dr |
| 1150 | Contract asset – unbilled work (WIP) | Asset | Dr |
| 1190 | Employee loans | Asset | Dr |
| 1200 | Prepayments | Asset | Dr |
| 1210 | Deposits and other receivables | Asset | Dr |
| 1500 | Plant and equipment – cost | Asset | Dr |
| 1510 | Plant and equipment – accumulated depreciation | Asset (contra) | Cr |
| 2100 | Trade creditors (AP control) | Liability | Cr |
| 2150 | Accruals | Liability | Cr |
| 2160 | Goods received not invoiced | Liability | Cr |
| 2210 | PAYE and NIC payable | Liability | Cr |
| 2220 | Pension contributions payable | Liability | Cr |
| 2230 | Net wages payable | Liability | Cr |
| 2900 | Suspense | Liability | Cr |
| 3000 | Share capital | Equity | Cr |
| 3100 | Retained earnings | Equity | Cr |
| 4000 | Contract revenue | Income | Cr |
| 5100 | Direct materials | Cost of sales | Dr |
| 5200 | Subcontractor costs | Cost of sales | Dr |
| 6000 | Salaries | Expense | Dr |
| 6010 | Overtime | Expense | Dr |
| 6020 | Allowances | Expense | Dr |
| 6100 | Employer NIC | Expense | Dr |
| 6110 | Employer pension contributions | Expense | Dr |
| 6300 | Utilities | Expense | Dr |
| 6500 | Bank charges | Expense | Dr |
| 6700 | Insurance | Expense | Dr |
| 6800 | Depreciation | Expense | Dr |
| 7100 | Realised FX gains and losses | Finance | either |
| 7200 | Unrealised FX gains and losses | Finance | either |

## 9. How the scenarios connect

Each scenario YAML is computable on its own from its own inputs. Scenario H is the MCUK October 2026 close and contains every MCUK October journal from A, B, C, D, E, G and the €2m contract, so its closing trial balance ties to all of them. The Day 2 materials journal and the retention releases in C fall in November 2026 or later, so they are not in H.

## 9. Accounting policies and accepted simplifications

Added after the Fable GAAP review (`FABLE_GAAP_REVIEW_v1.md`). None changes a bar figure.

- **Retention** is a contract asset (1110), not a receivable: the customer's obligation to pay depends on the practical completion and making-good certificates (IFRS 15.105–108). On each certificate the right becomes unconditional and is reclassified to trade debtors 1100. Retention is shown as current under the operating-cycle rule (IAS 1.66(a)). Any amount due after more than 12 months is disclosed (IAS 1.61).
- **Progress measure:** the group policy is cost-to-cost, an input method (IFRS 15.B18), as in scenario F. Wasted cost and uninstalled materials are excluded from the measure (IFRS 15.B19). Scenario H's LCT WIP adjustment (H-J4) is an illustrative valuation adjustment, not a second policy.
- **Project margin in scenario H** is not meaningful. H books TIU and CBE revenue with no cost, and LCT cost with only the H-J4 revenue. Entity-level figures are what H tests.
- **Contract costs in overheads:** LCT site utilities, site staff pay and plant depreciation are presented in overheads, not cost of sales (IFRS 15.95–97 would treat them as cost of sales). This is a presentation simplification and leaves profit unchanged.
- **Materials** are expensed to 5100 on delivery; no unused-materials inventory is held (IAS 2).
- **Not modelled:** expected credit loss allowances (IFRS 9.5.5.15), holiday-pay accruals (IAS 19.13), significant financing components, onerous-contract provisions (none is needed in the bar).
- **Accrued cost cut-off:** scenario B states which days are worked and accrued (see scenario B).
