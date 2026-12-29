"""The isolated H world (Day 8, plan D2 and Phase B adjustments 2-5): H's posted set reproduced
through the app's EXISTING routes, from the frozen bar YAML, with no figure typed.

Pytest session fixtures (built once per session into template files; tests copy them with
`api_factories.open_env`; nobody changes a template):
- `h_shared_template`   = `d7_ledger_template` + the report definitions + E-J1 prepared (Proposed).
  This mirrors the shared e2e database today (no SC-J1, no H-J1..H-J4, no H-J5).
- `h_before_template`   = that + SC-J1 (Day 3 supplier invoice MCS-2026-112 from SUP-UK-MIDCV on
  project LCT: entered by sophie.hartley, approved by james.holloway) + H-J1..H-J4 (manual journals
  prepared and submitted by james.holloway, approved and posted by richard.ashworth): H's
  `before_attempt_1` state.
- `h_statement_template` = that + E-J1 approved (richard.ashworth approves what harriet.lowe
  prepared) + H-J5 through Day 4's suspense clearance (harriet.lowe prepares, richard.ashworth
  approves): H's statement-date posted set.

Plain step functions (for API tests and scripts; `ctx` is `api_factories.d4_context(env)`):
`post_d1_journals(ctx)`, `approve_e_j1(ctx)`, `post_h_j5(ctx)`, and `build_h_world(directory)`,
which needs no pytest and builds the whole chain from a freshly migrated, seeded database,
returning the path of the finished SQLite file (`build_h_world_with_map` also returns the map of
bar journal id to app journal id). The Day 4-7 chain is repeated here as plain code because
api_factories only has it as fixtures (api_factories.py is not edited).
"""

import shutil
import tempfile
from pathlib import Path

import api_factories
import bar_journeys
import pytest
from bar_journeys import E, H, api, journals_of

from app.demo_data.reporting import seed_report_definitions

# Journal types of the manual H journals (labels, not figures).
H_JOURNAL_TYPES = {"H-J1": "accrual", "H-J2": "prepayment", "H-J3": "standard", "H-J4": "standard"}
SC_PREPARER, SC_APPROVER = "sophie.hartley", "james.holloway"
MANUAL_PREPARER, MANUAL_APPROVER = "james.holloway", "richard.ashworth"
CLEARANCE_PREPARER, CLEARANCE_APPROVER = "harriet.lowe", "richard.ashworth"

H_JOURNALS = journals_of(H)
BEFORE_ATTEMPT_1 = H["inputs"]["close_sequence"]["before_attempt_1"]["posted"]
BETWEEN_ATTEMPTS = H["inputs"]["close_sequence"]["between_attempt_1_and_2"]
OTHER_SCENARIO_FILES = {
    item["id"]: item["scenario_file"] for item in H["expected"]["journals_from_other_scenarios"]
}


def spec_of(journal_id: str) -> dict:
    """The YAML journal spec for a bar journal id (H's own, else its scenario file's)."""
    if journal_id in H_JOURNALS:
        return H_JOURNALS[journal_id]
    letter = OTHER_SCENARIO_FILES[journal_id].removeprefix("scenario-").removesuffix(".yaml")
    return journals_of(bar_journeys.load(letter))[journal_id]


# --- the steps --------------------------------------------------------------------------------


def sc_j1_spec() -> dict:
    return H_JOURNALS["SC-J1"]


def post_sc_j1(ctx: dict) -> dict:
    """SC-J1 as a Day 3 supplier invoice (no purchase order: match status `not_required`),
    entered and submitted by the AP officer, approved by a second user: the invoice posts the
    journal. Every value comes from the SC-J1 spec."""
    spec = sc_j1_spec()
    debit = next(line for line in spec["lines"] if line["side"] == "Dr")
    credit = next(line for line in spec["lines"] if line["side"] == "Cr")
    body = {
        "company_id": ctx["company"],
        "counterparty_code": credit["dimensions"]["supplier"],
        "supplier_invoice_number": credit["dimensions"]["invoice"],
        "invoice_date": spec["gl_date"],
        "lines": [
            {
                "description": spec["description"],
                "account_code": debit["account"],
                "project_code": debit["dimensions"]["project"],
                "amount_minor": debit["txn_amount_minor"],
            }
        ],
    }
    invoice = api(ctx, SC_PREPARER, "POST", "/supplier-invoices", body, 201)
    api(ctx, SC_PREPARER, "POST", f"/supplier-invoices/{invoice['id']}/submit")
    ctx["sc_j1_invoice"] = api(
        ctx, SC_APPROVER, "POST", f"/supplier-invoices/{invoice['id']}/approve"
    )
    return ctx["sc_j1_invoice"]


