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

# Purchase orders can be read by AP readers and by the people who record goods against them.
PO_READ = (AP_READ, GRN_RECORD)
