"""Day 5 P4: FX transactions, conversions and same-currency transfers (AC10, AC14, AC15)."""

import ap_world
import gl_world
import pytest
import treasury_world as tw
from sqlalchemy import select

from app.engines.errors import DocumentError
from app.engines.fx.realised import realised_fx_register
from app.engines.ledger.service import JournalError
from app.engines.treasury import (
    approve_fx_transaction,
    create_fx_transaction,
    get_fx_transaction,
    list_fx_transactions,
    preview_fx_transaction,
    reject_fx_transaction,
)
from app.models import (
    AuditLog,
    BankAccount,
    ChartOfAccount,
    FxTransaction,
    JournalHeader,
    JournalLine,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

RATES = ap_world.bar_rates()
OCT = [d for d, _ in RATES if (d.year, d.month) == (RATES[-1][0].year, RATES[-1][0].month)]
FUND_DAY, TRADE_DAY = OCT[0], OCT[-1]
CLOSED_DAY = max(d for d, _ in RATES if d < FUND_DAY)  # a bar rate date in a closed period
PREPARER, APPROVER = "harriet.lowe", "richard.ashworth"
EUR_FUNDS, GBP_FUNDS = 100_000_000, 100_000_000


def _no_rate_day():
    rate_days = {d for d, _ in RATES}
    return next(
        FUND_DAY.replace(day=n) for n in range(2, 28) if FUND_DAY.replace(day=n) not in rate_days
    )


def _world(ap):
    """GBP and EUR bank accounts of MCUK, each funded (manual journals) before the trade day."""
    gbp, eur = tw.gbp_bank(ap), tw.eur_bank(ap)
    tw.fund(ap, gbp, GBP_FUNDS, FUND_DAY)
    tw.fund(ap, eur, EUR_FUNDS, FUND_DAY)
    return gbp, eur


def _request(ap, sell, buy, sell_amount, buy_amount, on=TRADE_DAY, **extra):
    return {
        "company_id": ap.mcuk,
        "trade_date": on,
        "sell_bank_account_id": sell.id,
        "sell_amount_minor": sell_amount,
        "buy_bank_account_id": buy.id,
        "buy_amount_minor": buy_amount,
        **extra,
    }


def _eur_to_gbp_amounts(sell_eur: int, delta: int = 0) -> tuple[int, int]:
    """(sell amount, GBP buy amount) so that the functional difference is `delta`, from the rates
    of the trade day (independent HALF_UP)."""
    rate = tw.rate_on(TRADE_DAY)
    return sell_eur, tw.half_up(sell_eur, rate) + delta


def _refused(ap, code, data, status=None):
    with pytest.raises(DocumentError) as raised:
        create_fx_transaction(ap.session, ap.u(PREPARER), data)
    assert raised.value.code == code, raised.value.message
    if status:
        assert raised.value.http_status == status
    return raised.value


def _journal_lines(ap, journal_id):
    codes = dict(ap.session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    rows = ap.session.scalars(
        select(JournalLine)
        .where(JournalLine.journal_id == journal_id)
        .order_by(JournalLine.line_number)
    ).all()
    return [
        (
            row.line_number,
            codes[row.account_id],
            row.side,
            row.currency_code,
            row.transaction_amount_minor,
            row.exchange_rate,
            row.functional_amount_minor,
            row.reference,
        )
        for row in rows
    ]


# --- gain, loss, no difference ------------------------------------------------------------------


@pytest.mark.parametrize("delta", [5_000, -2_500])
def test_a_conversion_posts_buy_sell_and_realised_fx(ap, delta):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(10_000_000, delta)
    record = create_fx_transaction(
        ap.session, ap.u(PREPARER), _request(ap, eur, gbp, sell, buy, reference="Pay UK subs")
    )
    assert record.status == "pending_approval" and record.journal_id is None
    assert record.transaction_number == f"FXT-UK-{TRADE_DAY.year}-0001"
    assert (record.sell_currency, record.buy_currency) == ("EUR", "GBP")
    assert (record.sell_rate, record.buy_rate) == (tw.rate_on(TRADE_DAY), "1.0000")
    assert record.realised_fx_minor == delta and record.reference == "Pay UK subs"
    assert not ap.session.scalars(
        select(JournalHeader).where(JournalHeader.source == "fx_conversion")
    ).all()  # nothing is posted before approval

    approved = approve_fx_transaction(ap.session, ap.u(APPROVER), record.id)
    assert approved.status == "posted" and approved.approved_by_user_id == ap.u(APPROVER)
    journal = ap.session.get(JournalHeader, approved.journal_id)
    assert (journal.source, journal.source_reference) == (
        "fx_conversion",
        record.transaction_number,
    )
    assert journal.status == "posted" and journal.gl_date == TRADE_DAY
    assert journal.journal_number.startswith("FX-UK-")
    assert journal.prepared_by_user_id == ap.u(PREPARER) and journal.approved_by_user_id == ap.u(
        APPROVER
    )
    sold_functional = tw.half_up(sell, tw.rate_on(TRADE_DAY))
    expected = [
        (1, "1010", "Dr", "GBP", buy, "1.0000", buy, record.transaction_number),
        (
            2,
            "1020",
            "Cr",
            "EUR",
            sell,
            tw.rate_on(TRADE_DAY),
            sold_functional,
            record.transaction_number,
        ),
        (
            3,
            "7100",
            "Cr" if delta > 0 else "Dr",
            "GBP",
            abs(delta),
            "1.0000",
            abs(delta),
            record.transaction_number,
        ),
    ]
    assert _journal_lines(ap, journal.id) == expected
    assert journal.total_debit_minor == journal.total_credit_minor

    # the realised-FX register traces it and agrees with the ledger's 7100
    register = realised_fx_register(ap.session, ap.mcuk, FUND_DAY, TRADE_DAY)
    (row,) = register.rows
    assert (row.settlement_type, row.settlement_number) == (
        "fx_transaction",
        record.transaction_number,
    )
    assert row.realised_fx_minor == delta == row.settlement_realised_fx_minor
    assert row.carrying_cleared_minor == sold_functional
    assert row.functional_settled_minor == buy
    assert register.difference_minor == 0

    actions = [
        a.action
        for a in ap.session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "fx_transaction")
        )
    ]
    assert actions == [
        "fx_transaction.prepared",
        "fx_transaction.approved",
        "fx_transaction.posted",
    ]


