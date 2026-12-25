"""Document numbers, party codes and supplier invoice number normalisation (Day 3 plan).

Organisation-issued numbers have one format per document type and company prefix (UK, EU, ME):

    purchase_order      PO-UK-{YYYY}-{NNNN}     goods_receipt       GRN-UK-{YYYY}-{NNNN}
    payment_batch       PB-UK-{YYYY}-{NNNN}     supplier_payment    PAY-UK-{NNNN}
    customer_invoice    INV-UK-{NNNN}           customer_receipt    RCT-UK-{NNNN}
    contractor_assignment ASG-UK-{YYYY}-{NNN}   timesheet           TS-UK-{YYYY}-{NNNN}
    self_bill           SB-UK-{YYYY}-{NNNN}

`{YYYY}` is the year of the document date; `{NNNN}` / `{NNN}` is at least 4 / 3 digits (zero
padded, more digits are fine once a series passes 9999), never zero. A series is one prefix and one
year (or just the prefix when the format has no year). The next number is 1 + the highest number
already used in the series, whatever its status, so a user-supplied number (continuing numbering
from a previous system) moves the series on.
"""

import re
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.ledger.service import ENTITY_PREFIXES
from app.models import (
    Company,
    ContractorAssignment,
    CustomerInvoice,
    CustomerReceipt,
    GoodsReceipt,
    PaymentBatch,
    PurchaseOrder,
    SupplierInvoice,
    SupplierPayment,
    Timesheet,
)

MAX_SUPPLIER_NUMBER_LENGTH = 40
MAX_DIGITS = 8


@dataclass(frozen=True)
class NumberSpec:
    label: str
    series: str  # e.g. "PO"
    year_scoped: bool
    min_digits: int
    column: object  # the number column of the table that stores the numbers
    only_where: object | None = None  # extra filter (self-bills share a table with invoices)


NUMBER_SPECS: dict[str, NumberSpec] = {
    "purchase_order": NumberSpec("purchase order", "PO", True, 4, PurchaseOrder.po_number),
    "goods_receipt": NumberSpec("goods receipt", "GRN", True, 4, GoodsReceipt.grn_number),
    "payment_batch": NumberSpec("payment batch", "PB", True, 4, PaymentBatch.batch_number),
    "supplier_payment": NumberSpec(
        "supplier payment", "PAY", False, 4, SupplierPayment.payment_number
    ),
    "customer_invoice": NumberSpec(
        "customer invoice", "INV", False, 4, CustomerInvoice.invoice_number
    ),
    "customer_receipt": NumberSpec(
        "customer receipt", "RCT", False, 4, CustomerReceipt.receipt_number
    ),
    "contractor_assignment": NumberSpec(
        "contractor assignment", "ASG", True, 3, ContractorAssignment.assignment_number
    ),
    "timesheet": NumberSpec("timesheet", "TS", True, 4, Timesheet.timesheet_number),
    "self_bill": NumberSpec(
        "self-billed invoice",
        "SB",
        True,
        4,
        SupplierInvoice.supplier_invoice_number,
        SupplierInvoice.invoice_type == "self_billed",
    ),
}

_PARTY_CODE = re.compile(r"^(SUP|CUS|CON)-([A-Z]{2})-([A-Z0-9]{2,12})\Z")
_PARTY_KINDS = {"SUP": "supplier", "CUS": "customer", "CON": "contractor"}
_INVOICE_NUMBER_NOISE = re.compile(r"[\s\-/.]+")


def _error(code: str, message: str, http_status: int, **extra) -> DocumentError:
    return DocumentError(code, message, http_status, extra)


def _spec(doc_type: str) -> NumberSpec:
    spec = NUMBER_SPECS.get(doc_type)
    if spec is None:
        raise _error(
            "unknown_document_type",
            f"Document type {doc_type!r} has no number series; use one of "
            f"{', '.join(NUMBER_SPECS)}.",
            500,
        )
    return spec


def _prefix(session: Session, company: Company | int) -> str:
    if not isinstance(company, Company):
        found = session.get(Company, company)
        if found is None:
            raise _error("not_found", "Company not found.", 404)
        company = found
    prefix = ENTITY_PREFIXES.get(company.code)
    if prefix is None:
        raise _error(
            "journal_series_missing", f"No document number prefix for company {company.code}.", 500
        )
    return prefix


