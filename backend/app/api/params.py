"""Query and path parameter types shared by the Day 3 routers (bounded, so no input reaches the
database unchecked)."""

from datetime import date
from typing import Annotated

from fastapi import Path, Query

from app.schemas.gl import MAX_DATE, MAX_ID, MIN_DATE

CompanyId = Annotated[int, Query(ge=1, le=MAX_ID, description="Company (required).")]
RowId = Annotated[int, Path(ge=1, le=MAX_ID)]
Limit = Annotated[int, Query(ge=1, le=200, description="Page size (default 50, max 200).")]
Offset = Annotated[int, Query(ge=0, le=10_000_000)]
Search = Annotated[
    str | None, Query(max_length=100, description="Number, party code or party name.")
]
OptionalDate = Annotated[date | None, Query(ge=MIN_DATE, le=MAX_DATE)]
RequiredDate = Annotated[date, Query(ge=MIN_DATE, le=MAX_DATE)]
OptionalId = Annotated[int | None, Query(ge=1, le=MAX_ID)]
