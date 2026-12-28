"""Banking workflow engine (piece P2): manual matching, proposals, undo, adjustments, sign-off.

Runs on the started bar reconciliation (`bank_world.recon`: ledger L1-L9, statement S01-S11,
R1 matches, two R2 proposals, two fees, one unidentified receipt, one unpresented payment, one
deposit in transit) and on a small synthetic statement for the cases the bar does not have (money
in on a fee row, money out to suspense, a foreign-currency account). Bar labels come from the YAML
through the fixtures.
"""

from datetime import date

import ap_world
import bank_world
import gl_world
import pytest
import test_bank_workflow_helpers as flow
from bank_world import scenario_d
from sqlalchemy import select

from app.database.base import utc_now
from app.engines.banking import adjustments, close, manual, matching, sessions, statements
from app.engines.errors import DocumentError
from app.engines.ledger import service
from app.engines.ledger.service import JournalInput, LineInput
from app.models import (
    AuditLog,
    BankTransaction,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    ReconciliationAdjustment,
    ReconciliationException,
    ReconciliationMatchItem,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon


def refused(code: str, status: int | None = None):
    """Context manager: the call must raise DocumentError with this code (and HTTP status)."""

    class _Check:
        def __enter__(self):
            return self

        def __exit__(self, kind, error, _tb):
            assert kind is DocumentError, f"expected DocumentError {code}, got {kind}"
            assert error.code == code, (error.code, error.message)
            if status is not None:
                assert error.http_status == status
            self.error = error
            return True

    return _Check()


def _rule_matches(bw, rule):
    return flow.active_matches(bw, rule)


def _post_manual_journal(bw, amount, gl_date="2026-10-30", reference="LATE-1"):
    """Dr 1010 / Cr 1200 posted by james.holloway / richard.ashworth: an extra ledger line."""
    james = bw.u("james.holloway")
    journal = service.create_draft(
        bw.session,
        james,
        JournalInput(
            company_id=bw.mcuk,
            journal_type="standard",
            gl_date=date.fromisoformat(gl_date),
            description="Extra bank line",
            reference=reference,
            lines=[
                LineInput("1010", "Dr" if amount > 0 else "Cr", abs(amount)),
                LineInput("1200", "Cr" if amount > 0 else "Dr", abs(amount)),
            ],
        ),
    )
    service.submit(bw.session, james, journal.id)
    service.approve(bw.session, bw.richard, journal.id)
    service.post(bw.session, bw.richard, journal.id)
    entry = bw.session.scalars(
        select(LedgerEntry).where(
            LedgerEntry.journal_id == journal.id, LedgerEntry.account_id == _gl_id(bw, "1010")
        )
    ).one()
    return journal, entry


def _gl_id(bw, code):
    from app.models import ChartOfAccount

    return bw.session.scalars(select(ChartOfAccount.id).where(ChartOfAccount.code == code)).one()


def _second_account(bw):
    """BA-UK-GBP-02 (payroll, GL 1011): a second GBP account with no ledger lines."""
    return bank_world.ensure_bank_account(
        bw, code="BA-UK-GBP-02", gl_account_code="1011", purpose="payroll"
    )


SMALL_ROWS = [
    ("BT-9001", "2026-10-05", "BANK CHARGE REFUND", 1000),
    ("BT-9002", "2026-10-06", "UNKNOWN DEBIT 55", -2000),
    ("BT-9003", "2026-10-07", "BACS CREDIT 1", 500),
]


def small_reconciliation(bw, *, account=None, rows=SMALL_ROWS, **overrides):
    """A statement with no ledger lines at all: refund fee in, payment out, receipt in."""
    account = account or bank_world.ensure_bank_account(bw)
    csv = "Transaction ID,Date,Reference,Amount\n" + "\n".join(
        f"{t},{d},{r},{bank_world.amount_text(a)}" for t, d, r, a in rows
    )
    closing = 100000 + sum(a for *_, a in rows)
    data = bank_world.statement_data(
        bw,
        account,
        csv_text=csv + "\n",
        opening_balance="1000.00",
        closing_balance=bank_world.amount_text(closing),
        statement_reference="SMALL-OCT",
        file_name="small.csv",
        **overrides,
    )
    statement = statements.import_bank_statement(bw.session, bw.harriet, data)
    rec, _ = sessions.start_reconciliation(bw.session, bw.harriet, statement.id)
    bw.rec = rec
    bw.rows = {
        row.bank_txn_id: row
        for row in bw.session.scalars(
            select(BankTransaction).where(BankTransaction.statement_id == statement.id)
        )
    }
    return rec


# --- manual match ----------------------------------------------------------------------------


def test_a_manual_match_ties_a_row_to_a_line_and_recomputes_the_breaks(recon):
    row, line = recon.labels["S04"], recon.labels["L3"]
    match = manual.create_manual_match(
        recon.session, recon.harriet, recon.rec, [row], [line], "  bank reference transposed  "
    )
    assert (match.match_type, match.rule, match.status) == ("manual", "manual", "active")
    assert match.reason == "bank reference transposed"  # trimmed
    assert match.created_by_user_id == recon.harriet
    assert flow.match_pair(recon, match) == ([row], [line])
    assert recon.session.get(BankTransaction, row).status == "matched"
    # identify_breaks ran: the S04-L3 proposal is gone (superseded), the other one remains open.
    open_proposals = flow.exceptions(recon, "reference_mismatch", "open")
    assert [e.bank_transaction_id for e in open_proposals] == [recon.labels["S10"]]
    assert (
        flow.exceptions(recon, "unpresented_payment", "timing")[0].ledger_entry_id
        == (recon.labels["L8"])
    )
    audit = recon.session.scalars(
        select(AuditLog).where(
            AuditLog.action == "reconciliation_match.matched", AuditLog.entity_id == str(match.id)
        )
    ).one()
    assert audit.actor_user_id == recon.harriet and "transposed" in audit.detail_json


def test_a_manual_match_may_join_several_rows_to_one_line(recon):
    journal, entry = _post_manual_journal(recon, -7000)  # exactly the two fee rows together
    matching.identify_breaks(recon.session, recon.harriet, recon.rec)
    fee_rows = [recon.labels["S07"], recon.labels["S11"]]
    match = manual.create_manual_match(
        recon.session, recon.harriet, recon.rec, fee_rows, [entry.id], "two fees, one debit"
    )
    assert flow.match_pair(recon, match) == (sorted(fee_rows), [entry.id])
    assert flow.exceptions(recon, "bank_fee", "open") == []


def test_manual_match_totals_must_be_equal_to_the_minor_unit(recon):
    with refused("totals_differ", 422) as check:
        manual.create_manual_match(
            recon.session,
            recon.harriet,
            recon.rec,
            [recon.labels["S04"]],
            [recon.labels["L7"]],
            "wrong pair",
        )
    extra = check.error.extra
    assert extra["bank_total_minor"] == -732000
    assert extra["ledger_total_minor"] == 47500000
    assert extra["difference_minor"] == -732000 - 47500000
    # one minor unit out is also refused
    journal, entry = _post_manual_journal(recon, -732001, reference="ODD")
    matching.identify_breaks(recon.session, recon.harriet, recon.rec)
    with refused("totals_differ"):
        manual.create_manual_match(
            recon.session, recon.harriet, recon.rec, [recon.labels["S04"]], [entry.id], "off by one"
        )
    assert flow.active_matches(recon, "manual") == []


@pytest.mark.parametrize("reason", [None, "", "    ", "abcd", "x" * 501, 12345])
def test_a_manual_match_needs_a_reason_of_five_to_five_hundred_characters(recon, reason):
    with refused("invalid_reason", 422):
        manual.create_manual_match(
            recon.session,
            recon.harriet,
            recon.rec,
            [recon.labels["S04"]],
            [recon.labels["L3"]],
            reason,
        )
    assert flow.active_matches(recon, "manual") == []


def test_a_five_and_a_five_hundred_character_reason_are_accepted(recon):
    manual.create_manual_match(
        recon.session,
        recon.harriet,
        recon.rec,
        [recon.labels["S04"]],
        [recon.labels["L3"]],
        "x" * 5,
    )
    manual.create_manual_match(
        recon.session,
        recon.harriet,
        recon.rec,
        [recon.labels["S10"]],
        [recon.labels["L7"]],
        "y" * 500,
    )
    assert len(flow.active_matches(recon, "manual")) == 2


@pytest.mark.parametrize(
    ("rows", "lines"),
    [([], [1]), ([1], []), (None, [1]), ([1], "x"), ([True], [1]), ([1, 1], [2]), ([1], [2, 2])],
)
def test_a_manual_match_needs_valid_selections(recon, rows, lines):
    with refused("invalid_selection", 422):
        manual.create_manual_match(
            recon.session, recon.harriet, recon.rec, rows, lines, "reason ok"
        )


def test_manual_match_refuses_rows_that_cannot_be_matched(recon):
    s = recon.labels
    with refused("row_not_in_statement", 422):
        manual.create_manual_match(
            recon.session, recon.harriet, recon.rec, [10**9], [s["L3"]], "no such row"
        )
    with refused("row_is_duplicate", 422):
        manual.create_manual_match(
            recon.session, recon.harriet, recon.rec, [s["S03"]], [s["L2"]], "the duplicate"
        )
    with refused("row_already_matched", 409):
        manual.create_manual_match(
            recon.session, recon.harriet, recon.rec, [s["S01"]], [s["L1"]], "already auto matched"
        )
    with refused("line_already_matched", 409):
        manual.create_manual_match(
            recon.session, recon.harriet, recon.rec, [s["S04"]], [s["L1"]], "line already matched"
        )


def test_manual_match_refuses_a_line_that_is_not_an_open_line_of_the_account(recon):
    opening = recon.session.scalars(
        select(LedgerEntry)
        .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
        .where(
            JournalHeader.source == "opening_balance",
            LedgerEntry.account_id == _gl_id(recon, "1010"),
        )
    ).one()
    with refused("line_not_available", 422):
        manual.create_manual_match(
            recon.session, recon.harriet, recon.rec, [recon.labels["S04"]], [opening.id], "opening"
        )
    with refused("line_not_available"):
        manual.create_manual_match(
            recon.session, recon.harriet, recon.rec, [recon.labels["S04"]], [10**9], "no such line"
        )


def test_every_manual_action_needs_an_in_progress_reconciliation(recon):
    flow.confirm_bar_proposals(recon)
    flow.post_bar_adjustments(recon)
    match = flow.active_matches(recon, "R2_confirmed")[0]
    close.submit_reconciliation(recon.session, recon.harriet, recon.rec)
    adjustment = recon.session.scalars(select(ReconciliationAdjustment)).first()
    calls = [
        lambda: manual.create_manual_match(
            recon.session, recon.harriet, recon.rec, [1], [1], "reason"
        ),
        lambda: manual.confirm_proposal(recon.session, recon.harriet, recon.rec, 1, "reason"),
        lambda: manual.reject_proposal(recon.session, recon.harriet, recon.rec, 1, "reason"),
        lambda: manual.reverse_match(recon.session, recon.harriet, recon.rec, match.id, "reason"),
        lambda: adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "suspense"),
        lambda: adjustments.approve_adjustment(
            recon.session, recon.richard, recon.rec, adjustment.id
        ),
        lambda: adjustments.reject_adjustment(
            recon.session, recon.richard, recon.rec, adjustment.id, "reason"
        ),
        lambda: close.submit_reconciliation(recon.session, recon.harriet, recon.rec),
    ]
    for call in calls:
        with refused("invalid_status", 409):
            call()


