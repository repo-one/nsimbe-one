"""Exchange-rate lookup (Day 3: exact date only, no nearest-date fallback) and conversion.

Rates are functional currency per 1 unit of transaction currency, stored as 4 dp text.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.ledger.money import convert_half_up
from app.models.fx import ExchangeRate

SAME_CURRENCY_RATE = "1.0000"


def rate_for(session: Session, from_currency: str, to_currency: str, on: date) -> str:
    """The rate to convert `from_currency` (transaction) to `to_currency` (functional) on `on`.

    Same currency gives "1.0000". Otherwise the row for that exact date is returned, or a
    `DocumentError` 422 `rate_not_found` names the pair and the date.
    """
    if from_currency == to_currency:
        return SAME_CURRENCY_RATE
    rate = session.scalars(
        select(ExchangeRate.rate).where(
            ExchangeRate.from_currency == from_currency,
            ExchangeRate.to_currency == to_currency,
            ExchangeRate.rate_date == on,
        )
    ).first()
    if rate is None:
        raise DocumentError(
            "rate_not_found",
            f"No exchange rate for {from_currency} to {to_currency} on {on.isoformat()}.",
            422,
            {
                "from_currency": from_currency,
                "to_currency": to_currency,
                "rate_date": on.isoformat(),
            },
        )
    return rate


def convert(transaction_minor: int, rate: Decimal | str | int) -> int:
    """functional minor units = HALF_UP(transaction minor units x rate) (the ledger's rule)."""
    return convert_half_up(transaction_minor, rate)
