"""BAR ACCEPTANCE (Day 8, scenario H: financial statements, rows H0-H7), engine level.

The isolated H world (`h_world.h_statement_template`: H's statement-date posted set reproduced
through the app's routes) is read through the Day 8 statements engine. Every expected figure,
account, line, date and journal line comes from the frozen bar YAML at run time
(docs/financial-rules/bar/scenario-{H,E,C}.yaml and the files `journals_from_other_scenarios`
names); this file holds only the YAML line label -> app line code maps (plan "YAML line -> app line
code"), never a figure.

- H0 posted set (25 MCUK journals with an October 2026 GL date, each line equal to its YAML) and
  the opening balances
- H1 trial balance, H2 profit and loss, H3 balance sheet (+ retention note), H4 cash flow,
  H5 the nine figures read from the statements
- H6 ledger agreement (isolated H DB and the shared-DB stand-in `h_shared_template`)
- H7 shared-DB timing: E-J1 Proposed, no H-J5, October open, statements agree with the ledger, and
  (`h_before_template` and `h_shared_template`) TB = H closing TB - E-J1 - H-J5 [- D1 journals].
"""

import re
from datetime import date

import api_factories
import h_world
import pytest
from bar_journeys import C, H, api
from sqlalchemy import select

from app.engines.ledger import queries
from app.engines.projects.retention import retention_schedule_for_company
from app.engines.reporting import drill
from app.engines.reporting.cash_flow import generate_cash_flow
from app.engines.reporting.integrity import ledger_profit
from app.engines.reporting.statements import (
    generate_balance_sheet,
    generate_profit_and_loss,
    generate_trial_balance_columns,
)
from app.models import BankAccount, ChartOfAccount, JournalHeader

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

EXPECTED = H["expected"]
INPUTS = H["inputs"]
PERIOD = INPUTS["period"]
START, END = date.fromisoformat(PERIOD["start"]), date.fromisoformat(PERIOD["end"])
TB = EXPECTED["closing_trial_balance"]
FIGURES = EXPECTED["figures"]
COMPANY = H["entity"]
APPROVER = "richard.ashworth"

# --- YAML line label (the text before any workings in brackets) -> app line code --------------

PL_CODES = {
    "Contract revenue": "acct_4000",
    "Direct materials": "acct_5100",
    "Subcontractor costs": "acct_5200",
    "Gross profit": "gross_profit",
    "Payroll costs": "payroll_costs",
    "Utilities": "acct_6300",
    "Bank charges": "acct_6500",
    "Insurance": "acct_6700",
    "Depreciation": "acct_6800",
    "Operating profit": "operating_profit",
    "Realised FX gain": "acct_7100",
    "Unrealised FX gain": "acct_7200",
    "Profit before tax": "profit_before_tax",
    "Tax": "tax",
    "Profit for the period": "profit_for_period",
}
BS_CODES = {
    "Plant and equipment, net": "ppe_net",
    "Non-current assets": "non_current_assets",
    "Trade debtors": "trade_debtors",
    "Contract asset - retentions": "contract_asset_retentions",
    "Contract asset - unbilled work": "contract_asset_unbilled",
    "Employee loans": "employee_loans",
    "Prepayments": "prepayments",
    "Cash at bank": "cash_at_bank",
    "Current assets": "current_assets",
    "Total assets": "total_assets",
    "Trade creditors": "trade_creditors",
    "Accruals": "accruals",
    "PAYE and NIC payable": "paye_nic_payable",
    "Pension contributions payable": "pension_payable",
    "Current liabilities": "current_liabilities",
    "Net assets": "net_assets",
    "Share capital": "share_capital",
    "Retained earnings brought forward": "retained_earnings_bf",
    "Profit for the period": "profit_for_period",
    "Total equity": "total_equity",
}
CF_CODES = {
    "Profit for the period": "profit_for_period",
    "Add back depreciation": "addback_depreciation",
    "Less unrealised FX gain on cash": "less_unrealised_fx_cash",
    "Increase in trade debtors": "wc_trade_debtors",
    "Increase in contract asset - retentions": "wc_retentions",
    "Increase in contract asset": "wc_contract_asset",
    "Decrease in employee loans": "wc_employee_loans",
    "Decrease in prepayments": "wc_prepayments",
    "Decrease in deposits and other receivables": "wc_deposits",
    "Increase in trade creditors": "wc_trade_creditors",
    "Increase in accruals": "wc_accruals",
    "Increase in payroll liabilities": "wc_payroll_liabilities",
    "Net cash from operating activities": "net_cash_operating",
    "Investing activities": "investing",
    "Financing activities": "financing",
    "Net increase in cash before FX": "net_increase_before_fx",
    "Effect of exchange rate changes on cash": "fx_effect_cash",
    "Net increase in cash": "net_increase_cash",
    "Cash at 1 Oct 2026": "cash_opening",
    "Cash at 31 Oct 2026": "cash_closing",
}


