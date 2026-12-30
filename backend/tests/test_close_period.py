"""Day 9: the period close engine's own rules (plan D6 and D8) outside the H sequence: the dry run,
the refusals of `attempt_close` (future period, earlier period open, already closed, unknown
period or user, no controls), gapless attempt numbers, MIEG's close controls, and `reopen_period`
(latest closed period only, never before go-live, reason required, reopener is not the closer,
history kept, October accepts journals again and can be closed again).

Worlds: the close world before attempt 1 (`cb`) and after attempt 2 (`ca`), one copy per test.
"""

import json

import api_factories
import close_world
import h_world
import pytest
from bar_journeys import H, api, journals_of
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from test_d9_bar_h import World

from app.engines.close import period_close
from app.engines.errors import DocumentError
from app.models import (
    AuditLog,
    ControlRegister,
    ControlTest,
    FinancialPeriod,
    PeriodCloseAttempt,
    PeriodCloseSignoff,
)

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d6_matched_template = api_factories.d6_matched_template
d7_ledger_template = api_factories.d7_ledger_template
h_shared_template = h_world.h_shared_template
h_before_template = h_world.h_before_template
close_before_template = close_world.close_before_template
close_after_template = close_world.close_after_template

ATTEMPT_1 = H["expected"]["close_attempts"]["attempt_1"]
OCT, NOV, SEP = (
    close_world.OPEN_PERIOD_NAME,
    close_world.NEXT_PERIOD_NAME,
    close_world.PRIOR_PERIOD_NAME,
)
H_J1_LINES = journals_of(H)["H-J1"]["lines"]  # the tests' own journals reuse its accounts
CLOSER = close_world.CLOSER  # richard.ashworth (FC) closes the period in the world
REOPENER = "alison.crowther"  # FD


@pytest.fixture
def cb(close_before_template, tmp_path):
    world = World(close_before_template, tmp_path)
    yield world
    world.close()


@pytest.fixture
def ca(close_after_template, tmp_path):
    world = World(close_after_template, tmp_path)
    yield world
    world.close()


def period_named(world: World, name: str, company: str = "MCUK") -> FinancialPeriod:
    world.refresh()
    return world.db.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == world.env.company_ids[company],
            FinancialPeriod.name == name,
        )
    ).one()


def attempt(world: World, period: FinancialPeriod, user: str = CLOSER, company: str = "MCUK"):
    return period_close.attempt_close(
        world.db, world.user(user), world.env.company_ids[company], period.id
    )


def refusal(call) -> DocumentError:
    with pytest.raises(DocumentError) as error:
        call()
    return error.value


# --- the dry run ------------------------------------------------------------------------------


def test_the_dry_run_of_a_closed_period_evaluates_but_changes_nothing(ca):
    before = (ca.count(PeriodCloseAttempt), ca.count(ControlTest), ca.count(PeriodCloseSignoff))
    evaluation = period_close.evaluate_period_close(ca.db, ca.company, ca.p01)
    assert evaluation.passed and evaluation.period_status == "closed"
    assert before == (
        ca.count(PeriodCloseAttempt),
        ca.count(ControlTest),
        ca.count(PeriodCloseSignoff),
    )


def test_the_dry_run_runs_active_close_controls_only(cb):
    cc9 = period_close.close_controls(cb.db, cb.company)[-1]
    assert cc9.code == "CC9"
    cc9.is_active = False
    cb.db.commit()
    evaluation = period_close.evaluate_period_close(cb.db, cb.company, cb.p01)
    assert [r.code for r in evaluation.results] == [f"CC{n}" for n in range(1, 9)]


def test_a_company_with_no_active_close_control_cannot_be_evaluated(cb):
    for control in period_close.close_controls(cb.db, cb.company):
        control.is_active = False
    cb.db.commit()
    error = refusal(lambda: period_close.evaluate_period_close(cb.db, cb.company, cb.p01))
    assert error.code == "no_close_controls" and error.http_status == 422
    assert refusal(lambda: attempt(cb, period_named(cb, OCT))).code == "no_close_controls"
    cb.db.rollback()
    assert cb.count(PeriodCloseAttempt) == 0


