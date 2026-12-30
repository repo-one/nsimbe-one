"""Audit log schemas (Day 9, AC3). Rows are insert-only; the viewer filters and exports them."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.schemas.assurance_common import Actions, UserRef


class AuditRow(BaseModel):
    id: int
    occurred_at: datetime
    actor: UserRef | None
    company_id: int | None
    action: str
    entity_type: str
    entity_id: str | None
    detail: dict[str, Any] | None


class AuditPage(BaseModel):
    items: list[AuditRow]
    total: int
    limit: int
    offset: int
    allowed_actions: Actions


class TrailPage(BaseModel):
    entity_type: str
    entity_id: str
    items: list[AuditRow]
    total: int
