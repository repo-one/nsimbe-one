"""Day 7 P3: purchase requisitions (AC9): create, submit, approve (not the requester), reject,
cancel, convert into a Day 3 DRAFT purchase order that then follows the Day 3 PO workflow.

A requisition posts nothing and is not a commitment until its PO is approved (Day 6 rule). Demo
choices (decision D4, not bar): MCUK, November 2026, project MRD. Amounts are test values.
"""

from datetime import date

import ap_world
import expenses_world
import gl_world
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from test_expenses_claims import refused

from app.engines import ap as ap_engine
from app.engines.projects.commitments import calculate_project_commitments
from app.models import (
    AuditLog,
    JournalHeader,
    Project,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseRequisition,
    PurchaseRequisitionLine,
    Supplier,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
expenses_template = expenses_world.expenses_template
ex = expenses_world.ex

NOV = date(2026, 11, 10)
REQUESTER, APPROVER, BUYER = "rachel.stanton", "james.holloway", "hannah.doyle"


@pytest.fixture
def rq(ex):
    expenses_world.ensure_user(ex.session, REQUESTER, ex.mcuk)
    ex.user_ids[REQUESTER] = ex.session.scalars(
        select(expenses_world.User.id).where(expenses_world.User.username == REQUESTER)
    ).one()
    return ex


def lines(supplier: str | None = "SUP-UK-TEST", count: int = 2) -> list[dict]:
    rows = [
        {
            "description": "Scaffold boards",
            "account_code": "6220",
            "project_code": "MRD",
            "quantity_centi": 1250,
            "unit": "each",
            "unit_price_minor": 799,
            "suggested_supplier_code": supplier,
        },
        {
            "description": "Site hoarding",
            "account_code": "6220",
            "quantity_centi": 400,
            "unit": "each",
            "unit_price_minor": 12050,
            "suggested_supplier_code": supplier,
        },
    ]
    return rows[:count]


def draft(rq, **extra):
    return ap_engine.create_requisition(
        rq.session,
        rq.u(REQUESTER),
        {
            "company_id": rq.mcuk,
            "requisition_date": NOV,
            "needed_by": date(2026, 12, 1),
            "description": "MRD site set-up",
            "lines": lines(),
            **extra,
        },
    )


def approved(rq, **extra):
    req = draft(rq, **extra)
    ap_engine.submit_requisition(rq.session, rq.u(REQUESTER), req.id)
    ap_engine.approve_requisition(rq.session, rq.u(APPROVER), req.id)
    return req


def audit_actions(rq) -> list[str]:
    return [
        a.action
        for a in rq.session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == "purchase_requisition")
            .order_by(AuditLog.id)
        )
    ]