def test_no_realised_line_when_the_functional_amounts_agree(ap):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(10_000_000)
    record = create_fx_transaction(ap.session, ap.u(PREPARER), _request(ap, eur, gbp, sell, buy))
    assert record.realised_fx_minor == 0
    approve_fx_transaction(ap.session, ap.u(APPROVER), record.id)
    lines = _journal_lines(ap, record.journal_id)
    assert [line[1] for line in lines] == ["1010", "1020"]
    assert not any(line[1] == "7100" for line in lines)


def test_a_gbp_to_eur_conversion_credits_gbp_and_debits_eur(ap):
    gbp, eur = _world(ap)
    buy_eur = 5_000_000
    sell_gbp = tw.half_up(buy_eur, tw.rate_on(TRADE_DAY)) + 700  # sells 7p more than it buys
    record = create_fx_transaction(
        ap.session, ap.u(PREPARER), _request(ap, gbp, eur, sell_gbp, buy_eur)
    )
    assert record.realised_fx_minor == -700
    approve_fx_transaction(ap.session, ap.u(APPROVER), record.id)
    lines = _journal_lines(ap, record.journal_id)
    assert [(line[1], line[2], line[3]) for line in lines] == [
        ("1020", "Dr", "EUR"),
        ("1010", "Cr", "GBP"),
        ("7100", "Dr", "GBP"),
    ]
    assert lines[2][6] == 700


def test_a_same_currency_transfer_has_no_fx(ap):
    gbp, _ = _world(ap)
    other = ap_world.add_bank_account(
        ap.session, ap.mcuk, code="BA-UK-GBP-02", currency="GBP", gl_code="1011"
    )
    record = create_fx_transaction(
        ap.session, ap.u(PREPARER), _request(ap, gbp, other, 250_000, 250_000)
    )
    assert record.realised_fx_minor == 0 and record.sell_rate == record.buy_rate == "1.0000"
    approve_fx_transaction(ap.session, ap.u(APPROVER), record.id)
    lines = _journal_lines(ap, record.journal_id)
    assert [(line[1], line[2], line[6]) for line in lines] == [
        ("1011", "Dr", 250_000),
        ("1010", "Cr", 250_000),
    ]


