"""Purchase requisitions (Day 7 AC9): an employee's request, approved by a budget holder and
converted into a Day 3 DRAFT purchase order.

A requisition posts nothing and is not a commitment (Day 6 commitments count approved POs only;
the draft PO this creates follows the Day 3 PO workflow unchanged). Amounts are in the company's
functional currency (stated); conversion refuses a supplier that trades in another currency
rather than relabel the amounts.

Workflow: draft -> pending_approval -> approved -> converted, or rejected / cancelled. The approver
must differ from the requester (engine, and a CHECK). Every call writes an audit row and raises
`DocumentError` before it changes anything; the caller owns the transaction. Line validation is the
PO engine's (`purchase_orders._build_lines`), so a requisition line is exactly what a PO line is.
"""

from collections.abc import Mapping
from datetime import date
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.ap._common import (
    as_date,
    audit,
    clean_text,
    err,
    get_company,
    load,
    reason_text,
    require_different_user,
    require_status,
)
from app.engines.ap.purchase_orders import _build_lines, create_po_draft
from app.engines.ar.common import require_user
from app.engines.ledger.service import ENTITY_PREFIXES
from app.models import (
    ChartOfAccount,
    Project,
    PurchaseOrder,
    PurchaseRequisition,
    PurchaseRequisitionLine,
    Supplier,
)

ENTITY = "purchase_requisition"


def _next_number(session: Session, company_id: int, on: date) -> str:
    company = get_company(session, company_id)
    head = f"REQ-{ENTITY_PREFIXES[company.code]}-{on.year}-"
    highest = 0
    for number in session.scalars(
        select(PurchaseRequisition.requisition_number).where(
            PurchaseRequisition.requisition_number.like(f"{head}%")
        )
    ):
        tail = number[len(head) :]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"{head}{highest + 1:04d}"


def _supplier(session: Session, company_id: int, line: Mapping, label: str) -> int | None:
    code = line.get("suggested_supplier_code")
    if line.get("suggested_supplier_id") is not None:
        found = session.get(Supplier, line["suggested_supplier_id"])
    elif code:
        found = session.scalars(select(Supplier).where(Supplier.code == code)).first()
    else:
        return None
    if found is None or found.company_id != company_id:
        raise err(
            "unknown_counterparty", f"{label}: the suggested supplier is not in this company."
        )
    return found.id


def _built_lines(session: Session, company_id: int, lines: Any) -> list[dict[str, Any]]:
    built = _build_lines(session, company_id, lines)
    for number, (line, raw) in enumerate(zip(built, lines, strict=True), start=1):
        line["suggested_supplier_id"] = _supplier(session, company_id, raw, f"Line {number}")
    return built


def _write_lines(session: Session, req: PurchaseRequisition, built: list[dict[str, Any]]) -> None:
    session.execute(
        delete(PurchaseRequisitionLine).where(PurchaseRequisitionLine.requisition_id == req.id)
    )
    session.flush()
    for line in built:
        session.add(PurchaseRequisitionLine(requisition_id=req.id, **line))
    req.total_minor = sum(line["amount_minor"] for line in built)
    session.flush()


def _owned(req: PurchaseRequisition, user_id: int) -> None:
    if user_id != req.requested_by_user_id:
        raise err("forbidden", "Only the requester can do this to a requisition.", 403)


def create_requisition(session: Session, user_id: int, data: Mapping) -> PurchaseRequisition:
    """A draft requisition by `user_id`. data: company_id, needed_by?, description?,
    requisition_date? (decides the number's year; default today), lines [description,
    account_code, project_code?, quantity_centi, unit, unit_price_minor,
    suggested_supplier_code?]."""
    require_user(session, user_id)
    company = get_company(session, data.get("company_id"))
    on = (
        as_date(data["requisition_date"], "Requisition date")
        if data.get("requisition_date")
        else date.today()
    )
    needed = data.get("needed_by")
    needed = as_date(needed, "Needed by") if needed else None
    built = _built_lines(session, company.id, data.get("lines"))
    req = PurchaseRequisition(
        company_id=company.id,
        requisition_number=_next_number(session, company.id, on),
        requested_by_user_id=user_id,
        needed_by=needed,
        description=clean_text(data.get("description"), "Description", 500, required=False),
        status="draft",
    )
    session.add(req)
    session.flush()
    _write_lines(session, req, built)
    audit(
        session,
        user_id,
        company.id,
        ENTITY,
        req.id,
        "created",
        requisition_number=req.requisition_number,
        total_minor=req.total_minor,
    )
    return req


def update_requisition(
    session: Session, user_id: int, requisition_id: int, data: Mapping
) -> PurchaseRequisition:
    """Change a draft (needed_by, description, lines). Requester only; number and company fixed."""
    req = load(session, PurchaseRequisition, requisition_id, "Requisition")
    require_status(req, "requisition", "draft")
    _owned(req, user_id)
    if data.get("company_id") not in (None, req.company_id):
        raise err("immutable_field", "company_id cannot be changed.")
    built = _built_lines(session, req.company_id, data["lines"]) if "lines" in data else None
    if "needed_by" in data:
        value = data["needed_by"]
        req.needed_by = as_date(value, "Needed by") if value else None
    if "description" in data:
        req.description = clean_text(data["description"], "Description", 500, required=False)
    if built is not None:
        _write_lines(session, req, built)
    session.flush()
    audit(session, user_id, req.company_id, ENTITY, req.id, "updated")
    return req


