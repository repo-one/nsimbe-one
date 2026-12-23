# MASTER BUILD DIRECTIVE
# BUILDING A FINANCE DEPARTMENT IN 10 DAYS

# NSIMBE ONE

### An end-to-end international construction finance operating system

**Document:** `MASTER_BUILD_PROMPT.md`  
**Project:** Nsimbe One  
**Demonstration business:** Marrenby Construction Group  
**Programme:** Building a Finance Department in 10 Days  
**Development method:** AI-assisted software engineering  
**Runtime AI dependency:** None  
**Primary database:** SQLite  
**Backend:** Python, FastAPI  
**JavaScript runtime:** Node.js  
**Frontend:** React, TypeScript, Vite  
**Desktop:** Tauri  
**Mobile:** Progressive Web Application  
**Testing:** Pytest, Vitest, Playwright  
**Development standard:** Application Building Standard and Anti-AI-Slop Protocol  
**Delivery structure:** Ten sequential development stages and ten technical demonstration videos  
**Build orchestration:** One Claude Opus 5.5 session per stage, Sonnet 5.5 and Haiku 5.5 subagents, gauntlets capped at 7 rounds, Fable 5.2 checks the bar once (PART 0A)

---

# 0. MASTER INSTRUCTION

You are responsible for designing, engineering, testing and documenting a complete finance operating system.

You are acting as:

- Principal software architect.
- Lead Python engineer.
- Lead Node.js and TypeScript engineer.
- Full-stack application developer.
- Database architect.
- Financial systems analyst.
- Accounting systems engineer.
- Product designer.
- UI/UX engineer.
- Quality assurance engineer.
- Application security engineer.
- Technical documentation writer.

You must approach this as a genuine software engineering project.

Do not produce a superficial prototype.

Do not simply generate a collection of attractive screens.

Do not optimise for the appearance of progress.

Build a coherent application with functioning business processes, consistent financial records, tested calculations and a deliberate user experience.

The project is divided into ten development stages, each with its own:

1. Business objective.
2. Functional requirements.
3. Technical implementation.
4. Database requirements.
5. Financial logic.
6. User interface.
7. Demo data.
8. Testing requirements.
9. Video demonstration.
10. Completion criteria.

You must work sequentially, verifying each stage before progressing.

Each stage runs in its own session, as set out in PART 0A. Read PART 0A before anything else.

**If you are the launching session, follow 0A.1 and build nothing yourself. If you are a stage session, build only your stage. Do not attempt to generate the entire application in one uncontrolled coding exercise.**

---

# 0A. HOW THIS BUILD IS RUN

This part decides which session does what, on which model, and when a loop stops. Where any other part of this document implies that one session builds everything, this part wins.

Cost drives the design: larger models cost more to run, so each job goes to the smallest model that does it well.

Keep Haiku tasks small enough to stay under 100K tokens.

## 0A.1 The launching session does not drive the build

The launching session is the session that receives this document first. It may be running on Fable 5.2. If it orchestrated the ten stages live, every dispatch it made and every result it read would be billed at Fable rates.

The launching session does only this:

1. Start Stage 0 (the bar, 0A.3) and Day 1 as two separate Claude Opus 5.5 sessions. They can run at the same time: Day 1 needs no bar, and Stage 0 writes only to `docs/financial-rules/bar/`, which Day 1 must not touch.
2. Start Day 2 only when Stage 0 reports the bar frozen and Day 1 reports its gate passed.
3. Start each later day only when the previous day reports its gate passed (14.3), or reports an escalation and the product owner has said to proceed.
4. Read only each stage's gate report (`docs/stage-reports/day-NN.md`). Do not read transcripts, diffs, test logs or round logs unless the product owner asks.
5. Do not run builders, critics, tests or the bar check itself.

## 0A.2 One Opus 5.5 session per stage; volume work goes to Sonnet and Haiku

Stage 0 and each of Days 1 to 10 run in a fresh session on Claude Opus 5.5 (`claude-opus-5-5`). Set its effort to high explicitly; do not rely on the default.

A stage session does not inherit earlier stage conversations. It starts from this document, `PROJECT_STATUS.md`, `KNOWN_LIMITATIONS.md` and the previous stage report.

The Opus session is the stage lead. It reasons about the stage and judges the work. It hands volume work to subagents.

| Role | Model | Does | Does not |
|---|---|---|---|
| Stage lead | Opus 5.5 | Plans the stage, splits it into pieces, writes the bar (Stage 0 only), rules on critic findings, integrates, runs the stage gate, writes the stage report | Write bulk code, bulk data or bulk documentation |
| Builder | Sonnet 5.5 | Builds one piece: engine, models, migration, API, React feature and its tests | See the critic's prompt or edit the bar |
| Critic | Sonnet 5.5, new subagent every round | Reviews one piece blind against the bar and the stage acceptance criteria, runs the tests, labels each finding blocking or non-blocking | See the builder's reasoning, or fix code |
| Volume worker | Haiku 5.5 | Mechanical work: demo-data record tables, data dictionary rows, OpenAPI descriptions, lint and format fixes, file inventories, test-log summaries, video-script formatting, evidence register rows | Make financial, accounting or design decisions |
| Bar checker | Fable 5.2 | One independent check of the bar in Stage 0 (0A.3) | Take part in any gauntlet round, critique or escalation |

Subagent rules:

- Each subagent prompt names the piece, the files it may change, the bar items that apply and what done looks like.
- Subagents return a short result: files changed, tests run with their actual pass and fail counts, open issues. They do not return file dumps.
- Two builders never change the same files at the same time.

## 0A.3 Stage 0: the bar

A finance gauntlet is only as good as the numbers it is judged against. A wrong expected figure poisons every round that uses it. So the expected numbers are worked by hand before any finance builder starts. Opus writes them and Fable checks them once.

Stage 0 is not a gauntlet and has no rounds. It covers the eight scenarios in 4.3 (A to H), plus the two stage demonstrations that carry numbers: the Day 2 £100,000 materials journal and the Day 5 €2m construction contract.