def test_a_manual_key_control_never_gates_the_close(cb):
    kc = cb.db.scalars(select(ControlRegister).where(ControlRegister.code == "KC1")).first()
    assert kc.control_type == "manual"
    evaluation = period_close.evaluate_period_close(cb.db, cb.company, cb.p01)
    assert "KC1" not in [r.code for r in evaluation.results]


# --- refusals of the attempt ------------------------------------------------------------------


def test_a_period_after_an_open_one_cannot_be_closed(cb):
    november = period_named(cb, NOV)
    assert november.status == "open"
    error = refusal(lambda: attempt(cb, november))
    assert error.code == "earlier_period_open" and error.http_status == 409
    assert error.extra["earlier_period"] == OCT
    cb.db.rollback()
    assert cb.count(PeriodCloseAttempt) == 0 and cb.count(ControlTest) == 0


def test_a_future_period_cannot_be_closed(cb):
    future = next(
        p
        for p in cb.db.scalars(
            select(FinancialPeriod).where(FinancialPeriod.company_id == cb.company)
        )
        if p.status == "future"
    )
    error = refusal(lambda: attempt(cb, future))
    assert error.code == "period_not_closable" and error.http_status == 409
    cb.db.rollback()
    assert cb.count(PeriodCloseAttempt) == 0


def test_a_closed_period_cannot_be_closed_again(ca):
    error = refusal(lambda: attempt(ca, period_named(ca, OCT)))
    assert error.code == "period_already_closed" and error.http_status == 409
    ca.db.rollback()
    assert ca.count(PeriodCloseAttempt) == 2


def test_an_unknown_period_user_or_a_period_of_another_company_is_refused(cb):
    assert refusal(
        lambda: period_close.attempt_close(cb.db, cb.user(CLOSER), cb.company, 99999)
    ).code == ("not_found")
    assert refusal(lambda: period_close.attempt_close(cb.db, 99999, cb.company, cb.p01)).code == (
        "not_found"
    )
    other = cb.env.company_ids["MIEG"]
    error = refusal(lambda: period_close.attempt_close(cb.db, cb.user(CLOSER), other, cb.p01))
    assert error.code == "not_found" and error.http_status == 404
    cb.db.rollback()
    assert cb.count(PeriodCloseAttempt) == 0


def test_blocked_attempts_are_numbered_without_gaps_and_leave_the_period_open(cb):
    first = close_world.attempt_close(cb.ctx, cb.db)
    second = close_world.attempt_close(cb.ctx, cb.db, user="alison.crowther")
    assert [first.attempt_number, second.attempt_number] == [1, 2]
    assert first.failing_controls == second.failing_controls == ATTEMPT_1["failing_controls"]
    assert cb.period().status == "open" and cb.count(PeriodCloseSignoff) == 0
    assert cb.count(ControlTest) == 18
    history = period_close.close_history(cb.db, cb.company, cb.p01)
    assert [a.attempt.attempted_by for a in history.attempts] == [
        cb.user(CLOSER),
        cb.user("alison.crowther"),
    ]
    assert [len(a.results) for a in history.attempts] == [9, 9]
    assert history.signoffs == []


def test_the_database_refuses_a_gap_in_the_attempt_numbers(cb):
    close_world.attempt_close(cb.ctx, cb.db)
    cb.db.add(
        PeriodCloseAttempt(
            company_id=cb.company,
            period_id=cb.p01,
            attempt_number=3,
            result=ATTEMPT_1["result"],
            failing_controls=json.dumps(ATTEMPT_1["failing_controls"][:1]),
            attempted_by=cb.user(CLOSER),
        )
    )
    with pytest.raises(DBAPIError) as error:
        cb.db.flush()
    cb.db.rollback()
    assert "without gaps" in str(error.value)


