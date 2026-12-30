"""Compliance calendar API (Day 9, AC6): statuses computed against the demo date, completion with
a reference or evidence, the month-end close item read live from the period, permissions, company
isolation. The deadlines are illustrative (labelled); the tests compute every status independently
from the due dates and the demo date.
"""

from datetime import date, timedelta

import api_factories
import pytest
from api_factories import D9_OTHER_COMPANY_FC, D9_ROLE_USERS
from sqlalchemy import func, select

from app.models import AuditLog, ComplianceCalendar

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
d9_dirs = api_factories.d9_dirs
d9 = api_factories.d9

FC, FD, FM = D9_ROLE_USERS["FC"], D9_ROLE_USERS["FD"], D9_ROLE_USERS["FM"]
AUDITOR, HR = D9_ROLE_USERS["AUDITOR"], D9_ROLE_USERS["HR_PAYROLL"]
READERS = ("GROUP_FD", "FD", "FC", "FM", "HR_PAYROLL", "AUDITOR")
COMPLETERS = ("FC", "FM", "HR_PAYROLL")
MONTH_END = "MONTH_END_CLOSE"


def code(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else "validation_error"


def calendar(d9, user=FC, company=None, **params) -> dict:
    return d9.get(user, "/compliance-calendar", company_id=company or d9.mcuk, **params)


def expected_status(due: str, completed: bool, today: date) -> str:
    due_date = date.fromisoformat(due)
    if completed:
        return "completed"
    if due_date < today:
        return "overdue"
    return "due" if due_date <= today + timedelta(days=7) else "upcoming"


def open_item(d9, *, not_code: str = MONTH_END, user=FC) -> dict:
    page = calendar(d9, user)
    return next(
        i for i in page["items"] if i["obligation_code"] != not_code and i["status"] != "completed"
    )


def test_every_status_is_computed_against_the_demo_date(d9):
    page = calendar(d9)
    today = date.fromisoformat(page["demo_date"])
    assert page["total"] == len(page["items"]) > 10 and page["labels"]
    assert {i["status"] for i in page["items"]} >= {"overdue", "upcoming"}
    for item in page["items"]:
        assert item["illustrative"] is True and item["company_code"] == "MCUK"
        assert item["status"] == expected_status(
            item["due_date"], item["status"] == "completed", today
        ), item["obligation_code"]
        assert item["days_until_due"] == (date.fromisoformat(item["due_date"]) - today).days
    dates = [i["due_date"] for i in page["items"]]
    assert dates == sorted(dates)
    assert {i["obligation_code"] for i in page["items"]} >= {MONTH_END}


def test_filters_by_date_range_and_status(d9):
    page = calendar(d9)
    mid = page["items"][len(page["items"]) // 2]["due_date"]
    later = calendar(d9, date_from=mid)
    assert later["items"] and all(i["due_date"] >= mid for i in later["items"])
    earlier = calendar(d9, date_to=mid)
    assert all(i["due_date"] <= mid for i in earlier["items"])
    overdue = calendar(d9, status="overdue")
    assert overdue["items"] and {i["status"] for i in overdue["items"]} == {"overdue"}
    assert (
        d9.call(FC, "GET", "/compliance-calendar", company_id=d9.mcuk, status="late").status_code
        == 422
    )
    reversed_range = d9.call(
        FC,
        "GET",
        "/compliance-calendar",
        company_id=d9.mcuk,
        date_from="2027-01-01",
        date_to="2026-01-01",
    )
    assert reversed_range.status_code == 422 and code(reversed_range) == "invalid_date_range"


def test_completing_an_item_with_a_reference_records_who_and_when(d9):
    item = open_item(d9)
    assert item["allowed_actions"] == ["complete"] and item["read_live_from_period"] is False
    done = d9.post(FC, f"/compliance-calendar/{item['id']}/complete", {"reference": "RCPT-0001"})
    assert done["status"] == "completed" and done["reference"] == "RCPT-0001"
    assert done["completed_by"]["id"] == d9.env.user_ids[FC] and done["completed_at"]
    assert done["allowed_actions"] == []
    again = d9.call(
        FC, "POST", f"/compliance-calendar/{item['id']}/complete", {"reference": "AGAIN"}
    )
    assert again.status_code == 409 and code(again) == "invalid_status"
    stored = next(i for i in calendar(d9, FM)["items"] if i["id"] == item["id"])
    assert stored["status"] == "completed" and stored["allowed_actions"] == []
    with d9.env.session() as db:
        row = db.scalars(
            select(AuditLog).where(AuditLog.action == "compliance_item.completed")
        ).one()
        assert row.entity_id == str(item["id"]) and row.actor_user_id == d9.env.user_ids[FC]


def test_completing_with_evidence_needs_a_file_of_the_same_company(d9):
    item = open_item(d9)
    path = f"/compliance-calendar/{item['id']}/complete"
    foreign = d9.upload(D9_OTHER_COMPANY_FC, company=d9.mieg)
    assert d9.call(FC, "POST", path, {"attachment_id": foreign["id"]}).status_code == 404
    assert d9.call(FC, "POST", path, {"attachment_id": 999999}).status_code == 404
    with d9.env.session() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ComplianceCalendar)
                .where(ComplianceCalendar.status == "completed")
            )
            == 0
        )
    own = d9.upload(FC)
    done = d9.post(FC, path, {"attachment_id": own["id"]})
    assert done["attachment_id"] == own["id"] and done["status"] == "completed"
    assert done["reference"] is None


