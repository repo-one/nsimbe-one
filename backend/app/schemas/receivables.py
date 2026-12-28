"""Customer invoices, receipts, debtor ageing and customer statements."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.documents import (
    AMOUNT,
    CURRENCY,
    DAY,
    ID,
    T30,
    T50,
    T200,
    T500,
    BankAccountFields,
    Body,
    CarryingFields,
    DimensionRef,
    UserRef,
)
from app.schemas.gl import JournalLink

CustomerInvoiceStatus = Literal["draft", "pending_approval", "approved", "rejected", "cancelled"]
CustomerInvoiceAction = Literal["edit", "submit", "approve", "reject", "cancel"]
ReceiptStatus = Literal["draft", "pending_approval", "approved", "rejected"]
ReceiptAction = Literal["edit", "submit", "approve", "reject"]
Bucket = Literal["not_due", "1_30", "31_60", "61_90", "over_90"]

CUSTOMER_CODE = Annotated[str, Field(pattern=r"^CUS-[A-Z]{2}-[A-Z0-9]{2,12}$")]
PROJECT_CODE = Annotated[str, Field(min_length=1, max_length=10)]
PERCENT = Annotated[str, Field(pattern=r"^\d{1,2}(\.\d{1,2})?$")]


class CustomerInvoiceLine(BaseModel):
    id: int
    line_number: int
    description: str
    account: DimensionRef
    project: DimensionRef
    amount_minor: int
    functional_amount_minor: int


class InvoiceReceipt(BaseModel):
    receipt_id: int
    receipt_number: str
    receipt_date: date
    amount_minor: int


class CustomerInvoiceSummary(BaseModel):
    id: int
    company_id: int
    invoice_number: str
    customer: DimensionRef
    project: DimensionRef | None
    contract_reference: str | None
    invoice_date: date
    due_date: date
    currency_code: str
    exchange_rate: str
    gross_minor: int
    retention_rate: str
    retention_minor: int
    amount_due_minor: int
    received_minor: int
    outstanding_minor: int
    retention_held_minor: int
    status: CustomerInvoiceStatus
    journal: JournalLink | None
    prepared_by: UserRef
    approved_by: UserRef | None
    allowed_actions: list[CustomerInvoiceAction]


class CustomerInvoice(CustomerInvoiceSummary, CarryingFields):
    description: str | None
    functional_gross_minor: int
    functional_retention_minor: int
    functional_amount_due_minor: int
    outstanding_functional_minor: int
    lines: list[CustomerInvoiceLine]
    receipts: list[InvoiceReceipt]
    prepared_at: datetime
    submitted_at: datetime | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None
    cancelled_at: datetime | None


class CustomerInvoicePage(BaseModel):
    items: list[CustomerInvoiceSummary]
    total: int


class CustomerInvoiceLineInput(Body):
    description: Annotated[T200, Field(min_length=1)]
    project_code: PROJECT_CODE
    amount_minor: AMOUNT


class CustomerInvoiceCreate(Body):
    company_id: ID
    customer_code: CUSTOMER_CODE
    invoice_date: DAY
    due_date: DAY | None = None
    project_code: PROJECT_CODE | None = None
    contract_reference: T50 | None = None
    description: T500 | None = None
    retention_rate: PERCENT = "0"
    number: T30 | None = None
    lines: Annotated[list[CustomerInvoiceLineInput], Field(min_length=1, max_length=100)]


class CustomerInvoiceUpdate(Body):
    """Replace the draft's content (all of it, as on create)."""

    customer_code: CUSTOMER_CODE
    invoice_date: DAY
    due_date: DAY | None = None
    project_code: PROJECT_CODE | None = None
    contract_reference: T50 | None = None
    description: T500 | None = None
    retention_rate: PERCENT = "0"
    number: T30 | None = None
    company_id: ID | None = None
    lines: Annotated[list[CustomerInvoiceLineInput], Field(min_length=1, max_length=100)]


class ReceiptAllocation(BaseModel):
    invoice_id: int
    invoice_number: str
    amount_minor: int
    carrying_minor: int


class CustomerReceiptSummary(BaseModel):
    id: int
    company_id: int
    receipt_number: str
    customer: DimensionRef
    receipt_date: date
    currency_code: str
    amount_minor: int
    payer_reference: str
    status: ReceiptStatus
    journal: JournalLink | None
    recorded_by: UserRef
    approved_by: UserRef | None
    allowed_actions: list[ReceiptAction]


class CustomerReceipt(CustomerReceiptSummary, BankAccountFields):
    receipt_rate: str
    functional_amount_minor: int
    carrying_amount_minor: int
    realised_fx_minor: int
    realised_fx_direction: Literal["gain", "loss", "none"]
    allocations: list[ReceiptAllocation]
    recorded_at: datetime
    submitted_at: datetime | None
    approved_at: datetime | None
    rejected_by: UserRef | None
    rejected_at: datetime | None
    rejection_reason: str | None


class CustomerReceiptPage(BaseModel):
    items: list[CustomerReceiptSummary]
    total: int


class AllocationInput(Body):
    invoice_id: ID
    amount_minor: AMOUNT


class CustomerReceiptCreate(Body):
    company_id: ID
    customer_code: CUSTOMER_CODE
    receipt_date: DAY
    amount_minor: AMOUNT
    currency_code: CURRENCY
    payer_reference: Annotated[T50, Field(min_length=1)]
    # Omitted: the company's operating account in its functional currency. 422
    # `bank_currency_mismatch` / `unknown_bank_account` otherwise.
    bank_account_id: ID | None = None
    number: T30 | None = None
    allocations: Annotated[list[AllocationInput], Field(min_length=1, max_length=200)]


class CustomerReceiptUpdate(CustomerReceiptCreate):
    """Replace the draft's content (all of it, as on create)."""


class AgeingRow(BaseModel):
    invoice_id: int
    invoice_number: str
    invoice_date: date
    due_date: date
    currency_code: str
    days_past_due: int
    bucket: Bucket
    amount_due_minor: int
    received_minor: int
    outstanding_minor: int
    outstanding_functional_minor: int


class AgeingCustomer(BaseModel):
    customer_id: int
    customer_code: str
    customer_name: str
    currency_code: str
    rows: list[AgeingRow]
    bucket_totals_minor: dict[Bucket, int]
    bucket_totals_functional_minor: dict[Bucket, int]
    outstanding_minor: int
    outstanding_functional_minor: int
    retention_held_minor: int
    retention_held_functional_minor: int


class DebtorAgeing(BaseModel):
    company_id: int
    as_at: date
    functional_currency: str
    buckets: list[Bucket]
    customers: list[AgeingCustomer]
    bucket_totals_functional_minor: dict[Bucket, int]
    outstanding_functional_minor: int
    retention_held_functional_minor: int
    retention_note: str


class StatementEntry(BaseModel):
    entry_date: date
    kind: Literal["invoice", "receipt"]
    number: str
    description: str | None
    reference: str | None
    debit_minor: int
    credit_minor: int
    balance_minor: int
    document_id: int


class CustomerStatement(BaseModel):
    customer_id: int
    customer_code: str
    customer_name: str
    currency_code: str
    date_from: date
    date_to: date
    opening_balance_minor: int
    entries: list[StatementEntry]
    closing_balance_minor: int
    retention_held_minor: int
