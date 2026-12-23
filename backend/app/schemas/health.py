from typing import Literal

from pydantic import BaseModel


class Health(BaseModel):
    status: Literal["ok", "error"]
    database: Literal["ok", "unreachable"]
    migration_revision: str | None
    seed_version: str | None
    demo_date: str | None
    data_classification: Literal["synthetic"]
