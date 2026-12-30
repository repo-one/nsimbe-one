"""Supplier invoices (standard and self-billed): duplicate check, three-way match, workflow,
approval posting and the settlement balance."""

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.access.approval_matrix import require_approval
from app.engines.ap._common import (
    INVOICE_ACCOUNT_TYPES,
    MAX_DOCUMENT_LINES,
    MAX_QUANTITY_CENTI,
    as_date,
    as_int,
    audit,
    clean_text,
    counterparty_type,
    err,
    get_company,
    line_value,
    load,
    party_by_code,
    post_journal,
    reason_text,
    require_different_user,
    require_open_period,
    require_status,
    resolve_account,
    resolve_project,
)
from app.engines.carrying import carrying_rate, posted_revaluations
from app.engines.fx_rates import convert, rate_for
from app.engines.ledger.subledger import SubledgerLine
from app.engines.numbering import (
    next_number,
    normalise_supplier_invoice_number,
    validate_number,
)
from app.models import (
    ChartOfAccount,
    Company,
    Contractor,
    ContractorAssignment,
    GoodsReceiptLine,
    JournalLine,
    PaymentBatch,
    PaymentBatchLine,
    Project,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    SupplierCreditNote,
    SupplierInvoice,
    SupplierInvoiceLine,
    SupplierPayment,
    Timesheet,
)

DEAD_STATUSES = ("cancelled", "rejected")
COUNTED_AS_INVOICED = ("approved", "pending_approval")
LIVE_BATCH_EXCLUDED = ("rejected", "cancelled")


@dataclass
class DuplicateCheck:
    exact: SupplierInvoice | None
    possible: list[SupplierInvoice] = field(default_factory=list)


@dataclass
class MatchResult:
    status: str  # matched | variance | not_required
    lines: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"status": self.status, "lines": self.lines}


@dataclass
class ValidatedInvoice:
    company: Company
    party: Supplier | Contractor
    invoice_type: str
    number: str
    normalised: str
    invoice_date: date
    due_date: date
    currency_code: str
    rate: str
    lines: list[dict[str, Any]]
    total_minor: int
    functional_total_minor: int
    description: str | None
    purchase_order: PurchaseOrder | None
    timesheet: Timesheet | None
    duplicate: DuplicateCheck
    match: MatchResult


# ---------------------------------------------------------------------------------------------
# Duplicate check and three-way match
# ---------------------------------------------------------------------------------------------


def check_duplicate_invoice(
    session: Session,
    company_id: int,
    counterparty_code: str,
    number: str,
    amount_minor: int,
    invoice_date: date,
    exclude_id: int | None = None,
) -> DuplicateCheck:
    """Exact duplicate: same counterparty and normalised number on an invoice that is not
    cancelled or rejected. Possible duplicates: same counterparty, amount and date."""
    normalised = normalise_supplier_invoice_number(number)
    base = select(SupplierInvoice).where(
        SupplierInvoice.company_id == company_id,
        SupplierInvoice.counterparty_code == counterparty_code,
        SupplierInvoice.status.not_in(DEAD_STATUSES),
    )
    if exclude_id is not None:
        base = base.where(SupplierInvoice.id != exclude_id)
    exact = session.scalars(base.where(SupplierInvoice.normalised_number == normalised)).first()
    possible = list(
        session.scalars(
            base.where(
                SupplierInvoice.normalised_number != normalised,
                SupplierInvoice.total_minor == amount_minor,
                SupplierInvoice.invoice_date == invoice_date,
            ).order_by(SupplierInvoice.id)
        )
    )
    return DuplicateCheck(exact=exact, possible=possible)


