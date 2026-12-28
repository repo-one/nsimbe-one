# Video 6: Construction project finance

Series: Building a Finance Department in 10 Days. Source brief: `MASTER_BUILD_PROMPT.md` PART 10.9 and PART 9 Day 6, and the frozen bar scenarios F (project overrun) and C (customer retention, releases) (`docs/financial-rules/bar/scenario-F.yaml`, `scenario-C.yaml` and their `.md` files, v2) with `CONVENTIONS.md` sections 3, 8 and 9.
Target length: 150 seconds (inside the 90 to 150 second target). Language: British English. Everything on screen is real and synthetic: the companies, customers, suppliers, projects and users are fictional demonstration data.

**Status: script only. Nothing has been recorded.** No footage, screenshot or terminal capture exists for this video and no Day 6 browser run has been relied on. Every shot below is "Not recorded". Screen routes and tab labels were read from `frontend/src/app/App.tsx` and `frontend/src/features/projects/projectsCommon.ts`: they exist in code, but button, field and column wording must be read off the live screen when recording. Day 6 end-to-end evidence (`docs/test-evidence/day-06/`) did not exist when this script was written and none is cited.

Truthfulness rules for this video (PART 8 and 10.3):

- Terminal shots: type the exact command and show its real output. Never paste, retype or edit output.
- **Revenue recognition is illustrative.** Say "illustrative cost-to-cost, not a full IFRS 15 implementation" whenever earned revenue, percentage complete or work in progress is shown.
- **The BTH history before go-live is a take-on, not postings.** The seed holds no transactions. BTH's 2024 contract history (actual cost to date and billing) is entered through the application as an approved take-on dated before 30 September 2026, a sub-ledger record labelled "Brought forward at go-live (30 Sep 2026) - not posted to this ledger". Say so on screen. The engine also rebuilds the same figures from the ledger alone in a test database; that is test evidence, not the demo.
- **Actual and committed cost are never mixed.** Committed cost is approved purchase-order value that is not in the ledger. "Actual plus committed" is a labelled sum.
- **The onerous provision and the work-in-progress valuation post nothing.** Scenario F has no journal. Say "not posted" every time they appear.
- Every spoken or on-screen figure equals the bar exactly. Read it off the live screen, check it against section 9, never round it. The budget split by category, the forecast split, the purchase-order dates and suppliers and the variation amount are **demonstration inputs, not bar figures** (`backend/tests/fixtures/day6_demo.yaml`); the bar fixes only their totals. Do not narrate them, and label them "demo input" if shown.
- Scenario C releases 2 and the receipts fall in future periods. Do not show them in the shared demo database; say "later releases are exercised in test databases".
- Do not show or imply what is not built (section 12). Never show the demo password.

## 1. Title

Video 6: Construction project finance. Where did the margin on a ten-million-pound project go?
On-screen title card: "Building a Finance Department in 10 Days. Day 6: Project Finance". The app's "Synthetic demonstration data" band is visible on every application shot.

## 2. Opening hook (0 to 10 s)

> "Day six. A ten-million-pound project, and a forecast that says it will cost ten million, seven hundred and fifty thousand pounds to finish. Where did the margin go?"

Visual: title card for 2 s, then the Summary tab's estimate at completion (cut from shot 14).

## 3. Full narration (about 150 s)

**Opening hook (0 to 10 s)**

"Day six. A ten-million-pound project, and a forecast that says it will cost ten million, seven hundred and fifty thousand pounds to finish. Where did the margin go?"

**Business context (10 to 25 s)**

"A construction project earns its profit in the gap between the contract and the cost. This contract is eleven million, five hundred thousand pounds against a budget of ten million: a margin of one million, five hundred thousand pounds, thirteen point zero four per cent."

**Engineering explanation (25 to 60 s)**

