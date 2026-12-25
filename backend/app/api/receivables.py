"""Customer invoices, customer receipts and debtor ageing."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, OptionalDate, RowId, Search
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import receivables as schemas
from app.schemas.documents import RejectBody
from app.services import receivables as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
InvoiceStatus = Annotated[
    Literal["draft", "pending_approval", "approved", "rejected", "cancelled"] | None, Query()
]
ReceiptStatus = Annotated[
    Literal["draft", "pending_approval", "approved", "rejected"] | None, Query()
]
CustomerQuery = Annotated[str | None, Query(pattern=r"^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$")]


@router.get(
    "/customer-invoices",
    response_model=schemas.CustomerInvoicePage,
    tags=["customer-invoices"],
    summary="List customer invoices",
    description="Invoices of one company (needs `ar.read`), newest invoice date first. `search` "
    "matches the invoice number, customer code or name.",
    responses=PROTECTED,
)
def list_invoices(
    company_id: CompanyId,
    status: InvoiceStatus = None,
    search: Search = None,
    customer_code: CustomerQuery = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_invoices(
        db, access, company_id, status, search, customer_code, limit, offset
    )


@router.get(
    "/customer-invoices/{invoice_id}",
    response_model=schemas.CustomerInvoice,
    tags=["customer-invoices"],
    summary="Get a customer invoice",
    description="Gross, retention held, amount due, received and outstanding, the lines, the "
    "receipts and the caller's actions.",
    responses=PROTECTED,
)
def get_invoice(invoice_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_invoice(db, access, invoice_id)


@router.post(
    "/customer-invoices",
    response_model=schemas.CustomerInvoice,
    status_code=201,
    tags=["customer-invoices"],
    summary="Create a draft customer invoice",
    description="Needs `ar.invoices.prepare`. Retention = HALF_UP(gross x rate / 100); amount "
    "due = gross - retention. An invoice with retention needs a header project.",
    responses=WRITE,
)
def create_invoice(
    body: schemas.CustomerInvoiceCreate, db: Session = Db, access: AccessContext = Access
):
    return service.create_invoice(db, access, body)


@router.put(
    "/customer-invoices/{invoice_id}",
    response_model=schemas.CustomerInvoice,
    tags=["customer-invoices"],
    summary="Replace a draft customer invoice",
    description="Preparer only; the invoice must be a draft. Send the whole content.",
    responses=WRITE,
)
def update_invoice(
    invoice_id: RowId,
    body: schemas.CustomerInvoiceUpdate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_invoice(db, access, invoice_id, body)


@router.post(
    "/customer-invoices/{invoice_id}/submit",
    response_model=schemas.CustomerInvoice,
    tags=["customer-invoices"],
    summary="Submit a customer invoice for approval",
    description="Preparer only; the invoice date must be in an open period.",
    responses=WRITE,
)
def submit_invoice(invoice_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.invoice_step(db, access, invoice_id, "submit")


@router.post(
    "/customer-invoices/{invoice_id}/approve",
    response_model=schemas.CustomerInvoice,
    tags=["customer-invoices"],
    summary="Approve a customer invoice",
    description="Needs `ar.invoices.approve`, never the preparer. Posts Dr 1100 amount due, Dr "
    "1110 retention, Cr 4000 per line.",
    responses=WRITE,
)
def approve_invoice(invoice_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.invoice_step(db, access, invoice_id, "approve")


@router.post(
    "/customer-invoices/{invoice_id}/reject",
    response_model=schemas.CustomerInvoice,
    tags=["customer-invoices"],
    summary="Reject a customer invoice",
    description="Approver only, never the preparer, with a reason.",
    responses=WRITE,
)
def reject_invoice(
    invoice_id: RowId, body: RejectBody, db: Session = Db, access: AccessContext = Access
):
    return service.invoice_step(db, access, invoice_id, "reject", body.reason)


@router.post(
    "/customer-invoices/{invoice_id}/cancel",
    response_model=schemas.CustomerInvoice,
    tags=["customer-invoices"],
    summary="Cancel a customer invoice",
    description="Preparer only; a draft, pending or rejected invoice (an approved one has a "
    "journal and is corrected by a credit note, not built on Day 3).",
    responses=WRITE,
)
def cancel_invoice(invoice_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.invoice_step(db, access, invoice_id, "cancel")


@router.get(
    "/customer-receipts",
    response_model=schemas.CustomerReceiptPage,
    tags=["customer-receipts"],
    summary="List customer receipts",
    description="Receipts of one company (needs `ar.read`), newest first. `search` matches the "
    "receipt number, payer reference, customer code or name.",
    responses=PROTECTED,
)
def list_receipts(
    company_id: CompanyId,
    status: ReceiptStatus = None,
    search: Search = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_receipts(db, access, company_id, status, search, limit, offset)


@router.get(
    "/customer-receipts/{receipt_id}",
    response_model=schemas.CustomerReceipt,
    tags=["customer-receipts"],
    summary="Get a customer receipt",
    description="The receipt with its allocations, rate, carrying amount, realised FX and the "
    "caller's actions.",
    responses=PROTECTED,
)
def get_receipt(receipt_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_receipt(db, access, receipt_id)


@router.post(
    "/customer-receipts",
    response_model=schemas.CustomerReceipt,
    status_code=201,
    tags=["customer-receipts"],
    summary="Record a customer receipt",
    description="Needs `ar.receipts.record`. Allocated in full to open invoices of the "
    "customer; the receipt currency is the invoice currency.",
    responses=WRITE,
)
def create_receipt(
    body: schemas.CustomerReceiptCreate, db: Session = Db, access: AccessContext = Access
):
    return service.create_receipt(db, access, body)


@router.put(
    "/customer-receipts/{receipt_id}",
    response_model=schemas.CustomerReceipt,
    tags=["customer-receipts"],
    summary="Replace a draft customer receipt",
    description="Recorder only; the receipt must be a draft. Send the whole content.",
    responses=WRITE,
)
def update_receipt(
    receipt_id: RowId,
    body: schemas.CustomerReceiptUpdate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_receipt(db, access, receipt_id, body)


@router.post(
    "/customer-receipts/{receipt_id}/submit",
    response_model=schemas.CustomerReceipt,
    tags=["customer-receipts"],
    summary="Submit a customer receipt for approval",
    description="Recorder only.",
    responses=WRITE,
)
def submit_receipt(receipt_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.receipt_step(db, access, receipt_id, "submit")


@router.post(
    "/customer-receipts/{receipt_id}/approve",
    response_model=schemas.CustomerReceipt,
    tags=["customer-receipts"],
    summary="Approve a customer receipt",
    description="Needs `ar.receipts.approve`, never the recorder. Posts the receipt journal, "
    "with realised FX on foreign-currency invoices.",
    responses=WRITE,
)
def approve_receipt(receipt_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.receipt_step(db, access, receipt_id, "approve")


@router.post(
    "/customer-receipts/{receipt_id}/reject",
    response_model=schemas.CustomerReceipt,
    tags=["customer-receipts"],
    summary="Reject a customer receipt",
    description="Approver only, never the recorder, with a reason.",
    responses=WRITE,
)
def reject_receipt(
    receipt_id: RowId, body: RejectBody, db: Session = Db, access: AccessContext = Access
):
    return service.receipt_step(db, access, receipt_id, "reject", body.reason)


@router.get(
    "/debtor-ageing",
    response_model=schemas.DebtorAgeing,
    tags=["customer-invoices"],
    summary="Debtor ageing",
    description="Per customer and invoice as at a date (default: the demo date): not due, 1-30, "
    "31-60, 61-90 and over 90 days past due from the amount due less receipts, with retention "
    "held shown separately and never aged. Needs `ar.read`.",
    responses=PROTECTED,
)
def debtor_ageing(
    company_id: CompanyId,
    as_at: OptionalDate = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.debtor_ageing(db, access, company_id, as_at)
