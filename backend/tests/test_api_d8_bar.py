"""BAR ACCEPTANCE THROUGH HTTP (Day 8: scenario H financial statements H0-H7, scenario F F1).

Everything is read through the Day 8 API with the demo actors of the plan (richard.ashworth, FC:
`reports.read`, `reports.export`). Every expected figure, account, line, date and journal line comes
from the frozen bar YAML at run time (`docs/financial-rules/bar/scenario-{H,E,C,F}.yaml`); this file
holds only the YAML line label -> app line code maps it imports (read-only) from the engine-level
bar test, never a figure.

- H1 trial balance, H2 profit and loss, H3 balance sheet (+ retention note), H4 cash flow, H5 the
  nine figures, H6 ledger agreement (every line drills to accounts and ledger entries): isolated
  H database (`h_world.h_statement_template`, H's statement-date posted set built through the app)
- H6 / H7 in the shared-state stand-ins `h_shared_template` and `h_before_template` (incl. the
  derived trial balance = H closing - E-J1 - H-J5 [- the D1 journals]; E-J1 Proposed, no H-J5,
  October open)
- the CSV exports equal the API and equal H; the run log holds no figures
- F1: scenario F in `/reports/project-profitability` on the shared journey database (24 figures,
  the actual cost and open commitments breakdowns, equal to Day 6's output for every project,
  no journal posted)
"""

import csv
import io
from datetime import date

import api_factories
import bar_journeys
import h_world
import pytest
import test_d8_bar_h as hb
from bar_journeys import C, H, api, call
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select

from app.engines.projects import margin
from app.engines.reporting import projects as projects_report
from app.engines.reporting.integrity import ledger_profit
from app.models import JournalHeader, LedgerEntry

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d6_matched_template = api_factories.d6_matched_template
d7_ledger_template = api_factories.d7_ledger_template
d7_ledger_env = api_factories.d7_ledger_env
h_shared_template = h_world.h_shared_template
h_before_template = h_world.h_before_template
h_statement_template = h_world.h_statement_template

USER = "richard.ashworth"
EXPECTED, INPUTS, TB = hb.EXPECTED, hb.INPUTS, hb.TB
START, END = hb.START.isoformat(), hb.END.isoformat()
PERIOD = {"date_from": START, "date_to": END}
F = bar_journeys.load("F")
F_INPUTS, F_EXPECTED = F["inputs"], F["expected"]
LABEL_UNAUDITED = "Management information — unaudited; VAT, CIS and corporation tax out of scope"


# --- worlds -----------------------------------------------------------------------------------


class World:
    def __init__(self, template, directory):
        self.env = api_factories.open_env(template, directory)
        self.ctx = api_factories.d4_context(self.env)
        self.company = self.ctx["company"]

    def close(self):
        api_factories.close_env(self.env)

    def get(self, path, **params):
        response = call(self.ctx, USER, "GET", path, company_id=self.company, **params)
        assert response.status_code == 200, f"{path}: {response.text}"
        return response.json()

    def journal_count(self) -> tuple[int, int]:
        with self.env.session() as db:
            return (
                db.scalar(select(func.count(JournalHeader.id))),
                db.scalar(select(func.count(LedgerEntry.id))),
            )

    def tb(self, **extra):
        return self.get("/reports/trial-balance", **PERIOD, **extra)

    def pl(self, **extra):
        return self.get("/reports/profit-and-loss", **PERIOD, **extra)

    def bs(self, **extra):
        return self.get("/reports/balance-sheet", as_at=END, **extra)

    def cf(self, **extra):
        return self.get("/reports/cash-flow", **PERIOD, **extra)

    def export(self, kind, **params):
        response = call(
            self.ctx, USER, "GET", f"/reports/{kind}/export",
            company_id=self.company, format="csv", **params,
        )  # fmt: skip
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/csv")
        return list(csv.DictReader(io.StringIO(response.text)))


def _world(template, tmp_path_factory, name):
    world = World(template, tmp_path_factory.mktemp(name))
    yield world
    world.close()


@pytest.fixture(scope="module")
def hw(h_statement_template, tmp_path_factory):
    yield from _world(h_statement_template, tmp_path_factory, "d8_h_statement")


@pytest.fixture(scope="module")
def before(h_before_template, tmp_path_factory):
    yield from _world(h_before_template, tmp_path_factory, "d8_h_before")


