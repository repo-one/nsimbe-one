"""Backup, verify and offline restore of the SQLite database (Day 9, decision D12).

- `create_backup`: SQLite online backup (`sqlite3.Connection.backup`) of the database the session is
  bound to, into the backup directory, under a timestamped unique name. Records size, SHA-256, the
  Alembic revision, per-table row counts and the ledger fingerprint, all read from the backup file
  itself, as `not_verified`. Audited.
- `verify_backup`: checks the file and its SHA-256, restores it into a temporary database, runs
  `PRAGMA integrity_check`, re-reads revision, counts and fingerprint from that copy and compares
  each with the recorded values. Sets `verified` (everything equal) or `failed` (every difference
  listed). Once only: the table's trigger and this engine refuse a second verify (409
  `already_verified`). The temporary copy is always deleted. Audited.
- `recoverable`: True only when `verify_status == 'verified'`.
- `restore_backup_offline`: used ONLY by `scripts/restore_db.py`. No API restores the live database.

The ledger fingerprint is Day 8's definition (`count:max_id:sum_debit`, see
`engines/reporting/export.py`) over the whole ledger: Day 8's function is per company and date,
a backup holds every company, so the same three measures are read over all `ledger_entries`.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.base import utc_now
from app.engines.audit.log import record_audit_event
from app.engines.errors import DocumentError
from app.models import BackupHistory

FILE_PREFIX = "nsimbe-backup-"
FILE_SUFFIX = ".sqlite3"
_CHUNK = 1024 * 1024


class RestoreError(Exception):
    """An offline restore was refused or failed. `changed`: the target was replaced."""

    def __init__(self, message: str, *, changed: bool = False):
        super().__init__(message)
        self.changed = changed


@dataclass
class DatabaseFacts:
    """What is read from a database file: the values a backup records and verify compares."""

    integrity: str
    alembic_revision: str | None
    table_counts: dict[str, int] = field(default_factory=dict)
    ledger_fingerprint: str = ""


# --- low level helpers (stdlib sqlite3, no session) ---------------------------------------------


def backup_dir_setting() -> Path:
    return get_settings().backup_dir


def sqlite_path_of(session: Session) -> Path:
    """The file of the SQLite database the session is bound to (refuses memory databases)."""
    url = make_url(str(session.get_bind().url))
    if url.get_backend_name() != "sqlite" or url.database in (None, "", ":memory:"):
        raise DocumentError("backup_unsupported", "Backups need a file-based SQLite database.", 422)
    return Path(url.database)


def _open_readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def copy_database(source: Path, destination: Path) -> None:
    """SQLite online backup source -> destination; the copy is left in rollback-journal mode so it
    is one self-contained file (no -wal / -shm beside it)."""
    src = _open_readonly(source)
    try:
        dst = sqlite3.connect(destination)
        try:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode=DELETE")
            dst.commit()
        finally:
            dst.close()
    finally:
        src.close()


def read_facts(path: Path) -> DatabaseFacts:
    """Integrity, Alembic revision, row count of every table and the ledger fingerprint."""
    con = _open_readonly(path)
    try:
        integrity = (
            "; ".join(row[0] for row in con.execute("PRAGMA integrity_check")) or "no result"
        )
        tables = [
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\' ORDER BY name"
            )
        ]
        counts = {
            name: con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name in tables
        }
        revision = None
        if "alembic_version" in tables:
            row = con.execute("SELECT version_num FROM alembic_version").fetchone()
            revision = row[0] if row else None
        fingerprint = ""
        if "ledger_entries" in tables:
            count, max_id, sum_debit = con.execute(
                "SELECT COUNT(id), COALESCE(MAX(id), 0), COALESCE(SUM(debit_minor), 0) "
                "FROM ledger_entries"
            ).fetchone()
            fingerprint = f"{count}:{max_id}:{sum_debit}"
        return DatabaseFacts(integrity, revision, counts, fingerprint)
    finally:
        con.close()


def compare_facts(
    expected_revision: str,
    expected_counts: dict[str, int],
    expected_fingerprint: str,
    actual: DatabaseFacts,
) -> list[str]:
    """Every difference between recorded values and what a restored copy holds."""
    problems: list[str] = []
    if actual.integrity != "ok":
        problems.append(f"integrity_check: {actual.integrity}")
    if actual.alembic_revision != expected_revision:
        problems.append(
            f"alembic revision: recorded {expected_revision!r}, "
            f"restored copy {actual.alembic_revision!r}"
        )
    for name in sorted(set(expected_counts) | set(actual.table_counts)):
        recorded = expected_counts.get(name)
        found = actual.table_counts.get(name)
        if recorded != found:
            problems.append(
                f"table {name}: recorded {'absent' if recorded is None else recorded} rows, "
                f"restored copy {'absent' if found is None else found}"
            )
    if actual.ledger_fingerprint != expected_fingerprint:
        problems.append(
            f"ledger fingerprint: recorded {expected_fingerprint!r}, "
            f"restored copy {actual.ledger_fingerprint!r}"
        )
    return problems


def new_backup_file_name(now: datetime | None = None) -> str:
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{FILE_PREFIX}{stamp}-{secrets.token_hex(4)}{FILE_SUFFIX}"


def write_backup_file(source: Path, backup_dir: Path) -> tuple[Path, str, DatabaseFacts]:
    """Back `source` up into `backup_dir`; returns (file, sha256, facts read from the file)."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / new_backup_file_name()
    try:
        copy_database(source, target)
        facts = read_facts(target)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    if facts.integrity != "ok" or facts.alembic_revision is None:
        target.unlink(missing_ok=True)
        raise DocumentError(
            "backup_failed",
            f"The backup copy did not pass its own checks (integrity {facts.integrity!r}, "
            f"revision {facts.alembic_revision!r}); it was removed.",
            500,
        )
    return target, sha256_of(target), facts


