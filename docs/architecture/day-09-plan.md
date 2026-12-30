# Day 9 plan and contract (stage lead)

Status: **BINDING** (Phase B, 2026-12-01). Written in Phase A on 2026-11-28; bound at GO ("GO: Day 8 passed at
79b624c"). The Phase B checks and their results are in "Phase B adjustments" (end of file) and override anything above
them. The product owner's answers to Q1-Q8 (defaults, relayed by the coordinator 2026-12-01): every stated default applies. Only the stage
lead edits this file.

Spec sources: `MASTER_BUILD_PROMPT.md` PART 0A (0A.3, 0A.4 GAUNTLET LIMITS), 4.3 H, 5.2 (Audit and compliance,
Infrastructure), 5.3, 6 (Audit: `record_audit_event`, `evaluate_control_status`, `validate_approval`,
`evaluate_period_close`), 7, 8 (8.3: "never claim a backup is recoverable until it has been restored"), 9 Day 9, 10.12
(Video 9), 12, 13, 14.2 (month-end close), 14.3, 16; `APPLICATION_BUILDING_STANDARD.md`; `docs/architecture/day-01-plan.md`
… `day-08-plan.md` (still binding where Day 9 does not change them).

Inheritance from Day 8 (relayed by the launching session 2026-11-28, Day 8 Q1 = yes): in the shared e2e database Day 8
posts SC-J1 and H-J1..H-J4. E-J1 stays Proposed (journal `FX-UK-2026-10-0001`, status `pending_approval`), H-J5 is not
created, FY2026/27 P01 stays open. Day 9 starts from H's `before_attempt_1` state. Day 8 runs H's statements in the
browser on an isolated H DB at 127.0.0.1:8102 / 5176; Day 9 does not reuse those ports. Day 8 does not build group
consolidation (KNOWN_LIMITATIONS). Known difference B8-L-1: Day 4's suspense clearance puts `bank_ref` BT-1004 on both
H-J5 lines (YAML dimensions `{}`); statements are unaffected.

Build on what exists (do not rebuild): 13 roles and the per-company permission model (Day 1, extended every day);
`audit_logs` and each module's `audit()` helper; `financial_periods` (`future` / `open` / `closed`, `closed_at`); every
engine's `period_not_open` check and Day 2's `period_closed` validation reason; per-document segregation of duties
(approver ≠ preparer in engine, API and DB CHECKs); Day 3's approvals queue; Day 4's reconciliation sign-off, suspense
register and balance-sheet reconciliation engine (`subledger_balance`, `suspense_balance`); Day 5's revaluation approve
route; Day 7's payroll run; Day 8's statements and `h_world`.

## The bar (frozen, v2) — never edit `docs/financial-rules/bar/`

Day 9 bar item (0A.3): **H** (the close). Files: `scenario-H.{md,yaml}` (`inputs.close_controls`,
`inputs.close_sequence`, `inputs.eur_bank_statement_*`, `expected.close_attempts`, `expected.journals` H-J5,
`expected.closing_trial_balance`, `expected.profit_and_loss`, `expected.balance_sheet`, `expected.cash_flow`,
`expected.figures`); also read, never edited: `scenario-E.yaml` (E-J1), `scenario-D.yaml` (D-J2 → 2900),
`CONVENTIONS.md` §2 (periods), §6 (journal lifecycle, approver ≠ preparer, reversals not edits), §9 (both sections).

Tests load the YAML from the bar folder at run time. They never copy a bar figure, control text, account list, date or
rate into test code. A figure that differs from the bar is always blocking and can never be downgraded. A suspected bar
error stops the piece and goes to the product owner (gauntlet limit 7, 0A.3 step 6).

### Exactly what Day 9 asserts (the gate)

"Shared DB" = the shared Playwright e2e database (decision D1). "Close world" = an isolated database built through the
app to H's `before_attempt_1` state (decision D2). Every row is asserted at **engine, API and browser** level unless the
row says otherwise; engine/API in the close world, browser in the shared DB (and API in the shared DB where stated).

| # | Asserted on Day 9 (from the YAML) | Where | Not Day 9 |
|---|---|---|---|
| C0 | **Starting state** = `inputs.close_sequence.before_attempt_1`: posted MCUK journals with an October 2026 GL date are exactly the 23 in `posted` (L5 counted as G-J2), each equal to its YAML; E-J1 (`proposed_not_posted`) exists with journal status `pending_approval` and revaluation status `proposed`; no H-J5 (`not_yet_created`: no `suspense_clearance` journal for BT-1004); FY2026/27 P01 `open`. | close world (engine/API); shared DB (API, at the start of spec 29) | — |
| C1 | **Control register**: MCUK's close controls are exactly `inputs.close_controls` — 9 rows, ids CC1..CC9 in order, `control` and `pass_condition` text equal to the YAML strings; no other control gates MCUK's close. | engine, API, browser (`close-control-<ID>-name` / `-condition`) | — |
| C2 | **Close attempt 1** on the C0 state: `result` = `expected.close_attempts.attempt_1.result` (blocked); failing controls = exactly `failing_controls` (CC6, CC8), as a set and in register order; the other seven pass. Measured values from the YAML: CC8 2900 balance = Cr D-J2's 2900 line (`scenario-D.yaml`); CC6 names E-J1's revaluation and its status; CC3 ledger EUR on 1020 = `inputs.eur_bank_statement_closing_eur_minor`; CC4 2100 = H closing 2100 Cr − E-J1's 2100 effect; CC5 1100 = H closing 1100 Dr − E-J1's 1100 effect; CC9 Dr = Cr. P01 stays `open`; the attempt and its nine results are stored and audited. | engine, API, browser | — |
| C3 | **E-J1 resolved**: the preparer (harriet.lowe) is refused (403 `segregation_of_duties`); a different user approves; E-J1 is posted unchanged — every line equal to `scenario-E.yaml` E-J1 (account, side, currency, amount, rate, functional amount, dimensions, order), totals; revaluation status `posted`. | engine, API, browser | — |
| C4 | **H-J5 created, approved, posted** through Day 4's suspense clearance (preparer ≠ approver; the preparer is refused): one journal Dr 2900 / Cr 1210, GBP, rate 1.0000, functional = YAML H-J5 lines, GL date = YAML `gl_date`; the BT-1004 suspense item `cleared`. `bank_ref` BT-1004 on both lines is the recorded known difference B8-L-1 (account/side/amount/date identity asserted). | engine, API, browser | — |
| C5 | **Close attempt 2**: `result` = passed, all nine controls pass; P01 status = `attempt_2.period_status` (Closed), `closed_at` set; a close sign-off records who and when. Measured: CC2 reconciled ledger = H closing 1010 Dr, difference 0; CC3 as C2; CC4 = H closing 2100 Cr; CC5 = H closing 1100 Dr; CC8 = 0; CC9 Dr = Cr = `closing_trial_balance.totals`. | engine, API, browser | — |
| C6 | **After close** (`after_attempt_2`): any journal with a GL date in October 2026 is rejected — a manual journal (draft save, submit and post: Day 2 `period_closed`), and one attempt per journal-producing route: AP invoice and payment, AR invoice and receipt, bank adjustment, suspense clearance, FX revaluation, payroll run, expense claim, project retention/WIP (409 `period_not_open` / 422 `period_closed`, nothing saved); a direct `ledger_entries` insert into October is refused by the new DB trigger. November (P02) still accepts journals (close world only). A second close of P01 → 409 `period_already_closed`. | engine, API (close world); browser: GL journal entry dated in October shows the period-closed message (shared DB) | — |
| C7 | **Statements after close** still match H line by line: TB 29 rows + totals + zero-balance accounts, P&L 15 lines (profit for the period = `figures` 20368692), BS 20 lines + retention note, CF 20 lines, the 9 numeric `figures` rows — through Day 8's line-code map and engines (not recomputed). In the shared DB after close the TB equals H's closing TB exactly (no derivation needed: the shared DB now holds H's full posted set — **Phase B check**). | engine/API (close world after attempt 2); API + browser (shared DB, spec 30 at four viewports) | — |
| C8 | **The two close rows of `expected.figures`** ("Close attempt 1" → blocked by CC6 and CC8; "Close attempt 2" → passed, period Closed), read from the attempt history API/screen. | engine, API, browser | — |
| C9 | **Trail**: the audit trail for P01 lists attempt 1 (who, failing controls), E-J1 approve/post, H-J5 prepare/approve/post, attempt 2, close sign-off — in order, with actors; `audit_logs` rows cannot be updated or deleted (trigger). | engine, API, browser | — |

Journal `description` strings, control text in prose and YAML labels are compared only where the row says so (C1 compares
control id, `control` and `pass_condition` verbatim because the brief says "exactly as H defines them").

### Lead decisions

- **D1 — the close runs last in the shared e2e DB (Q1).** Closing October changes every earlier spec that reads or
  posts October (approve buttons disappear, E-J1 and the suspense item change state, Day 8's H7 asserts E-J1 Proposed).
  Playwright runs the four viewport projects in sequence with one worker, so a close spec inside them would break specs
  10-27 at 1440/768/390. Plan: the four existing viewport projects ignore specs 29-30 (`testIgnore`); a fifth project
  `d9-close` (desktop-1920) runs spec 29 (the close journey) once, with `dependencies` on all four viewport projects; four
  further projects `d9-after-1920/1440/768/390` run spec 30 (post-close assertions) chained after `d9-close`. Spec 28
  (Day 9 screens before the close) runs inside the normal viewport projects and changes no October state. No new ports.
  Consequences: an earlier failure skips specs 29-30 (the gate needs 0 failed anyway); Day 10 must put any spec that
  needs October open before spec 29 and any post-close spec in the `d9-after-*` chain (told in the Day 9 report).
- **D2 — engine/API proof in an isolated close world.** `backend/tests/close_world.py` builds H's `before_attempt_1`
  state through the app by calling Day 8's `h_world` steps and stopping before E-J1's approval and H-J5 (**Phase B
  check**: if `h_world` is not split at that point, Day 9 adds a keyword such as `stop_before="close"` to it — a
  recorded cross-day change). It then imports the EUR statement (D4). Built once per test session into a template SQLite
  file and copied per module. `scripts/build_close_world_db.py` writes the same DB to a named file for Video 9.
- **D3 — the control register is data; the close gate is exactly the company's active close controls.** Seeded per
  company. MCUK's close controls are CC1..CC9 with `name` and `pass_condition` text equal to the YAML, an evaluator and
  parameters (CC2 → BA-UK-GBP-01 / 1010; CC3 → BA-UK-EUR-01 / 1020; CC4 → 2100; CC5 → 1100; CC8 → 2900). Owner role and
  due working day are on the control, so the close checklist is the control list evaluated live (no separate task rows;
  `period_close_tasks` not built — stated). Manual key controls (below) are tested and signed off but never gate the
  close; nothing outside CC1..CC9 can block MCUK's close. MIEG and MPME get the same nine control types bound to their own
  bank accounts (no close is demonstrated for them; not bar-asserted).
- **D4 — CC3 needs a statement balance.** No EUR statement is imported in the shared DB (checked: Day 4 imported only
  BA-UK-GBP-01). Before attempt 1, spec 29 and `close_world` import a EUR statement for BA-UK-EUR-01 through Day 4's
  import with closing balance `inputs.eur_bank_statement_closing_eur_minor` at `inputs.eur_bank_statement_date`. It posts
  no journal. CC3 compares the 1020 ledger balance in EUR (transaction currency) with the latest imported statement
  closing balance for that account on or before period end; no statement → fail "no statement". **Phase B check**:
  Day 4's import accepts a EUR account with that closing balance; if not, Day 9 adds a minimal statement-balance record
  (`bank_statement_balances`, entered by a treasury user, reviewed by another) instead.
- **D5 — evaluator semantics (generic, MCUK instance in brackets).** CC1: every posted journal of the company with a GL
  date in the period has Σ Dr = Σ Cr functional (and per transaction currency where single-currency). CC2: the latest
  reconciliation session of the account for a statement date in the period is `closed` (signed off), unreconciled
  difference 0, and its reconciled ledger balance = the current ledger balance at period end (else "stale"). CC3: D4.
  CC4/CC5: Day 4's `subledger_balance` for 2100/1100 at period end = the control account balance (difference shown).
  CC6: a revaluation exists for the period and its status is `posted` [E-J1]; if the company holds no foreign-currency
  monetary balance at period end the control passes with "nothing to revalue". CC7: every approved payroll run with a
  GL date in the period has its payroll journal posted [G-J1]; a company with no run passes with "no payroll run".
  CC8: balance of 2900 at period end = 0. CC9: Day 2 TB at period end: total Dr = total Cr. Every evaluation stores its
  measured values as JSON evidence on the `control_tests` row.
- **D6 — close action.** `evaluate_period_close()` runs all close controls in one transaction against the ledger as it
  stands; it never stores balances (only the measured values of that attempt). `POST /period-close/attempts` by a holder
  of `periods.close` (FC, FD, GROUP_FD): blocked → attempt row + nine results, P01 stays open, 201 with `result: blocked`;
  passed → same, plus P01 `closed`, `closed_at`, and a `period_close_signoffs` row (action `closed`). Periods close in
  order (an earlier open period → 409 `earlier_period_open`); a `future` period cannot be closed. Demo actors: close by
  `richard.ashworth` (FC); E-J1 approved by `alison.crowther` (FD; preparer `harriet.lowe`); H-J5 prepared by
  `james.holloway` (FM) and approved by `richard.ashworth` (**Phase B check** against Day 4's clearance permissions).
- **D7 — DB-level protection (migration 0009).** (a) `ledger_entries` INSERT is refused when the entry's period is not
  `open`, except source `opening_balance` under Day 4's waiver (last day of the last closed period); (b) `audit_logs`,
  `period_close_attempts`, the automated `control_tests` rows, `period_close_signoffs`, `attachments` and
  `backup_history` identity columns are insert-only (no UPDATE/DELETE triggers). Period status transitions are enforced
  in the engine and API and audited, **not** by trigger: 9 existing test files flip `period.status` directly to set up
  `period_not_open` cases, and a transition trigger would force rewriting them (stated in KNOWN_LIMITATIONS). The seed's
  deletion of bank-account audit rows (B4-P3-3) is replaced by an `audit=False` seeding path (cross-day change, P0).
- **D8 — reopen (Q3).** `POST /periods/{id}/reopen {reason}` by `periods.reopen` (FD, GROUP_FD), reason required, the
  reopener ≠ the user who closed it, only the latest closed period of the company, never a period before go-live
  (`FIRST_OPEN_DATE`); writes a sign-off row (action `reopened`) and audit. Engine/API tests in the close world and
  Vitest only; **never run in the shared e2e DB**.
- **D9 — approval matrix enforced by `validate_approval()` (Q4).** `approval_matrix` rows: company × document type ×
  amount band (functional minor units) → permitted approver roles. One-line hooks call `validate_approval()` from the
  existing approve functions of: manual journals, AP invoices, AP payment approval and release, AR invoices, AR receipts,
  bank adjustments, suspense clearances, FX revaluations, payroll runs, expense claims (finance stage), and Day 9's
  period close/reopen. Refusal: 403 `approval_limit_exceeded` with the band and required roles. Seeded bands (synthetic,
  labelled): up to £1,000,000 (MIEG €1,150,000; MPME AED 4,600,000) = today's approver roles exactly; above = FD or
  GROUP_FD only. The largest bar approval is SC-J1 £880,000, so every bar flow keeps its approver (**Phase B check**:
  Haiku inventory of every bar approval's document type, amount and approver role; a test asserts each passes the
  matrix). The matrix is read-only in the app (changes by migration/seed; stated).
- **D10 — segregation of duties beyond the document.** Per-document SoD stays as built. Day 9 adds `sod_rules`
  (conflicting permission pairs with risk and mitigation) and a live conflict report per user and company. Starter rules
  (lead's list, finalised in Phase B against the seeded grants): user/role administration with any finance approval;
  supplier master maintenance with payment release; payment preparation with payment release; employee master
  maintenance with payroll approval; bank statement import with reconciliation sign-off; journal preparation with period
  close. Each conflict is shown "mitigated by per-document SoD (engine/API/DB)" where a document-level check exists, else
  "unmitigated"; a test requires zero unmitigated conflicts in the seed. Role editing is not built (Q7); the quarterly
  user access review is a manual key control whose evidence is the access report snapshot.
- **D11 — evidence without a new dependency (Q2).** `python-multipart` is not installed. Evidence files are uploaded as
  JSON `{filename, content_type, content_base64}` ≤ 2 MB; allowed types PDF, PNG, JPEG, CSV, TXT checked by magic bytes
  and extension; stored content-addressed (`sha256`) under `NSIMBE_EVIDENCE_DIR` (default `data/evidence/`,
  gitignored), never executed, filename sanitised; download with `Content-Disposition: attachment` and `nosniff`.
  Automated control results carry system evidence (the measured JSON), not files.
- **D12 — backup and restore (Q6).** `engines/backup`: SQLite online backup (`sqlite3.Connection.backup`, stdlib) to
  `NSIMBE_BACKUP_DIR` (default `data/backups/`, gitignored); `backup_history` records file, size, sha256, Alembic head,
  per-table row counts and a ledger fingerprint (count, max id, Σ debit — Day 8's D4 definition). **Verify** = restore
  the file into a temporary database, `PRAGMA integrity_check`, re-read head, row counts and fingerprint and compare →
  `verified` or `failed` with the difference. The UI says "Recoverable — restored and verified at <time>" only after a
  successful verify (PART 8.3); unverified backups say "Not yet verified". Restoring over the live database is a CLI
  script only (`scripts/restore_db.py`: refuses while the API is reachable, takes a safety backup first, verifies the
  source, swaps the file, verifies again); no API restores the live DB. SYS_ADMIN runs and verifies backups (no finance
  permission); FC, FD, GROUP_FD and AUDITOR read the history. Tests use temp DBs only.
- **D13 — what is not built (stated).** Year-end close and the P&L → retained-earnings transfer (Q5; Day 8 derives
  retained earnings b/f by date); `period_close_tasks` (D3); `approval_requests` (each document keeps its own approval
  state; the Day 3 queue lists them); `document_register`; role editing (Q7); multi-approver chains; tamper-evident hash
  chain on `audit_logs` (triggers only); group consolidation (Day 8 gap); restore through the API.

## Day 9 acceptance criteria

- AC1 **Period close** (`evaluate_period_close`): C0-C8; periods close in order; future periods cannot close; a closed
  period rejects every journal-producing route (C6); reopen per D8.
- AC2 **Controls** (`evaluate_control_status`): register per company (close controls + manual key controls), live
  status for a period, history of stored results; automated evidence JSON; manual tests: tester records sample, steps,
  result (`effective` / `deficient`) and evidence → submit → sign-off by a different user with `controls.signoff`
  (accept or return with reason; DB CHECK signer ≠ tester); a deficient signed-off test offers "Raise finding".
- AC3 **Audit log**: every Day 9 action writes `audit_logs` through `record_audit_event()` (new common engine function;
  the existing per-module helpers keep working); viewer with filters (company, user, action, entity, date range),
  entity trail (`entity_type` + `entity_id`, e.g. a journal: prepared → submitted → approved → posted with actors),
  CSV export (stdlib `csv`); company isolation (rows without a company — logins — visible to AUDITOR and SYS_ADMIN only);
  insert-only (D7).
- AC4 **Evidence** (D11): attach to control tests, findings, actions and compliance items; list, download, hash shown.
- AC5 **Audit findings**: raised by AUDITOR (title, severity, description, recommendation, links to a control, control
  test or close attempt, owner); owner responds with actions (due date, owner); actions completed with evidence; the
  auditor verifies and closes (DB CHECK closer ≠ owner; `findings.close` is AUDITOR only); status open → responded →
  remediated → closed; overdue actions flagged against the demo date.
- AC6 **Compliance calendar**: seeded obligations per entity (illustrative deadlines, labelled "not legal advice"; VAT,
  CIS and corporation tax figures remain out of scope — only their filing dates are listed): UK PAYE/RTI monthly, UK CIS
  monthly return, UK VAT quarterly, Companies House confirmation statement and annual accounts, CT600; DE UStVA monthly;
  AE VAT quarterly; plus the internal month-end close deadline per period linked to the period's status (completed when
  the period closes, read live). Occurrences generated for FY2026/27; complete with reference or evidence by an owner
  role; upcoming / due / overdue / completed computed against the demo date.
- AC7 **Approval matrix** (D9): read view per company; enforced in every hooked approve path; `validate_approval()`
  documented with inputs/outputs; tests per document type at both sides of each band boundary.
- AC8 **Roles, permissions, SoD** (D10): role × permission matrix, effective access per user and company, SoD conflict
  report, access review as a control test; **permission acceptance test**: for every state-changing route, every role
  without the route's permission gets 403 (or 404 under company isolation) and no row changes; for every approve route
  the preparer gets 403 `segregation_of_duties` (generated from route metadata — **Phase B check**).
- AC9 **Backup and restore** (D12): create, list, verify (restore into temp + compare), CLI restore; tests cover a
  corrupted file (verify `failed`), a mismatched head and a successful round trip.
- AC10 **Security**: permissions below judged per company; AUDITOR changes nothing except findings and access-review
  tests; SYS_ADMIN gets backups only; audit rows for every create/submit/approve/reject/sign-off/close/reopen/backup/
  verify/upload/export.
- AC11 **UI**: **Audit and Controls** (`/audit`, nav id `audit`) goes live: Period close, Controls, Audit log, Findings,
  Compliance calendar, Access and SoD (incl. approval matrix); Administration gains Backups. Loading, empty, error
  (retry) and permission-restricted states; 1920/1440/768/390 px without page overflow; keyboard operable; axe no
  serious/critical; close page usable at 390 px (control rows as cards, attempt button reachable).
- AC12 **Honesty (PART 8)**: automated controls evaluate the live ledger (no stored pass flags); compliance deadlines
  illustrative; approval thresholds synthetic; backups shown recoverable only after a verified restore; not-built list
  (D13) in KNOWN_LIMITATIONS.
- AC13 **Tests**: Pytest, Vitest, Playwright (4 viewports, axe) pass with actual output recorded; Days 1-8 suites still
  pass, and with them every earlier bar figure (A-H, the €2m contract, the £100,000 journal).

## Fixed decisions

- Same stack, interpreter and conventions as Days 1-8. Python `backend\.venv\Scripts\python.exe` (absolute path).
  Builders never point Alembic or the seed at `data/db/nsimbe.sqlite3`: temp databases only.
- One Alembic revision `0009_day9_audit_controls_close`, `down_revision` = Day 8's head (**Phase B check**; planned as
  `0008_day8_reporting_fpa`), written whole by P1. No ledger-table rebuild; no new journal source; no new chart account.
  Upgrade from a populated Day 8 DB keeps every row and trigger; downgrade works with no Day 9 rows.
- Money in integer minor units; `Decimal` only; frontend strings/BigInt (Day 7 convention). No new dependency (D11).
- Seed `day09.1`: control register, approval matrix, SoD rules, compliance obligations and FY2026/27 occurrences,
  permissions and grants. Workflow tables (attempts, tests, findings, backups) start empty (Day 6 convention).

### Permissions added on Day 9 (judged per company; grants **Phase B check** against Day 8's grants)
| code | granted to |
|---|---|
| `audit.read` (audit log, trails) / `audit.export` | GROUP_FD, FD, FC, AUDITOR |
| `controls.read` (register, live status, history, close page) | GROUP_FD, FD, FC, FM, AUDITOR |
| `controls.test` (record manual tests, evidence) | FC, FM, AUDITOR (access review only — enforced by control) |
| `controls.signoff` | GROUP_FD, FD, FC |
| `periods.close` | GROUP_FD, FD, FC |
| `periods.reopen` | GROUP_FD, FD |
| `findings.read` | GROUP_FD, FD, FC, FM, AUDITOR |
| `findings.raise` / `findings.close` | AUDITOR |
| `findings.respond` (actions, evidence) | FD, FC, FM |
| `compliance.read` | GROUP_FD, FD, FC, FM, HR_PAYROLL, AUDITOR |
| `compliance.complete` | FC, FM, HR_PAYROLL |
| `access.read` (permission matrix, SoD report, approval matrix) | GROUP_FD, FD, FC, AUDITOR, SYS_ADMIN |
| `backups.read` | GROUP_FD, FD, FC, AUDITOR, SYS_ADMIN |
| `backups.manage` (create, verify) | SYS_ADMIN |

## Tables (migration 0009, P1)

Builders may add columns, indexes or triggers with a reason; may not drop these. All `*_minor` integers.
- `control_register(id, company_id, code, name, pass_condition, description, control_type IN ('automated','manual'),
  category IN ('close','key'), evaluator NULL, parameters (JSON text), owner_role_code, due_working_day NULL, frequency,
  risk, sort_order, is_active, UNIQUE(company_id, code), CHECK automated ⇔ evaluator not null)`.
- `control_tests(id, control_id, period_id, close_attempt_id NULL, kind IN ('automated','manual'), result IN
  ('pass','fail','effective','deficient'), measured (JSON), sample_description, steps, status IN
  ('recorded','draft','submitted','signed_off','returned'), tested_by, tested_at, submitted_at)`; automated rows
  insert-only; `control_signoffs(id, control_test_id, decision IN ('accepted','returned'), comment, signed_by, signed_at,
  CHECK signed_by ≠ tester via trigger)`; `control_evidence(id, control_test_id, attachment_id NULL, description,
  added_by, added_at)`.
- `attachments(id, company_id, filename, content_type, size_bytes, sha256, storage_key, uploaded_by, uploaded_at)`
  insert-only.
- `period_close_attempts(id, company_id, period_id, attempt_number, result IN ('blocked','passed'), failing_controls
  (JSON text), attempted_by, attempted_at, UNIQUE(period_id, attempt_number))` insert-only;
  `period_close_signoffs(id, company_id, period_id, action IN ('closed','reopened'), close_attempt_id NULL, reason NULL,
  by_user_id, at, CHECK closed ⇒ attempt set, reopened ⇒ reason set)` insert-only.
- `approval_matrix(id, company_id, document_type, min_amount_minor, max_amount_minor NULL, approver_roles (JSON text),
  note, UNIQUE(company_id, document_type, min_amount_minor))` (trigger: bands of one type do not overlap).
- `sod_rules(id, code UNIQUE, name, permission_a, permission_b, risk, mitigation_document_check NULL)` (not in 5.2;
  holds D10's rules).
- `compliance_obligations(id, company_id, code, name, authority, frequency, due_rule, owner_role_code, note,
  UNIQUE(company_id, code))`; `compliance_calendar(id, obligation_id, company_id, period_label, due_date, status IN
  ('open','completed'), completed_by, completed_at, reference, attachment_id NULL, UNIQUE(obligation_id, period_label))`.
- `audit_findings(id, company_id, reference UNIQUE, title, severity IN ('low','medium','high'), description,
  recommendation, control_id NULL, control_test_id NULL, close_attempt_id NULL, owner_user_id, status IN
  ('open','responded','remediated','closed'), raised_by, raised_at, closed_by, closed_at, CHECK closed_by ≠
  owner_user_id)`; `audit_actions(id, finding_id, description, owner_user_id, due_date, status IN ('open','done'),
  completed_by, completed_at)`; `audit_evidence(id, finding_id, action_id NULL, attachment_id, added_by, added_at)`.
- `backup_history(id, file_name, size_bytes, sha256, alembic_revision, table_counts (JSON), ledger_fingerprint,
  created_by, created_at, verify_status IN ('not_verified','verified','failed'), verified_by, verified_at,
  verify_detail)`; identity columns frozen by trigger.
- Triggers per D7: `ledger_entries` closed-period insert (opening-balance waiver); insert-only `audit_logs`,
  `period_close_attempts`, `period_close_signoffs`, automated `control_tests`, `attachments`.
Not built: `period_close_tasks`, `approval_requests`, `document_register` (D13). Stated in the data dictionary.

## Engines (PART 6; UI-agnostic; DB session in, no HTTP; caller owns the transaction)
- `engines/audit/log.py`: `record_audit_event(session, *, actor_user_id, company_id, action, entity_type, entity_id,
  detail)`, `query_audit_log`, `entity_trail`, `export_csv`.
- `engines/controls/evaluators.py` (one function per evaluator, D5), `status.py`: `evaluate_control_status(session,
  control, period) -> ControlResult{code, passed, measured, message}`; `tests.py` (manual test workflow, sign-off);
  `evidence.py` (attachments, D11).
- `engines/close/period_close.py`: `evaluate_period_close(session, company_id, period_id) -> CloseEvaluation` (dry run,
  nothing stored), `attempt_close(session, user_id, company_id, period_id) -> CloseAttempt`, `reopen_period(...)`,
  `close_history(...)`.
- `engines/access/approval_matrix.py`: `validate_approval(session, *, document_type, company_id, amount_minor,
  approver_user_id, preparer_user_id) -> list[Reason]` and `require_approval(...)` (raises 403); `sod.py` (conflict
  report), `matrix.py` (role × permission, effective access).
- `engines/assurance/findings.py`, `compliance.py` (occurrence generation, status).
- `engines/backup/backup.py`: `create_backup`, `verify_backup`, `restore_backup_offline` (used only by the CLI script).
Errors: `DocumentError` (Day 3). Every workflow call writes `audit_logs` through `record_audit_event`. Nothing here
posts a journal.

## API contract (`/api/v1`; Day 1 error envelope; Day 3 conventions)
404 inaccessible; 403 `forbidden`; 403 `segregation_of_duties`; 403 `approval_limit_exceeded`; 409 `invalid_status`;
409 `period_already_closed`; 409 `earlier_period_open`; 409 `period_not_closable` (future); 422 `validation_error`;
422 `attachment_rejected`. Responses carry `allowed_actions`; lists `{items, total}`.

| Area | Endpoints |
|---|---|
| Close | `GET /period-close?company_id=&period_id=` (live evaluation + attempts + sign-offs), `POST /period-close/attempts` `{company_id, period_id}` → 201 `{result, controls[], period_status}`, `GET /period-close/attempts/{id}`, `POST /periods/{id}/reopen` `{reason}` |
| Controls | `GET /controls?company_id=&category=`, `GET /controls/{id}?period_id=` (live status + history), `GET/POST /control-tests`, `GET /control-tests/{id}`, `POST …/{id}/evidence`, `…/submit`, `…/signoff`, `…/return` `{reason}` |
| Evidence | `POST /attachments` (JSON base64, D11), `GET /attachments/{id}`, `GET /attachments/{id}/download` |
| Audit log | `GET /audit-logs?company_id=&user_id=&action=&entity_type=&date_from=&date_to=`, `GET /audit-logs/export`, `GET /audit-trail?entity_type=&entity_id=` |
| Findings | `GET/POST /audit-findings`, `GET /audit-findings/{id}`, `POST …/{id}/actions`, `POST /audit-actions/{id}/complete`, `POST …/{id}/evidence`, `POST /audit-findings/{id}/respond`, `…/close` |
| Compliance | `GET /compliance-calendar?company_id=&date_from=&date_to=&status=`, `POST /compliance-calendar/{id}/complete` `{reference, attachment_id?}` |
| Access | `GET /access/role-permissions`, `GET /access/users?company_id=`, `GET /access/sod-conflicts?company_id=`, `GET /approval-matrix?company_id=` |
| Backups | `GET /backups`, `POST /backups`, `POST /backups/{id}/verify` |
`frontend/src/types/audit.ts` (written by P8 from this contract) is the response-shape contract.

## Frontend contract
- **Audit and Controls** (`/audit`, nav id `audit` becomes live): `/audit/close` (company + period picker in the URL;
  control cards with status, measured values, owner, due day and a link to where the item is fixed — CC6 → the
  revaluation page, CC8 → the suspense register, CC2/CC3 → banking; "Attempt close" with a confirmation naming the
  period; attempt history with per-control results; closed banner with who and when; reopen for FD with reason),
  `/audit/controls` (register, control detail, manual test form, sign-off), `/audit/log` (filters, trail, export),
  `/audit/findings` (list, detail, actions, evidence, close), `/audit/compliance` (calendar list by month with status in
  words; complete form), `/audit/access` (role × permission matrix, user access, SoD conflicts, approval matrix).
  Administration gains `/admin/backups` (list, create, verify; "Recoverable" only when verified).
- Test ids: `close-control-<ID>-status` / `-name` / `-condition` / `-measured`, `close-attempt-<n>-result`,
  `close-attempt-<n>-failing`, `close-period-status`, `trail-row-<n>`, `finding-<ref>-status`,
  `compliance-<code>-<period>-status`, `backup-<id>-verify-status`, `sod-conflict-<user>-<rule>`.
- Status always in words (never colour only); 390 px: control rows and the matrix collapse to cards (Day 6 card-list
  pattern); money from strings/BigInt.

## Pieces and file ownership

Git: builders and critics run **no state-changing git commands**. The lead stages explicit paths only (never `-A` or
`.`; never `LICENSE`, `docs/test-evidence/day-05/*` or another day's files).
**Suite lock:** every full Pytest, Vitest or Playwright run goes through
`<build-notes folder>\run_locked_d6.py`
(never take another session's live lock). `pytest -n 3`; Vitest `--maxWorkers=3`. One Playwright run at a time. A run in
a separate worktree needs `npm ci` in that worktree's frontend first. Check ports 8100-8102 / 5174-5176 and other
projects' 8765 / 8795 before a run. Never two builders on the same files at the same time; hand-overs (App.tsx,
navigation.ts, earlier engines' approve functions) are logged.

| Piece | Owner files | Depends on | Volume help (Haiku) |
|---|---|---|---|
| P0 Cross-day close hardening | `engines/projects/` take-on date rule (B6-P1-3 → `FIRST_OPEN_DATE`), `engines/payroll/runs.py` pay-date period check (B7-P2-1), `engines/banking/accounts.py` + `demo_data/banking.py` `audit=False` seeding path (B4-P3-3), their existing tests | Day 8 head | — |
| P1 Schema, models, permission codes | `backend/migrations/versions/0009_day9_audit_controls_close.py` (whole), `backend/app/models/{controls,close,assurance,backup}.py`, `models/__init__.py`, `permissions/codes.py` (constants only), `tests/test_d9_schema*.py`, migration-head/table/trigger pins in older tests | Day 8 head, P0 (seed path) | — |
| P2 Controls and close engine; close world; bar H close | `engines/controls/{__init__,evaluators,status}.py`, `engines/close/**`, `engines/audit/**`, `tests/close_world.py`, `tests/test_close_*.py`, `tests/test_controls_eval*.py`, `tests/test_d9_bar_h.py`, `scripts/build_close_world_db.py` (+ the `h_world` split if needed, logged) | P1; P6's register (a fixture builds the same register until P6 lands) | — |
| P3 Assurance engines | `engines/controls/{tests,evidence}.py`, `engines/assurance/**`, `tests/test_control_tests*.py`, `test_evidence*.py`, `test_findings*.py`, `test_compliance*.py` | P1, P2's `record_audit_event` signature (fixed in P2's first pass, copied to the brief) | compliance rule tables |
| P4 Access, approval matrix, SoD | `engines/access/**`, one-line `require_approval` hooks in the earlier approve functions (Days 2-7, listed in D9; logged), `tests/test_access_*.py`, `test_approval_matrix*.py`, `test_d9_bar_approvals.py` | P1, P6's matrix (fixture until then) | bar-approval inventory (document, amount, approver role) |
| P5 Backup and restore | `engines/backup/**`, `scripts/backup_db.py`, `scripts/restore_db.py`, `tests/test_backup*.py`, `.gitignore` (data/backups, data/evidence) | P1 | — |
| P6 Seed `day09.1` and data quality | `demo_data/{controls.py,day9_access.py,compliance.py,validation_day9.py}`, seed registration in `seed.py`/`__init__.py`, `tests/test_seed*.py`, `test_data_quality*.py`, seed/permission pins, `DEMO_DATA_SPECIFICATION.md` | P1 | obligation rows, matrix rows |
| P7 Day 9 API | `api/{close,controls,audit,findings,compliance,access,backups,attachments}.py`, matching `schemas/` and `services/`, `permissions/**` (except P1's constants), `main.py`, `tests/test_api_d9_*.py`, `tests/test_d9_permission_matrix.py` (AC8), `api_factories.py`, `test_docs_openapi.py` (`DAY9_ROUTES`), `docs/api/openapi.json` | P2-P6 | OpenAPI descriptions |
| P8 Frontend Close and Controls | `frontend/src/features/audit/close/**`, `features/audit/controls/**`, `services/auditApi.ts`, `types/audit.ts`, audit entries in `App.tsx` and `app/navigation.ts`, tests beside them | P7 contract | test scaffolding |
| P8b Frontend Audit log, Findings, Compliance, Access, Backups | `features/audit/{log,findings,compliance,access}/**`, `features/admin/backups/**`, their routes in `App.tsx` **after P8's builder pass**, tests beside them | P7; P8 r1 builder done | test scaffolding |
| P9 Integration, e2e, scripts | `frontend/tests/e2e/**` (new `28-d9-screens.spec.ts` (Day 9 screens at 4 viewports before the close, axe, keyboard, states, restricted roles; one-time non-ledger actions at desktop-1920: a manual control test and sign-off on a **November** period, a finding with an action and evidence, a compliance completion, a backup + verify into a temp backup dir), `29-close-journey.spec.ts` (D1 project `d9-close`: C0, EUR statement import, attempt 1, auditor raises a finding on attempt 1, E-J1 approve, H-J5 prepare/approve, attempt 2, C8, C9, finding closed with attempt 2 as evidence), `30-after-close.spec.ts` (D1 `d9-after-*` at 4 viewports: C5 status, C6 browser rejection, C7 statements = H), `support/d9.ts`), `frontend/playwright.config.ts` (projects, `testIgnore`, dependencies), `scripts/**`, `docs/test-evidence/day-09/**` (spec numbers **Phase B check**) | P1-P8b | evidence register rows |
| P10 Reference docs | `DATABASE_DESIGN.md`, `docs/database/**`, `API_SPECIFICATION.md`, `docs/video-series/video-09-controls.md`, `VIDEO_EVIDENCE_REGISTER.md`, `docs/enterprise/day-09-grc-comparison.md` (ServiceNow GRC and Diligent: every vendor statement carries a source URL and retrieval date, or is flagged "unsourced") | P1-P9 | data-dictionary rows, endpoint tables |

The stage lead owns `README.md`, the Day 9 section of `PROJECT_STATUS.md`, `KNOWN_LIMITATIONS.md` (controls, close,
audit, backup sections), `ARCHITECTURE.md`, `CHANGELOG.md`, `FINANCIAL_RULES.md` (close rules), `TEST_STRATEGY.md`,
`docs/architecture/day-09-plan.md` and `docs/stage-reports/day-09*.md`.

Waves: W1 P0 → P1 → W2 P2, P3, P4, P5, P6 (P3 after P2's first builder pass fixes `record_audit_event`; P4's hooks touch
Days 2-7 engines only, never P0's files) → W3 P7 → W4 P8 then P8b → W5 P9, P10 → gate. Haiku does the volume rows named
above under the owning piece's builder; it never makes a financial, accounting or design decision.

### E2E ordering rules (shared e2e DB)
- Specs 10-28 run in the four viewport projects with October **open**; spec 28 changes nothing in MCUK October (its
  control test is on November; its finding, compliance item and backup touch no ledger row).
- Spec 29 (`d9-close`, desktop-1920, once) is the only place Day 9 changes October: EUR statement import, E-J1 approval,
  H-J5, two close attempts. It asserts C0 at its start and fails fast with a clear message if the inherited state
  differs (e.g. an earlier spec left a non-bar October journal).
- Spec 30 (`d9-after-*`, four viewports) only reads, except one refused October journal attempt per viewport (nothing
  saved, asserted).
- Day 10 is told: October is closed after spec 29; post-close specs join the `d9-after-*` chain.

## Process (Phase B)

- GAUNTLET LIMITS block (0A.4) pasted verbatim into every builder and critic prompt (via a Day 9 common brief in the
  shared notes folder); 7-round cap per piece; a round stops under rule 2 only with actual Pytest and Vitest output;
  round 7 without rule 2 → one escalation in `PROJECT_STATUS.md` and a message to the launching session.
- Builders run their piece's targeted tests plus older test files their piece touches, and ruff. Critics are new and
  blind each round, run the piece's tests and probe edge cases in a temporary folder.
- **Rule 2b (the product owner's Day 7 decision, carried forward):** after a wave's critics, the lead runs one integrated full
  Pytest + Vitest on a frozen snapshot of the tree through `run_locked_d6.py`; that run is the rule-2b evidence for
  every piece in the wave, logged in `day-09-rounds.md` as an amendment. If it fails, every affected piece goes another
  round (counted against its cap).
- Logs: `docs/stage-reports/day-09-rounds.md` (every round, rule 8), `day-09-backlog.md` (non-blocking).
- Gate (14.3): every piece stopped under rule 2; every row C0-C9 matched at engine, API and browser level; full Pytest,
  Vitest and Playwright (all 4 viewports + the D1 projects, axe) pass. Report `docs/stage-reports/day-09.md` with the
  gate result, bar-match table and actual counts; evidence `docs/test-evidence/day-09/`. Board ticket → Done with
  `--evidence` = the report; message the launching session with the commit and the report path.

## Phase B checks (at GO, before the plan binds)
1. Day 8's head revision, table/trigger counts, seed version, permission and grant counts; Pytest/Vitest/Playwright
   counts; Day 8's last spec number (planned 27 → Day 9 specs 28-30); Day 8's Playwright project layout (8102/5176 pair).
2. Shared e2e DB after Day 8's gate run (read-only copy): exactly the 23 `before_attempt_1` journals in MCUK October;
   E-J1 `pending_approval`; BT-1004 suspense item open and 2900 = D-J2's amount; **BA-UK-GBP-01's D reconciliation
   `closed` (signed off) with difference 0 and reconciled ledger = current 1010** (else CC2 also fails attempt 1 — a bar
   mismatch to resolve before building); no EUR statement on BA-UK-EUR-01; P01 open; C7's "TB = H exactly after E-J1
   and H-J5" holds (no non-bar October journal).
3. CC4/CC5 on the before-attempt-1 state: Day 4's `subledger_balance` (carrying-amount aware after Day 5?) equals 2100
   and 1100 before E-J1 and after it, with L1-L9 posted as manual journals carrying counterparty dimensions.
4. E-J1 approval after Days 7-8 postings: `approve_fx_revaluation`'s stale check passes (Day 8's `h_world` already
   approves it after SC-J1/H-J1..H-J4 — confirm).
5. Day 4's statement import accepts BA-UK-EUR-01 with closing €750,000.00 (D4), and its side effects (unmatched rows)
   touch nothing a later spec reads.
6. `h_world` can stop before E-J1 approval and H-J5 (D2); Day 4's suspense-clearance permissions for FM prepare / FC
   approve (D6).
7. Bar-approval inventory for D9 (every approval in A-H journeys: document type, functional amount, approver role).
8. New triggers vs existing tests: full Pytest with the closed-period ledger trigger and insert-only `audit_logs`
   (seed path B4-P3-3; any test that deletes or updates audit rows).
9. Route → permission metadata available for AC8's generated test.
10. Day 8 backlog items touching Day 9 (B8-L-1 recorded; others).

## Risks
1. **Inherited shared-DB state** (Day 8's D1 and Day 4's sign-off) — Phase B check 2; spec 29 asserts C0 first.
2. **Ordering**: closing October inside the viewport projects would break specs 10-27 — D1 moves the close after all
   four viewports; an earlier failure skips the close specs.
3. **CC2/CC3/CC4/CC5 at attempt 1** must pass for the bar's "blocked by exactly CC6 and CC8": any evaluator that reads a
   stale snapshot, a missing statement or pre-Day 5 carrying amounts would add a failing control (blocking, never
   downgraded). The close world proves the evaluators before the browser.
4. **Approval-matrix hooks touch ten approve paths in Days 2-7** — regression risk; thresholds sit above every bar
   approval; Days 2-8 suites are the guard.
5. **New triggers** could break older tests (Phase B check 8).
6. **Scope size**: twelve scope items; D13 keeps the not-built list explicit rather than shipping thin versions.
7. **Machine load**: five wave runs plus a gate; Playwright now has nine projects (four viewports, close, four after).
8. **Vendor claims** (ServiceNow GRC, Diligent) must be sourced or flagged (Day 7's P8 precedent: a claim worded beyond
   its source was upgraded to blocking).

## Open questions for the product owner (each with the default used if unanswered at GO)
- **Q1 (D1)** Close October in the shared e2e DB as the very last Playwright step (a `d9-close` project that runs after
  all four viewports, then post-close checks at four viewports), with engine/API proof in an isolated close world?
  **Recommended / default: yes.** (Alternative: close only in an isolated fourth backend pair; the shared DB would then
  never show H's close.)
- **Q2 (D11)** Evidence uploads as base64 JSON (≤ 2 MB, PDF/PNG/JPEG/CSV/TXT) with no new dependency, or add
  `python-multipart` for standard multipart uploads? **Default: base64 JSON, no new dependency.**
- **Q3 (D8)** Build reopening of a closed period (FD or Group FD, reason required, not the person who closed it, latest
  closed period only; tested in isolated DBs, never in the shared e2e DB)? **Default: yes.**
- **Q4 (D9)** Synthetic approval thresholds: approvals up to £1,000,000 (MIEG €1,150,000; MPME AED 4,600,000) keep
  today's approver roles; above that only FD or Group FD may approve; enforced in every approve path; matrix read-only
  in the app. **Default: yes.**
- **Q5 (D13)** Year-end close (P&L → retained earnings at period 12) is not in Day 9's bar and no year end falls in the
  demo window. **Default: not built on Day 9; stated in KNOWN_LIMITATIONS.**
- **Q6 (D12)** Backups created and verified (restored into a temporary database and compared) in the app by the System
  Administrator; restoring over the live database only through a CLI script with the server stopped. **Default: yes.**
- **Q7 (D10)** No role editing in the app on Day 9 (Administration stays read-only); access is governed by a live SoD
  conflict report and a quarterly access review recorded as a control test. **Default: yes.**
- **Q8** Video 9 recorded from a close-world database (`scripts/build_close_world_db.py`), so the blocked → resolved →
  closed sequence can be shown live. **Default: yes.**

## Phase B adjustments (2026-12-01, binding)

Checked against Day 8's commit 79b624c, `docs/stage-reports/day-08.md` and its backlog, and read-only copies of Day 8's
gate-run-4 databases (the shared e2e DB and the H-world DB, copied from the run folder `nsimbe-e2e-fICyNd`).

1. **Day 8 head**: migration `0008_day8_reporting_fpa` → Day 9's `down_revision`. 98 tables, 315 triggers, 85
   permissions, 369 grants, seed `day08.1`, data quality 35 PASS / 0 FAIL / 30 N/A, 46 chart accounts all mapped (a new
   account would need a mapping; Day 9 adds none). Gate counts: Pytest 4090, Vitest 45 files / 1004, Playwright
   1462 / 0 / 66. Last spec 27 → Day 9 specs **28, 29, 30**. Three server pairs exist (8100/5174, 8101/5175 Day 6,
   8102/5176 Day 8); Day 9 adds none.
2. **Shared e2e DB** (gate run 4): exactly 23 posted MCUK October journals = `before_attempt_1.posted` (L5 =
   MJ-UK-2026-10-0006 = G-J2; SC-J1 = AP-UK-2026-10-0006; H-J1..H-J4 = MJ-UK-2026-10-0007..0010). E-J1 =
   FX-UK-2026-10-0001 `pending_approval`, revaluation FXR-UK-2026-10-01 `proposed`, prepared by harriet.lowe. Suspense
   item BT-1004 `open`, £2,400.00, opened 2026-10-31; 2900 = Cr £2,400.00. **BA-UK-GBP-01 reconciliation `closed`**,
   unreconciled difference 0, adjusted ledger 160,859,713 = 1010 ledger now (CC2 passes at attempt 1). BA-UK-GBP-02
   (1011, Day 7) has an October statement and an `in_progress` reconciliation: not a bar control (CC2 names 1010
   only), stated. No statement on BA-UK-EUR-01 (D4 needed). MCUK P01 and P02 open, P03 future. Holding H's full set
   after E-J1 + H-J5, the shared DB's TB will equal H's closing TB exactly (C7 without derivation).
3. **CC4/CC5 — defect found, decision D14.** Before E-J1, Day 4's `subledger_balance` equals the control accounts
   (2100: −91,482,590; 1100: 25,980,000 = H closing − E-J1's effect). After E-J1 (H-world copy) the ledger moves by the
   revaluation (2100 −91,500,645; 1100 26,175,000) but `subledger_balance` does not (it ignores posted revaluation
   adjustments), so CC4 and CC5 would fail attempt 2 and Day 4's balance-sheet reconciliation already shows a false
   difference after any revaluation. Day 3's DQ check (`_revaluation_adjustments`) and `engines/carrying.py` include
   them. **D14: P0 fixes `subledger_balance` for 2100 and 1100 to add the adjustments of POSTED revaluation lines on that
   account with a revaluation date ≤ as_at** (cross-day change, logged). CC4/CC5 then use it unchanged.
4. **E-J1 approval after Days 7-8 postings** works: Day 8's `h_world` approves it (richard.ashworth) after SC-J1 and
   H-J1..H-J4. In the shared DB Day 9 uses alison.crowther (FD; holds `fx.revaluations.approve`).
5. **EUR statement (D4)**: Day 4 mapping 4 exists for BA-UK-EUR-01; import requires opening + rows = closing. Spec 29
   and `close_world` import: opening = the 1020 EUR ledger balance at 2026-09-30 read through the API, one row = K-J2's
   EUR receipt (amount and date from `scenario-day5-eur-2m-contract.yaml`, synthetic transaction id labelled), closing
   = `inputs.eur_bank_statement_closing_eur_minor`. The rows stay unmatched (no reconciliation session); nothing later
   reads them.
6. **Close world (D2)**: `h_world` already exposes `h_before_template` (H's `before_attempt_1` state) — `close_world`
   uses it; **no change to `h_world.py`**. H-J5: FM prepares (`bank.reconciliations.prepare`: FM, TREASURY_ANALYST),
   FC approves (GROUP_FD, FD, FC) — D6's actors hold.
7. **Approval matrix (D9)**: the largest bar approval is SC-J1 £880,000. The opening-balance journal (£2,128,350) has its
   own approve permission and is **not** a matrix document type (manual journals = source `manual` only). P4's Haiku
   inventory confirms every journey approval against the bands.
8. **AC8 permission test**: per-company permissions are checked inside services (no route-level metadata), so the test
   holds a declared route → permission table and asserts it covers every non-GET route in `docs/api/openapi.json`.
9. **Day 8 hand-over**: the shared DB holds an issued October pack; after E-J1 and H-J5 it must show "the ledger has
   changed since this pack was issued" (Day 8 D4) — spec 30 asserts it. Budgets, forecasts and the November pack in
   review are untouched by Day 9.
10. **Working tree**: 13 Day 1-7 Vitest files show as modified with line-ending-only differences (Day 8 note); Day 9
    never stages them, `LICENSE` or `docs/test-evidence/day-05/`.
