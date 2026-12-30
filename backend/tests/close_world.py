"""The isolated close world (Day 9, plan D2 and Phase B adjustments 5 and 6): H's
`before_attempt_1` state with the EUR bank statement imported, built through the app's EXISTING
routes from the frozen bar YAML, with no figure typed.

Pytest session fixtures (built once per session into template files; tests copy them with
`api_factories.open_env`; nobody changes a template):
- `close_before_template` = `h_world.h_before_template` (H's before_attempt_1 journals, E-J1
  proposed, no H-J5, P01 open) + the EUR statement of BA-UK-EUR-01 imported through Day 4's
  import route (it posts no journal) + the control register (`seed_control_register`; a no-op once
  the seed registers it).
- `close_after_template` = that + the whole close sequence (attempt 1, E-J1 approved, H-J5
  cleared, attempt 2): October is closed.

Plain step functions (`ctx` is `api_factories.d4_context(env)`, `db` an engine session):
`import_eur_statement(ctx)`, `approve_e_j1(ctx)`, `post_h_j5(ctx)`, `run_close_sequence(ctx, db)`,
and `build_close_world(directory)`, which needs no pytest and returns the path of the finished
SQLite file (used by scripts/build_close_world_db.py).
"""

import re
import tempfile
from datetime import date, timedelta
from pathlib import Path

import api_factories
import bar_journeys
import h_world
import pytest
from bar_journeys import E, H, K, amount_text, api, call

from app.demo_data.controls import seed_control_register
from app.engines.banking import suspense
from app.engines.close import period_close
from app.engines.errors import DocumentError

INPUTS = H["inputs"]
PERIOD = INPUTS["period"]
CLOSER = "richard.ashworth"  # FC: attempts the close (plan D6)
E_J1_PREPARER, E_J1_APPROVER = "harriet.lowe", "alison.crowther"  # FD approves
H_J5_PREPARER, H_J5_APPROVER = "james.holloway", "richard.ashworth"  # FM prepares, FC approves
STATEMENT_ACTOR = "harriet.lowe"
SYNTHETIC_TXN_ID = "SYN-EUR-0001"  # a synthetic bank transaction id (labelled as such)
STATEMENT_REFERENCE = "SYNTHETIC-MCUK-EUR-OCT"  # a synthetic statement reference (not a bar value)
PERIOD_START = date.fromisoformat(PERIOD["start"])
PERIOD_END = date.fromisoformat(PERIOD["end"])


def control_account(control_id: str) -> str:
    """The 4-digit account code a YAML close control names in its text (CC2 -> 1010, CC3 -> 1020,
    CC4 -> 2100, CC5 -> 1100, CC8 -> 2900), read from `inputs.close_controls` at run time."""
    control = next(c for c in INPUTS["close_controls"] if c["id"] == control_id)
    return re.search(r"\b(\d{4})\b", f"{control['control']} {control['pass_condition']}").group(1)


def october_day(day: int) -> str:
    """ISO date of the `day`-th day of the period in the YAML (for the tests' own journals)."""
    return (PERIOD_START + timedelta(days=day - 1)).isoformat()


def day_after_period(days: int = 1) -> str:
    return (PERIOD_END + timedelta(days=days)).isoformat()


def month_name(on: date) -> str:
    """The app's period name for the month of `on` ('Oct 2026')."""
    return on.strftime("%b %Y")


OPEN_PERIOD_NAME = month_name(PERIOD_START)
NEXT_PERIOD_NAME = month_name(PERIOD_END + timedelta(days=1))
PRIOR_PERIOD_NAME = month_name(PERIOD_START - timedelta(days=1))


def k_j2_receipt() -> dict:
    """K-J2's EUR receipt line on the bank account: amount and date from the YAML."""
    journal = next(j for j in K["expected"]["journals"] if j["id"] == "K-J2")
    line = next(line for line in journal["lines"] if line["account"] == control_account("CC3"))
    return {
        "amount_minor": line["txn_amount_minor"],
        "date": journal["gl_date"],
        "reference": f"SYNTHETIC statement row for the {journal['description']} (K-J2)",
    }


def eur_statement_spec() -> dict:
    return {
        "bank_account": INPUTS["eur_bank_statement_account"],
        "closing_minor": INPUTS["eur_bank_statement_closing_eur_minor"],
        "date": INPUTS["eur_bank_statement_date"],
        "period_start": PERIOD["start"],
        **{f"row_{key}": value for key, value in k_j2_receipt().items()},
    }


# --- the EUR statement (decision D4) ----------------------------------------------------------


def eur_ledger_balance_at(ctx: dict, on: str, user: str = "james.holloway") -> int:
    """The 1020 ledger balance in EUR at the end of the period containing `on`, read through the
    API (the balance-sheet reconciliation overview gives bank accounts in their own currency)."""
    period = bar_journeys.bar_period(ctx, on)
    page = api(
        ctx, user, "GET", "/balance-sheet-reconciliations", company_id=ctx["company"],
        period_id=period["id"],
    )  # fmt: skip
    row = next(r for r in page["rows"] if r["account"]["code"] == control_account("CC3"))
    assert row["currency_code"] == "EUR", row
    return row["gl_balance_minor"]


