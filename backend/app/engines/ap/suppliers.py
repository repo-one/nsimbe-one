"""Supplier master data: create and update (codes unique group-wide, names unique per company)."""

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.ap._common import (
    as_int,
    audit,
    clean_text,
    err,
    get_company,
    load,
)
from app.engines.numbering import validate_party_code
from app.models import Currency, PurchaseOrder, Supplier, SupplierInvoice
from app.models.parties import SUPPLIER_TYPES

_COUNTRY = re.compile(r"^[A-Z]{2}\Z")
_IMMUTABLE = ("code", "company_id")


def _currency(session: Session, code: Any) -> str:
    currency = session.get(Currency, code) if isinstance(code, str) else None
    if currency is None:
        raise err("unknown_currency", f"Currency {code!r} does not exist.")
    if not currency.is_active:
        raise err("inactive_currency", f"Currency {code} is not active.")
    return currency.code


def _country(value: Any) -> str:
    country = clean_text(value, "Country code", 2)
    if not _COUNTRY.match(country or ""):
        raise err("invalid_country", "Country code must be 2 capital letters.")
    return country  # type: ignore[return-value]


def _supplier_type(value: Any) -> str:
    if value not in SUPPLIER_TYPES:
        raise err(
            "invalid_supplier_type", f"Supplier type must be one of {', '.join(SUPPLIER_TYPES)}."
        )
    return value


def _name_taken(session: Session, company_id: int, name: str, exclude_id: int | None) -> bool:
    query = select(Supplier.id).where(
        Supplier.company_id == company_id, func.lower(Supplier.name) == name.lower()
    )
    if exclude_id is not None:
        query = query.where(Supplier.id != exclude_id)
    return session.scalars(query).first() is not None


def create_supplier(session: Session, user_id: int, data: dict[str, Any]) -> Supplier:
    """Create a supplier. Needs company_id, code, name, country_code, currency_code and
    payment_terms_days (0-180); supplier_type defaults to `other`, is_active to True."""
    company = get_company(session, data.get("company_id"))
    code = validate_party_code(data.get("code"), "supplier")
    name = clean_text(data.get("name"), "Name", 200)
    if session.scalars(select(Supplier.id).where(Supplier.code == code)).first() is not None:
        raise err("duplicate_code", f"Supplier code {code} is already used.", 409)
    if _name_taken(session, company.id, name, None):  # type: ignore[arg-type]
        raise err("duplicate_name", f"A supplier named {name!r} already exists here.", 409)
    supplier = Supplier(
        company_id=company.id,
        code=code,
        name=name,
        country_code=_country(data.get("country_code")),
        currency_code=_currency(session, data.get("currency_code")),
        payment_terms_days=as_int(
            data.get("payment_terms_days"), "Payment terms", minimum=0, maximum=180
        ),
        supplier_type=_supplier_type(data.get("supplier_type", "other")),
        is_active=bool(data.get("is_active", True)),
    )
    session.add(supplier)
    session.flush()
    audit(session, user_id, company.id, "supplier", supplier.id, "created", code=code, name=name)
    return supplier


def update_supplier(
    session: Session, user_id: int, supplier_id: int, data: dict[str, Any]
) -> Supplier:
    """Change name, country, currency, terms, type or the active flag. Code and company are fixed;
    the currency is fixed once the supplier has a purchase order or invoice."""
    supplier = load(session, Supplier, supplier_id, "Supplier")
    for field in _IMMUTABLE:
        if field in data and data[field] != getattr(supplier, field):
            raise err("immutable_field", f"{field} cannot be changed.")
    changes: dict[str, Any] = {}
    if "name" in data:
        name = clean_text(data["name"], "Name", 200)
        if _name_taken(session, supplier.company_id, name, supplier.id):  # type: ignore[arg-type]
            raise err("duplicate_name", f"A supplier named {name!r} already exists here.", 409)
        changes["name"] = name
    if "country_code" in data:
        changes["country_code"] = _country(data["country_code"])
    if "currency_code" in data and data["currency_code"] != supplier.currency_code:
        used = (
            session.scalars(
                select(PurchaseOrder.id).where(PurchaseOrder.supplier_id == supplier.id)
            ).first()
            or session.scalars(
                select(SupplierInvoice.id).where(SupplierInvoice.supplier_id == supplier.id)
            ).first()
        )
        if used is not None:
            raise err(
                "currency_locked",
                "The currency cannot change once the supplier has purchase orders or invoices.",
                409,
            )
        changes["currency_code"] = _currency(session, data["currency_code"])
    if "payment_terms_days" in data:
        changes["payment_terms_days"] = as_int(
            data["payment_terms_days"], "Payment terms", minimum=0, maximum=180
        )
    if "supplier_type" in data:
        changes["supplier_type"] = _supplier_type(data["supplier_type"])
    if "is_active" in data:
        changes["is_active"] = bool(data["is_active"])
    for field, value in changes.items():
        setattr(supplier, field, value)
    session.flush()
    audit(
        session,
        user_id,
        supplier.company_id,
        "supplier",
        supplier.id,
        "updated",
        changed=sorted(changes),
    )
    return supplier
