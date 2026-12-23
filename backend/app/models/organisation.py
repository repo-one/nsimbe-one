from datetime import date, datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint("fiscal_year_start_month BETWEEN 1 AND 12", name="fiscal_year_start_month"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(10), unique=True)
    legal_name: Mapped[str] = mapped_column(String(200), unique=True)
    short_name: Mapped[str] = mapped_column(String(100))
    country_code: Mapped[str] = mapped_column(CHAR(2))
    functional_currency_code: Mapped[str] = mapped_column(ForeignKey("currencies.code"))
    registration_number: Mapped[str] = mapped_column(String(50))
    registered_address: Mapped[str] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(String(50))
    fiscal_year_start_month: Mapped[int] = mapped_column(default=1, server_default="1")
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (CheckConstraint("parent_department_id <> id", name="not_own_parent"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    parent_department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    description: Mapped[str | None] = mapped_column(Text)


class CostCentre(Base):
    __tablename__ = "cost_centres"
    __table_args__ = (Index("ix_cost_centres_company_id", "company_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())


class FinancialPeriod(Base):
    __tablename__ = "financial_periods"
    __table_args__ = (
        UniqueConstraint("company_id", "fiscal_year", "period_number"),
        CheckConstraint("period_number BETWEEN 1 AND 12", name="period_number_range"),
        CheckConstraint("end_date >= start_date", name="end_after_start"),
        CheckConstraint("status IN ('future', 'open', 'closed')", name="status_values"),
        Index("ix_financial_periods_company_id_start_date", "company_id", "start_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    fiscal_year: Mapped[int]
    period_number: Mapped[int]
    name: Mapped[str] = mapped_column(String(30))
    start_date: Mapped[date]
    end_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(10))
    closed_at: Mapped[datetime | None]
