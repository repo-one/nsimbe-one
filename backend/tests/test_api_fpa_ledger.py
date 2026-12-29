"""FP&A and pack figures against the ledger through HTTP (Day 8, plan D4: nothing stored).

On the isolated H database (H's statement-date posted set built through the app) a budget, a
forecast version and a pack are created through the endpoints and read back: the variance actuals
equal the profit and loss lines, the forecast outturn's actual months are the ledger (and move when
the ledger moves, with no forecast edit), the KPIs and the pack's statements equal H's figures from
the bar YAML. The budget amounts are the tests' own; every other figure comes from the YAML or the
API's own statements.
"""

from decimal import ROUND_HALF_UP, Decimal

import api_factories
import h_world
import pytest
import test_d8_bar_h as hb
from api_factories import D8Api

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d6_matched_template = api_factories.d6_matched_template
d7_ledger_template = api_factories.d7_ledger_template
h_shared_template = h_world.h_shared_template
h_before_template = h_world.h_before_template
h_statement_template = h_world.h_statement_template

FM, FD, FC = "james.holloway", "alison.crowther", "richard.ashworth"
START, END = hb.START.isoformat(), hb.END.isoformat()
PERIOD = {"date_from": START, "date_to": END}
SYNTHETIC = "Synthetic demonstration budget"


@pytest.fixture
def d8(h_statement_template, tmp_path):
    env = api_factories.open_env(h_statement_template, tmp_path)
    yield D8Api(env)
    api_factories.close_env(env)


def pl_amounts(api: D8Api, **extra) -> dict[str, int]:
    body = api.get(FC, "/reports/profit-and-loss", company_id=api.mcuk, **PERIOD, **extra)
    return {line["code"]: line["amount_minor"] for line in body["lines"]}


def pct(numerator: int, denominator: int) -> str | None:
    if denominator == 0:
        return None
    value = Decimal(numerator) * 100 / Decimal(abs(denominator))
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def test_budget_variance_actuals_are_the_ledger_and_equal_the_profit_and_loss(d8):
    budget = d8.budget("approved")
    body = d8.get(FM, "/budget-variance", company_id=d8.mcuk, budget_id=budget["id"], **PERIOD)
    pl = d8.get(FC, "/reports/profit-and-loss", company_id=d8.mcuk, **PERIOD)
    shown = {line["code"]: line for line in pl["lines"]}
    assert body["labels"] == [SYNTHETIC] and body["company_code"] == "MCUK"
    assert body["date_from"] == START and body["date_to"] == END and body["ytd_from"] == START
    assert body["budget"]["code"] == budget["code"] and body["months"] == ["2026-10"]
    # per P&L line (presentation signs): actual = the statement line, month and year to date
    assert body["lines"] and body["lines_source"] == "PL-STD"
    for line in body["lines"]:
        code = line["line_code"]
        assert line["month"]["actual_minor"] == shown[code]["amount_minor"], code
        assert line["ytd"]["actual_minor"] == shown[code]["comparatives"]["ytd"], code
        for column in ("month", "ytd"):
            cell = line[column]
            assert cell["variance_minor"] == cell["actual_minor"] - cell["budget_minor"], code
            assert cell["variance_pct"] == pct(cell["variance_minor"], cell["budget_minor"]), code
    # per account (normal side: costs positive); favourable / adverse follows the nature
    by_code = {a["account_code"]: a for a in body["accounts"]}
    assert by_code["4000"]["nature"] == "income" and by_code["5200"]["nature"] == "cost"
    assert by_code["4000"]["month"]["actual_minor"] == shown["acct_4000"]["amount_minor"]
    assert by_code["5200"]["month"]["actual_minor"] == -shown["acct_5200"]["amount_minor"]
    for account in body["accounts"]:
        cell = account["month"]
        variance = cell["variance_minor"]
        good = variance > 0 if account["nature"] == "income" else variance < 0
        want = "on_budget" if variance == 0 else ("favourable" if good else "adverse")
        assert cell["status"] == want, account["account_code"]
    assert body["profit"]["month"]["actual_minor"] == shown["profit_for_period"]["amount_minor"]
    # an account with an actual and no budget has no percentage, with the reason
    unbudgeted = next(
        a for a in body["accounts"]
        if a["month"]["budget_minor"] == 0 and a["month"]["actual_minor"] != 0
    )  # fmt: skip
    assert unbudgeted["month"]["variance_pct"] is None
    assert unbudgeted["month"]["variance_pct_reason"] == "The budget is 0."
    # the profit and loss with the same budget agrees with it (the integrity check says so)
    with_budget = d8.get(
        FC, "/reports/profit-and-loss", company_id=d8.mcuk, budget_id=budget["id"], **PERIOD
    )
    check = next(
        c for c in with_budget["integrity"]["checks"] if c["code"] == "budget_variance_agrees_pl"
    )
    assert check["ok"] is True and with_budget["integrity"]["ok"] is True
    assert (
        with_budget["budget"]["lines"]["acct_4000"]["month"]
        == next(x for x in body["lines"] if x["line_code"] == "acct_4000")["month"]
    )


