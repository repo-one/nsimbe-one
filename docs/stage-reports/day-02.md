# Day 2 stage report — General ledger and accounting

Stage lead: Opus 5.5. Date: 2026-11-16 to 2026-11-17. Bar: frozen **v2**.
Plan and contract: `docs/architecture/day-02-plan.md`. Round log: `docs/stage-reports/day-02-rounds.md`.
Backlog: `docs/stage-reports/day-02-backlog.md`.

## Gate: PASSED (2026-11-17)

PART 14.3 stage 2, "Accounting and trial balance work", and the 0A.4 conditions:
- Every piece stopped under gauntlet rule 2 (no blocking findings open after the lead's ruling; piece tests,
  Pytest and Vitest run in the round and passed). No escalations.
- The Day 2 bar item (0A.3) — the £100,000 materials journal and the unbalanced-journal rejection — matches
  exactly, asserted from the bar YAML at engine, API and browser level (below).

## Bar match (`scenario-day2-materials-journal.yaml`)

| Bar figure | Expected | Result | Where asserted |
|---|---|---|---|
| MJ-UK-2026-11-0001 number, GL date, status | 2026-11-10, Posted | MJ-UK-2026-11-0001, 2026-11-10, posted | engine `test_gl_bar.py`, API `test_api_gl_bar.py`, browser `10-gl-bar-journey.spec.ts` |
| Line 1 | 5100 Dr GBP 10000000, rate 1.0000, project BTH, GRN-UK-2026-0877 | equal | engine, API, browser |
| Line 2 | 2160 Cr GBP 10000000, rate 1.0000, GRN-UK-2026-0877 | equal | engine, API, browser |
| Totals | Dr 10000000 = Cr 10000000 | equal | engine, API, browser |
| Approver ≠ preparer | different users | prepared by a Project Accountant, approved by the Financial Controller; self-approval refused (403 `segregation_of_duties`) | API, browser |
| Trial balance as at 2026-11-10 | exactly 5100 Dr 10000000, 2160 Cr 10000000, totals equal | exactly those two rows, totals equal, "Debits equal credits" | engine, API, browser (screenshot `bar-journey-06-trial-balance.png`) |
| MJ-UK-2026-11-0002 | Rejected: unbalanced, imbalance 100 | rejected, number MJ-UK-2026-11-0002, `imbalance_minor` 100, "Difference: £1.00 — debits exceed credits" | engine, API, browser (screenshot `bar-journey-07-rejection-panel.png`) |
| MJ-0002 ledger impact | none; TB unchanged | TB unchanged; 2160 ledger shows only MJ-0001 | engine, API, browser |
| Chart of accounts | CONVENTIONS §8, 33 accounts, 1110 "Contract asset – retentions" | all 33 codes, names, types, normal sides equal, parsed from §8 at test time | `test_gl_chart.py`; seed data-quality check |

No bar file was edited. No bar error is suspected.

## What was built

- **Schema** — Alembic `0002_day2_general_ledger` on top of `0001_day1_foundation`: `projects`, `chart_of_accounts`, `journal_sequences`, `journal_headers`, `journal_lines`, `ledger_entries`; CHECKs incl. approver <> preparer; partial unique index (one live reversal); 7 triggers making posted journals, lines and ledger entries immutable. Upgrade from a seeded Day 1 database and downgrade both tested.
- **Engine** `backend/app/engines/ledger/` — integer minor units, HALF_UP conversion, `validate_journal()` (13 reason codes), workflow draft → awaiting approval → approved → posted / rejected, reversals, gapless numbering assigned at first submit, audit rows, trial balance and account ledger from `ledger_entries` only.
- **Seed** `day02.1` — 33 bar accounts, 12 projects, 7 GL permissions with per-role grants; ledger empty, as the bar requires. Data-quality report 15 PASS / 0 FAIL / 5 N/A.
- **API** (13 endpoints): `GET /accounts`, `GET /projects`, `GET/POST /journals`, `GET/PUT /journals/{id}`, `POST /journals/{id}/submit|approve|reject|post|reverse`, `GET /ledger`, `GET /trial-balance`. Permissions judged per entity; 404 for other entities; 422 `journal_rejected` carries reasons, imbalance and the journal.
- **UI** — General Ledger live: journals list, journal entry with live totals and imbalance text, journal detail with confirmed approval actions (from server-computed `allowed_actions`), chart of accounts, ledger, trial balance; group view asks for an entity.
- **Docs** — database design, data dictionary and ERD (checked against PRAGMA, 0 differences), API specification (nine PART 13 headings per endpoint), Video 2 script (not recorded), FINANCIAL_RULES, ARCHITECTURE, TEST_STRATEGY, KNOWN_LIMITATIONS, CHANGELOG.

