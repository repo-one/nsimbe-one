"""Balance sheet reconciliations: the per-period overview of every balance sheet account, and the
prepare / review / reject workflow of one account's reconciliation."""

from typing import Any

from sqlalchemy.orm import Session

from app.engines.banking import balance_sheet as engine
from app.models import BalanceSheetReconciliation, FinancialPeriod
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import bank as schemas
from app.services.bank_common import Refs
from app.services.documents import holds, load_row, require_any, run
from app.services.errors import ApiError, not_found

PREPARE = codes.GL_ACCOUNT_RECS_PREPARE
REVIEW = codes.GL_ACCOUNT_RECS_REVIEW

# Engine source values -> the values of types/bank.ts.
SOURCE = {
    "bank_reconciliation": "bank_reconciliation",
    "subledger": "sub_ledger",
    "suspense": "suspense_register",
    "manual": "manual",
}


def record_view(refs: Refs, record: BalanceSheetReconciliation) -> schemas.BsrReconciliation:
    return schemas.BsrReconciliation(
        id=record.id,
        status=record.status,
        gl_balance_minor=record.gl_balance_minor,
        supporting_balance_minor=record.supporting_balance_minor,
        difference_minor=record.difference_minor,
        explanation=record.explanation or "",
        prepared_by=refs.users.need(record.prepared_by_user_id),
        prepared_at=record.prepared_at,
        reviewed_by=refs.users.ref(record.reviewed_by_user_id),
        reviewed_at=record.reviewed_at,
        rejected_by=refs.users.ref(record.rejected_by_user_id),
        rejected_at=record.rejected_at,
        rejection_reason=record.rejection_reason,
    )


def _row_actions(
    access: AccessContext,
    company_id: int,
    period: FinancialPeriod,
    row: dict[str, Any],
    record: BalanceSheetReconciliation | None,
) -> list[str]:
    actions: list[str] = []
    live = record is not None and record.status in engine.LIVE_STATUSES
    if (
        not live
        and holds(access, company_id, PREPARE)
        and period.status != "future"
        and (row["support_source"] == "manual" or row["support_available"])
    ):
        actions.append("prepare")
    if (
        record is not None
        and record.status == "prepared"
        and holds(access, company_id, REVIEW)
        and record.prepared_by_user_id != access.user.id
    ):
        # `review` is listed whatever the difference: the screen shows it disabled with the
        # reason (review is refused unless the difference is nil) - see types/bank.ts BsrRow.
        actions += ["review", "reject"]
    return actions


def overview(
    db: Session, access: AccessContext, company_id: int, period_id: int
) -> schemas.BsrOverview:
    require_any(access, company_id, *codes.BSR_READ)
    rows = run(db, lambda: engine.balance_sheet_overview(db, company_id, period_id))
    period = db.get(FinancialPeriod, period_id)
    if period is None or period.company_id != company_id:
        raise not_found()
    refs = Refs(db)
    result = []
    for row in rows:
        record = (
            db.get(BalanceSheetReconciliation, row["reconciliation_id"])
            if row["reconciliation_id"]
            else None
        )
        supporting = row["supporting_balance_minor"]
        gl_balance = row["gl_balance_minor"]
        if record is not None and record.status in engine.LIVE_STATUSES:
            supporting = record.supporting_balance_minor
        difference = None if supporting is None else gl_balance - supporting
        result.append(
            schemas.BsrRow(
                account=schemas.BsrAccountRef(
                    id=row["account_id"],
                    code=row["account_code"],
                    name=row["account_name"],
                    account_type=row["account_type"],
                ),
                gl_balance_minor=gl_balance,
                support_source=SOURCE[row["support_source"]],
                supporting_balance_minor=supporting,
                difference_minor=difference,
                currency_code=row["currency_code"],
                support_note=row["support_note"],
                reconciliation=record_view(refs, record) if record else None,
                allowed_actions=_row_actions(access, company_id, period, row, record),
            )
        )
    return schemas.BsrOverview(
        company_id=company_id,
        period=schemas.BsrPeriod(
            id=period.id,
            name=period.name,
            start_date=period.start_date,
            end_date=period.end_date,
            status=period.status,
        ),
        rows=result,
    )


def prepare(
    db: Session, access: AccessContext, body: schemas.BsrPrepareInput
) -> schemas.BsrReconciliation:
    require_any(access, body.company_id, PREPARE)

    def action() -> int:
        return engine.prepare_account_reconciliation(
            db,
            access.user.id,
            body.company_id,
            body.period_id,
            body.account_code,
            body.supporting_balance_minor,
            body.explanation,
        ).id

    record_id = run(db, action)
    return record_view(Refs(db), db.get(BalanceSheetReconciliation, record_id))


def review(db: Session, access: AccessContext, record_id: int) -> schemas.BsrReconciliation:
    load_row(db, access, BalanceSheetReconciliation, record_id, REVIEW)
    run(db, lambda: engine.review_account_reconciliation(db, access.user.id, record_id))
    return record_view(Refs(db), db.get(BalanceSheetReconciliation, record_id))


def reject(
    db: Session, access: AccessContext, record_id: int, reason: str
) -> schemas.BsrReconciliation:
    record = load_row(db, access, BalanceSheetReconciliation, record_id, REVIEW)
    if record.status == "prepared" and record.prepared_by_user_id == access.user.id:
        raise ApiError(
            403,
            "segregation_of_duties",
            "A reconciliation cannot be rejected by the user who prepared it.",
        )
    run(db, lambda: engine.reject_account_reconciliation(db, access.user.id, record_id, reason))
    return record_view(Refs(db), db.get(BalanceSheetReconciliation, record_id))
