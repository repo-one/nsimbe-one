"""Supplier invoices, supplier credit notes and payment batches."""

import json
from datetime import date
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.engines import ap as engine
from app.engines.ap.invoices import calculate_credit_note_carrying, match_purchase_order
from app.engines.ap.payments import batch_payments
from app.engines.settlement import resolve_bank_account
from app.models import (
    ChartOfAccount,
    Company,
    Contractor,
    PaymentBatch,
    PaymentBatchLine,
    Project,
    PurchaseOrder,
    Supplier,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierInvoiceLine,
    SupplierPayment,
    Timesheet,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import payables as schemas
from app.schemas.documents import CounterpartyRef, DimensionRef, DocRef, centi_text
from app.services.documents import (
    Users,
    bank_fields,
    changes,
    clean_search,
    fx_direction,
    journal_link,
    like,
    load_row,
    paginate,
    reject_guard,
    require_any,
    require_owner,
    run,
)
from app.services.errors import not_found

DEAD_BATCH = ("rejected", "cancelled")


def counterparty_ref(db: Session, row: Any) -> CounterpartyRef:
    """The supplier or contractor a document belongs to."""
    if row.supplier_id is not None:
        party, kind = db.get(Supplier, row.supplier_id), "supplier"
    else:
        party, kind = db.get(Contractor, row.contractor_id), "contractor"
    return CounterpartyRef(type=kind, id=party.id, code=party.code, name=party.name)


def _dimension(db: Session, model: Any, row_id: int | None) -> DimensionRef | None:
    if row_id is None:
        return None
    row = db.get(model, row_id)
    return DimensionRef(id=row.id, code=row.code, name=row.name)


# --- supplier invoices --------------------------------------------------------------------


def invoice_actions(access: AccessContext, row: SupplierInvoice, balance: dict) -> list[str]:
    held = access.permissions_for(row.company_id)
    is_preparer = row.prepared_by_user_id == access.user.id
    prepare = codes.AP_INVOICES_PREPARE in held
    actions: list[str] = []
    if row.status == "draft" and prepare and is_preparer:
        actions += ["edit", "submit", "cancel"]
    elif row.status == "pending_approval" and codes.AP_INVOICES_APPROVE in held and not is_preparer:
        actions += ["approve", "reject"]
    elif row.status == "rejected" and prepare and is_preparer:
        actions.append("cancel")
    elif (
        row.status == "approved"
        and prepare
        and balance["open_minor"] > 0
        and balance["payment_status"] == "unpaid"
    ):
        actions.append("create_credit_note")
    return actions


def _balance(db: Session, row: SupplierInvoice) -> dict[str, Any]:
    if row.status == "approved":
        return engine.calculate_invoice_balance(db, row.id)
    return {
        "currency_code": row.currency_code,
        "total_minor": row.total_minor,
        "credited_minor": 0,
        "paid_minor": 0,
        "open_minor": row.total_minor,
        "open_carrying_minor": row.functional_total_minor,
        "carrying_amount_minor": row.functional_total_minor,
        "revaluation_adjustment_minor": 0,
        "carrying_rate": row.exchange_rate,
        "last_revaluation": None,
        "payment_status": "unpaid",
    }


def _invoice_summary(
    db: Session, access: AccessContext, users: Users, row: SupplierInvoice
) -> dict[str, Any]:
    balance = _balance(db, row)
    return {
        "id": row.id,
        "company_id": row.company_id,
        "invoice_type": row.invoice_type,
        "supplier_invoice_number": row.supplier_invoice_number,
        "counterparty": counterparty_ref(db, row),
        "invoice_date": row.invoice_date,
        "due_date": row.due_date,
        "currency_code": row.currency_code,
        "exchange_rate": row.exchange_rate,
        "total_minor": row.total_minor,
        "functional_total_minor": row.functional_total_minor,
        "status": row.status,
        "match_status": row.match_status,
        "open_minor": balance["open_minor"],
        "payment_status": balance["payment_status"],
        "journal": journal_link(db, row.journal_id),
        "prepared_by": users.need(row.prepared_by_user_id),
        "approved_by": users.ref(row.approved_by_user_id),
        "allowed_actions": invoice_actions(access, row, balance),
    }


def _match(db: Session, row: SupplierInvoice) -> schemas.Match:
    if row.status in ("draft", "pending_approval"):
        live = match_purchase_order(db, row).as_dict()  # the live position, not the stored one
    elif row.match_detail_json:
        live = json.loads(row.match_detail_json)
    else:
        live = {"status": row.match_status, "lines": []}
    return schemas.Match(
        status=live["status"], lines=[schemas.MatchLine(**line) for line in live["lines"]]
    )


def _invoice_payments(db: Session, invoice: SupplierInvoice) -> list[schemas.InvoicePayment]:
    rows = db.execute(
        select(PaymentBatchLine, SupplierPayment, PaymentBatch)
        .join(SupplierPayment, SupplierPayment.id == PaymentBatchLine.supplier_payment_id)
        .join(PaymentBatch, PaymentBatch.id == SupplierPayment.payment_batch_id)
        .where(
            PaymentBatchLine.supplier_invoice_id == invoice.id,
            PaymentBatch.status.not_in(DEAD_BATCH),
        )
        .order_by(PaymentBatch.payment_date, SupplierPayment.id)
    ).all()
    return [
        schemas.InvoicePayment(
            payment_id=payment.id,
            payment_number=payment.payment_number,
            payment_batch_id=batch.id,
            batch_number=batch.batch_number,
            batch_status=batch.status,
            payment_date=batch.payment_date,
            amount_cleared_minor=line.amount_minor,
            realised_fx_minor=payment.realised_fx_minor,
            journal=journal_link(db, payment.journal_id),
        )
        for line, payment, batch in rows
    ]


def invoice_detail(
    db: Session, access: AccessContext, row: SupplierInvoice
) -> schemas.SupplierInvoice:
    users = Users(db)
    accounts = {a.id: a for a in db.scalars(select(ChartOfAccount))}
    projects = {
        p.id: p for p in db.scalars(select(Project).where(Project.company_id == row.company_id))
    }
    lines = [
        schemas.InvoiceLine(
            id=line.id,
            line_number=line.line_number,
            description=line.description,
            account=DimensionRef(
                id=line.account_id,
                code=accounts[line.account_id].code,
                name=accounts[line.account_id].name,
            ),
            project=DimensionRef(
                id=projects[line.project_id].id,
                code=projects[line.project_id].code,
                name=projects[line.project_id].name,
            )
            if line.project_id
            else None,
            purchase_order_line_id=line.purchase_order_line_id,
            quantity=centi_text(line.quantity_centi),
            quantity_centi=line.quantity_centi,
            unit_price_minor=line.unit_price_minor,
            amount_minor=line.amount_minor,
            functional_amount_minor=line.functional_amount_minor,
        )
        for line in db.scalars(
            select(SupplierInvoiceLine)
            .where(SupplierInvoiceLine.supplier_invoice_id == row.id)
            .order_by(SupplierInvoiceLine.line_number)
        )
    ]
    po = db.get(PurchaseOrder, row.purchase_order_id) if row.purchase_order_id else None
    timesheet = db.get(Timesheet, row.timesheet_id) if row.timesheet_id else None
    duplicate = (
        db.get(SupplierInvoice, row.possible_duplicate_of_id)
        if row.possible_duplicate_of_id
        else None
    )
    notes = db.scalars(
        select(SupplierCreditNote)
        .where(SupplierCreditNote.supplier_invoice_id == row.id)
        .order_by(SupplierCreditNote.id)
    )
    balance = _balance(db, row)
    fields = _invoice_summary(db, access, users, row)
    return schemas.SupplierInvoice(
        **fields,
        description=row.description,
        purchase_order=DocRef(id=po.id, number=po.po_number) if po else None,
        timesheet=DocRef(id=timesheet.id, number=timesheet.timesheet_number) if timesheet else None,
        match=_match(db, row),
        possible_duplicate_of=schemas.PossibleDuplicate(
            id=duplicate.id, number=duplicate.supplier_invoice_number, status=duplicate.status
        )
        if duplicate
        else None,
        lines=lines,
        credit_notes=[
            schemas.InvoiceCreditNote(
                id=n.id,
                credit_note_number=n.credit_note_number,
                credit_note_date=n.credit_note_date,
                amount_minor=n.amount_minor,
                status=n.status,
            )
            for n in notes
        ],
        payments=_invoice_payments(db, row),
        balance=schemas.InvoiceBalance(
            currency_code=balance["currency_code"],
            total_minor=balance["total_minor"],
            credited_minor=balance["credited_minor"],
            paid_minor=balance["paid_minor"],
            open_minor=balance["open_minor"],
            open_carrying_minor=balance["open_carrying_minor"],
            carrying_amount_minor=balance["carrying_amount_minor"],
            revaluation_adjustment_minor=balance["revaluation_adjustment_minor"],
            carrying_rate=balance["carrying_rate"],
            last_revaluation=balance["last_revaluation"],
            payment_status=balance["payment_status"],
        ),
        prepared_at=row.prepared_at,
        submitted_at=row.submitted_at,
        approved_at=row.approved_at,
        rejected_by=users.ref(row.rejected_by_user_id),
        rejected_at=row.rejected_at,
        rejection_reason=row.rejection_reason,
        cancelled_at=row.cancelled_at,
    )


def _party_search(model_column: Any, search: str):
    """counterparty_code matches directly or through the supplier / contractor name."""
    return or_(
        like(model_column, search),
        model_column.in_(select(Supplier.code).where(like(Supplier.name, search))),
        model_column.in_(select(Contractor.code).where(like(Contractor.name, search))),
    )


def list_invoices(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    search: str | None,
    counterparty_code: str | None,
    limit: int,
    offset: int,
) -> schemas.SupplierInvoicePage:
    require_any(access, company_id, codes.AP_READ)
    search = clean_search(search)
    stmt = select(SupplierInvoice).where(SupplierInvoice.company_id == company_id)
    if status is not None:
        stmt = stmt.where(SupplierInvoice.status == status)
    if counterparty_code is not None:
        stmt = stmt.where(SupplierInvoice.counterparty_code == counterparty_code)
    if search:
        stmt = stmt.where(
            or_(
                like(SupplierInvoice.supplier_invoice_number, search),
                _party_search(SupplierInvoice.counterparty_code, search),
            )
        )
    rows, total = paginate(
        db, stmt, [SupplierInvoice.invoice_date.desc(), SupplierInvoice.id.desc()], limit, offset
    )
    users = Users(db)
    return schemas.SupplierInvoicePage(
        items=[
            schemas.SupplierInvoiceSummary(**_invoice_summary(db, access, users, r)) for r in rows
        ],
        total=total,
    )


def get_invoice(db: Session, access: AccessContext, invoice_id: int) -> schemas.SupplierInvoice:
    return invoice_detail(
        db, access, load_row(db, access, SupplierInvoice, invoice_id, codes.AP_READ)
    )


def create_invoice(
    db: Session, access: AccessContext, body: schemas.SupplierInvoiceCreate
) -> schemas.SupplierInvoice:
    require_any(access, body.company_id, codes.AP_INVOICES_PREPARE)
    data = {**body.model_dump(exclude_none=True), "invoice_type": "standard"}
    row = run(db, lambda: engine.create_invoice_draft(db, access.user.id, data))
    return invoice_detail(db, access, row)


def update_invoice(
    db: Session, access: AccessContext, invoice_id: int, body: schemas.SupplierInvoiceUpdate
) -> schemas.SupplierInvoice:
    row = load_row(db, access, SupplierInvoice, invoice_id, codes.AP_INVOICES_PREPARE)
    require_owner(access, row.prepared_by_user_id)
    data = changes(body, nullable=("due_date", "description", "purchase_order_id"))
    run(db, lambda: engine.update_invoice_draft(db, access.user.id, row.id, data))
    return invoice_detail(db, access, row)


def invoice_step(
    db: Session, access: AccessContext, invoice_id: int, step: str, reason: str | None = None
) -> schemas.SupplierInvoice:
    """submit / cancel (preparer), approve / reject (approver, never the preparer)."""
    approving = step in ("approve", "reject")
    row = load_row(
        db,
        access,
        SupplierInvoice,
        invoice_id,
        codes.AP_INVOICES_APPROVE if approving else codes.AP_INVOICES_PREPARE,
    )
    if not approving:
        require_owner(access, row.prepared_by_user_id)
    if step == "reject":
        reject_guard(access, row, row.prepared_by_user_id, "pending_approval")
    actions = {
        "submit": lambda: engine.submit_invoice(db, access.user.id, row.id),
        "approve": lambda: engine.approve_invoice(db, access.user.id, row.id),
        "reject": lambda: engine.reject_invoice(db, access.user.id, row.id, reason),
        "cancel": lambda: engine.cancel_invoice(db, access.user.id, row.id),
    }
    run(db, actions[step])
    return invoice_detail(db, access, row)


# --- credit notes -------------------------------------------------------------------------


def credit_note_actions(access: AccessContext, row: SupplierCreditNote) -> list[str]:
    held = access.permissions_for(row.company_id)
    is_preparer = row.prepared_by_user_id == access.user.id
    if row.status == "draft" and codes.AP_INVOICES_PREPARE in held and is_preparer:
        return ["edit", "submit"]
    if row.status == "pending_approval" and codes.AP_INVOICES_APPROVE in held and not is_preparer:
        return ["approve", "reject"]
    return []


def _note_summary(
    db: Session, access: AccessContext, users: Users, row: SupplierCreditNote
) -> dict[str, Any]:
    invoice = db.get(SupplierInvoice, row.supplier_invoice_id)
    return {
        "id": row.id,
        "company_id": row.company_id,
        "credit_note_number": row.credit_note_number,
        "counterparty": counterparty_ref(db, row),
        "supplier_invoice": DocRef(id=invoice.id, number=invoice.supplier_invoice_number),
        "credit_note_date": row.credit_note_date,
        "currency_code": row.currency_code,
        "exchange_rate": row.exchange_rate,
        "amount_minor": row.amount_minor,
        "functional_amount_minor": row.functional_amount_minor,
        "status": row.status,
        "journal": journal_link(db, row.journal_id),
        "prepared_by": users.need(row.prepared_by_user_id),
        "approved_by": users.ref(row.approved_by_user_id),
        "allowed_actions": credit_note_actions(access, row),
    }


def _note_detail(
    db: Session, access: AccessContext, row: SupplierCreditNote
) -> schemas.SupplierCreditNote:
    users = Users(db)
    return schemas.SupplierCreditNote(
        **_note_summary(db, access, users, row),
        account=_dimension(db, ChartOfAccount, row.account_id),
        project=_dimension(db, Project, row.project_id),
        reason=row.reason,
        prepared_at=row.prepared_at,
        submitted_at=row.submitted_at,
        approved_at=row.approved_at,
        rejected_by=users.ref(row.rejected_by_user_id),
        rejected_at=row.rejected_at,
        rejection_reason=row.rejection_reason,
    )


def list_credit_notes(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    search: str | None,
    limit: int,
    offset: int,
) -> schemas.SupplierCreditNotePage:
    require_any(access, company_id, codes.AP_READ)
    search = clean_search(search)
    stmt = select(SupplierCreditNote).where(SupplierCreditNote.company_id == company_id)
    if status is not None:
        stmt = stmt.where(SupplierCreditNote.status == status)
    if search:
        stmt = stmt.where(
            or_(
                like(SupplierCreditNote.credit_note_number, search),
                _party_search(SupplierCreditNote.counterparty_code, search),
            )
        )
    rows, total = paginate(
        db,
        stmt,
        [SupplierCreditNote.credit_note_date.desc(), SupplierCreditNote.id.desc()],
        limit,
        offset,
    )
    users = Users(db)
    return schemas.SupplierCreditNotePage(
        items=[
            schemas.SupplierCreditNoteSummary(**_note_summary(db, access, users, r)) for r in rows
        ],
        total=total,
    )


def get_credit_note(db: Session, access: AccessContext, note_id: int) -> schemas.SupplierCreditNote:
    return _note_detail(
        db, access, load_row(db, access, SupplierCreditNote, note_id, codes.AP_READ)
    )


def create_credit_note(
    db: Session, access: AccessContext, body: schemas.CreditNoteCreate
) -> schemas.SupplierCreditNote:
    invoice = db.get(SupplierInvoice, body.supplier_invoice_id)
    if invoice is None:
        raise not_found()
    require_any(access, invoice.company_id, codes.AP_INVOICES_PREPARE)
    data = body.model_dump(exclude_none=True)
    row = run(db, lambda: engine.create_credit_note_draft(db, access.user.id, data))
    return _note_detail(db, access, row)


def update_credit_note(
    db: Session, access: AccessContext, note_id: int, body: schemas.CreditNoteUpdate
) -> schemas.SupplierCreditNote:
    row = load_row(db, access, SupplierCreditNote, note_id, codes.AP_INVOICES_PREPARE)
    require_owner(access, row.prepared_by_user_id)
    data = changes(body)
    run(db, lambda: engine.update_credit_note_draft(db, access.user.id, row.id, data))
    return _note_detail(db, access, row)


def credit_note_step(
    db: Session, access: AccessContext, note_id: int, step: str, reason: str | None = None
) -> schemas.SupplierCreditNote:
    approving = step in ("approve", "reject")
    row = load_row(
        db,
        access,
        SupplierCreditNote,
        note_id,
        codes.AP_INVOICES_APPROVE if approving else codes.AP_INVOICES_PREPARE,
    )
    if not approving:
        require_owner(access, row.prepared_by_user_id)
    if step == "reject":
        reject_guard(access, row, row.prepared_by_user_id, "pending_approval")
    actions = {
        "submit": lambda: engine.submit_credit_note(db, access.user.id, row.id),
        "approve": lambda: engine.approve_credit_note(db, access.user.id, row.id),
        "reject": lambda: engine.reject_credit_note(db, access.user.id, row.id, reason),
    }
    run(db, actions[step])
    return _note_detail(db, access, row)


# --- payment batches ----------------------------------------------------------------------


def batch_actions(access: AccessContext, row: PaymentBatch) -> list[str]:
    held = access.permissions_for(row.company_id)
    me = access.user.id
    is_creator = row.created_by_user_id == me
    creator = codes.AP_PAYMENTS_PREPARE in held and is_creator
    can_decide = codes.AP_PAYMENTS_APPROVE in held and not is_creator
    actions: list[str] = []
    if row.status == "draft" and creator:
        actions += ["submit", "cancel"]
    elif row.status == "pending_approval":
        if can_decide:
            actions += ["approve", "reject"]
        if creator:
            actions.append("cancel")
    elif row.status == "approved":
        if codes.AP_PAYMENTS_RELEASE in held and me not in (
            row.created_by_user_id,
            row.approved_by_user_id,
        ):
            actions.append("release")
        if can_decide:
            actions.append("reject")
        if creator:
            actions.append("cancel")
    return actions


def _batch_summary(
    db: Session, access: AccessContext, users: Users, row: PaymentBatch
) -> dict[str, Any]:
    return {
        "id": row.id,
        "company_id": row.company_id,
        "batch_number": row.batch_number,
        "payment_date": row.payment_date,
        **bank_fields(db, row.bank_account_id),
        "currency_code": row.currency_code,
        "status": row.status,
        "payment_count": row.payment_count,
        "total_functional_minor": row.total_functional_minor,
        "created_by": users.need(row.created_by_user_id),
        "approved_by": users.ref(row.approved_by_user_id),
        "released_by": users.ref(row.released_by_user_id),
        "allowed_actions": batch_actions(access, row),
    }


def _payment_documents(
    db: Session, payment: SupplierPayment, as_of: date
) -> list[schemas.PaymentDocument]:
    """The documents of a payment; `carrying_rate` is the rate their carrying amount clears at on
    the payment date (the latest posted revaluation's closing rate, else the document rate)."""
    documents = []
    for line in db.scalars(
        select(PaymentBatchLine)
        .where(PaymentBatchLine.supplier_payment_id == payment.id)
        .order_by(PaymentBatchLine.id)
    ):
        if line.supplier_invoice_id is not None:
            invoice = db.get(SupplierInvoice, line.supplier_invoice_id)
            documents.append(
                schemas.PaymentDocument(
                    kind="invoice",
                    id=invoice.id,
                    number=invoice.supplier_invoice_number,
                    document_date=invoice.invoice_date,
                    due_date=invoice.due_date,
                    exchange_rate=invoice.exchange_rate,
                    carrying_rate=engine.calculate_invoice_balance(db, invoice.id, as_of)[
                        "carrying_rate"
                    ],
                    amount_minor=line.amount_minor,
                    carrying_minor=line.carrying_minor,
                )
            )
        else:
            note = db.get(SupplierCreditNote, line.supplier_credit_note_id)
            documents.append(
                schemas.PaymentDocument(
                    kind="credit_note",
                    id=note.id,
                    number=note.credit_note_number,
                    document_date=note.credit_note_date,
                    due_date=None,
                    exchange_rate=note.exchange_rate,
                    carrying_rate=calculate_credit_note_carrying(db, note.id, as_of)[
                        "carrying_rate"
                    ],
                    amount_minor=line.amount_minor,
                    carrying_minor=line.carrying_minor,
                )
            )
    return documents


def batch_detail(db: Session, access: AccessContext, row: PaymentBatch) -> schemas.PaymentBatch:
    users = Users(db)
    payments = [
        schemas.BatchPayment(
            id=p.id,
            payment_number=p.payment_number,
            counterparty=counterparty_ref(db, p),
            currency_code=p.currency_code,
            amount_minor=p.amount_minor,
            payment_rate=p.payment_rate,
            functional_paid_minor=p.functional_paid_minor,
            carrying_amount_minor=p.carrying_amount_minor,
            realised_fx_minor=p.realised_fx_minor,
            realised_fx_direction=fx_direction(p.realised_fx_minor),
            journal=journal_link(db, p.journal_id),
            documents=_payment_documents(db, p, row.payment_date),
        )
        for p in batch_payments(db, row.id)
    ]
    return schemas.PaymentBatch(
        **_batch_summary(db, access, users, row),
        payments=payments,
        total_realised_fx_minor=sum(p.realised_fx_minor for p in payments),
        created_at=row.created_at,
        submitted_at=row.submitted_at,
        approved_at=row.approved_at,
        released_at=row.released_at,
        rejected_by=users.ref(row.rejected_by_user_id),
        rejected_at=row.rejected_at,
        rejection_reason=row.rejection_reason,
        cancelled_at=row.cancelled_at,
    )


def list_batches(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    search: str | None,
    limit: int,
    offset: int,
) -> schemas.PaymentBatchPage:
    require_any(access, company_id, codes.AP_READ)
    search = clean_search(search)
    stmt = select(PaymentBatch).where(PaymentBatch.company_id == company_id)
    if status is not None:
        stmt = stmt.where(PaymentBatch.status == status)
    if search:
        stmt = stmt.where(
            or_(
                like(PaymentBatch.batch_number, search),
                PaymentBatch.id.in_(
                    select(SupplierPayment.payment_batch_id).where(
                        or_(
                            like(SupplierPayment.payment_number, search),
                            _party_search(SupplierPayment.counterparty_code, search),
                        )
                    )
                ),
            )
        )
    rows, total = paginate(
        db, stmt, [PaymentBatch.payment_date.desc(), PaymentBatch.id.desc()], limit, offset
    )
    users = Users(db)
    return schemas.PaymentBatchPage(
        items=[schemas.PaymentBatchSummary(**_batch_summary(db, access, users, r)) for r in rows],
        total=total,
    )


def get_batch(db: Session, access: AccessContext, batch_id: int) -> schemas.PaymentBatch:
    return batch_detail(db, access, load_row(db, access, PaymentBatch, batch_id, codes.AP_READ))


def proposal(
    db: Session, access: AccessContext, company_id: int, payment_date: date, due_by: date
) -> schemas.PaymentProposal:
    require_any(access, company_id, codes.AP_PAYMENTS_PREPARE)
    result = run(db, lambda: engine.prepare_payment_batch(db, company_id, payment_date, due_by))
    company = db.get(Company, company_id)

    def documents(kind: str, rows: list[dict[str, Any]]) -> list[schemas.PaymentDocument]:
        return [schemas.PaymentDocument(kind=kind, **row) for row in rows]

    return schemas.PaymentProposal(
        company_id=company_id,
        payment_date=result["payment_date"],
        due_by=result["due_by"],
        functional_currency=company.functional_currency_code,
        payments=[
            schemas.ProposedPayment(
                **{k: v for k, v in p.items() if k not in ("invoices", "credit_notes")},
                realised_fx_direction=fx_direction(p["realised_fx_minor"]),
                invoices=documents("invoice", p["invoices"]),
                credit_notes=documents("credit_note", p["credit_notes"]),
            )
            for p in result["payments"]
        ],
        total_functional_minor=result["total_functional_minor"],
        total_realised_fx_minor=result["total_realised_fx_minor"],
    )


def create_batch(
    db: Session, access: AccessContext, body: schemas.PaymentBatchCreate
) -> schemas.PaymentBatch:
    require_any(access, body.company_id, codes.AP_PAYMENTS_PREPARE)
    payments = [p.model_dump(exclude_none=True) for p in body.payments]

    def create():
        bank: int | str | None = body.bank_account_id
        if bank is None:
            bank = body.bank_account_code  # the Day 3 GL code, or None for the default account
        elif body.bank_account_code is not None:  # both given: they must name the same account
            company = db.get(Company, body.company_id)
            if company is not None:
                resolve_bank_account(db, company, body.bank_account_id, body.bank_account_code)
        return engine.create_payment_batch(
            db,
            access.user.id,
            body.company_id,
            body.payment_date,
            bank,
            payments,
            body.number,
        )

    row = run(db, create)
    return batch_detail(db, access, row)


_BATCH_PERMISSION = {
    "submit": codes.AP_PAYMENTS_PREPARE,
    "cancel": codes.AP_PAYMENTS_PREPARE,
    "approve": codes.AP_PAYMENTS_APPROVE,
    "reject": codes.AP_PAYMENTS_APPROVE,
    "release": codes.AP_PAYMENTS_RELEASE,
}


def batch_step(
    db: Session, access: AccessContext, batch_id: int, step: str, reason: str | None = None
) -> schemas.PaymentBatch:
    """submit / cancel (creator), approve / reject (never the creator), release (neither the
    creator nor the approver). Release is all-or-nothing: any error rolls every journal back."""
    row = load_row(db, access, PaymentBatch, batch_id, _BATCH_PERMISSION[step])
    if step in ("submit", "cancel"):
        require_owner(access, row.created_by_user_id)
    if step == "reject":
        for pending in ("pending_approval", "approved"):
            reject_guard(access, row, row.created_by_user_id, pending)
    actions = {
        "submit": lambda: engine.submit_payment_batch(db, access.user.id, row.id),
        "approve": lambda: engine.approve_payment_batch(db, access.user.id, row.id),
        "reject": lambda: engine.reject_payment_batch(db, access.user.id, row.id, reason),
        "release": lambda: engine.release_payment_batch(db, access.user.id, row.id),
        "cancel": lambda: engine.cancel_payment_batch(db, access.user.id, row.id),
    }
    run(db, actions[step])
    return batch_detail(db, access, row)
