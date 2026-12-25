"""Helpers shared by the AP engine modules: errors, audit rows, periods, input parsing.

Every public engine function takes a SQLAlchemy session and a user id, never commits, never rolls
back and raises `DocumentError` before it changes anything it cannot undo in the caller's
transaction (see the contract at the top of `engines/ledger/service.py`).
"""

import json
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.ledger.service import JournalError, _find_period
from app.engines.ledger.subledger import post_subledger_journal
from app.models import (
    AuditLog,
    ChartOfAccount,
    Company,
    Contractor,
    Project,
    Supplier,
)

MAX_AMOUNT_MINOR = 10**13
MAX_QUANTITY_CENTI = 10**10
MAX_DOCUMENT_LINES = 100
LINE_ACCOUNT_TYPES = ("cost_of_sales", "expense")
INVOICE_ACCOUNT_TYPES = ("cost_of_sales", "expense", "asset")
BANK_ACCOUNT_PREFIX = "10"


def err(code: str, message: str, http_status: int = 422, **extra: Any) -> DocumentError:
    return DocumentError(code, message, http_status, extra)


def audit(
    session: Session,
    user_id: int,
    company_id: int,
    entity_type: str,
    entity_id: int,
    verb: str,
    **detail: Any,
) -> None:
    """One audit_logs row: entity_type = document type, action = `{type}.{verb}`."""
    session.add(
        AuditLog(
            actor_user_id=user_id,
            company_id=company_id,
            action=f"{entity_type}.{verb}",
            entity_type=entity_type,
            entity_id=str(entity_id),
            detail_json=json.dumps(detail, sort_keys=True, default=str) if detail else None,
        )
    )


def as_date(value: Any, label: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise err("invalid_date", f"{label} must be a date (YYYY-MM-DD).")


def as_int(value: Any, label: str, *, minimum: int = 1, maximum: int = MAX_AMOUNT_MINOR) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise err("invalid_amount", f"{label} must be a whole number.")
    if not minimum <= value <= maximum:
        raise err("invalid_amount", f"{label} must be between {minimum} and {maximum}.")
    return value


def clean_text(value: Any, label: str, maximum: int, *, required: bool = True) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise err("invalid_text", f"{label} is required.")
        return None
    if not isinstance(value, str):
        raise err("invalid_text", f"{label} must be text.")
    value = value.strip()
    if len(value) > maximum:
        raise err("invalid_text", f"{label} must be at most {maximum} characters.")
    return value


def reason_text(reason: Any) -> str:
    return clean_text(reason, "A reason", 500)  # type: ignore[return-value]


def load(session: Session, model: type, row_id: int, label: str):
    row = session.get(model, row_id)
    if row is None:
        raise err("not_found", f"{label} not found.", 404)
    return row


def get_company(session: Session, company_id: Any) -> Company:
    if isinstance(company_id, bool) or not isinstance(company_id, int):
        raise err("invalid_company", "company_id is required.")
    return load(session, Company, company_id, "Company")


def require_status(document: Any, label: str, *allowed: str) -> None:
    if document.status not in allowed:
        raise err(
            "invalid_status",
            f"The {label} is {document.status}; this action needs {' or '.join(allowed)}.",
            409,
            status=document.status,
        )


def require_different_user(user_id: int, other_user_id: int | None, message: str) -> None:
    if other_user_id is not None and user_id == other_user_id:
        raise err("segregation_of_duties", message, 403)


def require_open_period(session: Session, company_id: int, on: date) -> None:
    """409 `period_not_open` unless the period holding `on` is open (422 when none exists)."""
    period = _find_period(session, company_id, on)
    if period is None:
        raise err("period_not_found", f"No financial period exists for {on.isoformat()}.")
    if period.status != "open":
        raise err(
            "period_not_open",
            f"Period {period.name} is {period.status}; the date {on.isoformat()} is not postable.",
            409,
            period=period.name,
            period_status=period.status,
        )


def resolve_account(
    session: Session, code: Any, types: tuple[str, ...], label: str = "Account"
) -> ChartOfAccount:
    account = session.scalars(select(ChartOfAccount).where(ChartOfAccount.code == code)).first()
    if account is None:
        raise err("unknown_account", f"{label} {code!r} does not exist.")
    if not account.is_active:
        raise err("inactive_account", f"{label} {code} is inactive.")
    if (
        account.account_type not in types
        or account.control_type is not None
        or account.code.startswith(BANK_ACCOUNT_PREFIX)
    ):
        raise err(
            "invalid_account",
            f"{label} {code} ({account.account_type}) cannot be used here; "
            f"allowed account types: {', '.join(types)}.",
        )
    return account


def resolve_project(session: Session, code: Any, company_id: int) -> Project | None:
    if code is None or code == "":
        return None
    project = session.scalars(select(Project).where(Project.code == code)).first()
    if project is None:
        raise err("unknown_project", f"Project {code!r} does not exist.")
    if project.company_id != company_id:
        raise err("project_wrong_company", f"Project {code} belongs to another company.")
    return project


def party_by_code(session: Session, company_id: int, code: Any) -> Supplier | Contractor:
    """The supplier or contractor with this code in this company (the prefix says which)."""
    if not isinstance(code, str) or code[:4] not in ("SUP-", "CON-"):
        raise err(
            "invalid_party_code",
            f"Counterparty code {code!r} must be a supplier (SUP-..) or contractor (CON-..) code.",
        )
    model = Supplier if code.startswith("SUP-") else Contractor
    party = session.scalars(
        select(model).where(model.code == code, model.company_id == company_id)
    ).first()
    if party is None:
        raise err(
            "unknown_counterparty", f"{code} does not exist as a supplier or contractor here."
        )
    return party


def counterparty_type(party: Supplier | Contractor) -> str:
    return "supplier" if isinstance(party, Supplier) else "contractor"


def line_value(quantity_centi: int, unit_price_minor: int) -> int:
    """HALF_UP(quantity_centi x unit_price_minor / 100), integer arithmetic (positive inputs)."""
    return (quantity_centi * unit_price_minor + 50) // 100


def post_journal(session: Session, **kwargs: Any):
    """`post_subledger_journal` with its JournalError mapped to DocumentError (same code/status)."""
    try:
        return post_subledger_journal(session, **kwargs)
    except JournalError as error:
        raise DocumentError(error.code, error.message, error.http_status, error.extra) from error