# --- proposals -------------------------------------------------------------------------------


def test_confirming_a_proposal_makes_an_r2_confirmed_manual_match(recon):
    proposal = flow.proposal_for(recon, "S10")
    match = manual.confirm_proposal(
        recon.session, recon.harriet, recon.rec, proposal.id, "customer quoted its own number"
    )
    assert (match.match_type, match.rule) == ("manual", "R2_confirmed")
    assert match.reason == "customer quoted its own number"
    assert flow.match_pair(recon, match) == ([recon.labels["S10"]], [recon.labels["L7"]])
    recon.session.refresh(proposal)
    assert proposal.status == "resolved" and proposal.match_id == match.id
    assert proposal.resolved_by_user_id == recon.harriet and proposal.resolved_at is not None
    assert "Confirmed" in proposal.resolution
    # The other proposal is untouched, and nothing is proposed for the matched pair again.
    assert [
        e.bank_transaction_id for e in flow.exceptions(recon, "reference_mismatch", "open")
    ] == [recon.labels["S04"]]
    assert len(flow.exceptions(recon, "reference_mismatch")) == 2


def test_confirming_needs_a_reason_and_an_open_proposal(recon):
    proposal = flow.proposal_for(recon, "S10")
    with refused("invalid_reason"):
        manual.confirm_proposal(recon.session, recon.harriet, recon.rec, proposal.id, "no")
    (fee,) = [
        e
        for e in flow.exceptions(recon, "bank_fee")
        if e.bank_transaction_id == recon.labels["S07"]
    ]
    with refused("not_a_proposal", 409):
        manual.confirm_proposal(recon.session, recon.harriet, recon.rec, fee.id, "not a proposal")
    with refused("not_found", 404):
        manual.confirm_proposal(recon.session, recon.harriet, recon.rec, 10**9, "no such one")
    manual.confirm_proposal(recon.session, recon.harriet, recon.rec, proposal.id, "first decision")
    with refused("invalid_status", 409):
        manual.confirm_proposal(
            recon.session, recon.harriet, recon.rec, proposal.id, "decided twice"
        )
    with refused("invalid_status"):
        manual.reject_proposal(
            recon.session, recon.harriet, recon.rec, proposal.id, "decided twice"
        )


