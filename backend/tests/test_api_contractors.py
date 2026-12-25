"""Contractors, assignments and timesheets API: permissions per role, per-company isolation, SoD
(recorder, named approver, self-bill preparer), status and validation errors, allowed_actions per
caller, pagination and search."""

import api_factories
import pytest
from api_factories import make_user

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
api = api_factories.api

CONTRACTOR = {
    "code": "CON-UK-TESTCO",
    "name": "Test Contractor Ltd",
    "contact_name": "A Contact",
    "engagement_type": "limited_company",
    "currency_code": "GBP",
    "payment_terms_days": 30,
}
WEEKS = ("2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26")


def bar_assignment(api):
    found = api.get(
        "hannah.doyle", "/contractor-assignments", company_id=api.mcuk, search="ASG-UK-2026-031"
    )
    return found["items"][0]


def timesheet_body(api, assignment, *, hours=("40.00",) * 4, number=None, weeks=WEEKS, **extra):
    body = {
        "company_id": api.mcuk,
        "assignment_id": assignment["id"],
        "period_start": weeks[0],
        "period_end": "2026-11-01",
        "submitted_date": "2026-11-02",
        "lines": [{"week_start": w, "hours": h} for w, h in zip(weeks, hours, strict=False)],
        **extra,
    }
    if number:
        body["number"] = number
    return body


def record(api, assignment, user="hannah.doyle", **kwargs):
    return api.ok(user, "POST", "/timesheets", timesheet_body(api, assignment, **kwargs), 201)


def approve_body(sheet, approved_centi, reason="20 hours not on the site records"):
    lines = [
        {"line_id": line["id"], "hours_approved_centi": centi}
        for line, centi in zip(sheet["lines"], approved_centi, strict=True)
    ]
    return {"lines": lines, "dispute_reason": reason}


# --- contractors ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("hannah.doyle", 200),
        ("michael.brennan", 200),
        ("sophie.hartley", 200),
        ("lauren.nicholls", 200),
        ("samuel.fenwick", 200),
        ("james.holloway", 200),
        ("emma.whitfield", 403),
        ("harriet.lowe", 403),
        ("callum.reid", 403),
        ("daniel.pryor", 403),
    ],
)
def test_contractor_reads_follow_contractors_read(api, user, status):
    assert api.call(user, "GET", "/contractors", company_id=api.mcuk).status_code == status
    assert (
        api.call(user, "GET", "/contractor-assignments", company_id=api.mcuk).status_code == status
    )
    assert api.call(user, "GET", "/timesheets", company_id=api.mcuk).status_code == status


def test_contractor_list_search_paging_and_detail(api):
    page = api.get("hannah.doyle", "/contractors", company_id=api.mcuk, limit=4)
    assert len(page["items"]) == 4 and page["total"] > 4
    found = api.get("hannah.doyle", "/contractors", company_id=api.mcuk, search="okafor")
    assert [c["code"] for c in found["items"]] == ["CON-UK-OKAFOR"]
    detail = api.get("hannah.doyle", f"/contractors/{found['items'][0]['id']}")
    assert detail["assignments"][0]["assignment_number"] == "ASG-UK-2026-031"
    assert detail["assignments"][0]["approver"]["full_name"] == "Michael Brennan"
    assert detail["open_documents"] == [] and detail["balances"] == []
    assert detail["allowed_actions"] == ["edit"]
    assert api.get("michael.brennan", f"/contractors/{detail['id']}")["allowed_actions"] == []
    for params in ({"limit": 0}, {"limit": 201}, {"offset": -3}, {"status": "x"}):
        assert (
            api.call(
                "hannah.doyle", "GET", "/contractors", company_id=api.mcuk, **params
            ).status_code
            == 422
        )


