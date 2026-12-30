"""Control register and manual control tests API (Day 9, AC2 and the carried requirements).

Seeded world (Day 9 seed). The register, the workflow (record, evidence, submit, sign off or
return), segregation of duties, the auditor-only access review with its live system snapshot, text
length caps, company isolation, `allowed_actions` both ways.
"""

import json

import api_factories
import pytest
from api_factories import D9_OTHER_COMPANY_FC, D9_ROLE_USERS
from sqlalchemy import func, select

from app.models import AuditLog, ControlEvidence, ControlSignoff, ControlTest

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
d9_dirs = api_factories.d9_dirs
d9 = api_factories.d9

FC, FD, FM = D9_ROLE_USERS["FC"], D9_ROLE_USERS["FD"], D9_ROLE_USERS["FM"]
AUDITOR, GROUP_FD = D9_ROLE_USERS["AUDITOR"], D9_ROLE_USERS["GROUP_FD"]
READERS = ("GROUP_FD", "FD", "FC", "FM", "AUDITOR")


def code(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else "validation_error"


def count(env, model) -> int:
    with env.session() as db:
        return db.scalar(select(func.count()).select_from(model))


def audit_actions(env) -> list[str]:
    with env.session() as db:
        return list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))


# --- the register -----------------------------------------------------------------------------


def test_the_register_lists_close_and_key_controls_in_order(d9):
    page = d9.get(FC, "/controls", company_id=d9.mcuk)
    codes = [c["code"] for c in page["items"]]
    assert codes[:9] == [f"CC{n}" for n in range(1, 10)] and page["total"] == len(codes)
    assert [c["category"] for c in page["items"][:9]] == ["close"] * 9
    keys = [c for c in page["items"] if c["category"] == "key"]
    assert [c["code"] for c in keys] == ["KC1", "KC2", "KC3", "KC4", "KC5"]
    assert all(c["control_type"] == "manual" and c["evaluator"] is None for c in keys)
    first = page["items"][0]
    assert first["control_type"] == "automated" and first["evaluator"] == "journals_balance"
    assert isinstance(first["parameters"], dict) and first["allowed_actions"] == []
    only_key = d9.get(FC, "/controls", company_id=d9.mcuk, category="key")
    assert [c["code"] for c in only_key["items"]] == ["KC1", "KC2", "KC3", "KC4", "KC5"]
    assert d9.call(FC, "GET", "/controls", company_id=d9.mcuk, category="other").status_code == 422


@pytest.mark.parametrize("role", READERS)
def test_every_reader_role_reads_the_register(d9, role):
    assert d9.get(D9_ROLE_USERS[role], "/controls", company_id=d9.mcuk)["total"] >= 14


@pytest.mark.parametrize(
    "role",
    ["AP_OFFICER", "AR_OFFICER", "EMPLOYEE", "HR_PAYROLL", "PROJECT_ACCOUNTANT", "SYS_ADMIN"],
)
def test_other_roles_are_forbidden_to_read_controls(d9, role):
    user = D9_ROLE_USERS[role]
    response = d9.call(user, "GET", "/controls", company_id=d9.mcuk)
    assert response.status_code == 403 and code(response) == "forbidden"
    assert d9.call(user, "GET", "/control-tests", company_id=d9.mcuk).status_code == 403


def test_unauthenticated_and_cross_company_reads(d9):
    anonymous = d9.env.client()
    assert anonymous.get(f"/api/v1/controls?company_id={d9.mcuk}").status_code == 401
    assert anonymous.get("/api/v1/controls/1").status_code == 401
    assert anonymous.get("/api/v1/control-tests/1").status_code == 401
    # the MIEG controller cannot see MCUK's register, nor one of its controls
    response = d9.call(D9_OTHER_COMPANY_FC, "GET", "/controls", company_id=d9.mcuk)
    assert response.status_code == 404 and code(response) == "not_found"
    mcuk_control = d9.control("CC1")
    assert d9.call(D9_OTHER_COMPANY_FC, "GET", f"/controls/{mcuk_control['id']}").status_code == 404
    assert d9.call(FC, "GET", "/controls/999999").status_code == 404
    assert d9.call(D9_OTHER_COMPANY_FC, "GET", "/controls", company_id=d9.mieg).status_code == 200


