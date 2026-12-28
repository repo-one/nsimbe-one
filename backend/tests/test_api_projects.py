"""Project finance API (Day 6): permissions per role and company, segregation of duties, 404s,
validation, `allowed_actions`, the approvals queue, traceability links and the contract terms.

Built on the Day 6 shared journey (`d6_ledger_template`: scenario F's state and C-J3). Read-only
tests share one copy of it; tests that change state open their own copy.
"""

import api_factories
import bar_journeys
import pytest
from bar_journeys import C, F, api, call
from sqlalchemy import select

from app.models import AuditLog

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d5_ledger_template = api_factories.d5_ledger_template
d6_ledger_template = api_factories.d6_ledger_template
d6_ledger_env = api_factories.d6_ledger_env

AS_AT = F["inputs"]["reporting_date"]
READERS = [
    "nicholas.ashdown",  # GROUP_FD
    "alison.crowther",  # FD
    "richard.ashworth",  # FC
    "james.holloway",  # FM
    "hannah.doyle",  # PROJECT_ACCOUNTANT
    "rachel.stanton",  # PROJECT_MANAGER
    "samuel.fenwick",  # AUDITOR
]
NON_READERS = [
    "sophie.hartley",  # AP officer
    "emma.whitfield",  # AR officer: retention only
    "daniel.pryor",  # SYS_ADMIN
    "callum.reid",  # EMPLOYEE
    "harriet.lowe",  # treasury analyst
]


def setup(env) -> dict:
    """A context with the ids of what the shared journey created."""
    ctx = api_factories.d4_context(env)
    company = ctx["company"]
    projects = api(ctx, "hannah.doyle", "GET", "/projects", company_id=company)
    by_code = {p["code"]: p for p in projects}
    ctx["bth"], ctx["tiu"], ctx["mrd"] = by_code["BTH"], by_code["TIU"], by_code["MRD"]
    base = f"/projects/{ctx['bth']['id']}"
    ctx["budget"] = api(ctx, "hannah.doyle", "GET", f"{base}/budgets")["items"][0]
    ctx["take_on"] = api(ctx, "hannah.doyle", "GET", f"{base}/take-on")["items"][0]
    ctx["forecast"] = api(ctx, "hannah.doyle", "GET", f"{base}/forecasts")["items"][0]
    ctx["variation"] = api(ctx, "hannah.doyle", "GET", f"{base}/variations")["items"][0]
    ctx["wip"] = api(ctx, "hannah.doyle", "GET", "/work-in-progress", company_id=company)["items"][
        0
    ]
    contracts = api(ctx, "hannah.doyle", "GET", "/contracts", company_id=company)["items"]
    ctx["contracts"] = {c["contract_number"]: c for c in contracts}
    ctx["tiu_contract"] = ctx["contracts"][C["inputs"]["project"]["contract"]]
    ctx["bth_contract"] = ctx["contracts"][F["inputs"]["project"]["contract"]]
    schedule = api(ctx, "hannah.doyle", "GET", f"/contracts/{ctx['tiu_contract']['id']}/retention")
    ctx["release"] = schedule["releases"][0]
    ctx["period_nov"] = bar_journeys.bar_period(ctx, "2026-11-15")
    return ctx


@pytest.fixture(scope="module")
def shared(d6_ledger_template, tmp_path_factory):
    env = api_factories.open_env(d6_ledger_template, tmp_path_factory.mktemp("d6proj"))
    yield setup(env)
    env.close()


@pytest.fixture
def fresh(d6_ledger_env):
    return setup(d6_ledger_env)


def read_paths(ctx: dict) -> dict[str, tuple[str, dict]]:
    base = f"/projects/{ctx['bth']['id']}"
    company = {"company_id": ctx["company"]}
    return {
        "portfolio": ("/project-finance", company),
        "finance": (f"{base}/finance", {}),
        "cost-report": (f"{base}/cost-report", {}),
        "actual-costs": (f"{base}/actual-costs", {}),
        "commitments": (f"{base}/commitments", {}),
        "billing": (f"{base}/billing", {}),
        "budgets": (f"{base}/budgets", {}),
        "take-on": (f"{base}/take-on", {}),
        "variations": (f"{base}/variations", {}),
        "forecasts": (f"{base}/forecasts", {}),
        "wip-list": ("/work-in-progress", company),
        "wip": (f"/work-in-progress/{ctx['wip']['id']}", {}),
    }


# --- permissions ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", list(read_paths({"bth": {"id": 1}, "company": 1, "wip": {"id": 1}}))
)
def test_read_endpoints_need_projects_finance_read(shared, name):
    path, params = read_paths(shared)[name]
    for user in READERS:
        assert call(shared, user, "GET", path, **params).status_code == 200, (user, name)
    for user in NON_READERS:
        response = call(shared, user, "GET", path, **params)
        assert response.status_code == 403, (user, name)
        assert response.json()["detail"]["code"] == "forbidden"


@pytest.mark.parametrize(
    "name", list(read_paths({"bth": {"id": 1}, "company": 1, "wip": {"id": 1}}))
)
def test_another_companys_user_gets_404_not_403(shared, name):
    path, params = read_paths(shared)[name]
    for user in ("stefan.kruger", "florian.schafer"):  # MIEG FC and Project Accountant
        response = call(shared, user, "GET", path, **params)
        assert response.status_code == 404, (user, name)
        assert response.json()["detail"]["code"] == "not_found"


def test_unknown_ids_are_404(shared):
    for path in (
        "/projects/999999/finance",
        "/projects/999999/budgets",
        "/work-in-progress/999999",
    ):
        assert call(shared, "richard.ashworth", "GET", path).status_code == 404, path
    for path in (
        "/project-budgets/999999/approve",
        "/project-take-ons/999999/approve",
        "/project-variations/999999/approve",
        "/project-forecasts/999999/approve",
        "/work-in-progress/999999/approve",
    ):
        assert call(shared, "richard.ashworth", "POST", path).status_code == 404, path


