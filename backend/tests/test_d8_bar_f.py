"""Day 8 bar item F1: scenario F in the Day 8 project-profitability report.

Every expected figure is read from `scenario-F.yaml` at run time (24 `expected.figures` keys,
`actual_cost_breakdown`, `open_commitments_breakdown`); nothing is copied into this file. The
report row for the YAML's project is read from `generate_project_profitability` as at
`inputs.reporting_date`, in two worlds:

  * Day 6's isolated F world (both build paths: take-on and ledger), and
  * the shared journey databases (`d6_ledger_template`, `d7_ledger_template`: F built through the
    API on top of the Day 2-7 walks, spec 20's state).

The report adds nothing to the arithmetic: a test asserts the row equals Day 6's `portfolio` and
`project_finance_summary` output for EVERY project, and that generating the report posts no journal.
"""

import ap_world
import api_factories
import gl_world
import project_world as pw_
import pytest
from sqlalchemy import func, select

from app.engines.projects import margin
from app.engines.reporting import projects as report
from app.models import JournalHeader, LedgerEntry

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d5_ledger_template = api_factories.d5_ledger_template
d6_ledger_template = api_factories.d6_ledger_template
d6_ledger_env = api_factories.d6_ledger_env
d6_matched_template = api_factories.d6_matched_template
d7_ledger_template = api_factories.d7_ledger_template
d7_ledger_env = api_factories.d7_ledger_env


@pytest.fixture
def pw(ap):
    return pw_.make_pw(ap)


def counts(session) -> tuple[int, int, int]:
    return (
        session.scalar(select(func.count(JournalHeader.id))),
        session.scalar(select(func.count(LedgerEntry.id))),
        session.scalar(select(func.coalesce(func.sum(LedgerEntry.debit_minor), 0))),
    )


def f_row(report_result: dict) -> dict:
    code = pw_.f_inputs()["project"]["code"]
    return next(r for r in report_result["items"] if r["project_code"] == code)


def assert_f1(row: dict) -> None:
    """All 24 figure keys (value and type), the 4 actual cost and 2 commitment breakdown keys."""
    bar = pw_.bar_f()
    expected = bar["expected"]["figures"]
    assert len(expected) == 24
    for key, value in expected.items():
        assert row["figures"][key] == value, key
        assert type(row["figures"][key]) is type(value), key
    assert row["reasons"] == {}
    inputs = bar["inputs"]
    assert len(inputs["actual_cost_breakdown"]) == 4
    for key, value in inputs["actual_cost_breakdown"].items():
        assert row["actual_cost_breakdown"][key.removesuffix("_minor")] == value, key
    assert sum(row["actual_cost_breakdown"].values()) == inputs["actual_cost_to_date_minor"]
    assert len(inputs["open_commitments_breakdown"]) == 2
    for key, value in inputs["open_commitments_breakdown"].items():
        assert row["open_commitments_breakdown"][key.removesuffix("_minor")] == value, key
    assert sum(row["open_commitments_breakdown"].values()) == inputs["open_commitments_minor"]
    # the portfolio part of the row carries the same Day 6 numbers
    assert row["contract_value_minor"] == expected["contract_value_minor"]
    assert row["actual_cost_to_date_minor"] == expected["actual_cost_to_date_minor"]
    assert row["revised_margin_pct"] == expected["revised_margin_pct"]
    assert row["overrun_flag"] is expected["overrun_flag"]
    assert row["link"] == f"/projects/{row['project_id']}"
    assert row["wip"]["illustrative"] is True and row["wip"]["posted"] is False
    assert "illustrative" in row["wip"]["label"].lower() and "not posted" in row["wip"]["label"]
    assert row["tie_out"]["agrees"] is True
    assert row["tie_out"]["actual_cost_equals_ledger_plus_take_on"] is True


def assert_equals_day6_for_every_project(session, company_id, as_at) -> int:
    result = report.generate_project_profitability(session, company_id, as_at)
    day6 = margin.portfolio(session, company_id, as_at)
    assert [r["project_id"] for r in result["items"]] == [i["project_id"] for i in day6["items"]]
    for row, item in zip(result["items"], day6["items"], strict=True):
        for key, value in item.items():
            assert row[key] == value, (item["project_code"], key)
        summary = margin.project_finance_summary(session, item["project_id"], as_at)
        assert row["figures"] == summary["figures"], item["project_code"]
        assert row["reasons"] == summary["reasons"]
        assert row["actual_cost_breakdown"] == summary["actual_cost_breakdown"]
        assert row["open_commitments_breakdown"] == summary["open_commitments_breakdown"]
        assert row["take_on"]["actual_cost_minor"] == summary["actual_take_on_minor"]
        assert row["take_on"]["billed_minor"] == summary["billed_take_on_minor"]
        assert row["contract_position"] == summary["contract_position"]
    return len(result["items"])


# --- Day 6's isolated F world ------------------------------------------------------------------


