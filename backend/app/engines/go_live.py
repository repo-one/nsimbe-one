"""The go-live date: the first day of the first open period (Day 9, P0).

History before it (the Day 6 project take-on) is brought forward, not posted to the ledger. It
lives here so that engines can read it without importing `app.demo_data`; `demo_data.periods`
re-exports it for the seed.
"""

from datetime import date

FIRST_OPEN_DATE = date(2026, 10, 1)
