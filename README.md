# Nsimbe One

Designed and directed by Tyson Nsimbe.

One unified solution for all your business resources.

https://github.com/user-attachments/assets/7de3cda7-a5ab-4eb6-8941-976d429d0389

A finance system for **Marrenby Construction Group**, a fictional international construction group with three companies:
one in the UK (GBP), one in Germany (EUR) and one in the UAE (AED). It runs on your own computer.

## Finance challenges

Try these fictional accounting exercises on GitHub. Open the evidence, make your decision and reveal the answer. There’s no prize or payment for taking part.

### Special exercise pack · [The October Finance Desk](SPECIAL-EXERCISE-PACK.md)

The finance director wants one number. How much did four transactions change the bank balance? Follow a steel invoice, a pay run, a disputed timesheet and a customer receipt, then explain why a colleague’s total differs.

Work through the five exercises here on GitHub, or open the [offline worksheet](OCTOBER-WORKSHEET.html), select **Download raw file** and open it in your browser for hints, instant feedback and a printable handover.

### Standalone challenges

**[The Double Payment Challenge](DOUBLE-PAYMENT-CHALLENGE.md)**

Kestrel appears twice in the bank file. Would you call the supplier for a refund?

**[The Project Margin Challenge](PROJECT-MARGIN-CHALLENGE.md)**

Only 72% of the cost budget is on the books. How much profit do you expect on the whole job?

**[The Balance Sheet Challenge](BALANCE-SHEET-CHALLENGE.md)**

Two drafts show the same cash balance but different profits. Which would you sign off?

For hints and feedback on the Double Payment and Project Margin challenges, open [the interactive edition](FINANCE-CHALLENGES.html), select **Download raw file** and open the saved HTML file in your browser. It works offline.

## Part 9 of 10: Controls and month-end close

Everything in Part 8, plus audit and controls: a month that will not close until its checks pass, approval limits, an audit log, audit findings, a compliance calendar, and backups that are checked by restoring them.

**Day 9 in 30 seconds**

https://github.com/user-attachments/assets/27ea1693-8f8c-4f01-a540-3e117850c044

**Day 9, the longer look** (1 minute 10 seconds)

https://github.com/user-attachments/assets/2ee61f1f-c8d0-4577-927f-d8004a17c9a0

The app is already built, and is being released here in 10 parts by 31 December 2026. Each part is the app as it stood at the end of that build
stage, so later parts add more and also fix faults found since.

## Bug found and fixed

Testing is a normal part of building software, and it is there to find mistakes. This one turned up on 23 December 2026,
while testing the finished app.

- **The bug:** the desktop version could stop its own server while its window was still open.
- **Why it happened:** Windows can add a compatibility setting to programs started from the desktop. The app passed that
  setting on to Microsoft Edge, which then restarted itself, and the app took the restart for someone closing the window.
- **The fix:** the app no longer passes the setting on. The desktop test now always switches the setting on, so it will
  catch this bug if it ever comes back.

The desktop version arrives in Part 10, with this fix in it. The parts before it run in your browser and were not affected.

## Please read first

- **Demonstration only.** This is not a system for real books. All data is fictional: every company, person and figure.
- **Early parts have known security gaps** that were found and worked on later. They are listed in `SECURITY.md`. Run it on
  your own computer only, never on a network, and never with real data.
- **Not advice.** Nothing here is tax, financial or legal advice.
- **MIT licence, no warranty.** See `LICENSE`. The music in the films is not covered by that licence.
- **No data collection.** The app makes no calls beyond its own local server.

## Run it (Windows, PowerShell, from this folder)

You need Python 3.13, Node.js 24 and Microsoft Edge.

```powershell
.\scripts\setup.ps1 -BasePython <path to python.exe 3.13>
$env:NSIMBE_DEMO_PASSWORD = '<choose a local demo password, 12 or more characters>'
.\scripts\reset-db.ps1
.\scripts\dev.ps1
```

If Windows says running scripts is disabled, first run `Set-ExecutionPolicy -Scope Process Bypass` in the same window.
Leave out `-BasePython` if the `py` launcher has Python 3.13. Then open http://127.0.0.1:5173 and sign in with any username
from `backend/app/demo_data/people.py` and the password you chose.

## Tests

```powershell
cd backend;  .venv\Scripts\python -m pytest -q
cd ..\frontend; npm run test
npm run e2e
```

## Earlier days

**Day 8: reports and planning**, in 30 seconds

https://github.com/user-attachments/assets/3df109b1-dfdf-4071-a1ed-10a5e64f6379

Day 8, the longer look (1 minute 14 seconds)

https://github.com/user-attachments/assets/e9afa586-6219-4d1a-b416-ac07e3fa25fd

**Day 7: payroll and expenses**, in 30 seconds

https://github.com/user-attachments/assets/ead38edd-7bed-4ab9-b0ba-f070190b8d1b

Day 7, the longer look (1 minute 13 seconds)

https://github.com/user-attachments/assets/5726b4c1-1069-455e-9653-03084fd578a1

**Day 6: project finance**, in 30 seconds

https://github.com/user-attachments/assets/e47e7a61-4642-49f8-9b2d-f8fb8766dd34

Day 6, the longer look (1 minute 20 seconds)

https://github.com/user-attachments/assets/441e63e4-5e9f-4c97-a834-78b04059788f

**Day 5: currency and treasury**, in 30 seconds

https://github.com/user-attachments/assets/db4b36c5-87f6-475f-8e14-a62cc5e9e371

Day 5, the longer look (1 minute 18 seconds)

https://github.com/user-attachments/assets/84b7138c-abb2-4b11-9a9e-8b7d159d7587

**Day 4: bank reconciliation**, in 30 seconds

https://github.com/user-attachments/assets/1a4de49f-c862-4795-a8fc-042b68b39f99

Day 4, the longer look (1 minute 18 seconds)

https://github.com/user-attachments/assets/de627826-f6a9-4432-8961-18a170847156

**Day 3: suppliers, customers and contractors**, in 30 seconds

https://github.com/user-attachments/assets/aed07b32-9281-4181-a721-8ca889f1208e

Day 3, the longer look (1 minute 27 seconds)

https://github.com/user-attachments/assets/b4708982-0e7b-4274-a15b-24a70e9ac807

**Day 2: general ledger**, in 30 seconds

https://github.com/user-attachments/assets/a8d4f6de-1b7e-417a-b936-9cea04f3ee27

Day 2, the longer look (1 minute 20 seconds)

https://github.com/user-attachments/assets/835070b0-0a34-4581-b5a6-8dd87225e706

**Day 1: companies, users and roles**, in 30 seconds

https://github.com/user-attachments/assets/a673b081-b0c9-428d-8f02-81ee6f436b5f

Day 1, the longer look (1 minute 25 seconds)

https://github.com/user-attachments/assets/213411f2-2744-4632-bc6e-440e1c621f1e

## Documents

`ARCHITECTURE.md` · `DATABASE_DESIGN.md` · `API_SPECIFICATION.md` · `DEMO_DATA_SPECIFICATION.md` · `FINANCIAL_RULES.md` · `TEST_STRATEGY.md` · `KNOWN_LIMITATIONS.md` · `APPLICATION_BUILDING_STANDARD.md` · `MASTER_BUILD_PROMPT.md` · `PROJECT_STATUS.md` · `CHANGELOG.md` · `SECURITY.md` · stage reports in `docs/stage-reports/`
