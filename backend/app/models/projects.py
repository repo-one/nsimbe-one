from sqlalchemy import CHAR, CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class Project(Base):
    """Minimal project master data so journal lines carry a project dimension (Day 6 extends)."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'completed', 'on_hold')", name="status_values"),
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
