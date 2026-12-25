"""Day 3 piece P2: bar scenarios A (supplier to payment) and B (contractor, AP half) end to end
through the AP engine. Every input and expected figure is read from the frozen bar YAML at run
time; nothing from the bar is copied into this file. `bank_ref` dimensions are Day 4's.
"""

from datetime import date

import ap_world
import gl_world
from ap_world import (
    assert_journal_matches_bar,
    full_batch,
    ledger_balance,
    scenario,
)
from sqlalchemy import select

from app.engines import ap as engine
from app.models import AuditLog, SupplierPayment

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap


def _expected(scen, journal_id):
    return next(j for j in scen["expected"]["journals"] if j["id"] == journal_id)


def test_scenario_a_supplier_to_payment(ap):
    scen = scenario("A")
    inputs, figures = scen["inputs"], scen["expected"]["figures"]
    session = ap.session
    po_in, inv_in, pay_in = inputs["purchase_order"], inputs["supplier_invoice"], inputs["payment"]
    line_in = po_in["lines"][0]
    hannah, james = ap.u("hannah.doyle"), ap.u("james.holloway")

    # Purchase order prepared and approved by different users.
    po = engine.create_po_draft(
        session,
        hannah,
        {
            "company_id": ap.mcuk,
            "supplier_code": inputs["supplier"]["code"],
            "order_date": date.fromisoformat(po_in["date"]),
            "number": po_in["id"],
            "lines": [
                {
                    "description": line_in["description"],
                    "account_code": "5100",
                    "project_code": inputs["project"]["code"],
                    "quantity_centi": ap_world.centi(line_in["quantity_tonnes"]),
                    "unit": "tonne",
                    "unit_price_minor": line_in["unit_price_minor"],
                }
            ],
        },
    )
    assert po.po_number == po_in["id"] and po.total_minor == line_in["line_total_minor"]
    engine.submit_po(session, hannah, po.id)
    engine.approve_po(session, james, po.id)
    assert po.status == "approved" and po.approved_by_user_id != po.prepared_by_user_id

    # Goods receipt.
    grn_in = inputs["goods_received"]
    grn = engine.record_goods_receipt(
        session,
        ap.u("michael.brennan"),
        po.id,
        date.fromisoformat(grn_in["date"]),
        [{"line_number": 1, "quantity_received_centi": ap_world.centi(grn_in["quantity_tonnes"])}],
        number=grn_in["id"],
    )
    assert grn.grn_number == grn_in["id"]

    # Supplier invoice linked to the PO: three-way match passes with zero variances.
    (po_line_id,) = ap_world.po_line_ids(ap, po)
    invoice = engine.create_invoice_draft(
        session,
        ap.u("sophie.hartley"),
        {
            "company_id": ap.mcuk,
            "invoice_type": "standard",
            "counterparty_code": inputs["supplier"]["code"],
            "supplier_invoice_number": inv_in["id"],
            "invoice_date": date.fromisoformat(inv_in["date"]),
            "purchase_order_id": po.id,
            "lines": [
                {
                    "account_code": "5100",
                    "description": line_in["description"],
                    "project_code": inputs["project"]["code"],
                    "purchase_order_line_id": po_line_id,
                    "quantity_centi": ap_world.centi(inv_in["quantity_tonnes"]),
                    "unit_price_minor": inv_in["unit_price_minor"],
                }
            ],
        },
    )
    assert invoice.currency_code == inv_in["currency"]
    assert invoice.exchange_rate == inputs["rate_at_invoice_gl_date"]
    assert invoice.total_minor == inv_in["amount_minor"] == figures["invoice_amount_eur_minor"]
    assert invoice.functional_total_minor == figures["invoice_gbp_at_0_8650_minor"]
    assert invoice.due_date == date.fromisoformat(inv_in["due_date"])
    match = engine.match_purchase_order(session, invoice)
    assert match.status == "matched"
    assert all(
        d["quantity_variance_centi"] == 0 and d["price_variance_minor"] == 0 for d in match.lines
    )
    engine.submit_invoice(session, ap.u("sophie.hartley"), invoice.id)
    assert invoice.match_status == "matched"
    engine.approve_invoice(session, james, invoice.id)
    assert invoice.status == "approved" and invoice.journal_id is not None

    # A-J1 line by line.
    from app.models import JournalHeader

    j1 = session.get(JournalHeader, invoice.journal_id)
    expected_j1 = _expected(scen, "A-J1")
    assert_journal_matches_bar(ap, j1, expected_j1)
    assert j1.description == expected_j1["description"]
    assert j1.source == "ap_invoice" and j1.journal_number.startswith("AP-UK-2026-10-")
    assert j1.prepared_by_user_id != j1.approved_by_user_id

    # PO uninvoiced value and project cost.
    position = engine.po_position(session, po.id)
    assert position["totals"]["open_minor"] == figures["open_po_commitment_after_invoice_eur_minor"]
    assert position["lines"][0]["received_centi"] == position["lines"][0]["invoiced_centi"]
    assert ledger_balance(ap, "5100", project="LCT") == figures["project_lct_materials_cost_minor"]

    # Proposal then payment batch (created / approved / released by three different users).
    pay_date = date.fromisoformat(pay_in["date"])
    proposal = engine.prepare_payment_batch(session, ap.mcuk, pay_date, date(2026, 11, 30))
    (proposed,) = proposal["payments"]
    assert proposed["counterparty_code"] == inputs["supplier"]["code"]
    assert proposed["realised_fx_minor"] == figures["realised_fx_minor"]
    assert proposed["functional_paid_minor"] == figures["gbp_paid_at_0_8700_minor"]

    batch = full_batch(
        ap,
        pay_date,
        [
            {
                "counterparty_code": inputs["supplier"]["code"],
                "payment_number": pay_in["id"],
                "invoice_ids": [invoice.id],
            }
        ],
    )
    engine.release_payment_batch(session, ap.u("harriet.lowe"), batch.id)
    assert batch.status == "released"
    assert (
        len({batch.created_by_user_id, batch.approved_by_user_id, batch.released_by_user_id}) == 3
    )
    (payment,) = session.scalars(select(SupplierPayment)).all()
    assert payment.payment_number == pay_in["id"]
    assert payment.realised_fx_minor == figures["realised_fx_minor"]
    assert payment.functional_paid_minor == figures["gbp_paid_at_0_8700_minor"]
    assert payment.payment_rate == pay_in["bank_conversion_rate"]

    # A-J2 line by line.
    j2 = session.get(JournalHeader, payment.journal_id)
    expected_j2 = _expected(scen, "A-J2")
    assert_journal_matches_bar(ap, j2, expected_j2)
    assert j2.description == expected_j2["description"]
    assert j2.source == "ap_payment"
    assert j2.posted_by_user_id == ap.u("harriet.lowe")

    # Supplier settled: sub-ledger and ledger.
    balance = engine.calculate_invoice_balance(session, invoice.id)
    assert balance["open_minor"] == figures["supplier_balance_after_payment_minor"]
    assert balance["open_carrying_minor"] == 0 and balance["payment_status"] == "paid"
    code = inputs["supplier"]["code"]
    assert (
        ledger_balance(ap, "2100", counterparty=code)
        == figures["supplier_balance_after_payment_minor"]
    )
    after = figures["supplier_balance_after_payment_minor"]
    assert ledger_balance(ap, "2100", counterparty=code, currency="EUR") == after

    # Audit rows for the whole journey.
    actions = {a.action for a in session.scalars(select(AuditLog))}
    assert {
        "purchase_order.created",
        "purchase_order.submitted",
        "purchase_order.approved",
        "goods_receipt.created",
        "supplier_invoice.created",
        "supplier_invoice.submitted",
        "supplier_invoice.approved",
        "payment_batch.created",
        "payment_batch.submitted",
        "payment_batch.approved",
        "payment_batch.released",
    } <= actions


