"""Suspense register: items opened by posted suspense adjustments, and their clearance."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.banking import suspense as suspense_engine
from app.models import BankTransaction, ReconciliationSession, SuspenseItem
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import bank as schemas
from app.services.bank_common import Refs
from app.services.documents import load_row, paginate, require_any, run
from app.services.errors import ApiError
from app.services.settings import get_demo_date

PREPARE = codes.BANK_RECONCILIATIONS_PREPARE
APPROVE = codes.BANK_RECONCILIATIONS_APPROVE


def item_actions(access: AccessContext, item: SuspenseItem) -> list[str]:
    held = access.permissions_for(item.company_id)
    if item.status == "open" and PREPARE in held:
        return ["prepare_clearance"]
    if (
        item.status == "pending_clearance"
        and APPROVE in held
        and item.clearance_prepared_by_user_id != access.user.id
    ):
        return ["approve_clearance", "reject_clearance"]
    return []


def item_view(
    db: Session, access: AccessContext, refs: Refs, item: SuspenseItem
) -> schemas.SuspenseItem:
    txn = db.get(BankTransaction, item.bank_transaction_id)
    rec = db.get(ReconciliationSession, item.session_id) if item.session_id else None
    clearance = None
    if item.clearing_account_id is not None:
        clearance = schemas.SuspenseClearance(
            account=refs.gl(item.clearing_account_id),
            counterparty_type=item.clearing_counterparty_type,
            counterparty_code=item.clearing_counterparty_code,
            gl_date=item.clearing_gl_date,
            reason=item.clearing_reason or "",
            prepared_by=refs.users.need(item.clearance_prepared_by_user_id),
            prepared_at=item.clearance_prepared_at,
            approved_by=refs.users.ref(item.clearance_approved_by_user_id),
            approved_at=item.clearance_approved_at,
            journal=refs.journal(item.clearing_journal_id),
        )
    return schemas.SuspenseItem(
        id=item.id,
        company_id=item.company_id,
        bank_account=refs.bank(item.bank_account_id),
        bank_transaction=schemas.SuspenseBankTransaction(
            id=txn.id, bank_txn_id=txn.bank_txn_id, txn_date=txn.txn_date, reference=txn.reference
        ),
        session=schemas.SuspenseSession(id=rec.id, session_number=rec.session_number)
        if rec
        else None,
        amount_minor=item.amount_minor,
        currency_code=item.currency_code,
        opened_on=item.opened_on,
        age_days=max(0, (get_demo_date(db) - item.opened_on).days),
        status=item.status,
        journal=refs.journal(item.journal_id),
        clearance=clearance,
        allowed_actions=item_actions(access, item),
    )


def list_items(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    limit: int,
    offset: int,
) -> schemas.Page[schemas.SuspenseItem]:
    require_any(access, company_id, codes.BANK_READ)
    stmt = select(SuspenseItem).where(SuspenseItem.company_id == company_id)
    if status is not None:
        stmt = stmt.where(SuspenseItem.status == status)
    rows, total = paginate(db, stmt, [SuspenseItem.opened_on, SuspenseItem.id], limit, offset)
    refs = Refs(db)
    return schemas.Page(items=[item_view(db, access, refs, r) for r in rows], total=total)


def get_item(db: Session, access: AccessContext, item_id: int) -> schemas.SuspenseItem:
    item = load_row(db, access, SuspenseItem, item_id, codes.BANK_READ)
    return item_view(db, access, Refs(db), item)


def _reload(db: Session, access: AccessContext, item_id: int) -> schemas.SuspenseItem:
    return item_view(db, access, Refs(db), db.get(SuspenseItem, item_id))


def prepare_clearance(
    db: Session, access: AccessContext, item_id: int, body: schemas.ClearanceInput
) -> schemas.SuspenseItem:
    load_row(db, access, SuspenseItem, item_id, PREPARE)
    data = body.model_dump()
    run(db, lambda: suspense_engine.prepare_clearance(db, access.user.id, item_id, data))
    return _reload(db, access, item_id)


def approve_clearance(db: Session, access: AccessContext, item_id: int) -> schemas.SuspenseItem:
    load_row(db, access, SuspenseItem, item_id, APPROVE)
    run(db, lambda: suspense_engine.approve_clearance(db, access.user.id, item_id))
    return _reload(db, access, item_id)


def reject_clearance(
    db: Session, access: AccessContext, item_id: int, reason: str
) -> schemas.SuspenseItem:
    item = load_row(db, access, SuspenseItem, item_id, APPROVE)
    if item.status == "pending_clearance" and item.clearance_prepared_by_user_id == access.user.id:
        raise ApiError(
            403,
            "segregation_of_duties",
            "A clearance cannot be rejected by the user who prepared it.",
        )
    run(db, lambda: suspense_engine.reject_clearance(db, access.user.id, item_id, reason))
    return _reload(db, access, item_id)
