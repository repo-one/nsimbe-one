"""Exchange-rate listing."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ExchangeRate
from app.schemas import fx as schemas
from app.services.documents import check_range, paginate


def list_rates(
    db: Session,
    from_currency: str | None,
    to_currency: str | None,
    date_from: date | None,
    date_to: date | None,
    limit: int,
    offset: int,
) -> schemas.ExchangeRatePage:
    check_range(date_from, date_to)
    stmt = select(ExchangeRate)
    if from_currency:
        stmt = stmt.where(ExchangeRate.from_currency == from_currency)
    if to_currency:
        stmt = stmt.where(ExchangeRate.to_currency == to_currency)
    if date_from:
        stmt = stmt.where(ExchangeRate.rate_date >= date_from)
    if date_to:
        stmt = stmt.where(ExchangeRate.rate_date <= date_to)
    rows, total = paginate(
        db, stmt, [ExchangeRate.rate_date.desc(), ExchangeRate.id.desc()], limit, offset
    )
    return schemas.ExchangeRatePage(
        items=[
            schemas.ExchangeRate(
                id=r.id,
                from_currency=r.from_currency,
                to_currency=r.to_currency,
                rate_date=r.rate_date,
                rate=r.rate,
                rate_type=r.rate_type,
                source=r.source,
                is_synthetic=r.source.startswith("synthetic"),
            )
            for r in rows
        ],
        total=total,
    )
