# Known limitations

Updated: Day 1 (2026-11-16). Each entry says what is missing, why, and when it is expected.

## Simulated / synthetic
- All company, user and organisation data is synthetic. Registration numbers carry a `SYN-` prefix; email addresses use the reserved `.example` domain. No real person or company is represented.

## Incomplete features (by design at Day 1)
- Only Finance Home and Administration (read-only) are built. The other 12 destinations are shown disabled as "Not built yet".
- No create/edit screens for users, roles, departments or periods on Day 1 (records come from the seed).
- `subsidiaries` table not built; group facts are `system_settings` rows until consolidation work needs a table.
- No exchange rates (Day 5), chart of accounts (Day 2) or monetary amounts of any kind.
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
- Only the Day 1 read permissions exist; segregation-of-duties rules for transactions arrive with the transactions (Day 2+).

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
