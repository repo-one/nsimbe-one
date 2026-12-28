# Video 5: FX and treasury

Series: Building a Finance Department in 10 Days. Source brief: `MASTER_BUILD_PROMPT.md` PART 10.8 and PART 9 Day 5, and the frozen bar scenarios E (FX revaluation), A (international supplier invoice, FX part) and the EUR 2m construction contract (`docs/financial-rules/bar/scenario-E.yaml`, `scenario-A.yaml`, `scenario-day5-eur-2m-contract.yaml` and their `.md` files, v2) with `CONVENTIONS.md` sections 3, 4, 5 and 6.
Target length: 150 seconds (inside the 90 to 150 second target). Language: British English. Everything on screen is real and synthetic: the companies, the customer ("Noordzee Energie B.V."), the supplier, the bank accounts, the users and **every exchange rate** are fictional demonstration data. No rate is market data and none comes from a live feed; the application says so itself on the rates and treasury screens.

**Status: script only. Nothing has been recorded.** No footage, screenshot or terminal capture for this video exists yet, and no Day 5 browser run has been relied on. Every shot below is marked "Not recorded". Screen routes were checked against `frontend/src/app/App.tsx` and the tab labels against `frontend/src/features/treasury/TreasuryLayout.tsx`: they exist in code. Button, field and column wording quoted from the screens is from the source and must still be read off the live screen when recording. Backend behaviour, field names and error codes are taken from the code that exists now. Day 5 end-to-end evidence (`docs/test-evidence/day-05/`) is produced by the lead's gate run and **did not exist when this script was written**; it is test evidence, not footage, and this script cites none of it.

Truthfulness rules for this video (PART 8.3 and 10.3):

- Terminal shots: type the exact command listed and show the real output of that command. Never paste, retype or edit output.
- **The ledger is not pre-built, and the video must not pretend it is.** The seed creates master data and synthetic demonstration rates and **no transactions**. The October ledger that scenario E revalues is created through the application before the shots in section 4 begin: the opening-balance journal at 30 September 2026 (the EUR bank opening balance), the Rheinstahl supplier journey (scenario A), the Bayern Fertigteile supplier invoice `BF-2026-3317`, the EUR 2m contract, the milestone invoice `INV-UK-1201` and the part receipt into `BA-UK-EUR-01`. Say so on screen (a caption such as "October ledger posted earlier through the application").
- **E-J1 is shown Proposed and is not approved in the bar journey.** The bar leaves it Proposed for the close (Day 9). If the approval is shown at all, show it on MPME, a non-bar entity, with its own figures, and say it is not the bar. Never show E-J1 as posted.
- Every figure, spoken or on screen, equals the bar exactly: read it off the live screen, check it against the YAML key in section 9, and **never round it** (say "five thousand, six hundred and forty-four pounds and forty-five pence", not "about five and a half thousand"). The figures are the bar's synthetic figures.
- The movement on the unbilled EUR 1,200,000.00 is **+£16,200.00 since signing**, and it is **not posted**. Say "not posted" every time it appears. Do not use any other movement figure for it: the bar names one October-only figure in its working notes, and it is not a bar figure and is not mentioned here.
- Figures and rates are synthetic. Say "synthetic" or show the application's "Synthetic demonstration data" band and the rates screen note.
- Do not show or imply anything that is not built (section 12): live market rates or any rate feed, hedge accounting, forward contracts or derivatives, the posting of the movement on unbilled exposure, contract revenue recognition beyond the milestone invoice (Day 6), automatic reversal of a revaluation, the approval and posting of E-J1 in the bar database (Day 9), and any claim that money moved at a bank: the application records and converts, it sends nothing.
- Do not say the application "gets rates from the market". Rates are seeded as synthetic data or typed in by a person.
- Never show the demo password. Set it off camera, or set it on camera with the characters hidden.

## 1. Title

Video 5: FX and treasury. Which of the exchange difference is real, and which is only an estimate?
On-screen title card text: "Building a Finance Department in 10 Days. Day 5: FX and Treasury". On every shot of the application the app's own "Synthetic demonstration data" band (in the top bar) is visible.

## 2. Opening hook (0 to 10 s)

> "Day five. In October the euro moved. On three euro balances, a net unrealised gain of five thousand, six hundred and forty-four pounds and forty-five pence. Is it real?"

Visual: title card for 2 s, then the revaluation preview's net unrealised figure (cut from shot 14), then the Proposed journal (cut from shot 16).

## 3. Full narration (about 150 s, about 350 words)

Read at a steady pace. Section timings follow PART 10.2. Figures are read off the live screen and checked against the bar YAML (section 9) before they are narrated.

**Opening hook (0 to 10 s)**

"Day five. In October the euro moved. On three euro balances, a net unrealised gain of five thousand, six hundred and forty-four pounds and forty-five pence. Is it real?"

**Business context (10 to 25 s)**

