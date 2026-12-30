"""Day 9 P4 round 2: the expense claim finance-approval hook, run through the real
`finance_approve` at both sides of the band boundary (see `approval_hooks`). Only FC and FM hold
the finance-approval permission, so no upper band is seeded: above the boundary NOBODY may approve
(`approval_matrix_missing`), FD and GROUP_FD included. Claims are in the company's functional
currency."""

import ap_world
import expenses_world
import gl_world
import pytest
from approval_hooks import SCENARIOS, exercise

from app.engines import expenses as eng

world_template = gl_world.world_template
ap_template = ap_world.ap_template
expenses_template = expenses_world.expenses_template
ex = expenses_world.ex


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_expense_claim_finance_hook(ex, scenario):
    claim = ex.manager_approved([ex.line("TRAVEL", 4200), ex.line("TOOLS", 999)])
    amount = 4200 + 999  # independent: the sum of the lines
    assert claim.total_minor == amount
    exercise(
        scenario,
        session=ex.session,
        company_id=claim.company_id,
        doc_code="expense_claim_finance",
        amount=amount,
        user_id=ex.u("oliver.grant"),
        approve=lambda uid: eng.finance_approve(ex.session, uid, claim.id),
        status=lambda: claim.status,
    )
