"""Day 5 P2: bar scenario E (FX revaluation) at engine level, from scenario-E.yaml.

The ledger state is built in a temp database at run time (fx_world.build_bar_e_ledger): the opening
balances, K-J1, K-J2, BF-J1 and A-J1 / A-J2. Every input and expected figure is read from the frozen
YAML at run time; no bar figure, identifier, date or rate is written in this file.
"""

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import fx_world
import pytest
from ap_world import scenario
from fx_world import EUR_BANK_CODE, build_bar_e_ledger, dimension
from sqlalchemy import func, select

from app.engines.errors import DocumentError
from app.engines.fx.positions import calculate_fx_position, monetary_items, scan_monetary_items
from app.engines.fx.realised import realised_fx_register
from app.engines.fx.revaluation import (
    approve_fx_revaluation,
    prepare_fx_revaluation,
    preview_fx_revaluation,
    reject_fx_revaluation,
)
from app.models import (
    AuditLog,
    ChartOfAccount,
    ExchangeRate,
    FxRevaluation,
    FxRevaluationLine,
    JournalHeader,
    JournalLine,
    LedgerEntry,
)

world_template = fx_world.world_template
ap_template = fx_world.ap_template
bank_template = fx_world.bank_template
fx_template = fx_world.fx_template
fx = fx_world.fx

E = scenario("E")
INPUTS, FIGURES = E["inputs"], E["expected"]["figures"]
EJ1 = E["expected"]["journals"][0]
BALANCES = INPUTS["open_foreign_currency_monetary_balances"]
AS_AT = date.fromisoformat(INPUTS["revaluation_date"])
CLOSING_RATE = INPUTS["closing_rate"]


def _error(call) -> DocumentError:
    with pytest.raises(DocumentError) as info:
        call()
    return info.value


def _currency(entry: dict) -> str:
    key = next(k for k in entry if k.endswith("_balance_minor") and k != "gbp_carrying_minor")
    return key[:3].upper()


def _signed(entry: dict, amount_key: str, side_key: str) -> int:
    return entry[amount_key] if entry[side_key] == "Dr" else -entry[amount_key]


def _prepared(fx):
    """E's ledger, then the October revaluation prepared by the Group Treasury Analyst."""
    build_bar_e_ledger(fx)
    period = fx.period(AS_AT)
    revaluation = prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, period.id)
    fx.session.commit()
    return revaluation


def _journal_lines(fx, journal_id: int) -> list[JournalLine]:
    return list(
        fx.session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal_id)
            .order_by(JournalLine.line_number)
        )
    )


def _balance(fx, account: str, currency: str, *, reference: str | None = None):
    """(transaction, functional) signed Dr+ on a ledger account in one currency."""
    query = (
        select(LedgerEntry)
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(
            ChartOfAccount.code == account,
            LedgerEntry.transaction_currency_code == currency,
        )
    )
    if reference is not None:
        query = query.where(LedgerEntry.reference == reference)
    transaction = functional = 0
    for entry in fx.session.scalars(query):
        sign = 1 if entry.debit_minor else -1
        transaction += sign * entry.transaction_amount_minor
        functional += entry.debit_minor - entry.credit_minor
    return transaction, functional


# --- the items ---------------------------------------------------------------------------------