def _match(
    session: Session,
    po: PurchaseOrder | None,
    lines: list[dict[str, Any]],
    exclude_invoice_id: int | None,
) -> MatchResult:
    if po is None:
        return MatchResult("not_required")
    result: list[dict[str, Any]] = []
    running: dict[int, int] = {}
    for index, line in enumerate(lines, start=1):
        line_id = line.get("purchase_order_line_id")
        detail: dict[str, Any] = {
            "line_number": line.get("line_number", index),
            "purchase_order_line_id": line_id,
            "invoiced_centi": line.get("quantity_centi"),
            "invoice_unit_price_minor": line.get("unit_price_minor"),
        }
        if line_id is None:
            detail.update(variance=True, reason="line_not_on_purchase_order")
            result.append(detail)
            continue
        po_line = session.get(PurchaseOrderLine, line_id)
        received = session.scalar(
            select(func.coalesce(func.sum(GoodsReceiptLine.quantity_received_centi), 0)).where(
                GoodsReceiptLine.purchase_order_line_id == line_id
            )
        )
        query = (
            select(func.coalesce(func.sum(SupplierInvoiceLine.quantity_centi), 0))
            .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.supplier_invoice_id)
            .where(
                SupplierInvoiceLine.purchase_order_line_id == line_id,
                SupplierInvoice.status.in_(COUNTED_AS_INVOICED),
            )
        )
        if exclude_invoice_id is not None:
            query = query.where(SupplierInvoice.id != exclude_invoice_id)
        already = session.scalar(query) + running.get(line_id, 0)
        quantity = line["quantity_centi"]
        quantity_variance = quantity - (received - already)
        price_variance = line["unit_price_minor"] - po_line.unit_price_minor
        running[line_id] = running.get(line_id, 0) + quantity
        detail.update(
            po_line_number=po_line.line_number,
            ordered_centi=po_line.quantity_centi,
            received_centi=received,
            already_invoiced_centi=already,
            po_unit_price_minor=po_line.unit_price_minor,
            quantity_variance_centi=quantity_variance,
            price_variance_minor=price_variance,
            value_variance_minor=line["amount_minor"]
            - line_value(quantity, po_line.unit_price_minor),
            variance=quantity_variance != 0 or price_variance != 0,
        )
        result.append(detail)
    status = "variance" if any(item["variance"] for item in result) else "matched"
    return MatchResult(status, result)


def _lines_as_dicts(invoice: SupplierInvoice, session: Session) -> list[dict[str, Any]]:
    rows = session.scalars(
        select(SupplierInvoiceLine)
        .where(SupplierInvoiceLine.supplier_invoice_id == invoice.id)
        .order_by(SupplierInvoiceLine.line_number)
    )
    return [
        {
            "line_number": row.line_number,
            "purchase_order_line_id": row.purchase_order_line_id,
            "quantity_centi": row.quantity_centi,
            "unit_price_minor": row.unit_price_minor,
            "amount_minor": row.amount_minor,
        }
        for row in rows
    ]


def match_purchase_order(session: Session, invoice: SupplierInvoice) -> MatchResult:
    """Three-way match of a saved invoice: per line, quantity variance = invoiced - (received -
    already invoiced) and price variance = invoice unit price - PO unit price. Status `matched`,
    `variance` or `not_required` (no PO). Tolerances are zero."""
    po = (
        session.get(PurchaseOrder, invoice.purchase_order_id) if invoice.purchase_order_id else None
    )
    return _match(session, po, _lines_as_dicts(invoice, session), invoice.id)


# ---------------------------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------------------------


def validate_supplier_invoice(
    session: Session, data: dict[str, Any], *, exclude_id: int | None = None
) -> ValidatedInvoice:
    """Validate and normalise invoice input without writing anything. Hard errors raise
    DocumentError; duplicates and the match are returned for the caller to act on."""
    company = get_company(session, data.get("company_id"))
    invoice_type = data.get("invoice_type", "standard")
    if invoice_type not in ("standard", "self_billed"):
        raise err("invalid_invoice_type", "invoice_type must be standard or self_billed.")
    party = party_by_code(session, company.id, data.get("counterparty_code"))
    if not party.is_active:
        raise err("party_inactive", f"{party.code} is inactive.")
    invoice_date = as_date(data.get("invoice_date"), "Invoice date")
    due = data.get("due_date")
    due_date = (
        as_date(due, "Due date") if due else invoice_date + timedelta(days=party.payment_terms_days)
    )
    if due_date < invoice_date:
        raise err("invalid_date", "The due date is before the invoice date.")

    timesheet = None
    po = None
    if isinstance(party, Contractor) and invoice_type != "self_billed":
        raise err(
            "contractor_requires_self_bill",
            f"{party.code} is a contractor: pay it only through a self-billed invoice "
            "generated from an approved timesheet.",
        )
    if invoice_type == "self_billed":
        if not isinstance(party, Contractor):
            raise err("invalid_party", "A self-billed invoice is for a contractor.")
        timesheet = _check_timesheet(
            session, company.id, party, data.get("timesheet_id"), exclude_id
        )
        if data.get("purchase_order_id"):
            raise err("invalid_purchase_order", "A self-billed invoice has no purchase order.")
        number = data.get("supplier_invoice_number")
        number = (
            validate_number(session, company, "self_bill", number, invoice_date)
            if number and exclude_id is None
            else number or next_number(session, company, "self_bill", invoice_date)
        )
    else:
        if data.get("timesheet_id"):
            raise err("invalid_timesheet", "Only a self-billed invoice links a timesheet.")
        number = data.get("supplier_invoice_number")
    number = clean_text(number, "Supplier invoice number", 40)
    normalised = normalise_supplier_invoice_number(number)  # type: ignore[arg-type]

    currency = party.currency_code
    rate = rate_for(session, currency, company.functional_currency_code, invoice_date)

    if data.get("purchase_order_id"):
        po = session.get(PurchaseOrder, data["purchase_order_id"])
        if po is None or po.company_id != company.id:
            raise err("unknown_purchase_order", "The purchase order does not exist here.")
        if po.status != "approved":
            raise err("po_not_approved", f"{po.po_number} is {po.status}, not approved.")
        if not isinstance(party, Supplier) or po.supplier_id != party.id:
            raise err("po_supplier_mismatch", f"{po.po_number} is for a different supplier.")
        if po.currency_code != currency:
            raise err("po_currency_mismatch", f"{po.po_number} is in {po.currency_code}.")

    lines = _build_lines(session, company.id, data.get("lines"), rate, po)
    if timesheet is not None:
        _check_self_bill_lines(session, timesheet, party, lines)
    total = sum(line["amount_minor"] for line in lines)
    if total > 10**13:
        raise err("invalid_amount", "The invoice total is too large.")
    duplicate = check_duplicate_invoice(
        session,
        company.id,
        party.code,
        number,
        total,
        invoice_date,
        exclude_id,  # type: ignore[arg-type]
    )
    match = _match(session, po, lines, exclude_id)
    return ValidatedInvoice(
        company=company,
        party=party,
        invoice_type=invoice_type,
        number=number,  # type: ignore[arg-type]
        normalised=normalised,
        invoice_date=invoice_date,
        due_date=due_date,
        currency_code=currency,
        rate=rate,
        lines=lines,
        total_minor=total,
        functional_total_minor=convert(total, rate),
        description=clean_text(data.get("description"), "Description", 500, required=False),
        purchase_order=po,
        timesheet=timesheet,
        duplicate=duplicate,
        match=match,
    )


