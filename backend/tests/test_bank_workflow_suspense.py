"""Suspense register and clearance (piece P2), on non-bar data.

A small synthetic statement (no ledger lines) gives two suspense items by an approved suspense
adjustment: BT-9002 a payment of 20.00 (amount -2000) and BT-9003 a receipt of 5.00 (+500). The
bar's own item (S05) is only checked to stay clearable after sign-off.
"""

from datetime import date

import ap_world
import bank_world
import gl_world
import pytest
import test_bank_workflow_helpers as flow
from sqlalchemy import select
from test_bank_workflow import _second_account, refused, small_reconciliation

from app.engines.banking import adjustments, suspense
from app.models import (
    AuditLog,
    BankTransaction,
    ChartOfAccount,
    Customer,
    FinancialPeriod,
    JournalHeader,
    JournalLine,
    SuspenseItem,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon
closed_template = flow.closed_template
closed = flow.closed

OPENED = date(2026, 10, 31)


@pytest.fixture
def small(recon):
    """The bar world plus a second account's small reconciliation with both suspense items open."""
    rec = small_reconciliation(recon, account=_second_account(recon))
    adjustment = adjustments.propose_adjustment(recon.session, recon.harriet, rec, "suspense")
    adjustments.approve_adjustment(recon.session, recon.richard, rec, adjustment.id)
    recon.items = {
        bank_txn_id: item
        for item, bank_txn_id in recon.session.execute(
            select(SuspenseItem, BankTransaction.bank_txn_id)
            .join(BankTransaction, BankTransaction.id == SuspenseItem.bank_transaction_id)
            .where(SuspenseItem.session_id == rec.id)
        )
    }
    return recon


def _data(**overrides):
    data = {"account_code": "6700", "gl_date": "2026-10-31", "reason": "Insurance direct debit"}
    data.update(overrides)
    return data


def _code(bw, account_id):
    return bw.session.get(ChartOfAccount, account_id).code


def test_an_approved_suspense_adjustment_opens_one_item_per_row(small):
    assert set(small.items) == {"BT-9002", "BT-9003"}
    paid, received = small.items["BT-9002"], small.items["BT-9003"]
    assert (paid.amount_minor, received.amount_minor) == (-2000, 500)
    for item in small.items.values():
        assert item.status == "open" and item.opened_on == OPENED
        assert item.currency_code == "GBP" and item.company_id == small.mcuk
        assert item.session_id == small.rec.id and item.clearing_journal_id is None
        journal = small.session.get(JournalHeader, item.journal_id)
        assert journal.source == "bank_suspense" and journal.status == "posted"


def test_prepare_clearance_records_target_date_reason_and_preparer(small):
    item = small.items["BT-9002"]
    prepared = suspense.prepare_clearance(small.session, small.harriet, item.id, _data())
    assert prepared.status == "pending_clearance"
    assert _code(small, prepared.clearing_account_id) == "6700"
    assert prepared.clearing_gl_date == date(2026, 10, 31)
    assert prepared.clearing_reason == "Insurance direct debit"
    assert prepared.clearance_prepared_by_user_id == small.harriet
    assert prepared.clearance_prepared_at is not None and prepared.clearing_journal_id is None
    row = small.session.scalars(
        select(AuditLog).where(AuditLog.action == "suspense_item.prepared")
    ).one()
    assert row.actor_user_id == small.harriet and row.entity_id == str(item.id)
    with refused("invalid_status", 409):
        suspense.prepare_clearance(small.session, small.harriet, item.id, _data())


def _clear(bw, item, **overrides):
    suspense.prepare_clearance(bw.session, bw.harriet, item.id, _data(**overrides))
    return suspense.approve_clearance(bw.session, bw.richard, item.id)


def _journal_lines(bw, journal_id):
    codes = dict(bw.session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    return [
        (
            codes[line.account_id],
            line.side,
            line.currency_code,
            line.transaction_amount_minor,
            line.functional_amount_minor,
            line.bank_ref,
        )
        for line in bw.session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal_id)
            .order_by(JournalLine.line_number)
        )
    ]


def test_clearing_a_payment_debits_the_target_and_credits_suspense(small):
    item = _clear(small, small.items["BT-9002"])
    assert item.status == "cleared" and item.clearance_approved_by_user_id == small.richard
    journal = small.session.get(JournalHeader, item.clearing_journal_id)
    assert journal.source == "suspense_clearance" and journal.status == "posted"
    assert journal.journal_number.startswith("BK-UK-2026-10-")
    assert journal.gl_date == date(2026, 10, 31)
    assert journal.prepared_by_user_id == small.harriet
    assert journal.approved_by_user_id == small.richard
    assert journal.total_debit_minor == journal.total_credit_minor == 2000
    assert _journal_lines(small, journal.id) == [
        ("6700", "Dr", "GBP", 2000, 2000, "BT-9002"),
        ("2900", "Cr", "GBP", 2000, 2000, "BT-9002"),
    ]