def test_mieg_has_the_same_nine_controls_and_is_blocked_by_its_missing_bank_evidence(cb):
    mieg = cb.env.company_ids["MIEG"]
    period = period_named(cb, OCT, "MIEG")
    evaluation = period_close.evaluate_period_close(cb.db, mieg, period.id)
    assert [r.code for r in evaluation.results] == [f"CC{n}" for n in range(1, 10)]
    assert evaluation.failing_controls == ["CC2", "CC3"]
    messages = {r.code: r.message for r in evaluation.results}
    assert "Nothing to revalue" in messages["CC6"] and "No payroll run" in messages["CC7"]
    # The MCUK Financial Controller holds no close right in MIEG (Day 9 approval matrix): refused,
    # and nothing is recorded.
    refused = refusal(lambda: attempt(cb, period, company="MIEG"))
    assert (refused.http_status, refused.code) == (403, "approval_limit_exceeded")
    cb.db.rollback()
    assert cb.count(PeriodCloseAttempt) == 0
    result = attempt(cb, period, user="stefan.kruger", company="MIEG")  # FC of MIEG
    assert result.result == ATTEMPT_1["result"] and cb.period().status == "open"
    assert period_named(cb, OCT, "MIEG").status == "open"


# --- reopening (plan D8) ----------------------------------------------------------------------


def reopen(world: World, user: str = REOPENER, reason="Late supplier invoice found", period=None):
    return period_close.reopen_period(
        world.db, world.user(user), world.company, (period or world.p01), reason
    )


@pytest.mark.parametrize("reason", ["", "   ", None, 42])
def test_a_reason_is_required_to_reopen(ca, reason):
    error = refusal(lambda: reopen(ca, reason=reason))
    assert error.code == "reason_required" and error.http_status == 422
    ca.db.rollback()
    assert ca.period().status == "closed"


def test_the_user_who_closed_the_period_cannot_reopen_it(ca):
    error = refusal(lambda: reopen(ca, user=CLOSER))
    assert error.code == "segregation_of_duties" and error.http_status == 403
    ca.db.rollback()
    assert ca.period().status == "closed" and ca.count(PeriodCloseSignoff) == 1


def test_the_database_backs_the_reopener_rule_with_a_trigger(ca):
    ca.db.add(
        PeriodCloseSignoff(
            company_id=ca.company,
            period_id=ca.p01,
            action="reopened",
            reason="direct insert",
            by_user_id=ca.user(CLOSER),
        )
    )
    with pytest.raises(DBAPIError) as error:
        ca.db.flush()
    ca.db.rollback()
    assert "reopened by the user who closed it" in str(error.value)


def test_an_open_period_cannot_be_reopened(ca):
    november = period_named(ca, NOV)
    error = refusal(lambda: reopen(ca, period=november.id))
    assert error.code == "period_not_closed" and error.http_status == 409
    ca.db.rollback()


def test_a_period_before_go_live_is_never_reopened(cb):
    september = period_named(cb, SEP)
    assert september.status == "closed" and september.start_date < close_world.PERIOD_START
    error = refusal(lambda: reopen(cb, period=september.id))
    assert error.code == "period_before_go_live" and error.http_status == 409
    cb.db.rollback()
    assert period_named(cb, SEP).status == "closed"


def test_only_the_latest_closed_period_can_be_reopened(ca):
    ca.env.set_period_status("MCUK", NOV, "closed")
    error = refusal(lambda: reopen(ca))
    assert error.code == "not_latest_closed_period" and error.http_status == 409
    assert error.extra["latest_closed"] == NOV
    ca.db.rollback()
    assert ca.period().status == "closed"


def test_reopening_records_who_why_and_audits_and_keeps_the_history(ca):
    signoff = reopen(ca)
    ca.db.commit()
    period = ca.period()
    assert period.status == "open" and period.closed_at is None
    assert signoff.action == "reopened" and signoff.reason == "Late supplier invoice found"
    assert signoff.by_user_id == ca.user(REOPENER) and signoff.close_attempt_id is None
    history = period_close.close_history(ca.db, ca.company, ca.p01)
    assert [a.attempt.attempt_number for a in history.attempts] == [1, 2]
    assert [s.action for s in history.signoffs] == ["closed", "reopened"]
    (event,) = [
        row for row in ca.db.scalars(select(AuditLog).where(AuditLog.action == "period.reopened"))
    ]
    assert event.actor_user_id == ca.user(REOPENER) and event.entity_id == str(ca.p01)
    assert json.loads(event.detail_json)["reason"] == "Late supplier invoice found"


