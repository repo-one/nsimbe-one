"""Balance sheet reconciliations (piece P2, AC9): sources, segregation of duties, difference rule.

Runs on the bar world after sign-off (`closed`): October 2026 of MCUK, with the closed bank
reconciliation of BA-UK-GBP-01 (GL 1010), the Day 3 sub-ledger documents of scenarios A, B and C,
the suspense item of S05 and the opening-balance take-on. Figures are signed, debit positive.
"""

from datetime import date

import ap_world
import bank_world
import gl_world
import test_bank_workflow_helpers as flow
from sqlalchemy import select
from test_bank_workflow import _post_manual_journal, refused

from app.demo_data import validation_day3
from app.demo_data.validation import PASS
from app.engines.banking import balance_sheet, suspense
from app.engines.ledger import service
from app.engines.ledger.service import JournalInput, LineInput
from app.models import (
    AuditLog,
    BalanceSheetReconciliation,
    ChartOfAccount,
    Company,
    Customer,
    FinancialPeriod,
    SuspenseItem,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon
closed_template = flow.closed_template
closed = flow.closed

BS_TYPES = ("asset", "liability", "equity")


def _period(bw, end: str = "2026-10-31", company: str = "MCUK") -> FinancialPeriod:
    return bw.session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == bw.company_ids[company],
            FinancialPeriod.end_date == date.fromisoformat(end),
        )
    ).one()


def _overview(bw, period=None) -> dict[str, dict]:
    period = period or _period(bw)
    rows = balance_sheet.balance_sheet_overview(bw.session, bw.mcuk, period.id)
    return {row["account_code"]: row for row in rows}


def _prepare(bw, code, user=None, period=None, **kwargs):
    return balance_sheet.prepare_account_reconciliation(
        bw.session,
        user or bw.u("james.holloway"),
        bw.mcuk,
        (period or _period(bw)).id,
        code,
        **kwargs,
    )


def _manual_code(overview) -> str:
    return next(code for code, row in overview.items() if row["support_source"] == "manual")


# --- overview and sources --------------------------------------------------------------------


def test_the_overview_lists_every_balance_sheet_account_and_nothing_else(closed):
    overview = _overview(closed)
    chart = {
        a.code: a
        for a in closed.session.scalars(
            select(ChartOfAccount).where(ChartOfAccount.account_type.in_(BS_TYPES))
        )
    }
    active = {code for code, account in chart.items() if account.is_active}
    assert active <= set(overview) <= set(chart)
    assert {row["account_type"] for row in overview.values()} <= set(BS_TYPES)
    assert list(overview) == sorted(overview)
    for row in overview.values():
        assert row["period_end"] == date(2026, 10, 31) and row["reconciliation_id"] is None
        assert row["support_source"] in ("bank_reconciliation", "subledger", "suspense", "manual")


def test_the_bank_gl_account_is_supported_by_the_closed_bank_reconciliation(closed):
    row = _overview(closed)["1010"]
    assert row["support_source"] == "bank_reconciliation" and row["support_available"]
    assert row["currency_code"] == "GBP" and row["session_id"] == closed.rec.id
    assert row["supporting_balance_minor"] == closed.rec.adjusted_ledger_minor
    assert row["gl_balance_minor"] == row["functional_gl_balance_minor"]
    assert row["difference_minor"] == 0
    assert closed.rec.session_number in row["support_note"]


def test_a_bank_account_without_a_closed_reconciliation_has_no_support(closed):
    september = _period(closed, "2026-09-30")
    row = _overview(closed, september)["1010"]
    assert row["support_source"] == "bank_reconciliation" and not row["support_available"]
    assert row["supporting_balance_minor"] is None and row["difference_minor"] is None
    with refused("bank_reconciliation_not_closed", 409):
        _prepare(closed, "1010", period=september)


def test_an_open_reconciliation_does_not_support_the_bank_account(recon):
    row = _overview(recon)["1010"]
    assert not row["support_available"] and row["supporting_balance_minor"] is None
    with refused("bank_reconciliation_not_closed"):
        _prepare(recon, "1010")


