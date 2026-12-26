"""Day 4 API: permissions and `allowed_actions` per role, audit rows, rollback on refusal, and
malformed-input probes (no 5xx for any junk on any Day 4 endpoint)."""

import api_factories
import bar_journeys
from api_factories import API, DAY4_ROUTES
from bar_journeys import api, call, ok
from sqlalchemy import func, select

from app.models import AuditLog

d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_env = api_factories.d4_recon_env
d4_adjusted_env = api_factories.d4_adjusted_env
d4_closed_env = api_factories.d4_closed_env
make_user = api_factories.make_user

EXTRA_USERS = {
    "an.auditor": [("AUDITOR", None)],
    "an.employee": [("EMPLOYEE", "MCUK")],
    "a.sysadmin": [("SYS_ADMIN", None)],
    "mieg.fc": [("FC", "MIEG")],
    "the.groupfd": [("GROUP_FD", None)],
}


def context(env) -> dict:
    ctx = api_factories.d4_context(env)
    for name, roles in EXTRA_USERS.items():
        make_user(env, name, roles)
    return ctx


def first_reconciliation(ctx, user="harriet.lowe") -> dict:
    item = api(ctx, user, "GET", "/reconciliations", company_id=ctx["company"])["items"][0]
    return api(ctx, user, "GET", f"/reconciliations/{item['id']}")


# --- read permissions ------------------------------------------------------------------------

READERS = [
    "harriet.lowe",
    "james.holloway",
    "richard.ashworth",
    "alison.crowther",
    "an.auditor",
    "the.groupfd",
]
NON_READERS = ["sophie.hartley", "emma.whitfield", "hannah.doyle", "an.employee", "a.sysadmin"]


def read_paths(ctx, rec) -> list[tuple[str, dict]]:
    company = {"company_id": ctx["company"]}
    return [
        ("/bank-accounts", company),
        (f"/bank-accounts/{rec['bank_account']['id']}", {}),
        (f"/bank-accounts/{rec['bank_account']['id']}/mappings", {}),
        ("/bank-statements", company),
        (f"/bank-statements/{rec['statement_id']}", {}),
        ("/reconciliations", company),
        (f"/reconciliations/{rec['id']}", {}),
        ("/suspense-items", company),
    ]


def test_the_readers_see_every_bank_page_and_the_others_get_403(d4_recon_env):
    ctx = context(d4_recon_env)
    rec = first_reconciliation(ctx)
    for user in READERS:
        for path, params in read_paths(ctx, rec):
            response = call(ctx, user, "GET", path, **params)
            assert response.status_code == 200, (user, path, response.text)
    for user in NON_READERS:
        for path, params in read_paths(ctx, rec):
            response = call(ctx, user, "GET", path, **params)
            assert response.status_code == 403, (user, path)
            assert response.json()["detail"]["code"] == "forbidden"


def test_another_company_gets_404_not_403_everywhere(d4_recon_env):
    ctx = context(d4_recon_env)
    rec = first_reconciliation(ctx)
    for path, params in read_paths(ctx, rec):
        assert call(ctx, "mieg.fc", "GET", path, **params).status_code == 404, path
    for path in ("/run-matching", "/submit", "/sign-off"):
        response = call(ctx, "mieg.fc", "POST", f"/reconciliations/{rec['id']}{path}")
        assert response.status_code == 404, path
        assert response.json()["detail"]["code"] == "not_found"


def test_the_auditor_reads_everything_and_is_offered_nothing(d4_adjusted_env):
    ctx = context(d4_adjusted_env)
    rec = first_reconciliation(ctx)
    view = api(ctx, "an.auditor", "GET", f"/reconciliations/{rec['id']}")
    assert view["allowed_actions"] == []
    assert all(m["allowed_actions"] == [] for m in view["matches"])
    assert all(e["allowed_actions"] == [] for e in view["exceptions"])
    assert all(a["allowed_actions"] == [] for a in view["adjustments"])
    accounts = api(ctx, "an.auditor", "GET", "/bank-accounts", company_id=ctx["company"])["items"]
    assert all(a["allowed_actions"] == [] for a in accounts)
    statement = api(ctx, "an.auditor", "GET", f"/bank-statements/{rec['statement_id']}")
    assert statement["allowed_actions"] == []
    item = api(ctx, "an.auditor", "GET", "/suspense-items", company_id=ctx["company"])["items"][0]
    assert item["allowed_actions"] == []
    writes = [
        ("POST", f"/reconciliations/{rec['id']}/run-matching", None),
        ("POST", f"/reconciliations/{rec['id']}/submit", None),
        ("POST", f"/reconciliations/{rec['id']}/sign-off", None),
        ("POST", f"/reconciliations/{rec['id']}/adjustments", {"kind": "suspense"}),
        ("POST", f"/suspense-items/{item['id']}/clearance", {
            "account_code": "1210", "gl_date": "2026-11-02", "reason": "Not allowed to do this",
        }),
        ("POST", "/reconciliations", {"statement_id": rec["statement_id"]}),
    ]  # fmt: skip
    for method, path, body in writes:
        response = call(ctx, "an.auditor", method, path, body)
        assert response.status_code == 403, path
        assert response.json()["detail"]["code"] == "forbidden"


