"""Day 4 API: reconciliation workflow endpoints beyond the bar path (the bar path is in
test_api_d4_bar.py): listing, run-matching, manual matches and their reversal, rejected proposals,
rejected adjustments, blocked submit and sign-off, the suspense register and its clearance.

Runs on copies of the database with the bar statement imported and its reconciliation started
(`d4_recon_env`), or with the adjustments posted (`d4_adjusted_env`). Statement rows and ledger
lines are found by their YAML labels (S01.., L1..).
"""

import api_factories
import pytest
from bar_journeys import D, api, call, labels, ok

d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_env = api_factories.d4_recon_env
d4_adjusted_env = api_factories.d4_adjusted_env
make_user = api_factories.make_user


def started(env):
    ctx = api_factories.d4_context(env)
    make_user(env, "dual.user", [("FM", "MCUK"), ("FC", "MCUK")])
    item = api(ctx, "harriet.lowe", "GET", "/reconciliations", company_id=ctx["company"])["items"][
        0
    ]
    rec = api(ctx, "harriet.lowe", "GET", f"/reconciliations/{item['id']}")
    ctx["rec"], ctx["labels"] = rec, labels(rec)
    return ctx


@pytest.fixture
def ctx(d4_recon_env):
    return started(d4_recon_env)


@pytest.fixture
def adjusted(d4_adjusted_env):
    return started(d4_adjusted_env)


def post(ctx, user, path, body=None, status=200):
    return api(ctx, user, "POST", f"/reconciliations/{ctx['rec']['id']}{path}", body, status)


def refused(ctx, user, path, body=None):
    response = call(ctx, user, "POST", f"/reconciliations/{ctx['rec']['id']}{path}", body)
    return response.status_code, response.json()["detail"]


def exceptions_of(rec: dict, exception_type: str, status: str | None = None) -> list[dict]:
    return [
        e
        for e in rec["exceptions"]
        if e["exception_type"] == exception_type and (status is None or e["status"] == status)
    ]


# --- reading ---------------------------------------------------------------------------------


def test_the_list_filters_by_account_and_status_and_shows_the_live_difference(ctx):
    rec = ctx["rec"]
    page = api(ctx, "james.holloway", "GET", "/reconciliations", company_id=ctx["company"])
    assert page["total"] == 1
    (item,) = page["items"]
    assert item["id"] == rec["id"] and item["status"] == "in_progress"
    assert item["bank_account"]["code"] == D["inputs"]["account"]["bank_account"]
    assert item["statement_reference"] == "MCUK-OCT-2026"
    assert item["unreconciled_difference_minor"] == rec["figures"]["unreconciled_difference_minor"]
    assert item["open_exceptions"] == len([e for e in rec["exceptions"] if e["status"] == "open"])
    assert item["signed_off_by"] is None and item["signed_off_at"] is None
    base = {"company_id": ctx["company"]}
    account = rec["bank_account"]["id"]
    assert (
        api(ctx, "james.holloway", "GET", "/reconciliations", **base, bank_account_id=account)[
            "total"
        ]
        == 1
    )
    assert (
        api(ctx, "james.holloway", "GET", "/reconciliations", **base, bank_account_id=account + 1)[
            "total"
        ]
        == 0
    )
    assert (
        ok(call(ctx, "james.holloway", "GET", "/reconciliations", **base, status="in_progress"))[
            "total"
        ]
        == 1
    )
    assert (
        ok(call(ctx, "james.holloway", "GET", "/reconciliations", **base, status="closed"))["total"]
        == 0
    )
    assert (
        call(ctx, "james.holloway", "GET", "/reconciliations", **base, status="bogus").status_code
        == 422
    )


def test_the_detail_carries_rules_rows_lines_matches_and_exceptions(ctx):
    rec = ctx["rec"]
    assert rec["rules"]["date_tolerance_days"] == 3 and rec["rules"]["fee_keywords"] == "FEE,CHARGE"
    assert len(rec["rows"]) == 11
    assert len(rec["ledger_lines"]) == len(D["inputs"]["ledger_lines"]) == 9
    assert rec["signoff_rejection"] is None and rec["submitted_by"] is None
    line = next(ln for ln in rec["ledger_lines"] if ln["ledger_entry_id"] == ctx["labels"]["L1"])
    assert line["gl_date"] == D["inputs"]["ledger_lines"][0]["date"]
    assert line["currency_code"] == "GBP" and line["journal"]["journal_number"]
    assert line["reference"] == "INV-UK-1187" and line["bank_ref"] == "BT-1001"  # from the R1 match
    open_line = next(
        ln for ln in rec["ledger_lines"] if ln["ledger_entry_id"] == ctx["labels"]["L8"]
    )
    assert open_line["bank_ref"] is None
    assert call(ctx, "harriet.lowe", "GET", "/reconciliations/999999").status_code == 404