"Two kinds of cost, never mixed. Actual cost is posted: seven million, two hundred thousand pounds. Committed cost is approved purchase orders not yet invoiced: three million, one hundred thousand pounds. It is not in the ledger, so it is never called actual. Together, ten million, three hundred thousand pounds: already three hundred thousand over budget. Add four hundred and fifty thousand not yet ordered and the estimate at completion is ten million, seven hundred and fifty thousand. Whole pence, rounded half up, no floating point. History before go-live is a take-on, labelled as not posted to this ledger."

**Working application (60 to 95 s)**

"The revised margin is seven hundred and fifty thousand pounds, six point five two per cent: eroded by six point five two points. Progress is cost to cost: sixty-six point nine eight per cent, so earned revenue is seven million, seven hundred and two thousand, three hundred and twenty-five pounds and fifty-eight pence. Billed seven million, five hundred thousand: under-billed by two hundred and two thousand, three hundred and twenty-five pounds and fifty-eight pence. Illustrative, not full IFRS 15, and nothing posted. A pending variation changes no figure until a second person approves it. On the Thames project, five per cent retention on a five-hundred-thousand-pound application holds twenty-five thousand pounds; at practical completion twelve thousand, five hundred pounds is released to the debtors."

**Unlimited-budget alternative (95 to 120 s)**

"With an unlimited budget: a construction platform. [Sourced statements only, from `docs/enterprise/day-06-project-finance-comparison.md`: in Procore's budget view, Forecast to Complete is Projected Budget less Project Costs. In Trimble's Viewpoint Vista, an approved change order updates the current estimate and contract amounts. Nothing is said about Sage 300 CRE: unsourced - verify before use.]"

**Conclusion (120 to 150 s)**

"Today: a budget, commitments from purchase orders, variations, forecasts, cost to complete, project margin, work in progress and retention, each figure traceable to its source. Not built: work-in-progress and provision journals, and full revenue recognition. [At time of writing N backend tests pass: re-read from a fresh run, see `VIDEO_EVIDENCE_REGISTER.md`.]"

Word-count note: the working-application paragraph is the densest (about 130 words for 35 seconds). Rehearse it with a timer. If the video runs over 150 s cut in this order: (1) the rounding sentence of the engineering section; (2) the retention sentence of the working section (shot 17 still shows it); (3) the alternative section. Keep "never mixed", "illustrative", "not posted" and "a second person approves": they carry the message.

## 4. Shot list

All paths are relative to the repository root. App URLs assume `scripts\dev.ps1` is running (web `http://127.0.0.1:5173`, API `http://127.0.0.1:8000`). **Every shot: Not recorded.**

