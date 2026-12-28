"""Purchase requisitions (Day 7): raise, approve and convert into a Day 3 draft purchase order.

The requisition engine (`app.engines.ap.requisitions`) owns every rule, including the approver
differing from the requester. This module decides who may see and act on a requisition (the
requester always; holders of `procurement.requisitions.approve`, `procurement.po.prepare` and
`ap.read` in the company see them all; anyone else gets 404), runs the engine under the
transaction contract, computes `allowed_actions` and maps the result to `schemas/requisitions.py`.
A requisition posts nothing and is not a commitment.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.ap import requisitions as engine
from app.models import (
    ChartOfAccount,
    Project,
    PurchaseOrder,
    PurchaseRequisition,
    PurchaseRequisitionLine,
    Supplier,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import procurement as po_schemas
from app.schemas import requisitions as schemas
from app.schemas.documents import DocRef, centi_text
from app.services import procurement as procurement_service
from app.services import workforce
from app.services.documents import Users, paginate, require_any, require_company, run
from app.services.errors import not_found

SEE_ALL = (codes.PROCUREMENT_REQUISITIONS_APPROVE, codes.PO_PREPARE, codes.AP_READ)


def _sees_all(access: AccessContext, company_id: int) -> bool:
    permissions = workforce.held(access, company_id)
    return any(code in permissions for code in SEE_ALL)


def allowed_actions(access: AccessContext, req: PurchaseRequisition) -> list[str]:
    permissions = workforce.held(access, req.company_id)
    is_requester = req.requested_by_user_id == access.user.id
    actions: list[str] = []
    if req.status == "draft":
        if codes.PROCUREMENT_REQUISITIONS_CREATE in permissions and is_requester:
            actions += ["edit", "submit"]
    elif req.status == "pending_approval":
        if codes.PROCUREMENT_REQUISITIONS_APPROVE in permissions and not is_requester:
            actions += ["approve", "reject"]
    elif req.status == "approved":
        if codes.PO_PREPARE in permissions:
            actions.append("convert")
    return actions


def _load(db: Session, access: AccessContext, requisition_id: int) -> PurchaseRequisition:
    req = db.get(PurchaseRequisition, requisition_id)
    if req is None:
        raise not_found()
    require_company(access, req.company_id)
    if req.requested_by_user_id != access.user.id and not _sees_all(access, req.company_id):
        raise not_found()
    return req


def _summary_fields(
    db: Session, access: AccessContext, users: Users, req: PurchaseRequisition
) -> dict:
    po = db.scalars(select(PurchaseOrder).where(PurchaseOrder.requisition_id == req.id)).first()
    return {
        "id": req.id,
        "company_id": req.company_id,
        "requisition_number": req.requisition_number,
        "status": req.status,
        "needed_by": req.needed_by,
        "description": req.description,
        "total_minor": req.total_minor,
        "currency_code": workforce.currency_of(db, req.company_id),
        "requested_by": users.need(req.requested_by_user_id),
        "created_at": req.created_at,
        "purchase_order": DocRef(id=po.id, number=po.po_number) if po else None,
        "allowed_actions": allowed_actions(access, req),
    }


def _detail(db: Session, access: AccessContext, req: PurchaseRequisition) -> schemas.Requisition:
    users = Users(db)
    accounts = {a.id: a for a in db.scalars(select(ChartOfAccount))}
    projects = {
        p.id: p for p in db.scalars(select(Project).where(Project.company_id == req.company_id))
    }
    suppliers = {
        s.id: s for s in db.scalars(select(Supplier).where(Supplier.company_id == req.company_id))
    }
    lines = [
        schemas.RequisitionLine(
            line_number=line.line_number,
            description=line.description,
            account=workforce.dimension(accounts[line.account_id]),
            project=workforce.dimension(projects[line.project_id]) if line.project_id else None,
            quantity_centi=line.quantity_centi,
            quantity=centi_text(line.quantity_centi),
            unit=line.unit,
            unit_price_minor=line.unit_price_minor,
            amount_minor=line.amount_minor,
            suggested_supplier=workforce.dimension(suppliers[line.suggested_supplier_id])
            if line.suggested_supplier_id
            else None,
        )
        for line in db.scalars(
            select(PurchaseRequisitionLine)
            .where(PurchaseRequisitionLine.requisition_id == req.id)
            .order_by(PurchaseRequisitionLine.line_number)
        )
    ]
    return schemas.Requisition(
        **_summary_fields(db, access, users, req),
        lines=lines,
        submitted_at=req.submitted_at,
        approved_by=users.ref(req.approved_by_user_id),
        approved_at=req.approved_at,
        rejected_by=users.ref(req.rejected_by_user_id),
        rejected_at=req.rejected_at,
        rejection_reason=req.rejection_reason,
        converted_by=users.ref(req.converted_by_user_id),
        converted_at=req.converted_at,
    )


def list_requisitions(
    db: Session,
    access: AccessContext,
    company_id: int,
    mine: bool,
    status: str | None,
    limit: int,
    offset: int,
) -> schemas.RequisitionPage:
    require_any(access, company_id, codes.PROCUREMENT_REQUISITIONS_CREATE, *SEE_ALL)
    stmt = select(PurchaseRequisition).where(PurchaseRequisition.company_id == company_id)
    if mine or not _sees_all(access, company_id):
        stmt = stmt.where(PurchaseRequisition.requested_by_user_id == access.user.id)
    if status is not None:
        stmt = stmt.where(PurchaseRequisition.status == status)
    rows, total = paginate(
        db,
        stmt,
        [PurchaseRequisition.created_at.desc(), PurchaseRequisition.id.desc()],
        limit,
        offset,
    )
    users = Users(db)
    return schemas.RequisitionPage(
        items=[
            schemas.RequisitionSummary(**_summary_fields(db, access, users, req)) for req in rows
        ],
        total=total,
    )


def get_requisition(db: Session, access: AccessContext, requisition_id: int):
    return _detail(db, access, _load(db, access, requisition_id))


def create_requisition(
    db: Session, access: AccessContext, body: schemas.RequisitionCreate
) -> schemas.Requisition:
    require_any(access, body.company_id, codes.PROCUREMENT_REQUISITIONS_CREATE)
    data = body.model_dump(exclude_none=True)
    req = run(db, lambda: engine.create_requisition(db, access.user.id, data))
    return _detail(db, access, req)


def update_requisition(
    db: Session, access: AccessContext, requisition_id: int, body: schemas.RequisitionUpdate
) -> schemas.Requisition:
    req = _load(db, access, requisition_id)
    require_any(access, req.company_id, codes.PROCUREMENT_REQUISITIONS_CREATE)
    sent = body.model_dump(exclude_unset=True)
    data = {}
    if "needed_by" in sent:
        data["needed_by"] = body.needed_by
    if "description" in sent:
        data["description"] = body.description
    if "lines" in sent and body.lines is not None:
        data["lines"] = [line.model_dump(exclude_none=True) for line in body.lines]
    run(db, lambda: engine.update_requisition(db, access.user.id, req.id, data))
    return _detail(db, access, req)


def submit_requisition(db: Session, access: AccessContext, requisition_id: int):
    req = _load(db, access, requisition_id)
    require_any(access, req.company_id, codes.PROCUREMENT_REQUISITIONS_CREATE)
    run(db, lambda: engine.submit_requisition(db, access.user.id, req.id))
    return _detail(db, access, req)


def approve_requisition(db: Session, access: AccessContext, requisition_id: int):
    req = _load(db, access, requisition_id)
    require_any(access, req.company_id, codes.PROCUREMENT_REQUISITIONS_APPROVE)
    run(db, lambda: engine.approve_requisition(db, access.user.id, req.id))
    return _detail(db, access, req)


def reject_requisition(db: Session, access: AccessContext, requisition_id: int, reason: str):
    req = _load(db, access, requisition_id)
    require_any(access, req.company_id, codes.PROCUREMENT_REQUISITIONS_APPROVE)
    run(db, lambda: engine.reject_requisition(db, access.user.id, req.id, reason))
    return _detail(db, access, req)


def convert_requisition(
    db: Session, access: AccessContext, requisition_id: int, body: schemas.ConvertBody
) -> po_schemas.PurchaseOrder:
    """Convert an approved requisition into a Day 3 draft purchase order (needs
    `procurement.po.prepare`); returns the draft PO."""
    req = _load(db, access, requisition_id)
    require_any(access, req.company_id, codes.PO_PREPARE)
    po = run(
        db,
        lambda: engine.convert_to_po(
            db,
            access.user.id,
            req.id,
            supplier_code=body.supplier_code,
            order_date=body.order_date,
        ),
    )
    return procurement_service._detail(db, access, po)
