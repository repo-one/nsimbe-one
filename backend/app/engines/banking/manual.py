"""Manual matching and the decisions on R2 proposals (Day 4, piece P2).

UI-agnostic: a SQLAlchemy session and a user id in, no HTTP, never commits. Everything here works
only while the reconciliation is `in_progress` (409 `invalid_status` otherwise) and ends with
`identify_breaks`, so the exception list always describes the current matches.

- `create_manual_match`: one or more statement rows to one or more ledger lines of the same
  session and bank account, all still unmatched, totals equal to the minor unit, reason 5-500
  characters. Rule `manual`.
- `confirm_proposal`: an open R2 `reference_mismatch` exception becomes a manual match with rule
  `R2_confirmed` (reason required); the exception is resolved and points at the match.
- `reject_proposal`: the exception is resolved WITHOUT a match (reason required). That is how
  P1's `identify_breaks` recognises a rejected proposal: the pair is never proposed again and the
  row and line fall through to R3-R5.
- `reverse_match`: a match is kept for audit with status `reversed` and its items inactive, the
  bank rows go back to `unmatched`. Decision: manual, R2-confirmed AND auto (R1) matches may be
  undone by the preparer with a reason (the audit trail keeps who and why); an `adjustment`
  match cannot, because it ties a posted journal to its statement row. A reversed pair is not
  suppressed: a later run of matching may match (R1) or propose (R2) it again.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.banking.accounts import audit, err, load
from app.engines.banking.matching import candidate_ledger_lines, identify_breaks
from app.models import (
    BankTransaction,
    ReconciliationAdjustment,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationMatchItem,
    ReconciliationSession,
)

REASON_MIN = 5
REASON_MAX = 500


# --- shared helpers (used by the other P2 modules) -----------------------------------------


def clean_reason(value: Any, label: str = "Reason") -> str:
    """The text of a reason: 5 to 500 characters once trimmed."""
    if not isinstance(value, str) or not REASON_MIN <= len(value.strip()) <= REASON_MAX:
        raise err(
            "invalid_reason",
            f"{label} is required and must be {REASON_MIN} to {REASON_MAX} characters.",
            422,
        )
    return value.strip()


def load_reconciliation(
    session: Session, rec: ReconciliationSession | int
) -> ReconciliationSession:
    if isinstance(rec, ReconciliationSession):
        return rec
    return load(session, ReconciliationSession, rec, "Reconciliation")


def require_in_progress(rec: ReconciliationSession, action: str) -> None:
    if rec.status != "in_progress":
        raise err(
            "invalid_status",
            f"Reconciliation {rec.session_number} is {rec.status}; {action} needs in_progress.",
            409,
            status=rec.status,
        )


def pending_adjustment_row_ids(session: Session, rec: ReconciliationSession) -> set[int]:
    """Statement rows named by an adjustment of this session that is waiting for approval.

    An exception keeps its `adjustment_id` even when a later run of matching supersedes it, so the
    link is read from exceptions of any status."""
    return set(
        session.scalars(
            select(ReconciliationException.bank_transaction_id)
            .join(
                ReconciliationAdjustment,
                ReconciliationAdjustment.id == ReconciliationException.adjustment_id,
            )
            .where(
                ReconciliationException.session_id == rec.id,
                ReconciliationException.bank_transaction_id.is_not(None),
                ReconciliationAdjustment.status == "pending_approval",
            )
        )
    )


def _new_match(
    session: Session,
    rec: ReconciliationSession,
    user_id: int,
    rule: str,
    reason: str,
    rows: list[BankTransaction],
    entry_ids: list[int],
) -> ReconciliationMatch:
    match = ReconciliationMatch(
        session_id=rec.id,
        match_type="manual",
        rule=rule,
        reason=reason,
        status="active",
        created_by_user_id=user_id,
    )
    session.add(match)
    session.flush()
    for row in rows:
        session.add(ReconciliationMatchItem(match_id=match.id, bank_transaction_id=row.id))
        row.status = "matched"
    for entry_id in entry_ids:
        session.add(ReconciliationMatchItem(match_id=match.id, ledger_entry_id=entry_id))
    session.flush()
    audit(
        session, user_id, rec.company_id, "reconciliation_match", match.id, "matched",
        rule=rule, reason=reason, session_number=rec.session_number,
        bank_txn_ids=[row.bank_txn_id for row in rows], ledger_entry_ids=entry_ids,
        amount_minor=sum(row.amount_minor for row in rows),
    )  # fmt: skip
    return match


def _ids(value: Any, label: str) -> list[int]:
    if (
        not isinstance(value, list | tuple)
        or not value
        or any(isinstance(v, bool) or not isinstance(v, int) for v in value)
    ):
        raise err("invalid_selection", f"{label}: give at least one id (whole numbers).", 422)
    if len(set(value)) != len(value):
        raise err("invalid_selection", f"{label}: an id is given twice.", 422)
    return list(value)


def _candidate_lines(session: Session, rec: ReconciliationSession) -> dict[int, Any]:
    return {line.entry_id: line for line in candidate_ledger_lines(session, rec)}


def _check_line_available(session: Session, entry_id: int, candidates: dict[int, Any]) -> None:
    if entry_id in candidates:
        return
    already = session.scalars(
        select(ReconciliationMatchItem.id).where(
            ReconciliationMatchItem.ledger_entry_id == entry_id,
            ReconciliationMatchItem.is_active.is_(True),
        )
    ).first()
    if already is not None:
        raise err(
            "line_already_matched",
            f"Ledger entry {entry_id} is already in an active match.",
            409,
            ledger_entry_id=entry_id,
        )
    raise err(
        "line_not_available",
        f"Ledger entry {entry_id} is not an open line of this bank account's ledger "
        "(wrong account, date after the statement, other currency, or an opening balance).",
        422,
        ledger_entry_id=entry_id,
    )


# --- manual match ----------------------------------------------------------------------------


def create_manual_match(
    session: Session,
    user_id: int,
    rec: ReconciliationSession | int,
    bank_transaction_ids: list[int],
    ledger_entry_ids: list[int],
    reason: str,
) -> ReconciliationMatch:
    """Match statement rows to ledger lines by hand (rule `manual`). See the module docstring."""
    rec = load_reconciliation(session, rec)
    require_in_progress(rec, "manual matching")
    reason = clean_reason(reason)
    row_ids = _ids(bank_transaction_ids, "Statement rows")
    entry_ids = _ids(ledger_entry_ids, "Ledger lines")
    pending_rows = pending_adjustment_row_ids(session, rec)
    rows: list[BankTransaction] = []
    for row_id in row_ids:
        row = session.get(BankTransaction, row_id)
        if row is None or row.statement_id != rec.statement_id:
            raise err(
                "row_not_in_statement",
                f"Statement row {row_id} does not belong to this reconciliation's statement.",
                422,
                bank_transaction_id=row_id,
            )
        if row.status == "duplicate":
            raise err(
                "row_is_duplicate",
                f"Row {row.bank_txn_id} is an excluded duplicate and cannot be matched.",
                422,
                bank_transaction_id=row_id,
            )
        if row.status != "unmatched":
            raise err(
                "row_already_matched",
                f"Row {row.bank_txn_id} is already matched.",
                409,
                bank_transaction_id=row_id,
            )
        if row.id in pending_rows:
            raise err(
                "row_in_pending_adjustment",
                f"Row {row.bank_txn_id} is in an adjustment waiting for approval; "
                "reject that adjustment first.",
                409,
                bank_transaction_id=row_id,
            )
        rows.append(row)
    candidates = _candidate_lines(session, rec)
    for entry_id in entry_ids:
        _check_line_available(session, entry_id, candidates)
    bank_total = sum(row.amount_minor for row in rows)
    ledger_total = sum(candidates[entry_id].signed_amount_minor for entry_id in entry_ids)
    if bank_total != ledger_total:
        raise err(
            "totals_differ",
            f"Statement rows total {bank_total} and ledger lines total {ledger_total} "
            f"(difference {bank_total - ledger_total}) minor units; they must be equal.",
            422,
            bank_total_minor=bank_total,
            ledger_total_minor=ledger_total,
            difference_minor=bank_total - ledger_total,
        )
    match = _new_match(session, rec, user_id, "manual", reason, rows, entry_ids)
    identify_breaks(session, user_id, rec)
    return match


# --- proposals -------------------------------------------------------------------------------


def _open_proposal(
    session: Session, rec: ReconciliationSession, exception_id: int
) -> ReconciliationException:
    exception = load(session, ReconciliationException, exception_id, "Exception")
    if exception.session_id != rec.id:
        raise err("not_found", "Exception not found.", 404)
    if exception.exception_type != "reference_mismatch":
        raise err(
            "not_a_proposal",
            f"Exception {exception.id} is {exception.exception_type}, not a proposed match.",
            409,
        )
    if exception.status != "open":
        raise err(
            "invalid_status",
            f"Proposal {exception.id} is {exception.status}; only an open one can be decided.",
            409,
            status=exception.status,
        )
    return exception


def confirm_proposal(
    session: Session,
    user_id: int,
    rec: ReconciliationSession | int,
    exception_id: int,
    reason: str,
) -> ReconciliationMatch:
    """Turn an open R2 proposal into a manual match with rule `R2_confirmed` (reason required)."""
    rec = load_reconciliation(session, rec)
    require_in_progress(rec, "deciding a proposal")
    reason = clean_reason(reason)
    exception = _open_proposal(session, rec, exception_id)
    row = session.get(BankTransaction, exception.bank_transaction_id)
    candidates = _candidate_lines(session, rec)
    if row.status != "unmatched" or exception.ledger_entry_id not in candidates:
        raise err(
            "proposal_stale",
            "The row or the ledger line of this proposal is no longer open; run matching again.",
            409,
        )
    match = _new_match(
        session, rec, user_id, "R2_confirmed", reason, [row], [exception.ledger_entry_id]
    )
    exception.status = "resolved"
    exception.match_id = match.id
    exception.resolution = f"Confirmed: {reason}"
    exception.resolved_by_user_id = user_id
    exception.resolved_at = utc_now()
    session.flush()
    identify_breaks(session, user_id, rec)
    return match


def reject_proposal(
    session: Session,
    user_id: int,
    rec: ReconciliationSession | int,
    exception_id: int,
    reason: str,
) -> ReconciliationException:
    """Reject an open R2 proposal: resolved with no match; the pair is never proposed again and
    the row and line return to R3-R5 (via `identify_breaks`)."""
    rec = load_reconciliation(session, rec)
    require_in_progress(rec, "deciding a proposal")
    reason = clean_reason(reason)
    exception = _open_proposal(session, rec, exception_id)
    row = session.get(BankTransaction, exception.bank_transaction_id)
    exception.status = "resolved"
    exception.match_id = None
    exception.resolution = f"Rejected: {reason}"
    exception.resolved_by_user_id = user_id
    exception.resolved_at = utc_now()
    session.flush()
    audit(
        session, user_id, rec.company_id, "reconciliation_session", rec.id, "proposal_rejected",
        exception_id=exception.id, reason=reason, session_number=rec.session_number,
        bank_txn_id=row.bank_txn_id, ledger_entry_id=exception.ledger_entry_id,
    )  # fmt: skip
    identify_breaks(session, user_id, rec)
    return exception


# --- undo ------------------------------------------------------------------------------------


def reverse_match(
    session: Session,
    user_id: int,
    rec: ReconciliationSession | int,
    match_id: int,
    reason: str,
) -> ReconciliationMatch:
    """Undo an active match (manual, R2-confirmed or auto); never an adjustment match."""
    rec = load_reconciliation(session, rec)
    require_in_progress(rec, "undoing a match")
    reason = clean_reason(reason)
    match = load(session, ReconciliationMatch, match_id, "Match")
    if match.session_id != rec.id:
        raise err("not_found", "Match not found.", 404)
    if match.status != "active":
        raise err(
            "invalid_status",
            f"Match {match.id} is already {match.status}.",
            409,
            status=match.status,
        )
    if match.match_type == "adjustment":
        raise err(
            "adjustment_match_not_reversible",
            "An adjustment match ties a posted journal to its statement row and cannot be undone.",
            409,
        )
    items = session.scalars(
        select(ReconciliationMatchItem).where(
            ReconciliationMatchItem.match_id == match.id,
            ReconciliationMatchItem.is_active.is_(True),
        )
    ).all()
    bank_txn_ids = []
    for item in items:
        item.is_active = False
        if item.bank_transaction_id is not None:
            row = session.get(BankTransaction, item.bank_transaction_id)
            row.status = "unmatched"
            bank_txn_ids.append(row.bank_txn_id)
    match.status = "reversed"
    match.reversed_by_user_id = user_id
    match.reversed_at = utc_now()
    match.reversal_reason = reason
    session.flush()
    audit(
        session, user_id, rec.company_id, "reconciliation_match", match.id, "unmatched",
        rule=match.rule, reason=reason, session_number=rec.session_number,
        bank_txn_ids=bank_txn_ids,
        ledger_entry_ids=[i.ledger_entry_id for i in items if i.ledger_entry_id is not None],
    )  # fmt: skip
    identify_breaks(session, user_id, rec)
    return match
