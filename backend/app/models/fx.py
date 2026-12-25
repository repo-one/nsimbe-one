from datetime import date, datetime

from sqlalchemy import CHAR, CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import rate_text, values_in

RATE_TYPES = ("daily", "closing")


class ExchangeRate(Base):
    """One rate per pair and date: functional currency per 1 unit of transaction currency."""

    __tablename__ = "exchange_rates"
    __table_args__ = (
        UniqueConstraint("from_currency", "to_currency", "rate_date"),
        CheckConstraint("from_currency <> to_currency", name="pair_differs"),
        CheckConstraint(rate_text("rate"), name="rate_format"),
        CheckConstraint(values_in("rate_type", RATE_TYPES), name="rate_type_values"),
        Index("ix_exchange_rates_rate_date", "rate_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    from_currency: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    to_currency: Mapped[str] = mapped_column(CHAR(3), ForeignKey("currencies.code"))
    rate_date: Mapped[date]
    rate: Mapped[str] = mapped_column(String(20))
    rate_type: Mapped[str] = mapped_column(String(10), default="daily", server_default="daily")
    source: Mapped[str] = mapped_column(String(30), default="synthetic_bar")
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
