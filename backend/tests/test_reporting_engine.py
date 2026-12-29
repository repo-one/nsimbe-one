"""Engine unit tests for the Day 8 statements engine (synthetic amounts, not bar figures).

Small ledgers are posted through the Day 2 engine service on `gl_world`; the statement definitions
come from `seed_report_definitions`. The bar's own figures are asserted in test_d8_bar_h.py.
"""

from datetime import date

import gl_world
import pytest
from gl_world import journal_input, line
from sqlalchemy import func, select

from app.demo_data.reporting import (
    BS_LINES,
    CF_LINES,
    DEFINITIONS,
    PL_LINES,
    seed_report_definitions,
)
from app.engines.errors import DocumentError
from app.engines.ledger import queries, service
from app.engines.reporting import drill
from app.engines.reporting.cash_flow import generate_cash_flow
from app.engines.reporting.definitions import coverage, load_definition
from app.engines.reporting.integrity import ledger_profit
from app.engines.reporting.statements import (
    generate_balance_sheet,
    generate_profit_and_loss,
    generate_trial_balance_columns,
)
from app.models import (
    AuditLog,
    ChartOfAccount,
    LedgerEntry,
    ReportDefinition,
    ReportLine,
    ReportLineAccount,
)

world_template = gl_world.world_template
world = gl_world.world

OCT = (date(2026, 10, 1), date(2026, 10, 31))
NOV = (date(2026, 11, 1), date(2026, 11, 30))
AMOUNT = 1_234_500


@pytest.fixture
def w(world):
    seed_report_definitions(world.session)
    world.session.commit()
    return world


def post(world, lines, gl_date=date(2026, 10, 15), company="MCUK"):
    data = journal_input(world, lines, gl_date=gl_date, company=company)
    journal = service.create_draft(world.session, world.preparer, data)
    service.submit(world.session, world.preparer, journal.id)
    service.approve(world.session, world.approver, journal.id)
    service.post(world.session, world.poster, journal.id)
    world.session.commit()
    return journal