def label_key(label: str) -> str:
    return label.split(" (")[0].replace("–", "-")


def yaml_lines(rows: list[dict], codes: dict[str, str]) -> list[tuple[str, int]]:
    """The YAML statement as (app code, amount) in YAML order; fails if a line has no code."""
    out = []
    for row in rows:
        key = label_key(row["line"])
        assert key in codes, f"YAML line {row['line']!r} has no app code"
        out.append((codes[key], row["amount_minor"]))
    return out


def test_every_yaml_line_has_a_code_and_every_code_has_a_yaml_line():
    for rows, codes in (
        (EXPECTED["profit_and_loss"], PL_CODES),
        (EXPECTED["balance_sheet"], BS_CODES),
        (EXPECTED["cash_flow"], CF_CODES),
    ):
        keys = [label_key(row["line"]) for row in rows]
        assert len(keys) == len(set(keys)), "a statement has two lines with one label key"
        assert set(keys) == set(codes), set(keys) ^ set(codes)
        yaml_lines(rows, codes)


def test_the_yaml_has_the_line_counts_the_plan_asserts():
    assert len(TB["rows"]) == 29
    assert len(EXPECTED["profit_and_loss"]) == 15
    assert len(EXPECTED["balance_sheet"]) == 20
    assert len(EXPECTED["cash_flow"]) == 20
    assert len([f for f in FIGURES if f["minor"] is not None]) == 9


# --- worlds -----------------------------------------------------------------------------------


class World:
    def __init__(self, template, directory):
        self.env = api_factories.open_env(template, directory)
        self.ctx = api_factories.d4_context(self.env)
        self.company = self.ctx["company"]
        self.db = self.env.session()

    def close(self):
        self.db.close()
        api_factories.close_env(self.env)


@pytest.fixture(scope="module")
def hw(h_statement_template, tmp_path_factory):
    world = World(h_statement_template, tmp_path_factory.mktemp("h_statement_env"))
    world.mapping = h_world.journal_map(world.ctx)
    yield world
    world.close()


@pytest.fixture(scope="module")
def before(h_before_template, tmp_path_factory):
    world = World(h_before_template, tmp_path_factory.mktemp("h_before_env"))
    yield world
    world.close()


@pytest.fixture(scope="module")
def shared(h_shared_template, tmp_path_factory):
    world = World(h_shared_template, tmp_path_factory.mktemp("h_shared_env"))
    yield world
    world.close()


def pl(world, **kwargs):
    return generate_profit_and_loss(world.db, world.company, START, END, **kwargs)


def bs(world, **kwargs):
    return generate_balance_sheet(world.db, world.company, END, **kwargs)


def cf(world, **kwargs):
    return generate_cash_flow(world.db, world.company, START, END, **kwargs)


# --- H0: the posted set -----------------------------------------------------------------------


def bank_gl_codes(world) -> set[str]:
    """GL codes of the company's bank accounts (Day 4 stamps a matched bank line with its bank
    transaction id; the YAML dimensions do not carry it)."""
    return set(
        world.db.scalars(
            select(ChartOfAccount.code)
            .join(BankAccount, BankAccount.gl_account_id == ChartOfAccount.id)
            .where(BankAccount.company_id == world.company)
        )
    )


# Day 4 stamps the bank transaction id on the bank-GL line of a manual journal it matched; the YAML
# dimensions of these journals do not carry it. This is the ONLY tolerated bank_ref difference
# (plus H-J5, Phase B adjustment 5: both lines carry the cleared item's bank transaction id).
BANK_REF_TOLERATED = {"L1", "L2", "L3", "L8", "L9"}

