from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, create_db_engine, get_db
from app.main import create_app

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def make_alembic_config(database_url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


@pytest.fixture
def database_url(tmp_path: Path) -> str:
    """URL of an empty temp-file SQLite database (never data/db/nsimbe.sqlite3)."""
    return f"sqlite:///{(tmp_path / 'test.sqlite3').as_posix()}"


@pytest.fixture
def alembic_config(database_url: str) -> Config:
    return make_alembic_config(database_url)


@pytest.fixture
def engine(database_url: str, alembic_config: Config) -> Iterator[Engine]:
    """Temp-file database migrated to head with `alembic upgrade head`."""
    command.upgrade(alembic_config, "head")
    engine = create_db_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    with SessionLocal(bind=engine) as session:
        yield session


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    application = create_app()

    def _get_test_db() -> Iterator[Session]:
        with SessionLocal(bind=engine) as session:
            yield session

    application.dependency_overrides[get_db] = _get_test_db
    with TestClient(application) as test_client:
        yield test_client