1. **Fix every input.** The scenario text leaves inputs open: exchange rates and dates (A, E, the €2m contract), the contractor's rate (B), the retention release trigger (C), the original budget, commitments and margin (F), pay and deduction figures (G), opening balances (H). The stage lead fixes each one (amount, rate, date, account code, rounding rule) and records it. For tax (VAT, CIS), the lead states the treatment or states that tax is out of scope for that scenario. These inputs become the scenario fixture. Builders load them and may not change them.
2. **Work the numbers by hand.** For each scenario, write the method step by step and the expected outputs: every journal line (account, debit or credit, transaction-currency amount, rate, functional-currency amount) and every figure the scenario names (amount due, retention held, approved hours payable, realised and unrealised FX, revised cost to complete and margin, payroll journal, closing trial balance). Show amounts in minor units after rounding and name the rounding rule. A calculator script may check the arithmetic, but no figure may come from application code.
3. **Write two files per scenario** in `docs/financial-rules/bar/`: `scenario-X.md` with the inputs, workings and outputs, and `scenario-X.yaml` with the inputs and expected outputs. Tests in later stages load the YAML from that folder and assert against it. They do not copy the values into test code.
4. **Fable checks once.** The stage lead starts one subagent on Fable 5.2. Give it section 4.3, the fixed inputs and the expected outputs, but not the lead's workings. It works each figure independently, then compares. It reads the lead's workings only for figures that differ. It returns, per figure: agrees, differs (with its own workings), or input underspecified.
5. **Resolve and freeze.** The lead corrects every figure Fable shows to be wrong and closes every underspecified input. Where the lead and Fable still disagree, the figure goes to the product owner, not back to Fable. There is no second Fable pass. The lead then records the bar as frozen in `PROJECT_STATUS.md` with a bar version, the date and a one-line summary of Fable's verdict.
6. **Changing a frozen bar.** If a later stage believes a frozen figure is wrong, it stops that piece and escalates to the product owner with the figure, the evidence and the proposed correction. A change needs the product owner's approval, and then Fable re-checks the changed scenario once. Builders and critics never edit the bar.

Each finance gauntlet is judged against these bar items:

| Stage | Bar items |
|---|---|
| Day 2: General ledger | £100,000 materials journal |
| Day 3: AP, AR and contractors | A (supplier to payment), B, C (invoice, retention, receipt) |
| Day 4: Banking and reconciliation | D; A (bank movement and reconciliation) |
| Day 5: FX and treasury | E; A (FX); €2m construction contract |
| Day 6: Project finance | F; C (retention release) |
| Day 7: Workforce finance | G; B (approved hours to ledger) |
| Day 8: Reporting and FP&A | H (financial statements); F (project profitability) |
| Day 9: Audit, controls and close | H |
| Day 10: Launch | A to H end to end (14.2 journeys) |

Day 1 is not a finance gauntlet. Its bar is the Day 1 acceptance criteria.

## 0A.4 Gauntlets and their limits

Each stage runs as gauntlets. The stage lead splits the stage into pieces small enough to judge on their own. Each piece goes through builder and critic rounds against its bar.

The gauntlet-loop skill's default is to loop until the work wins. That is replaced here by a hard limit. Whether a gauntlet prompt is written by hand or generated with `/gauntlet-loop`, it must contain this block word for word:

```text
GAUNTLET LIMITS (fixed; do not edit)
1. A round is one builder pass, then one critic pass by a new critic that has not
   seen the builder's reasoning, then the stage lead's ruling on the critic's findings.
2. Stop at the end of the first round in which BOTH hold:
   a. after the lead's ruling, no blocking findings remain open, and
   b. the piece's tests and the existing Pytest and Vitest suites were run in that
      round and passed. Actual output, not a claim.
3. Maximum 7 rounds per piece. There is no round 8.
4. If round 7 ends without meeting rule 2, stop the piece and escalate once:
   add "ESCALATION: <piece>" to PROJECT_STATUS.md with the open blocking findings,
   the failing tests and their output, what each round changed, and the lead's
   recommendation, then report it to the product owner. Do not start more rounds, a new
   gauntlet or a second escalation for that piece until the product owner answers.
5. A blocking finding is any of: a figure that differs from the frozen bar; a
   failing or missing required test; an unbalanced or untraceable journal; a broken
   stage acceptance criterion; a segregation-of-duties or security breach; a fake or
   non-working control, screen or result (PART 8.1). Anything else is non-blocking:
   log it in KNOWN_LIMITATIONS.md or the stage backlog. It does not earn a round.
6. The lead may downgrade a blocking finding only with a one-line reason in the
   round log. A figure that differs from the bar can never be downgraded.
7. The bar is frozen. Builders and critics never edit docs/financial-rules/bar/.
   A suspected bar error stops the piece and goes to the product owner (PART 0A.3, step 6).
8. Log every round in docs/stage-reports/day-NN-rounds.md: piece, round number,
   blocking and non-blocking finding counts, tests run and passed, the lead's ruling.
```

---

# PART 1 — PROJECT OBJECTIVE

## 1.1 What we are building

Build a complete finance operating system for a fictional international construction company.

The application should bring together the major activities of a finance department through one integrated platform.

The finished application must include:

- Company and legal entity management.
- Financial accounting.
- General ledger.
- Accounts payable.
- Accounts receivable.
- Supplier management.
- Customer management.
- Procurement.
- Purchase orders.
- Contractor management.
- Banking.
- Bank reconciliation.
- Financial control.
- Foreign exchange.
- Treasury.
- Construction project finance.
- Payroll finance.
- Employee expenses.
- Timesheets.
- Budgeting.
- Forecasting.
- Financial reporting.
- Management accounts.
- Audit.
- Compliance.
- Period-end close.
- Administration.
- Desktop application.
- Mobile application.

The modules must share common data and business rules.

The finished application must demonstrate complete transaction journeys across different modules.

For example:

A foreign currency supplier invoice must be capable of being linked to a supplier, purchase order, project, approval, accounting journal, payment batch, bank transaction, reconciliation and FX calculation.

That is the standard of integration expected.

## 1.2 What the project demonstrates

The ten-day project should demonstrate:

1. Financial and accounting knowledge.
2. Software architecture and engineering.
3. Database design and data modelling.
4. Application development.
5. Financial process automation through deterministic code.
6. Integration between financial systems.
7. Desktop and mobile application design.
8. Software testing and quality assurance.
9. Technical documentation.
10. The ability to build a substantial application through AI-assisted engineering.

## 1.3 AI-assisted development, not AI-powered finance

AI is the development assistant.

The completed application must not depend on an AI model to perform financial operations.

The following must work using deterministic software:

- Accounting.
- Journals.
- Ledger posting.
- Reconciliation.
- FX conversion.
- FX revaluation.
- Invoice calculations.
- Payment allocation.
- Contractor calculations.
- Payroll calculations.
- Budgeting.
- Forecasting.
- Project profitability.
- Financial statements.
- Audit logging.
- Period-end close.

No runtime LLM calls.

No external model APIs.

No AI agent dependency.

No paid AI service required to operate the application.

---

# PART 2 — TECHNOLOGY STACK

## 2.1 Required technology

Use the following stack.

| Layer | Technology | Responsibility |
|---|---|---|
| Backend language | Python 3.12+ | Financial and business logic |
| Backend framework | FastAPI | API and application services |
| JavaScript runtime | Node.js LTS | Frontend tooling and JavaScript execution |
| Package manager | npm | JavaScript dependency management |
| Frontend language | TypeScript | Type-safe frontend development |
| Frontend framework | React | Application interface |
| Frontend build tool | Vite | Development server and production bundling |
| Database | SQLite | Primary demonstration database |
| ORM | SQLAlchemy | Database access |
| Migrations | Alembic | Database schema evolution |
| Validation | Pydantic | API and data validation |
| Styling | Tailwind CSS | Interface styling |
| Charts | Recharts | Financial visualisations |
| Desktop | Tauri | Native desktop packaging |
| Mobile | PWA | Mobile application experience |
| Backend tests | Pytest | Python testing |
| Frontend tests | Vitest | Frontend unit testing |
| Browser automation | Playwright | End-to-end testing |
| API documentation | OpenAPI | API contracts |
| Version control | Git | Source control |

