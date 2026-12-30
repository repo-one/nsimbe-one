"""Reconciliation adjustments: the bank charges and suspense journals (Day 4, piece P2).

`propose_adjustment` (preparer) builds ONE journal from all open `bank_fee` (kind `bank_charges`)
or `unmatched_bank` (kind `suspense`) exceptions of the session; `approve_adjustment` (a different
user) posts it through `post_subledger_journal` and then matches each bank-GL ledger line to its
statement row (match type `adjustment`), resolves the exceptions and, for kind `suspense`, opens
one suspense item per row; `reject_adjustment` leaves the exceptions open.

Journal shape (plan "Adjustments"): rows in statement row order, and within each row the debit
line first, then the credit line. Money out: Dr fee / suspense account, Cr bank GL. Money in
(a refund or an unidentified receipt): Dr bank GL, Cr the other account. Every line carries
`bank_ref` = the row's bank transaction ID; GL date = statement period end; the journal is in the
bank account's currency. Rate: 1.0000 on a functional-currency account; on a foreign-currency
account both lines are in the account's currency at the `exchange_rates` rate of the GL date (the
period end, exact date: 422 `rate_not_found` otherwise), functional = HALF_UP (Day 5, AC13).

The lines of a pending adjustment are not stored: they are rebuilt from the statement rows its
exceptions name (the exceptions keep `adjustment_id`, even when a later run of matching
supersedes them). At approval every one of those rows must still be unmatched with a current open
exception of the right type, else 409 `adjustment_stale` (reject and propose again).
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.access.approval_matrix import functional_debit_total, require_approval
from app.engines.banking.accounts import audit, err, get_reconciliation_rules, load
from app.engines.banking.manual import clean_reason, load_reconciliation, require_in_progress
from app.engines.fx_rates import rate_for
from app.engines.ledger.service import _find_period
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import (
    BankAccount,
    BankTransaction,
    ChartOfAccount,
    Company,
    LedgerEntry,
    ReconciliationAdjustment,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationMatchItem,
    ReconciliationSession,
    SuspenseItem,
)

EXCEPTION_TYPE = {"bank_charges": "bank_fee", "suspense": "unmatched_bank"}
JOURNAL_SOURCE = {"bank_charges": "bank_charges", "suspense": "bank_suspense"}


@dataclass
class AdjustmentPlan:
    """What an adjustment would post: the rows, the journal lines and the total."""

    kind: str
    gl_date: date
    description: str
    rows: list[BankTransaction]
    lines: list[SubledgerLine]
    total_minor: int


def _context(session: Session, rec: ReconciliationSession):
    account = session.get(BankAccount, rec.bank_account_id)
    company = session.get(Company, rec.company_id)
    return account, company


def _kind(kind: object) -> str:
    if kind not in EXCEPTION_TYPE:
        raise err("invalid_kind", "Adjustment kind must be bank_charges or suspense.", 422)
    return str(kind)


def _description(kind: str, rows: list[BankTransaction]) -> str:
    if kind == "bank_charges":
        return "Bank charges"
    if all(row.amount_minor > 0 for row in rows):
        return "Unidentified receipt to suspense"
    if all(row.amount_minor < 0 for row in rows):
        return "Unidentified payment to suspense"
    return "Unidentified items to suspense"


def _lines(
    rows: list[BankTransaction], currency_code: str, bank_code: str, other_code: str, rate: str
) -> list[SubledgerLine]:
    lines: list[SubledgerLine] = []
    for row in rows:
        amount = abs(row.amount_minor)
        sides = (
            (("Dr", bank_code), ("Cr", other_code))
            if row.amount_minor > 0
            else (("Dr", other_code), ("Cr", bank_code))
        )
        for side, code in sides:
            lines.append(
                SubledgerLine(
                    account_code=code,
                    side=side,
                    currency_code=currency_code,
                    transaction_amount_minor=amount,
                    exchange_rate=rate,
                    description=row.reference[:200],
                    bank_ref=row.bank_txn_id,
                )
            )
    return lines


def _plan_for_rows(
    session: Session, rec: ReconciliationSession, kind: str, rows: list[BankTransaction]
) -> AdjustmentPlan:
    account, company = _context(session, rec)
    rate = rate_for(
        session, account.currency_code, company.functional_currency_code, rec.period_end
    )
    rules = get_reconciliation_rules(session, account.id)
    bank_code = session.get(ChartOfAccount, account.gl_account_id).code
    other_id = rules.fee_account_id if kind == "bank_charges" else rules.suspense_account_id
    other_code = session.get(ChartOfAccount, other_id).code
    return AdjustmentPlan(
        kind=kind,
        gl_date=rec.period_end,
        description=_description(kind, rows),
        rows=rows,
        lines=_lines(rows, account.currency_code, bank_code, other_code, rate),
        total_minor=sum(abs(row.amount_minor) for row in rows),
    )


def plan_adjustment(
    session: Session, rec: ReconciliationSession | int, kind: str
) -> AdjustmentPlan:
    """The journal the open `bank_fee` / `unmatched_bank` exceptions would produce (nothing is
    saved): what the UI shows before the adjustment is prepared."""
    rec = load_reconciliation(session, rec)
    kind = _kind(kind)
    rows = list(
        session.scalars(
            select(BankTransaction)
            .join(
                ReconciliationException,
                ReconciliationException.bank_transaction_id == BankTransaction.id,
            )
            .where(
                ReconciliationException.session_id == rec.id,
                ReconciliationException.exception_type == EXCEPTION_TYPE[kind],
                ReconciliationException.status == "open",
                BankTransaction.status == "unmatched",
            )
            .order_by(BankTransaction.row_number)
        )
    )
    if not rows:
        raise err(
            "nothing_to_adjust",
            f"There are no open {EXCEPTION_TYPE[kind]} exceptions to adjust.",
            422,
            kind=kind,
        )
    return _plan_for_rows(session, rec, kind, rows)


def _check_period_open(session: Session, company_id: int, gl_date: date) -> None:
    period = _find_period(session, company_id, gl_date)
    if period is None:
        raise err("period_not_found", f"No financial period exists for {gl_date}.", 422)
    if period.status != "open":
        raise err(
            "period_not_open",
            f"Period {period.name} is {period.status}; the adjustment cannot be posted.",
            409,
        )


def propose_adjustment(
    session: Session, user_id: int, rec: ReconciliationSession | int, kind: str
) -> ReconciliationAdjustment:
    """Prepare the adjustment of `kind` from the open exceptions (one pending per kind)."""
    rec = load_reconciliation(session, rec)
    require_in_progress(rec, "an adjustment")
    kind = _kind(kind)
    pending = session.scalars(
        select(ReconciliationAdjustment).where(
            ReconciliationAdjustment.session_id == rec.id,
            ReconciliationAdjustment.kind == kind,
            ReconciliationAdjustment.status == "pending_approval",
        )
    ).first()
    if pending is not None:
        raise err(
            "adjustment_pending",
            f"A {kind} adjustment is already waiting for approval; approve or reject it first.",
            409,
            adjustment_id=pending.id,
        )
    plan = plan_adjustment(session, rec, kind)
    _check_period_open(session, rec.company_id, plan.gl_date)
    adjustment = ReconciliationAdjustment(
        session_id=rec.id,
        kind=kind,
        gl_date=plan.gl_date,
        total_minor=plan.total_minor,
        status="pending_approval",
        prepared_by_user_id=user_id,
    )
    session.add(adjustment)
    session.flush()
    row_ids = [row.id for row in plan.rows]
    for exception in session.scalars(
        select(ReconciliationException).where(
            ReconciliationException.session_id == rec.id,
            ReconciliationException.exception_type == EXCEPTION_TYPE[kind],
            ReconciliationException.status == "open",
            ReconciliationException.bank_transaction_id.in_(row_ids),
        )
    ):
        exception.adjustment_id = adjustment.id
    session.flush()
    audit(
        session, user_id, rec.company_id, "reconciliation_adjustment", adjustment.id, "prepared",
        kind=kind, session_number=rec.session_number, total_minor=plan.total_minor,
        bank_txn_ids=[row.bank_txn_id for row in plan.rows], gl_date=plan.gl_date,
    )  # fmt: skip
    return adjustment


def _load_adjustment(
    session: Session, rec: ReconciliationSession, adjustment_id: int
) -> ReconciliationAdjustment:
    adjustment = load(session, ReconciliationAdjustment, adjustment_id, "Adjustment")
    if adjustment.session_id != rec.id:
        raise err("not_found", "Adjustment not found.", 404)
    if adjustment.status != "pending_approval":
        raise err(
            "invalid_status",
            f"Adjustment {adjustment.id} is {adjustment.status}; it cannot be decided now.",
            409,
            status=adjustment.status,
        )
    return adjustment


def _adjustment_rows(
    session: Session, rec: ReconciliationSession, adjustment: ReconciliationAdjustment
) -> list[BankTransaction]:
    """The rows of a pending adjustment, each checked to be still unmatched with a current open
    exception of the kind's type."""
    row_ids = set(
        session.scalars(
            select(ReconciliationException.bank_transaction_id).where(
                ReconciliationException.adjustment_id == adjustment.id,
                ReconciliationException.bank_transaction_id.is_not(None),
            )
        )
    )
    rows = list(
        session.scalars(
            select(BankTransaction)
            .where(BankTransaction.id.in_(row_ids))
            .order_by(BankTransaction.row_number)
        )
    )
    for row in rows:
        current = session.scalars(
            select(ReconciliationException).where(
                ReconciliationException.session_id == rec.id,
                ReconciliationException.bank_transaction_id == row.id,
                ReconciliationException.exception_type == EXCEPTION_TYPE[adjustment.kind],
                ReconciliationException.status == "open",
            )
        ).first()
        if row.status != "unmatched" or current is None:
            raise err(
                "adjustment_stale",
                f"Row {row.bank_txn_id} changed after the adjustment was prepared; reject it and "
                "propose it again.",
                409,
                bank_txn_id=row.bank_txn_id,
            )
    if not rows:
        raise err("adjustment_stale", "The adjustment names no statement rows.", 409)
    return rows


