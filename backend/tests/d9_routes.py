"""The declared route table of the app (Days 1-9): every non-GET route -> the permission(s) it needs
(any one of them), or `PUBLIC` / `ANY` (any authenticated user), and whether it is an APPROVE-TYPE
route (`sod=True`): one where a preparer / creator versus approver / releaser distinction applies,
so the preparer is refused with 403 `segregation_of_duties`.

Per-company permissions are checked inside the services (there is no route-level metadata), so the
table is declared here. `test_d9_permission_matrix.py` proves it covers every non-GET route of
`docs/api/openapi.json` and probes the refusals; `test_d9_permission_sod.py` generates its coverage
check from the `sod` flag.
"""

from dataclasses import dataclass

PUBLIC, ANY = "public", "any authenticated"


@dataclass(frozen=True)
class Needs:
    """The permissions a route needs (any one of them) and its approve-type flag."""

    codes: tuple[str, ...]
    sod: bool = False


def P(*codes: str, sod: bool = False) -> Needs:
    return Needs(codes, sod)


# The last path segments that read as an approval, release, sign-off, close or reopen. Every
# non-GET route ending in one is either flagged `sod=True` in the table or listed in `NOT_SOD`.
APPROVAL_VERBS = frozenset(
    {
        "approve",
        "finance-approve",
        "manager-approve",
        "reject",
        "reject-signoff",
        "return",
        "release",
        "pay",
        "adopt-net-pay",
        "sign-off",
        "signoff",
        "issue",
        "review",
        "close",
        "reopen",
    }
)

# Approval-like routes where no preparer / approver distinction applies, each with the reason.
NOT_SOD: dict[tuple[str, str], str] = {
    ("POST", "/reconciliations/{reconciliation_id}/exceptions/{exception_id}/reject"): (
        "rejects a proposed match: a bank.reconciliations.prepare action on a suggestion; no "
        "document is approved and nothing is posted"
    ),
    ("POST", "/management-accounts/{pack_id}/return"): (
        "returns an in-review pack with a reason (engines/reporting/pack.py return_pack has no "
        "preparer check by design: it posts nothing and a returned pack is final); the SoD rule is "
        "on issue"
    ),
}

# --- the declared table: every non-GET route -> what it needs --------------------------------

