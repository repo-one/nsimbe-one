"""The caller's approval queue: documents awaiting their decision in one company."""

from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.engines.contractors.timesheets import value_of_hours
from app.engines.fx.revaluation import MONTH_NAMES
from app.models import (
    BalanceSheetReconciliation,
    BankAccount,
    BankStatement,
    BankTransaction,
    ChartOfAccount,
    Company,
    Contractor,
    ContractorAssignment,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    Employee,
    ExpenseReimbursementBatch,
    ExpenseReport,
    FinancialPeriod,
    FxRevaluation,
    FxTransaction,
    IntercompanyTransaction,
    JournalHeader,
    PaymentBatch,
    PayrollRun,
    Project,
    ProjectBudget,
    ProjectCost,
    ProjectForecast,
    ProjectForecastLine,
    ProjectRetention,
    ProjectTakeOn,
    ProjectVariation,
    PurchaseOrder,
    PurchaseRequisition,
    ReconciliationAdjustment,
    ReconciliationSession,
    Supplier,
    SupplierCreditNote,
    SupplierInvoice,
    SuspenseItem,
    Timesheet,
    User,
    WorkInProgress,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import approvals as schemas
from app.services.documents import require_company


def _names(db: Session, model: Any) -> dict[int, str]:
    return dict(db.execute(select(model.id, model.name)).all())


def _banking_items(db: Session, held, me: int, company_id: int, add) -> None:
    """Day 4: adjustments, reconciliation sign-offs, suspense clearances, opening-balance journals
    and balance sheet reconciliation reviews awaiting the caller (never their own)."""
    if codes.BANK_RECONCILIATIONS_APPROVE in held:
        chart = {a.id: a for a in db.scalars(select(ChartOfAccount))}
        banks = {
            b.id: b
            for b in db.scalars(select(BankAccount).where(BankAccount.company_id == company_id))
        }
        # One item per reconciliation (several adjustments may be pending at once).
        pending: dict[int, list[ReconciliationAdjustment]] = {}
        for adjustment in db.scalars(
            select(ReconciliationAdjustment)
            .join(
                ReconciliationSession,
                ReconciliationSession.id == ReconciliationAdjustment.session_id,
            )
            .where(
                ReconciliationSession.company_id == company_id,
                ReconciliationSession.status == "in_progress",
                ReconciliationAdjustment.status == "pending_approval",
                ReconciliationAdjustment.prepared_by_user_id != me,
            )
            .order_by(ReconciliationAdjustment.id)
        ):
            pending.setdefault(adjustment.session_id, []).append(adjustment)
        for session_id, adjustments in pending.items():
            rec = db.get(ReconciliationSession, session_id)
            bank = banks[rec.bank_account_id]
            kinds = " and ".join(
                "bank charges" if a.kind == "bank_charges" else "suspense" for a in adjustments
            )
            add(
                "bank_adjustment",
                rec,
                rec.session_number,
                f"{bank.code}: {kinds}",
                sum(a.total_minor for a in adjustments),
                bank.currency_code,
                min(a.prepared_at for a in adjustments),
            )
        for rec in db.scalars(
            select(ReconciliationSession).where(
                ReconciliationSession.company_id == company_id,
                ReconciliationSession.status == "pending_signoff",
                ReconciliationSession.prepared_by_user_id != me,
                ReconciliationSession.submitted_by_user_id != me,
            )
        ):
            bank = banks[rec.bank_account_id]
            statement = db.get(BankStatement, rec.statement_id)
            add(
                "reconciliation_signoff",
                rec,
                rec.session_number,
                f"{bank.code}: {bank.name}",
                statement.closing_balance_minor,
                bank.currency_code,
                rec.submitted_at,
                "sign_off",
            )
        for item in db.scalars(
            select(SuspenseItem).where(
                SuspenseItem.company_id == company_id,
                SuspenseItem.status == "pending_clearance",
                SuspenseItem.clearance_prepared_by_user_id != me,
            )
        ):
            target = chart[item.clearing_account_id]
            txn = db.get(BankTransaction, item.bank_transaction_id)
            add(
                "suspense_clearance",
                item,
                txn.bank_txn_id,
                f"To {target.code} {target.name}",
                abs(item.amount_minor),
                item.currency_code,
                item.clearance_prepared_at,
            )
    if codes.GL_OPENING_BALANCES_APPROVE in held:
        for journal in db.scalars(
            select(JournalHeader).where(
                JournalHeader.company_id == company_id,
                JournalHeader.source == "opening_balance",
                JournalHeader.status == "pending_approval",
                JournalHeader.prepared_by_user_id != me,
            )
        ):
            add(
                "opening_balance_journal",
                journal,
                journal.journal_number or f"Draft D-{journal.id}",
                "Opening balances (take-on)",
                journal.total_debit_minor,
                journal.currency_code,
                journal.submitted_at,
            )
    if codes.GL_ACCOUNT_RECS_REVIEW in held:
        chart = {a.id: a for a in db.scalars(select(ChartOfAccount))}
        for record in db.scalars(
            select(BalanceSheetReconciliation).where(
                BalanceSheetReconciliation.company_id == company_id,
                BalanceSheetReconciliation.status == "prepared",
                BalanceSheetReconciliation.prepared_by_user_id != me,
            )
        ):
            account = chart[record.account_id]
            period = db.get(FinancialPeriod, record.period_id)
            add(
                "bsr_review",
                record,
                f"{account.code} {period.name}",
                account.name,
                record.gl_balance_minor,
                record.currency_code,
                record.prepared_at,
                "review",
                record.period_id,
            )


def _treasury_items(db: Session, access: AccessContext, company_id: int, add) -> None:
    """Day 5: proposed FX revaluations, pending FX transactions and intercompany records awaiting
    the caller (never their own). An intercompany record needs `treasury.intercompany.approve` in
    BOTH companies."""
    held = access.permissions_for(company_id)
    me = access.user.id
    if codes.FX_REVALUATIONS_APPROVE in held:
        company = db.get(Company, company_id)
        for revaluation in db.scalars(
            select(FxRevaluation).where(
                FxRevaluation.company_id == company_id,
                FxRevaluation.status == "proposed",
                FxRevaluation.prepared_by_user_id != me,
            )
        ):
            journal = db.get(JournalHeader, revaluation.journal_id)
            on = revaluation.revaluation_date
            add(
                "fx_revaluation",
                revaluation,
                revaluation.revaluation_number,
                f"{company.code} {MONTH_NAMES[on.month - 1]} {on.year}",
                journal.total_debit_minor,
                company.functional_currency_code,
                revaluation.prepared_at,
            )
    if codes.TREASURY_TRANSACTIONS_APPROVE in held:
        for deal in db.scalars(
            select(FxTransaction).where(
                FxTransaction.company_id == company_id,
                FxTransaction.status == "pending_approval",
                FxTransaction.prepared_by_user_id != me,
            )
        ):
            add(
                "fx_transaction",
                deal,
                deal.transaction_number,
                f"{deal.sell_currency} to {deal.buy_currency}",
                deal.sell_amount_minor,
                deal.sell_currency,
                deal.prepared_at,
            )
    if codes.TREASURY_INTERCOMPANY_APPROVE in held:
        companies = {c.id: c.code for c in db.scalars(select(Company))}
        for record in db.scalars(
            select(IntercompanyTransaction).where(
                IntercompanyTransaction.status == "pending_approval",
                IntercompanyTransaction.prepared_by_user_id != me,
                or_(
                    IntercompanyTransaction.from_company_id == company_id,
                    IntercompanyTransaction.to_company_id == company_id,
                ),
            )
        ):
            if not all(
                codes.TREASURY_INTERCOMPANY_APPROVE in access.permissions_for(c)
                for c in (record.from_company_id, record.to_company_id)
            ):
                continue
            add(
                "intercompany_transaction",
                record,
                record.ic_number,
                f"{companies[record.from_company_id]} to {companies[record.to_company_id]}",
                record.amount_minor,
                record.currency_code,
                record.prepared_at,
            )


def _project_items(db: Session, access: AccessContext, company_id: int, add) -> None:
    """Day 6: pending budgets, take-ons, variations, forecasts, WIP valuations and retention
    releases of the company's projects awaiting the caller (never their own). All need
    `projects.finance.approve`."""
    if codes.PROJECTS_FINANCE_APPROVE not in access.permissions_for(company_id):
        return
    me = access.user.id
    company = db.get(Company, company_id)
    currency = company.functional_currency_code
    projects = {
        p.id: p for p in db.scalars(select(Project).where(Project.company_id == company_id))
    }
    if not projects:
        return

    def mine(model):
        return select(model).where(
            model.project_id.in_(list(projects)),
            model.status == "pending_approval",
            model.prepared_by_user_id != me,
        )

    def put(kind, row, number, amount):
        add(
            kind,
            row,
            number,
            projects[row.project_id].code,
            amount,
            currency,
            row.prepared_at,
            project_id=row.project_id,
        )

    for budget in db.scalars(mine(ProjectBudget)):
        put(
            "project_budget",
            budget,
            f"{projects[budget.project_id].code} original budget",
            budget.total_minor,
        )
    for take_on in db.scalars(mine(ProjectTakeOn)):
        cost = db.scalar(
            select(func.coalesce(func.sum(ProjectCost.amount_minor), 0)).where(
                ProjectCost.take_on_id == take_on.id
            )
        )
        put("project_take_on", take_on, take_on.reference, cost)
    for variation in db.scalars(mine(ProjectVariation)):
        put(
            "project_variation",
            variation,
            variation.variation_number,
            variation.revenue_change_minor or variation.cost_change_minor,
        )
    for forecast in db.scalars(mine(ProjectForecast)):
        total = db.scalar(
            select(func.coalesce(func.sum(ProjectForecastLine.uncommitted_minor), 0)).where(
                ProjectForecastLine.forecast_id == forecast.id
            )
        )
        put(
            "project_forecast",
            forecast,
            f"{projects[forecast.project_id].code} forecast {forecast.forecast_date.isoformat()}",
            total,
        )
    for wip in db.scalars(mine(WorkInProgress)):
        period = db.get(FinancialPeriod, wip.period_id)
        put(
            "work_in_progress",
            wip,
            f"{projects[wip.project_id].code} WIP {period.name}",
            wip.earned_revenue_minor,
        )
    for release in db.scalars(mine(ProjectRetention)):
        put("retention_release", release, release.certificate_number, release.release_minor)


def _workforce_items(db: Session, access: AccessContext, company_id: int, add) -> None:
    """Day 7: payroll runs, expense claims (manager and finance stages), reimbursement batches and
    purchase requisitions awaiting the caller (never their own)."""
    held = access.permissions_for(company_id)
    me = access.user.id
    currency = db.get(Company, company_id).functional_currency_code
    if codes.PAYROLL_APPROVE in held:
        for run in db.scalars(
            select(PayrollRun).where(
                PayrollRun.company_id == company_id,
                PayrollRun.status == "pending_approval",
                PayrollRun.prepared_by_user_id != me,
            )
        ):
            add(
                "payroll_run",
                run,
                run.run_number,
                f"{run.pay_group}: {run.employee_count} employees",
                run.total_employer_cost_minor,
                currency,
                run.submitted_at,
            )
    people = {
        e.id: e for e in db.scalars(select(Employee).where(Employee.company_id == company_id))
    }

    def name(employee_id: int) -> str:
        return f"{people[employee_id].first_name} {people[employee_id].last_name}"

    # Manager stage: the claimant's line manager's user, never the claimant.
    manager = aliased(Employee)
    for claim in db.scalars(
        select(ExpenseReport)
        .join(Employee, Employee.id == ExpenseReport.employee_id)
        .join(manager, manager.id == Employee.line_manager_employee_id)
        .where(
            ExpenseReport.company_id == company_id,
            ExpenseReport.status == "submitted",
            manager.user_id == me,
            ExpenseReport.claimant_user_id.is_distinct_from(me),
        )
    ):
        add(
            "expense_claim",
            claim,
            claim.claim_number,
            name(claim.employee_id),
            claim.total_minor,
            currency,
            claim.submitted_at,
            "manager_approve",
        )
    if codes.EXPENSES_FINANCE_APPROVE in held:
        for claim in db.scalars(
            select(ExpenseReport).where(
                ExpenseReport.company_id == company_id,
                ExpenseReport.status == "manager_approved",
                ExpenseReport.claimant_user_id.is_distinct_from(me),
                ExpenseReport.manager_approved_by_user_id != me,
            )
        ):
            add(
                "expense_claim",
                claim,
                claim.claim_number,
                name(claim.employee_id),
                claim.total_minor,
                currency,
                claim.manager_approved_at,
                "finance_approve",
            )
    if codes.EXPENSES_REIMBURSE_APPROVE in held:
        for batch in db.scalars(
            select(ExpenseReimbursementBatch).where(
                ExpenseReimbursementBatch.company_id == company_id,
                ExpenseReimbursementBatch.status == "pending_approval",
                ExpenseReimbursementBatch.prepared_by_user_id != me,
            )
        ):
            claimants = set(
                db.scalars(
                    select(ExpenseReport.claimant_user_id).where(
                        ExpenseReport.reimbursement_batch_id == batch.id
                    )
                )
            )
            if me in claimants:
                continue
            claims = db.scalar(
                select(func.count()).where(ExpenseReport.reimbursement_batch_id == batch.id)
            )
            add(
                "expense_reimbursement",
                batch,
                batch.batch_number,
                f"{claims} claim{'' if claims == 1 else 's'}",
                batch.total_minor,
                currency,
                batch.prepared_at,
            )
    if codes.PROCUREMENT_REQUISITIONS_APPROVE in held:
        for req in db.scalars(
            select(PurchaseRequisition).where(
                PurchaseRequisition.company_id == company_id,
                PurchaseRequisition.status == "pending_approval",
                PurchaseRequisition.requested_by_user_id != me,
            )
        ):
            add(
                "purchase_requisition",
                req,
                req.requisition_number,
                db.get(User, req.requested_by_user_id).full_name,
                req.total_minor,
                currency,
                req.submitted_at,
            )


def approval_queue(db: Session, access: AccessContext, company_id: int) -> schemas.ApprovalQueue:
    """Documents in `company_id` that the caller may decide now (never their own)."""
    require_company(access, company_id)
    held = access.permissions_for(company_id)
    me = access.user.id
    items: list[schemas.ApprovalItem] = []

    def add(
        kind,
        row,
        number,
        counterparty,
        amount,
        currency,
        submitted,
        action="approve",
        period_id=None,
        project_id=None,
    ):
        items.append(
            schemas.ApprovalItem(
                type=kind,
                id=row.id,
                number=number,
                counterparty=counterparty,
                amount_minor=amount,
                currency_code=currency,
                submitted_at=submitted,
                action=action,
                period_id=period_id,
                project_id=project_id,
            )
        )

    if codes.PO_APPROVE in held:
        suppliers = _names(db, Supplier)
        for po in db.scalars(
            select(PurchaseOrder).where(
                PurchaseOrder.company_id == company_id,
                PurchaseOrder.status == "pending_approval",
                PurchaseOrder.prepared_by_user_id != me,
            )
        ):
            add(
                "purchase_order",
                po,
                po.po_number,
                suppliers[po.supplier_id],
                po.total_minor,
                po.currency_code,
                po.submitted_at,
            )
    if codes.AP_INVOICES_APPROVE in held:
        suppliers, contractors = _names(db, Supplier), _names(db, Contractor)
        for kind, model, number_column, amount_column in (
            ("supplier_invoice", SupplierInvoice, "supplier_invoice_number", "total_minor"),
            ("supplier_credit_note", SupplierCreditNote, "credit_note_number", "amount_minor"),
        ):
            for row in db.scalars(
                select(model).where(
                    model.company_id == company_id,
                    model.status == "pending_approval",
                    model.prepared_by_user_id != me,
                )
            ):
                name = (
                    suppliers[row.supplier_id]
                    if row.supplier_id is not None
                    else contractors[row.contractor_id]
                )
                add(
                    kind,
                    row,
                    getattr(row, number_column),
                    name,
                    getattr(row, amount_column),
                    row.currency_code,
                    row.submitted_at,
                )
    for batch in db.scalars(
        select(PaymentBatch).where(
            PaymentBatch.company_id == company_id,
            PaymentBatch.status.in_(("pending_approval", "approved")),
        )
    ):
        if (
            batch.status == "pending_approval"
            and codes.AP_PAYMENTS_APPROVE in held
            and batch.created_by_user_id != me
        ):
            action, submitted = "approve", batch.submitted_at
        elif (
            batch.status == "approved"
            and codes.AP_PAYMENTS_RELEASE in held
            and me not in (batch.created_by_user_id, batch.approved_by_user_id)
        ):
            action, submitted = "release", batch.approved_at
        else:
            continue
        count = batch.payment_count
        add(
            "payment_batch",
            batch,
            batch.batch_number,
            f"{count} payment{'' if count == 1 else 's'}",
            batch.total_functional_minor,
            batch.currency_code,
            submitted,
            action,
        )
    if codes.TIMESHEETS_APPROVE in held:
        contractors = _names(db, Contractor)
        for sheet, assignment in db.execute(
            select(Timesheet, ContractorAssignment)
            .join(ContractorAssignment, ContractorAssignment.id == Timesheet.assignment_id)
            .where(
                Timesheet.company_id == company_id,
                Timesheet.status == "submitted",
                ContractorAssignment.approver_user_id == me,
                Timesheet.recorded_by_user_id != me,
            )
        ):
            add(
                "timesheet",
                sheet,
                sheet.timesheet_number,
                contractors[assignment.contractor_id],
                value_of_hours(sheet.hours_submitted_centi, assignment.hourly_rate_minor),
                assignment.currency_code,
                sheet.recorded_at,
            )
    if codes.AR_INVOICES_APPROVE in held or codes.AR_RECEIPTS_APPROVE in held:
        customers = _names(db, Customer)
    if codes.AR_INVOICES_APPROVE in held:
        for invoice in db.scalars(
            select(CustomerInvoice).where(
                CustomerInvoice.company_id == company_id,
                CustomerInvoice.status == "pending_approval",
                CustomerInvoice.prepared_by_user_id != me,
            )
        ):
            add(
                "customer_invoice",
                invoice,
                invoice.invoice_number,
                customers[invoice.customer_id],
                invoice.gross_minor,
                invoice.currency_code,
                invoice.submitted_at,
            )
    if codes.AR_RECEIPTS_APPROVE in held:
        for receipt in db.scalars(
            select(CustomerReceipt).where(
                CustomerReceipt.company_id == company_id,
                CustomerReceipt.status == "pending_approval",
                CustomerReceipt.recorded_by_user_id != me,
            )
        ):
            add(
                "customer_receipt",
                receipt,
                receipt.receipt_number,
                customers[receipt.customer_id],
                receipt.amount_minor,
                receipt.currency_code,
                receipt.submitted_at,
            )
    _banking_items(db, held, me, company_id, add)
    _treasury_items(db, access, company_id, add)
    _project_items(db, access, company_id, add)
    _workforce_items(db, access, company_id, add)
    items.sort(key=lambda item: (item.submitted_at or datetime.max, item.type, item.id))
    return schemas.ApprovalQueue(company_id=company_id, items=items, total=len(items))