| # | Time | Section | Shot | Grounding (code) | Evidence needed | Status |
|---|---|---|---|---|---|---|
| 1 | 0 to 2 s | Hook | Title card | Section 1 | None | Not recorded |
| 2 | 2 to 10 s | Hook | Estimate at completion, cut from shot 14 | Shot 14 | Footage of 14 | Not recorded |
| 3 | 10 to 20 s | Context | Explainer card: contract, budget, margin; actual, committed, uncommitted; label "illustration" | `engines/projects/margin_math.py` formulas | Slide made for the video | Not recorded |
| 4 | 20 to 25 s | Context | Portfolio: BTH among the 5 projects of MCUK with contract value, budgets, actual, committed, EAC, revised margin %, overrun shown in text and icon | Route `/projects`; `GET /api/v1/project-finance`; `PortfolioPage.tsx` | Screen recording | Not recorded |
| 5 | 25 to 33 s | Engineering | Code: EAC, ETC, margin, overrun flag; exact fractions, `HALF_UP` | `backend/app/engines/projects/margin_math.py` `margin_figures`, `half_up`, `pct_text` | Screen recording, lines highlighted | Not recorded |
| 6 | 33 to 41 s | Engineering | Code: committed cost read live from approved purchase orders, never below 0, no rate flagged and excluded | `backend/app/engines/projects/commitments.py` | Screen recording | Not recorded |
| 7 | 41 to 49 s | Engineering | Code: actual cost = take-on + posted ledger on cost accounts; finance accounts never project cost | `backend/app/engines/projects/actuals.py`, `take_on.py` (`LABEL`) | Screen recording | Not recorded |
| 8 | 49 to 56 s | Engineering | Database: take-on in a closed period; decided rows frozen; approver is not the preparer | `backend/migrations/versions/0006_day6_project_finance.py` (`trg_project_take_ons_closed_period_insert`, CHECK `ck_project_budgets_approver_not_preparer`) | Screen recording of migration lines | Not recorded |
| 9 | 56 to 60 s | Engineering | ERD, Day 6 | `docs/database/erd.md` (Diagrams 9 and 10, rendered) | Rendered diagram | Not recorded |
| 10 | 60 to 62 s | Working app | Terminal: fresh database; caption "history before go-live entered as a take-on, not posted" | `.\scripts\reset-db.ps1` real output (head `0006_day6_project_finance`) | Real terminal output | Not recorded |
| 11 | 62 to 67 s | Working app | Budget tab: the approved original budget by category (demo inputs, label them) and the take-on with its not-posted label | Route `/projects/:id/budget`; `GET /budgets`, `/take-on`; `BudgetPage.tsx` | Screen recording | Not recorded |
| 12 | 67 to 72 s | Working app | Commitments tab: the two purchase-order lines (subcontract and materials) with open committed, linking to the orders | Route `/projects/:id/commitments`; `GET /commitments`; `CommitmentsPage.tsx` | Screen recording; read figures off screen | Not recorded |
| 13 | 72 to 76 s | Working app | Costs tab: actual cost by category (materials, labour, subcontract, plant and preliminaries) with lines linking to journals or the take-on | Route `/projects/:id/costs`; `GET /actual-costs`, `/cost-report` | Screen recording | Not recorded |
| 14 | 76 to 84 s | Working app | Summary tab: the chain budget, commitments, actual cost, revenue, variations, forecast margin; EAC, ETC, overrun, revised margin and erosion; the POC and not-posted statements | Route `/projects/:id/summary`; `GET /finance` (test ids `pf-<yaml key>`) | Screen recording; figures against section 9 | Not recorded |
| 15 | 84 to 88 s | Working app | Billing and WIP tab: billed, earned revenue, under-billed contract asset; a prepared valuation labelled "not posted" | Route `/projects/:id/billing`; `POST /projects/{id}/wip` (`hannah.doyle`; approval by `richard.ashworth`) | Screen recording | Not recorded |
| 16 | 88 to 91 s | Working app | Variations tab: a pending variation "Not approved - not in the forecast"; the Summary figures unchanged; approver is a different user | Route `/projects/:id/variations`; `rachel.stanton` prepares; `james.holloway` approves (do not approve in the bar database) | Screen recording | Not recorded |
| 17 | 91 to 95 s | Working app | Retention tab (TIU): held, tranches, due after more than one year, release 1 prepared by `emma.whitfield` and approved by `james.holloway` (Dr 1100 / Cr 1110) | Route `/projects/:id/retention`; `POST /contracts/{id}/retention-releases` | Screen recording | Not recorded |
| 18 | 95 to 120 s | Alternative | Slide: sourced statements only | `docs/enterprise/day-06-project-finance-comparison.md` | Slide, only if sourced | Not recorded |
| 19 | 120 to 150 s | Closing | Test summary and closing text | Evidence checklist, section 13 | Real terminal output or `docs/test-evidence/day-06/` | Not recorded |

## 5. Screen recording instructions

