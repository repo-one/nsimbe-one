"""Intercompany funding records (Day 5).

A record involves two companies. Reading needs `fx.read` in either; preparing needs
`treasury.intercompany.prepare` in the lender's company; approving or rejecting needs
`treasury.intercompany.approve` in BOTH companies (and a different user from the preparer).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.treasury import intercompany as engine
from app.models import BankAccount, Company, IntercompanyTransaction, JournalHeader
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import treasury as schemas
from app.services.documents import require_any, run
from app.services.errors import ApiError, forbidden, not_found
from app.services.treasury_common import Refs, journal_totals, require_any_company

SOD_MESSAGE = "The approver must be a different user from the preparer."


def _holds_both(access: AccessContext, record: IntercompanyTransaction) -> bool:
    return all(
        codes.TREASURY_INTERCOMPANY_APPROVE in access.permissions_for(company_id)
        for company_id in engine.companies_needing_approval(record)
    )


def record_actions(access: AccessContext, record: IntercompanyTransaction) -> list[str]:
    if record.status != "pending_approval":
        return []
    if record.prepared_by_user_id != access.user.id and _holds_both(access, record):
        return ["approve", "reject"]
    return []


def _side(
    refs: Refs, plan: engine.IntercompanyJournalPlan, bank_id: int, journal_id: int | None
) -> schemas.IntercompanySide:
    return schemas.IntercompanySide(
        company=refs.company_ref(plan.company_id),
        functional_currency=plan.functional_currency,
        bank_account=refs.bank(bank_id),
        functional_amount_minor=plan.functional_amount_minor,
        rate=plan.rate,
        journal=refs.journal(journal_id),
    )


def _summary_fields(access: AccessContext, refs: Refs, row: engine.IntercompanyRow) -> dict:
    record = row.record
    agreement = row.agreement
    return {
        "id": record.id,
        "ic_number": record.ic_number,
        "transaction_date": record.transaction_date,
        "currency_code": record.currency_code,
        "amount_minor": record.amount_minor,
        "description": record.description,
        "status": record.status,
        "from_side": _side(refs, row.lender, record.from_bank_account_id, record.from_journal_id),
        "to_side": _side(refs, row.borrower, record.to_bank_account_id, record.to_journal_id),
        "agreement": schemas.IntercompanyAgreement(
            receivable_1300_minor=agreement.receivable_1300_minor,
            payable_2300_minor=agreement.payable_2300_minor,
            difference_minor=agreement.difference_minor,
            agrees=agreement.agrees,
        )
        if agreement is not None
        else None,
        "prepared_by": refs.users.need(record.prepared_by_user_id),
        "prepared_at": record.prepared_at,
        "allowed_actions": record_actions(access, record),
    }


def _journal_block(
    db: Session, refs: Refs, plan: engine.IntercompanyJournalPlan
) -> schemas.IntercompanyJournalLines:
    # Posted: the lines the ledger holds. Otherwise the lines as they will be posted.
    lines = (
        refs.lines_of_journal(plan.journal_id)
        if plan.journal_id
        else refs.lines_from_engine(plan.lines)
    )
    debit, credit = journal_totals(lines)
    return schemas.IntercompanyJournalLines(
        company=refs.company_ref(plan.company_id),
        functional_currency=plan.functional_currency,
        lines=lines,
        total_debit_minor=debit,
        total_credit_minor=credit,
    )


def detail(
    db: Session, access: AccessContext, record: IntercompanyTransaction
) -> schemas.IntercompanyTransaction:
    refs = Refs(db)
    row = engine.intercompany_row(db, record)
    journal = db.get(JournalHeader, record.from_journal_id) if record.from_journal_id else None
    return schemas.IntercompanyTransaction(
        **_summary_fields(access, refs, row),
        journals=[_journal_block(db, refs, row.lender), _journal_block(db, refs, row.borrower)],
        posted_at=journal.posted_at if journal is not None else None,
        approved_by=refs.users.ref(record.approved_by_user_id),
        approved_at=record.approved_at,
        rejected_by=refs.users.ref(record.rejected_by_user_id),
        rejected_at=record.rejected_at,
        rejection_reason=record.rejection_reason,
    )


def list_records(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    limit: int,
    offset: int,
) -> schemas.IntercompanyPage:
    require_any(access, company_id, codes.FX_READ)
    rows, total = run(
        db,
        lambda: engine.intercompany_register(
            db, company_id, status=status, limit=limit, offset=offset
        ),
    )
    refs = Refs(db)
    return schemas.IntercompanyPage(
        items=[schemas.IntercompanySummary(**_summary_fields(access, refs, r)) for r in rows],
        total=total,
    )


def _load(db: Session, access: AccessContext, record_id: int, *permission: str):
    record = db.get(IntercompanyTransaction, record_id)
    if record is None:
        raise not_found()
    require_any_company(access, engine.companies_needing_approval(record), *permission)
    return record


def get_record(
    db: Session, access: AccessContext, record_id: int
) -> schemas.IntercompanyTransaction:
    return detail(db, access, _load(db, access, record_id, codes.FX_READ))


def create_record(
    db: Session, access: AccessContext, body: schemas.IntercompanyInput
) -> schemas.IntercompanyTransaction:
    require_any(access, body.from_company_id, codes.TREASURY_INTERCOMPANY_PREPARE)
    data = body.model_dump(mode="json")
    record = run(db, lambda: engine.create_intercompany(db, access.user.id, data))
    return detail(db, access, record)


def counterparty_accounts(
    db: Session, access: AccessContext, company_id: int
) -> schemas.CounterpartyAccountList:
    """The active bank accounts of `company_id` a lender may pay into. The caller needs
    `treasury.intercompany.prepare` in some company (the borrower need not be theirs)."""
    if codes.TREASURY_INTERCOMPANY_PREPARE not in access.permissions:
        raise forbidden()
    if db.get(Company, company_id) is None:
        raise not_found()
    banks = db.scalars(
        select(BankAccount)
        .where(BankAccount.company_id == company_id, BankAccount.is_active.is_(True))
        .order_by(BankAccount.code)
    )
    return schemas.CounterpartyAccountList(
        items=[
            schemas.CounterpartyAccount(
                id=b.id, code=b.code, name=b.name, currency_code=b.currency_code
            )
            for b in banks
        ]
    )


def step(
    db: Session,
    access: AccessContext,
    record_id: int,
    action: str,
    reason: str | None = None,
) -> schemas.IntercompanyTransaction:
    """approve or reject: the preparer is refused as `segregation_of_duties`; everyone else needs
    `treasury.intercompany.approve` in BOTH companies."""
    record = db.get(IntercompanyTransaction, record_id)
    if record is None:
        raise not_found()
    companies = engine.companies_needing_approval(record)
    if not any(access.can_access(c) for c in companies):
        raise not_found()
    if record.status == "pending_approval" and record.prepared_by_user_id == access.user.id:
        raise ApiError(403, "segregation_of_duties", SOD_MESSAGE)
    if not _holds_both(access, record):
        raise forbidden()
    if action == "approve":
        run(db, lambda: engine.approve_intercompany(db, access.user.id, record.id))
    else:
        run(db, lambda: engine.reject_intercompany(db, access.user.id, record.id, reason or ""))
    return detail(db, access, record)
