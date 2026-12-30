"""Audit findings API (Day 9, AC5 and the carried owner requirement): raise, respond, complete,
remediate, close; segregation of duties; owners must hold `findings.respond`; company isolation;
overdue against the demo date; `allowed_actions` both ways.
"""

import re

import api_factories
import pytest
from api_factories import D9_OTHER_COMPANY_FC, D9_ROLE_USERS
from sqlalchemy import func, select

from app.models import AuditAction, AuditFinding, AuditLog

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
d9_dirs = api_factories.d9_dirs
d9 = api_factories.d9

AUDITOR, FC, FD, FM = (D9_ROLE_USERS[r] for r in ("AUDITOR", "FC", "FD", "FM"))
OTHER_AUDITOR = "victoria.lane"
READERS = ("GROUP_FD", "FD", "FC", "FM", "AUDITOR")
DEMO_DATE = "2026-11-16"


def code(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else "validation_error"


def count(env, model) -> int:
    with env.session() as db:
        return db.scalar(select(func.count()).select_from(model))


def body(d9, owner: str = FC, **extra) -> dict:
    return {
        "company_id": d9.mcuk,
        "title": "Journal approvals are not evidenced",
        "severity": "medium",
        "description": "Five manual journals had no support attached.",
        "recommendation": "Attach support before approval.",
        "owner_user_id": d9.env.user_ids[owner],
        **extra,
    }


def raise_one(d9, owner: str = FC, **extra) -> dict:
    return d9.post(AUDITOR, "/audit-findings", body(d9, owner, **extra), 201)


def with_action(d9, finding, *, owner: str = FM, due: str = "2026-12-31", user: str = FC) -> dict:
    action = {
        "description": "Attach support to every journal",
        "owner_user_id": d9.env.user_ids[owner],
        "due_date": due,
    }
    return d9.post(user, f"/audit-findings/{finding['id']}/actions", action, 201)


def remediated(d9, owner: str = FC, action_owner: str = FM) -> dict:
    finding = raise_one(d9, owner)
    finding = with_action(d9, finding, owner=action_owner, user=owner)
    d9.post(owner, f"/audit-findings/{finding['id']}/respond")
    d9.post(
        action_owner,
        f"/audit-actions/{finding['actions'][0]['id']}/complete",
        {"note": "Done and evidenced"},
    )
    return d9.post(owner, f"/audit-findings/{finding['id']}/remediate")


# --- raising ----------------------------------------------------------------------------------


def test_the_auditor_raises_a_finding_and_it_is_open_with_a_reference_and_an_audit_row(d9):
    finding = raise_one(d9)
    assert re.fullmatch(r"AF-[A-Z]+-2026-001", finding["reference"])
    assert finding["status"] == "open" and finding["severity"] == "medium"
    assert finding["owner"]["id"] == d9.env.user_ids[FC]
    assert finding["raised_by"]["id"] == d9.env.user_ids[AUDITOR]
    assert finding["actions"] == [] and finding["evidence"] == [] and finding["closed_by"] is None
    assert finding["action_count"] == 0 and finding["overdue"] is False
    assert (
        finding["allowed_actions"] == []
    )  # the auditor can do nothing more until it is remediated
    second = raise_one(d9)
    assert second["reference"].endswith("-002")
    with d9.env.session() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "audit_finding.raised")
            )
            == 2
        )


def test_only_the_auditor_raises(d9):
    for role in sorted(set(D9_ROLE_USERS) - {"AUDITOR"}):
        response = d9.call(D9_ROLE_USERS[role], "POST", "/audit-findings", body(d9))
        assert response.status_code == 403 and code(response) == "forbidden", role
    assert count(d9.env, AuditFinding) == 0
    assert d9.env.client().post("/api/v1/audit-findings", json=body(d9)).status_code == 401
    mieg = {**body(d9), "company_id": d9.mieg}
    assert d9.call(D9_OTHER_COMPANY_FC, "POST", "/audit-findings", mieg).status_code == 403


