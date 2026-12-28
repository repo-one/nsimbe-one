# Video 7: Workforce finance

Series: Building a Finance Department in 10 Days. Source brief: `MASTER_BUILD_PROMPT.md` PART 10.10 and PART 9 Day 7, and the frozen bar scenarios G (payroll adjustment) and B (contractor dispute, approved hours to ledger) (`docs/financial-rules/bar/scenario-G.yaml`, `scenario-B.yaml` and their `.md` files, v2) with `CONVENTIONS.md` sections 3, 7, 8 and 9.
Target length: 150 seconds (inside the 90 to 150 second target). Language: British English. Everything on screen is real and synthetic: the companies, employees, contractors, projects and users are fictional demonstration data.

**Status: script only. Nothing has been recorded.** No footage, screenshot or terminal capture exists for this video. Day 7 end-to-end evidence (`docs/test-evidence/day-07/`, Playwright specs 23 and 24) did not exist when this script was written, so none is cited and every shot below is "Not recorded". Screen routes and section labels were read from the working tree of `frontend/src/app/App.tsx`, `features/payroll/payrollCommon.ts`, `features/expenses/expensesRoutes.tsx`, `features/procurement/requisitionRoutes.tsx` and `features/contractors/CostFlowView.tsx` while the frontend pieces were still being built: they exist in code but are not yet gated, and button, field and column wording must be read off the live screen when recording. Screen descriptions follow the plan's frontend contract (`docs/architecture/day-07-plan.md`), not invention.

Truthfulness rules for this video (PART 8 and 10.3):