# --- engine -------------------------------------------------------------------------------------


def create_backup(
    session: Session, user_id: int, *, backup_dir: Path | None = None
) -> BackupHistory:
    """Back the session's database up and record it as `not_verified`. Never commits."""
    directory = Path(backup_dir) if backup_dir is not None else backup_dir_setting()
    target, sha, facts = write_backup_file(sqlite_path_of(session), directory)
    row = BackupHistory(
        file_name=target.name,
        size_bytes=target.stat().st_size,
        sha256=sha,
        alembic_revision=facts.alembic_revision,
        table_counts=json.dumps(facts.table_counts, sort_keys=True),
        ledger_fingerprint=facts.ledger_fingerprint,
        created_by=user_id,
        verify_status="not_verified",
    )
    session.add(row)
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=None,
        action="backup.created",
        entity_type="backup",
        entity_id=row.id,
        detail={
            "file_name": row.file_name,
            "size_bytes": row.size_bytes,
            "sha256": row.sha256,
            "alembic_revision": row.alembic_revision,
            "ledger_fingerprint": row.ledger_fingerprint,
            "tables": len(facts.table_counts),
        },
    )
    return row


def recoverable(row: BackupHistory) -> bool:
    """A backup may be called recoverable only after a successful verified restore (PART 8.3)."""
    return row.verify_status == "verified"


def _check_file(path: Path, row: BackupHistory) -> tuple[list[str], DatabaseFacts | None]:
    """Problems with the file, and the facts of its restored temporary copy when it was readable."""
    if not path.is_file():
        return [f"file missing: {path.name} is not in the backup directory"], None
    problems: list[str] = []
    actual_sha = sha256_of(path)
    if actual_sha != row.sha256:
        problems.append(f"sha256: recorded {row.sha256}, file {actual_sha}")
    if path.stat().st_size != row.size_bytes:
        problems.append(f"size: recorded {row.size_bytes} bytes, file {path.stat().st_size}")
    with tempfile.TemporaryDirectory(prefix="nsimbe-verify-") as temp_dir:
        temp_copy = Path(temp_dir) / "restored.sqlite3"
        try:
            copy_database(path, temp_copy)
            facts = read_facts(temp_copy)
        except sqlite3.Error as exc:
            problems.append(f"restore into a temporary database failed: {exc}")
            return problems, None
    problems.extend(
        compare_facts(
            row.alembic_revision, json.loads(row.table_counts), row.ledger_fingerprint, facts
        )
    )
    return problems, facts


def verify_backup(
    session: Session, user_id: int, backup_id: int, *, backup_dir: Path | None = None
) -> BackupHistory:
    """Restore the backup into a temporary database and compare it with what was recorded.

    Sets `verified` or `failed` (once; a second call raises 409 `already_verified`).
    Never commits."""
    row = session.get(BackupHistory, backup_id)
    if row is None:
        raise DocumentError("not_found", "Backup not found.", 404)
    if row.verify_status != "not_verified":
        raise DocumentError(
            "already_verified",
            f"Backup {row.file_name} was already verified (result: {row.verify_status}); "
            "a backup is verified once. Create a new backup to verify again.",
            409,
        )
    directory = Path(backup_dir) if backup_dir is not None else backup_dir_setting()
    problems, facts = _check_file(directory / row.file_name, row)
    if problems:
        row.verify_status = "failed"
        row.verify_detail = "; ".join(problems)
    else:
        row.verify_status = "verified"
        row.verify_detail = (
            "restored into a temporary database; integrity_check ok; "
            f"revision {facts.alembic_revision}; {len(facts.table_counts)} tables and the ledger "
            f"fingerprint {facts.ledger_fingerprint} match the recorded values"
        )
    row.verified_by = user_id
    row.verified_at = utc_now()
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=None,
        action="backup.verified" if row.verify_status == "verified" else "backup.verify_failed",
        entity_type="backup",
        entity_id=row.id,
        detail={
            "file_name": row.file_name,
            "result": row.verify_status,
            "detail": row.verify_detail,
        },
    )
    return row