def test_a_proposal_of_another_session_is_not_found(recon):
    other = flow.proposal_for(recon, "S10")  # belongs to the bar session
    small = small_reconciliation(recon, account=_second_account(recon))
    with refused("not_found", 404):
        manual.confirm_proposal(recon.session, recon.harriet, small, other.id, "wrong session")
    with refused("not_found"):
        manual.reject_proposal(recon.session, recon.harriet, small, other.id, "wrong session")


def test_rejecting_a_proposal_resolves_it_without_a_match_and_it_is_never_proposed_again(recon):
    proposal = flow.proposal_for(recon, "S04")
    manual.reject_proposal(
        recon.session, recon.harriet, recon.rec, proposal.id, "different supplier"
    )
    recon.session.refresh(proposal)
    assert proposal.status == "resolved" and proposal.match_id is None
    assert proposal.resolution == "Rejected: different supplier"
    assert proposal.resolved_by_user_id == recon.harriet
    s04, l3 = recon.labels["S04"], recon.labels["L3"]
    # The row goes to R3-R5 (no fee keyword: unmatched bank), the line becomes a timing item.
    assert [e.bank_transaction_id for e in flow.exceptions(recon, "unmatched_bank", "open")].count(
        s04
    ) == 1
    assert l3 in [
        e.ledger_entry_id for e in flow.exceptions(recon, "unpresented_payment", "timing")
    ]
    assert recon.session.get(BankTransaction, s04).status == "unmatched"
    # Running matching again does not propose the rejected pair again.
    matching.match_transactions(recon.session, recon.harriet, recon.rec)
    assert [
        e
        for e in flow.exceptions(recon, "reference_mismatch", "open")
        if e.bank_transaction_id == s04
    ] == []
    action = recon.session.scalars(
        select(AuditLog).where(AuditLog.action == "reconciliation_session.proposal_rejected")
    ).one()
    assert action.actor_user_id == recon.harriet and "different supplier" in action.detail_json


