"""Day 5 P4: currency exposure, monetary per currency plus economic exposure of contracts (AC8)."""

from datetime import date, timedelta

import ap_world
import gl_world
import treasury_world as tw
from sqlalchemy import select

from app.engines.treasury import contract_fx_summary, currency_exposure
from app.models import Customer, JournalLine

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap


def _as_at() -> date:
    return date.fromisoformat(tw.spec()["inputs"]["month_end_date"])


def test_monetary_exposure_per_currency_is_valued_at_the_as_at_rate(ap):
    figures = tw.spec()["expected"]["figures"]
    tw.contract_world(ap)
    report = currency_exposure(ap.session, ap.mcuk, _as_at())
    assert (report.company_id, report.as_at, report.functional_currency) == (
        ap.mcuk,
        _as_at(),
        "GBP",
    )
    (eur,) = report.currencies
    receipt = tw.spec()["inputs"]["receipt"]["eur_minor"]
    assert eur.currency_code == "EUR" and eur.items == 2  # the EUR bank account and the debtor
    assert eur.monetary_assets_minor == receipt + figures["open_debtor_at_31_oct_eur_minor"]
    assert eur.monetary_liabilities_minor == 0
    assert eur.net_exposure_minor == eur.monetary_assets_minor
    assert eur.carrying_minor == (
        figures["receipt_gbp_at_0_8710_minor"]
        + figures["open_debtor_carrying_before_revaluation_minor"]
    )
    rate = tw.spec()["inputs"]["month_end_closing_rate"]
    assert eur.as_at_rate == rate and eur.missing_rate_message is None
    assert eur.valued_minor == tw.half_up(eur.net_exposure_minor, rate)
    assert {item.account_code for item in report.items} == {"1020", "1100"}


def test_contract_exposure_is_labelled_not_posted_and_matches_the_bar_figures(ap):
    spec = tw.spec()
    figures = spec["expected"]["figures"]
    contract, _, _, _ = tw.contract_world(ap)
    report = currency_exposure(ap.session, ap.mcuk, _as_at())
    (exposure,) = report.contracts
    assert exposure.contract_id == contract.id
    assert exposure.contract_number == spec["inputs"]["project"]["contract"]
    assert exposure.customer_name == spec["inputs"]["customer"]["name"]
    assert exposure.currency_code == "EUR" and exposure.title == spec["inputs"]["project"]["name"]
    assert exposure.contract_value_minor == figures["contract_value_eur_minor"]
    assert exposure.unbilled_minor == figures["unbilled_contract_value_eur_minor"]
    assert exposure.signing_rate == spec["inputs"]["rate_at_signing"]
    assert exposure.as_at_rate == spec["inputs"]["month_end_closing_rate"]
    assert (
        exposure.unbilled_at_signing_rate_minor
        == figures["unbilled_exposure_at_signing_rate_minor"]
    )
    assert (
        exposure.unbilled_at_as_at_rate_minor == figures["unbilled_exposure_at_closing_rate_minor"]
    )
    assert (
        exposure.movement_since_signing_minor
        == (figures["fx_movement_on_unbilled_exposure_since_signing_not_posted_minor"])
    )
    assert "not posted" in exposure.label.lower()
    summary = contract_fx_summary(ap.session, contract.id, _as_at())
    assert exposure.movement_since_signing_minor == (
        summary.fx_movement_on_unbilled_exposure_since_signing_not_posted_minor
    )
    # reading the exposure wrote no journal line for the movement
    assert not ap.session.scalars(
        select(JournalLine.id).where(
            JournalLine.functional_amount_minor == exposure.movement_since_signing_minor
        )
    ).all()


def test_without_a_rate_for_the_date_values_are_none_with_a_message(ap):
    tw.contract_world(ap)
    no_rate = _as_at() + timedelta(days=1)
    report = currency_exposure(ap.session, ap.mcuk, no_rate)
    (eur,) = report.currencies
    assert eur.as_at_rate is None and eur.valued_minor is None
    assert f"no rate for EUR to GBP on {no_rate.isoformat()}" in eur.missing_rate_message
    assert eur.net_exposure_minor > 0  # the unvalued exposure is still reported
    (contract,) = report.contracts
    assert contract.as_at_rate is None
    assert (
        contract.unbilled_at_as_at_rate_minor is None
        and contract.movement_since_signing_minor is None
    )
    assert contract.unbilled_at_signing_rate_minor > 0  # the signing value needs no as-at rate
    assert "no rate for EUR to GBP" in contract.missing_rate_message


def test_only_active_foreign_currency_contracts_signed_by_the_date_count(ap):
    contract, _, _, _ = tw.contract_world(ap)
    # signed after the as-at date: not an exposure yet
    before_signing = contract.signed_on - timedelta(days=1)
    assert currency_exposure(ap.session, ap.mcuk, before_signing).contracts == []
    # a functional-currency contract has no FX exposure
    customer = ap.session.scalars(select(Customer).where(Customer.code == "CUS-UK-TEST")).one()
    tw.register_contract(
        ap,
        customer_id=customer.id,
        contract_number="CT-UK-2026-008",
        currency_code="GBP",
        contract_value_minor=500_000,
        milestones=[
            {"code": "A", "description": "A", "share_percent": "100", "amount_minor": 500_000}
        ],
    )
    assert [
        c.contract_number for c in currency_exposure(ap.session, ap.mcuk, _as_at()).contracts
    ] == [contract.contract_number]
    # a completed contract is no longer active
    contract.status = "completed"
    ap.session.flush()
    assert currency_exposure(ap.session, ap.mcuk, _as_at()).contracts == []
    # another company's exposure does not include it
    assert currency_exposure(ap.session, ap.company_ids["MIEG"], _as_at()).contracts == []


def test_the_exposure_of_a_company_without_foreign_items_is_empty(ap):
    report = currency_exposure(ap.session, ap.mcuk, _as_at())
    assert report.currencies == [] and report.items == [] and report.contracts == []
    assert report.anomaly_messages == []
