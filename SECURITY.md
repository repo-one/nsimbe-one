# Security

Nsimbe One is a **demonstration** that runs on one computer. Its servers listen on 127.0.0.1 only. Do not put it on a network,
and do not enter real payroll, financial or personal data.

This is **part 2 of 10**, an early version of the app, published as it stood at that stage. It is not kept up to date:
use the newest part for anything beyond looking.

## Known gaps in this part

- No token or origin check against cross-site requests (CSRF), and no check of the `Host` header.
- No limit on repeated failed sign-ins, and no multi-factor sign-in.
- The API documentation at `/docs` opens without signing in.
- Every demo user shares the one password you choose when you build the demo database.

`KNOWN_LIMITATIONS.md` lists what else was missing at this stage.

## Reporting a problem

Please use GitHub's private vulnerability reporting (Security tab, "Report a vulnerability") rather than a public issue.
