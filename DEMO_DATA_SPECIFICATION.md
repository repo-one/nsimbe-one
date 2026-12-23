# Demo data specification (Day 1)

All data is **synthetic**: fictional companies, people, registration numbers and e-mail
addresses (reserved domain `marrenby-construction.example`). Nothing is real, imported or
live. `system_settings` records `data.classification = synthetic`, and the data-quality
report fails if that label, the synthetic e-mail domain or the `SYN-` registration-number
prefix is missing.

## What Day 1 seeds

Code: `backend/app/demo_data/`. Contract: `docs/architecture/day-01-plan.md`.

| Table | Rows | Source module | Notes |
|---|---:|---|---|
| currencies | 4 | `currencies.py` | GBP, EUR, USD, AED; 2 minor units each |
| companies | 3 | `companies.py` | MCUK (GBP), MIEG (EUR), MPME (AED); fiscal year 1 October to 30 September (`fiscal_year_start_month` 10) |
| departments | 15 | `companies.py` | one reporting tree rooted at EXE |
| cost_centres | 39 | `companies.py` | MCUK 17, MIEG 12, MPME 10; 22 have an owner, 17 have none |
| roles | 13 | `access.py` | 12 PART 12 roles + SYS_ADMIN |
| permissions | 6 | `access.py` | companies.read, org.read, periods.read, currencies.read, users.read, roles.read |
| role_permissions | 62 | `access.py` | 4 read permissions x 13 roles + users.read/roles.read for 5 roles |
| users | 37 | `people.py` | one role assignment each, `valid_from` 2025-01-01 |
| user_roles | 37 | `people.py` | group scope (`company_id` NULL) only for GROUP_FD, AUDITOR, TREASURY_ANALYST, SYS_ADMIN |
| financial_periods | 108 | `periods.py` | 3 companies x FY2025/26, FY2026/27, FY2027/28 x 12 months (`fiscal_year` = start year; period 01 = October) |
| system_settings | 5 | `seed.py` | group.name, group.reporting_currency=GBP, demo.date, seed.version=`day01.2`, data.classification |
| user_sessions, audit_logs | 0 | | written by the API at run time, never seeded |

No other Day 1 module exists on purpose (no generators, banking, invoices): those arrive
with the days that need them.

Why: these are the reference and access records every later day builds on; they give the
login, company selector, Finance Home and Administration screens real persisted data.

### Cost-centre owners (budget holders)

Rule, applied in `companies.derive_cost_centre_owners()` and re-checked independently by
the data-quality report:

1. Never a user whose role is AUDITOR (audit independence) or EMPLOYEE (not a budget holder).
2. Candidates are users with the same home company and department, ranked FD, FC, FM,
   PROJECT_MANAGER, then other roles. With several cost centres in one department, the
   n-th cost centre takes the n-th candidate.
3. Otherwise, for FIN, FCT, AP, AR, TRS and EXE cost centres, the entity's Finance Director.
4. Otherwise no owner (`owner_user_id` NULL).

### Demo date D and period status

D defaults to `2026-11-16`; override with `--demo-date YYYY-MM-DD` or env
`NSIMBE_DEMO_DATE` (the flag wins). D must lie in 2026-10-01 to 2028-09-30 so that an open
period contains it. Stored as `system_settings.demo.date`.

- FY2025/26 periods (Oct 2025 to Sep 2026, `fiscal_year` 2025): `closed`, `closed_at` = midnight at the start of the day after the period ends.
- Periods from Oct 2026 (period 01 of FY2026/27) to the month of D: `open`.
- Every later period: `future`.

Day 1 does not pretend to have closed any FY2026/27 period (the 30 September 2026 year-end close is complete, per the frozen bar); the close workflow is Day 9. A
company's current period is the open period containing D (`periods.current_period`).
Example: D = 2026-11-16 gives Oct and Nov 2026 open (periods 01 and 02 of FY2026/27), Dec 2026 to Sep 2027 and all of FY2027/28 future, and Sep 2026 and earlier closed.

## Running the seed

Prerequisites: backend venv installed. Run from `backend/` in PowerShell. Use your own
password; it is never printed or stored in plain text (each user gets a salted scrypt hash).

```powershell
cd backend
$env:NSIMBE_DEMO_PASSWORD = "<choose-a-local-demo-password>"   # at least 12 characters
.venv\Scripts\alembic upgrade head                 # create / upgrade the schema
.venv\Scripts\python -m app.demo_data.seed         # first load
.venv\Scripts\python -m app.demo_data.seed --reset # wipe all Day 1 data, then reload
.venv\Scripts\python -m app.demo_data.seed --reset --demo-date 2026-03-31
```

The database is `data/db/nsimbe.sqlite3` unless `NSIMBE_DATABASE_URL` is set.

Behaviour:

- Refuses (exit 2, nothing written) if the password variable is unset or under 12 characters,
  if the schema is not at the Alembic head (run `alembic upgrade head`), if D is out of range,
  or if data already exists and `--reset` was not given.
- `--reset` deletes every row of every Day 1 table (children before parents, including
  sessions and audit logs) and re-inserts, all in one transaction.
- The whole seed is one transaction: any error, or any failing data-quality check, rolls back
  everything (a failed `--reset` leaves the previous data intact).
- Deterministic: fixed insert order, no randomness except password-hash salts, fixed
  `created_at`/`updated_at` of 2025-01-01. Two `--reset` runs with the same D give identical
  rows and ids in every table (excluding `password_hash`).
- Exit codes: 0 success, 1 failure or failed data-quality check, 2 refused.

## Data-quality report

Run after every seed, printed, and written to `data/db/seed-report.md` (beside the database
file; `data/db/` is gitignored). `validation.run_data_quality(session)` returns one line per
check, each PASS, FAIL or NOT APPLICABLE with a count checked and the details of failures.

| Check | Passes when |
|---|---|
| Entity relationships | every foreign key value resolves to a parent row (explicit query, not just the SQLite pragma) |
| Missing references | every user has a role, every role a permission, every company a cost centre and periods |
| Invalid currencies | codes are three capital letters, minor units 0-4, each functional currency exists |
| Transaction ownership | every user has an existing home company and department; every cost centre an existing company and department |
| Role scope | group-scope assignments only for roles allowing it; entity assignments reference existing companies |
| Cost-centre owner rules | owner's home company equals the cost centre's company; owner role is not AUDITOR or EMPLOYEE |
| Financial period consistency | per company and fiscal year exactly 12 contiguous monthly periods (period 1 starts in the company's `fiscal_year_start_month`); statuses follow the D rule; closed periods have `closed_at`; an open period contains D |
| Department hierarchy | no cycles, every parent exists, single root EXE |
| Record counts against plan | 3 companies, 4 currencies, 15 departments, 39 cost centres, 13 roles, 6 permissions, 62 role permissions, 37 users, 37 role assignments, 108 periods |
| System settings and synthetic labelling | required settings present, seed version current, synthetic e-mail domain and registration prefix |
| Journal balancing, Payment allocation, Scenario completeness, Bank transaction integrity, Project allocation integrity | NOT APPLICABLE with the reason "no (records) exist before Day N". Never reported as PASS |

Verified by `backend/tests/test_seed.py` and `backend/tests/test_data_quality.py` (each check
is shown to FAIL on deliberately corrupted data).