def test_contractor_create_and_update_permissions_and_rules(api):
    body = {"company_id": api.mcuk, **CONTRACTOR}
    for user in ("sophie.hartley", "michael.brennan", "samuel.fenwick", "richard.ashworth"):
        assert api.err(user, "POST", "/contractors", body) == "forbidden"
    created = api.ok("lauren.nicholls", "POST", "/contractors", body, 201)
    assert created["engagement_type"] == "limited_company" and created["assignments"] == []
    assert api.err("hannah.doyle", "POST", "/contractors", body, 409) == "code_in_use"
    updated = api.ok(
        "hannah.doyle",
        "PUT",
        f"/contractors/{created['id']}",
        {"engagement_type": "sole_trader", "contact_name": None, "payment_terms_days": 14},
    )
    assert updated["engagement_type"] == "sole_trader" and updated["contact_name"] is None
    assert (
        api.err("sophie.hartley", "PUT", f"/contractors/{created['id']}", {"name": "X Ltd"})
        == "forbidden"
    )
    code = api.err(
        "hannah.doyle", "PUT", f"/contractors/{created['id']}", {"code": "CON-UK-NEWCD"}, 422
    )
    assert code == "immutable_field"
    okafor = api.get("hannah.doyle", "/contractors", company_id=api.mcuk, search="OKAFOR")["items"][
        0
    ]
    assert (
        api.err(
            "hannah.doyle", "PUT", f"/contractors/{okafor['id']}", {"currency_code": "EUR"}, 409
        )
        == "currency_locked"
    )


@pytest.mark.parametrize(
    "patch",
    [
        {"code": "CON-uk-bad"},
        {"code": "SUP-UK-TESTCO"},
        {"engagement_type": "employee"},
        {"payment_terms_days": 500},
        {"currency_code": "gbp"},
        {"name": "x" * 201},
        {"contact_name": "bad\x00"},
        {"extra": 1},
    ],
)
def test_contractor_create_validation_is_a_422(api, patch):
    body = {"company_id": api.mcuk, **CONTRACTOR, **patch}
    assert api.call("hannah.doyle", "POST", "/contractors", body).status_code == 422


def test_contractor_unknown_currency_and_isolation(api):
    body = {"company_id": api.mcuk, **CONTRACTOR, "currency_code": "XXX"}
    assert api.err("hannah.doyle", "POST", "/contractors", body, 422) == "unknown_currency"
    okafor = api.get("hannah.doyle", "/contractors", company_id=api.mcuk, search="OKAFOR")["items"][
        0
    ]
    assert api.err("julia.neumann", "GET", f"/contractors/{okafor['id']}", None, 404) == "not_found"
    assert (
        api.err("julia.neumann", "GET", "/contractors", None, 404, company_id=api.mcuk)
        == "not_found"
    )
    assert (
        api.err(
            "julia.neumann", "POST", "/contractors", {"company_id": api.mcuk, **CONTRACTOR}, 404
        )
        == "not_found"
    )
    assert api.get("nicholas.ashdown", f"/contractors/{okafor['id']}")["code"] == "CON-UK-OKAFOR"


# --- assignments ----------------------------------------------------------------------------


def assignment_body(api, **extra):
    return {
        "company_id": api.mcuk,
        "contractor_code": "CON-UK-OKAFOR",
        "project_code": "TIU",
        "description": "second assignment",
        "start_date": "2026-09-01",
        "end_date": "2026-12-18",
        "hourly_rate_minor": 7000,
        "approver_username": "michael.brennan",
        **extra,
    }


