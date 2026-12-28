"""BAR ACCEPTANCE THROUGH HTTP (Day 6: scenario F, project overrun, and scenario C, retention
release).

On the shared journey (the Day 3/4/5 walks, then `bar_journeys.walk_day6`), through the API only,
with the demo actors of the Day 6 plan: hannah.doyle registers BTH contract CT-UK-2024-011, prepares
the take-on, the original budget, the two purchase orders, the forecast and the October WIP
valuation (richard.ashworth and james.holloway approve), rachel.stanton prepares a variation that
stays pending; hannah registers TIU contract CT-UK-2025-004, emma.whitfield prepares the PC-TIU-001
release (invoice INV-UK-1240) and james.holloway approves it (C-J3).

Every figure, identifier, date and journal line is read from the frozen bar YAML
(docs/financial-rules/bar/scenario-{F,C}.yaml) at run time and the demo inputs from
`tests/fixtures/day6_demo.yaml`; nothing is copied into this file. C-J4, C-J5 and C-J6 fall in
future periods: they are walked in an ISOLATED database where the test helper opens Dec 2026, Nov
2027 and Dec 2027 (never the shared template).
"""

import api_factories
import bar_journeys
import pytest
from bar_journeys import C, F, api, call, journals_of
from sqlalchemy import select

from app.models import AuditLog, JournalHeader

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d5_ledger_template = api_factories.d5_ledger_template
d6_ledger_template = api_factories.d6_ledger_template
d6_future_env = api_factories.d6_future_env

F_INPUTS = F["inputs"]
F_FIGURES = F["expected"]["figures"]
C_INPUTS = C["inputs"]
C_FIGURES = C["expected"]["figures"]
C_JOURNALS = journals_of(C)
REPORTING_DATE = F_INPUTS["reporting_date"]
CATEGORY = lambda key: key.removesuffix("_minor")  # noqa: E731


def assert_lines(actual_lines: list[dict], expected: dict) -> None:
    """Every line of a bar journal against the GL journal detail."""
    assert len(actual_lines) == len(expected["lines"]), expected["id"]
    for got, want in zip(actual_lines, expected["lines"], strict=True):
        label = f"{expected['id']} line {want['line']}"
        dims = want["dimensions"]
        assert got["line_number"] == want["line"], label
        assert got["account"]["code"] == want["account"], label
        assert got["side"] == want["side"], label
        assert got["currency_code"] == want["txn_currency"], label
        assert got["transaction_amount_minor"] == want["txn_amount_minor"], label
        assert got["exchange_rate"] == want["rate"], label
        assert got["functional_amount_minor"] == want["functional_amount_minor"], label
        assert (got["project"] or {}).get("code") == dims.get("project"), label
        parties = {k: v for k, v in dims.items() if k in ("customer", "supplier")}
        if parties:
            ((kind, code),) = parties.items()
            assert got["counterparty_type"] == kind, label
            assert got["counterparty_code"] == code, label
        else:
            assert got["counterparty_code"] is None, label
        if "invoice" in dims:
            assert got["reference"] == dims["invoice"], label


def assert_journal(actual: dict, expected: dict) -> None:
    assert actual["gl_date"] == expected["gl_date"], expected["id"]
    assert actual["status"] == expected["status"].lower() == "posted"
    assert actual["currency_code"] == C["functional_currency"]
    assert actual["total_debit_minor"] == expected["totals"]["dr_functional_minor"]
    assert actual["total_credit_minor"] == expected["totals"]["cr_functional_minor"]
    assert actual["imbalance_minor"] == 0
    assert_lines(actual["lines"], expected)


def journal(ctx: dict, journal_id: int) -> dict:
    return api(ctx, "richard.ashworth", "GET", f"/journals/{journal_id}")


def c_invoice(ctx: dict) -> dict:
    """INV-UK-1195 (C-J1), walked on Day 3."""
    number = C_INPUTS["invoice"]["id"]
    found = api(
        ctx, "emma.whitfield", "GET", "/customer-invoices", company_id=ctx["company"], search=number
    )["items"]
    summary = next(i for i in found if i["invoice_number"] == number)
    return api(ctx, "emma.whitfield", "GET", f"/customer-invoices/{summary['id']}")