def test_an_owner_must_hold_findings_respond_in_the_findings_company(d9):
    for owner in (
        AUDITOR,
        OTHER_AUDITOR,
        "callum.reid",
        "sophie.hartley",
        D9_ROLE_USERS["GROUP_FD"],
    ):
        response = d9.call(AUDITOR, "POST", "/audit-findings", body(d9, owner))
        assert response.status_code == 422 and code(response) == "invalid_owner", owner
    # the MIEG controller holds findings.respond in MIEG only
    wrong_company = d9.call(AUDITOR, "POST", "/audit-findings", body(d9, D9_OTHER_COMPANY_FC))
    assert wrong_company.status_code == 422 and code(wrong_company) == "invalid_owner"
    unknown = {**body(d9), "owner_user_id": 999999}
    assert d9.call(AUDITOR, "POST", "/audit-findings", unknown).status_code == 422
    assert count(d9.env, AuditFinding) == 0
    for owner in (FC, FD, FM):
        assert raise_one(d9, owner)["owner"]["id"] == d9.env.user_ids[owner]


def test_links_must_belong_to_the_same_company(d9):
    control = d9.control("KC2")
    mieg_control = next(
        c for c in d9.get(AUDITOR, "/controls", company_id=d9.mieg)["items"] if c["code"] == "KC2"
    )
    linked = raise_one(d9, control_id=control["id"])
    assert linked["control_id"] == control["id"]
    for patch in (
        {"control_id": mieg_control["id"]},
        {"control_id": 999999},
        {"control_test_id": 999999},
        {"close_attempt_id": 999999},
    ):
        assert d9.call(AUDITOR, "POST", "/audit-findings", body(d9, **patch)).status_code == 404
    test = d9.manual_test(FC)
    by_test = raise_one(d9, control_test_id=test["id"])
    assert by_test["control_test_id"] == test["id"] and by_test["control_id"] == control["id"]
    attempt = d9.post(
        FC, "/period-close/attempts", {"company_id": d9.mcuk, "period_id": d9.period_id()}, 201
    )
    by_attempt = raise_one(d9, close_attempt_id=attempt["attempt"]["id"])
    assert by_attempt["close_attempt_id"] == attempt["attempt"]["id"]


def test_text_length_caps_and_validation(d9):
    ok = body(d9)
    for patch in (
        {"title": "t" * 201},
        {"title": ""},
        {"description": "d" * 2001},
        {"recommendation": "r" * 2001},
        {"description": ""},
        {"severity": "critical"},
        {"title": "bell\x07"},
        {"owner_user_id": 0},
        {"company_id": "1"},
        {"surprise": 1},
    ):
        assert d9.call(AUDITOR, "POST", "/audit-findings", {**ok, **patch}).status_code == 422, (
            patch
        )
    edge = {**ok, "title": "t" * 200, "description": "d" * 2000, "recommendation": "line\nbreak"}
    assert d9.post(AUDITOR, "/audit-findings", edge, 201)["title"] == "t" * 200


# --- reading ----------------------------------------------------------------------------------


@pytest.mark.parametrize("role", READERS)
def test_readers_read_and_others_do_not(d9, role):
    finding = raise_one(d9)
    user = D9_ROLE_USERS[role]
    assert d9.get(user, "/audit-findings", company_id=d9.mcuk)["total"] == 1
    assert d9.get(user, f"/audit-findings/{finding['id']}")["reference"] == finding["reference"]


@pytest.mark.parametrize(
    "role", ["AP_OFFICER", "AR_OFFICER", "EMPLOYEE", "HR_PAYROLL", "PROJECT_MANAGER", "SYS_ADMIN"]
)
def test_non_readers_are_forbidden(d9, role):
    finding = raise_one(d9)
    user = D9_ROLE_USERS[role]
    assert d9.call(user, "GET", "/audit-findings", company_id=d9.mcuk).status_code == 403
    assert d9.call(user, "GET", f"/audit-findings/{finding['id']}").status_code == 403


def test_a_finding_of_another_company_is_a_404_everywhere(d9):
    finding = raise_one(d9)
    path = f"/audit-findings/{finding['id']}"
    assert (
        d9.call(D9_OTHER_COMPANY_FC, "GET", "/audit-findings", company_id=d9.mcuk).status_code
        == 404
    )
    other = d9.call(D9_OTHER_COMPANY_FC, "GET", path)
    assert other.status_code == 404 and code(other) == "not_found"
    for suffix, payload in (
        ("/actions", {"description": "x", "owner_user_id": 1, "due_date": "2026-12-31"}),
        ("/evidence", {"attachment_id": 1}),
        ("/respond", None),
        ("/remediate", None),
        ("/close", {"comment": "no"}),
    ):
        assert d9.call(D9_OTHER_COMPANY_FC, "POST", path + suffix, payload).status_code == 404, (
            suffix
        )
    assert d9.call(FC, "GET", "/audit-findings/999999").status_code == 404
    assert d9.get(D9_OTHER_COMPANY_FC, "/audit-findings", company_id=d9.mieg)["total"] == 0