def test_clearing_a_receipt_debits_suspense_and_credits_the_target(small):
    customer = small.session.scalars(
        select(Customer.code).where(Customer.company_id == small.mcuk)
    ).first()
    item = _clear(
        small,
        small.items["BT-9003"],
        account_code="1100",
        counterparty_type="customer",
        counterparty_code=customer,
        gl_date="2026-10-31",
    )
    journal = small.session.get(JournalHeader, item.clearing_journal_id)
    assert _journal_lines(small, journal.id) == [
        ("2900", "Dr", "GBP", 500, 500, "BT-9003"),
        ("1100", "Cr", "GBP", 500, 500, "BT-9003"),
    ]
    credit = small.session.scalars(
        select(JournalLine).where(JournalLine.journal_id == journal.id, JournalLine.side == "Cr")
    ).one()
    assert (credit.counterparty_type, credit.counterparty_code) == ("customer", customer)
    cleared = small.session.scalars(
        select(AuditLog).where(AuditLog.action == "suspense_item.cleared")
    ).one()
    assert cleared.actor_user_id == small.richard


def test_the_clearance_approver_must_be_a_different_user(small):
    item = small.items["BT-9002"]
    suspense.prepare_clearance(small.session, small.harriet, item.id, _data())
    with refused("segregation_of_duties", 403):
        suspense.approve_clearance(small.session, small.harriet, item.id)
    assert item.status == "pending_clearance" and item.clearing_journal_id is None
    assert (
        small.session.scalars(
            select(JournalHeader).where(JournalHeader.source == "suspense_clearance")
        ).all()
        == []
    )
    suspense.approve_clearance(small.session, small.richard, item.id)
    assert item.status == "cleared"
    with refused("invalid_status", 409):
        suspense.approve_clearance(small.session, small.richard, item.id)


def test_a_rejected_clearance_returns_the_item_to_open(small):
    item = small.items["BT-9002"]
    with refused("invalid_status", 409):  # nothing prepared yet
        suspense.reject_clearance(small.session, small.richard, item.id, "not insurance")
    suspense.prepare_clearance(small.session, small.harriet, item.id, _data())
    with refused("invalid_reason"):
        suspense.reject_clearance(small.session, small.richard, item.id, "x")
    suspense.reject_clearance(small.session, small.richard, item.id, "not insurance")
    assert item.status == "open"
    assert item.clearing_account_id is None and item.clearing_gl_date is None
    assert item.clearing_reason is None and item.clearance_prepared_by_user_id is None
    rejected = small.session.scalars(
        select(AuditLog).where(AuditLog.action == "suspense_item.rejected")
    ).one()
    assert "not insurance" in rejected.detail_json and rejected.actor_user_id == small.richard
    # It can be prepared again, to another account, and cleared.
    assert _clear(small, item, account_code="6300", reason="Utilities, October").status == "cleared"


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"account_code": "2900"}, "invalid_clearing_account"),
        ({"account_code": "1010"}, "invalid_clearing_account"),
        ({"account_code": "1011"}, "invalid_clearing_account"),
        ({"account_code": "9999"}, "unknown_account"),
        ({"account_code": None}, "invalid_text"),
        ({"account_code": "1100"}, "counterparty_required"),
        ({"account_code": "2100"}, "counterparty_required"),
        ({"account_code": "6700", "counterparty_code": "SUP-X"}, "counterparty_required"),
        ({"reason": "no"}, "invalid_reason"),
        ({"reason": None}, "invalid_reason"),
        ({"gl_date": "31/10/2026"}, "invalid_date"),
        ({"gl_date": None}, "invalid_date"),
        ({"gl_date": "2026-10-30"}, "invalid_gl_date"),
    ],
)
def test_clearance_targets_dates_and_reasons_are_validated(small, overrides, code):
    item = small.items["BT-9002"]
    with refused(code):
        suspense.prepare_clearance(small.session, small.harriet, item.id, _data(**overrides))
    assert item.status == "open"


def test_an_inactive_target_and_a_closed_period_are_refused(small):
    item = small.items["BT-9002"]
    small.session.scalars(
        select(ChartOfAccount).where(ChartOfAccount.code == "6300")
    ).one().is_active = False
    small.session.flush()
    with refused("account_inactive", 422):
        suspense.prepare_clearance(
            small.session, small.harriet, item.id, _data(account_code="6300")
        )
    period = small.session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == small.mcuk,
            FinancialPeriod.start_date == date(2026, 10, 1),
        )
    ).one()
    period.status = "closed"
    small.session.flush()
    with refused("period_not_open", 409):
        suspense.prepare_clearance(small.session, small.harriet, item.id, _data())


def test_unknown_suspense_items_are_not_found(small):
    with refused("not_found", 404):
        suspense.prepare_clearance(small.session, small.harriet, 10**9, _data())
    with refused("not_found"):
        suspense.approve_clearance(small.session, small.richard, 10**9)


def test_the_bars_own_suspense_item_stays_open_for_clearing_after_sign_off(closed):
    (item,) = closed.session.scalars(select(SuspenseItem)).all()
    assert item.status == "open"
    suspense.prepare_clearance(
        closed.session, closed.harriet, item.id, _data(reason="To be traced")
    )
    assert item.status == "pending_clearance"
    suspense.reject_clearance(closed.session, closed.richard, item.id, "not yet identified")
    assert item.status == "open"