# YAML dimension -> where the app records it (all asserted below):
#   project                  -> line project code
#   customer/supplier/contractor -> line counterparty type and code
#   invoice                  -> line reference (the document number)
#   bank_ref                 -> line bank_ref
#   bank_account (K-J2)      -> the source receipt's bank account (journal source document)
#   source_item (E-J1)       -> line reference: the EUR bank account code (item E1) or the
#                               revalued document's number (E2, E3). The item label E1/E2/E3
#                               itself has no home in the app (listed in the round result).
PARTY_TYPES = {"customer": "customer", "supplier": "supplier", "contractor": "contractor"}


def source_item_reference(spec: dict, want: dict) -> str:
    """The reference the app holds for a YAML `source_item` line."""
    item = want["dimensions"]["source_item"]
    if want["dimensions"].get("invoice"):
        return want["dimensions"]["invoice"]
    same = [
        line["dimensions"]["invoice"]
        for line in spec["lines"]
        if line["dimensions"].get("source_item") == item and line["dimensions"].get("invoice")
    ]
    if same:
        return same[0]
    # item E1 is the EUR bank account: "E1 <account code>" names it, a bare "E1" shares it
    named = next(
        line["dimensions"]["source_item"]
        for line in spec["lines"]
        if line["dimensions"].get("source_item", "").startswith(item.split(" ")[0] + " ")
    )
    return named.split(" ", 1)[1]


def assert_lines_equal(world, journal: dict, spec: dict) -> None:
    label = spec["id"]
    assert journal["gl_date"] == spec["gl_date"], label
    # H's statement-date state: every journal is Posted (E's own file says Proposed: H approves it)
    assert journal["status"] == "posted", label
    assert spec["status"].lower() in ("posted", "proposed"), label
    assert journal["total_debit_minor"] == spec["totals"]["dr_functional_minor"], label
    assert journal["total_credit_minor"] == spec["totals"]["cr_functional_minor"], label
    assert journal["imbalance_minor"] == 0, label
    assert len(journal["lines"]) == len(spec["lines"]), label
    bank_codes = bank_gl_codes(world)
    for got, want in zip(
        sorted(journal["lines"], key=lambda ln: ln["line_number"]), spec["lines"], strict=True
    ):
        where = f"{label} line {want['line']}"
        dims = want["dimensions"]
        assert got["account"]["code"] == want["account"], where
        assert got["side"] == want["side"], where
        assert got["currency_code"] == want["txn_currency"], where
        assert got["transaction_amount_minor"] == want["txn_amount_minor"], where
        assert got["exchange_rate"] == want["rate"], where
        assert got["functional_amount_minor"] == want["functional_amount_minor"], where
        assert (got["project"] or {}).get("code") == dims.get("project"), where
        for key, party_type in PARTY_TYPES.items():
            if key in dims:
                assert got["counterparty_type"] == party_type, where
                assert got["counterparty_code"] == dims[key], where
        if "invoice" in dims:
            assert got["reference"] == dims["invoice"], where
        if "source_item" in dims:
            assert got["reference"] == source_item_reference(spec, want), where
        if "bank_account" in dims:
            receipt = journal["source_document"]
            assert receipt and receipt["type"] == "customer_receipt", where
            detail = api(world.ctx, APPROVER, "GET", f"/customer-receipts/{receipt['id']}")
            assert detail["bank_account_code"] == dims["bank_account"], where
            assert got["reference"] == receipt["number"], where
        if "bank_ref" in dims:
            assert got["bank_ref"] == dims["bank_ref"], where
        elif spec["id"] == "H-J5":
            assert got["bank_ref"] is not None and got["bank_ref"] in spec["description"], where
        elif spec["id"] in BANK_REF_TOLERATED and got["account"]["code"] in bank_codes:
            # the Day 4 match, when the item was matched (L9 is in transit: none)
            assert got["bank_ref"] is None or got["bank_ref"].startswith("BT-"), where
        else:
            assert got["bank_ref"] is None, where


