# Entity relationship diagram (Day 1, Day 2, Day 3, Day 4, Day 5, Day 6, Day 7, Day 8 and Day 9)

Source: migrations `0001_day1_foundation`, `0002_day2_general_ledger`, `0003_day3_ap_ar_contractors`, `0004_day4_banking_reconciliation`, `0005_day5_fx_treasury`, `0006_day6_project_finance`, `0007_day7_workforce_finance` and `0008_day8_reporting_fpa`. The first diagram is the Day 1 and Day 2 schema, unchanged in its foreign keys by revision 0003 (which rebuilds `journal_headers`, `journal_lines` and `ledger_entries` with the same columns and FKs, plus `journal_headers.source_reference` and new CHECKs); the Day 3 entities follow in three diagrams and the Day 4 banking entities in two more. Revision 0004 changes no foreign key of the ledger tables: it rebuilds `journal_headers` (new `source` values and one partial unique index) and adds the plain column `bank_ref` to `journal_lines` and `ledger_entries`. Revision 0005 (Day 5) adds six FX and treasury tables in three more diagrams and three foreign keys to tables of earlier days (`exchange_rates.created_by_user_id`, `payment_batches.bank_account_id`, `customer_receipts.bank_account_id`); it rebuilds `journal_headers` with new `source` values and no new FK. Only PK and FK columns are shown. See `data-dictionary.md` for every column. Revision 0008 (Day 8) adds 12 reporting and FP&A tables in three more diagrams (15 to 17); it changes no existing table and adds no foreign key to a ledger table.

Cardinality reads from the parent: `||` means exactly one, `|o` means zero or one, `o{` means zero or many. A NOT NULL FK gives `||--o{`. A nullable FK gives `|o--o{`.

```mermaid
erDiagram
    currencies {
        CHAR code PK
    }
    system_settings {
        VARCHAR key PK
    }
    companies {
        INTEGER id PK
        CHAR functional_currency_code FK
    }
    departments {
        INTEGER id PK
        INTEGER parent_department_id FK
    }
    users {
        INTEGER id PK
        INTEGER home_company_id FK
        INTEGER department_id FK
    }
    cost_centres {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER department_id FK
        INTEGER owner_user_id FK
    }
    roles {
        INTEGER id PK
    }
    permissions {
        INTEGER id PK
    }
    role_permissions {
        INTEGER role_id PK,FK
        INTEGER permission_id PK,FK
    }
    user_roles {
        INTEGER id PK
        INTEGER user_id FK
        INTEGER role_id FK
        INTEGER company_id FK
    }
    financial_periods {
        INTEGER id PK
        INTEGER company_id FK
    }
    user_sessions {
        INTEGER id PK
        INTEGER user_id FK
    }
    audit_logs {
        INTEGER id PK
        INTEGER actor_user_id FK
        INTEGER company_id FK
    }
    projects {
        INTEGER id PK
        INTEGER company_id FK
        CHAR currency_code FK
    }
    chart_of_accounts {
        INTEGER id PK
    }
    journal_sequences {
        INTEGER company_id PK,FK
        VARCHAR series PK
        INTEGER year PK
        INTEGER month PK
    }
    journal_headers {
        INTEGER id PK
        INTEGER company_id FK
        CHAR currency_code FK
        INTEGER period_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER posted_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER reverses_journal_id FK
    }
    journal_lines {
        INTEGER id PK
        INTEGER journal_id FK
        INTEGER account_id FK
        CHAR currency_code FK
        INTEGER project_id FK
        INTEGER cost_centre_id FK
    }
    ledger_entries {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER journal_id FK
        INTEGER journal_line_id FK
        INTEGER account_id FK
        INTEGER period_id FK
        CHAR currency_code FK
        CHAR transaction_currency_code FK
        INTEGER project_id FK
        INTEGER cost_centre_id FK
    }

    currencies ||--o{ companies : "functional_currency_code (NOT NULL)"
    companies ||--o{ users : "home_company_id (NOT NULL)"
    departments ||--o{ users : "department_id (NOT NULL)"
    departments |o--o{ departments : "parent_department_id (self, nullable)"
    companies ||--o{ cost_centres : "company_id (NOT NULL)"
    departments ||--o{ cost_centres : "department_id (NOT NULL)"
    users |o--o{ cost_centres : "owner_user_id (nullable)"
    companies ||--o{ financial_periods : "company_id (NOT NULL)"
    roles ||--o{ role_permissions : "role_id (NOT NULL)"
    permissions ||--o{ role_permissions : "permission_id (NOT NULL)"
    users ||--o{ user_roles : "user_id (NOT NULL)"
    roles ||--o{ user_roles : "role_id (NOT NULL)"
    companies |o--o{ user_roles : "company_id (nullable; NULL = group scope)"
    users ||--o{ user_sessions : "user_id (NOT NULL)"
    users |o--o{ audit_logs : "actor_user_id (nullable)"
    companies |o--o{ audit_logs : "company_id (nullable)"
    companies ||--o{ projects : "company_id (NOT NULL)"
    currencies |o--o{ projects : "currency_code (nullable; NULL = multi-currency)"
    companies ||--o{ journal_sequences : "company_id (NOT NULL, part of PK)"
    companies ||--o{ journal_headers : "company_id (NOT NULL)"
    currencies ||--o{ journal_headers : "currency_code (NOT NULL)"
    financial_periods ||--o{ journal_headers : "period_id (NOT NULL)"
    users ||--o{ journal_headers : "prepared_by_user_id (NOT NULL)"
    users |o--o{ journal_headers : "approved_by_user_id (nullable)"
    users |o--o{ journal_headers : "posted_by_user_id (nullable)"
    users |o--o{ journal_headers : "rejected_by_user_id (nullable)"
    journal_headers |o--o| journal_headers : "reverses_journal_id (self, nullable; at most one live reversal)"
    journal_headers ||--o{ journal_lines : "journal_id (NOT NULL)"
    chart_of_accounts ||--o{ journal_lines : "account_id (NOT NULL)"
    currencies ||--o{ journal_lines : "currency_code (NOT NULL)"
    projects |o--o{ journal_lines : "project_id (nullable)"
    cost_centres |o--o{ journal_lines : "cost_centre_id (nullable)"
    companies ||--o{ ledger_entries : "company_id (NOT NULL)"
    journal_headers ||--o{ ledger_entries : "journal_id (NOT NULL)"
    journal_lines ||--o| ledger_entries : "journal_line_id (NOT NULL, UNIQUE)"
    chart_of_accounts ||--o{ ledger_entries : "account_id (NOT NULL)"
    financial_periods ||--o{ ledger_entries : "period_id (NOT NULL)"
    currencies ||--o{ ledger_entries : "currency_code and transaction_currency_code (NOT NULL)"
    projects |o--o{ ledger_entries : "project_id (nullable)"
    cost_centres |o--o{ ledger_entries : "cost_centre_id (nullable)"
```

Notes on the Day 2 relationships: `currencies` is related to `journal_lines` and `ledger_entries` through two columns on `ledger_entries` (`currency_code`, the functional currency, and `transaction_currency_code`), shown as one line. `journal_headers` points at `users` four times (preparer, approver, poster and rejecter), shown as separate lines. The self-reference `reverses_journal_id` is zero or one live reversal per journal, enforced by the partial unique index `uq_journal_headers_reverses_journal_id_live` (status other than `rejected`), not by the foreign key. The seven immutability triggers are not drawn; see `data-dictionary.md`. Nothing in `ledger_entries` or `journal_lines` stores a balance: balances are computed on request.

`system_settings` has no foreign keys and no relationships in this schema. `alembic_version` is Alembic's own table and is not shown.

## Day 3 entities (revision 0003)

21 new tables, 93 foreign keys (the count is checked against `PRAGMA foreign_key_list` by the script that generated these diagrams). Each diagram draws one domain; tables that belong to another diagram, to Day 1 or Day 2, appear as stubs showing only their primary key. Cardinality notation is as above; `||--o|` marks a nullable foreign key that is also UNIQUE (at most one child per parent).

### Diagram 1: reference, parties, contractors and timesheets

```mermaid
erDiagram
    exchange_rates {
        INTEGER id PK
        CHAR from_currency FK
        CHAR to_currency FK
    }
    suppliers {
        INTEGER id PK
        INTEGER company_id FK
        CHAR currency_code FK
    }
    customers {
        INTEGER id PK
        INTEGER company_id FK
        CHAR currency_code FK
    }
    contractors {
        INTEGER id PK
        INTEGER company_id FK
        CHAR currency_code FK
    }
    contractor_assignments {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER contractor_id FK
        INTEGER project_id FK
        CHAR currency_code FK
        INTEGER approver_user_id FK
    }
    timesheets {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER assignment_id FK
        INTEGER recorded_by_user_id FK
        INTEGER approved_by_user_id FK
    }
    timesheet_lines {
        INTEGER id PK
        INTEGER timesheet_id FK
    }
    companies {
        INTEGER id PK
    }
    currencies {
        CHAR code PK
    }
    projects {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    currencies ||--o{ exchange_rates : "from_currency (NOT NULL)"
    currencies ||--o{ exchange_rates : "to_currency (NOT NULL)"
    companies ||--o{ suppliers : "company_id (NOT NULL)"
    currencies ||--o{ suppliers : "currency_code (NOT NULL)"
    companies ||--o{ customers : "company_id (NOT NULL)"
    currencies ||--o{ customers : "currency_code (NOT NULL)"
    companies ||--o{ contractors : "company_id (NOT NULL)"
    currencies ||--o{ contractors : "currency_code (NOT NULL)"
    companies ||--o{ contractor_assignments : "company_id (NOT NULL)"
    contractors ||--o{ contractor_assignments : "contractor_id (NOT NULL)"
    projects ||--o{ contractor_assignments : "project_id (NOT NULL)"
    currencies ||--o{ contractor_assignments : "currency_code (NOT NULL)"
    users ||--o{ contractor_assignments : "approver_user_id (NOT NULL)"
    companies ||--o{ timesheets : "company_id (NOT NULL)"
    contractor_assignments ||--o{ timesheets : "assignment_id (NOT NULL)"
    users ||--o{ timesheets : "recorded_by_user_id (NOT NULL)"
    users |o--o{ timesheets : "approved_by_user_id (nullable)"
    timesheets ||--o{ timesheet_lines : "timesheet_id (NOT NULL)"
```

Tables drawn only as stubs (PK only) because they belong to another diagram or day: `companies`, `currencies`, `projects`, `users`.

### Diagram 2: procurement and accounts payable

