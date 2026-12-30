"""Audit log API (Day 9, AC3): viewer filters, company isolation, rows with no company, entity
trail, CSV export and its own audit row. The table is insert-only (checked at the DB by
`test_d9_schema.py`); the API offers no way to change a row.
"""

import csv
import io
from datetime import UTC, datetime, timedelta

import api_factories
import pytest
from api_factories import D9_OTHER_COMPANY_FC, D9_ROLE_USERS
from sqlalchemy import func, select

from app.models import AuditLog

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
d9_dirs = api_factories.d9_dirs
d9 = api_factories.d9

FC, FM, AUDITOR = D9_ROLE_USERS["FC"], D9_ROLE_USERS["FM"], D9_ROLE_USERS["AUDITOR"]
SYS_ADMIN = D9_ROLE_USERS["SYS_ADMIN"]
READERS = ("GROUP_FD", "FD", "FC", "AUDITOR")
HEADER = "id,occurred_at,actor_user_id,company_id,action,entity_type,entity_id,detail_json"


def code(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else "validation_error"


def today() -> str:
    return datetime.now(UTC).date().isoformat()


def rows_of(env) -> list[AuditLog]:
    with env.session() as db:
        return list(db.scalars(select(AuditLog).order_by(AuditLog.id)))


def seed_activity(d9) -> dict:
    """MCUK events (a test, evidence) by the controller and a MIEG event by the MIEG controller."""
    test = d9.manual_test(FC)
    d9.post(FC, f"/control-tests/{test['id']}/evidence", {"description": "Working paper"}, 201)
    d9.upload(D9_OTHER_COMPANY_FC, company=d9.mieg)
    return test


# --- the viewer -------------------------------------------------------------------------------


def test_the_viewer_lists_the_callers_company_rows_newest_first_with_actors_and_detail(d9):
    test = seed_activity(d9)
    page = d9.get(FC, "/audit-logs", company_id=d9.mcuk)
    ids = [row["id"] for row in page["items"]]
    assert ids == sorted(ids, reverse=True) and page["total"] == len(ids)
    assert page["limit"] == 50 and page["offset"] == 0
    assert {row["company_id"] for row in page["items"]} == {d9.mcuk}
    created = next(r for r in page["items"] if r["action"] == "control_test.created")
    assert created["entity_type"] == "control_test" and created["entity_id"] == str(test["id"])
    assert created["actor"]["id"] == d9.env.user_ids[FC]
    assert created["detail"]["control"] == "KC2" and created["occurred_at"]
    assert page["allowed_actions"] == ["export"]


def test_filters_narrow_by_user_action_entity_and_date(d9):
    test = seed_activity(d9)
    base = {"company_id": d9.mcuk}
    by_action = d9.get(FC, "/audit-logs", action="control_test.created", **base)
    assert [r["entity_id"] for r in by_action["items"]] == [str(test["id"])]
    by_entity = d9.get(
        FC, "/audit-logs", entity_type="control_test", entity_id=str(test["id"]), **base
    )
    assert [r["action"] for r in by_entity["items"]] == [
        "control_test.evidence_added",
        "control_test.created",
    ]
    by_user = d9.get(FC, "/audit-logs", user_id=d9.env.user_ids[FC], **base)
    assert by_user["total"] >= 3 and all(
        r["actor"]["id"] == d9.env.user_ids[FC] for r in by_user["items"]
    )
    assert d9.get(FC, "/audit-logs", user_id=d9.env.user_ids[FM], **base)["total"] == 0
    assert d9.get(FC, "/audit-logs", date_from=today(), date_to=today(), **base)["total"] > 0
    tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
    assert d9.get(FC, "/audit-logs", date_from=tomorrow, **base)["total"] == 0
    yesterday = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
    assert d9.get(FC, "/audit-logs", date_to=yesterday, **base)["total"] == 0
    reversed_range = d9.call(
        FC, "GET", "/audit-logs", date_from=tomorrow, date_to=yesterday, **base
    )
    assert reversed_range.status_code == 422 and code(reversed_range) == "invalid_date_range"
    assert d9.call(FC, "GET", "/audit-logs", date_from="31/12/2026", **base).status_code == 422
    assert d9.call(FC, "GET", "/audit-logs", action="x" * 61, **base).status_code == 422


def test_paging_returns_disjoint_pages_and_the_same_total(d9):
    seed_activity(d9)
    full = d9.get(FC, "/audit-logs", company_id=d9.mcuk, limit=200)
    first = d9.get(FC, "/audit-logs", company_id=d9.mcuk, limit=2, offset=0)
    second = d9.get(FC, "/audit-logs", company_id=d9.mcuk, limit=2, offset=2)
    assert first["total"] == second["total"] == full["total"]
    assert [r["id"] for r in first["items"] + second["items"]] == [
        r["id"] for r in full["items"][:4]
    ]
    for bad in ({"limit": 0}, {"limit": 201}, {"offset": -1}):
        assert d9.call(FC, "GET", "/audit-logs", company_id=d9.mcuk, **bad).status_code == 422


@pytest.mark.parametrize("role", READERS)
def test_the_audit_readers_see_the_log(d9, role):
    seed_activity(d9)
    page = d9.get(D9_ROLE_USERS[role], "/audit-logs", company_id=d9.mcuk)
    assert page["total"] > 0


@pytest.mark.parametrize(
    "role",
    ["AP_OFFICER", "AR_OFFICER", "EMPLOYEE", "FM", "HR_PAYROLL", "PROJECT_MANAGER", "SYS_ADMIN"],
)
def test_other_roles_cannot_read_export_or_trail(d9, role):
    user = D9_ROLE_USERS[role]
    for path, params in (
        ("/audit-logs", {}),
        ("/audit-logs", {"company_id": d9.mcuk}),
        ("/audit-logs/export", {}),
        ("/audit-trail", {"entity_type": "control_test", "entity_id": "1"}),
    ):
        response = d9.call(user, "GET", path, **params)
        assert response.status_code == 403 and code(response) == "forbidden", (role, path, params)


def test_unauthenticated_requests_are_401(d9):
    anonymous = d9.env.client()
    for path in ("/audit-logs", "/audit-logs/export", "/audit-trail?entity_type=a&entity_id=1"):
        assert anonymous.get(f"/api/v1{path}").status_code == 401


# --- company isolation and rows with no company -----------------------------------------------


def test_another_company_is_a_404_and_its_rows_never_leak(d9):
    seed_activity(d9)
    other = d9.call(D9_OTHER_COMPANY_FC, "GET", "/audit-logs", company_id=d9.mcuk)
    assert other.status_code == 404 and code(other) == "not_found"
    assert (
        d9.call(D9_OTHER_COMPANY_FC, "GET", "/audit-logs/export", company_id=d9.mcuk).status_code
        == 404
    )
    own = d9.get(D9_OTHER_COMPANY_FC, "/audit-logs")  # no filter: every company they can read
    assert own["items"] and {r["company_id"] for r in own["items"]} == {d9.mieg}
    assert all(r["action"] != "control_test.created" for r in own["items"])
    assert d9.call(FC, "GET", "/audit-logs", company_id=d9.mieg).status_code == 404


def test_rows_with_no_company_are_for_the_auditor_only(d9):
    seed_activity(d9)
    d9.post(SYS_ADMIN, "/backups", None, 201)  # a backup belongs to no company
    with d9.env.session() as db:
        unscoped = db.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.company_id.is_(None))
        )
    assert unscoped >= 1
    assert all(r["company_id"] is not None for r in d9.get(FC, "/audit-logs", limit=200)["items"])
    assert d9.get(FC, "/audit-logs", action="backup.created")["total"] == 0
    auditor = d9.get(AUDITOR, "/audit-logs", limit=200)
    assert sum(1 for r in auditor["items"] if r["company_id"] is None) == unscoped
    backups = d9.get(AUDITOR, "/audit-logs", action="backup.created")
    assert backups["total"] == 1 and backups["items"][0]["company_id"] is None
    scoped = d9.get(AUDITOR, "/audit-logs", company_id=d9.mcuk, limit=200)
    assert scoped["items"] and all(r["company_id"] == d9.mcuk for r in scoped["items"])
    # the MIEG controller cannot see them either
    assert d9.get(D9_OTHER_COMPANY_FC, "/audit-logs", action="backup.created")["total"] == 0


