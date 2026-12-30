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

Day 5 additions:

| Layer | Tool | Where | Day 5 coverage |
|---|---|---|---|
| Schema and ledger | Pytest | `test_d5_schema.py`, `test_d5_ledger.py`, `test_fx_rates.py` | every Day 5 CHECK/trigger, upgrade 0004→0005 on a populated DB and downgrade, proposed journals, rate maintenance |
| Revaluation and positions | Pytest | `test_fx_bar_e.py`, `test_fx_engine.py` | E end to end at engine level (items, E-J1 line by line, exact half, SoD, posting), signs, missing rates, stale, register |
| Settlement and banking FX | Pytest | `test_d5_bar_k.py`, `test_d5_settlement.py`, AP/AR/bank tests | K-J1, K-J2, BF-J1, A from the YAML; bank choice; part receipts; carrying after revaluation; foreign-currency bank adjustments |
| Treasury | Pytest | `test_d5_bar_contract.py`, `test_treasury_*.py` | all 17 €2m figures (revaluation absent, proposed, posted); exposure, FX transactions, intercompany, cash, liquidity |
| Seed and data quality | Pytest + seed CLI | `test_seed_day5.py`, `test_data_quality_day5.py` | chart 42, 504 rates (8 bar EURGBP only), grants = plan; each Day 5 check fails on a corruption |
| Day 5 API | Pytest (TestClient) | `test_api_fx.py`, `test_api_treasury*.py`, `test_api_settlement.py`, `test_api_d5_bar.py` | 28 routes, per-company permissions, SoD, IC approval in both companies, junk input; E, A, €2m over HTTP with the demo actors |
| Treasury and AP/AR UI | Vitest | `frontend/src/features/treasury/**`, `features/{ap,ar}/**` | every screen, synthetic-rate statement on every rate screen, allowed_actions, no float, bank selects |
| Bar journey | Playwright | `18-fx-bar-journey`, `19-d5-screens` | E (Proposed), K-J1/K-J2, BF-J1, 17 €2m figures, realised register in the real UI; FX close on MPME non-bar data; Treasury at 4 viewports with axe |

Day 6 additions:

| Layer | Tool | Where | Day 6 coverage |
|---|---|---|---|
| Schema | Pytest | `test_d6_schema.py`, migration pins | every Day 6 CHECK/trigger, upgrade 0005→0006 on a populated DB keeps rows and triggers, downgrade restores 0005 |
| Project engines | Pytest | `test_d6_bar_f.py`, `test_project_*.py` | all 24 F figures from the YAML on the take-on path and the ledger path (equivalence), no journal from F, workflows and SoD, actuals, commitments, margin maths |
| Retention | Pytest | `test_d6_bar_c.py`, `test_d6_retention*.py`, `test_bank_bsr.py` | C-J3..C-J6 line by line and held figures in isolated DBs with future periods opened; 31 Oct disclosure; currency refusal; 1110 balance-sheet rec after releases |
| Seed and data quality | Pytest + seed CLI | `test_seed_day6.py`, `test_data_quality_day6.py` | 61 permissions, 269 grants, project master data; Day 6 tables empty; each Day 6 check fails on a corruption |
| Day 6 API | Pytest (TestClient) | `test_api_projects.py`, `test_api_retention.py`, `test_api_d6_bar.py` | 33 routes, per-company permissions, SoD, malformed as_at, F and C over HTTP with the demo actors |
| Project Finance UI | Vitest | `frontend/src/features/projects/**`, `ContractsDay6.test.tsx`, `ApprovalsProjects.test.tsx` | every tab, figures from server values, honesty labels, no nested lists, axe-core on rendered pages |
| Bar journeys | Playwright | `20-project-bar-journey`, `21-d6-screens`, `22-retention-future-periods` | F and C release 1 in the shared e2e DB; Day 6 screens at 4 viewports with axe; C-J3..C-J6 in a second backend + Vite pair (demo date 2027-12-31) |

Day 7 additions:

| Layer | Tool | Where | Day 7 coverage |
|---|---|---|---|
| Schema | Pytest | `test_d7_schema.py`, migration pins | every Day 7 CHECK/trigger (SoD, immutability, 2240 employee counterparty), upgrade 0006→0007 on a populated DB keeps rows and triggers, downgrade |
| Payroll engine | Pytest | `test_d7_bar_g.py`, `test_payroll_engine.py` | all 36 per-employee values, 12 totals, 11 figures and G-J1/G-J2 line by line from the YAML; exact-half and chaining cases; L5 adoption and refusal; isolated DB posts G-J2 |
| Contractor hours | Pytest | `test_d7_bar_b.py` | B's 10 figures, the cost-flow links and reconciliation, disputed hours not provided, journals never re-posted |
| Expenses and requisitions | Pytest | `test_expenses_claims.py`, `test_expenses_reimbursement.py`, `test_requisitions.py` | workflows, SoD, postings to 2240 and the bank, project actuals through the ledger, requisition → draft PO |
| Seed and data quality | Pytest + seed CLI | `test_seed_day7.py`, `test_data_quality_day7.py` | 250 employees, G's three exact, rule set = YAML, grants; each Day 7 check fails on a corruption |
| Day 7 API | Pytest (TestClient) | `test_api_d7_bar.py`, `test_api_payroll*.py`, `test_api_expenses.py`, `test_api_requisitions.py`, `test_api_workforce.py` | 47 routes, per-company permissions, pay-field visibility, SoD, G and B over HTTP with the demo actors |
| Payroll, Expenses, requisitions, cost flow UI | Vitest | `features/payroll/**`, `features/expenses/**`, `Requisitions.test.tsx`, `CostFlow.test.tsx`, `ApprovalsWorkforce.test.tsx`, `GlWorkforceLink.test.tsx` | every screen, G and B figures read from the YAML, scope warning verbatim, role-filtered sections, My pay, axe-core |
| Bar journeys | Playwright | `23-workforce-bar-journey`, `24-d7-screens` | G (run, G-J1, L5 adopted as G-J2) and B cost flow in the shared e2e DB; expense claim on a 390 px phone, reimbursement, requisition → PO on November/MRD; Day 7 screens at 4 viewports with axe |

