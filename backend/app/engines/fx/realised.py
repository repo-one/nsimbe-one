"""Realised FX on settlement (CONVENTIONS section 5): the one formula for AP, AR and treasury.

Positive = gain, negative = loss, in functional minor units. Carrying amount is the functional
amount the document is carried at (original amount, adjusted by posted revaluations); settled is
the functional amount the settlement actually moved.

`realised_fx_register` (AC7) lists every posted 7100 ledger line of a company and date range,
traced to its settlement.
"""

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.ledger.money import convert_half_up
from app.models import (
    ChartOfAccount,
    Company,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    FxTransaction,
    JournalHeader,
    LedgerEntry,
    PaymentBatchLine,
    ReceiptAllocation,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierPayment,
)

ASSET = "asset"
LIABILITY = "liability"
REALISED_FX_ACCOUNT = "7100"


def calculate_realised_fx(carrying_minor: int, settled_functional_minor: int, kind: str) -> int:
    """Realised FX on settlement, positive = gain.

    asset (a receivable, cash): functional received - carrying cleared.
    liability (a payable): carrying cleared - functional paid.
    """
    if kind == LIABILITY:
        return carrying_minor - settled_functional_minor
    if kind == ASSET:
        return settled_functional_minor - carrying_minor
    raise ValueError("kind must be 'liability' or 'asset'")


@dataclass(frozen=True)
class RealisedFxRow:
    """One posted 7100 ledger line and the settlement it belongs to.

    `realised_fx_minor` is the ledger line's own effect (Cr gain +, Dr loss -). The settlement
    figures come from the AP payment, AR receipt or FX transaction found by the journal's source
    and source reference; they are None when no settlement is found (`traced` False).
    """

    ledger_entry_id: int
    gl_date: date
    journal_id: int
    journal_number: str | None
    journal_source: str
    source_reference: str | None
    realised_fx_minor: int
    traced: bool
    settlement_type: str | None = None  # ap_payment | ar_receipt | fx_transaction
    settlement_id: int | None = None
    settlement_number: str | None = None
    counterparty_type: str | None = None
    counterparty_code: str | None = None
    document_numbers: tuple[str, ...] = ()
    currency_code: str | None = None
    transaction_amount_minor: int | None = None
    carrying_cleared_minor: int | None = None
    functional_settled_minor: int | None = None
    settlement_realised_fx_minor: int | None = None


@dataclass
class RealisedFxRegister:
    company_id: int
    date_from: date
    date_to: date
    functional_currency: str
    rows: list[RealisedFxRow] = field(default_factory=list)
    total_minor: int = 0
    ledger_movement_minor: int = 0

    @property
    def difference_minor(self) -> int:
        """Register total less the ledger's 7100 movement; 0 when every 7100 line is listed."""
        return self.total_minor - self.ledger_movement_minor


def _ap_payment(session: Session, number: str, company_id: int) -> dict | None:
    payment = session.scalars(
        select(SupplierPayment).where(
            SupplierPayment.payment_number == number, SupplierPayment.company_id == company_id
        )
    ).first()
    if payment is None:
        return None
    documents = [
        *session.scalars(
            select(SupplierInvoice.supplier_invoice_number)
            .join(PaymentBatchLine, PaymentBatchLine.supplier_invoice_id == SupplierInvoice.id)
            .where(PaymentBatchLine.supplier_payment_id == payment.id)
            .order_by(PaymentBatchLine.id)
        ),
        *session.scalars(
            select(SupplierCreditNote.credit_note_number)
            .join(
                PaymentBatchLine,
                PaymentBatchLine.supplier_credit_note_id == SupplierCreditNote.id,
            )
            .where(PaymentBatchLine.supplier_payment_id == payment.id)
            .order_by(PaymentBatchLine.id)
        ),
    ]
    return {
        "settlement_type": "ap_payment",
        "settlement_id": payment.id,
        "settlement_number": payment.payment_number,
        "counterparty_type": "supplier" if payment.supplier_id else "contractor",
        "counterparty_code": payment.counterparty_code,
        "document_numbers": tuple(documents),
        "currency_code": payment.currency_code,
        "transaction_amount_minor": payment.amount_minor,
        "carrying_cleared_minor": payment.carrying_amount_minor,
        "functional_settled_minor": payment.functional_paid_minor,
        "settlement_realised_fx_minor": payment.realised_fx_minor,
    }


