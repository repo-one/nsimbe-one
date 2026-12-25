"""Customer master data (AR). Codes are `CUS-{CC}-{X}`, unique group-wide, and never change."""

import re
from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.ar.common import (
    as_int,
    as_text,
    audit,
    err,
    get_company,
    require_currency,
    require_user,
)
from app.engines.numbering import validate_party_code
from app.models import Customer, CustomerInvoice

MAX_CREDIT_LIMIT_MINOR = 10**13
_COUNTRY = re.compile(r"^[A-Z]{2}\Z")


def _country(value: object) -> str:
    if not isinstance(value, str) or not _COUNTRY.match(value):
        raise err("invalid_country", "country_code must be two capital letters, such as GB.")
    return value


def _credit_limit(value: object) -> int | None:
    if value is None:
        return None
    return as_int(value, "credit_limit_minor", 0, MAX_CREDIT_LIMIT_MINOR)


def create_customer(session: Session, user_id: int, data: Mapping) -> Customer:
    """Create a customer (company, code, name, country, active currency, terms, credit limit)."""
    require_user(session, user_id)
    company = get_company(session, data)
    code = validate_party_code(data.get("code"), "customer")
    name = as_text(data.get("name"), "name", maximum=200)
    if session.scalars(select(Customer.id).where(Customer.code == code)).first() is not None:
        raise err("code_in_use", f"Customer code {code} is already in use.", 409)
    if (
        session.scalars(
            select(Customer.id).where(Customer.company_id == company.id, Customer.name == name)
        ).first()
        is not None
    ):
        raise err("name_in_use", f"A customer named {name!r} already exists in this company.", 409)
    customer = Customer(
        company_id=company.id,
        code=code,
        name=name,
        country_code=_country(data.get("country_code")),
        currency_code=require_currency(session, data.get("currency_code")),
        payment_terms_days=as_int(data.get("payment_terms_days"), "payment_terms_days", 0, 180),
        credit_limit_minor=_credit_limit(data.get("credit_limit_minor")),
        is_active=bool(data.get("is_active", True)),
    )
    session.add(customer)
    session.flush()
    audit(session, user_id, company.id, "customer", customer.id, "created", code=code, name=name)
    return customer


def update_customer(session: Session, user_id: int, customer_id: int, data: Mapping) -> Customer:
    """Change name, country, currency, terms, credit limit or the active flag (never the code)."""
    require_user(session, user_id)
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise err("not_found", "Customer not found.", 404)
    if "code" in data and data["code"] != customer.code:
        raise err("code_immutable", "A customer code cannot be changed.", 409)
    changes: dict[str, object] = {}
    if "name" in data:
        name = as_text(data["name"], "name", maximum=200)
        clash = session.scalars(
            select(Customer.id).where(
                Customer.company_id == customer.company_id,
                Customer.name == name,
                Customer.id != customer.id,
            )
        ).first()
        if clash is not None:
            raise err("name_in_use", f"A customer named {name!r} already exists.", 409)
        changes["name"] = name
    if "country_code" in data:
        changes["country_code"] = _country(data["country_code"])
    if "currency_code" in data:
        currency = require_currency(session, data["currency_code"])
        if (
            currency != customer.currency_code
            and session.scalars(
                select(CustomerInvoice.id).where(CustomerInvoice.customer_id == customer.id)
            ).first()
        ):
            raise err(
                "currency_locked",
                "The currency cannot change once the customer has invoices.",
                409,
            )
        changes["currency_code"] = currency
    if "payment_terms_days" in data:
        changes["payment_terms_days"] = as_int(
            data["payment_terms_days"], "payment_terms_days", 0, 180
        )
    if "credit_limit_minor" in data:
        changes["credit_limit_minor"] = _credit_limit(data["credit_limit_minor"])
    if "is_active" in data:
        changes["is_active"] = bool(data["is_active"])
    for field, value in changes.items():
        setattr(customer, field, value)
    session.flush()
    audit(session, user_id, customer.company_id, "customer", customer.id, "updated", **changes)
    return customer
