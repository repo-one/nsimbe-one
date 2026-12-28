"""Purchase orders, goods receipts and the PO position (ordered, received, invoiced, open)."""

from datetime import date
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.ap._common import (
    LINE_ACCOUNT_TYPES,
    MAX_DOCUMENT_LINES,
    MAX_QUANTITY_CENTI,
    as_date,
    as_int,
    audit,
    clean_text,
    err,
    get_company,
    line_value,
    load,
    reason_text,
    require_different_user,
    require_status,
    resolve_account,
    resolve_project,
)
from app.engines.numbering import next_number, validate_number
from app.models import (
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from app.models.procurement import UNITS

LIVE_INVOICE_STATUSES = ("pending_approval", "approved")


def _supplier_for(session: Session, company_id: int, data: dict[str, Any]) -> Supplier:
    if data.get("supplier_id") is not None:
        supplier = session.get(Supplier, data["supplier_id"])
    else:
        supplier = session.scalars(
            select(Supplier).where(Supplier.code == data.get("supplier_code"))
        ).first()
    if supplier is None or supplier.company_id != company_id:
        raise err("unknown_counterparty", "The supplier does not exist in this company.")
    if not supplier.is_active:
        raise err("party_inactive", f"Supplier {supplier.code} is inactive.")
    return supplier


def _build_lines(session: Session, company_id: int, lines: Any) -> list[dict[str, Any]]:
    if not isinstance(lines, list) or not 1 <= len(lines) <= MAX_DOCUMENT_LINES:
        raise err("invalid_lines", f"A purchase order takes 1 to {MAX_DOCUMENT_LINES} lines.")
    built = []
    for number, line in enumerate(lines, start=1):
        label = f"Line {number}"
        account = resolve_account(session, line.get("account_code"), LINE_ACCOUNT_TYPES, label)
        project = resolve_project(session, line.get("project_code"), company_id)
        quantity = as_int(
            line.get("quantity_centi"), f"{label} quantity", maximum=MAX_QUANTITY_CENTI
        )
        price = as_int(line.get("unit_price_minor"), f"{label} unit price")
        unit = line.get("unit")
        if unit not in UNITS:
            raise err("invalid_unit", f"{label}: unit must be one of {', '.join(UNITS)}.")
        built.append(
            {
                "line_number": number,
                "description": clean_text(line.get("description"), f"{label} description", 200),
                "account_id": account.id,
                "project_id": project.id if project else None,
                "quantity_centi": quantity,
                "unit": unit,
                "unit_price_minor": price,
                "amount_minor": line_value(quantity, price),
            }
        )
    return built


def _write_lines(session: Session, po: PurchaseOrder, built: list[dict[str, Any]]) -> None:
    session.execute(delete(PurchaseOrderLine).where(PurchaseOrderLine.purchase_order_id == po.id))
    session.flush()
    for line in built:
        session.add(PurchaseOrderLine(purchase_order_id=po.id, **line))
    po.total_minor = sum(line["amount_minor"] for line in built)
    session.flush()


def create_po_draft(
    session: Session, user_id: int, data: dict[str, Any], *, requisition_id: int | None = None
) -> PurchaseOrder:
    """A draft PO. data: company_id, supplier_code (or supplier_id), order_date,
    expected_delivery_date?, description?, number? (blank = next in the series), lines [description,
    account_code, project_code?, quantity_centi, unit, unit_price_minor]. Currency = supplier's.
    `requisition_id` (keyword only, never read from `data`) is the requisition conversion's."""
    company = get_company(session, data.get("company_id"))
    supplier = _supplier_for(session, company.id, data)
    order_date = as_date(data.get("order_date"), "Order date")
    expected = data.get("expected_delivery_date")
    expected = as_date(expected, "Expected delivery date") if expected else None
    if expected and expected < order_date:
        raise err("invalid_date", "The expected delivery date is before the order date.")
    built = _build_lines(session, company.id, data.get("lines"))
    number = data.get("number")
    number = (
        validate_number(session, company, "purchase_order", number, order_date)
        if number
        else next_number(session, company, "purchase_order", order_date)
    )
    po = PurchaseOrder(
        company_id=company.id,
        po_number=number,
        supplier_id=supplier.id,
        order_date=order_date,
        expected_delivery_date=expected,
        currency_code=supplier.currency_code,
        description=clean_text(data.get("description"), "Description", 500, required=False),
        status="draft",
        prepared_by_user_id=user_id,
        # Day 7: the column is immutable once the row exists (trigger), so it is given at insert.
        requisition_id=requisition_id,
    )
    session.add(po)
    session.flush()
    _write_lines(session, po, built)
    audit(
        session,
        user_id,
        company.id,
        "purchase_order",
        po.id,
        "created",
        po_number=number,
        supplier=supplier.code,
        total_minor=po.total_minor,
        **({"requisition_id": po.requisition_id} if po.requisition_id else {}),
    )
    return po


def update_po_draft(
    session: Session, user_id: int, po_id: int, data: dict[str, Any]
) -> PurchaseOrder:
    """Change a draft PO (supplier, dates, description, lines). The number and company are fixed."""
    po = load(session, PurchaseOrder, po_id, "Purchase order")
    require_status(po, "purchase order", "draft")
    if data.get("company_id") not in (None, po.company_id):
        raise err("immutable_field", "company_id cannot be changed.")
    if data.get("number") not in (None, po.po_number):
        raise err("immutable_field", "The PO number cannot be changed.")
    if "supplier_code" in data or "supplier_id" in data:
        supplier = _supplier_for(session, po.company_id, data)
        po.supplier_id = supplier.id
        po.currency_code = supplier.currency_code
    if "order_date" in data:
        order_date = as_date(data["order_date"], "Order date")
        if order_date.year != po.order_date.year:
            raise err("invalid_date", "The order date year must match the year of the PO number.")
        po.order_date = order_date
    if "expected_delivery_date" in data:
        value = data["expected_delivery_date"]
        po.expected_delivery_date = as_date(value, "Expected delivery date") if value else None
    if po.expected_delivery_date and po.expected_delivery_date < po.order_date:
        raise err("invalid_date", "The expected delivery date is before the order date.")
    if "description" in data:
        po.description = clean_text(data["description"], "Description", 500, required=False)
    if "lines" in data:
        _write_lines(session, po, _build_lines(session, po.company_id, data["lines"]))
    session.flush()
    audit(session, user_id, po.company_id, "purchase_order", po.id, "updated")
    return po


def submit_po(session: Session, user_id: int, po_id: int) -> PurchaseOrder:
    po = load(session, PurchaseOrder, po_id, "Purchase order")
    require_status(po, "purchase order", "draft")
    if po.total_minor <= 0:
        raise err("empty_document", "A purchase order needs at least one line to be submitted.")
    po.status = "pending_approval"
    po.submitted_at = utc_now()
    session.flush()
    audit(session, user_id, po.company_id, "purchase_order", po.id, "submitted")
    return po


def approve_po(session: Session, user_id: int, po_id: int) -> PurchaseOrder:
    po = load(session, PurchaseOrder, po_id, "Purchase order")
    require_status(po, "purchase order", "pending_approval")
    require_different_user(
        user_id, po.prepared_by_user_id, "The approver must be a different user from the preparer."
    )
    po.status = "approved"
    po.approved_by_user_id = user_id
    po.approved_at = utc_now()
    session.flush()
    audit(session, user_id, po.company_id, "purchase_order", po.id, "approved")
    return po


def reject_po(session: Session, user_id: int, po_id: int, reason: str) -> PurchaseOrder:
    po = load(session, PurchaseOrder, po_id, "Purchase order")
    require_status(po, "purchase order", "pending_approval")
    reason = reason_text(reason)
    po.status = "rejected"
    po.rejected_by_user_id = user_id
    po.rejected_at = utc_now()
    po.rejection_reason = reason
    session.flush()
    audit(session, user_id, po.company_id, "purchase_order", po.id, "rejected", reason=reason)
    return po


def cancel_po(session: Session, user_id: int, po_id: int) -> PurchaseOrder:
    """Cancel a draft, pending or approved PO. An approved PO with goods receipts or live invoices
    cannot be cancelled."""
    po = load(session, PurchaseOrder, po_id, "Purchase order")
    require_status(po, "purchase order", "draft", "pending_approval", "approved")
    if po.status == "approved":
        received = session.scalars(
            select(GoodsReceipt.id).where(GoodsReceipt.purchase_order_id == po.id)
        ).first()
        invoiced = session.scalars(
            select(SupplierInvoice.id).where(
                SupplierInvoice.purchase_order_id == po.id,
                SupplierInvoice.status.in_(("draft", *LIVE_INVOICE_STATUSES)),
            )
        ).first()
        if received is not None or invoiced is not None:
            raise err(
                "po_in_use",
                "The purchase order has goods receipts or open invoices and cannot be cancelled.",
                409,
            )
    po.status = "cancelled"
    po.cancelled_at = utc_now()
    session.flush()
    audit(session, user_id, po.company_id, "purchase_order", po.id, "cancelled")
    return po


def _received_by_line(session: Session, po_id: int) -> dict[int, int]:
    rows = session.execute(
        select(
            GoodsReceiptLine.purchase_order_line_id,
            func.coalesce(func.sum(GoodsReceiptLine.quantity_received_centi), 0),
        )
        .join(GoodsReceipt, GoodsReceipt.id == GoodsReceiptLine.goods_receipt_id)
        .where(GoodsReceipt.purchase_order_id == po_id)
        .group_by(GoodsReceiptLine.purchase_order_line_id)
    )
    return {line_id: quantity for line_id, quantity in rows}


def record_goods_receipt(
    session: Session,
    user_id: int,
    po_id: int,
    receipt_date: date,
    lines: list[dict[str, Any]],
    number: str | None = None,
    delivery_reference: str | None = None,
    notes: str | None = None,
) -> GoodsReceipt:
    """Record goods against an approved PO. Each line: `purchase_order_line_id` (or `line_number`)
    and `quantity_received_centi`. Cumulative received may not exceed ordered (422 over_receipt)."""
    po = load(session, PurchaseOrder, po_id, "Purchase order")
    require_status(po, "purchase order", "approved")
    receipt_date = as_date(receipt_date, "Receipt date")
    if receipt_date < po.order_date:
        raise err("invalid_date", "The receipt date is before the purchase order date.")
    if not isinstance(lines, list) or not lines:
        raise err("invalid_lines", "A goods receipt needs at least one line.")
    po_lines = {
        line.id: line
        for line in session.scalars(
            select(PurchaseOrderLine).where(PurchaseOrderLine.purchase_order_id == po.id)
        )
    }
    by_number = {line.line_number: line for line in po_lines.values()}
    received = _received_by_line(session, po.id)
    picked: dict[int, int] = {}
    for index, line in enumerate(lines, start=1):
        key = line.get("purchase_order_line_id")
        po_line = po_lines.get(key) if key is not None else by_number.get(line.get("line_number"))
        if po_line is None:
            raise err("unknown_po_line", f"Receipt line {index} is not a line of {po.po_number}.")
        quantity = as_int(
            line.get("quantity_received_centi", line.get("quantity_centi")),
            f"Receipt line {index} quantity",
            maximum=MAX_QUANTITY_CENTI,
        )
        if po_line.id in picked:
            raise err("duplicate_line", f"PO line {po_line.line_number} appears twice.")
        picked[po_line.id] = quantity
    over = [
        {
            "line_number": po_lines[line_id].line_number,
            "ordered_centi": po_lines[line_id].quantity_centi,
            "already_received_centi": received.get(line_id, 0),
            "receiving_centi": quantity,
        }
        for line_id, quantity in picked.items()
        if received.get(line_id, 0) + quantity > po_lines[line_id].quantity_centi
    ]
    if over:
        raise err(
            "over_receipt",
            "Cumulative received quantity cannot exceed the ordered quantity "
            f"(PO line {over[0]['line_number']}).",
            422,
            lines=over,
        )
    company = get_company(session, po.company_id)
    number = (
        validate_number(session, company, "goods_receipt", number, receipt_date)
        if number
        else next_number(session, company, "goods_receipt", receipt_date)
    )
    receipt = GoodsReceipt(
        company_id=po.company_id,
        grn_number=number,
        purchase_order_id=po.id,
        received_date=receipt_date,
        received_by_user_id=user_id,
        delivery_reference=clean_text(delivery_reference, "Delivery reference", 50, required=False),
        notes=clean_text(notes, "Notes", 500, required=False),
    )
    session.add(receipt)
    session.flush()
    for line_id, quantity in picked.items():
        session.add(
            GoodsReceiptLine(
                goods_receipt_id=receipt.id,
                purchase_order_line_id=line_id,
                quantity_received_centi=quantity,
            )
        )
    session.flush()
    audit(
        session,
        user_id,
        po.company_id,
        "goods_receipt",
        receipt.id,
        "created",
        grn_number=number,
        po_number=po.po_number,
        quantity_centi=sum(picked.values()),
    )
    return receipt


def po_position(session: Session, po_id: int) -> dict[str, Any]:
    """Per line ordered / received / invoiced (approved invoices) / open (uninvoiced) quantity and
    value, and the PO totals. Open quantity = ordered - invoiced; open value = line value -
    approved invoice line value matched to the line."""
    po = load(session, PurchaseOrder, po_id, "Purchase order")
    received = _received_by_line(session, po.id)
    invoiced_rows = session.execute(
        select(
            SupplierInvoiceLine.purchase_order_line_id,
            func.coalesce(func.sum(SupplierInvoiceLine.quantity_centi), 0),
            func.coalesce(func.sum(SupplierInvoiceLine.amount_minor), 0),
        )
        .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.supplier_invoice_id)
        .where(
            SupplierInvoice.status == "approved",
            SupplierInvoiceLine.purchase_order_line_id.in_(
                select(PurchaseOrderLine.id).where(PurchaseOrderLine.purchase_order_id == po.id)
            ),
        )
        .group_by(SupplierInvoiceLine.purchase_order_line_id)
    )
    invoiced = {line_id: (quantity, amount) for line_id, quantity, amount in invoiced_rows}
    lines = []
    for line in session.scalars(
        select(PurchaseOrderLine)
        .where(PurchaseOrderLine.purchase_order_id == po.id)
        .order_by(PurchaseOrderLine.line_number)
    ):
        got = received.get(line.id, 0)
        quantity_invoiced, amount_invoiced = invoiced.get(line.id, (0, 0))
        lines.append(
            {
                "line_id": line.id,
                "line_number": line.line_number,
                "description": line.description,
                "unit": line.unit,
                "unit_price_minor": line.unit_price_minor,
                "ordered_centi": line.quantity_centi,
                "received_centi": got,
                "invoiced_centi": quantity_invoiced,
                "open_centi": line.quantity_centi - quantity_invoiced,
                "ordered_minor": line.amount_minor,
                "received_minor": line_value(got, line.unit_price_minor),
                "invoiced_minor": amount_invoiced,
                "open_minor": line.amount_minor - amount_invoiced,
            }
        )
    return {
        "purchase_order_id": po.id,
        "po_number": po.po_number,
        "currency_code": po.currency_code,
        "status": po.status,
        "lines": lines,
        "totals": {
            "ordered_minor": sum(line["ordered_minor"] for line in lines),
            "received_minor": sum(line["received_minor"] for line in lines),
            "invoiced_minor": sum(line["invoiced_minor"] for line in lines),
            "open_minor": sum(line["open_minor"] for line in lines),
        },
    }


__all__ = [
    "approve_po",
    "cancel_po",
    "create_po_draft",
    "po_position",
    "record_goods_receipt",
    "reject_po",
    "submit_po",
    "update_po_draft",
]
