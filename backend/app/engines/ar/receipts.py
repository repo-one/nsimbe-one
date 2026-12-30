"""Customer receipts: draft with allocations, submit, approve (posts), reject.

Journal at approval (`ar_receipt`, description `Receipt {number}`, GL date = receipt date):

    Dr bank  the receipt's bank account (GL code of `bank_account_id`; reference = receipt number):
             functional-currency bank: the functional amount at the receipt-date rate (rate 1.0000,
             Day 3); foreign-currency bank in the receipt currency: the receipt amount in that
             currency at the receipt-date rate, functional = HALF_UP (K-J2 line 1)
    Cr 1100  per allocation: invoice currency, amount allocated, CARRYING rate, customer,
             reference = invoice number; then, only when the cleared carrying amount differs from
             HALF_UP(amount x carrying rate), a transaction-0 "Carrying amount adjustment" line
    7100     Cr gain / Dr loss in functional currency, only when non-zero

Carrying amount and rate (AC4): carrying = functional amount due - carrying cleared by earlier
receipts + adjustments of posted revaluation lines; the carrying rate is the closing rate of the
invoice's latest posted revaluation, else the invoice rate. A partial receipt (Day 5, K-J2) clears
HALF_UP(amount x carrying rate); a full receipt clears the remaining carrying amount exactly.
Realised FX on an asset (CONVENTIONS s.5): functional received - carrying amount cleared; a
positive figure is a gain. Cash on account is not supported: allocations must add up to the
receipt amount exactly.

Write order (P1 triggers): allocations are written and refreshed while the receipt is a draft; the
`journal_id` is set in the same UPDATE that sets status `approved`.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.access.approval_matrix import require_approval
from app.engines.ar.balances import calculate_outstanding_balance
from app.engines.ar.common import (
    as_date,
    as_int,
    as_text,
    audit,
    err,
    get_company,
    invalid_status,
    require_currency,
    require_open_period,
    require_user,
    segregation,
)
from app.engines.fx.realised import calculate_realised_fx as fx_realised
from app.engines.fx_rates import convert, rate_for
from app.engines.ledger.money import format_rate
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.engines.numbering import next_number, validate_number
from app.engines.settlement import bank_gl_code, require_bank_currency, resolve_bank_account
from app.models import (
    BankAccount,
    Company,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    ReceiptAllocation,
)

FX_ACCOUNT = "7100"
MAX_AMOUNT_MINOR = 10**13
UNIT_RATE = "1.0000"


def calculate_realised_fx(carrying_minor: int, received_minor: int) -> int:
    """Asset rule (CONVENTIONS s.5): functional received - carrying cleared; positive = gain.

    The one formula lives in `engines.fx.realised.calculate_realised_fx` (kind "asset").
    """
    return fx_realised(carrying_minor, received_minor, "asset")


@dataclass
class AllocationLine:
    invoice_id: int
    invoice_number: str
    currency_code: str
    amount_minor: int
    invoice_rate: str
    carrying_minor: int  # functional carrying amount cleared
    outstanding_before_minor: int
    carrying_rate: str = UNIT_RATE  # latest posted revaluation's closing rate, else invoice_rate


@dataclass
class AllocationResult:
    customer_id: int
    currency_code: str
    receipt_date: date
    amount_minor: int
    receipt_rate: str
    functional_amount_minor: int
    carrying_amount_minor: int
    realised_fx_minor: int  # positive = gain
    lines: list[AllocationLine] = field(default_factory=list)


def allocate_receipt(
    session: Session,
    *,
    company_id: int,
    customer_id: int,
    currency_code: str,
    receipt_date: date,
    amount_minor: int,
    allocations: list[Mapping],
) -> AllocationResult:
    """Validate allocations against the invoices' open balances and work out the carrying amount,
    the functional amount received and the realised FX. Writes nothing."""
    company = session.get(Company, company_id)
    customer = session.get(Customer, customer_id)
    if company is None or customer is None or customer.company_id != company_id:
        raise err("not_found", "Customer not found in this company.", 404)
    as_int(amount_minor, "amount_minor", 1, MAX_AMOUNT_MINOR)
    if not isinstance(allocations, list | tuple) or not allocations:
        raise err("allocation_required", "A receipt must be allocated to at least one invoice.")
    functional = company.functional_currency_code
    receipt_rate = format_rate(rate_for(session, currency_code, functional, receipt_date))
    lines: list[AllocationLine] = []
    seen: set[int] = set()
    for number, raw in enumerate(allocations, start=1):
        label = f"Allocation {number}"
        if not isinstance(raw, Mapping):
            raise err("invalid_allocation", f"{label}: must be an object.")
        invoice_id = raw.get("invoice_id")
        amount = as_int(raw.get("amount_minor"), f"{label} amount_minor", 1, MAX_AMOUNT_MINOR)
        invoice = session.get(CustomerInvoice, invoice_id) if isinstance(invoice_id, int) else None
        if (
            invoice is None
            or invoice.company_id != company_id
            or invoice.customer_id != customer.id
        ):
            raise err(
                "unknown_invoice",
                f"{label}: invoice {invoice_id!r} is not an invoice of this customer.",
            )
        if invoice.id in seen:
            raise err("duplicate_allocation", f"{label}: invoice {invoice.invoice_number} twice.")
        seen.add(invoice.id)
        if invoice.status != "approved":
            raise err(
                "invoice_not_approved",
                f"{label}: invoice {invoice.invoice_number} is {invoice.status}, not approved.",
            )
        if invoice.currency_code != currency_code:
            raise err(
                "currency_mismatch",
                f"{label}: invoice {invoice.invoice_number} is in {invoice.currency_code}, "
                f"the receipt is in {currency_code}.",
            )
        if invoice.invoice_date > receipt_date:
            raise err(
                "receipt_before_invoice",
                f"{label}: the receipt date is before invoice {invoice.invoice_number}.",
            )
        # AC4: the carrying amount as at the receipt's GL date (later revaluations are ignored)
        balance = calculate_outstanding_balance(session, invoice.id, carrying_as_at=receipt_date)
        if amount > balance.outstanding_minor:
            raise err(
                "over_allocated",
                f"{label}: {amount} exceeds the {balance.outstanding_minor} outstanding on "
                f"invoice {invoice.invoice_number}.",
                422,
                outstanding_minor=balance.outstanding_minor,
            )
        full = amount == balance.outstanding_minor
        # AC4: a full receipt clears the remaining carrying amount exactly; a partial one clears
        # HALF_UP(amount x carrying rate), never more than what is carried.
        cleared_carrying = (
            balance.outstanding_carrying_minor
            if full
            else min(convert(amount, balance.carrying_rate), balance.outstanding_carrying_minor)
        )
        lines.append(
            AllocationLine(
                invoice_id=invoice.id,
                invoice_number=invoice.invoice_number,
                currency_code=invoice.currency_code,
                amount_minor=amount,
                invoice_rate=invoice.exchange_rate,
                carrying_minor=cleared_carrying,
                outstanding_before_minor=balance.outstanding_minor,
                carrying_rate=balance.carrying_rate,
            )
        )
    allocated = sum(line.amount_minor for line in lines)
    if allocated != amount_minor:
        raise err(
            "allocation_mismatch",
            f"Allocations total {allocated} but the receipt is {amount_minor}; a receipt must be "
            "allocated in full.",
            422,
            allocated_minor=allocated,
            unallocated_minor=amount_minor - allocated,
        )
    received = convert(amount_minor, receipt_rate)
    carrying = sum(line.carrying_minor for line in lines)
    return AllocationResult(
        customer_id=customer.id,
        currency_code=currency_code,
        receipt_date=receipt_date,
        amount_minor=amount_minor,
        receipt_rate=receipt_rate,
        functional_amount_minor=received,
        carrying_amount_minor=carrying,
        realised_fx_minor=calculate_realised_fx(carrying, received),
        lines=lines,
    )


def _load(session: Session, receipt_id: int) -> CustomerReceipt:
    receipt = session.get(CustomerReceipt, receipt_id)
    if receipt is None:
        raise err("not_found", "Receipt not found.", 404)
    return receipt


def _parse(session: Session, company: Company, data: Mapping) -> tuple[Customer, dict]:
    customer_code = data.get("customer_code")
    customer = (
        session.scalars(
            select(Customer).where(
                Customer.code == customer_code, Customer.company_id == company.id
            )
        ).first()
        if isinstance(customer_code, str)
        else None
    )
    if customer is None:
        raise err("unknown_customer", f"Customer {customer_code!r} does not exist in this company.")
    if not customer.is_active:
        raise err("customer_inactive", f"Customer {customer.code} is not active.")
    currency_code = require_currency(session, data.get("currency_code"))
    bank = resolve_bank_account(
        session, company, data.get("bank_account_id"), data.get("bank_account_code")
    )
    require_bank_currency(bank, company, currency_code)
    fields = {
        "receipt_date": as_date(data.get("receipt_date"), "receipt_date"),
        "amount_minor": as_int(data.get("amount_minor"), "amount_minor", 1, MAX_AMOUNT_MINOR),
        "currency_code": currency_code,
        "bank": bank,
        "payer_reference": as_text(data.get("payer_reference"), "payer_reference", maximum=50),
        "allocations": data.get("allocations"),
    }
    return customer, fields


def _store_allocations(
    session: Session, receipt: CustomerReceipt, result: AllocationResult
) -> None:
    receipt.receipt_rate = result.receipt_rate
    receipt.functional_amount_minor = result.functional_amount_minor
    receipt.carrying_amount_minor = result.carrying_amount_minor
    receipt.realised_fx_minor = result.realised_fx_minor
    for line in result.lines:
        session.add(
            ReceiptAllocation(
                customer_receipt_id=receipt.id,
                customer_invoice_id=line.invoice_id,
                amount_minor=line.amount_minor,
                carrying_minor=line.carrying_minor,
            )
        )


def create_receipt_draft(session: Session, user_id: int, data: Mapping) -> CustomerReceipt:
    """Record a receipt as a draft with its allocations. `number` (RCT-UK-NNNN) is optional."""
    require_user(session, user_id)
    company = get_company(session, data)
    customer, fields = _parse(session, company, data)
    result = allocate_receipt(
        session,
        company_id=company.id,
        customer_id=customer.id,
        currency_code=fields["currency_code"],
        receipt_date=fields["receipt_date"],
        amount_minor=fields["amount_minor"],
        allocations=fields["allocations"],
    )
    number = data.get("number")
    if number:
        number = validate_number(session, company, "customer_receipt", number, result.receipt_date)
    else:
        number = next_number(session, company, "customer_receipt", result.receipt_date)
    receipt = CustomerReceipt(
        company_id=company.id,
        receipt_number=number,
        customer_id=customer.id,
        receipt_date=result.receipt_date,
        bank_account_id=fields["bank"].id,
        bank_account_code=bank_gl_code(session, fields["bank"]),
        currency_code=result.currency_code,
        amount_minor=result.amount_minor,
        payer_reference=fields["payer_reference"],
        receipt_rate=result.receipt_rate,
        functional_amount_minor=result.functional_amount_minor,
        status="draft",
        recorded_by_user_id=user_id,
    )
    session.add(receipt)
    session.flush()
    _store_allocations(session, receipt, result)
    session.flush()
    audit(
        session,
        user_id,
        company.id,
        "customer_receipt",
        receipt.id,
        "created",
        number=number,
        bank_account=fields["bank"].code,
        customer=customer.code,
        amount_minor=receipt.amount_minor,
        payer_reference=receipt.payer_reference,
    )
    return receipt


def update_receipt_draft(
    session: Session, user_id: int, receipt_id: int, data: Mapping
) -> CustomerReceipt:
    """Replace a draft receipt's content and allocations."""
    require_user(session, user_id)
    receipt = _load(session, receipt_id)
    if receipt.status != "draft":
        raise invalid_status("receipt", receipt.status, "a draft")
    if user_id != receipt.recorded_by_user_id:
        raise err("forbidden", "Only the user who recorded the draft can change it.", 403)
    company = session.get(Company, receipt.company_id)
    if data.get("bank_account_id") is None and not data.get("bank_account_code"):
        data = {**data, "bank_account_id": receipt.bank_account_id}  # keep the chosen account
    customer, fields = _parse(session, company, data)
    result = allocate_receipt(
        session,
        company_id=company.id,
        customer_id=customer.id,
        currency_code=fields["currency_code"],
        receipt_date=fields["receipt_date"],
        amount_minor=fields["amount_minor"],
        allocations=fields["allocations"],
    )
    number = data.get("number")
    if number and number != receipt.receipt_number:
        receipt.receipt_number = validate_number(
            session, company, "customer_receipt", number, result.receipt_date
        )
    receipt.customer_id = customer.id
    gl_code = bank_gl_code(session, fields["bank"])  # first: a query here would autoflush
    receipt.bank_account_id = fields["bank"].id
    receipt.bank_account_code = gl_code
    receipt.receipt_date = result.receipt_date
    receipt.currency_code = result.currency_code
    receipt.amount_minor = result.amount_minor
    receipt.payer_reference = fields["payer_reference"]
    session.execute(
        delete(ReceiptAllocation).where(ReceiptAllocation.customer_receipt_id == receipt.id)
    )
    session.flush()
    _store_allocations(session, receipt, result)
    session.flush()
    audit(
        session,
        user_id,
        company.id,
        "customer_receipt",
        receipt.id,
        "updated",
        number=receipt.receipt_number,
        amount_minor=receipt.amount_minor,
    )
    return receipt


