"""Outstanding balance, debtor ageing and customer statements (AR), computed on request.

Everything is derived from APPROVED documents only (no snapshot tables): an invoice counts from its
invoice date, a receipt from its receipt date. Retention held (1110) is shown separately and is
never aged.
"""

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.ar.common import err
from app.models import (
    Company,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    ReceiptAllocation,
)

BUCKETS = ("not_due", "1_30", "31_60", "61_90", "over_90")


def ageing_bucket(days_past_due: int) -> str:
    """not_due (0 or negative), 1_30, 31_60, 61_90, over_90 days past the due date."""
    if days_past_due <= 0:
        return "not_due"
    if days_past_due <= 30:
        return "1_30"
    if days_past_due <= 60:
        return "31_60"
    if days_past_due <= 90:
        return "61_90"
    return "over_90"


def settled_by_invoice(
    session: Session, invoice_ids: list[int], as_at: date | None
) -> dict[int, tuple[int, int]]:
    """invoice id -> (received, carrying cleared) from approved receipts dated <= as_at."""
    if not invoice_ids:
        return {}
    query = (
        select(
            ReceiptAllocation.customer_invoice_id,
            func.coalesce(func.sum(ReceiptAllocation.amount_minor), 0),
            func.coalesce(func.sum(ReceiptAllocation.carrying_minor), 0),
        )
        .join(CustomerReceipt, CustomerReceipt.id == ReceiptAllocation.customer_receipt_id)
        .where(
            ReceiptAllocation.customer_invoice_id.in_(invoice_ids),
            CustomerReceipt.status == "approved",
        )
        .group_by(ReceiptAllocation.customer_invoice_id)
    )
    if as_at is not None:
        query = query.where(CustomerReceipt.receipt_date <= as_at)
    return {row[0]: (int(row[1]), int(row[2])) for row in session.execute(query)}


@dataclass(frozen=True)
class OutstandingBalance:
    invoice_id: int
    invoice_number: str
    status: str
    currency_code: str
    as_at: date | None
    amount_due_minor: int
    received_minor: int
    outstanding_minor: int  # transaction currency
    functional_amount_due_minor: int
    outstanding_carrying_minor: int  # functional currency
    retention_held_minor: int  # transaction currency
    functional_retention_held_minor: int


def calculate_outstanding_balance(
    session: Session, invoice_id: int, as_at: date | None = None
) -> OutstandingBalance:
    """Amount due, received, outstanding (transaction and carrying) and retention held.

    Only an approved invoice dated on or before `as_at` has a balance; any other invoice shows its
    amount due with nothing received, outstanding or held.
    """
    invoice = session.get(CustomerInvoice, invoice_id)
    if invoice is None:
        raise err("not_found", "Customer invoice not found.", 404)
    live = invoice.status == "approved" and (as_at is None or invoice.invoice_date <= as_at)
    received, cleared = settled_by_invoice(session, [invoice.id], as_at).get(invoice.id, (0, 0))
    if not live:
        received = cleared = 0
    return OutstandingBalance(
        invoice_id=invoice.id,
        invoice_number=invoice.invoice_number,
        status=invoice.status,
        currency_code=invoice.currency_code,
        as_at=as_at,
        amount_due_minor=invoice.amount_due_minor,
        received_minor=received,
        outstanding_minor=invoice.amount_due_minor - received if live else 0,
        functional_amount_due_minor=invoice.functional_amount_due_minor,
        outstanding_carrying_minor=(invoice.functional_amount_due_minor - cleared if live else 0),
        retention_held_minor=invoice.retention_minor if live else 0,
        functional_retention_held_minor=invoice.functional_retention_minor if live else 0,
    )


@dataclass
class AgeingRow:
    invoice_id: int
    invoice_number: str
    invoice_date: date
    due_date: date
    currency_code: str
    days_past_due: int
    bucket: str
    amount_due_minor: int
    received_minor: int
    outstanding_minor: int
    outstanding_functional_minor: int


@dataclass
class AgeingCustomer:
    customer_id: int
    customer_code: str
    customer_name: str
    currency_code: str
    rows: list[AgeingRow] = field(default_factory=list)
    bucket_totals_minor: dict[str, int] = field(default_factory=lambda: dict.fromkeys(BUCKETS, 0))
    bucket_totals_functional_minor: dict[str, int] = field(
        default_factory=lambda: dict.fromkeys(BUCKETS, 0)
    )
    outstanding_minor: int = 0
    outstanding_functional_minor: int = 0
    retention_held_minor: int = 0  # not aged: held until the certificate
    retention_held_functional_minor: int = 0


@dataclass
class DebtorAgeing:
    company_id: int
    as_at: date
    functional_currency: str
    customers: list[AgeingCustomer]
    bucket_totals_functional_minor: dict[str, int]
    outstanding_functional_minor: int
    retention_held_functional_minor: int


