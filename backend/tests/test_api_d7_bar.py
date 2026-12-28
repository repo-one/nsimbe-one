"""BAR ACCEPTANCE THROUGH HTTP (Day 7: scenario G, payroll, and scenario B).

On the shared journey (the Day 3/4 walks with the reconciliation closed, Days 5 and 6, then
`bar_journeys.walk_day7`), through the API
only, with the demo actors of the Day 7 plan: lauren.nicholls (HR/Payroll) creates run
PAYROLL-UK-2026-10, enters the overtime hours, calculates and submits; richard.ashworth (FC)
approves, which posts G-J1; paying is refused because Day 4's L5 stand-in already carries the net
pay (409 `net_pay_journal_exists`); richard.ashworth adopts L5 as G-J2 (no posting, exactly one
posted net pay journal before and after). hannah.doyle reads scenario B's cost-flow view.

Every figure, identifier, date, rate and journal line is read from the frozen bar YAML
(docs/financial-rules/bar/scenario-{G,B}.yaml) at run time, and the pay group and actors from
`tests/fixtures/day7_demo.yaml`; nothing is copied into this file. Where no stand-in exists (an
ISOLATED seeded database) the run posts G-J2 itself and its lines equal the YAML.
"""

import re
from decimal import Decimal

import api_factories
import bar_journeys
import pytest
from bar_journeys import B, G, api, call, centi, journals_of

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d6_matched_template = api_factories.d6_matched_template
d7_ledger_template = api_factories.d7_ledger_template

G_INPUTS = G["inputs"]
G_RUN = G_INPUTS["run"]
G_EXPECTED = G["expected"]
G_PER_EMPLOYEE = G_EXPECTED["per_employee"]
G_TOTALS = G_EXPECTED["totals"]
G_FIGURES = G_EXPECTED["figures"]
G_JOURNALS = journals_of(G)
B_INPUTS = B["inputs"]
B_FIGURES = B["expected"]["figures"]
B_JOURNALS = journals_of(B)
PREPARER = bar_journeys.PAYROLL_PREPARER
APPROVER = bar_journeys.PAYROLL_APPROVER
TOTAL_KEYS = list(G_TOTALS)
EMPLOYEE_KEYS = list(next(iter(G_PER_EMPLOYEE.values())))
G_J1_ACCOUNTS = {line["account"] for line in G_JOURNALS["G-J1"]["lines"]}


def ledger_figure_key(key: str) -> str:
    """The API names the three ledger balances without the bar's date (`..._at_31_oct_minor`)."""
    return re.sub(r"_at_\d+_[a-z]+", "", key)


def assert_journal_lines(actual: list[dict], expected: dict, *, bank_ref: bool) -> None:
    """Every line of a bar journal against the GL journal detail: account, side, currency,
    amounts, rate, empty dimensions, line order."""
    assert len(actual) == len(expected["lines"]), expected["id"]
    for got, want in zip(actual, expected["lines"], strict=True):
        label = f"{expected['id']} line {want['line']}"
        assert got["line_number"] == want["line"], label
        assert got["account"]["code"] == want["account"], label
        assert got["side"] == want["side"], label
        assert got["currency_code"] == want["txn_currency"], label
        assert got["transaction_amount_minor"] == want["txn_amount_minor"], label
        assert got["exchange_rate"] == want["rate"], label
        assert got["functional_amount_minor"] == want["functional_amount_minor"], label
        dims = want["dimensions"]
        assert got["project"] is None, label
        assert got["cost_centre"] is None, label
        assert got["counterparty_type"] is None, label
        assert got["counterparty_code"] is None, label
        if bank_ref:
            assert got["bank_ref"] == dims.get("bank_ref"), label
        else:
            assert got["bank_ref"] is None, label


