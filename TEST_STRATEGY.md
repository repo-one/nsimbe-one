# Test strategy

Only executed tests are reported as passing (PART 14.3). Every stage report quotes actual summary lines.

| Layer | Tool | Where | Day 1 coverage |
|---|---|---|---|
| Migration and schema | Pytest | `backend/tests/test_foundation_*.py` | upgrade/downgrade, every constraint family rejects bad data, FK pragma, WAL |
| Security primitives | Pytest | `test_foundation_security.py` | scrypt hashing, token hashing, malformed hashes |
| Seed and data quality | Pytest + seed CLI | `test_seed.py`, `test_data_quality.py` | exact counts, determinism across resets, refusal without `--reset`, rollback, period status rule, one corruption test per data-quality check |
| API, auth, permissions | Pytest (TestClient) | `test_auth.py`, `test_api_*.py` | contract shapes, 401/403/404, no user enumeration, session expiry/revocation, audit rows, company isolation incl. crafted group-scope and expired assignments |
| API documentation drift | Pytest | `test_docs_openapi.py` | committed `docs/api/openapi.json` equals the live schema |
| Frontend units | Vitest + Testing Library | `frontend/src/**/*.test.tsx` | API client, login, session redirect, company selector, Finance Home, admin pages, restricted and error states |
| Browser journeys | Playwright (installed Edge) | `frontend/tests/e2e/` | real backend on a temp DB: login, entity switching, admin, restrictions, logout, keyboard, axe, overflow, screenshots at 1920x1080, 1440x900, 768x1024, 390x844 |
| Accessibility | axe-core via Playwright | e2e | zero serious/critical violations required; others logged |

Day 2 additions:

| Layer | Tool | Where | Day 2 coverage |
|---|---|---|---|
| Ledger engine | Pytest | `backend/tests/test_gl_*.py` | HALF_UP, every validation reason, workflow, SoD, periods, reversal, numbering, audit, triggers, migration 0002 up/down, chart vs CONVENTIONS §8 parsed at run time, bar scenario at engine level from the YAML |
| GL API | Pytest (TestClient) | `test_api_gl.py`, `test_api_gl_bar.py` | contract, per-company permissions, isolation, SoD, 409/422 codes, rejection commit, bar scenario through the API from the YAML |
| Seed | Pytest + seed CLI | `test_seed.py`, `test_data_quality.py` | chart, projects, grants exact; ledger empty; reset with posted journals keeps triggers |
| GL UI | Vitest | `frontend/src/features/gl/*.test.*`, `services/money.test.ts` | string-based money parsing, totals and imbalance text, actions from `allowed_actions`, rejection display, own-currency display |
| Bar journey | Playwright | `frontend/tests/e2e/` (Day 2 spec) | the bar demo in the real UI on a fresh DB, expected figures read from the YAML |

Day 3 additions:

| Layer | Tool | Where | Day 3 coverage |
|---|---|---|---|
| Ledger hardening and sub-ledger posting | Pytest | `test_gl_hardening.py`, `test_gl_subledger.py`, `test_gl_migration_day3.py` | raw-SQL attacks on the new CHECKs and triggers, migration 0002→0003→0002, A-J1..C-J2 via `post_subledger_journal` from the YAML, residue line |
| Day 3 schema | Pytest | `test_d3_schema.py`, `test_d3_numbering.py`, `test_d3_counterparty.py` | every CHECK/UNIQUE/trigger refuses its violation, rates, numbering, counterparty reference check |
| AP, AR and contractor engines | Pytest | `test_ap_*.py`, `test_ar_*.py`, `test_contractors_*.py` | bar A, B, C end to end at engine level from the YAML; SoD at every step; match, duplicates, credit notes, payment batches, realised FX, carrying amounts with residue, ageing buckets, statements |
| Seed and data quality | Pytest + seed CLI | `test_seed_day3.py`, `test_data_quality_day3.py` | 180/35/120 parties, bar parties exact, rates = CONVENTIONS §4, grants = plan, sub-ledger ↔ control-account checks catch corruptions |
| Day 3 API | Pytest (TestClient) | `test_api_ap.py`, `test_api_ar.py`, `test_api_contractors.py`, `test_api_d3_security.py`, `test_api_d3_bar.py` | 75 routes, per-company permissions and isolation, SoD with dual-role users, malformed input, bar A, B, C over HTTP with the demo actors |
| AP/AR/Procurement UI | Vitest | `frontend/src/features/{ap,procurement,contractors,approvals,ar}/**` | typed fixtures, allowed_actions, per-entity gating, money/hours/retention maths without float, FX wording |
| Bar journeys | Playwright | `12-ap-bar-journey-a`, `13-contractor-bar-journey-b`, `14-ar-bar-journey-c`, `15-d3-screens` | A, B, C in the real UI by the demo actors, every figure from the YAML; 33 Day 3 pages at 4 viewports with axe |

Day 4 additions:

| Layer | Tool | Where | Day 4 coverage |
|---|---|---|---|
| Ledger changes | Pytest | `test_d4_ledger.py`, `test_d4_ledger_api.py`, `test_d4_ledger_migration.py` | opening-balance rules (H's 11 rows from the YAML), bank sources and `bank_ref` vs D-J1/D-J2, reversal refusals, migration 0003->0004->0003 on a populated DB, trigger probes |
| Banking schema, import, matching | Pytest | `test_d4_schema.py`, `test_bank_import.py`, `test_bank_matching.py`, `test_bank_matching_bar.py` | every CHECK/trigger, CSV edge cases, R0-R5 order and tie-breaks, carry-forward, re-run, D import + matching and A's BT-1005 from the YAML |
| Workflow | Pytest | `test_bank_workflow*.py`, `test_bank_bsr.py`, `test_bank_bar.py` | manual matches, proposals, adjustments, suspense, sign-off SoD and freezing, balance sheet recs; D end to end at engine level, all 14 figures |
| Seed and data quality | Pytest + seed CLI | `test_seed_day4.py`, `test_data_quality_day4.py` | 15 bank accounts, chart 40, grants = plan, ledger empty; each Day 4 check fails on a corruption |
| Day 4 API | Pytest (TestClient) | `test_api_bank_*.py`, `test_api_d4_bar.py`, `bar_journeys.py` | 34 routes, per-company permissions, SoD, rollback, junk input; D and A over HTTP with the demo actors |
| Banking UI | Vitest | `frontend/src/features/bank/**` | import gating, figures, chips, manual-match totals, allowed_actions, restricted states (fixtures use non-bar numbers) |
| Bar journey | Playwright | `16-bank-bar-journey-d`, `17-d4-screens` | D in the real UI (import, matching, proposals, adjustments, approval, sign-off, 14 figures, D-J1/D-J2, A's BT-1005); Day 4 pages at 4 viewports with axe |

Full Pytest, Vitest and Playwright runs go through one lock (`run_locked.py`, outside the repo) so parallel agents
never overlap them.

The full backend suite runs with `pytest -n 3` on this machine (machine load; `-n 6` when nothing else runs).

Finance stages add calculation tests that load expected values from `docs/financial-rules/bar/*.yaml`
and never copy figures into test code.
