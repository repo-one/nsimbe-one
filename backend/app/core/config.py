from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


def _default_database_url() -> str:
    return f"sqlite:///{(REPO_ROOT / 'data' / 'db' / 'nsimbe.sqlite3').as_posix()}"


def _default_backup_dir() -> Path:
    return REPO_ROOT / "data" / "backups"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NSIMBE_")

    database_url: str = Field(default_factory=_default_database_url)
    demo_date: date = date(2026, 11, 16)
    backup_dir: Path = Field(default_factory=_default_backup_dir)  # NSIMBE_BACKUP_DIR (Day 9)
    session_ttl_hours: int = Field(default=8, gt=0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