def assert_journal_header(actual: dict, expected: dict) -> None:
    assert actual["gl_date"] == expected["gl_date"], expected["id"]
    assert actual["status"] == expected["status"].lower() == "posted"
    assert actual["currency_code"] == G["functional_currency"]
    assert actual["total_debit_minor"] == expected["totals"]["dr_functional_minor"]
    assert actual["total_credit_minor"] == expected["totals"]["cr_functional_minor"]
    assert actual["imbalance_minor"] == 0


def slip(run: dict, number: str) -> dict:
    return next(p for p in run["payslips"] if p["employee_number"] == number)


@pytest.fixture(scope="module")
def walk(d6_matched_template, tmp_path_factory):
    """Day 7's walk through the API once on the Day 6 ledger world (the same walk builds the
    session `d7_ledger_template`); the tests read the recorded responses."""
    env = api_factories.open_env(d6_matched_template, tmp_path_factory.mktemp("d7bar"))
    ctx = api_factories.d4_context(env)
    bar_journeys.walk_day7(ctx)
    ctx["run"] = ctx["g_run_paid"]
    ctx["run_detail"] = api(ctx, APPROVER, "GET", f"/payroll-runs/{ctx['run']['id']}")
    ctx["allocation"] = api(ctx, APPROVER, "GET", f"/payroll-runs/{ctx['run']['id']}/allocation")
    ctx["rule_sets"] = api(ctx, PREPARER, "GET", "/payroll-rule-sets", company_id=ctx["company"])
    ctx["employees"] = {}
    for item in G_INPUTS["employees"]:
        found = api(ctx, PREPARER, "GET", "/employees", company_id=ctx["company"], q=item["id"])[
            "items"
        ]
        summary = next(e for e in found if e["employee_number"] == item["id"])
        ctx["employees"][item["id"]] = api(ctx, PREPARER, "GET", f"/employees/{summary['id']}")
    ctx["payslips"] = {
        number: api(
            ctx, PREPARER, "GET", f"/payslips/{ctx['run']['id']}/{ctx['employees'][number]['id']}"
        )
        for number in ctx["employees"]
    }
    ctx["tb"] = api(
        ctx, APPROVER, "GET", "/trial-balance", company_id=ctx["company"], as_at="2026-10-31"
    )
    yield ctx
    env.close()


@pytest.fixture(scope="module")
def baseline(d6_matched_template, tmp_path_factory):
    """The Day 6 ledger world with no Day 7 action: the reference for 'unchanged'."""
    env = api_factories.open_env(d6_matched_template, tmp_path_factory.mktemp("d7base"))
    ctx = api_factories.d4_context(env)
    ctx["tb"] = api(
        ctx, APPROVER, "GET", "/trial-balance", company_id=ctx["company"], as_at="2026-10-31"
    )
    bar_journeys.walk_b_cost_flow(ctx)
    yield ctx
    env.close()


# --- G inputs --------------------------------------------------------------------------------


def test_the_yaml_has_36_12_and_11_values():
    assert len(G_PER_EMPLOYEE) == 3
    assert len(EMPLOYEE_KEYS) == 12
    assert len(TOTAL_KEYS) == 12
    assert len(G_FIGURES) == 11


def test_run_inputs_equal_the_yaml(walk):
    run = walk["run"]
    assert run["run_number"] == G_RUN["id"]
    assert run["company_id"] == walk["company"]
    assert run["pay_group"] == bar_journeys.DEMO7["pay_group"]
    assert run["pay_period_start"] == G_RUN["pay_period_start"]
    assert run["pay_period_end"] == G_RUN["pay_period_end"]
    assert run["pay_date"] == G_RUN["pay_date"]
    assert run["gl_date"] == G_RUN["gl_date"]
    assert run["bank_account"]["gl_account_code"] == G_RUN["net_pay_paid_from"]
    assert run["currency_code"] == G["functional_currency"]
    assert run["employee_count"] == len(G_INPUTS["employees"])
    assert {p["employee_number"] for p in run["payslips"]} == set(G_PER_EMPLOYEE)


