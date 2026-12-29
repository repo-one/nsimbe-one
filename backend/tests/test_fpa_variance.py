"""Day 8 AC6: budget versus actual (accounts and P&L lines, month and YTD, rounding, status).

Engine level in an isolated database with posted October and November 2026 journals
(`test_fpa_world.POSTINGS`) and a small non-bar budget.
"""

import json
from datetime import date

import ap_world
import gl_world
import pytest
import test_fpa_world as fw
from sqlalchemy import select

from app.engines.errors import DocumentError
from app.engines.fpa import variance
from app.engines.fpa._common import favourable_text, pct_text
from app.models import ChartOfAccount, ReportDefinition, ReportLine, ReportLineAccount

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

OCT = (date(2026, 10, 1), date(2026, 10, 31))
NOV = (date(2026, 11, 1), date(2026, 11, 30))


@pytest.fixture
def world(ap):
    fw.post_actuals(ap)
    budget = fw.small_budget(ap)
    return ap, budget


def run(world, period, **kwargs):
    ap, budget = world
    return variance.generate_budget_variance(
        ap.session, ap.mcuk, budget.id, period[0], period[1], **kwargs
    )


def row(result, code):
    return next(r for r in result["accounts"] if r["account_code"] == code)


def seed_definition(session, *, unmapped_6300: bool = True) -> None:
    """A small PL-STD built in the test (P2's seed function is not a dependency of this test)."""
    definition = ReportDefinition(code="PL-STD", statement="pl", name="Profit and loss")
    session.add(definition)
    session.flush()
    ids = {c: i for c, i in session.execute(select(ChartOfAccount.code, ChartOfAccount.id))}
    spec = [
        ("acct_4000", "accounts", ["4000"], None),
        ("acct_5100", "accounts", ["5100"], None),
        ("gross_profit", "subtotal", [], ["acct_4000", "acct_5100"]),
        ("payroll_costs", "accounts", ["6000", "6010"], None),
        ("operating_profit", "subtotal", [], ["gross_profit", "payroll_costs"]),
        ("tax", "fixed", [], None),
    ]
    if not unmapped_6300:
        spec.insert(4, ("acct_6300", "accounts", ["6300"], None))
        spec[5] = (
            "operating_profit",
            "subtotal",
            [],
            ["gross_profit", "payroll_costs", "acct_6300"],
        )
    for order, (code, kind, accounts, components) in enumerate(spec, start=1):
        line = ReportLine(
            definition_id=definition.id,
            code=code,
            label=code.replace("_", " ").title(),
            line_type=kind,
            sort_order=order,
            components=json.dumps(components) if components else None,
            always_show=kind in ("subtotal", "fixed"),
        )
        session.add(line)
        session.flush()
        for account in accounts:
            session.add(
                ReportLineAccount(
                    definition_id=definition.id, line_id=line.id, account_id=ids[account]
                )
            )
    session.flush()


def test_month_columns_actual_budget_variance_and_status_by_nature(world):
    result = run(world, OCT)
    revenue = row(result, "4000")["month"]
    assert (revenue["actual_minor"], revenue["budget_minor"], revenue["variance_minor"]) == (
        100_000_000,
        100_000_000,
        0,
    )
    assert revenue["status"] == "on_budget"
    assert revenue["variance_pct"] == "0.00"
    # an unbudgeted cost: variance = actual, percentage not given, with the reason
    utilities = row(result, "6300")["month"]
    assert utilities["budget_minor"] == 0
    assert utilities["variance_minor"] == 1_000_000
    assert utilities["variance_pct"] is None
    assert utilities["variance_pct_reason"] == "The budget is 0."
    assert utilities["status"] == "adverse"  # overspend on a cost


def test_november_shortfall_income_adverse_cost_favourable(world):
    result = run(world, NOV)
    revenue = row(result, "4000")["month"]
    assert revenue["variance_minor"] == -40_000_000
    assert revenue["variance_pct"] == "-40.00"
    assert revenue["status"] == "adverse"  # less income than budget
    materials = row(result, "5100")["month"]
    assert (materials["variance_minor"], materials["variance_pct"]) == (-10_000_000, "-50.00")
    assert materials["status"] == "favourable"  # less cost than budget
    payroll = row(result, "6000")["month"]
    assert (payroll["actual_minor"], payroll["variance_pct"]) == (0, "-100.00")
    assert payroll["status"] == "favourable"


