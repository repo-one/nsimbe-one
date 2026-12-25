"""Supplier invoices, supplier credit notes and payment batches."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, RowId, Search
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import payables as schemas
from app.schemas.documents import RejectBody
from app.schemas.gl import MAX_DATE, MIN_DATE
from app.services import payables as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
DocStatus = Literal["draft", "pending_approval", "approved", "rejected", "cancelled"]
InvoiceStatusQuery = Annotated[DocStatus | None, Query()]
BatchStatusQuery = Annotated[
    Literal["draft", "pending_approval", "approved", "released", "rejected", "cancelled"] | None,
    Query(),
]
RequiredDate = Annotated[date, Query(ge=MIN_DATE, le=MAX_DATE)]
CounterpartyQuery = Annotated[str | None, Query(pattern=r"^(SUP|CON)-[A-Z]{2}-[A-Z0-9]{2,12}$")]

# --- supplier invoices --------------------------------------------------------------------


@router.get(
    "/supplier-invoices",
    response_model=schemas.SupplierInvoicePage,
    tags=["supplier-invoices"],
    summary="List supplier invoices",
    description="Invoices (including self-bills) of one company, newest invoice date first. "
    "Needs `ap.read`. `search` matches the invoice number, supplier or contractor code or name.",
    responses=PROTECTED,
)
def list_invoices(
    company_id: CompanyId,
    status: InvoiceStatusQuery = None,
    search: Search = None,
    counterparty_code: CounterpartyQuery = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_invoices(
        db, access, company_id, status, search, counterparty_code, limit, offset
    )


@router.get(
    "/supplier-invoices/{invoice_id}",
    response_model=schemas.SupplierInvoice,
    tags=["supplier-invoices"],
    summary="Get a supplier invoice",
    description="Lines, the three-way match result, the duplicate warning, credit notes, "
    "payments, open amount and payment status, and the caller's actions.",
    responses=PROTECTED,
)
def get_invoice(invoice_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_invoice(db, access, invoice_id)


@router.post(
    "/supplier-invoices",
    response_model=schemas.SupplierInvoice,
    status_code=201,
    tags=["supplier-invoices"],
    summary="Create a draft supplier invoice",
    description="Needs `ap.invoices.prepare`. Captured in the supplier's currency at the "
    "synthetic rate for the invoice date (422 `rate_not_found`). The same supplier and number "
    "again is refused (409 `duplicate_invoice`); the same supplier, amount and date is flagged "
    "in `possible_duplicate_of`. Contractors are paid through self-bills only.",
    responses=WRITE,
)
def create_invoice(
    body: schemas.SupplierInvoiceCreate, db: Session = Db, access: AccessContext = Access
):
    return service.create_invoice(db, access, body)


@router.put(
    "/supplier-invoices/{invoice_id}",
    response_model=schemas.SupplierInvoice,
    tags=["supplier-invoices"],
    summary="Update a draft supplier invoice",
    description="Preparer only; the invoice must be a draft. Omitted fields keep their value.",
    responses=WRITE,
)
def update_invoice(
    invoice_id: RowId,
    body: schemas.SupplierInvoiceUpdate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_invoice(db, access, invoice_id, body)


@router.post(
    "/supplier-invoices/{invoice_id}/submit",
    response_model=schemas.SupplierInvoice,
    tags=["supplier-invoices"],
    summary="Submit a supplier invoice for approval",
    description="Preparer only. A quantity or price variance against the purchase order and "
    "goods receipts blocks submission (422 `match_variance` with the per-line detail). The "
    "period must be open (409 `period_not_open`).",
    responses=WRITE,
)
def submit_invoice(invoice_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.invoice_step(db, access, invoice_id, "submit")


@router.post(
    "/supplier-invoices/{invoice_id}/approve",
    response_model=schemas.SupplierInvoice,
    tags=["supplier-invoices"],
    summary="Approve a supplier invoice",
    description="Needs `ap.invoices.approve`, never the preparer (403 "
    "`segregation_of_duties`). Posts the journal through the ledger engine in one transaction.",
    responses=WRITE,
)
def approve_invoice(invoice_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.invoice_step(db, access, invoice_id, "approve")


@router.post(
    "/supplier-invoices/{invoice_id}/reject",
    response_model=schemas.SupplierInvoice,
    tags=["supplier-invoices"],
    summary="Reject a supplier invoice",
    description="Approver only, never the preparer, with a reason.",
    responses=WRITE,
)
def reject_invoice(
    invoice_id: RowId, body: RejectBody, db: Session = Db, access: AccessContext = Access
):
    return service.invoice_step(db, access, invoice_id, "reject", body.reason)


@router.post(
    "/supplier-invoices/{invoice_id}/cancel",
    response_model=schemas.SupplierInvoice,
    tags=["supplier-invoices"],
    summary="Cancel a supplier invoice",
    description="Preparer only; a draft or rejected invoice.",
    responses=WRITE,
)
def cancel_invoice(invoice_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.invoice_step(db, access, invoice_id, "cancel")


# --- credit notes -------------------------------------------------------------------------


@router.get(
    "/supplier-credit-notes",
    response_model=schemas.SupplierCreditNotePage,
    tags=["supplier-credit-notes"],
    summary="List supplier credit notes",
    description="Credit notes of one company (needs `ap.read`), newest first.",
    responses=PROTECTED,
)
def list_credit_notes(
    company_id: CompanyId,
    status: InvoiceStatusQuery = None,
    search: Search = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_credit_notes(db, access, company_id, status, search, limit, offset)


@router.get(
    "/supplier-credit-notes/{note_id}",
    response_model=schemas.SupplierCreditNote,
    tags=["supplier-credit-notes"],
    summary="Get a supplier credit note",
    description="One credit note with its invoice, account, reason and the caller's actions.",
    responses=PROTECTED,
)
def get_credit_note(note_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_credit_note(db, access, note_id)


@router.post(
    "/supplier-credit-notes",
    response_model=schemas.SupplierCreditNote,
    status_code=201,
    tags=["supplier-credit-notes"],
    summary="Create a draft supplier credit note",
    description="Needs `ap.invoices.prepare`. Against one approved invoice, for no more than "
    "its open amount (422 `credit_exceeds_open`).",
    responses=WRITE,
)
def create_credit_note(
    body: schemas.CreditNoteCreate, db: Session = Db, access: AccessContext = Access
):
    return service.create_credit_note(db, access, body)


@router.put(
    "/supplier-credit-notes/{note_id}",
    response_model=schemas.SupplierCreditNote,
    tags=["supplier-credit-notes"],
    summary="Update a draft supplier credit note",
    description="Preparer only; the credit note must be a draft.",
    responses=WRITE,
)
def update_credit_note(
    note_id: RowId,
    body: schemas.CreditNoteUpdate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_credit_note(db, access, note_id, body)


@router.post(
    "/supplier-credit-notes/{note_id}/submit",
    response_model=schemas.SupplierCreditNote,
    tags=["supplier-credit-notes"],
    summary="Submit a supplier credit note for approval",
    description="Preparer only.",
    responses=WRITE,
)
def submit_credit_note(note_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.credit_note_step(db, access, note_id, "submit")


@router.post(
    "/supplier-credit-notes/{note_id}/approve",
    response_model=schemas.SupplierCreditNote,
    tags=["supplier-credit-notes"],
    summary="Approve a supplier credit note",
    description="Needs `ap.invoices.approve`, never the preparer. Posts Dr 2100 / Cr the credit "
    "note account and reduces the invoice's open amount.",
    responses=WRITE,
)
def approve_credit_note(note_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.credit_note_step(db, access, note_id, "approve")


@router.post(
    "/supplier-credit-notes/{note_id}/reject",
    response_model=schemas.SupplierCreditNote,
    tags=["supplier-credit-notes"],
    summary="Reject a supplier credit note",
    description="Approver only, never the preparer, with a reason.",
    responses=WRITE,
)
def reject_credit_note(
    note_id: RowId, body: RejectBody, db: Session = Db, access: AccessContext = Access
):
    return service.credit_note_step(db, access, note_id, "reject", body.reason)


# --- payment batches ----------------------------------------------------------------------


@router.get(
    "/payment-batches/proposal",
    response_model=schemas.PaymentProposal,
    tags=["payment-batches"],
    summary="Propose a payment batch",
    description="Approved, unpaid invoices dated on or before `payment_date` and due on or "
    "before `due_by`, grouped by counterparty with their credit notes, at the payment-date "
    "rate, with the functional amount and the realised FX each payment would produce. Needs "
    "`ap.payments.prepare`. Writes nothing.",
    responses=PROTECTED,
)
def payment_proposal(
    company_id: CompanyId,
    payment_date: RequiredDate,
    due_by: RequiredDate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.proposal(db, access, company_id, payment_date, due_by)


@router.get(
    "/payment-batches",
    response_model=schemas.PaymentBatchPage,
    tags=["payment-batches"],
    summary="List payment batches",
    description="Batches of one company (needs `ap.read`), newest payment date first. `search` "
    "matches the batch number, payment number or counterparty.",
    responses=PROTECTED,
)
def list_batches(
    company_id: CompanyId,
    status: BatchStatusQuery = None,
    search: Search = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_batches(db, access, company_id, status, search, limit, offset)


@router.get(
    "/payment-batches/{batch_id}",
    response_model=schemas.PaymentBatch,
    tags=["payment-batches"],
    summary="Get a payment batch",
    description="Per payment: the documents, rate, functional paid, carrying amount and realised "
    "FX (gain or loss), plus who created, approved and released the batch and when.",
    responses=PROTECTED,
)
def get_batch(batch_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_batch(db, access, batch_id)


@router.post(
    "/payment-batches",
    response_model=schemas.PaymentBatch,
    status_code=201,
    tags=["payment-batches"],
    summary="Create a draft payment batch",
    description="Needs `ap.payments.prepare`. One payment per counterparty, each settling its "
    "documents in full at the payment-date rate. Payment numbers are optional "
    "(`PAY-UK-NNNN`).",
    responses=WRITE,
)
def create_batch(
    body: schemas.PaymentBatchCreate, db: Session = Db, access: AccessContext = Access
):
    return service.create_batch(db, access, body)


@router.post(
    "/payment-batches/{batch_id}/submit",
    response_model=schemas.PaymentBatch,
    tags=["payment-batches"],
    summary="Submit a payment batch for approval",
    description="Creator only.",
    responses=WRITE,
)
def submit_batch(batch_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.batch_step(db, access, batch_id, "submit")


@router.post(
    "/payment-batches/{batch_id}/approve",
    response_model=schemas.PaymentBatch,
    tags=["payment-batches"],
    summary="Approve a payment batch",
    description="Needs `ap.payments.approve`, never the creator (403 `segregation_of_duties`).",
    responses=WRITE,
)
def approve_batch(batch_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.batch_step(db, access, batch_id, "approve")


@router.post(
    "/payment-batches/{batch_id}/reject",
    response_model=schemas.PaymentBatch,
    tags=["payment-batches"],
    summary="Reject a payment batch",
    description="Needs `ap.payments.approve`, never the creator, with a reason.",
    responses=WRITE,
)
def reject_batch(
    batch_id: RowId, body: RejectBody, db: Session = Db, access: AccessContext = Access
):
    return service.batch_step(db, access, batch_id, "reject", body.reason)


@router.post(
    "/payment-batches/{batch_id}/release",
    response_model=schemas.PaymentBatch,
    tags=["payment-batches"],
    summary="Release a payment batch",
    description="Needs `ap.payments.release`; the releaser must be neither the creator nor the "
    "approver (403 `segregation_of_duties`). Posts one payment journal per payment in a single "
    "transaction: any failure releases nothing.",
    responses=WRITE,
)
def release_batch(batch_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.batch_step(db, access, batch_id, "release")


@router.post(
    "/payment-batches/{batch_id}/cancel",
    response_model=schemas.PaymentBatch,
    tags=["payment-batches"],
    summary="Cancel a payment batch",
    description="Creator only, before release.",
    responses=WRITE,
)
def cancel_batch(batch_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.batch_step(db, access, batch_id, "cancel")
