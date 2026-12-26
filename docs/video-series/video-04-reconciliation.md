# Video 4: Reconciliation

Series: Building a Finance Department in 10 Days. Source brief: `MASTER_BUILD_PROMPT.md` PART 10.7 and PART 9 Day 4, and the frozen bar scenarios D (bank reconciliation exception) and A (bank part: `BT-1005`) (`docs/financial-rules/bar/scenario-D.yaml`, `scenario-D.md`, `scenario-A.yaml`, v2) with `CONVENTIONS.md` sections 3 and 6.
Target length: 150 seconds (inside the 90 to 150 second target). Language: British English. Everything on screen is real and synthetic: the companies, the bank ("Synthetic Bank plc (demo)"), the masked account numbers (`SYN-****NNNN`), the statement file, the payers and payees and the users are fictional demonstration data. The statement is a CSV built from the bar's table, not an export from a real bank.

**Status: script only. Nothing has been recorded.** No footage, screenshot or terminal capture for this video exists yet, and no Day 4 browser run has been relied on. Every shot below is marked "Not recorded". Screen routes were checked against `frontend/src/app/App.tsx` and the tab labels against `frontend/src/features/bank/BankLayout.tsx`: they exist in code. Button and field wording quoted from the screens is from the source and must still be read off the live screen when recording. Backend behaviour, field names and error codes are taken from the code that exists now. Day 4 end-to-end evidence is produced by the lead's gate run (`docs/test-evidence/day-04/`); it is test evidence, not footage, and this script cites none of it.

Truthfulness rules for this video (PART 8.3 and 10.3):

