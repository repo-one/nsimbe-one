# Video evidence register

Tracks, per video, whether every item that `MASTER_BUILD_PROMPT.md` PART 10 says the video must show exists in the repository and has been verified. A video is not filmed until every row is "ready". Nothing is marked ready on the basis of intention.

How to read the columns:

- Evidence: the file, command, URL route, username or screenshot that will be on screen.
- Verified how: the test that exercises it, or "manual" with what was checked. "Not run" means nobody has executed it for this register.
- Status: `ready` (evidence exists now and its verification is stated) or `not ready`.

Figures are quoted "at time of writing" from `docs/test-evidence/day-01/README.md` and `docs/stage-reports/day-01-rounds.md` and must be re-read from a fresh run before filming. Repository root: `<repo>`. All data is synthetic.

Terminology: the e2e column entries refer to files in `frontend/tests/e2e/`; backend tests are in `backend/tests/`.

## Video 1: Foundation (Day 1)

Production file: `docs/video-series/video-01-foundation.md`.

Source items: PART 10.4 (show: Node.js and Python environments, project structure, SQLite, migrations, three entities, company selector, Finance Home, mobile view; explain Node.js frontend toolchain and Python financial processing) and PART 9 Day 1 "Demonstrate" (environment starting, versions, database creation, initial migrations, three companies, company selector, user and department records, desktop and mobile views, technology decisions, enterprise comparison).