def test_assignment_create_update_and_approver_rules(api):
    created = api.ok("hannah.doyle", "POST", "/contractor-assignments", assignment_body(api), 201)
    assert created["assignment_number"].startswith("ASG-UK-2026-")
    assert created["approver"]["full_name"] == "Michael Brennan" and created["status"] == "active"
    assert created["project"]["code"] == "TIU" and created["currency_code"] == "GBP"
    by_id = api.ok(
        "james.holloway",
        "POST",
        "/contractor-assignments",
        assignment_body(
            api, approver_username=None, approver_user_id=api.env.user_ids["rachel.stanton"]
        ),
        201,
    )
    assert by_id["approver"]["full_name"] == "Rachel Stanton"
    assert (
        api.err(
            "hannah.doyle",
            "POST",
            "/contractor-assignments",
            assignment_body(api, approver_username="sophie.hartley"),
            422,
        )
        == "approver_lacks_permission"
    )
    both = assignment_body(api, approver_user_id=api.env.user_ids["rachel.stanton"])
    assert (
        api.err("hannah.doyle", "POST", "/contractor-assignments", both, 422) == "invalid_approver"
    )
    assert (
        api.err(
            "hannah.doyle",
            "POST",
            "/contractor-assignments",
            assignment_body(api, approver_username="nobody.here"),
            422,
        )
        == "unknown_approver"
    )
    assert (
        api.err(
            "hannah.doyle",
            "POST",
            "/contractor-assignments",
            assignment_body(api, end_date="2026-08-01"),
            422,
        )
        == "invalid_dates"
    )
    assert (
        api.err(
            "hannah.doyle",
            "POST",
            "/contractor-assignments",
            assignment_body(api, project_code="NOPE"),
            422,
        )
        == "unknown_project"
    )
    assert (
        api.err(
            "hannah.doyle",
            "POST",
            "/contractor-assignments",
            assignment_body(api, contractor_code="CON-UK-NOSUCH"),
            422,
        )
        == "unknown_contractor"
    )
    bad_number = assignment_body(api, assignment_number="ASG-UK-26-1")
    assert (
        api.call("hannah.doyle", "POST", "/contractor-assignments", bad_number).status_code == 422
    )
    for user in ("sophie.hartley", "michael.brennan", "samuel.fenwick"):
        assert api.err(user, "POST", "/contractor-assignments", assignment_body(api)) == "forbidden"
    assert (
        api.err("julia.neumann", "POST", "/contractor-assignments", assignment_body(api), 404)
        == "not_found"
    )
    changed = api.ok(
        "hannah.doyle",
        "PUT",
        f"/contractor-assignments/{created['id']}",
        {
            "description": "renamed",
            "approver_username": "rachel.stanton",
            "hourly_rate_minor": 7500,
        },
    )
    assert changed["description"] == "renamed" and changed["hourly_rate_minor"] == 7500
    assert changed["approver"]["full_name"] == "Rachel Stanton"
    ended = api.ok(
        "hannah.doyle", "PUT", f"/contractor-assignments/{created['id']}", {"status": "ended"}
    )
    assert ended["status"] == "ended"
    paused = api.call(
        "hannah.doyle", "PUT", f"/contractor-assignments/{created['id']}", {"status": "paused"}
    )
    assert paused.status_code == 422


def test_assignment_dates_and_rate_lock_once_timesheets_exist(api):
    assignment = bar_assignment(api)
    record(api, assignment)
    code = api.err(
        "hannah.doyle",
        "PUT",
        f"/contractor-assignments/{assignment['id']}",
        {"hourly_rate_minor": 9000},
        409,
    )
    assert code == "assignment_in_use"
    assert (
        api.ok(
            "hannah.doyle",
            "PUT",
            f"/contractor-assignments/{assignment['id']}",
            {"description": "still fine"},
        )["description"]
        == "still fine"
    )
    assert (
        api.err(
            "sophie.hartley",
            "PUT",
            f"/contractor-assignments/{assignment['id']}",
            {"description": "x"},
        )
        == "forbidden"
    )
    assert (
        api.err(
            "julia.neumann",
            "PUT",
            f"/contractor-assignments/{assignment['id']}",
            {"description": "x"},
            404,
        )
        == "not_found"
    )


def test_assignment_list_filters_search_paging_and_isolation(api):
    listed = api.get("hannah.doyle", "/contractor-assignments", company_id=api.mcuk, limit=3)
    assert len(listed["items"]) == 3 and listed["total"] > 3
    one = api.get(
        "michael.brennan", "/contractor-assignments", company_id=api.mcuk, search="okafor"
    )
    assert [a["assignment_number"] for a in one["items"]] == ["ASG-UK-2026-031"]
    only = api.get(
        "hannah.doyle",
        "/contractor-assignments",
        company_id=api.mcuk,
        contractor_id=one["items"][0]["contractor"]["id"],
    )
    assert only["total"] == 1
    assert (
        api.get("hannah.doyle", "/contractor-assignments", company_id=api.mcuk, status="ended")[
            "total"
        ]
        >= 0
    )
    assert (
        api.err(
            "julia.neumann", "GET", f"/contractor-assignments/{one['items'][0]['id']}", None, 404
        )
        == "not_found"
    )