def test_h0_the_posted_set_is_exactly_the_statement_date_set(hw):
    posted = h_world.october_journals(hw.ctx)
    expected_ids = [*h_world.BEFORE_ATTEMPT_1, "E-J1", "H-J5"]
    assert len(expected_ids) == 25 == len(posted)
    by_id = {journal["id"]: journal for journal in posted}
    assert set(hw.mapping.values()) == set(by_id), "a journal is not in the YAML set"
    assert sorted(hw.mapping) == sorted(expected_ids)
    # the between-attempts steps are the ones the YAML names
    assert len(h_world.BETWEEN_ATTEMPTS) == 2
    for bar_id, app_id in hw.mapping.items():
        spec = h_world.spec_of(bar_id)
        assert_lines_equal(hw, by_id[app_id], spec)
        journal = by_id[app_id]
        assert journal["prepared_by"]["id"] != journal["approved_by"]["id"], bar_id


def test_h0_h_j5_is_the_known_difference_of_phase_b_adjustment_5(hw):
    journal = api(hw.ctx, APPROVER, "GET", f"/journals/{hw.mapping['H-J5']}")
    spec = h_world.H_JOURNALS["H-J5"]
    assert journal["source"] == "suspense_clearance"
    for got, want in zip(journal["lines"], spec["lines"], strict=True):
        assert want["dimensions"] == {}
        # recorded difference: both lines carry the bank transaction id (named in the YAML text)
        assert got["bank_ref"] is not None and got["bank_ref"] in spec["description"]
        assert got["account"]["code"] == want["account"] and got["side"] == want["side"]
        assert got["transaction_amount_minor"] == want["txn_amount_minor"]
    assert journal["prepared_by"]["id"] != journal["approved_by"]["id"]


def test_h0_e_j1_was_approved_by_a_different_user_than_the_preparer(hw):
    journal = api(hw.ctx, APPROVER, "GET", f"/journals/{hw.mapping['E-J1']}")
    assert journal["source"] == "fx_revaluation" and journal["status"] == "posted"
    assert journal["prepared_by"]["id"] != journal["approved_by"]["id"]


def test_h0_sc_j1_is_a_day_3_invoice_entered_and_approved_by_two_users(hw):
    journal = api(hw.ctx, APPROVER, "GET", f"/journals/{hw.mapping['SC-J1']}")
    spec = h_world.H_JOURNALS["SC-J1"]
    credit = next(line for line in spec["lines"] if line["side"] == "Cr")
    assert journal["source"] == "ap_invoice"
    assert journal["source_document"]["type"] == "supplier_invoice"
    assert journal["source_document"]["number"] == credit["dimensions"]["invoice"]
    assert journal["prepared_by"]["id"] != journal["approved_by"]["id"]


def test_h0_the_opening_balances_equal_the_yaml(hw):
    opening = INPUTS["opening_trial_balance"]
    tb = api(
        hw.ctx, APPROVER, "GET", "/trial-balance", company_id=hw.company, as_at=opening["date"]
    )
    got = {r["code"]: (r["debit_minor"], r["credit_minor"]) for r in tb["rows"]}
    want = {r["account"]: (r["dr_minor"], r["cr_minor"]) for r in opening["rows"]}
    assert got == want
    assert tb["total_debit_minor"] == opening["totals"]["dr_minor"]
    assert tb["total_credit_minor"] == opening["totals"]["cr_minor"]
    assert tb["is_balanced"]


def test_h0_october_is_not_closed(hw):
    periods = api(hw.ctx, APPROVER, "GET", "/financial-periods", company_id=hw.company)
    october = next(p for p in periods if p["start_date"] <= PERIOD["start"] <= p["end_date"])
    assert october["status"] == "open"
    assert october["start_date"] == PERIOD["start"] and october["end_date"] == PERIOD["end"]


# --- H1: trial balance ------------------------------------------------------------------------


def tb_rows(result) -> dict[str, tuple[int, int]]:
    return {r.code: (r.closing_debit_minor, r.closing_credit_minor) for r in result.rows}


def test_h1_the_closing_trial_balance_equals_the_yaml(hw):
    result = generate_trial_balance_columns(hw.db, hw.company, START, END)
    assert result.company_code == COMPANY and result.currency_code == H["functional_currency"]
    nonzero = {code: v for code, v in tb_rows(result).items() if v != (0, 0)}
    want = {r["account"]: (r["dr_minor"], r["cr_minor"]) for r in TB["rows"]}
    assert nonzero == want
    assert [r.code for r in result.rows if tb_rows(result)[r.code] != (0, 0)] == [
        r["account"] for r in TB["rows"]
    ]
    assert result.closing_debit_total_minor == TB["totals"]["dr_minor"]
    assert result.closing_credit_total_minor == TB["totals"]["cr_minor"]
    assert result.integrity.ok, result.integrity


