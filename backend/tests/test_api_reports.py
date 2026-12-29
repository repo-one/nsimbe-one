"""Reporting API (Day 8): permissions per role and company, the statement endpoints' conventions
(error envelope, range checks, honesty labels, integrity), CSV exports and the report-run log.

Runs on the real seed (version day08.1: statement definitions, demo actors) through HTTP, so the
statements are empty (no posted journals): the figures themselves are proved against the bar in
`test_api_d8_bar.py`. The permission matrix is the plan's table ("Permissions added on Day 8"),
written out here, not read from the code under test.
"""

import csv
import io
from types import SimpleNamespace

import api_factories
import pytest
from api_factories import D8_ACTORS, D8Api, make_user

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env

START, END = "2026-10-01", "2026-10-31"
LABEL_UNAUDITED = "Management information — unaudited; VAT, CIS and corporation tax out of scope"
READ_ROLES = {"GROUP_FD", "FD", "FC", "FM", "PROJECT_ACCOUNTANT", "AUDITOR"}
PROJECT_ROLES = READ_ROLES | {"PROJECT_MANAGER"}
EXPORT_ROLES = {"GROUP_FD", "FD", "FC", "FM", "AUDITOR"}
ALL_ROLES = sorted(D8_ACTORS)
PERIOD = {"date_from": START, "date_to": END}


@pytest.fixture
def d8(d3_env):
    return D8Api(d3_env)


@pytest.fixture(scope="module")
def world(d3_template, tmp_path_factory):
    """One seeded database with an approved budget, an approved forecast, a draft scenario and a
    draft pack (the read matrix changes nothing; exports only add report runs)."""
    env = api_factories.open_env(d3_template, tmp_path_factory.mktemp("d8_matrix"))
    api = D8Api(env)
    budget = api.budget("approved")
    forecast = api.forecast(budget, "approved")
    scenario = api.post(
        "james.holloway",
        "/forecast-scenarios",
        {"company_id": api.mcuk, "base_version_id": forecast["id"], "name": "Test scenario"},
        201,
    )
    pack = api.pack()
    draft = api.budget("draft", name="Draft budget")
    yield SimpleNamespace(
        api=api, budget=budget, forecast=forecast, scenario=scenario, pack=pack, draft=draft
    )
    api_factories.close_env(env)


def statement_calls(w):
    return [
        ("/reports/trial-balance", PERIOD),
        ("/reports/profit-and-loss", PERIOD),
        ("/reports/balance-sheet", {"as_at": END}),
        ("/reports/cash-flow", PERIOD),
        ("/reports/drill", {"statement": "pl", "line": "gross_profit", **PERIOD}),
        ("/reports/kpis", {"period": "2026-10"}),
        ("/management-accounts", {}),
        (f"/management-accounts/{w.pack['id']}", {}),
    ]


def fpa_read_calls(w):
    return [
        ("/budgets", {}),
        (f"/budgets/{w.budget['id']}", {}),
        ("/budget-variance", {"budget_id": w.budget["id"], **PERIOD}),
        ("/forecasts", {}),
        (f"/forecasts/{w.forecast['id']}", {}),
        ("/forecast-scenarios", {}),
        (f"/forecast-scenarios/{w.scenario['id']}", {}),
    ]


def export_calls(w):
    return [
        ("/reports/trial-balance/export", PERIOD),
        ("/reports/profit-and-loss/export", PERIOD),
        ("/reports/balance-sheet/export", {"as_at": END}),
        ("/reports/cash-flow/export", PERIOD),
        ("/reports/budget-variance/export", {"budget_id": w.budget["id"], **PERIOD}),
        ("/reports/project-profitability/export", {"as_at": END}),
        ("/reports/forecast/export", {"version_id": w.forecast["id"]}),
        ("/exports", {}),
        (f"/management-accounts/{w.pack['id']}/export", {"format": "zip"}),
    ]


def status_of(w, role, path, params):
    extra = {"format": "csv"} if path.endswith("/export") and "management" not in path else {}
    response = w.api.call(
        D8_ACTORS[role], "GET", path, None, company_id=w.api.mcuk, **extra, **params
    )
    return response.status_code


@pytest.mark.parametrize("role", ALL_ROLES)
def test_statements_need_reports_read_per_the_plan_table(world, role):
    expected = 200 if role in READ_ROLES else 403
    for path, params in statement_calls(world):
        assert status_of(world, role, path, params) == expected, (role, path)


@pytest.mark.parametrize("role", ALL_ROLES)
def test_project_profitability_needs_reports_projects_read(world, role):
    expected = 200 if role in PROJECT_ROLES else 403
    assert status_of(world, role, "/reports/project-profitability", {"as_at": END}) == expected