def test_subledger_accounts_are_supported_by_the_open_subledger_balances(closed):
    overview = _overview(closed)
    # The Day 3 data-quality checks, run on this database, agree: so does the support here.
    for check, code in (
        (validation_day3.check_ar_reconciliation, "1100"),
        (validation_day3.check_ap_reconciliation, "2100"),
        (validation_day3.check_retention_reconciliation, "1110"),
    ):
        assert check(closed.session).status == PASS
        row = overview[code]
        assert row["support_source"] == "subledger" and row["support_available"]
        assert row["difference_minor"] == 0, code
        assert row["supporting_balance_minor"] == row["gl_balance_minor"]
    assert overview["1110"]["supporting_balance_minor"] != 0  # scenario C holds retention
    assert overview["2100"]["supporting_balance_minor"] <= 0  # a credit balance is negative


def test_a_ledger_balance_the_subledger_does_not_support_shows_as_a_difference(closed):
    bank_world.ensure_d_parties(closed)
    customer = closed.session.scalars(
        select(Customer.code).where(Customer.company_id == closed.mcuk)
    ).first()
    before = _overview(closed)["1100"]
    journal = service.create_draft(
        closed.session,
        closed.u("james.holloway"),
        JournalInput(
            company_id=closed.mcuk,
            journal_type="standard",
            gl_date=date(2026, 10, 31),
            description="Unsupported debtor balance",
            reference="NO-INVOICE",
            lines=[
                LineInput(
                    "1100", "Dr", 7777, counterparty_type="customer", counterparty_code=customer,
                    reference="NO-INVOICE",
                ),
                LineInput("3100", "Cr", 7777),
            ],
        ),
    )  # fmt: skip
    service.submit(closed.session, closed.u("james.holloway"), journal.id)
    service.approve(closed.session, closed.richard, journal.id)
    service.post(closed.session, closed.richard, journal.id)
    after = _overview(closed)["1100"]
    assert after["gl_balance_minor"] == before["gl_balance_minor"] + 7777
    assert after["supporting_balance_minor"] == before["supporting_balance_minor"]
    assert after["difference_minor"] == 7777
    prepared = _prepare(closed, "1100")
    assert prepared.difference_minor == 7777 and prepared.support_source == "subledger"
    with refused("difference_not_zero", 409):
        balance_sheet.review_account_reconciliation(closed.session, closed.richard, prepared.id)
    assert prepared.status == "prepared"


def test_the_suspense_account_is_supported_by_the_open_suspense_items(closed):
    row = _overview(closed)["2900"]
    (item,) = closed.session.scalars(select(SuspenseItem)).all()
    assert row["support_source"] == "suspense" and row["support_available"]
    assert row["gl_balance_minor"] == -item.amount_minor  # a receipt held is a credit
    assert row["supporting_balance_minor"] == row["gl_balance_minor"]
    assert row["difference_minor"] == 0


def test_a_cleared_item_counts_until_its_clearing_date(closed):
    (item,) = closed.session.scalars(select(SuspenseItem)).all()
    suspense.prepare_clearance(
        closed.session,
        closed.harriet,
        item.id,
        {"account_code": "6700", "gl_date": "2026-11-05", "reason": "Traced to insurance"},
    )
    suspense.approve_clearance(closed.session, closed.richard, item.id)
    october = _overview(closed)["2900"]
    assert october["supporting_balance_minor"] == october["gl_balance_minor"] == -item.amount_minor
    assert october["difference_minor"] == 0
    november = _overview(closed, _period(closed, "2026-11-30"))["2900"]
    assert november["supporting_balance_minor"] == november["gl_balance_minor"] == 0
    assert november["difference_minor"] == 0


def test_other_accounts_have_a_manual_source(closed):
    overview = _overview(closed)
    code = _manual_code(overview)
    row = overview[code]
    assert row["support_source"] == "manual" and not row["support_available"]
    assert row["supporting_balance_minor"] is None and row["difference_minor"] is None
    assert "explanation" in row["support_note"]


# --- prepare ---------------------------------------------------------------------------------


