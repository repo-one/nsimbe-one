"""Suppliers and customers (contractors live in contractors.py). Codes are unique group-wide."""

from datetime import datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import party_code, values_in

SUPPLIER_TYPES = ("materials", "subcontractor", "plant", "services", "utilities", "other")


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        UniqueConstraint("company_id", "name"),
        CheckConstraint(party_code("code", "SUP"), name="code_format"),
        CheckConstraint("payment_terms_days BETWEEN 0 AND 180", name="payment_terms_range"),
        CheckConstraint(values_in("supplier_type", SUPPLIER_TYPES), name="supplier_type_values"),
        Index("ix_suppliers_company_id_is_active", "company_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    country_code: Mapped[str] = mapped_column(CHAR(2))
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    payment_terms_days: Mapped[int]
    supplier_type: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("company_id", "name"),
        CheckConstraint(party_code("code", "CUS"), name="code_format"),
        CheckConstraint("payment_terms_days BETWEEN 0 AND 180", name="payment_terms_range"),
        CheckConstraint(
            "credit_limit_minor IS NULL OR credit_limit_minor >= 0", name="credit_limit"
        ),
        Index("ix_customers_company_id_is_active", "company_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    country_code: Mapped[str] = mapped_column(CHAR(2))
    currency_code: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    payment_terms_days: Mapped[int]
    credit_limit_minor: Mapped[int | None]
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)
