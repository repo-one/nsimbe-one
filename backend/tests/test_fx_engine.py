"""Day 5 P2: FX engine units (conversion, signs, positions, revaluation rules, register).

Figures here are the tests' own (not the bar's): small round amounts at rates the tests insert.
The bar's scenario E is in test_fx_bar_e.py.
"""

from datetime import date

import ap_world
import fx_world
import pytest
from fx_world import ensure_rate, post_foreign
from sqlalchemy import func, select

from app.engines import ap as ap_engine
from app.engines.ar import (
    approve_customer_invoice,
    approve_receipt,
    create_customer_invoice_draft,
    create_receipt_draft,
    submit_customer_invoice,
    submit_receipt,
)
from app.engines.errors import DocumentError
from app.engines.fx import (
    MONETARY_ACCOUNT_CODES,
    calculate_fx_position,
    calculate_unrealised_fx,
    convert_currency,
    monetary_items,
    prepare_fx_revaluation,
    preview_fx_revaluation,
    realised_fx_register,
    reject_fx_revaluation,
)
from app.engines.fx.positions import scan_monetary_items
from app.engines.fx.revaluation import _revalue, approve_fx_revaluation
from app.models import Company, FinancialPeriod, FxRevaluation, FxRevaluationLine, SupplierPayment

world_template = fx_world.world_template
ap_template = fx_world.ap_template
bank_template = fx_world.bank_template
fx_template = fx_world.fx_template
fx = fx_world.fx

OCT_START, OCT_END = date(2026, 10, 1), date(2026, 10, 31)
NOV_END = date(2026, 11, 30)
CUSTOMER_A, CUSTOMER_B = "CUS-NL-NOORD", "CUS-UK-TEST"
SUPPLIER = "SUP-DE-TEST"


def _error(call) -> DocumentError:
    with pytest.raises(DocumentError) as info:
        call()
    return info.value


def _debtor(fx, amount, rate, on=date(2026, 10, 5), customer=CUSTOMER_A, ref="REF-1", **kw):
    return post_foreign(
        fx, "1100", "Dr", amount, on, rate, counterparty=("customer", customer), reference=ref, **kw
    )


def _creditor(fx, amount, rate, on=date(2026, 10, 6), supplier=SUPPLIER, ref="CRED-1", **kw):
    return post_foreign(
        fx, "2100", "Cr", amount, on, rate, counterparty=("supplier", supplier), reference=ref, **kw
    )


def _period(fx, on=OCT_END) -> FinancialPeriod:
    return fx.period(on)


def _sides(lines) -> list[tuple[str, str]]:
    return [(line.account_code, line.side) for line in lines]


# --- convert_currency (AC2) ----------------------------------------------------------------------


def test_convert_currency_rounds_half_up_on_the_absolute_value_and_keeps_the_sign(fx):
    ensure_rate(fx, date(2027, 1, 15), "0.5000")
    day = date(2027, 1, 15)
    assert convert_currency(fx.session, 5, "EUR", "GBP", day) == ("0.5000", 3)  # 2.5 -> 3
    assert convert_currency(fx.session, 3, "EUR", "GBP", day) == ("0.5000", 2)  # 1.5 -> 2
    assert convert_currency(fx.session, 1, "EUR", "GBP", day) == ("0.5000", 1)  # 0.5 -> 1
    assert convert_currency(fx.session, -5, "EUR", "GBP", day) == ("0.5000", -3)
    assert convert_currency(fx.session, -1, "EUR", "GBP", day) == ("0.5000", -1)
    assert convert_currency(fx.session, 4, "EUR", "GBP", day) == ("0.5000", 2)
    assert convert_currency(fx.session, 0, "EUR", "GBP", day) == ("0.5000", 0)


def test_convert_currency_same_currency_is_one_and_missing_rate_names_the_pair(fx):
    assert convert_currency(fx.session, 12_345, "GBP", "GBP", date(2027, 2, 1)) == (
        "1.0000",
        12_345,
    )
    assert convert_currency(fx.session, -7, "EUR", "EUR", date(2027, 2, 1)) == ("1.0000", -7)
    error = _error(lambda: convert_currency(fx.session, 100, "USD", "GBP", date(2027, 2, 1)))
    assert (error.code, error.http_status) == ("rate_not_found", 422)
    assert "USD" in error.message and "GBP" in error.message and "2027-02-01" in error.message
    ensure_rate(fx, date(2027, 2, 2), "0.5000")
    with pytest.raises(TypeError):
        convert_currency(fx.session, 1.5, "EUR", "GBP", date(2027, 2, 2))  # type: ignore[arg-type]


