"""Day 8 AC9: the five management KPIs (formulas stated, computed live from the statements).

Isolated database: seeded statement definitions, October and November 2026 journals
(`test_fpa_world.POSTINGS`). Expected values are worked out from those postings in the test.
"""

from datetime import date

import ap_world
import gl_world
import pytest
import test_fpa_world as fw

from app.engines.errors import DocumentError
from app.engines.reporting import kpis, statements

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

M = 1_000_000


@pytest.fixture
def world(ap):
    fw.seed_definitions(ap)
    fw.post_actuals(ap)
    return ap


def by_code(result):
    return {k["code"]: k for k in result["kpis"]}


def test_october_kpis(world):
    result = kpis.generate_kpis(world.session, world.mcuk, "2026-10")
    k = by_code(result)
    assert (result["period"], result["company_code"], result["currency_code"]) == (
        "2026-10",
        "MCUK",
        "GBP",
    )
    assert k["revenue"]["month"] == 100 * M and k["revenue"]["ytd"] == 100 * M
    # gross profit = revenue - materials = 80m; operating = 80m - payroll 5m - utilities 1m = 74m
    assert k["gross_margin_pct"]["month"] == "80.00"
    assert k["operating_margin_pct"]["month"] == "74.00"
    assert k["cash"]["month"] == 0
    # net current assets at 31 Oct: prepayments 100m less accruals (20 + 5 + 1)m
    assert k["net_current_assets"]["month"] == 100 * M - 26 * M
    assert result["integrity_ok"] is True


def test_november_month_and_year_to_date_differ(world):
    k = by_code(kpis.generate_kpis(world.session, world.mcuk, "2026-11"))
    assert k["revenue"]["month"] == 60 * M and k["revenue"]["ytd"] == 160 * M
    assert k["gross_margin_pct"]["month"] == "83.33"  # 50 / 60
    assert k["gross_margin_pct"]["ytd"] == "81.25"  # 130 / 160
    assert k["operating_margin_pct"]["ytd"] == "77.50"  # 124 / 160
    assert k["net_current_assets"]["month"] == 160 * M - 36 * M


def test_kpis_equal_the_statements_they_come_from(world):
    pl = statements.generate_profit_and_loss(
        world.session, world.mcuk, date(2026, 11, 1), date(2026, 11, 30)
    )
    bs = statements.generate_balance_sheet(
        world.session, world.mcuk, date(2026, 11, 30), show_zero=True
    )
    k = by_code(kpis.generate_kpis(world.session, world.mcuk, "2026-11"))
    assert k["revenue"]["month"] == pl.line("acct_4000").amount_minor
    assert k["revenue"]["ytd"] == pl.line("acct_4000").comparatives["ytd"]
    assert k["cash"]["month"] == bs.line("cash_at_bank").amount_minor
    assert k["net_current_assets"]["month"] == (
        bs.line("current_assets").amount_minor + bs.line("current_liabilities").amount_minor
    )


def test_no_revenue_gives_no_percentage_and_a_reason(world):
    december = by_code(kpis.generate_kpis(world.session, world.mcuk, "2026-12"))
    for code in ("gross_margin_pct", "operating_margin_pct"):
        assert december[code]["month"] is None
        assert december[code]["reason"] == "Revenue is 0 for the month."
    # year to date still has revenue
    assert december["gross_margin_pct"]["ytd"] == "81.25"
    assert december["revenue"]["month"] == 0


def test_every_kpi_states_its_formula_and_a_drill_target(world):
    result = kpis.generate_kpis(world.session, world.mcuk, "2026-10")
    assert [k["code"] for k in result["kpis"]] == [
        "revenue",
        "gross_margin_pct",
        "operating_margin_pct",
        "cash",
        "net_current_assets",
    ]
    for k in result["kpis"]:
        assert k["formula"]
        assert k["drill"]["statement"] in ("pl", "bs") and k["drill"]["lines"]
    assert by_code(result)["cash"]["drill"]["as_at"] == date(2026, 10, 31)


def test_kpis_are_live_not_stored(world):
    before = by_code(kpis.generate_kpis(world.session, world.mcuk, "2026-10"))
    fw.post_journal(world, "1200", "4000", 10 * M, date(2026, 10, 28), "Late revenue")
    after = by_code(kpis.generate_kpis(world.session, world.mcuk, "2026-10"))
    assert after["revenue"]["month"] == before["revenue"]["month"] + 10 * M


def test_period_resolution_and_errors(world):
    october = kpis.resolve_period(world.session, world.mcuk, "2026-10")
    assert kpis.resolve_period(world.session, world.mcuk, october.id).id == october.id
    assert kpis.generate_kpis(world.session, world.mcuk, october.id)["period"] == "2026-10"
    for bad in ("2026-13", "oct", 999999, None, "2010-01"):
        with pytest.raises(DocumentError) as info:
            kpis.resolve_period(world.session, world.mcuk, bad)
        assert info.value.code == "not_found"
    # another company's period id is not found
    with pytest.raises(DocumentError):
        kpis.resolve_period(world.session, world.company_ids["MIEG"], october.id)


@pytest.mark.parametrize(
    ("numerator", "denominator", "expected"),
    [(1, 3, "33.33"), (2, 3, "66.67"), (1, 800, "0.13"), (-1, 800, "-0.13"), (5, 0, None)],
)
def test_percentages_are_two_dp_half_up_from_unrounded_values(numerator, denominator, expected):
    assert kpis.pct_of(numerator, denominator) == expected