def test_the_group_roles_read_every_company(d9):
    for company in (d9.mcuk, d9.mieg, d9.env.company_ids["MPME"]):
        assert d9.get(GROUP_FD, "/controls", company_id=company)["total"] >= 14
        assert d9.get(AUDITOR, "/controls", company_id=company)["total"] >= 14


# --- live status and history ------------------------------------------------------------------


def test_an_automated_control_is_evaluated_live_for_a_period_and_stores_nothing(d9):
    cc9 = d9.control("CC9")
    period = d9.period_id()
    tests_before = count(d9.env, ControlTest)
    detail = d9.get(FC, f"/controls/{cc9['id']}", period_id=period)
    live = detail["live"]
    assert live["period_id"] == period and live["status"] in ("pass", "fail")
    assert live["passed"] is (live["status"] == "pass") and live["message"]
    assert isinstance(live["measured"], dict)
    assert detail["history"] == []
    assert count(d9.env, ControlTest) == tests_before
    no_period = d9.get(FC, f"/controls/{cc9['id']}")
    assert no_period["live"] is None
    assert d9.call(FC, "GET", f"/controls/{cc9['id']}", period_id=999999).status_code == 404
    other_company = d9.period_id("Oct 2026", d9.mieg)
    assert d9.call(FC, "GET", f"/controls/{cc9['id']}", period_id=other_company).status_code == 404


def test_a_manual_control_has_no_live_status_but_a_history_of_its_tests(d9):
    kc2 = d9.control("KC2")
    d9.manual_test(FC)
    detail = d9.get(FD, f"/controls/{kc2['id']}", period_id=d9.period_id())
    assert detail["live"] is None
    assert [h["kind"] for h in detail["history"]] == ["manual"]
    assert detail["history"][0]["status"] == "draft" and detail["history"][0]["measured"] is None


# --- the manual test workflow -----------------------------------------------------------------


def test_the_full_workflow_record_evidence_submit_signoff(d9):
    test = d9.manual_test(FC)
    assert test["status"] == "draft" and test["result"] == "effective"
    assert test["tested_by"]["id"] == d9.env.user_ids[FC] and test["control_code"] == "KC2"
    assert test["allowed_actions"] == ["edit", "add_evidence", "submit"]
    path = f"/control-tests/{test['id']}"
    # submit needs evidence
    response = d9.call(FC, "POST", f"{path}/submit")
    assert response.status_code == 422 and code(response) == "evidence_required"
    attachment = d9.upload(FC)
    with_file = d9.post(
        FC,
        f"{path}/evidence",
        {"description": "Signed working paper", "attachment_id": attachment["id"]},
        201,
    )
    assert with_file["evidence"][0]["attachment"]["sha256"] == attachment["sha256"]
    assert with_file["evidence"][0]["added_by"]["id"] == d9.env.user_ids[FC]
    submitted = d9.post(FC, f"{path}/submit")
    assert submitted["status"] == "submitted" and submitted["submitted_at"]
    assert submitted["allowed_actions"] == []  # the tester can do nothing more
    # the tester cannot sign off: no sign_off action offered and the server refuses
    response = d9.call(FC, "POST", f"{path}/signoff", {})
    assert response.status_code == 403 and code(response) == "segregation_of_duties"
    assert d9.get(FD, path)["allowed_actions"] == ["sign_off", "return"]
    done = d9.post(FD, f"{path}/signoff", {"comment": "Agreed to support"})
    assert done["status"] == "signed_off" and done["signoffs"][0]["decision"] == "accepted"
    assert done["signoffs"][0]["signed_by"]["id"] == d9.env.user_ids[FD]
    assert done["signoffs"][0]["comment"] == "Agreed to support" and done["allowed_actions"] == []
    assert d9.call(FC, "PUT", path, {"steps": "late edit"}).status_code == 409
    wanted = [
        "control_test.created",
        "attachment.uploaded",
        "control_test.evidence_added",
        "control_test.submitted",
        "control_test.signed_off",
    ]
    trail = iter(audit_actions(d9.env))
    assert all(action in trail for action in wanted)  # in this order, others in between allowed
    listing = d9.get(FD, "/control-tests", company_id=d9.mcuk)
    assert listing["total"] == 1 and listing["items"][0]["status"] == "signed_off"
    assert d9.get(FD, "/control-tests", company_id=d9.mcuk, status="draft")["total"] == 0