def test_rejecting_needs_a_reason(recon):
    proposal = flow.proposal_for(recon, "S04")
    with refused("invalid_reason"):
        manual.reject_proposal(recon.session, recon.harriet, recon.rec, proposal.id, "   ")
    recon.session.refresh(proposal)
    assert proposal.status == "open"


def test_a_rejected_pair_can_still_be_matched_by_hand(recon):
    proposal = flow.proposal_for(recon, "S04")
    manual.reject_proposal(recon.session, recon.harriet, recon.rec, proposal.id, "not this one")
    match = manual.create_manual_match(
        recon.session,
        recon.harriet,
        recon.rec,
        [recon.labels["S04"]],
        [recon.labels["L3"]],
        "after all, it is this one",
    )
    assert match.rule == "manual"
    assert (
        flow.exceptions(recon, "unmatched_bank", "open")[0].bank_transaction_id
        != recon.labels["S04"]
    )


# --- undo ------------------------------------------------------------------------------------


def test_a_manual_match_can_be_undone_and_is_kept_for_audit(recon):
    match = flow.confirm_bar_proposals(recon)[0]
    row_id, entry_id = (x[0] for x in flow.match_pair(recon, match))
    undone = manual.reverse_match(
        recon.session, recon.richard, recon.rec, match.id, "matched in error"
    )
    assert undone.status == "reversed" and undone.reversal_reason == "matched in error"
    assert undone.reversed_by_user_id == recon.richard and undone.reversed_at is not None
    items = list(
        recon.session.scalars(
            select(ReconciliationMatchItem).where(ReconciliationMatchItem.match_id == match.id)
        )
    )
    assert len(items) == 2 and not any(i.is_active for i in items)
    assert recon.session.get(BankTransaction, row_id).status == "unmatched"
    # The pair is open again: proposed afresh, so it can be decided again.
    assert any(
        (e.bank_transaction_id, e.ledger_entry_id) == (row_id, entry_id)
        for e in flow.exceptions(recon, "reference_mismatch", "open")
    )
    unmatch = recon.session.scalars(
        select(AuditLog).where(AuditLog.action == "reconciliation_match.unmatched")
    ).one()
    assert "matched in error" in unmatch.detail_json


def test_undoing_needs_a_reason_and_an_active_match(recon):
    match = flow.confirm_bar_proposals(recon)[0]
    with refused("invalid_reason"):
        manual.reverse_match(recon.session, recon.harriet, recon.rec, match.id, "")
    manual.reverse_match(recon.session, recon.harriet, recon.rec, match.id, "first undo")
    with refused("invalid_status", 409):
        manual.reverse_match(recon.session, recon.harriet, recon.rec, match.id, "second undo")
    with refused("not_found", 404):
        manual.reverse_match(recon.session, recon.harriet, recon.rec, 10**9, "no such match")


def test_auto_matches_can_be_undone_but_adjustment_matches_cannot(recon):
    # Decision: an auto (R1) match may be undone by the preparer with a reason...
    auto = flow.active_matches(recon, "R1")[0]
    bank_ids, _ = flow.match_pair(recon, auto)
    manual.reverse_match(recon.session, recon.harriet, recon.rec, auto.id, "wrong pairing")
    assert recon.session.get(BankTransaction, bank_ids[0]).status == "unmatched"
    assert auto not in flow.active_matches(recon)
    # ... an adjustment match ties a posted journal to its row and cannot.
    flow.confirm_bar_proposals(recon)
    flow.post_bar_adjustments(recon)
    adjustment_match = flow.active_matches(recon, "adjustment")[0]
    with refused("adjustment_match_not_reversible", 409):
        manual.reverse_match(
            recon.session, recon.harriet, recon.rec, adjustment_match.id, "undo it"
        )


def test_a_match_of_another_session_is_not_found_for_undo(recon):
    bar_match = flow.active_matches(recon, "R1")[0]
    other = small_reconciliation(recon, account=_second_account(recon))
    with refused("not_found", 404):
        manual.reverse_match(recon.session, recon.harriet, other, bar_match.id, "wrong session")


# --- re-running matching after manual changes ------------------------------------------------


def test_running_matching_again_keeps_manual_matches_and_resolved_exceptions(recon):
    flow.confirm_bar_proposals(recon)
    before = {m.id: flow.match_pair(recon, m) for m in flow.active_matches(recon)}
    result = matching.match_transactions(recon.session, recon.harriet, recon.rec)
    assert result.auto_matches == []
    assert {m.id: flow.match_pair(recon, m) for m in flow.active_matches(recon)} == before
    assert flow.exceptions(recon, "reference_mismatch", "open") == []
    assert len(flow.exceptions(recon, "reference_mismatch", "resolved")) == 2
    figures = sessions.reconciliation_figures(recon.session, recon.rec)
    assert figures.auto_matched_pairs == 5 and figures.reference_mismatch_count == 2


# --- adjustments -----------------------------------------------------------------------------