def test_preparing_a_bank_account_snapshots_both_balances(closed):
    prepared = _prepare(closed, "1010")
    assert prepared.status == "prepared" and prepared.support_source == "bank_reconciliation"
    assert prepared.gl_balance_minor == prepared.supporting_balance_minor
    assert prepared.gl_balance_minor == closed.rec.adjusted_ledger_minor
    assert prepared.difference_minor == 0 and prepared.currency_code == "GBP"
    assert prepared.prepared_by_user_id == closed.u("james.holloway")
    assert prepared.prepared_at is not None and prepared.reviewed_by_user_id is None
    row = closed.session.scalars(
        select(AuditLog).where(AuditLog.action == "balance_sheet_reconciliation.prepared")
    ).one()
    assert row.actor_user_id == closed.u("james.holloway") and "1010" in row.detail_json
    assert _overview(closed)["1010"]["reconciliation_status"] == "prepared"


def test_a_manual_account_needs_a_figure_and_an_explanation(closed):
    code = _manual_code(_overview(closed))
    with refused("supporting_balance_required", 422):
        _prepare(closed, code, explanation="Agreed to the schedule")
    for bad in (True, 1.5, "100"):
        with refused("supporting_balance_required"):
            _prepare(closed, code, supporting_balance_minor=bad, explanation="Agreed to schedule")
    for explanation in (None, "", "  ", "abc"):
        with refused("explanation_required", 422):
            _prepare(closed, code, supporting_balance_minor=0, explanation=explanation)
    with refused("invalid_explanation", 422):
        _prepare(closed, code, supporting_balance_minor=0, explanation="x" * 1001)
    gl = _overview(closed)[code]["gl_balance_minor"]
    prepared = _prepare(closed, code, supporting_balance_minor=gl, explanation="x" * 1000)
    assert prepared.support_source == "manual" and prepared.difference_minor == 0
    assert prepared.supporting_balance_minor == gl and len(prepared.explanation) == 1000


def test_a_system_source_cannot_be_overridden_by_a_typed_figure(closed):
    with refused("supporting_balance_not_editable", 422):
        _prepare(closed, "1010", supporting_balance_minor=1, explanation="typed in")
    with refused("supporting_balance_not_editable"):
        _prepare(closed, "2900", supporting_balance_minor=1)


def test_only_balance_sheet_accounts_of_the_company_and_period_can_be_prepared(closed):
    with refused("not_balance_sheet_account", 422):
        _prepare(closed, "4000", supporting_balance_minor=0, explanation="income account")
    with refused("not_found", 404):
        _prepare(closed, "9999", supporting_balance_minor=0, explanation="no such account")
    other_company = closed.session.scalars(select(Company).where(Company.code == "MIEG")).one()
    foreign_period = closed.session.scalars(
        select(FinancialPeriod).where(FinancialPeriod.company_id == other_company.id)
    ).first()
    with refused("not_found", 404):
        _prepare(closed, "1010", period=foreign_period)
    with refused("not_found"):
        balance_sheet.balance_sheet_overview(closed.session, closed.mcuk, foreign_period.id)
    with refused("not_found"):
        balance_sheet.balance_sheet_overview(closed.session, 10**9, 1)
    period = _period(closed)
    period.status = "future"
    closed.session.flush()
    with refused("period_not_reconcilable", 409):
        _prepare(closed, "1010")


def test_a_closed_period_can_be_reconciled(closed):
    period = _period(closed)
    period.status = "closed"
    closed.session.flush()
    assert _prepare(closed, "1010").status == "prepared"


def test_one_live_reconciliation_per_account_and_period(closed):
    first = _prepare(closed, "1010")
    with refused("reconciliation_exists", 409) as check:
        _prepare(closed, "1010")
    assert check.error.extra["reconciliation_id"] == first.id
    balance_sheet.reject_account_reconciliation(
        closed.session, closed.richard, first.id, "prepared too early"
    )
    again = _prepare(closed, "1010")
    assert again.id != first.id
    balance_sheet.review_account_reconciliation(closed.session, closed.richard, again.id)
    with refused("reconciliation_exists"):  # a reviewed one is live too
        _prepare(closed, "1010")
    assert _overview(closed)["1010"]["reconciliation_id"] == again.id


# --- review and rejection --------------------------------------------------------------------


