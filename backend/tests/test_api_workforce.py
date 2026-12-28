"""Workforce API (Day 7): employees, salary changes, the overview and rule sets; security.

Runs on the real seed (250 employees, the stored rule set UK-ILLUSTRATIVE-2026) through HTTP with
the demo actors: lauren.nicholls (HR/Payroll) manages employees, richard.ashworth (FC) and the
auditor read pay, michael.brennan (PM) and hannah.doyle (PA) see name, role and cost centre only,
callum.reid (EMPLOYEE) sees only his own record. Figures and the scope warning come from the bar
YAML at run time.
"""

import api_factories
import bar_journeys
import pytest
from api_factories import make_user
from bar_journeys import G, api, call
from sqlalchemy import select

from app.models import AuditLog

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
HR = "lauren.nicholls"
FC = "richard.ashworth"
PM = "michael.brennan"
PA = "hannah.doyle"
AUDITOR = "samuel.fenwick"
EMPLOYEE = "callum.reid"
SCOPE = G["inputs"]["scope_warning"]


def get(ctx, user, path, **params):
    """A GET that must succeed (`api` reserves `status` for the expected HTTP status)."""
    response = call(ctx, user, "GET", path, **params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def ctx(d3_env):
    return api_factories.d4_context(d3_env)


def employees(ctx, user=HR, **params):
    return get(ctx, user, "/employees", company_id=ctx["company"], limit=200, **params)


def cost_centre(ctx, company_code="MCUK") -> dict:
    company = ctx["env"].company_ids[company_code]
    user = HR if company_code == "MCUK" else "stefan.kruger"
    return api(ctx, user, "GET", f"/companies/{company}/cost-centres")[0]


def new_employee_body(ctx, **overrides) -> dict:
    body = {
        "company_id": ctx["company"],
        "first_name": "Ada",
        "last_name": "Testington",
        "job_title": "Test Engineer",
        "cost_centre_id": cost_centre(ctx)["id"],
        "employment_type": "permanent",
        "pay_group": "UK-MONTHLY",
        "start_date": "2026-11-02",
        "annual_salary_minor": 4000000,
    }
    body.update(overrides)
    return body


def audit_rows(ctx, action: str) -> list[AuditLog]:
    with ctx["env"].session() as db:
        return list(db.scalars(select(AuditLog).where(AuditLog.action == action)))


# --- employees: read -------------------------------------------------------------------------


def test_250_employees_are_seeded_and_the_three_g_employees_are_in_the_demo_pay_group(ctx):
    mcuk = employees(ctx)
    assert mcuk["total"] == 150
    assert mcuk["pay_visible"] is True
    demo = employees(ctx, pay_group=bar_journeys.DEMO7["pay_group"])
    assert sorted(e["employee_number"] for e in demo["items"]) == sorted(
        e["id"] for e in G["inputs"]["employees"]
    )
    totals = 0
    for code in ("MCUK", "MIEG", "MPME"):
        company = ctx["env"].company_ids[code]
        page = api(ctx, AUDITOR, "GET", "/employees", company_id=company)
        totals += page["total"]
    assert totals == 250


def test_search_status_and_paging(ctx):
    by_number = employees(ctx, q="EMP-UK-0012")
    assert [e["employee_number"] for e in by_number["items"]] == ["EMP-UK-0012"]
    page = api(ctx, HR, "GET", "/employees", company_id=ctx["company"], limit=10, offset=140)
    assert len(page["items"]) == 10 and page["total"] == 150
    assert all(e["status"] == "leaver" for e in employees(ctx, status="leaver")["items"])
    assert (
        call(ctx, HR, "GET", "/employees", company_id=ctx["company"], q="a\x01b").status_code == 422
    )


def test_hr_finance_and_the_auditor_see_pay_but_pm_and_pa_see_name_role_and_cost_centre(ctx):
    for user in (HR, FC, AUDITOR):
        page = employees(ctx, user, q="EMP-UK-0012")
        item = page["items"][0]
        assert page["pay_visible"] is True and item["pay_visible"] is True
        assert item["annual_salary_minor"] == G["inputs"]["employees"][0]["annual_salary_minor"]
    for user in (PM, PA):
        page = employees(ctx, user, q="EMP-UK-0012")
        item = page["items"][0]
        assert page["pay_visible"] is False and item["pay_visible"] is False
        assert item["annual_salary_minor"] is None
        assert item["job_title"] and item["cost_centre"]["code"]
        detail = api(ctx, user, "GET", f"/employees/{item['id']}")
        assert detail["pay"] is None and detail["annual_salary_minor"] is None


def test_fm_holds_workforce_read_but_not_pay(ctx):
    page = employees(ctx, "james.holloway", q="EMP-UK-0012")
    assert page["pay_visible"] is False
    assert page["items"][0]["annual_salary_minor"] is None


def test_an_employee_sees_only_their_own_record(ctx):
    me = next(
        e
        for e in employees(ctx)["items"]
        if e["has_linked_user"] and e["full_name"] == "Callum Reid"
    )
    assert call(ctx, EMPLOYEE, "GET", "/employees", company_id=ctx["company"]).status_code == 403
    own = api(ctx, EMPLOYEE, "GET", f"/employees/{me['id']}")
    assert own["pay_visible"] is True and own["pay"] is not None
    assert own["annual_salary_minor"] == me["annual_salary_minor"]
    other = next(e for e in employees(ctx)["items"] if e["id"] != me["id"])
    refused = call(ctx, EMPLOYEE, "GET", f"/employees/{other['id']}")
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "forbidden"
    assert call(ctx, EMPLOYEE, "POST", "/employees", new_employee_body(ctx)).status_code == 403


def test_employees_me_returns_only_the_callers_own_record(ctx):
    me = next(
        e
        for e in employees(ctx)["items"]
        if e["has_linked_user"] and e["full_name"] == "Callum Reid"
    )
    mine = get(ctx, EMPLOYEE, "/employees/me", company_id=ctx["company"])
    assert mine == api(ctx, EMPLOYEE, "GET", f"/employees/{me['id']}")
    assert mine["id"] == me["id"] and mine["pay_visible"] is True and mine["pay"] is not None
    assert mine["allowed_actions"] == []
    assert mine["scope_warning"] == SCOPE
    assert api(ctx, EMPLOYEE, "GET", f"/employees/{me['id']}")["scope_warning"] == SCOPE
    assert api(ctx, HR, "GET", f"/employees/{me['id']}")["scope_warning"] == SCOPE
    assert api(ctx, PM, "GET", f"/employees/{me['id']}")["scope_warning"] is None
    assert isinstance(mine["pay"]["payslips"], list)
    # HR's own call never returns somebody else's record: no linked employee -> 404
    refused = call(ctx, HR, "GET", "/employees/me", company_id=ctx["company"])
    assert refused.status_code in (200, 404)
    if refused.status_code == 200:
        assert refused.json()["id"] != me["id"]


def test_employees_me_is_404_without_a_linked_employee_or_in_another_company(ctx):
    make_user(ctx["env"], "unlinked.fc", [("FC", "MCUK")])
    unlinked = call(ctx, "unlinked.fc", "GET", "/employees/me", company_id=ctx["company"])
    assert unlinked.status_code == 404
    assert unlinked.json()["detail"]["code"] == "not_found"
    mieg = ctx["env"].company_ids["MIEG"]
    assert call(ctx, EMPLOYEE, "GET", "/employees/me", company_id=mieg).status_code == 404
    assert call(ctx, EMPLOYEE, "GET", "/employees/me", company_id=999999).status_code == 404
    assert call(ctx, EMPLOYEE, "GET", "/employees/me").status_code == 422


def test_detail_carries_pay_elements_allocations_and_the_memo_label(ctx):
    summary = employees(ctx, q="EMP-UK-0047")["items"][0]
    detail = api(ctx, HR, "GET", f"/employees/{summary['id']}")
    kinds = {e["kind"] for e in detail["pay"]["pay_elements"]}
    assert kinds == {"allowance", "post_tax_deduction"}
    assert detail["pay"]["allocations"][0]["share"] == "100.00"
    assert "not posted" in detail["pay"]["allocation_label"].lower()
    assert detail["pay"]["payslips"] == []  # no run yet
    assert detail["pay_group_processed"] is False
    assert "not processed" in detail["pay_group_note"].lower()
    assert detail["allowed_actions"] == ["edit", "change_salary"]
    assert api(ctx, FC, "GET", f"/employees/{summary['id']}")["allowed_actions"] == []


def test_unknown_and_cross_company_employee_is_404(ctx):
    assert call(ctx, HR, "GET", "/employees/999999").status_code == 404
    make_user(ctx["env"], "eu.fc", [("FC", "MIEG")])
    assert call(ctx, "eu.fc", "GET", "/employees", company_id=ctx["company"]).status_code == 404
    mcuk_employee = employees(ctx)["items"][0]
    assert call(ctx, "eu.fc", "GET", f"/employees/{mcuk_employee['id']}").status_code == 404


def test_sys_admin_has_no_workforce_access(ctx):
    make_user(ctx["env"], "sys.admin", [("SYS_ADMIN", None)])
    for path in ("/employees", "/workforce", "/payroll-rule-sets"):
        assert call(ctx, "sys.admin", "GET", path, company_id=ctx["company"]).status_code == 403


# --- employees: write ------------------------------------------------------------------------


def test_hr_creates_an_employee_with_the_next_number_and_a_dated_salary(ctx):
    highest = max(int(e["employee_number"][-4:]) for e in employees(ctx)["items"])
    created = api(ctx, HR, "POST", "/employees", new_employee_body(ctx), 201)
    assert created["employee_number"] == f"EMP-UK-{highest + 1:04d}"
    assert created["status"] == "active"
    assert created["annual_salary_minor"] == 4000000
    assert created["department"]["id"] and created["cost_centre"]["id"]
    history = created["pay"]["salary_history"]
    assert [(h["annual_salary_minor"], h["effective_from"]) for h in history] == [
        (4000000, "2026-11-02")
    ]
    assert employees(ctx)["total"] == 151
    (row,) = audit_rows(ctx, "employee.created")
    assert row.entity_id == str(created["id"])


def test_employee_numbers_are_never_reused(ctx):
    first = api(ctx, HR, "POST", "/employees", new_employee_body(ctx), 201)
    second = api(ctx, HR, "POST", "/employees", new_employee_body(ctx, first_name="Bea"), 201)
    assert first["employee_number"] != second["employee_number"]


def test_create_validation(ctx):
    mieg_centre = cost_centre(ctx, "MIEG")
    refused = call(
        ctx, HR, "POST", "/employees", new_employee_body(ctx, cost_centre_id=mieg_centre["id"])
    )
    assert (refused.status_code, refused.json()["detail"]["code"]) == (422, "invalid_cost_centre")
    manager = employees(ctx)["items"][0]
    other_company = api(
        ctx, AUDITOR, "GET", "/employees", company_id=ctx["env"].company_ids["MIEG"]
    )["items"][0]
    refused = call(
        ctx, HR, "POST", "/employees",
        new_employee_body(ctx, line_manager_employee_id=other_company["id"]),
    )  # fmt: skip
    assert refused.json()["detail"]["code"] == "invalid_line_manager"
    ok = api(
        ctx,
        HR,
        "POST",
        "/employees",
        new_employee_body(ctx, line_manager_employee_id=manager["id"]),
        201,
    )
    assert ok["line_manager"]["id"] == manager["id"]
    taken = ctx["env"].user_ids[EMPLOYEE]
    refused = call(ctx, HR, "POST", "/employees", new_employee_body(ctx, user_id=taken))
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "user_already_linked")
    blank = call(ctx, HR, "POST", "/employees", new_employee_body(ctx, first_name="  "))
    assert blank.status_code == 422
    assert (
        call(
            ctx, HR, "POST", "/employees", new_employee_body(ctx, annual_salary_minor=0)
        ).status_code
        == 422
    )
    unknown = call(ctx, HR, "POST", "/employees", {**new_employee_body(ctx), "company_id": 999999})
    assert unknown.status_code == 404