def test_a_foreign_same_currency_transfer_needs_no_realised_line(ap):
    _, eur = _world(ap)
    other = ap_world.add_bank_account(
        ap.session, ap.mcuk, code="BA-UK-EUR-02", currency="EUR", gl_code="1021"
    )
    record = create_fx_transaction(
        ap.session, ap.u(PREPARER), _request(ap, eur, other, 777_777, 777_777)
    )
    assert record.realised_fx_minor == 0
    approve_fx_transaction(ap.session, ap.u(APPROVER), record.id)
    lines = _journal_lines(ap, record.journal_id)
    assert len(lines) == 2 and lines[0][6] == lines[1][6] == tw.half_up(
        777_777, tw.rate_on(TRADE_DAY)
    )


def test_the_preview_saves_nothing_and_matches_the_record(ap):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(10_000_000, 1_000)
    preview = preview_fx_transaction(ap.session, _request(ap, eur, gbp, sell, buy))
    assert preview.realised_fx_minor == 1_000 and not preview.is_transfer
    assert (preview.sell_balance_minor, preview.sell_currency) == (EUR_FUNDS, "EUR")
    assert [(line.account_code, line.side) for line in preview.lines] == [
        ("1010", "Dr"),
        ("1020", "Cr"),
        ("7100", "Cr"),
    ]
    assert preview.total_debit_minor == preview.total_credit_minor
    assert list_fx_transactions(ap.session)[1] == 0
    record = create_fx_transaction(ap.session, ap.u(PREPARER), _request(ap, eur, gbp, sell, buy))
    assert record.realised_fx_minor == preview.realised_fx_minor


def test_numbers_run_on_and_lists_filter(ap):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(1_000_000)
    first = create_fx_transaction(ap.session, ap.u(PREPARER), _request(ap, eur, gbp, sell, buy))
    second = create_fx_transaction(ap.session, ap.u(PREPARER), _request(ap, eur, gbp, sell, buy))
    assert second.transaction_number.endswith("0002")
    reject_fx_transaction(ap.session, ap.u(APPROVER), first.id, "Wrong account")
    rows, total = list_fx_transactions(ap.session, [ap.mcuk], status="pending_approval")
    assert total == 1 and rows[0].id == second.id
    assert list_fx_transactions(ap.session, [ap.company_ids["MIEG"]]) == ([], 0)
    assert get_fx_transaction(ap.session, first.id).status == "rejected"
    with pytest.raises(DocumentError) as raised:
        get_fx_transaction(ap.session, 9999)
    assert raised.value.http_status == 404


# --- refusals -----------------------------------------------------------------------------------


def test_insufficient_funds_names_the_balance(ap):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(EUR_FUNDS + 1)
    error = _refused(ap, "insufficient_funds", _request(ap, eur, gbp, sell, buy))
    assert error.extra["balance_minor"] == EUR_FUNDS and error.extra["required_minor"] == sell
    # exactly the balance is fine
    sell, buy = _eur_to_gbp_amounts(EUR_FUNDS)
    create_fx_transaction(ap.session, ap.u(PREPARER), _request(ap, eur, gbp, sell, buy))


def test_the_balance_is_taken_at_the_trade_date(ap):
    gbp, eur = tw.gbp_bank(ap), tw.eur_bank(ap)
    earlier = OCT[1]
    tw.fund(ap, gbp, GBP_FUNDS, TRADE_DAY)  # the pounds arrive on the last day only
    buy_eur = 100_000
    sell_gbp = tw.half_up(buy_eur, tw.rate_on(earlier))
    error = _refused(
        ap, "insufficient_funds", _request(ap, gbp, eur, sell_gbp, buy_eur, on=earlier)
    )
    assert error.extra["balance_minor"] == 0
    sell_gbp = tw.half_up(buy_eur, tw.rate_on(TRADE_DAY))
    create_fx_transaction(ap.session, ap.u(PREPARER), _request(ap, gbp, eur, sell_gbp, buy_eur))


def test_pending_conversions_do_not_reserve_funds_and_posted_ones_use_them(ap):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(EUR_FUNDS)
    first = create_fx_transaction(ap.session, ap.u(PREPARER), _request(ap, eur, gbp, sell, buy))
    approve_fx_transaction(ap.session, ap.u(APPROVER), first.id)
    _refused(ap, "insufficient_funds", _request(ap, eur, gbp, sell, buy))


