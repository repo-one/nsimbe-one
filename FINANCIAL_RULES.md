# Financial rules

The binding expected figures and conventions for every finance stage are the frozen Stage 0 bar in
`docs/financial-rules/bar/` (owned by Stage 0; builders and critics never edit it). Where this file and
the bar differ, the bar wins.

## Rules in force at Day 1
- No monetary amounts exist on Day 1. Nothing is posted, converted or rounded.
- Currency precision is data: `currencies.minor_units` (GBP, EUR, USD, AED = 2).
- Posted amounts will be stored as integers in minor units; calculations will use `Decimal`. Rounding
  rules come from the bar (`docs/financial-rules/bar/CONVENTIONS.md`), not from Day 1.
- Each legal entity has a functional currency (MCUK GBP, MIEG EUR, MPME AED). Group reporting currency
  is GBP (`system_settings.group.reporting_currency`). Amounts in different currencies are never added
  without conversion; the group view shows entities side by side, never summed.
- Financial periods are per entity and monthly. The financial-year convention used by the seed is
  described in `DEMO_DATA_SPECIFICATION.md`; it must match the bar's `CONVENTIONS.md` section 2.

## Rules in force from Day 2 (general ledger)
Bar: `CONVENTIONS.md` §3, §4, §6, §8 and `scenario-day2-materials-journal.*`. Engine: `backend/app/engines/ledger/`.
- **Money.** Every posted amount is an integer in minor units (DB, engine, API, UI). No float anywhere in the
  money path; the UI parses typed amounts as strings. Rates are `Decimal`, stored as 4 dp text (`1.0000`).
  Conversion `functional_minor = HALF_UP(transaction_minor x rate)` on the absolute value, sign re-applied.
- **Chart of accounts.** The 33 bar accounts (§8) with the bar's codes, names, types and normal sides; one
  group-wide chart. 1100 is the customer control account and 2100 the supplier control account: lines on them
  must carry a counterparty of that type.
- **Double entry.** A journal has at least two lines, at least one Dr and one Cr, each line one side with a
  positive amount. It may be approved and posted only if total Dr = total Cr in functional minor units and,
  per transaction currency where all lines share it, in transaction minor units; every non-revaluation line
  must pass the conversion check. An unbalanced journal is rejected with the exact difference (bar: MJ-0002,
  100 minor units, debits exceed credits).
- **Lifecycle.** Draft -> Awaiting approval -> Approved -> Posted, or Rejected. The approver must differ from
  the preparer (engine, API and a database CHECK). A failed validation at submit or approval rejects the journal
  for good and records the reasons; nothing reaches the ledger.
- **Periods.** The GL date must fall in an `open` period of the entity (Day 1 calendar): closed and future
  periods are refused at submit, approval and posting.
- **Posting.** Atomic: one ledger entry per line, in one transaction. Posted journals, their lines and ledger
  entries cannot be changed or deleted (SQLite triggers).
- **Corrections.** Only by a reversal journal (same lines, sides swapped) that is itself approved and posted.
  One live reversal per journal; a reversal is not itself reversible.
- **Trial balance and ledger** come from posted ledger entries only, cumulative to the as-at date; drafts and
  rejected journals never count. Day 2 does not yet roll income and expense into retained earnings at year end
  (Day 9).
- **Not yet in force:** foreign-currency manual journals and the rounding-residue rule (Day 5); sub-ledger
  postings from AP/AR/bank/payroll (Days 3-7).

## Added by later stages
AP/AR/retention (Day 3), reconciliation (Day 4), FX (Day 5),
project finance (Day 6), payroll (Day 7), reporting (Day 8), close (Day 9).