def test_propose_adjustment_builds_the_lines_of_the_plan(recon):
    plan = adjustments.plan_adjustment(recon.session, recon.rec, "bank_charges")
    spec = next(j for j in scenario_d()["expected"]["journals"] if j["id"] == "D-J1")
    assert [
        (x.account_code, x.side, x.transaction_amount_minor, x.bank_ref, x.exchange_rate)
        for x in plan.lines
    ] == [
        (w["account"], w["side"], w["txn_amount_minor"], w["dimensions"]["bank_ref"], w["rate"])
        for w in spec["lines"]
    ]
    assert plan.total_minor == spec["totals"]["dr_functional_minor"]
    assert plan.gl_date == recon.rec.period_end
    assert plan.description == "Bank charges"
    assert (
        recon.session.scalars(select(ReconciliationAdjustment)).all() == []
    )  # a plan saves nothing


def test_propose_saves_a_pending_adjustment_and_links_the_exceptions(recon):
    adjustment = adjustments.propose_adjustment(
        recon.session, recon.harriet, recon.rec, "bank_charges"
    )
    assert adjustment.status == "pending_approval" and adjustment.journal_id is None
    assert adjustment.prepared_by_user_id == recon.harriet
    assert adjustment.total_minor == 7000 and adjustment.gl_date == recon.rec.period_end
    fees = flow.exceptions(recon, "bank_fee", "open")
    assert len(fees) == 2 and {e.adjustment_id for e in fees} == {adjustment.id}
    assert (
        recon.session.scalars(
            select(JournalHeader).where(JournalHeader.source == "bank_charges")
        ).all()
        == []
    )
    prepared = recon.session.scalars(
        select(AuditLog).where(AuditLog.action == "reconciliation_adjustment.prepared")
    ).one()
    assert prepared.actor_user_id == recon.harriet


def test_only_one_pending_adjustment_per_kind_and_the_other_kind_is_free(recon):
    first = adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "bank_charges")
    with refused("adjustment_pending", 409) as check:
        adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "bank_charges")
    assert check.error.extra["adjustment_id"] == first.id
    other = adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "suspense")
    assert other.kind == "suspense" and other.total_minor == 240000
    # Once the first is rejected a new one may be prepared.
    adjustments.reject_adjustment(recon.session, recon.richard, recon.rec, first.id, "wrong period")
    again = adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "bank_charges")
    assert again.id != first.id and again.status == "pending_approval"


def test_propose_refuses_an_unknown_kind_and_nothing_to_adjust(recon):
    with refused("invalid_kind", 422):
        adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "writeoff")
    flow.confirm_bar_proposals(recon)
    flow.post_bar_adjustments(recon)
    with refused("nothing_to_adjust", 422):
        adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "bank_charges")
    with refused("nothing_to_adjust"):
        adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "suspense")


def test_the_approver_must_be_a_different_user_from_the_preparer(recon):
    adjustment = adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "suspense")
    with refused("segregation_of_duties", 403):
        adjustments.approve_adjustment(recon.session, recon.harriet, recon.rec, adjustment.id)
    assert adjustment.status == "pending_approval"
    assert (
        recon.session.scalars(
            select(JournalHeader).where(JournalHeader.source == "bank_suspense")
        ).all()
        == []
    )
    approved = adjustments.approve_adjustment(
        recon.session, recon.richard, recon.rec, adjustment.id
    )
    assert approved.status == "posted" and approved.approved_by_user_id == recon.richard


def test_approving_posts_matches_the_lines_resolves_exceptions_and_opens_suspense(recon):
    adjustment = adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "suspense")
    before = sessions.reconciliation_figures(recon.session, recon.rec)
    adjustments.approve_adjustment(recon.session, recon.richard, recon.rec, adjustment.id)
    journal = recon.session.get(JournalHeader, adjustment.journal_id)
    assert journal.source == "bank_suspense" and journal.status == "posted"
    assert journal.source_reference.startswith(recon.rec.session_number)
    (exception,) = flow.exceptions(recon, "unmatched_bank")
    assert exception.status == "resolved" and exception.adjustment_id == adjustment.id
    assert exception.resolved_by_user_id == recon.richard and exception.match_id is not None
    (match,) = flow.active_matches(recon, "adjustment")
    assert match.match_type == "adjustment" and match.reason is None
    bank_ids, entry_ids = flow.match_pair(recon, match)
    assert bank_ids == [exception.bank_transaction_id]
    entry = recon.session.get(LedgerEntry, entry_ids[0])
    assert entry.journal_id == journal.id and entry.bank_ref == "BT-1004"
    after = sessions.reconciliation_figures(recon.session, recon.rec)
    assert after.adjustments_minor == 240000
    assert after.ledger_before_adjustments_minor == before.ledger_before_adjustments_minor
    # Approving the same adjustment again is refused.
    with refused("invalid_status", 409):
        adjustments.approve_adjustment(recon.session, recon.richard, recon.rec, adjustment.id)