@pytest.mark.parametrize("item", G_INPUTS["employees"], ids=lambda e: e["id"])
def test_employee_inputs_equal_the_yaml(walk, item):
    employee = walk["employees"][item["id"]]
    assert employee["job_title"] == item["role"]
    assert employee["department"]["name"] == item["cost_centre"]
    assert employee["annual_salary_minor"] == item["annual_salary_minor"]
    assert employee["pay_visible"] is True
    assert employee["pay_group"] == bar_journeys.DEMO7["pay_group"]
    assert employee["pay_group_processed"] is True
    overtime = next(s for s in walk["run"]["payslips"] if s["employee_number"] == item["id"])
    assert overtime["overtime_hours_centi"] == centi(item["overtime_hours"])
    elements = employee["pay"]["pay_elements"]
    allowances = [e for e in elements if e["kind"] == "allowance"]
    deductions = [e for e in elements if e["kind"] == "post_tax_deduction"]
    allowance = item["allowance"]
    if allowance["monthly_minor"]:
        assert [(a["name"], a["monthly_minor"]) for a in allowances] == [
            (allowance["name"], allowance["monthly_minor"])
        ]
    else:
        assert allowances == []
    deduction = item.get("post_tax_deduction")
    if isinstance(deduction, dict):
        assert [(d["name"], d["monthly_minor"]) for d in deductions] == [
            (deduction["name"], deduction["minor"])
        ]
    else:
        assert deductions == []


def test_the_stored_rule_set_equals_the_yaml_rules(walk):
    rules = G_INPUTS["illustrative_rules"]
    divisor = int(re.search(r"/ (\d+)", rules["hourly_rate"]).group(1))
    multiplier = Decimal(re.search(r"x ([\d.]+) x", rules["overtime"]).group(1))
    used = [r for r in walk["rule_sets"]["items"] if r["in_use"]]
    assert len(used) == 1
    rule_set = used[0]
    assert rule_set["id"] == walk["run_detail"]["rule_set"]["id"]
    assert rule_set["is_illustrative"] is True
    assert rule_set["hours_divisor"] == divisor
    assert Decimal(rule_set["overtime_multiplier"]) == multiplier
    assert Decimal(rule_set["employee_pension_pct"]) == Decimal(
        rules["employee_pension"]["rate_pct"]
    )
    assert Decimal(rule_set["employer_pension_pct"]) == Decimal(
        rules["employer_pension"]["rate_pct"]
    )
    assert Decimal(rule_set["income_tax_pct"]) == Decimal(rules["income_tax"]["rate_pct"])
    assert rule_set["income_tax_threshold_minor"] == rules["income_tax"]["threshold_minor"]
    assert Decimal(rule_set["employee_nic_pct"]) == Decimal(rules["employee_nic"]["rate_pct"])
    assert rule_set["employee_nic_threshold_minor"] == rules["employee_nic"]["threshold_minor"]
    assert Decimal(rule_set["employer_nic_pct"]) == Decimal(rules["employer_nic"]["rate_pct"])
    assert rule_set["employer_nic_threshold_minor"] == rules["employer_nic"]["threshold_minor"]


# --- G per employee, totals and figures ------------------------------------------------------


@pytest.mark.parametrize("number", list(G_PER_EMPLOYEE))
@pytest.mark.parametrize("key", EMPLOYEE_KEYS)
def test_per_employee_component_in_the_run_and_the_payslip(walk, number, key):
    want = G_PER_EMPLOYEE[number][key]
    assert slip(walk["run"], number)["components"][key] == want
    assert walk["payslips"][number]["components"][key] == want


@pytest.mark.parametrize("key", TOTAL_KEYS)
def test_run_total(walk, key):
    assert walk["run"]["totals"][key] == G_TOTALS[key]


