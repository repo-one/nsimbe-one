"""FX revaluation, currency exposure and the realised-FX register (Day 5).

The FX engines (`app.engines.fx`, `app.engines.treasury.exposure`) own every rule. This module
checks the caller's permission in the record's company (404 when the company is not theirs, 403
without the code, 403 `segregation_of_duties` for the preparer), runs the engine under the
transaction contract and maps the result to `schemas/fx.py` (the shapes of `types/treasury.ts`).
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.fx import realised as realised_engine
from app.engines.fx import revaluation as engine
from app.engines.treasury import exposure as exposure_engine
from app.models import (
    CustomerInvoice,
    FinancialPeriod,
    FxRevaluation,
    FxRevaluationLine,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    SupplierCreditNote,
    SupplierInvoice,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import fx as schemas
from app.services.documents import fx_direction, paginate, require_any, require_company, run
from app.services.errors import ApiError, not_found
from app.services.treasury_common import Refs, journal_totals, period_ref

SOD_MESSAGE = "The approver must be a different user from the preparer."


def _linked(
    db: Session,
    customer_invoice_id: int | None,
    supplier_invoice_id: int | None,
    supplier_credit_note_id: int | None,
) -> schemas.LinkedDocument | None:
    if customer_invoice_id is not None:
        number = db.get(CustomerInvoice, customer_invoice_id).invoice_number
        return schemas.LinkedDocument(
            type="customer_invoice", id=customer_invoice_id, number=number
        )
    if supplier_invoice_id is not None:
        number = db.get(SupplierInvoice, supplier_invoice_id).supplier_invoice_number
        return schemas.LinkedDocument(
            type="supplier_invoice", id=supplier_invoice_id, number=number
        )
    if supplier_credit_note_id is not None:
        number = db.get(SupplierCreditNote, supplier_credit_note_id).credit_note_number
        return schemas.LinkedDocument(
            type="supplier_credit_note", id=supplier_credit_note_id, number=number
        )
    return None


def _position_fields(db: Session, refs: Refs, company_id: int, item) -> dict:
    """The `FxPositionItem` fields of an engine `MonetaryItem`."""
    code, name = refs.account_code_name(item.account_id)
    return {
        "item_kind": item.item_kind,
        "account_code": code,
        "account_name": name,
        "currency_code": item.currency_code,
        "bank_account_code": item.bank_account_code,
        "counterparty_type": item.counterparty_type,
        "counterparty_code": item.counterparty_code,
        "counterparty_name": refs.counterparty_name(
            company_id, item.counterparty_type, item.counterparty_code
        ),
        "reference": item.reference,
        "linked_document": _linked(
            db, item.customer_invoice_id, item.supplier_invoice_id, item.supplier_credit_note_id
        ),
        "transaction_balance_minor": item.transaction_balance_minor,
        "carrying_minor": item.carrying_minor,
    }


def position_item(db: Session, refs: Refs, company_id: int, item) -> schemas.FxPositionItem:
    return schemas.FxPositionItem(**_position_fields(db, refs, company_id, item))


def _engine_item(db: Session, refs: Refs, company_id: int, entry) -> schemas.FxRevaluationItem:
    return schemas.FxRevaluationItem(
        **_position_fields(db, refs, company_id, entry.item),
        item_number=entry.item_number,
        closing_rate=entry.closing_rate,
        revalued_minor=entry.revalued_minor,
        unrealised_fx_minor=entry.adjustment_minor,
        item_journal_line_number=entry.item_journal_line_number,
        fx_journal_line_number=entry.fx_journal_line_number,
    )


def _stored_item(
    db: Session, refs: Refs, company_id: int, row: FxRevaluationLine
) -> schemas.FxRevaluationItem:
    code, name = refs.account_code_name(row.account_id)
    return schemas.FxRevaluationItem(
        item_kind=row.item_kind,
        account_code=code,
        account_name=name,
        currency_code=row.currency_code,
        bank_account_code=refs.bank_row(row.bank_account_id).code if row.bank_account_id else None,
        counterparty_type=row.counterparty_type,
        counterparty_code=row.counterparty_code,
        counterparty_name=refs.counterparty_name(
            company_id, row.counterparty_type, row.counterparty_code
        ),
        reference=row.reference,
        linked_document=_linked(
            db, row.customer_invoice_id, row.supplier_invoice_id, row.supplier_credit_note_id
        ),
        transaction_balance_minor=row.transaction_balance_minor,
        carrying_minor=row.carrying_minor,
        item_number=row.item_number,
        closing_rate=row.closing_rate,
        revalued_minor=row.revalued_minor,
        unrealised_fx_minor=row.adjustment_minor,
        item_journal_line_number=row.item_journal_line_number,
        fx_journal_line_number=row.fx_journal_line_number,
    )


# --- preview and prepare --------------------------------------------------------------------


def preview(
    db: Session, access: AccessContext, body: schemas.RevaluationInput
) -> schemas.RevaluationPreview:
    require_any(access, body.company_id, codes.FX_REVALUATIONS_PREPARE)
    result = run(db, lambda: engine.preview_fx_revaluation(db, body.company_id, body.period_id))
    refs = Refs(db)
    period = db.get(FinancialPeriod, result.period_id)
    lines = refs.lines_from_engine(result.lines)
    debit, credit = journal_totals(lines)
    return schemas.RevaluationPreview(
        company_id=result.company_id,
        period=period_ref(period),
        revaluation_date=result.revaluation_date,
        functional_currency=result.functional_currency,
        items=[_engine_item(db, refs, body.company_id, entry) for entry in result.items],
        items_count=result.items_revalued,
        total_gain_minor=result.total_gain_minor,
        total_loss_minor=result.total_loss_minor,
        net_unrealised_minor=result.net_unrealised_minor,
        journal_lines=lines,
        total_debit_minor=debit,
        total_credit_minor=credit,
        anomalies=[anomaly.message for anomaly in result.anomalies],
    )


def prepare(
    db: Session, access: AccessContext, body: schemas.RevaluationInput
) -> schemas.Revaluation:
    require_any(access, body.company_id, codes.FX_REVALUATIONS_PREPARE)
    row = run(
        db,
        lambda: engine.prepare_fx_revaluation(db, access.user.id, body.company_id, body.period_id),
    )
    return detail(db, access, row)


# --- views ----------------------------------------------------------------------------------


def revaluation_actions(access: AccessContext, row: FxRevaluation) -> list[str]:
    if row.status != "proposed":
        return []
    if codes.FX_REVALUATIONS_APPROVE in access.permissions_for(row.company_id) and (
        row.prepared_by_user_id != access.user.id
    ):
        return ["approve", "reject"]
    return []


def _summary_fields(db: Session, access: AccessContext, refs: Refs, row: FxRevaluation) -> dict:
    journal = db.get(JournalHeader, row.journal_id)
    return {
        "id": row.id,
        "company_id": row.company_id,
        "revaluation_number": row.revaluation_number,
        "period": period_ref(db.get(FinancialPeriod, row.period_id)),
        "revaluation_date": row.revaluation_date,
        "status": row.status,
        "functional_currency": refs.company(row.company_id).functional_currency_code,
        "items_count": row.items_count,
        "total_gain_minor": row.total_gain_minor,
        "total_loss_minor": row.total_loss_minor,
        "net_unrealised_minor": row.net_unrealised_minor,
        "journal": schemas.JournalLink(id=journal.id, journal_number=journal.journal_number),
        "journal_status": journal.status,
        "prepared_by": refs.users.need(row.prepared_by_user_id),
        "prepared_at": row.prepared_at,
        "allowed_actions": revaluation_actions(access, row),
    }


def detail(db: Session, access: AccessContext, row: FxRevaluation) -> schemas.Revaluation:
    refs = Refs(db)
    journal = db.get(JournalHeader, row.journal_id)
    lines = refs.lines_of_journal(row.journal_id)
    debit, credit = journal_totals(lines)
    items = [
        _stored_item(db, refs, row.company_id, line)
        for line in db.scalars(
            select(FxRevaluationLine)
            .where(FxRevaluationLine.revaluation_id == row.id)
            .order_by(FxRevaluationLine.item_number)
        )
    ]
    return schemas.Revaluation(
        **_summary_fields(db, access, refs, row),
        items=items,
        journal_lines=lines,
        total_debit_minor=debit,
        total_credit_minor=credit,
        approved_by=refs.users.ref(row.approved_by_user_id),
        approved_at=row.approved_at,
        posted_at=journal.posted_at if row.status == "posted" else None,
        rejected_by=refs.users.ref(row.rejected_by_user_id),
        rejected_at=row.rejected_at,
        rejection_reason=row.rejection_reason,
    )


def list_revaluations(
    db: Session,
    access: AccessContext,
    company_id: int,
    status: str | None,
    limit: int,
    offset: int,
) -> schemas.RevaluationPage:
    require_any(access, company_id, codes.FX_READ)
    stmt = select(FxRevaluation).where(FxRevaluation.company_id == company_id)
    if status is not None:
        stmt = stmt.where(FxRevaluation.status == status)
    rows, total = paginate(
        db, stmt, [FxRevaluation.revaluation_date.desc(), FxRevaluation.id.desc()], limit, offset
    )
    refs = Refs(db)
    return schemas.RevaluationPage(
        items=[
            schemas.RevaluationSummary(**_summary_fields(db, access, refs, row)) for row in rows
        ],
        total=total,
    )


def get_revaluation(db: Session, access: AccessContext, revaluation_id: int) -> schemas.Revaluation:
    row = db.get(FxRevaluation, revaluation_id)
    if row is None:
        raise not_found()
    require_any(access, row.company_id, codes.FX_READ)
    return detail(db, access, row)


def step(
    db: Session,
    access: AccessContext,
    revaluation_id: int,
    action: str,
    reason: str | None = None,
) -> schemas.Revaluation:
    """approve or reject. The preparer is refused as `segregation_of_duties` before the permission
    check; anyone else needs `fx.revaluations.approve` in the company."""
    row = db.get(FxRevaluation, revaluation_id)
    if row is None:
        raise not_found()
    require_company(access, row.company_id)
    if row.status == "proposed" and row.prepared_by_user_id == access.user.id:
        raise ApiError(403, "segregation_of_duties", SOD_MESSAGE)
    require_any(access, row.company_id, codes.FX_REVALUATIONS_APPROVE)
    if action == "approve":
        run(db, lambda: engine.approve_fx_revaluation(db, access.user.id, row.id))
    else:
        run(db, lambda: engine.reject_fx_revaluation(db, access.user.id, row.id, reason or ""))
    return detail(db, access, row)


# --- exposure -------------------------------------------------------------------------------


def exposure(
    db: Session, access: AccessContext, company_id: int, as_at: date
) -> schemas.FxExposure:
    require_any(access, company_id, codes.FX_READ)
    report = run(db, lambda: exposure_engine.currency_exposure(db, company_id, as_at))
    refs = Refs(db)
    return schemas.FxExposure(
        company_id=report.company_id,
        as_at=report.as_at,
        functional_currency=report.functional_currency,
        currencies=[
            schemas.CurrencyExposure(
                currency_code=c.currency_code,
                monetary_assets_minor=c.monetary_assets_minor,
                monetary_liabilities_minor=c.monetary_liabilities_minor,
                net_exposure_minor=c.net_exposure_minor,
                carrying_minor=c.carrying_minor,
                as_at_rate=c.as_at_rate,
                valued_minor=c.valued_minor,
                missing_rate_message=c.missing_rate_message,
            )
            for c in report.currencies
        ],
        items=[position_item(db, refs, company_id, item) for item in report.items],
        contracts=[
            schemas.ContractExposure(
                contract_id=c.contract_id,
                contract_number=c.contract_number,
                title=c.title,
                customer_name=c.customer_name,
                currency_code=c.currency_code,
                contract_value_minor=c.contract_value_minor,
                unbilled_minor=c.unbilled_minor,
                signing_rate=c.signing_rate,
                as_at_rate=c.as_at_rate,
                unbilled_at_signing_rate_minor=c.unbilled_at_signing_rate_minor,
                unbilled_at_as_at_rate_minor=c.unbilled_at_as_at_rate_minor,
                movement_since_signing_minor=c.movement_since_signing_minor,
                missing_rate_message=c.missing_rate_message,
                label=c.label,
            )
            for c in report.contracts
        ],
        anomalies=report.anomaly_messages,
    )


# --- realised FX register -------------------------------------------------------------------


def _line_number(db: Session, ledger_entry_id: int) -> int:
    return db.scalar(
        select(JournalLine.line_number)
        .join(LedgerEntry, LedgerEntry.journal_line_id == JournalLine.id)
        .where(LedgerEntry.id == ledger_entry_id)
    )


def realised_register(
    db: Session, access: AccessContext, company_id: int, date_from: date, date_to: date
) -> schemas.RealisedFxRegister:
    require_any(access, company_id, codes.FX_READ)
    register = run(
        db, lambda: realised_engine.realised_fx_register(db, company_id, date_from, date_to)
    )
    rows = []
    for row in register.rows:
        is_transaction = row.settlement_type == "fx_transaction"
        rows.append(
            schemas.RealisedFxRow(
                journal=schemas.RegisterJournal(
                    id=row.journal_id, journal_number=row.journal_number
                ),
                journal_line_number=_line_number(db, row.ledger_entry_id),
                gl_date=row.gl_date,
                settlement_kind=row.settlement_type,
                settlement_id=row.settlement_id,
                settlement_number=row.settlement_number
                or row.source_reference
                or row.journal_number
                or "",
                document_number=None
                if is_transaction or not row.document_numbers
                else ", ".join(row.document_numbers),
                counterparty_code=row.counterparty_code,
                currency_code=row.currency_code or register.functional_currency,
                transaction_amount_minor=row.transaction_amount_minor or 0,
                carrying_cleared_minor=row.carrying_cleared_minor or 0,
                functional_settled_minor=row.functional_settled_minor or 0,
                realised_fx_minor=row.realised_fx_minor,
                direction=fx_direction(row.realised_fx_minor),
                traced=row.traced,
            )
        )
    return schemas.RealisedFxRegister(
        company_id=register.company_id,
        date_from=register.date_from,
        date_to=register.date_to,
        functional_currency=register.functional_currency,
        rows=rows,
        register_total_minor=register.total_minor,
        ledger_7100_movement_minor=register.ledger_movement_minor,
        agrees=register.difference_minor == 0,
    )