# --- calculate_unrealised_fx: signs ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("balance", "carrying", "rate", "revalued", "adjustment", "meaning"),
    [
        (100_000, 80_000, "0.9000", 90_000, 10_000, "asset gain"),
        (100_000, 95_000, "0.9000", 90_000, -5_000, "asset loss"),
        (-100_000, -80_000, "0.9000", -90_000, -10_000, "liability loss (it rose)"),
        (-100_000, -95_000, "0.9000", -90_000, 5_000, "liability gain (it fell)"),
        (-100_000, -90_000, "0.9000", -90_000, 0, "no movement"),
        (0, 500, "0.9000", 0, -500, "zero balance, residual carrying cleared"),
        (0, -500, "0.9000", 0, 500, "zero balance, residual credit carrying cleared"),
        (5, 2, "0.5000", 3, 1, "exact half rounds up (2.5 -> 3)"),
        (-5, -2, "0.5000", -3, -1, "negative exact half rounds away from zero"),
    ],
)
def test_calculate_unrealised_fx_signs(balance, carrying, rate, revalued, adjustment, meaning):
    assert calculate_unrealised_fx(balance, carrying, rate) == (revalued, adjustment), meaning


# --- positions ------------------------------------------------------------------------------------


def test_monetary_account_codes_are_the_plan_list():
    assert MONETARY_ACCOUNT_CODES == (
        "1100", "1110", "1150", "1300", "2100", "2150", "2160", "2300", "2900",
    )  # fmt: skip


def test_items_are_ordered_by_account_counterparty_reference_and_skip_zero_and_gbp(fx):
    session = fx.session
    _debtor(fx, 100_000, "0.8000", customer=CUSTOMER_B, ref="Z-1")
    _debtor(fx, 100_000, "0.8000", ref="B-2")
    _debtor(fx, 100_000, "0.8000", ref="A-1")
    _creditor(fx, 100_000, "0.9000")
    post_foreign(fx, "1020", "Dr", 50_000, date(2026, 10, 7), "0.8000")
    post_foreign(fx, "1100", "Dr", 70_000, date(2026, 10, 8), "1.0000", currency="GBP",
                 counterparty=("customer", CUSTOMER_B), reference="GBP-1")  # fmt: skip
    # An item settled to zero in both amounts is not an item.
    _debtor(fx, 10_000, "0.8000", ref="GONE")
    settle = post_foreign(fx, "1100", "Cr", 10_000, date(2026, 10, 9), "0.8000",
                          counterparty=("customer", CUSTOMER_A), reference="GONE")  # fmt: skip
    assert settle.status == "posted"
    items = monetary_items(session, fx.mcuk, OCT_END)
    assert [(i.account_code, i.counterparty_code, i.reference) for i in items] == [
        ("1020", None, fx_world.EUR_BANK_CODE),
        ("1100", CUSTOMER_A, "A-1"),
        ("1100", CUSTOMER_A, "B-2"),
        ("1100", CUSTOMER_B, "Z-1"),
        ("2100", SUPPLIER, "CRED-1"),
    ]
    assert [i.item_kind for i in items] == ["bank", "debtor", "debtor", "debtor", "creditor"]
    assert [i.side for i in items] == ["asset"] * 4 + ["liability"]
    assert all(i.currency_code == "EUR" for i in items)
    assert items[-1].transaction_balance_minor == -100_000 and items[-1].carrying_minor == -90_000
    # Not posted yet at an earlier date: nothing.
    assert monetary_items(session, fx.mcuk, date(2026, 10, 4)) == []


def test_an_item_with_zero_transaction_balance_but_a_functional_residue_is_kept(fx):
    _debtor(fx, 100_000, "0.8000", ref="RES")
    # Clear the whole EUR amount at a different rate: transaction 0, carrying 5,000 left.
    post_foreign(fx, "1100", "Cr", 100_000, date(2026, 10, 9), "0.7500",
                 counterparty=("customer", CUSTOMER_A), reference="RES")  # fmt: skip
    (item,) = monetary_items(fx.session, fx.mcuk, OCT_END)
    assert (item.transaction_balance_minor, item.carrying_minor) == (0, 5_000)
    assert item.side == "asset"
    preview = preview_fx_revaluation(fx.session, fx.mcuk, _period(fx).id)
    (entry,) = preview.items
    assert (entry.revalued_minor, entry.adjustment_minor, entry.outcome) == (0, -5_000, "loss")