def test_a_returned_test_can_be_changed_and_submitted_again(d9):
    test = d9.submitted_test(FC)
    path = f"/control-tests/{test['id']}"
    response = d9.call(FD, "POST", f"{path}/return", {"reason": "x"})
    assert response.status_code == 422  # a reason is 3 to 500 characters
    returned = d9.post(FD, f"{path}/return", {"reason": "Sample too small, add five more"})
    assert returned["status"] == "returned"
    assert returned["signoffs"][0]["decision"] == "returned"
    assert returned["signoffs"][0]["comment"] == "Sample too small, add five more"
    assert returned["allowed_actions"] == []  # a signer sees nothing to do on a returned test
    assert d9.get(FC, path)["allowed_actions"] == ["edit", "add_evidence", "submit"]
    changed = d9.ok(FC, "PUT", path, {"sample_description": "Ten items", "result": "deficient"})
    assert changed["sample_description"] == "Ten items" and changed["result"] == "deficient"
    assert d9.post(FC, f"{path}/submit")["status"] == "submitted"
    signed = d9.post(FD, f"{path}/signoff", {})
    assert signed["status"] == "signed_off" and len(signed["signoffs"]) == 2
    assert signed["can_raise_finding"] is True  # a signed-off deficient test
    assert d9.get(AUDITOR, path)["allowed_actions"] == ["raise_finding"]
    assert d9.get(FD, path)["allowed_actions"] == []


def test_signing_off_and_returning_need_the_right_status_and_permission(d9):
    draft = d9.manual_test(FC)
    for step, body in (("signoff", {}), ("return", {"reason": "not ready"})):
        response = d9.call(FD, "POST", f"/control-tests/{draft['id']}/{step}", body)
        assert response.status_code == 409 and code(response) == "invalid_status"
    submitted = d9.submitted_test(FC)
    for role in ("FM", "AUDITOR", "AP_OFFICER", "SYS_ADMIN", "EMPLOYEE", "TREASURY_ANALYST"):
        user = D9_ROLE_USERS[role]
        for step, body in (("signoff", {}), ("return", {"reason": "no permission"})):
            response = d9.call(user, "POST", f"/control-tests/{submitted['id']}/{step}", body)
            assert response.status_code == 403 and code(response) == "forbidden", (role, step)
    assert d9.get(FD, f"/control-tests/{submitted['id']}")["status"] == "submitted"
    assert d9.post(GROUP_FD, f"/control-tests/{submitted['id']}/signoff", {})["status"] == (
        "signed_off"
    )


def test_only_the_tester_changes_evidences_and_submits(d9):
    test = d9.manual_test(FC)
    path = f"/control-tests/{test['id']}"
    for method, suffix, body in (
        ("PUT", "", {"steps": "someone else's edit"}),
        ("POST", "/evidence", {"description": "note"}),
        ("POST", "/submit", None),
    ):
        response = d9.call(FM, method, path + suffix, body)
        assert response.status_code == 403 and code(response) == "forbidden", suffix
    assert d9.get(FM, path)["allowed_actions"] == []  # FM may read it but not act on it
    assert count(d9.env, ControlEvidence) == 0


def test_a_close_control_cannot_be_tested_by_hand(d9):
    body = {
        "control_id": d9.control("CC1")["id"],
        "period_id": d9.period_id(),
        "result": "effective",
    }
    response = d9.call(FC, "POST", "/control-tests", body)
    assert response.status_code == 409 and code(response) == "control_not_manual"


def test_a_future_period_cannot_be_tested_and_unknown_ids_are_404(d9):
    future = d9.period_id("Nov 2027")
    body = {"control_id": d9.control("KC2")["id"], "period_id": future, "result": "effective"}
    response = d9.call(FC, "POST", "/control-tests", body)
    assert response.status_code == 409 and code(response) == "period_not_testable"
    assert d9.call(FC, "POST", "/control-tests", {**body, "control_id": 999999}).status_code == 404
    assert d9.call(FC, "POST", "/control-tests", {**body, "period_id": 999999}).status_code == 404
    other_period = d9.period_id("Oct 2026", d9.mieg)
    mismatch = {**body, "period_id": other_period}
    assert d9.call(FC, "POST", "/control-tests", mismatch).status_code == 404
    assert d9.call(FC, "GET", "/control-tests/999999").status_code == 404
    assert d9.call(FC, "POST", "/control-tests/999999/submit").status_code == 404