# --- offline restore (CLI only) -----------------------------------------------------------------


def restore_backup_offline(source_path: Path, target_db_path: Path, *, safety_dir: Path) -> dict:
    """Replace `target_db_path` with the backup at `source_path`. Only `scripts/restore_db.py` calls
    this, with the server stopped.

    1. verify the source (exists, integrity ok, has an Alembic revision equal to the target's);
    2. safety backup of the target into `safety_dir` (when the target exists), itself checked;
    3. restore into a temporary file beside the target, check it equals the source, then
       `os.replace` it over the target (stale -wal/-shm of the old file removed first);
    4. verify the result (integrity, revision, counts, fingerprint = the source's).
    Returns what was done. Raises RestoreError; the target is untouched unless step 3 completed."""
    source = Path(source_path)
    target = Path(target_db_path)
    if not source.is_file():
        raise RestoreError(f"backup file not found: {source}")
    if source.resolve() == target.resolve():
        raise RestoreError("the backup and the target are the same file")
    try:
        source_facts = read_facts(source)
    except sqlite3.Error as exc:
        raise RestoreError(f"the backup cannot be read: {exc}") from exc
    if source_facts.integrity != "ok":
        raise RestoreError(f"the backup fails integrity_check: {source_facts.integrity}")
    if source_facts.alembic_revision is None:
        raise RestoreError("the backup has no Alembic revision (not a Nsimbe One database)")

    safety_file: Path | None = None
    if target.exists():
        try:
            target_facts = read_facts(target)
        except sqlite3.Error as exc:
            raise RestoreError(f"the target cannot be read: {exc}") from exc
        if (
            target_facts.alembic_revision is not None
            and target_facts.alembic_revision != source_facts.alembic_revision
        ):
            raise RestoreError(
                f"Alembic revision differs: backup {source_facts.alembic_revision!r}, "
                f"target {target_facts.alembic_revision!r}; nothing was changed"
            )
        safety_dir = Path(safety_dir)
        safety_dir.mkdir(parents=True, exist_ok=True)
        safety_file = safety_dir / f"safety-{new_backup_file_name()[len(FILE_PREFIX) :]}"
        copy_database(target, safety_file)
        safety_facts = read_facts(safety_file)
        if safety_facts.integrity != "ok" or safety_facts.table_counts != target_facts.table_counts:
            safety_file.unlink(missing_ok=True)
            raise RestoreError(
                "the safety backup of the target did not verify; nothing was changed"
            )

    target.parent.mkdir(parents=True, exist_ok=True)
    scratch = target.with_name(f"{target.name}.restore-tmp-{secrets.token_hex(4)}")
    try:
        copy_database(source, scratch)
        problems = compare_facts(
            source_facts.alembic_revision,
            source_facts.table_counts,
            source_facts.ledger_fingerprint,
            read_facts(scratch),
        )
        if problems:
            raise RestoreError("the restored copy differs from the backup: " + "; ".join(problems))
        for suffix in ("-wal", "-shm"):
            Path(str(target) + suffix).unlink(missing_ok=True)
        os.replace(scratch, target)
    finally:
        scratch.unlink(missing_ok=True)

    result_facts = read_facts(target)
    problems = compare_facts(
        source_facts.alembic_revision,
        source_facts.table_counts,
        source_facts.ledger_fingerprint,
        result_facts,
    )
    if problems:
        raise RestoreError(
            "the target was replaced but does not match the backup: "
            + "; ".join(problems)
            + (f". The previous database is in {safety_file}" if safety_file else ""),
            changed=True,
        )
    return {
        "source": str(source),
        "target": str(target),
        "safety_backup": str(safety_file) if safety_file else None,
        "alembic_revision": result_facts.alembic_revision,
        "table_counts": result_facts.table_counts,
        "ledger_fingerprint": result_facts.ledger_fingerprint,
        "integrity": result_facts.integrity,
    }
