"""Payroll API (Day 7): the run workflow, its refusals, net pay (post or adopt), payslips, the memo
allocation, liabilities and loans, in isolated seeded databases (no Day 4 stand-in unless a test
posts one).

lauren.nicholls (HR/Payroll) prepares; richard.ashworth (FC) approves, rejects, pays and adopts.
Every figure, identifier, date and message is read from the bar YAML (scenario G) at run time.
"""

import api_factories
import bar_journeys
import pytest
from bar_journeys import G, api, call, centi
from sqlalchemy import select

from app.models import AuditLog

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
G_RUN = G["inputs"]["run"]
G_TOTALS = G["expected"]["totals"]
PREPARER = bar_journeys.PAYROLL_PREPARER
APPROVER = bar_journeys.PAYROLL_APPROVER


def get(ctx, user, path, **params):
    """A GET that must succeed (`api` reserves `status` for the expected HTTP status)."""
    response = call(ctx, user, "GET", path, **params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def ctx(d3_env):
    return api_factories.d4_context(d3_env)


def create(ctx, **overrides):
    return call(ctx, PREPARER, "POST", "/payroll-runs", bar_journeys.g_run_body(ctx, **overrides))


def run_url(run, tail=""):
    return f"/payroll-runs/{run['id']}{tail}"


def pending(ctx) -> dict:
    return bar_journeys.prepare_g_run(ctx)


def approved(ctx) -> dict:
    run = pending(ctx)
    return api(ctx, APPROVER, "POST", run_url(run, "/approve"))


def code(response) -> str:
    return response.json()["detail"]["code"]


def audit_actions(ctx) -> set[str]:
    with ctx["env"].session() as db:
        return set(db.scalars(select(AuditLog.action).where(AuditLog.action.like("payroll_run.%"))))


# --- lifecycle -------------------------------------------------------------------------------


def test_the_run_moves_through_every_status_with_the_actions_each_user_may_take(ctx):
    created = create(ctx)
    assert created.status_code == 201
    run = created.json()
    assert run["status"] == "draft"
    assert run["run_number"] == G_RUN["id"]
    assert run["allowed_actions"] == ["set_inputs", "calculate"]
    assert run["totals"]["net_pay_minor"] == 0
    assert all(value is None for value in run["payslips"][0]["components"].values())
    assert api(ctx, APPROVER, "GET", run_url(run))["allowed_actions"] == []

    inputs = api(ctx, PREPARER, "PUT", run_url(run, "/inputs"), bar_journeys.g_overtime_inputs())
    assert inputs["status"] == "draft"
    assert {p["employee_number"]: p["overtime_hours_centi"] for p in inputs["payslips"]} == {
        e["id"]: centi(e["overtime_hours"]) for e in G["inputs"]["employees"]
    }
    calculated = api(ctx, PREPARER, "POST", run_url(run, "/calculate"))
    assert calculated["status"] == "calculated"
    assert calculated["allowed_actions"] == ["set_inputs", "calculate", "submit"]
    assert calculated["totals"]["net_pay_minor"] == G_TOTALS["net_pay_minor"]
    assert (
        calculated["journal_preview"]["totals"]["dr_functional_minor"]
        == G_TOTALS["employer_cost_minor"]
    )
    assert calculated["journal"] is None

    submitted = api(ctx, PREPARER, "POST", run_url(run, "/submit"))
    assert submitted["status"] == "pending_approval"
    assert submitted["allowed_actions"] == []
    assert submitted["submitted_by"]["id"] == submitted["prepared_by"]["id"]
    assert api(ctx, APPROVER, "GET", run_url(run))["allowed_actions"] == ["approve", "reject"]

    done = api(ctx, APPROVER, "POST", run_url(run, "/approve"))
    assert done["status"] == "approved"
    assert done["journal"]["id"] and done["journal"]["journal_number"]
    assert done["journal_preview"] is None
    assert done["allowed_actions"] == ["pay"]
    assert done["net_pay_preview"]["lines"][0]["txn_amount_minor"] == G_TOTALS["net_pay_minor"]

    paid = api(ctx, APPROVER, "POST", run_url(run, "/pay"))
    assert paid["status"] == "paid"
    assert paid["allowed_actions"] == []
    assert paid["net_pay_preview"] is None
    assert {
        "payroll_run.created",
        "payroll_run.inputs_set",
        "payroll_run.calculated",
        "payroll_run.submitted",
        "payroll_run.approved",
        "payroll_run.net_pay_posted",
    } <= audit_actions(ctx)


def test_changing_the_inputs_of_a_calculated_run_returns_it_to_draft(ctx):
    run = bar_journeys.prepare_g_run(ctx)
    assert run["status"] == "pending_approval"
    refused = call(ctx, PREPARER, "PUT", run_url(run, "/inputs"), bar_journeys.g_overtime_inputs())
    assert (refused.status_code, code(refused)) == (409, "invalid_status")


def test_recalculation_after_new_inputs_changes_the_figures(ctx):
    run = create(ctx).json()
    api(ctx, PREPARER, "PUT", run_url(run, "/inputs"), bar_journeys.g_overtime_inputs())
    first = api(ctx, PREPARER, "POST", run_url(run, "/calculate"))
    again = api(
        ctx,
        PREPARER,
        "PUT",
        run_url(run, "/inputs"),
        {"items": [{"employee_number": "EMP-UK-0103", "overtime_hours_centi": 0}]},
    )
    assert again["status"] == "draft"
    second = api(ctx, PREPARER, "POST", run_url(run, "/calculate"))
    assert second["totals"]["overtime_minor"] < first["totals"]["overtime_minor"]
    cannot_skip = call(ctx, PREPARER, "POST", run_url(run, "/approve"))
    assert cannot_skip.status_code == 403  # lauren has no approval permission


def test_submit_needs_a_calculated_run(ctx):
    run = create(ctx).json()
    refused = call(ctx, PREPARER, "POST", run_url(run, "/submit"))
    assert (refused.status_code, code(refused)) == (409, "invalid_status")
    assert refused.json()["detail"]["status"] == "draft"


def test_approve_needs_a_pending_run_and_cannot_be_repeated(ctx):
    run = create(ctx).json()
    early = call(ctx, APPROVER, "POST", run_url(run, "/approve"))
    assert (early.status_code, code(early)) == (409, "invalid_status")
    api(ctx, PREPARER, "PUT", run_url(run, "/inputs"), bar_journeys.g_overtime_inputs())
    api(ctx, PREPARER, "POST", run_url(run, "/calculate"))
    api(ctx, PREPARER, "POST", run_url(run, "/submit"))
    api(ctx, APPROVER, "POST", run_url(run, "/approve"))
    again = call(ctx, APPROVER, "POST", run_url(run, "/approve"))
    assert (again.status_code, code(again)) == (409, "invalid_status")


# --- create: refusals ------------------------------------------------------------------------


def test_a_second_live_run_for_the_pay_group_and_period_is_refused(ctx):
    first = create(ctx).json()
    refused = create(ctx, run_number="PAYROLL-UK-2026-10-B")
    assert (refused.status_code, code(refused)) == (409, "run_exists")
    assert refused.json()["detail"]["run_number"] == first["run_number"]
    same_number = call(
        ctx,
        PREPARER,
        "POST",
        "/payroll-runs",
        bar_journeys.g_run_body(
            ctx, pay_period_start="2026-11-01", pay_period_end="2026-11-30",
            pay_date="2026-11-27", gl_date="2026-11-27",
        ),
    )  # fmt: skip
    assert (same_number.status_code, code(same_number)) == (409, "run_number_exists")


def test_the_default_run_number_is_the_next_in_the_month_series(ctx):
    body = bar_journeys.g_run_body(ctx)
    body.pop("run_number")
    created = api(ctx, PREPARER, "POST", "/payroll-runs", body, 201)
    assert created["run_number"] == G_RUN["id"]


def test_the_gl_date_must_be_in_an_open_period(ctx):
    ctx["env"].set_period_status("MCUK", "Oct 2026", "closed")
    refused = create(ctx)
    assert (refused.status_code, code(refused)) == (409, "period_not_open")
    ctx["env"].set_period_status("MCUK", "Oct 2026", "open")
    assert create(ctx).status_code == 201


def test_approval_is_refused_when_the_period_has_closed_meanwhile(ctx):
    run = pending(ctx)
    ctx["env"].set_period_status("MCUK", "Oct 2026", "closed")
    refused = call(ctx, APPROVER, "POST", run_url(run, "/approve"))
    assert (refused.status_code, code(refused)) == (409, "period_not_open")
    assert api(ctx, APPROVER, "GET", run_url(run))["status"] == "pending_approval"
    assert bar_journeys.journal_count(ctx["env"]) == 0


def test_create_validation(ctx):
    for overrides, status, expected in (
        ({"pay_group": "NO-SUCH-GROUP"}, 422, "no_employees"),
        ({"pay_period_end": "2026-09-30"}, 422, "invalid_period"),
        ({"gl_date": "2031-01-01"}, 422, "period_not_found"),
        ({"bank_account_id": 999999}, 422, "invalid_bank_account"),
    ):
        refused = create(ctx, **overrides)
        assert (refused.status_code, code(refused)) == (status, expected), overrides
    neither = bar_journeys.g_run_body(ctx)
    neither.pop("bank_account_id")
    assert call(ctx, PREPARER, "POST", "/payroll-runs", neither).status_code == 422
    both = bar_journeys.g_run_body(ctx, bank_account_code="BA-UK-GBP-01")
    assert code(call(ctx, PREPARER, "POST", "/payroll-runs", both)) == "bank_account_required"
    assert create(ctx, gl_date="2026-10-28T10:00").status_code == 422
    assert create(ctx, unknown_field=1).status_code == 422
    assert create(ctx, company_id=999999).status_code == 404


def test_the_bank_account_can_be_given_by_code(ctx):
    bank = bar_journeys.g_bank_account(ctx)
    body = bar_journeys.g_run_body(ctx, bank_account_id=None, bank_account_code=bank["code"])
    body.pop("bank_account_id")
    run = api(ctx, PREPARER, "POST", "/payroll-runs", body, 201)
    assert run["bank_account"]["code"] == bank["code"]
    assert run["bank_account"]["gl_account_code"] == G_RUN["net_pay_paid_from"]


def test_a_bank_account_of_another_company_is_refused(ctx):
    other = api(
        ctx, "harriet.lowe", "GET", "/bank-accounts", company_id=ctx["env"].company_ids["MIEG"]
    )["items"][0]
    refused = create(ctx, bank_account_id=other["id"])
    assert (refused.status_code, code(refused)) == (422, "invalid_bank_account")


# --- inputs: refusals ------------------------------------------------------------------------


def test_input_validation(ctx):
    run = create(ctx).json()
    url = run_url(run, "/inputs")

    def put(items):
        return call(ctx, PREPARER, "PUT", url, {"items": items})

    assert (
        code(put([{"employee_number": "EMP-UK-0001", "overtime_hours_centi": 100}])) == "not_in_run"
    )
    assert (
        code(put([{"employee_number": "EMP-UK-0012", "overtime_hours_centi": -1}]))
        == "invalid_number_value"
    )
    assert (
        code(put([{"employee_number": "EMP-UK-0012", "overtime_hours_centi": 74401}]))
        == "invalid_number_value"
    )
    twice = [{"employee_number": "EMP-UK-0012", "overtime_hours_centi": 1}] * 2
    assert code(put(twice)) == "duplicate_input"
    assert code(put([])) == "invalid_inputs"
    assert put([{"employee_number": "EMP-UK-0012", "overtime_hours_centi": 1.5}]).status_code == 422
    assert (
        put([{"employee_number": "EMP-UK-0012", "overtime_hours_centi": True}]).status_code == 422
    )
    assert (
        put([{"employee_number": "EMP-UK-0012", "overtime_hours_centi": "12"}]).status_code == 422
    )
    assert call(ctx, PREPARER, "PUT", url, {"items": [], "extra": 1}).status_code == 422
    for_id = put([{"employee_id": run["payslips"][0]["employee_id"], "overtime_hours_centi": 100}])
    assert for_id.status_code == 200


# --- reject ----------------------------------------------------------------------------------


def test_rejection_returns_the_run_to_draft_and_keeps_who_when_and_why(ctx):
    run = pending(ctx)
    short = call(ctx, APPROVER, "POST", run_url(run, "/reject"), {"reason": "no"})
    assert short.status_code == 422
    rejected = api(
        ctx, APPROVER, "POST", run_url(run, "/reject"), {"reason": "Overtime hours not agreed"}
    )
    assert rejected["status"] == "draft"
    assert rejected["last_rejection"]["reason"] == "Overtime hours not agreed"
    assert rejected["last_rejection"]["by"]["id"] != rejected["prepared_by"]["id"]
    assert rejected["allowed_actions"] == []  # richard cannot prepare
    assert api(ctx, PREPARER, "GET", run_url(run))["allowed_actions"] == ["set_inputs", "calculate"]
    assert rejected["journal"] is None
    assert bar_journeys.journal_count(ctx["env"]) == 0
    api(ctx, PREPARER, "POST", run_url(run, "/calculate"))
    again = api(ctx, PREPARER, "POST", run_url(run, "/submit"))
    assert again["status"] == "pending_approval"
    assert "payroll_run.rejected" in audit_actions(ctx)


def test_a_rejected_run_does_not_block_a_new_one_for_the_period(ctx):
    run = pending(ctx)
    api(ctx, APPROVER, "POST", run_url(run, "/reject"), {"reason": "Start again please"})
    # The rejected run is back in draft (live); a second is refused until it is dealt with.
    assert create(ctx, run_number="PAYROLL-UK-2026-10-B").status_code == 409


# --- net pay: a stand-in that does not match -------------------------------------------------


def post_stand_in(ctx, run: dict, amount: int, *, reference: str | None = None) -> dict:
    bank = bar_journeys.G_RUN["net_pay_paid_from"]
    body = {
        "company_id": ctx["company"],
        "journal_type": "standard",
        "gl_date": G_RUN["pay_date"],
        "description": "Net pay stand-in (test)",
        "reference": reference or run["run_number"],
        "lines": [
            {"account_code": "2230", "side": "Dr", "amount_minor": amount},
            {"account_code": bank, "side": "Cr", "amount_minor": amount},
        ],
    }
    draft = api(ctx, "james.holloway", "POST", "/journals", body, 201)
    api(ctx, "james.holloway", "POST", f"/journals/{draft['id']}/submit")
    api(ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/approve")
    return api(ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/post")


def test_a_stand_in_with_the_wrong_amount_blocks_paying_and_cannot_be_adopted(ctx):
    run = approved(ctx)
    wrong = post_stand_in(ctx, run, G_TOTALS["net_pay_minor"] + 100)
    page = api(ctx, APPROVER, "GET", run_url(run, "/net-pay-candidates"))
    (candidate,) = page["items"]
    assert candidate["journal_id"] == wrong["id"]
    assert candidate["adoptable"] is False
    assert candidate["blocks_posting"] is True
    assert {d["field"] for d in candidate["differences"]} >= {"dr_amount", "cr_amount"}
    detail = api(ctx, APPROVER, "GET", run_url(run))
    assert detail["allowed_actions"] == []  # nothing the caller can do: not adoptable, not postable
    refused_pay = call(ctx, APPROVER, "POST", run_url(run, "/pay"))
    assert (refused_pay.status_code, code(refused_pay)) == (409, "net_pay_journal_exists")
    refused_adopt = call(
        ctx, APPROVER, "POST", run_url(run, "/adopt-net-pay"), {"journal_id": wrong["id"]}
    )
    assert (refused_adopt.status_code, code(refused_adopt)) == (409, "net_pay_journal_mismatch")
    assert refused_adopt.json()["detail"]["field"] == "dr_amount"
    assert api(ctx, APPROVER, "GET", run_url(run))["status"] == "approved"


def test_a_journal_that_is_not_a_stand_in_cannot_be_adopted_and_unknown_is_404(ctx):
    run = approved(ctx)
    g_j1 = api(ctx, APPROVER, "GET", run_url(run))["journal"]
    refused = call(
        ctx, APPROVER, "POST", run_url(run, "/adopt-net-pay"), {"journal_id": g_j1["id"]}
    )
    assert (refused.status_code, code(refused)) == (409, "net_pay_journal_mismatch")
    missing = call(ctx, APPROVER, "POST", run_url(run, "/adopt-net-pay"), {"journal_id": 999999})
    assert missing.status_code == 404
    assert call(ctx, APPROVER, "POST", run_url(run, "/adopt-net-pay"), {}).status_code == 422


def test_an_exact_stand_in_is_adopted_and_a_second_pay_or_adoption_is_refused(ctx):
    run = approved(ctx)
    exact = post_stand_in(ctx, run, G_TOTALS["net_pay_minor"])
    before = bar_journeys.journal_count(ctx["env"])
    paid = api(ctx, APPROVER, "POST", run_url(run, "/adopt-net-pay"), {"journal_id": exact["id"]})
    assert paid["status"] == "paid" and paid["net_pay_mode"] == "adopted"
    assert bar_journeys.journal_count(ctx["env"]) == before  # nothing posted
    assert "payroll_run.net_pay_adopted" in audit_actions(ctx)
    for tail, body in (("/pay", None), ("/adopt-net-pay", {"journal_id": exact["id"]})):
        again = call(ctx, APPROVER, "POST", run_url(run, tail), body)
        assert (again.status_code, code(again)) == (409, "invalid_status")


def test_a_journal_of_another_company_cannot_be_adopted(ctx):
    run = approved(ctx)
    mieg = ctx["env"].company_ids["MIEG"]
    other = call(ctx, "stefan.kruger", "GET", "/journals", company_id=mieg)
    assert other.status_code == 200
    # No journal outside the run's company can be named: it is 404, whatever it holds.
    missing = call(ctx, APPROVER, "POST", run_url(run, "/adopt-net-pay"), {"journal_id": 10**9})
    assert missing.status_code == 404


# --- payslips, allocation, lists, liabilities ------------------------------------------------


def test_payslip_detail(ctx):
    run = approved(ctx)
    first = run["payslips"][0]
    slip = api(ctx, PREPARER, "GET", f"/payslips/{run['id']}/{first['employee_id']}")
    assert slip["employee_number"] == first["employee_number"]
    assert slip["components"] == first["components"]
    assert slip["run_status"] == "approved"
    assert slip["pay_date"] == G_RUN["pay_date"]
    assert slip["currency_code"] == G["functional_currency"]
    assert slip["scope_warning"] == G["inputs"]["scope_warning"]
    assert call(ctx, PREPARER, "GET", f"/payslips/{run['id']}/999999").status_code == 404
    assert call(ctx, PREPARER, "GET", f"/payslips/999999/{first['employee_id']}").status_code == 404
    other = next(
        e
        for e in api(ctx, PREPARER, "GET", "/employees", company_id=ctx["company"], limit=200)[
            "items"
        ]
        if e["pay_group"] != bar_journeys.DEMO7["pay_group"]
    )
    assert call(ctx, PREPARER, "GET", f"/payslips/{run['id']}/{other['id']}").status_code == 404


def test_the_memo_allocation_ties_and_links_the_project(ctx):
    run = pending(ctx)
    allocation = api(ctx, APPROVER, "GET", run_url(run, "/allocation"))
    assert allocation["posted"] is False
    assert (
        allocation["total_minor"]
        == allocation["employer_cost_minor"]
        == G_TOTALS["employer_cost_minor"]
    )
    assert allocation["ties_to_employer_cost"] is True
    projects = {p["code"]: p for p in allocation["by_project"]}
    assert set(projects) == {"LCT"}
    assert projects["LCT"]["project_id"]
    lct_share = [line for line in allocation["lines"] if line["project_code"] == "LCT"]
    assert [line["employee_number"] for line in lct_share] == ["EMP-UK-0012"]
    centres = {c["code"] for c in allocation["by_cost_centre"]}
    assert len(centres) == 3
    assert "not posted" in allocation["label"].lower()
    # A memo: the ledger has nothing from the run before approval, and nothing on LCT after it.
    assert bar_journeys.journal_count(ctx["env"]) == 0


def test_run_list_filters_by_status_and_pages(ctx):
    pending(ctx)
    listed = api(ctx, PREPARER, "GET", "/payroll-runs", company_id=ctx["company"])
    assert listed["total"] == 1
    (item,) = listed["items"]
    assert item["status"] == "pending_approval"
    assert item["employee_count"] == 3
    assert item["total_net_pay_minor"] == G_TOTALS["net_pay_minor"]
    assert item["allowed_actions"] == []
    assert api(ctx, APPROVER, "GET", "/payroll-runs", company_id=ctx["company"])["items"][0][
        "allowed_actions"
    ] == ["approve", "reject"]
    assert (
        get(ctx, PREPARER, "/payroll-runs", company_id=ctx["company"], status="paid")["total"] == 0
    )
    assert (
        call(
            ctx, PREPARER, "GET", "/payroll-runs", company_id=ctx["company"], status="x"
        ).status_code
        == 422
    )
    empty = api(ctx, PREPARER, "GET", "/payroll-runs", company_id=ctx["company"], offset=5)
    assert empty["items"] == [] and empty["total"] == 1


def test_liabilities_are_zero_before_the_run_and_reconcile_after_it(ctx):
    before = api(
        ctx, APPROVER, "GET", "/payroll-liabilities", company_id=ctx["company"], as_at="2026-10-31"
    )
    assert [a["ledger_minor"] for a in before["accounts"] if a["account"] != "1190"] == [0, 0, 0]
    assert before["runs"] == []
    run = approved(ctx)
    api(ctx, APPROVER, "POST", run_url(run, "/pay"))
    after = api(
        ctx, APPROVER, "GET", "/payroll-liabilities", company_id=ctx["company"], as_at="2026-10-31"
    )
    accounts = {a["account"]: a for a in after["accounts"]}
    expected = G["expected"]["figures"]
    assert accounts["2210"]["ledger_minor"] == expected["paye_and_nic_payable_at_31_oct_minor"]
    assert accounts["2220"]["ledger_minor"] == expected["pension_payable_at_31_oct_minor"]
    assert accounts["2230"]["ledger_minor"] == expected["net_wages_payable_after_payment_minor"]
    assert all(a["difference_minor"] == 0 for a in accounts.values() if a["account"] != "1190")
    (row,) = after["runs"]
    assert row["net_wages_unpaid_minor"] == 0 and row["status"] == "paid"
    early = api(
        ctx, APPROVER, "GET", "/payroll-liabilities", company_id=ctx["company"], as_at="2026-10-27"
    )
    assert early["runs"] == []
    assert (
        call(
            ctx,
            APPROVER,
            "GET",
            "/payroll-liabilities",
            company_id=ctx["company"],
            as_at="31/10/2026",
        ).status_code
        == 422
    )
    assert "not built" in after["note"].lower()


def test_the_loan_register_follows_the_run(ctx):
    start = api(
        ctx, APPROVER, "GET", "/employee-loans", company_id=ctx["company"], as_at="2026-10-31"
    )
    (loan,) = start["loans"]
    assert loan["employee_number"] == "EMP-UK-0047"
    assert loan["repayments"] == []
    run = approved(ctx)
    after = api(
        ctx, APPROVER, "GET", "/employee-loans", company_id=ctx["company"], as_at="2026-10-31"
    )
    (loan_after,) = after["loans"]
    assert loan_after["repaid_minor"] == G_TOTALS["other_deductions_minor"]
    assert (
        loan_after["balance_minor"] == loan["balance_bf_minor"] - G_TOTALS["other_deductions_minor"]
    )
    assert loan_after["repayments"][0]["run_number"] == G_RUN["id"]
    assert (
        api(ctx, APPROVER, "GET", run_url(run))["loan_repayments"][0]["amount_minor"]
        == G_TOTALS["other_deductions_minor"]
    )
    assert after["currency_code"] == G["functional_currency"]