def post_manual_h_journal(ctx: dict, journal_id: str) -> dict:
    """One manual journal H-J1..H-J4 with the lines of its spec (project dimension included)."""
    spec = H_JOURNALS[journal_id]
    lines = []
    for line in spec["lines"]:
        entry = {
            "account_code": line["account"],
            "side": line["side"],
            "amount_minor": line["txn_amount_minor"],
        }
        if "project" in line["dimensions"]:
            entry["project_code"] = line["dimensions"]["project"]
        lines.append(entry)
    body = {
        "company_id": ctx["company"],
        "journal_type": H_JOURNAL_TYPES[journal_id],
        "gl_date": spec["gl_date"],
        "description": spec["description"],
        "reference": journal_id,
        "lines": lines,
    }
    draft = api(ctx, MANUAL_PREPARER, "POST", "/journals", body, 201)
    jid = draft["id"]
    api(ctx, MANUAL_PREPARER, "POST", f"/journals/{jid}/submit")
    api(ctx, MANUAL_APPROVER, "POST", f"/journals/{jid}/approve")
    return api(ctx, MANUAL_APPROVER, "POST", f"/journals/{jid}/post")


def post_d1_journals(ctx: dict) -> dict:
    """Decision D1: SC-J1 then H-J1..H-J4, all through the app (the shared e2e database's step)."""
    post_sc_j1(ctx)
    ctx["h_manual"] = {
        journal_id: post_manual_h_journal(ctx, journal_id) for journal_id in H_JOURNAL_TYPES
    }
    return ctx


def approve_e_j1(ctx: dict) -> dict:
    """E-J1 approved (approver differs from the preparer) and so posted. Needs `e_revaluation`
    in ctx (set by `prepare_bar_revaluation`); finds the proposed revaluation when it is absent."""
    if "e_revaluation" not in ctx:
        period = bar_journeys.bar_period(ctx, E["inputs"]["revaluation_date"])
        items = api(ctx, "harriet.lowe", "GET", "/fx-revaluations", company_id=ctx["company"])
        items = items["items"] if isinstance(items, dict) else items
        ctx["e_revaluation"] = next(
            r for r in items if r["status"] != "posted" and r["period"]["id"] == period["id"]
        )
    return bar_journeys.approve_bar_revaluation(ctx)


def post_h_j5(ctx: dict) -> dict:
    """H-J5 through Day 4's suspense clearance: harriet.lowe prepares, richard.ashworth approves
    (which posts the `suspense_clearance` journal). Account and GL date come from the spec."""
    spec = H_JOURNALS["H-J5"]
    target = next(line for line in spec["lines"] if line["side"] == "Cr")
    items = api(ctx, CLEARANCE_PREPARER, "GET", "/suspense-items", company_id=ctx["company"])
    item = next(i for i in items["items"] if i["status"] == "open")
    body = {
        "account_code": target["account"],
        "gl_date": spec["gl_date"],
        "reason": spec["description"],
    }
    path = f"/suspense-items/{item['id']}"
    api(ctx, CLEARANCE_PREPARER, "POST", f"{path}/clearance", body)
    cleared = api(ctx, CLEARANCE_APPROVER, "POST", f"{path}/clearance/approve")
    ctx["h_j5_item"] = cleared
    ctx["h_j5"] = api(
        ctx, CLEARANCE_APPROVER, "GET", f"/journals/{cleared['clearance']['journal']['id']}"
    )
    return ctx["h_j5"]


# --- database copies --------------------------------------------------------------------------


def seed_definitions(env) -> None:
    """The statement definitions (idempotent; P4's seed also writes them)."""
    with env.session() as db:
        seed_report_definitions(db)
        db.commit()


def finish(env) -> Path:
    env.engine.dispose()
    return Path(env.engine.url.database)


def _stage(template: Path, directory: Path, step) -> Path:
    env = api_factories.open_env(template, directory)
    try:
        step(api_factories.d4_context(env), env)
        return finish(env)
    finally:
        env.close()


def _shared_step(ctx: dict, env) -> None:
    seed_definitions(env)
    bar_journeys.prepare_bar_revaluation(ctx)


def _before_step(ctx: dict, env) -> None:
    post_d1_journals(ctx)


def _statement_step(ctx: dict, env) -> None:
    approve_e_j1(ctx)
    post_h_j5(ctx)


_BUILT: dict[str, Path] = {}


def _memo(name: str, build) -> Path:
    """Build each template once per process even when several test modules import the fixture."""
    if name not in _BUILT or not _BUILT[name].exists():
        _BUILT[name] = build()
    return _BUILT[name]


@pytest.fixture(scope="session")
def h_shared_template(request, tmp_path_factory) -> Path:
    """`d7_ledger_template` + definitions + E-J1 prepared (importing module must expose the
    api_factories chain d3_template ... d7_ledger_template)."""

    def build() -> Path:
        base = request.getfixturevalue("d7_ledger_template")
        return _stage(base, tmp_path_factory.mktemp("h_shared"), _shared_step)

    return _memo("shared", build)


@pytest.fixture(scope="session")
def h_before_template(request, tmp_path_factory) -> Path:
    def build() -> Path:
        base = request.getfixturevalue("h_shared_template")
        return _stage(base, tmp_path_factory.mktemp("h_before"), _before_step)

    return _memo("before", build)


