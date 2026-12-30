"""Building blocks shared by the Day 9 schemas (audit, controls, close, findings, compliance,
access, backups, attachments).

Request text is bounded (422 beyond the limit) and may not hold control characters, except that
the long free-text fields (descriptions, steps, comments) keep their line breaks and tabs.
"""

import unicodedata
from typing import Annotated, Any

from pydantic import AfterValidator, StringConstraints

from app.schemas.documents import DAY, ID, REASON, T20, T100, T200, T500, Body
from app.schemas.gl import UserRef

__all__ = [
    "COMMENT",
    "DAY",
    "ID",
    "LONG_TEXT",
    "REASON",
    "REFERENCE",
    "STEPS",
    "T20",
    "T100",
    "T200",
    "T500",
    "TITLE",
    "Actions",
    "Body",
    "Json",
    "UserRef",
]

MAX_TITLE = 200
MAX_REFERENCE = 100
MAX_LONG_TEXT = 2000
MAX_COMMENT = 1000

Json = dict[str, Any]
Actions = list[str]


def _no_control_keep_lines(value: str) -> str:
    if any(unicodedata.category(c) == "Cc" and c not in "\n\r\t" for c in value):
        raise ValueError("control characters are not allowed")
    return value


def _long(maximum: int, minimum: int = 1):
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=minimum, max_length=maximum),
        AfterValidator(_no_control_keep_lines),
    ]


TITLE = _long(MAX_TITLE)
REFERENCE = _long(MAX_REFERENCE)
LONG_TEXT = _long(MAX_LONG_TEXT)  # descriptions, recommendations, samples, completion notes
STEPS = _long(MAX_LONG_TEXT)
COMMENT = _long(MAX_COMMENT)