@pytest.fixture(scope="module")
def run(d5_ledger_template, tmp_path_factory):
    """Day 6's walk through the API once on the Day 5 ledger world; the tests read the recorded
    responses (the same walk builds the session `d6_ledger_template`)."""
    env = api_factories.open_env(d5_ledger_template, tmp_path_factory.mktemp("d6bar"))
    ctx = api_factories.d4_context(env)
    bar_journeys.walk_day6(ctx)
    pid = api(ctx, "hannah.doyle", "GET", "/projects", company_id=ctx["company"])
    ctx["bth"] = next(p for p in pid if p["code"] == F_INPUTS["project"]["code"])
    ctx["tiu"] = next(p for p in pid if p["code"] == C_INPUTS["project"]["code"])
    base = f"/projects/{ctx['bth']['id']}"
    ctx["finance"] = api(ctx, "hannah.doyle", "GET", f"{base}/finance", as_at=REPORTING_DATE)
    ctx["cost_report"] = api(
        ctx, "hannah.doyle", "GET", f"{base}/cost-report", as_at=REPORTING_DATE
    )
    ctx["commitments"] = api(
        ctx, "hannah.doyle", "GET", f"{base}/commitments", as_at=REPORTING_DATE
    )
    ctx["actuals"] = api(ctx, "hannah.doyle", "GET", f"{base}/actual-costs", as_at=REPORTING_DATE)
    ctx["billing"] = api(ctx, "hannah.doyle", "GET", f"{base}/billing", as_at=REPORTING_DATE)
    ctx["variations"] = api(ctx, "hannah.doyle", "GET", f"{base}/variations", as_at=REPORTING_DATE)
    contract_id = ctx["tiu_contract"]["id"]
    ctx["retention_oct"] = api(
        ctx, "emma.whitfield", "GET", f"/contracts/{contract_id}/retention", as_at="2026-10-31"
    )
    after = C_INPUTS["retention_release_1"]["certificate_date"]
    ctx["retention_after_1"] = api(
        ctx, "emma.whitfield", "GET", f"/contracts/{contract_id}/retention", as_at=after
    )
    ctx["release_1_detail"] = api(
        ctx, "james.holloway", "GET", f"/retention-releases/{ctx['retention_release_1']['id']}"
    )
    ctx["c_j3"] = journal(ctx, ctx["retention_release_1"]["journal"]["id"])
    yield ctx
    env.close()


# --- F: every figure ------------------------------------------------------------------------


def test_the_yaml_has_the_24_figures_and_no_journals():
    assert len(F_FIGURES) == 24
    assert F["expected"]["journals"] == []


@pytest.mark.parametrize("key", list(F_FIGURES))
def test_f_figure_from_the_project_finance_endpoint(run, key):
    assert key in run["finance"]["figures"], key
    assert run["finance"]["figures"][key] == F_FIGURES[key], key


def test_f_response_is_for_the_reporting_date_in_the_functional_currency(run):
    finance = run["finance"]
    assert finance["as_at"] == REPORTING_DATE
    assert finance["currency_code"] == F["functional_currency"]
    assert finance["project_code"] == F_INPUTS["project"]["code"]
    assert finance["reasons"] == {}
    assert finance["contracts"][0]["contract_number"] == F_INPUTS["project"]["contract"]
    assert finance["flags"] == []


def test_f_actual_cost_breakdown_from_the_finance_and_the_cost_report(run):
    wanted = {CATEGORY(k): v for k, v in F_INPUTS["actual_cost_breakdown"].items()}
    assert sum(wanted.values()) == F_INPUTS["actual_cost_to_date_minor"]
    breakdown = run["finance"]["actual_cost_breakdown"]
    assert {c: breakdown[c] for c in wanted} == wanted
    assert breakdown["other"] == 0
    rows = {r["category"]: r for r in run["cost_report"]["rows"]}
    for category, amount in wanted.items():
        assert rows[category]["actual_minor"] == amount, category
    assert rows["other"]["actual_minor"] == 0 and rows["contingency"]["actual_minor"] == 0
    assert run["cost_report"]["totals"]["actual_minor"] == F_INPUTS["actual_cost_to_date_minor"]
    assert run["actuals"]["by_category"] == breakdown
    assert run["actuals"]["total_minor"] == F_FIGURES["actual_cost_to_date_minor"]


