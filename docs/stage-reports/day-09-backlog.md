# Day 9 backlog (non-blocking findings)

Logged under gauntlet limit 5: non-blocking findings do not earn a round. IDs `B9-P<piece>-<n>`.

| ID | Piece | Finding | Proposed handling |
|---|---|---|---|
| B9-P0-1 | P0 | `test_the_cut_off_is_the_revaluation_date` checks 40 days before the as-at date only; no probe at revaluation_date − 1 / revaluation_date | Add both boundary checks |
| B9-P0-2 | P0 | No direct test of D14 for proposed/rejected revaluations, another company, or a part settlement after a revaluation (critic's probe shows correct behaviour) | Add tests |
| B9-P0-3 | P0 | B6-P1-3 take-on rule is engine-only; Day 6's DB trigger still accepts a take-on dated in a closed post-go-live period by raw SQL | KNOWN_LIMITATIONS; add the go-live date to the trigger later |
| B9-P0-4 | P0 | Date literals 2026-09-30 / 2026-10-01 in extended payroll/project tests (not bar figures) | Read FIRST_OPEN_DATE |
| B9-P1-1 | P1 | Ledger closed-period trigger waives source `opening_balance` for any non-open period (closed or future), wider than Day 4's "last closed period" rule (engine still enforces it) | Narrow the waiver to the last closed period |
| B9-P1-2 | P1 | The trigger checks the period's status, not that `gl_date` lies inside that period (raw SQL on a crafted draft only) | Add a `gl_date BETWEEN start_date AND end_date` check |
| B9-P1-3 | P1 | A backup whose verify `failed` can never be re-verified (verify once, by design) | Accepted: create a new backup; stated in KNOWN_LIMITATIONS |
| B9-P1-4 | P1 | An audit finding's owner can be changed until it is closed (closer ≠ owner checked at closing) | Freeze owner once responded |
| B9-P5-1 | P5 | `backup.py:178` an uncreatable/unwritable backup dir raises a raw OSError (the API would return 500) | Wrap as DocumentError `backup_dir_unusable` 422 (P7 may map it) |
| B9-P5-2 | P5 | `backup.py:383` restore: `os.replace` PermissionError when another process holds the target is not wrapped in RestoreError (script shows a traceback; target untouched) | Wrap it |
| B9-P5-3 | P5 | `backup.py:381-383` stale -wal/-shm removed before the swap; if the swap then fails, un-checkpointed frames are lost (safety backup exists) | Remove them only after the replace succeeds |
| B9-P5-4 | P5 | `backup.py:286` no guard that `file_name` has no path separators (engine-written and frozen, so not exploitable today) | `Path(name).name == name` guard |
| B9-P5-5 | P5 | A failed verify is final (same as B9-P1-3) | Accepted; stated |
| B9-P2-1 | P2 | CC6 passes any posted revaluation even if new foreign-currency items arose after it; CC7 ignores a draft/pending October payroll run (plan D5 semantics) | Consider "revaluation not stale" and "no unfinished run" conditions |
| B9-P2-2 | P2 | CC3 compares the ledger at the statement's end date, not period end; a EUR movement after the statement date in the period goes unchecked; requires the statement to end inside the period | Compare at period end; require statement end = period end |
| B9-P2-3 | P2 | MPME's close is not exercised (only its register bindings); MIEG's blocked close is | Add an MPME attempt test |
| B9-P2-4 | P2 | Control result messages are not stored (no column); history shows measured JSON only | Add a message column in a later migration |
| B9-P3-1 | P3 | `evidence.py:64-78` Windows reserved names (CON, NUL, COM1, LPT1, AUX) pass filename sanitising (display name only; storage is by hash) | Prefix or reject reserved names |
| B9-P3-2 | P3 | `open_attachment`/`get_attachment` take no company_id; cross-company refusal relies on the caller using `require_attachment` | P7 requirement (carried into the brief) |
| B9-P3-3 | P3 | Storage key with the wrong 2-character prefix → 404 `attachment_file_missing` rather than `attachment_integrity_failed` (still refused) | Report as integrity failure |
| B9-P3-4 | P3 | No length caps on compliance reference, test steps/sample, comments | Cap in API schemas (P7) |
| B9-P3-5 | P3 | Engine does not check a finding/action owner has access or `findings.respond`; an auditor could own and complete an action | P7 requirement (carried into the brief) |
| B9-P3-6 | P3 | Finding reference numbering is read-then-write (safe on SQLite + UNIQUE) | Sequence table if multi-writer |
| B9-P3-7 | P3 | Role checks for compliance completion and AUDITOR-only access-review tests left to the API | P7 requirement |
| B9-P2-5 | P2 (lead) | The close does not block on documents still pending with an October date (bar CC1-CC9 only); after the close they cannot post (409 `period_not_open`) and must be re-dated | KNOWN_LIMITATIONS; a non-gating "pending documents" warning on the close page later |
| B9-P2-6 | P2 | Structural counts typed in test_d9_bar_h (7 passing controls, 9 results, 29 TB rows, 15 P&L, 20 BS/CF, 9 figures) and CC1-CC9 used as selectors; values equal the YAML | Use len() of the YAML lists |
| B9-P2-7 | P2 | CC3 passes with "no foreign-currency bank account" if its binding is emptied; deactivating a close control removes it from the gate; `control_register` changes are not audited or protected | KNOWN_LIMITATIONS; audit register changes / make close controls immutable |
| B9-P2-8 | P2 | CC6 passes on revaluation status `posted` without checking its journal's status (unreachable through the app) | Also require journal `posted` |
| B9-P4-1 | P4 | `ap/invoices.py` hook amount = `functional_total_minor`; a foreign-currency invoice with a rounding-residue line posts a journal 1 minor unit larger | Use the posted journal's total debit |
| B9-P4-2 | P4 | SoD rule "journal preparation with period close" marked mitigated by approver ≠ preparer, which does not stop the preparer closing the period (plan D10 wording) | Reword the mitigation or add a close-time check |
| B9-P4-3 | P4 | No upper band for `expense_claim_finance` (FD/GROUP_FD lack `expenses.finance.approve`): a claim above the threshold can never be approved | KNOWN_LIMITATIONS; grant or re-band later |
| B9-P4-4 | P4 | Not matrix-gated: AP credit notes, expense reimbursement batches, FX conversions, intercompany; the Day 3 approvals queue and `allowed_actions` ignore the matrix (an approve button can lead to 403 `approval_limit_exceeded`) | Extend D9; consult validate_approval in allowed_actions |
| B9-P4-5 | P4 | Manual-journal hook tested on GBP journals only (hook reads the stored functional total) | Add a EUR journal case |
| B9-P4-6 | P4 | SoD `mitigated` flag checks the mitigating function is importable, not that it refuses; behaviour is covered by Day 3's test_api_ap only | Behavioural test in P4's files |
| B9-P4-7 | P4 | Real MIEG €1,150,000 / MPME AED 4,600,000 thresholds proven through `validate_approval` only; hook functions proven with re-cut boundaries in MCUK | A real-function MIEG/MPME boundary case |
| B9-P4-8 | P4 | Stale comment `test_approval_matrix.py:117` ("close permissions belong to the Day 9 seed piece") | Correct it |
| B9-P4-9 | P4 | `test_d9_bar_approvals.py` hand-lists approver usernames (matching bar_journeys.py) and uses journal totals | Derive from the journeys' recorded approvals |
| B9-P6-1 | P6 | DQ "Audit log empty after the seed" and "Day 9 workflow tables empty" FAIL on any database in use (seed-time checks, as Day 2's ledger-empty check) | State in the DQ report header; scope to seed time |
| B9-P6-2 | P6 | DEMO_DATA_SPECIFICATION: the audit-log row lacks the "fails on a database in use" caveat the workflow row has; test_seed_day7 pin comments still say "(Day 8)" | Docs/comment fix |
- **B9-P1-5** (P1 r2 critic, non-blocking): no test forces a failure part-way through the 0009 downgrade DDL to prove the SQLite rollback; atomicity rests on `_begin_atomic`, as on Days 4-8.
- **B9-P1-6** (P1 r2 critic, non-blocking): the 0009 downgrade drops control_register, approval_matrix, sod_rules, compliance_obligations and open calendar rows as seed-owned configuration; if a later day adds a route that edits them, the drop becomes lossy — revisit the guard then.
- **B9-P8-1** (P8 r1 critic): "Raise finding" on a deficient control test links to `/audit/findings?raise=1&control_test_id=…`; works only once P8b's findings page reads the params (P8b briefed; P9 to cover).
- **B9-P8-2** (P8 r1 critic): if the attachment upload succeeds and adding the evidence link fails, the attachment is orphaned and a retry uploads it again (content-addressed storage dedupes the bytes).
- **B9-P8-3** (P8 r1 critic): the async client-side file check can finish after a very fast submit; the server re-checks every upload.
- **B9-P8-4** (P8 r1 critic): `Amount` takes `BigInt` from a JSON number; exact only up to 2^53 minor units.
- **B9-P7-1** (P7 r1 critic): cross-company isolation for write routes is tested per area, not by a generated test over every route.
- **B9-P7-2** (P7 r1 critic): findings contract beyond the plan: `POST /audit-findings/{id}/remediate` added; close takes no `close_attempt_id` (attempt links only at raise; spec 29 closes with a comment + attachment naming attempt 2); `ActionComplete.note` required; a finding whose owner is deactivated cannot be responded to (KNOWN_LIMITATIONS).
- **B9-P7-3** (P7 r1 critic): an all-company audit-log export is recorded with `company_id` NULL (visible to AUDITOR/SYS_ADMIN only); `GET /backups` and `/access/role-permissions` judge the caller's union of grants, so an FC of one company sees system-wide backup history and table row counts (KNOWN_LIMITATIONS).
- **B9-P4-10** (P4 r3 critic): fail-closed with an empty matrix is proven at `validate_approval`/`require_approval` level only; add one test through the manual-journal hook itself.
- **B9-P8b-1** (P8b r1 critic): in trail view the audit-log export link still sends actor/action/date filters that the trail ignores; the CSV can differ from the rows shown.
- **B9-P8b-2** (P8b r1 critic): the audit-log scope label says "and rows with no entity" for every auditor-capable role; only AUDITOR/SYS_ADMIN see entity-less rows (AC3).
- **B9-P8b-3** (P8b r1 critic): SYS_ADMIN (access.read, no controls.read) sees the access-review block as restricted while the rest of the Access page works.
- **B9-P8b-4** (P8b r1 critic): CSV/TXT evidence is checked client-side by extension and size only; a UTF-16 or NUL-bearing file is refused late by the server (error shown).
- **B9-P8b-5** (P8b r1 critic): finding detail shows "Control 12" / "Close attempt 3" (ids), not the control code or a link to the attempt.
- **B9-P8b-6** (P8b r1 critic): `features/audit/log/p8bFixtures.ts` is test data inside src (imported only by tests; not bundled); move beside the tests.
- **B9-P7-4** (P7 r2 critic): the SoD attacks in `test_d9_permission_sod.py` are hand-written per route; the `sod` flag in `tests/d9_routes.py` drives an exact-coverage assertion rather than generating the attack.
- **B9-P7-5** (P7 r2 critic): `POST /journals/{id}/post` and `POST /timesheets/{id}/self-bill` are neither flagged nor in `NOT_SOD`; add `post` to `APPROVAL_VERBS` and flag or excuse both (self-bill SoD is proven in Day 3's `test_api_contractors.py`).
- **B9-P9-1** (P9 r1 builder): no "Raise a finding" link from the close page or a close attempt; the finding form is reached at `/audit/findings?raise=1&close_attempt_id=<id>`.
- **B9-P9-2** (P9 r1 builder): the finding owner picker falls back to a typed user id for roles without `access.read` (the finance manager).
- **B9-P9-3** (P9 r1 builder): a journal dated in a closed period, entered in the browser, saves as a draft and is rejected on submit, leaving a `rejected` journal record (never posted).
- **B9-P9-4** (P9 r1 critic): `playwright.config.ts` — `d9-after-*` match spec 30 only and the viewport projects ignore only specs 29-30; a Day 10 post-close spec must be added to both (or the patterns widened to `3[0-9]-*`), or it would run before the close.
- **B9-P9-5** (P9 r1 critic): spec 29 types control identifiers (`CC6`, `CC1`), the count `of 9` and two 403 codes instead of reading them from the YAML (figures and failing sets are read from the YAML).
- **B9-P9-6** (P9 r1 critic): spec 30 tolerates one `rejected` October journal record per viewport (see B9-P9-3); it asserts nothing posts and the TB is unchanged.
- **B9-P9-7** (P9 r1 critic): spec 28 has leftover `void settled; void expectMeasuredApi` lines and a `getByRole('status', { name: '' })` locator.
- **B9-P8-5** (P8 r2 critic): `ControlsPage.tsx:104` (visible "Test N", aria-label "Open test N of <code>") and `AccessSections.tsx:213` keep aria-labels that contain the visible text only case-insensitively; prefer the visible text as the name.
