"""The approval queue and exchange rates."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED
from app.api.params import CompanyId, Limit, Offset, OptionalDate
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access, require_permission
from app.schemas import approvals as approval_schemas
from app.schemas import fx as fx_schemas
from app.services import approvals as approval_service
from app.services import fx as fx_service

router = APIRouter()
CurrencyQuery = Annotated[str | None, Query(pattern=r"^[A-Z]{3}$")]
FX_READ = Depends(require_permission("fx.rates.read"))


@router.get(
    "/approvals",
    response_model=approval_schemas.ApprovalQueue,
    tags=["approvals"],
    summary="Documents awaiting my decision",
    description="Purchase orders, supplier invoices and credit notes, payment batches (to approve "
    "or release), submitted timesheets where the caller is the named approver, customer "
    "invoices and receipts, and (Day 4) pending bank adjustments, reconciliation sign-offs, "
    "suspense clearances, opening-balance journals and balance sheet reconciliation reviews in "
    "one company, excluding the caller's own and those their "
    "permissions or segregation of duties do not allow them to decide. Oldest first.",
    responses=PROTECTED,
)
def approvals(
    company_id: CompanyId,
    db: Session = Depends(get_db),
    access: AccessContext = Depends(current_access),
):
    return approval_service.approval_queue(db, access, company_id)


@router.get(
    "/exchange-rates",
    response_model=fx_schemas.ExchangeRatePage,
    tags=["exchange-rates"],
    summary="List exchange rates",
    description="Functional currency per 1 unit of transaction currency, as 4 dp text. Day 3 "
    "rates are synthetic (`is_synthetic`). Needs `fx.rates.read`.",
    responses=PROTECTED,
)
def list_exchange_rates(
    from_currency: Annotated[
        str | None, Query(alias="from", pattern=r"^[A-Z]{3}$", description="Transaction currency.")
    ] = None,
    to_currency: Annotated[
        str | None, Query(alias="to", pattern=r"^[A-Z]{3}$", description="Functional currency.")
    ] = None,
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Depends(get_db),
    _access: AccessContext = FX_READ,
):
    return fx_service.list_rates(db, from_currency, to_currency, date_from, date_to, limit, offset)