@pytest.fixture(scope="module")
def shared(h_shared_template, tmp_path_factory):
    yield from _world(h_shared_template, tmp_path_factory, "d8_h_shared")


def pairs(body) -> list[tuple[str, int]]:
    return [(line["code"], line["amount_minor"]) for line in body["lines"]]


# --- H1: trial balance ------------------------------------------------------------------------


def closing(body) -> dict[str, tuple[int, int]]:
    return {r["code"]: (r["closing_debit_minor"], r["closing_credit_minor"]) for r in body["rows"]}


def test_h1_the_closing_trial_balance_equals_the_yaml_through_http(hw):
    body = hw.tb()
    assert body["company_code"] == H["entity"] and body["currency_code"] == H["functional_currency"]
    assert (body["date_from"], body["date_to"]) == (START, END)
    nonzero = {code: v for code, v in closing(body).items() if v != (0, 0)}
    assert nonzero == {r["account"]: (r["dr_minor"], r["cr_minor"]) for r in TB["rows"]}
    assert [r["code"] for r in body["rows"] if closing(body)[r["code"]] != (0, 0)] == [
        r["account"] for r in TB["rows"]
    ]
    assert len(nonzero) == 29
    assert body["closing_debit_total_minor"] == TB["totals"]["dr_minor"]
    assert body["closing_credit_total_minor"] == TB["totals"]["cr_minor"]
    assert body["closing_debit_total_minor"] == body["closing_credit_total_minor"]
    assert body["integrity"]["ok"] is True and LABEL_UNAUDITED in body["labels"]
    opening = INPUTS["opening_trial_balance"]["totals"]
    assert body["opening_debit_total_minor"] == opening["dr_minor"]
    assert body["opening_credit_total_minor"] == opening["cr_minor"]


@pytest.mark.parametrize("include_zero", [False, True])
def test_h1_the_zero_balance_accounts_are_absent_or_zero_and_the_closing_column_is_day_2s(
    hw, include_zero
):
    body = hw.tb(include_zero=str(include_zero).lower())
    shown = closing(body)
    for code in TB["zero_balance_accounts"]:
        assert shown.get(code, (0, 0)) == (0, 0), code
    if include_zero:
        assert set(TB["zero_balance_accounts"]) <= set(shown)
    day2 = api(
        hw.ctx, USER, "GET", "/trial-balance",
        company_id=hw.company, as_at=END, include_zero=str(include_zero).lower(),
    )  # fmt: skip
    wanted = {r["code"]: (r["debit_minor"], r["credit_minor"]) for r in day2["rows"]}
    assert all(shown[code] == value for code, value in wanted.items())
    assert {c: v for c, v in shown.items() if v != (0, 0)} == {
        c: v for c, v in wanted.items() if v != (0, 0)
    }
    assert body["closing_debit_total_minor"] == day2["total_debit_minor"]
    assert body["closing_credit_total_minor"] == day2["total_credit_minor"]
    assert next(
        c for c in body["integrity"]["checks"] if c["code"] == "trial_balance_matches_ledger"
    )["ok"]


# --- H2: profit and loss ----------------------------------------------------------------------


def test_h2_the_profit_and_loss_equals_the_yaml_through_http(hw):
    body = hw.pl()
    assert pairs(body) == hb.yaml_lines(EXPECTED["profit_and_loss"], hb.PL_CODES)
    assert (body["date_from"], body["date_to"]) == (START, END) and body["as_at"] is None
    assert body["integrity"]["ok"] is True
    assert all(line["comparatives"]["ytd"] == line["amount_minor"] for line in body["lines"])
    assert all(
        line["amount"] == bar_journeys.amount_text(line["amount_minor"]) for line in body["lines"]
    )


def test_h2_every_other_displayed_line_is_zero(hw):
    body = hw.pl(show_zero="true")
    wanted = {code for code, _ in hb.yaml_lines(EXPECTED["profit_and_loss"], hb.PL_CODES)}
    extra = [line for line in body["lines"] if line["code"] not in wanted]
    assert extra and all(line["amount_minor"] == 0 for line in extra)


# --- H3: balance sheet ------------------------------------------------------------------------


