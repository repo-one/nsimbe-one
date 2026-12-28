"""Helpers shared by the project finance engines: loading, parsing, SoD, approve and reject.

Nothing here commits; the caller owns the transaction. Engines do not check permissions (the API
does) but they DO enforce segregation of duties (approver != preparer).
"""

from collections.abc import Mapping
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.projects.categories import BUDGET_CATEGORIES, COST_CATEGORIES
from app.engines.treasury._common import (
    MAX_AMOUNT_MINOR,
    DocumentError,
    as_date,
    as_int,
    as_text,
    audit,
    clean_reason,
    err,
    next_sequence,
    require_user,
)
from app.models import Company, FinancialPeriod, Project

__all__ = [
    "MAX_AMOUNT_MINOR",
    "DocumentError",
    "approve_record",
    "as_date",
    "as_int",
    "as_text",
    "audit",
    "clean_reason",
    "company_closed_period",
    "err",
    "load_project",
    "next_sequence",
    "parse_category_amounts",
    "reject_record",
    "require_user",
]


def load_project(session: Session, project_id: object) -> Project:
    project = None
    if isinstance(project_id, int) and not isinstance(project_id, bool):
        project = session.get(Project, project_id)
    if project is None:
        raise err("not_found", "Project not found.", 404)
    return project


def load_record(session: Session, model: type, record_id: object, label: str):
    record = None
    if isinstance(record_id, int) and not isinstance(record_id, bool):
        record = session.get(model, record_id)
    if record is None:
        raise err("not_found", f"{label} not found.", 404)
    return record


def parse_category_amounts(
    raw: object, *, label: str, allow_contingency: bool, minimum_total: int = 0
) -> dict[str, int]:
    """Category amounts from `{category: minor}` or `[{category, amount_minor}]` (no duplicates,
    amounts >= 0, whole minor units). Returns a dict (zero amounts kept)."""
    allowed = BUDGET_CATEGORIES if allow_contingency else COST_CATEGORIES
    pairs: list[tuple[object, object]]
    if isinstance(raw, Mapping):
        pairs = list(raw.items())
    elif isinstance(raw, list | tuple):
        pairs = []
        for item in raw:
            if not isinstance(item, Mapping):
                raise err("invalid_lines", f"{label}: each line must be an object.")
            pairs.append((item.get("category"), item.get("amount_minor")))
    else:
        raise err("invalid_lines", f"{label}: lines are required.")
    amounts: dict[str, int] = {}
    for category, amount in pairs:
        if category == "contingency" and not allow_contingency:
            raise err(
                "contingency_not_allowed",
                f"{label}: contingency is a budget and forecast category only.",
            )
        if category not in allowed:
            raise err(
                "invalid_category",
                f"{label}: category {category!r} must be one of {', '.join(allowed)}.",
            )
        if category in amounts:
            raise err("duplicate_category", f"{label}: category {category} appears twice.")
        amounts[category] = as_int(amount, f"{label} {category} amount_minor", 0, MAX_AMOUNT_MINOR)
    if not amounts:
        raise err("invalid_lines", f"{label}: at least one category line is required.")
    if sum(amounts.values()) < minimum_total:
        raise err("invalid_amount", f"{label}: the total must be at least {minimum_total}.")
    return amounts


def company_closed_period(session: Session, company_id: int, on: date) -> bool:
    period = session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == company_id,
            FinancialPeriod.start_date <= on,
            FinancialPeriod.end_date >= on,
        )
    ).first()
    return period is not None and period.status == "closed"


def require_pending(record, label: str) -> None:
    if record.status != "pending_approval":
        raise err(
            "invalid_status",
            f"The {label} is {record.status}; this action needs pending_approval.",
            409,
            status=record.status,
        )


def _require_other_user(record, user_id: int, label: str) -> None:
    if record.prepared_by_user_id == user_id:
        raise err(
            "segregation_of_duties",
            f"The {label} must be approved or rejected by a different user from the preparer.",
            403,
        )


def approve_record(
    session: Session, user_id: int, record, label: str, entity_type: str, **detail: object
):
    """Pending -> approved by a user other than the preparer, with its audit row."""
    require_user(session, user_id)
    require_pending(record, label)
    _require_other_user(record, user_id, label)
    record.status = "approved"
    record.approved_by_user_id = user_id
    record.approved_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        [company_of(session, record)],
        entity_type,
        record.id,
        "approved",
        **detail,
    )
    return record


def reject_record(
    session: Session, user_id: int, record, reason: object, label: str, entity_type: str
):
    """Pending -> rejected by a user other than the preparer, with a 5-500 character reason."""
    require_user(session, user_id)
    require_pending(record, label)
    _require_other_user(record, user_id, label)
    text = clean_reason(reason)
    record.status = "rejected"
    record.rejected_by_user_id = user_id
    record.rejected_at = utc_now()
    record.rejection_reason = text
    session.flush()
    audit(
        session,
        user_id,
        [company_of(session, record)],
        entity_type,
        record.id,
        "rejected",
        reason=text,
    )
    return record


def company_of(session: Session, record) -> int:
    project = session.get(Project, record.project_id)
    return project.company_id


def company_functional_currency(session: Session, company_id: int) -> str:
    return session.get(Company, company_id).functional_currency_code