"We report in pounds, but a contract, a bank account and a supplier are in euros. When a rate moves there are two differences. Realised: cash moved. Unrealised: nothing moved, but a balance is worth a different number of pounds."

**Engineering explanation (25 to 60 s)**

"A rate is four-decimal text, found for the exact date; a missing rate is refused by name; every rate here is synthetic. Rates are added, never edited or deleted, and the database enforces that. Amounts are whole pence, rounded half-up: scenario E has an exact half, thirty-five thousand and six pounds, forty-four and a half pence, which becomes forty-five. A revaluation is prepared by one person and approved by another, checked in the engine, the API and the database."

**Working application (60 to 95 s)**

"On the two-million-euro contract, five hundred thousand euros arrives at 0.8710. The debtor is cleared at its own rate, 0.8660, and the difference, two thousand, five hundred pounds, is realised gain. At month end, 0.8725 revalues three euro balances: the bank, a gain of three thousand, eight hundred and seventy-five pounds; the debtor, a gain of one thousand, nine hundred and fifty pounds; the creditor, a loss of one hundred and eighty pounds fifty-five. The journal is Proposed, and its preparer cannot approve it. The one million, two hundred thousand euros not yet invoiced have moved sixteen thousand, two hundred pounds since signing: not posted."

**Unlimited-budget alternative (95 to 120 s)**

"With an unlimited budget: a treasury management system, for example Kyriba or FIS Quantum. [unsourced — source or cut before recording: nothing is said here about either product; see section 10.]"

**Conclusion (120 to 150 s)**

"Today: rates added and never changed; contracts with milestones linked to invoices; settlement into a chosen bank account, with realised FX; a revaluation proposed, then approved by someone else; exposure, conversions and intercompany funding. Not built: live market rates, hedge accounting, and contract revenue beyond the milestone invoice. [At time of writing, N backend tests pass: re-read from a fresh run, see `VIDEO_EVIDENCE_REGISTER.md`.]"

Word-count check before recording: the narration above is 346 words including the two bracketed placeholders (counted per section: hook 29, context 40, engineering 79, working application 104, alternative 31, conclusion 63), which is about 2.3 words a second over 150 seconds. The working-application section is the densest, about 3 words a second over its 35 seconds, so it is the one to rehearse first. Read it aloud with a timer. If it runs past 150 s, cut in this order: (1) the engineering explanation's rounding sentence; (2) the creditor clause of the working-application section (shot 15 still shows it); (3) the intercompany clause of the conclusion. Keep the realised and unrealised definitions, the exact-half sentence if possible, "Proposed", "its preparer cannot approve it" and "not posted": they carry the message. The supplier payment of scenario A (a realised loss) and the unbilled value in pounds are on screen only, not narrated.

## 4. Shot list

All paths are relative to the repository root `<repo>`. App URLs assume `scripts\dev.ps1` is running (web app `http://127.0.0.1:5173`, API `http://127.0.0.1:8000`). Screen routes are the real routes in `frontend/src/app/App.tsx` (verified in code, not yet seen running). "Evidence needed" says what must be captured from the real system. **Every shot: Not recorded.** The shots run in the order of the narration; the working-application shots (11 to 20) are cut to fit 60 to 95 s and the narration above is the master: if a shot cannot be shown in its slot, cut the shot, not the control message.

