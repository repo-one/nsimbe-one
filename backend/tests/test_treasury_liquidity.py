"""Day 5 P4: the 13-week liquidity forecast (AC12): buckets, overdue, currencies, assumptions."""

from datetime import timedelta

import ap_world
import gl_world
import pytest
import treasury_world as tw
from sqlalchemy import select

from app.engines import ap as ap_engine
from app.engines.errors import DocumentError
from app.engines.treasury import forecast_liquidity
from app.models import SupplierPayment

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

RATES = ap_world.bar_rates()
OCT = [d for d, _ in RATES if (d.year, d.month) == (RATES[-1][0].year, RATES[-1][0].month)]
FUND_DAY, AS_AT = OCT[0], OCT[-1]
GBP_FUNDS = 250_000_000
CUSTOMER = "CUS-UK-TEST"


def _ar(ap, amount, due_in):
    return tw.customer_invoice(
        ap,
        customer_code=CUSTOMER,
        amount_minor=amount,
        on=FUND_DAY,
        due=AS_AT + timedelta(days=due_in),
    )


def _ap(ap, number, amount, due_in):
    return tw.approved_supplier_invoice(
        ap, amount_minor=amount, on=FUND_DAY, due=AS_AT + timedelta(days=due_in), number=number
    )


def _bucket(currency, key):
    return next(b for b in currency.buckets if b.key == key)


def _world(ap):
    """GBP funds, six GBP receivables and five GBP payables around the as-at date."""
    tw.fund(ap, tw.gbp_bank(ap), GBP_FUNDS, FUND_DAY)
    for amount, due_in in (
        (100_000, -5),  # overdue
        (200_000, 0),  # week 1, first day
        (300_000, 6),  # week 1, last day
        (400_000, 7),  # week 2, first day
        (500_000, 90),  # week 13, last day
        (600_000, 91),  # beyond the horizon
    ):
        _ar(ap, amount, due_in)
    _ap(ap, "P-OVERDUE", 50_000, -10)
    _ap(ap, "P-WEEK1", 70_000, 3)
    paid = _ap(ap, "P-PAID", 90_000, 8)
    _ap(ap, "P-BATCHED", 130_000, 14)  # in an approved batch that is not released: still open
    _ap(ap, "P-BEYOND", 110_000, 200)
    release = ap.u("michael.brennan")
    batch = ap_world.full_batch(
        ap, FUND_DAY, [{"counterparty_code": "SUP-UK-TEST", "invoice_ids": [paid.id]}]
    )
    ap_engine.release_payment_batch(ap.session, release, batch.id)
    ap.session.commit()
    assert ap.session.scalars(select(SupplierPayment)).all()
    return 90_000


def test_buckets_overdue_first_then_weeks_and_running_closings(ap):
    released = _world(ap)
    forecast = forecast_liquidity(ap.session, ap.mcuk, AS_AT)
    assert (forecast.weeks, forecast.as_at, forecast.functional_currency) == (13, AS_AT, "GBP")
    gbp = forecast.currencies[0]
    assert gbp.currency_code == "GBP"
    assert gbp.opening_cash_minor == GBP_FUNDS - released  # the released payment left the bank
    assert [b.key for b in gbp.buckets] == ["overdue", *[f"week_{n}" for n in range(1, 14)]]
    overdue, week1, week2, week3 = (gbp.buckets[i] for i in range(4))
    assert (overdue.label, overdue.start_date, overdue.end_date) == (
        "Overdue",
        None,
        AS_AT - timedelta(days=1),
    )
    assert (week1.label, week1.start_date, week1.end_date) == (
        "Week 1",
        AS_AT,
        AS_AT + timedelta(days=6),
    )
    assert week2.start_date == AS_AT + timedelta(days=7)
    assert (overdue.receipts_minor, overdue.payments_minor) == (100_000, 50_000)
    assert (week1.receipts_minor, week1.payments_minor) == (200_000 + 300_000, 70_000)
    assert (week2.receipts_minor, week2.payments_minor) == (400_000, 0)  # P-PAID was released
    assert (week3.receipts_minor, week3.payments_minor) == (0, 130_000)  # the unreleased batch
    last = gbp.buckets[-1]
    assert last.key == "week_13" and last.receipts_minor == 500_000 and last.payments_minor == 0
    assert (gbp.beyond_horizon_receipts_minor, gbp.beyond_horizon_payments_minor) == (
        600_000,
        110_000,
    )
    # the opening of a bucket is the closing of the previous one
    running = gbp.opening_cash_minor
    for bucket in gbp.buckets:
        assert bucket.opening_minor == running
        assert (
            bucket.closing_minor
            == bucket.opening_minor + bucket.receipts_minor - bucket.payments_minor
        )
        running = bucket.closing_minor
    assert gbp.closing_minor == running
    assert running == GBP_FUNDS - released + (100_000 + 200_000 + 300_000 + 400_000 + 500_000) - (
        50_000 + 70_000 + 130_000
    )
    # the functional currency needs no conversion
    assert (gbp.rate, gbp.closing_functional_minor) == ("1.0000", gbp.closing_minor)
    assert forecast.total_closing_functional_minor == gbp.closing_minor