# --- run matching ----------------------------------------------------------------------------


def test_run_matching_again_keeps_matches_and_proposals(ctx):
    before = ctx["rec"]
    after = post(ctx, "harriet.lowe", "/run-matching")
    assert {m["id"] for m in after["matches"]} == {m["id"] for m in before["matches"]}
    assert after["figures"] == before["figures"]
    open_before = {
        (e["exception_type"], e["bank_transaction_id"], e["ledger_entry_id"])
        for e in before["exceptions"]
        if e["status"] == "open"
    }
    open_after = {
        (e["exception_type"], e["bank_transaction_id"], e["ledger_entry_id"])
        for e in after["exceptions"]
        if e["status"] == "open"
    }
    assert open_before == open_after  # superseded copies are not listed


def test_run_matching_is_for_preparers_on_an_open_reconciliation(ctx):
    for user in ("richard.ashworth", "sophie.hartley"):
        status, detail = refused(ctx, user, "/run-matching")
        assert (status, detail["code"]) == (403, "forbidden")


# --- manual matches --------------------------------------------------------------------------


def manual(
    ctx, banks, ledgers, reason="Matched by hand for the test", user="harriet.lowe", status=201
):
    ids = ctx["labels"]
    body = {
        "bank_transaction_ids": [ids[b] for b in banks],
        "ledger_entry_ids": [ids[ledger] for ledger in ledgers],
        "reason": reason,
    }
    return post(ctx, user, "/manual-matches", body, status)


def test_a_manual_match_is_made_and_undone_and_the_proposal_returns(ctx):
    ids = ctx["labels"]
    matched = manual(ctx, ["S04"], ["L3"], "Transposed reference 3302 to 3320")
    (match,) = [m for m in matched["matches"] if m["rule"] == "manual"]
    assert match["match_type"] == "manual" and match["status"] == "active"
    assert match["bank_transaction_ids"] == [ids["S04"]] and match["ledger_entry_ids"] == [
        ids["L3"]
    ]
    assert match["reason"] == "Transposed reference 3302 to 3320"
    assert match["created_by"]["id"] == ctx["env"].user_ids["harriet.lowe"]
    assert match["allowed_actions"] == ["reverse"]
    assert next(r for r in matched["rows"] if r["id"] == ids["S04"])["status"] == "matched"
    assert not [
        e
        for e in matched["exceptions"]
        if e["ledger_entry_id"] == ids["L3"] and e["status"] == "open"
    ]
    undone = post(
        ctx, "harriet.lowe", f"/matches/{match['id']}/reverse", {"reason": "Wrong pairing"}
    )
    reversed_match = next(m for m in undone["matches"] if m["id"] == match["id"])
    assert reversed_match["status"] == "reversed" and reversed_match["allowed_actions"] == []
    assert reversed_match["reversal_reason"] == "Wrong pairing"
    assert reversed_match["reversed_by"]["id"] == ctx["env"].user_ids["harriet.lowe"]
    assert reversed_match["reversed_at"] is not None
    assert next(r for r in undone["rows"] if r["id"] == ids["S04"])["status"] == "unmatched"
    assert [
        e["ledger_entry_id"] for e in exceptions_of(undone, "reference_mismatch", "open")
    ].count(ids["L3"]) == 1
    reverse_path = f"/reconciliations/{undone['id']}/matches/{match['id']}/reverse"
    again = call(ctx, "harriet.lowe", "POST", reverse_path, {"reason": "Twice"})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "invalid_status"


def test_a_manual_match_is_refused_when_the_totals_differ(ctx):
    # the two fee rows total -7000; the unpresented payment L8 is -1260000
    response = call(
        ctx, "harriet.lowe", "POST", f"/reconciliations/{ctx['rec']['id']}/manual-matches",
        {"bank_transaction_ids": [ctx["labels"]["S07"], ctx["labels"]["S11"]],
         "ledger_entry_ids": [ctx["labels"]["L8"]], "reason": "Totals do not agree"},
    )  # fmt: skip
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "totals_differ"
    assert detail["bank_total_minor"] == -7000 and detail["ledger_total_minor"] == -1260000
    assert detail["difference_minor"] == -7000 + 1260000


