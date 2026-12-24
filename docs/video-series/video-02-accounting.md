# Video 2: Accounting

Series: Building a Finance Department in 10 Days. Source brief: `MASTER_BUILD_PROMPT.md` PART 10.2, 10.3, 10.5 and 10.14, PART 9 Day 2 and the frozen bar scenario `docs/financial-rules/bar/scenario-day2-materials-journal.md` (v2).
Target length: 150 seconds (inside the 90 to 150 second target). Language: British English. Everything on screen is real and synthetic.

**Status: script only. Nothing has been recorded.** No footage, screenshot or terminal capture for this video exists yet. Every shot below is marked "Not recorded". The end-to-end screenshots from Day 2 piece P5 are to be written to `docs/test-evidence/day-02/`; at the time this script was written that folder did not exist, so no shot relies on it. Check the folder and the register (`VIDEO_EVIDENCE_REGISTER.md`, Video 2) before using anything from it.

Truthfulness rules for this video (PART 8.3 and 10.3):

- Terminal shots: type the exact command listed and show the real output of that command. Never paste, retype or edit output.
- The two journals must be created on camera through the real screens, in the order below, on a freshly reset database, so the numbers read `MJ-UK-2026-11-0001` and `MJ-UK-2026-11-0002`. Do not show a pre-built ledger. The seed creates no journals.
- Figures that come from the bar are read off the live screen, not off this file: £100,000.00 (10000000 pence), total debits equal total credits, difference £1.00 (100 pence). Test counts quoted in the narration are labelled "at time of writing" and are re-read from a fresh run before recording; if they have changed, change the caption and the narration.
- Foreign-currency journals, supplier and customer records, account maintenance and year-end roll-forward do not exist. Do not show or imply them (see section 12).
- Do not claim the rejection "was an approver's decision": the £1.00 rejection is made by the system's validation at submission. The approver's reject button is a separate control.
- Never show the demo password. Set it off camera, or set it on camera with the characters hidden.

## 1. Title

Video 2: Accounting. A £100,000 journal, and the £1.00 that stops one.
On-screen title card text: "Building a Finance Department in 10 Days. Day 2: The General Ledger". Footer on every shot of the application: the app's own "Synthetic demonstration data" band is visible.

## 2. Opening hook (0 to 10 s)

> "Day two: the general ledger. Every transaction is recorded twice, and the two sides must match. I will post £100,000, then break that rule by one pound."

Visual: title card for 2 s, then a split of the trial balance showing two rows (right, cut from shot 14) and the rejection of the £1.00 journal (left, cut from shot 17).

## 3. Full narration (about 150 s, about 400 words)

Read at a steady pace. Section timings follow PART 10.2.

**Opening hook (0 to 10 s)**

"Day two: the general ledger. Every transaction is recorded twice, and the two sides must match. I will post £100,000, then break that rule by one pound."

**Business context (10 to 25 s)**

"The UK company has received £100,000 of structural steel for the Birmingham Transport Hub, but the supplier's invoice has not arrived. The cost still has to be recorded now. Debit direct materials, credit goods received not invoiced, a liability. One event, two entries, equal amounts. That is double-entry bookkeeping."

**Engineering explanation (25 to 60 s)**

"Amounts are whole pence stored as integers, never floating point, and an exchange rate is text with four decimal places, so nothing drifts. One engine checks every journal before it can move: debits equal credits, at least two lines, active accounts, a supplier or customer on control accounts, and a date inside an open financial period. A journal runs from draft, to awaiting approval, to approved, to posted. The approver must be a different person from the preparer: the engine refuses it, the API answers 403 and never offers the preparer an Approve button, and a database constraint refuses a row whose approver is its preparer. Posting writes one ledger entry per line in a single transaction, and database triggers then refuse any edit or delete. A mistake is corrected by a reversal, never by an edit."

**Working application (60 to 95 s)**

"Hannah, a project accountant, drafts the journal. The screen shows it balanced. She submits it, and it is numbered MJ-UK-2026-11-0001. Hannah has no approval rights, and even someone who does cannot approve their own journal. Richard, the financial controller, approves it and posts it. The ledger for direct materials shows a £100,000 debit. The trial balance has exactly two rows, and debits equal credits. Now a second journal, with the credit one pound short. On submission the server rejects it: debits exceed credits by £1.00. It keeps its number as a record, but it never reaches the ledger, and the trial balance has not moved."

