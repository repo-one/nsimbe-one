"""The compliance calendar (Day 9, AC6): list occurrences with a status computed against the demo
date, and complete an item with a reference or an evidence file.

Status of an occurrence, against the demo date D (system setting `demo.date`, or `as_of`):
`completed` (a person completed it, or - for the internal month-end close - its period is
closed), `overdue` (open and due before D), `due` (open and due within 7 days of D, inclusive),
else `upcoming`.

The month-end close item is never completed by hand: its status is READ LIVE from the
`financial_periods` row its label (`YYYY-MM`) names, and `complete_item` refuses it with 409
`completed_by_period_close`. All deadlines are illustrative, not legal advice; the seeded data and
its rules are in `app.demo_data.compliance`. Callers own the transaction.
"""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.audit.log import record_audit_event
from app.engines.controls.evidence import require_attachment
from app.engines.errors import DocumentError
from app.models import (
    Company,
    ComplianceCalendar,
    ComplianceObligation,
    FinancialPeriod,
)
from app.services.settings import get_demo_date

MONTH_END_CODE = "MONTH_END_CLOSE"
DUE_WINDOW_DAYS = 7
STATUSES = ("upcoming", "due", "overdue", "completed")
ILLUSTRATIVE_LABEL = "Illustrative deadline — not legal advice"


def _error(code: str, message: str, http_status: int) -> DocumentError:
    return DocumentError(code, message, http_status)


def _period_for(session: Session, company_id: int, label: str) -> FinancialPeriod | None:
    """The period of the company whose start date is the first of the `YYYY-MM` label."""
    try:
        year, month = (int(part) for part in label.split("-"))
        start = date(year, month, 1)
    except ValueError:
        return None
    return session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == company_id, FinancialPeriod.start_date == start
        )
    ).first()


def _status(due_date: date, completed: bool, today: date) -> str:
    if completed:
        return "completed"
    if due_date < today:
        return "overdue"
    if due_date <= today + timedelta(days=DUE_WINDOW_DAYS):
        return "due"
    return "upcoming"


def _item(
    session: Session,
    row: ComplianceCalendar,
    obligation: ComplianceObligation,
    company_code: str,
    today: date,
) -> dict:
    live = obligation.code == MONTH_END_CODE
    completed = row.status == "completed"
    completed_at = row.completed_at
    completed_by = row.completed_by
    reference = row.reference
    period_status = None
    if live:
        period = _period_for(session, row.company_id, row.period_label)
        period_status = period.status if period else None
        completed = period_status == "closed"
        completed_at = period.closed_at if completed else None
        completed_by = None
        reference = f"Period {period.name} closed" if completed else None
    return {
        "id": row.id,
        "company_id": row.company_id,
        "company_code": company_code,
        "obligation_id": obligation.id,
        "obligation_code": obligation.code,
        "name": obligation.name,
        "authority": obligation.authority,
        "frequency": obligation.frequency,
        "due_rule": obligation.due_rule,
        "owner_role_code": obligation.owner_role_code,
        "note": obligation.note,
        "period_label": row.period_label,
        "due_date": row.due_date,
        "status": _status(row.due_date, completed, today),
        "days_until_due": (row.due_date - today).days,
        "completed_by": completed_by,
        "completed_at": completed_at,
        "reference": reference,
        "attachment_id": row.attachment_id,
        "read_live_from_period": live,
        "period_status": period_status,
        "can_complete": not live and row.status == "open",
        "illustrative": True,
    }


def list_calendar(
    session: Session,
    company_ids: list[int] | None,
    date_from: date | None,
    date_to: date | None,
    status: str | None = None,
    *,
    as_of: date | None = None,
) -> list[dict]:
    """Occurrences of the given companies (None = all) due from `date_from` to `date_to`
    (inclusive; None = open ended), oldest due date first, optionally one computed status."""
    if status is not None and status not in STATUSES:
        raise _error("validation_error", f"Status must be one of {', '.join(STATUSES)}.", 422)
    today = as_of if as_of is not None else get_demo_date(session)
    query = (
        select(ComplianceCalendar, ComplianceObligation, Company.code)
        .join(ComplianceObligation, ComplianceObligation.id == ComplianceCalendar.obligation_id)
        .join(Company, Company.id == ComplianceCalendar.company_id)
        .order_by(
            ComplianceCalendar.due_date,
            Company.code,
            ComplianceObligation.code,
            ComplianceCalendar.id,
        )
    )
    if company_ids is not None:
        query = query.where(ComplianceCalendar.company_id.in_(list(company_ids)))
    if date_from is not None:
        query = query.where(ComplianceCalendar.due_date >= date_from)
    if date_to is not None:
        query = query.where(ComplianceCalendar.due_date <= date_to)
    items = [_item(session, *row, today) for row in session.execute(query).all()]
    return [item for item in items if status is None or item["status"] == status]


def item_company_id(session: Session, item_id: int) -> int:
    """The company of an occurrence (for the API's per-company permission check)."""
    row = session.get(ComplianceCalendar, item_id)
    if row is None:
        raise _error("not_found", "Compliance item not found.", 404)
    return row.company_id


def complete_item(
    session: Session,
    user_id: int,
    item_id: int,
    *,
    reference: str | None = None,
    attachment_id: int | None = None,
) -> ComplianceCalendar:
    """Complete an open occurrence with a reference (for example a submission receipt number)
    and/or an evidence attachment of the same company. The month-end close is refused (409
    `completed_by_period_close`): it follows the period status."""
    row = session.get(ComplianceCalendar, item_id)
    if row is None:
        raise _error("not_found", "Compliance item not found.", 404)
    obligation = session.get(ComplianceObligation, row.obligation_id)
    if obligation.code == MONTH_END_CODE:
        raise _error(
            "completed_by_period_close",
            "The month-end close item is completed by closing the period, not by hand.",
            409,
        )
    if row.status != "open":
        raise _error("invalid_status", "This item is already completed.", 409)
    reference = reference.strip() if isinstance(reference, str) else None
    if not reference and attachment_id is None:
        raise _error(
            "validation_error", "Give a reference or attach evidence to complete the item.", 422
        )
    if attachment_id is not None:
        require_attachment(session, attachment_id, row.company_id)
    row.status = "completed"
    row.completed_by = user_id
    row.completed_at = utc_now()
    row.reference = reference or None
    row.attachment_id = attachment_id
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=row.company_id,
        action="compliance_item.completed",
        entity_type="compliance_item",
        entity_id=row.id,
        detail={
            "obligation": obligation.code,
            "period_label": row.period_label,
            "due_date": row.due_date.isoformat(),
            "reference": row.reference,
            "attachment_id": attachment_id,
        },
    )
    return row