@pytest.mark.parametrize(
    ("banks", "ledgers", "status", "code"),
    [
        (["S03"], ["L2"], 422, "row_is_duplicate"),
        (["S01"], ["L1"], 409, "row_already_matched"),
        (["S05"], ["L1"], 422, "line_not_available"),  # L1 is matched: not a candidate (409 or 422)
    ],
)
def test_manual_matches_are_refused_for_duplicates_and_matched_items(
    ctx, banks, ledgers, status, code
):
    ids = ctx["labels"]
    body = {
        "bank_transaction_ids": [ids[b] for b in banks],
        "ledger_entry_ids": [ids[ledger] for ledger in ledgers],
        "reason": "Trying it on",
    }
    response = call(
        ctx, "harriet.lowe", "POST", f"/reconciliations/{ctx['rec']['id']}/manual-matches", body
    )
    assert response.status_code in (status, 409), response.text
    assert response.json()["detail"]["code"] in (code, "line_already_matched")


def test_a_row_from_another_statement_and_an_unknown_line_are_refused(ctx):
    path = f"/reconciliations/{ctx['rec']['id']}/manual-matches"
    body = {"bank_transaction_ids": [999999], "ledger_entry_ids": [ctx["labels"]["L8"]]}
    response = call(ctx, "harriet.lowe", "POST", path, {**body, "reason": "No such row"})
    assert (
        response.status_code == 422 and response.json()["detail"]["code"] == "row_not_in_statement"
    )
    body = {"bank_transaction_ids": [ctx["labels"]["S05"]], "ledger_entry_ids": [999999]}
    response = call(ctx, "harriet.lowe", "POST", path, {**body, "reason": "No such line"})
    assert response.status_code == 422 and response.json()["detail"]["code"] == "line_not_available"


@pytest.mark.parametrize(
    "body",
    [
        {"bank_transaction_ids": [], "ledger_entry_ids": [1], "reason": "valid reason"},
        {"bank_transaction_ids": [1], "ledger_entry_ids": [], "reason": "valid reason"},
        {"bank_transaction_ids": [1, 1], "ledger_entry_ids": [1], "reason": "valid reason"},
        {"bank_transaction_ids": [1], "ledger_entry_ids": [1], "reason": "tiny"},
        {"bank_transaction_ids": [1], "ledger_entry_ids": [1], "reason": "x" * 501},
        {"bank_transaction_ids": ["1"], "ledger_entry_ids": [1], "reason": "valid reason"},
        {"bank_transaction_ids": [1.5], "ledger_entry_ids": [1], "reason": "valid reason"},
        {"bank_transaction_ids": [True], "ledger_entry_ids": [1], "reason": "valid reason"},
        {"bank_transaction_ids": [0], "ledger_entry_ids": [1], "reason": "valid reason"},
        {"bank_transaction_ids": [1], "ledger_entry_ids": [1], "reason": "valid\x00reason"},
        {"bank_transaction_ids": [1], "ledger_entry_ids": [1]},
        {"bank_transaction_ids": [1], "ledger_entry_ids": [1], "reason": "valid reason", "x": 1},
    ],
)
def test_malformed_manual_match_bodies_are_422(ctx, body):
    response = call(
        ctx, "harriet.lowe", "POST", f"/reconciliations/{ctx['rec']['id']}/manual-matches", body
    )
    assert response.status_code == 422, response.text


def test_the_manual_match_needs_prepare_in_the_company(ctx):
    for user in ("richard.ashworth", "sophie.hartley"):
        status, detail = refused(
            ctx, user, "/manual-matches",
            {"bank_transaction_ids": [1], "ledger_entry_ids": [1], "reason": "not mine to do"},
        )  # fmt: skip
        assert (status, detail["code"]) == (403, "forbidden")


# --- proposals -------------------------------------------------------------------------------


