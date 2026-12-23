"""Currencies used by the three Marrenby entities. Exchange rates arrive on Day 5."""

from sqlalchemy.orm import Session

from app.models import Currency

CURRENCIES = (
    {"code": "GBP", "name": "Pound Sterling", "symbol": "£", "minor_units": 2},
    {"code": "EUR", "name": "Euro", "symbol": "€", "minor_units": 2},
    {"code": "USD", "name": "US Dollar", "symbol": "$", "minor_units": 2},
    {"code": "AED", "name": "UAE Dirham", "symbol": "AED", "minor_units": 2},
)


def insert_currencies(session: Session) -> None:
    session.add_all(Currency(is_active=True, **row) for row in CURRENCIES)
    session.flush()
