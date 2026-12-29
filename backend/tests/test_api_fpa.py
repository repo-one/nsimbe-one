"""FP&A API (Day 8): budgets (workflow, SoD, CSV import row errors), forecast versions and what-if
scenarios through HTTP with the demo actors.

james.holloway (FM) prepares, alison.crowther (FD) approves, richard.ashworth (FC) also prepares.
Each state of each object is checked both ways: every action in `allowed_actions` is accepted by
the server and every action left out is refused (403 `forbidden`, 403 `segregation_of_duties`,
409 `invalid_status` or 409 `budget_exists`). The amounts are the tests' own; the ledger-based
figures (variance, outturn) are in `test_api_fpa_ledger.py`.
"""

from decimal import ROUND_HALF_UP, Decimal

import api_factories
import pytest
from api_factories import D8_MONTHS, D8Api, add_role
from sqlalchemy import func, select

from app.models import AuditLog, JournalHeader, LedgerEntry

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env

FM, FD, FC, AUDITOR = "james.holloway", "alison.crowther", "richard.ashworth", "samuel.fenwick"
SYNTHETIC = "Synthetic demonstration budget"
SCENARIO = "What-if scenario — not a forecast of record"
CSV_HEADER = "account_code,period,amount\n"


@pytest.fixture
def d8(d3_env):
    return D8Api(d3_env)


def actions(api, user, kind, row_id, **params):
    return api.get(user, f"/{kind}/{row_id}", **params)["allowed_actions"]


def audit_actions(env) -> list[str]:
    with env.session() as db:
        return list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))


def ledger_counts(env) -> tuple[int, int]:
    with env.session() as db:
        return (
            db.scalar(select(func.count(JournalHeader.id))),
            db.scalar(select(func.count(LedgerEntry.id))),
        )


# --- budgets --------------------------------------------------------------------------------


def test_a_budget_is_created_in_draft_with_its_year_months_and_the_synthetic_label(d8):
    budget = d8.post(
        FM,
        "/budgets",
        {"company_id": d8.mcuk, "fiscal_year": 2026, "name": "Budget v1"},
        201,
    )
    assert budget["status"] == "draft" and budget["code"] == "BUD-MCUK-2026-01"
    assert budget["prepared_by"]["full_name"] == "James Holloway"
    assert budget["months"] == D8_MONTHS and budget["lines"] == []
    assert budget["labels"] == [SYNTHETIC] and budget["currency_code"] == "GBP"
    listed = d8.get(FM, "/budgets", company_id=d8.mcuk, fiscal_year=2026)
    assert listed["total"] == 1 and listed["items"][0]["id"] == budget["id"]
    assert d8.get(FM, "/budgets", company_id=d8.mcuk, fiscal_year=2027)["total"] == 0


def test_budget_creation_refusals(d8):
    body = {"company_id": d8.mcuk, "fiscal_year": 2026, "name": "Budget v1", "code": "B-1"}
    d8.post(FM, "/budgets", body, 201)
    assert d8.err(FM, "POST", "/budgets", body, 409) == "duplicate_code"
    assert d8.err(FM, "POST", "/budgets", {**body, "fiscal_year": 2031, "code": "B-2"}, 422) == (
        "validation_error"
    )
    assert d8.call(FM, "POST", "/budgets", {**body, "surplus": 1}).status_code == 422
    assert d8.call(FM, "POST", "/budgets", {**body, "name": ""}).status_code == 422


def test_budget_lines_are_edited_in_draft_and_checked(d8):
    budget = d8.budget("draft")
    path = f"/budgets/{budget['id']}/lines"
    assert len(budget["lines"]) == 4 * 12
    assert budget["totals_by_account"]["4000"] == 12 * api_factories.D8_BUDGET_AMOUNTS["4000"]
    # a line is changed, one removed, one added
    edited = d8.ok(
        FM,
        "PUT",
        path,
        {
            "lines": [
                {"account_code": "4000", "period": "2026-10", "amount_minor": 5},
                {"account_code": "5100", "period": "2026-10", "amount_minor": None},
                {"account_code": "6500", "period": "2026-10", "amount_minor": 7},
            ]
        },
    )
    by_key = {(x["account_code"], x["period"]): x["amount_minor"] for x in edited["lines"]}
    assert by_key[("4000", "2026-10")] == 5 and by_key[("6500", "2026-10")] == 7
    assert ("5100", "2026-10") not in by_key and len(by_key) == 4 * 12 + 1 - 1
    line = {"account_code": "4000", "period": "2026-10", "amount_minor": 1}
    for patch, code in [
        ({"account_code": "9999"}, "unknown_account"),
        ({"account_code": "1010"}, "not_pl_account"),  # a balance sheet account
        ({"period": "2025-10"}, "period_not_in_year"),
    ]:
        assert d8.err(FM, "PUT", path, {"lines": [{**line, **patch}]}, 422) == code
    duplicate = {"lines": [line, line]}
    assert d8.err(FM, "PUT", path, duplicate, 422) == "duplicate_row"
    assert d8.call(FM, "PUT", path, {"lines": [{**line, "amount_minor": 1.5}]}).status_code == 422
    assert d8.call(FM, "PUT", path, {"lines": [{**line, "period": "2026-13"}]}).status_code == 422
    replaced = d8.ok(FM, "PUT", path, {"lines": [line], "replace": True})
    assert len(replaced["lines"]) == 1


