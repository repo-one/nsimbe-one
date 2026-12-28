"""Exchange-rate maintenance (Day 5): add a rate, list and filter rates.

Rates are INSERT-ONLY (engine and database triggers): there is no update or delete function. A
rate is functional currency per 1 unit of transaction currency, stored as 4 dp text. Lookups stay
exact-date only (`engines.fx_rates.rate_for`, 422 `rate_not_found`); nothing here derives an
inverse or cross rate.

No HTTP, no permission check (the API checks `fx.rates.manage`); the caller owns the transaction.
Errors are `DocumentError`, raised before anything is written.
"""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.models import AuditLog, Currency, ExchangeRate, User
from app.models.fx import RATE_SOURCES, RATE_TYPES

MANUAL_SOURCE = "manual"
MAX_PAGE = 1000
# Digits, an optional dot and 1 to 4 decimals; at most 8 integer digits (the column holds 20).
_RATE_TEXT = re.compile(r"^[0-9]{1,8}(\.[0-9]{1,4})?$")


@dataclass
class RateFilters:
    """Every field optional. `rate_type` is daily|closing, `source` one of RATE_SOURCES."""

    from_currency: str | None = None
    to_currency: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    rate_type: str | None = None
    source: str | None = None


@dataclass
class RatePage:
    items: list[ExchangeRate]
    total: int


def _err(code: str, message: str, http_status: int = 422, **extra) -> DocumentError:
    return DocumentError(code, message, http_status, extra)


def _as_date(value: object, label: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise _err("invalid_date", f"{label} must be a date (YYYY-MM-DD).")


def parse_rate_text(value: object) -> str:
    """A rate as decimal text > 0 with at most 4 dp, returned at 4 dp ('0.87' -> '0.8700').

    Refuses floats, ints, scientific notation, signs, thousands separators and zero.
    """
    if not isinstance(value, str) or not _RATE_TEXT.match(value.strip()):
        raise _err(
            "invalid_rate",
            "The rate must be decimal text such as '0.8650': digits with at most 4 decimal places.",
        )
    text = value.strip()
    whole, _, fraction = text.partition(".")
    stored = f"{int(whole)}.{fraction.ljust(4, '0')}"
    if int(whole) == 0 and int(fraction.ljust(4, "0")) == 0:
        raise _err("invalid_rate", "The rate must be greater than zero.")
    return stored


def _active_currency(session: Session, code: object, label: str) -> str:
    currency = session.get(Currency, code) if isinstance(code, str) else None
    if currency is None:
        raise _err("invalid_currency", f"{label} currency {code!r} does not exist.")
    if not currency.is_active:
        raise _err("invalid_currency", f"{label} currency {currency.code} is not active.")
    return currency.code


def create_rate(session: Session, user_id: int, data: dict) -> ExchangeRate:
    """Add one manual rate. `data`: from_currency, to_currency, rate_date, rate_type, rate.

    422 invalid_currency / invalid_pair / invalid_date / invalid_rate_type / invalid_rate /
    unknown_user, 409 `rate_exists` for a second rate of the same pair and date. Stored with source
    `manual`, the creating user, and audited as `exchange_rate.created`.
    """
    if session.get(User, user_id) is None:
        raise _err("unknown_user", f"User {user_id!r} does not exist.")
    from_currency = _active_currency(session, data.get("from_currency"), "From")
    to_currency = _active_currency(session, data.get("to_currency"), "To")
    if from_currency == to_currency:
        raise _err("invalid_pair", "The from and to currencies must differ.")
    rate_date = _as_date(data.get("rate_date"), "The rate date")
    rate_type = data.get("rate_type", "daily")
    if rate_type not in RATE_TYPES:
        raise _err("invalid_rate_type", f"The rate type must be one of {', '.join(RATE_TYPES)}.")
    stored = parse_rate_text(data.get("rate"))
    existing = session.scalars(
        select(ExchangeRate).where(
            ExchangeRate.from_currency == from_currency,
            ExchangeRate.to_currency == to_currency,
            ExchangeRate.rate_date == rate_date,
        )
    ).first()
    if existing is not None:
        raise _err(
            "rate_exists",
            f"A rate for {from_currency} to {to_currency} on {rate_date.isoformat()} already "
            "exists; rates are insert-only.",
            409,
            from_currency=from_currency,
            to_currency=to_currency,
            rate_date=rate_date.isoformat(),
            existing_rate_id=existing.id,
        )
    rate = ExchangeRate(
        from_currency=from_currency,
        to_currency=to_currency,
        rate_date=rate_date,
        rate=stored,
        rate_type=rate_type,
        source=MANUAL_SOURCE,
        created_by_user_id=user_id,
    )
    session.add(rate)
    session.flush()
    session.add(
        AuditLog(
            actor_user_id=user_id,
            company_id=None,
            action="exchange_rate.created",
            entity_type="exchange_rate",
            entity_id=str(rate.id),
            detail_json=json.dumps(
                {
                    "from_currency": from_currency,
                    "to_currency": to_currency,
                    "rate_date": rate_date.isoformat(),
                    "rate": stored,
                    "rate_type": rate_type,
                    "source": MANUAL_SOURCE,
                },
                sort_keys=True,
            ),
        )
    )
    session.flush()
    return rate


def list_rates(
    session: Session,
    filters: RateFilters | None = None,
    *,
    limit: int = 100,
    offset: int = 0,
) -> RatePage:
    """Rates newest first (rate date, then id), filtered by pair, date range, type and source."""
    filters = filters or RateFilters()
    if filters.rate_type is not None and filters.rate_type not in RATE_TYPES:
        raise _err("invalid_filter", f"rate_type must be one of {', '.join(RATE_TYPES)}.")
    if filters.source is not None and filters.source not in RATE_SOURCES:
        raise _err("invalid_filter", f"source must be one of {', '.join(RATE_SOURCES)}.")
    if filters.date_from and filters.date_to and filters.date_from > filters.date_to:
        raise _err("invalid_range", "date_from must not be after date_to.")
    if not 1 <= limit <= MAX_PAGE or offset < 0:
        raise _err("invalid_page", f"limit must be 1 to {MAX_PAGE} and offset 0 or more.")
    conditions = []
    if filters.from_currency:
        conditions.append(ExchangeRate.from_currency == filters.from_currency)
    if filters.to_currency:
        conditions.append(ExchangeRate.to_currency == filters.to_currency)
    if filters.date_from:
        conditions.append(ExchangeRate.rate_date >= filters.date_from)
    if filters.date_to:
        conditions.append(ExchangeRate.rate_date <= filters.date_to)
    if filters.rate_type:
        conditions.append(ExchangeRate.rate_type == filters.rate_type)
    if filters.source:
        conditions.append(ExchangeRate.source == filters.source)
    total = session.scalar(select(func.count()).select_from(ExchangeRate).where(*conditions)) or 0
    items = list(
        session.scalars(
            select(ExchangeRate)
            .where(*conditions)
            .order_by(ExchangeRate.rate_date.desc(), ExchangeRate.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return RatePage(items=items, total=total)
