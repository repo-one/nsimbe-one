from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import SystemSetting


def get_setting(db: Session, key: str) -> str | None:
    return db.scalar(select(SystemSetting.value).where(SystemSetting.key == key))


def get_demo_date(db: Session) -> date:
    """The demo date from system_settings `demo.date`, else the configured default."""
    stored = get_setting(db, "demo.date")
    if stored is not None:
        try:
            return date.fromisoformat(stored)
        except ValueError:
            pass
    return get_settings().demo_date