def _recompute(session: Session, receipt: CustomerReceipt) -> AllocationResult:
    allocations = [
        {"invoice_id": row.customer_invoice_id, "amount_minor": row.amount_minor}
        for row in session.scalars(
            select(ReceiptAllocation)
            .where(ReceiptAllocation.customer_receipt_id == receipt.id)
            .order_by(ReceiptAllocation.id)
        )
    ]
    return allocate_receipt(
        session,
        company_id=receipt.company_id,
        customer_id=receipt.customer_id,
        currency_code=receipt.currency_code,
        receipt_date=receipt.receipt_date,
        amount_minor=receipt.amount_minor,
        allocations=allocations,
    )


def submit_receipt(session: Session, user_id: int, receipt_id: int) -> CustomerReceipt:
    """draft -> pending_approval; carrying amounts are fixed now, while the receipt is a draft."""
    require_user(session, user_id)
    receipt = _load(session, receipt_id)
    if receipt.status != "draft":
        raise invalid_status("receipt", receipt.status, "a draft")
    require_open_period(session, receipt.company_id, receipt.receipt_date)
    result = _recompute(session, receipt)
    by_invoice = {line.invoice_id: line for line in result.lines}
    for row in session.scalars(
        select(ReceiptAllocation).where(ReceiptAllocation.customer_receipt_id == receipt.id)
    ):
        row.carrying_minor = by_invoice[row.customer_invoice_id].carrying_minor
    receipt.receipt_rate = result.receipt_rate
    receipt.functional_amount_minor = result.functional_amount_minor
    receipt.carrying_amount_minor = result.carrying_amount_minor
    receipt.realised_fx_minor = result.realised_fx_minor
    session.flush()  # allocations and amounts first; the status flip comes second
    receipt.status = "pending_approval"
    receipt.submitted_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        receipt.company_id,
        "customer_receipt",
        receipt.id,
        "submitted",
        number=receipt.receipt_number,
    )
    return receipt


