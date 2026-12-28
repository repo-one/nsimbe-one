"""Payroll security (Day 7): permissions per endpoint group, segregation of duties, own-only
payslips, auditor read-only, no SYS_ADMIN access, cross-company 404."""

import api_factories
import bar_journeys
import pytest
from api_factories import add_role
from bar_journeys import G, api, call

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
HR = bar_journeys.PAYROLL_PREPARER
FC = bar_journeys.PAYROLL_APPROVER
AUDITOR = "samuel.fenwick"
EMPLOYEE = "callum.reid"
PM = "michael.brennan"
SYSADMIN = "daniel.pryor"
FOREIGN = "stefan.kruger"


@pytest.fixture
def ctx(d3_env):
    return api_factories.d4_context(d3_env)


def code(response) -> str:
    return response.json()["detail"]["code"]


def url(run, tail=""):
    return f"/payroll-runs/{run['id']}{tail}"


def read_paths(ctx, run):
    company = {"company_id": ctx["company"]}
    return [
        ("/payroll-runs", company),
        (url(run), {}),
        (url(run, "/net-pay-candidates"), {}),
        (url(run, "/allocation"), {}),
        (f"/payslips/{run['id']}/{run['payslips'][0]['employee_id']}", {}),
        ("/payroll-liabilities", company),
        ("/employee-loans", company),
        ("/payroll-rule-sets", company),
    ]


def test_readers_and_non_readers_of_payroll(ctx):
    run = bar_journeys.prepare_g_run(ctx)
    for user in (HR, FC, AUDITOR, "alison.crowther", "nicholas.ashdown"):
        for path, params in read_paths(ctx, run):
            assert call(ctx, user, "GET", path, **params).status_code == 200, (user, path)
    for user in (EMPLOYEE, PM, "hannah.doyle", "james.holloway", "sophie.hartley", SYSADMIN):
        for path, params in read_paths(ctx, run):
            assert call(ctx, user, "GET", path, **params).status_code in (403, 404), (user, path)
    for user in (EMPLOYEE, PM, SYSADMIN):
        assert call(ctx, user, "GET", url(run)).status_code == 403


def test_only_hr_prepares_and_only_finance_decides(ctx):
    run = bar_journeys.prepare_g_run(ctx)
    for user in (FC, AUDITOR, EMPLOYEE, PM, SYSADMIN):
        assert (
            call(ctx, user, "POST", "/payroll-runs", bar_journeys.g_run_body(ctx)).status_code
            == 403
        )
        for tail in ("/calculate", "/submit"):
            assert call(ctx, user, "POST", url(run, tail)).status_code == 403, (user, tail)
        assert (
            call(
                ctx, user, "PUT", url(run, "/inputs"), bar_journeys.g_overtime_inputs()
            ).status_code
            == 403
        )
    for user in (HR, AUDITOR, EMPLOYEE, PM, SYSADMIN):
        for tail, body in (
            ("/approve", None),
            ("/reject", {"reason": "Not allowed"}),
            ("/pay", None),
            ("/adopt-net-pay", {"journal_id": 1}),
        ):
            refused = call(ctx, user, "POST", url(run, tail), body)
            assert (refused.status_code, code(refused)) == (403, "forbidden"), (user, tail)
    assert api(ctx, FC, "GET", url(run))["status"] == "pending_approval"


def test_the_preparer_with_approval_rights_still_cannot_decide_their_own_run(ctx):
    add_role(ctx["env"], HR, "FC", "MCUK")
    run = bar_journeys.prepare_g_run(ctx)
    for tail, body in (("/approve", None), ("/reject", {"reason": "Own run"})):
        refused = call(ctx, HR, "POST", url(run, tail), body)
        assert (refused.status_code, code(refused)) == (403, "segregation_of_duties")
    assert api(ctx, HR, "GET", url(run))["allowed_actions"] == []
    approved = api(ctx, FC, "POST", url(run, "/approve"))
    for tail, body in (
        ("/pay", None),
        ("/adopt-net-pay", {"journal_id": approved["journal"]["id"]}),
    ):
        refused = call(ctx, HR, "POST", url(run, tail), body)
        assert (refused.status_code, code(refused)) == (403, "segregation_of_duties")
    assert api(ctx, HR, "GET", url(run))["allowed_actions"] == []
    assert api(ctx, FC, "GET", url(run))["allowed_actions"] == ["pay"]


def test_the_auditor_reads_everything_and_never_writes(ctx):
    run = bar_journeys.prepare_g_run(ctx)
    assert api(ctx, AUDITOR, "GET", url(run))["allowed_actions"] == []
    assert (
        api(ctx, AUDITOR, "GET", f"/employees/{run['payslips'][0]['employee_id']}")["pay_visible"]
        is True
    )
    for method, path, body in (
        ("PUT", url(run, "/inputs"), bar_journeys.g_overtime_inputs()),
        ("POST", url(run, "/calculate"), None),
        ("POST", url(run, "/approve"), None),
        ("POST", "/employees", {}),
    ):
        assert call(ctx, AUDITOR, method, path, body).status_code in (403, 422)
    refused = call(ctx, AUDITOR, "POST", url(run, "/approve"))
    assert refused.status_code == 403


