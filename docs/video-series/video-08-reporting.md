# Video 8: Reporting

Series: Building a Finance Department in 10 Days. Source brief: `MASTER_BUILD_PROMPT.md` PART 10.11 (Video 8: P&L, balance sheet, cash flow, project margin, budget variance, forecast, drill-down; explain how reporting derives from the ledger) and PART 9 Day 8, and the frozen bar scenarios H (financial statements) and F (project profitability) (`docs/financial-rules/bar/scenario-H.yaml`, `scenario-F.yaml` and their `.md` files, v2) with `CONVENTIONS.md` sections 3, 7, 8 and 9.
Target length: 150 seconds (inside the 90 to 150 second target). Language: British English. Everything on screen is real and synthetic: the companies, projects, users and budget are fictional demonstration data.

**Status: script only. Nothing has been recorded.** No footage, screenshot or terminal capture exists for this video. The Day 8 Playwright specs (`frontend/tests/e2e/25-reporting-bar-journey.spec.ts`, `26-d8-screens.spec.ts`, `27-h-statements.spec.ts`) and the folder `docs/test-evidence/day-08/` now exist in the working tree, but P7 (integration and e2e) was still in progress when this was last updated and no Day 8 browser run has been cited, so every shot below is "Not recorded". Screen routes were read from `frontend/src/app/App.tsx` and `frontend/src/features/fpa/fpaRoutes.tsx` while the frontend pieces were still being reviewed; re-check them against the working tree before recording.

