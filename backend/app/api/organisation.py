from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import FORBIDDEN, NOT_FOUND, UNAUTHENTICATED
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import (
    COMPANIES_READ,
    CURRENCIES_READ,
    ORG_READ,
    PERIODS_READ,
)
from app.schemas.fx import CurrencyInfo
from app.schemas.organisation import Company, CostCentre, Department, FinancialPeriod
from app.services import fx as fx_service
from app.services import organisation as service

router = APIRouter()
_PROTECTED = {**UNAUTHENTICATED, **FORBIDDEN}


@router.get(
    "/companies",
    response_model=list[Company],
    tags=["companies"],
    summary="List accessible companies",
    description="Companies the caller holds a role in (all with a group-scope role), by code.",
    responses=_PROTECTED,
)
def list_companies(
    db: Session = Depends(get_db),
    access: AccessContext = COMPANIES_READ,
) -> list[Company]:
    return service.list_companies(db, access)


@router.get(
    "/companies/{company_id}",
    response_model=Company,
    tags=["companies"],
    summary="Get a company",
    description="One accessible company. Inaccessible and unknown ids both return 404.",
    responses={**_PROTECTED, **NOT_FOUND},
)
def get_company(
    company_id: int,
    db: Session = Depends(get_db),
    access: AccessContext = COMPANIES_READ,
) -> Company:
    return service.get_company(db, access, company_id)


@router.get(
    "/companies/{company_id}/cost-centres",
    response_model=list[CostCentre],
    tags=["companies"],
    summary="List a company's cost centres",
    description="Cost centres of an accessible company, ordered by code.",
    responses={**_PROTECTED, **NOT_FOUND},
)
def list_cost_centres(
    company_id: int,
    db: Session = Depends(get_db),
    access: AccessContext = ORG_READ,
) -> list[CostCentre]:
    return service.list_cost_centres(db, access, company_id)


@router.get(
    "/departments",
    response_model=list[Department],
    tags=["organisation"],
    summary="List departments",
    description=(
        "Departments by code. Each lists only cost centres of companies the caller can access; "
        "`company_id` narrows further (404 if inaccessible)."
    ),
    responses={**_PROTECTED, **NOT_FOUND},
)
def list_departments(
    company_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    access: AccessContext = ORG_READ,
) -> list[Department]:
    return service.list_departments(db, access, company_id)


@router.get(
    "/financial-periods",
    response_model=list[FinancialPeriod],
    tags=["organisation"],
    summary="List financial periods",
    description=(
        "Periods of one accessible company (required), by start date; optional fiscal year."
    ),
    responses={**_PROTECTED, **NOT_FOUND},
)
def list_financial_periods(
    company_id: int = Query(),
    fiscal_year: int | None = Query(default=None),
    db: Session = Depends(get_db),
    access: AccessContext = PERIODS_READ,
) -> list[FinancialPeriod]:
    return service.list_periods(db, access, company_id, fiscal_year)


@router.get(
    "/currencies",
    response_model=list[CurrencyInfo],
    tags=["organisation"],
    summary="List currencies",
    description="Active currencies with their minor-unit precision, by code, and `functional_for`: "
    "the accessible companies whose functional currency it is.",
    responses=_PROTECTED,
)
def list_currencies(
    db: Session = Depends(get_db),
    access: AccessContext = CURRENCIES_READ,
) -> list[CurrencyInfo]:
    return fx_service.list_currencies(db, access)