@pytest.mark.parametrize("include_zero", [False, True])
def test_h1_zero_balance_accounts_are_absent_or_zero(hw, include_zero):
    result = generate_trial_balance_columns(
        hw.db, hw.company, START, END, include_zero=include_zero
    )
    shown = tb_rows(result)
    for code in TB["zero_balance_accounts"]:
        assert shown.get(code, (0, 0)) == (0, 0), code
    if include_zero:
        assert set(TB["zero_balance_accounts"]) <= set(shown)
        assert len(shown) == len(queries.trial_balance(hw.db, hw.company, END, True).rows)


@pytest.mark.parametrize("include_zero", [False, True])
def test_h1_the_closing_column_equals_the_day_2_trial_balance(hw, include_zero):
    result = generate_trial_balance_columns(
        hw.db, hw.company, START, END, include_zero=include_zero
    )
    day2 = queries.trial_balance(hw.db, hw.company, END, include_zero)
    day2_rows = {r.code: (r.debit_minor, r.credit_minor) for r in day2.rows}
    shown = tb_rows(result)
    assert all(shown[code] == value for code, value in day2_rows.items())
    assert {c: v for c, v in shown.items() if v != (0, 0)} == {
        c: v for c, v in day2_rows.items() if v != (0, 0)
    }
    assert result.closing_debit_total_minor == day2.total_debit_minor
    assert result.closing_credit_total_minor == day2.total_credit_minor
    assert result.integrity.check("trial_balance_matches_ledger").ok


def test_h1_opening_period_and_closing_columns_roll_forward(hw):
    result = generate_trial_balance_columns(hw.db, hw.company, START, END, include_zero=True)
    opening = INPUTS["opening_trial_balance"]
    assert result.opening_debit_total_minor == opening["totals"]["dr_minor"]
    assert result.opening_credit_total_minor == opening["totals"]["cr_minor"]
    assert result.period_debit_total_minor == result.period_credit_total_minor
    for row in result.rows:
        opening_net = row.opening_debit_minor - row.opening_credit_minor
        closing_net = row.closing_debit_minor - row.closing_credit_minor
        assert opening_net + row.period_debit_minor - row.period_credit_minor == closing_net


# --- H2: profit and loss ----------------------------------------------------------------------


def test_h2_the_profit_and_loss_equals_the_yaml(hw):
    result = pl(hw)
    assert result.date_from == START and result.date_to == END
    got = [(line.code, line.amount_minor) for line in result.lines]
    assert got == yaml_lines(EXPECTED["profit_and_loss"], PL_CODES)
    assert result.integrity.ok, result.integrity
    assert all(line.comparatives["ytd"] == line.amount_minor for line in result.lines)


def test_h2_every_other_displayed_line_is_zero(hw):
    result = pl(hw, show_zero=True)
    yaml_codes = {code for code, _ in yaml_lines(EXPECTED["profit_and_loss"], PL_CODES)}
    extra = [line for line in result.lines if line.code not in yaml_codes]
    assert extra, "show_zero adds the account lines the YAML omits"
    assert all(line.amount_minor == 0 for line in extra)


# --- H3: balance sheet ------------------------------------------------------------------------


def yaml_retention_note() -> int:
    row = next(r for r in EXPECTED["balance_sheet"] if r.get("note"))
    return int(
        re.search(r"of which (\d+) minor due after more than one year", row["note"]).group(1)
    )


def test_h3_the_balance_sheet_equals_the_yaml(hw):
    result = bs(hw)
    assert result.as_at == END
    got = [(line.code, line.amount_minor) for line in result.lines]
    assert got == yaml_lines(EXPECTED["balance_sheet"], BS_CODES)
    assert result.integrity.ok, result.integrity


def test_h3_the_retention_note_equals_the_yaml_scenario_c_and_day_6(hw):
    note = bs(hw).notes["retention_due_after_more_than_one_year_minor"]
    day6 = retention_schedule_for_company(hw.db, hw.company, END)
    assert note == yaml_retention_note()
    assert note == C["expected"]["figures"]["release_2_2027_11_22_minor"]
    assert note == day6.due_after_more_than_one_year_minor
    retentions = bs(hw).line("contract_asset_retentions")
    assert retentions.amount_minor == day6.held_total_minor