**Where this video is recorded (the product owner's Q5).** Not from the seed-only demonstration database: that database has no posted journal, so every statement on it is empty ("No posted journals in this period"). The video is recorded from the **isolated H database**, which `scripts/build_h_world_db.py` builds by running the frozen bar through the application's own routes (scenarios A, B, C, the Day 4 to Day 7 walks, then SC-J1, H-J1 to H-J4, E-J1 approved and H-J5 cleared; October is **not** closed): `python scripts/build_h_world_db.py --out <path> --with-demo` writes the file with the non-bar Day 8 demonstration (a synthetic budget, a forecast version, a what-if scenario and an issued October pack; no journal posted). `--serve-port` serves it. That script is Day 8 piece P7's; at the time of writing the file exists in `scripts/` but has not been run for this video, and the footage depends on it. Never point the recording at `data/db/nsimbe.sqlite3` (the script refuses to write it).

Truthfulness rules for this video (PART 8 and 10.3):

- Terminal shots: type the exact command and show its real output. Never paste, retype or edit output.
- **"Management information — unaudited; VAT, CIS and corporation tax out of scope."** (the label exactly as the API returns it, with the em dash). Show this label on every statement shot and say "management information, unaudited" when a statement figure is spoken. The `tax` line is 0 because corporation tax is not computed.
- **The budget is synthetic.** Wherever a budget, variance, forecast or scenario figure is on screen, the label "Synthetic demonstration budget" must be visible. Those figures are **demonstration inputs, not bar figures**: read them off the screen, do not narrate them and do not list them in section 9.
- **A scenario is a what-if, not a forecast of record, and posts nothing.** Say so when it is shown.
- **Project figures are Day 6's**, illustrative where labelled: work-in-progress and earned revenue carry the label "Illustrative work-in-progress — not posted to the ledger", and take-on amounts "pre-ledger take-on — not posted to this ledger". Say "illustrative" when work-in-progress is shown.
- **No group consolidation.** Each company is reported on its own in its own currency; nothing is translated, consolidated or eliminated. Say "per entity, no group consolidation" and do not show or imply a group view.
- Every spoken or on-screen bar figure equals the bar exactly: read it off the live screen and check it against section 9, never round it.
- **Labels on exports.** The single-report CSV files carry no "Management information — unaudited" or "Synthetic demonstration budget" label; the labels are in the screens, the API's `labels` and the pack ZIP's `README.txt` and `manifest.json`. Do not say a CSV file is labelled; show the label on the screen or in the ZIP README.
- Do not show or imply what is not built (section 12). Never show the demo password.
- The only journals that exist were posted by the build script before recording; nothing is posted during the video. October stays open.

## 1. Title

Video 8: Reporting. Does the report agree with the ledger?
On-screen title card: "Building a Finance Department in 10 Days. Day 8: Reporting and FP&A". The app's "Synthetic demonstration data" band is visible on every application shot.

## 2. Opening hook (0 to 10 s)

> "Day eight. One month, one profit: two hundred and three thousand, six hundred and eighty-six pounds and ninety-two pence. Where does that number come from?"

Visual: title card for 2 s, then the profit-and-loss line "Profit for the period" (cut from shot 6).

## 3. Full narration (about 150 s)

**Opening hook (0 to 10 s)**

"Day eight. One month, one profit: two hundred and three thousand, six hundred and eighty-six pounds and ninety-two pence. Where does that number come from?"

**Business context (10 to 25 s)**

"A management pack is only worth reading if it agrees with the ledger. So nothing here is stored. Every statement, every key figure and every export is calculated from the ledger entries at the moment you ask."

**Engineering explanation (25 to 60 s)**

"Each chart account is mapped to exactly one statement line, and the mapping is data. An account with no mapping is never dropped: it shows up as unmapped and the integrity check fails. Each statement carries that check: the ledger balances, profit agrees, cash reconciles. For October, revenue is one million, two hundred and fifty-six thousand, eight hundred pounds; gross profit, two hundred and twenty-five thousand and ninety-nine pounds and ten pence; operating profit, one hundred and ninety-six thousand, one hundred and sixty-seven pounds and forty-seven pence. Management information, unaudited."

**Working application (60 to 95 s)**

"The balance sheet balances and the cash flow ends on the bank balance: cash at the end of October, two million, two hundred and sixty-two thousand, nine hundred and seventy-two pounds and thirteen pence. Click any figure and it drills to the accounts, then the ledger entries, then the journal itself. A project shows its contract value, cost to date and commitments side by side, never added together: the Birmingham project's revised margin is six point five two per cent. Then the plan: a synthetic budget, imported from a file, approved by someone other than its preparer; variance against actuals, favourable or adverse in words; a forecast whose past months come live from the ledger; and a what-if scenario that is labelled not a forecast of record and posts nothing. Finally the October pack: submitted, issued by a second person, exported as a zip of files, or printed."

**Unlimited-budget alternative (95 to 120 s)**

"With an unlimited budget: Anaplan, OneStream or Power BI. [Sourced statements only, from `docs/enterprise/day-08-reporting-fpa-comparison.md`: Anaplan's consolidation page says "Seamlessly consolidate multiple currencies into your reporting currency" (A10); OneStream's data quality page says "Drill down, drill back and drill through to transactional details, including journal entries" (O9); for Power BI-hosted models, Import mode needs refresh to keep data current (P1) while DirectQuery models don't import data (P2). Nsimbe One builds none of the consolidation. Say nothing unsourced: the comparison file lists what to leave out.]"

**Conclusion (120 to 150 s)**

"Today: the statements, drill-down to the journal, project profitability, budgets, variance, forecasts, scenarios and a monthly pack, each calculated from the ledger. Not built: group consolidation, intercompany elimination, currency translation, budgets by cost centre, rolling forecasts beyond a year, server-side PDF, scheduled distribution. [At time of writing N backend tests pass: re-read from a fresh run, see `VIDEO_EVIDENCE_REGISTER.md`.]"

Word-count note: the working-application paragraph is the densest (about 190 words for 35 seconds). Rehearse it with a timer. If the video runs over 150 s cut in this order: (1) the alternative section; (2) the export sentence of the working section; (3) the unmapped-account sentence of the engineering section. Keep "management information, unaudited", "synthetic budget", "not a forecast of record", "posts nothing" and "no group consolidation": they carry the message.

## 4. Shot list

All paths are relative to the repository root. The database is the isolated H database served by `scripts/build_h_world_db.py` (section 5); app URLs are that server's (on the Playwright pair it is web `http://127.0.0.1:5176`, API `http://127.0.0.1:8102`). **Every shot: Not recorded.**

| # | Time | Section | Shot | Grounding (code) | Evidence needed | Status |
|---|---|---|---|---|---|---|
| 1 | 0 to 2 s | Hook | Title card | Section 1 | None | Not recorded |
| 2 | 2 to 10 s | Hook | "Profit for the period", cut from shot 6 | Shot 6 | Footage of 6 | Not recorded |
| 3 | 10 to 25 s | Context | Explainer card: ledger entries -> mapped lines -> statements, KPIs, pack, export; label "illustration" | `docs/architecture/day-08-plan.md` D4 | Slide made for the video | Not recorded |
| 4 | 25 to 32 s | Engineering | Code: the statement definitions as data, and the unmapped-accounts rule | `backend/app/demo_data/reporting.py`, `backend/app/engines/reporting/definitions.py` | Screen recording, lines highlighted | Not recorded |
| 5 | 32 to 38 s | Engineering | Code: the integrity block (ledger balanced, no unmapped accounts, profit agrees, cash reconciled) | `backend/app/engines/reporting/integrity.py` | Screen recording | Not recorded |
| 6 | 38 to 52 s | Engineering | Profit and loss for October with the label "Management information — unaudited; VAT, CIS and corporation tax out of scope", integrity banner and the three figures (test ids `fs-pl-<code>`) | Route `/reports/profit-and-loss`; `GET /api/v1/reports/profit-and-loss`; `StatementPages.tsx` | Screen recording; figures against section 9 | Not recorded |
| 7 | 52 to 60 s | Engineering | Database: no balance column; approver differs from preparer; `report_runs` insert-only | `backend/migrations/versions/0008_day8_reporting_fpa.py` (CHECK `ck_budgets_approver_not_preparer`, `ck_management_accounts_issuer_not_preparer`, and the report-run triggers `trg_report_runs_no_update` and `trg_report_runs_no_delete`; the migration builds those two names with an f-string at about line 754 (`f"trg_report_runs_no_{event.lower()}"`), so search for `trg_report_runs_no_`, not the full name) | Screen recording of migration lines | Not recorded |
| 8 | 60 to 66 s | Working app | Balance sheet as at 31 October, and the cash flow ending on the bank balance (`fs-bs-<code>`, `fs-cf-<code>`) | Routes `/reports/balance-sheet`, `/reports/cash-flow` | Screen recording; figures against section 9 | Not recorded |
| 9 | 66 to 74 s | Working app | Click a figure: drill panel to accounts, then entries, then the journal page (`/gl/journals/{id}`) | `DrillPanel.tsx`; `GET /api/v1/reports/drill`; `backend/app/engines/reporting/drill.py` | Screen recording | Not recorded |
| 10 | 74 to 80 s | Working app | Project profitability: the Birmingham project row beside the tie-out and the labels "pre-ledger take-on — not posted to this ledger" and "Illustrative work-in-progress — not posted to the ledger" (`rp-<PROJECT>-<yaml key>`) | Route `/reports/projects`; `GET /api/v1/reports/project-profitability`; `ProjectProfitabilityPage.tsx` | Screen recording; figures against section 9 | Not recorded |
| 11 | 80 to 83 s | Working app | FP&A budgets: the synthetic budget list, status approved, approved by a user other than the preparer | Route `/fpa/budgets`; `GET /api/v1/budgets` | Screen recording; "Synthetic demonstration budget" visible | Not recorded |
| 12 | 83 to 86 s | Working app | Budget versus actual: variance with favourable or adverse in words | Route `/fpa/variance`; `GET /api/v1/budget-variance` | Screen recording | Not recorded |
| 13 | 86 to 89 s | Working app | Forecast version: actual months read-only, marked "actual (ledger)", forecast months editable (not edited) | Route `/fpa/forecasts/:id`; `GET /api/v1/forecasts/{id}` | Screen recording | Not recorded |
| 14 | 89 to 92 s | Working app | What-if scenario with the label "What-if scenario — not a forecast of record" and the profit impact | Route `/fpa/scenarios/:id`; `GET /api/v1/forecast-scenarios/{id}` | Screen recording | Not recorded |
| 15 | 92 to 95 s | Working app | October management accounts pack, status issued; the export ZIP and the print view | Routes `/reports/management-accounts`, `/reports/management-accounts/:id`; `GET /api/v1/management-accounts/{id}/export?format=zip` | Screen recording; the ZIP file listed in a terminal | Not recorded |
| 16 | 95 to 120 s | Alternative | Slide: sourced statements only | `docs/enterprise/day-08-reporting-fpa-comparison.md` | Slide, only if sourced | Not recorded |
| 17 | 120 to 150 s | Closing | Test summary and closing text | Evidence checklist, section 13 | Real terminal output or `docs/test-evidence/day-08/` | Not recorded |

## 5. Screen recording instructions

- 1920x1080, Microsoft Edge, zoom 100 percent. Terminal: PowerShell, large font, working directory the repository root.
- Build the database first, in a throw-away location, and serve it: `backend\.venv\Scripts\python scripts\build_h_world_db.py --out <path> --with-demo --serve-port 8102` (it builds, then starts the API only when the file is complete; start the web app against that API). Do not use `data\db\nsimbe.sqlite3`.
- Log in as the plan's demonstration actors: `james.holloway` (Financial Manager: prepares) and `alison.crowther` (Financial Director: approves and issues), `michael.brennan` (Project Manager: sees project profitability only, shown at most for one second) and `samuel.fenwick` (Auditor: reads and exports). Set the demo password through `NSIMBE_E2E_PASSWORD`; do not show it.
- Period and date: October 2026 (1 to 31 October 2026, as at 31 October 2026) for H; project profitability as at 31 October 2026.
- Do not post anything. Do not close October.
- Read the numbers the application shows off the screen. Show the labels "Management information — unaudited; VAT, CIS and corporation tax out of scope", "Synthetic demonstration budget", "What-if scenario — not a forecast of record", "Illustrative work-in-progress — not posted to the ledger" and "pre-ledger take-on — not posted to this ledger"; do not crop them out.

## 6. Code footage

Show each file 4 to 6 seconds with the relevant lines highlighted.

| Shot | File | What to highlight |
|---|---|---|
| 4 | `backend/app/demo_data/reporting.py` | the `PL_LINES` and `BS_LINES` definitions, the line type `subtotal` with `components` |
| 4 | `backend/app/engines/reporting/definitions.py` | `coverage`, the unmapped-account handling |
| 5 | `backend/app/engines/reporting/integrity.py` | `ledger_balanced`, `no_unmapped_accounts`, `profit_agrees` |
| 7 | `backend/migrations/versions/0008_day8_reporting_fpa.py` | the SoD CHECKs and the f-string that builds `trg_report_runs_no_update` and `trg_report_runs_no_delete` (search for `trg_report_runs_no_`) |
| optional | `backend/app/engines/reporting/drill.py` | `drill_line`, `drill_account` |
| optional | `backend/app/engines/reporting/export.py` | `ledger_fingerprint`, `export_pack_zip` |

## 7. Database footage

- The Day 8 ERD from `docs/database/erd.md` (Diagrams 15 to 17), 4 seconds. Point at the absence of any amount column on `management_accounts` and `report_runs`.
- `docs/database/data-dictionary.md`: the `report_runs` and `management_accounts` sections and "Day 8 triggers: reporting and FP&A" (47 triggers).
- Optional terminal: `cd backend; .venv\Scripts\alembic current` against a temporary database (expected `0008_day8_reporting_fpa (head)`), real output only.

## 8. Working demonstration (script for shots 6 to 15)

1. **Profit and loss.** October on the isolated H database; the integrity banner is green; the three figures.
2. **Balance sheet and cash flow.** Net assets equal total equity; closing cash equals the balance-sheet cash.
3. **Drill-down.** From a statement line to its accounts, to the ledger entries, to the journal page.
4. **Project profitability.** The Birmingham project: contract value, cost to date and commitments side by side, never added together; take-on labelled as pre-ledger; work-in-progress labelled illustrative.
5. **Budget, variance, forecast, scenario.** The synthetic budget is shown approved; variance reads favourable or adverse in words; a forecast with actual months read-only; a scenario labelled a what-if.
6. **Pack.** The October pack is issued by `alison.crowther` (not its preparer `james.holloway`); export as ZIP; browser print.

Figures on screen come from the live app and the bar, not from this file.

## 9. Technical explanation and figures

Every bar figure, with the bar field it comes from. **H** = `scenario-H.yaml`, **F** = `scenario-F.yaml`. The checker script (section 13) compares each value, each spoken phrase and every pound amount and percentage in this file with the YAML.

| Figure (synthetic) | Value | Spoken as | Bar source (YAML key) |
|---|---|---|---|
| Profit for the period | £203,686.92 | "two hundred and three thousand, six hundred and eighty-six pounds and ninety-two pence" | H `expected.figures` "Profit for the period" |
| Revenue | £1,256,800.00 | "one million, two hundred and fifty-six thousand, eight hundred pounds" | H `expected.figures` "Revenue" |
| Gross profit | £225,099.10 | "two hundred and twenty-five thousand and ninety-nine pounds and ten pence" | H `expected.figures` "Gross profit" |
| Operating profit | £196,167.47 | "one hundred and ninety-six thousand, one hundred and sixty-seven pounds and forty-seven pence" | H `expected.figures` "Operating profit" |
| Cash at 31 Oct | £2,262,972.13 | "two million, two hundred and sixty-two thousand, nine hundred and seventy-two pounds and thirteen pence" | H `expected.figures` "Cash at 31 Oct" |
| Closing trial balance total, on screen | £4,287,854.66 | on screen | H `expected.figures` "Closing TB total Dr = Cr" |
| Total assets, on screen | £3,097,222.13 | on screen | H `expected.figures` "Total assets" |
| Net assets = total equity, on screen | £2,173,666.92 | on screen | H `expected.figures` "Net assets = total equity" |
| Net increase in cash, on screen | £797,972.13 | on screen | H `expected.figures` "Net increase in cash" |
| Contract value (project BTH), on screen | £11,500,000.00 | on screen | F `expected.figures.contract_value_minor` |
| Actual cost to date (project BTH), on screen | £7,200,000.00 | on screen | F `expected.figures.actual_cost_to_date_minor` |
| Open commitments (project BTH), on screen | £3,100,000.00 | on screen | F `expected.figures.open_commitments_minor` |
| Revised forecast margin (project BTH), on screen | £750,000.00 | on screen | F `expected.figures.revised_forecast_margin_minor` |
| Revised margin (project BTH) | 6.52 | "six point five two per cent" | F `expected.figures.revised_margin_pct` |

- **How reporting derives from the ledger.** Every figure is computed from `ledger_entries` when asked: a chart account is mapped to one statement line by data, a subtotal adds its components, and the integrity block checks the ledger balances, no account is unmapped, profit agrees across statements and cash reconciles. A pack stores workflow state and commentary only, plus a fingerprint (entry count, highest id and total debits) so that it can say "the ledger has changed since this pack was issued". There are no stored KPIs or snapshots.
- **Why the budget and forecast figures are not narrated.** They are synthetic demonstration inputs from `backend/app/demo_data/fixtures/budget_mcuk_fy2027.csv` and `backend/tests/fixtures/day8_demo.yaml`, not bar figures. A forecast's past months are read live from the ledger; only future months are stored. A scenario is computed on read and never posted.
- **Why project profitability is a separate report.** The bar keeps site staff pay in overheads (`CONVENTIONS.md` section 9), so the statements do not allocate cost to projects; project profitability is Day 6's engine, per project, with its take-on shown as pre-ledger. Confirm at recording that the Birmingham project (BTH) row is present on the isolated H database; if it is not, cut shot 10 and the project sentence.
- **Limits to state if asked:** unaudited management information; no group consolidation, intercompany elimination or currency translation (each entity in its own currency); no budgets by cost centre or project; no rolling forecasts beyond one year; no server-side PDF or XLSX (CSV, ZIP and browser print only); no scheduled distribution; no KPI history; synthetic budget; scenarios not posted; work-in-progress illustrative; every figure synthetic; no backup procedure (`DATABASE_DESIGN.md` section 7).

## 10. Enterprise alternative

Comparison required by PART 9 Day 8: Anaplan, OneStream and Power BI. No prices. The full comparison, with every source URL and every unsourced claim flagged, is `docs/enterprise/day-08-reporting-fpa-comparison.md`. Only statements marked there with a source id may be shown; anything marked "unsourced - verify before use" must be sourced from the vendor's page, or cut. Anaplan and OneStream statements were re-read for the page's wording through a tool that returns quotations, not whole pages: re-read the page before showing one. No logos or screenshots without checking the vendors' usage terms.

Closing line: the core is what carries over: every figure derived from the ledger, drill-down to the journal, a second person to approve and issue, and statements that say what they are not.

## 11. Closing (120 to 150 s)

Narration as in section 3. Final on-screen text: "Day 8 complete: statements, drill-down, project profitability, budgets, forecasts, scenarios, monthly pack. Not built yet: group consolidation." Then: "Day 9: Controls".

## 12. Required completed features

Required by PART 10.11 and PART 9 Day 8, all from the real system (status in `VIDEO_EVIDENCE_REGISTER.md`): profit and loss; balance sheet; cash flow; trial balance; project profitability (project margin); budget versus actual; forecast versions; scenario modelling; the monthly management accounts pack; export; drill-down; an explanation of how reporting derives from the ledger; scenario H's statements and scenario F's project figures.

Not to be shown or implied: group consolidation, intercompany elimination, currency translation, budgets by cost centre or project, rolling forecasts beyond one year, server-side PDF or XLSX, scheduled report distribution, KPI history, a stored KPI or snapshot, a posted scenario or budget, corporation tax, VAT or CIS, any claim that Anaplan, OneStream or Power BI lacks a feature beyond the sourced statements, and any claim that the database is backed up.

## 13. Evidence checklist

Tick only after footage is shot from the real system. Nothing is ticked at the time of writing.

- [ ] `python scripts\build_h_world_db.py --out <path> --with-demo` real output (database built, October not closed).
- [ ] Profit and loss, balance sheet and cash flow for October with the label "Management information — unaudited; VAT, CIS and corporation tax out of scope" and a green integrity banner.
- [ ] A drill from a statement line to the journal page.
- [ ] Project profitability with the take-on and illustrative labels.
- [ ] Budget (synthetic label), variance in words, forecast with read-only actual months, scenario labelled not a forecast of record.
- [ ] The October pack issued by a user other than its preparer; the ZIP exported; the print view.
- [ ] Every figure on screen read against section 9 and the bar YAML; none rounded.
- [ ] Code shown: `reporting.py`, `integrity.py`, the migration triggers.
- [ ] ERD Diagrams 15 to 17.
- [ ] Test summary from a real run, labelled "at time of writing".
- [ ] Enterprise slide: every line sourced from the pages in the comparison, or cut.
- [ ] No password, token or cookie visible.
