"""Open commitments of a project from purchase orders (Day 6 AC6)."""

from datetime import date

import ap_world
import gl_world
import pytest
from ap_world import add_rate, approved_invoice, approved_po, po_line_ids, po_lines, receive
from gl_world import project_id
from sqlalchemy import select

from app.engines import ap as ap_engine
from app.engines.projects.commitments import calculate_project_commitments
from app.models import ExchangeRate

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

AS_AT = date(2026, 10, 31)
SUPPLIER = "SUP-UK-TEST"  # GBP
PRICE = 100_000  # 1000.00 per tonne; quantity 10.00 tonnes = 10,000.00
QTY = 1000


def _po(ap, *, account="5100", order_date=date(2026, 10, 5), supplier=SUPPLIER, price=PRICE):
    return approved_po(
        ap,
        supplier=supplier,
        order_date=order_date,
        lines=po_lines(quantity_centi=QTY, price=price, account=account, project="BTH"),
    )


def _invoice(ap, po, *, quantity, number, on, supplier=SUPPLIER, price=PRICE):
    (line_id,) = po_line_ids(ap, po)
    line = {
        "account_code": "5100",
        "description": "steel",
        "project_code": "BTH",
        "quantity_centi": quantity,
        "unit_price_minor": price,
        "purchase_order_line_id": line_id,
    }
    return approved_invoice(
        ap,
        counterparty_code=supplier,
        supplier_invoice_number=number,
        invoice_date=on,
        purchase_order_id=po.id,
        lines=[line],
    )


def _calc(ap, as_at=AS_AT):
    return calculate_project_commitments(ap.session, project_id(ap, "BTH"), as_at)


def test_approved_po_is_fully_open_and_categorised(ap):
    _po(ap, account="5100")
    _po(ap, account="5200", order_date=date(2026, 10, 6))
    result = _calc(ap)
    assert result["total_minor"] == 2_000_000  # 2 x 10,000.00
    assert result["by_category"]["materials"] == 1_000_000
    assert result["by_category"]["subcontract"] == 1_000_000
    assert len(result["lines"]) == 2
    line = result["lines"][0]
    assert line["po_number"].startswith("PO-UK-")
    assert line["supplier_code"] == SUPPLIER
    assert line["ordered_minor"] == 1_000_000
    assert line["received_minor"] == 0 and line["invoiced_minor"] == 0
    assert line["flag"] is None


def test_partial_invoicing_reduces_open_and_never_below_zero(ap):
    po = _po(ap)
    receive(ap, po, quantity_centi=400, on=date(2026, 10, 8))
    _invoice(ap, po, quantity=400, number="INV-1", on=date(2026, 10, 10))
    line = _calc(ap)["lines"][0]
    assert line["received_minor"] == 400_000
    assert line["invoiced_minor"] == 400_000
    assert line["open_minor"] == 600_000
    receive(ap, po, quantity_centi=300, on=date(2026, 10, 12))  # received, not yet invoiced
    line = _calc(ap)["lines"][0]
    assert line["received_minor"] == 700_000
    assert line["open_minor"] == 600_000
    receive(ap, po, quantity_centi=300, on=date(2026, 10, 13))
    _invoice(ap, po, quantity=600, number="INV-2", on=date(2026, 10, 14))
    full = _calc(ap)
    assert full["lines"][0]["open_minor"] == 0
    assert full["total_minor"] == 0


def test_grn_not_invoiced_stays_open_and_shows_received(ap):
    po = _po(ap)
    receive(ap, po, quantity_centi=QTY, on=date(2026, 10, 9))
    line = _calc(ap)["lines"][0]
    assert line["received_minor"] == 1_000_000
    assert line["invoiced_minor"] == 0
    assert line["open_minor"] == 1_000_000