def approve_receipt(session: Session, user_id: int, receipt_id: int) -> CustomerReceipt:
    """pending_approval -> approved by a user other than the recorder; posts the journal."""
    require_user(session, user_id)
    receipt = _load(session, receipt_id)
    if receipt.status != "pending_approval":
        raise invalid_status("receipt", receipt.status, "pending approval")
    if user_id == receipt.recorded_by_user_id:
        raise segregation("The approver must be a different user from the person who recorded it.")
    require_approval(  # Day 9 approval matrix
        session,
        document_type="ar_receipt",
        company_id=receipt.company_id,
        amount_minor=receipt.functional_amount_minor,
        approver_user_id=user_id,
        preparer_user_id=receipt.recorded_by_user_id,
    )
    require_open_period(session, receipt.company_id, receipt.receipt_date)
    result = _recompute(session, receipt)
    stored = {
        row.customer_invoice_id: row.carrying_minor
        for row in session.scalars(
            select(ReceiptAllocation).where(ReceiptAllocation.customer_receipt_id == receipt.id)
        )
    }
    if (
        result.functional_amount_minor != receipt.functional_amount_minor
        or result.carrying_amount_minor != receipt.carrying_amount_minor
        or {line.invoice_id: line.carrying_minor for line in result.lines} != stored
    ):
        raise err(
            "allocation_stale",
            "The invoices' balances changed since this receipt was submitted; reject it and "
            "record it again.",
            409,
        )
    company = session.get(Company, receipt.company_id)
    functional = company.functional_currency_code
    customer = session.get(Customer, receipt.customer_id)
    bank = session.get(BankAccount, receipt.bank_account_id)
    if not bank.is_active:
        raise err("unknown_bank_account", f"Bank account {bank.code} is not active.")
    require_bank_currency(bank, company, receipt.currency_code)
    if bank.currency_code == functional:
        bank_line = SubledgerLine(  # A-J2-style: the converted functional amount, rate 1.0000
            account_code=bank_gl_code(session, bank),
            side="Dr",
            currency_code=functional,
            transaction_amount_minor=result.functional_amount_minor,
            exchange_rate=UNIT_RATE,
            reference=receipt.receipt_number,
        )
    else:  # K-J2 line 1: the receipt currency at the receipt-date rate, functional HALF_UP
        bank_line = SubledgerLine(
            account_code=bank_gl_code(session, bank),
            side="Dr",
            currency_code=bank.currency_code,
            transaction_amount_minor=result.amount_minor,
            exchange_rate=result.receipt_rate,
            functional_amount_minor=result.functional_amount_minor,
            reference=receipt.receipt_number,
        )
    lines = [bank_line]
    for line in result.lines:
        cleared = convert(line.amount_minor, line.carrying_rate)
        lines.append(
            SubledgerLine(
                account_code="1100",
                side="Cr",
                currency_code=line.currency_code,
                transaction_amount_minor=line.amount_minor,
                exchange_rate=line.carrying_rate,
                functional_amount_minor=cleared,
                counterparty_type="customer",
                counterparty_code=customer.code,
                reference=line.invoice_number,
            )
        )
        if line.carrying_minor != cleared:
            # The invoice carries a functional amount that differs from amount x carrying rate
            # (rounding residue at posting, or a revaluation difference): clear it exactly with a
            # transaction-0 adjustment on 1100 (the ledger allows it on a foreign-currency line
            # with an explicit functional amount).
            lines.append(
                SubledgerLine(
                    account_code="1100",
                    side="Cr" if line.carrying_minor > cleared else "Dr",
                    currency_code=line.currency_code,
                    transaction_amount_minor=0,
                    exchange_rate=line.carrying_rate,
                    functional_amount_minor=abs(line.carrying_minor - cleared),
                    description="Carrying amount adjustment",
                    counterparty_type="customer",
                    counterparty_code=customer.code,
                    reference=line.invoice_number,
                )
            )
    if result.realised_fx_minor != 0:
        gain = result.realised_fx_minor > 0
        lines.append(
            SubledgerLine(
                account_code=FX_ACCOUNT,
                side="Cr" if gain else "Dr",
                currency_code=functional,
                transaction_amount_minor=abs(result.realised_fx_minor),
                exchange_rate=UNIT_RATE,
                description=f"Realised FX {'gain' if gain else 'loss'} on {receipt.receipt_number}",
                reference=receipt.receipt_number,
            )
        )
    journal = post_subledger_journal(
        session,
        company_id=receipt.company_id,
        source="ar_receipt",
        source_reference=receipt.receipt_number,
        gl_date=receipt.receipt_date,
        description=f"Receipt {receipt.receipt_number}",
        lines=lines,
        prepared_by_user_id=receipt.recorded_by_user_id,
        approved_by_user_id=user_id,
        posted_by_user_id=user_id,
    )
    receipt.journal_id = journal.id
    receipt.approved_by_user_id = user_id
    receipt.approved_at = utc_now()
    receipt.status = "approved"
    session.flush()
    audit(
        session,
        user_id,
        receipt.company_id,
        "customer_receipt",
        receipt.id,
        "approved",
        number=receipt.receipt_number,
        journal_number=journal.journal_number,
        bank_account=bank.code,
        realised_fx_minor=receipt.realised_fx_minor,
    )
    return receipt


def reject_receipt(session: Session, user_id: int, receipt_id: int, reason: str) -> CustomerReceipt:
    """pending_approval -> rejected with a reason (5 to 500 characters)."""
    require_user(session, user_id)
    receipt = _load(session, receipt_id)
    if receipt.status != "pending_approval":
        raise invalid_status("receipt", receipt.status, "pending approval")
    reason = as_text(reason, "reason", minimum=5, maximum=500)
    receipt.status = "rejected"
    receipt.rejected_by_user_id = user_id
    receipt.rejected_at = utc_now()
    receipt.rejection_reason = reason
    session.flush()
    audit(
        session,
        user_id,
        receipt.company_id,
        "customer_receipt",
        receipt.id,
        "rejected",
        number=receipt.receipt_number,
        reason=reason,
    )
    return receipt
