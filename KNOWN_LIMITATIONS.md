# Known limitations

Updated: Day 3 (2026-11-17). Each entry says what is missing, why, and when it is expected.

## Simulated / synthetic
- All company, user and organisation data is synthetic. Registration numbers carry a `SYN-` prefix; email addresses use the reserved `.example` domain. No real person or company is represented.

## Incomplete features
- Built: Finance Home, Administration (read-only), General Ledger (Day 2) and, from Day 3, Accounts Payable, Procurement, Accounts Receivable and an Approvals page. The other 8 destinations are shown disabled as "Not built yet".
- No create/edit screens for users, roles, departments or periods on Day 1 (records come from the seed).
- `subsidiaries` table not built; group facts are `system_settings` rows until consolidation work needs a table.
- Exchange rates (Day 3): only the 8 synthetic EURGBP rates of the bar (CONVENTIONS §4), exact date only; any other currency pair or date is refused (`rate_not_found`). No rate maintenance screen (Day 5). Manual journals stay functional-currency only (`foreign_currency_not_supported`); sub-ledger documents may be in a foreign currency and apply the §6 rounding-residue rule.
- General ledger (Day 2): the chart of accounts is the 33 bar accounts, group-wide and read-only in the app (no account maintenance screens). Projects are a minimal reference list (12) for the journal project dimension; budgets, contracts and costs are Day 6. From Day 3 a counterparty code must exist in supplier, customer or contractor master data of the journal's company. Manual journals may still post to the control accounts 1100/2100 (a sub-ledger-only lock is a Day 9 control), which can put the sub-ledger out of step with the control account; the data-quality report detects it.
- Trial balance and ledger are cumulative from the first ledger entry; income and expense are not yet rolled into retained earnings at year end (Day 9). No cached balances or reporting snapshots (Day 8). No pagination on journal, ledger or account lists.
- Drafts cannot be deleted; a rejected journal is final (start a new one). No "copy journal" action.
- AP and AR post through the ledger engine from Day 3; bank and payroll postings arrive on Days 4 and 7.
- Day 2 database hardening B2-P1-1..5 closed on Day 3 (P0). Remaining raw-SQL gaps: a ledger entry is tied to its line by account, side and functional amount but not by currency, transaction amount or dimensions; the database does not itself check that a journal balances before `posted`; documents and payment batches have no status-transition triggers (the engines own the transitions) (backlog B3-P0-1/2, B3-P1-1).
- Financial periods: the financial year runs 1 October to 30 September (bar CONVENTIONS s.2). FY2025/26 is seeded `closed` (the 30 Sep 2026 year-end close is taken as done, not performed by the app) and Oct-Nov 2026 `open`; the period-close workflow arrives on Day 9.
- `GET /health` on an existing but unmigrated database file returns 500 rather than a structured response (backlog B-P3-7).
- The 768-1023 px tablet layout is a narrowed desktop layout (no overflow, but crowded); text at 200% on 390 px overflows two filter rows (backlog B-P4-2, B-P4-6).
- The group view does not show the group reporting currency (GBP); no API field carries it yet (B-P4-1).

## AP, AR and contractors (Day 3)
- **No transaction demo data.** The seed holds master data only (180 suppliers, 35 customers, 120 contractors,
  120 assignments). PART 4.1's 1,000 POs, 2,500 supplier invoices, 800 customer invoices and 3,000 timesheets are
  not generated: posting them into MCUK October 2026 would break the bar's empty-ledger starting points (Day 2
  trial balance, scenario H). Open decision for the product owner.
- **Matching** is three-way with zero tolerance; partial invoicing of a fully received PO line is refused as a
  variance. No requisitions or multi-level approval.
- **Settlement.** Foreign-currency documents are paid or received in full only; partial settlement is for
  functional-currency documents. No cash on account: a receipt must be allocated in full (unidentified receipts
  are Day 4's suspense flow). Payments and receipts use GL account 1010 only (bank accounts arrive on Day 4).
  A fully credited invoice is closed as `credited`; any FX difference between it and its credit note stays in
  2100 until Day 5.
- **FX.** Carrying amount = the posted functional amount (no revaluation until Day 5). Realised FX on settlement
  uses the synthetic rate of the payment/receipt date.
- **Credit notes** exist for suppliers only (no customer credit notes); a supplier credit note cannot be cancelled.
- **Numbers.** A rejected or cancelled supplier invoice number cannot be reused; a rejected self-bill blocks its
  timesheet for good (B3-P3-1). Zero-padded variants of a document number are accepted as distinct (B3-P1-2).
- **Retention release** (scenario C releases 1 and 2) is Day 6.
- **Tax.** VAT and CIS are out of scope (bar CONVENTIONS §7); no tax lines are produced.
- **Data-quality report** checks sub-ledger to control-account agreement (1100, 1110, 2100), payment allocation
  and journal traceability; three of its checks are seed-time checks that would FAIL on a database in use (B3-P4-2).
- **UI.** Lists sort within the loaded page (the API has no sort parameter); pickers load at most 200 records;
  one 640 kB JavaScript bundle. Customer search also matches customer ids (B3-P5-1). Further items:
  `docs/stage-reports/day-03-backlog.md`.

## Security limitations
- Local username/password only; no SSO, MFA, password reset or account lockout. No login rate limiting.
- Sessions are 8-hour server-side sessions with no idle timeout.
- The dev server runs over plain HTTP on localhost; the cookie is not `Secure` in development.
- `/docs`, `/redoc` and `/openapi.json` are served without a session (local development convenience; B-P3-1).
- Password hashing uses scrypt N=2^14, below the OWASP N=2^17 recommendation; acceptable for synthetic demo users only (B-P1-1).
- Day 2 journal permissions are judged per entity on the server, and approver ≠ preparer is enforced by the engine, the API and a database CHECK. From Day 3 the UI gates on the permissions held in the selected entity (`Me.permissions_by_company`; B2-P4-5 closed). `GET /projects` checks company access but not `projects.read` per entity (B2-P3-1).

## Environment and deployment limitations
- Rust/Cargo is not installed on this machine. Tauri desktop packaging (Day 10) needs it; installing system software is the product owner's decision.
- No PWA manifest or service worker yet; mobile on Day 1 is the responsive web layout.
- No backup and restore procedure yet (PART 5.1); nothing claims recoverability.
- Playwright runs against the installed Microsoft Edge (channel `msedge`) rather than a downloaded Chromium build.
- `npm ci` reports 7 moderate audit findings, all in the development toolchain (ESLint's minimatch); production dependencies report 0 (B-P5-3).
- The Playwright e2e files are linted but not type-checked (B-P5-8).

## Payroll limitations
- Not applicable at Day 1 (no payroll).

## External integration limitations
- None built. No external network calls are made by the application.
