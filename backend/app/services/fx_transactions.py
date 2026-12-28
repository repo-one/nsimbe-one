"""FX transactions: treasury conversions and same-currency transfers (Day 5).

The treasury engine (`app.engines.treasury.conversions`) owns every rule; this module checks the
caller's permission in the company, runs it under the transaction contract and maps the result to
`schemas/treasury.py`.
"""

from sqlalchemy.orm import Session

from app.engines.treasury import conversions as engine
from app.models import FxTransaction, JournalHeader
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import treasury as schemas
from app.services.documents import (
    fx_direction,
    load_row,
    require_any,
    require_company,
    run,
)
from app.services.errors import ApiError, not_found
from app.services.treasury_common import Refs, journal_totals

SOD_MESSAGE = "The approver must be a different user from the preparer."


def transaction_actions(access: AccessContext, row: FxTransaction) -> list[str]:
    if row.status != "pending_approval":
        return []
    if codes.TREASURY_TRANSACTIONS_APPROVE in access.permissions_for(row.company_id) and (
        row.prepared_by_user_id != access.user.id
    ):
        return ["approve", "reject"]
    return []


def _summary_fields(access: AccessContext, refs: Refs, row: FxTransaction) -> dict:
    return {
        "id": row.id,
        "company_id": row.company_id,
        "transaction_number": row.transaction_number,
        "trade_date": row.trade_date,
        "sell_bank_account": refs.bank(row.sell_bank_account_id),
        "sell_currency": row.sell_currency,
        "sell_amount_minor": row.sell_amount_minor,
        "buy_bank_account": refs.bank(row.buy_bank_account_id),
        "buy_currency": row.buy_currency,
        "buy_amount_minor": row.buy_amount_minor,
        "sell_rate": row.sell_rate,
        "buy_rate": row.buy_rate,
        "realised_fx_minor": row.realised_fx_minor,
        "realised_fx_direction": fx_direction(row.realised_fx_minor),
        "reference": row.reference,
        "status": row.status,
        "journal": refs.journal(row.journal_id),
        "prepared_by": refs.users.need(row.prepared_by_user_id),
        "prepared_at": row.prepared_at,
        "allowed_actions": transaction_actions(access, row),
    }


def detail(db: Session, access: AccessContext, row: FxTransaction) -> schemas.FxTransaction:
    refs = Refs(db)
    planned, functional = engine.fx_transaction_lines(db, row)
    # A posted record shows the lines the ledger holds; otherwise the lines as they will be posted.
    lines = (
        refs.lines_of_journal(row.journal_id) if row.journal_id else refs.lines_from_engine(planned)
    )
    debit, credit = journal_totals(lines)
    journal = db.get(JournalHeader, row.journal_id) if row.journal_id else None
    return schemas.FxTransaction(
        **_summary_fields(access, refs, row),
        functional_currency=functional,
        posted_at=journal.posted_at if journal is not None else None,
        journal_lines=lines,
        total_debit_minor=debit,
        total_credit_minor=credit,
        approved_by=refs.users.ref(row.approved_by_user_id),
        approved_at=row.approved_at,
        rejected_by=refs.users.ref(row.rejected_by_user_id),
        rejected_at=row.rejected_at,
        rejection_reason=row.rejection_reason,
    )


def list_transactions(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    limit: int,
    offset: int,
) -> schemas.FxTransactionPage:
    require_any(access, company_id, codes.FX_READ)
    rows, total = run(
        db,
        lambda: engine.list_fx_transactions(
            db, [company_id], status=status, limit=limit, offset=offset
        ),
    )
    refs = Refs(db)
    return schemas.FxTransactionPage(
        items=[schemas.FxTransactionSummary(**_summary_fields(access, refs, r)) for r in rows],
        total=total,
    )


def get_transaction(
    db: Session, access: AccessContext, transaction_id: int
) -> schemas.FxTransaction:
    return detail(db, access, load_row(db, access, FxTransaction, transaction_id, codes.FX_READ))


def create_transaction(
    db: Session, access: AccessContext, body: schemas.FxTransactionInput
) -> schemas.FxTransaction:
    require_any(access, body.company_id, codes.TREASURY_TRANSACTIONS_PREPARE)
    data = body.model_dump(mode="json")
    row = run(db, lambda: engine.create_fx_transaction(db, access.user.id, data))
    return detail(db, access, row)


def step(
    db: Session,
    access: AccessContext,
    transaction_id: int,
    action: str,
    reason: str | None = None,
) -> schemas.FxTransaction:
    """approve or reject; the preparer is refused as `segregation_of_duties` first."""
    row = db.get(FxTransaction, transaction_id)
    if row is None:
        raise not_found()
    require_company(access, row.company_id)
    if row.status == "pending_approval" and row.prepared_by_user_id == access.user.id:
        raise ApiError(403, "segregation_of_duties", SOD_MESSAGE)
    require_any(access, row.company_id, codes.TREASURY_TRANSACTIONS_APPROVE)
    if action == "approve":
        run(db, lambda: engine.approve_fx_transaction(db, access.user.id, row.id))
    else:
        run(db, lambda: engine.reject_fx_transaction(db, access.user.id, row.id, reason or ""))
    return detail(db, access, row)