- 1920x1080, Microsoft Edge, zoom 100 percent. Terminal: PowerShell, large font, working directory the repository root.
- The demo date is the default (October and November 2026 open, September 2026 and earlier closed). The take-on must be dated 30 September 2026 or earlier.
- The ledger is empty after reset. Fill it through the application before shot 11, in this order: the opening-balance journal (as in the Day 5 script); the BTH contract `CT-UK-2024-011`, budget, take-on (approved by a different user), the two purchase orders (raised by `hannah.doyle`, approved by `james.holloway`), the forecast dated 2026-10-31; the TIU contract `CT-UK-2025-004` with its application invoice `INV-UK-1195` and receipt (scenario C C-J1 and C-J2). `backend/tests/bar_journeys.py` (Day 6 walk) does this through the API.
- Do not approve the pending variation, or post anything else for BTH, in the bar database before shots 14 to 16: the figures must stay the bar's.
- Enter identifiers and dates exactly as in the YAML (`CT-UK-2024-011`, `PC-TIU-001`, `INV-UK-1240`, 2026-11-20). Read the numbers the application issues off the screen.
- Show the on-screen "not posted" and "illustrative" statements; do not crop them out.

## 6. Code footage

Show each file 4 to 6 seconds with the relevant lines highlighted.

| Shot | File | What to highlight |
|---|---|---|
| 5 | `backend/app/engines/projects/margin_math.py` | `margin_figures` (EAC, ETC, revised margin, overrun flag), `earned_revenue` (exact fraction, capped at 100), `half_up`, `pct_text` |
| 6 | `backend/app/engines/projects/commitments.py` | the open amount `max(0, line - invoiced)`, the missing-rate flag and exclusion, `STATEMENT` |
| 7 | `backend/app/engines/projects/actuals.py`, `take_on.py` | `COST_ACCOUNT_TYPES`, the take-on lines, `LABEL` |
| 8 | `backend/migrations/versions/0006_day6_project_finance.py` | the closed-period trigger, `_workflow_triggers`, the approver CHECKs |
| optional | `backend/app/engines/projects/retention.py` | `_schedule` (tranches, due after one year), `approve_retention_release` (`retention_stale`) |

## 7. Database footage

- The Day 6 ERD from `docs/database/erd.md` (Diagrams 9 and 10), 4 seconds.
- `docs/database/data-dictionary.md`: the `project_take_ons` and `work_in_progress` sections and "Day 6 triggers: project finance" (50 triggers).
- Optional terminal: `cd backend; .venv\Scripts\alembic current` (expected `0006_day6_project_finance (head)`), real output only.

## 8. Working demonstration (script for shots 10 to 17)

1. **Portfolio.** `hannah.doyle` opens Project Finance: the 5 projects of MCUK (MIEG has 4, MPME 3; 12 is the group); BTH is flagged over budget in words and icon.
2. **Budget and take-on.** The approved budget (by category, a demo split) and the take-on labelled not posted.
3. **Commitments.** Two approved purchase orders, not yet invoiced, not in the ledger.
4. **Costs.** Actual by category, each line traced to its journal or the take-on.
5. **Summary.** The chain and the 24 figures of scenario F, each with its test id; the statements about illustrative revenue and nothing posted.
6. **Billing and WIP.** Earned revenue and the under-billed asset; the valuation is prepared and approved by two users and posts nothing.
7. **Variation.** Pending, no effect; a second user is needed.
8. **Retention.** TIU: held, the schedule, the disclosure, release 1 prepared and approved.

Figures on screen come from the live app and the bar, not from this file.

## 9. Technical explanation and figures

Every figure, with the bar field it comes from. **F** = `scenario-F.yaml`, **C** = `scenario-C.yaml`. The checker script (see section 13) compares each value, and each spoken phrase, with the YAML.

