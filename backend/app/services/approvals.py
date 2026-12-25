"""The caller's approval queue: documents awaiting their decision in one company."""

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.contractors.timesheets import value_of_hours
from app.models import (
    Contractor,
    ContractorAssignment,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    PaymentBatch,
    PurchaseOrder,
    Supplier,
    SupplierCreditNote,
    SupplierInvoice,
    Timesheet,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import approvals as schemas
from app.services.documents import require_company


def _names(db: Session, model: Any) -> dict[int, str]:
    return dict(db.execute(select(model.id, model.name)).all())


def approval_queue(db: Session, access: AccessContext, company_id: int) -> schemas.ApprovalQueue:
    """Documents in `company_id` that the caller may decide now (never their own)."""
    require_company(access, company_id)
    held = access.permissions_for(company_id)
    me = access.user.id
    items: list[schemas.ApprovalItem] = []

    def add(kind, row, number, counterparty, amount, currency, submitted, action="approve"):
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
    items.sort(key=lambda item: (item.submitted_at or datetime.max, item.type, item.id))
    return schemas.ApprovalQueue(company_id=company_id, items=items, total=len(items))
