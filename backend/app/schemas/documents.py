"""Building blocks shared by the Day 3 request and response schemas.

Requests: integer `*_minor` amounts, bounded text without control characters, dates between 2000
and 2100, unknown fields refused (422). Responses: documents are never ORM rows.
"""

import re
import unicodedata
from datetime import date
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
)

from app.schemas.gl import (
    MAX_AMOUNT_MINOR,
    MAX_DATE,
    MAX_ID,
    MIN_DATE,
    DimensionRef,
    JournalLink,
    UserRef,
)

__all__ = [
    "AMOUNT",
    "CENTI",
    "CURRENCY",
    "DAY",
    "ID",
    "REASON",
    "T20",
    "T30",
    "T40",
    "T50",
    "T100",
    "T200",
    "T500",
    "Body",
    "CounterpartyRef",
    "DimensionRef",
    "DocRef",
    "JournalLink",
    "UserRef",
    "centi_text",
]


def _no_control(value: str) -> str:
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise ValueError("control characters are not allowed")
    return value


def _iso_date_only(value):
    """Dates are YYYY-MM-DD text: no timestamps, no numbers."""
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("a date must be written YYYY-MM-DD")
    return value


def _text(maximum: int, minimum: int = 0):
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=minimum, max_length=maximum),
        AfterValidator(_no_control),
    ]


T20 = _text(20)
T30 = _text(30)
T40 = _text(40)
T50 = _text(50)
T100 = _text(100)
T200 = _text(200)
T500 = _text(500)
REASON = _text(500, 3)
ID = Annotated[StrictInt, Field(ge=1, le=MAX_ID)]
AMOUNT = Annotated[StrictInt, Field(ge=1, le=MAX_AMOUNT_MINOR)]
CENTI = Annotated[StrictInt, Field(ge=1, le=10**10)]
DAY = Annotated[date, BeforeValidator(_iso_date_only), Field(ge=MIN_DATE, le=MAX_DATE)]
CURRENCY = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class Body(BaseModel):
    """Base of every request body: unknown fields are a 422."""

    model_config = ConfigDict(extra="forbid")


class RejectBody(Body):
    reason: REASON


class DocRef(BaseModel):
    id: int
    number: str


class CounterpartyRef(BaseModel):
    type: Literal["supplier", "contractor", "customer"]
    id: int
    code: str
    name: str


def centi_text(value: int | None) -> str | None:
    """Hundredths as a decimal string with 2 dp (16000 -> "160.00")."""
    if value is None:
        return None
    sign = "-" if value < 0 else ""
    return f"{sign}{abs(value) // 100}.{abs(value) % 100:02d}"