- Terminal shots: type the exact command listed and show the real output of that command. Never paste, retype or edit output.
- **The ledger is not pre-built, and the video must not pretend it is.** The seed creates master data only (including the 15 synthetic bank accounts) and **no transactions**. The October ledger that scenario D reconciles is created through the application before the reconciliation starts: the opening-balance journal at 30 September 2026, the supplier payment, contractor payment and customer receipt of scenarios A, B and C, the manual journals for L1, L2, L3, L8 and L9, and a manual stand-in journal for the October net pay. Say so on screen (a caption such as "October ledger posted earlier through the application") and do not show the stand-in as payroll: payroll does not exist until Day 7.
- Every figure comes from the bar YAML or from the live screen, never from memory: read the figures off the screen and check them against the YAML before narrating them. They are listed in section 9 with the YAML field they come from. State them as the bar's synthetic figures.
- Figures and dates are synthetic. Say "synthetic" or show the application's "Synthetic demonstration data" band.
- Do not show or imply anything that is not built (section 12): bank feeds or any file format other than CSV, editing the matching rules, foreign-currency bank reconciliation (a foreign-currency account can be imported and matched, but its adjustments are refused and its foreign-currency entries block sign-off; revaluation is Day 5), the clearing of the suspense item to its true account (the bar's H-J5, Day 9), re-opening a signed-off reconciliation, payroll (Day 7), and any claim that money moved at a bank: the application records and reconciles, it sends nothing.
- Do not say the application "talks to the bank". It reads a file the user supplies.
- Never show the demo password. Set it off camera, or set it on camera with the characters hidden.

## 1. Title

Video 4: Reconciliation. Does the bank agree with the ledger, and who says so?
On-screen title card text: "Building a Finance Department in 10 Days. Day 4: Reconciliation". Footer on every shot of the application: the app's own "Synthetic demonstration data" band is visible.

## 2. Opening hook (0 to 10 s)

> "Day four: the bank statement says one million, six hundred and eleven thousand, three hundred and ninety-seven pounds and thirteen pence. The ledger says five thousand, one hundred and thirty pounds less. Where is the difference?"

Visual: title card for 2 s, then the reconciliation summary with the unadjusted difference (cut from shot 13), then the closed reconciliation with the difference at nil (cut from shot 19).

## 3. Full narration (about 150 s, about 400 words)

Read at a steady pace. Section timings follow PART 10.7. Figures in square brackets are read off the live screen and checked against the bar YAML before they are narrated.

**Opening hook (0 to 10 s)**

"Day four: the bank statement says [one million, six hundred and eleven thousand, three hundred and ninety-seven pounds and thirteen pence]. The ledger says [five thousand, one hundred and thirty] less. Where is the difference?"

**Business context (10 to 25 s)**

"Two records of the same cash, kept by two different parties. They should agree at month end, and when they do not, something is missing, late, wrong or duplicated. The job is to find every item, explain it, fix what is ours, and have someone else sign it off."

**Engineering explanation (25 to 60 s)**

"The statement is imported from a CSV with a saved column mapping. Before anything is saved, the preview shows every row, any row that repeats a bank transaction ID, and whether the opening balance plus the rows reaches the stated closing balance. The same file cannot be imported twice. Matching then applies six rules in a fixed order: duplicates out; a reference found in the statement matches automatically; the same amount and date with a different reference is only proposed, never matched, until a person gives a reason; fees; unidentified items go to suspense; what is left on our side is timing. Every item names the rule that raised it. While a reconciliation is open, its ledger figures are never typed in or stored: they are computed from the ledger on every read. Amounts are whole pence. No floating point. Sign-off needs a user other than the preparer and the submitter; it stores a snapshot of the figures, and once signed, database triggers refuse any change to the session, its matches, exceptions and adjustments."

**Working application (60 to 95 s)**

"Eleven rows imported; one is a duplicate, excluded. [Five] match on their own. Two have the right amount and date but the wrong reference: they are proposed, and the reconciler confirms each with a written reason. [Two] bank fees, [seventy pounds], and an unidentified receipt of [two thousand, four hundred] need journals. The reconciler prepares them, and a second person approves and posts them. One payment and one deposit are only timing differences. Now: bank [one million, six hundred and eleven thousand, three hundred and ninety-seven pounds thirteen], less the payment not yet presented, plus the deposit in transit, equals [one million, six hundred and eight thousand, five hundred and ninety-seven pounds thirteen]: exactly the adjusted ledger. Difference: nil. A different person signs off, and it is closed."

**Unlimited-budget alternative (95 to 120 s)**

"With an unlimited budget this would be a financial close and reconciliation platform, for example BlackLine. [unsourced — source or cut before recording: no description of BlackLine or of any treasury or banking platform is made here; see section 10.]"

**Conclusion (120 to 150 s)**

"What exists today: bank accounts, CSV import with preview and duplicate detection, matching with named rules, manual matching with reasons, exceptions, fee and suspense journals approved by a second person, a suspense register, sign-off by a user other than the preparer and submitter, which stores a snapshot and freezes the session, its matches, exceptions and adjustments, and balance sheet reconciliations. Not built yet: bank feeds, foreign-currency bank adjustments and revaluation, which is Day five. [At time of writing, N backend tests pass: re-read from a fresh run, see `VIDEO_EVIDENCE_REGISTER.md`.]"

Word-count check before recording: read the narration aloud with a timer. The whole journey does not fit in 35 seconds of screen if shown in full: use the cut-downs in section 4 (each step a few seconds, the proposals, the fee journal and the sign-off are the three that must stay). If it runs past 150 s, cut the engineering explanation first, and keep the duplicate exclusion, the two proposals with their reasons, the zero difference and the second person's sign-off, which are the four points that carry the control message.

## 4. Shot list

All paths are relative to the repository root `<repo>`. App URLs assume `scripts\dev.ps1` is running (web app `http://127.0.0.1:5173`, API `http://127.0.0.1:8000`). Screen routes are the real routes in `frontend/src/app/App.tsx` (verified in code, not yet seen running). "Evidence needed" says what must be captured from the real system. **Every shot: Not recorded.**

| # | Time | Section | Shot | Grounding (code or plan) | Evidence needed | Status |
|---|---|---|---|---|---|---|
| 1 | 0 to 2 s | Hook | Title card | Text from section 1 | None (text card) | Not recorded |
| 2 | 2 to 10 s | Hook | Split: the reconciliation summary with the unadjusted difference, and the closed reconciliation with a difference of nil | Cut from shots 13 and 19 | Footage from shots 13 and 19 | Not recorded |
| 3 | 10 to 20 s | Context | Explainer card: the bank's record and our ledger, the five kinds of difference (duplicate, wrong reference, fee, unidentified, timing) and the rules "an adjustment needs an approver other than its preparer" and "sign-off needs a user other than the preparer and the submitter" (in the demonstration `richard.ashworth` does both) | Drawn from scenario D; label it "illustration" | Slide made for the video | Not recorded |
| 4 | 20 to 25 s | Context | Bank accounts screen: `BA-UK-GBP-01`, Synthetic Bank plc (demo), masked number, GL account 1010, ledger balance | Route `/bank/accounts`; `GET /api/v1/bank-accounts`; seed `backend/app/demo_data/banking.py` | Screen recording; ledger balance read off the screen | Not recorded |
| 5 | 25 to 33 s | Engineering | Code: while open, the ledger side is computed on read, not stored (a closed session returns its snapshot) | `backend/app/engines/banking/sessions.py` `reconciliation_figures` (calls `account_balance` in `backend/app/engines/ledger/queries.py`; the closed session returns its snapshot) | Screen recording, lines highlighted | Not recorded |
| 6 | 33 to 41 s | Engineering | Code: the matching rules in their fixed order | `backend/app/engines/banking/matching.py` (`match_transactions`, `identify_breaks`, `normalise_reference`, the tie-break in `_pick`); `backend/app/engines/banking/statements.py` `identify_duplicates` (R0) | Screen recording | Not recorded |
| 7 | 41 to 49 s | Engineering | Code: nothing closes while anything blocks | `backend/app/engines/banking/close.py` `blocking_reasons` and `close_reconciliation` (snapshot, signer is neither preparer nor submitter) | Screen recording | Not recorded |
| 8 | 49 to 56 s | Engineering | Database: signed off means frozen | `backend/migrations/versions/0004_day4_banking_reconciliation.py`: `trg_rec_*_closed_*` triggers and the CHECKs `signoff_not_preparer`, `signoff_not_submitter`; `docs/database/data-dictionary.md` section "Day 4 triggers: banking and reconciliation" | Screen recording of the migration lines | Not recorded |
| 9 | 56 to 60 s | Engineering | Architecture and ERD: the Day 4 tables | `docs/database/erd.md` (Diagrams 4 and 5, rendered) | Rendered diagram on screen | Not recorded |
| 10 | 60 to 62 s | Working app | Terminal: fresh database, then the caption "October ledger posted earlier through the application" over the Ledger screen showing the 1010 lines | Command `.\scripts\reset-db.ps1` with `NSIMBE_DEMO_PASSWORD` already set; real output (head `0004_day4_banking_reconciliation`, seed counts including 15 bank accounts, ledger empty); the ledger is then filled off camera through the application as in section 5 | Real terminal output; Ledger screen `/gl/ledger` for account 1010 | Not recorded |
| 11 | 62 to 67 s | Working app | As `harriet.lowe` (Treasury Analyst, MCUK): Statements, Import: bank account `BA-UK-GBP-01`, the standard mapping, reference, period 2026-10-01 to 2026-10-31, opening balance, closing balance, the file; Preview shows 11 rows, the duplicate flagged and the balance sentence | `/bank/statements/import`; `POST /api/v1/bank-statements/preview` (`bank.statements.import`); closing balance and rows from `scenario-D.yaml` `inputs.statement` | Screen recording; figures read off the screen | Not recorded |
| 12 | 67 to 70 s | Working app | Import; then the same file again is refused ("already imported"); optional: an unbalanced file is refused | `POST /api/v1/bank-statements` (409 `statement_already_imported`, 422 `statement_unbalanced`) | Screen recording of the real refusal | Not recorded |
| 13 | 70 to 75 s | Working app | Start reconciliation: the workspace summary and the matching results: duplicate excluded, five auto-matched, two proposed, two fees, one unidentified, one unpresented, one in transit; ledger balance before adjustments and the unadjusted difference | `/bank/reconciliations/:id`; `POST /api/v1/reconciliations`; `GET /api/v1/reconciliations/{id}` `figures` | Screen recording; figures read off the screen | Not recorded |
| 14 | 75 to 80 s | Working app | The two proposals (S04 with L3, S10 with L7): confirm each with the reason from the YAML; then the rows read "Matched" | `POST /api/v1/reconciliations/{id}/exceptions/{exception_id}/confirm` (`bank.reconciliations.prepare`); reasons from `scenario-D.yaml` `inputs.manual_matches` | Screen recording | Not recorded |
| 15 | 80 to 85 s | Working app | The workspace lists what still blocks sign-off (the open fees and the unidentified item); the reconciler proposes the bank charges journal and the suspense journal; the journal lines are shown before they are prepared. To show the server's own refusal, call the submit endpoint in a terminal and show the real 409 `reconciliation_blocked` response | `signoffBlockers` in `frontend/src/features/bank/ReconciliationWorkspace.tsx`; `POST /api/v1/reconciliations/{id}/submit` (409 `reconciliation_blocked`, `detail.reasons`); `POST /api/v1/reconciliations/{id}/adjustments` | Screen recording of the blockers and the proposed lines; real terminal output of the 409 | Not recorded |
| 16 | 85 to 89 s | Working app | The preparer is not offered Approve; as `richard.ashworth` (Financial Controller) approve both: the journals post (Dr 6500 / Cr 1010 for the fees; Dr 1010 / Cr 2900 for the receipt), each line carrying its bank transaction ID | `allowed_actions`; `POST /api/v1/reconciliations/{id}/adjustments/{adjustment_id}/approve` (`bank.reconciliations.approve`); journals `BK-UK-2026-10-NNNN`, read the numbers off the screen; bar D-J1, D-J2 | Screen recording of the two users in turn | Not recorded |
| 17 | 89 to 92 s | Working app | Suspense register: the item for `BT-1004`, amount and age, status Open (not cleared in this video) | `/bank/suspense`; `GET /api/v1/suspense-items` | Screen recording | Not recorded |
| 18 | 92 to 95 s | Working app | The figures: adjusted ledger balance, reconciled bank balance, difference nil | `figures` on the workspace; bar `expected.figures` | Screen recording; figures read off the screen | Not recorded |
| 19 | 95 to 100 s | Working app | `harriet.lowe` submits; `richard.ashworth` signs off; status Closed, read-only, with who prepared and who signed off | `POST /api/v1/reconciliations/{id}/submit`, `/sign-off`; the signer is neither preparer nor submitter | Screen recording | Not recorded |
| 20 | 100 to 104 s | Working app | The GL ledger for account 1010 shows each matched line with its bank transaction ID, including `BT-1005` on the scenario A payment | `/gl/ledger`; `GET /api/v1/ledger` (`bank_ref`); scenario A `bank_reconciliation_bt_1005` | Screen recording | Not recorded |
| 21 | 104 to 120 s | Alternative | Slide: what an enterprise reconciliation suite typically adds | Section 10 (unsourced) | Slide made for the video, only if sourced | Not recorded |
| 22 | 120 to 150 s | Closing | Test summary (Pytest and Vitest, and Playwright if it has run) and the closing text | Evidence checklist, section 13 | Real terminal output or `docs/test-evidence/day-04/` | Not recorded |

## 5. Screen recording instructions

- Resolution 1920x1080, browser Microsoft Edge, zoom 100 percent, bookmarks and extensions hidden. Terminal: PowerShell, large font, about 100 columns, working directory the repository root, screen cleared before each command.
- Environment before recording (off camera): `.\scripts\setup.ps1` already run; the demo date is the default 2026-11-16 (`NSIMBE_DEMO_DATE` unset), so September 2026 and earlier are closed, October and November 2026 are open (the opening-balance journal needs the 30 September 2026 period closed and the reconciliation's adjustments need October open); `NSIMBE_DEMO_PASSWORD` set to a 12+ character value that is not displayed.
- Shot 10 recreates the database on camera. The ledger must be empty at that point, then **filled through the application** before shot 11, in this order, so the figures are the bar's: (1) the opening-balance journal at 2026-09-30 with the eleven rows of `scenario-H.yaml` `inputs.opening_trial_balance` (prepared by `richard.ashworth`, approved and posted by `alison.crowther`; API only, there is no screen for it); (2) the scenario A, B and C journeys (Day 3 flows) with the bar's dates, which post the payments `PAY-UK-3310` and `PAY-UK-3312` and the receipt for `INV-UK-1195`; (3) the manual journals with the lines of `scenario-H.yaml` `expected.journals` L1, L2, L3, L8 and L9, prepared by `james.holloway` and approved and posted by `richard.ashworth`; (4) a manual stand-in journal for the October net pay with exactly the lines of `scenario-G.yaml` G-J2, labelled as a stand-in until payroll (Day 7). The repository does this in `backend/tests/bar_journeys.py` and `frontend/tests/e2e/support/d4.ts`; reuse them or repeat the steps by hand. Do not run `npm run e2e` while recording: it uses its own ports and a temporary database.
- Build the statement CSV from `scenario-D.yaml` `inputs.statement` (11 rows; columns `Transaction ID`, `Date`, `Reference`, `Amount`; a header row; comma-delimited; ISO dates; signed amounts with two decimals), as `backend/tests/bank_world.py` `bar_csv_text` does. Enter the opening balance and the stated closing balance from the YAML. It is a synthetic file: say so.
- Start `.\scripts\dev.ps1` before shot 11 and wait until `http://127.0.0.1:8000/api/v1/health` responds.
- Two people are on camera: `harriet.lowe` (imports, matches, confirms, prepares and submits) and `richard.ashworth` (approves the adjustments and signs off); `alison.crowther` and `james.holloway` appear only in the set-up, off camera. Use separate browser profiles or private windows and pre-position the sign-ins so the switches are quick and visible. Sign-in shows the username only; crop or pause when typing the password.
- Enter the bar's identifiers and dates exactly as in the YAML (`BT-1001` to `BT-1010`, `PAY-UK-3301`, `PAY-UK-3302`, `PAY-UK-3315`, `INV-UK-1187`, `INV-UK-1179`). The application assigns the numbers it issues itself (session number `REC-UK-2026-NNNN`, journal numbers): read them off the screen.
- Type nothing from this file into a field before reading it against the bar.

## 6. Code footage

Show each file for 4 to 6 seconds with the relevant lines highlighted. Do not scroll quickly.

| Shot | File | What to highlight |
|---|---|---|
| 5 | `backend/app/engines/banking/sessions.py` | `reconciliation_figures`: the call to `account_balance` for the bank GL account (with `exclude_journal_ids` for the session's adjustments), and `reconciled = closing - unpresented_total + in_transit_total`, `unreconciled_difference_minor=reconciled - adjusted`; the closed branch returning the snapshot |
| 6 | `backend/app/engines/banking/matching.py`, `backend/app/engines/banking/statements.py` | `normalise_reference`; the R1 and R2 walk and the tie-break; `identify_breaks` raising R2 proposals, R3 fees, R4 unmatched and R5 timing items; `identify_duplicates` (R0) |
| 7 | `backend/app/engines/banking/close.py` | `blocking_reasons` (the difference and the open exception types); `close_reconciliation` writing the snapshot and refusing the preparer and the submitter |
| 8 | `backend/migrations/versions/0004_day4_banking_reconciliation.py` | `_banking_triggers`: the freeze of a closed session and its children; `trg_bank_transactions_immutable` |
| optional | `backend/app/engines/banking/adjustments.py` | `_lines` (the debit line first, then the credit line, each with `bank_ref`) and `approve_adjustment` posting through `post_subledger_journal` and matching each bank line to its row |
| optional | `backend/app/engines/banking/manual.py` | `create_manual_match` (totals equal to the minor unit, reason required) |

## 7. Database footage

- The Day 4 ERD from `docs/database/erd.md` (Diagrams 4 and 5, rendered), shown for 4 seconds.
- `docs/database/data-dictionary.md`: the `reconciliation_sessions` section (the 19 snapshot columns, NULL until sign-off) and the section "Day 4 triggers: banking and reconciliation" (18 triggers).
- Optional, in a terminal: `cd backend; .venv\Scripts\alembic current` (expected `0004_day4_banking_reconciliation (head)`), real output only.
- Do not show a SQLite shell session of the demonstration database unless you have rehearsed it; the data dictionary is the evidence.

## 8. Working demonstration (script for shots 10 to 20)

Starting state: freshly reset database, the October ledger posted through the application as in section 5, `dev.ps1` running. The statement, dates and reasons are the bar's, entered by the user.

1. **The ledger side.** `harriet.lowe` opens Banking and Reconciliation, Bank accounts, `BA-UK-GBP-01`. The ledger balance is read off the screen (the bar's ledger balance before adjustments is the figure to check it against).
2. **Import.** Statements, Import. She chooses `BA-UK-GBP-01` and its standard mapping, enters the statement reference, the period 2026-10-01 to 2026-10-31, the opening balance and the stated closing balance, and picks the file. Preview shows 11 rows, the second occurrence of `BT-1002` flagged as a duplicate and excluded, no row errors, and a sentence saying opening plus the ten rows agrees to the stated closing balance. Import is enabled only now. She imports; importing the same file again is refused (409 `statement_already_imported`).
3. **Matching.** She starts the reconciliation. The workspace shows: 11 rows, 1 duplicate excluded; five matched by the reference rule; two proposed (S04 with L3, the bank reference 3320 against the ledger's 3302; S10 with L7, a customer application number instead of the invoice number); two bank fees; one unidentified receipt (`BACS CREDIT 77812`); one unpresented payment (L8) and one deposit in transit (L9). The figures show the ledger balance before adjustments and the unadjusted difference, computed from the ledger.
4. **Manual matches.** She confirms each proposal with the reason from the YAML ("bank reference transposed 3302→3320"; "customer quoted its own application number; amount and date agree to INV-UK-1195"). A proposal is never matched without a reason; a reason shorter than five characters is refused.
5. **Control in action.** The workspace lists what blocks sign-off: the open fees and the unidentified item. (The server refuses a submission while any of that is open, 409 `reconciliation_blocked`; show the real response from a terminal if the refusal itself is to be shown.) She proposes the bank charges journal (Dr 6500, Cr 1010, two lines each for `BT-1006` and `BT-1010`) and the suspense journal (Dr 1010, Cr 2900 for `BT-1004`); the lines are shown before she prepares them. She cannot approve them herself: the Approve action is not offered to her.
6. **Approval.** `richard.ashworth` approves both. The journals post through the ledger engine (`BK-UK-2026-10-NNNN`), each line carrying the bank transaction ID; each bank line is matched to its statement row; the suspense register shows `BT-1004`, open. The figures now read: adjusted ledger balance, reconciled bank balance, difference nil.
7. **Sign-off.** `harriet.lowe` submits; `richard.ashworth` signs off (a user who neither prepared nor submitted). The reconciliation is Closed and read-only. The ledger screen for 1010 shows each matched line with its bank transaction ID, including `BT-1005` on the scenario A payment.
8. Optional: the approval queue of `richard.ashworth` before step 6 shows the adjustment waiting for him and the sign-off waiting after step 7's submission.

Counts and figures shown on screen come from the live app and the bar (`scenario-D.yaml`, `scenario-A.yaml`), not from this file.

## 9. Technical explanation (for the voice-over and on-screen captions)

Figures, with the bar field each comes from (read the live screen against the YAML before narrating; both must agree). They are the bar's synthetic figures:

| Figure (synthetic) | Value | Bar source |
|---|---|---|
| Statement rows imported | 11 | scenario D `expected.figures` "Statement rows imported" |
| Duplicate rows excluded | 1 (S03, `BT-1002`) | "Duplicate rows excluded" |
| Statement closing balance | GBP 1,611,397.13 | "Statement closing balance" 161139713 |
| Ledger balance before adjustments | GBP 1,606,267.13 | "Ledger balance before adjustments" 160626713 |
| Unadjusted difference (bank less ledger) | GBP 5,130.00 | "Unadjusted difference" 513000 |
| Auto-matched pairs | 5 (S01-L1, S02-L2, S06-L4, S08-L5, S09-L6) | "Auto-matched pairs" |
| Reference-mismatch exceptions | 2 (S04-L3, S10-L7), manually matched | "Reference-mismatch exceptions" |
| Bank fees | 2 rows, GBP 70.00 | "Bank fees" 7000 |
| Unmatched bank item to suspense | 1 row (S05), GBP 2,400.00 | "Unmatched bank items to suspense" 240000 |
| Unpresented payment | 1 (L8), GBP 12,600.00 | "Unpresented payments" 1260000 |
| Deposit in transit | 1 (L9), GBP 9,800.00 | "Deposits in transit" 980000 |
| Adjusted ledger balance | GBP 1,608,597.13 | "Adjusted ledger balance" 160859713 |
| Reconciled bank balance | GBP 1,608,597.13 | "Reconciled bank balance" 160859713 |
| Unreconciled difference | GBP 0.00 | "Unreconciled difference" 0 |
| Scenario A payment line `BT-1005` | matched to `PAY-UK-3310`, difference GBP 0.00 | scenario A `expected.figures.bank_reconciliation_bt_1005` |

- **Two records, one truth.** The statement is the bank's record; the ledger is ours. The reconciliation compares them and explains every difference. The ledger side is computed from the posted ledger entries of the bank account on every read and is never stored or typed in while the reconciliation is open: change the ledger and the figures change.
- **Import, then check.** A CSV is parsed with a saved mapping (dates, one signed amount or debit and credit columns). The preview shows each row, the errors per row, the duplicates and the balance check. Import is refused if a row has an error, if opening plus the non-duplicate rows is not the stated closing balance, if the same file was imported before, or if the period overlaps an earlier statement. The file text is parsed with `Decimal`, never float.
- **Six rules, fixed order, every result names its rule.** R0 duplicate; R1 auto-match (same signed amount, dates within the account's tolerance, a reference of the ledger line inside the statement reference, spaces and case ignored); R2 same amount and date but no reference: a proposal that a person must confirm with a reason or reject; R3 fee keywords; R4 anything else on the bank side, to suspense; R5 what is left on our side is timing (unpresented payment, deposit in transit), with no journal.
- **Fix only what is ours.** Fees and the unidentified receipt need journals; they are prepared by the reconciler and approved by a second person, posted through the same ledger engine as every other journal, with the bank transaction ID on every line and a match to the statement row. Timing items need nothing.
- **Segregation of duties, in three layers.** The engine refuses (`segregation_of_duties`), the API returns 403 and hides the action (`allowed_actions`), and the database has CHECK constraints (the approver of an adjustment is not its preparer; the signer is neither the preparer nor the submitter; the reviewer of a balance sheet reconciliation is not its preparer). Limits to state if asked: the database does not check that each user holds the permission; that is the engine and the API.
- **Signed off means frozen.** Sign-off copies every figure into the session and sets it to closed; from then on 14 database triggers refuse any change to the session, its matches, exceptions and adjustments. There is no way to reopen it. The audit log records the import, each match, each decision, each adjustment, the sign-off.
- **Why integers:** pence are whole numbers; signed amounts are money in positive and money out negative; no floating point anywhere, frontend included.
- **Limits to state if asked:** CSV only (no bank feed), matching rules are fixed (their parameters are displayed, not editable), foreign-currency bank adjustments and revaluation (Day 5), clearing suspense to its true account is built but the bar's clearing (H-J5) is Day 9, no reopening, AP and AR still post to account 1010, the opening balance is entered through the API (no screen), the October payroll line is a manual stand-in until Day 7. There is no backup procedure (`DATABASE_DESIGN.md` section 7).

## 10. Enterprise alternative

Comparison required by PART 9 Day 4: BlackLine and specialist treasury and banking platforms. No prices. **Everything on this slide is unsourced: source or cut before recording.** This script deliberately makes no statement about how BlackLine or any treasury or banking platform is built, which features or versions it has, what it costs, how it performs or how many customers it has, because none of it has been checked against current public vendor documentation.

Candidate slide content, as general categories of what an enterprise financial-close and reconciliation suite typically adds to a build like this (these are not claims about BlackLine or any named product, and must not be presented as such):

- Bank connectivity and statement feeds, in place of a CSV file the user supplies.
- Matching at much higher volumes and with configurable rule sets, in place of six fixed rules with editable parameters only in the database.
- Scheduling and tracking of the whole close, with configurable multi-level review and delegation, in place of one reviewer and one rule.
- Evidence storage and a retention policy for the supporting documents, in place of a file hash and an audit log.

Closing line for this section: the core is what carries over: a ledger side that is computed and never typed, matches that name their rule, journals that need a second person, and a sign-off that stores a snapshot and freezes the session, its matches, exceptions and adjustments.

**Before recording: for BlackLine and for each category of treasury or banking platform named on the slide, check every line against current public vendor documentation, and delete any line, or any vendor, that cannot be sourced. If none can be sourced, cut the section and use the time elsewhere.** Do not show product logos or screenshots without checking the vendors' usage terms. Nothing on this slide has been checked yet.

## 11. Closing (120 to 150 s)

Narration as in section 3. Final on-screen text: "Day 4 complete: bank import, matching, exceptions, manual matching, second-person adjustments, sign-off. Not built yet: bank feeds, FX revaluation." Then: "Day 5: FX and treasury".

## 12. Required completed features

Required by PART 10.7 and PART 9 Day 4, all to be demonstrated from the real system (status of each is tracked in `VIDEO_EVIDENCE_REGISTER.md`):

- Bank statement import: CSV mapping, preview, duplicate detection, balance check, refusal of the same file twice.
- Matching: the six rules, every result naming its rule.
- Unmatched records and exceptions: duplicate, reference mismatch, bank fee, unidentified item, unpresented payment, deposit in transit.
- Manual matching with a required reason, and the undoing of a match before sign-off.
- Adjustment journals (bank charges, suspense) prepared by one user and approved by another, and the suspense register.
- Completion: submission, sign-off by a different person, and the closed record's immutability.
- How financial control is maintained, in plain terms (computed ledger side, named rules, second-person approval, sign-off freeze, audit log).

Not required and not to be shown or implied: bank feeds or any file format other than CSV, editing the matching rules, foreign-currency bank adjustments or revaluation, the clearing of the suspense item to its real account (H-J5, Day 9), re-opening a signed-off reconciliation, payroll, any claim that the application sent money or reads a bank directly, and any claim that the database is backed up or recoverable.

## 13. Evidence checklist

Tick each item only after the footage has been shot from the real system. Nothing is ticked at the time of writing. Verification status for each item is tracked in `VIDEO_EVIDENCE_REGISTER.md`.

- [ ] `.\scripts\reset-db.ps1` real output on screen (head `0004_day4_banking_reconciliation`, ledger empty, 15 bank accounts).
- [ ] The October ledger posted through the application (opening balances, scenario A, B and C journeys, L1, L2, L3, L8, L9, the payroll stand-in labelled as such), with the caption saying so.
- [ ] Bank account `BA-UK-GBP-01` on screen: synthetic bank, masked number, GL account 1010, ledger balance.
- [ ] Preview of the 11-row file: the duplicate flagged, the balance sentence; import; the same file refused.
- [ ] Matching results: five auto-matched, two proposed, two fees, one unidentified, one unpresented, one in transit; ledger balance before adjustments and the unadjusted difference.
- [ ] The two proposals confirmed with the YAML reasons by `harriet.lowe`.
- [ ] The blockers listed while items are open; the server's 409 `reconciliation_blocked` response shown from a terminal if the refusal is to be shown.
- [ ] The bank charges and suspense journals shown before preparing; the preparer not offered Approve; approved by `richard.ashworth`; the journal numbers read off the screen.
- [ ] Adjusted ledger balance equals reconciled bank balance; difference nil.
- [ ] Submitted by `harriet.lowe`, signed off by `richard.ashworth`; Closed and read-only.
- [ ] Ledger for 1010 showing the bank transaction ID on each matched line, `BT-1005` included.
- [ ] Code shown: `sessions.py` (figures), `matching.py`, `close.py`, the Day 4 migration triggers.
- [ ] ERD from `docs/database/erd.md` (Diagrams 4 and 5).
- [ ] Test summary lines from a real run, or from `docs/test-evidence/day-04/`, labelled "at time of writing".
- [ ] Enterprise slide: every line sourced from current public vendor documentation for BlackLine and for each category of treasury or banking platform named, or cut; no prices; no logos without permission.
- [ ] Every figure on screen read against the bar YAML.
- [ ] No password, token or cookie visible in any shot.
- [ ] No statement that bank feeds, FX revaluation, payroll or the bar's suspense clearance exist.
