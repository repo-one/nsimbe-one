"""Money arithmetic for the ledger: integer minor units, 4 dp rates, HALF_UP (CONVENTIONS s.3, s.4).

No float is accepted anywhere: a float rate or amount raises TypeError.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

RATE_QUANTUM = Decimal("0.0001")
_WHOLE = Decimal(1)
_PRECISION = 60  # far more digits than any amount x rate product needs; never rounds early


def parse_rate(rate: Decimal | str | int) -> Decimal:
    """Parse a rate (functional per 1 transaction unit) to a positive Decimal at 4 dp.

    A rate with more than 4 significant decimal places (1.23456) is refused, never rounded
    silently; trailing zeros (1.23450) are fine. A rate that is zero or negative is refused.
    """
    if (
        isinstance(rate, bool)
        or isinstance(rate, float)
        or not isinstance(rate, Decimal | str | int)
    ):
        raise TypeError("exchange rate must be a Decimal, str or int, never a float")
    try:
        value = Decimal(rate.strip()) if isinstance(rate, str) else Decimal(rate)
    except InvalidOperation as error:
        raise ValueError(f"exchange rate {rate!r} is not a number") from error
    if not value.is_finite():
        raise ValueError(f"exchange rate {rate!r} is not a finite number")
    if value <= 0:
        raise ValueError(f"exchange rate {rate!r} must be greater than zero")
    with localcontext() as context:
        context.prec = _PRECISION
        quantised = value.quantize(RATE_QUANTUM, rounding=ROUND_HALF_UP)
    if quantised != value:
        raise ValueError(f"exchange rate {rate!r} has more than 4 decimal places")
    return quantised


def format_rate(rate: Decimal | str | int) -> str:
    """The stored text form of a rate, always 4 dp, e.g. '1.0000'."""
    return format(parse_rate(rate), "f")


def convert_half_up(transaction_minor: int, rate: Decimal | str | int) -> int:
    """functional_minor = HALF_UP(transaction_minor x rate), on the absolute value, sign kept."""
    if isinstance(transaction_minor, bool) or not isinstance(transaction_minor, int):
        raise TypeError("transaction_minor must be an int number of minor units")
    parsed = parse_rate(rate)
    with localcontext() as context:
        context.prec = _PRECISION
        product = Decimal(abs(transaction_minor)) * parsed
        rounded = int(product.quantize(_WHOLE, rounding=ROUND_HALF_UP))
    return -rounded if transaction_minor < 0 else rounded


def format_minor(minor: int, decimals: int = 2) -> str:
    """Display text for a minor-unit amount, e.g. 10000000 -> '100,000.00', -5 -> '-0.05'."""
    if isinstance(minor, bool) or not isinstance(minor, int):
        raise TypeError("minor must be an int number of minor units")
    sign = "-" if minor < 0 else ""
    whole, fraction = divmod(abs(minor), 10**decimals)
    if decimals == 0:
        return f"{sign}{whole:,}"
    return f"{sign}{whole:,}.{fraction:0{decimals}d}"
