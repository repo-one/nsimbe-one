"""Access API (Day 9, AC7 and AC8): the role x permission matrix, effective access per user and
company, the SoD conflict report and the approval matrix; read-only, judged per company.
"""

import api_factories
import pytest
from api_factories import D9_OTHER_COMPANY_FC, D9_ROLE_USERS

from app.demo_data.access_controls import DOCUMENT_TYPE_CODES, THRESHOLD_TEXT, THRESHOLDS_MINOR
from app.demo_data.day9_access import DAY9_PERMISSIONS

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
d9_dirs = api_factories.d9_dirs
d9 = api_factories.d9

FC, AUDITOR, SYS_ADMIN = D9_ROLE_USERS["FC"], D9_ROLE_USERS["AUDITOR"], D9_ROLE_USERS["SYS_ADMIN"]
READERS = ("GROUP_FD", "FD", "FC", "AUDITOR", "SYS_ADMIN")
OTHERS = sorted(set(D9_ROLE_USERS) - set(READERS))


def code(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else "validation_error"


# --- the role x permission matrix -------------------------------------------------------------


@pytest.mark.parametrize("role", READERS)
def test_the_readers_see_all_13_roles_and_a_consistent_matrix(d9, role):
    matrix = d9.get(D9_ROLE_USERS[role], "/access/role-permissions")
    assert sorted(r["code"] for r in matrix["roles"]) == sorted(D9_ROLE_USERS)
    by_role = {r["code"]: set(r["permissions"]) for r in matrix["roles"]}
    by_permission = {p["code"]: set(p["roles"]) for p in matrix["permissions"]}
    assert {p for perms in by_role.values() for p in perms} <= set(by_permission)
    for role_code, permissions in by_role.items():
        for permission, roles in by_permission.items():
            assert (permission in permissions) == (role_code in roles), (role_code, permission)
    assert all(p["module"] for p in matrix["permissions"]) and matrix["allowed_actions"] == []


def test_the_matrix_shows_the_day_9_grants_exactly(d9):
    matrix = d9.get(AUDITOR, "/access/role-permissions")
    by_role = {r["code"]: set(r["permissions"]) for r in matrix["roles"]}
    assert {"periods.close", "controls.signoff", "audit.export"} <= by_role["FC"]
    assert "periods.reopen" not in by_role["FC"] and "periods.reopen" in by_role["FD"]
    assert {"findings.raise", "findings.close"} <= by_role["AUDITOR"]
    assert not by_role["AUDITOR"] & {"findings.respond", "periods.close", "controls.signoff"}
    day9 = {row["code"] for row in DAY9_PERMISSIONS}
    day9_sys_admin = by_role["SYS_ADMIN"] & day9
    assert day9_sys_admin == {"access.read", "backups.read", "backups.manage"}
    assert not any(p.endswith((".approve", ".prepare")) for p in by_role["SYS_ADMIN"])


@pytest.mark.parametrize("role", OTHERS)
def test_other_roles_are_forbidden_every_access_view(d9, role):
    user = D9_ROLE_USERS[role]
    for path, params in (
        ("/access/role-permissions", {}),
        ("/access/users", {"company_id": d9.mcuk}),
        ("/access/sod-conflicts", {"company_id": d9.mcuk}),
        ("/approval-matrix", {"company_id": d9.mcuk}),
    ):
        response = d9.call(user, "GET", path, **params)
        assert response.status_code == 403 and code(response) == "forbidden", (role, path)


# --- effective access -------------------------------------------------------------------------


def test_effective_access_lists_the_users_with_a_role_in_the_company(d9):
    page = d9.get(AUDITOR, "/access/users", company_id=d9.mcuk)
    users = {u["username"]: u for u in page["items"]}
    assert page["total"] == len(users)
    assert {"richard.ashworth", "alison.crowther", "sophie.hartley"} <= set(users)
    assert "stefan.kruger" not in users  # MIEG only
    assert {"nicholas.ashdown", "samuel.fenwick", "daniel.pryor"} <= set(users)  # group scope
    richard = users["richard.ashworth"]
    assert richard["roles"] == ["FC"] and richard["company_code"] == "MCUK"
    assert {"periods.close", "controls.signoff"} <= set(richard["permissions"])
    assert "periods.reopen" not in richard["permissions"]
    assert richard["permissions"] == sorted(richard["permissions"])
    assert users["samuel.fenwick"]["roles"] == ["AUDITOR"]
    assert "findings.raise" in users["samuel.fenwick"]["permissions"]
    mieg = d9.get(AUDITOR, "/access/users", company_id=d9.mieg)
    assert "stefan.kruger" in {u["username"] for u in mieg["items"]}
    assert "richard.ashworth" not in {u["username"] for u in mieg["items"]}


def test_the_effective_access_agrees_with_what_the_server_enforces(d9):
    """A user listed with `periods.close` can attempt a close and one without it cannot."""
    users = {
        u["username"]: u for u in d9.get(AUDITOR, "/access/users", company_id=d9.mcuk)["items"]
    }
    body = {"company_id": d9.mcuk, "period_id": d9.period_id()}
    for username in ("richard.ashworth", "james.holloway", "sophie.hartley", "samuel.fenwick"):
        listed = "periods.close" in users[username]["permissions"]
        response = d9.call(username, "POST", "/period-close/attempts", body)
        assert (response.status_code == 201) is listed, username


# --- SoD conflicts ----------------------------------------------------------------------------


def test_the_conflict_report_is_consistent_and_says_what_mitigates_each(d9):
    page = d9.get(AUDITOR, "/access/sod-conflicts", company_id=d9.mcuk)
    assert page["total"] == len(page["items"])
    assert page["unmitigated_count"] == sum(1 for c in page["items"] if not c["mitigated"])
    for conflict in page["items"]:
        assert conflict["company_code"] == "MCUK" and conflict["risk"]
        assert conflict["status"] == ("mitigated" if conflict["mitigated"] else "unmitigated")
        assert conflict["roles_a"] and conflict["roles_b"]
        if conflict["mitigated"]:
            assert (
                conflict["mitigation"]
                and "Mitigated by per-document SoD" in conflict["mitigation_text"]
            )
        else:
            assert conflict["mitigation_text"].startswith("Unmitigated")
    assert page["unmitigated_count"] == 0, "the seed carries no unmitigated conflict (plan D10)"
    assert all(
        d9.get(AUDITOR, "/access/sod-conflicts", company_id=c)["unmitigated_count"] == 0
        for c in (d9.mieg, d9.env.company_ids["MPME"])
    )


# --- the approval matrix ----------------------------------------------------------------------


def test_the_approval_matrix_lists_every_document_type_with_its_bands(d9):
    page = d9.get(AUDITOR, "/approval-matrix", company_id=d9.mcuk)
    assert page["total"] == len(page["items"]) and page["labels"]
    assert {i["document_type"] for i in page["items"]} == set(DOCUMENT_TYPE_CODES)
    assert [i["document_type"] for i in page["items"]][0] == DOCUMENT_TYPE_CODES[0]
    bands = [i for i in page["items"] if i["document_type"] == "manual_journal"]
    assert [(b["min_amount_minor"], b["max_amount_minor"]) for b in bands] == [
        (0, THRESHOLDS_MINOR["MCUK"]),
        (THRESHOLDS_MINOR["MCUK"] + 1, None),
    ]
    assert {b["currency_code"] for b in page["items"]} == {"GBP"}
    assert bands[0]["min_amount"] == "0.00" and bands[1]["max_amount"] is None
    assert THRESHOLD_TEXT["MCUK"].endswith("1,000,000") and bands[0]["max_amount"] == "1000000.00"
    assert set(bands[1]["approver_roles"]) == {"GROUP_FD", "FD"}
    assert "FC" in bands[0]["approver_roles"]
    close_bands = [i for i in page["items"] if i["document_type"] == "period_close"]
    assert len(close_bands) == 1 and set(close_bands[0]["approver_roles"]) == {
        "GROUP_FD",
        "FD",
        "FC",
    }
    mieg = d9.get(AUDITOR, "/approval-matrix", company_id=d9.mieg)
    assert {b["currency_code"] for b in mieg["items"]} == {"EUR"}
    first_mieg = next(b for b in mieg["items"] if b["document_type"] == "manual_journal")
    assert first_mieg["max_amount_minor"] == THRESHOLDS_MINOR["MIEG"]


# --- company isolation, session, read-only ----------------------------------------------------


def test_company_isolation_and_the_session(d9):
    for path in ("/access/users", "/access/sod-conflicts", "/approval-matrix"):
        other = d9.call(D9_OTHER_COMPANY_FC, "GET", path, company_id=d9.mcuk)
        assert other.status_code == 404 and code(other) == "not_found", path
        assert d9.call(D9_OTHER_COMPANY_FC, "GET", path, company_id=d9.mieg).status_code == 200
        assert d9.call(FC, "GET", path, company_id=d9.mieg).status_code == 404
        assert d9.call(FC, "GET", path, company_id=999999).status_code == 404
        assert d9.call(FC, "GET", path).status_code == 422
        assert d9.env.client().get(f"/api/v1{path}?company_id={d9.mcuk}").status_code == 401
    assert d9.env.client().get("/api/v1/access/role-permissions").status_code == 401


def test_the_system_administrator_reads_access_in_every_company(d9):
    for company in (d9.mcuk, d9.mieg, d9.env.company_ids["MPME"]):
        assert d9.get(SYS_ADMIN, "/approval-matrix", company_id=company)["total"] > 0
        assert d9.get(SYS_ADMIN, "/access/users", company_id=company)["total"] > 0


def test_nothing_can_be_changed_through_the_access_routes(d9):
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        for path in (
            "/access/role-permissions",
            "/access/users",
            "/access/sod-conflicts",
            "/approval-matrix",
        ):
            response = d9.call(D9_ROLE_USERS["GROUP_FD"], method, path, {})
            assert response.status_code in (404, 405), (method, path)