def _check_self_bill_lines(
    session: Session, timesheet: Timesheet, contractor: Contractor, lines: list[dict[str, Any]]
) -> None:
    """A self-bill is exactly the approved hours at the assignment rate, on 5200 and the
    assignment's project: disputed hours can never reach the ledger."""
    assignment = session.get(ContractorAssignment, timesheet.assignment_id)
    if len(lines) != 1:
        raise err("self_bill_lines_invalid", "A self-bill has exactly one line (approved hours).")
    line = lines[0]
    if line["account_code"] != "5200":
        raise err("self_bill_account_invalid", "A self-bill line goes to account 5200.")
    if line["project_id"] != assignment.project_id:
        raise err(
            "self_bill_project_invalid", "The self-bill line must carry the assignment's project."
        )
    if line["quantity_centi"] != timesheet.hours_approved_centi:
        raise err(
            "self_bill_hours_invalid",
            f"The self-bill quantity must be the approved hours "
            f"({timesheet.hours_approved_centi} hundredths); disputed hours are not payable.",
            422,
            approved_centi=timesheet.hours_approved_centi,
        )
    if line["unit_price_minor"] != assignment.hourly_rate_minor:
        raise err(
            "self_bill_rate_invalid",
            f"The self-bill unit price must be the assignment rate "
            f"({assignment.hourly_rate_minor}).",
            422,
        )
    if contractor.currency_code != assignment.currency_code:
        raise err("self_bill_currency_invalid", "The contractor and assignment currencies differ.")


def _check_timesheet(
    session: Session,
    company_id: int,
    contractor: Contractor,
    timesheet_id: Any,
    exclude_id: int | None,
) -> Timesheet:
    timesheet = session.get(Timesheet, timesheet_id) if timesheet_id else None
    if timesheet is None or timesheet.company_id != company_id:
        raise err("timesheet_required", "A self-billed invoice needs a timesheet of this company.")
    assignment = session.get(ContractorAssignment, timesheet.assignment_id)
    if assignment.contractor_id != contractor.id:
        raise err("timesheet_mismatch", "The timesheet belongs to another contractor.")
    if timesheet.status not in ("approved", "partially_approved"):
        raise err("timesheet_not_approved", f"{timesheet.timesheet_number} has no approved hours.")
    existing = select(SupplierInvoice.id).where(SupplierInvoice.timesheet_id == timesheet.id)
    if exclude_id is not None:
        existing = existing.where(SupplierInvoice.id != exclude_id)
    if session.scalars(existing).first() is not None:
        raise err("self_bill_exists", f"{timesheet.timesheet_number} already has a self-bill.", 409)
    return timesheet