| # | Time | Section | Shot | Grounding (code or plan) | Evidence needed | Status |
|---|---|---|---|---|---|---|
| 1 | 0 to 2 s | Hook | Title card | Text from section 1 | None (text card) | Not recorded |
| 2 | 2 to 10 s | Hook | Split: the revaluation preview's net unrealised figure and the Proposed journal | Cut from shots 14 and 16 | Footage from shots 14 and 16 | Not recorded |
| 3 | 10 to 20 s | Context | Explainer card: realised FX (cash moved at a different rate to the booked one) and unrealised FX (a balance is worth a different amount of the functional currency); realised gain = received less carrying cleared for an asset, carrying cleared less paid for a liability; when the foreign currency strengthens an asset gains and a liability loses; "approver is not the preparer" | Drawn from `CONVENTIONS.md` section 5 and scenarios A and E; label it "illustration" | Slide made for the video | Not recorded |
| 4 | 20 to 25 s | Context | Currencies and rates tab: GBP, EUR, USD and AED, each with 2 minor-unit decimal places; GBP, EUR and AED are the entities' functional currencies, USD is a transaction currency; the rates table with the labels "Synthetic (bar)", "Synthetic (demo)" and "Entered" and the synthetic note | Route `/treasury/rates`; `GET /api/v1/currencies` (`functional_for`), `GET /api/v1/exchange-rates`; `frontend/src/features/treasury/RatesPage.tsx`; `SYNTHETIC_RATES_NOTE` in `treasuryCommon.ts`; seed `backend/app/demo_data/exchange_rates.py` | Screen recording; read the rate rows off the screen against `CONVENTIONS.md` section 4 | Not recorded |
| 5 | 25 to 33 s | Engineering | Code: a rate is looked up for the exact date and a missing one is refused by name; the text is stored at four decimal places | `backend/app/engines/fx_rates.py` `rate_for` (422 `rate_not_found`); `backend/app/engines/fx/rates.py` `parse_rate_text`, `create_rate` | Screen recording, lines highlighted | Not recorded |
| 6 | 33 to 41 s | Engineering | Code: half-up on the absolute value, then the unrealised formula | `backend/app/engines/ledger/money.py` `convert_half_up`; `backend/app/engines/fx/revaluation.py` `calculate_unrealised_fx` (revalued less carrying); `backend/app/engines/fx/realised.py` `calculate_realised_fx` | Screen recording | Not recorded |
| 7 | 41 to 49 s | Engineering | Database: rates are insert-only; a revaluation's approver is not its preparer | `backend/migrations/versions/0005_day5_fx_treasury.py` `_rate_triggers` and the CHECK `ck_fx_revaluations_approver_not_preparer`; `docs/database/data-dictionary.md` section "Day 5 triggers: FX and treasury" | Screen recording of the migration lines | Not recorded |
| 8 | 49 to 56 s | Engineering | Code: a revaluation journal is proposed by one user and posted by another through the ledger engine | `backend/app/engines/ledger/subledger.py` `propose_subledger_journal`, `approve_and_post_subledger_journal`; `backend/app/engines/fx/revaluation.py` `approve_fx_revaluation` (re-computes the items; `revaluation_stale`) | Screen recording | Not recorded |
| 9 | 56 to 60 s | Engineering | Architecture and ERD: the Day 5 tables | `docs/database/erd.md` (Diagrams 6, 7 and 8, rendered) | Rendered diagram on screen | Not recorded |
| 10 | 60 to 62 s | Working app | Terminal: fresh database, then the caption "October ledger posted earlier through the application" over the Ledger screen | Command `.\scripts\reset-db.ps1` with `NSIMBE_DEMO_PASSWORD` already set; real output (head `0005_day5_fx_treasury`, seed counts, ledger empty); the ledger is then filled off camera through the application as in section 5 | Real terminal output; Ledger screen `/gl/ledger` | Not recorded |
| 11 | 62 to 67 s | Working app | Contracts: `CT-UK-2026-007`, the customer, project CBE, contract value, signed date and signing rate; the three milestones with M1 linked to `INV-UK-1201` | Route `/treasury/contracts/:id`; `GET /api/v1/contracts/{id}`; `POST /api/v1/contracts`, `/milestones/{id}/link-invoice` (`contracts.manage`, user `hannah.doyle`); bar `inputs.project`, `inputs.milestones` | Screen recording; figures read off the screen | Not recorded |
| 12 | 67 to 73 s | Working app | The receipt and the realised FX: K-J2 in the ledger (Dr 1020, Cr 1100, Cr 7100) and the realised-FX register showing the gain; if used, the supplier payment line (A-J2, Dr 7100) with its loss | Routes `/treasury/transactions` (the "Realised FX register"), `/gl/ledger`; `GET /api/v1/fx-realised`; bank account choice on the receipt (`GET /api/v1/settlement-bank-accounts`); bar K-J2 and A-J2 | Screen recording; figures read off the screen | Not recorded |
| 13 | 73 to 76 s | Working app | The contract FX summary at 2026-10-31: every figure with its label, including the unbilled lines | Route `/treasury/contracts/:id` ("Contract foreign exchange figures", test ids `figure-*`); `GET /api/v1/contracts/{id}/fx-summary?as_at=2026-10-31`; `CONTRACT_FIGURES` in `treasuryCommon.ts` | Screen recording; figures read off the screen | Not recorded |
| 14 | 76 to 82 s | Working app | As `harriet.lowe` (Group Treasury Analyst, MCUK): Revaluation, "Prepare a revaluation", period October 2026, "Preview revaluation": the three items (E1, E2, E3) with carrying, closing rate, revalued, gain or loss in words, the totals and the journal lines it will propose | Route `/treasury/revaluations/new`; `POST /api/v1/fx-revaluations/preview` (`fx.revaluations.prepare`); `frontend/src/features/treasury/RevaluationPages.tsx`; bar E `inputs`, `expected.figures` | Screen recording; figures read off the screen | Not recorded |
| 15 | 82 to 86 s | Working app | "Prepare revaluation": the revaluation `FXR-UK-2026-10-01` is created Proposed; its journal lines show "0.00 EUR (revaluation)" on lines 1, 3 and 6 | `POST /api/v1/fx-revaluations` (201); bar E-J1 lines 1 to 6 | Screen recording; number read off the screen | Not recorded |
| 16 | 86 to 90 s | Working app | The detail screen: status Proposed; the preparer is not offered Approve; as `richard.ashworth` (Financial Controller) Approve and Reject are offered, and the approval confirmation names the net figure. **Do not click Approve in the bar database.** | `GET /api/v1/fx-revaluations/{id}` `allowed_actions`; `POST /approve` and `/reject` (`fx.revaluations.approve`; 403 `segregation_of_duties` for the preparer); `GET /api/v1/approvals` | Screen recording of the two users in turn | Not recorded |
| 17 | 90 to 93 s | Working app | Exposure: monetary exposure per currency and the contract exposure ("Unbilled", "At signing rate", "At closing rate", "Movement since signing — not posted") | Route `/treasury/exposure`; `GET /api/v1/fx-exposure?as_at=2026-10-31`; `ExposurePage.tsx` | Screen recording; figures read off the screen | Not recorded |
| 18 | 93 to 95 s | Working app | Optional, labelled "not the bar": MPME revaluation prepared by `mariam.alhashimi` and approved and posted by `omar.haddad`; the journal then reads Posted | MPME non-bar data, `/treasury/revaluations/:id`; `POST /api/v1/fx-revaluations/{id}/approve` | Screen recording of the real MPME run; no bar figure is narrated over it | Not recorded |
| 19 | 95 to 120 s | Alternative | Slide: what an enterprise treasury system typically adds | Section 10 (unsourced) | Slide made for the video, only if sourced | Not recorded |
| 20 | 120 to 150 s | Closing | Test summary (Pytest and Vitest, and Playwright if it has run) and the closing text | Evidence checklist, section 13 | Real terminal output or `docs/test-evidence/day-05/` | Not recorded |