def test_ytd_runs_from_the_financial_year_start_to_the_end_of_the_range(world):
    result = run(world, NOV)
    assert result["ytd_from"] == date(2026, 10, 1)
    revenue = row(result, "4000")["ytd"]
    assert (revenue["actual_minor"], revenue["budget_minor"]) == (160_000_000, 200_000_000)
    assert revenue["variance_pct"] == "-20.00"
    assert result["months"] == ["2026-11"]
    assert run(world, (date(2026, 10, 1), date(2026, 11, 30)))["months"] == ["2026-10", "2026-11"]


def test_profit_row_uses_presentation_signs_and_matches_the_accounts(world):
    result = run(world, NOV)
    month = result["profit"]["month"]
    assert month["actual_minor"] == 60_000_000 - 10_000_000
    assert month["budget_minor"] == 100_000_000 - 20_000_000 - 5_000_000
    assert month["variance_minor"] == -25_000_000
    assert month["status"] == "adverse"
    # sum of the account rows (converted to presentation signs) = profit, month and YTD
    for column in ("month", "ytd"):
        total = 0
        for account in result["accounts"]:
            sign = 1 if account["nature"] == "income" else -1
            total += sign * account[column]["actual_minor"]
        assert total == result["profit"][column]["actual_minor"]


def test_actuals_are_the_ledger_not_a_stored_copy(world):
    ap, _ = world
    before = run(world, OCT)
    fw.post_journal(ap, "1200", "4000", 7_000_000, date(2026, 10, 25), "More revenue")
    after = run(world, OCT)
    assert row(after, "4000")["month"]["actual_minor"] == (
        row(before, "4000")["month"]["actual_minor"] + 7_000_000
    )


@pytest.mark.parametrize(
    ("variance_minor", "budget", "expected"),
    [
        (1, 8, "12.50"),
        (1, 800, "0.13"),  # 0.125 rounds half up
        (-1, 800, "-0.13"),  # away from zero, HALF_UP
        (-2, 3, "-66.67"),
        (1, 3, "33.33"),
        (5, -10, "50.00"),  # a negative budget uses its magnitude
        (0, 5, "0.00"),
        (7, 0, None),
    ],
)
def test_variance_percentage_is_two_dp_half_up_from_unrounded_values(
    variance_minor, budget, expected
):
    assert pct_text(variance_minor, budget) == expected


def test_status_words():
    assert favourable_text(5, "income") == "favourable"
    assert favourable_text(-5, "income") == "adverse"
    assert favourable_text(5, "cost") == "adverse"
    assert favourable_text(-5, "cost") == "favourable"
    assert favourable_text(0, "cost") == "on_budget"


def test_a_one_penny_variance_rounds_from_the_unrounded_ratio(ap):
    fw.post_journal(ap, "1200", "4000", 100_000_001, date(2026, 10, 15), "Penny over")
    budget = fw.small_budget(ap)
    result = variance.generate_budget_variance(ap.session, ap.mcuk, budget.id, *OCT)
    cell = row(result, "4000")["month"]
    assert cell["variance_minor"] == 1
    assert cell["variance_pct"] == "0.00"  # 0.000001 % rounds to 0.00


def test_without_a_seeded_definition_the_result_is_per_account_only(world):
    result = run(world, OCT)
    assert result["lines"] == []
    assert result["lines_source"] is None