def test_f_open_commitments_breakdown_from_the_finance_and_the_cost_report(run):
    wanted = {CATEGORY(k): v for k, v in F_INPUTS["open_commitments_breakdown"].items()}
    assert sum(wanted.values()) == F_INPUTS["open_commitments_minor"]
    breakdown = run["finance"]["open_commitments_breakdown"]
    assert {c: breakdown[c] for c in wanted} == wanted
    assert sum(breakdown.values()) == F_FIGURES["open_commitments_minor"]
    rows = {r["category"]: r for r in run["cost_report"]["rows"]}
    for category, amount in wanted.items():
        assert rows[category]["committed_minor"] == amount, category
    assert run["commitments"]["by_category"] == breakdown
    assert run["commitments"]["total_minor"] == F_FIGURES["open_commitments_minor"]
    assert run["commitments"]["excluded_count"] == 0


def test_f_cost_report_totals_agree_with_the_figures(run):
    totals = run["cost_report"]["totals"]
    assert totals["original_budget_minor"] == F_FIGURES["original_budget_minor"]
    assert totals["committed_minor"] == F_FIGURES["open_commitments_minor"]
    assert totals["uncommitted_minor"] == F_FIGURES["uncommitted_estimate_to_complete_minor"]
    assert totals["eac_minor"] == F_FIGURES["revised_estimated_total_cost_eac_minor"]
    for column in ("original_budget_minor", "actual_minor", "committed_minor", "eac_minor"):
        assert sum(r[column] for r in run["cost_report"]["rows"]) == totals[column], column


def test_f_billing_is_the_take_on_and_the_pending_variation_changes_nothing(run):
    assert run["billing"]["billed_minor"] == F_FIGURES["billed_to_date_minor"]
    assert run["billing"]["take_on_billed_minor"] == F_INPUTS["billed_to_date_minor"]
    assert run["billing"]["invoiced_minor"] == 0
    variations = run["variations"]
    assert variations["total"] == 1 and variations["items"][0]["status"] == "pending_approval"
    assert variations["items"][0]["effect"] == variations["pending_label"]
    assert variations["approved_revenue_change_minor"] == 0
    assert (
        variations["pending_revenue_change_minor"]
        == bar_journeys.DEMO_VARIATION["revenue_change_minor"]
    )
    assert run["finance"]["contract_value_revised_minor"] == F_FIGURES["contract_value_minor"]


def test_f_state_is_approved_and_posted_no_journal(run):
    assert run["journals_after_f"] == run["journals_before_f"]
    assert run["bth_take_on"]["status"] == "approved"
    assert run["bth_budget"]["status"] == "approved"
    assert run["bth_forecast"]["status"] == "approved"
    assert run["bth_wip"]["status"] == "approved" and run["bth_wip"]["journal_id"] is None
    assert [po["status"] for po in run["bth_pos"]] == ["approved", "approved"]
    assert run["bth_wip"]["valuation_date"] == REPORTING_DATE
    assert run["bth_wip"]["earned_revenue_minor"] == F_FIGURES["earned_revenue_to_date_minor"]
    assert run["bth_wip"]["percent_complete"] == F_FIGURES["percent_complete_cost_to_cost_pct"]
    position = run["bth_wip"]["contract_position_minor"]
    assert position == F_FIGURES["contract_asset_under_billed_minor"]


def test_f_walk_posted_nothing_to_october_or_1010(run):
    """Only C-J3 (November) is a Day 6 journal: nothing is dated in October 2026 by the walk."""
    assert run["journals_after_c_j3"] == run["journals_after_f"] + 1
    with run["env"].session() as db:
        newest = db.scalars(select(JournalHeader).order_by(JournalHeader.id.desc())).first()
        assert newest.gl_date.isoformat() == C_JOURNALS["C-J3"]["gl_date"]
        assert newest.source == "ar_invoice"