def test_cancelled_and_unapproved_pos_are_not_commitments(ap):
    cancelled = _po(ap)
    ap_engine.cancel_po(ap.session, ap.u("hannah.doyle"), cancelled.id)
    draft = ap_engine.create_po_draft(
        ap.session,
        ap.u("hannah.doyle"),
        {
            "company_id": ap.mcuk,
            "supplier_code": SUPPLIER,
            "order_date": date(2026, 10, 6),
            "lines": po_lines(quantity_centi=QTY, price=PRICE, project="BTH"),
        },
    )
    ap_engine.submit_po(ap.session, ap.u("hannah.doyle"), draft.id)  # pending, not approved
    assert _calc(ap)["total_minor"] == 0
    assert _calc(ap)["lines"] == []


def test_po_after_as_at_is_excluded(ap):
    _po(ap, order_date=date(2026, 11, 3))
    assert _calc(ap)["total_minor"] == 0
    assert _calc(ap, date(2026, 11, 3))["total_minor"] == 1_000_000


def test_invoice_after_as_at_does_not_reduce_open(ap):
    po = _po(ap)
    receive(ap, po, quantity_centi=QTY, on=date(2026, 10, 9))
    _invoice(ap, po, quantity=QTY, number="INV-LATE", on=date(2026, 11, 4))
    assert _calc(ap, AS_AT)["lines"][0]["open_minor"] == 1_000_000
    assert _calc(ap, AS_AT)["lines"][0]["invoiced_minor"] == 0
    assert _calc(ap, date(2026, 11, 4))["lines"][0]["open_minor"] == 0


def test_po_for_another_project_is_not_counted(ap):
    approved_po(
        ap,
        supplier=SUPPLIER,
        order_date=date(2026, 10, 5),
        lines=po_lines(quantity_centi=QTY, price=PRICE, project="LCT"),
    )
    assert _calc(ap)["total_minor"] == 0


def test_foreign_po_converted_at_as_at_rate(ap):
    on = date(2026, 10, 27)
    assert (
        ap.session.scalars(select(ExchangeRate.id).where(ExchangeRate.rate_date == on)).first()
        is None
    )
    add_rate(ap, on, "0.8000")
    approved_po(
        ap,
        supplier="SUP-DE-TEST",
        order_date=date(2026, 10, 5),
        lines=po_lines(quantity_centi=QTY, price=PRICE, project="BTH"),
    )
    result = _calc(ap, on)
    line = result["lines"][0]
    assert line["currency_code"] == "EUR"
    assert line["exchange_rate"] == "0.8000"
    assert line["open_transaction_minor"] == 1_000_000
    assert line["open_minor"] == 800_000
    assert result["total_minor"] == 800_000
    assert result["excluded_count"] == 0


def test_foreign_po_without_rate_is_flagged_and_excluded(ap):
    _po(ap)  # GBP, counted
    approved_po(
        ap,
        supplier="SUP-DE-TEST",
        order_date=date(2026, 10, 5),
        lines=po_lines(quantity_centi=QTY, price=PRICE, project="BTH"),
    )
    as_at = date(2026, 10, 30)
    assert (
        ap.session.scalars(select(ExchangeRate.id).where(ExchangeRate.rate_date == as_at)).first()
        is None
    )
    result = _calc(ap, as_at)
    flagged = [line for line in result["lines"] if line["excluded"]]
    assert len(flagged) == 1
    assert flagged[0]["flag"] == "no rate for EURGBP on 2026-10-30"
    assert flagged[0]["open_minor"] is None
    assert result["total_minor"] == 1_000_000  # the GBP order only
    assert result["excluded_count"] == 1
    assert result["flags"] == ["no rate for EURGBP on 2026-10-30"]


def test_commitment_is_not_actual_cost(ap):
    from app.engines.projects.actuals import calculate_project_actuals

    _po(ap)
    assert calculate_project_actuals(ap.session, project_id(ap, "BTH"), AS_AT)["total_minor"] == 0
    assert "never part of actual cost" in _calc(ap)["statement"]


def test_unknown_project_is_404(ap):
    from app.engines.errors import DocumentError

    with pytest.raises(DocumentError) as caught:
        calculate_project_commitments(ap.session, 999999, AS_AT)
    assert caught.value.http_status == 404
