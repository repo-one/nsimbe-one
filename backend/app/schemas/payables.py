"""Supplier invoices, credit notes and payment batches."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.documents import (
    AMOUNT,
    CENTI,
    DAY,
    ID,
    T40,
    T50,
    T200,
    T500,
    BankAccountFields,
    Body,
    CarryingFields,
    CounterpartyRef,
    DimensionRef,
    DocRef,
    UserRef,
)
from app.schemas.gl import JournalLink

InvoiceStatus = Literal["draft", "pending_approval", "approved", "rejected", "cancelled"]
InvoiceAction = Literal["edit", "submit", "approve", "reject", "cancel", "create_credit_note"]
CreditNoteAction = Literal["edit", "submit", "approve", "reject"]
BatchStatus = Literal["draft", "pending_approval", "approved", "released", "rejected", "cancelled"]
BatchAction = Literal["submit", "approve", "reject", "release", "cancel"]
PaymentStatus = Literal["unpaid", "in_batch", "paid", "credited"]
MatchStatus = Literal["matched", "variance", "not_required"]
FxDirection = Literal["gain", "loss", "none"]

COUNTERPARTY_CODE = Annotated[str, Field(pattern=r"^(SUP|CON)-[A-Z]{2}-[A-Z0-9]{2,12}$")]
SUPPLIER_CODE = Annotated[str, Field(pattern=r"^SUP-[A-Z]{2}-[A-Z0-9]{2,12}$")]
ACCOUNT_CODE = Annotated[str, Field(pattern=r"^[0-9]{4}$")]
PROJECT_CODE = Annotated[str, Field(min_length=1, max_length=10)]
BANK_CODE = Annotated[str, Field(pattern=r"^[0-9]{4}$")]


class InvoiceLine(BaseModel):
    id: int
    line_number: int
    description: str
    account: DimensionRef
    project: DimensionRef | None
    purchase_order_line_id: int | None
    quantity: str | None
    quantity_centi: int | None
    unit_price_minor: int | None
    amount_minor: int
    functional_amount_minor: int


class MatchLine(BaseModel):
    """Three-way match of one invoice line (all variances in minor units / hundredths)."""

    line_number: int
    purchase_order_line_id: int | None
    po_line_number: int | None = None
    reason: str | None = None
    ordered_centi: int | None = None
    received_centi: int | None = None
    already_invoiced_centi: int | None = None
    invoiced_centi: int | None = None
    po_unit_price_minor: int | None = None
    invoice_unit_price_minor: int | None = None
    quantity_variance_centi: int | None = None
    price_variance_minor: int | None = None
    value_variance_minor: int | None = None
    variance: bool


class Match(BaseModel):
    status: MatchStatus
    lines: list[MatchLine]


class PossibleDuplicate(BaseModel):
    id: int
    number: str
    status: str


class InvoiceCreditNote(BaseModel):
    id: int
    credit_note_number: str
    credit_note_date: date
    amount_minor: int
    status: str


class InvoicePayment(BaseModel):
    payment_id: int
    payment_number: str
    payment_batch_id: int
    batch_number: str
    batch_status: str
    payment_date: date
    amount_cleared_minor: int
    realised_fx_minor: int
    journal: JournalLink | None


class InvoiceBalance(CarryingFields):
    currency_code: str
    total_minor: int
    credited_minor: int
    paid_minor: int
    open_minor: int
    open_carrying_minor: int
    payment_status: PaymentStatus


class SupplierInvoiceSummary(BaseModel):
    id: int
    company_id: int
    invoice_type: Literal["standard", "self_billed"]
    supplier_invoice_number: str
    counterparty: CounterpartyRef
    invoice_date: date
    due_date: date
    currency_code: str
    exchange_rate: str
    total_minor: int
    functional_total_minor: int
    status: InvoiceStatus
    match_status: MatchStatus
    open_minor: int
    payment_status: PaymentStatus
    journal: JournalLink | None
    prepared_by: UserRef
    approved_by: UserRef | None
    allowed_actions: list[InvoiceAction]


class SupplierInvoice(SupplierInvoiceSummary):
    description: str | None
    purchase_order: DocRef | None
    timesheet: DocRef | None
    match: Match
    possible_duplicate_of: PossibleDuplicate | None
    lines: list[InvoiceLine]
    credit_notes: list[InvoiceCreditNote]
    payments: list[InvoicePayment]
    balance: InvoiceBalance
    prepared_at: datetime
    submitted_at: datetime | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None
    cancelled_at: datetime | None


class SupplierInvoicePage(BaseModel):
    items: list[SupplierInvoiceSummary]
    total: int


class InvoiceLineInput(Body):
    """Give quantity and unit price (amount = HALF_UP(quantity x price)) or an amount alone."""

    description: Annotated[T200, Field(min_length=1)]
    account_code: ACCOUNT_CODE
    project_code: PROJECT_CODE | None = None
    purchase_order_line_id: ID | None = None
    quantity_centi: CENTI | None = None
    unit_price_minor: AMOUNT | None = None
    amount_minor: AMOUNT | None = None


class SupplierInvoiceCreate(Body):
    company_id: ID
    counterparty_code: SUPPLIER_CODE
    supplier_invoice_number: Annotated[T40, Field(min_length=1)]
    invoice_date: DAY
    due_date: DAY | None = None
    description: T500 | None = None
    purchase_order_id: ID | None = None
    lines: Annotated[list[InvoiceLineInput], Field(min_length=1, max_length=100)]


class SupplierInvoiceUpdate(Body):
    """Replace the draft's content: omitted fields keep their value."""

    company_id: ID | None = None
    counterparty_code: SUPPLIER_CODE | None = None
    supplier_invoice_number: Annotated[T40, Field(min_length=1)] | None = None
    invoice_date: DAY | None = None
    due_date: DAY | None = None
    description: T500 | None = None
    purchase_order_id: ID | None = None
    lines: Annotated[list[InvoiceLineInput], Field(min_length=1, max_length=100)] | None = None