def test_f_audit_rows_exist_for_each_workflow(run):
    with run["env"].session() as db:
        actions = set(db.scalars(select(AuditLog.action)))
    for action in (
        "contract.created",
        "project_budget.prepared",
        "project_budget.approved",
        "project_take_on.prepared",
        "project_take_on.approved",
        "project_forecast.prepared",
        "project_forecast.approved",
        "project_variation.prepared",
        "work_in_progress.prepared",
        "work_in_progress.approved",
        "project_retention.prepared",
        "project_retention.approved",
        "project_retention.posted",
    ):
        assert action in actions, action


# --- C: release 1 (C-J3) --------------------------------------------------------------------


def test_c_j3_every_line_through_the_journal_endpoint(run):
    release = run["retention_release_1"]
    assert release["journal"]["id"] == run["c_j3"]["id"]
    assert run["c_j3"]["source"] == "ar_invoice"
    assert_journal(run["c_j3"], C_JOURNALS["C-J3"])


def test_c_j3_release_record_and_figures(run):
    spec = C_INPUTS["retention_release_1"]
    release = run["retention_release_1"]
    assert release["status"] == "posted"
    assert release["certificate_number"] == spec["certificate"]
    assert release["certificate_date"] == spec["certificate_date"]
    assert release["release_invoice_number"] == spec["release_invoice"]
    assert release["customer_invoice"]["invoice_number"] == spec["release_invoice"]
    assert release["customer_invoice"]["status"] == "approved"
    assert release["held_before_minor"] == C_FIGURES["retention_held_2026_10_31_minor"]
    assert release["release_minor"] == C_FIGURES["release_1_2026_11_20_minor"]
    assert release["held_after_minor"] == C_FIGURES["retention_held_after_release_1_minor"]
    assert release["certificate_type"] == "practical_completion"
    detail = run["release_1_detail"]
    assert detail["receipt_status"] == "not_received" and detail["receipts"] == []
    assert detail["journal"]["id"] == release["journal"]["id"]
    assert detail["allowed_actions"] == []


def test_c_j3_release_invoice_is_in_the_ar_ledger_but_not_billing(run):
    invoice = api(
        run,
        "emma.whitfield",
        "GET",
        f"/customer-invoices/{run['retention_release_1']['customer_invoice']['id']}",
    )
    assert invoice["invoice_number"] == C_INPUTS["retention_release_1"]["release_invoice"]
    assert invoice["gross_minor"] == C_FIGURES["release_1_2026_11_20_minor"]
    assert invoice["amount_due_minor"] == invoice["gross_minor"]
    assert invoice["retention_minor"] == 0
    tiu = run["tiu"]["id"]
    billing = api(run, "hannah.doyle", "GET", f"/projects/{tiu}/billing", as_at="2026-11-30")
    assert all(
        line["invoice_number"] != C_INPUTS["retention_release_1"]["release_invoice"]
        for line in billing["lines"]
    )


def test_c_j1_revenue_line_is_traceable_from_the_tiu_billing_and_bth_has_none(run):
    assert run["billing"]["revenue_lines"] == []  # BTH: take-on only, no ledger revenue
    assert run["billing"]["ledger_revenue_minor"] == 0
    j1 = C_JOURNALS["C-J1"]
    want = next(x for x in j1["lines"] if x["account"] == "4000")
    billing = api(
        run, "hannah.doyle", "GET", f"/projects/{run['tiu']['id']}/billing", as_at=j1["gl_date"]
    )
    assert billing["ledger_revenue_minor"] == sum(
        x["amount_minor"] for x in billing["revenue_lines"]
    )
    (line,) = [x for x in billing["revenue_lines"] if x["line_number"] == want["line"]]
    assert line["amount_minor"] == want["functional_amount_minor"]
    assert line["account_code"] == "4000" and line["gl_date"] == j1["gl_date"]
    assert line["journal_number"] == c_invoice(run)["journal"]["journal_number"]
    assert line["journal_id"] == c_invoice(run)["journal"]["id"]
    before = api(
        run, "hannah.doyle", "GET", f"/projects/{run['tiu']['id']}/billing", as_at="2026-01-01"
    )
    assert before["revenue_lines"] == [] and before["ledger_revenue_minor"] == 0


