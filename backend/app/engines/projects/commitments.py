"""Open commitments of a project from Day 3 purchase orders (Day 6 AC6).

`calculate_project_commitments(session, project_id, as_at)`: for every APPROVED purchase order
(status approved, so not cancelled or closed; order date <= as_at) line carrying the project:

    open committed = line amount - approved supplier-invoice lines matched to the line whose
                     invoice GL date (= invoice date) is <= as_at, never below 0.

Also shown per line: ordered, received value (goods receipts dated <= as_at, at the unit price) and
invoiced. The category comes from the line account (5200 -> subcontract). A purchase order in a
foreign currency is converted at the as-at rate (`rate_for`, exact date); a missing rate lists the
line with a flag "no rate for {pair} on {date}", EXCLUDES it from every total and counts it in
`excluded_count`. Committed cost is not in the ledger and is never added to actual cost here
(PART 8.5): the caller shows "actual + committed" only as a labelled sum.

Reads only; nothing is written.
"""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.ap._common import line_value
from app.engines.errors import DocumentError
from app.engines.fx_rates import rate_for
from app.engines.ledger.money import convert_half_up
from app.engines.projects.categories import COST_CATEGORIES, category_for_account
from app.models import (
    ChartOfAccount,
    Company,
    GoodsReceipt,
    GoodsReceiptLine,
    Project,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    SupplierInvoice,
    SupplierInvoiceLine,
)

STATEMENT = (
    "Committed cost is approved purchase-order value not yet invoiced. It is not in the ledger "
    "and is never part of actual cost."
)


def load_project(session: Session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise DocumentError("not_found", "Project not found.", 404)
    return project


def _received_value(session: Session, line: PurchaseOrderLine, as_at: date) -> int:
    quantity = session.scalar(
        select(func.coalesce(func.sum(GoodsReceiptLine.quantity_received_centi), 0))
        .join(GoodsReceipt, GoodsReceipt.id == GoodsReceiptLine.goods_receipt_id)
        .where(
            GoodsReceiptLine.purchase_order_line_id == line.id,
            GoodsReceipt.received_date <= as_at,
        )
    )
    return line_value(quantity, line.unit_price_minor) if quantity else 0


def _invoiced(session: Session, line: PurchaseOrderLine, as_at: date) -> int:
    return session.scalar(
        select(func.coalesce(func.sum(SupplierInvoiceLine.amount_minor), 0))
        .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.supplier_invoice_id)
        .where(
            SupplierInvoiceLine.purchase_order_line_id == line.id,
            SupplierInvoice.status == "approved",
            SupplierInvoice.invoice_date <= as_at,
        )
    )


def calculate_project_commitments(session: Session, project_id: int, as_at: date) -> dict:
    project = load_project(session, project_id)
    company = session.get(Company, project.company_id)
    functional = company.functional_currency_code
    rows = session.execute(
        select(PurchaseOrderLine, PurchaseOrder, Supplier, ChartOfAccount)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.purchase_order_id)
        .join(Supplier, Supplier.id == PurchaseOrder.supplier_id)
        .join(ChartOfAccount, ChartOfAccount.id == PurchaseOrderLine.account_id)
        .where(
            PurchaseOrderLine.project_id == project.id,
            PurchaseOrder.company_id == project.company_id,
            PurchaseOrder.status == "approved",
            PurchaseOrder.order_date <= as_at,
        )
        .order_by(PurchaseOrder.order_date, PurchaseOrder.po_number, PurchaseOrderLine.line_number)
    ).all()
    lines: list[dict] = []
    by_category = {category: 0 for category in COST_CATEGORIES}
    total = ordered_total = received_total = invoiced_total = excluded = 0
    for line, po, supplier, account in rows:
        category = category_for_account(account.code)
        invoiced = _invoiced(session, line, as_at)
        received = _received_value(session, line, as_at)
        open_tx = max(0, line.amount_minor - invoiced)
        flag = None
        rate = None
        try:
            rate = rate_for(session, po.currency_code, functional, as_at)
        except DocumentError as error:
            if error.code != "rate_not_found":
                raise
            flag = f"no rate for {po.currency_code}{functional} on {as_at.isoformat()}"
        converted = None
        if rate is not None:
            converted = {
                "ordered": convert_half_up(line.amount_minor, rate),
                "received": convert_half_up(received, rate),
                "invoiced": convert_half_up(invoiced, rate),
                "open": convert_half_up(open_tx, rate),
            }
            by_category[category] += converted["open"]
            total += converted["open"]
            ordered_total += converted["ordered"]
            received_total += converted["received"]
            invoiced_total += converted["invoiced"]
        else:
            excluded += 1
        lines.append(
            {
                "purchase_order_id": po.id,
                "po_number": po.po_number,
                "order_date": po.order_date,
                "supplier_code": supplier.code,
                "supplier_name": supplier.name,
                "line_id": line.id,
                "line_number": line.line_number,
                "description": line.description,
                "account_code": account.code,
                "category": category,
                "currency_code": po.currency_code,
                "exchange_rate": rate,
                "ordered_transaction_minor": line.amount_minor,
                "received_transaction_minor": received,
                "invoiced_transaction_minor": invoiced,
                "open_transaction_minor": open_tx,
                "ordered_minor": converted["ordered"] if converted else None,
                "received_minor": converted["received"] if converted else None,
                "invoiced_minor": converted["invoiced"] if converted else None,
                "open_minor": converted["open"] if converted else None,
                "flag": flag,
                "excluded": flag is not None,
            }
        )
    return {
        "project_id": project.id,
        "project_code": project.code,
        "as_at": as_at,
        "currency_code": functional,
        "total_minor": total,
        "ordered_minor": ordered_total,
        "received_minor": received_total,
        "invoiced_minor": invoiced_total,
        "by_category": by_category,
        "lines": lines,
        "excluded_count": excluded,
        "flags": [line["flag"] for line in lines if line["flag"]],
        "statement": STATEMENT,
    }