def _build_lines(
    session: Session,
    company_id: int,
    raw: Any,
    rate: str,
    po: PurchaseOrder | None,
) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_DOCUMENT_LINES:
        raise err("invalid_lines", f"An invoice takes 1 to {MAX_DOCUMENT_LINES} lines.")
    po_line_ids = (
        set(
            session.scalars(
                select(PurchaseOrderLine.id).where(PurchaseOrderLine.purchase_order_id == po.id)
            )
        )
        if po
        else set()
    )
    lines = []
    for number, line in enumerate(raw, start=1):
        label = f"Line {number}"
        account: ChartOfAccount = resolve_account(
            session, line.get("account_code"), INVOICE_ACCOUNT_TYPES, label
        )
        project: Project | None = resolve_project(session, line.get("project_code"), company_id)
        quantity, price = line.get("quantity_centi"), line.get("unit_price_minor")
        if (quantity is None) != (price is None):
            raise err("invalid_line", f"{label}: give both quantity and unit price, or neither.")
        amount = line.get("amount_minor")
        if quantity is not None:
            quantity = as_int(quantity, f"{label} quantity", maximum=MAX_QUANTITY_CENTI)
            price = as_int(price, f"{label} unit price")
            computed = line_value(quantity, price)
            if amount is not None and amount != computed:
                raise err(
                    "amount_mismatch",
                    f"{label}: amount {amount} is not quantity x unit price ({computed}).",
                )
            amount = computed
        else:
            amount = as_int(amount, f"{label} amount")
        po_line_id = line.get("purchase_order_line_id")
        if po_line_id is not None:
            if po is None:
                raise err("invalid_line", f"{label}: a PO line needs purchase_order_id.")
            if po_line_id not in po_line_ids:
                raise err("unknown_po_line", f"{label}: not a line of {po.po_number}.")
            if quantity is None:
                raise err("invalid_line", f"{label}: a PO-linked line needs quantity and price.")
        lines.append(
            {
                "line_number": number,
                "description": clean_text(line.get("description"), f"{label} description", 200),
                "account_id": account.id,
                "account_code": account.code,
                "project_id": project.id if project else None,
                "project_code": project.code if project else None,
                "purchase_order_line_id": po_line_id,
                "quantity_centi": quantity,
                "unit_price_minor": price,
                "amount_minor": amount,
                "functional_amount_minor": convert(amount, rate),
            }
        )
    return lines


# ---------------------------------------------------------------------------------------------
# Workflow
# ---------------------------------------------------------------------------------------------


def _write_lines(session: Session, invoice: SupplierInvoice, lines: list[dict[str, Any]]) -> None:
    session.execute(
        delete(SupplierInvoiceLine).where(SupplierInvoiceLine.supplier_invoice_id == invoice.id)
    )
    session.flush()
    for line in lines:
        session.add(
            SupplierInvoiceLine(
                supplier_invoice_id=invoice.id,
                line_number=line["line_number"],
                description=line["description"],
                account_id=line["account_id"],
                project_id=line["project_id"],
                purchase_order_line_id=line["purchase_order_line_id"],
                quantity_centi=line["quantity_centi"],
                unit_price_minor=line["unit_price_minor"],
                amount_minor=line["amount_minor"],
                functional_amount_minor=line["functional_amount_minor"],
            )
        )
    session.flush()


def _apply(invoice: SupplierInvoice, v: ValidatedInvoice, duplicate_of: int | None) -> None:
    invoice.supplier_invoice_number = v.number
    invoice.normalised_number = v.normalised
    invoice.invoice_date = v.invoice_date
    invoice.due_date = v.due_date
    invoice.currency_code = v.currency_code
    invoice.exchange_rate = v.rate
    invoice.total_minor = v.total_minor
    invoice.functional_total_minor = v.functional_total_minor
    invoice.description = v.description
    invoice.purchase_order_id = v.purchase_order.id if v.purchase_order else None
    invoice.match_status = v.match.status
    invoice.match_detail_json = json.dumps(v.match.as_dict(), sort_keys=True)
    invoice.possible_duplicate_of_id = duplicate_of


def _reject_exact_duplicate(session: Session, v: ValidatedInvoice, exclude_id: int | None) -> None:
    if v.duplicate.exact is not None:
        existing = v.duplicate.exact
        raise err(
            "duplicate_invoice",
            f"Invoice {v.number} from {v.party.code} already exists ({existing.status}).",
            409,
            existing_invoice_id=existing.id,
            existing_status=existing.status,
        )
    clash = select(SupplierInvoice).where(
        SupplierInvoice.company_id == v.company.id,
        SupplierInvoice.counterparty_code == v.party.code,
        SupplierInvoice.normalised_number == v.normalised,
    )
    if exclude_id is not None:
        clash = clash.where(SupplierInvoice.id != exclude_id)
    found = session.scalars(clash).first()
    if found is not None:  # cancelled or rejected: the database key still holds the number
        raise err(
            "number_in_use",
            f"Invoice number {v.number} from {v.party.code} was used on a {found.status} invoice "
            "and cannot be reused.",
            409,
            existing_invoice_id=found.id,
        )


