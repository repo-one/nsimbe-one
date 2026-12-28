"""Day 4 P1: matching rules R0-R5, tie-breaks, re-runs, carry-forward, currency mismatch and the
reconciliation figures / read helpers, on small purpose-built ledgers (the bar is in
test_bank_matching_bar.py). Amounts and references here are test data, not bar figures; the
adjustment journals in the figures test are built from the bar's expected D-J1 / D-J2 lines."""

from datetime import date, datetime

import ap_world
import bank_world
import gl_world
import pytest
from ap_world import post_revaluation_fixture
from bank_world import (
    amount_text,
    ensure_bank_account,
    scenario_d,
    standard_mapping_row,
)
from sqlalchemy import select

from app.engines.banking import accounts, matching, sessions, statements
from app.engines.errors import DocumentError
from app.engines.ledger import service
from app.engines.ledger.service import JournalInput, LineInput
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import (
    AuditLog,
    BankTransaction,
    ChartOfAccount,
    LedgerEntry,
    ReconciliationAdjustment,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationMatchItem,
    ReconciliationSession,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
bank = bank_world.bank
recon = bank_world.recon

OCT = (date(2026, 10, 1), date(2026, 10, 31))


# --- helpers ---------------------------------------------------------------------------------


def post_cash(bw, on, amount, reference=None, line_reference=None, currency=None):
    """A manual journal Dr/Cr 1010 against 3100 (james prepares, richard approves and posts).
    Returns the ledger entry id of the 1010 line. `currency` posts the 1010 line in that currency
    (the amount in that currency; the 3100 line is the functional equivalent)."""
    paying = amount < 0
    size = abs(amount)
    bank_line = LineInput(
        "1010", "Cr" if paying else "Dr", size, currency_code=currency, reference=line_reference
    )
    functional = size if currency is None else (size * 865 + 5000) // 10000
    other = LineInput("3100", "Dr" if paying else "Cr", functional)
    james, richard = bw.u("james.holloway"), bw.richard
    journal = service.create_draft(
        bw.session,
        james,
        JournalInput(
            company_id=bw.mcuk,
            journal_type="standard",
            gl_date=on,
            description="Test bank movement",
            reference=reference,
            lines=[bank_line, other],
        ),
    )
    service.submit(bw.session, james, journal.id)
    service.approve(bw.session, richard, journal.id)
    service.post(bw.session, richard, journal.id)
    account = bw.session.scalars(select(ChartOfAccount).where(ChartOfAccount.code == "1010")).one()
    return bw.session.scalars(
        select(LedgerEntry.id).where(
            LedgerEntry.journal_id == journal.id, LedgerEntry.account_id == account.id
        )
    ).one()


def post_foreign(bw, on, gl_code, amount, rate, functional, reference):
    """A Dr `gl_code` line in EUR (`amount` EUR minor at `rate`) against 2900 in GBP, through the
    sub-ledger entry point (manual journals are GBP only). Returns the ledger entry id."""
    journal = post_subledger_journal(
        bw.session,
        company_id=bw.mcuk,
        source="bank_suspense",
        source_reference=reference,
        gl_date=on,
        description="Test foreign currency bank movement",
        lines=[
            SubledgerLine(gl_code, "Dr", "EUR", amount, rate),
            SubledgerLine("2900", "Cr", "GBP", functional, "1.0000"),
        ],
        prepared_by_user_id=bw.harriet,
        approved_by_user_id=bw.richard,
        posted_by_user_id=bw.richard,
    )
    account = bw.session.scalars(select(ChartOfAccount).where(ChartOfAccount.code == gl_code)).one()
    return bw.session.scalars(
        select(LedgerEntry.id).where(
            LedgerEntry.journal_id == journal.id, LedgerEntry.account_id == account.id
        )
    ).one()


_counter = [0]


def start(bw, rows, *, period=OCT, opening_minor=0, account=None, reference=None):
    """Import `rows` (txn id, date, reference, amount minor) as a balanced statement and start the
    reconciliation. Returns (reconciliation session, bank_transactions by row number)."""
    account = account or ensure_bank_account(bw)
    _counter[0] += 1
    csv_text = bank_world.CSV_HEADER + "\n"
    for txn_id, day, ref, amount in rows:
        csv_text += f"{txn_id},{day},{ref},{amount_text(amount)}\n"
    seen, total = set(), 0
    for txn_id, _day, _ref, amount in rows:
        if txn_id not in seen:
            seen.add(txn_id)
            total += amount
    statement = statements.import_bank_statement(
        bw.session,
        bw.harriet,
        {
            "bank_account_id": account.id,
            "mapping_id": standard_mapping_row(bw, account).id,
            "statement_reference": f"TEST-{_counter[0]}",
            "period_start": period[0].isoformat(),
            "period_end": period[1].isoformat(),
            "opening_balance": amount_text(opening_minor),
            "closing_balance": amount_text(opening_minor + total),
            "file_name": f"test-{_counter[0]}.csv",
            "csv_text": csv_text,
        },
    )
    rec, _result = sessions.start_reconciliation(bw.session, bw.harriet, statement.id)
    rows_by_number = {
        t.row_number: t
        for t in bw.session.scalars(
            select(BankTransaction).where(BankTransaction.statement_id == statement.id)
        )
    }
    return rec, rows_by_number


def exceptions(bw, rec, exception_type=None, status=None):
    query = select(ReconciliationException).where(ReconciliationException.session_id == rec.id)
    if exception_type:
        query = query.where(ReconciliationException.exception_type == exception_type)
    if status:
        query = query.where(ReconciliationException.status == status)
    return list(bw.session.scalars(query.order_by(ReconciliationException.id)))


def live(bw, rec, exception_type=None):
    return [e for e in exceptions(bw, rec, exception_type) if e.status != "superseded"]


def pairs(bw):
    result = {}
    for match in bw.session.scalars(
        select(ReconciliationMatch).where(ReconciliationMatch.status == "active")
    ):
        items = list(
            bw.session.scalars(
                select(ReconciliationMatchItem).where(ReconciliationMatchItem.match_id == match.id)
            )
        )
        bank_id = next(i.bank_transaction_id for i in items if i.bank_transaction_id)
        ledger_id = next(i.ledger_entry_id for i in items if i.ledger_entry_id)
        result[bank_id] = ledger_id
    return result


def refused(code, call, *args, **kwargs):
    with pytest.raises(DocumentError) as raised:
        call(*args, **kwargs)
    assert raised.value.code == code, raised.value.message
    return raised.value


# --- normalisation and match keys --------------------------------------------------------------


def test_reference_normalisation_is_upper_case_with_whitespace_removed():
    assert matching.normalise_reference("  pay-uk\t3301 \n x ") == "PAY-UK3301X"
    assert matching.normalise_reference(None) == "" and matching.normalise_reference("") == ""


def test_a_reference_matches_case_insensitively_and_across_spaces(bank):
    line = post_cash(bank, date(2026, 10, 5), -1000, reference="PAY-UK-3301")
    _rec, rows = start(bank, [("T1", "2026-10-05", "pay-uk- 3301 kestrel", -1000)])
    assert pairs(bank) == {rows[1].id: line}
    line2 = post_cash(bank, date(2026, 11, 4), 2000, reference="inv uk 1187")
    nov = (date(2026, 11, 1), date(2026, 11, 30))
    _rec, rows = start(bank, [("T2", "2026-11-04", "HARBOUR INV UK1187", 2000)], period=nov)
    assert pairs(bank)[rows[1].id] == line2


def test_match_keys_are_every_reference_on_the_journal(bank):
    header_only = post_cash(bank, date(2026, 10, 5), 100, reference="HDR-1")
    line_only = post_cash(bank, date(2026, 10, 5), 200, line_reference="LINE-2")
    both = post_cash(bank, date(2026, 10, 5), 300, reference="HDR-3", line_reference="LINE-3")
    none = post_cash(bank, date(2026, 10, 5), 400)
    adjustment = post_subledger_journal(
        bank.session,
        company_id=bank.mcuk,
        source="bank_charges",
        source_reference="SRC-9",
        gl_date=date(2026, 10, 5),
        description="Bank charges",
        lines=[
            SubledgerLine("6500", "Dr", "GBP", 500, "1.0000", bank_ref="B-9"),
            SubledgerLine("1010", "Cr", "GBP", 500, "1.0000", bank_ref="B-9"),
        ],
        prepared_by_user_id=bank.harriet,
        approved_by_user_id=bank.richard,
        posted_by_user_id=bank.richard,
    )
    rec, _rows = start(bank, [("T1", "2026-10-05", "X", 1)])
    views = {v.entry_id: v for v in matching.candidate_ledger_lines(bank.session, rec)}
    assert (
        views[header_only].match_keys == ("HDR-1",)
        and views[header_only].displayed_reference == "HDR-1"
    )
    assert (
        views[line_only].match_keys == ("LINE-2",)
        and views[line_only].displayed_reference == "LINE-2"
    )
    assert (
        views[both].match_keys == ("HDR-3", "LINE-3")
        and views[both].displayed_reference == "LINE-3"
    )
    assert views[none].match_keys == () and views[none].displayed_reference is None
    (fee_line,) = [v for v in views.values() if v.journal_id == adjustment.id]
    assert fee_line.match_keys == ("SRC-9",) and fee_line.displayed_reference == "SRC-9"
    assert fee_line.stored_bank_ref == "B-9" and fee_line.source == "bank_charges"


def test_a_line_without_any_reference_can_never_match_by_r1(bank):
    line = post_cash(bank, date(2026, 10, 5), 100)
    rec, rows = start(bank, [("T1", "2026-10-05", "ANYTHING AT ALL", 100)])
    assert pairs(bank) == {}
    (proposal,) = live(bank, rec, "reference_mismatch")
    assert (proposal.bank_transaction_id, proposal.ledger_entry_id) == (rows[1].id, line)


# --- rule order, R1 and R2 ---------------------------------------------------------------------


def test_r1_prefers_the_line_whose_reference_appears_over_an_earlier_closer_one(bank):
    wrong = post_cash(bank, date(2026, 10, 10), -500, reference="OTHER-1")
    right = post_cash(bank, date(2026, 10, 12), -500, reference="PAY-77")
    rec, rows = start(bank, [("T1", "2026-10-10", "PAY-77 SUPPLIER", -500)])
    assert pairs(bank) == {rows[1].id: right}
    assert [e.exception_type for e in live(bank, rec)] == ["unpresented_payment"]
    assert live(bank, rec)[0].ledger_entry_id == wrong


def test_r2_proposes_but_never_matches_and_both_sides_leave_r3_to_r5(bank):
    line = post_cash(bank, date(2026, 10, 10), -2500, reference="ABC-1")
    rec, rows = start(bank, [("T1", "2026-10-10", "BANK CHARGE QUARTERLY", -2500)])
    assert pairs(bank) == {} and rows[1].status == "unmatched"
    kinds = [(e.exception_type, e.rule, e.status) for e in live(bank, rec)]
    assert kinds == [("reference_mismatch", "R2", "open")]  # not bank_fee although it says CHARGE
    proposal = live(bank, rec)[0]
    assert (proposal.bank_transaction_id, proposal.ledger_entry_id) == (rows[1].id, line)
    assert proposal.amount_minor == -2500 and proposal.created_by_user_id == bank.harriet


def test_r1_walks_rows_in_date_then_row_order_and_is_one_to_one(bank):
    line = post_cash(bank, date(2026, 10, 10), -100, reference="PAY-5")
    rec, rows = start(
        bank,
        [
            ("T1", "2026-10-11", "PAY-5 LATER ROW", -100),
            ("T2", "2026-10-10", "PAY-5 EARLIER DATE", -100),
        ],
    )
    assert pairs(bank) == {rows[2].id: line}  # the earlier date wins the only line
    (leftover,) = live(bank, rec, "unmatched_bank")
    assert leftover.bank_transaction_id == rows[1].id


@pytest.mark.parametrize("days,matched", [(0, True), (3, True), (4, False)])
def test_the_date_tolerance_is_three_days_by_default(bank, days, matched):
    line = post_cash(bank, date(2026, 10, 10), 700, reference="REF-1")
    _rec, rows = start(bank, [("T1", f"2026-10-{10 + days:02d}", "REF-1", 700)])
    assert (pairs(bank) == {rows[1].id: line}) is matched


def test_the_tolerance_is_a_rule_of_the_bank_account(bank):
    account = ensure_bank_account(bank, rules={"date_tolerance_days": 0})
    post_cash(bank, date(2026, 10, 10), 700, reference="REF-1")
    _rec, rows = start(bank, [("T1", "2026-10-11", "REF-1", 700)], account=account)
    assert pairs(bank) == {}
    accounts.update_reconciliation_rules(
        bank.session, bank.harriet, account.id, {"date_tolerance_days": 1}
    )
    rec2, rows2 = start(
        bank,
        [("T2", "2026-11-01", "REF-1", 700)],
        account=account,
        period=(date(2026, 11, 1), date(2026, 11, 30)),
    )
    assert rows2[1].id not in pairs(bank)  # 22 days apart


def test_amounts_must_have_the_same_sign(bank):
    line = post_cash(bank, date(2026, 10, 10), 700, reference="REF-1")
    rec, rows = start(bank, [("T1", "2026-10-10", "REF-1", -700)])
    assert pairs(bank) == {} and live(bank, rec, "reference_mismatch") == []
    assert [e.exception_type for e in live(bank, rec)] == ["unmatched_bank", "deposit_in_transit"]
    assert live(bank, rec, "deposit_in_transit")[0].ledger_entry_id == line


def test_tie_break_smallest_date_difference(bank):
    far = post_cash(bank, date(2026, 10, 8), 100, reference="REF-1")
    near = post_cash(bank, date(2026, 10, 11), 100, reference="REF-1")
    _rec, rows = start(bank, [("T1", "2026-10-10", "REF-1", 100)])
    assert pairs(bank) == {rows[1].id: near} and far != near


def test_tie_break_equal_gap_takes_the_earliest_gl_date(bank):
    later = post_cash(bank, date(2026, 10, 12), 100, reference="REF-1")
    earlier = post_cash(bank, date(2026, 10, 8), 100, reference="REF-1")
    assert later < earlier  # the later date was posted first (lower entry id): the date must win
    _rec, rows = start(bank, [("T1", "2026-10-10", "REF-1", 100)])
    assert pairs(bank) == {rows[1].id: earlier}


def test_tie_break_equal_gap_and_date_takes_the_lowest_entry_id(bank):
    first = post_cash(bank, date(2026, 10, 10), 100, reference="REF-1")
    second = post_cash(bank, date(2026, 10, 10), 100, reference="REF-1")
    assert first < second
    _rec, rows = start(bank, [("T1", "2026-10-10", "REF-1", 100)])
    assert pairs(bank) == {rows[1].id: first}


def test_r2_uses_the_same_tie_break(bank):
    far = post_cash(bank, date(2026, 10, 8), 100, reference="X-1")
    near = post_cash(bank, date(2026, 10, 9), 100, reference="X-2")
    rec, rows = start(bank, [("T1", "2026-10-10", "NOTHING", 100)])
    (proposal,) = live(bank, rec, "reference_mismatch")
    assert proposal.ledger_entry_id == near
    assert [e.ledger_entry_id for e in live(bank, rec, "deposit_in_transit")] == [far]


# --- R3, R4, R5, R0 ----------------------------------------------------------------------------


def test_r3_fee_keywords_are_case_and_space_insensitive_and_any_sign(bank):
    rec, rows = start(
        bank,
        [
            ("T1", "2026-10-02", "monthly Fee", -300),
            ("T2", "2026-10-03", "CHARG E REFUND", 150),
            ("T3", "2026-10-04", "COFFEE SHOP", -50),  # contains FEE: the rule is a contains test
            ("T4", "2026-10-05", "BACS CREDIT 1", 900),
        ],
    )
    fees = {e.bank_transaction_id: e for e in live(bank, rec, "bank_fee")}
    assert set(fees) == {rows[1].id, rows[2].id, rows[3].id}
    assert fees[rows[2].id].amount_minor == 150 and all(e.rule == "R3" for e in fees.values())
    assert [e.bank_transaction_id for e in live(bank, rec, "unmatched_bank")] == [rows[4].id]


def test_fee_keywords_are_a_rule_of_the_bank_account(bank):
    account = ensure_bank_account(bank, rules={"fee_keywords": "interest, levy"})
    rec, rows = start(
        bank,
        [("T1", "2026-10-02", "Overdraft INTEREST", -10), ("T2", "2026-10-02", "SOME FEE", -20)],
        account=account,
    )
    assert [e.bank_transaction_id for e in live(bank, rec, "bank_fee")] == [rows[1].id]
    assert [e.bank_transaction_id for e in live(bank, rec, "unmatched_bank")] == [rows[2].id]


def test_r5_splits_payments_and_receipts_into_timing_items(bank):
    out = post_cash(bank, date(2026, 10, 3), -4000, reference="P-1")
    inn = post_cash(bank, date(2026, 10, 4), 6000, reference="R-1")
    rec, _rows = start(bank, [("T1", "2026-10-05", "NOT RELATED", 11)])
    by_type = {e.exception_type: e for e in live(bank, rec) if e.rule == "R5"}
    assert by_type["unpresented_payment"].ledger_entry_id == out
    assert by_type["unpresented_payment"].amount_minor == -4000
    assert by_type["deposit_in_transit"].ledger_entry_id == inn
    assert by_type["deposit_in_transit"].amount_minor == 6000
    assert {e.status for e in by_type.values()} == {"timing"}


def test_a_ledger_line_after_the_period_end_is_not_a_candidate(bank):
    post_cash(bank, date(2026, 11, 2), -4000, reference="P-1")
    rec, _rows = start(bank, [("T1", "2026-10-05", "SOMETHING", 5)])
    assert live(bank, rec, "unpresented_payment") == []


def test_r0_inside_the_file_and_the_duplicate_is_excluded_from_everything_else(bank):
    line = post_cash(bank, date(2026, 10, 10), -500, reference="PAY-1")
    rec, rows = start(
        bank,
        [("T1", "2026-10-10", "PAY-1", -500), ("T1", "2026-10-10", "PAY-1", -500)],
    )
    assert rows[2].status == "duplicate" and pairs(bank) == {rows[1].id: line}
    (duplicate,) = live(bank, rec, "duplicate_import")
    assert (duplicate.bank_transaction_id, duplicate.status, duplicate.rule) == (
        rows[2].id,
        "excluded",
        "R0",
    )
    assert [e.exception_type for e in live(bank, rec)] == ["duplicate_import"]


# --- re-running ---------------------------------------------------------------------------------


def test_run_matching_again_keeps_matches_supersedes_open_exceptions_and_recreates_them(bank):
    post_cash(bank, date(2026, 10, 10), -500, reference="PAY-1")
    post_cash(bank, date(2026, 10, 12), 900, reference="REC-1")
    rec, rows = start(
        bank,
        [
            ("T1", "2026-10-10", "PAY-1", -500),
            ("T1", "2026-10-10", "PAY-1", -500),
            ("T2", "2026-10-15", "BANK FEE", -45),
            ("T3", "2026-10-16", "MYSTERY", 77),
        ],
    )
    before = {(e.exception_type, e.bank_transaction_id, e.ledger_entry_id) for e in live(bank, rec)}
    first_pairs = dict(pairs(bank))
    result = matching.match_transactions(bank.session, bank.richard, rec)
    after = {(e.exception_type, e.bank_transaction_id, e.ledger_entry_id) for e in live(bank, rec)}
    assert after == before and pairs(bank) == first_pairs and result.auto_matches == []
    assert (
        result.breaks.superseded == 3
    )  # fee, mystery receipt, deposit in transit (not the duplicate)
    assert len(exceptions(bank, rec, status="superseded")) == 3
    assert (
        len(live(bank, rec, "duplicate_import")) == 1
    )  # excluded exceptions are kept, not repeated
    assert all(e.created_by_user_id == bank.richard for e in exceptions(bank, rec, status="open"))
    assert len(exceptions(bank, rec)) == len(before) + 3
    matching.match_transactions(bank.session, bank.richard, rec)
    assert len(exceptions(bank, rec, status="superseded")) == 3 + 3


def test_a_resolved_exception_survives_a_rerun_and_is_not_raised_again(bank):
    rec, rows = start(
        bank, [("T1", "2026-10-15", "BANK FEE", -45), ("T2", "2026-10-16", "MYSTERY", 77)]
    )
    (fee,) = live(bank, rec, "bank_fee")
    fee.status, fee.resolved_by_user_id, fee.resolved_at = (
        "resolved",
        bank.richard,
        datetime(2026, 10, 31),
    )
    bank.session.flush()
    matching.match_transactions(bank.session, bank.harriet, rec)
    assert [e.status for e in exceptions(bank, rec, "bank_fee")] == ["resolved"]
    assert [e.status for e in exceptions(bank, rec, "unmatched_bank")] == ["superseded", "open"]


def test_a_rejected_proposal_is_not_proposed_again_and_the_row_falls_to_r4(bank):
    line = post_cash(bank, date(2026, 10, 10), -500, reference="ABC-1")
    rec, rows = start(bank, [("T1", "2026-10-10", "UNRELATED", -500)])
    (proposal,) = live(bank, rec, "reference_mismatch")
    proposal.status, proposal.resolution = "resolved", "rejected: not the same payment"
    proposal.resolved_by_user_id, proposal.resolved_at = bank.richard, datetime(2026, 10, 31)
    bank.session.flush()
    matching.identify_breaks(bank.session, bank.harriet, rec)
    assert [e.status for e in exceptions(bank, rec, "reference_mismatch")] == ["resolved"]
    assert [e.bank_transaction_id for e in live(bank, rec, "unmatched_bank")] == [rows[1].id]
    assert [e.ledger_entry_id for e in live(bank, rec, "unpresented_payment")] == [line]


def test_a_new_ledger_line_posted_after_the_session_started_is_picked_up_by_a_rerun(bank):
    rec, rows = start(bank, [("T1", "2026-10-10", "PAY-LATE 5", -500)])
    assert [e.exception_type for e in live(bank, rec)] == ["unmatched_bank"]
    line = post_cash(bank, date(2026, 10, 9), -500, reference="PAY-LATE5")
    result = matching.match_transactions(bank.session, bank.harriet, rec)
    assert len(result.auto_matches) == 1 and pairs(bank) == {rows[1].id: line}
    assert live(bank, rec) == []
    assert bank.session.get(BankTransaction, rows[1].id).status == "matched"


def test_matching_needs_an_in_progress_session(bank):
    rec, _rows = start(bank, [("T1", "2026-10-10", "X", 5)])
    rec.status = "pending_signoff"
    rec.submitted_by_user_id, rec.submitted_at = bank.harriet, datetime(2026, 10, 31)
    bank.session.flush()
    error = refused("invalid_status", matching.match_transactions, bank.session, bank.harriet, rec)
    assert error.http_status == 409
    refused("invalid_status", matching.identify_breaks, bank.session, bank.harriet, rec)


# --- carry-forward and currency ---------------------------------------------------------------


def test_an_unmatched_ledger_line_carries_forward_to_the_next_period(bank):
    line = post_cash(bank, date(2026, 10, 30), -800, reference="PAY-CF")
    october, _ = start(bank, [("O1", "2026-10-02", "SOMETHING", 10)])
    assert [e.ledger_entry_id for e in live(bank, october, "unpresented_payment")] == [line]
    nov = (date(2026, 11, 1), date(2026, 11, 30))
    november, rows = start(
        bank, [("N1", "2026-11-01", "PAY-CF CLEARED", -800)], period=nov, opening_minor=10
    )
    assert pairs(bank) == {rows[1].id: line}
    assert live(bank, november) == []


def test_a_line_matched_in_one_period_is_not_a_candidate_in_the_next(bank):
    line = post_cash(bank, date(2026, 10, 30), -800, reference="PAY-X")
    _october, rows = start(bank, [("O1", "2026-10-30", "PAY-X", -800)])
    assert pairs(bank) == {rows[1].id: line}
    nov = (date(2026, 11, 1), date(2026, 11, 30))
    november, rows2 = start(
        bank, [("N1", "2026-11-03", "PAY-X AGAIN", -800)], period=nov, opening_minor=-800
    )
    assert pairs(bank) == {rows[1].id: line}
    assert [e.exception_type for e in live(bank, november)] == ["unmatched_bank"]


def test_a_foreign_currency_line_on_a_gbp_account_is_a_currency_mismatch(bank):
    eur = post_foreign(bank, date(2026, 10, 5), "1010", 100000, "0.8650", 86500, "EUR-IN")
    gbp = post_cash(bank, date(2026, 10, 6), 300, reference="GBP-IN")
    rec, rows = start(bank, [("T1", "2026-10-06", "GBP-IN", 300)])
    (mismatch,) = live(bank, rec, "currency_mismatch")
    assert (mismatch.ledger_entry_id, mismatch.rule, mismatch.status) == (eur, "currency", "open")
    assert mismatch.amount_minor == 100000
    assert pairs(bank) == {rows[1].id: gbp}
    assert live(bank, rec, "deposit_in_transit") == []  # never a timing item
    figures = sessions.reconciliation_figures(bank.session, rec)
    assert figures.ledger_before_adjustments_minor == 300  # only GBP transaction amounts count
    # a rerun does not raise it twice and a resolved one stays quiet
    matching.identify_breaks(bank.session, bank.harriet, rec)
    assert len(live(bank, rec, "currency_mismatch")) == 1
    mismatch = live(bank, rec, "currency_mismatch")[0]
    mismatch.status, mismatch.resolved_by_user_id, mismatch.resolved_at = (
        "resolved",
        bank.richard,
        datetime(2026, 10, 31),
    )
    bank.session.flush()
    matching.identify_breaks(bank.session, bank.harriet, rec)
    assert [e.status for e in exceptions(bank, rec, "currency_mismatch")] == [
        "superseded",
        "resolved",
    ]


def test_a_foreign_currency_bank_account_reconciles_in_its_own_currency(bank):
    account = ensure_bank_account(
        bank, code="BA-UK-EUR-01", gl_account_code="1020", currency_code="EUR"
    )
    post_foreign(bank, date(2026, 10, 5), "1020", 1000000, "0.8650", 865000, "EUR-REF-1")
    rec, rows = start(bank, [("E1", "2026-10-05", "EUR-REF-1 CUSTOMER", 1000000)], account=account)
    assert len(pairs(bank)) == 1 and live(bank, rec) == []
    figures = sessions.reconciliation_figures(bank.session, rec)
    assert figures.ledger_before_adjustments_minor == 1000000 and figures.currency_code == "EUR"
    assert figures.unreconciled_difference_minor == 0


def _entry_on(bw, journal_id, gl_code):
    return bw.session.scalars(
        select(LedgerEntry.id).where(
            LedgerEntry.journal_id == journal_id,
            LedgerEntry.account_id
            == select(ChartOfAccount.id).where(ChartOfAccount.code == gl_code).scalar_subquery(),
        )
    ).one()


def test_revaluation_lines_on_a_foreign_bank_are_neither_candidates_nor_mismatches(bank):
    """Day 5 (AC13): a revaluation line (source fx_revaluation, transaction 0, the account's
    currency) changes the carrying amount only. An entry in another currency, or a zero-amount
    line from any other source, on the same GL account stays a currency_mismatch."""
    account = ensure_bank_account(
        bank, code="BA-UK-EUR-01", gl_account_code="1020", currency_code="EUR"
    )
    real = post_foreign(bank, date(2026, 10, 5), "1020", 1000000, "0.8650", 865000, "EUR-REF-1")
    revaluation = post_revaluation_fixture(
        bank.session,
        company_id=bank.mcuk,
        preparer=bank.harriet,
        approver=bank.richard,
        revaluation_date=date(2026, 10, 31),
        items=[
            {
                "item_kind": "bank",
                "account_code": "1020",
                "currency": "EUR",
                "closing_rate": "0.8725",
                "transaction_balance_minor": 1000000,
                "carrying_minor": 865000,
                "bank_account_id": account.id,
                "reference": account.code,
            }
        ],
    )
    other_currency = post_subledger_journal(
        bank.session,
        company_id=bank.mcuk,
        source="bank_suspense",
        source_reference="GBP-ON-EUR",
        gl_date=date(2026, 10, 6),
        description="GBP movement on the EUR account",
        lines=[
            SubledgerLine("1020", "Dr", "GBP", 300, "1.0000"),
            SubledgerLine("2900", "Cr", "GBP", 300, "1.0000"),
        ],
        prepared_by_user_id=bank.harriet,
        approved_by_user_id=bank.richard,
        posted_by_user_id=bank.richard,
    )
    zero_other = post_subledger_journal(
        bank.session,
        company_id=bank.mcuk,
        source="bank_suspense",
        source_reference="ZERO-NOT-REVAL",
        gl_date=date(2026, 10, 7),
        description="Zero-amount line that is not a revaluation",
        lines=[
            SubledgerLine("1020", "Dr", "EUR", 0, "0.8725", functional_amount_minor=100),
            SubledgerLine("2900", "Cr", "GBP", 100, "1.0000"),
        ],
        prepared_by_user_id=bank.harriet,
        approved_by_user_id=bank.richard,
        posted_by_user_id=bank.richard,
    )
    bank.session.flush()
    reval_entry = _entry_on(bank, revaluation.journal_id, "1020")
    assert bank.session.get(LedgerEntry, reval_entry).transaction_amount_minor == 0

    rec, rows = start(bank, [("E1", "2026-10-05", "EUR-REF-1 CUSTOMER", 1000000)], account=account)
    candidate_ids = {line.entry_id for line in matching.candidate_ledger_lines(bank.session, rec)}
    assert reval_entry not in candidate_ids and candidate_ids == set()  # E1 is matched
    mismatch_ids = {line.entry_id for line in matching.currency_mismatch_lines(bank.session, rec)}
    assert mismatch_ids == {
        _entry_on(bank, other_currency.id, "1020"),
        _entry_on(bank, zero_other.id, "1020"),
    }
    assert {e.ledger_entry_id for e in live(bank, rec, "currency_mismatch")} == mismatch_ids
    assert pairs(bank) == {rows[1].id: real}
    listed = {x["entry_id"] for x in sessions.reconciliation_ledger_lines(bank.session, rec)}
    assert reval_entry not in listed and mismatch_ids <= listed
    figures = sessions.reconciliation_figures(bank.session, rec)
    assert figures.ledger_before_adjustments_minor == 1000000  # transaction amounts only
    assert figures.unreconciled_difference_minor == 0


# --- sessions ------------------------------------------------------------------------------------


def test_session_numbers_are_sequential_per_company_prefix_and_year(bank):
    first, _ = start(bank, [("A1", "2026-10-02", "X", 1)])
    second, _ = start(
        bank,
        [("A2", "2026-11-02", "X", 1)],
        period=(date(2026, 11, 1), date(2026, 11, 30)),
        opening_minor=1,
    )
    assert (
        first.session_number == "REC-UK-2026-0001" and second.session_number == "REC-UK-2026-0002"
    )
    assert first.status == "in_progress" and first.prepared_by_user_id == bank.harriet
    assert (first.period_start, first.period_end) == OCT
    actions = [
        a.action
        for a in bank.session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "reconciliation_session")
        )
    ]
    assert actions.count("reconciliation_session.created") == 2