# --- timesheets -----------------------------------------------------------------------------


def test_record_shows_hours_as_two_decimal_strings_and_hundredths(api):
    assignment = bar_assignment(api)
    sheet = record(api, assignment, number="TS-UK-2026-0900")
    assert sheet["timesheet_number"] == "TS-UK-2026-0900" and sheet["status"] == "submitted"
    assert sheet["hours_submitted"] == "160.00" and sheet["hours_submitted_centi"] == 16000
    assert sheet["hours_approved"] is None and sheet["hours_disputed"] is None
    assert [line["hours"] for line in sheet["lines"]] == ["40.00"] * 4
    assert sheet["lines"][0]["hours_centi"] == 4000 and sheet["lines"][0]["hours_approved"] is None
    assert sheet["submitted_value_minor"] == 1000000 and sheet["approved_payable_minor"] == 0
    assert sheet["assignment"]["assignment_number"] == "ASG-UK-2026-031"
    assert sheet["assignment"]["contractor"]["code"] == "CON-UK-OKAFOR"
    assert sheet["recorded_by"]["full_name"] == "Hannah Doyle" and sheet["self_bill"] is None


def test_timesheet_numbers_are_assigned_in_series_and_validated(api):
    assignment = bar_assignment(api)
    first = record(api, assignment, weeks=WEEKS[:1], hours=("8.00",), period_end="2026-10-11")
    assert first["timesheet_number"].startswith("TS-UK-2026-")
    assert (
        api.err(
            "hannah.doyle",
            "POST",
            "/timesheets",
            timesheet_body(
                api,
                assignment,
                number="TS-1",
                weeks=WEEKS[1:2],
                hours=("8",),
                period_end="2026-10-18",
            ),
            422,
        )
        == "invalid_number"
    )
    taken = timesheet_body(
        api,
        assignment,
        number=first["timesheet_number"],
        weeks=WEEKS[1:2],
        hours=("8",),
        period_end="2026-10-18",
    )
    assert api.err("hannah.doyle", "POST", "/timesheets", taken, 409) == "number_in_use"


def test_record_validation_and_status_errors(api):
    assignment = bar_assignment(api)
    outside = timesheet_body(
        api, assignment, weeks=("2026-08-24",), hours=("10.00",), period_end="2026-08-30"
    )
    assert api.err("hannah.doyle", "POST", "/timesheets", outside, 422) == "outside_assignment"
    too_many = timesheet_body(api, assignment, hours=("169.00", "1", "1", "1"))
    assert api.call("hannah.doyle", "POST", "/timesheets", too_many).status_code == 422
    for bad in ("40.005", "-1", "abc", "", "1e3", "1000"):
        body = timesheet_body(api, assignment, hours=(bad, "1", "1", "1"))
        assert api.call("hannah.doyle", "POST", "/timesheets", body).status_code == 422
    both = timesheet_body(api, assignment)
    both["lines"][0]["hours_centi"] = 4000
    assert api.call("hannah.doyle", "POST", "/timesheets", both).status_code == 422
    duplicate_week = timesheet_body(api, assignment, weeks=(WEEKS[0], WEEKS[0]), hours=("1", "2"))
    assert api.err("hannah.doyle", "POST", "/timesheets", duplicate_week, 422) == "duplicate_week"
    assert (
        api.call(
            "hannah.doyle", "POST", "/timesheets", {**timesheet_body(api, assignment), "lines": []}
        ).status_code
        == 422
    )
    record(api, assignment)
    assert (
        api.err("hannah.doyle", "POST", "/timesheets", timesheet_body(api, assignment), 409)
        == "overlapping_timesheet"
    )
    missing = timesheet_body(api, assignment)
    missing["assignment_id"] = 999999
    assert api.err("hannah.doyle", "POST", "/timesheets", missing, 404) == "unknown_assignment"


