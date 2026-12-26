"""Bank accounts, CSV mappings and bank statements (Day 4).

The banking engines (`app.engines.banking`) own every rule; this module checks the caller's
permission in the record's company (404 when the company is not theirs, 403 without the code),
runs the engine inside the transaction contract (`run`: commit, or roll back on any error) and maps
the result to the response schemas of `types/bank.ts`.
"""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.banking import accounts as account_engine
from app.engines.banking import statements as statement_engine
from app.engines.banking.sessions import reconciliation_rows
from app.engines.ledger.queries import account_balance
from app.models import (
    BankAccount,
    BankStatement,
    BankTransaction,
    ReconciliationSession,
    StatementImportMapping,
)
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import bank as schemas
from app.services import reconciliations
from app.services.bank_common import MAX_DATE, Refs, reconciliation_of_statement, rules_of
from app.services.documents import holds, load_row, paginate, require_any, run
from app.services.errors import not_found

# --- bank accounts --------------------------------------------------------------------------


def _account_actions(access: AccessContext, row: BankAccount) -> list[str]:
    if holds(access, row.company_id, codes.BANK_ACCOUNTS_MANAGE):
        return ["edit", "manage_mappings"]
    return []


def _last_reconciled(db: Session, bank_account_id: int):
    return db.scalar(
        select(func.max(ReconciliationSession.period_end)).where(
            ReconciliationSession.bank_account_id == bank_account_id,
            ReconciliationSession.status == "closed",
        )
    )


def account_summary(
    db: Session, access: AccessContext, refs: Refs, row: BankAccount
) -> schemas.BankAccountSummary:
    gl = refs.gl(row.gl_account_id)
    return schemas.BankAccountSummary(
        id=row.id,
        company_id=row.company_id,
        code=row.code,
        name=row.name,
        bank_name=row.bank_name,
        masked_account_number=row.masked_account_number,
        currency_code=row.currency_code,
        purpose=row.purpose,
        gl_account=gl,
        is_active=row.is_active,
        opened_on=row.opened_on,
        ledger_balance_minor=account_balance(
            db, row.company_id, gl.code, MAX_DATE, transaction_currency=row.currency_code
        ),
        last_reconciled_period_end=_last_reconciled(db, row.id),
        allowed_actions=_account_actions(access, row),
    )


def mapping_view(row: StatementImportMapping) -> schemas.StatementMapping:
    return schemas.StatementMapping(
        id=row.id,
        bank_account_id=row.bank_account_id,
        name=row.name,
        has_header=row.has_header,
        delimiter=row.delimiter,
        date_format=row.date_format,
        col_bank_txn_id=row.col_bank_txn_id,
        col_date=row.col_date,
        col_reference=row.col_reference,
        col_amount=row.col_amount,
        col_debit=row.col_debit,
        col_credit=row.col_credit,
    )


def _mappings(db: Session, bank_account_id: int) -> list[StatementImportMapping]:
    return list(
        db.scalars(
            select(StatementImportMapping)
            .where(StatementImportMapping.bank_account_id == bank_account_id)
            .order_by(StatementImportMapping.id)
        )
    )


def account_detail(
    db: Session, access: AccessContext, row: BankAccount
) -> schemas.BankAccountDetail:
    refs = Refs(db)
    statements = db.scalars(
        select(BankStatement)
        .where(BankStatement.bank_account_id == row.id)
        .order_by(BankStatement.period_end.desc(), BankStatement.id.desc())
    )
    sessions = db.scalars(
        select(ReconciliationSession)
        .where(ReconciliationSession.bank_account_id == row.id)
        .order_by(ReconciliationSession.id.desc())
    )
    return schemas.BankAccountDetail(
        **account_summary(db, access, refs, row).model_dump(),
        rules=rules_of(db, refs, row.id),
        mappings=[mapping_view(m) for m in _mappings(db, row.id)],
        statements=[statement_summary(db, refs, s) for s in statements],
        reconciliations=[reconciliations.summary(db, refs, s) for s in sessions],
    )


def list_accounts(
    db: Session, access: AccessContext, company_id: int, limit: int, offset: int
) -> schemas.Page[schemas.BankAccountSummary]:
    require_any(access, company_id, codes.BANK_READ)
    rows, total = paginate(
        db,
        select(BankAccount).where(BankAccount.company_id == company_id),
        [BankAccount.code],
        limit,
        offset,
    )
    refs = Refs(db)
    return schemas.Page(items=[account_summary(db, access, refs, r) for r in rows], total=total)


