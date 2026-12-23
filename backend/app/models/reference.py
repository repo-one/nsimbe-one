from datetime import datetime

from sqlalchemy import CHAR, CheckConstraint, String, Text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now


class Currency(Base):
    __tablename__ = "currencies"
    __table_args__ = (
        CheckConstraint("length(code) = 3 AND code = upper(code)", name="code_format"),
        CheckConstraint("minor_units BETWEEN 0 AND 4", name="minor_units_range"),
    )

    code: Mapped[str] = mapped_column(CHAR(3), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    symbol: Mapped[str] = mapped_column(String(8))
    minor_units: Mapped[int]
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)
