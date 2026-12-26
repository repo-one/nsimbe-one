"""Bank reconciliations: sessions, matching, manual matches, proposals, adjustments, sign-off.

Every record carries `allowed_actions` computed here for the caller from the record's status, the
caller's permission in the record's company, segregation of duties and the engine's blocking
reasons (`close.blocking_reasons`). The UI shows an action only when it is listed.
"""

from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.banking import adjustments as adjustment_engine
from app.engines.banking import close as close_engine
from app.engines.banking import manual as manual_engine
from app.engines.banking.matching import match_transactions
from app.engines.banking.sessions import (
    reconciliation_exceptions,
    reconciliation_figures,
    reconciliation_ledger_lines,
    reconciliation_rows,
    start_reconciliation,
)
from app.engines.errors import DocumentError
from app.models import (
    BankStatement,
    BankTransaction,
    Company,
    JournalHeader,
    JournalLine,
    ReconciliationAdjustment,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationMatchItem,
    ReconciliationSession,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import bank as schemas
from app.services.bank_common import Refs, rules_of
from app.services.documents import holds, load_row, paginate, require_any, run
from app.services.errors import ApiError
from app.services.gl import _source_documents

PREPARE = codes.BANK_RECONCILIATIONS_PREPARE
APPROVE = codes.BANK_RECONCILIATIONS_APPROVE

# --- figures and summaries ------------------------------------------------------------------


def figures_view(db: Session, rec: ReconciliationSession) -> schemas.ReconciliationFigures:
    f = reconciliation_figures(db, rec)
    return schemas.ReconciliationFigures(
        currency_code=f.currency_code,
        is_snapshot=rec.status == "closed",
        statement_closing_balance_minor=f.statement_closing_minor,
        ledger_balance_before_adjustments_minor=f.ledger_before_adjustments_minor,
        adjustments_minor=f.adjustments_minor,
        adjusted_ledger_balance_minor=f.adjusted_ledger_minor,
        unadjusted_difference_minor=f.unadjusted_difference_minor,
        unpresented_payments_minor=f.unpresented_payments_minor,
        deposits_in_transit_minor=f.deposits_in_transit_minor,
        reconciled_bank_balance_minor=f.reconciled_bank_minor,
        unreconciled_difference_minor=f.unreconciled_difference_minor,
        statement_rows_imported=f.statement_rows_imported,
        duplicate_rows_excluded=f.duplicate_rows_excluded,
        auto_matched_pairs=f.auto_matched_pairs,
        reference_mismatch_count=f.reference_mismatch_count,
        bank_fee_rows=f.bank_fee_rows,
        bank_fees_minor=f.bank_fees_minor,
        unmatched_bank_rows=f.unmatched_bank_rows,
        unmatched_bank_minor=f.unmatched_bank_minor,
        unpresented_payment_count=f.unpresented_payment_count,
        deposit_in_transit_count=f.deposit_in_transit_count,
    )


def _open_exceptions(db: Session, rec: ReconciliationSession) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(ReconciliationException)
            .where(
                ReconciliationException.session_id == rec.id,
                ReconciliationException.status == "open",
            )
        )
        or 0
    )


def _statement_reference(db: Session, rec: ReconciliationSession) -> str:
    return db.get(BankStatement, rec.statement_id).statement_reference


def summary_fields(
    db: Session, refs: Refs, rec: ReconciliationSession, figures: schemas.ReconciliationFigures
) -> dict[str, Any]:
    return {
        "id": rec.id,
        "company_id": rec.company_id,
        "session_number": rec.session_number,
        "bank_account": refs.bank(rec.bank_account_id),
        "statement_id": rec.statement_id,
        "statement_reference": _statement_reference(db, rec),
        "period_start": rec.period_start,
        "period_end": rec.period_end,
        "status": rec.status,
        "prepared_by": refs.users.need(rec.prepared_by_user_id),
        "created_at": rec.created_at,
        "signed_off_by": refs.users.ref(rec.signed_off_by_user_id),
        "signed_off_at": rec.signed_off_at,
        "unreconciled_difference_minor": figures.unreconciled_difference_minor,
        "open_exceptions": _open_exceptions(db, rec),
    }