**Unlimited-budget alternative (95 to 120 s)**

"With an unlimited budget this would sit inside an enterprise ERP, such as SAP S/4HANA or Oracle Fusion Cloud ERP. Suites like these add what is out of scope here: configurable multi-step approval workflows, journals generated automatically from payables, receivables and assets, parallel ledgers for different accounting standards, and managed period close. What would carry over from this build is the core: balanced journals, separated duties, immutable postings, and correction by reversal."

**Conclusion (120 to 150 s)**

"What exists today: the chart of accounts, journals, validation, approval, posting, the ledger, the trial balance and reversals, tested against the frozen figures through the API and the browser. At time of writing, 481 backend tests and 132 frontend unit tests pass [browser-test count: add from `docs/test-evidence/day-02/` once verified, or drop the sentence]. What does not exist yet: foreign-currency journals, supplier and customer records, and account maintenance. Tomorrow: payables, receivables and contractors."

The 481 and 132 are from the P6 run on 2026-11-16 (`pytest -n 6 -q`: 481 passed; `npx vitest run`: 11 files, 132 passed); re-read them from a fresh run before recording.

Word-count check before recording: read the narration aloud with a timer; if it runs past 150 s, cut the validation list in the engineering section first.

## 4. Shot list

All paths are relative to the repository root `<repo>`. App URLs assume `scripts\dev.ps1` is running (web app `http://127.0.0.1:5173`, API `http://127.0.0.1:8000`). "Evidence needed" says what must be captured from the real system. **Every shot: Not recorded.**