def calculate_debtor_ageing(session: Session, company_id: int, as_at: date) -> DebtorAgeing:
    """Debtor ageing as at a date: approved invoices dated <= as_at less approved receipts <= as_at.

    Days past due = as_at - due date. Totals per bucket are in the functional currency (the
    carrying amount outstanding); each customer is in one currency so its rows are also totalled in
    that currency. Retention held is reported separately and is not part of any bucket.
    """
    company = session.get(Company, company_id)
    if company is None:
        raise err("not_found", "Company not found.", 404)
    invoices = list(
        session.scalars(
            select(CustomerInvoice)
            .where(
                CustomerInvoice.company_id == company_id,
                CustomerInvoice.status == "approved",
                CustomerInvoice.invoice_date <= as_at,
            )
            .order_by(CustomerInvoice.due_date, CustomerInvoice.invoice_number)
        )
    )
    settled = settled_by_invoice(session, [invoice.id for invoice in invoices], as_at)
    customers = {
        c.id: c for c in session.scalars(select(Customer).where(Customer.company_id == company_id))
    }
    by_customer: dict[int, AgeingCustomer] = {}
    totals = dict.fromkeys(BUCKETS, 0)
    for invoice in invoices:
        customer = customers[invoice.customer_id]
        entry = by_customer.setdefault(
            customer.id,
            AgeingCustomer(customer.id, customer.code, customer.name, invoice.currency_code),
        )
        if invoice.retention_minor:
            entry.retention_held_minor += invoice.retention_minor
            entry.retention_held_functional_minor += invoice.functional_retention_minor
        received, cleared = settled.get(invoice.id, (0, 0))
        outstanding = invoice.amount_due_minor - received
        if outstanding == 0:
            continue
        functional = invoice.functional_amount_due_minor - cleared
        days = (as_at - invoice.due_date).days
        bucket = ageing_bucket(days)
        entry.rows.append(
            AgeingRow(
                invoice_id=invoice.id,
                invoice_number=invoice.invoice_number,
                invoice_date=invoice.invoice_date,
                due_date=invoice.due_date,
                currency_code=invoice.currency_code,
                days_past_due=days,
                bucket=bucket,
                amount_due_minor=invoice.amount_due_minor,
                received_minor=received,
                outstanding_minor=outstanding,
                outstanding_functional_minor=functional,
            )
        )
        entry.bucket_totals_minor[bucket] += outstanding
        entry.bucket_totals_functional_minor[bucket] += functional
        entry.outstanding_minor += outstanding
        entry.outstanding_functional_minor += functional
        totals[bucket] += functional
    ordered = sorted(by_customer.values(), key=lambda item: item.customer_code)
    return DebtorAgeing(
        company_id=company_id,
        as_at=as_at,
        functional_currency=company.functional_currency_code,
        customers=ordered,
        bucket_totals_functional_minor=totals,
        outstanding_functional_minor=sum(totals.values()),
        retention_held_functional_minor=sum(
            item.retention_held_functional_minor for item in ordered
        ),
    )


@dataclass
class StatementEntry:
    entry_date: date
    kind: str  # "invoice" | "receipt"
    number: str
    description: str | None
    reference: str | None
    debit_minor: int
    credit_minor: int
    balance_minor: int
    document_id: int


@dataclass
class CustomerStatement:
    customer_id: int
    customer_code: str
    customer_name: str
    currency_code: str
    date_from: date
    date_to: date
    opening_balance_minor: int
    entries: list[StatementEntry]
    closing_balance_minor: int
    retention_held_minor: int  # as at date_to, not part of the balance


def generate_customer_statement(
    session: Session, customer_id: int, date_from: date, date_to: date
) -> CustomerStatement:
    """Opening balance, approved invoices (debit: amount due) and receipts (credit) with running
    balance, closing balance and retention held as at `date_to`. Customer currency throughout."""
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise err("not_found", "Customer not found.", 404)
    if date_to < date_from:
        raise err("invalid_date_range", "date_to must not be before date_from.")
    invoices = list(
        session.scalars(
            select(CustomerInvoice).where(
                CustomerInvoice.customer_id == customer_id,
                CustomerInvoice.status == "approved",
                CustomerInvoice.invoice_date <= date_to,
            )
        )
    )
    receipts = list(
        session.scalars(
            select(CustomerReceipt).where(
                CustomerReceipt.customer_id == customer_id,
                CustomerReceipt.status == "approved",
                CustomerReceipt.receipt_date <= date_to,
            )
        )
    )
    opening = sum(i.amount_due_minor for i in invoices if i.invoice_date < date_from) - sum(
        r.amount_minor for r in receipts if r.receipt_date < date_from
    )
    pending = [
        (
            i.invoice_date,
            0,
            i.invoice_number,
            "invoice",
            i.description,
            i.contract_reference,
            i.amount_due_minor,
            0,
            i.id,
        )
        for i in invoices
        if i.invoice_date >= date_from
    ] + [
        (
            r.receipt_date,
            1,
            r.receipt_number,
            "receipt",
            f"Receipt {r.receipt_number}",
            r.payer_reference,
            0,
            r.amount_minor,
            r.id,
        )
        for r in receipts
        if r.receipt_date >= date_from
    ]
    pending.sort(key=lambda item: item[:3])
    balance = opening
    entries = []
    for entry_date, _, number, kind, description, reference, debit, credit, document_id in pending:
        balance += debit - credit
        entries.append(
            StatementEntry(
                entry_date,
                kind,
                number,
                description,
                reference,
                debit,
                credit,
                balance,
                document_id,
            )
        )
    return CustomerStatement(
        customer_id=customer.id,
        customer_code=customer.code,
        customer_name=customer.name,
        currency_code=customer.currency_code,
        date_from=date_from,
        date_to=date_to,
        opening_balance_minor=opening,
        entries=entries,
        closing_balance_minor=balance,
        retention_held_minor=sum(i.retention_minor for i in invoices),
    )
