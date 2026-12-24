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

The full backend suite runs with `pytest -n 6` (pytest-xdist).

Finance stages add calculation tests that load expected values from `docs/financial-rules/bar/*.yaml`
and never copy figures into test code.