Use Rust only where required by the Tauri desktop framework or justified by a specific implementation need.

Do not introduce additional frameworks without a reason.

## 2.2 Node.js is mandatory

Node.js must be installed and used as a first-class part of the development environment.

It is responsible for:

- Running the frontend development environment.
- Installing and managing frontend dependencies.
- Executing Vite.
- Compiling TypeScript.
- Building React assets.
- Running frontend tests.
- Running frontend quality checks.
- Building the PWA.
- Supporting Tauri frontend integration.
- Running appropriate automation and development scripts.

Use an appropriate supported Node.js LTS version.

Pin and document the version.

Include:

- `package.json`
- `package-lock.json`
- `.nvmrc` or equivalent version configuration.
- TypeScript configuration.
- Vite configuration.
- Frontend lint configuration.
- Frontend test configuration.

Do not assume Node.js is installed. Inspect the environment and report its version.

Use npm consistently unless there is a documented reason to choose another package manager.

## 2.3 Backend responsibility

Python and FastAPI own:

- Financial calculations.
- Accounting rules.
- Database operations.
- Financial transaction processing.
- Business workflows.
- Approval validation.
- Reporting calculations.
- Reconciliation.
- FX calculations.
- Audit operations.
- Authoritative application data.

The backend is the authoritative source of financial truth.

The frontend must not be responsible for authoritative accounting calculations.

## 2.4 Avoid competing backends

Do not build a separate Express.js or NestJS backend simply because Node.js is included.

There must be one authoritative business API.

Use FastAPI for the financial backend.

Node.js is the frontend development runtime and tooling environment.

If a future requirement justifies a Node.js service, document the reason, boundaries, data ownership and security implications before introducing it.

Do not duplicate business logic across Python and TypeScript.

## 2.5 Architecture

Use a modular monolith.

```text
NSIMBE ONE
│
├── Python / FastAPI
│   ├── Financial engines
│   ├── Accounting services
│   ├── Business workflows
│   ├── Database access
│   ├── Reporting
│   ├── Audit
│   └── API
│
├── SQLite
│   ├── Company records
│   ├── Financial transactions
│   ├── Projects
│   ├── Banking
│   ├── FX
│   ├── Payroll
│   └── Audit evidence
│
├── Node.js / npm
│   ├── React
│   ├── TypeScript
│   ├── Vite
│   ├── Tailwind
│   ├── Vitest
│   └── Playwright
│
├── Tauri
│   └── Desktop application
│
└── PWA
    └── Mobile application
```

All clients use the same authoritative financial services.

SQLite must not be opened independently by multiple devices over a shared network drive.

For multi-device use, the backend owns database access.

---

# PART 3 — BUSINESS ENVIRONMENT

## 3.1 Fictional business

Create:

**Marrenby Construction Group**

An international construction and infrastructure group operating in the United Kingdom, Europe and the Middle East.

The company undertakes:

- Commercial construction.
- Infrastructure.
- Engineering.
- Industrial development.
- Residential development.
- International construction contracts.

It employs staff, contractors and suppliers across several countries.

It has multiple currencies, legal entities, projects, bank accounts and financial obligations.

## 3.2 Legal entities

| Entity | Country | Functional currency |
|---|---|---|
| Marrenby Construction UK Ltd | United Kingdom | GBP |
| Marrenby Infrastructure Europe GmbH | Germany | EUR |
| Marrenby Projects Middle East LLC | United Arab Emirates | AED |

Implement entity-specific records and group reporting.

Do not add different currencies together without conversion and consolidation rules.

## 3.3 Currencies

Support:

- GBP.
- EUR.
- USD.
- AED.

Include historical rates, transaction rates and month-end closing rates.

Clearly distinguish synthetic demonstration rates from live market information.

## 3.4 Departments

Create at least 15 departments:

1. Finance.
2. Financial Control.
3. Accounts Payable.
4. Accounts Receivable.
5. Treasury.
6. Procurement.
7. Commercial.
8. Project Management.
9. Engineering.
10. Operations.
11. Human Resources.
12. Legal.
13. Information Technology.
14. Health and Safety.
15. Executive Management.

Each department must have appropriate cost centres and reporting relationships.

## 3.5 Projects

Create 12 realistic construction projects.

| Project | Location | Project type | Currency |
|---|---|---|---|
| London Commercial Tower | London | Commercial | GBP |
| Thames Infrastructure Upgrade | London | Infrastructure | GBP |
| Birmingham Transport Hub | Birmingham | Infrastructure | GBP |
| Manchester Residential Development | Manchester | Residential | GBP |
| Frankfurt Logistics Centre | Frankfurt | Industrial | EUR |
| Berlin Energy Facility | Berlin | Energy | EUR |
| Munich Rail Expansion | Munich | Infrastructure | EUR |
| Dubai Waterfront Development | Dubai | Commercial | AED |
| Abu Dhabi Airport Extension | Abu Dhabi | Infrastructure | AED |
| Riyadh Industrial Complex | Riyadh | Industrial | USD |
| Rotterdam Port Development | Rotterdam | Infrastructure | EUR |
| Cross-Border Energy Project | International | Energy | Multi-currency |

Projects must contain realistic budgets, contracts, purchase commitments, actual costs, revenue, timelines, milestones and forecasts.

---

# PART 4 — DEMONSTRATION DATA

## 4.1 Required data population

Generate:

| Record | Target |
|---|---:|
| Legal entities | 3 |
| Departments | 15 |
| Employees | 250 |
| Contractors | 120 |
| Suppliers | 180 |
| Customers | 35 |
| Projects | 12 |
| Contracts | 20 |
| Bank accounts | 15 |
| Chart of accounts | 150 |
| Purchase orders | 1,000 |
| Supplier invoices | 2,500 |
| Customer invoices | 800 |
| Journal headers | 4,000 |
| Journal lines | 12,000+ |
| Bank transactions | 5,000 |
| Expense claims | 1,500 |
| Timesheets | 3,000 |
| FX transactions | 1,000 |
| Audit events | 5,000+ |

These are targets, not an excuse to generate meaningless records.

## 4.2 Data-generation requirements

Create a dedicated Python demo-data package.

```text
backend/app/demo_data/
├── seed.py
├── generators.py
├── companies.py
├── people.py
├── projects.py
├── suppliers.py
├── customers.py
├── currencies.py
├── banking.py
├── invoices.py
├── journals.py
├── payroll.py
├── timesheets.py
├── expenses.py
├── scenarios.py
└── validation.py
```

Requirements:

