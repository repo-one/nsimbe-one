# Day 4 stage report — Banking and reconciliation

Stage lead: Opus 5.5. Date: 2026-11-18. Bar: frozen **v2** (unchanged).
Plan and contract: `docs/architecture/day-04-plan.md`. Round log: `docs/stage-reports/day-04-rounds.md`.
Backlog: `docs/stage-reports/day-04-backlog.md`.

## Gate: PASSED (2026-11-18)

PART 14.3 stage 4, "Reconciliation works", and the 0A.4 conditions:
- Every piece stopped under gauntlet rule 2 (no blocking finding open after the lead's ruling; piece tests, Pytest
  and Vitest run in that round and passed). No escalations.
- The Day 4 bar items (0A.3) — **D** and **A (bank movement and reconciliation)** — match exactly, asserted from the
  bar YAML at engine, API and browser level (below).
- The 27 Playwright skips are by design: the Day 2, 3 and 4 bar journeys and the state-changing Day 4 screen steps
  run once per run in desktop-1920 (all projects share one database), and the 390 px touch-target test runs only at
  390 px.

## Bar match

What Day 4 asserts is fixed in the plan's "Exactly what Day 4 asserts" table. Every figure below is read from
`docs/financial-rules/bar/scenario-{D,A}.yaml` at run time; no test copies it.

| Bar item | Expected (YAML) | Result | Where asserted |
|---|---|---|---|
| D import | 11 rows imported; S03 (BT-1002) duplicate excluded (`duplicate_import`); opening + non-duplicate rows = stated closing | equal | engine `test_bank_matching_bar.py`, API `test_api_d4_bar.py`, browser `16-bank-bar-journey-d` (preview) |
| D auto matches (R1) | S01-L1, S02-L2, S06-L4, S08-L5, S09-L6 | equal | engine, API, browser |
| D reference mismatches (R2) | S04-L3, S10-L7 proposed, never auto-matched; manually matched with the two YAML reasons | equal | engine, API, browser |
| D fees / unmatched / timing | S07, S11 £70.00; S05 £2,400.00 to suspense; L8 unpresented £12,600.00; L9 in transit £9,800.00 | equal | engine, API, browser |
| D-J1 (2026-10-31, Posted) | 6500 Dr / 1010 Cr 2500 (BT-1006); 6500 Dr / 1010 Cr 4500 (BT-1010); totals 7000 = 7000 | equal line by line incl. `bank_ref`; approver ≠ preparer | P0 `test_d4_ledger.py`, engine `test_bank_bar.py`, API, browser (GL journal detail; rate via API — the GL screen shows no rate for functional-currency journals) |
| D-J2 (2026-10-31, Posted) | 1010 Dr / 2900 Cr 240000 (BT-1004) | equal line by line incl. `bank_ref` | same |
| D figures (14) | rows 11; duplicates 1; statement closing £1,611,397.13; ledger before adjustments £1,606,267.13; unadjusted difference £5,130.00; 5 auto pairs; 2 reference mismatches; fees 2 rows £70.00; unmatched 1 row £2,400.00; unpresented 1 £12,600.00; in transit 1 £9,800.00; adjusted ledger £1,608,597.13; reconciled bank £1,608,597.13; **unreconciled difference £0.00** | all 14 equal on the signed-off reconciliation (snapshot) | engine, API, browser (`figure-*` ids, all 14 YAML rows mapped) |
| D sign-off | by a second user; refused while a proposal, fee, unidentified item or pending adjustment is open or the difference ≠ 0 | enforced in engine, API (409 `reconciliation_blocked`, 403 SoD), UI (no button for the reconciler) | engine, API, browser |
| A (bank part) | BT-1005 −£108,750.00 matched to PAY-UK-3310 (A-J2 1010 line) by R1, difference £0.00; `bank_ref` BT-1005 on A-J2 line 3 | equal (difference asserted at engine and API level; the UI shows the R1 match with equal amounts) | engine, API, browser |
| `bank_ref` dimensions Day 3 left open | B-J2 → BT-1008, C-J2 → BT-1009, G-J2 stand-in → BT-1007 | equal (from the active match) | engine, API, browser |