def test_a_project_manager_gets_project_profitability_but_403_on_every_statement(world):
    assert (
        status_of(world, "PROJECT_MANAGER", "/reports/project-profitability", {"as_at": END}) == 200
    )
    for path, params in statement_calls(world):
        assert status_of(world, "PROJECT_MANAGER", path, params) == 403, path


@pytest.mark.parametrize("role", ALL_ROLES)
def test_budgets_forecasts_and_scenarios_read_with_budgets_and_forecasts_read(world, role):
    expected = 200 if role in READ_ROLES else 403
    for path, params in fpa_read_calls(world):
        assert status_of(world, role, path, params) == expected, (role, path)


@pytest.mark.parametrize("role", ALL_ROLES)
def test_every_export_needs_reports_export(world, role):
    expected = 200 if role in EXPORT_ROLES else 403
    for path, params in export_calls(world):
        assert status_of(world, role, path, params) == expected, (role, path)


def write_calls(w):
    b, f, s, p = w.draft["id"], w.forecast["id"], w.scenario["id"], w.pack["id"]
    company = w.api.mcuk
    line = {"account_code": "4000", "period": "2026-11", "amount_minor": 1}
    return [
        ("POST", "/budgets", {"company_id": company, "fiscal_year": 2026, "name": "x"}),
        ("PUT", f"/budgets/{b}/lines", {"lines": [line]}),
        ("POST", f"/budgets/{b}/import", {"csv_text": "account_code,period,amount\n"}),
        ("POST", f"/budgets/{b}/submit", None),
        ("POST", f"/budgets/{b}/approve", None),
        ("POST", f"/budgets/{b}/reject", {"reason": "not good enough"}),
        (
            "POST",
            "/forecasts",
            {
                "company_id": company,
                "name": "x",
                "base_budget_id": w.budget["id"],
                "actuals_through": "2026-10",
            },
        ),  # fmt: skip
        ("PUT", f"/forecasts/{f}/lines", {"lines": [line]}),
        ("POST", f"/forecasts/{f}/copy", {"name": "copy"}),
        ("POST", f"/forecasts/{f}/submit", None),
        ("POST", f"/forecasts/{f}/approve", None),
        ("POST", f"/forecasts/{f}/reject", {"reason": "not good enough"}),
        ("POST", "/forecast-scenarios", {"company_id": company, "base_version_id": f, "name": "x"}),
        ("PUT", f"/forecast-scenarios/{s}/assumptions", {"assumptions": []}),
        ("POST", f"/forecast-scenarios/{s}/create-version", {"name": "x"}),
        ("POST", "/management-accounts", {"company_id": company, "period": "2026-11"}),
        (
            "PUT",
            f"/management-accounts/{p}/comments",
            {"comments": [{"section": "kpis", "body": "x"}]},
        ),  # fmt: skip
        ("POST", f"/management-accounts/{p}/submit", None),
        ("POST", f"/management-accounts/{p}/issue", None),
        ("POST", f"/management-accounts/{p}/return", {"reason": "not good enough"}),
    ]


@pytest.mark.parametrize("role", ["AUDITOR", "PROJECT_ACCOUNTANT", "PROJECT_MANAGER", "SYS_ADMIN"])
def test_a_reader_changes_nothing_every_write_is_403(world, role):
    """The auditor reads and exports and every write is 403 (the other read-only or unrelated
    roles likewise); nothing changed afterwards."""
    api = world.api
    before = api.get("james.holloway", "/budgets", company_id=api.mcuk)["total"]
    for method, path, body in write_calls(world):
        assert api.err(D8_ACTORS[role], method, path, body, 403) == "forbidden", (role, path)
    assert api.get("james.holloway", "/budgets", company_id=api.mcuk)["total"] == before


def test_the_other_finance_roles_reach_only_their_own_writes(world):
    """FM and FC prepare, FD approves, FC issues: the two ends of each workflow are different
    permissions (FM cannot approve or issue, FD cannot create)."""
    api = world.api
    b, p = world.draft["id"], world.pack["id"]
    assert api.err("james.holloway", "POST", f"/budgets/{b}/approve", None, 403) == "forbidden"
    assert api.err("james.holloway", "POST", f"/management-accounts/{p}/issue", None, 403) == (
        "forbidden"
    )
    assert api.err("richard.ashworth", "POST", f"/budgets/{b}/approve", None, 403) == "forbidden"
    body = {"company_id": api.mcuk, "fiscal_year": 2026, "name": "x"}
    assert api.err("alison.crowther", "POST", "/budgets", body, 403) == "forbidden"
    pack_body = {"company_id": api.mcuk, "period": "2026-11"}
    assert api.err("alison.crowther", "POST", "/management-accounts", pack_body, 403) == "forbidden"
    api.get("alison.crowther", f"/management-accounts/{p}")  # FD reads packs