@pytest.mark.parametrize("key", list(G_FIGURES))
def test_run_figure(walk, key):
    figures = walk["run"]["figures"]
    assert figures[ledger_figure_key(key)] == G_FIGURES[key], key


def test_figures_at_the_period_end_come_from_the_ledger(walk):
    run = walk["run"]
    assert run["figures_as_at"] == G_RUN["pay_period_end"]
    liabilities = {a["account"]: a for a in walk["g_liabilities"]["accounts"]}
    assert liabilities["2210"]["ledger_minor"] == G_FIGURES["paye_and_nic_payable_at_31_oct_minor"]
    assert liabilities["2220"]["ledger_minor"] == G_FIGURES["pension_payable_at_31_oct_minor"]
    assert liabilities["2230"]["ledger_minor"] == G_FIGURES["net_wages_payable_after_payment_minor"]
    for row in liabilities.values():
        assert row["difference_minor"] == 0, row["account"]


def test_the_loan_register_reconciles_to_1190(walk):
    register = walk["g_loans"]
    assert register["difference_minor"] == 0
    assert register["total_balance_minor"] == register["ledger_1190_minor"]
    repaid = sum(loan["repaid_minor"] for loan in register["loans"])
    assert repaid == G_TOTALS["other_deductions_minor"]


# --- G-J1 ------------------------------------------------------------------------------------


def test_g_j1_lines_with_empty_dimensions(walk):
    journal = walk["g_j1"]
    expected = G_JOURNALS["G-J1"]
    assert_journal_header(journal, expected)
    assert_journal_lines(journal["lines"], expected, bank_ref=False)


def test_g_j1_is_posted_by_the_run_with_a_different_approver(walk):
    journal = walk["g_j1"]
    assert journal["source"] == "payroll"
    assert journal["source_reference"] == G_RUN["id"]
    assert journal["source_document"] == {
        "type": "payroll_run",
        "id": walk["run"]["id"],
        "number": G_RUN["id"],
    }
    assert journal["prepared_by"]["id"] != journal["approved_by"]["id"]
    assert walk["run"]["journal"]["id"] == journal["id"]
    assert walk["run"]["approved_by"]["id"] == journal["approved_by"]["id"]
    assert walk["run"]["prepared_by"]["id"] != walk["run"]["approved_by"]["id"]


def test_the_preparer_cannot_approve(walk):
    refused = walk["g_preparer_approve"]
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "forbidden"


def test_g_j1_is_the_only_journal_the_walk_posted(walk):
    assert walk["g_journals_after_approve"] == walk["g_journals_before"] + 1
    assert walk["g_journals_after_pay_refused"] == walk["g_journals_after_approve"]
    assert walk["g_journals_after"] == walk["g_journals_after_approve"]


# --- G-J2: the stand-in L5 is adopted, never re-posted ---------------------------------------


def test_paying_is_refused_while_the_stand_in_exists(walk):
    refused = walk["g_pay_refused"]
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert detail["code"] == "net_pay_journal_exists"
    assert [c["journal_id"] for c in detail["candidates"]] == [walk["g_j2"]["id"]]


def test_the_stand_in_is_offered_side_by_side_with_the_run_net_pay(walk):
    page = walk["g_candidates"]
    assert page["net_pay_minor"] == G_TOTALS["net_pay_minor"]
    assert page["net_pay_preview"]["lines"][0]["txn_amount_minor"] == G_TOTALS["net_pay_minor"]
    assert [c["journal_id"] for c in page["items"]] == [walk["g_j2"]["id"]]
    assert page["items"][0]["adoptable"] is True
    assert page["items"][0]["differences"] == []
    assert walk["g_run_approved"]["net_pay_candidates"][0]["journal_id"] == walk["g_j2"]["id"]
    # Richard (not the preparer) may adopt the stand-in; paying is not offered while it exists.
    assert walk["g_run_approved"]["allowed_actions"] == ["adopt_net_pay"]
    assert walk["g_run_pending"]["allowed_actions"] == []  # lauren prepared it: no approval