def test_project_is_in_the_callers_company_group_fd_reads_every_company(shared):
    mieg = shared["env"].company_ids["MIEG"]
    portfolio = api(shared, "nicholas.ashdown", "GET", "/project-finance", company_id=mieg)
    assert portfolio["company_id"] == mieg and portfolio["currency_code"] == "EUR"
    assert (
        call(shared, "hannah.doyle", "GET", "/project-finance", company_id=mieg).status_code == 404
    )


def write_calls(ctx: dict) -> dict[str, tuple[str, str, dict, set[str]]]:
    """name -> (method, path, valid body, users who may do it)."""
    mrd = f"/projects/{ctx['mrd']['id']}"
    return {
        "budget": (
            "POST",
            f"{mrd}/budgets",
            {"lines": [{"category": "materials", "amount_minor": 100}]},
            {"richard.ashworth", "hannah.doyle"},
        ),
        "take-on": (
            "POST",
            f"{mrd}/take-on",
            {
                "take_on_date": "2026-09-30",
                "reference": "MRD-TAKEON",
                "costs": [{"category": "materials", "amount_minor": 100}],
            },
            {"richard.ashworth", "hannah.doyle"},
        ),
        "forecast": (
            "POST",
            f"{mrd}/forecasts",
            {"forecast_date": AS_AT, "lines": [{"category": "labour", "uncommitted_minor": 100}]},
            {"rachel.stanton", "hannah.doyle"},
        ),
        "variation": (
            "POST",
            f"{mrd}/variations",
            {"description": "Extra works", "revenue_change_minor": 100, "effective_on": AS_AT},
            {"rachel.stanton", "hannah.doyle"},
        ),
        # BTH, not MRD: a valuation needs an estimate at completion above zero
        "wip": (
            "POST",
            f"/projects/{ctx['bth']['id']}/wip",
            {"period_id": ctx["period_nov"]["id"]},
            {"hannah.doyle"},
        ),
    }


@pytest.mark.parametrize("name", ["budget", "take-on", "forecast", "variation", "wip"])
def test_prepare_endpoints_need_their_own_permission(fresh, name):
    method, path, body, allowed = write_calls(fresh)[name]
    everyone = READERS + NON_READERS
    for user in (u for u in everyone if u not in allowed):
        response = call(fresh, user, method, path, body)
        assert response.status_code == 403, (user, name, response.text)
        assert response.json()["detail"]["code"] == "forbidden"
    for user in ("stefan.kruger", "florian.schafer"):
        assert call(fresh, user, method, path, body).status_code == 404, (user, name)
    first = sorted(allowed)[0]
    assert call(fresh, first, method, path, body).status_code == 201


def test_auditor_is_read_only(shared):
    for name, (method, path, body, _users) in write_calls(shared).items():
        assert call(shared, "samuel.fenwick", method, path, body).status_code == 403, name
    for path in (
        f"/project-budgets/{shared['budget']['id']}/approve",
        f"/project-take-ons/{shared['take_on']['id']}/approve",
        f"/project-variations/{shared['variation']['id']}/approve",
        f"/project-forecasts/{shared['forecast']['id']}/approve",
        f"/work-in-progress/{shared['wip']['id']}/approve",
        f"/retention-releases/{shared['release']['id']}/approve",
    ):
        response = call(shared, "samuel.fenwick", "POST", path)
        assert response.status_code == 403, path
        assert response.json()["detail"]["code"] == "forbidden"


def prepare_all(ctx: dict) -> dict[str, dict]:
    """One pending record of every kind on MRD (prepared by the users who may prepare them)."""
    mrd = f"/projects/{ctx['mrd']['id']}"
    out = {}
    for name, user in (
        ("budget", "hannah.doyle"),
        ("take-on", "hannah.doyle"),
        ("forecast", "hannah.doyle"),
        ("variation", "rachel.stanton"),
        ("wip", "hannah.doyle"),
    ):
        method, path, body, _ = write_calls(ctx)[name]
        out[name] = api(ctx, user, method, path, body, 201)
    out["mrd"] = mrd
    return out


APPROVE_PATH = {
    "budget": "/project-budgets/{}",
    "take-on": "/project-take-ons/{}",
    "forecast": "/project-forecasts/{}",
    "variation": "/project-variations/{}",
    "wip": "/work-in-progress/{}",
}
PREPARER = {
    "budget": "hannah.doyle",
    "take-on": "hannah.doyle",
    "forecast": "hannah.doyle",
    "variation": "rachel.stanton",
    "wip": "hannah.doyle",
}


@pytest.mark.parametrize("name", list(APPROVE_PATH))
def test_the_preparer_cannot_approve_or_reject_their_own_record(fresh, name):
    record = prepare_all(fresh)[name]
    path = APPROVE_PATH[name].format(record["id"])
    for action, body in (("approve", None), ("reject", {"reason": "my own work"})):
        response = call(fresh, PREPARER[name], "POST", f"{path}/{action}", body)
        assert response.status_code == 403, (name, action)
        assert response.json()["detail"]["code"] == "segregation_of_duties"
    # a user without the approve permission is forbidden, never the preparer's SoD error
    other = "hannah.doyle" if PREPARER[name] != "hannah.doyle" else "rachel.stanton"
    response = call(fresh, other, "POST", f"{path}/approve")
    assert response.status_code == 403 and response.json()["detail"]["code"] == "forbidden"
    # still pending
    assert listed(fresh, "richard.ashworth", name, record["id"])["status"] == "pending_approval"


def listed(ctx: dict, user: str, name: str, record_id: int) -> dict:
    """The record as the list endpoint shows it to `user`."""
    mrd = f"/projects/{ctx['mrd']['id']}"
    path, params = {
        "budget": (f"{mrd}/budgets", {}),
        "take-on": (f"{mrd}/take-on", {}),
        "forecast": (f"{mrd}/forecasts", {}),
        "variation": (f"{mrd}/variations", {}),
        "wip": ("/work-in-progress", {"company_id": ctx["company"]}),
    }[name]
    return next(i for i in api(ctx, user, "GET", path, **params)["items"] if i["id"] == record_id)