def test_create_numbers_the_requisition_and_computes_line_values(rq):
    req = draft(rq)
    assert req.requisition_number == "REQ-UK-2026-0001" and req.status == "draft"
    assert req.requested_by_user_id == rq.u(REQUESTER)
    rows = list(
        rq.session.scalars(
            select(PurchaseRequisitionLine)
            .where(PurchaseRequisitionLine.requisition_id == req.id)
            .order_by(PurchaseRequisitionLine.line_number)
        )
    )
    # HALF_UP(quantity_centi x unit_price / 100): 12.50 x 7.99 = 99.875 -> 99.88
    assert [r.amount_minor for r in rows] == [(1250 * 799 + 50) // 100, 400 * 12050 // 100]
    assert rows[0].amount_minor == 9988
    assert req.total_minor == sum(r.amount_minor for r in rows)
    supplier_id = rq.session.scalars(
        select(Supplier.id).where(Supplier.code == "SUP-UK-TEST")
    ).one()
    assert {r.suggested_supplier_id for r in rows} == {supplier_id}
    assert rows[1].project_id is None
    assert draft(rq).requisition_number == "REQ-UK-2026-0002"
    assert audit_actions(rq)[0] == "purchase_requisition.created"


def test_line_validation_is_the_po_engines(rq):
    for bad, code in (
        ({"account_code": "1010"}, "invalid_account"),
        ({"account_code": "9999"}, "unknown_account"),
        ({"project_code": "NOPE"}, "unknown_project"),
        ({"unit": "furlong"}, "invalid_unit"),
        ({"quantity_centi": 0}, "invalid_amount"),
        ({"unit_price_minor": 1.5}, "invalid_amount"),
        ({"suggested_supplier_code": "SUP-DE-RHEIN-NOPE"}, "unknown_counterparty"),
    ):
        with refused(code):
            draft(rq, lines=[{**lines(count=1)[0], **bad}])
    with refused("invalid_lines"):
        draft(rq, lines=[])
    mieg_supplier = rq.session.scalars(
        select(Supplier.code).where(Supplier.company_id != rq.mcuk)
    ).first()
    with refused("unknown_counterparty"):
        draft(rq, lines=lines(mieg_supplier, 1))
    assert rq.session.scalars(select(PurchaseRequisition.id)).first() is None


def test_requester_edits_the_draft_and_submits(rq):
    req = draft(rq)
    with refused("forbidden", 403):
        ap_engine.update_requisition(rq.session, rq.u(APPROVER), req.id, {"description": "x"})
    ap_engine.update_requisition(
        rq.session, rq.u(REQUESTER), req.id, {"description": "Changed", "lines": lines(count=1)}
    )
    assert req.description == "Changed" and req.total_minor == 9988
    with refused("forbidden", 403):
        ap_engine.submit_requisition(rq.session, rq.u(APPROVER), req.id)
    ap_engine.submit_requisition(rq.session, rq.u(REQUESTER), req.id)
    assert req.status == "pending_approval" and req.submitted_at is not None
    with refused("invalid_status", 409):
        ap_engine.update_requisition(rq.session, rq.u(REQUESTER), req.id, {"description": "late"})
    with refused("invalid_status", 409):
        ap_engine.submit_requisition(rq.session, rq.u(REQUESTER), req.id)


def test_approval_is_by_someone_other_than_the_requester_and_posts_nothing(rq):
    req = draft(rq)
    with refused("invalid_status", 409):
        ap_engine.approve_requisition(rq.session, rq.u(APPROVER), req.id)  # still a draft
    ap_engine.submit_requisition(rq.session, rq.u(REQUESTER), req.id)
    before = rq.journal_count()
    with refused("segregation_of_duties", 403):
        ap_engine.approve_requisition(rq.session, rq.u(REQUESTER), req.id)
    with refused("segregation_of_duties", 403):
        ap_engine.reject_requisition(rq.session, rq.u(REQUESTER), req.id, "self")
    assert req.status == "pending_approval"
    ap_engine.approve_requisition(rq.session, rq.u(APPROVER), req.id)
    assert req.status == "approved" and req.approved_by_user_id == rq.u(APPROVER)
    assert rq.journal_count() == before == 0
    pending = draft(rq)
    ap_engine.submit_requisition(rq.session, rq.u(REQUESTER), pending.id)
    with pytest.raises(DBAPIError, match="approver_not_requester"):
        with rq.session.begin_nested():
            rq.session.execute(
                text(
                    "UPDATE purchase_requisitions SET status = 'approved', "
                    "approved_by_user_id = requested_by_user_id, approved_at = '2026-11-10' "
                    "WHERE id = :i"
                ),
                {"i": pending.id},
            )


def test_reject_needs_a_reason_and_cancel_is_the_requesters(rq):
    req = draft(rq)
    ap_engine.submit_requisition(rq.session, rq.u(REQUESTER), req.id)
    with refused("invalid_text"):
        ap_engine.reject_requisition(rq.session, rq.u(APPROVER), req.id, "  ")
    ap_engine.reject_requisition(rq.session, rq.u(APPROVER), req.id, "Over budget")
    assert req.status == "rejected" and req.rejection_reason == "Over budget"
    with refused("invalid_status", 409):
        ap_engine.convert_to_po(rq.session, rq.u(BUYER), req.id)
    other = draft(rq)
    with refused("forbidden", 403):
        ap_engine.cancel_requisition(rq.session, rq.u(APPROVER), other.id)
    ap_engine.cancel_requisition(rq.session, rq.u(REQUESTER), other.id)
    assert other.status == "cancelled" and other.cancelled_at is not None
    with refused("invalid_status", 409):
        ap_engine.submit_requisition(rq.session, rq.u(REQUESTER), other.id)


def test_conversion_creates_a_day3_draft_po_through_the_po_engine(rq):
    req = approved(rq)
    po = ap_engine.convert_to_po(rq.session, rq.u(BUYER), req.id, order_date=NOV)
    assert po.status == "draft" and po.po_number == "PO-UK-2026-0001"
    assert po.requisition_id == req.id and po.prepared_by_user_id == rq.u(BUYER)
    assert po.total_minor == req.total_minor and po.currency_code == "GBP"
    assert req.requisition_number in po.description
    assert req.status == "converted" and req.converted_by_user_id == rq.u(BUYER)
    po_lines = list(
        rq.session.scalars(
            select(PurchaseOrderLine)
            .where(PurchaseOrderLine.purchase_order_id == po.id)
            .order_by(PurchaseOrderLine.line_number)
        )
    )
    req_lines = list(
        rq.session.scalars(
            select(PurchaseRequisitionLine)
            .where(PurchaseRequisitionLine.requisition_id == req.id)
            .order_by(PurchaseRequisitionLine.line_number)
        )
    )
    for p, r in zip(po_lines, req_lines, strict=True):
        assert (p.description, p.account_id, p.project_id, p.quantity_centi, p.unit) == (
            r.description,
            r.account_id,
            r.project_id,
            r.quantity_centi,
            r.unit,
        )
        assert (p.unit_price_minor, p.amount_minor) == (r.unit_price_minor, r.amount_minor)
    assert "purchase_requisition.converted" in audit_actions(rq)
    created = rq.session.scalars(
        select(AuditLog).where(AuditLog.action == "purchase_order.created")
    ).one()
    assert "requisition_id" in created.detail_json  # the Day 3 audit row names the requisition
    assert rq.journal_count() == 0


def test_a_requisition_converts_once_and_the_link_is_immutable(rq):
    req = approved(rq)
    ap_engine.convert_to_po(rq.session, rq.u(BUYER), req.id, order_date=NOV)
    with refused("invalid_status", 409):
        ap_engine.convert_to_po(rq.session, rq.u(BUYER), req.id, order_date=NOV)
    assert rq.session.scalars(select(PurchaseOrder.id)).all() == [1]
    po = rq.session.scalars(select(PurchaseOrder)).one()
    with pytest.raises(DBAPIError, match="cannot be changed"):
        with rq.session.begin_nested():
            rq.session.execute(
                text("UPDATE purchase_orders SET requisition_id = NULL WHERE id = :i"), {"i": po.id}
            )
    # the Day 3 PO engine cannot be handed a requisition through its public data
    plain = ap_engine.create_po_draft(
        rq.session,
        rq.u(BUYER),
        {
            "company_id": rq.mcuk,
            "supplier_code": "SUP-UK-TEST",
            "order_date": NOV,
            "requisition_id": 1,
            "lines": ap_world.po_lines(account="6220", project="MRD"),
        },
    )
    assert plain.requisition_id is None


def test_supplier_choice_and_currency_on_conversion(rq):
    mixed = approved(rq, lines=[lines("SUP-UK-TEST", 1)[0], {**lines(None, 1)[0]}])
    with refused("supplier_required"):
        ap_engine.convert_to_po(rq.session, rq.u(BUYER), mixed.id, order_date=NOV)
    with refused("unknown_counterparty"):
        ap_engine.convert_to_po(
            rq.session, rq.u(BUYER), mixed.id, supplier_code="SUP-NOPE", order_date=NOV
        )
    with refused("currency_mismatch"):
        ap_engine.convert_to_po(
            rq.session, rq.u(BUYER), mixed.id, supplier_code="SUP-DE-TEST", order_date=NOV
        )
    assert mixed.status == "approved"
    po = ap_engine.convert_to_po(
        rq.session, rq.u(BUYER), mixed.id, supplier_code="SUP-UK-TEST", order_date=NOV
    )
    assert po.status == "draft" and mixed.status == "converted"


def test_the_requisition_is_not_a_commitment_until_its_po_is_approved(rq):
    project = rq.session.scalars(select(Project.id).where(Project.code == "MRD")).one()

    def committed():
        return calculate_project_commitments(rq.session, project, date(2026, 11, 30))["total_minor"]

    assert committed() == 0
    req = approved(rq)
    assert committed() == 0  # an approved requisition commits nothing
    po = ap_engine.convert_to_po(rq.session, rq.u(BUYER), req.id, order_date=NOV)
    assert committed() == 0  # a draft PO commits nothing
    ap_engine.submit_po(rq.session, rq.u(BUYER), po.id)
    with refused("segregation_of_duties", 403):
        ap_engine.approve_po(rq.session, rq.u(BUYER), po.id)  # Day 3 PO rule, unchanged
    ap_engine.approve_po(rq.session, rq.u(APPROVER), po.id)
    assert po.status == "approved"
    mrd_value = 9988  # only the project-tagged line commits against MRD
    assert committed() == mrd_value
    assert rq.session.scalar(select(JournalHeader.id).limit(1)) is None  # nothing ever posted


def test_database_refuses_a_po_from_an_unapproved_requisition(rq):
    req = draft(rq)
    supplier = rq.session.scalars(select(Supplier).where(Supplier.code == "SUP-UK-TEST")).one()
    with pytest.raises(DBAPIError, match="approved requisition"):
        with rq.session.begin_nested():
            rq.session.execute(
                text(
                    "INSERT INTO purchase_orders (company_id, po_number, supplier_id, order_date, "
                    "currency_code, status, prepared_by_user_id, requisition_id, total_minor) "
                    "VALUES (:c, 'PO-UK-2026-0099', :s, '2026-11-10', 'GBP', 'draft', :u, :r, 0)"
                ),
                {"c": rq.mcuk, "s": supplier.id, "u": rq.u(BUYER), "r": req.id},
            )