def create_invoice_draft(session: Session, user_id: int, data: dict[str, Any]) -> SupplierInvoice:
    """A draft supplier invoice (or self-bill). See the module docstring and `validate_supplier_
    invoice` for the data. An exact duplicate is refused (409 `duplicate_invoice`); possible
    duplicates are recorded in `possible_duplicate_of_id`."""
    v = validate_supplier_invoice(session, data)
    _reject_exact_duplicate(session, v, None)
    invoice = SupplierInvoice(
        company_id=v.company.id,
        invoice_type=v.invoice_type,
        supplier_id=v.party.id if isinstance(v.party, Supplier) else None,
        contractor_id=v.party.id if isinstance(v.party, Contractor) else None,
        counterparty_code=v.party.code,
        timesheet_id=v.timesheet.id if v.timesheet else None,
        status="draft",
        prepared_by_user_id=user_id,
        supplier_invoice_number=v.number,
        normalised_number=v.normalised,
        invoice_date=v.invoice_date,
        due_date=v.due_date,
        currency_code=v.currency_code,
        exchange_rate=v.rate,
        total_minor=v.total_minor,
        functional_total_minor=v.functional_total_minor,
    )
    _apply(invoice, v, v.duplicate.possible[0].id if v.duplicate.possible else None)
    session.add(invoice)
    session.flush()
    _write_lines(session, invoice, v.lines)
    audit(
        session,
        user_id,
        v.company.id,
        "supplier_invoice",
        invoice.id,
        "created",
        number=v.number,
        counterparty=v.party.code,
        invoice_type=v.invoice_type,
        total_minor=v.total_minor,
        possible_duplicate_of=invoice.possible_duplicate_of_id,
    )
    return invoice


def update_invoice_draft(
    session: Session, user_id: int, invoice_id: int, data: dict[str, Any]
) -> SupplierInvoice:
    """Change a draft invoice. Omitted fields keep their value; counterparty, company, type and
    timesheet are fixed."""
    invoice = load(session, SupplierInvoice, invoice_id, "Supplier invoice")
    require_status(invoice, "supplier invoice", "draft")
    for key, current in (
        ("company_id", invoice.company_id),
        ("counterparty_code", invoice.counterparty_code),
        ("invoice_type", invoice.invoice_type),
        ("timesheet_id", invoice.timesheet_id),
    ):
        if data.get(key) not in (None, current):
            raise err("immutable_field", f"{key} cannot be changed.")
    merged = {
        "company_id": invoice.company_id,
        "invoice_type": invoice.invoice_type,
        "counterparty_code": invoice.counterparty_code,
        "timesheet_id": invoice.timesheet_id,
        "supplier_invoice_number": invoice.supplier_invoice_number,
        "invoice_date": invoice.invoice_date,
        "due_date": invoice.due_date,
        "description": invoice.description,
        "purchase_order_id": invoice.purchase_order_id,
        "lines": _stored_lines(session, invoice),
    }
    if "invoice_date" in data and "due_date" not in data:
        merged["due_date"] = None
    merged.update({k: v for k, v in data.items() if k in merged})
    v = validate_supplier_invoice(session, merged, exclude_id=invoice.id)
    _reject_exact_duplicate(session, v, invoice.id)
    _apply(invoice, v, v.duplicate.possible[0].id if v.duplicate.possible else None)
    _write_lines(session, invoice, v.lines)
    audit(
        session,
        user_id,
        invoice.company_id,
        "supplier_invoice",
        invoice.id,
        "updated",
        total_minor=v.total_minor,
    )
    return invoice


def _stored_lines(session: Session, invoice: SupplierInvoice) -> list[dict[str, Any]]:
    codes = dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    projects = dict(session.execute(select(Project.id, Project.code)).all())
    return [
        {
            "account_code": codes[row.account_id],
            "description": row.description,
            "project_code": projects.get(row.project_id),
            "purchase_order_line_id": row.purchase_order_line_id,
            "quantity_centi": row.quantity_centi,
            "unit_price_minor": row.unit_price_minor,
            "amount_minor": row.amount_minor,
        }
        for row in session.scalars(
            select(SupplierInvoiceLine)
            .where(SupplierInvoiceLine.supplier_invoice_id == invoice.id)
            .order_by(SupplierInvoiceLine.line_number)
        )
    ]