def test_the_preparer_with_approve_rights_still_gets_segregation_of_duties(fresh):
    """richard.ashworth (FC) may prepare a budget and a take-on and may approve: not his own."""
    mrd = f"/projects/{fresh['mrd']['id']}"
    _method, _path, budget_body, _ = write_calls(fresh)["budget"]
    budget = api(fresh, "richard.ashworth", "POST", f"{mrd}/budgets", budget_body, 201)
    assert budget["allowed_actions"] == []
    response = call(fresh, "richard.ashworth", "POST", f"/project-budgets/{budget['id']}/approve")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "segregation_of_duties"
    response = call(
        fresh,
        "richard.ashworth",
        "POST",
        f"/project-budgets/{budget['id']}/reject",
        {"reason": "withdrawn"},
    )
    assert response.json()["detail"]["code"] == "segregation_of_duties"
    # another approver can; the decision is recorded
    done = api(fresh, "james.holloway", "POST", f"/project-budgets/{budget['id']}/approve")
    assert done["status"] == "approved" and done["approved_by"]["full_name"] == "James Holloway"
    assert done["prepared_by"]["id"] != done["approved_by"]["id"]
    again = call(fresh, "alison.crowther", "POST", f"/project-budgets/{budget['id']}/approve")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "invalid_status"


# --- the workflows --------------------------------------------------------------------------


def test_approve_and_reject_each_workflow_with_the_right_approver(fresh):
    records = prepare_all(fresh)
    approvers = {
        "budget": "richard.ashworth",
        "take-on": "richard.ashworth",
        "forecast": "james.holloway",
        "variation": "james.holloway",
        "wip": "richard.ashworth",
    }
    for name, user in approvers.items():
        record = records[name]
        assert record["status"] == "pending_approval"
        path = APPROVE_PATH[name].format(record["id"])
        done = api(fresh, user, "POST", f"{path}/approve")
        assert done["status"] == "approved" and done["allowed_actions"] == []
        assert done["approved_by"]["id"] == fresh["env"].user_ids[user]
        assert done["approved_at"] is not None
        # an approved record cannot be decided again
        second = call(fresh, user, "POST", f"{path}/reject", {"reason": "too late now"})
        assert second.status_code == 409
        assert second.json()["detail"]["code"] == "invalid_status"
    # rejection: a reason is needed and recorded; the budget can be prepared again afterwards
    mrd = f"/projects/{fresh['mrd']['id']}"
    method, path, body, _ = write_calls(fresh)["variation"]
    variation = api(fresh, "rachel.stanton", method, path, body, 201)
    assert variation["variation_number"] == "VO-MRD-002"
    short = call(
        fresh,
        "james.holloway",
        "POST",
        f"/project-variations/{variation['id']}/reject",
        {"reason": "no"},
    )
    assert short.status_code == 422
    rejected = api(
        fresh,
        "james.holloway",
        "POST",
        f"/project-variations/{variation['id']}/reject",
        {"reason": "Not agreed with the client"},
    )
    assert rejected["status"] == "rejected"
    assert rejected["rejection_reason"] == "Not agreed with the client"
    assert rejected["rejected_by"]["full_name"] == "James Holloway"
    assert rejected["effect"] == "rejected"
    budgets = api(fresh, "richard.ashworth", "GET", f"{mrd}/budgets")
    assert budgets["total"] == 1


