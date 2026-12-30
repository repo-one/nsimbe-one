"""Backups (Day 9, plan D12): list, create and verify."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import backups as schemas
from app.services import backups as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)


@router.get(
    "/backups",
    response_model=schemas.BackupPage,
    tags=["backups"],
    summary="The backup history",
    description="Needs `backups.read`. Newest first. `recoverable` is true only when the backup "
    "was restored into a temporary database and verified (`verify_status` `verified`); "
    '`status_text` says so in words ("Recoverable - restored and verified at ...", "Not yet '
    'verified", "Verification failed"). Restoring over the live database is an offline '
    "command-line script, not an API.",
    responses=PROTECTED,
)
def list_backups(db: Session = Db, access: AccessContext = Access):
    return service.list_backups(db, access)


@router.post(
    "/backups",
    response_model=schemas.BackupView,
    status_code=201,
    tags=["backups"],
    summary="Create a backup",
    description="Needs `backups.manage` (the System Administrator). SQLite online backup of the "
    "running database into the backup directory; records size, SHA-256, Alembic revision, "
    "per-table row counts and the ledger fingerprint as `not_verified` (not recoverable yet). 422 "
    "`backup_dir_unusable` when the directory cannot be used. Audited.",
    responses=WRITE,
)
def create_backup(db: Session = Db, access: AccessContext = Access):
    return service.create(db, access)


@router.post(
    "/backups/{backup_id}/verify",
    response_model=schemas.BackupView,
    tags=["backups"],
    summary="Verify a backup by restoring it into a temporary database",
    description="Needs `backups.manage`. Restores the file into a temporary database, runs the "
    "integrity check and compares the Alembic revision, row counts and ledger fingerprint with "
    "what was recorded: `verified` (recoverable) or `failed` (every difference listed in "
    "`verify_detail`; a failed check is a result, returned with 200). A backup is verified once "
    "(409 `already_verified`). Audited.",
    responses=WRITE,
)
def verify_backup(backup_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.verify(db, access, backup_id)
