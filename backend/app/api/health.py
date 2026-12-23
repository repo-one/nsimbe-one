from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.health import Health
from app.services.settings import get_setting

router = APIRouter(tags=["health"])


def _migration_revision(db: Session) -> str | None:
    try:
        return db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except SQLAlchemyError:
        return None


@router.get(
    "/health",
    response_model=Health,
    summary="Service health",
    description=(
        "Runs a real `SELECT 1`. Returns 503 when the database is unreachable. "
        "No authentication required."
    ),
    responses={503: {"model": Health, "description": "Database unreachable."}},
)
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content=Health(
                status="error",
                database="unreachable",
                migration_revision=None,
                seed_version=None,
                demo_date=None,
                data_classification="synthetic",
            ).model_dump(),
        )
    return Health(
        status="ok",
        database="ok",
        migration_revision=_migration_revision(db),
        seed_version=get_setting(db, "seed.version"),
        demo_date=get_setting(db, "demo.date"),
        data_classification="synthetic",
    )