- Deterministic seed.
- Reproducible dataset.
- Configurable demonstration date.
- Clear reset procedure.
- No duplicate seed records.
- Valid foreign keys.
- Coherent transaction references.
- Financially balanced journals.
- Meaningful transaction dates.
- Appropriate company ownership.

## 4.3 Mandatory demonstration scenarios

Implement these scenarios as connected records.

**A. International supplier invoice**

A €125,000 German supplier invoice for materials used on the London Commercial Tower project.

Demonstrate supplier, PO, invoice, currency, approval, project allocation, journal, payment, bank movement, reconciliation and FX.

**B. Contractor dispute**

A contractor submits 160 hours. The project manager approves 140 and disputes 20.

The payable calculation must use the approved amount.

**C. Customer retention**

A £500,000 customer invoice with 5% retention.

Show the amount invoiced, retention, amount due, receipt and subsequent release.

**D. Bank reconciliation exception**

Generate normal transactions, fees, duplicates, unmatched items and incorrect references.

The system must identify the differences.

**E. FX revaluation**

Revalue foreign currency monetary balances at month end and generate a traceable proposed journal.

**F. Project overrun**

A £10m project with actual and committed expenditure exceeding the original forecast.

Calculate the revised expected cost and project margin.

**G. Payroll adjustment**

Demonstrate salary, overtime, allowances, deductions, employer costs and the resulting accounting journal.

Label statutory payroll as outside the validated scope of the demonstration.

**H. Month-end close**

Include reconciliations, journals, accruals, prepayments, FX, payroll, WIP, financial statements, controls and period closure.

## 4.4 Data-quality reporting

After every seed operation, generate a report confirming:

- Entity relationships.
- Missing references.
- Invalid currencies.
- Journal balancing.
- Transaction ownership.
- Project allocation integrity.
- Payment allocation.
- Bank transaction integrity.
- Financial period consistency.
- Scenario completeness.

---

# PART 5 — DATABASE ARCHITECTURE

## 5.1 Required database deliverables

Create:

- Complete relational schema.
- Column-level data dictionary.
- Entity relationship diagram.
- SQLAlchemy models.
- Alembic migrations.
- Foreign keys.
- Unique constraints.
- Check constraints.
- Appropriate indexes.
- Seed-data dependency sequence.
- Database validation scripts.
- Backup and restore process.

A table inventory alone is insufficient.

Every implemented table must have properly defined fields, types and relationships.

## 5.2 Database domains

### Company and organisation

`companies`, `subsidiaries`, `departments`, `cost_centres`, `users`, `roles`, `permissions`, `user_roles`, `role_permissions`, `financial_periods`, `currencies`, `exchange_rates`, `system_settings`.

### People and relationships

`employees`, `contractors`, `contractor_assignments`, `suppliers`, `customers`, `supplier_contacts`, `customer_contacts`, `employment_contracts`, `contractor_contracts`, `employee_changes`.

### Projects and contracts

`projects`, `project_phases`, `contracts`, `contract_milestones`, `project_budgets`, `project_budget_lines`, `project_costs`, `project_revenue`, `project_variations`, `project_commitments`, `project_retention`, `work_in_progress`, `project_forecasts`, `project_cost_allocations`.

### General ledger

`chart_of_accounts`, `account_categories`, `journal_headers`, `journal_lines`, `ledger_entries`, `account_balances`, `opening_balances`, `journal_approvals`, `journal_reversals`, `accruals`, `prepayments`, `fixed_assets`, `depreciation_runs`.

### AP and procurement

`purchase_orders`, `purchase_order_lines`, `supplier_invoices`, `supplier_invoice_lines`, `supplier_credit_notes`, `payment_batches`, `payment_batch_lines`, `supplier_payments`, `requisitions`, `requisition_lines`, `purchase_approvals`.

### AR

`customer_invoices`, `customer_invoice_lines`, `customer_credit_notes`, `customer_receipts`, `receipt_allocations`, `customer_statements`, `debtor_ageing`.

### Banking and reconciliation

`bank_accounts`, `bank_statements`, `bank_transactions`, `reconciliation_sessions`, `reconciliation_matches`, `reconciliation_exceptions`, `reconciliation_rules`, `suspense_items`, `balance_sheet_reconciliations`.

### FX and treasury

`fx_transactions`, `fx_positions`, `fx_revaluations`, `fx_revaluation_lines`, `fx_realised_gains_losses`, `fx_scenarios`, `currency_exposures`, `treasury_accounts`, `treasury_movements`, `liquidity_forecasts`, `intercompany_transactions`.

### Payroll and expenses

`payroll_runs`, `payroll_employees`, `payroll_components`, `payroll_deductions`, `payroll_journals`, `expense_reports`, `expense_lines`, `expense_approvals`, `timesheets`, `timesheet_approvals`.

### Reporting and FP&A

`budgets`, `budget_lines`, `forecast_versions`, `forecast_lines`, `forecast_assumptions`, `management_accounts`, `report_definitions`, `report_runs`, `financial_kpis`, `reporting_snapshots`.

### Audit and compliance

`audit_logs`, `audit_evidence`, `document_register`, `approval_matrix`, `approval_requests`, `control_register`, `control_tests`, `control_evidence`, `control_signoffs`, `period_close_tasks`, `period_close_signoffs`, `compliance_calendar`, `audit_findings`, `audit_actions`.

### Infrastructure

`schema_migrations`, `import_jobs`, `import_errors`, `export_jobs`, `notifications`, `attachments`, `integration_configs`, `integration_jobs`, `application_events`, `backup_history`.

Implement these domains progressively rather than creating a large number of unused empty tables.

## 5.3 Financial integrity

- Use Decimal for financial calculations.
- Use appropriate integer minor-unit storage for posted amounts.
- Define currency precision.
- Store transaction and functional currency amounts.
- Store exchange-rate information.
- Use atomic journal posting.
- Enforce debit and credit balance.
- Preserve source transaction references.
- Use reversals rather than silent changes.
- Protect closed financial periods.
- Maintain audit history.

---

# PART 6 — FINANCIAL ENGINES

Build independent, UI-agnostic Python engines.

## Accounting

`create_journal()`, `validate_journal()`, `approve_journal()`, `post_journal()`, `reverse_journal()`, `generate_trial_balance()`.

## Accounts payable

`validate_supplier_invoice()`, `check_duplicate_invoice()`, `match_purchase_order()`, `calculate_invoice_balance()`, `prepare_payment_batch()`, `allocate_supplier_payment()`.

## Accounts receivable

`validate_customer_invoice()`, `allocate_receipt()`, `calculate_debtor_ageing()`, `calculate_outstanding_balance()`, `generate_customer_statement()`.

## Banking

`import_bank_statement()`, `match_transactions()`, `identify_breaks()`, `identify_duplicates()`, `create_manual_match()`, `close_reconciliation()`.

## FX and treasury

`convert_currency()`, `calculate_realised_fx()`, `calculate_unrealised_fx()`, `calculate_fx_position()`, `prepare_fx_revaluation()`, `forecast_liquidity()`.

