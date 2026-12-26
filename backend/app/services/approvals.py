"""The caller's approval queue: documents awaiting their decision in one company."""

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.contractors.timesheets import value_of_hours
from app.models import (
    BalanceSheetReconciliation,
    BankAccount,
    BankStatement,
    BankTransaction,
    ChartOfAccount,
    Contractor,
    ContractorAssignment,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    FinancialPeriod,
    JournalHeader,
    PaymentBatch,
    PurchaseOrder,
    ReconciliationAdjustment,
    ReconciliationSession,
    Supplier,
    SupplierCreditNote,
    SupplierInvoice,
    SuspenseItem,
    Timesheet,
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
    items.sort(key=lambda item: (item.submitted_at or datetime.max, item.type, item.id))
    return schemas.ApprovalQueue(company_id=company_id, items=items, total=len(items))