def test_another_company_sees_nothing_404_never_403(world):
    api = world.api
    make_user(world.api.env, "mieg.fc.d8", [("FC", "MIEG")])
    mieg = api.env.company_ids["MIEG"]
    # their own company works
    own = api.call("mieg.fc.d8", "GET", "/reports/trial-balance", None, company_id=mieg, **PERIOD)
    assert own.status_code == 200
    for path, params in [*statement_calls(world), *fpa_read_calls(world), ("/exports", {}),
                         ("/reports/project-profitability", {"as_at": END})]:  # fmt: skip
        response = api.call("mieg.fc.d8", "GET", path, None, company_id=api.mcuk, **params)
        assert response.status_code == 404, path
        assert response.json()["detail"]["code"] == "not_found", path
    for method, path, body in write_calls(world):
        if method == "POST" and body and "company_id" in body:
            body = {**body, "company_id": api.mcuk}
        assert api.err("mieg.fc.d8", method, path, body, 404) == "not_found", path


def test_a_budget_of_another_company_is_404_in_a_variance_or_export_call(world):
    api = world.api
    mieg = api.env.company_ids["MIEG"]
    # MIEG is a company the group finance director reads, but the budget belongs to MCUK
    response = api.call(
        "nicholas.ashdown",
        "GET",
        "/budget-variance",
        None,
        company_id=mieg,
        budget_id=world.budget["id"],
        **PERIOD,
    )
    assert response.status_code == 404


# --- statement conventions ------------------------------------------------------------------


def test_every_statement_carries_integrity_labels_policies_and_allowed_actions(world):
    api = world.api
    for path, params in [
        ("/reports/profit-and-loss", PERIOD),
        ("/reports/balance-sheet", {"as_at": END}),
        ("/reports/cash-flow", PERIOD),
    ]:
        body = api.get("richard.ashworth", path, company_id=api.mcuk, **params)
        assert body["integrity"]["ok"] is True and body["integrity"]["checks"], path
        assert LABEL_UNAUDITED in body["labels"], path
        assert any("LCT site costs stay in overheads" in label for label in body["labels"]), path
        assert any("Not built (stated)" in label for label in body["labels"]), path
        assert body["policies"] and body["currency_code"] == "GBP", path
        assert body["allowed_actions"] == ["drill", "export"], path
        assert all(line["drill"] is not None for line in body["lines"] if line["drillable"]), path
    tb = api.get("richard.ashworth", "/reports/trial-balance", company_id=api.mcuk, **PERIOD)
    assert tb["integrity"]["ok"] and LABEL_UNAUDITED in tb["labels"]
    assert tb["allowed_actions"] == ["export"]
    # a role without export gets no export action
    plain = api.get("hannah.doyle", "/reports/balance-sheet", company_id=api.mcuk, as_at=END)
    assert plain["allowed_actions"] == ["drill"]


def test_the_empty_ledger_gives_empty_statements_not_an_error(world):
    api = world.api
    body = api.get("richard.ashworth", "/reports/trial-balance", company_id=api.mcuk, **PERIOD)
    assert body["rows"] == [] and body["closing_debit_total_minor"] == 0
    zero = api.get(
        "richard.ashworth",
        "/reports/trial-balance",
        company_id=api.mcuk,
        include_zero="true",
        **PERIOD,
    )
    assert zero["rows"] and all(row["closing_debit_minor"] == 0 for row in zero["rows"])
    pl = api.get("richard.ashworth", "/reports/profit-and-loss", company_id=api.mcuk, **PERIOD)
    assert {line["code"] for line in pl["lines"]} >= {"gross_profit", "profit_for_period", "tax"}
    assert all(line["amount_minor"] == 0 for line in pl["lines"])