def test_one_session_per_statement(bank):
    rec, _ = start(bank, [("A1", "2026-10-02", "X", 1)])
    error = refused(
        "reconciliation_exists",
        sessions.start_reconciliation,
        bank.session,
        bank.harriet,
        rec.statement_id,
    )
    assert error.http_status == 409 and error.extra["session_id"] == rec.id
    refused("not_found", sessions.start_reconciliation, bank.session, bank.harriet, 9999)


# --- figures ---------------------------------------------------------------------------


def _post_adjustment(bw, rec, journal_id, kind):
    expected = {j["id"]: j for j in scenario_d()["expected"]["journals"]}
    spec = expected[journal_id]
    source = "bank_charges" if kind == "bank_charges" else "bank_suspense"
    lines = [
        SubledgerLine(
            line["account"], line["side"], line["txn_currency"], line["txn_amount_minor"],
            line["rate"], bank_ref=line["dimensions"]["bank_ref"],
        )
        for line in spec["lines"]
    ]  # fmt: skip
    journal = post_subledger_journal(
        bw.session,
        company_id=bw.mcuk,
        source=source,
        source_reference=f"{rec.session_number}-{kind}",
        gl_date=date.fromisoformat(spec["gl_date"]),
        description=spec["description"],
        lines=lines,
        prepared_by_user_id=bw.harriet,
        approved_by_user_id=bw.richard,
        posted_by_user_id=bw.richard,
    )
    bw.session.add(
        ReconciliationAdjustment(
            session_id=rec.id,
            kind=kind,
            gl_date=journal.gl_date,
            total_minor=journal.total_debit_minor,
            status="posted",
            prepared_by_user_id=bw.harriet,
            approved_by_user_id=bw.richard,
            approved_at=datetime(2026, 10, 31),
            journal_id=journal.id,
        )
    )
    bw.session.flush()
    return journal