## Test results (actual runs)

| Suite | Result | Run |
|---|---|---|
| Pytest (full, xdist) | 481 passed, 0 failed | lead 2026-11-16 (190 s); P3 critic; P6 critic (`-n 3`); P5 critic 2026-11-17 (`-n 3`, 92 s) |
| Ruff | all checks passed | lead and critics |
| Vitest | 11 files / 132 tests passed | lead and critics |
| TypeScript / ESLint / build | clean / clean / OK | P4 critic round 2; P5 critic (eslint incl. e2e) |
| Playwright (installed Edge, 4 viewports) | 214 passed, 6 skipped by design, 0 failed (7.7 min) | lead 2026-11-17 10:48-10:56 UTC; evidence `docs/test-evidence/day-02/` |
| axe | 61 scans, 0 serious/critical | same run |
| Seed CLI / reset-db.ps1 on temp DBs | 15 PASS / 0 FAIL / 5 N/A; `--reset` deterministic, also with posted journals | P2 builder and critic; P5 critic |

The 6 skips: the mobile-drawer test outside 390 px (3) and the bar journey outside desktop-1920 (3; the journey runs once per run because all projects share one database).

## Gauntlet summary

| Piece | Rounds | Stop | Notes |
|---|---|---|---|
| P1 GL schema, reference data, permissions, engine | 1 | Rule 2 | 0 blocking; 5 hardening items to backlog |
| P2 Seed and data quality | 1 | Rule 2 | 0 blocking; B-P2-1 only partly closed (currency/timezone check) |
| P3 GL API | 1 | Rule 2 | 0 blocking after ~70 probes |
| P4 GL frontend | 2 | Rule 2 | Round 1: 1 blocking upheld (journal shown in the selected entity's currency), 1 downgraded (bar-like figures in Vitest mocks; bar asserted by e2e) |
| P5 Integration, e2e, scripts | 1 | Rule 2 | Builder subagent stalled after its run; pass accepted on the run's own evidence |
| P6 Reference docs | 1 | Rule 2 | First critic stalled (not counted); second critic 0 blocking; lead corrected two passages |

## Process notes

- Day 1 was still closing its gate when Day 2 started. Day 2 builders worked in scratch copies until Day 1 committed (`5c662ae`), then moved in, re-applying edits on top of Day 1's committed files.
- Overnight the machine ran out of process resources (`fork: Resource temporarily unavailable`, 0xC000026B): two subagents stalled and the session ended mid-round. After restart, the interrupted critics were resumed with lower parallelism (`pytest -n 3`, one Playwright run at a time). No work was lost.
- A builder truncated `backend/tests/test_api_contract.py` and restored it from `git checkout`, which removed another piece's one-line change; it was re-applied and the suite re-run (481 passed).

## Open for the product owner

- Nothing blocks Day 3. No escalations; no bar change proposed.
- Before sub-ledgers post through the engine (Days 3-5), fix backlog B2-P1-1..4 (database hardening; unreachable from the Day 2 API).
- Video 2: the SAP S/4HANA / Oracle Fusion comparison is generic and unchecked against vendor documentation; source it or cut it before recording.
- Carried from Day 1: Rust/Cargo for Day 10; scrypt work factor before non-demo use.