Not asserted on Day 4, by plan: scenario H (opening TB and L-journals are inputs; H-J5 suspense clearance, CC2/CC8
and the close are Day 9; statements Day 8), G's payroll figures (Day 7), A's FX (Day 5).

No bar file was edited. No bar error is suspected.

### How the ledger side of D was created (lead decision, see the plan)
The seed stays empty of transactions. The bar journeys post, through the app: H's opening trial balance at
30 Sep 2026 via a new **opening-balance (take-on) journal** (closed take-on period only, balance-sheet accounts,
synthetic rate, FC prepares / FD approves); A-J2, B-J2, C-J2 via the Day 3 flows; L1, L2, L3, L8, L9 as manual
journals from H's YAML; and L5 as a **manual stand-in for payroll journal G-J2** (exact G-J2 lines) until Day 7.
**Day 7 must adopt the stand-in** (post G-J1, not G-J2 again) in the shared e2e database.

## What was built

- **Ledger (P0)** — sources `opening_balance`, `bank_charges`, `bank_suspense`, `suspense_clearance`; `bank_ref` on
  lines and ledger entries (tied by trigger); opening-balance workflow with its permission split; bank journals via
  `post_subledger_journal` (series `BK`); non-manual journals not reversible manually; `account_balance`.
- **Banking schema, import and matching (P1)** — 12 tables, 18 triggers; CSV parsing through saved mappings (no
  float), preview, import refusals (unbalanced, same file twice, overlapping period), R0 duplicates within and across
  statements; matching R1-R5 with tie-breaks, carry-forward, re-run; figures computed from the ledger.
- **Workflow (P2)** — manual matches (totals equal, reason), proposal confirm/reject, match reversal, fee and suspense
  adjustments (prepare, approve by another user, post, match), suspense register and clearance, submit and sign-off
  (neither preparer nor submitter; difference 0; snapshot; then frozen), balance sheet reconciliations.
- **Seed (P3)** `day04.1` — 7 bank GL accounts (chart 40), 15 bank accounts across the three entities with rules and
  a standard CSV mapping, 9 permissions / 25 grants; ledger empty. Data quality 24 PASS / 0 FAIL / 13 N/A.
- **API (P4)** — 34 routes; per-company permissions; SoD 403s; `allowed_actions`; `bank_ref` on journals and ledger;
  approvals queue extended; Day 3 bar walk shared in `tests/bar_journeys.py`.
- **UI (P5)** — Banking and Reconciliation destination: bank accounts (rules read-only, mappings), statement import
  with preview and balance check, reconciliation workspace (every figure, chips in text, proposals, manual match,
  adjustments preview/approval, sign-off), suspense, balance sheet recs; GL source labels and Bank ref column.
- **E2E (P6)** — D journey in the real UI by the demo actors (harriet.lowe reconciles, richard.ashworth approves and
  signs off); Day 4 screens at 4 viewports with axe, restricted, empty, group and keyboard states.
- **Docs (P7)** — database design §10, data dictionary (0 differences against the schema), ERD diagrams 4-5, API
  specification §13-15, Video 4 script (not recorded; vendor comparison flagged unsourced).

## Migrations
`0004_day4_banking_reconciliation` (down_revision `0003_day3_ap_ar_contractors`): rebuilds `journal_headers` (new
sources, one live opening-balance journal per company), adds `bank_ref` to `journal_lines`/`ledger_entries`, adds 12
banking tables and 18 triggers (103 triggers at head). Upgrade from a populated Day 3 database keeps every row and
trigger; downgrade to 0003 restores the 0003 schema exactly and is refused while Day 4 rows exist.