def test_rejecting_an_adjustment_keeps_the_exceptions_open(recon):
    adjustment = adjustments.propose_adjustment(
        recon.session, recon.harriet, recon.rec, "bank_charges"
    )
    with refused("invalid_reason"):
        adjustments.reject_adjustment(recon.session, recon.richard, recon.rec, adjustment.id, "")
    rejected = adjustments.reject_adjustment(
        recon.session, recon.richard, recon.rec, adjustment.id, "wrong fee account"
    )
    assert rejected.status == "rejected" and rejected.rejection_reason == "wrong fee account"
    assert rejected.rejected_by_user_id == recon.richard and rejected.journal_id is None
    assert len(flow.exceptions(recon, "bank_fee", "open")) == 2
    assert (
        recon.session.scalars(
            select(JournalHeader).where(JournalHeader.source == "bank_charges")
        ).all()
        == []
    )
    with refused("invalid_status", 409):
        adjustments.approve_adjustment(recon.session, recon.richard, recon.rec, adjustment.id)
    with refused("invalid_status"):
        adjustments.reject_adjustment(
            recon.session, recon.richard, recon.rec, adjustment.id, "again"
        )


def test_an_adjustment_of_another_session_is_not_found(recon):
    adjustment = adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "suspense")
    other = small_reconciliation(recon, account=_second_account(recon))
    with refused("not_found", 404):
        adjustments.approve_adjustment(recon.session, recon.richard, other, adjustment.id)
    with refused("not_found"):
        adjustments.approve_adjustment(recon.session, recon.richard, other, 10**9)


def test_a_row_of_a_pending_adjustment_cannot_be_matched_by_hand(recon):
    adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "bank_charges")
    _, entry = _post_manual_journal(recon, -2500, reference="FEE-ELSEWHERE")
    matching.identify_breaks(recon.session, recon.harriet, recon.rec)
    with refused("row_in_pending_adjustment", 409):
        manual.create_manual_match(
            recon.session,
            recon.harriet,
            recon.rec,
            [recon.labels["S07"]],
            [entry.id],
            "fee already booked",
        )


def test_an_adjustment_survives_a_new_run_of_matching(recon):
    adjustment = adjustments.propose_adjustment(
        recon.session, recon.harriet, recon.rec, "bank_charges"
    )
    matching.match_transactions(
        recon.session, recon.harriet, recon.rec
    )  # supersedes old exceptions
    adjustments.approve_adjustment(recon.session, recon.richard, recon.rec, adjustment.id)
    assert {e.status for e in flow.exceptions(recon, "bank_fee")} == {"resolved"}
    assert len(flow.active_matches(recon, "adjustment")) == 2


def test_an_adjustment_whose_rows_changed_is_stale(recon):
    adjustment = adjustments.propose_adjustment(
        recon.session, recon.harriet, recon.rec, "bank_charges"
    )
    for exception in flow.exceptions(recon, "bank_fee", "open"):
        exception.status = "resolved"  # changed behind the adjustment's back
        exception.resolved_by_user_id = recon.harriet
        exception.resolved_at = utc_now()
    recon.session.flush()
    with refused("adjustment_stale", 409):
        adjustments.approve_adjustment(recon.session, recon.richard, recon.rec, adjustment.id)
    assert (
        recon.session.scalars(
            select(JournalHeader).where(JournalHeader.source == "bank_charges")
        ).all()
        == []
    )


def test_a_closed_period_refuses_to_prepare_the_adjustment(recon):
    from app.models import FinancialPeriod

    period = recon.session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == recon.mcuk,
            FinancialPeriod.start_date <= recon.rec.period_end,
            FinancialPeriod.end_date >= recon.rec.period_end,
        )
    ).one()
    period.status = "closed"
    recon.session.flush()
    with refused("period_not_open", 409):
        adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "bank_charges")
    assert recon.session.scalars(select(ReconciliationAdjustment)).all() == []


def test_money_in_on_a_fee_row_and_money_out_to_suspense_reverse_the_sides(recon):
    rec = small_reconciliation(
        recon,
        account=_second_account(recon),
    )
    fee = adjustments.propose_adjustment(recon.session, recon.harriet, rec, "bank_charges")
    suspense = adjustments.propose_adjustment(recon.session, recon.harriet, rec, "suspense")
    assert (fee.total_minor, suspense.total_minor) == (1000, 2500)
    adjustments.approve_adjustment(recon.session, recon.richard, rec, fee.id)
    adjustments.approve_adjustment(recon.session, recon.richard, rec, suspense.id)

    def lines(adjustment):
        return [
            (x.line_number, x.account_id, x.side, x.transaction_amount_minor, x.bank_ref)
            for x in recon.session.scalars(
                select(JournalLine)
                .where(JournalLine.journal_id == adjustment.journal_id)
                .order_by(JournalLine.line_number)
            )
        ]

    codes = {_gl_id(recon, c): c for c in ("1011", "6500", "2900")}
    refund = [(n, codes[a], s, amt, ref) for n, a, s, amt, ref in lines(fee)]
    assert refund == [(1, "1011", "Dr", 1000, "BT-9001"), (2, "6500", "Cr", 1000, "BT-9001")]
    paid = [(n, codes[a], s, amt, ref) for n, a, s, amt, ref in lines(suspense)]
    assert paid == [
        (1, "2900", "Dr", 2000, "BT-9002"),
        (2, "1011", "Cr", 2000, "BT-9002"),
        (3, "1011", "Dr", 500, "BT-9003"),
        (4, "2900", "Cr", 500, "BT-9003"),
    ]
    assert recon.session.get(JournalHeader, suspense.journal_id).description == (
        "Unidentified items to suspense"
    )
    figures = sessions.reconciliation_figures(recon.session, rec)
    assert figures.adjustments_minor == 1000 - 2000 + 500
    closing = 100000 + sum(amount for *_, amount in SMALL_ROWS)
    assert figures.statement_closing_minor == closing
    assert figures.unreconciled_difference_minor == closing - figures.adjusted_ledger_minor