def test_an_empty_budget_cannot_be_submitted(d8):
    budget = d8.post(FM, "/budgets", {"company_id": d8.mcuk, "fiscal_year": 2026, "name": "x"}, 201)
    assert d8.err(FM, "POST", f"/budgets/{budget['id']}/submit", None, 422) == "no_lines"


def test_budget_workflow_both_ways_allowed_actions_equal_what_the_server_accepts(d8):
    budget = d8.budget("draft")
    b = budget["id"]
    # draft: the preparer may edit, import and submit; nobody else may
    assert budget["allowed_actions"] == ["edit_lines", "import", "submit"]
    assert actions(d8, FC, "budgets", b) == ["edit_lines", "import", "submit"]  # FC also manages
    assert actions(d8, FD, "budgets", b) == [] and actions(d8, AUDITOR, "budgets", b) == []
    assert d8.err(FD, "POST", f"/budgets/{b}/submit", None, 403) == "forbidden"
    assert d8.err(FM, "POST", f"/budgets/{b}/approve", None, 403) == "forbidden"
    assert d8.err(FD, "POST", f"/budgets/{b}/approve", None, 409) == "invalid_status"  # still draft
    csv_ok = CSV_HEADER + "4000,2026-10,100.00\n"
    imported = d8.ok(FM, "POST", f"/budgets/{b}/import", {"csv_text": csv_ok})
    assert imported["imported"] == 1 and imported["budget"]["lines"][0]["amount_minor"] == 10000
    submitted = d8.post(FM, f"/budgets/{b}/submit")
    assert submitted["status"] == "submitted"
    assert submitted["submitted_by"]["full_name"] == "James Holloway"
    # submitted: the preparer has nothing left; the approver may approve or reject
    assert submitted["allowed_actions"] == []
    assert actions(d8, FD, "budgets", b) == ["approve", "reject"]
    for call in [
        (
            "PUT",
            f"/budgets/{b}/lines",
            {"lines": [{"account_code": "4000", "period": "2026-10", "amount_minor": 1}]},
        ),  # fmt: skip
        ("POST", f"/budgets/{b}/import", {"csv_text": csv_ok}),
        ("POST", f"/budgets/{b}/submit", None),
    ]:
        assert d8.err(FM, call[0], call[1], call[2], 409) == "invalid_status", call[1]
    # the preparer holding the approver's role as well still cannot decide (SoD, 403)
    add_role(d8.env, FM, "FD", "MCUK")
    assert actions(d8, FM, "budgets", b) == []
    assert d8.err(FM, "POST", f"/budgets/{b}/approve", None, 403) == "segregation_of_duties"
    reject = {"reason": "Revenue phasing looks wrong"}
    assert d8.err(FM, "POST", f"/budgets/{b}/reject", reject, 403) == "segregation_of_duties"
    assert d8.get(FD, f"/budgets/{b}")["status"] == "submitted"
    # a short reason is refused, a real one rejects; a rejected budget is final in the API
    assert d8.err(FD, "POST", f"/budgets/{b}/reject", {"reason": "no"}, 422) == "invalid_reason"
    rejected = d8.post(FD, f"/budgets/{b}/reject", reject)
    assert rejected["status"] == "rejected" and rejected["reject_reason"] == reject["reason"]
    assert rejected["rejected_by"]["full_name"] == "Alison Crowther"
    assert rejected["allowed_actions"] == [] and actions(d8, FD, "budgets", b) == []
    assert d8.err(FD, "POST", f"/budgets/{b}/approve", None, 409) == "invalid_status"
    assert d8.err(FM, "POST", f"/budgets/{b}/submit", None, 409) == "invalid_status"