def test_h3_the_balance_sheet_equals_the_yaml_through_http(hw):
    body = hw.bs()
    assert pairs(body) == hb.yaml_lines(EXPECTED["balance_sheet"], hb.BS_CODES)
    assert body["as_at"] == END and body["integrity"]["ok"] is True
    line = {x["code"]: x["amount_minor"] for x in body["lines"]}
    assert line["total_assets"] == line["net_assets"] - line["current_liabilities"]
    assert line["net_assets"] == line["total_equity"]
    assert line["total_assets"] == line["non_current_assets"] + line["current_assets"]


def test_h3_the_retention_note_equals_the_yaml_scenario_c_and_day_6s_disclosure(hw):
    body = hw.bs()
    note = body["notes"]["retention_due_after_more_than_one_year_minor"]
    day6 = hw.get("/retention", as_at=END)  # Day 6's retention schedule endpoint
    assert note == hb.yaml_retention_note()
    assert note == C["expected"]["figures"]["release_2_2027_11_22_minor"]
    assert note == day6["due_after_one_year_minor"]
    retentions = next(x for x in body["lines"] if x["code"] == "contract_asset_retentions")
    assert retentions["amount_minor"] == day6["held_minor"]


def test_h3_the_prior_month_end_comparative(hw):
    body = hw.bs(compare="true")
    opening_date = INPUTS["opening_trial_balance"]["date"]
    assert body["comparative_ranges"]["prior_month_end"]["date_to"] == opening_date
    comparative = {x["code"]: x["comparatives"]["prior_month_end"] for x in body["lines"]}
    assert comparative["net_assets"] == comparative["total_equity"]
    prior = hw.get("/reports/balance-sheet", as_at=opening_date)
    assert {x["code"]: x["amount_minor"] for x in prior["lines"]}.items() <= comparative.items()


# --- H4: cash flow ----------------------------------------------------------------------------


def test_h4_the_cash_flow_equals_the_yaml_through_http(hw):
    body = hw.cf()
    assert pairs(body) == hb.yaml_lines(EXPECTED["cash_flow"], hb.CF_CODES)
    assert body["integrity"]["ok"] is True


def test_h4_the_identity_holds_with_no_unclassified_movement(hw):
    body = hw.cf(show_zero="true")
    line = {x["code"]: x["amount_minor"] for x in body["lines"]}
    assert line.get("unclassified_movement", 0) == 0
    assert line["cash_opening"] + line["net_increase_cash"] == line["cash_closing"]
    assert (
        line["cash_closing"]
        == {x["code"]: x["amount_minor"] for x in hw.bs()["lines"]}["cash_at_bank"]
    )
    assert next(c for c in body["integrity"]["checks"] if c["code"] == "cash_reconciled")["ok"]


# --- H5: the figures --------------------------------------------------------------------------


def test_h5_the_nine_figures_are_read_from_the_statement_responses(hw):
    pl, bs, cf = (
        {x["code"]: x["amount_minor"] for x in s["lines"]} for s in (hw.pl(), hw.bs(), hw.cf())
    )
    trial = hw.tb()
    sources = {
        "Closing TB total Dr = Cr": [
            trial["closing_debit_total_minor"],
            trial["closing_credit_total_minor"],
        ],
        "Revenue": [pl["acct_4000"]],
        "Gross profit": [pl["gross_profit"]],
        "Operating profit": [pl["operating_profit"]],
        "Profit for the period": [pl["profit_for_period"], bs["profit_for_period"]],
        "Total assets": [bs["total_assets"]],
        "Net assets = total equity": [bs["net_assets"], bs["total_equity"]],
        "Cash at 31 Oct": [cf["cash_closing"], bs["cash_at_bank"]],
        "Net increase in cash": [cf["net_increase_cash"]],
    }
    numeric = [f for f in hb.FIGURES if f["minor"] is not None]
    assert len(numeric) == len(sources) == 9
    for figure in numeric:
        assert sources[figure["figure"]] == [figure["minor"]] * len(sources[figure["figure"]]), (
            figure["figure"]
        )


# --- H6: ledger agreement through the drill endpoint ------------------------------------------


def drill_params(statement: str, body: dict, line_code: str) -> dict:
    if statement == "bs":
        return {"statement": "bs", "line": line_code, "as_at": body["as_at"]}
    return {
        "statement": statement,
        "line": line_code,
        "date_from": body["date_from"],
        "date_to": body["date_to"],
    }


