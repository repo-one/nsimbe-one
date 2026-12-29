"""FP&A engines (Day 8): budgets, budget versus actual, forecast versions and what-if scenarios.

UI-agnostic: a DB session in, plain dicts out, no HTTP. The caller owns the transaction (nothing
here commits). Engines do not check permissions (the API does) but they enforce segregation of
duties (approver != preparer, also a database CHECK) and write `audit_logs` for every workflow
call. Nothing here posts a journal and nothing stores a balance: every actual figure is read from
`ledger_entries` when asked (plan D4); forecast lines exist only for months after a version's
actuals-through month.

Modules (callers import them directly): `budgets`, `variance`, `forecasts`, `scenarios`.
"""