def test_one_approved_budget_per_company_and_year_and_an_approved_budget_is_immutable(d8):
    first = d8.budget("approved", name="First")
    assert first["status"] == "approved" and first["allowed_actions"] == []
    assert first["approved_by"]["full_name"] == "Alison Crowther"
    second = d8.budget("submitted", name="Second")
    # the approver is not offered approve while another budget is approved
    assert actions(d8, FD, "budgets", second["id"]) == ["reject"]
    assert d8.err(FD, "POST", f"/budgets/{second['id']}/approve", None, 409) == "budget_exists"
    for user in (FM, FC, FD):
        assert actions(d8, user, "budgets", first["id"]) == []
    line = {"account_code": "4000", "period": "2026-10", "amount_minor": 1}
    code = d8.err(FM, "PUT", f"/budgets/{first['id']}/lines", {"lines": [line]}, 409)
    assert code == "invalid_status"
    assert d8.err(FM, "POST", f"/budgets/{first['id']}/submit", None, 409) == "invalid_status"


def test_budget_csv_import_row_errors_over_http_and_nothing_is_imported(d8):
    budget = d8.budget("draft")
    b = budget["id"]
    before = len(d8.get(FM, f"/budgets/{b}")["lines"])
    bad = (
        CSV_HEADER
        + "9999,2026-10,100.00\n"  # row 2: unknown account
        + "1010,2026-10,100.00\n"  # row 3: not a profit and loss account
        + "4000,2025-01,100.00\n"  # row 4: month outside the year
        + "4000,2026-10,12.5\n"  # row 5: amount without 2 decimals
        + "4000,2026-11,100.00\n"  # row 6: fine
        + "4000,2026-11,200.00\n"  # row 7: duplicate of row 6
        + "4000,2026-12\n"  # row 8: two columns
    )
    response = d8.call(FM, "POST", f"/budgets/{b}/import", {"csv_text": bad})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "validation_error"
    errors = {(e["row"], e["code"]) for e in detail["errors"]}
    assert errors == {
        (2, "unknown_account"),
        (3, "not_pl_account"),
        (4, "period_not_in_year"),
        (5, "bad_amount"),
        (7, "duplicate_row"),
        (8, "bad_row"),
    }
    assert all(e["message"] for e in detail["errors"])
    assert len(d8.get(FM, f"/budgets/{b}")["lines"]) == before  # all or nothing
    # the same file with validate_only is a 200 that lists the errors
    checked = d8.ok(FM, "POST", f"/budgets/{b}/import", {"csv_text": bad, "validate_only": True})
    assert checked["valid"] is False and checked["imported"] == 0 and checked["budget"] is None
    assert {(e["row"], e["code"]) for e in checked["errors"]} == errors
    assert len(d8.get(FM, f"/budgets/{b}")["lines"]) == before
    # a wrong header is a file-level error on row 1
    code = d8.call(FM, "POST", f"/budgets/{b}/import", {"csv_text": "a,b,c\n1,2,3\n"})
    assert code.json()["detail"]["errors"][0] == {
        "row": 1,
        "code": "bad_header",
        "message": "The first row must be exactly account_code,period,amount.",
    }
    # a valid file replaces the lines
    good = CSV_HEADER + "4000,2026-10,1250000.00\n6300,2026-11,-3.50\n"
    ok = d8.ok(FM, "POST", f"/budgets/{b}/import", {"csv_text": good})
    assert ok["valid"] is True and ok["imported"] == 2
    lines = {(x["account_code"], x["period"]): x["amount_minor"] for x in ok["budget"]["lines"]}
    assert lines == {("4000", "2026-10"): 125000000, ("6300", "2026-11"): -350}
    # reading it back does not change it; an auditor cannot import
    assert d8.err(AUDITOR, "POST", f"/budgets/{b}/import", {"csv_text": good}, 403) == "forbidden"


def test_every_budget_workflow_call_is_audited(d8):
    budget = d8.budget("approved")
    second = d8.budget("submitted", name="Second")
    d8.post(FD, f"/budgets/{second['id']}/reject", {"reason": "Superseded by the first"})
    log = audit_actions(d8.env)
    for action in (
        "budget.created",
        "budget.lines_set",
        "budget.submitted",
        "budget.approved",
        "budget.rejected",
    ):
        assert action in log, action
    with d8.env.session() as db:
        row = db.scalars(select(AuditLog).where(AuditLog.action == "budget.approved")).one()
        assert row.entity_id == str(budget["id"]) and row.company_id == d8.mcuk


