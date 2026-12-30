"""Day 9 P4 round 2: the FX revaluation hook, run through the real `approve_fx_revaluation` at both
sides of the band boundary (see `approval_hooks`). The revaluation is of a EUR debtor, so its
journal amount is a functional figure that differs from the EUR minor units."""

from datetime import date

import fx_world
import pytest
from approval_hooks import SCENARIOS, exercise
from fx_world import post_foreign

from app.engines.fx import prepare_fx_revaluation
from app.engines.fx.revaluation import approve_fx_revaluation
from app.engines.fx_rates import rate_for
from app.engines.ledger.money import convert_half_up

world_template = fx_world.world_template
ap_template = fx_world.ap_template
bank_template = fx_world.bank_template
fx_template = fx_world.fx_template
fx = fx_world.fx

OCT_END = date(2026, 10, 31)
EUR_AMOUNT = 1_000_000
BOOKED_RATE = "0.8000"


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_fx_revaluation_hook(fx, scenario):
    post_foreign(
        fx,
        "1100",
        "Dr",
        EUR_AMOUNT,
        date(2026, 10, 5),
        BOOKED_RATE,
        counterparty=("customer", "CUS-NL-NOORD"),
        reference="REF-1",
    )
    period = fx.period(OCT_END)
    revaluation = prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, period.id)
    closing = rate_for(fx.session, "EUR", "GBP", OCT_END)
    # Independent figure: the debtor's carrying amount moves to the closing rate.
    amount = abs(convert_half_up(EUR_AMOUNT, closing) - convert_half_up(EUR_AMOUNT, BOOKED_RATE))
    assert amount > 1 and amount != EUR_AMOUNT
    assert amount == revaluation.total_gain_minor + revaluation.total_loss_minor
    exercise(
        scenario,
        session=fx.session,
        company_id=fx.mcuk,
        doc_code="fx_revaluation",
        amount=amount,
        user_id=fx.u("oliver.grant"),
        approve=lambda uid: approve_fx_revaluation(fx.session, uid, revaluation.id),
        status=lambda: revaluation.status,
    )
