# Day 4 plan and contract (stage lead)

Status: binding for every Day 4 builder and critic. Only the stage lead edits this file.
Spec sources: `MASTER_BUILD_PROMPT.md` PART 0A, 4.3 (D, A), 5.2 (Banking and
reconciliation), 5.3, 6 (Banking engine), 7, 8, 9 Day 4, 12, 13, 14.2 (International invoice: payment → bank
transaction → reconciliation), 14.3; `APPLICATION_BUILDING_STANDARD.md`; `docs/architecture/day-01-plan.md`,
`day-02-plan.md`, `day-03-plan.md` (still binding where Day 4 does not change them).

## The bar (frozen, v2) — never edit `docs/financial-rules/bar/`

Day 4 bar items (0A.3): **D (bank reconciliation exception)** and **A (bank movement and reconciliation)**.
Files: `scenario-D.{md,yaml}`, `scenario-A.{md,yaml}` (bank part), `CONVENTIONS.md` §3 (minor units, `HALF_UP`),
§6 (journal lines), §8 (chart). Inputs only (not asserted): `scenario-H.yaml` `inputs.opening_trial_balance`
(the 30 Sep 2026 opening balances) and `expected.journals` L1, L2, L3, L8, L9; `scenario-G.yaml` G-J2 (net pay).

Tests load the YAML from the bar folder and assert against it at run time. They never copy bar figures into test
code. Bar labels (S01-S11, L1-L9, BT-xxxx, PAY-UK-xxxx, reasons) are also read from the YAML.

### How the scenario D ledger side comes into being (lead decision)

Scenario D's ledger lines L1-L9 are "already posted by AP, AR, payroll and scenarios A, B, C, G", on top of a
30 Sep 2026 ledger balance of £1,250,000.00. The seed stays **empty of transactions** (`day04.1`; the Day 2 TB bar
and scenario H depend on it; PROJECT_STATUS open decision unchanged). The bar journeys (pytest and Playwright)
create the ledger side through the app, in this order:

| Ledger item | How it is posted on Day 4 | Source / series |
|---|---|---|
| Opening balances at 30 Sep 2026 (all 11 rows of H §1.1, incl. 1010 £1,250,000.00 and 1020 €250,000.00 @ 0.8600) | New **opening-balance (take-on) journal**, read from `scenario-H.yaml inputs.opening_trial_balance`; prepared by `richard.ashworth` (FC), approved and posted by `alison.crowther` (FD) | `opening_balance` / `OB` |
| L4 PAY-UK-3310 (A-J2), L6 PAY-UK-3312 (B-J2), L7 receipt of INV-UK-1195 (C-J2) | Day 3 flows (payment batches, receipt), exactly as the Day 3 bar journeys | `ap_payment`, `ar_receipt` |
| L1, L2, L3, L8, L9 | Manual journals with the lines of `scenario-H.yaml expected.journals` L1/L2/L3/L8/L9 (header reference and 1100/2100 line reference = the D ledger reference); prepared `james.holloway` (FM), approved and posted `richard.ashworth` (FC). They clear the opening debtors/creditors of H §1.1 (opening open items are not loaded into the AR/AP sub-ledgers; KNOWN_LIMITATIONS). | `manual` / `MJ` |
| L5 PAYROLL-UK-2026-10 | **Stand-in** manual journal with exactly the lines of `scenario-G.yaml` G-J2 (Dr 2230 / Cr 1010 £8,662.87, GL 2026-10-28, reference PAYROLL-UK-2026-10), description "October net pay (scenario G G-J2) — manual stand-in until payroll (Day 7)". Day 7 must adopt it (its G-J1 credits 2230; it must not post G-J2 a second time in the shared e2e database). | `manual` / `MJ` |

The opening-balance journal is a real, controlled feature (fixed decisions below), not a test shortcut: a new
company going live needs it, and Days 8-9 (scenario H) start from the same journal.

### Exactly what Day 4 asserts (the gate)

| Scenario | Asserted on Day 4 | Not asserted on Day 4 (owner) |
|---|---|---|
| D | Import: 11 rows imported; R0 duplicate S03 (BT-1002) excluded with exception `duplicate_import`; balance check opening + non-duplicate rows = stated closing (`stated_closing_balance_minor`). Matching: `expected.auto_matches` (5 pairs, rule R1), `expected.reference_mismatches` (S04-L3, S10-L7 proposed by R2, never auto-matched, then manually matched with the two `inputs.manual_matches` reasons by the reconciler on 2026-10-31), `expected.bank_fees` (S07, S11), `expected.unmatched_bank` (S05), `expected.unpresented_payments` (L8), `expected.deposits_in_transit` (L9). **D-J1** and **D-J2** every line (account, side, currency, transaction amount, rate, functional amount, `bank_ref` dimension), totals, GL date 2026-10-31, Posted, approver ≠ preparer. Every row of `expected.figures` (14) on the closed reconciliation. Sign-off by a second user; close refused while any blocking exception is open or the difference ≠ 0. | H's suspense clearance H-J5, CC2/CC8 and the close (Day 9). G-J1 and G's figures (Day 7). The opening trial balance and L-journals are inputs, not asserted figures (Days 8-9 assert H). |
| A (bank part) | BT-1005 −£108,750.00 matched by R1 to the A-J2 1010 line (reference PAY-UK-3310), difference £0.00 (`expected.figures.bank_reconciliation_bt_1005`); the A-J2 line 3 `bank_ref` dimension = BT-1005 (from the match). Also B-J2 → BT-1008, C-J2 line 1 → BT-1009, G-J2 stand-in → BT-1007 (`bank_ref` dimensions Day 3 left open). | A's FX (Day 5 re-judges). |

