# Video 9: Controls

Series: Building a Finance Department in 10 Days. Source brief: `MASTER_BUILD_PROMPT.md` PART 10.12 (Video 9: permissions, approval, audit logs, control tests, reconciliations, period close; explain why a finance system must demonstrate what happened and who approved it) and PART 9 Day 9 (demonstrate a blocked close and successful closure after outstanding controls are resolved; enterprise comparison ServiceNow GRC and Diligent), the frozen bar scenario H (the close: `inputs.close_controls`, `inputs.close_sequence`, `expected.close_attempts`, journal H-J5, the closing trial balance and `expected.figures`; `docs/financial-rules/bar/scenario-H.yaml` and `scenario-H.md`, v2) with `scenario-E.yaml` (E-J1), `scenario-D.yaml` (D-J2) and `CONVENTIONS.md` sections 2, 6 and 9, and `docs/architecture/day-09-plan.md` (Q8 default: recorded from the isolated close database).
Target length: 150 seconds (inside the 90 to 150 second target). Language: British English. Everything on screen is real and synthetic: the companies, users and journals are fictional demonstration data.

**Status: script only. Not yet recorded.** No footage, screenshot or terminal capture exists for this video. Videos are recorded at the end of the build, so every shot below is "Not recorded". Screen routes and test ids were read from `frontend/src/features/audit/` and the plan's frontend contract while the Day 9 frontend pieces were still being reviewed; re-check them against the working tree before recording.

