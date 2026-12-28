"""Currency conversion (Day 5 AC2): the one function every FX caller uses.

`functional = HALF_UP(|amount| x rate)` with the sign re-applied (CONVENTIONS section 3), the rate
being the exact-date row of `exchange_rates` (`engines.fx_rates.rate_for`, 422 `rate_not_found`
naming the pair and date). Same currency converts at 1.0000. No float anywhere.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.engines.fx_rates import rate_for
from app.engines.ledger.money import convert_half_up


def convert_currency(
    session: Session, amount_minor: int, from_currency: str, to_currency: str, on: date
) -> tuple[str, int]:
    """Convert `amount_minor` (minor units of `from_currency`) to `to_currency` at the rate of `on`.

    Returns `(rate_text, converted_minor)`: the 4 dp rate used and
    `HALF_UP(|amount_minor| x rate)` in minor units, negative when the amount is negative
    (-3500644.5 p -> -3500645, never banker's rounding). Same currency: ("1.0000", amount).
    """
    rate = rate_for(session, from_currency, to_currency, on)
    return rate, convert_half_up(amount_minor, rate)