def test_l5_is_adopted_as_g_j2(walk):
    run = walk["g_run_paid"]
    assert run["status"] == "paid"
    assert run["net_pay_mode"] == "adopted"
    assert run["net_pay_journal"]["id"] == walk["g_j2"]["id"]
    assert run["adopted_by"] is not None


def test_l5_lines_equal_g_j2_including_the_bank_reference(walk):
    journal = walk["g_l5_after"]
    expected = G_JOURNALS["G-J2"]
    assert_journal_header(journal, expected)
    assert_journal_lines(journal["lines"], expected, bank_ref=True)
    assert journal["source"] == "manual"
    assert journal["source_document"]["type"] == "payroll_run"
    assert journal["source_document"]["number"] == G_RUN["id"]


def test_exactly_one_posted_net_pay_journal_before_and_after(walk):
    before = walk["g_net_pay_journals_before"]
    after = walk["g_net_pay_journals_after"]
    assert len(before) == 1
    assert len(after) == 1
    assert before[0]["id"] == after[0]["id"] == walk["run"]["net_pay_journal"]["id"]


def test_a_second_adoption_of_the_same_journal_is_refused(walk):
    other = call(
        walk,
        APPROVER,
        "POST",
        f"/payroll-runs/{walk['run']['id']}/adopt-net-pay",
        {"journal_id": walk["g_j2"]["id"]},
    )
    assert other.status_code == 409


def test_g_j2_is_posted_by_the_run_in_an_isolated_database_with_no_stand_in(d3_template, tmp_path):
    env = api_factories.open_env(d3_template, tmp_path)
    try:
        ctx = api_factories.d4_context(env)
        assert bar_journeys.net_pay_journals(ctx) == []
        bar_journeys.prepare_g_run(ctx)
        run_id = ctx["g_run_draft"]["id"]
        approved = api(ctx, APPROVER, "POST", f"/payroll-runs/{run_id}/approve")
        assert approved["status"] == "approved"
        assert approved["net_pay_candidates"] == []
        assert approved["allowed_actions"] == ["pay"]
        paid = api(ctx, APPROVER, "POST", f"/payroll-runs/{run_id}/pay")
        assert paid["status"] == "paid"
        assert paid["net_pay_mode"] == "posted"
        journal = api(ctx, APPROVER, "GET", f"/journals/{paid['net_pay_journal']['id']}")
        expected = G_JOURNALS["G-J2"]
        assert_journal_header(journal, expected)
        # The bank reference comes only from a bank match: absent before matching.
        assert_journal_lines(journal["lines"], expected, bank_ref=False)
        assert journal["source"] == "payroll"
        assert journal["source_document"]["type"] == "payroll_run"
        assert len(bar_journeys.net_pay_journals(ctx)) == 1
        # Run journal G-J1 as well.
        g_j1 = api(ctx, APPROVER, "GET", f"/journals/{paid['journal']['id']}")
        assert_journal_lines(g_j1["lines"], G_JOURNALS["G-J1"], bank_ref=False)
    finally:
        api_factories.close_env(env)


# --- scope warning ---------------------------------------------------------------------------


def test_scope_warning_verbatim_on_every_payroll_figure_response(walk):
    warning = G_INPUTS["scope_warning"]
    run = walk["run"]
    assert run["scope_warning"] == warning
    assert run["rule_set"]["scope_warning"] == warning
    assert run["allocation"]["scope_warning"] == warning
    assert walk["run_detail"]["scope_warning"] == warning
    assert walk["allocation"]["scope_warning"] == warning
    assert walk["g_candidates"]["scope_warning"] == warning
    assert walk["g_liabilities"]["scope_warning"] == warning
    assert walk["g_loans"]["scope_warning"] == warning
    assert walk["rule_sets"]["scope_warning"] == warning
    assert all(p["scope_warning"] == warning for p in run["payslips"])
    assert all(p["scope_warning"] == warning for p in walk["payslips"].values())
    listed = api(walk, PREPARER, "GET", "/payroll-runs", company_id=walk["company"])
    assert listed["items"][0]["scope_warning"] == warning