def test_items_are_exactly_e1_to_e3_with_the_bar_balances(fx):
    build_bar_e_ledger(fx)
    scan = scan_monetary_items(fx.session, fx.mcuk, AS_AT)
    assert scan.anomalies == []
    items = scan.items
    assert len(items) == len(BALANCES)
    customer, supplier = (
        dimension(fx_world.journals("day5-eur-2m-contract")["K-J1"], "customer"),
        (dimension(fx_world.journals("H")["BF-J1"], "supplier")),
    )
    for item, bar in zip(items, BALANCES, strict=True):
        label = bar["item"]
        assert item.account_code == bar["account"], label
        assert item.currency_code == _currency(bar), label
        eur_key = next(k for k in bar if k.endswith("_balance_minor") and "carrying" not in k)
        side_key = eur_key.replace("_minor", "_side")
        assert item.transaction_balance_minor == _signed(bar, eur_key, side_key), label
        assert item.carrying_minor == _signed(bar, "gbp_carrying_minor", "gbp_carrying_side"), label
        assert item.side == ("asset" if bar[side_key] == "Dr" else "liability"), label
    bank, debtor, creditor = items
    assert (bank.item_kind, bank.bank_account_code, bank.reference) == (
        "bank",
        BALANCES[0]["counterparty"],
        EUR_BANK_CODE,
    )
    assert bank.bank_account_id is not None and bank.counterparty_code is None
    assert (debtor.item_kind, debtor.counterparty_type, debtor.counterparty_code) == (
        "debtor",
        "customer",
        customer,
    )
    assert debtor.reference in BALANCES[1]["counterparty"]
    assert debtor.customer_invoice_id is not None and debtor.document_number == debtor.reference
    assert (creditor.item_kind, creditor.counterparty_type, creditor.counterparty_code) == (
        "creditor",
        "supplier",
        supplier,
    )
    assert creditor.reference in BALANCES[2]["counterparty"]
    assert creditor.supplier_invoice_id is not None
    # Nothing else: the Rheinstahl creditor nets to EUR 0 and GBP 0 after A-J1 and A-J2.
    rheinstahl = scenario("A")["inputs"]["supplier"]["code"]
    assert all(item.counterparty_code != rheinstahl for item in items)
    assert monetary_items(fx.session, fx.mcuk, AS_AT) == items


def test_items_at_an_earlier_date_only_see_the_ledger_up_to_that_date(fx):
    build_bar_e_ledger(fx)
    opening = date.fromisoformat(scenario("H")["inputs"]["opening_trial_balance"]["date"])
    (only,) = monetary_items(fx.session, fx.mcuk, opening)
    assert only.item_kind == "bank" and only.account_code == BALANCES[0]["account"]
    assert only.carrying_minor == BALANCES[0]["components"][0]["gbp_minor"]
    assert only.transaction_balance_minor == BALANCES[0]["components"][0]["eur_minor"]


def test_fx_position_totals_and_value_at_the_closing_rate(fx):
    build_bar_e_ledger(fx)
    position = calculate_fx_position(fx.session, fx.mcuk, AS_AT)
    assert position.functional_currency == "GBP" and len(position.items) == len(BALANCES)
    (eur,) = position.currencies
    assets = sum(
        _signed(b, "eur_balance_minor", "eur_balance_side")
        for b in BALANCES
        if b["eur_balance_side"] == "Dr"
    )
    liabilities = sum(b["eur_balance_minor"] for b in BALANCES if b["eur_balance_side"] == "Cr")
    assert (eur.currency_code, eur.items) == ("EUR", len(BALANCES))
    assert (eur.assets_minor, eur.liabilities_minor) == (assets, liabilities)
    assert eur.net_minor == assets - liabilities
    assert eur.rate == CLOSING_RATE
    expected_value = int(
        (Decimal(eur.net_minor) * Decimal(CLOSING_RATE)).quantize(
            Decimal(1), rounding=ROUND_HALF_UP
        )
    )
    assert eur.net_value_minor == expected_value
    carrying = sum(_signed(b, "gbp_carrying_minor", "gbp_carrying_side") for b in BALANCES)
    assert eur.carrying_net_minor == carrying and eur.note is None


def test_fx_position_without_a_rate_says_so_instead_of_inventing_one(fx):
    build_bar_e_ledger(fx)
    day_without_rate = date(2026, 10, 30)  # the bar has no EURGBP rate on this date
    position = calculate_fx_position(fx.session, fx.mcuk, day_without_rate)
    (eur,) = position.currencies
    assert eur.rate is None and eur.net_value_minor is None
    assert eur.note == "no rate for EUR to GBP on 2026-10-30"
    assert eur.net_minor != 0  # the balances themselves are still shown


# --- preview -----------------------------------------------------------------------------------


