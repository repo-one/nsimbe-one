# ruff: noqa: E501
"""Create (and optionally verify) a backup of a SQLite database (Day 9, decision D12).

    python scripts/backup_db.py --database <file or sqlite:/// URL> [--backup-dir <dir>] [--verify]
    python scripts/backup_db.py --database <...> --record --username <user> [--verify]

Default mode writes ONLY into the backup directory (NSIMBE_BACKUP_DIR, default data/backups): it
takes a SQLite online backup, prints the file, size, SHA-256, Alembic revision, row counts and
ledger fingerprint, and with --verify restores the file into a temporary database and compares
every recorded value. The database being backed up is opened read-only.

--record also writes a `backup_history` row and `audit_logs` rows into that database (the same
engine calls the API uses), by the named user; this is what makes the backup appear in the app.

A backup is "recoverable" only when verification printed VERIFIED. Exit code 0 = done (and
verified when asked), 1 = verification failed, 2 = refused or error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def _database_path(value: str) -> Path:
    if value.startswith("sqlite:"):
        from sqlalchemy.engine import make_url

        database = make_url(value).database
        if not database or database == ":memory:":
            raise SystemExit("refused: a file-based SQLite database is needed")
        return Path(database)
    return Path(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--database", required=True, help="SQLite file path or sqlite:/// URL")
    parser.add_argument("--backup-dir", help="default: NSIMBE_BACKUP_DIR or data/backups")
    parser.add_argument("--verify", action="store_true", help="restore into a temp DB and compare")
    parser.add_argument("--record", action="store_true", help="also write history and audit rows")
    parser.add_argument("--username", help="user recorded as the actor (needed with --record)")
    args = parser.parse_args(argv)

    from app.engines.backup import backup as engine

    source = _database_path(args.database)
    if not source.is_file():
        print(f"refused: database file not found: {source}", file=sys.stderr)
        return 2
    backup_dir = Path(args.backup_dir) if args.backup_dir else engine.backup_dir_setting()

    if args.record:
        return _record(args, source, backup_dir, engine)

    target, sha, facts = engine.write_backup_file(source, backup_dir)
    print(f"backup written: {target}")
    print(f"  size_bytes: {target.stat().st_size}")
    print(f"  sha256: {sha}")
    print(f"  alembic_revision: {facts.alembic_revision}")
    print(f"  tables: {len(facts.table_counts)}  rows: {sum(facts.table_counts.values())}")
    print(f"  ledger_fingerprint: {facts.ledger_fingerprint}")
    print("  status: NOT VERIFIED (not yet shown to be recoverable)")
    if not args.verify:
        return 0
    expected = SimpleNamespace(
        sha256=sha,
        size_bytes=target.stat().st_size,
        alembic_revision=facts.alembic_revision,
        table_counts=json.dumps(facts.table_counts),
        ledger_fingerprint=facts.ledger_fingerprint,
    )
    problems, _ = engine._check_file(target, expected)
    if problems:
        print("FAILED: " + "; ".join(problems))
        return 1
    print(
        "VERIFIED: restored into a temporary database; integrity, revision, counts and fingerprint match"
    )
    return 0


def _record(args, source: Path, backup_dir: Path, engine) -> int:
    if not args.username:
        print("refused: --record needs --username", file=sys.stderr)
        return 2
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.database.session import create_db_engine
    from app.models import User

    db_engine = create_db_engine(f"sqlite:///{source.resolve().as_posix()}")
    try:
        with Session(db_engine) as session:
            user_id = session.scalar(select(User.id).where(User.username == args.username))
            if user_id is None:
                print(f"refused: no user {args.username!r}", file=sys.stderr)
                return 2
            row = engine.create_backup(session, user_id, backup_dir=backup_dir)
            session.commit()
            print(f"backup recorded: id {row.id} {backup_dir / row.file_name} (not verified)")
            if not args.verify:
                return 0
            row = engine.verify_backup(session, user_id, row.id, backup_dir=backup_dir)
            session.commit()
            print(f"{row.verify_status.upper()}: {row.verify_detail}")
            return 0 if row.verify_status == "verified" else 1
    finally:
        db_engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
