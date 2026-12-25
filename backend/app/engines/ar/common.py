"""Small helpers shared by the AR engine modules: input parsing, audit rows, period check."""

import json
import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.ledger.service import _find_period
from app.models import AuditLog, Company, Currency, User

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}\Z")


def err(code: str, message: str, http_status: int = 422, **extra) -> DocumentError:
    return DocumentError(code, message, http_status, extra)


def require_user(session: Session, user_id: int) -> int:
    if (
        isinstance(user_id, bool)
        or not isinstance(user_id, int)
        or session.get(User, user_id) is None
    ):
        raise err("unknown_user", f"User {user_id!r} does not exist.")
    return user_id


def get_company(session: Session, data: Mapping) -> Company:
    """The company named by `company_id` (or `company`, a code such as MCUK)."""
    company = None
    if data.get("company_id") is not None:
        value = data["company_id"]
        company = None if isinstance(value, bool) else session.get(Company, value)
    elif data.get("company"):
        company = session.scalars(select(Company).where(Company.code == data["company"])).first()
    if company is None:
        raise err("not_found", "Company not found.", 404)
    return company


def as_date(value: object, field: str, *, required: bool = True) -> date | None:
    if value is None:
        if required:
            raise err("invalid_date", f"{field} is required.")
        return None
    if isinstance(value, date) and not hasattr(value, "hour"):
        return value
    if isinstance(value, str) and _ISO_DATE.match(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise err("invalid_date", f"{field} must be a date (YYYY-MM-DD).")


def as_int(value: object, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise err(
            "invalid_amount" if field.endswith("_minor") else "invalid_number_value",
            f"{field} must be a whole number between {minimum} and {maximum}.",
        )
    return value


def as_text(value: object, field: str, *, minimum: int = 1, maximum: int, required: bool = True):
    if value is None or (isinstance(value, str) and not value.strip() and not required):
        if required:
            raise err("invalid_text", f"{field} is required.")
        return None
    if not isinstance(value, str):
        raise err("invalid_text", f"{field} must be text.")
    stripped = value.strip()
    if not minimum <= len(stripped) <= maximum:
        raise err("invalid_text", f"{field} must be {minimum} to {maximum} characters.")
    return stripped


def as_percent(value: object, field: str = "retention_rate") -> str:
    """A percentage as text with at most 2 dp between 0 and 20 (the stored form)."""
    if isinstance(value, bool) or isinstance(value, float):
        raise err(
            "invalid_retention_rate", f"{field} must be text such as '5' or '5.50', not a float."
        )
    if isinstance(value, Decimal):
        text = format(value, "f")
    elif isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        raise err("invalid_retention_rate", f"{field} must be text such as '5' or '5.50'.")
    if not re.fullmatch(r"\d{1,2}(\.\d{1,2})?", text) or Decimal(text) > 20:
        raise err(
            "invalid_retention_rate",
            f"{field} must be between 0 and 20 with at most 2 decimal places, got {text!r}.",
        )
    return text


def require_currency(session: Session, code: object, field: str = "currency_code") -> str:
    currency = session.get(Currency, code) if isinstance(code, str) else None
    if currency is None or not currency.is_active:
        raise err("unknown_currency", f"{field} {code!r} is not an active currency.")
    return currency.code


def require_open_period(session: Session, company_id: int, on: date) -> None:
    period = _find_period(session, company_id, on)
    if period is None:
        raise err("period_not_found", f"No financial period exists for {on.isoformat()}.")
    if period.status != "open":
        raise err(
            "period_not_open",
            f"Period {period.name} is {period.status}; the document date {on.isoformat()} "
            "needs an open period.",
            409,
            period=period.name,
        )


def audit(
    session: Session,
    user_id: int,
    company_id: int,
    entity_type: str,
    entity_id: int,
    verb: str,
    **detail: object,
) -> None:
    session.add(
        AuditLog(
            actor_user_id=user_id,
            company_id=company_id,
            action=f"{entity_type}.{verb}",
            entity_type=entity_type,
            entity_id=str(entity_id),
            detail_json=json.dumps(detail, sort_keys=True, default=str),
        )
    )


def invalid_status(kind: str, status: str, needed: str) -> DocumentError:
    return err(
        "invalid_status",
        f"The {kind} is {status}; it must be {needed} for this action.",
        409,
        status=status,
    )


def segregation(message: str) -> DocumentError:
    return err("segregation_of_duties", message, 403)