def test_figures_exclude_this_sessions_adjustment_journals_and_add_their_effect(recon):
    expected = {f["figure"]: f["minor"] for f in scenario_d()["expected"]["figures"]}
    before = expected["Ledger balance before adjustments"]
    live_figures = sessions.reconciliation_figures(recon.session, recon.rec)
    assert (
        live_figures.adjustments_minor == 0
        and live_figures.ledger_before_adjustments_minor == before
    )
    _post_adjustment(recon, recon.rec, "D-J1", "bank_charges")
    after_fees = sessions.reconciliation_figures(recon.session, recon.rec)
    assert after_fees.ledger_before_adjustments_minor == before  # the journal is excluded
    assert after_fees.adjustments_minor == -expected["Bank fees"]
    assert after_fees.adjusted_ledger_minor == before - expected["Bank fees"]
    assert (
        after_fees.unadjusted_difference_minor == expected["Unadjusted difference (bank − ledger)"]
    )
    _post_adjustment(recon, recon.rec, "D-J2", "suspense")
    done = sessions.reconciliation_figures(recon.session, recon.rec)
    assert done.adjusted_ledger_minor == expected["Adjusted ledger balance"]
    assert done.reconciled_bank_minor == expected["Reconciled bank balance"]
    assert done.unreconciled_difference_minor == expected["Unreconciled difference"] == 0
    assert done.ledger_before_adjustments_minor == before
    assert sessions.adjustment_journal_ids(recon.session, recon.rec) != []