def approve_adjustment(
    session: Session, user_id: int, rec: ReconciliationSession | int, adjustment_id: int
) -> ReconciliationAdjustment:
    """Approve (a different user from the preparer), post the journal, match its bank lines to
    the statement rows, resolve the exceptions and open the suspense items."""
    rec = load_reconciliation(session, rec)
    require_in_progress(rec, "approving an adjustment")
    adjustment = _load_adjustment(session, rec, adjustment_id)
    if user_id == adjustment.prepared_by_user_id:
        raise err(
            "segregation_of_duties",
            "The approver of an adjustment must be a different user from its preparer.",
            403,
        )
    account, company = _context(session, rec)
    rows = _adjustment_rows(session, rec, adjustment)
    plan = _plan_for_rows(session, rec, adjustment.kind, rows)
    require_approval(  # Day 9 approval matrix
        session,
        document_type="bank_adjustment",
        company_id=company.id,
        amount_minor=functional_debit_total(plan.lines),
        approver_user_id=user_id,
        preparer_user_id=adjustment.prepared_by_user_id,
    )
    source = JOURNAL_SOURCE[adjustment.kind]
    journal = post_subledger_journal(
        session,
        company_id=company.id,
        source=source,
        source_reference=f"{rec.session_number}/ADJ-{adjustment.id}",
        gl_date=adjustment.gl_date,
        description=plan.description,
        lines=plan.lines,
        prepared_by_user_id=adjustment.prepared_by_user_id,
        approved_by_user_id=user_id,
        posted_by_user_id=user_id,
    )
    adjustment.journal_id = journal.id
    adjustment.total_minor = plan.total_minor
    adjustment.status = "posted"
    adjustment.approved_by_user_id = user_id
    adjustment.approved_at = utc_now()
    session.flush()
    audit(
        session, user_id, rec.company_id, "reconciliation_adjustment", adjustment.id, "approved",
        kind=adjustment.kind, session_number=rec.session_number, journal_id=journal.id,
        journal_number=journal.journal_number,
    )  # fmt: skip
    audit(
        session, user_id, rec.company_id, "reconciliation_adjustment", adjustment.id, "posted",
        kind=adjustment.kind, journal_id=journal.id, total_minor=plan.total_minor,
    )  # fmt: skip

    entries = {
        entry.bank_ref: entry
        for entry in session.scalars(
            select(LedgerEntry).where(
                LedgerEntry.journal_id == journal.id,
                LedgerEntry.account_id == account.gl_account_id,
            )
        )
    }
    now = utc_now()
    for row in rows:
        entry = entries.get(row.bank_txn_id)
        if entry is None:  # pragma: no cover - the journal was built from these rows
            raise err("adjustment_stale", f"No ledger line was posted for {row.bank_txn_id}.", 500)
        match = ReconciliationMatch(
            session_id=rec.id,
            match_type="adjustment",
            rule="adjustment",
            status="active",
            created_by_user_id=user_id,
        )
        session.add(match)
        session.flush()
        session.add(ReconciliationMatchItem(match_id=match.id, bank_transaction_id=row.id))
        session.add(ReconciliationMatchItem(match_id=match.id, ledger_entry_id=entry.id))
        row.status = "matched"
        exception = session.scalars(
            select(ReconciliationException).where(
                ReconciliationException.session_id == rec.id,
                ReconciliationException.bank_transaction_id == row.id,
                ReconciliationException.exception_type == EXCEPTION_TYPE[adjustment.kind],
                ReconciliationException.status == "open",
            )
        ).one()
        exception.status = "resolved"
        exception.adjustment_id = adjustment.id
        exception.match_id = match.id
        exception.resolution = (
            f"Posted on {journal.journal_number} ({adjustment.kind}); ledger line matched."
        )
        exception.resolved_by_user_id = user_id
        exception.resolved_at = now
        session.flush()
        audit(
            session, user_id, rec.company_id, "reconciliation_match", match.id, "matched",
            rule="adjustment", session_number=rec.session_number, bank_txn_id=row.bank_txn_id,
            ledger_entry_id=entry.id, journal_id=journal.id, amount_minor=row.amount_minor,
        )  # fmt: skip
        if adjustment.kind == "suspense":
            item = SuspenseItem(
                company_id=rec.company_id,
                bank_account_id=account.id,
                bank_transaction_id=row.id,
                session_id=rec.id,
                amount_minor=row.amount_minor,
                currency_code=row.currency_code,
                opened_on=adjustment.gl_date,
                journal_id=journal.id,
                status="open",
            )
            session.add(item)
            session.flush()
            audit(
                session, user_id, rec.company_id, "suspense_item", item.id, "created",
                session_number=rec.session_number, bank_txn_id=row.bank_txn_id,
                amount_minor=row.amount_minor, journal_id=journal.id,
            )  # fmt: skip
    session.flush()
    return adjustment


def reject_adjustment(
    session: Session,
    user_id: int,
    rec: ReconciliationSession | int,
    adjustment_id: int,
    reason: str,
) -> ReconciliationAdjustment:
    """Reject a pending adjustment (reason required). Its exceptions stay open."""
    rec = load_reconciliation(session, rec)
    require_in_progress(rec, "rejecting an adjustment")
    reason = clean_reason(reason)
    adjustment = _load_adjustment(session, rec, adjustment_id)
    adjustment.status = "rejected"
    adjustment.rejected_by_user_id = user_id
    adjustment.rejected_at = utc_now()
    adjustment.rejection_reason = reason
    session.flush()
    audit(
        session, user_id, rec.company_id, "reconciliation_adjustment", adjustment.id, "rejected",
        kind=adjustment.kind, reason=reason, session_number=rec.session_number,
    )  # fmt: skip
    return adjustment