def test_h3_the_balance_sheet_balances(hw):
    result = bs(hw)
    line = {x.code: x.amount_minor for x in result.lines}
    assert line["total_assets"] == line["net_assets"] - line["current_liabilities"]
    assert line["net_assets"] == line["total_equity"]
    assert line["total_assets"] == line["non_current_assets"] + line["current_assets"]


def test_h3_the_prior_month_end_comparative(hw):
    result = bs(hw, compare=True)
    opening_date = date.fromisoformat(INPUTS["opening_trial_balance"]["date"])
    assert result.comparative_ranges["prior_month_end"][1] == opening_date
    comparative = {x.code: x.comparatives["prior_month_end"] for x in result.lines}
    assert comparative["net_assets"] == comparative["total_equity"]
    # the comparative is the balance sheet the ledger gave at the prior month end
    prior = generate_balance_sheet(hw.db, hw.company, opening_date)
    assert {x.code: x.amount_minor for x in prior.lines}.items() <= comparative.items()


# --- H4: cash flow ----------------------------------------------------------------------------


def test_h4_the_cash_flow_equals_the_yaml(hw):
    result = cf(hw)
    got = [(line.code, line.amount_minor) for line in result.lines]
    assert got == yaml_lines(EXPECTED["cash_flow"], CF_CODES)
    assert result.integrity.ok, result.integrity


def test_h4_the_identity_holds_with_no_unclassified_movement(hw):
    result = cf(hw, show_zero=True)
    line = {x.code: x.amount_minor for x in result.lines}
    assert "unclassified_movement" not in line or line["unclassified_movement"] == 0
    assert line["cash_opening"] + line["net_increase_cash"] == line["cash_closing"]
    assert line["cash_closing"] == {x.code: x.amount_minor for x in bs(hw).lines}["cash_at_bank"]
    assert result.integrity.check("cash_reconciled").ok


# --- H5: the figures --------------------------------------------------------------------------


def figure_sources(world) -> dict[str, list[int]]:
    """Each numeric YAML figure -> the value(s) read from the statement output (never computed)."""
    pls, bss, cfs = (
        {x.code: x.amount_minor for x in s.lines} for s in (pl(world), bs(world), cf(world))
    )
    tb = generate_trial_balance_columns(world.db, world.company, START, END)
    return {
        "Closing TB total Dr = Cr": [
            tb.closing_debit_total_minor,
            tb.closing_credit_total_minor,
        ],
        "Revenue": [pls["acct_4000"]],
        "Gross profit": [pls["gross_profit"]],
        "Operating profit": [pls["operating_profit"]],
        "Profit for the period": [pls["profit_for_period"], bss["profit_for_period"]],
        "Total assets": [bss["total_assets"]],
        "Net assets = total equity": [bss["net_assets"], bss["total_equity"]],
        "Cash at 31 Oct": [cfs["cash_closing"], bss["cash_at_bank"]],
        "Net increase in cash": [cfs["net_increase_cash"]],
    }


def test_h5_the_nine_figures_are_read_from_the_statements(hw):
    sources = figure_sources(hw)
    numeric = [f for f in FIGURES if f["minor"] is not None]
    assert len(numeric) == len(sources) == 9
    for figure in numeric:
        assert figure["figure"] in sources, figure["figure"]
        assert sources[figure["figure"]] == [figure["minor"]] * len(sources[figure["figure"]]), (
            figure["figure"]
        )


# --- H6 / H7: ledger agreement ----------------------------------------------------------------


def statement_set(world, *, compare=True):
    return {
        "pl": (pl(world, show_zero=True), START, END),
        "bs": (bs(world, compare=compare, show_zero=True), None, END),
        "cf": (cf(world, show_zero=True), START, END),
    }