def get_account(db: Session, access: AccessContext, account_id: int) -> schemas.BankAccountDetail:
    row = load_row(db, access, BankAccount, account_id, codes.BANK_READ)
    return account_detail(db, access, row)


def create_account(
    db: Session, access: AccessContext, body: schemas.BankAccountInput
) -> schemas.BankAccountDetail:
    require_any(access, body.company_id, codes.BANK_ACCOUNTS_MANAGE)
    data = body.model_dump()

    def action() -> int:
        return account_engine.create_bank_account(db, access.user.id, data).id

    account_id = run(db, action)
    return account_detail(db, access, db.get(BankAccount, account_id))


def update_account(
    db: Session, access: AccessContext, account_id: int, body: schemas.BankAccountInput
) -> schemas.BankAccountDetail:
    row = load_row(db, access, BankAccount, account_id, codes.BANK_ACCOUNTS_MANAGE)
    data = body.model_dump()
    data.pop("code")  # the code is fixed once created and ignored here

    run(db, lambda: account_engine.update_bank_account(db, access.user.id, row.id, data))
    return account_detail(db, access, db.get(BankAccount, account_id))


# --- mappings -------------------------------------------------------------------------------


def list_mappings(
    db: Session, access: AccessContext, account_id: int
) -> schemas.Page[schemas.StatementMapping]:
    load_row(db, access, BankAccount, account_id, codes.BANK_READ)
    rows = _mappings(db, account_id)
    return schemas.Page(items=[mapping_view(m) for m in rows], total=len(rows))


def create_mapping(
    db: Session, access: AccessContext, account_id: int, body: schemas.StatementMappingInput
) -> schemas.StatementMapping:
    load_row(db, access, BankAccount, account_id, codes.BANK_ACCOUNTS_MANAGE)
    data = body.model_dump()
    mapping_id = run(
        db, lambda: account_engine.create_mapping(db, access.user.id, account_id, data).id
    )
    return mapping_view(db.get(StatementImportMapping, mapping_id))


def update_mapping(
    db: Session, access: AccessContext, mapping_id: int, body: schemas.StatementMappingInput
) -> schemas.StatementMapping:
    mapping = db.get(StatementImportMapping, mapping_id)
    if mapping is None:
        raise not_found()
    load_row(db, access, BankAccount, mapping.bank_account_id, codes.BANK_ACCOUNTS_MANAGE)
    data = body.model_dump()
    run(db, lambda: account_engine.update_mapping(db, access.user.id, mapping_id, data))
    return mapping_view(db.get(StatementImportMapping, mapping_id))


# --- statements -----------------------------------------------------------------------------


def statement_summary(db: Session, refs: Refs, row: BankStatement) -> schemas.BankStatementSummary:
    rec = reconciliation_of_statement(db, row.id)
    bank = refs.bank(row.bank_account_id)
    return schemas.BankStatementSummary(
        id=row.id,
        company_id=row.company_id,
        bank_account=bank,
        statement_reference=row.statement_reference,
        period_start=row.period_start,
        period_end=row.period_end,
        opening_balance_minor=row.opening_balance_minor,
        closing_balance_minor=row.closing_balance_minor,
        currency_code=bank.currency_code,
        file_name=row.file_name,
        rows_imported=row.rows_imported,
        duplicates_excluded=row.duplicates_excluded,
        imported_by=refs.users.need(row.imported_by_user_id),
        imported_at=row.imported_at,
        reconciliation=schemas.ReconciliationLink(
            id=rec.id, session_number=rec.session_number, status=rec.status
        )
        if rec
        else None,
    )