def number_format(spec: NumberSpec, prefix: str, year: int | None = None) -> str:
    """The pattern of a number, for messages: PO-UK-2026-NNNN."""
    middle = f"{year if year is not None else 'YYYY'}-" if spec.year_scoped else ""
    return f"{spec.series}-{prefix}-{middle}{'N' * spec.min_digits}"


def _pattern(spec: NumberSpec, prefix: str, year: int | None) -> re.Pattern:
    """Group 1 is the sequence digits. `year` None accepts any 4-digit year."""
    year_part = ""
    if spec.year_scoped:
        year_part = (str(year) if year is not None else r"\d{4}") + "-"
    digits = rf"(\d{{{spec.min_digits},{MAX_DIGITS}}})"
    return re.compile(rf"^{spec.series}-{prefix}-{year_part}{digits}\Z")


def next_number(session: Session, company: Company | int, doc_type: str, on: date) -> str:
    """1 + the highest number used in the series (company prefix, year of `on`), zero padded."""
    spec = _spec(doc_type)
    prefix = _prefix(session, company)
    head = f"{spec.series}-{prefix}-" + (f"{on.year}-" if spec.year_scoped else "")
    query = select(spec.column).where(spec.column.like(f"{head}%"))
    if spec.only_where is not None:
        query = query.where(spec.only_where)
    pattern = _pattern(spec, prefix, on.year)
    highest = 0
    for number in session.scalars(query):
        match = pattern.match(number)
        if match:
            highest = max(highest, int(match.group(1)))
    return f"{head}{highest + 1:0{spec.min_digits}d}"


def validate_number(
    session: Session, company: Company | int, doc_type: str, number: str, on: date
) -> str:
    """Check a user-supplied number: format, company prefix, year of `on`, and not yet used.

    Returns the number. 422 `invalid_number` (format, prefix or year mismatch) or 409
    `number_in_use`.
    """
    spec = _spec(doc_type)
    prefix = _prefix(session, company)
    expected = number_format(spec, prefix, on.year)
    if not isinstance(number, str) or not _pattern(spec, prefix, None).match(number):
        raise _error(
            "invalid_number",
            f"The {spec.label} number must look like {expected} "
            f"({spec.series}-{prefix}-...), got {number!r}.",
            422,
            expected_format=expected,
        )
    digits = int(number.rsplit("-", 1)[1])
    if digits == 0:
        raise _error("invalid_number", f"The {spec.label} number cannot be zero ({number}).", 422)
    if spec.year_scoped and number.split("-")[2] != str(on.year):
        raise _error(
            "invalid_number",
            f"The year in {number} does not match the document date year {on.year}; "
            f"expected {expected}.",
            422,
            expected_format=expected,
        )
    query = select(spec.column).where(spec.column == number)
    if spec.only_where is not None:
        query = query.where(spec.only_where)
    if session.scalars(query).first() is not None:
        raise _error("number_in_use", f"The {spec.label} number {number} is already in use.", 409)
    return number


def validate_party_code(code: str, kind: str | None = None) -> str:
    """`SUP|CUS|CON-{CC}-{X}` (CC 2 letters, X 2-12 of A-Z0-9); `kind` optionally pins the type."""
    match = _PARTY_CODE.match(code) if isinstance(code, str) else None
    if match is None:
        raise _error(
            "invalid_party_code",
            f"Party code {code!r} must look like SUP-DE-RHEIN: SUP, CUS or CON, a 2-letter "
            "country code, then 2 to 12 capital letters or digits.",
            422,
        )
    actual = _PARTY_KINDS[match.group(1)]
    if kind is not None and actual != kind:
        raise _error(
            "invalid_party_code",
            f"Party code {code} is a {actual} code; a {kind} code is required.",
            422,
        )
    return code


def normalise_supplier_invoice_number(number: str) -> str:
    """Upper case with spaces, hyphens, slashes and dots removed (the duplicate-check form)."""
    if not isinstance(number, str) or not number.strip():
        raise _error("invalid_number", "The supplier invoice number is required.", 422)
    if len(number) > MAX_SUPPLIER_NUMBER_LENGTH:
        raise _error(
            "invalid_number",
            f"The supplier invoice number is at most {MAX_SUPPLIER_NUMBER_LENGTH} characters.",
            422,
        )
    normalised = _INVOICE_NUMBER_NOISE.sub("", number).upper()
    if not normalised:
        raise _error("invalid_number", "The supplier invoice number has no usable characters.", 422)
    return normalised