def test_record_permissions_and_isolation(api):
    assignment = bar_assignment(api)
    body = timesheet_body(api, assignment)
    for user in (
        "michael.brennan",
        "james.holloway",
        "samuel.fenwick",
        "richard.ashworth",
        "emma.whitfield",
    ):
        assert api.err(user, "POST", "/timesheets", body) == "forbidden"
    assert (
        api.ok("sophie.hartley", "POST", "/timesheets", body, 201)["recorded_by"]["full_name"]
        == "Sophie Hartley"
    )
    assert api.err("julia.neumann", "POST", "/timesheets", body, 404) == "not_found"
    mismatch = {**body, "company_id": api.mieg}
    assert api.err("florian.schafer", "POST", "/timesheets", mismatch, 404) == "unknown_assignment"


def test_allowed_actions_follow_status_person_and_permission(api):
    assignment = bar_assignment(api)
    sheet = record(api, assignment)
    path = f"/timesheets/{sheet['id']}"
    assert api.get("michael.brennan", path)["allowed_actions"] == ["approve", "reject"]
    for user in (
        "hannah.doyle",
        "james.holloway",
        "sophie.hartley",
        "richard.ashworth",
        "samuel.fenwick",
    ):
        assert api.get(user, path)["allowed_actions"] == []
    approved = api.post(
        "michael.brennan", f"{path}/approve", approve_body(sheet, [4000, 4000, 2000, 4000])
    )
    assert approved["allowed_actions"] == []
    assert api.get("sophie.hartley", path)["allowed_actions"] == ["self_bill"]
    assert api.get("hannah.doyle", path)["allowed_actions"] == []  # no ap.invoices.prepare
    api.post("sophie.hartley", f"{path}/self-bill", {"invoice_date": "2026-11-03"}, 201)
    assert api.get("sophie.hartley", path)["allowed_actions"] == []


def test_approval_with_disputed_hours_and_the_payable_split(api):
    assignment = bar_assignment(api)
    sheet = record(api, assignment)
    approved = api.post(
        "michael.brennan",
        f"/timesheets/{sheet['id']}/approve",
        approve_body(sheet, [4000, 4000, 2000, 4000]),
    )
    assert approved["status"] == "partially_approved"
    assert (approved["hours_approved"], approved["hours_disputed"]) == ("140.00", "20.00")
    assert (
        approved["approved_payable_minor"] == 875000 and approved["disputed_value_minor"] == 125000
    )
    assert [line["hours_disputed"] for line in approved["lines"]] == [
        "0.00",
        "0.00",
        "20.00",
        "0.00",
    ]
    assert approved["dispute_reason"] and approved["approved_by"]["full_name"] == "Michael Brennan"
    full = record(api, assignment, weeks=("2026-11-02",), hours=("40.00",), period_end="2026-11-08")
    done = api.post(
        "michael.brennan",
        f"/timesheets/{full['id']}/approve",
        {"lines": [{"line_id": full["lines"][0]["id"], "hours_approved": "40.00"}]},
    )
    assert (
        done["status"] == "approved"
        and done["hours_disputed"] == "0.00"
        and done["dispute_reason"] is None
    )