def assert_drill_sums(world, statement: str, body: dict, column: str) -> int:
    """For every line: the drill equals the figure; accounts add up to the line; components add up
    to the subtotal; each account's ledger entries add up to the account amount."""
    totals = {x["code"]: x["amount_minor"] for x in body["lines"]}
    if column != "amount":
        totals = {x["code"]: x["comparatives"][column] for x in body["lines"]}
    checked = 0
    for line in body["lines"]:
        want_entries = column == "amount"
        extra = {"include_entries": "true"} if want_entries else {}
        detail = world.get(
            "/reports/drill", column=column, **drill_params(statement, body, line["code"]), **extra
        )
        where = f"{statement}:{line['code']}:{column}"
        assert detail["amount_minor"] == totals[line["code"]], where
        if line["drillable"]:
            assert line["drill"] == {
                "statement": statement,
                "line_code": line["code"],
                "date_from": body["date_from"],
                "date_to": body["date_to"],
            }, where
        if detail["kind"] == "components":
            assert sum(c["amount_minor"] for c in detail["components"]) == totals[line["code"]], (
                where
            )
            assert all(c["amount_minor"] == totals[c["code"]] for c in detail["components"]) or (
                column != "amount"
            ), where
        elif detail["kind"] == "accounts":
            assert sum(a["amount_minor"] for a in detail["accounts"]) == totals[line["code"]], where
            for account in detail["accounts"]:
                if account["opening_minor"] is not None and account["date_from"] is not None:
                    assert (
                        account["closing_minor"] - account["opening_minor"]
                        == (account["movement_minor"])
                    ), where
                if not want_entries:
                    continue
                entries = account["entries"]
                net = sum(e["net_debit_minor"] for e in entries)
                assert net == account["entries_total_net_debit_minor"], where
                assert account["sign"] * net == account["amount_minor"], (
                    f"{where} {account['code']}"
                )
                for entry in entries:
                    assert entry["journal_link"] == f"/gl/journals/{entry['journal_id']}"
                    assert entry["net_debit_minor"] == entry["debit_minor"] - entry["credit_minor"]
        else:
            assert line["code"] == "tax" and totals[line["code"]] == 0, where
        checked += 1
    return checked


def assert_ledger_agreement(world) -> None:
    """H6: Σ drill = line for every line; Σ entries = account amount; subtotal = Σ components;
    profit equal across the three statements and the ledger; every integrity block ok."""
    bodies = {
        "pl": world.pl(show_zero="true"),
        "bs": world.bs(compare="true", show_zero="true"),
        "cf": world.cf(show_zero="true"),
    }
    total = 0
    for statement, body in bodies.items():
        assert body["integrity"]["ok"] is True, (statement, body["integrity"])
        total += assert_drill_sums(world, statement, body, "amount")
        comparative = "prior_month_end" if statement == "bs" else "ytd"
        total += assert_drill_sums(world, statement, body, comparative)
    assert total > 100
    profit = {
        statement: {x["code"]: x["amount_minor"] for x in body["lines"]}["profit_for_period"]
        for statement, body in bodies.items()
    }
    assert profit["pl"] == profit["bs"] == profit["cf"]
    assert bodies["cf"]["lines"][0]["code"] == "profit_for_period"
    assert bodies["cf"]["lines"][0]["amount_minor"] == profit["pl"]
    with world.env.session() as db:
        ledger = ledger_profit(db, world.company, hb.START, hb.END)
    assert profit["pl"] == ledger


def test_h6_every_line_drills_to_accounts_and_ledger_entries_in_the_isolated_db(hw):
    assert_ledger_agreement(hw)


def test_h6_subtotals_equal_the_sum_of_their_components(hw):
    shown = {
        "pl": hw.pl(show_zero="true"),
        "bs": hw.bs(show_zero="true"),
        "cf": hw.cf(show_zero="true"),
    }
    for statement, body in shown.items():
        amounts = {x["code"]: x["amount_minor"] for x in body["lines"]}
        subtotals = [x for x in body["lines"] if x["line_type"] == "subtotal"]
        assert subtotals, statement
        for line in subtotals:
            detail = hw.get("/reports/drill", **drill_params(statement, body, line["code"]))
            assert detail["kind"] == "components", (statement, line["code"])
            assert sum(amounts[c["code"]] for c in detail["components"]) == line["amount_minor"]


