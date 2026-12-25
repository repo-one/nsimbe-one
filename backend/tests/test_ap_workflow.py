"""Day 3 piece P2: AP engine rules around the bar journeys: master data, procurement, duplicate
check, three-way match, segregation of duties, credit notes, payment batches, realised FX,
periods, numbering and audit rows."""

from datetime import date

import ap_world
import gl_world
import pytest
from ap_world import (
    add_rate,
    approved_invoice,
    approved_po,
    full_batch,
    invoice_data,
    journal_lines,
    ledger_balance,
    po_line_ids,
    po_lines,
    receive,
)
from sqlalchemy import func, select

from app.engines import ap as engine
from app.engines.errors import DocumentError
from app.models import (
    AuditLog,
    JournalHeader,
    JournalLine,
    PaymentBatch,
    Project,
    SupplierInvoice,
    SupplierPayment,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

SOPHIE, JAMES, HANNAH = "sophie.hartley", "james.holloway", "hannah.doyle"
RICHARD, HARRIET = "richard.ashworth", "harriet.lowe"


def refused(code, status=None):
    """`with refused('x'):` the block must raise DocumentError with this code."""

    class _Ctx:
        def __enter__(self):
            return self

        def __exit__(self, kind, value, trace):
            assert kind is DocumentError, f"expected DocumentError {code}, got {kind}"
            assert value.code == code, f"{value.code}: {value.message}"
            if status is not None:
                assert value.http_status == status
            self.error = value
            return True

    return _Ctx()


def audit_actions(ap):
    return {(a.entity_type, a.action) for a in ap.session.scalars(select(AuditLog))}


# ----------------------------------------------------------------------------- master data


def test_supplier_create_and_update(ap):
    session, base = ap.session, {"company_id": ap.mcuk}
    data = {
        **base,
        "code": "SUP-UK-NEWCO",
        "name": "New Co Ltd",
        "country_code": "GB",
        "currency_code": "GBP",
        "payment_terms_days": 45,
        "supplier_type": "plant",
    }
    supplier = engine.create_supplier(session, ap.u(SOPHIE), data)
    assert supplier.id and supplier.payment_terms_days == 45 and supplier.is_active
    with refused("duplicate_code", 409):
        engine.create_supplier(session, ap.u(SOPHIE), {**data, "name": "Other"})
    with refused("duplicate_name", 409):
        engine.create_supplier(session, ap.u(SOPHIE), {**data, "code": "SUP-UK-NEWCO2"})
    with refused("invalid_party_code"):
        engine.create_supplier(session, ap.u(SOPHIE), {**data, "code": "CUS-UK-X1", "name": "A"})
    with refused("invalid_amount"):
        engine.create_supplier(
            session,
            ap.u(SOPHIE),
            {**data, "code": "SUP-UK-LONGTERM", "name": "B", "payment_terms_days": 181},
        )
    with refused("unknown_currency"):
        engine.create_supplier(
            session,
            ap.u(SOPHIE),
            {**data, "code": "SUP-UK-NOCCY", "name": "C", "currency_code": "XXX"},
        )
    with refused("immutable_field"):
        engine.update_supplier(session, ap.u(SOPHIE), supplier.id, {"code": "SUP-UK-OTHER"})
    updated = engine.update_supplier(
        session,
        ap.u(SOPHIE),
        supplier.id,
        {"name": "New Co Limited", "payment_terms_days": 0, "currency_code": "EUR"},
    )
    assert updated.name == "New Co Limited" and updated.currency_code == "EUR"
    approved_po(ap, supplier="SUP-UK-NEWCO", order_date=date(2026, 10, 1), lines=po_lines())
    with refused("currency_locked", 409):
        engine.update_supplier(session, ap.u(SOPHIE), supplier.id, {"currency_code": "GBP"})
    assert {("supplier", "supplier.created"), ("supplier", "supplier.updated")} <= audit_actions(ap)


# ----------------------------------------------------------------------------- procurement


def test_po_workflow_sod_reject_cancel_and_audit(ap):
    session = ap.session
    po = engine.create_po_draft(
        session,
        ap.u(HANNAH),
        {
            "company_id": ap.mcuk,
            "supplier_code": "SUP-DE-RHEIN",
            "order_date": date(2026, 10, 1),
            "lines": po_lines(),
        },
    )
    assert po.status == "draft" and po.currency_code == "EUR" and po.total_minor == 12500000
    updated = engine.update_po_draft(
        session, ap.u(HANNAH), po.id, {"lines": po_lines(quantity_centi=10000)}
    )
    assert updated.total_minor == 6250000
    engine.submit_po(session, ap.u(HANNAH), po.id)
    with refused("segregation_of_duties", 403):
        engine.approve_po(session, ap.u(HANNAH), po.id)
    assert po.status == "pending_approval"
    engine.reject_po(session, ap.u(JAMES), po.id, "Quantity too high")
    assert po.status == "rejected" and po.rejection_reason == "Quantity too high"
    with refused("invalid_status", 409):
        engine.approve_po(session, ap.u(JAMES), po.id)

    other = approved_po(ap, order_date=date(2026, 10, 1))
    engine.cancel_po(session, ap.u(JAMES), other.id)
    assert other.status == "cancelled"
    third = approved_po(ap, order_date=date(2026, 10, 1))
    receive(ap, third, quantity_centi=100, on=date(2026, 10, 2))
    with refused("po_in_use", 409):
        engine.cancel_po(session, ap.u(JAMES), third.id)
    assert {
        ("purchase_order", "purchase_order.created"),
        ("purchase_order", "purchase_order.updated"),
        ("purchase_order", "purchase_order.submitted"),
        ("purchase_order", "purchase_order.approved"),
        ("purchase_order", "purchase_order.rejected"),
        ("purchase_order", "purchase_order.cancelled"),
        ("goods_receipt", "goods_receipt.created"),
    } <= audit_actions(ap)


def test_po_line_account_project_and_unit_rules(ap):
    session = ap.session
    base = {
        "company_id": ap.mcuk,
        "supplier_code": "SUP-DE-RHEIN",
        "order_date": date(2026, 10, 1),
    }
    for account in ("2100", "1200", "4000", "9999"):  # control, asset, income, unknown
        with refused("invalid_account" if account != "9999" else "unknown_account"):
            engine.create_po_draft(
                session, ap.u(HANNAH), {**base, "lines": po_lines(account=account)}
            )
    with refused("invalid_unit"):
        engine.create_po_draft(session, ap.u(HANNAH), {**base, "lines": po_lines(unit="kg")})
    foreign = session.scalars(select(Project).where(Project.company_id != ap.mcuk)).first()
    assert foreign is not None
    with refused("project_wrong_company"):
        engine.create_po_draft(
            session, ap.u(HANNAH), {**base, "lines": po_lines(project=foreign.code)}
        )
    with refused("unknown_counterparty"):  # a supplier of another company
        engine.create_po_draft(
            session, ap.u(HANNAH), {**base, "supplier_code": "SUP-IE-TEST", "lines": po_lines()}
        )
    expense = engine.create_po_draft(
        session, ap.u(HANNAH), {**base, "lines": po_lines(account="6300", project=None)}
    )
    assert expense.total_minor == 12500000


def test_goods_receipt_rules_and_po_position(ap):
    session = ap.session
    po = engine.create_po_draft(
        session,
        ap.u(HANNAH),
        {
            "company_id": ap.mcuk,
            "supplier_code": "SUP-DE-RHEIN",
            "order_date": date(2026, 10, 1),
            "lines": po_lines(),
        },
    )
    with refused("invalid_status", 409):  # not approved
        receive(ap, po)
    engine.submit_po(session, ap.u(HANNAH), po.id)
    engine.approve_po(session, ap.u(JAMES), po.id)
    with refused("invalid_date"):
        receive(ap, po, on=date(2026, 9, 1))
    receive(ap, po, quantity_centi=15000)
    with refused("over_receipt", 422) as ctx:
        receive(ap, po, quantity_centi=6000, on=date(2026, 10, 3))
    assert ctx.error.extra["lines"][0]["already_received_centi"] == 15000
    receive(ap, po, quantity_centi=5000, on=date(2026, 10, 3))  # exactly the rest
    with refused("over_receipt"):
        receive(ap, po, quantity_centi=1, on=date(2026, 10, 4))
    position = engine.po_position(session, po.id)
    line = position["lines"][0]
    assert line["ordered_centi"] == line["received_centi"] == 20000
    assert line["invoiced_centi"] == 0 and line["open_centi"] == 20000
    assert position["totals"]["open_minor"] == position["totals"]["ordered_minor"] == 12500000


def test_number_series_auto_and_user_supplied(ap):
    session = ap.session
    first = approved_po(ap, order_date=date(2026, 10, 1))
    second = approved_po(ap, order_date=date(2026, 10, 1))
    assert (first.po_number, second.po_number) == ("PO-UK-2026-0001", "PO-UK-2026-0002")
    supplied = approved_po(ap, order_date=date(2026, 10, 1), number="PO-UK-2026-0412")
    assert supplied.po_number == "PO-UK-2026-0412"
    assert approved_po(ap, order_date=date(2026, 10, 1)).po_number == "PO-UK-2026-0413"
    for bad, code in (("PO-UK-2025-0100", "invalid_number"), ("PO-EU-2026-0100", "invalid_number")):
        with refused(code, 422):
            engine.create_po_draft(
                session,
                ap.u(HANNAH),
                {
                    "company_id": ap.mcuk,
                    "supplier_code": "SUP-DE-RHEIN",
                    "order_date": date(2026, 10, 1),
                    "number": bad,
                    "lines": po_lines(),
                },
            )
    with refused("number_in_use", 409):
        approved_po(ap, order_date=date(2026, 10, 1), number="PO-UK-2026-0412")
    assert receive(ap, first).grn_number == "GRN-UK-2026-0001"
    assert receive(ap, second, number="GRN-UK-2026-0791").grn_number == "GRN-UK-2026-0791"
    assert receive(ap, supplied, on=date(2026, 10, 3)).grn_number == "GRN-UK-2026-0792"


# ----------------------------------------------------------------------------- invoices


def test_duplicate_invoice_exact_refused_possible_flagged(ap):
    session = ap.session
    original = engine.create_invoice_draft(session, ap.u(SOPHIE), invoice_data(ap))
    with refused("duplicate_invoice", 409) as ctx:
        engine.create_invoice_draft(
            session, ap.u(SOPHIE), invoice_data(ap, supplier_invoice_number=" rb 2026/88213 ")
        )
    assert ctx.error.extra["existing_invoice_id"] == original.id
    found = engine.check_duplicate_invoice(
        session, ap.mcuk, "SUP-DE-RHEIN", "RB-2026-88213", 12500000, date(2026, 10, 5)
    )
    assert found.exact.id == original.id and found.possible == []
    # Same supplier, amount and date under another number: allowed, flagged.
    second = engine.create_invoice_draft(
        session, ap.u(SOPHIE), invoice_data(ap, supplier_invoice_number="RB-2026-88214")
    )
    assert second.possible_duplicate_of_id == original.id
    check = engine.check_duplicate_invoice(
        session, ap.mcuk, "SUP-DE-RHEIN", "RB-2026-99999", 12500000, date(2026, 10, 5)
    )
    assert check.exact is None and {i.id for i in check.possible} == {original.id, second.id}
    # exclude_id removes the invoice itself.
    own = engine.check_duplicate_invoice(
        session, ap.mcuk, "SUP-DE-RHEIN", "RB-2026-88213", 12500000, date(2026, 10, 5), original.id
    )
    assert own.exact is None
    # A different supplier may reuse the number.
    other = engine.create_invoice_draft(
        session,
        ap.u(SOPHIE),
        invoice_data(ap, counterparty_code="SUP-DE-TEST"),
    )
    assert other.possible_duplicate_of_id is None
    # A cancelled invoice is not an exact duplicate, but its number stays used (database key).
    engine.cancel_invoice(session, ap.u(SOPHIE), original.id)
    assert (
        engine.check_duplicate_invoice(
            session, ap.mcuk, "SUP-DE-RHEIN", "RB-2026-88213", 1, date(2026, 10, 5)
        ).exact
        is None
    )
    with refused("number_in_use", 409):
        engine.create_invoice_draft(session, ap.u(SOPHIE), invoice_data(ap))


def test_invoice_defaults_rate_due_date_and_update(ap):
    invoice = engine.create_invoice_draft(ap.session, ap.u(SOPHIE), invoice_data(ap))
    assert invoice.due_date == date(2026, 11, 4) and invoice.exchange_rate == "0.8650"
    assert invoice.currency_code == "EUR" and invoice.functional_total_minor == 10812500
    gbp = engine.create_invoice_draft(
        ap.session, ap.u(SOPHIE), invoice_data(ap, counterparty_code="SUP-UK-TEST")
    )
    assert gbp.exchange_rate == "1.0000" and gbp.currency_code == "GBP"
    assert gbp.functional_total_minor == gbp.total_minor
    changed = engine.update_invoice_draft(
        ap.session,
        ap.u(SOPHIE),
        invoice.id,
        {"invoice_date": date(2026, 10, 15), "due_date": date(2026, 12, 1)},
    )
    assert changed.exchange_rate == "0.8660" and changed.due_date == date(2026, 12, 1)
    with refused("immutable_field"):
        engine.update_invoice_draft(
            ap.session, ap.u(SOPHIE), invoice.id, {"counterparty_code": "SUP-DE-TEST"}
        )
    with refused("amount_mismatch"):
        engine.update_invoice_draft(
            ap.session,
            ap.u(SOPHIE),
            invoice.id,
            {"lines": [{**invoice_data(ap)["lines"][0], "amount_minor": 5}]},
        )
    with refused("invalid_date"):
        engine.update_invoice_draft(
            ap.session, ap.u(SOPHIE), invoice.id, {"due_date": date(2026, 10, 1)}
        )


def test_rate_not_found_refused(ap):
    with refused("rate_not_found", 422):
        engine.create_invoice_draft(
            ap.session, ap.u(SOPHIE), invoice_data(ap, invoice_date=date(2026, 10, 6))
        )
    approved = approved_invoice(ap)
    with refused("rate_not_found"):
        engine.prepare_payment_batch(ap.session, ap.mcuk, date(2026, 10, 27), date(2026, 12, 31))
    assert approved.status == "approved"


def test_match_variance_blocks_submit_quantity_and_price(ap):
    session = ap.session
    po = approved_po(ap, order_date=date(2026, 9, 28))
    (line_id,) = po_line_ids(ap, po)
    receive(ap, po, quantity_centi=15000)

    def with_po(quantity=20000, price=62500, **kw):
        line = {**invoice_data(ap)["lines"][0], "purchase_order_line_id": line_id}
        line.update(quantity_centi=quantity, unit_price_minor=price)
        return invoice_data(ap, purchase_order_id=po.id, lines=[line], **kw)

    over = engine.create_invoice_draft(session, ap.u(SOPHIE), with_po())
    assert over.match_status == "variance"
    with refused("match_variance", 422) as ctx:
        engine.submit_invoice(session, ap.u(SOPHIE), over.id)
    detail = ctx.error.extra["lines"][0]
    assert detail["quantity_variance_centi"] == 5000 and detail["price_variance_minor"] == 0
    assert over.status == "draft"

    dear = engine.create_invoice_draft(
        session,
        ap.u(SOPHIE),
        with_po(quantity=15000, price=63000, supplier_invoice_number="RB-2"),
    )
    with refused("match_variance") as ctx:
        engine.submit_invoice(session, ap.u(SOPHIE), dear.id)
    assert ctx.error.extra["lines"][0]["price_variance_minor"] == 500
    assert ctx.error.extra["lines"][0]["quantity_variance_centi"] == 0

    fine = engine.create_invoice_draft(
        session, ap.u(SOPHIE), with_po(quantity=15000, supplier_invoice_number="RB-3")
    )
    assert fine.match_status == "matched"
    engine.submit_invoice(session, ap.u(SOPHIE), fine.id)
    # What is pending counts as invoiced: a second invoice for the same goods is a variance.
    again = engine.create_invoice_draft(
        session, ap.u(SOPHIE), with_po(quantity=15000, supplier_invoice_number="RB-4")
    )
    with refused("match_variance") as ctx:
        engine.submit_invoice(session, ap.u(SOPHIE), again.id)
    assert ctx.error.extra["lines"][0]["already_invoiced_centi"] == 15000
    engine.approve_invoice(session, ap.u(JAMES), fine.id)
    assert engine.po_position(session, po.id)["lines"][0]["invoiced_centi"] == 15000
    # The rest after a further receipt matches.
    receive(ap, po, quantity_centi=5000, on=date(2026, 10, 3))
    rest = engine.create_invoice_draft(
        session, ap.u(SOPHIE), with_po(quantity=5000, supplier_invoice_number="RB-5")
    )
    assert rest.match_status == "matched"
    # Currency and supplier must match the PO.
    with refused("po_supplier_mismatch"):
        engine.create_invoice_draft(
            session,
            ap.u(SOPHIE),
            with_po(counterparty_code="SUP-DE-TEST", supplier_invoice_number="RB-6"),
        )


def test_invoice_without_po_is_not_required_and_unlinked_line_is_variance(ap):
    plain = engine.create_invoice_draft(ap.session, ap.u(SOPHIE), invoice_data(ap))
    assert engine.match_purchase_order(ap.session, plain).status == "not_required"
    po = approved_po(ap, order_date=date(2026, 9, 28))
    linked = engine.create_invoice_draft(
        ap.session,
        ap.u(SOPHIE),
        invoice_data(ap, supplier_invoice_number="RB-7", purchase_order_id=po.id),
    )
    assert linked.match_status == "variance"
    assert engine.match_purchase_order(ap.session, linked).lines[0]["reason"] == (
        "line_not_on_purchase_order"
    )


def test_invoice_sod_reject_cancel_and_audit(ap):
    session = ap.session
    invoice = engine.create_invoice_draft(session, ap.u(SOPHIE), invoice_data(ap))
    engine.submit_invoice(session, ap.u(SOPHIE), invoice.id)
    with refused("segregation_of_duties", 403):
        engine.approve_invoice(session, ap.u(SOPHIE), invoice.id)
    assert invoice.status == "pending_approval" and invoice.journal_id is None
    engine.reject_invoice(session, ap.u(JAMES), invoice.id, "Wrong project")
    assert invoice.status == "rejected"
    with refused("invalid_status", 409):
        engine.submit_invoice(session, ap.u(SOPHIE), invoice.id)
    engine.cancel_invoice(session, ap.u(SOPHIE), invoice.id)
    assert invoice.status == "cancelled"
    with refused("invalid_status"):
        engine.cancel_invoice(session, ap.u(SOPHIE), invoice.id)
    approved = approved_invoice(ap, supplier_invoice_number="RB-9")
    with refused("invalid_status"):  # approved invoices cannot be cancelled
        engine.cancel_invoice(session, ap.u(SOPHIE), approved.id)
    assert {
        ("supplier_invoice", "supplier_invoice.created"),
        ("supplier_invoice", "supplier_invoice.submitted"),
        ("supplier_invoice", "supplier_invoice.rejected"),
        ("supplier_invoice", "supplier_invoice.cancelled"),
        ("supplier_invoice", "supplier_invoice.approved"),
    } <= audit_actions(ap)
    entry = session.scalars(
        select(AuditLog).where(AuditLog.action == "supplier_invoice.approved")
    ).one()
    assert entry.actor_user_id == ap.u(JAMES) and entry.company_id == ap.mcuk


def test_multi_line_invoice_posts_balanced_with_rounding_residue(ap):
    lines = [
        {
            "account_code": "5100",
            "description": f"Part {n}",
            "project_code": "LCT",
            "amount_minor": 33,
        }
        for n in range(3)
    ]
    invoice = approved_invoice(ap, lines=lines)
    posted = journal_lines(ap, invoice.journal_id)
    header = ap.session.get(JournalHeader, invoice.journal_id)
    assert header.total_debit_minor == header.total_credit_minor
    assert [(x.side, x.account_id is not None) for x in posted[:3]] == [("Dr", True)] * 3
    assert posted[3].side == "Cr" and posted[3].counterparty_code == "SUP-DE-RHEIN"
    residue = posted[-1]
    assert residue.transaction_amount_minor == 0 and residue.functional_amount_minor == 1


def test_period_closed_refusals(ap):
    session = ap.session
    gl_world.set_period_status(ap, "MCUK", "Oct 2026", "closed")
    draft = engine.create_invoice_draft(session, ap.u(SOPHIE), invoice_data(ap))
    with refused("period_not_open", 409):
        engine.submit_invoice(session, ap.u(SOPHIE), draft.id)
    assert draft.status == "draft"
    gl_world.set_period_status(ap, "MCUK", "Oct 2026", "open")
    engine.submit_invoice(session, ap.u(SOPHIE), draft.id)
    gl_world.set_period_status(ap, "MCUK", "Oct 2026", "closed")
    with refused("period_not_open", 409):
        engine.approve_invoice(session, ap.u(JAMES), draft.id)
    assert draft.status == "pending_approval" and draft.journal_id is None
    assert session.scalar(select(func.count()).select_from(JournalHeader)) == 0
    gl_world.set_period_status(ap, "MCUK", "Oct 2026", "open")
    engine.approve_invoice(session, ap.u(JAMES), draft.id)
    # Payment: batch submit and release check the payment date's period.
    batch = engine.create_payment_batch(
        session,
        ap.u(SOPHIE),
        ap.mcuk,
        date(2026, 10, 26),
        "1010",
        [{"counterparty_code": "SUP-DE-RHEIN", "invoice_ids": [draft.id]}],
    )
    gl_world.set_period_status(ap, "MCUK", "Oct 2026", "closed")
    with refused("period_not_open", 409):
        engine.submit_payment_batch(session, ap.u(SOPHIE), batch.id)
    gl_world.set_period_status(ap, "MCUK", "Oct 2026", "open")
    engine.submit_payment_batch(session, ap.u(SOPHIE), batch.id)
    engine.approve_payment_batch(session, ap.u(RICHARD), batch.id)
    gl_world.set_period_status(ap, "MCUK", "Oct 2026", "closed")
    with refused("period_not_open", 409):
        engine.release_payment_batch(session, ap.u(HARRIET), batch.id)
    assert batch.status == "approved"
    assert session.scalar(select(func.count()).select_from(JournalHeader)) == 1


def test_self_billed_invoice_rules(ap):
    timesheet = ap_world.make_contractor_timesheet(ap)
    data = invoice_data(
        ap,
        invoice_type="self_billed",
        counterparty_code="CON-UK-OKAFOR",
        invoice_date=date(2026, 10, 26),
        timesheet_id=timesheet.id,
        supplier_invoice_number=None,
        lines=[
            {
                "account_code": "5200",
                "description": "Approved hours",
                "project_code": "LCT",
                "quantity_centi": 14000,
                "unit_price_minor": 6250,
            }
        ],
    )
    with refused("timesheet_required"):
        engine.create_invoice_draft(ap.session, ap.u(SOPHIE), {**data, "timesheet_id": None})
    with refused("invalid_party"):
        engine.create_invoice_draft(
            ap.session, ap.u(SOPHIE), {**data, "counterparty_code": "SUP-DE-RHEIN"}
        )
    invoice = engine.create_invoice_draft(ap.session, ap.u(SOPHIE), data)
    assert invoice.supplier_invoice_number == "SB-UK-2026-0001"  # auto series
    assert invoice.due_date == date(2026, 11, 25)
    with refused("self_bill_exists", 409):
        engine.create_invoice_draft(
            ap.session, ap.u(SOPHIE), {**data, "supplier_invoice_number": "SB-UK-2026-0002"}
        )


# ----------------------------------------------------------------------------- credit notes


def _credit_note(ap, invoice, amount, number="CN-1", on=date(2026, 10, 15), **kw):
    return engine.create_credit_note_draft(
        ap.session,
        ap.u(SOPHIE),
        {
            "supplier_invoice_id": invoice.id,
            "credit_note_number": number,
            "credit_note_date": on,
            "amount_minor": amount,
            "reason": "Damaged goods",
            **kw,
        },
    )


def _approve_credit_note(ap, note):
    engine.submit_credit_note(ap.session, ap.u(SOPHIE), note.id)
    return engine.approve_credit_note(ap.session, ap.u(JAMES), note.id)


def test_credit_note_rules_sod_and_journal(ap):
    session = ap.session
    invoice = approved_invoice(ap)
    with refused("credit_exceeds_open", 422):
        _credit_note(ap, invoice, 12500001)
    with refused("invalid_date"):
        _credit_note(ap, invoice, 1000, on=date(2026, 10, 1))
    note = _credit_note(ap, invoice, 1000000)
    assert note.account_id and note.project_id  # defaults from the invoice's first line
    assert note.exchange_rate == "0.8660" and note.functional_amount_minor == 866000
    with refused("duplicate_credit_note", 409):
        _credit_note(ap, invoice, 5, number="cn 1")
    engine.submit_credit_note(session, ap.u(SOPHIE), note.id)
    with refused("segregation_of_duties", 403):
        engine.approve_credit_note(session, ap.u(SOPHIE), note.id)
    assert note.status == "pending_approval"
    engine.approve_credit_note(session, ap.u(JAMES), note.id)
    posted = journal_lines(ap, note.journal_id)
    assert [(x.side, x.currency_code, x.transaction_amount_minor) for x in posted] == [
        ("Dr", "EUR", 1000000),
        ("Cr", "EUR", 1000000),
    ]
    assert posted[0].counterparty_code == "SUP-DE-RHEIN" and posted[0].reference == "CN-1"
    assert posted[1].project_id == note.project_id
    header = session.get(JournalHeader, note.journal_id)
    assert header.source == "ap_credit_note" and header.description == "Supplier credit note CN-1"
    balance = engine.calculate_invoice_balance(session, invoice.id)
    assert balance["credited_minor"] == 1000000 and balance["open_minor"] == 11500000
    assert balance["open_carrying_minor"] == 10812500 - 866000
    # Another credit note cannot exceed what is still open.
    with refused("credit_exceeds_open"):
        _credit_note(ap, invoice, 11500001, number="CN-2")
    rejected = _credit_note(ap, invoice, 100, number="CN-3")
    engine.submit_credit_note(session, ap.u(SOPHIE), rejected.id)
    engine.reject_credit_note(session, ap.u(JAMES), rejected.id, "Not agreed")
    assert rejected.status == "rejected"
    updated = engine.update_credit_note_draft(
        session,
        ap.u(SOPHIE),
        _credit_note(ap, invoice, 200, number="CN-4").id,
        {"amount_minor": 300},
    )
    assert updated.amount_minor == 300
    assert {
        ("supplier_credit_note", "supplier_credit_note.created"),
        ("supplier_credit_note", "supplier_credit_note.updated"),
        ("supplier_credit_note", "supplier_credit_note.submitted"),
        ("supplier_credit_note", "supplier_credit_note.approved"),
        ("supplier_credit_note", "supplier_credit_note.rejected"),
    } <= audit_actions(ap)


def test_credit_note_flows_into_payment_gbp(ap):
    session = ap.session
    invoice = approved_invoice(
        ap,
        counterparty_code="SUP-UK-TEST",
        lines=[{"account_code": "5100", "description": "Goods", "amount_minor": 100000}],
    )
    note = _credit_note(ap, invoice, 20000)
    _approve_credit_note(ap, note)
    balance = engine.calculate_invoice_balance(session, invoice.id)
    assert balance["open_minor"] == 80000 and balance["payment_status"] == "unpaid"
    # Paying the invoice without its credit note is refused: it would leave 2100 uncleared.
    with refused("credit_note_required"):
        engine.create_payment_batch(
            session,
            ap.u(SOPHIE),
            ap.mcuk,
            date(2026, 10, 26),
            "1010",
            [{"counterparty_code": "SUP-UK-TEST", "invoice_ids": [invoice.id]}],
        )
    proposal = engine.prepare_payment_batch(
        session, ap.mcuk, date(2026, 10, 26), date(2026, 12, 31)
    )
    (proposed,) = proposal["payments"]
    assert proposed["amount_minor"] == 80000 and proposed["functional_paid_minor"] == 80000
    assert proposed["realised_fx_minor"] == 0
    assert [d["id"] for d in proposed["credit_notes"]] == [note.id]
    batch = full_batch(
        ap,
        date(2026, 10, 26),
        [
            {
                "counterparty_code": "SUP-UK-TEST",
                "invoice_ids": [invoice.id],
                "credit_note_ids": [note.id],
            }
        ],
    )
    engine.release_payment_batch(session, ap.u(HARRIET), batch.id)
    (payment,) = session.scalars(select(SupplierPayment)).all()
    posted = journal_lines(ap, payment.journal_id)
    assert [(x.account_id and x.side, x.functional_amount_minor) for x in posted] == [
        ("Dr", 100000),
        ("Cr", 20000),
        ("Cr", 80000),
    ]
    assert ledger_balance(ap, "2100", counterparty="SUP-UK-TEST") == 0
    final = engine.calculate_invoice_balance(session, invoice.id)
    assert final["open_minor"] == 0 and final["paid_minor"] == 80000
    assert final["payment_status"] == "paid"


def test_credit_note_flows_into_payment_eur_with_realised_fx(ap):
    session = ap.session
    invoice = approved_invoice(
        ap, lines=[{"account_code": "5100", "description": "Goods", "amount_minor": 100000}]
    )
    note = _credit_note(ap, invoice, 10000, on=date(2026, 10, 15))
    _approve_credit_note(ap, note)
    batch = full_batch(
        ap,
        date(2026, 10, 26),
        [
            {
                "counterparty_code": "SUP-DE-RHEIN",
                "invoice_ids": [invoice.id],
                "credit_note_ids": [note.id],
            }
        ],
    )
    engine.release_payment_batch(session, ap.u(HARRIET), batch.id)
    (payment,) = session.scalars(select(SupplierPayment)).all()
    assert payment.amount_minor == 90000 and payment.functional_paid_minor == 78300
    assert payment.carrying_amount_minor == 86500 - 8660
    assert payment.realised_fx_minor == 86500 - 8660 - 78300  # a loss of 460
    posted = journal_lines(ap, payment.journal_id)
    assert [
        (x.side, x.currency_code, x.transaction_amount_minor, x.functional_amount_minor)
        for x in posted
    ] == [
        ("Dr", "EUR", 100000, 86500),
        ("Cr", "EUR", 10000, 8660),
        ("Dr", "GBP", 460, 460),
        ("Cr", "GBP", 78300, 78300),
    ]
    assert ledger_balance(ap, "2100", counterparty="SUP-DE-RHEIN") == 0
    assert ledger_balance(ap, "2100", counterparty="SUP-DE-RHEIN", currency="EUR") == 0


def test_credit_note_refused_while_invoice_in_a_live_batch_and_when_unapproved(ap):
    draft = engine.create_invoice_draft(ap.session, ap.u(SOPHIE), invoice_data(ap))
    with refused("invalid_status", 409):
        _credit_note(ap, draft, 100)
    invoice = approved_invoice(ap, supplier_invoice_number="RB-20")
    engine.create_payment_batch(
        ap.session,
        ap.u(SOPHIE),
        ap.mcuk,
        date(2026, 10, 26),
        "1010",
        [{"counterparty_code": "SUP-DE-RHEIN", "invoice_ids": [invoice.id]}],
    )
    with refused("invoice_in_batch", 409):
        _credit_note(ap, invoice, 100)
    assert engine.calculate_invoice_balance(ap.session, invoice.id)["payment_status"] == "in_batch"


def test_fully_credited_invoice_is_credited_not_payable(ap):
    invoice = approved_invoice(ap)
    _approve_credit_note(ap, _credit_note(ap, invoice, 12500000))
    balance = engine.calculate_invoice_balance(ap.session, invoice.id)
    assert balance["open_minor"] == 0 and balance["payment_status"] == "credited"
    proposal = engine.prepare_payment_batch(
        ap.session, ap.mcuk, date(2026, 10, 26), date(2026, 12, 31)
    )
    assert proposal["payments"] == []


# ----------------------------------------------------------------------------- payments


def test_calculate_realised_fx_sign_convention():
    assert engine.calculate_realised_fx(10812500, 10875000, "liability") == -62500
    assert engine.calculate_realised_fx(10812500, 10750000, "liability") == 62500
    assert engine.calculate_realised_fx(100, 110, "asset") == 10
    assert engine.calculate_realised_fx(110, 100, "asset") == -10
    with pytest.raises(ValueError):
        engine.calculate_realised_fx(1, 1, "equity")


def test_realised_fx_gain_when_payment_rate_is_lower(ap):
    session = ap.session
    add_rate(ap, date(2026, 10, 29), "0.8600")  # test-only rate below the invoice rate
    invoice = approved_invoice(
        ap, lines=[{"account_code": "5100", "description": "Goods", "amount_minor": 100000}]
    )
    batch = full_batch(
        ap,
        date(2026, 10, 29),
        [{"counterparty_code": "SUP-DE-RHEIN", "invoice_ids": [invoice.id]}],
    )
    engine.release_payment_batch(session, ap.u(HARRIET), batch.id)
    (payment,) = session.scalars(select(SupplierPayment)).all()
    assert payment.realised_fx_minor == 500  # a gain: carrying 86500, paid 86000
    posted = journal_lines(ap, payment.journal_id)
    fx_line = next(
        x
        for x in posted
        if x.currency_code == "GBP" and x.side == "Cr" and x.transaction_amount_minor == 500
    )
    assert fx_line.functional_amount_minor == 500
    assert [x.side for x in posted] == ["Dr", "Cr", "Cr"]
    assert ledger_balance(ap, "7100") == -500  # credit balance = gain
    assert ledger_balance(ap, "2100", counterparty="SUP-DE-RHEIN") == 0


def test_proposal_filters_by_due_date_and_batch(ap):
    session = ap.session
    invoice = approved_invoice(ap)
    pay = date(2026, 10, 26)
    assert engine.prepare_payment_batch(session, ap.mcuk, pay, date(2026, 11, 3))["payments"] == []
    proposal = engine.prepare_payment_batch(session, ap.mcuk, pay, date(2026, 11, 4))
    (proposed,) = proposal["payments"]
    assert proposed["invoices"][0]["number"] == "RB-2026-88213"
    assert proposal["total_functional_minor"] == 10875000
    assert proposal["total_realised_fx_minor"] == -62500
    engine.create_payment_batch(
        session,
        ap.u(SOPHIE),
        ap.mcuk,
        pay,
        "1010",
        [{"counterparty_code": "SUP-DE-RHEIN", "invoice_ids": [invoice.id]}],
    )
    assert engine.prepare_payment_batch(session, ap.mcuk, pay, date(2026, 11, 4))["payments"] == []


def test_batch_sod_and_status_rules(ap):
    session = ap.session
    invoice = approved_invoice(ap)
    batch = engine.create_payment_batch(
        session,
        ap.u(SOPHIE),
        ap.mcuk,
        date(2026, 10, 26),
        "1010",
        [{"counterparty_code": "SUP-DE-RHEIN", "invoice_ids": [invoice.id]}],
    )
    assert batch.batch_number == "PB-UK-2026-0001" and batch.status == "draft"
    assert batch.payment_count == 1 and batch.total_functional_minor == 10875000
    with refused("invalid_status", 409):
        engine.approve_payment_batch(session, ap.u(RICHARD), batch.id)
    engine.submit_payment_batch(session, ap.u(SOPHIE), batch.id)
    with refused("segregation_of_duties", 403):
        engine.approve_payment_batch(session, ap.u(SOPHIE), batch.id)
    engine.approve_payment_batch(session, ap.u(RICHARD), batch.id)
    for who in (SOPHIE, RICHARD):  # creator and approver may not release
        with refused("segregation_of_duties", 403):
            engine.release_payment_batch(session, ap.u(who), batch.id)
    assert batch.status == "approved"
    assert session.scalar(select(func.count()).select_from(JournalHeader)) == 1  # invoice only
    engine.release_payment_batch(session, ap.u(HARRIET), batch.id)
    with refused("invalid_status", 409):
        engine.release_payment_batch(session, ap.u(HARRIET), batch.id)
    with refused("invalid_status", 409):
        engine.cancel_payment_batch(session, ap.u(SOPHIE), batch.id)
    assert {
        ("payment_batch", "payment_batch.created"),
        ("payment_batch", "payment_batch.released"),
    } <= audit_actions(ap)


def test_batch_validation_rules(ap):
    session = ap.session
    invoice = approved_invoice(ap)
    gbp = approved_invoice(ap, counterparty_code="SUP-UK-TEST")
    draft = engine.create_invoice_draft(
        session, ap.u(SOPHIE), invoice_data(ap, supplier_invoice_number="RB-30")
    )
    pay = date(2026, 10, 26)

    def create(payments, **kw):
        return engine.create_payment_batch(
            session,
            ap.u(SOPHIE),
            ap.mcuk,
            kw.pop("on", pay),
            kw.pop("bank", "1010"),
            payments,
            **kw,
        )

    one = {"counterparty_code": "SUP-DE-RHEIN", "invoice_ids": [invoice.id]}
    with refused("invalid_bank_account"):
        create([one], bank="1020")
    with refused("invalid_payment"):
        create([])
    with refused("invalid_status", 409):
        create([{**one, "invoice_ids": [draft.id]}])
    with refused("document_party_mismatch"):
        create([{"counterparty_code": "SUP-UK-TEST", "invoice_ids": [invoice.id]}])
    with refused("duplicate_counterparty"):
        create([one, one])
    with refused("payment_before_document"):
        create([one], on=date(2026, 10, 1))
    with refused("invalid_number"):
        create([{**one, "payment_number": "PAY-XX-1"}])
    with refused("rate_not_found"):
        create([one], on=date(2026, 10, 27))
    with refused("invalid_number"):
        create([one], number="PB-UK-2025-0001")
    # Numbering: user-supplied and auto payment numbers in one batch never collide.
    batch = create(
        [
            {"counterparty_code": "SUP-UK-TEST", "invoice_ids": [gbp.id]},
            {**one, "payment_number": "PAY-UK-0001"},
        ]
    )
    numbers = sorted(
        p.payment_number
        for p in session.scalars(
            select(SupplierPayment).where(SupplierPayment.payment_batch_id == batch.id)
        )
    )
    assert numbers == ["PAY-UK-0001", "PAY-UK-0002"]
    with refused("number_in_use", 409):
        create(
            [
                {
                    "counterparty_code": "SUP-DE-TEST",
                    "invoice_ids": [1],
                    "payment_number": "PAY-UK-0001",
                }
            ]
        )


def test_one_live_batch_per_document(ap):
    session = ap.session
    invoice = approved_invoice(ap)
    pay = date(2026, 10, 26)
    payments = [{"counterparty_code": "SUP-DE-RHEIN", "invoice_ids": [invoice.id]}]
    first = engine.create_payment_batch(session, ap.u(SOPHIE), ap.mcuk, pay, "1010", payments)
    with refused("already_in_batch", 409):
        engine.create_payment_batch(session, ap.u(SOPHIE), ap.mcuk, pay, "1010", payments)
    engine.submit_payment_batch(session, ap.u(SOPHIE), first.id)
    engine.reject_payment_batch(session, ap.u(RICHARD), first.id, "Hold this supplier")
    assert first.status == "rejected"
    second = engine.create_payment_batch(session, ap.u(SOPHIE), ap.mcuk, pay, "1010", payments)
    engine.cancel_payment_batch(session, ap.u(SOPHIE), second.id)
    third = engine.create_payment_batch(session, ap.u(SOPHIE), ap.mcuk, pay, "1010", payments)
    assert third.status == "draft"
    assert session.scalar(select(func.count()).select_from(PaymentBatch)) == 3


def test_release_is_all_or_nothing(ap, monkeypatch):
    from app.engines.ap import payments as payments_module

    session = ap.session
    eur = approved_invoice(ap)
    gbp = approved_invoice(ap, counterparty_code="SUP-UK-TEST")
    batch = full_batch(
        ap,
        date(2026, 10, 26),
        [
            {"counterparty_code": "SUP-DE-RHEIN", "invoice_ids": [eur.id]},
            {"counterparty_code": "SUP-UK-TEST", "invoice_ids": [gbp.id]},
        ],
    )
    session.commit()
    real = payments_module.post_journal
    calls = []

    def flaky(session_, **kwargs):
        calls.append(kwargs["source_reference"])
        if len(calls) == 2:
            raise DocumentError("journal_invalid", "Simulated failure on the second payment.", 422)
        return real(session_, **kwargs)

    monkeypatch.setattr(payments_module, "post_journal", flaky)
    with refused("journal_invalid"):
        engine.release_payment_batch(session, ap.u(HARRIET), batch.id)
    assert batch.status == "approved"  # never marked released
    session.rollback()  # the caller's rollback removes the first payment's journal
    assert session.scalar(select(func.count()).select_from(JournalHeader)) == 2  # invoices only
    assert all(p.journal_id is None for p in session.scalars(select(SupplierPayment)))
    assert session.get(PaymentBatch, batch.id).status == "approved"
    monkeypatch.setattr(payments_module, "post_journal", real)
    engine.release_payment_batch(session, ap.u(HARRIET), batch.id)
    assert session.get(PaymentBatch, batch.id).status == "released"
    assert all(p.journal_id is not None for p in session.scalars(select(SupplierPayment)))
    posted = session.scalars(
        select(JournalHeader).where(JournalHeader.source == "ap_payment")
    ).all()
    assert len(posted) == 2 and all(j.status == "posted" for j in posted)
    assert session.scalar(select(func.count()).select_from(JournalLine)) > 0


def test_functional_currency_supplier_payment_has_no_fx_line(ap):
    invoice = approved_invoice(
        ap,
        counterparty_code="SUP-UK-TEST",
        lines=[{"account_code": "6300", "description": "Power", "amount_minor": 4321}],
    )
    batch = full_batch(
        ap, date(2026, 10, 26), [{"counterparty_code": "SUP-UK-TEST", "invoice_ids": [invoice.id]}]
    )
    engine.release_payment_batch(ap.session, ap.u(HARRIET), batch.id)
    (payment,) = ap.session.scalars(select(SupplierPayment)).all()
    assert payment.realised_fx_minor == 0 and payment.payment_rate == "1.0000"
    assert len(journal_lines(ap, payment.journal_id)) == 2
    assert ledger_balance(ap, "1010") == -4321


def test_engine_leaves_the_transaction_to_the_caller(ap):
    """Nothing is committed: after a rollback every document the engine wrote is gone."""
    ap.session.commit()
    approved_invoice(ap)
    assert ap.session.scalar(select(func.count()).select_from(SupplierInvoice)) == 1
    ap.session.rollback()
    assert ap.session.scalar(select(func.count()).select_from(SupplierInvoice)) == 0
    assert ap.session.scalar(select(func.count()).select_from(JournalHeader)) == 0
