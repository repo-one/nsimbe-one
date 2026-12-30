"""Compliance calendar (Day 9, AC6): list occurrences and complete one.

Needs `compliance.read` in the company to read and `compliance.complete` to complete an item with a
reference or an evidence attachment of the same company. The month-end close item follows the
period status (read live) and is never completed by hand. Deadlines are illustrative.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.engines.assurance import compliance as engine
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas.compliance import ComplianceComplete
from app.services.assurance_common import held
from app.services.documents import Users, check_range, require_any, run
from app.services.errors import not_found
from app.services.settings import get_demo_date

LABELS = [
    "Illustrative deadlines — not legal advice. Only filing dates are listed: VAT, CIS and "
    "corporation tax figures are out of scope.",
    "The month-end close item is read live from the period status.",
]


def _view(access: AccessContext, users: Users, item: dict) -> dict:
    can = item["can_complete"] and codes.COMPLIANCE_COMPLETE in held(access, item["company_id"])
    return {
        **{k: v for k, v in item.items() if k not in ("completed_by", "can_complete")},
        "completed_by": users.ref(item["completed_by"]),
        "allowed_actions": ["complete"] if can else [],
    }


def list_calendar(
    db: Session,
    access: AccessContext,
    company_id: int,
    date_from: date | None,
    date_to: date | None,
    status: str | None,
) -> dict:
    require_any(access, company_id, codes.COMPLIANCE_READ)
    check_range(date_from, date_to)
    rows = run(db, lambda: engine.list_calendar(db, [company_id], date_from, date_to, status))
    users = Users(db)
    return {
        "items": [_view(access, users, row) for row in rows],
        "total": len(rows),
        "demo_date": get_demo_date(db),
        "labels": LABELS,
    }


def complete(db: Session, access: AccessContext, item_id: int, body: ComplianceComplete) -> dict:
    company_id = run(db, lambda: engine.item_company_id(db, item_id))
    require_any(access, company_id, codes.COMPLIANCE_COMPLETE)
    run(
        db,
        lambda: engine.complete_item(
            db,
            access.user.id,
            item_id,
            reference=body.reference,
            attachment_id=body.attachment_id,
        ),
    )
    rows = engine.list_calendar(db, [company_id], None, None)
    item = next((r for r in rows if r["id"] == item_id), None)
    if item is None:
        raise not_found()
    return _view(access, Users(db), item)
