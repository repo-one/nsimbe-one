"""Exchange rates, FX revaluation, currency exposure and the realised-FX register (Day 5)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, Limit, Offset, OptionalDate, RequiredDate, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access, require_permission
from app.schemas import fx as schemas
from app.services import fx as rate_service
from app.services import revaluations as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
FX_RATES_READ = Depends(require_permission("fx.rates.read"))
CurrencyQuery = Annotated[str | None, Query(pattern=r"^[A-Z]{3}$")]
RevaluationStatusQuery = Annotated[Literal["proposed", "posted", "rejected"] | None, Query()]

# --- exchange rates -------------------------------------------------------------------------


@router.get(
    "/exchange-rates",
    response_model=schemas.ExchangeRatePage,
    tags=["exchange-rates"],
    summary="List exchange rates",
    description="Functional currency per 1 unit of transaction currency, as 4 dp text, newest "
    "date first. Filters: `from`, `to`, `date_from`, `date_to`, `rate_type` (daily|closing) and "
    "`source` (synthetic_bar|synthetic_demo|manual). Every rate is synthetic or entered by hand "
    "(`is_synthetic`); lookups use the exact date only. Needs `fx.rates.read`.",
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
    rate_type: Annotated[Literal["daily", "closing"] | None, Query()] = None,
    source: Annotated[Literal["synthetic_bar", "synthetic_demo", "manual"] | None, Query()] = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    _access: AccessContext = FX_RATES_READ,
):
    return rate_service.list_rates(
        db, from_currency, to_currency, date_from, date_to, rate_type, source, limit, offset
    )


@router.post(
    "/exchange-rates",
    response_model=schemas.ExchangeRate,
    status_code=201,
    tags=["exchange-rates"],
    summary="Add an exchange rate",
    description="Needs `fx.rates.manage`. A rate is positive with at most 4 decimal places (text), "
    "stored at 4 dp with source `manual` and the caller as `created_by`. Rates are insert-only: "
    "there is no edit or delete, and a second rate for the same pair and date is 409 "
    "`rate_exists`. Audited.",
    responses=WRITE,
)
def create_exchange_rate(body: schemas.ExchangeRateInput, db: Session = Db, access=Access):
    return rate_service.create_rate(db, access, body)


# --- revaluation ----------------------------------------------------------------------------


@router.get(
    "/fx-revaluations",
    response_model=schemas.RevaluationPage,
    tags=["fx-revaluations"],
    summary="List FX revaluations",
    description="Revaluations of one company, newest first. Needs `fx.read` in the company.",
    responses=PROTECTED,
)
def list_revaluations(
    company_id: CompanyId,
    status: RevaluationStatusQuery = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_revaluations(db, access, company_id, status, limit, offset)


@router.post(
    "/fx-revaluations/preview",
    response_model=schemas.RevaluationPreview,
    tags=["fx-revaluations"],
    summary="Preview an FX revaluation",
    description="Revalues every foreign-currency monetary item of the company at the period end "
    "date and the `exchange_rates` rate of that date; saves nothing. Needs "
    "`fx.revaluations.prepare`. A missing rate is 422 `rate_not_found` naming the pair; a period "
    "that is not open is 409 `period_not_open`.",
    responses=WRITE,
)
def preview_revaluation(body: schemas.RevaluationInput, db: Session = Db, access=Access):
    return service.preview(db, access, body)


@router.post(
    "/fx-revaluations",
    response_model=schemas.Revaluation,
    status_code=201,
    tags=["fx-revaluations"],
    summary="Prepare an FX revaluation",
    description="Creates the revaluation (status `proposed`) and its journal (ledger status "
    "`pending_approval`, source `fx_revaluation`). One live revaluation per company and period "
    "(409 `revaluation_exists`); a later period's revaluation or an earlier proposed one blocks it "
    "(409). Needs `fx.revaluations.prepare`.",
    responses=WRITE,
)
def prepare_revaluation(body: schemas.RevaluationInput, db: Session = Db, access=Access):
    return service.prepare(db, access, body)


@router.get(
    "/fx-revaluations/{revaluation_id}",
    response_model=schemas.Revaluation,
    tags=["fx-revaluations"],
    summary="Get an FX revaluation",
    description="Items (with the linked document), the journal lines (transaction amount 0 on "
    "the revalued item's lines), totals, status and the caller's actions. Needs `fx.read`.",
    responses=PROTECTED,
)
def get_revaluation(revaluation_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_revaluation(db, access, revaluation_id)


@router.post(
    "/fx-revaluations/{revaluation_id}/approve",
    response_model=schemas.Revaluation,
    tags=["fx-revaluations"],
    summary="Approve and post an FX revaluation",
    description="Needs `fx.revaluations.approve`, never the preparer (403 "
    "`segregation_of_duties`). The items are recomputed: a change since preparation is 409 "
    "`revaluation_stale` (reject and prepare again). Posts the journal unchanged.",
    responses=WRITE,
)
def approve_revaluation(revaluation_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.step(db, access, revaluation_id, "approve")


@router.post(
    "/fx-revaluations/{revaluation_id}/reject",
    response_model=schemas.Revaluation,
    tags=["fx-revaluations"],
    summary="Reject an FX revaluation",
    description="Needs `fx.revaluations.approve` and a reason, never the preparer. The journal is "
    "rejected; a new revaluation may then be prepared for the period.",
    responses=WRITE,
)
def reject_revaluation(
    revaluation_id: RowId,
    body: schemas.RejectInput,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.step(db, access, revaluation_id, "reject", body.reason)


# --- exposure and realised FX ---------------------------------------------------------------


@router.get(
    "/fx-exposure",
    response_model=schemas.FxExposure,
    tags=["fx-exposure"],
    summary="Currency exposure",
    description="Monetary exposure per currency (assets, liabilities, net, value at the as-at "
    "rate or the missing-rate message), the items behind it and the economic exposure of "
    "foreign-currency contracts (labelled not posted). Needs `fx.read`.",
    responses=PROTECTED,
)
def fx_exposure(
    company_id: CompanyId,
    as_at: RequiredDate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.exposure(db, access, company_id, as_at)


@router.get(
    "/fx-realised",
    response_model=schemas.RealisedFxRegister,
    tags=["fx-realised"],
    summary="Realised FX register",
    description="Every posted 7100 line of the company in the range, traced to its AP payment, AR "
    "receipt or FX transaction, with the register total and the ledger's 7100 movement. Needs "
    "`fx.read`.",
    responses=PROTECTED,
)
def fx_realised(
    company_id: CompanyId,
    date_from: RequiredDate,
    date_to: RequiredDate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.realised_register(db, access, company_id, date_from, date_to)
