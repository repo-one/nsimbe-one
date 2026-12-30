"""Day 9 P4 round 2: the supplier invoice, payment approval and payment release hooks, each run
through the real engine function at both sides of the band boundary (see `approval_hooks`), in
GBP and in EUR (a EUR document in MCUK proves the functional conversion)."""

from datetime import date

import ap_world
import gl_world
import pytest
from ap_world import approved_invoice, full_batch, invoice_data
from approval_hooks import SCENARIOS, exercise
from sqlalchemy import select

from app.engines import ap as engine
from app.engines.ledger.money import convert_half_up
from app.models import SupplierPayment

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

SUPPLIERS = {"gbp": "SUP-UK-TEST", "eur": "SUP-DE-RHEIN"}
AMOUNT = 1_000_000  # transaction minor units
PAY_DATE = date(2026, 10, 26)
ACTOR = "oliver.grant"  # prepares and approves nothing else in these worlds


def goods(amount=AMOUNT):
    return [{"account_code": "5100", "description": "Goods", "amount_minor": amount}]


def approved_invoice_id(ap, currency):
    return approved_invoice(ap, counterparty_code=SUPPLIERS[currency], lines=goods()).id


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("currency", ["gbp", "eur"])
def test_ap_invoice_hook(ap, currency, scenario):
    invoice = engine.create_invoice_draft(
        ap.session,
        ap.u("sophie.hartley"),
        invoice_data(ap, counterparty_code=SUPPLIERS[currency], lines=goods()),
    )
    engine.submit_invoice(ap.session, ap.u("sophie.hartley"), invoice.id)
    if currency == "eur":
        assert invoice.currency_code == "EUR" and invoice.exchange_rate != "1.0000"
    amount = convert_half_up(invoice.total_minor, invoice.exchange_rate)  # independent figure
    assert (amount != AMOUNT) is (currency == "eur")
    exercise(
        scenario,
        session=ap.session,
        company_id=ap.mcuk,
        doc_code="ap_invoice",
        amount=amount,
        user_id=ap.u(ACTOR),
        approve=lambda uid: engine.approve_invoice(ap.session, uid, invoice.id),
        status=lambda: invoice.status,
    )


def _batch(ap, currency, approved):
    invoice_id = approved_invoice_id(ap, currency)
    payments = [{"counterparty_code": SUPPLIERS[currency], "invoice_ids": [invoice_id]}]
    if approved:
        batch = full_batch(ap, PAY_DATE, payments)
    else:
        batch = engine.create_payment_batch(
            ap.session, ap.u("sophie.hartley"), ap.mcuk, PAY_DATE, "1010", payments
        )
        engine.submit_payment_batch(ap.session, ap.u("sophie.hartley"), batch.id)
    rows = list(
        ap.session.scalars(
            select(SupplierPayment).where(SupplierPayment.payment_batch_id == batch.id)
        )
    )
    functional = sum(row.functional_paid_minor for row in rows)
    assert batch.total_functional_minor == functional
    if currency == "eur":
        assert functional != sum(row.amount_minor for row in rows)
    return batch, functional


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("currency", ["gbp", "eur"])
def test_ap_payment_approve_hook(ap, currency, scenario):
    batch, amount = _batch(ap, currency, approved=False)
    exercise(
        scenario,
        session=ap.session,
        company_id=ap.mcuk,
        doc_code="ap_payment_approve",
        amount=amount,
        user_id=ap.u(ACTOR),
        approve=lambda uid: engine.approve_payment_batch(ap.session, uid, batch.id),
        status=lambda: batch.status,
    )


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("currency", ["gbp", "eur"])
def test_ap_payment_release_hook(ap, currency, scenario):
    batch, amount = _batch(ap, currency, approved=True)
    assert batch.status == "approved"
    exercise(
        scenario,
        session=ap.session,
        company_id=ap.mcuk,
        doc_code="ap_payment_release",
        amount=amount,
        user_id=ap.u(ACTOR),
        approve=lambda uid: engine.release_payment_batch(ap.session, uid, batch.id),
        status=lambda: batch.status,
    )