# --- the trail --------------------------------------------------------------------------------


def test_the_trail_of_a_record_is_oldest_first_with_actors(d9):
    test = d9.submitted_test(FC)
    d9.post(D9_ROLE_USERS["FD"], f"/control-tests/{test['id']}/signoff", {})
    trail = d9.get(AUDITOR, "/audit-trail", entity_type="control_test", entity_id=str(test["id"]))
    assert trail["entity_type"] == "control_test" and trail["entity_id"] == str(test["id"])
    assert [r["action"] for r in trail["items"]] == [
        "control_test.created",
        "control_test.evidence_added",
        "control_test.submitted",
        "control_test.signed_off",
    ]
    assert [r["actor"]["id"] for r in trail["items"]] == [
        d9.env.user_ids[u] for u in (FC, FC, FC, D9_ROLE_USERS["FD"])
    ]
    ids = [r["id"] for r in trail["items"]]
    assert ids == sorted(ids) and trail["total"] == 4
    assert (
        d9.get(FC, "/audit-trail", entity_type="control_test", entity_id=str(test["id"]))["total"]
        == 4
    )
    narrowed = d9.get(
        FC,
        "/audit-trail",
        entity_type="control_test",
        entity_id=str(test["id"]),
        company_id=d9.mcuk,
    )
    assert narrowed["total"] == 4


