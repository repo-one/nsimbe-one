"""Helpers shared by the treasury engines: errors, input parsing, audit rows, numbering.

Reuses the AR engine's input parsers (`as_int`, `as_date`, `as_text`, `require_user`,
`require_currency`, `require_open_period`) so a refusal reads the same on every screen. Nothing here
commits; the caller owns the transaction.
"""

import json
from collections.abc import Iterable
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.ar.common import (
    as_date,
    as_int,
    as_text,
    err,
    get_company,
    require_currency,
    require_open_period,
    require_user,
)
from app.engines.errors import DocumentError
from app.engines.ledger.service import ENTITY_PREFIXES
from app.models import AuditLog, ChartOfAccount, Company

__all__ = [
    "MAX_AMOUNT_MINOR",
    "MAX_REASON",
    "MIN_REASON",
    "DocumentError",
    "as_date",
    "as_int",
    "as_text",
    "audit",
    "clean_reason",
    "company_prefix",
    "err",
    "get_company",
    "gl_code",
    "next_sequence",
    "require_currency",
    "require_open_period",
    "require_user",
]

MAX_AMOUNT_MINOR = 10**13
MIN_REASON, MAX_REASON = 5, 500


def company_prefix(company: Company) -> str:
    """The number prefix of an entity (UK, EU, ME)."""
    try:
        return ENTITY_PREFIXES[company.code]
    except KeyError:
        raise err(
            "numbering_prefix_missing", f"No number prefix for company {company.code}.", 500
        ) from None


def gl_code(session: Session, account_id: int) -> str:
    """The chart-of-accounts code of an account id."""
    return session.scalars(select(ChartOfAccount.code).where(ChartOfAccount.id == account_id)).one()


def clean_reason(reason: object) -> str:
    """A rejection reason of 5 to 500 characters, else 422 `invalid_reason`."""
    text = reason.strip() if isinstance(reason, str) else ""
    if not MIN_REASON <= len(text) <= MAX_REASON:
        raise err(
            "invalid_reason", f"The reason must have {MIN_REASON} to {MAX_REASON} characters."
        )
    return text


def audit(
    session: Session,
    user_id: int,
    company_ids: Iterable[int],
    entity_type: str,
    entity_id: int,
    verb: str,
    **detail: object,
) -> None:
    """One audit row per company (`{entity_type}.{verb}`, e.g. `fx_transaction.prepared`)."""
    for company_id in company_ids:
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


def next_sequence(session: Session, column, prefix: str, width: int) -> str:
    """`prefix` + the next zero-padded number after the highest existing `column` value that
    starts with `prefix` (records are never deleted, so a number is never reused)."""
    highest = 0
    for number in session.scalars(select(column).where(column.like(f"{prefix}%"))):
        tail = number[len(prefix) :]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"{prefix}{highest + 1:0{width}d}"


def month_start(on: date) -> date:
    return on.replace(day=1)