def test_preview_matches_every_expected_figure_and_saves_nothing(fx):
    build_bar_e_ledger(fx)
    period = fx.period(AS_AT)
    journals_before = fx.session.scalar(select(func.count()).select_from(JournalHeader))
    preview = preview_fx_revaluation(fx.session, fx.mcuk, period.id)
    for entry in preview.items:
        label = BALANCES[entry.item_number - 1]["item"].lower()
        assert entry.closing_rate == CLOSING_RATE
        assert abs(entry.revalued_minor) == FIGURES[f"{label}_revalued_minor"], label
        assert entry.adjustment_minor == FIGURES[f"{label}_unrealised_fx_minor"], label
    assert len(preview.items) == FIGURES["items_revalued"] == preview.items_revalued
    assert preview.net_unrealised_minor == FIGURES["net_unrealised_fx_7200_minor"]
    assert preview.journal_total_minor == FIGURES["journal_total_dr_eq_cr_minor"]
    assert preview.revaluation_date == AS_AT and preview.period_name == period.name
    assert [i.outcome for i in preview.items] == [
        "gain" if f > 0 else "loss"
        for f in (FIGURES[f"{b['item'].lower()}_unrealised_fx_minor"] for b in BALANCES)
    ]
    assert len(preview.lines) == 2 * len(BALANCES)
    assert fx.session.scalar(select(func.count()).select_from(FxRevaluation)) == 0
    assert fx.session.scalar(select(func.count()).select_from(FxRevaluationLine)) == 0
    assert fx.session.scalar(select(func.count()).select_from(JournalHeader)) == journals_before


def test_the_closing_rate_is_looked_up_from_exchange_rates_not_typed(fx):
    build_bar_e_ledger(fx)
    stored = fx.session.scalars(
        select(ExchangeRate.rate).where(
            ExchangeRate.from_currency == "EUR",
            ExchangeRate.to_currency == "GBP",
            ExchangeRate.rate_date == AS_AT,
        )
    ).one()
    assert stored == CLOSING_RATE
    preview = preview_fx_revaluation(fx.session, fx.mcuk, fx.period(AS_AT).id)
    assert {i.closing_rate for i in preview.items} == {stored}


def test_the_exact_half_rounds_up_through_half_up_not_bankers(fx):
    build_bar_e_ledger(fx)
    preview = preview_fx_revaluation(fx.session, fx.mcuk, fx.period(AS_AT).id)
    half = [
        entry
        for entry in preview.items
        if (Decimal(abs(entry.item.transaction_balance_minor)) * Decimal(entry.closing_rate)) % 1
        == Decimal("0.5")
    ]
    assert len(half) == 1  # E3: 4,012,200 c x 0.8725 = 3,500,644.5 p
    exact = Decimal(abs(half[0].item.transaction_balance_minor)) * Decimal(half[0].closing_rate)
    assert abs(half[0].revalued_minor) == int(exact) + 1  # away from zero
    assert abs(half[0].revalued_minor) != int(
        exact.quantize(Decimal(1), rounding="ROUND_HALF_EVEN")
    )
    assert half[0].revalued_minor == FIGURES["e3_revalued_minor"] * -1  # a liability is negative


# --- prepare: E-J1 -----------------------------------------------------------------------------


def test_prepare_creates_e_j1_line_by_line(fx):
    revaluation = _prepared(fx)
    session = fx.session
    journal = session.get(JournalHeader, revaluation.journal_id)
    assert revaluation.status == "proposed" == EJ1["status"].lower()
    assert journal.status == "pending_approval" and journal.source == "fx_revaluation"
    assert journal.gl_date == date.fromisoformat(EJ1["gl_date"]) == revaluation.revaluation_date
    assert journal.currency_code == "GBP"
    assert journal.total_debit_minor == EJ1["totals"]["dr_functional_minor"]
    assert journal.total_credit_minor == EJ1["totals"]["cr_functional_minor"]
    assert journal.total_debit_minor == FIGURES["journal_total_dr_eq_cr_minor"]
    assert journal.prepared_by_user_id == fx.preparer and journal.approved_by_user_id is None
    assert journal.source_reference == revaluation.revaluation_number
    assert re.fullmatch(rf"FX-UK-{AS_AT.year}-{AS_AT.month:02d}-\d{{4}}", journal.journal_number), (
        journal.journal_number
    )
    assert revaluation.revaluation_number == f"FXR-UK-{AS_AT.year}-{AS_AT.month:02d}-01"
    assert revaluation.items_count == FIGURES["items_revalued"]
    assert revaluation.net_unrealised_minor == FIGURES["net_unrealised_fx_7200_minor"]
    assert (
        revaluation.total_gain_minor - revaluation.total_loss_minor
        == (FIGURES["net_unrealised_fx_7200_minor"])
    )
    assert (
        revaluation.total_gain_minor + revaluation.total_loss_minor
        == (FIGURES["journal_total_dr_eq_cr_minor"])
    )
    assert journal.description == f"FX revaluation {AS_AT.strftime('%B')} {AS_AT.year}"

    lines = _journal_lines(fx, journal.id)
    assert len(lines) == len(EJ1["lines"])
    accounts = dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    for actual, bar in zip(lines, EJ1["lines"], strict=True):
        label = f"E-J1 line {bar['line']}"
        dims = bar["dimensions"]
        party = next((k for k in ("customer", "supplier") if k in dims), None)
        assert actual.line_number == bar["line"], label
        assert accounts[actual.account_id] == bar["account"], label
        assert actual.side == bar["side"], label
        assert actual.currency_code == bar["txn_currency"], label
        assert actual.transaction_amount_minor == bar["txn_amount_minor"], label
        assert actual.exchange_rate == bar["rate"], label
        assert actual.functional_amount_minor == bar["functional_amount_minor"], label
        assert actual.counterparty_type == party, label
        assert actual.counterparty_code == (dims[party] if party else None), label
        if "invoice" in dims:
            assert actual.reference == dims["invoice"], label
        assert actual.project_id is None, label
    # Source item: the bank item's reference is its bank account code; every 7200 line carries the
    # reference of its own item line.
    item_lines = {1: lines[0], 3: lines[2], 6: lines[5]}
    assert lines[0].reference == BALANCES[0]["counterparty"] == EUR_BANK_CODE
    for item_line_no, fx_line_no in ((1, 2), (3, 4), (6, 5)):
        assert lines[fx_line_no - 1].reference == item_lines[item_line_no].reference
        assert lines[fx_line_no - 1].counterparty_code is None
    assert accounts[lines[1].account_id] == accounts[lines[3].account_id] == "7200"


