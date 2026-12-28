# Day 7 stage report — Workforce finance

Stage lead: Opus 5.5 (builders and critics: Sonnet 5.5). Dates: 2026-11-22 (plan) and 2026-11-24 to 2026-11-28
(build; idle 24-28 Nov after the account spend limit stopped the e2e builder). Bar: frozen **v2** (unchanged). Plan and
contract: `docs/architecture/day-07-plan.md`. Round log: `docs/stage-reports/day-07-rounds.md`. Backlog:
`docs/stage-reports/day-07-backlog.md`.

## Gate: PASSED (2026-11-28)

PART 14.3 stage 7, "workforce activity flows into financial records", and the 0A.4 conditions:
- Every piece (P1-P8) stopped under gauntlet rule 2: no blocking finding open after the lead's ruling, and the piece's
  tests plus the full Pytest and Vitest run in that round passed. On Day 7, rule 2b's full run is the lead's
  **integrated full run per wave on a frozen snapshot** (the product owner's decision Q1, 2026-11-22, logged as an amendment in
  the round log). No escalations. No bar error suspected; no bar file edited.
- The Day 7 bar items — **scenario G** (payroll: 36 per-employee values, 12 totals, 11 figures, G-J1, G-J2) and
  **scenario B** (approved hours to the ledger: 10 figures, the cost flow, disputed hours not provided) — match
  exactly, read from the bar YAML at run time, at engine, API and browser level (below).
- **Full gate run** (lead, through the suite lock): full Pytest **3637 passed**, 0 failed; full Vitest **43 files /
  886 passed**; full Playwright, all four viewports with axe, **1226 passed, 0 failed, 54 skipped** (skips by design:
  viewport-specific tests), exit 0 each. Pytest and Vitest ran on snapshot `d7snap-gate`; Playwright ran on the live
  tree, hashed before and after the run (unchanged).
  Evidence: `docs/test-evidence/day-07/gate-{pytest,vitest,playwright}.txt`, `run-info.json`, `axe-results.json`,
  `screenshots/`, and the wave runs in `waves/`.

## Bar match

What Day 7 asserts is fixed in the plan's "Exactly what Day 7 asserts" table. Every expected value is read from
`docs/financial-rules/bar/scenario-G.yaml` / `scenario-B.yaml` at run time; no test copies a bar figure.

| Bar item | Expected (YAML) | Result | Engine | API | Browser |
|---|---|---|---|---|---|
| G inputs and rule set | run PAYROLL-UK-2026-10 (MCUK), the 3 employees' salary, overtime hours, allowance and post-tax deduction; the illustrative rules (divisor, multiplier, 5 rates, 3 thresholds, HALF_UP per component, chaining) | seeded rule set `UK-ILLUSTRATIVE-2026` = YAML; run created from the YAML inputs | `test_d7_bar_g.py`, `test_seed_day7.py` | `test_api_d7_bar.py` | spec 23 |
| G per employee | 12 keys × 3 employees = 36 values, incl. the exact-half pension (EMP-UK-0103 £125.875 → £125.88) and the chained tax on the rounded pension (£268.82) | equal | same | same | spec 23 (`pr-<EMP>-<key>`) |
| G totals | gross £11,665.96; overtime £640.96; allowances £650.00; employee pension £583.30; income tax £1,588.03; employee NIC £681.76; other deductions £150.00; **net pay £8,662.87**; employer NIC £1,562.39; employer pension £933.28; **employer cost £14,161.63** (12 keys) | equal | same | same | spec 23 (`pr-total-<key>`) |
| G figures | total employee deductions £3,003.09; **PAYE/NIC payable at 31 Oct £3,832.18** (2210); **pension payable at 31 Oct £1,516.58** (2220); **net wages payable after payment £0.00** (2230) (11 keys) | equal, from the ledger | same | same | spec 23 (`pr-figure-<key>`) |
| G-J1 (2026-10-31, Posted) | Dr 6000 £10,375.00, 6010 £640.96, 6020 £650.00, 6100 £1,562.39, 6110 £933.28 / Cr 2210 £3,832.18, 2220 £1,516.58, 1190 £150.00, 2230 £8,662.87; GBP @ 1.0000; **dimensions empty** | equal line by line, order included; source `payroll`, posted by the run's approval; approver (richard.ashworth) ≠ preparer (lauren.nicholls) | same | same | spec 23 (preview and posted) |
| G-J2 | Dr 2230 / Cr 1010 £8,662.87, BT-1007 | **shared e2e DB:** Day 4's L5 adopted (equal line by line incl. `bank_ref` BT-1007, reference = run id), never re-posted; second net pay refused 409 `net_pay_journal_exists`; exactly one posted net-pay journal before and after. **Isolated DB:** the run posts G-J2 itself, equal to the YAML | `test_d7_bar_g.py` (both paths) | `test_api_d7_bar.py` | spec 23 (adoption) |
| G scope warning | `inputs.scope_warning` | verbatim on every payroll screen with a figure and on run, payslip and employee-pay responses | — | same | specs 23, 24 |
| B hours and figures | submitted 160.0 h (£10,000.00, not posted), **approved 140.0 h payable £8,750.00**, disputed 20.0 h (£1,250.00, not posted), **LCT subcontractor cost £8,750.00**, paid £8,750.00, contractor balance £0.00, status "partially approved; 20.00 h disputed" | equal | `test_d7_bar_b.py` | `test_api_d7_bar.py` | spec 23 (`wf-b-<key>`) |
| B cost flow | timesheet → SB-UK-2026-0457 → B-J1 (Dr 5200 LCT / Cr 2100 CON-UK-OKAFOR £8,750.00) → LCT actual cost line → PAY-UK-3312 → B-J2 (BT-1008) | every link present and followed; reconciliation approved value = self-bill = B-J1 5200 = LCT actual = paid; **journals referencing the timesheet unchanged** by Day 7 | same | same | spec 23 |
| B disputed hours | no journal, payable, accrual or payment for the 20 h | Σ 5200/2100 for the contractor = approved value only; no 2150 entry; shown as a contingent liability, disclosed and not provided (IAS 37.86) with the dispute reason | same | same | spec 23 (ledger read over the API, P7 r2) |