def test_validation_and_text_length_caps(d9):
    base = {
        "control_id": d9.control("KC2")["id"],
        "period_id": d9.period_id(),
        "sample_description": "ok",
        "steps": "ok",
        "result": "effective",
    }
    bad_bodies = [
        {"result": "pass"},
        {"result": "maybe"},
        {"sample_description": "s" * 2001},
        {"steps": "s" * 2001},
        {"sample_description": ""},
        {"steps": "bell\x07"},
        {"control_id": 0},
        {"period_id": "Oct"},
        {"extra": 1},
    ]
    for patch in bad_bodies:
        response = d9.call(FC, "POST", "/control-tests", {**base, **patch})
        assert response.status_code == 422, patch
    limit = {**base, "sample_description": "s" * 2000, "steps": "line one\nline two\ttabbed"}
    created = d9.post(FC, "/control-tests", limit, 201)
    assert len(created["sample_description"]) == 2000 and "\n" in created["steps"]
    path = f"/control-tests/{created['id']}"
    assert d9.call(FC, "PUT", path, {"steps": "s" * 2001}).status_code == 422
    assert d9.call(FC, "POST", f"{path}/evidence", {"description": "d" * 501}).status_code == 422
    assert d9.call(FC, "POST", f"{path}/evidence", {"description": ""}).status_code == 422
    assert d9.call(FD, "POST", f"{path}/return", {"reason": "r" * 501}).status_code == 422
    assert d9.call(FD, "POST", f"{path}/signoff", {"comment": "c" * 1001}).status_code == 422
    assert d9.call(FC, "POST", f"{path}/evidence", {"description": "d", "x": 1}).status_code == 422


def test_evidence_links_only_to_an_attachment_of_the_same_company(d9):
    test = d9.manual_test(FC)
    foreign = d9.upload(D9_OTHER_COMPANY_FC, company=d9.mieg)
    path = f"/control-tests/{test['id']}/evidence"
    response = d9.call(FC, "POST", path, {"description": "x", "attachment_id": foreign["id"]})
    assert response.status_code == 404 and code(response) == "not_found"
    assert (
        d9.call(FC, "POST", path, {"description": "x", "attachment_id": 999999}).status_code == 404
    )
    assert count(d9.env, ControlEvidence) == 0
    both = {"description": "x", "attachment_id": d9.upload(FC)["id"], "system_snapshot": True}
    assert d9.call(FC, "POST", path, both).status_code == 422


def test_a_control_test_of_another_company_is_a_404(d9):
    test = d9.manual_test(FC)
    path = f"/control-tests/{test['id']}"
    for method, suffix, body in (
        ("GET", "", None),
        ("PUT", "", {"steps": "x"}),
        ("POST", "/evidence", {"description": "x"}),
        ("POST", "/submit", None),
        ("POST", "/signoff", {}),
        ("POST", "/return", {"reason": "nope"}),
    ):
        response = d9.call(D9_OTHER_COMPANY_FC, method, path + suffix, body)
        assert response.status_code == 404, suffix
    assert d9.get(D9_OTHER_COMPANY_FC, "/control-tests", company_id=d9.mieg)["total"] == 0
    assert (
        d9.call(D9_OTHER_COMPANY_FC, "GET", "/control-tests", company_id=d9.mcuk).status_code == 404
    )


# --- who may record which test (carried requirement d) ----------------------------------------


def test_the_access_review_is_recorded_by_the_auditor_only(d9):
    kc1 = d9.control("KC1")
    assert kc1["allowed_actions"] == []  # the group finance director records no test
    body = {"control_id": kc1["id"], "period_id": d9.period_id(), "result": "effective"}
    for user in (FC, FM):
        response = d9.call(user, "POST", "/control-tests", body)
        assert response.status_code == 403 and code(response) == "forbidden"
    assert count(d9.env, ControlTest) == 0
    test = d9.post(AUDITOR, "/control-tests", body, 201)
    assert test["control_code"] == "KC1" and test["tested_by"]["id"] == d9.env.user_ids[AUDITOR]
    items = d9.get(AUDITOR, "/controls", company_id=d9.mcuk, category="key")["items"]
    assert {c["code"]: c["allowed_actions"] for c in items} == {
        "KC1": ["test"],
        "KC2": [],
        "KC3": [],
        "KC4": [],
        "KC5": [],
    }
    items = d9.get(FC, "/controls", company_id=d9.mcuk, category="key")["items"]
    assert {c["code"]: c["allowed_actions"] for c in items} == {
        "KC1": [],
        "KC2": ["test"],
        "KC3": ["test"],
        "KC4": ["test"],
        "KC5": ["test"],
    }