def test_prepare_stores_each_item_with_its_journal_lines_and_document_links(fx):
    revaluation = _prepared(fx)
    rows = list(
        fx.session.scalars(
            select(FxRevaluationLine)
            .where(FxRevaluationLine.revaluation_id == revaluation.id)
            .order_by(FxRevaluationLine.item_number)
        )
    )
    assert [r.item_number for r in rows] == [1, 2, 3]
    assert [r.item_kind for r in rows] == ["bank", "debtor", "creditor"]
    labels = [b["item"].lower() for b in BALANCES]
    for row, label, bar_lines in zip(rows, labels, ((1, 2), (3, 4), (6, 5)), strict=True):
        assert row.revalued_minor == FIGURES[f"{label}_revalued_minor"] * (
            -1 if label == "e3" else 1
        )
        assert row.adjustment_minor == FIGURES[f"{label}_unrealised_fx_minor"]
        assert row.closing_rate == CLOSING_RATE
        assert (row.item_journal_line_number, row.fx_journal_line_number) == bar_lines
    assert rows[0].bank_account_id is not None
    assert rows[1].customer_invoice_id is not None and rows[1].supplier_invoice_id is None
    assert rows[2].supplier_invoice_id is not None and rows[2].customer_invoice_id is None
    audit = fx.session.scalars(
        select(AuditLog).where(AuditLog.entity_type == "fx_revaluation")
    ).all()
    assert [a.action for a in audit] == ["fx_revaluation.prepared"]
    assert audit[0].actor_user_id == fx.preparer and audit[0].entity_id == str(revaluation.id)


def test_prepare_changes_no_ledger_balance_until_approved(fx):
    build_bar_e_ledger(fx)
    before = [
        (i.transaction_balance_minor, i.carrying_minor)
        for i in monetary_items(fx.session, fx.mcuk, AS_AT)
    ]
    prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, fx.period(AS_AT).id)
    after = [
        (i.transaction_balance_minor, i.carrying_minor)
        for i in monetary_items(fx.session, fx.mcuk, AS_AT)
    ]
    assert before == after


# --- approve, SoD, stale, reject --------------------------------------------------------------