def test_the_trail_hides_another_companys_rows_and_validates_input(d9):
    test = d9.manual_test(FC)
    entity = {"entity_type": "control_test", "entity_id": str(test["id"])}
    hidden = d9.get(D9_OTHER_COMPANY_FC, "/audit-trail", **entity)
    assert hidden["items"] == [] and hidden["total"] == 0
    assert (
        d9.call(
            D9_OTHER_COMPANY_FC, "GET", "/audit-trail", company_id=d9.mcuk, **entity
        ).status_code
        == 404
    )
    unknown = d9.get(FC, "/audit-trail", entity_type="control_test", entity_id="999999")
    assert unknown["items"] == []
    bad = (
        {"entity_type": "control_test"},
        {"entity_id": "1"},
        {"entity_type": "", "entity_id": "1"},
        {"entity_type": "x" * 61, "entity_id": "1"},
    )
    for params in bad:
        assert d9.call(FC, "GET", "/audit-trail", **params).status_code == 422, params


# --- the export -------------------------------------------------------------------------------


def parse(response) -> list[dict]:
    return list(csv.DictReader(io.StringIO(response.text)))


def test_the_export_is_a_csv_of_the_same_rows_and_writes_its_own_audit_row(d9):
    seed_activity(d9)
    viewer = d9.get(FC, "/audit-logs", company_id=d9.mcuk, limit=200)
    before = len(rows_of(d9.env))
    response = d9.call(FC, "GET", "/audit-logs/export", company_id=d9.mcuk)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="audit-log.csv"'
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.text.splitlines()[0] == HEADER
    rows = parse(response)
    assert [int(r["id"]) for r in rows] == [r["id"] for r in viewer["items"]]
    assert (
        response.headers["x-row-count"] == str(len(rows))
        and response.headers["x-truncated"] == "false"
    )
    assert {r["company_id"] for r in rows} == {str(d9.mcuk)}
    created = next(r for r in rows if r["action"] == "control_test.created")
    assert created["actor_user_id"] == str(d9.env.user_ids[FC])
    assert (
        '"control": "KC2"' in created["detail_json"] or '"control":"KC2"' in created["detail_json"]
    )
    after = rows_of(d9.env)
    assert len(after) == before + 1
    export_row = after[-1]
    assert export_row.action == "audit_log.exported" and export_row.entity_type == "audit_log"
    assert export_row.actor_user_id == d9.env.user_ids[FC] and export_row.company_id == d9.mcuk
    assert str(export_row.id) not in {r["id"] for r in rows}  # the export row is not in its file
    filtered = d9.call(
        FC, "GET", "/audit-logs/export", company_id=d9.mcuk, action="control_test.created"
    )
    assert [r["action"] for r in parse(filtered)] == ["control_test.created"]


def test_the_auditor_exports_everything_including_rows_with_no_company(d9):
    seed_activity(d9)
    d9.post(SYS_ADMIN, "/backups", None, 201)
    response = d9.call(AUDITOR, "GET", "/audit-logs/export")
    rows = parse(response)
    assert any(r["company_id"] == "" for r in rows) and any(
        r["company_id"] == str(d9.mieg) for r in rows
    )
    assert d9.call(FC, "GET", "/audit-logs/export").status_code == 200
    mine = parse(d9.call(FC, "GET", "/audit-logs/export"))
    assert all(r["company_id"] != "" for r in mine)


def test_an_export_with_a_bad_range_is_a_422_and_writes_nothing(d9):
    d9.get(FC, "/audit-logs")  # signs in (a login is itself audited)
    before = len(rows_of(d9.env))
    response = d9.call(
        FC, "GET", "/audit-logs/export", date_from="2026-12-31", date_to="2026-01-01"
    )
    assert response.status_code == 422 and code(response) == "invalid_date_range"
    assert len(rows_of(d9.env)) == before


def test_there_is_no_route_that_changes_an_audit_row(d9):
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        for path in ("/audit-logs", "/audit-logs/1", "/audit-trail"):
            response = d9.call(AUDITOR, method, path, {})
            assert response.status_code in (404, 405), (method, path)