| Required item | Evidence (file / command / route / screenshot) | Verified how | Status |
|---|---|---|---|
| Node.js and Python versions | Command `.\scripts\versions.ps1` (prints Python, SQLite library, Node, npm, git, Edge) | Manual: run by the author of this register on 2026-11-16; printed Python 3.13.9, SQLite 3.51.0, Node v24.19.0, npm 11.17.0, Edge 157.0.4341.60. Re-run on camera. | ready |
| Node.js and Python environments set up | Command `.\scripts\setup.ps1` (creates `backend\.venv`, installs `backend\requirements.txt`, runs `npm ci`); files `.nvmrc`, `backend/requirements.txt`, `frontend/package.json` (`engines.node`) | Files read. `setup.ps1` header read; not run for this register (it reinstalls dependencies). Real output must be filmed from a run or the shot dropped. | not ready |
| Environment starting | Command `.\scripts\dev.ps1` (API `http://127.0.0.1:8000`, web app `http://127.0.0.1:5173`, health `http://127.0.0.1:8000/api/v1/health`) | Not run: ports 8000 and 5173 are reserved for developers and may be in use. Equivalent stack is started by `frontend/playwright.config.ts` on 8100 and 5174 and exercised by `01-health.spec.ts` (health through the web proxy). Rehearse `dev.ps1` before filming. | not ready |
| Project structure | Folders `backend/` (`app/` with api, core, database, demo_data, models, permissions, schemas, services; `migrations/`; `tests/`), `frontend/` (`src/`, `tests/e2e/`), `scripts/`, `data/`, `docs/`; diagram in `ARCHITECTURE.md` | Manual: folder listing read on 2026-11-16 | ready |
| One authoritative API, Python owns financial processing (explain) | `backend/app/main.py`, `backend/requirements.txt`; text in `ARCHITECTURE.md` "Technology decisions" | Manual: documents read. `docs/api/openapi.json` is checked against the live app by `backend/tests/test_docs_openapi.py`. | ready |
| Node.js is the frontend toolchain only (explain) | `frontend/package.json` (`scripts`: dev, build, test, lint, typecheck, e2e); `ARCHITECTURE.md` | Manual: file read. `npm run typecheck`, `npm run lint` and `npm run test` recorded as passing in `docs/test-evidence/day-01/README.md` (at time of writing). | ready |
| SQLite | `backend/app/database/session.py` (`create_db_engine`: `PRAGMA foreign_keys=ON`, WAL for file databases); `DATABASE_DESIGN.md` sections 2.2 and 2.3 | `backend/tests/test_foundation_migration.py::test_foreign_keys_pragma_is_on_for_new_connections` (pytest 210 passed at time of writing, `docs/stage-reports/day-01-rounds.md`) | ready |
| Foreign keys on for every connection (explain) | Same as above | Same test as above | ready |
| Database creation | Command `.\scripts\reset-db.ps1` with `NSIMBE_DEMO_PASSWORD` set (12+ characters); `data\db\` does not exist at time of writing, so the database is created on camera | The same commands (`alembic upgrade head`, `seed --reset`) run in `frontend/tests/e2e/support/global-setup.ts` and passed (113 passed, 3 skipped, `docs/test-evidence/day-01/README.md`). `reset-db.ps1` itself was not run for this register. | ready |
| Initial migrations | Command `cd backend; .venv\Scripts\alembic current` after reset; file `backend/migrations/versions/0001_day1_foundation.py`; `DATABASE_DESIGN.md` section 4 | `backend/tests/test_foundation_migration.py` (`test_upgrade_creates_exactly_the_day1_to_day3_tables`, `test_upgrade_records_the_head_revision`, `test_downgrade_to_base_removes_all_tables`, `test_migration_matches_models`) | ready |
| Database schema (footage) | `docs/database/erd.md`, `docs/database/data-dictionary.md` | Data dictionary compared with SQLite PRAGMA output with 0 differences (P6 round 1, `docs/stage-reports/day-01-rounds.md`) | ready |
| Three entities | Routes `/` (group view) and `/?entity=MCUK`, `/?entity=MIEG`, `/?entity=MPME`; `GET /api/v1/companies`; seed `backend/app/demo_data/companies.py` | `02-finance-home.spec.ts` ("group view lists exactly the companies the API returns", "selecting each entity shows that entity, its cost centres and keeps the URL in step"); screenshots `docs/test-evidence/day-01/screenshots/finance-home-group-desktop-1920.png` and `finance-home-entity-desktop-1920.png` | ready |
| Company selector | Header entity selector on `/`; `frontend/src/components/CompanySelect.tsx`; URL `?entity=` | `02-finance-home.spec.ts` ("the entity in the URL survives reload and a round trip through Administration"); `07-keyboard.spec.ts` (Tab reaches the selector) | ready |
| Finance Home | Route `/` signed in as `nicholas.ashdown` (Group Finance Director, group scope); `frontend/src/features/home/` | `02-finance-home.spec.ts`; `08-axe.spec.ts` (0 serious or critical violations on all 28 scans at time of writing, `axe-results.json`); screenshots `finance-home-group-*.png` and `finance-home-entity-*.png` in `docs/test-evidence/day-01/screenshots/` | ready |
| Monthly financial periods per entity | Route `/admin/calendar`, and the periods table on the entity view of `/`; `GET /api/v1/financial-periods?company_id=` | `03-admin.spec.ts` ("calendar: periods for every offered fiscal year and the currencies match the API"); `backend/tests/test_data_quality.py` (financial period consistency). The video must not state the financial-year convention or name periods. | ready |
| User and department records | Routes `/admin/users`, `/admin/organisation`; `GET /api/v1/users`, `GET /api/v1/departments`; seed `backend/app/demo_data/people.py`, `companies.py` | `03-admin.spec.ts` ("users: count, 25 per page, pagination and search match the API", "organisation: departments and cost centres match the API for an entity and for the group", "roles: every role and its user count match the API"); screenshots `users-*.png` | ready |
| Company isolation enforced on the server (explain and demonstrate) | Sign in as `michael.brennan` (project manager, MCUK), open `/?entity=MIEG` and `/admin/users`; `backend/app/permissions/access.py` | `04-restricted.spec.ts` (both tests: Restricted with no `/users` or `/roles` request and server 403; foreign entity falls back with notice and server 404); `backend/tests/test_api_access.py::test_other_company_is_404_on_every_company_scoped_endpoint` | ready |
| Desktop view | Screenshots `finance-home-entity-desktop-1920.png`, `finance-home-entity-laptop-1440.png`, `finance-home-group-desktop-1920.png`, `users-desktop-1920.png` in `docs/test-evidence/day-01/screenshots/`; live app at 1920x1080 | `09-layout-and-screenshots.spec.ts` (screenshots and no horizontal page overflow at all four viewports) | ready |
| Mobile view | Screenshots `finance-home-entity-mobile-390.png`, `finance-home-group-mobile-390.png`, `users-mobile-390.png`; live app in Edge device emulation at 390x844 with the menu drawer | `09-layout-and-screenshots.spec.ts` (mobile-390 project), `07-keyboard.spec.ts` (drawer focus trap, Escape and focus return; runs at mobile-390 only) | ready |
| Synthetic data labelling | "Synthetic demonstration data" band on every page (`frontend/src/layouts/AppShell.tsx`, `frontend/src/features/auth/LoginPage.tsx`); `system_settings` `data.classification = synthetic`; `GET /api/v1/health` returns `data_classification` | `frontend/src/app/session.test.tsx` (band text); `backend/tests/test_api_contract.py::test_health_reports_settings_and_synthetic_classification`; `backend/tests/test_data_quality.py` (settings and synthetic labelling check); every screenshot shows the band | ready |
| Not-built destinations shown honestly | Navigation rail: 12 entries labelled "Not built yet" (`frontend/src/app/navigation.ts`) | `06-navigation.spec.ts` ("the 12 not-built destinations are not links and say \"Not built yet\"") | ready |
| Test output (PART 10.3) | `docs/test-evidence/day-01/README.md` (113 passed, 3 skipped e2e; pytest 210 passed; typecheck and lint exit 0, at time of writing); command `cd backend; .venv\Scripts\python -m pytest -q -p no:warnings` | Pytest 210 passed and e2e 113 passed, 3 skipped are in both the evidence README and the round log. The Vitest count is inconsistent: the README says 51 passed, the round log (P4 round 2) says 53. Do not quote a Vitest figure until `npm run test` has been run again. | ready (quote pytest and e2e only) |
| Actual code (PART 10.3) | `backend/app/main.py`, `backend/app/database/session.py`, `backend/migrations/versions/0001_day1_foundation.py`, `backend/app/permissions/access.py`, `frontend/package.json`, `frontend/src/app/navigation.ts` | Manual: files exist and were read | ready |
| Architecture (PART 10.3) | `ARCHITECTURE.md` diagram; `docs/database/erd.md` | Manual: documents read | ready |
| Enterprise alternative | `ARCHITECTURE.md` "Enterprise comparison (Day 1)": managed cloud database, cloud hosting, enterprise identity (SSO, MFA, SCIM) and governance; no prices | Manual: text read; narration contains no prices | ready |
| Accessibility claim (only if mentioned) | `docs/test-evidence/day-01/axe-results.json` | 28 scans, 0 serious or critical at time of writing; automated checks only, not a conformance claim | ready |

Overall Video 1 status: not ready to film until `setup.ps1` and `dev.ps1` have been rehearsed (two rows above) and the figures re-read from a fresh run.

Day 2 note for Video 1: the rows above describe the Day 1 state. Since Day 2, General Ledger is a live destination, so the navigation rail has 11 "Not built yet" entries (not 12) and `06-navigation.spec.ts` was changed to match. Video 1 shots 20 and 21 and the narration "the other 12 destinations" are true only of the Day 1 build; before filming Video 1 from the current build, change that wording or film from the Day 1 state.

## Video 2: Accounting (Day 2)

Production file: `docs/video-series/video-02-accounting.md` (script written; **nothing has been recorded**).

Source items: PART 10.5 (show: chart of accounts, journal, validation, posting, ledger, trial balance, invalid journal rejection; explain double-entry accounting), PART 9 Day 2 (demonstrate a 100,000 pound materials journal and an unbalanced journal rejection; enterprise comparison SAP S/4HANA and Oracle Fusion Cloud ERP) and PART 10.3 (actual application, code, database, architecture, test output, a clear engineering decision).

Bar figures (frozen, v2; read them from the live screen and the bar YAML, `docs/financial-rules/bar/scenario-day2-materials-journal.yaml`, not from this register): `MJ-UK-2026-11-0001` Dr 5100 / Cr 2160, 10000000 minor each, posted; trial balance as at 2026-11-10 with two rows and equal totals; `MJ-UK-2026-11-0002` rejected, imbalance 100 minor, ledger and trial balance unchanged.

How "ready" is used here: the features exist in the code and are covered by the tests named below, but no footage exists and the Day 2 browser evidence comes from piece P5. A row is `ready` only if everything it needs on screen exists now and its verification is stated. Rows that need screens or footage stay `not ready` until the evidence is captured. End-to-end evidence is expected in `docs/test-evidence/day-02/` (written by P5). At the time of writing that folder holds `run-info.json` and a `screenshots/` folder from a run in progress; this register has not read, verified or relied on any file in it. List its files and read its README before using any of it. Backend test figures: see the "P6 run" line at the end of this section.

| Required item | Evidence (file / command / route / screenshot) | Verified how | Status |
|---|---|---|---|
| Chart of accounts | Route `/gl/accounts?entity=MCUK` (search and type filter); `GET /api/v1/accounts` (33 accounts); `backend/app/demo_data/gl_reference.py`; the 5100 and 2160 rows | `backend/tests/test_gl_chart.py` (`test_reference_data_matches_the_bar_exactly` parses the bar's section 8 table), `test_api_gl.py::test_accounts_and_projects`; Vitest `frontend/src/features/gl/Gl.test.tsx`. Screens: P5 e2e (`11-gl-screens.spec.ts`) and screenshots in `docs/test-evidence/day-02/`, not yet verified by this register. | not ready (footage and P5 evidence) |
| Journal (draft, entry form, workflow) | Routes `/gl/journals`, `/gl/journals/new`, `/gl/journals/:id`; users `hannah.doyle` (prepares), `richard.ashworth` (approves, posts); API `POST /api/v1/journals` and the workflow calls | `backend/tests/test_gl_workflow.py`, `test_api_gl.py` (permissions per company, SoD, audit rows), `test_api_gl_bar.py::test_mj_0001_goes_draft_to_pending_to_approved_to_posted`; e2e `10-gl-bar-journey.spec.ts` (P5) | not ready (footage and P5 evidence) |
| Validation | `backend/app/engines/ledger/validation.py` (`validate_journal`); form text "Balanced" / "Out of balance by 1.00" (`frontend/src/features/gl/journalForm.ts`); 422 `journal_rejected` body (`API_SPECIFICATION.md` 8.2) | `backend/tests/test_gl_validation.py` (every reason code), `test_api_gl.py::test_structural_errors_are_422_and_save_nothing`, `test_api_gl.py::test_closed_and_future_periods_reject_at_submit`; `frontend/src/features/gl/journalForm.test.ts` | not ready (footage) |
| Posting | `POST /api/v1/journals/{id}/post`; `backend/app/engines/ledger/service.py::post`; `ledger_entries` rows | `test_gl_workflow.py::test_post_creates_one_entry_per_line_and_sets_posted`, `test_gl_bar.py::test_mj_0001_lines_and_ledger_entries_match_the_bar`, `test_gl_triggers.py` (posted records frozen) | not ready (footage) |
| Ledger | Route `/gl/ledger?account=5100`; `GET /api/v1/ledger` | `test_api_gl.py::test_ledger_opening_running_and_closing_balances`, `test_api_gl_bar.py::test_rejected_journal_never_reaches_the_ledger` | not ready (footage and P5 evidence) |
| Trial balance | Route `/gl/trial-balance?as_at=2026-11-10`; `GET /api/v1/trial-balance` | `test_gl_bar.py::test_trial_balance_equals_the_bar_exactly`, `test_api_gl_bar.py::test_trial_balance_equals_the_bar_exactly` (both load the YAML) | not ready (footage and P5 evidence) |
| Invalid journal rejection | The second journal (credit 99,999.00) submitted by `hannah.doyle`; status Rejected, `MJ-UK-2026-11-0002`, reason with difference 1.00 (debits exceed credits), imbalance 100 minor | `test_gl_bar.py::test_mj_0002_is_rejected_for_the_bar_imbalance_and_changes_nothing`, `test_api_gl_bar.py::test_mj_0002_is_rejected_for_the_exact_imbalance`; e2e `10-gl-bar-journey.spec.ts` (P5) | not ready (footage and P5 evidence) |
| Explain double-entry accounting | `docs/video-series/video-02-accounting.md` sections 3 and 9 (narration and technical explanation; T-account explainer card is shot 4, still to be made) | Manual: script text read against the bar's workings (`scenario-day2-materials-journal.md` section 2). The card does not exist yet. | ready (script text only) |
| Approver differs from preparer (engineering decision) | `backend/app/engines/ledger/service.py::approve`, `backend/migrations/versions/0002_day2_general_ledger.py` (`ck_journal_headers_approver_not_preparer`), `backend/app/services/gl.py::allowed_actions` | `test_gl_workflow.py::test_the_preparer_cannot_approve_their_own_journal`, `test_gl_triggers.py::test_database_refuses_approver_equal_to_preparer`, `test_api_gl.py::test_preparer_cannot_approve_their_own_journal` | ready (code and tests); on-screen shot not recorded |
| Immutability of posted records | Seven triggers: `docs/database/data-dictionary.md` "Day 2 triggers"; `0002_day2_general_ledger.py` | `backend/tests/test_gl_triggers.py` (ledger entries, posted lines, posted and rejected headers) | ready (code and tests); on-screen shot not recorded |
| Database schema (footage) | `docs/database/erd.md` (Day 2 tables), `docs/database/data-dictionary.md`, `DATABASE_DESIGN.md` sections 1.2, 1.3, 2.10 to 2.13, 3.4 | Data dictionary generated from and compared with `PRAGMA table_info`, foreign keys, indexes and triggers of a temporary database migrated to head: 20 tables, 169 columns, 0 differences (P6 round 1; method in `DATABASE_DESIGN.md` section 8) | ready |
| Actual code (PART 10.3) | `backend/app/engines/ledger/money.py`, `validation.py`, `service.py`, `queries.py`; `backend/migrations/versions/0002_day2_general_ledger.py`; `backend/app/api/gl.py` | Manual: files exist and were read for the P6 docs | ready |
| Migration | Command `cd backend; .venv\Scripts\alembic current` (expected `0002_day2_general_ledger (head)`); `.\scripts\reset-db.ps1` | Upgrade, downgrade and upgrade from a Day 1 database with data are tested in `backend/tests/test_gl_migration.py`. The commands were not run on the demonstration database for this register. | not ready (rehearse on camera) |
| Ledger starts empty | `reset-db.ps1` output (seed counts, "General ledger starts empty" check) | `backend/tests/test_data_quality.py`, `test_seed.py` (seed creates no journals) | ready (tests); terminal output not recorded |
| Test output (PART 10.3) | Command `cd backend; .venv\Scripts\python -m pytest -n 6 -q -p no:warnings`; `cd frontend; npx vitest run`; `docs/test-evidence/day-02/` (P5, Playwright) | See "P6 run" below. Playwright figures come from P5 and are not quoted here. | ready (pytest and Vitest only, from the P6 run); not recorded |
| Enterprise alternative | `docs/video-series/video-02-accounting.md` section 10: SAP S/4HANA and Oracle Fusion Cloud ERP, general capability categories only, no prices | The slide's lines have **not** been checked against current vendor documentation. The script states this and requires each line to be sourced or deleted before recording. | not ready |
| Not-built features stated honestly (PART 8) | Script sections 3, 9 and 12; `KNOWN_LIMITATIONS.md`: foreign-currency journals, supplier and customer records, account maintenance, year-end roll-forward, multi-level approval | Manual: the script makes no claim for any of these. `API_SPECIFICATION.md` 8.1 and section 7 state the same limits. | ready |
| Accessibility claim (only if mentioned) | `docs/test-evidence/day-02/` axe results, if P5 produces them | Not verified by this register | not ready |

P6 run (2026-11-16, after the docs were written; at time of writing, re-read before filming): `cd backend; .venv\Scripts\python.exe -m pytest -n 6 -q` gave 481 passed, 0 failed (3 min 5 s); `cd frontend; npx vitest run` gave 11 test files and 132 tests passed. Playwright was not run by P6.

Overall Video 2 status: **not ready to film.** The script exists; no shot has been recorded; the Day 2 browser evidence from P5 has not been verified; the enterprise slide is unchecked against vendor documentation; the figures in the narration's closing must be re-read from a fresh run.

## Video 3: AP, AR and contractors (Day 3)

Production file: `docs/video-series/video-03-ap-ar-contractors.md` (script written; **nothing has been recorded**).

Source items: PART 10.6 (show: supplier, purchase order, invoice, approval, payment batch, customer receipt, contractor timesheet; explain the connected transaction lifecycle), PART 9 Day 3 (the bar journeys A, B, C; enterprise comparison Coupa, Tipalti, Basware) and PART 10.3 (actual application, code, database, architecture, test output, a clear engineering decision).

Bar figures (frozen, v2; read them from the live screen and the bar YAML, `docs/financial-rules/bar/scenario-A.yaml`, `scenario-B.yaml` and `scenario-C.yaml`, not from this register): scenario A, a EUR invoice of 12500000 minor at 0.8650, paid at 0.8700, realised FX -62500, supplier balance 0; scenario B, 160.00 h submitted, 140.00 h approved, 20.00 h disputed, 875000 minor payable, nothing posted for the disputed hours; scenario C, gross 50000000 minor, 5% retention 2500000, amount due 47500000, receipt 47500000, retention held 2500000. The exchange rates are synthetic.

How "ready" is used here: the backend feature exists in the code and is covered by the tests named below. **No footage exists.** The Day 3 screens are built (P6 and P7 accepted per the coordinator) and the routes below were checked against `frontend/src/app/App.tsx`; they have not been seen running by this register, so rows that need a screen stay `not ready` until footage and browser evidence exist. Browser evidence is being written by P8: `frontend/tests/e2e/12-ap-bar-journey-a.spec.ts`, `13-contractor-bar-journey-b.spec.ts`, `14-ar-bar-journey-c.spec.ts` and `15-d3-screens.spec.ts` are **being written (P8); no run yet**, and no result is claimed. `docs/test-evidence/day-03/` has not been read. Test file names below are files that exist in `backend/tests/`; the count of tests is only what the "P9 run" line states.

| Required item | Evidence (file / command / route / screenshot) | Verified how | Status |
|---|---|---|---|
| Supplier | Routes `/ap/suppliers`, `/ap/suppliers/new`; `GET /api/v1/suppliers`, `POST /api/v1/suppliers`; seed bar supplier `SUP-DE-RHEIN` (`backend/app/demo_data/suppliers.py`) | `backend/tests/test_api_ap.py` (supplier list, create, update, currency lock, isolation), `test_ap_workflow.py::test_supplier_create_and_update`, `test_seed_day3.py`, `test_d3_schema.py` (code format and uniqueness) | not ready (footage; e2e being written by P8) |
| Purchase order | Routes `/procurement/purchase-orders`, `/procurement/purchase-orders/new`; `POST /api/v1/purchase-orders` and `/submit`, `/approve`; users `hannah.doyle` (prepares), `james.holloway` (approves); PO-UK-2026-0412 | `test_api_ap.py::test_po_lifecycle_and_allowed_actions_per_caller`, `test_po_segregation_of_duties_for_a_user_who_can_prepare_and_approve`; `test_api_d3_bar.py::test_a_po_goes_draft_pending_approved_and_the_preparer_cannot_approve`; `test_ap_workflow.py::test_po_workflow_sod_reject_cancel_and_audit` | not ready (footage; e2e being written by P8) |
| Goods receipt | `POST /api/v1/purchase-orders/{id}/goods-receipts`; user `michael.brennan`; GRN-UK-2026-0791 | `test_api_d3_bar.py::test_a_goods_receipt_is_recorded_against_the_po`; `test_ap_workflow.py::test_goods_receipt_rules_and_po_position`; `test_d3_schema.py::test_goods_receipts_need_an_approved_order_and_cannot_over_receive` | not ready (footage; e2e being written by P8) |
| Invoice (supplier invoice, three-way match, duplicate check) | Routes `/ap/invoices/new`, `/ap/invoices/:id`; `POST /api/v1/supplier-invoices`; RB-2026-88213 | `test_api_d3_bar.py::test_a_three_way_match_passes_with_zero_variance_and_the_due_date_follows_terms`; `test_ap_workflow.py::test_match_variance_blocks_submit_quantity_and_price`, `test_duplicate_invoice_exact_refused_possible_flagged`; `test_ap_bar.py::test_scenario_a_supplier_to_payment` (reads the YAML) | not ready (footage; e2e being written by P8) |
| Approval (second person posts the journal) | `POST /api/v1/supplier-invoices/{id}/approve`; `GET /api/v1/approvals`; users `sophie.hartley` (prepares), `james.holloway` (approves) | `test_api_d3_bar.py::test_a_invoice_approval_posts_a_j1_line_by_line`; `test_ap_workflow.py::test_invoice_sod_reject_cancel_and_audit`; `test_gl_subledger.py::test_bar_scenario_a_posts_a_j1_and_a_j2_exactly`; `test_api_d3_security.py::test_approvals_queue_lists_what_the_caller_can_decide_and_never_their_own` | not ready (footage; e2e being written by P8) |
| Payment batch (three different people, realised FX) | Routes `/ap/payment-batches/new`, `/ap/payment-batches/:id`; `GET /api/v1/payment-batches/proposal`, `POST /api/v1/payment-batches`, `/submit`, `/approve`, `/release`; users `sophie.hartley`, `richard.ashworth`, `harriet.lowe`; PAY-UK-3310 | `test_api_d3_bar.py::test_a_payment_proposal_shows_the_rate_functional_amount_and_realised_fx`, `test_a_batch_sod_creator_approver_releaser_are_three_different_users`, `test_a_release_posts_a_j2_line_by_line_with_realised_fx`, `test_a_po_open_commitment_supplier_balance_and_ledger_figures`; `test_d3_schema.py::test_payment_batch_segregation_of_duties_is_a_database_check`; `test_ap_carrying.py` | not ready (footage; e2e being written by P8) |
| Customer invoice with retention | Routes `/ar/invoices/new`, `/ar/invoices/:id`; `POST /api/v1/customer-invoices`; INV-UK-1195 | `test_api_d3_bar.py::test_c_invoice_retention_amount_due_due_date_equal_the_bar`, `test_c_j1_and_j2_line_by_line`; `test_ar_bar.py` (scenario C, reads the YAML); `test_ar_invoices.py::test_retention_is_half_up_of_gross_times_rate` | not ready (footage and e2e evidence) |
| Customer receipt | Routes `/ar/receipts/new`, `/ar/receipts/:id`; `POST /api/v1/customer-receipts`; users `emma.whitfield` (records), `richard.ashworth` (approves) | `test_api_d3_bar.py::test_c_outstanding_zero_and_retention_held_at_the_bar_date`; `test_ar_receipts.py`; `test_ar_bar.py::test_scenario_c_receipt_j2_matches_the_bar_and_clears_the_debtor` | not ready (footage; e2e being written by P8) |
| Contractor timesheet (disputed hours) | Routes `/ap/timesheets/new`, `/ap/timesheets/:id`; `POST /api/v1/timesheets`, `/approve`; users `hannah.doyle` (records), `michael.brennan` (named approver of ASG-UK-2026-031); TS-UK-2026-0457 | `test_api_d3_bar.py::test_b_timesheet_hours_status_and_values_equal_the_bar`, `test_b_approver_rules_recorder_and_other_users_cannot_decide_and_a_reason_is_needed`, `test_b_nothing_for_the_disputed_hours_reaches_the_ledger`; `test_contractors_bar.py`; `test_contractors_timesheets.py::test_only_the_named_approver_can_decide`, `test_dispute_reason_is_required_and_bounded_when_hours_are_disputed` | not ready (footage; e2e being written by P8) |
| Self-billed invoice for approved hours only | `POST /api/v1/timesheets/{id}/self-bill`; SB-UK-2026-0457 | `test_api_d3_bar.py::test_b_self_bill_is_for_approved_hours_and_needs_a_second_approver`, `test_b_j1_and_j2_line_by_line`, `test_b_ledger_5200_lct_and_contractor_balance_zero_after_payment`; `test_contractors_timesheets.py::test_self_bill_covers_approved_hours_only_once_and_not_by_the_approver` | not ready (footage; e2e being written by P8) |
| Explain the connected transaction lifecycle | `docs/video-series/video-03-ap-ar-contractors.md` sections 3 and 9 (narration and technical explanation; the explainer card is shot 3, still to be made) | Manual: script text read against the bar YAML figures and the engines. The card does not exist yet. | ready (script text only) |
| Journals trace to their documents, both ways (engineering decision) | `journal_headers.source` and `source_reference`; each document's `journal_id`; `GET /api/v1/journals/{id}` `source_document`; `engines/ledger/subledger.py` | `test_gl_subledger.py`; `test_api_d3_security.py::test_journals_link_to_their_source_document_and_manual_journals_do_not`; `test_data_quality_day3.py` (document and journal traceability checks fail on corrupted data) | ready (code and tests); on-screen shot not recorded |
| Segregation of duties in three layers (engineering decision) | Engine, API `allowed_actions`, and the CHECKs listed in `DATABASE_DESIGN.md` 9.6; payment batch `ck_payment_batches_*` | `test_d3_schema.py` (batch SoD, approver CHECKs), `test_api_d3_security.py`, `test_api_ap.py::test_po_segregation_of_duties_for_a_user_who_can_prepare_and_approve` | ready (code and tests); on-screen shot not recorded |
| Database schema (footage) | `docs/database/erd.md` (Day 3 diagrams), `docs/database/data-dictionary.md`, `DATABASE_DESIGN.md` section 9 | Data dictionary generated from and compared with `PRAGMA table_info`, foreign keys, indexes and triggers of a temporary database migrated to head: see the "P9 comparison" line below (method in `DATABASE_DESIGN.md` section 8) | ready |
| Actual code (PART 10.3) | `backend/app/engines/ap/invoices.py`, `payments.py`, `backend/app/engines/ar/invoices.py`, `receipts.py`, `backend/app/engines/contractors/timesheets.py`, `backend/app/engines/ledger/subledger.py`; `backend/migrations/versions/0003_day3_ap_ar_contractors.py` | Manual: files exist and were read for the P9 docs | ready |
| Migration | Command `cd backend; .venv\Scripts\alembic current` (expected `0003_day3_ap_ar_contractors (head)`); `.\scripts\reset-db.ps1` | Upgrade of a Day 2 database with data, downgrade, and refusal on Day 3 data are tested in `backend/tests/test_gl_migration_day3.py` and `test_d3_schema.py`. The commands were not run on the demonstration database for this register. | not ready (rehearse on camera) |
| Ledger starts empty (seed creates master data only) | `reset-db.ps1` output (seed counts, "General ledger starts empty" check) | `backend/tests/test_seed_day3.py`, `test_data_quality.py`, `test_data_quality_day3.py::test_subledger_checks_are_not_applicable_on_a_fresh_seed` | ready (tests); terminal output not recorded |
| Test output (PART 10.3) | Command `cd backend; .venv\Scripts\python -m pytest -n 6 -q -p no:warnings`; `cd frontend; npx vitest run`; `docs/test-evidence/day-03/` (P8, Playwright, not yet run) | See "P9 run" below. Playwright figures come from P8 and are not quoted here. | ready (pytest and Vitest only, from the P9 run); not recorded |
| Enterprise alternative (Coupa, Tipalti, Basware) | `docs/video-series/video-03-ap-ar-contractors.md` section 10: general capability categories only, no prices, no vendor claims | The slide's lines are **unsourced**. The script states this and requires each line, per vendor, to be sourced from current public documentation or cut before recording. | not ready |
| Not-built features stated honestly (PART 8) | Script sections 3, 9 and 12; `KNOWN_LIMITATIONS.md`: bank reconciliation (the bar's BT-1005, BT-1008, BT-1009 are not matched), FX revaluation and rate maintenance, retention releases, VAT and CIS, customer credit notes, tolerances, approval matrices | Manual: the script makes no claim for any of these. `API_SPECIFICATION.md` section 12 and `DATABASE_DESIGN.md` 9.10 state the same limits. | ready |
| Accessibility claim (only if mentioned) | `docs/test-evidence/day-03/` axe results, if P8 produces them | Not verified by this register | not ready |

P9 comparison and run results: P9 comparison: the Day 3 data dictionary was compared with a temporary database migrated to head: 41 tables, 480 columns, 134 foreign keys, 142 CHECKs, 49 UNIQUEs, 41 primary keys, 58 indexes and 85 triggers, 0 differences. P9 run (2026-11-17, at time of writing, re-read before filming): `cd backend; .venv\Scripts\python.exe -m pytest -n 3 -q -p no:warnings` gave 1315 passed in 902.67 s (15 min 2 s); `cd frontend; npm test` gave 19 test files and 292 tests passed (after P6 and P7 landed, the P9 critic's run gave 22 files and 395 tests passed). (An earlier Vitest run overlapping the pytest run failed 2 tests in `Gl.test.tsx` by 5000 ms timeouts under load; the clean re-run passed.) Playwright was not run by P9.

Overall Video 3 status: **not ready to film.** The script exists; no shot has been recorded; the browser evidence from P8 (specs 12 to 15) is not yet run and has not been verified by this register; the enterprise slide is unsourced for all three vendors; routes were checked in code only; the figures in the narration's closing must be re-read from a fresh run.

## Video 4: Reconciliation (Day 4)

Production file: `docs/video-series/video-04-reconciliation.md` (not yet created). Not yet built.

| Required item (PART 10.7) | Evidence | Verified how | Status |
|---|---|---|---|
| Bank statement import | not yet built | not yet built | not ready |
| Matching | not yet built | not yet built | not ready |
| Unmatched records | not yet built | not yet built | not ready |
| Exceptions | not yet built | not yet built | not ready |
| Manual matching | not yet built | not yet built | not ready |
| Completion | not yet built | not yet built | not ready |
| Explain how financial control is maintained | not yet built | not yet built | not ready |

## Video 5: FX and treasury (Day 5)

Production file: `docs/video-series/video-05-fx-treasury.md` (not yet created). Not yet built: no exchange rates exist (the `exchange_rates` table is deliberately absent, `DATABASE_DESIGN.md` section 1). Only the four currency records exist.

| Required item (PART 10.8) | Evidence | Verified how | Status |
|---|---|---|---|
| GBP, EUR, USD and AED | Currency records exist (`GET /api/v1/currencies`, `/admin/calendar`), but the video needs them in FX use | Day 1 only: `03-admin.spec.ts` calendar and currencies test. Not an FX feature. | not ready |
| Exchange rates | not yet built | not yet built | not ready |
| Foreign currency transaction | not yet built | not yet built | not ready |
| Revaluation | not yet built | not yet built | not ready |
| FX journal | not yet built | not yet built | not ready |
| Exposure | not yet built | not yet built | not ready |
| Explain realised and unrealised FX | not yet built | not yet built | not ready |

## Video 6: Construction project finance (Day 6)

Production file: `docs/video-series/video-06-project-finance.md` (not yet created). Not yet built.

| Required item (PART 10.9) | Evidence | Verified how | Status |
|---|---|---|---|
| Budget | not yet built | not yet built | not ready |
| Purchase commitments | not yet built | not yet built | not ready |
| Labour | not yet built | not yet built | not ready |
| Materials | not yet built | not yet built | not ready |
| Variations | not yet built | not yet built | not ready |
| Actual costs | not yet built | not yet built | not ready |
| Cost to complete | not yet built | not yet built | not ready |
| Project margin | not yet built | not yet built | not ready |
| Explain construction project profitability | not yet built | not yet built | not ready |

## Video 7: Workforce finance (Day 7)

Production file: `docs/video-series/video-07-workforce-finance.md` (not yet created). Not yet built (users exist as login records only; there are no employee, contractor, payroll, timesheet or expense records).

| Required item (PART 10.10) | Evidence | Verified how | Status |
|---|---|---|---|
| Employees | not yet built | not yet built | not ready |
| Contractors | not yet built | not yet built | not ready |
| Payroll | not yet built | not yet built | not ready |
| Timesheets | not yet built | not yet built | not ready |
| Expenses | not yet built | not yet built | not ready |
| Project allocation | not yet built | not yet built | not ready |
| Explain how workforce operations feed finance | not yet built | not yet built | not ready |

## Video 8: Reporting (Day 8)

Production file: `docs/video-series/video-08-reporting-fpa.md` (not yet created). Not yet built.

| Required item (PART 10.11) | Evidence | Verified how | Status |
|---|---|---|---|
| P&L | not yet built | not yet built | not ready |
| Balance sheet | not yet built | not yet built | not ready |
| Cash flow | not yet built | not yet built | not ready |
| Project margin | not yet built | not yet built | not ready |
| Budget variance | not yet built | not yet built | not ready |
| Forecast | not yet built | not yet built | not ready |
| Drill-down | not yet built | not yet built | not ready |
| Explain how reporting derives from the ledger | not yet built | not yet built | not ready |

## Video 9: Controls (Day 9)

Production file: `docs/video-series/video-09-audit-controls.md` (not yet created). Not yet built beyond the Day 1 and Day 2 foundations: permissions, a journal approval step and an audit log exist (login success, login failure, logout and, from Day 2, journal created, updated, submitted, rejected, approved, posted and reversal created), but there is no approval matrix, no control tests and no period close. Day 1 and Day 2 role-based access and the journal audit trail are partial evidence, not the Video 9 deliverable.

| Required item (PART 10.12) | Evidence | Verified how | Status |
|---|---|---|---|
| Permissions | Day 1 foundation (`backend/app/permissions/access.py`, `/admin/roles`) plus the Day 2 per-company general-ledger permissions (`backend/app/demo_data/gl_access.py`); the video needs the finished control set | Day 1: `04-restricted.spec.ts`, `03-admin.spec.ts`; Day 2: `backend/tests/test_api_gl.py` (permission is judged in the target company). Not the Day 9 feature. | not ready |
| Approval | Day 2 journal approval only (one approver, approver differs from preparer; no approval matrix) | `backend/tests/test_gl_workflow.py`, `test_api_gl.py`. Not the Day 9 feature. | not ready |
| Audit logs | `audit_logs`: authentication events (`auth.login.succeeded`, `auth.login.failed`, `auth.logout`) and, from Day 2, `journal.created`, `journal.updated`, `journal.submitted`, `journal.rejected`, `journal.approved`, `journal.posted`, `journal.reversal_created`; the table is not tamper-proof | Day 1: `backend/tests/test_auth.py`; Day 2: `test_api_gl.py::test_every_workflow_step_writes_an_audit_row`, `test_gl_workflow.py::test_every_workflow_step_writes_an_audit_row`. Not sufficient for the video. | not ready |
| Control tests | not yet built | not yet built | not ready |
| Reconciliations | not yet built | not yet built | not ready |
| Period close | not yet built (period status values exist; no close workflow) | not yet built | not ready |
| Explain why a finance system must show what happened and who approved it | not yet built | not yet built | not ready |

## Video 10: Launch (Day 10)

Production file: `docs/video-series/video-10-platform-launch.md` (not yet created). Not yet built: 11 of 14 destinations show "Not built yet" (Finance Home, General Ledger and Administration are live).

| Required item (PART 10.13) | Evidence | Verified how | Status |
|---|---|---|---|
| All modules | not yet built (3 of 14 destinations live) | `06-navigation.spec.ts` confirms the 11 not-built destinations | not ready |
| Desktop | not yet built (Day 1 and Day 2 screens only) | not yet built | not ready |
| Mobile | not yet built (Day 1 and Day 2 screens only) | not yet built | not ready |
| Connected transaction journey | not yet built | not yet built | not ready |
| Test results | not yet built (final run) | not yet built | not ready |
| Architecture | `ARCHITECTURE.md` exists at Day 1 scope; needs the final version | Manual | not ready |
| Explain what works, what is simulated and what an enterprise extension would require | not yet built | not yet built | not ready |

Also required for the series (PART 10.14): `production-checklist.md` and `docs/video-series/video-evidence-register.md` are listed in the PART 10.14 tree. This file is the register at the repository root; no `production-checklist.md` exists yet.