def test_a_rejected_proposal_sends_the_row_and_line_to_the_later_rules(ctx):
    ids = ctx["labels"]
    (proposal,) = [
        e
        for e in exceptions_of(ctx["rec"], "reference_mismatch", "open")
        if e["ledger_entry_id"] == ids["L3"]
    ]
    rec = post(
        ctx,
        "harriet.lowe",
        f"/exceptions/{proposal['id']}/reject",
        {"reason": "Different supplier"},
    )
    decided = next(e for e in rec["exceptions"] if e["id"] == proposal["id"])
    assert decided["status"] == "resolved" and decided["match_id"] is None
    assert decided["resolution"].startswith("Rejected") and decided["allowed_actions"] == []
    assert decided["resolved_by"]["id"] == ctx["env"].user_ids["harriet.lowe"]
    unmatched = {e["bank_transaction_id"] for e in exceptions_of(rec, "unmatched_bank", "open")}
    assert ids["S04"] in unmatched  # R4
    unpresented = {e["ledger_entry_id"] for e in exceptions_of(rec, "unpresented_payment")}
    assert ids["L3"] in unpresented  # R5
    assert rec["figures"]["reference_mismatch_count"] == 2  # raised, whatever the decision
    again = refused(
        ctx, "harriet.lowe", f"/exceptions/{proposal['id']}/confirm", {"reason": "Changed my mind"}
    )
    assert again[0] == 409 and again[1]["code"] == "invalid_status"


def test_only_a_proposal_can_be_confirmed(ctx):
    (fee,) = [
        e
        for e in exceptions_of(ctx["rec"], "bank_fee")
        if e["bank_transaction_id"] == ctx["labels"]["S07"]
    ]
    status, detail = refused(
        ctx, "harriet.lowe", f"/exceptions/{fee['id']}/confirm", {"reason": "It is a fee"}
    )
    assert (status, detail["code"]) == (409, "not_a_proposal")
    status, detail = refused(
        ctx, "harriet.lowe", "/exceptions/999999/confirm", {"reason": "No such one"}
    )
    assert (status, detail["code"]) == (404, "not_found")
    status, detail = refused(
        ctx, "harriet.lowe", f"/exceptions/{fee['id']}/reject", {"reason": "short"}
    )
    assert status == 409
    status, detail = refused(
        ctx, "harriet.lowe", f"/exceptions/{fee['id']}/confirm", {"reason": "abc"}
    )
    assert status == 422


def test_a_proposal_of_another_reconciliation_is_not_found_here(ctx):
    status, detail = refused(
        ctx, "harriet.lowe", "/matches/999999/reverse", {"reason": "No such match"}
    )
    assert (status, detail["code"]) == (404, "not_found")


# --- blocked submit and sign-off, rejected adjustments ----------------------------------------


def test_submit_sign_off_and_reject_signoff_are_refused_in_the_wrong_state(ctx):
    status, detail = refused(ctx, "harriet.lowe", "/submit")
    assert (status, detail["code"]) == (409, "reconciliation_blocked")
    assert {r["code"] for r in detail["reasons"]} >= {"unreconciled_difference", "open_bank_fee"}
    assert all({"code", "message", "count"} <= set(r) for r in detail["reasons"])
    status, detail = refused(ctx, "richard.ashworth", "/sign-off")
    assert (status, detail["code"]) == (409, "invalid_status")
    status, detail = refused(
        ctx, "richard.ashworth", "/reject-signoff", {"reason": "Not submitted yet"}
    )
    assert (status, detail["code"]) == (409, "invalid_status")
    assert (
        api(ctx, "harriet.lowe", "GET", f"/reconciliations/{ctx['rec']['id']}")["status"]
        == "in_progress"
    )


def test_an_adjustment_cannot_be_proposed_with_nothing_open_or_twice(adjusted):
    rec = adjusted["rec"]
    assert rec["allowed_actions"] == ["run_matching", "manual_match", "submit"]
    status, detail = refused(adjusted, "harriet.lowe", "/adjustments", {"kind": "bank_charges"})
    assert (status, detail["code"]) == (422, "nothing_to_adjust")
    for body in ({"kind": "other"}, {}, {"kind": None}, {"kind": "suspense", "x": 1}):
        assert refused(adjusted, "harriet.lowe", "/adjustments", body)[0] == 422