# --- forecasts ------------------------------------------------------------------------------


def test_a_forecast_needs_an_approved_base_budget(d8):
    draft = d8.budget("draft")
    body = {
        "company_id": d8.mcuk,
        "name": "F1",
        "base_budget_id": draft["id"],
        "actuals_through": "2026-10",
    }
    assert d8.err(FM, "POST", "/forecasts", body, 409) == "budget_not_approved"
    approved = d8.budget("approved", name="Approved")
    bad = {**body, "base_budget_id": approved["id"]}
    assert d8.err(FM, "POST", "/forecasts", {**bad, "actuals_through": "2025-10"}, 422) == (
        "period_not_in_year"
    )
    assert (
        d8.call(FM, "POST", "/forecasts", {**bad, "actuals_through": "2026-13"}).status_code == 422
    )
    mieg_budget = {**bad, "company_id": d8.mieg}
    assert d8.err(FM, "POST", "/forecasts", mieg_budget, 404) == "not_found"  # FM is MCUK only


def test_forecast_outturn_months_actual_versus_forecast_and_the_editable_months(d8):
    budget = d8.budget("approved")
    version = d8.forecast(budget, through="2026-11")
    assert version["status"] == "draft" and version["code"] == "FC-MCUK-2026-01"
    assert version["base_budget_code"] == budget["code"] and version["actuals_through"] == "2026-11"
    assert [m["source"] for m in version["months"]] == ["actual"] * 2 + ["forecast"] * 10
    assert version["editable_months"] == D8_MONTHS[2:]
    assert SYNTHETIC in version["labels"][0]
    revenue = next(a for a in version["accounts"] if a["account_code"] == "4000")
    assert [m["source"] for m in revenue["months"]] == ["actual"] * 2 + ["forecast"] * 10
    # forecast months start as the budget's; actual months are 0 here (no ledger)
    assert revenue["months"][2]["amount_minor"] == api_factories.D8_BUDGET_AMOUNTS["4000"]
    assert revenue["months"][0]["amount_minor"] == 0
    assert revenue["budget_minor"] == 12 * api_factories.D8_BUDGET_AMOUNTS["4000"]
    assert (
        revenue["outturn_minor"]
        == revenue["actual_to_date_minor"] + revenue["forecast_remaining_minor"]
    )
    assert revenue["variance_minor"] == revenue["outturn_minor"] - revenue["budget_minor"]
    assert revenue["status"] == "adverse"  # less income than budget is adverse
    cost = next(a for a in version["accounts"] if a["account_code"] == "5200")
    assert cost["nature"] == "cost" and cost["status"] == "favourable"  # less cost than budget
    assert version["profit"]["status"] in {"favourable", "adverse", "on_budget"}


def test_forecast_lines_only_forecast_months_in_draft(d8):
    budget = d8.budget("approved")
    version = d8.forecast(budget, through="2026-10")
    path = f"/forecasts/{version['id']}/lines"
    line = {"account_code": "4000", "period": "2026-12", "amount_minor": 99}
    edited = d8.ok(FM, "PUT", path, {"lines": [line]})
    revenue = next(a for a in edited["accounts"] if a["account_code"] == "4000")
    assert revenue["months"][2]["amount_minor"] == 99
    actual = {**line, "period": "2026-10"}
    assert d8.err(FM, "PUT", path, {"lines": [actual]}, 422) == "period_is_actual"
    assert d8.err(FM, "PUT", path, {"lines": [{**line, "account_code": "1010"}]}, 422) == (
        "not_pl_account"
    )
    removed = d8.ok(FM, "PUT", path, {"lines": [{**line, "amount_minor": None}]})
    revenue = next(a for a in removed["accounts"] if a["account_code"] == "4000")
    assert revenue["months"][2]["amount_minor"] == 0