ROUTE_PERMISSIONS: dict[tuple[str, str], Needs | str] = {
    # Day 1: sessions
    ("POST", "/auth/login"): PUBLIC,
    ("POST", "/auth/logout"): ANY,
    # Day 2: journals
    ("POST", "/journals"): P("gl.journals.prepare", "gl.opening_balances.prepare"),
    ("PUT", "/journals/{journal_id}"): P("gl.journals.prepare", "gl.opening_balances.prepare"),
    ("POST", "/journals/{journal_id}/submit"): P(
        "gl.journals.prepare", "gl.opening_balances.prepare"
    ),
    ("POST", "/journals/{journal_id}/approve"): P(
        "gl.journals.approve", "gl.opening_balances.approve", sod=True
    ),
    ("POST", "/journals/{journal_id}/reject"): P(
        "gl.journals.approve", "gl.opening_balances.approve", sod=True
    ),
    ("POST", "/journals/{journal_id}/post"): P("gl.journals.post", "gl.opening_balances.approve"),
    ("POST", "/journals/{journal_id}/reverse"): P("gl.journals.prepare"),
    # Day 3: master data, procurement, AP, AR, timesheets
    ("POST", "/exchange-rates"): P("fx.rates.manage"),
    ("POST", "/suppliers"): P("ap.suppliers.manage"),
    ("PUT", "/suppliers/{supplier_id}"): P("ap.suppliers.manage"),
    ("POST", "/customers"): P("ar.customers.manage"),
    ("PUT", "/customers/{customer_id}"): P("ar.customers.manage"),
    ("POST", "/contractors"): P("contractors.manage"),
    ("PUT", "/contractors/{contractor_id}"): P("contractors.manage"),
    ("POST", "/contractor-assignments"): P("contractors.manage"),
    ("PUT", "/contractor-assignments/{assignment_id}"): P("contractors.manage"),
    ("POST", "/timesheets"): P("timesheets.record"),
    ("POST", "/timesheets/{timesheet_id}/approve"): P("timesheets.approve", sod=True),
    ("POST", "/timesheets/{timesheet_id}/reject"): P("timesheets.approve", sod=True),
    ("POST", "/timesheets/{timesheet_id}/self-bill"): P("ap.invoices.prepare"),
    ("POST", "/purchase-orders"): P("procurement.po.prepare"),
    ("PUT", "/purchase-orders/{po_id}"): P("procurement.po.prepare"),
    ("POST", "/purchase-orders/{po_id}/submit"): P("procurement.po.prepare"),
    ("POST", "/purchase-orders/{po_id}/cancel"): P("procurement.po.prepare"),
    ("POST", "/purchase-orders/{po_id}/approve"): P("procurement.po.approve", sod=True),
    ("POST", "/purchase-orders/{po_id}/reject"): P("procurement.po.approve", sod=True),
    ("POST", "/purchase-orders/{po_id}/goods-receipts"): P("procurement.grn.record"),
    ("POST", "/supplier-invoices"): P("ap.invoices.prepare"),
    ("PUT", "/supplier-invoices/{invoice_id}"): P("ap.invoices.prepare"),
    ("POST", "/supplier-invoices/{invoice_id}/submit"): P("ap.invoices.prepare"),
    ("POST", "/supplier-invoices/{invoice_id}/cancel"): P("ap.invoices.prepare"),
    ("POST", "/supplier-invoices/{invoice_id}/approve"): P("ap.invoices.approve", sod=True),
    ("POST", "/supplier-invoices/{invoice_id}/reject"): P("ap.invoices.approve", sod=True),
    ("POST", "/supplier-credit-notes"): P("ap.invoices.prepare"),
    ("PUT", "/supplier-credit-notes/{note_id}"): P("ap.invoices.prepare"),
    ("POST", "/supplier-credit-notes/{note_id}/submit"): P("ap.invoices.prepare"),
    ("POST", "/supplier-credit-notes/{note_id}/approve"): P("ap.invoices.approve", sod=True),
    ("POST", "/supplier-credit-notes/{note_id}/reject"): P("ap.invoices.approve", sod=True),
    ("POST", "/payment-batches"): P("ap.payments.prepare"),
    ("POST", "/payment-batches/{batch_id}/submit"): P("ap.payments.prepare"),
    ("POST", "/payment-batches/{batch_id}/cancel"): P("ap.payments.prepare"),
    ("POST", "/payment-batches/{batch_id}/approve"): P("ap.payments.approve", sod=True),
    ("POST", "/payment-batches/{batch_id}/reject"): P("ap.payments.approve", sod=True),
    ("POST", "/payment-batches/{batch_id}/release"): P("ap.payments.release", sod=True),
    ("POST", "/customer-invoices"): P("ar.invoices.prepare"),
    ("PUT", "/customer-invoices/{invoice_id}"): P("ar.invoices.prepare"),
    ("POST", "/customer-invoices/{invoice_id}/submit"): P("ar.invoices.prepare"),
    ("POST", "/customer-invoices/{invoice_id}/cancel"): P("ar.invoices.prepare"),
    ("POST", "/customer-invoices/{invoice_id}/approve"): P("ar.invoices.approve", sod=True),
    ("POST", "/customer-invoices/{invoice_id}/reject"): P("ar.invoices.approve", sod=True),
    ("POST", "/customer-receipts"): P("ar.receipts.record"),
    ("PUT", "/customer-receipts/{receipt_id}"): P("ar.receipts.record"),
    ("POST", "/customer-receipts/{receipt_id}/submit"): P("ar.receipts.record"),
    ("POST", "/customer-receipts/{receipt_id}/approve"): P("ar.receipts.approve", sod=True),
    ("POST", "/customer-receipts/{receipt_id}/reject"): P("ar.receipts.approve", sod=True),
    # Day 4: banking, reconciliation, suspense, balance sheet reconciliation
    ("POST", "/bank-accounts"): P("bank.accounts.manage"),
    ("PUT", "/bank-accounts/{account_id}"): P("bank.accounts.manage"),
    ("POST", "/bank-accounts/{account_id}/mappings"): P("bank.accounts.manage"),
    ("PUT", "/statement-mappings/{mapping_id}"): P("bank.accounts.manage"),
    ("POST", "/bank-statements/preview"): P("bank.statements.import"),
    ("POST", "/bank-statements"): P("bank.statements.import"),
    ("POST", "/reconciliations"): P("bank.reconciliations.prepare"),
    ("POST", "/reconciliations/{reconciliation_id}/run-matching"): P(
        "bank.reconciliations.prepare"
    ),
    ("POST", "/reconciliations/{reconciliation_id}/manual-matches"): P(
        "bank.reconciliations.prepare"
    ),
    ("POST", "/reconciliations/{reconciliation_id}/matches/{match_id}/reverse"): P(
        "bank.reconciliations.prepare"
    ),
    ("POST", "/reconciliations/{reconciliation_id}/exceptions/{exception_id}/confirm"): P(
        "bank.reconciliations.prepare"
    ),
    ("POST", "/reconciliations/{reconciliation_id}/exceptions/{exception_id}/reject"): P(
        "bank.reconciliations.prepare"
    ),
    ("POST", "/reconciliations/{reconciliation_id}/adjustments"): P("bank.reconciliations.prepare"),
    ("POST", "/reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/approve"): P(
        "bank.reconciliations.approve", sod=True
    ),
    ("POST", "/reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/reject"): P(
        "bank.reconciliations.approve", sod=True
    ),
    ("POST", "/reconciliations/{reconciliation_id}/submit"): P("bank.reconciliations.prepare"),
    ("POST", "/reconciliations/{reconciliation_id}/sign-off"): P(
        "bank.reconciliations.approve", sod=True
    ),
    ("POST", "/reconciliations/{reconciliation_id}/reject-signoff"): P(
        "bank.reconciliations.approve", sod=True
    ),
    ("POST", "/suspense-items/{item_id}/clearance"): P("bank.reconciliations.prepare"),
    ("POST", "/suspense-items/{item_id}/clearance/approve"): P(
        "bank.reconciliations.approve", sod=True
    ),
    ("POST", "/suspense-items/{item_id}/clearance/reject"): P(
        "bank.reconciliations.approve", sod=True
    ),
    ("POST", "/balance-sheet-reconciliations"): P("gl.account_recs.prepare"),
    ("POST", "/balance-sheet-reconciliations/{record_id}/review"): P(
        "gl.account_recs.review", sod=True
    ),
    ("POST", "/balance-sheet-reconciliations/{record_id}/reject"): P(
        "gl.account_recs.review", sod=True
    ),
    # Day 5: FX, treasury, contracts
    ("POST", "/fx-revaluations/preview"): P("fx.revaluations.prepare"),
    ("POST", "/fx-revaluations"): P("fx.revaluations.prepare"),
    ("POST", "/fx-revaluations/{revaluation_id}/approve"): P("fx.revaluations.approve", sod=True),
    ("POST", "/fx-revaluations/{revaluation_id}/reject"): P("fx.revaluations.approve", sod=True),
    ("POST", "/fx-transactions"): P("treasury.transactions.prepare"),
    ("POST", "/fx-transactions/{transaction_id}/approve"): P(
        "treasury.transactions.approve", sod=True
    ),
    ("POST", "/fx-transactions/{transaction_id}/reject"): P(
        "treasury.transactions.approve", sod=True
    ),
    ("POST", "/intercompany-transactions"): P("treasury.intercompany.prepare"),
    ("POST", "/intercompany-transactions/{record_id}/approve"): P(
        "treasury.intercompany.approve", sod=True
    ),
    ("POST", "/intercompany-transactions/{record_id}/reject"): P(
        "treasury.intercompany.approve", sod=True
    ),
    ("POST", "/contracts"): P("contracts.manage"),
    ("POST", "/contracts/{contract_id}/milestones/{milestone_id}/link-invoice"): P(
        "contracts.manage"
    ),
    ("POST", "/contracts/{contract_id}/retention-releases"): P("projects.retention.prepare"),
    # Day 6: project finance
    ("POST", "/projects/{project_id}/budgets"): P("projects.budgets.prepare"),
    ("POST", "/projects/{project_id}/take-on"): P("projects.take_on.prepare"),
    ("POST", "/projects/{project_id}/variations"): P("projects.variations.prepare"),
    ("POST", "/projects/{project_id}/forecasts"): P("projects.forecasts.prepare"),
    ("POST", "/projects/{project_id}/wip"): P("projects.wip.prepare"),
    ("POST", "/project-budgets/{budget_id}/approve"): P("projects.finance.approve", sod=True),
    ("POST", "/project-budgets/{budget_id}/reject"): P("projects.finance.approve", sod=True),
    ("POST", "/project-take-ons/{take_on_id}/approve"): P("projects.finance.approve", sod=True),
    ("POST", "/project-take-ons/{take_on_id}/reject"): P("projects.finance.approve", sod=True),
    ("POST", "/project-variations/{variation_id}/approve"): P("projects.finance.approve", sod=True),
    ("POST", "/project-variations/{variation_id}/reject"): P("projects.finance.approve", sod=True),
    ("POST", "/project-forecasts/{forecast_id}/approve"): P("projects.finance.approve", sod=True),
    ("POST", "/project-forecasts/{forecast_id}/reject"): P("projects.finance.approve", sod=True),
    ("POST", "/work-in-progress/{wip_id}/approve"): P("projects.finance.approve", sod=True),
    ("POST", "/work-in-progress/{wip_id}/reject"): P("projects.finance.approve", sod=True),
    ("POST", "/retention-releases/{release_id}/approve"): P("projects.finance.approve", sod=True),
    ("POST", "/retention-releases/{release_id}/reject"): P("projects.finance.approve", sod=True),
    # Day 7: workforce, payroll, expenses, requisitions
    ("POST", "/employees"): P("workforce.employees.manage"),
    ("PUT", "/employees/{employee_id}"): P("workforce.employees.manage"),
    ("POST", "/employees/{employee_id}/salary"): P("workforce.employees.manage"),
    ("POST", "/payroll-runs"): P("payroll.prepare"),
    ("PUT", "/payroll-runs/{run_id}/inputs"): P("payroll.prepare"),
    ("POST", "/payroll-runs/{run_id}/calculate"): P("payroll.prepare"),
    ("POST", "/payroll-runs/{run_id}/submit"): P("payroll.prepare"),
    ("POST", "/payroll-runs/{run_id}/approve"): P("payroll.approve", sod=True),
    ("POST", "/payroll-runs/{run_id}/reject"): P("payroll.approve", sod=True),
    ("POST", "/payroll-runs/{run_id}/adopt-net-pay"): P("payroll.approve", sod=True),
    ("POST", "/payroll-runs/{run_id}/pay"): P("payroll.approve", sod=True),
    ("POST", "/expense-claims"): P("expenses.claim"),
    ("PUT", "/expense-claims/{claim_id}"): P("expenses.claim"),
    ("POST", "/expense-claims/{claim_id}/submit"): P("expenses.claim"),
    ("POST", "/expense-claims/{claim_id}/manager-approve"): P("expenses.manager.approve", sod=True),
    ("POST", "/expense-claims/{claim_id}/finance-approve"): P("expenses.finance.approve", sod=True),
    ("POST", "/expense-claims/{claim_id}/reject"): P(
        "expenses.manager.approve", "expenses.finance.approve", sod=True
    ),
    ("POST", "/expense-reimbursements"): P("expenses.reimburse.prepare"),
    ("POST", "/expense-reimbursements/{batch_id}/approve"): P(
        "expenses.reimburse.approve", sod=True
    ),
    ("POST", "/expense-reimbursements/{batch_id}/reject"): P(
        "expenses.reimburse.approve", sod=True
    ),
    ("POST", "/purchase-requisitions"): P("procurement.requisitions.create"),
    ("PUT", "/purchase-requisitions/{requisition_id}"): P("procurement.requisitions.create"),
    ("POST", "/purchase-requisitions/{requisition_id}/submit"): P(
        "procurement.requisitions.create"
    ),
    ("POST", "/purchase-requisitions/{requisition_id}/approve"): P(
        "procurement.requisitions.approve", sod=True
    ),
    ("POST", "/purchase-requisitions/{requisition_id}/reject"): P(
        "procurement.requisitions.approve", sod=True
    ),
    ("POST", "/purchase-requisitions/{requisition_id}/convert"): P("procurement.po.prepare"),
    # Day 8: reporting and FP&A
    ("POST", "/management-accounts"): P("management_accounts.prepare"),
    ("PUT", "/management-accounts/{pack_id}/comments"): P("management_accounts.prepare"),
    ("POST", "/management-accounts/{pack_id}/submit"): P("management_accounts.prepare"),
    ("POST", "/management-accounts/{pack_id}/issue"): P("management_accounts.issue", sod=True),
    ("POST", "/management-accounts/{pack_id}/return"): P("management_accounts.issue"),
    ("POST", "/budgets"): P("budgets.manage"),
    ("PUT", "/budgets/{budget_id}/lines"): P("budgets.manage"),
    ("POST", "/budgets/{budget_id}/import"): P("budgets.manage"),
    ("POST", "/budgets/{budget_id}/submit"): P("budgets.manage"),
    ("POST", "/budgets/{budget_id}/approve"): P("budgets.approve", sod=True),
    ("POST", "/budgets/{budget_id}/reject"): P("budgets.approve", sod=True),
    ("POST", "/forecasts"): P("forecasts.manage"),
    ("PUT", "/forecasts/{version_id}/lines"): P("forecasts.manage"),
    ("POST", "/forecasts/{version_id}/copy"): P("forecasts.manage"),
    ("POST", "/forecasts/{version_id}/submit"): P("forecasts.manage"),
    ("POST", "/forecasts/{version_id}/approve"): P("forecasts.approve", sod=True),
    ("POST", "/forecasts/{version_id}/reject"): P("forecasts.approve", sod=True),
    ("POST", "/forecast-scenarios"): P("forecasts.manage"),
    ("PUT", "/forecast-scenarios/{scenario_id}/assumptions"): P("forecasts.manage"),
    ("POST", "/forecast-scenarios/{scenario_id}/create-version"): P("forecasts.manage"),
    # Day 9: close, controls, evidence, findings, compliance, backups
    ("POST", "/period-close/attempts"): P("periods.close"),
    ("POST", "/periods/{period_id}/reopen"): P("periods.reopen", sod=True),
    ("POST", "/control-tests"): P("controls.test"),
    ("PUT", "/control-tests/{test_id}"): P("controls.test"),
    ("POST", "/control-tests/{test_id}/evidence"): P("controls.test"),
    ("POST", "/control-tests/{test_id}/submit"): P("controls.test"),
    ("POST", "/control-tests/{test_id}/signoff"): P("controls.signoff", sod=True),
    ("POST", "/control-tests/{test_id}/return"): P("controls.signoff", sod=True),
    ("POST", "/attachments"): P(
        "controls.test",
        "findings.raise",
        "findings.close",
        "findings.respond",
        "compliance.complete",
    ),
    ("POST", "/audit-findings"): P("findings.raise"),
    ("POST", "/audit-findings/{finding_id}/actions"): P("findings.respond"),
    ("POST", "/audit-actions/{action_id}/complete"): P("findings.respond"),
    ("POST", "/audit-findings/{finding_id}/evidence"): P("findings.respond"),
    ("POST", "/audit-findings/{finding_id}/respond"): P("findings.respond"),
    ("POST", "/audit-findings/{finding_id}/remediate"): P("findings.respond"),
    ("POST", "/audit-findings/{finding_id}/close"): P("findings.close", sod=True),
    ("POST", "/compliance-calendar/{item_id}/complete"): P("compliance.complete"),
    ("POST", "/backups"): P("backups.manage"),
    ("POST", "/backups/{backup_id}/verify"): P("backups.manage"),
}

