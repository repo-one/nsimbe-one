# Day 6 backlog (non-blocking findings)

Logged under gauntlet limit 5: non-blocking findings do not earn a round. IDs `B6-P<piece>-<n>`.

| ID | Piece | Finding | Proposed handling |
|---|---|---|---|
| B6-P1-1 | P1 | `0006` WIP period/company and retention project/customer integrity triggers fire on INSERT only; a pending row could be retargeted by a direct UPDATE (engines never do this) | Add UPDATE variants in a later migration |
| B6-P1-2 | P1 | Day 5 `trg_contract_milestones_link_*` does not check `invoice_kind`: a `retention_release` invoice could be linked to a milestone | Engine already links only standard invoices; add `invoice_kind = 'standard'` to the trigger later |
| B6-P1-3 | P1 | Take-on requires a closed period, not "before go-live": once Day 9 closes October an October take-on would pass | Day 9: tie take-on dates to the go-live date (`FIRST_OPEN_DATE`) |
| B6-P1-4 | P1 | Release-invoice header rule is INSERT-only; `retention_rate` on a draft release invoice can be changed (retention stays 0) | Make the rule fire on UPDATE too |
| B6-P4-1 | P4 | Non-bar project clients (BEF, MRE, ADA, DWD) come from the generated customer pool and do not fit the project type (e.g. Munich Rail Expansion → a real-estate customer) | Pick fitting demo customers when demo volumes are seeded |
| B6-P4-2 | P4 | `check_project_master_data` compares projects with `project_master.py`; would false-fail if a later day lets users edit project master data | Change to an integrity-only check when project editing exists |
| B6-P6-1 | P6 | Project Finance as-at defaults to the browser date, not the server demo date (Day 5 convention); specs pass `?as_at=` | Add a demo-date source to the frontend (all destinations) |
| B6-P5-1 | P3/P5 | A making-good-defects release can be dated any day after practical completion (no minimum defects-period rule) | Warn (or require an override reason) when the MGD date is before PC + defects period |
| B6-P2-1 | P2 | `test_project_margin_math.py:88` hard-codes the bar EAC `1075000000` (plan: tests read the YAML) | Read `revised_estimated_total_cost_eac_minor` from scenario-F.yaml |
| B6-P2-2 | P2 | `billing.py:47` contract value counts only `active` contracts; a `completed` contract would drop to 0 (nothing sets completed on Day 6) | Include completed contracts in contract value |
| B6-P2-3 | P2 | Null-reason text says "EAC is zero" when EAC is negative | Say "EAC is zero or negative" |
| B6-P2-4 | P2 | Variation margin impact = revenue change only until the forecast is updated (decision (a), stated in the engine and KNOWN_LIMITATIONS) | Optionally show the variation cost estimate as a pending forecast change |
| B6-P2-5 | P2 | `project_world.py` chooses the Day 5/Day 6 contract path by `inspect.getsource`, no assertion | Drop the Day 5 branch now P3 has landed; assert `applications` |
| B6-P8-1 | P8 | `API_SPECIFICATION.md` §21 (~line 5790) still says a variation's `effect` after prepare/approve/reject is judged at the demo date; since P5 round 2 it is judged at the request's optional `as_at` (default the demo date). Route rows and openapi.json are correct | Fix the sentence at the next docs pass |
| B6-P8-2 | P8 | Video 6 script and register say `docs/test-evidence/day-06/` does not exist; it now does (run-info, screenshots) | Update when footage rows are filled |
| B6-P6-2 | P6 | Release form previews "releases all that is held" for a making-good-defects certificate before the practical-completion release is posted (server refuses with 409 `making_good_before_practical_completion`, shown as a general error) | Disable MGD until PC is posted; map the code to the field |
| B6-P6-3 | P6 | Portfolio project links drop the chosen `as_at` on drill-down | Carry `as_at` in the link |
| B6-P6-4 | P6 | API `ProjectFinance.statements` is not declared in `types/projects.ts`; the UI shows fixed honesty strings instead of the server's | Render the server statements |
| B6-P3-1 | P3 | Company retention schedule lists contracts that share a customer+project as `ambiguous` with held 0, excluded from totals: company held/disclosure understate 1110 in that case (flagged on screen) | Allocate by invoice→contract link once invoices carry a contract id |
| B6-P3-2 | P3 | Release period checked at approval only (prepare accepts a certificate date in a closed/future period) | Warn at prepare |
| B6-P3-3 | P3 | The original invoice's per-invoice view still shows its full retention after a release (ageing/statements correct) | Show released amount per invoice |
| B6-P5-2 | P5 | `test_api_d6_bar.py` hard-codes the disclosure dates (2026-10-31, cutoff 2027-10-31, 2027-11-20) | Derive from scenario-C.yaml and the fixture |
| B6-P5-3 | P5 | Retention reads are also allowed with `contracts.read` (treasury analyst reads `/retention`) — plan silent | Confirm the intended audience on Day 9 (access review) |
| B6-P5-4 | P5/P6 | `types/projects.ts` types two current-budget figures as optional numbers; the schema allows null | Type as `number | null` |
| B6-P5-5 | P5 | Module-scoped login in `test_api_projects.py` expires when the machine stalls for hours | Log in per test or refresh the session |
| B6-P3-4 | P3 | Retention actions and the company schedule require an `active` contract; a contract marked `completed` cannot release making-good retention | Allow releases on completed contracts |
| B6-P3-5 | P3 | A pending release's invoice number is checked only against other releases; a standard draft taking the number is caught at approval (`number_in_use`) | Reserve the number at prepare |
- B6-P6-5 (P6 r3): `projectsUi.tsx` carries a local copy of the shared `RowList` (`features/bank/bankUi.tsx`) with a 390 px-safe card grid; the shared component still uses `max-content` and nowrap chips. Fold the fix into the shared component in a later stage and delete the copy.
- B6-P7-1 (P7 r1): non-bar literals in e2e specs (payer reference `THAMESIDE RELEASE …` in spec 22, `currency_code: 'GBP'` in support/d6.ts). Not bar figures; read from fixtures if they ever change.
- B6-P7-2 (P7 r1): the two Vite servers (5174/5175) share `frontend/node_modules/.vite`; a cold dependency cache could race. Unverified; give the second pair its own `cacheDir` if it ever bites.
- B6-P2-6: `calculate_project_billing` selects account type `income`; plan AC10 and UI labels say "4000". Same today (4000 is the only income account); align the wording or the filter if a second income account is added.
- B6-P2-7: add tests for a reversed revenue journal netting to zero in `revenue_lines` and for line-level company isolation (the code handles both).
- B6-P6-6: Billing tab revenue-lines total is summed in the browser from the lines rather than shown from `ledger_revenue_minor`; show both or assert equality on screen.
- B6-P6-7: Vitest case for a user without `gl.journals.read` (journal number as plain text in the revenue-lines section).
- B6-P7-3: spec 21 should also measure TIU's *populated* Billing tab (overflow + axe at 1440/768/390) after spec 20 has run.
- B6-P7-4: spec 20's "earned revenue" step recomputes the YAML formula without reading an app figure; read the app's figure there (already asserted on the Summary).
