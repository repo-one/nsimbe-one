from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

SessionLocal = sessionmaker(autoflush=False, expire_on_commit=False)


def create_db_engine(url: str) -> Engine:
    """Engine factory. SQLite connections get foreign_keys=ON; file databases also get WAL."""
    engine = create_engine(url)
    if engine.dialect.name != "sqlite":
        return engine
    database = make_url(url).database
    is_file = database not in (None, "", ":memory:")
    if is_file:
        Path(database).parent.mkdir(parents=True, exist_ok=True)

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        if is_file:
            cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    return engine


@lru_cache
def get_engine() -> Engine:
    return create_db_engine(get_settings().database_url)


def get_db() -> Iterator[Session]:
    with SessionLocal(bind=get_engine()) as session:
        yield session