def import_eur_statement(ctx: dict) -> dict:
    """Day 4's statement import for BA-UK-EUR-01: opening = the 1020 EUR ledger balance at the day
    before the period (read through the API), one row = K-J2's EUR receipt, closing =
    `inputs.eur_bank_statement_closing_eur_minor`, statement date =
    `inputs.eur_bank_statement_date`. The import posts no journal and starts no reconciliation."""
    spec = eur_statement_spec()
    accounts = api(ctx, STATEMENT_ACTOR, "GET", "/bank-accounts", company_id=ctx["company"])[
        "items"
    ]
    account = next(a for a in accounts if a["code"] == spec["bank_account"])
    mappings = api(ctx, STATEMENT_ACTOR, "GET", f"/bank-accounts/{account['id']}/mappings")
    mapping = next(m for m in mappings["items"] if m["name"] == bar_journeys.MAPPING_NAME)
    day_before = date.fromisoformat(spec["period_start"]) - timedelta(1)
    opening = eur_ledger_balance_at(ctx, day_before.isoformat())
    if opening + spec["row_amount_minor"] != spec["closing_minor"]:
        raise AssertionError(
            f"EUR statement does not foot: {opening} + {spec['row_amount_minor']} "
            f"!= {spec['closing_minor']}"
        )
    csv_text = "\n".join(
        [
            ",".join(
                [
                    mapping["col_bank_txn_id"],
                    mapping["col_date"],
                    mapping["col_reference"],
                    mapping["col_amount"],
                ]
            ),
            ",".join(
                [
                    SYNTHETIC_TXN_ID,
                    spec["row_date"],
                    spec["row_reference"].replace(",", ";"),
                    amount_text(spec["row_amount_minor"]),
                ]
            ),
        ]
    )
    body = {
        "bank_account_id": account["id"],
        "mapping_id": mapping["id"],
        "statement_reference": STATEMENT_REFERENCE,
        "period_start": spec["period_start"],
        "period_end": spec["date"],
        "opening_balance": amount_text(opening),
        "closing_balance": amount_text(spec["closing_minor"]),
        "file_name": "mcuk-eur-2026-10-synthetic.csv",
        "csv_text": csv_text,
    }
    api(ctx, STATEMENT_ACTOR, "POST", "/bank-statements/preview", body)
    ctx["eur_statement"] = api(ctx, STATEMENT_ACTOR, "POST", "/bank-statements", body, 201)
    return ctx["eur_statement"]


# --- the steps between the attempts (plan D6) -------------------------------------------------


def e_j1_revaluation(ctx: dict) -> dict:
    """The proposed October revaluation (E-J1)."""
    if "e_revaluation" not in ctx:
        period = bar_journeys.bar_period(ctx, E["inputs"]["revaluation_date"])
        items = api(ctx, E_J1_PREPARER, "GET", "/fx-revaluations", company_id=ctx["company"])
        items = items["items"] if isinstance(items, dict) else items
        ctx["e_revaluation"] = next(
            r for r in items if r["status"] != "posted" and r["period"]["id"] == period["id"]
        )
    return ctx["e_revaluation"]


def approve_e_j1(ctx: dict) -> dict:
    """E-J1 approved by a user other than its preparer (alison.crowther, FD); the preparer
    (harriet.lowe) is refused with 403 `segregation_of_duties` first."""
    revaluation = e_j1_revaluation(ctx)
    path = f"/fx-revaluations/{revaluation['id']}/approve"
    refused = call(ctx, E_J1_PREPARER, "POST", path)
    assert refused.status_code == 403, refused.text
    ctx["e_j1_refusal"] = refused.json()
    ctx["e_posted"] = api(ctx, E_J1_APPROVER, "POST", path)
    return ctx["e_posted"]