def _ar_receipt(session: Session, number: str, company_id: int) -> dict | None:
    receipt = session.scalars(
        select(CustomerReceipt).where(
            CustomerReceipt.receipt_number == number, CustomerReceipt.company_id == company_id
        )
    ).first()
    if receipt is None:
        return None
    documents = list(
        session.scalars(
            select(CustomerInvoice.invoice_number)
            .join(ReceiptAllocation, ReceiptAllocation.customer_invoice_id == CustomerInvoice.id)
            .where(ReceiptAllocation.customer_receipt_id == receipt.id)
            .order_by(ReceiptAllocation.id)
        )
    )
    customer = session.get(Customer, receipt.customer_id)
    return {
        "settlement_type": "ar_receipt",
        "settlement_id": receipt.id,
        "settlement_number": receipt.receipt_number,
        "counterparty_type": "customer",
        "counterparty_code": customer.code if customer else None,
        "document_numbers": tuple(documents),
        "currency_code": receipt.currency_code,
        "transaction_amount_minor": receipt.amount_minor,
        "carrying_cleared_minor": receipt.carrying_amount_minor,
        "functional_settled_minor": receipt.functional_amount_minor,
        "settlement_realised_fx_minor": receipt.realised_fx_minor,
    }


def _fx_transaction(session: Session, number: str, company_id: int) -> dict | None:
    deal = session.scalars(
        select(FxTransaction).where(
            FxTransaction.transaction_number == number, FxTransaction.company_id == company_id
        )
    ).first()
    if deal is None:
        return None
    return {
        "settlement_type": "fx_transaction",
        "settlement_id": deal.id,
        "settlement_number": deal.transaction_number,
        "document_numbers": (deal.transaction_number,),
        "currency_code": deal.sell_currency,
        "transaction_amount_minor": deal.sell_amount_minor,
        "carrying_cleared_minor": convert_half_up(deal.sell_amount_minor, deal.sell_rate),
        "functional_settled_minor": convert_half_up(deal.buy_amount_minor, deal.buy_rate),
        "settlement_realised_fx_minor": deal.realised_fx_minor,
    }


_SETTLEMENT_BY_SOURCE = {
    "ap_payment": _ap_payment,
    "ar_receipt": _ar_receipt,
    "fx_conversion": _fx_transaction,
}


def realised_fx_register(
    session: Session, company_id: int, date_from: date, date_to: date
) -> RealisedFxRegister:
    """Every POSTED 7100 ledger line with GL date in [date_from, date_to], oldest first, each
    traced to its AP payment, AR receipt or FX transaction through the journal's source and source
    reference, with the register total and the ledger's own 7100 movement for the range (signed,
    gain positive) so that a difference is visible (`difference_minor`).
    """
    company = session.get(Company, company_id)
    if company is None:
        raise DocumentError("not_found", "Company not found.", 404)
    if date_from > date_to:
        raise DocumentError("invalid_range", "The start date must not be after the end date.", 422)
    entries = session.execute(
        select(LedgerEntry, JournalHeader)
        .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(
            LedgerEntry.company_id == company_id,
            ChartOfAccount.code == REALISED_FX_ACCOUNT,
            LedgerEntry.gl_date >= date_from,
            LedgerEntry.gl_date <= date_to,
            JournalHeader.status == "posted",
        )
        .order_by(LedgerEntry.gl_date, JournalHeader.journal_number, LedgerEntry.id)
    ).all()
    register = RealisedFxRegister(company_id, date_from, date_to, company.functional_currency_code)
    cache: dict[tuple[str, str], dict | None] = {}
    for entry, journal in entries:
        effect = entry.credit_minor - entry.debit_minor
        found = None
        finder = _SETTLEMENT_BY_SOURCE.get(journal.source)
        if finder is not None and journal.source_reference:
            key = (journal.source, journal.source_reference)
            if key not in cache:
                cache[key] = finder(session, journal.source_reference, company_id)
            found = cache[key]
        register.rows.append(
            RealisedFxRow(
                ledger_entry_id=entry.id,
                gl_date=entry.gl_date,
                journal_id=journal.id,
                journal_number=journal.journal_number,
                journal_source=journal.source,
                source_reference=journal.source_reference,
                realised_fx_minor=effect,
                traced=found is not None,
                **(found or {}),
            )
        )
        register.total_minor += effect
    register.ledger_movement_minor = int(
        session.scalar(
            select(func.coalesce(func.sum(LedgerEntry.credit_minor - LedgerEntry.debit_minor), 0))
            .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
            .where(
                LedgerEntry.company_id == company_id,
                ChartOfAccount.code == REALISED_FX_ACCOUNT,
                LedgerEntry.gl_date >= date_from,
                LedgerEntry.gl_date <= date_to,
            )
        )
    )
    return register
