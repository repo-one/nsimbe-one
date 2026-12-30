"""Day 3 permission codes (docs/architecture/day-03-plan.md, "Permissions added on Day 3").

All of them are judged per company: `AccessContext.permissions_for(company_id)`.
"""

AP_READ = "ap.read"
AP_SUPPLIERS_MANAGE = "ap.suppliers.manage"
PO_PREPARE = "procurement.po.prepare"
PO_APPROVE = "procurement.po.approve"
GRN_RECORD = "procurement.grn.record"
AP_INVOICES_PREPARE = "ap.invoices.prepare"
AP_INVOICES_APPROVE = "ap.invoices.approve"
AP_PAYMENTS_PREPARE = "ap.payments.prepare"
AP_PAYMENTS_APPROVE = "ap.payments.approve"
AP_PAYMENTS_RELEASE = "ap.payments.release"
AR_READ = "ar.read"
AR_CUSTOMERS_MANAGE = "ar.customers.manage"
AR_INVOICES_PREPARE = "ar.invoices.prepare"
AR_INVOICES_APPROVE = "ar.invoices.approve"
AR_RECEIPTS_RECORD = "ar.receipts.record"
AR_RECEIPTS_APPROVE = "ar.receipts.approve"
CONTRACTORS_READ = "contractors.read"
CONTRACTORS_MANAGE = "contractors.manage"
TIMESHEETS_RECORD = "timesheets.record"
TIMESHEETS_APPROVE = "timesheets.approve"
FX_RATES_READ = "fx.rates.read"

# Day 4: banking and reconciliation (day-04-plan.md, "Permissions added on Day 4").
BANK_READ = "bank.read"
BANK_ACCOUNTS_MANAGE = "bank.accounts.manage"
BANK_STATEMENTS_IMPORT = "bank.statements.import"
BANK_RECONCILIATIONS_PREPARE = "bank.reconciliations.prepare"
BANK_RECONCILIATIONS_APPROVE = "bank.reconciliations.approve"
GL_OPENING_BALANCES_PREPARE = "gl.opening_balances.prepare"
GL_OPENING_BALANCES_APPROVE = "gl.opening_balances.approve"
GL_ACCOUNT_RECS_PREPARE = "gl.account_recs.prepare"
GL_ACCOUNT_RECS_REVIEW = "gl.account_recs.review"

# Day 5: FX and treasury (day-05-plan.md, "Permissions added on Day 5").
FX_READ = "fx.read"
FX_RATES_MANAGE = "fx.rates.manage"
FX_REVALUATIONS_PREPARE = "fx.revaluations.prepare"
FX_REVALUATIONS_APPROVE = "fx.revaluations.approve"
TREASURY_TRANSACTIONS_PREPARE = "treasury.transactions.prepare"
TREASURY_TRANSACTIONS_APPROVE = "treasury.transactions.approve"
TREASURY_INTERCOMPANY_PREPARE = "treasury.intercompany.prepare"
TREASURY_INTERCOMPANY_APPROVE = "treasury.intercompany.approve"
CONTRACTS_READ = "contracts.read"
CONTRACTS_MANAGE = "contracts.manage"

# Day 6: project finance (day-06-plan.md, "Permissions added on Day 6"). Constants only: the role
# grants are seed data.
PROJECTS_FINANCE_READ = "projects.finance.read"
PROJECTS_BUDGETS_PREPARE = "projects.budgets.prepare"
PROJECTS_TAKE_ON_PREPARE = "projects.take_on.prepare"
PROJECTS_FORECASTS_PREPARE = "projects.forecasts.prepare"
PROJECTS_VARIATIONS_PREPARE = "projects.variations.prepare"
PROJECTS_WIP_PREPARE = "projects.wip.prepare"
PROJECTS_RETENTION_PREPARE = "projects.retention.prepare"
PROJECTS_FINANCE_APPROVE = "projects.finance.approve"

# Day 7: workforce, payroll, expenses and requisitions (day-07-plan.md, "Permissions added on
# Day 7"). Constants only: the role grants are seed data.
WORKFORCE_EMPLOYEES_READ = "workforce.employees.read"
WORKFORCE_EMPLOYEES_MANAGE = "workforce.employees.manage"
PAYROLL_READ = "payroll.read"
PAYROLL_PREPARE = "payroll.prepare"
PAYROLL_APPROVE = "payroll.approve"
EXPENSES_CLAIM = "expenses.claim"
EXPENSES_READ = "expenses.read"
EXPENSES_MANAGER_APPROVE = "expenses.manager.approve"
EXPENSES_FINANCE_APPROVE = "expenses.finance.approve"
EXPENSES_REIMBURSE_PREPARE = "expenses.reimburse.prepare"
EXPENSES_REIMBURSE_APPROVE = "expenses.reimburse.approve"
PROCUREMENT_REQUISITIONS_CREATE = "procurement.requisitions.create"
PROCUREMENT_REQUISITIONS_APPROVE = "procurement.requisitions.approve"

# Day 8: reporting and FP&A (day-08-plan.md, "Permissions added on Day 8"). Constants only: the
# role grants are seed data.
REPORTS_READ = "reports.read"
REPORTS_PROJECTS_READ = "reports.projects.read"
REPORTS_EXPORT = "reports.export"
MANAGEMENT_ACCOUNTS_PREPARE = "management_accounts.prepare"
MANAGEMENT_ACCOUNTS_ISSUE = "management_accounts.issue"
BUDGETS_READ = "budgets.read"
BUDGETS_MANAGE = "budgets.manage"
BUDGETS_APPROVE = "budgets.approve"
FORECASTS_READ = "forecasts.read"
FORECASTS_MANAGE = "forecasts.manage"
FORECASTS_APPROVE = "forecasts.approve"

# Day 9: audit, controls, period close, findings, compliance, access and backups (day-09-plan.md,
# "Permissions added on Day 9"). Constants only: the role grants are seed data.
AUDIT_READ = "audit.read"
AUDIT_EXPORT = "audit.export"
CONTROLS_READ = "controls.read"
CONTROLS_TEST = "controls.test"
CONTROLS_SIGNOFF = "controls.signoff"
PERIODS_CLOSE = "periods.close"
PERIODS_REOPEN = "periods.reopen"
FINDINGS_READ = "findings.read"
FINDINGS_RAISE = "findings.raise"
FINDINGS_CLOSE = "findings.close"
FINDINGS_RESPOND = "findings.respond"
COMPLIANCE_READ = "compliance.read"
COMPLIANCE_COMPLETE = "compliance.complete"
ACCESS_READ = "access.read"
BACKUPS_READ = "backups.read"
BACKUPS_MANAGE = "backups.manage"

# A balance sheet reconciliation can be read by the people who prepare or review one as well as
# by bank readers.
BSR_READ = (BANK_READ, GL_ACCOUNT_RECS_PREPARE, GL_ACCOUNT_RECS_REVIEW)

# Purchase orders can be read by AP readers and by the people who record goods against them.
PO_READ = (AP_READ, GRN_RECORD)