def test_bank_entries_in_another_currency_are_excluded_and_reported(fx):
    post_foreign(fx, "1020", "Dr", 50_000, date(2026, 10, 7), "0.8000")
    post_foreign(fx, "1020", "Dr", 7_000, date(2026, 10, 8), "1.0000", currency="GBP")
    post_foreign(fx, "1010", "Dr", 3_000, date(2026, 10, 9), "0.8000")  # EUR on the GBP account
    scan = scan_monetary_items(fx.session, fx.mcuk, OCT_END)
    (bank,) = scan.items
    assert (bank.transaction_balance_minor, bank.carrying_minor) == (50_000, 40_000)
    assert [(a.account_code, a.bank_account_code, a.currency_code) for a in scan.anomalies] == [
        ("1010", "BA-UK-GBP-01", "EUR"),
        ("1020", fx_world.EUR_BANK_CODE, "GBP"),
    ]
    gbp_on_eur = scan.anomalies[1]
    assert (gbp_on_eur.transaction_balance_minor, gbp_on_eur.carrying_minor) == (7_000, 7_000)
    assert gbp_on_eur.entries == 1 and "excluded" in gbp_on_eur.message
    preview = preview_fx_revaluation(fx.session, fx.mcuk, _period(fx).id)
    assert len(preview.anomalies) == 2 and len(preview.items) == 1


def test_position_totals_per_currency_and_a_missing_rate_is_said_not_invented(fx):
    ensure_rate(fx, date(2026, 10, 29), "0.7900", "USD", "GBP")
    _debtor(fx, 100_000, "0.8000")
    _creditor(fx, 30_000, "0.8000")
    _debtor(fx, 20_000, "0.7500", ref="USD-1", currency="USD", customer=CUSTOMER_B)
    position = calculate_fx_position(fx.session, fx.mcuk, date(2026, 10, 29))
    eur, usd = position.currencies
    assert (eur.currency_code, eur.assets_minor, eur.liabilities_minor, eur.net_minor) == (
        "EUR", 100_000, 30_000, 70_000,
    )  # fmt: skip
    assert (usd.currency_code, usd.assets_minor, usd.net_minor) == ("USD", 20_000, 20_000)
    assert usd.rate == "0.7900" and usd.net_value_minor == 15_800 and usd.note is None
    assert eur.rate is None and eur.assets_value_minor is None
    assert eur.note == "no rate for EUR to GBP on 2026-10-29"
    assert eur.carrying_net_minor == 80_000 - 24_000


# --- preview and prepare rules --------------------------------------------------------------------


def test_missing_closing_rate_stops_the_preview_naming_the_pair(fx):
    ensure_rate(fx, OCT_END, "0.9000")
    _debtor(fx, 20_000, "0.7500", ref="USD-1", currency="USD", customer=CUSTOMER_B)
    error = _error(lambda: preview_fx_revaluation(fx.session, fx.mcuk, _period(fx).id))
    assert (error.code, error.http_status) == ("rate_not_found", 422)
    assert error.extra["from_currency"] == "USD" and error.extra["to_currency"] == "GBP"
    assert "USD" in error.message and "GBP" in error.message
    assert _error(
        lambda: prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, _period(fx).id)
    ).code == ("rate_not_found")
    assert fx.session.scalar(select(func.count()).select_from(FxRevaluation)) == 0
    ensure_rate(fx, OCT_END, "0.7900", "USD", "GBP")
    assert preview_fx_revaluation(fx.session, fx.mcuk, _period(fx).id).items_revalued == 1