@pytest.mark.parametrize("code_", ["KC2", "KC3", "KC4", "KC5"])
def test_the_auditor_cannot_record_the_other_key_controls(d9, code_):
    body = {
        "control_id": d9.control(code_)["id"],
        "period_id": d9.period_id(),
        "result": "effective",
    }
    response = d9.call(AUDITOR, "POST", "/control-tests", body)
    assert response.status_code == 403 and code(response) == "forbidden"
    for role in ("FC", "FM"):
        assert d9.call(D9_ROLE_USERS[role], "POST", "/control-tests", body).status_code == 201


def test_other_roles_cannot_record_tests_at_all(d9):
    body = {
        "control_id": d9.control("KC2")["id"],
        "period_id": d9.period_id(),
        "result": "effective",
    }
    for role in ("GROUP_FD", "FD", "AP_OFFICER", "HR_PAYROLL", "SYS_ADMIN", "EMPLOYEE"):
        response = d9.call(D9_ROLE_USERS[role], "POST", "/control-tests", body)
        assert response.status_code == 403, role
    assert count(d9.env, ControlTest) == 0


def test_the_access_review_evidence_is_the_live_sod_and_access_snapshot(d9):
    kc1 = d9.control("KC1")
    body = {
        "control_id": kc1["id"],
        "period_id": d9.period_id(),
        "result": "deficient",
        "sample_description": "All MCUK users",
        "steps": "Reviewed the access report",
    }
    test = d9.post(AUDITOR, "/control-tests", body, 201)
    path = f"/control-tests/{test['id']}"
    detail = d9.post(
        AUDITOR,
        f"{path}/evidence",
        {"description": "Access report at the review", "system_snapshot": True},
        201,
    )
    attachment = detail["evidence"][0]["attachment"]
    assert attachment["filename"] == f"snapshot-KC1-test-{test['id']}.txt"
    assert attachment["content_type"] == "text/plain" and attachment["size_bytes"] > 1000
    stored = json.loads(
        d9.call(AUDITOR, "GET", f"/attachments/{attachment['id']}/download").content
    )
    live_users = d9.get(AUDITOR, "/access/users", company_id=d9.mcuk)["items"]
    live_conflicts = d9.get(AUDITOR, "/access/sod-conflicts", company_id=d9.mcuk)
    assert stored["company_code"] == "MCUK" and stored["taken_at"]
    assert [(u["username"], u["roles"], u["permissions"]) for u in stored["users"]] == [
        (u["username"], u["roles"], u["permissions"]) for u in live_users
    ]
    assert stored["sod_conflict_count"] == live_conflicts["total"]
    assert stored["sod_unmitigated_count"] == live_conflicts["unmitigated_count"]
    assert len(stored["sod_conflicts"]) == live_conflicts["total"]
    # the report is built by the server: a client cannot send one, and other controls have none
    fake = {"description": "x", "snapshot": {"users": []}}
    assert d9.call(AUDITOR, "POST", f"{path}/evidence", fake).status_code == 422
    other = d9.manual_test(FC, "KC2")
    response = d9.call(
        FC,
        "POST",
        f"/control-tests/{other['id']}/evidence",
        {"description": "x", "system_snapshot": True},
    )
    assert response.status_code == 422 and code(response) == "snapshot_not_available"
    # submit, sign off by the controller, and the deficient test offers a finding
    assert d9.post(AUDITOR, f"{path}/submit")["status"] == "submitted"
    signed = d9.post(FC, f"{path}/signoff", {"comment": "Noted"})
    assert signed["can_raise_finding"] and signed["allowed_actions"] == []
    assert d9.get(AUDITOR, path)["allowed_actions"] == ["raise_finding"]


def test_signoff_rows_exist_and_a_second_signer_cannot_act_on_a_signed_test(d9):
    test = d9.submitted_test(FC)
    path = f"/control-tests/{test['id']}"
    d9.post(FD, f"{path}/signoff", {})
    assert count(d9.env, ControlSignoff) == 1
    for step, body in (("signoff", {}), ("return", {"reason": "too late"})):
        response = d9.call(GROUP_FD, "POST", f"{path}/{step}", body)
        assert response.status_code == 409 and code(response) == "invalid_status"
    assert count(d9.env, ControlSignoff) == 1
