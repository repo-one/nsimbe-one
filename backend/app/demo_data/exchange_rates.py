"""The eight synthetic EURGBP rates of the frozen bar (CONVENTIONS.md section 4).

Quoted as GBP per 1 EUR (functional per transaction unit), 4 dp text. The two month-end dates
are closing rates; the rest are daily rates. All are synthetic, source `synthetic_bar`. Day 5 adds
rate maintenance; until then these are the only rates and a missing date is `rate_not_found`.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.demo_data import SEED_TIMESTAMP
from app.models import ExchangeRate

FROM_CURRENCY = "EUR"
TO_CURRENCY = "GBP"
SOURCE = "synthetic_bar"
CLOSING_DATES = (date(2026, 9, 30), date(2026, 10, 31))

# (rate date, rate)
EURGBP_RATES = (
    (date(2026, 9, 15), "0.8590"),
    (date(2026, 9, 30), "0.8600"),
    (date(2026, 10, 5), "0.8650"),
    (date(2026, 10, 15), "0.8660"),
    (date(2026, 10, 20), "0.8680"),
    (date(2026, 10, 26), "0.8700"),
    (date(2026, 10, 28), "0.8710"),
    (date(2026, 10, 31), "0.8725"),
)


def rate_type(rate_date: date) -> str:
    return "closing" if rate_date in CLOSING_DATES else "daily"


def insert_exchange_rates(session: Session) -> None:
    session.add_all(
        ExchangeRate(
            from_currency=FROM_CURRENCY,
            to_currency=TO_CURRENCY,
            rate_date=rate_date,
            rate=rate,
            rate_type=rate_type(rate_date),
            source=SOURCE,
            created_at=SEED_TIMESTAMP,
        )
        for rate_date, rate in EURGBP_RATES
    )
    session.flush()