def test_approval_rules_named_approver_recorder_reason_and_hours(api):
    assignment = bar_assignment(api)
    sheet = record(api, assignment)
    path = f"/timesheets/{sheet['id']}"
    body = approve_body(sheet, [4000, 4000, 2000, 4000])
    assert api.err("james.holloway", "POST", f"{path}/approve", body) == "not_named_approver"
    for user in ("hannah.doyle", "sophie.hartley", "samuel.fenwick", "emma.whitfield"):
        assert api.err(user, "POST", f"{path}/approve", body) == "forbidden"
    assert api.err("julia.neumann", "POST", f"{path}/approve", body, 404) == "not_found"
    assert (
        api.err("michael.brennan", "POST", f"{path}/approve", {**body, "dispute_reason": None}, 422)
        == "dispute_reason_required"
    )
    short = {**body, "dispute_reason": "abcd"}
    assert api.err("michael.brennan", "POST", f"{path}/approve", short, 422) == "invalid_text"
    over = approve_body(sheet, [4001, 4000, 2000, 4000])
    assert api.err("michael.brennan", "POST", f"{path}/approve", over, 422) == "invalid_hours"
    assert (
        api.err(
            "michael.brennan",
            "POST",
            f"{path}/approve",
            {"lines": body["lines"][:2], "dispute_reason": "not all"},
            422,
        )
        == "lines_missing"
    )
    nothing = approve_body(sheet, [0, 0, 0, 0])
    assert api.err("michael.brennan", "POST", f"{path}/approve", nothing, 422) == "nothing_approved"
    unknown = {
        "lines": [{"line_id": 999999, "hours_approved_centi": 1}] + body["lines"][1:],
        "dispute_reason": "unknown line",
    }
    assert api.err("michael.brennan", "POST", f"{path}/approve", unknown, 422) == "unknown_line"
    for bad in (
        {"lines": [], "dispute_reason": "none"},
        {"lines": [{"line_id": sheet["lines"][0]["id"]}]},
        {
            "lines": [
                {
                    "line_id": sheet["lines"][0]["id"],
                    "hours_approved": "1",
                    "hours_approved_centi": 100,
                }
            ]
        },
        {"lines": [{"line_id": sheet["lines"][0]["id"], "hours_approved": "1.234"}]},
    ):
        assert api.call("michael.brennan", "POST", f"{path}/approve", bad).status_code == 422
    assert api.get("michael.brennan", path)["status"] == "submitted"
    api.post("michael.brennan", f"{path}/approve", body)
    assert api.err("michael.brennan", "POST", f"{path}/approve", body, 409) == "invalid_status"
    assert (
        api.err("michael.brennan", "POST", f"{path}/reject", {"reason": "too late"}, 409)
        == "invalid_status"
    )


def test_recorder_who_is_also_the_named_approver_cannot_decide_their_own_timesheet(api):
    make_user(api.env, "dual.ts", [("PROJECT_MANAGER", "MCUK"), ("PROJECT_ACCOUNTANT", "MCUK")])
    assignment = api.ok(
        "hannah.doyle",
        "POST",
        "/contractor-assignments",
        assignment_body(api, approver_username="dual.ts"),
        201,
    )
    sheet = record(api, assignment, user="dual.ts")
    assert api.get("dual.ts", f"/timesheets/{sheet['id']}")["allowed_actions"] == []
    body = approve_body(sheet, [4000, 4000, 4000, 4000], reason=None)
    assert (
        api.err("dual.ts", "POST", f"/timesheets/{sheet['id']}/approve", body)
        == "segregation_of_duties"
    )
    assert (
        api.err("dual.ts", "POST", f"/timesheets/{sheet['id']}/reject", {"reason": "my own"})
        == "segregation_of_duties"
    )


def test_reject_disputes_every_hour_and_blocks_self_billing(api):
    assignment = bar_assignment(api)
    sheet = record(api, assignment)
    path = f"/timesheets/{sheet['id']}"
    assert (
        api.err("hannah.doyle", "POST", f"{path}/reject", {"reason": "not worked"}) == "forbidden"
    )
    assert (
        api.call("michael.brennan", "POST", f"{path}/reject", {"reason": "no"}).status_code == 422
    )
    rejected = api.ok("michael.brennan", "POST", f"{path}/reject", {"reason": "not worked"})
    assert rejected["status"] == "rejected"
    assert (rejected["hours_approved"], rejected["hours_disputed"]) == ("0.00", "160.00")
    assert rejected["dispute_reason"] == "not worked" and rejected["approved_payable_minor"] == 0
    assert (
        api.err("sophie.hartley", "POST", f"{path}/self-bill", {"invoice_date": "2026-11-03"}, 409)
        == "invalid_status"
    )
    assert api.get("sophie.hartley", path)["allowed_actions"] == []


