# Day 2 backlog (non-blocking findings)

Non-blocking critic findings, logged under GAUNTLET LIMITS rule 5. They did not earn a round.

## P4 GL frontend (round 1 critic)
- B2-P4-1 "Start a new journal" link after a rejection uses `reloadDocument` (full page reload as a state reset) (`JournalFormPage.tsx`).
- B2-P4-2 Ledger controls take their state from the URL once; a later `?account=` change in the same mounted page leaves the form out of step with the data shown (`LedgerPage.tsx`).
- B2-P4-3 No Vitest axe or narrow-width checks; the 10-column journal entry table relies on its own horizontal scroll region at 390/768 px (Playwright covers layout).
- B2-P4-4 The journal form is hidden while cost centres or periods load; a periods failure silently drops the period note.

## P1 GL schema and engine (round 1 critic) — fix before sub-ledgers post through the engine (Day 3-5)
- B2-P1-1 Revaluation exemption (transaction 0, functional > 0) is not limited to foreign-currency lines (`validation.py`); a functional-currency line with transaction 0 skips the conversion check. Unreachable from the Day 2 API (it only writes transaction = functional).
- B2-P1-2 CHECK `approver_not_preparer` passes when `approved_by_user_id` is NULL; a raw-SQL status flip to `approved` with no approver could then be posted. Add `status NOT IN ('approved','posted') OR approved_by_user_id IS NOT NULL` and/or assert in `post()`.
- B2-P1-3 Headers in `pending_approval`/`approved` are editable by raw SQL (gl_date, totals, period) before posting; `ledger_entries` INSERT is not restricted at DB level. Application paths cannot do this.
- B2-P1-4 `parse_rate` rounds a rate with more than 4 dp instead of refusing it (latent; Day 2 writes only 1.0000).
- B2-P1-5 No test pins the `gl_access.py` permission matrix to the plan table (grants match by inspection).

## P4 GL frontend (round 2 critic)
- B2-P4-5 "New journal", the form and the ledger gate on `Me.permissions` (union across companies); a user who prepares only in MCUK still sees "New journal" under MIEG. The server answers 403 and the UI shows it. Needs per-company permissions in `Me` (e.g. `permissions_by_company`).
- B2-P4-6 "Submit for approval" on the form has no confirmation step and does not consult `allowed_actions` on edit (the server decides).
- B2-P4-7 Error summary takes focus only on the first failed attempt.
- B2-P4-8 Reject/reverse reason textarea lacks `aria-invalid`/`aria-describedby` for its validation message.
- B2-P4-9 Ledger account picker lists active accounts only; a link to an inactive account loads data but the select shows "Choose an account".
- B2-P4-10 `parseMoney` accepts "0,001" as 1 minor unit (leading "0," group).
- B2-P4-11 Unknown currency code falls back to 2 minor units (harmless on Day 2: functional currencies only, all 2 dp).
- B2-P4-12 An empty trial balance shows "Debits equal credits" above the empty state.

## P2 Seed and data quality (round 1 critic)
- B2-P2-1 Data-quality does not check each entity's functional currency (MCUK GBP, MIEG EUR, MPME AED) or timezone; the B-P2-1 remainder.
- B2-P2-2 `check_one_role_per_user` counts rows only; a user's role is not compared to the expected assignment in `people.py` (an SoD blind spot in the report; tests in `test_seed.py` pin assignments).
- B2-P2-3 `--reset` has no target guard beyond `NSIMBE_DATABASE_URL`; it wipes whichever database is configured (documented behaviour).
- B2-P2-4 Seed tests post journals by direct ORM writes (`post_journals_directly`) rather than the engine; the critic verified the engine path manually.

## P3 GL API (round 1 critic)
- B2-P3-1 `GET /projects` checks company access but not `projects.read` in that company (reference data; harden to per-company).
- B2-P3-2 Create refuses a GL date with no period (422 `period_not_found`, nothing saved) but accepts closed/future periods as drafts that are rejected at submit; two error shapes for related cases (as the plan specifies).
- B2-P3-3 Control characters (e.g. NUL) are accepted in descriptions; strip or refuse them.
- B2-P3-4 Engine error `journal_series_missing` (company outside UK/EU/ME prefixes) would surface as a 500; only reachable if a fourth entity is added.

## P6 Reference docs (round 1 critic)
- B2-P6-1 Video 2 enterprise narration (SAP S/4HANA, Oracle Fusion Cloud ERP) is general and unchecked against vendor documentation; source it or cut it before recording (the script says so).
- B2-P6-2 `VIDEO_EVIDENCE_REGISTER.md` quotes a pytest duration ("3 min 5 s") that varies by machine load; re-read counts and times from a fresh run before filming.

## P5 Integration, e2e, scripts (round 1 critic)
- B2-P5-1 The bar journey runs only in the desktop-1920 project and the journal-detail screen checks skip when no journal exists; a filtered or single-viewport run would leave journal detail untested without failing. Make the dependency explicit or fail loudly in a full run.
- B2-P5-2 The journey hard-codes the `£` symbol and the "2 journals" count, both derivable from the bar YAML (currency GBP, two journals).
- B2-P5-3 `06-navigation.spec.ts` derives live destinations from `navigation.ts` (partly self-referential; mitigated by pinned counts 14 / 3 / 11).
- B2-P5-4 `scripts/**` are unchanged on Day 2; they work as they are (setup installs the new pins; reset-db reaches head 0002 and seeds day02.1).