def test_scenario_b_contractor_self_bill_and_payment(ap):
    scen = scenario("B")
    inputs, figures = scen["inputs"], scen["expected"]["figures"]
    session = ap.session
    timesheet = ap_world.make_contractor_timesheet(ap)
    doc = inputs["payable_document"]
    amount = timesheet.hours_approved_centi * inputs["rate"]["hourly_rate_minor"] // 100
    assert amount == figures["approved_hours_payable_minor"]

    invoice = engine.create_invoice_draft(
        session,
        ap.u("sophie.hartley"),
        {
            "company_id": ap.mcuk,
            "invoice_type": "self_billed",
            "counterparty_code": inputs["contractor"]["code"],
            "supplier_invoice_number": doc["id"],
            "invoice_date": date.fromisoformat(doc["date"]),
            "timesheet_id": timesheet.id,
            "lines": [
                {
                    "account_code": "5200",
                    "description": "Approved hours",
                    "project_code": "LCT",
                    "quantity_centi": timesheet.hours_approved_centi,
                    "unit_price_minor": inputs["rate"]["hourly_rate_minor"],
                }
            ],
        },
    )
    assert invoice.total_minor == figures["approved_hours_payable_minor"]
    assert invoice.contractor_id is not None and invoice.supplier_id is None
    engine.submit_invoice(session, ap.u("sophie.hartley"), invoice.id)
    engine.approve_invoice(session, ap.u("james.holloway"), invoice.id)

    from app.models import JournalHeader

    j1 = session.get(JournalHeader, invoice.journal_id)
    expected_j1 = _expected(scen, "B-J1")
    assert_journal_matches_bar(ap, j1, expected_j1)
    assert j1.description == expected_j1["description"]
    assert (
        ledger_balance(ap, "5200", project="LCT") == figures["project_lct_subcontractor_cost_minor"]
    )

    code = inputs["contractor"]["code"]
    pay = inputs["payment"]
    batch = full_batch(
        ap,
        date.fromisoformat(pay["date"]),
        [{"counterparty_code": code, "payment_number": pay["id"], "invoice_ids": [invoice.id]}],
    )
    engine.release_payment_batch(session, ap.u("harriet.lowe"), batch.id)
    (payment,) = session.scalars(select(SupplierPayment)).all()
    assert payment.functional_paid_minor == figures["amount_paid_minor"]
    assert payment.realised_fx_minor == 0
    j2 = session.get(JournalHeader, payment.journal_id)
    expected_j2 = _expected(scen, "B-J2")
    assert_journal_matches_bar(ap, j2, expected_j2)
    assert j2.description == expected_j2["description"]
    assert (
        engine.calculate_invoice_balance(session, invoice.id)["open_minor"]
        == (figures["contractor_balance_after_payment_minor"])
    )
    assert (
        ledger_balance(ap, "2100", counterparty=code)
        == figures["contractor_balance_after_payment_minor"]
    )