def test_a_rejected_adjustment_leaves_its_rows_open_and_can_be_proposed_again(ctx):
    rid = ctx["rec"]["id"]
    ids = ctx["labels"]
    rec = post(ctx, "harriet.lowe", "/adjustments", {"kind": "bank_charges"}, 201)
    (pending,) = rec["adjustments"]
    assert pending["status"] == "pending_approval" and pending["journal"] is None
    assert [ln["bank_ref"] for ln in pending["lines"]] == [
        "BT-1006",
        "BT-1006",
        "BT-1010",
        "BT-1010",
    ]
    duplicate = refused(ctx, "harriet.lowe", "/adjustments", {"kind": "bank_charges"})
    assert duplicate[0] == 409 and duplicate[1]["code"] == "adjustment_pending"
    assert duplicate[1]["adjustment_id"] == pending["id"]
    # the rows of a pending adjustment cannot be matched by hand
    body = {
        "bank_transaction_ids": [ids["S07"]],
        "ledger_entry_ids": [ids["L8"]],
        "reason": "Cannot do this",
    }
    fee_manual = call(ctx, "harriet.lowe", "POST", f"/reconciliations/{rid}/manual-matches", body)
    assert fee_manual.status_code in (409, 422)
    rejected = post(
        ctx, "richard.ashworth", f"/adjustments/{pending['id']}/reject", {"reason": "Wrong account"}
    )
    (after,) = rejected["adjustments"]
    assert after["status"] == "rejected" and after["rejection_reason"] == "Wrong account"
    assert after["rejected_by"]["id"] == ctx["env"].user_ids["richard.ashworth"]
    assert after["allowed_actions"] == [] and after["journal"] is None
    assert len(exceptions_of(rejected, "bank_fee", "open")) == 2
    again = post(ctx, "harriet.lowe", "/adjustments", {"kind": "bank_charges"}, 201)
    assert [a["status"] for a in again["adjustments"]] == ["rejected", "pending_approval"]
    status, detail = refused(ctx, "richard.ashworth", f"/adjustments/{pending['id']}/approve")
    assert (status, detail["code"]) == (409, "invalid_status")  # the old one is rejected
    status, detail = refused(ctx, "richard.ashworth", "/adjustments/999999/approve")
    assert (status, detail["code"]) == (404, "not_found")


def test_an_adjustment_match_cannot_be_undone(adjusted):
    rec = adjusted["rec"]
    (match,) = [m for m in rec["matches"] if m["match_type"] == "adjustment"][:1]
    status, detail = refused(
        adjusted, "harriet.lowe", f"/matches/{match['id']}/reverse", {"reason": "Undo it"}
    )
    assert (status, detail["code"]) == (409, "adjustment_match_not_reversible")


def test_after_submit_nothing_can_be_changed_until_the_sign_off_is_rejected(adjusted):
    submitted = post(adjusted, "harriet.lowe", "/submit")
    assert submitted["status"] == "pending_signoff"
    assert submitted["allowed_actions"] == []  # harriet has nothing to do while it waits
    for path, body in (
        ("/run-matching", None),
        (
            "/manual-matches",
            {"bank_transaction_ids": [1], "ledger_entry_ids": [1], "reason": "too late"},
        ),
        ("/adjustments", {"kind": "suspense"}),
        ("/submit", None),
    ):
        status, detail = refused(adjusted, "harriet.lowe", path, body)
        assert (status, detail["code"]) == (409, "invalid_status"), path
    returned = post(
        adjusted, "richard.ashworth", "/reject-signoff", {"reason": "Check the fee journal"}
    )
    assert returned["status"] == "in_progress"
    assert returned["signoff_rejection"]["reason"] == "Check the fee journal"
    assert (
        "submit"
        in api(adjusted, "harriet.lowe", "GET", f"/reconciliations/{returned['id']}")[
            "allowed_actions"
        ]
    )


# --- suspense register and clearance ----------------------------------------------------------


def item_of(ctx, user="harriet.lowe") -> dict:
    page = api(ctx, user, "GET", "/suspense-items", company_id=ctx["company"])
    assert page["total"] == 1
    return page["items"][0]


def clearance_body(**overrides) -> dict:
    body = {
        "account_code": "1210",
        "gl_date": "2026-11-02",
        "reason": "Refund of the Midlands Grid Connections deposit",
    }
    body.update(overrides)
    return body