def test_h6_an_entry_drills_to_its_journal_and_source_document(hw):
    mapping = h_world.journal_map(hw.ctx)
    spec = h_world.H_JOURNALS["SC-J1"]
    debit = next(x for x in spec["lines"] if x["side"] == "Dr")
    credit = next(x for x in spec["lines"] if x["side"] == "Cr")
    detail = hw.get(
        "/reports/drill", statement="pl", line="acct_5200", include_entries="true", **PERIOD
    )
    account = detail["accounts"][0]
    assert account["code"] == debit["account"]
    entry = next(e for e in account["entries"] if e["journal_id"] == mapping["SC-J1"])
    assert entry["project_code"] == debit["dimensions"]["project"]
    assert entry["debit_minor"] == debit["functional_amount_minor"]
    document = entry["source_document"]
    assert document["type"] == "supplier_invoice"
    assert document["number"] == credit["dimensions"]["invoice"]
    assert document["link"] == f"/ap/invoices/{document['id']}"
    # the links lead to the journal (Day 2) and the document (Day 3)
    journal = api(hw.ctx, USER, "GET", f"/journals/{entry['journal_id']}")
    assert journal["journal_number"] == entry["journal_number"]
    invoice = api(hw.ctx, USER, "GET", f"/supplier-invoices/{document['id']}")
    assert invoice["supplier_invoice_number"] == document["number"]
    # one account only, by id
    one = hw.get(
        "/reports/drill",
        statement="pl",
        line="acct_5200",
        account_id=account["account_id"],
        **PERIOD,
    )
    assert one["accounts"][0]["entries"] and one["amount_minor"] == detail["amount_minor"]
    other = call(
        hw.ctx,
        USER,
        "GET",
        "/reports/drill",
        company_id=hw.company,
        statement="pl",
        line="acct_5200",
        account_id=1,
        **PERIOD,
    )
    assert other.status_code == 404


def test_h6_the_revaluation_of_cash_drills_to_the_fx_revaluation_entries(hw):
    mapping = h_world.journal_map(hw.ctx)
    detail = hw.get(
        "/reports/drill", statement="cf", line="fx_effect_cash", include_entries="true", **PERIOD
    )
    assert [a["source"] for a in detail["accounts"]] == ["fx_revaluation"]
    assert {e["journal_id"] for e in detail["accounts"][0]["entries"]} == {mapping["E-J1"]}


def test_h6_the_statements_agree_with_the_ledger_in_the_shared_stand_in(shared):
    assert_ledger_agreement(shared)


# --- H7: shared e2e database timing -----------------------------------------------------------


def net_debit_by_account(world) -> dict[str, int]:
    tb = api(
        world.ctx,
        USER,
        "GET",
        "/trial-balance",
        company_id=world.company,
        as_at=END,
        include_zero="true",
    )
    return {r["code"]: r["debit_minor"] - r["credit_minor"] for r in tb["rows"]}


def assert_tb_equals(world, derived: dict[str, int]) -> None:
    actual = net_debit_by_account(world)
    for code in set(actual) | set(derived):
        assert actual.get(code, 0) == derived.get(code, 0), code


def test_h7_before_attempt_1_tb_is_h_closing_minus_e_j1_and_h_j5(before):
    assert_tb_equals(before, hb.derived_tb("E-J1", "H-J5"))
    assert_ledger_agreement(before)


def test_h7_the_shared_stand_in_is_h_closing_minus_e_j1_h_j5_and_the_d1_journals(shared):
    d1 = ["SC-J1", *h_world.H_JOURNAL_TYPES]
    derived = hb.derived_tb("E-J1", "H-J5", *d1)
    assert_tb_equals(shared, derived)
    # the reporting API shows the same ledger: its closing TB equals the derived one
    body = shared.tb(include_zero="true")
    got = {r["code"]: r["closing_debit_minor"] - r["closing_credit_minor"] for r in body["rows"]}
    assert all(got.get(code, 0) == amount for code, amount in derived.items())