def test_a_closed_session_answers_with_its_snapshot_not_the_ledger(recon):
    live_figures = sessions.reconciliation_figures(recon.session, recon.rec)
    snapshot = live_figures.snapshot()
    assert set(snapshot) == set(live_figures.as_dict()) - {"currency_code"}
    rec = recon.rec
    rec.submitted_by_user_id, rec.submitted_at = recon.harriet, datetime(2026, 10, 31)
    rec.signed_off_by_user_id, rec.signed_off_at = recon.richard, datetime(2026, 10, 31)
    rec.status = "closed"
    for column, value in snapshot.items():
        setattr(rec, column, value)
    recon.session.flush()
    post_cash(recon, date(2026, 10, 31), 123456, reference="LATE")  # the ledger moves on
    assert sessions.reconciliation_figures(recon.session, rec) == live_figures


# --- read helpers ----------------------------------------------------------------------


def test_statement_rows_carry_state_match_and_exception(recon):
    bar_rows = scenario_d()["inputs"]["statement"]["rows"]
    listed = sessions.reconciliation_rows(recon.session, recon.rec)
    assert len(listed) == len(bar_rows)
    by_label = {r["row_number"]: r for r in listed}
    states = {bar["row"]: by_label[number]["state"] for number, bar in enumerate(bar_rows, start=1)}
    expected = scenario_d()["expected"]
    for statement_row, _ledger in expected["auto_matches"]:
        assert states[statement_row] == "matched"
    for item in expected["reference_mismatches"]:
        assert states[item["statement_row"]] == "proposed"
    for item in expected["bank_fees"]:
        assert states[item["statement_row"]] == "bank_fee"
    for item in expected["unmatched_bank"]:
        assert states[item["statement_row"]] == "unmatched_bank"
    for item in expected["duplicates_excluded"]:
        assert states[item["statement_row"]] == "duplicate"
    matched = by_label[1]
    assert (
        matched["match_rule"] == "R1" and matched["matched_ledger_entry_id"] == recon.labels["L1"]
    )
    proposal = by_label[4]
    assert (
        proposal["proposed_ledger_entry_id"] == recon.labels["L3"]
        and proposal["exception_type"] == "reference_mismatch"
    )