def summary(db: Session, refs: Refs, rec: ReconciliationSession) -> schemas.ReconciliationSummary:
    return schemas.ReconciliationSummary(**summary_fields(db, refs, rec, figures_view(db, rec)))


# --- allowed actions ------------------------------------------------------------------------


def _can_propose(db: Session, rec: ReconciliationSession, refs: Refs) -> bool:
    """An open fee or unmatched-bank exception without a pending adjustment of its kind, on a
    bank account in the company's functional currency (Day 5 owns the rest)."""
    bank = refs.bank_row(rec.bank_account_id)
    company = db.get(Company, rec.company_id)
    if bank.currency_code != company.functional_currency_code:
        return False
    pending = set(
        db.scalars(
            select(ReconciliationAdjustment.kind).where(
                ReconciliationAdjustment.session_id == rec.id,
                ReconciliationAdjustment.status == "pending_approval",
            )
        )
    )
    open_types = set(
        db.scalars(
            select(ReconciliationException.exception_type).where(
                ReconciliationException.session_id == rec.id,
                ReconciliationException.status == "open",
                ReconciliationException.exception_type.in_(("bank_fee", "unmatched_bank")),
            )
        )
    )
    return ("bank_fee" in open_types and "bank_charges" not in pending) or (
        "unmatched_bank" in open_types and "suspense" not in pending
    )


def reconciliation_actions(
    db: Session, access: AccessContext, refs: Refs, rec: ReconciliationSession
) -> list[str]:
    held = access.permissions_for(rec.company_id)
    me = access.user.id
    actions: list[str] = []
    if rec.status == "in_progress" and PREPARE in held:
        actions += ["run_matching", "manual_match"]
        if db.scalar(
            select(ReconciliationException.id).where(
                ReconciliationException.session_id == rec.id,
                ReconciliationException.exception_type == "reference_mismatch",
                ReconciliationException.status == "open",
            )
        ):
            actions.append("decide_proposal")
        if _can_propose(db, rec, refs):
            actions.append("propose_adjustment")
        if not close_engine.blocking_reasons(db, rec):
            actions.append("submit")
    elif (
        rec.status == "pending_signoff"
        and APPROVE in held
        and me not in (rec.prepared_by_user_id, rec.submitted_by_user_id)
    ):
        if not close_engine.blocking_reasons(db, rec):
            actions.append("sign_off")
        actions.append("reject_signoff")
    return actions


# --- detail ---------------------------------------------------------------------------------


def _match_views(
    db: Session, access: AccessContext, refs: Refs, rec: ReconciliationSession
) -> list[schemas.ReconMatch]:
    matches = list(
        db.scalars(
            select(ReconciliationMatch)
            .where(ReconciliationMatch.session_id == rec.id)
            .order_by(ReconciliationMatch.id)
        )
    )
    banks: dict[int, list[int]] = defaultdict(list)
    ledgers: dict[int, list[int]] = defaultdict(list)
    for item in db.scalars(
        select(ReconciliationMatchItem)
        .join(ReconciliationMatch, ReconciliationMatch.id == ReconciliationMatchItem.match_id)
        .where(ReconciliationMatch.session_id == rec.id)
        .order_by(ReconciliationMatchItem.id)
    ):
        if item.bank_transaction_id is not None:
            banks[item.match_id].append(item.bank_transaction_id)
        if item.ledger_entry_id is not None:
            ledgers[item.match_id].append(item.ledger_entry_id)
    can_reverse = rec.status == "in_progress" and holds(access, rec.company_id, PREPARE)
    return [
        schemas.ReconMatch(
            id=m.id,
            match_type=m.match_type,
            rule=m.rule,
            reason=m.reason,
            status=m.status,
            bank_transaction_ids=banks[m.id],
            ledger_entry_ids=ledgers[m.id],
            created_by=refs.users.need(m.created_by_user_id),
            created_at=m.created_at,
            reversed_by=refs.users.ref(m.reversed_by_user_id),
            reversed_at=m.reversed_at,
            reversal_reason=m.reversal_reason,
            allowed_actions=["reverse"]
            if can_reverse and m.status == "active" and m.match_type != "adjustment"
            else [],
        )
        for m in matches
    ]


