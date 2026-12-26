"""Bar D end to end at engine level, and A's bank part, from the frozen YAML (piece P2).

Import, matching and the figures before adjustments are asserted in `test_bank_matching_bar.py`.
Here the reconciler (`harriet.lowe`) confirms the two proposals with the YAML reasons, prepares and
`richard.ashworth` approves the bank charges and suspense adjustments, the posted journals are
compared with D-J1 and D-J2 line by line, the reconciliation is submitted and signed off, and every
row of `expected.figures` is read from the closed snapshot. Every expected value is read from
scenario-D.yaml / scenario-A.yaml at run time; only the mapping from a figure's label to the
snapshot column is written here (and a test checks every YAML row is mapped).

Note: the YAML says the manual matches were confirmed "on 2026-10-31"; the engine stamps its own
clock time, so only the user and the reason are asserted.
"""

import re
from datetime import date

import ap_world
import bank_world
import gl_world
import pytest
import test_bank_workflow_helpers as flow
from bank_world import scenario_d
from sqlalchemy import select
from sqlalchemy.exc import DatabaseError

from app.engines.banking import adjustments, close, manual, matching, sessions
from app.engines.errors import DocumentError
from app.models import (
    AuditLog,
    BankTransaction,
    ChartOfAccount,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    ReconciliationAdjustment,
    ReconciliationException,
    SuspenseItem,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon
closed_template = flow.closed_template
closed = flow.closed

# figure label (start) -> snapshot columns: (count column, minor column); either may be None.
FIGURE_COLUMNS = {
    "Statement rows imported": ("statement_rows_imported", None),
    "Duplicate rows excluded": ("duplicate_rows_excluded", None),
    "Statement closing balance": (None, "statement_closing_minor"),
    "Ledger balance before adjustments": (None, "ledger_before_adjustments_minor"),
    "Unadjusted difference": (None, "unadjusted_difference_minor"),
    "Auto-matched pairs": ("auto_matched_pairs", None),
    "Reference-mismatch exceptions": ("reference_mismatch_count", None),
    "Bank fees": ("bank_fee_rows", "bank_fees_minor"),
    "Unmatched bank items to suspense": ("unmatched_bank_rows", "unmatched_bank_minor"),
    "Unpresented payments": ("unpresented_payment_count", "unpresented_payments_minor"),
    "Deposits in transit": ("deposit_in_transit_count", "deposits_in_transit_minor"),
    "Adjusted ledger balance": (None, "adjusted_ledger_minor"),
    "Reconciled bank balance": (None, "reconciled_bank_minor"),
    "Unreconciled difference": (None, "unreconciled_difference_minor"),
}


def _expected() -> dict:
    return scenario_d()["expected"]


def _journal_spec(journal_id: str) -> dict:
    (spec,) = [j for j in _expected()["journals"] if j["id"] == journal_id]
    return spec


def _adjustment(bw, kind: str) -> ReconciliationAdjustment:
    return bw.session.scalars(
        select(ReconciliationAdjustment).where(
            ReconciliationAdjustment.session_id == bw.rec.id,
            ReconciliationAdjustment.kind == kind,
            ReconciliationAdjustment.status == "posted",
        )
    ).one()


def _posted_lines(bw, journal: JournalHeader) -> list[dict]:
    codes = dict(bw.session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    lines = bw.session.scalars(
        select(JournalLine)
        .where(JournalLine.journal_id == journal.id)
        .order_by(JournalLine.line_number)
    ).all()
    return [
        {
            "line": line.line_number,
            "account": codes[line.account_id],
            "side": line.side,
            "txn_currency": line.currency_code,
            "txn_amount_minor": line.transaction_amount_minor,
            "rate": str(line.exchange_rate),
            "functional_amount_minor": line.functional_amount_minor,
            "bank_ref": line.bank_ref,
        }
        for line in lines
    ]


def _assert_journal_matches_bar(bw, adjustment: ReconciliationAdjustment, journal_id: str) -> None:
    spec = _journal_spec(journal_id)
    journal = bw.session.get(JournalHeader, adjustment.journal_id)
    assert journal.status == spec["status"].lower() == "posted"
    assert journal.gl_date == date.fromisoformat(spec["gl_date"])
    assert journal.total_debit_minor == spec["totals"]["dr_functional_minor"]
    assert journal.total_credit_minor == spec["totals"]["cr_functional_minor"]
    assert journal.description == spec["description"]
    assert journal.prepared_by_user_id == bw.harriet
    assert journal.approved_by_user_id == bw.richard
    assert journal.approved_by_user_id != journal.prepared_by_user_id
    assert journal.posted_by_user_id == bw.richard
    assert journal.journal_number.startswith("BK-UK-2026-10-")
    posted = _posted_lines(bw, journal)
    assert len(posted) == len(spec["lines"])
    for line, wanted in zip(posted, spec["lines"], strict=True):
        assert line == {
            "line": wanted["line"],
            "account": wanted["account"],
            "side": wanted["side"],
            "txn_currency": wanted["txn_currency"],
            "txn_amount_minor": wanted["txn_amount_minor"],
            "rate": wanted["rate"],
            "functional_amount_minor": wanted["functional_amount_minor"],
            "bank_ref": wanted["dimensions"]["bank_ref"],
        }
    # Every ledger entry of the journal carries the same bank_ref as its line.
    entries = bw.session.scalars(
        select(LedgerEntry).where(LedgerEntry.journal_id == journal.id).order_by(LedgerEntry.id)
    ).all()
    assert [e.bank_ref for e in entries] == [w["dimensions"]["bank_ref"] for w in spec["lines"]]
    assert sum(e.debit_minor for e in entries) == sum(e.credit_minor for e in entries)


def test_the_fee_journal_is_d_j1_line_by_line(closed):
    _assert_journal_matches_bar(closed, _adjustment(closed, "bank_charges"), "D-J1")


def test_the_suspense_journal_is_d_j2_line_by_line(closed):
    _assert_journal_matches_bar(closed, _adjustment(closed, "suspense"), "D-J2")


def test_the_adjustments_record_preparer_approver_totals_and_dates(closed):
    for kind, journal_id in (("bank_charges", "D-J1"), ("suspense", "D-J2")):
        adjustment = _adjustment(closed, kind)
        spec = _journal_spec(journal_id)
        assert adjustment.prepared_by_user_id == closed.harriet
        assert adjustment.approved_by_user_id == closed.richard
        assert adjustment.total_minor == spec["totals"]["dr_functional_minor"]
        assert adjustment.gl_date == date.fromisoformat(spec["gl_date"])
        assert adjustment.journal_id is not None


def test_the_auto_matches_stay_the_five_r1_pairs(closed):
    expected = {(closed.labels[s], closed.labels[led]) for s, led in _expected()["auto_matches"]}
    found = {
        (bank[0], ledger[0])
        for bank, ledger in (flow.match_pair(closed, m) for m in flow.active_matches(closed, "R1"))
    }
    assert found == expected and len(expected) == 5


def test_the_manual_matches_are_the_two_bar_pairs_with_their_reasons(closed):
    spec = scenario_d()["inputs"]["manual_matches"]
    assert spec["confirmed_by"] == "reconciler"
    confirmed = flow.active_matches(closed, "R2_confirmed")
    assert len(confirmed) == len(spec["matches"]) == 2
    by_pair = {tuple(map(tuple, flow.match_pair(closed, m))): m for m in confirmed}
    for wanted in spec["matches"]:
        key = ((closed.labels[wanted["statement_row"]],), (closed.labels[wanted["ledger_id"]],))
        match = by_pair[key]
        assert match.match_type == "manual" and match.reason == wanted["reason"]
        assert match.created_by_user_id == closed.harriet
    for reference_mismatch in _expected()["reference_mismatches"]:
        assert reference_mismatch["manually_matched"] is True
        row = closed.labels[reference_mismatch["statement_row"]]
        (proposal,) = [
            e for e in flow.exceptions(closed, "reference_mismatch") if e.bank_transaction_id == row
        ]
        assert proposal.status == "resolved" and proposal.match_id is not None
        assert proposal.resolved_by_user_id == closed.harriet


def test_the_adjustment_matches_tie_each_fee_and_suspense_row_to_its_journal_line(closed):
    adjustment_matches = flow.active_matches(closed, "adjustment")
    wanted = {
        row["statement_row"]: row["journal"]
        for row in _expected()["bank_fees"] + _expected()["unmatched_bank"]
    }
    assert len(adjustment_matches) == len(wanted) == 3
    for match in adjustment_matches:
        (bank_id,), (entry_id,) = flow.match_pair(closed, match)
        row = closed.session.get(BankTransaction, bank_id)
        entry = closed.session.get(LedgerEntry, entry_id)
        label = next(k for k, v in closed.labels.items() if v == bank_id and k.startswith("S"))
        journal = closed.session.get(JournalHeader, entry.journal_id)
        assert match.match_type == "adjustment" and row.status == "matched"
        assert entry.bank_ref == row.bank_txn_id
        assert _adjustment_of(closed, journal).kind == (
            "bank_charges" if wanted[label] == "D-J1" else "suspense"
        )
        assert entry.transaction_amount_minor == abs(row.amount_minor)


def _adjustment_of(bw, journal: JournalHeader) -> ReconciliationAdjustment:
    return bw.session.scalars(
        select(ReconciliationAdjustment).where(ReconciliationAdjustment.journal_id == journal.id)
    ).one()


def test_the_exception_lists_after_sign_off(closed):
    labels = closed.labels
    expected = _expected()
    duplicates = flow.exceptions(closed, "duplicate_import")
    assert [(e.bank_transaction_id, e.status) for e in duplicates] == [
        (labels[d["statement_row"]], "excluded") for d in expected["duplicates_excluded"]
    ]
    fees = flow.exceptions(closed, "bank_fee")
    assert {(e.bank_transaction_id, e.amount_minor) for e in fees} == {
        (labels[f["statement_row"]], f["amount_minor"]) for f in expected["bank_fees"]
    }
    unmatched = flow.exceptions(closed, "unmatched_bank")
    assert {(e.bank_transaction_id, e.amount_minor) for e in unmatched} == {
        (labels[u["statement_row"]], u["amount_minor"]) for u in expected["unmatched_bank"]
    }
    for exception in fees + unmatched:
        assert exception.status == "resolved" and exception.adjustment_id is not None
        assert exception.match_id is not None
    unpresented = flow.exceptions(closed, "unpresented_payment")
    assert {(e.ledger_entry_id, e.amount_minor) for e in unpresented} == {
        (labels[p["ledger_id"]], p["amount_minor"]) for p in expected["unpresented_payments"]
    }
    transit = flow.exceptions(closed, "deposit_in_transit")
    assert {(e.ledger_entry_id, e.amount_minor) for e in transit} == {
        (labels[d["ledger_id"]], d["amount_minor"]) for d in expected["deposits_in_transit"]
    }
    assert all(e.status == "timing" for e in unpresented + transit)
    still_open = [
        e
        for e in closed.session.scalars(
            select(ReconciliationException).where(
                ReconciliationException.session_id == closed.rec.id,
                ReconciliationException.status == "open",
            )
        )
    ]
    assert still_open == []


def test_the_suspense_item_for_the_unidentified_receipt(closed):
    (spec,) = _expected()["unmatched_bank"]
    items = list(closed.session.scalars(select(SuspenseItem)))
    assert len(items) == 1
    (item,) = items
    row = closed.session.get(BankTransaction, closed.labels[spec["statement_row"]])
    assert item.bank_transaction_id == row.id and row.bank_txn_id == spec["bank_txn_id"]
    assert item.amount_minor == spec["amount_minor"]
    assert item.status == "open" and item.session_id == closed.rec.id
    assert item.opened_on == date.fromisoformat(_journal_spec(spec["journal"])["gl_date"])
    assert item.journal_id == _adjustment(closed, "suspense").journal_id
    assert item.currency_code == "GBP"


def _count(text: str) -> int:
    return int(re.match(r"\d+", text).group())


def test_every_row_of_the_bars_figures_is_on_the_closed_snapshot(closed):
    rec = closed.rec
    assert rec.status == "closed"
    rows = _expected()["figures"]
    assert len(rows) == 14
    covered = set()
    for row in rows:
        (key,) = [k for k in FIGURE_COLUMNS if row["figure"].startswith(k)]
        covered.add(key)
        count_column, minor_column = FIGURE_COLUMNS[key]
        if count_column:
            assert getattr(rec, count_column) == _count(row["value"]), row["figure"]
        if minor_column:
            assert row["minor"] is not None
            assert getattr(rec, minor_column) == row["minor"], row["figure"]
    assert covered == set(FIGURE_COLUMNS)  # nothing in the YAML is unmapped, nothing unused
    # The session answers with its snapshot, equal to what the live figures say.
    figures = sessions.reconciliation_figures(closed.session, rec)
    assert figures.unreconciled_difference_minor == 0
    assert figures.adjusted_ledger_minor == figures.reconciled_bank_minor
    assert figures.adjustments_minor == figures.adjusted_ledger_minor - (
        figures.ledger_before_adjustments_minor
    )
    unmatched = _expected()["unmatched_bank"][0]["amount_minor"]
    fees = sum(abs(f["amount_minor"]) for f in _expected()["bank_fees"])
    assert figures.adjustments_minor == unmatched - fees


def test_the_ledger_balance_after_adjustments_is_the_ledger_not_a_stored_figure(closed):
    adjusted = next(f for f in _expected()["figures"] if f["figure"].startswith("Adjusted ledger"))
    from app.engines.ledger.queries import account_balance

    assert (
        account_balance(
            closed.session, closed.mcuk, "1010", date.fromisoformat("2026-10-31"),
            transaction_currency="GBP",
        )
        == adjusted["minor"]
    )  # fmt: skip


def test_the_session_is_signed_off_by_a_second_user_and_audited(closed):
    rec = closed.rec
    assert rec.prepared_by_user_id == closed.harriet
    assert rec.submitted_by_user_id == closed.harriet
    assert rec.signed_off_by_user_id == closed.richard
    assert rec.signed_off_by_user_id not in (rec.prepared_by_user_id, rec.submitted_by_user_id)
    assert rec.signed_off_at is not None and rec.submitted_at is not None
    actions = {a.action for a in closed.session.scalars(select(AuditLog))}
    assert {
        "reconciliation_match.matched",
        "reconciliation_adjustment.prepared",
        "reconciliation_adjustment.approved",
        "reconciliation_adjustment.posted",
        "suspense_item.created",
        "reconciliation_session.submitted",
        "reconciliation_session.signed_off",
    } <= actions
    signoff = closed.session.scalars(
        select(AuditLog).where(AuditLog.action == "reconciliation_session.signed_off")
    ).one()
    assert signoff.actor_user_id == closed.richard and signoff.entity_id == str(rec.id)


def test_a_closed_session_and_everything_under_it_is_frozen(closed):
    with pytest.raises(DocumentError) as refused:
        manual.create_manual_match(closed.session, closed.harriet, closed.rec, [1], [1], "reason")
    assert refused.value.code == "invalid_status" and refused.value.http_status == 409
    with pytest.raises(DocumentError):
        adjustments.propose_adjustment(closed.session, closed.harriet, closed.rec, "suspense")
    with pytest.raises(DocumentError):
        matching.identify_breaks(closed.session, closed.harriet, closed.rec)
    # The triggers refuse a direct change too (matches, exceptions, snapshot).
    exception = closed.session.scalars(
        select(ReconciliationException).where(ReconciliationException.session_id == closed.rec.id)
    ).first()
    exception.note = "tampered"
    with pytest.raises(DatabaseError):
        closed.session.flush()
    closed.session.rollback()
    closed.rec.unreconciled_difference_minor = 1
    with pytest.raises(DatabaseError):
        closed.session.flush()
    closed.session.rollback()


def test_a_bt_1005_matches_pay_uk_3310_with_difference_zero_and_its_bank_ref(closed):
    scen_a = ap_world.scenario("A")
    line = scen_a["inputs"]["bank_statement_line"]
    figure = scen_a["expected"]["figures"]["bank_reconciliation_bt_1005"]
    (row,) = closed.session.scalars(
        select(BankTransaction).where(BankTransaction.bank_txn_id == line["id"])
    )
    (match,) = [
        m for m in flow.active_matches(closed, "R1") if row.id in flow.match_pair(closed, m)[0]
    ]
    (entry_id,) = flow.match_pair(closed, match)[1]
    entry = closed.session.get(LedgerEntry, entry_id)
    signed = (
        entry.transaction_amount_minor if entry.debit_minor else -entry.transaction_amount_minor
    )
    assert row.amount_minor - signed == figure["difference_minor"] == 0
    assert row.amount_minor == line["amount_minor"]
    assert matching.resolve_bank_refs(closed.session, [entry_id]) == {entry_id: line["id"]}
    shown = {
        ln["entry_id"]: ln
        for ln in sessions.reconciliation_ledger_lines(closed.session, closed.rec)
    }[entry_id]
    payment_number = scen_a["inputs"]["payment"]["id"]
    assert payment_number in (shown["displayed_reference"] or "") + shown["source_reference"]
    assert shown["bank_ref"] == line["id"]


# --- the order of work: refusals before the proposals and adjustments are done ---------------


def test_submit_is_refused_before_the_proposals_and_adjustments_are_done(recon):
    with pytest.raises(DocumentError) as refused:
        close.submit_reconciliation(recon.session, recon.harriet, recon.rec)
    error = refused.value
    assert error.code == "reconciliation_blocked" and error.http_status == 409
    codes = {r["code"] for r in error.extra["reasons"]}
    assert {
        "open_reference_mismatch",
        "open_bank_fee",
        "open_unmatched_bank",
        "unreconciled_difference",
    } <= codes
    counts = {r["code"]: r["count"] for r in error.extra["reasons"]}
    assert counts["open_reference_mismatch"] == 2
    assert counts["open_bank_fee"] == len(_expected()["bank_fees"])
    assert counts["open_unmatched_bank"] == len(_expected()["unmatched_bank"])
    assert recon.rec.status == "in_progress"


def test_submit_is_still_refused_with_a_pending_adjustment(recon):
    flow.confirm_bar_proposals(recon)
    adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "bank_charges")
    adjustment = adjustments.propose_adjustment(recon.session, recon.harriet, recon.rec, "suspense")
    adjustments.approve_adjustment(recon.session, recon.richard, recon.rec, adjustment.id)
    with pytest.raises(DocumentError) as refused:
        close.submit_reconciliation(recon.session, recon.harriet, recon.rec)
    codes = {r["code"] for r in refused.value.extra["reasons"]}
    assert "adjustment_pending" in codes and "open_bank_fee" in codes


def test_sign_off_needs_a_submitted_reconciliation(recon):
    with pytest.raises(DocumentError) as refused:
        close.close_reconciliation(recon.session, recon.richard, recon.rec)
    assert refused.value.code == "invalid_status" and refused.value.http_status == 409
    flow.confirm_bar_proposals(recon)
    flow.post_bar_adjustments(recon)
    with pytest.raises(DocumentError) as still:
        close.close_reconciliation(recon.session, recon.richard, recon.rec)
    assert still.value.code == "invalid_status"  # ready, but not yet submitted


def test_sign_off_is_refused_for_the_preparer_and_the_submitter(recon):
    flow.confirm_bar_proposals(recon)
    flow.post_bar_adjustments(recon)
    james = recon.u("james.holloway")
    close.submit_reconciliation(recon.session, james, recon.rec)  # preparer is harriet.lowe
    for user in (recon.harriet, james):
        with pytest.raises(DocumentError) as refused:
            close.close_reconciliation(recon.session, user, recon.rec)
        assert refused.value.code == "segregation_of_duties" and refused.value.http_status == 403
    assert recon.rec.status == "pending_signoff"
    closed_rec = close.close_reconciliation(recon.session, recon.richard, recon.rec)
    assert closed_rec.status == "closed" and closed_rec.signed_off_by_user_id == recon.richard


def test_the_session_row_cannot_close_for_its_preparer_even_by_direct_update(recon):
    flow.confirm_bar_proposals(recon)
    flow.post_bar_adjustments(recon)
    close.submit_reconciliation(recon.session, recon.richard, recon.rec)
    recon.rec.signed_off_by_user_id = recon.harriet  # the preparer
    recon.rec.status = "closed"
    with pytest.raises(DatabaseError):
        recon.session.flush()
    recon.session.rollback()