def test_self_bill_is_for_approved_hours_once_and_never_by_the_approver(api):
    assignment = bar_assignment(api)
    sheet = record(api, assignment)
    path = f"/timesheets/{sheet['id']}"
    assert (
        api.err("sophie.hartley", "POST", f"{path}/self-bill", {"invoice_date": "2026-11-03"}, 409)
        == "invalid_status"
    )
    api.post("michael.brennan", f"{path}/approve", approve_body(sheet, [4000, 4000, 2000, 4000]))
    for user in ("michael.brennan", "hannah.doyle", "samuel.fenwick", "richard.ashworth"):
        assert (
            api.err(user, "POST", f"{path}/self-bill", {"invoice_date": "2026-11-03"})
            == "forbidden"
        )
    assert (
        api.err("julia.neumann", "POST", f"{path}/self-bill", {"invoice_date": "2026-11-03"}, 404)
        == "not_found"
    )
    bill = api.post("sophie.hartley", f"{path}/self-bill", {"invoice_date": "2026-11-03"}, 201)
    assert bill["invoice_type"] == "self_billed" and bill["status"] == "draft"
    assert bill["total_minor"] == 875000 and bill["lines"][0]["quantity"] == "140.00"
    assert (
        bill["lines"][0]["account"]["code"] == "5200"
        and bill["lines"][0]["project"]["code"] == "LCT"
    )
    assert bill["counterparty"] == {
        "type": "contractor",
        "id": bill["counterparty"]["id"],
        "code": "CON-UK-OKAFOR",
        "name": "Okafor Site Services Ltd",
    }
    assert bill["timesheet"]["number"] == sheet["timesheet_number"]
    assert bill["supplier_invoice_number"].startswith("SB-UK-2026-")
    assert (
        api.err("sophie.hartley", "POST", f"{path}/self-bill", {"invoice_date": "2026-11-03"}, 409)
        == "self_bill_exists"
    )
    after = api.get("hannah.doyle", path)
    assert after["self_bill"] == {
        "id": bill["id"],
        "number": bill["supplier_invoice_number"],
        "status": "draft",
    }


def test_the_approver_cannot_prepare_the_self_bill_even_with_the_permission(api):
    make_user(api.env, "dual.sb", [("PROJECT_MANAGER", "MCUK"), ("AP_OFFICER", "MCUK")])
    assignment = api.ok(
        "hannah.doyle",
        "POST",
        "/contractor-assignments",
        assignment_body(api, approver_username="dual.sb"),
        201,
    )
    sheet = record(api, assignment)
    api.post(
        "dual.sb",
        f"/timesheets/{sheet['id']}/approve",
        approve_body(sheet, [4000, 4000, 4000, 2000]),
    )
    assert api.get("dual.sb", f"/timesheets/{sheet['id']}")["allowed_actions"] == []
    code = api.err(
        "dual.sb", "POST", f"/timesheets/{sheet['id']}/self-bill", {"invoice_date": "2026-11-03"}
    )
    assert code == "segregation_of_duties"


def test_timesheet_list_filters_search_paging_and_isolation(api):
    assignment = bar_assignment(api)
    first = record(api, assignment)
    api.post(
        "michael.brennan",
        f"/timesheets/{first['id']}/approve",
        approve_body(first, [4000] * 4, reason=None),
    )
    record(api, assignment, weeks=("2026-11-02",), hours=("8.00",), period_end="2026-11-08")
    listed = api.get("hannah.doyle", "/timesheets", company_id=api.mcuk)
    assert listed["total"] == 2
    assert [
        s["status"]
        for s in api.get("hannah.doyle", "/timesheets", company_id=api.mcuk, status="approved")[
            "items"
        ]
    ] == ["approved"]
    assert (
        api.get("hannah.doyle", "/timesheets", company_id=api.mcuk, search="okafor")["total"] == 2
    )
    assert (
        api.get("hannah.doyle", "/timesheets", company_id=api.mcuk, search="ASG-UK-2026-031")[
            "total"
        ]
        == 2
    )
    assert (
        api.get("hannah.doyle", "/timesheets", company_id=api.mcuk, search="nobody")["total"] == 0
    )
    assert (
        api.get("hannah.doyle", "/timesheets", company_id=api.mcuk, assignment_id=assignment["id"])[
            "total"
        ]
        == 2
    )
    page = api.get("hannah.doyle", "/timesheets", company_id=api.mcuk, limit=1, offset=1)
    assert len(page["items"]) == 1 and page["total"] == 2
    assert api.err("julia.neumann", "GET", f"/timesheets/{first['id']}", None, 404) == "not_found"
    assert (
        api.err("julia.neumann", "GET", "/timesheets", None, 404, company_id=api.mcuk)
        == "not_found"
    )
    assert api.call("emma.whitfield", "GET", f"/timesheets/{first['id']}").status_code == 403
