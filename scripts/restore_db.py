# ruff: noqa: E501
"""Offline restore of a SQLite database from a backup (Day 9, decision D12). The ONLY way to restore.

    python scripts/restore_db.py --target <db file> --backup <backup file> [--safety-dir <dir>]
                                 [--api-url http://127.0.0.1:8000/api/v1/health]

Stop the server first. The script refuses (exit 2, nothing changed) when:
  - the API answers at --api-url (the server is still running);
  - the target file is locked (BEGIN EXCLUSIVE fails);
  - the backup fails its integrity check, has no Alembic revision, or its revision differs from the
    target's.
Then it takes a safety backup of the target into --safety-dir (default <backup dir>/safety), restores
into a temporary file beside the target, checks it equals the backup, swaps it in with os.replace,
verifies the result again and prints what it did. Exit 0 = restored and verified, 1 = failed after
a start (the message says where the previous database is), 2 = refused.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

DEFAULT_API_URL = "http://127.0.0.1:8000/api/v1/health"


def api_answers(url: str, timeout: float = 3.0) -> bool:
    """True when anything answers the URL (any HTTP status counts: a server is running)."""
    try:
        with urllib.request.urlopen(url, timeout=timeout):  # noqa: S310 - operator-supplied URL
            return True
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, OSError, ValueError):
        return False


def target_locked(path: Path) -> str | None:
    """None when the file can be locked exclusively, else the reason."""
    con = sqlite3.connect(path, timeout=0, isolation_level=None)
    try:
        con.execute("BEGIN EXCLUSIVE")
        con.execute("ROLLBACK")
        return None
    except sqlite3.Error as exc:
        return str(exc)
    finally:
        con.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--target", required=True, help="the database file to replace")
    parser.add_argument("--backup", required=True, help="the backup file to restore from")
    parser.add_argument(
        "--safety-dir", help="where the safety backup goes (default: <backup dir>/safety)"
    )
    parser.add_argument(
        "--api-url", default=DEFAULT_API_URL, help="health URL that must NOT answer"
    )
    args = parser.parse_args(argv)

    from app.engines.backup.backup import RestoreError, backup_dir_setting, restore_backup_offline

    target = Path(args.target)
    backup = Path(args.backup)

    if api_answers(args.api_url):
        print(
            f"refused: the API answers at {args.api_url}. Stop the server, then run this again. "
            "Nothing was changed.",
            file=sys.stderr,
        )
        return 2
    if target.exists():
        reason = target_locked(target)
        if reason is not None:
            print(
                f"refused: the target {target} is locked ({reason}). Close whatever is using it. "
                "Nothing was changed.",
                file=sys.stderr,
            )
            return 2
    safety_dir = Path(args.safety_dir) if args.safety_dir else backup_dir_setting() / "safety"

    try:
        result = restore_backup_offline(backup, target, safety_dir=safety_dir)
    except RestoreError as exc:
        print(f"restore stopped: {exc}", file=sys.stderr)
        return 1 if exc.changed else 2
    print(f"restored {result['source']}")
    print(f"  into: {result['target']}")
    print(
        f"  safety backup of the previous database: {result['safety_backup'] or 'none (no target existed)'}"
    )
    print(f"  alembic_revision: {result['alembic_revision']}")
    print(f"  tables: {len(result['table_counts'])}  rows: {sum(result['table_counts'].values())}")
    print(f"  ledger_fingerprint: {result['ledger_fingerprint']}")
    print(f"  integrity_check: {result['integrity']}")
    print("RESTORED and verified against the backup. Start the server again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
