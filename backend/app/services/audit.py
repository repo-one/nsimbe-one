"""Audit log viewer, entity trail and CSV export (Day 9, AC3).

The caller sees the rows of the companies where they hold `audit.read` (`audit.export` for the
export); rows that belong to no company (logins, backups) are added for the auditor and the system
administrator only. A `company_id` filter narrows to that one company (404 when inaccessible, 403
without the permission). The export writes an `audit_log.exported` audit row (after the file is
built, so it is not in the file). Nothing here changes an audit row: the table is insert-only.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.engines.audit import log as engine
from app.models import AuditLog
from app.permissions import codes
from app.permissions.access import AccessContext
from app.services.assurance_common import (
    companies_with,
    parse_json,
    sees_unscoped_audit_rows,
)
from app.services.documents import Users, check_range, require_any, run
from app.services.errors import forbidden

EXPORT_ROW_LIMIT = 100_000


def _scope(access: AccessContext, company_id: int | None, permission: str):
    """(company ids the caller may read, include rows with no company)."""
    if company_id is not None:
        require_any(access, company_id, permission)
        return [company_id], False
    companies = companies_with(access, permission)
    if not companies:
        raise forbidden()
    return companies, sees_unscoped_audit_rows(access)


def row_view(users: Users, row: AuditLog) -> dict:
    detail = parse_json(row.detail_json)
    return {
        "id": row.id,
        "occurred_at": row.occurred_at,
        "actor": users.ref(row.actor_user_id),
        "company_id": row.company_id,
        "action": row.action,
        "entity_type": row.entity_type,
        "entity_id": row.entity_id,
        "detail": detail if isinstance(detail, dict) else None,
    }


def list_rows(
    db: Session,
    access: AccessContext,
    *,
    company_id: int | None,
    user_id: int | None,
    action: str | None,
    entity_type: str | None,
    entity_id: str | None,
    date_from: date | None,
    date_to: date | None,
    limit: int,
    offset: int,
) -> dict:
    check_range(date_from, date_to)
    companies, unscoped = _scope(access, company_id, codes.AUDIT_READ)
    rows, total = engine.query_audit_log(
        db,
        company_ids=companies,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        date_from=date_from,
        date_to=date_to,
        include_unscoped=unscoped,
        limit=limit,
        offset=offset,
    )
    users = Users(db)
    exportable = any(codes.AUDIT_EXPORT in access.permissions_for(c) for c in companies)
    return {
        "items": [row_view(users, row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
        "allowed_actions": ["export"] if exportable else [],
    }


def export_rows(
    db: Session,
    access: AccessContext,
    *,
    company_id: int | None,
    user_id: int | None,
    action: str | None,
    entity_type: str | None,
    entity_id: str | None,
    date_from: date | None,
    date_to: date | None,
) -> tuple[str, int, bool]:
    """(CSV text, rows in it, whether the file was cut at the row limit)."""
    check_range(date_from, date_to)
    companies, unscoped = _scope(access, company_id, codes.AUDIT_EXPORT)
    rows, total = engine.query_audit_log(
        db,
        company_ids=companies,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        date_from=date_from,
        date_to=date_to,
        include_unscoped=unscoped,
        limit=EXPORT_ROW_LIMIT,
        offset=0,
    )
    text = engine.export_csv(rows)

    def write():
        engine.record_audit_event(
            db,
            actor_user_id=access.user.id,
            company_id=company_id,
            action="audit_log.exported",
            entity_type="audit_log",
            entity_id=None,
            detail={
                "rows": len(rows),
                "total_matching": total,
                "company_id": company_id,
                "user_id": user_id,
                "action": action,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "date_from": date_from.isoformat() if date_from else None,
                "date_to": date_to.isoformat() if date_to else None,
            },
        )

    run(db, write)
    return text, len(rows), total > len(rows)


def trail(
    db: Session,
    access: AccessContext,
    entity_type: str,
    entity_id: str,
    company_id: int | None,
) -> dict:
    """Every audit row of one entity, oldest first, restricted to what the caller may see."""
    companies, unscoped = _scope(access, company_id, codes.AUDIT_READ)
    allowed = set(companies)
    users = Users(db)
    items = [
        row_view(users, row)
        for row in engine.entity_trail(db, entity_type, entity_id)
        if (row.company_id in allowed) or (row.company_id is None and unscoped)
    ]
    return {
        "entity_type": entity_type,
        "entity_id": entity_id,
        "items": items,
        "total": len(items),
    }
