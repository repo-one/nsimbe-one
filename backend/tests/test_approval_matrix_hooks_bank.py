"""Day 9 P4 round 2: the bank adjustment and suspense clearance hooks, each run through the real
engine function at both sides of the band boundary (see `approval_hooks`), on a GBP account and on
a EUR account (the amounts are converted to the functional currency at the period-end rate)."""

from datetime import date

import ap_world
import bank_world
import gl_world
import pytest
from approval_hooks import SCENARIOS, exercise
from sqlalchemy import select
from test_bank_workflow import _second_account, small_reconciliation

from app.engines.banking import adjustments, suspense
from app.engines.fx_rates import rate_for
from app.engines.ledger.money import convert_half_up
from app.models import BankTransaction, SuspenseItem

world_template = gl_world.world_template
ap_template = ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon

ACTOR = "oliver.grant"
PERIOD_END = date(2026, 10, 31)


def _account(recon, currency):
    if currency == "gbp":
        return _second_account(recon)
    return bank_world.ensure_bank_account(
        recon, code="BA-UK-EUR-01", gl_account_code="1020", currency_code="EUR"
    )


def _functional(recon, currency, minors):
    """Independent functional total: each statement row converted HALF_UP at the period-end rate."""
    rate = "1.0000" if currency == "gbp" else rate_for(recon.session, "EUR", "GBP", PERIOD_END)
    return sum(convert_half_up(abs(m), rate) for m in minors)


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("currency", ["gbp", "eur"])
def test_bank_adjustment_hook(recon, currency, scenario):
    rec = small_reconciliation(recon, account=_account(recon, currency))
    rows = recon.session.scalars(
        select(BankTransaction).where(BankTransaction.statement_id == rec.statement_id)
    ).all()
    unmatched = [r.amount_minor for r in rows if r.bank_txn_id in ("BT-9002", "BT-9003")]
    adjustment = adjustments.propose_adjustment(recon.session, recon.harriet, rec, "suspense")
    amount = _functional(recon, currency, unmatched)
    if currency == "eur":
        assert amount != sum(abs(m) for m in unmatched)
    exercise(
        scenario,
        session=recon.session,
        company_id=recon.mcuk,
        doc_code="bank_adjustment",
        amount=amount,
        user_id=recon.u(ACTOR),
        approve=lambda uid: adjustments.approve_adjustment(recon.session, uid, rec, adjustment.id),
        status=lambda: adjustment.status,
    )


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("currency", ["gbp", "eur"])
def test_suspense_clearance_hook(recon, currency, scenario):
    rec = small_reconciliation(recon, account=_account(recon, currency))
    adjustment = adjustments.propose_adjustment(recon.session, recon.harriet, rec, "suspense")
    adjustments.approve_adjustment(recon.session, recon.richard, rec, adjustment.id)
    item = recon.session.scalars(
        select(SuspenseItem)
        .join(BankTransaction, BankTransaction.id == SuspenseItem.bank_transaction_id)
        .where(BankTransaction.bank_txn_id == "BT-9002")
    ).one()
    suspense.prepare_clearance(
        recon.session,
        recon.harriet,
        item.id,
        {"account_code": "6700", "gl_date": "2026-10-31", "reason": "Insurance direct debit"},
    )
    amount = _functional(recon, currency, [item.amount_minor])
    if currency == "eur":
        assert amount != abs(item.amount_minor)
    exercise(
        scenario,
        session=recon.session,
        company_id=recon.mcuk,
        doc_code="suspense_clearance",
        amount=amount,
        user_id=recon.u(ACTOR),
        approve=lambda uid: suspense.approve_clearance(recon.session, uid, item.id),
        status=lambda: item.status,
    )