@pytest.fixture(scope="session")
def h_statement_template(request, tmp_path_factory) -> Path:
    def build() -> Path:
        base = request.getfixturevalue("h_before_template")
        return _stage(base, tmp_path_factory.mktemp("h_statement"), _statement_step)

    return _memo("statement", build)


# --- outside pytest ---------------------------------------------------------------------------


def build_d7_ledger_world(directory: Path) -> Path:
    """The Day 4-7 chain of api_factories' fixtures as plain code, in one database: seeded; A, B,
    C walked and the scenario D ledger side posted; the bar statement imported, reconciled,
    adjusted and signed off; Day 5 (contract, K-J1, K-J2, BF-J1), Day 6 (F, C-J3) and Day 7 (G,
    B cost flow)."""
    base = api_factories.seeded_template(directory)
    (directory / "walk").mkdir()
    env = api_factories.open_env(base, directory / "walk")
    try:
        ctx = bar_journeys.walk_abc(env)
        bar_journeys.post_ledger_side(ctx)
        ctx = api_factories.d4_context(env)
        bar_journeys.import_bar_statement(ctx)
        bar_journeys.start_bar_reconciliation(ctx)
        ctx = api_factories.d4_context(env)
        rec = api_factories._first_reconciliation(ctx)
        bar_journeys.adjust_bar_reconciliation(ctx)
        ctx = api_factories.d4_context(env)
        rec = api_factories._first_reconciliation(ctx)
        bar_journeys.sign_off_bar_reconciliation(ctx, rec)
        ctx = api_factories.d4_context(env)
        bar_journeys.walk_day5(ctx)
        bar_journeys.walk_day6(ctx)
        bar_journeys.walk_day7(ctx)
        return finish(env)
    finally:
        env.close()


def journal_signature(journal: dict) -> tuple:
    return (
        journal["gl_date"],
        tuple(
            (
                line["account"]["code"],
                line["side"],
                line["currency_code"],
                line["transaction_amount_minor"],
                line["functional_amount_minor"],
            )
            for line in sorted(journal["lines"], key=lambda ln: ln["line_number"])
        ),
    )


def spec_signature(spec: dict) -> tuple:
    return (
        spec["gl_date"],
        tuple(
            (
                line["account"],
                line["side"],
                line["txn_currency"],
                line["txn_amount_minor"],
                line["functional_amount_minor"],
            )
            for line in sorted(spec["lines"], key=lambda ln: ln["line"])
        ),
    )


def october_journals(ctx: dict) -> list[dict]:
    """The posted MCUK journals with a GL date in October 2026, in full (through the API)."""
    start, end = H["inputs"]["period"]["start"], H["inputs"]["period"]["end"]
    response = bar_journeys.call(
        ctx, "richard.ashworth", "GET", "/journals", company_id=ctx["company"], status="posted"
    )
    posted = bar_journeys.ok(response)
    return [
        api(ctx, "richard.ashworth", "GET", f"/journals/{j['id']}")
        for j in posted
        if start <= j["gl_date"] <= end
    ]


def journal_map(ctx: dict, bar_ids=None) -> dict[str, int]:
    """Bar journal id -> app journal id for the posted October set: each journal is matched to the
    YAML spec whose gl_date, accounts, sides, currencies and amounts equal its own (a spec matched
    by no journal, or one matched twice, raises)."""
    wanted = list(bar_ids or [*BEFORE_ATTEMPT_1, "E-J1", "H-J5"])
    by_signature: dict[tuple, list[str]] = {}
    for bar_id in wanted:
        by_signature.setdefault(spec_signature(spec_of(bar_id)), []).append(bar_id)
    found: dict[str, int] = {}
    for journal in october_journals(ctx):
        ids = by_signature.get(journal_signature(journal), [])
        if len(ids) == 1:
            found[ids[0]] = journal["id"]
        elif len(ids) > 1:
            raise AssertionError(f"journal {journal['id']} matches several specs: {ids}")
    missing = sorted(set(wanted) - set(found))
    if missing:
        raise AssertionError(f"no posted journal equals the YAML spec of {missing}")
    return found


def build_h_world_with_map(directory: Path) -> tuple[Path, dict[str, int]]:
    directory.mkdir(parents=True, exist_ok=True)
    walked = build_d7_ledger_world(Path(tempfile.mkdtemp(dir=directory)))
    env = api_factories.open_env(walked, Path(tempfile.mkdtemp(dir=directory)))
    try:
        ctx = api_factories.d4_context(env)
        seed_definitions(env)
        bar_journeys.prepare_bar_revaluation(ctx)
        post_d1_journals(ctx)
        approve_e_j1(ctx)
        post_h_j5(ctx)
        mapping = journal_map(ctx)
        result = finish(env)
    finally:
        env.close()
    final = directory / "h_world.sqlite3"
    shutil.copy(result, final)
    return final, mapping


def build_h_world(directory: Path) -> Path:
    """The finished isolated H database (H's statement-date posted set) in `directory`."""
    return build_h_world_with_map(directory)[0]