def test_the_preparer_cannot_approve_and_a_second_user_posts_e_j1_unchanged(fx):
    revaluation = _prepared(fx)
    session = fx.session
    lines_before = [
        (ln.line_number, ln.account_id, ln.side, ln.currency_code, ln.transaction_amount_minor,
         ln.exchange_rate, ln.functional_amount_minor, ln.counterparty_code, ln.reference)
        for ln in _journal_lines(fx, revaluation.journal_id)
    ]  # fmt: skip
    error = _error(lambda: approve_fx_revaluation(session, fx.preparer, revaluation.id))
    assert (error.code, error.http_status) == ("segregation_of_duties", 403)
    session.refresh(revaluation)
    assert revaluation.status == "proposed"

    approve_fx_revaluation(session, fx.approver, revaluation.id)
    session.commit()
    journal = session.get(JournalHeader, revaluation.journal_id)
    assert revaluation.status == "posted" and journal.status == "posted"
    assert revaluation.approved_by_user_id == fx.approver != revaluation.prepared_by_user_id
    assert revaluation.approved_at is not None and journal.approved_by_user_id == fx.approver
    lines_after = [
        (ln.line_number, ln.account_id, ln.side, ln.currency_code, ln.transaction_amount_minor,
         ln.exchange_rate, ln.functional_amount_minor, ln.counterparty_code, ln.reference)
        for ln in _journal_lines(fx, journal.id)
    ]  # fmt: skip
    assert lines_after == lines_before
    assert journal.total_debit_minor == FIGURES["journal_total_dr_eq_cr_minor"]

    # The ledger now carries 1020 / E2 / E3 at the revalued amounts; the EUR balances are unchanged.
    items = monetary_items(fx.session, fx.mcuk, AS_AT)
    for item, bar in zip(items, BALANCES, strict=True):
        label = bar["item"].lower()
        revalued = FIGURES[f"{label}_revalued_minor"]
        assert abs(item.carrying_minor) == revalued, label
        assert (item.carrying_minor > 0) == (bar["gbp_carrying_side"] == "Dr"), label
        eur_key = next(k for k in bar if k.endswith("_balance_minor") and "carrying" not in k)
        assert item.transaction_balance_minor == _signed(
            bar, eur_key, eur_key.replace("_minor", "_side")
        )
    assert _balance(fx, "1020", "EUR")[1] == FIGURES["e1_revalued_minor"]
    unrealised = _balance(fx, "7200", "GBP")[1]
    assert unrealised == -FIGURES["net_unrealised_fx_7200_minor"]  # net credit
    actions = [
        a.action
        for a in session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "fx_revaluation").order_by(AuditLog.id)
        )
    ]
    assert actions == [
        "fx_revaluation.prepared",
        "fx_revaluation.approved",
        "fx_revaluation.posted",
    ]

    # A posted revaluation is not repeated: preview lists every item with no adjustment.
    again = preview_fx_revaluation(session, fx.mcuk, fx.period(AS_AT).id)
    assert len(again.items) == len(BALANCES) and again.items_revalued == 0
    assert again.lines == [] and again.net_unrealised_minor == 0


def test_a_second_revaluation_of_the_same_period_is_refused(fx):
    revaluation = _prepared(fx)
    period = fx.period(AS_AT)
    error = _error(lambda: prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, period.id))
    assert (error.code, error.http_status) == ("revaluation_exists", 409)
    assert error.extra["revaluation_number"] == revaluation.revaluation_number
    approve_fx_revaluation(fx.session, fx.approver, revaluation.id)
    error = _error(lambda: prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, period.id))
    assert error.code == "revaluation_exists"


def test_a_balance_that_changed_since_preparation_makes_approval_stale(fx):
    revaluation = _prepared(fx)
    supplier = dimension(fx_world.journals("H")["BF-J1"], "supplier")
    fx_world.post_foreign(
        fx, "2100", "Cr", 100_000, date(2026, 10, 25), "0.8660",
        counterparty=("supplier", supplier), reference="BF-LATE-1",
    )  # fmt: skip
    error = _error(lambda: approve_fx_revaluation(fx.session, fx.approver, revaluation.id))
    assert (error.code, error.http_status) == ("revaluation_stale", 409)
    fx.session.refresh(revaluation)
    assert revaluation.status == "proposed"
    assert fx.session.get(JournalHeader, revaluation.journal_id).status == "pending_approval"
    # Reject and prepare again: the new revaluation covers the new item (number 02).
    reject_fx_revaluation(fx.session, fx.approver, revaluation.id, "Balances changed")
    second = prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, fx.period(AS_AT).id)
    assert second.revaluation_number.endswith("-02") and second.items_count == len(BALANCES) + 1
    approve_fx_revaluation(fx.session, fx.approver, second.id)
    assert second.status == "posted"