def sale_and_cost(world, gl_date=date(2026, 10, 15), amount=AMOUNT, company="MCUK"):
    """Dr 1010 / Cr 4000 (revenue) and Dr 5100 / Cr 2160 (cost accrued)."""
    post(world, [line("1010", "Dr", amount), line("4000", "Cr", amount)], gl_date, company)
    post(
        world, [line("5100", "Dr", amount // 2), line("2160", "Cr", amount // 2)], gl_date, company
    )


def amounts(statement) -> dict[str, int]:
    return {x.code: x.amount_minor for x in statement.lines}


def counts(world) -> tuple[int, int]:
    return (
        world.session.scalar(select(func.count()).select_from(LedgerEntry)),
        world.session.scalar(select(func.count()).select_from(AuditLog)),
    )


# --- definitions and the seed ----------------------------------------------------------------


def test_seed_writes_three_definitions_and_covers_the_whole_chart(world):
    result = seed_report_definitions(world.session)
    assert result["definitions"] == 3
    assert result["lines"] == len(PL_LINES) + len(BS_LINES) + len(CF_LINES)
    assert result["missing_accounts"] == []
    assert result["unmapped"] == {"pl": [], "bs": [], "cf": []}
    assert coverage(world.session).complete
    chart = world.session.scalar(select(func.count()).select_from(ChartOfAccount))
    pl_accounts = sum(len(spec.accounts) for spec in PL_LINES)
    bs_accounts = sum(len(spec.accounts) for spec in BS_LINES)
    assert pl_accounts + bs_accounts == chart == result["line_accounts"]


def test_seed_is_idempotent(world):
    first = seed_report_definitions(world.session)
    world.session.commit()
    rows = world.session.execute(
        select(ReportLine.id, ReportLine.code, ReportLine.sort_order, ReportLine.components)
    ).all()
    mapping = world.session.execute(
        select(ReportLineAccount.id, ReportLineAccount.account_id, ReportLineAccount.cash_flow_role)
    ).all()
    second = seed_report_definitions(world.session)
    world.session.commit()
    assert first == second
    assert (
        world.session.execute(
            select(ReportLine.id, ReportLine.code, ReportLine.sort_order, ReportLine.components)
        ).all()
        == rows
    )
    assert (
        world.session.execute(
            select(
                ReportLineAccount.id, ReportLineAccount.account_id, ReportLineAccount.cash_flow_role
            )
        ).all()
        == mapping
    )


def test_seed_removes_a_line_that_is_no_longer_in_the_data(w):
    definition_id = w.session.scalar(
        select(ReportDefinition.id).where(ReportDefinition.code == "PL-STD")
    )
    before = len(load_definition(w.session, "PL-STD").lines)
    w.session.add(
        ReportLine(
            definition_id=definition_id,
            code="stale_line",
            label="Stale",
            line_type="accounts",
            sort_order=999,
        )
    )
    w.session.flush()
    assert load_definition(w.session, "PL-STD").line("stale_line") is not None
    seed_report_definitions(w.session)
    assert load_definition(w.session, "PL-STD").line("stale_line") is None
    assert len(load_definition(w.session, "PL-STD").lines) == before


def test_definition_data_is_consistent():
    codes = {code: [spec.code for spec in specs] for code, _, _, specs in DEFINITIONS}
    for definition, specs in ((c, s) for c, _, _, s in DEFINITIONS):
        assert len(codes[definition]) == len(set(codes[definition])), definition
        seen: set[str] = set()
        for spec in specs:
            for component in spec.components:
                assert component in seen, (definition, spec.code, component)
            seen.add(spec.code)
    bs = {spec.code: spec for spec in BS_LINES}
    cf_groups = {spec.code for spec in CF_LINES if spec.line_type == "group"}
    for spec in BS_LINES:
        for account, role in spec.accounts:
            assert role is not None, account
            assert role in cf_groups | {"cash", "retained_earnings"}, (account, role)
    assert bs["cash_at_bank"].accounts


def test_an_account_added_to_the_chart_is_reported_unmapped(w):
    w.session.add(
        ChartOfAccount(code="6990", name="New expense", account_type="expense", normal_side="Dr")
    )
    w.session.add(
        ChartOfAccount(code="1990", name="New asset", account_type="asset", normal_side="Dr")
    )
    w.session.flush()
    found = coverage(w.session)
    assert [a.code for a in found.pl] == ["6990"]
    assert [a.code for a in found.bs] == ["1990"] and [a.code for a in found.cf] == ["1990"]
    assert seed_report_definitions(w.session)["unmapped"] == {
        "pl": ["6990"],
        "bs": ["1990"],
        "cf": ["1990"],
    }


# --- an empty ledger -------------------------------------------------------------------------


def test_an_empty_ledger_gives_zero_statements_with_integrity_ok(w):
    results = [
        generate_profit_and_loss(w.session, w.mcuk, *OCT),
        generate_balance_sheet(w.session, w.mcuk, OCT[1], compare=True),
        generate_cash_flow(w.session, w.mcuk, *OCT),
    ]
    for result in results:
        assert result.integrity.ok, result.integrity
        assert result.currency_code == "GBP" and result.company_code == "MCUK"
        assert all(x.amount_minor == 0 for x in result.lines)
        assert all(
            not x.comparatives or all(v == 0 for v in x.comparatives.values()) for x in result.lines
        )
    tb = generate_trial_balance_columns(w.session, w.mcuk, *OCT)
    assert tb.rows == [] and tb.integrity.ok
    assert tb.closing_debit_total_minor == tb.closing_credit_total_minor == 0
    shown = generate_trial_balance_columns(w.session, w.mcuk, *OCT, include_zero=True)
    assert len(shown.rows) == w.session.scalar(select(func.count()).select_from(ChartOfAccount))


def test_zero_lines_are_hidden_unless_asked_and_always_show_lines_stay(w):
    default = generate_profit_and_loss(w.session, w.mcuk, *OCT)
    every = generate_profit_and_loss(w.session, w.mcuk, *OCT, show_zero=True)
    assert {x.code for x in default.lines} == {spec.code for spec in PL_LINES if spec.always_show}
    assert [x.code for x in every.lines] == [spec.code for spec in PL_LINES]
    assert {"tax", "gross_profit", "profit_for_period"} <= {x.code for x in default.lines}
    cash = generate_cash_flow(w.session, w.mcuk, *OCT)
    assert {"investing", "financing", "cash_opening", "cash_closing"} <= {
        x.code for x in cash.lines
    }


def test_the_engines_write_nothing(w):
    sale_and_cost(w)
    before = counts(w)
    generate_profit_and_loss(w.session, w.mcuk, *OCT)
    generate_balance_sheet(w.session, w.mcuk, OCT[1], compare=True)
    generate_cash_flow(w.session, w.mcuk, *OCT)
    generate_trial_balance_columns(w.session, w.mcuk, *OCT)
    drill.drill_line(w.session, w.mcuk, "pl", "gross_profit", date_from=OCT[0], date_to=OCT[1])
    assert counts(w) == before
    assert not w.session.new and not w.session.dirty


# --- a small ledger: figures, comparatives, drill-down ---------------------------------------


def test_figures_signs_and_comparatives_for_a_small_ledger(w):
    sale_and_cost(w, date(2026, 10, 15))
    sale_and_cost(w, date(2026, 11, 12), amount=AMOUNT * 2)
    cost = AMOUNT // 2
    october = generate_profit_and_loss(w.session, w.mcuk, *OCT)
    november = generate_profit_and_loss(w.session, w.mcuk, *NOV)
    assert amounts(october)["acct_4000"] == AMOUNT
    assert amounts(october)["acct_5100"] == -cost  # costs are negative
    assert amounts(october)["gross_profit"] == AMOUNT - cost
    assert amounts(november)["profit_for_period"] == (AMOUNT * 2) - cost * 2
    assert november.line("profit_for_period").comparatives["ytd"] == (AMOUNT - cost) * 3
    assert november.comparative_ranges["ytd"] == (OCT[0], NOV[1])
    assert amounts(november)["acct_4000"] != november.line("acct_4000").comparatives["ytd"]

    sheet = generate_balance_sheet(w.session, w.mcuk, NOV[1], compare=True)
    assert sheet.comparative_ranges["prior_month_end"] == (None, OCT[1])
    now = amounts(sheet)
    assert now["cash_at_bank"] == AMOUNT * 3
    assert now["grni"] == -cost * 3  # liabilities are negative
    assert now["profit_for_period"] == (AMOUNT - cost) * 3
    assert sheet.line("cash_at_bank").comparatives["prior_month_end"] == AMOUNT
    assert sheet.line("grni").comparatives["prior_month_end"] == -cost
    assert now["net_assets"] == now["total_equity"]
    assert sheet.integrity.ok, sheet.integrity
    assert sheet.notes["retention_due_after_more_than_one_year_minor"] == 0


def test_retained_earnings_brought_forward_holds_profit_before_the_financial_year(w):
    # no year-end transfer exists before Day 9: the sheet must still balance a year later
    sale_and_cost(w, date(2026, 11, 12))
    same_year = generate_balance_sheet(w.session, w.mcuk, date(2026, 11, 30), show_zero=True)
    assert amounts(same_year)["retained_earnings_bf"] == 0
    assert amounts(same_year)["profit_for_period"] == AMOUNT - AMOUNT // 2
    next_year = generate_balance_sheet(w.session, w.mcuk, date(2027, 10, 31), show_zero=True)
    assert amounts(next_year)["retained_earnings_bf"] == amounts(same_year)["profit_for_period"]
    assert amounts(next_year)["profit_for_period"] == 0
    assert next_year.integrity.ok, next_year.integrity


def test_a_range_crossing_a_financial_year_is_refused(w):
    for generate in (generate_profit_and_loss, generate_cash_flow):
        with pytest.raises(DocumentError) as raised:
            generate(w.session, w.mcuk, date(2026, 9, 15), date(2026, 10, 15))
        assert raised.value.code == "range_crosses_financial_year"
        assert raised.value.http_status == 422
        with pytest.raises(DocumentError) as raised:
            generate(w.session, w.mcuk, OCT[1], OCT[0])
        assert raised.value.code == "validation_error"
    with pytest.raises(DocumentError) as raised:
        generate_profit_and_loss(w.session, 9999, *OCT)
    assert raised.value.http_status == 404
    with pytest.raises(DocumentError):
        generate_trial_balance_columns(w.session, w.mcuk, OCT[1], OCT[0])


def test_the_trial_balance_columns_roll_forward_and_match_day_2(w):
    sale_and_cost(w, date(2026, 10, 15))
    sale_and_cost(w, date(2026, 11, 12), amount=AMOUNT * 2)
    result = generate_trial_balance_columns(w.session, w.mcuk, *NOV)
    rows = {r.code: r for r in result.rows}
    assert rows["1010"].opening_debit_minor == AMOUNT
    assert rows["1010"].period_debit_minor == AMOUNT * 2
    assert rows["1010"].closing_debit_minor == AMOUNT * 3
    assert rows["4000"].closing_credit_minor == AMOUNT * 3
    day2 = queries.trial_balance(w.session, w.mcuk, NOV[1])
    assert [(r.code, r.debit_minor, r.credit_minor) for r in day2.rows] == [
        (r.code, r.closing_debit_minor, r.closing_credit_minor) for r in result.rows
    ]
    assert result.integrity.ok
    assert result.opening_debit_total_minor == result.opening_credit_total_minor
    assert result.period_debit_total_minor == result.period_credit_total_minor


def test_every_line_drills_to_its_accounts_and_entries(w):
    sale_and_cost(w, date(2026, 10, 15))
    sale_and_cost(w, date(2026, 11, 12), amount=AMOUNT * 2)
    cases = (
        ("pl", generate_profit_and_loss(w.session, w.mcuk, *NOV, show_zero=True), NOV[0]),
        ("bs", generate_balance_sheet(w.session, w.mcuk, NOV[1], show_zero=True), None),
        ("cf", generate_cash_flow(w.session, w.mcuk, *NOV, show_zero=True), NOV[0]),
    )
    for code, result, date_from in cases:
        for statement_line in result.lines:
            detail = drill.drill_line(
                w.session, w.mcuk, code, statement_line.code, date_from=date_from, date_to=NOV[1]
            )
            assert detail.amount_minor == statement_line.amount_minor
            if detail.kind == "components":
                assert sum(c.amount_minor for c in detail.components) == detail.amount_minor
            for account in detail.accounts:
                entries = drill.drill_account(
                    w.session,
                    w.mcuk,
                    account.account_id,
                    account.date_from,
                    account.date_to,
                    source=account.source,
                )
                assert account.sign * entries.total_net_debit_minor == account.amount_minor
            if detail.kind == "accounts":
                assert sum(a.amount_minor for a in detail.accounts) == detail.amount_minor
    with pytest.raises(DocumentError) as raised:
        drill.drill_line(w.session, w.mcuk, "pl", "no_such_line", date_from=NOV[0], date_to=NOV[1])
    assert raised.value.http_status == 404


def test_cash_flow_lines_drill_to_opening_closing_and_movement(w):
    sale_and_cost(w, date(2026, 10, 15))
    sale_and_cost(w, date(2026, 11, 12), amount=AMOUNT * 2)
    detail = drill.drill_line(w.session, w.mcuk, "cf", "wc_grni", date_from=NOV[0], date_to=NOV[1])
    [account] = detail.accounts
    assert account.code == "2160"
    assert account.opening_minor == -(AMOUNT // 2)
    assert account.closing_minor == -(AMOUNT // 2) * 3
    assert account.movement_minor == account.closing_minor - account.opening_minor
    assert account.amount_minor == -account.movement_minor == AMOUNT


def test_the_account_drill_shows_the_journal_and_the_period_entries(w):
    journal = post(w, [line("1010", "Dr", AMOUNT), line("4000", "Cr", AMOUNT)])
    account_id = w.session.scalar(select(ChartOfAccount.id).where(ChartOfAccount.code == "4000"))
    result = drill.drill_account(w.session, w.mcuk, account_id, *OCT)
    [entry] = result.entries
    assert entry.journal_id == journal.id and entry.journal_number == journal.journal_number
    assert entry.credit_minor == AMOUNT and entry.net_debit_minor == -AMOUNT
    assert entry.journal_source == "manual" and entry.source_document is None
    assert result.total_credit_minor == AMOUNT and result.opening_net_debit_minor == 0
    assert drill.drill_account(w.session, w.mcuk, account_id, NOV[0], NOV[1]).entries == []


# --- unmapped accounts and the cash identity -------------------------------------------------


def unmap(world, definition_code: str, account_code: str) -> None:
    """Remove an account's mapping from one definition (the failure the statements must show)."""
    definition_id = world.session.scalar(
        select(ReportDefinition.id).where(ReportDefinition.code == definition_code)
    )
    account_id = world.session.scalar(
        select(ChartOfAccount.id).where(ChartOfAccount.code == account_code)
    )
    world.session.execute(
        ReportLineAccount.__table__.delete().where(
            ReportLineAccount.definition_id == definition_id,
            ReportLineAccount.account_id == account_id,
        )
    )
    world.session.flush()


def test_an_unmapped_profit_and_loss_account_surfaces_and_fails_integrity(w):
    post(w, [line("6300", "Dr", AMOUNT), line("2160", "Cr", AMOUNT)])
    unmap(w, "PL-STD", "6300")
    result = generate_profit_and_loss(w.session, w.mcuk, *OCT)
    unmapped = result.line("unmapped_accounts")
    assert unmapped is not None and unmapped.amount_minor == -AMOUNT
    assert [a.code for a in result.integrity.unmapped_accounts] == ["6300"]
    assert not result.integrity.ok
    assert not result.integrity.check("no_unmapped_accounts").ok
    # the profit shown excludes the unmapped account, so it no longer agrees with the ledger
    assert not result.integrity.check("profit_agrees").ok
    assert amounts(result)["profit_for_period"] == 0
    assert ledger_profit(w.session, w.mcuk, *OCT) == -AMOUNT
    assert not coverage(w.session).complete
    detail = drill.drill_line(
        w.session, w.mcuk, "pl", "unmapped_accounts", date_from=OCT[0], date_to=OCT[1]
    )
    assert [(a.code, a.amount_minor) for a in detail.accounts] == [("6300", -AMOUNT)]
    entries = drill.drill_account(w.session, w.mcuk, detail.accounts[0].account_id, OCT[0], OCT[1])
    assert detail.accounts[0].sign * entries.total_net_debit_minor == -AMOUNT


def test_the_balance_sheet_integrity_names_an_unmapped_profit_and_loss_account(w):
    post(w, [line("6300", "Dr", AMOUNT), line("2160", "Cr", AMOUNT)])
    unmap(w, "PL-STD", "6300")
    sheet = generate_balance_sheet(w.session, w.mcuk, OCT[1])
    assert [a.code for a in sheet.integrity.unmapped_accounts] == ["6300"]
    assert not sheet.integrity.check("no_unmapped_accounts").ok
    assert not sheet.integrity.ok


def test_the_balance_sheet_shows_unmapped_pl_entries_dated_before_the_year(w):
    post(w, [line("6300", "Dr", AMOUNT), line("2160", "Cr", AMOUNT)])
    unmap(w, "PL-STD", "6300")
    # as at the next financial year the entry is before the year start (retained earnings b/f)
    sheet = generate_balance_sheet(w.session, w.mcuk, date(2027, 10, 31), show_zero=True)
    assert [a.code for a in sheet.integrity.unmapped_accounts] == ["6300"]
    assert not sheet.integrity.check("no_unmapped_accounts").ok
    line_ = sheet.line("unmapped_accounts")
    assert line_ is not None and line_.amount_minor == -AMOUNT
    detail = drill.drill_line(
        w.session, w.mcuk, "bs", "unmapped_accounts", date_to=date(2027, 10, 31)
    )
    [account] = detail.accounts
    entries = drill.drill_account(
        w.session, w.mcuk, account.account_id, account.date_from, account.date_to
    )
    assert account.sign * entries.total_net_debit_minor == account.amount_minor == -AMOUNT


def test_the_balance_sheet_line_carries_an_unmapped_pl_account_of_the_current_year(w):
    post(w, [line("6300", "Dr", AMOUNT), line("2160", "Cr", AMOUNT)])
    unmap(w, "PL-STD", "6300")
    sheet = generate_balance_sheet(w.session, w.mcuk, OCT[1])
    assert sheet.line("unmapped_accounts").amount_minor == -AMOUNT
    values = amounts(sheet)
    # net assets exclude the accrual's cost side: the difference is exactly the line shown
    assert values["net_assets"] - values["total_equity"] == values["unmapped_accounts"]


def test_the_cash_flow_unmapped_line_drills_to_ledger_entries(w):
    from app.models import ChartOfAccount as Chart

    for code, kind, side in (("6990", "expense", "Dr"), ("1990", "asset", "Dr")):
        w.session.add(Chart(code=code, name=f"Scratch {code}", account_type=kind, normal_side=side))
    w.session.flush()
    post(w, [line("6990", "Dr", AMOUNT), line("1010", "Cr", AMOUNT)])
    post(w, [line("1990", "Dr", AMOUNT * 2), line("1010", "Cr", AMOUNT * 2)])
    result = generate_cash_flow(w.session, w.mcuk, *OCT)
    unmapped = result.line("unmapped_accounts")
    assert unmapped is not None and not result.integrity.ok
    assert {a.code for a in result.integrity.unmapped_accounts} == {"6990", "1990"}
    detail = drill.drill_line(
        w.session, w.mcuk, "cf", "unmapped_accounts", date_from=OCT[0], date_to=OCT[1]
    )
    assert {a.code for a in detail.accounts} == {"6990", "1990"}
    assert sum(a.amount_minor for a in detail.accounts) == unmapped.amount_minor
    for account in detail.accounts:
        assert account.account_id > 0
        entries = drill.drill_account(
            w.session, w.mcuk, account.account_id, account.date_from, account.date_to
        )
        assert entries.entries
        assert account.sign * entries.total_net_debit_minor == account.amount_minor


def test_an_unmapped_balance_sheet_account_surfaces_and_the_sheet_fails_to_balance(w):
    post(w, [line("6300", "Dr", AMOUNT), line("2160", "Cr", AMOUNT)])
    unmap(w, "BS-STD", "2160")
    sheet = generate_balance_sheet(w.session, w.mcuk, OCT[1])
    assert sheet.line("unmapped_accounts").amount_minor == -AMOUNT
    assert [a.code for a in sheet.integrity.unmapped_accounts] == ["2160"]
    assert not sheet.integrity.check("balance_sheet_balances").ok
    assert not sheet.integrity.ok


def test_a_cash_flow_identity_failure_shows_as_an_unclassified_movement(w):
    sale_and_cost(w)
    # 2160 loses its cash-flow role: its movement has no line
    w.session.execute(
        ReportLineAccount.__table__.update()
        .where(
            ReportLineAccount.account_id
            == select(ChartOfAccount.id).where(ChartOfAccount.code == "2160").scalar_subquery(),
            ReportLineAccount.cash_flow_role == "wc_grni",
        )
        .values(cash_flow_role=None)
    )
    w.session.flush()
    result = generate_cash_flow(w.session, w.mcuk, *OCT)
    line_ = result.line("unclassified_movement")
    assert line_ is not None and line_.label == "Unclassified movement"
    assert line_.amount_minor == AMOUNT // 2
    assert not result.integrity.check("cash_reconciled").ok
    assert not result.integrity.ok
    assert [a.code for a in result.integrity.unmapped_accounts] == ["2160"]
    values = amounts(result)
    assert values["cash_opening"] + values["net_increase_cash"] == values["cash_closing"]
    detail = drill.drill_line(
        w.session, w.mcuk, "cf", "unclassified_movement", date_from=OCT[0], date_to=OCT[1]
    )
    assert sum(a.amount_minor for a in detail.accounts) == line_.amount_minor


def test_a_movement_on_retained_earnings_is_unclassified_but_not_unmapped(w):
    post(w, [line("5100", "Dr", AMOUNT, project_code="BTH"), line("3100", "Cr", AMOUNT)])
    result = generate_cash_flow(w.session, w.mcuk, *OCT)
    assert amounts(result)["unclassified_movement"] == AMOUNT
    assert not result.integrity.check("cash_reconciled").ok
    assert result.integrity.check("no_unmapped_accounts").ok
    sheet = generate_balance_sheet(w.session, w.mcuk, OCT[1])
    assert sheet.integrity.ok, sheet.integrity  # the sheet still balances


def test_a_balanced_ledger_never_leaves_an_unclassified_movement(w):
    sale_and_cost(w)
    post(w, [line("1500", "Dr", AMOUNT), line("1010", "Cr", AMOUNT)])
    result = generate_cash_flow(w.session, w.mcuk, *OCT, show_zero=True)
    values = amounts(result)
    assert values["investing"] == -AMOUNT
    assert values["unclassified_movement"] == 0
    assert result.integrity.ok, result.integrity


# --- other companies: functional currency, no translation -------------------------------------


@pytest.mark.parametrize(("company", "currency"), [("MIEG", "EUR"), ("MPME", "AED")])
def test_other_companies_produce_statements_in_their_functional_currency(w, company, currency):
    sale_and_cost(w, company=company)
    pl = generate_profit_and_loss(w.session, w.company_ids[company], *OCT)
    sheet = generate_balance_sheet(w.session, w.company_ids[company], OCT[1])
    cash = generate_cash_flow(w.session, w.company_ids[company], *OCT)
    for result in (pl, sheet, cash):
        assert result.currency_code == currency and result.company_code == company
        assert result.integrity.ok, result.integrity
    # nothing translated: the posted minor units come straight through
    assert (
        amounts(pl)["acct_4000"] == AMOUNT and amounts(pl)["gross_profit"] == AMOUNT - AMOUNT // 2
    )
    assert amounts(sheet)["cash_at_bank"] == AMOUNT
    assert amounts(cash)["cash_closing"] == AMOUNT
    # and MCUK is untouched
    assert generate_profit_and_loss(w.session, w.mcuk, *OCT).line("acct_4000") is None