def test_lines_follow_the_definition_with_subtotals_and_an_unmapped_line(world):
    ap, _ = world
    seed_definition(ap.session)
    result = run(world, NOV)
    assert result["lines_source"] == "PL-STD"
    lines = {line["line_code"]: line for line in result["lines"]}
    assert [line["line_code"] for line in result["lines"]] == [
        "acct_4000",
        "acct_5100",
        "gross_profit",
        "payroll_costs",
        "operating_profit",
        "tax",
        "unmapped",
    ]
    # presentation signs on lines: income +, costs -
    assert lines["acct_4000"]["month"]["actual_minor"] == 60_000_000
    assert lines["acct_5100"]["month"]["actual_minor"] == -10_000_000
    assert lines["acct_5100"]["month"]["budget_minor"] == -20_000_000
    assert lines["gross_profit"]["month"]["actual_minor"] == 50_000_000
    assert lines["gross_profit"]["month"]["budget_minor"] == 80_000_000
    # a positive variance on a line is always favourable: less cost than budget
    assert lines["acct_5100"]["month"]["variance_minor"] == 10_000_000
    assert lines["acct_5100"]["month"]["status"] == "favourable"
    assert lines["gross_profit"]["month"]["status"] == "adverse"
    assert lines["tax"]["month"]["actual_minor"] == 0
    assert lines["operating_profit"]["ytd"]["budget_minor"] == 2 * 80_000_000 - 2 * 5_000_000
    # 6300 is not mapped by this definition: shown on "unmapped", so profit still reconciles
    assert lines["unmapped"]["ytd"]["actual_minor"] == -1_000_000
    assert (
        lines["operating_profit"]["ytd"]["actual_minor"] + lines["unmapped"]["ytd"]["actual_minor"]
        == result["profit"]["ytd"]["actual_minor"]
    )


def test_a_fully_mapped_definition_has_no_unmapped_line(world):
    ap, _ = world
    seed_definition(ap.session, unmapped_6300=False)
    result = run(world, OCT)
    assert "unmapped" not in {line["line_code"] for line in result["lines"]}
    operating = next(x for x in result["lines"] if x["line_code"] == "operating_profit")
    assert operating["month"]["actual_minor"] == result["profit"]["month"]["actual_minor"]


def test_range_rules(world):
    ap, budget = world
    for bad, code in (
        ((date(2026, 10, 2), date(2026, 10, 31)), "range_not_period_aligned"),
        ((date(2026, 10, 1), date(2026, 10, 30)), "range_not_period_aligned"),
        ((date(2026, 9, 1), date(2026, 10, 31)), "range_crosses_financial_year"),
        ((date(2027, 9, 1), date(2027, 10, 31)), "range_crosses_financial_year"),
        ((date(2026, 11, 1), date(2026, 10, 31)), "invalid_date"),
    ):
        with pytest.raises(DocumentError) as info:
            variance.generate_budget_variance(ap.session, ap.mcuk, budget.id, *bad)
        assert info.value.code == code
        assert info.value.http_status == 422


def test_a_budget_of_another_company_is_not_found(world):
    ap, budget = world
    other = ap.company_ids["MIEG"]
    with pytest.raises(DocumentError) as info:
        variance.generate_budget_variance(ap.session, other, budget.id, *OCT)
    assert info.value.code == "not_found"


def test_the_result_states_its_sign_convention_and_posts_nothing(world):
    ap, _ = world
    before = fw.journal_count(ap.session)
    result = run(world, OCT)
    assert "presentation signs" in result["sign_convention"]
    assert result["currency_code"] == "GBP"
    assert fw.journal_count(ap.session) == before


def test_with_the_seeded_statement_definition_lines_equal_the_pl_statement(world):
    """The variance engine's actuals agree with P2's profit and loss for every line."""
    from app.engines.reporting import statements

    ap, _ = world
    fw.seed_definitions(ap)
    result = run(world, NOV)
    statement = statements.generate_profit_and_loss(ap.session, ap.mcuk, *NOV, show_zero=True)
    by_code = {line.code: line for line in statement.lines}
    assert result["lines_source"] == "PL-STD"
    assert result["lines"], "no lines from the seeded definition"
    for line in result["lines"]:
        assert line["month"]["actual_minor"] == by_code[line["line_code"]].amount_minor, line
        assert line["ytd"]["actual_minor"] == by_code[line["line_code"]].comparatives["ytd"], line
    assert "unmapped" not in {line["line_code"] for line in result["lines"]}
    profit = by_code["profit_for_period"]
    assert result["profit"]["month"]["actual_minor"] == profit.amount_minor
    assert result["profit"]["ytd"]["actual_minor"] == profit.comparatives["ytd"]