@pytest.mark.parametrize("world_name", ["shared", "before"])
def test_h7_timing_e_j1_proposed_no_h_j5_october_open(world_name, request):
    world = request.getfixturevalue(world_name)
    with world.env.session() as db:
        revaluation = db.scalars(
            select(JournalHeader).where(JournalHeader.source == "fx_revaluation")
        ).all()
        assert len(revaluation) == 1 and revaluation[0].status == "pending_approval"
        assert not db.scalars(
            select(JournalHeader).where(JournalHeader.source == "suspense_clearance")
        ).all()
    periods = api(world.ctx, USER, "GET", "/financial-periods", company_id=world.company)
    october = next(p for p in periods if p["start_date"] <= START <= p["end_date"])
    assert october["status"] == "open"
    later_open = [
        p for p in periods if p["start_date"] > october["end_date"] and p["status"] == "open"
    ]
    assert [p["name"] for p in later_open] == ["Nov 2026"]  # no period beyond the next is open
    # E-J1 is Proposed: none of its figures is in the ledger yet
    e_j1 = h_world.spec_of("E-J1")
    revalued = next(line["account"] for line in e_j1["lines"] if line["side"] == "Cr")
    assert net_debit_by_account(world)[revalued] == 0


# --- exports: CSV = API = H -------------------------------------------------------------------


def test_the_csv_exports_equal_the_api_and_equal_h(hw):
    for kind, screen, params, codes, rows_yaml in [
        ("profit-and-loss", hw.pl, PERIOD, hb.PL_CODES, EXPECTED["profit_and_loss"]),
        ("balance-sheet", hw.bs, {"as_at": END}, hb.BS_CODES, EXPECTED["balance_sheet"]),
        ("cash-flow", hw.cf, PERIOD, hb.CF_CODES, EXPECTED["cash_flow"]),
    ]:
        rows = hw.export(kind, **params)
        from_csv = [(r["line_code"], int(r["amount_minor"])) for r in rows]
        assert from_csv == pairs(screen()), kind
        assert from_csv == hb.yaml_lines(rows_yaml, codes), kind
        assert [r["amount"] for r in rows] == [
            bar_journeys.amount_text(amount) for _, amount in from_csv
        ], kind
        assert {r["company"] for r in rows} == {H["entity"]}
    # the trial balance: every closing row, the YAML rows and the totals
    rows = hw.export("trial-balance", **PERIOD)
    api_rows = closing(hw.tb())
    csv_rows = {
        r["account_code"]: (int(r["closing_debit_minor"]), int(r["closing_credit_minor"]))
        for r in rows
        if r["account_code"] != "TOTAL"
    }
    assert csv_rows == api_rows
    assert {c: v for c, v in csv_rows.items() if v != (0, 0)} == {
        r["account"]: (r["dr_minor"], r["cr_minor"]) for r in TB["rows"]
    }
    total = next(r for r in rows if r["account_code"] == "TOTAL")
    assert int(total["closing_debit_minor"]) == TB["totals"]["dr_minor"]
    assert int(total["closing_credit_minor"]) == TB["totals"]["cr_minor"]


def test_each_export_is_one_report_run_with_no_figures(hw):
    before = hw.get("/exports")["total"]
    hw.export("profit-and-loss", **PERIOD)
    hw.export("balance-sheet", as_at=END)
    runs = hw.get("/exports")
    assert runs["total"] == before + 2
    assert [r["kind"] for r in runs["items"][:2]] == ["balance-sheet", "profit-and-loss"]
    assert all(r["format"] == "csv" and r["ledger_fingerprint"] for r in runs["items"][:2])
    for run in runs["items"]:
        assert all("amount" not in key and "minor" not in key for key in run["parameters"])


# --- F1: project profitability ----------------------------------------------------------------


class FWorld(World):
    def __init__(self, env):
        self.env = env
        self.ctx = api_factories.d4_context(env)
        self.company = self.ctx["company"]


@pytest.fixture
def fw(d7_ledger_env):
    return FWorld(d7_ledger_env)


def f_row(body: dict) -> dict:
    return next(r for r in body["items"] if r["project_code"] == F_INPUTS["project"]["code"])


