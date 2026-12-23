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

## Added by later stages
Journals and double entry (Day 2), AP/AR/retention (Day 3), reconciliation (Day 4), FX (Day 5),
project finance (Day 6), payroll (Day 7), reporting (Day 8), close (Day 9).