The `bank_ref` dimension: on a cash-book line posted **before** the statement existed (A-J2, B-J2, C-J2, G-J2,
L-journals) it is the bank transaction ID of the reconciliation match that clears the line (posted journal lines are
immutable); on a journal created **from** a bank row (D-J1, D-J2) it is stored on the journal line and its ledger
entry. The ledger, journal and reconciliation APIs return `bank_ref` for both kinds.

Journal `description` strings in the YAML are labels, not figures; not asserted.

A suspected bar error stops the piece and goes to the product owner (gauntlet limit 7).

## Day 4 acceptance criteria

- AC1 Bank accounts: per company, code `BA-{UK|EU|ME}-{CCY}-{NN}`, name, synthetic bank name and masked number,
  currency, purpose, linked GL account (unique per company), active flag, matching rules; listed and viewable in
  the app; create and edit by `bank.accounts.manage`.
- AC2 Statement import with CSV mapping: a CSV is parsed with a saved column mapping (transaction ID, date,
  reference, and either one signed amount column or debit and credit columns; date format; header row); preview
  before import shows every row, parse errors per row, R0 duplicates and the balance check; import refuses a file
  whose non-duplicate rows do not take the stated opening balance to the stated closing balance, and refuses the
  same file twice. No float anywhere in the parse.
- AC3 Matching (`match_transactions`) applies R0-R5 of scenario D in order, deterministically, with the tie-breaks
  below; every match and exception names the rule that produced it and the user/time.
- AC4 Manual matching (`create_manual_match`): one or more statement rows to one or more ledger lines of the same
  bank account, totals equal to the minor unit, reason 5-500 characters required; a proposed R2 pair can be
  confirmed (manual match) or rejected (the row and line return to R3-R5). Manual, R2-confirmed and R1 auto matches
  can be undone with a reason before (lead ruling P2 round 1; adjustment matches never);
  sign-off (kept for audit, status `reversed`).
- AC5 Exceptions (`identify_breaks`): `duplicate_import`, `reference_mismatch`, `bank_fee`, `unmatched_bank`,
  `unpresented_payment`, `deposit_in_transit`, `currency_mismatch`; each traceable to its statement row and/or
  ledger line; listed with status and resolution.
- AC6 Adjustments: the fee journal (Dr 6500 / Cr bank GL) and the suspense journal (Dr bank GL / Cr 2900 for a
  receipt; reverse for a payment) are proposed from the open `bank_fee` / `unmatched_bank` exceptions, prepared by
  the reconciler and approved by a second user, which posts them through the ledger engine with `bank_ref` on each
  line; their ledger lines are then matched to the statement rows (match type `adjustment`).