def test_only_an_open_period_can_be_revalued(fx):
    _debtor(fx, 100_000, "0.8000")
    period = _period(fx)
    mieg_period = fx.session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == fx.company_ids["MIEG"],
            FinancialPeriod.start_date == period.start_date,
        )
    ).one()
    error = _error(lambda: preview_fx_revaluation(fx.session, fx.mcuk, mieg_period.id))
    assert (error.code, error.http_status) == ("not_found", 404)
    assert _error(lambda: preview_fx_revaluation(fx.session, fx.mcuk, 999_999)).code == "not_found"
    assert (
        _error(lambda: preview_fx_revaluation(fx.session, 999_999, period.id)).code == "not_found"
    )
    for status in ("closed", "future"):
        period.status = status
        fx.session.flush()
        for call in (
            preview_fx_revaluation,
            lambda s, c, p: prepare_fx_revaluation(s, fx.preparer, c, p),
        ):
            error = _error(lambda call=call: call(fx.session, fx.mcuk, period.id))
            assert (error.code, error.http_status) == ("period_not_open", 409)
    period.status = "open"
    fx.session.flush()
    assert preview_fx_revaluation(fx.session, fx.mcuk, period.id).items_revalued == 1


def test_item_order_and_debit_first_pairs_for_gains_and_losses(fx):
    _debtor(fx, 100_000, "0.8000", customer=CUSTOMER_B, ref="Z-1")  # asset gain
    _debtor(fx, 100_000, "0.9000", ref="A-1")  # asset loss
    _creditor(fx, 100_000, "0.9000", ref="C-GAIN")  # liability gain (falls)
    _creditor(fx, 100_000, "0.8000", ref="C-LOSS")  # liability loss (rises)
    post_foreign(fx, "1100", "Cr", 100_000, date(2026, 10, 12), "0.8000",
                 counterparty=("customer", CUSTOMER_A), reference="OVERPAID")  # fmt: skip
    revaluation = prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, _period(fx).id)
    rows = list(
        fx.session.scalars(
            select(FxRevaluationLine)
            .where(FxRevaluationLine.revaluation_id == revaluation.id)
            .order_by(FxRevaluationLine.item_number)
        )
    )
    assert [(r.counterparty_code, r.reference) for r in rows] == [
        (CUSTOMER_A, "A-1"),
        (CUSTOMER_A, "OVERPAID"),
        (CUSTOMER_B, "Z-1"),
        (SUPPLIER, "C-GAIN"),
        (SUPPLIER, "C-LOSS"),
    ]
    assert [r.adjustment_minor for r in rows] == [-2_750, -7_250, 7_250, 2_750, -7_250]
    # Debit line first in every pair: asset gain Dr item / Cr 7200; asset loss Dr 7200 / Cr item;
    # liability loss Dr 7200 / Cr item; liability gain Dr item / Cr 7200.
    company = fx.session.get(Company, fx.mcuk)
    _items, lines, _anomalies = _revalue(fx.session, company, OCT_END)  # what the journal holds
    assert _sides(lines) == [
        ("7200", "Dr"), ("1100", "Cr"),  # A-1: asset loss
        ("7200", "Dr"), ("1100", "Cr"),  # OVERPAID: a credit balance on a debtor rises -> loss
        ("1100", "Dr"), ("7200", "Cr"),  # Z-1: asset gain
        ("2100", "Dr"), ("7200", "Cr"),  # C-GAIN: liability gain
        ("7200", "Dr"), ("2100", "Cr"),  # C-LOSS: liability loss
    ]  # fmt: skip
    assert [(r.item_journal_line_number, r.fx_journal_line_number) for r in rows] == [
        (2, 1), (4, 3), (5, 6), (7, 8), (10, 9),
    ]  # fmt: skip
    assert revaluation.items_count == 5
    assert revaluation.total_gain_minor == 7_250 + 2_750
    assert revaluation.total_loss_minor == 2_750 + 7_250 + 7_250
    assert revaluation.net_unrealised_minor == (7_250 + 2_750) - (2_750 + 7_250 + 7_250)


def test_a_zero_adjustment_item_is_listed_but_gets_no_journal_lines(fx):
    _debtor(fx, 100_000, "0.8725", ref="FLAT")  # carrying already at the closing rate
    _debtor(fx, 100_000, "0.8000", ref="MOVE")
    preview = preview_fx_revaluation(fx.session, fx.mcuk, _period(fx).id)
    flat, move = preview.items
    assert (flat.adjustment_minor, flat.outcome, flat.item_journal_line_number) == (0, "none", None)
    assert move.outcome == "gain" and (
        move.item_journal_line_number,
        move.fx_journal_line_number,
    ) == (1, 2)
    assert len(preview.lines) == 2 and preview.items_revalued == 1
    revaluation = prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, _period(fx).id)
    rows = list(
        fx.session.scalars(
            select(FxRevaluationLine)
            .where(FxRevaluationLine.revaluation_id == revaluation.id)
            .order_by(FxRevaluationLine.item_number)
        )
    )
    assert len(rows) == 2 and revaluation.items_count == 1
    assert (rows[0].item_journal_line_number, rows[0].fx_journal_line_number) == (None, None)
    assert rows[0].adjustment_minor == 0 and rows[0].revalued_minor == rows[0].carrying_minor