**Where this video is recorded (Q8 default).** From an isolated **close database**, not the seed-only demonstration database (which has no posted journal) and not the shared end-to-end database (in which the close is the very last Playwright step). `scripts/build_close_world_db.py` walks the frozen bar through the application's own routes to H's `before_attempt_1` state: the 23 posted October journals, E-J1 proposed and not approved, H-J5 not yet created, FY2026/27 P01 open. It also imports the EUR statement of `BA-UK-EUR-01` through the existing bank statement import (opening balance read from the ledger, one synthetic row for the K-J2 receipt, closing balance and date read from the bar YAML) and seeds the control register. October is **not** closed, so the blocked attempt, the two fixes and the passing attempt can be shown live. Build it with `backend\.venv\Scripts\python scripts\build_close_world_db.py --out <path> --serve-port <free port>` (the script's own example is 8103; never use 8100 to 8102, 8765 or 8795, and start the web app against that API). The script refuses to write `data\db\nsimbe.sqlite3`. With `--closed` it also runs the whole close, which is **not** used for the recording (the video does the close live). That script is Day 9 piece P2's; at the time of writing it exists in `scripts/` but has not been run for this video.

Truthfulness rules for this video (PART 8 and 10.3):

- Terminal shots: type the exact command and show its real output. Never paste, retype or edit output.
- **Every bar figure on screen or spoken equals the bar exactly**: read it off the live screen and check it against section 9; never round it and never invent one. The figures come from `scenario-H.yaml`, `scenario-E.yaml` and `scenario-D.yaml`; section 9 names the YAML key of each.
- **The controls are evaluated live.** Say "evaluated against the ledger when you ask", never "checked overnight" or "stored as passed". A control result stores only the values measured by that evaluation.
- **Say who did what.** Every approval is by someone other than the preparer, and the close itself is recorded with who and when: show the actors' names on screen. Do not imply the system prevents all misuse: it prevents what the database, API and engine enforce.
- **The audit log is insert-only, not tamper-proof.** Do not call it immutable or tamper-evident: there is no hash chain.
- **Approval thresholds are synthetic** (demonstration bands; the matrix is read-only and changes by migration or seed). If the matrix is shown, say so.
- **Compliance deadlines are illustrative, not legal advice.** If the calendar is shown, say so.
- **A backup is called recoverable only after a verified restore.** If backups are shown at all, show a `Not yet verified` backup and a `Recoverable` one only after the verify; restoring the live database is a command-line script and is not demonstrated.
- Do not show or imply what is not built (section 12). Never show the demo password.
- The only journals posted during the recording are E-J1 (approved and posted through the existing revaluation route) and H-J5 (the suspense clearance through Day 4's route). **The close itself posts nothing.**

## 1. Title

Video 9: Controls. Who did what, and who approved it?
On-screen title card: "Building a Finance Department in 10 Days. Day 9: Audit, controls and period close". The app's "Synthetic demonstration data" band is visible on every application shot.

## 2. Opening hook (0 to 10 s)

> "Day nine. Month-end. The system will not let me close October while two thousand, four hundred pounds is sitting in suspense. Watch it say no, and say why."

Visual: title card for 2 s, then the blocked result (cut from shot 7).

## 3. Full narration (about 150 s)

**Opening hook (0 to 10 s)**

"Day nine. Month-end. The system will not let me close October while two thousand, four hundred pounds is sitting in suspense. Watch it say no, and say why."

**Business context (10 to 25 s)**

"A finance system has to show what happened and who approved it. Closing a month is the moment that matters: after it, October's numbers must not move. So the close is a set of controls, and every one of them is evaluated against the ledger at the moment you ask."

**Engineering explanation (25 to 60 s)**

"There are nine close controls. Each one is a rule with an owner: every journal balances, the bank agrees, the sub-ledgers agree to their control accounts, the revaluation is posted, the suspense account is clear, the trial balance balances. The result stores only what was measured, never a balance. Approvals are separated three times, in the engine, in the API and in the database: the person who prepared something cannot approve it. And once a period is closed, the database itself refuses a ledger entry dated inside it. The audit log is insert-only: nobody updates or deletes a row. It is a trail, not a hash chain."

**Working application (60 to 105 s)**

"Attempt one. Blocked, by two controls: the foreign exchange revaluation is still only proposed, and the suspense account holds the two thousand, four hundred pounds. The other seven pass. Fix one: the revaluation was prepared by Harriet Lowe. Harriet tries to approve it: refused, segregation of duties. Alison Crowther approves it, and it posts, unchanged. Fix two: James Holloway prepares the suspense clearance, debit suspense, credit the deposit account, for two thousand, four hundred pounds; Richard Ashworth approves. Attempt two. All nine pass. October is closed, with who and when. Now try to post a journal dated in October: rejected, nothing saved. And the statements have not moved: profit for the period, two hundred and three thousand, six hundred and eighty-six pounds and ninety-two pence."

**Unlimited-budget alternative (105 to 130 s)**

"With an unlimited budget: ServiceNow's governance, risk and compliance applications, or Diligent. [Sourced statements only, from `docs/enterprise/day-09-grc-comparison.md`: ServiceNow's documentation says its Policy and Compliance Management defines control tests and expected results (S1); Diligent's help site says issue owners record management responses and action plans, and auditors retest before closing an issue (D2). A financial period close workflow was not found in the sources read for either vendor. Say nothing unsourced: the comparison file lists what to leave out.]"

**Conclusion (130 to 150 s)**

"Today: the controls, the blocked close, approvals by a second person, the audit log and a closed October that rejects new entries. Not built: a year-end close, editing roles, restoring a live database from the app. [At time of writing N backend tests pass: re-read from a fresh run, see `VIDEO_EVIDENCE_REGISTER.md`.]"

Word-count note: the working-application paragraph is the densest (about 150 words for 45 seconds). Rehearse it with a timer. If the video runs over 150 s cut in this order: (1) the alternative section; (2) the audit-log sentences of the engineering section; (3) the "statements have not moved" sentence. Keep "evaluated against the ledger when you ask", "who and when", "refused, segregation of duties", "not tamper-proof" and the blocked-by-two-controls beat: they carry the message.

## 4. Shot list

All paths are relative to the repository root. The database is the isolated close database served by `scripts/build_close_world_db.py` (section 5). Routes are those of the Audit and Controls module (`frontend/src/features/audit/auditCommon.ts`); "link" targets are where the control card sends the user. **Every shot: Not recorded.**

| # | Time | Section | Shot | Grounding (code) | Evidence needed | Status |
|---|---|---|---|---|---|---|
| 1 | 0 to 2 s | Hook | Title card | Section 1 | None | Not recorded |
| 2 | 2 to 10 s | Hook | The blocked result, cut from shot 7 | Shot 7 | Footage of 7 | Not recorded |
| 3 | 10 to 25 s | Context | Explainer card: ledger -> nine controls evaluated live -> attempt stored -> period closed with who and when -> ledger entries refused; label "illustration" | `docs/architecture/day-09-plan.md` D3, D5, D6, D7 | Slide made for the video | Not recorded |
| 4 | 25 to 36 s | Engineering | Code: a close evaluates every close control and stores only the measured values; the blocked and passed outcomes | `backend/app/engines/close/period_close.py` (`evaluate_period_close`, `attempt_close`), `backend/app/engines/controls/status.py` | Screen recording, lines highlighted | Not recorded |
| 5 | 36 to 46 s | Engineering | Control register as data: the nine close controls (id, control, pass condition) in `/audit/controls`, test ids `close-control-<ID>-name` and `-condition` on the close page | Route `/audit/controls`; `GET /api/v1/controls`; `backend/app/demo_data/controls.py` | Screen recording; text against section 9 | Not recorded |
| 6 | 46 to 60 s | Engineering | Database: the closed-period ledger trigger, signer is not the tester, closer is not the owner, insert-only audit log | `backend/migrations/versions/0009_day9_audit_controls_close.py` (`trg_ledger_entries_period_open`, `trg_control_signoffs_signer_not_tester`, `ck_audit_findings_closer_not_owner`, `trg_audit_logs_no_update`, `trg_audit_logs_no_delete`) | Screen recording of migration lines | Not recorded |
| 7 | 60 to 68 s | Working app | `/audit/close`, October 2026 (MCUK): click "Attempt close", confirm the dialog naming the period; the result `blocked`, failing controls CC6 and CC8, the other seven passing, measured values per control (`close-attempt-1-result`, `close-attempt-1-failing`, `close-control-<ID>-status`, `-measured`) | Route `/audit/close`; `POST /api/v1/period-close/attempts`; `ClosePage.tsx` | Screen recording; figures against section 9 | Not recorded |
| 8 | 68 to 76 s | Working app | Control card CC6 "Open the FX revaluations" (`/treasury/revaluations`): the October revaluation `proposed`; sign in as `harriet.lowe` and try to approve E-J1: 403 `segregation_of_duties` | Route `/treasury/revaluations`; `POST /api/v1/fx-revaluations/{id}/approve`; `backend/app/engines/fx/revaluation.py` | Screen recording of the refusal | Not recorded |
| 9 | 76 to 84 s | Working app | Sign in as `alison.crowther`: approve E-J1; the journal posts; every line as in the bar | same route | Screen recording; E-J1 totals against section 9 | Not recorded |
| 10 | 84 to 92 s | Working app | Control card CC8 "Open the suspense register" (`/bank/suspense`): the BT-1004 item; `james.holloway` prepares the clearance (Dr 2900 / Cr 1210), `richard.ashworth` approves; the item is cleared | Route `/bank/suspense`; `POST /api/v1/suspense-items/{id}/clearance`, `.../clearance/approve`; `backend/app/engines/banking/suspense.py` | Screen recording; H-J5 lines against section 9 | Not recorded |
| 11 | 92 to 98 s | Working app | `/audit/close` again: "Attempt close" a second time; all nine controls pass; the banner "Closed" with who and when; the attempt history shows attempt 1 blocked and attempt 2 passed (`close-attempt-2-result`, `close-period-status`) | Route `/audit/close`; `GET /api/v1/period-close` | Screen recording | Not recorded |
| 12 | 98 to 103 s | Working app | A manual journal dated in October: save, submit or post is rejected with the period-closed message; nothing saved | Route `/gl/journals/new`; Day 2 `period_closed` validation; `backend/app/engines/ledger/service.py` | Screen recording; message read off the screen | Not recorded |
| 13 | 103 to 105 s | Working app | The trial balance and profit and loss for October after the close: unchanged (profit for the period, total Dr = Cr) | Routes `/reports/trial-balance`, `/reports/profit-and-loss` | Screen recording; figures against section 9 | Not recorded |
| 14 | 105 to 130 s | Alternative | Slide: sourced statements only | `docs/enterprise/day-09-grc-comparison.md` | Slide, only if sourced | Not recorded |
| 15 | 130 to 150 s | Closing | Audit trail for the period (`/audit/log`, `trail-row-<n>`: the close attempts and who), test summary and closing text | Route `/audit/log`; `GET /api/v1/audit-trail`; evidence checklist, section 13 | Real terminal output or `docs/test-evidence/day-09/` | Not recorded |

## 5. Screen recording instructions

- 1920x1080, Microsoft Edge, zoom 100 percent. Terminal: PowerShell, large font, working directory the repository root.
- Build the database first, in a throw-away location, and serve it: `backend\.venv\Scripts\python scripts\build_close_world_db.py --out <path> --serve-port <free port>` (it builds, then starts the API only when the file is complete; start the web app against that API). Do not use `data\db\nsimbe.sqlite3`.
- Log in as the plan's demonstration actors: `richard.ashworth` (Financial Controller: attempts the close, approves H-J5), `harriet.lowe` (prepared E-J1: shown refused), `alison.crowther` (Financial Director: approves E-J1), `james.holloway` (Financial Manager: prepares H-J5) and, if the trail is shown, `samuel.fenwick` (Auditor: reads the log). Set the demo password through `NSIMBE_E2E_PASSWORD`; do not show it.
- Company and period: MCUK, October 2026 (FY2026/27 P01, 1 to 31 October 2026).
- Read the numbers the application shows off the screen. The close response carries the labels "A control result stores only the measured values of that evaluation; every balance is read from the ledger when asked." and "The close posts no journal."; if the page shows them, do not crop them out, and if it does not, say the sentences in the narration instead.
- The video posts exactly two journals (E-J1 and H-J5) through the existing routes. Do not post anything else. After the close, only the refused October journal is attempted (nothing is saved).

## 6. Code footage

Show each file 4 to 6 seconds with the relevant lines highlighted.

| Shot | File | What to highlight |
|---|---|---|
| 4 | `backend/app/engines/close/period_close.py` | `evaluate_period_close`; `attempt_close`: blocked leaves the period open, passed closes it and writes the sign-off |
| 4 | `backend/app/engines/controls/status.py` | `evaluate_control_status`: a result carries `measured`, not a stored pass flag |
| 6 | `backend/migrations/versions/0009_day9_audit_controls_close.py` | `trg_ledger_entries_period_open` and its opening-balance waiver; `trg_control_signoffs_signer_not_tester`; `trg_audit_logs_no_update` and `trg_audit_logs_no_delete` (search for `trg_audit_logs_no_`) |
| optional | `backend/app/engines/access/approval_matrix.py` | `validate_approval`: the band, the roles, `approval_limit_exceeded` (say "synthetic thresholds") |
| optional | `backend/app/engines/audit/log.py` | `record_audit_event` |

## 7. Database footage

- The Day 9 ERD from `docs/database/erd.md` (Diagram 18), 4 seconds. Point at `period_close_attempts`, `control_tests` and `period_close_signoffs`, and at the absence of any balance column.
- `docs/database/data-dictionary.md`: the `period_close_attempts` and `control_tests` sections and "Day 9 triggers: audit, controls and close" (59 triggers).
- Optional terminal: `cd backend; .venv\Scripts\alembic current` against a temporary database (expected `0009_day9_audit_controls_close (head)`), real output only.

## 8. Working demonstration (script for shots 7 to 13)

1. **Attempt 1.** On the close database, `richard.ashworth` opens `/audit/close` for October 2026 and attempts the close; the result is `blocked` by CC6 and CC8; the other seven pass; each card shows what was measured.
2. **Fix one: E-J1.** The revaluation is proposed (CC6). `harriet.lowe`, who prepared it, is refused (403 `segregation_of_duties`); `alison.crowther` approves it and it posts unchanged.
3. **Fix two: H-J5.** The suspense item BT-1004 (CC8). `james.holloway` prepares the clearance, `richard.ashworth` approves it; it posts Dr 2900 / Cr 1210 and the item is cleared.
4. **Attempt 2.** All nine controls pass; the period is `Closed` with who and when; the history shows both attempts.
5. **After the close.** A journal dated in October is rejected and nothing is saved; the trial balance and the profit and loss are unchanged.

Figures on screen come from the live app and the bar, not from this file.

## 9. Technical explanation and figures

Every bar figure, with the bar field it comes from. **H** = `scenario-H.yaml`, **E** = `scenario-E.yaml`, **D** = `scenario-D.yaml`. A checker script compares each value in this table with the YAML.

| Figure (synthetic) | Value | Spoken as | Bar source (YAML key) |
|---|---|---|---|
| Close attempt 1 | Blocked by CC6 and CC8 | "blocked, by two controls" | H `expected.close_attempts.attempt_1` and `expected.figures` "Close attempt 1" |
| Close attempt 2 | Passed; period Closed | "all nine pass", "closed" | H `expected.close_attempts.attempt_2` and `expected.figures` "Close attempt 2" |
| Suspense balance (CC8), Cr 2900, and H-J5 amount | £2,400.00 | "two thousand, four hundred pounds" | D `expected.journals` D-J2 line 2 `functional_amount_minor` 240000; H `expected.journals` H-J5 lines 1 and 2 `functional_amount_minor` 240000 |
| E-J1 total (Dr = Cr), on screen | £6,005.55 | on screen | E `expected.journals` E-J1 `totals` 600555 |
| E-J1 rate, on screen | 0.8725 | on screen | E `expected.journals` E-J1 lines 1 and 3 `rate` |
| EUR statement closing balance (CC3), on screen | €750,000.00 | on screen | H `inputs.eur_bank_statement_closing_eur_minor` 75000000 |
| Profit for the period | £203,686.92 | "two hundred and three thousand, six hundred and eighty-six pounds and ninety-two pence" | H `expected.figures` "Profit for the period" |
| Closing trial balance total Dr = Cr, on screen | £4,287,854.66 | on screen | H `expected.figures` "Closing TB total Dr = Cr" |

The nine close controls (id, control, pass condition) are quoted on screen from the app (`close-control-<ID>-name`, `-condition`) and equal `inputs.close_controls` of H exactly; this file does not restate them.

- **Why the close is blocked by exactly CC6 and CC8.** In H's `before_attempt_1` state E-J1 is proposed (so the October revaluation is not posted) and the suspense item BT-1004 has not been cleared (so 2900 holds D-J2's credit). The other seven controls hold on that state; the Day 9 tests prove it against the YAML at run time.
- **What "evaluated against the ledger when you ask" means.** `evaluate_period_close` runs each close control now. Nothing a control stored earlier is read as a pass; an attempt stores the values measured by that evaluation as evidence, and the screen for an old attempt shows those stored values, labelled as that attempt's.
- **Three layers of separation.** Preparer is not approver in the engine (403 `segregation_of_duties`), in the API, and where one table can say it, in the database (a trigger or CHECK). A period cannot be reopened by the user who closed it.
- **After the close.** The engines refuse a journal dated in a closed period (409 `period_not_open`, Day 2's 422 `period_closed`), and the database refuses a direct ledger insert into a non-open period.
- **Limits to state if asked:** no year-end close; no role editing; approval thresholds synthetic and read-only; compliance deadlines illustrative, not legal advice; the audit log is insert-only but not tamper-proof; a backup is recoverable only after a verified restore and the live restore is a command-line script; demonstration scale; every figure synthetic.

## 10. Enterprise alternative

Comparison required by PART 9 Day 9: ServiceNow GRC and Diligent. No prices. The full comparison, with every source URL and retrieval date and every unsourced claim flagged, is `docs/enterprise/day-09-grc-comparison.md`. Only statements marked there with a source id may be shown; anything marked "unsourced - verify before use" must be sourced from the vendor's own page or cut. ServiceNow's marketing pages were not reachable when the comparison was written (HTTP 403), so the ServiceNow side rests on three documentation pages; re-read a page before showing a statement from it, and re-fetch it when recording. No logos or screenshots without checking the vendors' usage terms.

Closing line: the core is what carries over: controls evaluated against the live ledger, a close that says no and says why, a second person for every approval, and a log of who did what.

## 11. Closing (130 to 150 s)

Narration as in section 3. Final on-screen text: "Day 9 complete: controls, period close, audit log, findings, approval matrix, backup. Not built yet: year-end close, role editing." Then: "Day 10: Launch".

## 12. Required completed features

Required by PART 10.12 and PART 9 Day 9, all from the real system (status in `VIDEO_EVIDENCE_REGISTER.md`): permissions; approval (approver differs from preparer; the approval matrix); audit logs; control tests; reconciliations (CC2 and CC3, the Day 4 reconciliation sign-off and the EUR statement agreement as close controls); period close (a blocked attempt, the fixes, a passed attempt, the closed period rejecting entries); an explanation of why a finance system must show what happened and who approved it; scenario H's close.

Not to be shown or implied: a year-end close, retained-earnings transfer, role editing, an editable approval matrix, multi-approver chains, a tamper-proof or hash-chained audit log, restoring the live database through the application, scheduled backups, legally binding compliance deadlines, any tax figure, a stored pass flag, any claim that ServiceNow or Diligent lacks a feature beyond "not found in the sources read", and any password, token or cookie.

## 13. Evidence checklist

Tick only after footage is shot from the real system. Nothing is ticked at the time of writing.

- [ ] `python scripts\build_close_world_db.py --out <path> --serve-port <port>` real output (database built, October not closed).
- [ ] `/audit/close` for October 2026: attempt 1 `blocked`, CC6 and CC8 failing, the other seven passing, measured values visible.
- [ ] E-J1: refused for its preparer (403 `segregation_of_duties`), approved by a different user, posted with its bar totals.
- [ ] H-J5: prepared and approved by two different users; the suspense item cleared.
- [ ] Attempt 2 passes; the period is Closed with who and when; both attempts in the history.
- [ ] An October journal rejected; the statements unchanged.
- [ ] Every figure on screen read against section 9 and the bar YAML; none rounded.
- [ ] Code shown: `period_close.py`, `status.py`, the migration triggers.
- [ ] ERD Diagram 18.
- [ ] Test summary from a real run, labelled "at time of writing".
- [ ] Enterprise slide: every line sourced from the pages in the comparison, or cut.
- [ ] No password, token or cookie visible.