```mermaid
erDiagram
    purchase_orders {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER supplier_id FK
        CHAR currency_code FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
    }
    purchase_order_lines {
        INTEGER id PK
        INTEGER purchase_order_id FK
        INTEGER account_id FK
        INTEGER project_id FK
    }
    goods_receipts {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER purchase_order_id FK
        INTEGER received_by_user_id FK
    }
    goods_receipt_lines {
        INTEGER id PK
        INTEGER goods_receipt_id FK
        INTEGER purchase_order_line_id FK
    }
    supplier_invoices {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER supplier_id FK
        INTEGER contractor_id FK
        CHAR currency_code FK
        INTEGER purchase_order_id FK
        INTEGER timesheet_id FK
        INTEGER possible_duplicate_of_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER journal_id FK
    }
    supplier_invoice_lines {
        INTEGER id PK
        INTEGER supplier_invoice_id FK
        INTEGER account_id FK
        INTEGER project_id FK
        INTEGER purchase_order_line_id FK
    }
    supplier_credit_notes {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER supplier_id FK
        INTEGER contractor_id FK
        INTEGER supplier_invoice_id FK
        CHAR currency_code FK
        INTEGER account_id FK
        INTEGER project_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER journal_id FK
    }
    payment_batches {
        INTEGER id PK
        INTEGER company_id FK
        CHAR currency_code FK
        INTEGER created_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER released_by_user_id FK
        INTEGER rejected_by_user_id FK
    }
    supplier_payments {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER payment_batch_id FK
        INTEGER supplier_id FK
        INTEGER contractor_id FK
        CHAR currency_code FK
        INTEGER journal_id FK
    }
    payment_batch_lines {
        INTEGER id PK
        INTEGER supplier_payment_id FK
        INTEGER supplier_invoice_id FK
        INTEGER supplier_credit_note_id FK
    }
    chart_of_accounts {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    contractors {
        INTEGER id PK
    }
    currencies {
        CHAR code PK
    }
    journal_headers {
        INTEGER id PK
    }
    projects {
        INTEGER id PK
    }
    suppliers {
        INTEGER id PK
    }
    timesheets {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    companies ||--o{ purchase_orders : "company_id (NOT NULL)"
    suppliers ||--o{ purchase_orders : "supplier_id (NOT NULL)"
    currencies ||--o{ purchase_orders : "currency_code (NOT NULL)"
    users ||--o{ purchase_orders : "prepared_by_user_id (NOT NULL)"
    users |o--o{ purchase_orders : "approved_by_user_id (nullable)"
    users |o--o{ purchase_orders : "rejected_by_user_id (nullable)"
    purchase_orders ||--o{ purchase_order_lines : "purchase_order_id (NOT NULL)"
    chart_of_accounts ||--o{ purchase_order_lines : "account_id (NOT NULL)"
    projects |o--o{ purchase_order_lines : "project_id (nullable)"
    companies ||--o{ goods_receipts : "company_id (NOT NULL)"
    purchase_orders ||--o{ goods_receipts : "purchase_order_id (NOT NULL)"
    users ||--o{ goods_receipts : "received_by_user_id (NOT NULL)"
    goods_receipts ||--o{ goods_receipt_lines : "goods_receipt_id (NOT NULL)"
    purchase_order_lines ||--o{ goods_receipt_lines : "purchase_order_line_id (NOT NULL)"
    companies ||--o{ supplier_invoices : "company_id (NOT NULL)"
    suppliers |o--o{ supplier_invoices : "supplier_id (nullable)"
    contractors |o--o{ supplier_invoices : "contractor_id (nullable)"
    currencies ||--o{ supplier_invoices : "currency_code (NOT NULL)"
    purchase_orders |o--o{ supplier_invoices : "purchase_order_id (nullable)"
    timesheets |o--o| supplier_invoices : "timesheet_id (nullable, UNIQUE)"
    supplier_invoices |o--o{ supplier_invoices : "possible_duplicate_of_id (nullable)"
    users ||--o{ supplier_invoices : "prepared_by_user_id (NOT NULL)"
    users |o--o{ supplier_invoices : "approved_by_user_id (nullable)"
    users |o--o{ supplier_invoices : "rejected_by_user_id (nullable)"
    journal_headers |o--o| supplier_invoices : "journal_id (nullable, UNIQUE)"
    supplier_invoices ||--o{ supplier_invoice_lines : "supplier_invoice_id (NOT NULL)"
    chart_of_accounts ||--o{ supplier_invoice_lines : "account_id (NOT NULL)"
    projects |o--o{ supplier_invoice_lines : "project_id (nullable)"
    purchase_order_lines |o--o{ supplier_invoice_lines : "purchase_order_line_id (nullable)"
    companies ||--o{ supplier_credit_notes : "company_id (NOT NULL)"
    suppliers |o--o{ supplier_credit_notes : "supplier_id (nullable)"
    contractors |o--o{ supplier_credit_notes : "contractor_id (nullable)"
    supplier_invoices ||--o{ supplier_credit_notes : "supplier_invoice_id (NOT NULL)"
    currencies ||--o{ supplier_credit_notes : "currency_code (NOT NULL)"
    chart_of_accounts ||--o{ supplier_credit_notes : "account_id (NOT NULL)"
    projects |o--o{ supplier_credit_notes : "project_id (nullable)"
    users ||--o{ supplier_credit_notes : "prepared_by_user_id (NOT NULL)"
    users |o--o{ supplier_credit_notes : "approved_by_user_id (nullable)"
    users |o--o{ supplier_credit_notes : "rejected_by_user_id (nullable)"
    journal_headers |o--o| supplier_credit_notes : "journal_id (nullable, UNIQUE)"
    companies ||--o{ payment_batches : "company_id (NOT NULL)"
    currencies ||--o{ payment_batches : "currency_code (NOT NULL)"
    users ||--o{ payment_batches : "created_by_user_id (NOT NULL)"
    users |o--o{ payment_batches : "approved_by_user_id (nullable)"
    users |o--o{ payment_batches : "released_by_user_id (nullable)"
    users |o--o{ payment_batches : "rejected_by_user_id (nullable)"
    companies ||--o{ supplier_payments : "company_id (NOT NULL)"
    payment_batches ||--o{ supplier_payments : "payment_batch_id (NOT NULL)"
    suppliers |o--o{ supplier_payments : "supplier_id (nullable)"
    contractors |o--o{ supplier_payments : "contractor_id (nullable)"
    currencies ||--o{ supplier_payments : "currency_code (NOT NULL)"
    journal_headers |o--o| supplier_payments : "journal_id (nullable, UNIQUE)"
    supplier_payments ||--o{ payment_batch_lines : "supplier_payment_id (NOT NULL)"
    supplier_invoices |o--o{ payment_batch_lines : "supplier_invoice_id (nullable)"
    supplier_credit_notes |o--o{ payment_batch_lines : "supplier_credit_note_id (nullable)"
```

Tables drawn only as stubs (PK only) because they belong to another diagram or day: `chart_of_accounts`, `companies`, `contractors`, `currencies`, `journal_headers`, `projects`, `suppliers`, `timesheets`, `users`.

### Diagram 3: accounts receivable

```mermaid
erDiagram
    customer_invoices {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER customer_id FK
        INTEGER project_id FK
        CHAR currency_code FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER journal_id FK
    }
    customer_invoice_lines {
        INTEGER id PK
        INTEGER customer_invoice_id FK
        INTEGER account_id FK
        INTEGER project_id FK
    }
    customer_receipts {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER customer_id FK
        CHAR currency_code FK
        INTEGER recorded_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER journal_id FK
    }
    receipt_allocations {
        INTEGER id PK
        INTEGER customer_receipt_id FK
        INTEGER customer_invoice_id FK
    }
    chart_of_accounts {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    currencies {
        CHAR code PK
    }
    customers {
        INTEGER id PK
    }
    journal_headers {
        INTEGER id PK
    }
    projects {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    companies ||--o{ customer_invoices : "company_id (NOT NULL)"
    customers ||--o{ customer_invoices : "customer_id (NOT NULL)"
    projects |o--o{ customer_invoices : "project_id (nullable)"
    currencies ||--o{ customer_invoices : "currency_code (NOT NULL)"
    users ||--o{ customer_invoices : "prepared_by_user_id (NOT NULL)"
    users |o--o{ customer_invoices : "approved_by_user_id (nullable)"
    users |o--o{ customer_invoices : "rejected_by_user_id (nullable)"
    journal_headers |o--o| customer_invoices : "journal_id (nullable, UNIQUE)"
    customer_invoices ||--o{ customer_invoice_lines : "customer_invoice_id (NOT NULL)"
    chart_of_accounts ||--o{ customer_invoice_lines : "account_id (NOT NULL)"
    projects ||--o{ customer_invoice_lines : "project_id (NOT NULL)"
    companies ||--o{ customer_receipts : "company_id (NOT NULL)"
    customers ||--o{ customer_receipts : "customer_id (NOT NULL)"
    currencies ||--o{ customer_receipts : "currency_code (NOT NULL)"
    users ||--o{ customer_receipts : "recorded_by_user_id (NOT NULL)"
    users |o--o{ customer_receipts : "approved_by_user_id (nullable)"
    users |o--o{ customer_receipts : "rejected_by_user_id (nullable)"
    journal_headers |o--o| customer_receipts : "journal_id (nullable, UNIQUE)"
    customer_receipts ||--o{ receipt_allocations : "customer_receipt_id (NOT NULL)"
    customer_invoices ||--o{ receipt_allocations : "customer_invoice_id (NOT NULL)"
```

Tables drawn only as stubs (PK only) because they belong to another diagram or day: `chart_of_accounts`, `companies`, `currencies`, `customers`, `journal_headers`, `projects`, `users`.

Notes on the Day 3 relationships:

- **Documents to the ledger, both ways.** Each posting document points at its journal through a nullable, UNIQUE `journal_id` (`supplier_invoices`, `supplier_credit_notes`, `supplier_payments`, `customer_invoices`, `customer_receipts`), so one journal belongs to at most one document. The journal points back by value, not by foreign key: `journal_headers.source` (`ap_invoice`, `ap_credit_note`, `ap_payment`, `ar_invoice`, `ar_receipt`) and `journal_headers.source_reference` (the document number). Payment batches have no journal of their own; each `supplier_payments` row has one.
- **Counterparty codes are values, not foreign keys.** `journal_lines.counterparty_type` and `counterparty_code` still hold a type and a code. From Day 3 the engine requires the code to exist in `suppliers`, `customers` or `contractors` of the journal's company, but no FK exists (the same code column is also copied onto `supplier_invoices`, `supplier_credit_notes` and `supplier_payments` as `counterparty_code`; triggers keep that copy equal to the party row).
- **Exactly one of two parents.** `supplier_invoices`, `supplier_credit_notes` and `supplier_payments` each have a nullable `supplier_id` and a nullable `contractor_id`; a CHECK requires exactly one. `payment_batch_lines` has a nullable `supplier_invoice_id` and a nullable `supplier_credit_note_id`; a CHECK requires exactly one.
- **Self-bills.** `supplier_invoices.timesheet_id` is UNIQUE: one self-billed invoice per timesheet. `timesheets.approved_by_user_id` and `contractor_assignments.approver_user_id` are the people who decide hours; the three payment batch user columns are three different people.
- **Triggers are not drawn.** The 78 Day 3 triggers (4 ledger hardening, 74 document integrity) are in `data-dictionary.md`.
- **Not built:** `debtor_ageing`, `customer_statements`, `timesheet_approvals`, `purchase_approvals`, `requisitions`, `supplier_contacts`, `customer_contacts`, `contractor_contracts`, `customer_credit_notes` (computed on request, kept in `audit_logs`, or no consumer yet).

## Day 4 entities (revision 0004)

