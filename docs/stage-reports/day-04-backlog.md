# Day 4 backlog (non-blocking findings)

Non-blocking critic findings, logged under GAUNTLET LIMITS rule 5. They did not earn a round.

## P5 Frontend Banking (round 1 critic)
- B4-P5-1 The "Nothing blocks sign-off" hint is shown to users without sign-off permission and while the session
  is pending sign-off; informational only (buttons follow `allowed_actions`).

## P0 Ledger (round 1 critic)
- B4-P0-1 `account_balance(..., transaction_currency=...)` signs an entry by `debit_minor > 0` rather than by
  its side; a foreign entry whose functional amount rounds to 0 would be counted as a credit. Revaluation lines
  (transaction 0) are unaffected. Sign by side.

## P1 Banking schema, import, matching (round 1 critic)
- B4-P1-1 An unquoted CSV row with more columns than the mapping (e.g. `1,234.50` unquoted) parses the first
  amount fragment without a row error; only the statement balance check refuses the file. Flag extra columns.
- B4-P1-2 Amount and date patterns accept non-ASCII digits (Arabic-Indic, full-width). Use `[0-9]`/`re.ASCII`.
- B4-P1-3 Control characters (NUL) accepted in bank transaction IDs and references. Refuse them.
- B4-P1-4 A bank account may be linked to any active asset GL account (even 1100); restrict to bank GL accounts
  (10xx) or at least refuse control accounts.

## P5 Frontend Banking (round 2 critic)
- B4-P5-2 Statement list "Start reconciliation" is gated on the client permission (the summary has no
  `allowed_actions`); the detail page uses the server's actions.
- B4-P5-3 Rows covered by a pending adjustment can be ticked for a manual match; the server refuses
  (`adjustment_pending`). Disable them in the UI.
- B4-P5-4 BSR explanation validated only as non-empty in the UI; the engine requires 5-1000 characters (422).
- B4-P5-5 BSR "Difference" column uses a bare minus while balances use Dr/Cr.
- B4-P5-6 The 390 px card mode of `RowList` is not unit-tested (jsdom is never narrow); covered by e2e only.
- B4-P5-7 Vitest fixtures reuse bar identifiers (BT-1005, PAY-UK-3310) with non-bar amounts; use neutral ids.

## P2 Banking workflow engine (round 1 critic)
- B4-P2-1 `reference_mismatch_count` counts a proposal again when a confirmed R2 match is undone and matching is
  re-run (3 for 2 rows). Count distinct (row, ledger line) pairs. Bar path unaffected.
- B4-P2-2 No automated test of a balance sheet reconciliation for a foreign-currency bank account (EUR on 1020);
  a probe showed the comparison in account currency is correct.
- B4-P2-3 A suspense clearance to 1100/2100 with an unknown counterparty is refused at approval, not preparation.

## P3 Seed and data quality (round 1 critic)
- B4-P3-1 `check_match_integrity` does not require the signed bank-side total of an active match to equal the
  signed ledger-side total (engines enforce it; a raw-SQL corruption is not reported).
- B4-P3-2 The same check does not compare `bank_transactions.status = 'matched'` with the existence of an active
  match item.
- B4-P3-3 The seed creates bank accounts through the engine (which audits) and then deletes those audit rows to
  keep `audit_logs` empty and the seed deterministic. Cleaner: an engine `audit=False` path for seeding. Exposes
  that `audit_logs` has no immutability trigger (Day 1 gap; Day 9 control).
- B4-P3-4 `validation_day3.DAY4_JOURNAL_SOURCES` includes "manual"; rename.

## P4 Day 4 API (round 1 critic)
- B4-P4-1 The approvals queue lists every `pending_signoff` session, including one whose blocking reasons
  reappeared after submit; its `allowed_actions` then has no `sign_off`. Apply `blocking_reasons` in the queue too.
- B4-P4-2 `StatementImportInput.file_name` is capped at 200 characters while the engine allows 255 (builder note).

## P7 Reference docs (round 1 critic)
- B4-P7-1 Video 4 script runs ~462 words for 150 s (engineering paragraph ~255 wpm) and the sign-off footage
  overlaps the unlimited-budget narration window; time and cut before recording.
- B4-P7-1 (round 2) Narration is ~514 words; demo shots 19-20 fall in the 95-120 s alternative slot.

## P7 Reference docs (round 2 critic)
- B4-P7-2 `API_SPECIFICATION.md` §13.6 intro says "a third person signs off"; the rule is signer ≠ preparer and
  ≠ submitter (the approver of the adjustments may sign off).
- B4-P7-3 Video 4 shot 15 lists the sign-off blockers without the `unreconciled_difference` (£2,330.00 before
  the adjustments post) that the API also returns.
- B4-P7-4 Video 4 calls harriet.lowe "Treasury Analyst, MCUK"; the seed has a group-scope Group Treasury Analyst.
- B4-P7-5 §13.1 "Lists" wording does not mention the unpaged mappings list and the BSR overview shape.

## P5 Frontend Banking (round 3 critic)
- B4-P5-8 "Start reconciliation" keeps its aria-label while showing "Starting..." (2.5.3 for that moment).
- B4-P5-9 `.code` is `whitespace-nowrap`; long user-typed statement references, session numbers or bank txn IDs
  in headings/cards outside the table scroll region could overflow at 390 px (seeded values are short).
- B4-P5-10 `ErrorState` prints the API message without a wrap guard.
- B4-P5-11 Strengthen the unit tests for accessible-name/visible-text and permission-code wrapping.

## P6 Integration, e2e (round 1 critic)
- B4-P6-1 A's BT-1005 "difference 0" is asserted from the API in the browser journey; the workspace has no
  per-match difference field (equal amounts are shown on both sides). Consider showing it.
- B4-P6-2 `17-d4-screens.spec.ts` types the bar ID BT-1004 into an explanation; derive it from the YAML.
- B4-P6-3 The ledger `bank_ref` check for B-J2/C-J2/G-J2 rows matches by bank txn ID and date only; add amount or
  journal number.