Day 7 posts exactly one MCUK October journal in the shared e2e DB (G-J1); L5 is linked, not re-posted. The non-bar
demonstrations (an expense claim entered and manager-approved on a 390 px phone, finance approval, a reimbursement
from BA-UK-GBP-02 / 1011, a requisition converted to a draft PO) post only two MCUK **November** journals on project
MRD. Spec 24 asserts October balances, MIEG, MCUK 1010 and BTH unchanged, and no future period opened. E-J1 stays
Proposed.

### Lead decisions and the product owner's decisions
- **D1 — G in the shared database.** Day 4 posted L5 as a stand-in for G-J2. The Day 7 run posts G-J1 at approval
  and **adopts** L5 under strict rules (any difference → 409 `net_pay_journal_mismatch`); it never posts a second
  net-pay journal. Isolated databases prove the full lifecycle by posting G-J2 through the run.
- **Q2 / D2 — population.** 250 employees are seeded (MCUK 150, MIEG 62, MPME 38). **Only EMP-UK-0012, EMP-UK-0047
  and EMP-UK-0103 are on the processed October MCUK payroll** (pay group `UK-MONTHLY-DEMO`); the other 247 are
  labelled "not processed in the demo", because any further October MCUK payroll journal would change scenario H.
- **Q3 — procurement** = employee purchase requisitions converted into Day 3 draft POs; contractor POs are out of scope.
- **Q4 / D3 — cost allocation** is a memo, not posted; no journal is added to H's October.
- **D4 — non-bar demos** go to MCUK November, project MRD, bank BA-UK-GBP-02 (1011).
- **Volumes:** PART 4.1's 1,500 expense claims and 3,000 timesheets are not seeded on Day 7; Day 10 loads them as a
  separate dataset (B7-L-1).
- **Q1 — test load:** one integrated full Pytest + Vitest per wave by the lead on a frozen snapshot through the suite
  lock is rule-2b evidence for every piece in the wave.

## Acceptance: workforce activity flows into the financial records (AC11)
From a payroll run to G-J1 and its net-pay journal and back (journal detail shows its source run); from an expense
claim to its journal and the project actual lines; from a timesheet to B-J1/B-J2 and the LCT actual cost line; 2210,
2220, 2230, 2240 and 1190 balances reconcile to their workforce sub-ledgers with the difference shown (0 for the bar
data). Asserted at engine, API and browser level (specs 23 and 24).

## What was built
- **P1 Schema** — migration `0007_day7_workforce_finance` (down_revision `0006_day6_project_finance`): 17 tables,
  `purchase_orders.requisition_id`, journal sources `payroll`, `expense_claim`, `expense_reimbursement` (series PY, EX),
  counterparty type `employee`, 86 triggers (268 at head; 4 on the ledger tables for the 2240 employee rule). Upgrade
  from a populated 0006 DB keeps every row and trigger; downgrade restores 0006 and refuses when Day 7 rows exist.
- **P2 Payroll engine** (`engines/payroll`) — calculator (pure, `Decimal`, one HALF_UP per component, chaining),
  runs (create, inputs, calculate, submit, approve → G-J1, reject, pay, adopt), journals, loans, memo allocation,
  liabilities.