def test_forecast_actual_months_are_the_ledger_and_move_with_it_nothing_is_stored(d8):
    budget = d8.budget("approved")
    version = d8.forecast(budget, "approved", through="2026-10")
    pl = pl_amounts(d8)
    revenue = next(a for a in version["accounts"] if a["account_code"] == "4000")
    assert revenue["months"][0]["source"] == "actual"
    assert revenue["months"][0]["amount_minor"] == pl["acct_4000"]
    insurance = next(a for a in version["accounts"] if a["account_code"] == "6300")
    before = insurance["months"][0]["amount_minor"]
    assert before == -pl["acct_6300"]  # normal side: a cost is positive
    # a journal posted after the version was approved moves the actual month, with no edit
    body = {
        "company_id": d8.mcuk,
        "journal_type": "accrual",
        "gl_date": "2026-10-20",
        "description": "Test accrual",
        "reference": "D8-TEST",
        "lines": [
            {"account_code": "6300", "side": "Dr", "amount_minor": 777700},
            {"account_code": "2150", "side": "Cr", "amount_minor": 777700},
        ],
    }
    journal = d8.post(FM, "/journals", body, 201)
    d8.post(FM, f"/journals/{journal['id']}/submit")
    d8.post(FC, f"/journals/{journal['id']}/approve")
    d8.post(FC, f"/journals/{journal['id']}/post")
    after = d8.get(FM, f"/forecasts/{version['id']}")
    assert after["status"] == "approved"
    moved = next(a for a in after["accounts"] if a["account_code"] == "6300")
    assert moved["months"][0]["amount_minor"] == before + 777700
    assert moved["months"][0]["source"] == "actual"
    assert moved["months"][1:] == insurance["months"][1:]  # forecast months are the stored ones
    assert pl_amounts(d8)["acct_6300"] == -(before + 777700)
    # the variance report moves in step
    variance = d8.get(FM, "/budget-variance", company_id=d8.mcuk, budget_id=budget["id"], **PERIOD)
    cell = next(a for a in variance["accounts"] if a["account_code"] == "6300")["month"]
    assert cell["actual_minor"] == before + 777700


def yaml_amounts(rows, codes) -> dict[str, int]:
    return dict(hb.yaml_lines(rows, codes))


def test_the_kpis_equal_h_figures_from_the_yaml(d8):
    kpis = d8.get(FC, "/reports/kpis", company_id=d8.mcuk, period="2026-10")
    pl = yaml_amounts(hb.EXPECTED["profit_and_loss"], hb.PL_CODES)
    bs = yaml_amounts(hb.EXPECTED["balance_sheet"], hb.BS_CODES)
    cf = yaml_amounts(hb.EXPECTED["cash_flow"], hb.CF_CODES)
    by_code = {k["code"]: k for k in kpis["kpis"]}
    assert by_code["revenue"]["month"] == pl["acct_4000"] == by_code["revenue"]["ytd"]
    assert by_code["gross_margin_pct"]["month"] == pct(pl["gross_profit"], pl["acct_4000"])
    assert by_code["operating_margin_pct"]["month"] == pct(pl["operating_profit"], pl["acct_4000"])
    assert by_code["cash"]["month"] == cf["cash_closing"] == bs["cash_at_bank"]
    assert (
        by_code["net_current_assets"]["month"] == bs["current_assets"] + bs["current_liabilities"]
    )
    assert kpis["integrity_ok"] is True
    assert all(
        isinstance(by_code[c]["month"], str) for c in ("gross_margin_pct", "operating_margin_pct")
    )
    assert all(k["formula"] for k in kpis["kpis"])


def test_the_pack_statements_equal_h_and_the_pack_drills(d8):
    pack = d8.pack()
    sections = pack["sections"]

    def assert_h(name, rows, codes):
        """H's lines in H's order and amounts; any other line the pack shows (the balance sheet
        lists a line that was non-zero at the prior month end) is 0."""
        wanted = hb.yaml_lines(rows, codes)
        shown = [(x["code"], x["amount_minor"]) for x in sections[name]["data"]["lines"]]
        assert [x for x in shown if x[0] in dict(wanted)] == wanted, name
        assert all(amount == 0 for code, amount in shown if code not in dict(wanted)), name

    assert_h("profit_and_loss", hb.EXPECTED["profit_and_loss"], hb.PL_CODES)
    assert_h("balance_sheet", hb.EXPECTED["balance_sheet"], hb.BS_CODES)
    assert_h("cash_flow", hb.EXPECTED["cash_flow"], hb.CF_CODES)
    tb = sections["trial_balance"]["data"]
    assert tb["closing_debit_total_minor"] == hb.TB["totals"]["dr_minor"]
    assert tb["closing_credit_total_minor"] == hb.TB["totals"]["cr_minor"]
    nonzero = {
        r["code"]: (r["closing_debit_minor"], r["closing_credit_minor"])
        for r in tb["rows"]
        if (r["closing_debit_minor"], r["closing_credit_minor"]) != (0, 0)
    }
    assert nonzero == {r["account"]: (r["dr_minor"], r["cr_minor"]) for r in hb.TB["rows"]}
    assert pack["integrity"]["ok"] is True
    assert [c["code"] for c in pack["integrity"]["checks"]].count("ledger_balanced") == 1
    # every figure of the pack drills: its P&L section's own date range goes to /reports/drill
    data = sections["profit_and_loss"]["data"]
    detail = d8.get(
        FC, "/reports/drill", company_id=d8.mcuk, statement="pl", line="profit_before_tax",
        date_from=data["date_from"], date_to=data["date_to"],
    )  # fmt: skip
    assert (
        detail["kind"] == "components"
        and detail["amount_minor"] == data["lines"][-3]["amount_minor"]
    )