Day 8 additions:

| Layer | Tool | Where | Day 8 coverage |
|---|---|---|---|
| Schema | Pytest | `test_d8_schema.py`, migration pins | 12 tables, 47 triggers (SoD, status steps, frozen lines/comments, insert-only `report_runs`), upgrade 0007 to 0008 on a populated DB keeps rows and triggers, downgrade |
| Statements and bar H | Pytest | `test_d8_bar_h.py`, `test_reporting_engine.py`, `test_reporting_h_world.py` | H0-H7 from the YAML in an isolated DB built through the app (25 journals line by line with every dimension, TB, P&L, BS + retention note, CF, figures, drill sums, shared-DB timing and derived TB); unmapped accounts, unclassified movement, FY-crossing refusal, other entities in their own currency |
| Project profitability (bar F), FP&A, pack, export, KPIs | Pytest | `test_d8_bar_f.py`, `test_reporting_projects.py`, `test_fpa_*.py`, `test_pack_*.py`, `test_export_*.py` | F's 24 figures + breakdowns = YAML = Day 6 for every project; budget import errors, variance rules, live outturn, scenarios, pack workflow and fingerprint, exports = engine output = H |
| Seed and data quality | Pytest + seed CLI | `test_seed_day8.py`, `test_data_quality_day8.py` | 85 permissions, 369 grants, definitions covering all 46 accounts; each Day 8 check fails on a corruption |
| Day 8 API | Pytest (TestClient) | `test_api_d8_bar.py`, `test_api_reports*.py`, `test_api_fpa*.py` | 39 routes, role matrix, SoD 403s, workflow 409s, H and F over HTTP, exports |
| Reporting and FP&A UI | Vitest | `features/reporting/**`, `features/fpa/**` | every screen, bar figures read from the YAML, real-shaped API fixtures, states, restricted views, axe-core |
| Bar journeys | Playwright | `25-reporting-bar-journey`, `26-d8-screens`, `27-h-statements` | D1 postings, H6/H7, F1 and the FP&A/pack walk in the shared e2e DB; Day 8 screens at 4 viewports with axe; H1-H5 on the third pair (8102/5176) |

Day 9 additions:

| Layer | Tool | Where | Day 9 coverage |
|---|---|---|---|
| Schema | Pytest | `test_d9_schema.py`, migration pins | 15 tables, 59 triggers, upgrade 0008 to 0009 on a populated DB keeps rows and triggers, downgrade drops configuration and refuses activity rows |
| Close and bar H | Pytest | `test_d9_bar_h.py`, `test_d9_bar_approvals.py`, `test_close_period.py`, `test_close_after.py`, `test_close_audit.py`, `test_controls_eval.py`, `test_d9_p0_hardening.py` | an isolated close world built through the app (`close_world.py`) stopped at H's `before_attempt_1`: attempt 1 blocked by exactly CC6 and CC8 with every measured value from the YAML, E-J1 by a non-preparer, H-J5, attempt 2 passes, P01 Closed, closed-period rejection, statements unchanged |
| Controls, findings, evidence, compliance, backup | Pytest | `test_control_tests_engine.py`, `test_findings_engine.py`, `test_evidence_*.py`, `test_compliance_engine.py`, `test_backup.py` | tests and sign-offs with SoD, finding life cycle, evidence hashing and limits, calendar, a backup recoverable only after a restore into a temp DB |
| Approval matrix and SoD | Pytest | `test_approval_matrix*.py`, `test_access_*.py`, `test_d9_permission_matrix.py`, `test_d9_permission_sod.py` | bands fail closed, the £1M limit, hooks on every earlier approve path; every state-changing route (declared in `tests/d9_routes.py`, checked against `openapi.json`) probed for every role lacking its permission, SoD attacks on every flagged route, nothing changed on refusal |
| Seed and data quality | Pytest + seed CLI | `test_seed_day9.py`, `test_data_quality_day9.py` | 101 permissions, 423 grants, register, matrix, SoD rules, calendar; each Day 9 check fails on a corruption |
| Day 9 API | Pytest (TestClient) | `test_api_d9_*.py` | 38 routes, the close bar over HTTP, workflow 409s, audit rows |
| Audit, controls and backups UI | Vitest | `features/audit/**`, `features/admin/backups/**`, `services/auditApi.test.ts` | every screen, real-shaped API fixtures, states, restricted views, axe-core |
| Close journey | Playwright | `28-d9-screens`, `29-close-journey` (project `d9-close`), `30-after-close` (projects `d9-after-*`) | Day 9 screens at 4 viewports with axe; the close in the shared e2e DB as the last step after every viewport; after it, October rejected and H's statements unchanged at 4 viewports |

Rule 2b on Days 7, 8 and 9: one integrated full Pytest + Vitest per wave on a frozen snapshot, through the suite lock.

Full Pytest, Vitest and Playwright runs go through one lock (`run_locked.py`, outside the repo; Day 6 uses
`run_locked_d6.py` on the same lock directory, stale only when the owner process is gone) so parallel agents
never overlap them. Full Vitest runs use `--maxWorkers=3` on this machine (more workers caused load timeouts).

The full backend suite runs with `pytest -n 3` on this machine (machine load; `-n 6` when nothing else runs).

Finance stages add calculation tests that load expected values from `docs/financial-rules/bar/*.yaml`
and never copy figures into test code.