def test_only_hr_manages_employees(ctx):
    target = employees(ctx)["items"][0]
    for user in (FC, PM, PA, AUDITOR, "james.holloway"):
        assert call(ctx, user, "POST", "/employees", new_employee_body(ctx)).status_code == 403, (
            user
        )
        assert (
            call(ctx, user, "PUT", f"/employees/{target['id']}", {"job_title": "X"}).status_code
            == 403
        )
        assert call(
            ctx, user, "POST", f"/employees/{target['id']}/salary",
            {"annual_salary_minor": 1, "effective_from": "2026-12-01"},
        ).status_code == 403  # fmt: skip


def test_edit_audits_the_change_and_a_leaver_needs_a_date(ctx):
    target = api(ctx, HR, "POST", "/employees", new_employee_body(ctx), 201)
    edited = api(
        ctx, HR, "PUT", f"/employees/{target['id']}", {"job_title": "Senior Test Engineer"}
    )
    assert edited["job_title"] == "Senior Test Engineer"
    (row,) = audit_rows(ctx, "employee.updated")
    assert "Senior Test Engineer" in row.detail_json
    refused = call(ctx, HR, "PUT", f"/employees/{target['id']}", {"status": "leaver"})
    assert (refused.status_code, refused.json()["detail"]["code"]) == (422, "leave_date_required")
    left = api(
        ctx, HR, "PUT", f"/employees/{target['id']}",
        {"status": "leaver", "leave_date": "2026-11-20"},
    )  # fmt: skip
    assert left["status"] == "leaver" and left["allowed_actions"] == ["edit"]
    assert (
        call(ctx, HR, "PUT", f"/employees/{target['id']}", {"first_name": None}).status_code == 422
    )
    assert call(ctx, HR, "PUT", f"/employees/{target['id']}", {"nonsense": 1}).status_code == 422
    early = call(
        ctx,
        HR,
        "PUT",
        f"/employees/{target['id']}",
        {"leave_date": "2020-01-01", "status": "leaver"},
    )
    assert early.status_code == 422