def _check_match(session: Session, invoice: SupplierInvoice) -> MatchResult:
    if invoice.purchase_order_id:
        po = session.get(PurchaseOrder, invoice.purchase_order_id)
        if po.status != "approved":
            raise err("po_not_approved", f"{po.po_number} is {po.status}, not approved.")
    match = match_purchase_order(session, invoice)
    if match.status == "variance":
        bad = [line for line in match.lines if line["variance"]]
        raise err(
            "match_variance",
            f"The invoice does not match its purchase order and goods receipts "
            f"({len(bad)} line(s) with a variance).",
            422,
            lines=match.lines,
        )
    return match


def submit_invoice(session: Session, user_id: int, invoice_id: int) -> SupplierInvoice:
    invoice = load(session, SupplierInvoice, invoice_id, "Supplier invoice")
    require_status(invoice, "supplier invoice", "draft")
    require_open_period(session, invoice.company_id, invoice.invoice_date)
    match = _check_match(session, invoice)
    invoice.match_status = match.status
    invoice.match_detail_json = json.dumps(match.as_dict(), sort_keys=True)
    invoice.status = "pending_approval"
    invoice.submitted_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        invoice.company_id,
        "supplier_invoice",
        invoice.id,
        "submitted",
        match_status=match.status,
    )
    return invoice


def _journal_description(session: Session, invoice: SupplierInvoice) -> str:
    if invoice.invoice_type == "self_billed":
        timesheet = session.get(Timesheet, invoice.timesheet_id)
        return (
            f"Approved timesheet {timesheet.timesheet_number} / {invoice.supplier_invoice_number}"
        )
    return f"Supplier invoice {invoice.supplier_invoice_number}"


def posted_2100_carrying(session: Session, journal_id: int, *, credit: bool) -> int:
    """The net functional amount a posted journal put on 2100 (residue line included): Cr - Dr
    for an invoice (`credit=True`), Dr - Cr for a credit note."""
    total = 0
    for line in session.scalars(
        select(JournalLine)
        .join(ChartOfAccount, ChartOfAccount.id == JournalLine.account_id)
        .where(JournalLine.journal_id == journal_id, ChartOfAccount.code == "2100")
    ):
        signed = (
            line.functional_amount_minor
            if line.side == ("Cr" if credit else "Dr")
            else -line.functional_amount_minor
        )
        total += signed
    return total


def approve_invoice(session: Session, user_id: int, invoice_id: int) -> SupplierInvoice:
    """Approve (approver differs from preparer) and post: one Dr per line, then Cr 2100."""
    invoice = load(session, SupplierInvoice, invoice_id, "Supplier invoice")
    require_status(invoice, "supplier invoice", "pending_approval")
    require_different_user(
        user_id,
        invoice.prepared_by_user_id,
        "The approver must be a different user from the preparer.",
    )
    require_approval(  # Day 9 approval matrix
        session,
        document_type="ap_invoice",
        company_id=invoice.company_id,
        amount_minor=invoice.functional_total_minor,
        approver_user_id=user_id,
        preparer_user_id=invoice.prepared_by_user_id,
    )
    require_open_period(session, invoice.company_id, invoice.invoice_date)
    match = _check_match(session, invoice)
    party = (
        session.get(Supplier, invoice.supplier_id)
        if invoice.supplier_id
        else session.get(Contractor, invoice.contractor_id)
    )
    kind = counterparty_type(party)
    codes = dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    projects = dict(session.execute(select(Project.id, Project.code)).all())
    journal_lines = [
        SubledgerLine(
            account_code=codes[row.account_id],
            side="Dr",
            currency_code=invoice.currency_code,
            transaction_amount_minor=row.amount_minor,
            exchange_rate=invoice.exchange_rate,
            description=row.description,
            project_code=projects.get(row.project_id),
        )
        for row in session.scalars(
            select(SupplierInvoiceLine)
            .where(SupplierInvoiceLine.supplier_invoice_id == invoice.id)
            .order_by(SupplierInvoiceLine.line_number)
        )
    ]
    journal_lines.append(
        SubledgerLine(
            account_code="2100",
            side="Cr",
            currency_code=invoice.currency_code,
            transaction_amount_minor=invoice.total_minor,
            exchange_rate=invoice.exchange_rate,
            description=f"Invoice {invoice.supplier_invoice_number}",
            counterparty_type=kind,
            counterparty_code=invoice.counterparty_code,
            reference=invoice.supplier_invoice_number,
        )
    )
    journal = post_journal(
        session,
        company_id=invoice.company_id,
        source="ap_invoice",
        source_reference=invoice.supplier_invoice_number,
        gl_date=invoice.invoice_date,
        description=_journal_description(session, invoice),
        lines=journal_lines,
        prepared_by_user_id=invoice.prepared_by_user_id,
        approved_by_user_id=user_id,
        posted_by_user_id=user_id,
    )
    invoice.match_status = match.status
    invoice.match_detail_json = json.dumps(match.as_dict(), sort_keys=True)
    invoice.functional_total_minor = posted_2100_carrying(session, journal.id, credit=True)
    invoice.status = "approved"
    invoice.approved_by_user_id = user_id
    invoice.approved_at = utc_now()
    invoice.journal_id = journal.id
    session.flush()
    audit(
        session,
        user_id,
        invoice.company_id,
        "supplier_invoice",
        invoice.id,
        "approved",
        journal_number=journal.journal_number,
        total_minor=invoice.total_minor,
    )
    return invoice