def test_input_refusals(ap):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(1_000_000)
    _refused(ap, "same_bank_account", _request(ap, eur, eur, sell, sell))
    other = ap_world.add_bank_account(
        ap.session, ap.mcuk, code="BA-UK-GBP-02", currency="GBP", gl_code="1011"
    )
    _refused(ap, "transfer_amounts_differ", _request(ap, gbp, other, 5_000, 5_001))
    for amount in (0, -1, 1.5, True, None):
        _refused(ap, "invalid_amount", _request(ap, eur, gbp, amount, buy))
        _refused(ap, "invalid_amount", _request(ap, eur, gbp, sell, amount))
    _refused(ap, "invalid_date", _request(ap, eur, gbp, sell, buy, on="31/10/2026"))
    _refused(
        ap,
        "unknown_bank_account",
        _request(ap, eur, gbp, sell, buy) | {"sell_bank_account_id": 9999},
    )
    _refused(
        ap,
        "unknown_bank_account",
        _request(ap, eur, gbp, sell, buy) | {"buy_bank_account_id": None},
    )
    _refused(ap, "invalid_text", _request(ap, eur, gbp, sell, buy, reference="x" * 51))
    with pytest.raises(DocumentError) as raised:
        create_fx_transaction(ap.session, 99999, _request(ap, eur, gbp, sell, buy))
    assert raised.value.code == "unknown_user"
    with pytest.raises(DocumentError) as raised:
        create_fx_transaction(
            ap.session, ap.u(PREPARER), _request(ap, eur, gbp, sell, buy) | {"company_id": 999}
        )
    assert raised.value.http_status == 404


def test_a_bank_account_of_another_company_or_an_inactive_one_is_refused(ap):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(1_000_000)
    mieg_bank = ap.session.scalars(
        select(BankAccount).where(BankAccount.company_id == ap.company_ids["MIEG"])
    ).first()
    _refused(ap, "unknown_bank_account", _request(ap, eur, mieg_bank, sell, buy))
    _refused(ap, "unknown_bank_account", _request(ap, mieg_bank, gbp, sell, buy))
    eur.is_active = False
    ap.session.flush()
    _refused(ap, "bank_account_inactive", _request(ap, eur, gbp, sell, buy))


def test_the_period_must_be_open(ap):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(1_000_000)
    error = _refused(ap, "period_not_open", _request(ap, eur, gbp, sell, buy, on=CLOSED_DAY), 409)
    assert "closed" in error.message


def test_both_rates_must_exist_for_the_trade_date(ap):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(1_000_000)
    error = _refused(
        ap, "rate_not_found", _request(ap, eur, gbp, sell, buy, on=_no_rate_day()), 422
    )
    assert error.extra["from_currency"] == "EUR" and error.extra["to_currency"] == "GBP"


def test_a_conversion_between_two_foreign_currencies_needs_both_legs(ap):
    gbp, eur = _world(ap)
    usd = ap_world.add_bank_account(
        ap.session, ap.mcuk, code="BA-UK-USD-01", currency="USD", gl_code="1040"
    )
    sell, buy = _eur_to_gbp_amounts(1_000_000)
    error = _refused(ap, "rate_not_found", _request(ap, eur, usd, sell, 1_100_000))
    assert error.extra["from_currency"] == "USD"  # EUR leg exists, USD leg does not
    tw.foreign_rate(ap, "USD", "GBP", TRADE_DAY, "0.7900")
    record = create_fx_transaction(
        ap.session, ap.u(PREPARER), _request(ap, eur, usd, sell, 1_100_000)
    )
    sold = tw.half_up(sell, tw.rate_on(TRADE_DAY))
    bought = tw.half_up(1_100_000, "0.7900")
    assert (record.sell_rate, record.buy_rate) == (tw.rate_on(TRADE_DAY), "0.7900")
    assert record.realised_fx_minor == bought - sold


# --- workflow / SoD -----------------------------------------------------------------------------


def _pending(ap):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(1_000_000, 100)
    record = create_fx_transaction(ap.session, ap.u(PREPARER), _request(ap, eur, gbp, sell, buy))
    ap.session.commit()
    return record