def test_salary_change_is_history_audited_and_not_a_duplicate_date(ctx):
    target = api(ctx, HR, "POST", "/employees", new_employee_body(ctx), 201)
    changed = api(
        ctx, HR, "POST", f"/employees/{target['id']}/salary",
        {"annual_salary_minor": 4400000, "effective_from": "2026-12-01"}, 201,
    )  # fmt: skip
    assert [h["annual_salary_minor"] for h in changed["pay"]["salary_history"]] == [
        4400000,
        4000000,
    ]
    (row,) = audit_rows(ctx, "employee.salary_changed")
    assert "4400000" in row.detail_json and "4000000" in row.detail_json
    again = call(
        ctx, HR, "POST", f"/employees/{target['id']}/salary",
        {"annual_salary_minor": 4500000, "effective_from": "2026-12-01"},
    )  # fmt: skip
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "salary_exists")
    bad = call(
        ctx, HR, "POST", f"/employees/{target['id']}/salary",
        {"annual_salary_minor": 4500000, "effective_from": "2026-12-01T10:00"},
    )  # fmt: skip
    assert bad.status_code == 422
    api(
        ctx,
        HR,
        "PUT",
        f"/employees/{target['id']}",
        {"status": "leaver", "leave_date": "2026-12-05"},
    )
    leaver = call(
        ctx, HR, "POST", f"/employees/{target['id']}/salary",
        {"annual_salary_minor": 4600000, "effective_from": "2026-12-10"},
    )  # fmt: skip
    assert leaver.status_code == 409