def test_f1_take_on_path_every_figure_from_the_report_row(pw):
    pw_.build_f_take_on_path(pw)
    before = counts(pw.session)
    result = report.generate_project_profitability(pw.session, pw.mcuk, pw_.reporting_date())
    assert counts(pw.session) == before  # generating the report posts nothing
    assert result["as_at"] == pw_.reporting_date()
    row = f_row(result)
    assert_f1(row)
    # the take-on is shown separately and labelled; nothing of it is in the ledger
    assert row["take_on"]["label"] == "pre-ledger take-on — not posted to this ledger"
    assert row["take_on"]["actual_cost_minor"] == pw_.f_inputs()["actual_cost_to_date_minor"]
    assert row["take_on"]["billed_minor"] == pw_.f_inputs()["billed_to_date_minor"]
    assert row["tie_out"]["posted_actual_cost_minor"] == 0
    assert row["tie_out"]["posted_revenue_minor"] == 0
    assert row["contract_position"] == "contract_asset"
    assert pw_.bar_f()["expected"]["journals"] == []


def test_f1_ledger_path_ties_posted_cost_and_revenue_to_the_ledger(pw):
    pw_.build_f_ledger_path(pw)
    result = report.generate_project_profitability(pw.session, pw.mcuk, pw_.reporting_date())
    row = f_row(result)
    assert_f1(row)
    inputs = pw_.f_inputs()
    tie = row["tie_out"]
    assert tie["posted_actual_cost_minor"] == inputs["actual_cost_to_date_minor"]
    assert tie["posted_revenue_minor"] == inputs["billed_to_date_minor"]
    assert (tie["cost_difference_minor"], tie["revenue_difference_minor"]) == (0, 0)
    assert row["take_on"]["actual_cost_minor"] == 0
    assert row["take_on"]["billed_minor"] == 0
    assert result["tie_out_agrees"] is True


def test_a_tie_out_difference_is_shown_not_hidden(pw, monkeypatch):
    """The tie-out reads the ledger itself; if Day 6's ledger figures disagree it says so."""
    pw_.build_f_ledger_path(pw)
    real = margin.project_finance_summary

    def skewed(session, project_id, as_at, **kwargs):
        summary = real(session, project_id, as_at, **kwargs)
        summary["actual_ledger_minor"] -= 100
        summary["ledger_revenue_minor"] += 50
        return summary

    monkeypatch.setattr(report.margin, "project_finance_summary", skewed)
    result = report.generate_project_profitability(pw.session, pw.mcuk, pw_.reporting_date())
    tie = f_row(result)["tie_out"]
    assert tie["agrees"] is False
    assert (tie["cost_difference_minor"], tie["revenue_difference_minor"]) == (100, -50)
    assert result["tie_out_agrees"] is False


def test_the_row_equals_day6_for_every_project_in_the_isolated_world(pw):
    pw_.build_f_take_on_path(pw)
    assert assert_equals_day6_for_every_project(pw.session, pw.mcuk, pw_.reporting_date()) >= 1


def test_projects_of_other_companies_are_not_in_the_report(pw):
    result = report.generate_project_profitability(pw.session, pw.mcuk, pw_.reporting_date())
    other = report.generate_project_profitability(
        pw.session, pw.ap.company_ids["MIEG"], pw_.reporting_date()
    )
    codes = {r["project_code"] for r in result["items"]}
    assert codes.isdisjoint({r["project_code"] for r in other["items"]})


def test_unknown_company_and_bad_date(pw):
    from app.engines.errors import DocumentError

    with pytest.raises(DocumentError) as info:
        report.generate_project_profitability(pw.session, 99999, pw_.reporting_date())
    assert info.value.code == "not_found" and info.value.http_status == 404
    with pytest.raises(DocumentError) as info:
        report.generate_project_profitability(pw.session, pw.mcuk, "31/10/2026")
    assert info.value.code == "invalid_date"


# --- the shared journey databases (F built through the API on the Day 2-7 walks) ----------------


@pytest.mark.parametrize("template", ["d6_ledger_env", "d7_ledger_env"])
def test_f1_in_the_shared_journey(request, template):
    env = request.getfixturevalue(template)
    company = env.company_ids["MCUK"]
    with env.session() as session:
        before = counts(session)
        result = report.generate_project_profitability(session, company, pw_.reporting_date())
        assert counts(session) == before  # no journal for BTH, none for anything
        assert_f1(f_row(result))
        projects = assert_equals_day6_for_every_project(session, company, pw_.reporting_date())
        assert projects > 1
        assert counts(session) == before
        # the take-on is shown apart from the ledger figures, and the ledger tie-out holds for all
        assert result["tie_out_agrees"] is True
        for row in result["items"]:
            assert row["tie_out"]["agrees"], row["project_code"]
            assert row["take_on"]["label"].startswith("pre-ledger take-on")
