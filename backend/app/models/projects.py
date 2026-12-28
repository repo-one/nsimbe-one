from datetime import date

from sqlalchemy import CHAR, CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class Project(Base):
    """Project master data (Day 6 adds dates, client, manager and description; migration 0006)."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'completed', 'on_hold')", name="status_values"),
        CheckConstraint(
            "planned_completion_on IS NULL OR start_on IS NULL "
            "OR planned_completion_on >= start_on",
            name="completion_after_start",
        ),
        Index("ix_projects_company_id", "company_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(10), unique=True)
    name: Mapped[str] = mapped_column(String(150), unique=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    location: Mapped[str] = mapped_column(String(100))
    project_type: Mapped[str] = mapped_column(String(50))
    currency_code: Mapped[str | None] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    start_on: Mapped[date | None]
    planned_completion_on: Mapped[date | None]
    client_customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    project_manager_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    description: Mapped[str | None] = mapped_column(String(500))