def test_a_suspense_item_is_cleared_by_two_people_through_a_journal(adjusted):
    item = item_of(adjusted)
    assert item["status"] == "open" and item["clearance"] is None
    assert item["bank_account"]["code"] == "BA-UK-GBP-01" and item["amount_minor"] == 240000
    assert item["bank_transaction"]["bank_txn_id"] == "BT-1004" and item["currency_code"] == "GBP"
    path = f"/suspense-items/{item['id']}"
    pending = api(adjusted, "harriet.lowe", "POST", f"{path}/clearance", clearance_body())
    assert pending["status"] == "pending_clearance" and pending["allowed_actions"] == []
    clearance = pending["clearance"]
    assert clearance["account"]["code"] == "1210" and clearance["gl_date"] == "2026-11-02"
    assert clearance["prepared_by"]["id"] == adjusted["env"].user_ids["harriet.lowe"]
    assert clearance["approved_by"] is None and clearance["journal"] is None
    assert api(adjusted, "richard.ashworth", "GET", path)["allowed_actions"] == [
        "approve_clearance",
        "reject_clearance",
    ]
    queue = api(adjusted, "richard.ashworth", "GET", "/approvals", company_id=adjusted["company"])
    assert [(i["type"], i["id"], i["number"], i["amount_minor"]) for i in queue["items"]] == [
        ("suspense_clearance", item["id"], "BT-1004", 240000)
    ]
    assert not api(adjusted, "harriet.lowe", "GET", "/approvals", company_id=adjusted["company"])[
        "items"
    ]
    harriet = call(adjusted, "harriet.lowe", "POST", f"{path}/clearance/approve")
    assert harriet.status_code == 403 and harriet.json()["detail"]["code"] == "forbidden"
    cleared = api(adjusted, "richard.ashworth", "POST", f"{path}/clearance/approve")
    assert cleared["status"] == "cleared" and cleared["allowed_actions"] == []
    assert cleared["clearance"]["approved_by"]["id"] == adjusted["env"].user_ids["richard.ashworth"]
    posted = api(
        adjusted, "richard.ashworth", "GET", f"/journals/{cleared['clearance']['journal']['id']}"
    )
    assert posted["source"] == "suspense_clearance" and posted["status"] == "posted"
    assert [
        (ln["account"]["code"], ln["side"], ln["transaction_amount_minor"], ln["bank_ref"])
        for ln in posted["lines"]
    ] == [
        ("2900", "Dr", 240000, "BT-1004"),
        ("1210", "Cr", 240000, "BT-1004"),
    ]
    assert posted["gl_date"] == "2026-11-02"
    ledger = api(
        adjusted,
        "richard.ashworth",
        "GET",
        "/ledger",
        company_id=adjusted["company"],
        account_code="2900",
    )
    assert ledger["closing_balance_minor"] == 0
    cleared_list = ok(
        call(
            adjusted,
            "harriet.lowe",
            "GET",
            "/suspense-items",
            company_id=adjusted["company"],
            status="cleared",
        )
    )
    assert cleared_list["total"] == 1
    assert (
        ok(
            call(
                adjusted,
                "harriet.lowe",
                "GET",
                "/suspense-items",
                company_id=adjusted["company"],
                status="open",
            )
        )["total"]
        == 0
    )


def test_a_rejected_clearance_returns_the_item_to_open(adjusted):
    item = item_of(adjusted)
    path = f"/suspense-items/{item['id']}/clearance"
    api(adjusted, "harriet.lowe", "POST", path, clearance_body())
    own = call(adjusted, "harriet.lowe", "POST", f"{path}/reject", {"reason": "Mine to reject"})
    assert own.status_code == 403
    rejected = api(
        adjusted, "richard.ashworth", "POST", f"{path}/reject", {"reason": "Wrong account"}
    )
    assert rejected["status"] == "open" and rejected["clearance"] is None
    assert rejected["allowed_actions"] == []  # richard cannot prepare
    assert api(adjusted, "harriet.lowe", "GET", f"/suspense-items/{item['id']}")[
        "allowed_actions"
    ] == ["prepare_clearance"]
    status = call(adjusted, "richard.ashworth", "POST", f"{path}/approve")
    assert status.status_code == 409 and status.json()["detail"]["code"] == "invalid_status"


def test_the_preparer_of_a_clearance_cannot_approve_or_reject_it(adjusted):
    item = item_of(adjusted)
    path = f"/suspense-items/{item['id']}/clearance"
    api(adjusted, "dual.user", "POST", path, clearance_body())
    view = api(adjusted, "dual.user", "GET", f"/suspense-items/{item['id']}")
    assert view["allowed_actions"] == []
    for action, body in (("approve", None), ("reject", {"reason": "Mine to decide"})):
        response = call(adjusted, "dual.user", "POST", f"{path}/{action}", body)
        assert (
            response.status_code == 403
            and response.json()["detail"]["code"] == "segregation_of_duties"
        )
    assert api(adjusted, "richard.ashworth", "POST", f"{path}/approve")["status"] == "cleared"


