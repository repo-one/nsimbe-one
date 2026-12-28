"""Helpers shared by the Day 3 document services: transaction handling, per-company permission
checks, paging and search, user and journal references.

The AP, AR and contractor engines never commit. `run` owns the transaction: commit on success,
roll back on any error (payment batch release relies on that for all-or-nothing), and commit then
raise when an engine marks an error `state_changed` (as the Day 2 journal workflow does).
"""

import unicodedata
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.engines.errors import DocumentError
from app.engines.ledger.service import JournalError
from app.models import BankAccount, ChartOfAccount, JournalHeader, User
from app.permissions.access import AccessContext
from app.schemas.gl import JournalLink, UserRef
from app.services.errors import ApiError, forbidden, not_found


def run[T](db: Session, action: Callable[[], T]) -> T:
    """Run an engine action under the transaction contract and map its errors to the envelope."""
    try:
        result = action()
    except (DocumentError, JournalError) as error:
        if error.state_changed:
            db.commit()
        else:
            db.rollback()
        raise ApiError(
            error.http_status,
            error.code,
            error.message,
            jsonable_encoder(error.extra) if error.extra else None,
        ) from error
    except IntegrityError as error:
        db.rollback()
        raise ApiError(
            409, "conflict", "The change conflicts with existing data; reload and try again."
        ) from error
    except BaseException:
        db.rollback()
        raise
    db.commit()
    return result


# --- permissions --------------------------------------------------------------------------


def require_company(access: AccessContext, company_id: int) -> None:
    """Inaccessible (or unknown) company -> 404, indistinguishable from a missing one."""
    if not access.can_access(company_id):
        raise not_found()


def require_any(access: AccessContext, company_id: int, *codes: str) -> None:
    """404 for an inaccessible company; 403 unless the caller holds one of `codes` there."""
    require_company(access, company_id)
    held = access.permissions_for(company_id)
    if not any(code in held for code in codes):
        raise forbidden()


def holds(access: AccessContext, company_id: int, code: str) -> bool:
    return code in access.permissions_for(company_id)


def load_row(db: Session, access: AccessContext, model: Any, row_id: int, *codes: str) -> Any:
    """The row, or 404 (missing / other company), or 403 (no permission in its company)."""
    row = db.get(model, row_id)
    if row is None:
        raise not_found()
    require_any(access, row.company_id, *codes)
    return row


def require_owner(access: AccessContext, owner_user_id: int) -> None:
    """Only the user who prepared / recorded / created a draft may change or submit it."""
    if access.user.id != owner_user_id:
        raise forbidden()


# --- lists --------------------------------------------------------------------------------


def clean_search(search: str | None) -> str | None:
    if search is None:
        return None
    search = search.strip()
    if any(unicodedata.category(char) == "Cc" for char in search):
        raise ApiError(422, "invalid_search", "The search text contains control characters.")
    return search or None


def like(column: Any, search: str) -> ColumnElement[bool]:
    escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return column.ilike(f"%{escaped}%", escape="\\")


def paginate(
    db: Session, stmt: Select, order_by: Sequence[Any], limit: int, offset: int
) -> tuple[list[Any], int]:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = list(db.scalars(stmt.order_by(*order_by).limit(limit).offset(offset)))
    return rows, total


def check_range(date_from: date | None, date_to: date | None) -> None:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise ApiError(422, "invalid_date_range", "date_from must not be after date_to.")


# --- references ---------------------------------------------------------------------------


class Users:
    """User references by id, cached for one request."""

    def __init__(self, db: Session) -> None:
        self._db = db
        self._cache: dict[int, UserRef] = {}

    def ref(self, user_id: int | None) -> UserRef | None:
        if user_id is None:
            return None
        if user_id not in self._cache:
            user = self._db.get(User, user_id)
            self._cache[user_id] = UserRef(
                id=user.id, full_name=user.full_name, job_title=user.job_title
            )
        return self._cache[user_id]

    def need(self, user_id: int) -> UserRef:
        found = self.ref(user_id)
        assert found is not None
        return found


def journal_link(db: Session, journal_id: int | None) -> JournalLink | None:
    if journal_id is None:
        return None
    journal = db.get(JournalHeader, journal_id)
    return JournalLink(id=journal.id, journal_number=journal.journal_number)


def bank_fields(db: Session, bank_account_id: int) -> dict[str, Any]:
    """The `BankAccountFields` of a payment batch or receipt (Day 5): the bank account's own code,
    its GL account code, name and currency."""
    bank = db.get(BankAccount, bank_account_id)
    return {
        "bank_account_id": bank.id,
        "bank_account_code": bank.code,
        "bank_gl_account_code": db.get(ChartOfAccount, bank.gl_account_id).code,
        "bank_account_name": bank.name,
        "bank_account_currency": bank.currency_code,
    }


def fx_direction(realised_fx_minor: int) -> str:
    """Realised FX is signed, positive = gain (CONVENTIONS section 5)."""
    if realised_fx_minor > 0:
        return "gain"
    return "loss" if realised_fx_minor < 0 else "none"


def changes(body: Any, nullable: Sequence[str] = ()) -> dict[str, Any]:
    """The fields the client sent; an explicit null counts only for the `nullable` fields."""
    return {
        key: value
        for key, value in body.model_dump(exclude_unset=True).items()
        if value is not None or key in nullable
    }


def require_unchanged(body: Any, row: Any, *fields: str) -> None:
    """Fields that cannot change may be echoed back, but not altered (422 immutable_field)."""
    for field in fields:
        value = getattr(body, field, None)
        if value is not None and value != getattr(row, field):
            raise ApiError(422, "immutable_field", f"{field} cannot be changed.")


def reject_guard(access: AccessContext, row: Any, owner_user_id: int, pending: str) -> None:
    """The user who prepared a document cannot reject it either (403 segregation_of_duties)."""
    if row.status == pending and owner_user_id == access.user.id:
        raise ApiError(
            403, "segregation_of_duties", "The approver must be a different user from the preparer."
        )