def test_c_retention_schedule_at_2026_10_31_discloses_release_2_as_due_after_one_year(run):
    schedule = run["retention_oct"]
    assert schedule["as_at"] == "2026-10-31"
    assert schedule["held_minor"] == C_FIGURES["retention_held_2026_10_31_minor"]
    assert schedule["due_after_one_year_minor"] == C_FIGURES["release_2_2027_11_22_minor"]
    assert schedule["due_after_one_year_cutoff"] == "2027-10-31"
    first, second = schedule["tranches"]
    assert first["status"] == second["status"] == "expected"
    assert first["amount_minor"] == C_FIGURES["release_1_2026_11_20_minor"]
    assert second["amount_minor"] == C_FIGURES["release_2_2027_11_22_minor"]
    assert second["expected_date"] > schedule["due_after_one_year_cutoff"]
    assert first["expected_date"] == C_INPUTS["retention_release_1"]["certificate_date"]
    assert schedule["currency_code"] == C["functional_currency"]
    # the held entries are the 1110 entries of C-J1 with their journal
    assert [e["amount_minor"] for e in schedule["held_entries"]] == [
        C_FIGURES["retention_5pct_minor"]
    ]
    c_j1_number = c_invoice(run)["journal"]["journal_number"]
    assert schedule["held_entries"][0]["journal"]["journal_number"] == c_j1_number


def test_c_retention_schedule_after_c_j3(run):
    schedule = run["retention_after_1"]
    assert schedule["held_minor"] == C_FIGURES["retention_held_after_release_1_minor"]
    first, second = schedule["tranches"]
    assert first["status"] == "released"
    assert first["amount_minor"] == C_FIGURES["release_1_2026_11_20_minor"]
    assert first["release_id"] == run["retention_release_1"]["id"]
    assert second["status"] == "expected"
    assert second["amount_minor"] == C_FIGURES["release_2_2027_11_22_minor"]
    assert second["expected_date"] == "2027-11-20"
    (row,) = schedule["releases"]
    assert row["release_invoice_number"] == C_INPUTS["retention_release_1"]["release_invoice"]
    assert row["journal"]["id"] == run["c_j3"]["id"]
    assert row["receipt_status"] == "not_received"
    assert {e["amount_minor"] for e in schedule["held_entries"]} == {
        C_FIGURES["retention_5pct_minor"],
        -C_FIGURES["release_1_2026_11_20_minor"],
    }


def test_c_j1_and_c_j2_are_not_reposted(run):
    """C-J1 and C-J2 are Day 3 journals, read back unchanged, never posted again by Day 6."""
    invoice = c_invoice(run)
    j1 = journal(run, invoice["journal"]["id"])
    assert_journal(j1, C_JOURNALS["C-J1"])
    receipt = api(
        run, "emma.whitfield", "GET", f"/customer-receipts/{invoice['receipts'][0]['receipt_id']}"
    )
    j2 = journal(run, receipt["journal"]["id"])
    assert_journal(j2, C_JOURNALS["C-J2"])
    with run["env"].session() as db:
        numbers = list(
            db.scalars(select(JournalHeader.id).where(JournalHeader.gl_date == j1["gl_date"]))
        )
    assert j1["id"] in numbers


# --- C-J4, C-J5, C-J6 in an isolated database ------------------------------------------------


