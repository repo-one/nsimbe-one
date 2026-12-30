"""Day 9 P4 round 2: the payroll run hook, run through the real `approve_run` at both sides of the
band boundary (see `approval_hooks`). The amount is the run journal's total debit (the employer
cost of the run)."""

import gl_world
import payroll_world
import pytest
from approval_hooks import SCENARIOS, exercise
from payroll_world import submitted_run

from app.engines import payroll

world_template = gl_world.world_template
pay_template = payroll_world.pay_template
pw = payroll_world.pw


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_payroll_run_hook(pw, scenario):
    run = submitted_run(pw)
    amount = run.total_employer_cost_minor  # independent: the run's stored employer cost
    assert amount > 1
    exercise(
        scenario,
        session=pw.session,
        company_id=run.company_id,
        doc_code="payroll_run",
        amount=amount,
        user_id=pw.u("oliver.grant"),
        approve=lambda uid: payroll.approve_run(pw.session, uid, run.id),
        status=lambda: run.status,
    )