@pytest.mark.parametrize(
    ("overrides", "status", "code"),
    [
        ({"account_code": "2900"}, 422, "invalid_clearing_account"),
        ({"account_code": "1010"}, 422, "invalid_clearing_account"),
        ({"account_code": "8888"}, 422, "unknown_account"),
        ({"account_code": "1100"}, 422, "counterparty_required"),
        (
            {"account_code": "1100", "counterparty_code": "CUS-UK-HARBR"},
            422,
            "counterparty_required",
        ),
        ({"gl_date": "2026-10-30"}, 422, "invalid_gl_date"),
        ({"gl_date": "2026-09-30"}, 422, "invalid_gl_date"),
    ],
)
def test_a_clearance_is_refused_for_a_bad_account_counterparty_or_date(
    adjusted, overrides, status, code
):
    item = item_of(adjusted)
    response = call(
        adjusted,
        "harriet.lowe",
        "POST",
        f"/suspense-items/{item['id']}/clearance",
        clearance_body(**overrides),
    )
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code
    assert item_of(adjusted)["status"] == "open"  # nothing changed


def test_a_clearance_to_a_control_account_takes_a_counterparty(adjusted):
    item = item_of(adjusted)
    body = clearance_body(
        account_code="1100", counterparty_type="customer", counterparty_code="CUS-UK-HARBR"
    )
    pending = api(adjusted, "harriet.lowe", "POST", f"/suspense-items/{item['id']}/clearance", body)
    assert pending["clearance"]["counterparty_type"] == "customer"
    assert pending["clearance"]["counterparty_code"] == "CUS-UK-HARBR"
    cleared = api(
        adjusted, "richard.ashworth", "POST", f"/suspense-items/{item['id']}/clearance/approve"
    )
    posted = api(
        adjusted, "richard.ashworth", "GET", f"/journals/{cleared['clearance']['journal']['id']}"
    )
    assert posted["lines"][1]["counterparty_code"] == "CUS-UK-HARBR"


@pytest.mark.parametrize(
    "overrides",
    [
        {"reason": "tiny"},
        {"reason": "x" * 501},
        {"account_code": "ABCD"},
        {"account_code": 1210},
        {"gl_date": "02/11/2026"},
        {"counterparty_type": "contractor"},
        {"surplus": 1},
    ],
)
def test_malformed_clearance_bodies_are_422(adjusted, overrides):
    item = item_of(adjusted)
    response = call(
        adjusted,
        "harriet.lowe",
        "POST",
        f"/suspense-items/{item['id']}/clearance",
        clearance_body(**overrides),
    )
    assert response.status_code == 422, response.text


def test_the_clearance_of_a_period_that_is_closed_is_refused(adjusted):
    item = item_of(adjusted)
    adjusted["env"].set_period_status("MCUK", "Nov 2026", "closed")
    response = call(
        adjusted,
        "harriet.lowe",
        "POST",
        f"/suspense-items/{item['id']}/clearance",
        clearance_body(),
    )
    assert response.status_code == 409 and response.json()["detail"]["code"] == "period_not_open"


def test_suspense_reads_and_actions_follow_the_company_and_the_role(adjusted):
    item = item_of(adjusted)
    make_user(adjusted["env"], "mieg.fc", [("FC", "MIEG")])
    assert call(adjusted, "mieg.fc", "GET", f"/suspense-items/{item['id']}").status_code == 404
    assert (
        call(
            adjusted, "mieg.fc", "POST", f"/suspense-items/{item['id']}/clearance", clearance_body()
        ).status_code
        == 404
    )
    assert (
        call(adjusted, "sophie.hartley", "GET", f"/suspense-items/{item['id']}").status_code == 403
    )
    assert (
        call(
            adjusted,
            "richard.ashworth",
            "POST",
            f"/suspense-items/{item['id']}/clearance",
            clearance_body(),
        ).status_code
        == 403
    )
    assert call(adjusted, "harriet.lowe", "GET", "/suspense-items/999999").status_code == 404
    assert (
        call(
            adjusted,
            "harriet.lowe",
            "GET",
            "/suspense-items",
            company_id=adjusted["company"],
            status="bogus",
        ).status_code
        == 422
    )
