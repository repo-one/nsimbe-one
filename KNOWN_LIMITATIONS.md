# Known limitations

Updated: Day 2 (2026-11-17). Each entry says what is missing, why, and when it is expected.

## Simulated / synthetic
- All company, user and organisation data is synthetic. Registration numbers carry a `SYN-` prefix; email addresses use the reserved `.example` domain. No real person or company is represented.

## Incomplete features
- Built: Finance Home, Administration (read-only) and, from Day 2, General Ledger. The other 11 destinations are shown disabled as "Not built yet".
- No create/edit screens for users, roles, departments or periods on Day 1 (records come from the seed).
- `subsidiaries` table not built; group facts are `system_settings` rows until consolidation work needs a table.
- No exchange rates (Day 5). Manual journals are limited to the entity's functional currency (rate 1.0000); the API refuses other currencies with `foreign_currency_not_supported`. The engine already validates foreign-currency lines, but the rounding-residue rule (bar CONVENTIONS §6) is not implemented: a residue is reported as `unbalanced` (Day 5).
- General ledger (Day 2): the chart of accounts is the 33 bar accounts, group-wide and read-only in the app (no account maintenance screens). Projects are a minimal reference list (12) for the journal project dimension; budgets, contracts and costs are Day 6. Counterparty on control accounts (1100, 2100) is a free-text code until supplier and customer master data exist (Day 3).
- Trial balance and ledger are cumulative from the first ledger entry; income and expense are not yet rolled into retained earnings at year end (Day 9). No cached balances or reporting snapshots (Day 8). No pagination on journal, ledger or account lists.
- Drafts cannot be deleted; a rejected journal is final (start a new one). No "copy journal" action.
- No sub-ledger postings yet (AP, AR, bank, payroll post through the same engine from Days 3-7).
- Day 2 database hardening still open (backlog B2-P1-1..4): the revaluation exemption is not limited to foreign-currency lines; the approver-not-preparer CHECK passes when the approver is NULL; headers awaiting approval or approved can be edited by raw SQL before posting; `ledger_entries` INSERT is not restricted at database level. Application paths cannot reach these; they matter before sub-ledgers post through the engine.
- Financial periods: the financial year runs 1 October to 30 September (bar CONVENTIONS s.2). FY2025/26 is seeded `closed` (the 30 Sep 2026 year-end close is taken as done, not performed by the app) and Oct-Nov 2026 `open`; the period-close workflow arrives on Day 9.
- `GET /health` on an existing but unmigrated database file returns 500 rather than a structured response (backlog B-P3-7).
- The 768-1023 px tablet layout is a narrowed desktop layout (no overflow, but crowded); text at 200% on 390 px overflows two filter rows (backlog B-P4-2, B-P4-6).
- The group view does not show the group reporting currency (GBP); no API field carries it yet (B-P4-1).

## Security limitations
- Local username/password only; no SSO, MFA, password reset or account lockout. No login rate limiting.
- Sessions are 8-hour server-side sessions with no idle timeout.
- The dev server runs over plain HTTP on localhost; the cookie is not `Secure` in development.
- `/docs`, `/redoc` and `/openapi.json` are served without a session (local development convenience; B-P3-1).
- Password hashing uses scrypt N=2^14, below the OWASP N=2^17 recommendation; acceptable for synthetic demo users only (B-P1-1).
- Day 2 journal permissions are judged per entity on the server, and approver ≠ preparer is enforced by the engine, the API and a database CHECK. The UI still decides what to show from the user's permissions across all entities, so a user who prepares only in MCUK sees "New journal" under MIEG and gets a 403 from the server (B2-P4-5). `GET /projects` checks company access but not `projects.read` per entity (B2-P3-1).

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