def _exception_views(
    db: Session, access: AccessContext, refs: Refs, rec: ReconciliationSession
) -> list[schemas.ReconException]:
    can_decide = rec.status == "in_progress" and holds(access, rec.company_id, PREPARE)
    return [
        schemas.ReconException(
            id=e.id,
            exception_type=e.exception_type,
            rule=e.rule,
            status=e.status,
            bank_transaction_id=e.bank_transaction_id,
            ledger_entry_id=e.ledger_entry_id,
            amount_minor=e.amount_minor,
            resolution=e.resolution,
            adjustment_id=e.adjustment_id,
            match_id=e.match_id,
            resolved_by=refs.users.ref(e.resolved_by_user_id),
            resolved_at=e.resolved_at,
            note=e.note,
            allowed_actions=["confirm", "reject"]
            if can_decide and e.exception_type == "reference_mismatch" and e.status == "open"
            else [],
        )
        for e in reconciliation_exceptions(db, rec)
    ]


def _adjustment_lines(
    db: Session, refs: Refs, rec: ReconciliationSession, adjustment: ReconciliationAdjustment
) -> list[schemas.AdjustmentLine]:
    """Posted: the journal's lines. Pending or rejected: the lines it would post for the statement
    rows its exceptions still name (empty once those rows moved to a newer adjustment)."""
    if adjustment.journal_id is not None:
        rows = db.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == adjustment.journal_id)
            .order_by(JournalLine.line_number)
        )
        return [
            schemas.AdjustmentLine(
                line_number=line.line_number,
                account=refs.gl(line.account_id),
                side=line.side,
                amount_minor=line.transaction_amount_minor,
                bank_ref=line.bank_ref or "",
            )
            for line in rows
        ]
    row_ids = set(
        db.scalars(
            select(ReconciliationException.bank_transaction_id).where(
                ReconciliationException.adjustment_id == adjustment.id,
                ReconciliationException.bank_transaction_id.is_not(None),
            )
        )
    )
    if not row_ids:
        return []
    rows = list(
        db.scalars(
            select(BankTransaction)
            .where(BankTransaction.id.in_(row_ids))
            .order_by(BankTransaction.row_number)
        )
    )
    try:
        plan = adjustment_engine._plan_for_rows(db, rec, adjustment.kind, rows)
    except DocumentError:
        return []
    return [
        schemas.AdjustmentLine(
            line_number=number,
            account=refs.gl_by_code(line.account_code),
            side=line.side,
            amount_minor=line.transaction_amount_minor,
            bank_ref=line.bank_ref or "",
        )
        for number, line in enumerate(plan.lines, start=1)
    ]


def _adjustment_views(
    db: Session, access: AccessContext, refs: Refs, rec: ReconciliationSession
) -> list[schemas.ReconAdjustment]:
    held = access.permissions_for(rec.company_id)
    views = []
    for a in db.scalars(
        select(ReconciliationAdjustment)
        .where(ReconciliationAdjustment.session_id == rec.id)
        .order_by(ReconciliationAdjustment.id)
    ):
        decidable = (
            rec.status == "in_progress"
            and a.status == "pending_approval"
            and APPROVE in held
            and a.prepared_by_user_id != access.user.id
        )
        views.append(
            schemas.ReconAdjustment(
                id=a.id,
                kind=a.kind,
                gl_date=a.gl_date,
                total_minor=a.total_minor,
                status=a.status,
                prepared_by=refs.users.need(a.prepared_by_user_id),
                prepared_at=a.prepared_at,
                approved_by=refs.users.ref(a.approved_by_user_id),
                approved_at=a.approved_at,
                rejected_by=refs.users.ref(a.rejected_by_user_id),
                rejected_at=a.rejected_at,
                rejection_reason=a.rejection_reason,
                journal=refs.journal(a.journal_id),
                lines=_adjustment_lines(db, refs, rec, a),
                allowed_actions=["approve", "reject"] if decidable else [],
            )
        )
    return views