def test_a_part_received_foreign_invoice_is_forecast_in_its_own_currency(ap):
    figures = tw.spec()["expected"]["figures"]
    _, invoice, _, _ = tw.contract_world(ap)
    forecast = forecast_liquidity(ap.session, ap.mcuk, AS_AT)
    assert [c.currency_code for c in forecast.currencies] == ["GBP", "EUR"]  # functional first
    eur = forecast.currencies[1]
    assert eur.opening_cash_minor == figures["receipt_eur_minor"]  # the EUR bank account's balance
    index = (invoice.due_date - AS_AT).days // 7 + 1
    due_bucket = _bucket(eur, f"week_{index}")
    assert due_bucket.receipts_minor == figures["open_debtor_at_31_oct_eur_minor"]
    assert sum(b.receipts_minor for b in eur.buckets) == figures["open_debtor_at_31_oct_eur_minor"]
    assert (
        eur.closing_minor
        == figures["receipt_eur_minor"] + figures["open_debtor_at_31_oct_eur_minor"]
    )
    # indicative functional value at the as-at rate
    rate = tw.rate_on(AS_AT)
    assert eur.rate == rate
    assert eur.opening_functional_minor == tw.half_up(eur.opening_cash_minor, rate)
    assert eur.closing_functional_minor == tw.half_up(eur.closing_minor, rate)
    assert forecast.total_closing_functional_minor == (
        forecast.currencies[0].closing_functional_minor + eur.closing_functional_minor
    )


def test_a_missing_rate_leaves_the_functional_value_empty(ap):
    tw.contract_world(ap)
    day_without_rate = AS_AT + timedelta(days=1)
    forecast = forecast_liquidity(ap.session, ap.mcuk, day_without_rate)
    eur = next(c for c in forecast.currencies if c.currency_code == "EUR")
    assert eur.rate is None and eur.closing_functional_minor is None
    assert forecast.total_closing_functional_minor is None


def test_documents_dated_after_the_as_at_date_are_not_forecast(ap):
    tw.fund(ap, tw.gbp_bank(ap), GBP_FUNDS, FUND_DAY)
    tw.customer_invoice(
        ap, customer_code=CUSTOMER, amount_minor=700_000, on=AS_AT + timedelta(days=1)
    )
    forecast = forecast_liquidity(ap.session, ap.mcuk, AS_AT)
    assert sum(b.receipts_minor for b in forecast.currencies[0].buckets) == 0
    later = forecast_liquidity(ap.session, ap.mcuk, AS_AT + timedelta(days=1))
    assert sum(b.receipts_minor for b in later.currencies[0].buckets) == 700_000


def test_overdue_items_are_in_the_first_bucket_even_far_back(ap):
    tw.fund(ap, tw.gbp_bank(ap), GBP_FUNDS, FUND_DAY)
    tw.customer_invoice(ap, customer_code=CUSTOMER, amount_minor=123_456, on=FUND_DAY, due=FUND_DAY)
    gbp = forecast_liquidity(ap.session, ap.mcuk, AS_AT).currencies[0]
    assert gbp.buckets[0].key == "overdue" and gbp.buckets[0].receipts_minor == 123_456


def test_weeks_and_other_inputs_are_validated(ap):
    tw.fund(ap, tw.gbp_bank(ap), GBP_FUNDS, FUND_DAY)
    assert len(forecast_liquidity(ap.session, ap.mcuk, AS_AT, 1).currencies[0].buckets) == 2
    assert len(forecast_liquidity(ap.session, ap.mcuk, AS_AT, 26).currencies[0].buckets) == 27
    for bad in (0, 27, -1, True, "13", None, 1.5):
        with pytest.raises(DocumentError) as raised:
            forecast_liquidity(ap.session, ap.mcuk, AS_AT, bad)
        assert raised.value.code == "invalid_weeks"
    with pytest.raises(DocumentError) as raised:
        forecast_liquidity(ap.session, 9999, AS_AT)
    assert raised.value.http_status == 404
    with pytest.raises(DocumentError) as raised:
        forecast_liquidity(ap.session, ap.mcuk, "2026-10-31")
    assert raised.value.code == "invalid_date"


def test_the_assumptions_are_stated_and_a_company_without_data_is_empty(ap):
    forecast = forecast_liquidity(ap.session, ap.company_ids["MPME"], AS_AT)
    assert forecast.assumptions and any("weighting" in text for text in forecast.assumptions)
    assert any("Payroll" in text for text in forecast.assumptions)
    (gbp,) = [c for c in forecast.currencies if c.currency_code == "GBP"]  # MPME's GBP account
    assert gbp.opening_cash_minor == 0
    assert all(b.receipts_minor == b.payments_minor == 0 for b in gbp.buckets)
    assert forecast.assumptions is not forecast_liquidity(ap.session, ap.mcuk, AS_AT).assumptions


def test_an_inactive_account_that_still_holds_money_is_in_the_opening_cash(ap):
    bank = tw.gbp_bank(ap)
    tw.fund(ap, bank, GBP_FUNDS, FUND_DAY)
    bank.is_active = False
    ap.session.flush()
    gbp = forecast_liquidity(ap.session, ap.mcuk, AS_AT).currencies[0]
    assert gbp.opening_cash_minor == GBP_FUNDS
    empty = ap_world.add_bank_account(
        ap.session, ap.mcuk, code="BA-UK-GBP-03", currency="GBP", gl_code="1012", active=False
    )
    assert empty.is_active is False
    assert (
        forecast_liquidity(ap.session, ap.mcuk, AS_AT).currencies[0].opening_cash_minor == GBP_FUNDS
    )