def test_c_j4_j5_j6_in_an_isolated_database_with_future_periods_opened(d6_future_env):
    ctx = api_factories.d4_context(d6_future_env)
    statuses = {
        p["name"]: p["status"]
        for p in api(ctx, "harriet.lowe", "GET", "/financial-periods", company_id=ctx["company"])
    }
    assert [statuses[n] for n in api_factories.FUTURE_PERIODS] == ["open"] * 3
    bar_journeys.register_tiu_contract(ctx)
    contract_id = ctx["tiu_contract"]["id"]

    # C-J3 (release 1) then C-J4 (its receipt)
    bar_journeys.prepare_release(ctx, "retention_release_1")
    bar_journeys.approve_release(ctx, "retention_release_1")
    c_j3 = journal(ctx, ctx["retention_release_1"]["journal"]["id"])
    assert_journal(c_j3, C_JOURNALS["C-J3"])
    bar_journeys.receive_release(ctx, "retention_release_1")
    c_j4 = journal(ctx, ctx["retention_release_1_receipt"]["journal"]["id"])
    assert_journal(c_j4, C_JOURNALS["C-J4"])
    assert c_j4["gl_date"] == C_INPUTS["retention_release_1"]["received_date"]
    invoice_1 = api(
        ctx,
        "emma.whitfield",
        "GET",
        f"/customer-invoices/{ctx['retention_release_1']['customer_invoice']['id']}",
    )
    assert invoice_1["invoice_number"] == C_INPUTS["retention_release_1"]["release_invoice"]
    assert invoice_1["outstanding_minor"] == 0

    # held after release 1 at the MGD certificate date, and the schedule before release 2
    release_2_date = C_INPUTS["retention_release_2"]["certificate_date"]
    before_2 = api(
        ctx, "emma.whitfield", "GET", f"/contracts/{contract_id}/retention", as_at=release_2_date
    )
    assert before_2["held_minor"] == C_FIGURES["retention_held_after_release_1_minor"]
    assert before_2["tranches"][0]["status"] == "released"
    assert before_2["releases"][0]["receipt_status"] == "received"

    # C-J5 (release 2) then C-J6 (its receipt)
    bar_journeys.prepare_release(ctx, "retention_release_2")
    assert (
        ctx["retention_release_2_draft"]["release_minor"] == C_FIGURES["release_2_2027_11_22_minor"]
    )
    bar_journeys.approve_release(ctx, "retention_release_2")
    spec_2 = C_INPUTS["retention_release_2"]
    release_2 = ctx["retention_release_2"]
    assert release_2["certificate_number"] == spec_2["certificate"]
    assert release_2["release_invoice_number"] == spec_2["release_invoice"]
    assert release_2["release_minor"] == C_FIGURES["release_2_2027_11_22_minor"]
    assert release_2["held_after_minor"] == C_FIGURES["retention_held_after_release_2_minor"]
    c_j5 = journal(ctx, release_2["journal"]["id"])
    assert_journal(c_j5, C_JOURNALS["C-J5"])
    bar_journeys.receive_release(ctx, "retention_release_2")
    c_j6 = journal(ctx, ctx["retention_release_2_receipt"]["journal"]["id"])
    assert_journal(c_j6, C_JOURNALS["C-J6"])

    # held and total figures
    final = api(
        ctx,
        "emma.whitfield",
        "GET",
        f"/contracts/{contract_id}/retention",
        as_at=spec_2["received_date"],
    )
    assert final["held_minor"] == C_FIGURES["retention_held_after_release_2_minor"] == 0
    assert [t["status"] for t in final["tranches"]] == ["released", "released"]
    assert final["due_after_one_year_minor"] == 0
    assert [r["receipt_status"] for r in final["releases"]] == ["received", "received"]
    invoice_ids = {
        "INV-UK-1195": None,
        C_INPUTS["retention_release_1"]["release_invoice"]: ctx["retention_release_1"][
            "customer_invoice"
        ]["id"],
        spec_2["release_invoice"]: release_2["customer_invoice"]["id"],
    }
    found = api(
        ctx,
        "emma.whitfield",
        "GET",
        "/customer-invoices",
        company_id=ctx["company"],
        search=C_INPUTS["invoice"]["id"],
    )["items"]
    invoice_ids[C_INPUTS["invoice"]["id"]] = next(
        i["id"] for i in found if i["invoice_number"] == C_INPUTS["invoice"]["id"]
    )
    received = 0
    for number, invoice_id in invoice_ids.items():
        invoice = api(ctx, "emma.whitfield", "GET", f"/customer-invoices/{invoice_id}")
        assert invoice["outstanding_minor"] == 0, number
        received += invoice["received_minor"]
    assert received == C_FIGURES["total_cash_received_for_invoice_minor"]
    # the release 2 certificate cannot be prepared again, and nothing is left to release
    again = call(
        ctx,
        "emma.whitfield",
        "POST",
        f"/contracts/{contract_id}/retention-releases",
        {
            "certificate_type": "making_good_defects",
            "certificate_number": "MGD-TIU-002",
            "certificate_date": spec_2["certificate_date"],
            "release_invoice_number": "INV-UK-1499",
        },
    )
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "retention_release_exists"