def statement_detail(
    db: Session, access: AccessContext, row: BankStatement
) -> schemas.BankStatement:
    refs = Refs(db)
    summary = statement_summary(db, refs, row)
    rec = reconciliation_of_statement(db, row.id)
    if rec is not None:
        states = reconciliation_rows(db, rec)
    else:
        states = [
            {
                "id": t.id,
                "row_number": t.row_number,
                "bank_txn_id": t.bank_txn_id,
                "txn_date": t.txn_date,
                "reference": t.reference,
                "amount_minor": t.amount_minor,
                "status": t.status,
                "duplicate_of_id": t.duplicate_of_id,
                "match_rule": None,
                "exception_type": None,
                "exception_status": None,
            }
            for t in db.scalars(
                select(BankTransaction)
                .where(BankTransaction.statement_id == row.id)
                .order_by(BankTransaction.row_number)
            )
        ]
    rows = [
        schemas.BankTransactionRow(
            id=s["id"],
            row_number=s["row_number"],
            bank_txn_id=s["bank_txn_id"],
            txn_date=s["txn_date"],
            reference=s["reference"],
            amount_minor=s["amount_minor"],
            status=s["status"],
            duplicate_of_id=s["duplicate_of_id"],
            match_rule=s["match_rule"],
            exception_type=s["exception_type"]
            if s["exception_status"] in ("open", "excluded")
            else None,
        )
        for s in states
    ]
    startable = (
        rec is None
        and holds(access, row.company_id, codes.BANK_RECONCILIATIONS_PREPARE)
        and refs.bank_row(row.bank_account_id).is_active
    )
    return schemas.BankStatement(
        **summary.model_dump(),
        rows=rows,
        allowed_actions=["start_reconciliation"] if startable else [],
    )


def list_statements(
    db: Session,
    access: AccessContext,
    company_id: int,
    bank_account_id: int | None,
    limit: int,
    offset: int,
) -> schemas.Page[schemas.BankStatementSummary]:
    require_any(access, company_id, codes.BANK_READ)
    stmt = select(BankStatement).where(BankStatement.company_id == company_id)
    if bank_account_id is not None:
        stmt = stmt.where(BankStatement.bank_account_id == bank_account_id)
    rows, total = paginate(
        db, stmt, [BankStatement.period_end.desc(), BankStatement.id.desc()], limit, offset
    )
    refs = Refs(db)
    return schemas.Page(items=[statement_summary(db, refs, r) for r in rows], total=total)


def get_statement(db: Session, access: AccessContext, statement_id: int) -> schemas.BankStatement:
    row = load_row(db, access, BankStatement, statement_id, codes.BANK_READ)
    return statement_detail(db, access, row)


def _import_data(db: Session, access: AccessContext, body: schemas.StatementImportInput) -> dict:
    account = db.get(BankAccount, body.bank_account_id)
    if account is None:
        raise not_found()
    require_any(access, account.company_id, codes.BANK_STATEMENTS_IMPORT)
    return body.model_dump()


def preview_statement(
    db: Session, access: AccessContext, body: schemas.StatementImportInput
) -> schemas.StatementPreview:
    data = _import_data(db, access, body)
    preview = run(db, lambda: statement_engine.preview_bank_statement(db, access.user.id, data))
    balance: dict[str, Any] = preview.balance
    rows = []
    for parsed in preview.rows:
        duplicate = preview.duplicates.get(parsed.row_number)
        rows.append(
            schemas.StatementPreviewRow(
                row_number=parsed.row_number,
                bank_txn_id=parsed.bank_txn_id,
                txn_date=parsed.txn_date,
                reference=parsed.reference,
                amount_minor=parsed.amount_minor,
                is_duplicate=duplicate is not None,
                duplicate_of_row_number=duplicate.of_row_number if duplicate else None,
                errors=[error.message for error in parsed.errors],
            )
        )
    return schemas.StatementPreview(
        currency_code=preview.currency_code,
        row_count=len(rows),
        duplicate_count=len(preview.duplicates),
        error_count=sum(1 for row in rows if row.errors),
        rows=rows,
        balance_check=schemas.BalanceCheck(
            opening_balance_minor=balance["opening_balance_minor"],
            closing_balance_minor=balance["closing_balance_minor"],
            rows_counted=balance["rows_counted"],
            rows_net_minor=balance["rows_total_minor"],
            computed_closing_minor=balance["computed_closing_minor"],
            difference_minor=balance["difference_minor"],
            agrees=balance["agrees"],
        ),
        already_imported=any(b["code"] == "statement_already_imported" for b in preview.blocking),
    )


def import_statement(
    db: Session, access: AccessContext, body: schemas.StatementImportInput
) -> schemas.BankStatement:
    data = _import_data(db, access, body)
    statement_id = run(
        db, lambda: statement_engine.import_bank_statement(db, access.user.id, data).id
    )
    return statement_detail(db, access, db.get(BankStatement, statement_id))