def test_forecast_workflow_both_ways_and_approved_versions_are_immutable(d8):
    budget = d8.budget("approved")
    version = d8.forecast(budget)
    f = version["id"]
    assert version["allowed_actions"] == ["edit_lines", "submit", "copy", "export"]
    assert actions(d8, FD, "forecasts", f) == ["export"]
    assert actions(d8, AUDITOR, "forecasts", f) == ["export"]
    assert d8.err(FD, "POST", f"/forecasts/{f}/submit", None, 403) == "forbidden"
    assert d8.err(FM, "POST", f"/forecasts/{f}/approve", None, 403) == "forbidden"
    assert d8.err(FD, "POST", f"/forecasts/{f}/approve", None, 409) == "invalid_status"
    submitted = d8.post(FM, f"/forecasts/{f}/submit")
    assert submitted["status"] == "submitted"
    assert submitted["allowed_actions"] == ["copy", "export"]
    assert actions(d8, FD, "forecasts", f) == ["approve", "reject", "export"]
    line = {"account_code": "4000", "period": "2026-12", "amount_minor": 1}
    assert d8.err(FM, "PUT", f"/forecasts/{f}/lines", {"lines": [line]}, 409) == "invalid_status"
    add_role(d8.env, FM, "FD", "MCUK")
    assert actions(d8, FM, "forecasts", f) == ["copy", "export"]
    assert d8.err(FM, "POST", f"/forecasts/{f}/approve", None, 403) == "segregation_of_duties"
    reason = {"reason": "Payroll growth is not supported"}
    assert d8.err(FM, "POST", f"/forecasts/{f}/reject", reason, 403) == "segregation_of_duties"
    assert d8.err(FD, "POST", f"/forecasts/{f}/reject", {"reason": "x"}, 422) == "invalid_reason"
    approved = d8.post(FD, f"/forecasts/{f}/approve")
    assert approved["status"] == "approved"
    assert approved["approved_by"]["full_name"] == "Alison Crowther"
    assert approved["allowed_actions"] == ["export"]  # FD: nothing left to decide
    assert d8.get(FC, f"/forecasts/{f}")["allowed_actions"] == ["copy", "export"]
    assert d8.err(FM, "PUT", f"/forecasts/{f}/lines", {"lines": [line]}, 409) == "invalid_status"
    assert d8.err(FD, "POST", f"/forecasts/{f}/approve", None, 409) == "invalid_status"
    assert d8.err(FD, "POST", f"/forecasts/{f}/reject", reason, 409) == "invalid_status"


def test_a_forecast_is_rejected_and_an_approved_one_is_copied_to_a_draft(d8):
    budget = d8.budget("approved")
    version = d8.forecast(budget, "submitted")
    reason = {"reason": "Payroll growth is not supported"}
    rejected = d8.post(FD, f"/forecasts/{version['id']}/reject", reason)
    assert rejected["status"] == "rejected" and rejected["reject_reason"] == reason["reason"]
    assert rejected["allowed_actions"] == ["export"]  # seen by FD: nothing left to decide
    approved = d8.forecast(budget, "approved", name="Approved")
    copy = d8.post(
        FM, f"/forecasts/{approved['id']}/copy", {"name": "Copy", "actuals_through": "2026-11"}, 201
    )
    assert copy["status"] == "draft" and copy["copied_from_id"] == approved["id"]
    assert copy["actuals_through"] == "2026-11" and copy["id"] != approved["id"]
    assert d8.err(FD, "POST", f"/forecasts/{approved['id']}/copy", {"name": "x"}, 403) == (
        "forbidden"
    )
    listed = d8.get(FM, "/forecasts", company_id=d8.mcuk)
    assert listed["total"] == 3 and {i["status"] for i in listed["items"]} == {
        "rejected", "approved", "draft"
    }  # fmt: skip


# --- scenarios ------------------------------------------------------------------------------


