"""Backup schemas (Day 9, plan D12). A backup is `recoverable` only after a verified restore
(PART 8.3): `status_text` says so in words."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.assurance_common import Actions, UserRef


class BackupView(BaseModel):
    id: int
    file_name: str
    size_bytes: int
    sha256: str
    alembic_revision: str
    table_counts: dict[str, int]
    ledger_fingerprint: str
    created_by: UserRef
    created_at: datetime
    verify_status: Literal["not_verified", "verified", "failed"]
    verified_by: UserRef | None
    verified_at: datetime | None
    verify_detail: str | None
    recoverable: bool
    status_text: str
    allowed_actions: Actions


class BackupPage(BaseModel):
    items: list[BackupView]
    total: int
    allowed_actions: Actions
    labels: list[str]
