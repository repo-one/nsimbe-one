"""Backups (Day 9, plan D12): list, create and verify database backups.

`backups.read` lists the history; `backups.manage` (the System Administrator) creates a backup and
verifies it by restoring it into a temporary database and comparing. A backup is `recoverable` only
when that verification succeeded (PART 8.3). Backups belong to the whole database, not a company,
so the permissions are judged on the caller's overall grants. No API restores the live database
(that is the offline CLI script). An unusable backup directory is a clean 422
`backup_dir_unusable`, never a 500.
"""

import sqlite3

from sqlalchemy.orm import Session

from app.engines.backup import backup as engine
from app.engines.errors import DocumentError
from app.models import BackupHistory
from app.permissions import codes
from app.permissions.access import AccessContext
from app.services.assurance_common import parse_object
from app.services.documents import Users, run
from app.services.errors import forbidden, not_found

LABELS = [
    "A backup is called recoverable only after it has been restored into a temporary database "
    "and verified.",
    "Restoring over the live database is an offline command-line script, not an API.",
]


def status_text(row: BackupHistory) -> str:
    if row.verify_status == "verified":
        return f"Recoverable — restored and verified at {row.verified_at:%Y-%m-%d %H:%M} UTC"
    if row.verify_status == "failed":
        return "Verification failed — not recoverable"
    return "Not yet verified"


def view(db: Session, access: AccessContext, row: BackupHistory) -> dict:
    users = Users(db)
    manage = codes.BACKUPS_MANAGE in access.permissions
    return {
        "id": row.id,
        "file_name": row.file_name,
        "size_bytes": row.size_bytes,
        "sha256": row.sha256,
        "alembic_revision": row.alembic_revision,
        "table_counts": parse_object(row.table_counts),
        "ledger_fingerprint": row.ledger_fingerprint,
        "created_by": users.need(row.created_by),
        "created_at": row.created_at,
        "verify_status": row.verify_status,
        "verified_by": users.ref(row.verified_by),
        "verified_at": row.verified_at,
        "verify_detail": row.verify_detail,
        "recoverable": engine.recoverable(row),
        "status_text": status_text(row),
        "allowed_actions": ["verify"] if manage and row.verify_status == "not_verified" else [],
    }


def _require(access: AccessContext, *permissions: str) -> None:
    if not any(code in access.permissions for code in permissions):
        raise forbidden()


def list_backups(db: Session, access: AccessContext) -> dict:
    _require(access, codes.BACKUPS_READ, codes.BACKUPS_MANAGE)
    rows = db.query(BackupHistory).order_by(BackupHistory.id.desc()).all()
    return {
        "items": [view(db, access, row) for row in rows],
        "total": len(rows),
        "allowed_actions": ["create"] if codes.BACKUPS_MANAGE in access.permissions else [],
        "labels": LABELS,
    }


def _unusable(error: Exception) -> DocumentError:
    return DocumentError(
        "backup_dir_unusable",
        f"The backup directory cannot be used ({error.__class__.__name__}: {error}). Check "
        "NSIMBE_BACKUP_DIR.",
        422,
    )


def create(db: Session, access: AccessContext) -> dict:
    _require(access, codes.BACKUPS_MANAGE)

    def action() -> BackupHistory:
        try:
            return engine.create_backup(db, access.user.id)
        except (OSError, sqlite3.Error) as error:
            raise _unusable(error) from error

    return view(db, access, run(db, action))


def verify(db: Session, access: AccessContext, backup_id: int) -> dict:
    _require(access, codes.BACKUPS_MANAGE)
    if db.get(BackupHistory, backup_id) is None:
        raise not_found()

    def action() -> BackupHistory:
        try:
            return engine.verify_backup(db, access.user.id, backup_id)
        except OSError as error:
            raise _unusable(error) from error

    return view(db, access, run(db, action))