def _eur_account(bw):
    return bank_world.ensure_bank_account(
        bw, code="BA-UK-EUR-01", gl_account_code="1020", currency_code="EUR"
    )


def _rate_on(bw, day) -> str:
    from app.models import ExchangeRate

    return bw.session.scalars(
        select(ExchangeRate.rate).where(
            ExchangeRate.from_currency == "EUR",
            ExchangeRate.to_currency == "GBP",
            ExchangeRate.rate_date == day,
        )
    ).one()


def test_fee_and_suspense_adjustments_on_a_foreign_currency_account_post_at_the_period_end_rate(
    recon,
):
    """Day 5 (AC13): both lines in the account's currency at the exchange_rates rate of the GL
    date (the period end), functional HALF_UP; Day 4 refused this."""
    rec = small_reconciliation(recon, account=_eur_account(recon))
    rate = _rate_on(recon, rec.period_end)
    codes = {_gl_id(recon, c): c for c in ("1020", "6500", "2900")}
    posted = {}
    for kind in ("bank_charges", "suspense"):
        plan = adjustments.plan_adjustment(recon.session, rec, kind)
        assert {line.currency_code for line in plan.lines} == {"EUR"}
        assert {line.exchange_rate for line in plan.lines} == {rate}
        adjustment = adjustments.propose_adjustment(recon.session, recon.harriet, rec, kind)
        posted[kind] = adjustments.approve_adjustment(
            recon.session, recon.richard, rec, adjustment.id
        )
    from decimal import ROUND_HALF_UP, Decimal

    def half_up(amount):
        return int((Decimal(amount) * Decimal(rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP))

    def lines(adjustment):
        return [
            (
                codes[x.account_id],
                x.side,
                x.currency_code,
                x.transaction_amount_minor,
                x.exchange_rate,
                x.functional_amount_minor,
                x.bank_ref,
            )
            for x in recon.session.scalars(
                select(JournalLine)
                .where(JournalLine.journal_id == adjustment.journal_id)
                .order_by(JournalLine.line_number)
            )
        ]

    assert lines(posted["bank_charges"]) == [
        ("1020", "Dr", "EUR", 1000, rate, half_up(1000), "BT-9001"),
        ("6500", "Cr", "EUR", 1000, rate, half_up(1000), "BT-9001"),
    ]
    assert lines(posted["suspense"]) == [
        ("2900", "Dr", "EUR", 2000, rate, half_up(2000), "BT-9002"),
        ("1020", "Cr", "EUR", 2000, rate, half_up(2000), "BT-9002"),
        ("1020", "Dr", "EUR", 500, rate, half_up(500), "BT-9003"),
        ("2900", "Cr", "EUR", 500, rate, half_up(500), "BT-9003"),
    ]
    for adjustment in posted.values():
        header = recon.session.get(JournalHeader, adjustment.journal_id)
        assert header.status == "posted"
        assert header.total_debit_minor == header.total_credit_minor
    # The reconciliation figures stay in the account's currency.
    figures = sessions.reconciliation_figures(recon.session, rec)
    assert figures.currency_code == "EUR"
    assert figures.adjustments_minor == 1000 - 2000 + 500


def test_a_foreign_currency_adjustment_needs_a_rate_for_the_period_end(recon):
    rec = small_reconciliation(recon, account=_eur_account(recon), period_end="2026-10-30")
    assert rec.period_end.isoformat() == "2026-10-30"  # no EUR rate on this date
    for kind in ("bank_charges", "suspense"):
        with refused("rate_not_found", 422):
            adjustments.plan_adjustment(recon.session, rec, kind)
        with refused("rate_not_found"):
            adjustments.propose_adjustment(recon.session, recon.harriet, rec, kind)
    assert recon.session.scalars(select(ReconciliationAdjustment)).all() == []


def test_a_foreign_currency_suspense_item_clears_at_the_clearing_date_rate(recon):
    from app.engines.banking import suspense

    rec = small_reconciliation(recon, account=_eur_account(recon))
    adjustment = adjustments.propose_adjustment(recon.session, recon.harriet, rec, "suspense")
    adjustments.approve_adjustment(recon.session, recon.richard, rec, adjustment.id)
    from app.models import SuspenseItem

    item = recon.session.scalars(
        select(SuspenseItem).where(SuspenseItem.amount_minor == -2000)
    ).one()
    suspense.prepare_clearance(
        recon.session,
        recon.harriet,
        item.id,
        {"account_code": "6500", "gl_date": "2026-10-31", "reason": "Supplier payment cleared"},
    )
    suspense.approve_clearance(recon.session, recon.richard, item.id)
    rate = _rate_on(recon, date(2026, 10, 31))
    shape = [
        (x.currency_code, x.transaction_amount_minor, x.exchange_rate, x.functional_amount_minor)
        for x in recon.session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == item.clearing_journal_id)
            .order_by(JournalLine.line_number)
        )
    ]
    assert shape == [("EUR", 2000, rate, 1745)] * 2  # 2000 x 0.8725 = 1745.0


