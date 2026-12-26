"""Bar D (import and matching half) and A's bank part at engine level, from the frozen YAML.

Bar labels S01-S11 map to statement row numbers (the YAML lists the rows in order) and L1-L9 to
ledger entries by (reference, date, amount); every expected value is read from scenario-D.yaml /
scenario-A.yaml at run time. The manual matches, adjustments D-J1 / D-J2 and the sign-off are
piece P2's; here we assert what exists before them: the import, R0, R1, R2 proposals, R3, R4, R5
and the figures available before adjustments.
"""

import re
from datetime import date

import ap_world
import bank_world
import gl_world
from bank_world import scenario_d
from sqlalchemy import select

from app.engines.banking import matching, sessions
from app.models import (
    AuditLog,
    BankStatement,
    BankTransaction,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationMatchItem,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
bank_template = bank_world.bank_template
recon_template = bank_world.recon_template
recon = bank_world.recon


def _bank_line(journal: dict) -> dict:
    (line,) = [ln for ln in journal["lines"] if ln["account"] == "1010"]
    return line


def _expected() -> dict:
    return scenario_d()["expected"]


def _figure(label_start: str) -> dict:
    (found,) = [f for f in _expected()["figures"] if f["figure"].startswith(label_start)]
    return found


def _count(label_start: str) -> int:
    return int(re.match(r"\d+", _figure(label_start)["value"]).group())


def _exceptions(bw, exception_type, status=None):
    query = select(ReconciliationException).where(
        ReconciliationException.session_id == bw.rec.id,
        ReconciliationException.exception_type == exception_type,
        ReconciliationException.status != "superseded",
    )
    if status:
        query = query.where(ReconciliationException.status == status)
    return list(bw.session.scalars(query))


def _active_pairs(bw) -> set[tuple[int, int]]:
    pairs = set()
    for match in bw.session.scalars(
        select(ReconciliationMatch).where(ReconciliationMatch.status == "active")
    ):
        items = list(
            bw.session.scalars(
                select(ReconciliationMatchItem).where(ReconciliationMatchItem.match_id == match.id)
            )
        )
        (bank,) = [i.bank_transaction_id for i in items if i.bank_transaction_id]
        (ledger,) = [i.ledger_entry_id for i in items if i.ledger_entry_id]
        pairs.add((bank, ledger))
    return pairs


def test_import_stores_eleven_rows_and_excludes_the_duplicate(recon):
    rows = scenario_d()["inputs"]["statement"]["rows"]
    statement = recon.session.get(BankStatement, recon.rec.statement_id)
    assert statement.rows_imported == len(rows) == _count("Statement rows imported")
    assert statement.duplicates_excluded == _count("Duplicate rows excluded")
    stored = list(
        recon.session.scalars(
            select(BankTransaction)
            .where(BankTransaction.statement_id == statement.id)
            .order_by(BankTransaction.row_number)
        )
    )
    assert len(stored) == len(rows)
    for number, (row, txn) in enumerate(zip(rows, stored, strict=True), start=1):
        assert txn.row_number == number
        assert (txn.bank_txn_id, txn.txn_date, txn.amount_minor, txn.reference) == (
            row["bank_txn_id"],
            date.fromisoformat(row["date"]),
            row["amount_minor"],
            row["reference"],
        )
    for duplicate in _expected()["duplicates_excluded"]:
        txn_id = recon.labels[duplicate["statement_row"]]
        txn = recon.session.get(BankTransaction, txn_id)
        assert txn.status == "duplicate" and txn.bank_txn_id == duplicate["bank_txn_id"]
        original = recon.session.get(BankTransaction, txn.duplicate_of_id)
        assert original.bank_txn_id == duplicate["bank_txn_id"] and original.status != "duplicate"
        (exception,) = [
            e for e in _exceptions(recon, duplicate["exception"]) if e.bank_transaction_id == txn_id
        ]
        assert exception.status == "excluded" and exception.rule == "R0"
    assert [t.status for t in stored].count("duplicate") == len(_expected()["duplicates_excluded"])


def test_the_balance_check_opening_plus_non_duplicate_rows_equals_the_stated_closing(recon):
    inputs = scenario_d()["inputs"]
    duplicates = {d["statement_row"] for d in _expected()["duplicates_excluded"]}
    total = sum(
        r["amount_minor"] for r in inputs["statement"]["rows"] if r["row"] not in duplicates
    )
    assert (
        inputs["opening_balances"]["bank_statement_balance_minor"] + total
        == (inputs["statement"]["stated_closing_balance_minor"])
    )
    statement = recon.session.get(BankStatement, recon.rec.statement_id)
    assert statement.opening_balance_minor + total == statement.closing_balance_minor
    assert statement.closing_balance_minor == inputs["statement"]["stated_closing_balance_minor"]


def test_the_auto_matches_are_exactly_the_bars_five_r1_pairs(recon):
    expected = {(recon.labels[s], recon.labels[led]) for s, led in _expected()["auto_matches"]}
    assert len(expected) == _count("Auto-matched pairs") == 5
    assert _active_pairs(recon) == expected
    for match in recon.session.scalars(select(ReconciliationMatch)):
        assert match.match_type == "auto" and match.rule == "R1"
        assert match.created_by_user_id == recon.harriet and match.created_at is not None
    for statement_row, _ledger in _expected()["auto_matches"]:
        assert recon.session.get(BankTransaction, recon.labels[statement_row]).status == "matched"


def test_the_two_reference_mismatches_are_proposed_never_matched(recon):
    proposals = _exceptions(recon, "reference_mismatch")
    assert len(proposals) == _count("Reference-mismatch exceptions") == 2
    assert {(e.bank_transaction_id, e.ledger_entry_id) for e in proposals} == {
        (recon.labels[m["statement_row"]], recon.labels[m["ledger_id"]])
        for m in _expected()["reference_mismatches"]
    }
    matched_rows = {bank for bank, _ in _active_pairs(recon)}
    matched_lines = {ledger for _, ledger in _active_pairs(recon)}
    for proposal in proposals:
        assert proposal.rule == "R2" and proposal.status == "open" and proposal.match_id is None
        assert proposal.bank_transaction_id not in matched_rows
        assert proposal.ledger_entry_id not in matched_lines
        assert (
            recon.session.get(BankTransaction, proposal.bank_transaction_id).status == "unmatched"
        )


def test_bank_fees_unmatched_bank_unpresented_and_in_transit(recon):
    fees = _exceptions(recon, "bank_fee")
    assert {(e.bank_transaction_id, e.amount_minor) for e in fees} == {
        (recon.labels[f["statement_row"]], f["amount_minor"]) for f in _expected()["bank_fees"]
    }
    assert all(e.rule == "R3" and e.status == "open" for e in fees)
    unmatched = _exceptions(recon, "unmatched_bank")
    assert {(e.bank_transaction_id, e.amount_minor) for e in unmatched} == {
        (recon.labels[u["statement_row"]], u["amount_minor"]) for u in _expected()["unmatched_bank"]
    }
    assert all(e.rule == "R4" and e.status == "open" for e in unmatched)
    unpresented = _exceptions(recon, "unpresented_payment")
    assert {(e.ledger_entry_id, e.amount_minor) for e in unpresented} == {
        (recon.labels[p["ledger_id"]], p["amount_minor"])
        for p in _expected()["unpresented_payments"]
    }
    transit = _exceptions(recon, "deposit_in_transit")
    assert {(e.ledger_entry_id, e.amount_minor) for e in transit} == {
        (recon.labels[d["ledger_id"]], d["amount_minor"])
        for d in _expected()["deposits_in_transit"]
    }
    assert all(e.rule == "R5" and e.status == "timing" for e in unpresented + transit)
    assert _exceptions(recon, "currency_mismatch") == []


def test_no_other_exceptions_exist(recon):
    kinds = [
        e.exception_type
        for e in recon.session.scalars(select(ReconciliationException))
        if e.status != "superseded"
    ]
    expected = (
        len(_expected()["duplicates_excluded"])
        + len(_expected()["reference_mismatches"])
        + len(_expected()["bank_fees"])
        + len(_expected()["unmatched_bank"])
        + len(_expected()["unpresented_payments"])
        + len(_expected()["deposits_in_transit"])
    )
    assert len(kinds) == expected


def test_figures_before_adjustments_equal_the_bars_minors(recon):
    figures = sessions.reconciliation_figures(recon.session, recon.rec)
    assert figures.statement_closing_minor == _figure("Statement closing balance")["minor"]
    assert (
        figures.ledger_before_adjustments_minor
        == (_figure("Ledger balance before adjustments")["minor"])
    )
    assert figures.unadjusted_difference_minor == _figure("Unadjusted difference")["minor"]
    assert figures.adjustments_minor == 0
    assert figures.unpresented_payments_minor == _figure("Unpresented payments")["minor"]
    assert figures.deposits_in_transit_minor == _figure("Deposits in transit")["minor"]
    assert figures.bank_fees_minor == _figure("Bank fees")["minor"]
    assert figures.unmatched_bank_minor == _figure("Unmatched bank items")["minor"]
    assert figures.statement_rows_imported == _count("Statement rows imported")
    assert figures.duplicate_rows_excluded == _count("Duplicate rows excluded")
    assert figures.auto_matched_pairs == _count("Auto-matched pairs")
    assert figures.reference_mismatch_count == _count("Reference-mismatch exceptions")
    assert figures.bank_fee_rows == _count("Bank fees")
    assert figures.unmatched_bank_rows == _count("Unmatched bank items")
    assert figures.unpresented_payment_count == _count("Unpresented payments")
    assert figures.deposit_in_transit_count == _count("Deposits in transit")
    # Derived figures follow the plan's formulas.
    closing = figures.statement_closing_minor
    assert figures.reconciled_bank_minor == (
        closing - figures.unpresented_payments_minor + figures.deposits_in_transit_minor
    )
    assert figures.unreconciled_difference_minor == (
        figures.reconciled_bank_minor - figures.adjusted_ledger_minor
    )
    # The bar's adjusted figures are what the figures reach once the two journals post (P2): the
    # YAML explains the unadjusted difference as suspense receipt - fees + unpresented - transit.
    explained = (
        figures.unmatched_bank_minor
        - figures.bank_fees_minor
        + figures.unpresented_payments_minor
        - figures.deposits_in_transit_minor
    )
    assert explained == figures.unadjusted_difference_minor
    assert (
        figures.ledger_before_adjustments_minor
        + figures.unmatched_bank_minor
        - (figures.bank_fees_minor)
        == _figure("Adjusted ledger balance")["minor"]
    )
    assert figures.reconciled_bank_minor == _figure("Reconciled bank balance")["minor"]


def test_ledger_balance_is_the_opening_plus_the_bars_ledger_lines(recon):
    inputs = scenario_d()["inputs"]
    expected = inputs["opening_balances"]["ledger_balance_minor"] + sum(
        line["amount_minor"] for line in inputs["ledger_lines"]
    )
    figures = sessions.reconciliation_figures(recon.session, recon.rec)
    assert figures.ledger_before_adjustments_minor == expected


def test_a_bt_1005_is_matched_by_r1_to_the_a_j2_bank_line_and_the_line_shows_the_bank_ref(recon):
    a = ap_world.scenario("A")["inputs"]
    statement_line = a["bank_statement_line"]
    payment_number = a["payment"]["id"]
    (txn,) = recon.session.scalars(
        select(BankTransaction).where(BankTransaction.bank_txn_id == statement_line["id"])
    )
    (match,) = [
        m
        for m in recon.session.scalars(select(ReconciliationMatch))
        for item in recon.session.scalars(
            select(ReconciliationMatchItem).where(
                ReconciliationMatchItem.match_id == m.id,
                ReconciliationMatchItem.bank_transaction_id == txn.id,
            )
        )
    ]
    assert match.rule == "R1"
    (entry_id,) = [
        item.ledger_entry_id
        for item in recon.session.scalars(
            select(ReconciliationMatchItem).where(
                ReconciliationMatchItem.match_id == match.id,
                ReconciliationMatchItem.ledger_entry_id.is_not(None),
            )
        )
    ]
    lines = {
        line["entry_id"]: line
        for line in sessions.reconciliation_ledger_lines(recon.session, recon.rec)
    }
    line = lines[entry_id]
    assert line["source"] == "ap_payment"
    assert (
        line["displayed_reference"] == payment_number or payment_number in line["source_reference"]
    )
    assert line["bank_ref"] == statement_line["id"]
    assert line["amount_minor"] == statement_line["amount_minor"] == txn.amount_minor
    difference = txn.amount_minor - line["amount_minor"]
    assert (
        difference
        == ap_world.scenario("A")["expected"]["figures"]["bank_reconciliation_bt_1005"][
            "difference_minor"
        ]
    )
    assert matching.resolve_bank_refs(recon.session, [entry_id]) == {entry_id: statement_line["id"]}


def test_the_other_day_three_cash_lines_get_their_bank_refs_from_the_active_match(recon):
    g_j2 = next(j for j in ap_world.scenario("G")["expected"]["journals"] if j["id"] == "G-J2")
    expected_g = _bank_line(g_j2)["dimensions"]["bank_ref"]
    b2 = next(j for j in ap_world.scenario("B")["expected"]["journals"] if j["id"] == "B-J2")
    expected_b = _bank_line(b2)["dimensions"]["bank_ref"]
    refs = matching.resolve_bank_refs(
        recon.session, list(recon.labels[f"L{n}"] for n in range(1, 10))
    )
    assert refs[recon.labels["L5"]] == expected_g
    assert refs[recon.labels["L6"]] == expected_b
    # Lines that are not matched yet (the R2 proposals, the timing items) show no bank_ref.
    for unmatched in ("L3", "L7", "L8", "L9"):
        assert recon.labels[unmatched] not in refs


def test_the_workflow_writes_audit_rows(recon):
    actions = {a.action for a in recon.session.scalars(select(AuditLog))}
    assert {
        "bank_statement.imported",
        "reconciliation_session.created",
        "reconciliation_session.matched",
        "reconciliation_match.matched",
        "bank_account.created",
        "statement_mapping.created",
    } <= actions
    imported = recon.session.scalars(
        select(AuditLog).where(AuditLog.action == "bank_statement.imported")
    ).one()
    assert imported.actor_user_id == recon.harriet and imported.entity_type == "bank_statement"
