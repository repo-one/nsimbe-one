# Day 8 backlog (non-blocking findings)

Logged under gauntlet limit 5: non-blocking findings do not earn a round. IDs `B8-P<piece>-<n>`.

| ID | Piece | Finding | Proposed handling |
|---|---|---|---|
| B8-L-1 | Lead | Day 4's suspense clearance puts `bank_ref` (BT-1004) on both H-J5 lines; the YAML's H-J5 has empty dimensions. Statements unaffected | Asserted as amount/account/side identity on Day 8; Day 9 told (it posts H-J5 in the shared DB) |
| B8-L-2 | Lead | Group consolidation (translation, intercompany elimination) not built (product owner's Q3 default) | Named gap against PART 3.2 in KNOWN_LIMITATIONS; per-entity outputs kept consolidation-ready |
| B8-P1-1 | P1 | `report_runs.parameters` accepts any valid JSON, so the DB cannot stop figures being put there (D4 holds by shape: no amount columns) | P3/P5 write parameters only; P4's DQ check inspects the payload keys |
| B8-P1-2 | P1 | Only approver ≠ preparer (budgets, forecasts) and issuer ≠ preparer (packs) are DB-enforced; the submitter/rejecter/returner may be the preparer | As the plan; engine/API may add more |
| B8-P3-1 | P3 | `pack.return_pack` has no preparer check: a preparer who submitted a pack may return it (budget/forecast reject do block the preparer) | Returning is not an approval; consider ≠ preparer for symmetry |
| B8-P3-2 | P3 | Pack ZIP `02-profit-and-loss.csv` has no budget/variance columns although the pack screen's P&L section shows them; the figures are in `07-budget-variance.csv` | Add the columns to the pack P&L CSV |
| B8-P3-3 | P3 | A forecast needs an approved base budget (409 `budget_not_approved`); budget CSV import replaces all draft lines | State in KNOWN_LIMITATIONS; allow a budget-less forecast later |
| B8-P4-1 | P4 | `check_statement_mapping_coverage` accepts any non-blank `cash_flow_role`; a typo passes DQ (the CF engine still shows it as Unclassified movement and fails integrity) | Require roles to be CF-INDIRECT line codes / engine role constants |
| B8-P4-2 | P4 | DQ duplicate-mapping branch is unreachable on a real DB (UNIQUE(definition_id, account_id) blocks it first) | Accept |
| B8-P2-1 | P2 | BS integrity `cash_reconciled` compares cash_at_bank with a sum over the same role-cash accounts; only the missing-bank-account branch can fail | Compare with the bank accounts' GL balances independently |
| B8-P2-2 | P2 | A bank GL account moved out of the `cash` role fails BS `cash_reconciled` but the CF integrity stays ok (no bank-coverage check in the CF) | Add the bank-coverage check to the CF integrity (DQ check 2 covers it today) |
| B8-P2-3 | P2 | `unmapped_nonzero` ignores an unmapped account whose entries net to zero (docstring says balance or movement) | Include movement-only accounts |
| B8-P2-4 | P2 | TB integrity compares only the closing columns with Day 2's TB | Also compare opening with Day 2 at date_from − 1 |
| B8-P2-5 | P2 | `test_reporting_engine.py:511` uses the literal project code BTH in a synthetic unit test | Use a non-bar code |
| B8-P5-1 | P5 (P3 engine) | A pack may reference a draft (unapproved) budget or forecast and still be issued (`pack.py:116-131`) | Require approved references, or label the pack section "draft budget" |
| B8-P5-2 | P5 | A budget/forecast id of another company on pack create returns 422 "must be of this company" (unknown id → 404): small existence oracle | Return 404 for both |
| B8-P5-3 | P5 | `expense_reimbursement` source link is null although `/expenses/reimbursements/:id` exists in the frontend | Fill the link (P6 told) |
| B8-P5-4 | P5 | Export error codes differ from the screen routes (`invalid_date` vs `validation_error`); forecast export without version_id → 404 + SQLAlchemy warning | Align codes; 422 for a missing version_id |
| B8-P5-5 | P5 | Pack comments accept an unknown `line_code`; whitespace-only body accepted (removes the comment) | Validate line codes |
| B8-P5-6 | P5 | `allowed_actions` lists `submit` on a draft budget with no lines; the server answers 422 `no_lines` | Omit submit when there are no lines |
| B8-P5-7 | P5 | Contract notes: pack `sections.profit_and_loss.data` lacks `labels`/`show_zero`/`as_at`/`allowed_actions` of the screen route; export `invalid_date` undocumented | Correct the notes |
| B8-P5-8 | P5 | A forecast with actuals_through = the year's last month is accepted (no editable months); a pack can be created for a future month | Refuse or warn |
| B8-P5-9 | P5 | Drill with `include_entries` has no size limit | Paginate entries |
| B8-P6-1 | P6 | Drill panel shows UI-computed check totals ("adds up to X") beside API figures | Label as a check, or take the sum from the API |
| B8-P6-2 | P6 | `useUrlDate` reads the URL only at mount; back button / entity switch does not resync the date inputs | Sync on location change |
| B8-P5-10 | P5 | Pack sections' statement payloads carry `comparative_ranges` as `[from, to]` arrays; the screen routes normalise to `{date_from, date_to}` (UI tolerates both since P6 r3) | Normalise in the pack composition / service |
| B8-P2-6 | P2 | P&L with a budget hides a line whose budget ≠ 0 and actual = 0 (e.g. 6200), so visible budget cells do not add to budget subtotals | Count a non-zero budget as "shown" |
| B8-P6b-1 | P6b | Budget/forecast grids: unsaved cell edits are silently dropped when "Submit for approval" is pressed (`BudgetsPages.tsx:342`, `ForecastsPages.tsx:289`) | Disable Submit while edits are pending, or save first |
| B8-P6b-2 | P6b | Scenario drivers form offered when the base version has no forecast months (empty month select → 422) | Hide the form with a reason |
| B8-P6b-3 | P6b | An assumption saved from an actual month shows the first forecast month in the select | Show the saved month |
| B8-P6b-4 | P6b | `fiscalYearLabel` always prints FY2026/27 (right for every demo company, wrong for a January year start) | Derive from the company's year start |
| B8-P6b-5 | P6b | `fpaFixtures.ts:23` header says the fixtures were checked against live API captures; the builder did not do that (the round-1 critic did, and the shapes match) | Correct the comment |
| B8-P6b-6 | P6b | Variance lines table shows `profit_for_period` and a separate "Profit" row with the same figure | Drop one |
| B8-P6b-7 | P6b | A preparer without approve permission sees the SoD note, though the real reason is the missing permission | Word by reason |
| B8-P6-3 | P6 | Pack forecast-outturn section and compact project rows have no drill button (drill API covers pl/bs/cf; projects link to the project page) | KNOWN_LIMITATIONS; add a forecast/project drill target later |
| B8-P6-4 | P6 | Issued/current ledger fingerprints shown as the raw `count:max_id:sum` string (explained beside it) | Format as three labelled values |
| B8-P8-1 | P8 | API_SPECIFICATION §6 says "Day 7 adds 47 rows" but the 47 Day 7 rows are not in that table (Day 7 gap) | Add them in a docs pass |
| B8-P5-11 | P5 | openapi.json description of GET /reports/profit-and-loss says `range_not_period_aligned` for a budget-year mismatch; the code returns `range_crosses_financial_year` (API_SPECIFICATION states the code's behaviour) | Fix the route description |
| B8-L-3 | Lead | Day 7 `Expenses.test.tsx` "shows a loading state, then an error with Retry" failed once in the W4 full Vitest under load (loading text gone within 40 ms); passed 3/3 alone on the same snapshot | Make the test wait on a held request instead of racing the loading text |
| B8-P3-4 | P3 | Single-report CSV exports carry no "Management information — unaudited" / "Synthetic demonstration budget" label row (the screens, JSON and the pack ZIP README do) | Add a label row to each CSV |
| B8-P8-2 | P8 | API §25: 409 `report_definition_missing` is reachable on P&L, BS, CF, drill, pack detail and P&L export, but listed only under /reports/kpis | List it on each route and in §25.1 |
| B8-P8-3 | P8 | API §25 pack ZIP: "one CSV per section that has data" — empty sections are written header-only; only absent budget/forecast sections are skipped | Reword |
| B8-P8-4 | P8 | API §25 pack ZIP README carries commentary only when comments exist | Say "when present" |
| B8-P8-5 | P8 | Enterprise comparison O10, O1, P15, O3 framing words slightly loose around verbatim quotes (none wider than the source) | Tighten in a docs pass |
| B8-P6-5 | P6 (found by P7) | A pack in review viewed by its preparer shows neither the "You prepared this pack" note nor an Issue button (server returns 403 `segregation_of_duties` correctly; the reason is not stated on screen) | Show the SoD note to the preparer in review |
| B8-P5-12 | P5 (found by P7) | An auditor sending an invalid body to PUT budget lines gets 422 before 403 (validation runs before the permission check) | Check permission before body validation |
| B8-P7-1 | P7 | D1 "post nothing else" guard counts MCUK journals only; no explicit MIEG journal count, future-period or BTH-specific check (MCUK 1010 covered via the derived TB) | Add a cross-company journal count before/after D1 |
| B8-P7-2 | P7 | Phone touch-target test measures height on the P&L page and named controls only; auditor write probes cover create/submit/issue/return and one PUT (not import, approve, reject, comments, assumptions, copy) | Extend both |
| B8-P7-3 | P7 | Spec 25/27 type some plan-structure values (25 journals, 29 TB rows, months 2026-11/2026-12, fiscal_year 2027); spec 26 suite-order hint omits the lock wrapper | Derive from the YAML/plan; fix the comment |
| B8-P7-4 | P7 | Spec 25:146 "approved budget cannot be resubmitted" is refused by role (FD lacks budgets.manage), not by status; budget/forecast approver ≠ preparer is not reachable in the browser with the demo roles (engine, API and DB cover it; pack SoD is browser-level) | Add a status-only probe by the preparer; or a demo user holding prepare + approve |
| B8-P6-6 | P6 | Inline prose links "All packs" and "Switch to … to open this pack" (ManagementAccountsPages.tsx:384/:390) are under 44 px tall at 390 px (inline-link exception; "All packs" is on every pack page) | Give them the phone min-height too |
| B8-P6-7 | P6/P6b | Phone min-height classes also applied to non-interactive `.code` spans (extra row height only) | Remove from non-controls |
| B8-P6-8 | P6/P6b | Vitest label-in-name guard checks aria-label/labelledby controls only, has no scanned-count assertion and does not scan the phone DOM or dialogs; drill panel and statement buttons can share a name in different regions; variance sr-only text omits period/YTD | Widen the guard; add the basis to the name |
| B8-P7-5 | P7 | `support/cli-filters.ts` does not strip `file:line` from positional filters and treats `--update-source-method` / `--test-list` values as file filters, so the H pair is dropped for those command lines (spec 27 then fails at its health check, not silently) | Strip `:\d+(:\d+)?$`; add the value options |
| B8-P7-6 | P7 | Spec 25:556 "report row = Day 6" uses `toEqual` per key, which passes when both sides are undefined; spec 26:203 empty-projects check (`summary.or(empty)`) proves nothing; tab and F1 CSV loops have no length guard (BTH's figures and every project's row are asserted elsewhere: exact on screen and in Pytest) | Assert each key defined; seed or pick a company with no projects; guard the loops |
| B8-P7-7 | P7 | Spec 25:148/156 assertion messages say immutability/SoD where the 403 is a role refusal | Reword, or add a status-only probe (B8-P7-4) |
| B8-P7-8 | P7 | BS prior-month-end and CF YTD columns are not compared with the YAML (opening TB / October) in the browser; statement API lines are compared with the ledger and the YAML, not directly with the screen; `guardH7` has no total-journal-count snapshot | Add the comparisons and a count snapshot to guardH7 |
| B8-P7-9 | P7 | Specs 25 (lines 624, 628, 707) have strict-index type errors under `noUncheckedIndexedAccess`; no tsc project covers tests/e2e (Day 1-7 precedent) | Add a tsconfig for tests/e2e |
| B8-P6-9 | P6/P6b | `srOnlyContainmentProblems` (src/test/axeLabelInName.ts) has no count of the cells it checked, so it could pass vacuously if test data stopped rendering an sr-only cell; it checks `.sr-only` only, not other absolutely positioned elements in cells | Assert a minimum scanned count per screen; check any computed `position:absolute` in a cell |
| B8-P6-10 | P6/P6b | The Reporting a11y loop renders the draft pack only (not issued / in review); the variance test does not open the drill panel or the YTD column in the guard | Extend the Vitest a11y loop to those states (the Playwright spec 26 covers them at four viewports) |