def test_validation_errors(fresh):
    mrd = f"/projects/{fresh['mrd']['id']}"
    bth = f"/projects/{fresh['bth']['id']}"

    def post(user, path, body, status):
        response = call(fresh, user, "POST", path, body)
        assert response.status_code == status, (path, body, response.text)
        return response.json()

    h = "hannah.doyle"
    # budgets
    post(h, f"{mrd}/budgets", {"lines": []}, 422)
    post(h, f"{mrd}/budgets", {"lines": [{"category": "materials", "amount_minor": -1}]}, 422)
    post(h, f"{mrd}/budgets", {"lines": [{"category": "materials", "amount_minor": 1.5}]}, 422)
    post(h, f"{mrd}/budgets", {"lines": [{"category": "gold_plating", "amount_minor": 1}]}, 422)
    post(
        h, f"{mrd}/budgets", {"lines": [{"category": "materials", "amount_minor": 1}], "x": 1}, 422
    )
    body = post(h, f"{mrd}/budgets", {"lines": [{"category": "materials", "amount_minor": 0}]}, 422)
    assert body["detail"]["code"] == "invalid_amount"
    twice = {"lines": [{"category": "labour", "amount_minor": 5}] * 2}
    assert post(h, f"{mrd}/budgets", twice, 422)["detail"]["code"] == "duplicate_category"
    once = {"lines": [{"category": "labour", "amount_minor": 5}]}
    assert post(h, f"{bth}/budgets", once, 409)["detail"]["code"] == "budget_exists"
    # take-on
    take_on = {
        "take_on_date": "2026-09-30",
        "reference": "R",
        "costs": [{"category": "materials", "amount_minor": 10}],
    }
    post(
        h,
        f"{mrd}/take-on",
        take_on | {"costs": [{"category": "contingency", "amount_minor": 1}]},
        422,
    )
    post(h, f"{mrd}/take-on", take_on | {"take_on_date": "2026-09-30T00:00:00"}, 422)
    post(h, f"{mrd}/take-on", take_on | {"reference": " "}, 422)
    body = post(h, f"{mrd}/take-on", take_on | {"take_on_date": "2026-10-15"}, 422)
    assert body["detail"]["code"] == "take_on_period_not_closed"
    body = post(h, f"{bth}/take-on", take_on, 409)
    assert body["detail"]["code"] == "take_on_exists"
    # variations
    var = {"description": "d", "effective_on": AS_AT}
    body = post("rachel.stanton", f"{mrd}/variations", var, 422)
    assert body["detail"]["code"] == "variation_empty"
    post("rachel.stanton", f"{mrd}/variations", var | {"revenue_change_minor": 1.2}, 422)
    post("rachel.stanton", f"{mrd}/variations", var | {"revenue_change_minor": -5}, 201)
    post("rachel.stanton", f"{mrd}/variations", var | {"description": ""}, 422)
    # forecasts
    fc = {"forecast_date": AS_AT, "lines": [{"category": "labour", "uncommitted_minor": 1}]}
    post(h, f"{mrd}/forecasts", fc | {"lines": []}, 422)
    post(
        h,
        f"{mrd}/forecasts",
        fc | {"lines": [{"category": "labour", "uncommitted_minor": -1}]},
        422,
    )
    post(h, f"{mrd}/forecasts", fc | {"forecast_date": "31/10/2026"}, 422)
    post(h, f"{mrd}/forecasts", fc | {"commentary": "x" * 1001}, 422)
    # WIP
    wip_period = fresh["period_nov"]["id"]
    post(h, f"{mrd}/wip", {"period_id": 0}, 422)
    assert post(h, f"{mrd}/wip", {"period_id": 999999}, 422)["detail"]["code"] == "unknown_period"
    future = bar_journeys.bar_period(fresh, "2027-06-15")
    assert post(h, f"{mrd}/wip", {"period_id": future["id"]}, 409)["detail"]["code"] == (
        "period_not_valued"
    )
    first = post(h, f"{bth}/wip", {"period_id": wip_period}, 201)
    assert first["period_name"] == fresh["period_nov"]["name"]
    assert post(h, f"{bth}/wip", {"period_id": wip_period}, 409)["detail"]["code"] == "wip_exists"
    # queries
    for params in (
        {"as_at": "2026-13-45"},
        {"as_at": "yesterday"},
        {"as_at": "1999-01-01"},
        {"as_at": "2026-10-31T00:00"},
        {"as_at": "2026-10-31T00:00:00Z"},
    ):
        assert call(fresh, h, "GET", f"{bth}/finance", **params).status_code == 422, params
    assert call(fresh, h, "GET", f"{bth}/actual-costs", category="gold").status_code == 422
    assert call(fresh, h, "GET", f"{bth}/budgets", limit=0).status_code == 422
    assert call(fresh, h, "GET", f"{bth}/budgets", offset=-1).status_code == 422
    assert call(fresh, h, "GET", "/project-finance").status_code == 422
    assert call(fresh, h, "GET", "/project-finance", company_id="x").status_code == 422
    assert call(fresh, h, "GET", "/projects/abc/finance").status_code == 422


def test_allowed_actions_are_computed_for_the_caller(fresh):
    records = prepare_all(fresh)
    for name in APPROVE_PATH:
        record = records[name]
        assert record["allowed_actions"] == []  # the preparer's own response
        expected = {
            "richard.ashworth": ["approve", "reject"],  # FC
            "james.holloway": ["approve", "reject"],  # FM
            "alison.crowther": ["approve", "reject"],  # FD
            "nicholas.ashdown": ["approve", "reject"],  # GROUP_FD
            "samuel.fenwick": [],  # auditor: read-only
            "rachel.stanton": [],  # reads, cannot approve
            PREPARER[name]: [],  # never their own
        }
        for user, actions in expected.items():
            row = listed(fresh, user, name, record["id"])
            assert row["allowed_actions"] == actions, (name, user)


def test_the_approvals_queue_lists_project_records_awaiting_the_caller(fresh):
    records = prepare_all(fresh)
    company = fresh["company"]
    queue = api(fresh, "richard.ashworth", "GET", "/approvals", company_id=company)
    project_items = {i["type"]: i for i in queue["items"] if "project_id" in i}
    assert set(project_items) == {
        "project_budget",
        "project_take_on",
        "project_variation",
        "project_forecast",
        "work_in_progress",
    }
    assert all(i["action"] == "approve" for i in project_items.values())
    for kind, item in project_items.items():
        project = fresh["bth"] if kind == "work_in_progress" else fresh["mrd"]
        assert item["counterparty"] == project["code"], kind
        assert item["project_id"] == project["id"], kind
    assert project_items["project_budget"]["id"] == records["budget"]["id"]
    assert project_items["project_budget"]["amount_minor"] == records["budget"]["total_minor"]
    assert project_items["project_variation"]["number"] == records["variation"]["variation_number"]
    assert project_items["project_take_on"]["number"] == "MRD-TAKEON"
    assert project_items["work_in_progress"]["id"] == records["wip"]["id"]
    assert all(i["currency_code"] == "GBP" for i in project_items.values())
    # never the caller's own, and not for a caller who may not approve
    hannah = api(fresh, "hannah.doyle", "GET", "/approvals", company_id=company)
    assert [i for i in hannah["items"] if "project_id" in i] == []
    rachel = api(fresh, "rachel.stanton", "GET", "/approvals", company_id=company)
    assert [i for i in rachel["items"] if "project_id" in i] == []
    auditor = api(fresh, "samuel.fenwick", "GET", "/approvals", company_id=company)
    assert [i for i in auditor["items"] if "project_id" in i] == []
    # the other company's approver sees none of MCUK's
    mieg = fresh["env"].company_ids["MIEG"]
    assert call(fresh, "richard.ashworth", "GET", "/approvals", company_id=mieg).status_code == 404
    assert [
        i
        for i in api(fresh, "stefan.kruger", "GET", "/approvals", company_id=mieg)["items"]
        if "project_id" in i
    ] == []
    # James's queue also holds the variation and forecast; decided records leave the queue
    james = {
        i["type"]
        for i in api(fresh, "james.holloway", "GET", "/approvals", company_id=company)["items"]
    }
    assert {"project_variation", "project_forecast"} <= james
    api(fresh, "richard.ashworth", "POST", f"/project-budgets/{records['budget']['id']}/approve")
    after = api(fresh, "richard.ashworth", "GET", "/approvals", company_id=company)
    assert "project_budget" not in {i["type"] for i in after["items"]}
    # Day 3 queue items keep their shape (no project_id)
    assert all(
        "project_id" not in i
        for i in after["items"]
        if not i["type"].startswith(("project", "work", "retention"))
    )