- **P3 Expenses, requisitions, cost flow** — claims (policy limits, mileage, manager and finance approval → Dr expense
  / Cr 2240), reimbursement batches (Dr 2240 / Cr bank), 2240 balances; requisitions → Day 3 draft PO; read-only
  timesheet cost flow.
- **P4 Seed `day07.1`** — 74 permissions (+13), 326 grants, 4 accounts (2240, 6200, 6210, 6220), 250 employees,
  478 salary rows, 87 pay elements, 1 loan (EMP-UK-0047, brought forward = H opening 1190), 250 allocation sets,
  rule set, 18 illustrative expense categories, 34 users linked to employees. Data quality 32 PASS / 0 FAIL / 28 N/A.
- **P5 API** — 47 routes (`API_SPECIFICATION.md` §22-24), incl. `GET /employees/me` and `scope_warning` on employee
  responses with pay; approvals queue gains payroll runs, both claim stages, reimbursement batches and requisitions.
- **P6 UI Payroll** — runs, run detail (payslips, journal preview, net-pay step with adoption), employees, rules,
  allocation memo, liabilities and loans, workforce overview, **My pay** (own record and payslips via
  `/employees/me`); sections filtered by permission; scope warning verbatim.
- **P6b UI Expenses, requisitions, cost flow** — claims, claim form (usable at 390 px), approvals, reimbursement
  batches, balances; Procurement requisitions tab; timesheet "Show cost flow".
- **P7 E2E** — spec 23 (G and B journey), spec 24 (expenses and requisition walk; Day 7 screens at 4 viewports with
  axe, states, permissions, keyboard, touch targets); spec 06 navigation update.
- **P8 Docs** — database design §13, data dictionary (0 differences vs a temp DB at head: 86 tables, 1,113 columns,
  268 triggers), ERD, API specification §22-24 (0 differences vs openapi.json), demo data specification (P4), Video 7
  script (not recorded), enterprise comparison `docs/enterprise/day-07-workforce-finance-comparison.md` (Workday and
  SAP SuccessFactors; 24 sourced statements, 3 unsourced and flagged).
- **Lead** — KNOWN_LIMITATIONS (payroll; expenses, requisitions and cost flow), FINANCIAL_RULES (Day 7 rules),
  ARCHITECTURE, TEST_STRATEGY, README, CHANGELOG.

## Day 1-6 files changed by Day 7 pieces (recorded in the round log)
Backend: `api/approvals.py`, `api/timesheets.py`, `services/{approvals,gl,timesheets}.py`,
`schemas/{approvals,contractors,gl}.py`, `main.py`, `models/{ledger,procurement,checks,__init__}.py`,
`engines/ledger/{service,subledger,validation}.py`, `engines/ap/purchase_orders.py` (keyword-only `requisition_id`),
`permissions/codes.py`, `demo_data/{gl_reference,seed,validation,validation_day3,__init__}.py`. Frontend: `App.tsx`,
`navigation.ts`, `approvalsCommon.ts`, `glCommon.ts`, `types/gl.ts`, `documents/documentCommon.ts`,
`ProcurementLayout.tsx` (Requisitions tab), `TimesheetsPages.tsx` (cost-flow section). Tests: `api_factories.py`,
`bar_journeys.py`, `test_api_contract.py` and `test_docs_openapi.py` (`DAY7_ROUTES`), `AppShell.test.tsx`,
`day3.test.tsx`, e2e spec 06 and support files (`global-setup.ts`, `scenarios.ts`, `paths.ts`, and `d6.ts`, whose
`requireDaySixState` now also requires BTH's approved take-on and forecast); plus the expected pin updates (migration head, trigger count, seed
version, permissions, grants, accounts) in the Day 1-6 seed, schema, migration and data-quality tests.

## Test results (actual runs)

| Suite | Result | Run |
|---|---|---|
| Pytest (full, `-n 3`) | **3637 passed**, 0 failed, 12 warnings (38 min 50 s), exit 0 | gate, snapshot `d7snap-gate`, 2026-11-28 15:57-16:35; `gate-pytest.txt` |
| Vitest (full, `--maxWorkers=3`) | **43 files / 886 passed**, exit 0 | gate, snapshot `d7snap-gate`, 2026-11-28 16:35-16:37; `gate-vitest.txt` |
| Playwright (full, Edge 158, 4 projects, axe) | **1226 passed, 0 failed, 54 skipped, 0 flaky** (1 h 3 min), exit 0: desktop-1920 315/0/5, laptop-1440 302/0/18, tablet-768 302/0/18, mobile-390 307/0/13 | gate, live tree (code hash unchanged before/after), 2026-11-28 18:03-19:06; `gate-playwright.txt`, `run-info.json` (run_status passed), `axe-results.json`, 431 screenshots |
| Wave runs | W2 and W4: full Pytest 3637 passed and Vitest 886 passed each | `waves/w2-*.txt`, `waves/w4-*.txt` |

