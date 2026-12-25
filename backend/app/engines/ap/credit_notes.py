"""Supplier credit notes against one approved invoice."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.ap._common import (
    INVOICE_ACCOUNT_TYPES,
    as_date,
    as_int,
    audit,
    clean_text,
    counterparty_type,
    err,
    load,
    post_journal,
    reason_text,
    require_different_user,
    require_open_period,
    require_status,
    resolve_account,
    resolve_project,
)
from app.engines.ap.invoices import (
    calculate_invoice_balance,
    live_batch_ids_for,
    posted_2100_carrying,
)
from app.engines.fx_rates import convert, rate_for
from app.engines.ledger.subledger import SubledgerLine
from app.engines.numbering import normalise_supplier_invoice_number
from app.models import (
    ChartOfAccount,
    Company,
    Contractor,
    Project,
    Supplier,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierInvoiceLine,
)

DEAD = ("cancelled", "rejected")


def _invoice_for_credit(session: Session, invoice_id: Any) -> SupplierInvoice:
    invoice = session.get(SupplierInvoice, invoice_id) if invoice_id else None
    if invoice is None:
        raise err("not_found", "Supplier invoice not found.", 404)
    if invoice.status != "approved":
        raise err(
            "invalid_status",
            f"A credit note needs an approved invoice; this one is {invoice.status}.",
            409,
        )
    if live_batch_ids_for(session, invoice_id=invoice.id):
        raise err(
            "invoice_in_batch",
            "The invoice is in a live payment batch; reject or cancel the batch first.",
            409,
        )
    return invoice


def _check_amount(session: Session, invoice: SupplierInvoice, amount: int) -> None:
    open_minor = calculate_invoice_balance(session, invoice.id)["open_minor"]
    if amount > open_minor:
        raise err(
            "credit_exceeds_open",
            f"The credit note ({amount}) is more than the open amount of the invoice "
            f"({open_minor}).",
            422,
            open_minor=open_minor,
        )


def _defaults(session: Session, invoice: SupplierInvoice) -> tuple[str, str | None]:
    first = session.scalars(
        select(SupplierInvoiceLine)
        .where(SupplierInvoiceLine.supplier_invoice_id == invoice.id)
        .order_by(SupplierInvoiceLine.line_number)
    ).first()
    account = session.get(ChartOfAccount, first.account_id).code
    project = session.get(Project, first.project_id).code if first.project_id else None
    return account, project


def _resolve(
    session: Session, invoice: SupplierInvoice, data: dict[str, Any], current: dict[str, Any]
) -> dict[str, Any]:
    number = clean_text(
        data.get("credit_note_number", current.get("credit_note_number")), "Credit note number", 40
    )
    normalised = normalise_supplier_invoice_number(number)  # type: ignore[arg-type]
    cn_date = as_date(
        data.get("credit_note_date", current.get("credit_note_date")), "Credit note date"
    )
    if cn_date < invoice.invoice_date:
        raise err("invalid_date", "The credit note date is before the invoice date.")
    amount = as_int(data.get("amount_minor", current.get("amount_minor")), "Credit note amount")
    _check_amount(session, invoice, amount)
    default_account, default_project = _defaults(session, invoice)
    account = resolve_account(
        session,
        data.get("account_code", current.get("account_code", default_account)),
        INVOICE_ACCOUNT_TYPES,
        "Credit note account",
    )
    project = resolve_project(
        session,
        data.get("project_code", current.get("project_code", default_project)),
        invoice.company_id,
    )
    functional_currency = session.get(Company, invoice.company_id).functional_currency_code
    rate = rate_for(session, invoice.currency_code, functional_currency, cn_date)
    return {
        "credit_note_number": number,
        "normalised_number": normalised,
        "credit_note_date": cn_date,
        "amount_minor": amount,
        "functional_amount_minor": convert(amount, rate),
        "exchange_rate": rate,
        "account_id": account.id,
        "project_id": project.id if project else None,
        "reason": clean_text(data.get("reason", current.get("reason")), "Reason", 500),
    }


def _check_duplicate(
    session: Session, invoice: SupplierInvoice, normalised: str, exclude_id: int | None
) -> None:
    query = select(SupplierCreditNote).where(
        SupplierCreditNote.company_id == invoice.company_id,
        SupplierCreditNote.counterparty_code == invoice.counterparty_code,
        SupplierCreditNote.normalised_number == normalised,
    )
    if exclude_id is not None:
        query = query.where(SupplierCreditNote.id != exclude_id)
    found = session.scalars(query).first()
    if found is not None:
        raise err(
            "duplicate_credit_note",
            f"Credit note {found.credit_note_number} from {invoice.counterparty_code} exists.",
            409,
            existing_credit_note_id=found.id,
        )


def create_credit_note_draft(
    session: Session, user_id: int, data: dict[str, Any]
) -> SupplierCreditNote:
    """data: supplier_invoice_id, credit_note_number, credit_note_date, amount_minor, reason,
    account_code? and project_code? (default: the invoice's first line)."""
    invoice = _invoice_for_credit(session, data.get("supplier_invoice_id"))
    fields = _resolve(session, invoice, data, {})
    _check_duplicate(session, invoice, fields["normalised_number"], None)
    note = SupplierCreditNote(
        company_id=invoice.company_id,
        supplier_id=invoice.supplier_id,
        contractor_id=invoice.contractor_id,
        counterparty_code=invoice.counterparty_code,
        supplier_invoice_id=invoice.id,
        currency_code=invoice.currency_code,
        status="draft",
        prepared_by_user_id=user_id,
        **fields,
    )
    session.add(note)
    session.flush()
    audit(
        session,
        user_id,
        note.company_id,
        "supplier_credit_note",
        note.id,
        "created",
        number=note.credit_note_number,
        invoice_id=invoice.id,
        amount_minor=note.amount_minor,
    )
    return note


def update_credit_note_draft(
    session: Session, user_id: int, credit_note_id: int, data: dict[str, Any]
) -> SupplierCreditNote:
    note = load(session, SupplierCreditNote, credit_note_id, "Supplier credit note")
    require_status(note, "credit note", "draft")
    if data.get("supplier_invoice_id") not in (None, note.supplier_invoice_id):
        raise err("immutable_field", "supplier_invoice_id cannot be changed.")
    invoice = _invoice_for_credit(session, note.supplier_invoice_id)
    current = {
        "credit_note_number": note.credit_note_number,
        "credit_note_date": note.credit_note_date,
        "amount_minor": note.amount_minor,
        "reason": note.reason,
        "account_code": session.get(ChartOfAccount, note.account_id).code,
        "project_code": session.get(Project, note.project_id).code if note.project_id else None,
    }
    fields = _resolve(session, invoice, data, current)
    _check_duplicate(session, invoice, fields["normalised_number"], note.id)
    for key, value in fields.items():
        setattr(note, key, value)
    session.flush()
    audit(session, user_id, note.company_id, "supplier_credit_note", note.id, "updated")
    return note


def submit_credit_note(session: Session, user_id: int, credit_note_id: int) -> SupplierCreditNote:
    note = load(session, SupplierCreditNote, credit_note_id, "Supplier credit note")
    require_status(note, "credit note", "draft")
    require_open_period(session, note.company_id, note.credit_note_date)
    invoice = _invoice_for_credit(session, note.supplier_invoice_id)
    _check_amount(session, invoice, note.amount_minor)
    note.status = "pending_approval"
    note.submitted_at = utc_now()
    session.flush()
    audit(session, user_id, note.company_id, "supplier_credit_note", note.id, "submitted")
    return note


def approve_credit_note(session: Session, user_id: int, credit_note_id: int) -> SupplierCreditNote:
    """Approve (approver differs from preparer) and post Dr 2100 / Cr the credit note account."""
    note = load(session, SupplierCreditNote, credit_note_id, "Supplier credit note")
    require_status(note, "credit note", "pending_approval")
    require_different_user(
        user_id,
        note.prepared_by_user_id,
        "The approver must be a different user from the preparer.",
    )
    require_open_period(session, note.company_id, note.credit_note_date)
    invoice = _invoice_for_credit(session, note.supplier_invoice_id)
    _check_amount(session, invoice, note.amount_minor)
    party = (
        session.get(Supplier, note.supplier_id)
        if note.supplier_id
        else session.get(Contractor, note.contractor_id)
    )
    account = session.get(ChartOfAccount, note.account_id)
    project = session.get(Project, note.project_id) if note.project_id else None
    journal = post_journal(
        session,
        company_id=note.company_id,
        source="ap_credit_note",
        source_reference=note.credit_note_number,
        gl_date=note.credit_note_date,
        description=f"Supplier credit note {note.credit_note_number}",
        lines=[
            SubledgerLine(
                account_code="2100",
                side="Dr",
                currency_code=note.currency_code,
                transaction_amount_minor=note.amount_minor,
                exchange_rate=note.exchange_rate,
                description=f"Credit note {note.credit_note_number}",
                counterparty_type=counterparty_type(party),
                counterparty_code=note.counterparty_code,
                reference=note.credit_note_number,
            ),
            SubledgerLine(
                account_code=account.code,
                side="Cr",
                currency_code=note.currency_code,
                transaction_amount_minor=note.amount_minor,
                exchange_rate=note.exchange_rate,
                description=f"Credit note {note.credit_note_number}",
                project_code=project.code if project else None,
            ),
        ],
        prepared_by_user_id=note.prepared_by_user_id,
        approved_by_user_id=user_id,
        posted_by_user_id=user_id,
    )
    note.functional_amount_minor = posted_2100_carrying(session, journal.id, credit=False)
    note.status = "approved"
    note.approved_by_user_id = user_id
    note.approved_at = utc_now()
    note.journal_id = journal.id
    session.flush()
    audit(
        session,
        user_id,
        note.company_id,
        "supplier_credit_note",
        note.id,
        "approved",
        journal_number=journal.journal_number,
    )
    return note


def reject_credit_note(
    session: Session, user_id: int, credit_note_id: int, reason: str
) -> SupplierCreditNote:
    note = load(session, SupplierCreditNote, credit_note_id, "Supplier credit note")
    require_status(note, "credit note", "pending_approval")
    reason = reason_text(reason)
    note.status = "rejected"
    note.rejected_by_user_id = user_id
    note.rejected_at = utc_now()
    note.rejection_reason = reason
    session.flush()
    audit(
        session,
        user_id,
        note.company_id,
        "supplier_credit_note",
        note.id,
        "rejected",
        reason=reason,
    )
    return note