def test_the_pending_retention_release_is_in_the_queue(fresh):
    contract = fresh["tiu_contract"]
    spec = C["inputs"]["retention_release_2"]
    release = api(
        fresh,
        "emma.whitfield",
        "POST",
        f"/contracts/{contract['id']}/retention-releases",
        {
            "certificate_type": "making_good_defects",
            "certificate_number": spec["certificate"],
            "certificate_date": spec["certificate_date"],
            "release_invoice_number": spec["release_invoice"],
        },
        201,
    )
    queue = api(fresh, "james.holloway", "GET", "/approvals", company_id=fresh["company"])
    item = next(i for i in queue["items"] if i["type"] == "retention_release")
    assert item["id"] == release["id"] and item["number"] == spec["certificate"]
    assert item["counterparty"] == "TIU" and item["project_id"] == fresh["tiu"]["id"]
    assert item["amount_minor"] == release["release_minor"]
    emma = api(fresh, "emma.whitfield", "GET", "/approvals", company_id=fresh["company"])
    assert "retention_release" not in {i["type"] for i in emma["items"]}


# --- figures, defaults, portfolio -----------------------------------------------------------


def test_as_at_defaults_to_the_demo_date(shared):
    base = f"/projects/{shared['bth']['id']}"
    for tail in ("finance", "cost-report", "actual-costs", "commitments", "billing"):
        assert api(shared, "hannah.doyle", "GET", f"{base}/{tail}")["as_at"] == "2026-11-16", tail
    assert (
        api(shared, "hannah.doyle", "GET", "/project-finance", company_id=shared["company"])[
            "as_at"
        ]
        == "2026-11-16"
    )


def test_figures_move_with_the_as_at_date(shared):
    """Before the forecast date there is no approved forecast: the uncommitted estimate is 0 and
    stated; before the take-on date nothing is brought forward."""
    base = f"/projects/{shared['bth']['id']}"
    early = api(shared, "hannah.doyle", "GET", f"{base}/finance", as_at="2026-10-15")
    assert early["figures"]["uncommitted_estimate_to_complete_minor"] == 0
    assert early["forecast_id"] is None
    assert any("No approved forecast" in flag for flag in early["flags"])
    assert early["figures"]["open_commitments_minor"] == 235000000  # only the 12 Oct order
    older = api(shared, "hannah.doyle", "GET", f"{base}/finance", as_at="2026-09-29")
    assert older["figures"]["actual_cost_to_date_minor"] == 0
    assert older["figures"]["billed_to_date_minor"] == 0


def test_null_figures_carry_a_reason(shared):
    project = shared["mrd"]  # no contract, budget, cost or forecast
    finance = api(shared, "hannah.doyle", "GET", f"/projects/{project['id']}/finance", as_at=AS_AT)
    figures = finance["figures"]
    assert figures["original_margin_pct"] is None
    assert figures["earned_revenue_to_date_minor"] is None
    assert figures["contract_asset_under_billed_minor"] is None
    for key in (
        "original_margin_pct",
        "revised_margin_pct",
        "forecast_overrun_pct_of_budget_pct",
        "margin_erosion_pp",
        "percent_complete_cost_to_cost_pct",
        "earned_revenue_to_date_minor",
        "earned_margin_to_date_minor",
        "contract_asset_under_billed_minor",
    ):
        assert figures[key] is None and finance["reasons"][key], key
    assert finance["contract_position"] is None
    assert figures["overrun_flag"] is False
    assert any("No approved original budget" in flag for flag in finance["flags"])


def test_portfolio_rows_agree_with_the_figures_and_page(shared):
    portfolio = api(
        shared,
        "richard.ashworth",
        "GET",
        "/project-finance",
        company_id=shared["company"],
        as_at=AS_AT,
    )
    rows = {r["project_code"]: r for r in portfolio["items"]}
    projects = api(shared, "hannah.doyle", "GET", "/projects", company_id=shared["company"])
    assert portfolio["total"] == len(portfolio["items"]) == len(projects) > 1
    assert sorted(rows) == sorted(p["code"] for p in projects)
    bth = rows["BTH"]
    figures = F["expected"]["figures"]
    assert bth["overrun_flag"] is True
    assert bth["contract_value_minor"] == figures["contract_value_minor"]
    assert bth["original_budget_minor"] == figures["original_budget_minor"]
    assert bth["actual_cost_to_date_minor"] == figures["actual_cost_to_date_minor"]
    assert bth["open_commitments_minor"] == figures["open_commitments_minor"]
    assert (
        bth["revised_estimated_total_cost_eac_minor"]
        == (figures["revised_estimated_total_cost_eac_minor"])
    )
    assert bth["revised_forecast_margin_minor"] == figures["revised_forecast_margin_minor"]
    assert bth["revised_margin_pct"] == figures["revised_margin_pct"]
    assert bth["status"] == "active"
    assert portfolio["currency_code"] == "GBP"
    page = api(
        shared,
        "richard.ashworth",
        "GET",
        "/project-finance",
        company_id=shared["company"],
        limit=1,
        offset=1,
    )
    assert len(page["items"]) == 1 and page["total"] == portfolio["total"]
    assert page["items"][0]["project_code"] == sorted(rows)[1]


def test_project_list_carries_the_day_6_record_fields(shared):
    projects = api(shared, "hannah.doyle", "GET", "/projects", company_id=shared["company"])
    bth = next(p for p in projects if p["code"] == "BTH")
    assert bth["client"]["code"] == F["inputs"]["project"]["customer_code"]
    assert bth["start_on"] and bth["planned_completion_on"] and bth["description"]
    assert bth["project_manager"]["full_name"]
    assert all(p["description"] and p["start_on"] for p in projects)