# --- allowed_actions per role ----------------------------------------------------------------


def test_allowed_actions_on_an_open_reconciliation_follow_the_role(d4_recon_env):
    ctx = context(d4_recon_env)
    rec = first_reconciliation(ctx)
    preparer = ["run_matching", "manual_match", "decide_proposal", "propose_adjustment"]
    expected = {
        "harriet.lowe": preparer,  # treasury analyst: prepares
        "james.holloway": preparer,  # finance manager: prepares
        "richard.ashworth": [],  # financial controller: approves only
        "alison.crowther": [],
        "the.groupfd": [],
        "an.auditor": [],
        "sophie.hartley": None,  # no bank.read: 403
    }
    for user, actions in expected.items():
        response = call(ctx, user, "GET", f"/reconciliations/{rec['id']}")
        if actions is None:
            assert response.status_code == 403
        else:
            assert ok(response)["allowed_actions"] == actions, user
    proposal = next(e for e in rec["exceptions"] if e["exception_type"] == "reference_mismatch")
    james = api(ctx, "james.holloway", "GET", f"/reconciliations/{rec['id']}")
    assert next(e for e in james["exceptions"] if e["id"] == proposal["id"])["allowed_actions"] == [
        "confirm",
        "reject",
    ]
    richard = api(ctx, "richard.ashworth", "GET", f"/reconciliations/{rec['id']}")
    assert (
        next(e for e in richard["exceptions"] if e["id"] == proposal["id"])["allowed_actions"] == []
    )


def test_allowed_actions_move_with_the_status_and_the_approver_rules(d4_adjusted_env):
    ctx = context(d4_adjusted_env)
    rec = first_reconciliation(ctx)
    rid = rec["id"]
    assert rec["allowed_actions"] == ["run_matching", "manual_match", "submit"]
    assert api(ctx, "james.holloway", "GET", f"/reconciliations/{rid}")["allowed_actions"] == [
        "run_matching",
        "manual_match",
        "submit",
    ]
    assert api(ctx, "richard.ashworth", "GET", f"/reconciliations/{rid}")["allowed_actions"] == []
    api(ctx, "harriet.lowe", "POST", f"/reconciliations/{rid}/submit")
    expected = {
        "harriet.lowe": [],
        "james.holloway": [],  # a preparer, but a sign-off is not theirs to take
        "richard.ashworth": ["sign_off", "reject_signoff"],
        "alison.crowther": ["sign_off", "reject_signoff"],
        "the.groupfd": ["sign_off", "reject_signoff"],
        "an.auditor": [],
    }
    for user, actions in expected.items():
        view = api(ctx, user, "GET", f"/reconciliations/{rid}")
        assert view["allowed_actions"] == actions, user
    assert (
        api(ctx, "alison.crowther", "POST", f"/reconciliations/{rid}/sign-off")["status"]
        == "closed"
    )


def test_the_sign_off_action_is_withheld_while_something_blocks_it(d4_recon_env):
    ctx = context(d4_recon_env)
    rec = first_reconciliation(ctx)
    assert "submit" not in rec["allowed_actions"]  # the difference is not nil, proposals are open
    bar_journeys.confirm_bar_proposals(ctx, rec)
    ctx["rec0"] = rec
    after = api(ctx, "harriet.lowe", "GET", f"/reconciliations/{rec['id']}")
    assert "submit" not in after["allowed_actions"]  # fees and unmatched bank items are still open
    assert "propose_adjustment" in after["allowed_actions"]
    bar_journeys.post_bar_adjustments(ctx, after)
    adjusted = api(ctx, "harriet.lowe", "GET", f"/reconciliations/{rec['id']}")
    assert "submit" in adjusted["allowed_actions"]
    assert "propose_adjustment" not in adjusted["allowed_actions"]  # nothing left to adjust


def test_an_adjustment_is_offered_to_approvers_other_than_its_preparer_only(d4_recon_env):
    ctx = context(d4_recon_env)
    rec = first_reconciliation(ctx)
    pending = api(ctx, "harriet.lowe", "POST", f"/reconciliations/{rec['id']}/adjustments",
                  {"kind": "bank_charges"}, 201)  # fmt: skip
    (adjustment,) = pending["adjustments"]
    for user, actions in {
        "harriet.lowe": [],
        "richard.ashworth": ["approve", "reject"],
        "alison.crowther": ["approve", "reject"],
        "james.holloway": [],  # prepares, does not approve
        "an.auditor": [],
    }.items():
        view = api(ctx, user, "GET", f"/reconciliations/{rec['id']}")
        assert view["adjustments"][0]["id"] == adjustment["id"]
        assert view["adjustments"][0]["allowed_actions"] == actions, user