def test_the_reviewer_must_be_a_different_user_from_the_preparer(closed):
    prepared = _prepare(closed, "1010")
    with refused("segregation_of_duties", 403):
        balance_sheet.review_account_reconciliation(
            closed.session, closed.u("james.holloway"), prepared.id
        )
    assert prepared.status == "prepared" and prepared.reviewed_by_user_id is None
    reviewed = balance_sheet.review_account_reconciliation(
        closed.session, closed.richard, prepared.id
    )
    assert reviewed.status == "reviewed" and reviewed.reviewed_by_user_id == closed.richard
    assert reviewed.reviewed_at is not None
    approved = closed.session.scalars(
        select(AuditLog).where(AuditLog.action == "balance_sheet_reconciliation.approved")
    ).one()
    assert approved.actor_user_id == closed.richard
    with refused("invalid_status", 409):
        balance_sheet.review_account_reconciliation(closed.session, closed.richard, prepared.id)
    with refused("invalid_status"):
        balance_sheet.reject_account_reconciliation(
            closed.session, closed.richard, prepared.id, "too late now"
        )


def test_a_manual_difference_is_refused_at_review_then_rejected_and_prepared_again(closed):
    code = _manual_code(_overview(closed))
    gl = _overview(closed)[code]["gl_balance_minor"]
    prepared = _prepare(
        closed, code, supporting_balance_minor=gl + 100, explanation="Schedule is 1.00 higher"
    )
    assert prepared.difference_minor == -100
    with refused("difference_not_zero", 409) as check:
        balance_sheet.review_account_reconciliation(closed.session, closed.richard, prepared.id)
    assert check.error.extra["difference_minor"] == -100
    with refused("invalid_reason"):
        balance_sheet.reject_account_reconciliation(closed.session, closed.richard, prepared.id, "")
    rejected = balance_sheet.reject_account_reconciliation(
        closed.session, closed.richard, prepared.id, "schedule is wrong"
    )
    assert rejected.status == "rejected" and rejected.rejection_reason == "schedule is wrong"
    assert rejected.rejected_by_user_id == closed.richard and rejected.rejected_at is not None
    with refused("invalid_status"):
        balance_sheet.review_account_reconciliation(closed.session, closed.richard, rejected.id)
    fixed = _prepare(closed, code, supporting_balance_minor=gl, explanation="Corrected schedule")
    assert (
        balance_sheet.review_account_reconciliation(closed.session, closed.richard, fixed.id).status
        == "reviewed"
    )
    rows = closed.session.scalars(
        select(BalanceSheetReconciliation).where(
            BalanceSheetReconciliation.account_id == fixed.account_id
        )
    ).all()
    assert sorted(r.status for r in rows) == ["rejected", "reviewed"]


def test_review_is_refused_when_the_ledger_moved_after_preparation(closed):
    prepared = _prepare(closed, "1010")
    _post_manual_journal(closed, 4321, gl_date="2026-10-31", reference="MOVED")
    with refused("balances_changed", 409) as check:
        balance_sheet.review_account_reconciliation(closed.session, closed.richard, prepared.id)
    assert check.error.extra["gl_balance_minor"] == prepared.gl_balance_minor + 4321
    assert prepared.status == "prepared"
    balance_sheet.reject_account_reconciliation(
        closed.session, closed.richard, prepared.id, "ledger moved"
    )
    # Prepared again, the figures now differ: the bank reconciliation no longer supports the GL.
    again = _prepare(closed, "1010")
    assert again.difference_minor == 4321
    with refused("difference_not_zero"):
        balance_sheet.review_account_reconciliation(closed.session, closed.richard, again.id)


def test_unknown_reconciliations_are_not_found(closed):
    with refused("not_found", 404):
        balance_sheet.review_account_reconciliation(closed.session, closed.richard, 10**9)
    with refused("not_found"):
        balance_sheet.reject_account_reconciliation(closed.session, closed.richard, 10**9, "reason")


def test_the_difference_is_always_gl_less_support(closed):
    for code in ("1010", "1100", "2100", "2900"):
        prepared = _prepare(closed, code)
        assert (
            prepared.difference_minor
            == prepared.gl_balance_minor - prepared.supporting_balance_minor
        )
        assert prepared.support_source == _overview(closed)[code]["support_source"]
    assert closed.session.scalars(select(BalanceSheetReconciliation)).all().__len__() == 4