## 5. Screen recording instructions

- Resolution 1920x1080, browser Microsoft Edge, zoom 100 percent, bookmarks and extensions hidden. Terminal: PowerShell, large font, about 100 columns, working directory the repository root, screen cleared before each command.
- Environment before recording (off camera): `.\scripts\setup.ps1` already run; the demo date is the default 2026-11-16 (`NSIMBE_DEMO_DATE` unset), so September 2026 and earlier are closed, October and November 2026 are open (the opening-balance journal needs 30 September 2026 closed; the revaluation needs October 2026 open); `NSIMBE_DEMO_PASSWORD` set to a 12+ character value that is not displayed.
- Shot 10 recreates the database on camera. The ledger must be empty at that point, then **filled through the application** before shot 11, in this order, so the figures are the bar's: (1) the opening-balance journal at 2026-09-30 with the eleven rows of `scenario-H.yaml` `inputs.opening_trial_balance`, which holds the EUR 250,000.00 bank opening balance on 1020 (prepared by `richard.ashworth`, approved and posted by `alison.crowther`; API only); (2) scenario A (Day 3 flow, with the bar's dates); (3) the Bayern Fertigteile invoice `BF-2026-3317`, EUR 40,122.00 dated 2026-10-20, project LCT, through the AP invoice flow with no purchase order, as `BF-J1` in `scenario-H.yaml` `expected.journals`; (4) the contract `CT-UK-2026-007` registered by `hannah.doyle` with milestones M1 to M3, the milestone invoice `INV-UK-1201` (K-J1; prepared by `emma.whitfield`, approved by `james.holloway`) linked to M1 by `hannah.doyle`, and the EUR 500,000.00 receipt of 2026-10-28 recorded by `emma.whitfield` into bank account `BA-UK-EUR-01` and approved by `richard.ashworth` (K-J2). The repository does this in `backend/tests/bar_journeys.py` (`walk_day5` and the functions it calls: `register_bar_contract`, `post_k_j1`, `link_bar_milestone`, `post_k_j2`, `post_bf_j1`) and `frontend/tests/e2e/support/d5.ts`; reuse them or repeat the steps by hand. Do not run `npm run e2e` while recording: it uses its own ports and a temporary database.
- Do not post, approve or reject anything else in MCUK October before shot 14: the revaluation reads the whole ledger and a stray foreign-currency balance changes the items.
- Start `.\scripts\dev.ps1` before shot 11 and wait until `http://127.0.0.1:8000/api/v1/health` responds.
- Two people are on camera for the revaluation: `harriet.lowe` (prepares) and `richard.ashworth` (sees Approve; does not click it). `hannah.doyle`, `emma.whitfield`, `james.holloway` and `alison.crowther` appear only in the set-up, off camera, except where shot 11 shows the contract. Use separate browser profiles or private windows and pre-position the sign-ins so the switches are quick and visible. Sign-in shows the username only; crop or pause when typing the password.
- Enter the bar's identifiers, dates and rates exactly as in the YAML (`CT-UK-2026-007`, `INV-UK-1201`, `BF-2026-3317`, signing date 2026-09-15, receipt date 2026-10-28, closing date 2026-10-31). The application looks the rates up from the synthetic rate table; it does not take them from the keyboard. The application assigns the numbers it issues itself (revaluation `FXR-UK-2026-10-01`, journal numbers): read them off the screen.
- Type nothing from this file into a field before reading it against the bar.

