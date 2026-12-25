"""Purchase orders and goods receipts."""

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.engines import ap as engine
from app.models import (
    ChartOfAccount,
    GoodsReceipt,
    GoodsReceiptLine,
    Project,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import procurement as schemas
from app.schemas.documents import DimensionRef, centi_text
from app.services.documents import (
    Users,
    changes,
    clean_search,
    like,
    load_row,
    paginate,
    reject_guard,
    require_any,
    require_owner,
    require_unchanged,
    run,
)


def allowed_actions(access: AccessContext, po: PurchaseOrder) -> list[str]:
    held = access.permissions_for(po.company_id)
    is_preparer = po.prepared_by_user_id == access.user.id
    prepare = codes.PO_PREPARE in held and is_preparer
    actions: list[str] = []
    if po.status == "draft" and prepare:
        actions += ["edit", "submit", "cancel"]
    elif po.status == "pending_approval":
        if codes.PO_APPROVE in held and not is_preparer:
            actions += ["approve", "reject"]
        if prepare:
            actions.append("cancel")
    elif po.status == "approved":
        if codes.GRN_RECORD in held:
            actions.append("record_goods_receipt")
        if prepare:
            actions.append("cancel")
    return actions


def _supplier_ref(db: Session, supplier_id: int) -> DimensionRef:
    supplier = db.get(Supplier, supplier_id)
    return DimensionRef(id=supplier.id, code=supplier.code, name=supplier.name)


def _summary_fields(
    db: Session, access: AccessContext, users: Users, po: PurchaseOrder
) -> dict[str, Any]:
    open_minor = po.total_minor
    if po.status in ("approved", "closed"):
        open_minor = engine.po_position(db, po.id)["totals"]["open_minor"]
    return {
        "id": po.id,
        "company_id": po.company_id,
        "po_number": po.po_number,
        "supplier": _supplier_ref(db, po.supplier_id),
        "order_date": po.order_date,
        "expected_delivery_date": po.expected_delivery_date,
        "currency_code": po.currency_code,
        "description": po.description,
        "status": po.status,
        "total_minor": po.total_minor,
        "open_minor": open_minor,
        "prepared_by": users.need(po.prepared_by_user_id),
        "approved_by": users.ref(po.approved_by_user_id),
        "allowed_actions": allowed_actions(access, po),
    }


def _receipt(db: Session, users: Users, receipt: GoodsReceipt) -> schemas.GoodsReceipt:
    po = db.get(PurchaseOrder, receipt.purchase_order_id)
    lines = db.execute(
        select(GoodsReceiptLine, PurchaseOrderLine)
        .join(PurchaseOrderLine, PurchaseOrderLine.id == GoodsReceiptLine.purchase_order_line_id)
        .where(GoodsReceiptLine.goods_receipt_id == receipt.id)
        .order_by(PurchaseOrderLine.line_number)
    ).all()
    return schemas.GoodsReceipt(
        id=receipt.id,
        company_id=receipt.company_id,
        grn_number=receipt.grn_number,
        purchase_order_id=po.id,
        po_number=po.po_number,
        received_date=receipt.received_date,
        received_by=users.need(receipt.received_by_user_id),
        delivery_reference=receipt.delivery_reference,
        notes=receipt.notes,
        created_at=receipt.created_at,
        lines=[
            schemas.GoodsReceiptLine(
                id=line.id,
                purchase_order_line_id=po_line.id,
                line_number=po_line.line_number,
                description=po_line.description,
                quantity_received=centi_text(line.quantity_received_centi),
                quantity_received_centi=line.quantity_received_centi,
            )
            for line, po_line in lines
        ],
    )


def _detail(db: Session, access: AccessContext, po: PurchaseOrder) -> schemas.PurchaseOrder:
    users = Users(db)
    position = engine.po_position(db, po.id)
    accounts = dict(db.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    names = dict(db.execute(select(ChartOfAccount.id, ChartOfAccount.name)).all())
    projects = {
        p.id: p for p in db.scalars(select(Project).where(Project.company_id == po.company_id))
    }
    stored = {
        line.id: line
        for line in db.scalars(
            select(PurchaseOrderLine).where(PurchaseOrderLine.purchase_order_id == po.id)
        )
    }
    lines = []
    for row in position["lines"]:
        line = stored[row["line_id"]]
        project = projects.get(line.project_id)
        lines.append(
            schemas.PoLine(
                id=line.id,
                line_number=line.line_number,
                description=line.description,
                account=DimensionRef(
                    id=line.account_id, code=accounts[line.account_id], name=names[line.account_id]
                ),
                project=DimensionRef(id=project.id, code=project.code, name=project.name)
                if project
                else None,
                unit=line.unit,
                unit_price_minor=line.unit_price_minor,
                ordered_quantity=centi_text(row["ordered_centi"]),
                ordered_centi=row["ordered_centi"],
                received_quantity=centi_text(row["received_centi"]),
                received_centi=row["received_centi"],
                invoiced_quantity=centi_text(row["invoiced_centi"]),
                invoiced_centi=row["invoiced_centi"],
                open_quantity=centi_text(row["open_centi"]),
                open_centi=row["open_centi"],
                ordered_minor=row["ordered_minor"],
                received_minor=row["received_minor"],
                invoiced_minor=row["invoiced_minor"],
                open_minor=row["open_minor"],
            )
        )
    receipts = [
        _receipt(db, users, r)
        for r in db.scalars(
            select(GoodsReceipt)
            .where(GoodsReceipt.purchase_order_id == po.id)
            .order_by(GoodsReceipt.received_date, GoodsReceipt.id)
        )
    ]
    fields = _summary_fields(db, access, users, po)
    return schemas.PurchaseOrder(
        **{**fields, "open_minor": position["totals"]["open_minor"]},
        lines=lines,
        totals=schemas.PoTotals(**position["totals"]),
        goods_receipts=receipts,
        prepared_at=po.prepared_at,
        submitted_at=po.submitted_at,
        approved_at=po.approved_at,
        rejected_by=users.ref(po.rejected_by_user_id),
        rejected_at=po.rejected_at,
        rejection_reason=po.rejection_reason,
        cancelled_at=po.cancelled_at,
    )


def list_purchase_orders(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    search: str | None,
    limit: int,
    offset: int,
) -> schemas.PurchaseOrderPage:
    require_any(access, company_id, *codes.PO_READ)
    search = clean_search(search)
    stmt = select(PurchaseOrder).where(PurchaseOrder.company_id == company_id)
    if status is not None:
        stmt = stmt.where(PurchaseOrder.status == status)
    if search:
        stmt = stmt.where(
            or_(
                like(PurchaseOrder.po_number, search),
                PurchaseOrder.supplier_id.in_(
                    select(Supplier.id).where(
                        or_(like(Supplier.code, search), like(Supplier.name, search))
                    )
                ),
            )
        )
    rows, total = paginate(
        db, stmt, [PurchaseOrder.order_date.desc(), PurchaseOrder.id.desc()], limit, offset
    )
    users = Users(db)
    return schemas.PurchaseOrderPage(
        items=[
            schemas.PurchaseOrderSummary(**_summary_fields(db, access, users, po)) for po in rows
        ],
        total=total,
    )


def get_purchase_order(db: Session, access: AccessContext, po_id: int) -> schemas.PurchaseOrder:
    return _detail(db, access, load_row(db, access, PurchaseOrder, po_id, *codes.PO_READ))


def create_purchase_order(
    db: Session, access: AccessContext, body: schemas.PoCreate
) -> schemas.PurchaseOrder:
    require_any(access, body.company_id, codes.PO_PREPARE)
    data = body.model_dump(exclude_none=True)
    po = run(db, lambda: engine.create_po_draft(db, access.user.id, data))
    return _detail(db, access, po)


def update_purchase_order(
    db: Session, access: AccessContext, po_id: int, body: schemas.PoUpdate
) -> schemas.PurchaseOrder:
    po = load_row(db, access, PurchaseOrder, po_id, codes.PO_PREPARE)
    require_owner(access, po.prepared_by_user_id)
    require_unchanged(body, po, "company_id")
    data = changes(body, nullable=("expected_delivery_date", "description"))
    data.pop("company_id", None)
    if data.get("number") == po.po_number:
        data.pop("number")
    run(db, lambda: engine.update_po_draft(db, access.user.id, po.id, data))
    return _detail(db, access, po)


def _transition(
    db: Session, access: AccessContext, po_id: int, permission: str, owner: bool, step: Any
) -> schemas.PurchaseOrder:
    po = load_row(db, access, PurchaseOrder, po_id, permission)
    if owner:
        require_owner(access, po.prepared_by_user_id)
    run(db, lambda: step(po.id))
    return _detail(db, access, po)


def submit_purchase_order(db: Session, access: AccessContext, po_id: int):
    return _transition(
        db, access, po_id, codes.PO_PREPARE, True, lambda i: engine.submit_po(db, access.user.id, i)
    )


def approve_purchase_order(db: Session, access: AccessContext, po_id: int):
    return _transition(
        db,
        access,
        po_id,
        codes.PO_APPROVE,
        False,
        lambda i: engine.approve_po(db, access.user.id, i),
    )


def reject_purchase_order(db: Session, access: AccessContext, po_id: int, reason: str):
    po = load_row(db, access, PurchaseOrder, po_id, codes.PO_APPROVE)
    reject_guard(access, po, po.prepared_by_user_id, "pending_approval")
    run(db, lambda: engine.reject_po(db, access.user.id, po.id, reason))
    return _detail(db, access, po)


def cancel_purchase_order(db: Session, access: AccessContext, po_id: int):
    return _transition(
        db, access, po_id, codes.PO_PREPARE, True, lambda i: engine.cancel_po(db, access.user.id, i)
    )


def record_goods_receipt(
    db: Session, access: AccessContext, po_id: int, body: schemas.GoodsReceiptCreate
) -> schemas.GoodsReceipt:
    po = load_row(db, access, PurchaseOrder, po_id, codes.GRN_RECORD)
    lines = [line.model_dump(exclude_none=True) for line in body.lines]
    receipt = run(
        db,
        lambda: engine.record_goods_receipt(
            db,
            access.user.id,
            po.id,
            body.receipt_date,
            lines,
            number=body.number,
            delivery_reference=body.delivery_reference,
            notes=body.notes,
        ),
    )
    return _receipt(db, Users(db), receipt)


def list_goods_receipts(
    db: Session,
    access: AccessContext,
    company_id: int,
    purchase_order_id: int | None,
    limit: int,
    offset: int,
) -> schemas.GoodsReceiptPage:
    require_any(access, company_id, *codes.PO_READ)
    stmt = select(GoodsReceipt).where(GoodsReceipt.company_id == company_id)
    if purchase_order_id is not None:
        stmt = stmt.where(GoodsReceipt.purchase_order_id == purchase_order_id)
    rows, total = paginate(
        db, stmt, [GoodsReceipt.received_date.desc(), GoodsReceipt.id.desc()], limit, offset
    )
    users = Users(db)
    return schemas.GoodsReceiptPage(items=[_receipt(db, users, r) for r in rows], total=total)
