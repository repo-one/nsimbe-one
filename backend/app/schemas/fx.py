"""Exchange rates (synthetic on Day 3)."""

from datetime import date

from pydantic import BaseModel


class ExchangeRate(BaseModel):
    id: int
    from_currency: str
    to_currency: str
    rate_date: date
    rate: str
    rate_type: str
    source: str
    is_synthetic: bool


class ExchangeRatePage(BaseModel):
    items: list[ExchangeRate]
    total: int