def reject_invoice(session: Session, user_id: int, invoice_id: int, reason: str) -> SupplierInvoice:
    invoice = load(session, SupplierInvoice, invoice_id, "Supplier invoice")
    require_status(invoice, "supplier invoice", "pending_approval")
    reason = reason_text(reason)
    invoice.status = "rejected"
    invoice.rejected_by_user_id = user_id
    invoice.rejected_at = utc_now()
    invoice.rejection_reason = reason
    session.flush()
    audit(
        session,
        user_id,
        invoice.company_id,
        "supplier_invoice",
        invoice.id,
        "rejected",
        reason=reason,
    )
    return invoice


def cancel_invoice(session: Session, user_id: int, invoice_id: int) -> SupplierInvoice:
    invoice = load(session, SupplierInvoice, invoice_id, "Supplier invoice")
    require_status(invoice, "supplier invoice", "draft", "rejected")
    invoice.status = "cancelled"
    invoice.cancelled_at = utc_now()
    session.flush()
    audit(session, user_id, invoice.company_id, "supplier_invoice", invoice.id, "cancelled")
    return invoice


# ---------------------------------------------------------------------------------------------
# Settlement balance
# ---------------------------------------------------------------------------------------------


def live_batch_ids_for(
    session: Session, *, invoice_id: int | None = None, credit_note_id: int | None = None
) -> list[int]:
    query = (
        select(PaymentBatch.id)
        .join(SupplierPayment, SupplierPayment.payment_batch_id == PaymentBatch.id)
        .join(PaymentBatchLine, PaymentBatchLine.supplier_payment_id == SupplierPayment.id)
        .where(PaymentBatch.status.not_in(LIVE_BATCH_EXCLUDED))
    )
    if invoice_id is not None:
        query = query.where(PaymentBatchLine.supplier_invoice_id == invoice_id)
    if credit_note_id is not None:
        query = query.where(PaymentBatchLine.supplier_credit_note_id == credit_note_id)
    return list(session.scalars(query))


def _released_sum(session: Session, column, where) -> int:
    return (
        session.scalar(
            select(func.coalesce(func.sum(column), 0))
            .select_from(PaymentBatchLine)
            .join(SupplierPayment, SupplierPayment.id == PaymentBatchLine.supplier_payment_id)
            .join(PaymentBatch, PaymentBatch.id == SupplierPayment.payment_batch_id)
            .where(PaymentBatch.status == "released", where)
        )
        or 0
    )


def uncleared_credit_notes(session: Session, invoice_id: int) -> list[SupplierCreditNote]:
    """Approved credit notes against the invoice that no released payment has cleared yet."""
    cleared = (
        select(PaymentBatchLine.supplier_credit_note_id)
        .join(SupplierPayment, SupplierPayment.id == PaymentBatchLine.supplier_payment_id)
        .join(PaymentBatch, PaymentBatch.id == SupplierPayment.payment_batch_id)
        .where(
            PaymentBatch.status == "released", PaymentBatchLine.supplier_credit_note_id.is_not(None)
        )
    )
    return list(
        session.scalars(
            select(SupplierCreditNote)
            .where(
                SupplierCreditNote.supplier_invoice_id == invoice_id,
                SupplierCreditNote.status == "approved",
                SupplierCreditNote.id.not_in(cleared),
            )
            .order_by(SupplierCreditNote.id)
        )
    )