## 6. Code footage

Show each file for 4 to 6 seconds with the relevant lines highlighted. Do not scroll quickly.

| Shot | File | What to highlight |
|---|---|---|
| 5 | `backend/app/engines/fx_rates.py`, `backend/app/engines/fx/rates.py` | `rate_for` (exact date, `rate_not_found` naming the pair); `parse_rate_text` (text, at most four decimals, above zero) and `create_rate` (`rate_exists`, source `manual`) |
| 6 | `backend/app/engines/ledger/money.py`, `backend/app/engines/fx/revaluation.py`, `backend/app/engines/fx/realised.py` | `convert_half_up`; `calculate_unrealised_fx` (`revalued - carrying_minor`); `calculate_realised_fx` (asset: settled less carrying; liability: carrying less settled) |
| 7 | `backend/migrations/versions/0005_day5_fx_treasury.py` | `_rate_triggers` (the two insert-only triggers); the `fx_revaluations` CHECKs `approver_not_preparer` and `net_equals_gain_less_loss` |
| 8 | `backend/app/engines/ledger/subledger.py`, `backend/app/engines/fx/revaluation.py` | `propose_subledger_journal` (pending, no ledger entries); `approve_and_post_subledger_journal` (approver is not the preparer); `approve_fx_revaluation` (items recomputed, `revaluation_stale`) |
| optional | `backend/app/engines/treasury/contracts.py` | `contract_fx_summary` and `link_milestone_invoice` |
| optional | `backend/app/engines/fx/positions.py` | `MONETARY_ACCOUNT_CODES` (the only accounts that are revalued) |

## 7. Database footage

- The Day 5 ERD from `docs/database/erd.md` (Diagrams 6, 7 and 8, rendered), shown for 4 seconds.
- `docs/database/data-dictionary.md`: the `fx_revaluations` and `fx_revaluation_lines` sections and the section "Day 5 triggers: FX and treasury" (29 triggers).
- Optional, in a terminal: `cd backend; .venv\Scripts\alembic current` (expected `0005_day5_fx_treasury (head)`), real output only.
- Do not show a SQLite shell session of the demonstration database unless you have rehearsed it; the data dictionary is the evidence.

## 8. Working demonstration (script for shots 10 to 18)

Starting state: freshly reset database, the October ledger posted through the application as in section 5, `dev.ps1` running. The rates, dates and identifiers are the bar's; the application looks the rates up.

1. **Currencies and rates.** `harriet.lowe` opens FX and Treasury, Currencies and rates. GBP, EUR, USD and AED are listed with their precision. GBP, EUR and AED are the entities' functional currencies; USD is a transaction currency only. The rates table is filterable and every row is labelled Synthetic (bar), Synthetic (demo) or Entered, with the exact-date statement. The bar's eight EURGBP rows are among them. A new rate can be added by a Financial Controller or Treasury Analyst; there is no edit and no delete, and a second rate for the same pair and date is refused (409 `rate_exists`).
2. **The foreign-currency transaction.** The contract `CT-UK-2026-007` (EUR 2,000,000.00, signing rate looked up for 2026-09-15) with M1 linked to the approved invoice `INV-UK-1201` (K-J1: Dr 1100, Cr 4000, EUR 800,000.00 at 0.8660). The part receipt of EUR 500,000.00 into `BA-UK-EUR-01` (K-J2: Dr 1020 at 0.8710, Cr 1100 at the carrying rate 0.8660, Cr 7100).
3. **Realised FX.** The realised-FX register on the FX transactions tab lists the 7100 lines for October, each traced to its settlement, with a total that equals the ledger's 7100 movement for the range.
4. **The contract FX summary.** At 2026-10-31 the contract page shows the 17 figures, each labelled, down to the unbilled lines and the movement since signing, labelled not posted.
5. **Revaluation.** `harriet.lowe` previews October 2026: the three items at the closing rate of 2026-10-31, carrying, revalued and the gain or loss in words, and the journal lines it will propose. She prepares it: it is Proposed. She is not offered Approve. `richard.ashworth` is offered Approve and Reject; the confirmation names the net figure. In the bar database the approval is **not** clicked: E-J1 stays Proposed for the close (Day 9).
6. **Exposure.** The exposure tab shows the monetary exposure per currency at the as-at rate where one exists, and the contract's unbilled exposure with its movement since signing, labelled not posted.
7. Optional, labelled "not the bar": MPME. `mariam.alhashimi` prepares a revaluation and `omar.haddad` approves it; the journal posts and reads Posted. This shows the whole control path on non-bar data and uses no bar figure.
8. Optional: the approval queue of `richard.ashworth` before step 5's approval shows the proposed revaluation waiting for him.

Counts and figures shown on screen come from the live app and the bar (`scenario-E.yaml`, `scenario-A.yaml`, `scenario-day5-eur-2m-contract.yaml`), not from this file.