# --- audit rows and rollback -----------------------------------------------------------------


def audit_actions(env) -> dict[str, set[int]]:
    with env.session() as db:
        rows = db.execute(select(AuditLog.action, AuditLog.actor_user_id)).all()
    result: dict[str, set[int]] = {}
    for action, actor in rows:
        result.setdefault(action, set()).add(actor)
    return result


def test_every_workflow_step_of_the_bar_is_audited_with_its_actor(d4_closed_env):
    env = d4_closed_env
    actions = audit_actions(env)
    ids = env.user_ids
    expected = {
        "bank_statement.imported": "harriet.lowe",
        "reconciliation_session.created": "harriet.lowe",
        "reconciliation_session.matched": "harriet.lowe",
        "reconciliation_match.matched": "harriet.lowe",
        "reconciliation_adjustment.prepared": "harriet.lowe",
        "reconciliation_adjustment.approved": "richard.ashworth",
        "reconciliation_adjustment.posted": "richard.ashworth",
        "suspense_item.created": "richard.ashworth",
        "reconciliation_session.submitted": "harriet.lowe",
        "reconciliation_session.signed_off": "richard.ashworth",
    }
    for action, user in expected.items():
        assert ids[user] in actions.get(action, set()), action


def test_proposal_decisions_unmatches_clearances_and_reviews_are_audited(d4_adjusted_env):
    env = d4_adjusted_env
    ctx = context(env)
    rec = first_reconciliation(ctx)
    rid = rec["id"]
    ids = bar_journeys.labels(rec)
    match = next(m for m in rec["matches"] if m["rule"] == "R2_confirmed")
    api(ctx, "harriet.lowe", "POST", f"/reconciliations/{rid}/matches/{match['id']}/reverse",
        {"reason": "Undo the confirmed match"})  # fmt: skip
    after = first_reconciliation(ctx)
    proposal = next(
        e
        for e in after["exceptions"]
        if e["exception_type"] == "reference_mismatch" and e["status"] == "open"
    )
    api(ctx, "harriet.lowe", "POST", f"/reconciliations/{rid}/exceptions/{proposal['id']}/reject",
        {"reason": "Not the same supplier"})  # fmt: skip
    item = api(ctx, "harriet.lowe", "GET", "/suspense-items", company_id=ctx["company"])["items"][0]
    clearance = {"account_code": "1210", "gl_date": "2026-11-02", "reason": "Refund of a deposit"}
    api(ctx, "harriet.lowe", "POST", f"/suspense-items/{item['id']}/clearance", clearance)
    api(ctx, "richard.ashworth", "POST", f"/suspense-items/{item['id']}/clearance/approve")
    periods = api(ctx, "richard.ashworth", "GET", "/financial-periods", company_id=ctx["company"])
    period = next(p for p in periods if p["name"] == "Oct 2026")
    body = {"company_id": ctx["company"], "period_id": period["id"], "account_code": "2900",
            "explanation": "Open item cleared"}  # fmt: skip
    record = api(ctx, "james.holloway", "POST", "/balance-sheet-reconciliations", body, 201)
    api(ctx, "richard.ashworth", "POST", f"/balance-sheet-reconciliations/{record['id']}/review")
    actions = audit_actions(env)
    user = env.user_ids
    assert user["harriet.lowe"] in actions["reconciliation_match.unmatched"]
    assert user["harriet.lowe"] in actions["reconciliation_session.proposal_rejected"]
    assert user["harriet.lowe"] in actions["suspense_item.prepared"]
    assert user["richard.ashworth"] in actions["suspense_item.approved"]
    assert user["richard.ashworth"] in actions["suspense_item.cleared"]
    assert user["james.holloway"] in actions["balance_sheet_reconciliation.prepared"]
    assert user["richard.ashworth"] in actions["balance_sheet_reconciliation.approved"]
    assert ids["S04"] != ids["S10"]


def audit_count(env) -> int:
    with env.session() as db:
        return db.scalar(select(func.count()).select_from(AuditLog))