- AC7 Suspense register: every posted suspense line opens a suspense item (bank row, amount, age); clearing it to
  a named account is prepared by one user and approved by another, posting a `suspense_clearance` journal. (Day 4
  tests clearing on non-bar data only; H-J5 is Day 9's.)
- AC8 Sign-off (`close_reconciliation`): submit by the preparer → sign-off by a different user holding
  `bank.reconciliations.approve`; refused unless difference = 0, no open `reference_mismatch`,
  `bank_fee`, `unmatched_bank` or `currency_mismatch` exception and no adjustment pending. Sign-off snapshots the
  figures; a closed session, its matches and exceptions are immutable (engine and triggers).
- AC9 Balance sheet reconciliation: per company, period and balance-sheet account: GL balance at period end,
  supporting balance from its source (closed bank reconciliation for bank GL accounts; sub-ledger for 1100/1110/2100;
  suspense register for 2900; manual figure with explanation otherwise), difference; prepared by one user and
  reviewed by another; review refused unless difference = 0.
- AC10 Opening balances: one take-on journal per company (fixed decisions), SoD, audited.
- AC11 Bar: D and A (bank part) as in the table above, through engine, API and the real UI, asserted from the YAML.
- AC12 Ledger integrity: every bank journal balances, posts through the ledger engine and is traceable both ways
  (journal ↔ reconciliation session/adjustment/suspense item); a ledger entry is in at most one active match; the
  reconciliation's "ledger balance" is the ledger (no stored or typed-in ledger figure).
- AC13 Security: permissions per company; SoD (adjustment approver ≠ preparer; sign-off ≠ preparer/submitter;
  suspense clearance approver ≠ preparer; BSR reviewer ≠ preparer; opening-balance approver ≠ preparer) in engine,
  API and database CHECKs; audit rows for import, match, unmatch, proposal decision, adjustment, sign-off, clearance.
- AC14 UI: **Banking and Reconciliation** destination live (`/bank`); loading, empty, error (retry),
  permission-restricted states; usable at 1920, 1440, 768 and 390 px; keyboard operable; axe: no serious/critical.
- AC15 Tests: Pytest, Vitest and Playwright pass, actual output recorded. Day 1-3 suites still pass.
- AC16 Honesty (PART 8): synthetic bank names/numbers labelled; nothing simulated; not-built items stated.

## Fixed decisions

- Same stack, interpreter and conventions as Days 1-3. Python: `backend\.venv\Scripts\python.exe`. Never bare `python`.
- One Alembic revision `0004_day4_banking_reconciliation`, `down_revision = "0003_day3_ap_ar_contractors"`. P0
  creates it (ledger section); P1 appends the banking tables. Upgrade from a populated Day 3 database (posted
  A/B/C journals) must work and keep every Day 2/3 trigger; downgrade to 0003 works on a database with no Day 4
  rows and refuses clearly otherwise.
- Money: integer minor units; amounts signed only where stated (`bank_transactions.amount_minor`: + money in,
  − money out; `suspense_items.amount_minor` likewise). CSV amounts parsed with `Decimal` from text, at most 2 dp,
  then to minor units; anything else is a row error. No float anywhere, frontend included.
- **Ledger changes (P0).** `journal_headers.source` adds `opening_balance`, `bank_charges`, `bank_suspense`,
  `suspense_clearance` (table rebuild as Day 3 P0, all triggers recreated). `journal_lines` and `ledger_entries` gain
  `bank_ref` String(30) NULL; the engine copies it to the entry; trigger (d) also ties `bank_ref`. Series: `OB` for
  `opening_balance`, `BK` for the three bank sources (`BK-UK-2026-10-0001`). Bank journals post through
  `post_subledger_journal` (draft → pending → approved → posted in one transaction, preparer and approver given,
  never rejected-and-kept). Journals with source `opening_balance` or `bank_*`/`suspense_clearance` cannot be
  reversed through `/journals/{id}/reverse` (409 `subledger_journal`, as Day 3).
- **Opening-balance (take-on) journal.** Created and walked through the normal journal workflow
  (`POST /journals` with `source: "opening_balance"`, submit, approve, post) with these rules, in the engine:
  (1) GL date = the end date of a **closed** period P of the company such that every period after P is open or
  future (seeded data: 2026-09-30 for all three companies); the closed-period rule is waived for this source and this
  period only; (2) the company has no posted ledger entry dated on or before that date; (3) at most one live
  (not rejected) opening-balance journal per company (partial unique index); (4) accounts of type asset, liability
  or equity only; (5) foreign-currency lines allowed with the `exchange_rates` rate of the GL date (H: 1020 EUR
  25000000 @ 0.8600 = 21500000), every other Day 2/3 validation applies (balance, conversion, counterparty on
  1100/2100, `HALF_UP`); (6) permissions `gl.opening_balances.prepare` (FC) and `gl.opening_balances.approve` (FD,
  GROUP_FD) instead of the manual-journal ones; approver ≠ preparer; posting by the approver. Lines may carry a
  `reference` (H: INV-UK-1187 / INV-UK-1179 on the Harbour debtor lines). No UI to enter it on Day 4 (API only;
  journal list/detail show it; KNOWN_LIMITATIONS).
- **Bank accounts and GL accounts.** The chart gains 7 bank GL accounts (asset, Dr): `1011` Bank – GBP payroll
  account, `1012` Bank – GBP deposit account, `1021` Bank – EUR payroll account, `1022` Bank – EUR deposit account,
  `1030` Bank – AED operating account, `1031` Bank – AED payroll account, `1040` Bank – USD account (chart 33 → 40;
  bar codes untouched). 15 bank accounts, `UNIQUE(company_id, gl_account_id)`:
  MCUK `BA-UK-GBP-01` operating → 1010 (**the bar account**), `BA-UK-GBP-02` payroll → 1011, `BA-UK-GBP-03` deposit →
  1012, `BA-UK-EUR-01` → 1020 (H's EUR account), `BA-UK-USD-01` → 1040; MIEG `BA-EU-EUR-01` operating → 1020,
  `BA-EU-EUR-02` payroll → 1021, `BA-EU-EUR-03` deposit → 1022, `BA-EU-GBP-01` → 1010, `BA-EU-USD-01` → 1040;
  MPME `BA-ME-AED-01` operating → 1030, `BA-ME-AED-02` payroll → 1031, `BA-ME-USD-01` → 1040, `BA-ME-EUR-01` →
  1020, `BA-ME-GBP-01` → 1010. Bank names synthetic (e.g. "Synthetic Bank plc (demo)"), masked numbers `SYN-****NNNN`.
  Day 3 payments and receipts keep posting to 1010 (Day 3 CHECKs unchanged; choosing another bank account in AP/AR
  is Day 5 treasury work: KNOWN_LIMITATIONS).
- **Reconciliation currency.** A bank account is reconciled in its own currency using ledger **transaction**
  amounts of entries on its GL account in that company (for a functional-currency account transaction =
  functional). An entry on that GL account in another transaction currency, or a transaction-0 revaluation line,
  is raised as `currency_mismatch` and blocks sign-off (Day 5 owns revaluation of foreign bank accounts).
- **Matching rules** (`reconciliation_rules`, one row per bank account, seeded with the bar values:
  `date_tolerance_days` 3, `fee_keywords` "FEE,CHARGE", `fee_account` 6500, `suspense_account` 2900). Order fixed in
  code, R0-R5 exactly as `scenario-D.md` §1:
  - Reference normalisation: upper case, every run of whitespace removed ("spaces collapsed"). A ledger line's
    **match keys** are every non-empty reference on its journal: header `reference`, `source_reference`, and each
    line `reference` (so the A-J2 1010 line has key PAY-UK-3310; the C-J2 1010 line has RCT-UK-… and INV-UK-1195;
    an L-journal has its D reference). The **displayed** ledger reference is the line reference, else the header
    reference, else the source reference.
  - R0 runs at import (within the file, in row order, and against every earlier non-duplicate transaction of the
    same bank account): repeated bank transaction ID → stored with status `duplicate`, `duplicate_of_id`, exception
    `duplicate_import`; excluded from everything else.
  - R1 then R2 each walk the statement rows in (date, row number) order; for a row the candidates are unmatched
    ledger lines with equal signed amount and |date difference| ≤ tolerance (R1 additionally: some match key is a
    substring of the normalised statement reference); tie-break: smallest |date difference|, then earliest GL date,
    then lowest ledger entry id. One-to-one. R2 creates a proposal (exception with both sides), not a match.
  - R3: remaining rows whose normalised reference contains a fee keyword → `bank_fee`. R4: any other remaining row →
    `unmatched_bank`. R5: remaining ledger lines → `unpresented_payment` (credit to the bank GL, money out) or
    `deposit_in_transit` (debit, money in); no journal.
  - Candidate ledger lines: entries on the account's GL account in that company with GL date ≤ the statement
    period end, not in an active match, excluding the `opening_balance` journal and excluding transaction-0 lines.
    Unmatched lines from earlier periods therefore carry forward to the next session.
  - "Run matching" may be repeated: it keeps active matches and resolved exceptions and recomputes the open ones
    (superseded exceptions are kept with status `superseded`).
- **Reconciliation session**: one per imported statement (`statement_id` UNIQUE), number `REC-{UK|EU|ME}-{YYYY}-{NNNN}`.
  Statuses `in_progress` → `pending_signoff` → `closed` (sign-off rejection returns it to `in_progress` with a
  reason). Figures (live while open, snapshot at sign-off, in the account currency):
  - statement closing balance = the statement's stated closing balance (verified at import);
  - ledger balance before adjustments = signed sum (Dr +, Cr −) of transaction amounts of entries on the GL account,
    company, GL date ≤ period end, **excluding** the journals of this session's adjustments (opening balance
    included);
  - adjustments = signed effect on the bank GL of this session's posted adjustment journals; adjusted ledger
    balance = before + adjustments (equals the ledger balance at period end once they post);
  - unadjusted difference = statement closing − ledger before adjustments;
  - unpresented payments / deposits in transit = totals of the open R5 items (shown positive);
  - reconciled bank balance = statement closing − unpresented + in transit;
  - unreconciled difference = reconciled bank balance − adjusted ledger balance;
  - counts and totals (lead addition, P5 round 1, so every row of D `expected.figures` is readable on the
    reconciliation): `statement_rows_imported` (all rows of the statement incl. duplicates), `duplicate_rows_excluded`,
    `auto_matched_pairs` (active R1 matches), `reference_mismatch_count` (R2 proposals raised, whatever their later
    resolution), `bank_fee_rows` + `bank_fees_minor` (sum of |amount| of R3 rows), `unmatched_bank_rows` +
    `unmatched_bank_minor` (R4 rows, signed sum), `unpresented_payment_count`, `deposit_in_transit_count`. All are
    in the live figures and in the sign-off snapshot.
- **Adjustments** (`reconciliation_adjustments`): kind `bank_charges` (one journal for all open `bank_fee`
  exceptions; description "Bank charges"; per row Dr 6500 / Cr bank GL for money out, reversed for money in) or
  `suspense` (one journal for all open `unmatched_bank` exceptions; description "Unidentified receipt to suspense"
  / "… payment …"; per row Dr bank GL / Cr 2900 for money in, reversed for money out). Line order = row order, and
  within each row the debit line first, then the credit line (reproduces D-J1: 6500 Dr, 1010 Cr; D-J2: 1010 Dr,
  2900 Cr — lead correction 2026-11-18, the earlier "P&L/suspense line first" wording contradicted D-J2). GL date = statement period end.
  Every line carries `bank_ref` = the row's bank transaction ID. Statuses `pending_approval` → `posted` |
  `rejected`. The journal posts in the bank account currency (functional-currency accounts only on Day 4; a
  foreign-currency account's adjustment is refused `foreign_currency_adjustment_not_supported`, Day 5).
  After posting, each bank-GL ledger line is matched to its row (match type `adjustment`) and the exception resolved.
- **Suspense items**: one per posted suspense line (bank row UNIQUE), status `open` → `pending_clearance` →
  `cleared` (clearance rejection returns it to `open`). Clearance: target account (any active account except 2900
  and bank GL accounts; counterparty required for 1100/2100 as usual), reason 5-500, prepared by
  `bank.reconciliations.prepare`, approved by `bank.reconciliations.approve` (≠ preparer) → posts `suspense_clearance`
  journal Dr/Cr 2900 against the target account (GL date chosen, open period), `bank_ref` on both lines.
- **Balance sheet reconciliations** (`balance_sheet_reconciliations`): for a company and closed-or-open period, the
  list shows every asset/liability/equity account with its GL balance at period end (functional currency). Support
  source by account: bank GL accounts → the closed reconciliation session(s) for that company's bank account(s) on
  that GL account with period end = the period end (adjusted ledger balance, account currency; a foreign-currency
  bank account compares in its currency against the GL transaction-currency balance); 1100/1110/2100 → sub-ledger
  open balances (functional, as the Day 3 data-quality check); 2900 → open suspense items; others → manual supporting
  figure and explanation. Prepare (status `prepared`, snapshot of both balances, explanation ≤ 1000) by
  `gl.account_recs.prepare`; review (`reviewed`) by `gl.account_recs.review`, ≠ preparer, refused unless difference
  = 0; reject → `rejected` (a new one may be prepared). One live (prepared/reviewed) per company, account, period.
- **Statement import**: JSON body (no multipart): `{bank_account_id, mapping_id, statement_reference, period_start,
  period_end, opening_balance, closing_balance, file_name, csv_text}` (balances as decimal strings, ≤ 1 MB, ≤ 5,000
  rows). Rows outside the statement period are row errors. `file_sha256` of the text: the same file twice on the
  same bank account → 409 `statement_already_imported`. Period must not overlap an earlier statement of the account.
  Preview (`POST /bank-statements/preview`, same body) saves nothing.
- **CSV mappings** (`statement_import_mappings`, per bank account): name, `has_header`, `delimiter` (`,` `;` tab),
  `date_format` (`YYYY-MM-DD`, `DD/MM/YYYY`), column names (header) or 1-based indexes for `bank_txn_id`, `date`,
  `reference`, and either `amount` (signed) or `debit` + `credit` (both positive; credit = money in). Seeded per
  account: "Standard CSV (Transaction ID, Date, Reference, Amount)".
- Demo actors (MCUK): import, match, manual match, prepare adjustments, submit: `harriet.lowe` (Treasury Analyst);
  approve adjustments and sign off: `richard.ashworth` (FC); opening balances: `richard.ashworth` prepares,
  `alison.crowther` (FD) approves; L-journals and G-J2 stand-in: `james.holloway` (FM) prepares, `richard.ashworth`
  approves/posts; BSR: `james.holloway` prepares, `richard.ashworth` reviews.

### Permissions added on Day 4 (judged per company, as Days 2-3)
| code | granted to |
|---|---|
| `bank.read` (bank accounts, statements, sessions, suspense, rules, mappings) | GROUP_FD, FD, FC, FM, TREASURY_ANALYST, AUDITOR |
| `bank.accounts.manage` (bank accounts, mappings) | FC, TREASURY_ANALYST |
| `bank.statements.import` | FM, TREASURY_ANALYST |
| `bank.reconciliations.prepare` (run matching, manual match/unmatch, decide proposals, prepare adjustments and suspense clearance, submit) | FM, TREASURY_ANALYST |
| `bank.reconciliations.approve` (approve/reject adjustments and clearances, sign off/reject) | GROUP_FD, FD, FC |
| `gl.opening_balances.prepare` | FC |
| `gl.opening_balances.approve` | GROUP_FD, FD |
| `gl.account_recs.prepare` | FC, FM, TREASURY_ANALYST, PROJECT_ACCOUNTANT |
| `gl.account_recs.review` | GROUP_FD, FD, FC |
AUDITOR is read-only (`bank.read`, plus the existing `gl.*.read`). SYS_ADMIN and EMPLOYEE get none.

## Tables (migration 0004)

Builders may add columns or indexes with a reason; may not drop these. All `*_minor` integers; CHECKs where stated.

Ledger (P0): rebuild `journal_headers` (source CHECK above; partial unique index one live `opening_balance` per
company); `journal_lines.bank_ref`, `ledger_entries.bank_ref` (String(30) NULL); triggers kept/extended.

Banking (P1):
- `bank_accounts(id, company_id FK, code UNIQUE, name, bank_name, masked_account_number, currency_code FK,
  purpose IN ('operating','payroll','deposit','foreign_currency'), gl_account_id FK chart, is_active, opened_on,
  created_at, updated_at, UNIQUE(company_id, gl_account_id))`.
- `reconciliation_rules(id, bank_account_id UNIQUE, date_tolerance_days 0-31, fee_keywords text, fee_account_id FK,
  suspense_account_id FK, updated_at)`.
- `statement_import_mappings(id, bank_account_id, name, has_header, delimiter, date_format, col_bank_txn_id,
  col_date, col_reference, col_amount NULL, col_debit NULL, col_credit NULL, CHECK amount XOR (debit AND credit),
  UNIQUE(bank_account_id, name))`.
- `bank_statements(id, company_id, bank_account_id, statement_reference, period_start, period_end >= start,
  opening_balance_minor, closing_balance_minor, file_name, file_sha256, rows_imported, duplicates_excluded,
  imported_by_user_id, imported_at, UNIQUE(bank_account_id, file_sha256))`.
- `bank_transactions(id, company_id, bank_account_id, statement_id, row_number, bank_txn_id, txn_date, reference,
  amount_minor <> 0, currency_code, status IN ('unmatched','matched','duplicate'), duplicate_of_id NULL FK self,
  UNIQUE(statement_id, row_number); partial UNIQUE(bank_account_id, bank_txn_id) WHERE status <> 'duplicate')`.
  Immutable except `status` (trigger).
- `reconciliation_sessions(id, company_id, bank_account_id, statement_id UNIQUE, session_number UNIQUE,
  period_start, period_end, status, prepared_by_user_id, created_at, submitted_by/at, signed_off_by/at, rejection
  reason/by/at, snapshot columns for every figure above (NULL until closed), CHECK signed_off_by <> prepared_by AND
  signed_off_by <> submitted_by)`.
- `reconciliation_matches(id, session_id, match_type IN ('auto','manual','adjustment'), rule IN
  ('R1','manual','R2_confirmed','adjustment'), reason NULL (CHECK required for manual/R2_confirmed), status IN
  ('active','reversed'), created_by/at, reversed_by/at, reversal_reason)` and `reconciliation_match_items(id,
  match_id, bank_transaction_id NULL, ledger_entry_id NULL, exactly one, is_active; partial UNIQUE(ledger_entry_id)
  WHERE is_active; partial UNIQUE(bank_transaction_id) WHERE is_active)`.
- `reconciliation_exceptions(id, session_id, exception_type, rule IN ('R0','R2','R3','R4','R5','currency'),
  bank_transaction_id NULL, ledger_entry_id NULL, amount_minor, status IN ('open','resolved','excluded','timing',
  'superseded'), resolution NULL, adjustment_id NULL, match_id NULL, resolved_by/at, note)`. Timing items (R5) are
  status `timing` (do not block sign-off); duplicates `excluded`.
- `reconciliation_adjustments(id, session_id, kind IN ('bank_charges','suspense'), gl_date, total_minor, status,
  prepared_by/at, approved_by/at, rejected_by/at, rejection_reason, journal_id NULL UNIQUE, CHECK approved_by <>
  prepared_by)`.
- `suspense_items(id, company_id, bank_account_id, bank_transaction_id UNIQUE, session_id, amount_minor,
  currency_code, opened_on, journal_id, status, clearing_account_id NULL, clearing_counterparty_type/code NULL,
  clearing_gl_date NULL, clearing_reason NULL, clearance_prepared_by/at, clearance_approved_by/at, CHECK approver <>
  preparer, clearing_journal_id NULL UNIQUE)`.
- `balance_sheet_reconciliations(id, company_id, account_id, period_id, gl_balance_minor, support_source,
  supporting_balance_minor, difference_minor (= gl − supporting, CHECK), currency_code, explanation, status,
  prepared_by/at, reviewed_by/at, rejected_by/at, rejection_reason, CHECK reviewer <> preparer; partial UNIQUE(company,
  account, period) WHERE status <> 'rejected')`.
Triggers (P1): closed session → no INSERT/UPDATE of its matches, items, exceptions, adjustments; session snapshot
columns immutable once `closed`; bank transactions immutable except status; approved adjustment needs journal_id.

## Engines (PART 6; UI-agnostic; DB session in, no HTTP; caller owns the transaction)
- `engines/ledger` (P0): opening-balance rules in validation/service; `post_subledger_journal` accepts the bank
  sources (series `BK`) and `bank_ref`; `account_balance(session, company_id, account_code, as_at, *,
  transaction_currency=None, exclude_journal_ids=())` in `queries.py`.
- `engines/banking/` (P1): `accounts.py` (bank account and mapping CRUD + validation), `statements.py`
  (`parse_statement_csv()`, `preview_bank_statement()`, `import_bank_statement()`, `identify_duplicates()` = R0),
  `matching.py` (`match_transactions()` = R1-R5, `identify_breaks()`, match keys, candidate lines),
  `sessions.py` (`start_reconciliation()`, `reconciliation_figures()`).
- `engines/banking/` (P2): `manual.py` (`create_manual_match()`, `confirm_proposal()`, `reject_proposal()`,
  `reverse_match()`), `adjustments.py` (`propose_adjustment()`, `approve_adjustment()`, `reject_adjustment()`),
  `suspense.py` (`prepare_clearance()`, `approve_clearance()`, `reject_clearance()`), `close.py`
  (`submit_reconciliation()`, `close_reconciliation()` = sign-off, `reject_signoff()`), `balance_sheet.py`
  (`balance_sheet_overview()`, `prepare_account_reconciliation()`, `review_…()`, `reject_…()`).
Errors: `DocumentError` (Day 3 `engines/errors.py`). Every workflow call writes `audit_logs` (`entity_type` =
`bank_statement` / `reconciliation_session` / `reconciliation_match` / `reconciliation_adjustment` /
`suspense_item` / `balance_sheet_reconciliation`, action `{type}.{imported|created|matched|unmatched|proposal_rejected|
prepared|approved|rejected|posted|submitted|signed_off|cleared}`).

## API contract (`/api/v1`; Day 1 error envelope; Day 3 conventions)
404 inaccessible; 403 `forbidden`; 403 `segregation_of_duties`; 409 `invalid_status`; 409 `period_not_open`.
Responses carry server-computed `allowed_actions`; lists `{items, total}` with `limit/offset`.

| Area | Endpoints |
|---|---|
| Bank accounts | `GET /bank-accounts?company_id=` (with GL account, currency, ledger balance in account currency, last reconciled period end), `GET /bank-accounts/{id}` (+ rules, mappings, statements, sessions), `POST /bank-accounts`, `PUT /bank-accounts/{id}` |
| Mappings | `GET /bank-accounts/{id}/mappings`, `POST /bank-accounts/{id}/mappings`, `PUT /statement-mappings/{id}` |
| Statements | `POST /bank-statements/preview`, `POST /bank-statements` (import, 201), `GET /bank-statements?company_id=&bank_account_id=`, `GET /bank-statements/{id}` (rows with status, duplicate flag, match/exception) |
| Reconciliations | `GET /reconciliations?company_id=&bank_account_id=&status=`, `POST /reconciliations` `{statement_id}` (creates and runs matching, 201), `GET /reconciliations/{id}` (figures, statement rows, candidate ledger lines with displayed reference/source document/`bank_ref`, matches, exceptions, adjustments, allowed_actions), `POST /{id}/run-matching`, `POST /{id}/manual-matches` `{bank_transaction_ids, ledger_entry_ids, reason}`, `POST /{id}/matches/{match_id}/reverse` `{reason}`, `POST /{id}/exceptions/{exception_id}/confirm` `{reason}` (R2 proposal → manual match), `POST /{id}/exceptions/{exception_id}/reject` `{reason}`, `POST /{id}/adjustments` `{kind}`, `POST /{id}/adjustments/{adj_id}/approve|reject`, `POST /{id}/submit`, `POST /{id}/sign-off`, `POST /{id}/reject-signoff` `{reason}` |
| Suspense | `GET /suspense-items?company_id=&status=`, `GET /suspense-items/{id}`, `POST /suspense-items/{id}/clearance` `{account_code, counterparty_type?, counterparty_code?, gl_date, reason}`, `POST /suspense-items/{id}/clearance/approve|reject` |
| Balance sheet recs | `GET /balance-sheet-reconciliations?company_id=&period_id=` (overview: every BS account, GL balance, support source and balance, difference, latest rec status), `POST /balance-sheet-reconciliations` `{company_id, period_id, account_code, supporting_balance_minor?, explanation}`, `POST /balance-sheet-reconciliations/{id}/review|reject` |
| Journals | `JournalCreate` accepts `source: "manual" | "opening_balance"` (opening-balance permissions as above; foreign-currency lines with rate looked up when source is opening_balance); `JournalSummary.source` new values; journal lines and ledger rows return `bank_ref` (stored or from the active match) |
| Approvals | `GET /approvals` adds pending adjustments, sign-offs, suspense clearances, opening-balance journals and BSR reviews awaiting the caller |

## Frontend contract
- Live destination **Banking and Reconciliation** (`/bank`): tabs Bank accounts, Statements (import), Reconciliations,
  Suspense, Balance sheet recs. `?entity=` preserved; group view asks for an entity.
- Bank accounts: list (code, name, synthetic bank label, currency, GL account, ledger balance, last reconciled);
  detail with matching rules (read-only display of R0-R5 with this account's parameters) and CSV mappings
  (create/edit for `bank.accounts.manage`).
- Statement import (`/bank/statements/import`): bank account, mapping, statement reference, period, opening and
  closing balance, file picker (CSV read as text) → **Preview**: every row with parsed date/reference/amount, row
  errors, duplicate flag (R0) and the balance check sentence ("Opening £… + 10 rows = £…, agrees to the stated closing
  balance"); Import enabled only when the preview has no errors and balances. After import: link "Start
  reconciliation".
- Reconciliation workspace (`/bank/reconciliations/:id`): summary panel with every figure (labelled as above, account
  currency); statement rows and ledger lines side by side with status chips in text ("Matched R1", "Proposed (R2)",
  "Bank fee", "Unidentified", "Duplicate – excluded", "Unpresented", "In transit"); exceptions list grouped by type;
  confirm/reject a proposal (reason required); manual match by selecting rows and lines (running totals, difference,
  reason); undo a manual match; propose fee / suspense journals (shows the journal lines before preparing);
  approver sees Approve/Reject; Submit for sign-off and Sign off/Reject with confirmation naming the difference;
  journal links; closed sessions read-only with who prepared/signed off and when. 390 px: stacked lists, actions
  reachable.
- Suspense: list (bank row, amount, age in days, status), clearance form and approval.
- Balance sheet recs: period picker, table of accounts (GL balance, support source, supporting balance, difference,
  status), prepare (manual figure + explanation where the source is manual) and review/reject.
- GL journal list/detail show the new sources (Opening balance, Bank charges, Bank suspense, Suspense clearance) and
  `bank_ref` on lines; ledger view shows `bank_ref`.
- Money: integer minor units from strings; currency shown; signs as "money in"/"money out" text, not colour alone.

## Pieces and file ownership
Git: builders and critics run **no state-changing git commands**. The lead stages explicit paths only. Never
`git add -A` / `git add .`. Load: `pytest -n 3`; **every full Pytest or Vitest run goes through the suite lock**
`<notes>\run_locked.py` (so suites never overlap); one Playwright run at a time (lead only, fixed ports 8100/5174);
commands in the foreground. Notes folder:
`<build-notes folder>`.

| Piece | Owner files | Depends on |
|---|---|---|
| P0 Ledger: sources, bank_ref, opening balances, balances query | `backend/migrations/versions/0004_day4_banking_reconciliation.py` (create; ledger section), `backend/app/models/ledger.py`, `backend/app/engines/ledger/**`, `backend/app/schemas/gl.py`, `backend/app/services/gl.py`, `backend/app/api/gl.py` (journal source + bank_ref only), `backend/tests/test_gl_*.py`, `backend/tests/gl_world.py`, new `backend/tests/test_d4_ledger*.py`, migration-head pins in older tests | none |
| P1 Banking schema, import, matching engine | migration 0004 (append banking section), `backend/app/models/banking.py` (+ `models/__init__.py` export), `backend/app/engines/banking/{__init__,accounts,statements,matching,sessions}.py`, `backend/tests/test_d4_schema*.py`, `backend/tests/test_bank_import*.py`, `backend/tests/test_bank_matching*.py`, `backend/tests/bank_world.py` | P0 |
| P2 Banking workflow engine | `backend/app/engines/banking/{manual,adjustments,suspense,close,balance_sheet}.py`, `backend/tests/test_bank_workflow*.py`, `backend/tests/test_bank_bar.py` (D end to end at engine level), `backend/tests/test_bank_bsr*.py` | P1 |
| P3 Seed `day04.1` and data quality | `backend/app/demo_data/**` (new `day4_access.py`, `banking.py`; `gl_reference.py` chart additions; `seed.py` version/wiring; `validation_day4.py`), `backend/tests/test_seed*.py`, `backend/tests/test_data_quality*.py`, chart-count pins in `test_gl_chart.py`/`test_gl_migration.py`/`test_gl_workflow.py`, `DEMO_DATA_SPECIFICATION.md` | P1 (schema) |
| P4 Day 4 API | `backend/app/api/**`, `backend/app/schemas/**`, `backend/app/services/**`, `backend/app/permissions/**`, `backend/app/main.py`, `backend/tests/test_api_*.py` (new `test_api_bank*.py`, `test_api_d4_bar.py`), `backend/tests/api_factories.py`, new `backend/tests/bar_journeys.py` (A/B/C walk shared with `test_api_d3_bar.py`), `docs/api/openapi.json` | P2, P3 |
| P5 Frontend Banking | `frontend/src/features/bank/**`, `frontend/src/services/bankApi.ts`, `frontend/src/types/bank.ts`, bank entries in `App.tsx`/`navigation.ts`, GL source labels and `bank_ref` columns in `features/gl/**`, approvals entries in `features/approvals/**`, tests beside them | contract above (+ P4 for live runs) |
| P6 Integration, e2e, scripts | `frontend/tests/e2e/**` (new `16-bank-bar-journey-d.spec.ts`, `17-d4-screens.spec.ts`, support), `frontend/playwright.config.ts`, `scripts/**`, `docs/test-evidence/day-04/**` | P0-P5 |
| P7 Reference docs | `DATABASE_DESIGN.md`, `docs/database/**`, `API_SPECIFICATION.md`, `docs/video-series/video-04-reconciliation.md`, `VIDEO_EVIDENCE_REGISTER.md` | P0-P5 |

The stage lead owns `README.md`, `PROJECT_STATUS.md`, `KNOWN_LIMITATIONS.md`, `ARCHITECTURE.md`, `CHANGELOG.md`,
`FINANCIAL_RULES.md`, `TEST_STRATEGY.md`, `docs/architecture/**` and `docs/stage-reports/**`.