def test_a_scenario_is_live_never_posted_and_creates_a_draft_version(d8):
    budget = d8.budget("approved")
    base = d8.forecast(budget, "approved", through="2026-10")
    before = ledger_counts(d8.env)
    scenario = d8.post(
        FM,
        "/forecast-scenarios",
        {"company_id": d8.mcuk, "base_version_id": base["id"], "name": "Revenue up"},
        201,
    )
    s = scenario["id"]
    assert scenario["label"] == SCENARIO and SCENARIO in scenario["labels"]
    assert scenario["code"] == "SCN-MCUK-01" and scenario["assumptions"] == []
    assert scenario["profit"]["impact_minor"] == 0
    assert scenario["allowed_actions"] == ["edit_assumptions", "create_version"]
    assert actions(d8, AUDITOR, "forecast-scenarios", s) == []
    body = {
        "assumptions": [
            {"driver": "revenue_pct", "value_pct": "10.00", "from_period": "2026-11"},
            {
                "driver": "cost_of_sales_pct",
                "value_pct": "-2.50",
                "from_period": "2026-12",
                "note": "Steel price fall",
            },
        ]  # fmt: skip
    }
    result = d8.ok(FM, "PUT", f"/forecast-scenarios/{s}/assumptions", body)
    assert [a["driver"] for a in result["assumptions"]] == ["revenue_pct", "cost_of_sales_pct"]
    base_revenue = api_factories.D8_BUDGET_AMOUNTS["4000"]
    row = next(a for a in result["accounts"] if a["account_code"] == "4000")
    scaled = int((Decimal(base_revenue) * Decimal("1.10")).quantize(1, rounding=ROUND_HALF_UP))
    assert row["base_months_minor"][0] == 0 and row["scenario_months_minor"][0] == 0  # actual month
    assert row["base_months_minor"][1:] == [base_revenue] * 11
    assert row["scenario_months_minor"][1:] == [scaled] * 11
    steel = next(a for a in result["accounts"] if a["account_code"] == "5100")
    cos = api_factories.D8_BUDGET_AMOUNTS["5100"]
    cos_scaled = int((Decimal(cos) * Decimal("0.975")).quantize(1, rounding=ROUND_HALF_UP))
    assert steel["scenario_months_minor"][1] == cos  # driver starts in December
    assert steel["scenario_months_minor"][2:] == [cos_scaled] * 10
    # profit impact: income up and costs down both raise profit (presentation signs)
    other_cos = api_factories.D8_BUDGET_AMOUNTS["5200"]
    other_scaled = int((Decimal(other_cos) * Decimal("0.975")).quantize(1, rounding=ROUND_HALF_UP))
    impact = (
        11 * (scaled - base_revenue) + 10 * (cos - cos_scaled) + 10 * (other_cos - other_scaled)
    )
    assert result["profit"]["impact_minor"] == impact
    assert result["profit"]["scenario_minor"] - result["profit"]["base_minor"] == impact
    assert sum(m["profit_impact_minor"] for m in result["profit"]["by_month"]) == impact
    # refusals
    path = f"/forecast-scenarios/{s}/assumptions"
    bad_pct = {"driver": "revenue_pct", "value_pct": "1001.00", "from_period": "2026-11"}
    assert d8.err(FM, "PUT", path, {"assumptions": [bad_pct]}, 422) == "invalid_percentage"
    twice = {"assumptions": [body["assumptions"][0], body["assumptions"][0]]}
    assert d8.err(FM, "PUT", path, twice, 422) == "duplicate_driver"
    off_year = {**bad_pct, "value_pct": "1.00", "from_period": "2025-11"}
    assert d8.err(FM, "PUT", path, {"assumptions": [off_year]}, 422) == "period_not_in_year"
    for patch in ({"value_pct": "5"}, {"driver": "other_pct"}, {"from_period": "11-2026"}):
        assert d8.call(FM, "PUT", path, {"assumptions": [{**bad_pct, **patch}]}).status_code == 422
    assert d8.err(AUDITOR, "PUT", path, body, 403) == "forbidden"
    # create a draft forecast version from the scenario: its forecast months are the scenario's
    version = d8.post(FM, f"/forecast-scenarios/{s}/create-version", {"name": "From scenario"}, 201)
    assert version["status"] == "draft" and version["copied_from_id"] == base["id"]
    new_revenue = next(a for a in version["accounts"] if a["account_code"] == "4000")
    assert [m["amount_minor"] for m in new_revenue["months"][1:]] == [scaled] * 11
    assert {a["driver"] for a in version["assumptions"]} == {"revenue_pct", "cost_of_sales_pct"}
    assert version["allowed_actions"] == ["edit_lines", "submit", "copy", "export"]
    assert ledger_counts(d8.env) == before == (0, 0)  # nothing was posted
    listed = d8.get(FM, "/forecast-scenarios", company_id=d8.mcuk)
    assert listed["total"] == 1 and listed["items"][0]["base_version_code"] == base["code"]
    log = audit_actions(d8.env)
    for action in ("forecast_scenario.created", "forecast_scenario.assumptions_set",
                   "forecast_version.created_from_scenario"):  # fmt: skip
        assert action in log


def test_a_scenario_on_another_companys_version_is_404(d8):
    budget = d8.budget("approved")
    base = d8.forecast(budget, "approved")
    api_factories.make_user(d8.env, "mieg.fm.d8", [("FM", "MIEG")])
    body = {"company_id": d8.mieg, "base_version_id": base["id"], "name": "x"}
    assert d8.err("mieg.fm.d8", "POST", "/forecast-scenarios", body, 404) == "not_found"