# --- overview and rule sets ------------------------------------------------------------------


def test_workforce_overview_lists_employees_and_contractors_side_by_side(ctx):
    overview = api(ctx, PA, "GET", "/workforce", company_id=ctx["company"])
    assert overview["employees"]["total"] == 150
    groups = {g["pay_group"]: g for g in overview["employees"]["by_pay_group"]}
    assert groups[bar_journeys.DEMO7["pay_group"]]["employees"] == 3
    assert groups["UK-MONTHLY"]["employees"] == 147
    assert all(g["processed_in_demo"] is False for g in groups.values())
    assert all("not processed" in g["note"].lower() for g in groups.values())
    assert overview["contractors"] is not None
    codes = {c["code"] for c in overview["contractors"]["items"]}
    assert bar_journeys.B["inputs"]["contractor"]["code"] in codes
    assert "MCUK only" in overview["note"]
    assert call(ctx, EMPLOYEE, "GET", "/workforce", company_id=ctx["company"]).status_code == 403


def test_the_pay_group_becomes_processed_once_a_run_exists(ctx):
    bar_journeys.prepare_g_run(ctx)
    overview = api(ctx, HR, "GET", "/workforce", company_id=ctx["company"])
    groups = {g["pay_group"]: g for g in overview["employees"]["by_pay_group"]}
    assert groups[bar_journeys.DEMO7["pay_group"]]["processed_in_demo"] is True
    assert groups["UK-MONTHLY"]["processed_in_demo"] is False
    summary = employees(ctx, q="EMP-UK-0012")["items"][0]
    assert summary["pay_group_processed"] is True


def test_the_rule_set_page_is_read_only_and_carries_the_scope_warning(ctx):
    page = api(ctx, HR, "GET", "/payroll-rule-sets", company_id=ctx["company"])
    assert page["total"] == 1
    (rule_set,) = page["items"]
    assert rule_set["is_illustrative"] is True
    assert rule_set["in_use"] is False
    assert rule_set["scope_warning"] == SCOPE == page["scope_warning"]
    for user in (PM, EMPLOYEE):
        assert (
            call(ctx, user, "GET", "/payroll-rule-sets", company_id=ctx["company"]).status_code
            == 403
        )
    for method in ("POST", "PUT", "DELETE"):
        assert (
            call(ctx, HR, method, "/payroll-rule-sets", {}, company_id=ctx["company"]).status_code
            == 405
        )