## 9. Technical explanation (for the voice-over and on-screen captions)

Figures, with the bar field each comes from (read the live screen against the YAML before narrating; both must agree). They are the bar's synthetic figures. YAML file abbreviations: **E** `scenario-E.yaml`, **C** `scenario-day5-eur-2m-contract.yaml`, **A** `scenario-A.yaml`. "Spoken as" is the form used in the narration; every spoken figure is the exact bar value.

| Figure (synthetic) | Value | Spoken as | Bar source (YAML key) |
|---|---|---|---|
| Revaluation date | 2026-10-31 | "month end" | E `inputs.revaluation_date` |
| Closing rate | 0.8725 | "0.8725" | E `inputs.closing_rate` |
| E1 EUR bank balance (BA-UK-EUR-01) | EUR 750,000.00 Dr | on screen | E `inputs.open_foreign_currency_monetary_balances` E1 `eur_balance_minor` 75000000 |
| E1 GBP carrying amount | £650,500.00 | on screen | E1 `gbp_carrying_minor` 65050000 |
| E1 revalued | £654,375.00 | on screen | E `expected.figures.e1_revalued_minor` 65437500 |
| E1 unrealised FX | +£3,875.00 gain | "a gain of three thousand, eight hundred and seventy-five pounds" | `e1_unrealised_fx_minor` 387500 |
| E2 EUR debtor (INV-UK-1201) | EUR 300,000.00 Dr | on screen | E2 `eur_balance_minor` 30000000 |
| E2 GBP carrying amount | £259,800.00 | on screen | E2 `gbp_carrying_minor` 25980000 |
| E2 revalued | £261,750.00 | on screen | `e2_revalued_minor` 26175000 |
| E2 unrealised FX | +£1,950.00 gain | "a gain of one thousand, nine hundred and fifty pounds" | `e2_unrealised_fx_minor` 195000 |
| E3 EUR creditor (BF-2026-3317) | EUR 40,122.00 Cr | on screen | E3 `eur_balance_minor` 4012200 |
| E3 GBP carrying amount | £34,825.90 | on screen | E3 `gbp_carrying_minor` 3482590 |
| E3 revalued | £35,006.45 | on screen | `e3_revalued_minor` 3500645 |
| The exact half | £35,006.445, 3,500,644.5 minor units, becomes £35,006.45 | "thirty-five thousand and six pounds, forty-four and a half pence ... forty-five" | `scenario-E.md` section 2 (E3 workings) and `CONVENTIONS.md` section 3 |
| E3 unrealised FX | −£180.55 loss | "a loss of one hundred and eighty pounds fifty-five" | `e3_unrealised_fx_minor` -18055 |
| Net unrealised FX (7200) | +£5,644.45 gain | "five thousand, six hundred and forty-four pounds and forty-five pence" | `net_unrealised_fx_7200_minor` 564445 |
| Journal total Dr = Cr | £6,005.55 | on screen | `journal_total_dr_eq_cr_minor` 600555 |
| Journal status | Proposed | "Proposed" | E `expected.figures.journal_status` |
| Items revalued | 3 | "three" | `items_revalued` |
| E-J1 line amounts | 387500, 387500, 195000, 195000, 18055, 18055 (transaction amount 0 on lines 1, 3 and 6) | on screen | E `expected.journals` E-J1 lines 1 to 6 |
| Contract value | EUR 2,000,000.00 | "two-million-euro" | C `inputs.project.contract_value_eur_minor` and `expected.figures.contract_value_eur_minor` 200000000 |
| Signed date | 2026-09-15 | on screen | C `inputs.project.signed_date` |
| Rate at signing | 0.8590 | on screen | C `inputs.rate_at_signing` |
| Contract value at the signing rate | £1,718,000.00 | on screen, "reference only" | C `contract_gbp_at_signing_reference_minor` 171800000 |
| Milestone 1 invoiced | EUR 800,000.00; £692,800.00 at 0.8660 | on screen | C `m1_invoiced_eur_minor` 80000000, `m1_invoiced_gbp_minor` 69280000, `inputs.m1_invoice.rate` |
| Receipt | EUR 500,000.00 at 0.8710 = £435,500.00 | "five hundred thousand euros ... 0.8710" | C `receipt_eur_minor` 50000000, `inputs.receipt.rate`, `receipt_gbp_at_0_8710_minor` 43550000 |
| Debtor cleared at the carrying rate | £433,000.00 at 0.8660 | "0.8660" | C `debtor_cleared_at_carrying_rate_minor` 43300000 |
| Realised FX on the receipt | +£2,500.00 gain | "two thousand, five hundred pounds" | C `realised_fx_minor` 250000 |
| Open debtor at 31 Oct | EUR 300,000.00; carrying £259,800.00; revalued £261,750.00 | on screen | C `open_debtor_at_31_oct_eur_minor` 30000000, `open_debtor_carrying_before_revaluation_minor` 25980000, `open_debtor_revalued_at_0_8725_minor` 26175000 |
| Unrealised FX on the debtor | +£1,950.00 gain | as E2 above | C `unrealised_fx_on_debtor_minor` 195000 |
| Unbilled contract value | EUR 1,200,000.00 | "one million, two hundred thousand euros" | C `unbilled_contract_value_eur_minor` 120000000 |
| Unbilled value at the signing rate | £1,030,800.00 | on screen | C `unbilled_exposure_at_signing_rate_minor` 103080000 |
| Unbilled value at the closing rate | £1,047,000.00 | on screen | C `unbilled_exposure_at_closing_rate_minor` 104700000 |
| Movement on the unbilled exposure since signing (not posted) | +£16,200.00 | "sixteen thousand, two hundred pounds since signing: not posted" | C `fx_movement_on_unbilled_exposure_since_signing_not_posted_minor` 1620000 |
| FX recognised from the contract in October | +£4,450.00 (includes £1,950.00 unrealised, which posts only when the October revaluation E-J1, Proposed, is approved) | on screen only | C `recognised_fx_from_contract_in_october_minor` 445000 |
| Supplier invoice (Rheinstahl, RB-2026-88213) | EUR 125,000.00 = £108,125.00 at 0.8650 | on screen | A `invoice_amount_eur_minor` 12500000, `invoice_gbp_at_0_8650_minor` 10812500, `inputs.rate_at_invoice_gl_date` |
| Supplier payment (PAY-UK-3310) | £108,750.00 at 0.8700 | on screen | A `gbp_paid_at_0_8700_minor` 10875000, `inputs.payment.bank_conversion_rate` |
| Realised FX on the supplier payment | −£625.00 loss | on screen | A `realised_fx_minor` -62500 (A-J2 line 2: 7100 Dr 62500) |