def test_the_reject_path_rejects_the_journal_and_allows_a_new_proposal(fx):
    revaluation = _prepared(fx)
    session = fx.session
    error = _error(lambda: reject_fx_revaluation(session, fx.approver, revaluation.id, "no"))
    assert (error.code, error.http_status) == ("invalid_reason", 422)
    error = _error(
        lambda: reject_fx_revaluation(session, fx.preparer, revaluation.id, "Wrong rate")
    )
    assert (error.code, error.http_status) == ("segregation_of_duties", 403)
    reject_fx_revaluation(session, fx.approver, revaluation.id, "  Wrong period selected  ")
    session.commit()
    journal = session.get(JournalHeader, revaluation.journal_id)
    assert revaluation.status == "rejected" and journal.status == "rejected"
    assert revaluation.rejected_by_user_id == fx.approver
    assert revaluation.rejection_reason == "Wrong period selected"
    assert session.scalar(select(func.count()).select_from(LedgerEntry).where(
        LedgerEntry.journal_id == journal.id)) == 0  # fmt: skip
    error = _error(lambda: approve_fx_revaluation(session, fx.approver, revaluation.id))
    assert (error.code, error.http_status) == ("invalid_status", 409)
    assert _error(
        lambda: reject_fx_revaluation(session, fx.approver, revaluation.id, "Again no")
    ).code == ("invalid_status")
    again = prepare_fx_revaluation(session, fx.preparer, fx.mcuk, fx.period(AS_AT).id)
    assert again.status == "proposed" and again.id != revaluation.id
    actions = [
        a.action
        for a in session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "fx_revaluation").order_by(AuditLog.id)
        )
    ]
    assert actions == [
        "fx_revaluation.prepared",
        "fx_revaluation.rejected",
        "fx_revaluation.prepared",
    ]


# --- realised FX register (scenario A and the EUR 2m receipt) ------------------------------------


def test_the_realised_fx_register_traces_a_j2_and_ties_to_the_ledger(fx):
    build_bar_e_ledger(fx)
    a, a_figures = scenario("A")["inputs"], scenario("A")["expected"]["figures"]
    k_figures = scenario("day5-eur-2m-contract")["expected"]["figures"]
    october_start = date.fromisoformat(scenario("H")["inputs"]["period"]["start"])
    register = realised_fx_register(fx.session, fx.mcuk, october_start, AS_AT)
    assert register.functional_currency == "GBP"
    traced = [row for row in register.rows if row.traced]
    (a_row,) = traced
    assert a_row.settlement_type == "ap_payment" and a_row.settlement_number == a["payment"]["id"]
    assert a_row.counterparty_code == a["supplier"]["code"]
    assert a_row.document_numbers == (a["supplier_invoice"]["id"],)
    assert a_row.currency_code == a["supplier_invoice"]["currency"]
    assert a_row.transaction_amount_minor == a["supplier_invoice"]["amount_minor"]
    assert a_row.carrying_cleared_minor == a_figures["invoice_gbp_at_0_8650_minor"]
    assert a_row.functional_settled_minor == a_figures["gbp_paid_at_0_8700_minor"]
    assert a_row.realised_fx_minor == a_row.settlement_realised_fx_minor
    assert a_row.realised_fx_minor == a_figures["realised_fx_minor"]  # a loss: negative
    assert a_row.journal_source == "ap_payment" and a_row.journal_number.startswith("AP-UK-")
    # K-J2's 7100 line is in the register (this test posts it directly, so it has no settlement).
    (k_row,) = [row for row in register.rows if not row.traced]
    assert k_row.journal_source == "ar_receipt" and k_row.settlement_id is None
    assert k_row.realised_fx_minor == k_figures["realised_fx_minor"]  # a gain: positive
    assert [row.gl_date for row in register.rows] == sorted(row.gl_date for row in register.rows)
    assert register.total_minor == a_figures["realised_fx_minor"] + k_figures["realised_fx_minor"]
    assert register.ledger_movement_minor == register.total_minor
    assert register.difference_minor == 0
    # Ranges and entities that hold no 7100 line.
    empty = realised_fx_register(fx.session, fx.mcuk, date(2026, 11, 1), date(2026, 11, 30))
    assert empty.rows == [] and empty.total_minor == empty.ledger_movement_minor == 0
    assert _error(lambda: realised_fx_register(fx.session, fx.mcuk, AS_AT, october_start)).code == (
        "invalid_range"
    )
    assert _error(lambda: realised_fx_register(fx.session, 999_999, october_start, AS_AT)).code == (
        "not_found"
    )