12 new tables and 58 foreign keys from them (the count is checked against `PRAGMA foreign_key_list` by the script that generated these diagrams). Cardinality notation is as above; `||--o|` marks a NOT NULL foreign key that is also UNIQUE (at most one child per parent) and `|o--o|` a nullable one. A foreign key that is unique only among active rows (a partial unique index, as on `reconciliation_match_items`) is drawn as an ordinary one-to-many line and described in the notes. Tables that belong to another diagram, to Day 1 to Day 3, appear as stubs showing only their primary key.

### Diagram 4: bank accounts, mappings, statements and statement rows

```mermaid
erDiagram
    bank_accounts {
        INTEGER id PK
        INTEGER company_id FK
        CHAR currency_code FK
        INTEGER gl_account_id FK
    }
    reconciliation_rules {
        INTEGER id PK
        INTEGER bank_account_id FK
        INTEGER fee_account_id FK
        INTEGER suspense_account_id FK
    }
    statement_import_mappings {
        INTEGER id PK
        INTEGER bank_account_id FK
    }
    bank_statements {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER bank_account_id FK
        INTEGER mapping_id FK
        INTEGER imported_by_user_id FK
    }
    bank_transactions {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER bank_account_id FK
        INTEGER statement_id FK
        CHAR currency_code FK
        INTEGER duplicate_of_id FK
    }
    chart_of_accounts {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    currencies {
        CHAR code PK
    }
    users {
        INTEGER id PK
    }

    companies ||--o{ bank_accounts : "company_id (NOT NULL)"
    currencies ||--o{ bank_accounts : "currency_code (NOT NULL)"
    chart_of_accounts ||--o{ bank_accounts : "gl_account_id (NOT NULL)"
    bank_accounts ||--o| reconciliation_rules : "bank_account_id (NOT NULL, UNIQUE)"
    chart_of_accounts ||--o{ reconciliation_rules : "fee_account_id (NOT NULL)"
    chart_of_accounts ||--o{ reconciliation_rules : "suspense_account_id (NOT NULL)"
    bank_accounts ||--o{ statement_import_mappings : "bank_account_id (NOT NULL)"
    companies ||--o{ bank_statements : "company_id (NOT NULL)"
    bank_accounts ||--o{ bank_statements : "bank_account_id (NOT NULL)"
    statement_import_mappings |o--o{ bank_statements : "mapping_id (nullable)"
    users ||--o{ bank_statements : "imported_by_user_id (NOT NULL)"
    companies ||--o{ bank_transactions : "company_id (NOT NULL)"
    bank_accounts ||--o{ bank_transactions : "bank_account_id (NOT NULL)"
    bank_statements ||--o{ bank_transactions : "statement_id (NOT NULL)"
    currencies ||--o{ bank_transactions : "currency_code (NOT NULL)"
    bank_transactions |o--o{ bank_transactions : "duplicate_of_id (nullable)"
```

Tables drawn only as stubs (PK only) because they belong to another diagram or day: chart_of_accounts, companies, currencies, users.

### Diagram 5: reconciliation, matching, adjustments, suspense and balance sheet reconciliations

```mermaid
erDiagram
    reconciliation_sessions {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER bank_account_id FK
        INTEGER statement_id FK
        INTEGER prepared_by_user_id FK
        INTEGER submitted_by_user_id FK
        INTEGER signed_off_by_user_id FK
        INTEGER rejected_by_user_id FK
    }
    reconciliation_matches {
        INTEGER id PK
        INTEGER session_id FK
        INTEGER created_by_user_id FK
        INTEGER reversed_by_user_id FK
    }
    reconciliation_match_items {
        INTEGER id PK
        INTEGER match_id FK
        INTEGER bank_transaction_id FK
        INTEGER ledger_entry_id FK
    }
    reconciliation_adjustments {
        INTEGER id PK
        INTEGER session_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER journal_id FK
    }
    reconciliation_exceptions {
        INTEGER id PK
        INTEGER session_id FK
        INTEGER bank_transaction_id FK
        INTEGER ledger_entry_id FK
        INTEGER adjustment_id FK
        INTEGER match_id FK
        INTEGER created_by_user_id FK
        INTEGER resolved_by_user_id FK
    }
    suspense_items {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER bank_account_id FK
        INTEGER bank_transaction_id FK
        INTEGER session_id FK
        CHAR currency_code FK
        INTEGER journal_id FK
        INTEGER clearing_account_id FK
        INTEGER clearance_prepared_by_user_id FK
        INTEGER clearance_approved_by_user_id FK
        INTEGER clearing_journal_id FK
    }
    balance_sheet_reconciliations {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER account_id FK
        INTEGER period_id FK
        CHAR currency_code FK
        INTEGER prepared_by_user_id FK
        INTEGER reviewed_by_user_id FK
        INTEGER rejected_by_user_id FK
    }
    bank_accounts {
        INTEGER id PK
    }
    bank_statements {
        INTEGER id PK
    }
    bank_transactions {
        INTEGER id PK
    }
    chart_of_accounts {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    currencies {
        CHAR code PK
    }
    financial_periods {
        INTEGER id PK
    }
    journal_headers {
        INTEGER id PK
    }
    ledger_entries {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    companies ||--o{ reconciliation_sessions : "company_id (NOT NULL)"
    bank_accounts ||--o{ reconciliation_sessions : "bank_account_id (NOT NULL)"
    bank_statements ||--o| reconciliation_sessions : "statement_id (NOT NULL, UNIQUE)"
    users ||--o{ reconciliation_sessions : "prepared_by_user_id (NOT NULL)"
    users |o--o{ reconciliation_sessions : "submitted_by_user_id (nullable)"
    users |o--o{ reconciliation_sessions : "signed_off_by_user_id (nullable)"
    users |o--o{ reconciliation_sessions : "rejected_by_user_id (nullable)"
    reconciliation_sessions ||--o{ reconciliation_matches : "session_id (NOT NULL)"
    users ||--o{ reconciliation_matches : "created_by_user_id (NOT NULL)"
    users |o--o{ reconciliation_matches : "reversed_by_user_id (nullable)"
    reconciliation_matches ||--o{ reconciliation_match_items : "match_id (NOT NULL)"
    bank_transactions |o--o{ reconciliation_match_items : "bank_transaction_id (nullable)"
    ledger_entries |o--o{ reconciliation_match_items : "ledger_entry_id (nullable)"
    reconciliation_sessions ||--o{ reconciliation_adjustments : "session_id (NOT NULL)"
    users ||--o{ reconciliation_adjustments : "prepared_by_user_id (NOT NULL)"
    users |o--o{ reconciliation_adjustments : "approved_by_user_id (nullable)"
    users |o--o{ reconciliation_adjustments : "rejected_by_user_id (nullable)"
    journal_headers |o--o| reconciliation_adjustments : "journal_id (nullable, UNIQUE)"
    reconciliation_sessions ||--o{ reconciliation_exceptions : "session_id (NOT NULL)"
    bank_transactions |o--o{ reconciliation_exceptions : "bank_transaction_id (nullable)"
    ledger_entries |o--o{ reconciliation_exceptions : "ledger_entry_id (nullable)"
    reconciliation_adjustments |o--o{ reconciliation_exceptions : "adjustment_id (nullable)"
    reconciliation_matches |o--o{ reconciliation_exceptions : "match_id (nullable)"
    users ||--o{ reconciliation_exceptions : "created_by_user_id (NOT NULL)"
    users |o--o{ reconciliation_exceptions : "resolved_by_user_id (nullable)"
    companies ||--o{ suspense_items : "company_id (NOT NULL)"
    bank_accounts ||--o{ suspense_items : "bank_account_id (NOT NULL)"
    bank_transactions ||--o| suspense_items : "bank_transaction_id (NOT NULL, UNIQUE)"
    reconciliation_sessions ||--o{ suspense_items : "session_id (NOT NULL)"
    currencies ||--o{ suspense_items : "currency_code (NOT NULL)"
    journal_headers ||--o{ suspense_items : "journal_id (NOT NULL)"
    chart_of_accounts |o--o{ suspense_items : "clearing_account_id (nullable)"
    users |o--o{ suspense_items : "clearance_prepared_by_user_id (nullable)"
    users |o--o{ suspense_items : "clearance_approved_by_user_id (nullable)"
    journal_headers |o--o| suspense_items : "clearing_journal_id (nullable, UNIQUE)"
    companies ||--o{ balance_sheet_reconciliations : "company_id (NOT NULL)"
    chart_of_accounts ||--o{ balance_sheet_reconciliations : "account_id (NOT NULL)"
    financial_periods ||--o{ balance_sheet_reconciliations : "period_id (NOT NULL)"
    currencies ||--o{ balance_sheet_reconciliations : "currency_code (NOT NULL)"
    users ||--o{ balance_sheet_reconciliations : "prepared_by_user_id (NOT NULL)"
    users |o--o{ balance_sheet_reconciliations : "reviewed_by_user_id (nullable)"
    users |o--o{ balance_sheet_reconciliations : "rejected_by_user_id (nullable)"
```

Tables drawn only as stubs (PK only) because they belong to another diagram or day: bank_accounts, bank_statements, bank_transactions, chart_of_accounts, companies, currencies, financial_periods, journal_headers, ledger_entries, users.

Notes on the Day 4 relationships:

