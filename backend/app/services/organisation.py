from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Company, CostCentre, Currency, Department, FinancialPeriod, User
from app.permissions.access import AccessContext
from app.schemas import common, organisation
from app.services.errors import not_found
from app.services.settings import get_demo_date

COUNTRY_NAMES = {"GB": "United Kingdom", "DE": "Germany", "AE": "United Arab Emirates"}


def require_company_access(access: AccessContext, company_id: int) -> None:
    """Inaccessible and non-existent companies are indistinguishable: both are 404."""
    if not access.can_access(company_id):
        raise not_found()


def _period(row: FinancialPeriod) -> organisation.FinancialPeriod:
    return organisation.FinancialPeriod(
        id=row.id,
        company_id=row.company_id,
        fiscal_year=row.fiscal_year,
        period_number=row.period_number,
        name=row.name,
        start_date=row.start_date,
        end_date=row.end_date,
        status=row.status,
    )


def _currency(row: Currency) -> common.Currency:
    return common.Currency(
        code=row.code, name=row.name, symbol=row.symbol, minor_units=row.minor_units
    )


def _companies(db: Session, company_ids: list[int]) -> list[organisation.Company]:
    rows = db.execute(
        select(Company, Currency)
        .join(Currency, Currency.code == Company.functional_currency_code)
        .where(Company.id.in_(company_ids))
        .order_by(Company.code)
    ).all()
    demo_date = get_demo_date(db)
    current = {
        p.company_id: p
        for p in db.scalars(
            select(FinancialPeriod).where(
                FinancialPeriod.company_id.in_(company_ids),
                FinancialPeriod.status == "open",
                FinancialPeriod.start_date <= demo_date,
                FinancialPeriod.end_date >= demo_date,
            )
        )
    }
    return [
        organisation.Company(
            id=c.id,
            code=c.code,
            legal_name=c.legal_name,
            short_name=c.short_name,
            country_code=c.country_code,
            country_name=COUNTRY_NAMES.get(c.country_code, c.country_code),
            functional_currency=_currency(cur),
            registration_number=c.registration_number,
            registered_address=c.registered_address,
            timezone=c.timezone,
            fiscal_year_start_month=c.fiscal_year_start_month,
            current_period=_period(current[c.id]) if c.id in current else None,
        )
        for c, cur in rows
    ]


def list_companies(db: Session, access: AccessContext) -> list[organisation.Company]:
    return _companies(db, sorted(access.accessible_company_ids))


def get_company(db: Session, access: AccessContext, company_id: int) -> organisation.Company:
    require_company_access(access, company_id)
    companies = _companies(db, [company_id])
    if not companies:
        raise not_found()
    return companies[0]


def list_cost_centres(
    db: Session, access: AccessContext, company_id: int
) -> list[organisation.CostCentre]:
    require_company_access(access, company_id)
    rows = db.execute(
        select(CostCentre, Department, User)
        .join(Department, Department.id == CostCentre.department_id)
        .outerjoin(User, User.id == CostCentre.owner_user_id)
        .where(CostCentre.company_id == company_id)
        .order_by(CostCentre.code)
    ).all()
    return [
        organisation.CostCentre(
            id=cc.id,
            code=cc.code,
            name=cc.name,
            company_id=cc.company_id,
            department=common.DepartmentRef(id=d.id, code=d.code, name=d.name),
            owner=None
            if owner is None
            else organisation.CostCentreOwner(
                id=owner.id, full_name=owner.full_name, job_title=owner.job_title
            ),
            is_active=cc.is_active,
        )
        for cc, d, owner in rows
    ]


def list_departments(
    db: Session, access: AccessContext, company_id: int | None
) -> list[organisation.Department]:
    if company_id is not None:
        require_company_access(access, company_id)
        visible_ids = [company_id]
    else:
        visible_ids = sorted(access.accessible_company_ids)
    departments = db.scalars(select(Department).order_by(Department.code)).all()
    by_id = {d.id: d for d in departments}
    centres_by_department: dict[int, list[organisation.DepartmentCostCentre]] = {}
    for cc in db.scalars(
        select(CostCentre).where(CostCentre.company_id.in_(visible_ids)).order_by(CostCentre.code)
    ):
        centres_by_department.setdefault(cc.department_id, []).append(
            organisation.DepartmentCostCentre(
                id=cc.id, code=cc.code, name=cc.name, company_id=cc.company_id
            )
        )
    return [
        organisation.Department(
            id=d.id,
            code=d.code,
            name=d.name,
            description=d.description,
            parent=None
            if d.parent_department_id is None
            else common.DepartmentRef(
                id=d.parent_department_id,
                code=by_id[d.parent_department_id].code,
                name=by_id[d.parent_department_id].name,
            ),
            cost_centres=centres_by_department.get(d.id, []),
        )
        for d in departments
    ]


def list_periods(
    db: Session, access: AccessContext, company_id: int, fiscal_year: int | None
) -> list[organisation.FinancialPeriod]:
    require_company_access(access, company_id)
    query = select(FinancialPeriod).where(FinancialPeriod.company_id == company_id)
    if fiscal_year is not None:
        query = query.where(FinancialPeriod.fiscal_year == fiscal_year)
    return [_period(p) for p in db.scalars(query.order_by(FinancialPeriod.start_date))]


def list_currencies(db: Session) -> list[common.Currency]:
    rows = db.scalars(select(Currency).where(Currency.is_active.is_(True)).order_by(Currency.code))
    return [_currency(c) for c in rows]
