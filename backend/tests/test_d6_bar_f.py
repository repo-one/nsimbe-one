"""Day 6 bar item F (project overrun) through the project finance engines.

Every figure is read from scenario-F.yaml at run time. F's state is built through the engines in an
isolated database two ways (lead decision D1): the take-on path (history brought forward, no
journal) and the ledger path (cost journals and AR invoices posted in October 2026).
"""

import ap_world
import gl_world
import project_world as pw_
import pytest
from sqlalchemy import select

from app.engines.projects import actuals, billing, commitments, margin, variations
from app.models import AuditLog, JournalHeader, JournalLine, ProjectVariation

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap


@pytest.fixture
def pw(ap):
    return pw_.make_pw(ap)


def _summary(pw):
    return margin.project_finance_summary(pw.session, pw.project_id(), pw_.reporting_date())


def assert_all_f_figures(summary: dict) -> None:
    expected = pw_.f_figures()
    assert len(expected) == 24
    for key, value in expected.items():
        assert summary["figures"][key] == value, key
        assert type(summary["figures"][key]) is type(value), key
    assert summary["reasons"] == {}
    inputs = pw_.f_inputs()
    assert summary["actual_cost_breakdown"] == pw_.costs_by_category() | {"other": 0}
    for category, amount in pw_.commitments_by_category().items():
        assert summary["open_commitments_breakdown"][category] == amount
    assert sum(summary["open_commitments_breakdown"].values()) == inputs["open_commitments_minor"]
    assert sum(summary["actual_cost_breakdown"].values()) == inputs["actual_cost_to_date_minor"]


def test_demo_fixture_totals_equal_the_bar_inputs():
    inputs = pw_.f_inputs()
    bth = pw_.demo()["bth"]
    assert sum(bth["budget_lines"].values()) == inputs["original_cost_budget_minor"]
    assert (
        sum(bth["forecast"]["lines"].values()) == inputs["uncommitted_estimate_to_complete_minor"]
    )
    assert (
        sum(p["amount_minor"] for p in bth["purchase_orders"]) == inputs["open_commitments_minor"]
    )
    by_account = {p["account_code"]: p["amount_minor"] for p in bth["purchase_orders"]}
    assert by_account["5200"] == inputs["open_commitments_breakdown"]["subcontract_minor"]
    assert by_account["5100"] == inputs["open_commitments_breakdown"]["materials_minor"]
    assert bth["contract"]["billing_basis"] == "applications"
    assert bth["contract"]["retention_rate"] == "0.00"
    assert inputs["open_commitments_minor"] == sum(pw_.commitments_by_category().values())


def test_f_take_on_path_every_figure_and_no_journal(pw):
    before = pw_.journal_count(pw.session)
    audits_before = len(pw.session.scalars(select(AuditLog.id)).all())
    pw_.build_f_take_on_path(pw)
    assert pw_.journal_count(pw.session) == before  # no journal is posted by any F step
    assert len(pw.session.scalars(select(AuditLog.id)).all()) > audits_before
    summary = _summary(pw)
    assert_all_f_figures(summary)
    assert summary["actual_take_on_minor"] == pw_.f_inputs()["actual_cost_to_date_minor"]
    assert summary["actual_ledger_minor"] == 0
    assert summary["billed_take_on_minor"] == pw_.f_inputs()["billed_to_date_minor"]
    assert summary["ledger_revenue_minor"] == 0
    assert summary["contract_position"] == "contract_asset"
    expected_journals = pw_.bar_f()["expected"]["journals"]
    assert expected_journals == []


def test_f_ledger_path_gives_the_same_figures(pw):
    pw_.build_f_ledger_path(pw)
    summary = _summary(pw)
    assert_all_f_figures(summary)
    assert summary["actual_take_on_minor"] == 0
    assert summary["actual_ledger_minor"] == pw_.f_inputs()["actual_cost_to_date_minor"]
    assert summary["billed_take_on_minor"] == 0
    assert summary["billed_invoiced_minor"] == pw_.f_inputs()["billed_to_date_minor"]
    assert summary["ledger_revenue_minor"] == pw_.f_inputs()["billed_to_date_minor"]