## Project finance

`calculate_project_budget()`, `calculate_project_actuals()`, `calculate_project_commitments()`, `calculate_cost_to_complete()`, `calculate_project_margin()`, `calculate_variation_impact()`, `calculate_retention()`.

## Payroll

`calculate_gross_pay()`, `calculate_overtime()`, `calculate_deductions()`, `calculate_employer_costs()`, `prepare_payroll_journal()`.

## Reporting

`generate_profit_and_loss()`, `generate_balance_sheet()`, `generate_cash_flow()`, `generate_project_profitability()`, `generate_budget_variance()`.

## Audit

`record_audit_event()`, `evaluate_control_status()`, `validate_approval()`, `evaluate_period_close()`.

Every engine must have documented inputs, outputs, financial assumptions, validation rules and tests.

---

# PART 7 — APPLICATION AND DESIGN STANDARD

## 7.1 Mandatory application building standard

The attached document:

**Application Building Standard — Anti-AI-Slop Principles, UI/UX Rules and Quality Requirements**

is incorporated into this project as a mandatory standard.

It applies to every stage, every screen, every component and every user journey.

It is not optional design guidance.

It is an acceptance requirement.

The coding agent must follow all 26 sections of the attached standard, including:

1. Role and objective.
2. Establishing product context.
3. Practical decision order.
4. Product-specific anti-AI-slop principles.
5. Coherent visual direction.
6. Purposeful visual effects.
7. Task-based information architecture.
8. Space, hierarchy and density.
9. Typography.
10. Predictable controls.
11. Complete interaction states.
12. Purposeful motion.
13. Scrolling and navigation.
14. Forms and recovery.
15. Tables, lists, search and filters.
16. Truthful data and operations.
17. Platform and input methods.
18. Accessibility.
19. Product copy.
20. Proportionate implementation.
21. Careful improvement of existing applications.
22. Build and review loop.
23. Real user journey verification.
24. Anti-slop review.
25. Definition of done.
26. Delivery summary.

The detailed requirements of the supplied standard must be retained and applied, not replaced with a shorter interpretation.

## 7.2 Establish the product context before designing

The primary users include:

- Finance Director.
- Financial Controller.
- Finance Manager.
- Accounts Payable Officer.
- Accounts Receivable Officer.
- Treasury Analyst.
- Project Accountant.
- Project Manager.
- HR and Payroll Officer.
- Auditor.
- Employee.

The three most important product tasks are:

1. Processing and controlling financial transactions.
2. Understanding financial performance and cash positions.
3. Reviewing, approving and reconciling financial activity.

The interface must support both frequent specialist use and occasional management use.

## 7.3 Visual direction

Create a deliberate visual identity for Nsimbe One.

Before building all screens, define:

- Colour system.
- Typography.
- Spacing.
- Information density.
- Table design.
- Buttons.
- Forms.
- Icons.
- Status indicators.
- Dialogs.
- Navigation.
- Motion.
- Responsive behaviour.

The application should feel like a professional financial operations platform.

Do not copy a generic SaaS dashboard.

Do not make every section a card.

Do not use decorative charts without a business purpose.

Use tables for comparing financial records.

Use charts where they communicate trends, distributions or performance more effectively.

## 7.4 Task-based navigation

The application must be organised around real finance activities.

Main destinations:

1. Finance Home.
2. General Ledger.
3. Accounts Payable.
4. Accounts Receivable.
5. Banking and Reconciliation.
6. FX and Treasury.
7. Project Finance.
8. Payroll.
9. Expenses.
10. Procurement.
11. Reporting.
12. FP&A.
13. Audit and Controls.
14. Administration.

Make frequent tasks easy to access.

Keep relevant information and actions close together.

Preserve filters, selected records and working context when navigating.

## 7.5 Interaction requirements

Every visible control must work or clearly communicate why it is unavailable.

Implement appropriate states:

- Default.
- Hover.
- Focus.
- Selected.
- Expanded.
- Disabled.
- Loading.
- Empty.
- Success.
- Failed.
- Offline.
- Permission restricted.

For asynchronous actions, communicate when work starts, when it completes and when it fails.

Do not display success until the operation has actually succeeded.

## 7.6 Forms

Forms must have:

- Persistent labels.
- Required and optional field distinction.
- Useful validation.
- Clear error messages.
- Preserved input after failure.
- Appropriate input types.
- Logical grouping.
- Recovery from interrupted work.
- Confirmation for consequential actions.

Do not ask users to enter information already available to the system.

## 7.7 Tables and financial lists

Financial tables must support:

- Search.
- Filtering.
- Sorting.
- Pagination.
- Row actions.
- Meaningful totals.
- Status.
- Currency and units.
- Appropriate decimal precision.
- Drill-down.
- Export where relevant.

Show clearly whether actions affect selected rows, visible rows or all matching records.

## 7.8 Responsive design

Test:

- 1920 × 1080.
- 1440 × 900.
- 768 × 1024.
- 390 × 844.

Desktop should support complex financial processing.

Mobile should support approvals, expenses, timesheets, notifications, invoice reviews and management visibility.

Do not simply shrink desktop screens.

## 7.9 Accessibility

Implement:

- Semantic HTML.
- Keyboard navigation.
- Visible focus.
- Accessible names.
- Logical focus order.
- Appropriate contrast.
- Status communication beyond colour.
- Reduced-motion support.
- Accessible dialogs.
- Touch alternatives.
- Text enlargement.
- Appropriate target sizes.

Use automated accessibility checks and actual keyboard testing.

Do not claim accessibility conformance without evidence.

---

# PART 8 — ANTI-AI-SLOP ENGINEERING PROTOCOL

## 8.1 Core principle

The application must be specific, functional, coherent and honest.

The following are unacceptable:

- Fake buttons.
- Fake dashboards.
- Fake statistics.
- Fake transaction records.
- Fake API integrations.
- Fake approvals.
- Fake reconciliation results.
- Fake test output.
- Placeholder screens presented as completed features.
- Unnecessary components.
- Unused code.
- Bloated dependencies.
- Repeated generic UI patterns.
- Decorative elements that obstruct actual work.

## 8.2 Specificity

Every screen must have a purpose.

Every section must support a user task.

Use real financial terminology.

Use realistic transaction lengths and data.

Make different finance modules meaningfully different.

Do not use the same generic template for AP, reconciliation, FX and project finance.

## 8.3 Truthfulness

Clearly identify:

- Synthetic data.
- Simulated operations.
- Imported data.
- Live connected data.
- Incomplete features.
- Future capabilities.

Never describe a simulated NetSuite connector as a live NetSuite connection.

Never claim a test passed unless it was executed.

Never claim a backup is recoverable until it has been restored successfully.

## 8.4 Code quality

Before introducing a dependency, justify it.

Before introducing an abstraction, explain its purpose.

Before rewriting working functionality, inspect its dependencies.