def submit_requisition(session: Session, user_id: int, requisition_id: int) -> PurchaseRequisition:
    req = load(session, PurchaseRequisition, requisition_id, "Requisition")
    require_status(req, "requisition", "draft")
    _owned(req, user_id)
    if req.total_minor <= 0:
        raise err("empty_document", "A requisition needs at least one line to be submitted.")
    req.status = "pending_approval"
    req.submitted_at = utc_now()
    session.flush()
    audit(session, user_id, req.company_id, ENTITY, req.id, "submitted")
    return req


def approve_requisition(session: Session, user_id: int, requisition_id: int) -> PurchaseRequisition:
    """Approve as the budget holder. The approver must not be the requester (403
    `segregation_of_duties`). Posts nothing."""
    require_user(session, user_id)
    req = load(session, PurchaseRequisition, requisition_id, "Requisition")
    require_status(req, "requisition", "pending_approval")
    require_different_user(
        user_id,
        req.requested_by_user_id,
        "The approver must be a different user from the requester.",
    )
    req.status = "approved"
    req.approved_by_user_id = user_id
    req.approved_at = utc_now()
    session.flush()
    audit(session, user_id, req.company_id, ENTITY, req.id, "approved")
    return req


def reject_requisition(
    session: Session, user_id: int, requisition_id: int, reason: str
) -> PurchaseRequisition:
    require_user(session, user_id)
    req = load(session, PurchaseRequisition, requisition_id, "Requisition")
    require_status(req, "requisition", "pending_approval")
    require_different_user(
        user_id,
        req.requested_by_user_id,
        "The approver must be a different user from the requester.",
    )
    reason = reason_text(reason)
    req.status = "rejected"
    req.rejected_by_user_id = user_id
    req.rejected_at = utc_now()
    req.rejection_reason = reason
    session.flush()
    audit(session, user_id, req.company_id, ENTITY, req.id, "rejected", reason=reason)
    return req


def cancel_requisition(session: Session, user_id: int, requisition_id: int) -> PurchaseRequisition:
    req = load(session, PurchaseRequisition, requisition_id, "Requisition")
    require_status(req, "requisition", "draft", "pending_approval")
    _owned(req, user_id)
    req.status = "cancelled"
    req.cancelled_at = utc_now()
    session.flush()
    audit(session, user_id, req.company_id, ENTITY, req.id, "cancelled")
    return req


def convert_to_po(
    session: Session,
    user_id: int,
    requisition_id: int,
    *,
    supplier_code: str | None = None,
    order_date: date | str | None = None,
) -> PurchaseOrder:
    """Convert an approved requisition into a Day 3 DRAFT purchase order (one per requisition).

    The supplier is `supplier_code`, else the one suggested on every line (422 `supplier_required`
    when the lines suggest none or several). The PO is made by `create_po_draft`, so numbering, line
    validation and audit are the Day 3 ones; it then follows submit / approve unchanged (its
    approver must differ from `user_id`, who is its preparer). 422 `currency_mismatch` when the
    supplier trades in a currency other than the company's. The requisition becomes `converted`.
    """
    require_user(session, user_id)
    req = load(session, PurchaseRequisition, requisition_id, "Requisition")
    require_status(req, "requisition", "approved")
    lines = list(
        session.scalars(
            select(PurchaseRequisitionLine)
            .where(PurchaseRequisitionLine.requisition_id == req.id)
            .order_by(PurchaseRequisitionLine.line_number)
        )
    )
    if supplier_code is None:
        suggested = {line.suggested_supplier_id for line in lines}
        if len(suggested) != 1 or None in suggested:
            raise err(
                "supplier_required",
                "Name the supplier: the requisition lines do not suggest exactly one.",
            )
        supplier = session.get(Supplier, suggested.pop())
    else:
        supplier = session.scalars(select(Supplier).where(Supplier.code == supplier_code)).first()
    if supplier is None or supplier.company_id != req.company_id:
        raise err("unknown_counterparty", "The supplier does not exist in this company.")
    company = get_company(session, req.company_id)
    if supplier.currency_code != company.functional_currency_code:
        raise err(
            "currency_mismatch",
            f"Requisition amounts are in {company.functional_currency_code}; supplier "
            f"{supplier.code} trades in {supplier.currency_code}.",
        )
    accounts = dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    projects = dict(session.execute(select(Project.id, Project.code)).all())
    when = as_date(order_date, "Order date") if order_date else date.today()
    po = create_po_draft(
        session,
        user_id,
        {
            "company_id": req.company_id,
            "supplier_id": supplier.id,
            "order_date": when,
            "description": f"From requisition {req.requisition_number}"
            + (f": {req.description}" if req.description else ""),
            "lines": [
                {
                    "description": line.description,
                    "account_code": accounts[line.account_id],
                    "project_code": projects.get(line.project_id),
                    "quantity_centi": line.quantity_centi,
                    "unit": line.unit,
                    "unit_price_minor": line.unit_price_minor,
                }
                for line in lines
            ],
        },
        requisition_id=req.id,
    )
    req.status = "converted"
    req.converted_by_user_id = user_id
    req.converted_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        req.company_id,
        ENTITY,
        req.id,
        "converted",
        purchase_order=po.po_number,
        purchase_order_id=po.id,
    )
    return po