def test_the_take_on_is_labelled_not_posted_and_listed(shared):
    take_on = shared["take_on"]
    assert take_on["label"].endswith("not posted to this ledger")
    assert take_on["status"] == "approved"
    assert take_on["billed_minor"] == F["inputs"]["billed_to_date_minor"]
    assert take_on["total_cost_minor"] == F["inputs"]["actual_cost_to_date_minor"]
    assert {c["category"]: c["amount_minor"] for c in take_on["costs"]} == bar_journeys.f_costs()
    forecast = shared["forecast"]
    assert (
        forecast["snapshot"]["eac_minor"]
        == F["expected"]["figures"]["revised_estimated_total_cost_eac_minor"]
    )
    assert (
        forecast["snapshot"]["revised_margin_minor"]
        == F["expected"]["figures"]["revised_forecast_margin_minor"]
    )
    assert (
        forecast["total_uncommitted_minor"] == F["inputs"]["uncommitted_estimate_to_complete_minor"]
    )
    wip = shared["wip"]
    assert wip["journal_id"] is None and "not posted" in wip["statement"].lower()
    assert wip["currency_code"] == "GBP"


def test_pagination_of_lists(shared):
    base = f"/projects/{shared['bth']['id']}"
    page = api(shared, "hannah.doyle", "GET", f"{base}/variations", limit=1, offset=5)
    assert page["items"] == [] and page["total"] == 1
    wip = api(
        shared, "hannah.doyle", "GET", "/work-in-progress", company_id=shared["company"], limit=1
    )
    assert wip["total"] == 1 and len(wip["items"]) == 1
    other_period = api(
        shared,
        "hannah.doyle",
        "GET",
        "/work-in-progress",
        company_id=shared["company"],
        period_id=shared["period_nov"]["id"],
    )
    assert other_period["items"] == [] and other_period["total"] == 0


# --- an approved variation moves the revised figures; a pending one does not -----------------


def test_an_approved_variation_changes_the_revised_contract_value_and_the_current_budget(fresh):
    base = f"/projects/{fresh['bth']['id']}"
    before = api(fresh, "hannah.doyle", "GET", f"{base}/finance", as_at=AS_AT)
    spec = bar_journeys.DEMO_VARIATION
    done = api(
        fresh, "james.holloway", "POST", f"/project-variations/{fresh['variation']['id']}/approve"
    )
    assert done["status"] == "approved" and done["effect"] == "included"
    after = api(fresh, "hannah.doyle", "GET", f"{base}/finance", as_at=AS_AT)
    assert after["contract_value_revised_minor"] == (
        before["contract_value_revised_minor"] + spec["revenue_change_minor"]
    )
    assert (
        after["current_budget_minor"] == before["current_budget_minor"] + spec["cost_change_minor"]
    )
    # original figures (the bar's) are unchanged: variations change the revised ones
    assert after["figures"]["contract_value_minor"] == before["figures"]["contract_value_minor"]
    assert after["figures"]["revised_forecast_margin_minor"] == (
        before["figures"]["revised_forecast_margin_minor"] + spec["revenue_change_minor"]
    )
    variations = api(fresh, "hannah.doyle", "GET", f"{base}/variations", as_at=AS_AT)
    assert variations["approved_revenue_change_minor"] == spec["revenue_change_minor"]
    assert variations["impact"]["contract_value_change_minor"] == spec["revenue_change_minor"]
    assert variations["pending_revenue_change_minor"] == 0
    report = api(fresh, "hannah.doyle", "GET", f"{base}/cost-report", as_at=AS_AT)
    assert report["variations_row"]["current_budget_minor"] == spec["cost_change_minor"]


# --- traceability ---------------------------------------------------------------------------


