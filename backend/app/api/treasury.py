"""Contracts, FX transactions, intercompany, cash position, liquidity and settlement bank
accounts (Day 5)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, RequiredDate, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import fx as fx_schemas
from app.schemas import treasury as schemas
from app.schemas.gl import MAX_ID
from app.services import cash as cash_service
from app.services import contracts as contract_service
from app.services import fx_transactions as transaction_service
from app.services import intercompany as intercompany_service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
RecordStatusQuery = Annotated[Literal["pending_approval", "posted", "rejected"] | None, Query()]
OptionalCompanyId = Annotated[int | None, Query(ge=1, le=MAX_ID)]
Weeks = Annotated[int, Query(ge=1, le=26, description="Weeks to forecast (1-26, default 13).")]
CurrencyList = Annotated[
    list[str] | None,
    Query(description="Document currency (3 capital letters); repeat for several (a union)."),
]

# --- contracts ------------------------------------------------------------------------------


@router.get(
    "/contracts",
    response_model=schemas.ContractPage,
    tags=["contracts"],
    summary="List customer contracts",
    description="Contracts of one company, newest signed first, with milestone counts. Needs "
    "`contracts.read`.",
    responses=PROTECTED,
)
def list_contracts(
    company_id: CompanyId,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return contract_service.list_contracts(db, access, company_id, limit, offset)


@router.post(
    "/contracts",
    response_model=schemas.Contract,
    status_code=201,
    tags=["contracts"],
    summary="Register a customer contract",
    description="Needs `contracts.manage`. Number `CT-{UK|EU|ME}-YYYY-NNN` with the company's "
    "prefix; milestone amounts add to the value and shares to 100.00 (422). The signing rate is "
    "looked up for the signed date and stored (422 `rate_not_found`); nothing is posted.",
    responses=WRITE,
)
def create_contract(body: schemas.ContractInput, db: Session = Db, access=Access):
    return contract_service.create_contract(db, access, body)


@router.get(
    "/contracts/{contract_id}",
    response_model=schemas.Contract,
    tags=["contracts"],
    summary="Get a customer contract",
    description="With its milestones, linked invoices and the caller's actions. Needs "
    "`contracts.read`.",
    responses=PROTECTED,
)
def get_contract(contract_id: RowId, db: Session = Db, access: AccessContext = Access):
    return contract_service.get_contract(db, access, contract_id)


@router.post(
    "/contracts/{contract_id}/milestones/{milestone_id}/link-invoice",
    response_model=schemas.Contract,
    tags=["contracts"],
    summary="Link an approved invoice to a milestone",
    description="Needs `contracts.manage`. The invoice must be approved, of the contract's "
    "company, customer and currency, with a gross amount equal to the milestone amount; a link is "
    "set once (409 `milestone_already_linked`, `invoice_already_linked`).",
    responses=WRITE,
)
def link_invoice(
    contract_id: RowId,
    milestone_id: RowId,
    body: schemas.LinkInvoiceInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return contract_service.link_invoice(db, access, contract_id, milestone_id, body)


@router.get(
    "/contracts/{contract_id}/fx-summary",
    response_model=schemas.ContractFxSummary,
    tags=["contracts"],
    summary="Contract FX summary",
    description="The 17 contract figures at `as_at` from the ledger, the sub-ledger and the rates "
    "(`rate_not_found` when the as-at date has no closing rate). The unbilled movement is an "
    "economic exposure and is not posted. Needs `contracts.read`.",
    responses=PROTECTED,
)
def contract_fx_summary(
    contract_id: RowId,
    as_at: RequiredDate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return contract_service.fx_summary(db, access, contract_id, as_at)


# --- FX transactions ------------------------------------------------------------------------


@router.get(
    "/fx-transactions",
    response_model=schemas.FxTransactionPage,
    tags=["fx-transactions"],
    summary="List FX transactions",
    description="Treasury conversions and transfers of one company, newest trade date first. "
    "Needs `fx.read`.",
    responses=PROTECTED,
)
def list_fx_transactions(
    company_id: CompanyId,
    status: RecordStatusQuery = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return transaction_service.list_transactions(db, access, company_id, status, limit, offset)


@router.post(
    "/fx-transactions",
    response_model=schemas.FxTransaction,
    status_code=201,
    tags=["fx-transactions"],
    summary="Prepare an FX transaction",
    description="Needs `treasury.transactions.prepare`. Between two different active bank "
    "accounts of the company; a same-currency transfer needs equal amounts; refused when the sell "
    "account holds less than the sell amount (422 `insufficient_funds`) or a rate is missing "
    "(422 `rate_not_found`). Status `pending_approval`; nothing is posted yet.",
    responses=WRITE,
)
def create_fx_transaction(body: schemas.FxTransactionInput, db: Session = Db, access=Access):
    return transaction_service.create_transaction(db, access, body)


@router.get(
    "/fx-transactions/{transaction_id}",
    response_model=schemas.FxTransaction,
    tags=["fx-transactions"],
    summary="Get an FX transaction",
    description="With its journal lines (as they will be posted, or as posted). Needs `fx.read`.",
    responses=PROTECTED,
)
def get_fx_transaction(transaction_id: RowId, db: Session = Db, access: AccessContext = Access):
    return transaction_service.get_transaction(db, access, transaction_id)


@router.post(
    "/fx-transactions/{transaction_id}/approve",
    response_model=schemas.FxTransaction,
    tags=["fx-transactions"],
    summary="Approve and post an FX transaction",
    description="Needs `treasury.transactions.approve`, never the preparer (403 "
    "`segregation_of_duties`). Posts the journal (source `fx_conversion`).",
    responses=WRITE,
)
def approve_fx_transaction(transaction_id: RowId, db: Session = Db, access: AccessContext = Access):
    return transaction_service.step(db, access, transaction_id, "approve")


@router.post(
    "/fx-transactions/{transaction_id}/reject",
    response_model=schemas.FxTransaction,
    tags=["fx-transactions"],
    summary="Reject an FX transaction",
    description="Needs `treasury.transactions.approve` and a reason, never the preparer.",
    responses=WRITE,
)
def reject_fx_transaction(
    transaction_id: RowId,
    body: fx_schemas.RejectInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return transaction_service.step(db, access, transaction_id, "reject", body.reason)


# --- intercompany ---------------------------------------------------------------------------


@router.get(
    "/intercompany-transactions",
    response_model=schemas.IntercompanyPage,
    tags=["intercompany"],
    summary="List intercompany records",
    description="Records where the company is the lender or the borrower, newest first, with "
    "both sides and (once posted) whether 1300 agrees with 2300. Needs `fx.read`.",
    responses=PROTECTED,
)
def list_intercompany(
    company_id: CompanyId,
    status: RecordStatusQuery = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return intercompany_service.list_records(db, access, company_id, status, limit, offset)


@router.post(
    "/intercompany-transactions",
    response_model=schemas.IntercompanyTransaction,
    status_code=201,
    tags=["intercompany"],
    summary="Prepare an intercompany funding transfer",
    description="Needs `treasury.intercompany.prepare` in the lender's company. Same currency on "
    "both bank accounts; the date must be in an open period of both companies. Status "
    "`pending_approval`; nothing is posted yet.",
    responses=WRITE,
)
def create_intercompany(body: schemas.IntercompanyInput, db: Session = Db, access=Access):
    return intercompany_service.create_record(db, access, body)


@router.get(
    "/intercompany-transactions/counterparty-accounts",
    response_model=schemas.CounterpartyAccountList,
    tags=["intercompany"],
    summary="Bank accounts of another company",
    description="The active bank accounts of `company_id` a lender may pay into. The caller needs "
    "`treasury.intercompany.prepare` in some company.",
    responses=PROTECTED,
)
def counterparty_accounts(company_id: CompanyId, db: Session = Db, access=Access):
    return intercompany_service.counterparty_accounts(db, access, company_id)


@router.get(
    "/intercompany-transactions/{record_id}",
    response_model=schemas.IntercompanyTransaction,
    tags=["intercompany"],
    summary="Get an intercompany record",
    description="Both sides and both journals as they will be (or were) posted. Needs `fx.read` "
    "in either company.",
    responses=PROTECTED,
)
def get_intercompany(record_id: RowId, db: Session = Db, access: AccessContext = Access):
    return intercompany_service.get_record(db, access, record_id)


@router.post(
    "/intercompany-transactions/{record_id}/approve",
    response_model=schemas.IntercompanyTransaction,
    tags=["intercompany"],
    summary="Approve and post an intercompany record",
    description="Needs `treasury.intercompany.approve` in BOTH companies, never the preparer (403 "
    "`segregation_of_duties`). Posts both journals in one transaction (source `intercompany`).",
    responses=WRITE,
)
def approve_intercompany(record_id: RowId, db: Session = Db, access: AccessContext = Access):
    return intercompany_service.step(db, access, record_id, "approve")


@router.post(
    "/intercompany-transactions/{record_id}/reject",
    response_model=schemas.IntercompanyTransaction,
    tags=["intercompany"],
    summary="Reject an intercompany record",
    description="Needs `treasury.intercompany.approve` in both companies and a reason, never the "
    "preparer.",
    responses=WRITE,
)
def reject_intercompany(
    record_id: RowId,
    body: fx_schemas.RejectInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return intercompany_service.step(db, access, record_id, "reject", body.reason)


# --- cash position and liquidity ------------------------------------------------------------


@router.get(
    "/treasury/cash-position",
    response_model=schemas.CashPosition,
    tags=["treasury"],
    summary="Cash position",
    description="Each bank account's balance in its currency and its carrying amount in the "
    "company's functional currency, the latest statement and the last reconciled period end. "
    "Omit `company_id` for the group: every company where the caller holds `fx.read` (an empty "
    "list when there is none), with a GBP group total only when every needed rate exists, else "
    "`missing_rates`. Needs `fx.read`.",
    responses=PROTECTED,
)
def cash_position(
    as_at: RequiredDate,
    company_id: OptionalCompanyId = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return cash_service.cash_position(db, access, company_id, as_at)


@router.get(
    "/treasury/liquidity-forecast",
    response_model=schemas.LiquidityForecast,
    tags=["treasury"],
    summary="Liquidity forecast",
    description="Per currency: opening cash, then open receipts and payments by due date in an "
    "overdue bucket and weekly buckets (1-26 weeks, default 13). Computed live, never stored; "
    "assumptions are listed. Needs `fx.read`.",
    responses=PROTECTED,
)
def liquidity_forecast(
    company_id: CompanyId,
    as_at: RequiredDate,
    weeks: Weeks = 13,
    db: Session = Db,
    access: AccessContext = Access,
):
    return cash_service.liquidity_forecast(db, access, company_id, as_at, weeks)


# --- settlement bank accounts ---------------------------------------------------------------


@router.get(
    "/settlement-bank-accounts",
    response_model=schemas.SettlementBankAccountList,
    tags=["settlement"],
    summary="Bank accounts a payment batch or receipt may use",
    description="Active bank accounts of the company in its functional currency or in any of the "
    "given `currency` values (all active accounts when none is given); `is_default` marks the "
    "company's operating account in its functional currency. Needs the payment-batch prepare "
    "permission (`kind=ap_payment`) or the receipt record permission (`kind=ar_receipt`) in the "
    "company, not `bank.read`.",
    responses=PROTECTED,
)
def settlement_bank_accounts(
    company_id: CompanyId,
    kind: Annotated[Literal["ap_payment", "ar_receipt"], Query()],
    currency: CurrencyList = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return cash_service.settlement_bank_accounts(db, access, company_id, kind, currency or [])