def test_the_draft_run_response_also_carries_the_warning(walk):
    assert walk["g_run_draft"]["scope_warning"] == G_INPUTS["scope_warning"]


def test_journal_preview_before_approval_matches_g_j1(walk):
    preview = walk["g_run_pending"]["journal_preview"]
    expected = G_JOURNALS["G-J1"]["lines"]
    assert (
        preview["totals"]["dr_functional_minor"]
        == G_JOURNALS["G-J1"]["totals"]["dr_functional_minor"]
    )
    assert [
        (x["line"], x["account"], x["side"], x["txn_amount_minor"], x["rate"], x["dimensions"])
        for x in preview["lines"]
    ] == [
        (x["line"], x["account"], x["side"], x["txn_amount_minor"], x["rate"], x["dimensions"])
        for x in expected
    ]
    assert walk["run"]["journal_preview"] is None  # posted: the link replaces the preview


# --- memo allocation: never posted -----------------------------------------------------------


def test_the_allocation_is_a_memo_that_ties_and_is_not_posted(walk):
    allocation = walk["allocation"]
    assert allocation["posted"] is False
    assert "not posted" in allocation["label"].lower()
    assert allocation["total_minor"] == G_TOTALS["employer_cost_minor"]
    assert allocation["difference_minor"] == 0
    assert allocation["ties_to_employer_cost"] is True
    assert (
        sum(c["amount_minor"] for c in allocation["by_cost_centre"])
        == G_TOTALS["employer_cost_minor"]
    )


# --- Day 6 and H-relevant balances unchanged except by G-J1 ----------------------------------


def _net(tb: dict) -> dict[str, int]:
    return {r["code"]: r["debit_minor"] - r["credit_minor"] for r in tb["rows"]}


def test_october_balances_move_only_by_the_g_j1_lines(walk, baseline):
    expected: dict[str, int] = {}
    for line in G_JOURNALS["G-J1"]["lines"]:
        sign = 1 if line["side"] == "Dr" else -1
        expected[line["account"]] = (
            expected.get(line["account"], 0) + sign * line["functional_amount_minor"]
        )
    before, after = _net(baseline["tb"]), _net(walk["tb"])
    for code in set(before) | set(after):
        assert after.get(code, 0) - before.get(code, 0) == expected.get(code, 0), code
    assert walk["tb"]["is_balanced"] is True
    assert G_J1_ACCOUNTS >= {"2210", "2220", "2230", "6000", "6110", "1190"}


def test_day_6_f_and_c_figures_are_unchanged(walk, baseline):
    import bar_journeys as bj

    reporting = bj.F["inputs"]["reporting_date"]
    for ctx in (walk, baseline):
        projects = api(ctx, "hannah.doyle", "GET", "/projects", company_id=ctx["company"])
        ctx["bth_id"] = next(p for p in projects if p["code"] == bj.F["inputs"]["project"]["code"])[
            "id"
        ]
        ctx["pf"] = api(
            ctx,
            "hannah.doyle",
            "GET",
            "/project-finance",
            company_id=ctx["company"],
            as_at=reporting,
        )
        ctx["bth_finance"] = api(
            ctx, "hannah.doyle", "GET", f"/projects/{ctx['bth_id']}/finance", as_at=reporting
        )
        ctx["retention"] = api(
            ctx,
            "emma.whitfield",
            "GET",
            "/retention",
            company_id=ctx["company"],
            as_at="2026-11-30",
        )
    assert walk["pf"] == baseline["pf"]
    assert walk["bth_finance"] == baseline["bth_finance"]
    assert walk["retention"] == baseline["retention"]