- **A reconciliation is one per statement.** `reconciliation_sessions.statement_id` is UNIQUE, so a statement has at most one session; the session's bank account is the statement's (an engine rule, not a foreign key chain).
- **The ledger side is never stored.** There is no table of ledger balances or ledger lines for a reconciliation. A session reads `ledger_entries` of the bank account's GL account (`bank_accounts.gl_account_id`) when it is asked for its figures; `reconciliation_match_items.ledger_entry_id` and `reconciliation_exceptions.ledger_entry_id` point at the immutable entry, and nothing is written to the entry when it is matched. Once the session is closed its figures come from the snapshot columns on `reconciliation_sessions`.
- **A match is a header with items.** `reconciliation_matches` holds the rule, reason and who; `reconciliation_match_items` holds one row per statement row or ledger entry, each naming exactly one of the two (CHECK). Partial unique indexes `uq_reconciliation_match_items_ledger_entry_id_active` and `uq_reconciliation_match_items_bank_transaction_id_active` (WHERE `is_active = 1`) let an entry or a row sit in at most one active match while keeping reversed matches for audit.
- **Exceptions point at what resolved them.** `reconciliation_exceptions.match_id` (nullable) names the match that resolved a proposal; `adjustment_id` (nullable) names the adjustment that is to resolve, or has resolved, a bank fee or an unmatched bank row. An exception names a statement row, a ledger entry, or both (a proposed pair).
- **Adjustments, suspense and the journals.** `reconciliation_adjustments.journal_id` (UNIQUE, nullable) is the posted `bank_charges` or `bank_suspense` journal. `suspense_items.journal_id` is that suspense journal (not UNIQUE: one journal can open several items), and `suspense_items.clearing_journal_id` (UNIQUE, nullable) is the `suspense_clearance` journal. The journals point back by value: `journal_headers.source` and `source_reference` (`{session number}/ADJ-{id}`, or `SUSP-{bank transaction ID}`), and each journal line and ledger entry carries `bank_ref`, the bank transaction ID, which is a plain column and not a foreign key.
- **Duplicates.** `bank_transactions.duplicate_of_id` is a self-reference (the earlier non-duplicate row, possibly from an earlier statement). `bank_transactions` carries `company_id` and `bank_account_id` as well as `statement_id` (copies of the statement's, so a bank transaction ID can be unique per account).
- **Balance sheet reconciliations are standalone.** `balance_sheet_reconciliations` has no foreign key to the session or the sub-ledgers it draws on; its support figure is copied into the row at preparation.
- **Users.** The three user columns on `reconciliation_sessions` (preparer, submitter, signer) plus the rejecter, and the preparer, approver and rejecter columns elsewhere, are shown as separate lines to `users`; CHECKs (listed in `data-dictionary.md`) keep approver and preparer apart.
- **Triggers are not drawn.** The 18 Day 4 banking triggers are in `data-dictionary.md`.
- **Not built:** a table of bank statement lines per ledger entry, a rules-edit history. (Written when Day 4 was built: Day 5 adds the revaluation tables and the link from AP payment batches and AR receipts to a bank account, Diagrams 6 to 8.)

## Day 5 entities (revision 0005)

6 new tables with 40 foreign keys, plus 3 new foreign keys on `exchange_rates`, `payment_batches` and `customer_receipts`: 43 in all, all drawn below (the count is checked against `PRAGMA foreign_key_list` by the script that generated these diagrams). Notation is as for Day 4: `||--o|` marks a NOT NULL foreign key that is also UNIQUE and `|o--o|` a nullable one. Tables that belong to another diagram, to Day 1 to Day 4, appear as stubs showing only their primary key. Diagram 8 draws only the three new foreign keys of the rebuilt tables, not their other columns.

### Diagram 6: revaluations and their items

```mermaid
erDiagram
    fx_revaluations {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER period_id FK
        INTEGER journal_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
    }
    fx_revaluation_lines {
        INTEGER id PK
        INTEGER revaluation_id FK
        INTEGER account_id FK
        CHAR currency_code FK
        INTEGER bank_account_id FK
        INTEGER customer_invoice_id FK
        INTEGER supplier_invoice_id FK
        INTEGER supplier_credit_note_id FK
    }
    bank_accounts {
        INTEGER id PK
    }
    chart_of_accounts {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    currencies {
        CHAR code PK
    }
    customer_invoices {
        INTEGER id PK
    }
    financial_periods {
        INTEGER id PK
    }
    journal_headers {
        INTEGER id PK
    }
    supplier_credit_notes {
        INTEGER id PK
    }
    supplier_invoices {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    companies ||--o{ fx_revaluations : "company_id (NOT NULL)"
    financial_periods ||--o{ fx_revaluations : "period_id (NOT NULL)"
    journal_headers ||--o| fx_revaluations : "journal_id (NOT NULL, UNIQUE)"
    users ||--o{ fx_revaluations : "prepared_by_user_id (NOT NULL)"
    users |o--o{ fx_revaluations : "approved_by_user_id (nullable)"
    users |o--o{ fx_revaluations : "rejected_by_user_id (nullable)"
    fx_revaluations ||--o{ fx_revaluation_lines : "revaluation_id (NOT NULL)"
    chart_of_accounts ||--o{ fx_revaluation_lines : "account_id (NOT NULL)"
    currencies ||--o{ fx_revaluation_lines : "currency_code (NOT NULL)"
    bank_accounts |o--o{ fx_revaluation_lines : "bank_account_id (nullable)"
    customer_invoices |o--o{ fx_revaluation_lines : "customer_invoice_id (nullable)"
    supplier_invoices |o--o{ fx_revaluation_lines : "supplier_invoice_id (nullable)"
    supplier_credit_notes |o--o{ fx_revaluation_lines : "supplier_credit_note_id (nullable)"
```

13 foreign keys drawn. Tables drawn only as stubs (PK only) because they belong to another diagram or day: bank_accounts, chart_of_accounts, companies, currencies, customer_invoices, financial_periods, journal_headers, supplier_credit_notes, supplier_invoices, users.

### Diagram 7: contracts, FX transactions and intercompany records

```mermaid
erDiagram
    contracts {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER customer_id FK
        INTEGER project_id FK
        CHAR currency_code FK
        INTEGER created_by_user_id FK
    }
    contract_milestones {
        INTEGER id PK
        INTEGER contract_id FK
        INTEGER customer_invoice_id FK
        INTEGER linked_by_user_id FK
    }
    fx_transactions {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER sell_bank_account_id FK
        CHAR sell_currency FK
        INTEGER buy_bank_account_id FK
        CHAR buy_currency FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER journal_id FK
    }
    intercompany_transactions {
        INTEGER id PK
        INTEGER from_company_id FK
        INTEGER to_company_id FK
        CHAR currency_code FK
        INTEGER from_bank_account_id FK
        INTEGER to_bank_account_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER from_journal_id FK
        INTEGER to_journal_id FK
    }
    bank_accounts {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    currencies {
        CHAR code PK
    }
    customer_invoices {
        INTEGER id PK
    }
    customers {
        INTEGER id PK
    }
    journal_headers {
        INTEGER id PK
    }
    projects {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    companies ||--o{ contracts : "company_id (NOT NULL)"
    customers ||--o{ contracts : "customer_id (NOT NULL)"
    projects ||--o{ contracts : "project_id (NOT NULL)"
    currencies ||--o{ contracts : "currency_code (NOT NULL)"
    users ||--o{ contracts : "created_by_user_id (NOT NULL)"
    contracts ||--o{ contract_milestones : "contract_id (NOT NULL)"
    customer_invoices |o--o| contract_milestones : "customer_invoice_id (nullable, UNIQUE)"
    users |o--o{ contract_milestones : "linked_by_user_id (nullable)"
    companies ||--o{ fx_transactions : "company_id (NOT NULL)"
    bank_accounts ||--o{ fx_transactions : "sell_bank_account_id (NOT NULL)"
    currencies ||--o{ fx_transactions : "sell_currency (NOT NULL)"
    bank_accounts ||--o{ fx_transactions : "buy_bank_account_id (NOT NULL)"
    currencies ||--o{ fx_transactions : "buy_currency (NOT NULL)"
    users ||--o{ fx_transactions : "prepared_by_user_id (NOT NULL)"
    users |o--o{ fx_transactions : "approved_by_user_id (nullable)"
    users |o--o{ fx_transactions : "rejected_by_user_id (nullable)"
    journal_headers |o--o| fx_transactions : "journal_id (nullable, UNIQUE)"
    companies ||--o{ intercompany_transactions : "from_company_id (NOT NULL)"
    companies ||--o{ intercompany_transactions : "to_company_id (NOT NULL)"
    currencies ||--o{ intercompany_transactions : "currency_code (NOT NULL)"
    bank_accounts ||--o{ intercompany_transactions : "from_bank_account_id (NOT NULL)"
    bank_accounts ||--o{ intercompany_transactions : "to_bank_account_id (NOT NULL)"
    users ||--o{ intercompany_transactions : "prepared_by_user_id (NOT NULL)"
    users |o--o{ intercompany_transactions : "approved_by_user_id (nullable)"
    users |o--o{ intercompany_transactions : "rejected_by_user_id (nullable)"
    journal_headers |o--o| intercompany_transactions : "from_journal_id (nullable, UNIQUE)"
    journal_headers |o--o| intercompany_transactions : "to_journal_id (nullable, UNIQUE)"
```

27 foreign keys drawn. Tables drawn only as stubs (PK only) because they belong to another diagram or day: bank_accounts, companies, currencies, customer_invoices, customers, journal_headers, projects, users.

### Diagram 8: rate authorship and the settlement bank account

```mermaid
erDiagram
    exchange_rates {
        INTEGER id PK
        INTEGER created_by_user_id FK
    }
    payment_batches {
        INTEGER id PK
        INTEGER bank_account_id FK
    }
    customer_receipts {
        INTEGER id PK
        INTEGER bank_account_id FK
    }
    bank_accounts {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    users |o--o{ exchange_rates : "created_by_user_id (nullable)"
    bank_accounts ||--o{ payment_batches : "bank_account_id (NOT NULL)"
    bank_accounts ||--o{ customer_receipts : "bank_account_id (NOT NULL)"
```

3 foreign keys drawn. Tables drawn only as stubs (PK only) because they belong to another diagram or day: bank_accounts, users.

Notes on the Day 5 relationships:

- **A revaluation owns exactly one journal.** `fx_revaluations.journal_id` is NOT NULL and UNIQUE: the revaluation and its `fx_revaluation` journal are created together, and the journal is traceable to the revaluation by its `source` and `source_reference` (the revaluation number). `fx_revaluation_lines` has no foreign key to `journal_lines`: it stores the journal line numbers (`item_journal_line_number`, `fx_journal_line_number`) as plain columns, because the journal lines belong to the journal, not to the revaluation.
- **An item is a ledger position, not a document.** A revalued item is a bank account (`bank_account_id`), or an (account, currency, counterparty, reference) combination in the ledger; the three nullable document foreign keys (`customer_invoice_id`, `supplier_invoice_id`, `supplier_credit_note_id`, at most one set by CHECK) are set only when the reference is an open sub-ledger document of that counterparty. The counterparty is held as type and code text, as on journal lines, not as a foreign key.
- **A contract has milestones; a milestone has at most one invoice.** `contract_milestones.customer_invoice_id` is nullable and UNIQUE, set once by trigger. `contracts` refers to the customer and project of its company; the company match is a trigger, not a foreign-key chain.
- **Two bank accounts per conversion, one per company per transfer.** `fx_transactions` refers to `bank_accounts` twice (sell and buy; CHECK: different) and to its posted journal (nullable, UNIQUE). `intercompany_transactions` refers to `companies` twice (CHECK: different), to one bank account in each company, and to two journals (the sending and the receiving company's), each nullable and UNIQUE.
- **Approver, preparer and rejecter** are separate foreign keys to `users` on the three workflow tables; CHECKs keep the approver and the rejecter apart from the preparer.
- **Settlement bank accounts.** `payment_batches.bank_account_id` and `customer_receipts.bank_account_id` are NOT NULL; the upgrade backfills them with each company's bank account on GL 1010. A trigger ties the bank account to the document's company and `bank_account_code` to its GL code. `exchange_rates.created_by_user_id` is nullable: seeded rates have no author.
- **Not drawn:** the 29 Day 5 triggers (listed in `data-dictionary.md`), and the references by value from journal lines and ledger entries to a revaluation, FX transaction or intercompany record (`reference` carries the record number; there is no foreign key).

## Day 6 entities (revision 0006)

10 new tables with 36 foreign keys, plus 2 new foreign keys on `projects` (`client_customer_id` to `customers`, `project_manager_user_id` to `users`): 38 in all, all drawn below (the count is checked against `PRAGMA foreign_key_list` by the script that generated these diagrams; the database has 273 foreign keys at head, 235 before Day 6). The other new columns on `contracts`, `contract_milestones` and `customer_invoices` carry no foreign key. Notation is as for Day 5: `||--o|` marks a NOT NULL foreign key that is also UNIQUE and `|o--o|` a nullable one. Tables that belong to another diagram, to Day 1 to Day 5, appear as stubs showing only their primary key. Diagram 9 draws the six tables that hold the plan and the figures of a project (budget, variations, forecasts, work in progress); diagram 10 draws the take-on, the retention release and the two new references from `projects`.

### Diagram 9: budgets, variations, forecasts and work in progress

```mermaid
erDiagram
    project_budgets {
        INTEGER id PK
        INTEGER project_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
    }
    project_budget_lines {
        INTEGER id PK
        INTEGER budget_id FK
    }
    project_variations {
        INTEGER id PK
        INTEGER project_id FK
        INTEGER contract_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
    }
    project_forecasts {
        INTEGER id PK
        INTEGER project_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
    }
    project_forecast_lines {
        INTEGER id PK
        INTEGER forecast_id FK
    }
    work_in_progress {
        INTEGER id PK
        INTEGER project_id FK
        INTEGER period_id FK
        INTEGER journal_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
    }
    contracts {
        INTEGER id PK
    }
    financial_periods {
        INTEGER id PK
    }
    journal_headers {
        INTEGER id PK
    }
    projects {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    users |o--o{ project_budgets : "rejected_by_user_id (nullable)"
    users |o--o{ project_budgets : "approved_by_user_id (nullable)"
    users ||--o{ project_budgets : "prepared_by_user_id (NOT NULL)"
    projects ||--o{ project_budgets : "project_id (NOT NULL)"
    project_budgets ||--o{ project_budget_lines : "budget_id (NOT NULL)"
    users |o--o{ project_variations : "rejected_by_user_id (nullable)"
    users |o--o{ project_variations : "approved_by_user_id (nullable)"
    users ||--o{ project_variations : "prepared_by_user_id (NOT NULL)"
    contracts |o--o{ project_variations : "contract_id (nullable)"
    projects ||--o{ project_variations : "project_id (NOT NULL)"
    users |o--o{ project_forecasts : "rejected_by_user_id (nullable)"
    users |o--o{ project_forecasts : "approved_by_user_id (nullable)"
    users ||--o{ project_forecasts : "prepared_by_user_id (NOT NULL)"
    projects ||--o{ project_forecasts : "project_id (NOT NULL)"
    project_forecasts ||--o{ project_forecast_lines : "forecast_id (NOT NULL)"
    users |o--o{ work_in_progress : "rejected_by_user_id (nullable)"
    users |o--o{ work_in_progress : "approved_by_user_id (nullable)"
    users ||--o{ work_in_progress : "prepared_by_user_id (NOT NULL)"
    journal_headers |o--o{ work_in_progress : "journal_id (nullable)"
    financial_periods ||--o{ work_in_progress : "period_id (NOT NULL)"
    projects ||--o{ work_in_progress : "project_id (NOT NULL)"
```

21 foreign keys drawn. Tables drawn only as stubs (PK only) because they belong to another diagram or day: contracts, financial_periods, journal_headers, projects, users.

### Diagram 10: take-on, retention releases and the project master references

```mermaid
erDiagram
    project_take_ons {
        INTEGER id PK
        INTEGER project_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
    }
    project_costs {
        INTEGER id PK
        INTEGER take_on_id FK
        INTEGER project_id FK
    }
    project_revenue {
        INTEGER id PK
        INTEGER take_on_id FK
        INTEGER project_id FK
    }
    project_retention {
        INTEGER id PK
        INTEGER contract_id FK
        INTEGER project_id FK
        INTEGER customer_id FK
        INTEGER customer_invoice_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
    }
    projects {
        INTEGER id PK
        INTEGER client_customer_id FK
        INTEGER project_manager_user_id FK
    }
    contracts {
        INTEGER id PK
    }
    customer_invoices {
        INTEGER id PK
    }
    customers {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    users |o--o{ project_take_ons : "rejected_by_user_id (nullable)"
    users |o--o{ project_take_ons : "approved_by_user_id (nullable)"
    users ||--o{ project_take_ons : "prepared_by_user_id (NOT NULL)"
    projects ||--o{ project_take_ons : "project_id (NOT NULL)"
    projects ||--o{ project_costs : "project_id (NOT NULL)"
    project_take_ons ||--o{ project_costs : "take_on_id (NOT NULL)"
    projects ||--o{ project_revenue : "project_id (NOT NULL)"
    project_take_ons ||--o{ project_revenue : "take_on_id (NOT NULL)"
    users |o--o{ project_retention : "rejected_by_user_id (nullable)"
    users |o--o{ project_retention : "approved_by_user_id (nullable)"
    users ||--o{ project_retention : "prepared_by_user_id (NOT NULL)"
    customer_invoices |o--o| project_retention : "customer_invoice_id (nullable, UNIQUE)"
    customers ||--o{ project_retention : "customer_id (NOT NULL)"
    projects ||--o{ project_retention : "project_id (NOT NULL)"
    contracts ||--o{ project_retention : "contract_id (NOT NULL)"
    customers |o--o{ projects : "client_customer_id (nullable)"
    users |o--o{ projects : "project_manager_user_id (nullable)"
```

17 foreign keys drawn (15 from the four new tables, 2 from `projects`). Tables drawn only as stubs (PK only) because they belong to another diagram or day: contracts, customer_invoices, customers, users.

Notes on the Day 6 relationships:

- **Everything hangs off `projects`.** Budgets, take-ons, variations, forecasts, work-in-progress valuations and retention releases each refer to a project; the company of a record is the project's company (there is no `company_id` on the new tables). Take-on lines (`project_costs`, `project_revenue`) refer to both their take-on and the project, and triggers keep the two equal.
- **Lines are children, not copies.** `project_budget_lines` and `project_forecast_lines` have a UNIQUE (parent, category); `project_costs` and `project_revenue` are the brought-forward cost and billing of one take-on. Nothing stores a figure that can be computed from the ledger: actual cost, commitments, billed to date and retention held are computed on read from `ledger_entries`, purchase orders and customer invoices, so no foreign key runs from the new tables to a journal line, a purchase order or a ledger entry. The one exception is `work_in_progress.journal_id`, which is always NULL on Day 6 (no WIP journal is posted).
- **A retention release owns its invoice.** `project_retention.customer_invoice_id` is nullable and UNIQUE: it is set when the approval creates and posts the `retention_release` customer invoice (source `ar_invoice`, Dr 1100 / Cr 1110), and a trigger refuses `posted` unless that invoice matches. `project_retention` refers to the contract and repeats its customer and project, which a trigger checks against the contract.
- **A variation may name a contract.** `project_variations.contract_id` is nullable; a trigger requires the contract to belong to the variation's project. The variation number carries the project code (`VO-{project code}-{NNN}`), checked by triggers.
- **Approver, preparer and rejecter** are three separate foreign keys to `users` on every workflow table; CHECKs keep the approver and the rejecter apart from the preparer.
- **Project master references.** `projects.client_customer_id` (nullable) and `projects.project_manager_user_id` (nullable); a trigger requires the client to belong to the project's company. The project manager is not company-checked by the database.
- **Not drawn:** the 50 Day 6 triggers (listed in `data-dictionary.md`), the project-finance tables that are not built (`project_phases`, `project_cost_allocations` and a `project_commitments` copy table: commitments are read live from purchase orders), and `contracts.billing_basis` and the retention terms (columns, not relationships).

## Day 7 entities (revision 0007)

17 new tables with 67 foreign keys, plus 1 new foreign key on `purchase_orders` (`requisition_id` to `purchase_requisitions`): 68 in all, all drawn below (the count is checked against `PRAGMA foreign_key_list` of a temporary database migrated to head: 341 foreign keys at head, 273 at revision 0006). Revision 0007 changes no foreign key of the ledger tables: it rebuilds `journal_headers`, `journal_lines` and `ledger_entries` with the same columns and FKs, a wider `source` CHECK on the header (`payroll`, `expense_claim`, `expense_reimbursement`) and a wider `counterparty_type` CHECK on lines and entries (`employee`).

### Diagram 11: workforce master data

```mermaid
erDiagram
    employees {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER department_id FK
        INTEGER cost_centre_id FK
        INTEGER line_manager_employee_id FK
        INTEGER user_id FK
    }
    employee_salaries {
        INTEGER id PK
        INTEGER employee_id FK
        INTEGER created_by_user_id FK
    }
    employee_loans {
        INTEGER id PK
        INTEGER employee_id FK
    }
    employee_pay_elements {
        INTEGER id PK
        INTEGER employee_id FK
        INTEGER account_id FK
        INTEGER employee_loan_id FK
    }
    employee_cost_allocations {
        INTEGER id PK
        INTEGER employee_id FK
        INTEGER cost_centre_id FK
        INTEGER project_id FK
    }
    chart_of_accounts {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    cost_centres {
        INTEGER id PK
    }
    departments {
        INTEGER id PK
    }
    projects {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    cost_centres ||--o{ employee_cost_allocations : "cost_centre_id (NOT NULL)"
    employees ||--o{ employee_cost_allocations : "employee_id (NOT NULL)"
    projects |o--o{ employee_cost_allocations : "project_id (nullable)"
    employees ||--o{ employee_loans : "employee_id (NOT NULL)"
    chart_of_accounts ||--o{ employee_pay_elements : "account_id (NOT NULL)"
    employees ||--o{ employee_pay_elements : "employee_id (NOT NULL)"
    employee_loans |o--o{ employee_pay_elements : "employee_loan_id (nullable)"
    users |o--o{ employee_salaries : "created_by_user_id (nullable)"
    employees ||--o{ employee_salaries : "employee_id (NOT NULL)"
    companies ||--o{ employees : "company_id (NOT NULL)"
    cost_centres ||--o{ employees : "cost_centre_id (NOT NULL)"
    departments ||--o{ employees : "department_id (NOT NULL)"
    employees |o--o{ employees : "line_manager_employee_id (nullable)"
    users |o--o{ employees : "user_id (nullable)"
```

14 foreign keys drawn. Tables drawn only as stubs (PK only) because they belong to another diagram or day: chart_of_accounts, companies, cost_centres, departments, projects, users.

### Diagram 12: payroll rule sets, runs, inputs, payslip components and memo allocation

```mermaid
erDiagram
    payroll_rule_sets {
        INTEGER id PK
        INTEGER company_id FK
    }
    payroll_runs {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER period_id FK
        INTEGER bank_account_id FK
        INTEGER rule_set_id FK
        INTEGER journal_id FK
        INTEGER net_pay_journal_id FK
        INTEGER prepared_by_user_id FK
        INTEGER submitted_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER adopted_by_user_id FK
    }
    payroll_employees {
        INTEGER id PK
        INTEGER run_id FK
        INTEGER employee_id FK
    }
    payroll_components {
        INTEGER id PK
        INTEGER run_id FK
        INTEGER employee_id FK
    }
    payroll_cost_allocations {
        INTEGER id PK
        INTEGER run_id FK
        INTEGER employee_id FK
        INTEGER cost_centre_id FK
        INTEGER project_id FK
    }
    bank_accounts {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    cost_centres {
        INTEGER id PK
    }
    employees {
        INTEGER id PK
    }
    financial_periods {
        INTEGER id PK
    }
    journal_headers {
        INTEGER id PK
    }
    projects {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    employees ||--o{ payroll_components : "employee_id (NOT NULL)"
    payroll_runs ||--o{ payroll_components : "run_id (NOT NULL)"
    cost_centres ||--o{ payroll_cost_allocations : "cost_centre_id (NOT NULL)"
    employees ||--o{ payroll_cost_allocations : "employee_id (NOT NULL)"
    projects |o--o{ payroll_cost_allocations : "project_id (nullable)"
    payroll_runs ||--o{ payroll_cost_allocations : "run_id (NOT NULL)"
    employees ||--o{ payroll_employees : "employee_id (NOT NULL)"
    payroll_runs ||--o{ payroll_employees : "run_id (NOT NULL)"
    companies ||--o{ payroll_rule_sets : "company_id (NOT NULL)"
    users |o--o{ payroll_runs : "adopted_by_user_id (nullable)"
    users |o--o{ payroll_runs : "approved_by_user_id (nullable)"
    bank_accounts ||--o{ payroll_runs : "bank_account_id (NOT NULL)"
    companies ||--o{ payroll_runs : "company_id (NOT NULL)"
    journal_headers |o--o{ payroll_runs : "journal_id (nullable)"
    journal_headers |o--o{ payroll_runs : "net_pay_journal_id (nullable)"
    financial_periods ||--o{ payroll_runs : "period_id (NOT NULL)"
    users ||--o{ payroll_runs : "prepared_by_user_id (NOT NULL)"
    users |o--o{ payroll_runs : "rejected_by_user_id (nullable)"
    payroll_rule_sets ||--o{ payroll_runs : "rule_set_id (NOT NULL)"
    users |o--o{ payroll_runs : "submitted_by_user_id (nullable)"
```

20 foreign keys drawn. Tables drawn only as stubs (PK only) because they belong to another diagram or day: bank_accounts, companies, cost_centres, employees, financial_periods, journal_headers, projects, users.

### Diagram 13: expense categories, claims, lines, approvals and reimbursement batches

```mermaid
erDiagram
    expense_categories {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER account_id FK
    }
    expense_reports {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER employee_id FK
        INTEGER claimant_user_id FK
        INTEGER created_by_user_id FK
        INTEGER submitted_by_user_id FK
        INTEGER manager_approved_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER journal_id FK
        INTEGER reimbursement_batch_id FK
    }
    expense_lines {
        INTEGER id PK
        INTEGER report_id FK
        INTEGER category_id FK
        INTEGER project_id FK
        INTEGER cost_centre_id FK
    }
    expense_approvals {
        INTEGER id PK
        INTEGER report_id FK
        INTEGER decided_by_user_id FK
    }
    expense_reimbursement_batches {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER bank_account_id FK
        INTEGER prepared_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER journal_id FK
    }
    bank_accounts {
        INTEGER id PK
    }
    chart_of_accounts {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    cost_centres {
        INTEGER id PK
    }
    employees {
        INTEGER id PK
    }
    journal_headers {
        INTEGER id PK
    }
    projects {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    users ||--o{ expense_approvals : "decided_by_user_id (NOT NULL)"
    expense_reports ||--o{ expense_approvals : "report_id (NOT NULL)"
    chart_of_accounts ||--o{ expense_categories : "account_id (NOT NULL)"
    companies ||--o{ expense_categories : "company_id (NOT NULL)"
    expense_categories ||--o{ expense_lines : "category_id (NOT NULL)"
    cost_centres ||--o{ expense_lines : "cost_centre_id (NOT NULL)"
    projects |o--o{ expense_lines : "project_id (nullable)"
    expense_reports ||--o{ expense_lines : "report_id (NOT NULL)"
    users |o--o{ expense_reimbursement_batches : "approved_by_user_id (nullable)"
    bank_accounts ||--o{ expense_reimbursement_batches : "bank_account_id (NOT NULL)"
    companies ||--o{ expense_reimbursement_batches : "company_id (NOT NULL)"
    journal_headers |o--o{ expense_reimbursement_batches : "journal_id (nullable)"
    users ||--o{ expense_reimbursement_batches : "prepared_by_user_id (NOT NULL)"
    users |o--o{ expense_reimbursement_batches : "rejected_by_user_id (nullable)"
    users |o--o{ expense_reports : "approved_by_user_id (nullable)"
    users |o--o{ expense_reports : "claimant_user_id (nullable)"
    companies ||--o{ expense_reports : "company_id (NOT NULL)"
    users ||--o{ expense_reports : "created_by_user_id (NOT NULL)"
    employees ||--o{ expense_reports : "employee_id (NOT NULL)"
    journal_headers |o--o{ expense_reports : "journal_id (nullable)"
    users |o--o{ expense_reports : "manager_approved_by_user_id (nullable)"
    expense_reimbursement_batches |o--o{ expense_reports : "reimbursement_batch_id (nullable)"
    users |o--o{ expense_reports : "rejected_by_user_id (nullable)"
    users |o--o{ expense_reports : "submitted_by_user_id (nullable)"
```

24 foreign keys drawn. Tables drawn only as stubs (PK only) because they belong to another diagram or day: bank_accounts, chart_of_accounts, companies, cost_centres, employees, journal_headers, projects, users.

### Diagram 14: purchase requisitions and their link to Day 3 purchase orders

```mermaid
erDiagram
    purchase_requisitions {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER requested_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER rejected_by_user_id FK
        INTEGER converted_by_user_id FK
    }
    purchase_requisition_lines {
        INTEGER id PK
        INTEGER requisition_id FK
        INTEGER account_id FK
        INTEGER project_id FK
        INTEGER suggested_supplier_id FK
    }
    chart_of_accounts {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    projects {
        INTEGER id PK
    }
    suppliers {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    purchase_requisitions |o--o{ purchase_orders : "requisition_id (nullable)"
    chart_of_accounts ||--o{ purchase_requisition_lines : "account_id (NOT NULL)"
    projects |o--o{ purchase_requisition_lines : "project_id (nullable)"
    purchase_requisitions ||--o{ purchase_requisition_lines : "requisition_id (NOT NULL)"
    suppliers |o--o{ purchase_requisition_lines : "suggested_supplier_id (nullable)"
    users |o--o{ purchase_requisitions : "approved_by_user_id (nullable)"
    companies ||--o{ purchase_requisitions : "company_id (NOT NULL)"
    users |o--o{ purchase_requisitions : "converted_by_user_id (nullable)"
    users |o--o{ purchase_requisitions : "rejected_by_user_id (nullable)"
    users ||--o{ purchase_requisitions : "requested_by_user_id (NOT NULL)"
```

10 foreign keys drawn. Tables drawn only as stubs (PK only) because they belong to another diagram or day: chart_of_accounts, companies, projects, suppliers, users.


Notes on the Day 7 relationships:

- **The employee is the hub.** `employees` carries the company, department, cost centre, an optional line manager (a self-reference, whose linked user is the manager approver of the employee's claims) and an optional linked user (`user_id`, UNIQUE: one user is one employee). Salary history, standard pay elements, loans and the memo allocation shares are children of the employee. A pay element may point at the loan it repays.
- **No foreign key from the ledger to an employee.** Like customers, suppliers and contractors, an employee is identified on a journal line by `counterparty_type` = `employee` and `counterparty_code` = `employees.employee_number` (accounts 2240 and 1190 only; four triggers on `journal_lines` and `ledger_entries` enforce that a 2240 line always carries it). The ledger engine validates the code against `employees` of the journal's company, and an employee with ledger entries cannot be deleted (trigger).
- **A payroll run points at its journals, not the other way round.** `payroll_runs.journal_id` (G-J1 shape) and `payroll_runs.net_pay_journal_id` (G-J2 shape, posted by the run or adopted) are nullable, UNIQUE foreign keys to `journal_headers`, so a journal belongs to at most one run and a second net-pay link is impossible. The journal's source link back to the run is computed on read (`source_document`).
- **A run owns its inputs and its payslip.** `payroll_employees` is the run membership and the overtime input, `payroll_components` the payslip lines (one row per run, employee and component key; deductions are folded in), `payroll_cost_allocations` the memo allocation (cost centre, optional project). None of these is a ledger table: the allocation is never posted and never reaches Day 6 project actuals.
- **Expense claims reach the ledger and the projects through the journal.** `expense_reports.journal_id` (the posted `expense_claim` journal) is a nullable UNIQUE foreign key; `expense_lines.project_id` and `cost_centre_id` are copied to the journal line dimensions, which is how an approved claim line appears in a Day 6 project's actual cost. `expense_reports.reimbursement_batch_id` is nullable and points at the batch that pays the claim; the batch has its own nullable UNIQUE `journal_id` (the `expense_reimbursement` journal).
- **Approval decisions are insert-only rows.** `expense_approvals` records the manager and finance decisions; the segregation-of-duties rules between claimant, manager approver and finance approver are CHECKs on `expense_reports` and triggers on `expense_approvals`.
- **A requisition becomes a draft purchase order.** `purchase_orders.requisition_id` is a nullable foreign key with a unique index (NULLs distinct): at most one order per requisition, only from an approved requisition of the order's company (trigger). The requisition itself posts nothing.
- **Requester, approver and converter** are separate foreign keys to `users` on `purchase_requisitions`; a CHECK keeps the approver apart from the requester.
- **Approver, preparer and rejecter** are separate foreign keys to `users` on `payroll_runs`, `expense_reports`, `expense_reimbursement_batches` and `purchase_requisitions`; CHECKs keep the approver apart from the preparer (run, batch) or requester (requisition).
- **Not drawn:** the 86 Day 7 triggers (listed in `data-dictionary.md`), the references by value from journal lines to an employee (above), and the tables that are not built (`timesheet_approvals` and employee timesheets: the Day 3 timesheet row already holds the decision and the cost-flow view reads it; `payroll_deductions`: folded into `payroll_components`; a separate `expense_receipts` table: no receipt images are stored).

## Day 8 entities (revision 0008)

Migration `0008_day8_reporting_fpa` adds 12 tables in three groups: the statement definitions and their mapping to the chart (diagram 15), budgets, forecast versions, scenarios and assumptions (diagram 16), and management accounts packs, their commentary and the report-run log (diagram 17). 42 foreign keys are drawn. No existing table gets a column or a foreign key, and no Day 8 table points at a ledger table: **nothing in Day 8 stores a balance or a journal link**, every statement, KPI, variance, outturn and pack figure is computed from `ledger_entries` when asked (plan D4).

### Diagram 15: statement definitions and their mapping to the chart of accounts

```mermaid
erDiagram
    report_definitions {
        INTEGER id PK
    }
    report_lines {
        INTEGER id PK
        INTEGER definition_id FK
    }
    report_line_accounts {
        INTEGER id PK
        INTEGER account_id FK
        INTEGER line_id FK
        INTEGER definition_id FK
    }
    chart_of_accounts {
        INTEGER id PK
    }

    chart_of_accounts ||--o{ report_line_accounts : "account_id (NOT NULL)"
    report_definitions ||--o{ report_line_accounts : "definition_id (NOT NULL)"
    report_definitions ||--o{ report_lines : "definition_id (NOT NULL)"
    report_lines ||--o{ report_line_accounts : "line_id (NOT NULL)"
```

4 foreign keys drawn. Tables drawn only as stubs (PK only) because they belong to another diagram or day: chart_of_accounts.

### Diagram 16: budgets, forecast versions, scenarios and assumptions

```mermaid
erDiagram
    budgets {
        INTEGER id PK
        INTEGER rejected_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER submitted_by_user_id FK
        INTEGER prepared_by_user_id FK
        INTEGER company_id FK
    }
    budget_lines {
        INTEGER id PK
        INTEGER period_id FK
        INTEGER account_id FK
        INTEGER budget_id FK
    }
    forecast_versions {
        INTEGER id PK
        INTEGER rejected_by_user_id FK
        INTEGER approved_by_user_id FK
        INTEGER submitted_by_user_id FK
        INTEGER prepared_by_user_id FK
        INTEGER actuals_through_period_id FK
        INTEGER copied_from_id FK
        INTEGER base_budget_id FK
        INTEGER company_id FK
    }
    forecast_lines {
        INTEGER id PK
        INTEGER period_id FK
        INTEGER account_id FK
        INTEGER version_id FK
    }
    forecast_scenarios {
        INTEGER id PK
        INTEGER created_by_user_id FK
        INTEGER base_version_id FK
        INTEGER company_id FK
    }
    forecast_assumptions {
        INTEGER id PK
        INTEGER from_period_id FK
        INTEGER scenario_id FK
        INTEGER version_id FK
    }
    chart_of_accounts {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    financial_periods {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    budgets ||--o{ budget_lines : "budget_id (NOT NULL)"
    budgets ||--o{ forecast_versions : "base_budget_id (NOT NULL)"
    chart_of_accounts ||--o{ budget_lines : "account_id (NOT NULL)"
    chart_of_accounts ||--o{ forecast_lines : "account_id (NOT NULL)"
    companies ||--o{ budgets : "company_id (NOT NULL)"
    companies ||--o{ forecast_scenarios : "company_id (NOT NULL)"
    companies ||--o{ forecast_versions : "company_id (NOT NULL)"
    financial_periods ||--o{ budget_lines : "period_id (NOT NULL)"
    financial_periods ||--o{ forecast_assumptions : "from_period_id (NOT NULL)"
    financial_periods ||--o{ forecast_lines : "period_id (NOT NULL)"
    financial_periods ||--o{ forecast_versions : "actuals_through_period_id (NOT NULL)"
    forecast_scenarios |o--o{ forecast_assumptions : "scenario_id (nullable)"
    forecast_versions |o--o{ forecast_assumptions : "version_id (nullable)"
    forecast_versions ||--o{ forecast_lines : "version_id (NOT NULL)"
    forecast_versions ||--o{ forecast_scenarios : "base_version_id (NOT NULL)"
    forecast_versions |o--o{ forecast_versions : "copied_from_id (nullable)"
    users |o--o{ budgets : "approved_by_user_id (nullable)"
    users ||--o{ budgets : "prepared_by_user_id (NOT NULL)"
    users |o--o{ budgets : "rejected_by_user_id (nullable)"
    users |o--o{ budgets : "submitted_by_user_id (nullable)"
    users ||--o{ forecast_scenarios : "created_by_user_id (NOT NULL)"
    users |o--o{ forecast_versions : "approved_by_user_id (nullable)"
    users ||--o{ forecast_versions : "prepared_by_user_id (NOT NULL)"
    users |o--o{ forecast_versions : "rejected_by_user_id (nullable)"
    users |o--o{ forecast_versions : "submitted_by_user_id (nullable)"
```

25 foreign keys drawn. Tables drawn only as stubs (PK only) because they belong to another diagram or day: chart_of_accounts, companies, financial_periods, users.

### Diagram 17: management accounts packs, their commentary and the report-run log

```mermaid
erDiagram
    management_accounts {
        INTEGER id PK
        INTEGER returned_by_user_id FK
        INTEGER issued_by_user_id FK
        INTEGER submitted_by_user_id FK
        INTEGER prepared_by_user_id FK
        INTEGER forecast_version_id FK
        INTEGER budget_id FK
        INTEGER period_id FK
        INTEGER company_id FK
    }
    management_account_comments {
        INTEGER id PK
        INTEGER author_user_id FK
        INTEGER pack_id FK
    }
    report_runs {
        INTEGER id PK
        INTEGER generated_by_user_id FK
        INTEGER management_account_id FK
        INTEGER company_id FK
    }
    budgets {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    financial_periods {
        INTEGER id PK
    }
    forecast_versions {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    budgets |o--o{ management_accounts : "budget_id (nullable)"
    companies ||--o{ management_accounts : "company_id (NOT NULL)"
    companies ||--o{ report_runs : "company_id (NOT NULL)"
    financial_periods ||--o{ management_accounts : "period_id (NOT NULL)"
    forecast_versions |o--o{ management_accounts : "forecast_version_id (nullable)"
    management_accounts ||--o{ management_account_comments : "pack_id (NOT NULL)"
    management_accounts |o--o{ report_runs : "management_account_id (nullable)"
    users ||--o{ management_account_comments : "author_user_id (NOT NULL)"
    users |o--o{ management_accounts : "issued_by_user_id (nullable)"
    users ||--o{ management_accounts : "prepared_by_user_id (NOT NULL)"
    users |o--o{ management_accounts : "returned_by_user_id (nullable)"
    users |o--o{ management_accounts : "submitted_by_user_id (nullable)"
    users ||--o{ report_runs : "generated_by_user_id (NOT NULL)"
```

13 foreign keys drawn. Tables drawn only as stubs (PK only) because they belong to another diagram or day: budgets, companies, financial_periods, forecast_versions, users.

Notes on the Day 8 relationships:

- **Statement definitions are data.** `report_lines` belong to a `report_definitions` row (`PL-STD`, `BS-STD`, `CF-INDIRECT`); `report_line_accounts` maps a chart account to one line of a definition (UNIQUE per definition) and carries `definition_id` next to `line_id` (a trigger keeps the line inside the same definition). There is no foreign key from a statement line to the ledger: the engine joins the mapped accounts to `ledger_entries` at read time.
- **A budget owns its lines; a forecast version points at a budget.** `budget_lines` and `forecast_lines` are the only amount-bearing rows, both plan figures on P&L accounts by period. `forecast_versions.base_budget_id` is NOT NULL (a forecast starts from an approved budget), `copied_from_id` is a nullable self-reference, and `actuals_through_period_id` marks the boundary after which forecast lines may exist; months up to it are read live from the ledger and never stored.
- **Scenarios hold assumptions, not results.** `forecast_scenarios.base_version_id` names the version a what-if starts from. `forecast_assumptions` belongs to exactly one of a scenario or a version (CHECK `one_owner`, hence the two nullable foreign keys). A scenario result is computed on read and never stored.
- **A pack is workflow state.** `management_accounts` points at its company, month (`financial_periods`) and optionally a budget and a forecast version; the figures are composed live. `management_account_comments` is the only text a pack stores. `report_runs` optionally points at the pack it belongs to.
- **Users.** `budgets`, `forecast_versions` and `management_accounts` each carry separate foreign keys to `users` for the preparer, submitter, approver or issuer, rejecter or returner; CHECKs keep the approver or issuer apart from the preparer.
- **Not drawn:** the 47 Day 8 triggers (listed in `data-dictionary.md`), the two partial unique indexes (one approved budget per company and fiscal year; one non-returned pack per company and month), and the tables that are **not built**: `financial_kpis` and `reporting_snapshots` (a stored KPI or snapshot would be a second source of balances) and `export_jobs` (exports are synchronous; `report_runs` logs them).

## Day 9 entities (revision 0009)

### Diagram 18: controls, close, findings, compliance, evidence and backups

```mermaid
erDiagram
    approval_matrix {
        INTEGER id PK
        INTEGER company_id FK
    }
    attachments {
        INTEGER id PK
        INTEGER company_id FK
        INTEGER uploaded_by FK
    }
    audit_actions {
        INTEGER id PK
        INTEGER completed_by FK
        INTEGER finding_id FK
        INTEGER owner_user_id FK
    }
    audit_evidence {
        INTEGER id PK
        INTEGER action_id FK
        INTEGER added_by FK
        INTEGER attachment_id FK
        INTEGER finding_id FK
    }
    audit_findings {
        INTEGER id PK
        INTEGER close_attempt_id FK
        INTEGER closed_by FK
        INTEGER company_id FK
        INTEGER control_id FK
        INTEGER control_test_id FK
        INTEGER owner_user_id FK
        INTEGER raised_by FK
    }
    backup_history {
        INTEGER id PK
        INTEGER created_by FK
        INTEGER verified_by FK
    }
    compliance_calendar {
        INTEGER id PK
        INTEGER attachment_id FK
        INTEGER company_id FK
        INTEGER completed_by FK
        INTEGER obligation_id FK
    }
    compliance_obligations {
        INTEGER id PK
        INTEGER company_id FK
    }
    control_evidence {
        INTEGER id PK
        INTEGER added_by FK
        INTEGER attachment_id FK
        INTEGER control_test_id FK
    }
    control_register {
        INTEGER id PK
        INTEGER company_id FK
    }
    control_signoffs {
        INTEGER id PK
        INTEGER control_test_id FK
        INTEGER signed_by FK
    }
    control_tests {
        INTEGER id PK
        INTEGER close_attempt_id FK
        INTEGER control_id FK
        INTEGER period_id FK
        INTEGER tested_by FK
    }
    period_close_attempts {
        INTEGER id PK
        INTEGER attempted_by FK
        INTEGER company_id FK
        INTEGER period_id FK
    }
    period_close_signoffs {
        INTEGER id PK
        INTEGER by_user_id FK
        INTEGER close_attempt_id FK
        INTEGER company_id FK
        INTEGER period_id FK
    }
    sod_rules {
        INTEGER id PK
    }
    companies {
        INTEGER id PK
    }
    financial_periods {
        INTEGER id PK
    }
    users {
        INTEGER id PK
    }

    attachments ||--o{ audit_evidence : "attachment_id (NOT NULL)"
    attachments |o--o{ compliance_calendar : "attachment_id (nullable)"
    attachments |o--o{ control_evidence : "attachment_id (nullable)"
    audit_actions |o--o{ audit_evidence : "action_id (nullable)"
    audit_findings ||--o{ audit_actions : "finding_id (NOT NULL)"
    audit_findings ||--o{ audit_evidence : "finding_id (NOT NULL)"
    companies ||--o{ approval_matrix : "company_id (NOT NULL)"
    companies ||--o{ attachments : "company_id (NOT NULL)"
    companies ||--o{ audit_findings : "company_id (NOT NULL)"
    companies ||--o{ compliance_calendar : "company_id (NOT NULL)"
    companies ||--o{ compliance_obligations : "company_id (NOT NULL)"
    companies ||--o{ control_register : "company_id (NOT NULL)"
    companies ||--o{ period_close_attempts : "company_id (NOT NULL)"
    companies ||--o{ period_close_signoffs : "company_id (NOT NULL)"
    compliance_obligations ||--o{ compliance_calendar : "obligation_id (NOT NULL)"
    control_register |o--o{ audit_findings : "control_id (nullable)"
    control_register ||--o{ control_tests : "control_id (NOT NULL)"
    control_tests |o--o{ audit_findings : "control_test_id (nullable)"
    control_tests ||--o{ control_evidence : "control_test_id (NOT NULL)"
    control_tests ||--o{ control_signoffs : "control_test_id (NOT NULL)"
    financial_periods ||--o{ control_tests : "period_id (NOT NULL)"
    financial_periods ||--o{ period_close_attempts : "period_id (NOT NULL)"
    financial_periods ||--o{ period_close_signoffs : "period_id (NOT NULL)"
    period_close_attempts |o--o{ audit_findings : "close_attempt_id (nullable)"
    period_close_attempts |o--o{ control_tests : "close_attempt_id (nullable)"
    period_close_attempts |o--o{ period_close_signoffs : "close_attempt_id (nullable)"
    users ||--o{ attachments : "uploaded_by (NOT NULL)"
    users |o--o{ audit_actions : "completed_by (nullable)"
    users ||--o{ audit_actions : "owner_user_id (NOT NULL)"
    users ||--o{ audit_evidence : "added_by (NOT NULL)"
    users |o--o{ audit_findings : "closed_by (nullable)"
    users ||--o{ audit_findings : "owner_user_id (NOT NULL)"
    users ||--o{ audit_findings : "raised_by (NOT NULL)"
    users ||--o{ backup_history : "created_by (NOT NULL)"
    users |o--o{ backup_history : "verified_by (nullable)"
    users |o--o{ compliance_calendar : "completed_by (nullable)"
    users ||--o{ control_evidence : "added_by (NOT NULL)"
    users ||--o{ control_signoffs : "signed_by (NOT NULL)"
    users ||--o{ control_tests : "tested_by (NOT NULL)"
    users ||--o{ period_close_attempts : "attempted_by (NOT NULL)"
    users ||--o{ period_close_signoffs : "by_user_id (NOT NULL)"
```

41 foreign keys drawn. Stub tables (PK only): companies, financial_periods, users.

Notes on the Day 9 relationships:

- **A close attempt owns its results.** `control_tests` rows with `close_attempt_id` set are the nine stored per-control results of one `period_close_attempts` row (insert-only); `period_close_signoffs` names the passed attempt that closed a period. A manual test has no attempt (CHECK).
- **Manual tests flow through sign-off.** `control_tests` (manual) -> `control_signoffs` (the signer is not the tester, trigger) and `control_evidence` (a note, optionally an `attachments` row of the same company).
- **Findings link to what they are about.** `audit_findings.control_id`, `.control_test_id` and `.close_attempt_id` are each nullable; `audit_actions` and `audit_evidence` belong to a finding; the finding's closer differs from its owner (CHECK).
- **Compliance.** `compliance_calendar` occurrences belong to a `compliance_obligations` row; an optional `attachments` row is the evidence.
- **Not drawn as relationships:** `approval_matrix` has a foreign key to `companies` only and `sod_rules` to nothing (document types and permission codes are text keys checked by the engines); `backup_history` references `users` only. The 59 Day 9 triggers (two on existing tables, `ledger_entries` and `audit_logs`) are listed in `data-dictionary.md`; no Day 1 to Day 8 table references a Day 9 table. The tables that are **not built**: `period_close_tasks`, `approval_requests`, `document_register`.

## Seed dependency order

Derived from the FKs. A table must be loaded after every table it references.

1. `currencies`, `system_settings`, `roles`, `permissions` and `departments` have no FK to another table. Within `departments`, load a parent row before any row that names it as `parent_department_id`.
2. `companies` after `currencies` (functional_currency_code).
3. `role_permissions` after `roles` and `permissions`.
4. `users` after `companies` (home_company_id) and `departments` (department_id).
5. `financial_periods` after `companies`.
6. `cost_centres` after `companies` and `departments`. `owner_user_id` also needs `users` loaded first, or is left NULL.
7. `user_roles` after `users`, `roles`, and `companies` when company_id is not NULL.
8. `user_sessions` after `users`. `audit_logs` after `users` and `companies` where those IDs are set. Both are written at runtime rather than seeded.

Day 2 additions (the seed inserts `chart_of_accounts` and `projects`; the other four are never seeded, so the ledger starts empty):

9. `chart_of_accounts` has no FK to another table and can be loaded at any point. The Day 2 permissions in `permissions` and `role_permissions` are loaded after the Day 1 access catalogue (`gl_access.py`, after `access.py`).
10. `projects` after `companies` and `currencies`.
11. `journal_sequences` after `companies`. Written at runtime when a journal is numbered.
12. `journal_headers` after `companies`, `currencies`, `financial_periods` and `users`; a reversal row also needs the journal it reverses.
13. `journal_lines` after `journal_headers`, `chart_of_accounts`, `currencies`, and `projects` and `cost_centres` where those are set.
14. `ledger_entries` after `journal_lines` (and so after `journal_headers`), `financial_periods`, `projects` and `cost_centres`. Written only by posting.

Day 3 additions (migration 0003). The seed (version `day03.1`) inserts `exchange_rates`, `suppliers`, `customers`, `contractors` and `contractor_assignments` only; everything else is written at runtime. Load order derived from the foreign keys (tables in the same row do not depend on each other):

15. `contractors`, `customers`, `exchange_rates`, `payment_batches`, `suppliers`
16. `contractor_assignments`, `customer_invoices`, `customer_receipts`, `purchase_orders`, `supplier_payments`
17. `customer_invoice_lines`, `goods_receipts`, `purchase_order_lines`, `receipt_allocations`, `timesheets`
18. `goods_receipt_lines`, `supplier_invoices`, `timesheet_lines`
19. `supplier_credit_notes`, `supplier_invoice_lines`
20. `payment_batch_lines`

`seed --reset` deletes in reverse of this order; the Day 3 tables are emptied before the Day 2 tables because `journal_id` points at `journal_headers`.

Day 4 additions (migration 0004). The seed (version `day04.1`) inserts `bank_accounts`, `reconciliation_rules` and `statement_import_mappings` only (and, outside this list, the 9 Day 4 permissions and 7 bank GL accounts); everything else is written at runtime. Load order derived from the foreign keys (tables in the same row do not depend on each other; each also needs the Day 1 to Day 3 tables it names, `companies`, `currencies`, `chart_of_accounts`, `users`, `financial_periods`, `journal_headers` and `ledger_entries`):

21. `balance_sheet_reconciliations`, `bank_accounts`
22. `reconciliation_rules`, `statement_import_mappings`
23. `bank_statements`
24. `bank_transactions`, `reconciliation_sessions`
25. `reconciliation_adjustments`, `reconciliation_matches`, `suspense_items`
26. `reconciliation_exceptions`, `reconciliation_match_items`

`seed --reset` deletes in reverse: the Day 4 tables are emptied before the Day 3 and Day 2 tables because they point at `journal_headers` and `ledger_entries`.

Day 5 additions (migration 0005). The seed (version `day05.1`) inserts no row into the six new tables; it adds the 10 Day 5 permissions and role grants, accounts 1300 and 2300 to the chart (40 to 42 accounts), and 496 `synthetic_demo` rows to `exchange_rates`; everything else is written at runtime. Load order derived from the foreign keys (each also needs the Day 1 to Day 4 tables it names):

27. `contracts`, `fx_revaluations`, `fx_transactions`, `intercompany_transactions`
28. `contract_milestones`, `fx_revaluation_lines`

`seed --reset` deletes in reverse: the Day 5 tables are emptied before the Day 4, Day 3 and Day 2 tables because they point at `journal_headers`, `bank_accounts` and the AR and AP documents. The reset drops every trigger inside its own transaction, deletes, and recreates them all, which is how it passes the insert-only triggers on `exchange_rates` (see `DATABASE_DESIGN.md` section 11).

Day 6 additions (migration 0006). The seed (version `day06.1`) inserts no row into the ten new tables; it adds the 8 Day 6 permissions (22 role grants) and fills the five new master columns of the 12 projects (`insert_project_master`, after customers and users exist, so `projects.client_customer_id` needs `customers` and `projects.project_manager_user_id` needs `users`); everything else is written at runtime. Load order derived from the foreign keys (each also needs the Day 1 to Day 5 tables it names):

29. `project_budgets`, `project_forecasts`, `project_retention`, `project_take_ons`, `project_variations`, `work_in_progress`
30. `project_budget_lines`, `project_costs`, `project_forecast_lines`, `project_revenue`

`seed --reset` deletes in reverse: the Day 6 tables are emptied before the Day 5, Day 4, Day 3 and Day 2 tables because they point at `projects`, `contracts`, `customer_invoices`, `financial_periods` and `journal_headers`. As on Day 5, the reset drops every trigger inside its own transaction, deletes, and recreates them all, which is how it passes the Day 6 frozen-row triggers (see `DATABASE_DESIGN.md` section 12).

Day 7 additions (migration 0007). The seed (version `day07.1`) inserts rows into six of the 17 new tables: `employees` (250: 150 MCUK, 62 MIEG, 38 MPME), `employee_salaries` (478), `employee_pay_elements` (87), `employee_loans` (1), `employee_cost_allocations` (250), `payroll_rule_sets` (1) and `expense_categories` (18: six per company); `payroll_runs` and the other nine tables are written at runtime. It also adds 13 Day 7 permissions (57 role grants: 74 permissions and 326 grants in all) and four accounts to the chart (`2240`, `6200`, `6210`, `6220`: 42 to 46 accounts). Load order derived from the foreign keys (tables in the same row do not depend on each other):

31. `employees`, `expense_categories`, `expense_reimbursement_batches`, `payroll_rule_sets`, `purchase_requisitions`
32. `employee_cost_allocations`, `employee_loans`, `employee_salaries`, `expense_reports`, `payroll_runs`, `purchase_requisition_lines`
33. `employee_pay_elements`, `expense_approvals`, `expense_lines`, `payroll_components`, `payroll_cost_allocations`, `payroll_employees`

`seed --reset` deletes in reverse: the Day 7 tables are emptied before the Day 6, Day 5, Day 4, Day 3 and Day 2 tables because they point at `journal_headers`, `bank_accounts`, `projects` and `chart_of_accounts`. As on Days 5 and 6, the reset drops every trigger inside its own transaction, deletes, and recreates them all.

Day 8 additions (migration 0008). The seed (version `day08.1`) inserts rows into three of the 12 new tables: `report_definitions` (3), `report_lines` (70) and `report_line_accounts` (46), through `seed_report_definitions`; the other nine tables are empty at seed time and written at runtime (the demonstration budget is imported through the application, never seeded). It also adds 11 Day 8 permissions (43 role grants: 85 permissions and 369 grants in all); the chart is unchanged (46 accounts). Load order derived from the foreign keys:

34. `budgets`, `report_definitions`
35. `budget_lines`, `forecast_versions`, `report_lines`
36. `forecast_lines`, `forecast_scenarios`, `management_accounts`, `report_line_accounts`
37. `forecast_assumptions`, `management_account_comments`, `report_runs`

`seed --reset` deletes in reverse (children before parents, the metadata dependency order): the Day 8 tables are emptied before `financial_periods`, `chart_of_accounts` and `users` because they point at them.

`seed --reset` deletes every table's rows in the reverse of the models' foreign-key dependency order (children before parents, so `ledger_entries` and `journal_lines` before `journal_headers`); it suspends and restores the triggers inside its transaction (see `DATABASE_DESIGN.md` section 5).