| # | Time | Section | Shot | Grounding (exists in the code now) | Evidence needed | Status |
|---|---|---|---|---|---|---|
| 1 | 0 to 2 s | Hook | Title card | Text from section 1 | None (text card) | Not recorded |
| 2 | 2 to 10 s | Hook | Split: trial balance (two rows) and rejection of the £1.00 journal | Cut from shots 14 and 17 | Footage from shots 14 and 17 | Not recorded |
| 3 | 10 to 20 s | Context | Chart of accounts: search "5100" then "2160"; point at type and normal side | Route `/gl/accounts?entity=MCUK`; `GET /api/v1/accounts`; accounts `5100 Direct materials` (cost_of_sales, Dr) and `2160 Goods received not invoiced` (liability, Cr) | Screen recording of the chart of accounts, 33 accounts | Not recorded |
| 4 | 20 to 25 s | Context | Explainer card: a T-account for each of 5100 and 2160 with £100,000.00 on opposite sides | Drawn from the bar's workings (`scenario-day2-materials-journal.md` section 2); no application data | Animation or slide made for the video; label it "illustration" | Not recorded |
| 5 | 25 to 31 s | Engineering | Code: money is integers and rates are text | `backend/app/engines/ledger/money.py` (`convert_half_up`, `parse_rate`, `format_rate`: float raises `TypeError`) | Screen recording of the file, lines highlighted | Not recorded |
| 6 | 31 to 40 s | Engineering | Code: the validation rules | `backend/app/engines/ledger/validation.py`, function `validate_journal` and the reason codes in its docstring (`unbalanced`, `too_few_lines`, `counterparty_required`, `period_closed` and the rest) | Screen recording of the file | Not recorded |
| 7 | 40 to 48 s | Engineering | Code: the workflow and segregation of duties | `backend/app/engines/ledger/service.py`: `approve` (`segregation_of_duties`), `post` (one `LedgerEntry` per line, status to posted) | Screen recording of the file | Not recorded |
| 8 | 48 to 55 s | Engineering | Database: the approver CHECK and the triggers | `backend/migrations/versions/0002_day2_general_ledger.py`: `ck_journal_headers_approver_not_preparer` and the `TRIGGERS` tuple; `docs/database/data-dictionary.md` "Day 2 triggers" | Screen recording of the file | Not recorded |
| 9 | 55 to 60 s | Engineering | Architecture and ERD: the Day 2 tables | `docs/database/erd.md` (rendered diagram) | Rendered diagram on screen | Not recorded |
| 10 | 60 to 62 s | Working app | Terminal: fresh database | Command `.\scripts\reset-db.ps1` with `NSIMBE_DEMO_PASSWORD` already set; show the real output (migration head `0002_day2_general_ledger`, seed counts, 33 accounts, 12 projects, general ledger starts empty). Cut to the summary lines; do not speed up. | Real terminal output | Not recorded |
| 11 | 62 to 68 s | Working app | Sign in as `hannah.doyle`, open General Ledger in MCUK; Journals list is empty | `/login`, `/gl/journals?entity=MCUK`; empty state "No journals in MCUK yet" | Screen recording; empty ledger | Not recorded |
| 12 | 68 to 76 s | Working app | New journal: GL date 2026-11-10 (period shown as open), type Accrual, description, line 1 Dr 5100 100,000.00 project BTH reference GRN-UK-2026-0877, line 2 Cr 2160 100,000.00 same reference; live total reads "Balanced"; Save draft then Submit for approval | `/gl/journals/new?entity=MCUK`; bar inputs section 1 of `scenario-day2-materials-journal.md` | Screen recording of the form and the submit | Not recorded |
| 13 | 76 to 82 s | Working app | Journal detail: `MJ-UK-2026-11-0001`, status Awaiting approval, no Approve button for Hannah; sign in as `richard.ashworth`; Approve (confirm), then Post (confirm) | `/gl/journals/:id`; actions come from the server's `allowed_actions`; status text "Awaiting approval", "Approved", "Posted" | Screen recording of both sessions | Not recorded |
| 14 | 82 to 88 s | Working app | Ledger for 5100, then the trial balance as at 2026-11-10: two rows, totals £100,000.00 each side, "Debits equal credits" | `/gl/ledger?account=5100`, `/gl/trial-balance?as_at=2026-11-10`; bar figures 10000000 / 10000000 | Screen recording; the figures read off the live screen | Not recorded |
| 15 | 88 to 90 s | Working app | Journals list now shows `MJ-UK-2026-11-0001` Posted | `/gl/journals` | Screen recording | Not recorded |
| 16 | 90 to 94 s | Working app | As Hannah: new journal identical but the credit is 99,999.00; the live total reads "Out of balance by £1.00 — debits exceed credits"; Submit for approval | `/gl/journals/new`; form text from `frontend/src/features/gl/journalForm.ts` | Screen recording | Not recorded |
| 17 | 94 to 95 s | Working app | The rejection: `MJ-UK-2026-11-0002`, status Rejected, reason "Debits 100,000.00 do not equal credits 99,999.00: difference 1.00 (debits exceed credits)." Trial balance unchanged (cut back to shot 14's screen, reload). | `422 journal_rejected` response; message text from `engines/ledger/validation.py` (`_unbalanced_message`); bar: imbalance 100 pence | Screen recording; optionally the browser network panel showing the 422 | Not recorded |
| 18 | 95 to 120 s | Enterprise | Static slide, no application footage | Text from section 10 below | Slide made for the video; no prices; no product screenshots | Not recorded |
| 19 | 120 to 130 s | Conclusion | Terminal: backend test run | Command `cd backend; .venv\Scripts\python -m pytest -n 6 -q -p no:warnings`; show the real output, cut to the final summary line. Do not speed up so it appears to run faster than it did. | Real terminal output | Not recorded |
| 20 | 130 to 145 s | Conclusion | Test evidence and the "not built yet" list | `docs/test-evidence/day-02/` (from P5; verify it exists and read the figures from it); `KNOWN_LIMITATIONS.md` Day 2 entries | The evidence files themselves, if they exist at recording time | Not recorded |
| 21 | 145 to 150 s | Conclusion | End card | "Next: Day 3, AP, AR and contractors" | None (text card) | Not recorded |

## 5. Screen recording instructions

- Resolution 1920x1080, browser Microsoft Edge, zoom 100 percent, bookmarks and extensions hidden. Terminal: PowerShell, large font, about 100 columns, working directory the repository root, screen cleared before each command.
- Environment before recording (off camera): `.\scripts\setup.ps1` already run; the demo date is the default 2026-11-16 (`NSIMBE_DEMO_DATE` unset); `NSIMBE_DEMO_PASSWORD` set to a 12+ character value that is not displayed.
- Shot 10 recreates the database on camera. The ledger must be empty before shot 11, otherwise the journal numbers will not be 0001 and 0002. If a rehearsal has posted journals, run `.\scripts\reset-db.ps1` again (it deletes every row, including posted journals, and restores the triggers; see `DATABASE_DESIGN.md` section 5).
- Start `.\scripts\dev.ps1` before shot 11 and wait until `http://127.0.0.1:8000/api/v1/health` responds.
- Use two browser profiles or private windows, one signed in as `hannah.doyle` and one as `richard.ashworth`, so the switch in shot 13 is quick and visible. Sign-in shows the username only; crop or pause when typing the password.
- Do not run `npm run e2e` while recording: it uses its own ports and a temporary database and is slow and noisy. Use committed evidence instead.
- Type amounts as £100,000.00 style text in the form; the app parses them to whole pence. Do not paste figures from this file into any field before reading them against the bar.

## 6. Code footage

Show each file for 4 to 6 seconds with the relevant lines highlighted. Do not scroll quickly.

| Shot | File | What to highlight |
|---|---|---|
| 5 | `backend/app/engines/ledger/money.py` | `convert_half_up` (`HALF_UP`, absolute value, sign re-applied) and the `TypeError` for a float |
| 6 | `backend/app/engines/ledger/validation.py` | `validate_journal`, the `unbalanced` reason and `_unbalanced_message` |
| 7 | `backend/app/engines/ledger/service.py` | `approve` and its `segregation_of_duties` error; `post` creating a `LedgerEntry` for each line |
| 8 | `backend/migrations/versions/0002_day2_general_ledger.py` | `ck_journal_headers_approver_not_preparer` and the `trg_ledger_entries_no_update` trigger SQL |
| optional | `backend/app/api/gl.py` | The route table: `POST /journals/{id}/approve` with `JOURNALS_APPROVE` |
| optional | `backend/app/services/gl.py` | `allowed_actions`, which decides which buttons the UI may show |

## 7. Database footage

- Create: `.\scripts\reset-db.ps1` (shot 10). Show the real output.
- Revision: `cd backend; .venv\Scripts\alembic current` should print `0002_day2_general_ledger (head)`. Not run for this script; run it once off camera.
- Schema: `docs/database/erd.md` (Day 2 tables) and, briefly, `docs/database/data-dictionary.md` ("journal_headers" and "Day 2 triggers").
- Records after the demonstration (optional, not yet rehearsed; run it once off camera and drop the shot if it fails). From `backend/`, read-only:
  `.venv\Scripts\python -c "import sqlite3; c=sqlite3.connect('file:../data/db/nsimbe.sqlite3?mode=ro', uri=True); print(c.execute('select account_id, debit_minor, credit_minor from ledger_entries order by id').fetchall()); print(c.execute('select journal_number, status, total_debit_minor, total_credit_minor from journal_headers order by id').fetchall())"`
  Expected shape (not recorded output): two ledger entries of 10000000, and two journals, `MJ-UK-2026-11-0001` posted and `MJ-UK-2026-11-0002` rejected with debit 10000000 and credit 9999900. Show only what the command really prints.
- Immutability, optional: the database refusing a change is covered by `backend/tests/test_gl_triggers.py`. If filming it, run those tests (`.venv\Scripts\python -m pytest tests\test_gl_triggers.py -q`) and show the real output. Do not attempt an UPDATE on the demonstration database on camera unless it has been rehearsed on a copy.

## 8. Working demonstration (script for shots 10 to 17)

Starting state: freshly reset database, `dev.ps1` running.

1. Sign in as `hannah.doyle` (Project Accountant, UK entity). Open General Ledger with the MCUK entity. Journals shows no journals.
2. Chart of accounts: search 5100 and 2160 to show the two accounts (shot 3 can be recorded here).
3. New journal. GL date 2026-11-10: the screen shows the period (November 2026, open). Type Accrual. Description from the bar: "Accrue structural steel delivered to Birmingham Transport Hub under GRN-UK-2026-0877; supplier invoice not yet received". Line 1: account 5100, Debit 100,000.00, project BTH, reference GRN-UK-2026-0877. Line 2: account 2160, Credit 100,000.00, reference GRN-UK-2026-0877. The totals show "Balanced". Submit for approval.
4. The journal is `MJ-UK-2026-11-0001`, Awaiting approval. Hannah has no Approve action: the Project Accountant role does not hold the approve permission, and (for any user who does hold it, such as the Financial Controller) the system also refuses approval by the journal's own preparer. Say so accurately: do not tell viewers Hannah is blocked only because she prepared it.
5. Sign in as `richard.ashworth` (Financial Controller). Open the journal, Approve, confirm. Post, confirm. Status reads Posted. (`james.holloway`, Finance Manager, could post instead; the approval is the control.)
6. Ledger, account 5100: one entry, debit 100,000.00, closing balance 100,000.00 Dr. Trial balance as at 2026-11-10: 5100 Dr 100,000.00; 2160 Cr 100,000.00; totals 100,000.00 and 100,000.00; "Debits equal credits".
7. As Hannah again: New journal with the same date, type, description and lines but 2160 Credit 99,999.00. The live total reads "Out of balance by £1.00 — debits exceed credits". Submit for approval (the button stays available: the server is the control).
8. The result is `MJ-UK-2026-11-0002`, status Rejected, with the reason on screen. It carries a number, because it entered the control process, and it has no approve or post action. Open the trial balance again: unchanged. Open the ledger for 5100: still one entry.
9. Optional reversal (only if time allows; not in the bar): as Hannah, reverse `MJ-UK-2026-11-0001` from its detail page with a reason; it appears as a reversal awaiting approval. Do not approve or post it on camera unless the closing figures are re-read afterwards, because it changes the trial balance.

Counts and figures shown on screen come from the live app and the bar (`docs/financial-rules/bar/scenario-day2-materials-journal.yaml`), not from this file.

## 9. Technical explanation (for the voice-over and on-screen captions)

- **Double-entry in one sentence:** every transaction is recorded as at least two lines, debits on one side and credits on the other, and the totals must be equal. A debit to an expense account and a credit to a liability account record the same event from two sides. The trial balance, which lists every account's balance, must therefore always show equal debit and credit totals; if it does not, something is wrong.
- **Accrual:** the steel has arrived (the cost is incurred) but the invoice has not (so there is no supplier balance yet). Goods received not invoiced (2160) holds the liability until the invoice is booked, which is Day 3's work.
- **Why integers and text rates:** floating-point arithmetic cannot represent most decimal amounts exactly. Pence are stored as integers; the 4 dp rate is text converted with `Decimal`; the rule is half-up rounding on the absolute value. On Day 2 every journal is in the entity's own currency at rate 1.0000, so there is nothing to round.
- **Where the rules live:** `validate_journal()` is a pure function with no database or HTTP in it, so the same rules serve the API now and the sub-ledgers on Days 3 to 5. It returns every reason at once, including the exact imbalance in minor units.
- **Why three layers for segregation of duties:** the engine refuses (`segregation_of_duties`), the API returns 403 and hides the action, and the database has a CHECK. State one limit if asked: the CHECK passes while the approver column is empty, and that gap is logged (`docs/stage-reports/day-02-backlog.md`, B2-P1-2).
- **Immutability:** seven SQLite triggers make posted journals, their lines and all ledger entries unchangeable, even by code that bypasses the application. The only correction is a reversal: a new journal with the sides swapped that goes through approval and posting itself.
- **Period rule:** the GL date must fall in an open financial period of the company; closed or future periods reject the journal, and this is checked at submit, approve and post.
- **Permissions per company:** a user prepares, approves or posts only where their role is assigned. Preparers: Financial Controller, Finance Manager and Project Accountant. Approvers: Group FD, FD and Financial Controller. Posters: those plus Finance Manager. The Auditor reads but cannot write.
- **Limits to state if asked:** manual journals are in the entity's own currency only (exchange rates arrive on Day 5); counterparty codes are free text until Day 3 creates suppliers and customers; the chart of accounts is read-only; there is no year-end roll-forward; there is no backup procedure (`DATABASE_DESIGN.md` section 7). Day 2 limits are in `KNOWN_LIMITATIONS.md`.

## 10. Enterprise alternative

Comparison required by PART 9 Day 2: SAP S/4HANA and Oracle Fusion Cloud ERP. No prices. Show as a slide of four short lines. These are general statements about the kind of capability an enterprise finance suite offers, not claims about specific features, versions, performance or cost of either product:

- Configurable approval workflows, with several approval levels and delegation, in place of one approver and one rule.
- Journals generated automatically from payables, receivables, assets and projects through accounting rules, in place of manual entry (arrives here from Day 3 as engine-created journals).
- Parallel ledgers and accounting standards, multiple currencies and consolidation, in place of one chart and the functional currency.
- Managed period close and audit tooling around the ledger.

Closing line for this section: the core is what carries over: balanced journals, separated duties, immutable postings and correction by reversal.

**Before recording, check every line of this slide against the current public documentation of SAP S/4HANA and Oracle Fusion Cloud ERP, and delete any line that cannot be sourced.** This script deliberately makes no statement about how either product is built, what it costs, or how it performs, and the narration must not either. Do not show product logos or screenshots without checking the vendors' usage terms. Nothing on this slide has been checked against vendor documentation yet.

## 11. Closing (120 to 150 s)

Narration as in section 3. Final on-screen text: "Day 2 complete: journals, approval, posting, ledger and trial balance. Not built yet: foreign-currency journals, supplier and customer records, account maintenance." Then: "Day 3: AP, AR and contractors".

## 12. Required completed features

Required by PART 10.5 and PART 9 Day 2, all to be demonstrated from the real system (status of each is tracked in `VIDEO_EVIDENCE_REGISTER.md`):

- Chart of accounts (33 accounts, group-wide).
- Journals and journal lines with validation; draft, awaiting approval, approved, posted and rejected states; approval by a second user.
- Posting to immutable ledger entries.
- Account ledger with opening, running and closing balance.
- Trial balance as at a date.
- Invalid journal rejection with the exact imbalance.
- Double-entry explained in plain terms.

Not required and not to be shown or implied: foreign-currency journals, any supplier, customer, payable or receivable, account maintenance screens, year-end close, multi-level approval, and any claim that the database is backed up or recoverable.

## 13. Evidence checklist

Tick each item only after the footage has been shot from the real system. Nothing is ticked at the time of writing. Verification status for each item is tracked in `VIDEO_EVIDENCE_REGISTER.md`.

- [ ] `.\scripts\reset-db.ps1` real output on screen (head `0002_day2_general_ledger`, ledger empty).
- [ ] Chart of accounts on screen, with 5100 and 2160 found.
- [ ] Journal entry form filled in with the bar's lines, totals reading "Balanced".
- [ ] `MJ-UK-2026-11-0001` submitted by `hannah.doyle`; no Approve action offered to her.
- [ ] Approved and posted by `richard.ashworth`.
- [ ] Ledger for 5100 showing the £100,000.00 debit.
- [ ] Trial balance as at 2026-11-10: exactly two rows, totals equal, "Debits equal credits".
- [ ] Second journal with the credit at 99,999.00: "Out of balance by £1.00" before submit; rejected on submit with the difference £1.00 (debits exceed credits).
- [ ] Trial balance and ledger unchanged after the rejection.
- [ ] Code shown: `money.py`, `validation.py`, `service.py`, the Day 2 migration.
- [ ] ERD from `docs/database/erd.md` showing the Day 2 tables.
- [ ] Test summary lines from a real run, or from `docs/test-evidence/day-02/`, labelled "at time of writing".
- [ ] Enterprise slide: every line sourced from current public vendor documentation, no prices, no logos without permission.
- [ ] No password, token or cookie visible in any shot.
- [ ] No statement that foreign currency, suppliers, customers or account maintenance exist.
