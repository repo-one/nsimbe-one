"""Currencies and exchange rates (Day 3 listing; Day 5 filters, creation and entities)."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.fx import rates as rate_engine
from app.models import Company, Currency, ExchangeRate
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import fx as schemas
from app.services.documents import Users, check_range, run
from app.services.errors import forbidden


def list_currencies(db: Session, access: AccessContext) -> list[schemas.CurrencyInfo]:
    """Active currencies; `functional_for` lists the companies the caller can access whose
    functional currency it is."""
    companies = db.scalars(
        select(Company)
        .where(Company.id.in_(sorted(access.accessible_company_ids)))
        .order_by(Company.code)
    ).all()
    rows = db.scalars(select(Currency).where(Currency.is_active.is_(True)).order_by(Currency.code))
    return [
        schemas.CurrencyInfo(
            code=c.code,
            name=c.name,
            symbol=c.symbol,
            minor_units=c.minor_units,
            functional_for=[
                schemas.CompanyCodeRef(id=co.id, code=co.code, short_name=co.short_name)
                for co in companies
                if co.functional_currency_code == c.code
            ],
        )
        for c in rows
    ]


def _view(users: Users, row: ExchangeRate) -> schemas.ExchangeRate:
    return schemas.ExchangeRate(
        id=row.id,
        from_currency=row.from_currency,
        to_currency=row.to_currency,
        rate_date=row.rate_date,
        rate=row.rate,
        rate_type=row.rate_type,
        source=row.source,
        is_synthetic=True,  # every rate is synthetic or entered by hand: no live market data
        created_by=users.ref(row.created_by_user_id),
    )


def list_rates(
    db: Session,
    from_currency: str | None,
    to_currency: str | None,
    date_from: date | None,
    date_to: date | None,
    rate_type: str | None,
    source: str | None,
    limit: int,
    offset: int,
) -> schemas.ExchangeRatePage:
    check_range(date_from, date_to)
    filters = rate_engine.RateFilters(
        from_currency=from_currency,
        to_currency=to_currency,
        date_from=date_from,
        date_to=date_to,
        rate_type=rate_type,
        source=source,
    )
    page = run(db, lambda: rate_engine.list_rates(db, filters, limit=limit, offset=offset))
    users = Users(db)
    return schemas.ExchangeRatePage(items=[_view(users, r) for r in page.items], total=page.total)


def create_rate(
    db: Session, access: AccessContext, body: schemas.ExchangeRateInput
) -> schemas.ExchangeRate:
    """Add a manual rate. Rates are group-wide, so the caller needs `fx.rates.manage` in at least
    one company."""
    if codes.FX_RATES_MANAGE not in access.permissions:
        raise forbidden()
    data = body.model_dump(mode="json")
    row = run(db, lambda: rate_engine.create_rate(db, access.user.id, data))
    return _view(Users(db), row)