def test_the_list_filters_by_status_severity_owner_and_overdue(d9):
    one = raise_one(d9, FC, severity="high")
    two = raise_one(d9, FM, severity="low")
    with_action(d9, two, due="2026-11-01", user=FM)  # due before the demo date
    items = d9.get(AUDITOR, "/audit-findings", company_id=d9.mcuk)["items"]
    assert [i["id"] for i in items] == [two["id"], one["id"]]  # newest first
    assert d9.get(AUDITOR, "/audit-findings", company_id=d9.mcuk, severity="high")["total"] == 1
    assert d9.get(AUDITOR, "/audit-findings", company_id=d9.mcuk, status="closed")["total"] == 0
    by_owner = d9.get(
        AUDITOR, "/audit-findings", company_id=d9.mcuk, owner_user_id=d9.env.user_ids[FM]
    )
    assert [i["id"] for i in by_owner["items"]] == [two["id"]]
    overdue = d9.get(AUDITOR, "/audit-findings", company_id=d9.mcuk, overdue="true")
    assert [i["id"] for i in overdue["items"]] == [two["id"]]
    assert (
        overdue["items"][0]["overdue"] is True and overdue["items"][0]["overdue_action_count"] == 1
    )
    assert (
        d9.call(AUDITOR, "GET", "/audit-findings", company_id=d9.mcuk, status="x").status_code
        == 422
    )


# --- the response -----------------------------------------------------------------------------


def test_actions_need_the_finding_owner_and_an_owner_who_can_respond(d9):
    finding = raise_one(d9)
    path = f"/audit-findings/{finding['id']}/actions"
    action = {
        "description": "Attach support",
        "owner_user_id": d9.env.user_ids[FM],
        "due_date": "2026-12-31",
    }
    # FM holds findings.respond but does not own the finding; the auditor holds nothing
    for user in (FM, FD):
        refused = d9.call(user, "POST", path, action)
        assert refused.status_code == 403 and code(refused) == "forbidden", user
    assert d9.call(AUDITOR, "POST", path, action).status_code == 403
    for owner in (AUDITOR, "callum.reid", D9_OTHER_COMPANY_FC):
        refused = d9.call(FC, "POST", path, {**action, "owner_user_id": d9.env.user_ids[owner]})
        assert refused.status_code == 422 and code(refused) == "invalid_owner", owner
    assert count(d9.env, AuditAction) == 0
    detail = d9.post(FC, path, action, 201)
    assert [a["owner"]["id"] for a in detail["actions"]] == [d9.env.user_ids[FM]]
    assert detail["actions"][0]["status"] == "open" and detail["actions"][0]["overdue"] is False
    assert detail["allowed_actions"] == ["add_action", "respond", "add_evidence"]
    assert detail["actions"][0]["allowed_actions"] == ["complete"]
    assert d9.get(FM, f"/audit-findings/{finding['id']}")["actions"][0]["allowed_actions"] == [
        "complete"
    ]
    assert d9.get(FM, f"/audit-findings/{finding['id']}")["allowed_actions"] == ["add_evidence"]
    assert d9.get(FD, f"/audit-findings/{finding['id']}")["allowed_actions"] == []


def test_action_validation(d9):
    finding = raise_one(d9)
    path = f"/audit-findings/{finding['id']}/actions"
    good = {"description": "Do it", "owner_user_id": d9.env.user_ids[FM], "due_date": "2026-12-31"}
    for patch in (
        {"description": ""},
        {"description": "d" * 2001},
        {"due_date": "31/12/2026"},
        {"due_date": "2026-12-31T00:00:00"},
        {"due_date": "1999-01-01"},
        {"owner_user_id": 0},
        {"surprise": 1},
    ):
        assert d9.call(FC, "POST", path, {**good, **patch}).status_code == 422, patch


