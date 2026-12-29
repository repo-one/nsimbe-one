"""Day 8 AC8: what-if scenarios (drivers from a chosen month, HALF_UP once per line and month,
profit impact, never posted, create a DRAFT version). Expected figures are worked out in the
tests from the posted and budgeted inputs; none is a bar figure."""

from contextlib import contextmanager
from decimal import ROUND_HALF_UP, Decimal

import ap_world
import gl_world
import pytest
import test_fpa_world as fw
from sqlalchemy import select

from app.engines.errors import DocumentError
from app.engines.fpa import forecasts, scenarios
from app.models import AuditLog, ForecastAssumption, ForecastLine, ForecastScenario

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

PREP = fw.PREPARER
APPR = fw.APPROVER
M = 1_000_000


@contextmanager
def raises(code: str):
    with pytest.raises(DocumentError) as info:
        yield
    assert info.value.code == code, info.value.message


def half_up(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


@pytest.fixture
def world(ap):
    fw.post_actuals(ap)
    budget = fw.small_budget(ap, approve=True)
    version = forecasts.create_forecast_version(
        ap.session, ap.u(PREP), ap.mcuk, "Base", budget.id, "2026-11"
    )
    forecasts.set_forecast_lines(
        ap.session,
        ap.u(PREP),
        version.id,
        [fw.line("6300", "2027-01", 333), fw.line("6300", "2027-02", 40)],
    )
    forecasts.submit_forecast(ap.session, ap.u(PREP), version.id)
    forecasts.approve_forecast(ap.session, ap.u(APPR), version.id)
    return ap, version


def make_scenario(world, assumptions):
    ap, version = world
    scenario = scenarios.create_scenario(ap.session, ap.u(PREP), ap.mcuk, version.id, "What if")
    scenarios.set_scenario_assumptions(ap.session, ap.u(PREP), scenario.id, assumptions)
    return scenario


def drivers(revenue="-5.00", cos="-2.50", payroll="3.00", overheads="1.25"):
    return [
        {"driver": "revenue_pct", "value_pct": revenue, "from_period": "2026-12", "note": "n1"},
        {"driver": "cost_of_sales_pct", "value_pct": cos, "from_period": "2026-12"},
        {"driver": "payroll_pct", "value_pct": payroll, "from_period": "2027-01"},
        {"driver": "overheads_pct", "value_pct": overheads, "from_period": "2027-01"},
    ]


def row(result, code):
    return next(r for r in result["accounts"] if r["account_code"] == code)


def test_each_driver_moves_its_own_accounts_from_its_month_only(world):
    ap, _ = world
    result = scenarios.scenario_result(ap.session, make_scenario(world, drivers()).id)
    revenue = row(result, "4000")
    # Oct and Nov are actual months (ledger): never changed; Dec to Sep are 95% of the budget
    assert (
        revenue["base_months_minor"][:2]
        == revenue["scenario_months_minor"][:2]
        == [
            100 * M,
            60 * M,
        ]
    )
    assert revenue["scenario_months_minor"][2:] == [95 * M] * 10
    materials = row(result, "5100")
    assert (
        materials["scenario_months_minor"][2:] == [half_up(Decimal(20 * M) * Decimal("0.975"))] * 10
    )
    payroll = row(result, "6000")
    assert payroll["scenario_months_minor"][2] == 5 * M  # December: driver starts in January
    assert payroll["scenario_months_minor"][3:] == [half_up(Decimal(5 * M) * Decimal("1.03"))] * 9
    assert payroll["driver"] == "payroll_pct"
    assert row(result, "4000")["driver"] == "revenue_pct"
    assert row(result, "6300")["driver"] == "overheads_pct"
    assert result["label"] == "What-if scenario — not a forecast of record"


def test_each_line_and_month_is_rounded_half_up_once(world):
    ap, _ = world
    result = scenarios.scenario_result(ap.session, make_scenario(world, drivers()).id)
    utilities = row(result, "6300")
    # Jan 333 x 1.0125 = 337.1625 -> 337; Feb 40 x 1.0125 = 40.5 -> 41 (half up, not half even)
    assert utilities["base_months_minor"][3:5] == [333, 40]
    assert utilities["scenario_months_minor"][3:5] == [337, 41]


def test_profit_impact_is_scenario_less_base_by_month_and_for_the_year(world):
    ap, _ = world
    result = scenarios.scenario_result(ap.session, make_scenario(world, drivers()).id)
    # revenue -5m x 10 months; cost of sales -0.5m x 10 (profit +); payroll +0.15m x 9; overheads +5
    expected = -50 * M + 5 * M - 1_350_000 - 5
    assert result["profit"]["impact_minor"] == expected
    assert result["profit"]["scenario_minor"] - result["profit"]["base_minor"] == expected
    by_month = result["profit"]["by_month"]
    assert sum(m["profit_impact_minor"] for m in by_month) == expected
    assert [m["profit_impact_minor"] for m in by_month[:2]] == [0, 0]  # actual months
    assert by_month[2]["profit_impact_minor"] == -5 * M + 500_000
    assert result["by_driver"]["revenue_pct"]["impact_minor"] == -50 * M
    assert result["by_driver"]["cost_of_sales_pct"]["impact_minor"] == 5 * M
    assert result["by_driver"]["payroll_pct"]["impact_minor"] == -1_350_000
    assert result["by_driver"]["overheads_pct"]["impact_minor"] == -5


def test_a_driver_starting_in_an_actual_month_applies_from_the_first_forecast_month(world):
    ap, _ = world
    early = [
        {"driver": "revenue_pct", "value_pct": "-10.00", "from_period": "2026-10", "note": None}
    ]
    result = scenarios.scenario_result(ap.session, make_scenario(world, early).id)
    revenue = row(result, "4000")
    assert revenue["scenario_months_minor"][:2] == [100 * M, 60 * M]
    assert revenue["scenario_months_minor"][2] == 90 * M


def test_no_assumptions_means_scenario_equals_base(world):
    ap, _ = world
    result = scenarios.scenario_result(ap.session, make_scenario(world, []).id)
    assert result["profit"]["impact_minor"] == 0
    assert all(r["difference_minor"] == 0 for r in result["accounts"])


def test_result_sits_beside_the_base_forecast_outturn(world):
    ap, version = world
    result = scenarios.scenario_result(ap.session, make_scenario(world, drivers()).id)
    outturn = forecasts.forecast_outturn(ap.session, version.id)
    for account in outturn["accounts"]:
        assert row(result, account["account_code"])["base_total_minor"] == account["outturn_minor"]
    assert result["profit"]["base_minor"] == outturn["profit"]["outturn_minor"]


def test_assumption_validation(world):
    ap, version = world
    scenario = scenarios.create_scenario(ap.session, ap.u(PREP), ap.mcuk, version.id, "S")
    uid = ap.u(PREP)

    def one(**changes):
        item = {"driver": "revenue_pct", "value_pct": "5.00", "from_period": "2026-12"}
        return [item | changes]

    for bad, code in (
        (one(value_pct="5"), "invalid_percentage"),
        (one(value_pct="5.0"), "invalid_percentage"),
        (one(value_pct="abc"), "invalid_percentage"),
        (one(value_pct=5), "invalid_percentage"),
        (one(value_pct="1000.01"), "invalid_percentage"),
        (one(value_pct="-100.01"), "invalid_percentage"),
        (one(driver="other_pct"), "invalid_driver"),
        (one(from_period="2025-12"), "period_not_in_year"),
        (one() + one(value_pct="1.00"), "duplicate_driver"),
        (["x"], "validation_error"),
    ):
        with raises(code):
            scenarios.set_scenario_assumptions(ap.session, uid, scenario.id, bad)
    scenarios.set_scenario_assumptions(ap.session, uid, scenario.id, one(value_pct="-100.00"))
    scenarios.set_scenario_assumptions(ap.session, uid, scenario.id, one(value_pct="1000.00"))
    # a second call replaces: one assumption row, not two
    assert (
        len(
            ap.session.scalars(
                select(ForecastAssumption).where(ForecastAssumption.scenario_id == scenario.id)
            ).all()
        )
        == 1
    )


def test_a_scenario_posts_nothing_stores_no_figures_and_is_not_a_version(world):
    ap, version = world
    before_journals = fw.journal_count(ap.session)
    lines_before = len(ap.session.scalars(select(ForecastLine.id)).all())
    scenario = make_scenario(world, drivers())
    scenarios.scenario_result(ap.session, scenario.id)
    assert fw.journal_count(ap.session) == before_journals
    assert len(ap.session.scalars(select(ForecastLine.id)).all()) == lines_before
    assert forecasts.list_forecast_versions(ap.session, ap.mcuk)["total"] == 1
    assert scenarios.list_scenarios(ap.session, ap.mcuk)["items"][0]["label"].startswith("What-if")
    actions = {a.action for a in ap.session.scalars(select(AuditLog))}
    assert {"forecast_scenario.created", "forecast_scenario.assumptions_set"} <= actions
    assert ap.session.get(ForecastScenario, scenario.id).base_version_id == version.id


def test_create_version_from_scenario_is_a_new_draft_with_the_scenario_amounts(world):
    ap, version = world
    scenario = make_scenario(world, drivers())
    result = scenarios.scenario_result(ap.session, scenario.id)
    new = scenarios.create_version_from_scenario(
        ap.session, ap.u(PREP), scenario.id, "From what-if"
    )
    assert new.status == "draft"
    assert new.id != version.id and new.copied_from_id == version.id
    assert new.actuals_through_period_id == version.actuals_through_period_id
    outturn = forecasts.forecast_outturn(ap.session, new.id)
    for account in result["accounts"]:
        got = row(outturn, account["account_code"])
        assert [m["amount_minor"] for m in got["months"][2:]] == account["scenario_months_minor"][
            2:
        ]
    assert outturn["profit"]["outturn_minor"] == result["profit"]["scenario_minor"]
    # the assumptions are recorded on the version; the base is untouched
    assert {(a["driver"], a["value_pct"]) for a in outturn["assumptions"]} == {
        ("revenue_pct", "-5.00"),
        ("cost_of_sales_pct", "-2.50"),
        ("payroll_pct", "3.00"),
        ("overheads_pct", "1.25"),
    }
    base_again = forecasts.forecast_outturn(ap.session, version.id)
    assert base_again["profit"]["outturn_minor"] == result["profit"]["base_minor"]
    assert version.status == "approved"
    # it follows the normal workflow: the preparer cannot approve it
    forecasts.submit_forecast(ap.session, ap.u(PREP), new.id)
    with pytest.raises(DocumentError) as info:
        forecasts.approve_forecast(ap.session, ap.u(PREP), new.id)
    assert info.value.code == "segregation_of_duties"
    forecasts.approve_forecast(ap.session, ap.u(APPR), new.id)
    assert any(
        a.action == "forecast_version.created_from_scenario"
        for a in ap.session.scalars(select(AuditLog))
    )


def test_not_found_and_company_checks(world):
    ap, version = world
    with raises("not_found"):
        scenarios.scenario_result(ap.session, 9999)
    with raises("not_found"):
        scenarios.create_scenario(ap.session, ap.u(PREP), ap.company_ids["MIEG"], version.id, "x")
    with raises("validation_error"):
        scenarios.create_scenario(ap.session, ap.u(PREP), ap.mcuk, version.id, " ")


def test_the_payroll_driver_covers_the_labour_accounts_only(ap):
    from app.models import ChartOfAccount

    accounts = {a.code: a for a in ap.session.scalars(select(ChartOfAccount))}
    assert scenarios.driver_of(accounts["4000"]) == "revenue_pct"
    assert scenarios.driver_of(accounts["5200"]) == "cost_of_sales_pct"
    assert scenarios.driver_of(accounts["6000"]) == "payroll_pct"
    assert scenarios.driver_of(accounts["6110"]) == "payroll_pct"
    assert scenarios.driver_of(accounts["6300"]) == "overheads_pct"
    assert scenarios.driver_of(accounts["7100"]) is None