def post_h_j5(ctx: dict, db=None) -> dict:
    """H-J5 through Day 4's suspense clearance: james.holloway (FM) prepares, richard.ashworth
    (FC) approves, which posts the `suspense_clearance` journal. The preparer is refused
    approval: by the API (403; the FM role does not hold the approve permission) and, when an
    engine session `db` is given, by the engine itself (403 `segregation_of_duties`). Account and
    GL date come from the YAML spec."""
    spec = h_world.H_JOURNALS["H-J5"]
    target = next(line for line in spec["lines"] if line["side"] == "Cr")
    items = api(ctx, H_J5_PREPARER, "GET", "/suspense-items", company_id=ctx["company"])
    item = next(i for i in items["items"] if i["status"] == "open")
    body = {
        "account_code": target["account"],
        "gl_date": spec["gl_date"],
        "reason": spec["description"],
    }
    path = f"/suspense-items/{item['id']}"
    api(ctx, H_J5_PREPARER, "POST", f"{path}/clearance", body)
    refused = call(ctx, H_J5_PREPARER, "POST", f"{path}/clearance/approve")
    assert refused.status_code == 403, refused.text
    ctx["h_j5_refusal"] = refused.json()
    if db is not None:
        preparer = ctx["env"].user_ids[H_J5_PREPARER]
        try:
            suspense.approve_clearance(db, preparer, item["id"])
        except DocumentError as error:
            ctx["h_j5_engine_refusal"] = error
        else:
            raise AssertionError("the engine let the preparer approve the clearance")
        finally:
            db.rollback()
    cleared = api(ctx, H_J5_APPROVER, "POST", f"{path}/clearance/approve")
    ctx["h_j5_item"] = cleared
    ctx["h_j5"] = api(
        ctx, H_J5_APPROVER, "GET", f"/journals/{cleared['clearance']['journal']['id']}"
    )
    return ctx["h_j5"]


def attempt_close(ctx: dict, db, user: str = CLOSER, period_name: str | None = None):
    """A close attempt through the engine (the API belongs to piece P7), committed."""
    env = ctx["env"]
    period_id = (
        bar_journeys.bar_period(ctx, PERIOD["end"])["id"]
        if period_name is None
        else next(p["id"] for p in _periods(ctx) if p["name"] == period_name)
    )
    try:
        result = period_close.attempt_close(db, env.user_ids[user], ctx["company"], period_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result


def _periods(ctx: dict) -> list[dict]:
    return api(ctx, "harriet.lowe", "GET", "/financial-periods", company_id=ctx["company"])


def october_period_id(ctx: dict) -> int:
    return bar_journeys.bar_period(ctx, PERIOD["end"])["id"]


def run_close_sequence(ctx: dict, db) -> dict:
    """Attempt 1 (blocked), E-J1 approved, H-J5 posted, attempt 2 (passed)."""
    first = attempt_close(ctx, db)
    approve_e_j1(ctx)
    post_h_j5(ctx, db)
    second = attempt_close(ctx, db)
    return {"attempt_1": first, "attempt_2": second}


# --- worlds -----------------------------------------------------------------------------------


def seed_register(env) -> int:
    """The control register (P6 will register it in the seed; this is a no-op after that)."""
    with env.session() as db:
        changed = seed_control_register(db)
        db.commit()
    return changed


def _before_step(ctx: dict, env) -> None:
    import_eur_statement(ctx)
    seed_register(env)


def _after_step(ctx: dict, env) -> None:
    with env.session() as db:
        run_close_sequence(ctx, db)


def _stage(template: Path, directory: Path, step) -> Path:
    env = api_factories.open_env(template, directory)
    try:
        step(api_factories.d4_context(env), env)
        return h_world.finish(env)
    finally:
        env.close()


def build_close_world(directory: Path, *, close: bool = False) -> Path:
    """The close world database with no pytest: H's `before_attempt_1` state (built as
    `h_world.build_h_world_with_map` builds the statement set, stopping before E-J1's approval
    and H-J5) + the EUR statement + the control register; with `close=True` the whole close
    sequence is run as well. Returns the path of the SQLite file."""
    directory.mkdir(parents=True, exist_ok=True)
    walked = h_world.build_d7_ledger_world(Path(tempfile.mkdtemp(dir=directory)))
    env = api_factories.open_env(walked, Path(tempfile.mkdtemp(dir=directory)))
    try:
        ctx = api_factories.d4_context(env)
        h_world.seed_definitions(env)
        bar_journeys.prepare_bar_revaluation(ctx)
        h_world.post_d1_journals(ctx)
        _before_step(ctx, env)
        if close:
            _after_step(ctx, env)
        built = h_world.finish(env)
    finally:
        env.close()
    final = directory / ("close_world_closed.sqlite3" if close else "close_world.sqlite3")
    final.write_bytes(built.read_bytes())
    return final


_BUILT: dict[str, Path] = {}


def _memo(name: str, build) -> Path:
    if name not in _BUILT or not _BUILT[name].exists():
        _BUILT[name] = build()
    return _BUILT[name]


@pytest.fixture(scope="session")
def close_before_template(request, tmp_path_factory) -> Path:
    """`h_before_template` + the EUR statement + the control register (importing module must
    expose the api_factories chain d3_template ... d7_ledger_template and the h_world fixtures)."""

    def build() -> Path:
        base = request.getfixturevalue("h_before_template")
        return _stage(base, tmp_path_factory.mktemp("close_before"), _before_step)

    return _memo("close_before", build)


@pytest.fixture(scope="session")
def close_after_template(request, tmp_path_factory) -> Path:
    def build() -> Path:
        base = request.getfixturevalue("close_before_template")
        return _stage(base, tmp_path_factory.mktemp("close_after"), _after_step)

    return _memo("close_after", build)