Avoid:

- Duplicate business logic.
- Unnecessary wrapper functions.
- Empty modules.
- Excessive inheritance.
- Premature microservices.
- Multiple competing sources of truth.
- Unnecessary state management.
- Repeated API calls.
- Uncontrolled code generation.

## 8.5 Financial assumptions

Document simplified calculations.

Do not present a demonstration payroll engine as statutory payroll.

Do not present illustrative revenue recognition as a complete accounting-standard implementation.

Do not hide FX rate assumptions.

Do not mix actual and committed project expenditure.

Do not make a financial statement appear correct by hardcoding its totals.

## 8.6 Anti-slop review before delivery

Ask:

- Does the application reflect the construction finance domain?
- Does each screen have a useful purpose?
- Are the controls operational?
- Is the interface appropriate for the task?
- Is the information density correct?
- Are the financial values genuine calculations?
- Are data relationships coherent?
- Are empty, error and loading states complete?
- Can the user recover from mistakes?
- Is mobile deliberately designed?
- Have the important user journeys been tested?
- Does the implementation remain understandable and maintainable?

Fix substantive problems before adding decoration.

---

# PART 9 — THE TEN DEVELOPMENT STAGES

## DAY 1 — FOUNDATION AND COMPANY INFRASTRUCTURE

Build:

- Repository.
- Python environment.
- Node.js environment.
- npm dependencies.
- FastAPI foundation.
- React application.
- TypeScript configuration.
- Vite.
- SQLite.
- SQLAlchemy.
- Alembic.
- Company records.
- Legal entities.
- Departments.
- Cost centres.
- Users.
- Roles.
- Currencies.
- Financial periods.
- Initial navigation.
- Finance Home.

Demonstrate:

- Environment starting.
- Node.js and Python versions.
- Database creation.
- Initial migrations.
- Three companies.
- Company selector.
- User and department records.
- Desktop and mobile views.

Explain the technology decisions.

Enterprise comparison: cloud infrastructure, managed databases, enterprise identity and governance.

Acceptance: the application runs and displays genuine persisted company data.

## DAY 2 — GENERAL LEDGER AND ACCOUNTING

Build:

- Chart of accounts.
- Journals.
- Journal lines.
- Debit and credit validation.
- Approvals.
- Posting.
- Ledger.
- Trial balance.
- Reversals.
- Period validation.

Demonstrate a £100,000 materials journal and an unbalanced journal rejection.

Enterprise comparison: SAP S/4HANA and Oracle Fusion Cloud ERP.

Acceptance: financial posting and trial balance work correctly.

## DAY 3 — AP, AR AND CONTRACTORS

Build:

- Suppliers.
- Customers.
- Purchase orders.
- Supplier invoices.
- Credit notes.
- Approvals.
- Payment batches.
- Customer invoices.
- Receipts.
- Debtor ageing.
- Contractors.
- Assignments.
- Timesheets.

Demonstrate the €125,000 supplier invoice and the contractor dispute.

Enterprise comparison: Coupa, Tipalti and Basware.

Acceptance: invoices and payments flow into accounting.

## DAY 4 — BANKING AND RECONCILIATION

Build:

- Bank accounts.
- Statement import.
- CSV mapping.
- Matching.
- Manual matching.
- Exceptions.
- Duplicates.
- Suspense.
- Sign-off.
- Balance sheet reconciliation.

Demonstrate a complete bank reconciliation.

Enterprise comparison: BlackLine and specialist treasury and banking platforms.

Acceptance: matching and exceptions are genuine and traceable.

## DAY 5 — FX AND TREASURY

Build:

- Currencies.
- Exchange rates.
- FX transactions.
- Realised gains and losses.
- Unrealised gains and losses.
- Revaluation.
- Treasury.
- Currency exposure.
- Liquidity forecasting.
- Intercompany records.

Demonstrate the €2m construction contract and month-end FX movement.

Enterprise comparison: Kyriba and FIS Quantum.

Acceptance: FX calculations are reproducible and linked to the ledger.

## DAY 6 — CONSTRUCTION PROJECT FINANCE

Build:

- Project records.
- Contracts.
- Milestones.
- Budgets.
- Actual costs.
- Commitments.
- Variations.
- Retentions.
- WIP.
- Cost to complete.
- Project margin.
- Forecasts.

Demonstrate the £10m project budget overrun.

Enterprise comparison: Procore, Viewpoint Vista and Sage 300 Construction and Real Estate.

Acceptance: project costs and revenue are traceable.

## DAY 7 — WORKFORCE FINANCE

Build:

- Employees.
- Contractors.
- Payroll.
- Payroll journals.
- Timesheets.
- Expenses.
- Approvals.
- Procurement.
- Cost allocation.

Demonstrate payroll, timesheet and expense workflows.

Enterprise comparison: Workday and SAP SuccessFactors.

Acceptance: workforce activity flows into financial records.

## DAY 8 — REPORTING AND FP&A

Build:

- Profit and loss.
- Balance sheet.
- Cash flow.
- Trial balance.
- Project profitability.
- Budget versus actual.
- Forecast versions.
- Scenario modelling.
- Management accounts.
- Export.

Demonstrate a monthly management reporting pack and drill-down.

Enterprise comparison: Anaplan, OneStream and Power BI.

Acceptance: reporting agrees to the underlying ledger.

## DAY 9 — AUDIT, CONTROLS AND PERIOD CLOSE

Build:

- Roles.
- Permissions.
- Approval matrix.
- Segregation of duties.
- Audit logs.
- Evidence.
- Control tests.
- Sign-offs.
- Period close.
- Compliance calendar.
- Audit findings.
- Backup and restore.

Demonstrate a blocked close and successful closure after outstanding controls are resolved.

Enterprise comparison: ServiceNow GRC and Diligent.

Acceptance: period closure and permissions work correctly.

## DAY 10 — COMMAND CENTRE AND APPLICATION LAUNCH

Build:

- Complete navigation.
- Finance Home.
- Desktop packaging.
- Mobile PWA.
- Notifications.
- Approval queue.
- Backup.
- Recovery.
- Final tests.
- Documentation.
- Demonstration environment.

Demonstrate a complete end-to-end financial transaction.

Acceptance: all major modules work together across the desktop and mobile experiences.

---

# PART 10 — THE TEN LINKEDIN VIDEOS

## 10.1 Series title

**BUILDING A FINANCE DEPARTMENT IN 10 DAYS**

Subtitle:

*From database architecture to a complete international construction finance operating system.*

The videos must show the actual engineering work.

They must not become generic promotional videos.

## 10.2 Video format

Target 90–150 seconds.

| Section | Duration |
|---|---:|
| Opening hook | 0–10 seconds |
| Business context | 10–25 seconds |
| Engineering explanation | 25–60 seconds |
| Working application | 60–95 seconds |
| Unlimited-budget alternative | 95–120 seconds |
| Conclusion | 120–150 seconds |

## 10.3 Mandatory video evidence