def test_payslips_are_own_only_for_employees_and_only_once_approved(ctx):
    run = bar_journeys.prepare_g_run(ctx)
    employees = api(ctx, HR, "GET", "/employees", company_id=ctx["company"], limit=200)["items"]
    me = next(e for e in employees if e["full_name"] == "Callum Reid")
    # Callum is not on the demo pay group: he has no payslip; nobody else's is his to see.
    for item in run["payslips"]:
        assert (
            call(ctx, EMPLOYEE, "GET", f"/payslips/{run['id']}/{item['employee_id']}").status_code
            == 404
        )
    assert call(ctx, EMPLOYEE, "GET", f"/payslips/{run['id']}/{me['id']}").status_code == 404
    assert (
        call(
            ctx, PM, "GET", f"/payslips/{run['id']}/{run['payslips'][0]['employee_id']}"
        ).status_code
        == 404
    )


def test_an_employee_in_the_run_reads_only_their_own_payslip_after_approval(ctx):
    # Link a G employee to a user, so self-service has something to read.
    from sqlalchemy import select

    from app.models import Employee

    number = G["inputs"]["employees"][0]["id"]
    other = G["inputs"]["employees"][1]["id"]
    with ctx["env"].session() as db:
        mine = db.scalar(select(Employee).where(Employee.employee_number == number))
        previous = db.scalar(
            select(Employee).where(Employee.user_id == ctx["env"].user_ids[EMPLOYEE])
        )
        previous.user_id = None
        db.flush()
        mine.user_id = ctx["env"].user_ids[EMPLOYEE]
        db.commit()
    run = bar_journeys.prepare_g_run(ctx)
    by_number = {p["employee_number"]: p["employee_id"] for p in run["payslips"]}
    assert (
        call(ctx, EMPLOYEE, "GET", f"/payslips/{run['id']}/{by_number[number]}").status_code == 404
    )
    api(ctx, FC, "POST", url(run, "/approve"))
    own = api(ctx, EMPLOYEE, "GET", f"/payslips/{run['id']}/{by_number[number]}")
    assert own["employee_number"] == number
    assert (
        own["components"]["net_pay_minor"] == G["expected"]["per_employee"][number]["net_pay_minor"]
    )
    assert own["scope_warning"] == G["inputs"]["scope_warning"]
    assert (
        call(ctx, EMPLOYEE, "GET", f"/payslips/{run['id']}/{by_number[other]}").status_code == 404
    )
    assert call(ctx, EMPLOYEE, "GET", url(run)).status_code == 403
    detail = api(ctx, EMPLOYEE, "GET", f"/employees/{by_number[number]}")
    assert [p["run_id"] for p in detail["pay"]["payslips"]] == [run["id"]]


def test_other_companies_get_404_everywhere(ctx):
    run = bar_journeys.prepare_g_run(ctx)
    for path, params in read_paths(ctx, run):
        assert call(ctx, FOREIGN, "GET", path, **params).status_code == 404, path
    for tail, body in (("/calculate", None), ("/approve", None), ("/pay", None),
                       ("/reject", {"reason": "Foreign"}),
                       ("/adopt-net-pay", {"journal_id": 1})):  # fmt: skip
        assert call(ctx, FOREIGN, "POST", url(run, tail), body).status_code == 404, tail
    assert (
        call(ctx, FOREIGN, "PUT", url(run, "/inputs"), bar_journeys.g_overtime_inputs()).status_code
        == 404
    )
    assert (
        call(ctx, FOREIGN, "POST", "/payroll-runs", bar_journeys.g_run_body(ctx)).status_code == 404
    )
    assert call(ctx, HR, "GET", "/payroll-runs/999999").status_code == 404
    assert call(ctx, HR, "GET", "/payroll-runs/0").status_code == 422


def test_payroll_is_not_built_for_other_companies(ctx):
    mieg = ctx["env"].company_ids["MIEG"]
    # MIEG has no stored rule set: the run cannot be created even by its own HR officer.
    body = bar_journeys.g_run_body(ctx, company_id=mieg, pay_group="DE-MONTHLY")
    refused = call(ctx, "sabine.wagner", "POST", "/payroll-runs", body)
    assert refused.status_code in (409, 422)


def test_the_queue_offers_a_pending_run_to_finance_never_to_the_preparer(ctx):
    run = bar_journeys.prepare_g_run(ctx)

    def items(user):
        return [i for i in api(ctx, user, "GET", "/approvals", company_id=ctx["company"])["items"]
                if i["type"] == "payroll_run"]  # fmt: skip

    (item,) = items(FC)
    assert (item["id"], item["number"], item["action"]) == (run["id"], run["run_number"], "approve")
    assert item["amount_minor"] == G["expected"]["totals"]["employer_cost_minor"]
    assert items(HR) == [] and items(AUDITOR) == [] and items(EMPLOYEE) == []
    api(ctx, FC, "POST", url(run, "/approve"))
    assert items(FC) == []