@pytest.mark.parametrize("path", ["/reports/profit-and-loss", "/reports/cash-flow"])
def test_a_period_across_two_financial_years_is_422_with_the_year_bounds(world, path):
    api = world.api
    response = api.call(
        "richard.ashworth",
        "GET",
        path,
        None,
        company_id=api.mcuk,
        date_from="2026-09-01",
        date_to="2026-10-31",
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "range_crosses_financial_year"
    assert detail["financial_year_start"] == "2025-10-01"
    assert detail["financial_year_end"] == "2026-09-30"


def test_a_drill_across_two_financial_years_is_422_too(world):
    api = world.api
    code = api.err(
        "richard.ashworth",
        "GET",
        "/reports/drill",
        None,
        422,
        company_id=api.mcuk,
        statement="pl",
        line="acct_4000",
        date_from="2026-09-01",
        date_to="2026-10-31",
    )
    assert code == "range_crosses_financial_year"


def test_missing_and_reversed_dates_are_422_in_the_envelope(world):
    api = world.api
    for path, params in [
        ("/reports/profit-and-loss", {"date_from": START}),
        ("/reports/balance-sheet", {}),
        ("/reports/trial-balance", {"date_to": END}),
        ("/reports/cash-flow", {}),
        ("/reports/kpis", {}),
        ("/reports/project-profitability", {}),
        ("/budget-variance", {"budget_id": world.budget["id"]}),
    ]:
        code = api.err("richard.ashworth", "GET", path, None, 422, company_id=api.mcuk, **params)
        assert code == "validation_error", path
    assert (
        api.err(
            "richard.ashworth",
            "GET",
            "/reports/profit-and-loss",
            None,
            422,
            company_id=api.mcuk,
            date_from=END,
            date_to=START,
        )  # fmt: skip
        == "validation_error"
    )


def test_a_month_the_company_has_no_period_for_is_404(world):
    api = world.api
    code = api.err(
        "richard.ashworth", "GET", "/reports/kpis", None, 404, company_id=api.mcuk, period="1999-01"
    )
    assert code == "not_found"


def test_drill_of_an_unknown_line_or_statement(world):
    api = world.api
    params = {"company_id": api.mcuk, "statement": "pl", **PERIOD}
    assert api.err(
        "richard.ashworth", "GET", "/reports/drill", None, 404, line="nope", **params
    ) == ("not_found")
    response = api.call(
        "richard.ashworth", "GET", "/reports/drill", None, company_id=api.mcuk,
        statement="zz", line="x", **PERIOD,
    )  # fmt: skip
    assert response.status_code == 422


def test_the_pl_with_a_budget_carries_budget_columns_the_synthetic_label_and_a_check(world):
    api = world.api
    body = api.get(
        "richard.ashworth",
        "/reports/profit-and-loss",
        company_id=api.mcuk,
        budget_id=world.budget["id"],
        **PERIOD,
    )
    assert body["budget"]["available"] is True
    assert body["budget"]["budget_code"] == world.budget["code"]
    assert body["budget"]["label"] == "Synthetic demonstration budget"
    assert "Synthetic demonstration budget" in body["labels"]
    cell = body["budget"]["lines"]["acct_4000"]["month"]
    assert cell["budget_minor"] > 0 and cell["actual_minor"] == 0
    assert cell["variance_minor"] == cell["actual_minor"] - cell["budget_minor"]
    assert cell["status"] == "adverse" and cell["variance_pct"] == "-100.00"
    check = next(c for c in body["integrity"]["checks"] if c["code"] == "budget_variance_agrees_pl")
    assert check["ok"] is True and body["integrity"]["ok"] is True
    # a part-month range has no budget: refused, not guessed
    code = api.err(
        "richard.ashworth", "GET", "/reports/profit-and-loss", None, 422,
        company_id=api.mcuk, budget_id=world.budget["id"],
        date_from="2026-10-05", date_to=END,
    )  # fmt: skip
    assert code == "range_not_period_aligned"
    # reading a budget needs budgets.read as well as reports.read
    pm = api.call("michael.brennan", "GET", "/reports/profit-and-loss", None,
                  company_id=api.mcuk, budget_id=world.budget["id"], **PERIOD)  # fmt: skip
    assert pm.status_code == 403


def test_project_profitability_labels_the_wip_and_the_take_on(world):
    api = world.api
    body = api.get(
        "michael.brennan", "/reports/project-profitability", company_id=api.mcuk, as_at=END
    )
    assert body["items"] and body["total"] == len(body["items"])
    assert LABEL_UNAUDITED in body["honesty"]
    assert "Illustrative work-in-progress — not posted to the ledger" in body["honesty"]
    assert "pre-ledger take-on — not posted to this ledger" in body["honesty"]
    assert body["allowed_actions"] == []  # a project manager has no export
    row = body["items"][0]
    assert row["link"] == f"/projects/{row['project_id']}"
    assert row["wip"]["illustrative"] is True and row["wip"]["posted"] is False


def test_kpis_state_their_formulas_and_percentages_are_two_dp_strings_or_null(world):
    api = world.api
    body = api.get("richard.ashworth", "/reports/kpis", company_id=api.mcuk, period="2026-10")
    assert [k["code"] for k in body["kpis"]] == [
        "revenue", "gross_margin_pct", "operating_margin_pct", "cash", "net_current_assets"
    ]  # fmt: skip
    assert all(k["formula"] and k["drill"] for k in body["kpis"])
    margin = next(k for k in body["kpis"] if k["code"] == "gross_margin_pct")
    assert margin["month"] is None and margin["reason"] == "Revenue is 0 for the month."


# --- exports ----------------------------------------------------------------------------------


def test_csv_export_headers_run_log_and_no_figures_in_the_log(world):
    api = world.api
    before = api.get("richard.ashworth", "/exports", company_id=api.mcuk)["total"]
    response = api.call(
        "richard.ashworth",
        "GET",
        "/reports/profit-and-loss/export",
        None,
        company_id=api.mcuk,
        format="csv",
        **PERIOD,
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == (
        'attachment; filename="MCUK_profit-and-loss_2026-10-31.csv"'
    )
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert {r["line_code"] for r in rows} >= {"gross_profit", "profit_for_period"}
    runs = api.get("richard.ashworth", "/exports", company_id=api.mcuk)
    assert runs["total"] == before + 1
    latest = runs["items"][0]
    assert latest["id"] == int(response.headers["x-report-run-id"])
    assert latest["kind"] == "profit-and-loss" and latest["format"] == "csv"
    assert latest["ledger_fingerprint"] == response.headers["x-ledger-fingerprint"]
    assert latest["generated_by"]["full_name"] == "Richard Ashworth"
    assert latest["parameters"]["date_to"] == END
    assert not any("minor" in key or "amount" in key for key in latest["parameters"])


def test_the_auditor_exports(world):
    api = world.api
    response = api.call(
        "samuel.fenwick", "GET", "/reports/trial-balance/export", None,
        company_id=api.mcuk, format="csv", **PERIOD,
    )  # fmt: skip
    assert response.status_code == 200


def test_unsupported_formats_and_kinds_are_422(world):
    api = world.api
    base = {"company_id": api.mcuk, **PERIOD}
    assert api.err(
        "richard.ashworth", "GET", "/reports/profit-and-loss/export", None, 422,
        format="xlsx", **base,
    ) == "unsupported_format"  # fmt: skip
    assert (
        api.err(
            "richard.ashworth", "GET", "/reports/nonsense/export", None, 422, format="csv", **base
        )
        == "invalid_kind"
    )
    zip_code = api.err(
        "richard.ashworth", "GET", f"/management-accounts/{world.pack['id']}/export", None, 422,
        format="csv",
    )  # fmt: skip
    assert zip_code == "unsupported_format"


def test_an_export_of_a_period_across_years_is_refused_and_logs_nothing(world):
    api = world.api
    before = api.get("richard.ashworth", "/exports", company_id=api.mcuk)["total"]
    code = api.err(
        "richard.ashworth", "GET", "/reports/profit-and-loss/export", None, 422,
        company_id=api.mcuk, format="csv", date_from="2026-09-01", date_to=END,
    )  # fmt: skip
    assert code == "range_crosses_financial_year"
    assert api.get("richard.ashworth", "/exports", company_id=api.mcuk)["total"] == before


def test_every_csv_kind_exports_with_the_screens_figures(world):
    """Each kind equals the engine call of its screen: the profit and loss CSV rows are the
    API's lines; the balance sheet and cash flow likewise."""
    api = world.api
    for kind, screen, params, key in [
        ("profit-and-loss", "/reports/profit-and-loss", PERIOD, "line_code"),
        ("balance-sheet", "/reports/balance-sheet", {"as_at": END}, "line_code"),
        ("cash-flow", "/reports/cash-flow", PERIOD, "line_code"),
    ]:
        shown = api.get("richard.ashworth", screen, company_id=api.mcuk, show_zero="true", **params)
        response = api.call(
            "richard.ashworth", "GET", f"/reports/{kind}/export", None,
            company_id=api.mcuk, format="csv", show_zero="true", **params,
        )  # fmt: skip
        assert response.status_code == 200, kind
        rows = list(csv.DictReader(io.StringIO(response.text)))
        assert [(r[key], int(r["amount_minor"])) for r in rows] == [
            (line["code"], line["amount_minor"]) for line in shown["lines"]
        ], kind
        assert all(
            r["amount"] == line["amount"] for r, line in zip(rows, shown["lines"], strict=True)
        )
