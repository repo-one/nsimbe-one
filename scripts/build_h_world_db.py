# ruff: noqa: E501
"""Build the isolated H world database (Day 8, plan decisions D2, D3 and Q5).

`backend/tests/h_world.build_h_world` walks the frozen bar through the app's own routes (A, B, C, the Day 4
opening balances and reconciliation, Day 5, Day 6, Day 7, then SC-J1 and H-J1..H-J4, E-J1 approved and H-J5
cleared) and leaves a SQLite file that holds H's statement-date posted set. Nothing is typed here: every journal
line comes from the bar YAML. October is NOT closed.

    python scripts/build_h_world_db.py --out <path>                 # build the file and stop
    python scripts/build_h_world_db.py --out <path> --with-demo     # plus the non-bar Day 8 demo (Video 8)
    python scripts/build_h_world_db.py --out <path> --serve-port 8102   # build, then serve it with uvicorn

`--with-demo` adds, through the API and with the plan's actors, a budget "Budget v1" for MCUK FY2026/27 imported from
backend/app/demo_data/fixtures/budget_mcuk_fy2027.csv and approved, a forecast version, a what-if scenario and an
issued October pack (inputs: backend/tests/fixtures/day8_demo.yaml). The demo posts NO journal.

`--serve-port` is what Playwright's third backend pair runs: the server starts only after the database is complete, so
it can never serve an empty or unmigrated file. If NSIMBE_E2E_PASSWORD is set, every demo user's password is set to
it (the browser logs in with the per-run password; the file is a throw-away copy). The script refuses to write
data/db/nsimbe.sqlite3 and never touches it.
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

PREPARER = "james.holloway"  # FM: prepares budget, forecast, scenario and pack
APPROVER = "alison.crowther"  # FD: approves budget and forecast, issues the pack


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--out", help="the SQLite file to write (default: a new file in the OS temp folder)"
    )
    parser.add_argument(
        "--with-demo",
        action="store_true",
        help="add the non-bar Day 8 demo (budget, forecast, scenario, issued pack)",
    )
    parser.add_argument(
        "--serve-port",
        type=int,
        help="after building, serve the database with uvicorn on 127.0.0.1:<port>",
    )
    return parser.parse_args(argv)


def resolve_out(value: str | None) -> Path:
    if value is None:
        folder = Path(tempfile.mkdtemp(prefix="nsimbe-h-world-"))
        return folder / "h_world.sqlite3"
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


def run_demo(database: Path, work: Path) -> None:
    """The non-bar demo on top of the finished H world, through the API only."""
    import api_factories
    import bar_journeys
    import h_world
    import yaml
    from bar_journeys import api

    demo = yaml.safe_load(
        (BACKEND / "tests" / "fixtures" / "day8_demo.yaml").read_text(encoding="utf-8")
    )
    csv_text = (BACKEND / "app" / "demo_data" / "fixtures" / "budget_mcuk_fy2027.csv").read_text(
        encoding="utf-8"
    )
    preparer, approver = demo["actors"]["preparer"], demo["actors"]["budget_approver"]
    issuer = demo["actors"]["pack_issuer"]
    folder = Path(tempfile.mkdtemp(dir=work))
    env = api_factories.open_env(database, folder)
    try:
        ctx = api_factories.d4_context(env)
        company = ctx["company"]
        journals_before = len(
            bar_journeys.api(ctx, preparer, "GET", "/journals", company_id=company)
        )

        budget = api(
            ctx,
            preparer,
            "POST",
            "/budgets",
            {"company_id": company, "fiscal_year": 2026, "name": "Budget v1"},
            201,
        )
        imported = api(
            ctx, preparer, "POST", f"/budgets/{budget['id']}/import", {"csv_text": csv_text}
        )
        assert imported["valid"], imported
        api(ctx, preparer, "POST", f"/budgets/{budget['id']}/submit")
        api(ctx, approver, "POST", f"/budgets/{budget['id']}/approve")

        fc = demo["forecast"]
        forecast = api(
            ctx,
            preparer,
            "POST",
            "/forecasts",
            {
                "company_id": company,
                "name": fc["name"],
                "base_budget_id": budget["id"],
                "actuals_through": fc["actuals_through"],
            },
            201,
        )
        api(ctx, preparer, "PUT", f"/forecasts/{forecast['id']}/lines", {"lines": fc["edits"]})
        api(ctx, preparer, "POST", f"/forecasts/{forecast['id']}/submit")
        api(
            ctx, demo["actors"]["forecast_approver"], "POST", f"/forecasts/{forecast['id']}/approve"
        )

        sc = demo["scenario"]
        scenario = api(
            ctx,
            preparer,
            "POST",
            "/forecast-scenarios",
            {"company_id": company, "base_version_id": forecast["id"], "name": sc["name"]},
            201,
        )
        api(
            ctx,
            preparer,
            "PUT",
            f"/forecast-scenarios/{scenario['id']}/assumptions",
            {"assumptions": sc["assumptions"]},
        )

        period = bar_journeys.H["inputs"]["period"]["start"][:7]
        pack = api(
            ctx,
            preparer,
            "POST",
            "/management-accounts",
            {"company_id": company, "period": period},
            201,
        )
        api(
            ctx,
            preparer,
            "PUT",
            f"/management-accounts/{pack['id']}/comments",
            {
                "comments": [
                    {
                        "section": "profit_and_loss",
                        "body": "Synthetic demonstration commentary: October results of the isolated H world.",
                    }
                ]
            },
        )
        api(ctx, preparer, "POST", f"/management-accounts/{pack['id']}/submit")
        api(ctx, issuer, "POST", f"/management-accounts/{pack['id']}/issue")

        journals_after = len(
            bar_journeys.api(ctx, preparer, "GET", "/journals", company_id=company)
        )
        if journals_after != journals_before:
            raise SystemExit(
                f"The demo posted journals ({journals_before} -> {journals_after}); it must post none."
            )
        produced = h_world.finish(env)
    finally:
        env.close()
    shutil.copy(produced, database)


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


def build(out: Path, with_demo: bool) -> None:
    import h_world

    work = Path(tempfile.mkdtemp(prefix="nsimbe-h-build-"))
    try:
        built, mapping = h_world.build_h_world_with_map(work)
        print(
            f"H world built: {len(mapping)} MCUK October journals reproduced from the bar.",
            flush=True,
        )
        shutil.copy(built, out)
        if with_demo:
            run_demo(out, work)
            print(
                "Day 8 demo added (budget v1 approved, forecast, scenario, issued October pack); no journal posted.",
                flush=True,
            )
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
    build(out, args.with_demo)
    print(f"Wrote {out}", flush=True)
    if args.serve_port is not None:
        import uvicorn

        uvicorn.run("app.main:app", host="127.0.0.1", port=args.serve_port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