- **Two kinds of difference.** Realised FX arises when cash moves, measured against the carrying amount of the document cleared (`CONVENTIONS.md` section 5): for an asset (a debtor, cash) the gain is the functional amount received less the carrying amount cleared; for a liability (a creditor) the gain is the carrying amount cleared less the functional amount paid; positive is a gain, negative a loss (scenario A: paid £108,750.00 against a carrying amount of £108,125.00 is a loss of £625.00). When the foreign currency strengthens, a foreign asset shows a gain and a foreign liability a loss. the sign is shown in words, never by colour alone. Unrealised FX arises at a period end, when no cash has moved: the balance is revalued at the closing rate and the adjustment is posted to 7200. Neither is allocated to project cost.
- **The carrying amount.** An open foreign-currency document is carried at its original functional amount, less what earlier settlements cleared, plus the adjustments of posted revaluations. A part payment clears the amount times the carrying rate; a full payment clears whatever remains. That is why the debtor in the contract is cleared at 0.8660, its own rate, and the realised figure is measured against it.
- **Rates.** Quoted as functional currency per one unit of the transaction currency, four decimal places, text, found by exact date. There is no inverse, cross-rate or nearest-date derivation. The seed holds the bar's eight EURGBP rates and 496 generated demonstration rates for eight other pairs; a user can add one more at a time. All are synthetic.
- **A revaluation is a proposal until a second person approves it.** Preview computes and saves nothing. Prepare creates the revaluation (Proposed) and its journal (pending approval, no ledger entries). Approval recomputes the items, refuses if anything changed since (409 `revaluation_stale`), and posts the journal unchanged. It is not reversed next period: the next revaluation starts from the new carrying amount. The approver is not the preparer in the engine, the API and the database.
- **Journal lines.** One pair of lines per item with a non-zero adjustment, debit first; the revalued item's line carries a transaction amount of 0 in its own currency and the closing rate; the 7200 line is in the functional currency at 1.0000. Revaluation lines are exempt from the conversion check; every other foreign-currency line must pass it.
- **Exposure.** Monetary exposure is every foreign-currency bank account, debtor and creditor, valued at the as-at rate where one exists (otherwise the screen says there is no rate for the pair on that date). The economic exposure of a contract is the part not yet invoiced, valued at the signing rate and at the closing rate. Its movement is **not posted**: no journal line carries it.
- **Why integers:** pence are whole numbers; no floating point anywhere, frontend included. Rates are text.
- **Limits to state if asked:** every rate is synthetic; no market feed; no hedge accounting, forwards or derivatives; no contract revenue recognition beyond the milestone invoice (Day 6); a revaluation is not reversed in the next period; E-J1 stays Proposed in the bar database until Day 9; payroll and tax flows are not in the liquidity forecast. There is no backup procedure (`DATABASE_DESIGN.md` section 7).

## 10. Enterprise alternative

Comparison required by PART 9 Day 5: Kyriba and FIS Quantum (treasury management systems). No prices. **Everything on this slide is unsourced: source or cut before recording.** This script deliberately makes no statement about how Kyriba, FIS Quantum or any treasury platform is built, which features, versions or modules it has, what it costs, how it performs or how many customers it has, because none of it has been checked against current public vendor documentation. No source is cited because none has been read.

