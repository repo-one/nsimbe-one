"""Submit and sign off a bank reconciliation (Day 4, piece P2; AC8).

`in_progress` -> `submit_reconciliation` -> `pending_signoff` -> `close_reconciliation` ->
`closed`; `reject_signoff` returns a pending session to `in_progress` with a reason.

Blocking reasons (checked at submit AND at sign-off, listed all at once in the error): the
unreconciled difference is not 0, an open `reference_mismatch`, `bank_fee`, `unmatched_bank` or
`currency_mismatch` exception, an adjustment waiting for approval. Refused with 409
`reconciliation_blocked` and `reasons` = [{code, message, count}].

Sign-off: a user who is neither the preparer (`prepared_by_user_id`) nor the submitter (403
`segregation_of_duties`). It snapshots every figure of `reconciliation_figures` into the session's
snapshot columns, together with `status = 'closed'` and the sign-off columns, in ONE update (the
triggers freeze the session, its matches, exceptions and adjustments from that moment, so
everything else is written before).
"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.banking.accounts import audit, err
from app.engines.banking.manual import clean_reason, load_reconciliation
from app.engines.banking.sessions import reconciliation_figures
from app.models import ReconciliationAdjustment, ReconciliationException, ReconciliationSession

BLOCKING_EXCEPTIONS = {
    "reference_mismatch": "open proposed match (reference mismatch) to confirm or reject",
    "bank_fee": "open bank fee to adjust",
    "unmatched_bank": "open unmatched bank item to post to suspense",
    "currency_mismatch": "ledger entry in another currency on this bank account",
}


def blocking_reasons(session: Session, rec: ReconciliationSession | int) -> list[dict[str, Any]]:
    """Why this reconciliation cannot be submitted or signed off yet (empty = it can)."""
    rec = load_reconciliation(session, rec)
    reasons: list[dict[str, Any]] = []
    figures = reconciliation_figures(session, rec)
    if figures.unreconciled_difference_minor != 0:
        reasons.append(
            {
                "code": "unreconciled_difference",
                "message": "The unreconciled difference is "
                f"{figures.unreconciled_difference_minor} minor units; it must be 0.",
                "count": 1,
                "difference_minor": figures.unreconciled_difference_minor,
            }
        )
    counts = dict(
        session.execute(
            select(ReconciliationException.exception_type, func.count())
            .where(
                ReconciliationException.session_id == rec.id,
                ReconciliationException.status == "open",
                ReconciliationException.exception_type.in_(tuple(BLOCKING_EXCEPTIONS)),
            )
            .group_by(ReconciliationException.exception_type)
        ).all()
    )
    for exception_type, label in BLOCKING_EXCEPTIONS.items():
        if counts.get(exception_type):
            reasons.append(
                {
                    "code": f"open_{exception_type}",
                    "message": f"{counts[exception_type]} {label}.",
                    "count": counts[exception_type],
                }
            )
    pending = session.scalar(
        select(func.count())
        .select_from(ReconciliationAdjustment)
        .where(
            ReconciliationAdjustment.session_id == rec.id,
            ReconciliationAdjustment.status == "pending_approval",
        )
    )
    if pending:
        reasons.append(
            {
                "code": "adjustment_pending",
                "message": f"{pending} adjustment(s) waiting for approval.",
                "count": int(pending),
            }
        )
    return reasons


def _require_ready(session: Session, rec: ReconciliationSession, action: str) -> None:
    reasons = blocking_reasons(session, rec)
    if reasons:
        raise err(
            "reconciliation_blocked",
            f"Reconciliation {rec.session_number} cannot be {action}: "
            + "; ".join(reason["message"] for reason in reasons),
            409,
            reasons=reasons,
        )


def _require_status(rec: ReconciliationSession, expected: str, action: str) -> None:
    if rec.status != expected:
        raise err(
            "invalid_status",
            f"Reconciliation {rec.session_number} is {rec.status}; {action} needs {expected}.",
            409,
            status=rec.status,
        )


def submit_reconciliation(
    session: Session, user_id: int, rec: ReconciliationSession | int
) -> ReconciliationSession:
    """Submit for sign-off (`in_progress` -> `pending_signoff`), refused while anything blocks."""
    rec = load_reconciliation(session, rec)
    _require_status(rec, "in_progress", "submitting")
    _require_ready(session, rec, "submitted")
    rec.status = "pending_signoff"
    rec.submitted_by_user_id = user_id
    rec.submitted_at = utc_now()
    rec.rejection_reason = None
    rec.rejected_by_user_id = None
    rec.rejected_at = None
    session.flush()
    audit(
        session, user_id, rec.company_id, "reconciliation_session", rec.id, "submitted",
        session_number=rec.session_number,
    )  # fmt: skip
    return rec


def close_reconciliation(
    session: Session, user_id: int, rec: ReconciliationSession | int
) -> ReconciliationSession:
    """Sign off: snapshot the figures and close (`pending_signoff` -> `closed`)."""
    rec = load_reconciliation(session, rec)
    _require_status(rec, "pending_signoff", "sign-off")
    if user_id in (rec.prepared_by_user_id, rec.submitted_by_user_id):
        raise err(
            "segregation_of_duties",
            "Sign-off needs a user who neither prepared nor submitted the reconciliation.",
            403,
        )
    _require_ready(session, rec, "signed off")
    figures = reconciliation_figures(session, rec)
    for column, value in figures.snapshot().items():
        setattr(rec, column, value)
    rec.signed_off_by_user_id = user_id
    rec.signed_off_at = utc_now()
    rec.status = "closed"
    session.flush()
    audit(
        session, user_id, rec.company_id, "reconciliation_session", rec.id, "signed_off",
        session_number=rec.session_number, **figures.snapshot(),
    )  # fmt: skip
    return rec


def reject_signoff(
    session: Session, user_id: int, rec: ReconciliationSession | int, reason: str
) -> ReconciliationSession:
    """Send a pending reconciliation back to `in_progress` with a reason."""
    rec = load_reconciliation(session, rec)
    _require_status(rec, "pending_signoff", "rejecting a sign-off")
    reason = clean_reason(reason)
    submitted_by = rec.submitted_by_user_id
    rec.status = "in_progress"
    rec.submitted_by_user_id = None
    rec.submitted_at = None
    rec.rejection_reason = reason
    rec.rejected_by_user_id = user_id
    rec.rejected_at = utc_now()
    session.flush()
    audit(
        session, user_id, rec.company_id, "reconciliation_session", rec.id, "rejected",
        session_number=rec.session_number, reason=reason, submitted_by=submitted_by,
    )  # fmt: skip
    return rec
