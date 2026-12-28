"""Day 7 P3: expense reimbursement batches and the 2240 sub-ledger reconciliation (AC8, AC11).

Demo choices (decision D4, not bar): MCUK, November 2026, reimbursement from BA-UK-GBP-02 (GL 1011).
"""

from datetime import date

import ap_world
import expenses_world
import gl_world
import pytest
from expenses_world import BANK_CODE, BATCH_APPROVER_USER, PREPARER_USER
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from test_expenses_claims import audit_actions, lines_of, refused

from app.engines import expenses as eng
from app.models import (
    ChartOfAccount,
    ExpenseReimbursementBatch,
    JournalHeader,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
expenses_template = expenses_world.expenses_template
ex = expenses_world.ex

PAY_DATE = date(2026, 11, 20)


def prepare(ex, **extra):
    return eng.prepare_batch(
        ex.session,
        ex.u(PREPARER_USER),
        {"company_id": ex.mcuk, "bank_account_code": BANK_CODE, "payment_date": PAY_DATE, **extra},
    )


def two_approved(ex):
    first = ex.approved([ex.line("TRAVEL", 4200)])
    second = ex.approved([ex.line("TOOLS", 999), ex.line("TRAVEL", 1001)])
    return first, second


def test_prepare_picks_approved_unpaid_claims_and_attaches_them(ex):
    first, second = two_approved(ex)
    unpaid_draft = ex.draft()
    batch = prepare(ex)
    assert batch.status == "pending_approval" and batch.batch_number == "REB-UK-2026-0001"
    assert batch.total_minor == first.total_minor + second.total_minor
    assert batch.bank_account_id == ex.bank().id and batch.prepared_by_user_id == ex.u(
        PREPARER_USER
    )
    assert {c.id for c in eng.batch_claims(ex.session, batch.id)} == {first.id, second.id}
    assert unpaid_draft.reimbursement_batch_id is None
    assert eng.unpaid_claims(ex.session, ex.mcuk) == []  # both are now in a batch
    assert ex.journal_count() == 2  # the two claim journals only: a pending batch posts nothing
    assert "expense_reimbursement.prepared" in audit_actions(ex, "expense_reimbursement")


def test_prepare_refuses_unpayable_claims_bank_accounts_and_empty_batches(ex):
    with refused("nothing_to_pay", 409):
        prepare(ex)
    submitted = ex.submitted()
    first, _ = two_approved(ex)
    with refused("claim_not_payable", 409):
        prepare(ex, claim_ids=[submitted.id])
    with refused("duplicate_claim"):
        prepare(ex, claim_ids=[first.id, first.id])
    with refused("unknown_bank_account"):
        prepare(ex, bank_account_code="BA-UK-GBP-99")
    other_bank = ex.session.scalars(
        select(expenses_world.BankAccount).where(expenses_world.BankAccount.company_id != ex.mcuk)
    ).first()
    with refused("unknown_bank_account"):
        prepare(ex, bank_account_code=other_bank.code)
    with refused("invalid_date"):
        prepare(ex, payment_date="not a date")
    batch = prepare(ex, claim_ids=[first.id], batch_number="REB-UK-2026-0042")
    assert batch.total_minor == first.total_minor and batch.batch_number == "REB-UK-2026-0042"
    with refused("number_in_use", 409):
        prepare(ex, batch_number="REB-UK-2026-0042")
    with refused("claim_not_payable", 409):
        prepare(ex, claim_ids=[first.id])  # already in a batch


def test_approve_posts_dr_2240_per_claim_cr_bank_gl_and_marks_claims_paid(ex):
    first, second = two_approved(ex)
    batch = prepare(ex)
    before = ex.journal_count()
    approver = ex.u(BATCH_APPROVER_USER)
    eng.approve_batch(ex.session, approver, batch.id)
    assert ex.journal_count() == before + 1
    journal = ex.session.get(JournalHeader, batch.journal_id)
    assert batch.status == "approved" and batch.approved_by_user_id == approver
    assert journal.source == "expense_reimbursement" and journal.status == "posted"
    assert journal.source_reference == batch.batch_number and journal.gl_date == PAY_DATE
    assert journal.journal_number.startswith("EX-UK-2026-11-")
    assert journal.prepared_by_user_id == ex.u(PREPARER_USER)
    assert journal.approved_by_user_id == approver
    accounts = {a.id: a.code for a in ex.session.scalars(select(ChartOfAccount))}
    lines = lines_of(ex, journal.id)
    assert [(accounts[ln.account_id], ln.side) for ln in lines] == [
        ("2240", "Dr"),
        ("2240", "Dr"),
        (expenses_world.BANK_GL, "Cr"),
    ]
    assert [ln.functional_amount_minor for ln in lines] == [
        first.total_minor,
        second.total_minor,
        batch.total_minor,
    ]
    assert {ln.counterparty_code for ln in lines[:2]} == {"EMP-UK-0201"}
    assert {ln.counterparty_type for ln in lines[:2]} == {"employee"}
    assert lines[2].counterparty_type is None
    assert journal.total_debit_minor == journal.total_credit_minor == batch.total_minor
    assert first.status == second.status == "paid"
    assert first.reimbursement_batch_id == second.reimbursement_batch_id == batch.id
    summary = eng.batch_summary(ex.session, batch.id)
    assert summary["journal_number"] == journal.journal_number
    assert [c["status"] for c in summary["claims"]] == ["paid", "paid"]
    # a paid claim and an approved batch are frozen
    with pytest.raises(DBAPIError):
        with ex.session.begin_nested():
            ex.session.execute(
                text("UPDATE expense_reports SET purpose = 'x' WHERE id = :i"), {"i": first.id}
            )
    with refused("invalid_status", 409):
        eng.approve_batch(ex.session, approver, batch.id)
    assert eng.unpaid_claims(ex.session, ex.mcuk) == []


def test_batch_approval_sod_and_period(ex):
    two_approved(ex)
    batch = prepare(ex)
    with refused("segregation_of_duties", 403):
        eng.approve_batch(ex.session, ex.u(PREPARER_USER), batch.id)
    with refused("segregation_of_duties", 403):
        eng.approve_batch(ex.session, ex.u("callum.reid"), batch.id)  # a claimant in the batch
    gl_world.set_period_status(ex, "MCUK", "Nov 2026", "closed")
    before = ex.journal_count()
    with refused("period_not_open", 409):
        eng.approve_batch(ex.session, ex.u(BATCH_APPROVER_USER), batch.id)
    assert batch.status == "pending_approval" and batch.journal_id is None
    assert ex.journal_count() == before
    assert all(c.status == "approved" for c in eng.batch_claims(ex.session, batch.id))


def test_database_rejects_an_approver_equal_to_the_preparer(ex):
    two_approved(ex)
    batch = prepare(ex)
    with pytest.raises(DBAPIError, match="approver_not_preparer"):
        with ex.session.begin_nested():
            ex.session.execute(
                text(
                    "UPDATE expense_reimbursement_batches SET approved_by_user_id = "
                    "prepared_by_user_id WHERE id = :i"
                ),
                {"i": batch.id},
            )


def test_reject_releases_the_claims_for_another_batch(ex):
    first, second = two_approved(ex)
    batch = prepare(ex)
    with refused("invalid_text"):
        eng.reject_batch(ex.session, ex.u(BATCH_APPROVER_USER), batch.id, "")
    eng.reject_batch(ex.session, ex.u(BATCH_APPROVER_USER), batch.id, "Wrong bank account")
    assert batch.status == "rejected" and batch.rejection_reason == "Wrong bank account"
    assert first.reimbursement_batch_id is None and second.reimbursement_batch_id is None
    assert first.status == second.status == "approved"
    with refused("invalid_status", 409):
        eng.approve_batch(ex.session, ex.u(BATCH_APPROVER_USER), batch.id)
    again = prepare(ex)
    assert again.batch_number == "REB-UK-2026-0002"
    eng.approve_batch(ex.session, ex.u(BATCH_APPROVER_USER), again.id)
    assert first.status == "paid"
    statuses = ex.session.scalars(
        select(ExpenseReimbursementBatch.status).order_by(ExpenseReimbursementBatch.id)
    ).all()
    assert statuses == ["rejected", "approved"]


def test_2240_subledger_matches_the_ledger_at_every_stage(ex):
    def balances(as_at):
        return eng.employee_payable_balances(ex.session, ex.mcuk, as_at)

    empty = balances(date(2026, 11, 30))
    assert empty["rows"] == [] and empty["difference_total_minor"] == 0
    first, second = two_approved(ex)
    owed = first.total_minor + second.total_minor
    after_claims = balances(date(2026, 11, 30))
    (row,) = after_claims["rows"]
    assert row["employee_number"] == "EMP-UK-0201"
    assert row["claimed_minor"] == row["subledger_minor"] == row["ledger_minor"] == owed
    assert (
        after_claims["ledger_total_minor"] == owed and after_claims["difference_total_minor"] == 0
    )
    batch = prepare(ex)
    eng.approve_batch(ex.session, ex.u(BATCH_APPROVER_USER), batch.id)
    paid = balances(date(2026, 11, 30))
    (row,) = paid["rows"]
    assert row["reimbursed_minor"] == owed and row["subledger_minor"] == 0 == row["ledger_minor"]
    assert paid["difference_total_minor"] == 0
    # as-at dates split the story: before the payment date the claims are still owed
    mid = balances(date(2026, 11, 19))
    assert mid["rows"][0]["subledger_minor"] == owed == mid["rows"][0]["ledger_minor"]
    assert balances(date(2026, 11, 1))["rows"] == []


def test_two_employees_are_paid_and_tracked_separately(ex):
    own = ex.approved([ex.line("TRAVEL", 4200)])
    other = ex.approved([ex.line("TOOLS", 700)], number="EMP-UK-0203")  # no linked user
    assert other.claimant_user_id is None
    batch = prepare(ex)
    eng.approve_batch(ex.session, ex.u(BATCH_APPROVER_USER), batch.id)
    journal = ex.session.get(JournalHeader, batch.journal_id)
    assert [ln.counterparty_code for ln in lines_of(ex, journal.id)[:2]] == [
        "EMP-UK-0201",
        "EMP-UK-0203",
    ]
    rows = eng.employee_payable_balances(ex.session, ex.mcuk, date(2026, 11, 30))["rows"]
    assert [(r["employee_number"], r["claimed_minor"], r["subledger_minor"]) for r in rows] == [
        ("EMP-UK-0201", own.total_minor, 0),
        ("EMP-UK-0203", other.total_minor, 0),
    ]
    before_payment = eng.employee_payable_balances(ex.session, ex.mcuk, date(2026, 11, 19))
    assert before_payment["subledger_total_minor"] == before_payment["ledger_total_minor"]
    assert before_payment["subledger_total_minor"] == own.total_minor + other.total_minor