Candidate slide content, as general categories of what an enterprise treasury management system typically adds to a build like this (these are not claims about Kyriba or FIS Quantum, and must not be presented as such):

- Live market rate feeds, in place of synthetic rates that are seeded or typed one at a time.
- Hedging and derivatives: forward contracts, hedge accounting and its documentation, in place of none.
- Bank connectivity and payment execution, in place of recording only: this application sends nothing.
- Cash forecasting at higher volume and with probability weighting, in place of a computed liquidity forecast with stated assumptions and no weighting.
- Multi-level approval, limits and delegation, in place of one approver other than the preparer.

Closing line for this section: the core is what carries over: rates by exact date that are never edited, a carrying amount that every settlement and revaluation is measured against, a revaluation that is proposed by one person and posted by another, and an exposure figure that is shown and never posted.

**Before recording: for Kyriba and FIS Quantum, check every line against current public vendor documentation and cite the page (title, publisher, date read) next to the line on the slide, and delete any line, or any vendor, that cannot be sourced. If none can be sourced, cut the section and use the time elsewhere.** Do not show product logos or screenshots without checking the vendors' usage terms. Nothing on this slide has been checked yet.

## 11. Closing (120 to 150 s)

Narration as in section 3. Final on-screen text: "Day 5 complete: rates, contracts, realised FX, revaluation, exposure, FX transactions, intercompany. Not built yet: live market rates, hedge accounting." Then: "Day 6: Construction project finance".

## 12. Required completed features

Required by PART 10.8 and PART 9 Day 5, all to be demonstrated from the real system (status of each is tracked in `VIDEO_EVIDENCE_REGISTER.md`):

- GBP, EUR, USD and AED: the currency list with precision (GBP, EUR and AED are the entities' functional currencies; USD is a transaction currency).
- Exchange rates: listed, filtered, labelled synthetic, with an exact-date rule and insert-only entry.
- A foreign-currency transaction: the EUR 2m contract's milestone invoice and the part receipt into the EUR bank account, with the realised FX.
- Revaluation: scenario E, items E1 to E3, the exact half, the journal E-J1 Proposed, prepared by one user and offered for approval to another.
- The FX journal: E-J1 line by line (transaction amount 0 on the revalued item lines, the closing rate, the 7200 lines).
- Exposure: monetary exposure per currency and the contract's unbilled exposure, the movement since signing labelled not posted.
- An explanation of realised and unrealised FX in plain terms.

Not required and not to be shown or implied: live market rates, hedge accounting, forwards or derivatives, the posting of the unbilled movement, contract revenue recognition beyond the milestone invoice, the approval and posting of E-J1 in the bar database, any claim that the application moved money or reads a bank directly, and any claim that the database is backed up or recoverable.

## 13. Evidence checklist

Tick each item only after the footage has been shot from the real system. Nothing is ticked at the time of writing. Verification status for each item is tracked in `VIDEO_EVIDENCE_REGISTER.md`.

- [ ] `.\scripts\reset-db.ps1` real output on screen (head `0005_day5_fx_treasury`, ledger empty).
- [ ] The October ledger posted through the application (opening balances, scenario A, the Bayern invoice, the contract, `INV-UK-1201`, the receipt), with the caption saying so.
- [ ] Currencies and rates tab: GBP, EUR, USD and AED; rate labels; the synthetic note.
- [ ] The contract `CT-UK-2026-007` with M1 linked to `INV-UK-1201`; K-J1 and K-J2 in the ledger; the realised gain of the receipt.
- [ ] The contract FX summary at 2026-10-31 with its labelled figures.
- [ ] Preview of the revaluation: three items, the closing rate, gain or loss in words, the proposed journal lines.
- [ ] The revaluation prepared and Proposed; the preparer not offered Approve; Approve and Reject offered to `richard.ashworth`; Approve not clicked in the bar database.
- [ ] Exposure tab with the movement since signing labelled not posted.
- [ ] Optional MPME approval and posting, labelled "not the bar".
- [ ] Code shown: `fx_rates.py` and `rates.py`, `money.py`, `revaluation.py`, `realised.py`, `subledger.py`, the Day 5 migration triggers.
- [ ] ERD from `docs/database/erd.md` (Diagrams 6, 7 and 8).
- [ ] Test summary lines from a real run, or from `docs/test-evidence/day-05/`, labelled "at time of writing".
- [ ] Enterprise slide: every line sourced from current public vendor documentation for Kyriba and for FIS Quantum, with the page cited, or cut; no prices; no logos without permission.
- [ ] Every figure on screen and in the narration read against the bar YAML, none rounded.
- [ ] No password, token or cookie visible in any shot.
- [ ] No statement that live market rates, hedge accounting or the posting of E-J1 exist.
