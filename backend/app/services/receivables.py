"""Customer invoices, customer receipts and debtor ageing."""

from dataclasses import asdict
from datetime import date
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.engines import ar as engine
from app.engines.ar.balances import BUCKETS, calculate_outstanding_balance
from app.models import (
    ChartOfAccount,
    Customer,
    CustomerInvoice,
    CustomerInvoiceLine,
    CustomerReceipt,
    Project,
    ReceiptAllocation,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import receivables as schemas
from app.schemas.documents import DimensionRef
from app.services.documents import (
    Users,
    bank_fields,
    clean_search,
    fx_direction,
    journal_link,
    like,
    load_row,
    paginate,
    reject_guard,
    require_any,
    require_owner,
    require_unchanged,
    run,
)
from app.services.settings import get_demo_date


def _customer_ref(db: Session, customer_id: int) -> DimensionRef:
    customer = db.get(Customer, customer_id)
    return DimensionRef(id=customer.id, code=customer.code, name=customer.name)


def _customer_search(column: Any, search: str):
    return or_(
        like(column, search),
        column.in_(
            select(Customer.id).where(or_(like(Customer.code, search), like(Customer.name, search)))
        ),
    )


# --- customer invoices --------------------------------------------------------------------


def invoice_actions(access: AccessContext, row: CustomerInvoice) -> list[str]:
    held = access.permissions_for(row.company_id)
    is_preparer = row.prepared_by_user_id == access.user.id
    prepare = codes.AR_INVOICES_PREPARE in held and is_preparer
    if row.status == "draft" and prepare:
        return ["edit", "submit", "cancel"]
    if row.status == "pending_approval":
        if codes.AR_INVOICES_APPROVE in held and not is_preparer:
            return ["approve", "reject"]
        return ["cancel"] if prepare else []
    if row.status == "rejected" and prepare:
        return ["cancel"]
    return []


def _invoice_summary(
    db: Session, access: AccessContext, users: Users, row: CustomerInvoice
) -> dict[str, Any]:
    balance = calculate_outstanding_balance(db, row.id)
    project = db.get(Project, row.project_id) if row.project_id else None
    return {
        "id": row.id,
        "company_id": row.company_id,
        "invoice_number": row.invoice_number,
        "customer": _customer_ref(db, row.customer_id),
        "project": DimensionRef(id=project.id, code=project.code, name=project.name)
        if project
        else None,
        "contract_reference": row.contract_reference,
        "invoice_date": row.invoice_date,
        "due_date": row.due_date,
        "currency_code": row.currency_code,
        "exchange_rate": row.exchange_rate,
        "gross_minor": row.gross_minor,
        "retention_rate": row.retention_rate,
        "retention_minor": row.retention_minor,
        "amount_due_minor": row.amount_due_minor,
        "received_minor": balance.received_minor,
        "outstanding_minor": balance.outstanding_minor,
        "retention_held_minor": balance.retention_held_minor,
        "status": row.status,
        "journal": journal_link(db, row.journal_id),
        "prepared_by": users.need(row.prepared_by_user_id),
        "approved_by": users.ref(row.approved_by_user_id),
        "allowed_actions": invoice_actions(access, row),
    }


def _invoice_detail(
    db: Session, access: AccessContext, row: CustomerInvoice
) -> schemas.CustomerInvoice:
    users = Users(db)
    balance = calculate_outstanding_balance(db, row.id)
    accounts = {a.id: a for a in db.scalars(select(ChartOfAccount))}
    projects = {
        p.id: p for p in db.scalars(select(Project).where(Project.company_id == row.company_id))
    }
    lines = [
        schemas.CustomerInvoiceLine(
            id=line.id,
            line_number=line.line_number,
            description=line.description,
            account=DimensionRef(
                id=line.account_id,
                code=accounts[line.account_id].code,
                name=accounts[line.account_id].name,
            ),
            project=DimensionRef(
                id=line.project_id,
                code=projects[line.project_id].code,
                name=projects[line.project_id].name,
            ),
            amount_minor=line.amount_minor,
            functional_amount_minor=line.functional_amount_minor,
        )
        for line in db.scalars(
            select(CustomerInvoiceLine)
            .where(CustomerInvoiceLine.customer_invoice_id == row.id)
            .order_by(CustomerInvoiceLine.line_number)
        )
    ]
    receipts = [
        schemas.InvoiceReceipt(
            receipt_id=receipt.id,
            receipt_number=receipt.receipt_number,
            receipt_date=receipt.receipt_date,
            amount_minor=allocation.amount_minor,
        )
        for allocation, receipt in db.execute(
            select(ReceiptAllocation, CustomerReceipt)
            .join(CustomerReceipt, CustomerReceipt.id == ReceiptAllocation.customer_receipt_id)
            .where(
                ReceiptAllocation.customer_invoice_id == row.id,
                CustomerReceipt.status == "approved",
            )
            .order_by(CustomerReceipt.receipt_date, CustomerReceipt.id)
        )
    ]
    return schemas.CustomerInvoice(
        **_invoice_summary(db, access, users, row),
        description=row.description,
        functional_gross_minor=row.functional_gross_minor,
        functional_retention_minor=row.functional_retention_minor,
        functional_amount_due_minor=row.functional_amount_due_minor,
        outstanding_functional_minor=balance.outstanding_carrying_minor,
        carrying_amount_minor=balance.carrying_amount_minor,
        revaluation_adjustment_minor=balance.revaluation_adjustment_minor,
        carrying_rate=balance.carrying_rate,
        last_revaluation=balance.last_revaluation.as_dict() if balance.last_revaluation else None,
        lines=lines,
        receipts=receipts,
        prepared_at=row.prepared_at,
        submitted_at=row.submitted_at,
        approved_at=row.approved_at,
        rejected_by=users.ref(row.rejected_by_user_id),
        rejected_at=row.rejected_at,
        rejection_reason=row.rejection_reason,
        cancelled_at=row.cancelled_at,
    )


def list_invoices(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    search: str | None,
    customer_code: str | None,
    limit: int,
    offset: int,
) -> schemas.CustomerInvoicePage:
    require_any(access, company_id, codes.AR_READ)
    search = clean_search(search)
    stmt = select(CustomerInvoice).where(CustomerInvoice.company_id == company_id)
    if status is not None:
        stmt = stmt.where(CustomerInvoice.status == status)
    if customer_code is not None:
        stmt = stmt.where(
            CustomerInvoice.customer_id.in_(
                select(Customer.id).where(Customer.code == customer_code)
            )
        )
    if search:
        stmt = stmt.where(
            or_(
                like(CustomerInvoice.invoice_number, search),
                _customer_search(CustomerInvoice.customer_id, search),
            )
        )
    rows, total = paginate(
        db, stmt, [CustomerInvoice.invoice_date.desc(), CustomerInvoice.id.desc()], limit, offset
    )
    users = Users(db)
    return schemas.CustomerInvoicePage(
        items=[
            schemas.CustomerInvoiceSummary(**_invoice_summary(db, access, users, r)) for r in rows
        ],
        total=total,
    )


def get_invoice(db: Session, access: AccessContext, invoice_id: int) -> schemas.CustomerInvoice:
    return _invoice_detail(
        db, access, load_row(db, access, CustomerInvoice, invoice_id, codes.AR_READ)
    )


def create_invoice(
    db: Session, access: AccessContext, body: schemas.CustomerInvoiceCreate
) -> schemas.CustomerInvoice:
    require_any(access, body.company_id, codes.AR_INVOICES_PREPARE)
    data = body.model_dump(exclude_none=True)
    row = run(db, lambda: engine.create_customer_invoice_draft(db, access.user.id, data))
    return _invoice_detail(db, access, row)


def update_invoice(
    db: Session, access: AccessContext, invoice_id: int, body: schemas.CustomerInvoiceUpdate
) -> schemas.CustomerInvoice:
    row = load_row(db, access, CustomerInvoice, invoice_id, codes.AR_INVOICES_PREPARE)
    require_owner(access, row.prepared_by_user_id)
    require_unchanged(body, row, "company_id")
    data = body.model_dump(exclude_none=True)
    data.pop("company_id", None)
    run(db, lambda: engine.update_customer_invoice_draft(db, access.user.id, row.id, data))
    return _invoice_detail(db, access, row)


def invoice_step(
    db: Session, access: AccessContext, invoice_id: int, step: str, reason: str | None = None
) -> schemas.CustomerInvoice:
    approving = step in ("approve", "reject")
    row = load_row(
        db,
        access,
        CustomerInvoice,
        invoice_id,
        codes.AR_INVOICES_APPROVE if approving else codes.AR_INVOICES_PREPARE,
    )
    if not approving:
        require_owner(access, row.prepared_by_user_id)
    if step == "reject":
        reject_guard(access, row, row.prepared_by_user_id, "pending_approval")
    actions = {
        "submit": lambda: engine.submit_customer_invoice(db, access.user.id, row.id),
        "approve": lambda: engine.approve_customer_invoice(db, access.user.id, row.id),
        "reject": lambda: engine.reject_customer_invoice(db, access.user.id, row.id, reason),
        "cancel": lambda: engine.cancel_customer_invoice(db, access.user.id, row.id),
    }
    run(db, actions[step])
    return _invoice_detail(db, access, row)


# --- receipts -----------------------------------------------------------------------------


def receipt_actions(access: AccessContext, row: CustomerReceipt) -> list[str]:
    held = access.permissions_for(row.company_id)
    is_recorder = row.recorded_by_user_id == access.user.id
    if row.status == "draft" and codes.AR_RECEIPTS_RECORD in held and is_recorder:
        return ["edit", "submit"]
    if row.status == "pending_approval" and codes.AR_RECEIPTS_APPROVE in held and not is_recorder:
        return ["approve", "reject"]
    return []


def _receipt_summary(
    db: Session, access: AccessContext, users: Users, row: CustomerReceipt
) -> dict[str, Any]:
    return {
        "id": row.id,
        "company_id": row.company_id,
        "receipt_number": row.receipt_number,
        "customer": _customer_ref(db, row.customer_id),
        "receipt_date": row.receipt_date,
        "currency_code": row.currency_code,
        "amount_minor": row.amount_minor,
        "payer_reference": row.payer_reference,
        "status": row.status,
        "journal": journal_link(db, row.journal_id),
        "recorded_by": users.need(row.recorded_by_user_id),
        "approved_by": users.ref(row.approved_by_user_id),
        "allowed_actions": receipt_actions(access, row),
    }


def _receipt_detail(
    db: Session, access: AccessContext, row: CustomerReceipt
) -> schemas.CustomerReceipt:
    users = Users(db)
    allocations = [
        schemas.ReceiptAllocation(
            invoice_id=invoice.id,
            invoice_number=invoice.invoice_number,
            amount_minor=allocation.amount_minor,
            carrying_minor=allocation.carrying_minor,
        )
        for allocation, invoice in db.execute(
            select(ReceiptAllocation, CustomerInvoice)
            .join(CustomerInvoice, CustomerInvoice.id == ReceiptAllocation.customer_invoice_id)
            .where(ReceiptAllocation.customer_receipt_id == row.id)
            .order_by(ReceiptAllocation.id)
        )
    ]
    return schemas.CustomerReceipt(
        **_receipt_summary(db, access, users, row),
        **bank_fields(db, row.bank_account_id),
        receipt_rate=row.receipt_rate,
        functional_amount_minor=row.functional_amount_minor,
        carrying_amount_minor=row.carrying_amount_minor,
        realised_fx_minor=row.realised_fx_minor,
        realised_fx_direction=fx_direction(row.realised_fx_minor),
        allocations=allocations,
        recorded_at=row.recorded_at,
        submitted_at=row.submitted_at,
        approved_at=row.approved_at,
        rejected_by=users.ref(row.rejected_by_user_id),
        rejected_at=row.rejected_at,
        rejection_reason=row.rejection_reason,
    )


def list_receipts(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    search: str | None,
    limit: int,
    offset: int,
) -> schemas.CustomerReceiptPage:
    require_any(access, company_id, codes.AR_READ)
    search = clean_search(search)
    stmt = select(CustomerReceipt).where(CustomerReceipt.company_id == company_id)
    if status is not None:
        stmt = stmt.where(CustomerReceipt.status == status)
    if search:
        stmt = stmt.where(
            or_(
                like(CustomerReceipt.receipt_number, search),
                like(CustomerReceipt.payer_reference, search),
                _customer_search(CustomerReceipt.customer_id, search),
            )
        )
    rows, total = paginate(
        db, stmt, [CustomerReceipt.receipt_date.desc(), CustomerReceipt.id.desc()], limit, offset
    )
    users = Users(db)
    return schemas.CustomerReceiptPage(
        items=[
            schemas.CustomerReceiptSummary(**_receipt_summary(db, access, users, r)) for r in rows
        ],
        total=total,
    )


def get_receipt(db: Session, access: AccessContext, receipt_id: int) -> schemas.CustomerReceipt:
    return _receipt_detail(
        db, access, load_row(db, access, CustomerReceipt, receipt_id, codes.AR_READ)
    )


def create_receipt(
    db: Session, access: AccessContext, body: schemas.CustomerReceiptCreate
) -> schemas.CustomerReceipt:
    require_any(access, body.company_id, codes.AR_RECEIPTS_RECORD)
    data = body.model_dump(exclude_none=True)
    row = run(db, lambda: engine.create_receipt_draft(db, access.user.id, data))
    return _receipt_detail(db, access, row)


def update_receipt(
    db: Session, access: AccessContext, receipt_id: int, body: schemas.CustomerReceiptUpdate
) -> schemas.CustomerReceipt:
    row = load_row(db, access, CustomerReceipt, receipt_id, codes.AR_RECEIPTS_RECORD)
    require_owner(access, row.recorded_by_user_id)
    require_unchanged(body, row, "company_id")
    data = body.model_dump(exclude_none=True)
    run(db, lambda: engine.update_receipt_draft(db, access.user.id, row.id, data))
    return _receipt_detail(db, access, row)


def receipt_step(
    db: Session, access: AccessContext, receipt_id: int, step: str, reason: str | None = None
) -> schemas.CustomerReceipt:
    approving = step in ("approve", "reject")
    row = load_row(
        db,
        access,
        CustomerReceipt,
        receipt_id,
        codes.AR_RECEIPTS_APPROVE if approving else codes.AR_RECEIPTS_RECORD,
    )
    if not approving:
        require_owner(access, row.recorded_by_user_id)
    if step == "reject":
        reject_guard(access, row, row.recorded_by_user_id, "pending_approval")
    actions = {
        "submit": lambda: engine.submit_receipt(db, access.user.id, row.id),
        "approve": lambda: engine.approve_receipt(db, access.user.id, row.id),
        "reject": lambda: engine.reject_receipt(db, access.user.id, row.id, reason),
    }
    run(db, actions[step])
    return _receipt_detail(db, access, row)


# --- debtor ageing ------------------------------------------------------------------------


def debtor_ageing(
    db: Session, access: AccessContext, company_id: int, as_at: date | None
) -> schemas.DebtorAgeing:
    require_any(access, company_id, codes.AR_READ)
    result = run(
        db,
        lambda: engine.calculate_debtor_ageing(db, company_id, as_at or get_demo_date(db)),
    )
    return schemas.DebtorAgeing(
        company_id=result.company_id,
        as_at=result.as_at,
        functional_currency=result.functional_currency,
        buckets=list(BUCKETS),
        customers=[schemas.AgeingCustomer(**asdict(c)) for c in result.customers],
        bucket_totals_functional_minor=result.bucket_totals_functional_minor,
        outstanding_functional_minor=result.outstanding_functional_minor,
        retention_held_functional_minor=result.retention_held_functional_minor,
        retention_note="Not aged: retention held until the certificate.",
    )
