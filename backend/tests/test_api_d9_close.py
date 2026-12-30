"""Period close API (Day 9, AC1): the close page, attempts, reopening, permissions, statuses and
`allowed_actions`, in the seeded world (no transactions, so a close attempt is blocked here; the
bar's blocked -> resolved -> closed sequence is `test_api_d9_bar.py`).
"""

import api_factories
import pytest
from api_factories import D9_OTHER_COMPANY_FC, D9_ROLE_USERS
from sqlalchemy import func, select

from app.models import (
    AuditLog,
    ControlTest,
    FinancialPeriod,
    PeriodCloseAttempt,
    PeriodCloseSignoff,
)

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
d9_dirs = api_factories.d9_dirs
d9 = api_factories.d9

FC, FD, FM = D9_ROLE_USERS["FC"], D9_ROLE_USERS["FD"], D9_ROLE_USERS["FM"]
AUDITOR, GROUP_FD = D9_ROLE_USERS["AUDITOR"], D9_ROLE_USERS["GROUP_FD"]
CLOSERS = ("GROUP_FD", "FD", "FC")
CODES = [f"CC{n}" for n in range(1, 10)]


def code(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else "validation_error"


def count(env, model) -> int:
    with env.session() as db:
        return db.scalar(select(func.count()).select_from(model))


def audit_count(env) -> int:
    """Audit rows other than logins (logging in as a test user writes one)."""
    with env.session() as db:
        return db.scalar(
            select(func.count()).select_from(AuditLog).where(~AuditLog.action.like("auth.%"))
        )


def status_of(env, company: int, name: str) -> str:
    with env.session() as db:
        return db.scalars(
            select(FinancialPeriod.status).where(
                FinancialPeriod.company_id == company, FinancialPeriod.name == name
            )
        ).one()


def attempt(d9, user=FC, period="Oct 2026", expect=201):
    body = {"company_id": d9.mcuk, "period_id": d9.period_id(period)}
    return d9.ok(user, "POST", "/period-close/attempts", body, expect)


def mark_closed_by(d9, user: str, period: str = "Oct 2026") -> None:
    """Test setup: October closed by `user` (an attempt and a `closed` sign-off row)."""
    with d9.env.session() as db:
        period_row = db.scalars(
            select(FinancialPeriod).where(
                FinancialPeriod.company_id == d9.mcuk, FinancialPeriod.name == period
            )
        ).one()
        number = db.scalar(
            select(func.coalesce(func.max(PeriodCloseAttempt.attempt_number), 0)).where(
                PeriodCloseAttempt.period_id == period_row.id
            )
        )
        row = PeriodCloseAttempt(
            company_id=d9.mcuk,
            period_id=period_row.id,
            attempt_number=number + 1,
            result="passed",
            failing_controls="[]",
            attempted_by=d9.env.user_ids[user],
        )
        db.add(row)
        db.flush()
        db.add(
            PeriodCloseSignoff(
                company_id=d9.mcuk,
                period_id=period_row.id,
                action="closed",
                close_attempt_id=row.id,
                by_user_id=d9.env.user_ids[user],
            )
        )
        period_row.status = "closed"
        db.commit()


# --- the page ---------------------------------------------------------------------------------


def test_the_close_page_evaluates_the_nine_controls_live_and_stores_nothing(d9):
    before = (
        count(d9.env, PeriodCloseAttempt),
        count(d9.env, ControlTest),
        audit_count(d9.env),
    )
    page = d9.get(FC, "/period-close", company_id=d9.mcuk, period_id=d9.period_id())
    assert page["company_code"] == "MCUK" and page["period"]["name"] == "Oct 2026"
    assert page["period"]["status"] == "open" and page["period"]["closed_at"] is None
    controls = page["evaluation"]["controls"]
    assert [c["code"] for c in controls] == CODES
    for control in controls:
        assert control["status"] == ("pass" if control["passed"] else "fail")
        assert control["pass_condition"] and control["owner_role_code"] and control["message"]
        assert isinstance(control["measured"], dict)
    failing = [c["code"] for c in controls if not c["passed"]]
    assert page["evaluation"]["failing_controls"] == failing
    assert page["evaluation"]["passed"] is (not failing)
    assert page["attempts"] == [] and page["signoffs"] == [] and page["closed_by"] is None
    assert page["labels"]
    after = (count(d9.env, PeriodCloseAttempt), count(d9.env, ControlTest), audit_count(d9.env))
    assert after == before


@pytest.mark.parametrize("role", ["GROUP_FD", "FD", "FC", "FM", "AUDITOR"])
def test_readers_see_the_page_and_the_actions_follow_their_permissions(d9, role):
    page = d9.get(
        D9_ROLE_USERS[role], "/period-close", company_id=d9.mcuk, period_id=d9.period_id()
    )
    expected = ["attempt_close"] if role in CLOSERS else []
    assert page["allowed_actions"] == expected


@pytest.mark.parametrize(
    "role",
    ["AP_OFFICER", "AR_OFFICER", "EMPLOYEE", "HR_PAYROLL", "PROJECT_MANAGER", "SYS_ADMIN"],
)
def test_other_roles_cannot_read_the_page(d9, role):
    response = d9.call(
        D9_ROLE_USERS[role], "GET", "/period-close", company_id=d9.mcuk, period_id=d9.period_id()
    )
    assert response.status_code == 403 and code(response) == "forbidden"


def test_the_page_needs_a_session_a_period_of_the_company_and_an_accessible_company(d9):
    period = d9.period_id()
    anonymous = d9.env.client()
    assert (
        anonymous.get(f"/api/v1/period-close?company_id={d9.mcuk}&period_id={period}").status_code
        == 401
    )
    other = d9.call(
        D9_OTHER_COMPANY_FC, "GET", "/period-close", company_id=d9.mcuk, period_id=period
    )
    assert other.status_code == 404 and code(other) == "not_found"
    mieg_period = d9.period_id("Oct 2026", d9.mieg)
    assert (
        d9.call(FC, "GET", "/period-close", company_id=d9.mcuk, period_id=mieg_period).status_code
        == 404
    )
    assert (
        d9.call(FC, "GET", "/period-close", company_id=d9.mcuk, period_id=999999).status_code == 404
    )
    assert d9.call(FC, "GET", "/period-close", company_id=d9.mcuk).status_code == 422
    assert d9.call(FC, "GET", "/period-close", period_id=period).status_code == 422
    assert d9.call(FC, "GET", "/period-close", company_id=0, period_id=period).status_code == 422


def test_a_future_or_closed_period_offers_no_close_and_a_later_period_waits_for_the_earlier(d9):
    future = d9.get(FC, "/period-close", company_id=d9.mcuk, period_id=d9.period_id("Nov 2027"))
    assert future["period"]["status"] == "future" and future["allowed_actions"] == []
    november = d9.get(FC, "/period-close", company_id=d9.mcuk, period_id=d9.period_id("Nov 2026"))
    assert november["period"]["status"] == "open"
    assert november["allowed_actions"] == []  # October is still open: close in order


# --- attempts ---------------------------------------------------------------------------------


def test_a_blocked_attempt_is_stored_with_nine_results_and_leaves_the_period_open(d9):
    body = attempt(d9)
    assert body["result"] == "blocked" and body["period_status"] == "open"
    assert body["signoff"] is None
    assert [c["code"] for c in body["controls"]] == CODES
    failing = [c["code"] for c in body["controls"] if not c["passed"]]
    assert failing and body["attempt"]["failing_controls"] == failing
    assert body["attempt"]["attempt_number"] == 1 and body["attempt"]["result"] == "blocked"
    assert body["attempt"]["attempted_by"]["id"] == d9.env.user_ids[FC]
    assert body["attempt"]["controls"] == body["controls"]
    assert "attempt_close" in body["allowed_actions"]
    assert status_of(d9.env, d9.mcuk, "Oct 2026") == "open"
    with d9.env.session() as db:
        tests = list(db.scalars(select(ControlTest)))
        assert len(tests) == 9 and {t.close_attempt_id for t in tests} == {body["attempt"]["id"]}
        assert db.scalars(select(AuditLog).where(AuditLog.action == "period_close.attempted")).one()
        assert db.scalar(select(func.count()).select_from(PeriodCloseSignoff)) == 0
    detail = d9.get(AUDITOR, f"/period-close/attempts/{body['attempt']['id']}")
    assert detail["attempt"]["failing_controls"] == failing
    assert [c["code"] for c in detail["attempt"]["controls"]] == CODES
    assert [c["measured"] for c in detail["attempt"]["controls"]] == [
        c["measured"] for c in body["controls"]
    ]
    assert detail["period"]["status"] == "open"
    page = d9.get(FD, "/period-close", company_id=d9.mcuk, period_id=d9.period_id())
    assert [a["id"] for a in page["attempts"]] == [body["attempt"]["id"]]
    assert page["signoffs"] == []


def test_the_second_attempt_continues_the_numbering(d9):
    first, second = attempt(d9), attempt(d9, FD)
    assert (first["attempt"]["attempt_number"], second["attempt"]["attempt_number"]) == (1, 2)
    page = d9.get(FC, "/period-close", company_id=d9.mcuk, period_id=d9.period_id())
    assert [a["attempt_number"] for a in page["attempts"]] == [1, 2]
    assert page["attempts"][1]["attempted_by"]["id"] == d9.env.user_ids[FD]


@pytest.mark.parametrize("role", sorted(set(D9_ROLE_USERS) - set(CLOSERS)))
def test_every_role_without_periods_close_is_refused_and_nothing_is_stored(d9, role):
    body = {"company_id": d9.mcuk, "period_id": d9.period_id()}
    response = d9.call(D9_ROLE_USERS[role], "POST", "/period-close/attempts", body)
    assert response.status_code == 403 and code(response) == "forbidden"
    assert count(d9.env, PeriodCloseAttempt) == 0 and count(d9.env, ControlTest) == 0


def test_attempts_need_a_session_an_accessible_company_and_a_period_of_it(d9):
    period = d9.period_id()
    anonymous = d9.env.client()
    body = {"company_id": d9.mcuk, "period_id": period}
    assert anonymous.post("/api/v1/period-close/attempts", json=body).status_code == 401
    other = d9.call(D9_OTHER_COMPANY_FC, "POST", "/period-close/attempts", body)
    assert other.status_code == 404
    mismatch = {"company_id": d9.mcuk, "period_id": d9.period_id("Oct 2026", d9.mieg)}
    assert d9.call(FC, "POST", "/period-close/attempts", mismatch).status_code == 404
    assert (
        d9.call(FC, "POST", "/period-close/attempts", {**body, "period_id": 999999}).status_code
        == 404
    )
    for bad in ({"company_id": d9.mcuk}, {**body, "extra": 1}, {**body, "period_id": "x"}):
        assert d9.call(FC, "POST", "/period-close/attempts", bad).status_code == 422
    assert count(d9.env, PeriodCloseAttempt) == 0


def test_attempt_statuses_future_earlier_open_and_already_closed(d9):
    future = d9.call(
        FC,
        "POST",
        "/period-close/attempts",
        {"company_id": d9.mcuk, "period_id": d9.period_id("Nov 2027")},
    )
    assert future.status_code == 409 and code(future) == "period_not_closable"
    earlier = d9.call(
        FC,
        "POST",
        "/period-close/attempts",
        {"company_id": d9.mcuk, "period_id": d9.period_id("Nov 2026")},
    )
    assert earlier.status_code == 409 and code(earlier) == "earlier_period_open"
    assert earlier.json()["detail"]["earlier_period"] == "Oct 2026"
    d9.env.set_period_status("MCUK", "Oct 2026", "closed")
    again = d9.call(
        FC,
        "POST",
        "/period-close/attempts",
        {"company_id": d9.mcuk, "period_id": d9.period_id("Oct 2026")},
    )
    assert again.status_code == 409 and code(again) == "period_already_closed"
    assert count(d9.env, PeriodCloseAttempt) == 0 and count(d9.env, ControlTest) == 0


def test_an_unknown_attempt_and_an_attempt_of_another_company_are_404(d9):
    body = attempt(d9)
    path = f"/period-close/attempts/{body['attempt']['id']}"
    assert d9.call(FC, "GET", "/period-close/attempts/999999").status_code == 404
    assert d9.call(D9_OTHER_COMPANY_FC, "GET", path).status_code == 404
    assert d9.call(D9_ROLE_USERS["AP_OFFICER"], "GET", path).status_code == 403
    assert d9.env.client().get(f"/api/v1{path}").status_code == 401


# --- reopening --------------------------------------------------------------------------------


def reopen(d9, user, period="Oct 2026", reason="Late supplier invoice found", expect=200):
    return d9.ok(
        user, "POST", f"/periods/{d9.period_id(period)}/reopen", {"reason": reason}, expect
    )


def test_the_finance_director_reopens_the_latest_closed_period_with_a_reason(d9):
    d9.env.set_period_status("MCUK", "Oct 2026", "closed")
    page = d9.get(FD, "/period-close", company_id=d9.mcuk, period_id=d9.period_id())
    assert page["allowed_actions"] == ["reopen"]
    assert (
        d9.get(FC, "/period-close", company_id=d9.mcuk, period_id=d9.period_id())["allowed_actions"]
        == []
    )
    body = reopen(d9, FD)
    assert body["period"]["status"] == "open" and body["period"]["closed_at"] is None
    signoff = body["signoff"]
    assert signoff["action"] == "reopened" and signoff["reason"] == "Late supplier invoice found"
    assert signoff["by"]["id"] == d9.env.user_ids[FD] and signoff["close_attempt_id"] is None
    assert status_of(d9.env, d9.mcuk, "Oct 2026") == "open"
    with d9.env.session() as db:
        assert db.scalars(select(AuditLog).where(AuditLog.action == "period.reopened")).one()
    page = d9.get(FD, "/period-close", company_id=d9.mcuk, period_id=d9.period_id())
    assert [s["action"] for s in page["signoffs"]] == ["reopened"]


@pytest.mark.parametrize(
    "role",
    [r for r in sorted(D9_ROLE_USERS) if r not in ("FD", "GROUP_FD")],
)
def test_roles_without_periods_reopen_are_refused(d9, role):
    d9.env.set_period_status("MCUK", "Oct 2026", "closed")
    response = d9.call(
        D9_ROLE_USERS[role],
        "POST",
        f"/periods/{d9.period_id()}/reopen",
        {"reason": "Not allowed to do this"},
    )
    assert response.status_code == 403 and code(response) == "forbidden"
    assert status_of(d9.env, d9.mcuk, "Oct 2026") == "closed"


def test_the_user_who_closed_a_period_cannot_reopen_it_but_another_director_can(d9):
    mark_closed_by(d9, FD)
    page = d9.get(FD, "/period-close", company_id=d9.mcuk, period_id=d9.period_id())
    assert page["allowed_actions"] == [] and page["closed_by"]["id"] == d9.env.user_ids[FD]
    refused = d9.call(
        FD, "POST", f"/periods/{d9.period_id()}/reopen", {"reason": "I changed my mind"}
    )
    assert refused.status_code == 403 and code(refused) == "segregation_of_duties"
    assert status_of(d9.env, d9.mcuk, "Oct 2026") == "closed"
    assert count(d9.env, PeriodCloseSignoff) == 1
    other = d9.get(GROUP_FD, "/period-close", company_id=d9.mcuk, period_id=d9.period_id())
    assert other["allowed_actions"] == ["reopen"]
    body = reopen(d9, GROUP_FD)
    assert body["period"]["status"] == "open" and count(d9.env, PeriodCloseSignoff) == 2


def test_reopen_statuses_and_validation(d9):
    open_period = d9.call(
        FD, "POST", f"/periods/{d9.period_id()}/reopen", {"reason": "Nothing is closed here"}
    )
    assert open_period.status_code == 409 and code(open_period) == "period_not_closed"
    before_go_live = d9.call(
        FD,
        "POST",
        f"/periods/{d9.period_id('Sep 2026')}/reopen",
        {"reason": "Before the go-live date"},
    )
    assert before_go_live.status_code == 409 and code(before_go_live) == "period_before_go_live"
    d9.env.set_period_status("MCUK", "Oct 2026", "closed")
    d9.env.set_period_status("MCUK", "Nov 2026", "closed")
    not_latest = d9.call(
        FD, "POST", f"/periods/{d9.period_id()}/reopen", {"reason": "October is not the latest"}
    )
    assert not_latest.status_code == 409 and code(not_latest) == "not_latest_closed_period"
    path = f"/periods/{d9.period_id('Nov 2026')}/reopen"
    for body in (
        {},
        {"reason": ""},
        {"reason": "ab"},
        {"reason": "r" * 501},
        {"reason": "ok!", "x": 1},
    ):
        assert d9.call(FD, "POST", path, body).status_code == 422, body
    assert (
        d9.call(FD, "POST", "/periods/999999/reopen", {"reason": "no such period"}).status_code
        == 404
    )
    assert d9.env.client().post(f"/api/v1{path}", json={"reason": "no session"}).status_code == 401


def test_a_period_of_another_company_cannot_be_reopened(d9):
    d9.env.set_period_status("MCUK", "Oct 2026", "closed")
    other_fd = "matthias.richter"  # Finance Director of MIEG only
    response = d9.call(
        other_fd, "POST", f"/periods/{d9.period_id()}/reopen", {"reason": "Not mine to reopen"}
    )
    assert response.status_code == 404
    assert status_of(d9.env, d9.mcuk, "Oct 2026") == "closed"