def test_nothing_to_revalue_is_refused(fx):
    period = _period(fx)
    assert preview_fx_revaluation(fx.session, fx.mcuk, period.id).items == []
    assert _error(
        lambda: prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, period.id)
    ).code == ("nothing_to_revalue")
    _debtor(fx, 100_000, "0.8725", ref="FLAT")
    error = _error(lambda: prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, period.id))
    assert (error.code, error.http_status) == ("nothing_to_revalue", 422)
    assert fx.session.scalar(select(func.count()).select_from(FxRevaluation)) == 0


def test_unknown_users_are_refused(fx):
    _debtor(fx, 100_000, "0.8000")
    assert _error(
        lambda: prepare_fx_revaluation(fx.session, 999_999, fx.mcuk, _period(fx).id)
    ).code == ("unknown_user")
    revaluation = prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, _period(fx).id)
    assert (
        _error(lambda: approve_fx_revaluation(fx.session, 999_999, revaluation.id)).code
        == "unknown_user"
    )
    assert (
        _error(lambda: approve_fx_revaluation(fx.session, fx.approver, 999_999)).code == "not_found"
    )


def test_approval_is_refused_when_the_period_is_no_longer_open(fx):
    _debtor(fx, 100_000, "0.8000")
    revaluation = prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, _period(fx).id)
    _period(fx).status = "closed"
    fx.session.flush()
    error = _error(lambda: approve_fx_revaluation(fx.session, fx.approver, revaluation.id))
    assert (error.code, error.http_status) == ("period_not_open", 409)
    assert revaluation.status == "proposed"


# --- ordering of periods; revaluations are not reversed -----------------------------------------


def test_next_month_measures_against_the_revalued_carrying_amount(fx):
    ensure_rate(fx, NOV_END, "0.9000")
    _debtor(fx, 1_000_000, "0.8000")
    october = prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, _period(fx).id)
    november_period = _period(fx, NOV_END)
    # A later period cannot be prepared while the earlier one is still proposed.
    error = _error(
        lambda: prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, november_period.id)
    )
    assert (error.code, error.http_status) == ("earlier_revaluation_pending", 409)
    approve_fx_revaluation(fx.session, fx.approver, october.id)
    (item,) = monetary_items(fx.session, fx.mcuk, NOV_END)
    assert (item.transaction_balance_minor, item.carrying_minor) == (1_000_000, 872_500)
    (before,) = monetary_items(fx.session, fx.mcuk, NOV_END, exclude_revaluation_dated=OCT_END)
    assert before.carrying_minor == 800_000
    november = prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, november_period.id)
    assert november.revaluation_number == "FXR-UK-2026-11-01"
    assert november.revaluation_date == NOV_END
    line = fx.session.scalars(
        select(FxRevaluationLine).where(FxRevaluationLine.revaluation_id == november.id)
    ).one()
    assert (line.carrying_minor, line.revalued_minor, line.adjustment_minor) == (
        872_500, 900_000, 27_500,
    )  # fmt: skip
    approve_fx_revaluation(fx.session, fx.approver, november.id)
    assert november.status == "posted"


def test_a_period_cannot_be_prepared_when_a_later_one_has_a_live_revaluation(fx):
    ensure_rate(fx, NOV_END, "0.9000")
    _debtor(fx, 1_000_000, "0.8000")
    november = prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, _period(fx, NOV_END).id)
    error = _error(lambda: prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, _period(fx).id))
    assert (error.code, error.http_status) == ("later_revaluation_exists", 409)
    assert error.extra["revaluation_number"] == november.revaluation_number
    # Rejecting the later one frees the order.
    reject_fx_revaluation(fx.session, fx.approver, november.id, "Prepared out of order")
    october = prepare_fx_revaluation(fx.session, fx.preparer, fx.mcuk, _period(fx).id)
    assert october.status == "proposed"


# --- realised FX register: a gain and a loss ------------------------------------------------------


