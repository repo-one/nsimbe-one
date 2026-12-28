"""Pure unit tests of the project margin arithmetic, driven by scenario-F.yaml at run time."""

from fractions import Fraction
from pathlib import Path

import pytest
import yaml

from app.engines.projects.categories import (
    BUDGET_CATEGORIES,
    COST_CATEGORIES,
    category_for_account,
)
from app.engines.projects.margin_math import (
    half_up,
    margin_figures,
    pct_text,
    percent_complete_exact,
)

BAR = Path(__file__).resolve().parents[2] / "docs" / "financial-rules" / "bar"


@pytest.fixture(scope="module")
def bar_f() -> dict:
    return yaml.safe_load((BAR / "scenario-F.yaml").read_text(encoding="utf-8"))


def _inputs(bar_f: dict) -> dict:
    i = bar_f["inputs"]
    return {
        "contract_original": i["contract_value_minor"],
        "contract_revised": i["contract_value_minor"],
        "original_budget": i["original_cost_budget_minor"],
        "actual": i["actual_cost_to_date_minor"],
        "committed": i["open_commitments_minor"],
        "uncommitted": i["uncommitted_estimate_to_complete_minor"],
        "billed": i["billed_to_date_minor"],
    }


def test_every_bar_figure_from_the_inputs(bar_f):
    figures = margin_figures(**_inputs(bar_f))
    expected = bar_f["expected"]["figures"]
    assert len(expected) == 24
    for key, value in expected.items():
        assert figures[key] == value, key
        assert type(figures[key]) is type(value), key
    assert figures["reasons"] == {}


def test_current_budget_extras(bar_f):
    figures = margin_figures(**_inputs(bar_f), current_budget=1040000000)
    assert figures["current_budget_minor"] == 1040000000
    assert figures["actual_plus_committed_over_current_budget_minor"] == (
        bar_f["expected"]["figures"]["actual_plus_committed_minor"] - 1040000000
    )


def test_half_up_exact_half_goes_away_from_zero():
    assert half_up(Fraction(5, 2)) == 3
    assert half_up(Fraction(-5, 2)) == -3
    assert half_up(Fraction(49, 20)) == 2
    assert half_up(7) == 7


def test_pct_text_is_half_up_from_unrounded():
    assert pct_text(Fraction(1005, 100)) == "10.05"
    assert pct_text(Fraction(10005, 1000)) == "10.01"  # 10.005 exact half rounds up
    assert pct_text(Fraction(-10005, 1000)) == "-10.01"
    assert pct_text(Fraction(-1, 1000)) == "0.00"


def test_percent_complete_capped_at_100(bar_f):
    inputs = _inputs(bar_f) | {"actual": 2_000_000_000, "committed": 0, "uncommitted": 0}
    inputs["original_budget"] = 1000
    figures = margin_figures(**inputs)
    # EAC == actual here so exactly 100; force actual > EAC through a negative uncommitted is
    # impossible, so check the helper directly too.
    assert figures["percent_complete_cost_to_cost_pct"] == "100.00"
    assert percent_complete_exact(150, 100) == Fraction(1)
    assert figures["earned_revenue_to_date_minor"] == inputs["contract_revised"]


def test_earned_revenue_uses_exact_fraction_not_rounded_percent(bar_f):
    figures = margin_figures(**_inputs(bar_f))
    i = bar_f["inputs"]
    exact = Fraction(i["contract_value_minor"] * i["actual_cost_to_date_minor"], 1075000000)
    assert figures["earned_revenue_to_date_minor"] == half_up(exact)
    assert figures["earned_revenue_to_date_minor"] != round(i["contract_value_minor"] * 0.6698)


def test_zero_denominators_give_null_with_a_reason():
    figures = margin_figures(
        contract_original=0,
        contract_revised=0,
        original_budget=0,
        actual=0,
        committed=0,
        uncommitted=0,
        billed=0,
    )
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
        assert figures[key] is None, key
        assert figures["reasons"][key], key
    assert figures["onerous_contract_provision_minor"] == 0
    assert figures["overrun_flag"] is False


def test_onerous_provision_when_eac_exceeds_revised_contract(bar_f):
    inputs = _inputs(bar_f) | {"uncommitted": 200_000_000}
    figures = margin_figures(**inputs)
    assert figures["onerous_contract_provision_minor"] == (
        inputs["actual"] + inputs["committed"] + 200_000_000 - inputs["contract_revised"]
    )
    assert figures["revised_forecast_margin_minor"] < 0
    assert figures["revised_margin_pct"].startswith("-")


def test_overrun_flag_is_actual_plus_committed_vs_original_budget(bar_f):
    inputs = _inputs(bar_f)
    at_budget = inputs | {"committed": inputs["original_budget"] - inputs["actual"]}
    assert margin_figures(**at_budget)["overrun_flag"] is False
    assert margin_figures(**(at_budget | {"committed": at_budget["committed"] + 1}))["overrun_flag"]


def test_contract_asset_negative_is_over_billed(bar_f):
    figures = margin_figures(**(_inputs(bar_f) | {"billed": 900000000}))
    assert figures["contract_asset_under_billed_minor"] < 0


def test_category_mapping_by_account_code():
    assert category_for_account("5100") == "materials"
    assert category_for_account("5200") == "subcontract"
    for code in ("6000", "6010", "6020", "6100", "6110"):
        assert category_for_account(code) == "labour"
    for code in ("6300", "6700", "6800"):
        assert category_for_account(code) == "plant_and_preliminaries"
    assert category_for_account("5900") == "other"
    assert category_for_account("6400") == "other"
    assert "contingency" not in COST_CATEGORIES
    assert "contingency" in BUDGET_CATEGORIES
