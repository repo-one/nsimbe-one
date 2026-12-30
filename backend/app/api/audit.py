"""Audit log viewer, entity trail and CSV export (Day 9)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED
from app.api.params import Limit, Offset, OptionalDate, OptionalId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import audit as schemas
from app.schemas.gl import MAX_ID
from app.services import audit as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
OptionalCompany = Annotated[
    int | None, Query(ge=1, le=MAX_ID, description="Limit to one company (optional).")
]
ActionParam = Annotated[str | None, Query(max_length=60, description="Exact action name.")]
EntityType = Annotated[str | None, Query(max_length=60)]
EntityId = Annotated[str | None, Query(max_length=60)]
CSV_RESPONSE = {
    200: {"description": "The CSV file.", "content": {"text/csv": {"schema": {"type": "string"}}}}
}
Scope = (
    " The caller sees the rows of the companies where they hold the permission; rows with no "
    "company (logins, backups) are added for the auditor and the system administrator only. "
    "The table is insert-only."
)


@router.get(
    "/audit-logs",
    response_model=schemas.AuditPage,
    tags=["audit"],
    summary="The audit log, filtered, newest first",
    description="Needs `audit.read` (in `company_id` when given, else in at least one company)."
    " Filters: company, user, exact action, entity type and id, date range (inclusive days). "
    "`allowed_actions`: `export` for an `audit.export` holder." + Scope,
    responses=PROTECTED,
)
def list_audit_logs(
    company_id: OptionalCompany = None,
    user_id: OptionalId = None,
    action: ActionParam = None,
    entity_type: EntityType = None,
    entity_id: EntityId = None,
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    limit: Limit = 50,
    offset: Offset = 0,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_rows(
        db,
        access,
        company_id=company_id,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/audit-logs/export",
    response_class=Response,
    tags=["audit"],
    summary="Export the filtered audit log as CSV",
    description="Needs `audit.export`. The same filters as the viewer, without paging (at most "
    "100,000 rows; `X-Row-Count` and `X-Truncated` say what the file holds). Cells a spreadsheet "
    "could read as a formula are prefixed with an apostrophe. Writes an `audit_log.exported` "
    "audit row." + Scope,
    responses={**PROTECTED, **CSV_RESPONSE},
)
def export_audit_logs(
    company_id: OptionalCompany = None,
    user_id: OptionalId = None,
    action: ActionParam = None,
    entity_type: EntityType = None,
    entity_id: EntityId = None,
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    text, rows, truncated = service.export_rows(
        db,
        access,
        company_id=company_id,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        date_from=date_from,
        date_to=date_to,
    )
    return Response(
        content=text,
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="audit-log.csv"',
            "X-Content-Type-Options": "nosniff",
            "X-Row-Count": str(rows),
            "X-Truncated": "true" if truncated else "false",
        },
    )


@router.get(
    "/audit-trail",
    response_model=schemas.TrailPage,
    tags=["audit"],
    summary="Everything that happened to one record, oldest first",
    description="Needs `audit.read`. `entity_type` and `entity_id` name the record (for example "
    "`financial_period` and a period id, `journal_header` and a journal id): every audit row of "
    "it in the order the actions happened, with the actor." + Scope,
    responses=PROTECTED,
)
def audit_trail(
    entity_type: Annotated[str, Query(min_length=1, max_length=60)],
    entity_id: Annotated[str, Query(min_length=1, max_length=60)],
    company_id: OptionalCompany = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.trail(db, access, entity_type, entity_id, company_id)