def test_ledger_lines_carry_state_displayed_reference_source_document_and_bank_ref(recon):
    lines = {
        line["entry_id"]: line
        for line in sessions.reconciliation_ledger_lines(recon.session, recon.rec)
    }
    expected = scenario_d()["expected"]
    ledger_inputs = {line["id"]: line for line in scenario_d()["inputs"]["ledger_lines"]}
    assert set(lines) == {
        recon.labels[f"L{n}"] for n in range(1, 10)
    }  # the opening balance is not a line
    for _statement_row, ledger_id in expected["auto_matches"]:
        assert lines[recon.labels[ledger_id]]["state"] == "matched"
    assert all(lines[recon.labels[i]]["state"] == "proposed" for i in ("L3", "L7"))
    assert lines[recon.labels["L8"]]["state"] == "unpresented"
    assert lines[recon.labels["L9"]]["state"] == "in_transit"
    for label, line in ledger_inputs.items():
        shown = lines[recon.labels[label]]
        assert shown["amount_minor"] == line["amount_minor"] and shown[
            "gl_date"
        ] == date.fromisoformat(line["date"])
        assert shown["source_document"]
    l4 = lines[recon.labels["L4"]]
    assert l4["source"] == "ap_payment" and l4["bank_ref"] == "BT-1005"
    assert (
        lines[recon.labels["L1"]]["source"] == "manual"
        and lines[recon.labels["L1"]]["bank_ref"] == "BT-1001"
    )
    assert lines[recon.labels["L8"]]["bank_ref"] is None
    exceptions_listed = sessions.reconciliation_exceptions(recon.session, recon.rec)
    assert all(e.status != "superseded" for e in exceptions_listed)
    assert (
        sessions.reconciliation_exceptions(recon.session, recon.rec, include_superseded=True)
        == exceptions_listed
    )


def test_a_session_object_or_id_both_work(recon):
    assert sessions.reconciliation_figures(
        recon.session, recon.rec.id
    ) == sessions.reconciliation_figures(recon.session, recon.rec)
    assert recon.session.get(ReconciliationSession, recon.rec.id) is recon.rec
