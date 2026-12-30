"""Day 9 P4 round 2: the customer invoice and customer receipt hooks, each run through the real
engine function at both sides of the band boundary (see `approval_hooks`), in GBP and in EUR."""

import ar_world
import pytest
from approval_hooks import SCENARIOS, exercise

from app.engines.ar import (
    approve_customer_invoice,
    approve_receipt,
    create_customer_invoice_draft,
    create_receipt_draft,
    submit_customer_invoice,
    submit_receipt,
)
from app.engines.ledger.money import convert_half_up

aw = ar_world.aw
world = ar_world.world
world_template = ar_world.world_template

CUSTOMERS = {"gbp": "CUS-UK-TEST", "eur": "CUS-DE-EURO"}
AMOUNT = 1_000_000
ACTOR = "oliver.grant"


def _invoice(aw, currency, approve):
    if currency == "eur":
        ar_world.add_eur_customer(aw)
    invoice = create_customer_invoice_draft(
        aw.session,
        aw.uid("emma.whitfield"),
        {
            "company_id": aw.mcuk,
            "customer_code": CUSTOMERS[currency],
            "invoice_date": "2026-10-05",
            "lines": [{"description": "Works", "project_code": "TIU", "amount_minor": AMOUNT}],
        },
    )
    submit_customer_invoice(aw.session, aw.uid("emma.whitfield"), invoice.id)
    if approve:
        approve_customer_invoice(aw.session, aw.uid("james.holloway"), invoice.id)
    return invoice


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("currency", ["gbp", "eur"])
def test_ar_invoice_hook(aw, currency, scenario):
    invoice = _invoice(aw, currency, approve=False)
    amount = convert_half_up(invoice.gross_minor, invoice.exchange_rate)  # independent figure
    assert (amount != AMOUNT) is (currency == "eur")
    exercise(
        scenario,
        session=aw.session,
        company_id=aw.mcuk,
        doc_code="ar_invoice",
        amount=amount,
        user_id=aw.uid(ACTOR),
        approve=lambda uid: approve_customer_invoice(aw.session, uid, invoice.id),
        status=lambda: invoice.status,
    )


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("currency", ["gbp", "eur"])
def test_ar_receipt_hook(aw, currency, scenario):
    invoice = _invoice(aw, currency, approve=True)
    receipt = create_receipt_draft(
        aw.session,
        aw.uid("emma.whitfield"),
        {
            "company_id": aw.mcuk,
            "customer_code": CUSTOMERS[currency],
            "receipt_date": "2026-10-20",
            "amount_minor": AMOUNT,
            "currency_code": "EUR" if currency == "eur" else "GBP",
            "payer_reference": "PAYER REF 1",
            "allocations": [{"invoice_id": invoice.id, "amount_minor": AMOUNT}],
        },
    )
    submit_receipt(aw.session, aw.uid("emma.whitfield"), receipt.id)
    amount = convert_half_up(receipt.amount_minor, receipt.receipt_rate)  # independent figure
    assert (amount != AMOUNT) is (currency == "eur")
    exercise(
        scenario,
        session=aw.session,
        company_id=aw.mcuk,
        doc_code="ar_receipt",
        amount=amount,
        user_id=aw.uid(ACTOR),
        approve=lambda uid: approve_receipt(aw.session, uid, receipt.id),
        status=lambda: receipt.status,
    )