def _ledger_line_views(
    db: Session, refs: Refs, rec: ReconciliationSession
) -> list[schemas.ReconLedgerLine]:
    lines = reconciliation_ledger_lines(db, rec)
    journals = (
        list(
            db.scalars(
                select(JournalHeader).where(
                    JournalHeader.id.in_({ln["journal_id"] for ln in lines})
                )
            )
        )
        if lines
        else []
    )
    documents = _source_documents(db, journals)
    result = []
    for ln in lines:
        document = documents.get(ln["journal_id"])
        result.append(
            schemas.ReconLedgerLine(
                ledger_entry_id=ln["entry_id"],
                gl_date=ln["gl_date"],
                reference=ln["displayed_reference"],
                description=ln["description"],
                amount_minor=ln["amount_minor"],
                currency_code=ln["currency_code"],
                journal=refs.journal(ln["journal_id"]),
                source_document=schemas.LedgerSourceDocument(
                    type=document.type, id=document.id, number=document.number
                )
                if document
                else None,
                bank_ref=ln["bank_ref"],
            )
        )
    return result


def reconciliation_detail(
    db: Session, access: AccessContext, rec: ReconciliationSession
) -> schemas.Reconciliation:
    refs = Refs(db)
    figures = figures_view(db, rec)
    rejection = (
        schemas.SignoffRejection(
            reason=rec.rejection_reason,
            rejected_by=refs.users.need(rec.rejected_by_user_id),
            rejected_at=rec.rejected_at,
        )
        if rec.rejection_reason and rec.rejected_by_user_id and rec.rejected_at
        else None
    )
    return schemas.Reconciliation(
        **summary_fields(db, refs, rec, figures),
        figures=figures,
        rules=rules_of(db, refs, rec.bank_account_id),
        rows=[
            schemas.ReconStatementRow(
                id=r["id"],
                row_number=r["row_number"],
                bank_txn_id=r["bank_txn_id"],
                txn_date=r["txn_date"],
                reference=r["reference"],
                amount_minor=r["amount_minor"],
                status=r["status"],
                duplicate_of_id=r["duplicate_of_id"],
            )
            for r in reconciliation_rows(db, rec)
        ],
        ledger_lines=_ledger_line_views(db, refs, rec),
        matches=_match_views(db, access, refs, rec),
        exceptions=_exception_views(db, access, refs, rec),
        adjustments=_adjustment_views(db, access, refs, rec),
        submitted_by=refs.users.ref(rec.submitted_by_user_id),
        submitted_at=rec.submitted_at,
        signoff_rejection=rejection,
        allowed_actions=reconciliation_actions(db, access, refs, rec),
    )


# --- reads ----------------------------------------------------------------------------------


def list_reconciliations(
    db: Session,
    access: AccessContext,
    company_id: int,
    bank_account_id: int | None,
    status: str | None,
    limit: int,
    offset: int,
) -> schemas.Page[schemas.ReconciliationSummary]:
    require_any(access, company_id, codes.BANK_READ)
    stmt = select(ReconciliationSession).where(ReconciliationSession.company_id == company_id)
    if bank_account_id is not None:
        stmt = stmt.where(ReconciliationSession.bank_account_id == bank_account_id)
    if status is not None:
        stmt = stmt.where(ReconciliationSession.status == status)
    rows, total = paginate(db, stmt, [ReconciliationSession.id.desc()], limit, offset)
    refs = Refs(db)
    return schemas.Page(items=[summary(db, refs, r) for r in rows], total=total)


def get_reconciliation(
    db: Session, access: AccessContext, reconciliation_id: int
) -> schemas.Reconciliation:
    rec = load_row(db, access, ReconciliationSession, reconciliation_id, codes.BANK_READ)
    return reconciliation_detail(db, access, rec)


# --- workflow -------------------------------------------------------------------------------


def _reload(db: Session, access: AccessContext, reconciliation_id: int) -> schemas.Reconciliation:
    return reconciliation_detail(db, access, db.get(ReconciliationSession, reconciliation_id))


def start(db: Session, access: AccessContext, statement_id: int) -> schemas.Reconciliation:
    statement = load_row(db, access, BankStatement, statement_id, PREPARE)

    def action() -> int:
        rec, _result = start_reconciliation(db, access.user.id, statement.id)
        return rec.id

    return _reload(db, access, run(db, action))


def _step(
    db: Session, access: AccessContext, reconciliation_id: int, code: str, action
) -> schemas.Reconciliation:
    """Load the session (404 / 403 for `code` in its company), run the engine call, reload."""
    rec = load_row(db, access, ReconciliationSession, reconciliation_id, code)
    run(db, lambda: action(rec))
    return _reload(db, access, reconciliation_id)