- Terminal shots: type the exact command and show its real output. Never paste, retype or edit output.
- **Payroll rules are illustrative, not HMRC.** Show the scope warning on every payroll screen, verbatim: "Statutory payroll is outside the validated scope of this demonstration. The tax, NIC and pension rules are illustrative flat rules, not HMRC tax tables." Say "illustrative flat rules, not HMRC" whenever a payroll figure is spoken.
- **The cost allocation is a memo.** Say "memo allocation, not posted to the ledger" whenever allocation by cost centre or project is shown. The payroll journal has no project. Allocation changes no project figure.
- **Three employees are processed, not 250.** The data holds 250 employees; only the three scenario-G employees are on the October payroll. Say "247 are master data, not processed in the demo".
- **The net pay journal is adopted, not re-posted.** In the shared demonstration database Day 4's manual journal L5 is the net pay; the engine refuses to post a second one and the approver adopts L5. Say so.
- **Disputed hours are not in the books.** They are a contingent liability, disclosed and not provided.
- Every spoken or on-screen bar figure equals the bar exactly: read it off the live screen and check it against section 9, never round it. The expense claim amounts, the requisition lines and the allocation shares (EMP-UK-0012 100.00 % Operations and project LCT, EMP-UK-0047 100.00 % Commercial, EMP-UK-0103 100.00 % Finance) are **demonstration inputs, not bar figures**: label them "demo input" if shown, and do not narrate them. Mileage rates and policy limits are illustrative.
- **Employee create, edit and salary change are API-only on Day 7**: the employee pages are read-only (the plan's AC1 "created and edited by HR/Payroll" is met through the API, `POST /employees`, `PUT /employees/{id}`, `POST /employees/{id}/salary`). Do not show a screen that creates or edits an employee. Self-service own pay and payslips are the `/payroll/my-pay` screen, which reads `GET /employees/me`.
- Do not show or imply what is not built (section 12). Never show the demo password.
- Non-bar demonstrations (expense claim, requisition) are in MCUK November 2026, project MRD, paid from `BA-UK-GBP-02` (GL 1011). Nothing is posted to MCUK October other than the payroll journal G-J1.

## 1. Title

Video 7: Workforce finance. When people work, where does the money go?
On-screen title card: "Building a Finance Department in 10 Days. Day 7: Workforce Finance". The app's "Synthetic demonstration data" band is visible on every application shot.

## 2. Opening hook (0 to 10 s)

> "Day seven. Three employees, one payroll run, fourteen thousand, one hundred and sixty-one pounds and sixty-three pence of employer cost. How does that reach the ledger?"

Visual: title card for 2 s, then the run's employer cost figure (cut from shot 13).

## 3. Full narration (about 150 s)

**Opening hook (0 to 10 s)**

"Day seven. Three employees, one payroll run, fourteen thousand, one hundred and sixty-one pounds and sixty-three pence of employer cost. How does that reach the ledger?"

**Business context (10 to 25 s)**

"People reach a company's books four ways: payroll, contractor timesheets, expense claims and purchase requisitions. In each, the person who prepares, claims or requests can never be the person who approves."

**Engineering explanation (25 to 60 s)**

"The payroll engine is a pure function of the employee and a stored rule set. Every component is rounded once, half up, and a rounded figure feeds the next: pension first, then tax. Whole pence, no floating point. The rules are illustrative flat rules, not HMRC. For the October run: gross pay eleven thousand, six hundred and sixty-five pounds and ninety-six pence; net pay eight thousand, six hundred and sixty-two pounds and eighty-seven pence. Approval posts one journal, aggregated by account, with no project. Allocating that cost to cost centres and projects is a memo: not posted."

**Working application (60 to 95 s)**

"HR prepares the run for three employees. A different person approves it, and that posts the payroll journal. PAYE and national insurance payable: three thousand, eight hundred and thirty-two pounds and eighteen pence. Pension payable: one thousand, five hundred and sixteen pounds and fifty-eight pence. Net pay was already posted as a manual journal on Day four, so the engine refuses to post it twice and adopts it instead. Net wages payable after payment: nought. A contractor submitted one hundred and sixty hours. One hundred and forty were approved and twenty disputed. Approved hours, eight thousand, seven hundred and fifty pounds, flow from timesheet to self-bill, journal, project cost and payment. The disputed one thousand, two hundred and fifty pounds is disclosed, not provided. An expense claim is approved by a manager, then finance, which posts it, and reimbursed by a batch a third person approves."

**Unlimited-budget alternative (95 to 120 s)**

"With an unlimited budget: Workday or SAP. [Sourced statements only, from `docs/enterprise/day-07-workforce-finance-comparison.md`: in Workday, completing a payroll sends payroll results to payroll accounting (W1), and costing allocation percentages must total one hundred per cent (W10). In SAP Employee Central workflows, a Four-Eye Principle option excludes the initiator from approving a step (S6). Say nothing about SuccessFactors expenses or requisitions: unsourced; the documents read describe SAP Concur and S/4HANA.]"

**Conclusion (120 to 150 s)**

"Today: employees, payroll, the payroll journal, contractor time to ledger, expenses, requisitions and a memo allocation, each traceable to a journal. Not built: statutory payroll, HMRC filing, payment of the liabilities, holiday pay, payroll reversal, multi-currency expenses, receipt images and employee timesheets. Two hundred and fifty employees in the data; three processed. [At time of writing N backend tests pass: re-read from a fresh run, see `VIDEO_EVIDENCE_REGISTER.md`.]"

Word-count note: the working-application paragraph is the densest (about 150 words for 35 seconds). Rehearse it with a timer. If the video runs over 150 s cut in this order: (1) the rounding sentence of the engineering section; (2) the expense sentence of the working section (shot 17 still shows it); (3) the alternative section. Keep "illustrative, not HMRC", "memo: not posted", "adopts it instead" and "disclosed, not provided": they carry the message.

## 4. Shot list

All paths are relative to the repository root. App URLs assume `scripts\dev.ps1` is running (web `http://127.0.0.1:5173`, API `http://127.0.0.1:8000`). **Every shot: Not recorded.**

| # | Time | Section | Shot | Grounding (code) | Evidence needed | Status |
|---|---|---|---|---|---|---|
| 1 | 0 to 2 s | Hook | Title card | Section 1 | None | Not recorded |
| 2 | 2 to 10 s | Hook | Employer cost, cut from shot 13 | Shot 13 | Footage of 13 | Not recorded |
| 3 | 10 to 25 s | Context | Explainer card: four routes from people to the ledger, each with its approver; label "illustration" | `docs/architecture/day-07-plan.md` AC4, AC8, AC9, AC7 | Slide made for the video | Not recorded |
| 4 | 25 to 31 s | Engineering | Code: component calculation, `HALF_UP` once, chained at the rounded value, thresholds floor at zero | `backend/app/engines/payroll/calculator.py` | Screen recording, lines highlighted | Not recorded |
| 5 | 31 to 38 s | Engineering | Rule set page with the scope warning | Route `/payroll/rules`; `GET /api/v1/payroll-rule-sets`; `RulesLiabilitiesPages.tsx` | Screen recording | Not recorded |
| 6 | 38 to 46 s | Engineering | Code: the payroll journal, aggregated by account with no dimensions | `backend/app/engines/payroll/journal.py` (`prepare_payroll_journal`) | Screen recording | Not recorded |
| 7 | 46 to 54 s | Engineering | Database: approver differs from preparer; a run is frozen once approved; salary history insert-only | `backend/migrations/versions/0007_day7_workforce_finance.py` (CHECK `ck_payroll_runs_approver_not_preparer`, `trg_payroll_runs_approved_frozen`, `trg_employee_salaries_no_update`) | Screen recording of migration lines | Not recorded |
| 8 | 54 to 60 s | Engineering | Allocation page labelled "not posted" | Route `/payroll/runs/:id/allocation`; `GET /payroll-runs/{id}/allocation`; `AllocationPage.tsx` | Screen recording | Not recorded |
| 9 | 60 to 62 s | Working app | Terminal: fresh database; caption "250 employees, no payroll run" | `.\scripts\reset-db.ps1` real output (head `0007_day7_workforce_finance`) | Real terminal output | Not recorded |
| 10 | 62 to 66 s | Working app | Workforce page: employees and contractors side by side; the other pay groups labelled "not processed in the demo" | Route `/payroll/workforce`; `GET /workforce`; `WorkforcePage.tsx` | Screen recording | Not recorded |
| 11 | 66 to 70 s | Working app | `lauren.nicholls` creates the run `PAYROLL-UK-2026-10`, enters overtime, calculates, submits | Route `/payroll/runs/new`, `/payroll/runs/:id`; `POST /payroll-runs` | Screen recording | Not recorded |
| 12 | 70 to 75 s | Working app | Payslip table: every component per employee (test ids `pr-<EMP>-<yaml key>`); scope warning visible | `RunDetailPage.tsx` | Screen recording; figures against section 9 | Not recorded |
| 13 | 75 to 80 s | Working app | Run totals (`pr-total-<yaml key>`) and journal preview; `richard.ashworth` approves; the posted journal links | `RunDetailPage.tsx`; `POST /payroll-runs/{id}/approve` | Screen recording | Not recorded |
| 14 | 80 to 84 s | Working app | Net pay step: Day 4's L5 side by side with the run's net pay; "Adopt" (not "Post net pay") | `GET /payroll-runs/{id}/net-pay-candidates`; `POST .../adopt-net-pay` | Screen recording | Not recorded |
| 15 | 84 to 88 s | Working app | Liabilities and loans: 2210, 2220, 2230 and 1190 against the ledger, difference 0 | Route `/payroll/liabilities`; `GET /payroll-liabilities` | Screen recording | Not recorded |
| 16 | 88 to 93 s | Working app | AP, Timesheets, the contractor timesheet, Cost flow: hours, links to self-bill, journal, project cost, payment; the contingent-liability note (test ids `wf-b-<yaml key>`) | Route `/ap/timesheets/:id`; `GET /timesheets/{id}/cost-flow`; `CostFlowView.tsx` | Screen recording; figures against section 9 | Not recorded |
| 17 | 93 to 95 s | Working app | Expense claim on a phone-width screen, manager then finance approval, reimbursement (demo input, MCUK November, project MRD) | Routes `/expenses/claims`, `/expenses/approvals`, `/expenses/reimbursements` | Screen recording | Not recorded |
| 18 | 95 to 120 s | Alternative | Slide: sourced statements only | `docs/enterprise/day-07-workforce-finance-comparison.md` | Slide, only if sourced | Not recorded |
| 19 | 120 to 150 s | Closing | Test summary and closing text | Evidence checklist, section 13 | Real terminal output or `docs/test-evidence/day-07/` | Not recorded |

## 5. Screen recording instructions

- 1920x1080, Microsoft Edge, zoom 100 percent. Terminal: PowerShell, large font, working directory the repository root.
- The demo date is the default (October and November 2026 open, September 2026 and earlier closed).
- The ledger is empty after reset. Fill it through the application before shot 11, in this order: the Day 3 and Day 4 bar journeys that scenario B and the stand-in L5 need (contractor timesheet `TS-UK-2026-0457`, self-bill `SB-UK-2026-0457`, payment `PAY-UK-3312`, and the manual net-pay journal L5 dated 2026-10-28); then the Day 7 walk. `backend/tests/bar_journeys.py` (Day 7 walk) does this through the API.
- Do not post anything else in MCUK October, BTH or MIEG before the shots: the figures must stay the bar's.
- Enter identifiers and dates exactly as in the YAML (`PAYROLL-UK-2026-10`, 2026-10-01 to 2026-10-31, pay date 2026-10-28, overtime 12.00 h for EMP-UK-0012 and 6.50 h for EMP-UK-0103). Read the numbers the application issues off the screen.
- Show the scope warning, the "not posted" and the "not processed in the demo" statements; do not crop them out.

## 6. Code footage

Show each file 4 to 6 seconds with the relevant lines highlighted.

| Shot | File | What to highlight |
|---|---|---|
| 4 | `backend/app/engines/payroll/calculator.py` | `round_half_up`, the chained income tax, `max(0, ...)` thresholds, `negative_net_pay` |
| 6 | `backend/app/engines/payroll/journal.py` | the account order, "NO dimensions", `prepare_payroll_journal` |
| 7 | `backend/migrations/versions/0007_day7_workforce_finance.py` | `_payroll_triggers`, the SoD CHECKs |
| optional | `backend/app/engines/payroll/runs.py` | `adopt_net_pay_journal`, `net_pay_journal_exists` |
| optional | `backend/app/engines/contractors/cost_flow.py` | `timesheet_cost_flow` (read-only) |

## 7. Database footage

- The Day 7 ERD from `docs/database/erd.md` (Diagrams 11 to 14), 4 seconds.
- `docs/database/data-dictionary.md`: the `payroll_runs` and `expense_reports` sections and "Day 7 triggers: workforce finance" (86 triggers).
- Optional terminal: `cd backend; .venv\Scripts\alembic current` (expected `0007_day7_workforce_finance (head)`), real output only.

## 8. Working demonstration (script for shots 9 to 17)

1. **Workforce.** Employees and contractors side by side; the three scenario-G employees on `UK-MONTHLY-DEMO`, the rest "not processed in the demo".
2. **Run.** `lauren.nicholls` creates, calculates and submits `PAYROLL-UK-2026-10`.
3. **Approval.** `richard.ashworth` approves (not the preparer); G-J1 is posted.
4. **Net pay.** L5 is offered next to the run's net pay and adopted; no second journal.
5. **Liabilities.** 2210, 2220, 2230 against the ledger.
6. **Cost flow.** `hannah.doyle` reads the timesheet cost flow: approved hours to journal, project and payment; disputed hours as a contingent liability.
7. **Expense (demo input).** `callum.reid` claims, `michael.brennan` approves as manager, `james.holloway` approves for finance, `sophie.hartley` prepares the batch and `richard.ashworth` approves it.

Figures on screen come from the live app and the bar, not from this file.

## 9. Technical explanation and figures

Every figure, with the bar field it comes from. **G** = `scenario-G.yaml`, **B** = `scenario-B.yaml`. The checker script (section 13) compares each value, each spoken phrase and every pound amount in this file with the YAML.

| Figure (synthetic) | Value | Spoken as | Bar source (YAML key) |
|---|---|---|---|
| Employer cost | £14,161.63 | "fourteen thousand, one hundred and sixty-one pounds and sixty-three pence" | G `expected.figures.total_employer_cost_minor` |
| Gross pay | £11,665.96 | "eleven thousand, six hundred and sixty-five pounds and ninety-six pence" | G `expected.figures.gross_pay_minor` |
| Net pay | £8,662.87 | "eight thousand, six hundred and sixty-two pounds and eighty-seven pence" | G `expected.figures.net_pay_minor` |
| PAYE and NIC payable at 31 Oct | £3,832.18 | "three thousand, eight hundred and thirty-two pounds and eighteen pence" | G `expected.figures.paye_and_nic_payable_at_31_oct_minor` |
| Pension payable at 31 Oct | £1,516.58 | "one thousand, five hundred and sixteen pounds and fifty-eight pence" | G `expected.figures.pension_payable_at_31_oct_minor` |
| Net wages payable after payment | £0.00 | "nought" | G `expected.figures.net_wages_payable_after_payment_minor` |
| Overtime, on screen | £640.96 | on screen | G `expected.figures.overtime_minor` |
| Allowances, on screen | £650.00 | on screen | G `expected.figures.allowances_minor` |
| Total employee deductions, on screen | £3,003.09 | on screen | G `expected.figures.total_employee_deductions_minor` |
| Employer NIC, on screen | £1,562.39 | on screen | G `expected.figures.employer_nic_minor` |
| Employer pension, on screen | £933.28 | on screen | G `expected.figures.employer_pension_minor` |
| EMP-UK-0103 employee pension (exact half), on screen | £125.88 | on screen | G `expected.per_employee.EMP-UK-0103.employee_pension_minor` |
| EMP-UK-0103 income tax (chained), on screen | £268.82 | on screen | G `expected.per_employee.EMP-UK-0103.income_tax_minor` |
| Hours submitted | 160.00 | "one hundred and sixty hours" | B `expected.figures.hours_submitted` |
| Hours approved | 140.00 | "one hundred and forty" | B `expected.figures.hours_approved` |
| Hours disputed | 20.00 | "twenty" | B `expected.figures.hours_disputed` |
| Approved hours payable | £8,750.00 | "eight thousand, seven hundred and fifty pounds" | B `expected.figures.approved_hours_payable_minor` |
| Disputed value (not posted) | £1,250.00 | "one thousand, two hundred and fifty pounds" | B `expected.figures.disputed_value_not_posted_minor` |
| Submitted value (not posted), on screen | £10,000.00 | on screen | B `expected.figures.submitted_value_not_posted_minor` |
| Project LCT subcontractor cost from this timesheet, on screen | £8,750.00 | on screen | B `expected.figures.project_lct_subcontractor_cost_minor` |
| Amount paid, on screen | £8,750.00 | on screen | B `expected.figures.amount_paid_minor` |
| Contractor balance after payment, on screen | £0.00 | on screen | B `expected.figures.contractor_balance_after_payment_minor` |

Memo allocation shown on screen (demo input shares of 100.00 %, derived from G employer cost, **not posted**, not narrated): Operations and project LCT £6,393.11 (EMP-UK-0012), Commercial £4,734.50 (EMP-UK-0047), Finance £3,034.02 (EMP-UK-0103); total £14,161.63.

- **How workforce operations feed finance.** Payroll posts one journal (Dr salaries, overtime, allowances, employer NIC and pension; Cr PAYE and NIC, pension, loans and net wages payable) with no project; net pay is a second journal or an adopted stand-in. A contractor timesheet reaches the ledger through the self-bill for approved hours only, and from there the project's actual cost. An approved expense claim posts Dr expense (with project and cost centre) / Cr 2240, and its reimbursement posts Dr 2240 / Cr bank. A requisition posts nothing and is not a commitment until its purchase order is approved.
- **Why the allocation is a memo.** The bar's payroll journal has no dimensions and presents site staff pay in overheads (`CONVENTIONS.md` section 9); posting a project allocation would change Day 6 project figures and scenario H. The memo is the management view.
- **Why net pay is adopted.** Day 4 posted L5 by hand before the payroll run existed. A second net-pay journal would double the payment; the engine refuses (409 `net_pay_journal_exists`) and offers adoption only when L5 equals the run's net pay in every line.
- **Limits to state if asked:** illustrative payroll rules; no statutory payroll, RTI or HMRC filing; no liability payments; no holiday pay; no payroll reversal; no one-off adjustments; no multi-currency expenses or receipt images; no employee timesheets; no contractor purchase orders; 247 employees not processed; every figure synthetic; no backup procedure (`DATABASE_DESIGN.md` section 7).

## 10. Enterprise alternative

Comparison required by PART 9 Day 7: Workday and SAP SuccessFactors. No prices. The full comparison, with every source URL and every unsourced claim flagged, is `docs/enterprise/day-07-workforce-finance-comparison.md`. Only statements marked there with a source id may be shown; anything marked "unsourced - verify before use" must be sourced from the vendor's page, or cut. Several SAP statements describe Concur, S/4HANA or Fieldglass, not SuccessFactors: label them so. No logos or screenshots without checking the vendors' usage terms.

Closing line: the core is what carries over: approval by a second person, every posting traceable to a source record, and a payroll that says its rules are illustrative.

## 11. Closing (120 to 150 s)

Narration as in section 3. Final on-screen text: "Day 7 complete: employees, payroll, contractor time to ledger, expenses, requisitions, memo allocation. Not built yet: statutory payroll, payroll reversal." Then: "Day 8: Reporting".

## 12. Required completed features

Required by PART 10.10 and PART 9 Day 7, all from the real system (status in `VIDEO_EVIDENCE_REGISTER.md`): employees; contractors; payroll; timesheets; expenses; project allocation; an explanation of how workforce operations feed finance; scenario G; scenario B (approved hours to ledger).

Not to be shown or implied: an employee create, edit or salary-change screen (API-only), statutory payroll or HMRC filing, payment of PAYE, NIC or pension liabilities, holiday pay, payroll reversal, multi-currency expenses, receipt images, employee timesheets, a posted project allocation, any claim that Workday or SAP lacks a feature beyond the sourced statements, and any claim that the database is backed up.

## 13. Evidence checklist

Tick only after footage is shot from the real system. Nothing is ticked at the time of writing.

- [ ] `.\scripts\reset-db.ps1` real output (head `0007_day7_workforce_finance`).
- [ ] The October run created, calculated, submitted and approved by two different users; G-J1 posted.
- [ ] L5 adopted as the net pay; no second net-pay journal.
- [ ] Scope warning, "memo allocation, not posted" and "not processed in the demo" visible.
- [ ] Timesheet cost flow with the contingent-liability note.
- [ ] Expense claim through both approvals and a reimbursement (demo input).
- [ ] Every figure on screen read against section 9 and the bar YAML; none rounded.
- [ ] Code shown: `calculator.py`, `journal.py`, the migration triggers.
- [ ] ERD Diagrams 11 to 14.
- [ ] Test summary from a real run, labelled "at time of writing".
- [ ] Enterprise slide: every line sourced from the pages in the comparison, or cut.
- [ ] No password, token or cookie visible.