def calculate_invoice_balance(
    session: Session, invoice_id: int, carrying_as_at: date | None = None
) -> dict[str, Any]:
    """total, credited (approved credit notes), paid (cash settled by released payments), open
    amount (transaction currency) and open carrying (functional), and `payment_status`:
    unpaid | in_batch | paid | credited.

    Carrying amount (Day 5, AC4): `open_carrying_minor` = functional total - the adjustments of
    POSTED revaluation lines linked to the invoice (Dr +, so a credit adjustment makes the
    liability grow) - the carrying of its approved credit notes (functional amount + their own
    posted revaluation adjustments) - carrying cleared by released payments. It is also returned
    as `carrying_amount_minor`, with `revaluation_adjustment_minor` (the invoice's own, Dr +),
    `carrying_rate` (closing rate of the latest posted revaluation, else the invoice rate) and
    `last_revaluation` (dict or None). AP settles in full only: a payment clears the whole open
    carrying amount. `carrying_as_at` ignores revaluations dated after it (a settlement passes its
    own GL date)."""
    invoice = load(session, SupplierInvoice, invoice_id, "Supplier invoice")
    notes = list(
        session.scalars(
            select(SupplierCreditNote).where(
                SupplierCreditNote.supplier_invoice_id == invoice.id,
                SupplierCreditNote.status == "approved",
            )
        )
    )
    credited = sum(note.amount_minor for note in notes)
    credited_functional = sum(
        note.functional_amount_minor
        + posted_revaluations(session, supplier_credit_note_id=note.id, as_at=carrying_as_at)[0]
        for note in notes
    )
    adjustment, last = posted_revaluations(
        session, supplier_invoice_id=invoice.id, as_at=carrying_as_at
    )
    inv_lines = PaymentBatchLine.supplier_invoice_id == invoice.id
    note_ids = [note.id for note in notes]
    note_lines = PaymentBatchLine.supplier_credit_note_id.in_(note_ids or [-1])
    settled = _released_sum(session, PaymentBatchLine.amount_minor, inv_lines)
    settled_carrying = _released_sum(session, PaymentBatchLine.carrying_minor, inv_lines)
    cleared = _released_sum(session, PaymentBatchLine.amount_minor, note_lines)
    cleared_carrying = _released_sum(session, PaymentBatchLine.carrying_minor, note_lines)
    paid = settled - cleared
    approved = invoice.status == "approved"
    open_minor = invoice.total_minor - credited - paid if approved else invoice.total_minor
    open_carrying = (
        invoice.functional_total_minor
        - adjustment
        - credited_functional
        - (settled_carrying - cleared_carrying)
        if approved
        else invoice.functional_total_minor
    )
    in_batch = bool(live_batch_ids_for(session, invoice_id=invoice.id))
    if approved and open_minor == 0:
        status = "paid" if paid > 0 else "credited"
    elif in_batch:
        status = "in_batch"
    else:
        status = "unpaid"
    return {
        "invoice_id": invoice.id,
        "currency_code": invoice.currency_code,
        "total_minor": invoice.total_minor,
        "credited_minor": credited,
        "paid_minor": paid,
        "open_minor": open_minor,
        "functional_total_minor": invoice.functional_total_minor,
        "open_carrying_minor": open_carrying,
        "carrying_amount_minor": open_carrying,
        "revaluation_adjustment_minor": adjustment,
        "carrying_rate": carrying_rate(last, invoice.exchange_rate),
        "last_revaluation": last.as_dict() if last else None,
        "in_live_batch": in_batch,
        "payment_status": status,
    }


def calculate_credit_note_carrying(
    session: Session, credit_note_id: int, carrying_as_at: date | None = None
) -> dict[str, Any]:
    """Carrying amount of a supplier credit note (AC4): functional amount + the adjustments of
    POSTED revaluation lines linked to it (Dr +: a credit note is a debit balance on 2100) -
    carrying cleared by a released payment. 0 once its payment is released. `carrying_rate` and
    `last_revaluation` as for invoices."""
    note = load(session, SupplierCreditNote, credit_note_id, "Supplier credit note")
    adjustment, last = posted_revaluations(
        session, supplier_credit_note_id=note.id, as_at=carrying_as_at
    )
    cleared = _released_sum(
        session,
        PaymentBatchLine.carrying_minor,
        PaymentBatchLine.supplier_credit_note_id == note.id,
    )
    approved = note.status == "approved"
    carrying = note.functional_amount_minor + adjustment - cleared if approved else 0
    return {
        "credit_note_id": note.id,
        "currency_code": note.currency_code,
        "amount_minor": note.amount_minor,
        "functional_amount_minor": note.functional_amount_minor,
        "revaluation_adjustment_minor": adjustment,
        "carrying_amount_minor": carrying,
        "carrying_rate": carrying_rate(last, note.exchange_rate),
        "last_revaluation": last.as_dict() if last else None,
    }