# --- submit, sign-off, rejection of the sign-off ---------------------------------------------


def test_submit_records_who_and_when_and_moves_to_pending_signoff(recon):
    flow.confirm_bar_proposals(recon)
    flow.post_bar_adjustments(recon)
    assert close.blocking_reasons(recon.session, recon.rec) == []
    submitted = close.submit_reconciliation(recon.session, recon.harriet, recon.rec)
    assert submitted.status == "pending_signoff"
    assert submitted.submitted_by_user_id == recon.harriet and submitted.submitted_at is not None
    assert submitted.signed_off_by_user_id is None
    assert submitted.unreconciled_difference_minor is None  # no snapshot before sign-off
    with refused("invalid_status", 409):
        close.submit_reconciliation(recon.session, recon.harriet, recon.rec)


def test_sign_off_is_refused_when_the_difference_is_not_zero(recon):
    flow.confirm_bar_proposals(recon)
    flow.post_bar_adjustments(recon)
    close.submit_reconciliation(recon.session, recon.harriet, recon.rec)
    _post_manual_journal(recon, 12345, gl_date="2026-10-31", reference="LATE-ENTRY")
    with refused("reconciliation_blocked", 409) as check:
        close.close_reconciliation(recon.session, recon.richard, recon.rec)
    difference = [r for r in check.error.extra["reasons"] if r["code"] == "unreconciled_difference"]
    assert difference and difference[0]["difference_minor"] == -12345
    assert recon.rec.status == "pending_signoff"
    assert recon.rec.unreconciled_difference_minor is None


def test_a_rejected_sign_off_returns_to_in_progress_with_the_reason(recon):
    flow.confirm_bar_proposals(recon)
    flow.post_bar_adjustments(recon)
    close.submit_reconciliation(recon.session, recon.harriet, recon.rec)
    with refused("invalid_reason"):
        close.reject_signoff(recon.session, recon.richard, recon.rec, "no")
    rejected = close.reject_signoff(
        recon.session, recon.richard, recon.rec, "unpresented list is old"
    )
    assert rejected.status == "in_progress"
    assert rejected.rejection_reason == "unpresented list is old"
    assert rejected.rejected_by_user_id == recon.richard and rejected.rejected_at is not None
    assert rejected.submitted_by_user_id is None
    with refused("invalid_status", 409):
        close.reject_signoff(recon.session, recon.richard, recon.rec, "twice over")
    with refused("invalid_status"):
        close.close_reconciliation(recon.session, recon.richard, recon.rec)
    # The preparer can work again and resubmit; sign-off then succeeds.
    close.submit_reconciliation(recon.session, recon.harriet, recon.rec)
    assert recon.rec.rejection_reason is None
    assert close.close_reconciliation(recon.session, recon.richard, recon.rec).status == "closed"
    assert {
        a.action
        for a in recon.session.scalars(select(AuditLog))
        if a.action.startswith("reconciliation_session.")
    } >= {"reconciliation_session.rejected", "reconciliation_session.signed_off"}


def test_sign_off_snapshots_every_column_and_the_live_figures_stop_moving(recon):
    flow.finish_bar(recon)
    snapshot = sessions.reconciliation_figures(recon.session, recon.rec).snapshot()
    assert all(value is not None for value in snapshot.values())
    _post_manual_journal(recon, 999, gl_date="2026-10-31", reference="AFTER-CLOSE")
    assert sessions.reconciliation_figures(recon.session, recon.rec).snapshot() == snapshot


def test_sign_off_is_refused_while_an_adjustment_is_pending_even_if_forced_through_status(recon):
    flow.confirm_bar_proposals(recon)
    adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "bank_charges")
    recon.rec.status = "pending_signoff"  # forced, as a stale caller might
    recon.rec.submitted_by_user_id = recon.harriet
    recon.rec.submitted_at = utc_now()
    recon.session.flush()
    with refused("reconciliation_blocked", 409) as check:
        close.close_reconciliation(recon.session, recon.richard, recon.rec)
    assert "adjustment_pending" in {r["code"] for r in check.error.extra["reasons"]}


def test_an_open_currency_mismatch_blocks_the_sign_off(recon):
    # A ledger entry on the bank GL account in another currency cannot be reconciled in GBP.
    flow.confirm_bar_proposals(recon)
    flow.post_bar_adjustments(recon)
    exception = ReconciliationException(
        session_id=recon.rec.id,
        exception_type="currency_mismatch",
        rule="currency",
        ledger_entry_id=recon.labels["L8"],
        amount_minor=1,
        status="open",
        created_by_user_id=recon.harriet,
    )
    recon.session.add(exception)
    recon.session.flush()
    with refused("reconciliation_blocked") as check:
        close.submit_reconciliation(recon.session, recon.harriet, recon.rec)
    assert "open_currency_mismatch" in {r["code"] for r in check.error.extra["reasons"]}


def test_unknown_reconciliation_ids_are_not_found(recon):
    with refused("not_found", 404):
        close.submit_reconciliation(recon.session, recon.harriet, 10**9)
    with refused("not_found"):
        manual.create_manual_match(recon.session, recon.harriet, 10**9, [1], [1], "reason")