| Figure (synthetic) | Value | Spoken as | Bar source (YAML key) |
|---|---|---|---|
| Original budget | £10,000,000.00 | "ten-million-pound" | F `original_budget_minor` |
| Contract value | £11,500,000.00 | "eleven million, five hundred thousand pounds" | F `contract_value_minor` |
| Original margin | £1,500,000.00 | "one million, five hundred thousand pounds" | F `original_margin_minor` |
| Original margin % | 13.04% | "thirteen point zero four per cent" | F `original_margin_pct` |
| Actual cost to date | £7,200,000.00 | "seven million, two hundred thousand pounds" | F `actual_cost_to_date_minor` |
| Open commitments | £3,100,000.00 | "three million, one hundred thousand pounds" | F `open_commitments_minor` |
| Actual plus committed | £10,300,000.00 | "ten million, three hundred thousand pounds" | F `actual_plus_committed_minor` |
| Over original budget | £300,000.00 | "three hundred thousand" | F `actual_plus_committed_over_original_budget_minor` |
| Uncommitted estimate | £450,000.00 | "four hundred and fifty thousand" | F `uncommitted_estimate_to_complete_minor` |
| Estimate at completion | £10,750,000.00 | "ten million, seven hundred and fifty thousand pounds" | F `revised_estimated_total_cost_eac_minor` |
| Revised margin | £750,000.00 | "seven hundred and fifty thousand pounds" | F `revised_forecast_margin_minor` |
| Revised margin % | 6.52% | "six point five two per cent" | F `revised_margin_pct` |
| Margin erosion | 6.52 pp | "six point five two points" | F `margin_erosion_pp` |
| % complete (cost to cost) | 66.98% | "sixty-six point nine eight per cent" | F `percent_complete_cost_to_cost_pct` |
| Earned revenue | £7,702,325.58 | "seven million, seven hundred and two thousand, three hundred and twenty-five pounds and fifty-eight pence" | F `earned_revenue_to_date_minor` |
| Billed to date | £7,500,000.00 | "seven million, five hundred thousand" | F `billed_to_date_minor` |
| Contract asset (under-billed) | £202,325.58 | "two hundred and two thousand, three hundred and twenty-five pounds and fifty-eight pence" | F `contract_asset_under_billed_minor` |
| Cost to complete (ETC), on screen | £3,550,000.00 | on screen | F `cost_to_complete_etc_minor` |
| Forecast overrun, on screen | £750,000.00 | on screen | F `forecast_overrun_vs_budget_minor` |
| Forecast overrun %, on screen | 7.50% | on screen | F `forecast_overrun_pct_of_budget_pct` |
| Earned margin, on screen | £502,325.58 | on screen | F `earned_margin_to_date_minor` |
| Onerous provision (not posted), on screen | £0.00 | on screen | F `onerous_contract_provision_minor` |
| Actual by category, on screen | materials £2,950,000.00; subcontract £3,400,000.00; labour £610,000.00; plant and preliminaries £240,000.00 | on screen | F `actual_cost_breakdown` |
| Commitments by category, on screen | subcontract £2,350,000.00; materials £750,000.00 | on screen | F `open_commitments_breakdown` |
| Retention rate | 5% | "five per cent" | C `retention.rate_pct` |
| Application invoiced (gross) | £500,000.00 | "five-hundred-thousand-pound" | C `amount_invoiced_gross_minor` |
| Retention held at 31 Oct 2026 | £25,000.00 | "twenty-five thousand pounds" | C `retention_held_2026_10_31_minor` |
| Release 1 (20 Nov 2026) | £12,500.00 | "twelve thousand, five hundred pounds" | C `release_1_2026_11_20_minor` |
| Held after release 1, on screen | £12,500.00 | on screen | C `retention_held_after_release_1_minor` |
| Due after more than one year at 31 Oct 2026, on screen | £12,500.00 | on screen | C `release_2_2027_11_22_minor` |

Demonstration inputs (not bar figures; read from `backend/tests/fixtures/day6_demo.yaml`, never narrated): budget by category materials £3,000,000.00, subcontract £5,200,000.00, labour £900,000.00, plant and preliminaries £400,000.00, contingency £500,000.00; forecast labour £250,000.00 and plant and preliminaries £200,000.00; TIU contract value £8,400,000.00.