def test_responding_needs_an_action_the_owner_and_an_open_finding(d9):
    finding = raise_one(d9)
    path = f"/audit-findings/{finding['id']}/respond"
    response = d9.call(FC, "POST", path)
    assert response.status_code == 422 and code(response) == "actions_required"
    with_action(d9, finding)
    for user in (FM, FD, AUDITOR):
        assert d9.call(user, "POST", path).status_code == 403, user
    responded = d9.post(FC, path)
    assert responded["status"] == "responded"
    assert responded["allowed_actions"] == ["add_action", "add_evidence"]
    again = d9.call(FC, "POST", path)
    assert again.status_code == 409 and code(again) == "invalid_status"


def test_completing_an_action_by_its_owner_or_the_finding_owner_with_a_note_and_evidence(d9):
    finding = with_action(d9, raise_one(d9), owner=FM)
    d9.post(FC, f"/audit-findings/{finding['id']}/respond")
    action_id = finding["actions"][0]["id"]
    path = f"/audit-actions/{action_id}/complete"
    for user in (FD, AUDITOR):  # holds findings.respond (FD) but owns neither
        assert d9.call(user, "POST", path, {"note": "Done"}).status_code == 403, user
    assert d9.call(FM, "POST", path, {}).status_code == 422  # a note is required
    assert d9.call(FM, "POST", path, {"note": "n" * 2001}).status_code == 422
    foreign = d9.upload(D9_OTHER_COMPANY_FC, company=d9.mieg)
    refused = d9.call(FM, "POST", path, {"note": "Done", "attachment_id": foreign["id"]})
    assert refused.status_code == 404
    file = d9.upload(FM)
    done = d9.post(FM, path, {"note": "Support attached to all five", "attachment_id": file["id"]})
    action = done["actions"][0]
    assert action["status"] == "done" and action["completed_by"]["id"] == d9.env.user_ids[FM]
    assert action["completion_note"] == "Support attached to all five"
    assert action["allowed_actions"] == [] and action["completed_at"]
    assert done["evidence"][0]["attachment"]["sha256"] == file["sha256"]
    assert done["evidence"][0]["action_id"] == action["id"]
    again = d9.call(FM, "POST", path, {"note": "again"})
    assert again.status_code == 409 and code(again) == "invalid_status"
    # the finding owner may complete an action that belongs to someone else
    second = with_action(d9, done, owner=FM)
    other = next(a for a in second["actions"] if a["status"] == "open")
    assert d9.post(FC, f"/audit-actions/{other['id']}/complete", {"note": "Owner did it"})
    assert d9.call(FC, "POST", "/audit-actions/999999/complete", {"note": "x"}).status_code == 404


def test_remediating_needs_every_action_done_and_the_owner(d9):
    finding = with_action(d9, raise_one(d9), owner=FM)
    d9.post(FC, f"/audit-findings/{finding['id']}/respond")
    path = f"/audit-findings/{finding['id']}/remediate"
    early = d9.call(FC, "POST", path)
    assert early.status_code == 409 and code(early) == "actions_open"
    d9.post(FM, f"/audit-actions/{finding['actions'][0]['id']}/complete", {"note": "Done"})
    assert d9.get(FC, f"/audit-findings/{finding['id']}")["allowed_actions"] == [
        "add_action",
        "remediate",
        "add_evidence",
    ]
    assert d9.call(FM, "POST", path).status_code == 403
    assert d9.post(FC, path)["status"] == "remediated"
    assert d9.call(FC, "POST", path).status_code == 409