def assert_drill_sums(world, statement_code: str, result, date_from, date_to, column="amount"):
    totals = {x.code: x.amount_minor for x in result.lines}
    if column != "amount":
        totals = {x.code: x.comparatives[column] for x in result.lines}
    for line in result.lines:
        if column != "amount" and statement_code == "bs":
            assert line.comparatives, line.code
        detail = drill.drill_line(
            world.db,
            world.company,
            statement_code,
            line.code,
            date_from=date_from,
            date_to=date_to,
            column=column,
        )
        where = f"{statement_code}:{line.code}:{column}"
        assert detail.amount_minor == totals[line.code], where
        if detail.kind == "components":
            assert sum(c.amount_minor for c in detail.components) == totals[line.code], where
            for component in detail.components:
                assert component.amount_minor == totals[component.code], where
        elif detail.kind == "accounts":
            assert sum(a.amount_minor for a in detail.accounts) == totals[line.code], where
            for account in detail.accounts:
                entries = drill.drill_account(
                    world.db,
                    world.company,
                    account.account_id,
                    account.date_from,
                    account.date_to,
                    source=account.source,
                )
                assert account.sign * entries.total_net_debit_minor == account.amount_minor, (
                    f"{where} account {account.code}"
                )
                assert entries.total_debit_minor == sum(e.debit_minor for e in entries.entries)
                if account.opening_minor is not None and account.date_from is not None:
                    assert account.closing_minor - account.opening_minor == account.movement_minor
                    assert account.opening_minor == entries.opening_net_debit_minor
        else:
            assert line.code == "tax" and totals[line.code] == 0, where


def assert_ledger_agreement(world) -> None:
    """H6: Σ drill = line for every line; Σ entries = account amount; subtotal = Σ components;
    profit equal across statements; every integrity block ok; nothing from a stored balance."""
    sets = statement_set(world)
    for code, (result, date_from, date_to) in sets.items():
        assert result.integrity.ok, (code, result.integrity)
        assert_drill_sums(world, code, result, date_from, date_to)
        comparative = "prior_month_end" if code == "bs" else "ytd"
        assert_drill_sums(world, code, result, date_from, date_to, column=comparative)
    profit = {
        code: {x.code: x.amount_minor for x in r.lines}["profit_for_period"]
        for code, (r, _, _) in sets.items()
    }
    assert (
        profit["pl"]
        == profit["bs"]
        == profit["cf"]
        == ledger_profit(world.db, world.company, START, END)
    )
    first_cf_line = sets["cf"][0].lines[0]
    assert first_cf_line.code == "profit_for_period" and first_cf_line.amount_minor == profit["pl"]


def test_h6_every_line_drills_to_accounts_and_ledger_entries_in_the_isolated_db(hw):
    assert_ledger_agreement(hw)


def test_h6_subtotals_equal_the_sum_of_their_components(hw):
    for code, (result, _, _) in statement_set(hw, compare=False).items():
        amounts = {x.code: x.amount_minor for x in result.lines}
        subtotals = [x for x in result.lines if x.line_type == "subtotal"]
        assert subtotals, code
        for line in subtotals:
            detail = drill.drill_line(
                hw.db,
                hw.company,
                code,
                line.code,
                date_from=START if code != "bs" else None,
                date_to=END,
            )
            assert detail.kind == "components"
            assert sum(amounts[c.code] for c in detail.components) == line.amount_minor, (
                code,
                line.code,
            )


def test_h6_an_entry_drills_to_its_journal_and_source_document(hw):
    sc_j1 = hw.mapping["SC-J1"]
    spec = h_world.H_JOURNALS["SC-J1"]
    debit = next(line for line in spec["lines"] if line["side"] == "Dr")
    credit = next(line for line in spec["lines"] if line["side"] == "Cr")
    account = drill.drill_line(
        hw.db, hw.company, "pl", "acct_5200", date_from=START, date_to=END
    ).accounts[0]
    assert account.code == debit["account"]
    entries = drill.drill_account(
        hw.db, hw.company, account.account_id, account.date_from, account.date_to
    ).entries
    found = next(e for e in entries if e.journal_id == sc_j1)
    assert found.journal_number and found.project_code == debit["dimensions"]["project"]
    assert found.source_document.type == "supplier_invoice"
    assert found.source_document.number == credit["dimensions"]["invoice"]
    assert found.debit_minor == debit["functional_amount_minor"]


