"""SQL text for the CHECK constraints the Day 3 models share (SQLite GLOB, case sensitive).

The same strings end up in migration 0003 (generated from the models), so a rule is written once.
"""

PARTY_PREFIXES = {"supplier": "SUP", "customer": "CUS", "contractor": "CON"}


def values_in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def rate_text(column: str) -> str:
    """A 4 dp positive decimal text such as '0.8650': digits, one dot, exactly 4 decimals, > 0."""
    return (
        f"{column} GLOB '[0-9]*' AND {column} NOT GLOB '*[^0-9.]*' "
        f"AND {column} NOT GLOB '*.*.*' AND {column} GLOB '*[0-9].[0-9][0-9][0-9][0-9]' "
        f"AND CAST({column} AS REAL) > 0"
    )


def percent_text(column: str, maximum: int = 20) -> str:
    """A percentage text with up to 2 dp ('5', '5.5', '5.00') between 0 and `maximum`."""
    return (
        f"{column} GLOB '[0-9]*' AND {column} NOT GLOB '*[^0-9.]*' "
        f"AND {column} NOT GLOB '*.*.*' AND {column} NOT GLOB '*.' "
        f"AND {column} NOT GLOB '*.[0-9][0-9][0-9]*' "
        f"AND CAST({column} AS REAL) BETWEEN 0 AND {maximum}"
    )


def decimal_text(column: str, places: int, maximum: int) -> str:
    """A positive decimal text with exactly `places` decimals, at most `maximum` ('50.00')."""
    digits = "[0-9]" * places
    return (
        f"{column} GLOB '[0-9]*' AND {column} NOT GLOB '*[^0-9.]*' "
        f"AND {column} NOT GLOB '*.*.*' AND {column} GLOB '*[0-9].{digits}' "
        f"AND CAST({column} AS REAL) > 0 AND CAST({column} AS REAL) <= {maximum}"
    )


def percent_2dp(column: str, *, low: int, high: int, low_open: bool, high_open: bool) -> str:
    """A percentage text with exactly 2 decimals ('5.00') within low..high (ends open or closed)."""
    lower = ">" if low_open else ">="
    upper = "<" if high_open else "<="
    return (
        f"{column} GLOB '[0-9]*' AND {column} NOT GLOB '*[^0-9.]*' "
        f"AND {column} NOT GLOB '*.*.*' AND {column} GLOB '*[0-9].[0-9][0-9]' "
        f"AND CAST({column} AS REAL) {lower} {low} AND CAST({column} AS REAL) {upper} {high}"
    )


def party_code(column: str, prefix: str) -> str:
    """`{prefix}-{CC}-{X}`: CC two letters, X 2-12 of A-Z0-9 (prefix + CC + dashes = 7 chars)."""
    return (
        f"{column} GLOB '{prefix}-[A-Z][A-Z]-*' AND substr({column}, 8) NOT GLOB '*[^A-Z0-9]*' "
        f"AND length({column}) BETWEEN 9 AND 19"
    )


def exactly_one(first: str, second: str) -> str:
    return f"({first} IS NULL) <> ({second} IS NULL)"


def line_value(quantity: str, price: str, amount: str) -> str:
    """amount = HALF_UP(quantity_centi x unit_price_minor / 100) in integer arithmetic."""
    return f"{amount} = ({quantity} * {price} + 50) / 100"


def positive_decimal_text(column: str, maximum: int) -> str:
    """A positive decimal text with any decimals ('1.5', '2', '1.50'), at most `maximum`."""
    return (
        f"{column} GLOB '[0-9]*' AND {column} NOT GLOB '*[^0-9.]*' "
        f"AND {column} NOT GLOB '*.*.*' AND {column} NOT GLOB '*.' "
        f"AND CAST({column} AS REAL) > 0 AND CAST({column} AS REAL) <= {maximum}"
    )


def not_blank(column: str) -> str:
    return f"length(trim({column})) > 0"