def test_a_reference_or_a_file_is_required_and_bounded(d9):
    item = open_item(d9)
    path = f"/compliance-calendar/{item['id']}/complete"
    bad = (
        {},
        {"reference": ""},
        {"reference": "   "},
        {"reference": "r" * 101},
        {"reference": "ok", "x": 1},
        {"reference": "bell\x07"},
        {"attachment_id": 0},
    )
    for body in bad:
        assert d9.call(FC, "POST", path, body).status_code == 422, body
    assert d9.post(FC, path, {"reference": "r" * 100})["reference"] == "r" * 100
    assert (
        d9.call(FC, "POST", "/compliance-calendar/999999/complete", {"reference": "x"}).status_code
        == 404
    )


def test_the_month_end_close_item_follows_the_period_and_cannot_be_completed_by_hand(d9):
    october = next(
        i
        for i in calendar(d9)["items"]
        if i["obligation_code"] == MONTH_END and i["period_label"] == "2026-10"
    )
    assert october["read_live_from_period"] is True and october["period_status"] == "open"
    assert october["status"] != "completed" and october["allowed_actions"] == []
    refused = d9.call(
        FC, "POST", f"/compliance-calendar/{october['id']}/complete", {"reference": "by hand"}
    )
    assert refused.status_code == 409 and code(refused) == "completed_by_period_close"
    d9.env.set_period_status("MCUK", "Oct 2026", "closed")
    closed = next(i for i in calendar(d9)["items"] if i["id"] == october["id"])
    assert closed["status"] == "completed" and closed["period_status"] == "closed"
    assert closed["reference"] == "Period Oct 2026 closed"


@pytest.mark.parametrize("role", READERS)
def test_readers_read_and_only_the_completers_may_complete(d9, role):
    user = D9_ROLE_USERS[role]
    page = calendar(d9, user)
    item = next(
        i for i in page["items"] if i["obligation_code"] != MONTH_END and i["status"] != "completed"
    )
    assert item["allowed_actions"] == (["complete"] if role in COMPLETERS else [])
    response = d9.call(
        user, "POST", f"/compliance-calendar/{item['id']}/complete", {"reference": "REF"}
    )
    assert response.status_code == (200 if role in COMPLETERS else 403)


@pytest.mark.parametrize(
    "role",
    ["AP_OFFICER", "AR_OFFICER", "EMPLOYEE", "PROJECT_ACCOUNTANT", "PROJECT_MANAGER", "SYS_ADMIN"],
)
def test_other_roles_are_forbidden(d9, role):
    item = open_item(d9)
    user = D9_ROLE_USERS[role]
    assert d9.call(user, "GET", "/compliance-calendar", company_id=d9.mcuk).status_code == 403
    response = d9.call(
        user, "POST", f"/compliance-calendar/{item['id']}/complete", {"reference": "REF"}
    )
    assert response.status_code == 403
    assert next(i for i in calendar(d9)["items"] if i["id"] == item["id"])["status"] != "completed"


def test_another_company_is_a_404_and_the_session_is_required(d9):
    item = open_item(d9)
    assert (
        d9.call(D9_OTHER_COMPANY_FC, "GET", "/compliance-calendar", company_id=d9.mcuk).status_code
        == 404
    )
    response = d9.call(
        D9_OTHER_COMPANY_FC,
        "POST",
        f"/compliance-calendar/{item['id']}/complete",
        {"reference": "x"},
    )
    assert response.status_code == 404 and code(response) == "not_found"
    mieg = calendar(d9, D9_OTHER_COMPANY_FC, d9.mieg)
    assert mieg["items"] and {i["company_code"] for i in mieg["items"]} == {"MIEG"}
    anonymous = d9.env.client()
    assert anonymous.get(f"/api/v1/compliance-calendar?company_id={d9.mcuk}").status_code == 401
    assert (
        anonymous.post(
            f"/api/v1/compliance-calendar/{item['id']}/complete", json={"reference": "x"}
        ).status_code
        == 401
    )