def test_a_remediated_finding_is_closed_by_the_auditor_with_a_comment(d9):
    finding = remediated(d9)
    assert d9.get(AUDITOR, f"/audit-findings/{finding['id']}")["allowed_actions"] == ["close"]
    assert d9.get(FC, f"/audit-findings/{finding['id']}")["allowed_actions"] == ["add_evidence"]
    path = f"/audit-findings/{finding['id']}/close"
    for user in (FC, FD, FM):
        assert d9.call(user, "POST", path, {"comment": "Verified"}).status_code == 403, user
    assert d9.call(AUDITOR, "POST", path, {}).status_code == 422
    assert d9.call(AUDITOR, "POST", path, {"comment": "c" * 1001}).status_code == 422
    evidence = d9.upload(AUDITOR, filename="verification.txt")
    closed = d9.post(
        AUDITOR,
        path,
        {"comment": "Re-performed: support attached", "attachment_id": evidence["id"]},
    )
    assert (
        closed["status"] == "closed"
        and closed["closing_comment"] == "Re-performed: support attached"
    )
    assert closed["closed_by"]["id"] == d9.env.user_ids[AUDITOR] and closed["closed_at"]
    assert closed["allowed_actions"] == [] and any(
        e["attachment"]["id"] == evidence["id"] for e in closed["evidence"]
    )
    for method_path, payload in (
        (
            f"/audit-findings/{finding['id']}/actions",
            {"description": "x", "owner_user_id": 1, "due_date": "2026-12-31"},
        ),
        (f"/audit-findings/{finding['id']}/evidence", {"attachment_id": evidence["id"]}),
        (path, {"comment": "again"}),
    ):
        response = d9.call(
            FC if "close" not in method_path else AUDITOR, "POST", method_path, payload
        )
        assert response.status_code in (409, 422), method_path
    assert d9.call(AUDITOR, "POST", path, {"comment": "again"}).status_code == 409


def test_closing_before_remediation_is_a_409(d9):
    finding = raise_one(d9)
    response = d9.call(
        AUDITOR, "POST", f"/audit-findings/{finding['id']}/close", {"comment": "Early"}
    )
    assert response.status_code == 409 and code(response) == "invalid_status"


def test_the_owner_of_a_finding_cannot_close_it_even_if_given_the_right(d9):
    """`findings.close` is the auditor's alone; an owner who somehow held it is stopped by the
    segregation-of-duties check (engine) and the database CHECK."""
    finding = remediated(d9)
    # give the owner the auditor role in MCUK too (test setup, not an API call)
    api_factories.add_role(d9.env, FC, "AUDITOR", None)
    response = d9.call(FC, "POST", f"/audit-findings/{finding['id']}/close", {"comment": "Self"})
    assert response.status_code == 403 and code(response) == "segregation_of_duties"
    assert d9.get(AUDITOR, f"/audit-findings/{finding['id']}")["status"] == "remediated"


def test_evidence_is_added_by_the_owner_or_an_action_owner_with_a_same_company_file(d9):
    finding = with_action(d9, raise_one(d9), owner=FM)
    path = f"/audit-findings/{finding['id']}/evidence"
    own = d9.upload(FC)
    for user in (FD, AUDITOR):
        assert d9.call(user, "POST", path, {"attachment_id": own["id"]}).status_code == 403, user
    foreign = d9.upload(D9_OTHER_COMPANY_FC, company=d9.mieg)
    assert d9.call(FC, "POST", path, {"attachment_id": foreign["id"]}).status_code == 404
    assert d9.call(FC, "POST", path, {"attachment_id": 999999}).status_code == 404
    added = d9.post(FC, path, {"attachment_id": own["id"]}, 201)
    assert (
        added["evidence"][0]["attachment"]["id"] == own["id"]
        and added["evidence"][0]["action_id"] is None
    )
    mine = d9.upload(FM, filename="mine.txt")
    on_action = d9.post(
        FM, path, {"attachment_id": mine["id"], "action_id": finding["actions"][0]["id"]}, 201
    )
    assert [e["action_id"] for e in on_action["evidence"]] == [None, finding["actions"][0]["id"]]
    missing_action = d9.call(FC, "POST", path, {"attachment_id": own["id"], "action_id": 999999})
    assert missing_action.status_code == 404


def test_every_step_writes_an_audit_row_in_order(d9):
    finding = remediated(d9)
    d9.post(AUDITOR, f"/audit-findings/{finding['id']}/close", {"comment": "Verified"})
    trail = d9.get(
        AUDITOR, "/audit-trail", entity_type="audit_finding", entity_id=str(finding["id"])
    )
    assert [row["action"] for row in trail["items"]] == [
        "audit_finding.raised",
        "audit_action.added",
        "audit_finding.responded",
        "audit_finding.remediated",
        "audit_finding.closed",
    ]
    assert [row["actor"]["id"] for row in trail["items"]] == [
        d9.env.user_ids[u] for u in (AUDITOR, FC, FC, FC, AUDITOR)
    ]