## Gauntlet summary

| Piece | Rounds | Stop | Notes |
|---|---|---|---|
| P1 Schema, models, ledger sources, permission codes | 2 | Rule 2 | r1: test_d7_schema failed (UNIQUE account name) once P4 seeded 2240/6200 → get-or-create |
| P2 Payroll engine | 1 | Rule 2 | |
| P3 Expenses, requisitions, cost flow engines | 1 | Rule 2 | |
| P4 Seed and data quality | 1 | Rule 2 | |
| P5 Day 7 API | 2 | Rule 2 | r2 opened by the lead from P6's rounds: `GET /employees/me`, `scope_warning` on employee responses |
| P6 Frontend Payroll | 3 | Rule 2 | r1: no self-service path for an employee (lead upgraded to blocking); r2: My pay without the scope warning (AC14); r3: My pay via /employees/me with the warning |
| P6b Frontend Expenses, requisitions, cost flow | 2 | Rule 2 | r1: claim form unusable for an EMPLOYEE (/projects 403) |
| P7 E2E | 5 | Rule 2 | r1: disputed-hours ledger not read independently; 403 checks that a 500 would pass; r2: project actual-cost line not read on screen; r3: rule-set screen (`'5%'` also matched 15 %); r4: run details and employee cost centre read over the API only; r5: no blocking finding |
| P8 Reference docs | 2 | Rule 2 | r1: a Workday statement worded beyond its source (lead upgraded to blocking); all 24 sources re-checked |

Upgrades by the lead (reasons in the round log): P6 r1 self-service (AC1/AC12), P5/P6 non-working My pay lookup,
P8 r1 vendor wording (PART 8 honesty). No downgrades of a blocking finding.

## Process notes
- Builders ran targeted tests; the lead ran one integrated full Pytest + Vitest per wave on a frozen snapshot (W2,
  W4, gate) through `run_locked_d6.py` (the product owner's Q1). This removed the full-run queue that cost Day 5 and Day 6 hours.
- The e2e builder session ended on 24 Nov on the account spend limit and resumed on 28 Nov from its saved state.
- The SAP PDFs (S2, S5, S6, S9, S11, S12) in the enterprise comparison were re-read as raw text by the P8 builder in
  round 2; the round-2 critic could not fetch them (help.sap.com blocked automated access): **builder-checked only**.
- A P8 critic created a stray `C:\c\...` folder; this session's part was deleted; one leftover file from an earlier
  session remains for the product owner to delete by hand.
- P7 rounds 2-5 were reviewed statically by their critics; the gate's full four-viewport Playwright run on the final
  tree is their Playwright evidence. P7 r2-r5 changed only e2e files, which neither Pytest nor Vitest reads, so the
  gate Pytest/Vitest on `d7snap-gate` (taken after P7 r1) stand for them. The gate Playwright run was started twice
  before the final tree (after P7 r2 and r3) and stopped each time at test 64 / 73 when a critic opened a new round;
  each time the lead checked that no process, port or lock was left behind.
- Lead ruling (P7 r5): bar inputs that the UI never displays (labels and notes such as `liabilities_note`, the prose
  rule descriptions, the B approver role text and `approval_date`) need no screen check; HALF_UP per component and
  tax chaining are proven at browser level by the 36 per-employee values.
- A Day 8 stage lead is planning in parallel; its `docs/architecture/day-08-plan.md` is not part of this commit.

## Open for the product owner
- **Video 7** script is written, not recorded.
- **Payroll scope:** illustrative rules only (scope warning on every figure screen); 247 of 250 employees not
  processed; MIEG/MPME pay is master data shown without a warning (B7-P5-5); no pro-rating (B7-P2-5); no payroll
  reversal, liability settlement, holiday pay, RTI/HMRC filing, multi-currency expenses or receipt images
  (`KNOWN_LIMITATIONS.md`).
- Backlog `day-07-backlog.md`: non-blocking items from every piece (e.g. pay date in a closed period not checked at
  approval B7-P2-1; an expense claim can be dated into an open MCUK October B7-P3-1/B7-P5-1; the restricted payroll
  run page has no heading B7-P6-4).
- `docs/test-evidence/day-05/` (untracked) and the root `LICENSE` (the product owner's MIT choice) are not in the Day 7 commit.
- Carried from earlier days: Videos 2-6 vendor comparisons, Rust/Cargo for Day 10, scrypt work factor.