def test_pending_variation_changes_no_f_figure_and_approved_changes_revised(pw):
    pw_.build_f_take_on_path(pw)
    project_id = pw.project_id()
    d = pw_.demo()["bth"]["demo_users"]
    pending = variations.prepare_variation(
        pw.session,
        pw.u(d["variation_preparer"]),
        {
            "project_id": project_id,
            "description": "Additional piling",
            "revenue_change_minor": 25_000_000,
            "cost_change_minor": 10_000_000,
            "effective_on": "2026-10-20",
        },
    )
    assert pending.variation_number == "VO-BTH-001"
    assert_all_f_figures(_summary(pw))
    impact = variations.calculate_variation_impact(pw.session, project_id, pw_.reporting_date())
    assert impact["variations"][0]["effect"] == "Not approved - not in the forecast"
    assert impact["impact"] == {
        "contract_value_change_minor": 0,
        "budget_change_minor": 0,
        "forecast_margin_change_minor": 0,
    }

    variations.approve_variation(pw.session, pw.u(d["variation_approver"]), pending.id)
    summary = _summary(pw)
    figures, bar = summary["figures"], pw_.f_figures()
    # the original figures and everything that is not revised stay on the bar
    for key in (
        "contract_value_minor",
        "original_budget_minor",
        "original_margin_minor",
        "original_margin_pct",
        "actual_cost_to_date_minor",
        "open_commitments_minor",
        "revised_estimated_total_cost_eac_minor",
        "billed_to_date_minor",
    ):
        assert figures[key] == bar[key], key
    assert summary["contract_value_revised_minor"] == bar["contract_value_minor"] + 25_000_000
    assert figures["revised_forecast_margin_minor"] == (
        bar["revised_forecast_margin_minor"] + 25_000_000
    )
    assert summary["current_budget_minor"] == bar["original_budget_minor"] + 10_000_000
    assert figures["current_budget_minor"] == summary["current_budget_minor"]
    assert figures["margin_erosion_minor"] == bar["margin_erosion_minor"] - 25_000_000
    # not yet effective at an earlier as-at date
    early = margin.project_finance_summary(
        pw.session, project_id, pw_.reporting_date().replace(day=19)
    )
    assert early["contract_value_revised_minor"] == bar["contract_value_minor"]
    assert pw.session.scalars(select(ProjectVariation.status)).one() == "approved"


def test_traceability_of_actual_cost_lines(pw):
    pw_.build_f_ledger_path(pw)
    result = actuals.calculate_project_actuals(pw.session, pw.project_id(), pw_.reporting_date())
    inputs = pw_.f_inputs()
    assert sum(line["amount_minor"] for line in result["lines"]) == result["total_minor"]
    assert result["total_minor"] == inputs["actual_cost_to_date_minor"]
    assert len(result["lines"]) == 4
    for line in result["lines"]:
        assert line["source"] == "ledger"
        journal = pw.session.get(JournalHeader, line["journal_id"])
        assert journal.journal_number == line["journal_number"]
        assert journal.status == "posted"
        journal_line = pw.session.scalars(
            select(JournalLine).where(
                JournalLine.journal_id == journal.id, JournalLine.line_number == line["line_number"]
            )
        ).one()
        assert journal_line.project_id == pw.project_id()
        assert journal_line.functional_amount_minor == line["amount_minor"]
        assert line["gl_date"] == journal.gl_date
        assert line["account_code"] in {"5100", "5200", "6000", "6300"}
        assert line["reference"]


def test_traceability_of_take_on_cost_and_billing_lines(pw):
    pw_.build_f_take_on_path(pw)
    result = actuals.calculate_project_actuals(pw.session, pw.project_id(), pw_.reporting_date())
    assert sum(line["amount_minor"] for line in result["lines"]) == result["total_minor"]
    assert {line["source"] for line in result["lines"]} == {"take_on"}
    assert all(line["take_on_id"] == result["take_on"]["take_on_id"] for line in result["lines"])
    bill = billing.calculate_project_billing(pw.session, pw.project_id(), pw_.reporting_date())
    assert sum(line["amount_minor"] for line in bill["lines"]) == bill["billed_minor"]
    assert bill["billed_minor"] == pw_.f_inputs()["billed_to_date_minor"]
    com = commitments.calculate_project_commitments(
        pw.session, pw.project_id(), pw_.reporting_date()
    )
    assert sum(line["open_minor"] for line in com["lines"]) == com["total_minor"]
    assert len(com["lines"]) == 2