def test_h6_the_revaluation_of_cash_drills_to_the_fx_revaluation_entries(hw):
    detail = drill.drill_line(
        hw.db, hw.company, "cf", "fx_effect_cash", date_from=START, date_to=END
    )
    assert [a.source for a in detail.accounts] == ["fx_revaluation"]
    entries = drill.drill_account(
        hw.db,
        hw.company,
        detail.accounts[0].account_id,
        START,
        END,
        source="fx_revaluation",
    )
    assert {e.journal_id for e in entries.entries} == {hw.mapping["E-J1"]}


def test_h7_statements_agree_with_the_ledger_in_the_shared_db_stand_in(shared):
    assert_ledger_agreement(shared)


def net_debit_by_account(world) -> dict[str, int]:
    tb = queries.trial_balance(world.db, world.company, END, include_zero=True)
    return {r.code: r.debit_minor - r.credit_minor for r in tb.rows}


def spec_effect(journal_id: str) -> dict[str, int]:
    effect: dict[str, int] = {}
    for line in h_world.spec_of(journal_id)["lines"]:
        sign = 1 if line["side"] == "Dr" else -1
        effect[line["account"]] = (
            effect.get(line["account"], 0) + sign * line["functional_amount_minor"]
        )
    return effect


def closing_net() -> dict[str, int]:
    return {r["account"]: r["dr_minor"] - r["cr_minor"] for r in TB["rows"]}


def derived_tb(*removed: str) -> dict[str, int]:
    derived = closing_net()
    for journal_id in removed:
        for account, amount in spec_effect(journal_id).items():
            derived[account] = derived.get(account, 0) - amount
    return derived


def assert_tb_equals(world, derived: dict[str, int]) -> None:
    actual = net_debit_by_account(world)
    for code in set(actual) | set(derived):
        assert actual.get(code, 0) == derived.get(code, 0), code


def test_h7_before_attempt_1_tb_is_h_closing_minus_e_j1_and_h_j5(before):
    assert_tb_equals(before, derived_tb("E-J1", "H-J5"))
    assert_ledger_agreement(before)


def test_h7_the_shared_db_stand_in_is_h_closing_minus_e_j1_h_j5_and_the_d1_journals(shared):
    d1 = ["SC-J1", *h_world.H_JOURNAL_TYPES]
    assert_tb_equals(shared, derived_tb("E-J1", "H-J5", *d1))


def october_open(world) -> bool:
    periods = api(world.ctx, APPROVER, "GET", "/financial-periods", company_id=world.company)
    october = next(p for p in periods if p["start_date"] <= PERIOD["start"] <= p["end_date"])
    return october["status"] == "open"


@pytest.mark.parametrize("world_name", ["shared", "before"])
def test_h7_timing_e_j1_proposed_no_h_j5_october_open(world_name, request):
    world = request.getfixturevalue(world_name)
    revaluation = world.db.scalars(
        select(JournalHeader).where(JournalHeader.source == "fx_revaluation")
    ).all()
    assert len(revaluation) == 1 and revaluation[0].status == "pending_approval"
    assert not world.db.scalars(
        select(JournalHeader).where(JournalHeader.source == "suspense_clearance")
    ).all()
    assert october_open(world)
    # E-J1 is Proposed: none of its figures is in the ledger yet
    e_j1 = h_world.spec_of("E-J1")
    revalued = next(line["account"] for line in e_j1["lines"] if line["side"] == "Cr")
    assert net_debit_by_account(world)[revalued] == 0


@pytest.mark.parametrize("world_name", ["shared", "before", "hw"])
def test_h7_no_future_period_is_open(world_name, request):
    """FY2026/27 P01 (the YAML period) is open and no MCUK period after the next one (November,
    the period starting the day after the YAML period) has been opened."""
    world = request.getfixturevalue(world_name)
    periods = api(world.ctx, APPROVER, "GET", "/financial-periods", company_id=world.company)
    first = next(p for p in periods if p["start_date"] <= PERIOD["start"] <= p["end_date"])
    day_after = date.fromisoformat(PERIOD["end"]).toordinal() + 1
    second = next(
        p for p in periods if date.fromisoformat(p["start_date"]).toordinal() == day_after
    )
    assert first["status"] == "open"
    later = [p for p in periods if p["start_date"] > second["start_date"]]
    assert later, "the calendar has periods after the boundary"
    assert [p["name"] for p in later if p["status"] == "open"] == []