def test_a_reopened_october_accepts_journals_and_closes_again_as_attempt_3(ca):
    reopen(ca)
    ca.db.commit()
    body = {
        "company_id": ca.company,
        "journal_type": "standard",
        "gl_date": close_world.october_day(27),
        "description": "Late accrual after reopening (test journal, not a bar journal)",
        "reference": "D9-REOPEN",
        "lines": [
            {"account_code": H_J1_LINES[0]["account"], "side": "Dr", "amount_minor": 2500},
            {"account_code": H_J1_LINES[1]["account"], "side": "Cr", "amount_minor": 2500},
        ],
    }
    draft = api(ca.ctx, "james.holloway", "POST", "/journals", body, 201)
    api(ca.ctx, "james.holloway", "POST", f"/journals/{draft['id']}/submit")
    api(ca.ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/approve")
    posted = api(ca.ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/post")
    assert posted["status"] == "posted" and posted["period"]["status"] == "open"
    third = close_world.attempt_close(ca.ctx, ca.db, user=CLOSER)
    assert third.attempt_number == 3 and third.result == "passed"
    assert ca.period().status == "closed" and ca.period().closed_at is not None
    signoffs = period_close.close_history(ca.db, ca.company, ca.p01).signoffs
    assert [s.action for s in signoffs] == ["closed", "reopened", "closed"]
    # the last closer is richard.ashworth: he still cannot reopen it
    assert refusal(lambda: reopen(ca, user=CLOSER)).code == "segregation_of_duties"
    ca.db.rollback()
    assert reopen(ca).action == "reopened"
    ca.db.commit()
    count = ca.db.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.action == "period.reopened")
    )
    assert count == 2


# --- the approval matrix on close and reopen (Day 9 P4: one open band, no amount) -------------


def test_the_close_is_refused_to_a_finance_manager_and_records_nothing(cb):
    period = period_named(cb, OCT)
    error = refusal(lambda: attempt(cb, period, user="james.holloway"))  # FM: not a close role
    assert (error.http_status, error.code) == (403, "approval_limit_exceeded")
    assert error.extra["required_roles"] == ["GROUP_FD", "FD", "FC"]
    cb.db.rollback()
    assert cb.count(PeriodCloseAttempt) == 0 and cb.count(ControlTest) == 0
    assert cb.count(PeriodCloseSignoff) == 0 and cb.period().status == "open"


@pytest.mark.parametrize("user", ["alison.crowther", "nicholas.ashdown"])  # FD, GROUP_FD
def test_the_close_attempt_is_recorded_for_an_fd_and_a_group_fd(cb, user):
    result = attempt(cb, period_named(cb, OCT), user=user)
    assert result.result == ATTEMPT_1["result"]
    assert cb.count(PeriodCloseAttempt) == 1 and cb.period().status == "open"


def test_the_reopening_is_refused_to_a_finance_manager_and_records_nothing(ca):
    signoffs = ca.count(PeriodCloseSignoff)
    error = refusal(lambda: reopen(ca, user="james.holloway"))  # FM: not a reopen role
    assert (error.http_status, error.code) == (403, "approval_limit_exceeded")
    assert error.extra["required_roles"] == ["GROUP_FD", "FD"]
    ca.db.rollback()
    assert ca.period().status == "closed" and ca.count(PeriodCloseSignoff) == signoffs


def test_the_reopening_is_refused_to_a_financial_controller(ca):
    """FC may close but not reopen (periods.reopen is FD and GROUP_FD)."""
    error = refusal(lambda: reopen(ca, user="stefan.kruger"))  # FC of MIEG: also the wrong company
    assert error.code == "approval_limit_exceeded"
    ca.db.rollback()
    assert ca.period().status == "closed"


def test_the_reopening_is_accepted_for_a_group_fd(ca):
    reopen(ca, user="nicholas.ashdown")
    assert ca.period().status == "open"
