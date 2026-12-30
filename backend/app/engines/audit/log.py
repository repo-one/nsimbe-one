"""The audit log (Day 9, AC3): one writer for every Day 9 action and the queries over `audit_logs`.

`audit_logs` is insert-only (migration 0009 triggers). The older per-module `audit()` helpers keep
writing the same table; this module adds the common function and the read side:

- `record_audit_event`: adds and flushes one row, never commits;
- `query_audit_log`: filtered, newest first, with the total before paging;
- `entity_trail`: every row of one entity, oldest first (the order the actions happened in);
- `export_csv`: the rows as CSV text (stdlib `csv`; cells that a spreadsheet could read as a
  formula are prefixed with an apostrophe).
"""

import csv
import io
import json
from collections.abc import Iterable, Sequence
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import AuditLog

CSV_COLUMNS = (
    "id",
    "occurred_at",
    "actor_user_id",
    "company_id",
    "action",
    "entity_type",
    "entity_id",
    "detail_json",
)
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def record_audit_event(
    session: Session,
    *,
    actor_user_id: int | None,
    company_id: int | None,
    action: str,
    entity_type: str,
    entity_id: str | int | None,
    detail: dict | None = None,
) -> AuditLog:
    """Add and flush one `audit_logs` row. Never commits (the caller owns the transaction).

    `action` is `<area>.<verb>` (`period_close.attempted`, `control_test.signed_off`),
    `entity_type` the kind of thing acted on, `entity_id` its id (stored as text), `detail` any
    JSON-serialisable evidence (stored as `detail_json`, keys sorted)."""
    row = AuditLog(
        actor_user_id=actor_user_id,
        company_id=company_id,
        action=action,
        entity_type=entity_type,
        entity_id=None if entity_id is None else str(entity_id),
        detail_json=json.dumps(detail, sort_keys=True, default=str) if detail else None,
    )
    session.add(row)
    session.flush()
    return row


def query_audit_log(
    session: Session,
    *,
    company_ids: Iterable[int] | None,
    user_id: int | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_unscoped: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditLog], int]:
    """Rows newest first and the total that match before `limit` / `offset`.

    `company_ids` is the set of companies the caller may see (`None` = no company restriction).
    Rows without a company (logins and the like) are returned only when `include_unscoped` is
    true (the API sets it for AUDITOR and SYS_ADMIN). `date_from` / `date_to` are inclusive days
    of `occurred_at`."""
    conditions = []
    if company_ids is not None:
        scope = AuditLog.company_id.in_(list(company_ids))
        conditions.append(or_(scope, AuditLog.company_id.is_(None)) if include_unscoped else scope)
    if user_id is not None:
        conditions.append(AuditLog.actor_user_id == user_id)
    if action is not None:
        conditions.append(AuditLog.action == action)
    if entity_type is not None:
        conditions.append(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        conditions.append(AuditLog.entity_id == str(entity_id))
    if date_from is not None:
        conditions.append(AuditLog.occurred_at >= datetime.combine(date_from, time.min))
    if date_to is not None:
        conditions.append(
            AuditLog.occurred_at < datetime.combine(date_to + timedelta(days=1), time.min)
        )
    total = session.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    rows = session.scalars(
        select(AuditLog)
        .where(*conditions)
        .order_by(AuditLog.id.desc())
        .limit(max(0, limit))
        .offset(max(0, offset))
    ).all()
    return list(rows), int(total)


def entity_trail(session: Session, entity_type: str, entity_id: str | int) -> list[AuditLog]:
    """Every audit row of one entity in the order it was written (oldest first)."""
    return list(
        session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == entity_type, AuditLog.entity_id == str(entity_id))
            .order_by(AuditLog.id)
        ).all()
    )


def _safe_cell(value: object) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def export_csv(rows: Sequence[AuditLog]) -> str:
    """The rows as CSV text with a header line (RFC 4180 quoting, `\r\n` line ends)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        writer.writerow(
            [
                row.id,
                row.occurred_at.isoformat(sep=" ") if row.occurred_at else "",
                "" if row.actor_user_id is None else row.actor_user_id,
                "" if row.company_id is None else row.company_id,
                _safe_cell(row.action),
                _safe_cell(row.entity_type),
                _safe_cell(row.entity_id),
                _safe_cell(row.detail_json),
            ]
        )
    return buffer.getvalue()