def run_matching(db: Session, access: AccessContext, reconciliation_id: int):
    return _step(
        db,
        access,
        reconciliation_id,
        PREPARE,
        lambda rec: match_transactions(db, access.user.id, rec),
    )


def manual_match(
    db: Session, access: AccessContext, reconciliation_id: int, body: schemas.ManualMatchInput
):
    return _step(
        db,
        access,
        reconciliation_id,
        PREPARE,
        lambda rec: manual_engine.create_manual_match(
            db,
            access.user.id,
            rec,
            list(body.bank_transaction_ids),
            list(body.ledger_entry_ids),
            body.reason,
        ),
    )


def reverse_match(
    db: Session, access: AccessContext, reconciliation_id: int, match_id: int, reason: str
):
    return _step(
        db,
        access,
        reconciliation_id,
        PREPARE,
        lambda rec: manual_engine.reverse_match(db, access.user.id, rec, match_id, reason),
    )


def confirm_proposal(
    db: Session, access: AccessContext, reconciliation_id: int, exception_id: int, reason: str
):
    return _step(
        db,
        access,
        reconciliation_id,
        PREPARE,
        lambda rec: manual_engine.confirm_proposal(db, access.user.id, rec, exception_id, reason),
    )


def reject_proposal(
    db: Session, access: AccessContext, reconciliation_id: int, exception_id: int, reason: str
):
    return _step(
        db,
        access,
        reconciliation_id,
        PREPARE,
        lambda rec: manual_engine.reject_proposal(db, access.user.id, rec, exception_id, reason),
    )


def propose_adjustment(db: Session, access: AccessContext, reconciliation_id: int, kind: str):
    return _step(
        db,
        access,
        reconciliation_id,
        PREPARE,
        lambda rec: adjustment_engine.propose_adjustment(db, access.user.id, rec, kind),
    )


def _sod(message: str) -> ApiError:
    return ApiError(403, "segregation_of_duties", message)


def _pending_adjustment_guard(
    db: Session, access: AccessContext, reconciliation_id: int, adjustment_id: int
) -> None:
    """The preparer cannot decide their own adjustment, approve or reject (403)."""
    adjustment = db.get(ReconciliationAdjustment, adjustment_id)
    if (
        adjustment is not None
        and adjustment.session_id == reconciliation_id
        and adjustment.status == "pending_approval"
        and adjustment.prepared_by_user_id == access.user.id
    ):
        raise _sod("The approver of an adjustment must be a different user from its preparer.")


def approve_adjustment(
    db: Session, access: AccessContext, reconciliation_id: int, adjustment_id: int
):
    return _step(
        db,
        access,
        reconciliation_id,
        APPROVE,
        lambda rec: adjustment_engine.approve_adjustment(db, access.user.id, rec, adjustment_id),
    )


def reject_adjustment(
    db: Session, access: AccessContext, reconciliation_id: int, adjustment_id: int, reason: str
):
    load_row(db, access, ReconciliationSession, reconciliation_id, APPROVE)
    _pending_adjustment_guard(db, access, reconciliation_id, adjustment_id)
    return _step(
        db,
        access,
        reconciliation_id,
        APPROVE,
        lambda rec: adjustment_engine.reject_adjustment(
            db, access.user.id, rec, adjustment_id, reason
        ),
    )


def submit(db: Session, access: AccessContext, reconciliation_id: int):
    return _step(
        db,
        access,
        reconciliation_id,
        PREPARE,
        lambda rec: close_engine.submit_reconciliation(db, access.user.id, rec),
    )


def sign_off(db: Session, access: AccessContext, reconciliation_id: int):
    return _step(
        db,
        access,
        reconciliation_id,
        APPROVE,
        lambda rec: close_engine.close_reconciliation(db, access.user.id, rec),
    )


def reject_signoff(db: Session, access: AccessContext, reconciliation_id: int, reason: str):
    rec = load_row(db, access, ReconciliationSession, reconciliation_id, APPROVE)
    if rec.status == "pending_signoff" and access.user.id in (
        rec.prepared_by_user_id,
        rec.submitted_by_user_id,
    ):
        raise _sod("A sign-off cannot be rejected by the user who prepared or submitted it.")
    return _step(
        db,
        access,
        reconciliation_id,
        APPROVE,
        lambda rec: close_engine.reject_signoff(db, access.user.id, rec, reason),
    )
