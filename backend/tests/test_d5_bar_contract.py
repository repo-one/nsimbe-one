"""Day 5 P4: the EUR 2m contract's FX summary at ENGINE level, read from the frozen YAML.

The contract `CT-UK-2026-007` is registered with the milestones of `inputs.milestones`; K-J1 goes
through the AR invoice engine and M1 is linked to it; K-J2 is a part receipt through the AR receipt
engine into the contract's EUR bank account. `contract_fx_summary(as_at = month_end_date)` must
equal every one of the 17 `expected.figures`: with no revaluation, with a PROPOSED revaluation and
with a POSTED revaluation (prepared and approved through the FX engine) for that date, and no
ledger line anywhere may carry the unbilled movement. Nothing here copies a bar figure, identifier,
date or rate: all of it is read from the YAML.
"""

from datetime import date, timedelta
from decimal import Decimal

import ap_world
import gl_world
import pytest
import treasury_world as tw
from sqlalchemy import func, select

from app.engines.fx.positions import monetary_items
from app.engines.fx.revaluation import approve_fx_revaluation, prepare_fx_revaluation
from app.engines.treasury import FIGURE_KEYS, contract_fx_summary, list_milestones
from app.models import (
    AuditLog,
    JournalLine,
    LedgerEntry,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap


def _as_at() -> date:
    return date.fromisoformat(tw.spec()["inputs"]["month_end_date"])


def _revalue(ap, *, post: bool):
    """E-J1 style: harriet.lowe prepares the month's revaluation, richard approves."""
    revaluation = prepare_fx_revaluation(
        ap.session,
        ap.u(tw.REVALUATION_PREPARER),
        ap.mcuk,
        tw.period_id(ap, "MCUK", _as_at()),
    )
    if post:
        approve_fx_revaluation(ap.session, ap.u(tw.REVALUATION_APPROVER), revaluation.id)
    ap.session.commit()
    return revaluation


def _ledger_rows(ap) -> int:
    return ap.session.scalar(select(func.count()).select_from(LedgerEntry))


def test_the_contract_is_registered_from_the_yaml(ap):
    inputs = tw.spec()["inputs"]
    contract = tw.register_contract(ap)
    assert contract.contract_number == inputs["project"]["contract"]
    assert contract.contract_value_minor == inputs["project"]["contract_value_eur_minor"]
    assert contract.signed_on == date.fromisoformat(inputs["project"]["signed_date"])
    assert contract.signing_rate == inputs["rate_at_signing"]  # looked up, not typed
    assert contract.currency_code == "EUR" and contract.status == "active"
    milestones = list_milestones(ap.session, contract.id)
    assert [m.code for m in milestones] == [m["id"] for m in inputs["milestones"]]
    assert [m.amount_minor for m in milestones] == [m["eur_minor"] for m in inputs["milestones"]]
    assert [Decimal(m.share_percent) for m in milestones] == [
        Decimal(str(m["share_pct"])) for m in inputs["milestones"]
    ]
    assert all(m.customer_invoice_id is None for m in milestones)
    actions = ap.session.scalars(
        select(AuditLog.action).where(AuditLog.entity_type == "contract")
    ).all()
    assert actions == ["contract.created"]


@pytest.mark.parametrize("revaluation", ["absent", "proposed", "posted"])
def test_summary_equals_every_figure_of_the_bar(ap, revaluation):
    spec = tw.spec()
    expected = spec["expected"]["figures"]
    contract, invoice, _, receipt = tw.contract_world(ap)
    assert receipt.status == "approved" and invoice.status == "approved"
    if revaluation != "absent":
        _revalue(ap, post=revaluation == "posted")

    summary = contract_fx_summary(ap.session, contract.id, _as_at())

    assert set(FIGURE_KEYS) == set(expected)  # the engine names every YAML figure, no more
    assert list(summary.figures()) == list(expected)
    for key, value in expected.items():
        assert getattr(summary, key) == value, key
    assert summary.figures() == expected
    assert summary.signing_rate == spec["inputs"]["rate_at_signing"]
    assert summary.closing_rate == spec["inputs"]["month_end_closing_rate"]
    assert summary.as_at == _as_at()
    assert summary.contract_number == spec["inputs"]["project"]["contract"]
    assert (summary.currency_code, summary.functional_currency) == ("EUR", "GBP")


def test_a_posted_revaluation_really_changed_the_ledger_but_not_the_figures(ap):
    """Guards the test above: with the revaluation posted the debtor's carrying amount in the
    ledger IS the revalued figure, yet the summary still reports the amount before revaluation."""
    figures = tw.spec()["expected"]["figures"]
    contract, invoice, _, _ = tw.contract_world(ap)
    before = [
        item
        for item in monetary_items(ap.session, ap.mcuk, _as_at())
        if item.customer_invoice_id == invoice.id
    ]
    assert [i.carrying_minor for i in before] == [
        figures["open_debtor_carrying_before_revaluation_minor"]
    ]
    _revalue(ap, post=True)
    after = [
        item
        for item in monetary_items(ap.session, ap.mcuk, _as_at())
        if item.customer_invoice_id == invoice.id
    ]
    assert [i.carrying_minor for i in after] == [figures["open_debtor_revalued_at_0_8725_minor"]]
    summary = contract_fx_summary(ap.session, contract.id, _as_at())
    assert (
        summary.open_debtor_carrying_before_revaluation_minor
        == figures["open_debtor_carrying_before_revaluation_minor"]
    )
    assert summary.unrealised_fx_on_debtor_minor == figures["unrealised_fx_on_debtor_minor"]


def test_no_ledger_line_carries_the_unbilled_movement(ap):
    figures = tw.spec()["expected"]["figures"]
    movement = figures["fx_movement_on_unbilled_exposure_since_signing_not_posted_minor"]
    contract, _, _, _ = tw.contract_world(ap)
    _revalue(ap, post=True)
    rows_before = _ledger_rows(ap)
    summary = contract_fx_summary(ap.session, contract.id, _as_at())
    assert summary.fx_movement_on_unbilled_exposure_since_signing_not_posted_minor == movement
    ap.session.commit()
    assert _ledger_rows(ap) == rows_before  # reading the summary posts nothing
    for column in (JournalLine.functional_amount_minor, JournalLine.transaction_amount_minor):
        assert not ap.session.scalar(select(func.count()).where(column == movement))
    for column in (LedgerEntry.debit_minor, LedgerEntry.credit_minor):
        assert not ap.session.scalar(select(func.count()).where(column == movement))
    # not the unbilled values either: unbilled exposure is off balance sheet
    for key in (
        "unbilled_exposure_at_signing_rate_minor",
        "unbilled_exposure_at_closing_rate_minor",
        "unbilled_contract_value_eur_minor",
    ):
        assert not ap.session.scalar(
            select(func.count()).where(
                LedgerEntry.debit_minor + LedgerEntry.credit_minor == figures[key]
            )
        )


def test_the_summary_is_as_at_dated(ap):
    """Before the receipt nothing is received and the whole invoice is open; before the invoice,
    nothing is invoiced and the whole contract is unbilled."""
    spec = tw.spec()
    inputs, figures = spec["inputs"], spec["expected"]["figures"]
    contract, _, _, _ = tw.contract_world(ap)
    invoice_date = date.fromisoformat(inputs["m1_invoice"]["gl_date"])
    summary = contract_fx_summary(
        ap.session, contract.id, invoice_date
    )  # invoice day: no receipt yet
    assert summary.receipt_eur_minor == 0 and summary.realised_fx_minor == 0
    assert summary.open_debtor_at_31_oct_eur_minor == figures["m1_invoiced_eur_minor"]
    assert summary.m1_invoiced_eur_minor == figures["m1_invoiced_eur_minor"]
    assert summary.closing_rate == inputs["m1_invoice"]["rate"]  # same rate: nothing to revalue
    assert summary.unrealised_fx_on_debtor_minor == 0
    # the last bar rate date before the invoice (a rate must exist for the as-at date)
    before_invoice = max(d for d, _ in ap_world.bar_rates() if d < invoice_date)
    summary = contract_fx_summary(ap.session, contract.id, before_invoice)
    assert summary.m1_invoiced_eur_minor == 0
    assert summary.unbilled_contract_value_eur_minor == figures["contract_value_eur_minor"]
    assert summary.open_debtor_at_31_oct_eur_minor == 0
    assert summary.unrealised_fx_on_debtor_minor == 0
    assert summary.fx_movement_on_unbilled_exposure_since_signing_not_posted_minor == (
        summary.unbilled_exposure_at_closing_rate_minor
        - summary.unbilled_exposure_at_signing_rate_minor
    )


def test_milestone_rows_follow_the_summary(ap):
    spec = tw.spec()
    contract, invoice, _, _ = tw.contract_world(ap)
    rows = contract_fx_summary(ap.session, contract.id, _as_at()).milestones
    assert [r.code for r in rows] == [m["id"] for m in spec["inputs"]["milestones"]]
    first, *rest = rows
    assert first.invoice_number == invoice.invoice_number
    assert first.invoiced_minor == spec["expected"]["figures"]["m1_invoiced_eur_minor"]
    assert first.received_minor == spec["expected"]["figures"]["receipt_eur_minor"]
    assert first.outstanding_minor == spec["expected"]["figures"]["open_debtor_at_31_oct_eur_minor"]
    assert all(r.customer_invoice_id is None and r.invoiced_minor == 0 for r in rest)


def test_a_missing_closing_rate_is_rate_not_found(ap):
    from app.engines.errors import DocumentError

    contract, _, _, _ = tw.contract_world(ap)
    bar_dates = {d for d, _ in ap_world.bar_rates()}
    no_rate = next(
        _as_at() - timedelta(days=n)
        for n in range(1, 30)
        if _as_at() - timedelta(days=n) not in bar_dates
    )
    with pytest.raises(DocumentError) as raised:
        contract_fx_summary(ap.session, contract.id, no_rate)
    assert raised.value.code == "rate_not_found"
