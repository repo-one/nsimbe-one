"""Bank accounts, statement CSV mappings and bank statements (Day 4)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, OptionalId, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import bank as schemas
from app.services import bank as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)

# --- bank accounts --------------------------------------------------------------------------


@router.get(
    "/bank-accounts",
    response_model=schemas.Page[schemas.BankAccountSummary],
    tags=["bank-accounts"],
    summary="List bank accounts",
    description="The bank accounts of one company with the ledger balance in the account's "
    "currency (transaction amounts on its GL account) and the period end of the latest closed "
    "reconciliation. Needs `bank.read` in the company.",
    responses=PROTECTED,
)
def list_bank_accounts(
    company_id: CompanyId,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_accounts(db, access, company_id, limit, offset)


@router.get(
    "/bank-accounts/{account_id}",
    response_model=schemas.BankAccountDetail,
    tags=["bank-accounts"],
    summary="Get a bank account",
    description="The account with its matching rules, CSV mappings, statements and "
    "reconciliations. Needs `bank.read` in the account's company.",
    responses=PROTECTED,
)
def get_bank_account(account_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_account(db, access, account_id)


@router.post(
    "/bank-accounts",
    response_model=schemas.BankAccountDetail,
    status_code=201,
    tags=["bank-accounts"],
    summary="Create a bank account",
    description="Needs `bank.accounts.manage`. Code `BA-{UK|EU|ME}-{CCY}-{NN}` with the company's "
    "prefix and the account currency; the GL account is an active asset account, unique per "
    "company (409 `duplicate_gl_account`); the masked number is synthetic (`SYN-****NNNN`). The "
    "default matching rules (3 days, `FEE,CHARGE`, 6500, 2900) are created with it.",
    responses=WRITE,
)
def create_bank_account(
    body: schemas.BankAccountInput, db: Session = Db, access: AccessContext = Access
):
    return service.create_account(db, access, body)


@router.put(
    "/bank-accounts/{account_id}",
    response_model=schemas.BankAccountDetail,
    tags=["bank-accounts"],
    summary="Update a bank account",
    description="Needs `bank.accounts.manage`. The code is fixed and ignored; the company and "
    "currency cannot change (422 `immutable_field`); the GL account cannot change once the "
    "account has statements (409 `gl_account_locked`).",
    responses=WRITE,
)
def update_bank_account(
    account_id: RowId,
    body: schemas.BankAccountInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_account(db, access, account_id, body)


# --- mappings -------------------------------------------------------------------------------


@router.get(
    "/bank-accounts/{account_id}/mappings",
    response_model=schemas.Page[schemas.StatementMapping],
    tags=["bank-accounts"],
    summary="List the CSV mappings of a bank account",
    description="Needs `bank.read` in the account's company.",
    responses=PROTECTED,
)
def list_mappings(account_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.list_mappings(db, access, account_id)


@router.post(
    "/bank-accounts/{account_id}/mappings",
    response_model=schemas.StatementMapping,
    status_code=201,
    tags=["bank-accounts"],
    summary="Create a CSV mapping",
    description="Needs `bank.accounts.manage`. Columns are header names, or 1-based indexes when "
    "there is no header row; either one signed `col_amount` or both `col_debit` and `col_credit` "
    "(422 `invalid_mapping`); the name is unique per account (409 `duplicate_name`).",
    responses=WRITE,
)
def create_mapping(
    account_id: RowId,
    body: schemas.StatementMappingInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.create_mapping(db, access, account_id, body)


@router.put(
    "/statement-mappings/{mapping_id}",
    response_model=schemas.StatementMapping,
    tags=["bank-accounts"],
    summary="Update a CSV mapping",
    description="Needs `bank.accounts.manage` in the mapping's company.",
    responses=WRITE,
)
def update_mapping(
    mapping_id: RowId,
    body: schemas.StatementMappingInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_mapping(db, access, mapping_id, body)


# --- statements -----------------------------------------------------------------------------


@router.post(
    "/bank-statements/preview",
    response_model=schemas.StatementPreview,
    tags=["bank-statements"],
    summary="Preview a statement import",
    description="Parses the CSV text with the saved mapping and saves nothing: every row with "
    "its parse errors, R0 duplicates and the balance check (opening + non-duplicate rows against "
    "the stated closing balance). Needs `bank.statements.import`. File-level problems (missing "
    "column, empty file, more than 5,000 rows) are 422 errors; a file over 1 MB is 413.",
    responses=WRITE,
)
def preview_statement(
    body: schemas.StatementImportInput, db: Session = Db, access: AccessContext = Access
):
    return service.preview_statement(db, access, body)


@router.post(
    "/bank-statements",
    response_model=schemas.BankStatement,
    status_code=201,
    tags=["bank-statements"],
    summary="Import a bank statement",
    description="Needs `bank.statements.import`. Refused when a row has an error (422 "
    "`statement_has_errors`), when opening + the non-duplicate rows do not equal the stated "
    "closing balance (422 `statement_unbalanced`), for the same file twice (409 "
    "`statement_already_imported`) and for a period that overlaps an earlier statement (409 "
    "`statement_period_overlap`). Duplicate rows (R0) are stored, excluded.",
    responses=WRITE,
)
def import_statement(
    body: schemas.StatementImportInput, db: Session = Db, access: AccessContext = Access
):
    return service.import_statement(db, access, body)


@router.get(
    "/bank-statements",
    response_model=schemas.Page[schemas.BankStatementSummary],
    tags=["bank-statements"],
    summary="List bank statements",
    description="Newest period first. Needs `bank.read` in the company.",
    responses=PROTECTED,
)
def list_statements(
    company_id: CompanyId,
    bank_account_id: OptionalId = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_statements(db, access, company_id, bank_account_id, limit, offset)


@router.get(
    "/bank-statements/{statement_id}",
    response_model=schemas.BankStatement,
    tags=["bank-statements"],
    summary="Get a bank statement",
    description="Every row with its status, duplicate flag, active match rule and exception "
    "type, and the caller's actions. Needs `bank.read`.",
    responses=PROTECTED,
)
def get_statement(statement_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_statement(db, access, statement_id)