def post_bth_cost_journal(ctx: dict, amount: int) -> dict:
    """An accrual with the project BTH on 6000 (labour) in October, posted through the GL API."""
    body = {
        "company_id": ctx["company"],
        "journal_type": "accrual",
        "gl_date": "2026-10-20",
        "description": "BTH labour accrual",
        "reference": "BTH-LAB",
        "lines": [
            {"account_code": "6000", "side": "Dr", "amount_minor": amount, "project_code": "BTH"},
            {"account_code": "2160", "side": "Cr", "amount_minor": amount},
        ],
    }
    draft = api(ctx, "hannah.doyle", "POST", "/journals", body, 201)
    api(ctx, "hannah.doyle", "POST", f"/journals/{draft['id']}/submit")
    api(ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/approve")
    return api(ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/post")


def test_actual_cost_lines_link_to_their_take_on_or_journal(fresh):
    base = f"/projects/{fresh['bth']['id']}"
    posted = post_bth_cost_journal(fresh, 123456)
    actuals = api(fresh, "hannah.doyle", "GET", f"{base}/actual-costs", as_at=AS_AT)
    take_on_lines = [line for line in actuals["lines"] if line["source"] == "take_on"]
    ledger_lines = [line for line in actuals["lines"] if line["source"] == "ledger"]
    assert all(line["take_on_id"] == fresh["take_on"]["id"] for line in take_on_lines)
    assert all(line["journal_id"] is None for line in take_on_lines)
    assert actuals["take_on"]["take_on_id"] == fresh["take_on"]["id"]
    (ledger_line,) = ledger_lines
    assert ledger_line["journal_id"] == posted["id"]
    assert ledger_line["journal_number"] == posted["journal_number"]
    assert ledger_line["account_code"] == "6000" and ledger_line["category"] == "labour"
    assert ledger_line["amount_minor"] == 123456 and ledger_line["gl_date"] == "2026-10-20"
    assert ledger_line["line_number"] == 1
    # the totals reconcile: Sigma categories = total; ledger part = Sigma ledger lines
    assert sum(actuals["by_category"].values()) == actuals["total_minor"]
    assert actuals["ledger_minor"] == sum(line["amount_minor"] for line in ledger_lines) == 123456
    assert actuals["take_on_minor"] == sum(line["amount_minor"] for line in take_on_lines)
    assert actuals["total_minor"] == actuals["take_on_minor"] + actuals["ledger_minor"]
    only = api(fresh, "hannah.doyle", "GET", f"{base}/actual-costs", as_at=AS_AT, category="labour")
    assert {line["category"] for line in only["lines"]} == {"labour"}
    assert only["total_minor"] == actuals["total_minor"]
    finance = api(fresh, "hannah.doyle", "GET", f"{base}/finance", as_at=AS_AT)
    assert finance["actual_ledger_minor"] == 123456
    assert finance["figures"]["actual_cost_to_date_minor"] == actuals["total_minor"]
    # from the journal line back to its project
    journal = api(fresh, "richard.ashworth", "GET", f"/journals/{posted['id']}")
    assert journal["lines"][0]["project"]["code"] == "BTH"


def test_commitment_lines_link_to_their_purchase_orders(shared):
    base = f"/projects/{shared['bth']['id']}"
    commitments = api(shared, "hannah.doyle", "GET", f"{base}/commitments", as_at=AS_AT)
    orders = api(shared, "hannah.doyle", "GET", "/purchase-orders", company_id=shared["company"])
    by_number = {po["po_number"]: po for po in orders["items"]}
    assert len(commitments["lines"]) == 2
    for line in commitments["lines"]:
        po = by_number[line["po_number"]]
        assert line["purchase_order_id"] == po["id"]
        detail = api(shared, "hannah.doyle", "GET", f"/purchase-orders/{po['id']}")
        assert line["line_id"] in {x["id"] for x in detail["lines"]}
        assert line["open_minor"] == line["ordered_minor"] == line["open_transaction_minor"]
        assert line["excluded"] is False and line["flag"] is None
        assert line["currency_code"] == "GBP" and line["exchange_rate"] == "1.0000"
    assert "not in the ledger" in commitments["statement"]
    assert commitments["invoiced_minor"] == 0 and commitments["received_minor"] == 0


def test_billing_lines_link_to_their_invoices(fresh):
    base = f"/projects/{fresh['bth']['id']}"
    customer = F["inputs"]["project"]["customer_code"]
    draft = api(
        fresh,
        "emma.whitfield",
        "POST",
        "/customer-invoices",
        {
            "company_id": fresh["company"],
            "customer_code": customer,
            "invoice_date": "2026-10-15",
            "project_code": "BTH",
            "contract_reference": F["inputs"]["project"]["contract"],
            "lines": [
                {"description": "Application 9", "project_code": "BTH", "amount_minor": 250000}
            ],
        },
        201,
    )
    api(fresh, "emma.whitfield", "POST", f"/customer-invoices/{draft['id']}/submit")
    approved = api(fresh, "james.holloway", "POST", f"/customer-invoices/{draft['id']}/approve")
    billing = api(fresh, "hannah.doyle", "GET", f"{base}/billing", as_at=AS_AT)
    (line,) = [x for x in billing["lines"] if x["source"] == "invoice"]
    assert line["invoice_id"] == approved["id"]
    assert line["invoice_number"] == approved["invoice_number"]
    assert line["customer_code"] == customer and line["amount_minor"] == 250000
    assert billing["invoiced_minor"] == 250000
    assert billing["billed_minor"] == F["inputs"]["billed_to_date_minor"] + 250000
    assert billing["ledger_revenue_minor"] == 250000
    (rev,) = billing["revenue_lines"]
    assert rev["amount_minor"] == 250000 == billing["ledger_revenue_minor"]
    assert rev["journal_number"] == approved["journal"]["journal_number"]
    assert rev["account_code"] == "4000" and rev["gl_date"] == "2026-10-15"
    assert set(rev) == {
        "journal_id",
        "journal_number",
        "gl_date",
        "line_number",
        "account_code",
        "account_name",
        "description",
        "customer_code",
        "amount_minor",
    }
    assert any(x["source"] == "take_on" and x["take_on_id"] for x in billing["lines"])
    finance = api(fresh, "hannah.doyle", "GET", f"{base}/finance", as_at=AS_AT)
    assert finance["billed_invoiced_minor"] == 250000
    assert finance["figures"]["billed_to_date_minor"] == billing["billed_minor"]


# --- the audit trail ------------------------------------------------------------------------


def test_every_workflow_step_writes_an_audit_row(fresh):
    records = prepare_all(fresh)
    api(fresh, "richard.ashworth", "POST", f"/project-budgets/{records['budget']['id']}/approve")
    api(
        fresh,
        "james.holloway",
        "POST",
        f"/project-forecasts/{records['forecast']['id']}/reject",
        {"reason": "Estimate not supported"},
    )
    with fresh["env"].session() as db:
        rows = list(db.scalars(select(AuditLog).where(AuditLog.entity_type.like("project%"))))
        actions = {(r.action, r.entity_id) for r in rows}
        wip = {
            r.action
            for r in db.scalars(select(AuditLog).where(AuditLog.entity_type == "work_in_progress"))
        }
    assert ("project_budget.prepared", str(records["budget"]["id"])) in actions
    assert ("project_budget.approved", str(records["budget"]["id"])) in actions
    assert ("project_forecast.rejected", str(records["forecast"]["id"])) in actions
    assert ("project_take_on.prepared", str(records["take-on"]["id"])) in actions
    assert ("project_variation.prepared", str(records["variation"]["id"])) in actions
    assert "work_in_progress.prepared" in wip


# --- contracts carry the Day 6 terms --------------------------------------------------------


def contract_body(ctx: dict, **extra) -> dict:
    customers = api(
        ctx, "emma.whitfield", "GET", "/customers", company_id=ctx["company"], search="CUS-UK-"
    )["items"]
    return {
        "company_id": ctx["company"],
        "contract_number": "CT-UK-2026-090",
        "customer_id": customers[0]["id"],
        "project_id": ctx["mrd"]["id"],
        "title": "Demo contract",
        "currency_code": "GBP",
        "contract_value_minor": 1000000,
        "signed_on": "2026-10-01",
        **extra,
    }


def test_contracts_carry_billing_basis_retention_terms_and_planned_dates(fresh):
    bth = fresh["bth_contract"]
    assert bth["billing_basis"] == "applications" and bth["retention_rate"] == "0.00"
    assert bth["milestones_count"] == 0
    tiu = api(fresh, "hannah.doyle", "GET", f"/contracts/{fresh['tiu_contract']['id']}")
    demo = bar_journeys.DEMO6["tiu"]["contract"]
    assert tiu["billing_basis"] == demo["billing_basis"] == "applications"
    assert tiu["retention_rate"] == demo["retention_rate"]
    assert tiu["retention_release_1_share"] == demo["retention_release_1_share"]
    assert tiu["defects_period_months"] == demo["defects_period_months"]
    assert tiu["expected_completion_on"] == demo["expected_completion_on"]
    assert tiu["milestones"] == []
    # the Day 5 contract reads as milestones with no retention
    day5 = fresh["contracts"]["CT-UK-2026-007"]
    assert day5["billing_basis"] == "milestones" and day5["retention_rate"] == "0.00"
    assert day5["retention_release_1_share"] == "50.00" and day5["defects_period_months"] == 12
    assert day5["expected_completion_on"] is None
    detail = api(fresh, "hannah.doyle", "GET", f"/contracts/{day5['id']}")
    assert detail["milestones"] and all(m["planned_on"] is None for m in detail["milestones"])


def test_register_contract_with_terms_and_planned_milestones(fresh):
    body = contract_body(
        fresh,
        billing_basis="milestones",
        retention_rate="3.50",
        retention_release_1_share="60.00",
        defects_period_months=24,
        expected_completion_on="2027-03-31",
        milestones=[
            {
                "code": "M1",
                "description": "Start",
                "share_percent": "40.00",
                "amount_minor": 400000,
                "planned_on": "2026-11-30",
            },
            {"code": "M2", "description": "End", "share_percent": "60.00", "amount_minor": 600000},
        ],
    )
    created = api(fresh, "hannah.doyle", "POST", "/contracts", body, 201)
    assert created["retention_rate"] == "3.50" and created["defects_period_months"] == 24
    assert created["retention_release_1_share"] == "60.00"
    assert created["expected_completion_on"] == "2027-03-31"
    assert [m["planned_on"] for m in created["milestones"]] == ["2026-11-30", None]
    listed = api(fresh, "hannah.doyle", "GET", "/contracts", company_id=fresh["company"])["items"]
    assert next(c for c in listed if c["id"] == created["id"])["retention_rate"] == "3.50"


def test_register_contract_validation_and_permission(fresh):
    def post(user, body, status):
        response = call(fresh, user, "POST", "/contracts", body)
        assert response.status_code == status, response.text
        return response.json()

    h = "hannah.doyle"
    # a milestones contract needs milestones; an applications contract does not
    assert post(h, contract_body(fresh), 422)["detail"]["code"] == "milestones_required"
    assert post(h, contract_body(fresh, billing_basis="applications"), 201)
    post(h, contract_body(fresh, billing_basis="monthly", contract_number="CT-UK-2026-091"), 422)
    for field, value, code in (
        ("retention_rate", "21.00", "invalid_retention_rate"),
        ("retention_release_1_share", "100.00", "invalid_release_share"),
    ):
        body = contract_body(fresh, billing_basis="applications", contract_number="CT-UK-2026-092")
        assert post(h, body | {field: value}, 422)["detail"]["code"] == code
    base = contract_body(fresh, billing_basis="applications", contract_number="CT-UK-2026-093")
    post(h, base | {"retention_rate": 5}, 422)
    post(h, base | {"retention_rate": "5.555"}, 422)
    post(h, base | {"defects_period_months": 61}, 422)
    post(h, base | {"defects_period_months": 12.0}, 422)
    post(h, base | {"expected_completion_on": "soon"}, 422)
    # contracts.manage is unchanged: the auditor and the AR officer cannot register
    for user in ("samuel.fenwick", "emma.whitfield"):
        assert post(user, base, 403)["detail"]["code"] == "forbidden"


def test_the_ar_draft_endpoints_cannot_create_a_retention_release_invoice(fresh):
    body = {
        "company_id": fresh["company"],
        "customer_code": C["inputs"]["customer"]["code"],
        "invoice_date": "2026-11-18",
        "project_code": "TIU",
        "invoice_kind": "retention_release",
        "lines": [{"description": "smuggled", "project_code": "TIU", "amount_minor": 100}],
    }
    response = call(fresh, "emma.whitfield", "POST", "/customer-invoices", body)
    assert response.status_code == 422
    assert "invoice_kind" in response.text
    # nor can a release invoice be edited through the AR endpoints
    release = api(fresh, "hannah.doyle", "GET", f"/retention-releases/{fresh['release']['id']}")
    invoice_id = release["customer_invoice"]["id"]
    update = {k: v for k, v in body.items() if k not in ("company_id", "invoice_kind")}
    response = call(fresh, "emma.whitfield", "PUT", f"/customer-invoices/{invoice_id}", update)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "retention_release_locked"
    assert (
        api(fresh, "emma.whitfield", "GET", f"/customer-invoices/{invoice_id}")["status"]
        == "approved"
    )


def test_variation_effect_follows_the_requests_as_at(fresh):
    """`effect` is computed at the request's as_at (the demo date when none is given)."""
    variation_id = fresh["variation"]["id"]
    # effective 2026-10-28; approved before the as_at it is `included`, after it is not yet
    early = api(
        fresh,
        "james.holloway",
        "POST",
        f"/project-variations/{variation_id}/approve",
        as_at="2026-10-01",
    )
    assert early["status"] == "approved"
    assert early["effect"] == "approved - effective after the as-at date"
    listed = api(fresh, "hannah.doyle", "GET", f"/projects/{fresh['bth']['id']}/variations")
    assert listed["items"][0]["effect"] == "included"  # default: the demo date