Every video should show, where relevant:

- Actual application.
- Actual code.
- Database schema or records.
- Architecture.
- Working user journey.
- Test output.
- A clear engineering decision.

Never show fake terminal output or unimplemented features.

## 10.4 Video 1 — Foundation

Show:

- Node.js and Python environments.
- Project structure.
- SQLite.
- Migrations.
- Three entities.
- Company selector.
- Finance Home.
- Mobile view.

Explain why the architecture uses Node.js for the frontend toolchain and Python for financial processing.

## 10.5 Video 2 — Accounting

Show:

- Chart of accounts.
- Journal.
- Validation.
- Posting.
- Ledger.
- Trial balance.
- Invalid journal rejection.

Explain double-entry accounting.

## 10.6 Video 3 — AP, AR and contractors

Show:

- Supplier.
- Purchase order.
- Invoice.
- Approval.
- Payment batch.
- Customer receipt.
- Contractor timesheet.

Explain the connected transaction lifecycle.

## 10.7 Video 4 — Reconciliation

Show:

- Bank statement import.
- Matching.
- Unmatched records.
- Exceptions.
- Manual matching.
- Completion.

Explain how financial control is maintained.

## 10.8 Video 5 — FX and treasury

Show:

- GBP, EUR, USD and AED.
- Exchange rates.
- Foreign currency transaction.
- Revaluation.
- FX journal.
- Exposure.

Explain realised and unrealised FX.

## 10.9 Video 6 — Construction project finance

Show:

- Budget.
- Purchase commitments.
- Labour.
- Materials.
- Variations.
- Actual costs.
- Cost to complete.
- Project margin.

Explain construction project profitability.

## 10.10 Video 7 — Workforce finance

Show:

- Employees.
- Contractors.
- Payroll.
- Timesheets.
- Expenses.
- Project allocation.

Explain how workforce operations feed finance.

## 10.11 Video 8 — Reporting

Show:

- P&L.
- Balance sheet.
- Cash flow.
- Project margin.
- Budget variance.
- Forecast.
- Drill-down.

Explain how reporting derives from the ledger.

## 10.12 Video 9 — Controls

Show:

- Permissions.
- Approval.
- Audit logs.
- Control tests.
- Reconciliations.
- Period close.

Explain why a finance system must demonstrate what happened and who approved it.

## 10.13 Video 10 — Launch

Show:

- All modules.
- Desktop.
- Mobile.
- Connected transaction journey.
- Test results.
- Architecture.

Explain what works, what is simulated and what an enterprise extension would require.

## 10.14 Video production files

Create:

```text
docs/video-series/
├── video-01-foundation.md
├── video-02-accounting.md
├── video-03-ap-ar-contractors.md
├── video-04-reconciliation.md
├── video-05-fx-treasury.md
├── video-06-project-finance.md
├── video-07-workforce-finance.md
├── video-08-reporting-fpa.md
├── video-09-audit-controls.md
├── video-10-platform-launch.md
├── production-checklist.md
└── video-evidence-register.md
```

Each video file must contain:

- Title.
- Opening hook.
- Full narration.
- Shot list.
- Screen recording instructions.
- Code footage.
- Database footage.
- Working demonstration.
- Technical explanation.
- Enterprise alternative.
- Closing.
- Required completed features.
- Evidence checklist.

---

# PART 11 — INTEGRATIONS

## 11.1 Initial scope

No live external integrations are required in the initial ten-day build.

Implement:

- CSV import.
- Spreadsheet import.
- CSV export.
- Simulated connectors.
- Integration configuration.
- Import logs.
- Import error handling.
- Mapping definitions.

## 11.2 Future targets

Design the connector boundary for:

- NetSuite.
- QuickBooks.
- Xero.
- Banking systems.

Suggested structure:

```text
connectors/
├── base.py
├── netsuite.py
├── quickbooks.py
├── xero.py
├── bank_statement.py
├── csv_import.py
└── spreadsheet_import.py
```

Clearly distinguish a connector interface from an actual working integration.

Do not fabricate successful synchronisations.

---

# PART 12 — SECURITY AND ACCESS CONTROL

Implement:

- Authentication.
- Password hashing where applicable.
- Role-based access.
- Server-side authorisation.
- Company data isolation.
- Session handling.
- Input validation.
- Safe file handling.
- Parameterised database access.
- Audit logging.
- No hardcoded secrets.

Roles:

- Group Finance Director.
- Finance Director.
- Financial Controller.
- Finance Manager.
- AP Officer.
- AR Officer.
- Treasury Analyst.
- Project Accountant.
- HR/Payroll Officer.
- Auditor.
- Project Manager.
- Employee.

Implement appropriate segregation of duties.

A user must not automatically be able to create, approve and release the same payment.

---

# PART 13 — API CONTRACTS

Use documented REST endpoints.

```text
/api/v1/companies
/api/v1/users
/api/v1/departments
/api/v1/financial-periods

/api/v1/accounts
/api/v1/journals
/api/v1/ledger
/api/v1/trial-balance

/api/v1/suppliers
/api/v1/supplier-invoices
/api/v1/purchase-orders
/api/v1/payment-batches

/api/v1/customers
/api/v1/customer-invoices
/api/v1/customer-receipts

/api/v1/bank-accounts
/api/v1/bank-statements
/api/v1/reconciliations

/api/v1/currencies
/api/v1/exchange-rates
/api/v1/fx-transactions
/api/v1/fx-revaluations

/api/v1/projects
/api/v1/project-budgets
/api/v1/project-costs
/api/v1/project-forecasts

/api/v1/employees
/api/v1/contractors
/api/v1/payroll
/api/v1/timesheets
/api/v1/expenses

/api/v1/reports
/api/v1/budgets
/api/v1/forecasts

/api/v1/audit
/api/v1/controls
/api/v1/period-close

/api/v1/imports
/api/v1/exports
/api/v1/integrations
/api/v1/health
```

Document:

- Method.
- Purpose.
- Request schema.
- Response schema.
- Validation.
- Permissions.
- Error handling.
- Database effects.
- Audit effects.

Do not expose database models directly as public API contracts.

---

# PART 14 — TESTING AND ACCEPTANCE

## 14.1 Testing layers

Use:

- Pytest for Python.
- Vitest for React and TypeScript.
- Playwright for browser journeys.
- Database validation tests.
- API integration tests.
- Financial calculation tests.
- Permission tests.
- Responsive UI tests.
- Accessibility checks.

## 14.2 Mandatory end-to-end journeys

### International invoice

EUR invoice → PO → project → approval → journal → payment → bank transaction → reconciliation → FX.

### Contractor payment

Contractor → assignment → timesheet → approval → payable → payment → ledger.

### FX close

Foreign balances → closing rate → revaluation → journal → approval → posting.

### Project profitability

Budget → commitments → actuals → revenue → variations → forecast margin.

### Month-end close

AP → AR → bank → journals → FX → reconciliations → controls → statements → period close.

