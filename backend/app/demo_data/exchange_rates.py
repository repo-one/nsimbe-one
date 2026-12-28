"""Synthetic exchange rates: the eight EURGBP rates of the frozen bar (Day 3) and the synthetic demo
rates (Day 5). Every rate here is SYNTHETIC. None of it is market data, none comes from a live feed.

All rates are quoted as functional currency per 1 unit of transaction currency (for example GBP per
1 EUR), 4 dp text. Lookup stays exact-date only (no inverse, no cross-rate derivation, no nearest
date): a pair/date without a row is `rate_not_found`.

Bar rates (source `synthetic_bar`, CONVENTIONS.md section 4)
-----------------------------------------------------------
Eight EURGBP rows. The two month-end dates are `closing`, the rest `daily`. They are the only
EURGBP rows in the seed and Day 5 never adds another (the bar and the Day 3 tests depend on it).

Demo rates (source `synthetic_demo`, Day 5)
-------------------------------------------
One row per calendar day, 2026-09-30 to 2026-11-30 inclusive (62 days), for eight pairs: USD->GBP,
AED->GBP, GBP->EUR, USD->EUR, AED->EUR, GBP->AED, EUR->AED, USD->AED (496 rows). `closing` on the
last day of each month (2026-09-30, 2026-10-31, 2026-11-30), `daily` otherwise. No EURGBP row.

The generator is a fixed formula with no randomness and no floating point (Decimal arithmetic), so
every run, platform and `--reset` gives the same text. With d the number of days since 2026-09-30:

    wave(d, period, phase) = 2 * smoothstep(triangle(((d + phase) mod period) / period)) - 1

where triangle(x) = 1 - |2x - 1| rises from 0 to 1 and back and smoothstep(t) = t*t*(3 - 2t); wave
runs smoothly between -1 and +1. Three underlying "synthetic market" quantities:

    gbp_per_usd(d) = 0.79 * (1 + 0.012 * wave(d, 44, 11))   (starts at 0.79, moves within +-1.2%)
    gbp_per_eur(d) = 0.87 * (1 + 0.010 * wave(d, 36,  9))   (starts at 0.87, moves within +-1.0%)
    usd_aed        = 3.6725 on every day (the fixed peg)

Each stored rate is derived from those three, so the rates are cross-consistent on every day, and
rounded HALF_UP to 4 dp:

    USD->GBP = gbp_per_usd              AED->GBP = gbp_per_usd / 3.6725
    GBP->EUR = 1 / gbp_per_eur          USD->EUR = gbp_per_usd / gbp_per_eur
    AED->EUR = gbp_per_usd / 3.6725 / gbp_per_eur
    GBP->AED = 3.6725 / gbp_per_usd     EUR->AED = 3.6725 * gbp_per_eur / gbp_per_usd
    USD->AED = 3.6725

(gbp_per_eur is an internal quantity only: it is not stored, because EURGBP has only the bar rows.)
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext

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

# --- Day 5 synthetic demo rates -------------------------------------------------------------

DEMO_SOURCE = "synthetic_demo"
DEMO_START = date(2026, 9, 30)
DEMO_END = date(2026, 11, 30)
# Insert order within a day (and the order of the documentation above).
DEMO_PAIRS = (
    ("USD", "GBP"),
    ("AED", "GBP"),
    ("GBP", "EUR"),
    ("USD", "EUR"),
    ("AED", "EUR"),
    ("GBP", "AED"),
    ("EUR", "AED"),
    ("USD", "AED"),
)
BASE_GBP_PER_USD = Decimal("0.79")
BASE_GBP_PER_EUR = Decimal("0.87")
USD_AED_PEG = Decimal("3.6725")
USD_AMPLITUDE, USD_PERIOD, USD_PHASE = Decimal("0.012"), 44, 11
EUR_AMPLITUDE, EUR_PERIOD, EUR_PHASE = Decimal("0.010"), 36, 9
RATE_QUANTUM = Decimal("0.0001")
_PRECISION = 28


def rate_type(rate_date: date) -> str:
    return "closing" if rate_date in CLOSING_DATES else "daily"


def demo_rate_type(rate_date: date) -> str:
    """`closing` on the last day of a month, `daily` otherwise."""
    return "closing" if (rate_date + timedelta(days=1)).month != rate_date.month else "daily"


def demo_dates() -> tuple[date, ...]:
    days = (DEMO_END - DEMO_START).days + 1
    return tuple(DEMO_START + timedelta(days=offset) for offset in range(days))


def _wave(day_index: int, period: int, phase: int) -> Decimal:
    """Smooth wave between -1 and +1 (0 at day_index + phase = period / 4)."""
    x = Decimal((day_index + phase) % period) / Decimal(period)
    triangle = 1 - abs(2 * x - 1)
    smooth = triangle * triangle * (3 - 2 * triangle)
    return 2 * smooth - 1


def _four_dp(value: Decimal) -> str:
    return f"{value.quantize(RATE_QUANTUM, rounding=ROUND_HALF_UP):.4f}"


def demo_rates_on(rate_date: date) -> dict[tuple[str, str], str]:
    """The eight demo rates of one day, as 4 dp text keyed by (from currency, to currency)."""
    index = (rate_date - DEMO_START).days
    with localcontext() as context:
        context.prec = _PRECISION
        gbp_per_usd = BASE_GBP_PER_USD * (1 + USD_AMPLITUDE * _wave(index, USD_PERIOD, USD_PHASE))
        gbp_per_eur = BASE_GBP_PER_EUR * (1 + EUR_AMPLITUDE * _wave(index, EUR_PERIOD, EUR_PHASE))
        gbp_per_aed = gbp_per_usd / USD_AED_PEG
        values = {
            ("USD", "GBP"): gbp_per_usd,
            ("AED", "GBP"): gbp_per_aed,
            ("GBP", "EUR"): 1 / gbp_per_eur,
            ("USD", "EUR"): gbp_per_usd / gbp_per_eur,
            ("AED", "EUR"): gbp_per_aed / gbp_per_eur,
            ("GBP", "AED"): USD_AED_PEG / gbp_per_usd,
            ("EUR", "AED"): USD_AED_PEG * gbp_per_eur / gbp_per_usd,
            ("USD", "AED"): USD_AED_PEG,
        }
        return {pair: _four_dp(values[pair]) for pair in DEMO_PAIRS}


def demo_rows() -> tuple[tuple[str, str, date, str, str], ...]:
    """(from, to, date, rate, rate type) for every demo rate, in insert order (date, then pair)."""
    rows = []
    for rate_date in demo_dates():
        rates = demo_rates_on(rate_date)
        kind = demo_rate_type(rate_date)
        rows.extend((pair[0], pair[1], rate_date, rates[pair], kind) for pair in DEMO_PAIRS)
    return tuple(rows)


DEMO_RATE_COUNT = len(demo_dates()) * len(DEMO_PAIRS)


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
    session.add_all(
        ExchangeRate(
            from_currency=from_currency,
            to_currency=to_currency,
            rate_date=rate_date,
            rate=rate,
            rate_type=kind,
            source=DEMO_SOURCE,
            created_at=SEED_TIMESTAMP,
        )
        for from_currency, to_currency, rate_date, rate, kind in demo_rows()
    )
    session.flush()