- **Construction project profitability.** Profit is contract value less the cost to finish the work. The budget is the plan; actual cost is what has been posted; committed cost is what has been ordered but not invoiced; the uncommitted estimate is what the project manager expects to order. Estimate at completion is their sum. Overrun is estimate at completion less the original budget; revised margin is the revised contract value less estimate at completion. The overrun flag is raised as soon as actual plus committed exceeds the original budget, before the forecast is even updated.
- **Why actual and committed are never mixed.** Committed cost is a promise, not a posting: it is read live from approved purchase orders and appears in no ledger entry. Calling it actual would overstate cost to date and misstate progress.
- **Cost-to-cost.** Percentage complete is actual cost over estimate at completion, capped at 100; earned revenue is the revised contract value times that exact fraction, rounded half up once. Contract position is earned less billed: positive is an under-billed contract asset, negative an over-billed contract liability. Illustrative only: no cost is excluded from progress and there is no full IFRS 15 treatment.
- **Take-on.** BTH's earlier cost and billing were posted in years that are not in this ledger. Posting them into October would break the October bar (scenario H), so they enter as an approved sub-ledger record dated before go-live. It is the same idea as a job-cost history import in a construction system; whether any particular vendor supports one is **unsourced - verify before use**.
- **Retention.** Held in 1110, reclassified to trade debtors 1100 on each certificate (Dr 1100 / Cr 1110). The disclosure at 31 October 2026 splits held retention into what is due within a year and after.
- **Limits to state if asked:** illustrative revenue recognition; no WIP or provision journal; no subcontract applications or supplier-side retention; no time-phased forecast; contract retention rate is a recorded term only; retention releases in the functional currency only; every figure synthetic; no backup procedure (`DATABASE_DESIGN.md` section 7).

## 10. Enterprise alternative

Comparison required by PART 9 Day 6: Procore, Viewpoint Vista and Sage 300 Construction and Real Estate. No prices. The full comparison, with every source URL and every claim left unsourced, is `docs/enterprise/day-06-project-finance-comparison.md`. Only statements marked there with a read source (P1, P2, P3, T1, T2, T3, T4: all fetched in full) may be shown; anything marked "unsourced - verify before use" must be sourced from the vendor's page, or cut. Sage 300 CRE could not be sourced in this session. No logos or screenshots without checking the vendors' usage terms.

Closing line: the core is what carries over: a budget approved by a second person, committed cost kept apart from actual, every figure traceable to a journal, order or invoice, and revenue figures that say they are illustrative and post nothing.

## 11. Closing (120 to 150 s)

Narration as in section 3. Final on-screen text: "Day 6 complete: budgets, commitments, variations, forecasts, cost to complete, margin, WIP and retention. Not built yet: WIP journals, full revenue recognition." Then: "Day 7: Workforce finance".

## 12. Required completed features

Required by PART 10.9 and PART 9 Day 6, all from the real system (status in `VIDEO_EVIDENCE_REGISTER.md`): budget; purchase commitments; labour and materials (cost categories, 6000 series and 5100); variations; actual costs; cost to complete; project margin; an explanation of construction project profitability; the £10m budget overrun of scenario F; retention release of scenario C.

Not to be shown or implied: WIP or provision journals, full revenue recognition, subcontract applications or supplier retention, time-phased forecasts, any claim that Procore, Viewpoint Vista or Sage 300 CRE lacks or has a feature beyond the sourced statements, and any claim that the database is backed up.

## 13. Evidence checklist

Tick only after footage is shot from the real system. Nothing is ticked at the time of writing.

- [ ] `.\scripts\reset-db.ps1` real output (head `0006_day6_project_finance`).
- [ ] The BTH history entered as an approved take-on, with the not-posted label on screen.
- [ ] Portfolio showing BTH overrun in text and icon.
- [ ] Budget, Commitments, Costs, Summary, Billing and WIP, Variations and Retention tabs.
- [ ] Every figure on screen read against section 9 and the bar YAML; none rounded.
- [ ] "Illustrative" and "not posted" statements visible.
- [ ] Code shown: `margin_math.py`, `commitments.py`, `actuals.py`, `take_on.py`, the migration triggers.
- [ ] ERD Diagrams 9 and 10.
- [ ] Test summary from a real run, labelled "at time of writing".
- [ ] Enterprise slide: every line sourced from the pages in the comparison, or cut.
- [ ] No password, token or cookie visible.
