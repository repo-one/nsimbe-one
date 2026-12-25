"""Day 3 piece P2 round 2: carrying amount equals the posted 2100 amount (residue case) and is
cleared exactly by payment; contractors are paid only through a self-bill of approved hours."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import ap_world
import gl_world
from ap_world import approved_invoice, full_batch, invoice_data, journal_lines, ledger_balance
from sqlalchemy import func, select
from test_ap_workflow import (
    HANNAH,
    HARRIET,
    SOPHIE,
    _approve_credit_note,
    _credit_note,
    refused,
)

from app.engines import ap as engine
from app.models import (
    ContractorAssignment,
    JournalHeader,
    Project,
    SupplierInvoice,
    SupplierPayment,
    Timesheet,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

CODE = "SUP-DE-RHEIN"


def _residue_lines(count=7, first=333):
    return [
        {
            "account_code": "5100",
            "description": f"Part {n}",
            "project_code": "LCT",
            "amount_minor": first + n,
        }
        for n in range(count)
    ]


def _half_up(amount, rate):
    return int((Decimal(amount) * Decimal(rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def test_multi_line_eur_invoice_carrying_is_the_posted_2100_amount(ap):
    """The critic's probe: 7 lines EUR 333..339 at 0.8650. The residue lands on 2100, so the
    carrying amount is what the journal posted, and payment clears exactly that."""
    session = ap.session
    invoice = approved_invoice(ap, lines=_residue_lines())
    line_sum = sum(_half_up(333 + n, "0.8650") for n in range(7))
    total_converted = _half_up(sum(333 + n for n in range(7)), "0.8650")
    assert line_sum != total_converted  # the residue case really occurs
    header = session.get(JournalHeader, invoice.journal_id)
    assert header.total_debit_minor == header.total_credit_minor == line_sum
    assert invoice.functional_total_minor == line_sum  # the posted 2100 amount, not convert()
    assert ledger_balance(ap, "2100", counterparty=CODE) == -invoice.functional_total_minor
    balance = engine.calculate_invoice_balance(session, invoice.id)
    assert balance["open_carrying_minor"] == line_sum
    assert any(x.transaction_amount_minor == 0 for x in journal_lines(ap, invoice.journal_id))

    pay = date(2026, 10, 26)
    proposal = engine.prepare_payment_batch(session, ap.mcuk, pay, date(2026, 12, 31))
    (proposed,) = proposal["payments"]
    paid = _half_up(invoice.total_minor, "0.8700")
    assert proposed["carrying_minor"] == line_sum
    assert proposed["functional_paid_minor"] == paid
    assert proposed["realised_fx_minor"] == line_sum - paid

    batch = full_batch(ap, pay, [{"counterparty_code": CODE, "invoice_ids": [invoice.id]}])
    engine.release_payment_batch(session, ap.u(HARRIET), batch.id)
    (payment,) = session.scalars(select(SupplierPayment)).all()
    assert payment.carrying_amount_minor == line_sum
    assert payment.realised_fx_minor == line_sum - paid == proposed["realised_fx_minor"]
    pay_lines = journal_lines(ap, payment.journal_id)
    adjustments = [x for x in pay_lines if x.description == "Carrying amount adjustment"]
    assert len(adjustments) == 1 and adjustments[0].transaction_amount_minor == 0
    assert adjustments[0].counterparty_code == CODE
    assert adjustments[0].reference == invoice.supplier_invoice_number
    header = session.get(JournalHeader, payment.journal_id)
    assert header.total_debit_minor == header.total_credit_minor
    cleared = sum(
        x.functional_amount_minor if x.side == "Dr" else -x.functional_amount_minor
        for x in pay_lines
        if x.account_id == pay_lines[0].account_id
    )
    assert cleared == line_sum
    assert ledger_balance(ap, "2100", counterparty=CODE) == 0
    assert ledger_balance(ap, "2100", counterparty=CODE, currency="EUR") == 0
    assert engine.calculate_invoice_balance(session, invoice.id)["open_carrying_minor"] == 0


def test_credit_note_with_residue_invoice_clears_to_zero(ap):
    session = ap.session
    invoice = approved_invoice(ap, lines=_residue_lines())
    note = _credit_note(ap, invoice, 1000, on=date(2026, 10, 15))
    _approve_credit_note(ap, note)
    assert note.functional_amount_minor == _half_up(1000, "0.8660")
    balance = engine.calculate_invoice_balance(session, invoice.id)
    open_carrying = invoice.functional_total_minor - note.functional_amount_minor
    assert balance["open_carrying_minor"] == open_carrying
    assert ledger_balance(ap, "2100", counterparty=CODE) == -open_carrying
    batch = full_batch(
        ap,
        date(2026, 10, 26),
        [{"counterparty_code": CODE, "invoice_ids": [invoice.id], "credit_note_ids": [note.id]}],
    )
    engine.release_payment_batch(session, ap.u(HARRIET), batch.id)
    (payment,) = session.scalars(select(SupplierPayment)).all()
    paid = _half_up(invoice.total_minor - 1000, "0.8700")
    assert payment.functional_paid_minor == paid
    assert payment.carrying_amount_minor == open_carrying
    assert payment.realised_fx_minor == open_carrying - paid
    header = session.get(JournalHeader, payment.journal_id)
    assert header.total_debit_minor == header.total_credit_minor
    assert ledger_balance(ap, "2100", counterparty=CODE) == 0
    assert ledger_balance(ap, "2100", counterparty=CODE, currency="EUR") == 0


def _self_bill(ap, timesheet, line=None, **overrides):
    base_line = {
        "account_code": "5200",
        "description": "Approved hours",
        "project_code": "LCT",
        "quantity_centi": timesheet.hours_approved_centi,
        "unit_price_minor": 6250,
        **(line or {}),
    }
    data = invoice_data(
        ap,
        invoice_type="self_billed",
        counterparty_code="CON-UK-OKAFOR",
        invoice_date=date(2026, 10, 26),
        timesheet_id=timesheet.id,
        supplier_invoice_number=None,
        lines=[base_line],
    )
    data.update(overrides)
    return engine.create_invoice_draft(ap.session, ap.u(SOPHIE), data)


def test_contractor_is_paid_only_through_a_self_bill_of_approved_hours(ap):
    session = ap.session
    timesheet = ap_world.make_contractor_timesheet(ap)
    plain = invoice_data(ap, counterparty_code="CON-UK-OKAFOR", invoice_date=date(2026, 10, 26))
    plain["lines"] = [{"account_code": "5200", "description": "Hours", "amount_minor": 1000000}]
    with refused("contractor_requires_self_bill"):
        engine.create_invoice_draft(session, ap.u(SOPHIE), plain)
    with refused("self_bill_hours_invalid") as ctx:  # includes the 20 disputed hours
        _self_bill(ap, timesheet, {"quantity_centi": 16000})
    assert ctx.error.extra["approved_centi"] == 14000
    with refused("self_bill_hours_invalid"):
        _self_bill(ap, timesheet, {"quantity_centi": 13999})
    with refused("self_bill_rate_invalid"):
        _self_bill(ap, timesheet, {"unit_price_minor": 6251})
    with refused("self_bill_account_invalid"):
        _self_bill(ap, timesheet, {"account_code": "5100"})
    other_project = session.scalars(
        select(Project).where(Project.company_id == ap.mcuk, Project.code != "LCT")
    ).first()
    with refused("self_bill_project_invalid"):
        _self_bill(ap, timesheet, {"project_code": other_project.code})
    with refused("invalid_lines"):
        _self_bill(ap, timesheet, lines=[])
    half = {
        "account_code": "5200",
        "description": "Hours",
        "project_code": "LCT",
        "quantity_centi": 7000,
        "unit_price_minor": 6250,
    }
    with refused("self_bill_lines_invalid"):
        _self_bill(ap, timesheet, lines=[half, half])
    with refused("amount_mismatch"):  # an amount that is not hours x rate
        _self_bill(ap, timesheet, {"amount_minor": 1000000})
    with refused("timesheet_mismatch"):  # another contractor's timesheet
        _self_bill(ap, timesheet, counterparty_code="CON-UK-TEST")
    assignment = session.scalars(select(ContractorAssignment)).one()
    pending = Timesheet(
        company_id=ap.mcuk,
        timesheet_number="TS-UK-2026-0002",
        assignment_id=assignment.id,
        period_start=date(2026, 10, 26),
        period_end=date(2026, 11, 6),
        submitted_date=date(2026, 11, 6),
        hours_submitted_centi=8000,
        status="submitted",
        recorded_by_user_id=ap.u(HANNAH),
    )
    session.add(pending)
    session.flush()
    with refused("timesheet_not_approved"):
        _self_bill(ap, pending)
    assert session.scalar(select(func.count()).select_from(SupplierInvoice)) == 0
    good = _self_bill(ap, timesheet)
    assert good.total_minor == 875000
    with refused("self_bill_hours_invalid"):  # an update cannot smuggle in disputed hours
        engine.update_invoice_draft(
            session, ap.u(SOPHIE), good.id, {"lines": [{**half, "quantity_centi": 16000}]}
        )