def test_a_refused_request_changes_nothing_and_writes_no_audit_row(d4_recon_env):
    env = d4_recon_env
    ctx = context(env)
    rec = first_reconciliation(ctx)
    ids = bar_journeys.labels(rec)
    before = audit_count(env)
    totals_differ = {"bank_transaction_ids": [ids["S07"]], "ledger_entry_ids": [ids["L8"]]}
    refused = [
        ("/manual-matches", {**totals_differ, "reason": "Totals differ"}),
        ("/submit", None),
        ("/adjustments", {"kind": "nonsense"}),
        ("/matches/99999/reverse", {"reason": "No such match"}),
    ]  # fmt: skip
    for path, body in refused:
        response = call(ctx, "harriet.lowe", "POST", f"/reconciliations/{rec['id']}{path}", body)
        assert response.status_code in (404, 409, 422), path
    assert audit_count(env) == before
    after = first_reconciliation(ctx)
    assert after["matches"] == rec["matches"] and after["figures"] == rec["figures"]
    assert after["status"] == "in_progress"


# --- malformed input -------------------------------------------------------------------------

JUNK_BODIES = [
    None,
    {},
    [],
    [1, 2],
    "text",
    5,
    True,
    {"surplus": 1},
    {"reason": None},
    {"reason": "\x00\x01\x02\x03\x04"},
    {"reason": "é" * 600},
    {"kind": ["suspense"]},
    {"kind": {"a": 1}},
    {"statement_id": 10**30},
    {"bank_transaction_ids": "1", "ledger_entry_ids": 2, "reason": "valid reason"},
    {"bank_transaction_ids": [10**30], "ledger_entry_ids": [-1], "reason": "valid reason"},
    {"csv_text": 1, "bank_account_id": "1"},
    {"company_id": 10**30, "period_id": -5, "account_code": "' OR 1=1 --"},
    {"account_code": "1210", "gl_date": "9999-99-99", "reason": "valid reason"},
    {"name": "x" * 500, "code": "../../etc/passwd"},
]
JUNK_IDS = ["0", "abc", "99999999999999999999", "1%20OR%201%3D1"]
JUNK_QUERIES = [
    {"company_id": "abc"},
    {"company_id": "0"},
    {"company_id": "1", "limit": "0"},
    {"company_id": "1", "offset": "-1"},
    {"company_id": "1", "status": "x'; DROP TABLE users;--"},
    {"company_id": "1", "bank_account_id": "-3", "period_id": "x"},
    {"company_id": "1", "period_id": "99999999999999999999"},
]


def concrete(path: str, value: str) -> str:
    import re

    return re.sub(r"\{[a-z_]+\}", value, path)


def test_no_endpoint_answers_500_to_junk_bodies_ids_or_queries(d4_recon_env):
    env = d4_recon_env
    ctx = context(env)
    rec = first_reconciliation(ctx)
    clients = {
        user: bar_journeys.user_client(ctx, user) for user in ("harriet.lowe", "richard.ashworth")
    }
    checked = 0
    for number, (method, path) in enumerate(sorted(DAY4_ROUTES)):
        # alternate the caller: a preparer and an approver reach different branches
        for user, client in list(clients.items())[number % 2 :][:1]:
            for value in ["1", *JUNK_IDS]:
                url = f"{API}{concrete(path, value)}"
                if method == "GET":
                    for query in JUNK_QUERIES:
                        response = client.get(url, params=query)
                        assert response.status_code < 500, (user, url, query, response.text)
                        checked += 1
                    continue
                for body in JUNK_BODIES:
                    response = client.request(method, url, json=body)
                    assert response.status_code < 500, (user, method, url, body, response.text)
                    checked += 1
            # a body that is not JSON at all, and a JSON body of the wrong content type
            url = f"{API}{concrete(path, '1')}"
            if method != "GET":
                for content in (b"{not json", b"", b"\xff\xfe\x00", b"[" * 5000):
                    response = client.request(
                        method, url, content=content, headers={"content-type": "application/json"}
                    )
                    assert response.status_code < 500, (method, url, content[:20])
                    checked += 1
                response = client.request(
                    method, url, content=b"a=1", headers={"content-type": "text/plain"}
                )
                assert response.status_code < 500
    assert checked > 1500
    # nothing the probes did broke the reconciliation
    again = api(ctx, "harriet.lowe", "GET", f"/reconciliations/{rec['id']}")
    assert again["session_number"] == rec["session_number"]


def test_unknown_methods_and_paths_under_the_day4_prefixes_are_clean_404_or_405(d4_recon_env):
    ctx = context(d4_recon_env)
    client = bar_journeys.user_client(ctx, "harriet.lowe")
    for method, path in (
        ("DELETE", "/reconciliations/1"),
        ("PATCH", "/bank-accounts/1"),
        ("PUT", "/reconciliations/1"),
        ("GET", "/reconciliations/1/matches"),
        ("POST", "/suspense-items"),
        ("GET", "/bank-statements/preview"),
    ):
        response = client.request(method, f"{API}{path}")
        assert response.status_code in (404, 405, 422), (method, path)