def test_the_preparer_cannot_approve_or_reject(ap):
    record = _pending(ap)
    with pytest.raises(DocumentError) as raised:
        approve_fx_transaction(ap.session, ap.u(PREPARER), record.id)
    assert (raised.value.code, raised.value.http_status) == ("segregation_of_duties", 403)
    with pytest.raises(DocumentError) as raised:
        reject_fx_transaction(ap.session, ap.u(PREPARER), record.id, "I changed my mind")
    assert raised.value.code == "segregation_of_duties"
    assert record.status == "pending_approval" and record.journal_id is None


def test_reject_records_who_and_why_and_posts_nothing(ap):
    record = _pending(ap)
    for bad in ("", "no", " " * 6, None, "x" * 501):
        with pytest.raises(DocumentError) as raised:
            reject_fx_transaction(ap.session, ap.u(APPROVER), record.id, bad)
        assert raised.value.code == "invalid_reason"
    rejected = reject_fx_transaction(ap.session, ap.u(APPROVER), record.id, "Rate looks wrong")
    assert rejected.status == "rejected" and rejected.rejected_by_user_id == ap.u(APPROVER)
    assert rejected.rejection_reason == "Rate looks wrong" and rejected.journal_id is None
    assert not ap.session.scalars(
        select(JournalHeader).where(JournalHeader.source == "fx_conversion")
    ).all()
    for action in (approve_fx_transaction,):
        with pytest.raises(DocumentError) as raised:
            action(ap.session, ap.u(APPROVER), record.id)
        assert (raised.value.code, raised.value.http_status) == ("invalid_status", 409)
    with pytest.raises(DocumentError) as raised:
        reject_fx_transaction(ap.session, ap.u(APPROVER), record.id, "Again please")
    assert raised.value.code == "invalid_status"
    assert "fx_transaction.rejected" in [
        a.action
        for a in ap.session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "fx_transaction")
        )
    ]


def test_a_posted_record_cannot_be_approved_twice(ap):
    record = _pending(ap)
    approve_fx_transaction(ap.session, ap.u(APPROVER), record.id)
    with pytest.raises(DocumentError) as raised:
        approve_fx_transaction(ap.session, ap.u("james.holloway"), record.id)
    assert raised.value.code == "invalid_status"
    assert (
        ap.session.scalars(select(JournalHeader).where(JournalHeader.source == "fx_conversion"))
        .all()
        .__len__()
        == 1
    )


def test_approval_fails_when_the_period_has_closed_and_keeps_nothing(ap):
    record = _pending(ap)
    gl_world.set_period_status(ap, "MCUK", "Oct 2026", "closed")
    with pytest.raises(JournalError) as raised:
        approve_fx_transaction(ap.session, ap.u(APPROVER), record.id)
    assert raised.value.code == "period_not_open"
    ap.session.rollback()
    assert ap.session.get(FxTransaction, record.id).status == "pending_approval"
    assert not ap.session.scalars(
        select(JournalHeader).where(JournalHeader.source == "fx_conversion")
    ).all()


def test_the_database_refuses_a_preparer_approval(ap):
    from sqlalchemy.exc import IntegrityError

    record = _pending(ap)
    record.approved_by_user_id = record.prepared_by_user_id  # CHECK approver <> preparer
    with pytest.raises(IntegrityError):
        ap.session.flush()
    ap.session.rollback()


def test_funds_are_rechecked_at_approval_so_two_pending_sells_cannot_both_post(ap):
    gbp, eur = _world(ap)
    sell, buy = _eur_to_gbp_amounts(EUR_FUNDS)  # each sell takes the whole balance
    first = create_fx_transaction(ap.session, ap.u(PREPARER), _request(ap, eur, gbp, sell, buy))
    second = create_fx_transaction(ap.session, ap.u(PREPARER), _request(ap, eur, gbp, sell, buy))
    approve_fx_transaction(ap.session, ap.u(APPROVER), first.id)
    with pytest.raises(DocumentError) as raised:
        approve_fx_transaction(ap.session, ap.u(APPROVER), second.id)
    assert raised.value.code == "insufficient_funds"
    assert raised.value.extra["balance_minor"] == 0
    assert second.status == "pending_approval" and second.journal_id is None
