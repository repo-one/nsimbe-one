"""Payment batches: proposal, allocation, realised FX, create / approve / release.

Settlement model (Day 3): a payment settles every open document of one counterparty in full.
An invoice is cleared at its open amount PLUS the approved credit notes against it, and those
credit notes are cleared in the same payment (Cr 2100 at their own carrying amount), so each
document leaves 2100 at its own carrying amount and the realised FX is measured on the net.
Release posts one journal per payment inside the caller's transaction. It is all-or-nothing as
long as the caller rolls back on error (the engine never commits; the batch only becomes
`released` after every journal posted).
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.ap._common import (
    as_date,
    audit,
    counterparty_type,
    err,
    get_company,
    load,
    party_by_code,
    post_journal,
    reason_text,
    require_different_user,
    require_open_period,
    require_status,
)
from app.engines.ap.invoices import (
    calculate_invoice_balance,
    live_batch_ids_for,
    uncleared_credit_notes,
)
from app.engines.fx_rates import convert, rate_for
from app.engines.ledger.subledger import SubledgerLine
from app.engines.numbering import next_number, validate_number
from app.models import (
    Contractor,
    PaymentBatch,
    PaymentBatchLine,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierPayment,
)
from app.models.payables import BANK_ACCOUNT_CODES

FUNCTIONAL_RATE = "1.0000"


def calculate_realised_fx(carrying_minor: int, settled_functional_minor: int, kind: str) -> int:
    """Realised FX on settlement (CONVENTIONS section 5), positive = gain.

    liability: carrying cleared - functional paid; asset: functional received - carrying cleared.
    """
    if kind == "liability":
        return carrying_minor - settled_functional_minor
    if kind == "asset":
        return settled_functional_minor - carrying_minor
    raise ValueError("kind must be 'liability' or 'asset'")


@dataclass
class PaymentDocument:
    kind: str  # invoice | credit_note
    id: int
    number: str
    document_date: date
    due_date: date | None
    exchange_rate: str
    amount_minor: int  # cleared, transaction currency
    carrying_minor: int  # cleared, functional


@dataclass
class AllocatedPayment:
    company_id: int
    counterparty_code: str
    counterparty_type: str
    supplier_id: int | None
    contractor_id: int | None
    currency_code: str
    functional_currency: str
    payment_date: date
    payment_rate: str
    documents: list[PaymentDocument] = field(default_factory=list)
    amount_minor: int = 0
    carrying_minor: int = 0
    functional_paid_minor: int = 0
    realised_fx_minor: int = 0

    def journal_lines(self, payment_number: str) -> list[SubledgerLine]:
        return _journal_lines(
            payment_number,
            self.counterparty_type,
            self.counterparty_code,
            self.currency_code,
            self.functional_currency,
            self.documents,
            self.functional_paid_minor,
            self.realised_fx_minor,
        )


def _journal_lines(
    payment_number: str,
    party_type: str,
    party_code: str,
    currency: str,
    functional_currency: str,
    documents: list[PaymentDocument],
    functional_paid: int,
    realised_fx: int,
) -> list[SubledgerLine]:
    """Per invoice Dr 2100, per credit note Cr 2100, 7100 (Dr loss / Cr gain), Cr 1010."""
    lines = []
    for kind, side in (("invoice", "Dr"), ("credit_note", "Cr")):
        for doc in documents:
            if doc.kind != kind:
                continue
            converted = convert(doc.amount_minor, doc.exchange_rate)
            lines.append(
                SubledgerLine(
                    account_code="2100",
                    side=side,
                    currency_code=currency,
                    transaction_amount_minor=doc.amount_minor,
                    exchange_rate=doc.exchange_rate,
                    functional_amount_minor=converted,
                    counterparty_type=party_type,
                    counterparty_code=party_code,
                    reference=doc.number,
                )
            )
            difference = doc.carrying_minor - converted
            if difference:
                # The document's carrying amount differs from convert(amount, rate) by a posting
                # residue: clear it exactly, on the side that makes the cleared amount the carrying.
                lines.append(
                    SubledgerLine(
                        account_code="2100",
                        side=side if difference > 0 else ("Cr" if side == "Dr" else "Dr"),
                        currency_code=currency,
                        transaction_amount_minor=0,
                        exchange_rate=doc.exchange_rate,
                        functional_amount_minor=abs(difference),
                        description="Carrying amount adjustment",
                        counterparty_type=party_type,
                        counterparty_code=party_code,
                        reference=doc.number,
                    )
                )
    if realised_fx:
        lines.append(
            SubledgerLine(
                account_code="7100",
                side="Cr" if realised_fx > 0 else "Dr",
                currency_code=functional_currency,
                transaction_amount_minor=abs(realised_fx),
                exchange_rate=FUNCTIONAL_RATE,
                functional_amount_minor=abs(realised_fx),
                description="Realised FX on payment",
            )
        )
    lines.append(
        SubledgerLine(
            account_code="1010",
            side="Cr",
            currency_code=functional_currency,
            transaction_amount_minor=functional_paid,
            exchange_rate=FUNCTIONAL_RATE,
            functional_amount_minor=functional_paid,
            reference=payment_number,
        )
    )
    return lines


def _live_elsewhere(session: Session, exclude_batch_id: int | None, **kwargs: int) -> bool:
    return any(b != exclude_batch_id for b in live_batch_ids_for(session, **kwargs))


def allocate_supplier_payment(
    session: Session,
    company_id: int,
    counterparty_code: str,
    payment_date: date,
    invoice_ids: list[int],
    credit_note_ids: list[int] | None = None,
    *,
    exclude_batch_id: int | None = None,
) -> AllocatedPayment:
    """The payment lines and journal lines for one counterparty settling the given documents in
    full at the payment-date rate. `.journal_lines(payment_number)` gives the journal."""
    credit_note_ids = list(credit_note_ids or [])
    payment_date = as_date(payment_date, "Payment date")
    company = get_company(session, company_id)
    party = party_by_code(session, company.id, counterparty_code)
    if not invoice_ids:
        raise err("invalid_payment", f"The payment to {counterparty_code} has no invoices.")
    if len(set(invoice_ids)) != len(invoice_ids) or len(set(credit_note_ids)) != len(
        credit_note_ids
    ):
        raise err("duplicate_document", "A document appears twice in the payment.")
    invoices = []
    for invoice_id in invoice_ids:
        invoice = load(session, SupplierInvoice, invoice_id, "Supplier invoice")
        if invoice.company_id != company.id or invoice.counterparty_code != party.code:
            raise err(
                "document_party_mismatch",
                f"{invoice.supplier_invoice_number} is not an invoice of {party.code}.",
            )
        if invoice.status != "approved":
            raise err(
                "invalid_status",
                f"{invoice.supplier_invoice_number} is {invoice.status}, not approved.",
                409,
            )
        if invoice.invoice_date > payment_date:
            raise err(
                "payment_before_document",
                f"{invoice.supplier_invoice_number} is dated after the payment date.",
            )
        if _live_elsewhere(session, exclude_batch_id, invoice_id=invoice.id):
            raise err(
                "already_in_batch",
                f"{invoice.supplier_invoice_number} is already in a live payment batch.",
                409,
            )
        invoices.append(invoice)
    notes_by_id: dict[int, SupplierCreditNote] = {}
    for note_id in credit_note_ids:
        note = load(session, SupplierCreditNote, note_id, "Supplier credit note")
        if note.company_id != company.id or note.counterparty_code != party.code:
            raise err(
                "document_party_mismatch",
                f"{note.credit_note_number} is not a credit note of {party.code}.",
            )
        if note.status != "approved":
            raise err(
                "invalid_status", f"{note.credit_note_number} is {note.status}, not approved.", 409
            )
        if note.credit_note_date > payment_date:
            raise err(
                "payment_before_document",
                f"{note.credit_note_number} is dated after the payment date.",
            )
        if note.supplier_invoice_id not in invoice_ids:
            raise err(
                "credit_note_needs_invoice",
                f"{note.credit_note_number} can only be paid together with its invoice.",
            )
        if _live_elsewhere(session, exclude_batch_id, credit_note_id=note.id):
            raise err(
                "already_in_batch",
                f"{note.credit_note_number} is already in a live payment batch.",
                409,
            )
        notes_by_id[note.id] = note
    currencies = {invoice.currency_code for invoice in invoices}
    if len(currencies) != 1:
        raise err("mixed_currency", "One payment settles documents of one currency only.")
    currency = currencies.pop()

    documents: list[PaymentDocument] = []
    credit_documents: list[PaymentDocument] = []
    for invoice in invoices:
        balance = calculate_invoice_balance(session, invoice.id)
        if balance["open_minor"] <= 0:
            raise err(
                "nothing_open",
                f"{invoice.supplier_invoice_number} has no open amount to pay.",
            )
        missing = [
            n.credit_note_number
            for n in uncleared_credit_notes(session, invoice.id)
            if n.id not in notes_by_id
        ]
        if missing:
            raise err(
                "credit_note_required",
                f"{invoice.supplier_invoice_number} has approved credit notes "
                f"({', '.join(missing)}) that must be paid in the same payment.",
                422,
                credit_notes=missing,
            )
        own = [n for n in notes_by_id.values() if n.supplier_invoice_id == invoice.id]
        documents.append(
            PaymentDocument(
                "invoice",
                invoice.id,
                invoice.supplier_invoice_number,
                invoice.invoice_date,
                invoice.due_date,
                invoice.exchange_rate,
                balance["open_minor"] + sum(n.amount_minor for n in own),
                balance["open_carrying_minor"] + sum(n.functional_amount_minor for n in own),
            )
        )
        credit_documents.extend(
            PaymentDocument(
                "credit_note",
                n.id,
                n.credit_note_number,
                n.credit_note_date,
                None,
                n.exchange_rate,
                n.amount_minor,
                n.functional_amount_minor,
            )
            for n in own
        )
    documents.extend(credit_documents)
    net = sum(d.amount_minor for d in documents if d.kind == "invoice") - sum(
        d.amount_minor for d in documents if d.kind == "credit_note"
    )
    carrying = sum(d.carrying_minor for d in documents if d.kind == "invoice") - sum(
        d.carrying_minor for d in documents if d.kind == "credit_note"
    )
    if net <= 0:
        raise err("nothing_open", f"The payment to {party.code} nets to nothing.")
    rate = rate_for(session, currency, company.functional_currency_code, payment_date)
    paid = convert(net, rate)
    return AllocatedPayment(
        company_id=company.id,
        counterparty_code=party.code,
        counterparty_type=counterparty_type(party),
        supplier_id=None if isinstance(party, Contractor) else party.id,
        contractor_id=party.id if isinstance(party, Contractor) else None,
        currency_code=currency,
        functional_currency=company.functional_currency_code,
        payment_date=payment_date,
        payment_rate=rate,
        documents=documents,
        amount_minor=net,
        carrying_minor=carrying,
        functional_paid_minor=paid,
        realised_fx_minor=calculate_realised_fx(carrying, paid, "liability"),
    )


def prepare_payment_batch(
    session: Session, company_id: int, payment_date: date, due_by: date
) -> dict[str, Any]:
    """Proposal: approved invoices with an open amount, not in a live batch, dated on or before the
    payment date and due on or before `due_by`, grouped by counterparty, with their credit notes,
    the payment-date rate, functional amount, carrying amount and the realised FX it would
    produce."""
    company = get_company(session, company_id)
    payment_date = as_date(payment_date, "Payment date")
    due_by = as_date(due_by, "Due by date")
    candidates = session.scalars(
        select(SupplierInvoice)
        .where(
            SupplierInvoice.company_id == company.id,
            SupplierInvoice.status == "approved",
            SupplierInvoice.due_date <= due_by,
            SupplierInvoice.invoice_date <= payment_date,
        )
        .order_by(SupplierInvoice.due_date, SupplierInvoice.id)
    )
    grouped: dict[str, list[int]] = {}
    for invoice in candidates:
        if live_batch_ids_for(session, invoice_id=invoice.id):
            continue
        if calculate_invoice_balance(session, invoice.id)["open_minor"] <= 0:
            continue
        grouped.setdefault(invoice.counterparty_code, []).append(invoice.id)
    payments = []
    for code, invoice_ids in grouped.items():
        note_ids = [
            note.id
            for invoice_id in invoice_ids
            for note in uncleared_credit_notes(session, invoice_id)
            if not live_batch_ids_for(session, credit_note_id=note.id)
            and note.credit_note_date <= payment_date
        ]
        party = party_by_code(session, company.id, code)
        allocation = allocate_supplier_payment(
            session, company.id, code, payment_date, invoice_ids, note_ids
        )
        payments.append(
            {
                "counterparty_code": code,
                "counterparty_type": allocation.counterparty_type,
                "counterparty_name": party.name,
                "currency_code": allocation.currency_code,
                "payment_rate": allocation.payment_rate,
                "amount_minor": allocation.amount_minor,
                "carrying_minor": allocation.carrying_minor,
                "functional_paid_minor": allocation.functional_paid_minor,
                "realised_fx_minor": allocation.realised_fx_minor,
                "invoices": [_doc_dict(d) for d in allocation.documents if d.kind == "invoice"],
                "credit_notes": [
                    _doc_dict(d) for d in allocation.documents if d.kind == "credit_note"
                ],
            }
        )
    return {
        "company_id": company.id,
        "payment_date": payment_date,
        "due_by": due_by,
        "payments": payments,
        "total_functional_minor": sum(p["functional_paid_minor"] for p in payments),
        "total_realised_fx_minor": sum(p["realised_fx_minor"] for p in payments),
    }


def _doc_dict(doc: PaymentDocument) -> dict[str, Any]:
    return {
        "id": doc.id,
        "number": doc.number,
        "document_date": doc.document_date,
        "due_date": doc.due_date,
        "exchange_rate": doc.exchange_rate,
        "amount_minor": doc.amount_minor,
        "carrying_minor": doc.carrying_minor,
    }


_DIGITS = re.compile(r"^(.*?)(\d+)\Z")


def _bump(number: str) -> str:
    match = _DIGITS.match(number)
    prefix, digits = match.group(1), match.group(2)  # type: ignore[union-attr]
    return f"{prefix}{int(digits) + 1:0{len(digits)}d}"


def create_payment_batch(
    session: Session,
    user_id: int,
    company_id: int,
    payment_date: date,
    bank_account_code: str,
    payments: list[dict[str, Any]],
    number: str | None = None,
) -> PaymentBatch:
    """A draft batch. payments: [{counterparty_code, payment_number?, invoice_ids,
    credit_note_ids?}], one per counterparty, each settling its documents in full."""
    company = get_company(session, company_id)
    payment_date = as_date(payment_date, "Payment date")
    if bank_account_code not in BANK_ACCOUNT_CODES:
        raise err("invalid_bank_account", "Payments go through bank account 1010 on Day 3.")
    if not isinstance(payments, list) or not payments:
        raise err("invalid_payment", "A payment batch needs at least one payment.")
    codes = [p.get("counterparty_code") for p in payments]
    if len(set(codes)) != len(codes):
        raise err("duplicate_counterparty", "A batch holds one payment per counterparty.")
    seen: set[int] = set()
    for payment in payments:
        ids = [("i", i) for i in payment.get("invoice_ids", [])] + [
            ("c", c) for c in payment.get("credit_note_ids", [])
        ]
        for item in ids:
            if item in seen:
                raise err("duplicate_document", "A document is in two payments of the batch.")
            seen.add(item)
    reserved: set[str] = set()
    for payment in payments:
        given = payment.get("payment_number")
        if given:
            validate_number(session, company, "supplier_payment", given, payment_date)
            if given in reserved:
                raise err("number_in_use", f"Payment number {given} is used twice.", 409)
            reserved.add(given)
    allocations = [
        allocate_supplier_payment(
            session,
            company.id,
            payment["counterparty_code"],
            payment_date,
            list(payment.get("invoice_ids", [])),
            list(payment.get("credit_note_ids", [])),
        )
        for payment in payments
    ]
    batch_number = (
        validate_number(session, company, "payment_batch", number, payment_date)
        if number
        else next_number(session, company, "payment_batch", payment_date)
    )
    batch = PaymentBatch(
        company_id=company.id,
        batch_number=batch_number,
        payment_date=payment_date,
        bank_account_code=bank_account_code,
        currency_code=company.functional_currency_code,
        status="draft",
        created_by_user_id=user_id,
    )
    session.add(batch)
    session.flush()
    numbers = []
    for payment, allocation in zip(payments, allocations, strict=True):
        pay_number = payment.get("payment_number")
        if not pay_number:
            pay_number = next_number(session, company, "supplier_payment", payment_date)
            while pay_number in reserved:
                pay_number = _bump(pay_number)
            reserved.add(pay_number)
        row = SupplierPayment(
            company_id=company.id,
            payment_batch_id=batch.id,
            payment_number=pay_number,
            supplier_id=allocation.supplier_id,
            contractor_id=allocation.contractor_id,
            counterparty_code=allocation.counterparty_code,
            currency_code=allocation.currency_code,
            amount_minor=allocation.amount_minor,
            payment_rate=allocation.payment_rate,
            functional_paid_minor=allocation.functional_paid_minor,
            carrying_amount_minor=allocation.carrying_minor,
            realised_fx_minor=allocation.realised_fx_minor,
        )
        session.add(row)
        session.flush()
        for doc in allocation.documents:
            session.add(
                PaymentBatchLine(
                    supplier_payment_id=row.id,
                    supplier_invoice_id=doc.id if doc.kind == "invoice" else None,
                    supplier_credit_note_id=doc.id if doc.kind == "credit_note" else None,
                    amount_minor=doc.amount_minor,
                    carrying_minor=doc.carrying_minor,
                )
            )
        session.flush()
        numbers.append(pay_number)
    batch.payment_count = len(allocations)
    batch.total_functional_minor = sum(a.functional_paid_minor for a in allocations)
    session.flush()
    audit(
        session,
        user_id,
        company.id,
        "payment_batch",
        batch.id,
        "created",
        batch_number=batch_number,
        payment_numbers=numbers,
        total_functional_minor=batch.total_functional_minor,
    )
    return batch


def batch_payments(session: Session, batch_id: int) -> list[SupplierPayment]:
    return list(
        session.scalars(
            select(SupplierPayment)
            .where(SupplierPayment.payment_batch_id == batch_id)
            .order_by(SupplierPayment.id)
        )
    )


def submit_payment_batch(session: Session, user_id: int, batch_id: int) -> PaymentBatch:
    batch = load(session, PaymentBatch, batch_id, "Payment batch")
    require_status(batch, "payment batch", "draft")
    require_open_period(session, batch.company_id, batch.payment_date)
    batch.status = "pending_approval"
    batch.submitted_at = utc_now()
    session.flush()
    audit(session, user_id, batch.company_id, "payment_batch", batch.id, "submitted")
    return batch


def approve_payment_batch(session: Session, user_id: int, batch_id: int) -> PaymentBatch:
    batch = load(session, PaymentBatch, batch_id, "Payment batch")
    require_status(batch, "payment batch", "pending_approval")
    require_different_user(
        user_id, batch.created_by_user_id, "The approver must be a different user from the creator."
    )
    batch.status = "approved"
    batch.approved_by_user_id = user_id
    batch.approved_at = utc_now()
    session.flush()
    audit(session, user_id, batch.company_id, "payment_batch", batch.id, "approved")
    return batch


def reject_payment_batch(
    session: Session, user_id: int, batch_id: int, reason: str
) -> PaymentBatch:
    batch = load(session, PaymentBatch, batch_id, "Payment batch")
    require_status(batch, "payment batch", "pending_approval", "approved")
    reason = reason_text(reason)
    batch.status = "rejected"
    batch.rejected_by_user_id = user_id
    batch.rejected_at = utc_now()
    batch.rejection_reason = reason
    session.flush()
    audit(session, user_id, batch.company_id, "payment_batch", batch.id, "rejected", reason=reason)
    return batch


def cancel_payment_batch(session: Session, user_id: int, batch_id: int) -> PaymentBatch:
    batch = load(session, PaymentBatch, batch_id, "Payment batch")
    require_status(batch, "payment batch", "draft", "pending_approval", "approved")
    batch.status = "cancelled"
    batch.cancelled_at = utc_now()
    session.flush()
    audit(session, user_id, batch.company_id, "payment_batch", batch.id, "cancelled")
    return batch


def _stored_documents(session: Session, payment: SupplierPayment) -> list[PaymentDocument]:
    documents = []
    rows = session.scalars(
        select(PaymentBatchLine)
        .where(PaymentBatchLine.supplier_payment_id == payment.id)
        .order_by(PaymentBatchLine.id)
    )
    for row in rows:
        if row.supplier_invoice_id:
            invoice = session.get(SupplierInvoice, row.supplier_invoice_id)
            documents.append(
                PaymentDocument(
                    "invoice",
                    invoice.id,
                    invoice.supplier_invoice_number,
                    invoice.invoice_date,
                    invoice.due_date,
                    invoice.exchange_rate,
                    row.amount_minor,
                    row.carrying_minor,
                )
            )
        else:
            note = session.get(SupplierCreditNote, row.supplier_credit_note_id)
            documents.append(
                PaymentDocument(
                    "credit_note",
                    note.id,
                    note.credit_note_number,
                    note.credit_note_date,
                    None,
                    note.exchange_rate,
                    row.amount_minor,
                    row.carrying_minor,
                )
            )
    return documents


def release_payment_batch(session: Session, user_id: int, batch_id: int) -> PaymentBatch:
    """Release an approved batch (releaser differs from creator and approver): one journal per
    payment, then the batch is `released`. On any error nothing is marked released; the caller
    rolls the transaction back (no journal of the batch survives)."""
    batch = load(session, PaymentBatch, batch_id, "Payment batch")
    require_status(batch, "payment batch", "approved")
    if user_id in (batch.created_by_user_id, batch.approved_by_user_id):
        raise err(
            "segregation_of_duties",
            "The releaser must be a different user from the creator and the approver.",
            403,
        )
    require_open_period(session, batch.company_id, batch.payment_date)
    company = get_company(session, batch.company_id)
    journal_numbers = []
    for payment in batch_payments(session, batch.id):
        party = party_by_code(session, batch.company_id, payment.counterparty_code)
        journal = post_journal(
            session,
            company_id=batch.company_id,
            source="ap_payment",
            source_reference=payment.payment_number,
            gl_date=batch.payment_date,
            description=f"Payment {payment.payment_number}",
            lines=_journal_lines(
                payment.payment_number,
                counterparty_type(party),
                payment.counterparty_code,
                payment.currency_code,
                company.functional_currency_code,
                _stored_documents(session, payment),
                payment.functional_paid_minor,
                payment.realised_fx_minor,
            ),
            prepared_by_user_id=batch.created_by_user_id,
            approved_by_user_id=batch.approved_by_user_id,
            posted_by_user_id=user_id,
        )
        payment.journal_id = journal.id
        session.flush()
        journal_numbers.append(journal.journal_number)
    batch.status = "released"
    batch.released_by_user_id = user_id
    batch.released_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        batch.company_id,
        "payment_batch",
        batch.id,
        "released",
        journal_numbers=journal_numbers,
        total_functional_minor=batch.total_functional_minor,
    )
    return batch