## 14.3 Stage gates

| Stage | Acceptance |
|---|---|
| 1 | Application, environment, entities and data work |
| 2 | Accounting and trial balance work |
| 3 | AP, AR and contractor workflows work |
| 4 | Reconciliation works |
| 5 | FX works |
| 6 | Project finance works |
| 7 | Workforce finance works |
| 8 | Reporting agrees to ledger |
| 9 | Audit and period close work |
| 10 | Desktop, mobile and end-to-end work |

Only actual executed tests may be marked as passing.

A stage passes its gate only when every piece has either stopped under rule 2 of the gauntlet limits (0A.4), or stopped under rule 4 and the product owner has ruled on the escalation. From Day 2 onward, a finance stage also needs every bar item listed for it in 0A.3 to match exactly.

---

# PART 15 — REPOSITORY STRUCTURE

```text
nsimbe-one/
│
├── README.md
├── MASTER_BUILD_PROMPT.md
├── PROJECT_STATUS.md
├── ARCHITECTURE.md
├── DATABASE_DESIGN.md
├── FINANCIAL_RULES.md
├── API_SPECIFICATION.md
├── TEST_STRATEGY.md
├── DEMO_DATA_SPECIFICATION.md
├── APPLICATION_BUILDING_STANDARD.md
├── KNOWN_LIMITATIONS.md
├── CHANGELOG.md
│
├── backend/
│   ├── app/
│   │   ├── core/
│   │   ├── database/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── api/
│   │   ├── services/
│   │   ├── engines/
│   │   ├── repositories/
│   │   ├── workflows/
│   │   ├── permissions/
│   │   ├── audit/
│   │   ├── reporting/
│   │   ├── connectors/
│   │   └── demo_data/
│   ├── migrations/
│   └── tests/
│
├── frontend/
│   ├── package.json
│   ├── package-lock.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── src/
│   │   ├── app/
│   │   ├── components/
│   │   ├── layouts/
│   │   ├── features/
│   │   ├── services/
│   │   ├── hooks/
│   │   ├── types/
│   │   └── styles/
│   └── tests/
│
├── desktop/
│   └── src-tauri/
│
├── mobile/
│
├── docs/
│   ├── architecture/
│   ├── database/
│   ├── api/
│   ├── financial-rules/
│   │   └── bar/              (Stage 0, frozen; see 0A.3)
│   ├── stage-reports/        (day-NN.md gate reports, day-NN-rounds.md logs)
│   ├── test-evidence/
│   ├── video-series/
│   └── application-standard/
│
├── scripts/
│
└── data/
    ├── demo/
    ├── imports/
    └── exports/
```

Adjust the structure when justified, but retain clear separation of responsibilities.

---

# PART 16 — PROJECT DOCUMENTATION AND CONTINUITY

Maintain:

## PROJECT_STATUS.md

Include:

- Current day.
- Completed days.
- Current implementation.
- Incomplete work.
- Defects.
- Failed tests.
- Database version.
- Seed version.
- Architectural decisions.
- Bar version and freeze status (0A.3).
- Gauntlet summary per stage: pieces, rounds used, stop reason.
- Open escalations.
- Next actions.

## KNOWN_LIMITATIONS.md

Include:

- Simulated features.
- Incomplete features.
- Unverified behaviour.
- External integration limitations.
- Payroll limitations.
- Security limitations.
- Deployment limitations.

## APPLICATION_BUILDING_STANDARD.md

Store the complete supplied Application Building Standard.

Do not reduce it to a short summary.

Use it as the mandatory reference during implementation and reviews.

## VIDEO_EVIDENCE_REGISTER.md

Record the actual application features, tests, database records and code that can be demonstrated for each video.

---

# PART 17 — FINAL ACCEPTANCE

The completed application must have:

- Functional backend.
- Functional React frontend.
- Node.js development environment.
- SQLite database.
- Migrations.
- Deterministic demo data.
- Financial engines.
- API documentation.
- Desktop application.
- Mobile PWA.
- Tests.
- Backup and restore.
- Ten video scripts.
- The frozen Stage 0 bar, with every finance figure matching it.
- Ten stage reports.
- Technical documentation.

The final report must classify each feature as:

1. Fully implemented and tested.
2. Implemented but not fully tested.
3. Partially implemented.
4. Simulated.
5. Designed for future implementation.
6. Not implemented.

Never exaggerate the result.

Do not claim enterprise production readiness without appropriate evidence.

---

# PART 18 — FIRST EXECUTION INSTRUCTION

This part is for the Day 1 stage session. The launching session follows 0A.1 instead and runs none of these steps itself.

You are now authorised to start.

Do not respond with another generic plan.

Do not simply repeat this specification.

Inspect the actual working environment.

### First, verify the development tools

Check:

- Python version.
- Node.js version.
- npm version.
- Git.
- SQLite availability.
- Existing repository.
- Existing files.
- Existing dependencies.

Report any missing tools.

Do not overwrite existing useful work.

### Second, establish the project

Create:

- Repository structure.
- Python environment.
- Node.js configuration.
- npm package configuration.
- FastAPI foundation.
- React and TypeScript foundation.
- Vite.
- SQLite.
- SQLAlchemy.
- Alembic.
- Documentation.

### Third, implement Day 1

Build:

- Three legal entities.
- Departments.
- Cost centres.
- Users.
- Roles.
- Currencies.
- Financial periods.
- Company selector.
- Initial Finance Home.
- Initial demo data.

Run each Day 1 piece as a gauntlet under the limits in 0A.4. Do not touch `docs/financial-rules/bar/`: Stage 0 owns it.

### Fourth, verify the application

Run:

- Backend tests.
- Frontend tests.
- Database validation.
- Application startup.
- Browser checks.
- Responsive checks.
- Anti-slop review.

Inspect the actual interface.

### Fifth, report Day 1

Provide:

- What was built.
- Files created.
- Database tables.
- Migrations.
- API endpoints.
- Node.js configuration.
- Python configuration.
- Demo data.
- Tests executed.
- Actual test results.
- Known defects.
- Known limitations.
- Video readiness.
- Next stage dependencies.

Do not proceed to Day 2 until Day 1 has passed its acceptance gate or outstanding issues have been explicitly documented.

---

# FINAL DIRECTIVE

Build a genuine finance operating system.

The project must combine:

- Financial accuracy.
- Strong software architecture.
- Python financial processing.
- Node.js and TypeScript frontend engineering.
- Relational database design.
- Realistic business data.
- Functional user workflows.
- Deliberate UI/UX.
- Accessibility.
- Responsive desktop and mobile experiences.
- Meaningful testing.
- Honest documentation.
- Verifiable video demonstrations.

The supplied Application Building Standard is mandatory throughout.

The ten-day programme is the development and demonstration structure.

The quality of the finished application is the objective.

**Launching session: start Stage 0 and Day 1 as Opus 5.5 sessions (0A.1).**

**Day 1 session: inspect the environment, establish the project, begin Day 1.**