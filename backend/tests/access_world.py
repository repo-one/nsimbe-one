"""Shared fixtures for the Day 9 access tests (no tests in this module).

`seeded_template` runs the real seed once per test module into a temp SQLite file (never
data/db/nsimbe.sqlite3); `seeded` is a copy of it per test, as an open session. The seed
registers the approval matrix and the SoD rules, so these tests read the same bands the
application would. `user_with_role` finds a seeded user holding a role in a company.
"""

import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import create_db_engine
from app.demo_data import people
from app.demo_data.seed import ALEMBIC_INI, run_seed
from app.models import Company, User

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)


@dataclass
class Seeded:
    session: Session
    company_ids: dict[str, int]
    user_ids: dict[str, int]

    def uid(self, username: str) -> int:
        return self.user_ids[username]


@pytest.fixture(scope="module")
def seeded_template(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("access_seed") / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    assert report.ok
    engine.dispose()
    return path


@pytest.fixture
def seeded(seeded_template, tmp_path):
    path = Path(shutil.copy(seeded_template, tmp_path / "seeded.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        yield Seeded(
            session=session,
            company_ids=dict(session.execute(select(Company.code, Company.id)).all()),
            user_ids=dict(session.execute(select(User.username, User.id)).all()),
        )
    engine.dispose()


@pytest.fixture(scope="module")
def seeded_readonly(seeded_template, tmp_path_factory):
    """One shared copy per module for tests that only read (never write or commit)."""
    path = Path(
        shutil.copy(seeded_template, tmp_path_factory.mktemp("access_ro") / "readonly.sqlite3")
    )
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        yield Seeded(
            session=session,
            company_ids=dict(session.execute(select(Company.code, Company.id)).all()),
            user_ids=dict(session.execute(select(User.username, User.id)).all()),
        )
        session.rollback()
    engine.dispose()


def user_with_role(role_code: str, company_code: str) -> str | None:
    """Username of a seeded user whose role assignment gives `role_code` in the company
    (a company-scoped assignment in it, or a group-scope one), or None."""
    for row in people.USERS:
        if row["role_code"] == role_code and row["role_company_code"] in (company_code, None):
            return row["username"]
    return None