def test_f1_all_24_figures_and_the_breakdowns_through_http(fw):
    before = fw.journal_count()
    body = fw.get("/reports/project-profitability", as_at=F_INPUTS["reporting_date"])
    assert fw.journal_count() == before  # the report posts no journal
    assert F_EXPECTED["journals"] == []
    assert body["as_at"] == F_INPUTS["reporting_date"] and body["company_code"] == F["entity"]
    row = f_row(body)
    expected = F_EXPECTED["figures"]
    assert len(expected) == 24
    for key, value in expected.items():
        assert row["figures"][key] == value, key
        assert type(row["figures"][key]) is type(value), key
    assert row["reasons"] == {}
    breakdown = F_INPUTS["actual_cost_breakdown"]
    assert len(breakdown) == 4
    for key, value in breakdown.items():
        assert row["actual_cost_breakdown"][key.removesuffix("_minor")] == value, key
    assert sum(row["actual_cost_breakdown"].values()) == F_INPUTS["actual_cost_to_date_minor"]
    commitments = F_INPUTS["open_commitments_breakdown"]
    assert len(commitments) == 2
    for key, value in commitments.items():
        assert row["open_commitments_breakdown"][key.removesuffix("_minor")] == value, key
    assert sum(row["open_commitments_breakdown"].values()) == F_INPUTS["open_commitments_minor"]
    assert row["contract_value_minor"] == expected["contract_value_minor"]
    assert row["actual_cost_to_date_minor"] == expected["actual_cost_to_date_minor"]
    assert row["overrun_flag"] is expected["overrun_flag"]
    assert row["link"] == f"/projects/{row['project_id']}"
    # honesty: illustrative WIP, take-on shown separately and not posted, ledger tie-out
    assert row["wip"]["illustrative"] is True and row["wip"]["posted"] is False
    assert "illustrative" in row["wip"]["label"].lower() and "not posted" in row["wip"]["label"]
    assert row["take_on"]["label"] == "pre-ledger take-on — not posted to this ledger"
    assert row["tie_out"]["agrees"] is True
    assert row["tie_out"]["actual_cost_equals_ledger_plus_take_on"] is True
    assert body["tie_out_agrees"] is True
    assert LABEL_UNAUDITED in body["honesty"]


def test_f1_the_report_row_equals_day_6s_output_for_every_project(fw):
    body = fw.get("/reports/project-profitability", as_at=F_INPUTS["reporting_date"])
    as_at = date.fromisoformat(F_INPUTS["reporting_date"])
    with fw.env.session() as db:
        engine = projects_report.generate_project_profitability(db, fw.company, as_at)
        day6 = margin.portfolio(db, fw.company, as_at)
        summaries = {
            item["project_id"]: margin.project_finance_summary(db, item["project_id"], as_at)
            for item in day6["items"]
        }
    assert body["items"] == jsonable_encoder(engine["items"])
    assert [r["project_id"] for r in body["items"]] == [i["project_id"] for i in day6["items"]]
    assert len(body["items"]) == day6["total"] >= 1
    for row, item in zip(body["items"], day6["items"], strict=True):
        for key, value in jsonable_encoder(item).items():
            assert row[key] == value, (item["project_code"], key)
        summary = summaries[item["project_id"]]
        assert row["figures"] == summary["figures"], item["project_code"]
        assert row["actual_cost_breakdown"] == summary["actual_cost_breakdown"]
        assert row["open_commitments_breakdown"] == summary["open_commitments_breakdown"]


def csv_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def test_f1_the_csv_export_equals_the_api_and_the_yaml(fw):
    as_at = F_INPUTS["reporting_date"]
    rows = fw.export("project-profitability", as_at=as_at)
    row = next(r for r in rows if r["project_code"] == F_INPUTS["project"]["code"])
    for key, value in F_EXPECTED["figures"].items():
        assert row[key] == csv_cell(value), key
    api_row = f_row(fw.get("/reports/project-profitability", as_at=as_at))
    assert row["tie_out_agrees"] == "true" and api_row["tie_out"]["agrees"] is True
    assert row["posted_actual_cost_minor"] == str(api_row["tie_out"]["posted_actual_cost_minor"])


def test_f1_a_project_manager_reads_the_same_rows_but_cannot_export(fw):
    as_at = F_INPUTS["reporting_date"]
    pm = call(
        fw.ctx,
        "michael.brennan",
        "GET",
        "/reports/project-profitability",
        company_id=fw.company,
        as_at=as_at,
    )
    assert pm.status_code == 200
    figures = f_row(pm.json())["figures"]
    assert {key: figures[key] for key in F_EXPECTED["figures"]} == F_EXPECTED["figures"]
    assert pm.json()["allowed_actions"] == []
    refused = call(
        fw.ctx,
        "michael.brennan",
        "GET",
        "/reports/project-profitability/export",
        company_id=fw.company,
        format="csv",
        as_at=as_at,
    )
    assert refused.status_code == 403