def test_payroll_cost_is_not_in_project_actual_cost(walk):
    """The payroll cost reaches the ledger without a project dimension: the LCT actual cost in the
    cost flow holds only the contractor self-bill (B-J1)."""
    lines = walk["b_cost_flow"]["project_actual"]["lines"]
    assert {line["account_code"] for line in lines} == {"5200"}
    assert all(line["journal_number"] != walk["g_j1"]["journal_number"] for line in lines)


# --- B: the cost-flow view -------------------------------------------------------------------


def test_b_inputs_and_figures_from_the_cost_flow(walk):
    flow = walk["b_cost_flow"]
    figures = flow["figures"]
    assert set(figures) >= set(B_FIGURES)
    for key, want in B_FIGURES.items():
        if key.startswith("hours_"):
            assert Decimal(figures[key]) == Decimal(str(want)), key
        else:
            assert figures[key] == want, key
    timesheet = flow["timesheet"]
    assert timesheet["number"] == B_INPUTS["timesheet"]["id"]
    assert timesheet["period_start"] == B_INPUTS["timesheet"]["period_start"]
    assert timesheet["period_end"] == B_INPUTS["timesheet"]["period_end"]
    assert timesheet["hourly_rate_minor"] == B_INPUTS["rate"]["hourly_rate_minor"]
    assert timesheet["contractor_code"] == B_INPUTS["contractor"]["code"]
    assert timesheet["assignment_number"] == B_INPUTS["assignment"]["id"]
    assert timesheet["dispute_reason"] == B_INPUTS["dispute_reason"]
    assert Decimal(flow["hours"]["submitted"]) == Decimal(str(B_INPUTS["hours_submitted"]))
    assert Decimal(flow["hours"]["approved"]) == Decimal(str(B_INPUTS["hours_approved"]))
    assert Decimal(flow["hours"]["disputed"]) == Decimal(str(B_INPUTS["hours_disputed"]))
    assert len(B_FIGURES) == 10


def test_b_ledger_lines_are_re_read_and_linked(walk):
    flow = walk["b_cost_flow"]
    assert flow["self_bill"]["number"] == B_INPUTS["payable_document"]["id"]
    assert flow["payment"]["number"] == B_INPUTS["payment"]["id"]
    for key, view in (("B-J1", flow["b_j1"]), ("B-J2", flow["b_j2"])):
        expected = B_JOURNALS[key]
        assert view["gl_date"] == expected["gl_date"]
        assert view["status"] == expected["status"].lower() == "posted"
        assert view["total_debit_minor"] == expected["totals"]["dr_functional_minor"]
        assert view["total_credit_minor"] == expected["totals"]["cr_functional_minor"]
        assert len(view["lines"]) == len(expected["lines"])
        for got, want in zip(view["lines"], expected["lines"], strict=True):
            dims = want["dimensions"]
            assert got["line"] == want["line"], key
            assert got["account"] == want["account"], key
            assert got["side"] == want["side"], key
            assert got["currency_code"] == want["txn_currency"], key
            assert got["transaction_amount_minor"] == want["txn_amount_minor"], key
            assert got["exchange_rate"] == want["rate"], key
            assert got["functional_amount_minor"] == want["functional_amount_minor"], key
            assert got["project"] == dims.get("project"), key
            assert got["counterparty_code"] == dims.get("contractor"), key
            assert got["bank_ref"] == dims.get("bank_ref"), key
    links = flow["links"]
    assert links["timesheet"]["number"] == B_INPUTS["timesheet"]["id"]
    assert links["self_bill"]["number"] == B_INPUTS["payable_document"]["id"]
    assert links["b_j1"]["id"] == flow["b_j1"]["journal_id"]
    assert links["b_j2"]["id"] == flow["b_j2"]["journal_id"]
    assert links["payment"]["number"] == B_INPUTS["payment"]["id"]
    assert links["project_actual_costs"]["number"] == flow["timesheet"]["project_code"]