## Endpoints (new, `/api/v1`)
Bank accounts (list, get, create, update) and their mappings (list, create, update); bank statements (preview,
import, list, get); reconciliations (list, create + run matching, get, run-matching, manual matches, reverse match,
confirm/reject proposal, propose/approve/reject adjustment, submit, sign-off, reject sign-off); suspense items (list,
get, clearance prepare/approve/reject); balance sheet reconciliations (overview, prepare, review, reject) — 34 routes.
Changed: `/journals` (source `opening_balance`, `bank_ref` on lines), `/ledger` (`bank_ref`), `/approvals` (new kinds).
Full list with the nine PART 13 headings: `API_SPECIFICATION.md` §13.

## Test results (actual runs)

| Suite | Result | Run |
|---|---|---|
| Pytest (full, `-n 3`) | 2002 passed, 0 failed (7 warnings: httpx/Starlette deprecations) | P5 r3 critic (660 s), P6 critic (12 m 42 s), P7 r2 critic, 2026-11-18 |
| Ruff | check clean; format clean | P4 critic (209 files) |
| Vitest | 25 files / 459 passed, 0 failed | P5 r3 builder and critic, P6 critic |
| TypeScript / ESLint / build | clean / clean / OK (chunk-size warning) | P5 r3 critic |
| Playwright (installed Edge 157, 4 viewports) | **673 passed, 0 failed, 27 skipped by design (38.8 min)** | lead gate run, 2026-11-18 13:05-13:44 UTC; evidence `docs/test-evidence/day-04/` |
| axe | 501 scans, 0 serious/critical | same run |
| Seed CLI on a temp DB | 24 PASS / 0 FAIL / 13 N/A; `--reset` twice identical | P3 builder and critic |
| Data dictionary vs schema | 0 differences (53 tables, 663 columns, 192 FKs, 203 CHECKs, 76 indexes, 103 triggers) | P7 critics r1 and r2 |

## Gauntlet summary

| Piece | Rounds | Stop | Notes |
|---|---|---|---|
| P0 Ledger: sources, bank_ref, opening balances | 1 | Rule 2 | builder told to enforce the table rate before the critic; closed by the next green full run |
| P1 Banking schema, import, matching | 1 | Rule 2 | first migration run hit the gitignored dev DB (empty, harmless) |
| P2 Banking workflow engine | 1 | Rule 2 | |
| P3 Seed and data quality | 1 | Rule 2 | |
| P4 Day 4 API | 1 | Rule 2 | 34 routes mapped to the frontend's types |
| P5 Frontend Banking | 3 | Rule 2 | r1: only 9 of 14 D figures shown (plan amended); r3 reopened by the e2e: axe label/name mismatch, 390 px overflow |
| P6 Integration, e2e, scripts | 1 | Rule 2 | found the two P5 defects; builder stalled once (resumed) |
| P7 Reference docs | 2 | Rule 2 | r1: Video 4 spoke a rounded closing balance (figure ≠ bar) — fixed |

## Process notes
- A session restart and several stream-watchdog stalls interrupted agents; all were resumed with no work lost.
- One suite lock (`run_locked.py`, outside the repo) serialised every full Pytest, Vitest and Playwright run across
  parallel agents: no overlapping suite runs this stage (Day 3's main time sink).
- The e2e bar journey again found real UI defects (accessible names, 390 px overflow) that unit and API tests missed.

## Open for the product owner
- **Opening-balance journal and the payroll stand-in** (decision above): review that a take-on journal in the closed
  30 Sep 2026 period is acceptable, and note that Day 7 must adopt the G-J2 stand-in rather than post G-J2 again.
- **Transaction demo volumes** (PART 4.1: incl. 5,000 bank transactions) are still not seeded, for the same reason
  as Day 3 (they would break the empty-ledger starting points). Where and when?
- Video 4: the BlackLine comparison is unsourced; source it or cut it before recording.
- Carried: Rust/Cargo for Day 10; scrypt work factor before non-demo use; Video 2 and 3 vendor comparisons.