def test_the_register_lists_a_gain_and_a_loss_traced_to_their_settlements(fx):
    session = fx.session
    # Loss: EUR 125,000.00 supplier invoice at 0.8650, paid at 0.8700 (AP payment).
    a_invoice = ap_world.approved_invoice(fx)
    batch = ap_world.full_batch(
        fx,
        date(2026, 10, 26),
        [{"counterparty_code": "SUP-DE-RHEIN", "payment_number": "PAY-UK-9001",
          "invoice_ids": [a_invoice.id]}],
    )  # fmt: skip
    ap_engine.release_payment_batch(session, fx.u("harriet.lowe"), batch.id)
    payment = session.scalars(select(SupplierPayment)).one()
    # Gain: EUR 10,000.00 customer invoice at 0.8650, received at 0.8700 (AR receipt).
    invoice = create_customer_invoice_draft(
        session,
        fx.u("emma.whitfield"),
        {
            "company_id": fx.mcuk,
            "customer_code": CUSTOMER_A,
            "invoice_date": "2026-10-05",
            "lines": [{"description": "Works", "project_code": "TIU", "amount_minor": 1_000_000}],
        },
    )
    submit_customer_invoice(session, fx.u("emma.whitfield"), invoice.id)
    approve_customer_invoice(session, fx.u("james.holloway"), invoice.id)
    receipt = create_receipt_draft(
        session,
        fx.u("emma.whitfield"),
        {
            "company_id": fx.mcuk,
            "customer_code": CUSTOMER_A,
            "receipt_date": "2026-10-26",
            "amount_minor": 1_000_000,
            "currency_code": "EUR",
            "payer_reference": "PAYER 1",
            "allocations": [{"invoice_id": invoice.id, "amount_minor": 1_000_000}],
        },
    )
    submit_receipt(session, fx.u("emma.whitfield"), receipt.id)
    approve_receipt(session, fx.u("richard.ashworth"), receipt.id)
    session.commit()
    assert payment.realised_fx_minor < 0 < receipt.realised_fx_minor

    register = realised_fx_register(session, fx.mcuk, OCT_START, OCT_END)
    by_type = {row.settlement_type: row for row in register.rows}
    assert set(by_type) == {"ap_payment", "ar_receipt"} and all(r.traced for r in register.rows)
    loss, gain = by_type["ap_payment"], by_type["ar_receipt"]
    assert (loss.settlement_number, loss.counterparty_type, loss.counterparty_code) == (
        "PAY-UK-9001", "supplier", "SUP-DE-RHEIN",
    )  # fmt: skip
    assert loss.document_numbers == (a_invoice.supplier_invoice_number,)
    assert (loss.currency_code, loss.transaction_amount_minor) == ("EUR", 12_500_000)
    assert loss.carrying_cleared_minor == payment.carrying_amount_minor
    assert loss.functional_settled_minor == payment.functional_paid_minor
    assert (
        loss.realised_fx_minor
        == payment.realised_fx_minor
        == loss.functional_settled_minor * -1 + loss.carrying_cleared_minor
    )
    assert (gain.settlement_number, gain.counterparty_type, gain.counterparty_code) == (
        receipt.receipt_number, "customer", CUSTOMER_A,
    )  # fmt: skip
    assert gain.document_numbers == (invoice.invoice_number,)
    assert (gain.currency_code, gain.transaction_amount_minor) == ("EUR", 1_000_000)
    assert gain.carrying_cleared_minor == 865_000 and gain.functional_settled_minor == 870_000
    assert (
        gain.realised_fx_minor
        == 5_000
        == gain.functional_settled_minor - gain.carrying_cleared_minor
    )
    assert loss.realised_fx_minor < 0 < gain.realised_fx_minor
    assert register.total_minor == loss.realised_fx_minor + gain.realised_fx_minor
    assert register.ledger_movement_minor == register.total_minor and register.difference_minor == 0
    assert {row.journal_number[:2] for row in register.rows} == {"AP", "AR"}
    # A narrower range and another company.
    only_gain = realised_fx_register(session, fx.mcuk, OCT_START, date(2026, 10, 25))
    assert only_gain.rows == [] and only_gain.total_minor == 0
    mieg = realised_fx_register(session, fx.company_ids["MIEG"], OCT_START, OCT_END)
    assert mieg.rows == [] and mieg.ledger_movement_minor == 0