# The Day 9 read routes (declared here too: AC8 judges every Day 9 route).
READ_PERMISSIONS: dict[tuple[str, str], Needs] = {
    ("GET", "/period-close"): P("controls.read"),
    ("GET", "/period-close/attempts/{attempt_id}"): P("controls.read"),
    ("GET", "/controls"): P("controls.read"),
    ("GET", "/controls/{control_id}"): P("controls.read"),
    ("GET", "/control-tests"): P("controls.read"),
    ("GET", "/control-tests/{test_id}"): P("controls.read"),
    ("GET", "/attachments/{attachment_id}"): P(
        "controls.read", "findings.read", "compliance.read", "audit.read"
    ),
    ("GET", "/attachments/{attachment_id}/download"): P(
        "controls.read", "findings.read", "compliance.read", "audit.read"
    ),
    ("GET", "/audit-logs"): P("audit.read"),
    ("GET", "/audit-logs/export"): P("audit.export"),
    ("GET", "/audit-trail"): P("audit.read"),
    ("GET", "/audit-findings"): P("findings.read"),
    ("GET", "/audit-findings/{finding_id}"): P("findings.read"),
    ("GET", "/compliance-calendar"): P("compliance.read"),
    ("GET", "/access/role-permissions"): P("access.read"),
    ("GET", "/access/users"): P("access.read"),
    ("GET", "/access/sod-conflicts"): P("access.read"),
    ("GET", "/approval-matrix"): P("access.read"),
    ("GET", "/backups"): P("backups.read", "backups.manage"),
}


def sod_routes() -> set[tuple[str, str]]:
    """The approve-type routes: those flagged `sod=True`."""
    return {
        route for route, need in ROUTE_PERMISSIONS.items() if isinstance(need, Needs) and need.sod
    }


def codes_of(need: Needs | str) -> tuple[str, ...]:
    return need.codes if isinstance(need, Needs) else ()
