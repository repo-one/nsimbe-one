# ruff: noqa: E501
"""Build the isolated close world database (Day 9, plan decisions D2 and Q8; Video 9).

`backend/tests/close_world.build_close_world` walks the frozen bar through the app's own routes (A, B, C, the
Day 4 opening balances and reconciliation, Day 5, Day 6, Day 7, then SC-J1 and H-J1..H-J4) and stops at H's
`before_attempt_1` state: 23 posted MCUK October journals, E-J1 proposed (not approved), H-J5 not created,
FY2026/27 P01 open. It then imports the EUR statement of BA-UK-EUR-01 through Day 4's import (opening = the 1020
EUR ledger balance at 30 Sep read through the API, one synthetic row for K-J2's receipt, closing and date from the
bar YAML) and seeds the control register. Nothing is typed here: every figure comes from the bar YAML. October is
NOT closed, so Video 9 can show the blocked attempt, the two resolving steps and the passing attempt live.

    python scripts/build_close_world_db.py --out <path>                    # build the file and stop
    python scripts/build_close_world_db.py --out <path> --closed           # also run the whole close (attempt 1, E-J1, H-J5, attempt 2)
    python scripts/build_close_world_db.py --out <path> --serve-port 8103  # build, then serve it with uvicorn

The script refuses to write data/db/nsimbe.sqlite3 and never touches it. If NSIMBE_E2E_PASSWORD is set, every
demo user's password is set to it (the file is a throw-away copy).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
PROTECTED = (ROOT / "data" / "db" / "nsimbe.sqlite3").resolve()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--out", help="the SQLite file to write (default: a new file in the OS temp folder)"
    )
    parser.add_argument(
        "--closed",
        action="store_true",
        help="also run the close sequence (default: stop before close attempt 1)",
    )
    parser.add_argument(
        "--serve-port",
        type=int,
        help="after building, serve the database with uvicorn on 127.0.0.1:<port>",
    )
    return parser.parse_args(argv)


def resolve_out(value: str | None) -> Path:
    if value is None:
        folder = Path(tempfile.mkdtemp(prefix="nsimbe-close-world-"))
        return folder / "close_world.sqlite3"
    path = Path(value).resolve()
    if path == PROTECTED or PROTECTED in path.parents:
        raise SystemExit(
            f"Refusing to write {path}: data/db/nsimbe.sqlite3 is never touched by this script."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def prepare_imports() -> None:
    """The backend is run from backend/ (alembic's script location is relative) with its tests folder importable."""
    os.chdir(BACKEND)
    for entry in (str(BACKEND / "tests"), str(BACKEND)):
        if entry not in sys.path:
            sys.path.insert(0, entry)


def set_passwords(database: Path, password: str) -> None:
    from sqlalchemy import update
    from sqlalchemy.orm import Session

    from app.core.security import hash_password
    from app.database.session import create_db_engine
    from app.models import User

    engine = create_db_engine(f"sqlite:///{database.as_posix()}")
    try:
        with Session(engine) as db:
            db.execute(update(User).values(password_hash=hash_password(password)))
            db.commit()
    finally:
        engine.dispose()


def build(out: Path, closed: bool) -> None:
    import close_world

    work = Path(tempfile.mkdtemp(prefix="nsimbe-close-build-"))
    try:
        built = close_world.build_close_world(work, close=closed)
        state = "after close attempt 2 (October closed)" if closed else "before close attempt 1"
        print(f"Close world built: H's state {state}, EUR statement imported.", flush=True)
        shutil.copy(built, out)
        password = os.environ.get("NSIMBE_E2E_PASSWORD")
        if password:
            set_passwords(out, password)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    out = resolve_out(args.out)
    prepare_imports()
    # Never let the application settings point at the development database while this script runs.
    os.environ["NSIMBE_DATABASE_URL"] = f"sqlite:///{out.as_posix()}"
    build(out, args.closed)
    print(f"Wrote {out}", flush=True)
    if args.serve_port is not None:
        import uvicorn

        uvicorn.run("app.main:app", host="127.0.0.1", port=args.serve_port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
