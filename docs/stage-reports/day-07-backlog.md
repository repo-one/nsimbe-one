# Day 7 backlog (non-blocking findings)

Logged under gauntlet limit 5: non-blocking findings do not earn a round. IDs `B7-P<piece>-<n>`.

| ID | Piece | Finding | Proposed handling |
|---|---|---|---|
| B7-L-1 | Lead | PART 4.1 transaction volumes (1,500 expense claims, 3,000 timesheets) are not seeded into the shared ledger on Day 7 (product owner, 2026-11-22): seeding them would move scenario H's October balances | Day 10 loads them as a separate demo dataset |
| B7-P1-1 | P1 | `payroll_runs` company/period consistency triggers fire on INSERT only; an UPDATE of bank account or gl_date on a draft run is not caught by the DB | Engine re-checks at approval (P2 told); add UPDATE variants in a later migration |
| B7-P1-2 | P1 | A rejected payroll run with input/payslip rows cannot be deleted (child delete triggers allow draft/calculated only) | Return to draft first; align the triggers later |
| B7-P1-3 | P1 | Allocation shares trigger caps Σ at 100.00 but does not require exactly 100.00 | Engine and DQ enforce Σ = 100.00 (P2/P4) |
| B7-P2-1 | P2 | `create_payroll_run`/`approve_run` check only gl_date's period; a pay_date in a closed period lets G-J1 post and then `pay_run` fails, leaving the run in `approved` | Check pay_date's period at create and before approval |
| B7-P2-2 | P2 | Only post-tax deductions are re-read at journal preparation; a salary/allowance change after calculation is not flagged (ledger still equals the stored payslips) | Re-check all inputs or snapshot them; warn on stale payslips |
| B7-P2-3 | P2 | After reject → draft the old components/totals remain visible until recalculation (cannot be posted: submit needs `calculated`) | Clear the calculation on reject or on input change in draft |
| B7-P2-4 | P2 | test_d7_bar_g checks hours divisor/OT multiplier as substrings of YAML prose; L5 dimension comparison accepts `{}` or bank_ref (bank_ref asserted separately) | Tighten the assertions |
| B7-P2-5 | P2 | Pay elements and allocation shares are not pro-rated for starters/leavers/mid-month changes | State in KNOWN_LIMITATIONS (lead) |
| B7-P3-1 | P3 | `finance_approve` default gl_date (latest line date) can post a claim into MCUK October; nothing in the engine enforces D4 | D4 kept by the demo data, API journeys and e2e (November/MRD); consider a demo guard |
| B7-P3-2 | P3 | Expense claim journal `prepared_by` is the manager approver (who did not prepare it); preparer ≠ approver holds | State in the data dictionary; or record the claimant as preparer when SoD allows |
| B7-P3-3 | P3 | Reimbursement batch payment date may precede the claims' GL dates (2240 negative as at that date) | Refuse payment_date < latest claim GL date |
| B7-P1-4 | P1 | test_d7_schema `add_accounts` skips an existing account without asserting its type/side/control_type; two value helpers rely on the seed's 6200 | Assert 2240 liability/Cr/control NULL in the helper; call add_accounts in the helpers |
| B7-P4-1 | P4 | `validation_day7` employee master check fails if the count ≠ 250 or the demo pay group ≠ G's three (would false-fail once HR adds employees) | Integrity-only check when employee editing is used beyond the demo |
| B7-P4-2 | P4 | Rule-set DQ check compares with `RULE_SET` in code, not the YAML (YAML equality asserted by test_seed_day7) | Accept; or compare with the YAML in the check |
| B7-P4-3 | P4 | "Not processed in the demo" pay-group label has no DB field (dictionary in `employees.PAY_GROUPS`) | P5/P6 must expose and show it (AC14) — checked by their critics |
| B7-P5-1 | P5 | `POST /expense-claims` accepts October-dated lines; finance approval would post into MCUK October where it is open (D4 is kept by the demos/e2e using November) | Refuse claim lines dated before a configurable demo cut-over, or warn |
| B7-P5-2 | P5 | `update_employee` has no line-manager cycle check (A manages B manages A) | Refuse cycles |
| B7-P5-3 | P5 | Manager-stage approval of one's own claim by a non-manager returns 403 `forbidden`, not `segregation_of_duties` (engine returns SoD for the real conflicts) | Document, or map to SoD |
| B7-P6b-1 | P6b | Cost flow loads only after "Show cost flow" (or `#cost-flow`) on decided timesheets | Accept; e2e opens it explicitly |
| B7-P6b-2 | P6b | Cost-flow payment link opens `/ap/payment-batches?search=PAY-…` (filtered list), not the payment itself | Link the payment detail when one exists |
| B7-P6-1 | P6 | New-run form takes the bank account as a typed code (no picker) | Picker when the user can read bank accounts |
| B7-P6-2 | P6 | Run detail ledger balances (2210/2220/2230) read £0.00 for a calculated, unposted run | Add a "nothing posted yet" cue |
| B7-P6b-3 | P6b | Claim form: `unknown_project`/`unknown_cost_centre` shown only in the error summary, not against the field; typed code not uppercased (`mrd` rejected) | Map the codes to fields; uppercase on input |
| B7-P6b-4 | P6b | Expenses Balances tab shown to PM/EMPLOYEE, who get the permission-denied panel | Hide the tab without `expenses.read` |
| B7-P6b-5 | P6b | Expenses.test mocks `project_not_found` where the server returns `unknown_project` | Align the mock |
| B7-P6-3 | P6/P5 | Employees list shows the scope warning by fetching rule sets (needs payroll.read; all pay-visible roles have it) | Return scope_warning on the list response |
| B7-P5-4 | P5 | test_api_workforce.py:158-161 HR `/employees/me` assertion accepts 200 or 404 | Pin to HR's own linked employee |
| B7-P5-5 | P5 | MIEG/MPME employee pay is shown with scope_warning null (no rule set; payroll is MCUK-only) | KNOWN_LIMITATIONS (lead); label non-MCUK pay as master data only |
| B7-P5-6 | P5 | `scope_warning()` uses the latest rule set by effective_from, not the one in force at the demo date | Select by date when a second rule set exists |
| B7-P6-4 | P6 (found by P7) | Payroll run detail for a user without payroll rights shows the restricted state with no first-level heading (guard sits inside the page that renders the heading); other restricted screens show theirs | Render the heading outside the guard |
| B7-P7-1 | P7 | Spec 24 `expense-balances` screen uses a broad heading regex and any h1 as its ready locator | Pin the heading text |
| B7-P7-2 | P7 | Touch-target checks cover the claim form and approve button only; keyboard checks do not cover payroll run actions (calculate, submit, approve, adopt) | Extend both to the payroll run screen |
| B7-P7-3 | P7 | Browser-level `segregation_of_duties` asserted only on the requisition; payroll/claim/batch self-approval by a holder of the approve right is covered by Pytest/API tests only | Add a demo user holding prepare + approve, or keep it API-level |
| B7-P7-4 | P7 | Loading state covered on the payroll runs list only; auditor write refusals over the API covered for payroll only (claims, requisitions checked by hidden buttons) | Extend both |
| B7-P7-5 | P7 | The cost-flow view's embedded "Lines of B-J1/B-J2" tables are not compared with the bar on screen (the GL journal pages and the API are) | Assert the embedded tables too |
| B7-P7-6 | P7 | Payslip header (period, pay date, cost centre, title) and the timesheet's hours/value block are asserted on other screens only | Read them on those screens too |
| B7-P7-7 | P7 | e2e does not assert the employees list salaries, My pay, or the "not processed in the demo" pay-group label (covered by P6 Vitest) | Add a My pay walk as callum and the pay-group label check |
| B7-P7-8 | P7 | Account codes 2210/2220/2230/1190 typed in test code (could come from the YAML journal lines); `req-total` on an empty form checks `0.00` as a substring | Derive from the YAML; exact text |