class SupplierCreditNoteSummary(BaseModel):
    id: int
    company_id: int
    credit_note_number: str
    counterparty: CounterpartyRef
    supplier_invoice: DocRef
    credit_note_date: date
    currency_code: str
    exchange_rate: str
    amount_minor: int
    functional_amount_minor: int
    status: InvoiceStatus
    journal: JournalLink | None
    prepared_by: UserRef
    approved_by: UserRef | None
    allowed_actions: list[CreditNoteAction]


class SupplierCreditNote(SupplierCreditNoteSummary):
    account: DimensionRef
    project: DimensionRef | None
    reason: str
    prepared_at: datetime
    submitted_at: datetime | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None


class SupplierCreditNotePage(BaseModel):
    items: list[SupplierCreditNoteSummary]
    total: int


class CreditNoteCreate(Body):
    supplier_invoice_id: ID
    credit_note_number: Annotated[T40, Field(min_length=1)]
    credit_note_date: DAY
    amount_minor: AMOUNT
    reason: Annotated[T500, Field(min_length=1)]
    account_code: ACCOUNT_CODE | None = None
    project_code: PROJECT_CODE | None = None


class CreditNoteUpdate(Body):
    supplier_invoice_id: ID | None = None
    credit_note_number: Annotated[T40, Field(min_length=1)] | None = None
    credit_note_date: DAY | None = None
    amount_minor: AMOUNT | None = None
    reason: Annotated[T500, Field(min_length=1)] | None = None
    account_code: ACCOUNT_CODE | None = None
    project_code: PROJECT_CODE | None = None


class PaymentDocument(BaseModel):
    kind: Literal["invoice", "credit_note"]
    id: int
    number: str
    document_date: date
    due_date: date | None
    exchange_rate: str
    carrying_rate: str  # the rate the carrying amount clears at (Day 5)
    amount_minor: int
    carrying_minor: int


class ProposedPayment(BaseModel):
    counterparty_code: str
    counterparty_type: Literal["supplier", "contractor"]
    counterparty_name: str
    currency_code: str
    payment_rate: str
    amount_minor: int
    carrying_minor: int
    functional_paid_minor: int
    realised_fx_minor: int
    realised_fx_direction: FxDirection
    invoices: list[PaymentDocument]
    credit_notes: list[PaymentDocument]


class PaymentProposal(BaseModel):
    company_id: int
    payment_date: date
    due_by: date
    functional_currency: str
    payments: list[ProposedPayment]
    total_functional_minor: int
    total_realised_fx_minor: int


class BatchPayment(BaseModel):
    id: int
    payment_number: str
    counterparty: CounterpartyRef
    currency_code: str
    amount_minor: int
    payment_rate: str
    functional_paid_minor: int
    carrying_amount_minor: int
    realised_fx_minor: int
    realised_fx_direction: FxDirection
    journal: JournalLink | None
    documents: list[PaymentDocument]


class PaymentBatchSummary(BankAccountFields):
    id: int
    company_id: int
    batch_number: str
    payment_date: date
    currency_code: str
    status: BatchStatus
    payment_count: int
    total_functional_minor: int
    created_by: UserRef
    approved_by: UserRef | None
    released_by: UserRef | None
    allowed_actions: list[BatchAction]


class PaymentBatch(PaymentBatchSummary):
    payments: list[BatchPayment]
    total_realised_fx_minor: int
    created_at: datetime
    submitted_at: datetime | None
    approved_at: datetime | None
    released_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None
    cancelled_at: datetime | None


class PaymentBatchPage(BaseModel):
    items: list[PaymentBatchSummary]
    total: int


class PaymentInput(Body):
    counterparty_code: COUNTERPARTY_CODE
    payment_number: T50 | None = None
    invoice_ids: Annotated[list[ID], Field(min_length=1, max_length=200)]
    credit_note_ids: Annotated[list[ID], Field(max_length=200)] = []


class PaymentBatchCreate(Body):
    company_id: ID
    payment_date: DAY
    # Omitted: the company's operating account in its functional currency. `bank_account_code` (a
    # GL code such as 1010) is the Day 3 way to name an account and is still accepted; the id wins.
    bank_account_id: ID | None = None
    bank_account_code: BANK_CODE | None = None
    number: T50 | None = None
    payments: Annotated[list[PaymentInput], Field(min_length=1, max_length=200)]