def test_b_project_actual_line_links_to_the_journal_line(walk):
    flow = walk["b_cost_flow"]
    (line,) = flow["project_actual"]["lines"]
    assert line["journal_id"] == flow["b_j1"]["journal_id"]
    assert line["journal_number"] == flow["b_j1"]["journal_number"]
    assert line["category"] == "subcontract"
    assert line["account_code"] == B_JOURNALS["B-J1"]["lines"][0]["account"]
    assert line["line_number"] == B_JOURNALS["B-J1"]["lines"][0]["line"]
    assert line["amount_minor"] == B_FIGURES["project_lct_subcontractor_cost_minor"]


def test_b_reconciliation_five_figures_agree(walk):
    reconciliation = walk["b_cost_flow"]["reconciliation"]
    approved = B_FIGURES["approved_hours_payable_minor"]
    assert reconciliation["reconciled"] is True
    assert reconciliation["missing"] == []
    assert reconciliation["difference_minor"] == 0
    for key in (
        "approved_hours_x_rate_minor",
        "self_bill_total_minor",
        "journal_5200_line_minor",
        "project_actual_from_timesheet_minor",
        "amount_paid_minor",
    ):
        assert reconciliation[key] == approved, key
    hours = Decimal(str(B_INPUTS["hours_approved"]))
    assert hours * Decimal(B_INPUTS["rate"]["hourly_rate_minor"]) == approved


def test_b_is_never_re_posted_by_any_day_7_action(walk, baseline):
    assert walk["b_journals_after_read"] == walk["b_journals_before_read"]
    here = walk["b_cost_flow"]["journals_referencing"]
    base = baseline["b_cost_flow"]["journals_referencing"]
    assert here == base
    assert here["count"] == 2  # B-J1 and B-J2 only
    assert walk["b_cost_flow"]["b_j1"] == baseline["b_cost_flow"]["b_j1"]
    assert walk["b_cost_flow"]["b_j2"] == baseline["b_cost_flow"]["b_j2"]


def test_b_disputed_hours_are_absent_from_the_books(walk):
    flow = walk["b_cost_flow"]
    disputed = flow["disputed"]
    assert disputed["has_no_books_effect"] is True
    assert disputed["posted_5200_over_approved_minor"] == 0
    assert disputed["payable_2100_over_approved_minor"] == 0
    assert disputed["paid_over_approved_minor"] == 0
    assert disputed["accrual_2150_entries"] == 0
    assert disputed["posted_5200_minor"] == B_FIGURES["approved_hours_payable_minor"]
    accrual = api(
        walk, "richard.ashworth", "GET", "/ledger", company_id=walk["company"], account_code="2150"
    )
    assert accrual["entries"] == []
    assert (
        flow["values"]["disputed_value_not_posted_minor"]
        == B_FIGURES["disputed_value_not_posted_minor"]
    )


def test_b_disputed_value_is_a_contingent_liability_disclosed_not_provided(walk):
    contingent = walk["b_cost_flow"]["disputed"]["contingent_liability"]
    assert contingent["amount_minor"] == B_FIGURES["disputed_value_not_posted_minor"]
    assert contingent["dispute_reason"] == B_INPUTS["dispute_reason"]
    assert contingent["recognition"] == "disclosed_not_provided"
    assert "IAS 37.86" in contingent["statement"]
    assert "not provided" in contingent["statement"]
    bar_text = bar_journeys.BAR.joinpath("scenario-B.md").read_text(encoding="utf-8")
    assert "IAS 37.86" in bar_text
    assert Decimal(contingent["hours_disputed"]) == Decimal(str(B_INPUTS["hours_disputed"]))


def test_the_cost_flow_is_read_only_for_its_readers(walk):
    refused = call(walk, "hannah.doyle", "POST", f"/timesheets/{walk['b_timesheet_id']}/cost-flow")
    assert refused.status_code == 405
